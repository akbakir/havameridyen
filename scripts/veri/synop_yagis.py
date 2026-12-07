"""Ogimet ham SYNOP'tan saatlik yağış (7 Ara 2026): scripts/ml/ogimet_synop.py'deki çözme ve 6 saatlik blok kurallarının
veri deposu sürümü (aynı kurallar; scripts/veri/golge.py ve ileride yağış katsayı yenilemesi kullanır).

Kurallar (ayrıntı: sinoptik-yagis-kodlari.md):
  6RRRtR: 00Z/12Z 6 sa doğrudan; 06Z/18Z 12 sa − önceki 6 sa; iR = 3 → o raporun süresi 0
  ara saatlik / 3 saatlik 6RRRtR (tR = 5 / 7) blok boşsa toplanır, doluysa saatlere paylaştırma ağırlığı olur
  7R24 (06Z): tek eksik blok = R24 − diğer üçü; 06Z mesajı + 333 var, 7-grup yok, çelişen rapor yok → 06–06 kuru
  W1W2 / ww (ana saatler, son 6 sa): yağış belirtisi yoksa blok kuru (ix 2 / 5 = hadise yok → kuru)
  12 sa toplam tek kaynaksa iki bloğa eşit; blok 6 saate eşit bölünür (dizi indeksi i = i:00–i:59 UTC)
"""
import gzip, re
from datetime import datetime, timedelta

import numpy as np

TR = {"1": 6, "2": 12, "3": 18, "4": 24, "5": 1, "6": 2, "7": 3, "8": 9, "9": 15}


def rrr(s):
    if not re.fullmatch(r"\d{3}", s): return np.nan
    v = int(s)
    if v <= 988: return float(v)
    if v == 989: return 989.0
    if v == 990: return 0.0
    return (v - 990) / 10


def coz(satir):
    """Yağış için gereken alanlar: no, ts, iR, ix, rrr1/tr1, rrr3/tr3, r24, ww, w1, w2, k333 (ogimet_synop.coz ile aynı)."""
    p = satir.split(",", 6)
    if len(p) < 7: return None
    idx, y, mo, d, h, mi, msg = p
    g = msg.strip().rstrip("=").strip().split()
    if len(g) < 4 or g[0] != "AAXX" or "NIL" in g: return None
    if g[2] != idx: return None
    r = dict(no=int(idx), ts=datetime(int(y), int(mo), int(d), int(h), int(mi)))
    i = 3
    s1 = g[i]; i += 1
    if len(s1) != 5: return None
    r["iR"] = s1[0]; r["ix"] = s1[1]
    nd = g[i] if i < len(g) else ""; i += 1
    if len(nd) == 5:
        ff = int(nd[3:5]) if nd[3:5].isdigit() else -1
        if ff == 99 and i < len(g) and g[i].startswith("00") and len(g[i]) == 5: i += 1
    son = 0
    while i < len(g) and g[i] not in ("222", "333", "444", "555") and not g[i].startswith("222"):
        k = g[i]
        if len(k) == 5 and k[0].isdigit() and int(k[0]) > son:
            son = int(k[0])
            if k[0] == "6": r["rrr1"] = rrr(k[1:4]); r["tr1"] = TR.get(k[4], np.nan)
            elif k[0] == "7":
                r["ww"] = int(k[1:3]) if k[1:3].isdigit() else np.nan
                r["w1"] = int(k[3]) if k[3].isdigit() else np.nan
                r["w2"] = int(k[4]) if k[4].isdigit() else np.nan
        i += 1
    while i < len(g) and g[i] != "333": i += 1
    r["k333"] = i < len(g) and g[i] == "333"
    if r["k333"]:
        i += 1; son = 0
        while i < len(g) and g[i] not in ("444", "555"):
            k = g[i]
            if len(k) == 5 and k[0].isdigit():
                n = int(k[0])
                if n == 5 and k[1] == "5" and son <= 5: son = 5
                elif n == 9 and k[1:3] in ("10", "11") and k[3:].isdigit(): pass
                elif n >= son or n in (8, 9):
                    if n == 6 and son < 6: r["rrr3"] = rrr(k[1:4]); r["tr3"] = TR.get(k[4], np.nan)
                    elif n == 7 and son < 7 and k[1:].isdigit():
                        v = int(k[1:]); r["r24"] = 0.0 if v == 9999 else (np.nan if v == 9998 else v / 10)
                    son = max(son, n)
            i += 1
    return r


def oku(dosyalar):
    """Ogimet günlük dosyaları (.txt ya da .txt.gz) → {istasyon: [mesaj sözlükleri]} (aynı istasyon + zamandan sonuncusu)."""
    S = {}
    for f in dosyalar:
        op = gzip.open if str(f).endswith(".gz") else open
        with op(f, "rt", encoding="utf-8") as fh:
            for ln in fh:
                if not re.match(r"^\d{5},\d{4},", ln): continue
                try:
                    r = coz(ln.strip())
                except Exception:
                    r = None
                if r: S.setdefault(r["no"], {})[r["ts"]] = r
    return {no: [d[k] for k in sorted(d)] for no, d in S.items()}


