import Foundation

/// Build/runtime rollout policy for the 8-language architecture (`zh-Hans / en / fr / ja / ru / es / ko / de`).
///
/// Defaults to all 8 supported languages unlocked (`eightLanguageEnabled = true`).
/// Callers may still construct an explicit restricted policy (`sevenLanguageEnabled: false`)
/// for gated fallback tests or emergency kill-switch verification.
public struct LioI18nPolicy: Equatable, Sendable {
    /// Always-enabled languages across all builds.
    public static let baselineLanguages: Set<LioLanguage> = [.english, .chinese]

    /// Dual-track invariant (I18N-01..05): the bright face of every Show Card shown
    /// to local Chinese staff or drivers is permanently locked to Simplified Chinese.
    public static let showCardFaceLanguage: LioLanguage = .chinese

    /// Default policy: full 8-language experience unlocked.
    public static let defaultPolicy = LioI18nPolicy()

    public let sevenLanguageEnabled: Bool
    public var eightLanguageEnabled: Bool { sevenLanguageEnabled }
    public let enabledLanguages: Set<LioLanguage>

    public init(
        sevenLanguageEnabled: Bool = true,
        enabledLanguages: Set<LioLanguage> = Set(LioLanguage.allCases)
    ) {
        self.sevenLanguageEnabled = sevenLanguageEnabled
        if sevenLanguageEnabled {
            self.enabledLanguages = enabledLanguages.union(Self.baselineLanguages)
        } else {
            self.enabledLanguages = Self.baselineLanguages
        }
    }

    /// Builds a policy from a comma-separated tag list (e.g. `"ja,ko,de"`).
    /// Unsupported entries (such as `"ar"` or `"zh-Hant"`) are ignored rather than
    /// coerced to `.english`.
    public init(sevenLanguageEnabled: Bool, enabledLanguageList: String) {
        let parsed = Set(
            enabledLanguageList
                .split(separator: ",")
                .compactMap { LioLanguage.parseSupported(String($0)) }
        )
        self.init(sevenLanguageEnabled: sevenLanguageEnabled, enabledLanguages: parsed)
    }

    public func isEnabled(_ language: LioLanguage) -> Bool {
        enabledLanguages.contains(language)
    }

    /// Returns `requested` when enabled, otherwise falls back safely to `.english` (never `.chinese`).
    public func effectiveLanguage(for requested: LioLanguage) -> LioLanguage {
        isEnabled(requested) ? requested : .english
    }

    /// Normalizes a raw language tag and clamps disabled/unsupported languages to `.english`.
    public func effectiveLanguage(forTag raw: String) -> LioLanguage {
        effectiveLanguage(for: LioLanguage(normalizing: raw))
    }

    /// Enabled languages in canonical picker order.
    public var orderedEnabledLanguages: [LioLanguage] {
        LioLanguage.allCases.filter { enabledLanguages.contains($0) }
    }
}

/// CLDR cardinal plural categories used across the 7 supported languages.
public enum LioPluralCategory: String, CaseIterable, Codable, Hashable, Sendable {
    case zero, one, two, few, many, other

    /// Evaluates the CLDR cardinal rule for an integer (`v = 0`).
    ///
    /// Covers Russian's 3 integer categories (`one` / `few` / `many`), French/Spanish `many`
    /// at non-zero exact millions, French `0`/`1` as `one`, English/Spanish `1` as `one`,
    /// and East Asian (`zh`/`ja`/`ko`) invariantly returning `other`.
    public static func integer(_ count: Int, for language: LioLanguage) -> LioPluralCategory {
        let i = UInt64(count.magnitude)
        switch language {
        case .chinese, .japanese, .korean:
            return .other
        case .english, .german:
            return i == 1 ? .one : .other
        case .french:
            if i == 0 || i == 1 { return .one }
            if i % 1_000_000 == 0 { return .many }
            return .other
        case .spanish:
            if i == 1 { return .one }
            if i != 0 && i % 1_000_000 == 0 { return .many }
            return .other
        case .russian:
            let mod10 = i % 10
            let mod100 = i % 100
            if mod10 == 1 && mod100 != 11 { return .one }
            if (2...4).contains(mod10) && !(12...14).contains(mod100) { return .few }
            return .many
        }
    }

    /// Evaluates the CLDR cardinal rule when visible fraction digits may be present (`v >= 0`).
    ///
    /// For Russian, any non-zero visible fraction digit count (`v > 0`, e.g. `1.5`) yields `.other`.
    public static func decimal(
        integerPart: Int,
        fractionDigits: Int,
        hasNonZeroFraction: Bool = true,
        for language: LioLanguage
    ) -> LioPluralCategory {
        let v = max(0, fractionDigits)
        if v == 0 {
            return integer(integerPart, for: language)
        }
        let i = UInt64(integerPart.magnitude)
        switch language {
        case .chinese, .japanese, .korean, .english, .russian, .german:
            return .other
        case .french:
            return (i == 0 || i == 1) ? .one : .other
        case .spanish:
            return (i == 1 && !hasNonZeroFraction) ? .one : .other
        }
    }
}

