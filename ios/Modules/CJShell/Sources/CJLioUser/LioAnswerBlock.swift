import Foundation

/// Strongly-typed `Codable` decoder/model for the unified block-based rich answer protocol (`blocks.1`,
/// additive `LIO-answer-rich.3`; `contracts/message/LIO-ANSWER-BLOCKS-V1.md`).
///
/// Trust-boundary rules:
/// - Unknown `version` values return an empty payload without throwing.
/// - Unknown block `type` values are skipped gracefully so valid sibling blocks stay intact.
/// - Closed action enums reject invented deep links or URLs.
/// - `media_key` rejects URLs, traversal (`..`), and leading/trailing slashes.
/// - `shop_card` rejects forbidden fields (`url`, `is_fake`, `is_scam`, `authenticity`, `deep_link`, `href`)
///   and absolute fraud/authenticity claims (reusing `LioCatalogCard.hasForbiddenShopClaim`).
/// - At most one primary visual card (`media_pick_card`, `driver_action_card`, `shop_card`, `trip_diff_card`)
///   is kept per payload; `trip_diff_card` coexists cleanly with `text`, `inline_tool_action`, and `legacy_card`.
enum LioAnswerBlock: Hashable, Sendable, Codable {
    static let protocolVersion = "blocks.1"
    static let maxBlocks = 8
    static let maxPrimaryCards = 1

    case text(TextBlock)
    case mediaPickCard(MediaPickCard)
    case driverActionCard(DriverActionCard)
    case shopCard(ShopCard)
    case tripDiffCard(TripDiffCard)
    case inlineToolAction(InlineToolAction)
    case memoryToast(MemoryToast)
    case legacyCard(LioCatalogCard)

    var isPrimaryVisual: Bool {
        switch self {
        case .mediaPickCard, .driverActionCard, .shopCard, .tripDiffCard:
            true
        case .text, .inlineToolAction, .memoryToast, .legacyCard:
            false
        }
    }

    var typeName: String {
        switch self {
        case .text: "text"
        case .mediaPickCard: "media_pick_card"
        case .driverActionCard: "driver_action_card"
        case .shopCard: "shop_card"
        case .tripDiffCard: "trip_diff_card"
        case .inlineToolAction: "inline_tool_action"
        case .memoryToast: "memory_toast"
        case .legacyCard: "legacy_card"
        }
    }

    struct EntityRef: Hashable, Sendable, Codable {
        let start: Int
        let end: Int
        let placeID: String

        enum CodingKeys: String, CodingKey {
            case start, end
            case placeID = "place_id"
        }
    }

    struct TextBlock: Hashable, Sendable {
        let lead: String?
        let body: String
        let entityRefs: [EntityRef]?
    }

    enum SubjectKind: String, Sendable, Codable {
        case place, city, gift
    }

    enum MediaPickAction: String, Sendable, Codable {
        case previewItinerary = "preview_itinerary"
        case compareAlternative = "compare_alternative"
        case saveToCards = "save_to_cards"
        case openPlace = "open_place"
        case getARide = "get_a_ride"
        case faceToFace = "face_to_face"
    }

    struct MediaPickCard: Hashable, Sendable {
        let subjectKind: SubjectKind
        let primaryID: String
        let title: String?
        let subtitle: String?
        let mediaKey: String?
        let primaryReasonKeys: [String]
        let tradeoff: String
        let altID: String?
        let altWhen: String?
        let verifiedStatus: LioCatalogCard.VerifiedStatus
        let actions: [MediaPickAction]
    }

    enum DriverPrimaryAction: String, Sendable, Codable {
        case showFullscreen = "show_fullscreen"
    }

    enum DriverSecondaryAction: String, Sendable, Codable {
        case playAudio = "play_audio"
        case getARide = "get_a_ride"
    }

    struct DriverActionCard: Hashable, Sendable {
        let destinationZH: String
        let addressZH: String?
        let landmark: String?
        let pickupNote: String?
        let gloss: String?
        let eyebrow: String?
        let mediaKey: String?
        let primaryAction: DriverPrimaryAction
        let secondaryActions: [DriverSecondaryAction]
    }

    enum ShopMode: String, Sendable, Codable {
        case priceCompare = "price_compare"
        case similarItems = "similar_items"
    }

    enum ShopAction: String, Sendable, Codable {
        case comparePrices = "compare_prices"
        case askSeller = "ask_seller"
        case seeSimilar = "see_similar"
        case copyChineseName = "copy_chinese_name"
        case scanTag = "scan_tag"
    }

