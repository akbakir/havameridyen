// Uygulama ikonları ve gökyüzü renkleri (Prototip 9). Durum ifadesinin kuralları web ile ortak
// (lib/agreement.js condAt / consensusCond); burada yalnız o sonucun ekrandaki görünüşü seçilir.
import { wxSvg, wxSvgVivid } from "@lib/wxicons";
import { skyPhase, sunTimes } from "@lib/sun";

// Gökyüzü evresi ve ay ikonu (31 Ekim): bakılan konumun bugünkü gün doğumu / batımından (lib/sun.js). App konum
// değişince setSunPlace çağırır; 16 gün içinde birkaç dakikalık kayma yok sayılır.
let SUN = null;
let SUN_KEY = "";
export function sunOf(lat, lon) {
  return sunTimes(lat, lon, new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10));
}
export const currentSun = () => SUN;
export function setSunPlace(lat, lon) {
  const today = new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10);
  const k = `${lat},${lon},${today}`;
  if (k === SUN_KEY) return;
  SUN_KEY = k;
  SUN = sunTimes(lat, lon, today);
}

// Hava ikonları lib/wxicons.js'ten: site ve widget'larla ortak 16 ikon (26 Ekim). Adlar lib/agreement.js ic adlarıdır
// (clear, few, part + gece "N"; cloud, over; rain, rainL, shower, showerL, storm, snow, snowshower, snowstorm;
// 30 Ekim: fog, haze, hazeN; 31 Ekim: hazeC — puslu ve kapalı);
// wxSvg(ad) tam SVG metnini verir, bilinmeyen ad → Çok Bulutlu.
// 25 Ara 2026: iOS widget'larıyla aynı canlı renkler (gri ve kum rengi yok); ışıma ikonun arkasında (solda)
export const SKY = {
  "day-clear": "radial-gradient(circle 200px at 62px 66px,rgba(120,215,255,.75) 0%,rgba(120,215,255,0) 100%),linear-gradient(180deg,#0A5CB8,#2A8FE0)",
  "day-cloud": "radial-gradient(circle 200px at 62px 66px,rgba(150,205,255,.75) 0%,rgba(150,205,255,0) 100%),linear-gradient(180deg,#1D60AE,#3A80C6)",
  "dawn-clear": "radial-gradient(circle 200px at 62px 66px,rgba(255,176,226,.75) 0%,rgba(255,176,226,0) 100%),linear-gradient(180deg,#2A7BD0,#4F8BD2 55%,#8088CC)",
  "dawn-cloud": "radial-gradient(circle 200px at 62px 66px,rgba(255,176,226,.75) 0%,rgba(255,176,226,0) 100%),linear-gradient(180deg,#2A6FBE,#4A7FC4 55%,#747FC0)",
  "dusk-clear": "radial-gradient(circle 200px at 62px 66px,rgba(255,158,214,.75) 0%,rgba(255,158,214,0) 100%),linear-gradient(180deg,#2F62BD,#5B78C8 55%,#9480C4)",
  "dusk-cloud": "radial-gradient(circle 200px at 62px 66px,rgba(255,158,214,.75) 0%,rgba(255,158,214,0) 100%),linear-gradient(180deg,#2C58A8,#5068B4 55%,#7C72B4)",
  "night-clear": "radial-gradient(circle 200px at 62px 66px,rgba(120,150,255,.75) 0%,rgba(120,150,255,0) 100%),linear-gradient(180deg,#050F33,#1C46A0)",
  "night-cloud": "linear-gradient(180deg,#0A1740,#274F9E)",
  "rain": "linear-gradient(180deg,#0D3F86,#2F7CC8)",
  "nodata": "linear-gradient(180deg,#24507F,#3F74A8)",
  "snow": "radial-gradient(circle 200px at 62px 66px,rgba(190,225,255,.75) 0%,rgba(190,225,255,0) 100%),linear-gradient(180deg,#2459AE,#3F7CCC)",
  "overcast": "linear-gradient(180deg,#1F5590,#3F7FBC)",
  "fog": "radial-gradient(circle 200px at 62px 66px,rgba(170,230,250,.75) 0%,rgba(170,230,250,0) 100%),linear-gradient(180deg,#1F6388,#3B84A6)",
  // Gece (25 Ara): yağışlı, kapalı ve sisli gökyüzü de kararır
  "rain-n": "linear-gradient(180deg,#071A3F,#16407A)",
  "snow-n": "radial-gradient(circle 200px at 62px 66px,rgba(150,185,255,.5) 0%,rgba(150,185,255,0) 100%),linear-gradient(180deg,#0E2356,#2A4F96)",
  "overcast-n": "linear-gradient(180deg,#0D2242,#23477A)",
  "fog-n": "radial-gradient(circle 200px at 62px 66px,rgba(120,190,220,.45) 0%,rgba(120,190,220,0) 100%),linear-gradient(180deg,#0B2C40,#1C5670)",
};
// Küçük kareler (saat şeridi, model kartı): ışıma kareyle orantılı
export const SKY_S = {
  "day-clear": "radial-gradient(circle at 14% 34%,rgba(120,215,255,.75) 0%,rgba(120,215,255,0) 46%),linear-gradient(180deg,#0A5CB8,#2A8FE0)",
  "day-cloud": "radial-gradient(circle at 14% 34%,rgba(150,205,255,.75) 0%,rgba(150,205,255,0) 46%),linear-gradient(180deg,#1D60AE,#3A80C6)",
  "dawn-clear": "radial-gradient(circle at 14% 34%,rgba(255,176,226,.75) 0%,rgba(255,176,226,0) 46%),linear-gradient(180deg,#2A7BD0,#4F8BD2 55%,#8088CC)",
  "dawn-cloud": "radial-gradient(circle at 14% 34%,rgba(255,176,226,.75) 0%,rgba(255,176,226,0) 46%),linear-gradient(180deg,#2A6FBE,#4A7FC4 55%,#747FC0)",
  "dusk-clear": "radial-gradient(circle at 14% 34%,rgba(255,158,214,.75) 0%,rgba(255,158,214,0) 46%),linear-gradient(180deg,#2F62BD,#5B78C8 55%,#9480C4)",
  "dusk-cloud": "radial-gradient(circle at 14% 34%,rgba(255,158,214,.75) 0%,rgba(255,158,214,0) 46%),linear-gradient(180deg,#2C58A8,#5068B4 55%,#7C72B4)",
  "night-clear": "radial-gradient(circle at 14% 34%,rgba(120,150,255,.75) 0%,rgba(120,150,255,0) 46%),linear-gradient(180deg,#050F33,#1C46A0)",
  "night-cloud": "linear-gradient(180deg,#0A1740,#274F9E)",
  "rain": "linear-gradient(180deg,#0D3F86,#2F7CC8)",
  "nodata": "linear-gradient(180deg,#24507F,#3F74A8)",
  "snow": "radial-gradient(circle at 14% 34%,rgba(190,225,255,.75) 0%,rgba(190,225,255,0) 46%),linear-gradient(180deg,#2459AE,#3F7CCC)",
  "overcast": "linear-gradient(180deg,#1F5590,#3F7FBC)",
  "fog": "radial-gradient(circle at 14% 34%,rgba(170,230,250,.75) 0%,rgba(170,230,250,0) 46%),linear-gradient(180deg,#1F6388,#3B84A6)",
  // Gece (25 Ara): yağışlı, kapalı ve sisli gökyüzü de kararır
  "rain-n": "linear-gradient(180deg,#071A3F,#16407A)",
  "snow-n": "radial-gradient(circle at 14% 34%,rgba(150,185,255,.5) 0%,rgba(150,185,255,0) 46%),linear-gradient(180deg,#0E2356,#2A4F96)",
  "overcast-n": "linear-gradient(180deg,#0D2242,#23477A)",
  "fog-n": "radial-gradient(circle at 14% 34%,rgba(120,190,220,.45) 0%,rgba(120,190,220,0) 46%),linear-gradient(180deg,#0B2C40,#1C5670)",
};

