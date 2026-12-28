import Foundation

/// Cities offered for taxi place search. The relay searches within the traveler's explicitly confirmed city
/// (D01: never auto-guessed from a 120 km nearest-center radius, which misclassified nearby cities such as Suzhou as Shanghai).
enum LioTaxiCity: String, CaseIterable, Codable, Identifiable, Sendable {
    case beijing, shanghai, chengdu, guangzhou, shenzhen, xian, hangzhou, chongqing

    var id: Self { self }

    var nameZH: String {
        switch self {
        case .beijing: "北京"
        case .shanghai: "上海"
        case .chengdu: "成都"
        case .guangzhou: "广州"
        case .shenzhen: "深圳"
        case .xian: "西安"
        case .hangzhou: "杭州"
        case .chongqing: "重庆"
        }
    }

    var nameEN: String {
        switch self {
        case .beijing: "Beijing"
        case .shanghai: "Shanghai"
        case .chengdu: "Chengdu"
        case .guangzhou: "Guangzhou"
        case .shenzhen: "Shenzhen"
        case .xian: "Xi'an"
        case .hangzhou: "Hangzhou"
        case .chongqing: "Chongqing"
        }
    }

    /// A well-known place used as the search field hint.
    var exampleZH: String {
        switch self {
        case .beijing: "天安门"
        case .shanghai: "外滩"
        case .chengdu: "宽窄巷子"
        case .guangzhou: "广州塔"
        case .shenzhen: "世界之窗"
        case .xian: "钟楼"
        case .hangzhou: "西湖"
        case .chongqing: "解放碑"
        }
    }

    func name(in language: LioLanguage) -> String {
        language == .chinese ? nameZH : nameEN
    }

    /// Approximate downtown reference point used ONLY for tight proximity-bias checks AFTER the traveler
    /// has explicitly confirmed this city (never to guess a city from coordinates).
    internal var biasReferenceCentre: (latitude: Double, longitude: Double) {
        switch self {
        case .beijing: (39.9042, 116.4074)
        case .shanghai: (31.2304, 121.4737)
        case .chengdu: (30.5728, 104.0668)
        case .guangzhou: (23.1291, 113.2644)
        case .shenzhen: (22.5431, 114.0579)
        case .xian: (34.3416, 108.9398)
        case .hangzhou: (30.2741, 120.1551)
        case .chongqing: (29.5630, 106.5516)
        }
    }

    /// Distance in kilometres from this city's reference point; used only for tight bias validation
    /// once the city is already explicitly chosen.
    internal func biasDistanceKilometres(to point: LioTaxiPlace.Coordinate) -> Double {
        let centre = biasReferenceCentre
        let radians = Double.pi / 180
        let lat1 = centre.latitude * radians, lat2 = point.latitude * radians
        let dLat = lat2 - lat1, dLng = (point.longitude - centre.longitude) * radians
        let a = sin(dLat / 2) * sin(dLat / 2) + cos(lat1) * cos(lat2) * sin(dLng / 2) * sin(dLng / 2)
        return 6_371 * 2 * atan2(a.squareRoot(), (1 - a).squareRoot())
    }
}

/// Explicit city confirmation rules for Taxi place search (D01).
/// Never auto-guesses one of the 8 cities from GPS coordinates; requires either an explicit city
/// name in the address/share text (matching a supported city) or an explicit picker selection.
enum LioTaxiCityConfirmation {
    /// Returns a supported `LioTaxiCity` ONLY when `pickupAddress` explicitly states that administrative city
    /// (e.g. "上海市黄浦区..." -> `.shanghai`, while "苏州市姑苏区..." or nil returns `nil`).
    static func confirmedFromAddress(_ pickupAddress: String?) -> LioTaxiCity? {
        guard let key = LioNearbyCityParser.confirmedCityKey(city: nil, address: pickupAddress) else {
            return nil
        }
        return LioTaxiCity(rawValue: key)
    }

    /// Resolves whether a search can proceed: requires an explicitly confirmed city.
    static func resolvedCity(explicitSelection: LioTaxiCity?, sharedCity: LioTaxiCity?) -> LioTaxiCity? {
        sharedCity ?? explicitSelection
    }

