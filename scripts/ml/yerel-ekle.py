#!/usr/bin/env python3
"""YEREL saatlik veriye yeni istasyon ekler (4 Ara 2026).

Girdi : YEREL saatlik metin dosyası (yerel-to-parquet.py ile aynı biçim, başlıksız, ';' ayraçlı):
        ISTAD;ISTNO;YIL;AY;GUN;SAAT;SICAKLIK;NEM;ORT_RUZGAR_YON_DER;RUZGAR_HIZI;MAKSIMUM_RUZGAR_YONU_DER;
        MAKSIMUM_RUZGAR_HIZI;AKTUEL_BASINC;YAGIS;TOPLAM_KAR;TAZE_KAR_KALINLIGI;YATAY_GORUS   (saatler UTC)
        .zip de verilebilir (içindeki ilk .csv/.txt okunur). Kodlama utf-8 ya da cp1254.
Yapılanlar:
  1. mgm_saatlik.parquet ve mgm_saatlik_qc.parquet yedeklenir (…_yedek_YYYYMMDD_HHMM.parquet).
  2. Yeni satırlar yerel-to-parquet.py ile aynı dönüşümle (ts UTC, ts_model = ts + 1 sa, float32) mgm_saatlik.parquet'e eklenir.
     Aynı (no, ts) zaten varsa mevcut satır korunur, yenisi atlanır (sayısı yazılır).
  3. yerel-qc.py tüm veri üzerinde yeniden çalıştırılır → mgm_saatlik_qc.parquet (+ _rapor.csv).
     Not: TSIVRI (tek saatlik sıcaklık sivrisi) komşu kontrolü stations.json + stations_gozlem.json konumlarıyla yapılır;
     konumu olmayan istasyonlarda aday sivri doğrudan bayraklanır (temkinli taraf).
Kullanım:
  python scripts/ml/yerel-ekle.py C:\\Users\\akbak\\Downloads\\yerek_saatlik_ek32.zip
"""
import sys, io, zipfile, shutil, subprocess, datetime, pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
OBS = ROOT / "ml-data" / "obs"
HAM, QC = OBS / "mgm_saatlik.parquet", OBS / "mgm_saatlik_qc.parquet"
COLS = ["ad", "no", "yil", "ay", "gun", "saat", "t", "rh", "dd", "ff", "gdd", "gff", "p", "rr", "kar", "taze", "vis"]
VALS = ["t", "rh", "dd", "ff", "gdd", "gff", "p", "rr", "kar", "taze", "vis"]

if len(sys.argv) < 2: sys.exit(__doc__)
src = pathlib.Path(sys.argv[1])
raw = src.read_bytes()
if src.suffix.lower() == ".zip":
    z = zipfile.ZipFile(io.BytesIO(raw))
    ad = next(n for n in z.namelist() if n.lower().endswith((".csv", ".txt")))
    print("zip içinden:", ad); raw = z.read(ad)
try: txt = raw.decode("utf-8")
except UnicodeDecodeError: txt = raw.decode("cp1254")

df = pd.read_csv(io.StringIO(txt), sep=";", header=None, names=COLS, dtype={"no": "int32"}, low_memory=False)
df["ts"] = pd.to_datetime(dict(year=df.yil, month=df.ay, day=df.gun, hour=df.saat), utc=True)
df = df.drop(columns=["yil", "ay", "gun", "saat"])
df = df[df[VALS].notna().any(axis=1)]
df["ts_model"] = df["ts"] + pd.Timedelta(hours=1)
for c in VALS: df[c] = df[c].astype("float32")
print(f"Yeni dosya: {len(df):,} satır · {df.no.nunique()} istasyon · {df.ts.min()} – {df.ts.max()}")
print("  istasyonlar:", ", ".join(str(x) for x in sorted(df.no.unique())))

eski = pd.read_parquet(HAM)
print(f"Mevcut mgm_saatlik.parquet: {len(eski):,} satır · {eski.no.nunique()} istasyon")
ortak = set(df.no) & set(eski.no)
if ortak: print(f"  Uyarı: {len(ortak)} istasyon zaten var ({', '.join(map(str, sorted(ortak)))}); yalnız eksik saatleri eklenecek")
anahtar = pd.MultiIndex.from_frame(eski[["no", "ts"]])
yeni = df[~pd.MultiIndex.from_frame(df[["no", "ts"]]).isin(anahtar)]
print(f"  eklenecek {len(yeni):,} satır (atlanan, zaten var: {len(df) - len(yeni):,})")
if not len(yeni): sys.exit("Eklenecek satır yok.")

for c in eski.columns:                                       # sütun düzeni ve türleri mevcut dosyayla aynı olsun
    if c not in yeni.columns: yeni[c] = pd.NA
yeni = yeni[eski.columns].astype(eski.dtypes.to_dict(), errors="ignore")

damga = datetime.datetime.now().strftime("%Y%m%d_%H%M")
for f in (HAM, QC):
    if f.exists():
        y = f.with_name(f"{f.stem}_yedek_{damga}.parquet"); shutil.copy2(f, y); print("yedek:", y.name)

birlesik = pd.concat([eski, yeni], ignore_index=True).sort_values(["no", "ts"]).reset_index(drop=True)
birlesik.to_parquet(HAM, index=False)
print(f"mgm_saatlik.parquet: {len(birlesik):,} satır · {birlesik.no.nunique()} istasyon")

qc = ROOT / "scripts" / "ml" / "yerel-qc.py"
print("Kalite kontrolü yeniden çalışıyor (birkaç dakika)…")
r = subprocess.run([sys.executable, str(qc), str(HAM), str(OBS / "mgm_saatlik_qc")])
if r.returncode: sys.exit(f"yerel-qc.py hata verdi (kod {r.returncode}); yedekler duruyor: …_yedek_{damga}.parquet")
q = pd.read_parquet(QC, columns=["no", "qc"])
s = q[q.no.isin(df.no.unique())]
print(f"Yeni istasyonlarda bayraklı satır: {int((s.qc != '').sum()):,} / {len(s):,} (%{100 * (s.qc != '').mean():.2f})")
print("Tamam. Geri almak için yedek dosyaları eski adlarıyla geri kopyalayın.")
