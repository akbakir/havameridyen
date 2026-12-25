// havameridyen iOS widget'ları: veri, önbellek, gün doğumu ve ikon kuralı (v1.1, 25 Ara 2026).
// Android karşılığı: android/app/src/main/java/com/havameridyen/app/widget/HmWidgets.java — aynı adres, aynı özet,
// aynı ikon ve gökyüzü kuralı. Gösterilen her şey sunucunun consensus alanından gelir (ortanca + uyum); burada hesap
// yapılmaz, yalnız ekrana yerleştirilir.
// Konum: uygulamada son bakılan (App/HmWidgetPlugin.swift App Group'a yazar); yoksa İzmit.

import Foundation

enum HmStore {
    static let group = "group.com.havameridyen.app"
    // Anahtarlar App/HmWidgetPlugin.swift ile aynı
    static let kName = "place_name", kLat = "place_lat", kLon = "place_lon", kData = "data"
    static let staleSeconds: TimeInterval = 30 * 60 // 30 dk'dan yeni veri varsa yeniden çekilmez
    static let keepHours = 96
    static let models = "ecmwf_ifs,gfs_seamless,icon_seamless,ukmo_seamless,meteofrance_seamless"

    static var defaults: UserDefaults { UserDefaults(suiteName: group) ?? .standard }

    struct Place {
        let name: String
        let lat: Double
        let lon: Double
    }

    static func place() -> Place {
        let d = defaults
        let name = d.string(forKey: kName) ?? "İzmit"
        if d.object(forKey: kLat) == nil { return Place(name: name, lat: 40.77, lon: 29.94) }
        return Place(name: name.isEmpty ? "Konum" : name, lat: d.double(forKey: kLat), lon: d.double(forKey: kLon))
    }

    static func cached() -> HmData? {
        guard let s = defaults.data(forKey: kData) else { return nil }
        return try? JSONDecoder().decode(HmData.self, from: s)
    }

    static func save(_ d: HmData) {
        if let s = try? JSONEncoder().encode(d) { defaults.set(s, forKey: kData) }
    }

    /// Uygulamanın verdiği tahmin (HmWidgetPlugin.setData) eldekinden yeniyse onu kullanır.
    private static func adopt() {
        guard let s = defaults.string(forKey: "app_data") else { return }
        defaults.removeObject(forKey: "app_data")
        guard let b = s.data(using: .utf8), let r = try? JSONSerialization.jsonObject(with: b) as? [String: Any],
              let d = summarize(r) else { return }
        if (d.gen ?? "") > (cached()?.gen ?? "") { save(d) }
    }

    /// Önbellek eskiyse sunucudan yeni veri çeker; çekilemezse önbellektekini döndürür. Sunucu süresi dolmuş kopya
    /// verdiyse (yenisini o sırada hazırlar) birkaç saniye sonra bir kez daha istenir.
    static func load() async -> HmData? {
        adopt()
        let c = cached()
        if let c, Date().timeIntervalSince1970 - c.fetched < staleSeconds { return c }
        let p0 = place()
        guard var f = await fetch() else { return c }
        if isOldCopy(f) {
            try? await Task.sleep(nanoseconds: 6_000_000_000)
            if let n = await fetch(), (n.gen ?? "") > (f.gen ?? "") { f = n }
        }
        if var c, (c.gen ?? "") > (f.gen ?? "") {
            c.fetched = f.fetched // eldeki daha yeni: sunucunun eski kopyası onun yerine geçmesin
            f = c
        }
        // Bu arada konum değiştiyse eski konumun verisi yazılmasın
        let p1 = place()
        guard abs(p0.lat - p1.lat) < 0.005, abs(p0.lon - p1.lon) < 0.005 else { return nil }
        save(f)
        return f
    }

    private static func isOldCopy(_ d: HmData) -> Bool {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        guard let g = d.gen, let t = f.date(from: g) else { return false }
        return Date().timeIntervalSince(t) > 65 * 60
    }

