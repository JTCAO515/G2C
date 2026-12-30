import Foundation
import SwiftUI

// MARK: - 8-Language Copy Primitive (Zero Binary .text(en, zh))

/// Immutable 8-language string bundle for Proactive 2.0 (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`).
public struct LioProactive2Copy: Equatable, Hashable, Sendable {
    public let en: String
    public let zh: String
    public let fr: String
    public let ja: String
    public let ru: String
    public let es: String
    public let ko: String
    public let de: String

    public init(
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) {
        self.en = en
        self.zh = zh
        self.fr = fr
        self.ja = ja
        self.ru = ru
        self.es = es
        self.ko = ko
        self.de = de
    }

    public func text(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
    }
}

// MARK: - 10 Scenarios, Priority, Tracks & Sub-Day Micro-States

public enum LioProactive2ScenarioID: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case s01FlightDelayMidnight = "S01"
    case s02WeatherIndoorSwap = "S02"
    case s03TicketDropAlarm15m = "S03"
    case s04CheckoutEveLuggage = "S04"
    case s05Transit240hExit = "S05"
    case s06HSRBoardingT45 = "S06"
    case s07ESIMAndCaptiveOffline = "S07"
    case s08VenueClosureConflict48h = "S08"
    case s09DepartureTaxRefund12h = "S09"
    case s10LandingFirstHour = "S10"

    public var id: String { rawValue }

    public var wireKind: String {
        switch self {
        case .s01FlightDelayMidnight: "flight_delay_midnight"
        case .s02WeatherIndoorSwap: "weather_indoor_swap"
        case .s03TicketDropAlarm15m: "official_venue_ticket_drop_15m"
        case .s04CheckoutEveLuggage: "checkout_eve_luggage"
        case .s05Transit240hExit: "transit_240h_exit"
        case .s06HSRBoardingT45: "hsr_boarding_t45"
        case .s07ESIMAndCaptiveOffline: "esim_low_data"
        case .s08VenueClosureConflict48h: "venue_conflict_48h"
        case .s09DepartureTaxRefund12h: "tax_refund_exit_12h"
        case .s10LandingFirstHour: "landing_first_hour_guide"
        }
    }

    public var priority: LioProactive2Priority {
        switch self {
        case .s01FlightDelayMidnight, .s03TicketDropAlarm15m, .s05Transit240hExit,
             .s06HSRBoardingT45, .s07ESIMAndCaptiveOffline, .s09DepartureTaxRefund12h:
            return .p1
        case .s02WeatherIndoorSwap, .s08VenueClosureConflict48h, .s10LandingFirstHour:
            return .p2
        case .s04CheckoutEveLuggage:
            return .p3
        }
    }

    public var track: LioProactive2Track {
        switch self {
        case .s01FlightDelayMidnight: .hybridBackendPrimary
        case .s02WeatherIndoorSwap: .backendWithOfflineCache
        case .s03TicketDropAlarm15m, .s09DepartureTaxRefund12h: .onDeviceFirst
        case .s04CheckoutEveLuggage, .s08VenueClosureConflict48h: .hybridLocalAndServer
        case .s05Transit240hExit, .s10LandingFirstHour: .onDeviceOnly
        case .s06HSRBoardingT45: .hybridWithPushToStart
        case .s07ESIMAndCaptiveOffline: .dualTrack
        }
    }

    public var bypassesQuietHoursByDefault: Bool {
        switch self {
        case .s01FlightDelayMidnight, .s03TicketDropAlarm15m, .s05Transit240hExit, .s06HSRBoardingT45:
            return true
        case .s02WeatherIndoorSwap, .s04CheckoutEveLuggage, .s07ESIMAndCaptiveOffline,
             .s08VenueClosureConflict48h, .s09DepartureTaxRefund12h, .s10LandingFirstHour:
            return false
        }
    }

    /// Apple Review 4.5.4 compliance: S04 defaults strictly to `.inApp` until user explicitly opts into push.
    public var defaultLevel: LioProactive2ReminderLevel {
        switch self {
        case .s04CheckoutEveLuggage: .inApp
        default: .inAppAndNotify
        }
    }

    public var deepLinkURL: URL {
        switch self {
        case .s01FlightDelayMidnight: LioProactive2DeepLink.lateHotelCard
        case .s02WeatherIndoorSwap: LioProactive2DeepLink.weatherSwap
        case .s03TicketDropAlarm15m: LioProactive2DeepLink.ticketDrop
        case .s04CheckoutEveLuggage: LioProactive2DeepLink.sfLuggage
        case .s05Transit240hExit: LioProactive2DeepLink.visaStay
        case .s06HSRBoardingT45: LioProactive2DeepLink.hsrTransit
        case .s07ESIMAndCaptiveOffline: LioProactive2DeepLink.esimSurvival
        case .s08VenueClosureConflict48h: LioProactive2DeepLink.closureConflict
        case .s09DepartureTaxRefund12h: LioProactive2DeepLink.taxRefundCheck
        case .s10LandingFirstHour: LioProactive2DeepLink.arrivalFirstHour
        }
    }

    public var routeKey: LioProactive2RouteKey {
        switch self {
        case .s01FlightDelayMidnight: .lateHotel
        case .s02WeatherIndoorSwap: .weatherSwap
        case .s03TicketDropAlarm15m: .ticketDrop
        case .s04CheckoutEveLuggage: .sfLuggage
        case .s05Transit240hExit: .visaExit
        case .s06HSRBoardingT45: .hsrBoarding
        case .s07ESIMAndCaptiveOffline: .esimSurvival
        case .s08VenueClosureConflict48h: .closureConflict
        case .s09DepartureTaxRefund12h: .taxRefund
        case .s10LandingFirstHour: .arrivalFirstHour
        }
    }

    public var symbolName: String {
        switch self {
        case .s01FlightDelayMidnight: "airplane.arrival"
        case .s02WeatherIndoorSwap: "cloud.heavyrain"
        case .s03TicketDropAlarm15m: "alarm.waves.left.and.right"
        case .s04CheckoutEveLuggage: "suitcase.rolling"
        case .s05Transit240hExit: "clock.badge.exclamationmark"
        case .s06HSRBoardingT45: "tram.fill"
        case .s07ESIMAndCaptiveOffline: "wifi.exclamationmark"
        case .s08VenueClosureConflict48h: "calendar.badge.exclamationmark"
        case .s09DepartureTaxRefund12h: "bag.badge.checkmark"
        case .s10LandingFirstHour: "checkmark.shield"
        }
    }
}

