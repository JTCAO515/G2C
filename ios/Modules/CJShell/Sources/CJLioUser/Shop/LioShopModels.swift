import Foundation

/// On-device category selector for Shop with Lio.
/// Compliance: none of these categories authenticate items or estimate resale/market value.
enum LioShopCategory: String, CaseIterable, Identifiable, Sendable {
    case general
    case electronics
    case craftTeaJade
    case luxury

    var id: String { rawValue }

    var isAuthenticityRestricted: Bool {
        switch self {
        case .craftTeaJade, .luxury: true
        case .general, .electronics: false
        }
    }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .general: language.text("General item", "日用百货")
        case .electronics: language.text("Electronics", "数码电器")
        case .craftTeaJade: language.text("Crafts, tea & jade", "工艺品 / 茶叶 / 玉石")
        case .luxury: language.text("Luxury goods", "奢侈品")
        }
    }

    /// Objective material, label, and documentation checkpoints only.
    /// Never judges authenticity or quotes an appraisal value from a photo.
    func objectiveCheckpoints(_ language: LioLanguage) -> [String] {
        switch self {
        case .craftTeaJade:
            return [
                language.text(
                    "Ask to see material, grade, and origin labels printed on the packaging.",
                    "请查看包装上的材质、等级、产地与执行标准标签。"
                ),
                language.text(
                    "Check net weight, production date, and batch details for tea or packaged items.",
                    "茶叶或预包装商品请确认净含量、生产日期及批次信息。"
                ),
                language.text(
                    "Check whether an official invoice, tax notice, and written return terms are provided.",
                    "确认是否提供官方小票或正规发票、税费说明及书面退换规则。"
                ),
                language.text(
                    "Lio cannot authenticate items or estimate value from photos.",
                    "Lio 无法凭图片判断真伪或给出估价。"
                ),
            ]
        case .luxury:
            return [
                language.text(
                    "Confirm the exact model code, size, material label, and included accessories in store.",
                    "现场核对款式编码、尺寸、材质标牌与随附配件清单。"
                ),
                language.text(
                    "Ask whether the item includes an official sales slip, tax-refund form, and global warranty card.",
                    "询问是否附带官方小票或发票、退税单据及国际保修卡。"
                ),
                language.text(
                    "Check care labels, sealing tags, and written return or exchange limits before paying.",
                    "付款前查看洗护标牌、封签及书面退换货限制。"
                ),
                language.text(
                    "Lio cannot authenticate luxury goods or estimate value from photos.",
                    "Lio 无法凭图片判断奢侈品真伪或给出估价。"
                ),
            ]
        case .electronics:
            return [
                language.text(
                    "Confirm regional edition, voltage or plug type, storage capacity, and included cable or adapter.",
                    "核对地区版本、电压或插头规格、容量及随盒配件。"
                ),
                language.text(
                    "Ask whether international warranty applies in your home country.",
                    "确认在你常住国家或地区是否支持国际保修。"
                ),
            ]
        case .general:
            return []
        }
    }
}

enum LioShopSpecKey: String, CaseIterable, Identifiable, Sendable {
    case brand
    case model
    case variant
    case capacity
    case accessories

    var id: String { rawValue }

    /// All four fields must be filled AND explicitly marked `.matched` before `.sameSpecCandidate` is allowed.
    static let requiredForSameSpec: [LioShopSpecKey] = [.brand, .model, .variant, .capacity]

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .brand: language.text("Brand", "品牌")
        case .model: language.text("Model / SKU", "型号 / 货号")
        case .variant: language.text("Edition / region", "版本 / 地区")
        case .capacity: language.text("Capacity / quantity", "容量 / 数量")
        case .accessories: language.text("Accessories", "配件")
        }
    }

    func placeholder(_ language: LioLanguage) -> String {
        switch self {
        case .brand: language.text("e.g. Sony", "如 索尼 / Sony")
        case .model: language.text("e.g. WH-1000XM5", "如 WH-1000XM5")
        case .variant: language.text("e.g. Mainland CN edition", "如 国行 / 港版")
        case .capacity: language.text("e.g. 256GB or 100g", "如 256GB 或 100g")
        case .accessories: language.text("e.g. Charger, case", "如 充电器、包装盒")
        }
    }
}

enum LioShopSpecMatch: Equatable, Sendable, CaseIterable, Identifiable {
    case matched
    case mismatched
    case unknown

