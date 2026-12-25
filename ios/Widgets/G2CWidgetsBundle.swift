#if os(iOS) && canImport(WidgetKit) && canImport(ActivityKit)
import CJLioLiveActivity
import SwiftUI
import WidgetKit

/// Entry point for the `space.go2china.app.widgets` Widget Extension target.
/// Links the lightweight, extension-safe `CJLioLiveActivity` library (zero `UIApplication.shared`,
/// zero app resources) so ActivityKit shares the exact `CJLioLiveActivity.LioJourneyActivityAttributes`
/// type identity with `CJProbeApp`.
@available(iOS 17.0, *)
@main
struct G2CWidgetsBundle: WidgetBundle {
    var body: some Widget {
        LioJourneyLiveActivityWidget()
    }
}
#endif
