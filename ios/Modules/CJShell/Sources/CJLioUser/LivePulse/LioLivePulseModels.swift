import Foundation

// MARK: - Feature Gate (Default Fail-Closed)

/// Runtime feature gate for Live Pulse (#2969 / #KB42).
/// Strictly defaults to `false` (fail-closed) until explicitly enabled.
public enum LioLivePulseFeature: Sendable {
    public static let environmentKey = "G2C_LIVE_PULSE_ENABLED"
    public static let schemaVersion = "live-pulse.1"
    public static let overlayVersion = "live-pulse-overlay.1"
    public static let chinaMedicalEmergencyHotline = "120"

    public static func isEnabled(
        environment: [String: String] = ProcessInfo.processInfo.environment
    ) -> Bool {
        guard let raw = environment[environmentKey]?.trimmingCharacters(in: .whitespacesAndNewlines) else {
            return false
        }
        return raw == "1" || raw == "on"
    }
}

// MARK: - Closed Signal Taxonomy (6 Types × 16 Enum Values; Zero Free Text, Zero PII)

public enum LioLivePulsePlaceCategory: String, CaseIterable, Codable, Hashable, Sendable {
    case attraction
    case food
    case shopping
    case hotel
    case hub
    case experience
    case service
}

public enum LioLivePulseSignalType: String, CaseIterable, Codable, Hashable, Sendable {
    case foreignCardOK = "foreign_card_ok"
    case queueBand = "queue_band"
    case passportGateSmooth = "passport_gate_smooth"
    case englishMenuAvailable = "english_menu_available"
    case venueUnexpectedlyClosed = "venue_unexpectedly_closed"
    case wifiOrSignalDeadZone = "wifi_or_signal_dead_zone"

    /// Closed value set permitted for this signal type (prevents cross-signal injection).
    public var allowedValues: [LioLivePulseSignalValue] {
        switch self {
        case .foreignCardOK:
            [.cardOK, .alipayWechatOnly, .cardFailed]
        case .queueBand:
            [.lt15m, .m15To45m, .gt45m]
        case .passportGateSmooth:
            [.directScanOK, .manualWindowNeeded, .gateFriction]
        case .englishMenuAvailable:
            [.available, .pictureOrQROnly, .chineseOnly]
        case .venueUnexpectedlyClosed:
            [.openConfirmed, .unexpectedlyClosed]
        case .wifiOrSignalDeadZone:
            [.signalOK, .weakOrDeadZone]
        }
    }

    /// Canonical place categories eligible for this signal type.
    public var allowedCategories: Set<LioLivePulsePlaceCategory> {
        switch self {
        case .foreignCardOK:
            [.food, .shopping, .hotel, .attraction, .experience, .service]
        case .queueBand:
            [.attraction, .food, .hub, .experience, .service]
        case .passportGateSmooth:
            [.attraction, .hub, .hotel, .experience]
        case .englishMenuAvailable:
            [.food, .experience, .hotel, .service]
        case .venueUnexpectedlyClosed, .wifiOrSignalDeadZone:
            Set(LioLivePulsePlaceCategory.allCases)
        }
    }

    /// Per-(place, signal) cooldown window matching backend `0086_live_pulse.sql`.
    public var cooldownInterval: TimeInterval {
        switch self {
        case .queueBand: 3 * 3600                 // 3h
        case .venueUnexpectedlyClosed: 12 * 3600  // 12h
        case .passportGateSmooth: 7 * 86_400      // 7d
        case .foreignCardOK, .englishMenuAvailable, .wifiOrSignalDeadZone: 30 * 86_400  // 30d
        }
    }

    /// Maximum offline queue retention age on device before silent staleness drop.
    public var maxOfflineQueueAge: TimeInterval {
        switch self {
        case .queueBand: 20 * 60     // 20 minutes
        default: 24 * 3600           // 24 hours
        }
    }

