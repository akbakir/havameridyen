// Yağış EMOS — CSG havuz (7 Ara 2026, Ali Kemal). Rapor "Yağış EMOS (CSG) — test sonuçları raporu",
// katsayılar scripts/ml/emos_yagis_katsayi.py → data/ml/emos/yagis.json.
// GÖLGE MOD: ekranda gösterilmez; yalnız /api/v1/forecast?part=ml ile istenince hesaplanır.
//
// Gün = TSİ takvim günü (yağış damgaları 01.00 … ertesi gün 00.00, sitedeki günlük yağışla aynı). Her model için gün
// toplamı (≥ 12 saat dolu), günde ≥ 3 model. Öncü günü = gün − bugün (TSİ), 0…6. Katsayı: öncü × takvim ayı,
// bütün istasyonlar tek havuz (istasyon eşleşmesi gerekmez, her noktada geçerli).
//   OY  = 0,2 mm'yi geçen model oranı · ORT = modellerin ortalaması · MD = modeller arası ortalama mutlak fark
//   μ = softplus(a0 + a1·OY + a2·ORT) (≥ 0,01) · σ = softplus(b0) + softplus(b1)·√μ + softplus(b2)·MD (≥ 0,05) · δ = softplus(d0)
//   Y = max(0, X − δ), X ~ Gamma(k = μ²/σ², θ = σ²/μ)  →  P(Y ≥ e) = 1 − P(k, (e + δ)/θ)
//   kantil q_p = max(0, θ·P⁻¹(k, p) − δ) · beklenen = μ(1 − P(k+1, δ/θ)) − δ(1 − P(k, δ/θ))
// Python (scipy) ile aynı sonucu verdiği scripts/ml/emos-yagis-test.mjs ile sınanır.

import K from "../data/ml/emos/yagis.json";

export const YAGIS_MODELS = K.modeller || [];
const KURAL = K.kurallar || { min_model: 3, gun_min_saat: 12, katsayi_en_cok_gun: 400 };
const ESIK = K.esikler_mm || [0.2, 1, 5, 10, 20];

// ---------- özel işlevler ----------
const LG = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905,
  -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
function lgamma(x) {
  if (x < 0.5) return Math.log(Math.PI / Math.abs(Math.sin(Math.PI * x))) - lgamma(1 - x);
  x -= 1;
  let a = 0.99999999999980993;
  const t = x + 7.5;
  for (let i = 0; i < 8; i++) a += LG[i] / (x + i + 1);
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
}

// Düzenlenmiş alt eksik gamma P(a, x) (Numerical Recipes: seri / sürekli kesir)
export function gammaP(a, x) {
  if (!(x > 0)) return 0;
  if (!Number.isFinite(x)) return 1;
  const gln = lgamma(a);
  if (x < a + 1) {
    let ap = a, sum = 1 / a, del = sum;
    for (let n = 0; n < 100000; n++) {
      ap += 1; del *= x / ap; sum += del;
      if (Math.abs(del) < Math.abs(sum) * 1e-16) break;
    }
    return Math.min(1, sum * Math.exp(-x + a * Math.log(x) - gln));
  }
  const FPMIN = 1e-300;
  let b = x + 1 - a, c = 1 / FPMIN, d = 1 / b, h = d;
  for (let i = 1; i < 100000; i++) {
    const an = -i * (i - a);
    b += 2;
    d = an * d + b; if (Math.abs(d) < FPMIN) d = FPMIN;
    c = b + an / c; if (Math.abs(c) < FPMIN) c = FPMIN;
    d = 1 / d;
    const del = d * c; h *= del;
    if (Math.abs(del - 1) < 1e-16) break;
  }
  return Math.max(0, 1 - Math.exp(-x + a * Math.log(x) - gln) * h);
}

// P(a, x) = p'nin tersi: ikiye bölme (P artan; üst sınır büyütülerek bulunur)
export function gammaPinv(a, p) {
  if (p <= 0) return 0;
  let lo = 0, hi = Math.max(1, a);
  while (gammaP(a, hi) < p) { lo = hi; hi *= 2; if (hi > 1e12) return hi; }
  for (let i = 0; i < 200; i++) {
    const m = 0.5 * (lo + hi);
    if (gammaP(a, m) < p) lo = m; else hi = m;
    if (hi - lo <= 1e-14 * Math.max(1, hi)) break;
  }
  return 0.5 * (lo + hi);
}

const sp = (z) => (z > 30 ? z + Math.log1p(Math.exp(-z)) : Math.log1p(Math.exp(z))); // np.logaddexp(0, z)

