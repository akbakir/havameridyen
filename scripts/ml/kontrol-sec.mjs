// Kontrol (doğrulama) istasyonlarını seçer (5 Ara 2026, Ali Kemal): sitedeki istasyon sorgu listesinden
// (/api/v1/istasyonlar, en çok sorgu alan üstte) en az sorgu alanlar, DENGELİ olarak:
//   1. Havuz: listenin alt yarısı (--havuz 0.5); sınırdaki puanla eşit olanlar da girer. Dışarıda kalanlar:
//      gozlem grubu (19 merkez müdürlük istasyonu), --haric ile verilenler ve İL MERKEZLERİ: il merkezine
//      (data/ml/il_merkezleri.json, valilik / şehir merkezi) --il-yaricap km (varsayılan 20) içindekiler, il/ilçe alanı
//      "Merkez" olanlar ve adı il adıyla başlayan havalimanları (40 km içinde; ör. Ankara Esenboğa, İstanbul Sabiha
//      Gökçen). --il-dahil ile il merkezleri de havuza girer.
//   2. Kotalar: 262 istasyonun yükseklik (0–200, 200–700, 700–1200, 1200–1700, ≥1700 m) ve bölge (batı < 31°D,
//      orta 31–37°D, doğu ≥ 37°D) dağılımı korunur.
//   3. Her adımda: önce sorgu puanı en düşük grup (0, 1, 2–3, 4–7, … log2 kovaları), sonra seçilenlere en uzak istasyon
//      (Türkiye'ye yayılsın, kümelenmesin).
// Sonuç data/ml/kontrol_istasyonlari.json; faz1 betiklerinde --kontrol (yalnız bunlar) / --kontrolsuz (bunlar dışında).
//
//   USAGE_KEY ortam değişkeninde olmalı (değeri sohbete yapıştırmayın):
//   node scripts/ml/kontrol-sec.mjs                  # 20 istasyon öner (dosyaya yazmaz)
//   node scripts/ml/kontrol-sec.mjs --n 26 --yaz     # 26 istasyon seç ve dosyaya yaz
//   node scripts/ml/kontrol-sec.mjs --haric M18929,M18922   # bunlar seçilmez
//   node scripts/ml/kontrol-sec.mjs --havuz 0.3      # yalnız listenin alt %30'u
//   node scripts/ml/kontrol-sec.mjs --il-listesi     # il merkezi sayılan istasyonları gerekçesiyle de yaz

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
const BANDS = [[0, 200], [200, 700], [700, 1200], [1200, 1700], [1700, 99999]];
const bandOf = (e) => BANDS.findIndex(([a, b]) => (e ?? 0) >= a && (e ?? 0) < b);
const bandName = (k) => (k === BANDS.length - 1 ? `≥${BANDS[k][0]} m` : `${BANDS[k][0]}–${BANDS[k][1]} m`);
const BOLGE = ["batı (boylam < 31)", "orta (31–37)", "doğu (≥ 37)"];
const bolgeOf = (lon) => (lon < 31 ? 0 : lon < 37 ? 1 : 2);
const kovasi = (p) => (p <= 0 ? 0 : Math.floor(Math.log2(p)) + 1);
function km(a, b) {
  const r = Math.PI / 180;
  const x = Math.sin(((b.lat - a.lat) * r) / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(((b.lon - a.lon) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

async function main() {
  const KEY = process.env.USAGE_KEY;
  if (!KEY) {
    console.error('USAGE_KEY ortam değişkeni yok. PowerShell: $env:USAGE_KEY = "..." (değeri sohbete yapıştırmayın)');
    return 1;
  }
  const SITE = opt("site", "https://www.havameridyen.com");
  const N = Number(opt("n", 20));
  const HAVUZ = Number(opt("havuz", 0.5));
  const HARIC = new Set((opt("haric", "") || "").split(",").filter(Boolean));
  const IL_R = Number(opt("il-yaricap", 20));
  const iller = JSON.parse(fs.readFileSync(path.join(ROOT, "data/ml/il_merkezleri.json"), "utf8"));
  const TR = (v) => String(v || "").toLocaleUpperCase("tr");
  // İl merkezi mi? Gerekçesiyle döner (null = değil)
  const ilMerkezi = (x) => {
    if (x.ilce && TR(x.ilce) === "MERKEZ") return `${x.il} Merkez ilçe`;
    const yakin = iller.map((p) => ({ p, d: km(x, p) })).sort((a, b) => a.d - b.d)[0];
    if (yakin.d <= IL_R) return `${yakin.p.il} merkezine ${Math.round(yakin.d)} km`;
    if (/^LT/.test(x.id)) {
      const ad = iller.find((p) => TR(x.name).startsWith(p.il) && km(x, p) <= 40);
      if (ad) return `${ad.il} havalimanı (${Math.round(km(x, ad))} km)`;
    }
    return null;
  };

  const res = await fetch(`${SITE}/api/v1/istasyonlar?format=json&key=${encodeURIComponent(KEY)}`);
  if (!res.ok) {
    console.error(`Liste alınamadı: HTTP ${res.status}`);
    return 1;
  }
  const s = await res.json();
  const st = JSON.parse(fs.readFileSync(path.join(ROOT, "data/ml/stations.json"), "utf8"));
  const meta = Object.fromEntries(st.map((x) => [x.id, x]));
  const liste = s.istasyonlar.filter((x) => meta[x.id]);

  // Kotalar: 262 istasyonun dağılımı, en büyük kalan yöntemiyle N'ye yuvarlanır
  const kotaOf = (say) => {
    const ham = say.map((c) => (c / st.length) * N);
    const q = ham.map(Math.floor);
    ham.map((v, k) => [v - Math.floor(v), k]).sort((a, b) => b[0] - a[0]).slice(0, N - q.reduce((a, b) => a + b, 0)).forEach(([, k]) => q[k]++);
    return q;
  };
  const say = BANDS.map(() => 0), sayB = BOLGE.map(() => 0);
  for (const x of st) { say[bandOf(x.elev)]++; sayB[bolgeOf(x.lon)]++; }
  const kota = kotaOf(say), kotaB = kotaOf(sayB);

  // Havuz: listenin alt HAVUZ payı (sınırdaki puana eşit olanlar dahil)
  const sinirSira = Math.floor(liste.length * (1 - HAVUZ));
  const sinirPuan = liste[Math.min(sinirSira, liste.length - 1)].puan;
  const havuz = liste
    .filter((x, k) => k >= sinirSira || x.puan <= sinirPuan)
    .filter((x) => !HARIC.has(x.id) && meta[x.id].yerel && meta[x.id].grup !== "gozlem")
    .filter((x) => flag("il-dahil") || !ilMerkezi(meta[x.id]))
    .map((x) => ({ ...x, lat: meta[x.id].lat, lon: meta[x.id].lon, elev: meta[x.id].elev, bant: bandOf(meta[x.id].elev), bolge: bolgeOf(meta[x.id].lon) }));

  const secim = [];
  const kalan = [...kota], kalanB = [...kotaB];
  while (secim.length < N) {
    // iki kota birden; o kesişimde aday kalmadıysa yalnız yükseklik kotası
    let aday = havuz.filter((x) => kalan[x.bant] > 0 && kalanB[x.bolge] > 0 && !secim.includes(x));
    if (!aday.length) aday = havuz.filter((x) => kalan[x.bant] > 0 && !secim.includes(x));
    if (!aday.length) break;
    for (const x of aday) x.uzak = secim.length ? Math.min(...secim.map((y) => km(x, y))) : 0;
    // ilk seçim: en düşük puan kovasında Türkiye merkezine (39°K, 35°D) en uzak olan (köşeden başlar, yayılır)
    if (!secim.length) for (const x of aday) x.uzak = km(x, { lat: 39, lon: 35 });
    aday.sort((a, b) => kovasi(a.puan) - kovasi(b.puan) || b.uzak - a.uzak || a.id.localeCompare(b.id));
    const x = aday[0];
    secim.push(x);
    kalan[x.bant]--;
    kalanB[x.bolge]--;
  }

  console.log(`Liste: ${liste.length} istasyon · bu ay ${s.ay} · yarıçap ${s.yaricapKm} km`);
  const ilSay = st.filter((x) => ilMerkezi(x)).length;
  console.log(`İl merkezi sayılan: ${ilSay} / ${st.length} istasyon (${IL_R} km + Merkez ilçe + il havalimanları)${flag("il-dahil") ? " — --il-dahil: havuzda" : " — havuz dışında"}.`);
  console.log(`Havuz: listenin alt %${Math.round(HAVUZ * 100)}'i, puan ≤ ${sinirPuan}; gozlem grubu, il merkezleri ve hariçler çıkınca ${havuz.length} istasyon.`);
  if (flag("il-listesi")) for (const x of st) { const g = ilMerkezi(x); if (g) console.log(`  ${x.id.padEnd(7)} ${x.name.padEnd(32)} ${g}`); }
  const sifir = liste.filter((x) => x.puan === 0).length;
  if (sifir > liste.length * 0.3) console.log(`Not: ${sifir} istasyonun puanı 0 — sayım henüz az; sıralama birkaç hafta sonra daha anlamlı olur.`);
  console.log(`\nSeçilen ${secim.length} istasyon:`);
  console.log("sıra  kimlik   puan  rakım    enlem  boylam  en yakın seçilen  istasyon");
  for (const x of secim) {
    const yakin = Math.min(...secim.filter((y) => y !== x).map((y) => km(x, y)));
    console.log(
      `${String(x.sira).padStart(4)}  ${x.id.padEnd(7)} ${String(x.puan).padStart(5)} ${String(x.elev ?? "").padStart(6)} ${x.lat.toFixed(2).padStart(8)} ${x.lon.toFixed(2).padStart(7)} ${String(Math.round(yakin)).padStart(9)} km     ${x.name}`
    );
  }
  console.log("\nYükseklik dağılımı (262 istasyon → hedef / seçilen):");
  for (let k = 0; k < BANDS.length; k++)
    console.log(`  ${bandName(k).padEnd(12)} ${String(say[k]).padStart(3)} → ${kota[k]} / ${secim.filter((x) => x.bant === k).length}`);
  console.log("Bölge dağılımı (262 istasyon → hedef / seçilen):");
  for (let k = 0; k < BOLGE.length; k++)
    console.log(`  ${BOLGE[k].padEnd(20)} ${String(sayB[k]).padStart(3)} → ${kotaB[k]} / ${secim.filter((x) => x.bolge === k).length}`);
  const ort = secim.map((x) => Math.min(...secim.filter((y) => y !== x).map((y) => km(x, y))));
  console.log(`En yakın seçilen istasyona uzaklık: en az ${Math.round(Math.min(...ort))} km, ortanca ${Math.round(ort.sort((a, b) => a - b)[Math.floor(ort.length / 2)])} km`);

  if (!flag("yaz")) {
    console.log("\nDosyaya yazılmadı. Seçimi kaydetmek için --yaz ekleyin.");
    return 0;
  }
  const out = {
    aciklama:
      "Kontrol (doğrulama) için eğitimden dışarıda bırakılan istasyonlar. En az sorgu alanlardan, yükseklik dağılımı ve konum yayılımı gözetilerek seçilir: node scripts/ml/kontrol-sec.mjs. Sitede /api/v1/istasyonlar sayfasında 'kontrolde' diye işaretlenir.",
    secim_tarihi: new Date().toISOString().slice(0, 10),
    olcut: `listenin alt %${Math.round(HAVUZ * 100)}'i (puan ≤ ${sinirPuan}); yükseklik kotası ${kota.join("/")} (${BANDS.map((b, k) => bandName(k)).join(", ")}); bölge kotası ${kotaB.join("/")} (batı/orta/doğu); seçilenlere en uzak; gozlem grubu ve il merkezleri (${IL_R} km, Merkez ilçe, il havalimanları) hariç${HARIC.size ? `; hariç: ${[...HARIC].join(",")}` : ""}`,
    istasyonlar: secim.map((x) => ({ id: x.id, name: x.name, sira: x.sira, puan: x.puan, elev: x.elev })),
  };
  fs.writeFileSync(path.join(ROOT, "data/ml/kontrol_istasyonlari.json"), JSON.stringify(out, null, 2) + "\n");
  console.log(`\nYazıldı: data/ml/kontrol_istasyonlari.json (${secim.length} istasyon). git add + commit + push ile siteye de yansır.`);
  return 0;
}

// process.exit yerine exitCode: Windows'ta fetch kapanırken "Assertion failed … async.c" hatasını önler
process.exitCode = await main();
