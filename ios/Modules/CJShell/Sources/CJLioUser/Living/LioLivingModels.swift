import Foundation
import Observation

/// Single localized 8-language text bundle for `G2C Living` (strict 8-lang parity, zero binary `.text()`).
public struct LioLivingCopy: Equatable, Hashable, Sendable {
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

/// Eight Chinese cities covered by Build 112-B (`#B04 G2C Living`), aligned 1:1 with `living.json` & GB/T 2260.
public enum LioLivingCity: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case beijing
    case shanghai
    case guangzhou
    case shenzhen
    case chengdu
    case hangzhou
    case dali
    case sanya

    public var id: String { rawValue }

    /// Authoritative 6-digit PRC GB/T 2260 administrative division code.
    public var adcode: String {
        switch self {
        case .beijing: "110000"
        case .shanghai: "310000"
        case .guangzhou: "440100"
        case .shenzhen: "440300"
        case .chengdu: "510100"
        case .hangzhou: "330100"
        case .dali: "532900"
        case .sanya: "460200"
        }
    }

    /// Highlights cities with high short-stay / remote-living visitor density where the honest
    /// no-digital-nomad-visa notice is prominently surfaced at the top of the checklist.
    public var highlightsShortStayWorkNotice: Bool {
        switch self {
        case .dali, .sanya, .chengdu, .shenzhen: true
        case .beijing, .shanghai, .guangzhou, .hangzhou: false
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
        case .shenzhen:
            language.pick(en: "Shenzhen", zh: "深圳", fr: "Shenzhen", ja: "深圳", ru: "Шэньчжэнь", es: "Shenzhen", ko: "선전", de: "Shenzhen")
        case .chengdu:
            language.pick(en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case .hangzhou:
            language.pick(en: "Hangzhou", zh: "杭州", fr: "Hangzhou", ja: "杭州", ru: "Ханчжоу", es: "Hangzhou", ko: "항저우", de: "Hangzhou")
        case .dali:
            language.pick(en: "Dali", zh: "大理", fr: "Dali", ja: "大理", ru: "Дали", es: "Dali", ko: "달리", de: "Dali")
        case .sanya:
            language.pick(en: "Sanya", zh: "三亚", fr: "Sanya", ja: "三亜", ru: "Санья", es: "Sanya", ko: "싼야", de: "Sanya")
        }
    }

    public func tagline(_ language: LioLanguage) -> String {
        switch self {
        case .beijing:
            language.pick(
                en: "Universities, embassies & Chaoyang/Haidian expat hubs",
                zh: "高校留学生、使馆区与朝阳/海淀常驻社区",
                fr: "Universités, ambassades et quartiers Chaoyang/Haidian",
                ja: "大学・大使館・朝陽／海淀エリア",
                ru: "Университеты, посольства и районы Чаоян / Хайдянь",
                es: "Universidades, embajadas y zonas de Chaoyang/Haidian",
                ko: "대학·대사관·차오양/하이뎬 거주지",
                de: "Universitäten, Botschaften & Chaoyang/Haidian"
            )
        case .shanghai:
            language.pick(
                en: "Online 24h police portal, Jing'an/Xuhui & Lujiazui",
                zh: "支持 24h 线上住宿申报 · 静安/徐汇与陆家嘴",
                fr: "Déclaration police 24 h en ligne · Jing'an, Xuhui et Lujiazui",
                ja: "24時間オンライン宿泊登録対応・静安／徐匯・陸家嘴",
                ru: "Онлайн-регистрация за 24 ч · Цзинъань, Сюйхуэй и Луцзяцзуй",
                es: "Registro policial 24 h en línea · Jing'an, Xuhui y Lujiazui",
                ko: "24시간 온라인 숙박 등록 · 징안/쉬후이·루자쭈이",
                de: "24-Std.-Online-Polizeimeldung · Jing'an, Xuhui & Lujiazui"
            )
        case .guangzhou:
            language.pick(
                en: "Tianhe, Yuexiu trade & university expat corridors",
                zh: "天河、越秀涉外商贸与高校常驻片区",
                fr: "Tianhe, Yuexiu : commerce international et campus",
                ja: "天河・越秀の国際ビジネス＆大学エリア",
                ru: "Тяньхэ и Юэсю: деловые и студенческие кварталы",
                es: "Tianhe y Yuexiu: comercio internacional y campus",
                ko: "톈허·웨슈 국제 무역 및 대학가",
                de: "Tianhe & Yuexiu: Handel und Universitätsviertel"
            )
        case .shenzhen:
            language.pick(
                en: "Shekou, Futian & Nanshan tech expat communities",
                zh: "蛇口、福田与南山科技外籍常驻社区",
                fr: "Shekou, Futian et Nanshan : pôles tech et expats",
                ja: "蛇口・福田・南山のテック＆外国人コミュニティ",
                ru: "Шэкоу, Футянь и Наньшань: техно-кластеры",
                es: "Shekou, Futian y Nanshan: comunidades tech y expat",
                ko: "서커우·푸톈·난산 테크 외국인 커뮤니티",
                de: "Shekou, Futian & Nanshan: Tech- und Expat-Viertel"
            )
        case .chengdu:
            language.pick(
                en: "Wuhou, Tongzilin & Gaoxin café and study hubs",
                zh: "武侯、桐梓林与高新咖啡及留学生社区",
                fr: "Wuhou, Tongzilin et Gaoxin : cafés et campus",
                ja: "武侯・桐梓林・高新区のカフェ＆留学拠点",
                ru: "Ухоу, Тунцзылинь и Гаосинь: кампусы и коворкинги",
                es: "Wuhou, Tongzilin y Gaoxin: cafés y universidades",
                ko: "우허우·퉁쯔린·가오신 유학 및 카페 커뮤니티",
                de: "Wuhou, Tongzilin & Gaoxin: Campus- und Café-Kultur"
            )
        case .hangzhou:
            language.pick(
                en: "West Lake, Binjiang & Zhejiang University corridors",
                zh: "西湖、滨江与浙大及未来科技城片区",
                fr: "Lac de l'Ouest, Binjiang et campus de l'université du Zhejiang",
                ja: "西湖・浜江・浙江大学エリア",
                ru: "Западное озеро, Биньцзян и кампус Чжэцзянского ун-та",
                es: "Lago del Oeste, Binjiang y Universidad de Zhejiang",
                ko: "시후·빈장 및 저장대학교 생활권",
                de: "Westsee, Binjiang & Zhejiang-Universität"
            )
        case .dali:
            language.pick(
                en: "Ancient Town & Erhai Lake slow-living community",
                zh: "大理古城与洱海慢生活旅居社区",
                fr: "Vieille ville de Dali et lac Erhai : séjour paisible",
                ja: "大理古城・洱海のスローライフ滞在エリア",
                ru: "Старый город Дали и озеро Эрхай",
                es: "Casco antiguo de Dali y lago Erhai",
                ko: "달리 고성·얼하이 호수 장기 체류 커뮤니티",
                de: "Altstadt Dali & Erhai-See: ruhiges Langzeitleben"
            )
        case .sanya:
            language.pick(
                en: "Dadonghai, Sanya Bay & Hainan FTP coastal living",
                zh: "大东海、三亚湾与海南自贸港滨海常驻",
                fr: "Dadonghai, baie de Sanya et port franc de Hainan",
                ja: "大東海・三亜湾・海南自由貿易港エリア",
                ru: "Дадунхай, бухта Санья и порт свободной торговли Хайнань",
                es: "Dadonghai, bahía de Sanya y puerto libre de Hainan",
                ko: "다둥하이·싼야만·하이난 자유무역항 해안 생활권",
                de: "Dadonghai, Sanya Bay & Hainan-Freihandelshafen"
            )
        }
    }
}

/// Four milestones in the 30-day newcomer settlement OS.
public enum LioLivingOnboardingCategory: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case policeRegistration
    case simMrz
    case bankAccount
    case paymentLimit

