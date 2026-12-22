import Foundation

/// A card from the card catalogue v1 (`cards.1`, #2836; `docs/design/lio-card-catalog.md`): the server picks and fills
/// it in code and checks it before it leaves, so the app only draws it. Reading is still a trust boundary: a card the
/// app cannot read whole (an unknown kind, a required field missing or the wrong type, a link that is not https) is
/// left out on its own, and the answer's text and other cards stay (catalogue §1.4).
enum LioCatalogCard: Hashable, Sendable {
    /// Ask someone nearby: the Chinese request large for them, the traveler's own gloss and words small for the traveler.
    case ask(zh: String, gloss: String, original: String?)
    /// Show the driver.
    case driver(destinationZH: String, addressZH: String?, landmark: String?, pickupNote: String?)
    /// An official source, opened on a tap: who published it and when, and the day it was checked (`YYYY-MM-DD`).
    case source(title: String, url: URL, observedAt: String, publisher: String, publishedOn: String)
    /// Numbered steps, 2–6, under the destination when there is one.
    case steps([String], destinationZH: String?)
    /// Local help (#2991): the server's reviewed fixed sentences, word for word, and the numbers they hold. Drawn as
    /// plain text, one sentence a line (the server checked both lists). The only action is calling one of `numbers`,
    /// and only in a build with `G2CLocalHelpDialEnabled` on.
    case localHelp(channels: [String], numbers: [String])
    /// Offer to make an allergy card for restaurant staff: up to nine allergen keys and no words. The traveller picks
    /// from the closed list and confirms; only keys the app knows are kept (`LioAllergyOffer.swift`).
    case allergyOffer(items: [LioFoodAllergen])
    /// Code-filled place recommendation from the place library / verified overlay (W1-0, `cards.1` additive).
    case pickChoice(
        primaryID: String,
        primaryReasonKeys: [String],
        tradeoff: String,
        altID: String?,
        altWhen: String?,
        verifiedStatus: VerifiedStatus
    )
    /// Bilingual phrase hint offered for traveler-confirmed local saving to per-account `My Cards` (W1-0, `cards.1` additive).
    case savePhraseHint(zh: String, gloss: String, phraseKind: PhraseKind)

    /// Verification status of a `pick_choice` place recommendation (`cards.VERIFIED_STATUSES`).
    enum VerifiedStatus: String, Sendable {
        case verified, stale, unknown
    }

    /// Classification of a `save_phrase_hint` card (`cards.PHRASE_KINDS`).
    enum PhraseKind: String, Sendable {
        case customPhrase = "custom_phrase"
        case inquiry
    }

    /// The catalogue's kinds, in the wire's own words.
    enum Kind: String, CaseIterable, Sendable {
        case ask, driver, source, steps
        case localHelp = "local_help"
        case allergyOffer = "allergy_offer"
        case pickChoice = "pick_choice"
        case savePhraseHint = "save_phrase_hint"

        /// The fields the catalogue has for this kind, `kind` included.
        var fields: Set<String> {
            switch self {
            case .ask: ["kind", "zh", "gloss", "original"]
            case .driver: ["kind", "destination_zh", "address_zh", "landmark", "pickup_note"]
            case .source: ["kind", "title", "url", "observed_at", "publisher", "published_on"]
            case .steps: ["kind", "steps", "destination_zh"]
            case .localHelp: ["kind", "channels", "numbers"]
            case .allergyOffer: ["kind", "items"]
            case .pickChoice: ["kind", "primary_id", "primary_reason_keys", "tradeoff", "alt_id", "alt_when", "verified_status"]
            case .savePhraseHint: ["kind", "zh", "gloss", "phrase_kind"]
            }
        }
    }

    var kind: Kind {
        switch self {
        case .ask: .ask
        case .driver: .driver
        case .source: .source
        case .steps: .steps
        case .localHelp: .localHelp
        case .allergyOffer: .allergyOffer
        case .pickChoice: .pickChoice
        case .savePhraseHint: .savePhraseHint
        }
    }

    /// The cards a list holds, in order: unreadable ones and a second card of one kind left out. An allergy offer is
    /// left out too while its switch is off, as if the app did not know the kind.
    static func cards(_ list: [Any], allergyOffer: Bool = LioAllergyOfferFeature.enabledInBuild) -> [LioCatalogCard] {
        var seen = Set<Kind>()
        return list.compactMap { item in
            guard let object = item as? [String: Any], let card = LioCatalogCard(object),
                  allergyOffer || card.kind != .allergyOffer, seen.insert(card.kind).inserted
            else { return nil }
            return card
        }
    }