public enum LioProactive2Priority: Int, CaseIterable, Codable, Comparable, Hashable, Sendable {
    case p0 = 0
    case p1 = 1
    case p2 = 2
    case p3 = 3

    public static func < (lhs: Self, rhs: Self) -> Bool {
        lhs.rawValue < rhs.rawValue
    }

    public var badgeCode: String {
        switch self {
        case .p0: "P0"
        case .p1: "P1"
        case .p2: "P2"
        case .p3: "P3"
        }
    }
}

public enum LioProactive2Track: String, Codable, Equatable, Hashable, Sendable {
    case onDeviceOnly = "track_a_local_only"
    case onDeviceFirst = "track_a_local_first"
    case hybridBackendPrimary = "hybrid_b_primary"
    case hybridLocalAndServer = "hybrid_local_and_server"
    case hybridWithPushToStart = "hybrid_local_and_push_to_start"
    case dualTrack = "dual_track_a_and_b"
    case backendWithOfflineCache = "track_b_with_offline_cache"
}

public enum LioProactive2ReminderLevel: String, CaseIterable, Codable, Hashable, Sendable {
    case off
    case inApp
    case inAppAndNotify
}

public enum LioProactive2MicroState: String, CaseIterable, Codable, Hashable, Sendable {
    case preTripTicketWindow = "pre_trip_ticket_window"
    case preVisit48hAudit = "pre_visit_48h_audit"
    case inboundDelayMidnight = "inbound_delay_midnight"
    case landingFirstHour = "landing_first_hour"
    case inTripActiveDay = "in_trip_active_day"
    case preHSRT45 = "pre_hsr_t45"
    case checkoutEve20 = "checkout_eve_20"
    case transit240hExitWindow = "transit_240h_exit_window"
    case departureT12 = "departure_t12"
    case idle
}

