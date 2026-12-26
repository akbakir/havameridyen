// havameridyen iOS widget görünümleri (v1.1). Tasarım 25 Ara 2026 ("A · Canlı gökyüzü", Ali Kemal ile): doygun mavi
// gökyüzü, kenarsız beyaz bulutlar, tahminler koyu bantta, 2 birimlik uyum çubuğu. Renkler src/icons.jsx SKY ile aynı.

import SwiftUI
import UIKit
import WidgetKit

// MARK: - Renkler (25 Ara 2026: canlı mavi-beyaz tasarım; gri ve kum rengi yok)

extension Color {
    init(hex: UInt32, alpha: Double = 1) {
        self.init(.sRGB, red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255, opacity: alpha)
    }
}

enum HmColor {
    static let text = Color.white
    static let hour = Color(hex: 0xCFE6FF)
    static let rain = Color(hex: 0x9ED8FF)
    static let min = Color(hex: 0x8CCBFF) // en düşük mavi
    static let max = Color(hex: 0xFF5252) // en yüksek kırmızı

    // Uyum: hemfikir beyaz, kısmen sarı, ayrışıyor turuncu
    static func level(_ l: String) -> Color? {
        switch l {
        case "ok": return .white
        case "partial": return Color(hex: 0xFFC44D)
        case "split": return Color(hex: 0xFF7A45)
        default: return nil
        }
    }
}

/// Gökyüzü: üstten alta renkler, ikonun arkasındaki ışıma ve tahmin bandının koyusu. Uygulamadaki src/icons.jsx SKY ile
/// aynı; geceler (_n, night_*) biraz daha açık ve mavi: iOS camı en koyu tonları griye çeviriyor (25 Ara akşam ölçümü).
struct HmSky {
    let colors: [UInt32]
    let glow: UInt32?
    let band: UInt32

    static let table: [String: HmSky] = [
        "day_clear": HmSky(colors: [0x0A5CB8, 0x2A8FE0], glow: 0x78D7FF, band: 0x042654),
        "day_cloud": HmSky(colors: [0x1D60AE, 0x3A80C6], glow: 0x96CDFF, band: 0x051E40),
        "dawn_clear": HmSky(colors: [0x2A7BD0, 0x4F8BD2, 0x8088CC], glow: 0xFFB0E2, band: 0x181A5C),
        "dawn_cloud": HmSky(colors: [0x2A6FBE, 0x4A7FC4, 0x747FC0], glow: 0xFFB0E2, band: 0x181A5C),
        "dusk_clear": HmSky(colors: [0x2F62BD, 0x5B78C8, 0x9480C4], glow: 0xFF9ED6, band: 0x181A5C),
        "dusk_cloud": HmSky(colors: [0x2C58A8, 0x5068B4, 0x7C72B4], glow: 0xFF9ED6, band: 0x181A5C),
        "night_clear": HmSky(colors: [0x1F2E6E, 0x2450AE], glow: 0x7896FF, band: 0x0B1A4A),
        "night_cloud": HmSky(colors: [0x1F326C, 0x2A56A6], glow: nil, band: 0x0B1C4A),
        "rain": HmSky(colors: [0x16529E, 0x3C8AD4], glow: nil, band: 0x053066),
        "rain_n": HmSky(colors: [0x1F3266, 0x1E4E92], glow: nil, band: 0x0A1C46),
        "snow": HmSky(colors: [0x2459AE, 0x3F7CCC], glow: 0xBEE1FF, band: 0x062254),
        "snow_n": HmSky(colors: [0x223A78, 0x2F5AA8], glow: 0x6E8CDC, band: 0x0D204E),
        "overcast": HmSky(colors: [0x1F5590, 0x3F7FBC], glow: nil, band: 0x051E40),
        "overcast_n": HmSky(colors: [0x203860, 0x2B5488], glow: nil, band: 0x0D2044),
        "fog": HmSky(colors: [0x1F6388, 0x3B84A6], glow: 0xAAE6FA, band: 0x04283C),
        "fog_n": HmSky(colors: [0x1F4058, 0x23647F], glow: 0x4E8CA6, band: 0x0A2638),
        "nodata": HmSky(colors: [0x24507F, 0x3F74A8], glow: nil, band: 0x051E40),
    ]

