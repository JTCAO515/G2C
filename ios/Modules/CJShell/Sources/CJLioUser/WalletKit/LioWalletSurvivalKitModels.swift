import Foundation
#if os(iOS) && canImport(PassKit)
import PassKit
#endif

// MARK: - Card Kinds & Violations

public enum LioWalletSurvivalCardKind: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case arrivalTransit = "arrival_transit"
    case hotelTaxi = "hotel_taxi"
    case dietaryAllergy = "dietary_allergy"
    case emergencySOS = "emergency_sos"

    public var id: String { rawValue }
}

public enum LioWalletSurvivalPIIViolation: Error, Equatable, Hashable, Sendable {
    case passport
    case nationalID
    case phoneNumber
    case emailAddress
    case roomNumber
    case guestFullName
    case bookingReference
    case bankCard
    case cvv
    case iban
    case nonChineseBrightFace
    case invalidBrightFaceAck
    case externalSteeringCopy
    case emptyRequiredField
    case invalidConfiguration
}

public enum LioWalletAllergen: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case peanut
    case treeNut = "tree_nut"
    case shellfish
    case fish
    case egg
    case dairy
    case wheat
    case soy
    case sesame

    public var id: String { rawValue }

    public var chineseLabel: String {
        switch self {
        case .peanut: "花生"
        case .treeNut: "坚果"
        case .shellfish: "虾蟹贝类"
        case .fish: "鱼"
        case .egg: "鸡蛋"
        case .dairy: "乳制品"
        case .wheat: "麸质"
        case .soy: "大豆"
        case .sesame: "芝麻"
        }
    }

    public func localizedLabel(_ language: LioLanguage) -> String {
        switch self {
        case .peanut:
            language.pick(en: "Peanuts", zh: "花生", fr: "Arachides", ja: "ピーナッツ", ru: "Арахис", es: "Cacahuetes", ko: "땅콩", de: "Erdnüsse")
        case .treeNut:
            language.pick(en: "Tree nuts", zh: "坚果", fr: "Fruits à coque", ja: "ナッツ類", ru: "Орехи", es: "Frutos secos", ko: "견과류", de: "Schalenfrüchte")
        case .shellfish:
            language.pick(en: "Shellfish", zh: "虾蟹贝类", fr: "Crustacés", ja: "甲殻類・貝類", ru: "Моллюски и ракообразные", es: "Mariscos", ko: "갑각류·조개류", de: "Schalentiere")
        case .fish:
            language.pick(en: "Fish", zh: "鱼", fr: "Poisson", ja: "魚", ru: "Рыба", es: "Pescado", ko: "생선", de: "Fisch")
        case .egg:
            language.pick(en: "Eggs", zh: "鸡蛋", fr: "Œufs", ja: "卵", ru: "Яйца", es: "Huevos", ko: "달걀", de: "Eier")
        case .dairy:
            language.pick(en: "Dairy", zh: "乳制品", fr: "Produits laitiers", ja: "乳製品", ru: "Молочные продукты", es: "Lácteos", ko: "유제품", de: "Milchprodukte")
        case .wheat:
            language.pick(en: "Gluten", zh: "麸质", fr: "Gluten", ja: "グルテン", ru: "Глютен", es: "Gluten", ko: "글루텐", de: "Gluten")
        case .soy:
            language.pick(en: "Soy", zh: "大豆", fr: "Soja", ja: "大豆", ru: "Соя", es: "Soja", ko: "대두", de: "Soja")
        case .sesame:
            language.pick(en: "Sesame", zh: "芝麻", fr: "Sésame", ja: "ごま", ru: "Кунжут", es: "Sésamo", ko: "참깨", de: "Sesam")
        }
    }
}

public enum LioWalletDietaryRule: String, CaseIterable, Codable, Hashable, Identifiable, Sendable {
    case halal
    case noPork = "no_pork"
    case vegetarian
    case vegan
    case noAlcohol = "no_alcohol"
    case noSpicy = "no_spicy"
    case noCoriander = "no_coriander"

    public var id: String { rawValue }

    public var staffSentenceZH: String {
        switch self {
        case .halal: "我只吃清真食品，请不要放猪肉和酒，也请不要用猪油。"
        case .noPork: "我不吃猪肉，也请不要用猪油。"
        case .vegetarian: "我吃素，请不要放肉、鱼和海鲜，也不要用肉汤和猪油。"
        case .vegan: "我吃纯素，请不要放肉、海鲜、蛋、奶、蜂蜜和动物油。"
        case .noAlcohol: "请不要放料酒或酒精。"
        case .noSpicy: "请不要放辣椒。"
        case .noCoriander: "请不要放香菜。"
        }
    }

    public func localizedLabel(_ language: LioLanguage) -> String {
        switch self {
        case .halal:
            language.pick(en: "Halal", zh: "清真", fr: "Halal", ja: "ハラール", ru: "Халяль", es: "Halal", ko: "할랄", de: "Halal")
        case .noPork:
            language.pick(en: "No pork", zh: "不吃猪肉", fr: "Sans porc", ja: "豚肉なし", ru: "Без свинины", es: "Sin cerdo", ko: "돼지고기 제외", de: "Ohne Schweinefleisch")
        case .vegetarian:
            language.pick(en: "Vegetarian", zh: "素食", fr: "Végétarien", ja: "ベジタリアン", ru: "Вегетарианское", es: "Vegetariano", ko: "채식", de: "Vegetarisch")
        case .vegan:
            language.pick(en: "Vegan", zh: "纯素", fr: "Végan", ja: "ヴィーガン", ru: "Веганское", es: "Vegano", ko: "비건", de: "Vegan")
        case .noAlcohol:
            language.pick(en: "No alcohol", zh: "不含酒", fr: "Sans alcool", ja: "アルコールなし", ru: "Без алкоголя", es: "Sin alcohol", ko: "알코올 제외", de: "Ohne Alkohol")
        case .noSpicy:
            language.pick(en: "No spicy", zh: "不吃辣", fr: "Non épicé", ja: "辛さなし", ru: "Не острое", es: "Sin picante", ko: "안 맵게", de: "Nicht scharf")
        case .noCoriander:
            language.pick(en: "No coriander", zh: "不吃香菜", fr: "Sans coriandre", ja: "パクチーなし", ru: "Без кинзы", es: "Sin cilantro", ko: "고수 제외", de: "Ohne Koriander")
        }
    }
}

