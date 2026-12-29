@_exported import CJLioLiveActivity
import Foundation
import Observation
import SwiftUI

// MARK: - Feature Flag

/// Build-time feature flag reader for `G2CLiveActivityEnabled` (`G2C_LIVE_ACTIVITY_ENABLED`).
/// Strictly fail-closed: only the exact string `"YES"` enables starting or updating Live Activities.
/// Sign-out and account-deletion cleanup always dismiss active cards even when this flag is off.
public enum LioLiveActivityFeature {
    public static let infoKey = "G2CLiveActivityEnabled"

    public static func enabled(infoValue: Any?) -> Bool {
        (infoValue as? String) == "YES"
    }

    public static var enabledInBuild: Bool {
        enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey))
    }
}

// MARK: - Allowlisted Deep-Link Destination & Pending Route

/// Strictly allowlisted parameter-free destinations reachable from Lock Screen & Dynamic Island taps.
public nonisolated enum LioLiveActivityDestination: Equatable, Hashable, Sendable {
    case driverCard
    case layoverTurnback
    case nextStop
    case transit
    case visaStay

    public init?(url: URL) {
        guard let normalized = LioLiveActivityDeepLink.validated(url) else {
            return nil
        }
        switch normalized {
        case LioLiveActivityDeepLink.driverCard,
             LioLiveActivityDeepLink.pickupArrival:
            self = .driverCard
        case LioLiveActivityDeepLink.layoverTurnback:
            self = .layoverTurnback
        case LioLiveActivityDeepLink.nextStop, LioLiveActivityDeepLink.attractionEntry:
            self = .nextStop
        case LioLiveActivityDeepLink.transitCountdown:
            self = .transit
        case LioLiveActivityDeepLink.visaStayCountdown:
            self = .visaStay
        default:
            return nil
        }
    }

    public var url: URL {
        switch self {
        case .driverCard: LioLiveActivityDeepLink.driverCard
        case .layoverTurnback: LioLiveActivityDeepLink.layoverTurnback
        case .nextStop: LioLiveActivityDeepLink.nextStop
        case .transit: LioLiveActivityDeepLink.transitCountdown
        case .visaStay: LioLiveActivityDeepLink.visaStayCountdown
        }
    }
}

/// Holds a validated Live Activity deep link (and any foreground AppIntent quick action handoff)
/// across cold or warm launch until the signed-in screen handles it.
@MainActor @Observable
public final class LioLiveActivityRoute {
    public static let shared = LioLiveActivityRoute(
        interactiveStore: .shared,
        observeForegroundActivation: true
    )

    public private(set) var pending: LioLiveActivityDestination?
    /// Preserves the exact normalized allowlisted URL (e.g., distinguishing `attraction-entry` or `pickup-arrival`).
    public private(set) var pendingURL: URL?
    /// Pending zero-PII quick action captured from Action Button / ControlWidget / Widget / Siri.
    public private(set) var pendingQuickAction: LioQuickActionKind?

    @ObservationIgnored private let interactiveStore: LioLiveActivityInteractiveStore?
    @ObservationIgnored private var quickActionHandler: (@MainActor (LioQuickActionKind) -> Bool)?
    #if os(iOS)
    @ObservationIgnored private let observerBox = ForegroundObserverBox()

    private final class ForegroundObserverBox: @unchecked Sendable {
        private var token: NSObjectProtocol?

        func store(_ token: NSObjectProtocol) {
            clear()
            self.token = token
        }

        func clear() {
            if let token {
                NotificationCenter.default.removeObserver(token)
                self.token = nil
            }
        }

        deinit {
            clear()
        }
    }
    #endif

    public init(
        interactiveStore: LioLiveActivityInteractiveStore? = nil,
        observeForegroundActivation: Bool = false
    ) {
        self.interactiveStore = interactiveStore
        #if os(iOS)
        if observeForegroundActivation {
            observerBox.store(
                NotificationCenter.default.addObserver(
                    forName: UIApplication.didBecomeActiveNotification,
                    object: nil,
                    queue: .main
                ) { [weak self] _ in
                    MainActor.assumeIsolated {
                        _ = self?.consumePendingQuickActionFromSharedStore()
                    }
                }
            )
        }
        #endif
    }

