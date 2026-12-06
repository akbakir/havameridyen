"""Veri sağlık raporu (5 Ara 2026, Ali Kemal): EMOS'un geri dönüş kuralını besler.

Her gün toplayıcılardan sonra çalışır; veri deposundaki son 60 günden istasyon başına:
  - model arşivi tamlığı (öncü 1 sıcaklık; son 3 gün ve son 60 gün, model başına)
  - gözlem kaynağı (synop / metar / yok), son gözlem günü, son 60 günde gözlemli gün oranı
  - önerilen yöntem (durum):
      ortanca      model arşivi neredeyse hiç yok (yeni istasyon ya da toplama kesik)
      agirlikli    bir ya da daha çok model son 3 günde eksik (< %80) — EMOS o modelsiz çalışamaz
                   ya da gözlem var ama son 60 günün %70'inden azı gözlemli
      emos_genis   açık kaynakta gözlem yok (YEREL'den başka gözlemi olmayan ~117 istasyon): μ genişleyen pencere,
                   YEREL'in bütün geçmişi (R2b testi 6 Ara: canlı 60 güne göre ~%2 kayıp)
      emos         her şey yerinde
Genel denetimler başarısız olursa çıkış kodu 1 → GitHub iş akışı başarısız → e-posta:
  - çekirdek model arşivinin son kesin günü (bugün − 2) yok
  - bir model bütün istasyonlarda son 3 günde %50'nin altında (model kesilmiş ya da adı değişmiş)
  - SYNOP ya da METAR'ın dünkü dosyası yok

  python scripts/veri/saglik.py --cikis <veri deposu>
Çıktı: saglik/saglik.json (makine), saglik/ozet.md (okunur)
"""
import gzip, json, re, sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ortak import bugun_utc, cikis, gunler, istasyonlar  # noqa: E402
from prev_gunluk import MODELLER  # noqa: E402

PENCERE = 60
ESIK_MODEL = 0.8       # son 3 gün, istasyon başına
ESIK_GOZLEM = 0.7      # son 60 günde gözlemli gün oranı
KOL = "temperature_2m_l1"


def synop_no(s):
    if s.get("wmo"):
        return str(s["wmo"])
    m = re.fullmatch(r"M?(17\d{3})", s["id"])
    return m.group(1) if m else None