// MARK: - Verified Reference Hub & Embassy Entries

public struct LioWalletArrivalHub: Equatable, Hashable, Sendable {
    public let code: String
    public let isMainlandCN: Bool
    public let nameZH: String
    public let nameEN: String
    public let defaultTerminal: String
    public let terminals: [String]
    public let terminalBrightFaceZH: [String: String]
    public let addressBrightFaceZH: [String: String]
    public let expressEN: String
    public let expressZH: String
    public let officialURL: String

    public static let verifiedCatalog: [String: LioWalletArrivalHub] = [
        "PVG": LioWalletArrivalHub(
            code: "PVG",
            isMainlandCN: true,
            nameZH: "上海浦东国际机场",
            nameEN: "Shanghai Pudong International Airport",
            defaultTerminal: "T2",
            terminals: ["T1", "T2"],
            terminalBrightFaceZH: [
                "T1": "上海浦东国际机场一号航站楼国际出发",
                "T2": "上海浦东国际机场二号航站楼国际出发",
            ],
            addressBrightFaceZH: [
                "T1": "上海市浦东新区迎宾高速六千号一号航站楼出发层",
                "T2": "上海市浦东新区迎宾高速六千号二号航站楼出发层",
            ],
            expressEN: "Maglev / Metro Line 2",
            expressZH: "磁悬浮 / 地铁2号线",
            officialURL: "https://s.nia.gov.cn"
        ),
        "PEK": LioWalletArrivalHub(
            code: "PEK",
            isMainlandCN: true,
            nameZH: "北京首都国际机场",
            nameEN: "Beijing Capital International Airport",
            defaultTerminal: "T3",
            terminals: ["T2", "T3"],
            terminalBrightFaceZH: [
                "T2": "北京首都国际机场二号航站楼国际出发",
                "T3": "北京首都国际机场三号航站楼国际出发",
            ],
            addressBrightFaceZH: [
                "T2": "北京市顺义区首都机场二号航站楼二层国际出发",
                "T3": "北京市顺义区首都机场三号航站楼四层国际出发",
            ],
            expressEN: "Capital Airport Express (Sanyuanqiao / Dongzhimen)",
            expressZH: "首都机场线（三元桥 / 东直门）",
            officialURL: "https://s.nia.gov.cn"
        ),
        "PKX": LioWalletArrivalHub(
            code: "PKX",
            isMainlandCN: true,
            nameZH: "北京大兴国际机场",
            nameEN: "Beijing Daxing International Airport",
            defaultTerminal: "Main",
            terminals: ["Main"],
            terminalBrightFaceZH: [
                "Main": "北京大兴国际机场国际出发",
            ],
            addressBrightFaceZH: [
                "Main": "北京市大兴区榆垡镇苑景路北京大兴国际机场四层国际出发",
            ],
            expressEN: "Daxing Airport Express (Caoqiao)",
            expressZH: "大兴机场线（草桥）",
            officialURL: "https://s.nia.gov.cn"
        ),
        "CAN": LioWalletArrivalHub(
            code: "CAN",
            isMainlandCN: true,
            nameZH: "广州白云国际机场",
            nameEN: "Guangzhou Baiyun International Airport",
            defaultTerminal: "T2",
            terminals: ["T2", "T3"],
            terminalBrightFaceZH: [
                "T2": "广州白云国际机场二号航站楼国际出发",
                "T3": "广州白云国际机场三号航站楼国际出发",
            ],
            addressBrightFaceZH: [
                "T2": "广东省广州市白云区机场大道白云国际机场二号航站楼三层国际出发",
                "T3": "广东省广州市白云区广州白云国际机场三号航站楼国际出发层",
            ],
            expressEN: "Metro Line 3 (T2) / Intercity Rail or Shuttle (T3)",
            expressZH: "广州地铁3号线（T2）/ 城际或接驳线（T3）",
            officialURL: "https://s.nia.gov.cn"
        ),
        "TFU": LioWalletArrivalHub(
            code: "TFU",
            isMainlandCN: true,
            nameZH: "成都天府国际机场",
            nameEN: "Chengdu Tianfu International Airport",
            defaultTerminal: "T1",
            terminals: ["T1", "T2"],
            terminalBrightFaceZH: [
                "T1": "成都天府国际机场一号航站楼国际出发",
                "T2": "成都天府国际机场二号航站楼国际出发",
            ],
            addressBrightFaceZH: [
                "T1": "四川省成都市简阳市空港大道天府国际机场一号航站楼四层国际出发",
                "T2": "四川省成都市简阳市空港大道天府国际机场二号航站楼四层国际出发",
            ],
            expressEN: "Chengdu Metro Line 18 Express",
            expressZH: "成都地铁18号线快线",
            officialURL: "https://s.nia.gov.cn"
        ),
        "HKG": LioWalletArrivalHub(
            code: "HKG",
            isMainlandCN: false,
            nameZH: "香港国际机场",
            nameEN: "Hong Kong International Airport",
            defaultTerminal: "T1",
            terminals: ["T1"],
            terminalBrightFaceZH: [
                "T1": "香港国际机场一号客运大楼离境大堂",
            ],
            addressBrightFaceZH: [
                "T1": "香港大屿山赤鱲角香港国际机场一号客运大楼七层离境大堂",
            ],
            expressEN: "MTR Airport Express",
            expressZH: "港铁机场快线",
            officialURL: "https://www.nia.gov.cn/"
        ),
    ]
}

public struct LioWalletVerifiedEmbassy: Equatable, Hashable, Sendable {
    public let countryCode: String
    public let nameZH: String
    public let nameEN: String
    public let addressZH: String
    public let switchboard: String