    struct ShopCard: Hashable, Sendable {
        let mode: ShopMode
        let itemLabel: String
        let priceVerdictScope: LioCatalogCard.PriceVerdictScope
        let specChecks: [LioCatalogCard.SpecCheck]
        let barcode: String?
        let quotedPriceCNY: String?
        let sampleMinCNY: String?
        let sampleMaxCNY: String?
        let sampleCount: Int?
        let observedAt: String?
        let mediaKey: String?
        let searchKeywordsZH: [String]?
        let inquiryZH: String?
        let sizeUnconfirmed: Bool
        let actions: [ShopAction]
    }

    enum TripDiffOp: String, Sendable, Codable {
        case add, remove, move, replace
    }

    enum TripDiffStatus: String, Sendable, Codable {
        case proposed, confirmed
    }

    enum TripDiffAction: String, Sendable, Codable {
        case previewItinerary = "preview_itinerary"
        case confirmChange = "confirm_change"
        case discardChange = "discard_change"
    }

    struct TripDiffChange: Hashable, Sendable {
        let op: TripDiffOp
        let label: String
        let dayLabel: String?
        let detail: String?
    }

    struct TripDiffCard: Hashable, Sendable {
        let summary: String
        let changes: [TripDiffChange]
        let status: TripDiffStatus
        let actions: [TripDiffAction]
    }

    enum InlineToolActionKind: String, Sendable, Codable {
        case scanTag = "scan_tag"
        case saveToCards = "save_to_cards"
        case faceToFace = "face_to_face"
        case previewItinerary = "preview_itinerary"
        case getARide = "get_a_ride"
        case comparePrices = "compare_prices"
    }

    struct InlineToolAction: Hashable, Sendable {
        let action: InlineToolActionKind
        let label: String?
        let targetID: String?
    }

    private enum ShopCardField: String, CaseIterable {
        case type, mode, item_label, price_verdict_scope, spec_checks, barcode
        case quoted_price_cny, sample_min_cny, sample_max_cny, sample_count, observed_at
        case media_key, search_keywords_zh, inquiry_zh, size_unconfirmed, actions

        static let allowedKeys = Set(allCases.map(\.rawValue))
    }

    private enum MemoryToastField: String, CaseIterable {
        case type, toast_id, summary, scope, subject, actions

        static let allowedKeys = Set(allCases.map(\.rawValue))
    }

    enum MemoryToastScope: String, Sendable, Codable {
        case journey
        case longTerm = "long_term"
    }

    enum MemoryToastSubject: String, Sendable, Codable {
        case selfSubject = "self"
        case companion
        case giftRecipient = "gift_recipient"
    }

    enum MemoryToastAction: String, Sendable, Codable {
        case undo
        case dismiss
    }

    struct MemoryToast: Hashable, Sendable {
        let toastID: String
        let summary: String
        let scope: MemoryToastScope
        let subject: MemoryToastSubject
        let actions: [MemoryToastAction]
    }

    private static let legacyCardKinds: Set<LioCatalogCard.Kind> = [
        .source, .steps, .localHelp, .allergyOffer, .ask, .savePhraseHint,
    ]
    private static let safeAssetIDChars = Set("abcdefghijklmnopqrstuvwxyz0123456789_-".unicodeScalars)
    private static let safeMediaKeyChars = Set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-./".unicodeScalars)

    private static func isSafeID(_ value: String, subjectKind: SubjectKind) -> Bool {
        guard !value.isEmpty, value.unicodeScalars.count <= 64, value.allSatisfy(\.isASCII) else { return false }
        if subjectKind == .place {
            return LioCatalogCard.placeID(value)
        }
        guard let first = value.unicodeScalars.first else { return false }
        let isAlnum = (0x30...0x39).contains(first.value) || (0x61...0x7A).contains(first.value)
        return isAlnum && value.unicodeScalars.allSatisfy { safeAssetIDChars.contains($0) }
    }

    private static func isSafeMediaKey(_ value: String) -> Bool {
        guard !value.isEmpty, value.unicodeScalars.count <= 128, value.allSatisfy(\.isASCII),
              !value.contains("://"), !value.contains(".."),
              !value.hasPrefix("/"), !value.hasSuffix("/"),
              value.unicodeScalars.allSatisfy({ safeMediaKeyChars.contains($0) })
        else { return false }
        return value.split(separator: "/", omittingEmptySubsequences: false)
            .allSatisfy { !$0.isEmpty && $0 != "." && $0 != ".." }
    }

