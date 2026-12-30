import Foundation

/// Single localized 8-language text bundle for `#B02 China Care & Wellness Bridge` (zero binary `.text()`).
public struct LioCareCopy: Equatable, Hashable, Sendable {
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

    public func text(_ language: LioLanguage) -> String {
        language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
    }
}

/// Six core China regions covered by `#B02 China Care & Wellness Bridge` (GB/T 2260 adcodes).
public enum LioCareCity: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case beijing
    case shanghai
    case guangzhou
    case chengdu
    case shenzhen
    case hainan

    public var id: String { rawValue }

    public var adcode: String {
        switch self {
        case .beijing: "110000"
        case .shanghai: "310000"
        case .guangzhou: "440100"
        case .chengdu: "510100"
        case .shenzhen: "440300"
        case .hainan: "469002"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .beijing:
            language.pick(en: "Beijing", zh: "北京", fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case .shanghai:
            language.pick(en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case .guangzhou:
            language.pick(en: "Guangzhou", zh: "广州", fr: "Canton", ja: "広州", ru: "Гуанчжоу", es: "Cantón", ko: "광저우", de: "Guangzhou")
        case .chengdu:
            language.pick(en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case .shenzhen:
            language.pick(en: "Shenzhen", zh: "深圳", fr: "Shenzhen", ja: "深圳", ru: "Шэньчжэнь", es: "Shenzhen", ko: "선전", de: "Shenzhen")
        case .hainan:
            language.pick(en: "Hainan Boao", zh: "海南博鳌", fr: "Hainan Boao", ja: "海南ボアオ", ru: "Хайнань Боао", es: "Hainan Boao", ko: "하이난 보아오", de: "Hainan Boao")
        }
    }

    public func tagline(_ language: LioLanguage) -> String {
        switch self {
        case .beijing:
            language.pick(
                en: "PUMCH IMS & Beijing 114 English pilot",
                zh: "协和国际医疗部与京通 114 英文试点",
                fr: "PUMCH IMS et pilote Pékin 114",
                ja: "北京協和国際部・北京114英語窓口",
                ru: "PUMCH IMS и портал Пекина 114",
                es: "PUMCH IMS y piloto Pekín 114",
                ko: "베이징 셰허 국제부·114 영문 파일럿",
                de: "PUMCH IMS & Peking-114-Pilot"
            )
        case .shanghai:
            language.pick(
                en: "Huashan & Ruijin IMC (DB31/T 1487-2024)",
                zh: "华山/瑞金国际部与上海地方标准",
                fr: "Huashan & Ruijin IMC — norme DB31/T 1487-2024",
                ja: "華山・瑞金国際部（上海地方基準）",
                ru: "Хуашань и Жуйцзинь (DB31/T 1487-2024)",
                es: "Huashan y Ruijin IMC (DB31/T 1487-2024)",
                ko: "화산·루이진 국제부 (상하이 표준)",
                de: "Huashan & Ruijin IMC — Standard DB31/T 1487-2024"
            )
        case .guangzhou:
            language.pick(
                en: "FAH-SYSU IMS & Guangzhou Jiankangtong",
                zh: "中山一院国际部与广州健康通",
                fr: "FAH-SYSU IMS et portail Guangzhou Jiankangtong",
                ja: "中山第一医院国際部・広州健康通",
                ru: "FAH-SYSU IMS и портал Гуанчжоу",
                es: "FAH-SYSU IMS y Guangzhou Jiankangtong",
                ko: "중산제1병원 국제부·광저우 젠캉퉁",
                de: "FAH-SYSU IMS & Portal Guangzhou Jiankangtong"
            )
        case .chengdu:
            language.pick(
                en: "West China Hospital International Center",
                zh: "四川大学华西医院特需与国际部",
                fr: "West China Hospital — Centre International",
                ja: "四川大学華西医院 特需・国際医療部",
                ru: "Западно-Китайская больница (IMC)",
                es: "West China Hospital — Centro Internacional",
                ko: "쓰촨대 화시병원 특수·국제의료부",
                de: "West China Hospital Internationales Zentrum"
            )
        case .shenzhen:
            language.pick(
                en: "HKU-SZH IMC (Shenzhen & Hong Kong lines)",
                zh: "港大深圳医院国际医疗中心",
                fr: "HKU-SZH IMC (lignes Shenzhen & HK)",
                ja: "香港大学深圳医院 国際医療センター",
                ru: "HKU-SZH IMC (линии Шэньчжэнь и Гонконг)",
                es: "HKU-SZH IMC (líneas Shenzhen y HK)",
                ko: "홍콩대 선전병원 국제의료센터",
                de: "HKU-SZH IMC (Shenzhen- & HK-Hotlines)"
            )
        case .hainan:
            language.pick(
                en: "Boao Lecheng Official Administration Portal",
                zh: "博鳌乐城官方管理局与公立入驻院区",
                fr: "Portail officiel Boao Lecheng & hôpitaux publics",
                ja: "ボアオ楽城公式管理局・公立病院案内",
                ru: "Официальный портал Боао Лэчэн",
                es: "Portal oficial Boao Lecheng y sedes públicas",
                ko: "보아오 러청 공식 관리국·공립 분원",
                de: "Offizielles Portal Boao Lecheng"
            )
        }
    }
}

/// Official public Grade-A Tertiary hospital administrative window (ADR-0018 neutral: zero commissions, zero private clinics).
public struct LioCareHospitalWindow: Identifiable, Hashable, Sendable {
    public let id: String
    public let city: LioCareCity
    public let officialOnly: Bool
    public let partnerLinks: Bool
    public let commissionRate: Int
    public let nameZH: String
    public let name: LioCareCopy
    public let addressZH: String
    public let addressEN: String
    public let phones: [String]
    public let officialEmail: String?
    public let officialURL: String
    public let englishDeskAvailable: Bool
    public let directBillingDesk: Bool
    public let bookingNote: LioCareCopy
    public let gopNote: LioCareCopy
    public let warning: LioCareCopy

    public init(
        id: String,
        city: LioCareCity,
        nameZH: String,
        name: LioCareCopy,
        addressZH: String,
        addressEN: String,
        phones: [String],
        officialEmail: String?,
        officialURL: String,
        englishDeskAvailable: Bool,
        directBillingDesk: Bool,
        bookingNote: LioCareCopy,
        gopNote: LioCareCopy,
        warning: LioCareCopy
    ) {
        self.id = id
        self.city = city
        self.officialOnly = true
        self.partnerLinks = false
        self.commissionRate = 0
        self.nameZH = nameZH
        self.name = name
        self.addressZH = addressZH
        self.addressEN = addressEN
        self.phones = phones
        self.officialEmail = officialEmail
        self.officialURL = officialURL
        self.englishDeskAvailable = englishDeskAvailable
        self.directBillingDesk = directBillingDesk
        self.bookingNote = bookingNote
        self.gopNote = gopNote
        self.warning = warning
    }
}

/// GB/T 47801-2026 commercial medical escort boundary rule (positive permitted duty vs negative clinical/legal redline).
public struct LioCarePeizhenRule: Identifiable, Hashable, Sendable {
    public let id: String
    public let number: Int
    public let isAllowed: Bool
    public let title: LioCareCopy
    public let detail: LioCareCopy

    public init(id: String, number: Int, isAllowed: Bool, title: LioCareCopy, detail: LioCareCopy) {
        self.id = id
        self.number = number
        self.isAllowed = isAllowed
        self.title = title
        self.detail = detail
    }
}

/// Non-clinical administrative prep checklist category.
public enum LioCarePrepCategory: String, CaseIterable, Identifiable, Hashable, Sendable {
    case gopDirectBilling
    case payAndClaim
    case checkupAdmin
    case culturalWellness

    public var id: String { rawValue }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .gopDirectBilling:
            language.pick(
                en: "Insurance Direct Billing & GOP",
                zh: "国际商保直付与担保函",
                fr: "Tiers payant & lettre GOP",
                ja: "商業保険 直接決済・GOP",
                ru: "Прямой расчёт и GOP",
                es: "Pago directo y carta GOP",
                ko: "국제 상업보험 직불·GOP",
                de: "Direktabrechnung & GOP"
            )
        case .payAndClaim:
            language.pick(
                en: "Pay & Claim Invoices / Records",
                zh: "垫付理赔票据与病历复印",
                fr: "Factures & copies pour remboursement",
                ja: "事後請求の領収書・カルテ複写",
                ru: "Счета и копии для возмещения",
                es: "Facturas y copias para reembolso",
                ko: "사후 청구 영수증·기록 복사",
                de: "Erstattung: E-Rechnung & Akten"
            )
        case .checkupAdmin:
            language.pick(
                en: "Checkup & Imaging Logistics",
                zh: "体检空腹与影像行政安全",
                fr: "Logistique bilan & imagerie",
                ja: "健診・画像検査の事前準備",
                ru: "Подготовка к чекапу и МРТ/КТ",
                es: "Logística de chequeo e imagen",
                ko: "건강검진·영상 검사 준비",
                de: "Checkup & Bildgebung"
            )
        case .culturalWellness:
            language.pick(
                en: "Non-Clinical Cultural Wellness",
                zh: "非诊疗康养文化与消费防坑",
                fr: "Bien-être culturel non clinique",
                ja: "非診療ウェルネス文化の境界",
                ru: "Неклинический культурный велнес",
                es: "Bienestar cultural no clínico",
                ko: "비임상 웰니스 문화·소비자 보호",
                de: "Nicht-klinische Wellness-Grenzen"
            )
        }
    }
}

