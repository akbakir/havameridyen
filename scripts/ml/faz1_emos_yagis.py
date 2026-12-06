"""Faz 1 — yağış EMOS'u: sansürlü kaydırılmış gamma (CSG), CRPS en küçükleme (yapılacaklar 4; 6 Ara 2026, Ali Kemal)

Hedef: TSİ gün toplamı (00.00–24.00; sitedeki günlük yağışla aynı gün), öncü günü 0–6.
Gözlem: YEREL saatlik (`ts_model` ile hizalı), günün 24 saati dolu; QC: 0…120 mm, YSABIT dışarıda, aynı > 0 değer ≥ 6 saat → boş.
Model: Previous Runs `prev/hava` (precipitation, previous_day1…6), 8 model; gün toplamı en az 12 saat varsa; gün başına ≥ 3 model.
Test yılı Kas 2025 – Eki 2026; her test ayının katsayıları o aydan önceki veriyle kurulur (aylık yeniden eğitim).

Dağılım (Scheuerer ve Hamill 2015): Y = max(0, X − δ), X ~ Gamma(ortalama μ, std σ).
  μ = softplus(a0 + a1·OY + a2·ORT)              OY = 0,2 mm'yi geçen model oranı, ORT = modellerin ortalaması
  σ = softplus(b0) + softplus(b1)·√μ + softplus(b2)·MD     MD = modeller arası ortalama mutlak fark
  δ = softplus(d0)                                  (sıfırda yığılma; P(Y = 0) = F_k(δ/θ))
CRPS kapalı biçimle (sayısal integralle sınandı) en küçüklenir.

Yöntemler:
  site5       sitedeki günlük kural (yağış veren modellerin ortancası; 5 model) — deterministik
  ortanca8    8 modelin gün toplamı ortancası — deterministik
  kantil8     ortanca8'e istasyon başına kantil eşleme (o aydan önceki bütün veri) — deterministik
  topluluk8   8 model ham topluluk: olasılık = eşiği geçen model oranı, CRPS topluluk formülüyle
  csg_genis   CSG, istasyon × öncü, o aydan önceki bütün veri
  csg_mevsim  CSG, istasyon × öncü, geçmiş yılların ve son günlerin ay ortası ± 60 günü (< 120 gün → o ay genis katsayıları)
  csg_model   CSG genis + model başına ağırlık (eksik model = mevcutların ortalaması; ağırlıklar eşite hafif çekilir)
  csg_havuz   CSG, bütün istasyonlar tek havuz (öncü × ay; ay ortası ± 60 gün, < 500 satırsa bütün geçmiş; ≤ 40 bin satır)
Deterministik yöntemlerde CRPS = MAE, olasılık 0/1.

Ölçütler: CRPS (mm) ve site5'e göre kazanç; ortanca tahminin MAE'si; Brier beceri skoru (iklime göre: istasyonun aynı takvim
ayındaki geçmiş sıklığı) 0,2 / 1 / 5 / 10 / 20 mm; ortancanın ETS'si ve sıklık sapması; toplam oranı (beklenen değer ve ortanca);
%80 aralık tutma oranı (rastgeleleştirilmiş PIT 0,1–0,9: sıfırdaki yığılma adil sayılır); güvenilirlik eğrisi (≥ 1 ve ≥ 10 mm); ay ay ve istasyon istasyon CRPS (öncü 1).

Çıktı: ml-data/faz1/emos_yagis.csv, emos_yagis_ay.csv, emos_yagis_istasyon.csv, emos_yagis_guven.csv, emos_yagis_ozet.txt
  python scripts/ml/faz1_emos_yagis.py [--test] [--is N] [--adimli] [--kontrol | --kontrolsuz]
  --adimli: model gün toplamında 3 / 6 saatlik adımları ve geçiş günlerini de say (çıktılar ml-data/faz1_adimli/)
  (gerekir: pandas pyarrow scipy; çekirdek sayısı kadar paralel — --is ile sınırlanır)
"""
import os, sys, json, gzip, time, pathlib, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import pandas as pd
    import pyarrow  # noqa: F401
    from scipy.special import gammainc, gammaincinv, betaln
    from scipy.optimize import minimize
