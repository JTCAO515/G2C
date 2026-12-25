import Foundation

/// Closed 7-language set supported by Go2China and its Live Activities.
/// Kept inside `CJLioLiveActivity` so the Widget Extension shares the exact module
/// without linking the full `CJLioUser` app target.
public enum LioLanguage: String, CaseIterable, Codable, Hashable, Sendable {
    case english = "en"
    case chinese = "zh-Hans"
    case french = "fr-FR"
    case japanese = "ja-JP"
    case russian = "ru-RU"
    case spanish = "es"
    case korean = "ko-KR"

    /// Canonical BCP-47 tag aligned with `ShellLanguage` raw values.
    public var bcp47: String { rawValue }

    /// Canonical short wire code shared with backend APIs (`en`, `zh`, `fr`, `ja`, `ru`, `es`, `ko`).
    public var wireCode: String {
        switch self {
        case .english: "en"
        case .chinese: "zh"
        case .french: "fr"
        case .japanese: "ja"
        case .russian: "ru"
        case .spanish: "es"
        case .korean: "ko"
        }
    }

    /// Autonym shown inside language pickers.
    public var nativeDisplayName: String {
        switch self {
        case .english: "English"
        case .chinese: "简体中文"
        case .french: "Français"
        case .japanese: "日本語"
        case .russian: "Русский"
        case .spanish: "Español"
        case .korean: "한국어"
        }
    }

    /// True only for Simplified Chinese (`zh-Hans`). Japanese mixes kanji with kana and must not
    /// be treated as Han-only Chinese for font selection or local-track rules.
    public var isHanScript: Bool { self == .chinese }

    /// Explicit Foundation `Locale` bound to `bcp47`.
    public var locale: Locale { Locale(identifier: bcp47) }

    /// Normalizes a BCP-47, POSIX (`fr_FR`), or short code into the 7-language closed set.
    /// Unsupported languages (including `ar`, `de`, `zh-Hant`), empty strings, and malformed tags
    /// always fall back to `.english` — never `.chinese`.
    public init(normalizing raw: String) {
        self = Self.parseSupported(raw) ?? .english
    }

    /// Returns the matching supported language, or `nil` for unsupported/malformed tags
    /// (including `zh-Hant`, `zh-TW`, `zh-HK`, `zh-MO`, `ar`, and `de`).
    public static func parseSupported(_ raw: String) -> LioLanguage? {
        let normalized = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
            .replacingOccurrences(of: "_", with: "-")
        guard !normalized.isEmpty,
              !normalized.hasPrefix("-"),
              !normalized.hasSuffix("-"),
              !normalized.contains("--") else {
            return nil
        }
        let subtags = normalized.split(separator: "-")
        guard let primary = subtags.first else { return nil }
        switch primary {
        case "en": return .english
        case "zh":
            guard subtags.count > 1 else { return .chinese }
            switch subtags[1] {
            case "hans", "cn", "sg": return .chinese
            default: return nil
            }
        case "fr": return .french
        case "ja": return .japanese
        case "ru": return .russian
        case "es": return .spanish
        case "ko": return .korean
        default: return nil
        }
    }

    /// Legacy binary helper kept for compatibility; non-Chinese languages always fall back to `english`.
    public func text(_ english: String, _ chinese: String) -> String {
        self == .chinese ? chinese : english
    }
}

/// Shared layout tokens matching `LioTheme.Spacing` / `LioTheme.Radius.card`
/// for extension-safe Live Activity views without importing the app-only `CJLioUser` target.
public enum LioLiveActivityLayout {
    public enum Spacing {
        public static let xxs: Double = 4
        public static let xs: Double = 8
        public static let sm: Double = 12
        public static let md: Double = 16
    }

    public static let cardCornerRadius: Double = 20
}