    private static func decodeOptionalLine(_ object: [String: Any], key: String, maxChars: Int) -> String?? {
        guard let raw = object[key], !(raw is NSNull) else { return .some(nil) }
        guard let string = raw as? String, let clean = LioCatalogCard.singleLine(string, maxChars: maxChars) else {
            return nil
        }
        return .some(clean)
    }

    private static func decodeOptionalMediaKey(_ object: [String: Any]) -> String?? {
        guard let raw = object["media_key"], !(raw is NSNull) else { return .some(nil) }
        guard let string = raw as? String, isSafeMediaKey(string) else { return nil }
        return .some(string)
    }

    private static func decodeEnumList<T: RawRepresentable & Hashable>(
        _ raw: Any?,
        allowedCount: Int
    ) -> [T]? where T.RawValue == String {
        guard let raw else { return [] }
        if raw is NSNull { return [] }
        guard let array = raw as? [Any], array.count <= allowedCount else { return nil }
        var out: [T] = []
        var seen = Set<T>()
        for entry in array {
            guard let string = entry as? String, let item = T(rawValue: string), seen.insert(item).inserted else {
                return nil
            }
            out.append(item)
        }
        return out
    }

    private static func hasOnly(_ object: [String: Any], allowed: Set<String>) -> Bool {
        Set(object.keys).subtracting(allowed).isEmpty
    }

