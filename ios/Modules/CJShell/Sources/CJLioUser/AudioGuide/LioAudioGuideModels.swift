import Foundation

/// Immutable 8-language text bundle for the GPS City Audio Guide (strict 8-lang parity, zero binary `.text()`).
public struct LioAudioGuideCopy: Equatable, Hashable, Sendable {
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
}

/// Three flagship heritage cities in Build 113-E (`#2969`): Beijing, Shanghai, and Xi'an.
public enum LioAudioGuideCity: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case beijing
    case shanghai
    case xian

    public var id: String { rawValue }

    /// Authoritative 6-digit PRC GB/T 2260 administrative division code.
    public var adcode: String {
        switch self {
        case .beijing: "110000"
        case .shanghai: "310000"
        case .xian: "610100"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .beijing:
            language.pick(en: "Beijing", zh: "北京", fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case .shanghai:
            language.pick(en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case .xian:
            language.pick(en: "Xi'an", zh: "西安", fr: "Xi'an", ja: "西安", ru: "Сиань", es: "Xi'an", ko: "시안", de: "Xi'an")
        }
    }
}

/// Coordinate reference system for local on-device geofence calculations.
public enum LioAudioGuideCoordinateSystem: String, Codable, Hashable, Sendable {
    case gcj02
    case wgs84
}

/// Geographic anchor coordinate with strict finiteness and range checks.
public struct LioAudioGuideCoordinate: Equatable, Hashable, Sendable {
    public let latitude: Double
    public let longitude: Double
    public let system: LioAudioGuideCoordinateSystem

    public init(latitude: Double, longitude: Double, system: LioAudioGuideCoordinateSystem = .gcj02) {
        self.latitude = latitude
        self.longitude = longitude
        self.system = system
    }

    public var isValid: Bool {
        latitude.isFinite
            && longitude.isFinite
            && (-90.0...90.0).contains(latitude)
            && (-180.0...180.0).contains(longitude)
    }
}

/// Supported playback speed steps for offline voice narration.
public enum LioAudioGuidePlaybackRate: Double, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case slow = 0.85
    case normal = 1.0
    case brisk = 1.25
    case fast = 1.5

    public var id: Double { rawValue }

    public var displayLabel: String {
        switch self {
        case .slow: "0.85×"
        case .normal: "1.0×"
        case .brisk: "1.25×"
        case .fast: "1.5×"
        }
    }

    /// Maps logical playback multiplier onto `AVSpeechUtterance` rate scale around default speech rate.
    public func utteranceRate(defaultRate: Float, minRate: Float, maxRate: Float) -> Float {
        let scaled = defaultRate * Float(rawValue)
        return min(max(scaled, minRate), maxRate)
    }

    public var next: LioAudioGuidePlaybackRate {
        let all = Self.allCases
        guard let idx = all.firstIndex(of: self) else { return .normal }
        return all[(idx + 1) % all.count]
    }
}

/// Controlled entitlement gate protocol for unlocking chapters beyond free Chapter 1 previews.
/// Complies with Apple 3.1.1: introduces zero unconfigured StoreKit purchase SKUs and zero Web steering.
public protocol LioAudioGuideEntitlementProviding: Sendable {
    var isAudioGuideUnlocked: Bool { get }
}

public struct LioAudioGuideEntitlementGate: LioAudioGuideEntitlementProviding, Equatable, Hashable, Sendable {
    public let isAudioGuideUnlocked: Bool

    public init(isAudioGuideUnlocked: Bool = false) {
        self.isAudioGuideUnlocked = isAudioGuideUnlocked
    }
}