/// Ephemeral in-memory administrative prep item (zero PII uploaded, zero shared persistent storage).
public struct LioCarePrepItem: Identifiable, Hashable, Sendable {
    public let id: String
    public let category: LioCarePrepCategory
    public let title: LioCareCopy
    public let detail: LioCareCopy

    public init(id: String, category: LioCarePrepCategory, title: LioCareCopy, detail: LioCareCopy) {
        self.id = id
        self.category = category
        self.title = title
        self.detail = detail
    }
}

/// Official emergency or administrative public hotline.
public struct LioCareHotline: Identifiable, Hashable, Sendable {
    public let number: String
    public let isEmergency: Bool
    public let title: LioCareCopy
    public let purpose: LioCareCopy
    public let dialTip: LioCareCopy

    public var id: String { number }

    public init(number: String, isEmergency: Bool, title: LioCareCopy, purpose: LioCareCopy, dialTip: LioCareCopy) {
        self.number = number
        self.isEmergency = isEmergency
        self.title = title
        self.purpose = purpose
        self.dialTip = dialTip
    }
}

/// Pure Simplified Chinese hospital front-desk ShowCard rendered via `LioShowCardSheet` / `LioShowCardBrightFace`.
public struct LioCareShowCard: Identifiable, Hashable, Sendable {
    public enum FrontDeskPresentation: String, Hashable, Sendable {
        case frontDesk
        case general
    }