    /// Verified entries mirrored from `LocalSupportDirectory.v1.json`.
    public static let verifiedCatalog: [String: LioWalletVerifiedEmbassy] = [
        "US": .init(countryCode: "US", nameZH: "美利坚合众国驻华大使馆", nameEN: "Embassy of the United States of America", addressZH: "北京市朝阳区安家楼路55号", switchboard: "+861085313000"),
        "GB": .init(countryCode: "GB", nameZH: "大不列颠及北爱尔兰联合王国驻华大使馆", nameEN: "Embassy of the United Kingdom", addressZH: "北京市朝阳区光华路11号", switchboard: "+861051924000"),
        "DE": .init(countryCode: "DE", nameZH: "德意志联邦共和国驻华大使馆", nameEN: "Embassy of the Federal Republic of Germany", addressZH: "北京市朝阳区东直门外大街17号", switchboard: "+861085329000"),
        "FR": .init(countryCode: "FR", nameZH: "法兰西共和国驻华大使馆", nameEN: "Embassy of the French Republic", addressZH: "北京市朝阳区天泽路60号", switchboard: "+861085312000"),
        "JP": .init(countryCode: "JP", nameZH: "日本国驻华大使馆", nameEN: "Embassy of Japan", addressZH: "北京市朝阳区亮马桥东街1号", switchboard: "+861085319800"),
        "KR": .init(countryCode: "KR", nameZH: "大韩民国驻华大使馆", nameEN: "Embassy of the Republic of Korea", addressZH: "北京市朝阳区东方东路20号", switchboard: "+861085310700"),
        "ES": .init(countryCode: "ES", nameZH: "西班牙驻华大使馆", nameEN: "Embassy of Spain", addressZH: "北京市朝阳区三里屯路9号", switchboard: "+861065323629"),
        "RU": .init(countryCode: "RU", nameZH: "俄罗斯联邦驻华大使馆", nameEN: "Embassy of the Russian Federation", addressZH: "北京市东城区东直门北中街4号", switchboard: "+861065321381"),
        "AU": .init(countryCode: "AU", nameZH: "澳大利亚驻华大使馆", nameEN: "Embassy of Australia", addressZH: "北京市朝阳区三里屯东直门外大街21号", switchboard: "+861051404111"),
        "CA": .init(countryCode: "CA", nameZH: "加拿大驻华大使馆", nameEN: "Embassy of Canada", addressZH: "北京市朝阳区东直门外大街19号", switchboard: "+861051394000"),
    ]

    public static let verifiedSwitchboards: Set<String> = Set(verifiedCatalog.values.map(\.switchboard))
}

// MARK: - Strict Local Zero-PII Guard

