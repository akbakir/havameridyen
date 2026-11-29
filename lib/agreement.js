// Uyum, durum ifadesi ve eğilim kuralları — tek kaynak (sunucu aşaması, madde 2a, Ekim 2026).
// Web grafikleri (components/*) ve mobil veri servisi (/api/v1) bu dosyadaki kuralları kullanır;
// bir kural değişince yalnız burası değişir. Bu dosyada çizim / renk / metin yok, yalnız hesap var.
//
// Veri biçimi: models = [{ id, label, series: [{ time, temp, precip_amount, wind_speed, ... }] }]
// (lib/forecast.js normalize çıktısı). Saat sırası i, tüm modellerde aynı zamana karşılık gelir.

// --- ortak yardımcılar ---
export function numOrNull(v) {
  return v != null && !Number.isNaN(Number(v)) ? Number(v) : null;
}

// Sayısal ortanca (çift sayıda değerde ortadaki ikisinin ortalaması)
export function median(values) {
  const s = values.filter((v) => v != null && Number.isFinite(v)).sort((a, b) => a - b);
  const n = s.length;
  if (!n) return null;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

// Ortanca sınıf: sıralı sınıflardan ortadaki (çift sayıda modelde üstteki). Ortalama alınmaz, böylece her
// zaman en az bir modelin sınıfı seçilir (hiçbir modelin bulunmadığı sınıfa düşülmez).
export function midClass(classes) {
  const s = classes.slice().sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

// Oran → seviye: % 75 ve üstü hemfikir, % 50–75 kısmen, altı ayrışıyor
export const AGREE_OK = 0.75;
export const AGREE_PARTIAL = 0.5;
export function levelOf(pct) {
  if (pct == null) return "na";
  return pct >= AGREE_OK ? "ok" : pct >= AGREE_PARTIAL ? "partial" : "split";
}
export const LEVEL_ORDER = { na: -1, ok: 0, partial: 1, split: 2 };

function points(models, i, key) {
  return models.map((m) => ({ m, v: numOrNull(m.series[i]?.[key]) })).filter((p) => p.v != null);
}

// --- fark yöntemi (sıcaklık, nem, basınç): en yüksek ve en düşük model arasındaki fark ---
export const SPREAD_RULES = {
  temp: { partial: 2, split: 4 }, // °C
  humidity: { partial: 10, split: 20 }, // puan
  pressure: { partial: 2, split: 4 }, // hPa
};

export function spreadAgreement(models, i, key, rule = SPREAD_RULES[key]) {
  const pts = points(models, i, key);
  if (pts.length < 2) return { level: "na", rank: -1, n: pts.length, i };
  let lo = pts[0];
  let hi = pts[0];
  for (const p of pts) {
    if (p.v < lo.v) lo = p;
    if (p.v > hi.v) hi = p;
  }
  const sp = hi.v - lo.v;
  const level = sp < rule.partial ? "ok" : sp <= rule.split ? "partial" : "split";
  return { level, rank: sp, spread: sp, lo, hi, n: pts.length, i };
}

// --- sınıf yöntemi (bulutluluk, CAPE): ortanca sınıftaki modellerin oranı ---
// MGM bulut sınıfları (üst sınır dahil): ≤ %10 açık · ≤ %30 az bulutlu · ≤ %50 parçalı bulutlu ·
// ≤ %90 çok bulutlu · > %90 kapalı
export const CLOUD_LIMITS = [10, 30, 50, 90];
export function cloudClass(v) {
  for (let k = 0; k < CLOUD_LIMITS.length; k++) if (v <= CLOUD_LIMITS[k]) return k;
  return CLOUD_LIMITS.length;
}

// CAPE sınıfları: ≤ 500 · 500–1000 (sağanak) · > 1000 J/kg (gök gürültülü)
export const CAPE_SHOWER = 500;
export const CAPE_THUNDER = 1000;
export function capeClass(v) {
  return v > CAPE_THUNDER ? 2 : v > CAPE_SHOWER ? 1 : 0;
}

export function classAgreement(models, i, key, classFn) {
  const pts = points(models, i, key);
  if (pts.length < 2) return { level: "na", rank: -1, n: pts.length, i };
  const mode = midClass(pts.map((p) => classFn(p.v)));
  const inClass = pts.filter((p) => classFn(p.v) === mode).length;
  const pct = inClass / pts.length;
  return { level: levelOf(pct), rank: 1 - pct, pct, inClass, mode, n: pts.length, i, pts };
}

// --- rüzgar: yön ve hız birlikte (knot) ---
export const KN_PER_KMH = 0.539957;
export const WIND_CALM_KT = 3; // altındaki modeller yön karşılaştırmasına katılmaz
export const WIND_DIR_PARTIAL = 90;
export const WIND_DIR_SPLIT = 135;
export const WIND_SPD_PARTIAL = 10;
export const WIND_SPD_SPLIT = 20;

export function angleDiff(a, b) {
  const d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}

export function windAgreement(models, i) {
  const pts = models
    .map((m) => {
      const spd = numOrNull(m.series[i]?.wind_speed);
      return spd == null ? null : { m, kt: spd * KN_PER_KMH, dir: numOrNull(m.series[i]?.wind_direction) };
    })
    .filter(Boolean);
  if (pts.length < 2) return { level: "na", rank: -1, i };
  let slow = pts[0];
  let fast = pts[0];
  for (const p of pts) {
    if (p.kt < slow.kt) slow = p;
    if (p.kt > fast.kt) fast = p;
  }
  const sp = fast.kt - slow.kt;
  const dirPts = pts.filter((p) => p.kt >= WIND_CALM_KT && p.dir != null);
  const calm = pts.filter((p) => !(p.kt >= WIND_CALM_KT && p.dir != null));
  let ds = 0;
  let pair = null;
  for (let a = 0; a < dirPts.length; a++)
    for (let b = a + 1; b < dirPts.length; b++) {
      const d = angleDiff(dirPts[a].dir, dirPts[b].dir);
      if (d > ds) {
        ds = d;
        pair = [dirPts[a], dirPts[b]];
      }
    }
  const dirBad = ds >= WIND_DIR_PARTIAL;
  const spdBad = sp >= WIND_SPD_PARTIAL;
  const split = (dirBad && spdBad) || ds >= WIND_DIR_SPLIT || sp >= WIND_SPD_SPLIT;
  return {
    level: split ? "split" : dirBad || spdBad ? "partial" : "ok",
    rank: ds / WIND_DIR_SPLIT + sp / WIND_SPD_SPLIT,
    ds,
    sp,
    slow,
    fast,
    pair,
    calm,
    i,
  };
}

// MGM Beaufort ıskalası (10 m) — m/s alt sınırları; 8 bofor (17,2 m/s ≈ 62 km/s) fırtına eşiği
export const BEAUFORT_MS = [0, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5];
export const STORM_KMH = 17.2 * 3.6;
export function beaufortIndex(kmh) {
  const ms = kmh / 3.6;
  let k = 0;
  BEAUFORT_MS.forEach((b, i) => {
    if (ms >= b) k = i;
  });
  return k;
}

// --- basınç eğilimi: son 3 saatteki değişimin model ortancası ---
export const TREND_HOURS = 3;
export const TREND_FAST = 2; // hPa / 3 saat
export const TREND_FLAT = 0.5;

export function trendKey(d) {
  if (d <= -TREND_FAST) return "fastDown";
  if (d < -TREND_FLAT) return "down";
  if (d >= TREND_FAST) return "fastUp";
  if (d > TREND_FLAT) return "up";
  return "flat";
}

// { med, same, i } ya da veri yoksa null. same=false: modeller değişimin yönünde ayrışıyor.
export function pressureTrend(models, i) {
  const j = Math.max(0, i - TREND_HOURS);
  const ds = models
    .map((m) => {
      const a = numOrNull(m.series[i]?.pressure);
      const b = numOrNull(m.series[j]?.pressure);
      return a == null || b == null ? null : a - b;
    })
    .filter((v) => v != null)
    .sort((a, b) => a - b);
  if (!ds.length) return null;
  const med = ds[Math.floor(ds.length / 2)];
  const same = ds[0] > 0 || ds[ds.length - 1] < 0 || Math.abs(med) < TREND_FLAT;
  return { med, same, i };
}

// --- günlük yağış uyumu (web şeridi): modelin günlük toplamı eşiği aşıyor mu ---
export const RAIN_DAY_DEFAULT = 0.2; // mm
export const RAIN_AGREE = 0.75;

// Hamlenin günü (29 Kas 2026): yağış sunucuda saatin başına yazılıyor (lib/forecast.js), hamle ise Open-Meteo'daki
// gibi önceki saatin en büyüğü — "00:00" damgalı hamle önceki günün 23.00–24.00'ündedir. Hamlenin günü damgadan bir
// saat önceki zamanın günü.
export function accKey(t) {
  const s = String(t || "");
  const k = s.slice(0, 10);
  if (s.slice(11, 13) !== "00" || k.length < 10) return k;
  const d = new Date(Date.UTC(+k.slice(0, 4), +k.slice(5, 7) - 1, +k.slice(8, 10)) - 864e5);
  return d.toISOString().slice(0, 10);
}

// Saatleri TSİ takvim günlerine böler: [{ key:"YYYY-MM-DD", h0, h1, a0, a1 }] (h1 / a1 hariç).
// h0–h1: günün saatleri (00:00 … 23:00; yağış dahil — yağış saatin başına yazılı). a0–a1: hamle için günün saatleri
// (damga 01:00 … ertesi gün 00:00).
export function groupDays(times) {
  const days = [];
  const byKey = new Map();
  times.forEach((t, i) => {
    const k = String(t || "").slice(0, 10);
    const last = days[days.length - 1];
    if (!last || last.key !== k) {
      const d = { key: k, h0: i, h1: i + 1, a0: null, a1: null };
      days.push(d);
      byKey.set(k, d);
    } else last.h1 = i + 1;
  });
  times.forEach((t, i) => {
    const d = byKey.get(accKey(t));
    if (!d) return;
    if (d.a0 == null) d.a0 = i;
    d.a1 = i + 1;
  });
  for (const d of days) if (d.a0 == null) { d.a0 = d.h0; d.a1 = d.h0; }
  return days;
}

// st: "wet" (en az % 75 yağış veriyor) · "dry" (en az % 75 vermiyor) · "mixed" · null (< 2 model)
export function rainDayAgreement(models, day, threshold = RAIN_DAY_DEFAULT) {
  let n = 0;
  let wet = 0;
  const per = [];
  for (const m of models) {
    let sum = 0;
    let any = false;
    for (let i = day.h0; i < day.h1; i++) {
      const v = numOrNull(m.series[i]?.precip_amount);
      if (v != null) {
        sum += v;
        any = true;
      }
    }
    if (!any) continue;
    n++;
    const w = sum >= threshold - 1e-9;
    if (w) wet++;
    per.push({ m, sum, wet: w });
  }
  const st = n < 2 ? null : wet / n >= RAIN_AGREE ? "wet" : (n - wet) / n >= RAIN_AGREE ? "dry" : "mixed";
  return { ...day, n, wet, per, st };
}

// --- durum ifadesi (web + mobil genel kuralları, 8–11 Ekim 2026; kar: sunucu madde 4, 17 Ekim) ---
// Modelin o günkü toplam yağışı ≥ 0,2 mm ve o saatteki yağış ≥ 0,1 mm ise yağış ifadesi; sağanak ayrımı
// o saatin CAPE'iyle (> 500 sağanak, > 1000 gök gürültülü; JMA CAPE vermez → yağmur). O saatin yağışının
// en az yarısı kar ise (taze kar ÷ 0,7 ≥ yağış ÷ 2; Open-Meteo 1 mm su ≈ 0,7 cm kar) yağışın kar karşılığı:
// Kar Yağışlı / Kar Sağanağı / Gök Gürültülü Kar Sağanağı; kar payı %20–50 ise Karla Karışık (13 Kas) (17 Ekim kararı; C1'deki 0,1 cm eşiği 0,1 mm'lik
// hafif kar saatini — 0,07 cm — yakalamadığı için).
// Yağış yoksa MGM bulut sınıfı; gece (20:00–06:00) açık / az / parçalı bulutlu ikonlarında ay.
export const COND_CLASSES = ["Açık", "Az Bulutlu", "Parçalı Bulutlu", "Çok Bulutlu", "Kapalı"];
export const CLASS_ICON = ["clear", "few", "part", "cloud", "over"];
export const DAY_RAIN = 0.2;
export const HOUR_RAIN = 0.1;
export const SNOW_CM_PER_MM = 0.7; // Open-Meteo'nun su eşdeğerinden taze kara çevirme oranı
export const SNOW_SHARE = 0.5; // yağışın en az bu kadarı kar ise kar ifadesi
// Karla karışık (13 Kas 2026, Ali Kemal; WMO 4677: 68/69 yağmur ve kar karışık, 83/84 karla karışık sağanak): saatin
// yağışında kar payı %20 ve üstü, %50 altı → Karla Karışık Yağmurlu / Karla Karışık Sağanak; %20 altı yağmur,
// %50 ve üstü kar. Gök gürültülü kademede karışık ayrı ifade yok (Gök Gürültülü Sağanak Yağış). Şiddet yağıştan (mm).
export const MIX_SHARE = 0.2;

// Yağış ifadeleri: CAPE kademesi (0 yağmur, 1 sağanak, 2 gök gürültülü) × kar. Dilimde en belirgin seçilirken
// kademe önce gelir; aynı kademede kar yağmurdan önce. Terim (25 Ekim, Ali Kemal): "Sağanak Yağış",
// "Gök Gürültülü Sağanak Yağış" ("Sağanak" / "Gök Gürültülü Sağanak" tek başına kullanılmaz).
// Her kademe: [yağmur, kar, karla karışık]; belirginlik yağmur < karışık < kar
const WET = [
  [
    { rank: 11, ic: "rain", text: "Yağmurlu" },
    { rank: 11.5, ic: "snow", text: "Kar Yağışlı" },
    { rank: 11.3, ic: "mix", text: "Karla Karışık Yağmurlu" },
  ],
  [
    { rank: 12, ic: "shower", text: "Sağanak Yağış" },
    { rank: 12.5, ic: "snowshower", text: "Kar Sağanağı" },
    { rank: 12.3, ic: "mixshower", text: "Karla Karışık Sağanak" },
  ],
  [
    { rank: 13, ic: "storm", text: "Gök Gürültülü Sağanak Yağış" },
    { rank: 13.5, ic: "snowstorm", text: "Gök Gürültülü Kar Sağanağı" },
    { rank: 13, ic: "storm", text: "Gök Gürültülü Sağanak Yağış" },
  ],
];
// --- yağış şiddeti (8 Kas 2026, Ali Kemal) ---
// Kaynak MGM "Meteorolojik Hadiselerin Şiddetlerine Ait Sınıflandırma" (12 saat: hafif 1–5 mm, orta 6–20, kuvvetli 21+;
// kar hafif 1–5 cm, kuvvetli 5–20, yoğun 20+). Diğer periyotlar MGM şiddetli yağış süre eğrisinin 12 saate oranlarıyla
// uyarlandı (1 sa × 0,33 · 3 sa × 0,56 · 6 sa × 0,76 · gün × 1,15; hesap SSS 11). Sınırlar yağış (mm) ve kar (cm) için
// aynı: [hafif üst, normal üst]. < 1 (T): ifade yine "Hafif", ikonda bir öğe eksik (MGM'de hafif 1'den başlar).
// Kademe: periyodun toplamı — model saati o saat, dilim dilimin toplamı, gün günün toplamı; ortak tahminde yağış
// verenlerin ortancası. Kar türünde kar (cm), diğerlerinde yağış (mm).
export const INTENSITY = { 1: [1.5, 6.5], 3: [3, 11], 6: [4, 15], 12: [5, 20], 24: [6, 23] };
export const INTENSITY_TRACE = 1;
export function intensityTier(v, hours) {
  if (v == null || !Number.isFinite(v)) return "N";
  const lim = INTENSITY[hours] || INTENSITY[hours <= 1 ? 1 : hours <= 3 ? 3 : hours <= 6 ? 6 : hours <= 12 ? 12 : 24];
  if (v < INTENSITY_TRACE - 1e-9) return "T";
  if (v <= lim[0] + 1e-9) return "L";
  if (v <= lim[1] + 1e-9) return "N";
  return "H";
}
// İfadeler: [T ve L "Hafif", N, H]
const TIER_TEXT = {
  rain: ["Hafif Yağmurlu", "Yağmurlu", "Kuvvetli Yağmurlu"],
  shower: ["Hafif Sağanak Yağış", "Sağanak Yağış", "Kuvvetli Sağanak Yağış"],
  storm: ["Gök Gürültülü Sağanak Yağış", "Gök Gürültülü Sağanak Yağış", "Kuvvetli Gök Gürültülü Sağanak Yağış"],
  snow: ["Hafif Kar", "Kar Yağışlı", "Yoğun Kar Yağışlı"],
  snowshower: ["Hafif Kar Sağanağı", "Kar Sağanağı", "Kuvvetli Kar Sağanağı"],
  snowstorm: ["Gök Gürültülü Kar Sağanağı", "Gök Gürültülü Kar Sağanağı", "Kuvvetli Gök Gürültülü Kar Sağanağı"],
  mix: ["Hafif Karla Karışık Yağmurlu", "Karla Karışık Yağmurlu", "Kuvvetli Karla Karışık Yağmurlu"],
  mixshower: ["Hafif Karla Karışık Sağanak", "Karla Karışık Sağanak", "Kuvvetli Karla Karışık Sağanak"],
};
// İkon adının kademesiz hâli (rainL → rain, snowstormH → snowstorm)
export function baseIc(ic) {
  return String(ic || "").replace(/[TLH]$/, "");
}
// Durumu periyodun miktarına göre kademelendir: mm yağış, cm kar, hours periyot uzunluğu (1 / 3 / 6 / 12 / 24).
// Gök gürültülü türlerde yalnız kuvvetli kademe ayrı (MGM'de hafif yok).
export function withIntensity(c, mm, cm, hours) {
  if (!c || !c.wet) return c;
  const base = baseIc(c.ic);
  const tx = TIER_TEXT[base];
  if (!tx) return c;
  const v = c.snow ? (cm != null ? cm : mm != null ? mm * SNOW_CM_PER_MM : null) : mm;
  const tier = intensityTier(v, hours);
  const storm = base === "storm" || base === "snowstorm";
  const sfx = storm ? (tier === "H" ? "H" : "") : tier === "N" ? "" : tier;
  const text = tier === "H" ? tx[2] : tier === "N" ? tx[1] : tx[0];
  return { ...c, ic: base + sfx, text, tier };
}

// --- sis ve pus (30 Ekim 2026, Ali Kemal) ---
// Görüş mesafesi (visibility, m): yalnız ECMWF, GFS, UKMO ve ICON veriyor (ICON Kasım 2026'dan sonra kalkabilir);
// ARPEGE, GEM, JMA vermez → o modeller sis / pus sayımına girmez, bulut sınıfıyla katılır.
// - Sis ve pus yalnız YAĞIŞ YOKKEN verilir: yağışta görüşü yağış düşürür ve yağış önceliklidir.
// - Model saati: görüş ≤ 1 km (1000 m dahil) Sisli · 1 km üstü ve 5 km altı Puslu · 5 km ve üstü bulut sınıfı.
// - Ortak saat: modellerin en az yarısı yağış veriyorsa yağış (değişmez); değilse GÖRÜŞ VEREN modellerin en az
//   yarısı sisliyse Sisli, sisli + puslu olanlar en az yarısıysa Puslu; uyum görüş veren modeller içindeki oran.
//   Görüş veren model sayısı şart değil (3 modelde 2/3, 2 modelde 1/2 yeter).
// - Gün (06:00–21:00): modelin günü yağışsızsa en az 3 saat sisli → Sisli, en az 3 saat sisli ya da puslu → Puslu;
//   3 saatlik dilimde 1 saat yeter. Sonra modeller saatteki gibi.
// - Belirginlik: Sisli ve Puslu yağış ailesinin altında, Kapalı'nın üstünde (Sisli 6 > Puslu 5 > Kapalı 4).
export const FOG_M = 1000;
export const HAZE_M = 5000;
export const DAY_OBS_H0 = 6;
export const DAY_OBS_H1 = 21;
export const DAY_OBS_HOURS = 3;
// 2 sis · 1 pus · 0 açık · null görüş verisi yok
export function visClass(v) {
  if (v == null) return null;
  return v <= FOG_M + 1e-9 ? 2 : v < HAZE_M ? 1 : 0; // sis ≤ 1 km · pus 1 km üstü, 5 km altı
}
export const OBS = [null, { rank: 5, ic: "haze", text: "Puslu" }, { rank: 6, ic: "fog", text: "Sisli" }];
// İkon (31 Ekim, Ali Kemal: "puslu havada bulutluluk kapalıysa bulut altında 3 çizgi, değilse güneş altında 3 çizgi"):
// Sisli → fog; Puslu → bulut sınıfı Kapalı (% 90–100) ise hazeC (bulut + çizgi), değilse haze (güneş + çizgi), gece hazeN
export function obsIcon(obs, cls, night) {
  if (obs === 2) return "fog";
  if (cls != null && cls >= 4) return "hazeC";
  return night ? "hazeN" : "haze";
}

// --- rüzgar (13 Kas 2026, Ali Kemal: "yağış yoksa bulutluluk yerine fırtına şeklinde esiyor") ---
// Bofor 7 Fırtınamsı Rüzgar, 8 ve üstü Fırtına; ortalama rüzgar (10 m) YA DA hamle bir kademe yukarıdaki Bofor sınırını
// geçerse: Fırtınamsı Rüzgar ortalama ≥ 50 km/s (28 kt) ya da hamle ≥ 62 km/s (34 kt); Fırtına ortalama ≥ 62 km/s
// (34 kt) ya da hamle ≥ 89 km/s (48 kt). Yalnız YAĞIŞ YOKKEN gösterilir (yağış önce); sis / pus ve bulut sınıfının
// önüne geçer. Ortak saat: verisi olan modellerin en az yarısı (Fırtına için Fırtına verenler, değilse Fırtınamsı ya da
// Fırtına verenler); gün: modelin en az 3 saati (sisteki gibi), dilim: 1 saat. Hamle vermeyen modelde (AIFS) yalnız
// ortalama rüzgar.
export const WIND_GALE = 50;
export const GUST_GALE = 62;
export const WIND_STORM = 62;
export const GUST_STORM = 89;
export const WIND = [null, { rank: 7, ic: "windy", text: "Fırtınamsı Rüzgar" }, { rank: 8, ic: "gale", text: "Fırtına" }];
// 0 yok · 1 Fırtınamsı Rüzgar · 2 Fırtına (km/s)
export function windClass(ws, wg) {
  if ((ws != null && ws >= WIND_STORM - 1e-9) || (wg != null && wg >= GUST_STORM - 1e-9)) return 2;
  if ((ws != null && ws >= WIND_GALE - 1e-9) || (wg != null && wg >= GUST_GALE - 1e-9)) return 1;
  return 0;
}
export function windAt(m, i) {
  const s = m.series[i];
  return windClass(numOrNull(s?.wind_speed), numOrNull(s?.wind_gust));
}
// per: [{ wind: 0 | 1 | 2 }] (verisi olan bütün modeller) → { wind, in, n } ya da null
export function windMajority(per) {
  const n = per.length;
  if (!n) return null;
  const st = per.filter((p) => p.wind >= 2).length;
  if (st > 0 && st * 2 >= n) return { wind: 2, in: st, n };
  const ga = per.filter((p) => p.wind >= 1).length;
  if (ga > 0 && ga * 2 >= n) return { wind: 1, in: ga, n };
  return null;
}

// Durumun belirginlik sırası (dilimde ya da günde "en belirgin" seçilirken): yağışsızda bulut sınıfı (0–4), sis / pus
// (5–6), yağışta yukarıdaki sıra. condAt ve consensusCond sonuçlarının ikisiyle de çalışır.
export function condRank(c) {
  if (!c) return -1;
  if (c.wet) {
    const b = baseIc(c.ic);
    for (const tier of WET) for (const w of tier) if (w.ic === b) return w.rank;
    return 11;
  }
  if (c.wind) return WIND[c.wind].rank;
  if (c.obs) return OBS[c.obs].rank;
  return c.cls ?? 0;
}

// Görüş veren modeller içinde sis / pus sayımı (saat, dilim ve gün aynı kural). per: [{ vis: görüş veriyor mu,
// fog: sisli mi, haze: sisli ya da puslu mu }] (yağışlı modeller fog / haze false). null: sis de pus da yok.
export function obsMajority(per) {
  const v = per.filter((p) => p.vis);
  if (!v.length) return null;
  const fog = v.filter((p) => p.fog).length;
  if (fog * 2 >= v.length && fog > 0) return { obs: 2, in: fog, n: v.length };
  const hz = v.filter((p) => p.haze).length;
  if (hz * 2 >= v.length && hz > 0) return { obs: 1, in: hz, n: v.length };
  return null;
}
function capeTier(e) {
  return e != null && e > CAPE_THUNDER ? 2 : e != null && e > CAPE_SHOWER ? 1 : 0;
}
// kind: 0 yağmur · 1 kar · 2 karla karışık (true / false eski çağrılar için kar / yağmur)
function wetCond(e, kind) {
  const k = kind === true ? 1 : kind === false || kind == null ? 0 : kind;
  const w = WET[capeTier(e)][k];
  return { wet: true, snow: k === 1, mix: k === 2 && w.ic !== "storm", ...w };
}

// Kar ortak tahminde (8 Kas 2026, Ali Kemal): "ortak tahminde geçerli olmak üzere; en az 2 model kar hadisesi vermişse kar
// hadisesi hava durumu ikonuna taşınır". Kar ayrı bir çoğunluk aramaz; yağış kararı yağış çoğunluğuyla verilir. Tek
// model kar veriyorsa ortak ikonda kar gösterilmez (o modelin karı yağmur karşılığıyla sayılır); tek model ekranı ve
// model satırları etkilenmez. Karşılaştırılacak tek model varsa 1 yeter.
export const SNOW_MIN_MODELS = 2;
export function snowNeeded(nModels) {
  return Math.min(SNOW_MIN_MODELS, Math.max(1, nModels));
}

// Kar durumunun aynı kademedeki yağmur karşılığı (Kar Yağışlı → Yağmurlu, Kar Sağanağı → Sağanak Yağış,
// Gök Gürültülü Kar Sağanağı → Gök Gürültülü Sağanak Yağış); kar değilse olduğu gibi
export function rainOf(c) {
  if (!c || !c.wet || (!c.snow && !c.mix)) return c;
  const b = baseIc(c.ic);
  for (const tier of WET) if (tier[1].ic === b || tier[2].ic === b) return { ...c, ...tier[0], snow: false, mix: false };
  return { ...c, snow: false, mix: false };
}
// Kar ya da karışık durumun aynı kademedeki karla karışık karşılığı (13 Kas 2026: ortak tahminde kar için 2 model
// yoksa ama kar ya da karışık veren en az 2 model varsa karla karışık); yağmursa null
export function mixOf(c) {
  if (!c || !c.wet || (!c.snow && !c.mix)) return null;
  const b = baseIc(c.ic);
  for (const tier of WET) if (tier[1].ic === b || tier[2].ic === b) return { ...c, ...tier[2], snow: false, mix: tier[2].ic !== "storm" };
  return null;
}

function hourOf(t) {
  const m = /T(\d{2})/.exec(t || "");
  return m ? +m[1] : null;
}

// Modelin her saati için o günün toplam yağışı (TSİ takvim günü); seri başına bir kez hesaplanır.
const DAY_SUMS = new WeakMap();
function daySums(series) {
  let out = DAY_SUMS.get(series);
  if (out) return out;
  out = new Array(series.length).fill(null);
  let i = 0;
  while (i < series.length) {
    const key = String(series[i]?.time || "").slice(0, 10);
    let j = i;
    let sum = 0;
    let any = false;
    while (j < series.length && String(series[j]?.time || "").slice(0, 10) === key) {
      const v = numOrNull(series[j]?.precip_amount);
      if (v != null) {
        sum += v;
        any = true;
      }
      j++;
    }
    for (let k = i; k < j; k++) out[k] = any ? sum : null;
    i = j;
  }
  DAY_SUMS.set(series, out);
  return out;
}

// Gece mi (ay ikonu): seride is_day varsa noktanın gün doğumu / batımından (lib/sun.js, 31 Ekim), yoksa eski sabit
// kural (20:00–05:59)
export function nightAt(s) {
  if (s && (s.is_day === 0 || s.is_day === 1)) return s.is_day === 0;
  const h = hourOf(s?.time);
  return h != null ? h < 6 || h >= 20 : false;
}

// --- ECMWF AIFS (5 Kas 2026, Ali Kemal) ---
// AIFS yalnız 6 saatlik adım üretir (TSİ 03 / 09 / 15 / 21); Open-Meteo saatliğe çevirir (yağış bloğa eşit bölünür,
// bulut ara değerlenir). Saatin durumu, ait olduğu 6 saatlik bloğun bitiş saatindeki (modelin kendi çıktısı) değerlerle
// belirlenir → hadise ikonu blok boyunca tekrar eder (04–09 → 09'un durumu; 22–03 → 03'ün). Gece / gündüz o saatin kendisi.
// CAPE vermediği için sağanak / yağmur ayrımı sağanak payından: bloğun yağışının en az yarısı sağanak (showers) ise
// "Sağanak Yağış", değilse "Yağmurlu"; gök gürültülü ifadesi AIFS'te yok. Bu kendi türüdür (model kartı, tek model).
// Ortak tahminde tür IFS'e göre ayarlanır (lib/consensus.js aifsForConsensus → t_cape / t_snow alanları).
export const AIFS_ID = "ecmwf_aifs025_single";
export const IFS_ID = "ecmwf_ifs";
export const AIFS_SHOWER_SHARE = 0.5;
export const TYPE_CAPE_SHOWER = (CAPE_SHOWER + CAPE_THUNDER) / 2; // "sağanak" kademesini temsil eden değer (750)
// AIFS 6 saatlik blokları TSİ 03–09, 09–15, 15–21, 21–03. Yağış saatin başına yazıldığı için (29 Kas 2026) bloğun
// saatleri 03 … 08 (03.00–09.00); bloğun anlık değerleri (bulut) bitişteki 09 damgasından, yağışı (saatlere eşit
// bölünmüş) bloğun ilk saatinden.
export function aifsBlockEnd(series, i) {
  const h = hourOf(series[i]?.time);
  if (h == null) return i;
  const j = i + 6 - ((h - 3 + 6) % 6);
  return j < series.length && numOrNull(series[j]?.cloud_cover) != null ? j : i;
}
export function aifsBlockStart(series, i) {
  const h = hourOf(series[i]?.time);
  if (h == null) return i;
  const j = i - ((h - 3 + 6) % 6);
  return j >= 0 && numOrNull(series[j]?.precip_amount) != null ? j : i;
}

// Yağış türünü belirleyen CAPE: modelin kendi CAPE'i; AIFS'te sağanak payından; ortak tahminde ayarlanmış
// (t_cape) değer varsa o. null: tür verisi yok (ortancaya girmez → JMA gibi CAPE'siz modeller türü etkilemez).
export function typeCape(m, i) {
  const s = m.series[i];
  if (s && s.t_cape !== undefined) return s.t_cape;
  if (m.id === AIFS_ID) {
    const b = m.series[aifsBlockStart(m.series, i)];
    const r = numOrNull(b?.precip_amount);
    const sh = numOrNull(b?.showers);
    if (r == null || r <= 0 || sh == null) return null;
    return sh >= r * AIFS_SHOWER_SHARE - 1e-9 ? TYPE_CAPE_SHOWER : 0;
  }
  return numOrNull(s?.cape);
}

// Bir modelin bir saatteki durumu: { wet, rank, ic, text, cls? } ya da veri yoksa null
export function condAt(m, i) {
  const s = m.series[i];
  const b = m.id === AIFS_ID ? m.series[aifsBlockEnd(m.series, i)] : s; // AIFS: 6 saatlik bloğun anlık değerleri
  const bp = m.id === AIFS_ID ? m.series[aifsBlockStart(m.series, i)] : s; // AIFS: bloğun yağışı (saatin başına yazılı)
  const c = numOrNull(b?.cloud_cover);
  if (c == null) return null;
  const r = numOrNull(bp?.precip_amount);
  const e = typeCape(m, i);
  const ds = daySums(m.series)[i];
  const vc = visClass(numOrNull(b?.visibility));
  if (ds != null && ds >= DAY_RAIN - 1e-9 && r != null && r >= HOUR_RAIN - 1e-9) {
    const sf = numOrNull(bp?.snowfall);
    // Kar payı: taze kar (cm) ÷ 0,7 = kar suyu (mm) ÷ saatin yağışı (mm)
    const share = sf != null && sf > 0 ? sf / SNOW_CM_PER_MM / r : 0;
    const kind =
      s && s.t_snow !== undefined
        ? s.t_snow === true ? 1 : s.t_snow === "mix" ? 2 : 0
        : share >= SNOW_SHARE - 1e-9 ? 1 : share >= MIX_SHARE - 1e-9 ? 2 : 0;
    // Şiddet kademesi o saatin kendi miktarından (AIFS'te 6 saatlik blok saatlere eşit bölünmüş değer)
    return withIntensity({ ...wetCond(e, kind), vis: vc }, numOrNull(s?.precip_amount), numOrNull(s?.snowfall), 1);
  }
  const o = cloudClass(c);
  const night = nightAt(s);
  // Rüzgar (13 Kas): yağışsız saatte Fırtınamsı Rüzgar / Fırtına; sis / pus ve bulutun önünde
  const wk = windAt(m, i);
  if (wk) return { wet: false, rank: WIND[wk].rank, cls: o, wind: wk, vis: vc, ic: WIND[wk].ic, text: WIND[wk].text };
  // Sis / pus (30 Ekim): yağışsız saatte görüş ≤ 1 km Sisli, 1–5 km Puslu (gece ay ikonu: hazeN); cls bulut sınıfı kalır
  if (vc) return { wet: false, rank: OBS[vc].rank, cls: o, obs: vc, vis: vc, ic: obsIcon(vc, o, night), text: OBS[vc].text };
  return { wet: false, rank: o, cls: o, vis: vc, ic: CLASS_ICON[o] + (night && o < 3 ? "N" : ""), text: COND_CLASSES[o] };
}

// Dilimdeki en belirgin durum (+ hangi saatte olduğu): yağış bulut sınıfından önce, bulutta daha kapalı olan
export function slotCond(m, s0, step) {
  let best = null;
  const n = m.series.length;
  for (let i = s0; i < s0 + step && i < n; i++) {
    const c = condAt(m, i);
    if (c && (!best || c.rank > best.rank)) best = { ...c, i };
  }
  // Yağışlı dilimin şiddet kademesi dilimin toplamından (8 Kas 2026)
  if (best && best.wet && step > 1) {
    let mm = null;
    let cm = null;
    for (let i = s0; i < s0 + step && i < n; i++) {
      const r = numOrNull(m.series[i]?.precip_amount);
      const f = numOrNull(m.series[i]?.snowfall);
      if (r != null) mm = (mm ?? 0) + r;
      if (f != null) cm = (cm ?? 0) + f;
    }
    best = { ...withIntensity(best, mm, cm, step), i: best.i };
  }
  return best;
}

// Hava durumu uyumu: modellerin en az yarısı yağış veriyorsa yağış verenlerin oranı, değilse ortanca bulut
// sınıfındaki modellerin oranı — o saatte verisi olan BÜTÜN modeller bulut sınıfıyla sayılır, azınlıkta kalan yağış
// veren model de (Ali Kemal, 26 Ekim: 31 Ekim 09:00'da GFS %100 bulut + 0,2 mm Kapalı'da sayılmıyordu, uyum %25
// çıkıyordu). Verisi olmayan model hiç sayılmaz.
export function weatherAgreement(models, i) {
  const per = models.map((m) => ({ c: condAt(m, i), k: cloudClass(numOrNull(m.series[i]?.cloud_cover)) })).filter((p) => p.c);
  const cs = per.map((p) => p.c);
  if (cs.length < 2) return { level: "na", rank: -1, i };
  const wet = cs.filter((c) => c.wet).length;
  let pct;
  let inn;
  let mode;
  if (wet >= cs.length / 2) {
    pct = wet / cs.length;
    inn = wet;
    mode = "yağış";
  } else {
    // Rüzgar (13 Kas): verisi olan modeller içinde
    const wm = windMajority(models.filter((m) => condAt(m, i)).map((m) => ({ wind: windAt(m, i) })));
    if (wm) {
      const p2 = wm.in / wm.n;
      return { level: levelOf(p2), rank: 1 - p2, pct: p2, inClass: wm.in, n: wm.n, mode: WIND[wm.wind].text, wind: wm.wind, i };
    }
    // Sis / pus (30 Ekim): görüş veren modeller içinde; değilse bulut sınıfı
    const ob = obsMajority(cs.map((c) => ({ vis: c.vis != null, fog: !c.wet && c.obs === 2, haze: !c.wet && c.obs >= 1 })));
    if (ob) {
      const p2 = ob.in / ob.n;
      return { level: ob.n < 2 ? "na" : levelOf(p2), rank: ob.n < 2 ? -1 : 1 - p2, pct: p2, inClass: ob.in, n: ob.n, mode: OBS[ob.obs].text, obs: ob.obs, i };
    }
    const mc = midClass(per.map((p) => p.k));
    inn = per.filter((p) => p.k === mc).length;
    pct = inn / cs.length;
    mode = COND_CLASSES[mc];
  }
  return { level: levelOf(pct), rank: 1 - pct, pct, inClass: inn, n: cs.length, mode, i };
}

// 3 / 6 / 12 saatlik dilimin hava durumu uyumu (Ali Kemal, 26 Ekim: "dilime taşıdığın ikonun uyumuna bakılsın"):
// sütundaki ikonlar — her modelin dilim durumu (slotCond, dilimde en belirgin). Modellerin en az yarısının dilimi
// yağışlıysa yağış verenlerin oranı; değilse modellerin dilimdeki en kapalı bulut sınıflarının ortancası ve o sınıftaki
// modellerin oranı (yağışlı azınlık da bulut sınıfıyla). Dilimde verisi olmayan model sayılmaz.
export function slotWeatherAgreement(models, s0, step) {
  const per = [];
  for (const m of models) {
    const sc = slotCond(m, s0, step);
    if (!sc) continue;
    let k = null;
    for (let i = s0; i < s0 + step && i < m.series.length; i++) {
      const c = numOrNull(m.series[i]?.cloud_cover);
      if (c != null) k = Math.max(k ?? 0, cloudClass(c));
    }
    let vis = false;
    for (let i = s0; i < s0 + step && i < m.series.length; i++) if (numOrNull(m.series[i]?.visibility) != null) vis = true;
    let wind = 0;
    for (let i = s0; i < s0 + step && i < m.series.length; i++) wind = Math.max(wind, windAt(m, i));
    per.push({ wet: sc.wet, k, vis, obs: sc.wet ? 0 : sc.obs || 0, wind });
  }
  const n = per.length;
  if (n < 2) return { level: "na", rank: -1, i: s0, n };
  const wet = per.filter((p) => p.wet).length;
  let inn;
  let mode;
  if (wet >= n / 2) {
    inn = wet;
    mode = "yağış";
  } else {
    // Rüzgar (13 Kas): dilimde 1 saat yeter
    const wm = windMajority(per);
    if (wm) {
      const p2 = wm.in / wm.n;
      return { level: levelOf(p2), rank: 1 - p2, pct: p2, inClass: wm.in, n: wm.n, mode: WIND[wm.wind].text, wind: wm.wind, i: s0, slot: step };
    }
    // Sis / pus (30 Ekim): dilimde 1 sisli / puslu saat yeter; görüş veren modeller içinde
    const ob = obsMajority(per.map((p) => ({ vis: p.vis, fog: p.obs === 2, haze: p.obs >= 1 })));
    if (ob) {
      const p2 = ob.in / ob.n;
      return { level: ob.n < 2 ? "na" : levelOf(p2), rank: ob.n < 2 ? -1 : 1 - p2, pct: p2, inClass: ob.in, n: ob.n, mode: OBS[ob.obs].text, obs: ob.obs, i: s0, slot: step };
    }
    const mc = midClass(per.map((p) => p.k));
    inn = per.filter((p) => p.k === mc).length;
    mode = COND_CLASSES[mc];
  }
  const pct = inn / n;
  return { level: levelOf(pct), rank: 1 - pct, pct, inClass: inn, n, mode, i: s0, slot: step };
}

// Dilimin sınıf uyumu, dilim ortalamasından (bulutluluk tablosunda hücre dilim ortalaması): her modelin dilimdeki
// değerlerinin ortalamasının sınıfı; ortanca sınıftaki modellerin oranı.
export function slotClassAgreement(models, s0, step, key, classFn) {
  const pts = [];
  for (const m of models) {
    let a = 0;
    let c = 0;
    for (let i = s0; i < s0 + step && i < m.series.length; i++) {
      const v = numOrNull(m.series[i]?.[key]);
      if (v != null) {
        a += v;
        c++;
      }
    }
    if (c) pts.push({ m, v: a / c });
  }
  if (pts.length < 2) return { level: "na", rank: -1, n: pts.length, i: s0 };
  const mode = midClass(pts.map((p) => classFn(p.v)));
  const inClass = pts.filter((p) => classFn(p.v) === mode).length;
  const pct = inClass / pts.length;
  return { level: levelOf(pct), rank: 1 - pct, pct, inClass, mode, n: pts.length, i: s0, pts, slot: step };
}

// ---------------------------------------------------------------------------
// Mobil Sayfa 1 kuralları (ortanca + uyum çubukları; V04 P2, V05 B4) — /api/v1 ortak özeti kullanır.
// Uyum oranı { pct, in, n }: pct = in / n; n < 2 ise pct null (karşılaştıracak model yok).
// ---------------------------------------------------------------------------
function share(inn, n) {
  return { pct: n < 2 ? null : inn / n, in: inn, n };
}

// Bant: ortanca ± genişlik/2 içine düşen modellerin oranı (ör. sıcaklık 2 °C, nem 10 puan, kar kalınlığı 5 cm)
export function bandAgreement(values, width) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return share(0, v.length);
  const m = median(v);
  return share(v.filter((x) => Math.abs(x - m) <= width / 2 + 1e-9).length, v.length);
}

// Eşik: eşiği aşan (yağış / kar veren) modellerin oranı (ör. günlük yağış ≥ 0,2 mm, taze kar ≥ 0,07 cm)
export function thresholdAgreement(values, threshold) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return share(0, v.length);
  return share(v.filter((x) => x >= threshold - 1e-9).length, v.length);
}

