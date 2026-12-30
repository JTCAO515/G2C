import CryptoKit
import Foundation

/// Full 8-language localized text container (zero binary English/Chinese fallback).
public struct LioSurvivalBridgeText: Equatable, Hashable, Sendable {
    public let en: String
    public let zh: String
    public let fr: String
    public let ja: String
    public let ru: String
    public let es: String
    public let ko: String
    public let de: String

    public init(
        en: String,
        zh: String,
        fr: String,
        ja: String,
        ru: String,
        es: String,
        ko: String,
        de: String
    ) {
        self.en = en
        self.zh = zh
        self.fr = fr
        self.ja = ja
        self.ru = ru
        self.es = es
        self.ko = ko
        self.de = de
    }

    public func localized(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
    }
}

/// Fail-closed feature switches for Build 113-D (Super-App Survival Bridge, AI Lens Trio & Expense Pack).
/// All switches default strictly to `false` (off). Never reads or writes global preference storage.
public enum LioSurvivalBridgeFeature {
    public static let survivalBridgeSwitchKey = "CJ_SURVIVAL_BRIDGE_ENABLED"
    public static let aiLensTrioSwitchKey = "CJ_AI_LENS_TRIO_ENABLED"
    public static let expensePackSwitchKey = "CJ_COMMERCE_EXPENSE_PACK_ENABLED"
    public static let expensePackSKU = "g2c_expense_pack_en_v1"
    public static let expensePackAppleProductID = "space.go2china.app.expense.pack.v1"
    public static let expensePackPriceUSDMinor = 999

    private static func evaluateSwitch(infoValue: Any?, envValue: String?) -> Bool {
        let candidate: Any? = infoValue ?? envValue
        if let string = candidate as? String {
            let norm = string.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return norm == "on" || norm == "yes" || norm == "true" || norm == "1"
        }
        if let flag = candidate as? Bool {
            return flag
        }
        return false
    }

    public static func isSurvivalBridgeEnabled(
        infoValue: Any? = Bundle.main.infoDictionary?[survivalBridgeSwitchKey],
        envValue: String? = ProcessInfo.processInfo.environment[survivalBridgeSwitchKey]
    ) -> Bool {
        evaluateSwitch(infoValue: infoValue, envValue: envValue)
    }

    public static func isAILensTrioEnabled(
        infoValue: Any? = Bundle.main.infoDictionary?[aiLensTrioSwitchKey],
        envValue: String? = ProcessInfo.processInfo.environment[aiLensTrioSwitchKey]
    ) -> Bool {
        evaluateSwitch(infoValue: infoValue, envValue: envValue)
    }

    public static func isExpensePackEnabled(
        infoValue: Any? = Bundle.main.infoDictionary?[expensePackSwitchKey],
        envValue: String? = ProcessInfo.processInfo.environment[expensePackSwitchKey]
    ) -> Bool {
        evaluateSwitch(infoValue: infoValue, envValue: envValue)
    }
}

// MARK: - Compliance & Safety Guards (Zero PII, Zero Counterfeit, Non-Clinical OTC, Apple 3.1.1)

public enum LioSurvivalBridgeComplianceGuard {
    private static let labeledBankOrIDRegex = try! NSRegularExpression(
        pattern: #"(?:银行卡(?:号|号码)?|储蓄卡号?|借记卡号?|信用卡号?|bank\s*(?:card|account)(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*(?:\d[ -]?){12,19}|(?:身份证(?:号|号码)?|居民身份证|national\s*id(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*[0-9]{15,18}[0-9Xx]?"#,
        options: [.caseInsensitive]
    )

    private static let counterfeitRegex = try! NSRegularExpression(
        pattern: #"高仿|超A|A货|仿牌|假货|山寨名牌|复刻表|水货假表|假冒品牌|三元里假货|\b(?:counterfeit|superfake|knock[\s-]?off|fake\s+luxury|replica\s+(?:watch|bag|shoes?|brand|designer)|1:1\s+replica|imitation\s+brand|bootleg\s+luxury)\b|contrefa[çc]on|fausse\s+marque|f[äa]lschung|偽ブランド|コピー品|짝퉁|이미테이션|подделк|контрафакт|falsificaci[oó]n"#,
        options: [.caseInsensitive]
    )

    private static let otcClinicalRedlineRegex = try! NSRegularExpression(
        pattern: #"您患有|你得了|确诊为|临床诊断|建议服用|推荐剂量|用药剂量建议|每次服用|每次吃\d+|每日\d+次|一日\d+次|包治百病|药到病除|治愈保证|\b(?:clinical\s+diagnosis|prescribe\s+you|take\s+\d+\s*(?:pills?|tablets?|capsules?|ml|mg)|recommended\s+(?:dose|dosage)|dosage\s+(?:advice|recommendation)|you\s+have\s+(?:pneumonia|flu|infection|covid|diabetes|hypertension)|guaranteed\s+cure)\b"#,
        options: [.caseInsensitive]
    )

