"""Ogimet ham SYNOP (Türkiye, blok 17): indir → çöz → 6 saatlik yağış blokları → YEREL ile karşılaştır (3 Ara 2026)

Neden: NOAA GHCNh 6RRRtR'nin yalnız ~%33'ünü taşıyor, 000 / iR / W1W2 yok → "yağış yok" ile "veri yok" ayrılamıyor.
Ham mesajda hepsi var (bkz. docs: sinoptik-yagis-kodlari.md).

Adımlar
  1. indir   ml-data/obs/ogimet_ham/gun/17_YYYYMMDD.txt  (getsynop?block=17, uyarlamalı 1–16 günlük pencere)
  2. çöz     ml-data/obs/synop.parquet  — istasyon, ts, iR, ix, t, td, tmax, tmin, rrr1/tr1 (KISIM 1), rrr3/tr3 (333),
             r24 (333 7-grup), ww, w1, w2, k333 (333 kısmı var mı), N, dd, ff_ms, gorus_km, h_bulut, p_ist, p_deniz,
             egilim/ppp, Nh/CL/CM/CH, zemin, kar_cm, gunes_gun/gunes_saat, hamle10_ms/hamle_ms (910/911), ham (tam mesaj)
  3. bloklar 6 saatlik yağış (18–00, 00–06, 06–12, 12–18):
             a) 6RRRtR: 00Z/12Z 6 sa doğrudan; 06Z/18Z 12 sa − önceki 6 sa; iR = 3 → o raporun süresi 0
             b) 7R24 (06Z): 06–06; tek eksik blok = R24 − diğer üçü; 06Z mesajı var, 333 var ve 7-grup yok → 06–06 kuru
             c) W1W2 (ana saatler, son 6 sa) ve ww: 5–9 yok, ww 50–99 değil → blok kuru (ix 2/5 = hadise yok → kuru)
             Her blok 6 eşit saate bölünür (h = h:00–h:59). → ml-data/obs/synop_yagis_saatlik.parquet
  4. karşılaştırma: YEREL ile 06–06, 00–00, 6 sa (test yılı Kas 2025 – Eki 2026) + W1W2 doğrulaması
Kullanım
  python scripts/ml/ogimet_synop.py --indir      # yalnız indirme (sürdürülebilir; inen aylar atlanır)
  python scripts/ml/ogimet_synop.py              # çöz + blok + karşılaştır (eksik ay varsa önce indirir)
Çıktı: ml-data/acik_kaynak/synop_ozet.txt
"""
import sys, re, time, json, pathlib, ssl, urllib.request, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import truststore; truststore.inject_into_ssl(); SSL_CTX = None
except ImportError:
    try:
        import certifi; SSL_CTX = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        SSL_CTX = None
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
OBS = ROOT / "ml-data" / "obs"; HAM = OBS / "ogimet_ham"; OUT = ROOT / "ml-data" / "acik_kaynak"
for d in (HAM, OUT): d.mkdir(parents=True, exist_ok=True)
UA = "havameridyen-ml-veri/1.0 (arastirma; yavas indirme)"
BEKLE = 20                                                   # istekler arası saniye (Ogimet sınırı)

# ---------------- 1. indir ----------------
# 3 Ara: block=17 bir ay → boş; block=17 bir gün → ~2.000 mesaj (çalışıyor). Uyarlamalı pencere: 8 günle başla,
# boş dönerse yarıya in, art arda 4 başarıda iki katına çık (en çok 16 gün). Mesajlar güne göre dosyalanır.
URL = "https://www.ogimet.com/cgi-bin/getsynop?block=17&begin={b}&end={e}"
BAS, SON = pd.Timestamp("2024-01-01"), pd.Timestamp("2026-11-30")
GUN = HAM / "gun"; GUN.mkdir(exist_ok=True)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300, context=SSL_CTX) as r:
        return r.read().decode("latin-1", errors="replace")

