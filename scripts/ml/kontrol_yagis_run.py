"""Yağış: Previous Runs'ta run sınırındaki saat (00/06/12/18 UTC) hangi run'dan geliyor? (29 Kas 2026)

Soru: Open-Meteo'da yağış "önceki saatin toplamı". Previous Runs previous_dayN, valid saat T için
  A) run = T'nin 6 saatlik dilim başı − N gün, öncü 24N … 24N+5   (00:00 değeri o run'ın 24N. saati; N = 0'da öncü 0!)
  B) run = (T − 1 saat)'in dilim başı − N gün, öncü 24N+1 … 24N+6 (00:00 değeri bir önceki run'ın 24N+6. saati)
Sınır dışındaki saatlerde A ile B aynı run'ı verir; fark yalnız 00, 06, 12, 18 UTC'de.
Single Runs (ml-data/single) her run'ın 0–191 saatini taşıdığı için bunu birebir sınayabiliriz.

Çıktı: ekrana model × N için sınır saatlerinde A / B eşleşme oranları, Single Runs'ta öncü 0 yağışının durumu
ve yağışlı bir günden örnek tablo. Ağ ya da anahtar gerekmez; yalnız yerel dosyaları okur.

  python scripts/ml/kontrol_yagis_run.py                 # varsayılan: 25 istasyon, Nis–Eki 2026
  python scripts/ml/kontrol_yagis_run.py --istasyon 30
"""
import base64, gzip, json, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"
MODELS = ["gfs_seamless", "icon_seamless", "ecmwf_ifs", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
MONTHS = [f"2026-{m:02d}" for m in range(4, 11)]
NST = int(sys.argv[sys.argv.index("--istasyon") + 1]) if "--istasyon" in sys.argv else 25
TOL = 0.051                                      # 0,1 mm saklama hassasiyeti
F = "%Y-%m-%dT%H:%M"

def load_single(model, sid):
    runs = {}
    for f in sorted((ML / "single" / model / sid).glob("*.json.gz")):
        d = json.load(gzip.open(f, "rt"))
        vi = d["vars"].index("precipitation"); sc = d["scale"][vi]; H = d["hours"]
        for k, b in d["runs"].items():
            if not b: continue
            a = np.frombuffer(base64.b64decode(b), "<i2").reshape(len(d["vars"]), H)[vi].astype(float)
            a[a == -32768] = np.nan
            runs[k] = a / sc
    return runs

def load_prev(model, sid):
    out = {}
    for m in MONTHS:
        f = ML / "prev" / "hava" / model / sid / f"{m}.json.gz"
        if not f.exists(): continue
        h = json.load(gzip.open(f, "rt"))["hourly"]
        for n in range(4):
            k = "precipitation" if n == 0 else f"precipitation_previous_day{n}"
            if k not in h: continue
            for t, v in zip(h["time"], h[k]):
                if v is not None: out[(n, t)] = v
    return out

def single_at(runs, run_dt, lead):
    a = runs.get(run_dt.strftime(F))
    if a is None or lead < 0 or lead >= len(a): return np.nan
    return a[lead]

stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
sids = [s["id"] for s in stations]
res = {}                                          # (model, n) → [sınır: n, A, B, ikisi, hiçbiri; iç: n, eşleşme]
lead0 = {}                                        # model → [run sayısı, öncü0 boş, öncü0 = 0, öncü0 > 0]
example = None
for model in MODELS:
    used = 0
    for sid in sids:
        if used >= NST: break
        if not (ML / "single" / model / sid).exists(): continue
        runs = load_single(model, sid)
        if not runs: continue
        prev = load_prev(model, sid)
        if not prev: continue
        used += 1
        L = lead0.setdefault(model, [0, 0, 0, 0])
        for a in runs.values():
            L[0] += 1; v = a[0]
            L[1 if np.isnan(v) else (2 if v == 0 else 3)] += 1
        for (n, t), pv in prev.items():
            if pv <= 0: continue                  # yalnız yağışlı saatler (sıfır eşleşmesi bilgi vermez)
            T = datetime.strptime(t, F)
            r = res.setdefault((model, n), [0, 0, 0, 0, 0, 0, 0])
            ra = T.replace(hour=T.hour // 6 * 6) - timedelta(days=n)
            Tb = T - timedelta(hours=1); rb = Tb.replace(hour=Tb.hour // 6 * 6) - timedelta(days=n)
            va = single_at(runs, ra, int((T - ra).total_seconds() // 3600))
            vb = single_at(runs, rb, int((T - rb).total_seconds() // 3600))
            if np.isnan(va) and np.isnan(vb): continue
            ma, mb = abs(va - pv) <= TOL, abs(vb - pv) <= TOL
            if T.hour % 6 == 0:
                r[0] += 1; r[1] += ma and not mb; r[2] += mb and not ma; r[3] += ma and mb; r[4] += not ma and not mb
                if example is None and n == 1 and pv >= 0.5 and model == "gfs_seamless":
                    example = (model, sid, T, runs, prev)
            else:
                r[5] += 1; r[6] += ma

print("Single Runs'ta öncü 0 (run başlangıç saati) yağışı:")
print(f"{'model':24s} {'run':>7s} {'boş':>7s} {'= 0':>7s} {'> 0':>7s}")
for m, (k, e, z, p) in lead0.items():
    print(f"{m:24s} {k:7d} {e:7d} {z:7d} {p:7d}")

print("\nPrevious Runs yağışlı saatler; sınır saatlerinde (00/06/12/18 UTC) hangi run? A = aynı dilimin run'ı (öncü 24N), B = önceki dilimin run'ı (öncü 24N+6)")
print(f"{'model':24s} {'N':>2s} {'sınır n':>8s} {'yalnız A':>9s} {'yalnız B':>9s} {'ikisi':>7s} {'hiçbiri':>8s} | {'iç saat n':>9s} {'eşleşme':>8s}")
for (m, n), r in sorted(res.items()):
    s = max(r[0], 1); i = max(r[5], 1)
    print(f"{m:24s} {n:2d} {r[0]:8d} {100*r[1]/s:8.1f}% {100*r[2]/s:8.1f}% {100*r[3]/s:6.1f}% {100*r[4]/s:7.1f}% | {r[5]:9d} {100*r[6]/i:7.1f}%")

if example:
    model, sid, T, runs, prev = example
    D = T.replace(hour=0) if T.hour else T - timedelta(days=1)
    print(f"\nÖrnek: {model} · {sid} · previous_day1, {T:%d %b %Y} çevresi (mm, önceki saatin toplamı)")
    print(f"{'valid UTC':17s} {'Prev day1':>9s} | {'00Z':>6s} {'06Z':>6s} {'12Z':>6s} {'18Z':>6s}  ← bir gün önceki run'lar; hücre = o run'ın bu saatteki değeri")
    base = T.replace(hour=0) - timedelta(hours=6)
    for h in range(0, 31):
        V = base + timedelta(hours=h)
        pv = prev.get((1, V.strftime(F)))
        cells = []
        for rh in (0, 6, 12, 18):
            for dd in (1, 2):
                R = (V - timedelta(days=dd)).replace(hour=rh)
                ld = int((V - R).total_seconds() // 3600)
                if 24 <= ld <= 30: break
            v = single_at(runs, R, ld) if 24 <= ld <= 30 else np.nan
            cells.append("" if np.isnan(v) else f"{v:.2f}/{ld}")
        print(f"{V:%Y-%m-%d %H:%M} {'' if pv is None else f'{pv:9.2f}'} | " + " ".join(f"{c:>9s}" for c in cells))
    print("Hücre biçimi: değer/öncü saati. Prev değeri hangi hücreyle aynıysa o run kullanılmış.")
