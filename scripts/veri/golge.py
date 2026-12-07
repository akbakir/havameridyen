"""EMOS gölge mod değerlendirmesi (5 Ara 2026, Ali Kemal): sitedeki sıcaklık EMOS'u (lib/emos.js) her gün gözlemle sınanır.

Veri deposunda, günlük toplamadan sonra çalışır. Katsayılar açık kod deposundan (data/ml/emos/sicaklik.json), hesap
lib/emos.js ile birebir (sapma 0,01 °C nicemli, μ ve σ aynı formül; test vektörleriyle doğrulandı). Her kesin gün için
(katsayıların üretim gününden itibaren, henüz değerlendirilmemiş günler):
  - model girdisi: prev/cekirdek/<gün>.parquet, öncü n = 0…6 (temperature_2m_l<n>)
  - gözlem: Ogimet SYNOP 1sTTT (istasyonun SYNOP numarası) ya da METAR T (tam saate ±10 dk)
  - karşılaştırma: EMOS μ ↔ sitenin bugünkü ortancası (varsayılan 5 model, en az 3), aynı saatlerde
Çıktı: saglik/golge.csv (gün × öncü: n, MAE ve sapma ikisi için, %80 aralığın tutma oranı); ozet.md'ye eklenecek
bölüm saglik/golge.md (toplam ve son 7 gün).

Yağış (7 Ara 2026): lib/emos-yagis.js ile aynı CSG havuz hesabı (data/ml/emos/yagis.json), TSİ gün toplamı; gözlem Ogimet
SYNOP 6RRR / 7R24 / W1W2 kurallarıyla (synop_yagis.py), günün 24 saati dolu olmalı. Karşılaştırma: sitedeki günlük kural
(site5). Çıktı saglik/golge_yagis.csv, golge_yagis.md (CRPS ↔ MAE, Brier ≥ 1 mm, toplamlar, %80 aralık).

  python scripts/veri/golge.py --cikis <veri deposu>
"""
import base64, csv, gzip, json, re, sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import KOD, bugun_utc, cikis, gunler, istasyonlar  # noqa: E402

VARSAYILAN5 = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless"]
Z80 = 1.2816


def synop_no(s):
    if s.get("wmo"):
        return str(s["wmo"])
    m = re.fullmatch(r"M?(17\d{3})", s["id"])
    return m.group(1) if m else None


def sicak(sttt):
    if len(sttt) != 4 or sttt[0] not in "01" or not sttt[1:].isdigit():
        return None
    v = int(sttt[1:]) / 10
    return -v if sttt[0] == "1" else v


def synop_t(satir):
    """(no, saat_utc, t) — ogimet_synop.py coz() kuralları (bölüm 1, artan grup numarası)"""
    p = satir.split(",", 6)
    if len(p) < 7:
        return None
    no, y, mo, d, h, mi, msg = p
    g = msg.strip().rstrip("=").split()
    if len(g) < 5 or g[0] != "AAXX" or "NIL" in g or g[2] != no or mi != "00":
        return None
    i = 5
    if len(g[4]) == 5 and g[4][3:5] == "99" and i < len(g) and g[i].startswith("00"):
        i += 1
    son = 0
    while i < len(g) and g[i] not in ("222", "333", "444", "555") and not g[i].startswith("222"):
        k = g[i]
        if len(k) == 5 and k[0].isdigit() and int(k[0]) > son:
            son = int(k[0])
            if k[0] == "1":
                t = sicak(k[1:])
                return (no, int(h), t) if t is not None else None
        i += 1
    return None


METAR_T = re.compile(r"\s(M?\d{2})/(M?\d{2})?\s")


def metar_t(satir):
    """(icao, saat_utc (tam saate ±10 dk), t)"""
    p = satir.split(",", 2)
    if len(p) < 3:
        return None
    icao, valid, msg = p
    m = METAR_T.search(" " + msg + " ")
    if not m:
        return None
    hh, mm = int(valid[11:13]), int(valid[14:16])
    if mm >= 50:
        saat, gun_kay = (hh + 1) % 24, hh == 23
    elif mm <= 10:
        saat, gun_kay = hh, False
    else:
        return None
    t = m.group(1)
    t = -int(t[1:]) if t.startswith("M") else int(t)
    return icao, saat, float(t), gun_kay