    /// One card read from its JSON object; nil when it cannot be drawn as the catalogue describes it.
    init?(_ object: [String: Any]) {
        func text(_ key: String) -> String? {
            guard let value = object[key] as? String,
                  !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
            return value
        }
        /// An optional field: absent is fine; present, it must be text.
        func optional(_ key: String) -> String?? {
            guard let value = object[key], !(value is NSNull) else { return .some(nil) }
            guard value is String else { return nil }
            return .some(text(key))
        }
        // A field the catalogue does not have for this kind drops the card (contracts/message/LIO-ANSWER-RICH-V2.md).
        guard let raw = object["kind"] as? String, let kind = Kind(rawValue: raw),
              Set(object.keys).subtracting(kind.fields).isEmpty else { return nil }
        switch kind {
        case .ask:
            guard let zh = text("zh"), let gloss = text("gloss"), let original = optional("original") else { return nil }
            self = .ask(zh: zh, gloss: gloss, original: original)
        case .driver:
            guard let destination = text("destination_zh"), let address = optional("address_zh"),
                  let landmark = optional("landmark"), let pickup = optional("pickup_note") else { return nil }
            self = .driver(destinationZH: destination, addressZH: address, landmark: landmark, pickupNote: pickup)
        case .source:
            guard let title = text("title"), let link = text("url"), let url = Self.https(link),
                  let observed = text("observed_at"), Self.day(observed) != nil,
                  let publisher = text("publisher"), publisher.unicodeScalars.count <= 60,
                  let published = text("published_on"), Self.day(published) != nil else { return nil }
            self = .source(title: title, url: url, observedAt: observed, publisher: publisher, publishedOn: published)
        case .steps:
            guard let raw = object["steps"] as? [Any], (2...6).contains(raw.count) else { return nil }
            let steps = raw.compactMap { ($0 as? String).flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 } }
            guard steps.count == raw.count, let destination = optional("destination_zh") else { return nil }
            self = .steps(steps, destinationZH: destination)
        case .localHelp:
            // 1–9 sentences and 1–8 numbers, every line text; the server has checked that they are the reviewed ones.
            func lines(_ key: String, _ range: ClosedRange<Int>) -> [String]? {
                guard let raw = object[key] as? [Any], range.contains(raw.count) else { return nil }
                let lines = raw.compactMap { ($0 as? String).flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 } }
                return lines.count == raw.count ? lines : nil
            }
            guard let channels = lines("channels", 1...9), let numbers = lines("numbers", 1...8) else { return nil }
            self = .localHelp(channels: channels, numbers: numbers)
        case .allergyOffer:
            // 0–9 keys, every one text. A key the app does not know is dropped; the rest keep the list's order.
            guard let raw = object["items"] as? [Any], raw.count <= LioFoodAllergen.allCases.count,
                  raw.allSatisfy({ $0 is String }) else { return nil }
            self = .allergyOffer(items: LioFoodAllergen.offered(keys: raw))
        case .pickChoice:
            guard let primaryID = object["primary_id"] as? String, Self.placeID(primaryID),
                  let rawReasons = object["primary_reason_keys"] as? [Any], (1...2).contains(rawReasons.count)
            else { return nil }
            let reasons = rawReasons.compactMap { ($0 as? String).flatMap { Self.singleLine($0, maxChars: 80) } }
            guard reasons.count == rawReasons.count, Set(reasons).count == reasons.count,
                  let rawTradeoff = object["tradeoff"] as? String,
                  let tradeoff = Self.singleLine(rawTradeoff, maxChars: 80),
                  let rawStatus = object["verified_status"] as? String,
                  let status = VerifiedStatus(rawValue: rawStatus)
            else { return nil }
            let altID: String?
            if let value = object["alt_id"], !(value is NSNull) {
                guard let string = value as? String, Self.placeID(string), string != primaryID else { return nil }
                altID = string
            } else {
                altID = nil
            }
            let altWhen: String?
            if let value = object["alt_when"], !(value is NSNull) {
                guard let string = value as? String,
                      let clean = Self.singleLine(string, maxChars: 80),
                      altID != nil else { return nil }
                altWhen = clean
            } else {
                altWhen = nil
            }
            self = .pickChoice(
                primaryID: primaryID,
                primaryReasonKeys: reasons,
                tradeoff: tradeoff,
                altID: altID,
                altWhen: altWhen,
                verifiedStatus: status
            )
        case .savePhraseHint:
            guard let rawZH = object["zh"] as? String, let zh = Self.singleLine(rawZH, maxChars: 120),
                  let rawGloss = object["gloss"] as? String, let gloss = Self.singleLine(rawGloss, maxChars: 160),
                  let rawPhraseKind = object["phrase_kind"] as? String,
                  let phraseKind = PhraseKind(rawValue: rawPhraseKind)
            else { return nil }
            self = .savePhraseHint(zh: zh, gloss: gloss, phraseKind: phraseKind)
        }
    }

    /// Matches the server's place ID rule (`cards._place_id`): ASCII `^pl_[a-z]{2}_[a-z0-9]+(_[a-z0-9]+)*$`, ≤64 chars.
    static func placeID(_ value: String) -> Bool {
        let scalars = value.unicodeScalars
        guard scalars.count <= 64, scalars.allSatisfy({ $0.value < 0x80 }) else { return false }
        let parts = value.split(separator: "_", omittingEmptySubsequences: false)
        guard parts.count >= 3, parts[0] == "pl", parts[1].unicodeScalars.count == 2,
              parts[1].unicodeScalars.allSatisfy({ (0x61...0x7A).contains($0.value) }) else { return false }
        return parts[2...].allSatisfy { part in
            !part.isEmpty && part.unicodeScalars.allSatisfy {
                (0x61...0x7A).contains($0.value) || (0x30...0x39).contains($0.value)
            }
        }
    }

    /// Bounded single-line text matching `cards._line_problem` and `cards._bad_char`.
    static func singleLine(_ value: String, maxChars: Int) -> String? {
        let scalars = Array(value.unicodeScalars)
        guard !scalars.isEmpty,
              scalars.count <= maxChars,
              value == value.trimmingCharacters(in: .whitespacesAndNewlines)
        else { return nil }
        var index = 0
        while index < scalars.count {
            let scalar = scalars[index]
            let code = scalar.value
            if code == subdivisionFlag, index + 1 < scalars.count, tagRange.contains(scalars[index + 1].value) {
                var end = index + 1
                while end < scalars.count, tagRange.contains(scalars[end].value) {
                    end += 1
                }
                let sequence = scalars[(index + 1)..<end].map(\.value)
                guard end < scalars.count,
                      scalars[end].value == cancelTag,
                      allowedSubdivisionTagSequences.contains(sequence)
                else { return nil }
                index = end + 1
                continue
            }
            if isNoncharacter(code) { return nil }
            if code != 0x20 && code != 0x200D && code != 0xFE0E && code != 0xFE0F {
                let cat = scalar.properties.generalCategory
                if cat == .control || cat == .lineSeparator || cat == .paragraphSeparator
                    || cat == .format || cat == .surrogate || cat == .privateUse || cat == .spaceSeparator {
                    return nil
                }
            }
            index += 1
        }
        guard scalars.contains(where: isVisibleLNPS) else { return nil }
        return value
    }

    private static let subdivisionFlag: UInt32 = 0x1F3F4
    private static let tagRange: ClosedRange<UInt32> = 0xE0020...0xE007E
    private static let cancelTag: UInt32 = 0xE007F
    private static let allowedSubdivisionTagSequences: Set<[UInt32]> = Set(
        ["gbeng", "gbsct", "gbwls"].map { name in name.unicodeScalars.map { 0xE0000 + $0.value } }
    )

    private static func isNoncharacter(_ code: UInt32) -> Bool {
        (0xFDD0...0xFDEF).contains(code) || (code & 0xFFFE) == 0xFFFE
    }

    private static func isInvisible(_ code: UInt32) -> Bool {
        switch code {
        case 0x3164, 0x115F, 0x1160, 0xFFA0, 0x2800, 0x034F, 0x17B4, 0x17B5,
             0x180B...0x180F, 0xFE00...0xFE0F, 0xE0100...0xE01EF:
            true
        default:
            false
        }
    }

    private static func isVisibleLNPS(_ scalar: Unicode.Scalar) -> Bool {
        guard !isInvisible(scalar.value) else { return false }
        switch scalar.properties.generalCategory {
        case .uppercaseLetter, .lowercaseLetter, .titlecaseLetter, .modifierLetter, .otherLetter,
             .decimalNumber, .letterNumber, .otherNumber,
             .connectorPunctuation, .dashPunctuation, .openPunctuation, .closePunctuation,
             .initialPunctuation, .finalPunctuation, .otherPunctuation,
             .mathSymbol, .currencySymbol, .modifierSymbol, .otherSymbol:
            return true
        default:
            return false
        }
    }

    /// Whether this card currently has a native inline view in `LioCatalogCards`.
    var isRenderable: Bool {
        switch self {
        case .ask, .driver, .source, .steps, .localHelp, .allergyOffer, .pickChoice, .savePhraseHint:
            true
        }
    }

    /// Stable content-derived identity for rendering a card list without offset-based `@State` drift.
    struct Identified: Identifiable, Equatable, Sendable {
        struct ID: Hashable, Sendable {
            let card: LioCatalogCard
            let occurrence: Int
        }

        let id: ID
        let card: LioCatalogCard
    }

    /// Assigns each card a content-derived identity (disambiguating identical duplicates by occurrence count).
    static func identify(_ cards: [LioCatalogCard]) -> [Identified] {
        var counts: [LioCatalogCard: Int] = [:]
        return cards.map { card in
            let occurrence = counts[card, default: 0]
            counts[card] = occurrence + 1
            return Identified(id: Identified.ID(card: card, occurrence: occurrence), card: card)
        }
    }

    /// Filters a list down to cards that produce visible UI so empty containers are never mounted (REV-3463 P2-4).
    static func renderableCards(_ cards: [LioCatalogCard]) -> [LioCatalogCard] {
        cards.filter(\.isRenderable)
    }

    /// Full-screen `LioShowCardSheet` content for a `save_phrase_hint` card when the traveler taps `Show / 出示`.
    /// Kept separate from `faceContent` so the W1-0 `faceContent == nil` wire contract remains unchanged.
    static func phraseShowCardContent(zh: String, gloss: String) -> LioShowCardContent {
        LioShowCardContent(mainZH: zh, english: [gloss])
    }

    /// The server's rule for a source link (`cards._https`): https to a named host, no user or password, ASCII with no
    /// spaces; labels of letters, digits and inner dashes, the last letters only (no bare IP); an optional port
    /// 1–65535; then nothing or a path.
    static func https(_ link: String) -> URL? {
        guard link.allSatisfy({ $0.isASCII && !$0.isWhitespace }), link.hasPrefix("https://") else { return nil }
        let after = link.dropFirst("https://".count)
        let netloc = after.prefix { !"/?#".contains($0) }
        let rest = after.dropFirst(netloc.count)
        guard rest.isEmpty || rest.hasPrefix("/"), !netloc.contains("@") else { return nil }
        let pieces = netloc.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        if pieces.count == 2 {
            let port = pieces[1]
            guard (1...5).contains(port.count), port.allSatisfy(\.isNumber), let number = Int(port),
                  (1...65535).contains(number) else { return nil }
        }
        let labels = pieces[0].lowercased().split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2,
              labels.allSatisfy({ !$0.isEmpty && $0.first != "-" && $0.last != "-"
                  && $0.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" } }),
              let top = labels.last, top.count >= 2, top.allSatisfy(\.isLetter) else { return nil }
        return URL(string: link)
    }

    /// What the full-screen card says, for the kinds shown to someone else. The traveler's own words stay off it.
    var faceContent: LioShowCardContent? {
        switch self {
        // The gloss and the traveler's words are for the traveler, under the card; the other person reads `zh`.
        case let .ask(zh, _, _): LioShowCardContent(mainZH: zh)
        case let .driver(destination, address, landmark, pickup):
            LioShowCardContent(mainZH: destination, detailsZH: [address, landmark, pickup].compactMap { $0 },
                               presentation: .driver)
        case .source, .steps, .localHelp, .allergyOffer, .pickChoice, .savePhraseHint: nil
        }
    }

    /// `YYYY-MM-DD` as a real day in Beijing time.
    static func day(_ text: String) -> DateComponents? {
        let parts = text.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3, parts[0].count == 4, parts[1].count == 2, parts[2].count == 2,
              let year = Int(parts[0]), (2000...2099).contains(year), let month = Int(parts[1]), let day = Int(parts[2])
        else { return nil }
        let components = DateComponents(year: year, month: month, day: day)
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        guard let date = calendar.date(from: components),
              calendar.dateComponents([.year, .month, .day], from: date) == components else { return nil }
        return components
    }
}

/// #3303: the numbers on a local help card as buttons that start a call, behind `G2CLocalHelpDialEnabled` (off unless
/// the build says YES; off, the card is its sentences only). iOS asks before it dials.
enum LioLocalHelpDial {
    static let infoKey = "G2CLocalHelpDialEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }

    struct Call: Equatable {
        let number: String
        let url: URL
    }

    /// One call a number, in the card's order. Only 3 to 12 ASCII digits are dialled: no pauses, no `*` or `#` codes,
    /// nothing that needs rewriting to become a number.
    static func calls(_ numbers: [String], enabled: Bool) -> [Call] {
        guard enabled else { return [] }
        var seen = Set<String>()
        return numbers.compactMap { number in
            let scalars = number.unicodeScalars
            guard (3...12).contains(scalars.count), scalars.allSatisfy({ ("0"..."9").contains($0) }),
                  seen.insert(number).inserted, let url = URL(string: "tel:" + number) else { return nil }
            return Call(number: number, url: url)
        }
    }
}

/// Request passed to the host when the traveler explicitly confirms saving a `save_phrase_hint` card to `My Cards`.
struct LioSavePhraseRequest: Hashable, Sendable {
    let zh: String
    let gloss: String
    let phraseKind: LioCatalogCard.PhraseKind
}

/// Equatable action wrapper invoked only after the traveler explicitly confirms saving a `save_phrase_hint` card
/// to per-account on-device `My Cards` (never long-term memory).
/// Returns `true` only when the write actually succeeded for the active account.
/// Wrapping the closure avoids SwiftUI `@Entry` closure comparison warnings.
struct LioSavePhraseAction: Equatable {
    private let id: UUID
    private let handler: @MainActor (LioSavePhraseRequest) -> Bool

    init(id: UUID = UUID(), _ handler: @escaping @MainActor (LioSavePhraseRequest) -> Bool) {
        self.id = id
        self.handler = handler
    }

    @MainActor
    func callAsFunction(_ request: LioSavePhraseRequest) -> Bool {
        handler(request)
    }

    /// Returns `nil` when no host handler is installed so the Save button stays hidden.
    /// When installed, gates every invocation on `isSessionValid()` and returns `false` without calling the host if stale.
    static func guarded(
        isSessionValid: @escaping @MainActor () -> Bool,
        handler: LioSavePhraseAction?
    ) -> LioSavePhraseAction? {
        guard let handler else { return nil }
        return LioSavePhraseAction { request in
            guard isSessionValid() else { return false }
            return handler(request)
        }
    }

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.id == rhs.id
    }
}

