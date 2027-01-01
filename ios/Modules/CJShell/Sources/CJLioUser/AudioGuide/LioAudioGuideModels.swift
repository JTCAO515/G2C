import Foundation

/// Immutable 8-language text bundle for the GPS City Audio Guide (strict 8-lang parity, zero binary `.text()`).
public struct LioAudioGuideCopy: Equatable, Hashable, Sendable {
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

    public var allValues: [String] {
        [en, zh, fr, ja, ru, es, ko, de]
    }
}

/// Twenty heritage & destination cities in the GPS City Audio Guide corpus.
public enum LioAudioGuideCity: String, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case beijing
    case shanghai
    case xian
    case chengdu
    case guangzhou
    case hangzhou
    case suzhou
    case chongqing
    case guilin
    case hongkong
    case macau
    case nanjing
    case zhangjiajie
    case lijiang
    case harbin
    case shenzhen
    case xiamen
    case wuhan
    case qingdao
    case sanya

    public var id: String { rawValue }

    /// Resolves a normalized city slug or display alias (e.g. `"hong_kong"`, `"xi'an"`, `"shenzhen"`) to a guide city.
    public static func resolve(cityID: String?) -> LioAudioGuideCity? {
        guard let raw = cityID?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !raw.isEmpty else {
            return nil
        }
        let compact = raw
            .replacingOccurrences(of: "_", with: "")
            .replacingOccurrences(of: "-", with: "")
            .replacingOccurrences(of: " ", with: "")
            .replacingOccurrences(of: "'", with: "")
            .replacingOccurrences(of: "’", with: "")
        if let direct = LioAudioGuideCity(rawValue: compact) {
            return direct
        }
        switch compact {
        case "hk", "hongkongsar": return .hongkong
        case "mo", "macao", "macausar": return .macau
        case "peking": return .beijing
        case "canton": return .guangzhou
        default: return nil
        }
    }

    /// Authoritative 6-digit PRC GB/T 2260 administrative division code.
    public var adcode: String {
        switch self {
        case .beijing: "110000"
        case .shanghai: "310000"
        case .xian: "610100"
        case .chengdu: "510100"
        case .guangzhou: "440100"
        case .hangzhou: "330100"
        case .suzhou: "320500"
        case .chongqing: "500000"
        case .guilin: "450300"
        case .hongkong: "810000"
        case .macau: "820000"
        case .nanjing: "320100"
        case .zhangjiajie: "430800"
        case .lijiang: "530700"
        case .harbin: "230100"
        case .shenzhen: "440300"
        case .xiamen: "350200"
        case .wuhan: "420100"
        case .qingdao: "370200"
        case .sanya: "460200"
        }
    }

    public func title(_ language: LioLanguage) -> String {
        switch self {
        case .beijing:
            language.pick(en: "Beijing", zh: "北京", fr: "Pékin", ja: "北京", ru: "Пекин", es: "Pekín", ko: "베이징", de: "Peking")
        case .shanghai:
            language.pick(en: "Shanghai", zh: "上海", fr: "Shanghai", ja: "上海", ru: "Шанхай", es: "Shanghái", ko: "상하이", de: "Shanghai")
        case .xian:
            language.pick(en: "Xi'an", zh: "西安", fr: "Xi'an", ja: "西安", ru: "Сиань", es: "Xi'an", ko: "시안", de: "Xi'an")
        case .chengdu:
            language.pick(en: "Chengdu", zh: "成都", fr: "Chengdu", ja: "成都", ru: "Чэнду", es: "Chengdu", ko: "청두", de: "Chengdu")
        case .guangzhou:
            language.pick(en: "Guangzhou", zh: "广州", fr: "Canton", ja: "広州", ru: "Гуанчжоу", es: "Cantón", ko: "광저우", de: "Guangzhou")
        case .hangzhou:
            language.pick(en: "Hangzhou", zh: "杭州", fr: "Hangzhou", ja: "杭州", ru: "Ханчжоу", es: "Hangzhou", ko: "항저우", de: "Hangzhou")
        case .suzhou:
            language.pick(en: "Suzhou", zh: "苏州", fr: "Suzhou", ja: "蘇州", ru: "Сучжоу", es: "Suzhou", ko: "쑤저우", de: "Suzhou")
        case .chongqing:
            language.pick(en: "Chongqing", zh: "重庆", fr: "Chongqing", ja: "重慶", ru: "Чунцин", es: "Chongqing", ko: "충칭", de: "Chongqing")
        case .guilin:
            language.pick(en: "Guilin", zh: "桂林", fr: "Guilin", ja: "桂林", ru: "Гуйлинь", es: "Guilin", ko: "구이린", de: "Guilin")
        case .hongkong:
            language.pick(en: "Hong Kong", zh: "香港", fr: "Hong Kong", ja: "香港", ru: "Гонконг", es: "Hong Kong", ko: "홍콩", de: "Hongkong")
        case .macau:
            language.pick(en: "Macau", zh: "澳门", fr: "Macao", ja: "マカオ", ru: "Макао", es: "Macao", ko: "마카오", de: "Macau")
        case .nanjing:
            language.pick(en: "Nanjing", zh: "南京", fr: "Nankin", ja: "南京", ru: "Нанкин", es: "Nankín", ko: "난징", de: "Nanjing")
        case .zhangjiajie:
            language.pick(en: "Zhangjiajie", zh: "张家界", fr: "Zhangjiajie", ja: "張家界", ru: "Чжанцзяцзе", es: "Zhangjiajie", ko: "장자제", de: "Zhangjiajie")
        case .lijiang:
            language.pick(en: "Lijiang", zh: "丽江", fr: "Lijiang", ja: "麗江", ru: "Лицзян", es: "Lijiang", ko: "리장", de: "Lijiang")
        case .harbin:
            language.pick(en: "Harbin", zh: "哈尔滨", fr: "Harbin", ja: "ハルビン", ru: "Харбин", es: "Harbin", ko: "하얼빈", de: "Harbin")
        case .shenzhen:
            language.pick(en: "Shenzhen", zh: "深圳", fr: "Shenzhen", ja: "深圳", ru: "Шэньчжэнь", es: "Shenzhen", ko: "선전", de: "Shenzhen")
        case .xiamen:
            language.pick(en: "Xiamen", zh: "厦门", fr: "Xiamen", ja: "厦門", ru: "Сямэнь", es: "Xiamen", ko: "샤먼", de: "Xiamen")
        case .wuhan:
            language.pick(en: "Wuhan", zh: "武汉", fr: "Wuhan", ja: "武漢", ru: "Ухань", es: "Wuhan", ko: "우한", de: "Wuhan")
        case .qingdao:
            language.pick(en: "Qingdao", zh: "青岛", fr: "Qingdao", ja: "青島", ru: "Циндао", es: "Qingdao", ko: "칭다오", de: "Qingdao")
        case .sanya:
            language.pick(en: "Sanya", zh: "三亚", fr: "Sanya", ja: "三亜", ru: "Санья", es: "Sanya", ko: "싼야", de: "Sanya")
        }
    }
}

/// Coordinate reference system for local on-device geofence calculations.
public enum LioAudioGuideCoordinateSystem: String, Codable, Hashable, Sendable {
    case gcj02
    case wgs84
}

/// Geographic anchor coordinate with strict finiteness and range checks.
public struct LioAudioGuideCoordinate: Equatable, Hashable, Sendable {
    public let latitude: Double
    public let longitude: Double
    public let system: LioAudioGuideCoordinateSystem

    public init(latitude: Double, longitude: Double, system: LioAudioGuideCoordinateSystem = .gcj02) {
        self.latitude = latitude
        self.longitude = longitude
        self.system = system
    }

    public var isValid: Bool {
        latitude.isFinite
            && longitude.isFinite
            && (-90.0...90.0).contains(latitude)
            && (-180.0...180.0).contains(longitude)
    }
}

/// Supported playback speed steps for offline voice narration.
public enum LioAudioGuidePlaybackRate: Double, CaseIterable, Codable, Identifiable, Hashable, Sendable {
    case slow = 0.85
    case normal = 1.0
    case brisk = 1.25
    case fast = 1.5

    public var id: Double { rawValue }

    public var displayLabel: String {
        switch self {
        case .slow: "0.85×"
        case .normal: "1.0×"
        case .brisk: "1.25×"
        case .fast: "1.5×"
        }
    }

    /// Maps logical playback multiplier onto `AVSpeechUtterance` rate scale around default speech rate.
    public func utteranceRate(defaultRate: Float, minRate: Float, maxRate: Float) -> Float {
        let scaled = defaultRate * Float(rawValue)
        return min(max(scaled, minRate), maxRate)
    }

