"""Sıcaklık EMOS katsayılarını üretir — sitedeki hesap (lib/emos.js) bunları okur (5 Ara 2026, Ali Kemal).

Yöntem (rapor "Sıcaklık EMOS — sonuç raporu", emos-karsilastirma.md; faz1_emos.py / faz1_emos_sigma.py ile birebir,
ortak hesaplar emos_ortak.py):
  1. Sapma düzeltmesi, her model × öncü günü: istasyon × saat (UTC) + istasyon × saat × ay kalıntısı, n + 20 büzülme,
     eldeki bütün geçmişle. Site yalnız bu ay ile gelecek ayın tablosunu alır.
  2. μ = a + Σ bᵢ·(düzeltilmiş modelᵢ): son 60 gün (gözlemli saatler), CRPS en küçükleme + hafif ridge.
     Tabana ayrıca genişleyen μ (bütün gözlemli geçmiş) yazılır: açık kaynakta gözlemi olmayan istasyonlarda (durum
     emos_genis) haftalık yenileme bunu kullanır (R2b testi, emos-karsilastirma.md).
  3. σ = √(c + d·S²), S² = modeller arası varyans: genişleyen pencerede ridge EMOS'un kendi model setiyle.

Girdi (bilgisayarda): ml-data/prev/sicaklik-ruzgar/<model>/<istasyon>/<YYYY-MM>.json.gz, ml-data/obs/yerel_saatlik_qc.parquet
Çıktı: data/ml/emos/sicaklik.json + test_vektorleri.json
--taban <klasör>: ayrıca emos_taban.json.gz — 12 ayın sapma tabloları, σ ve bu μ; GitHub Actions'taki otomatik μ
yenilemesi (scripts/veri/emos_yenile.py) bunu kullanır. Özel veri deposuna konur (emos/emos_taban.json.gz).

  python scripts/ml/emos_katsayi.py [--taban ml-data\\emos] [--istasyon LTAC,17064] [--bitis 2026-11-30]
  (gerekir: pandas pyarrow scipy)
"""
import gzip, json, pathlib, sys, time, warnings
from datetime import date, datetime, timedelta, timezone
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import pandas as pd
    import pyarrow  # noqa: F401
    import scipy  # noqa: F401
except ImportError as e:
    sys.exit(f"Eksik paket: {e.name}. Kurmak için:  python -m pip install pandas pyarrow scipy")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from emos_ortak import (MODELS, NMOD, NL, MIN_H, WIN_D, b64_int16, fit_crps, fit_ridge, mu_seti, oncu_kaydi,  # noqa: E402
                        sapma_tablolari, sg_seti, test_vektoru)

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"
OUTD = ROOT / "data/ml/emos"; OUTD.mkdir(parents=True, exist_ok=True)
ESKI_GOZLEM_GUN = 45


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