    var id: Self { self }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .matched: language.text("Match", "一致")
        case .mismatched: language.text("Different", "不符")
        case .unknown: language.text("Not confirmed", "未确认")
        }
    }
}

enum LioShopTriState: Equatable, Sendable, CaseIterable, Identifiable {
    case yes
    case no
    case unknown

    var id: Self { self }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .yes: language.text("Yes", "是")
        case .no: language.text("No", "否")
        case .unknown: language.text("Not confirmed", "未确认")
        }
    }
}

enum LioShopSubpanel: String, CaseIterable, Identifiable, Sendable {
    case details
    case compare
    case gift

    var id: String { rawValue }

    func title(_ language: LioLanguage) -> String {
        switch self {
        case .details: language.text("Specs", "规格")
        case .compare: language.text("Compare", "对照")
        case .gift: language.text("Gifts", "挑礼物")
        }
    }
}

/// Read-only check between the traveller's departure day and an estimated shipping arrival day.
enum LioShopDepartureCheck: Equatable, Sendable {
    case fitsBeforeDeparture(daysBuffer: Int)
    case arrivesOnDepartureDay
    case afterDeparture(daysLate: Int)
    case arrivalDatePassed
    case missingDepartureDate
    case missingArrivalDate

    var isTimely: Bool {
        if case .fitsBeforeDeparture(let buffer) = self {
            return buffer >= 1
        }
        return false
    }

    static func evaluate(
        departureDay: LioArrivalDay?,
        estimatedArrivalDay: LioArrivalDay?,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioShopDepartureCheck {
        guard let departureDay else { return .missingDepartureDate }
        guard let estimatedArrivalDay else { return .missingArrivalDate }
        if estimatedArrivalDay < today {
            return .arrivalDatePassed
        }
        let deltaDays = Self.calendarDays(from: estimatedArrivalDay, to: departureDay)
        if deltaDays < 0 {
            return .afterDeparture(daysLate: -deltaDays)
        }
        if deltaDays == 0 {
            return .arrivesOnDepartureDay
        }
        return .fitsBeforeDeparture(daysBuffer: deltaDays)
    }

    func message(_ language: LioLanguage) -> String {
        switch self {
        case .fitsBeforeDeparture(let days):
            language.text(
                "Estimated arrival is \(days) day(s) before departure.",
                "预计收货时间比离境早 \(days) 天。"
            )
        case .arrivesOnDepartureDay:
            language.text(
                "Estimated arrival falls on your departure day — leave extra margin or buy in store.",
                "预计收货当天就是离境日，时间紧张，请预留缓冲或直接店内确认。"
            )
        case .afterDeparture(let daysLate):
            language.text(
                "Estimated arrival is \(daysLate) day(s) after departure.",
                "预计收货时间晚于离境 \(daysLate) 天。"
            )
        case .arrivalDatePassed:
            language.text(
                "That estimated arrival date is in the past. Please update it before deciding.",
                "所选预计收货日期早于今天，请重新确认日期。"
            )
        case .missingDepartureDate:
            language.text(
                "Departure date isn’t set yet — confirm timing manually before ordering online.",
                "当前未设置离境日期，网购前请自行确认收货时间。"
            )
        case .missingArrivalDate:
            language.text(
                "No estimated arrival date entered yet.",
                "尚未填写预计收货日期。"
            )
        }
    }

    private static func calendarDays(from start: LioArrivalDay, to end: LioArrivalDay) -> Int {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0) ?? .gmt
        guard let d1 = calendar.date(from: DateComponents(year: start.year, month: start.month, day: start.day)),
              let d2 = calendar.date(from: DateComponents(year: end.year, month: end.month, day: end.day)) else {
            return 0
        }
        return calendar.dateComponents([.day], from: d1, to: d2).day ?? 0
    }
}