    public var next: LioAudioGuidePlaybackRate {
        let all = Self.allCases
        guard let idx = all.firstIndex(of: self) else { return .normal }
        return all[(idx + 1) % all.count]
    }
}

/// Controlled entitlement gate protocol for unlocking chapters beyond free Chapter 1 previews.
/// Complies with Apple 3.1.1: introduces zero unconfigured StoreKit purchase SKUs and zero Web steering.
public protocol LioAudioGuideEntitlementProviding: Sendable {
    var isAudioGuideUnlocked: Bool { get }
}

public struct LioAudioGuideEntitlementGate: LioAudioGuideEntitlementProviding, Equatable, Hashable, Sendable {
    public let isAudioGuideUnlocked: Bool

    public init(isAudioGuideUnlocked: Bool = false) {
        self.isAudioGuideUnlocked = isAudioGuideUnlocked
    }
}

/// Narration script language strategy for on-device offline speech synthesis.
public enum LioAudioGuideNarrationLanguagePolicy: String, Codable, Hashable, Sendable {
    /// Native 8-language scripts (`en/zh/fr/ja/ru/es/ko/de`), matching the active UI voice tag.
    case allEightLanguages
    /// Museum-grade bilingual master scripts (`en` + `zh`) with full 8-language UI chrome (`zh` -> `zh-CN`, others -> `en-US`).
    case bilingualMasterEnZh
}

/// Catalog tier distinguishing 8-language flagship landmark packs from curated `#KB33` deep city routes.
public enum LioAudioGuidePackKind: String, Codable, Hashable, Sendable {
    case flagshipLandmark
    case deepTour
}

/// Mobility mode metadata for curated deep city routes across all 20 cities.
public enum LioAudioGuideTourMobilityMode: String, Codable, CaseIterable, Hashable, Sendable {
    case walking
    case cycling
    case walkingPlusMetro = "walking_plus_metro"
    case walkingPlusShuttle = "walking_plus_shuttle"
    case walkingPlusTransit = "walking_plus_transit"
    case walkingPlusCableway = "walking_plus_cableway"
    case ferryAndWalking = "ferry_and_walking"
    case riverCruise = "river_cruise"

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .walking:
            language.pick(
                en: "Walking Tour",
                zh: "步行深度游",
                fr: "Parcours à pied",
                ja: "徒歩ツアー",
                ru: "Пеший маршрут",
                es: "Recorrido a pie",
                ko: "도보 투어",
                de: "Rundgang zu Fuß"
            )
        case .cycling:
            language.pick(
                en: "Heritage Cycling",
                zh: "古城骑行线",
                fr: "Circuit à vélo",
                ja: "サイクリングコース",
                ru: "Веломаршрут",
                es: "Ruta en bicicleta",
                ko: "자전거 투어",
                de: "Radtour"
            )
        case .walkingPlusMetro:
            language.pick(
                en: "Walking + Metro",
                zh: "步行 + 地铁衔接",
                fr: "Marche + métro",
                ja: "徒歩＋地下鉄",
                ru: "Пешком + метро",
                es: "A pie + metro",
                ko: "도보 + 지하철",
                de: "Zu Fuß + U-Bahn"
            )
        case .walkingPlusShuttle:
            language.pick(
                en: "Walking + Shuttle",
                zh: "步行 + 园区观光车",
                fr: "Marche + navette",
                ja: "徒歩＋園内シャトル",
                ru: "Пешком + шаттл",
                es: "A pie + lanzadera",
                ko: "도보 + 원내 셔틀",
                de: "Zu Fuß + Shuttle"
            )
        case .walkingPlusTransit:
            language.pick(
                en: "Walking + Transit",
                zh: "步行 + 公共交通",
                fr: "Marche + transports",
                ja: "徒歩＋公共交通",
                ru: "Пешком + транспорт",
                es: "A pie + transporte",
                ko: "도보 + 대중교통",
                de: "Zu Fuß + ÖPNV"
            )
        case .walkingPlusCableway:
            language.pick(
                en: "Walking + Cableway",
                zh: "步行 + 高山索道",
                fr: "Marche + téléphérique",
                ja: "徒歩＋ロープウェイ",
                ru: "Пешком + канатная дорога",
                es: "A pie + teleférico",
                ko: "도보 + 케이블카",
                de: "Zu Fuß + Seilbahn"
            )
        case .ferryAndWalking:
            language.pick(
                en: "Ferry + Walking",
                zh: "渡轮 + 滨水步行",
                fr: "Ferry + marche",
                ja: "フェリー＋徒歩",
                ru: "Паром + пешком",
                es: "Ferri + a pie",
                ko: "페리 + 도보",
                de: "Fähre + zu Fuß"
            )
        case .riverCruise:
            language.pick(
                en: "River Cruise",
                zh: "江上漫游游船",
                fr: "Croisière fluviale",
                ja: "川下りクルーズ",
                ru: "Речной круиз",
                es: "Crucero fluvial",
                ko: "강 유람선 투어",
                de: "Flusskreuzfahrt"
            )
        }
    }
}

/// Difficulty metadata for curated `#KB33` deep city routes.
public enum LioAudioGuideTourDifficulty: String, Codable, CaseIterable, Hashable, Sendable {
    case easy
    case moderate
    case challenging

    public func label(_ language: LioLanguage) -> String {
        switch self {
        case .easy:
            language.pick(
                en: "Easy Pace",
                zh: "轻松漫步",
                fr: "Facile",
                ja: "ゆったり",
                ru: "Лёгкий темп",
                es: "Suave",
                ko: "여유 코스",
                de: "Leicht"
            )
        case .moderate:
            language.pick(
                en: "Moderate Walk",
                zh: "适中步行",
                fr: "Modéré",
                ja: "標準ペース",
                ru: "Средний темп",
                es: "Moderado",
                ko: "보통 난이도",
                de: "Mittel"
            )
        case .challenging:
            language.pick(
                en: "Active Climb",
                zh: "登高进阶",
                fr: "Soutenu",
                ja: "健脚向け",
                ru: "Активный маршрут",
                es: "Exigente",
                ko: "활동 코스",
                de: "Anspruchsvoll"
            )
        }
    }
}

/// Single narrated chapter inside a landmark audio guide pack.
public struct LioAudioGuideStop: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let packID: String
    public let placeID: String
    public let order: Int
    public let isPreview: Bool
    public let geofenceEnabled: Bool
    public let anchor: LioAudioGuideCoordinate
    public let triggerRadiusMeters: Double
    public let exitHysteresisMeters: Double
    public let durationSeconds: Int
    public let title: LioAudioGuideCopy
    public let summary: LioAudioGuideCopy
    public let script: LioAudioGuideCopy
    public let narrationLanguagePolicy: LioAudioGuideNarrationLanguagePolicy
    public let supportedScriptLanguages: Set<LioLanguage>
    public let walkingCue: LioAudioGuideCopy?
    public let insiderStory: LioAudioGuideCopy?
    public let familyKidHook: LioAudioGuideCopy?
    public let photoSpotTip: LioAudioGuideCopy?
    public let insiderStoryEN: String?
    public let familyKidHookEN: String?
    public let photoSpotTipEN: String?
    public let officialSources: [URL]
    public let coordinateProvenance: String?

    public init(
        id: String,
        packID: String,
        placeID: String,
        order: Int,
        isPreview: Bool,
        geofenceEnabled: Bool,
        anchor: LioAudioGuideCoordinate,
        triggerRadiusMeters: Double,
        exitHysteresisMeters: Double,
        durationSeconds: Int,
        title: LioAudioGuideCopy,
        summary: LioAudioGuideCopy,
        script: LioAudioGuideCopy,
        narrationLanguagePolicy: LioAudioGuideNarrationLanguagePolicy = .allEightLanguages,
        supportedScriptLanguages: Set<LioLanguage>? = nil,
        walkingCue: LioAudioGuideCopy? = nil,
        insiderStory: LioAudioGuideCopy? = nil,
        familyKidHook: LioAudioGuideCopy? = nil,
        photoSpotTip: LioAudioGuideCopy? = nil,
        insiderStoryEN: String? = nil,
        familyKidHookEN: String? = nil,
        photoSpotTipEN: String? = nil,
        officialSources: [URL] = [],
        coordinateProvenance: String? = nil
    ) {
        self.id = id
        self.packID = packID
        self.placeID = placeID
        self.order = order
        self.isPreview = isPreview
        self.geofenceEnabled = geofenceEnabled
        self.anchor = anchor
        self.triggerRadiusMeters = triggerRadiusMeters
        self.exitHysteresisMeters = exitHysteresisMeters
        self.durationSeconds = durationSeconds
        self.title = title
        self.summary = summary
        self.script = script
        self.narrationLanguagePolicy = narrationLanguagePolicy
        if let supportedScriptLanguages {
            self.supportedScriptLanguages = supportedScriptLanguages
        } else {
            switch narrationLanguagePolicy {
            case .allEightLanguages:
                self.supportedScriptLanguages = Set(LioLanguage.allCases)
            case .bilingualMasterEnZh:
                self.supportedScriptLanguages = [.english, .chinese]
            }
        }
        self.walkingCue = walkingCue
        self.insiderStory = insiderStory
        self.familyKidHook = familyKidHook
        self.photoSpotTip = photoSpotTip
        self.insiderStoryEN = insiderStoryEN ?? insiderStory?.en
        self.familyKidHookEN = familyKidHookEN ?? familyKidHook?.en
        self.photoSpotTipEN = photoSpotTipEN ?? photoSpotTip?.en
        self.officialSources = officialSources
        self.coordinateProvenance = coordinateProvenance
    }

    /// Resolves exact script language when natively localized, otherwise safely falls back to `.english`.
    public func resolvedScriptLanguage(for language: LioLanguage) -> LioLanguage {
        if supportedScriptLanguages.contains(language) {
            return language
        }
        return .english
    }

    public func usesEnglishScriptFallback(for language: LioLanguage) -> Bool {
        !supportedScriptLanguages.contains(language)
    }

    /// Clamped exit hysteresis boundary aligned 1:1 with `LioAudioGuideGeofenceEvaluator`.
    public var exitRadiusMeters: Double {
        LioAudioGuideGeofenceEvaluator.clampedTriggerRadiusMeters(triggerRadiusMeters)
            + LioAudioGuideGeofenceEvaluator.clampedHysteresisMeters(exitHysteresisMeters)
    }

    public func isAccessible(isAudioGuideUnlocked: Bool) -> Bool {
        isPreview || isAudioGuideUnlocked
    }
}