    public var id: String { rawValue }

    public var symbol: String {
        switch self {
        case .policeRegistration: "building.columns"
        case .simMrz: "simcard"
        case .bankAccount: "creditcard"
        case .paymentLimit: "checkmark.seal"
        }
    }

    public func badge(_ language: LioLanguage) -> String {
        switch self {
        case .policeRegistration:
            language.pick(en: "Within 24h", zh: "24 小时内", fr: "Sous 24 h", ja: "24時間以内", ru: "За 24 ч", es: "En 24 h", ko: "24시간 이내", de: "In 24 Std.")
        case .simMrz:
            language.pick(en: "Day 1–3", zh: "第 1–3 天", fr: "Jours 1–3", ja: "1〜3日目", ru: "Дни 1–3", es: "Días 1–3", ko: "1~3일차", de: "Tag 1–3")
        case .bankAccount:
            language.pick(en: "Week 1–2", zh: "第 1–2 周", fr: "Sem. 1–2", ja: "1〜2週目", ru: "Нед. 1–2", es: "Sem. 1–2", ko: "1~2주차", de: "Woche 1–2")
        case .paymentLimit:
            language.pick(en: "Week 2–4", zh: "第 2–4 周", fr: "Sem. 2–4", ja: "2〜4週目", ru: "Нед. 2–4", es: "Sem. 2–4", ko: "2~4주차", de: "Woche 2–4")
        }
    }
}