/// Pure in-memory shopping specification edited by the traveller.
/// Store quote CNY lives in `LioScanModeDraft.shopQuotedPriceText` as the single source of truth.
struct LioShopItemSpec: Equatable, Sendable {
    var category: LioShopCategory = .general
    var brand: String = ""
    var modelOrSKU: String = ""
    var variantOrRegion: String = ""
    var capacityOrQty: String = ""
    var accessories: String = ""
    var referencePriceText: String = "" {
        didSet {
            if referencePriceText.count > LioMenuSubtotal.maxPriceTextLength {
                referencePriceText = String(referencePriceText.prefix(LioMenuSubtotal.maxPriceTextLength))
            }
        }
    }
    var referenceSourceNote: String = "" {
        didSet {
            if referenceSourceNote.count > 120 {
                referenceSourceNote = String(referenceSourceNote.prefix(120))
            }
        }
    }
    var displayCurrency: LioCurrencyRates.Currency = .usd
    var taxIncluded: LioShopTriState = .unknown
    var internationalWarranty: LioShopTriState = .unknown
    var officialInvoiceAvailable: LioShopTriState = .unknown
    var returnPolicyNote: String = "" {
        didSet {
            if returnPolicyNote.count > 160 {
                returnPolicyNote = String(returnPolicyNote.prefix(160))
            }
        }
    }
    var estimatedArrivalDay: LioArrivalDay?
    var specMatches: [LioShopSpecKey: LioShopSpecMatch] = [:]

    var referencePriceCNY: Decimal? {
        LioMenuSubtotal.parseCNYPrice(referencePriceText)
    }

    func value(for key: LioShopSpecKey) -> String {
        switch key {
        case .brand: brand
        case .model: modelOrSKU
        case .variant: variantOrRegion
        case .capacity: capacityOrQty
        case .accessories: accessories
        }
    }

    mutating func setValue(_ raw: String, for key: LioShopSpecKey, trimWhitespace: Bool = true) {
        let clamped = LioShopKeywords.sanitizeField(raw, maxLength: 64, trimWhitespace: trimWhitespace)
        switch key {
        case .brand: brand = clamped
        case .model: modelOrSKU = clamped
        case .variant: variantOrRegion = clamped
        case .capacity: capacityOrQty = clamped
        case .accessories: accessories = clamped
        }
    }

    func match(for key: LioShopSpecKey) -> LioShopSpecMatch {
        specMatches[key] ?? .unknown
    }

    mutating func setMatch(_ state: LioShopSpecMatch, for key: LioShopSpecKey) {
        specMatches[key] = state
    }

    var itemDisplayLabel: String {
        let parts = [
            LioShopKeywords.sanitizeField(brand, maxLength: 32),
            LioShopKeywords.sanitizeField(modelOrSKU, maxLength: 32),
            LioShopKeywords.sanitizeField(variantOrRegion, maxLength: 24),
            LioShopKeywords.sanitizeField(capacityOrQty, maxLength: 24),
        ].filter { !$0.isEmpty }
        return parts.joined(separator: " ")
    }

    /// Reuses `LioCurrencyRates.convert` without inventing exchange rates offline.
    func convertedAmount(for amountCNY: Decimal?, using rates: LioCurrencyRates?) -> Decimal? {
        guard let amountCNY, let rates, displayCurrency != .cny else { return nil }
        return rates.convert(amountCNY, from: .cny, to: displayCurrency)
    }

    /// Reuses `LioCurrencyEntry` to derive formatted target currency text from a CNY quote.
    func formattedConvertedQuote(
        quotedPriceCNY: Decimal?,
        using rates: LioCurrencyRates?,
        locale: Locale = Locale(identifier: "en_US_POSIX")
    ) -> String? {
        guard let quotedPriceCNY, let rates, displayCurrency != .cny else { return nil }
        let entry = LioCurrencyEntry(active: .origin, text: LioCurrencyEntry.text(for: quotedPriceCNY, locale: locale))
        guard let derived = entry.derivedText(rates: rates, origin: .cny, destination: displayCurrency, locale: locale) else {
            return nil
        }
        return "\(displayCurrency.rawValue) \(derived)"
    }
}

/// Deterministic specification & quote comparison outcome.
/// Rules:
/// - Missing or unconfirmed key specs (`brand`, `model`, `variant`, `capacity`) never become `.sameSpecCandidate`.
/// - Price differences are strictly neutral and never assert fraud or overcharging.
/// - Craft/tea/jade/luxury categories surface objective checkpoints only (no authentication or appraisal).
struct LioShopCompareOutcome: Equatable, Sendable {
    enum Verdict: Equatable, Sendable {
        case sameSpecCandidate
        case similarOnly
        case insufficientInfo
    }

    enum PriceRelation: Equatable, Sendable {
        case higher
        case lower
        case equal
    }

    struct PriceComparison: Equatable, Sendable {
        let storeCNY: Decimal
        let referenceCNY: Decimal
        /// `storeCNY - referenceCNY`.
        let deltaCNY: Decimal
        let relation: PriceRelation