    public static let forbiddenIOSSteeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/expense",
        "go2china.space/survival",
        "buy on web",
        "cheaper on web",
        "save on web",
        "web checkout",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "external checkout",
        "网页购买更便宜",
        "官网直充免苹果税",
        "网页端支付更省钱",
    ]

    private static let nmpaApprovalTokenRegex = try! NSRegularExpression(
        pattern: #"国药准字[A-Z][0-9]{8}"#,
        options: []
    )

    private static let personalIdentityLiveCategories: Set<LioLiveActivityPrivacyGuard.PIICategory> = [
        .nationalID,
        .paymentCard,
        .phoneNumber,
        .emailAddress,
        .passportNumber,
    ]

    private static let expenseLiveCategories: Set<LioLiveActivityPrivacyGuard.PIICategory> = [
        .nationalID,
        .paymentCard,
        .phoneNumber,
        .emailAddress,
        .passportNumber,
        .hotelRoom,
    ]

    /// Strict PII check for structured expense fields: blocks PRC IDs, passports, Luhn & labeled bank cards,
    /// CVVs, phone numbers, email addresses, and hotel room numbers without false-positiving on food/medical nouns.
    public static func containsForbiddenPII(_ raw: String) -> Bool {
        let variants = LioStrictPIIScanner.normalizedVariants(for: raw)
        guard !variants.isEmpty else { return false }
        for variant in variants {
            if LioWalletPIIGuard.containsForbiddenPII(in: variant, forbidRoomNumber: true) {
                return true
            }
            let liveMatches = LioLiveActivityPrivacyGuard.matchedCategories(in: variant)
            if liveMatches.contains(where: { expenseLiveCategories.contains($0) }) {
                return true
            }
            let range = NSRange(variant.startIndex..<variant.endIndex, in: variant)
            if labeledBankOrIDRegex.firstMatch(in: variant, options: [], range: range) != nil {
                return true
            }
        }
        return false
    }

    /// Strict PII check for local OCR text (menus, table-QR screens, OTC packaging, trade labels):
    /// blocks PRC IDs, passports, bank cards, CVVs, phone numbers, and emails while preserving NMPA
    /// drug approval tokens (`国药准字H10900089`) and non-PII food/OTC label wording.
    public static func containsOCRPersonalPII(_ raw: String) -> Bool {
        let strippedNMPA = nmpaApprovalTokenRegex.stringByReplacingMatches(
            in: raw,
            options: [],
            range: NSRange(raw.startIndex..<raw.endIndex, in: raw),
            withTemplate: " "
        )
        let variants = LioStrictPIIScanner.normalizedVariants(for: strippedNMPA)
        guard !variants.isEmpty else { return false }
        for variant in variants {
            if LioWalletPIIGuard.containsForbiddenPII(in: variant, forbidRoomNumber: false) {
                return true
            }
            let liveMatches = LioLiveActivityPrivacyGuard.matchedCategories(in: variant)
            if liveMatches.contains(where: { personalIdentityLiveCategories.contains($0) }) {
                return true
            }
            let range = NSRange(variant.startIndex..<variant.endIndex, in: variant)
            if labeledBankOrIDRegex.firstMatch(in: variant, options: [], range: range) != nil {
                return true
            }
        }
        return false
    }

    public static func containsCounterfeitTerm(_ raw: String) -> Bool {
        let range = NSRange(raw.startIndex..<raw.endIndex, in: raw)
        return counterfeitRegex.firstMatch(in: raw, options: [], range: range) != nil
    }

    public static func containsOTCClinicalRedline(_ raw: String) -> Bool {
        let range = NSRange(raw.startIndex..<raw.endIndex, in: raw)
        return otcClinicalRedlineRegex.firstMatch(in: raw, options: [], range: range) != nil
    }

    public static func containsIOSWebSteering(_ raw: String) -> Bool {
        let lower = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return forbiddenIOSSteeringTerms.contains { lower.contains($0) }
    }
}

// MARK: - Super-App Table-QR Glossary & BrightFace Allergen Card

public enum LioTableQRCategory: String, CaseIterable, Identifiable, Hashable, Sendable {
    case diningMode
    case spiceFlavor
    case iceSugar
    case dietaryExclusion
    case checkoutAction
    case serviceInvoice

    public var id: String { rawValue }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .diningMode:
            return language.pick(
                en: "Dine-in / Go",
                zh: "堂食与外带",
                fr: "Sur place / Emporter",
                ja: "店内・持ち帰り",
                ru: "В зале / С собой",
                es: "Local / Llevar",
                ko: "매장 / 포장",
                de: "Vor Ort / Mitnehmen"
            )
        case .spiceFlavor:
            return language.pick(
                en: "Spice Level",
                zh: "辣度选择",
                fr: "Niveau d’épice",
                ja: "辛さ調整",
                ru: "Острота",
                es: "Nivel picante",
                ko: "맵기 조절",
                de: "Schärfegrad"
            )
        case .iceSugar:
            return language.pick(
                en: "Ice & Sugar",
                zh: "冰度与甜度",
                fr: "Glace & Sucre",
                ja: "氷・甘さ",
                ru: "Лёд и сахар",
                es: "Hielo y azúcar",
                ko: "얼음·당도",
                de: "Eis & Zucker"
            )
        case .dietaryExclusion:
            return language.pick(
                en: "Exclusions",
                zh: "忌口备注",
                fr: "Ingrédients exclus",
                ja: "抜き指定",
                ru: "Исключения",
                es: "Sin ingredientes",
                ko: "재료 제외",
                de: "Ausschlüsse"
            )
        case .checkoutAction:
            return language.pick(
                en: "Order & Pay",
                zh: "下单与结账",
                fr: "Commander & Payer",
                ja: "注文・会計",
                ru: "Заказ и оплата",
                es: "Pedir y pagar",
                ko: "주문·결제",
                de: "Bestellen & Zahlen"
            )
        case .serviceInvoice:
            return language.pick(
                en: "Staff & Fapiao",
                zh: "呼叫与发票",
                fr: "Service & Facture",
                ja: "呼出・発票",
                ru: "Персонал и счёт",
                es: "Personal y factura",
                ko: "호출·영수증",
                de: "Service & Beleg"
            )
        }
    }
}

