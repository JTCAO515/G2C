import CryptoKit
import Darwin
import Foundation
import Observation
import SwiftUI

/// Eight-language display copy for the Chinese Cards wallet (formerly "My Cards").
/// Keeps storage keys, routes, and accessibility identifiers unchanged for backward compatibility.
enum LioMyCardsCopy {
    static func title(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Chinese Cards",
            zh: "中文出示卡",
            fr: "Cartes en chinois",
            ja: "提示用中国語カード",
            ru: "Карточки на китайском",
            es: "Tarjetas en chino",
            ko: "중국어 제시 카드",
            de: "Chinesische Karten"
        )
    }

    static func subtitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Hotel address, allergies & phrases",
            zh: "酒店地址、过敏与常用语",
            fr: "Adresse d’hôtel, allergies et phrases",
            ja: "ホテル住所・アレルギー・定型フレーズ",
            ru: "Адрес отеля, аллергии и фразы",
            es: "Dirección del hotel, alergias y frases",
            ko: "호텔 주소, 알레르기 및 자주 쓰는 표현",
            de: "Hoteladresse, Allergien & Sätze"
        )
    }
}

/// Feature gate for the on-device My Cards wallet under Me V2.
/// Off by default unless `G2CMyCardsEnabled` is set to `"YES"` in Info.plist or explicitly overridden for previews/tests.
enum LioMyCardsFeature {
    static let infoKey = "G2CMyCardsEnabled"

    static func enabled(infoValue: Any?) -> Bool {
        infoValue as? String == "YES"
    }

    static var enabledInBuild: Bool {
        enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey))
    }

    static func isEnabled(infoValue: Any? = Bundle.main.object(forInfoDictionaryKey: infoKey),
                          override: Bool? = nil) -> Bool {
        override ?? enabled(infoValue: infoValue)
    }
}

/// Explicit food avoidances a traveller can confirm for an on-device My Cards entry.
/// Kept strictly on this device; never inferred automatically or uploaded.
enum LioMyCardFoodAvoidance: String, CaseIterable, Codable, Identifiable, Sendable {
    case halal, vegetarian, noPork, noBeef, noAlcohol, noSpicy, noCoriander

    var id: Self { self }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .halal:
            LioShowCardI18n.text(language, en: "Halal", zh: "清真", fr: "Halal", ja: "ハラール", ru: "Халяль", es: "Halal", ko: "할랄", de: "Halal")
        case .vegetarian:
            LioShowCardI18n.text(language, en: "Vegetarian", zh: "素食", fr: "Végétarien", ja: "ベジタリアン", ru: "Вегетарианское", es: "Vegetariano", ko: "채식", de: "Vegetarisch")
        case .noPork:
            LioShowCardI18n.text(language, en: "No pork", zh: "不吃猪肉", fr: "Sans porc", ja: "豚肉なし", ru: "Без свинины", es: "Sin cerdo", ko: "돼지고기 제외", de: "Kein Schweinefleisch")
        case .noBeef:
            LioShowCardI18n.text(language, en: "No beef", zh: "不吃牛肉", fr: "Sans bœuf", ja: "牛肉なし", ru: "Без говядины", es: "Sin ternera", ko: "소고기 제외", de: "Kein Rindfleisch")
        case .noAlcohol:
            LioShowCardI18n.text(language, en: "No alcohol", zh: "不含酒", fr: "Sans alcool", ja: "アルコールなし", ru: "Без алкоголя", es: "Sin alcohol", ko: "술 제외", de: "Kein Alkohol")
        case .noSpicy:
            LioShowCardI18n.text(language, en: "No spicy food", zh: "不吃辣", fr: "Sans piment", ja: "辛いものなし", ru: "Не острое", es: "Sin picante", ko: "매운 음식 제외", de: "Nicht scharf")
        case .noCoriander:
            LioShowCardI18n.text(language, en: "No coriander", zh: "不吃香菜", fr: "Sans coriandre", ja: "パクチーなし", ru: "Без кинзы", es: "Sin cilantro", ko: "고수 제외", de: "Kein Koriander")
        }
    }

    var staffSentenceZH: String {
        switch self {
        case .halal: "我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。"
        case .vegetarian: "我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。"
        case .noPork: "我不吃猪肉。"
        case .noBeef: "我不吃牛肉。"
        case .noAlcohol: "请不要放酒。"
        case .noSpicy: "请不要放辣椒。"
        case .noCoriander: "请不要放香菜。"
        }
    }

    var staffSentenceEN: String {
        switch self {
        case .halal: "I only eat halal food: no pork, lard or alcohol, please."
        case .vegetarian: "I'm vegetarian: no meat, fish, seafood, meat broth or lard, please."
        case .noPork: "I don't eat pork."
        case .noBeef: "I don't eat beef."
        case .noAlcohol: "No alcohol in the food, please."
        case .noSpicy: "No chilli, please."
        case .noCoriander: "No coriander, please."
        }
    }
}

/// A traveller-saved bilingual phrase card. Offline full-screen display carries only the phrase text, never account metadata.
struct LioMyPhraseCard: Codable, Equatable, Identifiable, Sendable {
    static let maximumTitleLength = 60
    static let maximumChineseLength = 240
    static let maximumEnglishLength = 320

    let id: UUID
    let titleEN: String
    let titleZH: String
    let chinese: String
    let english: String
    let updatedAt: Date

    init?(id: UUID = UUID(), titleEN: String = "", titleZH: String = "", chinese: String, english: String = "",
          updatedAt: Date = .now) {
        let cleanedZH = Self.clean(chinese, limit: Self.maximumChineseLength)
        guard !cleanedZH.isEmpty else { return nil }
        self.id = id
        self.titleEN = Self.clean(titleEN, limit: Self.maximumTitleLength)
        self.titleZH = Self.clean(titleZH, limit: Self.maximumTitleLength)
        self.chinese = cleanedZH
        self.english = Self.clean(english, limit: Self.maximumEnglishLength)
        self.updatedAt = Date(timeIntervalSince1970: updatedAt.timeIntervalSince1970.rounded(.down))
    }

