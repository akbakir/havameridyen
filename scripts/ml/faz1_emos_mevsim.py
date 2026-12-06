"""Gözlemi kesilen istasyonda EMOS μ'sü nasıl eğitilmeli? — mevsim eşlemeli test (yapılacaklar 10 / R2b; 5 Ara 2026, Ali Kemal)

Sorun: açık kaynakta gözlemi olmayan 117 istasyonda (sicaklik.json durum = emos_mevsim) YEREL 17 Kas 2026'da bitti;
μ son 60 günle eğitilip donuyor. Bu test, gözlem kesildikten sonra hangi μ'nün en az kayıpla sürdüğünü ölçer.
Test yılı Kas 2025 – Eki 2026, öncü 0–6, 2 haftalık bloklar; sapma tabloları (istasyon × saat + × ay, o aydan önceki veri)
ve σ (genişleyen ridge, aylık) BÜTÜN yöntemlerde aynı — yalnız μ'nün eğitim penceresi değişir:
  ortanca5      sitedeki ortanca (5 model) — karşılaştırma
  canli60       son 60 gün (gözlem varken bugünkü yöntem; üst sınır)
  donuk30/90/180  60 günlük pencere, blok başından 30 / 90 / 180 gün önce bitiyor (gözlem o kadar gün önce kesilmiş)
  mevsim        geçen yılın aynı mevsimi: blok ortasının 365 gün öncesi ± 30 gün (her blok kendi mevsimiyle)
  genis         eldeki bütün geçmiş (tek, durağan μ)
Not: geçen yılın penceresinde bazı modellerin arşivi eksik (öncü ≥ 1: IFS Eki 2025, AIFS Şub 2025, UKMO Ağu 2024'ten);
mevsim yöntemi ilk test aylarında daha az modelle eğitilir — gerçekte (Ara 2026 →) bütün modellerin geçen yılı var.
Bu yüzden ay ay sonuç da verilir (Şub 2026 → daha adil).

Çıktı: ml-data/faz1/emos_mevsim.csv, emos_mevsim_ay.csv, emos_mevsim_ozet.txt
  python scripts/ml/faz1_emos_mevsim.py [--test]          (gerekir: pandas pyarrow scipy; ~1,5–3 saat)
"""
import sys, json, gzip, time, pathlib, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import pandas as pd
    import pyarrow  # noqa: F401
    from scipy.special import ndtr
except ImportError as e:
    sys.exit(f"Eksik paket: {e.name}. Kurmak için:  python -m pip install pandas pyarrow scipy")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from emos_ortak import MODELS, NMOD, NL, MIN_H, fit_crps, fit_ridge, mu_seti, sapma_tablolari, sg_seti  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"; OUT = ML / "faz1"; OUT.mkdir(parents=True, exist_ok=True)
TEST = "--test" in sys.argv
T0 = np.datetime64("2024-01-01T00:00")
NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
def hix(s): return int((np.datetime64(s) - T0) / np.timedelta64(1, "h"))
TE0, TE1 = hix("2025-11-01T00:00"), hix("2026-11-01T00:00")
DT = pd.date_range("2024-01-01", periods=NH, freq="h")
HOUR = DT.hour.values; MONTH = DT.month.values - 1
HMON = (DT.year.values - 2024) * 12 + DT.month.values - 1
TEST_MONTHS = sorted(set(HMON[TE0:TE1].tolist()))
D = 24; BLOK = 14 * D; WIN = 60 * D
METHODS = ["ortanca5", "canli60", "donuk30", "donuk90", "donuk180", "mevsim", "genis"]
EMOS = METHODS[1:]
Z80 = 1.2816; SQPI = 1 / np.sqrt(np.pi)


