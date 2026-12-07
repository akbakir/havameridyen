"""Yağış CSG havuzu açık kaynak SYNOP yağışıyla eğitilebilir mi? (yapılacaklar 4; 7 Ara 2026, Ali Kemal)

YEREL 17 Kas 2026'da bitti; havuz katsayılarının canlıda yenilenmesi Ogimet SYNOP yağışına (151 istasyon) dayanacak.
Bu test, aynı CSG havuzunu (faz1_emos_yagis.py ile aynı: öncü × ay, ay ortası ± 60 gün, < 500 satırsa bütün geçmiş,
≤ 40 bin satır) üç farklı eğitim verisiyle kurar ve HEPSİNİ YEREL'e karşı ölçer:
  havuz_yerel        YEREL gözlemi, bütün istasyonlar (7 Ara tam koşudaki csg_havuz)
  havuz_yerel_synop  YEREL gözlemi, yalnız SYNOP'u olan istasyonlar (istasyon kümesinin etkisi)
  havuz_synop        SYNOP gözlemi, SYNOP'u olan istasyonlar (canlıda mümkün olan)
Karşılaştırma: site5 (sitedeki kural), topluluk8 (ham 8 model).
Gruplar: hepsi · synoplu (eğitimde görülen istasyonlar) · synopsuz (havuz_synop'un hiç görmediği istasyonlar).

SYNOP gün toplamı: synop_yagis_saatlik.parquet (ogimet_synop.py; 6 saatlik bloklar 6 eşit saate bölünmüş) — TSİ günü
(21–21 UTC) 18–00 UTC bloğunu ortadan böler; bu bölme canlıda da aynı olacağından testte bilerek bırakıldı.
Saat hizası: SYNOP ts = h:00–h:59 → model damgası h+1 (YEREL ts_model ile aynı). Gün için 24 saat dolu olmalı.
Ayrıca: aynı istasyon-günde SYNOP ↔ YEREL gün toplamı uyumu (MAE, korelasyon, yağışlı/kuru uyumu, toplam oranı).

Çıktı: ml-data/faz1/emos_yagis_acik.csv, emos_yagis_acik_ozet.txt
  python scripts/ml/faz1_emos_yagis_acik.py [--test] [--is N]       (~1–1,5 saat; 3 × 84 havuz kurulumu)
"""
import os, sys, time, json, pathlib
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pandas as pd  # noqa: E402
from faz1_emos_yagis import (ROOT, ML, T0, NH, NL, ND, DEF5, NMOD, DMONTH, TEST_AYLAR, AY_BAS, AY_SON, NAY, MEVSIM,  # noqa: E402
                             HAVUZ_MAX, gun_toplam, is_oku, is_havuz, ozellik, site_kurali, csg_param, csg_crps,
                             csg_ozet, tutma)

YON = ["site5", "topluluk8", "havuz_yerel", "havuz_yerel_synop", "havuz_synop"]
HAV = YON[2:]
GRUP = ["hepsi", "synoplu", "synopsuz"]
ESIK = [1.0, 10.0]
K = 6 + 2 * len(ESIK)             # n, Σcrps, Σo, Σbeklenen, Σtutma, Σ|ort−o|, (Brier, Brier iklim) × eşik


def saatlik(df, kol):
    """(no, i, değer) → {no: (NH,) dizi}"""
    out = {}
    for no, g in df.groupby("no"):
        a = np.full(NH, np.nan, np.float32); a[g.i.values] = g[kol].values; out[int(no)] = a
    return out