    /// Parses one raw JSON dictionary into a validated `LioAnswerBlock`; returns `nil` for unknown types or invalid fields.
    init?(_ object: [String: Any]) {
        guard let type = object["type"] as? String else { return nil }
        switch type {
        case "text":
            guard Self.hasOnly(object, allowed: ["type", "lead", "body", "entity_refs"]),
                  let rawBody = object["body"] as? String,
                  !rawBody.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                  rawBody.unicodeScalars.count <= 4000,
                  let lead = Self.decodeOptionalLine(object, key: "lead", maxChars: 160)
            else { return nil }
            let bodyLength = rawBody.unicodeScalars.count
            let refs: [EntityRef]?
            if let rawRefs = object["entity_refs"], !(rawRefs is NSNull) {
                guard let array = rawRefs as? [Any], array.count <= 32 else { return nil }
                var parsed: [EntityRef] = []
                var prevEnd = 0
                for item in array {
                    guard let dict = item as? [String: Any],
                          Set(dict.keys) == ["start", "end", "place_id"],
                          let start = dict["start"] as? Int, !(dict["start"] is Bool),
                          let end = dict["end"] as? Int, !(dict["end"] is Bool),
                          start >= prevEnd, end > start, end <= bodyLength,
                          let placeID = dict["place_id"] as? String,
                          LioCatalogCard.placeID(placeID)
                    else { return nil }
                    parsed.append(EntityRef(start: start, end: end, placeID: placeID))
                    prevEnd = end
                }
                refs = parsed
            } else {
                refs = nil
            }
            self = .text(TextBlock(lead: lead, body: rawBody, entityRefs: refs))

        case "media_pick_card":
            guard Self.hasOnly(object, allowed: [
                "type", "subject_kind", "primary_id", "title", "subtitle", "media_key",
                "primary_reason_keys", "tradeoff", "alt_id", "alt_when", "verified_status", "actions",
            ]),
                  let rawSubject = object["subject_kind"] as? String,
                  let subjectKind = SubjectKind(rawValue: rawSubject),
                  let primaryID = object["primary_id"] as? String,
                  Self.isSafeID(primaryID, subjectKind: subjectKind),
                  let title = Self.decodeOptionalLine(object, key: "title", maxChars: 80),
                  let subtitle = Self.decodeOptionalLine(object, key: "subtitle", maxChars: 80),
                  let mediaKey = Self.decodeOptionalMediaKey(object),
                  let rawReasons = object["primary_reason_keys"] as? [Any],
                  (1...2).contains(rawReasons.count),
                  let rawTradeoff = object["tradeoff"] as? String,
                  let tradeoff = LioCatalogCard.singleLine(rawTradeoff, maxChars: 80),
                  let rawStatus = object["verified_status"] as? String,
                  let status = LioCatalogCard.VerifiedStatus(rawValue: rawStatus),
                  let actions: [MediaPickAction] = Self.decodeEnumList(object["actions"], allowedCount: 6)
            else { return nil }
            let reasons = rawReasons.compactMap { ($0 as? String).flatMap { LioCatalogCard.singleLine($0, maxChars: 80) } }
            guard reasons.count == rawReasons.count, Set(reasons).count == reasons.count else { return nil }
            let altID: String?
            if let value = object["alt_id"], !(value is NSNull) {
                guard let string = value as? String, Self.isSafeID(string, subjectKind: subjectKind), string != primaryID else {
                    return nil
                }
                altID = string
            } else {
                altID = nil
            }
            let altWhen: String?
            if let value = object["alt_when"], !(value is NSNull) {
                guard altID != nil, let string = value as? String, let clean = LioCatalogCard.singleLine(string, maxChars: 80) else {
                    return nil
                }
                altWhen = clean
            } else {
                altWhen = nil
            }
            self = .mediaPickCard(MediaPickCard(
                subjectKind: subjectKind, primaryID: primaryID, title: title, subtitle: subtitle, mediaKey: mediaKey,
                primaryReasonKeys: reasons, tradeoff: tradeoff, altID: altID, altWhen: altWhen,
                verifiedStatus: status, actions: actions
            ))

        case "driver_action_card":
            guard Self.hasOnly(object, allowed: [
                "type", "destination_zh", "address_zh", "landmark", "pickup_note",
                "gloss", "eyebrow", "media_key", "primary_action", "secondary_actions",
            ]),
                  let rawDest = object["destination_zh"] as? String,
                  let dest = LioCatalogCard.singleLine(rawDest, maxChars: 40),
                  let address = Self.decodeOptionalLine(object, key: "address_zh", maxChars: 80),
                  let landmark = Self.decodeOptionalLine(object, key: "landmark", maxChars: 40),
                  let pickup = Self.decodeOptionalLine(object, key: "pickup_note", maxChars: 60),
                  let gloss = Self.decodeOptionalLine(object, key: "gloss", maxChars: 160),
                  let eyebrow = Self.decodeOptionalLine(object, key: "eyebrow", maxChars: 40),
                  let mediaKey = Self.decodeOptionalMediaKey(object),
                  let secondary: [DriverSecondaryAction] = Self.decodeEnumList(object["secondary_actions"], allowedCount: 2)
            else { return nil }
            guard let primaryRaw = object["primary_action"] as? String,
                  let primary = DriverPrimaryAction(rawValue: primaryRaw)
            else { return nil }
            self = .driverActionCard(DriverActionCard(
                destinationZH: dest, addressZH: address, landmark: landmark, pickupNote: pickup,
                gloss: gloss, eyebrow: eyebrow, mediaKey: mediaKey,
                primaryAction: primary, secondaryActions: secondary
            ))

        case "shop_card":
            guard Self.hasOnly(object, allowed: ShopCardField.allowedKeys),
                  let rawMode = object["mode"] as? String, let mode = ShopMode(rawValue: rawMode),
                  let rawLabel = object["item_label"] as? String,
                  let itemLabel = LioCatalogCard.singleLine(rawLabel, maxChars: 80),
                  !LioCatalogCard.hasForbiddenShopClaim(itemLabel),
                  let rawScope = object[ShopCardField.price_verdict_scope.rawValue] as? String,
                  let scope = LioCatalogCard.PriceVerdictScope(rawValue: rawScope),
                  let rawChecks = object["spec_checks"] as? [Any], (1...5).contains(rawChecks.count),
                  let mediaKey = Self.decodeOptionalMediaKey(object),
                  let actions: [ShopAction] = Self.decodeEnumList(object["actions"], allowedCount: 5)
            else { return nil }
            var specChecks: [LioCatalogCard.SpecCheck] = []
            var seenKeys = Set<LioCatalogCard.SpecCheckKey>()
            for entry in rawChecks {
                guard let text = entry as? String, LioCatalogCard.singleLine(text, maxChars: 80) != nil else { return nil }
                let parts = text.split(separator: ":", omittingEmptySubsequences: false)
                guard parts.count == 2,
                      let key = LioCatalogCard.SpecCheckKey(rawValue: String(parts[0])),
                      let status = LioCatalogCard.SpecCheckStatus(rawValue: String(parts[1])),
                      seenKeys.insert(key).inserted
                else { return nil }
                specChecks.append(LioCatalogCard.SpecCheck(key: key, status: status))
            }
            let barcode: String?
            if let value = object["barcode"], !(value is NSNull) {
                guard let string = value as? String, LioCatalogCard.isASCIIAlnum(string) else { return nil }
                barcode = string
            } else {
                barcode = nil
            }
            func optionalPrice(_ key: String) -> String?? {
                guard let value = object[key], !(value is NSNull) else { return .some(nil) }
                guard let string = value as? String, LioCatalogCard.isQuotedPriceCNY(string) else { return nil }
                return .some(string)
            }
            guard let quoted = optionalPrice("quoted_price_cny"),
                  let sampleMin = optionalPrice("sample_min_cny"),
                  let sampleMax = optionalPrice("sample_max_cny"),
                  (sampleMin == nil) == (sampleMax == nil)
            else { return nil }
            if let sMin = sampleMin, let sMax = sampleMax,
               let minDec = Decimal(string: sMin), let maxDec = Decimal(string: sMax), minDec > maxDec {
                return nil
            }
            let sampleCount: Int?
            if let value = object["sample_count"], !(value is NSNull) {
                guard let intVal = value as? Int, !(value is Bool), (1...100000).contains(intVal) else { return nil }
                sampleCount = intVal
            } else {
                sampleCount = nil
            }
            let observedAt: String?
            if let value = object["observed_at"], !(value is NSNull) {
                guard let string = value as? String, LioCatalogCard.day(string) != nil else { return nil }
                observedAt = string
            } else {
                observedAt = nil
            }
            let keywords: [String]?
            if let value = object["search_keywords_zh"], !(value is NSNull) {
                guard let array = value as? [Any], (1...4).contains(array.count) else { return nil }
                var list: [String] = []
                var seen = Set<String>()
                for item in array {
                    guard let string = item as? String,
                          let clean = LioCatalogCard.singleLine(string, maxChars: 40),
                          seen.insert(clean).inserted,
                          !LioCatalogCard.hasForbiddenShopClaim(clean)
                    else { return nil }
                    list.append(clean)
                }
                keywords = list
            } else {
                keywords = nil
            }
            guard let inquiry = Self.decodeOptionalLine(object, key: "inquiry_zh", maxChars: 120) else { return nil }
            if let inquiry, LioCatalogCard.hasForbiddenShopClaim(inquiry) { return nil }
            let sizeUnconfirmed: Bool
            if let value = object["size_unconfirmed"] {
                guard let boolVal = value as? Bool else { return nil }
                sizeUnconfirmed = boolVal
            } else {
                sizeUnconfirmed = false
            }
            self = .shopCard(ShopCard(
                mode: mode, itemLabel: itemLabel, priceVerdictScope: scope, specChecks: specChecks,
                barcode: barcode, quotedPriceCNY: quoted, sampleMinCNY: sampleMin, sampleMaxCNY: sampleMax,
                sampleCount: sampleCount, observedAt: observedAt, mediaKey: mediaKey,
                searchKeywordsZH: keywords, inquiryZH: inquiry, sizeUnconfirmed: sizeUnconfirmed, actions: actions
            ))

        case "trip_diff_card":
            guard Self.hasOnly(object, allowed: ["type", "summary", "changes", "status", "actions"]),
                  let rawSummary = object["summary"] as? String,
                  let summary = LioCatalogCard.singleLine(rawSummary, maxChars: 120),
                  let rawChanges = object["changes"] as? [Any], (1...8).contains(rawChanges.count),
                  let actions: [TripDiffAction] = Self.decodeEnumList(object["actions"], allowedCount: 3)
            else { return nil }
            guard let statusRaw = object["status"] as? String,
                  let status = TripDiffStatus(rawValue: statusRaw)
            else { return nil }
            var changes: [TripDiffChange] = []
            for entry in rawChanges {
                guard let dict = entry as? [String: Any],
                      Self.hasOnly(dict, allowed: ["op", "label", "day_label", "detail"]),
                      let rawOp = dict["op"] as? String, let op = TripDiffOp(rawValue: rawOp),
                      let rawLabel = dict["label"] as? String,
                      let label = LioCatalogCard.singleLine(rawLabel, maxChars: 80),
                      let dayLabel = Self.decodeOptionalLine(dict, key: "day_label", maxChars: 32),
                      let detail = Self.decodeOptionalLine(dict, key: "detail", maxChars: 120)
                else { return nil }
                changes.append(TripDiffChange(op: op, label: label, dayLabel: dayLabel, detail: detail))
            }
            self = .tripDiffCard(TripDiffCard(summary: summary, changes: changes, status: status, actions: actions))

        case "inline_tool_action":
            guard Self.hasOnly(object, allowed: ["type", "action", "label", "target_id"]),
                  let rawAction = object["action"] as? String,
                  let action = InlineToolActionKind(rawValue: rawAction),
                  let label = Self.decodeOptionalLine(object, key: "label", maxChars: 40)
            else { return nil }
            let targetID: String?
            if let value = object["target_id"], !(value is NSNull) {
                guard let string = value as? String,
                      Self.isSafeID(string, subjectKind: .place) || Self.isSafeID(string, subjectKind: .city)
                else { return nil }
                targetID = string
            } else {
                targetID = nil
            }
            self = .inlineToolAction(InlineToolAction(action: action, label: label, targetID: targetID))

        case "memory_toast":
            guard Self.hasOnly(object, allowed: MemoryToastField.allowedKeys),
                  let toastID = object["toast_id"] as? String,
                  Self.isSafeID(toastID, subjectKind: .city),
                  let rawSummary = object["summary"] as? String,
                  let summary = LioCatalogCard.singleLine(rawSummary, maxChars: 120),
                  let rawScope = object[MemoryToastField.scope.rawValue] as? String,
                  let scope = MemoryToastScope(rawValue: rawScope),
                  let rawSubject = object["subject"] as? String,
                  let subject = MemoryToastSubject(rawValue: rawSubject),
                  !(scope == .longTerm && subject != .selfSubject),
                  let actions: [MemoryToastAction] = Self.decodeEnumList(object["actions"], allowedCount: 2)
            else { return nil }
            self = .memoryToast(MemoryToast(
                toastID: toastID,
                summary: summary,
                scope: scope,
                subject: subject,
                actions: actions
            ))

        case "legacy_card":
            guard Self.hasOnly(object, allowed: ["type", "card"]),
                  let inner = object["card"] as? [String: Any],
                  let card = LioCatalogCard(inner),
                  Self.legacyCardKinds.contains(card.kind)
            else { return nil }
            self = .legacyCard(card)

        default:
            return nil
        }
    }