    static func of(_ key: String) -> HmSky { table[key] ?? table["nodata"]! }
}

/// iOS 26 ana ekranda widget zeminine beyaz karıştırıyor: üstte %12, altta %4,5 (beş boyun ekran görüntüsünden ölçüldü,
/// 25 Ara 2026). Renk, karışımdan sonra tasarımdaki değere gelecek şekilde önceden koyulaştırılır. y: 0 üst, 1 alt.
enum HmGlass {
    static func undo(_ hex: UInt32, y: Double) -> Color {
        guard #available(iOS 26.0, *) else { return Color(hex: hex) }
        let a = 0.122 - 0.078 * y
        func fix(_ shift: UInt32) -> Double {
            let v = Double((hex >> shift) & 0xFF) / 255
            return Swift.max(0, (v - a) / (1 - a))
        }
        return Color(.sRGB, red: fix(16), green: fix(8), blue: fix(0), opacity: 1)
    }
}

/// Zemin: gökyüzü, ışıma ve tahmin bantları (ölçüler tasarım birimiyle; HmGeo). iOS 26'nın cam
/// efekti zemine beyaz karıştırdığı için renkler HmGlass ile önceden düzeltilir.
struct HmBackdrop: View {
    let kind: String
    let sky: HmSky

    private struct Band {
        let x: CGFloat, y: CGFloat, h: CGFloat, a: Double
    }

    private var design: CGSize {
        switch kind {
        case HmKind.small: return CGSize(width: HmGeo.small, height: HmGeo.small)
        case HmKind.large: return CGSize(width: HmGeo.wide, height: HmGeo.tall)
        default: return CGSize(width: HmGeo.wide, height: HmGeo.small)
        }
    }

    private var bands: [Band] {
        switch kind {
        case HmKind.small: return []
        case HmKind.mix:
            return [Band(x: HmGeo.mixLeft, y: 0, h: HmGeo.mixDays, a: 0.52),
                    Band(x: HmGeo.mixLeft, y: HmGeo.mixDays, h: HmGeo.small - HmGeo.mixDays, a: 0.76)]
        case HmKind.large: return [Band(x: 0, y: HmGeo.largeTop, h: HmGeo.tall - HmGeo.largeTop, a: 0.60)]
        default: return [Band(x: 0, y: HmGeo.header, h: HmGeo.small - HmGeo.header, a: 0.60)]
        }
    }

    private var skyColors: [Color] {
        let n = Swift.max(1, sky.colors.count - 1)
        return sky.colors.enumerated().map { HmGlass.undo($0.element, y: Double($0.offset) / Double(n)) }
    }

    // Işımanın merkezi ve yarıçapı (ikonun arkası)
    private var glow: (x: CGFloat, y: CGFloat, r: CGFloat) {
        switch kind {
        case HmKind.small: return (46, 72, 92)
        case HmKind.mix: return (46, 66, 95)
        case HmKind.large: return (296, 66, 135)
        default: return (312, 32, 108)
        }
    }

    var body: some View {
        GeometryReader { g in
            let sx = g.size.width / design.width
            let sy = g.size.height / design.height
            ZStack(alignment: .topLeading) {
                LinearGradient(colors: skyColors, startPoint: .top, endPoint: .bottom)
                if let c = sky.glow {
                    RadialGradient(colors: [Color(hex: c, alpha: 0.75), Color(hex: c, alpha: 0)],
                                   center: UnitPoint(x: glow.x / design.width, y: glow.y / design.height),
                                   startRadius: 0, endRadius: glow.r * sy)
                }
                ForEach(Array(bands.enumerated()), id: \.offset) { _, b in
                    LinearGradient(colors: [HmGlass.undo(sky.band, y: Double(b.y / design.height)),
                                            HmGlass.undo(sky.band, y: Double((b.y + b.h) / design.height))],
                                   startPoint: .top, endPoint: .bottom)
                        .opacity(b.a)
                        .frame(width: g.size.width - b.x * sx, height: b.h * sy)
                        .offset(x: b.x * sx, y: b.y * sy)
                }
            }
        }
    }
}