    public let id: String
    public let title: LioCareCopy
    public let subtitle: LioCareCopy
    public let presentation: FrontDeskPresentation
    public let mainZH: String
    public let detailsZH: [String]
    public let noteZH: String
    public let travelerGloss: LioCareCopy
    public let travelerNote: LioCareCopy

    public init(
        id: String,
        title: LioCareCopy,
        subtitle: LioCareCopy,
        presentation: FrontDeskPresentation,
        mainZH: String,
        detailsZH: [String],
        noteZH: String,
        travelerGloss: LioCareCopy,
        travelerNote: LioCareCopy
    ) {
        self.id = id
        self.title = title
        self.subtitle = subtitle
        self.presentation = presentation
        self.mainZH = mainZH
        self.detailsZH = detailsZH
        self.noteZH = noteZH
        self.travelerGloss = travelerGloss
        self.travelerNote = travelerNote
    }

    /// Builds `LioShowCardContent` with strictly single greeting and single closing gratitude on BrightFace.
    func showCardContent(language: LioLanguage) -> LioShowCardContent {
        let resolvedPresentation: LioShowCardContent.Presentation = presentation == .frontDesk ? .frontDesk : .general
        return LioShowCardContent(
            leadZH: nil,
            mainZH: mainZH,
            detailsZH: detailsZH,
            english: [travelerGloss.en],
            noteZH: noteZH,
            noteEN: travelerNote.en,
            presentation: resolvedPresentation,
            gloss: [travelerGloss.text(language)],
            glossLanguage: language,
            noteLocalized: travelerNote.text(language)
        )
    }