        func message(_ language: LioLanguage) -> String {
            let storeText = LioMenuSubtotal.formatCNY(storeCNY)
            let refText = LioMenuSubtotal.formatCNY(referenceCNY)
            switch relation {
            case .higher:
                let diff = LioMenuSubtotal.formatCNY(deltaCNY)
                return language.text(
                    "Store quote (\(storeText)) is \(diff) higher than your reference sample (\(refText)). Review edition, warranty, tax, and departure timing before deciding.",
                    "店内报价（\(storeText)）比你录入的参考样本（\(refText)）高 \(diff)。建议先核对版本、保修、税费与离境前收货时间。"
                )
            case .lower:
                let diff = LioMenuSubtotal.formatCNY(-deltaCNY)
                return language.text(
                    "Store quote (\(storeText)) is \(diff) lower than your reference sample (\(refText)). Double-check exact specs, accessories, tax, and invoice terms.",
                    "店内报价（\(storeText)）比你录入的参考样本（\(refText)）低 \(diff)。请继续核对规格、配件、税费与发票条款。"
                )
            case .equal:
                return language.text(
                    "Store quote matches your reference sample (\(storeText)). Check warranty, tax, and return terms.",
                    "店内报价与你录入的参考样本一致（\(storeText)）。请确认保修、税费与退换规则。"
                )
            }
        }
    }

    let category: LioShopCategory
    let verdict: Verdict
    let missingOrUnconfirmedSpecs: [LioShopSpecKey]
    let mismatchedSpecs: [LioShopSpecKey]
    let priceComparison: PriceComparison?
    let departureCheck: LioShopDepartureCheck

    static func evaluate(
        _ spec: LioShopItemSpec,
        quotedPriceCNY: Decimal?,
        departureDay: LioArrivalDay?,
        today: LioArrivalDay = LioArrivalDay(date: .now)
    ) -> LioShopCompareOutcome {
        var missingOrUnconfirmed: [LioShopSpecKey] = []
        var mismatched: [LioShopSpecKey] = []

        for key in LioShopSpecKey.requiredForSameSpec {
            let text = LioShopKeywords.sanitizeField(spec.value(for: key), maxLength: 64)
            let match = spec.match(for: key)
            if match == .mismatched {
                mismatched.append(key)
            } else if text.isEmpty || match == .unknown {
                missingOrUnconfirmed.append(key)
            }
        }

        if spec.match(for: .accessories) == .mismatched {
            mismatched.append(.accessories)
        }

        let verdict: Verdict
        if !mismatched.isEmpty {
            verdict = .similarOnly
        } else if !missingOrUnconfirmed.isEmpty {
            verdict = .insufficientInfo
        } else {
            verdict = .sameSpecCandidate
        }

        let priceComparison: PriceComparison?
        if let storeCNY = quotedPriceCNY, let refCNY = spec.referencePriceCNY {
            let delta = storeCNY - refCNY
            let relation: PriceRelation = delta > 0 ? .higher : (delta < 0 ? .lower : .equal)
            priceComparison = PriceComparison(storeCNY: storeCNY, referenceCNY: refCNY, deltaCNY: delta, relation: relation)
        } else {
            priceComparison = nil
        }

        let departureCheck = LioShopDepartureCheck.evaluate(
            departureDay: departureDay,
            estimatedArrivalDay: spec.estimatedArrivalDay,
            today: today
        )

        return LioShopCompareOutcome(
            category: spec.category,
            verdict: verdict,
            missingOrUnconfirmedSpecs: missingOrUnconfirmed,
            mismatchedSpecs: mismatched,
            priceComparison: priceComparison,
            departureCheck: departureCheck
        )
    }

    func verdictTitle(_ language: LioLanguage) -> String {
        switch verdict {
        case .sameSpecCandidate:
            language.text("Same specs (check details)", "同规格参考项（请再核对条款）")
        case .similarOnly:
            language.text("Similar item only — specs differ", "仅作相似款参考（规格有差异）")
        case .insufficientInfo:
            language.text("More details needed — not marked same item", "信息不足，不标为同款")
        }
    }