/// Pure, macOS-testable per-phrase save state for `save_phrase_hint` cards.
/// Never marks a phrase as saved unless the host action explicitly returns `true`;
/// keeps retry enabled after a rejected or failed save and binds state to the exact phrase request.
struct LioSavePhraseState: Equatable, Sendable {
    private(set) var savedRequests: Set<LioSavePhraseRequest> = []
    private(set) var failedRequests: Set<LioSavePhraseRequest> = []

    init() {}

    func isSaved(_ request: LioSavePhraseRequest) -> Bool {
        savedRequests.contains(request)
    }

    func didFail(_ request: LioSavePhraseRequest) -> Bool {
        !isSaved(request) && failedRequests.contains(request)
    }

    /// Invokes `action` only if `request` has not already been saved.
    /// Marks saved strictly when `action` returns `true`; otherwise keeps retry enabled and records failure.
    @MainActor
    @discardableResult
    mutating func confirmSave(
        _ request: LioSavePhraseRequest,
        using action: LioSavePhraseAction?
    ) -> Bool {
        guard !isSaved(request) else { return true }
        guard let action, action(request) else {
            failedRequests.insert(request)
            return false
        }
        failedRequests.remove(request)
        savedRequests.insert(request)
        return true
    }
}

/// Pure, macOS-testable presentation model for a `pick_choice` card.
/// Resolves place names from `LioPlaceCatalog` without inventing missing names, prices, addresses, or verification flags.
struct LioPickChoicePresentation: Equatable, Sendable {
    struct PlaceDisplay: Equatable, Sendable {
        let id: String
        let title: String
        let subtitle: String?
        let isResolved: Bool
    }