    /// Full text displayed on `LioShowCardBrightFace` for deterministic pure-Chinese & single-thanks checks.
    public func renderedBrightFaceText(language: LioLanguage = .english) -> String {
        let content = showCardContent(language: language)
        let bf = content.brightFace
        var parts: [String] = []
        if let greeting = bf.greeting { parts.append(greeting) }
        if let lead = content.leadZH { parts.append(lead) }
        parts.append(bf.main)
        parts.append(contentsOf: content.detailsZH)
        if let note = content.noteZH { parts.append(note) }
        if let closing = content.brightFaceClosing { parts.append(closing) }
        return parts.joined(separator: "\n")
    }
}

/// Deterministic compliance helpers for `#B02 China Care & Wellness Bridge`.
public enum LioCareComplianceGuard {
    public static let forbiddenIOSSteeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/care",
        "buy on web",
        "cheaper on web",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "网页购买",
        "官网直充",
        "付费陪诊下单",
        "私立诊所返佣",
        "paid escort booking",
        "private clinic referral",
    ]

    private static let iosSurfaces: Set<String> = [
        "ios",
        "ios_native",
        "ios_app",
        "storekit",
        "app_store",
        "appstore",
    ]

    private static let localizedCareOrCheckoutRegex = try! NSRegularExpression(
        pattern: #"go2china\.space/(?:(?:zh|ja|ko|fr|es|ru|de|ar)/)?(?:care|checkout)\b"#,
        options: [.caseInsensitive]
    )

    private static func normalizeVariants(_ text: String) -> (compact: String, spaced: String) {
        let nfkc = text.precomposedStringWithCompatibilityMapping
        var compactScalars = String.UnicodeScalarView()
        var spacedScalars = String.UnicodeScalarView()
        for scalar in nfkc.unicodeScalars {
            if scalar.properties.generalCategory == .format {
                spacedScalars.append(" ")
            } else {
                compactScalars.append(scalar)
                spacedScalars.append(scalar)
            }
        }
        let collapse: (String) -> String = { raw in
            raw.lowercased()
                .components(separatedBy: .whitespacesAndNewlines)
                .filter { !$0.isEmpty }
                .joined(separator: " ")
        }
        return (collapse(String(compactScalars)), collapse(String(spacedScalars)))
    }

    public static func isIOSSteeringSurface(_ surface: String) -> Bool {
        let nfkc = surface.precomposedStringWithCompatibilityMapping
        let stripped = String(nfkc.unicodeScalars.filter { $0.properties.generalCategory != .format })
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
        let normalized = stripped.replacingOccurrences(
            of: #"[\s-]+"#,
            with: "_",
            options: .regularExpression
        )
        return iosSurfaces.contains(normalized)
    }

    public static func containsForbiddenIOSSteering(_ text: String, surface: String = "ios") -> Bool {
        guard isIOSSteeringSurface(surface) else { return false }
        let variants = normalizeVariants(text)
        let candidates = variants.compact == variants.spaced ? [variants.compact] : [variants.compact, variants.spaced]
        for candidate in candidates {
            let range = NSRange(candidate.startIndex..., in: candidate)
            if localizedCareOrCheckoutRegex.firstMatch(in: candidate, range: range) != nil {
                return true
            }
            if forbiddenIOSSteeringTerms.contains(where: { candidate.contains($0) }) {
                return true
            }
        }
        return false
    }

    public static func countGratitudePhrases(in text: String) -> Int {
        var total = 0
        for token in ["谢谢", "多谢", "感谢"] {
            total += max(0, text.components(separatedBy: token).count - 1)
        }
        return total
    }

    public static func countGreetingPhrases(in text: String) -> Int {
        max(0, text.components(separatedBy: "您好").count - 1)
    }

    public static func isStrictlyPureSimplifiedChinese(_ text: String) -> Bool {
        let hasHan = text.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
        let hasForeignScript = text.unicodeScalars.contains { s in
            (0x41...0x5A).contains(s.value)
                || (0x61...0x7A).contains(s.value)
                || (0x3040...0x30FF).contains(s.value)
                || (0xAC00...0xD7AF).contains(s.value)
                || (0x0400...0x052F).contains(s.value)
        }
        return hasHan && !hasForeignScript
    }
}
