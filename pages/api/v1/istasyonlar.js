// İstasyon sorgu listesi (5 Ara 2026, Ali Kemal): yalnız sahibine — /api/v1/istasyonlar?key=<USAGE_KEY>.
// 262 ML istasyonu, en çok sorgu alan üstte. En alttaki %10 "kontrol adayı"; data/ml/kontrol_istasyonlari.json'dakiler
// "kontrolde". Varsayılan HTML; &format=json ile ham veri (scripts/ml/kontrol-sec.mjs bunu okur).
// İlk açılışta son 40 günün om:loc kayıtlarından geriye dönük tahmin bir kez hesaplanır (&gecmis=yenile ile yeniden).

import { timingSafeEqual } from "crypto";
import { backfillFromLoc, stationQueryList } from "../../../lib/station-queries";
import kontrol from "../../../data/ml/kontrol_istasyonlari.json";

function keyOk(given) {
  const want = process.env.USAGE_KEY || "";
  if (!want || typeof given !== "string") return false;
  const a = Buffer.from(given);
  const b = Buffer.from(want);
  return a.length === b.length && timingSafeEqual(a, b);
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const tr = (v) => Number(v).toLocaleString("tr-TR", { maximumFractionDigits: 0 });
const ADAY_ORAN = 0.1;

function html(s) {
  const n = s.istasyonlar.length;
  const adaySinir = n - Math.round(n * ADAY_ORAN);
  const max = Math.max(1, ...s.istasyonlar.map((x) => x.puan));
  const rows = s.istasyonlar
    .map((x) => {
      const durum = x.kontrol ? '<span class="t kon">kontrolde</span>' : x.sira > adaySinir ? '<span class="t ady">aday</span>' : "";
      return `<tr class="${x.kontrol ? "kon" : x.sira > adaySinir ? "ady" : ""}"><td class="n">${x.sira}</td><td>${esc(x.id)}</td><td>${esc(x.name)}${
        x.grup ? ` <span class="g">${esc(x.grup)}</span>` : ""
      }</td><td class="n">${tr(x.toplam)}</td><td class="n">${tr(x.buAy)}</td><td class="n">${tr(x.gecmis)}</td><td class="bar"><span class="b" style="width:${Math.round(
        (x.puan / max) * 100
      )}%"></span></td><td>${durum}</td></tr>`;
    })
    .join("");
  const ges = s.gecmis ? `Geriye dönük tahmin ${esc(s.gecmis.tarih)} tarihinde son 40 günün kayıtlarından hesaplandı (Open-Meteo isteği sayar, sorgu değil; istasyonsuz ${tr(s.gecmis.istasyonsuz)}).` : "Geriye dönük tahmin yok.";
  const kon = s.kontrol.secim_tarihi ? `Kontrol listesi: ${s.kontrol.istasyonlar.length} istasyon, ${esc(s.kontrol.secim_tarihi)} tarihinde seçildi.` : "Kontrol listesi henüz seçilmedi.";
  return `<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>İstasyon sorguları</title><style>
body{font:14px/1.45 system-ui,Arial,sans-serif;margin:0;padding:16px;background:#F4F6F2;color:#1E3A3A}
h1{font-size:18px;margin:0 0 4px}.sub{color:#5a6b66;margin:0 0 6px;font-size:12px}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;overflow:hidden;font-size:12.5px;margin-top:10px}
th,td{padding:5px 8px;border-bottom:1px solid #eef1ef;text-align:left;white-space:nowrap}th{background:#168BA0;color:#fff;font-weight:600;position:sticky;top:0}
.n{text-align:right;font-variant-numeric:tabular-nums}.bar{width:22%}.b{display:block;height:8px;border-radius:4px;background:#168BA0}
.g{color:#5a6b66;font-size:11px}.t{font-size:11px;padding:1px 6px;border-radius:8px}
tr.ady{background:#FFF7E6}.t.ady{background:#F5D9A6;color:#7A4E00}tr.kon{background:#E8F3EE}.t.kon{background:#BFE0CF;color:#1F5A3E}
.wrap{overflow-x:auto}</style></head><body>
<h1>İstasyon sorguları</h1>
<p class="sub">Her tahmin sorgusu en yakın ML istasyonuna (${s.yaricapKm} km içinde) yazılır. Sıralama = toplam + geçmiş; en çok sorgu alan üstte. En alttaki %${ADAY_ORAN * 100} kontrol adayı.</p>
<p class="sub">Bu ay (${esc(s.ay)}) istasyonsuz sorgu: ${tr(s.istasyonsuzBuAy)}. ${ges}</p>
<p class="sub">${kon}</p>
<div class="wrap"><table><thead><tr><th>Sıra</th><th>Kimlik</th><th>İstasyon</th><th>Toplam</th><th>Bu ay</th><th>Geçmiş (40 g)</th><th></th><th>Durum</th></tr></thead><tbody>${rows}</tbody></table></div>
</body></html>`;
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (!keyOk(req.query.key)) return res.status(404).json({ error: "bulunamadı" });
  let s;
  try {
    await backfillFromLoc(req.query.gecmis === "yenile");
    s = await stationQueryList();
  } catch (e) {
    return res.status(502).json({ error: "sayaç okunamadı" });
  }
  if (!s) return res.status(503).json({ error: "sayaç bağlı değil (KV_REST_API_URL / KV_REST_API_TOKEN yok)" });
  const secili = new Set((kontrol.istasyonlar || []).map((x) => x.id));
  s.istasyonlar.forEach((x) => (x.kontrol = secili.has(x.id)));
  s.kontrol = { secim_tarihi: kontrol.secim_tarihi, olcut: kontrol.olcut, istasyonlar: kontrol.istasyonlar || [] };
  if (req.query.format === "json") return res.status(200).json(s);
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  return res.status(200).send(html(s));
}
