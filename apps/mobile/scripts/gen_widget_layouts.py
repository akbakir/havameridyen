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
    "rain": ("0D3F86", "2F7CC8"), "rain_n": ("1F3266", "1E4E92"),
    "snow": ("2459AE", "3F7CCC"), "snow_n": ("223A78", "2F5AA8"),
    "overcast": ("1F5590", "3F7FBC"), "overcast_n": ("203860", "2B5488"),
    "fog": ("1F6388", "3B84A6"), "fog_n": ("1F4058", "23647F"),
    "nodata": ("24507F", "3F74A8"),
}
# Tahmin bandının koyusu: gündüz, gün doğumu / batımı, gece, sis
BAND = {"day": "042654", "dusk": "181A5C", "night": "0A1C46", "fog": "04283C"}
# Bandın köşeleri ve koyuluğu: r sağ sütun · tr / br Günler ve saatler'in üst ve alt yarısı · b Büyük'ün altı
SHAPE = {"r": (0, 1, 0, 1, .60), "tr": (0, 1, 0, 0, .52), "br": (0, 0, 0, 1, .76), "b": (0, 0, 1, 1, .60)}
# Işıma: ikonun arkası (merkez x, y; yarıçap kısa kenarın yüzdesi). Rengi koddan (setColorFilter).
GLOW = {"kucuk": (.17, .36, 95), "ince": (.10, .50, 130), "satir": (.09, .52, 105), "gs": (.13, .40, 58), "buyuk": (.83, .16, 40)}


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


def text(id, size, color="text", bold=False, **a):
    st = {"textStyle": "bold"} if bold else {"fontFamily": MED}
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
    return tag("TextView", id="w_temp", size=s, color="@color/hm_w_text", fontFamily=MED, includeFontPadding="false", maxLines=1, text="—", **a)


def place(s, **a):
    return text("w_place", s, bold=True, text="@string/app_name", **a)


def day(i, ic, n=11.5, t=12.5, p=9.5):
    """Gün: ad, ikon, en düşük · en yüksek, mm, uyum çubuğu"""
    return col(text(f"w_d{i}_n", n, bold=True), img(f"w_d{i}_i", ic),
               row(text(f"w_d{i}_min", t, "min", True), text(f"w_d{i}_max", t, "max", True, ms=3)),
               text(f"w_d{i}_p", p, "rain"), bar(f"w_d{i}_bar", 26, mt=2), w=0, wt=1, gravity="center_horizontal")


def slot(i, ic, n=11.5, t=13, p=9.5):
    return col(text(f"w_h{i}_t", n, bold=True), img(f"w_h{i}_i", ic), text(f"w_h{i}_v", t, bold=True),
               text(f"w_h{i}_p", p, "rain"), w=0, wt=1, gravity="center_horizontal")


def pill(size, **a):
    """Gökyüzünün üstündeki en düşük / en yüksek: her zeminde okunsun diye koyu hap içinde"""
    return text("w_minmax", size, bold=True, bg="@drawable/hm_pill_day", ps=7, pe=7, pt=1, pb=2, **a)


def two(t):
    """Uzun durum ifadeleri iki satıra iner"""
    return t.replace('maxLines="1"', 'maxLines="2"')


def side(w, ic, t):
    """4×1'lerin sol gökyüzü sütunu"""
    return col(place(11.5, w=M), row(icon(ic, ms=-2), temp(t, ms=2)), two(text("w_cond", 9.5, w=M)), text("w_time", 9, mt=1),
               w=w, h=M, gravity="center_vertical", ps=12, pe=4)


def root(glow, note, *kids):
    body = tag("FrameLayout", (tag("ImageView", id="w_glow", w=M, h=M, importantForAccessibility="no", scaleType="fitXY",
                                   src=f"@drawable/hm_glow_{glow}", visibility="gone"),) + kids,
               id="w_root", w=M, h=M, bg="@drawable/wsky_nodata")
    return HDR + f"<!-- {note} -->\n" + body.replace("<FrameLayout", f"<FrameLayout {NS}", 1)


def band(id, s, *k, **a):
    return row(*k, id=id, bg=f"@drawable/hm_band_{s}_day", **a)


