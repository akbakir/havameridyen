// Widget ikon adları: lib/wxicons.js adı → widget görsel adı (Android drawable ve iOS imageset; eski adlar korunur)
export const NAMES = {
  clear: "wx_sun",
  clearN: "wx_moon",
  few: "wx_sun_few",
  fewN: "wx_moon_few",
  part: "wx_sun_cloud",
  partN: "wx_moon_cloud",
  cloud: "wx_cloud",
  over: "wx_overcast",
  // Yağış 4 şiddet kademeli (8 Kas 2026): T < 1 · L hafif · normal · H kuvvetli (eski adlar normal ve hafifte korunur)
  rainT: "wx_rain_trace",
  rainL: "wx_rain_light",
  rain: "wx_rain",
  rainH: "wx_rain_strong",
  showerT: "wx_shower_trace",
  showerL: "wx_shower_light",
  shower: "wx_rain_heavy",
  showerH: "wx_shower_strong",
  storm: "wx_storm",
  stormH: "wx_storm_strong",
  snowT: "wx_snow_trace",
  snowL: "wx_snow_light",
  snow: "wx_snow",
  snowH: "wx_snow_strong",
  snowshowerT: "wx_snowshower_trace",
  snowshowerL: "wx_snowshower_light",
  snowshower: "wx_snow_heavy",
  snowshowerH: "wx_snowshower_strong",
  // Karla karışık (13 Kas 2026)
  mixT: "wx_mix_trace",
  mixL: "wx_mix_light",
  mix: "wx_mix",
  mixH: "wx_mix_strong",
  mixshowerT: "wx_mixshower_trace",
  mixshowerL: "wx_mixshower_light",
  mixshower: "wx_mixshower",
  mixshowerH: "wx_mixshower_strong",
  snowstorm: "wx_snow_storm",
  snowstormH: "wx_snow_storm_strong",
  windy: "wx_windy", // 13 Kas 2026: Fırtınamsı Rüzgar
  gale: "wx_gale", // Fırtına
  fog: "wx_fog", // 30 Ekim: Sisli
  haze: "wx_haze", // Puslu (gündüz)
  hazeN: "wx_haze_night", // Puslu (gece)
  hazeC: "wx_haze_cloud", // Puslu + Kapalı (31 Ekim)
};