/// One actionable step in a city's 30-day newcomer onboarding checklist.
public struct LioLivingOnboardingStep: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let city: LioLivingCity
    public let category: LioLivingOnboardingCategory
    public let order: Int
    public let title: LioLivingCopy
    public let detail: LioLivingCopy
    public let tip: LioLivingCopy
    public let showsLandlordRegistrationCard: Bool

    public init(
        id: String,
        city: LioLivingCity,
        category: LioLivingOnboardingCategory,
        order: Int,
        title: LioLivingCopy,
        detail: LioLivingCopy,
        tip: LioLivingCopy,
        showsLandlordRegistrationCard: Bool = false
    ) {
        self.id = id
        self.city = city
        self.category = category
        self.order = order
        self.title = title
        self.detail = detail
        self.tip = tip
        self.showsLandlordRegistrationCard = showsLandlordRegistrationCard
    }
}

/// One of the 12 Chinese lease red-flag checklist items with polite pure-Chinese BrightFace script.
public struct LioLivingLeaseClause: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let number: Int
    public let title: LioLivingCopy
    public let redFlag: LioLivingCopy
    public let checkAction: LioLivingCopy
    public let politeMainZH: String
    public let politeDetailsZH: [String]
    public let politeNoteZH: String
    public let politeGloss: LioLivingCopy

    /// Builds a pure-Chinese BrightFace ShowCard with exactly one greeting ("您好") and one closing ("谢谢").
    func showCard(language: LioLanguage) -> LioShowCardContent {
        LioLivingShowCardBuilder.makePureChineseCard(
            language: language,
            leadZH: "您好，签约前我想确认这项租房条款：",
            mainZH: politeMainZH,
            detailsZH: politeDetailsZH,
            english: politeGloss.en,
            localizedGloss: politeGloss.text(language),
            noteZH: politeNoteZH,
            noteLocalized: LioLivingData.leaseDisclaimerShort.text(language)
        )
    }
}

/// Four high-frequency daily Chinese message categories.
public enum LioLivingMessageCategory: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case parcel
    case property
    case landlord
    case courier

    public var id: String { rawValue }

    public var symbol: String {
        switch self {
        case .parcel: "shippingbox"
        case .property: "wrench.and.screwdriver"
        case .landlord: "house"
        case .courier: "bicycle"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .parcel:
            language.pick(en: "Parcels", zh: "驿站取件", fr: "Colis", ja: "宅配・受取", ru: "Посылки", es: "Paquetes", ko: "택배 수령", de: "Pakete")
        case .property:
            language.pick(en: "Property", zh: "物业报修", fr: "Syndic", ja: "管理会社", ru: "УК дома", es: "Administración", ko: "관리실", de: "Hausverwaltung")
        case .landlord:
            language.pick(en: "Landlord", zh: "房东沟通", fr: "Bailleur", ja: "大家さん", ru: "Хозяин", es: "Propietario", ko: "집주인", de: "Vermieter")
        case .courier:
            language.pick(en: "Courier", zh: "快递外卖", fr: "Coursier", ja: "配達員", ru: "Курьер", es: "Repartidor", ko: "기사님", de: "Kurier")
        }
    }
}

/// One-tap copyable high-EQ pure Chinese reply template for everyday China life.
public struct LioLivingMessageTemplate: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let category: LioLivingMessageCategory
    public let title: LioLivingCopy
    public let scenario: LioLivingCopy
    /// Pure Simplified Chinese ready to paste into WeChat / SMS.
    public let chineseReply: String
    /// Main body line (without greeting/closing) used to render a clean single-greeting BrightFace ShowCard.
    public let brightFaceMainZH: String
    public let brightFaceDetailsZH: [String]
    public let gloss: LioLivingCopy

    func showCard(language: LioLanguage) -> LioShowCardContent {
        LioLivingShowCardBuilder.makePureChineseCard(
            language: language,
            leadZH: "您好，请帮我看一下这条消息：",
            mainZH: brightFaceMainZH,
            detailsZH: brightFaceDetailsZH,
            english: gloss.en,
            localizedGloss: gloss.text(language),
            noteZH: "我是外籍住户，中文交流有限，请文字回复方便我翻译。",
            noteLocalized: scenario.text(language)
        )
    }
}