public enum LioProactive2RouteKey: String, CaseIterable, Codable, Hashable, Sendable {
    case hsrBoarding = "hsr_boarding"
    case lateHotel = "late_hotel"
    case visaExit = "visa_exit"
    case ticketDrop = "ticket_drop"
    case weatherSwap = "weather_swap"
    case sfLuggage = "sf_luggage"
    case esimSurvival = "esim_survival"
    case closureConflict = "closure_conflict"
    case taxRefund = "tax_refund"
    case arrivalFirstHour = "arrival_first_hour"
}

// MARK: - Strict Allowlisted Zero-Query Deep Links

public enum LioProactive2DeepLink {
    public static let scheme = "go2china"

    public static let lateHotelCard = URL(string: "go2china://proactive/late-hotel-card")!
    public static let weatherSwap = URL(string: "go2china://proactive/weather-swap")!
    public static let ticketDrop = URL(string: "go2china://proactive/ticket-drop")!
    public static let sfLuggage = URL(string: "go2china://proactive/sf-luggage")!
    public static let transit240h = URL(string: "go2china://proactive/transit-240h")!
    public static let hsrBoarding = URL(string: "go2china://proactive/hsr-boarding")!
    public static let esimSurvival = URL(string: "go2china://proactive/esim-survival")!
    public static let closureConflict = URL(string: "go2china://proactive/closure-conflict")!
    public static let taxRefundCheck = URL(string: "go2china://proactive/tax-refund-check")!
    public static let arrivalFirstHour = URL(string: "go2china://proactive/arrival-first-hour")!
    public static let visaStay = LioLiveActivityDeepLink.visaStayCountdown
    public static let hsrTransit = LioLiveActivityDeepLink.transitCountdown

    private static let allowedTargets: Set<String> = [
        "show-card/driver",
        "live-activity/next-stop",
        "live-activity/transit",
        "live-activity/visa-stay",
        "live-activity/attraction-entry",
        "live-activity/pickup-arrival",
        "live-activity/layover-turnback",
        "proactive/late-hotel-card",
        "proactive/weather-swap",
        "proactive/ticket-drop",
        "proactive/sf-luggage",
        "proactive/transit-240h",
        "proactive/hsr-boarding",
        "proactive/esim-survival",
        "proactive/closure-conflict",
        "proactive/tax-refund-check",
        "proactive/arrival-first-hour"
    ]

    public static func validated(_ url: URL) -> URL? {
        let raw = url.absoluteString
        guard !raw.isEmpty, raw.utf8.count <= 128 else { return nil }
        guard !raw.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else {
            return nil
        }
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == scheme,
              let host = components.host?.lowercased(),
              !host.isEmpty,
              components.user == nil,
              components.password == nil,
              components.port == nil,
              components.fragment == nil,
              components.query == nil,
              components.queryItems == nil,
              !raw.contains("?"),
              !raw.contains("#") else {
            return nil
        }
        let segments = components.path.split(separator: "/", omittingEmptySubsequences: false)
        guard segments.count == 2,
              segments[0].isEmpty,
              !segments[1].isEmpty,
              segments[1] != ".",
              segments[1] != ".." else {
            return nil
        }
        let target = "\(host)/\(segments[1].lowercased())"
        guard allowedTargets.contains(target) else { return nil }
        guard let schemeRange = raw.range(of: "://") else { return nil }
        let afterScheme = raw[schemeRange.upperBound...]
        let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
        guard !authority.isEmpty, !authority.contains(":") else { return nil }
        return URL(string: "\(scheme)://\(target)")
    }

