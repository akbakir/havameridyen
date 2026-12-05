"""YEREL kesilirse ne kalır? Açık kaynak gözlemlerin (SYNOP / METAR) kapsama, kalite ve EMOS'a etkisi (1 Ara 2026)

Kaynaklar
  GHCNh (NOAA): SYNOP + METAR saatlik; sıcaklık ve 6 / 12 / 24 saatlik yağış toplamları. İstasyon-yıl dosyaları indirilir:
                ml-data/obs/ghcnh/ham/GHCNh_<id>_<yıl>.(parquet|psv) → ml-data/obs/ghcnh.parquet
  METAR (IEM):  ml-data/obs/metar.parquet (iem-metar.py)
  Ogimet SYNOP: ml-data/obs/ogimet_synop.csv (06Z min, 18Z maks)
  YEREL:        ml-data/obs/(yerel|mgm)_saatlik_qc.parquet, yerel_gunluk.parquet — karşılaştırmanın doğru kabul edilen tarafı

Sorular
  1. Kapsama: 243 istasyondan kaçının aynı noktada (aynı WMO / ICAO, ya da ≤ 10 km ve |Δz| ≤ 100 m) açık kaynak gözlemi var?
  2. Kalite: aynı istasyon, aynı saat / gün — saatlik sıcaklık (GHCNh, METAR), günlük maks / min (Ogimet),
     24 saatlik yağış 06–06 UTC (GHCNh: 24 sa, yoksa 2 × 12 sa, yoksa 4 × 6 sa) ↔ YEREL. Rapor tamlığı da.
  3. Etki: sıcaklık EMOS'u (faz1.py'deki ridge EMOS, sapma düzeltmeli, aylık genişleyen pencere) hedef olarak
     (a) YEREL, (b) yalnız açık kaynak saatlik sıcaklıkla eğitilir; ikisi de YEREL'e karşı ölçülür (test Kas 2025 – Eki 2026).

Kullanım
  python scripts/ml/kontrol_acik_kaynak.py --indir     # yalnız GHCNh indirme + çözümleme (bir kez; birkaç dakika–saat)
  python scripts/ml/kontrol_acik_kaynak.py             # analiz (indirilmemişse önce indirir)
Çıktı: ml-data/acik_kaynak/ kapsama.csv, kalite_sicaklik.csv, kalite_yagis.csv, emos.csv, ozet.txt
"""
import sys, json, gzip, time, pathlib, ssl, urllib.request, io, warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
try:
    import truststore; truststore.inject_into_ssl(); SSL_CTX = None
except ImportError:
    try:
        import certifi; SSL_CTX = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        SSL_CTX = None
try:
    import pandas as pd
    import pyarrow  # noqa: F401
except ImportError as e:
    sys.exit(f"Eksik paket: {e.name}. Kurmak için:  python -m pip install pandas pyarrow")

ROOT = pathlib.Path(__file__).resolve().parents[2]
ML = ROOT / "ml-data"; OBS = ML / "obs"; GH = OBS / "ghcnh"; HAM = GH / "ham"; OUT = ML / "acik_kaynak"
for d in (HAM, OUT): d.mkdir(parents=True, exist_ok=True)
YEARS = [2024, 2025, 2026]
BASE = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly"
LIST_URLS = [f"{BASE}/doc/ghcnh-station-list.csv", f"{BASE}/doc/ghcnh-station-list.txt"]
FILE_URLS = [("parquet", BASE + "/access/by-year/{y}/parquet/GHCNh_{id}_{y}.parquet"),
             ("psv", BASE + "/access/by-year/{y}/psv/GHCNh_{id}_{y}.psv"),
             ("psv", BASE + "/access/by-year/{y}/GHCNh_{id}_{y}.psv"),
             ("psv", "https://noaa-ghcnh-pds.s3.amazonaws.com/psv/by-year/{y}/GHCNh_{id}_{y}.psv"),       # AWS yansısı
             ("parquet", "https://noaa-ghcnh-pds.s3.amazonaws.com/parquet/by-year/{y}/GHCNh_{id}_{y}.parquet")]
UA = "havameridyen-ml-veri/1.0"
stations = json.load(open(ROOT / "data/ml/stations.json", encoding="utf-8"))
if "--test" in sys.argv: stations = stations[:4]

def get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
        return r.read()

def hav(a, b, A, B):
    a, b, A, B = map(np.radians, (a, b, np.asarray(A, float), np.asarray(B, float)))
    return 6371 * 2 * np.arcsin(np.sqrt(np.sin((A - a) / 2) ** 2 + np.cos(a) * np.cos(A) * np.sin((B - b) / 2) ** 2))