/// Shared pure-Chinese BrightFace constructor guaranteeing zero duplicate greetings/thanks.
enum LioLivingShowCardBuilder {
    static func makePureChineseCard(
        language: LioLanguage,
        leadZH: String,
        mainZH: String,
        detailsZH: [String],
        english: String,
        localizedGloss: String,
        noteZH: String,
        noteLocalized: String
    ) -> LioShowCardContent {
        let useGloss = language != .english && language != .chinese
        return LioShowCardContent(
            leadZH: leadZH,
            mainZH: mainZH,
            detailsZH: detailsZH,
            english: [english],
            noteZH: noteZH,
            noteEN: noteLocalized,
            presentation: .general,
            gloss: useGloss ? [localizedGloss] : [],
            glossLanguage: useGloss ? language : .english,
            noteLocalized: useGloss ? noteLocalized : nil
        )
    }
}

/// Residence permit categories tracked locally (plus honest `.visaFree30` entry for non-resident tracking).
public enum LioLivingPermitType: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case zWork = "Z"
    case xStudy = "X"
    case qFamily = "Q"
    case sPrivate = "S"
    case visaFree30 = "VF30"

    public var id: String { rawValue }

    /// True for long-term PRC residence permits (Z/X/Q/S) subject to the 30-day advance renewal window.
    public var isResidencePermit: Bool {
        self != .visaFree30
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .zWork:
            language.pick(
                en: "Work Permit (Z)",
                zh: "工作居留许可（Z）",
                fr: "Permis travail (Z)",
                ja: "就労居留許可（Z）",
                ru: "Рабочий ВНЖ (Z)",
                es: "Residencia trabajo (Z)",
                ko: "취업 거류허가 (Z)",
                de: "Arbeitserlaubnis (Z)"
            )
        case .xStudy:
            language.pick(
                en: "Study Permit (X / X1)",
                zh: "学习居留许可（X / X1）",
                fr: "Permis études (X / X1)",
                ja: "留学居留許可（X / X1）",
                ru: "Учебный ВНЖ (X / X1)",
                es: "Residencia estudios (X / X1)",
                ko: "유학 거류허가 (X / X1)",
                de: "Studienaufenthalt (X / X1)"
            )
        case .qFamily:
            language.pick(
                en: "Family Permit (Q / Q1)",
                zh: "团聚居留许可（Q / Q1）",
                fr: "Permis famille (Q / Q1)",
                ja: "家族居留許可（Q / Q1）",
                ru: "Семейный ВНЖ (Q / Q1)",
                es: "Residencia familiar (Q / Q1)",
                ko: "가족 거류허가 (Q / Q1)",
                de: "Familienaufenthalt (Q / Q1)"
            )
        case .sPrivate:
            language.pick(
                en: "Private Affairs (S / S1)",
                zh: "私人事务许可（S / S1）",
                fr: "Affaires privées (S / S1)",
                ja: "私用居留許可（S / S1）",
                ru: "Личный ВНЖ (S / S1)",
                es: "Asuntos privados (S / S1)",
                ko: "개인 사유 거류허가 (S / S1)",
                de: "Privatangelegenheiten (S / S1)"
            )
        case .visaFree30:
            language.pick(
                en: "30-Day Visa-Free (No local work)",
                zh: "30 天免签（不可本地受雇）",
                fr: "Sans visa 30 j (sans emploi local)",
                ja: "30日ビザ免除（現地就労不可）",
                ru: "Без визы 30 дн. (без найма)",
                es: "Sin visado 30 d (sin empleo local)",
                ko: "30일 무비자 (현지 취업 불가)",
                de: "30 Tage visumfrei (keine lokale Arbeit)"
            )
        }
    }
}

/// Timezone-stable Gregorian calendar day (Asia/Shanghai) for 183-day & permit math.
public struct LioLivingDay: Codable, Comparable, Hashable, Sendable {
    public let year: Int
    public let month: Int
    public let day: Int

    private static var shanghaiCalendar: Calendar {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        return cal
    }

    public init?(year: Int, month: Int, day: Int) {
        guard (2000...2100).contains(year), (1...12).contains(month), (1...31).contains(day) else {
            return nil
        }
        let cal = Self.shanghaiCalendar
        var comps = DateComponents()
        comps.year = year
        comps.month = month
        comps.day = day
        comps.hour = 12
        guard let date = cal.date(from: comps) else { return nil }
        let check = cal.dateComponents([.year, .month, .day], from: date)
        guard check.year == year, check.month == month, check.day == day else { return nil }
        self.year = year
        self.month = month
        self.day = day
    }

    public init(date: Date) {
        let comps = Self.shanghaiCalendar.dateComponents([.year, .month, .day], from: date)
        self.year = comps.year ?? 2026
        self.month = comps.month ?? 1
        self.day = comps.day ?? 1
    }

    public init?(iso: String) {
        let parts = iso.split(separator: "-")
        guard parts.count == 3,
              let y = Int(parts[0]),
              let m = Int(parts[1]),
              let d = Int(parts[2]) else { return nil }
        self.init(year: y, month: m, day: d)
    }