export const CLS_TXT = ["Açık", "Az Bulutlu", "Parçalı Bulutlu", "Çok Bulutlu", "Kapalı"];
export const CLS_RNG = ["% 0–10", "% 10–30", "% 30–50", "% 50–90", "% 90–100"];

// cond: condAt / consensusCond sonucu ({ text, ic, wet, snow }); h: saat (0–23)
// sun: { rise, set } (yoksa bakılan konumun bugünkü değeri; favori kartları kendi konumunu verir)
export function condView(cond, h, sun = SUN) {
  if (!cond) return { text: "Veri yok", icon: "cloud", sky: "nodata", wet: false, cls: null };
  const nt = skyPhase(h, sun) === "night" ? "-n" : "";
  if (cond.wet) return { text: cond.text, icon: cond.ic || "rain", sky: (cond.snow ? "snow" : "rain") + nt, wet: true, snow: !!cond.snow, cls: null };
  // Rüzgar (13 Kas): Fırtınamsı Rüzgar / Fırtına; zemin bulut sınıfının gökyüzü
  if (cond.wind) {
    const kw = cond.cls ?? 3;
    const phw = skyPhase(h, sun);
    return { text: cond.text, icon: cond.ic, sky: kw === 4 ? "overcast" + nt : kw <= 1 ? `${phw}-clear` : `${phw}-cloud`, wet: false, cls: kw, wind: cond.wind };
  }
  // Sis / pus (30 Ekim): ikon kuraldan (fog · haze · gece hazeN)
  if (cond.obs) return { text: cond.text, icon: cond.ic, sky: "fog" + nt, wet: false, cls: null, obs: cond.obs };
  const base = String(cond.ic).replace(/N$/, "");
  const k = DRY_CLASS[base] ?? 3;
  const ph = skyPhase(h, sun);
  const night = ph === "night";
  const icon = k <= 2 ? DRY_ICON[k] + (night ? "N" : "") : DRY_ICON[k];
  const sky = k === 4 ? "overcast" + nt : k <= 1 ? `${ph}-clear` : `${ph}-cloud`;
  return { text: cond.text, icon, sky, wet: false, cls: k };
}