    static func fetch() async -> HmData? {
        let p = place()
        let s = String(format: "https://havameridyen.com/api/v1/forecast?lat=%.2f&lon=%.2f&days=5&models=%@", locale: Locale(identifier: "en_US_POSIX"), p.lat, p.lon, models)
        guard let url = URL(string: s) else { return nil }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        do {
            let (body, resp) = try await URLSession.shared.data(for: req)
            guard (resp as? HTTPURLResponse)?.statusCode == 200,
                  let r = try JSONSerialization.jsonObject(with: body) as? [String: Any],
                  let d = summarize(r) else { return nil }
            // Bu arada konum değiştiyse eski konumun verisi yazılmasın
            let now = place()
            guard abs(now.lat - p.lat) < 0.005, abs(now.lon - p.lon) < 0.005 else { return nil }
            return d
        } catch {
            return nil
        }
    }

    // Yanıtın widget'ın kullandığı kısmı: saat, ortanca sıcaklık ve ortak durum; günlük min/maks ve günün durumu;
    // 3 saatlik dilimler (consensus.slots3)
    static func summarize(_ r: [String: Any]) -> HmData? {
        guard let time = r["time"] as? [String],
              let cons = r["consensus"] as? [String: Any],
              let hourly = cons["hourly"] as? [[String: Any]],
              let daily = cons["daily"] as? [[String: Any]] else { return nil }
        var h: [HmPoint] = []
        for i in 0..<min(time.count, hourly.count, keepHours) {
            let x = hourly[i]
            h.append(HmPoint(t: time[i], temp: val(x["temp"]), cond: x["cond"] as? [String: Any]))
        }
        var d: [HmDay] = []
        for x in daily {
            guard let date = x["date"] as? String else { continue }
            d.append(HmDay(date: date, max: val(x["temp_max"]), min: val(x["temp_min"]), mm: val(x["precip_total"]),
                           cond: x["cond"] as? [String: Any]))
        }
        var s: [HmPoint] = []
        for x in (cons["slots3"] as? [[String: Any]] ?? []).prefix(keepHours / 3) {
            s.append(HmPoint(t: x["start"] as? String ?? "", mm: val(x["precip"]), cond: x["cond"] as? [String: Any]))
        }
        return HmData(tz: r["timezone"] as? String ?? "Europe/Istanbul", fetched: Date().timeIntervalSince1970, h: h, d: d, s: s,
                      gen: r["generated_at"] as? String)
    }

    private static func val(_ p: Any?) -> Double? {
        guard let o = p as? [String: Any] else { return nil }
        return (o["v"] as? NSNumber)?.doubleValue
    }
}

// Saat ya da 3 saatlik dilim
struct HmPoint: Codable {
    var t: String
    var temp: Double?
    var mm: Double?
    var ic: String = ""
    var wet = false
    var text: String = ""
    var level: String = "na"

    init(t: String, temp: Double? = nil, mm: Double? = nil, cond: [String: Any]?) {
        self.t = t
        self.temp = temp
        self.mm = mm
        if let c = cond {
            ic = c["ic"] as? String ?? ""
            wet = c["wet"] as? Bool ?? false
            text = c["text"] as? String ?? ""
            level = c["level"] as? String ?? "na"
        }
    }

    var hour: Int { t.count >= 13 ? Int(t.dropFirst(11).prefix(2)) ?? 12 : 12 }
}

struct HmDay: Codable {
    var date: String
    var max: Double?
    var min: Double?
    var mm: Double?
    var ic: String = ""
    var wet = false
    var text: String = ""
    var level: String = "na"

    init(date: String, max: Double?, min: Double?, mm: Double?, cond: [String: Any]?) {
        self.date = date
        self.max = max
        self.min = min
        self.mm = mm
        if let c = cond {
            ic = c["ic"] as? String ?? ""
            wet = c["wet"] as? Bool ?? false
            text = c["text"] as? String ?? ""
            level = c["level"] as? String ?? "na"
        }
    }
}

struct HmData: Codable {
    var tz: String
    var fetched: TimeInterval // saniye (Unix)
    var h: [HmPoint]
    var d: [HmDay]
    var s: [HmPoint]
    var gen: String? // sunucunun tahmini hazırladığı an (ISO, UTC); büyük olan yenidir
}

// MARK: - Bir an için hazır görünüm verisi

/// Widget'ın belli bir anda göstereceği her şey (veri yoksa now == nil: "Veri bekleniyor" / "Veri eski").
struct HmSnapshot {
    let place: String
    let lat: Double
    let lon: Double
    let hasData: Bool
    let now: HmPoint?
    let today: HmDay?
    let curSlot: HmPoint? // içinde bulunulan 3 saatlik dilim
    let slots: [HmSlotView] // sonraki 5 (ya da daha çok) dilim
    let days: [HmDay] // bugünden başlayarak

