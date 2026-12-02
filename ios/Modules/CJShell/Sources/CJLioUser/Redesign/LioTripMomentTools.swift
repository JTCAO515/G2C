#if os(iOS)
import SwiftUI

private struct LioTripSuggestionToolsKey: EnvironmentKey {
    static let defaultValue: (@MainActor () -> Set<LioTool>)? = nil
}

extension EnvironmentValues {
    var lioTripSuggestionTools: (@MainActor () -> Set<LioTool>)? {
        get { self[LioTripSuggestionToolsKey.self] }
        set { self[LioTripSuggestionToolsKey.self] = newValue }
    }
}

struct LioTripMomentTools: View {
    let phase: LioTripPhase
    let now: Date
    let timeZone: TimeZone
    let language: LioLanguage
    @Environment(\.lioTripSuggestionTools) private var availableTools
    @Environment(LioRouter.self) private var router: LioRouter?

    var body: some View {
        if phase != .ended, let router, router.toolsShown, let availableTools {
            LioToolSuggestionRow(stage: phase.stage, hour: LioTripDay.gregorian(timeZone).component(.hour, from: now),
                                 available: availableTools(), language: language) { route in
                router.open(route)
            }
            .accessibilityIdentifier("lio.trip-home.moment-tools")
        }
    }
}

extension View {
    @ViewBuilder func lioTripNowTypeface(_ role: LioTheme.Typeface, legacy: Font) -> some View {
        if LioRedesignFlags.current[.tripHome] {
            lioTypeface(role)
        } else {
            font(legacy)
        }
    }
}
#endif

extension LioTripNow {
    var hasNextStop: Bool {
        if case .today(_, .some, _) = self { return true }
        return false
    }
}