    struct Badge: Equatable, Sendable {
        let status: LioCatalogCard.VerifiedStatus
        let label: String
        let symbol: String
        let isVerified: Bool
        let needsReview: Bool
    }

    let primary: PlaceDisplay
    let reasons: [String]
    let tradeoff: String
    let alternative: PlaceDisplay?
    let altWhen: String?
    let badge: Badge

    init(
        primaryID: String,
        primaryReasonKeys: [String],
        tradeoff: String,
        altID: String?,
        altWhen: String?,
        verifiedStatus: LioCatalogCard.VerifiedStatus,
        language: LioLanguage,
        catalog: LioPlaceCatalog = .current
    ) {
        self.primary = Self.resolve(id: primaryID, language: language, catalog: catalog)
        self.reasons = primaryReasonKeys.map { LioCatalogCardCopy.reasonLabel($0, language) }
        self.tradeoff = tradeoff
        self.alternative = altID.map { Self.resolve(id: $0, language: language, catalog: catalog) }
        self.altWhen = altID == nil ? nil : altWhen
        self.badge = Self.badge(for: verifiedStatus, language: language)
    }

    private static func resolve(id: String, language: LioLanguage, catalog: LioPlaceCatalog) -> PlaceDisplay {
        if let place = catalog.entry(id: id)?.place {
            return PlaceDisplay(
                id: id,
                title: place.name(language),
                subtitle: place.secondaryName(language),
                isResolved: true
            )
        }
        return PlaceDisplay(
            id: id,
            title: language.text("Recommended place", "推荐地点"),
            subtitle: language.text("Place details unavailable in this version", "当前版本暂无此地点详情"),
            isResolved: false
        )
    }