public struct LioTableQRGlossaryItem: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let category: LioTableQRCategory
    public let zhLabel: String
    public let aliasesZH: [String]
    public let pinyin: String
    public let meaning: LioSurvivalBridgeText
    public let actionTip: LioSurvivalBridgeText

    public init(
        id: String,
        category: LioTableQRCategory,
        zhLabel: String,
        aliasesZH: [String],
        pinyin: String,
        meaning: LioSurvivalBridgeText,
        actionTip: LioSurvivalBridgeText
    ) {
        self.id = id
        self.category = category
        self.zhLabel = zhLabel
        self.aliasesZH = aliasesZH
        self.pinyin = pinyin
        self.meaning = meaning
        self.actionTip = actionTip
    }
}

public struct LioTableQRMatchResult: Equatable, Sendable {
    public let matchedControls: [LioTableQRGlossaryItem]
    public let rejectedForPII: Bool
}

public enum LioSurvivalDietaryPreference: String, CaseIterable, Identifiable, Hashable, Sendable {
    case noSpicy
    case halal
    case vegetarian
    case noCilantro

    public var id: String { rawValue }

    public var staffClauseZH: String {
        switch self {
        case .noSpicy: "不要放辣椒，一点辣都不要"
        case .halal: "我只吃清真食品，请不要放猪肉、猪油和酒"
        case .vegetarian: "我吃素，请不要放肉类、海鲜、肉汤和猪油"
        case .noCilantro: "请不要放香菜"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .noSpicy:
            return language.pick(
                en: "No chili at all",
                zh: "免辣（一点辣都不要）",
                fr: "Aucun piment",
                ja: "唐辛子なし（完全不辣）",
                ru: "Совсем без острого",
                es: "Nada de picante",
                ko: "고추 완전 빼기",
                de: "Gar kein Chili"
            )
        case .halal:
            return language.pick(
                en: "Halal only",
                zh: "清真饮食",
                fr: "Halal uniquement",
                ja: "ハラールのみ",
                ru: "Только халяль",
                es: "Solo halal",
                ko: "할랄 전용",
                de: "Nur Halal"
            )
        case .vegetarian:
            return language.pick(
                en: "Vegetarian",
                zh: "素食",
                fr: "Végétarien",
                ja: "ベジタリアン",
                ru: "Вегетарианское",
                es: "Vegetariano",
                ko: "채식",
                de: "Vegetarisch"
            )
        case .noCilantro:
            return language.pick(
                en: "No cilantro",
                zh: "不要香菜",
                fr: "Sans coriandre",
                ja: "パクチー抜き",
                ru: "Без кинзы",
                es: "Sin cilantro",
                ko: "고수 빼기",
                de: "Ohne Koriander"
            )
        }
    }
}

public struct LioBrightFaceAllergenCard: Equatable, Sendable {
    public let mainZH: String
    public let detailsZH: [String]
    public let brightFaceZH: String
    public let thankYouCount: Int
    public let allergenRawKeys: [String]
    public let dietary: [LioSurvivalDietaryPreference]
    public let travelerSummary: String
    public let crossContaminationDisclaimer: String
    public let allergenGuarantee: Bool

    internal func showCardContent(language: LioLanguage) -> LioShowCardContent {
        let englishSummary = LioSurvivalBridgeData.travelerSummary(
            allergenRawKeys: allergenRawKeys,
            dietary: dietary,
            language: .english
        )
        let useGloss = language != .english && language != .chinese
        return LioShowCardContent(
            leadZH: nil,
            mainZH: mainZH,
            detailsZH: detailsZH,
            english: [englishSummary],
            noteZH: "提示：后厨可能存在共用锅具或调料导致的交叉污染风险，请当面向店员确认。",
            noteEN: LioSurvivalBridgeCopy.crossContaminationDisclaimer(.english),
            presentation: .allergy,
            gloss: useGloss ? [travelerSummary] : [],
            glossLanguage: useGloss ? language : .english,
            noteLocalized: LioSurvivalBridgeCopy.crossContaminationDisclaimer(language)
        )
    }
}

// MARK: - AI Lens Trio Offline Workbench Models

public enum LioLensTrioMode: String, CaseIterable, Identifiable, Hashable, Sendable {
    case menuIngredients
    case otcPackaging
    case tradeBargainAnchor

    public var id: String { rawValue }