/// Tasarım ölçüleri (iPhone 11: küçük 169 × 169, orta 360 × 169, büyük 360 × 379)
enum HmGeo {
    static let small: CGFloat = 169
    static let wide: CGFloat = 360
    static let tall: CGFloat = 379
    static let header: CGFloat = 62 // Günler, Sonraki saatler: üst gökyüzü şeridi
    static let mixLeft: CGFloat = 94 // Günler ve saatler: soldaki gökyüzü sütunu
    static let mixDays: CGFloat = 87
    static let largeTop: CGFloat = 116
}

// MARK: - Ortak parçalar

/// Bir an için çizime hazır değerler (Entry + gün doğumu)
struct HmCtx {
    let snap: HmSnapshot
    let sun: HmSun

    init(_ e: HmEntry) {
        snap = e.snap
        sun = HmSun(lat: e.snap.lat, lon: e.snap.lon, date: e.date)
    }

    var look: HmLook {
        guard let n = snap.now else { return HmLook(icon: "wx_cloud", sky: "nodata") }
        return HmLook.look(ic: n.ic, wet: n.wet, hour: n.hour, sun: sun)
    }

    var temp: String { snap.now.map { HmFmt.deg($0.temp) } ?? "—" }
    var cond: String { snap.now?.text ?? (snap.hasData ? "Veri eski" : "Veri bekleniyor") }
    var time: String { snap.now.map { HmFmt.hhmm($0.t) } ?? "" }
    var level: String { snap.now?.level ?? "na" }

    var minMax: String {
        guard snap.now != nil, let t = snap.today else { return "" }
        return HmFmt.deg(t.min) + " / " + HmFmt.deg(t.max)
    }

    var rainToday: String { snap.now != nil && snap.today?.wet == true ? HmFmt.mm(snap.today?.mm) : "" }
    var condTime: String { [cond, time].filter { !$0.isEmpty }.joined(separator: " · ") }

    func dayIcon(_ d: HmDay) -> String {
        d.ic.isEmpty ? "wx_cloud" : HmLook.look(ic: d.ic, wet: d.wet, hour: 12, sun: sun).icon
    }

    func dayName(_ d: HmDay) -> String {
        d.date == snap.today?.date ? "Bugün" : HmFmt.weekday(d.date)
    }

    var symbol: String {
        guard let n = snap.now else { return "cloud" }
        return HmLook.symbol(ic: n.ic, wet: n.wet, hour: n.hour, sun: sun)
    }
}

struct WxIcon: View {
    let name: String
    let size: CGFloat
    var body: some View {
        Image(name).resizable().interpolation(.high).aspectRatio(contentMode: .fit).frame(width: size, height: size)
    }
}

/// Kalınlık (26 Ara 2026): yalnız saatlik ve en düşük / en yüksek sıcaklıklar kalın; yer ve gün adları orta; kalanı normal
extension Text {
    func hm(_ size: CGFloat, _ color: Color = HmColor.text, weight: Font.Weight = .regular) -> some View {
        self.font(.system(size: size, weight: weight)).foregroundColor(color).lineLimit(1)
    }
}

/// Yazının tek satıra sığan en büyük boyu (26 Ara 2026): SwiftUI'nin minimumScaleFactor'ı yüksekliğe göre de küçültüyor
/// (Küçük'te sıcaklık 46 yerine 27) ve sınırda yine "…" ile kesiyordu; genişlik ölçülüp boy buradan verilir.
enum HmFit {
    static func size(_ text: String, _ base: CGFloat, width: CGFloat, weight: UIFont.Weight = .regular, floor: CGFloat = 0.5) -> CGFloat {
        guard width > 0, base > 0 else { return base }
        let full = (text as NSString).size(withAttributes: [.font: UIFont.systemFont(ofSize: base, weight: weight)]).width
        guard full > 0 else { return base }
        return base * Swift.max(floor, Swift.min(1, width * 0.96 / full))
    }
}