    func verdictSummary(_ language: LioLanguage) -> String {
        switch verdict {
        case .sameSpecCandidate:
            return language.text(
                "All four key specs are filled and marked matching against your reference screenshot. Still confirm tax, warranty, invoice, and return rules in store.",
                "品牌、型号、版本、容量四项关键规格已填写且与参考截图一致；仍请在现场确认税费、保修、发票与退换规则。"
            )
        case .similarOnly:
            let names = mismatchedSpecs.map { $0.title(language) }.joined(separator: language.text(", ", "、"))
            return language.text(
                "Differences found in: \(names). Compare specs and accessories separately instead of treating these as the same item.",
                "以下项目存在差异：\(names)。请勿按同款比较价格。"
            )
        case .insufficientInfo:
            let names = missingOrUnconfirmedSpecs.map { $0.title(language) }.joined(separator: language.text(", ", "、"))
            return language.text(
                "Still missing or not confirmed: \(names). Items with incomplete specs are never marked as the same model.",
                "以下关键规格仍为空或未确认：\(names)。关键规格不全时不会标记为同款。"
            )
        }
    }

    func authenticityCheckpoints(_ language: LioLanguage) -> [String] {
        category.objectiveCheckpoints(language)
    }

    func reviewReminders(_ language: LioLanguage) -> [String] {
        var reminders: [String] = []
        if let priceComparison {
            reminders.append(priceComparison.message(language))
        }
        reminders.append(departureCheck.message(language))
        reminders.append(contentsOf: authenticityCheckpoints(language))
        return reminders
    }
}

/// Gate helper for jumping from the Shop staff inquiry card to Face to Face.
/// Only returns `true` (allowing the caller to dismiss the inquiry sheet) when the feature gate allows opening
/// AND the router accepts the route.
enum LioShopFaceToFaceAction {
    static func perform(
        canOpen: () -> Bool,
        openRoute: () -> Bool
    ) -> Bool {
        guard canOpen() else { return false }
        return openRoute()
    }
}

/// Builds a large-Chinese store-staff inquiry card for `LioShowCardSheet`.
enum LioShopInquiryCard {
    static func content(
        spec: LioShopItemSpec,
        quotedPriceCNY: Decimal?,
        barcodes: [String] = []
    ) -> LioShowCardContent {
        var leadParts: [String] = []
        let label = spec.itemDisplayLabel
        if !label.isEmpty {
            leadParts.append(label)
        } else if let code = barcodes.first.map({ LioShopKeywords.sanitizeField($0, maxLength: 32) }), !code.isEmpty {
            leadParts.append("条码 \(code)")
        }
        if let quotedPriceCNY {
            leadParts.append("报价 \(LioMenuSubtotal.formatCNY(quotedPriceCNY))")
        }

        let questionsZH = [
            "1. 是否有官方小票或正规发票？",
            "2. 这个价格是否含税？能否办理退税？",
            "3. 是否支持国际保修或官方保修？",
            "4. 退换货期限和条件是什么？",
        ]
        let englishLines = [
            "1. Is an official sales slip or formal invoice included?",
            "2. Does this price include tax, and is tax refund available?",
            "3. Does it include international or official warranty?",
            "4. What are the return and exchange rules and time limits?",
        ]

        return LioShowCardContent(
            leadZH: leadParts.isEmpty ? "您好，我想确认这件商品：" : "您好，我想确认：\(leadParts.joined(separator: " · "))",
            mainZH: "请问以下四项怎么算？",
            detailsZH: questionsZH,
            english: englishLines,
            noteZH: "仅供现场沟通确认，不含真伪判断或估价信息。",
            noteEN: "For in-store questions only — no authenticity or appraisal claims.",
            presentation: .general
        )
    }
}

/// Single OCR line extracted on device. Always starts unconfirmed until the traveller taps to apply or edit.
struct LioShopOCRLine: Identifiable, Equatable, Sendable {
    let id: Int
    let text: String
    let suggestedField: LioShopSpecKey?
    var isConfirmed: Bool

    init(id: Int, text: String, suggestedField: LioShopSpecKey? = nil, isConfirmed: Bool = false) {
        self.id = id
        self.text = text
        self.suggestedField = suggestedField
        self.isConfirmed = isConfirmed
    }
}