    public var symbolName: String {
        switch self {
        case .menuIngredients: "fork.knife.circle"
        case .otcPackaging: "cross.case.circle"
        case .tradeBargainAnchor: "tag.circle"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .menuIngredients:
            return language.pick(
                en: "Menu & Labels",
                zh: "菜单与配料",
                fr: "Menu & Ingrédients",
                ja: "メニュー・成分",
                ru: "Меню и состав",
                es: "Menú e ingredientes",
                ko: "메뉴·성분표",
                de: "Menü & Zutaten"
            )
        case .otcPackaging:
            return language.pick(
                en: "OTC Box",
                zh: "OTC 药盒字面译",
                fr: "Boîte OTC",
                ja: "OTC外箱訳",
                ru: "Упаковка OTC",
                es: "Caja OTC",
                ko: "OTC 포장 번역",
                de: "OTC-Packung"
            )
        case .tradeBargainAnchor:
            return language.pick(
                en: "Fair Price",
                zh: "正规议价锚点",
                fr: "Prix juste",
                ja: "正規価格目安",
                ru: "Ориентир цен",
                es: "Precio justo",
                ko: "정품 시세 기준",
                de: "Preisanker"
            )
        }
    }
}

public struct LioMenuAllergenMatch: Identifiable, Equatable, Sendable {
    public let id: String
    public let gb7718Code: String
    public let name: LioSurvivalBridgeText
    public let nameZH: String
    public let directMatches: [String]
    public let hiddenSauceMatches: [String]
    public let hiddenSauceNote: LioSurvivalBridgeText
}

public struct LioMenuLensResult: Equatable, Sendable {
    public let matches: [LioMenuAllergenMatch]
    public let crossContaminationDisclaimer: String
    public let allergenGuarantee: Bool
    public let blockedForPII: Bool
}

public struct LioOTCLiteralSection: Identifiable, Equatable, Sendable {
    public let id: String
    public let label: LioSurvivalBridgeText
    public let rawZHLines: [String]
}

public struct LioOTCLiteralHit: Identifiable, Equatable, Sendable {
    public var id: String { zh }
    public let zh: String
    public let enLiteral: String
}

public struct LioOTCLensResult: Equatable, Sendable {
    public let sections: [LioOTCLiteralSection]
    public let glossaryHits: [LioOTCLiteralHit]
    public let nonClinicalWarningZH: String
    public let nonClinicalWarning: String
    public let isLiteralTranslationOnly: Bool
    public let isClinicalDiagnosis: Bool
    public let isDosageAdvice: Bool
    public let blockedForClinicalRedline: Bool
    public let blockedForPII: Bool
}

public struct LioTradeBargainAnchor: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let zhName: String
    public let keywords: [String]
    public let title: LioSurvivalBridgeText
    public let retailMinCNY: Int
    public let retailMaxCNY: Int
    public let wholesaleMinCNY: Int
    public let wholesaleMaxCNY: Int
    public let qualityCheckpoints: LioSurvivalBridgeText
    public let bargainCardZH: String

    internal func showCardContent(language: LioLanguage) -> LioShowCardContent {
        let englishGloss = "Hello, what is your best net price for this legitimate item? Can you provide a formal sales voucher or invoice? Thank you."
        let localizedGloss = language.pick(
            en: englishGloss,
            zh: bargainCardZH,
            fr: "Bonjour, quel est votre meilleur prix net pour cet article authentique avec reçu officiel ? Merci.",
            ja: "すみません、こちらの正規品の実売最安値はいくらですか？正式な領収書や発票は出せますか？ありがとうございます。",
            ru: "Здравствуйте, какая минимальная честная цена на этот официальный товар с чеком? Спасибо.",
            es: "Hola, ¿cuál es tu mejor precio neto por este artículo legítimo con factura oficial? Gracias.",
            ko: "안녕하세요, 이 정품의 최저 실거래가가 얼마인가요? 정식 영수증 발급이 가능한가요? 감사합니다.",
            de: "Hallo, was ist Ihr bester Endpreis für diesen regulären Artikel mit offiziellem Beleg? Danke."
        )
        let useGloss = language != .english && language != .chinese
        return LioShowCardContent(
            leadZH: nil,
            mainZH: bargainCardZH,
            detailsZH: [],
            english: [englishGloss],
            noteZH: "仅限正规合规商品议价，拒绝任何假冒仿牌商品。",
            noteEN: LioSurvivalBridgeCopy.tradeAnchorDisclaimer(.english),
            presentation: .allergy,
            gloss: useGloss ? [localizedGloss] : [],
            glossLanguage: useGloss ? language : .english,
            noteLocalized: LioSurvivalBridgeCopy.tradeAnchorDisclaimer(language)
        )
    }
}

public struct LioTradeLensResult: Equatable, Sendable {
    public let anchors: [LioTradeBargainAnchor]
    public let matchedDirectly: Bool
    public let counterfeitBlocked: Bool
    public let blockedForPII: Bool
    public let disclaimer: String
}

// MARK: - English Business Travel Expense Pack (Concur / Expensify) & Protected File Exporter

public enum LioTravelInvoiceCategory: String, CaseIterable, Identifiable, Codable, Sendable {
    case eFapiao = "e_fapiao"
    case regularFapiao = "regular_fapiao"
    case specialFapiao = "special_fapiao"
    case nonTaxSummary = "non_tax_summary"

    public var id: String { rawValue }