/// Template bundle keyed by CLDR plural category, always requiring `other` as fallback.
public struct LioPluralForms: Equatable, Codable, Sendable {
    public let zero: String?
    public let one: String?
    public let two: String?
    public let few: String?
    public let many: String?
    public let other: String

    public init(
        zero: String? = nil,
        one: String? = nil,
        two: String? = nil,
        few: String? = nil,
        many: String? = nil,
        other: String
    ) {
        self.zero = zero
        self.one = one
        self.two = two
        self.few = few
        self.many = many
        self.other = other
    }

    public func template(for category: LioPluralCategory) -> String {
        switch category {
        case .zero: zero ?? other
        case .one: one ?? other
        case .two: two ?? other
        case .few: few ?? other
        case .many: many ?? other
        case .other: other
        }
    }

    public func resolve(count: Int, for language: LioLanguage) -> String {
        template(for: LioPluralCategory.integer(count, for: language))
    }

    public func resolveDecimal(
        integerPart: Int,
        fractionDigits: Int,
        hasNonZeroFraction: Bool = true,
        for language: LioLanguage
    ) -> String {
        template(for: LioPluralCategory.decimal(
            integerPart: integerPart,
            fractionDigits: fractionDigits,
            hasNonZeroFraction: hasNonZeroFraction,
            for: language
        ))
    }
}

/// Locale-explicit Foundation formatting wrappers avoiding hand-built date, list, and number strings.
public enum LioLocalizedFormat {
    public enum ListKind: Sendable {
        case and, or
    }

    public static func date(
        _ value: Date,
        dateStyle: Date.FormatStyle.DateStyle = .abbreviated,
        timeStyle: Date.FormatStyle.TimeStyle = .omitted,
        language: LioLanguage,
        timeZone: TimeZone = .current
    ) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = language.locale
        calendar.timeZone = timeZone
        let style = Date.FormatStyle(
            date: dateStyle,
            time: timeStyle,
            locale: language.locale,
            calendar: calendar,
            timeZone: timeZone
        )
        return style.format(value)
    }

    public static func monthDay(
        _ value: Date,
        language: LioLanguage,
        timeZone: TimeZone = .current
    ) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = language.locale
        calendar.timeZone = timeZone
        let style = Date.FormatStyle(
            locale: language.locale,
            calendar: calendar,
            timeZone: timeZone
        ).month(.abbreviated).day()
        return style.format(value)
    }

    public static func time(
        _ value: Date,
        language: LioLanguage,
        timeZone: TimeZone = .current
    ) -> String {
        date(value, dateStyle: .omitted, timeStyle: .shortened, language: language, timeZone: timeZone)
    }

    public static func integer(_ value: Int, language: LioLanguage) -> String {
        IntegerFormatStyle<Int>(locale: language.locale).format(value)
    }

    public static func list(
        _ items: [String],
        kind: ListKind = .and,
        width: ListFormatStyle<StringStyle, [String]>.Width = .standard,
        language: LioLanguage
    ) -> String {
        guard !items.isEmpty else { return "" }
        if items.count == 1 { return items[0] }
        let listType: ListFormatStyle<StringStyle, [String]>.ListType = kind == .and ? .and : .or
        return items.formatted(.list(type: listType, width: width).locale(language.locale))
    }
}

/// Strongly typed localization keys for the Phase 1 foundation catalog.
public enum LioCopyKey: String, CaseIterable, Codable, Hashable, Sendable {
    case commonCancel = "common.cancel"
    case commonDone = "common.done"
    case commonRetry = "common.retry"
    case commonBack = "common.back"
    case languagePickerTitle = "settings.language.title"
    case tripDayCount = "trip.day_count"
}

/// Single-language string and plural template table for `LioLocalizer`.
public struct LioStringTable: Equatable, Sendable {
    public let language: LioLanguage
    public let entries: [LioCopyKey: String]
    public let pluralEntries: [LioCopyKey: LioPluralForms]

    public init(
        language: LioLanguage,
        entries: [LioCopyKey: String] = [:],
        pluralEntries: [LioCopyKey: LioPluralForms] = [:]
    ) {
        self.language = language
        self.entries = entries
        self.pluralEntries = pluralEntries
    }
}

/// Strongly typed lookup with policy clamping and English-only fallback.
public struct LioLocalizer: Sendable {
    public let tables: [LioLanguage: LioStringTable]
    public let policy: LioI18nPolicy

