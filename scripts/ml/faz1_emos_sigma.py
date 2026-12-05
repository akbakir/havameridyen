"""Faz 1 ek — EMOS CRPS 60 gün için belirsizlik aralığının (σ) kalibrasyonu (1 Ara 2026)

faz1_emos.py: CRPS 60 gün ortalama tahminde en iyi, ama %80 aralığı yalnız %74–76 tutuyor (dar). Burada ortalama (μ) aynı
kalır, σ için üç seçenek denenir:
  s_kendi     CRPS 60 günün kendi σ'sı (e^g + e^h·S²)                                      — faz1_emos ile aynı
  s_genis     σ genişleyen pencerede ridge EMOS'un (bugünkü EMOS) σ'sı: c + d·S²
  s_kat       s_kendi × k; k = son 60 günün ÖRNEKLEM DIŞI tahminlerinden: |z| = |gözlem − μ| / σ'nın %80 kantili ÷ 1,2816
              (yalnız geçmişteki gerçek tahminler kullanılır; ilk haftalar için test yılından 2 ay önce ısınma koşusu)
Karşılaştırma için bugünkü EMOS (μ ve σ ridge, genişleyen pencere) de raporlanır.

Ölçütler (öncü 0–6): MAE, CRPS, %50 / %80 / %95 aralıkların tutma oranı, %80 aralığın ortalama genişliği (°C);
öncü 1 için ay ay %80 tutma oranı. Test Kas 2025 – Eki 2026, 243 istasyon, aynı saatler.
Çıktı: ml-data/faz1/emos_sigma.csv, emos_sigma_ay.csv, emos_sigma_ozet.txt
Kullanım:  python scripts/ml/faz1_emos_sigma.py [--test]      (gerekir: scipy; ~50–70 dk)
"""
import sys, json, gzip, time, pathlib, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import pandas as pd
    import pyarrow  # noqa: F401
    from scipy.optimize import minimize
    from scipy.special import ndtr
except ImportError as e:
    sys.exit(f"Eksik paket: {e.name}. Kurmak için:  python -m pip install pandas pyarrow scipy")

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"; OUT = ML / "faz1"; OUT.mkdir(parents=True, exist_ok=True)
TEST = "--test" in sys.argv
MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NMOD, NL = len(MODELS), 7
T0 = np.datetime64("2024-01-01T00:00")
NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
def hix(s): return int((np.datetime64(s) - T0) / np.timedelta64(1, "h"))
TE0, TE1 = hix("2025-11-01T00:00"), hix("2026-11-01T00:00")
DT = pd.date_range("2024-01-01", periods=NH, freq="h")
HOUR = DT.hour.values; MONTH = DT.month.values - 1
HMON = (DT.year.values - 2024) * 12 + DT.month.values - 1
TEST_MONTHS = sorted(set(HMON[TE0:TE1].tolist()))
RUN_MONTHS = [TEST_MONTHS[0] - 2, TEST_MONTHS[0] - 1] + TEST_MONTHS          # 2 ay ısınma (k için geçmiş)
MIN_H, SHRINK, WIN, STEP = 480, 20.0, 60 * 24, 14 * 24
Z50, Z80, Z95 = 0.6745, 1.2816, 1.9600
METHODS = ["emos_bugun", "crps60_s_kendi", "crps60_s_genis", "crps60_s_kat"]
SQPI = 1 / np.sqrt(np.pi)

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

def fit_ridge(A, S2, y):
    lam = np.eye(A.shape[1]); lam[0, 0] = 0
    b = np.linalg.solve(A.T @ A + lam, A.T @ y)
    c, d = np.linalg.lstsq(np.c_[np.ones(len(y)), S2], (y - A @ b) ** 2, rcond=None)[0]
    return b, max(c, 0.05), max(d, 0.0)

