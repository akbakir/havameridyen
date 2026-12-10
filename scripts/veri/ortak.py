"""Günlük veri toplayıcılarının ortak parçaları (5 Ara 2026, Ali Kemal).

Toplayıcılar özel veri deposunda (akbakir/havameridyen-veri) GitHub Actions ile her gün çalışır; bu açık depodaki kodu
okur, veriyi --cikis klasörüne (veri deposunun kökü) yazar. Plan: proje notu canli-veri-akisi-plani.md.
"""
import gzip, json, os, sys, time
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


_OTURUM = None
_YANIT = [0]                                                    # getir() ile alınan, 429 olmayan yanıt sayısı


def yanit_sayisi():
    return _YANIT[0]


def kullanim_say(tur, agirlik, istek):
    """Open-Meteo kullanımını sitenin sayacına (Upstash Redis) ekler (10 Ara 2026, Ali Kemal). Vercel sunucusunun
    sayacından ayrı anahtarlara yazılır (om:gh:<gün>, om:ghreq:<gün>): ücretsiz katman sınırı IP başınadır, GitHub
    çalıştırıcısının IP'si Vercel'inkinden farklıdır. KV_REST_API_URL / KV_REST_API_TOKEN yoksa sessizce atlanır;
    sayaç hatası toplamayı asla bozmaz."""
    url = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL")
    tok = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN")
    if not url or not tok or istek <= 0:
        return
    gun = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d")   # TSİ günü, site sayacıyla aynı
    k1, k2 = f"om:gh:{gun}", f"om:ghreq:{gun}"
    komut = [["HINCRBYFLOAT", k1, tur, str(round(agirlik, 2))], ["INCRBY", k2, str(int(istek))],
             ["EXPIRE", k1, str(40 * 86400)], ["EXPIRE", k2, str(40 * 86400)]]
    try:
        import requests
        r = requests.post(url.rstrip("/") + "/pipeline", json=komut, headers={"Authorization": f"Bearer {tok}"}, timeout=15)
        print(f"  Kullanım sayacı: {tur} +{agirlik:,.0f} çağrı, {istek} istek ({r.status_code})", flush=True)
    except Exception as e:
        print(f"  Kullanım sayacı yazılamadı: {type(e).__name__}", flush=True)


def _oturum():
    """Tek HTTPS oturumu (keep-alive): her istekte yeni TLS el sıkışması olmasın. 5 Ara ilk tam çalıştırmada yeni
    bağlantıların ~1/3'ü el sıkışmada 2 dk asılı kaldı; bağlantıyı yeniden kullanmak ve kurma süresini kısaltmak çözüm."""
    global _OTURUM
    if _OTURUM is None:
        import requests
        _OTURUM = requests.Session()
        _OTURUM.headers["User-Agent"] = UA
    return _OTURUM


def getir(url, deneme=5, zaman=120, ilk_bekleme=10):
    """GET; bağlantı kurma 15 sn ile sınırlı. 429 ve 5xx / ağ hatalarında artan bekleme. 4xx (429 dışı) kalıcı hata."""
    import requests
    son = None
    for d in range(deneme):
        try:
            r = _oturum().get(url, timeout=(15, zaman))
            if r.status_code != 429:
                _YANIT[0] += 1                                  # sunucunun işlediği istek (kota sayacı için)
            if r.status_code == 200:
                return r.content
            son = RuntimeError(f"HTTP {r.status_code}: {r.text[:150]}")
            if r.status_code == 429:
                w = 60 * (d + 1)
            elif r.status_code >= 500:
                w = ilk_bekleme * 2 ** d
            else:
                raise son
        except requests.RequestException as e:                  # zaman aşımı, bağlantı
            son = e
            w = 5 if isinstance(e, requests.ConnectTimeout) else ilk_bekleme * 2 ** d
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