    /// Decodes an ordered list of raw JSON blocks, skipping unknown/invalid blocks individually and enforcing
    /// `maxPrimaryCards = 1` and `maxBlocks = 8`.
    static func decodeBlocks(_ list: [Any]) -> [LioAnswerBlock] {
        var kept: [LioAnswerBlock] = []
        var primarySeen = false
        for item in list {
            guard kept.count < maxBlocks, let dict = item as? [String: Any], let block = LioAnswerBlock(dict) else {
                continue
            }
            if block.isPrimaryVisual {
                guard !primarySeen else { continue }
                primarySeen = true
            }
            kept.append(block)
        }
        return kept
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        let raw = try container.decode([String: AnyCodableValue].self)
        let dict = raw.mapValues(\.anyValue)
        guard let parsed = LioAnswerBlock(dict) else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Invalid LioAnswerBlock")
        }
        self = parsed
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(AnyCodableValue(jsonDictionary))
    }

    var jsonDictionary: [String: Any] {
        switch self {
        case let .text(block):
            var dict: [String: Any] = ["type": "text", "body": block.body]
            if let lead = block.lead { dict["lead"] = lead }
            if let refs = block.entityRefs {
                dict["entity_refs"] = refs.map { ["start": $0.start, "end": $0.end, "place_id": $0.placeID] as [String: Any] }
            }
            return dict
        case let .mediaPickCard(card):
            var dict: [String: Any] = [
                "type": "media_pick_card",
                "subject_kind": card.subjectKind.rawValue,
                "primary_id": card.primaryID,
                "primary_reason_keys": card.primaryReasonKeys,
                "tradeoff": card.tradeoff,
                "verified_status": card.verifiedStatus.rawValue,
            ]
            if let title = card.title { dict["title"] = title }
            if let subtitle = card.subtitle { dict["subtitle"] = subtitle }
            if let mediaKey = card.mediaKey { dict["media_key"] = mediaKey }
            if let altID = card.altID { dict["alt_id"] = altID }
            if let altWhen = card.altWhen { dict["alt_when"] = altWhen }
            if !card.actions.isEmpty { dict["actions"] = card.actions.map(\.rawValue) }
            return dict
        case let .driverActionCard(card):
            var dict: [String: Any] = [
                "type": "driver_action_card",
                "destination_zh": card.destinationZH,
                "primary_action": card.primaryAction.rawValue,
            ]
            if let address = card.addressZH { dict["address_zh"] = address }
            if let landmark = card.landmark { dict["landmark"] = landmark }
            if let pickup = card.pickupNote { dict["pickup_note"] = pickup }
            if let gloss = card.gloss { dict["gloss"] = gloss }
            if let eyebrow = card.eyebrow { dict["eyebrow"] = eyebrow }
            if let mediaKey = card.mediaKey { dict["media_key"] = mediaKey }
            if !card.secondaryActions.isEmpty { dict["secondary_actions"] = card.secondaryActions.map(\.rawValue) }
            return dict
        case let .shopCard(card):
            var dict: [String: Any] = [
                "type": "shop_card",
                "mode": card.mode.rawValue,
                "item_label": card.itemLabel,
                ShopCardField.price_verdict_scope.rawValue: card.priceVerdictScope.rawValue,
                "spec_checks": card.specChecks.map { "\($0.key.rawValue):\($0.status.rawValue)" },
                "size_unconfirmed": card.sizeUnconfirmed,
            ]
            if let barcode = card.barcode { dict["barcode"] = barcode }
            if let quoted = card.quotedPriceCNY { dict["quoted_price_cny"] = quoted }
            if let minPrice = card.sampleMinCNY { dict["sample_min_cny"] = minPrice }
            if let maxPrice = card.sampleMaxCNY { dict["sample_max_cny"] = maxPrice }
            if let count = card.sampleCount { dict["sample_count"] = count }
            if let observedAt = card.observedAt { dict["observed_at"] = observedAt }
            if let mediaKey = card.mediaKey { dict["media_key"] = mediaKey }
            if let keywords = card.searchKeywordsZH { dict["search_keywords_zh"] = keywords }
            if let inquiry = card.inquiryZH { dict["inquiry_zh"] = inquiry }
            if !card.actions.isEmpty { dict["actions"] = card.actions.map(\.rawValue) }
            return dict
        case let .tripDiffCard(card):
            var dict: [String: Any] = [
                "type": "trip_diff_card",
                "summary": card.summary,
                "changes": card.changes.map { change in
                    var row: [String: Any] = ["op": change.op.rawValue, "label": change.label]
                    if let dayLabel = change.dayLabel { row["day_label"] = dayLabel }
                    if let detail = change.detail { row["detail"] = detail }
                    return row
                },
                "status": card.status.rawValue,
            ]
            if !card.actions.isEmpty { dict["actions"] = card.actions.map(\.rawValue) }
            return dict
        case let .inlineToolAction(item):
            var dict: [String: Any] = ["type": "inline_tool_action", "action": item.action.rawValue]
            if let label = item.label { dict["label"] = label }
            if let targetID = item.targetID { dict["target_id"] = targetID }
            return dict
        case let .memoryToast(toast):
            var dict: [String: Any] = [
                "type": "memory_toast",
                "toast_id": toast.toastID,
                "summary": toast.summary,
                MemoryToastField.scope.rawValue: toast.scope.rawValue,
                "subject": toast.subject.rawValue,
            ]
            if !toast.actions.isEmpty { dict["actions"] = toast.actions.map(\.rawValue) }
            return dict
        case let .legacyCard(card):
            return ["type": "legacy_card", "card": Self.encodeLegacyCard(card)]
        }
    }

    private static func encodeLegacyCard(_ card: LioCatalogCard) -> [String: Any] {
        switch card {
        case let .ask(zh, gloss, original):
            var d: [String: Any] = ["kind": "ask", "zh": zh, "gloss": gloss]
            if let original { d["original"] = original }
            return d
        case let .driver(destination, address, landmark, pickup):
            var d: [String: Any] = ["kind": "driver", "destination_zh": destination]
            if let address { d["address_zh"] = address }
            if let landmark { d["landmark"] = landmark }
            if let pickup { d["pickup_note"] = pickup }
            return d
        case let .source(title, url, observedAt, publisher, publishedOn):
            return ["kind": "source", "title": title, "url": url.absoluteString,
                    "observed_at": observedAt, "publisher": publisher, "published_on": publishedOn]
        case let .steps(steps, destination):
            var d: [String: Any] = ["kind": "steps", "steps": steps]
            if let destination { d["destination_zh"] = destination }
            return d
        case let .localHelp(channels, numbers):
            return ["kind": "local_help", "channels": channels, "numbers": numbers]
        case let .allergyOffer(items):
            return ["kind": "allergy_offer", "items": items.map(\.rawValue)]
        case let .pickChoice(primaryID, reasons, tradeoff, altID, altWhen, status):
            var d: [String: Any] = ["kind": "pick_choice", "primary_id": primaryID,
                                    "primary_reason_keys": reasons, "tradeoff": tradeoff,
                                    "verified_status": status.rawValue]
            if let altID { d["alt_id"] = altID }
            if let altWhen { d["alt_when"] = altWhen }
            return d
        case let .savePhraseHint(zh, gloss, phraseKind):
            return ["kind": "save_phrase_hint", "zh": zh, "gloss": gloss, "phrase_kind": phraseKind.rawValue]
        case let .shopAssist(itemLabel, scope, specChecks, barcode, price, keywords, inquiry):
            var d: [String: Any] = ["kind": "shop_assist", "item_label": itemLabel,
                                    LioCatalogCard.ShopAssistField.price_verdict_scope.rawValue: scope.rawValue,
                                    "spec_checks": specChecks.map { "\($0.key.rawValue):\($0.status.rawValue)" }]
            if let barcode { d["barcode"] = barcode }
            if let price { d["quoted_price_cny"] = price }
            if let keywords { d["search_keywords_zh"] = keywords }
            if let inquiry { d["inquiry_zh"] = inquiry }
            return d
        }
    }
}

