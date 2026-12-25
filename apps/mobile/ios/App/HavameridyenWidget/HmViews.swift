// havameridyen iOS widget görünümleri (v1.1). Renkler ve ölçüler Android düzenlerinden
// (android/app/src/main/res/layout/hm_widget_*.xml, values/hm_widget.xml); gökyüzü zeminleri src/icons.jsx SKY.

import SwiftUI
import WidgetKit

// MARK: - Renkler

extension Color {
    init(hex: UInt32, alpha: Double = 1) {
        self.init(.sRGB, red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255, opacity: alpha)
    }
}

enum HmColor {
    static let text = Color.white
    static let soft = Color.white.opacity(0.95)
    static let faint = Color.white.opacity(0.85)
    static let line = Color.white.opacity(0.30)
    static let rain = Color(hex: 0xE0EEFF)
    static let max = Color(hex: 0xFF8A75) // en yüksek (kırmızı)
    static let min = Color(hex: 0x8CC4FF) // en düşük (mavi)
    static let halo = Color.black.opacity(0.85)
    static let bed = Color.black.opacity(0.45) // uyum çubuğunun koyu yatağı

    // Uyum renkleri: uygulamadaki Sayfa 1 çubuğu (views/P1.jsx AG_COL)
    static func level(_ l: String) -> Color? {
        switch l {
        case "ok": return Color(hex: 0xDDE0DB)
        case "partial": return Color(hex: 0xF0C98A)
        case "split": return Color(hex: 0xD98E2B)
        default: return nil
        }
    }
}

// src/icons.jsx SKY (scripts/gen_widget_res.py ile aynı): üstten alta renkler
enum HmSky {
    static let colors: [String: [UInt32]] = [
        "day_clear": [0x1E6F8C, 0x4E9DB0, 0xE3C58E],
        "day_cloud": [0x4F6A75, 0x7C939A, 0xBDB8A2],
        "dawn_clear": [0x34466E, 0xA67B69, 0xD4B282],
        "dawn_cloud": [0x3B4760, 0x86736E, 0xBAA28B],
        "dusk_clear": [0x2C3560, 0x966A68, 0xCC9D75],
        "dusk_cloud": [0x343B55, 0x75656A, 0xA68F82],
        "night_clear": [0x0E1A24, 0x1B3040, 0x34495A],
        "night_cloud": [0x171D22, 0x2B343B, 0x454E55],
        "rain": [0x2F3F4C, 0x4E6170, 0x7F919B],
        "nodata": [0x3A423E, 0x4A524E, 0x59625D],
        "snow": [0x4D6070, 0x8395A5, 0xC3CFD8],
        "overcast": [0x3E4A50, 0x5E6B71, 0x8E989B],
    ]

