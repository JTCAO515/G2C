import CJStrictJSON
import Foundation

/// Top-level browsing categories for Lio's Picks (01-product-conclusions §5).
/// Raw values double as URL query values for `go2china://tool/picks?category=...`.
enum LioPicksCategory: String, CaseIterable, Identifiable, Sendable {
    case forYou = "for-you"
    case hotels
    case food
    case sights

    var id: String { rawValue }

    init?(queryValue: String?) {
        guard let normalized = queryValue?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !normalized.isEmpty else { return nil }
        self.init(rawValue: normalized)
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .forYou:
            LioTripLocaleCopy.pick(
                language,
                en: "For you",
                zh: "为你推荐",
                fr: "Pour vous",
                ja: "おすすめ",
                ru: "Для вас",
                es: "Para ti",
                ko: "추천",
                de: "Für dich"
            )
        case .hotels:
            LioTripLocaleCopy.pick(
                language,
                en: "Hotels",
                zh: "酒店",
                fr: "Hôtels",
                ja: "ホテル",
                ru: "Отели",
                es: "Hoteles",
                ko: "호텔",
                de: "Unterkünfte"
            )
        case .food:
            LioTripLocaleCopy.pick(
                language,
                en: "Food",
                zh: "美食",
                fr: "Restaurants",
                ja: "グルメ",
                ru: "Еда",
                es: "Gastronomía",
                ko: "맛집",
                de: "Essen"
            )
        case .sights:
            LioTripLocaleCopy.pick(
                language,
                en: "Sights",
                zh: "景点",
                fr: "Lieux à voir",
                ja: "観光地",
                ru: "Места",
                es: "Lugares",
                ko: "명소",
                de: "Sehenswertes"
            )
        }
    }

    var symbol: String {
        switch self {
        case .forYou: "sparkles"
        case .hotels: "bed.double"
        case .food: "fork.knife"
        case .sights: "camera"
        }
    }

    /// Shopping/gifts and transport hubs stay outside core Lio's Picks categories.
    func matches(_ category: LioPlace.Category) -> Bool {
        switch self {
        case .forYou: category == .hotel || category == .food || category == .attraction
        case .hotels: category == .hotel
        case .food: category == .food
        case .sights: category == .attraction
        }
    }
}

/// Three-state objective fact representation.
/// Iron rule: missing, unverified, or expired facts MUST map to `.unknown`, never `.satisfied`.
enum LioFactState<T: Sendable>: Sendable {
    case satisfied(T)
    case unsatisfied(reason: String?)
    case unknown

    var isSatisfied: Bool {
        if case .satisfied = self { return true }
        return false
    }

    var satisfiedValue: T? {
        if case .satisfied(let value) = self { return value }
        return nil
    }
}

extension LioFactState: Equatable where T: Equatable {}

/// Real Gregorian calendar day (`YYYY-MM-DD`) evaluated in China-local time (`Asia/Shanghai`)
/// to match `LioHotelSearch.calendar` and `LioStayWindow`.
struct LioCalendarDay: Equatable, Comparable, Sendable, CustomStringConvertible {
    let year: Int
    let month: Int
    let day: Int

    var description: String {
        String(format: "%04d-%02d-%02d", year, month, day)
    }

    init?(year: Int, month: Int, day: Int) {
        guard (1970...2100).contains(year), (1...12).contains(month), (1...31).contains(day) else {
            return nil
        }
        var components = DateComponents()
        components.calendar = LioHotelSearch.calendar
        components.timeZone = LioHotelSearch.calendar.timeZone
        components.year = year
        components.month = month
        components.day = day
        guard let date = LioHotelSearch.calendar.date(from: components) else { return nil }
        let check = LioHotelSearch.calendar.dateComponents([.year, .month, .day], from: date)
        guard check.year == year, check.month == month, check.day == day else { return nil }
        self.year = year
        self.month = month
        self.day = day
    }