    public var csvLabel: String {
        switch self {
        case .eFapiao: "Digital E-Fapiao (数电票)"
        case .regularFapiao: "General VAT Fapiao (普通发票)"
        case .specialFapiao: "Special VAT Fapiao (增值税专用发票)"
        case .nonTaxSummary: "Non-Tax Expense Summary (非税务报销凭证)"
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .eFapiao:
            return language.pick(
                en: "Digital E-Fapiao (数电票)",
                zh: "数电票（全电电子发票）",
                fr: "E-Fapiao numérique (数电票)",
                ja: "デジタル電子発票（数電票）",
                ru: "Цифровой эл. счёт (数电票)",
                es: "E-Fapiao digital (数电票)",
                ko: "디지털 전자 영수증 (수뎬퍄오)",
                de: "Digitales E-Fapiao (数电票)"
            )
        case .regularFapiao:
            return language.pick(
                en: "General VAT Fapiao (普通发票)",
                zh: "增值税普通发票",
                fr: "Facture TVA ordinaire (普通发票)",
                ja: "増値税普通発票（普通发票）",
                ru: "Обычный счёт НДС (普通发票)",
                es: "Factura IVA ordinaria (普通发票)",
                ko: "일반 부가가치세 영수증 (普通发票)",
                de: "Allgemeines MwSt.-Fapiao (普通发票)"
            )
        case .specialFapiao:
            return language.pick(
                en: "Special VAT Fapiao (增值税专用发票)",
                zh: "增值税专用发票",
                fr: "Facture TVA spéciale (增值税专用发票)",
                ja: "増値税専用発票（增值税专用发票）",
                ru: "Спец. счёт-фактура НДС (增值税专用发票)",
                es: "Factura IVA especial (增值税专用发票)",
                ko: "세금계산서 전용 발효 (增值税专用发票)",
                de: "Spezielles MwSt.-Fapiao (增值税专用发票)"
            )
        case .nonTaxSummary:
            return language.pick(
                en: "Non-Tax Summary (非税务凭证)",
                zh: "非税务商旅报销凭证",
                fr: "Résumé hors facture fiscale",
                ja: "非税務・経費精算サマリー",
                ru: "Сводка расходов (не налоговый счёт)",
                es: "Resumen sin validez fiscal",
                ko: "비세무 경비 정산 요약",
                de: "Spesenübersicht (kein Steuerbeleg)"
            )
        }
    }
}

public enum LioTravelExpensePaymentMethod: String, CaseIterable, Identifiable, Codable, Sendable {
    case alipay = "alipay"
    case wechatPay = "wechat_pay"
    case internationalCard = "card"
    case cashCNY = "cash"

    public var id: String { rawValue }

    public var usesForeignCard3PctRule: Bool {
        self == .alipay || self == .wechatPay
    }

    public var csvLabel: String {
        switch self {
        case .alipay: "Alipay (International Card / Wallet)"
        case .wechatPay: "WeChat Pay (International Card / Wallet)"
        case .internationalCard: "International Card"
        case .cashCNY: "Cash (CNY)"
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .alipay:
            return language.pick(
                en: "Alipay",
                zh: "支付宝",
                fr: "Alipay",
                ja: "Alipay",
                ru: "Alipay",
                es: "Alipay",
                ko: "알리페이",
                de: "Alipay"
            )
        case .wechatPay:
            return language.pick(
                en: "WeChat Pay",
                zh: "微信支付",
                fr: "WeChat Pay",
                ja: "WeChat Pay",
                ru: "WeChat Pay",
                es: "WeChat Pay",
                ko: "위챗페이",
                de: "WeChat Pay"
            )
        case .internationalCard:
            return language.pick(
                en: "Card",
                zh: "外卡直刷",
                fr: "Carte",
                ja: "カード",
                ru: "Карта",
                es: "Tarjeta",
                ko: "카드 결제",
                de: "Karte"
            )
        case .cashCNY:
            return language.pick(
                en: "CNY Cash",
                zh: "人民币现金",
                fr: "Espèces CNY",
                ja: "人民元現金",
                ru: "Наличные CNY",
                es: "Efectivo CNY",
                ko: "위안화 현금",
                de: "CNY-Bargeld"
            )
        }
    }
}

public enum LioTravelExpenseKind: String, CaseIterable, Identifiable, Codable, Sendable {
    case dining
    case transport
    case lodging
    case connectivity
    case businessService
    case supplies
    case other

    public var id: String { rawValue }

    public var concurExpenseType: String {
        switch self {
        case .dining: "Meals - Business"
        case .transport: "Ground Transportation"
        case .lodging: "Lodging"
        case .connectivity: "Telecom / Roaming Data"
        case .businessService: "Business Support Services"
        case .supplies: "Supplies & Incidentals"
        case .other: "Miscellaneous Travel Expense"
        }
    }