    private enum CodingKeys: String, CodingKey {
        case id, titleEN, titleZH, chinese, english, updatedAt
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let id = try container.decode(UUID.self, forKey: .id)
        let titleEN = try container.decodeIfPresent(String.self, forKey: .titleEN) ?? ""
        let titleZH = try container.decodeIfPresent(String.self, forKey: .titleZH) ?? ""
        let chinese = try container.decode(String.self, forKey: .chinese)
        let english = try container.decodeIfPresent(String.self, forKey: .english) ?? ""
        let updatedAt = try container.decodeIfPresent(Date.self, forKey: .updatedAt) ?? .distantPast
        guard let cleaned = Self(id: id, titleEN: titleEN, titleZH: titleZH, chinese: chinese, english: english,
                                 updatedAt: updatedAt) else {
            throw DecodingError.dataCorruptedError(forKey: .chinese, in: container,
                                                   debugDescription: "Phrase card requires non-empty Chinese text.")
        }
        self = cleaned
    }

    func displayTitle(_ language: LioLanguage) -> String {
        let primary = language == .chinese ? titleZH : titleEN
        let secondary = language == .chinese ? titleEN : titleZH
        if !primary.isEmpty { return primary }
        if !secondary.isEmpty { return secondary }
        return language == .chinese ? chinese : (english.isEmpty ? chinese : english)
    }

    /// The staff-facing card: only the Chinese phrase and optional English gloss. No id, title, date or account data.
    var showCardContent: LioShowCardContent {
        LioShowCardContent(mainZH: chinese, english: english.isEmpty ? [] : [english], presentation: .general)
    }

    private static func clean(_ value: String, limit: Int) -> String {
        let filtered = value.unicodeScalars.filter { scalar in
            if scalar == "\n" || scalar == "\t" { return true }
            return !CharacterSet.controlCharacters.contains(scalar)
        }
        let trimmed = String(String.UnicodeScalarView(filtered)).trimmingCharacters(in: .whitespacesAndNewlines)
        return String(trimmed.prefix(limit))
    }
}

/// A traveller-confirmed allergy / food avoidance quick-reference card.
/// Unconfirmed preferences are strictly rejected at construction, decoding, and save time.
struct LioMyAllergyCard: Codable, Equatable, Identifiable, Sendable {
    static let maximumLabelLength = 60
    static let safetyNoteZH = "请本人直接与店员确认配料和做法，本卡不保证食品安全。"
    static let safetyNoteEN = "Please confirm ingredients and preparation directly with staff. This card cannot guarantee food safety."

    let id: UUID
    let label: String
    let allergens: [LioFoodAllergen]
    let avoidances: [LioMyCardFoodAvoidance]
    let confirmedByTraveller: Bool
    let updatedAt: Date

    init?(id: UUID = UUID(), label: String = "", allergens: some Collection<LioFoodAllergen>,
          avoidances: some Collection<LioMyCardFoodAvoidance> = [], confirmedByTraveller: Bool,
          updatedAt: Date = .now) {
        let orderedAllergens = LioAllergyStaffCard.ordered(allergens)
        let selectedAvoidances = Set(avoidances)
        let orderedAvoidances = LioMyCardFoodAvoidance.allCases.filter(selectedAvoidances.contains)
        guard confirmedByTraveller, !(orderedAllergens.isEmpty && orderedAvoidances.isEmpty) else { return nil }
        self.id = id
        self.label = Self.cleanLabel(label)
        self.allergens = orderedAllergens
        self.avoidances = orderedAvoidances
        self.confirmedByTraveller = true
        self.updatedAt = Date(timeIntervalSince1970: updatedAt.timeIntervalSince1970.rounded(.down))
    }

    private enum CodingKeys: String, CodingKey {
        case id, label, allergens, avoidances, confirmedByTraveller, updatedAt
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let id = try container.decode(UUID.self, forKey: .id)
        let label = try container.decodeIfPresent(String.self, forKey: .label) ?? ""
        let rawAllergens = try container.decodeIfPresent([String].self, forKey: .allergens) ?? []
        let rawAvoidances = try container.decodeIfPresent([String].self, forKey: .avoidances) ?? []
        let confirmed = try container.decodeIfPresent(Bool.self, forKey: .confirmedByTraveller) ?? false
        let updatedAt = try container.decodeIfPresent(Date.self, forKey: .updatedAt) ?? .distantPast
        let parsedAllergens = try rawAllergens.map { raw in
            guard let allergen = LioFoodAllergen(rawValue: raw) else {
                throw DecodingError.dataCorruptedError(forKey: .allergens, in: container,
                                                       debugDescription: "Unsupported food allergen value.")
            }
            return allergen
        }
        let parsedAvoidances = try rawAvoidances.map { raw in
            guard let avoidance = LioMyCardFoodAvoidance(rawValue: raw) else {
                throw DecodingError.dataCorruptedError(forKey: .avoidances, in: container,
                                                       debugDescription: "Unsupported food avoidance value.")
            }
            return avoidance
        }
        guard let validated = Self(id: id, label: label, allergens: parsedAllergens, avoidances: parsedAvoidances,
                                   confirmedByTraveller: confirmed, updatedAt: updatedAt) else {
            throw DecodingError.dataCorruptedError(forKey: .confirmedByTraveller, in: container,
                                                   debugDescription: "Allergy card must be traveller-confirmed and non-empty.")
        }
        self = validated
    }

