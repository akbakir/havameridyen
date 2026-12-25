// havameridyen iOS widget'ları (v1.1, 25 Ara 2026). Ana ekran: Küçük, Orta (Günler ve saatler / Sonraki saatler /
// Günler), Büyük; kilit ekranı: dikdörtgen, satır, yuvarlak. Hepsi aynı zaman çizelgesini kullanır.
//
// Yenileme: veri 30 dakikadan eskiyse sunucudan çekilir (HmStore.load), sonra önümüzdeki 12 saatin her saat başı için
// bir kayıt üretilir; "şimdi" saati ağ olmadan da ilerler. iOS bir sonraki saat başında zaman çizelgesini yeniden ister.
// Uygulamada konum değişince App/HmWidgetPlugin.swift WidgetCenter.reloadAllTimelines() çağırır.

import SwiftUI
import WidgetKit

struct HmEntry: TimelineEntry {
    let date: Date
    let snap: HmSnapshot
}

struct HmProvider: TimelineProvider {
    func placeholder(in context: Context) -> HmEntry {
        HmEntry(date: Date(), snap: .sample)
    }

    func getSnapshot(in context: Context, completion: @escaping (HmEntry) -> Void) {
        let now = Date()
        if context.isPreview, HmStore.cached() == nil {
            completion(HmEntry(date: now, snap: .sample))
            return
        }
        Task {
            let d = await HmStore.load()
            completion(HmEntry(date: now, snap: .make(d, at: now, place: HmStore.place())))
        }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<HmEntry>) -> Void) {
        Task {
            let d = await HmStore.load()
            let p = HmStore.place()
            let now = Date()
            var cal = Calendar(identifier: .gregorian)
            cal.timeZone = TimeZone(identifier: d?.tz ?? "Europe/Istanbul") ?? .current
            var entries = [HmEntry(date: now, snap: .make(d, at: now, place: p))]
            // Sonraki saat başları (+30 sn)
            var t = cal.dateInterval(of: .hour, for: now)?.end ?? now.addingTimeInterval(3600)
            for _ in 0..<12 {
                let at = t.addingTimeInterval(30)
                entries.append(HmEntry(date: at, snap: .make(d, at: at, place: p)))
                t = t.addingTimeInterval(3600)
            }
            // Veri yoksa 15 dakika sonra tekrar dene; varsa bir sonraki saat başında yenile
            let next = d == nil ? now.addingTimeInterval(15 * 60) : entries[1].date
            completion(Timeline(entries: entries, policy: .after(next)))
        }
    }
}

extension HmSnapshot {
    /// Widget galerisinde ve ilk yüklemede gösterilen örnek
    static var sample: HmSnapshot {
        let day = { (date: String, mn: Double, mx: Double, ic: String, wet: Bool, mm: Double?, lvl: String) in
            HmDay(date: date, max: mx, min: mn, mm: mm, cond: ["ic": ic, "wet": wet, "text": "", "level": lvl])
        }
        let days = [
            day("2026-12-25", 4, 11, "part", false, nil, "ok"),
            day("2026-12-26", 6, 12, "rain", true, 3.4, "partial"),
            day("2026-12-27", 5, 9, "showerL", true, 1.2, "split"),
            day("2026-12-28", 3, 10, "few", false, nil, "ok"),
            day("2026-12-29", 2, 8, "over", false, nil, "partial"),
        ]
        let slots: [HmSlotView] = [
            .init(hour: 15, icon: "wx_sun_cloud", temp: 11, mm: nil, wet: false),
            .init(hour: 18, icon: "wx_cloud", temp: 9, mm: nil, wet: false),
            .init(hour: 21, icon: "wx_rain_light", temp: 7, mm: 0.6, wet: true),
            .init(hour: 0, icon: "wx_rain", temp: 6, mm: 1.8, wet: true),
            .init(hour: 3, icon: "wx_overcast", temp: 5, mm: nil, wet: false),
            .init(hour: 6, icon: "wx_cloud", temp: 5, mm: nil, wet: false),
        ]
        let now = HmPoint(t: "2026-12-25T14:00", temp: 10.6, cond: ["ic": "part", "wet": false, "text": "Parçalı Bulutlu", "level": "ok"])
        return HmSnapshot(place: "İzmit", lat: 40.77, lon: 29.94, hasData: true, now: now, today: days[0], curSlot: nil,
                          slots: slots, days: days)
    }
}