    public static func scenario(for url: URL) -> LioProactive2ScenarioID? {
        guard let valid = validated(url) else { return nil }
        switch valid.absoluteString {
        case lateHotelCard.absoluteString: return .s01FlightDelayMidnight
        case weatherSwap.absoluteString: return .s02WeatherIndoorSwap
        case ticketDrop.absoluteString: return .s03TicketDropAlarm15m
        case sfLuggage.absoluteString: return .s04CheckoutEveLuggage
        case transit240h.absoluteString, visaStay.absoluteString: return .s05Transit240hExit
        case hsrBoarding.absoluteString, hsrTransit.absoluteString: return .s06HSRBoardingT45
        case esimSurvival.absoluteString: return .s07ESIMAndCaptiveOffline
        case closureConflict.absoluteString: return .s08VenueClosureConflict48h
        case taxRefundCheck.absoluteString: return .s09DepartureTaxRefund12h
        case arrivalFirstHour.absoluteString: return .s10LandingFirstHour
        default: return nil
        }
    }
}

// MARK: - 5-Color HSR Dynamic Island State Contract (APNS-LIVE-ACTIVITY.2 · v1 Backward Compatible)

/// WCAG AA accessible color swatch pair for the 5 China High-Speed Rail platform floor marker colors.
public struct LioProactive2PlatformBadgePalette: Equatable, Sendable {
    public let backgroundHex: UInt32
    public let foregroundHex: UInt32

    public var backgroundColor: Color {
        Color(
            red: Double((backgroundHex >> 16) & 0xFF) / 255.0,
            green: Double((backgroundHex >> 8) & 0xFF) / 255.0,
            blue: Double(backgroundHex & 0xFF) / 255.0
        )
    }

    public var foregroundColor: Color {
        Color(
            red: Double((foregroundHex >> 16) & 0xFF) / 255.0,
            green: Double((foregroundHex >> 8) & 0xFF) / 255.0,
            blue: Double(foregroundHex & 0xFF) / 255.0
        )
    }