    static func safetyNote(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: safetyNoteEN,
            zh: safetyNoteZH,
            fr: "Veuillez confirmer directement les ingrédients et la préparation avec le personnel. Cette carte ne garantit pas la sécurité alimentaire.",
            ja: "食材や調理方法はご自身で直接店員にご確認ください。本カードは食品の安全を保証するものではありません。",
            ru: "Пожалуйста, уточняйте состав и способ приготовления напрямую у персонала. Эта карточка не гарантирует безопасность пищи.",
            es: "Confirma directamente los ingredientes y la preparación con el personal. Esta tarjeta no garantiza la seguridad alimentaria.",
            ko: "재료와 조리 방법은 직원에게 직접 확인해 주세요. 이 카드는 식품 안전을 보장하지 않아요.",
            de: "Bitte prüfe Zutaten und Zubereitung direkt mit dem Personal. Diese Karte garantiert keine Lebensmittelsicherheit."
        )
    }

    func displayTitle(_ language: LioLanguage) -> String {
        if !label.isEmpty { return label }
        if !allergens.isEmpty && !avoidances.isEmpty {
            return LioShowCardI18n.text(
                language,
                en: "Allergies & food limits",
                zh: "过敏与忌口",
                fr: "Allergies et restrictions",
                ja: "アレルギー・食事制限",
                ru: "Аллергии и ограничения",
                es: "Alergias y restricciones",
                ko: "알레르기 및 식단 제한",
                de: "Allergien & Einschränkungen"
            )
        }
        if !allergens.isEmpty {
            return LioShowCardI18n.text(
                language,
                en: "Food allergies",
                zh: "食物过敏",
                fr: "Allergies alimentaires",
                ja: "食物アレルギー",
                ru: "Пищевая аллергия",
                es: "Alergias alimentarias",
                ko: "음식 알레르기",
                de: "Lebensmittelallergien"
            )
        }
        return LioShowCardI18n.text(
            language,
            en: "Food preferences",
            zh: "饮食忌口",
            fr: "Préférences alimentaires",
            ja: "食事の配慮",
            ru: "Пищевые ограничения",
            es: "Preferencias alimentarias",
            ko: "식단 제한",
            de: "Essenswünsche"
        )
    }

    func summary(_ language: LioLanguage) -> String {
        let sep = language == .chinese ? "、" : (language == .japanese ? "・" : ", ")
        let parts = allergens.map { $0.title(language) }
            + avoidances.map { $0.title(language) }
        return parts.joined(separator: sep)
    }

    /// Staff-facing card built exclusively from the closed confirmed lists and approved wording.
    var showCardContent: LioShowCardContent? {
        guard confirmedByTraveller else { return nil }
        var card: LioShowCardContent
        if !allergens.isEmpty, let allergyCard = LioAllergyStaffCard.content(allergens) {
            card = allergyCard
            card.detailsZH += avoidances.map(\.staffSentenceZH)
            card.english += avoidances.map(\.staffSentenceEN)
        } else if let first = avoidances.first {
            let rest = Array(avoidances.dropFirst())
            card = LioShowCardContent(mainZH: first.staffSentenceZH,
                                      detailsZH: rest.map(\.staffSentenceZH),
                                      english: avoidances.map(\.staffSentenceEN),
                                      presentation: .allergy)
        } else {
            return nil
        }
        card.noteZH = Self.safetyNoteZH
        card.noteEN = Self.safetyNoteEN
        return card
    }

    /// Full read-aloud text covering the main sentence, every additional avoidance sentence, and the safety note.
    var speechText: (zh: String, en: String)? {
        guard let content = showCardContent else { return nil }
        let zhParts = [content.mainZH] + content.detailsZH + [content.noteZH].compactMap { $0 }
        let enParts = content.english + [content.noteEN].compactMap { $0 }
        return (
            zh: zhParts.filter { !$0.isEmpty }.joined(separator: " "),
            en: enParts.filter { !$0.isEmpty }.joined(separator: " ")
        )
    }

    private static func cleanLabel(_ value: String) -> String {
        let filtered = value.unicodeScalars.filter { !CharacterSet.controlCharacters.contains($0) }
        let trimmed = String(String.UnicodeScalarView(filtered)).trimmingCharacters(in: .whitespacesAndNewlines)
        return String(trimmed.prefix(maximumLabelLength))
    }
}

/// Read-only stripped projection of the account's saved hotel for the driver card.
/// Structurally omits room number, phone number, door codes, and private notes.
struct LioMyCardHotelProjection: Equatable, Sendable {
    let nameZH: String
    let nameEN: String?
    let addressZH: String?
    let addressEN: String?

    init?(hotel: LioStayHotel) {
        let name = hotel.place.nameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return nil }
        let englishName = hotel.place.nameEN.trimmingCharacters(in: .whitespacesAndNewlines)
        let addrZH = hotel.place.addressZH?.trimmingCharacters(in: .whitespacesAndNewlines)
        let addrEN = hotel.place.addressEN?.trimmingCharacters(in: .whitespacesAndNewlines)
        self.nameZH = name
        self.nameEN = (englishName.isEmpty || englishName == name) ? nil : englishName
        self.addressZH = addrZH?.isEmpty == true ? nil : addrZH
        self.addressEN = addrEN?.isEmpty == true ? nil : addrEN
    }

    /// Driver-facing card: hotel Chinese name, optional Chinese address and English name only.
    var driverShowCardContent: LioShowCardContent {
        LioShowCardContent.driver(nameZH: nameZH, nameEN: nameEN, addressZH: addressZH,
                                  requestZH: LioStayHotel.driverRequestZH)
    }

    /// Returns false when `currentCity` and the saved hotel's address/name resolve to different known cities.
    func matches(currentCity: String?) -> Bool {
        guard let currentCity, let active = Self.detectCity(in: currentCity) else { return true }
        let haystack = [addressZH, addressEN, nameZH, nameEN].compactMap { $0 }.joined(separator: " ")
        guard let hotelCity = Self.detectCity(in: haystack) else { return true }
        return hotelCity == active
    }

    private static let knownCities: [(id: String, tokens: [String])] = [
        ("beijing", ["beijing", "北京"]),
        ("shanghai", ["shanghai", "上海"]),
        ("guangzhou", ["guangzhou", "广州"]),
        ("shenzhen", ["shenzhen", "深圳"]),
        ("chengdu", ["chengdu", "成都"]),
        ("chongqing", ["chongqing", "重庆"]),
        ("xian", ["xi'an", "xian", "西安"]),
        ("hangzhou", ["hangzhou", "杭州"]),
        ("suzhou", ["suzhou", "苏州"]),
        ("nanjing", ["nanjing", "南京"]),
        ("xiamen", ["xiamen", "厦门"]),
        ("guilin", ["guilin", "桂林"]),
    ]

    static func detectCity(in text: String) -> String? {
        let lower = text.lowercased()
        for city in knownCities where city.tokens.contains(where: { lower.contains($0) }) {
            return city.id
        }
        return nil
    }
}

