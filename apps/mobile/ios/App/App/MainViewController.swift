// Capacitor köprüsü + uygulamaya özel yerel eklentiler (Capacitor 8'de yerel eklenti burada kaydedilir).
import Capacitor
import UIKit

class MainViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(HmWidgetPlugin())
    }
}