    /// Built-in 8-language foundation tables (`en`, `zh-Hans`, `fr`, `ja`, `ru`, `es`, `ko`, `de`).
    public static let foundationTables: [LioLanguage: LioStringTable] = [
        .english: LioStringTable(
            language: .english,
            entries: [
                .commonCancel: "Cancel",
                .commonDone: "Done",
                .commonRetry: "Try again",
                .commonBack: "Back",
                .languagePickerTitle: "Language",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(one: "{count} day", other: "{count} days"),
            ]
        ),
        .chinese: LioStringTable(
            language: .chinese,
            entries: [
                .commonCancel: "取消",
                .commonDone: "完成",
                .commonRetry: "重试",
                .commonBack: "返回",
                .languagePickerTitle: "语言",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(other: "{count} 天"),
            ]
        ),
        .french: LioStringTable(
            language: .french,
            entries: [
                .commonCancel: "Annuler",
                .commonDone: "Terminé",
                .commonRetry: "Réessayer",
                .commonBack: "Retour",
                .languagePickerTitle: "Langue",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(one: "{count} jour", other: "{count} jours"),
            ]
        ),
        .japanese: LioStringTable(
            language: .japanese,
            entries: [
                .commonCancel: "キャンセル",
                .commonDone: "完了",
                .commonRetry: "再試行",
                .commonBack: "戻る",
                .languagePickerTitle: "言語",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(other: "{count}日"),
            ]
        ),
        .russian: LioStringTable(
            language: .russian,
            entries: [
                .commonCancel: "Отмена",
                .commonDone: "Готово",
                .commonRetry: "Повторить",
                .commonBack: "Назад",
                .languagePickerTitle: "Язык",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(
                    one: "{count} день",
                    few: "{count} дня",
                    many: "{count} дней",
                    other: "{count} дня"
                ),
            ]
        ),
        .spanish: LioStringTable(
            language: .spanish,
            entries: [
                .commonCancel: "Cancelar",
                .commonDone: "Listo",
                .commonRetry: "Reintentar",
                .commonBack: "Atrás",
                .languagePickerTitle: "Idioma",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(one: "{count} día", other: "{count} días"),
            ]
        ),
        .korean: LioStringTable(
            language: .korean,
            entries: [
                .commonCancel: "취소",
                .commonDone: "완료",
                .commonRetry: "다시 시도",
                .commonBack: "뒤로",
                .languagePickerTitle: "언어",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(other: "{count}일"),
            ]
        ),
        .german: LioStringTable(
            language: .german,
            entries: [
                .commonCancel: "Abbrechen",
                .commonDone: "Fertig",
                .commonRetry: "Erneut versuchen",
                .commonBack: "Zurück",
                .languagePickerTitle: "Sprache",
            ],
            pluralEntries: [
                .tripDayCount: LioPluralForms(one: "{count} Tag", other: "{count} Tage"),
            ]
        ),
    ]

    public static let foundation = LioLocalizer(tables: foundationTables, policy: .defaultPolicy)

    public init(tables: [LioLanguage: LioStringTable], policy: LioI18nPolicy = .defaultPolicy) {
        self.tables = tables
        self.policy = policy
    }

    public func string(
        _ key: LioCopyKey,
        for language: LioLanguage,
        arguments: [String: String] = [:]
    ) -> String {
        let effective = policy.effectiveLanguage(for: language)
        let template = tables[effective]?.entries[key]
            ?? tables[.english]?.entries[key]
            ?? key.rawValue
        return Self.interpolate(template, arguments: arguments)
    }

    public func plural(
        _ key: LioCopyKey,
        count: Int,
        for language: LioLanguage,
        arguments: [String: String] = [:]
    ) -> String {
        let effective = policy.effectiveLanguage(for: language)
        let resolvedLanguage: LioLanguage
        let template: String
        if let forms = tables[effective]?.pluralEntries[key] {
            resolvedLanguage = effective
            template = forms.resolve(count: count, for: effective)
        } else if let englishForms = tables[.english]?.pluralEntries[key] {
            // Pair fallback English templates with English plural rules so a Russian/French
            // category never selects against English forms.
            resolvedLanguage = .english
            template = englishForms.resolve(count: count, for: .english)
        } else {
            resolvedLanguage = effective
            template = key.rawValue
        }
        var merged = arguments
        if merged["count"] == nil {
            merged["count"] = LioLocalizedFormat.integer(count, language: resolvedLanguage)
        }
        return Self.interpolate(template, arguments: merged)
    }

    /// Single-pass `{token}` interpolation so substituted values cannot trigger recursive replacement.
    static func interpolate(_ template: String, arguments: [String: String]) -> String {
        guard !arguments.isEmpty, template.contains("{") else { return template }
        var output = ""
        output.reserveCapacity(template.count)
        var index = template.startIndex
        while index < template.endIndex {
            let char = template[index]
            if char == "{", let close = template[index...].firstIndex(of: "}") {
                let tokenStart = template.index(after: index)
                let token = String(template[tokenStart..<close])
                if let replacement = arguments[token] {
                    output.append(replacement)
                    index = template.index(after: close)
                    continue
                }
            }
            output.append(char)
            index = template.index(after: index)
        }
        return output
    }
}