/// Complete ADR-0018 compliant cultural audio guide pack for one official-channel landmark.
public struct LioAudioGuidePack: Identifiable, Equatable, Hashable, Sendable {
    public let id: String
    public let bookingRuleID: String
    public let placeID: String
    public let city: LioAudioGuideCity
    public let title: LioAudioGuideCopy
    public let subtitle: LioAudioGuideCopy
    public let venueName: LioAudioGuideCopy
    /// ADR-0018 invariant: official-only venues never route through third-party ticket resellers.
    public let officialOnly: Bool
    /// ADR-0018 invariant: strictly zero OTA affiliate or commission links.
    public let partnerLinks: Bool
    /// ADR-0018 invariant: independent cultural audio commentary never includes admission tickets.
    public let includesTicket: Bool
    public let officialTicketURL: URL
    public let officialChannelName: LioAudioGuideCopy
    public let officialBookingNote: LioAudioGuideCopy
    public let stops: [LioAudioGuideStop]
    public let kind: LioAudioGuidePackKind
    public let isOfficialOnlyVenue: Bool
    public let mobilityMode: LioAudioGuideTourMobilityMode?
    public let difficulty: LioAudioGuideTourDifficulty?
    public let recommendedDurationMinutes: Int?
    public let walkingDistanceKm: Double?
    public let verifiedCoordinateCount: Int?
    public let officialSources: [URL]

    public init(
        id: String,
        bookingRuleID: String,
        placeID: String,
        city: LioAudioGuideCity,
        title: LioAudioGuideCopy,
        subtitle: LioAudioGuideCopy,
        venueName: LioAudioGuideCopy,
        officialOnly: Bool = true,
        partnerLinks: Bool = false,
        includesTicket: Bool = false,
        officialTicketURL: URL,
        officialChannelName: LioAudioGuideCopy,
        officialBookingNote: LioAudioGuideCopy,
        stops: [LioAudioGuideStop],
        kind: LioAudioGuidePackKind = .flagshipLandmark,
        isOfficialOnlyVenue: Bool = true,
        mobilityMode: LioAudioGuideTourMobilityMode? = nil,
        difficulty: LioAudioGuideTourDifficulty? = nil,
        recommendedDurationMinutes: Int? = nil,
        walkingDistanceKm: Double? = nil,
        verifiedCoordinateCount: Int? = nil,
        officialSources: [URL] = []
    ) {
        self.id = id
        self.bookingRuleID = bookingRuleID
        self.placeID = placeID
        self.city = city
        self.title = title
        self.subtitle = subtitle
        self.venueName = venueName
        self.officialOnly = officialOnly
        self.partnerLinks = partnerLinks
        self.includesTicket = includesTicket
        self.officialTicketURL = officialTicketURL
        self.officialChannelName = officialChannelName
        self.officialBookingNote = officialBookingNote
        self.stops = stops
        self.kind = kind
        self.isOfficialOnlyVenue = isOfficialOnlyVenue
        self.mobilityMode = mobilityMode
        self.difficulty = difficulty
        self.recommendedDurationMinutes = recommendedDurationMinutes
        self.walkingDistanceKm = walkingDistanceKm
        self.verifiedCoordinateCount = verifiedCoordinateCount
        self.officialSources = officialSources
    }

    public var totalDurationSeconds: Int {
        stops.reduce(0) { $0 + $1.durationSeconds }
    }

    public var geofencedStops: [LioAudioGuideStop] {
        stops.filter(\.geofenceEnabled)
    }
}

/// Deterministic outcome of an on-device GPS geofence evaluation.
public enum LioAudioGuideTriggerStatus: String, Equatable, Hashable, Sendable {
    case triggered
    case insideDebounced
    case cooldownSuppressed
    case outside
    case lockedPreviewOnly
    case lowAccuracy
    case invalidCoordinate
}

/// Privacy-safe geofence evaluation output: strictly contains NO user latitude or longitude.
public struct LioAudioGuideGeofenceEvaluation: Equatable, Hashable, Sendable {
    public let status: LioAudioGuideTriggerStatus
    public let stopID: String?
    public let packID: String?
    public let distanceMeters: Double?
    public let requiresUnlock: Bool
    public let activeStopIDs: [String]

    public init(
        status: LioAudioGuideTriggerStatus,
        stopID: String?,
        packID: String?,
        distanceMeters: Double?,
        requiresUnlock: Bool,
        activeStopIDs: [String]
    ) {
        self.status = status
        self.stopID = stopID
        self.packID = packID
        self.distanceMeters = distanceMeters
        self.requiresUnlock = requiresUnlock
        self.activeStopIDs = activeStopIDs
    }
}

/// Offline audio cache abstraction allowing optional pre-recorded studio packs with zero-cost TTS fallback.
public protocol LioAudioGuideCacheProtocol: Sendable {
    func cachedAudioURL(forStopID stopID: String, language: LioLanguage) -> URL?
    func hasCachedAudio(forStopID stopID: String, language: LioLanguage) -> Bool
    func evictAllCachedAudio() throws
}

/// Sandboxed local file cache under a dedicated directory; stores only regular audio files and blocks symlink escapes.
public struct LioAudioGuideLocalCache: LioAudioGuideCacheProtocol, Sendable {
    public let directoryURL: URL

    private static let safeStopIDRegex = try! NSRegularExpression(pattern: #"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"#)

    public init(directoryURL: URL) {
        self.directoryURL = directoryURL
    }

    public static func defaultDirectoryURL() -> URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("LioAudioGuidePacks", isDirectory: true)
    }

    /// Strict ASCII allowlist (`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`, no `..`) preventing path traversal.
    public func fileURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard !stopID.isEmpty,
              !stopID.contains(".."),
              Self.safeStopIDRegex.firstMatch(
                in: stopID,
                range: NSRange(stopID.startIndex..., in: stopID)
              ) != nil else {
            return nil
        }
        return directoryURL.appendingPathComponent("\(stopID).\(language.wireCode).m4a", isDirectory: false)
    }

    public func cachedAudioURL(forStopID stopID: String, language: LioLanguage) -> URL? {
        guard let url = fileURL(forStopID: stopID, language: language) else { return nil }
        let fm = FileManager.default
        guard let attrs = try? fm.attributesOfItem(atPath: url.path),
              let fileType = attrs[.type] as? FileAttributeType,
              fileType == .typeRegular else {
            return nil
        }
        if let values = try? url.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey]) {
            guard values.isSymbolicLink != true, values.isRegularFile == true else {
                return nil
            }
        }
        let canonicalRoot = directoryURL.resolvingSymlinksInPath().standardizedFileURL.path
        let canonicalPrefix = canonicalRoot.hasSuffix("/") ? canonicalRoot : canonicalRoot + "/"
        let canonicalTarget = url.resolvingSymlinksInPath().standardizedFileURL.path
        guard canonicalTarget.hasPrefix(canonicalPrefix) else {
            return nil
        }
        return url
    }

    public func hasCachedAudio(forStopID stopID: String, language: LioLanguage) -> Bool {
        cachedAudioURL(forStopID: stopID, language: language) != nil
    }

    public func evictAllCachedAudio() throws {
        guard FileManager.default.fileExists(atPath: directoryURL.path) else { return }
        try FileManager.default.removeItem(at: directoryURL)
    }
}