    init?(isoDate: String) {
        let bytes = Array(isoDate.utf8)
        guard bytes.count == 10, bytes[4] == 45, bytes[7] == 45 else { return nil }
        func digits(_ range: Range<Int>) -> Int? {
            var total = 0
            for idx in range {
                let byte = bytes[idx]
                guard (48...57).contains(byte) else { return nil }
                total = total * 10 + Int(byte - 48)
            }
            return total
        }
        guard let year = digits(0..<4),
              let month = digits(5..<7),
              let day = digits(8..<10) else { return nil }
        self.init(year: year, month: month, day: day)
    }

    init(_ date: Date, calendar: Calendar = LioHotelSearch.calendar) {
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        year = parts.year ?? 1970
        month = parts.month ?? 1
        day = parts.day ?? 1
    }

    static func < (lhs: LioCalendarDay, rhs: LioCalendarDay) -> Bool {
        (lhs.year, lhs.month, lhs.day) < (rhs.year, rhs.month, rhs.day)
    }
}

/// Known sidecar fact keys defined in `g2c-picks-overlay.1`.
enum LioPickFactKey: String, CaseIterable, Identifiable, Sendable {
    case englishFrontDesk = "english_front_desk"
    case englishMenu = "english_menu"
    case humanOrdering = "human_ordering"
    case localPhoneRequired = "local_phone_required"
    case bookingRule = "booking_rule"
    case noiseLevel = "noise_level"

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .englishFrontDesk:
            LioTripLocaleCopy.pick(
                language,
                en: "English front desk",
                zh: "英语前台",
                fr: "Réception anglophone",
                ja: "英語対応フロント",
                ru: "Англоязычная стойка",
                es: "Recepción en inglés",
                ko: "영어 가능 프런트",
                de: "Englischsprachige Rezeption"
            )
        case .englishMenu:
            LioTripLocaleCopy.pick(
                language,
                en: "English / picture menu",
                zh: "外语或图片菜单",
                fr: "Menu en anglais / avec photos",
                ja: "外国語・写真付きメニュー",
                ru: "Меню на английском / с фото",
                es: "Menú en inglés / con fotos",
                ko: "외국어 또는 사진 메뉴",
                de: "Englische / bebilderte Speisekarte"
            )
        case .humanOrdering:
            LioTripLocaleCopy.pick(
                language,
                en: "Staff ordering",
                zh: "人工点单",
                fr: "Commande auprès du personnel",
                ja: "店員による注文対応",
                ru: "Заказ через персонал",
                es: "Pedido con el personal",
                ko: "직원 주문 가능",
                de: "Bestellung beim Personal"
            )
        case .localPhoneRequired:
            LioTripLocaleCopy.pick(
                language,
                en: "Local phone required",
                zh: "是否需本地手机号",
                fr: "Numéro local requis",
                ja: "現地電話番号の要否",
                ru: "Нужен местный номер",
                es: "Requiere teléfono local",
                ko: "현지 전화번호 필요 여부",
                de: "Lokale Nummer erforderlich"
            )
        case .bookingRule:
            LioTripLocaleCopy.pick(
                language,
                en: "Reservation rule",
                zh: "预约规则",
                fr: "Règle de réservation",
                ja: "予約ルール",
                ru: "Правила бронирования",
                es: "Regla de reserva",
                ko: "예약 규정",
                de: "Reservierungsregel"
            )
        case .noiseLevel:
            LioTripLocaleCopy.pick(
                language,
                en: "Room noise",
                zh: "房间噪声",
                fr: "Niveau sonore",
                ja: "客室の静かさ",
                ru: "Уровень шума в номере",
                es: "Ruido en la habitación",
                ko: "객실 소음",
                de: "Zimmerruhe"
            )
        }
    }

    static func keys(for category: LioPlace.Category) -> [LioPickFactKey] {
        switch category {
        case .hotel: [.englishFrontDesk, .noiseLevel]
        case .food: [.englishMenu, .humanOrdering, .localPhoneRequired]
        case .attraction: [.bookingRule]
        case .shopping, .hub, .other: []
        }
    }
}