    public var expensifyCategory: String {
        switch self {
        case .dining: "Meals & Entertainment"
        case .transport: "Travel - Ground"
        case .lodging: "Lodging"
        case .connectivity: "Telecommunications"
        case .businessService: "Professional Services"
        case .supplies: "Office & Travel Supplies"
        case .other: "Other Travel"
        }
    }

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .dining:
            return language.pick(en: "Meals", zh: "商务餐饮", fr: "Repas", ja: "会食・飲食", ru: "Питание", es: "Comidas", ko: "식비", de: "Verpflegung")
        case .transport:
            return language.pick(en: "Ground Transport", zh: "市内交通", fr: "Transport local", ja: "地上交通", ru: "Транспорт", es: "Transporte", ko: "교통비", de: "Nahverkehr")
        case .lodging:
            return language.pick(en: "Lodging", zh: "酒店住宿", fr: "Hébergement", ja: "宿泊", ru: "Проживание", es: "Alojamiento", ko: "숙박비", de: "Unterkunft")
        case .connectivity:
            return language.pick(en: "Telecom / eSIM", zh: "通信与流量", fr: "Télécom / eSIM", ja: "通信・eSIM", ru: "Связь / eSIM", es: "Datos / eSIM", ko: "통신·eSIM", de: "Mobilfunk / eSIM")
        case .businessService:
            return language.pick(en: "Business Service", zh: "商务服务", fr: "Service pro", ja: "ビジネス業務", ru: "Деловые услуги", es: "Servicios prof.", ko: "비즈니스 서비스", de: "Geschäftsservice")
        case .supplies:
            return language.pick(en: "Supplies", zh: "办公杂项", fr: "Fournitures", ja: "備品・雑費", ru: "Расходники", es: "Suministros", ko: "사무용품", de: "Bedarf")
        case .other:
            return language.pick(en: "Other Travel", zh: "其他差旅", fr: "Autres frais", ja: "その他旅費", ru: "Прочее", es: "Otros gastos", ko: "기타 경비", de: "Sonstiges")
        }
    }
}

public enum LioTravelExpensePackError: Error, Equatable, Sendable {
    case packDisabled
    case emptyEntries
    case invalidDate
    case invalidAmount
    case invalidFXRate
    case forbiddenPIIDetected
    case forbiddenIOSSteering
}

public struct LioTravelExpenseRecord: Identifiable, Equatable, Codable, Sendable {
    public let id: String
    public let dateISO: String
    public let merchantZH: String
    public let merchantEN: String
    public let kind: LioTravelExpenseKind
    public let paymentMethod: LioTravelExpensePaymentMethod
    public let amountCNYFen: Int
    public let fxRateCNYToTarget: Double
    public let targetCurrency: String
    public let foreignCardFeeApplied: Bool
    public let city: String
    public let invoiceCategory: LioTravelInvoiceCategory
    public let fxReferenceNote: String
    public let memo: String
    public let referenceCode: String

    public init(
        id: String = UUID().uuidString,
        dateISO: String,
        merchantZH: String,
        merchantEN: String,
        kind: LioTravelExpenseKind,
        paymentMethod: LioTravelExpensePaymentMethod,
        amountCNYFen: Int,
        fxRateCNYToTarget: Double = 0.1389,
        targetCurrency: String = "USD",
        foreignCardFeeApplied: Bool = true,
        city: String = "",
        invoiceCategory: LioTravelInvoiceCategory = .nonTaxSummary,
        fxReferenceNote: String = "",
        memo: String = "",
        referenceCode: String = ""
    ) {
        self.id = id
        self.dateISO = dateISO.trimmingCharacters(in: .whitespacesAndNewlines)
        self.merchantZH = merchantZH.trimmingCharacters(in: .whitespacesAndNewlines)
        self.merchantEN = merchantEN.trimmingCharacters(in: .whitespacesAndNewlines)
        self.kind = kind
        self.paymentMethod = paymentMethod
        self.amountCNYFen = amountCNYFen
        self.fxRateCNYToTarget = fxRateCNYToTarget
        self.targetCurrency = LioExpenseCurrencyFormat.normalizedCode(targetCurrency)
        self.foreignCardFeeApplied = foreignCardFeeApplied
        self.city = city.trimmingCharacters(in: .whitespacesAndNewlines)
        self.invoiceCategory = invoiceCategory
        self.fxReferenceNote = fxReferenceNote.trimmingCharacters(in: .whitespacesAndNewlines)
        self.memo = memo.trimmingCharacters(in: .whitespacesAndNewlines)
        self.referenceCode = referenceCode.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// 3% foreign-card fee for single CNY Alipay / WeChat Pay charges strictly > ¥200.00 (20,000 fen).
    public var foreignCardFeeCNYFen: Int {
        guard foreignCardFeeApplied,
              paymentMethod.usesForeignCard3PctRule,
              amountCNYFen > 20_000 else {
            return 0
        }
        return (amountCNYFen * 300 + 5_000) / 10_000
    }

    public var totalCNYFen: Int {
        amountCNYFen + foreignCardFeeCNYFen
    }

    public var convertedTargetMajor: Double {
        let totalCNYMajor = Double(totalCNYFen) / 100.0
        let raw = targetCurrency == "CNY" ? totalCNYMajor : totalCNYMajor * fxRateCNYToTarget
        if LioExpenseCurrencyFormat.isZeroDecimal(targetCurrency) {
            return raw.rounded()
        }
        return (raw * 100.0).rounded() / 100.0
    }

    public func validate() throws {
        guard LioCachedFormatters.isValidISO8601FullDate(dateISO) else {
            throw LioTravelExpensePackError.invalidDate
        }
        guard !merchantEN.isEmpty, amountCNYFen > 0 else {
            throw LioTravelExpensePackError.invalidAmount
        }
        guard fxRateCNYToTarget.isFinite, fxRateCNYToTarget > 0 else {
            throw LioTravelExpensePackError.invalidFXRate
        }
        let allStrings = [dateISO, merchantZH, merchantEN, city, fxReferenceNote, memo, referenceCode]
        for field in allStrings where !field.isEmpty {
            if LioSurvivalBridgeComplianceGuard.containsForbiddenPII(field) {
                throw LioTravelExpensePackError.forbiddenPIIDetected
            }
        }
    }
}

public struct LioTravelExpenseBundle: Equatable, Sendable {
    public let sku: String
    public let priceUSDMinor: Int
    public let tripTitle: String
    public let targetCurrency: String
    public let entryCount: Int
    public let totalCNYFen: Int
    public let totalForeignCardFeeCNYFen: Int
    public let totalTargetFormatted: String
    public let concurCSV: String
    public let expensifyCSV: String
    public let jsonSummary: String
    public let sha256Hex: String
    public let apple311Isolated: Bool
}

public enum LioSurvivalExpensePackEngine {
    public static let supportedTargetCurrencies: [String] = ["USD", "EUR", "GBP", "JPY", "HKD", "SGD", "AUD", "CAD"]

