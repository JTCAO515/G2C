import CJStrictJSON
import Foundation

/// Strict, optional per-language sidecar store (`g2c-places-i18n.1`) keyed by stable `LioPlace.id`.
/// Keeps `LioPlaces.v1.json` (`g2c-places-app.1`) untouched and never overrides `LioPlace.nameZH`.
struct LioPlaceI18nStore: Equatable, Sendable {
    static let schemaVersion = "g2c-places-i18n.1"
    static let baseVersion = "g2c-places-app.1"
    static let maxBytes = 1_048_576
    static let maxNameScalars = 240
    static let maxIntroShortScalars = 400
    static let maxAliasesPerEntry = 32
    static let empty = LioPlaceI18nStore(sidecars: [:])

    /// The six non-ZH/EN sidecar languages supported by the 8-language architecture.
    enum SidecarLanguage: String, CaseIterable, Equatable, Hashable, Sendable {
        case fr
        case ja
        case ru
        case es
        case ko
        case de
    }

    /// Canonical 8-language target codes (`zh`, `en`, `fr`, `ja`, `ru`, `es`, `ko`, `de`).
    enum CanonicalLanguage: Equatable, Hashable, Sendable {
        case zh
        case en
        case sidecar(SidecarLanguage)

        var code: String {
            switch self {
            case .zh: "zh"
            case .en: "en"
            case .sidecar(let lang): lang.rawValue
            }
        }
    }

    enum ReviewStatus: String, CaseIterable, Equatable, Sendable {
        case aiDraft = "ai_draft"
        case spotChecked = "spot_checked"
        case nativeReviewed = "native_reviewed"
    }

    struct Entry: Equatable, Sendable {
        let name: String?
        let aliases: [String]
        let introShort: String?
        let reviewStatus: ReviewStatus
    }

    struct Sidecar: Equatable, Sendable {
        let language: SidecarLanguage
        let generatedOn: LioCalendarDay
        let entries: [String: Entry]
    }

    enum DecodeError: Error, Equatable, Sendable {
        case tooLarge
        case invalidJSON
        case unsupportedSchema
        case unsupportedBaseVersion
        case unsupportedLanguage
        case unexpectedKey
        case missingField
        case invalidDate
        case invalidValue
    }

    let sidecars: [SidecarLanguage: Sidecar]
    let enabledLanguages: Set<SidecarLanguage>

    init(
        sidecars: [SidecarLanguage: Sidecar],
        enabledLanguages: Set<SidecarLanguage> = Set(SidecarLanguage.allCases)
    ) {
        self.sidecars = sidecars
        self.enabledLanguages = enabledLanguages
    }

    init(
        sidecar: Sidecar,
        enabledLanguages: Set<SidecarLanguage> = Set(SidecarLanguage.allCases)
    ) {
        self.init(sidecars: [sidecar.language: sidecar], enabledLanguages: enabledLanguages)
    }

    // MARK: - Language Normalization

    /// Normalizes any BCP-47 / locale tag into one of the 8 canonical languages.
    /// Unsupported languages (including `zh-Hant` and `ar`) safely fall back to `.en`.
    static func normalizeLanguage(_ raw: String?) -> CanonicalLanguage {
        guard let raw else { return .en }
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !containsControlCharacters(trimmed) else { return .en }
        let parts = trimmed
            .lowercased()
            .replacingOccurrences(of: "_", with: "-")
            .split(separator: "-", omittingEmptySubsequences: true)
            .map(String.init)
        guard let primary = parts.first else { return .en }

        switch primary {
        case "zh":
            let subtags = Set(parts.dropFirst())
            if subtags.contains("hant") || subtags.contains("tw") || subtags.contains("hk") || subtags.contains("mo") {
                return .en
            }
            if parts.count == 1 || subtags.contains("hans") || subtags.contains("cn") || subtags.contains("sg") {
                return .zh
            }
            return .en
        case "en":
            return .en
        case "fr":
            return .sidecar(.fr)
        case "ja":
            return .sidecar(.ja)
        case "ru":
            return .sidecar(.ru)
        case "es":
            return .sidecar(.es)
        case "ko":
            return .sidecar(.ko)
        case "de":
            return .sidecar(.de)
        default:
            return .en
        }
    }

    // MARK: - Loading & Strict Decoding

    static func resourceName(for language: SidecarLanguage) -> String {
        "LioPlacesI18n.\(language.rawValue).v1"
    }

    /// Graceful optional loader for one sidecar: missing or invalid data degrades to `nil`.
    static func loadSidecar(from data: Data?, expectedLanguage: SidecarLanguage? = nil) -> Sidecar? {
        guard let data else { return nil }
        return try? decodeSidecar(from: data, expectedLanguage: expectedLanguage)
    }

