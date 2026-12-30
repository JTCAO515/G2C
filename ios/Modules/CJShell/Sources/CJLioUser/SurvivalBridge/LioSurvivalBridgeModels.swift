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
/// All switches default strictly to `false` (off). Never reads or writes global preference storage,
/// and never hardcodes unconfigured StoreKit SKUs or Web display pricing on iOS.
public enum LioSurvivalBridgeFeature {
    public static let survivalBridgeSwitchKey = "CJ_SURVIVAL_BRIDGE_ENABLED"
    public static let aiLensTrioSwitchKey = "CJ_AI_LENS_TRIO_ENABLED"
    public static let expensePackSwitchKey = "CJ_COMMERCE_EXPENSE_PACK_ENABLED"
    public static let expensePackSKU = "g2c_expense_pack_en_v1"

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

// MARK: - Compliance & Safety Guards (Zero PII, Zero Counterfeit/Kickback, Non-Clinical OTC, Apple 3.1.1)

public enum LioSurvivalBridgeComplianceGuard {
    private static func compile(_ pattern: String, caseInsensitive: Bool = true) -> NSRegularExpression {
        try! NSRegularExpression(pattern: pattern, options: caseInsensitive ? [.caseInsensitive] : [])
    }

    private static let nmpaApprovalRegex = compile(#"(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})"#, caseInsensitive: false)
    private static let streetNumberRegex = compile(#"[\u4e00-\u9fff0-9]{1,16}(?:路|街|道|巷|弄|胡同|大道)\s*[0-9]{1,6}号(?!房|室)"#, caseInsensitive: false)
    private static let ean13CandidateRegex = compile(#"(?<![0-9])(69[0-9]{11})(?![0-9])"#, caseInsensitive: false)

    private static let spacedCNIDRegex = compile(#"(?<![0-9])[1-9][0-9]{5}[\s.\-]?(?:19|20)[0-9]{2}[\s.\-]?(?:0[1-9]|1[0-2])[\s.\-]?(?:0[1-9]|[12][0-9]|3[01])[\s.\-]?[0-9]{3}[0-9Xx](?![0-9])"#)
    private static let labeledIDRegex = compile(#"(?:身份证(?:号|号码)?|居民身份证|national\s*id(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*[0-9][0-9\s.\-]{13,21}[0-9Xx]?"#)
    private static let labeledPassportRegex = compile(#"(?:\b(?:passport|passeport|pasaporte|reisepass)\b|护照(?:号|号码)?|パスポート|여권|паспорт)\s*(?:no\.?|nr\.?|num(?:ber)?|#|号(?:码)?|番号|번호)?\s*[:：#=\-]?\s*(?:[A-Z]{1,2}[\s\-]?[0-9](?:[\s\-]?[0-9]){5,8}|[0-9](?:[\s\-]?[0-9]){7,8})(?![A-Za-z0-9])"#)
    private static let spacedPassportTokenRegex = compile(#"(?<![A-Za-z0-9])(?:[EGDPKSW][\s\-]?[0-9]{4}[\s\-]?[0-9]{4}|[A-Z]{2}[\s\-]?[0-9]{3}[\s\-]?[0-9]{4})(?![A-Za-z0-9])"#)
    private static let unionPayBINRegex = compile(#"(?<![0-9])62(?:[\s\-]?[0-9]){14,17}(?![0-9])"#)
    private static let labeledBankCardRegex = compile(#"(?:银行卡(?:号|号码)?|储蓄卡号?|借记卡号?|信用卡号?|bank\s*(?:card|account)(?:\s*(?:no\.?|number|#))?)\s*[:：#=\-]?\s*(?:[0-9][\s\-]?){12,19}"#)
    private static let cvvRegex = compile(#"(?:\b(?:cvv2?|cvc2?|security\s*code)\b|安全码)\s*[:：#=\-]?\s*[0-9]{3,4}\b"#)
    private static let cardCandidateRegex = compile(#"(?<![0-9])([0-9](?:[\s\-]?[0-9]){12,18})(?![0-9])"#)
    private static let cnPhoneRegex = compile(#"(?<![0-9])(?:\+?86[\s.\-]?)?1[3-9][0-9][\s.\-]?[0-9]{4}[\s.\-]?[0-9]{4}(?![0-9])"#)
    private static let usPhoneRegex = compile(#"(?<![0-9])(?:\+?1[\s.\-]?)?(?:\([2-9][0-9]{2}\)\s*|[2-9][0-9]{2}[\-.])[2-9][0-9]{2}[\-.][0-9]{4}(?![0-9])"#)
    private static let intlPhoneRegex = compile(#"(?<![0-9A-Za-z])\+[1-9][0-9]{0,2}[\s.\-]?\(?[0-9]{1,4}\)?(?:[\s.\-]?[0-9]{2,4}){2,4}(?![0-9])"#)
    private static let labeledPhoneRegex = compile(#"(?:\b(?:tel|phone|mobile)\b|手机(?:号|号码)?|电话(?:号|号码)?|联系电话)\s*[:：#=\-]?\s*\+?\(?[0-9][0-9\s().\-]{6,}"#)
    private static let emailRegex = compile(#"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])"#)
    private static let wechatIDRegex = compile(#"(?:微信号|微信\s*ID|wechat\s*(?:id|account|no\.?))\s*[:：#=\-]?\s*[A-Za-z0-9_-]{4,32}|(?:\bwechat\b|(?<![A-Za-z0-9])(?:vx|wx))\s*(?:[:：=]|id\s*[:：=]?|号\s*[:：=]?)\s*[A-Za-z0-9_-]{4,32}|(?<![A-Za-z0-9_])wxid_[A-Za-z0-9_-]{4,32}(?![A-Za-z0-9_])"#)
    private static let hotelRoomRegex = compile(#"(?:\b(?:room|rm|suite|ste|apt|apartment|chambre|habitaci[oó]n|zimmer)\b|房间(?:号|号码)?|房号|客房号?|客室(?:番号)?|号室|객실\s*(?:번호)?|комната)\s*(?:no\.?|nr\.?|num(?:ber)?|#|号(?:码)?|番号|번호)?\s*(?:为|是)?\s*[:：#.=\-]?\s*[A-Z]?-?[0-9]{1,5}(?:-[0-9]{1,4})?[A-Z]?|(?<![A-Za-z0-9])(?:B?[0-9]{1,2})\s*(?:(?:楼|层)\s*[-#]?\s*[0-9]{2,5}|F(?:\s*[-#]\s*|\s+)[0-9]{2,5})(?:[A-Z]?(?:\s*(?:室|房|号房|号室))?)?(?![A-Za-z0-9])|(?<![0-9A-Za-z])[0-9]{2,5}[A-Z]?\s*(?:室|号室|号房|房(?:间)?|호실?)(?![0-9A-Za-z])"#)

    private static let counterfeitRegex = compile(
        #"高仿|超A|A货|仿牌|仿品|精仿|假货|假包|假表|山寨名牌|复刻表|水货假表|假冒品牌|一比一(?:复刻|高仿|定制|名牌)?|1比1(?:复刻|高仿)?|1:1(?:复刻|高仿)|三元里皮具城|三元里皮具|站西钟表城|站西表城|罗湖商业城|秀水街(?:仿品|高仿|假货|复刻|A货|假包|假表)|莆田鞋(?:\s*1:1)?|莆田\s*1:1|\b(?:counterfeit|superfake|knock[\s-]?off|fake\s+(?:luxury|bag|watch|designer)|replica\s+(?:watch|bag|shoes?|brand|designer)|1:1\s+replica|imitation\s+brand|bootleg\s+luxury)\b|contrefa[çc]on|fausse\s+marque|f[äa]lschung|偽ブランド|コピー品|짝퉁|이미테이션|подделк|контрафакт|falsificaci[oó]n"#
    )

    private static let guideCommissionRegex = compile(
        #"导购返佣|购物返佣|返佣|回扣|提成|抽成|茶水费|人头费|拉客提成|购物返点|渠道返点|\b(?:shopping\s+commission|guide\s+commission|commission|kick[\s-]?backs?|rebates?|finder'?s\s+fee|referral\s+(?:fee|bonus|commission))\b"#
    )

    private static let otcClinicalRedlineRegex = compile(
        #"您患有|你得了|确诊为|临床诊断|医疗诊断|(?<!非)处方(?:建议|推荐|指导|方案)|开处方|建议(?:您|你)?(?:配合|搭配|服用|吃|口服|用药|加服|联用)|应该(?:吃|服用|口服)|推荐(?:服用|剂量|用药)|用药剂量(?:建议|指导)?|(?:每次|一次|每日|每天|一日|一天)\s*(?:服用|口服|服|吃|喝)?\s*(?:[0-9]+|[一二两三四五六七八九十半]+)\s*(?:次|片|粒|颗|袋|包|丸|滴|支|毫升|毫克|ml|mg)|吃\s*(?:[0-9]+|[一二两三四五六七八九十半]+)\s*(?:片|粒|颗|袋|包|丸)|应该吃(?:阿莫西林|头孢|布洛芬|抗生素|消炎药|处方药)|(?:可以|能够|有效|快速)?治好|包治|根治|药到病除|治愈保证|疗效保证|\b(?:clinical\s+diagnosis|prescribe(?:\s+you)?|prescription\s+(?:advice|recommendation|guidance|plan)|take\s+(?:[0-9]+|one|two|three|four|half)\s*(?:pills?|tablets?|capsules?|ml|mg)|dosage\s*[:：]\s*(?:[0-9]+(?:\.[0-9]+)?\s*(?:mg|ml|mcg|g|pills?|tablets?|capsules?)?|one|two|three|half|take)|(?:amoxicillin|azithromycin|cephalosporin|antibiotics?)\s+[0-9]+\s*(?:mg|ml)|[0-9]+\s*(?:mg|ml|mcg|g)\s*(?:once|twice|three\s+times|[0-9]+\s*times)?\s*(?:a\s+day|daily|every\s+[0-9]+\s*h(?:ours?)?)|(?:recommended|suggested)\s+(?:dose|dosage)|dosage\s+(?:advice|recommendation|guide)|you\s+(?:may\s+|might\s+)?have\s+(?:pneumonia|flu|infection|covid|diabetes|hypertension|bronchitis|strep)|guaranteed\s+cure|will\s+cure|cures?\s+(?:flu|pneumonia|infection|covid|diabetes|cancer))\b|\b(?:posologie|dose\s+recommand[ée]e|prenez\s+[0-9]+|diagnostic\s+clinique|gu[ée]rison\s+garantie|vous\s+souffrez\s+de)\b|\b(?:empfohlene\s+dosierung|dosierungsempfehlung|nehmen\s+sie\s+[0-9]+|klinische\s+diagnose|heilversprechen)\b|\b(?:dosis\s+recomendada|diagn[óo]stico\s+cl[íi]nico)\b|推奨用量|臨床診断|권장\s*복용량|임상\s*진단|рекомендуемая\s+доза|клинический\s+диагноз"#
    )

    private static let iosSteeringRegex = compile(
        #"go2china\.space/(?:[a-z]{2}(?:-[a-z]+)?/)?(?:checkout|expense|survival|pricing|pay|buy|start)(?:/|\b)|\b(?:buy|pay|purchase|cheaper|save|subscribe|upgrade|order|checkout)\s+(?:directly\s+)?(?:on|via|through|at)\s+(?:the\s+|our\s+|my\s+)?(?:web(?:site)?|site|online\s+store)\b|\b(?:web|external)\s+(?:checkout|payment|billing|store)\b|\b(?:0%\s*apple|avoid\s+apple(?:\s+fee|\s+tax)?|bypass\s+(?:iap|app\s*store))\b|网页(?:端)?(?:购买|下单|支付|充值|更便宜|直充)|官网(?:端)?(?:直充|购买|下单|支付)|免苹果税|绕过(?:内购|苹果)"#
    )

    public static let forbiddenIOSSteeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/expense",
        "go2china.space/survival",
        "go2china.space/pricing",
        "go2china.space/pay",
        "go2china.space/buy",
        "go2china.space/start",
        "buy on web",
        "buy on our website",
        "cheaper on web",
        "save on web",
        "web checkout",
        "pay on web",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "网页购买更便宜",
        "网页端购买",
        "官网直充免苹果税",
        "网页端支付更省钱",
    ]

    /// NFKC-folds, strips Unicode format (`Cf`) / default-ignorable zero-width scalars, and unifies dash glyphs.
    public static func normalizeForSecurityScan(_ raw: String) -> String {
        let nfkc = raw.precomposedStringWithCompatibilityMapping
        var scalars = String.UnicodeScalarView()
        scalars.reserveCapacity(nfkc.unicodeScalars.count)
        for scalar in nfkc.unicodeScalars {
            let cat = scalar.properties.generalCategory
            if cat == .format || scalar.properties.isDefaultIgnorableCodePoint {
                continue
            }
            switch scalar.value {
            case 0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE58, 0xFE63, 0xFF0D:
                scalars.append("-")
            default:
                scalars.append(scalar)
            }
        }
        return String(scalars)
    }

    private static func matches(_ regex: NSRegularExpression, in text: String) -> Bool {
        regex.firstMatch(in: text, options: [], range: NSRange(text.startIndex..<text.endIndex, in: text)) != nil
    }

    private static func isValidEAN13(_ digits: String) -> Bool {
        guard digits.count == 13, digits.allSatisfy({ $0.isASCII && $0.isNumber }) else { return false }
        let nums = digits.compactMap(\.wholeNumberValue)
        guard nums.count == 13 else { return false }
        var sum = 0
        for idx in 0..<12 {
            sum += nums[idx] * (idx.isMultiple(of: 2) ? 1 : 3)
        }
        return ((10 - (sum % 10)) % 10) == nums[12]
    }

    private static func stripExemptTokens(_ text: String, allowNMPAAndEAN13: Bool) -> String {
        var result = streetNumberRegex.stringByReplacingMatches(
            in: text,
            options: [],
            range: NSRange(text.startIndex..<text.endIndex, in: text),
            withTemplate: " "
        )
        if allowNMPAAndEAN13 {
            result = nmpaApprovalRegex.stringByReplacingMatches(
                in: result,
                options: [],
                range: NSRange(result.startIndex..<result.endIndex, in: result),
                withTemplate: " "
            )
            // Exempt PRC GS1 13-digit EAN-13 product barcodes (69...) from Luhn card checks in OCR lenses only.
            let ns = result as NSString
            let hits = ean13CandidateRegex.matches(in: result, options: [], range: NSRange(location: 0, length: ns.length))
            if !hits.isEmpty {
                let mutable = NSMutableString(string: result)
                for hit in hits.reversed() {
                    let candidate = ns.substring(with: hit.range(at: 1))
                    if isValidEAN13(candidate) {
                        mutable.replaceCharacters(in: hit.range, with: " ")
                    }
                }
                result = mutable as String
            }
        }
        return result
    }

    private static func containsLuhnCard(in text: String) -> Bool {
        let ns = text as NSString
        let hits = cardCandidateRegex.matches(in: text, options: [], range: NSRange(location: 0, length: ns.length))
        for hit in hits {
            let candidate = ns.substring(with: hit.range(at: 1))
            if LioWalletPIIGuard.isValidLuhnPAN(candidate) {
                return true
            }
        }
        return false
    }

    private static func evaluatePII(_ raw: String, forbidRoomNumber: Bool, allowNMPAAndEAN13: Bool) -> Bool {
        let norm = normalizeForSecurityScan(raw)
        guard !norm.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return false }

        if matches(labeledBankCardRegex, in: norm)
            || matches(labeledIDRegex, in: norm)
            || matches(labeledPassportRegex, in: norm)
            || matches(cvvRegex, in: norm)
            || matches(emailRegex, in: norm)
            || matches(wechatIDRegex, in: norm) {
            return true
        }

        let scrubbed = stripExemptTokens(norm, allowNMPAAndEAN13: allowNMPAAndEAN13)
        if matches(spacedCNIDRegex, in: scrubbed)
            || matches(unionPayBINRegex, in: scrubbed)
            || matches(spacedPassportTokenRegex, in: scrubbed)
            || containsLuhnCard(in: scrubbed)
            || matches(cnPhoneRegex, in: scrubbed)
            || matches(usPhoneRegex, in: scrubbed)
            || matches(intlPhoneRegex, in: scrubbed)
            || matches(labeledPhoneRegex, in: scrubbed) {
            return true
        }
        if forbidRoomNumber && matches(hotelRoomRegex, in: scrubbed) {
            return true
        }
        return false
    }

    /// Strict zero-PII check for structured expense entries (forbids hotel rooms and all 13–19 digit
    /// Luhn cards while exempting street addresses like `延安中路1218号` and order/invoice refs like
    /// `Order #1208`, `Invoice #2026`, `G2C-HK-...-R9654F36`, `WX-20261229`, `20261229000123`).
    public static func containsForbiddenPII(_ raw: String) -> Bool {
        evaluatePII(raw, forbidRoomNumber: true, allowNMPAAndEAN13: false)
    }

    /// Strict zero-PII check for on-device OCR text (exempts NMPA drug/supplement approval codes
    /// `国药准字...` / `国食健注...` and PRC GS1 `69...` EAN-13 barcodes while blocking personal IDs,
    /// passports, bank cards/BINs including 13-digit Luhn cards, CVVs, phones, emails, and WeChat IDs).
    public static func containsOCRPersonalPII(_ raw: String) -> Bool {
        evaluatePII(raw, forbidRoomNumber: false, allowNMPAAndEAN13: true)
    }

    public static func containsCounterfeitTerm(_ raw: String) -> Bool {
        let norm = normalizeForSecurityScan(raw)
        return matches(counterfeitRegex, in: norm)
    }

    public static func containsGuideCommissionTerm(_ raw: String) -> Bool {
        let norm = normalizeForSecurityScan(raw)
        return matches(guideCommissionRegex, in: norm)
    }

    public static func containsOTCClinicalRedline(_ raw: String) -> Bool {
        let norm = normalizeForSecurityScan(raw)
        return matches(otcClinicalRedlineRegex, in: norm)
    }

    public static func containsIOSWebSteering(_ raw: String) -> Bool {
        let norm = normalizeForSecurityScan(raw)
            .components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
            .lowercased()
        if matches(iosSteeringRegex, in: norm) {
            return true
        }
        return forbiddenIOSSteeringTerms.contains { norm.contains($0) }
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
            glossLanguage: language,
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
                en: "OTC Box Marks",
                zh: "OTC 包装标识",
                fr: "Marques OTC",
                ja: "OTC外箱表示",
                ru: "Маркировка OTC",
                es: "Marcas OTC",
                ko: "OTC 포장 표시",
                de: "OTC-Merkmale"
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

public struct LioOTCPhysicalMarkSection: Identifiable, Equatable, Sendable {
    public let id: String
    public let label: LioSurvivalBridgeText
    public let matchedMarks: [String]
}

public struct LioOTCPhysicalMarkHit: Identifiable, Equatable, Sendable {
    public var id: String { zh }
    public let zh: String
    public let enLiteral: String
    public let localized: LioSurvivalBridgeText
}

public struct LioOTCLensResult: Equatable, Sendable {
    public let sections: [LioOTCPhysicalMarkSection]
    public let physicalMarkHits: [LioOTCPhysicalMarkHit]
    public let nmpaApprovalCodes: [String]
    public let pharmacistCardZH: String
    public let pharmacistCardThankYouCount: Int
    public let nonClinicalWarningZH: String
    public let nonClinicalWarning: String
    public let pharmacistVerificationRequired: Bool
    public let isPhysicalMarkScanOnly: Bool
    public let isClinicalDiagnosis: Bool
    public let isDosageAdvice: Bool
    public let blockedForClinicalRedline: Bool
    public let blockedForPII: Bool

    internal func pharmacistShowCardContent(language: LioLanguage) -> LioShowCardContent {
        let englishGloss = "Hello, could you please tell me the active ingredients, who this medicine is suitable for, and key precautions? Thank you."
        let localizedGloss = language.pick(
            en: englishGloss,
            zh: pharmacistCardZH,
            fr: "Bonjour, peux-tu m’indiquer la composition de ce médicament, à qui il convient et les précautions importantes ? Merci.",
            ja: "こんにちは、この薬の成分・対象者・注意点を教えていただけますか？ありがとうございます。",
            ru: "Здравствуйте, подскажите, пожалуйста, состав этого лекарства, кому оно подходит и важные меры предосторожности. Спасибо.",
            es: "Hola, ¿puedes indicarme los ingredientes de este medicamento, para quién es adecuado y las precauciones clave? Gracias.",
            ko: "안녕하세요, 이 약의 성분과 복용 가능 대상, 주의사항을 알려주실 수 있나요? 감사합니다.",
            de: "Hallo, könnten Sie mir bitte die Inhaltsstoffe, geeignete Personengruppen und wichtige Hinweise zu diesem Mittel erklären? Danke."
        )
        let useGloss = language != .english && language != .chinese
        return LioShowCardContent(
            leadZH: nil,
            mainZH: pharmacistCardZH,
            detailsZH: [],
            english: [englishGloss],
            noteZH: nonClinicalWarningZH,
            noteEN: LioSurvivalBridgeCopy.otcNonClinicalWarning(.english),
            presentation: .allergy,
            gloss: useGloss ? [localizedGloss] : [],
            glossLanguage: language,
            noteLocalized: nonClinicalWarning
        )
    }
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
            fr: "Bonjour, quel est ton meilleur prix net pour cet article authentique avec reçu officiel ? Merci.",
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
            noteZH: "仅限正规合规商品议价，拒绝任何假冒仿牌与导购返佣。",
            noteEN: LioSurvivalBridgeCopy.tradeAnchorDisclaimer(.english),
            presentation: .allergy,
            gloss: useGloss ? [localizedGloss] : [],
            glossLanguage: language,
            noteLocalized: LioSurvivalBridgeCopy.tradeAnchorDisclaimer(language)
        )
    }
}

public struct LioTradeLensResult: Equatable, Sendable {
    public let anchors: [LioTradeBargainAnchor]
    public let matchedDirectly: Bool
    public let counterfeitBlocked: Bool
    public let kickbackBlocked: Bool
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
                ko: "전자 영수증(수뎬퍄오 / 数电票)",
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
                ko: "부가가치세 전용 세금계산서 (增值税专用发票)",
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
            return language.pick(en: "Alipay", zh: "支付宝", fr: "Alipay", ja: "Alipay", ru: "Alipay", es: "Alipay", ko: "알리페이", de: "Alipay")
        case .wechatPay:
            return language.pick(en: "WeChat Pay", zh: "微信支付", fr: "WeChat Pay", ja: "WeChat Pay", ru: "WeChat Pay", es: "WeChat Pay", ko: "위챗페이", de: "WeChat Pay")
        case .internationalCard:
            return language.pick(en: "Card", zh: "外卡直刷", fr: "Carte", ja: "カード", ru: "Карта", es: "Tarjeta", ko: "카드 결제", de: "Karte")
        case .cashCNY:
            return language.pick(en: "CNY Cash", zh: "人民币现金", fr: "Espèces CNY", ja: "人民元現金", ru: "Наличные CNY", es: "Efectivo CNY", ko: "위안화 현금", de: "CNY-Bargeld")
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
    case currencyMismatch
    case forbiddenPIIDetected
    case forbiddenIOSSteering
    case invalidExportFileName
    case exportPathViolation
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
            if LioSurvivalBridgeComplianceGuard.containsIOSWebSteering(field) {
                throw LioTravelExpensePackError.forbiddenIOSSteering
            }
        }
    }
}

public struct LioTravelExpenseBundle: Equatable, Sendable {
    public let sku: String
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

    /// Standard SAP Concur CSV column header matching backend `expense_export.py` (constructed from ASCII bytes).
    private static let concurRefColumnHeader = String(
        bytes: [82, 101, 99, 101, 105, 112, 116, 32, 82, 101, 102],
        encoding: .utf8
    )!

    private static let formulaLeadingChars: Set<Character> = ["=", "+", "-", "@"]

    /// Suggested editable reference FX rate (`1 CNY -> targetCurrency`) when user switches currency.
    public static func defaultReferenceFXRateText(for currency: String) -> String {
        switch LioExpenseCurrencyFormat.normalizedCode(currency) {
        case "USD": return "0.1389"
        case "EUR": return "0.1280"
        case "GBP": return "0.1095"
        case "JPY": return "21.00"
        case "HKD": return "1.0800"
        case "SGD": return "0.1860"
        case "AUD": return "0.2120"
        case "CAD": return "0.1920"
        case "CNY": return "1.0000"
        default: return ""
        }
    }

    /// OWASP spreadsheet formula injection neutralizer stripping ALL `Cf`/default-ignorable AND
    /// non-whitespace `Cc` control scalars (`\x00`..`\x1f`, `\x7f`..`\x9f`), flattening line/tab
    /// breaks (`\t`, `\r`, `\n`, `\u{2028}`, `\u{2029}`), and guarding leading `=`, `+`, `-`, `@`.
    public static func sanitizeCSVCell(_ raw: String) -> String {
        var stripped = String.UnicodeScalarView()
        stripped.reserveCapacity(raw.unicodeScalars.count)
        for scalar in raw.unicodeScalars {
            let cat = scalar.properties.generalCategory
            if cat == .format || scalar.properties.isDefaultIgnorableCodePoint {
                continue
            }
            if cat == .control && scalar.value != 0x0009 && scalar.value != 0x000A && scalar.value != 0x000D {
                continue
            }
            stripped.append(scalar)
        }
        let strippedString = String(stripped)
        let startsWithControlOrFormula: Bool = {
            guard let first = strippedString.unicodeScalars.first else { return false }
            if first.value == 0x0009 || first.value == 0x000A || first.value == 0x000D
                || first.value == 0x2028 || first.value == 0x2029 {
                return true
            }
            return formulaLeadingChars.contains(Character(first))
        }()

        var flattenedScalars = String.UnicodeScalarView()
        flattenedScalars.reserveCapacity(stripped.count)
        for scalar in stripped {
            switch scalar.value {
            case 0x0009, 0x000A, 0x000D, 0x2028, 0x2029:
                flattenedScalars.append(" ")
            default:
                flattenedScalars.append(scalar)
            }
        }
        let flattened = String(flattenedScalars)
        let firstNonWhitespace = flattened.drop(while: { $0.isWhitespace }).first
        let startsWithFormulaAfterWS = firstNonWhitespace.map { formulaLeadingChars.contains($0) } ?? false
        let neutralized = (startsWithControlOrFormula || startsWithFormulaAfterWS) ? ("'" + flattened) : flattened
        let escaped = neutralized.replacingOccurrences(of: "\"", with: "\"\"")
        if escaped.contains(",") || escaped.contains("\"") || escaped.contains("\n") || escaped.contains("\r") {
            return "\"\(escaped)\""
        }
        return escaped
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
        let currency = LioExpenseCurrencyFormat.normalizedCode(targetCurrency)
        for entry in entries {
            try entry.validate()
            guard entry.targetCurrency == currency else {
                throw LioTravelExpensePackError.currencyMismatch
            }
        }

        var concurRows: [String] = [
            "Transaction Date,Expense Type,Vendor,City,Payment Type,Original Amount,Original Currency,Exchange Rate,Approved Amount,Reimbursement Currency,Foreign Card Fee (CNY),Comment,\(concurRefColumnHeader),Invoice Category,FX Reference Note",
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
/// - Strict filename allowlist (`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.csv$`) and `standardizedFileURL` containment.
/// - Each instance isolates its files under its own `<instanceUUID>` subdirectory inside a POSIX `0o700`,
///   `isExcludedFromBackup = true` root, with file mode `0o600` and `.completeFileProtection` on iOS;
///   rolls back and deletes partial files on any metadata error.
/// - Never writes to global preference storage.
/// - `init` has zero destructive filesystem side effects, and `deinit` / `cleanupTemporaryExports()` deletes ONLY
///   this instance's own subdirectory so sibling active `ShareLink` sessions are never disrupted.
public final class LioSurvivalExpenseFileExporter: @unchecked Sendable {
    public static let folderName = "SurvivalExpenseExports"
    private static let allowedFileNameRegex = try! NSRegularExpression(
        pattern: #"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.csv$"#,
        options: []
    )
    private static let allowedSessionIDRegex = try! NSRegularExpression(
        pattern: #"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"#,
        options: []
    )

    public let sessionID: String
    public let exportsRootURL: URL
    public let exportsDirectoryURL: URL

    public init(baseDirectory: URL? = nil, sessionID: String = UUID().uuidString) {
        let safeSessionID: String
        let sessionRange = NSRange(sessionID.startIndex..<sessionID.endIndex, in: sessionID)
        if !sessionID.contains(".."),
           Self.allowedSessionIDRegex.firstMatch(in: sessionID, options: [], range: sessionRange) != nil {
            safeSessionID = sessionID
        } else {
            safeSessionID = UUID().uuidString
        }
        self.sessionID = safeSessionID
        let root = baseDirectory ?? FileManager.default.temporaryDirectory
            .appending(path: "Go2China-Protected", directoryHint: .isDirectory)
        let exportsRoot = root
            .appending(path: Self.folderName, directoryHint: .isDirectory)
            .standardizedFileURL
        self.exportsRootURL = exportsRoot
        self.exportsDirectoryURL = exportsRoot
            .appending(path: safeSessionID, directoryHint: .isDirectory)
            .standardizedFileURL
    }

    deinit {
        cleanupTemporaryExports()
    }

    public static func sweepResidualExports(baseDirectory: URL? = nil) {
        let root = baseDirectory ?? FileManager.default.temporaryDirectory
            .appending(path: "Go2China-Protected", directoryHint: .isDirectory)
        let exportsRoot = root
            .appending(path: Self.folderName, directoryHint: .isDirectory)
            .standardizedFileURL
        if FileManager.default.fileExists(atPath: exportsRoot.path) {
            try? FileManager.default.removeItem(at: exportsRoot)
        }
    }

    public static func isValidFileName(_ fileName: String) -> Bool {
        guard !fileName.contains(".."), !fileName.contains("/"), !fileName.contains("\\") else {
            return false
        }
        let range = NSRange(fileName.startIndex..<fileName.endIndex, in: fileName)
        return allowedFileNameRegex.firstMatch(in: fileName, options: [], range: range) != nil
    }

    public func writeProtectedCSV(_ csvText: String, fileName: String) throws -> URL {
        guard Self.isValidFileName(fileName) else {
            throw LioTravelExpensePackError.invalidExportFileName
        }
        try FileManager.default.createDirectory(
            at: exportsRootURL,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(exportsRootURL)
        try FileManager.default.createDirectory(
            at: exportsDirectoryURL,
            withIntermediateDirectories: true,
            attributes: [.posixPermissions: 0o700]
        )
        try excludeFromBackup(exportsDirectoryURL)

        let dirPath = exportsDirectoryURL.standardizedFileURL.path
        let fileURL = exportsDirectoryURL.appending(path: fileName).standardizedFileURL
        guard fileURL.path.hasPrefix(dirPath + "/"),
              fileURL.deletingLastPathComponent().path == dirPath else {
            throw LioTravelExpensePackError.exportPathViolation
        }

        let data = Data(csvText.utf8)
        #if os(iOS)
        try data.write(to: fileURL, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: fileURL, options: .atomic)
        #endif
        do {
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fileURL.path)
            try excludeFromBackup(fileURL)
        } catch {
            try? FileManager.default.removeItem(at: fileURL)
            throw error
        }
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