def main():
    stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
    if arg("istasyon"):
        stations = [s for s in stations if s["id"] in arg("istasyon").split(",")]
    taban_dir = pathlib.Path(arg("taban")) if arg("taban") else None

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

    bit = arg("bitis")
    ay0 = BUGUN.month - 1; ay1 = (ay0 + 1) % 12
    aylar = [ay0 + 1, ay1 + 1]
    out = {"surum": 1, "uretim": str(BUGUN), "yontem": "μ CRPS 60 gün · σ genişleyen ridge · sapma istasyon×saat(+×ay)",
           "modeller": MODELS, "aylar": aylar, "oncu_gun": NL,
           "kurallar": {"yaricap_km": 25, "rakim_farki_m": 300, "katsayi_en_cok_gun": 45},
           "istasyonlar": {}}
    taban = {"surum": 1, "uretim": str(BUGUN), "kaynak": "YEREL saatlik (QC) + Previous Runs, bilgisayar",
             "modeller": MODELS, "istasyonlar": {}}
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
        P = np.stack([load(m, s["id"]) for m in MODELS])
        son_obs = int(np.where(okO)[0].max()) if okO.any() else None
        son_gun = str(DT[son_obs].date()) if son_obs is not None else None
        ist = {"lat": s["lat"], "lon": s["lon"], "elev": s.get("elev"), "ad": s.get("name", ""),
               "son_gozlem": son_gun, "mu_kaynak": "yerel", "mu_bitis": son_gun, "durum": None, "oncu": []}
        tist = {"son_gozlem": son_gun, "oncu": []}
        for n in range(NL):
            X = P[:, n].astype(float)
            nh = np.array([np.sum(okO & ~np.isnan(X[m])) for m in range(NMOD)])
            av = [m for m in range(NMOD) if nh[m] >= MIN_H]
            if len(av) < 3:
                ist["oncu"].append(None); tist["oncu"].append(None); continue
            Xc = X.copy(); sapma12 = {}
            for m in av:
                sapma12[m] = sapma_tablolari(X[m], obs, okO, HOUR, MONTH)
                Xc[m] = X[m] - sapma12[m][MONTH, HOUR]
            ae, ktr = sg_seti(Xc, okO, av, nh)
            if ae is None:
                ist["oncu"].append(None); tist["oncu"].append(None); continue
            Z = Xc[ae]
            _, c, d = fit_ridge(np.c_[np.ones(ktr.sum()), Z[:, ktr].T], np.var(Z[:, ktr], 0), obs[ktr])
            win = np.zeros(NH, bool)
            if son_obs is not None:
                win[max(0, son_obs + 1 - WIN_D * 24):son_obs + 1] = True
            win &= okO
            ms, kw = mu_seti(Xc, win, av)
            if ms is None:
                ist["oncu"].append(None); tist["oncu"].append(None); continue
            Zm = Xc[ms]
            b = fit_crps(np.c_[np.ones(kw.sum()), Zm[:, kw].T], np.var(Zm[:, kw], 0), obs[kw], np.r_[0, np.ones(len(ms))])
            kayit = oncu_kaydi(ms, b, ae, c, d, sapma12, ay0, ay1, kw.sum())
            ist["oncu"].append(kayit)
            # genişleyen μ (bütün gözlemli geçmiş): açık kaynakta gözlemi olmayan istasyonlarda kullanılır (R2b, 6 Ara:
            # canlı 60 güne göre ~%2 kayıp; donuk 60 gün 90 günde +%18)
            msg, kwg = mu_seti(Xc, okO, av)
            bg = (fit_crps(np.c_[np.ones(kwg.sum()), Xc[msg][:, kwg].T], np.var(Xc[msg][:, kwg], 0), obs[kwg],
                           np.r_[0, np.ones(len(msg))]) if msg is not None else None)
            tist["oncu"].append({"av": [int(m) for m in av],
                                 "sapma12": b64_int16(np.stack([sapma12[m] for m in av]).reshape(-1)),   # [av][12][24]
                                 "sg_modeller": kayit["sg_modeller"], "sg_c": kayit["sg_c"], "sg_d": kayit["sg_d"],
                                 "mu_modeller": kayit["mu_modeller"], "mu_b": kayit["mu_b"],
                                 "mu_genis_modeller": [int(m) for m in msg] if msg is not None else None,
                                 "mu_genis_b": [round(float(x), 6) for x in bg] if bg is not None else None,
                                 "mu_genis_saat": int(kwg.sum()) if msg is not None else 0})
            if si <= 16:
                kk = np.where(win & ~np.isnan(X[kayit["sapma_modeller"]]).any(0))[0]
                for t_, i in enumerate(rng.choice(kk, size=min(2, kk.size), replace=False) if kk.size else []):
                    testv.append(test_vektoru(s["id"], n, kayit, {m: X[m, i] for m in kayit["sapma_modeller"]},
                                              HOUR[i], t_ % 2, aylar))
        out["istasyonlar"][s["id"]] = ist
        taban["istasyonlar"][s["id"]] = tist
        el = time.time() - t0
        print(f"[{si}/{len(stations)}] {s['id']} · son gözlem {son_gun} · öncü "
              f"{sum(o is not None for o in ist['oncu'])}/{NL} · {el/60:.1f} dk", flush=True)

    p = OUTD / "sicaklik.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (OUTD / "test_vektorleri.json").write_text(json.dumps(testv, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sonlar = sorted(v["son_gozlem"] for v in out["istasyonlar"].values() if v["son_gozlem"])
    print(f"\nYazıldı: {p} ({p.stat().st_size / 1e6:.2f} MB) · {len(out['istasyonlar'])} istasyon · "
          f"son gözlem {sonlar[0] if sonlar else '-'} … {sonlar[-1] if sonlar else '-'} · test vektörü {len(testv)}")
    if taban_dir:
        taban_dir.mkdir(parents=True, exist_ok=True)
        tp = taban_dir / "emos_taban.json.gz"
        with gzip.open(tp, "wt", encoding="utf-8") as f:
            json.dump(taban, f, ensure_ascii=False, separators=(",", ":"))
        print(f"Taban: {tp} ({tp.stat().st_size / 1e6:.2f} MB) — özel veri deposuna emos/emos_taban.json.gz olarak konacak")
    eski = [k for k, v in out["istasyonlar"].items() if v["son_gozlem"] and
            (BUGUN - date.fromisoformat(v["son_gozlem"])).days > ESKI_GOZLEM_GUN]
    if eski:
        print(f"Uyarı: {len(eski)} istasyonun son gözlemi {ESKI_GOZLEM_GUN} günden eski (ör. {', '.join(eski[:5])}).")


if __name__ == "__main__":
    main()
