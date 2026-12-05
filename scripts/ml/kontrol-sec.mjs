// Kontrol (doğrulama) istasyonlarını seçer (5 Ara 2026, Ali Kemal): sitedeki istasyon sorgu listesinden
// (/api/v1/istasyonlar, en çok sorgu alan üstte) en alttakiler alınır ve data/ml/kontrol_istasyonlari.json'a yazılır.
// Bu istasyonlar --kontrolsuz ile eğitimden dışarıda, --kontrol ile ayrı değerlendirilir (faz1, faz1_emos, faz1_emos_sigma).
//
//   USAGE_KEY ortam değişkeninde olmalı (değeri sohbete yapıştırmayın):
//   node scripts/ml/kontrol-sec.mjs                 # en alttaki 20 istasyonu göster (dosyaya yazmaz)
//   node scripts/ml/kontrol-sec.mjs --n 26 --yaz    # en alttaki 26'yı seç ve dosyaya yaz
//   node scripts/ml/kontrol-sec.mjs --haric 17064,17130 --yaz   # bu istasyonlar seçilmez
//   node scripts/ml/kontrol-sec.mjs --site https://www.havameridyen.com

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const args = process.argv.slice(2);
const opt = (k, d) => {
  const i = args.indexOf(`--${k}`);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith("--") ? args[i + 1] : d;
};
const flag = (k) => args.includes(`--${k}`);

const KEY = process.env.USAGE_KEY;
if (!KEY) {
  console.error("USAGE_KEY ortam değişkeni yok. PowerShell: $env:USAGE_KEY = \"...\" (değeri sohbete yapıştırmayın)");
  process.exit(1);
}
const SITE = opt("site", "https://www.havameridyen.com");
const N = Number(opt("n", 20));
const HARIC = new Set((opt("haric", "") || "").split(",").filter(Boolean));

const res = await fetch(`${SITE}/api/v1/istasyonlar?format=json&key=${encodeURIComponent(KEY)}`);
if (!res.ok) {
  console.error(`Liste alınamadı: HTTP ${res.status}`);
  process.exit(1);
}
const s = await res.json();
const st = JSON.parse(fs.readFileSync(path.join(ROOT, "data/ml/stations.json"), "utf8"));
const meta = Object.fromEntries(st.map((x) => [x.id, x]));

// Liste en çok sorgu alan üstte; en alttan yukarı doğru seç
const aday = s.istasyonlar.filter((x) => !HARIC.has(x.id) && meta[x.id]?.yerel);
const secim = aday.slice(-N).reverse();

console.log(`Liste: ${s.istasyonlar.length} istasyon · bu ay ${s.ay} · yarıçap ${s.yaricapKm} km`);
console.log(`En az sorgu alan ${secim.length} istasyon (en alttan):`);
console.log("sıra  kimlik   puan  toplam  geçmiş  rakım  istasyon");
for (const x of secim) {
  const m = meta[x.id];
  console.log(
    `${String(x.sira).padStart(4)}  ${x.id.padEnd(7)} ${String(x.puan).padStart(5)} ${String(x.toplam).padStart(7)} ${String(x.gecmis).padStart(7)} ${String(m.elev ?? "").padStart(6)}  ${x.name}`
  );
}
const yuksek = secim.filter((x) => (meta[x.id].elev ?? 0) >= 1000).length;
console.log(`\nDağılım: ${yuksek} istasyon ≥ 1000 m, ${secim.length - yuksek} istasyon < 1000 m; ${secim.filter((x) => x.grup === "gozlem").length} tanesi gozlem grubundan.`);

if (!flag("yaz")) {
  console.log("\nDosyaya yazılmadı. Seçimi kaydetmek için --yaz ekleyin.");
  process.exit(0);
}
const out = {
  aciklama:
    "Kontrol (doğrulama) için eğitimden dışarıda bırakılan istasyonlar. En az sorgu alanlardan seçilir: node scripts/ml/kontrol-sec.mjs. Sitede bu istasyonlar /api/v1/istasyonlar sayfasında 'kontrolde' diye işaretlenir.",
  secim_tarihi: new Date().toISOString().slice(0, 10),
  olcut: `en az sorgu alan ${secim.length} istasyon (toplam + 40 günlük geçmiş; yarıçap ${s.yaricapKm} km)${HARIC.size ? `; hariç: ${[...HARIC].join(",")}` : ""}`,
  istasyonlar: secim.map((x) => ({ id: x.id, name: x.name, sira: x.sira, puan: x.puan })),
};
fs.writeFileSync(path.join(ROOT, "data/ml/kontrol_istasyonlari.json"), JSON.stringify(out, null, 2) + "\n");
console.log(`\nYazıldı: data/ml/kontrol_istasyonlari.json (${secim.length} istasyon). git add + commit + push ile siteye de yansır.`);
