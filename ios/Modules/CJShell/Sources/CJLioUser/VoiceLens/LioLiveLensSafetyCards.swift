import Foundation

// MARK: - 1. Local-Only Menu Allergen Matcher & Anti-Guarantee Guard

public enum LioVoiceLensAllergenTag: String, CaseIterable, Equatable, Hashable, Sendable {
    case peanut
    case treeNut = "tree_nut"
    case shellfish
    case fish
    case egg
    case dairy
    case gluten
    case soy
    case sesame
    case pork
    case beef
    case lamb
    case alcohol
    case coriander
    case animalBroth = "animal_broth"

    internal var menuIngredient: LioMenuIngredient {
        switch self {
        case .peanut: .peanut
        case .treeNut: .treeNut
        case .shellfish: .shellfish
        case .fish: .fish
        case .egg: .egg
        case .dairy: .dairy
        case .gluten: .gluten
        case .soy: .soy
        case .sesame: .sesame
        case .pork: .pork
        case .beef: .beef
        case .lamb: .lamb
        case .alcohol: .alcohol
        case .coriander: .coriander
        case .animalBroth: .animalBroth
        }
    }
}

public struct LioLiveLensAllergenAlert: Identifiable, Equatable, Sendable {
    public let id: String
    public let dishNameZH: String
    public let bboxNorm: LioNormalizedBox
    public let matchedTags: [LioVoiceLensAllergenTag]
    public let matchedLocalCardTerms: [String]
}

public enum LioLiveLensAllergenMatcher {
    private static let forbiddenGuaranteeRegex = try! NSRegularExpression(
        pattern: #"安全|不含|素食|全素|纯素|清真|无(?:花生|坚果|海鲜|虾|蟹|鱼|蛋|奶|麸质|麦|大豆|芝麻|酒|猪|牛|羊|肉|过敏)|\b(?:safe|free of|vegetarians?|vegans?|halal|[a-z]+-free|does not contain|doesn't contain|contains no|no (?:pork|beef|meat|nuts?|peanuts?|shellfish|fish|eggs?|dairy|milk|gluten|wheat|soy|sesame|alcohol))\b"#,
        options: [.caseInsensitive]
    )

    public static func containsForbiddenAbsenceGuarantee(_ text: String) -> Bool {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        return forbiddenGuaranteeRegex.firstMatch(in: text, options: [], range: range) != nil
    }

    /// Matches server-returned `contains` strictly ON-DEVICE against on-device allergen tags and `LocalMedicalCard`.
    /// User allergens NEVER leave the phone.
    internal static func matchOnDevice(
        dish: LioMenuDish,
        bbox: LioNormalizedBox,
        tags: [LioVoiceLensAllergenTag],
        localMedicalCard: LocalMedicalCard? = nil
    ) -> LioLiveLensAllergenAlert? {
        var matchedTags: [LioVoiceLensAllergenTag] = []
        for tag in tags {
            if tag == .treeNut {
                if dish.contains[.treeNut] != nil || dish.contains[.peanut] != nil {
                    matchedTags.append(tag)
                }
            } else if dish.contains[tag.menuIngredient] != nil {
                matchedTags.append(tag)
            }
        }
        var cardTerms: [String] = []
        if let rawAllergies = localMedicalCard?[.foodAllergies], !rawAllergies.isEmpty {
            let tokens = rawAllergies
                .components(separatedBy: CharacterSet(charactersIn: ",，、;；\n"))
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { $0.count >= 2 }
            let haystack = "\(dish.nameZH ?? "") \(dish.nameEN) \(dish.ingredientsZH) \(dish.ingredientsEN)".lowercased()
            for token in tokens where haystack.contains(token.lowercased()) {
                cardTerms.append(token)
            }
        }
        guard !matchedTags.isEmpty || !cardTerms.isEmpty else { return nil }
        return LioLiveLensAllergenAlert(
            id: dish.id,
            dishNameZH: dish.nameZH ?? dish.nameEN,
            bboxNorm: bbox,
            matchedTags: matchedTags,
            matchedLocalCardTerms: cardTerms
        )
    }
}

// MARK: - 2. Restaurant Hidden Charge Cards (5 Objective Neutral Categories)