L = {}
L["kucuk"] = root("kucuk", "Küçük · 2×1: şimdiki saat", col(
    row(icon(32, ms=-3), temp(27, ms=2),
        col(place(12), text("w_time", 10, mt=1), w=0, wt=1, ms=4, gravity="end"), w=M),
    row(text("w_cond", 12, bold=True, w=0, wt=1), text("w_p", 10, "rain", ms=4), w=M, mt=2),
    row(col(pill(11), w=0, wt=1, ms=-3), img("w_dot", 6, src="@drawable/w_dot", visibility="gone"),
        text("w_agree", 9.5, ms=3), w=M, mt=2),
    w=M, h=M, gravity="center_vertical", ps=12, pe=12, pt=6, pb=6))
L["ince"] = root("ince", "İnce · 4×1: şimdi; sağda yer, saat, uyum çubuğu", row(
    icon(48), temp(36, ms=6),
    col(two(text("w_cond", 14, bold=True, w=M)), text("w_p", 11.5, "rain", w=M, mt=2, visibility="gone"),
        pill(13, mt=2, ms=-3), w=0, wt=1, ms=10),
    col(place(14, maxWidth=96), text("w_time", 11, mt=2), bar("w_bar", 30, mt=6, visibility="invisible"), ms=8, gravity="end"),
    w=M, h=M, ps=12, pe=16, pt=6, pb=6))
L["gun"] = root("satir", "Günler · 4×1: şimdi + 4 gün", row(
    side(84, 27, 23), band("w_band", "r", *[day(i, 26) for i in range(4)], w=0, h=M, wt=1, ps=4, pe=6), w=M, h=M))
L["saat"] = root("satir", "Sonraki saatler · 4×1: şimdi + beş 3 saatlik dilim", row(
    side(84, 27, 23), band("w_band", "r", *[slot(i, 28) for i in range(5)], w=0, h=M, wt=1, ps=4, pe=6), w=M, h=M))
L["birlesik"] = root("gs", "Günler ve saatler · 4×2: solda şimdi, sağda günler (üst) ve saatler (alt)", row(
    col(place(14, w=M), icon(50, ms=-4, mt=2), temp(34), two(text("w_cond", 11.5, bold=True, w=M, mt=2)),
        text("w_time", 10.5, mt=2), w=92, h=M, gravity="center_vertical", ps=13, pe=4),
    col(band("w_band", "tr", *[day(i, 27) for i in range(4)], w=M, h=0, wt=1, ps=4, pe=6),
        band("w_band2", "br", *[slot(i, 26) for i in range(5)], w=M, h=0, wt=1, ps=4, pe=6), w=0, h=M, wt=1), w=M, h=M))


def dayrow(i):
    return row(text(f"w_d{i}_n", 14, bold=True, w=56), img(f"w_d{i}_i", 28), text(f"w_d{i}_p", 11.5, "rain", w=0, wt=1, ms=12),
               text(f"w_d{i}_min", 14, "min", True, w=32, gravity="end"), bar(f"w_d{i}_bar", 34, ms=9, me=9),
               text(f"w_d{i}_max", 14, "max", True, w=32), w=M, h=0, wt=1)


L["buyuk"] = root("buyuk", "Büyük · 4×4: şimdi, sonraki 18 saat ve 5 gün", col(
    row(col(row(place(16, maxWidth=150), text("w_time", 12, ms=6)),
            row(temp(50), col(two(text("w_cond", 15, bold=True, w=M)), pill(13, mt=2, ms=-3), text("w_p", 11.5, mt=2), w=0, wt=1, ms=12), w=M),
            w=0, wt=1), icon(84, ms=4), w=M, ps=18, pe=14, pt=10, pb=8),
    col(row(*[slot(i, 30, 12, 14.5, 10) for i in range(6)], w=M, gravity="top"),
        tag("ImageView", id="w_line", w=M, h=1, mt=5, ms=10, me=10, importantForAccessibility="no", bg="@color/hm_w_line"),
        col(*[dayrow(i) for i in range(5)], w=M, h=0, wt=1, ps=10, pe=10, pt=3),
        id="w_band", bg="@drawable/hm_band_b_day", w=M, h=0, wt=1, ps=8, pe=8, pt=8, pb=9), w=M, h=M))
for n, x in L.items():
    write(f"layout/hm_widget_{n}.xml", x)
print(len(L), "düzen,", len(SKY), "gökyüzü,", len(GLOW), "ışıma,", len(SHAPE) * len(BAND), "bant")