    /// OWASP spreadsheet formula injection neutralizer (`=`, `+`, `-`, `@`, `\t`, `\r`, `\n`, Cf/WS).
    public static func sanitizeCSVCell(_ raw: String) -> String {
        LioBusinessExpensePackGenerator.sanitizeCSVCell(raw)
    }

    public static func generate(
        tripTitle: String,
        entries: [LioTravelExpenseRecord],
        targetCurrency: String = "USD",
        requireFeatureEnabled: Bool = false,
        featureEnabled: Bool = LioSurvivalBridgeFeature.isExpensePackEnabled()
    ) throws -> LioTravelExpenseBundle {
        if requireFeatureEnabled && !featureEnabled {
            throw LioTravelExpensePackError.packDisabled
        }
        let cleanTitle = tripTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleanTitle.isEmpty, !entries.isEmpty else {
            throw LioTravelExpensePackError.emptyEntries
        }
        if LioSurvivalBridgeComplianceGuard.containsForbiddenPII(cleanTitle) {
            throw LioTravelExpensePackError.forbiddenPIIDetected
        }
        if LioSurvivalBridgeComplianceGuard.containsIOSWebSteering(cleanTitle) {
            throw LioTravelExpensePackError.forbiddenIOSSteering
        }
        for entry in entries {
            try entry.validate()
        }

        let currency = LioExpenseCurrencyFormat.normalizedCode(targetCurrency)
        var concurRows: [String] = [
            "Transaction Date,Expense Type,Vendor,City,Payment Type,Original Amount,Original Currency,Exchange Rate,Approved Amount,Reimbursement Currency,Foreign Card Fee (CNY),Comment,Reference Code,Invoice Category,FX Reference Note",
        ]
        var expensifyRows: [String] = [
            "Timestamp,Merchant,Amount,Currency,Category,Comment,Tag,Reimbursable,Invoice Category,FX Reference Note",
        ]

        var totalCNYFen = 0
        var totalFeeCNYFen = 0
        var totalTargetMajor = 0.0
        var jsonEntries: [[String: Any]] = []

        for entry in entries {
            let effectiveRate = currency == "CNY" ? 1.0 : entry.fxRateCNYToTarget
            let totalItemCNYFen = entry.totalCNYFen
            let feeFen = entry.foreignCardFeeCNYFen
            totalCNYFen += totalItemCNYFen
            totalFeeCNYFen += feeFen

            let cnyMajor = Double(totalItemCNYFen) / 100.0
            let cnyStr = String(format: "%.2f", cnyMajor)
            let feeStr = String(format: "%.2f", Double(feeFen) / 100.0)
            let rawConverted = currency == "CNY" ? cnyMajor : cnyMajor * effectiveRate
            let roundedConverted = LioExpenseCurrencyFormat.isZeroDecimal(currency)
                ? rawConverted.rounded()
                : (rawConverted * 100.0).rounded() / 100.0
            totalTargetMajor += roundedConverted
            let convertedStr = LioExpenseCurrencyFormat.formatNumeric(major: roundedConverted, currency: currency)
            let fxDisplay = currency == "CNY" ? "1" : String(format: "%.4f", effectiveRate)

            let vendor = entry.merchantZH.isEmpty ? entry.merchantEN : "\(entry.merchantEN) (\(entry.merchantZH))"
            let fxNote = entry.fxReferenceNote.isEmpty
                ? "CNY \(cnyStr) @ ref FX \(fxDisplay) -> \(currency)"
                : entry.fxReferenceNote
            let commentParts = [entry.memo, "Non-Tax-Invoice Summary"].filter { !$0.isEmpty }
            let concurComment = commentParts.joined(separator: " | ")

            var expCommentParts = [
                "Paid via \(entry.paymentMethod.csvLabel)",
                "CNY \(cnyStr) @ \(fxDisplay)",
            ]
            if feeFen > 0 {
                expCommentParts.append("Incl. 3% card fee CNY \(feeStr)")
            }
            if !entry.memo.isEmpty {
                expCommentParts.append(entry.memo)
            }

            concurRows.append([
                entry.dateISO,
                entry.kind.concurExpenseType,
                vendor,
                entry.city,
                entry.paymentMethod.csvLabel,
                cnyStr,
                "CNY",
                fxDisplay,
                convertedStr,
                currency,
                feeStr,
                concurComment,
                entry.referenceCode,
                entry.invoiceCategory.csvLabel,
                fxNote,
            ].map(sanitizeCSVCell).joined(separator: ","))

            expensifyRows.append([
                entry.dateISO,
                vendor,
                convertedStr,
                currency,
                entry.kind.expensifyCategory,
                expCommentParts.joined(separator: "; "),
                cleanTitle,
                "Yes",
                entry.invoiceCategory.csvLabel,
                fxNote,
            ].map(sanitizeCSVCell).joined(separator: ","))

            jsonEntries.append([
                "date": entry.dateISO,
                "merchant_en": entry.merchantEN,
                "merchant_zh": entry.merchantZH,
                "concur_expense_type": entry.kind.concurExpenseType,
                "expensify_category": entry.kind.expensifyCategory,
                "payment_method": entry.paymentMethod.rawValue,
                "amount_cny_fen": entry.amountCNYFen,
                "foreign_card_fee_cny_fen": feeFen,
                "total_cny_fen": totalItemCNYFen,
                "target_currency": currency,
                "fx_rate": fxDisplay,
                "converted_amount": convertedStr,
                "invoice_category": entry.invoiceCategory.rawValue,
                "invoice_category_label": entry.invoiceCategory.csvLabel,
                "fx_reference_note": fxNote,
                "reference_code": entry.referenceCode,
            ])
        }

        let totalTargetFormatted = "\(currency) \(LioExpenseCurrencyFormat.formatNumeric(major: totalTargetMajor, currency: currency))"
        let concurCSV = "\u{FEFF}" + concurRows.joined(separator: "\n") + "\n"
        let expensifyCSV = "\u{FEFF}" + expensifyRows.joined(separator: "\n") + "\n"

        let summaryObject: [String: Any] = [
            "schema": "g2c-travel-expense-pack.v1",
            "sku": LioSurvivalBridgeFeature.expensePackSKU,
            "trip_title": cleanTitle,
            "target_currency": currency,
            "entry_count": entries.count,
            "total_cny_fen": totalCNYFen,
            "total_foreign_card_fee_cny_fen": totalFeeCNYFen,
            "total_target_formatted": totalTargetFormatted,
            "zero_pii_verified": true,
            "csv_formula_protected": true,
            "apple_3_1_1_isolated": true,
            "entries": jsonEntries,
        ]
        let jsonData = (try? JSONSerialization.data(withJSONObject: summaryObject, options: [.prettyPrinted, .sortedKeys])) ?? Data()
        let jsonSummary = String(data: jsonData, encoding: .utf8) ?? "{}"

        let digest = SHA256.hash(data: Data((concurCSV + expensifyCSV).utf8))
            .map { String(format: "%02x", $0) }
            .joined()

        return LioTravelExpenseBundle(
            sku: LioSurvivalBridgeFeature.expensePackSKU,
            priceUSDMinor: LioSurvivalBridgeFeature.expensePackPriceUSDMinor,
            tripTitle: cleanTitle,
            targetCurrency: currency,
            entryCount: entries.count,
            totalCNYFen: totalCNYFen,
            totalForeignCardFeeCNYFen: totalFeeCNYFen,
            totalTargetFormatted: totalTargetFormatted,
            concurCSV: concurCSV,
            expensifyCSV: expensifyCSV,
            jsonSummary: jsonSummary,
            sha256Hex: digest,
            apple311Isolated: true
        )
    }
}

/// Controlled temporary file exporter for sanitized Concur / Expensify CSV files.
///
/// Security invariants:
/// - Writes strictly inside a POSIX `0o700`, `isExcludedFromBackup = true` subfolder.
/// - Uses `.completeFileProtection` on iOS.
/// - Never writes to global preference storage.
/// - Removes all exported temporary files on `cleanupTemporaryExports()` and view exit.
public final class LioSurvivalExpenseFileExporter: @unchecked Sendable {
    public static let folderName = "SurvivalExpenseExports"
    public let exportsDirectoryURL: URL