public enum LioHiddenChargeKind: String, CaseIterable, Identifiable, Equatable, Hashable, Sendable {
    case teaCoverFee = "tea_cover_fee"
    case tablewareTissueFee = "tableware_tissue_fee"
    case hotpotBaseSauce = "hotpot_base_sauce"
    case serviceChargeMinSpend = "service_charge_min_spend"
    case marketPriceByWeight = "market_price_by_weight"

    public var id: String { rawValue }

    public var isHighCaution: Bool {
        self == .marketPriceByWeight || self == .serviceChargeMinSpend
    }

    public var showCardZH: String {
        switch self {
        case .teaCoverFee:
            "您好，请问茶位费或餐位费是每位多少钱？谢谢！"
        case .tablewareTissueFee:
            "您好，请问塑封餐具和纸巾需要额外收费吗？未拆封可以退吗？谢谢！"
        case .hotpotBaseSauce:
            "您好，请问锅底费和自助调料台分别是怎么计费的？谢谢！"
        case .serviceChargeMinSpend:
            "您好，请问这里有服务费、包间费或最低消费吗？谢谢！"
        case .marketPriceByWeight:
            "您好，请问这道按时价或称重的菜是按斤（500克）还是按两（50克）计价？称重总价大概多少？谢谢！"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .teaCoverFee:
            return language.pick(
                en: "Tea / Cover Charge",
                zh: "茶位费 / 餐位费",
                fr: "Frais de thé / couvert",
                ja: "茶位費・席料",
                ru: "Сбор за чай / посадку",
                es: "Cargo de té / cubierto",
                ko: "차자리비 / 테이블 이용료",
                de: "Tee- / Gedeckgebühr"
            )
        case .tablewareTissueFee:
            return language.pick(
                en: "Sealed Tableware / Tissue Fee",
                zh: "消毒餐具 / 纸巾费",
                fr: "Vaisselle scellée / mouchoirs",
                ja: "包装食器・ティッシュ代",
                ru: "Запечатанная посуда / салфетки",
                es: "Vajilla sellada / pañuelos",
                ko: "포장 식기 / 티슈 요금",
                de: "Eingeschweißtes Geschirr / Tücher"
            )
        case .hotpotBaseSauce:
            return language.pick(
                en: "Hotpot Broth & Sauce Bar",
                zh: "锅底费 / 自助小料费",
                fr: "Bouillon hotpot & sauces",
                ja: "火鍋スープ代・タレバー代",
                ru: "Бульон и соус-бар",
                es: "Caldo hotpot y barra de salsas",
                ko: "훠궈 육수비 / 소스바 요금",
                de: "Hotpot-Brühe & Soßenbar"
            )
        case .serviceChargeMinSpend:
            return language.pick(
                en: "Service Charge / Minimum Spend",
                zh: "服务费 / 最低消费 / 包间费",
                fr: "Frais de service / minimum",
                ja: "サービス料・最低利用額",
                ru: "Сервисный сбор / мин. чек",
                es: "Cargo de servicio / mínimo",
                ko: "봉사료 / 최소 주문 금액",
                de: "Servicegebühr / Mindestverzehr"
            )
        case .marketPriceByWeight:
            return language.pick(
                en: "Market Price / Weight Pricing (500g vs 50g)",
                zh: "时价 / 按斤或按两称重计价",
                fr: "Prix du marché / au poids",
                ja: "時価・量り売り（500g／50g）",
                ru: "Рыночная цена / по весу",
                es: "Precio de mercado / por peso",
                ko: "시가 / 중량(500g·50g) 계량",
                de: "Tagespreis / Gewichtspreis"
            )
        }
    }

