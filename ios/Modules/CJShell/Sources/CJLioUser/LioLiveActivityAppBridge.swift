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
    case nextStop
    case transit
    case visaStay

    public init?(url: URL) {
        guard let normalized = LioLiveActivityDeepLink.validated(url) else {
            return nil
        }
        switch normalized {
        case LioLiveActivityDeepLink.driverCard:
            self = .driverCard
        case LioLiveActivityDeepLink.nextStop:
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
        case .nextStop: LioLiveActivityDeepLink.nextStop
        case .transit: LioLiveActivityDeepLink.transitCountdown
        case .visaStay: LioLiveActivityDeepLink.visaStayCountdown
        }
    }
}

/// Holds a validated Live Activity deep link across cold or warm launch until the signed-in Trips screen handles it.
@MainActor @Observable
public final class LioLiveActivityRoute {
    public static let shared = LioLiveActivityRoute()
    public private(set) var pending: LioLiveActivityDestination?

    public init() {}

    /// Validates `url` through `LioLiveActivityDeepLink.validated(_:)` before accepting it.
    /// Query items, fragments, userinfo, ports, and non-allowlisted paths are rejected without reading them.
    @discardableResult
    public func open(_ url: URL) -> Bool {
        guard let destination = LioLiveActivityDestination(url: url) else {
            return false
        }
        pending = destination
        return true
    }

    public func take() -> LioLiveActivityDestination? {
        defer { pending = nil }
        return pending
    }

    public func clear() {
        pending = nil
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

        // 2. Arrival, departure, or eve-of-departure with a valid flight/HSR code.
        let isTransitPhase: Bool = switch phase {
        case .arrivalDay, .departureDay: true
        case .beforeTrip(let daysToGo): (daysToGo ?? Int.max) <= 1
        case .inChina, .ended: false
        }
        if isTransitPhase,
           let transitModel = arrivalTransitNumber.flatMap({ LioFlightyTransitModel.infer(id: "arrival", description: $0) }),
           let validatedCode = LioLiveActivityPrivacyGuard.validatedTransitCode(transitModel.code) {
            let title = cleanedCity(cityName) ?? LioLiveActivityCopy.kindLabel(.transitCountdown, language: language)
            let subtitle: String? = switch phase {
            case .arrivalDay: language.text("Arrival today", "今日抵达")
            case .departureDay: language.text("Departure today", "今日离境")
            case .beforeTrip: language.text("Departure tomorrow", "明日出发")
            case .inChina, .ended: nil
            }
            let countdown: String = switch phase {
            case .arrivalDay, .departureDay: language.text("Today", "今天")
            case .beforeTrip(let daysToGo): daysToGo == 0 ? language.text("Today", "今天") : "1d"
            case .inChina, .ended: ""
            }
            let progress: Double = switch phase {
            case .arrivalDay, .departureDay: 0.5
            case .beforeTrip: 0.15
            case .inChina, .ended: 0
            }
            return LioJourneyLiveActivitySnapshot.redacted(
                kind: .transitCountdown,
                primaryTitle: title,
                secondarySubtitle: subtitle,
                transitCode: validatedCode,
                progress: progress,
                countdownLabel: countdown,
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