    /// Graceful optional loader returning a store with one sidecar, or `.empty` when missing/invalid.
    static func load(
        from data: Data?,
        expectedLanguage: SidecarLanguage? = nil,
        enabledLanguages: Set<SidecarLanguage> = Set(SidecarLanguage.allCases)
    ) -> LioPlaceI18nStore {
        guard let sidecar = loadSidecar(from: data, expectedLanguage: expectedLanguage) else {
            return LioPlaceI18nStore(sidecars: [:], enabledLanguages: enabledLanguages)
        }
        return LioPlaceI18nStore(sidecar: sidecar, enabledLanguages: enabledLanguages)
    }

    /// Builds a store from raw per-language payloads, skipping any missing or invalid payload.
    static func load(
        dataByLanguage: [SidecarLanguage: Data],
        enabledLanguages: Set<SidecarLanguage> = Set(SidecarLanguage.allCases)
    ) -> LioPlaceI18nStore {
        var decoded: [SidecarLanguage: Sidecar] = [:]
        for (language, data) in dataByLanguage {
            if let sidecar = loadSidecar(from: data, expectedLanguage: language) {
                decoded[language] = sidecar
            }
        }
        return LioPlaceI18nStore(sidecars: decoded, enabledLanguages: enabledLanguages)
    }

    static let sidecarSubdirectory = "I18n"

    /// Loads any bundled `LioPlacesI18n.<lang>.v1.json` sidecars from `bundle`, ignoring missing/corrupted files.
    /// Defaults `subdirectory` to `nil` to preserve legacy flat-root bundle lookup until existing test
    /// expectations switch to `sidecarSubdirectory` (`"I18n"`).
    static func bundled(
        bundle: Bundle = .module,
        languages: [SidecarLanguage] = SidecarLanguage.allCases,
        enabledLanguages: Set<SidecarLanguage> = Set(SidecarLanguage.allCases),
        subdirectory: String? = nil
    ) -> LioPlaceI18nStore {
        var loaded: [SidecarLanguage: Sidecar] = [:]
        for language in languages {
            guard let url = bundle.url(
                      forResource: resourceName(for: language),
                      withExtension: "json",
                      subdirectory: subdirectory
                  ),
                  let data = try? Data(contentsOf: url),
                  let sidecar = loadSidecar(from: data, expectedLanguage: language) else {
                continue
            }
            loaded[language] = sidecar
        }
        return LioPlaceI18nStore(sidecars: loaded, enabledLanguages: enabledLanguages)
    }

    /// Strict decoder for `g2c-places-i18n.1` using `CJStrictJSON` (rejects duplicate keys,
    /// unknown keys, control characters, oversized payloads, over-deep nesting, and invalid metadata).
    static func decodeSidecar(from data: Data, expectedLanguage: SidecarLanguage? = nil) throws -> Sidecar {
        guard data.count <= maxBytes else { throw DecodeError.tooLarge }
        var reader = StrictJSONReader<Policy>(bytes: Array(data))
        let document: StrictJSONValue
        do {
            document = try reader.document()
        } catch let error as DecodeError {
            throw error
        } catch {
            throw DecodeError.invalidJSON
        }
        guard case let .object(root) = document else { throw DecodeError.invalidJSON }
        guard Set(root.keys) == rootKeys else {
            throw rootKeys.isSubset(of: root.keys) ? DecodeError.unexpectedKey : DecodeError.missingField
        }
        guard case let .string(schema) = root["schema"], schema == schemaVersion else {
            throw DecodeError.unsupportedSchema
        }
        guard case let .string(base) = root["base_version"], base == baseVersion else {
            throw DecodeError.unsupportedBaseVersion
        }
        guard case let .string(rawLang) = root["lang"],
              let language = SidecarLanguage(rawValue: rawLang),
              expectedLanguage == nil || expectedLanguage == language else {
            throw DecodeError.unsupportedLanguage
        }
        guard case let .string(rawDay) = root["generated_on"],
              let generatedOn = LioCalendarDay(isoDate: rawDay) else {
            throw DecodeError.invalidDate
        }
        guard case let .object(rawEntries) = root["entries"] else {
            throw DecodeError.invalidValue
        }

        var entries: [String: Entry] = [:]
        entries.reserveCapacity(rawEntries.count)
        for (placeID, rawEntry) in rawEntries {
            guard !placeID.isEmpty,
                  placeID.trimmingCharacters(in: .whitespacesAndNewlines) == placeID,
                  !containsControlCharacters(placeID) else {
                throw DecodeError.invalidValue
            }
            entries[placeID] = try decodeEntry(rawEntry)
        }
        return Sidecar(language: language, generatedOn: generatedOn, entries: entries)
    }

    // MARK: - Resolution & Graceful Fallback

    func entry(for placeID: String, languageCode: String?) -> Entry? {
        guard case let .sidecar(language) = Self.normalizeLanguage(languageCode),
              enabledLanguages.contains(language) else {
            return nil
        }
        return sidecars[language]?.entries[placeID]
    }

    func entry(for placeID: String, language: SidecarLanguage) -> Entry? {
        guard enabledLanguages.contains(language) else { return nil }
        return sidecars[language]?.entries[placeID]
    }

