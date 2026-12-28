#if os(iOS) && canImport(AppIntents)
import AppIntents
import CJLioUser

/// Registers Go2China's 3 high-frequency zero-PII on-site App Shortcuts directly in the host app
/// target so Siri, Spotlight, Action Button, and `appintentsnltrainingprocessor` extract and index
/// all voice phrases inside `CJProbeApp.app/Metadata.appintents`.
@available(iOS 17.0, *)
struct G2CAppShortcutsProvider: AppShortcutsProvider {
    static let shortcutTileColor: ShortcutTileColor = .red

    static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: LioScanMenuIntent(),
            phrases: [
                "Scan menu with \(.applicationName)",
                "Translate menu in \(.applicationName)",
                "用\(.applicationName)拍菜单"
            ],
            shortTitle: "Scan Menu",
            systemImageName: "camera.viewfinder"
        )
        AppShortcut(
            intent: LioFaceToFaceIntent(),
            phrases: [
                "Start face to face in \(.applicationName)",
                "Interpret with \(.applicationName)",
                "用\(.applicationName)面对面同传"
            ],
            shortTitle: "Face to Face",
            systemImageName: "person.2.wave.2"
        )
        AppShortcut(
            intent: LioReturnHotelDriverCardIntent(),
            phrases: [
                "Show hotel driver card in \(.applicationName)",
                "Show my hotel card in \(.applicationName)",
                "用\(.applicationName)打开回酒店司机卡"
            ],
            shortTitle: "Hotel Driver Card",
            systemImageName: "car.fill"
        )
    }
}

@available(iOS 17.0, *)
struct G2CAppIntentsPackage: AppIntentsPackage {
    static var includedPackages: [any AppIntentsPackage.Type] {
        [LioAppIntentsPackage.self]
    }
}
#endif