    public func neutralNote(_ language: LioLanguage) -> String {
        switch self {
        case .teaCoverFee:
            return language.pick(
                en: "Common per-guest fee in Cantonese and Chinese restaurants; confirm the per-person rate.",
                zh: "粤菜、早茶及部分中餐馆常见按人头计费项，可向店员确认单价。",
                fr: "Frais par personne fréquents en Chine ; confirme le tarif par convive.",
                ja: "中華料理店で一般的な1名ごとの料金です。店員に単価をご確認ください。",
                ru: "Обычный сбор с человека в китайских ресторанах; уточни тариф.",
                es: "Cargo habitual por persona en restaurantes chinos; confirma el importe.",
                ko: "중식당에서 흔한 1인당 요금입니다. 직원에게 단가를 확인하세요.",
                de: "Übliche Gebühr pro Gast in chinesischen Restaurants; Preis kurz erfragen."
            )
        case .tablewareTissueFee:
            return language.pick(
                en: "Shrink-wrapped tableware & tissues usually bill once opened (¥1–¥5); unopened packs can often be returned.",
                zh: "塑封餐具与盒装纸巾通常拆封才收费（常见 ¥1–¥5），未拆封一般可免费退回。",
                fr: "Vaisselle sous film et mouchoirs facturés si ouverts (¥1–¥5) ; fermés, souvent repris.",
                ja: "包装食器・ティッシュは開封時課金（¥1〜¥5）が多く、未開封なら返却可能な場合があります。",
                ru: "Обычно оплачивается при вскрытии (¥1–¥5); запечатанные наборы можно вернуть.",
                es: "Se cobran al abrirse (¥1–¥5); sin abrir normalmente pueden devolverse.",
                ko: "개봉 시 요금(¥1~¥5)이 부과되며 미개봉 시 반납할 수 있습니다.",
                de: "Wird meist erst beim Öffnen berechnet (¥1–¥5); ungeöffnet oft rückgabefähig."
            )
        case .hotpotBaseSauce:
            return language.pick(
                en: "Hotpot broth bases and self-serve sauce bars are normally billed separately from dishes.",
                zh: "火锅店锅底费与自助小料台通常与菜品分开计费，点单前可确认。",
                fr: "Le bouillon et le bar à sauces du hotpot sont facturés séparément des plats.",
                ja: "火鍋のスープとタレバーは具材と別料金が一般的です。",
                ru: "Бульон для хого и соус-бар обычно считаются отдельно от блюд.",
                es: "El caldo y la barra de salsas suelen cobrarse aparte de los platos.",
                ko: "훠궈 육수와 셀프 소스바는 메뉴와 별도로 과금되는 것이 일반적입니다.",
                de: "Brühe und Soßenbar werden beim Hotpot meist getrennt berechnet."
            )
        case .serviceChargeMinSpend:
            return language.pick(
                en: "Menu notes a service percentage, room fee, or minimum spend; check your itemized bill.",
                zh: "菜单标有服务费、包间费或最低消费说明，结账时请查看账目明细。",
                fr: "Frais de service, salon privé ou minimum indiqués ; vérifie la note détaillée.",
                ja: "サービス料・個室料・最低利用額の記載があります。会計時に明細をご確認ください。",
                ru: "В меню указан сервисный сбор, плата за комнату или минимальный заказ.",
                es: "El menú menciona cargo de servicio, sala o mínimo; revisa la cuenta.",
                ko: "봉사료, 룸 차지 또는 최소 주문 안내가 있습니다. 결제 전 명세를 확인하세요.",
                de: "Servicegebühr, Raumzuschlag oder Mindestverzehr angegeben – Rechnung prüfen."
            )
        case .marketPriceByWeight:
            return language.pick(
                en: "Confirm in writing before ordering whether the price is per 500g (斤) or 50g (两) and confirm the weighed total.",
                zh: "重要提醒：点单前请务必书面确认单价按 500g（斤）还是 50g（两）计费及称重总价。",
                fr: "Confirme par écrit si le prix est par 500 g (斤) ou 50 g (两) et le total pesé.",
                ja: "注文前に500g（斤）か50g（両）かと計量後合計を書面でご確認ください。",
                ru: "До заказа письменно уточни цену за 500 г (斤) или 50 г (两) и итоговую сумму.",
                es: "Confirma por escrito si el precio es por 500 g (斤) o 50 g (两) y el total.",
                ko: "주문 전 500g(근)인지 50g(량)인지와 계량 총액을 서면으로 꼭 확인하세요.",
                de: "Vor Bestellung schriftlich klären, ob Preis pro 500 g (斤) oder 50 g (两) gilt."
            )
        }
    }
}

public struct LioHiddenChargeItem: Identifiable, Equatable, Sendable {
    public var id: String { kind.rawValue }
    public let kind: LioHiddenChargeKind
    public let printedPriceText: String? // Strictly nil when no printed price exists; NEVER invented!
    public let sourceLine: String
}