    /// Strict three-state verification badge: only `.verified` is ever marked verified.
    static func badge(for status: LioCatalogCard.VerifiedStatus, language: LioLanguage) -> Badge {
        switch status {
        case .verified:
            Badge(
                status: .verified,
                label: language.text("Verified", "已核对"),
                symbol: "checkmark.seal.fill",
                isVerified: true,
                needsReview: false
            )
        case .stale:
            Badge(
                status: .stale,
                label: language.text("Due for recheck", "需复核"),
                symbol: "exclamationmark.triangle",
                isVerified: false,
                needsReview: true
            )
        case .unknown:
            Badge(
                status: .unknown,
                label: language.text("Unverified", "未核对"),
                symbol: "questionmark.circle",
                isVerified: false,
                needsReview: false
            )
        }
    }
}

/// The words the catalogue cards add around the server's text.
enum LioCatalogCardCopy {
    static func call(_ number: String, _ language: LioLanguage) -> String {
        language.text("Call \(number)", "拨打 \(number)")
    }
    /// The language a server sentence is written in, for VoiceOver (#3303): Chinese when it has any Han character
    /// (an English sentence about a number has none), English otherwise. It does not follow the app's language.
    static func spokenLocale(of sentence: String) -> Locale {
        let han = sentence.unicodeScalars.contains { $0.properties.isUnifiedIdeograph }
        return Locale(identifier: han ? "zh-Hans" : "en")
    }

    static func askTitle(_ language: LioLanguage) -> String { language.text("Ask someone nearby", "问问身边的人") }
    static func showFull(_ language: LioLanguage) -> String { language.text("Show full screen", "全屏出示") }
    static func yourWords(_ language: LioLanguage) -> String { language.text("What you asked", "你问的是") }
    static func driverTitle(_ language: LioLanguage) -> String { language.text("Show the driver", "给司机看") }
    static func stepsTitle(_ language: LioLanguage) -> String { language.text("How to get there", "怎么去") }
    static func sourceKicker(_ language: LioLanguage) -> String { language.text("Official source", "官方来源") }
    static func localHelpTitle(_ language: LioLanguage) -> String { language.text("Local help", "当地求助") }
    static func pickChoiceTitle(_ language: LioLanguage) -> String { language.text("Top pick", "首选推荐") }
    static func pickTradeoffTitle(_ language: LioLanguage) -> String { language.text("Keep in mind", "短板提示") }
    static func pickAltTitle(_ language: LioLanguage) -> String { language.text("Alternative", "备选") }
    static func phraseTitle(_ kind: LioCatalogCard.PhraseKind, _ language: LioLanguage) -> String {
        switch kind {
        case .customPhrase: language.text("Useful phrase", "常用短句")
        case .inquiry: language.text("Question to ask", "询问短句")
        }
    }
    static func showAction(_ language: LioLanguage) -> String { language.text("Show", "出示") }
    static func saveToMyCards(_ language: LioLanguage) -> String { language.text("Save to My Cards", "存到我的卡片") }
    static func savedToMyCards(_ language: LioLanguage) -> String { language.text("Saved to My Cards", "已存到我的卡片") }
    static func savePhraseFailedNotice(_ language: LioLanguage) -> String {
        language.text(
            "Not saved to My Cards. Please try again.",
            "未能存到「我的卡片」，请重试。"
        )
    }
    static func savePhraseConfirmTitle(_ language: LioLanguage) -> String { language.text("Save to My Cards?", "存到「我的卡片」？") }
    static func savePhraseConfirmMessage(_ language: LioLanguage) -> String {
        language.text(
            "Saves this phrase on this device only. It will not be added to Lio’s memory.",
            "仅保存在本机「我的卡片」，不会写入 Lio 的长期记忆。"
        )
    }
    static func savePhraseConfirmAction(_ language: LioLanguage) -> String { language.text("Save", "确认保存") }
    static func cancel(_ language: LioLanguage) -> String { language.text("Cancel", "取消") }