except ImportError as e:
    sys.exit(f"Eksik paket: {e.name}. Kurmak için:  python -m pip install pandas pyarrow scipy")

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"
MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NMOD = len(MODELS); DEF5 = [0, 1, 2, 3, 4]
NL = 7                                     # öncü 0–6
T0 = np.datetime64("2024-01-01T00:00")
NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
OFF = 22                                   # yerel gün 01.00 … 24.00 damgaları (yağış önceki saatin toplamı)
ND = (NH - OFF) // 24
DATES = pd.DatetimeIndex(np.datetime64("2024-01-02") + np.arange(ND).astype("timedelta64[D]"))
DMONTH = DATES.month.values - 1; DOY = DATES.dayofyear.values
TEST_AYLAR = pd.date_range("2025-11-01", "2026-10-01", freq="MS")
AY_BAS = [int((np.datetime64(a.date()) - np.datetime64("2024-01-02")) / np.timedelta64(1, "D")) for a in TEST_AYLAR]
AY_SON = AY_BAS[1:] + [int((np.datetime64("2026-11-01") - np.datetime64("2024-01-02")) / np.timedelta64(1, "D"))]
NAY = len(TEST_AYLAR)
THR = [0.2, 1.0, 5.0, 10.0, 20.0]; NT = len(THR)
METH = ["site5", "ortanca8", "kantil8", "topluluk8", "csg_genis", "csg_mevsim", "csg_model", "csg_havuz"]
NM = len(METH); DETERM = {"site5", "ortanca8", "kantil8"}
MEVSIM_G = 60; MIN_GENIS = 200; MIN_MEVSIM = 120; HAVUZ_MAX = 40000; LAM = 0.2
K = 7 + 6 * NT                             # n, Σcrps, Σ|ort−o|, Σo, Σbeklenen, Σortanca, %80 tutma, (Brier, Brier iklim, h, m, fa, cn) × eşik
REL_THR = [1.0, 10.0]; NB = 10
ADIMLI = False