/// Hardened ADR-0018 & Apple 3.1.1 compliance helpers (Unicode NFKC / Cf / Trad-to-Simp / percent-decoding / userinfo defense).
public enum LioAudioGuideCompliance {
    public static let verifiedOfficialHosts: Set<String> = [
        // Wave 1 (Beijing, Shanghai, Xi'an)
        "ticket.dpm.org.cn",
        "bookingticket.dpm.org.cn",
        "intl.dpm.org.cn",
        "www.chnmuseum.cn",
        "www.bjgyol.com.cn",
        "www.summerpalace-china.com",
        "reservation.shanghaimuseum.net",
        "www.shanghaimuseum.net",
        "www.shanghaimuseum.cn",
        "www.bmy.com.cn",
        "www.sxhm.com",
        "english.beijing.gov.cn",
        "www.mutianyugreatwall.com",
        "english.shanghai.gov.cn",
        "www.yugarden.com.cn",
        "www.meet-in-shanghai.net",
        "en.xa.gov.cn",
        // Wave 2 (Chengdu, Guangzhou, Hangzhou, Suzhou)
        "www.panda.org.cn",
        "www.wuhouci.net.cn",
        "www.gochengdu.cn",
        "www.lw.gov.cn",
        "www.gzcjc.com.cn",
        "www.gz.gov.cn",
        "westlake.hangzhou.gov.cn",
        "www.hzzx.gov.cn",
        "www.ehangzhou.gov.cn",
        "ylj.suzhou.gov.cn",
        "www.szmuseum.com",
        // Wave 3 (Chongqing, Guilin, Hong Kong, Macau)
        "www.cq.gov.cn",
        "www.3gmuseum.cn",
        "www.liriver.com.cn",
        "www.ysylh.cn",
        "www.thepeak.com.hk",
        "www.starferry.com.hk",
        "www.gohk.gov.hk",
        "www.wh.mo",
        "www.macaotourism.gov.mo",
        // Wave 4 (Nanjing, Zhangjiajie, Lijiang, Harbin)
        "zschina.nanjing.gov.cn",
        "www.njiemuseum.com",
        "www.zhangjiajieuggp.org.cn",
        "www.zjjtms.com",
        "www.ljgc517.com",
        "www.lijiang.gov.cn",
        "wlt.hlj.gov.cn",
        "www.hrbicesnow.com",
        // Wave D-1 & D-2 (Shenzhen, Xiamen, Wuhan, Qingdao, Sanya)
        "www.sz.gov.cn",
        "whc.unesco.org",
        "www.hubei.gov.cn",
        "www.qingdao.gov.cn",
        "www.visitsanya.com",
    ]

    public static let verifiedOfficialSourceHosts: Set<String> = verifiedOfficialHosts.union([
        // UNESCO & Academic
        "whc.unesco.org",
        "ich.unesco.org",
        "www.nature.com",
        // Wave 1 additional S1 hosts
        "www.dpm.org.cn",
        "en.chnmuseum.cn",
        "www.beijing.gov.cn",
        "whlyj.beijing.gov.cn",
        "whlyj.sh.gov.cn",
        "wlj.xa.gov.cn",
        "qjxq.xa.gov.cn",
        // Wave 2 additional S1 hosts
        "www.cdjinli.com",
        "cdjinli.com",
        "wlt.sc.gov.cn",
        "www.sctyzx.gov.cn",
        "wglj.gz.gov.cn",
        "ghzyj.gz.gov.cn",
        "swj.gz.gov.cn",
        "www.gdmuseum.org.cn",
        "www.gzdjy.org",
        "www.haizhu.gov.cn",
        "www.lingyinsi.org",
        "www.hzsc.com.cn",
        "www.hzarchives.org.cn",
        "ywhz.hangzhou.com.cn",
        "wglj.suzhou.gov.cn",
        "www.suzhou.gov.cn",
        "english.suzhou.gov.cn",
        "www.gusu.gov.cn",
        // Wave 3 additional S1/S2 official hosts
        "admin.cq.gov.cn",
        "wap.cq.gov.cn",
        "dfz.cq.gov.cn",
        "whlyw.cq.gov.cn",
        "www.cqyz.gov.cn",
        "zfcxjw.cq.gov.cn",
        "www.cqartmuseum.cn",
        "www.cqdlt.cn",
        "www.ichongqing.info",
        "www.capitaland.com",
        "www.ljjq.com",
        "www.glljsh.com",
        "www.guilin.gov.cn",
        "wglj.guilin.gov.cn",
        "www.forestry.gov.cn",
        "www.gxzx.gov.cn",
        "www.gxrd.gov.cn",
        "www.amo.gov.hk",
        "www.lcsd.gov.hk",
        "www.avenueofstars.com.hk",
        "www.centralmarket.hk",
        "www.k11musea.com",
        "www.peninsula.com",
        "www.taikwun.hk",
        "www.culturalheritage.mo",
        "www.macaumuseum.gov.mo",
        "www.taipavillagemacau.com",
        "antoniomacau.com",
        "lordstow.com",
        // Wave 4 additional S1/S2 official hosts
        "english.nanjing.gov.cn",
        "jw.nanjing.gov.cn",
        "shuiwu.nanjing.gov.cn",
        "wlj.nanjing.gov.cn",
        "www.nanjing.gov.cn",
        "www.njlyw.cn",
        "www.enghunan.gov.cn",
        "www.hunan.gov.cn",
        "www.zjj.gov.cn",
        "travel.cnr.cn",
        "www.lijiang.cn",
        "www.yn.gov.cn",
        "ice.hrbicesnow.com",
        "www.harbin.gov.cn",
        "www.hlj.gov.cn",
        "www.news.cn",
        // Wave D-1 & D-2 additional S1/S2 official hosts
        "www.shenzhenmuseum.com",
        "www.xm.gov.cn",
        "www.hbww.org.cn",
        "www.tsingtaomuseum.com",
        "www.syluhuitou.com",
        "park.ylwpark.com",
        "www.wuzhizhou.com",
        "www.nanshan.com",
    ])

    public static let mandatoryOfficialOnlyTourIDs: Set<String> = [
        "tour_bj_forbidden_city",
        "tour_bj_national_museum",
        "tour_xa_terracotta_warriors",
        "tour_cd_panda_base",
        "tour_cd_wuhou_jinli",
        "tour_gz_chen_clan_hall",
        "tour_hz_lingyin_feilaifeng",
        "tour_su_humble_administrator",
        "tour_su_pingjiang_suzhou_museum",
    ]

    private static let internalEngineeringCodeRegex = try! NSRegularExpression(
        pattern: #"(?:ADR-\d+|B11[0-9](?:-?[A-Z])?|\bKB\d+(?:-W\d)?\b|PR\s*#\d+|\bS[123]\b(?![0-9])|合规红线|医疗红线|\(G2C\)|\bCodex\b|主库|本卡|置信度|置\s*null|待复核)"#,
        options: [.caseInsensitive]
    )

    public static func containsInternalEngineeringCode(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        return internalEngineeringCodeRegex.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil
    }

    public static let forbiddenSteeringTerms: [String] = [
        "go2china.space/checkout",
        "go2china.space/audio",
        "buy on web",
        "cheaper on web",
        "save on web",
        "web discount",
        "0% apple",
        "avoid apple",
        "bypass iap",
        "external payment",
        "网页购买",
        "官网购买更便宜",
        "官网直充",
        "免苹果税",
        "绕过苹果",
    ]

    public static let forbiddenOTADomains: [String] = [
        "klook.com",
        "trip.com",
        "ctrip.com",
        "viator.com",
        "getyourguide.com",
        "travelpayouts",
        "affiliate",
        "sub_id=",
        "utm_commission",
    ]