    /// Formats a `pick_choice` reason key without inventing claims.
    /// Known structured keys get concise bilingual labels; other snake_case keys are humanized in English only.
    static func reasonLabel(_ key: String, _ language: LioLanguage) -> String {
        switch key {
        case "english_front_desk":
            return language.text("English front desk", "英语前台")
        case "english_menu":
            return language.text("English menu", "英文菜单")
        case "step_free_entry":
            return language.text("Step-free entry", "无障碍入口")
        case "near_metro":
            return language.text("Near metro", "近地铁")
        default:
            guard language == .english,
                  !key.contains(" "),
                  key.unicodeScalars.allSatisfy({ $0.isASCII && ($0.value == 0x5F || (0x61...0x7A).contains($0.value) || (0x30...0x39).contains($0.value)) })
            else { return key }
            let spaced = key.split(separator: "_").joined(separator: " ")
            guard let first = spaced.first else { return key }
            return String(first).uppercased() + spaced.dropFirst()
        }
    }

    /// How long a check of an official source stays fresh: the entry rules' own review period (`review_every_days`,
    /// `arrival_rules.v1.json`). A card kept in the history is read again long after the answer was written, so the
    /// card itself says when its check has run out (#2838, box 2).
    static let reviewDays = 30

    /// True once `reviewDays` days have passed since the check, counted on the Beijing calendar (the day the
    /// server wrote). A date the card cannot read is never "past review": the card is not drawn at all then.
    static func isPastReview(_ observedAt: String, now: Date = .now) -> Bool {
        guard let day = LioCatalogCard.day(observedAt) else { return false }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        guard let checked = calendar.date(from: day),
              let due = calendar.date(byAdding: .day, value: reviewDays, to: checked) else { return false }
        return calendar.startOfDay(for: now) >= due
    }

    static func pastReview(_ language: LioLanguage) -> String {
        language.text("This check is \(reviewDays) days old or more. Please confirm on the official page.",
                      "核对已满 \(reviewDays) 天，请以官方页面为准再确认。")
    }

    /// "Checked on 1 Dec" / "核对于 12月1日"; the year only when it is not this one.
    static func checked(_ observedAt: String, language: LioLanguage, now: Date = .now) -> String {
        let day = dayText(observedAt, language: language, now: now)
        return language.text("Checked on \(day)", "核对于 \(day)")
    }

    /// Who published it, and when.
    static func published(by publisher: String, on date: String, language: LioLanguage, now: Date = .now) -> String {
        let day = dayText(date, language: language, now: now)
        return language.text("\(publisher) · published \(day)", "\(publisher) · \(day)发布")
    }

    private static func dayText(_ text: String, language: LioLanguage, now: Date) -> String {
        guard let day = LioCatalogCard.day(text), let year = day.year, let month = day.month, let date = day.day
        else { return text }
        let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        let thisYear = calendar.component(.year, from: now) == year
        let english = "\(date) \(months[month - 1])" + (thisYear ? "" : " \(year)")
        let chinese = (thisYear ? "" : "\(year)年") + "\(month)月\(date)日"
        return language.text(english, chinese)
    }
}

#if os(iOS)
import SwiftUI

extension EnvironmentValues {
    /// Host action invoked only after the traveler explicitly confirms saving a `save_phrase_hint` card
    /// to per-account on-device `My Cards` (never long-term memory).
    /// Must return `true` only when the write actually succeeded for the active account.
    @Entry var lioSavePhraseToMyCards: LioSavePhraseAction? = nil
}

/// The catalogue cards under an answer (#2836): one native view per kind, in the order they came. Identifiers are
/// `lio.catalog-card.<kind>`.
struct LioCatalogCards: View {
    let cards: [LioCatalogCard]
    let language: LioLanguage
    var placeCatalog: LioPlaceCatalog = .current
    var onSavePhrase: LioSavePhraseAction? = nil

    var body: some View {
        let visible = LioCatalogCard.identify(LioCatalogCard.renderableCards(cards))
        if !visible.isEmpty {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                ForEach(visible) { item in
                    LioCatalogCardView(
                        card: item.card,
                        language: language,
                        placeCatalog: placeCatalog,
                        onSavePhrase: onSavePhrase
                    )
                }
            }
        }
    }
}

struct LioCatalogCardView: View {
    let card: LioCatalogCard
    let language: LioLanguage
    /// The day the card is read on; a test or snapshot fixes it, the app leaves it at now.
    var now: Date = .now
    @State private var showsFull = false
    @State private var showsAllergy = false
    @State private var confirmsSavePhrase = false
    @State private var savePhraseState = LioSavePhraseState()