# ---------------- 1. GHCNh istasyon listesi ve eşleme ----------------
def station_list():
    p = GH / "ghcnh-station-list.csv"
    if not p.exists():
        for u in LIST_URLS:
            try:
                p.write_bytes(get(u)); print("istasyon listesi:", u); break
            except Exception as e:
                print("  alınamadı:", u, "→", e)
        else:
            print("  Liste alınamadı; yalnız stations.json'daki ghcnh kimlikleri kullanılacak.")
            return pd.DataFrame(columns=["id", "lat", "lon", "elev", "wmo", "icao"])
    raw = p.read_text(encoding="utf-8", errors="replace").splitlines()
    rows = []
    for line in raw:
        parts = [x.strip() for x in (line.split(",") if "," in line else line.split())]
        if len(parts) < 4 or not parts[0][:2].isalpha(): continue
        try: lat, lon = float(parts[1]), float(parts[2])
        except ValueError: continue
        try: elev = float(parts[3])
        except ValueError: elev = np.nan
        wmo = next((x for x in parts[4:] if x.isdigit() and len(x) == 5), "")
        icao = next((x for x in parts[4:] if len(x) == 4 and x.isalpha() and x.isupper() and x.startswith("LT")), "")
        rows.append((parts[0], lat, lon, elev, wmo, icao))
    L = pd.DataFrame(rows, columns=["id", "lat", "lon", "elev", "wmo", "icao"])
    L = L[(L.lat.between(35.5, 42.5)) & (L.lon.between(25.5, 45.0)) & L.id.str.startswith("TU")].drop_duplicates("id")   # yalnız Türkiye
    return L

def match(L):
    out = []
    for s in stations:
        y = str(s.get("wmo") or s.get("yerel") or ""); icao = s.get("icao") or ""
        if s.get("ghcnh"):                                   # stations.json'da zaten eşlenmiş
            out.append((s["id"], y, s["ghcnh"], "kayitli", 0.0)); continue
        if L.empty: out.append((s["id"], y, "", "", np.nan)); continue
        c = L[L.wmo == y] if y else L.iloc[0:0]
        how = "wmo"
        if c.empty and icao: c, how = L[L.icao == icao], "icao"
        if c.empty:
            d = hav(s["lat"], s["lon"], L.lat.values, L.lon.values); k = int(np.argmin(d))
            ok = d[k] <= 10 and (np.isnan(L.elev.values[k]) or abs(L.elev.values[k] - (s.get("elev") or 0)) <= 100)
            c, how = (L.iloc[[k]], "yakin") if ok else (L.iloc[0:0], "")
        if c.empty: out.append((s["id"], y, "", "", np.nan)); continue
        r = c.iloc[0]
        out.append((s["id"], y, r["id"], how, float(hav(s["lat"], s["lon"], [r.lat], [r.lon])[0])))
    return pd.DataFrame(out, columns=["istasyon", "yerel", "ghcnh_id", "eslesme", "uzaklik_km"])

# ---------------- 2. indirme + çözümleme ----------------
PLEN = [1, 3, 6, 9, 12, 15, 18, 21, 24]                                   # GHCNh birikim süreleri (sa)
PCOL = {L: ("precipitation" if L == 1 else f"precipitation_{L}_hour") for L in PLEN}
KEEP = ["temperature"] + [PCOL[L] for L in PLEN]
GOOD_QC = {"", "0", "1", "4", "5", "9", "A", "C", "I", "M", "P", "R", "U"}

def read_one(path, fmt):
    if fmt == "parquet": df = pd.read_parquet(path)
    else: df = pd.read_csv(path, sep="|", low_memory=False, dtype=str)
    cols = {c.lower(): c for c in df.columns}
    need = ["year", "month", "day", "hour", "minute"]
    if all(n in cols for n in need):
        ts = pd.to_datetime(dict(year=df[cols["year"]].astype(int), month=df[cols["month"]].astype(int),
                                 day=df[cols["day"]].astype(int), hour=df[cols["hour"]].astype(int),
                                 minute=pd.to_numeric(df[cols["minute"]], errors="coerce").fillna(0).astype(int)))
    elif "date" in cols:
        ts = pd.to_datetime(df[cols["date"]], errors="coerce", utc=True).dt.tz_convert(None)
    else:
        print("  tanınmayan sütunlar:", list(df.columns)[:12]); return None
    o = pd.DataFrame({"ts": ts})
    for k in KEEP:
        if k not in cols: o[k] = np.nan; continue
        v = pd.to_numeric(df[cols[k]], errors="coerce")
        q = cols.get(f"{k}_quality_code")
        if q is not None:
            qq = df[q].fillna("").astype(str).str.strip().replace({"nan": "", "None": "", "<NA>": ""})
            v = v.where(qq.isin(GOOD_QC))
        if k.startswith("precipitation"):
            mc = cols.get(f"{k}_measurement_code")
            if mc is not None:                                  # iz (990 / 9999) işaretliyse → 0
                tr = df[mc].fillna("").astype(str).str.contains("trace|^T$|iz", case=False, regex=True)
                v = v.mask(tr, 0.0)
            v = v.mask(v < 0, 0.0)                              # bazı kaynaklar izi eksi kodlar
        o[k] = v.values
    return o

