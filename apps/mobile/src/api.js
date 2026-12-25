// Sunucu istemcisi. Uygulama Open-Meteo'yu doğrudan çağırmaz; bütün istekler havameridyen sunucusundan ve
// önbelleğinden geçer (/api/v1). Geliştirmede (npm run dev) istekler Vite üzerinden yerel Next sunucusuna
// aktarılır (vite.config.js).

import { MODELS } from "@lib/forecast";

export const API_BASE = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? "" : "https://www.havameridyen.com");
export const ALL_MODEL_IDS = MODELS.map((m) => m.id);
export const FORECAST_DAYS = 16; // 29 Ekim (Ali Kemal: "16 GÜNE UZATALIM"): Saatlik ve Modeller de 16 gün

const memo = new Map(); // aynı oturumda 10 dakika
const TTL = 10 * 60 * 1000;

// Aynı adres aynı anda iki kez istenirse tek istek gider (29 Ekim: Saatlik de 16 gün olunca günlük sayfanın
// 16 günlük isteğiyle aynı adres)
// Çevrimdışı yedek (31 Ekim, eksikler turu): son başarılı tahmin yanıtları cihazda saklanır (en çok 4 adres, en çok
// 3 gün). Bağlantı yokken ya da sunucu yanıt vermezken saklanan yanıt döner; _stale alanı kayıt zamanıdır (ms) ve
// uygulama "Çevrimdışı · son veri …" notu gösterir. Yer arama ve yer adı saklanmaz.
const OFF_KEY = "hm_off";
const OFF_MAX = 4;
const OFF_AGE = 3 * 24 * 3600e3;
function offSave(path, data) {
  // LI parçası (part=li) çevrimdışı saklanmaz: 4 yerlik alanı temel tahminlerden yemesin
  if (!path.startsWith("/api/v1/forecast") || path.includes("part=li")) return;
  try {
    const idx = JSON.parse(localStorage.getItem(OFF_KEY) || "[]").filter((p) => p !== path);
    idx.unshift(path);
    for (const old of idx.splice(OFF_MAX)) localStorage.removeItem(OFF_KEY + ":" + old);
    localStorage.setItem(OFF_KEY + ":" + path, JSON.stringify({ at: Date.now(), data }));
    localStorage.setItem(OFF_KEY, JSON.stringify(idx));
  } catch {
    // depolama dolu ya da kapalı: yedeksiz devam
  }
}
function offLoad(path) {
  try {
    const o = JSON.parse(localStorage.getItem(OFF_KEY + ":" + path) || "null");
    if (o && o.data && Date.now() - o.at < OFF_AGE) return { ...o.data, _stale: o.at };
  } catch {
    // okunamadı
  }
  return null;
}

// fresh (8 Kas 2026, yenileme): uygulama içi 10 dakikalık kopya atlanır ve tarayıcı önbelleğine bakılmaz; yeni yanıt
// yine memo'ya yazılır (aynı adresi hemen isteyen 16 günlük görünüm ikinci istek atmasın)
async function getJson(path, fresh = false) {
  const hit = memo.get(path);
  if (!fresh && hit && Date.now() - hit.at < TTL) return hit.p;
  const p = fetch(API_BASE + path, fresh ? { cache: "no-store" } : undefined)
    .then((r) => {
      if (!r.ok) throw new Error(`${r.status}`);
      return r.json();
    })
    .then((d) => {
      offSave(path, d);
      return d;
    })
    .catch((e) => {
      const o = offLoad(path);
      if (o) {
        memo.delete(path); // bağlantı gelince yeniden denensin
        return o;
      }
      throw e;
    });
  memo.set(path, { at: Date.now(), p });
  p.catch(() => memo.delete(path));
  return p;
}

// Sunucunun kanonik adresiyle aynı yazım (koordinat 2 ondalık, modeller sabit sırada): yönlendirme (308)
// olmadan doğrudan CDN önbelleğine düşer.
export function forecastPath(lat, lon, days = FORECAST_DAYS, ids = ALL_MODEL_IDS) {
  const order = ALL_MODEL_IDS.filter((id) => ids.includes(id));
  return `/api/v1/forecast?lat=${lat.toFixed(2)}&lon=${lon.toFixed(2)}&days=${days}&models=${order.join(",")}`;
}

// Bütün modeller bir kerede istenir; model seçimi ve ortanca + uyum uygulamada hesaplanır (lib/consensus.js).
export const fetchForecast = (lat, lon, fresh = false) => getJson(forecastPath(lat, lon), fresh);

// Sayfa 3 "16 gün": yalnız o görünüm açılınca, bütün modeller 16 gün
export const fetchForecast16 = (lat, lon, fresh = false) => getJson(forecastPath(lat, lon, 16), fresh);

// Hesaplanan LI (5 Kas, hız): temel tahminle aynı anda istenir, gelince modellere eklenir (data.js mergeLi)
export const fetchLi = (lat, lon, days = FORECAST_DAYS, fresh = false) => getJson(forecastPath(lat, lon, days) + "&part=li", fresh);

// Favori kartı: beş modelin ortak tahmini (site favorileri ve widget'la aynı adres: 5 gün, varsayılan 5 model)
export const FAV_MODEL_IDS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless"];
export const fetchFavorite = (lat, lon, fresh = false) => getJson(forecastPath(lat, lon, 5, FAV_MODEL_IDS), fresh);

// Sunucu (CDN) 1 saati dolan yanıtı ilk isteyene eski haliyle verip yenisini arka planda hazırlar (stale-while-
// revalidate). 25 Ara 2026: favori kartı ile widget bu yüzden farklı yağış gösterdi. Eski kopya hemen gösterilir,
// birkaç saniye sonra bir kez daha istenir. cb(yanıt) bir ya da iki kez çağrılır; iptal işlevi döner.
const OLD_COPY = 65 * 60 * 1000;
export const isOldCopy = (r) => !r?._stale && Date.now() - Date.parse(r?.generated_at || 0) > OLD_COPY;
export function watchFavorite(lat, lon, cb, onError) {
  let live = true;
  let timer = null;
  fetchFavorite(lat, lon)
    .then((r) => {
      if (!live) return;
      cb(r);
      if (!isOldCopy(r)) return;
      timer = setTimeout(() => {
        fetchFavorite(lat, lon, true)
          .then((n) => live && !n._stale && Date.parse(n.generated_at) > Date.parse(r.generated_at) && cb(n))
          .catch(() => {});
      }, 6000);
    })
    .catch(() => live && onError && onError());
  return () => {
    live = false;
    clearTimeout(timer);
  };
}

export async function searchLocations(q) {
  const d = await getJson(`/api/v1/locations?q=${encodeURIComponent(q.trim())}`);
  return d.results || [];
}

// "Konumumu kullan": koordinattan ilçe / il adı (sunucu /api/v1/reverse, OpenStreetMap). 9 sn içinde gelmezse null.
export async function reverseName(lat, lon) {
  try {
    const ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const t = setTimeout(() => ctl && ctl.abort(), 9000);
    const r = await fetch(`${API_BASE}/api/v1/reverse?lat=${lat.toFixed(2)}&lon=${lon.toFixed(2)}`, ctl ? { signal: ctl.signal } : undefined);
    clearTimeout(t);
    if (!r.ok) return null;
    const d = await r.json();
    return d && d.name ? { name: d.name, admin1: d.admin1 || null } : null;
  } catch {
    return null;
  }
}
