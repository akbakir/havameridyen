"""IEM METAR günlük toplayıcı (5 Ara 2026, Ali Kemal).

stations.json'daki ICAO'lu havalimanları (63), son 3 gün (bugün hariç), tek istek. Gün dosyası yalnız yoksa ya da
yeni çekimde daha çok rapor varsa yazılır. Çözme ML tarafında (scripts/ml/iem-metar.py).

  python scripts/veri/metar_gunluk.py --cikis <veri deposu> [--gun 3]
Çıktı: obs/metar/<YYYY>/<YYYY-MM-DD>.csv.gz (station,valid,metar; UTC)
"""
import gzip, sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import arg, bugun_utc, cikis, durum_yaz, getir, istasyonlar, yaz_gz  # noqa: E402


def main():
    cik = cikis()
    n = int(arg("gun", 3))
    son = bugun_utc() - timedelta(days=1)
    bas = son - timedelta(days=n - 1)
    bit = son + timedelta(days=1)
    icao = sorted({s["icao"] for s in istasyonlar() if s.get("icao")})
    u = ("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + "&".join(f"station={i}" for i in icao) +
         f"&data=metar&year1={bas.year}&month1={bas.month}&day1={bas.day}&year2={bit.year}&month2={bit.month}&day2={bit.day}"
         "&tz=Etc/UTC&format=onlycomma&latlon=no&missing=M&trace=T&direct=no&report_type=3&report_type=4")
    t = getir(u, zaman=300).decode("utf-8", errors="replace")
    if not t.startswith("station"):
        sys.exit(f"IEM beklenmeyen yanıt: {t[:150]!r}")
    bas_satir, *satir = t.splitlines()
    gunluk = {}
    for ln in satir:
        p = ln.split(",", 2)
        if len(p) == 3:
            gunluk.setdefault(p[1][:10], []).append(ln)
    yazilan = []
    for g, ss in sorted(gunluk.items()):
        yol = cik / "obs" / "metar" / g[:4] / f"{g}.csv.gz"
        if yol.exists():
            eski = gzip.open(yol, "rt", encoding="utf-8").read().splitlines()
            if len(ss) <= len(eski) - 1:
                continue
        yaz_gz(yol, ("\n".join([bas_satir] + ss) + "\n").encode("utf-8"))
        yazilan.append(f"{g}:{len(ss)}")
    ist = len({ln.split(',', 1)[0] for ln in satir})
    print(f"IEM {bas}…{son}: {len(satir):,} rapor, {ist}/{len(icao)} havalimanı · yazılan {yazilan or 'yok (değişmedi)'}", flush=True)
    durum_yaz(cik, "metar", {"rapor": len(satir), "havalimani": ist, "pencere": f"{bas}…{son}", "yazilan": yazilan})
    if not satir:
        sys.exit("IEM'den rapor alınamadı.")


if __name__ == "__main__":
    main()