    /// Display urgency rank for AnswerBlock.v2 overlay pills (smaller = higher urgency).
    public var displayPriority: Int {
        switch self {
        case .venueUnexpectedlyClosed: 0
        case .queueBand: 1
        case .passportGateSmooth: 2
        case .foreignCardOK: 3
        case .englishMenuAvailable: 4
        case .wifiOrSignalDeadZone: 5
        }
    }

    public static func eligibleSignals(for category: LioLivePulsePlaceCategory) -> [LioLivePulseSignalType] {
        allCases.filter { $0.allowedCategories.contains(category) }
    }
}

public enum LioLivePulseSignalValue: String, CaseIterable, Codable, Hashable, Sendable {
    case cardOK = "card_ok"
    case alipayWechatOnly = "alipay_wechat_only"
    case cardFailed = "card_failed"
    case lt15m = "lt_15m"
    case m15To45m = "15_45m"
    case gt45m = "gt_45m"
    case directScanOK = "direct_scan_ok"
    case manualWindowNeeded = "manual_window_needed"
    case gateFriction = "gate_friction"
    case available = "available"
    case pictureOrQROnly = "picture_or_qr_only"
    case chineseOnly = "chinese_only"
    case openConfirmed = "open_confirmed"
    case unexpectedlyClosed = "unexpectedly_closed"
    case signalOK = "signal_ok"
    case weakOrDeadZone = "weak_or_dead_zone"
}

public enum LioLivePulseTriggerSurface: String, CaseIterable, Codable, Hashable, Sendable {
    case showCardDismiss = "show_card_dismiss"
    case menuOrderDismiss = "menu_order_dismiss"
    case placePageStrip = "place_page_strip"
    case tripsTodayCard = "trips_today_card"
    case offlineOutboxFlush = "offline_outbox_flush"

    /// Active place-page contributions do not consume passive prompt anti-fatigue budgets.
    public var isPassivePrompt: Bool {
        switch self {
        case .showCardDismiss, .menuOrderDismiss, .tripsTodayCard: true
        case .placePageStrip, .offlineOutboxFlush: false
        }
    }
}

public enum LioLivePulseProximityHint: String, CaseIterable, Codable, Hashable, Sendable {
    case atVenueLt500m = "at_venue_lt_500m"
    case inCitySameDay = "in_city_same_day"
    case unknown
}

public enum LioLivePulseBadgeState: String, CaseIterable, Codable, Hashable, Sendable {
    case insufficientData = "insufficient_data"
    case verifiedConsensus = "verified_consensus"
    case mixedSignal = "mixed_signal"
    case alertCaution = "alert_caution"
    case adminOverrideLocked = "admin_override_locked"
}

public enum LioLivePulsePillTone: String, CaseIterable, Codable, Hashable, Sendable {
    case positive
    case neutral
    case caution
}

// MARK: - Canonical Place Validator (Zero Map-Vendor IDs / Zero Coordinates)

public enum LioLivePulsePlaceValidator: Sendable {
    private static let forbiddenTokens = ["amap", "gaode", "autonavi", "osm", "nominatim"]

    public static func isValidCanonicalPlaceID(_ raw: String) -> Bool {
        guard raw.count >= 7, raw.count <= 96 else { return false }
        let lowered = raw.lowercased()
        for token in forbiddenTokens where lowered.contains(token) {
            return false
        }
        guard raw.hasPrefix("pl_") else { return false }
        let parts = raw.split(separator: "_", omittingEmptySubsequences: false)
        guard parts.count >= 3 else { return false }
        let city = parts[1]
        guard city.count >= 2, city.count <= 12, city.allSatisfy({ $0.isASCII && $0.isLowercase }) else {
            return false
        }
        for segment in parts.dropFirst(2) {
            guard !segment.isEmpty,
                  segment.allSatisfy({ $0.isASCII && ($0.isLowercase || $0.isNumber) }) else {
                return false
            }
        }
        return true
    }
}

// MARK: - Wire Models (Closed Schema, Zero Free Text, Zero GPS)