    public static let forbiddenTicketBundleTerms: [String] = [
        "代抢票",
        "代订门票",
        "门票代购",
        "黄牛",
        "门票套餐",
        "捆绑门票",
        "ticket bundle",
        "includes ticket",
        "ticket included",
        "guaranteed ticket",
        "skip-the-line ticket",
        "proxy booking",
    ]

    private static let maxDecodeRounds = 8
    private static let percentEscapeRegex = try! NSRegularExpression(pattern: #"%[0-9A-Fa-f]{2}"#)
    private static let separatorFoldRegex = try! NSRegularExpression(pattern: #"[\s\-_–—‑−/+.]+"#)
    private static let compactStripRegex = try! NSRegularExpression(pattern: #"[\s\-_–—‑−]+"#)
    private static let affirmativeTicketZHRegex = try! NSRegularExpression(pattern: #"(?<![不无非未])(?<![不无非未]包)含.{0,6}(?:门|联)票"#)

    private static let tradToSimpMap: [Character: Character] = [
        "購": "购", "買": "买", "訂": "订", "搶": "抢", "門": "门", "綁": "绑", "網": "网", "頁": "页",
        "蘋": "苹", "稅": "税", "繞": "绕", "過": "过", "黃": "黄", "聯": "联", "無": "无", "賣": "卖",
        "區": "区", "園": "园", "館": "馆", "宮": "宫", "場": "场", "預": "预", "約": "约", "覽": "览",
        "證": "证", "請": "请", "進": "进", "為": "为", "與": "与", "來": "来", "從": "从", "後": "后",
        "內": "内", "觀": "观", "書": "书", "畫": "画", "廳": "厅", "專": "专", "會": "会", "長": "长",
        "開": "开", "關": "关", "體": "体", "實": "实", "鐵": "铁", "務": "务", "經": "经", "線": "线",
        "價": "价", "優": "优", "惠": "惠", "陝": "陕", "歷": "历", "歴": "历", "東": "东", "廣": "广",
        "広": "广", "國": "国", "華": "华", "萬": "万", "壽": "寿", "臺": "台", "藝": "艺", "術": "术",
        "號": "号",
    ]

    private static func asciiNormalizedForms(_ raw: String) -> (base: String, folded: String, compact: String) {
        let bytes = Array(raw.utf8)
        var baseBytes: [UInt8] = []
        var foldedBytes: [UInt8] = []
        var compactBytes: [UInt8] = []
        baseBytes.reserveCapacity(bytes.count)
        foldedBytes.reserveCapacity(bytes.count)
        compactBytes.reserveCapacity(bytes.count)
        var lastWasFoldSep = true

        for rawByte in bytes {
            var b = rawByte
            if b >= 0x41 && b <= 0x5A { // 'A'...'Z' -> lowercase
                b += 32
            } else if b == 0x60 { // '`' -> '\''
                b = 0x27
            }
            baseBytes.append(b)

            let isCompactStrip = (b == 0x20 || b == 0x09 || b == 0x0A || b == 0x0D || b == 0x0B || b == 0x0C || b == 0x2D || b == 0x5F)
            let isFoldSep = isCompactStrip || b == 0x2F || b == 0x2B || b == 0x2E // '/', '+', '.'
            if isFoldSep {
                if !lastWasFoldSep {
                    foldedBytes.append(0x20)
                    lastWasFoldSep = true
                }
            } else {
                foldedBytes.append(b)
                lastWasFoldSep = false
            }
            if !isCompactStrip {
                compactBytes.append(b)
            }
        }
        while foldedBytes.last == 0x20 {
            foldedBytes.removeLast()
        }
        return (
            String(decoding: baseBytes, as: UTF8.self),
            String(decoding: foldedBytes, as: UTF8.self),
            String(decoding: compactBytes, as: UTF8.self)
        )
    }

    private static func stripCfAndCanonicalize(_ raw: String) -> String {
        let hasFormat = raw.unicodeScalars.contains { $0.properties.generalCategory == .format }
        let baseStr = hasFormat
            ? String(String.UnicodeScalarView(raw.unicodeScalars.filter { $0.properties.generalCategory != .format }))
            : raw
        let nfkc = baseStr.precomposedStringWithCompatibilityMapping
        var mappedStr = String()
        mappedStr.reserveCapacity(nfkc.count)
        var needsDiacriticStrip = false
        for ch in nfkc {
            if let mapped = tradToSimpMap[ch] {
                mappedStr.append(mapped)
            } else if ch == "\u{2018}" || ch == "\u{2019}" || ch == "\u{02BC}" || ch == "\u{FF07}" || ch == "`" {
                mappedStr.append("'")
            } else {
                mappedStr.append(ch)
                if !needsDiacriticStrip {
                    for s in ch.unicodeScalars {
                        if (s.value >= 0x00C0 && s.value < 0x2E80) || s.properties.generalCategory == .nonspacingMark {
                            needsDiacriticStrip = true
                            break
                        }
                    }
                }
            }
        }
        guard needsDiacriticStrip else { return mappedStr }
        let decomposed = mappedStr.decomposedStringWithCompatibilityMapping
        let withoutMn = decomposed.unicodeScalars.filter { $0.properties.generalCategory != .nonspacingMark }
        return String(String.UnicodeScalarView(withoutMn)).precomposedStringWithCompatibilityMapping
    }

    private static func hexNibble(_ byte: UInt8) -> UInt8? {
        switch byte {
        case 0x30...0x39: byte - 0x30
        case 0x41...0x46: byte - 0x41 + 10
        case 0x61...0x66: byte - 0x61 + 10
        default: nil
        }
    }

    /// Byte-level `unquote_plus` matching Python semantics: decodes only valid `%XX` sequences and preserves literal `%` (e.g. `100%`).
    private static func unquotePlusOnce(_ raw: String) -> String {
        let bytes = Array(raw.utf8)
        var out: [UInt8] = []
        out.reserveCapacity(bytes.count)
        var idx = 0
        while idx < bytes.count {
            let b = bytes[idx]
            if b == 0x2B { // '+'
                out.append(0x20)
                idx += 1
            } else if b == 0x25, idx + 2 < bytes.count,
                      let hi = hexNibble(bytes[idx + 1]),
                      let lo = hexNibble(bytes[idx + 2]) {
                out.append((hi << 4) | lo)
                idx += 3
            } else {
                out.append(b)
                idx += 1
            }
        }
        return String(decoding: out, as: UTF8.self)
    }

    private static func decodeToFixedPoint(_ raw: String) -> String? {
        guard raw.contains("%") || raw.contains("+") else { return raw }
        var current = raw
        for _ in 0..<maxDecodeRounds {
            let decoded = unquotePlusOnce(current)
            if decoded == current {
                break
            }
            current = decoded
        }
        if percentEscapeRegex.firstMatch(in: current, range: NSRange(current.startIndex..., in: current)) != nil {
            return nil
        }
        return current
    }

    private static func normalizedForms(_ raw: String) -> (base: String, folded: String, compact: String)? {
        // Fast path for pure ASCII strings (covers English prose & URLs with zero CFString NFKC/NFKD overhead).
        if raw.utf8.allSatisfy({ $0 < 0x80 }) {
            guard let decoded = decodeToFixedPoint(raw) else { return nil }
            if decoded.utf8.allSatisfy({ $0 < 0x80 }) {
                return asciiNormalizedForms(decoded)
            }
            let canonical = stripCfAndCanonicalize(decoded)
            let base = canonical.lowercased()
            let fullRange = NSRange(base.startIndex..., in: base)
            let folded = separatorFoldRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: " ")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let compact = compactStripRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: "")
            return (base, folded, compact)
        }
        let firstPass = stripCfAndCanonicalize(raw)
        guard let decoded = decodeToFixedPoint(firstPass) else { return nil }
        let canonical = (decoded == firstPass) ? firstPass : stripCfAndCanonicalize(decoded)
        if canonical.utf8.allSatisfy({ $0 < 0x80 }) {
            return asciiNormalizedForms(canonical)
        }
        let base = canonical.lowercased()
        let fullRange = NSRange(base.startIndex..., in: base)
        let folded = separatorFoldRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: " ")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let compact = compactStripRegex.stringByReplacingMatches(in: base, range: fullRange, withTemplate: "")
        return (base, folded, compact)
    }

    private static func matchesSteering(in forms: (base: String, folded: String, compact: String)) -> Bool {
        for pattern in normalizedSteeringPatterns {
            if (!pattern.folded.isEmpty && forms.folded.contains(pattern.folded))
                || (!pattern.compact.isEmpty && forms.compact.contains(pattern.compact)) {
                return true
            }
        }
        return false
    }

    private static func matchesTicketOrOTA(in forms: (base: String, folded: String, compact: String)) -> Bool {
        for pattern in normalizedTicketOTAPatterns {
            if (!pattern.folded.isEmpty && forms.folded.contains(pattern.folded))
                || (!pattern.compact.isEmpty && forms.compact.contains(pattern.compact)) {
                return true
            }
        }
        if forms.base.contains("票") {
            let baseRange = NSRange(forms.base.startIndex..., in: forms.base)
            if affirmativeTicketZHRegex.firstMatch(in: forms.base, range: baseRange) != nil {
                return true
            }
            let compactRange = NSRange(forms.compact.startIndex..., in: forms.compact)
            if affirmativeTicketZHRegex.firstMatch(in: forms.compact, range: compactRange) != nil {
                return true
            }
        }
        return false
    }

    private static func containsAnyForbiddenTerm(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        guard let forms = normalizedForms(text) else { return true }
        return matchesTicketOrOTA(in: forms) || matchesSteering(in: forms)
    }

    private static let normalizedSteeringPatterns: [(folded: String, compact: String)] = forbiddenSteeringTerms.compactMap { term in
        guard let forms = normalizedForms(term) else { return nil }
        return (forms.folded, forms.compact)
    }

    private static let normalizedTicketOTAPatterns: [(folded: String, compact: String)] = (forbiddenOTADomains + forbiddenTicketBundleTerms).compactMap { term in
        guard let forms = normalizedForms(term) else { return nil }
        return (forms.folded, forms.compact)
    }

    public static func containsForbiddenSteering(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        guard let forms = normalizedForms(text) else {
            return true // fail-closed on malformed or excessively nested percent encoding
        }
        return matchesSteering(in: forms)
    }

    public static func containsForbiddenTicketOrOTA(_ text: String) -> Bool {
        guard !text.isEmpty else { return false }
        guard let forms = normalizedForms(text) else {
            return true // fail-closed on malformed or excessively nested percent encoding
        }
        return matchesTicketOrOTA(in: forms)
    }

    public static func isOfficialTicketURLCompliant(_ url: URL) -> Bool {
        let raw = url.absoluteString
        guard !raw.isEmpty,
              !raw.contains("\\"),
              !raw.unicodeScalars.contains(where: { $0.properties.generalCategory == .format }),
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https",
              components.user == nil,
              components.password == nil,
              components.port == nil,
              let host = components.host?.lowercased(),
              !host.isEmpty,
              host.allSatisfy(\.isASCII),
              verifiedOfficialHosts.contains(host) else {
            return false
        }
        // Reject `@` inside authority even if encoded or malformed.
        if let afterScheme = raw.components(separatedBy: "://").dropFirst().first {
            let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
            if authority.contains("@") || authority.lowercased() != host {
                return false
            }
        }
        guard !containsForbiddenTicketOrOTA(raw), !containsForbiddenSteering(raw) else {
            return false
        }
        return true
    }

    public static func isPackCompliant(_ pack: LioAudioGuidePack) -> Bool {
        guard pack.officialOnly,
              !pack.partnerLinks,
              !pack.includesTicket,
              isOfficialTicketURLCompliant(pack.officialTicketURL),
              !pack.stops.isEmpty,
              pack.stops.contains(where: \.isPreview) else {
            return false
        }
        let packBundles: [LioAudioGuideCopy] = [
            pack.title,
            pack.subtitle,
            pack.venueName,
            pack.officialChannelName,
            pack.officialBookingNote,
        ]
        for bundle in packBundles {
            for value in Set(bundle.allValues) {
                if containsAnyForbiddenTerm(value) {
                    return false
                }
            }
        }
        for stop in pack.stops {
            guard stop.anchor.isValid, stop.order >= 1, stop.durationSeconds > 0 else {
                return false
            }
            for bundle in [stop.title, stop.summary, stop.script] {
                for value in Set(bundle.allValues) {
                    if containsAnyForbiddenTerm(value) {
                        return false
                    }
                }
            }
            if let cue = stop.walkingCue {
                for value in Set(cue.allValues) {
                    if containsAnyForbiddenTerm(value) {
                        return false
                    }
                }
            }
            for optionalBundle in [stop.insiderStory, stop.familyKidHook, stop.photoSpotTip].compactMap({ $0 }) {
                for value in Set(optionalBundle.allValues) {
                    if containsAnyForbiddenTerm(value) || containsInternalEngineeringCode(value) {
                        return false
                    }
                }
            }
            for optionalText in [stop.insiderStoryEN, stop.familyKidHookEN, stop.photoSpotTipEN].compactMap({ $0 }) {
                if containsAnyForbiddenTerm(optionalText) || containsInternalEngineeringCode(optionalText) {
                    return false
                }
            }
            for srcURL in stop.officialSources {
                if !isOfficialSourceURLCompliant(srcURL) {
                    return false
                }
            }
        }
        return true
    }

    public static func isOfficialSourceURLCompliant(_ url: URL) -> Bool {
        let raw = url.absoluteString
        guard !raw.isEmpty,
              !raw.contains("\\"),
              !raw.unicodeScalars.contains(where: { $0.properties.generalCategory == .format }),
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https",
              components.user == nil,
              components.password == nil,
              components.port == nil,
              let host = components.host?.lowercased(),
              !host.isEmpty,
              host.allSatisfy(\.isASCII),
              verifiedOfficialSourceHosts.contains(host) else {
            return false
        }
        if let afterScheme = raw.components(separatedBy: "://").dropFirst().first {
            let authority = afterScheme.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first ?? ""
            if authority.contains("@") || authority.lowercased() != host {
                return false
            }
        }
        guard !containsForbiddenTicketOrOTA(raw), !containsForbiddenSteering(raw) else {
            return false
        }
        return true
    }

    public static func isTourPackCompliant(_ tour: LioAudioGuideTourPack) -> Bool {
        guard !tour.partnerLinks,
              !tour.ticketIncluded,
              !tour.waypoints.isEmpty,
              tour.waypointCount == tour.waypoints.count,
              let portalURL = URL(string: tour.officialPortalURL),
              isOfficialTicketURLCompliant(portalURL),
              !tour.officialSources.isEmpty else {
            return false
        }
        if mandatoryOfficialOnlyTourIDs.contains(tour.id) && !tour.officialOnlyVenue {
            return false
        }
        for rawSource in tour.officialSources {
            guard let url = URL(string: rawSource), isOfficialSourceURLCompliant(url) else {
                return false
            }
        }
        let tourTexts = [
            tour.titleEN,
            tour.titleZH,
            tour.subtitleEN,
            tour.subtitleZH,
            tour.ticketNoticeEN,
            tour.ticketNoticeZH,
            tour.startPointEN,
            tour.startPointZH,
            tour.endPointEN,
            tour.endPointZH,
        ]
        for text in tourTexts {
            guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                  !containsAnyForbiddenTerm(text),
                  !containsInternalEngineeringCode(text) else {
                return false
            }
        }
        if let localizedTours = tour.localizedContent {
            for (_, locTour) in localizedTours {
                let locFields = [
                    locTour.title,
                    locTour.subtitle,
                    locTour.ticketNotice,
                    locTour.startPoint,
                    locTour.endPoint,
                    locTour.commercialDisclosure,
                ]
                for field in locFields {
                    guard !field.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                          !containsAnyForbiddenTerm(field),
                          !containsInternalEngineeringCode(field) else {
                        return false
                    }
                }
            }
        }
        let sortedOrders = tour.waypoints.map(\.order).sorted()
        guard sortedOrders == Array(1...tour.waypoints.count) else {
            return false
        }
        if tour.officialOnlyVenue {
            guard tour.waypoints.contains(where: \.officialOnly) else {
                return false
            }
        }
        for wp in tour.waypoints {
            guard !wp.partnerLinks,
                  !wp.ticketIncluded,
                  wp.evidenceType == "official_fact",
                  wp.estimatedListenSeconds > 0,
                  wp.triggerRadiusMeters >= 20,
                  wp.triggerRadiusMeters <= 500,
                  !wp.officialSources.isEmpty else {
                return false
            }
            if let coord = wp.coordinates {
                guard coord.isVerifiedCC0WGS84 else { return false }
            }
            for rawSource in wp.officialSources {
                guard let url = URL(string: rawSource), isOfficialSourceURLCompliant(url) else {
                    return false
                }
            }
            let wpTexts = [
                wp.titleEN, wp.titleZH, wp.summaryEN, wp.summaryZH,
                wp.walkingCueEN, wp.walkingCueZH, wp.scriptEN, wp.scriptZH,
                wp.insiderFactOrStoryEN, wp.familyKidHookEN, wp.photoSpotTipEN,
            ]
            for text in wpTexts {
                guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                      !containsAnyForbiddenTerm(text),
                      !containsInternalEngineeringCode(text) else {
                    return false
                }
            }
            if let localizedWPs = wp.localizedContent {
                for (_, locWP) in localizedWPs {
                    let locFields = [
                        locWP.title,
                        locWP.summary,
                        locWP.walkingCue,
                        locWP.script,
                        locWP.insiderFactOrStory,
                        locWP.familyKidHook,
                        locWP.photoSpotTip,
                    ]
                    for field in locFields {
                        guard !field.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                              !containsAnyForbiddenTerm(field),
                              !containsInternalEngineeringCode(field) else {
                            return false
                        }
                    }
                }
            }
        }
        return true
    }
}

// MARK: - #KB33 Curated Museum-Grade Deep Tour Bundle Models (Loaded from JSON Resource)

public struct LioAudioGuideTourCoordinate: Codable, Equatable, Hashable, Sendable {
    private static let wikidataSourceRegex = try! NSRegularExpression(pattern: #"^wikidata:Q\d+$"#)

    public let lat: Double
    public let lng: Double
    public let crs: String
    public let license: String
    public let source: String

    public init(lat: Double, lng: Double, crs: String, license: String, source: String) {
        self.lat = lat
        self.lng = lng
        self.crs = crs
        self.license = license
        self.source = source
    }

    public var isVerifiedCC0WGS84: Bool {
        lat.isFinite
            && lng.isFinite
            && (18.0...54.0).contains(lat)
            && (73.0...136.0).contains(lng)
            && crs == "WGS-84"
            && license == "CC0-1.0"
            && Self.wikidataSourceRegex.firstMatch(in: source, range: NSRange(source.startIndex..., in: source)) != nil
    }

    /// Locally projected GCJ-02 anchor inside Mainland China for deterministic on-device geofencing.
    public var gcj02Anchor: LioAudioGuideCoordinate {
        let projected = LioMainlandCoordinates.wgs84ToGcj02(latitude: lat, longitude: lng)
        return LioAudioGuideCoordinate(latitude: projected.latitude, longitude: projected.longitude, system: .gcj02)
    }
}

public struct LioAudioGuideTourCompliance: Codable, Equatable, Hashable, Sendable {
    public let adr0018Compliant: Bool
    public let partnerLinks: Bool
    public let ticketIncluded: Bool
    public let medicalClaims: Bool
    public let coordinatePolicy: String
    public let commercialDisclosureEN: String
    public let commercialDisclosureZH: String