def hidx(t):
    return ((np.array(t, dtype="datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)


def load(model, sid):
    g = np.full((NL, NH), np.nan, np.float32)
    d = ML / "prev" / "sicaklik-ruzgar" / model / sid
    if not d.exists(): return g
    for f in sorted(d.glob("*.json.gz")):
        h = json.load(gzip.open(f))["hourly"]
        ix = hidx(h["time"]); ok = (ix >= 0) & (ix < NH)
        for n in range(NL):
            v = h.get("temperature_2m" if n == 0 else f"temperature_2m_previous_day{n}")
            if v is None: continue
            v = np.array([np.nan if x is None else x for x in v], np.float32)
            g[n, ix[ok]] = v[ok]
    return g


def crps(mu, sig, o):
    z = (o - mu) / sig
    return sig * (z * (2 * ndtr(z) - 1) + 2 * np.exp(-z * z / 2) / np.sqrt(2 * np.pi) - SQPI)


def pencere(yontem, w0, okO):
    w = np.zeros(NH, bool)
    if yontem == "canli60": w[max(0, w0 - WIN):w0] = True
    elif yontem.startswith("donuk"):
        a = int(yontem[5:]) * D; w[max(0, w0 - a - WIN):max(0, w0 - a)] = True
    elif yontem == "mevsim":
        c = w0 + BLOK // 2 - 365 * D; w[max(0, c - 30 * D):max(0, min(w0, c + 30 * D))] = True
    elif yontem == "genis": w[:w0] = True
    return w & okO


stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
kp = ROOT / "data/ml/emos/sicaklik.json"
GOZSUZ = set()
if kp.exists():
    GOZSUZ = {k for k, v in json.load(open(kp, encoding="utf-8"))["istasyonlar"].items() if v.get("durum") in ("emos_mevsim", "emos_genis")}
if TEST: stations = stations[:4]
NS = len(stations)
obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
ob = pd.read_parquet(obsf, columns=["no", "t", "ts"])
ob = ob[ob.t.notna()]                                   # parametre bazlı QC (madde 7)
ts = ob.ts.dt.tz_convert(None) if ob.ts.dt.tz is not None else ob.ts
ob["it"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
OT = {}
for no, g in ob.groupby("no"):
    k = (g.it >= 0) & (g.it < NH)
    a = np.full(NH, np.nan, np.float32); a[g.it[k].values] = g.t[k].values; OT[int(no)] = a
del ob
print(f"Gözlem: {obsf.name} · {len(OT)} istasyon · gözlemsiz (emos_mevsim) listesi: {len(GOZSUZ)} istasyon")

# birikim: [grup 0 = hepsi, 1 = gözlemsiz][yöntem][öncü] → n, Σ|e|, Σe, Σcrps, kapsama80
AGG = np.zeros((2, len(METHODS), NL, 5))
AYM = np.zeros((2, len(METHODS), 12, 2))                # öncü 1: n, Σ|e|
IST = np.zeros((NS, len(METHODS), 2))                   # öncü 1: n, Σ|e|


def station(si, P, obs, grup):
    okO = ~np.isnan(obs)
    for n in range(NL):
        X = P[:, n].astype(float)
        te = okO.copy(); te[:TE0] = False; te[TE1:] = False
        if te.sum() < 500: continue
        MU = {k: np.full(NH, np.nan) for k in METHODS}; SG = np.full(NH, np.nan)
        c5 = np.sum(~np.isnan(X[:5]), 0)
        MU["ortanca5"] = np.where(c5 >= 3, np.nanmedian(X[:5], 0), np.nan)
        for mi in TEST_MONTHS:
            mon = te & (HMON == mi)
            if not mon.any(): continue
            past = okO & (HMON < mi)
            nh = np.array([np.sum(past & ~np.isnan(X[m])) for m in range(NMOD)])
            av = [m for m in range(NMOD) if nh[m] >= MIN_H]
            if len(av) < 3: continue
            Xc = X.copy()
            for m in av:
                Xc[m] = X[m] - sapma_tablolari(X[m], obs, past, HOUR, MONTH)[MONTH, HOUR]
            ae, ktr = sg_seti(Xc, past, av, nh)
            if ae is None: continue
            Z = Xc[ae]
            _, c, d = fit_ridge(np.c_[np.ones(ktr.sum()), Z[:, ktr].T], np.var(Z[:, ktr], 0), obs[ktr])
            fullae = ~np.isnan(Z).any(0)
            SG[mon & fullae] = np.sqrt(c + d * np.var(Z[:, mon & fullae], 0))
            idx = np.where(HMON == mi)[0]; m0, m1 = idx[0], idx[-1] + 1
            for w0 in range(m0, m1, BLOK):
                wk = np.zeros(NH, bool); wk[w0:min(w0 + BLOK, m1)] = True; wk &= mon
                if not wk.any(): continue
                for y in EMOS:
                    win = pencere(y, w0, okO)
                    ms, kw = mu_seti(Xc, win, av)
                    if ms is None: continue
                    Zm = Xc[ms]
                    b = fit_crps(np.c_[np.ones(kw.sum()), Zm[:, kw].T], np.var(Zm[:, kw], 0), obs[kw], np.r_[0, np.ones(len(ms))])
                    kh = wk & ~np.isnan(Zm).any(0)
                    MU[y][kh] = np.c_[np.ones(kh.sum()), Zm[:, kh].T] @ b
        common = te & ~np.isnan(SG)
        for k in METHODS: common &= ~np.isnan(MU[k])
        if common.sum() == 0: continue
        o = obs[common]; s = SG[common]; mon_ = HMON[common] - TEST_MONTHS[0]
        for j, k in enumerate(METHODS):
            e = MU[k][common] - o
            cr = crps(MU[k][common], s, o).sum() if k in EMOS else 0.0
            cov = np.sum(np.abs(e) <= Z80 * s) if k in EMOS else 0
            for gidx in ((0, 1) if grup else (0,)):
                AGG[gidx, j, n] += [e.size, np.abs(e).sum(), e.sum(), cr, cov]
                if n == 1:
                    np.add.at(AYM[gidx, j, :, 0], mon_, 1); np.add.at(AYM[gidx, j, :, 1], mon_, np.abs(e))
            if n == 1:
                IST[si, j] += [e.size, np.abs(e).sum()]


t0 = time.time()
for si, s in enumerate(stations):
    no = int(s["yerel"]) if s.get("yerel") else None
    if no in OT:
        station(si, np.stack([load(m, s["id"]) for m in MODELS]), OT[no], s["id"] in GOZSUZ)
    el = time.time() - t0
    print(f"[{si+1}/{NS}] {s['id']}{' (gözlemsiz)' if s['id'] in GOZSUZ else ''} · {el/60:.1f} dk · "
          f"kalan ≈ {el/(si+1)*(NS-si-1)/60:.0f} dk", flush=True)

# ---------- çıktılar ----------
AY_AD = ["Kas", "Ara", "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki"]
rows = []
for gidx, gad in ((0, "hepsi"), (1, "gozlemsiz")):
    for j, k in enumerate(METHODS):
        for n in range(NL):
            a = AGG[gidx, j, n]
            if a[0] == 0: continue
            rows.append(dict(grup=gad, yontem=k, oncu=n, n=int(a[0]), mae=round(a[1] / a[0], 4), sapma=round(a[2] / a[0], 4),
                             crps=round(a[3] / a[0], 4) if k in EMOS else None, kapsama80=round(a[4] / a[0], 4) if k in EMOS else None))
R = pd.DataFrame(rows); R.to_csv(OUT / "emos_mevsim.csv", index=False)
ay = [dict(grup=g, yontem=k, ay=AY_AD[m], mae=round(AYM[gi, j, m, 1] / AYM[gi, j, m, 0], 4))
      for gi, g in ((0, "hepsi"), (1, "gozlemsiz")) for j, k in enumerate(METHODS) for m in range(12) if AYM[gi, j, m, 0]]
A = pd.DataFrame(ay); A.to_csv(OUT / "emos_mevsim_ay.csv", index=False)

L = [f"Mevsim eşlemeli EMOS testi — {time.strftime('%Y-%m-%d %H:%M')} · {NS} istasyon (gözlemsiz {len(GOZSUZ)}) · "
     f"test Kas 2025 – Eki 2026 · {(time.time()-t0)/60:.0f} dk", ""]
for g in ("hepsi", "gozlemsiz"):
    G = R[R.grup == g]
    if G.empty: continue
    for olc in ("mae", "crps"):
        T = G.pivot(index="yontem", columns="oncu", values=olc).reindex([m for m in METHODS if olc == "mae" or m in EMOS])
        L += [f"[{g}] {olc.upper()} (°C), öncü 0–6:", T.round(3).to_string(), ""]
    base = G[G.yontem == "canli60"].set_index("oncu").mae
    T = pd.DataFrame({k: (G[G.yontem == k].set_index("oncu").mae / base - 1) * 100 for k in EMOS[1:]}).T.round(1)
    L += [f"[{g}] MAE farkı canli60'a göre (%; + kötü):", T.to_string(), ""]
    K = G[G.yontem.isin(EMOS)].pivot(index="yontem", columns="oncu", values="kapsama80").reindex(EMOS)
    L += [f"[{g}] %80 aralığın tutma oranı (σ hepsinde aynı):", (K * 100).round(1).to_string(), ""]
    M = A[A.grup == g].pivot(index="yontem", columns="ay", values="mae").reindex(METHODS)[AY_AD]
    L += [f"[{g}] öncü 1, ay ay MAE (°C):", M.round(3).to_string(), ""]
ok = IST[:, METHODS.index("canli60"), 0] > 0
for k in ("mevsim", "donuk90", "genis"):
    j = METHODS.index(k); c = METHODS.index("canli60")
    r = IST[ok, j, 1] / IST[ok, j, 0] / (IST[ok, c, 1] / IST[ok, c, 0]) - 1
    L.append(f"İstasyon (öncü 1): {k} canli60'tan en çok %3 kötü olan istasyon oranı %{100 * np.mean(r <= 0.03):.1f}; "
             f"ortanca fark %{100 * np.median(r):+.1f}")
txt = "\n".join(L)
(OUT / "emos_mevsim_ozet.txt").write_text(txt + "\n", encoding="utf-8")
print("\n" + txt)