/// Önce en düşük (mavi), sonra en yüksek (kırmızı)
struct MinMax: View {
    let min: Double?
    let max: Double?
    let size: CGFloat
    var body: some View {
        (Text(HmFmt.deg(min)).foregroundColor(HmColor.min) + Text(" ") + Text(HmFmt.deg(max)).foregroundColor(HmColor.max))
            .font(.system(size: size, weight: .bold))
            .lineLimit(1)
            .minimumScaleFactor(0.65)
    }
}

/// Gökyüzünün üstündeki en düşük / en yüksek: her zeminde okunsun diye koyu hap içinde (rengi tahmin bandınınki)
struct MinMaxPill: View {
    let c: HmCtx
    let k: CGFloat
    let size: CGFloat
    var body: some View {
        if c.snap.now != nil, let t = c.snap.today {
            (Text(HmFmt.deg(t.min)).foregroundColor(HmColor.min) + Text(" / ").foregroundColor(.white)
                + Text(HmFmt.deg(t.max)).foregroundColor(HmColor.max))
                .font(.system(size: size * k, weight: .bold))
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 7 * k).padding(.vertical, 1.5 * k)
                .background(Capsule().fill(Color(hex: HmSky.of(c.look.sky).band, alpha: 0.3)))
        }
    }
}

/// Uyum çubuğu: 2 birim ince çizgi (uyum yoksa boşluk)
struct AgreeBar: View {
    let level: String
    let k: CGFloat
    var width: CGFloat = 26
    var body: some View {
        Capsule().fill(HmColor.level(level) ?? .clear).frame(width: width * k, height: 2 * k)
    }
}

/// Ölçek: tasarım boyuna göre k; yükseklik ve genişliğin dar olanı belirler
struct Scaled<Content: View>: View {
    let width: CGFloat
    let height: CGFloat
    @ViewBuilder let content: (CGFloat) -> Content
    var body: some View {
        GeometryReader { g in
            content(Swift.min(g.size.width / width, g.size.height / height))
                .frame(width: g.size.width, height: g.size.height)
        }
    }
}

struct HmEmpty: View {
    let k: CGFloat
    var body: some View {
        Text("Uygulamayı açınca tahmin gelir").hm(12 * k).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct SlotCell: View {
    let s: HmSnapshot.HmSlotView
    let k: CGFloat
    let icon: CGFloat
    let temp: CGFloat
    var hour: CGFloat = 11.5
    var hourColor = HmColor.text
    var body: some View {
        VStack(spacing: 0) {
            Text(String(format: "%02d", s.hour)).hm(hour * k, hourColor)
            WxIcon(name: s.icon, size: icon * k)
            Text(HmFmt.deg(s.temp)).hm(temp * k, weight: .bold)
            Text(s.wet ? HmFmt.mm(s.mm) : " ").hm(9 * k, HmColor.rain).minimumScaleFactor(0.7)
        }
        .frame(maxWidth: .infinity)
    }
}

struct DayCell: View {
    let c: HmCtx
    let d: HmDay
    let k: CGFloat
    let icon: CGFloat
    let temp: CGFloat
    var gap: CGFloat = 2
    var body: some View {
        VStack(spacing: 0) {
            Text(c.dayName(d)).hm(11.5 * k, weight: .medium)
            WxIcon(name: c.dayIcon(d), size: icon * k)
            MinMax(min: d.min, max: d.max, size: temp * k)
            Text(d.wet ? HmFmt.mm(d.mm) : " ").hm(9.5 * k, HmColor.rain).minimumScaleFactor(0.7)
            AgreeBar(level: d.level, k: k).padding(.top, gap * k)
        }
        .frame(maxWidth: .infinity)
    }
}

struct SlotRow: View {
    let slots: ArraySlice<HmSnapshot.HmSlotView>
    let k: CGFloat
    let icon: CGFloat
    let temp: CGFloat
    var hour: CGFloat = 11.5
    var hourColor = HmColor.text
    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            ForEach(Array(slots.enumerated()), id: \.offset) { _, s in
                SlotCell(s: s, k: k, icon: icon, temp: temp, hour: hour, hourColor: hourColor)
            }
        }
    }
}