    enum CodingKeys: String, CodingKey {
        case adr0018Compliant = "adr_0018_compliant"
        case partnerLinks = "partner_links"
        case ticketIncluded = "ticket_included"
        case medicalClaims = "medical_claims"
        case coordinatePolicy = "coordinate_policy"
        case commercialDisclosureEN = "commercial_disclosure_en"
        case commercialDisclosureZH = "commercial_disclosure_zh"
    }
}

public struct LioAudioGuideTourLocalizedTour: Codable, Equatable, Hashable, Sendable {
    public let title: String
    public let subtitle: String
    public let ticketNotice: String
    public let startPoint: String
    public let endPoint: String
    public let commercialDisclosure: String

    enum CodingKeys: String, CodingKey {
        case title
        case subtitle
        case ticketNotice = "ticket_notice"
        case startPoint = "start_point"
        case endPoint = "end_point"
        case commercialDisclosure = "commercial_disclosure"
    }
}

public struct LioAudioGuideTourLocalizedWaypoint: Codable, Equatable, Hashable, Sendable {
    public let title: String
    public let summary: String
    public let walkingCue: String
    public let script: String
    public let insiderFactOrStory: String
    public let familyKidHook: String
    public let photoSpotTip: String

    enum CodingKeys: String, CodingKey {
        case title
        case summary
        case walkingCue = "walking_cue"
        case script
        case insiderFactOrStory = "insider_fact_or_story"
        case familyKidHook = "family_kid_hook"
        case photoSpotTip = "photo_spot_tip"
    }
}

public struct LioAudioGuideTourWaypoint: Identifiable, Codable, Equatable, Hashable, Sendable {
    public let id: String
    public let entryID: String
    public let order: Int
    public let placeID: String?
    public let fallbackPlaceID: String?
    public let titleEN: String
    public let titleZH: String
    public let summaryEN: String
    public let summaryZH: String
    public let coordinates: LioAudioGuideTourCoordinate?
    public let triggerRadiusMeters: Int
    public let estimatedListenSeconds: Int
    public let walkingCueEN: String
    public let walkingCueZH: String
    public let scriptEN: String
    public let scriptZH: String
    public let insiderFactOrStoryEN: String
    public let familyKidHookEN: String
    public let photoSpotTipEN: String
    public let officialSources: [String]
    public let evidenceType: String
    public let sourceTier: String
    public let officialOnly: Bool
    public let partnerLinks: Bool
    public let ticketIncluded: Bool
    public let localizedContent: [String: LioAudioGuideTourLocalizedWaypoint]?