/// Verified detail carried inside `.satisfied(...)` for a fact backed by a non-expired verification record.
struct LioFactDetail: Equatable, Sendable {
    let detail: String?
    let verifiedOn: LioCalendarDay
    let reviewDueOn: LioCalendarDay
    let sourceURL: URL?
}

/// A single fact that currently has a valid, non-expired human verification record as of an evaluation date.
struct LioVerifiedFact: Equatable, Identifiable, Sendable {
    let key: LioPickFactKey
    let state: LioFactState<LioFactDetail>
    let verifiedOn: LioCalendarDay
    let reviewDueOn: LioCalendarDay
    let sourceURL: URL?

    var id: LioPickFactKey { key }
}

/// Raw fact record decoded from `LioPicksOverlay.v1.json`.
/// Runtime evaluation via `state(asOf:)` enforces expiration and missing-date downgrade to `.unknown`.
struct LioFactRecord: Equatable, Sendable {
    enum Status: String, Sendable {
        case satisfied
        case unsatisfied
        case unknown
    }

    let status: Status
    let hours: String?
    let reason: String?
    let verifiedOn: LioCalendarDay?
    let reviewDueOn: LioCalendarDay?
    let sourceURL: URL?

    /// Returns `true` only when status is known, both dates exist, `verifiedOn <= reviewDueOn`,
    /// `verifiedOn <= today`, and `reviewDueOn >= today`.
    func isVerificationValid(asOf date: Date, calendar: Calendar = LioHotelSearch.calendar) -> Bool {
        guard status != .unknown, let verifiedOn, let reviewDueOn, reviewDueOn >= verifiedOn else {
            return false
        }
        let today = LioCalendarDay(date, calendar: calendar)
        return verifiedOn <= today && reviewDueOn >= today
    }

    /// Returns `true` when dates exist and `reviewDueOn < today` (explicitly lapsed verification).
    func isExpired(asOf date: Date, calendar: Calendar = LioHotelSearch.calendar) -> Bool {
        guard let verifiedOn, let reviewDueOn, reviewDueOn >= verifiedOn else { return false }
        let today = LioCalendarDay(date, calendar: calendar)
        return reviewDueOn < today
    }

    /// Evaluates the fact strictly as of `date`. Missing or expired verification always yields `.unknown`.
    func state(asOf date: Date, calendar: Calendar = LioHotelSearch.calendar) -> LioFactState<LioFactDetail> {
        guard isVerificationValid(asOf: date, calendar: calendar),
              let verifiedOn,
              let reviewDueOn else {
            return .unknown
        }
        switch status {
        case .satisfied:
            return .satisfied(LioFactDetail(
                detail: hours,
                verifiedOn: verifiedOn,
                reviewDueOn: reviewDueOn,
                sourceURL: sourceURL
            ))
        case .unsatisfied:
            return .unsatisfied(reason: reason ?? hours)
        case .unknown:
            return .unknown
        }
    }
}

/// Badge 1 (`Lio Recommended`): team editorial curation with an explicit reason.
/// Strictly independent of fact verification and personal match.
struct LioEditorialRecommendation: Equatable, Sendable {
    static let none = LioEditorialRecommendation(isRecommended: false, reason: nil)

    let isRecommended: Bool
    let reason: String?
}

/// Badge 3 (`Best match for you`): personalised fit judgement for the current traveller.
/// Strictly independent and MUST never overwrite editorial curation or human fact verification.
struct LioPersonalMatch: Equatable, Sendable {
    let summaryEN: String
    let summaryZH: String
    let score: Double?
    let reasons: [String]

    init(summaryEN: String, summaryZH: String, score: Double? = nil, reasons: [String] = []) {
        self.summaryEN = summaryEN
        self.summaryZH = summaryZH
        self.score = score.flatMap { $0.isFinite ? min(1, max(0, $0)) : nil }
        self.reasons = reasons
    }

    func summary(_ language: LioLanguage) -> String {
        language == .chinese ? summaryZH : summaryEN
    }
}