// MARK: - Widget'lar

private struct HomeView: View {
    let kind: String
    let entry: HmEntry
    var body: some View {
        let c = HmCtx(entry)
        Group {
            switch kind {
            case HmKind.hours: MediumHoursView(c: c)
            case HmKind.days: MediumDaysView(c: c)
            case HmKind.mix: MediumMixView(c: c)
            case HmKind.large: LargeView(c: c)
            default: SmallView(c: c)
            }
        }
        .containerBackground(for: .widget) {
            // iOS'un cam efekti zemini açıyor (25 Ara ölçümü: üstte #1E6F8C yerine ~#3F859D); üstte daha çok koyulaştırılır
            HmSky.gradient(c.look.sky)
                .overlay(LinearGradient(colors: [.black.opacity(0.20), .black.opacity(0.08)], startPoint: .top, endPoint: .bottom))
        }
    }
}

private struct LockView: View {
    @Environment(\.widgetFamily) var family
    let entry: HmEntry
    var body: some View {
        let c = HmCtx(entry)
        Group {
            switch family {
            case .accessoryInline: LockInlineView(c: c)
            case .accessoryCircular: LockCircleView(c: c)
            default: LockRectView(c: c)
            }
        }
        .containerBackground(for: .widget) { Color.clear }
    }
}

enum HmKind {
    static let small = "HmSmall"
    static let mix = "HmMediumMix"
    static let hours = "HmMediumHours"
    static let days = "HmMediumDays"
    static let large = "HmLarge"
    static let lock = "HmLock"
}

struct HmSmallWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.small, provider: HmProvider()) { HomeView(kind: HmKind.small, entry: $0) }
            .configurationDisplayName("Küçük")
            .description("Şimdiki saat: 5 modelin ortancası ve uyumu")
            .supportedFamilies([.systemSmall])
            .contentMarginsDisabled()
    }
}

struct HmMixWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.mix, provider: HmProvider()) { HomeView(kind: HmKind.mix, entry: $0) }
            .configurationDisplayName("Günler ve saatler")
            .description("Şimdi, 4 gün ve sonraki 15 saat")
            .supportedFamilies([.systemMedium])
            .contentMarginsDisabled()
    }
}

struct HmHoursWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.hours, provider: HmProvider()) { HomeView(kind: HmKind.hours, entry: $0) }
            .configurationDisplayName("Sonraki saatler")
            .description("Şimdi ve sonraki 15 saat, 3 saatlik dilimlerle")
            .supportedFamilies([.systemMedium])
            .contentMarginsDisabled()
    }
}

struct HmDaysWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.days, provider: HmProvider()) { HomeView(kind: HmKind.days, entry: $0) }
            .configurationDisplayName("Günler")
            .description("Şimdi ve 4 gün")
            .supportedFamilies([.systemMedium])
            .contentMarginsDisabled()
    }
}

struct HmLargeWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.large, provider: HmProvider()) { HomeView(kind: HmKind.large, entry: $0) }
            .configurationDisplayName("Büyük")
            .description("Şimdi, sonraki 18 saat ve 5 gün")
            .supportedFamilies([.systemLarge])
            .contentMarginsDisabled()
    }
}

struct HmLockWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: HmKind.lock, provider: HmProvider()) { LockView(entry: $0) }
            .configurationDisplayName("Kilit ekranı")
            .description("Şimdiki saat: sıcaklık ve durum")
            .supportedFamilies([.accessoryRectangular, .accessoryInline, .accessoryCircular])
    }
}

@main
struct HavameridyenWidgets: WidgetBundle {
    var body: some Widget {
        HmSmallWidget()
        HmMixWidget()
        HmHoursWidget()
        HmDaysWidget()
        HmLargeWidget()
        HmLockWidget()
    }
}
