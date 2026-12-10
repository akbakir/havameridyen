"""Open-Meteo Previous Runs günlük toplayıcı (5 Ara 2026, Ali Kemal).

Her istasyon için 8 modelin, son 14 günün (dün hariç; kesinleşmiş günler) saatlik tahminleri, öncü 0–7 gün
(değişken ve değişken_previous_dayN). 14 günlük pencere 1 günlükle aynı ücrette; 13 güne kadar kesinti kendiliğinden
kapanır. Bir gün dosyası yalnız yoksa ya da yeni çekim daha dolu ise yazılır (git geçmişi şişmesin).

  python scripts/veri/prev_gunluk.py --grup cekirdek --cikis <veri deposu>          # her gün: sıcaklık + yağış
  python scripts/veri/prev_gunluk.py --grup ek --parca 0 --cikis <veri deposu>      # haftalık, 3 parça (0, 1, 2)
  seçenekler: --gun 14 (pencere) · --istasyon LTAC,17064 (deneme) · --bekle 2.5 (istek arası sn)
              --sure 45 (dk; süre dolunca yeni istek atılmaz, toplanan yazılır; kalanlar ertesi gün tamamlanır)

Çıktı: prev/<grup>/<YYYY>/<YYYY-MM-DD>.parquet (ek grupta ..._p<parça>.parquet)
  satır = istasyon × model × saat (UTC); sütunlar: istasyon, model, ts, <değişken>_l0 … _l7 (float32)
Ağırlık: max(1, değişken×8/10) × max(1, gün/14) × 8 model. Çekirdek 12,8 / istasyon ≈ 3.350 / gün (262 istasyon);
ek grup parça başına ≈ 3.900. Ücretsiz katman: 10.000 / gün, 5.000 / saat, 600 / dakika.
"""
import io, json, math, os, sys, time
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import arg, bugun_utc, cikis, durum_yaz, getir, istasyonlar, kullanim_say, yanit_sayisi  # noqa: E402

MODELLER = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
            "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
GRUPLAR = {
    "cekirdek": ["temperature_2m", "precipitation"],
    "ek": ["wind_speed_10m", "wind_gusts_10m", "snowfall", "showers", "cloud_cover", "visibility", "cape"],
}
ONCU = range(0, 8)
ANAHTAR = os.environ.get("OPEN_METEO_API_KEY", "")              # yoksa ücretsiz katman


def agirlik(n_deg, gun):
    return max(1, n_deg * len(ONCU) / 10) * max(1, gun / 14) * len(MODELLER)


def url(s, degler, bas, son):
    hv = ",".join(d if n == 0 else f"{d}_previous_day{n}" for d in degler for n in ONCU)
    host = "customer-previous-runs-api.open-meteo.com" if ANAHTAR else "previous-runs-api.open-meteo.com"
    u = (f"https://{host}/v1/forecast?latitude={s['lat']}&longitude={s['lon']}&hourly={hv}"
         f"&models={','.join(MODELLER)}&start_date={bas}&end_date={son}&timezone=GMT")
    return u + (f"&apikey={ANAHTAR}" if ANAHTAR else "")


def cevir(s, js, degler):
    """Çok modelli yanıt → uzun tablo (istasyon, model, ts, değişken_l0..l7)."""
    h = js.get("hourly", {})
    ts = pd.to_datetime(h.get("time", []), utc=True)
    parcalar = []
    for m in MODELLER:
        kol = {}
        for d in degler:
            for n in ONCU:
                api = (d if n == 0 else f"{d}_previous_day{n}") + f"_{m}"
                v = h.get(api)
                kol[f"{d}_l{n}"] = np.array([np.nan if x is None else x for x in v], dtype=np.float32) if v else np.full(len(ts), np.nan, np.float32)
        df = pd.DataFrame(kol)
        df.insert(0, "ts", ts)
        df.insert(0, "model", m)
        df.insert(0, "istasyon", s["id"])
        parcalar.append(df)
    return pd.concat(parcalar, ignore_index=True)


def doluluk(df, degler):
    """Temel değişkenin (ilk değişken, öncü 0–7) dolu oranı."""
    k = [f"{degler[0]}_l{n}" for n in ONCU]
    return float(df[k].notna().to_numpy().mean()) if len(df) else 0.0