def fit_crps(A, S2, y, pen, warm=None):
    if warm is not None and len(warm) == A.shape[1] + 2:
        th0 = warm
    else:
        b0, c0, d0 = fit_ridge(A, S2, y)
        th0 = np.r_[b0, np.log(c0), np.log(max(d0, 1e-3))]
    k = A.shape[1]; n = len(y); lam = 1.0 / n
    def f(th):
        b, g, h = th[:k], th[k], th[k + 1]
        mu = A @ b; s = np.sqrt(np.exp(g) + np.exp(h) * S2)
        z = (y - mu) / s; Phi = ndtr(z); phi = np.exp(-z * z / 2) / np.sqrt(2 * np.pi)
        L = s * (z * (2 * Phi - 1) + 2 * phi - SQPI)
        ds = 2 * phi - SQPI
        gb = A.T @ (-(2 * Phi - 1)) / n + 2 * lam * b * pen
        return L.mean() + lam * np.sum(pen * b * b), np.r_[gb, np.mean(ds * np.exp(g) / (2 * s)), np.mean(ds * np.exp(h) * S2 / (2 * s))]
    r = minimize(f, th0, jac=True, method="L-BFGS-B", options={"maxiter": 80, "ftol": 1e-7, "gtol": 1e-5})
    th = r.x if np.all(np.isfinite(r.x)) else th0
    return th[:k], float(np.exp(th[k])), float(np.exp(th[k + 1])), th

stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
if "--gozlem" in sys.argv:                                   # yalnız grup = gozlem (19 YEREL istasyonu; 5 Ara'da stations.json'a katıldı)
    stations = [x for x in stations if x.get("grup") == "gozlem" and x.get("lat") is not None]
    OUT = ML / "faz1_gozlem"; OUT.mkdir(parents=True, exist_ok=True)
    print(f"--gozlem: {len(stations)} istasyon · çıktılar {OUT}")
KON = {x["id"] for x in json.load(open(ROOT / "data/ml/kontrol_istasyonlari.json", encoding="utf-8")).get("istasyonlar", [])}
if "--kontrol" in sys.argv:                                  # yalnız kontrol listesi (data/ml/kontrol_istasyonlari.json; 5 Ara)
    stations = [x for x in stations if x["id"] in KON]
    OUT = ML / "faz1_kontrol"; OUT.mkdir(parents=True, exist_ok=True)
    print(f"--kontrol: {len(stations)} istasyon · çıktılar {OUT}")
elif "--kontrolsuz" in sys.argv:                             # kontrol listesi dışındakiler
    stations = [x for x in stations if x["id"] not in KON]
    print(f"--kontrolsuz: {len(stations)} istasyon ({len(KON)} kontrol istasyonu dışarıda)")