    public init(baseDirectory: URL? = nil) {
        let root = baseDirectory ?? FileManager.default.temporaryDirectory
            .appending(path: "Go2China-Protected", directoryHint: .isDirectory)
        self.exportsDirectoryURL = root.appending(path: Self.folderName, directoryHint: .isDirectory)
    }

    public func writeProtectedCSV(_ csvText: String, fileName: String) throws -> URL {
        let safeName = fileName
            .replacingOccurrences(of: "/", with: "-")
            .replacingOccurrences(of: "..", with: "")
        let finalName = safeName.hasSuffix(".csv") ? safeName : "\(safeName).csv"
        try FileManager.default.createDirectory(
            at: exportsDirectoryURL,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(exportsDirectoryURL)

        let fileURL = exportsDirectoryURL.appending(path: finalName)
        let data = Data(csvText.utf8)
        #if os(iOS)
        try data.write(to: fileURL, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: fileURL, options: .atomic)
        #endif
        try excludeFromBackup(fileURL)
        return fileURL
    }

    public func cleanupTemporaryExports() {
        if FileManager.default.fileExists(atPath: exportsDirectoryURL.path) {
            try? FileManager.default.removeItem(at: exportsDirectoryURL)
        }
    }

    private func excludeFromBackup(_ url: URL) throws {
        var mutable = url
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try mutable.setResourceValues(values)
    }
}
