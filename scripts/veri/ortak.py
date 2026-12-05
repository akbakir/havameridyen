"""Günlük veri toplayıcılarının ortak parçaları (5 Ara 2026, Ali Kemal).

Toplayıcılar özel veri deposunda (akbakir/havameridyen-veri) GitHub Actions ile her gün çalışır; bu açık depodaki kodu
okur, veriyi --cikis klasörüne (veri deposunun kökü) yazar. Plan: proje notu canli-veri-akisi-plani.md.
"""
import gzip, json, os, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KOD = Path(__file__).resolve().parents[2]                       # açık kod deposunun kökü
UA = "havameridyen-veri/1.0 (gunluk toplayici; github.com/akbakir/havameridyen)"


def istasyonlar():
    st = json.load(open(KOD / "data/ml/stations.json", encoding="utf-8"))
    return [s for s in st if s.get("lat") is not None and s.get("lon") is not None]


def bugun_utc():
    return datetime.now(timezone.utc).date()


def arg(ad, varsayilan=None):
    a = sys.argv[1:]
    if f"--{ad}" in a:
        i = a.index(f"--{ad}")
        if i + 1 < len(a) and not a[i + 1].startswith("--"):
            return a[i + 1]
        return True
    return varsayilan


def cikis():
    c = Path(arg("cikis", ".")).resolve()
    c.mkdir(parents=True, exist_ok=True)
    return c


def getir(url, deneme=5, zaman=120, ilk_bekleme=10):
    """GET; 429 ve 5xx / ağ hatalarında artan bekleme. 4xx (429 dışı) kalıcı hata sayılır."""
    son = None
    for d in range(deneme):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=zaman) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            son = e
            if e.code == 429:
                w = 60 * (d + 1)
            elif e.code >= 500:
                w = ilk_bekleme * 2 ** d
            else:
                raise
        except Exception as e:                                   # zaman aşımı, bağlantı
            son = e
            w = ilk_bekleme * 2 ** d
        print(f"    {type(son).__name__}: {str(son)[:120]} → {w} sn bekleyip yeniden", flush=True)
        time.sleep(w)
    raise son


def yaz_gz(yol, veri: bytes):
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(yol.suffix + ".tmp")
    with gzip.open(tmp, "wb", compresslevel=9) as f:
        f.write(veri)
    tmp.replace(yol)


def durum_yaz(cik, ad, bilgi):
    """saglik/calisma.json: her toplayıcının son çalışması (sağlık raporu okur)."""
    p = cik / "saglik" / "calisma.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    d = json.load(open(p, encoding="utf-8")) if p.exists() else {}
    d[ad] = {"zaman": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), **bilgi}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def gunler(bas: date, son: date):
    d = bas
    while d <= son:
        yield d
        d += timedelta(days=1)