def ana():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    TEST = "--test" in sys.argv
    ncpu = int(sys.argv[sys.argv.index("--is") + 1]) if "--is" in sys.argv else max(1, (os.cpu_count() or 2) - 1)
    OUT = ML / "faz1"; OUT.mkdir(parents=True, exist_ok=True)
    stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
    kusf = ML / "faz0" / "yagis_kuskulu.csv"
    KUS = set(pd.read_csv(kusf).istasyon.astype(str)) if kusf.exists() else set()
    stations = [s for s in stations if s.get("yerel") and s["id"] not in KUS]

    # ---- YEREL (faz1_emos_yagis ile aynı QC) ----
    obsf = next((p for p in [ML / "obs/yerel_saatlik_qc.parquet", ML / "obs/mgm_saatlik_qc.parquet"] if p.exists()), None)
    if obsf is None: sys.exit("Gözlem dosyası yok: ml-data/obs/yerel_saatlik_qc.parquet")
    ob = pd.read_parquet(obsf, columns=["no", "rr", "ts_model", "qc"])
    ob = ob[ob.rr.notna() & (ob.rr >= 0) & (ob.rr <= 120) & ~ob.qc.fillna("").str.contains("YSABIT")]
    tm = ob.ts_model.dt.tz_convert(None) if ob.ts_model.dt.tz is not None else ob.ts_model
    ob["i"] = ((tm.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
    ob = ob[(ob.i >= 0) & (ob.i < NH)]
    OR = saatlik(ob, "rr")
    for no, a in OR.items():                                   # takılı ölçer
        v = np.nan_to_num(a, nan=-1); ch = np.r_[True, v[1:] != v[:-1]]; rid = np.cumsum(ch)
        a[(np.bincount(rid)[rid] >= 6) & (v > 0)] = np.nan
    del ob
    # ---- SYNOP ----
    sf = ML / "obs" / "synop_yagis_saatlik.parquet"
    if not sf.exists(): sys.exit("SYNOP yağış dosyası yok: ml-data/obs/synop_yagis_saatlik.parquet (python scripts/ml/ogimet_synop.py)")
    sy = pd.read_parquet(sf, columns=["no", "ts", "rr"])
    ts = sy.ts.dt.tz_convert(None) if getattr(sy.ts.dt, "tz", None) is not None else sy.ts
    sy["i"] = ((ts.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64) + 1   # h:00–h:59 → damga h+1
    sy = sy[(sy.i >= 0) & (sy.i < NH) & sy.rr.notna() & (sy.rr >= 0) & (sy.rr <= 120)]
    SR = saatlik(sy, "rr"); del sy

    def synop_no(s):
        for k in ("wmo", "yerel"):
            v = s.get(k)
            if v and str(v).isdigit() and int(v) in SR: return int(v)
        return None
    stations = [s for s in stations if int(s["yerel"]) in OR]
    if TEST:
        a = [s for s in stations if synop_no(s)][:6]; b = [s for s in stations if not synop_no(s)][:3]; stations = a + b
    NS = len(stations)
    print(f"{NS} istasyon ({sum(1 for s in stations if synop_no(s))} SYNOP eşli) · {ncpu} işçi", flush=True)

    t0 = time.time(); D = {}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = {ex.submit(is_oku, (s["id"], OR[int(s["yerel"])], False)): s for s in stations}
        for k_, f in enumerate(as_completed(fs)):
            s = fs[f]; sid, O, XL = f.result()
            sn = synop_no(s)
            OS = gun_toplam(SR[sn][None, :], 24)[0].astype(np.float32) if sn else None
            D[sid] = dict(O=O, OS=OS, XL=XL, F=[ozellik(XL[n].astype(np.float64))[:4] + (np.sum(~np.isnan(XL[n][DEF5]), 0),)
                                            for n in range(NL)])
            if (k_ + 1) % 20 == 0 or k_ + 1 == NS: print(f"  okuma {k_+1}/{NS} · {(time.time()-t0)/60:.1f} dk", flush=True)
    del OR, SR

    # ---- SYNOP ↔ YEREL gün toplamı uyumu (bütün dönem) ----
    a_ = [np.stack([d["O"], d["OS"]]) for d in D.values() if d["OS"] is not None]
    Q = np.concatenate(a_, 1) if a_ else np.zeros((2, 0)); Q = Q[:, ~np.isnan(Q).any(0)]

    # ---- havuz kurulumları ----
    rng = np.random.default_rng(42); gorev = []; YEDEK = {h: 0 for h in HAV}
    for hi, h in enumerate(HAV):
        for n in range(NL):
            for ay_i in range(NAY):
                Z = None
                for pen in (MEVSIM[ay_i], np.ones(ND, bool)):
                    parca = []
                    for sid, d in D.items():
                        if h != "havuz_yerel" and d["OS"] is None: continue
                        O = d["OS"] if h == "havuz_synop" else d["O"]
                        c, ort, oy, md, c5 = d["F"][n]
                        tr = (c >= 3) & (c5 >= 3) & ~np.isnan(O) & pen; tr[AY_BAS[ay_i]:] = False
                        if tr.any(): parca.append(np.stack([oy[tr], ort[tr], md[tr], O[tr]]))
                    if parca:
                        Z = np.concatenate(parca, 1)
                        if Z.shape[1] >= 500: break
                        if pen is MEVSIM[ay_i]: YEDEK[h] += 1
                if Z is None: continue
                if Z.shape[1] > HAVUZ_MAX: Z = Z[:, rng.choice(Z.shape[1], HAVUZ_MAX, replace=False)]
                gorev.append(((hi, n, ay_i), Z))
    P = {}
    with ProcessPoolExecutor(ncpu) as ex:
        fs = {ex.submit(is_havuz, (n, ay_i, Z[0], Z[1], Z[2], Z[3])): key for key, Z in gorev}
        for k_, f in enumerate(as_completed(fs)):
            P[fs[f]] = f.result()[2]
            if (k_ + 1) % 21 == 0 or k_ + 1 == len(fs):
                print(f"  havuz {k_+1}/{len(fs)} · {(time.time()-t0)/60:.1f} dk", flush=True)

    # ---- değerlendirme (YEREL'e karşı) ----
    A = np.zeros((len(GRUP), len(YON), NL, K)); AI = {}; atla = 0
    for sid, d in D.items():
        O, XL = d["O"], d["XL"]; g = 1 if d["OS"] is not None else 2
        for n in range(NL):
            X = XL[n].astype(np.float64); c, ort, oy, md, c5 = d["F"][n]
            ok = (c >= 3) & (c5 >= 3) & ~np.isnan(O)
            site5 = np.where(c5 >= 3, site_kurali(X[DEF5]), np.nan)
            for ay_i in range(NAY):
                a0, a1 = AY_BAS[ay_i], AY_SON[ay_i]
                te = ok.copy(); te[:a0] = False; te[a1:] = False
                if te.sum() == 0: continue
                if any(P.get((hi, n, ay_i)) is None for hi in range(len(HAV))): atla += int(te.sum()); continue
                o = O[te]
                tr = ok.copy(); tr[a0:] = False; ayk = tr & (DMONTH == DMONTH[a0])
                ref = O[ayk] if ayk.sum() >= 20 else O[tr]
                Pk = [np.mean(ref >= t) if ref.size >= 20 else np.nan for t in ESIK]
                R = {}
                f = site5[te]
                R["site5"] = (np.abs(f - o), f, np.full(o.size, np.nan), [(f >= t).astype(float) for t in ESIK], f)
                Xt = X[:, te]; okt = ~np.isnan(Xt); ct = okt.sum(0)
                s2 = np.zeros(o.size)
                for i in range(NMOD):
                    for j in range(NMOD):
                        b = okt[i] & okt[j]; s2 += np.where(b, np.abs(Xt[i] - Xt[j]), 0)
                R["topluluk8"] = (np.nansum(np.abs(Xt - o), 0) / ct - 0.5 * s2 / ct ** 2, ort[te],
                                  tutma(np.sum((Xt < o) & okt, 0) / ct, np.sum((Xt <= o) & okt, 0) / ct),
                                  [np.sum((Xt >= t) & okt, 0) / ct for t in ESIK], np.nanmedian(Xt, 0))
                for hi, h in enumerate(HAV):
                    mu, sg, dl = csg_param(P[(hi, n, ay_i)], oy[te], ort[te], md[te])
                    Pr, q5, tut, ev = csg_ozet(mu, sg, dl, o)
                    R[h] = (csg_crps(mu, sg, dl, o), ev, tut, [Pr[1], Pr[3]], q5)       # THR = 0,2 / 1 / 5 / 10 / 20
                for j, y in enumerate(YON):
                    cr, ev, tut, pr, med = R[y]
                    row = [o.size, cr.sum(), o.sum(), ev.sum(), np.nansum(tut), np.abs(med - o).sum()]
                    for ti, t in enumerate(ESIK):                     # geçmişi yoksa iklim yok → bu istasyon-ay Brier'e girmez
                        yo = (o >= t).astype(float)
                        row += [0.0, 0.0] if np.isnan(Pk[ti]) else [np.sum((pr[ti] - yo) ** 2), np.sum((Pk[ti] - yo) ** 2)]
                    for gg in (0, g): A[gg, j, n] += row
                    if n == 1: AI.setdefault(sid, np.zeros((len(YON), 2)))[j] += [o.size, cr.sum()]
    # ---- çıktılar ----
    rows = []
    for gi, gname in enumerate(GRUP):
        for j, y in enumerate(YON):
            for n in range(NL):
                r = A[gi, j, n]
                if r[0] == 0: continue
                d = dict(grup=gname, yontem=y, oncu_gun=n, gun=int(r[0]), crps=r[1] / r[0], mae_ortanca=r[5] / r[0],
                         toplam_orani=r[3] / r[2], tutma80=np.nan if y == "site5" else r[4] / r[0])
                for ti, t in enumerate(ESIK):
                    b, bk = r[6 + 2 * ti], r[7 + 2 * ti]; d[f"bss_{t:g}"] = 1 - b / bk if bk else np.nan
                rows.append(d)
    df = pd.DataFrame(rows)
    base = df[df.yontem == "site5"].set_index(["grup", "oncu_gun"]).crps
    df["kazanc_site5"] = 1 - df.crps / [base[(g_, n_)] for g_, n_ in zip(df.grup, df.oncu_gun)]
    ref = df[df.yontem == "havuz_yerel"].set_index(["grup", "oncu_gun"]).crps
    df["fark_havuz_yerel"] = df.crps / [ref[(g_, n_)] for g_, n_ in zip(df.grup, df.oncu_gun)] - 1
    df.round(4).to_csv(OUT / "emos_yagis_acik.csv", index=False)

    def tab(g, col, fmt):
        p = df[df.grup == g].pivot(index="yontem", columns="oncu_gun", values=col).reindex(YON)
        return p.map(lambda v: "—" if pd.isna(v) else fmt.format(v)).to_string()
    with open(OUT / "emos_yagis_acik_ozet.txt", "w", encoding="utf-8") as fo:
        nsy = sum(1 for d in D.values() if d["OS"] is not None)
        fo.write(f"Yağış CSG havuzu — YEREL ↔ SYNOP eğitimi ({time.strftime('%Y-%m-%d %H:%M')}), {NS} istasyon "
                 f"({nsy} SYNOP eşli, {NS - nsy} SYNOP'suz), test Kas 2025 – Eki 2026, hepsi YEREL'e karşı ölçüldü\n")
        fo.write(f"Havuz kurulumu (mevsim penceresi < 500 satır → bütün geçmiş): " +
                 ", ".join(f"{h} {YEDEK[h]}" for h in HAV) + f" / {NL * NAY} · havuzu eksik olduğu için atlanan istasyon-gün: {atla}\n\n")
        if Q.shape[1]:
            yo, so = Q[0], Q[1]
            fo.write(f"SYNOP ↔ YEREL gün toplamı (TSİ, aynı istasyon-gün, {Q.shape[1]:,} gün): MAE {np.mean(np.abs(so - yo)):.2f} mm · "
                     f"korelasyon {np.corrcoef(so, yo)[0, 1]:.3f} · toplam oranı {so.sum() / yo.sum():.3f} · "
                     f"≥ 1 mm uyumu %{100 * np.mean((so >= 1) == (yo >= 1)):.1f} · ≥ 10 mm uyumu %{100 * np.mean((so >= 10) == (yo >= 10)):.1f}\n\n")
        for g in GRUP:
            fo.write(f"===== {g} =====\n")
            fo.write("CRPS (mm):\n" + tab(g, "crps", "{:.3f}") + "\n\n")
            fo.write("havuz_yerel'e göre CRPS farkı (+ = kötü):\n" + tab(g, "fark_havuz_yerel", "{:+.1%}") + "\n\n")
            fo.write("CRPS kazancı, site5'e göre:\n" + tab(g, "kazanc_site5", "{:+.1%}") + "\n\n")
            fo.write("Brier beceri ≥ 1 mm:\n" + tab(g, "bss_1", "{:.3f}") + "\n\n")
            fo.write("Brier beceri ≥ 10 mm:\n" + tab(g, "bss_10", "{:.3f}") + "\n\n")
            fo.write("Toplam oranı (beklenen değer / YEREL):\n" + tab(g, "toplam_orani", "{:.3f}") + "\n\n")
            fo.write("%80 aralık tutma (PIT):\n" + tab(g, "tutma80", "{:.1%}") + "\n\n")
        if AI:
            z = np.array([v[:, 1] / v[:, 0] for v in AI.values() if v[0, 0]])
            fo.write(f"İstasyon başına (öncü 1, {len(z)} istasyon): havuz_synop havuz_yerel'den kötü olan istasyon oranı "
                     f"%{100 * np.mean(z[:, 4] > z[:, 2]):.1f}, ortanca fark {np.median(z[:, 4] / z[:, 2] - 1):+.1%}, "
                     f"en kötü {np.max(z[:, 4] / z[:, 2] - 1):+.1%}; site5'ten kötü olan %{100 * np.mean(z[:, 4] > z[:, 0]):.1f}\n")
    print(open(OUT / "emos_yagis_acik_ozet.txt", encoding="utf-8").read())
    print(f"Çıktılar: {OUT} · toplam {(time.time()-t0)/60:.1f} dk")


if __name__ == "__main__":
    ana()
