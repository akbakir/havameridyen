"""Sıcaklık EMOS katsayılarını üretir — sitedeki hesap (lib/emos.js) bunları okur (5 Ara 2026, Ali Kemal).

Yöntem (rapor "Sıcaklık EMOS — sonuç raporu", emos-karsilastirma.md; faz1_emos.py / faz1_emos_sigma.py ile birebir):
  1. Sapma düzeltmesi, her model × öncü günü: istasyon × saat (UTC) + istasyon × saat × ay kalıntısı, n + 20 büzülme,
     eldeki bütün geçmişle. Site yalnız bu ay ile gelecek ayın tablosunu alır (aylık yenileme).
  2. μ = a + Σ bᵢ·(düzeltilmiş modelᵢ): son 60 gün (gözlemli saatler), CRPS en küçükleme + hafif ridge. Model seti:
     pencerede ≥ %40 dolu modeller, satır yetmezse en seyreği çıkar, en az 3 model.
  3. σ = √(c + d·S²), S² = modeller arası varyans: genişleyen pencerede ridge EMOS'un kendi model setiyle.
  Bir saatte μ ya da σ setindeki bir model eksikse o saat EMOS verilmez (eğitimdeki gibi).

Girdi (bilgisayarda): ml-data/prev/sicaklik-ruzgar/<model>/<istasyon>/<YYYY-MM>.json.gz, ml-data/obs/yerel_saatlik_qc.parquet
İsteğe bağlı: --saglik <veri deposu>/saglik/saglik.json → istasyonun durumu (emos / emos_mevsim / agirlikli / ortanca) dosyaya yazılır.
Çıktı: data/ml/emos/sicaklik.json (+ test_vektorleri.json: lib/emos.js'in Python ile aynı sonucu verdiğini sınamak için)

  python scripts/ml/emos_katsayi.py [--saglik C:\\dev\\havameridyen-veri\\saglik\\saglik.json] [--istasyon LTAC,17064] [--bitis 2026-11-30]
  (gerekir: pandas pyarrow scipy)
"""
import base64, gzip, json, pathlib, sys, time, warnings
from datetime import date, datetime, timedelta, timezone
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
ML = ROOT / "ml-data"
OUTD = ROOT / "data/ml/emos"; OUTD.mkdir(parents=True, exist_ok=True)
MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NMOD, NL = len(MODELS), 7
MIN_H, SHRINK, WIN_D, MINFRAC = 480, 20.0, 60, 0.4
SQPI = 1 / np.sqrt(np.pi)
ESKI_GOZLEM_GUN = 45            # son gözlem bundan eskiyse istasyon "gozlem_eski" işaretlenir (site kuralı ayrıca)


def arg(ad, v=None):
    a = sys.argv[1:]
    return a[a.index(f"--{ad}") + 1] if f"--{ad}" in a and a.index(f"--{ad}") + 1 < len(a) else v


T0 = np.datetime64("2024-01-01T00:00")
BUGUN = datetime.now(timezone.utc).date()
T1 = np.datetime64(str(BUGUN + timedelta(days=1)) + "T00:00")
NH = int((T1 - T0) / np.timedelta64(1, "h"))
DT = pd.date_range("2024-01-01", periods=NH, freq="h")
HOUR = DT.hour.values; MONTH = DT.month.values - 1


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


def fit_ridge(A, S2, y):
    lam = np.eye(A.shape[1]); lam[0, 0] = 0
    b = np.linalg.solve(A.T @ A + lam, A.T @ y)
    c, d = np.linalg.lstsq(np.c_[np.ones(len(y)), S2], (y - A @ b) ** 2, rcond=None)[0]
    return b, max(c, 0.05), max(d, 0.0)


def fit_crps(A, S2, y, pen):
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
    r = minimize(f, th0, jac=True, method="L-BFGS-B", options={"maxiter": 200, "ftol": 1e-8, "gtol": 1e-6})
    th = r.x if np.all(np.isfinite(r.x)) else th0
    return th[:k]


def b64_int16(a):
    q = np.clip(np.round(np.asarray(a, float) * 100), -32767, 32767).astype("<i2")
    return base64.b64encode(q.tobytes()).decode("ascii")


