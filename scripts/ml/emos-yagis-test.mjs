// Sitedeki yağış EMOS hesabı (lib/emos-yagis.js) ile Python'un (emos_yagis_katsayi.py, scipy) aynı sonucu verdiğini
// sınar (7 Ara 2026). data/ml/emos/yagis_test_vektorleri.json'daki her gün için olasılıklar, kantiller ve beklenen değer
// karşılaştırılır; fark olasılıkta > 1e-6, miktarda > 1e-4 mm ya da hesap yoksa çıkış 1.
//
//   node scripts/ml/emos-yagis-test.mjs          (gerekir: npx esbuild — ilk çalıştırmada indirilir)

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "emos-yagis-")), "emos-yagis.mjs");
execFileSync("npx", ["--yes", "esbuild", path.join(ROOT, "lib/emos-yagis.js"), "--bundle", "--platform=node", "--format=esm",
  `--outfile=${out}`, "--log-level=warning"], { stdio: "inherit", shell: process.platform === "win32" });
const { csgGun, YAGIS_META, YAGIS_MODELS } = await import(pathToFileURL(out).href);
const vp = path.join(ROOT, "data/ml/emos/yagis_test_vektorleri.json");
const v = fs.existsSync(vp) ? JSON.parse(fs.readFileSync(vp, "utf8")) : [];

const OLAS = ["p_0_2", "p_1", "p_5", "p_10", "p_20"], MIKTAR = ["mu", "sigma", "delta", "beklenen", "q10", "q50", "q90"];
let maxP = 0, maxM = 0, bos = 0, kotu = null;
for (const t of v) {
  const r = csgGun(t.oncu, t.ay, YAGIS_MODELS.map((m) => t.modeller[m]));
  if (!r) { bos++; continue; }
  for (const k of OLAS) { const d = Math.abs(r[k] - t[k]); if (d > maxP) { maxP = d; if (d > 1e-6) kotu = { t, k, js: r[k] }; } }
  for (const k of MIKTAR) { const d = Math.abs(r[k] - t[k]); if (d > maxM) { maxM = d; if (d > 1e-4) kotu = { t, k, js: r[k] }; } }
}
console.log(`Yağış katsayıları ${YAGIS_META.uretim} (${YAGIS_META.kaynak}) · test vektörü ${v.length} · hesapsız ${bos} · ` +
  `en büyük fark olasılık ${maxP.toExponential(2)}, miktar ${maxM.toExponential(2)} mm`);
if (YAGIS_META.hazir && v.length < 20) {
  console.error(`BAŞARISIZ: test vektörü çok az (${v.length}) — sınama yapılamadı`);
  process.exit(1);
}
if (bos || maxP > 1e-6 || maxM > 1e-4) {
  if (kotu) console.error(`İlk aşan: öncü ${kotu.t.oncu}, ay ${kotu.t.ay}, ${kotu.k}: Python ${kotu.t[kotu.k]} ↔ JS ${kotu.js}`);
  console.error("BAŞARISIZ: sitedeki yağış hesabı Python ile uyuşmuyor");
  process.exit(1);
}
