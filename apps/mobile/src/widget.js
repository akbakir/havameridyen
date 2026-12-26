// Ana ekran widget'ına köprü (widget1). Widget uygulamada son bakılan konumu gösterir: konum değişince (ve uygulama
// her açıldığında) yerel HmWidget eklentisine bildirilir; eklenti gerekirse yeni veriyi çekip widget'ları yeniden
// çizer (Android: android/app/src/main/java/com/havameridyen/app/widget · iOS: ios/App/App/HmWidgetPlugin.swift ve
// ios/App/HavameridyenWidget). Tarayıcıda (npm run dev) hiçbir şey yapmaz.

import { Capacitor, registerPlugin } from "@capacitor/core";
import { watchFavorite } from "./api";

const HmWidget = registerPlugin("HmWidget");
let last = "";

export function syncWidgetPlace(place) {
  if (!place || !Number.isFinite(place.lat) || !Number.isFinite(place.lon)) return;
  const pf = Capacitor.getPlatform();
  if (pf !== "android" && pf !== "ios") return;
  const key = `${place.name}|${place.lat}|${place.lon}`;
  if (key === last) return;
  last = key;
  // Araç takımında yer dar: "Konumum · İzmit" yerine "İzmit" (26 Ara 2026)
  const name = String(place.name || "").replace(/^Konumum · /, "");
  HmWidget.setPlace({ name, lat: place.lat, lon: place.lon })
    .catch(() => {})
    .then(() => syncWidgetData(place));
}

// Widget'ın verisi uygulamadakiyle aynı olsun (25 Ara 2026): uygulama açılınca ve ön plana gelince favori kartının
// yanıtı (aynı adres: 5 gün, varsayılan 5 model) widget'a verilir. Eklenti yalnız elindekinden yeniyse kullanır.
let stop = null;
export function syncWidgetData(place) {
  if (!place || !Capacitor.isNativePlatform()) return;
  if (stop) stop();
  stop = watchFavorite(place.lat, place.lon, (r) => {
    if (r._stale || !r.generated_at || !r.consensus) return;
    const pick = (x, keys) => Object.fromEntries(keys.map((k) => [k, k === "cond" ? x.cond || null : { v: x[k]?.v ?? null }]));
    const c = r.consensus;
    const json = JSON.stringify({
      timezone: r.timezone,
      generated_at: r.generated_at,
      time: r.time.slice(0, 96),
      consensus: {
        hourly: c.hourly.slice(0, 96).map((x) => pick(x, ["temp", "cond"])),
        daily: c.daily.map((x) => ({ date: x.date, ...pick(x, ["temp_max", "temp_min", "precip_total", "cond"]) })),
        slots3: (c.slots3 || []).slice(0, 32).map((x) => ({ start: x.start, ...pick(x, ["precip", "cond"]) })),
      },
    });
    HmWidget.setData({ lat: place.lat, lon: place.lon, generatedAt: r.generated_at, json }).catch(() => {});
  });
}