// MARK: - Küçük

struct SmallView: View {
    let c: HmCtx
    var body: some View {
        Scaled(width: HmGeo.small, height: HmGeo.small) { k in
            VStack(alignment: .leading, spacing: 0) {
                HStack(alignment: .firstTextBaseline, spacing: 4 * k) {
                    // Öncelik: boşluk (Spacer) yazıları gereksiz yere küçültmesin; önce saat, sonra yer adı yerini alır
                    Text(c.snap.place).hm(14 * k, weight: .medium).minimumScaleFactor(0.6).layoutPriority(1)
                    Spacer(minLength: 0)
                    Text(c.time).hm(12 * k).layoutPriority(2)
                }
                HStack(spacing: 0) {
                    WxIcon(name: c.look.icon, size: 74 * k).padding(.leading, -5 * k)
                    Spacer(minLength: 0)
                    Text(c.temp).hm(HmFit.size(c.temp, 46 * k, width: 72 * k)).fixedSize()
                }
                .padding(.top, 2 * k)
                Spacer(minLength: 0)
                Text(c.cond).hm(14 * k).minimumScaleFactor(0.7)
                HStack(alignment: .firstTextBaseline, spacing: 4 * k) {
                    MinMaxPill(c: c, k: k, size: 13).padding(.leading, -2 * k)
                    Spacer(minLength: 0)
                    Text(c.rainToday).hm(12 * k)
                }
                .padding(.top, 2 * k)
            }
            .padding(13 * k)
        }
    }
}

// MARK: - Orta: üst şerit (Günler, Sonraki saatler)

struct HeaderRow: View {
    let c: HmCtx
    let k: CGFloat
    let sub: String
    var minMax = false // Sonraki saatler: yer adının yanında günün en düşük / en yüksek sıcaklığı
    var body: some View {
        HStack(spacing: 8 * k) {
            Text(c.temp).hm(42 * k).fixedSize()
            VStack(alignment: .leading, spacing: 1 * k) {
                HStack(spacing: 7 * k) {
                    Text(c.snap.place).hm(14 * k, weight: .medium).minimumScaleFactor(0.7)
                    if minMax { MinMaxPill(c: c, k: k, size: 12) }
                }
                Text(sub).hm(12 * k).minimumScaleFactor(0.7)
            }
            .layoutPriority(1)
            Spacer(minLength: 0)
            WxIcon(name: c.look.icon, size: 60 * k)
        }
        .padding(.horizontal, 14 * k)
    }
}

struct MediumDaysView: View {
    let c: HmCtx
    var body: some View {
        GeometryReader { g in
            let k = Swift.min(g.size.width / HmGeo.wide, g.size.height / HmGeo.small)
            let top = g.size.height * HmGeo.header / HmGeo.small
            VStack(spacing: 0) {
                HeaderRow(c: c, k: k, sub: c.condTime).frame(height: top)
                Group {
                    if c.snap.days.isEmpty {
                        HmEmpty(k: k)
                    } else {
                        HStack(alignment: .top, spacing: 0) {
                            ForEach(Array(c.snap.days.prefix(4).enumerated()), id: \.offset) { _, d in
                                DayCell(c: c, d: d, k: k, icon: 40, temp: 14.5, gap: 3)
                            }
                        }
                        .padding(.horizontal, 8 * k)
                    }
                }
                .frame(height: g.size.height - top)
            }
        }
    }
}

