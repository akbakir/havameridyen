// Uygulamadan iOS widget'larına köprü (src/widget.js; Android karşılığı HmWidgetPlugin.java). Uygulamada konum
// değişince setPlace çağrılır: konum App Group'a yazılır, konum gerçekten değiştiyse eski veri silinir ve widget'lar
// yeniden çizilir (widget yeni konumun verisini kendisi çeker: HavameridyenWidget/HmModel.swift).

import Capacitor
import Foundation
import WidgetKit

@objc(HmWidgetPlugin)
public class HmWidgetPlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "HmWidgetPlugin"
    public let jsName = "HmWidget"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "setPlace", returnType: CAPPluginReturnPromise),
    ]

    // HavameridyenWidget/HmModel.swift HmStore ile aynı
    private static let group = "group.com.havameridyen.app"

    @objc func setPlace(_ call: CAPPluginCall) {
        guard let lat = call.getDouble("lat"), let lon = call.getDouble("lon") else {
            call.reject("lat ve lon gerekli")
            return
        }
        guard let d = UserDefaults(suiteName: HmWidgetPlugin.group) else {
            call.reject("App Group yok")
            return
        }
        let name = call.getString("name") ?? ""
        let key = String(format: "%.2f,%.2f", locale: Locale(identifier: "en_US_POSIX"), lat, lon)
        let old = d.object(forKey: "place_lat") == nil ? "" :
            String(format: "%.2f,%.2f", locale: Locale(identifier: "en_US_POSIX"), d.double(forKey: "place_lat"), d.double(forKey: "place_lon"))
        let changed = key != old
        let oldName = d.string(forKey: "place_name")
        d.set(name.isEmpty ? "Konum" : name, forKey: "place_name")
        d.set(lat, forKey: "place_lat")
        d.set(lon, forKey: "place_lon")
        if changed { d.removeObject(forKey: "data") }
        if changed || oldName != d.string(forKey: "place_name") {
            WidgetCenter.shared.reloadAllTimelines()
        }
        call.resolve()
    }
}
