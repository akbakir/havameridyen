# havameridyen iOS ikon ve açılış görselleri (14 Ara 2026): Android vektörlerinden (gen_icons.py çıktısı) üretilir,
# böylece iki platformda tasarım aynı kalır. apps/mobile klasöründen: python3 scripts/gen_ios_assets.py
# Gerekli: rsvg-convert (librsvg) ve Pillow. Üretilenler: ios/App/App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png
# (1024×1024, saydamsız; iOS köşeleri kendisi yuvarlar) ve Splash.imageset/splash-2732x2732*.png (3 kopya).
import re, subprocess, os, io
from PIL import Image

RES = "android/app/src/main/res"
XC = "ios/App/App/Assets.xcassets"
TEAL, BG = "#168BA0", "#EEF1EC"

def paths(rel):
    x = open(os.path.join(RES, rel), encoding="utf-8").read()
    return re.findall(r'android:fillColor="([^"]+)"\s+android:pathData="([^"]+)"', x)

def svg(view, body, w, h):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{view}">{body}</svg>'

def raster(s):
    png = subprocess.run(["rsvg-convert"], input=s.encode(), capture_output=True, check=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")

def P(lst):
    return "".join(f'<path fill="{c}" d="{d}"/>' for c, d in lst)

# Uygulama ikonu: 108 birimlik tuvalin ortadaki 84 birimi (Android eski ikonu 72 kullanır; iOS köşe yuvarlaması
# güneşi ve ok ucunu kesmesin diye biraz daha boşluk), turkuaz zemin
fg = paths("drawable/ic_launcher_foreground.xml")
icon = raster(svg("12 12 84 84", f'<rect x="0" y="0" width="108" height="108" fill="{TEAL}"/>' + P(fg), 1024, 1024))
icon = Image.alpha_composite(Image.new("RGBA", icon.size, TEAL), icon).convert("RGB")
icon.save(f"{XC}/AppIcon.appiconset/AppIcon-512@2x.png")

# Açılış: açık zemin, ortada turkuaz kare + glif (splash_icon), altında "havameridyen" yazısı (splash_brand)
N = 2732
tile = raster(svg("25 25 58 58", P(paths("drawable/splash_icon.xml")), 560, 560))      # yalnız kare (58 birim)
brand = raster(svg("0 0 200 80", P(paths("drawable/splash_brand.xml")), 700, 280))
can = Image.new("RGBA", (N, N), BG)
can.alpha_composite(tile, ((N - 560) // 2, (N - 560) // 2 - 120))
can.alpha_composite(brand, ((N - 700) // 2, (N + 560) // 2 - 120 + 20))
can = can.convert("RGB")
for f in ["splash-2732x2732.png", "splash-2732x2732-1.png", "splash-2732x2732-2.png"]:
    can.save(f"{XC}/Splash.imageset/{f}")
print("ikon ve açılış yazıldı")
