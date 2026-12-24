import Foundation
import SwiftUI
#if canImport(ActivityKit) && os(iOS)
import ActivityKit
#endif

// MARK: - Live Activity Kind

/// Publicly visible Lock Screen & Dynamic Island card modes for Go2China (Wave U4 / #3644).
/// Every mode carries strictly non-PII summary fields safe for an unlocked-free Lock Screen.
public nonisolated enum LioJourneyLiveActivityKind: String, CaseIterable, Codable, Hashable, Sendable {
    case nextStop = "next_stop"
    case transitCountdown = "transit_countdown"
    case visaStayCountdown = "visa_stay_countdown"
}

// MARK: - Allowlisted Deep Links (Zero-PII Surface)

/// Strict allowlist validator for `go2china://` links attached to Lock Screen & Dynamic Island cards.
/// Rejects arbitrary schemes, hosts, paths, fragments, credentials, ports, and ALL query parameters
/// so no sensitive identifiers can leak into a Lock Screen URL.
public nonisolated enum LioLiveActivityDeepLink {
    public static let scheme = "go2china"

    /// Default driver-card deep link specified by Wave U4 (opens the Chinese Driver Card directly).
    public static let driverCard = URL(string: "go2china://show-card/driver")!
    public static let nextStop = URL(string: "go2china://live-activity/next-stop")!
    public static let transitCountdown = URL(string: "go2china://live-activity/transit")!
    public static let visaStayCountdown = URL(string: "go2china://live-activity/visa-stay")!

    /// Exact allowlisted `(host, path)` pairs.
    private static let allowedTargets: Set<String> = [
        "show-card/driver",
        "live-activity/next-stop",
        "live-activity/transit",
        "live-activity/visa-stay"
    ]

    public static func defaultURL(for kind: LioJourneyLiveActivityKind) -> URL {
        switch kind {
        case .nextStop: driverCard
        case .transitCountdown: transitCountdown
        case .visaStayCountdown: visaStayCountdown
        }
    }

    public static func isAllowed(_ url: URL) -> Bool {
        validated(url) != nil
    }

    public static func isAllowed(_ raw: String) -> Bool {
        guard let url = URL(string: raw) else { return false }
        return validated(url) != nil
    }

    /// Returns a normalized allowlisted `URL`, or `nil` if the URL violates any safety rule.
    public static func validated(_ url: URL) -> URL? {
        let raw = url.absoluteString
        guard !raw.isEmpty, raw.utf8.count <= 128 else { return nil }
        guard !raw.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else {
            return nil
        }
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return nil }
        guard components.scheme?.lowercased() == scheme,
              let host = components.host?.lowercased(),
              !host.isEmpty,
              components.user == nil,
              components.password == nil,
              components.port == nil,
              components.fragment == nil,
              components.query == nil,
              components.queryItems == nil else {
            return nil
        }
        let segments = components.path.split(separator: "/", omittingEmptySubsequences: false)
        // Expected form is "/<segment>" (leading slash produces ["", "<segment>"]).
        guard segments.count == 2,
              segments[0].isEmpty,
              !segments[1].isEmpty,
              segments[1] != ".",
              segments[1] != ".." else {
            return nil
        }
        let normalizedTarget = "\(host)/\(segments[1].lowercased())"
        guard allowedTargets.contains(normalizedTarget) else { return nil }
        return URL(string: "\(scheme)://\(normalizedTarget)")
    }
}

// MARK: - Zero-PII Lock Screen Privacy Guard

