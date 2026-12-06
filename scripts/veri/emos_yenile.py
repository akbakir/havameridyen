"""Sıcaklık EMOS μ'sünü açık kaynak gözlemle yeniler — GitHub Actions, veri deposunda, haftada bir (5 Ara 2026, Ali Kemal).

Yöntem emos_katsayi.py ile aynı (ortak kod scripts/ml/emos_ortak.py); fark yalnız μ'nün son 60 günü:
  - sapma tabloları (12 ay) ve σ: taban dosyasından (emos/emos_taban.json.gz; bilgisayarda YEREL'in bütün geçmişiyle)
  - μ: son 60 gün (kesin günler, bugün − 2'ye kadar), model girdisi prev/cekirdek, gözlem SYNOP 1sTTT ya da METAR T
    (golge.py ile aynı çözme; SYNOP yoksa o saat METAR). Tam satır < 400 saat ise istasyonun μ'sü yenilenmez: sitedeki
    son açık kaynaklı μ, o da yoksa taban μ'sü (YEREL) kalır.
  - açık kaynakta gözlemi olmayan istasyon (durum emos_genis): taban dosyasındaki genişleyen μ (YEREL'in bütün geçmişi)
  - istasyon durumu: saglik/saglik.json (emos / emos_genis / agirlikli / ortanca) dosyaya yazılır; site
    agirlikli ve ortancada EMOS vermez.
Çıktı: --yaz klasörüne sicaklik.json + test_vektorleri.json (site biçimi; bu ay ve gelecek ayın sapma tabloları).

  python scripts/veri/emos_yenile.py --cikis <veri deposu> --yaz <kod deposu>/data/ml/emos
"""
import gzip, json, sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ml"))
from ortak import KOD, arg, bugun_utc, cikis, durum_yaz, gunler  # noqa: E402
from golge import gozlem, istasyon_gozlem  # noqa: E402
from emos_ortak import MODELS, NL, WIN_D, fit_crps, mu_seti, oncu_kaydi, test_vektoru, unb64_int16  # noqa: E402

MIN_SATIR = 400                 # 3 saatlik SYNOP istasyonları da yenilenebilsin (60 gün × 8 = 480)


def acik(kaynak):
    """μ açık kaynak gözlemle (SYNOP / METAR) mi eğitilmiş? ("yerel", "yerel_genis" değil)"""
    return bool(kaynak) and ("synop" in kaynak or "metar" in kaynak)