def sorgu(b, e):
    url = URL.format(b=b.strftime("%Y%m%d0000"), e=e.strftime("%Y%m%d2359"))
    for deneme in range(4):
        try:
            t = get(url); time.sleep(BEKLE); return t
        except Exception as ex:
            w = BEKLE * (deneme + 2) * 2
            print(f"\n    hata: {ex} → {w} sn bekleyip yeniden"); time.sleep(w)
    return None

def var(d): return (GUN / f"17_{d:%Y%m%d}.txt").exists() or (GUN / f"17_{d:%Y%m%d}.bos").exists()

def indir():
    gunler = [d for d in pd.date_range(BAS, SON, freq="D") if not var(d)]
    print(f"Ogimet blok 17: {len((pd.date_range(BAS, SON)))} gün, indirilecek {len(gunler)} (istek arası {BEKLE} sn)")
    pen, ust, bos_ust, k, tekrar = 4, 0, 0, 0, False
    while k < len(gunler):
        b = gunler[k]; e = b
        while (e - b).days + 1 < pen and k + (e - b).days + 1 < len(gunler) and gunler[k + (e - b).days + 1] == e + pd.Timedelta(days=1):
            e += pd.Timedelta(days=1)
        t = sorgu(b, e)
        if t is None:
            print(f"\n    {b:%Y-%m-%d}–{e:%Y-%m-%d} indirilemedi; sonra yeniden çalıştırın"); k += (e - b).days + 1; continue
        satir = [ln for ln in t.splitlines() if re.match(r"^\d{5},\d{4},", ln)]
        if not satir and not tekrar:                         # boş yanıt çoğu zaman hız sınırı: bekle, aynı pencereyi bir kez daha dene
            tekrar = True; print(f"\n    boş yanıt → {BEKLE * 4} sn bekleyip aynı pencere yeniden"); time.sleep(BEKLE * 4); continue
        tekrar = False
        if not satir:
            if pen > 1:
                pen = max(1, pen // 2); ust = 0; print(f"\n    boş yanıt → pencere {pen} gün"); continue
            bos_ust += 1
            print(f"\n    {b:%Y-%m-%d}: tek gün de boş ({t.strip()[:100]!r})")
            if bos_ust >= 3:
                sys.exit("Art arda 3 gün boş: Ogimet engellemiş olabilir. Bir süre sonra yeniden çalıştırın (inenler atlanır).")
            (GUN / f"17_{b:%Y%m%d}.bos").write_text("", encoding="utf-8")   # gerçekten boş gün: bir daha sorma
            k += 1; continue
        bos_ust = 0
        df = {}
        for ln in satir:
            p_ = ln.split(",", 4); df.setdefault(f"{p_[1]}{p_[2]}{p_[3]}", []).append(ln)
        for d in pd.date_range(b, e):
            key = f"{d:%Y%m%d}"
            if key in df: (GUN / f"17_{key}.txt").write_text("\n".join(df[key]), encoding="utf-8")
        n_gun = (e - b).days + 1; k += n_gun; ust += 1
        if ust >= 6 and pen < 8: pen *= 2; ust = 0
        print(f"\r  {k}/{len(gunler)} · {b:%Y-%m-%d}–{e:%Y-%m-%d} · {len(satir):,} mesaj · pencere {pen} gün   ", end="", flush=True)
    print()

# ---------------- 2. çöz ----------------
def sicak(g):                                                # snTTT
    if not re.fullmatch(r"[01]\d{3}", g): return np.nan
    v = int(g[1:]) / 10; return -v if g[0] == "1" else v

def rrr(s):
    if not re.fullmatch(r"\d{3}", s): return np.nan
    v = int(s)
    if v <= 988: return float(v)
    if v == 989: return 989.0
    if v == 990: return 0.0                                  # iz (< 0,1 mm)
    return (v - 990) / 10

def gorus(vv):
    if not vv.isdigit(): return np.nan
    v = int(vv)
    if v <= 50: return v / 10
    if 56 <= v <= 80: return float(v - 50)
    if 81 <= v <= 88: return float((v - 80) * 5 + 30)
    if v == 89: return 75.0
    return {90: 0.03, 91: 0.05, 92: 0.2, 93: 0.5, 94: 1.0, 95: 2.0, 96: 4.0, 97: 10.0, 98: 20.0, 99: 50.0}.get(v, np.nan)

TR = {"1": 6, "2": 12, "3": 18, "4": 24, "5": 1, "6": 2, "7": 3, "8": 9, "9": 15}

def coz(satir):
    p = satir.split(",", 6)
    if len(p) < 7: return None
    idx, y, mo, d, h, mi, msg = p
    msg = msg.strip().rstrip("=").strip()
    g = msg.split()
    if len(g) < 4 or g[0] != "AAXX" or "NIL" in g: return None
    r = dict(no=int(idx), ts=pd.Timestamp(int(y), int(mo), int(d), int(h), int(mi)), ham=msg)
    i = 2
    if g[i] != idx: return None
    i += 1
    s1 = g[i]; i += 1                                         # iRixhVV
    if len(s1) != 5: return None
    r["iR"] = s1[0]; r["ix"] = s1[1]
    iw = g[1][4] if len(g[1]) == 5 else "/"                   # rüzgâr birimi: 0/1 m/s, 3/4 knot
    kt = 0.514444 if iw in "34" else 1.0
    r["h_bulut"] = int(s1[2]) if s1[2].isdigit() else np.nan
    r["gorus_km"] = gorus(s1[3:5])
    nd = g[i] if i < len(g) else ""; i += 1                   # Nddff
    if len(nd) == 5:
        r["N"] = int(nd[0]) if nd[0].isdigit() else np.nan
        r["dd"] = int(nd[1:3]) * 10 if nd[1:3].isdigit() and int(nd[1:3]) <= 36 else (np.nan if nd[1:3] != "99" else -1)
        ff = int(nd[3:5]) if nd[3:5].isdigit() else np.nan
        if ff == 99 and i < len(g) and g[i].startswith("00") and len(g[i]) == 5: ff = int(g[i][2:]); i += 1
        r["ff_ms"] = round(ff * kt, 1) if ff == ff else np.nan
    son = 0
    while i < len(g) and g[i] not in ("222", "333", "444", "555") and not g[i].startswith("222"):
        k = g[i]
        if len(k) == 5 and k[0].isdigit() and int(k[0]) > son:
            son = int(k[0])
            if k[0] == "1": r["t"] = sicak(k[1:])
            elif k[0] == "2" and k[1] in "01": r["td"] = sicak(k[1:])
            elif k[0] == "3" and k[1:].isdigit(): v = int(k[1:]) / 10; r["p_ist"] = v + 1000 if v < 100 else v
            elif k[0] == "4" and k[1] in "09" and k[1:].isdigit(): v = int(k[1:]) / 10; r["p_deniz"] = v + 1000 if v < 100 else v
            elif k[0] == "5" and k[1:].isdigit(): r["egilim"] = int(k[1]); r["ppp"] = int(k[2:]) / 10
            elif k[0] == "8":
                r["Nh"], r["CL"], r["CM"], r["CH"] = [int(c) if c.isdigit() else np.nan for c in k[1:]]
            elif k[0] == "6": r["rrr1"] = rrr(k[1:4]); r["tr1"] = TR.get(k[4], np.nan)
            elif k[0] == "7":
                r["ww"] = int(k[1:3]) if k[1:3].isdigit() else np.nan
                r["w1"] = int(k[3]) if k[3].isdigit() else np.nan
                r["w2"] = int(k[4]) if k[4].isdigit() else np.nan
        i += 1
    while i < len(g) and g[i] != "333": i += 1
    if i < len(g) and g[i] == "333":
        r["k333"] = True; i += 1; son = 0
        while i < len(g) and g[i] not in ("444", "555"):
            k = g[i]
            if len(k) == 5 and k[0].isdigit():
                n = int(k[0])
                if n == 5 and k[1] == "5" and son <= 5:       # 55SSS günlük / 553SS saatlik güneşlenme (+ ek gruplar)
                    if k[2] in "01" and k[2:].isdigit(): r["gunes_gun"] = int(k[2:]) / 10
                    elif k[2] == "3" and k[3:].isdigit(): r["gunes_saat"] = int(k[3:]) / 10
                    son = 5
                elif n == 9 and k[1:3] in ("10", "11") and k[3:].isdigit():   # 910ff / 911ff hamle
                    r["hamle10_ms" if k[1:3] == "10" else "hamle_ms"] = round(int(k[3:]) * kt, 1)
                elif n >= son or n in (8, 9):
                    if n == 1 and son < 1: r["tmax"] = sicak(k[1:])
                    elif n == 2 and son < 2: r["tmin"] = sicak(k[1:])
                    elif n == 3 and son < 3 and k[1].isdigit(): r["zemin"] = int(k[1])
                    elif n == 4 and son < 4 and k[2:].isdigit():
                        v = int(k[2:]); r["kar_cm"] = 0.0 if v == 997 else (np.nan if v >= 998 else float(v)); r["zemin_kar"] = int(k[1]) if k[1].isdigit() else np.nan
                    elif n == 6 and son < 6: r["rrr3"] = rrr(k[1:4]); r["tr3"] = TR.get(k[4], np.nan)
                    elif n == 7 and son < 7 and k[1:].isdigit():
                        v = int(k[1:]); r["r24"] = 0.0 if v == 9999 else (np.nan if v == 9998 else v / 10)
                    son = max(son, n)
            i += 1
    else:
        r["k333"] = False
    return r

def coz_hepsi():
    rows = []
    for f in sorted(GUN.glob("17_*.txt")):
        for ln in f.read_text(encoding="utf-8").splitlines():
            if not re.match(r"^\d{5},\d{4},", ln): continue
            try:
                r = coz(ln)
            except Exception:
                r = None
            if r: rows.append(r)
    S = pd.DataFrame(rows)
    for c in ("t", "td", "tmax", "tmin", "rrr1", "tr1", "rrr3", "tr3", "r24", "ww", "w1", "w2"):
        if c not in S: S[c] = np.nan
    S = S.sort_values(["no", "ts"]).drop_duplicates(["no", "ts"], keep="last")
    S.to_parquet(OBS / "synop.parquet", index=False)
    return S

def eksik_gunler():
    """Mesaj sayısı 15 günlük kayan ortancanın yarısından az olan günler (Ogimet yanıtı yarıda kesilmiş olabilir)."""
    n = pd.Series({pd.Timestamp(f.stem[3:]): sum(1 for _ in open(f, encoding="utf-8")) for f in GUN.glob("17_*.txt")}).sort_index()
    ref = n.rolling(15, center=True, min_periods=5).median()
    return n[n < 0.5 * ref], n

if "--eksik" in sys.argv:                                    # az mesajlı günleri silip yeniden indir
    ek, _ = eksik_gunler()
    print(f"Az mesajlı {len(ek)} gün: " + ", ".join(f"{d:%Y-%m-%d} ({v})" for d, v in ek.items()))
    for d in ek.index: (GUN / f"17_{d:%Y%m%d}.txt").unlink()
    indir()
    ek2, _ = eksik_gunler()
    print(f"Yeniden indirmeden sonra hâlâ az mesajlı {len(ek2)} gün: " + ", ".join(f"{d:%Y-%m-%d} ({v})" for d, v in ek2.items()))
    sys.exit(0)
if "--indir" in sys.argv:
    indir(); sys.exit(0)
if not any(GUN.glob("17_*.txt")): indir()
elif any(not var(d) for d in pd.date_range(BAS, SON)):
    print(f"Uyarı: {sum(not var(d) for d in pd.date_range(BAS, SON))} gün inmemiş; tamamlamak için önce --indir çalıştırın. Elde olanla devam.")
EK, NGUN = eksik_gunler()
if len(EK): print(f"Uyarı: {len(EK)} gün az mesajlı (yeniden indirmek için --eksik): " + ", ".join(f"{d:%Y-%m-%d}" for d in EK.index[:20]))
S = coz_hepsi()
print(f"synop.parquet: {len(S):,} mesaj · {S.no.nunique()} istasyon · {S.ts.min()} – {S.ts.max()}")

# ---------------- 3. 6 saatlik bloklar ----------------
T0 = np.datetime64("2024-01-01T00:00"); NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
TE0 = int((np.datetime64("2025-11-01") - T0) / np.timedelta64(1, "h")); TE1 = int((np.datetime64("2026-11-01") - T0) / np.timedelta64(1, "h"))
HR = np.arange(NH) % 24
def hi(ts): return ((pd.DatetimeIndex(ts).values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
S["i"] = hi(S.ts.dt.round("h")); S = S[(S.i >= 0) & (S.i < NH)]
S["ana"] = (S.ts.dt.minute.isin([0]) | (S.ts.dt.minute >= 50)) & (S.ts.dt.round("h").dt.hour % 6 == 0)

def bloklar(g):
    """İstasyonun saatlik yağış dizisi (6 eşit parça) ve blok kaynak sayacı."""
    a = lambda: np.full(NH, np.nan)
    p6, p12, p24, msg, k333, kuruW, yagW = a(), a(), a(), np.zeros(NH, bool), np.zeros(NH, bool), np.zeros(NH, bool), np.zeros(NH, bool)
    m = g[g.ana]
    ix = m.i.values; msg[ix] = True; k333[ix] = m.k333.fillna(False).values.astype(bool)
    for rr, tr in (("rrr1", "tr1"), ("rrr3", "tr3")):
        v = m[[rr, tr, "i"]].dropna()
        for L, P in ((6, p6), (12, p12)):
            q = v[v[tr] == L]; P[q.i.values] = q[rr].values
    q = m[m.iR.astype(str) == "3"]                            # iR = 3: yağış yok, grup verilmedi
    for i_ in q.i.values:
        if HR[i_] in (0, 12) and np.isnan(p6[i_]): p6[i_] = 0.0
        if HR[i_] in (6, 18) and np.isnan(p12[i_]): p12[i_] = 0.0
    q = m[["r24", "i"]].dropna(); p24[q.i.values] = q.r24.values
    # W1W2 / ww: son 6 saat
    w = m[["i", "ix", "ww", "w1", "w2"]]
    yok_hadise = w.ix.astype(str).isin(["2", "5"])
    w12 = w[["w1", "w2"]].fillna(-1).values; wwv = w.ww.fillna(-1).values
    yag = ((w12 >= 5).any(1)) | ((wwv >= 50) & (wwv <= 99)) | ((wwv >= 20) & (wwv <= 27))
    kuru = (~yag & w.w1.notna().values & w.w2.notna().values) | yok_hadise.values
    kuruW[w.i.values[kuru]] = True; yagW[w.i.values[yag]] = True
    B = np.full(NH, np.nan); how = np.zeros(NH, np.int8)       # 1 doğrudan, 2 çıkarma, 3 R24, 4 06Z 7-grup yok → kuru, 5 W1W2 kuru, 6 12 sa bölme
    for e in range(6, NH):
        h = HR[e]
        if h % 6: continue
        if h in (0, 12):
            if not np.isnan(p6[e]): B[e], how[e] = p6[e], 1
        else:
            if not np.isnan(p12[e]) and p12[e] == 0: B[e] = B[e - 6] = 0.0; how[e] = how[e - 6] = 1
            elif not np.isnan(p12[e]) and not np.isnan(B[e - 6]): B[e], how[e] = max(p12[e] - B[e - 6], 0.0), 2
    # Ara saatler: bazı istasyonlar her saat 6RRRtR (tR = 5 → 1 sa, 7 → 3 sa) veriyor (ör. 17601 333 60005).
    # Blok içinde saatlik ya da 3 saatlik değerler tamsa: blok boşsa onların toplamı, doluysa paylaştırma ağırlığı.
    p1, p3 = a(), a()
    for rr, tr in (("rrr1", "tr1"), ("rrr3", "tr3")):
        v = g[[rr, tr, "i"]].dropna()
        q = v[v[tr] == 1]; p1[q.i.values] = q[rr].values
        q = v[v[tr] == 3]; p3[q.i.values] = q[rr].values
    for e in range(6, NH):
        if HR[e] % 6 or not np.isnan(B[e]): continue
        h1 = p1[e - 5:e + 1]
        if not np.isnan(h1).any(): B[e], how[e] = float(h1.sum()), 7
        elif not np.isnan(p3[e - 3]) and not np.isnan(p3[e]): B[e], how[e] = float(p3[e - 3] + p3[e]), 8
    # pozitif kanıt: penceresinde > 0 yağış raporu olan saatler (kuru kuralları bunları ezmez)
    poz = np.zeros(NH, bool)
    for P in (p1, p3, p6, p12, p24): poz |= np.nan_to_num(P, nan=0.0) > 0
    for e in range(24, NH):
        if HR[e] != 6: continue
        bl = [e, e - 6, e - 12, e - 18]
        if not np.isnan(p24[e]):
            miss = [b for b in bl if np.isnan(B[b])]
            if len(miss) == 1: B[miss[0]] = max(p24[e] - np.nansum(B[bl]), 0.0); how[miss[0]] = 3
        elif msg[e] and k333[e] and not poz[e - 23:e + 1].any() and not poz[e + 1:e + 7].any():
            for b in bl:                                       # 06Z mesajı ve 333 var, 7-grup yok, çelişen rapor yok → 06–06 kuru
                if np.isnan(B[b]): B[b] = 0.0; how[b] = 4
    for e in range(6, NH):
        if HR[e] % 6 == 0 and np.isnan(B[e]) and kuruW[e] and not poz[e - 5:e + 1].any(): B[e] = 0.0; how[e] = 5
    for e in range(12, NH):
        if HR[e] in (6, 18) and not np.isnan(p12[e]) and np.isnan(B[e]) and np.isnan(B[e - 6]):
            B[e] = B[e - 6] = p12[e] / 2; how[e] = how[e - 6] = 6
    A = np.full(NH, np.nan, np.float32); dag = np.zeros(NH, np.int8)        # 0 eşit, 1 saatlik, 3 üç saatlik
    for e in range(6, NH):
        if HR[e] % 6: continue
        h1 = p1[e - 5:e + 1]; h3 = (p3[e - 3], p3[e])
        if np.isnan(B[e]): continue
        if not np.isnan(h1).any():                           # saat t raporu (t−1, t] → indeks t−1
            tot = float(h1.sum())
            A[e - 6:e] = h1 * (B[e] / tot) if tot > 0 else (0.0 if B[e] == 0 else B[e] / 6); dag[e] = 1
        elif not np.isnan(h3[0]) and not np.isnan(h3[1]):
            tot = h3[0] + h3[1]
            w = (h3[0] / tot, h3[1] / tot) if tot > 0 else (0.5, 0.5)
            A[e - 6:e - 3] = B[e] * w[0] / 3; A[e - 3:e] = B[e] * w[1] / 3; dag[e] = 3
        elif not np.isnan(B[e]):
            A[e - 6:e] = B[e] / 6
    sec = slice(TE0, TE1); ana = HR[sec] % 6 == 0
    cnt = {k: int(((how[sec] == k) & ana).sum()) for k in range(1, 9)}
    cnt["d1"] = int(((dag[sec] == 1) & ana).sum()); cnt["d3"] = int(((dag[sec] == 3) & ana).sum())
    cnt[0] = int((np.isnan(B[sec]) & ana).sum())
    # W1W2 doğrulaması: RRR'den kurulan bloklarda (how 1–2) W1W2 kuru/yağışlı ile karşılaştırma
    ver = [(B[e], kuruW[e], yagW[e]) for e in range(TE0, TE1) if HR[e] % 6 == 0 and how[e] in (1, 2)]
    return A, B, cnt, ver, msg

# ---------------- 4. YEREL ile karşılaştır ----------------
obsf = next(p for p in [OBS / "yerel_saatlik_qc.parquet", OBS / "mgm_saatlik_qc.parquet"] if p.exists())
Y = pd.read_parquet(obsf, columns=["no", "rr", "ts", "qc"])
# parametre bazlı QC (5 Ara): yerel-qc.py bayraklı değeri yalnız kendi sütununda NaN yapar; satırın tamamı atılmaz; yağışta YSABIT (yalnız bayrak) dışarıda
Y = Y[~Y.qc.fillna("").str.contains("YSABIT")]
Y["i"] = hi(pd.to_datetime(Y.ts)); Y = Y[(Y.i >= 0) & (Y.i < NH)]
YR = {}
for no, g in Y.groupby("no"):
    r = np.full(NH, np.nan, np.float32); k = g.rr.notna() & (g.rr >= 0) & (g.rr <= 120); r[g.i[k].values] = g.rr[k].values; YR[int(no)] = r
del Y
rows, CNT, VER, OUTA, MISS = [], {}, [], [], []
for no, g in S.groupby("no"):
    A, B, cnt, ver, msg = bloklar(g)
    for k, v in cnt.items(): CNT[k] = CNT.get(k, 0) + v
    VER += ver
    k = np.flatnonzero(~np.isnan(A))
    if len(k): OUTA.append(pd.DataFrame({"no": no, "ts": T0 + k.astype("timedelta64[h]"), "rr": A[k]}))
    yr = YR.get(int(no))
    if yr is None: continue
    for e in range(TE0 + 6, TE1, 6):                         # kurulamayan bloklarda YEREL
        if np.isnan(B[e]) and not np.isnan(yr[e - 6:e]).any(): MISS.append((no, float(yr[e - 6:e].sum()), bool(msg[e])))
    for pen, ofs, L in (("06-06", 6, 24), ("00-00", 0, 24), ("6sa", 0, 6)):
        for d0 in range(TE0 + ofs, TE1 - L + 1, L if L == 6 else 24):
            e = d0 + L
            if np.isnan(yr[d0:e]).sum() > (2 if L == 24 else 0): continue
            a = A[d0:e]
            rows.append((no, pen, d0, float(np.nansum(yr[d0:e])), float(a.sum()) if not np.isnan(a).any() else np.nan))
if OUTA: pd.concat(OUTA, ignore_index=True).to_parquet(OBS / "synop_yagis_saatlik.parquet", index=False)
KR = pd.DataFrame(rows, columns=["no", "pencere", "bas", "yerel_mm", "synop_mm"]); KR.to_csv(OUT / "synop_kalite_yagis.csv", index=False)
MS = pd.DataFrame(MISS, columns=["no", "yerel_mm", "mesaj_var"])

with open(OUT / "synop_ozet.txt", "w", encoding="utf-8") as fo:
    fo.write("Ogimet ham SYNOP (blok 17) → 6 saatlik yağış blokları ↔ YEREL, test yılı Kas 2025 – Eki 2026\n\n")
    te = S[(S.i >= TE0) & (S.i < TE1) & S.ana]
    fo.write(f"Günlük mesaj: ortanca {NGUN.median():.0f} · az mesajlı gün {len(EK)}" + (" (" + ", ".join(f"{d:%Y-%m-%d}" for d in EK.index[:15]) + ")" if len(EK) else "") + "\n")
    fo.write(f"Mesaj: {len(S):,} toplam · {S.no.nunique()} istasyon · YEREL ile ortak {len(set(S.no) & set(YR))}\n")
    fo.write(f"Test yılı ana saat mesajı: {len(te):,}\n")
    if len(te):
        g6 = te.rrr1.notna() | te.rrr3.notna()
        fo.write(f"   6RRRtR var %{100 * g6.mean():.1f} · iR dağılımı: " + ", ".join(f"{k}: %{100 * v:.1f}" for k, v in te.iR.astype(str).value_counts(normalize=True).head(6).items()) + "\n")
        fo.write(f"   RRR = 000 olan %{100 * ((te.rrr1 == 0) | (te.rrr3 == 0)).mean():.1f} · 7wwW1W2 var %{100 * te.w1.notna().mean():.1f} · "
                 f"ix dağılımı: " + ", ".join(f"{k}: %{100 * v:.1f}" for k, v in te.ix.astype(str).value_counts(normalize=True).head(6).items()) + "\n")
        t06 = te[te.ts.dt.hour == 6]
        fo.write(f"   06Z: 333 var %{100 * t06.k333.fillna(False).mean():.1f} · 7R24 var %{100 * t06.r24.notna().mean():.1f}\n")
    tb = sum(v for k, v in CNT.items() if isinstance(k, int)) or 1
    ad = {1: "doğrudan", 2: "çıkarma", 3: "R24'ten", 4: "06Z 7-grup yok → kuru", 5: "W1W2 kuru", 6: "12 sa bölme",
          7: "saatlik RRR toplamı", 8: "3 saatlik RRR toplamı", 0: "eksik"}
    fo.write("6 saatlik blok kaynağı: " + " · ".join(f"{ad[k]} %{100 * CNT.get(k, 0) / tb:.1f}" for k in (1, 2, 3, 4, 5, 6, 7, 8, 0)) + "\n")
    fo.write(f"Blok içi dağılım: saatlik RRR ile %{100 * CNT.get('d1', 0) / tb:.1f} · 3 saatlik ile %{100 * CNT.get('d3', 0) / tb:.1f} · kalanı eşit bölme\n")
    fo.write(f"Tüm istasyonlar kullanıldı: {S.no.nunique()} SYNOP istasyonu (YEREL ile karşılaştırılabilen {len(set(S.no) & set(YR))}); seri synop_yagis_saatlik.parquet\n")
    if VER:
        V = pd.DataFrame(VER, columns=["rr", "kuruW", "yagW"])
        fo.write(f"W1W2 doğrulaması (RRR'den kurulan {len(V):,} blok): W1W2 kuru dediğinde RRR > 0 %{100 * (V[V.kuruW].rr > 0).mean():.1f} · "
                 f"W1W2 yağışlı dediğinde RRR = 0 %{100 * (V[V.yagW].rr == 0).mean():.1f}\n")
    if len(MS):
        fo.write(f"Kurulamayan bloklar (YEREL tam): {len(MS):,} · mesaj var %{100 * MS.mesaj_var.mean():.0f} · "
                 f"YEREL ≥ 0,2 mm %{100 * (MS.yerel_mm >= 0.2).mean():.1f} · ortalama {MS.yerel_mm.mean():.2f} mm\n")
    fo.write("\n")
    for pen in ("06-06", "00-00", "6sa"):
        r = KR[KR.pencere == pen]; v = r.dropna(subset=["synop_mm"])
        if r.empty: continue
        tam = v.groupby("no").size().reindex(r.no.unique(), fill_value=0) / r.groupby("no").size()
        fo.write(f"[{pen}] {r.no.nunique()} istasyon, {len(r):,} pencere · tamlık %{100 * len(v) / len(r):.0f} "
                 f"(istasyon ortancası %{100 * tam.median():.0f}, ≥ %80 tam {int((tam >= 0.8).sum())})\n")
        if not len(v): continue
        yw, ow = v.yerel_mm >= 0.2, v.synop_mm >= 0.2; ww = v[yw | ow]; d = (ww.synop_mm - ww.yerel_mm).abs()
        gs = v.groupby("no")[["synop_mm", "yerel_mm"]].sum(); orn = gs.synop_mm / gs.yerel_mm.clip(lower=1e-9)
        fo.write(f"   toplam oranı {v.synop_mm.sum() / max(v.yerel_mm.sum(), 1e-9):.2f} (istasyon ortancası {orn.median():.2f}, %10–%90 {orn.quantile(.1):.2f}–{orn.quantile(.9):.2f}) · "
                 f"korelasyon {v.yerel_mm.corr(v.synop_mm):.2f}\n")
        fo.write(f"   yağışlı/kuru uyumu (≥ 0,2 mm): ikisi yağışlı {np.mean(yw & ow):.3f}, ikisi kuru {np.mean(~yw & ~ow):.3f}, "
                 f"yalnız YEREL {np.mean(yw & ~ow):.3f}, yalnız SYNOP {np.mean(~yw & ow):.3f}\n")
        fo.write(f"   yağışlı pencerelerde MAE {d.mean():.2f} mm · |fark| ≤ 1 mm %{100 * (d <= 1).mean():.0f}\n")
print((OUT / "synop_ozet.txt").read_text(encoding="utf-8"))
print("Çıktılar:", OUT)
