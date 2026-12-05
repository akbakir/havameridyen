// Sıcaklık EMOS (5 Ara 2026, Ali Kemal) — rapor "Sıcaklık EMOS — sonuç raporu", katsayılar scripts/ml/emos_katsayi.py.
// GÖLGE MOD: ekranda gösterilmez; yalnız /api/v1/forecast?part=ml ile istenince hesaplanır (bir ay izlenecek).
//
// Bir saat için (öncü günü n, UTC saat h, UTC ay):
//   düzeltilmiş modelᵢ = ham modelᵢ − sapmaᵢ[ay][h]                      (istasyon × saat + × ay tablosu, n'ye özgü)
//   μ = a + Σ bᵢ · düzeltilmiş modelᵢ                                     (μ model seti; son 60 gün, CRPS)
//   σ = √(c + d · S²), S² = düzeltilmiş modellerin varyansı (σ model seti; genişleyen ridge)
//   %80 aralık = μ ± 1,2816 σ
// Öncü günü: saatin şimdiden kaç gün ileride olduğu, ⌊(saat − şimdi) / 24 sa⌋ (geçmiş saatler 0). Previous Runs öncüsü
// n = run'ın 24n…24n+5. saatleri; aradaki saatlerde fark küçük (faz0: MAE +0,02…0,10 °C).
// Verilmeyen durumlar (null): istasyon yok / uzak / rakım farkı büyük; istasyon durumu agirlikli ya da ortanca;
// katsayılar 45 günden eski; ay tablosu yok; öncü > 6; o saatte μ ya da σ setinden bir model eksik.

import K from "../data/ml/emos/sicaklik.json";

export const EMOS_MODELS = K.modeller;
const Z80 = 1.2816;
const KURAL = K.kurallar || { yaricap_km: 25, rakim_farki_m: 300, katsayi_en_cok_gun: 45 };
const ISTASYON = Object.entries(K.istasyonlar || {}).map(([id, s]) => ({ id, ...s }));

function km(a, b, c, d) {
  const r = Math.PI / 180;
  const x = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

// Sapma tablosu: base64 int16 (0,01 °C), [model (sapma_modeller sırası)][ay (0: bu, 1: gelecek)][saat UTC]
const sapmaCache = new Map();
function sapma(sid, n) {
  const key = `${sid}/${n}`;
  if (sapmaCache.has(key)) return sapmaCache.get(key);
  const o = K.istasyonlar[sid].oncu[n];
  const buf = Buffer.from(o.sapma, "base64");
  const arr = new Float64Array(buf.length / 2);
  for (let i = 0; i < arr.length; i++) arr[i] = buf.readInt16LE(2 * i) / 100;
  const pos = Object.fromEntries(o.sapma_modeller.map((m, j) => [m, j]));
  const t = { arr, pos };
  sapmaCache.set(key, t);
  return t;
}

// Sorgu noktasına uygun istasyon: en yakın, yarıçap içinde ve rakım farkı sınırda
export function matchStation(lat, lon, elev) {
  let best = null;
  for (const s of ISTASYON) {
    const d = km(lat, lon, s.lat, s.lon);
    if (!best || d < best.km) best = { s, km: d };
  }
  if (!best) return { station: null, reason: "katsayı yok" };
  const s = best.s;
  const dz = elev != null && s.elev != null ? Math.abs(elev - s.elev) : null;
  const info = { id: s.id, name: s.ad, km: Math.round(best.km * 10) / 10, elev_diff_m: dz == null ? null : Math.round(dz) };
  if (best.km > KURAL.yaricap_km) return { station: null, nearest: info, reason: `en yakın istasyon ${info.km} km` };
  if (dz != null && dz > KURAL.rakim_farki_m) return { station: null, nearest: info, reason: `rakım farkı ${info.elev_diff_m} m` };
  if (s.durum === "agirlikli" || s.durum === "ortanca") return { station: null, nearest: info, reason: `istasyon durumu ${s.durum}` };
  if (!(s.oncu || []).some(Boolean)) return { station: null, nearest: info, reason: "istasyonda katsayı yok (eğitim verisi yetersiz)" };
  return { station: s, info };
}

// İstasyonun herhangi bir öncüde ihtiyaç duyduğu modeller (kimlik)
export function neededModels(s) {
  const set = new Set();
  for (const o of s.oncu || []) if (o) for (const m of o.sapma_modeller) set.add(K.modeller[m]);
  return [...set];
}

export function coefficientAgeDays(now = Date.now()) {
  return Math.floor((now - Date.parse(`${K.uretim}T00:00:00Z`)) / 864e5);
}

// Tek saat (test vektörleri de bunu kullanır). x: { modelId: ham sıcaklık }
export function emosAt(sid, n, hourUtc, monthUtc1, x) {
  const s = K.istasyonlar[sid];
  const o = s?.oncu?.[n];
  if (!o) return null;
  const j = K.aylar.indexOf(monthUtc1);
  if (j < 0) return null;
  const t = sapma(sid, n);
  const xc = {};
  for (const m of new Set([...o.mu_modeller, ...o.sg_modeller])) {
    const v = x[K.modeller[m]];
    if (v == null || !Number.isFinite(v)) return null;
    xc[m] = v - t.arr[(t.pos[m] * 2 + j) * 24 + hourUtc];
  }
  let mu = o.mu_b[0];
  o.mu_modeller.forEach((m, i) => (mu += o.mu_b[i + 1] * xc[m]));
  const zs = o.sg_modeller.map((m) => xc[m]);
  const mean = zs.reduce((a, b) => a + b, 0) / zs.length;
  const s2 = zs.reduce((a, b) => a + (b - mean) ** 2, 0) / zs.length; // numpy var (ddof = 0)
  const sg = Math.sqrt(o.sg_c + o.sg_d * s2);
  return { mu, sg };
}

// Bütün saatler. timesUtcMs: her saatin UTC zaman damgası (ms); temps: { modelId: [..] } aynı uzunlukta
export function emosSeries(station, timesUtcMs, temps, now = Date.now()) {
  const n0 = timesUtcMs.length;
  const out = { temp: new Array(n0).fill(null), temp_p10: new Array(n0).fill(null), temp_p90: new Array(n0).fill(null), lead: new Array(n0).fill(null) };
  for (let i = 0; i < n0; i++) {
    const t = timesUtcMs[i];
    const n = Math.max(0, Math.floor((t - now) / 864e5));
    if (n >= K.oncu_gun) continue;
    const d = new Date(t);
    const x = {};
    for (const [id, arr] of Object.entries(temps)) x[id] = arr[i];
    const r = emosAt(station.id, n, d.getUTCHours(), d.getUTCMonth() + 1, x);
    out.lead[i] = n;
    if (!r) continue;
    out.temp[i] = Math.round(r.mu * 10) / 10;
    out.temp_p10[i] = Math.round((r.mu - Z80 * r.sg) * 10) / 10;
    out.temp_p90[i] = Math.round((r.mu + Z80 * r.sg) * 10) / 10;
  }
  return out;
}

export const EMOS_META = { uretim: K.uretim, yontem: K.yontem, aylar: K.aylar, kurallar: KURAL, mod: "golge", istasyon: ISTASYON.length };