/// Top-level `blocks.1` envelope (`{"version": "blocks.1", "blocks": [...]}`).
/// Unknown `version` yields an empty `blocks` array; unknown/invalid blocks are skipped individually.
struct LioAnswerBlocksPayload: Hashable, Sendable, Codable {
    let version: String
    let blocks: [LioAnswerBlock]

    enum CodingKeys: String, CodingKey {
        case version, blocks
    }

    init(version: String = LioAnswerBlock.protocolVersion, blocks: [LioAnswerBlock]) {
        self.version = version
        self.blocks = blocks
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let decodedVersion = try container.decode(String.self, forKey: .version)
        self.version = decodedVersion
        guard decodedVersion == LioAnswerBlock.protocolVersion else {
            self.blocks = []
            return
        }
        let rawList = try container.decode([AnyCodableValue].self, forKey: .blocks)
        self.blocks = LioAnswerBlock.decodeBlocks(rawList.map(\.anyValue))
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(version, forKey: .version)
        try container.encode(blocks, forKey: .blocks)
    }

    /// Reads a stored `lio_blocks:<json>` effect string cleanly; returns `nil` on unknown prefix/version or empty result.
    static func fromEffect(_ effect: String) -> LioAnswerBlocksPayload? {
        let prefix = "lio_blocks:"
        guard effect.hasPrefix(prefix),
              let data = effect.dropFirst(prefix.count).data(using: .utf8),
              let payload = try? JSONDecoder().decode(LioAnswerBlocksPayload.self, from: data),
              payload.version == LioAnswerBlock.protocolVersion,
              !payload.blocks.isEmpty
        else { return nil }
        return payload
    }
}

