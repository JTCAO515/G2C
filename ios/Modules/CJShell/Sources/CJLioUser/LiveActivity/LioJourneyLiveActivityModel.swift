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
    /// Official venue timed-entry countdown (e.g., Palace Museum Meridian Gate window; zero PII / zero commission).
    case attractionEntry = "attraction_entry"
    /// Airport / station pickup waiting window (zero driver phone / order ID / guest full name).
    case pickupArrival = "pickup_arrival"
    /// 6-24h international layover return-to-airport turnback redline (zero PII: terminal code & countdown only).
    case layoverTurnback = "layover_turnback"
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
    public static let attractionEntry = URL(string: "go2china://live-activity/attraction-entry")!
    public static let pickupArrival = URL(string: "go2china://live-activity/pickup-arrival")!
    public static let layoverTurnback = URL(string: "go2china://live-activity/layover-turnback")!

    /// Exact allowlisted `(host, path)` pairs.
    private static let allowedTargets: Set<String> = [
        "show-card/driver",
        "live-activity/next-stop",
        "live-activity/transit",
        "live-activity/visa-stay",
        "live-activity/attraction-entry",
        "live-activity/pickup-arrival",
        "live-activity/layover-turnback"
    ]

    public static func defaultURL(for kind: LioJourneyLiveActivityKind) -> URL {
        switch kind {
        case .nextStop: driverCard
        case .transitCountdown: transitCountdown
        case .visaStayCountdown: visaStayCountdown
        case .attractionEntry: attractionEntry
        case .pickupArrival: pickupArrival
        case .layoverTurnback: layoverTurnback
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
        // Reject malformed empty-port authorities such as `go2china://show-card:/driver`
        // (where `URLComponents.port` is `nil` even though `:` is present).
        guard let schemeRange = raw.range(of: "://") else { return nil }
        let afterScheme = raw[schemeRange.upperBound...]
        let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
        guard !authority.isEmpty, !authority.contains(":") else { return nil }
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
        case privateNote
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
            // Passport numbers: explicit labels (8 languages, incl. spaced digits, Pass No, Reisepass)
            // or 1-2 letters + optional hyphen + 6-9 ASCII digits (distinct from flight/HSR codes).
            PatternRule(
                category: .passportNumber,
                regex: compile(#"(?:\b(?:passport|passeport|pasaporte|reisepass|passnummer)\b|\bpass\.|\bpass\s+(?:no\.?|num(?:ber)?|nr\.?|#)|护照(?:号码?|号)?|パスポート|여권|паспорт)\s*(?:no\.?|num(?:ber)?|nr\.?|#|号(?:码)?|番号|번호|номер)?\s*[:：#=\-]?\s*[A-Z0-9](?:[A-Z0-9 \-]{3,}[A-Z0-9])"#)
            ),
            PatternRule(
                category: .passportNumber,
                regex: compile(#"(?<![A-Z0-9])[A-Z]{1,2}-?[0-9]{6,9}(?![A-Z0-9])"#, options: [.caseInsensitive])
            ),
            // Chinese 18-digit Resident ID (17 digits + digit/X), allowing space/dot/hyphen separators.
            PatternRule(
                category: .nationalID,
                regex: compile(#"(?<![0-9])[1-9][0-9]{5}[\s.\-]?(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[\s.\-]?[0-9]{3}[0-9Xx](?![0-9])"#)
            ),
            PatternRule(
                category: .nationalID,
                regex: compile(#"(?:身份证(?:号码?|号)?)\s*[:：#=\-]?\s*[0-9][0-9\s.\-]{10,}[0-9Xx]"#)
            ),
            // Payment card numbers: 13-19 ASCII digits with optional space, dot, or hyphen separators.
            PatternRule(
                category: .paymentCard,
                regex: compile(#"(?<![0-9])(?:[0-9][ .\-]?){12,18}[0-9](?![0-9])"#)
            ),
            // Phone numbers: international +CC..., mainland CN 11-digit mobile (incl. dot separators),
            // parenthesized/area-code landlines, or labeled tel/phone.
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<![0-9A-Za-z])\+[0-9]{1,3}[\s.\-]?\(?[0-9]{1,4}\)?(?:[\s.\-]?[0-9]{2,4}){2,4}(?![0-9])"#)
            ),
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<![0-9])1[3-9][0-9][\s.\-]?[0-9]{4}[\s.\-]?[0-9]{4}(?![0-9])"#)
            ),
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<![0-9])(?:\(0[0-9]{2,3}\)\s*[0-9]{3,4}[\s.\-]?[0-9]{3,4}|0[0-9]{2,3}[\s.\-][0-9]{7,8})(?![0-9])"#)
            ),
            // North American 10-digit phone formats: (415) 555-0199, 415-555-0199, 415.555.0199.
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?<![0-9])(?:\([0-9]{3}\)\s*|[0-9]{3}[\-\.])[0-9]{3}[\-\.][0-9]{4}(?![0-9])"#)
            ),
            PatternRule(
                category: .phoneNumber,
                regex: compile(#"(?:\b(?:tel|phone|mobile|call|telefon|handy|mobil(?:nummer)?|rufnummer)\b|手机|电话|联系电话|携帯|전화|телефон)\s*[:：#=\-]?\s*\+?\(?[0-9][0-9\s().\-]{5,}"#)
            ),
            // Hotel room / suite / apartment / unit numbers (7 languages + numero sign + floor+room + #room).
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?:\b(?:room|rm|suite|ste|apt|apartment|unit|chambre|habitaci[oó]n|hab|cuarto|zimmer(?:nummer|nr\.?)?)\b|房间(?:号(?:码)?)?|房号|客室(?:番号)?|号室|객실\s*(?:번호)?|호실|комната|номер)\s*(?:no\.?|num(?:ber)?|nr\.?|#|号(?:码)?|番号|번호|номер)?\s*(?:为|是)?\s*[:：#.=\-]?\s*[A-Z]?-?[0-9]{1,5}(?:-[0-9]{1,4})?[A-Z]?"#)
            ),
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?:№)\s*[A-Z]?-?[0-9]{1,5}(?:-[0-9]{1,4})?[A-Z]?"#)
            ),
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?<![0-9])[0-9]{3,5}\s*(?:房(?:间)?|室|号(?:房|室)?|호실?|\b(?:room|rm|zimmer)\b)"#)
            ),
            // Chinese floor+room (e.g. `12楼805`, `8楼1203`) and standalone hash room (`#1208`, `#805A`).
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?<![0-9])[0-9]{1,2}楼[0-9]{3,4}[A-Z]?(?![0-9])"#)
            ),
            PatternRule(
                category: .hotelRoom,
                regex: compile(#"(?<![A-Z0-9])#\s*[0-9]{3,5}[A-Z]?(?![A-Z0-9])"#)
            ),
            // Booking / confirmation / PNR / order / ticket / PIN / password references (aligned with R12).
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:pnr|conf(?:irm(?:ation)?)?)\b\.?|确认(?:编号|号|码)|订单(?:编号|号|码)|预订(?:编号|号|码)|预定(?:编号|号|码)|取票(?:编号|号|码)|预约号|预约码|验证码|予約番号|예약\s*번호)(?:\s*(?:number|num|no\.?|code|ref(?:erence)?|id|#))*\s*[:：#.=\-]?\s*[A-Z0-9\-]{3,}"#)
            ),
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:pin|password)\b|密码)\s*[:：#=\-]\s*\S{3,}"#)
            ),
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:pin|password)\b|密码)\s+(?=[A-Z0-9\-]*[0-9])[A-Z0-9\-]{4,}"#)
            ),
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:booking|reservation|res|order|ref(?:erence)?|ticket|locator|voucher|record|r[eé]servation|confirmaci[oó]n|buchung(?:snummer|scode|snr\.?)?|reservierung(?:snummer|scode|snr\.?)?|best[äa]tigung(?:scode|snummer|snr\.?)?)\b\.?|бронирование|подтверждение)(?:\s+(?:number|num|no\.?|nr\.?|code|ref(?:erence)?|id|#)|[:：#=]|(?:\s+#))\s*[:：#.=\-]?\s*[A-Z0-9\-]{4,}"#)
            ),
            PatternRule(
                category: .confirmationCode,
                regex: compile(#"(?:\b(?:booking|reservation|res|order|ref(?:erence)?|ticket|locator|voucher|record|r[eé]servation|confirmaci[oó]n|buchung(?:snummer|scode|snr\.?)?|reservierung(?:snummer|scode|snr\.?)?|best[äa]tigung(?:scode|snummer|snr\.?)?)\b\.?|бронирование|подтверждение)\s+(?=[A-Z0-9\-]*[0-9])[A-Z0-9\-]{4,}"#)
            ),
            // Labeled full name / passenger / guest / booker fields (aligned with R12).
            PatternRule(
                category: .personNameLabel,
                regex: compile(#"(?:\b(?:guest|passenger|pax|traveler|traveller|holder|full\s*name|legal\s*name|name)\b|旅客姓名|真实姓名|姓名|旅客|乘客|入住人|住客|预订人|氏名|성명|пассажир|гость|hu[eé]sped|passager|gast|passagier|reisender?)\s*[:：=\-]\s*\S*"#)
            ),
            PatternRule(
                category: .personNameLabel,
                regex: compile(#"(?:\b(?:guest|passenger|pax|traveler|traveller|full\s*name|legal\s*name)\b|旅客姓名|真实姓名|姓名|旅客|乘客|入住人|住客|预订人|氏名|성명|пассажир|гость|hu[eé]sped|passager|gast|passagier|reisender?)\s+\S+"#)
            ),
            // Email addresses.
            PatternRule(
                category: .emailAddress,
                regex: compile(#"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}"#)
            ),
            // Personal allergy / medical disclosures must never appear on the Lock Screen (aligned with R12).
            PatternRule(
                category: .allergyOrMedical,
                regex: compile(#"\b(?:allerg(?:y|ic|ies|ie|ien|isch)|anaphyla\w*|peanuts?|tree\s*nuts?|shellfish|gluten|lactose|laktose|co?eliac|z[öo]liakie|epipen|diabet(?:es|ic)|insulin|asthma|penicillin|heart\s*disease|cardiac|blood\s*type|blutgruppe|medication|medikament\w*|prescription|rezept|medical|erdn[üu]ss\w*|erdnuess\w*|schalentiere?\w*|meeresfr[üu]chte?\w*|meeresfruechte?\w*|nussallergie|sesamallergie)\b|过敏|食物禁忌|花生|海鲜过敏|麸质|乳糖|糖尿病|哮喘|青霉素|心脏病|胰岛素|急救药|病史|血型|用药|allergie|アレルギー|알레르기|аллерги[яиюей]|alergia"#)
            ),
            // Private / personal notes & remarks must never leak onto Lock Screen or spoken audio (aligned with R12).
            PatternRule(
                category: .privateNote,
                regex: compile(#"(?:\b(?:(?:personal|private)\s+notes?|notes?|remarks?|secret|(?:pers[öo]nliche|private)\s+notiz(?:en)?|notiz(?:en)?)\b|私密备注|私人备注|备注)\s*[:：]|私密备注|私人备注"#)
            )
        ]
    }()

    /// Strict allowlist for flight or China HSR train codes (e.g., `CA981`, `MU5101`, `G1234`, `D301`, `C2001`).
    /// Uses ASCII `[0-9]` (not `\d`) so fullwidth digits such as `CA９８１` are strictly rejected.
    private static let transitCodeRegex = try! NSRegularExpression(
        pattern: #"^(?:[A-Z]{2}[0-9]{1,4}[A-Z]?|[GDCTKZYLSP][0-9]{1,4})$"#,
        options: []
    )

    /// Common Cyrillic and Greek homoglyphs of ASCII Latin letters for detection-only folding.
    private static let homoglyphMap: [Unicode.Scalar: Character] = [
        "\u{0410}": "A", "\u{0430}": "a", // Cyrillic A/a
        "\u{0412}": "B", "\u{0432}": "b", // Cyrillic Ve
        "\u{0415}": "E", "\u{0435}": "e", // Cyrillic Ie
        "\u{0401}": "E", "\u{0451}": "e", // Cyrillic Io
        "\u{0406}": "I", "\u{0456}": "i", // Cyrillic I
        "\u{0408}": "J", "\u{0458}": "j", // Cyrillic Je
        "\u{041A}": "K", "\u{043A}": "k", // Cyrillic Ka
        "\u{041C}": "M", "\u{043C}": "m", // Cyrillic Em
        "\u{041D}": "H", "\u{043D}": "h", // Cyrillic En
        "\u{041E}": "O", "\u{043E}": "o", // Cyrillic O
        "\u{0420}": "P", "\u{0440}": "p", // Cyrillic Er
        "\u{0421}": "C", "\u{0441}": "c", // Cyrillic Es
        "\u{0422}": "T", "\u{0442}": "t", // Cyrillic Te
        "\u{0423}": "Y", "\u{0443}": "y", // Cyrillic U
        "\u{0425}": "X", "\u{0445}": "x", // Cyrillic Ha
        "\u{0405}": "S", "\u{0455}": "s", // Cyrillic Dze
        "\u{050C}": "G", "\u{050D}": "g", // Cyrillic Komi Sje/G
        "\u{0501}": "d", "\u{051B}": "q", "\u{051D}": "w",
        "\u{0391}": "A", "\u{03B1}": "a", // Greek Alpha
        "\u{0392}": "B",                  // Greek Beta
        "\u{0395}": "E", "\u{03B5}": "e", // Greek Epsilon
        "\u{0396}": "Z",                  // Greek Zeta
        "\u{0397}": "H",                  // Greek Eta
        "\u{0399}": "I", "\u{03B9}": "i", // Greek Iota
        "\u{039A}": "K", "\u{03BA}": "k", // Greek Kappa
        "\u{039C}": "M",                  // Greek Mu
        "\u{039D}": "N",                  // Greek Nu
        "\u{039F}": "O", "\u{03BF}": "o", // Greek Omicron
        "\u{03A1}": "P", "\u{03C1}": "p", // Greek Rho
        "\u{03A4}": "T",                  // Greek Tau
        "\u{03A5}": "Y", "\u{03C5}": "y", // Greek Upsilon
        "\u{03A7}": "X", "\u{03C7}": "x"  // Greek Chi
    ]

    /// Strips control, format (bidi overrides, zero-width chars), and default-ignorable scalars
    /// (including CGJ `\u{034F}` and variation selectors) BEFORE collapsing whitespace runs into single spaces.
    public static func normalizeWhitespace(_ raw: String) -> String {
        guard !raw.isEmpty else { return "" }
        var output = ""
        output.reserveCapacity(raw.count)
        var pendingSpace = false

        for scalar in raw.unicodeScalars {
            // Preserve genuine control-category whitespace (tab, CR, LF, VT, FF, NEL) as separators.
            switch scalar.value {
            case 0x0009, 0x000A, 0x000B, 0x000C, 0x000D, 0x0085:
                if !output.isEmpty { pendingSpace = true }
                continue
            default:
                break
            }

            let category = scalar.properties.generalCategory
            // Strip invisible/control/format/default-ignorable scalars BEFORE whitespace checks
            // because Foundation's CharacterSet.whitespacesAndNewlines includes U+200B (category .format).
            if category == .control
                || category == .format
                || scalar.properties.isDefaultIgnorableCodePoint
                || scalar.properties.isVariationSelector
                || scalar.value == 0x034F {
                continue
            }

            if category == .spaceSeparator
                || category == .lineSeparator
                || category == .paragraphSeparator
                || CharacterSet.whitespacesAndNewlines.contains(scalar) {
                if !output.isEmpty { pendingSpace = true }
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

    private static func unifyDashes(_ text: String) -> String {
        var output = ""
        output.reserveCapacity(text.count)
        for scalar in text.unicodeScalars {
            switch scalar.value {
            case 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
                output.append("-")
            default:
                output.unicodeScalars.append(scalar)
            }
        }
        return output
    }

    private static func foldCombiningMarks(_ text: String) -> String {
        var output = ""
        output.reserveCapacity(text.count)
        for scalar in text.decomposedStringWithCanonicalMapping.unicodeScalars {
            if scalar.properties.generalCategory == .nonspacingMark {
                continue
            }
            output.unicodeScalars.append(scalar)
        }
        return output.precomposedStringWithCanonicalMapping
    }

    private static func foldHomoglyphs(_ text: String) -> String {
        var output = ""
        output.reserveCapacity(text.count)
        for scalar in text.unicodeScalars {
            if let mapped = homoglyphMap[scalar] {
                output.append(mapped)
            } else {
                output.unicodeScalars.append(scalar)
            }
        }
        return output
    }

    private static func scanningVariants(for raw: String) -> [String] {
        let normalized = normalizeWhitespace(raw)
        guard !normalized.isEmpty else { return [] }
        let nfkc = unifyDashes(normalized.precomposedStringWithCompatibilityMapping)
        let accentFolded = foldCombiningMarks(nfkc)
        let homoglyphFolded = foldHomoglyphs(accentFolded)

        var variants: [String] = []
        for candidate in [normalized, nfkc, accentFolded, homoglyphFolded] where !candidate.isEmpty {
            if !variants.contains(candidate) {
                variants.append(candidate)
            }
        }
        return variants
    }

    public static func matchedCategories(in raw: String) -> [PIICategory] {
        let variants = scanningVariants(for: raw)
        guard !variants.isEmpty else { return [] }
        var seen: Set<PIICategory> = []
        var found: [PIICategory] = []
        for candidate in variants {
            let range = NSRange(candidate.startIndex..<candidate.endIndex, in: candidate)
            for rule in rules {
                if !seen.contains(rule.category),
                   rule.regex.firstMatch(in: candidate, options: [], range: range) != nil {
                    seen.insert(rule.category)
                    found.append(rule.category)
                }
            }
        }
        return found
    }

    public static func containsForbiddenPII(_ raw: String) -> Bool {
        !matchedCategories(in: raw).isEmpty
    }

    /// True if `text` contains at least one CJK Unified Ideograph suitable for `zh-CN` Mandarin TTS.
    public static func containsHanCharacters(_ text: String) -> Bool {
        text.unicodeScalars.contains { scalar in
            (0x4E00...0x9FFF).contains(scalar.value)
                || (0x3400...0x4DBF).contains(scalar.value)
        }
    }

    /// Fail-closed lock-screen sanitizer: if ANY PII category matches either before or after
    /// truncating to `maxLength`, returns `""` so callers fall back to a safe localized scene label.
    /// This eliminates partial leaks such as residual surnames, confirmation codes, room digits, or allergens.
    public static func stripPII(_ raw: String, maxLength: Int) -> String {
        guard maxLength > 0 else { return "" }
        let normalized = normalizeWhitespace(raw)
        guard !normalized.isEmpty else { return "" }
        guard matchedCategories(in: normalized).isEmpty else {
            return ""
        }
        let truncated = String(normalized.prefix(maxLength)).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !truncated.isEmpty, matchedCategories(in: truncated).isEmpty else {
            return ""
        }
        return truncated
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
        let truncatedTitle = String(cleanTitle.prefix(Self.maxPrimaryTitleLength))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !truncatedTitle.isEmpty else {
            throw LioLiveActivityValidationError.emptyPrimaryTitle
        }
        let truncatedTitlePII = LioLiveActivityPrivacyGuard.matchedCategories(in: truncatedTitle)
        guard truncatedTitlePII.isEmpty else {
            throw LioLiveActivityValidationError.containsSensitiveContent(
                field: "primaryTitle",
                categories: truncatedTitlePII
            )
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
                let truncatedSubtitle = String(trimmed.prefix(Self.maxSecondarySubtitleLength))
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                let truncatedSubtitlePII = LioLiveActivityPrivacyGuard.matchedCategories(in: truncatedSubtitle)
                guard truncatedSubtitlePII.isEmpty else {
                    throw LioLiveActivityValidationError.containsSensitiveContent(
                        field: "secondarySubtitle",
                        categories: truncatedSubtitlePII
                    )
                }
                cleanSubtitle = truncatedSubtitle.isEmpty ? nil : truncatedSubtitle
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
        let truncatedCountdown = String(cleanCountdown.prefix(Self.maxCountdownLabelLength))
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let truncatedCountdownPII = LioLiveActivityPrivacyGuard.matchedCategories(in: truncatedCountdown)
        guard truncatedCountdownPII.isEmpty else {
            throw LioLiveActivityValidationError.containsSensitiveContent(
                field: "countdownLabel",
                categories: truncatedCountdownPII
            )
        }

        let candidateURL = deepLinkURL ?? LioLiveActivityDeepLink.defaultURL(for: kind)
        guard let validatedURL = LioLiveActivityDeepLink.validated(candidateURL) else {
            throw LioLiveActivityValidationError.disallowedDeepLink
        }

        self.kind = kind
        self.primaryTitle = truncatedTitle
        self.secondarySubtitle = cleanSubtitle
        self.transitCode = cleanTransit
        self.progress = Self.clampProgress(progress)
        self.countdownTargetEpoch = countdownTargetEpoch.flatMap { $0.isFinite ? $0 : nil }
        self.countdownLabel = truncatedCountdown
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

    private init(
        safeFallbackKind kind: LioJourneyLiveActivityKind,
        progress: Double,
        countdownTargetEpoch: TimeInterval?,
        rawRemainingStayDays: Int,
        language: LioLanguage,
        updatedAt: Date
    ) {
        self.kind = kind
        self.primaryTitle = String(
            LioLiveActivityCopy.kindLabel(kind, language: language).prefix(Self.maxPrimaryTitleLength)
        )
        self.secondarySubtitle = nil
        self.transitCode = nil
        self.progress = Self.clampProgress(progress)
        self.countdownTargetEpoch = countdownTargetEpoch.flatMap { $0.isFinite ? $0 : nil }
        self.countdownLabel = ""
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
        self.deepLinkURL = LioLiveActivityDeepLink.defaultURL(for: kind)
        self.updatedAtEpoch = updatedAt.timeIntervalSince1970.isFinite ? updatedAt.timeIntervalSince1970 : 0
    }

    /// Safe redacting constructor: clears any field tainted by PII (fail-closed) instead of throwing,
    /// falls back to the canonical safe scene label and deep link when needed, and never crashes.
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

        do {
            return try LioJourneyLiveActivitySnapshot(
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
        } catch {
            return LioJourneyLiveActivitySnapshot(
                safeFallbackKind: kind,
                progress: progress,
                countdownTargetEpoch: countdownTargetEpoch,
                rawRemainingStayDays: rawRemainingStayDays,
                language: language,
                updatedAt: updatedAt
            )
        }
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

// MARK: - 8-Language Copy & VoiceOver Accessibility Summaries

/// Complete 8-language copy (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`, `de-DE`)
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
            case .german: "Nächster Stopp"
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
            case .german: "Abfahrts-Countdown"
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
            case .german: "Visafreier Aufenthalt"
            }
        case .attractionEntry:
            switch language {
            case .english: "Venue entry"
            case .chinese: "官方入园倒计时"
            case .french: "Entrée du site"
            case .japanese: "公式入場カウントダウン"
            case .russian: "Вход на объект"
            case .spanish: "Entrada al recinto"
            case .korean: "공식 입장 카운트다운"
            case .german: "Einlass-Countdown"
            }
        case .pickupArrival:
            switch language {
            case .english: "Airport pickup"
            case .chinese: "接机等候"
            case .french: "Accueil aéroport"
            case .japanese: "空港送迎待機"
            case .russian: "Встреча в аэропорту"
            case .spanish: "Recogida en aeropuerto"
            case .korean: "공항 픽업 대기"
            case .german: "Flughafenabholung"
            }
        case .layoverTurnback:
            switch language {
            case .english: "Layover turnback"
            case .chinese: "中转返程红线"
            case .french: "Retour aéroport"
            case .japanese: "乗継帰路リミット"
            case .russian: "Возврат в аэропорт"
            case .spanish: "Regreso al aeropuerto"
            case .korean: "환승 공항 복귀"
            case .german: "Rückkehr-Limit"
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
        case .german: "Fahrerkarte zeigen"
        }
    }

    public static func attractionEntryAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Entry guide"
        case .chinese: "入园指引"
        case .french: "Guide d’entrée"
        case .japanese: "入場ガイド"
        case .russian: "Гид по входу"
        case .spanish: "Guía de entrada"
        case .korean: "입장 안내"
        case .german: "Einlass-Hinweis"
        }
    }

    public static func pickupCardAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Pickup card"
        case .chinese: "接机举牌"
        case .french: "Panneau d’accueil"
        case .japanese: "送迎ボード"
        case .russian: "Табличка встречи"
        case .spanish: "Cartel de recogida"
        case .korean: "픽업 안내 카드"
        case .german: "Abholschild"
        }
    }

    public static func advanceNextStopAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Next stop"
        case .chinese: "下一站"
        case .french: "Étape suivante"
        case .japanese: "次の地点へ"
        case .russian: "Дальше"
        case .spanish: "Siguiente parada"
        case .korean: "다음 일정"
        case .german: "Weiter"
        }
    }

    public static func speakChineseAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Speak Chinese"
        case .chinese: "外放中文"
        case .french: "Parler chinois"
        case .japanese: "中国語で再生"
        case .russian: "Озвучить"
        case .spanish: "Hablar en chino"
        case .korean: "중국어 재생"
        case .german: "Chinesisch abspielen"
        }
    }

    public static func layoverTurnbackAction(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Terminal driver card"
        case .chinese: "航站楼司机卡"
        case .french: "Carte terminal"
        case .japanese: "空港運転手カード"
        case .russian: "Карта в терминал"
        case .spanish: "Tarjeta de terminal"
        case .korean: "터미널 기사 카드"
        case .german: "Terminal-Karte"
        }
    }

    public static func primaryActionLabel(for kind: LioJourneyLiveActivityKind, language: LioLanguage) -> String {
        switch kind {
        case .nextStop: driverCardAction(language)
        case .pickupArrival: pickupCardAction(language)
        case .attractionEntry: attractionEntryAction(language)
        case .layoverTurnback: layoverTurnbackAction(language)
        case .transitCountdown, .visaStayCountdown: openJourneyAction(language)
        }
    }

    /// Generates a strictly PII-free Mandarin spoken phrase for the Lock Screen / Dynamic Island
    /// audio intent (`Speak Chinese` / `外放中文`).
    /// Only embeds destination text when it passes `LioLiveActivityPrivacyGuard.stripPII` AND contains
    /// Chinese Han characters — never feeds English place names into a `zh-CN` synthesizer.
    public static func spokenChineseDirective(for state: LioJourneyLiveActivityContentState) -> String {
        let candidateTitle = LioLiveActivityPrivacyGuard.stripPII(
            state.primaryTitle,
            maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength
        )
        let candidateSubtitle = state.secondarySubtitle.map {
            LioLiveActivityPrivacyGuard.stripPII($0, maxLength: LioJourneyLiveActivitySnapshot.maxPrimaryTitleLength)
        } ?? ""
        let safeChinesePlace: String = {
            if !candidateTitle.isEmpty, LioLiveActivityPrivacyGuard.containsHanCharacters(candidateTitle) {
                return candidateTitle
            }
            if !candidateSubtitle.isEmpty, LioLiveActivityPrivacyGuard.containsHanCharacters(candidateSubtitle) {
                return candidateSubtitle
            }
            return ""
        }()

        switch state.kind {
        case .pickupArrival:
            if !safeChinesePlace.isEmpty {
                return "您好，我在\(safeChinesePlace)等候接机，请问出口在哪里？谢谢！"
            }
            return "您好，我在到达出口等候接机，请问在哪里汇合？谢谢！"
        case .attractionEntry:
            if !safeChinesePlace.isEmpty {
                return "您好，请问去\(safeChinesePlace)的官方检票入口怎么走？谢谢！"
            }
            return "您好，请问景区官方检票入口怎么走？谢谢！"
        case .transitCountdown:
            if let code = LioLiveActivityPrivacyGuard.validatedTransitCode(state.transitCode) {
                return "您好，请问\(code)的检票口或登机口怎么走？谢谢！"
            }
            if !safeChinesePlace.isEmpty {
                return "您好，请问去\(safeChinesePlace)怎么走？谢谢！"
            }
            return "您好，请问检票口或登机口怎么走？谢谢！"
        case .layoverTurnback:
            if !safeChinesePlace.isEmpty {
                return "师傅您好，我要赶国际航班，请送我到\(safeChinesePlace)，谢谢！"
            }
            return "师傅您好，我要赶国际航班，请送我到国际出发航站楼，谢谢！"
        case .nextStop, .visaStayCountdown:
            if !safeChinesePlace.isEmpty {
                return "师傅您好，请问去\(safeChinesePlace)怎么走？谢谢！"
            }
            return "您好，请问可以帮我指一下路吗？谢谢！"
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
        case .german: "Reise öffnen"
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
        case .german: clamped == 1 ? "Noch 1 Tag" : "Noch \(clamped) Tage"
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
        case .german: "Heute letzter Tag"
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
        case .german: "\(clamped) T. überfällig"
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
        case .german: "Ausreise prüfen"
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
        case .german: "Im Plan"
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
        case .german: "Live-Aktivitäten sind auf diesem iPhone deaktiviert."
        }
    }

    public static func arrivalToday(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Arrival today"
        case .chinese: "今日抵达"
        case .french: "Arrivée aujourd’hui"
        case .japanese: "本日到着"
        case .russian: "Прибытие сегодня"
        case .spanish: "Llegada hoy"
        case .korean: "오늘 도착"
        case .german: "Ankunft heute"
        }
    }

    public static func departureToday(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Departure today"
        case .chinese: "今日离境"
        case .french: "Départ aujourd’hui"
        case .japanese: "本日出国"
        case .russian: "Вылет сегодня"
        case .spanish: "Salida hoy"
        case .korean: "오늘 출국"
        case .german: "Abreise heute"
        }
    }

    public static func departureTomorrow(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Departure tomorrow"
        case .chinese: "明日出发"
        case .french: "Départ demain"
        case .japanese: "明日出発"
        case .russian: "Вылет завтра"
        case .spanish: "Salida mañana"
        case .korean: "내일 출발"
        case .german: "Abreise morgen"
        }
    }

    public static func intercityToday(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Intercity transit today"
        case .chinese: "今日城际交通"
        case .french: "Trajet interurbain aujourd’hui"
        case .japanese: "本日の都市間移動"
        case .russian: "Межгород сегодня"
        case .spanish: "Trayecto interurbano hoy"
        case .korean: "오늘 도시간 이동"
        case .german: "Fernfahrt heute"
        }
    }

    public static func todayLabel(_ language: LioLanguage) -> String {
        switch language {
        case .english: "Today"
        case .chinese: "今天"
        case .french: "Aujourd’hui"
        case .japanese: "今日"
        case .russian: "Сегодня"
        case .spanish: "Hoy"
        case .korean: "오늘"
        case .german: "Heute"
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
        if state.kind == .nextStop
            || state.kind == .pickupArrival
            || state.kind == .attractionEntry
            || state.kind == .layoverTurnback {
            parts.append(primaryActionLabel(for: state.kind, language: language))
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
    private let interactiveStore: LioLiveActivityInteractiveStore?
    private var accountScopeSegment: String?
    private var lifecycleGeneration: UInt64 = 0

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
        idGenerator: @escaping @MainActor () -> String = { UUID().uuidString },
        interactiveStore: LioLiveActivityInteractiveStore? = .shared,
        accountScopeSegment: String? = nil
    ) {
        self.runtime = runtime
        self.isFeatureEnabled = isFeatureEnabled
        self.minimumUpdateInterval = max(0, minimumUpdateInterval)
        self.idGenerator = idGenerator
        self.interactiveStore = interactiveStore
        self.accountScopeSegment = LioSharedQuickJourneyState.validatedScopeSegment(accountScopeSegment)
    }

    /// Updates the active non-PII account scope segment (16-char hex digest) used to fence
    /// App Group widget/intent snapshots against cross-account leakage.
    public func setAccountScopeSegment(_ segment: String?) {
        let validated = LioSharedQuickJourneyState.validatedScopeSegment(segment)
        if accountScopeSegment != validated {
            interactiveStore?.clearAll()
        }
        accountScopeSegment = validated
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

        // Adopt an existing OS-managed activity after process restart (avoiding duplicate cards)
        // and immediately dismiss any extra duplicates.
        if activeActivityID == nil, !runtime.activeActivityIDs.isEmpty {
            let existingIDs = runtime.activeActivityIDs
            let adoptedID = existingIDs[0]
            let generation = lifecycleGeneration
            if existingIDs.count > 1 {
                for extraID in existingIDs.dropFirst() {
                    await runtime.end(activityID: extraID, finalState: nil, immediate: true)
                    guard generation == lifecycleGeneration else {
                        return .ended(count: existingIDs.count, immediate: true)
                    }
                }
            }
            activeActivityID = adoptedID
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

            let generation = lifecycleGeneration
            do {
                try await runtime.update(activityID: activeID, state: snapshot.contentState)
                guard generation == lifecycleGeneration else {
                    return .ended(count: 0, immediate: true)
                }
                currentSnapshot = snapshot
                lastUpdateDate = now
                interactiveStore?.syncFromLiveActivitySnapshot(snapshot, accountScopeSegment: accountScopeSegment)
                return record(.updated(activityID: activeID))
            } catch {
                guard generation == lifecycleGeneration else {
                    return .ended(count: 0, immediate: true)
                }
                return record(.runtimeFailure(message: error.localizedDescription))
            }
        }

        let newID = idGenerator()
        let generation = lifecycleGeneration
        do {
            let createdID = try await runtime.request(
                activityID: newID,
                kind: snapshot.kind,
                state: snapshot.contentState
            )
            guard generation == lifecycleGeneration else {
                await runtime.end(activityID: createdID, finalState: nil, immediate: true)
                return .ended(count: 1, immediate: true)
            }
            activeActivityID = createdID
            currentSnapshot = snapshot
            lastUpdateDate = now
            interactiveStore?.syncFromLiveActivitySnapshot(snapshot, accountScopeSegment: accountScopeSegment)
            return record(.started(activityID: createdID))
        } catch {
            guard generation == lifecycleGeneration else {
                return .ended(count: 0, immediate: true)
            }
            return record(.runtimeFailure(message: error.localizedDescription))
        }
    }

    /// Immediately ends the active Live Activity when `now >= expiresAt`.
    @discardableResult
    public func endIfExpired(now: Date = .now, expiresAt: Date?) async -> LioLiveActivityOutcome? {
        guard let expiresAt, now >= expiresAt else { return nil }
        return await endCurrent(immediate: true)
    }

    /// Synchronously invalidates any in-flight start/update requests before an async dismissal runs,
    /// and immediately purges App Group widget/intent state + reloads widget timelines.
    public func invalidateAndCancelPending() {
        lifecycleGeneration &+= 1
        clearLocalState()
        interactiveStore?.clearAll()
    }

    /// Ends the current Live Activity (plus any OS-tracked orphan activities after restart)
    /// and clears local tracking state.
    @discardableResult
    public func endCurrent(immediate: Bool = true) async -> LioLiveActivityOutcome {
        lifecycleGeneration &+= 1
        let existingID = activeActivityID
        let finalState = currentSnapshot?.contentState
        var ids = Set(runtime.activeActivityIDs)
        if let existingID {
            ids.insert(existingID)
        }
        if let existingID, ids == [existingID] {
            await runtime.end(activityID: existingID, finalState: finalState, immediate: immediate)
        } else if !ids.isEmpty {
            await runtime.endAll(immediate: immediate)
        }
        clearLocalState()
        return record(.ended(count: ids.count, immediate: immediate))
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
        lifecycleGeneration &+= 1
        interactiveStore?.clearAll()
        var ids = Set(runtime.activeActivityIDs)
        if let activeActivityID {
            ids.insert(activeActivityID)
        }
        await runtime.endAll(immediate: true)
        clearLocalState()
        interactiveStore?.clearAll()
        return record(.ended(count: ids.count, immediate: true))
    }

    private func clearLocalState() {
        activeActivityID = nil
        currentSnapshot = nil
        lastUpdateDate = nil
        accountScopeSegment = nil
    }

    private func record(_ outcome: LioLiveActivityOutcome) -> LioLiveActivityOutcome {
        lastOutcome = outcome
        return outcome
    }
}