def hidx(t):
    return ((np.array(t, dtype="datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)


def gun_toplam(x, min_saat):
    y = x[..., OFF:OFF + ND * 24].reshape(*x.shape[:-1], ND, 24)
    c = np.sum(~np.isnan(y), -1); s = np.nansum(y, -1)
    s[c < min_saat] = np.nan
    return s


def gun_kapsar(m):
    """(…, 24) dolu-damga maskesi → gün kapsanıyor mu: ilk damga ≤ 06.00 TSİ, son damga ≥ 18.00 TSİ ve ardışık damgalar
    arası ≤ 6 saat. Damga birikimi önceki damgadan bu yana toplar (IFS: 90. saate dek 1, 144'e dek 3, sonra 6 saatlik;
    UKMO: 54'e dek 1, 144'e dek 3, 168'e dek 6 saatlik) — 1→3 ve 3→6 geçiş günleri de kapsanır."""
    c = m.sum(-1); ix = np.arange(24)
    ilk = np.where(c > 0, m.argmax(-1), 99)
    son = np.where(c > 0, 23 - m[..., ::-1].argmax(-1), -1)
    sira = np.where(m, ix, -1)
    onceki = np.maximum.accumulate(sira, axis=-1)                 # her saatte o ana dek son dolu damga
    bosluk = np.where(m[..., 1:], ix[1:] - onceki[..., :-1], 0)    # dolu damga ile bir önceki dolu damga arası
    return (c >= 4) & (ilk <= 5) & (son >= 17) & (bosluk.max(-1) <= 6)


def gun_toplam_adimli(x):
    """Model gün toplamı: ≥ 12 saat dolu YA DA gün 1 / 3 / 6 saatlik damgalarla kapsanıyor (--adimli)."""
    y = x[..., OFF:OFF + ND * 24].reshape(*x.shape[:-1], ND, 24)
    m = ~np.isnan(y); s = np.nansum(y, -1)
    s[~((m.sum(-1) >= 12) | gun_kapsar(m))] = np.nan
    return s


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


def site_kurali(T):                          # T: (m, nd) model gün toplamları
    wet = np.where(T >= 0.2 - 1e-9, T, np.nan)
    has = np.sum(~np.isnan(wet), 0) > 0
    return np.where(has, np.nanmedian(wet, 0), np.nanmedian(T, 0))


# ---------------- CSG ----------------
def sp(z): return np.logaddexp(0.0, z)
def isp(y): return float(np.log(np.expm1(y)))


Q0 = [isp(0.2), isp(0.8), isp(0.3), isp(0.5)]


def csg_param(p, oy, ort, md, Xi=None):
    if Xi is None:
        lin = p[0] + p[1] * oy + p[2] * ort; q = p[3:]
    else:
        lin = p[0] + p[1] * oy + p[2:2 + NMOD] @ Xi; q = p[2 + NMOD:]
    mu = np.maximum(sp(lin), 0.01)
    sig = np.maximum(sp(q[0]) + sp(q[1]) * np.sqrt(mu) + sp(q[2]) * md, 0.05)
    return mu, sig, sp(q[3])


def csg_crps(mu, sig, dl, y):
    k = (mu / sig) ** 2; th = sig ** 2 / mu
    yt = (y + dl) / th; ct = dl / th
    Fc = gammainc(k, ct); Fy = gammainc(k, yt)
    return (th * yt * (2 * Fy - 1) - th * ct * Fc ** 2
            + th * k * (1 + 2 * Fc * gammainc(k + 1, ct) - Fc ** 2 - 2 * gammainc(k + 1, yt))
            - th * k / np.pi * np.exp(betaln(0.5, k + 0.5)) * (1 - gammainc(2 * k, 2 * ct)))


def csg_fit(oy, ort, md, o, p0, Xi=None):
    def f(p):
        v = csg_crps(*csg_param(p, oy, ort, md, Xi), o).mean()
        if Xi is not None:
            w = p[2:2 + NMOD]; v += LAM * np.sum((w - w.mean()) ** 2)
        return v
    r = minimize(f, p0, method="L-BFGS-B", bounds=[(-15, 15)] * len(p0), options={"maxiter": 300})
    return r.x


def tutma(Flo, Fhi, a=0.1, b=0.9):
    """Rastgeleleştirilmiş PIT'in [a, b] aralığına düşme olasılığı (sıfırdaki yığılma için PIT ~ U(Flo, Fhi))."""
    w = Fhi - Flo
    kes = np.clip(np.minimum(Fhi, b) - np.maximum(Flo, a), 0, None)
    return np.where(w > 1e-9, kes / np.maximum(w, 1e-9), ((Fhi >= a) & (Fhi <= b)).astype(float))


def csg_ozet(mu, sig, dl, o):
    """Sansürlü kaydırılmış gammadan: P(Y ≥ eşik), ortanca, %80 aralık tutma (PIT), beklenen değer."""
    k = (mu / sig) ** 2; th = sig ** 2 / mu; ct = dl / th
    P = np.stack([1 - gammainc(k, (t + dl) / th) for t in THR])
    q5 = np.maximum(0.0, th * gammaincinv(k, 0.5) - dl)
    Fy = gammainc(k, (o + dl) / th)
    tut = tutma(np.where(o > 0, Fy, 0.0), Fy)
    ev = mu * (1 - gammainc(k + 1, ct)) - dl * (1 - gammainc(k, ct))
    return P, q5, tut, ev


def p0_varsayilan(model=False):
    return np.array([-1.0, 2.0] + ([1.0 / NMOD] * NMOD if model else [1.0]) + Q0)


# ---------------- özellikler ----------------
def ozellik(X):
    """X: (8, nd) model gün toplamları (NaN = yok) → sayı, ortalama, oy, MD, eksiği doldurulmuş X."""
    ok = ~np.isnan(X); c = ok.sum(0)
    ort = np.nanmean(X, 0)
    oy = np.where(c > 0, np.sum((X >= 0.2) & ok, 0) / np.maximum(c, 1), np.nan)
    s = np.zeros(X.shape[1]); n = np.zeros(X.shape[1])
    for i in range(NMOD):
        for j in range(i + 1, NMOD):
            b = ok[i] & ok[j]
            s += np.where(b, np.abs(X[i] - X[j]), 0); n += b
    md = np.where(n > 0, s / np.maximum(n, 1), 0.0)
    Xi = np.where(ok, X, ort)
    return c, ort, oy, md, Xi


def mevsim_maske(ay_i):
    orta = (AY_BAS[ay_i] + AY_SON[ay_i]) // 2
    dd = np.abs(DOY - DOY[orta]); dd = np.minimum(dd, 365 - dd)
    return dd <= MEVSIM_G


MEVSIM = [mevsim_maske(i) for i in range(NAY)]


# ---------------- işçi 1: istasyonu oku ----------------
def is_oku(arg):
    sid, rr, adimli = arg
    O = gun_toplam(rr[None, :], 24)[0]
    G = np.stack([yukle(m, sid) for m in MODELS])
    X = gun_toplam_adimli(G) if adimli else gun_toplam(G, 12)          # (8, NL, ND)
    return sid, O.astype(np.float32), np.transpose(X, (1, 0, 2)).astype(np.float32)   # (NL, 8, ND)


# ---------------- işçi 2: havuz CSG (öncü × ay) ----------------
def is_havuz(arg):
    n, ay_i, oy, ort, md, o = arg
    if o.size < 500: return n, ay_i, None
    return n, ay_i, csg_fit(oy, ort, md, o, p0_varsayilan())


# ---------------- işçi 3: istasyon değerlendirmesi ----------------
def is_istasyon(arg):
    si, O, XL, HAV = arg
    A = np.zeros((NM, NL, K)); AY = np.zeros((NM, NL, NAY, 3)); REL = np.zeros((NM, NL, len(REL_THR), NB, 3))
    IST = np.zeros((NM, NL, 2)); atla = np.zeros((NL, 4))   # sebep: genis < 200 · mevsim < 120 · havuz yok · (bilgi) model < 3
    for n in range(NL):
        X = XL[n].astype(np.float64)
        c, ort, oy, md, Xi = ozellik(X)
        c5 = np.sum(~np.isnan(X[DEF5]), 0)
        site5 = np.where(c5 >= 3, site_kurali(X[DEF5]), np.nan)
        med8 = np.where(c >= 3, np.nanmedian(X, 0), np.nan)
        ok = (c >= 3) & (c5 >= 3) & ~np.isnan(O)
        tey = (DATES >= TEST_AYLAR[0]) & (DATES < "2026-11-01") & ~np.isnan(O)
        atla[n, 3] += int(np.sum(tey & ~((c >= 3) & (c5 >= 3))))
        pg = {"csg_genis": p0_varsayilan(), "csg_mevsim": p0_varsayilan(), "csg_model": p0_varsayilan(True)}
        for ay_i in range(NAY):
            a0, a1 = AY_BAS[ay_i], AY_SON[ay_i]
            tr = ok.copy(); tr[a0:] = False
            te = ok.copy(); te[:a0] = False; te[a1:] = False
            if te.sum() == 0: continue
            trm = tr & MEVSIM[ay_i]
            if tr.sum() < MIN_GENIS: atla[n, 0] += int(te.sum()); continue
            if HAV.get((n, ay_i)) is None: atla[n, 2] += int(te.sum()); continue
            o = O[te]; ot = O[tr]
            # iklim olasılığı (aynı takvim ayı, geçmiş)
            ayk = tr & (DMONTH == DMONTH[a0])
            ref = O[ayk] if ayk.sum() >= 20 else ot
            Pk = np.array([np.mean(ref >= t) for t in THR])[:, None] * np.ones(o.size)
            # deterministikler
            qs = np.linspace(0, 1, 201)
            km = np.interp(med8[te], np.quantile(med8[tr], qs), np.quantile(ot, qs)); km[med8[te] <= 0] = 0
            F = {}
            for key, f in (("site5", site5[te]), ("ortanca8", med8[te]), ("kantil8", km)):
                F[key] = dict(crps=np.abs(f - o), med=f, ev=f, P=np.stack([(f >= t).astype(float) for t in THR]), tut=None)
            # ham topluluk
            Xt = X[:, te]; ok_t = ~np.isnan(Xt); ct = ok_t.sum(0)
            e1 = np.nansum(np.abs(Xt - o), 0) / ct
            s2 = np.zeros(o.size)
            for i in range(NMOD):
                for j in range(NMOD):
                    b = ok_t[i] & ok_t[j]; s2 += np.where(b, np.abs(Xt[i] - Xt[j]), 0)
            F["topluluk8"] = dict(crps=e1 - 0.5 * s2 / ct ** 2, med=med8[te], ev=ort[te],
                                  P=np.stack([np.sum((Xt >= t) & ok_t, 0) / ct for t in THR]),
                                  tut=tutma(np.sum((Xt < o) & ok_t, 0) / ct, np.sum((Xt <= o) & ok_t, 0) / ct))
            # CSG
            yedek = trm.sum() < MIN_MEVSIM                       # mevsim penceresi kısa → genis katsayıları (gün testte kalır)
            if yedek: atla[n, 1] += int(te.sum())
            for key, msk, model in (("csg_genis", tr, False), ("csg_mevsim", trm, False), ("csg_model", tr, True)):
                if key == "csg_mevsim" and yedek:
                    p = pg["csg_genis"]
                else:
                    p = csg_fit(oy[msk], ort[msk], md[msk], O[msk], pg[key], Xi[:, msk] if model else None)
                    pg[key] = p
                mu, sg, dl = csg_param(p, oy[te], ort[te], md[te], Xi[:, te] if model else None)
                P, q5, tut, ev = csg_ozet(mu, sg, dl, o)
                F[key] = dict(crps=csg_crps(mu, sg, dl, o), med=q5, ev=ev, P=P, tut=tut)
            mu, sg, dl = csg_param(HAV[(n, ay_i)], oy[te], ort[te], md[te])
            P, q5, tut, ev = csg_ozet(mu, sg, dl, o)
            F["csg_havuz"] = dict(crps=csg_crps(mu, sg, dl, o), med=q5, ev=ev, P=P, tut=tut)
            # biriktir
            for j, key in enumerate(METH):
                r = F[key]
                row = [o.size, r["crps"].sum(), np.abs(r["med"] - o).sum(), o.sum(), r["ev"].sum(), r["med"].sum(),
                       0 if r["tut"] is None else r["tut"].sum()]
                for ti, t in enumerate(THR):
                    yo = (o >= t).astype(float); yf = r["med"] >= t
                    row += [np.sum((r["P"][ti] - yo) ** 2), np.sum((Pk[ti] - yo) ** 2),
                            np.sum(yf & (yo > 0)), np.sum(~yf & (yo > 0)), np.sum(yf & (yo == 0)), np.sum(~yf & (yo == 0))]
                A[j, n] += row
                AY[j, n, ay_i] += [o.size, r["crps"].sum(), np.abs(r["med"] - o).sum()]
                IST[j, n] += [o.size, r["crps"].sum()]
                for ri, t in enumerate(REL_THR):
                    pr = r["P"][THR.index(t)]; b = np.minimum((pr * NB).astype(int), NB - 1)
                    for bi in range(NB):
                        m_ = b == bi
                        if m_.any(): REL[j, n, ri, bi] += [m_.sum(), pr[m_].sum(), np.sum(o[m_] >= t)]
    return si, A, AY, REL, IST, atla


def ets(h, m, fa, cn):
    tot = h + m + fa + cn; hr = (h + m) * (h + fa) / max(tot, 1); den = h + m + fa - hr
    return (h - hr) / den if den else np.nan


def ana():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    TEST = "--test" in sys.argv
    global ADIMLI
    ADIMLI = "--adimli" in sys.argv
    ncpu = int(sys.argv[sys.argv.index("--is") + 1]) if "--is" in sys.argv else max(1, (os.cpu_count() or 2) - 1)
    OUT = ML / ("faz1_adimli" if ADIMLI else "faz1")
    stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
    KON = {x["id"] for x in json.load(open(ROOT / "data/ml/kontrol_istasyonlari.json", encoding="utf-8")).get("istasyonlar", [])}
    if "--kontrol" in sys.argv:
        stations = [x for x in stations if x["id"] in KON]; OUT = ML / "faz1_kontrol"
    elif "--kontrolsuz" in sys.argv:
        stations = [x for x in stations if x["id"] not in KON]
    kusf = ML / "faz0" / "yagis_kuskulu.csv"
    KUS = set(pd.read_csv(kusf).istasyon.astype(str)) if kusf.exists() else set()
    if KUS: print(f"Kuşkulu ölçer, dışarıda: {', '.join(sorted(KUS))}")
    stations = [s for s in stations if s.get("yerel") and s["id"] not in KUS]
    if TEST: stations = stations[:5]
    OUT.mkdir(parents=True, exist_ok=True)

    obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
    if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
    ob = pd.read_parquet(obsf, columns=["no", "rr", "ts_model", "qc"])
    ob = ob[ob.rr.notna() & (ob.rr >= 0) & (ob.rr <= 120) & ~ob.qc.fillna("").str.contains("YSABIT")]
    tm = ob.ts_model.dt.tz_convert(None) if ob.ts_model.dt.tz is not None else ob.ts_model
    ob["i"] = ((tm.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
    ob = ob[(ob.i >= 0) & (ob.i < NH)]
    OR = {}
    for no, g in ob.groupby("no"):
        a = np.full(NH, np.nan, np.float32); a[g.i.values] = g.rr.values
        v = np.nan_to_num(a, nan=-1); ch = np.r_[True, v[1:] != v[:-1]]; rid = np.cumsum(ch)
        a[(np.bincount(rid)[rid] >= 6) & (v > 0)] = np.nan
        OR[int(no)] = a
    del ob
    stations = [s for s in stations if int(s["yerel"]) in OR]
    NS = len(stations)
    print(f"{NS} istasyon · {ncpu} işçi · test {TEST_AYLAR[0]:%b %Y} – {TEST_AYLAR[-1]:%b %Y}", flush=True)

    t0 = time.time()
    DATA = {}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = [ex.submit(is_oku, (s["id"], OR[int(s["yerel"])], ADIMLI)) for s in stations]
        for k_, f in enumerate(as_completed(fs)):
            sid, O, XL = f.result(); DATA[sid] = (O, XL)
            if (k_ + 1) % 20 == 0 or k_ + 1 == NS:
                print(f"  okuma {k_+1}/{NS} · {(time.time()-t0)/60:.1f} dk", flush=True)
    del OR

    # havuz CSG: öncü × ay, bütün istasyonlar
    rng = np.random.default_rng(42)
    FE = {sid: [ozellik(XL[n].astype(np.float64))[:4] + (np.sum(~np.isnan(XL[n][DEF5]), 0),) for n in range(NL)]
          for sid, (O, XL) in DATA.items()}
    gorev = []; HAV_YEDEK = []
    for n in range(NL):
        for ay_i in range(NAY):
            Z = None
            for pen in (MEVSIM[ay_i], np.ones(ND, bool)):          # ay ortası ± 60 gün; < 500 satırsa bütün geçmiş
                parca = []
                for sid, (O, XL) in DATA.items():
                    c, ort, oy, md, c5 = FE[sid][n]
                    tr = (c >= 3) & (c5 >= 3) & ~np.isnan(O) & pen; tr[AY_BAS[ay_i]:] = False
                    if tr.any(): parca.append(np.stack([oy[tr], ort[tr], md[tr], O[tr]]))
                if parca:
                    Z = np.concatenate(parca, 1)
                    if Z.shape[1] >= 500: break
                    if pen is MEVSIM[ay_i]: HAV_YEDEK.append((n, ay_i))
            if Z is None: continue
            if Z.shape[1] > HAVUZ_MAX: Z = Z[:, rng.choice(Z.shape[1], HAVUZ_MAX, replace=False)]
            gorev.append((n, ay_i, Z[0], Z[1], Z[2], Z[3]))
    del FE
    HAV = {}
    with ProcessPoolExecutor(ncpu) as ex:
        for k_, f in enumerate(as_completed([ex.submit(is_havuz, g) for g in gorev])):
            n, ay_i, p = f.result(); HAV[(n, ay_i)] = p
    print(f"  havuz CSG {len(gorev)} kurulum (mevsim penceresi kısa → bütün geçmiş: {len(HAV_YEDEK)}) · {(time.time()-t0)/60:.1f} dk", flush=True)

    A = np.zeros((NM, NL, K)); AY = np.zeros((NM, NL, NAY, 3)); REL = np.zeros((NM, NL, len(REL_THR), NB, 3))
    IST = np.zeros((NS, NM, NL, 2)); ATLA = np.zeros((NL, 4)); t1 = time.time()
    sira = {s["id"]: i for i, s in enumerate(stations)}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = [ex.submit(is_istasyon, (sira[sid], O, XL, HAV)) for sid, (O, XL) in DATA.items()]
        for k_, f in enumerate(as_completed(fs)):
            si, a, ay, rel, ist, atla = f.result()
            A += a; AY += ay; REL += rel; IST[si] = ist; ATLA += atla
            el = time.time() - t1
            print(f"[{k_+1}/{NS}] {stations[si]['id']} · {el/60:.1f} dk · kalan ≈ {el/(k_+1)*(NS-k_-1)/60:.0f} dk", flush=True)

    # ---------------- çıktılar ----------------
    rows = []
    for j, key in enumerate(METH):
        for n in range(NL):
            r = A[j, n]
            if r[0] == 0: continue
            d = dict(yontem=key, oncu_gun=n, gun=int(r[0]), crps=r[1] / r[0], mae_ortanca=r[2] / r[0],
                     toplam_orani_beklenen=r[4] / r[3], toplam_orani_ortanca=r[5] / r[3],
                     tutma80=np.nan if key in DETERM else r[6] / r[0])
            for ti, t in enumerate(THR):
                b, bk, h, m, fa, cn = r[7 + 6 * ti: 13 + 6 * ti]
                d[f"bss_{t:g}"] = 1 - b / bk if bk else np.nan
                d[f"ets_{t:g}"] = ets(h, m, fa, cn)
                d[f"fb_{t:g}"] = (h + fa) / (h + m) if (h + m) else np.nan
            rows.append(d)
    df = pd.DataFrame(rows)
    base = df[df.yontem == "site5"].set_index("oncu_gun").crps
    df["crps_kazanc_site5"] = 1 - df.crps / df.oncu_gun.map(base)
    df.round(4).to_csv(OUT / "emos_yagis.csv", index=False)

    ay_rows = [dict(yontem=key, oncu_gun=n, ay=f"{TEST_AYLAR[a]:%Y-%m}", gun=int(AY[j, n, a, 0]),
                    crps=AY[j, n, a, 1] / AY[j, n, a, 0], mae_ortanca=AY[j, n, a, 2] / AY[j, n, a, 0])
               for j, key in enumerate(METH) for n in range(NL) for a in range(NAY) if AY[j, n, a, 0]]
    dfa = pd.DataFrame(ay_rows); dfa.round(4).to_csv(OUT / "emos_yagis_ay.csv", index=False)
    ist_rows = []
    for si, s in enumerate(stations):
        for n in (1, 4):
            if IST[si, 0, n, 0] == 0: continue
            d = dict(istasyon=s["id"], ad=s.get("name", ""), rakim=s.get("elev"), oncu_gun=n, gun=int(IST[si, 0, n, 0]))
            for j, key in enumerate(METH): d[key] = IST[si, j, n, 1] / IST[si, j, n, 0]
            ist_rows.append(d)
    dfi = pd.DataFrame(ist_rows); dfi.round(4).to_csv(OUT / "emos_yagis_istasyon.csv", index=False)
    rel_rows = [dict(yontem=key, oncu_gun=n, esik=t, kutu=b, n=int(REL[j, n, ri, b, 0]),
                     tahmin=REL[j, n, ri, b, 1] / REL[j, n, ri, b, 0], gozlenen=REL[j, n, ri, b, 2] / REL[j, n, ri, b, 0])
                for j, key in enumerate(METH) for n in range(NL) for ri, t in enumerate(REL_THR) for b in range(NB) if REL[j, n, ri, b, 0]]
    pd.DataFrame(rel_rows).round(4).to_csv(OUT / "emos_yagis_guven.csv", index=False)

    def tab(col, fmt="{:.3f}", methods=METH):
        p = df.pivot(index="yontem", columns="oncu_gun", values=col).reindex(methods)
        return p.map(lambda v: "—" if pd.isna(v) else fmt.format(v)).to_string()
    PROB = [m for m in METH if m not in DETERM]
    with open(OUT / "emos_yagis_ozet.txt", "w", encoding="utf-8") as fo:
        fo.write(f"Yağış EMOS (CSG) testi — {NS} istasyon, {time.strftime('%Y-%m-%d %H:%M')}, test Kas 2025 – Eki 2026, TSİ günleri\n")
        fo.write(f"Havuz CSG: {len(HAV_YEDEK)} / {NL * NAY} öncü × ay kurulumunda mevsim penceresi < 500 satır → bütün geçmiş\n")
        fo.write(f"Model gün toplamı kuralı: {'≥ 12 saat ya da 1/3/6 saatlik damgalarla kapsanan gün (--adimli)' if ADIMLI else '≥ 12 saat dolu'}\n")
        fo.write("Ortak test kümesi: her yöntemin tahmini olan günler. Öncü başına istasyon-gün: dışarıda kalan (genis<200, havuz yok, model<3) ve testte kalıp mevsim yerine genis kullanılan:\n")
        fo.write(pd.DataFrame(ATLA.astype(int), columns=["egitim_genis<200", "mevsim_yedek_genis (testte)", "havuz_yok", "model<3 (8'den ya da 5'ten)"],
                              index=pd.Index(range(NL), name="oncu_gun")).assign(test_gunu=df[df.yontem == "site5"].set_index("oncu_gun").gun).to_string() + "\n\n")
        fo.write("CRPS (mm; deterministikte = MAE):\n" + tab("crps") + "\n\n")
        fo.write("CRPS kazancı, site5'e göre:\n" + tab("crps_kazanc_site5", "{:+.1%}") + "\n\n")
        fo.write("Ortanca tahminin MAE'si (mm):\n" + tab("mae_ortanca") + "\n\n")
        for t in THR:
            fo.write(f"Brier beceri skoru ≥ {t:g} mm (iklime göre):\n" + tab(f"bss_{t:g}") + "\n\n")
        for t in (1, 10, 20):
            fo.write(f"ETS ≥ {t:g} mm (ortanca):\n" + tab(f"ets_{t:g}") + "\n\n")
            fo.write(f"Sıklık sapması ≥ {t:g} mm (ortanca):\n" + tab(f"fb_{t:g}") + "\n\n")
        fo.write("Toplam oranı, beklenen değer (tahmin/gözlem):\n" + tab("toplam_orani_beklenen") + "\n\n")
        fo.write("Toplam oranı, ortanca:\n" + tab("toplam_orani_ortanca") + "\n\n")
        fo.write("%80 aralık tutma oranı (PIT 0,1–0,9; hedef %80):\n" + tab("tutma80", "{:.1%}", PROB) + "\n\n")
        a1 = dfa[dfa.oncu_gun == 1].pivot(index="yontem", columns="ay", values="crps").reindex(METH)
        fo.write("Ay ay CRPS, öncü 1:\n" + a1.round(3).to_string() + "\n\n")
        d1 = dfi[dfi.oncu_gun == 1]
        if len(d1):
            fo.write(f"İstasyon başına (öncü 1, {len(d1)} istasyon): site5'ten iyi olan istasyon oranı ve ortanca kazanç\n")
            for key in METH[1:]:
                g = 1 - d1[key] / d1.site5
                fo.write(f"  {key:<11} {np.mean(g > 0):.1%}  ortanca {np.median(g):+.1%}  en kötü {g.min():+.1%}\n")
    print(open(OUT / "emos_yagis_ozet.txt", encoding="utf-8").read())
    print(f"Çıktılar: {OUT} · toplam {(time.time()-t0)/60:.1f} dk")


if __name__ == "__main__":
    ana()