private enum AnyCodableValue: Codable {
    case string(String)
    case int(Int)
    case double(Double)
    case bool(Bool)
    case array([AnyCodableValue])
    case object([String: AnyCodableValue])
    case null

    init(_ any: Any) {
        switch any {
        case let value as Bool: self = .bool(value)
        case let value as Int: self = .int(value)
        case let value as Double: self = .double(value)
        case let value as String: self = .string(value)
        case let value as [Any]: self = .array(value.map(AnyCodableValue.init))
        case let value as [String: Any]: self = .object(value.mapValues(AnyCodableValue.init))
        default: self = .null
        }
    }

    var anyValue: Any {
        switch self {
        case let .string(value): value
        case let .int(value): value
        case let .double(value): value
        case let .bool(value): value
        case let .array(values): values.map(\.anyValue)
        case let .object(dict): dict.mapValues(\.anyValue)
        case .null: NSNull()
        }
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let boolVal = try? container.decode(Bool.self) {
            self = .bool(boolVal)
        } else if let intVal = try? container.decode(Int.self) {
            self = .int(intVal)
        } else if let doubleVal = try? container.decode(Double.self) {
            self = .double(doubleVal)
        } else if let stringVal = try? container.decode(String.self) {
            self = .string(stringVal)
        } else if let arrayVal = try? container.decode([AnyCodableValue].self) {
            self = .array(arrayVal)
        } else if let dictVal = try? container.decode([String: AnyCodableValue].self) {
            self = .object(dictVal)
        } else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Unsupported JSON value")
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case let .string(value): try container.encode(value)
        case let .int(value): try container.encode(value)
        case let .double(value): try container.encode(value)
        case let .bool(value): try container.encode(value)
        case let .array(values): try container.encode(values)
        case let .object(dict): try container.encode(dict)
        case .null: try container.encodeNil()
        }
    }
}