struct MediumHoursView: View {
    let c: HmCtx
    var body: some View {
        GeometryReader { g in
            let k = Swift.min(g.size.width / HmGeo.wide, g.size.height / HmGeo.small)
            let top = g.size.height * HmGeo.header / HmGeo.small
            VStack(spacing: 0) {
                HeaderRow(c: c, k: k, sub: c.condTime, minMax: true).frame(height: top)
                Group {
                    if c.snap.slots.isEmpty {
                        HmEmpty(k: k)
                    } else {
                        SlotRow(slots: c.snap.slots.prefix(5), k: k, icon: 42, temp: 16.5, hour: 12.5).padding(.horizontal, 8 * k)
                    }
                }
                .frame(height: g.size.height - top)
            }
        }
    }
}

// MARK: - Orta: Günler ve saatler (solda gökyüzü, sağda günler ve saatler)

struct MediumMixView: View {
    let c: HmCtx
    var body: some View {
        GeometryReader { g in
            let k = Swift.min(g.size.width / HmGeo.wide, g.size.height / HmGeo.small)
            let left = g.size.width * HmGeo.mixLeft / HmGeo.wide
            let days = g.size.height * HmGeo.mixDays / HmGeo.small
            HStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(c.snap.place)
                        .hm(HmFit.size(c.snap.place, 14 * k, width: 78 * k, weight: .medium), weight: .medium)
                        .minimumScaleFactor(0.8)
                    WxIcon(name: c.look.icon, size: 54 * k).padding(.leading, -4 * k)
                    Text(c.temp).hm(37 * k).minimumScaleFactor(0.7)
                    Spacer(minLength: 0)
                    Text(c.cond).font(.system(size: 11.5 * k)).foregroundColor(.white)
                        .lineLimit(2).minimumScaleFactor(0.75).fixedSize(horizontal: false, vertical: true)
                    Text(c.time).hm(11 * k)
                }
                .padding(.leading, 13 * k).padding(.trailing, 3 * k).padding(.vertical, 10 * k)
                .frame(width: left, height: g.size.height, alignment: .leading)
                VStack(spacing: 0) {
                    if c.snap.now == nil {
                        HmEmpty(k: k * 0.9)
                    } else {
                        HStack(alignment: .top, spacing: 0) {
                            ForEach(Array(c.snap.days.prefix(4).enumerated()), id: \.offset) { _, d in
                                DayCell(c: c, d: d, k: k, icon: 28, temp: 13.5)
                            }
                        }
                        .padding(.top, 5 * k)
                        .frame(height: days, alignment: .top)
                        SlotRow(slots: c.snap.slots.prefix(5), k: k, icon: 26, temp: 14.5, hourColor: HmColor.hour)
                            .padding(.top, 7 * k)
                            .frame(height: g.size.height - days, alignment: .top)
                    }
                }
                .padding(.leading, 5 * k).padding(.trailing, 10 * k)
            }
        }
    }
}

// MARK: - Büyük