    /// Registers an optional in-app handler for `.scanMenu` / `.faceToFace` quick actions.
    public func bindQuickActionHandler(_ handler: (@MainActor (LioQuickActionKind) -> Bool)?) {
        quickActionHandler = handler
        if let queued = pendingQuickAction, let handler, handler(queued) {
            pendingQuickAction = nil
        }
    }

    /// Validates `url` through `LioLiveActivityDeepLink.validated(_:)` before accepting it.
    /// Query items, fragments, userinfo, ports, and non-allowlisted paths are rejected without reading them.
    @discardableResult
    public func open(_ url: URL) -> Bool {
        guard let normalized = LioLiveActivityDeepLink.validated(url),
              let destination = LioLiveActivityDestination(url: normalized) else {
            return false
        }
        pending = destination
        pendingURL = normalized
        return true
    }

    /// Consumes a pending quick action recorded in the App Group shared store by ControlWidget,
    /// Action Button, Home/Lock Screen Widget, or Siri and routes it end-to-end.
    @discardableResult
    public func consumePendingQuickActionFromSharedStore() -> LioQuickActionKind? {
        guard let envelope = interactiveStore?.consumePendingQuickAction() else {
            return nil
        }
        return routeQuickAction(envelope.action)
    }

    /// Routes a validated zero-PII `LioQuickActionKind` into the active app surface.
    @discardableResult
    public func routeQuickAction(_ action: LioQuickActionKind) -> LioQuickActionKind {
        switch action {
        case .returnHotelDriverCard:
            _ = open(LioLiveActivityDeepLink.driverCard)
            pendingQuickAction = nil
        case .scanMenu, .faceToFace:
            if let quickActionHandler, quickActionHandler(action) {
                pendingQuickAction = nil
            } else {
                pendingQuickAction = action
            }
        }
        return action
    }

    public func take() -> LioLiveActivityDestination? {
        defer {
            pending = nil
            pendingURL = nil
        }
        return pending
    }

    public func takeQuickAction() -> LioQuickActionKind? {
        defer { pendingQuickAction = nil }
        return pendingQuickAction
    }

    /// Clears pending routes AND synchronously purges the App Group widget/intent store + reloads timelines.
    public func clear() {
        pending = nil
        pendingURL = nil
        pendingQuickAction = nil
        interactiveStore?.clearAll()
        LioTransitFlashPinnedTerminalStore.shared.clear()
    }
}

/// Bridges zero-PII AppIntent quick actions (`LioQuickActionKind`) into in-app tool routes
/// and clears App Group intent/widget caches on sign-out or account deletion.
@MainActor
public enum LioAppIntentRouteBridge {
    internal static func toolRoute(for action: LioQuickActionKind) -> LioRoute? {
        switch action {
        case .scanMenu:
            LioRoute(tool: .menuOrder)
        case .faceToFace:
            LioRoute(tool: .faceToFace)
        case .returnHotelDriverCard:
            LioRoute(tool: .returnHotel)
        }
    }

    /// Consumes a pending quick action recorded by Action Button / ControlWidget / Widget / Siri
    /// and dispatches it to the appropriate in-app route without exposing PII.
    @discardableResult
    internal static func consumePendingAction(
        store: LioLiveActivityInteractiveStore = .shared,
        router: LioRouter,
        liveActivityRoute: LioLiveActivityRoute = .shared
    ) -> LioQuickActionKind? {
        guard let pending = store.consumePendingQuickAction() else { return nil }
        switch pending.action {
        case .scanMenu, .faceToFace:
            if let route = toolRoute(for: pending.action) {
                _ = router.open(route)
            }
        case .returnHotelDriverCard:
            _ = liveActivityRoute.open(LioLiveActivityDeepLink.driverCard)
        }
        return pending.action
    }

    /// Public entry point for app hosts to drain pending AppIntent quick actions into `LioLiveActivityRoute`.
    @discardableResult
    public static func drainPendingQuickAction(
        into liveActivityRoute: LioLiveActivityRoute = .shared
    ) -> LioQuickActionKind? {
        liveActivityRoute.consumePendingQuickActionFromSharedStore()
    }