public enum LioWalletSurvivalPIIGuard {
    private static let emailRegex = try! NSRegularExpression(
        pattern: #"[^\s@<>\"'(),;:]+@[^\s@<>\"'(),;:]+\.[A-Za-z]{2,}"#
    )
    private static let cnIDRegex = try! NSRegularExpression(
        pattern: #"(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])"#
    )
    private static let cnMobileRegex = try! NSRegularExpression(
        pattern: #"(?<!\d)(?:\+?86[\s-]?)?1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)"#
    )
    private static let intlPhoneRegex = try! NSRegularExpression(
        pattern: #"(?:(?<!\w)\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)|(?<!\w)(?:\+|00)\d{7,15}(?!\d))"#
    )
    private static let usPhoneRegex = try! NSRegularExpression(
        pattern: #"(?<!\d)(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)"#
    )
    private static let bookingRefRegex = try! NSRegularExpression(
        pattern: #"(?:(?i:\b(?:pnr|record\s*locator|booking\s*(?:ref|code|no|number|#)|confirmation\s*(?:code|no|number|#)|reservation\s*(?:code|no|number|#)|order\s*(?:id|no|number|#)|e-?ticket)\b|订单号|预订号|确认码|预定号))\s*(?:[:=#：]\s*[A-Za-z0-9-]{4,24}|(?:\s+)(?:(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{4,24}|[A-Z]{6}\b))"#
    )
    private static let roomRegex = try! NSRegularExpression(
        pattern: #"(?i)(?:(?<![A-Za-z0-9])(?:room|rm|suite|ste|apt|apartment|unit|chambre|habitaci[oó]n|hab|cuarto|zimmer|wohnung)\b\.?\s*(?:no\.?|nr\.?|num(?:ber)?|#)?\s*[:=#：\-]?\s*[A-Z]?-?\d{1,5}(?:-\d{1,4})?[A-Z]?(?![A-Za-z0-9])|(?:房号|房间号|客房号|套房号|房间|客房|客室番号?|号室|객실\s*(?:번호)?|호실|комната|номер)\s*(?:为|是|no\.?|nr\.?|#|号(?:码)?|番号|번호)?\s*[:=#：\-]?\s*[A-Z]?-?\d{1,5}[A-Z]?|(?<![0-9A-Za-z])(?:[A-Z]?\d{1,3})\s*(?:(?:楼|层)\s*[-#]?\s*\d{2,5}|F(?:\s+|[-#])\d{2,5})[A-Z]?(?:\s*(?:室|房|号房|号室))?(?![0-9A-Za-z])|(?<![0-9A-Za-z])\d{2,5}[A-Z]?\s*(?:号房|房|室|号室|호실?)(?![0-9A-Za-z])|(?<![A-Za-z0-9])#\s*\d{3,5}[A-Za-z]?(?![A-Za-z0-9]))"#
    )
    private static let guestNameRegex = try! NSRegularExpression(
        pattern: #"(?:(?i:\b(?:guest|passenger|traveler|traveller|holder|booked\s+by|name)\s*[:：=]\s*[A-Za-z\u4e00-\u9fff]{2,32}(?:\s+[A-Za-z]{2,32})?)|(?:入住人|旅客姓名|乘客姓名|客人姓名|姓名)\s*[:：=]\s*[\u4e00-\u9fffA-Za-z\s]{2,24}|\b(?:Mr|Mrs|Ms|Miss|Dr)\.\s+[A-Z][a-z]{1,24}\s+[A-Z][a-z]{1,24}\b)"#
    )
    private static let ibanRegex = try! NSRegularExpression(
        pattern: #"(?i)(?<![A-Za-z0-9])[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?![A-Za-z0-9])"#
    )
    private static let steeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/start",
        "buy on web",
        "cheaper on web",
        "avoid apple",
        "bypass iap",
        "网页购买更便宜",
        "去官网买会员",
    ]

    public static func firstViolation(
        in raw: String,
        allowOfficialEmergencyNumbers: Bool = false,
        forbiddenNames: [String] = []
    ) -> LioWalletSurvivalPIIViolation? {
        let variants = LioStrictPIIScanner.normalizedVariants(for: raw)
        guard !variants.isEmpty else { return nil }

        for variant in variants {
            let lower = variant.lowercased()
            if steeringTerms.contains(where: { lower.contains($0) }) {
                return .externalSteeringCopy
            }
            let range = NSRange(variant.startIndex..<variant.endIndex, in: variant)
            if emailRegex.firstMatch(in: variant, range: range) != nil {
                return .emailAddress
            }
            if cnIDRegex.firstMatch(in: variant, range: range) != nil {
                return .nationalID
            }
            var phoneProbe = variant
            if allowOfficialEmergencyNumbers {
                for sw in LioWalletVerifiedEmbassy.verifiedSwitchboards {
                    phoneProbe = phoneProbe.replacingOccurrences(of: sw, with: "")
                }
            }
            let phoneRange = NSRange(phoneProbe.startIndex..<phoneProbe.endIndex, in: phoneProbe)
            if cnMobileRegex.firstMatch(in: phoneProbe, range: phoneRange) != nil
                || intlPhoneRegex.firstMatch(in: phoneProbe, range: phoneRange) != nil
                || usPhoneRegex.firstMatch(in: phoneProbe, range: phoneRange) != nil {
                return .phoneNumber
            }
            if bookingRefRegex.firstMatch(in: variant, range: range) != nil {
                return .bookingReference
            }
            if guestNameRegex.firstMatch(in: variant, range: range) != nil {
                return .guestFullName
            }
            if ibanRegex.firstMatch(in: variant, range: range) != nil {
                return .iban
            }
            if LioWalletPIIGuard.containsForbiddenPII(in: variant, forbidRoomNumber: false) {
                return .passport
            }
            if LioWalletPIIGuard.containsForbiddenPII(in: variant, forbidRoomNumber: true)
                || roomRegex.firstMatch(in: variant, range: range) != nil {
                return .roomNumber
            }
            for forbiddenName in forbiddenNames {
                let normName = LioStrictPIIScanner.normalizedVariants(for: forbiddenName).last?.lowercased() ?? ""
                if normName.count >= 2 && lower.contains(normName) {
                    return .guestFullName
                }
            }
        }
        return nil
    }

    public static func validateBrightFaceChinese(_ text: String) throws {
        guard let norm = LioStrictPIIScanner.normalizedVariants(for: text).first, !norm.isEmpty else {
            throw LioWalletSurvivalPIIViolation.nonChineseBrightFace
        }
        let hasHan = norm.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
        guard hasHan else {
            throw LioWalletSurvivalPIIViolation.nonChineseBrightFace
        }
        let hasDisallowedScript = norm.unicodeScalars.contains { scalar in
            let v = scalar.value
            return (0x41...0x5A).contains(v)
                || (0x61...0x7A).contains(v)
                || (0x3040...0x30FF).contains(v)
                || (0xAC00...0xD7AF).contains(v)
                || (0x0400...0x052F).contains(v)
        }
        guard !hasDisallowedScript else {
            throw LioWalletSurvivalPIIViolation.nonChineseBrightFace
        }
        let greetingCount = norm.components(separatedBy: "您好").count - 1
        let thanksCount = norm.components(separatedBy: "谢谢").count - 1
        guard greetingCount == 1 && thanksCount == 1 else {
            throw LioWalletSurvivalPIIViolation.invalidBrightFaceAck
        }
    }

    public static func validateZeroPII(
        _ card: LioWalletSurvivalCard,
        forbiddenNames: [String] = []
    ) throws {
        let allowSOS = card.kind == .emergencySOS
        try validateBrightFaceChinese(card.brightFaceZH)

        var texts: [String] = [card.id, card.title, card.subtitle, card.badge, card.brightFaceZH]
        if let disclaimer = card.disclaimerText { texts.append(disclaimer) }
        for field in card.primaryFields + card.secondaryFields + card.backFields {
            texts.append(field.label)
            texts.append(field.value)
        }
        for hotline in card.officialHotlines {
            texts.append(hotline.label)
            texts.append(hotline.number)
        }
        for text in texts {
            if let violation = firstViolation(
                in: text,
                allowOfficialEmergencyNumbers: allowSOS,
                forbiddenNames: forbiddenNames
            ) {
                throw violation
            }
        }
    }
}

// MARK: - Card & Kit Models

public struct LioWalletCardField: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let label: String
    public let value: String

    public init(id: String, label: String, value: String) {
        self.id = id
        self.label = label
        self.value = value
    }
}

public struct LioWalletHotline: Equatable, Hashable, Identifiable, Sendable {
    public let id: String
    public let number: String
    public let label: String

    public init(id: String, number: String, label: String) {
        self.id = id
        self.number = number
        self.label = label
    }
}

public struct LioWalletSurvivalCard: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let kind: LioWalletSurvivalCardKind
    public let title: String
    public let subtitle: String
    public let badge: String
    public let brightFaceZH: String
    public let primaryFields: [LioWalletCardField]
    public let secondaryFields: [LioWalletCardField]
    public let backFields: [LioWalletCardField]
    public let disclaimerText: String?
    public let officialHotlines: [LioWalletHotline]
    public let signedPKPassData: Data?

    public init(
        id: String,
        kind: LioWalletSurvivalCardKind,
        title: String,
        subtitle: String,
        badge: String,
        brightFaceZH: String,
        primaryFields: [LioWalletCardField],
        secondaryFields: [LioWalletCardField],
        backFields: [LioWalletCardField],
        disclaimerText: String? = nil,
        officialHotlines: [LioWalletHotline] = [],
        signedPKPassData: Data? = nil
    ) {
        self.id = id
        self.kind = kind
        self.title = title
        self.subtitle = subtitle
        self.badge = badge
        self.brightFaceZH = brightFaceZH
        self.primaryFields = primaryFields
        self.secondaryFields = secondaryFields
        self.backFields = backFields
        self.disclaimerText = disclaimerText
        self.officialHotlines = officialHotlines
        self.signedPKPassData = signedPKPassData
    }

    public var isUnsignedOfflineFallback: Bool {
        signedPKPassData?.isEmpty != false
    }
}