    static func chooseCityLabel(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Choose a city",
            zh: "请选择城市",
            fr: "Choisir une ville",
            ja: "都市を選択",
            ru: "Выберите город",
            es: "Elegir una ciudad",
            ko: "도시 선택",
            de: "Stadt wählen"
        )
    }

    static func confirmCityPrompt(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Please choose and confirm the city before searching for a place.",
            zh: "请先选择并确认要搜索的城市，再进行地点搜索。",
            fr: "Veuillez choisir et confirmer la ville avant de rechercher un lieu.",
            ja: "場所を検索する前に、対象都市を選択して確定してください。",
            ru: "Сначала выберите и подтвердите город, прежде чем искать место.",
            es: "Elige y confirma primero la ciudad antes de buscar un lugar.",
            ko: "장소를 검색하기 전에 먼저 도시를 선택해 확인해 주세요.",
            de: "Bitte wähle und bestätige zuerst die Stadt, bevor du nach einem Ort suchst."
        )
    }

    static func unsupportedDetectedCityNotice(detectedCity: String, _ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Current pickup appears to be in \(detectedCity), which isn’t in the quick city list. Confirm the search city explicitly before searching.",
            zh: "当前起点位于\(detectedCity)，不在快捷搜索城市列表中。请手动确认搜索城市，避免误搜其他城市。",
            fr: "Votre point de départ semble être à \(detectedCity), hors de la liste rapide. Confirmez explicitement la ville avant de rechercher.",
            ja: "現在の乗車地は「\(detectedCity)」のため自動選択しません。誤検索を防ぐため、検索する都市を明示的に選択してください。",
            ru: "Текущая точка посадки, похоже, в городе \(detectedCity) — его нет в быстром списке. Выберите город для поиска вручную.",
            es: "Tu punto de recogida parece estar en \(detectedCity), fuera de la lista rápida. Confirma la ciudad manualmente antes de buscar.",
            ko: "현재 출발지가 ‘\(detectedCity)’로 확인되어 자동 선택하지 않습니다. 잘못된 도시 검색을 막기 위해 검색할 도시를 직접 선택해 주세요.",
            de: "Dein aktueller Abholort liegt offenbar in \(detectedCity) und steht nicht in der Schnellauswahl. Bitte bestätige die Suchstadt manuell."
        )
    }
}

struct LioTaxiSearchQuery: Equatable, Sendable {
    static let maximumLength = 80

    let text: String
    let city: LioTaxiCity
    let near: LioTaxiPlace.Coordinate?
    /// English screens ask the relay for optional English names and addresses (TAXI.1 `locale`, approved by
    /// JT in #1459 and live in Hong Kong since #1450's build 55 readiness receipt).
    let english: Bool

    init(text: String, city: LioTaxiCity, near: LioTaxiPlace.Coordinate?, english: Bool = false) {
        self.text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        self.city = city
        self.near = near
        self.english = english
    }
}

/// Explicit notices for the place picker: what was searched, where, and what to try next.
enum LioTaxiSearchNotice {
    static func noMatches(for query: LioTaxiSearchQuery, language: LioLanguage) -> String {
        let city = query.city, typed = query.text
        return language.pick(
            en: "No places found for “\(typed)” in \(city.nameEN). Check the city, try the Chinese name (for example “\(city.exampleZH)”), or add a street.",
            zh: "在\(city.nameZH)没有找到“\(typed)”。请确认城市，或换个叫法（例如“\(city.exampleZH)”），也可以加上路名。",
            fr: "Aucun lieu trouvé pour « \(typed) » à \(city.nameEN). Vérifiez la ville, essayez le nom chinois (par ex. « \(city.exampleZH) ») ou ajoutez une rue.",
            ja: "\(city.nameEN)で「\(typed)」は見つかりませんでした。都市を確認するか、中国語名（例：「\(city.exampleZH)」）や通り名を加えてお試しください。",
            ru: "В городе \(city.nameEN) ничего не найдено по запросу «\(typed)». Проверьте город, попробуйте китайское название (например, «\(city.exampleZH)») или добавьте улицу.",
            es: "No se encontraron lugares para «\(typed)» en \(city.nameEN). Comprueba la ciudad, prueba con el nombre en chino (por ejemplo «\(city.exampleZH)») o añade una calle.",
            ko: "\(city.nameEN)에서 ‘\(typed)’을(를) 찾지 못했습니다. 도시를 확인하거나 중국어 이름(예: ‘\(city.exampleZH)’) 또는 도로명을 추가해 보세요.",
            de: "Keine Orte für „\(typed)“ in \(city.nameEN) gefunden. Prüfe die Stadt, probiere den chinesischen Namen (z. B. „\(city.exampleZH)“) oder ergänze eine Straße."
        )
    }