/// Optional sidecar overlay (`g2c-picks-overlay.1`) keyed by stable `LioPlace.id`.
/// Keeps `LioPlaces.v1.json` (`g2c-places-app.1`) completely unchanged.
struct LioPicksOverlay: Equatable, Sendable {
    static let schemaVersion = "g2c-picks-overlay.1"
    static let maxBytes = 1_048_576
    static let empty = LioPicksOverlay(generatedOn: nil, entries: [:])

    struct Entry: Equatable, Sendable {
        let editorialRecommended: Bool
        let editorialReason: String?
        let facts: [LioPickFactKey: LioFactRecord]

        var editorial: LioEditorialRecommendation {
            LioEditorialRecommendation(
                isRecommended: editorialRecommended,
                reason: editorialRecommended ? editorialReason : nil
            )
        }
    }

    enum DecodeError: Error, Equatable, Sendable {
        case tooLarge
        case invalidJSON
        case unsupportedSchema
        case unexpectedKey
        case missingField
        case invalidValue
        case invalidDate
        case invalidDateRange
        case invalidSourceURL
    }

    let generatedOn: LioCalendarDay?
    let entries: [String: Entry]

    func entry(for placeID: String) -> Entry? { entries[placeID] }

    /// Graceful optional loader: missing, unknown-schema, or malformed sidecar data degrades to `.empty`.
    static func load(from data: Data?) -> LioPicksOverlay {
        guard let data else { return .empty }
        return (try? decode(from: data)) ?? .empty
    }

    /// Strict decoder for `g2c-picks-overlay.1` using `CJStrictJSON` (rejects duplicate keys, trailing garbage,
    /// unknown keys, wrong schema, inverted date windows, and non-HTTPS source links).
    static func decode(from data: Data) throws -> LioPicksOverlay {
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
        let rootKeys: Set<String> = ["schema", "generated_on", "entries"]
        guard Set(root.keys) == rootKeys else {
            throw rootKeys.isSubset(of: root.keys) ? DecodeError.unexpectedKey : DecodeError.missingField
        }
        guard case let .string(schema) = root["schema"], schema == schemaVersion else {
            throw DecodeError.unsupportedSchema
        }
        let generatedOn = try parseRequiredDay(root["generated_on"])
        guard case let .object(rawEntries) = root["entries"] else { throw DecodeError.invalidValue }
        var decodedEntries: [String: Entry] = [:]
        decodedEntries.reserveCapacity(rawEntries.count)
        for (placeID, rawEntry) in rawEntries {
            guard !placeID.isEmpty,
                  placeID.trimmingCharacters(in: .whitespacesAndNewlines) == placeID,
                  placeID.rangeOfCharacter(from: .controlCharacters.union(.newlines)) == nil else {
                throw DecodeError.invalidValue
            }
            decodedEntries[placeID] = try decodeEntry(rawEntry)
        }
        return LioPicksOverlay(generatedOn: generatedOn, entries: decodedEntries)
    }

    private enum Policy: StrictJSONPolicy {
        static let failure = DecodeError.invalidJSON
        static let maximumDepth = 6
        static let requiresObjectRoot = true
    }

    private static let entryKeys: Set<String> = ["editorial_recommended", "editorial_reason", "facts"]
    private static let knownFactKeys = Set(LioPickFactKey.allCases.map(\.rawValue))
    private static let allowedFactFields: Set<String> = [
        "status", "hours", "reason", "verified_on", "review_due_on", "source_url"
    ]