/// On-device archive for one account (or guest slot). Hotel card is linked read-only from `LioReturnHotelStore`.
struct LioMyCardsArchive: Codable, Equatable, Sendable {
    static let currentVersion = 1
    static let maximumPhrases = 100
    static let maximumAllergies = 20

    var version: Int = currentVersion
    var phrases: [LioMyPhraseCard] = []
    var allergies: [LioMyAllergyCard] = []

    var totalCount: Int { phrases.count + allergies.count }
    var isEmpty: Bool { phrases.isEmpty && allergies.isEmpty }

    init(version: Int = currentVersion, phrases: [LioMyPhraseCard] = [], allergies: [LioMyAllergyCard] = []) {
        self.version = version
        self.phrases = phrases
        self.allergies = allergies
    }

    private enum CodingKeys: String, CodingKey {
        case version, phrases, allergies
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let version = try container.decode(Int.self, forKey: .version)
        guard version == Self.currentVersion else {
            throw DecodingError.dataCorruptedError(forKey: .version, in: container,
                                                   debugDescription: "Unsupported My Cards archive version.")
        }
        let decodedPhrases = try container.decodeIfPresent([LioMyPhraseCard].self, forKey: .phrases) ?? []
        let decodedAllergies = try container.decodeIfPresent([LioMyAllergyCard].self, forKey: .allergies) ?? []
        guard decodedPhrases.count <= Self.maximumPhrases else {
            throw DecodingError.dataCorruptedError(forKey: .phrases, in: container,
                                                   debugDescription: "My Cards archive exceeds maximum phrase count.")
        }
        guard decodedAllergies.count <= Self.maximumAllergies else {
            throw DecodingError.dataCorruptedError(forKey: .allergies, in: container,
                                                   debugDescription: "My Cards archive exceeds maximum allergy count.")
        }
        self.init(version: version, phrases: decodedPhrases, allergies: decodedAllergies)
    }
}

enum LioMyCardsError: Error, Equatable, Sendable {
    case confirmationRequired
    case emptyPhrase
    case limitReached
    case invalidStoragePath
}

/// Purely on-device per-account store for My Cards. Never uploads to a server or writes to chat memory.
/// Matches `LioReturnHotelStore` directory permissions, backup exclusion, and atomic writes.
@MainActor public struct LioMyCardsStore {
    nonisolated public static let directoryName = "my-cards"
    nonisolated public static let fileName = "my-cards.json"
    nonisolated public static let guestDirectoryName = "guest"

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    /// Account-scoped (or guest-slot) directory under a shared base folder.
    /// Account IDs are SHA-256 hashed so arbitrary strings cannot traverse paths or collide across case folding.
    nonisolated public static func storageDirectory(baseDirectory: URL, accountID: String?) -> URL {
        let trimmed = accountID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let slot: String
        if trimmed.isEmpty {
            slot = guestDirectoryName
        } else {
            let digest = SHA256.hash(data: Data(trimmed.utf8))
            slot = "acct-" + digest.map { String(format: "%02x", $0) }.joined()
        }
        return baseDirectory
            .appendingPathComponent(slot, isDirectory: true)
            .appendingPathComponent(directoryName, isDirectory: true)
    }

    let directory: URL
    private let isCurrent: @MainActor () -> Bool
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    init(directory: URL, isCurrent: @escaping @MainActor () -> Bool) {
        self.directory = directory
        self.isCurrent = isCurrent
    }