    static func failure(_ error: Error, language: LioLanguage) -> String {
        if let error = error as? URLError,
           [.notConnectedToInternet, .networkConnectionLost, .dataNotAllowed].contains(error.code) {
            return language.pick(
                en: "You’re offline. Check your connection and search again.",
                zh: "网络暂不可用，请检查连接后再搜索。",
                fr: "Vous êtes hors ligne. Vérifiez votre connexion puis réessayez.",
                ja: "オフラインです。接続を確認してもう一度検索してください。",
                ru: "Вы не в сети. Проверьте подключение и повторите поиск.",
                es: "Estás sin conexión. Comprueba tu red y vuelve a buscar.",
                ko: "오프라인 상태입니다. 연결을 확인한 뒤 다시 검색하세요.",
                de: "Du bist offline. Prüfe deine Verbindung und suche erneut."
            )
        }
        switch error as? LioTaxiFailure {
        case .notEnabled:
            return language.pick(
                en: "Place search isn’t available for this account yet.",
                zh: "此账号暂未开通地点搜索。",
                fr: "La recherche de lieux n’est pas encore disponible pour ce compte.",
                ja: "このアカウントでは場所検索をまだ利用できません。",
                ru: "Поиск мест пока недоступен для этого аккаунта.",
                es: "La búsqueda de lugares aún no está disponible para esta cuenta.",
                ko: "이 계정에서는 아직 장소 검색을 이용할 수 없습니다.",
                de: "Die Ortssuche ist für dieses Konto noch nicht verfügbar."
            )
        case .quotaExceeded:
            return language.pick(
                en: "Place search has reached its limit for now. Try again later.",
                zh: "地点搜索次数已达上限，请稍后再试。",
                fr: "La recherche de lieux a atteint sa limite pour le moment. Réessayez plus tard.",
                ja: "場所検索の上限に達しました。しばらくしてからお試しください。",
                ru: "Достигнут лимит поиска мест. Попробуйте позже.",
                es: "La búsqueda de lugares ha alcanzado su límite por ahora. Inténtalo más tarde.",
                ko: "장소 검색 한도에 도달했습니다. 잠시 후 다시 시도하세요.",
                de: "Das Limit für die Ortssuche wurde vorerst erreicht. Bitte später erneut versuchen."
            )
        case .rateLimited:
            return language.pick(
                en: "Too many searches right now. Wait a moment, then search again.",
                zh: "搜索太频繁，请稍等片刻再搜索。",
                fr: "Trop de recherches en ce moment. Patientez un instant puis réessayez.",
                ja: "検索が集中しています。少し待ってからもう一度検索してください。",
                ru: "Слишком много поисков подряд. Подождите немного и повторите.",
                es: "Demasiadas búsquedas ahora mismo. Espera un momento y vuelve a buscar.",
                ko: "검색이 너무 자주 요청되었습니다. 잠시 후 다시 검색하세요.",
                de: "Gerade zu viele Suchanfragen. Kurz warten und erneut suchen."
            )
        case .outOfService:
            return language.pick(
                en: "Place search covers mainland China only. Choose a mainland city.",
                zh: "地点搜索只支持中国大陆城市，请换一个城市。",
                fr: "La recherche de lieux couvre uniquement la Chine continentale. Choisissez une ville de Chine continentale.",
                ja: "場所検索は中国本土のみ対応しています。中国本土の都市を選んでください。",
                ru: "Поиск мест работает только в материковом Китае. Выберите город материкового Китая.",
                es: "La búsqueda de lugares solo cubre China continental. Elige una ciudad de China continental.",
                ko: "장소 검색은 중국 본토만 지원합니다. 중국 본토 도시를 선택하세요.",
                de: "Die Ortssuche gilt nur für Festlandchina. Wähle eine Stadt in Festlandchina."
            )
        case .signInRequired:
            return language.pick(
                en: "Sign in again, then search.",
                zh: "请重新登录后再搜索。",
                fr: "Reconnectez-vous puis lancez la recherche.",
                ja: "再ログインしてから検索してください。",
                ru: "Войдите снова и повторите поиск.",
                es: "Vuelve a iniciar sesión y busca de nuevo.",
                ko: "다시 로그인한 뒤 검색하세요.",
                de: "Melde dich erneut an und suche dann noch einmal."
            )
        case .timedOut:
            return language.pick(
                en: "Search took too long. Try again.",
                zh: "搜索超时，请重试。",
                fr: "La recherche a pris trop de temps. Réessayez.",
                ja: "検索がタイムアウトしました。もう一度お試しください。",
                ru: "Поиск занял слишком много времени. Попробуйте ещё раз.",
                es: "La búsqueda tardó demasiado. Inténtalo de nuevo.",
                ko: "검색 시간이 초과되었습니다. 다시 시도하세요.",
                de: "Die Suche hat zu lange gedauert. Bitte erneut versuchen."
            )
        case .queryTooLong:
            return language.pick(
                en: "Use a shorter name.",
                zh: "请输入更短的地点名称。",
                fr: "Utilisez un nom plus court.",
                ja: "もう少し短い名称を入力してください。",
                ru: "Введите более короткое название.",
                es: "Usa un nombre más corto.",
                ko: "더 짧은 이름을 입력하세요.",
                de: "Verwende einen kürzeren Namen."
            )
        default:
            return language.pick(
                en: "Search isn’t available right now. Try again.",
                zh: "搜索暂不可用，请重试。",
                fr: "La recherche est indisponible pour le moment. Réessayez.",
                ja: "現在検索を利用できません。もう一度お試しください。",
                ru: "Поиск сейчас недоступен. Попробуйте ещё раз.",
                es: "La búsqueda no está disponible ahora. Inténtalo de nuevo.",
                ko: "지금은 검색을 이용할 수 없습니다. 다시 시도하세요.",
                de: "Die Suche ist gerade nicht verfügbar. Bitte erneut versuchen."
            )
        }
    }
}
