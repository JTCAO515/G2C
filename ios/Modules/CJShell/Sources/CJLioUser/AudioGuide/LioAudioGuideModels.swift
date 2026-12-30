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

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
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

    /// Clamped exit hysteresis boundary aligned 1:1 with `LioAudioGuideGeofenceEvaluator`.
    public var exitRadiusMeters: Double {
        LioAudioGuideGeofenceEvaluator.clampedTriggerRadiusMeters(triggerRadiusMeters)
            + LioAudioGuideGeofenceEvaluator.clampedHysteresisMeters(exitHysteresisMeters)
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

/// Sandboxed local file cache under a dedicated directory; stores only regular audio files and blocks symlink escapes.
public struct LioAudioGuideLocalCache: LioAudioGuideCacheProtocol, Sendable {
    public let directoryURL: URL

    private static let safeStopIDRegex = try! NSRegularExpression(pattern: #"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"#)

    public init(directoryURL: URL) {
        self.directoryURL = directoryURL
    }

    public static func defaultDirectoryURL() -> URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("LioAudioGuidePacks", isDirectory: true)
    }

    /// Strict ASCII allowlist (`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`, no `..`) preventing path traversal.
    public func fileURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard !stopID.isEmpty,
              !stopID.contains(".."),
              Self.safeStopIDRegex.firstMatch(
                in: stopID,
                range: NSRange(stopID.startIndex..., in: stopID)
              ) != nil else {
            return nil
        }
        return directoryURL.appendingPathComponent("\(stopID).\(language.wireCode).m4a", isDirectory: false)
    }

    public func cachedAudioURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard let url = fileURL(forStopID: stopID, language: language) else { return nil }
        let fm = FileManager.default
        guard let attrs = try? fm.attributesOfItem(atPath: url.path),
              let fileType = attrs[.type] as? FileAttributeType,
              fileType == .typeRegular else {
            return nil
        }
        if let values = try? url.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey]) {
            guard values.isSymbolicLink != true, values.isRegularFile == true else {
                return nil
            }
        }
        let canonicalRoot = directoryURL.resolvingSymlinksInPath().standardizedFileURL.path
        let canonicalPrefix = canonicalRoot.hasSuffix("/") ? canonicalRoot : canonicalRoot + "/"
        let canonicalTarget = url.resolvingSymlinksInPath().standardizedFileURL.path
        guard canonicalTarget.hasPrefix(canonicalPrefix) else {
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

/// Hardened ADR-0018 & Apple 3.1.1 compliance helpers (Unicode NFKC / Cf / Trad-to-Simp / percent-decoding / userinfo defense).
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
        "save on web",
        "web discount",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "external payment",
        "网页购买",
        "官网购买更便宜",
        "官网直充",
        "免苹果税",
        "绕过苹果",
    ]

    public static let forbiddenOTADomains: [String] = [
        "klook.com",
        "trip.com",
        "ctrip.com",
        "viator.com",
        "getyourguide.com",
        "travelpayouts",
        "affiliate",
        "sub_id=",
        "utm_commission",
    ]

    public static let forbiddenTicketBundleTerms: [String] = [
        "代抢票",
        "代订门票",
        "门票代购",
        "黄牛",
        "门票套餐",
        "捆绑门票",
        "ticket bundle",
        "includes ticket",
        "ticket included",
        "guaranteed ticket",
        "skip-the-line ticket",
        "proxy booking",
    ]

    private static let maxDecodeRounds = 8
    private static let percentEscapeRegex = try! NSRegularExpression(pattern: #"%[0-9A-Fa-f]{2}"#)
    private static let separatorFoldRegex = try! NSRegularExpression(pattern: #"[\s\-_–—‑−/+.]+"#)
    private static let compactStripRegex = try! NSRegularExpression(pattern: #"[\s\-_–—‑−]+"#)
    private static let affirmativeTicketZHRegex = try! NSRegularExpression(pattern: #"(?<![不无非未])(?<![不无非未]包)含.{0,6}(?:门|联)票"#)

    private static let tradToSimpMap: [Character: Character] = [
        "購": "购", "買": "买", "訂": "订", "搶": "抢", "門": "门", "綁": "绑", "網": "网", "頁": "页",
        "蘋": "苹", "稅": "税", "繞": "绕", "過": "过", "黃": "黄", "聯": "联", "無": "无", "賣": "卖",
        "區": "区", "園": "园", "館": "馆", "宮": "宫", "場": "场", "預": "预", "約": "约", "覽": "览",
        "證": "证", "請": "请", "進": "进", "為": "为", "與": "与", "來": "来", "從": "从", "後": "后",
        "內": "内", "觀": "观", "書": "书", "畫": "画", "廳": "厅", "專": "专", "會": "会", "長": "长",
        "開": "开", "關": "关", "體": "体", "實": "实", "鐵": "铁", "務": "务", "經": "经", "線": "线",
        "價": "价", "優": "优", "惠": "惠", "陝": "陕", "歷": "历", "歴": "历", "東": "东", "廣": "广",
        "広": "广", "國": "国", "華": "华", "萬": "万", "壽": "寿", "臺": "台", "藝": "艺", "術": "术",
        "號": "号",
    ]

    private static func stripCfAndCanonicalize(_ raw: String) -> String {
        let strippedScalars = raw.unicodeScalars.filter { $0.properties.generalCategory != .format }
        let nfkc = String(String.UnicodeScalarView(strippedScalars)).precomposedStringWithCompatibilityMapping
        var mappedStr = String()
        mappedStr.reserveCapacity(nfkc.count)
        for ch in nfkc {
            if let mapped = tradToSimpMap[ch] {
                mappedStr.append(mapped)
            } else if ch == "\u{2018}" || ch == "\u{2019}" || ch == "\u{02BC}" || ch == "\u{FF07}" || ch == "`" {
                mappedStr.append("'")
            } else {
                mappedStr.append(ch)
            }
        }
        let decomposed = mappedStr.decomposedStringWithCompatibilityMapping
        let withoutMn = decomposed.unicodeScalars.filter { $0.properties.generalCategory != .nonspacingMark }
        return String(String.UnicodeScalarView(withoutMn)).precomposedStringWithCompatibilityMapping
    }

    private static func hexNibble(_ byte: UInt8) -> UInt8? {
        switch byte {
        case 0x30...0x39: byte - 0x30
        case 0x41...0x46: byte - 0x41 + 10
        case 0x61...0x66: byte - 0x61 + 10
        default: nil
        }
    }

    /// Byte-level `unquote_plus` matching Python semantics: decodes only valid `%XX` sequences and preserves literal `%` (e.g. `100%`).
    private static func unquotePlusOnce(_ raw: String) -> String {
        let bytes = Array(raw.utf8)
        var out: [UInt8] = []
        out.reserveCapacity(bytes.count)
        var idx = 0
        while idx < bytes.count {
            let b = bytes[idx]
            if b == 0x2B { // '+'
                out.append(0x20)
                idx += 1
            } else if b == 0x25, idx + 2 < bytes.count,
                      let hi = hexNibble(bytes[idx + 1]),
                      let lo = hexNibble(bytes[idx + 2]) {
                out.append((hi << 4) | lo)
                idx += 3
            } else {
                out.append(b)
                idx += 1
            }
        }
        return String(decoding: out, as: UTF8.self)
    }

    private static func decodeToFixedPoint(_ raw: String) -> String? {
        var current = raw
        for _ in 0..<maxDecodeRounds {
            let decoded = unquotePlusOnce(current)
            if decoded == current {
                break
            }
            current = decoded
        }
        if percentEscapeRegex.firstMatch(in: current, range: NSRange(current.startIndex..., in: current)) != nil {
            return nil
        }
        return current
    }

    private static func normalizedForms(_ raw: String) -> (base: String, folded: String, compact: String)? {
        let firstPass = stripCfAndCanonicalize(raw)
        guard let decoded = decodeToFixedPoint(firstPass) else { return nil }
        let base = stripCfAndCanonicalize(decoded).lowercased()
        let fullRange = NSRange(base.startIndex..., in: base)
        let folded = separatorFoldRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let compact = compactStripRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: "")
        return (base, folded, compact)
    }

    private static let normalizedSteeringPatterns: [(folded: String, compact: String)] = forbiddenSteeringTerms.compactMap { term in
        guard let forms = normalizedForms(term) else { return nil }
        return (forms.folded, forms.compact)
    }

    private static let normalizedTicketOTAPatterns: [(folded: String, compact: String)] = (forbiddenOTADomains + forbiddenTicketBundleTerms).compactMap { term in
        guard let forms = normalizedForms(term) else { return nil }
        return (forms.folded, forms.compact)
    }

    public static func containsForbiddenSteering(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        guard let forms = normalizedForms(text) else {
            return true // fail-closed on malformed or excessively nested percent encoding
        }
        for pattern in normalizedSteeringPatterns {
            if (!pattern.folded.isEmpty && forms.folded.contains(pattern.folded))
                || (!pattern.compact.isEmpty && forms.compact.contains(pattern.compact)) {
                return true
            }
        }
        return false
    }

    public static func containsForbiddenTicketOrOTA(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        guard let forms = normalizedForms(text) else {
            return true // fail-closed on malformed or excessively nested percent encoding
        }
        for pattern in normalizedTicketOTAPatterns {
            if (!pattern.folded.isEmpty && forms.folded.contains(pattern.folded))
                || (!pattern.compact.isEmpty && forms.compact.contains(pattern.compact)) {
                return true
            }
        }
        let baseRange = NSRange(forms.base.startIndex..., in: forms.base)
        if affirmativeTicketZHRegex.firstMatch(in: forms.base, range: baseRange) != nil {
            return true
        }
        let compactRange = NSRange(forms.compact.startIndex..., in: forms.compact)
        if affirmativeTicketZHRegex.firstMatch(in: forms.compact, range: compactRange) != nil {
            return true
        }
        return false
    }

    public static func isOfficialTicketURLCompliant(_ url: URL) -> Bool {
        let raw = url.absoluteString
        guard !raw.isEmpty,
              !raw.contains("\\"),
              !raw.unicodeScalars.contains(where: { $0.properties.generalCategory == .format }),
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https",
              components.user == nil,
              components.password == nil,
              components.port == nil,
              let host = components.host?.lowercased(),
              !host.isEmpty,
              host.allSatisfy(\.isASCII),
              verifiedOfficialHosts.contains(host) else {
            return false
        }
        // Reject `@` inside authority even if encoded or malformed.
        if let afterScheme = raw.components(separatedBy: "://").dropFirst().first {
            let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
            if authority.contains("@") || authority.lowercased() != host {
                return false
            }
        }
        guard !containsForbiddenTicketOrOTA(raw), !containsForbiddenSteering(raw) else {
            return false
        }
        return true
    }

    public static func isPackCompliant(_ pack: LioAudioGuidePack) -> Bool {
        guard pack.officialOnly,
              !pack.partnerLinks,
              !pack.includesTicket,
              isOfficialTicketURLCompliant(pack.officialTicketURL),
              !pack.stops.isEmpty,
              pack.stops.contains(where: \.isPreview) else {
            return false
        }
        let packBundles: [LioAudioGuideCopy] = [
            pack.title,
            pack.subtitle,
            pack.venueName,
            pack.officialChannelName,
            pack.officialBookingNote,
        ]
        for bundle in packBundles {
            for value in bundle.allValues {
                if containsForbiddenTicketOrOTA(value) || containsForbiddenSteering(value) {
                    return false
                }
            }
        }
        for stop in pack.stops {
            guard stop.anchor.isValid, stop.order >= 1, stop.durationSeconds > 0 else {
                return false
            }
            for bundle in [stop.title, stop.summary, stop.script] {
                for value in bundle.allValues {
                    if containsForbiddenTicketOrOTA(value) || containsForbiddenSteering(value) {
                        return false
                    }
                }
            }
        }
        return true
    }
}