    /// Purges App Group quick-action & Live Activity state and reloads WidgetKit timelines
    /// on sign-out or account deletion.
    public static func clearSharedSurfaces(store: LioLiveActivityInteractiveStore = .shared) {
        store.clearAll()
    }
}

// MARK: - SwiftUI Environment Key

private struct LioJourneyLiveActivityControllerKey: EnvironmentKey {
    static let defaultValue: LioJourneyLiveActivityController? = nil
}

public extension EnvironmentValues {
    var lioJourneyLiveActivityController: LioJourneyLiveActivityController? {
        get { self[LioJourneyLiveActivityControllerKey.self] }
        set { self[LioJourneyLiveActivityControllerKey.self] = newValue }
    }
}

// MARK: - Journey State -> Zero-PII Live Activity Snapshot Builder

/// Projects real journey state into a sanitized, zero-PII `LioJourneyLiveActivitySnapshot`.
/// Always constructs via `LioJourneyLiveActivitySnapshot.redacted(...)` so sensitive strings
/// (rooms, phones, passports, order codes, names, allergies) are stripped fail-closed.
enum LioLiveActivitySnapshotBuilder {
    static func build(
        phase: LioTripPhase,
        cityName: String?,
        nextStopNameZH: String?,
        nextStopNameEN: String?,
        nextStopTime: String?,
        minutesUntilNextStop: Int?,
        arrivalTransitNumber: String?,
        departureTransitNumber: String? = nil,
        intercityTransitNumber: String? = nil,
        stayCountdown: LioVisaStayCountdownState?,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot? {
        if case .ended = phase {
            return nil
        }

        let rawStayDays = stayCountdown?.remainingDays ?? 0

        // 1. Overdue stay always escalates to the urgent visa-stay card.
        if let stayCountdown, stayCountdown.urgency == .overdue {
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .visaStayCountdown,
                primaryTitle: stayCountdown.policy.title(language),
                secondarySubtitle: stayCountdown.lastAllowedDay.description,
                progress: 1,
                countdownLabel: "",
                rawRemainingStayDays: stayCountdown.remainingDays,
                language: language,
                deepLinkURL: LioLiveActivityDeepLink.visaStayCountdown,
                updatedAt: now
            )
        }

        // 2. Direction-bound transit countdown (P03):
        //    - `.arrivalDay` / eve of arrival: ONLY `arrivalTransitNumber`.
        //    - `.inChina`: ONLY today's `intercityTransitNumber`.
        //    - `.departureDay`: ONLY `departureTransitNumber` (NEVER borrow `arrivalTransitNumber`).
        let transitCandidate: (id: String, raw: String?, subtitle: String, countdown: String, progress: Double)? = {
            switch phase {
            case .arrivalDay:
                return ("arrival", arrivalTransitNumber, LioLiveActivityCopy.arrivalToday(language),
                        LioLiveActivityCopy.todayLabel(language), 0.5)
            case .beforeTrip(let daysToGo) where (daysToGo ?? Int.max) <= 1:
                let countdown = daysToGo == 0 ? LioLiveActivityCopy.todayLabel(language) : "1d"
                return ("arrival", arrivalTransitNumber, LioLiveActivityCopy.departureTomorrow(language),
                        countdown, 0.15)
            case .inChina:
                guard intercityTransitNumber != nil else { return nil }
                return ("intercity", intercityTransitNumber, LioLiveActivityCopy.intercityToday(language),
                        LioLiveActivityCopy.todayLabel(language), 0.5)
            case .departureDay:
                guard departureTransitNumber != nil else { return nil }
                return ("departure", departureTransitNumber, LioLiveActivityCopy.departureToday(language),
                        LioLiveActivityCopy.todayLabel(language), 0.5)
            case .beforeTrip, .ended:
                return nil
            }
        }()
        if let candidate = transitCandidate,
           let transitModel = candidate.raw.flatMap({ LioFlightyTransitModel.infer(id: candidate.id, description: $0) }),
           let validatedCode = LioLiveActivityPrivacyGuard.validatedTransitCode(transitModel.code) {
            let title = cleanedCity(cityName) ?? LioLiveActivityCopy.kindLabel(.transitCountdown, language: language)
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .transitCountdown,
                primaryTitle: title,
                secondarySubtitle: candidate.subtitle,
                transitCode: validatedCode,
                progress: candidate.progress,
                countdownLabel: candidate.countdown,
                rawRemainingStayDays: rawStayDays,
                language: language,
                deepLinkURL: LioLiveActivityDeepLink.transitCountdown,
                updatedAt: now
            )
        }

