"""EMOS gölge mod değerlendirmesi (5 Ara 2026, Ali Kemal): sitedeki sıcaklık EMOS'u (lib/emos.js) her gün gözlemle sınanır.

Veri deposunda, günlük toplamadan sonra çalışır. Katsayılar açık kod deposundan (data/ml/emos/sicaklik.json), hesap
lib/emos.js ile birebir (sapma 0,01 °C nicemli, μ ve σ aynı formül; test vektörleriyle doğrulandı). Her kesin gün için
(katsayıların üretim gününden itibaren, henüz değerlendirilmemiş günler):
  - model girdisi: prev/cekirdek/<gün>.parquet, öncü n = 0…6 (temperature_2m_l<n>)
  - gözlem: Ogimet SYNOP 1sTTT (istasyonun SYNOP numarası) ya da METAR T (tam saate ±10 dk)
  - karşılaştırma: EMOS μ ↔ sitenin bugünkü ortancası (varsayılan 5 model, en az 3), aynı saatlerde
Çıktı: saglik/golge.csv (gün × öncü: n, MAE ve sapma ikisi için, %80 aralığın tutma oranı); ozet.md'ye eklenecek
bölüm saglik/golge.md (toplam ve son 7 gün).

  python scripts/veri/golge.py --cikis <veri deposu>
"""
import base64, csv, gzip, json, re, sys
from collections import defaultdict
from datetime import date, timedelta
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


def main():
    cik = cikis()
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


if __name__ == "__main__":
    main()
