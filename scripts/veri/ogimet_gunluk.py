"""Ogimet SYNOP günlük toplayıcı (5 Ara 2026, Ali Kemal).

Blok 17 (Türkiye, Kıbrıs, KKTC) ham SYNOP mesajları, son 3 gün (bugün hariç). Gün dosyası yalnız yoksa ya da yeni
çekimde daha çok mesaj varsa yazılır. Çözme ve yağış blokları ML tarafında (scripts/ml/ogimet_synop.py kuralları).

  python scripts/veri/ogimet_gunluk.py --cikis <veri deposu> [--gun 3]
Çıktı: obs/synop/<YYYY>/17_<YYYYMMDD>.txt.gz (satır: wmo,YYYY,MM,DD,HH,mm,AAXX ...)
"""
import gzip, re, sys, time
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import arg, bugun_utc, cikis, durum_yaz, getir, yaz_gz  # noqa: E402

URL = "https://www.ogimet.com/cgi-bin/getsynop?block=17&begin={b}&end={e}"


def main():
    cik = cikis()
    n = int(arg("gun", 3))
    son = bugun_utc() - timedelta(days=1)
    bas = son - timedelta(days=n - 1)
    u = URL.format(b=bas.strftime("%Y%m%d0000"), e=son.strftime("%Y%m%d2359"))
    satir = []
    for deneme in range(3):                       # boş yanıt çoğu zaman hız sınırı: bekleyip yeniden
        t = getir(u, zaman=300).decode("latin-1", errors="replace")
        satir = [ln for ln in t.splitlines() if re.match(r"^\d{5},\d{4},", ln)]
        if satir:
            break
        print(f"  boş yanıt ({t.strip()[:80]!r}) → {80 * (deneme + 1)} sn bekleyip yeniden", flush=True)
        time.sleep(80 * (deneme + 1))
    gunluk = {}
    for ln in satir:
        p = ln.split(",", 4)
        gunluk.setdefault(f"{p[1]}{p[2]}{p[3]}", []).append(ln)
    yazilan = []
    for g, ss in sorted(gunluk.items()):
        yol = cik / "obs" / "synop" / g[:4] / f"17_{g}.txt.gz"
        if yol.exists():
            eski = gzip.open(yol, "rt", encoding="utf-8").read().splitlines()
            if len(ss) <= len(eski):
                continue
        yaz_gz(yol, ("\n".join(ss) + "\n").encode("utf-8"))
        yazilan.append(f"{g}:{len(ss)}")
    istasyon = len({ln[:5] for ln in satir})
    print(f"Ogimet {bas}…{son}: {len(satir):,} mesaj, {istasyon} istasyon · yazılan {yazilan or 'yok (değişmedi)'}", flush=True)
    durum_yaz(cik, "synop", {"mesaj": len(satir), "istasyon": istasyon, "pencere": f"{bas}…{son}", "yazilan": yazilan})
    if not satir:
        sys.exit("Ogimet'ten mesaj alınamadı (hız sınırı ya da engel).")


if __name__ == "__main__":
    main()