public struct LioWalletSurvivalKitInput: Equatable, Sendable {
    public var hubCode: String
    public var terminal: String?
    public var transit240hEligible: Bool
    public var hotelNameZH: String
    public var hotelAddressZH: String
    public var hotelCityLabel: String?
    public var allergens: [LioWalletAllergen]
    public var dietaryRules: [LioWalletDietaryRule]
    public var severeAllergyMode: Bool
    public var embassyCountryCode: String
    public var language: LioLanguage
    public var forbiddenTravelerNames: [String]
    public var signedPassDataByKind: [LioWalletSurvivalCardKind: Data]

    public init(
        hubCode: String = "PVG",
        terminal: String? = nil,
        transit240hEligible: Bool = true,
        hotelNameZH: String,
        hotelAddressZH: String,
        hotelCityLabel: String? = nil,
        allergens: [LioWalletAllergen] = [.peanut],
        dietaryRules: [LioWalletDietaryRule] = [],
        severeAllergyMode: Bool = false,
        embassyCountryCode: String = "US",
        language: LioLanguage = .english,
        forbiddenTravelerNames: [String] = [],
        signedPassDataByKind: [LioWalletSurvivalCardKind: Data] = [:]
    ) {
        self.hubCode = hubCode
        self.terminal = terminal
        self.transit240hEligible = transit240hEligible
        self.hotelNameZH = hotelNameZH
        self.hotelAddressZH = hotelAddressZH
        self.hotelCityLabel = hotelCityLabel
        self.allergens = allergens
        self.dietaryRules = dietaryRules
        self.severeAllergyMode = severeAllergyMode
        self.embassyCountryCode = embassyCountryCode
        self.language = language
        self.forbiddenTravelerNames = forbiddenTravelerNames
        self.signedPassDataByKind = signedPassDataByKind
    }
}

// MARK: - 8-Language Copy Table

public enum LioWalletSurvivalCopy {
    public static func screenTitle(_ language: LioLanguage) -> String {
        language.pick(
            en: "Offline Wallet Survival Kit",
            zh: "断网生存 4 卡套件",
            fr: "Kit survie Wallet hors ligne",
            ja: "オフライン4カード・サバイバルキット",
            ru: "Офлайн-набор из 4 карт Wallet",
            es: "Kit offline de 4 tarjetas Wallet",
            ko: "오프라인 월렛 4카드 생존 키트",
            de: "Offline-Wallet-Überlebensset (4 Karten)"
        )
    }

    public static func lockScreenBanner(_ language: LioLanguage) -> String {
        language.pick(
            en: "Zero-PII lock-screen safe: excludes passports, IDs, room numbers, full names, booking numbers, personal phones, and bank cards.",
            zh: "锁屏零隐私设计：绝不包含护照号、身份证号、房间号、旅客全名、订单号、个人手机号或银行卡号。",
            fr: "Sûr sur écran verrouillé : sans passeport, chambre, nom complet, réservation, téléphone personnel ni carte bancaire.",
            ja: "ロック画面安全設計：パスポート番号・部屋番号・氏名・予約番号・個人電話・カード番号は含まれません。",
            ru: "Безопасно на экране блокировки: без паспорта, комнаты, ФИО, кода брони, личного телефона и карт.",
            es: "Seguro en pantalla bloqueada: sin pasaporte, habitación, nombre completo, reserva, teléfono personal ni tarjetas.",
            ko: "잠금화면 안전 설계: 여권번호, 객실번호, 성명, 예약번호, 개인 전화번호, 카드번호를 제외합니다.",
            de: "Sperrbildschirm-sicher: ohne Passnummer, Zimmernummer, vollen Namen, Buchungscode, Privattelefon oder Bankkarte."
        )
    }

    public static func cardTitle(_ kind: LioWalletSurvivalCardKind, _ language: LioLanguage) -> String {
        switch kind {
        case .arrivalTransit:
            language.pick(
                en: "Arrival & 240h Transit",
                zh: "抵华口岸与 240 小时过境",
                fr: "Arrivée & Transit 240 h",
                ja: "入国・240時間トランジット",
                ru: "Прилёт и транзит 240 ч",
                es: "Llegada y tránsito 240 h",
                ko: "입국 및 240시간 환승",
                de: "Ankunft & 240-Std.-Transit"
            )
        case .hotelTaxi:
            language.pick(
                en: "Hotel Taxi Address",
                zh: "酒店纯中文出租车地址卡",
                fr: "Adresse hôtel taxi",
                ja: "ホテル中国語タクシーカード",
                ru: "Адрес отеля для такси",
                es: "Dirección de hotel para taxi",
                ko: "호텔 중국어 택시 주소",
                de: "Hotel-Taxi-Adresse"
            )
        case .dietaryAllergy:
            language.pick(
                en: "Allergy & Dietary Alert",
                zh: "饮食过敏与忌口警戒卡",
                fr: "Alerte allergie & régime",
                ja: "アレルギー・食事制限カード",
                ru: "Аллергии и питание",
                es: "Alerta de alergias y dieta",
                ko: "알레르기·식단 주의 카드",
                de: "Allergie- & Ernährungskarte"
            )
        case .emergencySOS:
            language.pick(
                en: "Emergency & Consulate",
                zh: "紧急电话与使领馆联络",
                fr: "Urgences & Consulat",
                ja: "緊急連絡・大使館",
                ru: "Экстренные службы и посольство",
                es: "Emergencias y consulado",
                ko: "긴급전화 및 대사관",
                de: "Notruf & Konsulat"
            )
        }
    }