const DRY_CLASS = { clear: 0, few: 1, part: 2, cloud: 3, over: 4 };
const DRY_ICON = ["clear", "few", "part", "cloud", "over"];

// Sayfa 3 hava durumu satırı: gökyüzü renginin düz karşılığı (SVG içinde degrade yerine) ve SVG içine yerleştirilen ikon
export const SKY_SOLID = {
  "day-clear": "#1C78CE",
  "day-cloud": "#2C70BA",
  "dawn-clear": "#4F8BD2",
  "dawn-cloud": "#4A7FC4",
  "dusk-clear": "#5B78C8",
  "dusk-cloud": "#5068B4",
  "night-clear": "#10296A",
  "night-cloud": "#183272",
  "rain-n": "#0F2C5C",
  "snow-n": "#1C3976",
  "overcast-n": "#183560",
  "fog-n": "#144158",
  "rain": "#1E5EA8",
  "nodata": "#32628F",
  "snow": "#326ABD",
  "overcast": "#2F6AA6",
  "fog": "#2D7497",
};
export function iconSvgAt(name, x, y, size) {
  return wxSvgVivid(name).replace("<svg ", `<svg x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${size}" height="${size}" `);
}

// vivid: renkli gökyüzü zemininde (kenarsız, beyaz bulut)
export function WxIcon({ name, className, style, vivid }) {
  return <span className={className} style={style} aria-hidden="true" dangerouslySetInnerHTML={{ __html: (vivid ? wxSvgVivid : wxSvg)(name) }} />;
}

// Saat şeridindeki küçük ikon: gökyüzü renginde kare
export function HourIcon({ view }) {
  return (
    <span className="hic" style={{ background: SKY_S[view.sky] }} aria-hidden="true" dangerouslySetInnerHTML={{ __html: wxSvgVivid(view.icon) }} />
  );
}

// Uyum işareti: hemfikir ✓ · kısmen ~ · ayrışıyor ≠
const MARK = {
  ok: <path d="M2.4 6.4 L5 9 L9.6 3.4" />,
  partial: <path d="M1.8 7.2 C3.1 4.6 4.7 4.6 6 6 C7.3 7.4 8.9 7.4 10.2 4.8" />,
  split: (
    <>
      <path d="M2.2 4.6 H9.8" />
      <path d="M2.2 7.4 H9.8" />
      <path d="M8.2 2 L3.8 10" />
    </>
  ),
  na: <circle cx="6" cy="6" r="1.2" fill="currentColor" stroke="none" />,
};
export function Mark({ level }) {
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true" style={{ fill: "none", stroke: "currentColor", strokeWidth: 1.9, strokeLinecap: "round", strokeLinejoin: "round", overflow: "visible" }}>
      {MARK[level] || MARK.na}
    </svg>
  );
}