if TEST: stations = stations[:4]
NS = len(stations)
obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
ob = pd.read_parquet(obsf, columns=["no", "t", "ts", "qc"])
ob = ob[ob.t.notna()]                     # parametre bazlı QC (5 Ara): yerel-qc.py bayraklı değeri yalnız kendi sütununda NaN yapar; satırın tamamı atılmaz
ts = ob.ts.dt.tz_convert(None) if ob.ts.dt.tz is not None else ob.ts
ob["it"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
OT = {}
for no, g in ob.groupby("no"):
    k = (g.it >= 0) & (g.it < NH) & g.t.notna()
    a = np.full(NH, np.nan, np.float32); a[g.it[k].values] = g.t[k].values; OT[int(no)] = a
del ob
print(f"Gözlem: {obsf.name} · {len(OT)} istasyon")

AGG = np.zeros((len(METHODS), NL, 7))       # n, Σ|e|, Σcrps, tut50, tut80, tut95, Σgenişlik80
AYC = np.zeros((len(METHODS), 12, 2))        # öncü 1: n, tut80
KAT = []                                     # öncü, k

def station(P, obs):
    okO = ~np.isnan(obs)
    for n in range(NL):
        X = P[:, n].astype(float)
        te = okO.copy(); te[:TE0] = False; te[TE1:] = False
        if te.sum() < 500: continue
        MU = {k: np.full(NH, np.nan) for k in METHODS}; SG = {k: np.full(NH, np.nan) for k in METHODS}
        SGEN = np.full(NH, np.nan)                     # genişleyen ridge σ, CRPS 60'ın modelleriyle değil kendi modelleriyle
        OOS = np.full(NH, np.nan)                      # CRPS 60 örneklem dışı |z| (s_kendi'ye göre)
        WARM = {}
        for mi in RUN_MONTHS:
            mon = okO & (HMON == mi)
            if not mon.any(): continue
            past = okO & (HMON < mi)
            nh = np.array([np.sum(past & ~np.isnan(X[m])) for m in range(NMOD)])
            av = [m for m in range(NMOD) if nh[m] >= MIN_H]
            if len(av) < 3: continue
            Xc = X.copy()
            for m in av:
                k = past & ~np.isnan(X[m]); e = X[m, k] - obs[k]
                bh = np.bincount(HOUR[k], e, 24) / (np.bincount(HOUR[k], minlength=24) + SHRINK)
                r = e - bh[HOUR[k]]; hmk = HOUR[k] * 12 + MONTH[k]
                bhm = np.bincount(hmk, r, 288) / (np.bincount(hmk, minlength=288) + SHRINK)
                Xc[m] = X[m] - bh[HOUR] - bhm[HOUR * 12 + MONTH]
            # bugünkü EMOS (genişleyen, ridge)
            ae = sorted(av, key=lambda m: -nh[m])
            while len(ae) >= 3:
                full = ~np.isnan(Xc[ae]).any(0); ktr = past & full
                if ktr.sum() >= 1000: break
                ae = ae[:-1]
            if len(ae) >= 3:
                Z = Xc[ae]; A = np.c_[np.ones(ktr.sum()), Z[:, ktr].T]
                b, c, d = fit_ridge(A, np.var(Z[:, ktr], 0), obs[ktr])
                kh = mon & full
                MU["emos_bugun"][kh] = np.c_[np.ones(kh.sum()), Z[:, kh].T] @ b
                SGEN[kh] = np.sqrt(c + d * np.var(Z[:, kh], 0))
            # CRPS 60 gün, 2 haftada bir
            idx = np.where(HMON == mi)[0]; m0, m1 = idx[0], idx[-1] + 1
            for w0 in range(m0, m1, STEP):
                w1 = min(w0 + STEP, m1); wk = np.zeros(NH, bool); wk[w0:w1] = True; wk &= mon
                if not wk.any(): continue
                win = np.zeros(NH, bool); win[max(0, w0 - WIN):w0] = True; win &= okO
                cov = np.array([np.mean(~np.isnan(Xc[m, win])) if win.any() else 0 for m in range(NMOD)])
                ms = [m for m in np.argsort(-cov) if cov[m] >= 0.4 and m in av]
                while len(ms) >= 3:
                    fullw = ~np.isnan(Xc[ms]).any(0); ktr = win & fullw
                    if ktr.sum() >= int(WIN * 0.4): break
                    ms = ms[:-1]
                if len(ms) < 3: continue
                Z = Xc[ms]; kh = wk & fullw
                if not kh.any(): continue
                A = np.c_[np.ones(ktr.sum()), Z[:, ktr].T]; S2 = np.var(Z[:, ktr], 0)
                key = tuple(ms)
                b, c, d, WARM[key] = fit_crps(A, S2, obs[ktr], np.r_[0, np.ones(len(ms))], WARM.get(key))
                mu = np.c_[np.ones(kh.sum()), Z[:, kh].T] @ b; sg = np.sqrt(c + d * np.var(Z[:, kh], 0))
                # k: son 60 günün örneklem dışı |z| değerlerinden (bu blok başlamadan önce)
                hist = np.zeros(NH, bool); hist[max(0, w0 - WIN):w0] = True
                zz = OOS[hist]; zz = zz[~np.isnan(zz)]
                kf = float(np.clip(np.quantile(zz, 0.8) / Z80, 0.8, 2.0)) if zz.size >= 200 else np.nan
                for kk in ("crps60_s_kendi", "crps60_s_genis", "crps60_s_kat"): MU[kk][kh] = mu
                SG["crps60_s_kendi"][kh] = sg
                SG["crps60_s_kat"][kh] = sg * kf
                OOS[kh] = np.abs(obs[kh] - mu) / sg
                if not np.isnan(kf) and HMON[w0] >= TEST_MONTHS[0]: KAT.append((n, kf))
        SG["emos_bugun"] = SGEN; SG["crps60_s_genis"] = SGEN
        common = te.copy()
        for k in METHODS: common &= ~np.isnan(MU[k]) & ~np.isnan(SG[k])
        if common.sum() == 0: continue
        o = obs[common]; mon_ = HMON[common] - TEST_MONTHS[0]
        for j, k in enumerate(METHODS):
            mu, sg = MU[k][common], SG[k][common]; az = np.abs(o - mu) / sg
            AGG[j, n] += [o.size, np.abs(o - mu).sum(), crps(mu, sg, o).sum(), np.sum(az <= Z50), np.sum(az <= Z80),
                          np.sum(az <= Z95), (2 * Z80 * sg).sum()]
            if n == 1:
                np.add.at(AYC[j, :, 0], mon_, 1); np.add.at(AYC[j, :, 1], mon_, (az <= Z80).astype(float))

t0 = time.time()
for si, s in enumerate(stations):
    no = int(s["yerel"]) if s.get("yerel") else None
    if no in OT: station(np.stack([load(m, s["id"]) for m in MODELS]), OT[no])
    el = time.time() - t0
    print(f"[{si+1}/{NS}] {s['id']} tamam · {el/60:.1f} dk · kalan ≈ {el/(si+1)*(NS-si-1)/60:.0f} dk", flush=True)

rows = []
for j, k in enumerate(METHODS):
    for n in range(NL):
        c = AGG[j, n]
        if c[0] == 0: continue
        rows.append(dict(yontem=k, oncu_gun=n, n=int(c[0]), mae=round(c[1] / c[0], 3), crps=round(c[2] / c[0], 3),
                         tut50=round(c[3] / c[0], 3), tut80=round(c[4] / c[0], 3), tut95=round(c[5] / c[0], 3),
                         genislik80=round(c[6] / c[0], 2)))
R = pd.DataFrame(rows); R.to_csv(OUT / "emos_sigma.csv", index=False)
ay = pd.DataFrame({k: np.round(AYC[j, :, 1] / np.maximum(AYC[j, :, 0], 1), 3) for j, k in enumerate(METHODS)},
                  index=[str(DT[np.argmax(HMON == m)].strftime("%Y-%m")) for m in TEST_MONTHS])
ay.index.name = "ay"; ay.to_csv(OUT / "emos_sigma_ay.csv")
K = pd.DataFrame(KAT, columns=["oncu_gun", "k"])
with open(OUT / "emos_sigma_ozet.txt", "w", encoding="utf-8") as fo:
    fo.write(f"EMOS CRPS 60 gün — belirsizlik aralığı kalibrasyonu, {NS} istasyon, test Kas 2025 – Eki 2026, sıcaklık\n\n")
    for col, lab in (("mae", "MAE (°C)"), ("crps", "CRPS"), ("tut50", "%50 aralığın tutma oranı"), ("tut80", "%80 aralığın tutma oranı"),
                     ("tut95", "%95 aralığın tutma oranı"), ("genislik80", "%80 aralığın ortalama genişliği (°C)")):
        fo.write(f"{lab}, öncü günü × yöntem:\n{R.pivot(index='yontem', columns='oncu_gun', values=col).reindex(METHODS).to_string()}\n\n")
    fo.write("Öncü 1, ay ay %80 tutma oranı:\n" + ay.to_string() + "\n\n")
    if not K.empty:
        fo.write("Genişletme katsayısı k (s_kat), öncü günü → ortanca [%10–%90]:\n")
        for n, g in K.groupby("oncu_gun"):
            fo.write(f"  {n}: {g.k.median():.2f} [{g.k.quantile(0.1):.2f}–{g.k.quantile(0.9):.2f}]\n")
print((OUT / "emos_sigma_ozet.txt").read_text(encoding="utf-8"))
print(f"Çıktılar: {OUT} · toplam {(time.time() - t0) / 60:.1f} dk")