def gozlem(cik, g):
    """{(kaynak_kimliği, saat_utc): t} — SYNOP numarası ya da ICAO"""
    o = {}
    p = cik / "obs" / "synop" / f"{g.year}" / f"17_{g:%Y%m%d}.txt.gz"
    if p.exists():
        for ln in gzip.open(p, "rt", encoding="utf-8"):
            r = synop_t(ln.strip())
            if r:
                o[(r[0], r[1])] = r[2]
    for gg, kay in ((g, False), (g - timedelta(days=1), True)):      # 23:50 raporu ertesi günün 00 UTC'si
        p = cik / "obs" / "metar" / f"{gg.year}" / f"{gg}.csv.gz"
        if not p.exists():
            continue
        for ln in list(gzip.open(p, "rt", encoding="utf-8"))[1:]:
            r = metar_t(ln.strip())
            if not r or r[3] != kay:
                continue
            o.setdefault((r[0], r[1]), r[2])
    return o


def istasyon_gozlem(O, s):
    """İstasyonun saatlik gözlemi {saat_utc: t}: SYNOP (0,1 °C) varsa o saat onunla, yoksa METAR (tam °C).
    Bazı istasyonlarda SYNOP 3 saatte bir, METAR saatlik: ikisi birleşince saat sayısı artar. Dönüş (gözlem, kaynak)."""
    no, icao = synop_no(s), s.get("icao")
    syn = {h: t for (k, h), t in O.items() if k == no} if no else {}
    met = {h: t for (k, h), t in O.items() if k == icao} if icao else {}
    kay = "+".join(x for x, d in (("synop", syn), ("metar", met)) if d) or None
    return {**met, **syn}, kay


def sapma_tablosu(o):
    a = np.frombuffer(base64.b64decode(o["sapma"]), "<i2").astype(float) / 100
    return a.reshape(len(o["sapma_modeller"]), 2, 24)