    private static func decodeEntry(_ value: StrictJSONValue) throws -> Entry {
        guard case let .object(obj) = value else { throw DecodeError.invalidValue }
        guard Set(obj.keys) == entryKeys else {
            throw entryKeys.isSubset(of: obj.keys) ? DecodeError.unexpectedKey : DecodeError.missingField
        }
        guard case let .boolean(recommended) = obj["editorial_recommended"] else {
            throw DecodeError.invalidValue
        }
        let reason = try parseOptionalText(obj["editorial_reason"])
        guard case let .object(rawFacts) = obj["facts"] else { throw DecodeError.invalidValue }
        var facts: [LioPickFactKey: LioFactRecord] = [:]
        for (rawKey, rawFact) in rawFacts {
            guard knownFactKeys.contains(rawKey), let key = LioPickFactKey(rawValue: rawKey) else {
                throw DecodeError.unexpectedKey
            }
            if case .null = rawFact { continue }
            facts[key] = try decodeFact(rawFact)
        }
        return Entry(editorialRecommended: recommended, editorialReason: reason, facts: facts)
    }

    private static func decodeFact(_ value: StrictJSONValue) throws -> LioFactRecord {
        guard case let .object(obj) = value else { throw DecodeError.invalidValue }
        let keys = Set(obj.keys)
        guard keys.contains("status") else { throw DecodeError.missingField }
        guard keys.isSubset(of: allowedFactFields) else { throw DecodeError.unexpectedKey }
        guard case let .string(rawStatus) = obj["status"],
              let status = LioFactRecord.Status(rawValue: rawStatus) else {
            throw DecodeError.invalidValue
        }
        let hours = try parseOptionalText(obj["hours"])
        let reason = try parseOptionalText(obj["reason"])
        let verifiedOn = try parseOptionalDay(obj["verified_on"])
        let reviewDueOn = try parseOptionalDay(obj["review_due_on"])
        if let verifiedOn, let reviewDueOn, reviewDueOn < verifiedOn {
            throw DecodeError.invalidDateRange
        }
        let sourceURL = try parseOptionalHTTPSURL(obj["source_url"])
        return LioFactRecord(
            status: status,
            hours: hours,
            reason: reason,
            verifiedOn: verifiedOn,
            reviewDueOn: reviewDueOn,
            sourceURL: sourceURL
        )
    }

    private static func parseOptionalText(_ value: StrictJSONValue?) throws -> String? {
        guard let value else { return nil }
        switch value {
        case .null: return nil
        case .string(let text):
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty,
                  trimmed.unicodeScalars.count <= 280,
                  trimmed.rangeOfCharacter(from: .controlCharacters.union(.newlines)) == nil else {
                throw DecodeError.invalidValue
            }
            return trimmed
        default: throw DecodeError.invalidValue
        }
    }

    private static func parseRequiredDay(_ value: StrictJSONValue?) throws -> LioCalendarDay {
        guard case let .string(text) = value, let day = LioCalendarDay(isoDate: text) else {
            throw DecodeError.invalidDate
        }
        return day
    }

    private static func parseOptionalDay(_ value: StrictJSONValue?) throws -> LioCalendarDay? {
        guard let value else { return nil }
        switch value {
        case .null: return nil
        case .string(let text):
            guard let day = LioCalendarDay(isoDate: text) else { throw DecodeError.invalidDate }
            return day
        default: throw DecodeError.invalidDate
        }
    }

    private static func parseOptionalHTTPSURL(_ value: StrictJSONValue?) throws -> URL? {
        guard let value else { return nil }
        switch value {
        case .null: return nil
        case .string(let text):
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard let url = URL(string: trimmed),
                  url.scheme?.lowercased() == "https",
                  let host = url.host, !host.isEmpty,
                  url.user == nil, url.password == nil else {
                throw DecodeError.invalidSourceURL
            }
            return url
        default: throw DecodeError.invalidSourceURL
        }
    }
}

/// Combined place + optional overlay + optional personal match item.
/// All three trust signals are kept strictly separate and immutable:
/// - `editorial` (`Lio Recommended`)
/// - `verifiedFacts(asOf:)` (`Verified by Lio`, auto-expires when `reviewDueOn < today`)
/// - `personalMatch` (`Best match for you`, never mutates editorial or verification flags)
struct LioPickItem: Identifiable, Equatable, Sendable {
    let entry: LioPlaceCatalog.Entry
    let editorial: LioEditorialRecommendation
    private let factRecords: [LioPickFactKey: LioFactRecord]
    let personalMatch: LioPersonalMatch?

