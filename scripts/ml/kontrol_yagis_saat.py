"""Open-Meteo saatlik yağışı hangi saati kapsıyor? Bütün saatlerde gözlemle sınama (29 Kas 2026)

Varsayım (Open-Meteo belgesi): "15:00" damgalı yağış 14.00–15.00 (önceki saatin toplamı).
Gözlem: YEREL SAAT h = h.00–h.59 (Esenboğa METAR ile doğrulandı, ml-tahmin-yol-haritasi 5.1).
Sınama: gözlem saati h ile model damgası h+L karşılaştırılır (L = −1, 0, 1, 2). Varsayım doğruysa en iyi uyum
L = 1'de çıkar; yağış saatin başına yazılmış olsaydı L = 0'da. Bunu UTC'nin 24 saatinin her biri için ayrı ayrı
yapar (yalnız run sınırı saatleri değil).

Ölçüt: yağışlı saat (≥ 0,1 mm) ETS ve saatlik miktar korelasyonu. Model: Previous Runs gün 0 (precipitation),
GFS, ICON, ECMWF IFS, UKMO, ARPEGE (AIFS ve JMA 6 saatlik, dışarıda). Dönem: 2025-01 … 2026-10.

Ek (gözlemsiz): Single Runs'ta AIFS 6 saatlik toplamı saatlere eşit bölüyor; eşit blokların hangi damgada
bittiğine bakılır. Önceki saat kuralında bloklar 00/06/12/18 UTC damgasında biter (01 … 06 aynı değer).

  python scripts/ml/kontrol_yagis_saat.py            # 60 istasyon
  python scripts/ml/kontrol_yagis_saat.py --istasyon 243
"""
import base64, gzip, json, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"
NST = int(sys.argv[sys.argv.index("--istasyon") + 1]) if "--istasyon" in sys.argv else 60
MODELS = ["gfs_seamless", "icon_seamless", "ecmwf_ifs", "ukmo_seamless", "meteofrance_seamless"]
NAMES = {"gfs_seamless": "GFS", "icon_seamless": "ICON", "ecmwf_ifs": "IFS", "ukmo_seamless": "UKMO", "meteofrance_seamless": "ARPEGE"}
LAGS = [-1, 0, 1, 2]
T0 = np.datetime64("2025-01-01T00:00")
NH = int((np.datetime64("2026-11-01T00:00") - T0) / np.timedelta64(1, "h"))
HOUR = np.arange(NH) % 24