struct LargeView: View {
    let c: HmCtx
    var body: some View {
        GeometryReader { g in
            let k = Swift.min(g.size.width / HmGeo.wide, g.size.height / HmGeo.tall)
            let top = g.size.height * HmGeo.largeTop / HmGeo.tall
            VStack(spacing: 0) {
                HStack(spacing: 0) {
                    VStack(alignment: .leading, spacing: 2 * k) {
                        HStack(alignment: .firstTextBaseline, spacing: 6 * k) {
                            Text(c.snap.place).hm(16 * k, weight: .medium).minimumScaleFactor(0.6)
                            Text(c.time).hm(12 * k)
                        }
                        HStack(spacing: 12 * k) {
                            Text(c.temp).hm(58 * k).fixedSize()
                            VStack(alignment: .leading, spacing: 2 * k) {
                                Text(c.cond).font(.system(size: 15 * k)).foregroundColor(.white)
                                    .lineLimit(2).minimumScaleFactor(0.7)
                                MinMaxPill(c: c, k: k, size: 13).padding(.leading, -2 * k)
                                if !c.rainToday.isEmpty { Text("bugün " + c.rainToday).hm(12 * k) }
                            }
                        }
                    }
                    Spacer(minLength: 0)
                    WxIcon(name: c.look.icon, size: 96 * k)
                }
                .padding(.leading, 18 * k).padding(.trailing, 14 * k)
                .frame(height: top)
                if c.snap.now == nil {
                    HmEmpty(k: k)
                } else {
                    SlotRow(slots: c.snap.slots.prefix(6), k: k, icon: 34, temp: 14.5)
                        .padding(.horizontal, 8 * k).padding(.top, 8 * k)
                    Rectangle().fill(Color.white.opacity(0.28)).frame(height: 1)
                        .padding(.horizontal, 16 * k).padding(.top, 5 * k)
                    VStack(spacing: 0) {
                        ForEach(Array(c.snap.days.prefix(5).enumerated()), id: \.offset) { _, d in
                            DayRow(c: c, d: d, k: k).frame(maxHeight: .infinity)
                        }
                    }
                    .padding(.horizontal, 18 * k).padding(.top, 4 * k).padding(.bottom, 11 * k)
                }
            }
        }
    }
}

struct DayRow: View {
    let c: HmCtx
    let d: HmDay
    let k: CGFloat
    var body: some View {
        HStack(spacing: 0) {
            Text(c.dayName(d)).hm(14.5 * k, weight: .medium).frame(width: 60 * k, alignment: .leading)
            WxIcon(name: c.dayIcon(d), size: 31 * k)
            Text(d.wet ? HmFmt.mm(d.mm) : "").hm(11.5 * k, HmColor.rain).padding(.leading, 12 * k)
            Spacer(minLength: 0)
            Text(HmFmt.deg(d.min)).hm(14.5 * k, HmColor.min, weight: .bold).frame(width: 38 * k, alignment: .trailing)
            AgreeBar(level: d.level, k: k, width: 34).padding(.horizontal, 9 * k)
            Text(HmFmt.deg(d.max)).hm(14.5 * k, HmColor.max, weight: .bold).frame(width: 38 * k, alignment: .leading)
        }
    }
}

// MARK: - Kilit ekranı (tek renk; SF Symbols)

struct LockRectView: View {
    let c: HmCtx
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(c.snap.place).font(.headline).lineLimit(1).widgetAccentable()
            HStack(spacing: 4) {
                Image(systemName: c.symbol)
                Text(c.temp).fontWeight(.semibold)
                Text(c.cond).fontWeight(.medium).lineLimit(1).minimumScaleFactor(0.8)
            }
            .font(.body)
            if let t = c.snap.today, c.snap.now != nil {
                let rain = t.wet ? " · " + HmFmt.mm(t.mm) : ""
                Text("\(HmFmt.deg(t.min)) / \(HmFmt.deg(t.max))\(rain)").font(.caption.weight(.semibold)).lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct LockInlineView: View {
    let c: HmCtx
    // Satırda tarihle birlikte 20 kadar harf sığıyor (iPhone 11, 25 Ara): yer adı yazılmaz; uzun durum ifadesi yerine
    // en düşük / en yüksek (durumu simge gösterir)
    private var line: String {
        guard let text = c.snap.now?.text, !text.isEmpty else { return "\(c.snap.place) \(c.temp)" }
        return text.count <= 16 ? "\(c.temp) \(text)" : "\(c.temp) · \(c.minMax)"
    }
    var body: some View {
        Label(line, systemImage: c.symbol)
    }
}

struct LockCircleView: View {
    let c: HmCtx
    var body: some View {
        ZStack {
            AccessoryWidgetBackground()
            VStack(spacing: 0) {
                Image(systemName: c.symbol).font(.system(size: 16))
                Text(c.temp).font(.system(size: 17, weight: .semibold)).minimumScaleFactor(0.7)
            }
        }
    }
}