    private static var encoder: JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }

    private nonisolated static var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }

    var current: Bool { isCurrent() }

    /// Missing file returns empty. When `requiresReadableArchive` is true, corrupt or newer files throw so callers
    /// never silently overwrite unreadable saved cards.
    func load(requiresReadableArchive: Bool = false) throws -> LioMyCardsArchive {
        guard isCurrent() else { throw CancellationError() }
        return try Self.readFromDisk(in: directory, requiresReadableArchive: requiresReadableArchive)
    }

    nonisolated static func readFromDisk(in directory: URL, requiresReadableArchive: Bool = false) throws -> LioMyCardsArchive {
        let file = directory.appendingPathComponent(Self.fileName)
        try Self.validateDirectoryURL(directory)
        let parent = directory.deletingLastPathComponent()
        guard try Self.validateExistingEntry(at: parent, expectedType: S_IFDIR),
              try Self.validateExistingEntry(at: directory, expectedType: S_IFDIR),
              try Self.validateExistingEntry(at: file, expectedType: S_IFREG) else {
            return LioMyCardsArchive()
        }
        let dirFD = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        if dirFD < 0 {
            if errno == ENOENT { return LioMyCardsArchive() }
            throw LioMyCardsError.invalidStoragePath
        }
        defer { close(dirFD) }
        var dirStat = stat()
        guard fstat(dirFD, &dirStat) == 0,
              (dirStat.st_mode & S_IFMT) == S_IFDIR,
              dirStat.st_uid == getuid() else {
            throw LioMyCardsError.invalidStoragePath
        }
        let fileFD = openat(dirFD, Self.fileName, O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
        if fileFD < 0 {
            if errno == ENOENT { return LioMyCardsArchive() }
            throw LioMyCardsError.invalidStoragePath
        }
        defer { close(fileFD) }
        var fileStat = stat()
        guard fstat(fileFD, &fileStat) == 0,
              (fileStat.st_mode & S_IFMT) == S_IFREG,
              fileStat.st_uid == getuid(),
              fileStat.st_nlink == 1 else {
            throw LioMyCardsError.invalidStoragePath
        }
        let data = try Self.readAll(from: fileFD)
        guard let archive = try? Self.decoder.decode(LioMyCardsArchive.self, from: data),
              archive.version == LioMyCardsArchive.currentVersion else {
            if requiresReadableArchive { throw CocoaError(.fileReadCorruptFile) }
            return LioMyCardsArchive()
        }
        return archive
    }

    func save(_ archive: LioMyCardsArchive) throws {
        guard isCurrent() else { throw CancellationError() }
        guard archive.version == LioMyCardsArchive.currentVersion else {
            throw CocoaError(.fileReadCorruptFile)
        }
        guard archive.phrases.count <= LioMyCardsArchive.maximumPhrases,
              archive.allergies.count <= LioMyCardsArchive.maximumAllergies else {
            throw LioMyCardsError.limitReached
        }
        guard archive.allergies.allSatisfy(\.confirmedByTraveller) else {
            throw LioMyCardsError.confirmationRequired
        }
        let sanitized = LioMyCardsArchive(version: LioMyCardsArchive.currentVersion,
                                          phrases: archive.phrases,
                                          allergies: archive.allergies)
        if sanitized.isEmpty {
            try clear()
            return
        }
        try Self.validateDirectoryURL(directory)
        let parent = directory.deletingLastPathComponent()
        let parentExists = try Self.validateExistingEntry(at: parent, expectedType: S_IFDIR)
        if Self.isAccountSlotDirectory(parent) {
            if !parentExists {
                try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true,
                                                        attributes: [.posixPermissions: 0o700])
            }
            try Self.hardenPrivateDirectory(parent)
        }
        let directoryExists = try Self.validateExistingEntry(at: directory, expectedType: S_IFDIR)
        if !directoryExists {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
        }
        let dirFD = try Self.openAndHardenPrivateDirectory(directory)
        defer { close(dirFD) }

        var existingFile = stat()
        if fstatat(dirFD, Self.fileName, &existingFile, AT_SYMLINK_NOFOLLOW) == 0 {
            guard (existingFile.st_mode & S_IFMT) == S_IFREG,
                  existingFile.st_uid == getuid(),
                  existingFile.st_nlink == 1 else {
                throw LioMyCardsError.invalidStoragePath
            }
        } else if errno != ENOENT {
            throw LioMyCardsError.invalidStoragePath
        }

        let data = try Self.encoder.encode(sanitized)
        try Self.writeAtomically(data, toDirectoryFD: dirFD, directory: directory, fileName: Self.fileName)
    }

    @discardableResult
    func upsertPhrase(_ card: LioMyPhraseCard) throws -> LioMyCardsArchive {
        var archive = try load(requiresReadableArchive: true)
        if let index = archive.phrases.firstIndex(where: { $0.id == card.id }) {
            archive.phrases[index] = card
        } else {
            guard archive.phrases.count < LioMyCardsArchive.maximumPhrases else { throw LioMyCardsError.limitReached }
            archive.phrases.insert(card, at: 0)
        }
        try save(archive)
        return archive
    }

    @discardableResult
    func deletePhrase(id: UUID) throws -> LioMyCardsArchive {
        var archive = try load(requiresReadableArchive: true)
        archive.phrases.removeAll { $0.id == id }
        try save(archive)
        return archive
    }

    @discardableResult
    func upsertAllergy(_ card: LioMyAllergyCard) throws -> LioMyCardsArchive {
        guard card.confirmedByTraveller else { throw LioMyCardsError.confirmationRequired }
        var archive = try load(requiresReadableArchive: true)
        if let index = archive.allergies.firstIndex(where: { $0.id == card.id }) {
            archive.allergies[index] = card
        } else {
            guard archive.allergies.count < LioMyCardsArchive.maximumAllergies else { throw LioMyCardsError.limitReached }
            archive.allergies.insert(card, at: 0)
        }
        try save(archive)
        return archive
    }

    @discardableResult
    func deleteAllergy(id: UUID) throws -> LioMyCardsArchive {
        var archive = try load(requiresReadableArchive: true)
        archive.allergies.removeAll { $0.id == id }
        try save(archive)
        return archive
    }

    func clear() throws {
        guard isCurrent() else { throw CancellationError() }
        try Self.validateDirectoryURL(directory)
        let parent = directory.deletingLastPathComponent()
        guard try Self.validateExistingEntry(at: parent, expectedType: S_IFDIR),
              try Self.validateExistingEntry(at: directory, expectedType: S_IFDIR) else {
            return
        }
        let dirFD = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        if dirFD < 0 {
            if errno == ENOENT { return }
            throw LioMyCardsError.invalidStoragePath
        }
        defer { close(dirFD) }
        var dirStat = stat()
        guard fstat(dirFD, &dirStat) == 0,
              (dirStat.st_mode & S_IFMT) == S_IFDIR,
              dirStat.st_uid == getuid() else {
            throw LioMyCardsError.invalidStoragePath
        }
        var fileStat = stat()
        if fstatat(dirFD, Self.fileName, &fileStat, AT_SYMLINK_NOFOLLOW) == 0 {
            guard (fileStat.st_mode & S_IFMT) == S_IFREG,
                  fileStat.st_uid == getuid(),
                  fileStat.st_nlink == 1 else {
                throw LioMyCardsError.invalidStoragePath
            }
            if unlinkat(dirFD, Self.fileName, 0) != 0 {
                if errno == ENOENT { return }
                throw CocoaError(.fileWriteUnknown)
            }
            _ = fsync(dirFD)
        } else if errno != ENOENT {
            throw LioMyCardsError.invalidStoragePath
        }
    }

    private static func isAccountSlotDirectory(_ url: URL) -> Bool {
        let name = url.lastPathComponent
        return name == guestDirectoryName
            || (name.hasPrefix("acct-") && name.count == 69
                && name.dropFirst(5).allSatisfy(\.isHexDigit))
    }

    private nonisolated static func validateDirectoryURL(_ url: URL) throws {
        guard url.isFileURL else { throw LioMyCardsError.invalidStoragePath }
        let path = url.path
        guard path.hasPrefix("/"), !path.contains("\0") else {
            throw LioMyCardsError.invalidStoragePath
        }
        let components = url.pathComponents
        guard !components.contains("."), !components.contains("..") else {
            throw LioMyCardsError.invalidStoragePath
        }
        let segments = path.split(separator: "/")
        guard !segments.isEmpty, !segments.contains(where: { $0 == "." || $0 == ".." }) else {
            throw LioMyCardsError.invalidStoragePath
        }
        let name = url.lastPathComponent
        guard !name.isEmpty, name != ".", name != "..", !name.contains("/"), !name.contains("\0") else {
            throw LioMyCardsError.invalidStoragePath
        }
    }

    private nonisolated static func validateExistingEntry(at url: URL, expectedType: mode_t) throws -> Bool {
        var entry = stat()
        if lstat(url.path, &entry) == 0 {
            guard (entry.st_mode & S_IFMT) == expectedType, entry.st_uid == getuid() else {
                throw LioMyCardsError.invalidStoragePath
            }
            if expectedType == S_IFREG, entry.st_nlink != 1 {
                throw LioMyCardsError.invalidStoragePath
            }
            return true
        }
        guard errno == ENOENT else {
            throw LioMyCardsError.invalidStoragePath
        }
        return false
    }

    private static func hardenPrivateDirectory(_ url: URL) throws {
        let fd = try openAndHardenPrivateDirectory(url)
        close(fd)
    }

    private static func openAndHardenPrivateDirectory(_ url: URL) throws -> Int32 {
        let dirFD = open(url.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard dirFD >= 0 else { throw LioMyCardsError.invalidStoragePath }
        do {
            var entry = stat()
            guard fstat(dirFD, &entry) == 0,
                  (entry.st_mode & S_IFMT) == S_IFDIR,
                  entry.st_uid == getuid() else {
                throw LioMyCardsError.invalidStoragePath
            }
            if (entry.st_mode & 0o777) != 0o700 {
                guard fchmod(dirFD, 0o700) == 0 else {
                    throw CocoaError(.fileWriteNoPermission)
                }
            }
            try excludeFromBackup(url)
            return dirFD
        } catch {
            close(dirFD)
            throw error
        }
    }

    private static func excludeFromBackup(_ url: URL) throws {
        var stored = url
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try stored.setResourceValues(attributes)
    }

    private static func writeAtomically(_ data: Data, toDirectoryFD dirFD: Int32, directory: URL,
                                        fileName: String) throws {
        let tempName = ".\(fileName).tmp.\(UUID().uuidString)"
        let tempURL = directory.appendingPathComponent(tempName)
        let tempFD = openat(dirFD, tempName, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard tempFD >= 0 else { throw CocoaError(.fileWriteUnknown) }
        var tempOpen = true
        var tempMoved = false
        defer {
            if tempOpen { close(tempFD) }
            if !tempMoved { _ = unlinkat(dirFD, tempName, 0) }
        }
        guard fchmod(tempFD, 0o600) == 0 else { throw CocoaError(.fileWriteNoPermission) }
        try writeAll(data, to: tempFD)
        try excludeFromBackup(tempURL)
        #if os(iOS)
        try FileManager.default.setAttributes(
            [.protectionKey: FileProtectionType.complete, .posixPermissions: 0o600],
            ofItemAtPath: tempURL.path
        )
        #endif
        guard fchmod(tempFD, 0o600) == 0, fsync(tempFD) == 0 else {
            throw CocoaError(.fileWriteUnknown)
        }
        guard close(tempFD) == 0 else {
            tempOpen = false
            throw CocoaError(.fileWriteUnknown)
        }
        tempOpen = false
        guard renameat(dirFD, tempName, dirFD, fileName) == 0 else {
            throw CocoaError(.fileWriteUnknown)
        }
        tempMoved = true
        _ = fsync(dirFD)
    }

    private static func writeAll(_ data: Data, to fd: Int32) throws {
        try data.withUnsafeBytes { rawBuffer in
            guard let base = rawBuffer.baseAddress else { return }
            var offset = 0
            while offset < rawBuffer.count {
                let written = write(fd, base.advanced(by: offset), rawBuffer.count - offset)
                if written > 0 {
                    offset += written
                } else if written == -1 && errno == EINTR {
                    continue
                } else {
                    throw CocoaError(.fileWriteUnknown)
                }
            }
        }
    }

    private nonisolated static func readAll(from fd: Int32) throws -> Data {
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 65_536)
        while true {
            let bytesRead = buffer.withUnsafeMutableBytes { rawBuffer in
                read(fd, rawBuffer.baseAddress!, rawBuffer.count)
            }
            if bytesRead > 0 {
                data.append(buffer, count: bytesRead)
            } else if bytesRead == 0 {
                return data
            } else if errno == EINTR {
                continue
            } else {
                throw CocoaError(.fileReadUnknown)
            }
        }
    }
}

