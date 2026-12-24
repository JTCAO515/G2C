#if os(iOS) && canImport(WidgetKit) && canImport(ActivityKit)
import CJLioUser
import SwiftUI
import WidgetKit

/// Entry point template for the `space.go2china.app.widgets` Widget Extension target.
/// Deliberately kept outside `ios/CJProbeApp.xcodeproj/project.pbxproj` until JT registers
/// the App ID and Provisioning Profile (see `docs/release/live-activity-signing-checklist.md`).
@available(iOS 17.0, *)
@main
struct G2CWidgetsBundle: WidgetBundle {
    var body: some Widget {
        LioJourneyLiveActivityWidget()
    }
}
#endif