def hidx(t):
    return ((np.array(t, dtype="datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)

stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
if obsf is None: sys.exit("Gözlem dosyası yok")
ob = pd.read_parquet(obsf, columns=["no", "rr", "ts", "qc"])
ob = ob[ob.rr.notna() & (ob.rr >= 0) & (ob.rr <= 120) & ~ob.qc.fillna("").str.contains("YSABIT")]
ts = ob.ts.dt.tz_convert(None) if ob.ts.dt.tz is not None else ob.ts
ob["i"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)   # gözlem SAAT h (UTC)
ob = ob[(ob.i >= 0) & (ob.i < NH)]
OBS = {}
for no, g in ob.groupby("no"):
    a = np.full(NH, np.nan, np.float32); a[g.i.values] = g.rr.values; OBS[int(no)] = a
del ob

def load_prev(model, sid):
    a = np.full(NH, np.nan, np.float32)
    d = ML / "prev" / "hava" / model / sid
    for f in sorted(d.glob("202[56]-*.json.gz")) if d.exists() else []:
        h = json.load(gzip.open(f, "rt"))["hourly"]
        v = h.get("precipitation")
        if v is None: continue
        ix = hidx(h["time"]); ok = (ix >= 0) & (ix < NH)
        v = np.array([np.nan if x is None else x for x in v], np.float32)
        a[ix[ok]] = v[ok]
    return a

# A[model, lag, hour] = hit, miss, fa, cn, n, Σo, Σf, Σo², Σf², Σof
A = np.zeros((len(MODELS), len(LAGS), 24, 10))
used = 0
for s in stations:
    if used >= NST: break
    o = OBS.get(int(s["yerel"])) if s.get("yerel") else None
    if o is None: continue
    used += 1
    for mi, m in enumerate(MODELS):
        f = load_prev(m, s["id"])
        for li, L in enumerate(LAGS):
            fs = np.full(NH, np.nan, np.float32)                       # fs[h] = model damgası h + L
            if L >= 0: fs[:NH - L] = f[L:]
            else: fs[-L:] = f[:NH + L]
            k = ~np.isnan(o) & ~np.isnan(fs)
            ow, fw = o >= 0.1, fs >= 0.1
            for hh in range(24):
                kk = k & (HOUR == hh)
                oo, ff = o[kk].astype(float), fs[kk].astype(float)
                A[mi, li, hh] += [np.sum(ow[kk] & fw[kk]), np.sum(ow[kk] & ~fw[kk]), np.sum(~ow[kk] & fw[kk]), np.sum(~ow[kk] & ~fw[kk]),
                                  kk.sum(), oo.sum(), ff.sum(), (oo * oo).sum(), (ff * ff).sum(), (oo * ff).sum()]
    print(f"\r{used}/{NST} istasyon", end="", flush=True)
print()

def ets(a):
    h, mi, fa, cn = a[..., 0], a[..., 1], a[..., 2], a[..., 3]; n = h + mi + fa + cn
    r = (h + mi) * (h + fa) / np.maximum(n, 1)
    return (h - r) / np.maximum(h + mi + fa - r, 1e-9)

def corr(a):
    n, so, sf, soo, sff, sof = (a[..., j] for j in range(4, 10))
    cov = sof / n - so / n * sf / n
    return cov / np.sqrt(np.maximum(soo / n - (so / n) ** 2, 1e-12) * np.maximum(sff / n - (sf / n) ** 2, 1e-12))

print(f"\nGözlem SAAT h (h.00–h.59) ile model damgası h+L · {used} istasyon · 2025-01 … 2026-10 · gün 0\n")
print("Bütün saatler (ETS ≥ 0,1 mm / korelasyon):")
print(f"{'model':8s} " + " ".join(f"{'L='+str(L):>15s}" for L in LAGS))
for mi, m in enumerate(MODELS):
    tot = A[mi].sum(1)
    print(f"{NAMES[m]:8s} " + " ".join(f"{ets(tot[li]):7.3f} / {corr(tot[li]):5.3f}" for li in range(len(LAGS))))

print("\nSaat saat (UTC): en iyi L (ETS'e göre) ve L=1 ile L=0 ETS farkı")
print(f"{'saat':>4s} " + " ".join(f"{NAMES[m]:>14s}" for m in MODELS))
for hh in range(24):
    cells = []
    for mi in range(len(MODELS)):
        e = [ets(A[mi, li, hh]) for li in range(len(LAGS))]
        best = LAGS[int(np.argmax(e))]
        cells.append(f"L={best:+d} ({e[2] - e[1]:+.3f})")
    print(f"{hh:4d} " + " ".join(f"{c:>14s}" for c in cells))

# --- AIFS: eşit blokların bittiği damga (Single Runs) ---
ends = np.zeros(24, int); seen = 0
for s in stations[:NST]:
    d = ML / "single" / "ecmwf_aifs025_single" / s["id"]
    for f in sorted(d.glob("*.json.gz"))[:2] if d.exists() else []:
        D = json.load(gzip.open(f, "rt"))
        vi = D["vars"].index("precipitation"); H = D["hours"]
        for k, b in D["runs"].items():
            if not b: continue
            a = np.frombuffer(base64.b64decode(b), "<i2").reshape(len(D["vars"]), H)[vi][:48].astype(int)
            h0 = int(k[11:13])
            for j in range(1, 47):
                if a[j] > 0 and a[j] == a[j - 1] and a[j + 1] != a[j]:      # eşit bloğun son damgası
                    ends[(h0 + j) % 24] += 1
            seen += 1
if seen:
    print(f"\nAIFS Single Runs ({seen} run): eşit yağış bloklarının son damgası (UTC saat → sayı)")
    print("  " + "  ".join(f"{h:02d}:{ends[h]}" for h in range(24) if ends[h]))
    print("  Önceki saat kuralında bloklar 00/06/12/18 UTC damgasında biter.")
