import Foundation

// MARK: - Anti-Fatigue Throttling State Machine (Spec §8.2)

public enum LioLivePulsePromptSuppression: String, Equatable, Sendable {
    case featureDisabled
    case userOptedOut
    case showCardDwellTooShort
    case quietPeriodActive
    case sixHourIntervalActive
    case dailyCapReached
    case signalCooldownActive
    case invalidPlaceID
}

public enum LioLivePulsePromptDecision: Equatable, Sendable {
    case allow
    case suppress(LioLivePulsePromptSuppression)
}

/// Pure, deterministic anti-fatigue state snapshot (zero PII, zero coordinates).
public struct LioLivePulsePromptState: Codable, Equatable, Sendable {
    public var promptsEnabled: Bool
    public var passivePromptTimestamps: [TimeInterval]
    public var consecutiveDismissals: Int
    public var quietUntilEpoch: TimeInterval?
    /// Maps `"<place_id>|<signal_type>"` -> cooldown expiry epoch.
    public var contributedCooldowns: [String: TimeInterval]

    public init(
        promptsEnabled: Bool = true,
        passivePromptTimestamps: [TimeInterval] = [],
        consecutiveDismissals: Int = 0,
        quietUntilEpoch: TimeInterval? = nil,
        contributedCooldowns: [String: TimeInterval] = [:]
    ) {
        self.promptsEnabled = promptsEnabled
        self.passivePromptTimestamps = passivePromptTimestamps
        self.consecutiveDismissals = consecutiveDismissals
        self.quietUntilEpoch = quietUntilEpoch
        self.contributedCooldowns = contributedCooldowns
    }
}

/// Deterministic anti-fatigue policy enforcing all Spec §8.2 ceilings:
/// - Passive prompts: at most 1 per 6 hours and 2 per trip day (24h rolling window).
/// - 2 consecutive dismissals -> 48-hour automatic quiet period.
/// - Per-(place_id, signal_type) local cooldown suppressing duplicate prompts.
/// - Active PlacePage strip does NOT consume passive budget.
/// - ShowCard dwell >= 5 seconds required before passive prompt eligibility.
public struct LioLivePulsePromptPolicy: Sendable {
    public static let minPassiveInterval: TimeInterval = 6 * 3600       // 6h
    public static let maxPassivePerDay: Int = 2                         // 2 / trip day
    public static let dayWindow: TimeInterval = 24 * 3600               // 24h
    public static let dismissalThreshold: Int = 2                       // 2 consecutive dismissals
    public static let quietPeriodDuration: TimeInterval = 48 * 3600     // 48h silence
    public static let minShowCardDwellSeconds: TimeInterval = 5.0       // 5s ShowCard dwell guard

    public private(set) var state: LioLivePulsePromptState

    public init(state: LioLivePulsePromptState = LioLivePulsePromptState()) {
        self.state = state
    }

    public mutating func setPromptsEnabled(_ enabled: Bool) {
        state.promptsEnabled = enabled
    }

    /// Evaluate whether a prompt may be presented right now.
    public func evaluate(
        placeID: String,
        signalType: LioLivePulseSignalType,
        surface: LioLivePulseTriggerSurface,
        featureEnabled: Bool,
        showCardDwellSeconds: TimeInterval? = nil,
        now: Date = Date()
    ) -> LioLivePulsePromptDecision {
        guard featureEnabled else {
            return .suppress(.featureDisabled)
        }
        guard LioLivePulsePlaceValidator.isValidCanonicalPlaceID(placeID) else {
            return .suppress(.invalidPlaceID)
        }

        let nowEpoch = now.timeIntervalSince1970
        let key = Self.cooldownKey(placeID: placeID, signalType: signalType)
        if let cooldownUntil = state.contributedCooldowns[key], cooldownUntil > nowEpoch {
            return .suppress(.signalCooldownActive)
        }

        // Active opt-in surfaces (PlacePage strip) bypass passive anti-fatigue quotas.
        guard surface.isPassivePrompt else {
            return .allow
        }

        guard state.promptsEnabled else {
            return .suppress(.userOptedOut)
        }
        if surface == .showCardDismiss {
            guard let dwell = showCardDwellSeconds, dwell >= Self.minShowCardDwellSeconds else {
                return .suppress(.showCardDwellTooShort)
            }
        }
        if let quietUntil = state.quietUntilEpoch, quietUntil > nowEpoch {
            return .suppress(.quietPeriodActive)
        }
        let recentDay = state.passivePromptTimestamps.filter { nowEpoch - $0 < Self.dayWindow }
        if recentDay.count >= Self.maxPassivePerDay {
            return .suppress(.dailyCapReached)
        }
        if let lastShown = recentDay.max(), nowEpoch - lastShown < Self.minPassiveInterval {
            return .suppress(.sixHourIntervalActive)
        }
        return .allow
    }

    /// Record that a passive prompt was displayed to the traveler.
    public mutating func recordPassivePromptShown(at now: Date = Date()) {
        let nowEpoch = now.timeIntervalSince1970
        state.passivePromptTimestamps = state.passivePromptTimestamps.filter { nowEpoch - $0 < Self.dayWindow }
        state.passivePromptTimestamps.append(nowEpoch)
    }

    /// Record a completed 1-tap contribution: resets dismissal streak and sets signal cooldown.
    public mutating func recordContribution(
        placeID: String,
        signalType: LioLivePulseSignalType,
        at now: Date = Date()
    ) {
        let nowEpoch = now.timeIntervalSince1970
        pruneExpiredCooldowns(nowEpoch: nowEpoch)
        state.consecutiveDismissals = 0
        state.contributedCooldowns[Self.cooldownKey(placeID: placeID, signalType: signalType)] =
            nowEpoch + signalType.cooldownInterval
    }

    /// Clear local cooldown if the traveler undid their tap within the 10-minute window.
    public mutating func clearContributionCooldown(
        placeID: String,
        signalType: LioLivePulseSignalType
    ) {
        state.contributedCooldowns.removeValue(forKey: Self.cooldownKey(placeID: placeID, signalType: signalType))
    }

    /// Record an explicit dismissal / swipe-away; 2 consecutive dismissals activate 48h quiet mode.
    public mutating func recordDismissal(at now: Date = Date()) {
        let nowEpoch = now.timeIntervalSince1970
        state.consecutiveDismissals += 1
        if state.consecutiveDismissals >= Self.dismissalThreshold {
            state.quietUntilEpoch = nowEpoch + Self.quietPeriodDuration
            state.consecutiveDismissals = 0
        }
    }

    public mutating func resetAllState(keepPromptsEnabled: Bool = true) {
        let enabled = keepPromptsEnabled ? state.promptsEnabled : false
        state = LioLivePulsePromptState(promptsEnabled: enabled)
    }

    private mutating func pruneExpiredCooldowns(nowEpoch: TimeInterval) {
        state.contributedCooldowns = state.contributedCooldowns.filter { $0.value > nowEpoch }
    }

    private static func cooldownKey(placeID: String, signalType: LioLivePulseSignalType) -> String {
        "\(placeID)|\(signalType.rawValue)"
    }
}