    public static func cardSubtitle(_ kind: LioWalletSurvivalCardKind, _ language: LioLanguage) -> String {
        switch kind {
        case .arrivalTransit:
            language.pick(
                en: "Airport express rail & 240h transit guidance",
                zh: "机场快轨接驳与 240 小时过境要点",
                fr: "Express aéroport et repères transit 240 h",
                ja: "空港アクセスと240時間乗継ガイド",
                ru: "Аэроэкспресс и памятка транзита 240 ч",
                es: "Tren aeropuerto y guía de tránsito 240 h",
                ko: "공항철도 안내 및 240시간 환승 가이드",
                de: "Flughafenexpress & 240-Std.-Transithinweise"
            )
        case .hotelTaxi:
            language.pick(
                en: "Pure Chinese driver card — public address only",
                zh: "纯简体中文给司机看，仅含公开地址",
                fr: "Carte chauffeur en chinois — adresse publique seule",
                ja: "運転手向け純中国語カード・公開住所のみ",
                ru: "Карточка для водителя — только открытый адрес",
                es: "Tarjeta para taxista — solo dirección pública",
                ko: "기사님 제시용 순수 중국어 카드 · 공개 주소만",
                de: "Chinesische Fahrerkarte — nur öffentliche Adresse"
            )
        case .dietaryAllergy:
            language.pick(
                en: "Show restaurant staff — includes cross-contamination notice",
                zh: "餐厅点餐纯中文出示，含后厨交叉污染免责提示",
                fr: "À montrer au serveur — avis contamination croisée inclus",
                ja: "店員提示用・厨房内交差汚染の免責案内付き",
                ru: "Покажите персоналу — есть предупреждение о перекрёстном контакте",
                es: "Muestra al personal — incluye aviso de contaminación cruzada",
                ko: "식당 직원 제시용 · 주방 교차오염 면책 안내 포함",
                de: "Dem Personal zeigen — inkl. Kreuzkontaminationshinweis"
            )
        case .emergencySOS:
            language.pick(
                en: "110 Police · 120 Ambulance · 12367 NIA · Embassy",
                zh: "110 报警 · 120 急救 · 12367 移民局 · 使领馆",
                fr: "110 Police · 120 Secours · 12367 NIA · Ambassade",
                ja: "110 警察 · 120 救急 · 12367 移民局 · 大使館",
                ru: "110 Полиция · 120 Скорая · 12367 NIA · Посольство",
                es: "110 Policía · 120 Ambulancia · 12367 NIA · Embajada",
                ko: "110 경찰 · 120 구급 · 12367 이민국 · 대사관",
                de: "110 Polizei · 120 Notarzt · 12367 NIA · Botschaft"
            )
        }
    }

    public static func kitchenCrossContaminationDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Communication aid only — not medical advice and not a guarantee against allergens or kitchen cross-contamination (shared woks, oils, broths). In China emergencies call 120.",
            zh: "安全提示：本卡仅作点餐沟通辅助，不构成医疗建议，也不保证餐食绝对不含致敏食材或无后厨交叉污染（可能共用炒锅、油与高汤）。严重不适请拨打 120。",
            fr: "Aide à la communication uniquement — ni avis médical ni garantie sans allergène ou contamination croisée en cuisine. En cas d'urgence en Chine, appelez le 120.",
            ja: "意思疎通の補助のみであり、医療助言やアレルゲン除去・厨房交差汚染ゼロの保証ではありません。中国での緊急時は 120 番へ。",
            ru: "Только помощь в общении — не медицинский совет и не гарантия отсутствия аллергенов или перекрёстного контакта на кухне. В Китае звоните 120.",
            es: "Solo apoyo de comunicación — no es consejo médico ni garantiza ausencia de alérgenos o contaminación cruzada en cocina. En emergencias en China, llama al 120.",
            ko: "의사소통 보조용이며 의학적 조언이나 알레르기 물질 및 주방 교차오염 방지 보증이 아닙니다. 중국 응급 시 120에 전화하세요.",
            de: "Nur Kommunikationshilfe — keine medizinische Beratung und keine Garantie gegen Allergene oder Kreuzkontamination in der Küche. Im Notfall in China 120 rufen."
        )
    }

    public static func borderAuthorityDisclaimer(_ language: LioLanguage) -> String {
        language.pick(
            en: "Final entry and 240h transit approval is decided by border officers on arrival. Roundtrips (A to China to A) do not qualify for transit visa-free.",
            zh: "最终入境及 240 小时过境免签资格以中国边检现场决定为准。同一出发地往返不适用过境免签。",
            fr: "L'autorisation finale d'entrée et de transit 240 h dépend du contrôle frontalier. Un aller-retour A-Chine-A n'est pas éligible.",
            ja: "入国および240時間トランジット免除の最終判断は到着時の入国審査によります。A→中国→A往復は対象外です。",
            ru: "Окончательное решение по въезду и транзиту 240 ч принимает пограничная служба. Маршрут A-Китай-A не подходит.",
            es: "La aprobación final de entrada y tránsito 240 h depende de inmigración al llegar. Los viajes ida y vuelta A-China-A no califican.",
            ko: "최종 입국 및 240시간 환승 허가는 입국 심사관 판단에 따르며 A→중국→A 왕복은 해당하지 않습니다.",
            de: "Über Einreise und 240-Std.-Transit entscheiden die Grenzbehörden vor Ort. Hin- und Rückflüge A-China-A sind ausgeschlossen."
        )
    }

    public static func showBrightFaceButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Show BrightFace (Offline)",
            zh: "亮屏出示中文卡（断网可用）",
            fr: "Afficher carte chinois (hors ligne)",
            ja: "中国語カードを全画面表示",
            ru: "Показать карточку (офлайн)",
            es: "Mostrar tarjeta en chino",
            ko: "중국어 카드 크게 보기",
            de: "Chinesische Karte zeigen (offline)"
        )
    }

    public static func addToWalletButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Add to Apple Wallet",
            zh: "添加到 Apple 钱包",
            fr: "Ajouter à Apple Cartes",
            ja: "Apple ウォレットに追加",
            ru: "Добавить в Apple Wallet",
            es: "Añadir a Apple Wallet",
            ko: "Apple 지갑에 추가",
            de: "Zu Apple Wallet hinzufügen"
        )
    }

    public static func offlineFallbackNotice(_ language: LioLanguage) -> String {
        language.pick(
            en: "Offline preview mode: opened BrightFace show card directly (no network required).",
            zh: "当前为离线预览模式：已直接打开纯中文亮屏出示卡（无需联网）。",
            fr: "Mode aperçu hors ligne : carte chinois ouverte directement sans réseau.",
            ja: "オフラインプレビュー：ネットワーク不要の中国語カードを直接開きました。",
            ru: "Офлайн-предпросмотр: открыта карточка на китайском без подключения к сети.",
            es: "Modo sin conexión: se abrió la tarjeta en chino directamente sin red.",
            ko: "오프라인 미리보기: 인터넷 없이 중국어 제시 카드를 바로 열었습니다.",
            de: "Offline-Vorschau: Chinesische Karte direkt ohne Internet geöffnet."
        )
    }

    public static func closeButton(_ language: LioLanguage) -> String {
        language.pick(
            en: "Close",
            zh: "关闭",
            fr: "Fermer",
            ja: "閉じる",
            ru: "Закрыть",
            es: "Cerrar",
            ko: "닫기",
            de: "Schließen"
        )
    }

    public static func showToLocalLabel(_ language: LioLanguage) -> String {
        language.pick(
            en: "Show this screen to local staff or driver",
            zh: "请直接向司机或工作人员出示此屏幕",
            fr: "Montrez cet écran au chauffeur ou au personnel",
            ja: "運転手またはスタッフにこの画面を見せてください",
            ru: "Покажите этот экран водителю или персоналу",
            es: "Muestra esta pantalla al conductor o personal",
            ko: "기사님 또는 직원에게 이 화면을 보여주세요",
            de: "Zeige diesen Bildschirm dem Fahrer oder Personal"
        )
    }
}

