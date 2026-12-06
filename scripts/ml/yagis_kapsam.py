"""Yağış verisinin model × öncü kapsamı — gün toplamı neden boş kalıyor? (6 Ara 2026)

Her model ve öncü günü için TSİ günlerinin (00.00–24.00; damgalar 01 … 24) kaç saatinin dolu olduğunu sayar:
  0 saat (veri yok) · 1–11 · 12–23 · 24 saat;
  12 saat kuralını ve adımlı kuralı (--adimli) geçen gün payı; ayrıca düzenli 3 saatlik (8 değer) ve 6 saatlik (4 değer) adımla gelen günler ve en sık görülen dolu-saat deseni (UTC).
Bugünkü kural (sitede DAY_MIN_HOURS = 12, betiklerde gun_toplam(…, 12)) 12 saatten azını boş sayar.

Çıktı: ekrana tablo + ml-data/faz1/yagis_kapsam.csv
  python scripts/ml/yagis_kapsam.py [--n 20]      (ilk n istasyon; öntanımlı 20; --n 0 = hepsi)
"""
import sys, json, gzip, pathlib
from collections import Counter
import numpy as np
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from faz1_emos_yagis import gun_kapsar  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"
MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NL = 7
T0 = np.datetime64("2024-01-01T00:00")
NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
OFF = 22; ND = (NH - OFF) // 24
N = int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 20


def hidx(t):
    return ((np.array(t, dtype="datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)


def yukle(model, sid):
    g = np.full((NL, NH), np.nan, np.float32)
    d = ML / "prev" / "hava" / model / sid
    if not d.exists(): return g
    for f in sorted(d.glob("*.json.gz")):
        h = json.load(gzip.open(f))["hourly"]
        ix = hidx(h["time"]); ok = (ix >= 0) & (ix < NH)
        for n in range(NL):
            v = h.get("precipitation" if n == 0 else f"precipitation_previous_day{n}")
            if v is None: continue
            v = np.array([np.nan if x is None else x for x in v], np.float32)
            g[n, ix[ok]] = v[ok]
    return g


def duzenli(mask, s):
    """(nd, 24) dolu-saat maskesi: tam 24/s değer, s saat arayla."""
    c = mask.sum(1); f = mask.argmax(1)
    pat = (np.arange(24)[None, :] - f[:, None]) % s == 0
    return (c == 24 // s) & (mask == pat).all(1)


stations = [s for s in json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8")) if s.get("yerel")]
if N: stations = stations[:N]
A = np.zeros((len(MODELS), NL, 8)); DESEN = {}
for si, s in enumerate(stations):
    for mi, m in enumerate(MODELS):
        g = yukle(m, s["id"])
        for n in range(NL):
            y = ~np.isnan(g[n, OFF:OFF + ND * 24].reshape(ND, 24))
            c = y.sum(1); var = c > 0
            A[mi, n] += [var.sum(), np.sum(c == 0), np.sum((c >= 1) & (c < 12)), np.sum((c >= 12) & (c < 24)), np.sum(c == 24),
                         np.sum(duzenli(y, 3)), np.sum(duzenli(y, 6)), np.sum((c >= 12) | gun_kapsar(y))]
            cnt = DESEN.setdefault((m, n), Counter())
            for row in y[var & (c < 24)][:400]:
                cnt[",".join(str((h + 1 - 3) % 24) for h in np.where(row)[0])] += 1   # UTC saat (damga)
    print(f"[{si+1}/{len(stations)}] {s['id']}", flush=True)

rows = []
for mi, m in enumerate(MODELS):
    for n in range(NL):
        v, z, a, b, t, d3, d6, ad = A[mi, n]; tot = v + z
        top = DESEN[(m, n)].most_common(1)
        rows.append(dict(model=m, oncu=n, gun_veri_var=int(v), bos=z / tot, saat_1_11=a / tot, saat_12_23=b / tot, saat_24=t / tot,
                         adim3=d3 / tot, adim6=d6 / tot, kural12_gecer=(b + t) / tot, adimli_gecer=ad / tot,
                         sik_desen_utc=top[0][0] if top else "", sik_desen_pay=top[0][1] / max(sum(DESEN[(m, n)].values()), 1) if top else 0))
df = pd.DataFrame(rows)
(ML / "faz1").mkdir(parents=True, exist_ok=True); df.round(3).to_csv(ML / "faz1" / "yagis_kapsam.csv", index=False)
pd.set_option("display.width", 200)
print(f"\n{len(stations)} istasyon · gün payları (veri yok + dolu)\n")
for col, ad in (("kural12_gecer", "12 saat kuralını geçen gün payı"), ("adimli_gecer", "Adımlı kuralı (--adimli) geçen gün payı"), ("adim3", "Düzenli 3 saatlik gün payı"),
                ("adim6", "Düzenli 6 saatlik gün payı"), ("bos", "Hiç veri olmayan gün payı")):
    print(ad + ":\n" + df.pivot(index="model", columns="oncu", values=col).reindex(MODELS).round(2).to_string() + "\n")
print("En sık eksik-saat deseni (dolu UTC saatleri), 24 saatten az dolu günlerde:")
for m in MODELS:
    for n in (0, 3, 5):
        r = df[(df.model == m) & (df.oncu == n)].iloc[0]
        if r.sik_desen_utc: print(f"  {m:<22} öncü {n}: [{r.sik_desen_utc}]  ({r.sik_desen_pay:.0%})")
