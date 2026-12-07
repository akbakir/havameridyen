"""Yağış EMOS katsayıları — CSG havuz (yapılacaklar 4; 7 Ara 2026, Ali Kemal)

Test (faz1_emos_yagis.py, faz1_emos_yagis_acik.py) sonucu seçilen yöntem: bütün istasyonlar tek havuz, öncü × takvim ayı.
Her (öncü n = 0…6, ay m = 1…12) için eldeki BÜTÜN yılların ay ortası ± 60 günü (< 500 satırsa bütün veri), ≤ 40 bin satır.
Dağılım: Y = max(0, X − δ), X ~ Gamma(ortalama μ, std σ); μ = softplus(a0 + a1·OY + a2·ORT),
σ = softplus(b0) + softplus(b1)·√μ + softplus(b2)·MD, δ = softplus(d0); taban girdi: 8 modelin TSİ gün toplamı
(≥ 12 saat), günde ≥ 3 model. OY = 0,2 mm'yi geçen model oranı, ORT = ortalama, MD = modeller arası ortalama mutlak fark.

Gözlem: --kaynak yerel (öntanımlı; YEREL, bütün istasyonlar) ya da synop (Ogimet SYNOP yağışı, synop_yagis_saatlik.parquet;
canlı yenilemenin kaynağı — test: fark ≤ %0,4).

Çıktı (açık kod deposu, sitede lib/emos-yagis.js okur):
  data/ml/emos/yagis.json              p[n][m] = [a0, a1, a2, b0, b1, b2, d0] (ham; softplus sitede)
  data/ml/emos/yagis_test_vektorleri.json   ~300 gün: model gün toplamları → beklenen olasılık / kantil / beklenen değer
Kullanım:
  python scripts/ml/emos_yagis_katsayi.py [--kaynak yerel|synop] [--is N] [--test]
  (gerekir: pandas pyarrow scipy; ~25–35 dk, 84 kurulum)
"""
import os, sys, json, time, pathlib
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pandas as pd  # noqa: E402
from scipy.special import gammainc, gammaincinv  # noqa: E402
from faz1_emos_yagis import (ROOT, ML, T0, NH, NL, ND, DEF5, MODELS, DATES, DOY, HAVUZ_MAX, THR,  # noqa: E402
                             gun_toplam, is_oku, is_havuz, ozellik, csg_param)

MEVSIM_G = 60
OUT = ROOT / "data" / "ml" / "emos"


def ay_maske(m):
    """Takvim ayı m'nin ortası (15'i) ± 60 gün, bütün yıllar (yıl dönümü sarar)."""
    orta = pd.Timestamp(2025, m, 15).dayofyear
    dd = np.abs(DOY - orta); dd = np.minimum(dd, 365 - dd)
    return dd <= MEVSIM_G


def ozet(p, X):
    """Bir gün: X (8,) model gün toplamı (NaN = yok) → sitenin vereceği değerler (lib/emos-yagis.js ile aynı)."""
    c, ort, oy, md, _ = ozellik(X[:, None].astype(np.float64))
    if c[0] < 3: return None
    mu, sg, dl = (float(v[0]) if np.ndim(v) else float(v) for v in csg_param(np.asarray(p), oy, ort, md))
    k = (mu / sg) ** 2; th = sg ** 2 / mu; ct = dl / th
    P = {f"p_{t:g}".replace(".", "_"): float(1 - gammainc(k, (t + dl) / th)) for t in THR}
    q = {f"q{int(a * 100)}": float(max(0.0, th * gammaincinv(k, a) - dl)) for a in (0.1, 0.5, 0.9)}
    ev = float(mu * (1 - gammainc(k + 1, ct)) - dl * (1 - gammainc(k, ct)))
    return dict(mu=mu, sigma=sg, delta=dl, beklenen=ev, **P, **q)