    public var isoString: String {
        String(format: "%04d-%02d-%02d", year, month, day)
    }

    public var noonDate: Date {
        let cal = Self.shanghaiCalendar
        return cal.date(from: DateComponents(year: year, month: month, day: day, hour: 12)) ?? Date()
    }

    private static func gregorian(_ timeZone: TimeZone) -> Calendar {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = timeZone
        return cal
    }

    /// Calendar day picked in the user's own device time zone (always Gregorian, preventing cross-timezone ±1d drift).
    public init(picked date: Date, timeZone: TimeZone = .current) {
        let comps = Self.gregorian(timeZone).dateComponents([.year, .month, .day], from: date)
        self.year = comps.year ?? 2026
        self.month = comps.month ?? 1
        self.day = comps.day ?? 1
    }

    /// Local noon of this calendar day in the given time zone for `DatePicker` & locale-formatted display.
    public func pickerDate(timeZone: TimeZone = .current) -> Date {
        Self.gregorian(timeZone).date(from: DateComponents(year: year, month: month, day: day, hour: 12)) ?? noonDate
    }

    public func adding(days: Int) -> LioLivingDay {
        let cal = Self.shanghaiCalendar
        let shifted = cal.date(byAdding: .day, value: days, to: noonDate) ?? noonDate
        return LioLivingDay(date: shifted)
    }

    public func daysUntil(_ other: LioLivingDay) -> Int {
        let cal = Self.shanghaiCalendar
        return cal.dateComponents([.day], from: noonDate, to: other.noonDate).day ?? 0
    }

    public static func < (lhs: LioLivingDay, rhs: LioLivingDay) -> Bool {
        if lhs.year != rhs.year { return lhs.year < rhs.year }
        if lhs.month != rhs.month { return lhs.month < rhs.month }
        return lhs.day < rhs.day
    }
}

/// One China stay interval logged locally on-device (`exitDay == nil` means currently in Mainland China).
public struct LioLivingStayInterval: Identifiable, Codable, Equatable, Hashable, Sendable {
    public let id: UUID
    public let entryDay: LioLivingDay
    public let exitDay: LioLivingDay?

    public init?(id: UUID = UUID(), entryDay: LioLivingDay, exitDay: LioLivingDay? = nil) {
        if let exitDay, exitDay < entryDay {
            return nil
        }
        self.id = id
        self.entryDay = entryDay
        self.exitDay = exitDay
    }
}

public enum LioLivingTaxStatus: String, Equatable, Sendable {
    case low
    case approaching
    case warning
    case critical
    case reached183
}

public struct LioLivingTaxSummary: Equatable, Sendable {
    public let calendarYear: Int
    public let asOf: LioLivingDay
    public let cumulativeDays: Int
    public let full24hInteriorDays: Int
    public let thresholdDays: Int
    public let daysRemainingBefore183: Int
    public let reached183: Bool
    public let status: LioLivingTaxStatus
    public let currentlyInChina: Bool
    public let projected183Day: LioLivingDay?
    public let mergedIntervalCount: Int
}

public enum LioLivingPermitUrgency: String, Equatable, Sendable {
    case valid
    case upcomingSoon
    case renewalWindow
    case urgent
    case expired
}

public struct LioLivingPermitStatus: Equatable, Sendable {
    public let permitType: LioLivingPermitType
    public let expiryDay: LioLivingDay
    public let asOf: LioLivingDay
    public let leadDays: Int
    public let daysRemaining: Int
    /// Non-nil only for long-term residence permits (Z/X/Q/S); nil for `.visaFree30` (must exit on time).
    public let recommendedApplyBy: LioLivingDay?
    /// True only for long-term residence permits (Z/X/Q/S) inside the 30-day advance renewal window; always false for `.visaFree30`.
    public let isRenewalWindowOpen: Bool
    public let isExpired: Bool
    public let urgency: LioLivingPermitUrgency
}

/// Pure on-device 183-day tax-stay & Z/X/Q/S residence-permit calculator (exact parity with `residence_183.py`).
public enum LioLivingResidenceCalculator {
    public static let taxThresholdDays = 183
    public static let defaultRenewalLeadDays = 30

    private static func mergeSpans(_ spans: [(LioLivingDay, LioLivingDay)]) -> [(LioLivingDay, LioLivingDay)] {
        let ordered = spans.sorted { lhs, rhs in
            lhs.0 == rhs.0 ? lhs.1 < rhs.1 : lhs.0 < rhs.0
        }
        var merged: [(LioLivingDay, LioLivingDay)] = []
        for span in ordered {
            if let last = merged.last, span.0 <= last.1.adding(days: 1) {
                merged[merged.count - 1] = (last.0, max(last.1, span.1))
            } else {
                merged.append(span)
            }
        }
        return merged
    }