def main():
    cik = cikis()
    bugun = bugun_utc()
    son_prev = bugun - timedelta(days=2)
    dun = bugun - timedelta(days=1)
    bas = bugun - timedelta(days=PENCERE)
    st = istasyonlar()
    hatalar, uyarilar = [], []

    # ---- model arşivi
    parca = []
    for g in gunler(bas, son_prev):
        p = cik / "prev" / "cekirdek" / f"{g.year}" / f"{g}.parquet"
        if p.exists():
            d = pd.read_parquet(p, columns=["istasyon", "model", "ts", KOL])
            d["gun"] = g
            parca.append(d)
    gun_sayisi = len(parca)
    if not (cik / "prev" / "cekirdek" / f"{son_prev.year}" / f"{son_prev}.parquet").exists():
        hatalar.append(f"Çekirdek model arşivinde son kesin gün ({son_prev}) yok")
    if parca:
        P = pd.concat(parca, ignore_index=True)
        P["dolu"] = P[KOL].notna()
        t60 = P.groupby(["istasyon", "model"]).dolu.mean()
        t3 = P[P.gun >= son_prev - timedelta(days=2)].groupby(["istasyon", "model"]).dolu.mean()
        genel3 = P[P.gun >= son_prev - timedelta(days=2)].groupby("model").dolu.mean()
    else:
        t60 = t3 = genel3 = pd.Series(dtype=float)
    for m in MODELLER:
        v = float(genel3.get(m, 0.0))
        if parca and v < 0.5:
            hatalar.append(f"Model {m}: son 3 günde bütün istasyonlarda doluluk %{100 * v:.0f}")
        elif parca and v < ESIK_MODEL:
            uyarilar.append(f"Model {m}: son 3 günde doluluk %{100 * v:.0f}")

    # ---- gözlem: SYNOP (istasyon numarası → gün kümesi), METAR (ICAO → gün kümesi)
    syn, syn_gun = defaultdict(set), set()            # *_gun: o kaynağın dosyası olan günler (tamlığın paydası)
    for g in gunler(bas, dun):
        p = cik / "obs" / "synop" / f"{g.year}" / f"17_{g:%Y%m%d}.txt.gz"
        if p.exists():
            syn_gun.add(g)
            sayi = defaultdict(int)
            for ln in gzip.open(p, "rt", encoding="utf-8"):
                sayi[ln[:5]] += 1
            for no, n in sayi.items():
                if n >= 4:                                   # günde en az 4 rapor: o gün gözlemli
                    syn[no].add(g)
    met, met_gun = defaultdict(set), set()
    for g in gunler(bas, dun):
        p = cik / "obs" / "metar" / f"{g.year}" / f"{g}.csv.gz"
        if p.exists():
            met_gun.add(g)
            sayi = defaultdict(int)
            for ln in list(gzip.open(p, "rt", encoding="utf-8"))[1:]:
                sayi[ln.split(",", 1)[0]] += 1
            for icao, n in sayi.items():
                if n >= 12:
                    met[icao].add(g)
    if not (cik / "obs" / "synop" / f"{dun.year}" / f"17_{dun:%Y%m%d}.txt.gz").exists():
        hatalar.append(f"SYNOP: dünün ({dun}) dosyası yok")
    if not (cik / "obs" / "metar" / f"{dun.year}" / f"{dun}.csv.gz").exists():
        hatalar.append(f"METAR: dünün ({dun}) dosyası yok")
    gozlem_gun = len(syn_gun | met_gun)

    # ---- istasyon başına durum
    satirlar = []
    for s in st:
        sid = s["id"]
        m3 = {m: round(float(t3.get((sid, m), 0.0)), 3) for m in MODELLER}
        m60 = {m: round(float(t60.get((sid, m), 0.0)), 3) for m in MODELLER}
        no, icao = synop_no(s), s.get("icao")
        gs = syn.get(no, set()) if no else set()
        gm = met.get(icao, set()) if icao else set()
        g_all = gs | gm
        kaynak = "synop" if gs else ("metar" if gm else "yok")
        # her kaynak kendi dosyası olan günlere göre; istasyonun tamlığı kaynaklarından en iyisi
        tamlik = round(max(len(gs) / max(1, len(syn_gun)), len(gm) / max(1, len(met_gun))), 3)
        eksik = [m for m in MODELLER if m3[m] < ESIK_MODEL]
        if parca and max(m60.values()) < 0.3:
            durum = "ortanca"
        elif eksik:
            durum = "agirlikli"
        elif kaynak == "yok":
            durum = "emos_genis"
        elif tamlik < ESIK_GOZLEM:
            durum = "agirlikli"
        else:
            durum = "emos"
        satirlar.append({"id": sid, "ad": s.get("name", ""), "grup": s.get("grup", ""), "durum": durum,
                         "gozlem_kaynak": kaynak, "gozlem_tamlik": tamlik,
                         "son_gozlem": str(max(g_all)) if g_all else None, "eksik_model": eksik,
                         "model_tamlik_3g": m3, "model_tamlik_60g": m60})

    sayim = defaultdict(int)
    for r in satirlar:
        sayim[r["durum"]] += 1
    calisma = {}
    cp = cik / "saglik" / "calisma.json"
    if cp.exists():
        calisma = json.load(open(cp, encoding="utf-8"))
    rapor = {"tarih": str(bugun), "pencere": f"{bas}…{dun}", "model_arsivi_gun": gun_sayisi, "gozlem_gun": gozlem_gun,
             "durum_sayisi": dict(sayim), "model_doluluk_3g": {m: round(float(genel3.get(m, 0.0)), 3) for m in MODELLER},
             "hatalar": hatalar, "uyarilar": uyarilar, "calisma": calisma, "istasyonlar": satirlar}
    (cik / "saglik").mkdir(exist_ok=True)
    (cik / "saglik" / "saglik.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    md = [f"# Veri sağlığı — {bugun}", "",
          f"Pencere {bas} … {dun} · model arşivi {gun_sayisi} gün · gözlem {gozlem_gun} gün", "",
          "| Durum | İstasyon |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(sayim.items())] + [
          "", "| Model | Son 3 gün doluluk |", "|---|---|"] + [
          f"| {m} | %{100 * float(genel3.get(m, 0.0)):.0f} |" for m in MODELLER] + [
          "", "| Kaynak | İstasyon |", "|---|---|"] + [
          f"| {k} | {sum(1 for r in satirlar if r['gozlem_kaynak'] == k)} |" for k in ("synop", "metar", "yok")]
    if hatalar or uyarilar:
        md += ["", "## Hatalar ve uyarılar", ""] + [f"- HATA: {h}" for h in hatalar] + [f"- Uyarı: {u}" for u in uyarilar]
    md += ["", "## Toplayıcıların son çalışması", "", "| Toplayıcı | Zaman (UTC) | Bilgi |", "|---|---|---|"] + [
        f"| {k} | {v.get('zaman')} | {', '.join(f'{a}={b}' for a, b in v.items() if a not in ('zaman', 'hatali', 'yazilan'))} |"
        for k, v in sorted(calisma.items())]
    (cik / "saglik" / "ozet.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"Sağlık {bugun}: " + ", ".join(f"{k} {v}" for k, v in sorted(sayim.items())) +
          f" · model arşivi {gun_sayisi} gün · gözlem {gozlem_gun} gün")
    for u in uyarilar:
        print("  Uyarı:", u)
    for h in hatalar:
        print("  HATA:", h)
    if hatalar:
        sys.exit(1)


if __name__ == "__main__":
    main()
