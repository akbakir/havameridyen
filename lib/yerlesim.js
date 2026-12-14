// En yakın yerleşim (14 Ara 2026, Ali Kemal): kullanım sayfasındaki "en çok istenen konumlar"a ad koymak için.
// Kaynak: GeoNames (CC BY 4.0, geonames.org) — Türkiye'de nüfusu 1.000'i aşan 1.915 yerleşim, npm all-the-cities@3
// üzerinden; il adı GeoNames il merkezinden (Antakya → Hatay, İzmit → Kocaeli, Adapazarı → Sakarya düzeltildi).
// Biçim: [ad, il, enlem, boylam]. Yalnız pages/api/v1/usage.js içe aktarır; tahmin yollarının paketine girmez.

import rows from "../data/yerlesim-tr.json";

function km(a, b, c, d) {
  const r = Math.PI / 180;
  const x = Math.sin(((c - a) * r) / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin(((d - b) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

// "40.77,29.94" → { name, il, km } ya da null
export function nearestPlace(place) {
  const [la, lo] = String(place).split(",").map(Number);
  if (!Number.isFinite(la) || !Number.isFinite(lo)) return null;
  let best = null;
  for (const [name, il, a, b] of rows) {
    if (Math.abs(a - la) > 1.5 || Math.abs(b - lo) > 1.5) continue; // kaba süzgeç
    const d = km(la, lo, a, b);
    if (!best || d < best.km) best = { name, il, km: d };
  }
  return best ? { ...best, km: Math.round(best.km * 10) / 10 } : null;
}