def ana():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    TEST = "--test" in sys.argv
    kaynak = sys.argv[sys.argv.index("--kaynak") + 1] if "--kaynak" in sys.argv else "yerel"
    ncpu = int(sys.argv[sys.argv.index("--is") + 1]) if "--is" in sys.argv else max(1, (os.cpu_count() or 2) - 1)
    stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
    kusf = ML / "faz0" / "yagis_kuskulu.csv"
    KUS = set(pd.read_csv(kusf).istasyon.astype(str)) if kusf.exists() else set()
    stations = [s for s in stations if s.get("yerel") and s["id"] not in KUS]

    def saatlik(df, kol):
        o = {}
        for no, g in df.groupby("no"):
            a = np.full(NH, np.nan, np.float32); a[g.i.values] = g[kol].values; o[int(no)] = a
        return o

    obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
    if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
    ob = pd.read_parquet(obsf, columns=["no", "rr", "ts_model", "qc"])
    ob = ob[ob.rr.notna() & (ob.rr >= 0) & (ob.rr <= 120) & ~ob.qc.fillna("").str.contains("YSABIT")]
    tm = ob.ts_model.dt.tz_convert(None) if ob.ts_model.dt.tz is not None else ob.ts_model
    ob["i"] = ((tm.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
    OR = saatlik(ob[(ob.i >= 0) & (ob.i < NH)], "rr"); del ob
    for a in OR.values():                                          # takılı ölçer
        v = np.nan_to_num(a, nan=-1); ch = np.r_[True, v[1:] != v[:-1]]; rid = np.cumsum(ch)
        a[(np.bincount(rid)[rid] >= 6) & (v > 0)] = np.nan
    SR = {}
    if kaynak == "synop":
        sy = pd.read_parquet(ML / "obs" / "synop_yagis_saatlik.parquet", columns=["no", "ts", "rr"])
        ts = sy.ts.dt.tz_convert(None) if getattr(sy.ts.dt, "tz", None) is not None else sy.ts
        sy["i"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64) + 1
        SR = saatlik(sy[(sy.i >= 0) & (sy.i < NH) & sy.rr.notna() & (sy.rr >= 0) & (sy.rr <= 120)], "rr"); del sy

    def gozlem_no(s):
        if kaynak == "yerel": return int(s["yerel"]) if int(s["yerel"]) in OR else None
        for k in ("wmo", "yerel"):
            v = s.get(k)
            if v and str(v).isdigit() and int(v) in SR: return int(v)
        return None
    stations = [s for s in stations if gozlem_no(s) is not None and int(s["yerel"]) in OR]
    if TEST: stations = stations[:6]
    NS = len(stations)
    print(f"Kaynak {kaynak} · {NS} istasyon · {ncpu} işçi", flush=True)

    t0 = time.time(); D = {}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = {ex.submit(is_oku, (s["id"], OR[int(s["yerel"])], False)): s for s in stations}
        for k_, f in enumerate(as_completed(fs)):
            s = fs[f]; sid, O, XL = f.result()
            if kaynak == "synop": O = gun_toplam(SR[gozlem_no(s)][None, :], 24)[0].astype(np.float32)
            D[sid] = (O, XL)
            if (k_ + 1) % 20 == 0 or k_ + 1 == NS: print(f"  okuma {k_+1}/{NS} · {(time.time()-t0)/60:.1f} dk", flush=True)
    del OR, SR
    son_gun = max(int(np.max(np.where(~np.isnan(O))[0])) for O, _ in D.values() if (~np.isnan(O)).any())
    print(f"  son gözlem günü {DATES[son_gun]:%Y-%m-%d}", flush=True)

    rng = np.random.default_rng(42); gorev = []; YEDEK = 0; SATIR = {}; ORNEK = []
    FE = {sid: [ozellik(XL[n].astype(np.float64))[:4] + (np.sum(~np.isnan(XL[n][DEF5]), 0),) for n in range(NL)] for sid, (O, XL) in D.items()}
    for n in range(NL):
        for m in range(1, 13):
            Z = None
            for pen in (ay_maske(m), np.ones(ND, bool)):
                parca = []
                for sid, (O, XL) in D.items():
                    c, ort, oy, md, c5 = FE[sid][n]
                    tr = (c >= 3) & (c5 >= 3) & ~np.isnan(O) & pen
                    if tr.any():
                        parca.append(np.stack([oy[tr], ort[tr], md[tr], O[tr]]))
                        if pen is not None and len(ORNEK) < 4000 and rng.random() < 0.05:
                            j = rng.choice(np.where(tr)[0])
                            ORNEK.append((n, m, XL[n][:, j].astype(float), float(O[j])))
                if parca:
                    Z = np.concatenate(parca, 1)
                    if Z.shape[1] >= 500: break
                    YEDEK += 1
            if Z is None: continue
            SATIR[(n, m)] = int(Z.shape[1])
            if Z.shape[1] > HAVUZ_MAX: Z = Z[:, rng.choice(Z.shape[1], HAVUZ_MAX, replace=False)]
            gorev.append(((n, m), Z))
    del FE
    P = {}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = {ex.submit(is_havuz, (n, m, Z[0], Z[1], Z[2], Z[3])): (n, m) for (n, m), Z in gorev}
        for k_, f in enumerate(as_completed(fs)):
            p = f.result()[2]
            if p is not None: P[fs[f]] = [float(x) for x in p]
            if (k_ + 1) % 12 == 0 or k_ + 1 == len(fs): print(f"  havuz {k_+1}/{len(fs)} · {(time.time()-t0)/60:.1f} dk", flush=True)
    eksik = [(n, m) for n in range(NL) for m in range(1, 13) if (n, m) not in P]
    if eksik: print(f"UYARI: kurulamayan öncü × ay: {eksik}")

    uretim = time.strftime("%Y-%m-%d")
    K = {"surum": 1, "uretim": uretim, "yontem": "csg_havuz", "kaynak": kaynak, "modeller": MODELS, "oncu_gun": NL,
         "esikler_mm": THR, "son_gozlem": f"{DATES[son_gun]:%Y-%m-%d}", "istasyon": NS,
         "kurallar": {"min_model": 3, "gun_min_saat": 12, "katsayi_en_cok_gun": 400},
         "aciklama": "p[oncu][ay] = [a0,a1,a2,b0,b1,b2,d0]; mu=softplus(a0+a1*oy+a2*ort), sigma=softplus(b0)+softplus(b1)*sqrt(mu)+softplus(b2)*md, delta=softplus(d0); Y=max(0,X-delta), X~Gamma(mu,sigma)",
         "egitim_satir": {f"{n}-{m}": SATIR.get((n, m)) for n in range(NL) for m in range(1, 13)},
         "p": {str(n): {str(m): P.get((n, m)) for m in range(1, 13)} for n in range(NL)}}
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(K, open(OUT / "yagis.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    # sınama vektörleri: gerçek günlerden, öncü × ay dağılımlı; eksik model NaN → null
    rng.shuffle(ORNEK); V = []
    for n, m, X, o in ORNEK:
        if (n, m) not in P: continue
        r = ozet(P[(n, m)], X)
        if r is None: continue
        V.append({"oncu": n, "ay": m, "modeller": {MODELS[i]: (None if np.isnan(X[i]) else round(float(X[i]), 3)) for i in range(len(MODELS))},
                  "gozlem": round(o, 1), **{k: round(v, 9) for k, v in r.items()}})
        if len(V) >= 300: break
    # girdiler 3 basamağa yuvarlandı: beklenen değerler yuvarlanmış girdiyle yeniden hesaplanır
    for v in V:
        X = np.array([np.nan if v["modeller"][mm] is None else v["modeller"][mm] for mm in MODELS])
        v.update({k: round(x, 9) for k, x in ozet(P[(v["oncu"], v["ay"])], X).items()})
    json.dump(V, open(OUT / "yagis_test_vektorleri.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Yazıldı: {OUT / 'yagis.json'} ({(OUT / 'yagis.json').stat().st_size / 1024:.1f} KB, {len(P)}/84 kurulum, "
          f"pencere yedeği {YEDEK}) · test vektörü {len(V)} · toplam {(time.time()-t0)/60:.1f} dk")
    print("Örnek (öncü 1): " + " · ".join(f"ay {m}: OY=1, ORT=5 mm → " + "P(≥1)={p_1:.2f}, beklenen {beklenen:.1f} mm".format(
          **ozet(P[(1, m)], np.array([5.0] * 8))) for m in (1, 7) if (1, m) in P))


if __name__ == "__main__":
    ana()