/// Session-only gift request (never saved to Lio memory or dietary/allergy profiles).
struct LioShopGiftRequest: Equatable, Sendable {
    enum RecipientRelation: String, CaseIterable, Identifiable, Sendable {
        case parents
        case partner
        case friend
        case colleague
        case child
        case host

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .parents: language.text("Parents", "父母")
            case .partner: language.text("Partner", "伴侣")
            case .friend: language.text("Friend", "朋友")
            case .colleague: language.text("Colleague", "同事")
            case .child: language.text("Child", "孩子")
            case .host: language.text("Host", "东道主 / 长辈")
            }
        }
    }

    enum BudgetBand: String, CaseIterable, Identifiable, Sendable {
        case under100
        case from100To300
        case from300To800
        case over800

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .under100: language.text("Under ¥100", "¥100 以内")
            case .from100To300: language.text("¥100–¥300", "¥100–¥300")
            case .from300To800: language.text("¥300–¥800", "¥300–¥800")
            case .over800: language.text("Over ¥800", "¥800 以上")
            }
        }
    }

    enum LuggageConstraint: String, CaseIterable, Identifiable, Sendable {
        case carryOnOnly
        case checkedBagAllowed
        case fragileSensitive
        case noLiquids
        case lightweightOnly

        var id: String { rawValue }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .carryOnOnly: language.text("Carry-on only", "仅手提登机")
            case .checkedBagAllowed: language.text("Checked bag OK", "可托运")
            case .fragileSensitive: language.text("Avoid fragile items", "避开易碎")
            case .noLiquids: language.text("No liquids", "不含液体")
            case .lightweightOnly: language.text("Lightweight", "轻便优先")
            }
        }
    }

    var relation: RecipientRelation = .friend
    var budget: BudgetBand = .from100To300
    var constraints: Set<LuggageConstraint> = [.carryOnOnly]

    var avoidsLiquids: Bool {
        constraints.contains(.carryOnOnly) || constraints.contains(.noLiquids)
    }

    var avoidsFragile: Bool {
        constraints.contains(.fragileSensitive)
    }

    var prefersLightweight: Bool {
        constraints.contains(.lightweightOnly) || constraints.contains(.carryOnOnly)
    }
}

struct LioShopGiftSuggestion: Equatable, Sendable {
    let titleEN: String
    let titleZH: String
    let whyEN: String
    let whyZH: String
    let tradeoffEN: String
    let tradeoffZH: String
    let packingNoteEN: String
    let packingNoteZH: String
    let budgetHintEN: String
    let budgetHintZH: String
    let containsLiquid: Bool
    let isFragile: Bool

    func title(_ language: LioLanguage) -> String { language.text(titleEN, titleZH) }
    func why(_ language: LioLanguage) -> String { language.text(whyEN, whyZH) }
    func tradeoff(_ language: LioLanguage) -> String { language.text(tradeoffEN, tradeoffZH) }
    func packingNote(_ language: LioLanguage) -> String { language.text(packingNoteEN, packingNoteZH) }
    func budgetHint(_ language: LioLanguage) -> String { language.text(budgetHintEN, budgetHintZH) }
}

struct LioShopGiftPlan: Equatable, Sendable {
    let primary: LioShopGiftSuggestion
    let alternative: LioShopGiftSuggestion

    static func privacyNotice(_ language: LioLanguage) -> String {
        language.text(
            "For this session only — not saved to Lio memory or dietary notes.",
            "仅限当次参考，不会保存到 Lio 记忆或饮食过敏档案。"
        )
    }
}

/// Pure on-device rule engine returning 1 primary option + 1 distinct-tradeoff alternative.
enum LioShopGiftRecommender {
    static func suggest(for request: LioShopGiftRequest) -> LioShopGiftPlan {
        let primary = primarySuggestion(for: request)
        let alternative = alternativeSuggestion(for: request, avoidingTitle: primary.titleZH)
        return LioShopGiftPlan(primary: primary, alternative: alternative)
    }