    enum CodingKeys: String, CodingKey {
        case id = "waypoint_id"
        case entryID = "entry_id"
        case order
        case placeID = "place_id"
        case fallbackPlaceID = "fallback_place_id"
        case titleEN = "title_en"
        case titleZH = "title_zh"
        case summaryEN = "summary_en"
        case summaryZH = "summary_zh"
        case coordinates
        case triggerRadiusMeters = "trigger_radius_m"
        case estimatedListenSeconds = "estimated_listen_sec"
        case walkingCueEN = "walking_cue_en"
        case walkingCueZH = "walking_cue_zh"
        case scriptEN = "script_en"
        case scriptZH = "script_zh"
        case insiderFactOrStoryEN = "insider_fact_or_story_en"
        case familyKidHookEN = "family_kid_hook_en"
        case photoSpotTipEN = "photo_spot_tip_en"
        case officialSources = "official_sources"
        case evidenceType = "evidence_type"
        case sourceTier = "source_tier"
        case officialOnly = "official_only"
        case partnerLinks = "partner_links"
        case ticketIncluded = "ticket_included"
        case localizedContent = "localized_content"
    }

    public var isPreview: Bool { order == 1 }
    public var geofenceEnabled: Bool { coordinates != nil }

    public var supportedScriptLanguages: Set<LioLanguage> {
        var langs: Set<LioLanguage> = [.english, .chinese]
        if let localizedContent {
            for lang in LioLanguage.allCases where lang != .english && lang != .chinese {
                if let entry = localizedContent[lang.wireCode],
                   !entry.script.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    langs.insert(lang)
                }
            }
        }
        return langs
    }

    public var hasFullEightLanguageLocalization: Bool {
        supportedScriptLanguages.count == LioLanguage.allCases.count
    }

