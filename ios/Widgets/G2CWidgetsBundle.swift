#if os(iOS) && canImport(WidgetKit) && canImport(ActivityKit)
import CJLioLiveActivity
import SwiftUI
import WidgetKit

/// Entry point for the `space.go2china.app.widgets` Widget Extension target.
/// Statically links the lightweight, extension-safe `CJLioLiveActivity` library so:
/// 1. ActivityKit shares the exact `CJLioLiveActivity.LioJourneyActivityAttributes` type identity
///    with `CJProbeApp`, and
/// 2. `appintentsmetadataprocessor` automatically includes all `CJLioLiveActivity` App Intents
///    metadata inside `G2CWidgets.appex/Metadata.appintents` with zero duplicate-package warnings.
///
/// On iOS 18+, dispatches to `G2CWidgetsBundle18` so Live Activities gain Apple Watch Smart Stack
/// `.supplementalActivityFamilies([.small])` mirroring alongside Control Center / Lock Screen /
/// Action Button `ControlWidget`s without duplicating the `ActivityConfiguration` registration.
@main
enum G2CWidgetsExtensionLauncher {
    static func main() {
        if #available(iOS 18.0, *) {
            G2CWidgetsBundle18.main()
        } else {
            G2CWidgetsBundle.main()
        }
    }
}

@available(iOS 17.0, *)
struct G2CWidgetsBundle: WidgetBundle {
    var body: some Widget {
        LioJourneyLiveActivityWidget()
        LioQuickLaunchWidget()
    }
}

@available(iOS 18.0, *)
struct G2CWidgetsBundle18: WidgetBundle {
    var body: some Widget {
        LioJourneyLiveActivitySmartStackWidget()
        LioQuickLaunchWidget()
        LioScanMenuControlWidget()
        LioFaceToFaceControlWidget()
        LioHotelDriverCardControlWidget()
    }
}
#endif