/// Single narrated chapter inside a landmark audio guide pack.
public struct LioAudioGuideStop: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let packID: String
    public let placeID: String
    public let order: Int
    public let isPreview: Bool
    public let geofenceEnabled: Bool
    public let anchor: LioAudioGuideCoordinate
    public let triggerRadiusMeters: Double
    public let exitHysteresisMeters: Double
    public let durationSeconds: Int
    public let title: LioAudioGuideCopy
    public let summary: LioAudioGuideCopy
    public let script: LioAudioGuideCopy

    public init(
        id: String,
        packID: String,
        placeID: String,
        order: Int,
        isPreview: Bool,
        geofenceEnabled: Bool,
        anchor: LioAudioGuideCoordinate,
        triggerRadiusMeters: Double,
        exitHysteresisMeters: Double,
        durationSeconds: Int,
        title: LioAudioGuideCopy,
        summary: LioAudioGuideCopy,
        script: LioAudioGuideCopy
    ) {
        self.id = id
        self.packID = packID
        self.placeID = placeID
        self.order = order
        self.isPreview = isPreview
        self.geofenceEnabled = geofenceEnabled
        self.anchor = anchor
        self.triggerRadiusMeters = triggerRadiusMeters
        self.exitHysteresisMeters = exitHysteresisMeters
        self.durationSeconds = durationSeconds
        self.title = title
        self.summary = summary
        self.script = script
    }

    /// Exit hysteresis boundary (`triggerRadiusMeters + exitHysteresisMeters`) preventing rapid re-triggers.
    public var exitRadiusMeters: Double {
        triggerRadiusMeters + exitHysteresisMeters
    }

    public func isAccessible(isAudioGuideUnlocked: Bool) -> Bool {
        isPreview || isAudioGuideUnlocked
    }
}

/// Complete ADR-0018 compliant cultural audio guide pack for one official-channel landmark.
public struct LioAudioGuidePack: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let bookingRuleID: String
    public let placeID: String
    public let city: LioAudioGuideCity
    public let title: LioAudioGuideCopy
    public let subtitle: LioAudioGuideCopy
    public let venueName: LioAudioGuideCopy
    /// ADR-0018 invariant: official-only venues never route through third-party ticket resellers.
    public let officialOnly: Bool
    /// ADR-0018 invariant: strictly zero OTA affiliate or commission links.
    public let partnerLinks: Bool
    /// ADR-0018 invariant: independent cultural audio commentary never includes admission tickets.
    public let includesTicket: Bool
    public let officialTicketURL: URL
    public let officialChannelName: LioAudioGuideCopy
    public let officialBookingNote: LioAudioGuideCopy
    public let stops: [LioAudioGuideStop]

    public init(
        id: String,
        bookingRuleID: String,
        placeID: String,
        city: LioAudioGuideCity,
        title: LioAudioGuideCopy,
        subtitle: LioAudioGuideCopy,
        venueName: LioAudioGuideCopy,
        officialOnly: Bool = true,
        partnerLinks: Bool = false,
        includesTicket: Bool = false,
        officialTicketURL: URL,
        officialChannelName: LioAudioGuideCopy,
        officialBookingNote: LioAudioGuideCopy,
        stops: [LioAudioGuideStop]
    ) {
        self.id = id
        self.bookingRuleID = bookingRuleID
        self.placeID = placeID
        self.city = city
        self.title = title
        self.subtitle = subtitle
        self.venueName = venueName
        self.officialOnly = officialOnly
        self.partnerLinks = partnerLinks
        self.includesTicket = includesTicket
        self.officialTicketURL = officialTicketURL
        self.officialChannelName = officialChannelName
        self.officialBookingNote = officialBookingNote
        self.stops = stops
    }

    public var totalDurationSeconds: Int {
        stops.reduce(0) { $0 + $1.durationSeconds }
    }

    public var geofencedStops: [LioAudioGuideStop] {
        stops.filter(\.geofenceEnabled)
    }
}

/// Deterministic outcome of an on-device GPS geofence evaluation.
public enum LioAudioGuideTriggerStatus: String, Equatable, Hashable, Sendable {
    case triggered
    case insideDebounced
    case cooldownSuppressed
    case outside
    case lockedPreviewOnly
    case lowAccuracy
    case invalidCoordinate
}

/// Privacy-safe geofence evaluation output: strictly contains NO user latitude or longitude.
public struct LioAudioGuideGeofenceEvaluation: Equatable, Hashable, Sendable {
    public let status: LioAudioGuideTriggerStatus
    public let stopID: String?
    public let packID: String?
    public let distanceMeters: Double?
    public let requiresUnlock: Bool
    public let activeStopIDs: [String]