/// Optional host-supplied sources for My Cards (used in previews, tests, and account wiring).
struct LioMyCardsSources {
    let store: LioMyCardsStore?
    let hotelStore: LioReturnHotelStore?
    let ownerKey: String?
    let currentCity: String?

    init(store: LioMyCardsStore?, hotelStore: LioReturnHotelStore? = nil, ownerKey: String? = nil,
         currentCity: String? = nil) {
        self.store = store
        self.hotelStore = hotelStore
        self.ownerKey = ownerKey
        self.currentCity = currentCity
    }

    @MainActor static func resolve(explicit: LioMyCardsSources?, roadbookDirectory: URL?, ownerKey: String?,
                                   currentCity: String? = nil,
                                   isCurrent: @escaping @MainActor () -> Bool) -> LioMyCardsSources? {
        if let explicit { return explicit }
        guard let messageDirectory = LioReturnHotelTools.messageDirectory(roadbookDirectory: roadbookDirectory) else {
            return nil
        }
        return LioMyCardsSources(
            store: LioMyCardsStore(directory: LioMyCardsStore.storageDirectory(inMessageDirectory: messageDirectory),
                                   isCurrent: isCurrent),
            hotelStore: LioReturnHotelStore(directory: LioReturnHotelStore.storageDirectory(inMessageDirectory: messageDirectory),
                                            isCurrent: isCurrent),
            ownerKey: ownerKey,
            currentCity: currentCity
        )
    }
}