    /// Relative luminance contrast ratio per WCAG 2.1 (all 5 badges maintain >= 4.5:1 AA contrast).
    public var contrastRatio: Double {
        func luminance(_ hex: UInt32) -> Double {
            func channel(_ shift: UInt32) -> Double {
                let s = Double((hex >> shift) & 0xFF) / 255.0
                return s <= 0.03928 ? s / 12.92 : pow((s + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channel(16) + 0.7152 * channel(8) + 0.0722 * channel(0)
        }
        let l1 = luminance(backgroundHex)
        let l2 = luminance(foregroundHex)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)
    }

    public static func palette(for color: LioRailPlatformMarkerColor) -> LioProactive2PlatformBadgePalette {
        switch color {
        case .green:  LioProactive2PlatformBadgePalette(backgroundHex: 0x145C42, foregroundHex: 0xFFFFFF)
        case .blue:   LioProactive2PlatformBadgePalette(backgroundHex: 0x1D4E89, foregroundHex: 0xFFFFFF)
        case .yellow: LioProactive2PlatformBadgePalette(backgroundHex: 0xF4C430, foregroundHex: 0x1A1612)
        case .purple: LioProactive2PlatformBadgePalette(backgroundHex: 0x5B2E91, foregroundHex: 0xFFFFFF)
        case .orange: LioProactive2PlatformBadgePalette(backgroundHex: 0xA83D00, foregroundHex: 0xFFFFFF)
        }
    }
}

/// APNS-LIVE-ACTIVITY.2 v2 ContentState contract extending `LioJourneyLiveActivityContentState`
/// with 4 backward-compatible optional fields (`platformColor`, `gateCode`, `manualLaneHint`, `proactiveRouteKey`).
/// Decoding v1 JSON without those 4 fields succeeds cleanly with `nil / false` defaults, and every
/// decoded string passes fail-closed Zero-PII & regex sanitization.
public struct LioProactive2HSRLiveActivityState: Codable, Equatable, Hashable, Sendable {
    public static let gateCodeRegex = try! NSRegularExpression(pattern: #"^[A-Z]?[0-9]{1,2}[A-Z]?$"#, options: [])

    public let kind: LioJourneyLiveActivityKind
    public let primaryTitle: String
    public let secondarySubtitle: String?
    public let transitCode: String?
    public let progress: Double
    public let countdownTargetEpoch: TimeInterval?
    public let countdownLabel: String
    public let remainingStayDays: Int
    public let isStayOverdue: Bool
    public let overdueDays: Int
    public let languageCode: String
    public let deepLinkPath: String
    public let updatedAtEpoch: TimeInterval
    // APNS-LIVE-ACTIVITY.2 v2 fields
    public let platformColor: LioRailPlatformMarkerColor?
    public let gateCode: String?
    public let manualLaneHint: Bool
    public let proactiveRouteKey: LioProactive2RouteKey?

    public static func sanitizedGateCode(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let cleaned = LioLiveActivityPrivacyGuard.normalizeWhitespace(raw).uppercased()
        guard !cleaned.isEmpty, cleaned.count <= 8 else { return nil }
        guard !LioLiveActivityPrivacyGuard.containsForbiddenPII(cleaned) else { return nil }
        let range = NSRange(cleaned.startIndex..<cleaned.endIndex, in: cleaned)
        guard gateCodeRegex.firstMatch(in: cleaned, options: [], range: range) != nil else {
            return nil
        }
        return cleaned
    }

    public init(
        kind: LioJourneyLiveActivityKind = .transitCountdown,
        primaryTitle: String,
        secondarySubtitle: String? = nil,
        transitCode: String? = nil,
        progress: Double = 0,
        countdownTargetEpoch: TimeInterval? = nil,
        countdownLabel: String = "",
        remainingStayDays: Int = 0,
        isStayOverdue: Bool = false,
        overdueDays: Int = 0,
        language: LioLanguage = .english,
        deepLinkURL: URL? = nil,
        updatedAtEpoch: TimeInterval = 0,
        platformColor: LioRailPlatformMarkerColor? = nil,
        gateCode: String? = nil,
        manualLaneHint: Bool = false,
        proactiveRouteKey: LioProactive2RouteKey? = nil
    ) {
        let safeSnapshot = LioJourneyLiveActivitySnapshot.redacted(
            kind: kind,
            primaryTitle: primaryTitle,
            secondarySubtitle: secondarySubtitle,
            transitCode: transitCode,
            progress: progress,
            countdownTargetEpoch: countdownTargetEpoch,
            countdownLabel: countdownLabel,
            rawRemainingStayDays: isStayOverdue && overdueDays > 0 ? -overdueDays : max(0, remainingStayDays),
            language: language,
            deepLinkURL: deepLinkURL,
            updatedAt: Date(timeIntervalSince1970: updatedAtEpoch.isFinite ? updatedAtEpoch : 0)
        )
        self.kind = safeSnapshot.kind
        self.primaryTitle = safeSnapshot.primaryTitle
        self.secondarySubtitle = safeSnapshot.secondarySubtitle
        self.transitCode = safeSnapshot.transitCode
        self.progress = safeSnapshot.progress
        self.countdownTargetEpoch = safeSnapshot.countdownTargetEpoch
        self.countdownLabel = safeSnapshot.countdownLabel
        self.remainingStayDays = safeSnapshot.remainingStayDays
        self.isStayOverdue = safeSnapshot.isStayOverdue
        self.overdueDays = safeSnapshot.overdueDays
        self.languageCode = safeSnapshot.language.rawValue
        let chosenDeepLink = deepLinkURL.flatMap(LioProactive2DeepLink.validated) ?? safeSnapshot.deepLinkURL
        self.deepLinkPath = chosenDeepLink.absoluteString
        self.updatedAtEpoch = safeSnapshot.updatedAtEpoch
        self.platformColor = platformColor
        self.gateCode = Self.sanitizedGateCode(gateCode)
        self.manualLaneHint = manualLaneHint
        self.proactiveRouteKey = proactiveRouteKey
    }

    private enum CodingKeys: String, CodingKey {
        case kind, primaryTitle, secondarySubtitle, transitCode, progress
        case countdownTargetEpoch, countdownLabel, remainingStayDays, isStayOverdue
        case overdueDays, languageCode, deepLinkPath, updatedAtEpoch
        case platformColor, gateCode, manualLaneHint, proactiveRouteKey
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let kind = (try? c.decode(LioJourneyLiveActivityKind.self, forKey: .kind)) ?? .transitCountdown
        let rawTitle = (try? c.decodeIfPresent(String.self, forKey: .primaryTitle)) ?? ""
        let rawSub = try? c.decodeIfPresent(String.self, forKey: .secondarySubtitle)
        let rawTransit = try? c.decodeIfPresent(String.self, forKey: .transitCode)
        let rawProgress = (try? c.decodeIfPresent(Double.self, forKey: .progress)) ?? 0
        let rawTarget = try? c.decodeIfPresent(TimeInterval.self, forKey: .countdownTargetEpoch)
        let rawCountdown = (try? c.decodeIfPresent(String.self, forKey: .countdownLabel)) ?? ""
        let rawRemaining = (try? c.decodeIfPresent(Int.self, forKey: .remainingStayDays)) ?? 0
        let rawOverdue = (try? c.decodeIfPresent(Bool.self, forKey: .isStayOverdue)) ?? false
        let rawOverdueDays = (try? c.decodeIfPresent(Int.self, forKey: .overdueDays)) ?? 0
        let rawLang = (try? c.decodeIfPresent(String.self, forKey: .languageCode)) ?? "en"
        let rawDeepLink = try? c.decodeIfPresent(String.self, forKey: .deepLinkPath)
        let rawUpdated = (try? c.decodeIfPresent(TimeInterval.self, forKey: .updatedAtEpoch)) ?? 0

        // v2 optional fields (absent in v1 JSON -> cleanly nil / false)
        let rawColorStr = (try? c.decodeIfPresent(String.self, forKey: .platformColor))?.lowercased()
        let parsedColor = rawColorStr.flatMap(LioRailPlatformMarkerColor.init(rawValue:))
        let rawGate = try? c.decodeIfPresent(String.self, forKey: .gateCode)
        let parsedManual = (try? c.decodeIfPresent(Bool.self, forKey: .manualLaneHint)) ?? false
        let rawRouteStr = (try? c.decodeIfPresent(String.self, forKey: .proactiveRouteKey))?.lowercased()
        let parsedRoute = rawRouteStr.flatMap(LioProactive2RouteKey.init(rawValue:))

        self.init(
            kind: kind,
            primaryTitle: rawTitle,
            secondarySubtitle: rawSub,
            transitCode: rawTransit,
            progress: rawProgress,
            countdownTargetEpoch: rawTarget,
            countdownLabel: rawCountdown,
            remainingStayDays: rawRemaining,
            isStayOverdue: rawOverdue,
            overdueDays: rawOverdueDays,
            language: LioLanguage(normalizing: rawLang),
            deepLinkURL: rawDeepLink.flatMap(URL.init(string:)),
            updatedAtEpoch: rawUpdated,
            platformColor: parsedColor,
            gateCode: rawGate,
            manualLaneHint: parsedManual,
            proactiveRouteKey: parsedRoute
        )
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(kind, forKey: .kind)
        try c.encode(primaryTitle, forKey: .primaryTitle)
        try c.encodeIfPresent(secondarySubtitle, forKey: .secondarySubtitle)
        try c.encodeIfPresent(transitCode, forKey: .transitCode)
        try c.encode(progress, forKey: .progress)
        try c.encodeIfPresent(countdownTargetEpoch, forKey: .countdownTargetEpoch)
        try c.encode(countdownLabel, forKey: .countdownLabel)
        try c.encode(remainingStayDays, forKey: .remainingStayDays)
        try c.encode(isStayOverdue, forKey: .isStayOverdue)
        try c.encode(overdueDays, forKey: .overdueDays)
        try c.encode(languageCode, forKey: .languageCode)
        try c.encode(deepLinkPath, forKey: .deepLinkPath)
        try c.encode(updatedAtEpoch, forKey: .updatedAtEpoch)
        try c.encodeIfPresent(platformColor?.rawValue, forKey: .platformColor)
        try c.encodeIfPresent(gateCode, forKey: .gateCode)
        try c.encode(manualLaneHint, forKey: .manualLaneHint)
        try c.encodeIfPresent(proactiveRouteKey, forKey: .proactiveRouteKey)
    }

    /// Projects back to the existing `LioJourneyLiveActivitySnapshot` for seamless WidgetKit bridging.
    public func toCoreSnapshot() -> LioJourneyLiveActivitySnapshot {
        LioJourneyLiveActivitySnapshot.redacted(
            kind: kind,
            primaryTitle: primaryTitle,
            secondarySubtitle: secondarySubtitle,
            transitCode: transitCode,
            progress: progress,
            countdownTargetEpoch: countdownTargetEpoch,
            countdownLabel: countdownLabel,
            rawRemainingStayDays: isStayOverdue ? -overdueDays : remainingStayDays,
            language: LioLanguage(normalizing: languageCode),
            deepLinkURL: URL(string: deepLinkPath),
            updatedAt: Date(timeIntervalSince1970: updatedAtEpoch)
        )
    }
}

// MARK: - Preferences, Venue Catalog & One-Tap Action Card Models

public struct LioProactive2Preferences: Codable, Equatable, Sendable {
    /// Master feature flag defaults strictly OFF (fail-closed) until explicitly enabled.
    public var featureEnabled: Bool
    public var remotePushEnabled: Bool
    public var liveActivityPushEnabled: Bool
    public var allPushPaused: Bool
    public var quietStartMinute: Int
    public var quietEndMinute: Int
    public var quietTimeZoneIdentifier: String
    public var scenarioLevels: [LioProactive2ScenarioID: LioProactive2ReminderLevel]
    public var mutedScenarios: Set<LioProactive2ScenarioID>

    public init(
        featureEnabled: Bool = false,
        remotePushEnabled: Bool = false,
        liveActivityPushEnabled: Bool = false,
        allPushPaused: Bool = false,
        quietStartMinute: Int = 22 * 60,
        quietEndMinute: Int = 7 * 60 + 30,
        quietTimeZoneIdentifier: String = "Asia/Shanghai",
        scenarioLevels: [LioProactive2ScenarioID: LioProactive2ReminderLevel] = [:],
        mutedScenarios: Set<LioProactive2ScenarioID> = []
    ) {
        self.featureEnabled = featureEnabled
        self.remotePushEnabled = remotePushEnabled
        self.liveActivityPushEnabled = liveActivityPushEnabled
        self.allPushPaused = allPushPaused
        self.quietStartMinute = max(0, min(1439, quietStartMinute))
        self.quietEndMinute = max(0, min(1439, quietEndMinute))
        self.quietTimeZoneIdentifier = quietTimeZoneIdentifier
        self.scenarioLevels = scenarioLevels
        self.mutedScenarios = mutedScenarios
    }

    public func level(for scenario: LioProactive2ScenarioID) -> LioProactive2ReminderLevel {
        if mutedScenarios.contains(scenario) { return .off }
        return scenarioLevels[scenario] ?? scenario.defaultLevel
    }

    public mutating func mute(_ scenario: LioProactive2ScenarioID) {
        mutedScenarios.insert(scenario)
        scenarioLevels[scenario] = .off
    }

    public var mutedHeaderValue: String {
        LioProactive2ScenarioID.allCases
            .filter { level(for: $0) == .off }
            .map(\.wireKind)
            .joined(separator: ",")
    }
}

/// Verified official-only venue booking metadata for S03 T-15m AlarmKit scheduling (ADR-0018 zero commission).
public struct LioProactive2OfficialVenueRule: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let name: LioProactive2Copy
    public let windowDays: Int
    public let releaseHourCST: Int
    public let releaseMinuteCST: Int
    public let officialURL: URL
    public let officialOnly: Bool
    public let partnerLinks: Bool
    public let closedWeekday: Int? // Gregorian weekday: 2=Monday, 3=Tuesday, nil=no routine weekday closure

    public init(
        id: String,
        name: LioProactive2Copy,
        windowDays: Int,
        releaseHourCST: Int,
        releaseMinuteCST: Int,
        officialURL: URL,
        officialOnly: Bool = true,
        partnerLinks: Bool = false,
        closedWeekday: Int? = 2
    ) {
        self.id = id
        self.name = name
        self.windowDays = windowDays
        self.releaseHourCST = releaseHourCST
        self.releaseMinuteCST = releaseMinuteCST
        self.officialURL = officialURL
        self.officialOnly = officialOnly
        self.partnerLinks = partnerLinks
        self.closedWeekday = closedWeekday
    }
}

/// Explicit ADR-0014 `TripDiffCard` confirmation preview for S02 weather swaps and S08 closure swaps.
public struct LioProactive2TripDiffPreview: Equatable, Hashable, Sendable {
    public let scenario: LioProactive2ScenarioID
    public let originalStopTitle: String
    public let proposedStopTitle: String
    public let proposedDayISO: String?
    public let reasonSummary: String
    public let requiresExplicitConfirmation: Bool

    public init(
        scenario: LioProactive2ScenarioID,
        originalStopTitle: String,
        proposedStopTitle: String,
        proposedDayISO: String? = nil,
        reasonSummary: String,
        requiresExplicitConfirmation: Bool = true
    ) {
        self.scenario = scenario
        self.originalStopTitle = originalStopTitle
        self.proposedStopTitle = proposedStopTitle
        self.proposedDayISO = proposedDayISO
        self.reasonSummary = reasonSummary
        self.requiresExplicitConfirmation = requiresExplicitConfirmation
    }
}

/// Offline Chinese communication card embedded inside S01 / S04 / S06 / S09 / S10 one-tap cards.
public struct LioProactive2OfflineShowCard: Equatable, Hashable, Sendable {
    public let chineseHeadline: String
    public let chineseBody: String
    public let travelerGloss: String
    public let note: String

    public init(chineseHeadline: String, chineseBody: String, travelerGloss: String, note: String) {
        self.chineseHeadline = chineseHeadline
        self.chineseBody = chineseBody
        self.travelerGloss = travelerGloss
        self.note = note
    }
}

/// Accommodation choice for S10 First-Hour 24h registration split.
public enum LioProactive2AccommodationType: String, CaseIterable, Identifiable, Sendable {
    case hotel
    case homestayOrPrivate

    public var id: String { rawValue }
}

/// Complete ViewModel snapshot for one of the 10 Proactive 2.0 One-Tap Action Cards.
public struct LioProactive2ActionCardModel: Identifiable, Equatable, Sendable {
    public let id: String
    public let scenario: LioProactive2ScenarioID
    public let priority: LioProactive2Priority
    public let title: String
    public let body: String
    public let primaryActionTitle: String
    public let secondaryActionTitle: String?
    public let trustBadges: [String]
    public let checklistItems: [String]
    public let deepLinkURL: URL
    public let officialURL: URL?
    public let offlineReady: Bool
    public let calendarRedFlag: Bool
    public let showCard: LioProactive2OfflineShowCard?
    public let hsrState: LioProactive2HSRLiveActivityState?
    public let tripDiffPreview: LioProactive2TripDiffPreview?
    public let suggestInAppDowngrade: Bool
    public let complianceFootnote: String?

    public init(
        id: String,
        scenario: LioProactive2ScenarioID,
        priority: LioProactive2Priority,
        title: String,
        body: String,
        primaryActionTitle: String,
        secondaryActionTitle: String? = nil,
        trustBadges: [String] = [],
        checklistItems: [String] = [],
        deepLinkURL: URL,
        officialURL: URL? = nil,
        offlineReady: Bool = true,
        calendarRedFlag: Bool = false,
        showCard: LioProactive2OfflineShowCard? = nil,
        hsrState: LioProactive2HSRLiveActivityState? = nil,
        tripDiffPreview: LioProactive2TripDiffPreview? = nil,
        suggestInAppDowngrade: Bool = false,
        complianceFootnote: String? = nil
    ) {
        self.id = id
        self.scenario = scenario
        self.priority = priority
        self.title = title
        self.body = body
        self.primaryActionTitle = primaryActionTitle
        self.secondaryActionTitle = secondaryActionTitle
        self.trustBadges = trustBadges
        self.checklistItems = checklistItems
        self.deepLinkURL = LioProactive2DeepLink.validated(deepLinkURL) ?? scenario.deepLinkURL
        self.officialURL = officialURL
        self.offlineReady = offlineReady
        self.calendarRedFlag = calendarRedFlag
        self.showCard = showCard
        self.hsrState = hsrState
        self.tripDiffPreview = tripDiffPreview
        self.suggestInAppDowngrade = suggestInAppDowngrade
        self.complianceFootnote = complianceFootnote
    }
}