// ---------- bir gün ----------
// totals: [8] model gün toplamları (yagis.json modeller sırası; null / NaN = yok)
export function ozellik(totals) {
  const v = totals.map((x) => (x == null || !Number.isFinite(x) ? null : x));
  const ok = v.filter((x) => x != null);
  const c = ok.length;
  if (!c) return { c: 0 };
  const ort = ok.reduce((s, x) => s + x, 0) / c;
  const oy = ok.filter((x) => x >= 0.2).length / c;
  let s = 0, n = 0;
  for (let i = 0; i < v.length; i++) for (let j = i + 1; j < v.length; j++) {
    if (v[i] == null || v[j] == null) continue;
    s += Math.abs(v[i] - v[j]); n++;
  }
  return { c, ort, oy, md: n ? s / n : 0 };
}

export function csgParam(p, f) {
  const mu = Math.max(sp(p[0] + p[1] * f.oy + p[2] * f.ort), 0.01);
  const sigma = Math.max(sp(p[3]) + sp(p[4]) * Math.sqrt(mu) + sp(p[5]) * f.md, 0.05);
  return { mu, sigma, delta: sp(p[6]) };
}

// Test vektörleri de bunu kullanır. Dönüş: null (katsayı yok / model az) ya da Python ozet() ile aynı alanlar
export function csgGun(n, ay, totals) {
  const p = K.p?.[String(n)]?.[String(ay)];
  if (!p) return null;
  const f = ozellik(totals);
  if (f.c < KURAL.min_model) return null;
  const { mu, sigma, delta } = csgParam(p, f);
  const k = (mu / sigma) ** 2, th = sigma ** 2 / mu, ct = delta / th;
  const out = { mu, sigma, delta, model_sayisi: f.c };
  for (const e of ESIK) out[`p_${String(e).replace(".", "_")}`] = 1 - gammaP(k, (e + delta) / th);
  for (const q of [0.1, 0.5, 0.9]) out[`q${Math.round(q * 100)}`] = Math.max(0, th * gammaPinv(k, q) - delta);
  out.beklenen = mu * (1 - gammaP(k + 1, ct)) - delta * (1 - gammaP(k, ct));
  return out;
}

// ---------- seri ----------
// time: TSİ saatleri "YYYY-MM-DDTHH:mm" (lib/forecast.js toTsiTimes); precips: { modelId: [saatlik mm] } aynı uzunlukta.
// Yağış damgası önceki saatin toplamı → damga t, (t − 1 sa)'nın günü.
const gunAnahtari = (t) => {
  const d = new Date(`${t}:00Z`);
  d.setUTCHours(d.getUTCHours() - 1);
  return d.toISOString().slice(0, 10);
};
const r1 = (x) => Math.round(x * 10) / 10;
const r3 = (x) => Math.round(x * 1000) / 1000;

export function yagisGunluk(time, precips, now = Date.now()) {
  const bugun = new Date(now + 3 * 3600e3).toISOString().slice(0, 10); // TSİ = UTC+3
  const gunler = [], idx = new Map();
  time.forEach((t, i) => {
    const g = gunAnahtari(t);
    if (!idx.has(g)) { idx.set(g, gunler.length); gunler.push({ g, saat: [] }); }
    gunler[idx.get(g)].saat.push(i);
  });
  const out = { date: [], lead: [], model_sayisi: [], p_0_2: [], p_1: [], p_10: [], p_20: [], beklenen: [], q10: [], q50: [], q90: [] };
  for (const { g, saat } of gunler) {
    const n = Math.round((Date.parse(`${g}T00:00:00Z`) - Date.parse(`${bugun}T00:00:00Z`)) / 864e5);
    if (n < 0 || n >= (K.oncu_gun || 7)) continue;
    const totals = YAGIS_MODELS.map((id) => {
      const a = precips[id];
      if (!a) return null;
      let s = 0, c = 0;
      for (const i of saat) if (a[i] != null && Number.isFinite(a[i])) { s += a[i]; c++; }
      return c >= KURAL.gun_min_saat ? s : null;
    });
    const r = csgGun(n, +g.slice(5, 7), totals);
    out.date.push(g); out.lead.push(n);
    out.model_sayisi.push(totals.filter((x) => x != null).length);
    for (const key of ["p_0_2", "p_1", "p_10", "p_20"]) out[key].push(r ? r3(r[key]) : null);
    for (const key of ["beklenen", "q10", "q50", "q90"]) out[key].push(r ? r1(r[key]) : null);
  }
  return out;
}

export function yagisKatsayiYasGun(now = Date.now()) {
  return K.uretim ? Math.floor((now - Date.parse(`${K.uretim}T00:00:00Z`)) / 864e5) : null;
}

export const YAGIS_META = {
  uretim: K.uretim || null, yontem: K.yontem || null, kaynak: K.kaynak || null, kurallar: KURAL, mod: "golge",
  hazir: Boolean(K.p && Object.keys(K.p).length),
};
