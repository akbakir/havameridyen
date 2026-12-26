# Android widget düzenleri ve zeminleri (25 Ara 2026, "A · Canlı gökyüzü": iPhone araç takımlarıyla aynı dil).
# Üretir: res/layout/hm_widget_*.xml, res/drawable/{wsky_*,hm_glow_*,hm_band_*}.xml. Renkler HmViews.swift HmSky tablosuyla
# aynı. Çalıştırma (apps/mobile klasöründen): python3 scripts/gen_widget_layouts.py android/app/src/main/res
# Hava ikonları ayrı: scripts/gen_widget_icons.mjs. Metin boyları dp: telefonun yazı büyüklüğü taşırmasın.
import os
import sys

OUT = sys.argv[1]
NS = 'xmlns:android="http://schemas.android.com/apk/res/android"'
HDR = '<?xml version="1.0" encoding="utf-8"?>\n<!-- havameridyen: üretildi (scripts/gen_widget_layouts.py). Elle düzenlemeyin. -->\n'

SKY = {
    "day_clear": ("0A5CB8", "2A8FE0"), "day_cloud": ("1D60AE", "3A80C6"),
    "dawn_clear": ("2A7BD0", "4F8BD2", "8088CC"), "dawn_cloud": ("2A6FBE", "4A7FC4", "747FC0"),
    "dusk_clear": ("2F62BD", "5B78C8", "9480C4"), "dusk_cloud": ("2C58A8", "5068B4", "7C72B4"),
    "night_clear": ("1F2E6E", "2450AE"), "night_cloud": ("1F326C", "2A56A6"),
    "rain": ("16529E", "3C8AD4"), "rain_n": ("1F3266", "1E4E92"),
    "snow": ("2459AE", "3F7CCC"), "snow_n": ("223A78", "2F5AA8"),
    "overcast": ("1F5590", "3F7FBC"), "overcast_n": ("203860", "2B5488"),
    "fog": ("1F6388", "3B84A6"), "fog_n": ("1F4058", "23647F"),
    "nodata": ("24507F", "3F74A8"),
}
# Tahmin bandının koyusu: gündüz, gün doğumu / batımı, gece, sis
BAND = {"day": "042654", "rain": "053066", "dusk": "181A5C", "night": "0A1C46", "fog": "04283C"}
# Bandın köşeleri ve koyuluğu: r sağ sütun · tr / br Günler ve saatler'in üst ve alt yarısı · b Büyük'ün altı
SHAPE = {"r": (0, 1, 0, 1, .60), "tr": (0, 1, 0, 0, .52), "br": (0, 0, 0, 1, .76), "b": (0, 0, 1, 1, .60)}
# Işıma: ikonun arkası (merkez x, y; yarıçap kısa kenarın yüzdesi). Rengi koddan (setColorFilter).
GLOW = {"kucuk": (.17, .42, 95), "satir": (.09, .52, 105), "gs": (.13, .40, 58), "buyuk": (.83, .16, 40)}