def main():
    cik = cikis()
    yaz = Path(arg("yaz", str(KOD / "data/ml/emos"))).resolve()
    tp = cik / "emos" / "emos_taban.json.gz"
    if not tp.exists():
        print(f"::warning::Taban dosyası yok ({tp}); μ yenilemesi atlandı. Bilgisayarda: "
              "python scripts/ml/emos_katsayi.py --taban ml-data/emos")
        return
    T = json.load(gzip.open(tp, "rt", encoding="utf-8"))
    eskip = yaz / "sicaklik.json"
    ESKI = json.load(open(eskip, encoding="utf-8")) if eskip.exists() else {"istasyonlar": {}}
    saglik = {}
    sp = cik / "saglik" / "saglik.json"
    if sp.exists():
        saglik = {r["id"]: r for r in json.load(open(sp, encoding="utf-8")).get("istasyonlar", [])}
    st = {s["id"]: s for s in json.load(open(KOD / "data/ml/stations.json", encoding="utf-8"))}

    bugun = bugun_utc()
    son = bugun - timedelta(days=2)
    bas = son - timedelta(days=WIN_D - 1)
    saatler = pd.date_range(f"{bas}", f"{son} 23:00", freq="h", tz="UTC")
    NH = len(saatler); HOUR = saatler.hour.values; MONTH = saatler.month.values - 1
    ix = {t: i for i, t in enumerate(saatler)}
    ay0 = bugun.month - 1; ay1 = (ay0 + 1) % 12; aylar = [ay0 + 1, ay1 + 1]

    # model girdisi: istasyon → [model][öncü][saat]
    X = defaultdict(lambda: np.full((len(MODELS), NL, NH), np.nan))
    mi = {m: k for k, m in enumerate(MODELS)}
    gun_say = 0
    for g in gunler(bas, son):
        p = cik / "prev" / "cekirdek" / f"{g.year}" / f"{g}.parquet"
        if not p.exists():
            continue
        gun_say += 1
        D = pd.read_parquet(p, columns=["istasyon", "model", "ts"] + [f"temperature_2m_l{n}" for n in range(NL)])
        D = D[D.model.isin(mi)]
        ii = D.ts.map(ix).values; mm = D.model.map(mi).values
        for sid, idx in D.groupby("istasyon").indices.items():
            a = X[sid]
            for n in range(NL):
                a[mm[idx], n, ii[idx]] = D[f"temperature_2m_l{n}"].values[idx]
    # gözlem: istasyon → saatlik dizi (SYNOP, yoksa METAR; golge.istasyon_gozlem), kaynak etiketi
    OB, KAY = defaultdict(lambda: np.full(NH, np.nan)), defaultdict(set)
    for g in gunler(bas, son):
        o = gozlem(cik, g)
        i0 = ix.get(pd.Timestamp(f"{g} 00:00", tz="UTC"))
        for sid in T["istasyonlar"]:
            if sid not in st:
                continue
            G, kay = istasyon_gozlem(o, st[sid])
            for h, t in G.items():
                OB[sid][i0 + h] = t
            if kay:
                KAY[sid].update(kay.split("+"))
    print(f"Pencere {bas} … {son}: model arşivi {gun_say} gün, gözlemli istasyon {len(OB)}", flush=True)

    out = {"surum": 1, "uretim": str(bugun), "yontem": "μ CRPS 60 gün · σ genişleyen ridge · sapma istasyon×saat(+×ay)",
           "modeller": MODELS, "aylar": aylar, "oncu_gun": NL,
           "kurallar": {"yaricap_km": 25, "rakim_farki_m": 300, "katsayi_en_cok_gun": 45},
           "taban": T.get("uretim"), "istasyonlar": {}}
    testv, rng = [], np.random.default_rng(5)
    say = defaultdict(int)
    for sid, ts_ in T["istasyonlar"].items():
        s = st.get(sid, {})
        es = ESKI["istasyonlar"].get(sid, {})
        obs = OB.get(sid)
        ok = np.isfinite(obs) if obs is not None else np.zeros(NH, bool)
        durum_s = saglik.get(sid, {}).get("durum")
        yeni_oncu, yenilenen = [], 0
        for n in range(NL):
            to = ts_["oncu"][n]
            if not to:
                yeni_oncu.append(None); continue
            av = to["av"]
            S12 = unb64_int16(to["sapma12"], (len(av), 12, 24))
            sapma12 = {m: S12[k] for k, m in enumerate(av)}
            ms, b = to["mu_modeller"], to["mu_b"]                      # taban μ (YEREL, son 60 gün)
            genis = durum_s in ("emos_genis", "emos_mevsim") and to.get("mu_genis_b")
            if genis:                                                  # gözlemsiz istasyon: genişleyen μ
                ms, b = to["mu_genis_modeller"], to["mu_genis_b"]
            eo = (es.get("oncu") or [None] * NL)[n] if acik(es.get("mu_kaynak")) else None
            if eo:                                                     # son açık kaynaklı μ
                ms, b = eo["mu_modeller"], eo["mu_b"]
            egitim = 0
            Xr = X[sid][:, n] if sid in X else None
            if ok.sum() and Xr is not None:
                Xc = np.full_like(Xr, np.nan)
                for m in av:
                    Xc[m] = Xr[m] - sapma12[m][MONTH, HOUR]
                ms2, kw = mu_seti(Xc, ok, av, min_satir=MIN_SATIR)
                if ms2 is not None:
                    Z = Xc[ms2]
                    b = fit_crps(np.c_[np.ones(kw.sum()), Z[:, kw].T], np.var(Z[:, kw], 0), obs[kw], np.r_[0, np.ones(len(ms2))])
                    ms, egitim = ms2, int(kw.sum()); yenilenen += 1
            kayit = oncu_kaydi(ms, b, to["sg_modeller"], to["sg_c"], to["sg_d"], sapma12, ay0, ay1, egitim)
            yeni_oncu.append(kayit)
            # test vektörü: yenilenmiş ya da değil, her istasyondan (öncü başına) gerçek model değerleriyle — sınama boş geçmesin
            if Xr is not None and rng.random() < 0.15:
                kk = np.where(~np.isnan(Xr[kayit["sapma_modeller"]]).any(0))[0]
                if kk.size:
                    i = rng.choice(kk)
                    testv.append(test_vektoru(sid, n, kayit, {m: Xr[m, i] for m in kayit["sapma_modeller"]},
                                              HOUR[i], n % 2, aylar))
        if yenilenen:
            mu_kaynak, mu_bitis = "+".join(sorted(KAY[sid], reverse=True)), str(son)
            say["yenilenen"] += 1
        elif acik(es.get("mu_kaynak")):
            mu_kaynak, mu_bitis = es["mu_kaynak"], es.get("mu_bitis")
            say["onceki_acik"] += 1
        elif durum_s in ("emos_genis", "emos_mevsim") and any(o and o.get("mu_genis_b") for o in ts_["oncu"]):
            mu_kaynak, mu_bitis = "yerel_genis", ts_.get("son_gozlem")
            say["genis"] += 1
        else:
            mu_kaynak, mu_bitis = "yerel", ts_.get("son_gozlem")
            say["taban"] += 1
        out["istasyonlar"][sid] = {"lat": s.get("lat"), "lon": s.get("lon"), "elev": s.get("elev"), "ad": s.get("name", ""),
                                   "son_gozlem": ts_.get("son_gozlem"), "mu_kaynak": mu_kaynak, "mu_bitis": mu_bitis,
                                   "durum": saglik.get(sid, {}).get("durum"), "oncu": yeni_oncu}
    yaz.mkdir(parents=True, exist_ok=True)
    (yaz / "sicaklik.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (yaz / "test_vektorleri.json").write_text(json.dumps(testv, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"μ yenilenen istasyon: {say['yenilenen']} · önceki açık kaynaklı μ: {say['onceki_acik']} · taban (YEREL) μ: "
          f"{say['taban']} · genişleyen (gözlemsiz) μ: {say['genis']} · test vektörü {len(testv)} · aylar {aylar} → {yaz / 'sicaklik.json'}", flush=True)
    durum_yaz(cik, "emos_yenile", {"yenilenen": say["yenilenen"], "onceki_acik": say["onceki_acik"], "taban": say["taban"],
                                    "genis": say["genis"],
                                    "pencere": f"{bas}…{son}", "model_gun": gun_say})


if __name__ == "__main__":
    main()
