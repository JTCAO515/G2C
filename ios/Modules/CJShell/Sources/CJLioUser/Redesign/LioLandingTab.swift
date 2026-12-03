import Foundation

/// The first tab on a cold launch. It uses the same local trip selection and phase as the trip home.
enum LioLandingTab {
    static func initial(phase: @autoclosure () -> LioTripPhase?,
                        flags: LioRedesignFlags = .current,
                        arguments: [String] = ProcessInfo.processInfo.arguments) -> LioTab {
        LioTab.initial(arguments: arguments, defaultTab: tabForPhase(phase(), enabled: flags[.landingTab]))
    }

    private static func tabForPhase(_ phase: @autoclosure () -> LioTripPhase?, enabled: Bool) -> LioTab {
        guard enabled, let phase = phase() else { return .chat }
        switch phase {
        case .beforeTrip: return .chat
        case .arrivalDay, .inChina, .departureDay, .ended: return .trips
        }
    }

    @MainActor static func tripPhase(store: LioTripHomeStore?, plans: [LioPlanSummary], now: Date = .now) -> LioTripPhase {
        #if os(iOS) && DEBUG
        if LioTripHomePreview.requested { return LioTripHomePreview.landingPhase }
        #endif

        let model = LioTripHomeModel(store: store)
        return LioTripChecklist(.init(now: now, profile: model.profile, plans: plans,
                                      endedPlanIDs: model.endedPlanIDs)).phase
    }
}
