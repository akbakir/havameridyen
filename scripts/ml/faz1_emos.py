"""Faz 1 ek — plandaki EMOS (CRPS en küçükleme, kayan pencere) ile bugünkü EMOS'un kıyası (1 Ara 2026)

Plan (ml-tahmin-yol-haritasi, madde 3): μ = a + Σ bᵢ·modelᵢ, σ² = c + d·(dağınıklık)², parametreler CRPS en küçüklenerek
ve son 30–60 günle (kayan pencere) eğitilir. faz1.py'deki EMOS bundan iki noktada ayrılıyordu: (1) μ ridge regresyonla,
σ² hata kareleri regresyonuyla bulunuyor (CRPS değil); (2) pencere genişleyen (o aydan önceki bütün veri), aylık yenileme.

Test yılı Kas 2025 – Eki 2026, sıcaklık, öncü günü 0–6, 243 istasyon, Previous Runs, YEREL saatlik gözlem.
Yöntemler (hepsi aynı saatlerde kıyaslanır):
  ortanca5_ham        sitedeki ortanca (5 model)
  emos_bugun          faz1.py'deki EMOS: sapması düzeltilmiş modeller, ridge + yayılım regresyonu, genişleyen pencere, aylık
  emos_crps_genis     aynı girdi ve pencere, parametreler CRPS en küçüklemeyle  (yalnız kayıp fonksiyonunun etkisi)
  emos_crps30         sapması düzeltilmiş modeller, CRPS, son 30 gün, 2 haftada bir yenileme  (plan)
  emos_crps60         aynı, son 60 gün  (plan)
  emos_crps60_ham     ham modeller + gün içi harmonikler (24 ve 12 saatlik sin/cos), CRPS, son 60 gün, 2 haftada bir
                      (sapma düzeltmesi yok; sapmayı pencere ve harmonikler öğrenir — planın en yalın hâli)
Sapma düzeltmesi faz1.py ile aynı: istasyon × saat + istasyon × saat × ay kalıntısı, n + 20 büzülme, o aydan önceki veriyle.
Kayan pencerede, pencerede en az %40 saat dolu olan modeller girer; satır sayısı yetmezse en seyrek model çıkar.

Ölçütler: MAE, RMSE, CRPS, %80 aralığın kapsama oranı (ortancada CRPS yok); öncü 1 için ay ay MAE ve istasyon kazancı.
Çıktı: ml-data/faz1/emos_karsilastirma.csv, emos_ay.csv, emos_istasyon.csv, emos_ozet.txt
Kullanım:  python scripts/ml/faz1_emos.py [--test]      (gerekir: scipy)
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
NMOD, NL = len(MODELS), 7                                         # öncü 0–6 (ICON 7. günü vermiyor)
T0 = np.datetime64("2024-01-01T00:00")
NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
def hix(s): return int((np.datetime64(s) - T0) / np.timedelta64(1, "h"))
TE0, TE1 = hix("2025-11-01T00:00"), hix("2026-11-01T00:00")
DT = pd.date_range("2024-01-01", periods=NH, freq="h")
HOUR = DT.hour.values; MONTH = DT.month.values - 1
HMON = (DT.year.values - 2024) * 12 + DT.month.values - 1
TEST_MONTHS = sorted(set(HMON[TE0:TE1].tolist()))
MIN_H, SHRINK = 480, 20.0
HARM = np.c_[np.sin(2 * np.pi * HOUR / 24), np.cos(2 * np.pi * HOUR / 24),
             np.sin(4 * np.pi * HOUR / 24), np.cos(4 * np.pi * HOUR / 24)]
METHODS = ["ortanca5_ham", "emos_bugun", "emos_crps_genis", "emos_crps30", "emos_crps60", "emos_crps60_ham"]
EMOS = METHODS[1:]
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

# ---------- EMOS eğitimleri ----------
def fit_ridge(A, S2, y):
    lam = np.eye(A.shape[1]); lam[0, 0] = 0
    b = np.linalg.solve(A.T @ A + lam, A.T @ y)
    c, d = np.linalg.lstsq(np.c_[np.ones(len(y)), S2], (y - A @ b) ** 2, rcond=None)[0]
    return b, max(c, 0.05), max(d, 0.0)

def fit_crps(A, S2, y, pen, warm=None):
    """μ = A·b, σ² = e^g + e^h·S2; ortalama CRPS + ridge (pen sütunlarında) en küçüklenir.
    warm: bir önceki eğitimin parametreleri (aynı boyutta ise başlangıç olarak kullanılır — hız)."""
    if warm is not None and len(warm) == A.shape[1] + 2:
        th0 = warm
    else:
        b0, c0, d0 = fit_ridge(A, S2, y)
        th0 = np.r_[b0, np.log(c0), np.log(max(d0, 1e-3))]
    k = A.shape[1]; n = len(y); lam = 1.0 / n
    def f(th):
        b, g, h = th[:k], th[k], th[k + 1]
        mu = A @ b; s2 = np.exp(g) + np.exp(h) * S2; s = np.sqrt(s2)
        z = (y - mu) / s; Phi = ndtr(z); phi = np.exp(-z * z / 2) / np.sqrt(2 * np.pi)
        L = s * (z * (2 * Phi - 1) + 2 * phi - SQPI)
        dmu = -(2 * Phi - 1); ds = 2 * phi - SQPI
        gb = A.T @ dmu / n + 2 * lam * b * pen
        gg = np.mean(ds * np.exp(g) / (2 * s)); gh = np.mean(ds * np.exp(h) * S2 / (2 * s))
        return L.mean() + lam * np.sum(pen * b * b), np.r_[gb, gg, gh]
    r = minimize(f, th0, jac=True, method="L-BFGS-B", options={"maxiter": 80, "ftol": 1e-7, "gtol": 1e-5})
    th = r.x if np.all(np.isfinite(r.x)) else th0
    return th[:k], float(np.exp(th[k])), float(np.exp(th[k + 1])), th

def predict(b, c, d, A, S2):
    return A @ b, np.sqrt(c + d * S2)

# ---------- gözlem ----------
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

# ---------- birikim ----------
AGG = np.zeros((len(METHODS), NL, 6))            # n, Σe, Σ|e|, Σe², Σcrps, kapsama80
AYM = np.zeros((len(METHODS), 12, 2))            # öncü 1: n, Σ|e| (test ayları)
IST = np.zeros((NS, len(METHODS), 2))            # öncü 1: n, Σ|e|
WEEK = 14 * 24                                   # kayan pencerede yenileme: 2 haftada bir (hız; 1 Ara)

def window_models(X, k, minfrac):
    """kayan pencerede yeterince dolu modeller (en doludan seyreğe)"""
    cov = np.array([np.mean(~np.isnan(X[m, k])) if k.any() else 0 for m in range(X.shape[0])])
    return [m for m in np.argsort(-cov) if cov[m] >= minfrac]

def station(si, P, obs):
    okO = ~np.isnan(obs)
    for n in range(NL):
        X = P[:, n].astype(float)
        te = okO.copy(); te[:TE0] = False; te[TE1:] = False
        if te.sum() < 500: continue
        F = {k: np.full(NH, np.nan) for k in METHODS}; S = {k: np.full(NH, np.nan) for k in EMOS}
        WARM = {}                                                    # kayan pencere: (yöntem, modeller) → son parametreler
        c5 = np.sum(~np.isnan(X[:5]), 0)
        F["ortanca5_ham"] = np.where(c5 >= 3, np.nanmedian(X[:5], 0), np.nan)
        for mi in TEST_MONTHS:
            here = te & (HMON == mi)
            if not here.any(): continue
            past = okO & (HMON < mi)
            nh = np.array([np.sum(past & ~np.isnan(X[m])) for m in range(NMOD)])
            av = [m for m in range(NMOD) if nh[m] >= MIN_H]
            if len(av) < 3: continue
            Xc = X.copy()
            for m in av:                                            # faz1.py ile aynı sapma düzeltmesi
                k = past & ~np.isnan(X[m]); e = X[m, k] - obs[k]
                bh = np.bincount(HOUR[k], e, 24) / (np.bincount(HOUR[k], minlength=24) + SHRINK)
                r = e - bh[HOUR[k]]; hmk = HOUR[k] * 12 + MONTH[k]
                bhm = np.bincount(hmk, r, 288) / (np.bincount(hmk, minlength=288) + SHRINK)
                Xc[m] = X[m] - bh[HOUR] - bhm[HOUR * 12 + MONTH]
            # --- genişleyen pencere: bugünkü EMOS ve aynı girdiyle CRPS ---
            ae = sorted(av, key=lambda m: -nh[m])
            while len(ae) >= 3:
                full = ~np.isnan(Xc[ae]).any(0); ktr = past & full
                if ktr.sum() >= 1000: break
                ae = ae[:-1]
            if len(ae) >= 3:
                Z = Xc[ae]; A = np.c_[np.ones(ktr.sum()), Z[:, ktr].T]; S2 = np.var(Z[:, ktr], 0); y = obs[ktr]
                kh = here & full; Ah = np.c_[np.ones(kh.sum()), Z[:, kh].T]; S2h = np.var(Z[:, kh], 0)
                pen = np.r_[0, np.ones(len(ae))]
                b, c, d = fit_ridge(A, S2, y)
                F["emos_bugun"][kh], S["emos_bugun"][kh] = predict(b, c, d, Ah, S2h)
                wk_ = ("genis", tuple(ae))
                b, c, d, WARM[wk_] = fit_crps(A, S2, y, pen, WARM.get(wk_))
                F["emos_crps_genis"][kh], S["emos_crps_genis"][kh] = predict(b, c, d, Ah, S2h)
            # --- kayan pencere, haftalık yenileme ---
            idx = np.where(HMON == mi)[0]; m0, m1 = idx[0], idx[-1] + 1
            for w0 in range(m0, m1, WEEK):
                w1 = min(w0 + WEEK, m1); wk = np.zeros(NH, bool); wk[w0:w1] = True; wk &= here
                if not wk.any(): continue
                for key, days, src, harm in (("emos_crps30", 30, Xc, False), ("emos_crps60", 60, Xc, False),
                                             ("emos_crps60_ham", 60, X, True)):
                    win = np.zeros(NH, bool); win[max(0, w0 - days * 24):w0] = True; win &= okO
                    need = int(days * 24 * 0.4)
                    ms = [m for m in window_models(src, win, 0.4) if (harm or m in av)]
                    while len(ms) >= 3:
                        fullw = ~np.isnan(src[ms]).any(0); ktr = win & fullw
                        if ktr.sum() >= need: break
                        ms = ms[:-1]
                    if len(ms) < 3: continue
                    Z = src[ms]; kh = wk & fullw
                    if not kh.any(): continue
                    H = HARM if harm else np.zeros((NH, 0))
                    A = np.c_[np.ones(ktr.sum()), H[ktr], Z[:, ktr].T]; S2 = np.var(Z[:, ktr], 0)
                    Ah = np.c_[np.ones(kh.sum()), H[kh], Z[:, kh].T]; S2h = np.var(Z[:, kh], 0)
                    pen = np.r_[0, np.zeros(H.shape[1]), np.ones(len(ms))]
                    wk_ = (key, tuple(ms))
                    b, c, d, WARM[wk_] = fit_crps(A, S2, obs[ktr], pen, WARM.get(wk_))
                    F[key][kh], S[key][kh] = predict(b, c, d, Ah, S2h)
        common = te.copy()
        for k in METHODS: common &= ~np.isnan(F[k])
        if common.sum() == 0: continue
        o = obs[common]; mon = HMON[common] - TEST_MONTHS[0]
        for j, k in enumerate(METHODS):
            e = F[k][common] - o
            cr = crps(F[k][common], S[k][common], o).sum() if k in S else 0.0
            cov = np.sum(np.abs(e) <= 1.2816 * S[k][common]) if k in S else 0
            AGG[j, n] += [e.size, e.sum(), np.abs(e).sum(), (e * e).sum(), cr, cov]
            if n == 1:
                IST[si, j] += [e.size, np.abs(e).sum()]
                np.add.at(AYM[j, :, 0], mon, 1); np.add.at(AYM[j, :, 1], mon, np.abs(e))

t0 = time.time()
for si, s in enumerate(stations):
    no = int(s["yerel"]) if s.get("yerel") else None
    if no in OT:
        station(si, np.stack([load(m, s["id"]) for m in MODELS]), OT[no])
    el = time.time() - t0
    print(f"[{si+1}/{NS}] {s['id']} tamam · {el/60:.1f} dk · kalan ≈ {el/(si+1)*(NS-si-1)/60:.0f} dk", flush=True)

# ---------- çıktılar ----------
rows = []
for j, k in enumerate(METHODS):
    for n in range(NL):
        c = AGG[j, n]
        if c[0] == 0: continue
        rows.append(dict(yontem=k, oncu_gun=n, n=int(c[0]), sapma=round(c[1] / c[0], 3), mae=round(c[2] / c[0], 3),
                         rmse=round(np.sqrt(c[3] / c[0]), 3),
                         crps=round(c[4] / c[0], 3) if k in EMOS else None,
                         kapsama80=round(c[5] / c[0], 3) if k in EMOS else None))
R = pd.DataFrame(rows); R.to_csv(OUT / "emos_karsilastirma.csv", index=False)
ay = pd.DataFrame({k: np.round(AYM[j, :, 1] / np.maximum(AYM[j, :, 0], 1), 3) for j, k in enumerate(METHODS)},
                  index=[str(DT[np.argmax(HMON == m)].strftime("%Y-%m")) for m in TEST_MONTHS])
ay.index.name = "ay"; ay.to_csv(OUT / "emos_ay.csv")
ist = pd.DataFrame({k: np.where(IST[:, j, 0] > 0, IST[:, j, 1] / np.maximum(IST[:, j, 0], 1), np.nan) for j, k in enumerate(METHODS)},
                   index=[s["id"] for s in stations]).round(3)
ist.index.name = "istasyon"; ist.to_csv(OUT / "emos_istasyon.csv")

with open(OUT / "emos_ozet.txt", "w", encoding="utf-8") as fo:
    fo.write(f"Plandaki EMOS (CRPS, kayan pencere) ile bugünkü EMOS — {NS} istasyon, test Kas 2025 – Eki 2026, sıcaklık\n\n")
    for col, lab in (("mae", "MAE (°C)"), ("rmse", "RMSE (°C)"), ("crps", "CRPS"), ("kapsama80", "%80 aralığın kapsama oranı")):
        p = R.pivot(index="yontem", columns="oncu_gun", values=col).reindex(METHODS)
        if col in ("crps", "kapsama80"): p = p.reindex(EMOS)
        fo.write(f"{lab}, öncü günü × yöntem:\n{p.to_string()}\n\n")
    fo.write("Öncü 1, ay ay MAE:\n" + ay.to_string() + "\n\n")
    g = ist.dropna()
    for k in EMOS[1:]:
        d_ = (g["emos_bugun"] - g[k]) / g["emos_bugun"]
        fo.write(f"Öncü 1, {k} ↔ emos_bugun: istasyonların %{100 * np.mean(d_ > 0):.1f}'inde daha iyi; "
                 f"ortanca kazanç %{100 * np.median(d_):.1f} (aralık %{100 * d_.min():.0f} … %{100 * d_.max():.0f})\n")
print((OUT / "emos_ozet.txt").read_text(encoding="utf-8"))
print(f"Çıktılar: {OUT} · toplam {(time.time() - t0) / 60:.1f} dk")