public enum LioLivePulseValidationError: Error, Equatable, Sendable {
    case invalidPlaceID
    case signalValueMismatch
    case negativeQueuedAge
    case staleOfflineSignal
}

public struct LioLivePulseSubmission: Codable, Equatable, Sendable {
    public let schemaVersion: String
    public let placeID: String
    public let signalType: LioLivePulseSignalType
    public let signalValue: LioLivePulseSignalValue
    public let triggerSurface: LioLivePulseTriggerSurface
    public let proximityHint: LioLivePulseProximityHint
    public let clientQueuedAgeSeconds: Int

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case placeID = "place_id"
        case signalType = "signal_type"
        case signalValue = "signal_value"
        case triggerSurface = "trigger_surface"
        case proximityHint = "proximity_hint"
        case clientQueuedAgeSeconds = "client_queued_age_seconds"
    }

    public init(
        placeID: String,
        signalType: LioLivePulseSignalType,
        signalValue: LioLivePulseSignalValue,
        triggerSurface: LioLivePulseTriggerSurface,
        proximityHint: LioLivePulseProximityHint = .unknown,
        clientQueuedAgeSeconds: Int = 0
    ) throws {
        guard LioLivePulsePlaceValidator.isValidCanonicalPlaceID(placeID) else {
            throw LioLivePulseValidationError.invalidPlaceID
        }
        guard signalType.allowedValues.contains(signalValue) else {
            throw LioLivePulseValidationError.signalValueMismatch
        }
        guard clientQueuedAgeSeconds >= 0 else {
            throw LioLivePulseValidationError.negativeQueuedAge
        }
        guard TimeInterval(clientQueuedAgeSeconds) <= signalType.maxOfflineQueueAge else {
            throw LioLivePulseValidationError.staleOfflineSignal
        }
        self.schemaVersion = LioLivePulseFeature.schemaVersion
        self.placeID = placeID
        self.signalType = signalType
        self.signalValue = signalValue
        self.triggerSurface = triggerSurface
        self.proximityHint = proximityHint
        self.clientQueuedAgeSeconds = clientQueuedAgeSeconds
    }
}

public struct LioLivePulseSummaryBadge: Codable, Equatable, Sendable {
    public let badgeState: LioLivePulseBadgeState
    public let dominantValue: LioLivePulseSignalValue?
    public let independentN: Int
    public let verifiedThisWeek: Bool

    enum CodingKeys: String, CodingKey {
        case badgeState = "badge_state"
        case dominantValue = "dominant_value"
        case independentN = "independent_n"
        case verifiedThisWeek = "verified_this_week"
    }

    public init(
        badgeState: LioLivePulseBadgeState,
        dominantValue: LioLivePulseSignalValue?,
        independentN: Int,
        verifiedThisWeek: Bool
    ) {
        self.badgeState = badgeState
        self.dominantValue = dominantValue
        self.independentN = independentN
        self.verifiedThisWeek = verifiedThisWeek
    }
}

public struct LioLivePulseVoteResponse: Codable, Equatable, Sendable {
    public let version: String
    public let outcome: String
    public let eventID: String?
    public let placeID: String
    public let signalType: LioLivePulseSignalType
    public let signalValue: LioLivePulseSignalValue
    public let undoToken: String?
    public let undoExpiresInSeconds: Int?
    public let updatedSummary: LioLivePulseSummaryBadge?

    enum CodingKeys: String, CodingKey {
        case version
        case outcome
        case eventID = "event_id"
        case placeID = "place_id"
        case signalType = "signal_type"
        case signalValue = "signal_value"
        case undoToken = "undo_token"
        case undoExpiresInSeconds = "undo_expires_in_seconds"
        case updatedSummary = "updated_summary"
    }