        // 3. Active next stop on today's itinerary.
        let zh = nextStopNameZH?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let en = nextStopNameEN?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let primaryStop: String
        let secondaryStop: String?
        if language == .chinese {
            primaryStop = zh.isEmpty ? en : zh
            secondaryStop = (!en.isEmpty && en != primaryStop) ? en : nil
        } else {
            primaryStop = en.isEmpty ? zh : en
            secondaryStop = (!zh.isEmpty && zh != primaryStop) ? zh : nil
        }
        if !primaryStop.isEmpty {
            let countdown = shortStopCountdown(minutesAway: minutesUntilNextStop, time: nextStopTime)
            let progress = nextStopProgress(minutesAway: minutesUntilNextStop)
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .nextStop,
                primaryTitle: primaryStop,
                secondarySubtitle: secondaryStop,
                progress: progress,
                countdownLabel: countdown,
                rawRemainingStayDays: rawStayDays,
                language: language,
                deepLinkURL: LioLiveActivityDeepLink.driverCard,
                updatedAt: now
            )
        }

        // 4. Configured visa-free / 240h stay countdown card.
        if let stayCountdown {
            let maxDays = max(1, stayCountdown.policy.maxStayDays)
            let elapsed = Double(max(0, maxDays - max(0, stayCountdown.remainingDays)))
            let progress = stayCountdown.urgency == .upcoming ? 0 : (elapsed / Double(maxDays))
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .visaStayCountdown,
                primaryTitle: stayCountdown.policy.title(language),
                secondarySubtitle: stayCountdown.lastAllowedDay.description,
                progress: progress,
                countdownLabel: "",
                rawRemainingStayDays: stayCountdown.remainingDays,
                language: language,
                deepLinkURL: LioLiveActivityDeepLink.visaStayCountdown,
                updatedAt: now
            )
        }

        return nil
    }

    /// Builds a zero-PII official venue timed-entry Live Activity snapshot (`attractionEntry`).
    /// Strictly strips any passport numbers, guest names, confirmation/order codes, phones, or medical PII.
    static func buildAttractionEntry(
        venueNameZH: String,
        venueNameEN: String,
        gateHint: String? = nil,
        minutesUntilEntry: Int?,
        entryTimeLabel: String? = nil,
        stayCountdown: LioVisaStayCountdownState? = nil,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot {
        let zh = venueNameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let en = venueNameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        let primary = language == .chinese ? (zh.isEmpty ? en : zh) : (en.isEmpty ? zh : en)
        let fallbackSub = language == .chinese ? (en.isEmpty ? nil : en) : (zh.isEmpty ? nil : zh)
        let subtitle = gateHint?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
            ? gateHint
            : fallbackSub
        return LioJourneyLiveActivitySnapshot.redacted(
            kind: .attractionEntry,
            primaryTitle: primary,
            secondarySubtitle: subtitle,
            progress: nextStopProgress(minutesAway: minutesUntilEntry),
            countdownLabel: shortStopCountdown(minutesAway: minutesUntilEntry, time: entryTimeLabel),
            rawRemainingStayDays: stayCountdown?.remainingDays ?? 0,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.attractionEntry,
            updatedAt: now
        )
    }

    /// Builds a zero-PII airport / station pickup waiting Live Activity snapshot (`pickupArrival`).
    /// Strictly strips driver phone numbers, passenger full names, confirmation codes, rooms, and order IDs.
    static func buildPickupArrival(
        hubNameZH: String,
        hubNameEN: String,
        meetingPointHint: String? = nil,
        flightOrTrainCode: String? = nil,
        freeWaitRemainingMinutes: Int?,
        stayCountdown: LioVisaStayCountdownState? = nil,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot {
        let zh = hubNameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let en = hubNameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        let primary = language == .chinese ? (zh.isEmpty ? en : zh) : (en.isEmpty ? zh : en)
        let fallbackSub = language == .chinese ? (en.isEmpty ? nil : en) : (zh.isEmpty ? nil : zh)
        let subtitle = meetingPointHint?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
            ? meetingPointHint
            : fallbackSub
        let progress: Double = {
            guard let remaining = freeWaitRemainingMinutes else { return 0.35 }
            let clamped = min(max(Double(remaining), 0), 90)
            return 1 - (clamped / 90)
        }()
        return LioJourneyLiveActivitySnapshot.redacted(
            kind: .pickupArrival,
            primaryTitle: primary,
            secondarySubtitle: subtitle,
            transitCode: flightOrTrainCode,
            progress: progress,
            countdownLabel: shortStopCountdown(minutesAway: freeWaitRemainingMinutes, time: nil),
            rawRemainingStayDays: stayCountdown?.remainingDays ?? 0,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.pickupArrival,
            updatedAt: now
        )
    }

    /// Builds a strictly zero-PII layover return-to-airport turnback redline snapshot (`layoverTurnback`).
    /// Carries ONLY airport/terminal code, Chinese terminal label, and turnback countdown (zero passport/PNR/name).
    static func buildLayoverTurnback(
        hubCode: String,
        terminalCode: String,
        terminalNameZH: String,
        turnbackClockLabel: String,
        minutesUntilTurnback: Int?,
        language: LioLanguage,
        now: Date = .now
    ) -> LioJourneyLiveActivitySnapshot {
        let cleanHub = LioLiveActivityPrivacyGuard.stripPII(hubCode.uppercased(), maxLength: 8)
        let cleanTerm = LioLiveActivityPrivacyGuard.stripPII(terminalCode, maxLength: 8)
        let titleCandidate = cleanTerm.isEmpty ? cleanHub : "\(cleanHub) \(cleanTerm)"
        let safeZH = LioLiveActivityPrivacyGuard.stripPII(
            terminalNameZH,
            maxLength: LioJourneyLiveActivitySnapshot.maxSecondarySubtitleLength
        )
        let safeClock = LioLiveActivityPrivacyGuard.stripPII(turnbackClockLabel, maxLength: 16)
        let countdown: String = {
            if let mins = minutesUntilTurnback {
                let short = shortStopCountdown(minutesAway: mins, time: safeClock)
                return safeClock.isEmpty ? short : "\(safeClock) · \(short)"
            }
            return safeClock
        }()
        let progress: Double = {
            guard let mins = minutesUntilTurnback else { return 0.5 }
            let clamped = min(max(Double(mins), 0), 360)
            return 1 - (clamped / 360)
        }()
        let targetEpoch: TimeInterval? = minutesUntilTurnback.map { mins in
            now.addingTimeInterval(TimeInterval(max(0, mins) * 60)).timeIntervalSince1970
        }
        return LioJourneyLiveActivitySnapshot.redacted(
            kind: .layoverTurnback,
            primaryTitle: titleCandidate.isEmpty ? LioLiveActivityCopy.kindLabel(.layoverTurnback, language: language) : titleCandidate,
            secondarySubtitle: safeZH.isEmpty ? nil : safeZH,
            transitCode: nil,
            progress: progress,
            countdownTargetEpoch: targetEpoch,
            countdownLabel: countdown,
            rawRemainingStayDays: 0,
            language: language,
            deepLinkURL: LioLiveActivityDeepLink.layoverTurnback,
            updatedAt: now
        )
    }

    private static func cleanedCity(_ cityName: String?) -> String? {
        guard let trimmed = cityName?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        return trimmed
    }

    private static func shortStopCountdown(minutesAway: Int?, time: String?) -> String {
        if let minutesAway {
            let clamped = max(0, minutesAway)
            if clamped == 0 { return "Now" }
            if clamped < 60 { return "\(clamped)m" }
            let hours = clamped / 60
            return "\(hours)h"
        }
        return time?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
    }

    private static func nextStopProgress(minutesAway: Int?) -> Double {
        guard let minutesAway else { return 0.25 }
        let clamped = min(max(Double(minutesAway), 0), 180)
        return 1 - (clamped / 180)
    }
}