// MARK: - 4-Card Builder

public enum LioWalletSurvivalKitBuilder {
    private static let immutableAllergyPrefix = "我们这桌有人对"
    private static let immutableAllergySuffix = "过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。"

    @MainActor
    public static func canAddToAppleWallet(passData: Data?) -> Bool {
        guard let passData, !passData.isEmpty else { return false }
        #if os(iOS) && canImport(PassKit)
        return PKAddPassesViewController.canAddPasses()
        #else
        return false
        #endif
    }

    public static func buildKit(from input: LioWalletSurvivalKitInput) throws -> [LioWalletSurvivalCard] {
        let lang = input.language
        let arrival = try buildArrivalCard(input: input, language: lang)
        let hotel = try buildHotelCard(input: input, language: lang)
        let dietary = try buildDietaryCard(input: input, language: lang)
        let sos = try buildEmergencyCard(input: input, language: lang)
        let kit = [arrival, hotel, dietary, sos]
        for card in kit {
            try LioWalletSurvivalPIIGuard.validateZeroPII(card, forbiddenNames: input.forbiddenTravelerNames)
        }
        return kit
    }

    private static func buildArrivalCard(
        input: LioWalletSurvivalKitInput,
        language: LioLanguage
    ) throws -> LioWalletSurvivalCard {
        let code = input.hubCode.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        guard let hub = LioWalletArrivalHub.verifiedCatalog[code] else {
            throw LioWalletSurvivalPIIViolation.invalidConfiguration
        }
        let terminal = (input.terminal ?? hub.defaultTerminal).trimmingCharacters(in: .whitespacesAndNewlines)
        guard hub.terminals.contains(terminal),
              let termZH = hub.terminalBrightFaceZH[terminal],
              let addrZH = hub.addressBrightFaceZH[terminal] else {
            throw LioWalletSurvivalPIIViolation.invalidConfiguration
        }
        let brightFace = "师傅您好，请送我到\(termZH)，地址：\(addrZH)。谢谢！"
        let express = language == .chinese ? hub.expressZH : hub.expressEN
        let policy = hub.isMainlandCN && input.transit240hEligible
            ? "240h · 65 ports / 24 provinces"
            : (hub.isMainlandCN ? "Standard port entry" : "HK SAR entry rules")

        return LioWalletSurvivalCard(
            id: "g2c-wallet-arrival-\(code.lowercased())-\(terminal.lowercased())",
            kind: .arrivalTransit,
            title: LioWalletSurvivalCopy.cardTitle(.arrivalTransit, language),
            subtitle: LioWalletSurvivalCopy.cardSubtitle(.arrivalTransit, language),
            badge: "\(code) · \(terminal)",
            brightFaceZH: brightFace,
            primaryFields: [
                .init(id: "hub", label: "PORT", value: "\(hub.nameZH) (\(code) \(terminal))"),
            ],
            secondaryFields: [
                .init(id: "express", label: "EXPRESS", value: express),
                .init(id: "policy", label: "TRANSIT", value: policy),
            ],
            backFields: [
                .init(id: "nia", label: "OFFICIAL", value: hub.officialURL),
            ],
            disclaimerText: LioWalletSurvivalCopy.borderAuthorityDisclaimer(language),
            signedPKPassData: input.signedPassDataByKind[.arrivalTransit]
        )
    }

    private static func buildHotelCard(
        input: LioWalletSurvivalKitInput,
        language: LioLanguage
    ) throws -> LioWalletSurvivalCard {
        let name = input.hotelNameZH.trimmingCharacters(in: .whitespacesAndNewlines)
        let address = input.hotelAddressZH.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty, !address.isEmpty else {
            throw LioWalletSurvivalPIIViolation.emptyRequiredField
        }
        if let v = LioWalletSurvivalPIIGuard.firstViolation(in: name, forbiddenNames: input.forbiddenTravelerNames) {
            throw v
        }
        if let v = LioWalletSurvivalPIIGuard.firstViolation(in: address, forbiddenNames: input.forbiddenTravelerNames) {
            throw v
        }
        let cityBadge = (input.hotelCityLabel?.trimmingCharacters(in: .whitespacesAndNewlines)).flatMap { $0.isEmpty ? nil : $0 } ?? "中国"
        if let v = LioWalletSurvivalPIIGuard.firstViolation(in: cityBadge, forbiddenNames: input.forbiddenTravelerNames) {
            throw v
        }
        let brightFace = "师傅您好，请送我去这家酒店：\(name)，地址：\(address)。谢谢！"

        return LioWalletSurvivalCard(
            id: "g2c-wallet-hotel-taxi",
            kind: .hotelTaxi,
            title: LioWalletSurvivalCopy.cardTitle(.hotelTaxi, language),
            subtitle: LioWalletSurvivalCopy.cardSubtitle(.hotelTaxi, language),
            badge: cityBadge,
            brightFaceZH: brightFace,
            primaryFields: [
                .init(id: "hotel", label: "请送我去这家酒店", value: name),
            ],
            secondaryFields: [
                .init(id: "address", label: "酒店地址（不含房号）", value: address),
            ],
            backFields: [
                .init(id: "privacy", label: "ZERO-PII", value: LioWalletSurvivalCopy.lockScreenBanner(language)),
            ],
            disclaimerText: nil,
            signedPKPassData: input.signedPassDataByKind[.hotelTaxi]
        )
    }