    struct HmSlotView {
        let hour: Int
        let icon: String
        let temp: Double?
        let mm: Double?
        let wet: Bool
    }

    static func make(_ d: HmData?, at date: Date, place p: HmStore.Place, slotCount: Int = 6, dayCount: Int = 5) -> HmSnapshot {
        let sun = HmSun(lat: p.lat, lon: p.lon, date: date)
        guard let d, let i = nowIndex(d.h, tz: d.tz, at: date) else {
            return HmSnapshot(place: p.name, lat: p.lat, lon: p.lon, hasData: d != nil, now: nil, today: nil, curSlot: nil, slots: [], days: [])
        }
        let now = d.h[i]
        let day0 = d.d.firstIndex { now.t.hasPrefix($0.date) }
        let today = day0.map { d.d[$0] }
        let s0 = slotIndex(d.s, now: now.t)
        var slots: [HmSlotView] = []
        for k in 0..<slotCount {
            if let s0 {
                // 3 saatlik dilim (00, 03 … 21): ikon dilimin ortak durumu, sıcaklık dilim başının ortancası,
                // yağışlıysa altında modellerin 3 saatlik toplamlarının ortancası
                guard s0 + k < d.s.count else { break }
                let s = d.s[s0 + k]
                let hs = d.h.first { $0.t == s.t }
                slots.append(HmSlotView(hour: s.hour, icon: HmLook.look(ic: s.ic, wet: s.wet, hour: s.hour + 1, sun: sun).icon,
                                        temp: hs?.temp, mm: s.mm, wet: s.wet))
            } else {
                let j = i + 1 + 3 * k // eski sunucu yanıtı: saatlik dilimler
                guard j < d.h.count else { break }
                let s = d.h[j]
                slots.append(HmSlotView(hour: s.hour, icon: HmLook.look(ic: s.ic, wet: s.wet, hour: s.hour, sun: sun).icon,
                                        temp: s.temp, mm: nil, wet: false))
            }
        }
        var days: [HmDay] = []
        if let day0 {
            for k in day0..<min(d.d.count, day0 + dayCount) where d.d[k].max != nil { days.append(d.d[k]) }
        }
        return HmSnapshot(place: p.name, lat: p.lat, lon: p.lon, hasData: true, now: now, today: today,
                          curSlot: s0.map { d.s[$0] }, slots: slots, days: days)
    }

    // Şimdiki saatin sırası (yanıtın saat dilimiyle, "YYYY-MM-DDTHH:00"); veri bitmişse nil
    static func nowIndex(_ h: [HmPoint], tz: String, at date: Date) -> Int? {
        guard !h.isEmpty else { return nil }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: tz) ?? TimeZone(identifier: "Europe/Istanbul")
        f.dateFormat = "yyyy-MM-dd'T'HH':00'"
        let now = f.string(from: date)
        var best = -1
        for (i, x) in h.enumerated() {
            if x.t <= now { best = i } else { break }
        }
        if best < 0 { best = 0 } // veri gelecekte başlıyorsa ilk saat
        if best == h.count - 1 && !h[best].t.hasPrefix(String(now.prefix(13))) { return nil }
        return best
    }

    // İçinde bulunulan 3 saatlik dilim: başlangıcı "şimdi"den küçük ya da eşit son dilim
    static func slotIndex(_ s: [HmPoint], now: String) -> Int? {
        var best: Int?
        for (i, x) in s.enumerated() {
            if x.t <= now { best = i } else { break }
        }
        return best
    }
}

// MARK: - Biçim

enum HmFmt {
    private static let weekdays = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"]

    // Java Math.round ile aynı yuvarlama (−2,5 → −2)
    static func deg(_ v: Double?) -> String {
        guard let v, v.isFinite else { return "—" }
        return "\(Int((v + 0.5).rounded(.down)))°"
    }