// Yönlerin vektör ortalaması (derece); yönler birbirini götürüyorsa null
export function dirMean(dirs) {
  const v = dirs.filter((d) => d != null);
  if (!v.length) return null;
  let x = 0;
  let y = 0;
  v.forEach((d) => {
    x += Math.sin((d * Math.PI) / 180);
    y += Math.cos((d * Math.PI) / 180);
  });
  if (Math.hypot(x, y) < 1e-6) return null;
  return ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360;
}

// Sayfa 1 rüzgar: ortanca hızın ± 5 kt'u ve ortalama yönün ± 45°'si içindeki modellerin oranı
// (3 kt altındaki rüzgarda yön sayılmaz)
export const WIND_BAND_KT = 5;
export const WIND_BAND_DIR = 45;
export function windBandAgreement(models, i) {
  const pts = models
    .map((m) => {
      const spd = numOrNull(m.series[i]?.wind_speed);
      return spd == null ? null : { kt: spd * KN_PER_KMH, d: numOrNull(m.series[i]?.wind_direction) };
    })
    .filter(Boolean);
  if (pts.length < 2) return share(0, pts.length);
  const mk = median(pts.map((p) => p.kt));
  const md = dirMean(pts.filter((p) => p.kt >= WIND_CALM_KT).map((p) => p.d));
  const inn = pts.filter(
    (p) =>
      Math.abs(p.kt - mk) <= WIND_BAND_KT + 1e-9 &&
      (p.kt < WIND_CALM_KT || md == null || p.d == null || angleDiff(p.d, md) <= WIND_BAND_DIR)
  ).length;
  return share(inn, pts.length);
}