    static func gradient(_ key: String) -> LinearGradient {
        let c = (colors[key] ?? colors["nodata"]!).map { Color(hex: $0) }
        return LinearGradient(colors: c, startPoint: .top, endPoint: .bottom)
    }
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

/// Önce en düşük (mavi), sonra en yüksek (kırmızı); arkalarında koyu hale
struct MinMax: View {
    let min: Double?
    let max: Double?
    let size: CGFloat
    var sep = " / "
    var body: some View {
        (Text(HmFmt.deg(min)).foregroundColor(HmColor.min) + Text(sep).foregroundColor(HmColor.soft)
            + Text(HmFmt.deg(max)).foregroundColor(HmColor.max))
            .font(.system(size: size, weight: .bold))
            .shadow(color: HmColor.halo, radius: 2)
            .lineLimit(1)
    }
}

/// Uyum: koyu yatağın içinde renkli çubuk (uyum yoksa boşluk)
struct AgreeBar: View {
    let level: String
    var width: CGFloat = 26
    var body: some View {
        if let c = HmColor.level(level) {
            Capsule().fill(HmColor.bed).frame(width: width, height: 6)
                .overlay(Capsule().fill(c).frame(width: width - 4, height: 2))
        } else {
            Color.clear.frame(width: width, height: 6)
        }
    }
}

extension Text {
    func hm(_ size: CGFloat, _ color: Color = HmColor.text, weight: Font.Weight = .medium) -> some View {
        // Android gibi dolgun yazı; ince koyu gölge açık (kum rengi) zeminde okunurluğu korur
        self.font(.system(size: size, weight: weight)).foregroundColor(color).lineLimit(1)
            .shadow(color: .black.opacity(0.35), radius: 1, y: 0.5)
    }
}

/// Yükseklik dar gelirse (küçük ekranlı iPhone) bütün ölçüler orantılı küçülür
struct Fit<Content: View>: View {
    let design: CGFloat
    @ViewBuilder let content: (CGFloat) -> Content
    var body: some View {
        GeometryReader { g in
            content(Swift.min(1, g.size.height / design))
                .frame(width: g.size.width, height: g.size.height, alignment: .center)
        }
    }
}

// MARK: - Küçük

struct SmallView: View {
    let c: HmCtx
    var body: some View {
        Fit(design: 132) { k in
            VStack(alignment: .leading, spacing: 0) {
                HStack(alignment: .firstTextBaseline) {
                    Text(c.snap.place).hm(14 * k, weight: .bold)
                    Spacer(minLength: 4)
                    Text(c.time).hm(11 * k, HmColor.faint)
                }
                HStack(spacing: 4 * k) {
                    WxIcon(name: c.look.icon, size: 38 * k)
                    Text(c.temp).hm(34 * k, weight: .semibold).minimumScaleFactor(0.7)
                }
                .padding(.top, 4 * k)
                Text(c.cond).hm(13 * k, HmColor.soft).minimumScaleFactor(0.8).padding(.top, 2 * k)
                let rain = c.snap.today?.wet == true ? HmFmt.mm(c.snap.today?.mm, prefix: "bugün ") : ""
                Text(rain.isEmpty ? " " : rain).hm(11.5 * k, HmColor.rain, weight: .semibold).padding(.top, 1 * k)
                Spacer(minLength: 0)
                HStack(spacing: 4 * k) {
                    if c.snap.now != nil { MinMax(min: c.snap.today?.min, max: c.snap.today?.max, size: 14 * k) }
                    Spacer(minLength: 2)
                    if let col = HmColor.level(c.level) {
                        Circle().fill(col).frame(width: 6 * k, height: 6 * k)
                        Text(HmFmt.levelText(c.level)).hm(11 * k, HmColor.soft)
                    }
                }
            }
        }
        .padding(12)
    }
}

// MARK: - Orta: şimdiki durum sütunu (Sonraki saatler / Günler)

struct NowColumn: View {
    let c: HmCtx
    let k: CGFloat
    var minmax = false // Günler'de "Bugün" sütunu zaten gösteriyor
    var body: some View {
        VStack(alignment: .leading, spacing: 2 * k) {
            Text(c.snap.place).hm(14.5 * k, weight: .bold)
            HStack(spacing: 3 * k) {
                WxIcon(name: c.look.icon, size: 30 * k)
                Text(c.temp).hm(29 * k, weight: .semibold).minimumScaleFactor(0.7)
            }
            Text(c.cond).hm(12.5 * k, HmColor.soft).minimumScaleFactor(0.75)
            if minmax, c.snap.now != nil { MinMax(min: c.snap.today?.min, max: c.snap.today?.max, size: 13 * k) }
            Text(c.time).hm(11 * k, HmColor.faint)
        }
        .frame(width: (minmax ? 90 : 84) * k, alignment: .leading)
    }
}

// Sütun sırası Android'deki gibi: ad / saat, ikon, yağış, sıcaklık (ve günlerde uyum çubuğu)
struct SlotCell: View {
    let s: HmSnapshot.HmSlotView
    let k: CGFloat
    var tight = false // Günler ve saatler: iki sıra sığsın
    var body: some View {
        VStack(spacing: (tight ? 0.5 : 2) * k) {
            Text(String(format: "%02d", s.hour)).hm((tight ? 10 : 12.5) * k, weight: .semibold)
            WxIcon(name: s.icon, size: (tight ? 19 : 30) * k)
            Text(s.wet ? HmFmt.mm(s.mm) : " ").hm((tight ? 8.5 : 10) * k, HmColor.rain, weight: .semibold).minimumScaleFactor(0.7)
            Text(HmFmt.deg(s.temp)).hm((tight ? 11.5 : 15) * k, weight: .bold)
        }
        .frame(maxWidth: .infinity)
    }
}

struct DayCell: View {
    let c: HmCtx
    let d: HmDay
    let k: CGFloat
    var tight = false
    var body: some View {
        VStack(spacing: (tight ? 0.5 : 2) * k) {
            Text(c.dayName(d)).hm((tight ? 10.5 : 13) * k, weight: .semibold)
            WxIcon(name: c.dayIcon(d), size: (tight ? 20 : 30) * k)
            Text(d.wet ? HmFmt.mm(d.mm) : " ").hm((tight ? 8.5 : 10.5) * k, HmColor.rain, weight: .semibold).minimumScaleFactor(0.7)
            MinMax(min: d.min, max: d.max, size: (tight ? 11 : 14) * k, sep: " ").minimumScaleFactor(0.7)
            AgreeBar(level: d.level, width: (tight ? 24 : 32) * k)
        }
        .frame(maxWidth: .infinity)
    }
}

struct HmEmpty: View {
    let k: CGFloat
    var body: some View {
        Text("Uygulamayı açınca tahmin gelir").hm(11 * k, HmColor.faint).frame(maxWidth: .infinity)
    }
}

struct MediumHoursView: View {
    let c: HmCtx
    var body: some View {
        Fit(design: 128) { k in
            HStack(spacing: 5 * k) {
                NowColumn(c: c, k: k, minmax: true)
                Rectangle().fill(HmColor.line).frame(width: 1)
                if c.snap.slots.isEmpty { HmEmpty(k: k) }
                HStack(spacing: 0) { ForEach(Array(c.snap.slots.prefix(5).enumerated()), id: \.offset) { SlotCell(s: $0.element, k: k) } }
            }
        }
        .padding(.leading, 13).padding(.trailing, 8).padding(.vertical, 10)
    }
}

struct MediumDaysView: View {
    let c: HmCtx
    var body: some View {
        Fit(design: 128) { k in
            HStack(spacing: 5 * k) {
                NowColumn(c: c, k: k)
                Rectangle().fill(HmColor.line).frame(width: 1)
                if c.snap.days.isEmpty { HmEmpty(k: k) }
                HStack(spacing: 0) { ForEach(Array(c.snap.days.prefix(4).enumerated()), id: \.offset) { DayCell(c: c, d: $0.element, k: k) } }
            }
        }
        .padding(.leading, 13).padding(.trailing, 8).padding(.vertical, 10)
    }
}

// MARK: - Orta: Günler ve saatler (Android 4×2 Birleşik)

struct HeaderRow: View {
    let c: HmCtx
    let k: CGFloat
    var icon: CGFloat = 26
    var temp: CGFloat = 24
    var body: some View {
        HStack(spacing: 5 * k) {
            WxIcon(name: c.look.icon, size: icon * k)
            Text(c.temp).hm(temp * k, weight: .semibold)
            Text(c.cond).hm(12.5 * k, HmColor.soft).minimumScaleFactor(0.8)
            Spacer(minLength: 4)
            VStack(alignment: .trailing, spacing: 1) {
                Text(c.snap.place).hm(14 * k, weight: .bold)
                Text(c.time).hm(10 * k, HmColor.faint)
            }
        }
    }
}

struct MediumMixView: View {
    let c: HmCtx
    var body: some View {
        Fit(design: 156) { k in
            VStack(spacing: 3 * k) {
                HeaderRow(c: c, k: k)
                if c.snap.now == nil {
                    Spacer(); HmEmpty(k: k); Spacer()
                } else {
                    HStack(spacing: 0) {
                        ForEach(Array(c.snap.days.prefix(4).enumerated()), id: \.offset) { DayCell(c: c, d: $0.element, k: k, tight: true) }
                    }
                    Rectangle().fill(HmColor.line).frame(height: 1)
                    HStack(spacing: 0) {
                        ForEach(Array(c.snap.slots.prefix(5).enumerated()), id: \.offset) { SlotCell(s: $0.element, k: k, tight: true) }
                    }
                }
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 10)
    }
}

// MARK: - Büyük

struct LargeView: View {
    let c: HmCtx
    var body: some View {
        Fit(design: 356) { k in
            VStack(alignment: .leading, spacing: 8 * k) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2 * k) {
                        Text(c.snap.place).hm(17 * k, weight: .bold)
                        Text(c.time.isEmpty ? " " : "\(c.time) · 5 modelin ortancası").hm(11 * k, HmColor.faint)
                    }
                    Spacer()
                    if let col = HmColor.level(c.level) {
                        HStack(spacing: 4) {
                            Circle().fill(col).frame(width: 7 * k, height: 7 * k)
                            Text(HmFmt.levelText(c.level)).hm(12 * k, HmColor.soft)
                        }
                    }
                }
                HStack(spacing: 10 * k) {
                    WxIcon(name: c.look.icon, size: 52 * k)
                    Text(c.temp).hm(46 * k, weight: .semibold)
                    VStack(alignment: .leading, spacing: 3 * k) {
                        Text(c.cond).hm(15 * k, HmColor.soft).minimumScaleFactor(0.8)
                        if c.snap.now != nil { MinMax(min: c.snap.today?.min, max: c.snap.today?.max, size: 15 * k) }
                        let rain = c.snap.today?.wet == true ? HmFmt.mm(c.snap.today?.mm, prefix: "bugün ") : ""
                        if !rain.isEmpty { Text(rain).hm(12 * k, HmColor.rain, weight: .semibold) }
                    }
                }
                if c.snap.now == nil {
                    Spacer(); HmEmpty(k: k); Spacer()
                } else {
                    HStack(spacing: 0) {
                        ForEach(Array(c.snap.slots.prefix(6).enumerated()), id: \.offset) { SlotCell(s: $0.element, k: k) }
                    }
                    Rectangle().fill(HmColor.line).frame(height: 1)
                    VStack(spacing: 2 * k) {
                        ForEach(Array(c.snap.days.prefix(5).enumerated()), id: \.offset) { DayRow(c: c, d: $0.element, k: k) }
                    }
                    Spacer(minLength: 0)
                }
            }
        }
        .padding(14)
    }
}

struct DayRow: View {
    let c: HmCtx
    let d: HmDay
    let k: CGFloat
    var body: some View {
        HStack(spacing: 6 * k) {
            Text(c.dayName(d)).hm(15 * k, weight: .semibold).frame(width: 52 * k, alignment: .leading)
            WxIcon(name: c.dayIcon(d), size: 28 * k)
            Text(d.wet ? HmFmt.mm(d.mm) : "").hm(12 * k, HmColor.rain, weight: .semibold).frame(width: 54 * k, alignment: .leading)
            Spacer(minLength: 0)
            Text(HmFmt.deg(d.min)).hm(16 * k, HmColor.min, weight: .bold).shadow(color: HmColor.halo, radius: 2)
                .frame(width: 40 * k, alignment: .trailing)
            AgreeBar(level: d.level, width: 30 * k)
            Text(HmFmt.deg(d.max)).hm(16 * k, HmColor.max, weight: .bold).shadow(color: HmColor.halo, radius: 2)
                .frame(width: 40 * k, alignment: .leading)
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
    var body: some View {
        Label("\(c.snap.place) \(c.temp) \(c.snap.now?.text ?? "")", systemImage: c.symbol)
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