def main_sicaklik(cik):
    kp = KOD / "data/ml/emos/sicaklik.json"
    if not kp.exists():
        print("Katsayı dosyası yok; gölge değerlendirmesi atlandı.")
        return
    K = json.load(open(kp, encoding="utf-8"))
    if not K.get("istasyonlar"):
        print("Katsayı dosyası boş (yer tutucu); gölge değerlendirmesi atlandı.")
        return
    M = K["modeller"]
    st = {s["id"]: s for s in istasyonlar()}
    son = bugun_utc() - timedelta(days=2)
    bas = date.fromisoformat(K["uretim"])
    csvp = cik / "saglik" / "golge.csv"
    yapilan = set()
    if csvp.exists():
        yapilan = {(r["tarih"], r["katsayi"]) for r in csv.DictReader(open(csvp, encoding="utf-8"))}
    yeni = []
    for g in gunler(bas, son):
        if (str(g), K["uretim"]) in yapilan:
            continue
        pp = cik / "prev" / "cekirdek" / f"{g.year}" / f"{g}.parquet"
        if not pp.exists():
            continue
        P = pd.read_parquet(pp)
        P["saat"] = P.ts.dt.hour
        P["ay"] = P.ts.dt.month
        O = gozlem(cik, g)
        acc = defaultdict(lambda: np.zeros(6))      # öncü → n, Σ|e_emos|, Σe_emos, Σ|e_ort|, Σe_ort, tutan80
        ist_say = defaultdict(set)
        for sid, ks in K["istasyonlar"].items():
            s = st.get(sid)
            if not s:
                continue
            G, kaynak = istasyon_gozlem(O, s)
            if not G:
                continue
            D = P[P.istasyon == sid]
            if D.empty:
                continue
            for n, o in enumerate(ks["oncu"]):
                if not o:
                    continue
                col = f"temperature_2m_l{n}"
                W = D.pivot_table(index="saat", columns="model", values=col, aggfunc="first")
                ay = int(D.ay.iloc[0])
                if ay not in K["aylar"]:
                    continue
                j = K["aylar"].index(ay)
                B = sapma_tablosu(o)
                pos = {m: k for k, m in enumerate(o["sapma_modeller"])}
                for h in W.index:
                    t_obs = G.get(int(h))
                    if t_obs is None:
                        continue
                    row = W.loc[h]
                    try:
                        xc = {m: float(row[M[m]]) - B[pos[m], j, int(h)] for m in set(o["mu_modeller"]) | set(o["sg_modeller"])}
                    except KeyError:
                        continue
                    if any(np.isnan(v) for v in xc.values()):
                        continue
                    mu = o["mu_b"][0] + sum(o["mu_b"][i + 1] * xc[m] for i, m in enumerate(o["mu_modeller"]))
                    sg = np.sqrt(o["sg_c"] + o["sg_d"] * np.var([xc[m] for m in o["sg_modeller"]]))
                    v5 = [float(row[m]) for m in VARSAYILAN5 if m in row and not np.isnan(row[m])]
                    if len(v5) < 3:
                        continue
                    ort = float(np.median(v5))
                    e1, e2 = mu - t_obs, ort - t_obs
                    acc[n] += [1, abs(e1), e1, abs(e2), e2, abs(e1) <= Z80 * sg]
                    ist_say[n].add(sid)
        for n in sorted(acc):
            a = acc[n]
            yeni.append({"tarih": str(g), "katsayi": K["uretim"], "oncu": n, "n": int(a[0]), "istasyon": len(ist_say[n]),
                         "mae_emos": round(a[1] / a[0], 3), "sapma_emos": round(a[2] / a[0], 3),
                         "mae_ortanca": round(a[3] / a[0], 3), "sapma_ortanca": round(a[4] / a[0], 3),
                         "tutma80": round(a[5] / a[0], 3)})
        print(f"Gölge {g}: " + ", ".join(f"öncü {r['oncu']} EMOS {r['mae_emos']} / ortanca {r['mae_ortanca']} °C"
                                          for r in yeni if r["tarih"] == str(g) and r["oncu"] in (0, 1, 3, 6)), flush=True)
    if yeni:
        csvp.parent.mkdir(parents=True, exist_ok=True)
        ilk = not csvp.exists()
        with open(csvp, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(yeni[0]))
            if ilk:
                w.writeheader()
            w.writerows(yeni)
    if not csvp.exists():
        print("Gölge: değerlendirilecek gün yok (katsayılar", K["uretim"], "· son kesin gün", son, ")")
        return
    R = pd.read_csv(csvp)
    R = R[R.katsayi == K["uretim"]] if (R.katsayi == K["uretim"]).any() else R
    md = ["## Gölge mod — sıcaklık EMOS", "",
          f"Katsayılar {K['uretim']} · {R.tarih.nunique()} gün ({R.tarih.min()} … {R.tarih.max()}) · saatlik, SYNOP/METAR gözlemine göre", "",
          "| Öncü | Saat | EMOS MAE (°C) | Ortanca MAE (°C) | Kazanç | EMOS sapma | %80 aralık tutma |", "|---|---|---|---|---|---|---|"]
    for n, g in R.groupby("oncu"):
        w = g.n.sum()
        me, mo = (g.mae_emos * g.n).sum() / w, (g.mae_ortanca * g.n).sum() / w
        md.append(f"| {n} | {w:,} | {me:.2f} | {mo:.2f} | %{100 * (1 - me / mo):.0f} | {(g.sapma_emos * g.n).sum() / w:+.2f} | "
                  f"%{100 * (g.tutma80 * g.n).sum() / w:.0f} |")
    (cik / "saglik" / "golge.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[2:]))


# ---------------- yağış (7 Ara 2026): CSG havuz, TSİ gün toplamı, Ogimet SYNOP gözlemine göre ----------------
YESIK = [0.2, 1.0, 10.0]


def _sp(z):
    return np.logaddexp(0.0, z)


def csg(p, X):
    """lib/emos-yagis.js csgGun ile aynı: X (8,) model gün toplamı (NaN = yok) → (μ, σ, δ) ya da None (< 3 model)."""
    ok = ~np.isnan(X); c = ok.sum()
    if c < 3:
        return None
    v = X[ok]; ort = v.mean(); oy = np.mean(v >= 0.2)
    md = np.mean([abs(a - b) for i, a in enumerate(v) for b in v[i + 1:]]) if c > 1 else 0.0
    mu = max(_sp(p[0] + p[1] * oy + p[2] * ort), 0.01)
    sg = max(_sp(p[3]) + _sp(p[4]) * np.sqrt(mu) + _sp(p[5]) * md, 0.05)
    return mu, sg, _sp(p[6])


def csg_degerler(mu, sg, dl, y):
    from scipy.special import betaln, gammainc
    k = (mu / sg) ** 2; th = sg ** 2 / mu
    yt = (y + dl) / th; ct = dl / th
    Fc, Fy = gammainc(k, ct), gammainc(k, yt)
    crps = (th * yt * (2 * Fy - 1) - th * ct * Fc ** 2 + th * k * (1 + 2 * Fc * gammainc(k + 1, ct) - Fc ** 2 - 2 * gammainc(k + 1, yt))
            - th * k / np.pi * np.exp(betaln(0.5, k + 0.5)) * (1 - gammainc(2 * k, 2 * ct)))
    P = [1 - gammainc(k, (e + dl) / th) for e in YESIK]
    ev = mu * (1 - gammainc(k + 1, ct)) - dl * (1 - gammainc(k, ct))
    flo = Fy if y > 0 else 0.0                                   # rastgeleleştirilmiş PIT, sıfırda yığılma
    w = Fy - flo
    tut = (max(0.0, min(Fy, 0.9) - max(flo, 0.1)) / w) if w > 1e-9 else float(0.1 <= Fy <= 0.9)
    return float(crps), P, float(ev), tut


def site_kurali(v):
    wet = [x for x in v if x >= 0.2 - 1e-9]
    return float(np.median(wet if wet else v))


def main_yagis(cik):
    import synop_yagis
    kp = KOD / "data/ml/emos/yagis.json"
    if not kp.exists():
        print("Yağış katsayı dosyası yok; yağış gölge değerlendirmesi atlandı.")
        return
    K = json.load(open(kp, encoding="utf-8"))
    if not K.get("p") or not K.get("uretim"):
        print("Yağış katsayı dosyası boş (yer tutucu); yağış gölge değerlendirmesi atlandı.")
        return
    M = K["modeller"]; NL = K.get("oncu_gun", 7); minsaat = K.get("kurallar", {}).get("gun_min_saat", 12)
    st = istasyonlar()
    son = bugun_utc() - timedelta(days=2)
    # katsayıların görmediği ilk gün: eğitimdeki son gözlemin ertesi (yoksa üretim günü); en çok 14 gün geriye
    ilk = date.fromisoformat(K["son_gozlem"]) + timedelta(days=1) if K.get("son_gozlem") else date.fromisoformat(K["uretim"])
    bas = max(ilk, son - timedelta(days=14))
    csvp = cik / "saglik" / "golge_yagis.csv"
    yapilan = {(r["tarih"], r["katsayi"]) for r in csv.DictReader(open(csvp, encoding="utf-8"))} if csvp.exists() else set()
    yeni = []
    for g in gunler(bas, son):
        if (str(g), K["uretim"]) in yapilan:
            continue
        pp = [cik / "prev" / "cekirdek" / f"{d.year}" / f"{d}.parquet" for d in (g - timedelta(days=1), g)]
        sf = [cik / "obs" / "synop" / f"{d.year}" / f"17_{d:%Y%m%d}.txt.gz" for d in (g - timedelta(days=1), g, g + timedelta(days=1), g + timedelta(days=2))]
        if not all(p.exists() for p in pp) or not all(f.exists() for f in sf[:3]):
            continue
        P = pd.concat([pd.read_parquet(p) for p in pp])
        t0 = pd.Timestamp(g - timedelta(days=1), tz="UTC") + pd.Timedelta(hours=22)   # TSİ günü: damga 01.00 … 24.00 TSİ
        P = P[(P.ts >= t0) & (P.ts < t0 + pd.Timedelta(hours=24))]
        S = synop_yagis.oku([f for f in sf if f.exists()])
        T0 = datetime(g.year, g.month, g.day) - timedelta(days=1)
        acc = defaultdict(lambda: np.zeros(10))   # n, Σcrps, Σ|site−o|, Σo, Σbeklenen, Σsite, B1 csg, B1 site, tutma, ıslak(≥1)
        gorulen = set()
        for s in st:
            no = synop_no(s)
            if not no or int(no) not in S or int(no) in gorulen:
                continue
            A = synop_yagis.saatlik(S[int(no)], T0, 96)[21:45]           # 21 UTC (önceki gün) … 20 UTC
            if np.isnan(A).any():
                continue
            o = float(A.sum())
            D = P[P.istasyon == s["id"]]
            if D.empty:
                continue
            gorulen.add(int(no))
            for n in range(NL):
                col = f"precipitation_l{n}"
                if col not in D:
                    continue
                X = np.full(len(M), np.nan)
                for i, m in enumerate(M):
                    v = D.loc[D.model == m, col].dropna()
                    if len(v) >= minsaat:
                        X[i] = float(v.sum())
                p = (K["p"].get(str(n)) or {}).get(str(g.month))
                r = csg(p, X) if p else None
                v5 = [X[i] for i, m in enumerate(M) if m in VARSAYILAN5 and not np.isnan(X[i])]
                if r is None or len(v5) < 3:
                    continue
                crps, Pr, ev, tut = csg_degerler(*r, o)
                f5 = site_kurali(v5); y1 = float(o >= 1.0)
                acc[n] += [1, crps, abs(f5 - o), o, ev, f5, (Pr[1] - y1) ** 2, (float(f5 >= 1.0) - y1) ** 2, tut, y1]
        for n in sorted(acc):
            a = acc[n]
            yeni.append({"tarih": str(g), "katsayi": K["uretim"], "oncu": n, "n": int(a[0]),
                         "crps_csg": round(a[1] / a[0], 4), "mae_site5": round(a[2] / a[0], 4),
                         "gozlem_mm": round(a[3], 1), "beklenen_mm": round(a[4], 1), "site5_mm": round(a[5], 1),
                         "brier1_csg": round(a[6] / a[0], 4), "brier1_site5": round(a[7] / a[0], 4),
                         "tutma80": round(a[8] / a[0], 3), "islak1": int(a[9])})
        if any(r["tarih"] == str(g) for r in yeni):
            print(f"Yağış gölge {g}: " + ", ".join(f"öncü {r['oncu']} CSG {r['crps_csg']} / site5 {r['mae_site5']} mm"
                                                  for r in yeni if r["tarih"] == str(g) and r["oncu"] in (0, 1, 3, 6)), flush=True)
    if yeni:
        csvp.parent.mkdir(parents=True, exist_ok=True)
        ilk = not csvp.exists()
        with open(csvp, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(yeni[0]))
            if ilk:
                w.writeheader()
            w.writerows(yeni)
    if not csvp.exists():
        print("Yağış gölge: değerlendirilecek gün yok (katsayılar", K["uretim"], "· son kesin gün", son, ")")
        return
    R = pd.read_csv(csvp)
    R = R[R.katsayi == K["uretim"]] if (R.katsayi == K["uretim"]).any() else R
    md = ["## Gölge mod — yağış EMOS (CSG havuz)", "",
          f"Katsayılar {K['uretim']} ({K.get('kaynak')}) · {R.tarih.nunique()} gün ({R.tarih.min()} … {R.tarih.max()}) · TSİ gün toplamı, Ogimet SYNOP gözlemine göre", "",
          "| Öncü | İstasyon-gün | CSG CRPS (mm) | site5 MAE (mm) | Kazanç | Brier ≥ 1 mm CSG / site5 | Toplam: gözlem / beklenen / site5 (mm) | %80 aralık |",
          "|---|---|---|---|---|---|---|---|"]
    for n, gr in R.groupby("oncu"):
        w = gr.n.sum()
        c, m5 = (gr.crps_csg * gr.n).sum() / w, (gr.mae_site5 * gr.n).sum() / w
        b1, b5 = (gr.brier1_csg * gr.n).sum() / w, (gr.brier1_site5 * gr.n).sum() / w
        md.append(f"| {n} | {w:,} | {c:.2f} | {m5:.2f} | %{100 * (1 - c / m5):.0f} | {b1:.3f} / {b5:.3f} | "
                  f"{gr.gozlem_mm.sum():.0f} / {gr.beklenen_mm.sum():.0f} / {gr.site5_mm.sum():.0f} | %{100 * (gr.tutma80 * gr.n).sum() / w:.0f} |")
    (cik / "saglik" / "golge_yagis.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[2:]))


def main():
    cik = cikis()
    hata = None
    for ad, f in (("sıcaklık", main_sicaklik), ("yağış", main_yagis)):
        try:
            f(cik)
        except Exception as e:                                      # biri bozulursa öteki yine çalışsın
            print(f"Gölge ({ad}) hata: {e!r}")
            hata = hata or e
    if hata:
        raise hata


if __name__ == "__main__":
    main()
