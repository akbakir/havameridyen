// İstasyon sorgu sayacı (5 Ara 2026, Ali Kemal). Her tahmin sorgusu (web ya da mobil, önbellekten dönse bile) en yakın
// ML istasyonuna (data/ml/stations.json, 262 istasyon) yazılır; en yakın istasyon YARICAP_KM'den uzaksa "istasyonsuz"
// sayılır. Amaç: kontrol (doğrulama) için dışarıda bırakılacak istasyonları en az sorgu alanlardan seçmek.
// Sayaç Upstash Redis'te, süresiz: st:q:all (toplam, sıralı küme), st:q:<YYYY-MM> (ay), st:q:none:<YYYY-MM> (istasyonsuz).
// Geriye dönük tahmin: st:q:gecmis = om:loc:<gün> kayıtlarından (son 40 gün; Open-Meteo isteği sayar, sorgu değil).
// Sayaç hatası tahmini asla bozmaz; en çok 300 ms beklenir.

import stations from "../data/ml/stations.json";
import { redisClient, tsiDate } from "./usage";

export const YARICAP_KM = 25;
const KEEP = stations.filter((s) => s.lat != null && s.lon != null).map((s) => ({ id: s.id, lat: s.lat, lon: s.lon }));

function km(a, b, c, d) {
  const r = Math.PI / 180;
  const x = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

// En yakın istasyon { id, km } ya da null (YARICAP_KM dışında)
export function nearestStation(lat, lon) {
  const la = Number(lat), lo = Number(lon);
  if (!Number.isFinite(la) || !Number.isFinite(lo)) return null;
  let best = null;
  for (const s of KEEP) {
    const d = km(la, lo, s.lat, s.lon);
    if (!best || d < best.km) best = { id: s.id, km: d };
  }
  return best && best.km <= YARICAP_KM ? best : null;
}

export async function countStationQuery(lat, lon) {
  const r = redisClient();
  if (!r) return;
  const st = nearestStation(lat, lon);
  const month = tsiDate().slice(0, 7);
  try {
    const p = r.pipeline();
    if (st) {
      p.zincrby("st:q:all", 1, st.id);
      p.zincrby(`st:q:${month}`, 1, st.id);
    } else {
      p.incr(`st:q:none:${month}`);
    }
    await Promise.race([p.exec(), new Promise((res) => setTimeout(res, 300))]);
  } catch {
    // sayaç kapalı ya da ulaşılamıyor: yoksay
  }
}

// Son 40 günün om:loc kayıtlarından geriye dönük sayım (bir kez; st:q:gecmis:done ile korunur)
export async function backfillFromLoc(force = false) {
  const r = redisClient();
  if (!r) return null;
  if (!force && (await r.get("st:q:gecmis:done"))) return { skipped: true };
  const days = [];
  for (let k = 0; k < 40; k++) days.push(tsiDate(new Date(Date.now() - k * 864e5)));
  const p = r.pipeline();
  for (const d of days) p.zrange(`om:loc:${d}`, 0, -1, { withScores: true });
  const res = await p.exec();
  const add = {};
  let none = 0, total = 0;
  for (const z of res) {
    for (let k = 0; k + 1 < (z || []).length; k += 2) {
      const [la, lo] = String(z[k]).split(",");
      const n = Number(z[k + 1]) || 0;
      total += n;
      const st = nearestStation(la, lo);
      if (st) add[st.id] = (add[st.id] || 0) + n;
      else none += n;
    }
  }
  const w = r.pipeline();
  w.del("st:q:gecmis");
  for (const [id, n] of Object.entries(add)) w.zincrby("st:q:gecmis", n, id);
  w.set("st:q:gecmis:none", none);
  w.set("st:q:gecmis:done", tsiDate());
  await w.exec();
  return { days: days.length, total, stations: Object.keys(add).length, none };
}

// Liste: 262 istasyonun hepsi, en çok sorgu alan üstte. Sıralama ölçüsü = toplam (canlı) + geçmiş (40 günlük tahmin).
export async function stationQueryList() {
  const r = redisClient();
  if (!r) return null;
  const month = tsiDate().slice(0, 7);
  const p = r.pipeline();
  p.zrange("st:q:all", 0, -1, { withScores: true });
  p.zrange(`st:q:${month}`, 0, -1, { withScores: true });
  p.zrange("st:q:gecmis", 0, -1, { withScores: true });
  p.get(`st:q:none:${month}`);
  p.get("st:q:gecmis:done");
  p.get("st:q:gecmis:none");
  const [all, mon, ges, noneM, gesDone, gesNone] = await p.exec();
  const map = (z) => {
    const m = {};
    for (let k = 0; k + 1 < (z || []).length; k += 2) m[z[k]] = Number(z[k + 1]) || 0;
    return m;
  };
  const A = map(all), M = map(mon), G = map(ges);
  const rows = stations.map((s) => ({
    id: s.id,
    name: s.name || "",
    il: s.il || "",
    grup: s.grup || "",
    toplam: A[s.id] || 0,
    buAy: M[s.id] || 0,
    gecmis: G[s.id] || 0,
    puan: (A[s.id] || 0) + (G[s.id] || 0),
  }));
  rows.sort((a, b) => b.puan - a.puan || b.toplam - a.toplam || a.id.localeCompare(b.id));
  rows.forEach((x, k) => (x.sira = k + 1));
  return {
    yaricapKm: YARICAP_KM,
    ay: month,
    istasyonsuzBuAy: Number(noneM) || 0,
    gecmis: gesDone ? { tarih: gesDone, istasyonsuz: Number(gesNone) || 0 } : null,
    istasyonlar: rows,
  };
}