/// Lock-screen PII redaction & rejection guard.
/// Protects travelers from shoulder-surfing exposure of passport numbers, national IDs,
/// payment cards, phone numbers, hotel room numbers, confirmation/order codes, full guest names,
/// email addresses, and personal allergy/medical details.
public nonisolated enum LioLiveActivityPrivacyGuard {
    public enum PIICategory: String, CaseIterable, Equatable, Hashable, Sendable {
        case passportNumber
        case nationalID
        case paymentCard
        case phoneNumber
        case hotelRoom
        case confirmationCode
        case personNameLabel
        case emailAddress
        case allergyOrMedical
    }

    private struct PatternRule: Sendable {
        let category: PIICategory
        let regex: NSRegularExpression
    }

    private static let rules: [PatternRule] = {
        func compile(_ pattern: String, options: NSRegularExpression.Options = [.caseInsensitive]) -> NSRegularExpression {
            // All patterns are static, verified constants.
            try! NSRegularExpression(pattern: pattern, options: options)
        }

        return [
            // Passport numbers: explicit labels (7 languages) or 1-2 letters + 7-9 digits (distinct from flight/HSR codes).
            PatternRule(
                category: .passportNumber,
                regex: compile(#"(?:\b(?:passport|pass\.|passeport|pasaporte)\b|护照|パスポート|여권|паспорт)\s*(?:no\.?|num(?:ber)?|#|号|番号|번호|номер)?\s*[:：#]?\s*[A-Z0-9-]{5,}"#)
            ),
            PatternRule(
                category: .passportNumber,
                regex: compile(#"(?<![A-Z0-9])[A-Z]{1,2}\d{7,9}(?![A-Z0-9])"#, options: [.caseInsensitive])
            ),
            // Chinese 18-digit Resident ID (17 digits + digit/X).
            PatternRule(
                category: .nationalID,
                regex: compile(#"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"#)
            ),
            // Payment card numbers: 13-19 digits with optional spaces or hyphens.
            PatternRule(
                category: .paymentCard,
                regex: compile(#"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"#)
            ),
            // Phone numbers: international +CC..., mainland CN 11-digit mobile, or labeled tel/phone.
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<![\dA-Za-z])\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}(?!\d)"#)
            ),
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<!\d)1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)"#)
            ),
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?:\b(?:tel|phone|mobile|call)\b|手机|电话|联系电话|携帯|전화|телефон)\s*[:：#]?\s*\+?\d[\d\s.-]{5,}"#)
            ),
            // Hotel room / suite numbers (7 languages + CN room suffixes).
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?:\b(?:room|rm|suite|ste|chambre|habitaci[oó]n|cuarto)\b|房间号?|房号|客室|号室|객실|호실|номер)\s*[:：#.]?\s*[A-Z]?\d{1,5}[A-Z]?"#)
            ),
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?<!\d)\d{3,5}\s*(?:房|室|号室|호실?)"#)
            ),
            // Booking / confirmation / PNR / order references.
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:conf(?:irm(?:ation)?)?|booking(?:\s*(?:id|no|num|ref|code))?|reservation|res\.?|pnr|order(?:\s*(?:id|no|num))?|locator|voucher|record)\b|确认号|确认码|订单号|预订号|予約番号|예약번호|бронирование|подтверждение|confirmaci[oó]n|réservation)\s*[:：#]?\s*[A-Z0-9-]{4,}"#)
            ),
            // Labeled full name / passenger / guest fields.
            PatternRule(
                category: .personNameLabel,
                regex: compile(#"(?:\b(?:guest|passenger|pax|traveler|traveller|holder|full\s*name|name)\b|姓名|旅客|乘客|入住人|氏名|성명|пассажир|гость|hu[eé]sped|passager)\s*[:：]\s*\S+"#)
            ),
            // Email addresses.
            PatternRule(
                category: .emailAddress,
                regex: compile(#"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}"#)
            ),
            // Personal allergy / medical disclosures must never appear on the Lock Screen.
            PatternRule(
                category: .allergyOrMedical,
                regex: compile(#"\b(?:allerg(?:y|ic|ies)|anaphyla\w*|peanuts?|tree\s*nuts?|shellfish|gluten|lactose|celiac|epipen|diabetes|insulin|asthma)\b|过敏|食物禁忌|花生|海鲜过敏|麸质|乳糖|糖尿病|哮喘|allergie|アレルギー|알레르기|аллерги[яиюей]|alergia"#)
            )
        ]
    }()

    /// Strict allowlist for flight or China HSR train codes (e.g., `CA981`, `MU5101`, `G1234`, `D301`, `C2001`).
    private static let transitCodeRegex = try! NSRegularExpression(
        pattern: #"^(?:[A-Z]{2}\d{1,4}[A-Z]?|[GDCTKZYLSP]\d{1,4})$"#,
        options: []
    )

    /// Strips control, format (bidi overrides, zero-width spaces), and line-separator characters,
    /// then collapses whitespace runs into single spaces.
    public static func normalizeWhitespace(_ raw: String) -> String {
        guard !raw.isEmpty else { return "" }
        var output = ""
        output.reserveCapacity(raw.count)
        var pendingSpace = false

        for scalar in raw.unicodeScalars {
            let category = scalar.properties.generalCategory
            if CharacterSet.whitespacesAndNewlines.contains(scalar)
                || category == .lineSeparator
                || category == .paragraphSeparator {
                if !output.isEmpty { pendingSpace = true }
                continue
            }
            if category == .control || category == .format {
                continue
            }
            if pendingSpace {
                output.append(" ")
                pendingSpace = false
            }
            output.unicodeScalars.append(scalar)
        }
        return output.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public static func matchedCategories(in raw: String) -> [PIICategory] {
        let normalized = normalizeWhitespace(raw)
        guard !normalized.isEmpty else { return [] }
        let range = NSRange(normalized.startIndex..<normalized.endIndex, in: normalized)
        var seen: Set<PIICategory> = []
        var found: [PIICategory] = []
        for rule in rules {
            if !seen.contains(rule.category),
               rule.regex.firstMatch(in: normalized, options: [], range: range) != nil {
                seen.insert(rule.category)
                found.append(rule.category)
            }
        }
        return found
    }

    public static func containsForbiddenPII(_ raw: String) -> Bool {
        !matchedCategories(in: raw).isEmpty
    }

    /// Strips any matching PII spans and truncates safely to `maxLength` characters.
    /// If the field still contains any sensitive pattern after stripping, returns `""` (fail-closed).
    public static func stripPII(_ raw: String, maxLength: Int) -> String {
        guard maxLength > 0 else { return "" }
        var working = normalizeWhitespace(raw)
        guard !working.isEmpty else { return "" }

        for rule in rules {
            let range = NSRange(working.startIndex..<working.endIndex, in: working)
            working = rule.regex.stringByReplacingMatches(in: working, options: [], range: range, withTemplate: "")
        }

        let collapsed = normalizeWhitespace(working)
            .trimmingCharacters(in: CharacterSet(charactersIn: "·|-–—,:;"))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !collapsed.isEmpty, matchedCategories(in: collapsed).isEmpty else {
            return ""
        }
        return String(collapsed.prefix(maxLength)).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// Validates an optional flight or HSR train code (`CA981`, `MU5101`, `G1234`, `D301`, `C2001`).
    public static func validatedTransitCode(_ raw: String?) -> String? {
        guard let raw else { return nil }
        let cleaned = normalizeWhitespace(raw).uppercased().replacingOccurrences(of: " ", with: "")
        guard !cleaned.isEmpty, cleaned.count <= 8 else { return nil }
        let range = NSRange(cleaned.startIndex..<cleaned.endIndex, in: cleaned)
        guard transitCodeRegex.firstMatch(in: cleaned, options: [], range: range) != nil else {
            return nil
        }
        return cleaned
    }
}

// MARK: - Validation Errors

public nonisolated enum LioLiveActivityValidationError: Error, Equatable, Sendable {
    case emptyPrimaryTitle
    case containsSensitiveContent(field: String, categories: [LioLiveActivityPrivacyGuard.PIICategory])
    case invalidTransitCode
    case disallowedDeepLink
}

// MARK: - Immutable Sanitized Snapshot

/// Immutable, validated snapshot safe to project onto Lock Screen & Dynamic Island.
/// Construction enforces zero-PII checks, clamps progress to `[0, 1]`, normalizes stay days
/// (non-negative `remainingStayDays` plus explicit `isStayOverdue` / `overdueDays`),
/// and validates the allowlisted `go2china://` deep link.
public nonisolated struct LioJourneyLiveActivitySnapshot: Equatable, Hashable, Sendable {
    public static let maxPrimaryTitleLength = 48
    public static let maxSecondarySubtitleLength = 64
    public static let maxCountdownLabelLength = 24

    public let kind: LioJourneyLiveActivityKind
    public let primaryTitle: String
    public let secondarySubtitle: String?
    public let transitCode: String?
    /// Strictly clamped to `[0, 1]`. Non-finite inputs normalize to `0`.
    public let progress: Double
    public let countdownTargetEpoch: TimeInterval?
    public let countdownLabel: String
    /// Non-negative remaining days (`0` when today is the last allowed day or overdue).
    public let remainingStayDays: Int
    /// Explicitly true when the traveler has passed the allowed stay day.
    public let isStayOverdue: Bool
    /// Non-negative overdue day count (`0` when not overdue).
    public let overdueDays: Int
    public let language: LioLanguage
    public let deepLinkURL: URL
    public let updatedAtEpoch: TimeInterval

    /// Strict throwing initializer: rejects PII, invalid transit codes, and non-allowlisted deep links.
    public init(
        kind: LioJourneyLiveActivityKind,
        primaryTitle: String,
        secondarySubtitle: String? = nil,
        transitCode: String? = nil,
        progress: Double = 0,
        countdownTargetEpoch: TimeInterval? = nil,
        countdownLabel: String = "",
        rawRemainingStayDays: Int = 0,
        language: LioLanguage = .english,
        deepLinkURL: URL? = nil,
        updatedAt: Date = Date(timeIntervalSince1970: 0)
    ) throws {
        let cleanTitle = LioLiveActivityPrivacyGuard.normalizeWhitespace(primaryTitle)
        guard !cleanTitle.isEmpty else {
            throw LioLiveActivityValidationError.emptyPrimaryTitle
        }
        let titlePII = LioLiveActivityPrivacyGuard.matchedCategories(in: cleanTitle)
        guard titlePII.isEmpty else {
            throw LioLiveActivityValidationError.containsSensitiveContent(field: "primaryTitle", categories: titlePII)
        }

        let cleanSubtitle: String?
        if let secondarySubtitle {
            let trimmed = LioLiveActivityPrivacyGuard.normalizeWhitespace(secondarySubtitle)
            if trimmed.isEmpty {
                cleanSubtitle = nil
            } else {
                let subtitlePII = LioLiveActivityPrivacyGuard.matchedCategories(in: trimmed)
                guard subtitlePII.isEmpty else {
                    throw LioLiveActivityValidationError.containsSensitiveContent(
                        field: "secondarySubtitle",
                        categories: subtitlePII
                    )
                }
                cleanSubtitle = String(trimmed.prefix(Self.maxSecondarySubtitleLength))
            }
        } else {
            cleanSubtitle = nil
        }

        let cleanTransit: String?
        if let rawTransit = transitCode, !LioLiveActivityPrivacyGuard.normalizeWhitespace(rawTransit).isEmpty {
            guard let validated = LioLiveActivityPrivacyGuard.validatedTransitCode(rawTransit) else {
                throw LioLiveActivityValidationError.invalidTransitCode
            }
            cleanTransit = validated
        } else {
            cleanTransit = nil
        }

        let cleanCountdown = LioLiveActivityPrivacyGuard.normalizeWhitespace(countdownLabel)
        let countdownPII = LioLiveActivityPrivacyGuard.matchedCategories(in: cleanCountdown)
        guard countdownPII.isEmpty else {
            throw LioLiveActivityValidationError.containsSensitiveContent(
                field: "countdownLabel",
                categories: countdownPII
            )
        }

        let candidateURL = deepLinkURL ?? LioLiveActivityDeepLink.defaultURL(for: kind)
        guard let validatedURL = LioLiveActivityDeepLink.validated(candidateURL) else {
            throw LioLiveActivityValidationError.disallowedDeepLink
        }

        self.kind = kind
        self.primaryTitle = String(cleanTitle.prefix(Self.maxPrimaryTitleLength))
        self.secondarySubtitle = cleanSubtitle
        self.transitCode = cleanTransit
        self.progress = Self.clampProgress(progress)
        self.countdownTargetEpoch = countdownTargetEpoch.flatMap { $0.isFinite ? $0 : nil }
        self.countdownLabel = String(cleanCountdown.prefix(Self.maxCountdownLabelLength))
        if rawRemainingStayDays < 0 {
            self.remainingStayDays = 0
            self.isStayOverdue = true
            self.overdueDays = rawRemainingStayDays == Int.min ? Int.max : abs(rawRemainingStayDays)
        } else {
            self.remainingStayDays = rawRemainingStayDays
            self.isStayOverdue = false
            self.overdueDays = 0
        }
        self.language = language
        self.deepLinkURL = validatedURL
        self.updatedAtEpoch = updatedAt.timeIntervalSince1970.isFinite ? updatedAt.timeIntervalSince1970 : 0
    }

    /// Safe redacting constructor: strips any PII fragments instead of throwing, falls back to the
    /// canonical safe deep link when an untrusted URL is supplied, and guarantees non-empty title.
    public static func redacted(
        kind: LioJourneyLiveActivityKind,
        primaryTitle: String,
        secondarySubtitle: String? = nil,
        transitCode: String? = nil,
        progress: Double = 0,
        countdownTargetEpoch: TimeInterval? = nil,
        countdownLabel: String = "",
        rawRemainingStayDays: Int = 0,
        language: LioLanguage = .english,
        deepLinkURL: URL? = nil,
        updatedAt: Date = Date(timeIntervalSince1970: 0)
    ) -> LioJourneyLiveActivitySnapshot {
        let strippedTitle = LioLiveActivityPrivacyGuard.stripPII(
            primaryTitle,
            maxLength: maxPrimaryTitleLength
        )
        let safeTitle = strippedTitle.isEmpty ? LioLiveActivityCopy.kindLabel(kind, language: language) : strippedTitle
        let strippedSubtitle = secondarySubtitle.flatMap { raw -> String? in
            let cleaned = LioLiveActivityPrivacyGuard.stripPII(raw, maxLength: maxSecondarySubtitleLength)
            return cleaned.isEmpty ? nil : cleaned
        }
        let safeTransit = LioLiveActivityPrivacyGuard.validatedTransitCode(transitCode)
        let safeCountdown = LioLiveActivityPrivacyGuard.stripPII(
            countdownLabel,
            maxLength: maxCountdownLabelLength
        )
        let safeURL = deepLinkURL.flatMap(LioLiveActivityDeepLink.validated)
            ?? LioLiveActivityDeepLink.defaultURL(for: kind)

        // All inputs have been sanitized against the exact rules checked by `init`.
        return try! LioJourneyLiveActivitySnapshot(
            kind: kind,
            primaryTitle: safeTitle,
            secondarySubtitle: strippedSubtitle,
            transitCode: safeTransit,
            progress: progress,
            countdownTargetEpoch: countdownTargetEpoch,
            countdownLabel: safeCountdown,
            rawRemainingStayDays: rawRemainingStayDays,
            language: language,
            deepLinkURL: safeURL,
            updatedAt: updatedAt
        )
    }

    public static func clampProgress(_ raw: Double) -> Double {
        guard raw.isFinite else { return 0 }
        return min(max(raw, 0), 1)
    }

    public var contentState: LioJourneyLiveActivityContentState {
        LioJourneyLiveActivityContentState(snapshot: self)
    }

    /// Key used for idempotent deduplication (ignores `updatedAtEpoch`).
    fileprivate var semanticPayloadKey: SemanticPayload {
        SemanticPayload(
            kind: kind,
            primaryTitle: primaryTitle,
            secondarySubtitle: secondarySubtitle,
            transitCode: transitCode,
            progress: progress,
            countdownTargetEpoch: countdownTargetEpoch,
            countdownLabel: countdownLabel,
            remainingStayDays: remainingStayDays,
            isStayOverdue: isStayOverdue,
            overdueDays: overdueDays,
            languageCode: language.wireCode,
            deepLinkPath: deepLinkURL.absoluteString
        )
    }

    fileprivate struct SemanticPayload: Equatable {
        let kind: LioJourneyLiveActivityKind
        let primaryTitle: String
        let secondarySubtitle: String?
        let transitCode: String?
        let progress: Double
        let countdownTargetEpoch: TimeInterval?
        let countdownLabel: String
        let remainingStayDays: Int
        let isStayOverdue: Bool
        let overdueDays: Int
        let languageCode: String
        let deepLinkPath: String
    }
}

// MARK: - ActivityKit ContentState (Codable, Hashable, Sendable)

/// Serializable payload displayed on the Lock Screen & Dynamic Island.
/// Decoding re-runs clamping, allowlist URL validation, and PII stripping (defense-in-depth).
public nonisolated struct LioJourneyLiveActivityContentState: Codable, Hashable, Sendable {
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

    public init(snapshot: LioJourneyLiveActivitySnapshot) {
        self.kind = snapshot.kind
        self.primaryTitle = snapshot.primaryTitle
        self.secondarySubtitle = snapshot.secondarySubtitle
        self.transitCode = snapshot.transitCode
        self.progress = snapshot.progress
        self.countdownTargetEpoch = snapshot.countdownTargetEpoch
        self.countdownLabel = snapshot.countdownLabel
        self.remainingStayDays = snapshot.remainingStayDays
        self.isStayOverdue = snapshot.isStayOverdue
        self.overdueDays = snapshot.overdueDays
        self.languageCode = snapshot.language.wireCode
        self.deepLinkPath = snapshot.deepLinkURL.absoluteString
        self.updatedAtEpoch = snapshot.updatedAtEpoch
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let kind = try container.decode(LioJourneyLiveActivityKind.self, forKey: .kind)
        let language = LioLanguage(normalizing: try container.decodeIfPresent(String.self, forKey: .languageCode) ?? "en")
        let rawTitle = try container.decode(String.self, forKey: .primaryTitle)
        let rawSubtitle = try container.decodeIfPresent(String.self, forKey: .secondarySubtitle)
        let rawTransit = try container.decodeIfPresent(String.self, forKey: .transitCode)
        let rawProgress = try container.decodeIfPresent(Double.self, forKey: .progress) ?? 0
        let rawTarget = try container.decodeIfPresent(TimeInterval.self, forKey: .countdownTargetEpoch)
        let rawCountdown = try container.decodeIfPresent(String.self, forKey: .countdownLabel) ?? ""
        let rawRemaining = try container.decodeIfPresent(Int.self, forKey: .remainingStayDays) ?? 0
        let rawOverdueFlag = try container.decodeIfPresent(Bool.self, forKey: .isStayOverdue) ?? false
        let rawOverdueDays = try container.decodeIfPresent(Int.self, forKey: .overdueDays) ?? 0
        let rawDeepLink = try container.decodeIfPresent(String.self, forKey: .deepLinkPath)
        let rawUpdatedAt = try container.decodeIfPresent(TimeInterval.self, forKey: .updatedAtEpoch) ?? 0

        let effectiveRemaining: Int
        if rawRemaining < 0 {
            effectiveRemaining = rawRemaining
        } else if rawOverdueFlag && rawOverdueDays > 0 {
            effectiveRemaining = -rawOverdueDays
        } else {
            effectiveRemaining = rawRemaining
        }

        let candidateURL = rawDeepLink.flatMap(URL.init(string:))
        let snapshot = LioJourneyLiveActivitySnapshot.redacted(
            kind: kind,
            primaryTitle: rawTitle,
            secondarySubtitle: rawSubtitle,
            transitCode: rawTransit,
            progress: rawProgress,
            countdownTargetEpoch: rawTarget,
            countdownLabel: rawCountdown,
            rawRemainingStayDays: effectiveRemaining,
            language: language,
            deepLinkURL: candidateURL,
            updatedAt: Date(timeIntervalSince1970: rawUpdatedAt.isFinite ? rawUpdatedAt : 0)
        )
        self.init(snapshot: snapshot)
    }

    public var language: LioLanguage {
        LioLanguage(normalizing: languageCode)
    }

    public var deepLinkURL: URL {
        LioLiveActivityDeepLink.validated(URL(string: deepLinkPath) ?? LioLiveActivityDeepLink.defaultURL(for: kind))
            ?? LioLiveActivityDeepLink.defaultURL(for: kind)
    }
}

#if canImport(ActivityKit) && os(iOS)
/// ActivityKit attributes container for Go2China Live Activities.
/// Deliberately omits user IDs, order IDs, emails, and all personal identifiers.
@available(iOS 17.0, *)
public nonisolated struct LioJourneyActivityAttributes: ActivityAttributes, Sendable {
    public typealias ContentState = LioJourneyLiveActivityContentState

    public let activityID: String
    public let kind: LioJourneyLiveActivityKind
    public let surfaceLabel: String

    public init(
        activityID: String = UUID().uuidString,
        kind: LioJourneyLiveActivityKind,
        surfaceLabel: String = LioLiveActivityCopy.brandName
    ) {
        self.activityID = activityID
        self.kind = kind
        self.surfaceLabel = surfaceLabel
    }
}
#endif

// MARK: - 7-Language Copy & VoiceOver Accessibility Summaries

/// Complete 7-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`)
/// with zero placeholder tokens for Lock Screen, Dynamic Island, and VoiceOver.
public nonisolated enum LioLiveActivityCopy {
    public static let brandName = "Go2China"

    public static func kindLabel(_ kind: LioJourneyLiveActivityKind, language: LioLanguage) -> String {
        switch kind {
        case .nextStop:
            switch language {
            case .english: "Next stop"
            case .chinese: "下一站"
            case .french: "Prochaine étape"
            case .japanese: "次の目的地"
            case .russian: "Следующая точка"
            case .spanish: "Próxima parada"
            case .korean: "다음 목적지"
            }
        case .transitCountdown:
            switch language {
            case .english: "Transit countdown"
            case .chinese: "交通倒计时"
            case .french: "Départ imminent"
            case .japanese: "出発カウントダウン"
            case .russian: "До отправления"
            case .spanish: "Cuenta atrás"
            case .korean: "출발 카운트다운"
            }
        case .visaStayCountdown:
            switch language {
            case .english: "Visa-free stay"
            case .chinese: "免签停留期"
            case .french: "Séjour sans visa"
            case .japanese: "ビザ免除滞在"
            case .russian: "Безвизовый срок"
            case .spanish: "Estancia sin visado"
            case .korean: "무비자 체류 기간"
            }
        }
    }

    public static func driverCardAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Show driver card"
        case .chinese: "给司机看"
        case .french: "Carte chauffeur"
        case .japanese: "運転手カード"
        case .russian: "Карта водителю"
        case .spanish: "Mostrar al conductor"
        case .korean: "기사님께 보여주기"
        }
    }

    public static func openJourneyAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Open journey"
        case .chinese: "查看行程"
        case .french: "Ouvrir le trajet"
        case .japanese: "行程を開く"
        case .russian: "Открыть маршрут"
        case .spanish: "Abrir viaje"
        case .korean: "여정 열기"
        }
    }

    public static func stayDaysRemaining(_ days: Int, language: LioLanguage) -> String {
        let clamped = max(days, 0)
        if clamped == 0 {
            return stayLastDayToday(language)
        }
        return switch language {
        case .english: clamped == 1 ? "1 day left" : "\(clamped) days left"
        case .chinese: "剩余 \(clamped) 天"
        case .french: clamped == 1 ? "1 jour restant" : "\(clamped) jours restants"
        case .japanese: "残り \(clamped) 日"
        case .russian: "Осталось \(clamped) дн."
        case .spanish: clamped == 1 ? "Queda 1 día" : "Quedan \(clamped) días"
        case .korean: "\(clamped)일 남음"
        }
    }

    public static func stayLastDayToday(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Last day today"
        case .chinese: "今天是最后一天"
        case .french: "Dernier jour aujourd’hui"
        case .japanese: "本日が最終日"
        case .russian: "Последний день сегодня"
        case .spanish: "Último día hoy"
        case .korean: "오늘이 마지막 날"
        }
    }

    public static func stayOverdue(_ days: Int, language: LioLanguage) -> String {
        let clamped = max(days, 1)
        return switch language {
        case .english: "Overdue \(clamped)d"
        case .chinese: "已超期 \(clamped) 天"
        case .french: "Dépassé de \(clamped) j"
        case .japanese: "\(clamped) 日超過"
        case .russian: "Просрочено на \(clamped) дн."
        case .spanish: "Excedido \(clamped) d"
        case .korean: "\(clamped)일 초과"
        }
    }

    public static func overdueBadge(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Check exit date"
        case .chinese: "请核对离境日期"
        case .french: "Vérifiez la sortie"
        case .japanese: "出国日を確認"
        case .russian: "Проверьте выезд"
        case .spanish: "Revisa la salida"
        case .korean: "출국일 확인 필요"
        }
    }

    public static func onTrackBadge(_ language: LioLanguage) -> String {
        switch language {
        case .english: "On track"
        case .chinese: "行程正常"
        case .french: "À l’heure"
        case .japanese: "順調"
        case .russian: "По плану"
        case .spanish: "En curso"
        case .korean: "정상 진행"
        }
    }

    public static func disabledNotice(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Live Activities are turned off on this iPhone."
        case .chinese: "此 iPhone 未开启实时活动。"
        case .french: "Les activités en direct sont désactivées sur cet iPhone."
        case .japanese: "この iPhone ではライブアクティビティがオフです。"
        case .russian: "Эфир активности отключён на этом iPhone."
        case .spanish: "Las actividades en directo están desactivadas en este iPhone."
        case .korean: "이 iPhone에서 실시간 현황이 꺼져 있습니다."
        }
    }

    public static func staySummary(for state: LioJourneyLiveActivityContentState) -> String {
        if state.isStayOverdue {
            return stayOverdue(state.overdueDays, language: state.language)
        }
        return stayDaysRemaining(state.remainingStayDays, language: state.language)
    }

    public static func accessibilitySummary(for state: LioJourneyLiveActivityContentState) -> String {
        let language = state.language
        let header = "\(brandName), \(kindLabel(state.kind, language: language)): \(state.primaryTitle)"
        var parts: [String] = [header]
        if let subtitle = state.secondarySubtitle, !subtitle.isEmpty {
            parts.append(subtitle)
        }
        if let code = state.transitCode, !code.isEmpty {
            parts.append(code)
        }
        if state.kind == .visaStayCountdown || state.isStayOverdue {
            parts.append(staySummary(for: state))
            if state.isStayOverdue {
                parts.append(overdueBadge(language))
            }
        } else if !state.countdownLabel.isEmpty {
            parts.append(state.countdownLabel)
        }
        if state.kind == .nextStop {
            parts.append(driverCardAction(language))
        }
        return parts.joined(separator: ". ")
    }

    public static func minimalAccessibilityLabel(for state: LioJourneyLiveActivityContentState) -> String {
        let metric = (state.kind == .visaStayCountdown || state.isStayOverdue)
            ? staySummary(for: state)
            : (state.countdownLabel.isEmpty ? state.primaryTitle : state.countdownLabel)
        return "\(brandName) · \(kindLabel(state.kind, language: state.language)) · \(metric)"
    }
}