public enum LioHiddenChargeDetector {
    private static let priceRegex = try! NSRegularExpression(
        pattern: #"(?:¥|￥)\s*\d{1,4}(?:\.\d{1,2})?(?:\s*/\s*(?:位|人|份|锅|斤|两|500g|50g|盒|包))?|\d{1,4}(?:\.\d{1,2})?\s*(?:元|块)(?:\s*/\s*(?:位|人|份|锅|斤|两|500g|50g|盒|包))?|\d{1,2}\s*%"#,
        options: []
    )
    private static let rules: [(LioHiddenChargeKind, [String])] = [
        (.teaCoverFee, ["茶位费", "茶水费", "餐位费", "席位费", "茶芥"]),
        (.tablewareTissueFee, ["消毒餐具", "餐具费", "纸巾费", "湿巾费", "餐巾纸"]),
        (.hotpotBaseSauce, ["锅底费", "鸳鸯锅", "调料费", "自助小料", "油碟费", "小料费", "蘸料费"]),
        (.serviceChargeMinSpend, ["服务费", "最低消费", "包间费", "包房费", "加收10%", "加收15%"]),
        (.marketPriceByWeight, ["时价", "按斤", "按两", "/斤", "/两", "每斤", "每两", "/500g", "/50g"]),
    ]

    public static func detect(in ocrLines: [String]) -> [LioHiddenChargeItem] {
        var found: [LioHiddenChargeItem] = []
        var seen: Set<LioHiddenChargeKind> = []
        for raw in ocrLines {
            let norm = LioLiveLensPrivacyGate.normalizeForPrivacyScan(raw).trimmingCharacters(in: .whitespacesAndNewlines)
            guard !norm.isEmpty else { continue }
            for (kind, keywords) in rules where !seen.contains(kind) {
                if keywords.contains(where: { norm.contains($0) }) {
                    seen.insert(kind)
                    let range = NSRange(norm.startIndex..<norm.endIndex, in: norm)
                    let printedPrice: String?
                    if let m = priceRegex.firstMatch(in: norm, options: [], range: range),
                       let r = Range(m.range, in: norm) {
                        printedPrice = String(norm[r]).trimmingCharacters(in: .whitespaces)
                    } else {
                        printedPrice = nil
                    }
                    found.append(LioHiddenChargeItem(kind: kind, printedPriceText: printedPrice, sourceLine: String(norm.prefix(80))))
                }
            }
        }
        return found
    }
}

// MARK: - 3. Strict ADR-0018 §2.4 Pharmacist-Gated OTC Card Evaluator (ZERO Hardcoded Drug Maps!)

public enum LioOTCPhysicalBadge: String, Equatable, Hashable, Sendable {
    case otcRed = "otc_red"
    case otcGreen = "otc_green"
    case rxReferenceOnly = "rx_reference_only"
    case externalOnly = "external_only"
}

public enum LioOTCPhysicalRouteMark: String, Equatable, Hashable, Sendable {
    case doNotSwallowWarning = "do_not_swallow"
    case externalMark = "external_only"
    case oralMark = "oral_mark"
}

/// Verified pharmacist record projected from backend `bilingual_meds.py` (`review_status == 'verified'`).
/// Never synthesized locally or hardcoded in iOS client code.
public struct LioPharmacistVerifiedMedication: Equatable, Sendable {
    public let medicationID: String
    public let genericNameEN: String
    public let genericNameZH: String
    public let otcClass: String
    public let reviewStatus: String
    public let pharmacistVerifiedBy: String
    public let verifiedAt: Date
    public let disclaimerVersion: String

    public init(
        medicationID: String,
        genericNameEN: String,
        genericNameZH: String,
        otcClass: String,
        reviewStatus: String,
        pharmacistVerifiedBy: String,
        verifiedAt: Date,
        disclaimerVersion: String
    ) {
        self.medicationID = medicationID
        self.genericNameEN = genericNameEN
        self.genericNameZH = genericNameZH
        self.otcClass = otcClass
        self.reviewStatus = reviewStatus
        self.pharmacistVerifiedBy = pharmacistVerifiedBy
        self.verifiedAt = verifiedAt
        self.disclaimerVersion = disclaimerVersion
    }

    /// Mirrors `bilingual_meds.is_pharmacist_verified` fail-closed gate strictly.
    public func isValidPharmacistVerified(now: Date = .now) -> Bool {
        reviewStatus == "verified"
            && !pharmacistVerifiedBy.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !disclaimerVersion.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && verifiedAt <= now
    }
}