def main():
    stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
    if arg("istasyon"):
        stations = [s for s in stations if s["id"] in arg("istasyon").split(",")]
    saglik = {}
    if arg("saglik"):
        sj = json.load(open(arg("saglik"), encoding="utf-8"))
        saglik = {r["id"]: r for r in sj.get("istasyonlar", [])}
        print(f"Sağlık raporu: {sj.get('tarih')} · {len(saglik)} istasyon")

    obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
    if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
    ob = pd.read_parquet(obsf, columns=["no", "t", "ts", "qc"])
    ob = ob[ob.qc.fillna("") == ""]
    ts = ob.ts.dt.tz_convert(None) if ob.ts.dt.tz is not None else ob.ts
    ob["it"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
    OT = {}
    for no, g in ob.groupby("no"):
        k = (g.it >= 0) & (g.it < NH) & g.t.notna()
        a = np.full(NH, np.nan, np.float32); a[g.it[k].values] = g.t[k].values; OT[int(no)] = a
    del ob

    # Bitiş: gözlem ile model arşivinin ortak son günü (--bitis ile elle)
    bit = arg("bitis")
    ay0 = BUGUN.month - 1; ay1 = (ay0 + 1) % 12                     # bu ay ve gelecek ay (0-11)
    out = {"surum": 1, "uretim": str(BUGUN), "yontem": "μ CRPS 60 gün · σ genişleyen ridge · sapma istasyon×saat(+×ay)",
           "modeller": MODELS, "aylar": [ay0 + 1, ay1 + 1], "oncu_gun": NL,
           "kurallar": {"yaricap_km": 25, "rakim_farki_m": 300, "katsayi_en_cok_gun": 45},
           "istasyonlar": {}}
    testv = []
    rng = np.random.default_rng(5)
    t0 = time.time()
    for si, s in enumerate(stations, 1):
        no = int(s["yerel"]) if s.get("yerel") else None
        if no not in OT:
            print(f"[{si}/{len(stations)}] {s['id']} gözlem yok, atlandı", flush=True); continue
        obs = OT[no]
        okO = ~np.isnan(obs)
        if bit:
            okO[hidx([bit + "T23:00"])[0] + 1:] = False
        P = np.stack([load(m, s["id"]) for m in MODELS])                       # model × öncü × saat
        son_obs = int(np.where(okO)[0].max()) if okO.any() else None
        ist = {"lat": s["lat"], "lon": s["lon"], "elev": s.get("elev"), "ad": s.get("name", ""),
               "son_gozlem": str(DT[son_obs].date()) if son_obs is not None else None,
               "durum": saglik.get(s["id"], {}).get("durum"), "oncu": []}
        for n in range(NL):
            X = P[:, n].astype(float)
            nh = np.array([np.sum(okO & ~np.isnan(X[m])) for m in range(NMOD)])
            av = [m for m in range(NMOD) if nh[m] >= MIN_H]
            if len(av) < 3:
                ist["oncu"].append(None); continue
            Xc = X.copy()
            bias = np.zeros((NMOD, 2, 24))
            for m in av:
                k = okO & ~np.isnan(X[m]); e = X[m, k] - obs[k]
                bh = np.bincount(HOUR[k], e, 24) / (np.bincount(HOUR[k], minlength=24) + SHRINK)
                r = e - bh[HOUR[k]]; hmk = HOUR[k] * 12 + MONTH[k]
                bhm = np.bincount(hmk, r, 288) / (np.bincount(hmk, minlength=288) + SHRINK)
                Xc[m] = X[m] - bh[HOUR] - bhm[HOUR * 12 + MONTH]
                for j, ay in enumerate((ay0, ay1)):
                    bias[m, j] = bh + bhm[np.arange(24) * 12 + ay]
            # σ: genişleyen ridge EMOS
            ae = sorted(av, key=lambda m: -nh[m])
            while len(ae) >= 3:
                full = ~np.isnan(Xc[ae]).any(0); ktr = okO & full
                if ktr.sum() >= 1000: break
                ae = ae[:-1]
            if len(ae) < 3:
                ist["oncu"].append(None); continue
            Z = Xc[ae]
            _, c, d = fit_ridge(np.c_[np.ones(ktr.sum()), Z[:, ktr].T], np.var(Z[:, ktr], 0), obs[ktr])
            # μ: son 60 gün (gözlemli son saatten geriye), CRPS
            win = np.zeros(NH, bool)
            if son_obs is not None:
                win[max(0, son_obs + 1 - WIN_D * 24):son_obs + 1] = True
            win &= okO
            cov = np.array([np.mean(~np.isnan(Xc[m, win])) if win.any() else 0 for m in range(NMOD)])
            ms = [int(m) for m in np.argsort(-cov) if cov[m] >= MINFRAC and m in av]
            while len(ms) >= 3:
                fullw = ~np.isnan(Xc[ms]).any(0); kw = win & fullw
                if kw.sum() >= int(WIN_D * 24 * MINFRAC): break
                ms = ms[:-1]
            if len(ms) < 3:
                ist["oncu"].append(None); continue
            Zm = Xc[ms]
            b = fit_crps(np.c_[np.ones(kw.sum()), Zm[:, kw].T], np.var(Zm[:, kw], 0), obs[kw], np.r_[0, np.ones(len(ms))])
            gerek = sorted(set(ms) | set(ae))
            ist["oncu"].append({
                "mu_modeller": ms, "mu_b": [round(float(x), 6) for x in b],
                "sg_modeller": [int(m) for m in ae], "sg_c": round(float(c), 6), "sg_d": round(float(d), 6),
                "sapma_modeller": gerek,
                "sapma": b64_int16(bias[gerek].reshape(-1)),          # [model (gerek sırası)][ay (bu, gelecek)][saat UTC]
                "egitim_saat": int(kw.sum())})
            # test vektörleri: son pencereden birkaç saat (ham model değerleri + beklenen μ, σ) — ilk 8 istasyon
            # (gerçek model değerleri, saat; ay = "bu ay" ve "gelecek ay" sırayla → saklanan iki sapma tablosu da sınanır)
            if si <= 8:
                kk = np.where(win & ~np.isnan(X[gerek]).any(0))[0]
                bq = np.round(bias, 2)                                   # sitedeki 0,01 °C nicemleme ile aynı
                for t_, i in enumerate(rng.choice(kk, size=min(2, kk.size), replace=False) if kk.size else []):
                    ay_j = t_ % 2
                    xr = {m: round(float(X[m, i]), 3) for m in gerek}
                    xc = {m: xr[m] - bq[m, ay_j, HOUR[i]] for m in gerek}
                    mu = b[0] + sum(b[j + 1] * xc[m] for j, m in enumerate(ms))
                    sg = np.sqrt(c + d * np.var([xc[m] for m in ae]))
                    testv.append({"istasyon": s["id"], "oncu": n, "saat_utc": int(HOUR[i]), "ay": (ay0, ay1)[ay_j] + 1,
                                  "modeller": {MODELS[m]: xr[m] for m in gerek},
                                  "mu": round(float(mu), 4), "sg": round(float(sg), 4)})
        out["istasyonlar"][s["id"]] = ist
        el = time.time() - t0
        print(f"[{si}/{len(stations)}] {s['id']} · son gözlem {ist['son_gozlem']} · öncü "
              f"{sum(o is not None for o in ist['oncu'])}/{NL} · {el/60:.1f} dk", flush=True)

    p = OUTD / "sicaklik.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (OUTD / "test_vektorleri.json").write_text(json.dumps(testv, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sonlar = sorted(v["son_gozlem"] for v in out["istasyonlar"].values() if v["son_gozlem"])
    print(f"\nYazıldı: {p} ({p.stat().st_size / 1e6:.2f} MB) · {len(out['istasyonlar'])} istasyon · "
          f"son gözlem {sonlar[0] if sonlar else '-'} … {sonlar[-1] if sonlar else '-'} · test vektörü {len(testv)}")
    eski = [k for k, v in out["istasyonlar"].items() if v["son_gozlem"] and
            (BUGUN - date.fromisoformat(v["son_gozlem"])).days > ESKI_GOZLEM_GUN]
    if eski:
        print(f"Uyarı: {len(eski)} istasyonun son gözlemi {ESKI_GOZLEM_GUN} günden eski (ör. {', '.join(eski[:5])}).")


if __name__ == "__main__":
    main()
