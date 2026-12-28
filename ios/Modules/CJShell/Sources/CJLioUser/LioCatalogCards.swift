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
    /// Neutral shopping verification card (W2-1, `cards.1` additive). Strictly no `url`, `is_fake`, `is_scam`,
    /// or `authenticity` fields; rejects absolute fraud/authenticity claims.
    case shopAssist(
        itemLabel: String,
        priceVerdictScope: PriceVerdictScope,
        specChecks: [SpecCheck],
        barcode: String?,
        quotedPriceCNY: String?,
        searchKeywordsZH: [String]?,
        inquiryZH: String?
    )

    /// Verification status of a `pick_choice` place recommendation (`cards.VERIFIED_STATUSES`).
    enum VerifiedStatus: String, Sendable {
        case verified, stale, unknown
    }

    /// Classification of a `save_phrase_hint` card (`cards.PHRASE_KINDS`).
    enum PhraseKind: String, Sendable {
        case customPhrase = "custom_phrase"
        case inquiry
    }

    /// Price comparison scope of a `shop_assist` card (`cards.PRICE_VERDICT_SCOPES`).
    enum PriceVerdictScope: String, Sendable {
        case localOnly = "local_only"
        case sampleCompared = "sample_compared"
        case unverified
    }

    /// Specification check key of a `shop_assist` card (`cards.SPEC_CHECK_KEYS`).
    enum SpecCheckKey: String, Sendable {
        case brand, model, variant, qty, warranty
    }

    /// Specification check outcome of a `shop_assist` card (`cards.SPEC_CHECK_STATUSES`).
    enum SpecCheckStatus: String, Sendable {
        case match, mismatch, unknown
    }

    /// One `<key>:<status>` specification check entry in a `shop_assist` card.
    struct SpecCheck: Hashable, Sendable {
        let key: SpecCheckKey
        let status: SpecCheckStatus
    }

    enum ShopAssistField: String, CaseIterable, Sendable {
        case item_label
        case price_verdict_scope
        case spec_checks
        case barcode
        case quoted_price_cny
        case search_keywords_zh
        case inquiry_zh
    }

    /// The catalogue's kinds, in the wire's own words.
    enum Kind: String, CaseIterable, Sendable {
        case ask, driver, source, steps
        case localHelp = "local_help"
        case allergyOffer = "allergy_offer"
        case pickChoice = "pick_choice"
        case savePhraseHint = "save_phrase_hint"
        case shopAssist = "shop_assist"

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
            case .shopAssist: Set(["kind"] + ShopAssistField.allCases.map(\.rawValue))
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
        case .shopAssist: .shopAssist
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
        case .shopAssist:
            guard let rawLabel = object[ShopAssistField.item_label.rawValue] as? String,
                  let itemLabel = Self.singleLine(rawLabel, maxChars: 80),
                  !Self.hasForbiddenShopClaim(itemLabel),
                  let rawScope = object[ShopAssistField.price_verdict_scope.rawValue] as? String,
                  let priceVerdictScope = PriceVerdictScope(rawValue: rawScope),
                  let rawChecks = object[ShopAssistField.spec_checks.rawValue] as? [Any],
                  (1...5).contains(rawChecks.count)
            else { return nil }
            var specChecks: [SpecCheck] = []
            var seenSpecKeys = Set<SpecCheckKey>()
            for entry in rawChecks {
                guard let text = entry as? String,
                      Self.singleLine(text, maxChars: 80) != nil else { return nil }
                let parts = text.split(separator: ":", omittingEmptySubsequences: false)
                guard parts.count == 2,
                      let key = SpecCheckKey(rawValue: String(parts[0])),
                      let status = SpecCheckStatus(rawValue: String(parts[1])),
                      seenSpecKeys.insert(key).inserted
                else { return nil }
                specChecks.append(SpecCheck(key: key, status: status))
            }
            let barcode: String?
            if let value = object[ShopAssistField.barcode.rawValue], !(value is NSNull) {
                guard let rawBarcode = value as? String,
                      Self.singleLine(rawBarcode, maxChars: 32) != nil,
                      Self.isASCIIAlnum(rawBarcode)
                else { return nil }
                barcode = rawBarcode
            } else {
                barcode = nil
            }
            let quotedPriceCNY: String?
            if let value = object[ShopAssistField.quoted_price_cny.rawValue], !(value is NSNull) {
                guard let rawPrice = value as? String,
                      Self.singleLine(rawPrice, maxChars: 16) != nil,
                      Self.isQuotedPriceCNY(rawPrice)
                else { return nil }
                quotedPriceCNY = rawPrice
            } else {
                quotedPriceCNY = nil
            }
            let searchKeywordsZH: [String]?
            if let value = object[ShopAssistField.search_keywords_zh.rawValue], !(value is NSNull) {
                guard let rawKeywords = value as? [Any], (1...4).contains(rawKeywords.count) else { return nil }
                var keywords: [String] = []
                var seenKeywords = Set<[UInt32]>()
                for item in rawKeywords {
                    guard let rawKeyword = item as? String,
                          let clean = Self.singleLine(rawKeyword, maxChars: 40),
                          seenKeywords.insert(clean.unicodeScalars.map(\.value)).inserted,
                          !Self.hasForbiddenShopClaim(clean)
                    else { return nil }
                    keywords.append(clean)
                }
                searchKeywordsZH = keywords
            } else {
                searchKeywordsZH = nil
            }
            let inquiryZH: String?
            if let value = object[ShopAssistField.inquiry_zh.rawValue], !(value is NSNull) {
                guard let rawInquiry = value as? String,
                      let clean = Self.singleLine(rawInquiry, maxChars: 120),
                      !Self.hasForbiddenShopClaim(clean)
                else { return nil }
                inquiryZH = clean
            } else {
                inquiryZH = nil
            }
            self = .shopAssist(
                itemLabel: itemLabel,
                priceVerdictScope: priceVerdictScope,
                specChecks: specChecks,
                barcode: barcode,
                quotedPriceCNY: quotedPriceCNY,
                searchKeywordsZH: searchKeywordsZH,
                inquiryZH: inquiryZH
            )
        }
    }

    /// Matches `cards._ascii_alnum` and the schema's `^[A-Za-z0-9]{1,32}$` rule.
    static func isASCIIAlnum(_ value: String) -> Bool {
        let scalars = value.unicodeScalars
        guard !scalars.isEmpty, scalars.count <= 32 else { return false }
        return scalars.allSatisfy {
            (0x30...0x39).contains($0.value) || (0x41...0x5A).contains($0.value) || (0x61...0x7A).contains($0.value)
        }
    }

    /// Matches `cards._price_cny` and the schema's `^(0|[1-9][0-9]{0,12})(\.[0-9]{1,2})?$` rule.
    static func isQuotedPriceCNY(_ value: String) -> Bool {
        let scalars = value.unicodeScalars
        guard !scalars.isEmpty, scalars.count <= 16 else { return false }
        let parts = value.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 1 || parts.count == 2 else { return false }
        let whole = Array(parts[0].unicodeScalars)
        guard !whole.isEmpty, whole.count <= 13,
              whole.allSatisfy({ (0x30...0x39).contains($0.value) }),
              whole.count == 1 || whole[0].value != 0x30
        else { return false }
        if parts.count == 2 {
            let frac = Array(parts[1].unicodeScalars)
            guard (1...2).contains(frac.count),
                  frac.allSatisfy({ (0x30...0x39).contains($0.value) })
            else { return false }
        }
        return true
    }

    /// Matches `cards._has_forbidden_shop_claim` and `cards._FORBIDDEN_SHOP_CLAIMS` scalar-for-scalar.
    static func hasForbiddenShopClaim(_ text: String) -> Bool {
        let normalized = text.precomposedStringWithCompatibilityMapping
        let stripped = String(String.UnicodeScalarView(
            normalized.unicodeScalars.filter { !emojiParts.contains($0.value) }
        )).lowercased()
        let strippedScalars = stripped.unicodeScalars.map(\.value)
        if matchesForbiddenPhrase(strippedScalars) {
            return true
        }
        let replaced = String(String.UnicodeScalarView(
            normalized.unicodeScalars.map { scalar -> Unicode.Scalar in
                (emojiParts.contains(scalar.value) || scalar.value == 0x5F) ? " " : scalar
            }
        ))
        let spaced = replaced.split(whereSeparator: \.isWhitespace).joined(separator: " ").lowercased()
        guard spaced != stripped else { return false }
        return matchesForbiddenPhrase(spaced.unicodeScalars.map(\.value))
    }

    private static let emojiParts: Set<UInt32> = [0x200D, 0xFE0E, 0xFE0F]

    private static let forbiddenShopClaims: [(isASCII: Bool, scalars: [UInt32])] = [
        "假货", "赝品", "高仿", "山寨", "诈骗", "骗局", "骗子", "黑店", "欺诈", "坑人", "宰客",
        "正品保证", "保证正品", "一定是正品", "绝对正品", "肯定是真", "一定是真", "绝对真品",
        "鉴定为真", "鉴定为假", "真伪鉴定", "保真", "假一赔",
        "fake", "fakes", "counterfeit", "knockoff", "knock-off", "knock off", "replica", "scam", "scams", "scammer",
        "fraud", "fraudulent", "rip-off", "rip off", "ripoff", "cheat", "cheated", "swindle", "forgery", "forged",
        "authentic guaranteed", "guaranteed authentic", "guaranteed genuine", "guaranteed real",
        "100% authentic", "100% genuine", "100% real",
        "definitely authentic", "definitely genuine", "definitely real",
        "verified authentic", "verified real",
        "certified authentic", "certified real",
        "proven fake", "is fake", "is a fake", "is scam", "is a scam",
    ].map { phrase in
        (phrase.allSatisfy(\.isASCII), phrase.unicodeScalars.map(\.value))
    }

    private static func isShopTokenScalar(_ value: UInt32) -> Bool {
        (0x61...0x7A).contains(value) || (0x30...0x39).contains(value)
    }

    private static func matchesForbiddenPhrase(_ text: [UInt32]) -> Bool {
        let total = text.count
        for claim in forbiddenShopClaims {
            let needle = claim.scalars
            let length = needle.count
            guard length > 0, length <= total else { continue }
            var index = 0
            while index <= total - length {
                var matched = true
                for offset in 0..<length where text[index + offset] != needle[offset] {
                    matched = false
                    break
                }
                if matched {
                    if !claim.isASCII { return true }
                    let beforeOK = index == 0 || !isShopTokenScalar(text[index - 1])
                    let afterIndex = index + length
                    let afterOK = afterIndex >= total || !isShopTokenScalar(text[afterIndex])
                    if beforeOK && afterOK { return true }
                }
                index += 1
            }
        }
        return false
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
        case .ask, .driver, .source, .steps, .localHelp, .allergyOffer, .pickChoice, .savePhraseHint, .shopAssist:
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

    /// Full-screen `LioShowCardSheet` content for a `shop_assist` card when the traveler taps `Show inquiry / 出示询价`.
    /// Pure Chinese inquiry text only; kept separate from `faceContent` so `faceContent == nil` remains unchanged.
    static func shopAssistShowCardContent(inquiryZH: String) -> LioShowCardContent {
        LioShowCardContent(mainZH: inquiryZH)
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
        case .source, .steps, .localHelp, .allergyOffer, .pickChoice, .savePhraseHint, .shopAssist: nil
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
        id: UUID = UUID(),
        isSessionValid: @escaping @MainActor () -> Bool,
        handler: LioSavePhraseAction?
    ) -> LioSavePhraseAction? {
        guard let handler else { return nil }
        return LioSavePhraseAction(id: id) { request in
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
            title: LioShowCardI18n.text(language, en: "Recommended place", zh: "推荐地点", fr: "Lieu recommandé", ja: "おすすめスポット", ru: "Рекомендуемое место", es: "Lugar recomendado", ko: "추천 장소", de: "Empfohlener Ort"),
            subtitle: LioShowCardI18n.text(
                language,
                en: "Place details unavailable in this version",
                zh: "当前版本暂无此地点详情",
                fr: "Détails indisponibles dans cette version",
                ja: "このバージョンでは詳細を利用できません",
                ru: "Подробности недоступны в этой версии",
                es: "Detalles no disponibles en esta versión",
                ko: "이 버전에서는 상세 정보를 볼 수 없어요",
                de: "Ortsdetails in dieser Version nicht verfügbar"
            ),
            isResolved: false
        )
    }

    /// Strict three-state verification badge: only `.verified` is ever marked verified.
    static func badge(for status: LioCatalogCard.VerifiedStatus, language: LioLanguage) -> Badge {
        switch status {
        case .verified:
            Badge(
                status: .verified,
                label: LioShowCardI18n.text(language, en: "Verified", zh: "已核对", fr: "Vérifié", ja: "確認済み", ru: "Проверено", es: "Verificado", ko: "확인됨", de: "Geprüft"),
                symbol: "checkmark.seal.fill",
                isVerified: true,
                needsReview: false
            )
        case .stale:
            Badge(
                status: .stale,
                label: LioShowCardI18n.text(language, en: "Due for recheck", zh: "需复核", fr: "À revérifier", ja: "再確認が必要", ru: "Нужна перепроверка", es: "Por revisar", ko: "재확인 필요", de: "Erneut prüfen"),
                symbol: "exclamationmark.triangle",
                isVerified: false,
                needsReview: true
            )
        case .unknown:
            Badge(
                status: .unknown,
                label: LioShowCardI18n.text(language, en: "Unverified", zh: "未核对", fr: "Non vérifié", ja: "未確認", ru: "Не проверено", es: "Sin verificar", ko: "미확인", de: "Ungeprüft"),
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
        LioShowCardI18n.text(
            language,
            en: "Call \(number)",
            zh: "拨打 \(number)",
            fr: "Appeler \(number)",
            ja: "\(number) に発信",
            ru: "Позвонить \(number)",
            es: "Llamar al \(number)",
            ko: "\(number) 전화 걸기",
            de: "\(number) anrufen"
        )
    }

    /// Multi-script language detection for VoiceOver (#3303).
    /// Precomposes NFC so decomposed French/Spanish/German diacritics and Hangul Jamo are recognized accurately.
    /// Priority: Kana (`ja-JP`) → Hangul (`ko-KR`) → Cyrillic (`ru-RU`) → Han (`zh-Hans`) →
    /// Spanish/German/French diacritics (`es-ES` / `de-DE` / `fr-FR`) → Latin fallback (follows `fallback` for `fr`/`es`/`de`, else `en`) →
    /// digits/symbols-only (`en` when fallback is `.english`, otherwise the fallback language's locale).
    /// Han keeps `zh-Hans` to match the existing `LioCatalogCardsTests` contract and `LioLanguage.chinese.rawValue`.
    static func spokenLocale(of sentence: String, fallback: LioLanguage = .english) -> Locale {
        let normalized = sentence.precomposedStringWithCanonicalMapping
        let scalars = normalized.unicodeScalars

        let hasKana = scalars.contains { s in
            let v = s.value
            return (0x3040...0x309F).contains(v)
                || (0x30A0...0x30FF).contains(v)
                || (0x31F0...0x31FF).contains(v)
                || (0xFF66...0xFF9F).contains(v)
        }
        if hasKana { return Locale(identifier: "ja-JP") }

        let hasHangul = scalars.contains { s in
            let v = s.value
            return (0xAC00...0xD7AF).contains(v)
                || (0x1100...0x11FF).contains(v)
                || (0x3130...0x318F).contains(v)
                || (0xA960...0xA97F).contains(v)
                || (0xD7B0...0xD7FF).contains(v)
                || (0xFFA0...0xFFDC).contains(v)
        }
        if hasHangul { return Locale(identifier: "ko-KR") }

        let hasCyrillic = scalars.contains { s in
            let v = s.value
            return (0x0400...0x052F).contains(v)
                || (0x2DE0...0x2DFF).contains(v)
                || (0xA640...0xA69F).contains(v)
        }
        if hasCyrillic { return Locale(identifier: "ru-RU") }

        let hasHan = scalars.contains { $0.properties.isUnifiedIdeograph }
        if hasHan { return Locale(identifier: "zh-Hans") }

        let spanishUnique: Set<Unicode.Scalar> = ["ñ", "Ñ", "¿", "¡"]
        if scalars.contains(where: spanishUnique.contains) { return Locale(identifier: "es-ES") }

        let germanUnique: Set<Unicode.Scalar> = ["ß", "ẞ", "ä", "Ä", "ö", "Ö"]
        if scalars.contains(where: germanUnique.contains) { return Locale(identifier: "de-DE") }

        let frenchUnique: Set<Unicode.Scalar> = [
            "œ", "Œ", "ç", "Ç", "à", "À", "â", "Â", "æ", "Æ",
            "è", "È", "ê", "Ê", "ë", "Ë", "î", "Î", "ï", "Ï",
            "ô", "Ô", "ù", "Ù", "û", "Û", "ÿ", "Ÿ",
        ]
        if scalars.contains(where: frenchUnique.contains) { return Locale(identifier: "fr-FR") }

        let sharedAcuteSpanish: Set<Unicode.Scalar> = ["á", "Á", "í", "Í", "ó", "Ó", "ú", "Ú"]
        let sharedFrenchHints: Set<Unicode.Scalar> = ["é", "É", "«", "»"]
        let hasSharedSpanish = scalars.contains(where: sharedAcuteSpanish.contains)
        let hasSharedFrench = scalars.contains(where: sharedFrenchHints.contains)
        let hasDiaeresisU = scalars.contains { $0 == "ü" || $0 == "Ü" }
        if hasSharedSpanish || hasSharedFrench || hasDiaeresisU {
            if fallback == .french { return Locale(identifier: "fr-FR") }
            if fallback == .spanish { return Locale(identifier: "es-ES") }
            if fallback == .german { return Locale(identifier: "de-DE") }
            if hasSharedSpanish && !hasSharedFrench { return Locale(identifier: "es-ES") }
            if hasDiaeresisU && !hasSharedFrench { return Locale(identifier: "de-DE") }
            return Locale(identifier: "fr-FR")
        }

        let hasLatinLetter = scalars.contains { s in
            let v = s.value
            return (0x0041...0x005A).contains(v) || (0x0061...0x007A).contains(v)
        }
        if hasLatinLetter {
            switch fallback {
            case .french: return Locale(identifier: "fr-FR")
            case .spanish: return Locale(identifier: "es-ES")
            case .german: return Locale(identifier: "de-DE")
            case .english, .chinese, .japanese, .russian, .korean:
                return Locale(identifier: "en")
            }
        }

        switch fallback {
        case .english: return Locale(identifier: "en")
        case .chinese: return Locale(identifier: "zh-Hans")
        case .french: return Locale(identifier: "fr-FR")
        case .japanese: return Locale(identifier: "ja-JP")
        case .russian: return Locale(identifier: "ru-RU")
        case .spanish: return Locale(identifier: "es-ES")
        case .korean: return Locale(identifier: "ko-KR")
        case .german: return Locale(identifier: "de-DE")
        }
    }

    static func askTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Ask someone nearby", zh: "问问身边的人", fr: "Demander à proximité", ja: "近くの人に聞く", ru: "Спросить рядом", es: "Preguntar cerca", ko: "주변에 물어보기", de: "Jemanden in der Nähe fragen")
    }
    static func showFull(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Show full screen", zh: "全屏出示", fr: "Afficher en plein écran", ja: "全画面で表示", ru: "Показать на весь экран", es: "Mostrar en pantalla completa", ko: "전체 화면으로 보기", de: "Im Vollbild zeigen")
    }
    static func yourWords(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "What you asked", zh: "你问的是", fr: "Votre question", ja: "質問内容", ru: "Ваш вопрос", es: "Lo que preguntaste", ko: "질문한 내용", de: "Deine Frage")
    }
    static func driverTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Show the driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사님께 보여주기", de: "Dem Fahrer zeigen")
    }
    static func stepsTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "How to get there", zh: "怎么去", fr: "Comment y aller", ja: "行き方", ru: "Как добраться", es: "Cómo llegar", ko: "가는 방법", de: "Anfahrt")
    }
    static func sourceKicker(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Official source", zh: "官方来源", fr: "Source officielle", ja: "公式情報源", ru: "Официальный источник", es: "Fuente oficial", ko: "공식 출처", de: "Offizielle Quelle")
    }
    static func localHelpTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Local help", zh: "当地求助", fr: "Aide locale", ja: "現地の相談窓口", ru: "Местная помощь", es: "Ayuda local", ko: "현지 도움처", de: "Hilfe vor Ort")
    }
    static func pickChoiceTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Top pick", zh: "首选推荐", fr: "Meilleur choix", ja: "おすすめ", ru: "Лучший вариант", es: "Opción principal", ko: "추천 선택", de: "Erste Wahl")
    }
    static func pickTradeoffTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Keep in mind", zh: "短板提示", fr: "À noter", ja: "注意点", ru: "Учтите", es: "A tener en cuenta", ko: "유의 사항", de: "Hinweis")
    }
    static func pickAltTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Alternative", zh: "备选", fr: "Alternative", ja: "別の候補", ru: "Альтернатива", es: "Alternativa", ko: "대안", de: "Alternative")
    }
    static func phraseTitle(_ kind: LioCatalogCard.PhraseKind, _ language: LioLanguage) -> String {
        switch kind {
        case .customPhrase:
            LioShowCardI18n.text(language, en: "Useful phrase", zh: "常用短句", fr: "Phrase utile", ja: "便利なフレーズ", ru: "Полезная фраза", es: "Frase útil", ko: "유용한 표현", de: "Nützlicher Satz")
        case .inquiry:
            LioShowCardI18n.text(language, en: "Question to ask", zh: "询问短句", fr: "Question à poser", ja: "質問フレーズ", ru: "Вопрос", es: "Pregunta", ko: "질문 표현", de: "Frage zum Zeigen")
        }
    }
    static func showAction(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Show", zh: "出示", fr: "Montrer", ja: "見せる", ru: "Показать", es: "Mostrar", ko: "보여주기", de: "Zeigen")
    }
    static func saveToMyCards(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Save to Chinese Cards", zh: "存到中文出示卡", fr: "Enregistrer dans Cartes en chinois", ja: "提示用中国語カードに保存", ru: "Сохранить в «Карточки на китайском»", es: "Guardar en Tarjetas en chino", ko: "중국어 제시 카드에 저장", de: "In Chinesische Karten speichern")
    }
    static func savedToMyCards(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Saved to Chinese Cards", zh: "已存到中文出示卡", fr: "Enregistré dans Cartes en chinois", ja: "提示用中国語カードに保存済み", ru: "Сохранено в «Карточки на китайском»", es: "Guardado en Tarjetas en chino", ko: "중국어 제시 카드에 저장됨", de: "In Chinesische Karten gespeichert")
    }
    static func savePhraseFailedNotice(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Not saved to Chinese Cards. Please try again.",
            zh: "未能存到「中文出示卡」，请重试。",
            fr: "Non enregistré dans Cartes en chinois. Veuillez réessayer.",
            ja: "提示用中国語カードに保存できませんでした。もう一度お試しください。",
            ru: "Не сохранено в «Карточки на китайском». Попробуйте ещё раз.",
            es: "No se guardó en Tarjetas en chino. Inténtalo de nuevo.",
            ko: "중국어 제시 카드에 저장되지 않았어요. 다시 시도해 주세요.",
            de: "Nicht in Chinesische Karten gespeichert. Bitte versuche es erneut."
        )
    }
    static func savePhraseConfirmTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Save to Chinese Cards?", zh: "存到「中文出示卡」？", fr: "Enregistrer dans Cartes en chinois ?", ja: "提示用中国語カードに保存しますか？", ru: "Сохранить в «Карточки на китайском»?", es: "¿Guardar en Tarjetas en chino?", ko: "중국어 제시 카드에 저장할까요?", de: "In Chinesische Karten speichern?")
    }
    static func savePhraseConfirmMessage(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "Saves this phrase on this device only. It will not be added to Lio’s memory.",
            zh: "仅保存在本机「中文出示卡」，不会写入 Lio 的长期记忆。",
            fr: "Enregistre cette phrase uniquement sur cet appareil. Elle ne sera pas ajoutée à la mémoire de Lio.",
            ja: "このフレーズはこの端末にのみ保存され、Lioの記憶には追加されません。",
            ru: "Сохраняет фразу только на этом устройстве. Она не добавляется в память Lio.",
            es: "Guarda esta frase solo en este dispositivo. No se añadirá a la memoria de Lio.",
            ko: "이 표현은 이 기기에만 저장되며 Lio의 기억에는 추가되지 않아요.",
            de: "Speichert diesen Satz nur auf diesem Gerät. Er wird nicht in Lios Gedächtnis übernommen."
        )
    }
    static func savePhraseConfirmAction(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Save", zh: "确认保存", fr: "Enregistrer", ja: "保存", ru: "Сохранить", es: "Guardar", ko: "저장", de: "Speichern")
    }
    static func cancel(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Cancel", zh: "取消", fr: "Annuler", ja: "キャンセル", ru: "Отмена", es: "Cancelar", ko: "취소", de: "Abbrechen")
    }

    struct StatusBadge: Equatable, Sendable {
        let label: String
        let symbol: String
    }

    static func shopAssistTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Shopping check", zh: "购物核对", fr: "Vérification d'achat", ja: "買い物チェック", ru: "Проверка покупки", es: "Revisión de compra", ko: "쇼핑 확인", de: "Einkaufsprüfung")
    }

    static func shopPriceBasisBadge(_ basis: LioCatalogCard.PriceVerdictScope, _ language: LioLanguage) -> StatusBadge {
        switch basis {
        case .localOnly:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Local price only", zh: "仅店内报价", fr: "Prix en boutique seul", ja: "店頭価格のみ", ru: "Только цена в магазине", es: "Solo precio local", ko: "매장 가격만 표시", de: "Nur Ladenpreis"),
                symbol: "storefront"
            )
        case .sampleCompared:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Sample compared", zh: "已作样本对照", fr: "Comparé à un échantillon", ja: "参考例と比較", ru: "Сравнено с образцами", es: "Comparado con muestra", ko: "샘플 비교됨", de: "Stichprobe verglichen"),
                symbol: "arrow.left.arrow.right"
            )
        case .unverified:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Price unchecked", zh: "价格未核对", fr: "Prix non vérifié", ja: "価格未確認", ru: "Цена не проверена", es: "Precio sin revisar", ko: "가격 미확인", de: "Preis ungeprüft"),
                symbol: "questionmark.circle"
            )
        }
    }

    static func shopQuotedPriceTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Quoted price", zh: "店内报价", fr: "Prix indiqué", ja: "提示価格", ru: "Указанная цена", es: "Precio indicado", ko: "제시 가격", de: "Angegebener Preis")
    }

    static func shopBarcodeTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Barcode", zh: "条码", fr: "Code-barres", ja: "バーコード", ru: "Штрихкод", es: "Código de barras", ko: "바코드", de: "Strichcode")
    }

    static func shopSpecChecksTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Specs to check", zh: "规格核对", fr: "Caractéristiques à vérifier", ja: "確認する仕様", ru: "Характеристики для проверки", es: "Datos a revisar", ko: "확인할 사양", de: "Angaben zum Prüfen")
    }

    static func shopSpecKeyLabel(_ key: LioCatalogCard.SpecCheckKey, _ language: LioLanguage) -> String {
        switch key {
        case .brand:
            LioShowCardI18n.text(language, en: "Brand", zh: "品牌", fr: "Marque", ja: "ブランド", ru: "Бренд", es: "Marca", ko: "브랜드", de: "Marke")
        case .model:
            LioShowCardI18n.text(language, en: "Model", zh: "型号", fr: "Modèle", ja: "型番", ru: "Модель", es: "Modelo", ko: "모델", de: "Modell")
        case .variant:
            LioShowCardI18n.text(language, en: "Variant", zh: "规格", fr: "Variante", ja: "仕様", ru: "Вариант", es: "Variante", ko: "옵션/규격", de: "Variante")
        case .qty:
            LioShowCardI18n.text(language, en: "Quantity", zh: "数量", fr: "Quantité", ja: "数量", ru: "Количество", es: "Cantidad", ko: "수량", de: "Menge")
        case .warranty:
            LioShowCardI18n.text(language, en: "Warranty", zh: "保修", fr: "Garantie", ja: "保証", ru: "Гарантия", es: "Garantía", ko: "보증", de: "Garantie")
        }
    }

    static func shopSpecStatus(_ status: LioCatalogCard.SpecCheckStatus, _ language: LioLanguage) -> StatusBadge {
        switch status {
        case .match:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Matches", zh: "一致", fr: "Correspond", ja: "一致", ru: "Совпадает", es: "Coincide", ko: "일치", de: "Passt"),
                symbol: "checkmark.circle"
            )
        case .mismatch:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Differs", zh: "不一致", fr: "Diffère", ja: "相違あり", ru: "Отличается", es: "Difiere", ko: "다름", de: "Weicht ab"),
                symbol: "exclamationmark.circle"
            )
        case .unknown:
            StatusBadge(
                label: LioShowCardI18n.text(language, en: "Not confirmed", zh: "未确认", fr: "Non confirmé", ja: "未確認", ru: "Не подтверждено", es: "Sin confirmar", ko: "미확인", de: "Nicht bestätigt"),
                symbol: "questionmark.circle"
            )
        }
    }

    static func shopKeywordsTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Search terms", zh: "检索词", fr: "Termes de recherche", ja: "検索語", ru: "Запросы для поиска", es: "Términos de búsqueda", ko: "검색어", de: "Suchbegriffe")
    }

    static func shopInquiryTitle(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Question for staff", zh: "询价用语", fr: "Question au personnel", ja: "店員への質問", ru: "Вопрос персоналу", es: "Pregunta al personal", ko: "직원 문의 문구", de: "Frage ans Personal")
    }

    static func shopShowInquiryAction(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(language, en: "Show inquiry", zh: "出示询价", fr: "Montrer la question", ja: "質問を見せる", ru: "Показать вопрос", es: "Mostrar consulta", ko: "문의 보여주기", de: "Frage zeigen")
    }

    static func shopNeutralNote(_ language: LioLanguage) -> String {
        LioShowCardI18n.text(
            language,
            en: "For checking specs and prices only. Does not judge authenticity.",
            zh: "仅供规格与价格对照，不作真假鉴定。",
            fr: "Uniquement pour vérifier les caractéristiques et les prix. Ne juge pas l'origine.",
            ja: "仕様と価格の確認専用であり、真贋の判定は行いません。",
            ru: "Только для проверки характеристик и цен. Не определяет подлинность.",
            es: "Solo para comprobar especificaciones y precios. No evalúa la procedencia.",
            ko: "사양 및 가격 비교용이며 진위 여부는 판단하지 않아요.",
            de: "Nur zum Prüfen von Angaben und Preisen. Bewertet keine Echtheit."
        )
    }

    /// Formats a `pick_choice` reason key without inventing claims.
    /// Known structured keys get concise 8-language labels; other snake_case keys are humanized in English only.
    static func reasonLabel(_ key: String, _ language: LioLanguage) -> String {
        switch key {
        case "english_front_desk":
            return LioShowCardI18n.text(language, en: "English front desk", zh: "英语前台", fr: "Réception anglophone", ja: "英語対応フロント", ru: "Стойка с английским", es: "Recepción en inglés", ko: "영어 가능 프런트", de: "Englischsprachige Rezeption")
        case "english_menu":
            return LioShowCardI18n.text(language, en: "English menu", zh: "英文菜单", fr: "Menu en anglais", ja: "英語メニュー", ru: "Меню на английском", es: "Menú en inglés", ko: "영어 메뉴", de: "Englische Speisekarte")
        case "step_free_entry":
            return LioShowCardI18n.text(language, en: "Step-free entry", zh: "无障碍入口", fr: "Accès sans marche", ja: "段差なし入口", ru: "Вход без ступеней", es: "Entrada sin escalones", ko: "단차 없는 입구", de: "Stufenloser Eingang")
        case "near_metro":
            return LioShowCardI18n.text(language, en: "Near metro", zh: "近地铁", fr: "Près du métro", ja: "駅近", ru: "Рядом с метро", es: "Cerca del metro", ko: "지하철역 인근", de: "Nahe U-Bahn")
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
        let days = LioLocalizedFormat.integer(reviewDays, language: language)
        return LioShowCardI18n.text(
            language,
            en: "This check is \(reviewDays) days old or more. Please confirm on the official page.",
            zh: "核对已满 \(reviewDays) 天，请以官方页面为准再确认。",
            fr: "Cette vérification date d'au moins \(days) jours. Veuillez confirmer sur la page officielle.",
            ja: "この確認から\(days)日以上経過しています。公式ページで再確認してください。",
            ru: "Эта проверка старше \(days) дн. Пожалуйста, перепроверьте на официальной странице.",
            es: "Esta revisión tiene \(days) días o más. Confirma en la página oficial.",
            ko: "확인한 지 \(days)일 이상 지났어요. 공식 페이지에서 다시 확인하세요.",
            de: "Diese Prüfung liegt mindestens \(days) Tage zurück. Bitte auf der offiziellen Seite bestätigen."
        )
    }

    /// "Checked on 1 Dec" / "核对于 12月1日"; the year only when it is not this one.
    static func checked(_ observedAt: String, language: LioLanguage, now: Date = .now) -> String {
        let day = dayText(observedAt, language: language, now: now)
        return LioShowCardI18n.text(
            language,
            en: "Checked on \(day)",
            zh: "核对于 \(day)",
            fr: "Vérifié le \(day)",
            ja: "確認日：\(day)",
            ru: "Проверено \(day)",
            es: "Revisado el \(day)",
            ko: "확인일: \(day)",
            de: "Geprüft am \(day)"
        )
    }

    /// Who published it, and when.
    static func published(by publisher: String, on date: String, language: LioLanguage, now: Date = .now) -> String {
        let day = dayText(date, language: language, now: now)
        return LioShowCardI18n.text(
            language,
            en: "\(publisher) · published \(day)",
            zh: "\(publisher) · \(day)发布",
            fr: "\(publisher) · publié le \(day)",
            ja: "\(publisher) · \(day)公開",
            ru: "\(publisher) · опубликовано \(day)",
            es: "\(publisher) · publicado el \(day)",
            ko: "\(publisher) · \(day) 발행",
            de: "\(publisher) · veröffentlicht am \(day)"
        )
    }

    private static func dayText(_ text: String, language: LioLanguage, now: Date) -> String {
        guard let day = LioCatalogCard.day(text), let year = day.year, let month = day.month, let date = day.day
        else { return text }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai") ?? .current
        let thisYear = calendar.component(.year, from: now) == year
        switch language {
        case .english:
            let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            return "\(date) \(months[month - 1])" + (thisYear ? "" : " \(year)")
        case .chinese:
            return (thisYear ? "" : "\(year)年") + "\(month)月\(date)日"
        case .french, .japanese, .russian, .spanish, .korean, .german:
            guard let value = calendar.date(from: DateComponents(year: year, month: month, day: date, hour: 12)) else {
                return text
            }
            var style = Date.FormatStyle(locale: language.locale, calendar: calendar, timeZone: calendar.timeZone)
                .month(.abbreviated)
                .day()
            if !thisYear { style = style.year() }
            return style.format(value)
        }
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
        switch card {
        case let .savePhraseHint(zh, gloss, _):
            LioCatalogCard.phraseShowCardContent(zh: zh, gloss: gloss)
        case let .shopAssist(_, _, _, _, _, _, inquiryZH):
            inquiryZH.map(LioCatalogCard.shopAssistShowCardContent(inquiryZH:))
        default:
            card.faceContent
        }
    }

    private var faceTitle: String {
        switch card {
        case .driver:
            LioCatalogCardCopy.driverTitle(language)
        case let .savePhraseHint(_, _, phraseKind):
            LioCatalogCardCopy.phraseTitle(phraseKind, language)
        case .shopAssist:
            LioCatalogCardCopy.shopAssistTitle(language)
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
                        .environment(\.locale, LioCatalogCardCopy.spokenLocale(of: line, fallback: language))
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
        case let .shopAssist(itemLabel, priceVerdictScope, specChecks, barcode, quotedPriceCNY, searchKeywordsZH, inquiryZH):
            let priceBadge = LioCatalogCardCopy.shopPriceBasisBadge(priceVerdictScope, language)
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(alignment: .center, spacing: LioTheme.Spacing.xs) {
                    kicker(LioCatalogCardCopy.shopAssistTitle(language), symbol: "bag")
                    Spacer(minLength: LioTheme.Spacing.xs)
                    shopPriceBasisBadge(priceBadge, basis: priceVerdictScope)
                }
                Text(verbatim: itemLabel)
                    .font(LioTheme.display(.title3).weight(.bold))
                    .foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.catalog-card.shop_assist.item")
                if let quotedPriceCNY {
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                        Text(LioCatalogCardCopy.shopQuotedPriceTitle(language))
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(verbatim: "¥\(quotedPriceCNY)")
                            .font(.headline.monospacedDigit())
                            .foregroundStyle(LioTheme.ink)
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("lio.catalog-card.shop_assist.price")
                }
                if let barcode {
                    HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                        Text(LioCatalogCardCopy.shopBarcodeTitle(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(verbatim: barcode)
                            .font(.footnote.monospaced())
                            .foregroundStyle(LioTheme.inkSecondary)
                            .textSelection(.enabled)
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("lio.catalog-card.shop_assist.barcode")
                }
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(LioCatalogCardCopy.shopSpecChecksTitle(language))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                    ForEach(specChecks, id: \.key) { check in
                        let statusBadge = LioCatalogCardCopy.shopSpecStatus(check.status, language)
                        let tint = shopSpecTint(check.status)
                        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                            Image(systemName: statusBadge.symbol)
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(tint)
                                .accessibilityHidden(true)
                            Text(LioCatalogCardCopy.shopSpecKeyLabel(check.key, language))
                                .font(.subheadline)
                                .foregroundStyle(LioTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: LioTheme.Spacing.xs)
                            Text(statusBadge.label)
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(tint)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier("lio.catalog-card.shop_assist.spec.\(check.key.rawValue)")
                    }
                }
                .accessibilityIdentifier("lio.catalog-card.shop_assist.specs")
                if let searchKeywordsZH {
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                        Text(LioCatalogCardCopy.shopKeywordsTitle(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        ForEach(searchKeywordsZH, id: \.self) { keyword in
                            Text(verbatim: keyword)
                                .font(.footnote)
                                .foregroundStyle(LioTheme.ink)
                                .padding(.horizontal, LioTheme.Spacing.xs)
                                .padding(.vertical, 4)
                                .background(LioTheme.surfaceSunken, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                                .textSelection(.enabled)
                                .fixedSize(horizontal: false, vertical: true)
                                .environment(\.locale, Locale(identifier: "zh-Hans"))
                        }
                    }
                    .accessibilityIdentifier("lio.catalog-card.shop_assist.keywords")
                }
                if let inquiryZH {
                    Divider()
                    VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                        Text(LioCatalogCardCopy.shopInquiryTitle(language))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(LioTheme.inkSecondary)
                        Text(verbatim: inquiryZH)
                            .lioTypeface(.showCardAddr, text: inquiryZH)
                            .foregroundStyle(LioTheme.ink)
                            .fixedSize(horizontal: false, vertical: true)
                            .environment(\.locale, Locale(identifier: "zh-Hans"))
                            .accessibilityIdentifier("lio.catalog-card.shop_assist.inquiry")
                        Button { showsFull = true } label: {
                            Label(LioCatalogCardCopy.shopShowInquiryAction(language), systemImage: "arrow.up.left.and.arrow.down.right")
                                .font(.subheadline.weight(.semibold))
                                .frame(minHeight: 44)
                        }
                        .buttonStyle(.bordered)
                        .tint(LioTheme.vermilion)
                        .accessibilityIdentifier("lio.catalog-card.shop_assist.show")
                    }
                }
                Text(LioCatalogCardCopy.shopNeutralNote(language))
                    .font(.caption)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.catalog-card.shop_assist.note")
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

    private func shopPriceBasisBadge(_ badge: LioCatalogCardCopy.StatusBadge, basis: LioCatalogCard.PriceVerdictScope) -> some View {
        let tint: Color = switch basis {
        case .localOnly: LioTheme.inkSecondary
        case .sampleCompared: LioTheme.porcelain
        case .unverified: LioTheme.gold
        }
        return Label(badge.label, systemImage: badge.symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, LioTheme.Spacing.xs)
            .padding(.vertical, 4)
            .background(LioTheme.surfaceSunken, in: Capsule())
            .accessibilityIdentifier("lio.catalog-card.shop_assist.price-basis.\(basis.rawValue)")
    }

    private func shopSpecTint(_ status: LioCatalogCard.SpecCheckStatus) -> Color {
        switch status {
        case .match: LioTheme.jade
        case .mismatch: LioTheme.gold
        case .unknown: LioTheme.inkSecondary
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