    // Yağış miktarı: 10 mm altı tek ondalık ("0,7 mm"), üstü tam sayı ("28 mm"); 0,05 altı yazılmaz
    static func mm(_ v: Double?, prefix: String = "") -> String {
        guard let v, v.isFinite, v >= 0.05 else { return "" }
        let n = v < 9.95 ? String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), v).replacingOccurrences(of: ".", with: ",")
            : String(Int((v + 0.5).rounded(.down)))
        return prefix + n + " mm"
    }

    static func weekday(_ date: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: date) else { return "" }
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "UTC")!
        return weekdays[c.component(.weekday, from: d) - 1]
    }

    static func hhmm(_ t: String) -> String {
        t.count >= 16 ? String(t.dropFirst(11).prefix(5)) : ""
    }

    static func levelText(_ l: String) -> String {
        switch l {
        case "ok": return "hemfikir"
        case "partial": return "kısmen"
        case "split": return "ayrışıyor"
        default: return ""
        }
    }
}

// MARK: - Gün doğumu / batımı (lib/sun.js ve HmWidgets.java ile aynı NOAA denklemi; TSİ ondalık saat)

struct HmSun {
    let riseH: Double // -1 = bilinmiyor
    let setH: Double

    init(lat: Double, lon: Double, date: Date) {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: "Europe/Istanbul")!
        let n = c.ordinality(of: .day, in: .year, for: date) ?? 180
        riseH = HmSun.event(lat: lat, lon: lon, n: n, rise: true)
        setH = HmSun.event(lat: lat, lon: lon, n: n, rise: false)
    }

    private static func pmod(_ a: Double, _ m: Double) -> Double { (a.truncatingRemainder(dividingBy: m) + m).truncatingRemainder(dividingBy: m) }

    static func event(lat: Double, lon: Double, n: Int, rise: Bool) -> Double {
        let rad = Double.pi / 180, lngHour = lon / 15
        let t = Double(n) + ((rise ? 6 : 18) - lngHour) / 24
        let M = 0.9856 * t - 3.289
        let L = pmod(M + 1.916 * sin(M * rad) + 0.02 * sin(2 * M * rad) + 282.634, 360)
        var RA = pmod(atan(0.91764 * tan(L * rad)) / rad, 360)
        RA += (L / 90).rounded(.down) * 90 - (RA / 90).rounded(.down) * 90
        RA /= 15
        let sinDec = 0.39782 * sin(L * rad)
        let cosDec = cos(asin(sinDec))
        let cosH = (cos(90.833 * rad) - sinDec * sin(lat * rad)) / (cosDec * cos(lat * rad))
        if cosH > 1 || cosH < -1 { return -1 }
        let H = (rise ? 360 - acos(cosH) / rad : acos(cosH) / rad) / 15
        let T = H + RA - 0.06571 * t - 6.622
        let UT = pmod(T - lngHour, 24)
        return pmod(UT + 3, 24)
    }

    func isDay(_ h: Int) -> Bool {
        if riseH < 0 || setH < 0 { return h >= 6 && h < 20 }
        let x = Double(h) + 0.5 // dilimin ortası; lib/sun.js ile aynı
        return x >= riseH - 0.25 && x < setH + 0.25
    }

    func phase(_ h: Int) -> String {
        if riseH < 0 || setH < 0 { return h >= 8 && h <= 17 ? "day" : (h == 6 || h == 7) ? "dawn" : (h == 18 || h == 19) ? "dusk" : "night" }
        if !isDay(h) { return "night" }
        if Double(h) + 0.5 < riseH + 0.75 { return "dawn" }
        if Double(h) + 0.5 >= setH - 0.75 { return "dusk" }
        return "day"
    }
}

// MARK: - İkon ve gökyüzü: uygulamadaki condView ile aynı kural (src/icons.jsx; HmWidgets.look)

struct HmLook {
    let icon: String // Assets.xcassets imageset adı (scripts/gen_ios_widget_icons.mjs)
    let sky: String // HmSky anahtarı