// MARK: - WCAG AA Color Palette Tokens (Shared Across Views & Unit Tests)

/// Semantic hex palette for Lock Screen & Dynamic Island surfaces, aligned with `LioTheme`.
/// Every foreground/background combination is verified >= 4.5:1 (WCAG AA) in `LioLiveActivityTests`.
public nonisolated enum LioLiveActivityColorPalette {
    // Surfaces
    public static let lightCardSurface: UInt32 = 0xFAF6EF
    public static let lightElevatedSurface: UInt32 = 0xFFFFFF
    public static let darkCardSurface: UInt32 = 0x1C1622
    public static let dynamicIslandBlack: UInt32 = 0x000000

    // Primary & secondary text
    public static let lightInk: UInt32 = 0x1F1A15
    public static let lightInkSecondary: UInt32 = 0x564E47
    public static let darkInk: UInt32 = 0xF3EDE4
    public static let darkInkSecondary: UInt32 = 0xC2B6C9

    // Brand accents
    public static let lightVermilion: UInt32 = 0xB82E24
    public static let darkVermilion: UInt32 = 0xFF7B6B
    public static let lightPorcelain: UInt32 = 0x1F3A68
    public static let darkPorcelain: UInt32 = 0x93B5EE
    public static let lightJade: UInt32 = 0x145C42
    public static let darkJade: UInt32 = 0x58C9A1
    public static let lightAmber: UInt32 = 0x7A4E0B
    public static let darkAmber: UInt32 = 0xF2BA57

    // Text rendered on solid accent pills
    public static let onLightAccent: UInt32 = 0xFFFFFF
    public static let onDarkAccent: UInt32 = 0x16130F

    // Decorative track colors
    public static let lightTrack: UInt32 = 0xE4DACB
    public static let darkTrack: UInt32 = 0x3D3349

    public static func color(_ hex: UInt32, opacity: Double = 1) -> Color {
        Color(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }

    /// WCAG 2.x relative luminance contrast ratio between two opaque sRGB hex values.
    public static func contrastRatio(foreground: UInt32, background: UInt32) -> Double {
        func luminance(_ hex: UInt32) -> Double {
            let channels = [(hex >> 16) & 0xFF, (hex >> 8) & 0xFF, hex & 0xFF].map { raw -> Double in
                let value = Double(raw) / 255
                return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
            }
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
        }
        let lhs = luminance(foreground)
        let rhs = luminance(background)
        return (max(lhs, rhs) + 0.05) / (min(lhs, rhs) + 0.05)
    }
}

// MARK: - Runtime Abstraction & Controller

public enum LioLiveActivityDisabledReason: Equatable, Sendable {
    case featureFlagOff
    case systemActivitiesDisabled
}

public enum LioLiveActivityOutcome: Equatable, Sendable {
    case disabled(reason: LioLiveActivityDisabledReason)
    case started(activityID: String)
    case updated(activityID: String)
    case deduplicated(activityID: String)
    case throttled(activityID: String, retryAfter: TimeInterval)
    case ended(count: Int, immediate: Bool)
    case rejected(error: LioLiveActivityValidationError)
    case runtimeFailure(message: String)
}

@MainActor
public protocol LioLiveActivityRuntime {
    var areActivitiesEnabled: Bool { get }
    var activeActivityIDs: [String] { get }
    func request(
        activityID: String,
        kind: LioJourneyLiveActivityKind,
        state: LioJourneyLiveActivityContentState
    ) async throws -> String
    func update(activityID: String, state: LioJourneyLiveActivityContentState) async throws
    func end(activityID: String, finalState: LioJourneyLiveActivityContentState?, immediate: Bool) async
    func endAll(immediate: Bool) async
}

/// Safe cross-platform no-op runtime (used on macOS tests or when ActivityKit is unavailable).
@MainActor
public final class LioNoopLiveActivityRuntime: LioLiveActivityRuntime {
    public let areActivitiesEnabled = false
    public var activeActivityIDs: [String] { [] }

    public init() {}

    public func request(
        activityID: String,
        kind: LioJourneyLiveActivityKind,
        state: LioJourneyLiveActivityContentState
    ) async throws -> String {
        activityID
    }

    public func update(activityID: String, state: LioJourneyLiveActivityContentState) async throws {}
    public func end(activityID: String, finalState: LioJourneyLiveActivityContentState?, immediate: Bool) async {}
    public func endAll(immediate: Bool) async {}
}

#if canImport(ActivityKit) && os(iOS)
/// Production ActivityKit driver for Go2China Live Activities.
@available(iOS 17.0, *)
@MainActor
public final class LioSystemLiveActivityRuntime: LioLiveActivityRuntime {
    public init() {}

    public var areActivitiesEnabled: Bool {
        ActivityAuthorizationInfo().areActivitiesEnabled
    }

    public var activeActivityIDs: [String] {
        Activity<LioJourneyActivityAttributes>.activities.map(\.id)
    }

    public func request(
        activityID: String,
        kind: LioJourneyLiveActivityKind,
        state: LioJourneyLiveActivityContentState
    ) async throws -> String {
        let attributes = LioJourneyActivityAttributes(activityID: activityID, kind: kind)
        let content = ActivityContent(state: state, staleDate: nil)
        let activity = try Activity<LioJourneyActivityAttributes>.request(
            attributes: attributes,
            content: content,
            pushType: nil
        )
        return activity.id
    }

    public func update(activityID: String, state: LioJourneyLiveActivityContentState) async throws {
        await Self.performUpdate(activityID: activityID, state: state)
    }

    public func end(activityID: String, finalState: LioJourneyLiveActivityContentState?, immediate: Bool) async {
        await Self.performEnd(activityID: activityID, finalState: finalState, immediate: immediate)
    }

    public func endAll(immediate: Bool) async {
        await Self.performEndAll(immediate: immediate)
    }

    private nonisolated static func performUpdate(
        activityID: String,
        state: LioJourneyLiveActivityContentState
    ) async {
        guard let activity = Activity<LioJourneyActivityAttributes>.activities.first(where: { $0.id == activityID }) else {
            return
        }
        await activity.update(ActivityContent(state: state, staleDate: nil))
    }

    private nonisolated static func performEnd(
        activityID: String,
        finalState: LioJourneyLiveActivityContentState?,
        immediate: Bool
    ) async {
        guard let activity = Activity<LioJourneyActivityAttributes>.activities.first(where: { $0.id == activityID }) else {
            return
        }
        let policy: ActivityUIDismissalPolicy = immediate ? .immediate : .default
        let content = finalState.map { ActivityContent(state: $0, staleDate: nil) }
        await activity.end(content, dismissalPolicy: policy)
    }

    private nonisolated static func performEndAll(immediate: Bool) async {
        let policy: ActivityUIDismissalPolicy = immediate ? .immediate : .default
        for activity in Activity<LioJourneyActivityAttributes>.activities {
            await activity.end(nil, dismissalPolicy: policy)
        }
    }
}
#endif

/// Fail-closed `@MainActor` controller managing Live Activity start, idempotent deduplication,
/// update throttling, expiration cleanup, and mandatory sign-out / account-deletion dismissal.
///
/// NOTE: The feature flag provider defaults strictly to `false` (fail-closed) until JT registers
/// `space.go2china.app.widgets` and wires `G2C_LIVE_ACTIVITY_ENABLED` across `app_flags.json`
/// and `ios/App/Info.plist` (see `docs/release/live-activity-signing-checklist.md`).
@MainActor
public final class LioJourneyLiveActivityController {
    public static let defaultMinimumUpdateInterval: TimeInterval = 15

    private let runtime: any LioLiveActivityRuntime
    private let isFeatureEnabled: @MainActor () -> Bool
    private let minimumUpdateInterval: TimeInterval
    private let idGenerator: @MainActor () -> String

    public private(set) var activeActivityID: String?
    public private(set) var currentSnapshot: LioJourneyLiveActivitySnapshot?
    public private(set) var lastUpdateDate: Date?
    public private(set) var lastOutcome: LioLiveActivityOutcome?

    public var hasActiveActivity: Bool {
        activeActivityID != nil || !runtime.activeActivityIDs.isEmpty
    }

    public var currentState: LioJourneyLiveActivityContentState? {
        currentSnapshot?.contentState
    }

    public init(
        runtime: any LioLiveActivityRuntime = LioNoopLiveActivityRuntime(),
        isFeatureEnabled: @escaping @MainActor () -> Bool = { false },
        minimumUpdateInterval: TimeInterval = defaultMinimumUpdateInterval,
        idGenerator: @escaping @MainActor () -> String = { UUID().uuidString }
    ) {
        self.runtime = runtime
        self.isFeatureEnabled = isFeatureEnabled
        self.minimumUpdateInterval = max(0, minimumUpdateInterval)
        self.idGenerator = idGenerator
    }

    /// Starts or updates the active Live Activity.
    /// - Returns `.disabled` when the feature flag is off or system Live Activities are disabled.
    /// - Deduplicates identical semantic snapshots before applying update throttling.
    /// - Allows urgent transitions (overdue escalation or card-kind switches) to bypass throttling.
    @discardableResult
    public func startOrUpdate(
        snapshot: LioJourneyLiveActivitySnapshot,
        now: Date = .now
    ) async -> LioLiveActivityOutcome {
        guard isFeatureEnabled() else {
            return record(.disabled(reason: .featureFlagOff))
        }
        guard runtime.areActivitiesEnabled else {
            return record(.disabled(reason: .systemActivitiesDisabled))
        }

        // Defense-in-depth validation of the deep link even for pre-built snapshots.
        guard LioLiveActivityDeepLink.isAllowed(snapshot.deepLinkURL) else {
            return record(.rejected(error: .disallowedDeepLink))
        }

        // Reconcile if OS externally ended the active activity.
        if let activeID = activeActivityID, !runtime.activeActivityIDs.contains(activeID) {
            activeActivityID = nil
            currentSnapshot = nil
            lastUpdateDate = nil
        }

        if let activeID = activeActivityID {
            if currentSnapshot?.semanticPayloadKey == snapshot.semanticPayloadKey {
                return record(.deduplicated(activityID: activeID))
            }

            let isUrgentEscalation = (currentSnapshot?.isStayOverdue == false && snapshot.isStayOverdue)
                || (currentSnapshot?.kind != snapshot.kind)
            if !isUrgentEscalation,
               minimumUpdateInterval > 0,
               let previousDate = lastUpdateDate {
                let elapsed = now.timeIntervalSince(previousDate)
                if elapsed >= 0, elapsed < minimumUpdateInterval {
                    return record(.throttled(activityID: activeID, retryAfter: minimumUpdateInterval - elapsed))
                }
            }

            do {
                try await runtime.update(activityID: activeID, state: snapshot.contentState)
                currentSnapshot = snapshot
                lastUpdateDate = now
                return record(.updated(activityID: activeID))
            } catch {
                return record(.runtimeFailure(message: error.localizedDescription))
            }
        }

        let newID = idGenerator()
        do {
            let createdID = try await runtime.request(
                activityID: newID,
                kind: snapshot.kind,
                state: snapshot.contentState
            )
            activeActivityID = createdID
            currentSnapshot = snapshot
            lastUpdateDate = now
            return record(.started(activityID: createdID))
        } catch {
            return record(.runtimeFailure(message: error.localizedDescription))
        }
    }

    /// Immediately ends the active Live Activity when `now >= expiresAt`.
    @discardableResult
    public func endIfExpired(now: Date = .now, expiresAt: Date?) async -> LioLiveActivityOutcome? {
        guard let expiresAt, now >= expiresAt else { return nil }
        return await endCurrent(immediate: true)
    }

    /// Ends the current Live Activity and clears local tracking state.
    @discardableResult
    public func endCurrent(immediate: Bool = true) async -> LioLiveActivityOutcome {
        let existingID = activeActivityID
        let finalState = currentSnapshot?.contentState
        var count = 0
        if let existingID {
            await runtime.end(activityID: existingID, finalState: finalState, immediate: immediate)
            count = 1
        }
        clearLocalState()
        return record(.ended(count: count, immediate: immediate))
    }

    /// Mandatory cleanup on sign-out: always terminates every active Live Activity immediately,
    /// even if the feature flag or system setting was toggled off afterward.
    @discardableResult
    public func handleSignOut() async -> LioLiveActivityOutcome {
        await forceEndAllImmediately()
    }

    /// Mandatory cleanup on account deletion: always terminates every active Live Activity immediately,
    /// preventing stale Lock Screen surfaces after account removal or switching.
    @discardableResult
    public func handleAccountDeletion() async -> LioLiveActivityOutcome {
        await forceEndAllImmediately()
    }

    private func forceEndAllImmediately() async -> LioLiveActivityOutcome {
        var ids = Set(runtime.activeActivityIDs)
        if let activeActivityID {
            ids.insert(activeActivityID)
        }
        await runtime.endAll(immediate: true)
        clearLocalState()
        return record(.ended(count: ids.count, immediate: true))
    }

    private func clearLocalState() {
        activeActivityID = nil
        currentSnapshot = nil
        lastUpdateDate = nil
    }

    private func record(_ outcome: LioLiveActivityOutcome) -> LioLiveActivityOutcome {
        lastOutcome = outcome
        return outcome
    }
}
