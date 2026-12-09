import Foundation

/// The first tab on a cold launch. It uses the same local trip selection and phase as the trip home.
enum LioLandingTab {
    /// What the cold launch needs to know about the trip on this device.
    struct Trip: Equatable, Sendable {
        let phase: LioTripPhase
        /// A trip profile or a saved plan that has not ended (`LioTripChecklist.hasTrip`).
        let hasTrip: Bool
    }

    static func initial(phase: @autoclosure () -> LioTripPhase?,
                        flags: LioRedesignFlags = .current,
                        arguments: [String] = ProcessInfo.processInfo.arguments) -> LioTab {
        LioTab.initial(arguments: arguments, defaultTab: tabForPhase(phase(), enabled: flags[.landingTab]))
    }

    /// #2711: with `RDLandingTrip` on, any trip on this device (before it starts too) opens the trip tab and only
    /// a device without a trip opens chat. With it off this is the phase rule above.
    static func initial(trip: @autoclosure () -> Trip?,
                        flags: LioRedesignFlags = .current,
                        arguments: [String] = ProcessInfo.processInfo.arguments) -> LioTab {
        guard flags[.landingTrip] else { return initial(phase: trip()?.phase, flags: flags, arguments: arguments) }
        return LioTab.initial(arguments: arguments, defaultTab: trip()?.hasTrip == true ? .trips : .chat)
    }

    private static func tabForPhase(_ phase: @autoclosure () -> LioTripPhase?, enabled: Bool) -> LioTab {
        guard enabled, let phase = phase() else { return .chat }
        switch phase {
        case .beforeTrip: return .chat
        case .arrivalDay, .inChina, .departureDay, .ended: return .trips
        }
    }

    @MainActor static func trip(store: LioTripHomeStore?, plans: [LioPlanSummary], now: Date = .now) -> Trip {
        #if os(iOS) && DEBUG
        if LioTripHomePreview.requested { return LioTripHomePreview.landingTrip }
        #endif

        let model = LioTripHomeModel(store: store)
        let checklist = LioTripChecklist(.init(now: now, profile: model.profile, plans: plans,
                                               endedPlanIDs: model.endedPlanIDs))
        return Trip(phase: checklist.phase, hasTrip: checklist.hasTrip)
    }
}