// Ortak durum (V05 B4): modellerin en az yarısı yağış veriyorsa yağış ifadesi — türü yağış veren modellerin
// CAPE ortancasından (> 500 sağanak, > 1000 gök gürültülü); en az 2 model kar veriyorsa kar karşılığı (8 Kas 2026;
// önceden yağış verenlerin yarısı aranıyordu). Değilse modellerin ortanca bulut sınıfı.
// Uyum weatherAgreement ile aynı: yağışta yağış verenlerin, yağışsızda o bulut sınıfındaki modellerin oranı (yağış
// veren azınlık da bulut sınıfıyla sayılır; 26 Ekim).
export function consensusCond(models, i) {
  const per = models.map((m) => ({ m, c: condAt(m, i) })).filter((p) => p.c);
  if (!per.length) return null;
  const wet = per.filter((p) => p.c.wet);
  if (wet.length >= per.length / 2) {
    // Tür CAPE'i yalnız verisi olan modellerden (5 Kas: olmayan değer ortancaya girmez; önceden CAPE'siz model 0 sayılıp
    // ifadeyi "Yağmurlu"ya çekiyordu — JMA). Hiçbirinde yoksa Yağmurlu.
    const capes = wet.map((p) => typeCape(p.m, i)).filter((v) => v != null);
    const cape = capes.length ? median(capes) : null;
    // Kar en az 2 modelle (8 Kas); 13 Kas: kar için yetmiyorsa kar ya da karla karışık veren en az 2 model → karışık
    const need = snowNeeded(per.length);
    const nSnow = wet.filter((p) => p.c.snow).length;
    const nMix = wet.filter((p) => p.c.snow || p.c.mix).length;
    const kind = nSnow >= need ? 1 : nMix >= need ? 2 : 0;
    const w = wetCond(cape, kind);
    return { ic: w.ic, text: w.text, wet: true, snow: w.snow, mix: w.mix, agree: share(wet.length, per.length) };
  }
  // Rüzgar (13 Kas): verisi olan modellerin en az yarısı (yağışlı model de rüzgarıyla sayılır)
  const wm = windMajority(per.map((p) => ({ wind: windAt(p.m, i) })));
  if (wm) {
    const kw = midClass(per.map((p) => cloudClass(numOrNull(p.m.series[i]?.cloud_cover))));
    return { ic: WIND[wm.wind].ic, text: WIND[wm.wind].text, wet: false, wind: wm.wind, cls: kw, agree: share(wm.in, wm.n) };
  }
  // Sis / pus (30 Ekim): görüş veren modellerin en az yarısı; uyum görüş verenler içindeki oran
  const ob = obsMajority(per.map((p) => ({ vis: p.c.vis != null, fog: !p.c.wet && p.c.obs === 2, haze: !p.c.wet && p.c.obs >= 1 })));
  if (ob) {
    const nt = nightAt(per[0].m.series[i]);
    // Puslu ikonu modellerin ortanca bulut sınıfına göre (Kapalı → bulut + çizgi)
    const kk = midClass(per.map((p) => cloudClass(numOrNull(p.m.series[i]?.cloud_cover))));
    return { ic: obsIcon(ob.obs, kk, nt), text: OBS[ob.obs].text, wet: false, obs: ob.obs, agree: share(ob.in, ob.n) };
  }
  const k = midClass(per.map((p) => cloudClass(numOrNull(p.m.series[i]?.cloud_cover))));
  const night = nightAt(per[0].m.series[i]);
  const inn = per.filter((p) => cloudClass(numOrNull(p.m.series[i]?.cloud_cover)) === k).length;
  return {
    ic: CLASS_ICON[k] + (night && k < 3 ? "N" : ""),
    text: COND_CLASSES[k],
    wet: false,
    cls: k,
    agree: share(inn, per.length),
  };
}