    /// Resolves the display name for `place` in `languageCode`.
    /// `zh` always returns `place.nameZH`; missing/disabled/empty sidecar fields fall back to `place.nameEN`.
    func resolvedName(for place: LioPlace, languageCode: String?) -> String {
        switch Self.normalizeLanguage(languageCode) {
        case .zh:
            return place.nameZH
        case .en:
            return place.nameEN
        case .sidecar(let language):
            guard enabledLanguages.contains(language),
                  let localized = sidecars[language]?.entries[place.id]?.name,
                  !localized.isEmpty else {
                return place.nameEN
            }
            return localized
        }
    }

    /// Resolves aliases for `place` in `languageCode`, falling back to `place.aliasesEN`.
    func resolvedAliases(for place: LioPlace, languageCode: String?) -> [String] {
        switch Self.normalizeLanguage(languageCode) {
        case .zh:
            return place.aliasesZH
        case .en:
            return place.aliasesEN
        case .sidecar(let language):
            guard enabledLanguages.contains(language),
                  let aliases = sidecars[language]?.entries[place.id]?.aliases,
                  !aliases.isEmpty else {
                return place.aliasesEN
            }
            return aliases
        }
    }

    /// Resolves short intro for `place` in `languageCode`.
    /// Missing/disabled/empty sidecar fields degrade cleanly to `place.introShortEN`.
    func resolvedIntroShort(for place: LioPlace, languageCode: String?) -> String? {
        switch Self.normalizeLanguage(languageCode) {
        case .zh:
            return place.introShortZH ?? place.introShortEN
        case .en:
            return place.introShortEN
        case .sidecar(let language):
            guard enabledLanguages.contains(language),
                  let intro = sidecars[language]?.entries[place.id]?.introShort,
                  !intro.isEmpty else {
                return place.introShortEN
            }
            return intro
        }
    }

    /// Secondary name under the primary title for local sign / driver matching.
    func resolvedSecondaryName(for place: LioPlace, languageCode: String?) -> String? {
        let normalized = Self.normalizeLanguage(languageCode)
        let primary = resolvedName(for: place, languageCode: normalized.code)
        let other = normalized == .zh ? place.nameEN : place.nameZH
        return other == primary ? nil : other
    }

    // MARK: - Private Strict Helpers

    private enum Policy: StrictJSONPolicy {
        static let failure = DecodeError.invalidJSON
        // Depth 0: root, 1: entries, 2: place_id, 3: aliases, 4: alias string.
        static let maximumDepth = 5
        static let requiresObjectRoot = true
    }

    private static let rootKeys: Set<String> = [
        "schema", "base_version", "lang", "generated_on", "entries"
    ]
    private static let entryKeys: Set<String> = [
        "name", "aliases", "intro_short", "review_status"
    ]

    private static func decodeEntry(_ value: StrictJSONValue) throws -> Entry {
        guard case let .object(obj) = value else { throw DecodeError.invalidValue }
        guard Set(obj.keys) == entryKeys else {
            throw entryKeys.isSubset(of: obj.keys) ? DecodeError.unexpectedKey : DecodeError.missingField
        }
        let name = try parseOptionalText(obj["name"], maxScalars: maxNameScalars)
        let aliases = try parseAliases(obj["aliases"])
        let introShort = try parseOptionalText(obj["intro_short"], maxScalars: maxIntroShortScalars)
        guard case let .string(rawStatus) = obj["review_status"],
              let status = ReviewStatus(rawValue: rawStatus) else {
            throw DecodeError.invalidValue
        }
        return Entry(name: name, aliases: aliases, introShort: introShort, reviewStatus: status)
    }

    private static func parseOptionalText(_ value: StrictJSONValue?, maxScalars: Int) throws -> String? {
        guard let value else { return nil }
        switch value {
        case .null:
            return nil
        case .string(let text):
            guard !containsControlCharacters(text) else { throw DecodeError.invalidValue }
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { return nil }
            guard trimmed.unicodeScalars.count <= maxScalars else { throw DecodeError.invalidValue }
            return trimmed
        default:
            throw DecodeError.invalidValue
        }
    }

    private static func parseAliases(_ value: StrictJSONValue?) throws -> [String] {
        guard case let .array(rawAliases) = value, rawAliases.count <= maxAliasesPerEntry else {
            throw DecodeError.invalidValue
        }
        var seen: Set<String> = []
        var result: [String] = []
        result.reserveCapacity(rawAliases.count)
        for item in rawAliases {
            guard case let .string(text) = item, !containsControlCharacters(text) else {
                throw DecodeError.invalidValue
            }
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { continue }
            guard trimmed.unicodeScalars.count <= maxNameScalars else {
                throw DecodeError.invalidValue
            }
            if seen.insert(trimmed).inserted {
                result.append(trimmed)
            }
        }
        return result
    }

    private static func containsControlCharacters(_ text: String) -> Bool {
        for scalar in text.unicodeScalars {
            if scalar.value < 0x20 || scalar.value == 0x7F || (0x80...0x9F).contains(scalar.value) {
                return true
            }
        }
        return text.rangeOfCharacter(from: .controlCharacters.union(.newlines)) != nil
    }
}