public struct LioVoiceLensOTCCard: Equatable, Sendable {
    public let badges: [LioOTCPhysicalBadge]
    public let routeMarks: [LioOTCPhysicalRouteMark]
    public let nmpaApprovalCodes: [String]
    public let batchExpiryMarks: [String]
    public let doNotSwallowWarning: Bool
    public let classifiedAsOral: Bool
    public let pharmacistVerificationRequired: Bool
    public let verifiedMedication: LioPharmacistVerifiedMedication?
    public let localDrugAllergyHits: [String]
    public let pharmacistShowCardZH: String
    public let emergencyNumberCN: String
    public let disclaimerVersion: String
    public let blockedForMedicalRedline: Bool
    public let blockedForPrivacyPII: Bool
}

public enum LioVoiceLensOTCEvaluator {
    public static let emergencyNumberCN = "120"
    public static let disclaimerVersion = "med-bilingual-v1"

    private static func compile(_ pattern: String, caseInsensitive: Bool = true) -> NSRegularExpression {
        try! NSRegularExpression(pattern: pattern, options: caseInsensitive ? [.caseInsensitive] : [])
    }

    private static let nmpaCodeRegex = compile(#"(?:国药准字[A-Za-z]{1,2}\s*[0-9]{7,8}|国食健注[A-Za-z]\s*[0-9]{8})"#, caseInsensitive: false)
    private static let mfgRegex = compile(#"生产日期\s*[:：]?\s*[0-9]{4}(?:[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?)?"#, caseInsensitive: false)
    private static let expRegex = compile(#"有效期(?:至)?\s*[:：]?\s*(?:[0-9]{4}[./年-][0-9]{1,2}(?:[./月-][0-9]{1,2}日?)?|[0-9]{1,3}\s*(?:个月|月|年|天))"#, caseInsensitive: false)
    private static let lotRegex = compile(#"(?:产品|生产)?批号\s*[:：]?\s*[A-Za-z0-9._-]{2,24}"#, caseInsensitive: false)

    // Isolated display-only dosage number stripper (NEVER strips `用法用量：...` clauses before redline/negation!)
    private static let displayDosageStripRegex = compile(
        #"(?:一次\s*(?:\d+|[一二三四五六七八九十两半]+)\s*(?:片|粒|袋|包|颗|丸|滴|支|瓶|毫升|毫克|克|ml|mg|g)|一日\s*(?:\d+|[一二三四五六七八九十]+)\s*次)"#
    )

    // Hard clinical/dosage/diagnosis/prescription/hospital-commission redline blocker (ADR-0018 §2.4)
    private static let medicalRedlineRegex = compile(
        #"\bdosage_advice\b|\bcure_claim\b|\bhospital_commission\b|\breferral_fee\b|\btake\s+(?:\d+|one|two|three|four|five)\s*(?:mg|ml|tablet|tablets|pill|pills|capsule|capsules)\b|\b(?:prescribe|prescription\s+advice|what\s+dose|how\s+many\s+(?:pills|tablets|capsules))\b|\bdiagnos(?:e|es|ed|ing|is)\s*(?:[:\-]|(?:you|with|your)\b)|\b(?:guaranteed?\s+cure|will\s+(?:cure|heal)|100%\s*(?:effective|cure))\b|\bhospital\s+(?:commission|kick[\s-]?backs?|rebates?)\b|剂量建议|建议剂量|用药剂量|用药指导|用药建议|每次(?:服用|口服|外用|服|吃|喝|用)?(?:\d+|[一二三四五六七八九十两半]+)(?:片|粒|袋|包|颗|丸|滴|支|瓶|毫升|毫克|克)|每日(?:\d+|[一二三四五六七八九十]+)次|一天(?:\d+|[一二三四五六七八九十]+)次|诊断结果|医疗诊断|临床诊断|确诊为|包治|根治|治愈率|治愈保证|疗效保证|药到病除|医院返佣|医院回扣|医院提成|转诊费|渠道返点|开处方|处方建议|帮我开药|吃几片|吃几粒|一次吃多少"#
    )

    // CRITICAL SAFETY NEGATION REGEX (bounded <=16 chars inside clause, never crossing commas/sentences,
    // never matching `非处方药`): catches `严禁口服`, `外用 严禁儿童口服`, `严禁入眼及口服`, `切勿误服、口服`, etc.
    private static let negatedOralZHRegex = compile(
        #"(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|切莫|严忌|不宜|勿|忌|禁|非供|非用于)[^\n。；;!！，,]{0,16}?(?:口服|内服|吞服)"#,
        caseInsensitive: false
    )
    private static let negatedOralENRegex = compile(
        #"(?:\b(?:do\s+not|don't|never|not\s+for)\s+(?:[^\n.;!,]{0,30}?\b)?(?:swallow|ingest|oral|orally|internal\s+use)\b|\bexternal\s+use\s+only\b)"#
    )
    private static let negatedExternalZHRegex = compile(
        #"(?:严禁|禁止|不可|不得|不能|切勿|请勿|切忌|禁供|不供|切莫|严忌|不宜|勿|忌|禁|非供|非用于)[^\n。；;!！，,]{0,16}?外用"#,
        caseInsensitive: false
    )

    /// Evaluates OTC packaging OCR lines strictly under ADR-0018 §2.4:
    ///   1) Runs `medicalRedlineRegex` FIRST on the FULL normalized text (never pre-strips clauses!).
    ///   2) Parses safety negation phrases (`严禁口服`, `外用 严禁儿童口服`, `严禁入眼及口服`, `切勿误服、口服`,
    ///      `Do NOT swallow`) FIRST on the FULL normalized text so negation warnings can never be erased!
    ///   3) Strips only isolated dosage numbers before extracting physical packaging marks.
    ///   4) Zero hardcoded bilingual drug/ingredient tables; local-only drug allergy collision.
    internal static func evaluate(
        ocrLines: [String],
        verifiedMedication: LioPharmacistVerifiedMedication? = nil,
        localMedicalCard: LocalMedicalCard? = nil,
        now: Date = .now
    ) -> LioVoiceLensOTCCard {
        if LioLiveLensPrivacyGate.detectSensitiveDocumentOrPlate(in: ocrLines) != nil {
            return makeBlockedCard(medicalRedline: false, privacyPII: true)
        }

        let joined = ocrLines.map(LioLiveLensPrivacyGate.normalizeForPrivacyScan).joined(separator: "\n")
        let fullRange = NSRange(joined.startIndex..<joined.endIndex, in: joined)

        // Step 1: Hard redline check FIRST on FULL normalized text (zero greedy pre-stripping bypass!)
        if medicalRedlineRegex.firstMatch(in: joined, options: [], range: fullRange) != nil {
            return makeBlockedCard(medicalRedline: true, privacyPII: false)
        }

        // Step 2: Safety negation parsing FIRST on FULL normalized text BEFORE any dosage stripping!
        let hasDoNotSwallow = negatedOralZHRegex.firstMatch(in: joined, options: [], range: fullRange) != nil
            || negatedOralENRegex.firstMatch(in: joined, options: [], range: fullRange) != nil
        let hasNegatedExternal = negatedExternalZHRegex.firstMatch(in: joined, options: [], range: fullRange) != nil

        let scrubbedOral1 = negatedOralZHRegex.stringByReplacingMatches(in: joined, options: [], range: fullRange, withTemplate: " ")
        let s1Range = NSRange(scrubbedOral1.startIndex..<scrubbedOral1.endIndex, in: scrubbedOral1)
        let scrubbedOral = negatedOralENRegex.stringByReplacingMatches(in: scrubbedOral1, options: [], range: s1Range, withTemplate: " ")
        let scrubbedExternal = negatedExternalZHRegex.stringByReplacingMatches(in: joined, options: [], range: fullRange, withTemplate: " ")

        let hasPositiveOral = !hasDoNotSwallow && scrubbedOral.contains("口服")
        let hasPositiveExternal = !hasNegatedExternal && (
            scrubbedExternal.contains("外用")
                || scrubbedExternal.range(of: #"\bexternal\s+use\b"#, options: [.regularExpression, .caseInsensitive]) != nil
        )

        // Step 3: Strip isolated dosage numbers before extracting physical packaging marks
        let nonDosage = displayDosageStripRegex.stringByReplacingMatches(in: joined, options: [], range: fullRange, withTemplate: " ")

        // Physical badges
        var badges: [LioOTCPhysicalBadge] = []
        if nonDosage.contains("甲类非处方药") || nonDosage.contains("红标OTC") {
            badges.append(.otcRed)
        }
        if nonDosage.contains("乙类非处方药") || nonDosage.contains("绿标OTC") {
            badges.append(.otcGreen)
        }
        if (nonDosage.contains("处方药") && !nonDosage.contains("非处方药"))
            || nonDosage.range(of: #"\bRx\b"#, options: [.regularExpression, .caseInsensitive]) != nil {
            badges.append(.rxReferenceOnly)
        }

        // NMPA approval codes & batch/mfg/expiry marks
        let nmpaCodes = uniqueMatches(nmpaCodeRegex, in: nonDosage).map { $0.replacingOccurrences(of: " ", with: "") }
        let batchMarks = uniqueMatches(mfgRegex, in: nonDosage)
            + uniqueMatches(lotRegex, in: nonDosage)
            + uniqueMatches(expRegex, in: nonDosage)

        var routeMarks: [LioOTCPhysicalRouteMark] = []
        if hasDoNotSwallow {
            routeMarks.append(.doNotSwallowWarning)
            if !badges.contains(.externalOnly) { badges.append(.externalOnly) }
        }
        if hasPositiveExternal {
            routeMarks.append(.externalMark)
            if !badges.contains(.externalOnly) { badges.append(.externalOnly) }
        }
        if hasPositiveOral {
            routeMarks.append(.oralMark)
        }

        // Strict fail-closed pharmacist verification gate
        let acceptedVerified: LioPharmacistVerifiedMedication?
        if let verifiedMedication, verifiedMedication.isValidPharmacistVerified(now: now) {
            acceptedVerified = verifiedMedication
        } else {
            acceptedVerified = nil
        }

        // Local-only drug allergy token collision (NO hardcoded bilingual drug dict, NO cloud upload!)
        var allergyHits: [String] = []
        if let rawDrugAllergies = localMedicalCard?[.drugAllergies], !rawDrugAllergies.isEmpty {
            let userTokens = rawDrugAllergies
                .components(separatedBy: CharacterSet(charactersIn: ",，、;；\n"))
                .map { LioLiveLensPrivacyGate.normalizeForPrivacyScan($0).trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { $0.count >= 2 }
            let verifiedText = acceptedVerified.map { "\($0.genericNameEN) \($0.genericNameZH)" } ?? ""
            let haystack = "\(nonDosage) \(verifiedText)".lowercased()
            for token in userTokens where haystack.contains(token.lowercased()) {
                allergyHits.append(token)
            }
        }

        return LioVoiceLensOTCCard(
            badges: badges,
            routeMarks: routeMarks,
            nmpaApprovalCodes: nmpaCodes,
            batchExpiryMarks: batchMarks,
            doNotSwallowWarning: hasDoNotSwallow,
            classifiedAsOral: hasPositiveOral,
            pharmacistVerificationRequired: acceptedVerified == nil,
            verifiedMedication: acceptedVerified,
            localDrugAllergyHits: allergyHits,
            pharmacistShowCardZH: LioVoiceLensCopy.otcPharmacistShowCardZH,
            emergencyNumberCN: emergencyNumberCN,
            disclaimerVersion: disclaimerVersion,
            blockedForMedicalRedline: false,
            blockedForPrivacyPII: false
        )
    }

    private static func makeBlockedCard(medicalRedline: Bool, privacyPII: Bool) -> LioVoiceLensOTCCard {
        LioVoiceLensOTCCard(
            badges: [],
            routeMarks: [],
            nmpaApprovalCodes: [],
            batchExpiryMarks: [],
            doNotSwallowWarning: false,
            classifiedAsOral: false,
            pharmacistVerificationRequired: true,
            verifiedMedication: nil,
            localDrugAllergyHits: [],
            pharmacistShowCardZH: LioVoiceLensCopy.otcPharmacistShowCardZH,
            emergencyNumberCN: emergencyNumberCN,
            disclaimerVersion: disclaimerVersion,
            blockedForMedicalRedline: medicalRedline,
            blockedForPrivacyPII: privacyPII
        )
    }

    private static func uniqueMatches(_ regex: NSRegularExpression, in text: String) -> [String] {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        var out: [String] = []
        for match in regex.matches(in: text, options: [], range: range) {
            if let r = Range(match.range, in: text) {
                let item = String(text[r])
                if !out.contains(item) { out.append(item) }
            }
        }
        return out
    }
}