private struct LioMyCardsEnabledKey: EnvironmentKey {
    static var defaultValue: Bool? { nil }
}

private struct LioMyCardsSourcesKey: EnvironmentKey {
    static var defaultValue: LioMyCardsSources? { nil }
}

extension EnvironmentValues {
    /// Explicit feature-gate override for previews and tests. Defaults to `nil` (reads `G2CMyCardsEnabled`, off by default).
    var lioMyCardsEnabled: Bool? {
        get { self[LioMyCardsEnabledKey.self] }
        set { self[LioMyCardsEnabledKey.self] = newValue }
    }

    var lioMyCardsSources: LioMyCardsSources? {
        get { self[LioMyCardsSourcesKey.self] }
        set { self[LioMyCardsSourcesKey.self] = newValue }
    }
}

/// Observable in-memory model for My Cards. Clears immediately on account switch, sign-out, or session loss.
@MainActor @Observable final class LioMyCardsModel {
    private(set) var archive = LioMyCardsArchive()
    private(set) var hotel: LioMyCardHotelProjection?
    private(set) var cityMismatch = false
    private(set) var loaded = false
    private(set) var readFailed = false
    private(set) var hotelReadFailed = false
    private(set) var saveFailed = false
    private(set) var store: LioMyCardsStore?
    private(set) var hotelStore: LioReturnHotelStore?
    private(set) var ownerKey: String?
    private(set) var currentCity: String?
    @ObservationIgnored private var mutationGeneration: UInt64 = 0

    var hasStore: Bool { store != nil }
    var visibleHotel: LioMyCardHotelProjection? { cityMismatch ? nil : hotel }
    var cardCount: Int { archive.totalCount + (visibleHotel != nil ? 1 : 0) }
    var canShowCountBadge: Bool { loaded && !readFailed && store != nil }

    /// Count-only summary for the Me home entry row; never exposes card contents.
    static func badgeText(count: Int, available: Bool, language: LioLanguage) -> String? {
        guard available else { return nil }
        let n = LioLocalizedFormat.integer(count, language: language)
        let frCards = LioPluralCategory.integer(count, for: .french) == .one ? "\(n) carte" : "\(n) cartes"
        let ruCards: String = switch LioPluralCategory.integer(count, for: .russian) {
        case .one: "\(n) карточка"
        case .few: "\(n) карточки"
        case .zero, .two, .many, .other: "\(n) карточек"
        }
        let esCards = LioPluralCategory.integer(count, for: .spanish) == .one ? "\(n) tarjeta" : "\(n) tarjetas"
        let deCards = LioPluralCategory.integer(count, for: .german) == .one ? "\(n) Karte" : "\(n) Karten"
        return LioShowCardI18n.text(
            language,
            en: count == 1 ? "1 card" : "\(count) cards",
            zh: "\(count) 张",
            fr: frCards,
            ja: "\(n)枚",
            ru: ruCards,
            es: esCards,
            ko: "\(n)장",
            de: deCards
        )
    }

    func bind(sources: LioMyCardsSources?) {
        let nextKey = sources?.ownerKey
        let nextDirectory = sources?.store?.directory.standardizedFileURL
        let previousDirectory = store?.directory.standardizedFileURL
        let nextHotelDirectory = sources?.hotelStore?.directory.standardizedFileURL
        let previousHotelDirectory = hotelStore?.directory.standardizedFileURL
        let nextCity = sources?.currentCity
        if nextKey != ownerKey || nextDirectory != previousDirectory || sources == nil {
            resetContents()
        } else if nextHotelDirectory != previousHotelDirectory || nextCity != currentCity {
            mutationGeneration &+= 1
        }
        store = sources?.store
        hotelStore = sources?.hotelStore
        ownerKey = nextKey
        currentCity = nextCity
    }

    func reload() {
        mutationGeneration &+= 1
        guard let store else {
            resetContents()
            return
        }
        let activeOwner = ownerKey
        let activeDirectory = store.directory.standardizedFileURL
        do {
            let loadedArchive = try store.load(requiresReadableArchive: true)
            guard ownerKey == activeOwner, self.store?.directory.standardizedFileURL == activeDirectory else { return }
            archive = loadedArchive
            readFailed = false
            saveFailed = false
        } catch is CancellationError {
            resetContents()
            return
        } catch {
            archive = LioMyCardsArchive()
            readFailed = true
        }
        do {
            if let hotelStore, let savedHotel = try hotelStore.load(requiresReadableArchive: true) {
                guard ownerKey == activeOwner else { return }
                let projection = LioMyCardHotelProjection(hotel: savedHotel)
                hotel = projection
                hotelReadFailed = false
                cityMismatch = projection.map { !$0.matches(currentCity: currentCity) } ?? false
            } else {
                hotel = nil
                hotelReadFailed = false
                cityMismatch = false
            }
        } catch is CancellationError {
            resetContents()
            return
        } catch {
            hotel = nil
            hotelReadFailed = true
            cityMismatch = false
        }
        loaded = true
    }