    var body: some View {
        content
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("lio.catalog-card.\(card.kind.rawValue)")
            .fullScreenCover(isPresented: $showsFull) {
                if let sheetContent = showSheetContent {
                    LioShowCardSheet(language: language, content: sheetContent, title: faceTitle,
                                     identifierPrefix: "lio.catalog-card.\(card.kind.rawValue).sheet")
                }
            }
            .sheet(isPresented: $showsAllergy) {
                if case let .allergyOffer(items) = card {
                    NavigationStack { LioAllergyOfferSheet(language: language, offered: items) }
                }
            }
            .confirmationDialog(
                LioCatalogCardCopy.savePhraseConfirmTitle(language),
                isPresented: $confirmsSavePhrase,
                titleVisibility: .visible
            ) {
                if case let .savePhraseHint(zh, gloss, phraseKind) = card, let onSavePhrase {
                    Button(LioCatalogCardCopy.savePhraseConfirmAction(language)) {
                        let request = LioSavePhraseRequest(zh: zh, gloss: gloss, phraseKind: phraseKind)
                        savePhraseState.confirmSave(request, using: onSavePhrase)
                    }
                    .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.confirm-save")
                }
                Button(LioCatalogCardCopy.cancel(language), role: .cancel) {}
            } message: {
                Text(LioCatalogCardCopy.savePhraseConfirmMessage(language))
            }
    }

    private var showSheetContent: LioShowCardContent? {
        if case let .savePhraseHint(zh, gloss, _) = card {
            return LioCatalogCard.phraseShowCardContent(zh: zh, gloss: gloss)
        }
        return card.faceContent
    }

    private var faceTitle: String {
        switch card {
        case .driver:
            LioCatalogCardCopy.driverTitle(language)
        case let .savePhraseHint(_, _, phraseKind):
            LioCatalogCardCopy.phraseTitle(phraseKind, language)
        default:
            LioCatalogCardCopy.askTitle(language)
        }
    }

    /// Whether a local help card offers its numbers as call buttons; tests draw both ways.
    var dials = LioLocalHelpDial.enabledInBuild
    var placeCatalog: LioPlaceCatalog = .current
    var onSavePhrase: LioSavePhraseAction? = nil