    public static func compute183Days(
        intervals: [LioLivingStayInterval],
        calendarYear: Int,
        today: LioLivingDay
    ) -> LioLivingTaxSummary {
        guard let yearStart = LioLivingDay(year: calendarYear, month: 1, day: 1),
              let yearEnd = LioLivingDay(year: calendarYear, month: 12, day: 31) else {
            return LioLivingTaxSummary(
                calendarYear: calendarYear,
                asOf: today,
                cumulativeDays: 0,
                full24hInteriorDays: 0,
                thresholdDays: taxThresholdDays,
                daysRemainingBefore183: taxThresholdDays,
                reached183: false,
                status: .low,
                currentlyInChina: false,
                projected183Day: nil,
                mergedIntervalCount: 0
            )
        }

        let effectiveCap = min(yearEnd, today)
        let full24hCap = min(yearEnd, today.adding(days: -1))
        var clipped: [(LioLivingDay, LioLivingDay)] = []
        var full24hSpans: [(LioLivingDay, LioLivingDay)] = []
        var currentlyInChina = false
        var hasOpenActiveStay = false
        var maxActivePlannedExit: LioLivingDay? = nil

        for interval in intervals {
            if interval.entryDay <= today && (interval.exitDay == nil || interval.exitDay! > today) {
                currentlyInChina = true
                if let exitDay = interval.exitDay {
                    if let currentMax = maxActivePlannedExit {
                        maxActivePlannedExit = max(currentMax, exitDay)
                    } else {
                        maxActivePlannedExit = exitDay
                    }
                } else {
                    hasOpenActiveStay = true
                }
            }

            let end: LioLivingDay
            if let exitDay = interval.exitDay {
                end = min(exitDay, effectiveCap)
            } else {
                guard interval.entryDay <= today else { continue }
                end = effectiveCap
            }
            let start = max(interval.entryDay, yearStart)
            if start <= end {
                clipped.append((start, end))
            }

            // Strict unbridged full-24h interior days (MOF/STA Announcement 2019 No. 35 reference):
            // Day d counts only if strictly inside a single raw interval (entry < d < exit) AND d < today.
            let interiorStart = max(yearStart, interval.entryDay.adding(days: 1))
            let interiorEnd: LioLivingDay
            if let exitDay = interval.exitDay {
                interiorEnd = min(full24hCap, exitDay.adding(days: -1))
            } else {
                interiorEnd = full24hCap
            }
            if interiorStart <= interiorEnd {
                full24hSpans.append((interiorStart, interiorEnd))
            }
        }

        let merged = mergeSpans(clipped)
        let cumulativeDays = merged.reduce(0) { acc, span in
            acc + span.0.daysUntil(span.1) + 1
        }

        let mergedFull24h = mergeSpans(full24hSpans)
        let full24hDays = mergedFull24h.reduce(0) { acc, span in
            acc + span.0.daysUntil(span.1) + 1
        }

        let remaining = max(0, taxThresholdDays - cumulativeDays)
        let reached183 = cumulativeDays >= taxThresholdDays
        let status: LioLivingTaxStatus
        if reached183 {
            status = .reached183
        } else if cumulativeDays >= 170 {
            status = .critical
        } else if cumulativeDays >= 150 {
            status = .warning
        } else if cumulativeDays >= 120 {
            status = .approaching
        } else {
            status = .low
        }

        var projected: LioLivingDay? = nil
        if !reached183 && currentlyInChina && today.year == calendarYear {
            let candidate = today.adding(days: remaining)
            let projectionLimit = hasOpenActiveStay ? yearEnd : min(yearEnd, maxActivePlannedExit ?? yearEnd)
            if candidate <= projectionLimit {
                projected = candidate
            }
        }

        return LioLivingTaxSummary(
            calendarYear: calendarYear,
            asOf: today,
            cumulativeDays: cumulativeDays,
            full24hInteriorDays: full24hDays,
            thresholdDays: taxThresholdDays,
            daysRemainingBefore183: remaining,
            reached183: reached183,
            status: status,
            currentlyInChina: currentlyInChina,
            projected183Day: projected,
            mergedIntervalCount: merged.count
        )
    }