def download(M):
    ids = sorted(set(M.ghcnh_id) - {""})
    print(f"GHCNh: {len(ids)} istasyon × {len(YEARS)} yıl indirilecek (var olanlar atlanır)")
    fmt_ok = None; parts = []; n_ok = n_yok = 0
    if any(HAM.glob("GHCNh_*.parquet")): fmt_ok = FILE_URLS[0][1]          # önceki indirme çalışmış: kalıp doğru
    elif any(HAM.glob("GHCNh_*.psv")): fmt_ok = FILE_URLS[1][1]
    for i, gid in enumerate(ids):
        for y in YEARS:
            have = [p for p in HAM.glob(f"GHCNh_{gid}_{y}.*")]
            if not have:
                order = FILE_URLS if fmt_ok is None else [u for u in FILE_URLS if u[1] == fmt_ok] + [u for u in FILE_URLS if u[1] != fmt_ok]
                for fmt, tpl in order:
                    url = tpl.format(y=y, id=gid)
                    try:
                        b = get(url); ext = "parquet" if fmt == "parquet" else "psv"
                        (HAM / f"GHCNh_{gid}_{y}.{ext}").write_bytes(b); fmt_ok = tpl; have = [HAM / f"GHCNh_{gid}_{y}.{ext}"]
                        n_ok += 1; break
                    except Exception as e:
                        if fmt_ok is None and n_yok < 1: print("\n  denendi:", url, "→", e)
                        time.sleep(0.2)
                else:
                    n_yok += 1
                    if fmt_ok is None and n_yok >= 12:
                        sys.exit("\nİlk 12 istasyon-yılın hiçbiri indirilemedi; adres kalıbı yanlış olabilir. 'denendi' satırlarını Claude'a iletin.")
            for p in have:
                try:
                    d = read_one(p, "parquet" if p.suffix == ".parquet" else "psv")
                    if d is not None: d["ghcnh_id"] = gid; parts.append(d)
                except Exception as e:
                    print("  okunamadı:", p.name, e)
        print(f"\r  {i+1}/{len(ids)} {gid} · indirilen {n_ok} · bulunamayan {n_yok}   ", end="", flush=True)
    print()
    if not parts: sys.exit("Hiç GHCNh dosyası indirilemedi / okunamadı. Yukarıdaki 'denendi' satırlarını Claude'a iletin.")
    G = pd.concat(parts, ignore_index=True)
    G.to_parquet(OBS / "ghcnh.parquet", index=False)
    print(f"ghcnh.parquet: {len(G):,} satır, {G.ghcnh_id.nunique()} istasyon")
    return G

L = station_list()
M = match(L); M.to_csv(OUT / "kapsama.csv", index=False)
print(f"GHCNh Türkiye istasyonu: {len(L)} · eşleşen: {(M.ghcnh_id != '').sum()}/{len(M)}")
G = pd.read_parquet(OBS / "ghcnh.parquet") if (OBS / "ghcnh.parquet").exists() and "--indir" not in sys.argv else None
if G is not None and not all(c in G.columns for c in KEEP):
    print("ghcnh.parquet eski sütunlarla; ham dosyalardan yeniden kuruluyor (indirme yok)"); G = None
if G is None: G = download(M)
if "--indir" in sys.argv: sys.exit(0)