def write(rel, text):
    with open(os.path.join(OUT, rel), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


R = "@dimen/hm_widget_radius"
for n, c in SKY.items():
    mid = f'\n        android:centerColor="#{c[1]}"' if len(c) == 3 else ""
    write(f"drawable/wsky_{n}.xml", HDR + f'<shape {NS}\n    android:shape="rectangle">\n    <corners android:radius="{R}" />\n'
          f'    <gradient\n        android:angle="270"\n        android:startColor="#{c[0]}"{mid}\n'
          f'        android:endColor="#{c[-1]}"\n        android:type="linear" />\n</shape>\n')
for n, (x, y, r) in GLOW.items():
    write(f"drawable/hm_glow_{n}.xml", HDR + f'<shape {NS}\n    android:shape="rectangle">\n    <corners android:radius="{R}" />\n'
          f'    <gradient\n        android:centerX="{x}"\n        android:centerY="{y}"\n        android:endColor="#00FFFFFF"\n'
          f'        android:gradientRadius="{r}%"\n        android:startColor="#B3FFFFFF"\n        android:type="radial" />\n</shape>\n')
for s, (tl, tr, bl, br, a) in SHAPE.items():
    for n, c in BAND.items():
        cor = "".join(f'\n        android:{k}Radius="{R if v else "0dp"}"' for k, v in
                      (("bottomLeft", bl), ("bottomRight", br), ("topLeft", tl), ("topRight", tr)))
        write(f"drawable/hm_band_{s}_{n}.xml", HDR + f'<shape {NS}\n    android:shape="rectangle">\n    <corners{cor} />\n'
              f'    <solid android:color="#{round(a * 255):02X}{c}" />\n</shape>\n')
for n, c in BAND.items():
    write(f"drawable/hm_pill_{n}.xml", HDR + f'<shape {NS}\n    android:shape="rectangle">\n    <corners android:radius="12dp" />\n'
          f'    <solid android:color="#4D{c}" />\n</shape>\n')


# --- düzenler ---
def dim(v):
    return v if isinstance(v, str) else f"{v}dp"


def tag(name, kids=(), **a):
    al = {"w": "layout_width", "h": "layout_height", "wt": "layout_weight", "ms": "layout_marginStart", "me": "layout_marginEnd",
          "mt": "layout_marginTop", "mb": "layout_marginBottom", "lg": "layout_gravity", "ps": "paddingStart", "pe": "paddingEnd",
          "pt": "paddingTop", "pb": "paddingBottom", "bg": "background", "size": "textSize", "color": "textColor"}
    out = []
    if "id" in a:
        out.append(("id", "@+id/" + a.pop("id")))
    a.setdefault("w", "wrap_content")
    a.setdefault("h", "wrap_content")
    for k, v in a.items():
        out.append((al.get(k, k), str(v) if k in ("wt", "maxLines") else dim(v)))
    s = f"<{name}" + "".join(f'\n    android:{k}="{v}"' for k, v in out)
    if not kids:
        return s + " />\n"
    body = "".join("    " + ln + "\n" if ln else "\n" for k in kids for ln in k.rstrip("\n").split("\n"))
    return s + ">\n\n" + body + f"</{name}>\n"


M = "match_parent"
MED = "sans-serif-medium"


def text(id, size, color="text", bold=False, med=False, **a):
    """Kalınlık (26 Ara 2026): yalnız saatlik ve en düşük / en yüksek sıcaklıklar kalın; yer ve gün adları orta; kalanı normal"""
    st = {"textStyle": "bold"} if bold else {"fontFamily": MED if med else "sans-serif"}
    return tag("TextView", id=id, size=size, color=f"@color/hm_w_{color}", ellipsize="end", includeFontPadding="false", maxLines=1, **st, **a)


def img(id, s, **a):
    a = {"importantForAccessibility": "no", "scaleType": "fitCenter", **a}
    return tag("ImageView", id=id, w=s, h=s, **a)


def row(*k, **a):
    return tag("LinearLayout", k, orientation="horizontal", **{"gravity": "center_vertical", **a})


def col(*k, **a):
    return tag("LinearLayout", k, orientation="vertical", **a)


def bar(id, w, **a):
    return tag("ImageView", id=id, w=w, h=2, importantForAccessibility="no", scaleType="fitXY", src="@drawable/w_bar", **a)


CLOUD = {"src": "@drawable/wx_cloud"}


def icon(s, **a):
    return img("w_icon", s, **CLOUD, **a)


def temp(s, **a):
    return tag("TextView", id="w_temp", size=s, color="@color/hm_w_text", fontFamily="sans-serif", includeFontPadding="false", maxLines=1, text="—", **a)


def place(s, **a):
    return text("w_place", s, med=True, text="@string/app_name", **a)


def fit(s, h, **a):
    """Dar yerdeki yer adı: sığmazsa 8 dp'ye kadar kendiliğinden küçülür (Android 8+), sonra kısalır"""
    return place(s, w=M, h=h, autoSizeTextType="uniform", autoSizeMinTextSize="8dp", autoSizeMaxTextSize=f"{s}dp",
                 autoSizeStepGranularity="0.5dp", **a)


def day(i, ic, n=11, t=12, p=9):
    """Gün: ad, ikon, en düşük · en yüksek, mm, uyum çubuğu"""
    return col(text(f"w_d{i}_n", n, med=True), img(f"w_d{i}_i", ic),
               row(text(f"w_d{i}_min", t, "min", True), text(f"w_d{i}_max", t, "max", True, ms=3)),
               text(f"w_d{i}_p", p, "rain"), bar(f"w_d{i}_bar", 26, mt=2), w=0, wt=1, gravity="center_horizontal")


def slot(i, ic, n=11, t=12.5, p=8.5):
    return col(text(f"w_h{i}_t", n), img(f"w_h{i}_i", ic), text(f"w_h{i}_v", t, bold=True),
               text(f"w_h{i}_p", p, "rain"), w=0, wt=1, gravity="center_horizontal")


def pill(size, **a):
    """Gökyüzünün üstündeki en düşük / en yüksek: her zeminde okunsun diye koyu hap içinde"""
    return text("w_minmax", size, bold=True, bg="@drawable/hm_pill_day", ps=7, pe=7, pt=1, pb=2, **a)


def two(t):
    """Uzun durum ifadeleri iki satıra iner"""
    return t.replace('maxLines="1"', 'maxLines="2"')


def side(w, ic, t):
    """4×1'lerin sol gökyüzü sütunu"""
    return col(fit(11, 14), row(icon(ic, ms=-2), temp(t, ms=2)), two(text("w_cond", 9.5, w=M)), text("w_time", 9, mt=1),
               w=w, h=M, gravity="center_vertical", ps=12, pe=4)


def root(glow, note, *kids):
    body = tag("FrameLayout", (tag("ImageView", id="w_glow", w=M, h=M, importantForAccessibility="no", scaleType="fitXY",
                                   src=f"@drawable/hm_glow_{glow}", visibility="gone"),) + kids,
               id="w_root", w=M, h=M, bg="@drawable/wsky_nodata")
    return HDR + f"<!-- {note} -->\n" + body.replace("<FrameLayout", f"<FrameLayout {NS}", 1)


def band(id, s, *k, **a):
    return row(*k, id=id, bg=f"@drawable/hm_band_{s}_day", **a)


L = {}
L["kucuk"] = root("kucuk", "Küçük · 2×1: üstte yer ve saat, ikon ve sıcaklık, durum, en düşük / en yüksek ve bugünün yağışı", col(
    row(fit(11.5, 14).replace('layout_width="match_parent"', 'layout_width="0dp"\n    android:layout_weight="1"'), text("w_time", 10, ms=4), w=M),
    row(icon(27, ms=-2), temp(25, w=0, wt=1, gravity="end"), w=M),
    text("w_cond", 11.5, w=M, h=15, autoSizeTextType="uniform", autoSizeMinTextSize="8dp", autoSizeMaxTextSize="11.5dp",
         autoSizeStepGranularity="0.5dp"),
    row(col(pill(10.5), w=0, wt=1), text("w_p", 9.5, "rain", ms=4), w=M, mt=2),
    w=M, h=M, gravity="center_vertical", ps=12, pe=12, pt=4, pb=4))
L["gun"] = root("satir", "Günler · 4×1: şimdi + 4 gün", row(
    side(84, 27, 23), band("w_band", "r", *[day(i, 26) for i in range(4)], w=0, h=M, wt=1, ps=4, pe=6), w=M, h=M))
L["saat"] = root("satir", "Sonraki saatler · 4×1: şimdi + beş 3 saatlik dilim", row(
    side(84, 27, 23), band("w_band", "r", *[slot(i, 28) for i in range(5)], w=0, h=M, wt=1, ps=4, pe=6), w=M, h=M))
L["birlesik"] = root("gs", "Günler ve saatler · 4×2: solda şimdi, sağda günler (üst) ve saatler (alt)", row(
    col(fit(13, 17), icon(50, ms=-4, mt=2), temp(34), two(text("w_cond", 11, w=M, mt=2)),
        text("w_time", 10.5, mt=2), w=92, h=M, gravity="center_vertical", ps=13, pe=4),
    col(band("w_band", "tr", *[day(i, 27) for i in range(4)], w=M, h=0, wt=1, ps=4, pe=6),
        band("w_band2", "br", *[slot(i, 26) for i in range(5)], w=M, h=0, wt=1, ps=4, pe=6), w=0, h=M, wt=1), w=M, h=M))


def dayrow(i):
    return row(text(f"w_d{i}_n", 13.5, med=True, w=50), img(f"w_d{i}_i", 25).replace('layout_height="25dp"', 'layout_height="match_parent"'), text(f"w_d{i}_p", 11, "rain", w=0, wt=1, ms=8),
               text(f"w_d{i}_min", 13.5, "min", True, w=30, gravity="end"), bar(f"w_d{i}_bar", 26, ms=7, me=7),
               text(f"w_d{i}_max", 13.5, "max", True, w=30), w=M, h=0, wt=1)


L["buyuk"] = root("buyuk", "Büyük · 4×3: şimdi, sonraki 18 saat ve 5 gün", col(
    row(col(row(place(15, maxWidth=150), text("w_time", 12, ms=6)),
            row(temp(48), col(two(text("w_cond", 14, w=M)), pill(12.5, mt=2), text("w_p", 11, mt=2), w=0, wt=1, ms=9), w=M),
            w=0, wt=1), icon(70, ms=2), w=M, ps=17, pe=10, pt=7, pb=6),
    col(row(*[slot(i, 28, 11, 13.5, 9) for i in range(6)], w=M, gravity="top"),
        tag("ImageView", id="w_line", w=M, h=1, mt=3, ms=10, me=10, importantForAccessibility="no", bg="@color/hm_w_line"),
        col(*[dayrow(i) for i in range(5)], w=M, h=0, wt=1, ps=10, pe=10, pt=2),
        id="w_band", bg="@drawable/hm_band_b_day", w=M, h=0, wt=1, ps=8, pe=8, pt=7, pb=7), w=M, h=M))
for n, x in L.items():
    write(f"layout/hm_widget_{n}.xml", x)
print(len(L), "düzen,", len(SKY), "gökyüzü,", len(GLOW), "ışıma,", len(SHAPE) * len(BAND), "bant")
