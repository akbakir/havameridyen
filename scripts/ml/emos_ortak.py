"""Sıcaklık EMOS'un ortak hesapları (5 Ara 2026, Ali Kemal).

emos_katsayi.py (bilgisayarda, YEREL ile) ve scripts/veri/emos_yenile.py (GitHub Actions, SYNOP/METAR ile) aynı kodu
kullanır; yöntem faz1_emos.py / faz1_emos_sigma.py ile birebir. Sitedeki hesap lib/emos.js (test vektörleriyle sınanır).
"""
import base64
import numpy as np
from scipy.optimize import minimize
from scipy.special import ndtr

MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NMOD, NL = len(MODELS), 7
MIN_H, SHRINK, WIN_D, MINFRAC = 480, 20.0, 60, 0.4
SQPI = 1 / np.sqrt(np.pi)


def fit_ridge(A, S2, y):
    lam = np.eye(A.shape[1]); lam[0, 0] = 0
    b = np.linalg.solve(A.T @ A + lam, A.T @ y)
    c, d = np.linalg.lstsq(np.c_[np.ones(len(y)), S2], (y - A @ b) ** 2, rcond=None)[0]
    return b, max(c, 0.05), max(d, 0.0)


def fit_crps(A, S2, y, pen):
    """μ = A·b, σ² = e^g + e^h·S2; ortalama CRPS + ridge (pen sütunlarında). Yalnız b döner (σ genişleyen ridge'den)."""
    b0, c0, d0 = fit_ridge(A, S2, y)
    th0 = np.r_[b0, np.log(c0), np.log(max(d0, 1e-3))]
    k = A.shape[1]; n = len(y); lam = 1.0 / n
    def f(th):
        b, g, h = th[:k], th[k], th[k + 1]
        mu = A @ b; s = np.sqrt(np.exp(g) + np.exp(h) * S2)
        z = (y - mu) / s; Phi = ndtr(z); phi = np.exp(-z * z / 2) / np.sqrt(2 * np.pi)
        L = s * (z * (2 * Phi - 1) + 2 * phi - SQPI)
        dmu = -(2 * Phi - 1); ds = 2 * phi - SQPI
        gb = A.T @ dmu / n + 2 * lam * b * pen
        gg = np.mean(ds * np.exp(g) / (2 * s)); gh = np.mean(ds * np.exp(h) * S2 / (2 * s))
        return L.mean() + lam * np.sum(pen * b * b), np.r_[gb, gg, gh]
    r = minimize(f, th0, jac=True, method="L-BFGS-B", options={"maxiter": 200, "ftol": 1e-8, "gtol": 1e-6})
    th = r.x if np.all(np.isfinite(r.x)) else th0
    return th[:k]


def b64_int16(a):
    q = np.clip(np.round(np.asarray(a, float) * 100), -32767, 32767).astype("<i2")
    return base64.b64encode(q.tobytes()).decode("ascii")


def unb64_int16(s, shape):
    return (np.frombuffer(base64.b64decode(s), "<i2").astype(float) / 100).reshape(shape)


def sapma_tablolari(x, obs, ok, hour, month):
    """İstasyon × saat + istasyon × saat × ay kalıntısı (n + 20 büzülme). Dönüş: 12 × 24 birleşik tablo (ay, saat)."""
    k = ok & ~np.isnan(x); e = x[k] - obs[k]
    bh = np.bincount(hour[k], e, 24) / (np.bincount(hour[k], minlength=24) + SHRINK)
    r = e - bh[hour[k]]; hmk = hour[k] * 12 + month[k]
    bhm = np.bincount(hmk, r, 288) / (np.bincount(hmk, minlength=288) + SHRINK)
    return bh[None, :] + bhm.reshape(24, 12).T                     # [ay][saat]


def mu_seti(Xc, win, av, min_satir=None):
    """μ model seti: pencerede ≥ %40 dolu modeller (en doludan), tam satır sayısı yetmezse en seyrek çıkar; ≥ 3 model.
    min_satir: en az tam satır (varsayılan 60 gün × 24 × %40 = 576; açık kaynak yenilemede 400 — 3 saatlik SYNOP
    istasyonu 60 günde en çok 480 saat verir). Dönüş (ms, eğitim maskesi) ya da (None, None)."""
    esik = int(WIN_D * 24 * MINFRAC) if min_satir is None else int(min_satir)
    cov = np.array([np.mean(~np.isnan(Xc[m, win])) if win.any() else 0 for m in range(Xc.shape[0])])
    ms = [int(m) for m in np.argsort(-cov, kind="stable") if cov[m] >= MINFRAC and m in av]
    while len(ms) >= 3:
        kw = win & ~np.isnan(Xc[ms]).any(0)
        if kw.sum() >= esik: return ms, kw
        ms = ms[:-1]
    return None, None


def sg_seti(Xc, ok, av, nh):
    """σ model seti (genişleyen): en çok gözlemli saatten aza; tam satır ≥ 1000 olana dek seyrek model çıkar."""
    ae = sorted(av, key=lambda m: -nh[m])
    while len(ae) >= 3:
        ktr = ok & ~np.isnan(Xc[ae]).any(0)
        if ktr.sum() >= 1000: return [int(m) for m in ae], ktr
        ae = ae[:-1]
    return None, None


def oncu_kaydi(ms, b, ae, c, d, sapma12, ay0, ay1, egitim_saat):
    """sicaklik.json'daki bir öncü kaydı. sapma12: {model: 12×24}; site bu ay ile gelecek ayın tablosunu alır."""
    gerek = sorted(set(ms) | set(ae))
    tab = np.stack([[sapma12[m][ay0], sapma12[m][ay1]] for m in gerek])   # [model][2][24]
    return {"mu_modeller": [int(m) for m in ms], "mu_b": [round(float(x), 6) for x in b],
            "sg_modeller": [int(m) for m in ae], "sg_c": round(float(c), 6), "sg_d": round(float(d), 6),
            "sapma_modeller": gerek, "sapma": b64_int16(tab.reshape(-1)), "egitim_saat": int(egitim_saat)}


def test_vektoru(sid, n, kayit, x_ham, saat, ay_j, aylar):
    """Kaydın kendi (nicemli) tablosuyla beklenen μ, σ — lib/emos.js emosAt ile aynı hesap."""
    gerek = kayit["sapma_modeller"]
    tab = unb64_int16(kayit["sapma"], (len(gerek), 2, 24))
    pos = {m: i for i, m in enumerate(gerek)}
    xr = {m: round(float(x_ham[m]), 3) for m in gerek}
    xc = {m: xr[m] - tab[pos[m], ay_j, saat] for m in gerek}
    b = kayit["mu_b"]
    mu = b[0] + sum(b[j + 1] * xc[m] for j, m in enumerate(kayit["mu_modeller"]))
    sg = np.sqrt(kayit["sg_c"] + kayit["sg_d"] * np.var([xc[m] for m in kayit["sg_modeller"]]))
    return {"istasyon": sid, "oncu": n, "saat_utc": int(saat), "ay": aylar[ay_j],
            "modeller": {MODELS[m]: xr[m] for m in gerek}, "mu": round(float(mu), 4), "sg": round(float(sg), 4)}