    public static func computePermitRenewal(
        permitType: LioLivingPermitType,
        expiryDay: LioLivingDay,
        today: LioLivingDay,
        leadDays: Int = defaultRenewalLeadDays
    ) -> LioLivingPermitStatus {
        let clampedLead = min(max(leadDays, 1), 90)
        let daysRemaining = today.daysUntil(expiryDay)
        let isExpired = daysRemaining < 0

        // 30-day visa-free stays are NOT renewable residence permits: disable 30d renewal window & apply-by date.
        guard permitType.isResidencePermit else {
            let urgency: LioLivingPermitUrgency
            if isExpired {
                urgency = .expired
            } else if daysRemaining <= 3 {
                urgency = .urgent
            } else if daysRemaining <= 7 {
                urgency = .upcomingSoon
            } else {
                urgency = .valid
            }
            return LioLivingPermitStatus(
                permitType: permitType,
                expiryDay: expiryDay,
                asOf: today,
                leadDays: 0,
                daysRemaining: daysRemaining,
                recommendedApplyBy: nil,
                isRenewalWindowOpen: false,
                isExpired: isExpired,
                urgency: urgency
            )
        }

        let recommendedApplyBy = expiryDay.adding(days: -clampedLead)
        let isRenewalWindowOpen = !isExpired && daysRemaining <= clampedLead

        let urgency: LioLivingPermitUrgency
        if isExpired {
            urgency = .expired
        } else if daysRemaining <= min(7, clampedLead) {
            urgency = .urgent
        } else if daysRemaining <= clampedLead {
            urgency = .renewalWindow
        } else if daysRemaining <= 60 {
            urgency = .upcomingSoon
        } else {
            urgency = .valid
        }

        return LioLivingPermitStatus(
            permitType: permitType,
            expiryDay: expiryDay,
            asOf: today,
            leadDays: clampedLead,
            daysRemaining: daysRemaining,
            recommendedApplyBy: recommendedApplyBy,
            isRenewalWindowOpen: isRenewalWindowOpen,
            isExpired: isExpired,
            urgency: urgency
        )
    }
}

/// Zero-PII on-device snapshot persisted per account (never uploaded, cleared on sign-out & account deletion).
public struct LioLivingLocalState: Codable, Equatable, Sendable {
    public var selectedCity: LioLivingCity
    public var completedStepIDs: Set<String>
    public var checkedLeaseClauseIDs: Set<String>
    public var permitType: LioLivingPermitType
    public var permitExpiryDay: LioLivingDay?
    public var stayIntervals: [LioLivingStayInterval]
    public var selectedTaxYear: Int

    public init(
        selectedCity: LioLivingCity = .shanghai,
        completedStepIDs: Set<String> = [],
        checkedLeaseClauseIDs: Set<String> = [],
        permitType: LioLivingPermitType = .zWork,
        permitExpiryDay: LioLivingDay? = nil,
        stayIntervals: [LioLivingStayInterval] = [],
        selectedTaxYear: Int = LioLivingDay(date: .now).year
    ) {
        self.selectedCity = selectedCity
        self.completedStepIDs = completedStepIDs
        self.checkedLeaseClauseIDs = checkedLeaseClauseIDs
        self.permitType = permitType
        self.permitExpiryDay = permitExpiryDay
        self.stayIntervals = stayIntervals
        self.selectedTaxYear = selectedTaxYear
    }
}

/// Account-isolated on-device store for `G2C Living` (zero PII, zero server upload, full sign-out & deletion cleanup).
@MainActor
@Observable
public final class LioLivingStore {
    nonisolated public static let directoryName = "living-os"
    nonisolated public static let fileName = "living-os.json"
    /// Shared fallback UserDefaults key; registered in `LioDeviceDefaultsCleanup.keys` & `.signOutKeys`.
    nonisolated public static let defaultsKey = "lio.living.state.v1"

    public private(set) var state: LioLivingLocalState = LioLivingLocalState()

    private var accountDirectory: URL?
    private var defaults: UserDefaults
    private var persistenceEnabled: Bool
    private var allowDefaultsFallback: Bool

    public init(
        directory: URL? = nil,
        defaults: UserDefaults = .standard,
        allowDefaultsFallback: Bool = false
    ) {
        self.accountDirectory = directory
        self.defaults = defaults
        self.allowDefaultsFallback = (directory == nil && allowDefaultsFallback)
        self.persistenceEnabled = (directory != nil || allowDefaultsFallback)
    }

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    nonisolated private static func fileURL(in directory: URL) -> URL {
        directory.appendingPathComponent(fileName, isDirectory: false)
    }

    /// Binds this store to an account directory when the session is active, or unbinds and clears RAM
    /// without touching disk or global `UserDefaults` when the session is unavailable.
    public func bind(
        directory: URL?,
        sessionAvailable: Bool = true,
        defaults: UserDefaults = .standard,
        allowDefaultsFallback: Bool = false
    ) {
        guard sessionAvailable else {
            unbindAndClearMemory()
            return
        }
        self.accountDirectory = directory
        self.defaults = defaults
        self.allowDefaultsFallback = (directory == nil && allowDefaultsFallback)
        self.persistenceEnabled = (directory != nil || allowDefaultsFallback)
        reload()
    }