    var id: String { entry.id }
    var place: LioPlace { entry.place }
    var star: Int? { entry.extras.star }
    var hasStarRating: Bool { entry.extras.star != nil }

    /// Badge 1: true only when backed by editorial curation and not unreviewed dev data.
    var editorialRecommended: Bool {
        !entry.isDevelopment && editorial.isRecommended
    }

    init(
        entry: LioPlaceCatalog.Entry,
        overlayEntry: LioPicksOverlay.Entry? = nil,
        personalMatch: LioPersonalMatch? = nil
    ) {
        self.entry = entry
        self.editorial = entry.isDevelopment ? .none : (overlayEntry?.editorial ?? .none)
        self.factRecords = entry.isDevelopment ? [:] : (overlayEntry?.facts ?? [:])
        self.personalMatch = personalMatch
    }

    /// Returns a copy with a different personal match without touching editorial or fact records.
    func withPersonalMatch(_ match: LioPersonalMatch?) -> LioPickItem {
        LioPickItem(
            entry: entry,
            editorial: editorial,
            factRecords: factRecords,
            personalMatch: match
        )
    }

    private init(
        entry: LioPlaceCatalog.Entry,
        editorial: LioEditorialRecommendation,
        factRecords: [LioPickFactKey: LioFactRecord],
        personalMatch: LioPersonalMatch?
    ) {
        self.entry = entry
        self.editorial = editorial
        self.factRecords = factRecords
        self.personalMatch = personalMatch
    }

    /// Evaluates one concrete fact strictly as of `date`. Missing or expired records always return `.unknown`.
    func factState(
        _ key: LioPickFactKey,
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar
    ) -> LioFactState<LioFactDetail> {
        guard let record = factRecords[key] else { return .unknown }
        return record.state(asOf: date, calendar: calendar)
    }

    /// Badge 2 (`Verified by Lio`): all concrete facts with valid, non-expired verification as of `date`.
    /// Any expired or missing-date record is automatically excluded.
    func verifiedFacts(
        asOf date: Date = .now,
        calendar: Calendar = LioHotelSearch.calendar
    ) -> [LioVerifiedFact] {
        guard !entry.isDevelopment else { return [] }
        return LioPickFactKey.allCases.compactMap { key in
            guard let record = factRecords[key],
                  record.isVerificationValid(asOf: date, calendar: calendar),
                  let verifiedOn = record.verifiedOn,
                  let reviewDueOn = record.reviewDueOn else {
                return nil
            }
            let evaluated = record.state(asOf: date, calendar: calendar)
            if case .unknown = evaluated { return nil }
            return LioVerifiedFact(
                key: key,
                state: evaluated,
                verifiedOn: verifiedOn,
                reviewDueOn: reviewDueOn,
                sourceURL: record.sourceURL
            )
        }
    }

    func hasVerifiedBadge(asOf date: Date = .now, calendar: Calendar = LioHotelSearch.calendar) -> Bool {
        !verifiedFacts(asOf: date, calendar: calendar).isEmpty
    }

    /// True if any recorded fact has a lapsed `reviewDueOn < today`.
    func hasExpiredFacts(asOf date: Date = .now, calendar: Calendar = LioHotelSearch.calendar) -> Bool {
        guard !entry.isDevelopment else { return false }
        return factRecords.values.contains { $0.isExpired(asOf: date, calendar: calendar) }
    }

    /// True if the sidecar overlay contains any fact records (verified, unknown, or expired) for this place.
    var hasRecordedFacts: Bool {
        !entry.isDevelopment && !factRecords.isEmpty
    }

    /// Latest `verifiedOn` among currently valid verified facts, used for concise badge captions.
    func latestVerifiedDay(asOf date: Date = .now, calendar: Calendar = LioHotelSearch.calendar) -> LioCalendarDay? {
        verifiedFacts(asOf: date, calendar: calendar).map(\.verifiedOn).max()
    }
}