    public init(
        version: String = LioLivePulseFeature.schemaVersion,
        outcome: String,
        eventID: String?,
        placeID: String,
        signalType: LioLivePulseSignalType,
        signalValue: LioLivePulseSignalValue,
        undoToken: String? = nil,
        undoExpiresInSeconds: Int? = nil,
        updatedSummary: LioLivePulseSummaryBadge? = nil
    ) {
        self.version = version
        self.outcome = outcome
        self.eventID = eventID
        self.placeID = placeID
        self.signalType = signalType
        self.signalValue = signalValue
        self.undoToken = undoToken
        self.undoExpiresInSeconds = undoExpiresInSeconds
        self.updatedSummary = updatedSummary
    }
}

// MARK: - AnswerBlock.v2 Companion Overlay Sidecar (`live-pulse-overlay.1`)

public struct LioLivePulsePill: Codable, Equatable, Hashable, Sendable {
    public let signalType: LioLivePulseSignalType
    public let badgeState: LioLivePulseBadgeState
    public let dominantValue: LioLivePulseSignalValue
    public let tone: LioLivePulsePillTone
    public let independentN: Int
    public let observedBucketUTC: Date?
    public let expiresAt: Date?

    enum CodingKeys: String, CodingKey {
        case signalType = "signal_type"
        case badgeState = "badge_state"
        case dominantValue = "dominant_value"
        case tone
        case independentN = "independent_n"
        case observedBucketUTC = "observed_bucket_utc"
        case expiresAt = "expires_at"
    }

    public init(
        signalType: LioLivePulseSignalType,
        badgeState: LioLivePulseBadgeState,
        dominantValue: LioLivePulseSignalValue,
        tone: LioLivePulsePillTone,
        independentN: Int,
        observedBucketUTC: Date?,
        expiresAt: Date?
    ) {
        self.signalType = signalType
        self.badgeState = badgeState
        self.dominantValue = dominantValue
        self.tone = tone
        self.independentN = independentN
        self.observedBucketUTC = observedBucketUTC
        self.expiresAt = expiresAt
    }

    public func isActive(at now: Date) -> Bool {
        guard badgeState != .insufficientData else { return false }
        guard let expiresAt else { return false }
        return expiresAt > now
    }
}

public struct LioLivePulsePlaceOverlay: Codable, Equatable, Sendable {
    public let placeID: String
    public let verifiedThisWeek: Bool
    public let weeklyTravelerCount: Int
    public let pills: [LioLivePulsePill]

    enum CodingKeys: String, CodingKey {
        case placeID = "place_id"
        case verifiedThisWeek = "verified_this_week"
        case weeklyTravelerCount = "weekly_traveler_count"
        case pills
    }

    public init(
        placeID: String,
        verifiedThisWeek: Bool,
        weeklyTravelerCount: Int,
        pills: [LioLivePulsePill]
    ) {
        self.placeID = placeID
        self.verifiedThisWeek = verifiedThisWeek
        self.weeklyTravelerCount = weeklyTravelerCount
        self.pills = pills
    }

    /// Return at most 2 non-expired pills sorted by urgency (never renders stale 3h queue pulses).
    public func activePills(at now: Date, limit: Int = 2) -> [LioLivePulsePill] {
        pills
            .filter { $0.isActive(at: now) }
            .sorted {
                if $0.signalType.displayPriority != $1.signalType.displayPriority {
                    return $0.signalType.displayPriority < $1.signalType.displayPriority
                }
                return $0.signalType.rawValue < $1.signalType.rawValue
            }
            .prefix(max(0, limit))
            .map { $0 }
    }
}

public struct LioLivePulseOverlay: Codable, Equatable, Sendable {
    public let overlayVersion: String
    public let generatedAt: Date
    public let byPlaceRef: [String: LioLivePulsePlaceOverlay]

    enum CodingKeys: String, CodingKey {
        case overlayVersion = "overlay_version"
        case generatedAt = "generated_at"
        case byPlaceRef = "by_place_ref"
    }

    public init(
        overlayVersion: String = LioLivePulseFeature.overlayVersion,
        generatedAt: Date,
        byPlaceRef: [String: LioLivePulsePlaceOverlay]
    ) {
        self.overlayVersion = overlayVersion
        self.generatedAt = generatedAt
        self.byPlaceRef = byPlaceRef
    }
}