    public init(
        status: LioAudioGuideTriggerStatus,
        stopID: String?,
        packID: String?,
        distanceMeters: Double?,
        requiresUnlock: Bool,
        activeStopIDs: [String]
    ) {
        self.status = status
        self.stopID = stopID
        self.packID = packID
        self.distanceMeters = distanceMeters
        self.requiresUnlock = requiresUnlock
        self.activeStopIDs = activeStopIDs
    }
}

/// Offline audio cache abstraction allowing optional pre-recorded studio packs with zero-cost TTS fallback.
public protocol LioAudioGuideCacheProtocol: Sendable {
    func cachedAudioURL(forStopID stopID: String, language: LioLanguage) -> URL?
    func hasCachedAudio(forStopID stopID: String, language: LioLanguage) -> Bool
    func evictAllCachedAudio() throws
}

/// Sandboxed local file cache under a dedicated directory; stores only downloaded audio assets, never GPS traces.
public struct LioAudioGuideLocalCache: LioAudioGuideCacheProtocol, Sendable {
    public let directoryURL: URL

    public init(directoryURL: URL) {
        self.directoryURL = directoryURL
    }

    public static func defaultDirectoryURL() -> URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("LioAudioGuidePacks", isDirectory: true)
    }

    /// Rejects path traversal tokens so callers cannot escape the sandboxed cache directory.
    public func fileURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard !stopID.isEmpty,
              !stopID.contains("/"),
              !stopID.contains("\\"),
              !stopID.contains("..") else {
            return nil
        }
        return directoryURL.appendingPathComponent("\(stopID).\(language.wireCode).m4a", isDirectory: false)
    }

    public func cachedAudioURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard let url = fileURL(forStopID: stopID, language: language),
              FileManager.default.fileExists(atPath: url.path) else {
            return nil
        }
        return url
    }

    public func hasCachedAudio(forStopID stopID: String, language: LioLanguage) -> Bool {
        cachedAudioURL(forStopID: stopID, language: language) != nil
    }

    public func evictAllCachedAudio() throws {
        guard FileManager.default.fileExists(atPath: directoryURL.path) else { return }
        try FileManager.default.removeItem(at: directoryURL)
    }
}

/// ADR-0018 & Apple 3.1.1 compliance helpers for the Audio Guide module.
public enum LioAudioGuideCompliance {
    public static let verifiedOfficialHosts: Set<String> = [
        "ticket.dpm.org.cn",
        "bookingticket.dpm.org.cn",
        "intl.dpm.org.cn",
        "www.chnmuseum.cn",
        "www.bjgyol.com.cn",
        "www.summerpalace-china.com",
        "reservation.shanghaimuseum.net",
        "www.shanghaimuseum.net",
        "www.shanghaimuseum.cn",
        "www.bmy.com.cn",
        "www.sxhm.com",
    ]

    public static let forbiddenSteeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/audio",
        "buy on web",
        "cheaper on web",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "网页购买",
        "官网购买更便宜",
        "官网直充",
        "免苹果税",
    ]

    public static let forbiddenOTADomains: [String] = [
        "klook.com",
        "trip.com",
        "ctrip.com",
        "viator.com",
        "getyourguide.com",
        "travelpayouts",
        "sub_id=",
    ]

    public static func isPackCompliant(_ pack: LioAudioGuidePack) -> Bool {
        guard pack.officialOnly,
              !pack.partnerLinks,
              !pack.includesTicket,
              pack.officialTicketURL.scheme?.lowercased() == "https",
              let host = pack.officialTicketURL.host?.lowercased(),
              verifiedOfficialHosts.contains(host),
              !pack.stops.isEmpty,
              pack.stops.contains(where: \.isPreview) else {
            return false
        }
        let rawURL = pack.officialTicketURL.absoluteString.lowercased()
        for domain in forbiddenOTADomains where rawURL.contains(domain) {
            return false
        }
        return true
    }

    public static func containsForbiddenSteering(_ text: String) -> Bool {
        let lower = text.lowercased()
        return forbiddenSteeringTerms.contains { lower.contains($0) }
    }
}