    @ViewBuilder private var content: some View {
        switch card {
        case let .ask(zh, gloss, original):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                kicker(LioCatalogCardCopy.askTitle(language), symbol: "person.2")
                Text(zh).lioTypeface(.showCardAddr, text: zh).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                    .accessibilityIdentifier("lio.catalog-card.ask.zh")
                Text(gloss).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if let original {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(LioCatalogCardCopy.yourWords(language)).font(.caption.weight(.semibold))
                        // Plain text, never Markdown: these are the traveler's own words.
                        Text(verbatim: original).font(.footnote)
                    }
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(LioTheme.Spacing.sm)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("lio.catalog-card.ask.original")
                }
                fullButton
            }
        case let .driver(destination, address, landmark, pickup):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                kicker(LioCatalogCardCopy.driverTitle(language), symbol: "car")
                Text(destination).lioTypeface(.showCardZH, text: destination).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                if let address {
                    Text(address).lioTypeface(.showCardAddr, text: address).foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                }
                ForEach([landmark, pickup].compactMap { $0 }, id: \.self) { line in
                    Text(line).font(.headline).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                fullButton
            }
            .environment(\.locale, Locale(identifier: "zh-Hans"))
        case let .source(title, url, observedAt, publisher, publishedOn):
            Link(destination: url) {
                HStack(alignment: .center, spacing: LioTheme.Spacing.sm) {
                    Image(systemName: "checkmark.seal").font(.title3).foregroundStyle(LioTheme.porcelain)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(LioCatalogCardCopy.sourceKicker(language)).font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(title).font(.headline).foregroundStyle(LioTheme.porcelain)
                        Text(LioCatalogCardCopy.published(by: publisher, on: publishedOn, language: language, now: now))
                            .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        Text(LioCatalogCardCopy.checked(observedAt, language: language, now: now)).font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                        if LioCatalogCardCopy.isPastReview(observedAt, now: now) {
                            Text(LioCatalogCardCopy.pastReview(language)).font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityIdentifier("lio.catalog-card.source.past-review")
                        }
                    }
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: LioTheme.Spacing.xs)
                    Image(systemName: "arrow.up.right").font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary).accessibilityHidden(true)
                }
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .lioExternalLink()
            .accessibilityIdentifier("lio.catalog-card.source.open")
        case let .localHelp(channels, numbers):
            // The reviewed sentences as the server wrote them. The only action is calling one of the card's own
            // numbers, and only in a build with that switch on.
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                kicker(LioCatalogCardCopy.localHelpTitle(language), symbol: "phone")
                ForEach(Array(channels.enumerated()), id: \.offset) { _, line in
                    Text(verbatim: line).font(.body).foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .environment(\.locale, LioCatalogCardCopy.spokenLocale(of: line))
                }
                ForEach(LioLocalHelpDial.calls(numbers, enabled: dials), id: \.number) { call in
                    Link(destination: call.url) {
                        Label(LioCatalogCardCopy.call(call.number, language), systemImage: "phone.fill")
                            .font(.body.weight(.semibold))
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .tint(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.catalog-card.local_help.call.\(call.number)")
                }
            }
        case .allergyOffer:
            // The title and the button are the app's own words; the card carries only the keys.
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                Text(LioAllergyOfferCopy.title(language)).font(.headline).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.catalog-card.allergy_offer.title")
                Button { showsAllergy = true } label: {
                    Text(LioAllergyOfferCopy.button(language)).font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.bordered)
                .tint(LioTheme.vermilion)
                .accessibilityIdentifier("lio.catalog-card.allergy_offer.open")
            }
        case let .pickChoice(primaryID, primaryReasonKeys, tradeoff, altID, altWhen, verifiedStatus):
            let model = LioPickChoicePresentation(
                primaryID: primaryID,
                primaryReasonKeys: primaryReasonKeys,
                tradeoff: tradeoff,
                altID: altID,
                altWhen: altWhen,
                verifiedStatus: verifiedStatus,
                language: language,
                catalog: placeCatalog
            )
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                    kicker(LioCatalogCardCopy.pickChoiceTitle(language), symbol: "star.circle")
                    Spacer(minLength: LioTheme.Spacing.xs)
                    verificationBadge(model.badge)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: model.primary.title)
                        .font(LioTheme.display(.title3).weight(.bold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("lio.catalog-card.pick_choice.primary")
                    if let subtitle = model.primary.subtitle {
                        Text(verbatim: subtitle)
                            .font(.subheadline)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    ForEach(Array(model.reasons.enumerated()), id: \.offset) { _, reason in
                        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                            Image(systemName: "circle.fill")
                                .font(.system(size: 5))
                                .foregroundStyle(LioTheme.vermilion)
                                .accessibilityHidden(true)
                            Text(verbatim: reason)
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                .accessibilityIdentifier("lio.catalog-card.pick_choice.reasons")
                HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                    Text(LioCatalogCardCopy.pickTradeoffTitle(language))
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    Text(verbatim: model.tradeoff)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("lio.catalog-card.pick_choice.tradeoff")
                if let alt = model.alternative {
                    Divider()
                    VStack(alignment: .leading, spacing: 2) {
                        Text(LioCatalogCardCopy.pickAltTitle(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(verbatim: alt.title)
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                        if let subtitle = alt.subtitle {
                            Text(verbatim: subtitle)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if let altWhen = model.altWhen {
                            Text(verbatim: altWhen)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.inkSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("lio.catalog-card.pick_choice.alt")
                }
            }
        case let .savePhraseHint(zh, gloss, phraseKind):
            let request = LioSavePhraseRequest(zh: zh, gloss: gloss, phraseKind: phraseKind)
            let isSaved = savePhraseState.isSaved(request)
            let didFail = savePhraseState.didFail(request)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                kicker(LioCatalogCardCopy.phraseTitle(phraseKind, language),
                       symbol: phraseKind == .inquiry ? "questionmark.bubble" : "text.bubble")
                Text(verbatim: zh)
                    .lioTypeface(.showCardAddr, text: zh)
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .environment(\.locale, Locale(identifier: "zh-Hans"))
                    .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.zh")
                Text(verbatim: gloss)
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.gloss")
                HStack(spacing: LioTheme.Spacing.xs) {
                    Button { showsFull = true } label: {
                        Label(LioCatalogCardCopy.showAction(language), systemImage: "arrow.up.left.and.arrow.down.right")
                            .font(.subheadline.weight(.semibold))
                            .frame(minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .tint(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.show")

                    if onSavePhrase != nil {
                        Button { confirmsSavePhrase = true } label: {
                            Label(
                                isSaved
                                    ? LioCatalogCardCopy.savedToMyCards(language)
                                    : LioCatalogCardCopy.saveToMyCards(language),
                                systemImage: isSaved ? "checkmark" : "square.and.arrow.down"
                            )
                            .font(.subheadline.weight(.semibold))
                            .frame(minHeight: 44)
                        }
                        .buttonStyle(.bordered)
                        .tint(isSaved ? LioTheme.jade : LioTheme.ink)
                        .disabled(isSaved)
                        .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.save")
                    }
                }
                if didFail && onSavePhrase != nil {
                    Text(LioCatalogCardCopy.savePhraseFailedNotice(language))
                        .font(.footnote.weight(.medium))
                        .foregroundStyle(LioTheme.vermilion)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.catalog-card.save_phrase_hint.save-failed")
                }
            }
        case let .steps(steps, destination):
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                kicker(LioCatalogCardCopy.stepsTitle(language), symbol: "figure.walk")
                if let destination {
                    Text(destination).font(LioTheme.display(.title3).weight(.bold)).foregroundStyle(LioTheme.ink)
                        .accessibilityAddTraits(.isHeader)
                }
                ForEach(Array(steps.enumerated()), id: \.offset) { index, step in
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.sm) {
                        Text("\(index + 1)").font(.subheadline.weight(.bold).monospacedDigit())
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(minWidth: 20, alignment: .trailing)
                        Text(verbatim: step).font(.body).foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }

    private func verificationBadge(_ badge: LioPickChoicePresentation.Badge) -> some View {
        let tint: Color = switch badge.status {
        case .verified: LioTheme.jade
        case .stale: LioTheme.gold
        case .unknown: LioTheme.inkSecondary
        }
        return Label(badge.label, systemImage: badge.symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, 4)
            .background(LioTheme.surfaceSunken, in: Capsule())
            .accessibilityIdentifier("lio.catalog-card.pick_choice.status.\(badge.status.rawValue)")
    }

    private func kicker(_ text: String, symbol: String) -> some View {
        Label(text, systemImage: symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(LioTheme.inkSecondary)
    }

    private var fullButton: some View {
        Button { showsFull = true } label: {
            Label(LioCatalogCardCopy.showFull(language), systemImage: "arrow.up.left.and.arrow.down.right")
                .font(.subheadline.weight(.semibold))
                .frame(minHeight: 44)
        }
        .buttonStyle(.bordered)
        .tint(LioTheme.vermilion)
        .accessibilityIdentifier("lio.catalog-card.\(card.kind.rawValue).full")
    }
}
#endif
