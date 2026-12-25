// iOS widget hava ikonları: lib/wxicons.js'teki ortak çizimlerden vektör PDF'ler (Assets.xcassets/wx_*.imageset,
// 36 × 36, hareketsiz). Android karşılığı scripts/gen_widget_icons.mjs; adlar aynı (wx_sun, wx_rain_trace …).
// İkonlar değişirse yeniden çalıştırılır (apps/mobile klasöründen; rsvg-convert gerekir):
//   node --no-warnings scripts/gen_ios_widget_icons.mjs ios/App/HavameridyenWidget/Assets.xcassets
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { wxSvgVivid } from "../../../lib/wxicons.js";
import { NAMES } from "./gen_widget_icons_names.mjs";

const OUT = process.argv[2];
if (!OUT) throw new Error("çıktı klasörü: .../Assets.xcassets");

const tmp = join(tmpdir(), "hm-wx-svg");
mkdirSync(tmp, { recursive: true });
mkdirSync(OUT, { recursive: true });
writeFileSync(join(OUT, "Contents.json"), JSON.stringify({ info: { author: "xcode", version: 1 } }, null, 2) + "\n");

for (const [ic, name] of Object.entries(NAMES)) {
  // Canlı renkler (kenarsız, beyaz bulut): widget zemini hep renkli gökyüzü
  const svg = wxSvgVivid(ic).replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" ').replace(/ class="[^"]*"/g, "");
  const svgPath = join(tmp, name + ".svg");
  writeFileSync(svgPath, svg);
  const dir = join(OUT, name + ".imageset");
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  execFileSync("rsvg-convert", ["-f", "pdf", "-o", join(dir, name + ".pdf"), svgPath], { env: { ...process.env, SOURCE_DATE_EPOCH: "0" } }); // tarih sabit: değişmeyen ikon Git'te değişmiş görünmesin
  writeFileSync(
    join(dir, "Contents.json"),
    JSON.stringify(
      {
        images: [{ filename: name + ".pdf", idiom: "universal" }],
        info: { author: "xcode", version: 1 },
        properties: { "preserves-vector-representation": true },
      },
      null,
      2,
    ) + "\n",
  );
  console.log(`${name}.imageset (${ic})`);
}
