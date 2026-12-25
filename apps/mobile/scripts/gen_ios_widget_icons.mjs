// iOS widget hava ikonları: lib/wxicons.js'teki ortak çizimlerden vektör PDF'ler (Assets.xcassets/wx_*.imageset,
// 36 × 36, hareketsiz). Android karşılığı scripts/gen_widget_icons.mjs; adlar aynı (wx_sun, wx_rain_trace …).
// İkonlar değişirse yeniden çalıştırılır (apps/mobile klasöründen; rsvg-convert gerekir):
//   node --no-warnings scripts/gen_ios_widget_icons.mjs ios/App/HavameridyenWidget/Assets.xcassets
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { WX_ICONS, pathDataOf } from "../../../lib/wxicons.js";
import { NAMES } from "./gen_widget_icons_names.mjs";

const OUT = process.argv[2];
if (!OUT) throw new Error("çıktı klasörü: .../Assets.xcassets");

function node(n, op) {
  if (n.t === "g") {
    const o = n.op != null ? (op ?? 1) * n.op : op;
    const kids = n.kids.map((k) => node(k, o)).join("");
    if (!n.tr) return kids;
    const [dx, dy, s] = n.tr;
    return `<g transform="translate(${dx || 0},${dy || 0}) scale(${s ?? 1})">${kids}</g>`;
  }
  const a = [];
  a.push(`fill="${n.fill || "none"}"`);
  if (n.fill && op != null && op !== 1) a.push(`fill-opacity="${op}"`);
  if (n.stroke) {
    a.push(`stroke="${n.stroke}"`, `stroke-width="${n.sw}"`);
    if (op != null && op !== 1) a.push(`stroke-opacity="${op}"`);
    if (n.t === "path" && !n.fill) a.push(`stroke-linecap="round"`);
    if (n.join) a.push(`stroke-linejoin="${n.join}"`);
  }
  return `<path ${a.join(" ")} d="${pathDataOf(n)}"/>`;
}

const tmp = join(tmpdir(), "hm-wx-svg");
mkdirSync(tmp, { recursive: true });
mkdirSync(OUT, { recursive: true });
writeFileSync(join(OUT, "Contents.json"), JSON.stringify({ info: { author: "xcode", version: 1 } }, null, 2) + "\n");

for (const [ic, name] of Object.entries(NAMES)) {
  const body = WX_ICONS[ic].map((n) => node(n, null)).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 36 36">${body}</svg>`;
  const svgPath = join(tmp, name + ".svg");
  writeFileSync(svgPath, svg);
  const dir = join(OUT, name + ".imageset");
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  execFileSync("rsvg-convert", ["-f", "pdf", "-o", join(dir, name + ".pdf"), svgPath]);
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
