// Sitedeki sıcaklık EMOS hesabı (lib/emos.js) ile Python'un (emos_ortak.py) aynı sonucu verdiğini sınar (5 Ara 2026).
// data/ml/emos/test_vektorleri.json'daki her saat için μ ve σ karşılaştırılır; fark > 0,001 °C ya da hesap yoksa çıkış 1.
// GitHub Actions'taki emos-yenile iş akışı, yeni katsayıları siteye göndermeden önce bunu çalıştırır.
//
//   node scripts/ml/emos-test.mjs          (gerekir: npx esbuild — ilk çalıştırmada indirilir)

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "emos-")), "emos.mjs");
execFileSync("npx", ["--yes", "esbuild", path.join(ROOT, "lib/emos.js"), "--bundle", "--platform=node", "--format=esm",
  `--outfile=${out}`, "--log-level=warning"], { stdio: "inherit", shell: process.platform === "win32" });
const { emosAt, EMOS_META } = await import(pathToFileURL(out).href);
const v = JSON.parse(fs.readFileSync(path.join(ROOT, "data/ml/emos/test_vektorleri.json"), "utf8"));

let maxMu = 0, maxSg = 0, bos = 0;
for (const t of v) {
  const r = emosAt(t.istasyon, t.oncu, t.saat_utc, t.ay, t.modeller);
  if (!r) { bos++; continue; }
  maxMu = Math.max(maxMu, Math.abs(r.mu - t.mu));
  maxSg = Math.max(maxSg, Math.abs(r.sg - t.sg));
}
console.log(`Katsayılar ${EMOS_META.uretim} · ${EMOS_META.istasyon} istasyon · test vektörü ${v.length} · hesapsız ${bos} · ` +
  `en büyük fark μ ${maxMu.toExponential(2)} °C, σ ${maxSg.toExponential(2)} °C`);
if (EMOS_META.istasyon && v.length < 20) {
  console.error(`BAŞARISIZ: test vektörü çok az (${v.length}) — sınama yapılamadı`);
  process.exit(1);
}
if (bos || maxMu > 1e-3 || maxSg > 1e-3) {
  console.error("BAŞARISIZ: sitedeki hesap Python ile uyuşmuyor");
  process.exit(1);
}