    public func toAudioGuideStop(tourID: String, fallbackAnchor: LioAudioGuideCoordinate) -> LioAudioGuideStop {
        let resolvedAnchor = coordinates?.gcj02Anchor ?? fallbackAnchor
        let provenance = coordinates.map { "\($0.crs) · \($0.license) · \($0.source)" }
        let supportedLangs = supportedScriptLanguages
        let policy: LioAudioGuideNarrationLanguagePolicy = hasFullEightLanguageLocalization
            ? .allEightLanguages
            : .bilingualMasterEnZh

        func localizedCopy(en: String, zh: String, _ keyPath: KeyPath<LioAudioGuideTourLocalizedWaypoint, String>) -> LioAudioGuideCopy {
            LioAudioGuideCopy(
                en: en,
                zh: zh,
                fr: localizedContent?["fr"]?[keyPath: keyPath] ?? en,
                ja: localizedContent?["ja"]?[keyPath: keyPath] ?? en,
                ru: localizedContent?["ru"]?[keyPath: keyPath] ?? en,
                es: localizedContent?["es"]?[keyPath: keyPath] ?? en,
                ko: localizedContent?["ko"]?[keyPath: keyPath] ?? en,
                de: localizedContent?["de"]?[keyPath: keyPath] ?? en
            )
        }

        let insiderCopy = localizedCopy(en: insiderFactOrStoryEN, zh: insiderFactOrStoryEN, \.insiderFactOrStory)
        let familyCopy = localizedCopy(en: familyKidHookEN, zh: familyKidHookEN, \.familyKidHook)
        let photoCopy = localizedCopy(en: photoSpotTipEN, zh: photoSpotTipEN, \.photoSpotTip)

        return LioAudioGuideStop(
            id: id,
            packID: tourID,
            placeID: placeID ?? fallbackPlaceID ?? id,
            order: order,
            isPreview: isPreview,
            geofenceEnabled: geofenceEnabled,
            anchor: resolvedAnchor,
            triggerRadiusMeters: Double(triggerRadiusMeters),
            exitHysteresisMeters: 35.0,
            durationSeconds: estimatedListenSeconds,
            title: localizedCopy(en: titleEN, zh: titleZH, \.title),
            summary: localizedCopy(en: summaryEN, zh: summaryZH, \.summary),
            script: localizedCopy(en: scriptEN, zh: scriptZH, \.script),
            narrationLanguagePolicy: policy,
            supportedScriptLanguages: supportedLangs,
            walkingCue: localizedCopy(en: walkingCueEN, zh: walkingCueZH, \.walkingCue),
            insiderStory: insiderCopy,
            familyKidHook: familyCopy,
            photoSpotTip: photoCopy,
            insiderStoryEN: insiderFactOrStoryEN,
            familyKidHookEN: familyKidHookEN,
            photoSpotTipEN: photoSpotTipEN,
            officialSources: officialSources.compactMap(URL.init(string:)),
            coordinateProvenance: provenance
        )
    }
}

public struct LioAudioGuideTourPack: Identifiable, Codable, Equatable, Hashable, Sendable {
    public let id: String
    public let city: LioAudioGuideCity
    public let titleEN: String
    public let titleZH: String
    public let subtitleEN: String
    public let subtitleZH: String
    public let primaryPlaceID: String?
    public let officialOnlyVenue: Bool
    public let partnerLinks: Bool
    public let ticketIncluded: Bool
    public let ticketNoticeEN: String
    public let ticketNoticeZH: String
    public let recommendedDurationMinutes: Int
    public let walkingDistanceKm: Double
    public let mobilityMode: LioAudioGuideTourMobilityMode
    public let difficulty: LioAudioGuideTourDifficulty
    public let waypointCount: Int
    public let totalAudioSeconds: Int
    public let startPointEN: String
    public let startPointZH: String
    public let endPointEN: String
    public let endPointZH: String
    public let officialPortalURL: String
    public let officialSources: [String]
    public let waypoints: [LioAudioGuideTourWaypoint]
    public let localizedContent: [String: LioAudioGuideTourLocalizedTour]?

    enum CodingKeys: String, CodingKey {
        case id = "tour_id"
        case city
        case titleEN = "title_en"
        case titleZH = "title_zh"
        case subtitleEN = "subtitle_en"
        case subtitleZH = "subtitle_zh"
        case primaryPlaceID = "primary_place_id"
        case officialOnlyVenue = "official_only_venue"
        case partnerLinks = "partner_links"
        case ticketIncluded = "ticket_included"
        case ticketNoticeEN = "ticket_notice_en"
        case ticketNoticeZH = "ticket_notice_zh"
        case recommendedDurationMinutes = "recommended_duration_min"
        case walkingDistanceKm = "walking_distance_km"
        case mobilityMode = "mobility_mode"
        case difficulty
        case waypointCount = "waypoint_count"
        case totalAudioSeconds = "total_audio_sec"
        case startPointEN = "start_point_en"
        case startPointZH = "start_point_zh"
        case endPointEN = "end_point_en"
        case endPointZH = "end_point_zh"
        case officialPortalURL = "official_portal_url"
        case officialSources = "official_sources"
        case waypoints
        case localizedContent = "localized_content"
    }

    public var verifiedCoordinateCount: Int {
        waypoints.filter { $0.coordinates != nil }.count
    }

    public var hasFullEightLanguageLocalization: Bool {
        guard let localizedContent,
              localizedContent.count >= 6 else {
            return false
        }
        return !waypoints.isEmpty && waypoints.allSatisfy(\.hasFullEightLanguageLocalization)
    }

    /// Bridges this curated deep tour into a standard `LioAudioGuidePack` for the playback & geofence engine.
    public func toAudioGuidePack() -> LioAudioGuidePack? {
        guard let portalURL = URL(string: officialPortalURL) else { return nil }
        let fallbackAnchor = waypoints.compactMap(\.coordinates).first?.gcj02Anchor
            ?? LioAudioGuideCoordinate(latitude: 39.917839, longitude: 116.397027, system: .gcj02)
        let bridgedStops = waypoints
            .sorted { $0.order < $1.order }
            .map { $0.toAudioGuideStop(tourID: id, fallbackAnchor: fallbackAnchor) }
        guard !bridgedStops.isEmpty else { return nil }

        func localizedTourCopy(en: String, zh: String, _ keyPath: KeyPath<LioAudioGuideTourLocalizedTour, String>) -> LioAudioGuideCopy {
            LioAudioGuideCopy(
                en: en,
                zh: zh,
                fr: localizedContent?["fr"]?[keyPath: keyPath] ?? en,
                ja: localizedContent?["ja"]?[keyPath: keyPath] ?? en,
                ru: localizedContent?["ru"]?[keyPath: keyPath] ?? en,
                es: localizedContent?["es"]?[keyPath: keyPath] ?? en,
                ko: localizedContent?["ko"]?[keyPath: keyPath] ?? en,
                de: localizedContent?["de"]?[keyPath: keyPath] ?? en
            )
        }

        let channelLabel = LioAudioGuideCopy(
            en: "Official Venue & Municipal Guide",
            zh: "官方场馆与文旅渠道",
            fr: "Portail officiel du site",
            ja: "公式施設・観光窓口",
            ru: "Официальный портал объекта",
            es: "Portal oficial del recinto",
            ko: "공식 시설·관광 포털",
            de: "Offizielles Besuchsportal"
        )
        let titleCopy = localizedTourCopy(en: titleEN, zh: titleZH, \.title)
        return LioAudioGuidePack(
            id: id,
            bookingRuleID: id,
            placeID: primaryPlaceID ?? id,
            city: city,
            title: titleCopy,
            subtitle: localizedTourCopy(en: subtitleEN, zh: subtitleZH, \.subtitle),
            venueName: titleCopy,
            officialOnly: true,
            partnerLinks: false,
            includesTicket: false,
            officialTicketURL: portalURL,
            officialChannelName: channelLabel,
            officialBookingNote: localizedTourCopy(en: ticketNoticeEN, zh: ticketNoticeZH, \.ticketNotice),
            stops: bridgedStops,
            kind: .deepTour,
            isOfficialOnlyVenue: officialOnlyVenue,
            mobilityMode: mobilityMode,
            difficulty: difficulty,
            recommendedDurationMinutes: recommendedDurationMinutes,
            walkingDistanceKm: walkingDistanceKm,
            verifiedCoordinateCount: verifiedCoordinateCount,
            officialSources: officialSources.compactMap(URL.init(string:))
        )
    }
}

public struct LioAudioGuideTourCityBundle: Codable, Equatable, Hashable, Sendable {
    public let city: LioAudioGuideCity
    public let cityEN: String
    public let cityZH: String
    public let packID: String
    public let checkedOn: String
    public let expiresOn: String
    public let compliance: LioAudioGuideTourCompliance
    public let tours: [LioAudioGuideTourPack]

    enum CodingKeys: String, CodingKey {
        case city
        case cityEN = "city_en"
        case cityZH = "city_zh"
        case packID = "pack_id"
        case checkedOn = "checked_on"
        case expiresOn = "expires_on"
        case compliance
        case tours
    }
}

public struct LioAudioGuideTourCatalog: Codable, Equatable, Hashable, Sendable {
    public let version: String
    public let schemaVersion: String
    public let corpusSHA256: String
    public let i18nSHA256: String?
    public let checkedOn: String
    public let expiresOn: String
    public let cities: [LioAudioGuideTourCityBundle]

    enum CodingKeys: String, CodingKey {
        case version
        case schemaVersion = "schema_version"
        case corpusSHA256 = "corpus_sha256"
        case i18nSHA256 = "i18n_sha256"
        case checkedOn = "checked_on"
        case expiresOn = "expires_on"
        case cities
    }

    public var allTours: [LioAudioGuideTourPack] {
        cities.flatMap(\.tours)
    }
}

public extension LioAudioGuideCopy {
    /// Builds an 8-language copy value backed by bilingual (`en` + `zh`) curated master content.
    static func bilingualMaster(en: String, zh: String) -> LioAudioGuideCopy {
        LioAudioGuideCopy(en: en, zh: zh, fr: en, ja: en, ru: en, es: en, ko: en, de: en)
    }
}