def main():
    grup = arg("grup", "cekirdek")
    degler = GRUPLAR[grup]
    parca = arg("parca")
    pencere = int(arg("gun", 14))
    bekle = float(arg("bekle", 2.5 if grup == "cekirdek" else 6))
    sure = float(arg("sure", 45))
    cik = cikis()
    st = istasyonlar()
    if arg("istasyon"):
        st = [s for s in st if s["id"] in str(arg("istasyon")).split(",")]
    if parca is not None:
        st = [s for i, s in enumerate(st) if i % 3 == int(parca)]
    son = bugun_utc() - timedelta(days=2)                          # kesinleşmiş son gün
    bas = son - timedelta(days=pencere - 1)
    w = agirlik(len(degler), pencere)
    print(f"Grup {grup}{'' if parca is None else f' parça {parca}'}: {len(st)} istasyon × {len(MODELLER)} model, "
          f"{bas} … {son} ({pencere} gün) · istek başına {w:.1f} ağırlık · toplam ≈ {w * len(st):,.0f}"
          f"{' · anahtarlı' if ANAHTAR else ' · ücretsiz katman'}", flush=True)

    tablolar, hata = [], []
    t0 = time.time()
    kalan = []
    tur = f"prev_{grup}" + ("" if parca is None else f"_p{parca}")
    try:
        for i, s in enumerate(st, 1):
            if (time.time() - t0) / 60 > sure:
                kalan = [x["id"] for x in st[i - 1:]]
                print(f"  Süre bütçesi ({sure:.0f} dk) doldu: {len(kalan)} istasyon ertesi çalıştırmaya kaldı.", flush=True)
                break
            try:
                js = json.loads(getir(url(s, degler, bas, son)))
                df = cevir(s, js, degler)
                tablolar.append(df)
                print(f"  [{i}/{len(st)}] {s['id']:7s} dolu %{100 * doluluk(df, degler):.0f}", flush=True)
            except Exception as e:
                hata.append(s["id"])
                print(f"  [{i}/{len(st)}] {s['id']:7s} HATA {str(e)[:150]}", flush=True)
            time.sleep(bekle)
    finally:                                                    # yarıda kesilse de harcanan kota sayılsın
        n = yanit_sayisi()
        kullanim_say(tur, w * n, n)
    if not tablolar:
        durum_yaz(cik, f"prev_{grup}", {"basarili": 0, "hata": len(hata)})
        sys.exit("Hiç veri alınamadı.")

    hepsi = pd.concat(tablolar, ignore_index=True)
    hepsi["gun"] = hepsi.ts.dt.date
    yazilan, atlanan = [], 0
    for g, df in hepsi.groupby("gun"):
        ad = f"{g}" + ("" if parca is None else f"_p{parca}") + ".parquet"
        yol = cik / "prev" / grup / f"{g.year}" / ad
        df = df.drop(columns="gun").sort_values(["istasyon", "model", "ts"]).reset_index(drop=True)
        yeni = doluluk(df, degler)
        if yol.exists():
            eski = pd.read_parquet(yol)
            # eksik istasyonları ekle; mevcutları ancak yeni çekim daha doluysa değiştir
            eski_ist = set(eski.istasyon)
            ek = df[~df.istasyon.isin(eski_ist)]
            if len(ek) == 0 and yeni <= doluluk(eski, degler) + 0.01:
                atlanan += 1
                continue
            if len(ek) and yeni <= doluluk(eski, degler) + 0.01:
                df = pd.concat([eski, ek], ignore_index=True)
            df = df.sort_values(["istasyon", "model", "ts"]).reset_index(drop=True)
        yol.parent.mkdir(parents=True, exist_ok=True)
        tmp = yol.with_suffix(".tmp")
        df.to_parquet(tmp, index=False, compression="zstd", compression_level=9)
        tmp.replace(yol)
        yazilan.append(f"{g}")
    dk = (time.time() - t0) / 60
    print(f"Yazılan gün: {len(yazilan)} ({', '.join(yazilan[-5:])}{' …' if len(yazilan) > 5 else ''}), değişmeyen: {atlanan}, "
          f"hatalı istasyon: {len(hata)}, süreye kalan: {len(kalan)} · {dk:.1f} dk", flush=True)
    durum_yaz(cik, f"prev_{grup}" + ("" if parca is None else f"_p{parca}"),
              {"basarili": len(st) - len(hata) - len(kalan), "hata": len(hata), "kalan": len(kalan), "dk": round(dk, 1), "hatali": hata[:20], "yazilan_gun": len(yazilan),
               "pencere": f"{bas}…{son}", "agirlik": round(w * (len(st) - len(hata) - len(kalan)))})
    if len(hata) > 0.1 * len(st):
        sys.exit(f"Hatalı istasyon oranı yüksek: {len(hata)}/{len(st)}")


if __name__ == "__main__":
    main()