def saatlik(mesajlar, t0, nh):
    """Bir istasyonun mesajları → saatlik yağış dizisi (nh,), t0 = dizinin ilk saati (UTC, tam saat). Boş = NaN."""
    HR = (np.arange(nh) + t0.hour) % 24
    a = lambda: np.full(nh, np.nan)
    p6, p12, p24, p1, p3 = a(), a(), a(), a(), a()
    msg, k333, kuruW, poz = (np.zeros(nh, bool) for _ in range(4))
    yuvarla = lambda ts: ts.replace(minute=0, second=0) + (timedelta(hours=1) if ts.minute >= 30 else timedelta(0))
    for r in mesajlar:
        ts = r["ts"]; i = int((yuvarla(ts) - t0).total_seconds() // 3600)
        if not 0 <= i < nh: continue
        for rr, tr in (("rrr1", "tr1"), ("rrr3", "tr3")):
            v, L = r.get(rr, np.nan), r.get(tr, np.nan)
            if np.isnan(v) or np.isnan(L): continue
            if L == 1: p1[i] = v
            if L == 3: p3[i] = v
        ana = (ts.minute == 0 or ts.minute >= 50) and yuvarla(ts).hour % 6 == 0
        if not ana: continue
        msg[i] = True; k333[i] = bool(r.get("k333"))
        for rr, tr in (("rrr1", "tr1"), ("rrr3", "tr3")):
            v, L = r.get(rr, np.nan), r.get(tr, np.nan)
            if np.isnan(v) or np.isnan(L): continue
            if L == 6: p6[i] = v
            if L == 12: p12[i] = v
        if str(r.get("iR")) == "3":
            if HR[i] in (0, 12) and np.isnan(p6[i]): p6[i] = 0.0
            if HR[i] in (6, 18) and np.isnan(p12[i]): p12[i] = 0.0
        if not np.isnan(r.get("r24", np.nan)): p24[i] = r["r24"]
        w1, w2, ww = r.get("w1", np.nan), r.get("w2", np.nan), r.get("ww", np.nan)
        w1_ = -1 if np.isnan(w1) else w1; w2_ = -1 if np.isnan(w2) else w2; ww_ = -1 if np.isnan(ww) else ww
        yag = w1_ >= 5 or w2_ >= 5 or 50 <= ww_ <= 99 or 20 <= ww_ <= 27
        kuru = (not yag and not np.isnan(w1) and not np.isnan(w2)) or str(r.get("ix")) in ("2", "5")
        if kuru: kuruW[i] = True
    B = np.full(nh, np.nan)
    for e in range(6, nh):
        h = HR[e]
        if h % 6: continue
        if h in (0, 12):
            if not np.isnan(p6[e]): B[e] = p6[e]
        else:
            if not np.isnan(p12[e]) and p12[e] == 0: B[e] = B[e - 6] = 0.0
            elif not np.isnan(p12[e]) and not np.isnan(B[e - 6]): B[e] = max(p12[e] - B[e - 6], 0.0)
    for e in range(6, nh):
        if HR[e] % 6 or not np.isnan(B[e]): continue
        h1 = p1[e - 5:e + 1]
        if not np.isnan(h1).any(): B[e] = float(h1.sum())
        elif not np.isnan(p3[e - 3]) and not np.isnan(p3[e]): B[e] = float(p3[e - 3] + p3[e])
    for P in (p1, p3, p6, p12, p24): poz |= np.nan_to_num(P, nan=0.0) > 0
    for e in range(24, nh):
        if HR[e] != 6: continue
        bl = [e, e - 6, e - 12, e - 18]
        if not np.isnan(p24[e]):
            miss = [b for b in bl if np.isnan(B[b])]
            if len(miss) == 1: B[miss[0]] = max(p24[e] - np.nansum(B[bl]), 0.0)
        elif msg[e] and k333[e] and not poz[e - 23:e + 1].any() and not poz[e + 1:e + 7].any():
            for b in bl:
                if np.isnan(B[b]): B[b] = 0.0
    for e in range(6, nh):
        if HR[e] % 6 == 0 and np.isnan(B[e]) and kuruW[e] and not poz[e - 5:e + 1].any(): B[e] = 0.0
    for e in range(12, nh):
        if HR[e] in (6, 18) and not np.isnan(p12[e]) and np.isnan(B[e]) and np.isnan(B[e - 6]):
            B[e] = B[e - 6] = p12[e] / 2
    A = np.full(nh, np.nan)
    for e in range(6, nh):
        if HR[e] % 6 or np.isnan(B[e]): continue
        h1 = p1[e - 5:e + 1]; h3 = (p3[e - 3], p3[e])
        if not np.isnan(h1).any():
            tot = float(h1.sum())
            A[e - 6:e] = h1 * (B[e] / tot) if tot > 0 else (0.0 if B[e] == 0 else B[e] / 6)
        elif not np.isnan(h3[0]) and not np.isnan(h3[1]):
            tot = h3[0] + h3[1]
            w = (h3[0] / tot, h3[1] / tot) if tot > 0 else (0.5, 0.5)
            A[e - 6:e - 3] = B[e] * w[0] / 3; A[e - 3:e] = B[e] * w[1] / 3
        else:
            A[e - 6:e] = B[e] / 6
    return A