    /// Unbinds any account directory, disables all disk/`UserDefaults` writes, and wipes in-memory state.
    /// Prevents transient session drops (`session?.available == false`) from overwriting disk files or
    /// leaking personal stay/permit records into global `UserDefaults.standard`.
    public func unbindAndClearMemory() {
        accountDirectory = nil
        persistenceEnabled = false
        allowDefaultsFallback = false
        state = LioLivingLocalState()
    }

    public func reload() {
        guard persistenceEnabled else {
            state = LioLivingLocalState()
            return
        }
        let decoder = JSONDecoder()
        if let directory = accountDirectory {
            let url = Self.fileURL(in: directory)
            if let data = try? Data(contentsOf: url),
               let loaded = try? decoder.decode(LioLivingLocalState.self, from: data) {
                state = loaded
                return
            }
            state = LioLivingLocalState()
            return
        }
        if allowDefaultsFallback,
           let data = defaults.data(forKey: Self.defaultsKey),
           let loaded = try? decoder.decode(LioLivingLocalState.self, from: data) {
            state = loaded
        } else {
            state = LioLivingLocalState()
        }
    }

    public func selectCity(_ city: LioLivingCity) {
        state.selectedCity = city
        persist()
    }

    public func toggleOnboardingStep(_ stepID: String) {
        if state.completedStepIDs.contains(stepID) {
            state.completedStepIDs.remove(stepID)
        } else {
            state.completedStepIDs.insert(stepID)
        }
        persist()
    }

    public func toggleLeaseClause(_ clauseID: String) {
        if state.checkedLeaseClauseIDs.contains(clauseID) {
            state.checkedLeaseClauseIDs.remove(clauseID)
        } else {
            state.checkedLeaseClauseIDs.insert(clauseID)
        }
        persist()
    }

    public func updatePermit(type: LioLivingPermitType, expiryDay: LioLivingDay?) {
        state.permitType = type
        state.permitExpiryDay = expiryDay
        persist()
    }

    public func setTaxYear(_ year: Int) {
        guard (2000...2100).contains(year) else { return }
        state.selectedTaxYear = year
        persist()
    }

    @discardableResult
    public func addStayInterval(entryDay: LioLivingDay, exitDay: LioLivingDay?) -> Bool {
        guard let interval = LioLivingStayInterval(entryDay: entryDay, exitDay: exitDay) else {
            return false
        }
        state.stayIntervals.append(interval)
        state.stayIntervals.sort { $0.entryDay < $1.entryDay }
        persist()
        return true
    }

    public func removeStayInterval(id: UUID) {
        state.stayIntervals.removeAll { $0.id == id }
        persist()
    }

    /// Wipes in-memory state and disables persistence until cleanly rebound.
    public func clearMemoryState() {
        unbindAndClearMemory()
    }

    /// Permanently erases both on-device file storage and UserDefaults fallback for this account.
    public func clearAll() {
        state = LioLivingLocalState()
        if let directory = accountDirectory {
            let url = Self.fileURL(in: directory)
            try? FileManager.default.removeItem(at: url)
        }
        defaults.removeObject(forKey: Self.defaultsKey)
    }

    public static func erase(inMessageDirectory messageDirectory: URL?, defaults: UserDefaults = .standard) {
        if let messageDirectory {
            let dir = storageDirectory(inMessageDirectory: messageDirectory)
            try? FileManager.default.removeItem(at: fileURL(in: dir))
            if let remaining = try? FileManager.default.contentsOfDirectory(atPath: dir.path), remaining.isEmpty {
                try? FileManager.default.removeItem(at: dir)
            }
        }
        defaults.removeObject(forKey: defaultsKey)
    }

    private func persist() {
        guard persistenceEnabled else { return }
        guard let data = try? JSONEncoder().encode(state) else { return }
        if let directory = accountDirectory {
            let fm = FileManager.default
            try? fm.createDirectory(
                at: directory,
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700]
            )
            var dirURL = directory
            var dirValues = URLResourceValues()
            dirValues.isExcludedFromBackup = true
            try? dirURL.setResourceValues(dirValues)

            var fileURL = Self.fileURL(in: directory)
            #if os(iOS)
            try? data.write(to: fileURL, options: [.atomic, .completeFileProtection])
            #else
            try? data.write(to: fileURL, options: [.atomic])
            #endif
            try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fileURL.path)
            var fileValues = URLResourceValues()
            fileValues.isExcludedFromBackup = true
            try? fileURL.setResourceValues(fileValues)
        } else if allowDefaultsFallback {
            defaults.set(data, forKey: Self.defaultsKey)
        }
    }
}