# ---------------- 3. YEREL ve diğer gözlemler (saat dizileri) ----------------
T0 = np.datetime64("2024-01-01T00:00"); NH = int((np.datetime64("2026-12-01T00:00") - T0) / np.timedelta64(1, "h"))
def hi(ts):
    t = pd.DatetimeIndex(ts); t = t.tz_convert(None) if t.tz is not None else t
    return ((t.values.astype("datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64)
obsf = next(p for p in [OBS / "yerel_saatlik_qc.parquet", OBS / "mgm_saatlik_qc.parquet"] if p.exists())
Y = pd.read_parquet(obsf, columns=["no", "t", "rr", "ts", "qc"])
# parametre bazlı QC (5 Ara): yerel-qc.py bayraklı değeri yalnız kendi sütununda NaN yapar; satırın tamamı atılmaz; yağışta YSABIT (yalnız bayrak) dışarıda
Y.loc[Y.qc.fillna("").str.contains("YSABIT"), "rr"] = np.nan
Y["i"] = hi(Y.ts); Y = Y[(Y.i >= 0) & (Y.i < NH)]
YT, YR = {}, {}
for no, g in Y.groupby("no"):
    a = np.full(NH, np.nan, np.float32); a[g.i.values] = g.t.values; YT[int(no)] = a
    r = np.full(NH, np.nan, np.float32); k = g.rr.notna() & (g.rr >= 0) & (g.rr <= 120); r[g.i[k].values] = g.rr[k].values; YR[int(no)] = r
del Y
# GHCNh: saat başı (±10 dk) sıcaklık; yağış toplamları bitiş saatine
G["ts"] = pd.to_datetime(G.ts); mm = G.ts.dt.minute
G["i"] = hi(G.ts.dt.round("h")); G = G[(G.i >= 0) & (G.i < NH)]
GT, GP = {}, {}                                     # GP[id][L] = L saatlik birikim, bitiş saatine
te = (G.i >= int((np.datetime64("2025-11-01") - T0) / np.timedelta64(1, "h"))) & (G.i < int((np.datetime64("2026-11-01") - T0) / np.timedelta64(1, "h")))
PDIAG = {L: G.loc[te & G[PCOL[L]].notna()].assign(h=lambda x: x.ts.dt.round("h").dt.hour).groupby("h").size() for L in PLEN}
for gid, g in G.groupby("ghcnh_id"):
    m_ = (mm.loc[g.index] <= 10) | (mm.loc[g.index] >= 50)
    gg = g[m_ & g.temperature.notna()]; a = np.full(NH, np.nan, np.float32); a[gg.i.values] = gg.temperature.values; GT[gid] = a
    GP[gid] = {}
    for L in PLEN:
        gg = g[g[PCOL[L]].notna()]
        if gg.empty: continue
        a = np.full(NH, np.nan, np.float32); a[gg.i.values] = gg[PCOL[L]].values; GP[gid][L] = a
# METAR (havalimanları; GHCNh'de sıcaklık yoksa yedek)
MT = {}
if (OBS / "metar.parquet").exists():
    me = pd.read_parquet(OBS / "metar.parquet", columns=["icao", "ts", "t"]); me = me[me.t.notna()]
    tt = pd.to_datetime(me.ts); me = me[(tt.dt.minute <= 10) | (tt.dt.minute >= 50)]
    me["i"] = hi(pd.to_datetime(me.ts).dt.round("h")); me = me[(me.i >= 0) & (me.i < NH)]
    for ic, g in me.groupby("icao"):
        a = np.full(NH, np.nan, np.float32); a[g.i.values] = g.t.values; MT[ic] = a

# ---------------- 4. kalite ----------------
TE0 = int((np.datetime64("2025-11-01T00:00") - T0) / np.timedelta64(1, "h"))
TE1 = int((np.datetime64("2026-11-01T00:00") - T0) / np.timedelta64(1, "h"))
rows_t, rows_r = [], []
OPR, NBT, MISS = {}, {}, []                                   # istasyon → açık kaynak saatlik yağış; blok kaynak sayacı
HR = (np.arange(NH) % 24)
def acik_saatlik(P, rapor=None):
    """SYNOP (Türkiye): 00Z 6 sa (18–00), 06Z 12 sa (18–06), 12Z 6 sa (06–12), 18Z 12 sa (06–18); 06Z 7-grup 24 sa (06–06).
    6 saatlik bloklar: 18–00 = R00; 00–06 = R06(12) − R00; 06–12 = R12; 12–18 = R18(12) − R12 (eksi → 0).
    rapor verilirse (o saatte sıcaklık raporu): yağış grubu yoksa o raporun süresi kuru sayılır (iR = 3 varsayımı).
    12 sa raporu 0 ise iki blok 0. Tek blok eksikse 24 sa (7-grup) − diğer üçü. Kalan 12 saatlik açık: 12'ye eşit bölünür.
    Her 6 saatlik blok 6 eşit saate bölünür (saat h = h:00–h:59, YEREL ile aynı). Dönüş: saatlik dizi, blok kaynak sayacı."""
    nan = np.full(NH, np.nan, np.float32)
    p6, p12, p24 = P.get(6, nan).copy(), P.get(12, nan).copy(), P.get(24, nan)
    if rapor is not None:                                   # raporlu ama grupsuz → 0
        syn = (HR % 6 == 0) & ~np.isnan(rapor)
        p6[syn & (HR % 12 == 0) & np.isnan(p6)] = 0.0
        p12[syn & (HR % 12 == 6) & np.isnan(p12)] = 0.0
        filled = syn & (((HR % 12 == 0) & np.isnan(P.get(6, nan))) | ((HR % 12 == 6) & np.isnan(P.get(12, nan))))
    B = np.full(NH, np.nan); how = np.zeros(NH, np.int8)    # B[e] = (e−6, e] bloğu; how: 1 doğrudan, 2 çıkarma, 3 24'ten, 4 12'den bölme, 5 grupsuz rapor → 0
    for e in range(6, NH):
        h = HR[e]
        if h % 6: continue
        if h in (0, 12):
            if not np.isnan(p6[e]): B[e], how[e] = p6[e], 1
        else:                                               # 06, 18: 12 saatlik rapor
            if not np.isnan(p12[e]) and p12[e] == 0: B[e] = 0; B[e - 6] = 0; how[e] = how[e - 6] = 1
            elif not np.isnan(p12[e]) and not np.isnan(B[e - 6]): B[e], how[e] = max(float(p12[e] - B[e - 6]), 0.0), 2
            elif not np.isnan(P.get(6, nan)[e]): B[e], how[e] = P[6][e], 1
    if rapor is not None: how[filled & (how == 1)] = 5
    for e in range(24, NH):                                 # 7-grup ile tek eksik blok
        if HR[e] != 6 or np.isnan(p24[e]): continue
        bl = [e, e - 6, e - 12, e - 18]; miss = [b for b in bl if np.isnan(B[b])]
        if len(miss) == 1: B[miss[0]] = max(float(p24[e] - np.nansum(B[bl])), 0.0); how[miss[0]] = 3
    for e in range(12, NH):                                 # 12 saatlik rapor var, iki blok da boş → 12'ye böl
        if HR[e] in (6, 18) and not np.isnan(p12[e]) and np.isnan(B[e]) and np.isnan(B[e - 6]):
            B[e] = B[e - 6] = float(p12[e]) / 2; how[e] = how[e - 6] = 4
    A = np.full(NH, np.nan, np.float32)
    for e in np.flatnonzero(~np.isnan(B)):
        if e >= 6: A[e - 6:e] = B[e] / 6
    cnt = {k: int((how[TE0:TE1] == k).sum()) for k in (1, 2, 3, 4, 5)}
    cnt[0] = int(sum(1 for e in range(TE0, TE1) if HR[e] % 6 == 0 and np.isnan(B[e])))
    return A, cnt
OPEN = {}                                           # istasyon → açık kaynak saatlik sıcaklık
for s, (_, m) in zip(stations, M.iterrows()):
    no = int(s["yerel"]) if s.get("yerel") else None
    yt = YT.get(no); a = GT.get(m.ghcnh_id) if m.ghcnh_id else None
    src = "ghcnh"
    if (a is None or np.isnan(a).all()) and s["id"] in MT: a, src = MT[s["id"]], "metar"
    if a is not None and not np.isnan(a).all(): OPEN[s["id"]] = a
    if yt is not None and a is not None:
        k = ~np.isnan(yt) & ~np.isnan(a); d = a[k] - yt[k]
        av = np.mean(~np.isnan(a[TE0:TE1]))
        rows_t.append((s["id"], src, m.eslesme, int(k.sum()), round(float(av), 3),
                       round(float(np.mean(np.abs(d))), 3) if k.any() else np.nan,
                       round(float(np.mean(d)), 3) if k.any() else np.nan,
                       round(float(np.mean(np.abs(d) <= 0.5)), 3) if k.any() else np.nan))
    # yağış: SYNOP 6RRRtR'den 6 saatlik bloklar → eşit bölünmüş saatlik seri (acik_saatlik) → pencereler
    yr = YR.get(no)
    if m.ghcnh_id not in GP: continue
    A0, _ = acik_saatlik(GP[m.ghcnh_id]); A1, NB = acik_saatlik(GP[m.ghcnh_id], GT.get(m.ghcnh_id)); OPR[s["id"]] = A1
    for k_, v_ in NB.items(): NBT[k_] = NBT.get(k_, 0) + v_
    if yr is None: continue
    for e in range(TE0 + 6, TE1, 6):                        # raporsuz bloklarda YEREL ne diyor?
        if np.isnan(A0[e - 6:e]).any() and not np.isnan(yr[e - 6:e]).any():
            MISS.append((s["id"], e, float(yr[e - 6:e].sum()), not np.isnan(A1[e - 6:e]).any()))
    for pen, ofs, L in (("06-06", 6, 24), ("00-00", 0, 24), ("6sa", 0, 6)):
        for d0 in range(TE0 + ofs, TE1 - L + 1, L if L == 6 else 24):
            e = d0 + L
            if np.isnan(yr[d0:e]).sum() > (2 if L == 24 else 0): continue
            yo = float(np.nansum(yr[d0:e]))
            a1 = A1[d0:e]; a = A0[d0:e]
            rows_r.append((s["id"], pen, d0, yo, float(a.sum()) if not np.isnan(a).any() else np.nan,
                           float(a1.sum()) if not np.isnan(a1).any() else np.nan))
KT = pd.DataFrame(rows_t, columns=["istasyon", "kaynak", "eslesme", "n_saat", "test_yili_doluluk", "mae", "sapma", "pay_05"])
KT.to_csv(OUT / "kalite_sicaklik.csv", index=False)
MS = pd.DataFrame(MISS, columns=["istasyon", "bitis", "yerel_mm", "rapor_var"]); MS.to_csv(OUT / "raporsuz_bloklar.csv", index=False)
KR = pd.DataFrame(rows_r, columns=["istasyon", "pencere", "bas", "yerel_mm", "acik_mm", "acik_kuru_mm"]); KR.to_csv(OUT / "kalite_yagis.csv", index=False)
# açık kaynak saatlik yağış serisi (eşit bölünmüş) — sonraki eğitimler için
_rows = []
for sid, A in OPR.items():
    k = np.flatnonzero(~np.isnan(A))
    if len(k): _rows.append(pd.DataFrame({"istasyon": sid, "ts": T0 + k.astype("timedelta64[h]"), "rr": A[k].astype(np.float32)}))
if _rows: pd.concat(_rows, ignore_index=True).to_parquet(OBS / "acik_yagis_saatlik.parquet", index=False)

# günlük maks / min: Ogimet ↔ YEREL günlük
ext = None
if (OBS / "ogimet_synop.csv").exists() and (OBS / "yerel_gunluk.parquet").exists():
    O = pd.read_csv(OBS / "ogimet_synop.csv", header=None, names=["no", "d", "hh", "t"], dtype={"d": str})
    O["date"] = pd.to_datetime(O.d); O = O.pivot_table(index=["no", "date"], columns="hh", values="t", aggfunc="first").reset_index()
    O = O.rename(columns={6: "omin", 18: "omax"})
    # yerel_gunluk.parquet Ogimet'le doldurulmuş olabilir → bağımsız karşılaştırma: YEREL saatlik maks (06–18) / min (18–06)
    O = O[O.no.isin(YT.keys())]; O["i"] = hi(O.date); O = O[(O.i >= 24) & (O.i + 18 < NH)]
    mx, mn = [], []
    for no_, i_, ox, on in O[["no", "i", "omax", "omin"]].itertuples(index=False):
        a = YT[int(no_)]
        if not np.isnan(ox) and np.isnan(a[i_ + 6:i_ + 19]).sum() <= 1: mx.append(ox - np.nanmax(a[i_ + 6:i_ + 19]))
        if not np.isnan(on) and np.isnan(a[i_ - 6:i_ + 7]).sum() <= 1: mn.append(on - np.nanmin(a[i_ - 6:i_ + 7]))
    ext = {"maks": pd.Series(mx), "min": pd.Series(mn)}

# ---------------- 5. EMOS etkisi (sıcaklık, ridge, genişleyen pencere) ----------------
MODELS = ["ecmwf_ifs", "gfs_seamless", "icon_seamless", "ukmo_seamless", "meteofrance_seamless",
          "gem_seamless", "jma_gsm", "ecmwf_aifs025_single"]
NL = 7; DT = pd.date_range("2024-01-01", periods=NH, freq="h"); HOUR = DT.hour.values; MONTH = DT.month.values - 1
HMON = (DT.year.values - 2024) * 12 + DT.month.values - 1; TEST_MONTHS = sorted(set(HMON[TE0:TE1].tolist()))
def load(model, sid):
    g = np.full((NL, NH), np.nan, np.float32); d = ML / "prev" / "sicaklik-ruzgar" / model / sid
    if not d.exists(): return g
    for f in sorted(d.glob("*.json.gz")):
        h = json.load(gzip.open(f))["hourly"]
        ix = ((np.array(h["time"], dtype="datetime64[m]") - T0) / np.timedelta64(1, "h")).astype(np.int64); ok = (ix >= 0) & (ix < NH)
        for n in range(NL):
            v = h.get("temperature_2m" if n == 0 else f"temperature_2m_previous_day{n}")
            if v is None: continue
            g[n, ix[ok]] = np.array([np.nan if x is None else x for x in v], np.float32)[ok]
    return g
def emos_pred(X, target, okT):
    """faz1.py ridge EMOS'u; hedef 'target' ile eğitilir. Dönüş: test yılı tahmini."""
    F = np.full(NH, np.nan)
    for mi in TEST_MONTHS:
        here = HMON == mi; past = okT & (HMON < mi)
        nh = np.array([np.sum(past & ~np.isnan(X[m])) for m in range(len(MODELS))])
        av = [m for m in range(len(MODELS)) if nh[m] >= 480]
        if len(av) < 3: continue
        Xc = X.copy()
        for m in av:
            k = past & ~np.isnan(X[m]); e = X[m, k] - target[k]
            bh = np.bincount(HOUR[k], e, 24) / (np.bincount(HOUR[k], minlength=24) + 20.0)
            r = e - bh[HOUR[k]]; hmk = HOUR[k] * 12 + MONTH[k]
            bhm = np.bincount(hmk, r, 288) / (np.bincount(hmk, minlength=288) + 20.0)
            Xc[m] = X[m] - bh[HOUR] - bhm[HOUR * 12 + MONTH]
        ae = sorted(av, key=lambda m: -nh[m])
        while len(ae) >= 3:
            full = ~np.isnan(Xc[ae]).any(0); ktr = past & full
            if ktr.sum() >= 1000: break
            ae = ae[:-1]
        if len(ae) < 3: continue
        A = np.c_[np.ones(ktr.sum()), Xc[ae][:, ktr].T]; lam = np.eye(A.shape[1]); lam[0, 0] = 0
        b = np.linalg.solve(A.T @ A + lam, A.T @ target[ktr]); kh = here & full
        F[kh] = np.c_[np.ones(kh.sum()), Xc[ae][:, kh].T] @ b
    return F
E = np.zeros((3, NL, 2)); EI = []
cov_ids = [s for s in stations if s["id"] in OPEN and s.get("yerel") and int(s["yerel"]) in YT]
if "--yagis" in sys.argv: cov_ids = []                       # yalnız gözlem karşılaştırması; EMOS atlanır
print(f"EMOS etkisi: açık kaynaklı {len(cov_ids)} istasyon")
t0 = time.time()
for si, s in enumerate(cov_ids):
    yt = YT[int(s["yerel"])].astype(float); op = OPEN[s["id"]].astype(float)
    P = np.stack([load(m, s["id"]) for m in MODELS]).astype(float)
    for n in range(NL):
        X = P[:, n]
        fy = emos_pred(X, yt, ~np.isnan(yt)); fo = emos_pred(X, op, ~np.isnan(op))
        c5 = np.sum(~np.isnan(X[:5]), 0); med = np.where(c5 >= 3, np.nanmedian(X[:5], 0), np.nan)
        te = np.zeros(NH, bool); te[TE0:TE1] = True
        k = te & ~np.isnan(yt) & ~np.isnan(fy) & ~np.isnan(fo) & ~np.isnan(med)
        for j, f in enumerate((med, fy, fo)): E[j, n] += [k.sum(), np.abs(f[k] - yt[k]).sum()]
        if k.any(): EI.append((s["id"], n, np.abs(fy[k] - yt[k]).mean(), np.abs(fo[k] - yt[k]).mean(), int(k.sum())))
    print(f"\r  {si+1}/{len(cov_ids)} {s['id']} · {(time.time()-t0)/60:.1f} dk", end="", flush=True)
print()
ER = pd.DataFrame({"oncu_gun": range(NL), "ortanca5_site": E[0, :, 1] / np.maximum(E[0, :, 0], 1),
                   "emos_yerel_hedef": E[1, :, 1] / np.maximum(E[1, :, 0], 1), "emos_acik_hedef": E[2, :, 1] / np.maximum(E[2, :, 0], 1)}).round(3)
if cov_ids: ER.to_csv(OUT / "emos.csv", index=False)          # --yagis: önceki EMOS çıktıları korunur
EI = pd.DataFrame(EI, columns=["istasyon", "oncu_gun", "mae_yerel_hedef", "mae_acik_hedef", "n"])
if cov_ids: EI.to_csv(OUT / "emos_istasyon.csv", index=False)
# kalite süzgeci: açık kaynak ↔ YEREL saatlik sıcaklık MAE ≤ 0,5 °C ve |sapma| ≤ 0,3 °C olan istasyonlar
TEMIZ = set(KT[(KT.mae <= 0.5) & (KT.sapma.abs() <= 0.3)].istasyon)
def ozet_emos(df):
    g = df.assign(a=df.mae_yerel_hedef * df.n, b=df.mae_acik_hedef * df.n).groupby("oncu_gun")[["a", "b", "n"]].sum()
    return pd.DataFrame({"emos_yerel_hedef": g.a / g.n, "emos_acik_hedef": g.b / g.n, "fark_%": 100 * (g.b / g.a - 1)}).round(3)
ER2 = ozet_emos(EI[EI.istasyon.isin(TEMIZ)])
if cov_ids: ER2.to_csv(OUT / "emos_temiz.csv")

# ---------------- 6. özet ----------------
with open(OUT / ("ozet_yagis.txt" if "--yagis" in sys.argv else "ozet.txt"), "w", encoding="utf-8") as fo:
    fo.write("YEREL kesilirse — açık kaynak (GHCNh SYNOP/METAR, IEM METAR, Ogimet) kapsama, kalite ve EMOS etkisi\n\n")
    fo.write(f"1. Kapsama: {len(M)} istasyondan {(M.ghcnh_id != '').sum()} istasyonun GHCNh karşılığı var "
             f"(kayıtlı {int((M.eslesme == 'kayitli').sum())}, WMO {int((M.eslesme == 'wmo').sum())}, ICAO {int((M.eslesme == 'icao').sum())}, ≤ 10 km {int((M.eslesme == 'yakin').sum())}); "
             f"açık kaynak saatlik sıcaklığı olan: {len(OPEN)}\n")
    if not KT.empty:
        good = KT[KT.test_yili_doluluk >= 0.5]
        fo.write(f"   Test yılında saatlerin ≥ %50'sinde sıcaklık raporu olan: {len(good)} istasyon "
                 f"(GHCNh {int((good.kaynak == 'ghcnh').sum())}, yalnız METAR {int((good.kaynak == 'metar').sum())})\n\n")
        fo.write("2a. Saatlik sıcaklık, açık kaynak ↔ YEREL (aynı saat):\n")
        fo.write(f"   istasyon {len(KT)} · ortanca doluluk (test yılı) %{100 * KT.test_yili_doluluk.median():.0f} · "
                 f"ortanca MAE {KT.mae.median():.2f} °C · ortanca sapma {KT.sapma.median():+.2f} °C · "
                 f"|fark| ≤ 0,5 °C oranı ortanca %{100 * KT.pay_05.median():.0f}\n")
        fo.write("   En kötü 10 istasyon (MAE):\n" + KT.sort_values("mae", ascending=False).head(10).to_string(index=False) + "\n\n")
    if ext:
        for k, d in ext.items():
            fo.write(f"2b. Günlük {k}, Ogimet ↔ YEREL saatlik {'maks (06–18 UTC)' if k == 'maks' else 'min (18–06 UTC)'}: {len(d)} gün · MAE {d.abs().mean():.2f} °C · sapma {d.mean():+.2f} · "
                     f"|fark| ≤ 0,5 °C %{100 * (d.abs() <= 0.5).mean():.0f}\n")
        fo.write("\n")
    if not KR.empty:
        fo.write("2c. Yağış, açık kaynak (SYNOP 6RRRtR → 6 saatlik bloklar, eşit bölünmüş saatlik) ↔ YEREL, test yılı\n")
        tb = sum(NBT.values()) or 1
        fo.write(f"   6 saatlik blok kaynağı: doğrudan %{100*NBT.get(1,0)/tb:.0f} · çıkarma %{100*NBT.get(2,0)/tb:.0f} · 7-gruptan %{100*NBT.get(3,0)/tb:.0f} · "
                 f"12 sa bölme %{100*NBT.get(4,0)/tb:.0f} · grup yok, rapor var → kuru %{100*NBT.get(5,0)/tb:.0f} · eksik %{100*NBT.get(0,0)/tb:.0f}\n")
        if len(MS):
            fo.write(f"   Grubu olmayan 6 saatlik bloklar (YEREL tam): {len(MS)} · istasyon o saatte rapor vermiş %{100 * MS.rapor_var.mean():.0f}\n")
            for lab, q in (("rapor var", MS[MS.rapor_var]), ("rapor yok", MS[~MS.rapor_var])):
                if len(q): fo.write(f"      {lab}: YEREL ≥ 0,2 mm %{100 * (q.yerel_mm >= 0.2).mean():.1f} · ≥ 1 mm %{100 * (q.yerel_mm >= 1).mean():.1f} · "
                                    f"ortalama {q.yerel_mm.mean():.2f} mm (YEREL'in tüm 6 sa blok ortalaması {KR[KR.pencere == '6sa'].yerel_mm.mean():.2f})\n")
        for (pen, esik), col in [((p_, 0.2), c_) for c_ in ("acik_mm", "acik_kuru_mm") for p_ in ("06-06", "00-00", "6sa")]:
            if pen == "06-06": fo.write("   — yalnız raporlar —\n" if col == "acik_mm" else "   — rapor var + yağış grubu yok = kuru (iR = 3 varsayımı) —\n")
            r = KR[KR.pencere == pen].drop(columns=[c for c in ("acik_mm", "acik_kuru_mm") if c != col]).rename(columns={col: "acik_mm"})
            v = r.dropna(subset=["acik_mm"])
            if r.empty: continue
            tam = v.groupby("istasyon").size() / r.groupby("istasyon").size()
            fo.write(f"   [{pen}] {r.istasyon.nunique()} istasyon, {len(r)} pencere · tamlık %{100 * len(v) / len(r):.0f} "
                     f"(istasyon ortancası %{100 * tam.median():.0f}, ≥ %80 tam {int((tam >= 0.8).sum())})\n")
            if not len(v): continue
            yw, ow = v.yerel_mm >= esik, v.acik_mm >= esik
            ww = v[yw | ow]; d = (ww.acik_mm - ww.yerel_mm).abs()
            gs = v.groupby("istasyon")[["acik_mm", "yerel_mm"]].sum(); orn = gs.acik_mm / gs.yerel_mm.clip(lower=1e-9)
            fo.write(f"      toplam oranı {v.acik_mm.sum() / max(v.yerel_mm.sum(), 1e-9):.2f} (istasyon ortancası {orn.median():.2f}, %10–%90 {orn.quantile(.1):.2f}–{orn.quantile(.9):.2f}) · "
                     f"korelasyon {v.yerel_mm.corr(v.acik_mm):.2f}\n")
            fo.write(f"      yağışlı/kuru uyumu (≥ {esik} mm): ikisi yağışlı {np.mean(yw & ow):.3f}, ikisi kuru {np.mean(~yw & ~ow):.3f}, "
                     f"yalnız YEREL {np.mean(yw & ~ow):.3f}, yalnız açık {np.mean(~yw & ow):.3f}\n")
            fo.write(f"      yağışlı pencerelerde MAE {d.mean():.2f} mm · |fark| ≤ 1 mm %{100 * (d <= 1).mean():.0f}\n")
        fo.write("\n")
    fo.write("2d. GHCNh yağış birikim süreleri, test yılı rapor sayısı (satır: süre sa, sütun: UTC saat):\n")
    fo.write(pd.DataFrame(PDIAG).T.fillna(0).astype(int).to_string() + "\n\n")
    if cov_ids: fo.write("3. Sıcaklık EMOS'u, YEREL'e karşı MAE (°C), açık kaynaklı istasyonlar:\n" + ER.to_string(index=False) + "\n")
    if cov_ids: fo.write(f"3b. Yalnız temiz eşleşen {len(TEMIZ & set(EI.istasyon))} istasyon (saatlik MAE ≤ 0,5 °C, |sapma| ≤ 0,3 °C):\n" + ER2.to_string() + "\n")
    if not EI.empty:
        e1 = EI[EI.oncu_gun == 1]; d = (e1.mae_acik_hedef - e1.mae_yerel_hedef) / e1.mae_yerel_hedef
        fo.write(f"   Öncü 1: açık kaynakla eğitmek istasyon başına MAE'yi ortanca %{100 * d.median():+.1f} değiştiriyor "
                 f"(%10–%90: %{100 * d.quantile(0.1):+.1f} … %{100 * d.quantile(0.9):+.1f})\n")
print((OUT / ("ozet_yagis.txt" if "--yagis" in sys.argv else "ozet.txt")).read_text(encoding="utf-8"))
print(f"Çıktılar: {OUT}")