    /// Off-main-actor reload for Me tab appear & async refreshes, preventing synchronous POSIX/JSON disk I/O
    /// on the first frame while fencing stale reads against account switches or concurrent writes.
    func reloadAsync() async {
        guard let store else {
            resetContents()
            return
        }
        guard store.current else {
            resetContents()
            return
        }
        let activeOwner = ownerKey
        let activeDirectory = store.directory.standardizedFileURL
        let activeHotelDirectoryURL = hotelStore?.current == true ? hotelStore?.directory : nil
        let activeHotelStandardized = activeHotelDirectoryURL?.standardizedFileURL
        let activeCity = currentCity
        let startGeneration = mutationGeneration

        struct DiskPayload: Sendable {
            let archive: Result<LioMyCardsArchive, any Error>
            let hotel: Result<LioStayHotel?, any Error>?
        }

        let payload: DiskPayload = await Task.detached(priority: .userInitiated) {
            let archiveResult = Result {
                try LioMyCardsStore.readFromDisk(in: activeDirectory, requiresReadableArchive: true)
            }
            let hotelResult: Result<LioStayHotel?, any Error>? = activeHotelDirectoryURL.map { dir in
                Result { try LioReturnHotelStore.readFromDisk(in: dir, requiresReadableArchive: true) }
            }
            return DiskPayload(archive: archiveResult, hotel: hotelResult)
        }.value

        guard !Task.isCancelled,
              mutationGeneration == startGeneration,
              ownerKey == activeOwner,
              currentCity == activeCity,
              self.store?.directory.standardizedFileURL == activeDirectory,
              self.store?.current == true,
              (self.hotelStore?.current == true ? self.hotelStore?.directory.standardizedFileURL : nil) == activeHotelStandardized else {
            return
        }

        switch payload.archive {
        case .success(let loadedArchive):
            archive = loadedArchive
            readFailed = false
            saveFailed = false
        case .failure(is CancellationError):
            resetContents()
            return
        case .failure:
            archive = LioMyCardsArchive()
            readFailed = true
        }

        if let hotelResult = payload.hotel {
            guard self.hotelStore?.current == true else {
                resetContents()
                return
            }
            switch hotelResult {
            case .success(let savedHotel):
                if let activeHotelDirectoryURL {
                    LioTravelProfileStore.shared.didReadHotel(savedHotel, directory: activeHotelDirectoryURL)
                }
                if let savedHotel {
                    let projection = LioMyCardHotelProjection(hotel: savedHotel)
                    hotel = projection
                    hotelReadFailed = false
                    cityMismatch = projection.map { !$0.matches(currentCity: activeCity) } ?? false
                } else {
                    hotel = nil
                    hotelReadFailed = false
                    cityMismatch = false
                }
            case .failure(is CancellationError):
                resetContents()
                return
            case .failure:
                hotel = nil
                hotelReadFailed = true
                cityMismatch = false
            }
        } else {
            hotel = nil
            hotelReadFailed = false
            cityMismatch = false
        }
        loaded = true
    }

    func clearMemoryState() {
        mutationGeneration &+= 1
        resetContents()
        store = nil
        hotelStore = nil
        ownerKey = nil
        currentCity = nil
    }

    @discardableResult
    func savePhrase(_ card: LioMyPhraseCard) -> Bool {
        guard let store, !readFailed else {
            saveFailed = true
            return false
        }
        do {
            let next = try store.upsertPhrase(card)
            mutationGeneration &+= 1
            archive = next
            saveFailed = false
            return true
        } catch is CancellationError {
            clearMemoryState()
            return false
        } catch {
            saveFailed = true
            return false
        }
    }

    @discardableResult
    func deletePhrase(id: UUID) -> Bool {
        guard let store, !readFailed else {
            saveFailed = true
            return false
        }
        do {
            let next = try store.deletePhrase(id: id)
            mutationGeneration &+= 1
            archive = next
            saveFailed = false
            return true
        } catch is CancellationError {
            clearMemoryState()
            return false
        } catch {
            saveFailed = true
            return false
        }
    }

    @discardableResult
    func saveAllergy(_ card: LioMyAllergyCard) -> Bool {
        guard card.confirmedByTraveller, let store, !readFailed else {
            saveFailed = true
            return false
        }
        do {
            let next = try store.upsertAllergy(card)
            mutationGeneration &+= 1
            archive = next
            saveFailed = false
            return true
        } catch is CancellationError {
            clearMemoryState()
            return false
        } catch {
            saveFailed = true
            return false
        }
    }

    @discardableResult
    func deleteAllergy(id: UUID) -> Bool {
        guard let store, !readFailed else {
            saveFailed = true
            return false
        }
        do {
            let next = try store.deleteAllergy(id: id)
            mutationGeneration &+= 1
            archive = next
            saveFailed = false
            return true
        } catch is CancellationError {
            clearMemoryState()
            return false
        } catch {
            saveFailed = true
            return false
        }
    }

    @discardableResult
    func clearAll() -> Bool {
        guard let store, !readFailed else {
            saveFailed = true
            return false
        }
        do {
            try store.clear()
            mutationGeneration &+= 1
            archive = LioMyCardsArchive()
            readFailed = false
            saveFailed = false
            return true
        } catch is CancellationError {
            clearMemoryState()
            return false
        } catch {
            saveFailed = true
            return false
        }
    }

    private func resetContents() {
        mutationGeneration &+= 1
        archive = LioMyCardsArchive()
        hotel = nil
        cityMismatch = false
        loaded = false
        readFailed = false
        hotelReadFailed = false
        saveFailed = false
    }
}