    private static func buildDietaryCard(
        input: LioWalletSurvivalKitInput,
        language: LioLanguage
    ) throws -> LioWalletSurvivalCard {
        guard !input.allergens.isEmpty || !input.dietaryRules.isEmpty else {
            throw LioWalletSurvivalPIIViolation.emptyRequiredField
        }
        var zhParts: [String] = ["您好，点餐前请帮我们确认饮食要求："]
        var localizedTags: [String] = []

        if !input.allergens.isEmpty {
            let zhList = input.allergens.map(\.chineseLabel).joined(separator: "、")
            zhParts.append(immutableAllergyPrefix + zhList + immutableAllergySuffix)
            localizedTags.append(contentsOf: input.allergens.map { $0.localizedLabel(language) })
        }
        for rule in input.dietaryRules {
            zhParts.append(rule.staffSentenceZH)
            localizedTags.append(rule.localizedLabel(language))
        }
        if input.severeAllergyMode {
            zhParts.append("重要提醒：误食可能引起严重反应，如无法确认配料请勿上菜，紧急情况请拨打120。")
        }
        zhParts.append("谢谢！")
        let brightFace = zhParts.joined()

        return LioWalletSurvivalCard(
            id: "g2c-wallet-dietary-alert",
            kind: .dietaryAllergy,
            title: LioWalletSurvivalCopy.cardTitle(.dietaryAllergy, language),
            subtitle: LioWalletSurvivalCopy.cardSubtitle(.dietaryAllergy, language),
            badge: "120 SOS",
            brightFaceZH: brightFace,
            primaryFields: [
                .init(id: "summary", label: "ALERT", value: localizedTags.joined(separator: " · ")),
            ],
            secondaryFields: [
                .init(id: "zh", label: "请给工作人员看", value: brightFace),
            ],
            backFields: [
                .init(id: "disclaimer", label: "DISCLAIMER", value: LioWalletSurvivalCopy.kitchenCrossContaminationDisclaimer(language)),
            ],
            disclaimerText: LioWalletSurvivalCopy.kitchenCrossContaminationDisclaimer(language),
            signedPKPassData: input.signedPassDataByKind[.dietaryAllergy]
        )
    }

    private static func buildEmergencyCard(
        input: LioWalletSurvivalKitInput,
        language: LioLanguage
    ) throws -> LioWalletSurvivalCard {
        let code = input.embassyCountryCode.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        guard let embassy = LioWalletVerifiedEmbassy.verifiedCatalog[code] else {
            throw LioWalletSurvivalPIIViolation.invalidConfiguration
        }
        let brightFace = "您好，我需要紧急协助。请帮我拨打报警电话110、医疗急救120或国家移民局热线12367，并联系\(embassy.nameZH)（地址：\(embassy.addressZH)）。谢谢！"
        let hotlines: [LioWalletHotline] = [
            .init(id: "police", number: "110", label: language.pick(en: "Police", zh: "报警", fr: "Police", ja: "警察", ru: "Полиция", es: "Policía", ko: "경찰", de: "Polizei")),
            .init(id: "ambulance", number: "120", label: language.pick(en: "Ambulance", zh: "医疗急救", fr: "Ambulance", ja: "救急", ru: "Скорая", es: "Ambulancia", ko: "구급", de: "Notarzt")),
            .init(id: "fire", number: "119", label: language.pick(en: "Fire", zh: "火警", fr: "Pompiers", ja: "消防", ru: "Пожарная", es: "Bomberos", ko: "소방", de: "Feuerwehr")),
            .init(id: "nia", number: "12367", label: language.pick(en: "Immigration (NIA 24/7)", zh: "移民局热线", fr: "Immigration NIA", ja: "移民局ホットライン", ru: "Миграционная служба", es: "Inmigración NIA", ko: "이민국 핫라인", de: "Einwanderungsbehörde")),
            .init(id: "consular", number: "12308", label: language.pick(en: "Consular Protection", zh: "领事保护", fr: "Protection consulaire", ja: "領事保護", ru: "Консульская помощь", es: "Protección consular", ko: "영사 보호", de: "Konsularschutz")),
            .init(id: "embassy", number: embassy.switchboard, label: "\(embassy.nameEN) (\(embassy.countryCode))"),
        ]

        return LioWalletSurvivalCard(
            id: "g2c-wallet-emergency-\(code.lowercased())",
            kind: .emergencySOS,
            title: LioWalletSurvivalCopy.cardTitle(.emergencySOS, language),
            subtitle: LioWalletSurvivalCopy.cardSubtitle(.emergencySOS, language),
            badge: "110 · 120 · 12367",
            brightFaceZH: brightFace,
            primaryFields: [
                .init(id: "hotlines", label: "CHINA SOS", value: "110 · 120 · 119 · 12367 · 12308"),
            ],
            secondaryFields: [
                .init(id: "embassy", label: embassy.countryCode, value: "\(embassy.nameEN) · \(embassy.switchboard)"),
            ],
            backFields: [
                .init(id: "embassy_addr", label: "ADDRESS (ZH)", value: embassy.addressZH),
            ],
            disclaimerText: nil,
            officialHotlines: hotlines,
            signedPKPassData: input.signedPassDataByKind[.emergencySOS]
        )
    }
}