    private static func primarySuggestion(for request: LioShopGiftRequest) -> LioShopGiftSuggestion {
        let budgetLabel = request.budget.title(.english)
        let budgetLabelZH = request.budget.title(.chinese)
        switch request.relation {
        case .parents, .host:
            if request.budget == .under100 {
                return LioShopGiftSuggestion(
                    titleEN: "Tin-boxed loose-leaf tea (dry)",
                    titleZH: "铁罐装干茶（小罐装）",
                    whyEN: "Easy to share and has clear production date and net-weight labels.",
                    whyZH: "便于长辈日常泡饮，包装通常清晰标注产地、净含量与生产日期。",
                    tradeoffEN: "Compact tin feels modest compared with larger gift sets.",
                    tradeoffZH: "小罐包装相对朴素，礼盒感弱于大套盒。",
                    packingNoteEN: "Dry solid — fits carry-on and checked bags. Check label for weight.",
                    packingNoteZH: "干态固体，手提或托运都稳妥，注意查看净含量标签。",
                    budgetHintEN: budgetLabel,
                    budgetHintZH: budgetLabelZH,
                    containsLiquid: false,
                    isFragile: false
                )
            }
            return LioShopGiftSuggestion(
                titleEN: "Silk blend scarf (care-labelled)",
                titleZH: "带成分标牌的丝巾 / 披肩",
                whyEN: "Lightweight, non-liquid, and suits formal gifting when fabric content is clearly labelled.",
                whyZH: "轻便不含液体，查看面料成分与洗护标牌后适合送给父母或长辈。",
                tradeoffEN: "Colour preferences vary — choose neutral tones and ask about exchange terms.",
                tradeoffZH: "花色偏好因人而异，建议选中性色并确认退换规则。",
                packingNoteEN: "Soft, non-fragile, easy to fold flat in a carry-on.",
                packingNoteZH: "柔软不易碎，折叠后很适合放进随身包。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        case .partner:
            return LioShopGiftSuggestion(
                titleEN: "Embroidered silk pouch or scarf",
                titleZH: "刺绣真丝小包或围巾",
                whyEN: "Compact keepsake with clear textile labels and no liquid restriction.",
                whyZH: "便携且具纪念感，查看织物成分标牌即可，无液体携带限制。",
                tradeoffEN: "More personal style risk than shareable food gifts.",
                tradeoffZH: "相比共享茶点更偏个人审美，需提前留意对方常用风格。",
                packingNoteEN: "Flat, non-fragile, fits carry-on easily.",
                packingNoteZH: "扁平不易碎，适合手提行李。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        case .colleague:
            return LioShopGiftSuggestion(
                titleEN: "Individually wrapped tea bags or dry biscuits",
                titleZH: "独立小包茶叶或干式茶点",
                whyEN: "Easy to divide at the office; pick packs with full ingredient and date labels.",
                whyZH: "方便在办公室分享，挑选配料表与保质期标注清晰的产品。",
                tradeoffEN: "Takes more bag volume than small stationery sets.",
                tradeoffZH: "相比文创书签占包体积更大。",
                packingNoteEN: "Dry solid — avoid crushing thin biscuit boxes in soft bags.",
                packingNoteZH: "干态固体，软包携带时注意盒身防压。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        case .child:
            return LioShopGiftSuggestion(
                titleEN: "Illustrated museum stationery & sticker set",
                titleZH: "博物馆插画文具 / 贴纸套装",
                whyEN: "Playful, lightweight, non-liquid, and age-label friendly.",
                whyZH: "趣味性强、轻便不含液体，购买前查看适用年龄标签即可。",
                tradeoffEN: "Less durable than plush toys for very young children.",
                tradeoffZH: "对低龄儿童而言不如毛绒玩具耐玩。",
                packingNoteEN: "Flat and non-fragile for carry-on or backpack.",
                packingNoteZH: "平整不易碎，可随身携带。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        case .friend:
            return LioShopGiftSuggestion(
                titleEN: "Enamel pin or metal bookmark set",
                titleZH: "金属书签或珐琅徽章礼盒",
                whyEN: "Light, durable, and easy to pick by city theme.",
                whyZH: "轻便耐用，可按城市主题挑选，不容易撞款。",
                tradeoffEN: "Display keepsake rather than an everyday consumable.",
                tradeoffZH: "更偏纪念收藏，实用消耗属性不如茶点。",
                packingNoteEN: "Solid, non-liquid, non-fragile; compact in carry-on.",
                packingNoteZH: "固体无液体且不易碎，非常省空间。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        }
    }

    private static func alternativeSuggestion(
        for request: LioShopGiftRequest,
        avoidingTitle: String
    ) -> LioShopGiftSuggestion {
        let budgetLabel = request.budget.title(.english)
        let budgetLabelZH = request.budget.title(.chinese)

        if !request.avoidsFragile && !request.prefersLightweight && request.budget != .under100 {
            let ceramic = LioShopGiftSuggestion(
                titleEN: "Hand-painted ceramic teacup (boxed)",
                titleZH: "彩绘陶瓷茶杯（礼盒装）",
                whyEN: "Strong visual craft presence when you have checked luggage room and padded packaging.",
                whyZH: "在可托运且有防震包装的情况下，仪式感与陈列感更强。",
                tradeoffEN: "Heavier and fragile — requires padded wrapping in checked baggage.",
                tradeoffZH: "较重且易碎，需要仔细防震包裹后再携带或托运。",
                packingNoteEN: "Fragile item: request foam box and keep away from hard bag edges.",
                packingNoteZH: "易碎品：建议要求泡沫盒包装，避免贴近箱壁。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: true
            )
            if ceramic.titleZH != avoidingTitle { return ceramic }
        }

        if request.relation == .child {
            return LioShopGiftSuggestion(
                titleEN: "Panda or zodiac soft plush keychain",
                titleZH: "熊猫或生肖毛绒挂件",
                whyEN: "Durable for play and easy to clip onto a backpack.",
                whyZH: "耐揉耐拿，可直接挂在书包上日常使用。",
                tradeoffEN: "Slightly bulkier than flat sticker sets.",
                tradeoffZH: "比平面贴纸更蓬松，占一定行李空间。",
                packingNoteEN: "Soft, non-fragile, non-liquid — safe in carry-on.",
                packingNoteZH: "柔软不易碎且不含液体，可直接随身携带。",
                budgetHintEN: budgetLabel,
                budgetHintZH: budgetLabelZH,
                containsLiquid: false,
                isFragile: false
            )
        }

        let tote = LioShopGiftSuggestion(
            titleEN: "Canvas museum tote bag",
            titleZH: "博物馆帆布托特包",
            whyEN: "Practical for daily errands, foldable, and non-fragile across any luggage setup.",
            whyZH: "日常实用、可折叠且完全不易碎，几乎不挑行李方式。",
            tradeoffEN: "More casual look than boxed tea or silk keepsakes.",
            tradeoffZH: "风格偏休闲，正式礼赠感弱于丝巾或礼盒茶。",
            packingNoteEN: "Wash-labelled fabric, flat and lightweight for carry-on.",
            packingNoteZH: "看清洗涤说明即可，折叠后轻便省空间。",
            budgetHintEN: budgetLabel,
            budgetHintZH: budgetLabelZH,
            containsLiquid: false,
            isFragile: false
        )
        if tote.titleZH != avoidingTitle { return tote }

        return LioShopGiftSuggestion(
            titleEN: "Sealed dry flower or oolong tea pouch",
            titleZH: "密封袋装花茶或乌龙干茶",
            whyEN: "Consumable alternative that avoids display clutter while staying dry and labelled.",
            whyZH: "偏向实用消耗品，不占摆放空间，购买前留意净含量与日期标签。",
            tradeoffEN: "Check the recipient’s caffeine preference before choosing.",
            tradeoffZH: "选购前留意收礼人是否习惯喝茶或对咖啡因敏感。",
            packingNoteEN: "Dry solid, no liquid, lightweight for carry-on.",
            packingNoteZH: "干态固体、无液体且轻便，手提托运均可。",
            budgetHintEN: budgetLabel,
            budgetHintZH: budgetLabelZH,
            containsLiquid: false,
            isFragile: false
        )
    }
}

/// Pure in-memory Shop state stored inside `LioScanModeDraft`.
/// Zero persistence: `LioScanSession.reset()` wipes every field, OCR line, reference screenshot, and gift state immediately.
struct LioShopDraft: Equatable, Sendable {
    var spec: LioShopItemSpec = .init()
    var ocrLines: [LioShopOCRLine] = []
    /// Optional 2nd reference screenshot picked from Photos for local side-by-side comparison. Never uploaded.
    var referenceImageData: Data?
    var giftRequest: LioShopGiftRequest = .init()
    var giftPlan: LioShopGiftPlan?
    var activeSubpanel: LioShopSubpanel = .details

    mutating func applyOCRLine(_ line: LioShopOCRLine, to key: LioShopSpecKey) {
        spec.setValue(line.text, for: key)
        if let index = ocrLines.firstIndex(where: { $0.id == line.id }) {
            ocrLines[index].isConfirmed = true
        }
        // User-selected OCR text still requires explicit comparison against screenshot 2 before matching.
        if spec.match(for: key) == .matched {
            spec.setMatch(.unknown, for: key)
        }
    }

    mutating func clearAll() {
        self = .init()
    }
}
