// Open-Meteo kullanım özeti (8 Kas 2026, Ali Kemal): yalnız sahibine — /api/v1/usage?key=<USAGE_KEY>.
// Varsayılan küçük bir HTML sayfa; &format=json ile ham veri. Sayaç lib/usage.js'te (Upstash Redis).

import { timingSafeEqual } from "crypto";
import { usageSummary } from "../../../lib/usage";
import { nearestPlace } from "../../../lib/yerlesim";

const TOP_CHOICES = [10, 25, 50, 100, 250];
const TOP_ALL = 1000; // "tümü" — günde bundan fazla ayrı konum beklenmiyor

function keyOk(given) {
  const want = process.env.USAGE_KEY || "";
  if (!want || typeof given !== "string") return false;
  const a = Buffer.from(given);
  const b = Buffer.from(want);
  return a.length === b.length && timingSafeEqual(a, b);
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const tr = (v) => Number(v).toLocaleString("tr-TR", { maximumFractionDigits: 1 });

function html(s, key, top) {
  const max = Math.max(1, ...s.days.map((d) => Math.max(d.calls, d.github.calls)));
  const kinds = (o) =>
    Object.entries(o)
      .map(([k, v]) => `${k} ${tr(v)}`)
      .join(" · ");
  const bar = (v) => `<span class="b" style="width:${Math.round((v / max) * 100)}%"></span>`;
  const warn = (p) => (p >= 80 ? "red" : p >= 50 ? "amb" : "ok");
  const rows = s.days
    .map(
      (d) =>
        `<tr><td>${esc(d.date)}</td><td class="n">${tr(d.calls)}</td><td class="n">${tr(d.requests)}</td><td class="n">${tr((d.calls / s.limits.day) * 100)} %</td><td class="g">${bar(d.calls)}</td><td class="n gh">${d.github.calls ? tr(d.github.calls) : "–"}</td><td class="n gh">${d.github.requests ? tr(d.github.requests) : "–"}</td><td class="g">${bar(d.github.calls).replace('class="b"', 'class="b gb"')}</td><td class="k">${esc(kinds(d.kinds))}${d.github.calls ? ` <span class="ghk">${Object.keys(d.kinds).length ? "| " : ""}GitHub: ${esc(kinds(d.github.kinds))}</span>` : ""}</td></tr>`
    )
    .join("");
  const ad = (p) => (p ? `${p.name}${p.il && p.il !== p.name ? `, ${p.il}` : ""}${p.km > 15 ? " yakını" : ""}` : "–");
  const places =
    s.topToday
      .map(
        (t, i) =>
          `<tr><td class="n">${i + 1}</td><td>${esc(ad(t.near))}</td><td class="n">${tr(t.requests)}</td><td class="k">${esc(t.place)}</td><td class="n k">${t.near ? `${tr(t.near.km)} km` : ""}</td></tr>`
      )
      .join("") || `<tr><td colspan="5">henüz yok</td></tr>`;
  const opts = [...TOP_CHOICES, TOP_ALL]
    .map((v) => `<option value="${v}"${v === top ? " selected" : ""}>${v === TOP_ALL ? "tümü" : `ilk ${v}`}</option>`)
    .join("");
  return `<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Open-Meteo kullanımı</title><style>
body{font:14px/1.45 system-ui,Arial,sans-serif;margin:0;padding:16px;background:#F4F6F2;color:#1E3A3A}
h1{font-size:18px;margin:0 0 4px}.sub{color:#5a6b66;margin:0 0 14px;font-size:12px}
.cards{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}.card{background:#fff;border:1px solid #d9e0dc;border-radius:12px;padding:10px 14px;min-width:150px}
.card b{display:block;font-size:22px}.ok{color:#1F7A52}.amb{color:#B07413}.red{color:#B3261E}
h2{font-size:15px;margin:22px 0 6px}table.dar{width:auto}table.dar td,table.dar th{white-space:nowrap;padding-left:8px;padding-right:8px}select{font:inherit;padding:2px 4px}table{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;overflow:hidden;font-size:12.5px}
th,td{padding:6px 8px;border-bottom:1px solid #eef1ef;text-align:left;white-space:nowrap}th{background:#168BA0;color:#fff;font-weight:600}
.n{text-align:right;font-variant-numeric:tabular-nums}.g{width:30%}.b{display:block;height:8px;border-radius:4px;background:#168BA0}.k{color:#5a6b66;font-size:11px}
.wrap{overflow-x:auto}.gh{color:#6A4C93}.gb{background:#8E6CC0}.ghk{color:#6A4C93}th.ghh{background:#6A4C93}ul{margin:6px 0 0;padding-left:18px}</style></head><body>
<h1>Open-Meteo kullanımı</h1><p class="sub">Çağrı = Open-Meteo'nun ağırlıklı API çağrısı (değişken/10 × gün/14 × model). Ücretsiz katman: ${tr(s.limits.day)} / gün · ${tr(s.limits.month)} / ay. Günler TSİ.<br>Sınır IP başına uygulanır: site (Vercel) ile GitHub Actions toplayıcıları ayrı IP'lerden çağırır, bu yüzden ayrı sayılır ve toplanmaz.</p>
<div class="cards"><div class="card">Bugün<b class="${warn(s.today.pctOfDay)}">${tr(s.today.calls)}</b>günlük sınırın % ${tr(s.today.pctOfDay)}'i · ${tr(s.today.requests)} istek</div>
<div class="card">Bu ay (${esc(s.month.month)})<b class="${warn(s.month.pctOfMonth)}">${tr(s.month.calls)}</b>aylık sınırın % ${tr(s.month.pctOfMonth)}'i</div>
<div class="card">GitHub · bugün<b class="${warn(s.github.today.pctOfDay)}">${tr(s.github.today.calls)}</b>tek IP sınırının % ${tr(s.github.today.pctOfDay)}'i · ${tr(s.github.today.requests)} istek</div>
<div class="card">GitHub · bu ay<b class="gh">${tr(s.github.month.calls)}</b>model arşivi toplayıcıları</div></div>
<div class="wrap"><table><thead><tr><th>Gün</th><th>Site çağrı</th><th>İstek</th><th>Günlük sınır</th><th></th><th class="ghh">GitHub çağrı</th><th class="ghh">İstek</th><th class="ghh"></th><th>Tür</th></tr></thead><tbody>${rows}</tbody></table></div>
<h2 id="konumlar">Bugün en çok istenen konumlar</h2>
<form method="get" action="#konumlar" class="sub"><input type="hidden" name="key" value="${esc(key)}"><select name="top" onchange="this.form.submit()">${opts}</select> · bugün ${tr(s.placeCount)} ayrı konum<noscript> <button>Göster</button></noscript></form>
<div class="wrap"><table class="dar"><thead><tr><th>#</th><th>Yerleşim (en yakın)</th><th>İstek</th><th>Konum</th><th>Uzaklık</th></tr></thead><tbody>${places}</tbody></table></div>
<p class="k">Yerleşim adı: konuma en yakın, nüfusu 1.000'i aşan yerleşim (GeoNames, CC BY 4.0). 15 km'den uzaksa "yakını" yazılır.</p></body></html>`;
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (!keyOk(req.query.key)) return res.status(404).json({ error: "bulunamadı" });
  const t = Number(req.query.top);
  const top = [...TOP_CHOICES, TOP_ALL].includes(t) ? t : 10;
  let s;
  try {
    s = await usageSummary(30, top);
  } catch (e) {
    return res.status(502).json({ error: "sayaç okunamadı" });
  }
  if (!s) return res.status(503).json({ error: "sayaç bağlı değil (KV_REST_API_URL / KV_REST_API_TOKEN yok)" });
  s.topToday = s.topToday.map((x) => ({ ...x, near: nearestPlace(x.place) }));
  if (req.query.format === "json") return res.status(200).json(s);
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  return res.status(200).send(html(s, req.query.key, top));
}