    private static let wetIcons: [String: String] = [
        // Yağış 4 şiddet kademeli: T < 1 · L hafif · normal · H kuvvetli (lib/agreement.js INTENSITY)
        "rainT": "wx_rain_trace", "rainL": "wx_rain_light", "rainH": "wx_rain_strong",
        "showerT": "wx_shower_trace", "showerL": "wx_shower_light", "shower": "wx_rain_heavy", "showerH": "wx_shower_strong",
        "storm": "wx_storm", "stormH": "wx_storm_strong",
        "snowT": "wx_snow_trace", "snowL": "wx_snow_light", "snow": "wx_snow", "snowH": "wx_snow_strong",
        "snowshowerT": "wx_snowshower_trace", "snowshowerL": "wx_snowshower_light", "snowshower": "wx_snow_heavy",
        "snowshowerH": "wx_snowshower_strong",
        "mixT": "wx_mix_trace", "mixL": "wx_mix_light", "mix": "wx_mix", "mixH": "wx_mix_strong",
        "mixshowerT": "wx_mixshower_trace", "mixshowerL": "wx_mixshower_light", "mixshower": "wx_mixshower",
        "mixshowerH": "wx_mixshower_strong",
        "snowstorm": "wx_snow_storm", "snowstormH": "wx_snow_storm_strong",
    ]

    static func look(ic: String, wet: Bool, hour h: Int, sun: HmSun) -> HmLook {
        if ic.isEmpty { return HmLook(icon: "wx_cloud", sky: "nodata") }
        // Gece yağışlı, kapalı ve sisli gökyüzü de kararır (src/icons.jsx condView, "-n")
        let nt = sun.phase(h) == "night" ? "_n" : ""
        if wet {
            return HmLook(icon: wetIcons[ic] ?? "wx_rain", sky: (ic.hasPrefix("snow") ? "snow" : "rain") + nt)
        }
        let base = ic.hasSuffix("N") ? String(ic.dropLast()) : ic
        let ph = sun.phase(h)
        // Rüzgar: Fırtınamsı Rüzgar / Fırtına; zemin bulutlu gökyüzü
        if base == "windy" || base == "gale" {
            return HmLook(icon: base == "gale" ? "wx_gale" : "wx_windy", sky: ph + "_cloud")
        }
        // Sis / pus: zemin kapalı gökyüzü
        if base == "fog" { return HmLook(icon: "wx_fog", sky: "fog" + nt) }
        if base == "hazeC" { return HmLook(icon: "wx_haze_cloud", sky: "fog" + nt) }
        if base == "haze" { return HmLook(icon: sun.isDay(h) ? "wx_haze" : "wx_haze_night", sky: "fog" + nt) }
        let k: Int
        switch base {
        case "clear": k = 0
        case "few": k = 1
        case "part": k = 2
        case "over": k = 4
        default: k = 3
        }
        let night = ph == "night"
        let icon = k == 0 ? (night ? "wx_moon" : "wx_sun")
            : k == 1 ? (night ? "wx_moon_few" : "wx_sun_few")
            : k == 2 ? (night ? "wx_moon_cloud" : "wx_sun_cloud")
            : k == 3 ? "wx_cloud" : "wx_overcast"
        let sky = k == 4 ? "overcast" + nt : k <= 1 ? ph + "_clear" : ph + "_cloud"
        return HmLook(icon: icon, sky: sky)
    }

    /// Kilit ekranı (tek renk) için SF Symbol karşılığı
    static func symbol(ic: String, wet: Bool, hour h: Int, sun: HmSun) -> String {
        if ic.isEmpty { return "cloud" }
        let night = !sun.isDay(h)
        if wet {
            if ic.hasPrefix("storm") { return "cloud.bolt.rain.fill" }
            if ic.hasPrefix("snowstorm") { return "cloud.snow.fill" }
            if ic.hasPrefix("snow") { return "cloud.snow.fill" }
            if ic.hasPrefix("mix") { return "cloud.sleet.fill" }
            if ic.hasPrefix("shower") { return "cloud.heavyrain.fill" }
            if ic.hasSuffix("T") || ic.hasSuffix("L") { return "cloud.drizzle.fill" }
            return "cloud.rain.fill"
        }
        let base = ic.hasSuffix("N") ? String(ic.dropLast()) : ic
        switch base {
        case "windy", "gale": return "wind"
        case "fog": return "cloud.fog.fill"
        case "haze", "hazeC": return night ? "moon.haze.fill" : "sun.haze.fill"
        case "clear": return night ? "moon.stars.fill" : "sun.max.fill"
        case "few", "part": return night ? "cloud.moon.fill" : "cloud.sun.fill"
        case "over": return "smoke.fill"
        default: return "cloud.fill"
        }
    }
}
