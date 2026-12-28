import Foundation

/// 大交通 (#3592): light-glass 3-tab shell (`Metro` | `Flight` | `Train`), removing the old `Compare` view.
/// `Flight` and `Train` lead with city-to-city search & booking, placing flight/train number lookup underneath.
/// `Airports & Stations` lives as on-demand linked entries rather than occupying a top tab.
enum LioBigTransportTab: String, CaseIterable, Identifiable, Sendable {
    case metro, flight, train

    var id: String { rawValue }

    func name(_ language: LioLanguage) -> String {
        switch self {
        case .metro:
            LioTripLocaleCopy.pick(
                language, en: "Metro", zh: "地铁", fr: "Métro", ja: "地下鉄", ru: "Метро", es: "Metro", ko: "지하철", de: "U-Bahn"
            )
        case .flight:
            LioTripLocaleCopy.pick(
                language, en: "Flight", zh: "航班", fr: "Vol", ja: "フライト", ru: "Рейс", es: "Vuelo", ko: "항공", de: "Flug"
            )
        case .train:
            LioTripLocaleCopy.pick(
                language, en: "Train", zh: "火车", fr: "Train", ja: "列車", ru: "Поезд", es: "Tren", ko: "기차", de: "Zug"
            )
        }
    }

    /// Resolves initial tab from deep-link parameters while keeping legacy `compare` / `lookup` / `hubs` valid.
    static func resolveInitial(
        tab: String?,
        flight: String?,
        train: String?,
        from: String,
        to: String
    ) -> (tab: LioBigTransportTab, opensLegacyHubs: Bool) {
        let normalized = tab?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
        if let exact = LioBigTransportTab(rawValue: normalized) {
            return (exact, false)
        }
        switch normalized {
        case "rail":
            return (.train, false)
        case "lookup":
            return (train != nil && flight == nil ? .train : .flight, false)
        case "hubs":
            return (train != nil && flight == nil ? .train : .flight, true)
        case "compare":
            return (flight != nil && train == nil ? .flight : .train, false)
        default:
            break
        }
        if flight != nil { return (.flight, false) }
        if train != nil { return (.train, false) }
        let hasFrom = !from.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let hasTo = !to.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        if hasFrom && hasTo { return (.train, false) }
        return (.metro, false)
    }
}

/// Resolves default metro and hub cities from route parameters or Toolkit/trip defaults.
enum LioBigTransportCityResolver {
    static func resolveMetroCity(from: String, preferred: String? = nil) -> LioMetroCity {
        for candidate in [preferred, from] {
            if let match = matchMetroCity(candidate) {
                return match
            }
        }
        return LioMetroCity.named("beijing") ?? LioMetroCity.allCases[0]
    }

    static func resolveHubCityID(from: String, to: String, preferred: String? = nil, in pack: LioHubPack) -> String {
        for candidate in [preferred, from, to] {
            guard let text = candidate?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { continue }
            let lowered = text.lowercased()
            if pack.cities.contains(lowered) { return lowered }
            if let city = LioTransportCity.resolve(text), pack.cities.contains(city.id) { return city.id }
            if let metro = matchMetroCity(text), pack.cities.contains(metro.id) { return metro.id }
        }
        return pack.cities.first ?? "beijing"
    }

    static func matchMetroCity(_ raw: String?) -> LioMetroCity? {
        guard let text = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { return nil }
        let lowered = text.lowercased()
        if let direct = LioMetroCity.named(lowered) { return direct }
        if let transport = LioTransportCity.resolve(text), let mapped = LioMetroCity.named(transport.id) {
            return mapped
        }
        return LioMetroCity.allCases.first { city in
            city.nameZH == text || city.nameEN.lowercased() == lowered
        }
    }
}

/// 8-language copy catalog scoped to Transport (#3592).
enum LioBigTransportCopy {
    static func pageTitle(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Transport", zh: "大交通", fr: "Transport", ja: "移動・交通", ru: "Транспорт", es: "Transporte", ko: "교통", de: "Verkehr")
    }

    static func sectionLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Section", zh: "分区", fr: "Section", ja: "セクション", ru: "Раздел", es: "Sección", ko: "섹션", de: "Bereich")
    }

    static func routeHeading(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(l, en: "Search flights", zh: "搜航线与机票", fr: "Rechercher un vol", ja: "航空路線・予約を探す", ru: "Поиск авиарейсов", es: "Buscar vuelos", ko: "항공편 노선 검색", de: "Flüge suchen")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Search trains", zh: "搜车次与火车票", fr: "Rechercher un train", ja: "列車・きっぷを探す", ru: "Поиск поездов", es: "Buscar trenes", ko: "열차 노선 검색", de: "Züge suchen")
        case .bus:
            LioTripLocaleCopy.pick(l, en: "Intercity bus", zh: "城际大巴", fr: "Bus interurbain", ja: "長距離バス", ru: "Междугородний автобус", es: "Autobús interurbano", ko: "시외버스", de: "Fernbus")
        }
    }

    static func routeSubtitle(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(
                l,
                en: "Compare routes and open booking with your cities and date.",
                zh: "选出发、到达和日期，查看航线参考与预订入口。",
                fr: "Comparez les liaisons et ouvrez la réservation avec vos villes et votre date.",
                ja: "出発地・到着地・日付から航空路線と予約ページを開けます。",
                ru: "Выберите города и дату для просмотра рейсов и перехода к бронированию.",
                es: "Elige origen, destino y fecha para ver vuelos y enlaces de reserva.",
                ko: "출발지·도착지·날짜를 선택해 노선 참고와 예약 링크를 확인하세요.",
                de: "Vergleiche Strecken und öffne die Buchung direkt mit deinen Städten und deinem Datum."
            )
        case .rail:
            LioTripLocaleCopy.pick(
                l,
                en: "High-speed and intercity trains with 12306 and Trip.com booking.",
                zh: "高铁与普通列车参考，支持跳转 12306 和 Trip.com 订票。",
                fr: "Trains à grande vitesse et interurbains avec réservation sur 12306 et Trip.com.",
                ja: "高速鉄道・在来線の目安と 12306 / Trip.com の予約ページ。",
                ru: "Скоростные и междугородние поезда с переходом на 12306 и Trip.com.",
                es: "Trenes de alta velocidad e interurbanos con reserva en 12306 y Trip.com.",
                ko: "고속열차 및 일반열차 참고와 12306 / Trip.com 예약 링크.",
                de: "Hochgeschwindigkeits- und Fernzüge mit Buchung über 12306 und Trip.com."
            )
        case .bus:
            mode.availabilityNote(l)
        }
    }

    static func searchCTA(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(l, en: "Find flights & booking", zh: "查航线与预订", fr: "Voir vols et réservation", ja: "航空便と予約を表示", ru: "Найти рейсы и билеты", es: "Ver vuelos y reservas", ko: "항공편 및 예약 보기", de: "Flüge & Buchung finden")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Find trains & booking", zh: "查车次与预订", fr: "Voir trains et réservation", ja: "列車と予約を表示", ru: "Найти поезда и билеты", es: "Ver trenes y reservas", ko: "열차 및 예약 보기", de: "Züge & Buchung finden")
        case .bus:
            LioTripLocaleCopy.pick(l, en: "Show bus guide", zh: "查看乘车指引", fr: "Voir le guide bus", ja: "バス案内を見る", ru: "Открыть памятку", es: "Ver guía de bus", ko: "버스 안내 보기", de: "Bus-Hinweise ansehen")
        }
    }

    static func searching(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(l, en: "Searching flights…", zh: "正在查找航线…", fr: "Recherche de vols…", ja: "航空便を検索中…", ru: "Поиск рейсов…", es: "Buscando vuelos…", ko: "항공편 검색 중…", de: "Flüge werden gesucht…")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Searching trains…", zh: "正在查找车次…", fr: "Recherche de trains…", ja: "列車を検索中…", ru: "Поиск поездов…", es: "Buscando trenes…", ko: "열차 검색 중…", de: "Züge werden gesucht…")
        case .bus:
            LioTripLocaleCopy.pick(l, en: "Loading…", zh: "正在加载…", fr: "Chargement…", ja: "読み込み中…", ru: "Загрузка…", es: "Cargando…", ko: "불러오는 중…", de: "Wird geladen…")
        }
    }

    static func fromLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "From", zh: "出发", fr: "Départ", ja: "出発", ru: "Откуда", es: "Origen", ko: "출발", de: "Von")
    }

    static func toLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "To", zh: "到达", fr: "Arrivée", ja: "到着", ru: "Куда", es: "Destino", ko: "도착", de: "Nach")
    }

    static func fromPlaceholder(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "City, e.g. Shanghai", zh: "城市，例如上海", fr: "Ville, ex. Shanghai", ja: "都市（例：上海）", ru: "Город, напр. Шанхай", es: "Ciudad, ej. Shanghái", ko: "도시, 예: 상하이", de: "Stadt, z. B. Shanghai")
    }

    static func toPlaceholder(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "City, e.g. Beijing", zh: "城市，例如北京", fr: "Ville, ex. Pékin", ja: "都市（例：北京）", ru: "Город, напр. Пекин", es: "Ciudad, ej. Pekín", ko: "도시, 예: 베이징", de: "Stadt, z. B. Peking")
    }

    static func swapCitiesLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Swap cities", zh: "交换出发和到达", fr: "Inverser les villes", ja: "出発地と到着地を入替", ru: "Поменять города местами", es: "Intercambiar ciudades", ko: "출발·도착 도시 바꾸기", de: "Städte tauschen")
    }

    static func dateLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Date", zh: "日期", fr: "Date", ja: "日付", ru: "Дата", es: "Fecha", ko: "날짜", de: "Datum")
    }

    static func sampleDataLabel(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Sample data for preview", zh: "预览示例数据", fr: "Données d’exemple", ja: "プレビュー用サンプル", ru: "Пример данных", es: "Datos de ejemplo", ko: "미리보기 예시 데이터", de: "Beispieldaten für die Vorschau")
    }

    static func noDirectServices(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "No direct services found for this day.", zh: "这一天没有找到直达班次。", fr: "Aucun trajet direct trouvé ce jour.", ja: "この日の直行便は見つかりませんでした。", ru: "Прямых рейсов на этот день не найдено.", es: "No hay servicios directos para este día.", ko: "해당 날짜에 직행 편이 없습니다.", de: "Keine Direktverbindungen für diesen Tag gefunden.")
    }

    static func guideOnlyText(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .rail:
            LioTripLocaleCopy.pick(
                l,
                en: "Check train times, seats and prices on 12306 or Trip.com, then book there with your passport.",
                zh: "在 12306 或 Trip.com 查车次、余票和票价，再用护照订票。",
                fr: "Consultez les horaires, places et tarifs sur 12306 ou Trip.com, puis réservez avec votre passeport.",
                ja: "12306 または Trip.com で時刻・空席・運賃を確認し、パスポートで予約してください。",
                ru: "Проверьте расписание, места и цены на 12306 или Trip.com, затем оформите билет по паспорту.",
                es: "Consulta horarios, plazas y precios en 12306 o Trip.com y reserva con tu pasaporte.",
                ko: "12306 또는 Trip.com에서 시간표·잔여석·요금을 확인하고 여권으로 예약하세요.",
                de: "Prüfe Zugzeiten, Sitzplätze und Preise auf 12306 oder Trip.com und buche dort mit deinem Reisepass."
            )
        case .flight:
            LioTripLocaleCopy.pick(
                l,
                en: "Compare flights and prices on Trip.com, then book there with your passport.",
                zh: "在 Trip.com 比较航班和票价，再用护照订票。",
                fr: "Comparez les vols et tarifs sur Trip.com, puis réservez avec votre passeport.",
                ja: "Trip.com で便と運賃を比較し、パスポートで予約してください。",
                ru: "Сравните рейсы и цены на Trip.com, затем забронируйте по паспорту.",
                es: "Compara vuelos y tarifas en Trip.com y reserva con tu pasaporte.",
                ko: "Trip.com에서 항공편과 운임을 비교하고 여권으로 예약하세요.",
                de: "Vergleiche Flüge und Preise auf Trip.com und buche dort mit deinem Reisepass."
            )
        case .bus:
            LioTripLocaleCopy.pick(
                l,
                en: "Bus times aren't online in English. Buy at the intercity bus station with your passport.",
                zh: "大巴班次没有英文线上渠道，请凭护照到城际客运站购票。",
                fr: "Les horaires de bus ne sont pas disponibles en anglais. Achetez votre billet à la gare routière avec votre passeport.",
                ja: "バスの時刻表は英語対応がありません。パスポートを持参しバスターミナルで購入してください。",
                ru: "Расписание автобусов недоступно на английском. Покупайте билет на автовокзале по паспорту.",
                es: "Los horarios de autobús no están en inglés. Compra el billete en la estación con tu pasaporte.",
                ko: "버스 시간표는 영문 온라인 채널이 없습니다. 여권을 지참해 터미널에서 구매하세요.",
                de: "Busfahrpläne sind online nicht auf Englisch verfügbar. Kaufe dein Ticket mit Reisepass direkt am Fernbusbahnhof."
            )
        }
    }

    static func modeUnavailableText(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            l,
            en: "This can't be checked right now. You can still look it up and book below.",
            zh: "暂时查不到，可以直接用下方链接查看和订票。",
            fr: "Indisponible pour le moment. Vous pouvez réserver via les liens ci-dessous.",
            ja: "現在確認できません。下のリンクから検索・予約できます。",
            ru: "Сейчас недоступно. Вы можете перейти к поиску и бронированию ниже.",
            es: "No disponible ahora mismo. Puedes consultar y reservar con los enlaces de abajo.",
            ko: "지금 확인할 수 없습니다. 아래 링크에서 확인하고 예약하세요.",
            de: "Derzeit nicht abrufbar. Du kannst die Verbindung trotzdem unten nachsehen und buchen."
        )
    }

    static func quickBookingHeading(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(l, en: "Flight booking shortcut", zh: "直达机票预订", fr: "Réservation rapide", ja: "航空券予約リンク", ru: "Быстрая бронь", es: "Acceso a reserva", ko: "항공권 바로가기", de: "Direkt zur Flugbuchung")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Train booking shortcut", zh: "直达火车票预订", fr: "Réservation rapide", ja: "列車予約リンク", ru: "Быстрая бронь", es: "Acceso a reserva", ko: "열차표 바로가기", de: "Direkt zur Zugbuchung")
        case .bus:
            LioTripLocaleCopy.pick(l, en: "Bus booking", zh: "大巴购票", fr: "Billets de bus", ja: "バス乗車券", ru: "Билеты на автобус", es: "Billetes de bus", ko: "버스 승차권", de: "Bustickets")
        }
    }

    static func bookingHeading(_ mode: LioTransportMode, _ l: LioLanguage) -> String {
        switch mode {
        case .flight:
            LioTripLocaleCopy.pick(l, en: "Book this flight route", zh: "前往预订机票", fr: "Réserver ce vol", ja: "この路線の航空券を予約", ru: "Бронирование авиабилетов", es: "Reservar este vuelo", ko: "이 항공 노선 예약", de: "Diese Flugstrecke buchen")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Book this train route", zh: "前往预订火车票", fr: "Réserver ce train", ja: "この路線の列車を予約", ru: "Бронирование ж/д билетов", es: "Reservar este tren", ko: "이 열차 노선 예약", de: "Diese Zugstrecke buchen")
        case .bus:
            LioTripLocaleCopy.pick(l, en: "Bus tickets", zh: "大巴购票", fr: "Billets de bus", ja: "バス乗車券", ru: "Билеты на автобус", es: "Billetes de bus", ko: "버스 승차권", de: "Bustickets")
        }
    }

    static func bookOnProvider(_ provider: String, _ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            l,
            en: "Book on \(provider)",
            zh: "去 \(provider) 订票",
            fr: "Réserver sur \(provider)",
            ja: "\(provider) で予約",
            ru: "Открыть \(provider)",
            es: "Reservar en \(provider)",
            ko: "\(provider)에서 예약",
            de: "Auf \(provider) buchen"
        )
    }

    static func airportsHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Airports", zh: "机场", fr: "Aéroports", ja: "空港", ru: "Аэропорты", es: "Aeropuertos", ko: "공항", de: "Flughäfen")
    }

    static func stationsHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Main stations", zh: "主要火车站", fr: "Gares principales", ja: "主な鉄道駅", ru: "Основные вокзалы", es: "Estaciones principales", ko: "주요 기차역", de: "Hauptbahnhöfe")
    }

    static func hubsHelper(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            l,
            en: "Show a driver the Chinese name, or take a taxi there.",
            zh: "可以把中文站名给司机看，或直接打车过去。",
            fr: "Montrez le nom chinois au chauffeur ou appelez un taxi.",
            ja: "中国語名を運転手に見せるか、そのまま配車できます。",
            ru: "Покажите китайское название водителю или вызовите такси.",
            es: "Muestra el nombre en chino al conductor o pide un taxi.",
            ko: "중국어 이름을 기사에게 보여주거나 택시로 이동하세요.",
            de: "Zeige dem Fahrer den chinesischen Namen oder nimm direkt ein Taxi dorthin."
        )
    }

    static func tipsHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Tips for foreign visitors", zh: "外国人购票要点", fr: "Conseils pratiques", ja: "旅行者向けポイント", ru: "Советы путешественникам", es: "Consejos para viajeros", ko: "외국인 여행객 팁", de: "Tipps für internationale Gäste")
    }

    static func flightStatusHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Flight status by number", zh: "按航班号查实时动态", fr: "Statut par numéro de vol", ja: "便名で運航状況を確認", ru: "Статус по номеру рейса", es: "Estado por número de vuelo", ko: "편명으로 운항 상태 확인", de: "Flugstatus nach Flugnummer")
    }

    static func flightStatusSubtitle(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Track terminal, gate, and schedule changes.", zh: "查看航站楼、登机口与计划/实际起降时间。", fr: "Terminal, porte et horaires en direct.", ja: "ターミナル・搭乗口・発着時刻を確認。", ru: "Терминал, выход и расписание.", es: "Terminal, puerta y cambios de horario.", ko: "터미널·탑승구·시간 변경을 확인하세요.", de: "Terminal, Gate und Zeitenänderungen prüfen.")
    }

    static func trainLookupHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Look up by train number", zh: "按车次号查信息", fr: "Chercher par numéro de train", ja: "列車番号で確認", ru: "Проверка по номеру поезда", es: "Buscar por número de tren", ko: "열차 번호로 확인", de: "Nach Zugnummer suchen")
    }

    static func trainLookupSubtitle(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Check your train number and continue on 12306.", zh: "校验车次号并复制，前往 12306 官方页查看。", fr: "Vérifiez le numéro puis ouvrez 12306.", ja: "列車番号を確認・コピーして 12306 へ移動。", ru: "Проверьте номер и перейдите на 12306.", es: "Comprueba el número y abre 12306.", ko: "열차 번호를 확인하고 복사해 12306으로 이동하세요.", de: "Zugnummer prüfen, kopieren und auf 12306 weitersehen.")
    }

    static func airportInfoButton(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Airport info", zh: "机场信息", fr: "Infos aéroport", ja: "空港情報", ru: "Об аэропорте", es: "Info del aeropuerto", ko: "공항 정보", de: "Flughafeninfos")
    }

    static func stationInfoButton(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Station info", zh: "车站信息", fr: "Infos gare", ja: "駅情報", ru: "О вокзале", es: "Info de la estación", ko: "기차역 정보", de: "Bahnhofsinfos")
    }

    static func airportsAndStationsTitle(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Airports & stations", zh: "机场与车站指南", fr: "Aéroports et gares", ja: "空港・鉄道駅ガイド", ru: "Аэропорты и вокзалы", es: "Aeropuertos y estaciones", ko: "공항 및 기차역 안내", de: "Flughäfen & Bahnhöfe")
    }

    static func hubCardTitle(kind: LioHubPlace.Kind?, _ l: LioLanguage) -> String {
        switch kind {
        case .airport:
            LioTripLocaleCopy.pick(l, en: "Airport guides & transfers", zh: "关联机场信息与进城指引", fr: "Aéroports et transferts", ja: "空港・市内アクセス", ru: "Аэропорты и трансфер", es: "Aeropuertos y traslados", ko: "공항 및 시내 이동 안내", de: "Flughafen-Infos & Transfer")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Railway station guides", zh: "关联火车站枢纽与指引", fr: "Gares et accès", ja: "鉄道駅・アクセス案内", ru: "Вокзалы и пересадки", es: "Estaciones y accesos", ko: "기차역 및 환승 안내", de: "Bahnhofs-Infos & Anfahrt")
        case nil:
            airportsAndStationsTitle(l)
        }
    }

    static func hubCardSubtitle(cityName: String, kind: LioHubPlace.Kind?, _ l: LioLanguage) -> String {
        switch kind {
        case .airport:
            LioTripLocaleCopy.pick(l, en: "Terminals, transit to \(cityName), and driver signs.", zh: "查看\(cityName)航站楼、进城路线与司机大字卡。", fr: "Terminaux, accès à \(cityName) et cartes chauffeur.", ja: "\(cityName)のターミナル・市内移動・運転手カード。", ru: "Терминалы, дорога до \(cityName) и карточки.", es: "Terminales, acceso a \(cityName) y tarjetas.", ko: "\(cityName) 터미널·이동 방법·기사 제시 카드.", de: "Terminals, Anfahrt nach \(cityName) und Fahrerkarten.")
        case .rail:
            LioTripLocaleCopy.pick(l, en: "Station exits, city connections, and driver signs.", zh: "查看\(cityName)车站交通、提示与司机大字卡。", fr: "Accès gare, métro à \(cityName) et cartes chauffeur.", ja: "\(cityName)の駅案内・アクセス・運転手カード。", ru: "Вокзалы \(cityName), транспорт и карточки.", es: "Accesos en \(cityName) y tarjetas.", ko: "\(cityName) 역 안내·연계 교통·기사 제시 카드.", de: "Ausgänge, Anschluss in \(cityName) und Fahrerkarten.")
        case nil:
            LioTripLocaleCopy.pick(l, en: "Airports, stations, transfers in \(cityName), and driver signs.", zh: "查看\(cityName)机场车站、进城交通与司机大字卡。", fr: "Aéroports, gares, accès à \(cityName) et cartes chauffeur.", ja: "\(cityName)の空港・駅・アクセス・運転手カード。", ru: "Аэропорты, вокзалы \(cityName) и карточки.", es: "Aeropuertos, estaciones en \(cityName) y tarjetas.", ko: "\(cityName) 공항·기차역·이동 안내 및 카드.", de: "Flughäfen, Bahnhöfe, Transfer in \(cityName) und Fahrerkarten.")
        }
    }

    static func metroSwitchCity(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Switch city", zh: "切换城市", fr: "Changer de ville", ja: "都市を切替", ru: "Выбрать город", es: "Cambiar ciudad", ko: "도시 변경", de: "Stadt wechseln")
    }

    static func metroFindStation(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Find a station", zh: "查找车站", fr: "Chercher une station", ja: "駅を探す", ru: "Найти станцию", es: "Buscar estación", ko: "역 찾기", de: "Station suchen")
    }

    static func metroFullScreen(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Full screen", zh: "全屏查看", fr: "Plein écran", ja: "全画面表示", ru: "На весь экран", es: "Pantalla completa", ko: "전체 화면", de: "Vollbild")
    }

    static func metroInterchanges(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Stations & nearby", zh: "站点与周边", fr: "Stations et environs", ja: "駅と周辺スポット", ru: "Станции и рядом", es: "Estaciones y cerca", ko: "주요 역 및 주변", de: "Stationen & Umgebung")
    }

    static func metroInterchangesHint(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            l,
            en: "Tap a station on the map or below for lines, nearby spots, and directions.",
            zh: "点选地图或下方换乘站，查看所属线路、站点周边和导航。",
            fr: "Touchez une station pour voir les lignes, les lieux proches et l’itinéraire.",
            ja: "地図や下の駅をタップすると、路線・周辺スポット・ナビを表示します。",
            ru: "Нажмите на станцию для просмотра линий, мест рядом и маршрута.",
            es: "Toca una estación para ver líneas, sitios cercanos y cómo llegar.",
            ko: "지도나 아래 역을 눌러 노선·주변 장소·길찾기를 확인하세요.",
            de: "Tippe auf eine Station auf der Karte oder unten für Linien, Orte in der Nähe und Route."
        )
    }

    static func metroGuideHeading(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "How to ride", zh: "地铁乘坐指引", fr: "Guide du métro", ja: "乗車ガイド", ru: "Как пользоваться метро", es: "Cómo viajar en metro", ko: "지하철 이용 안내", de: "So fährst du U-Bahn")
    }

    static func metroGuideItems(_ l: LioLanguage) -> [(symbol: String, title: String, detail: String)] {
        [
            (
                "qrcode",
                LioTripLocaleCopy.pick(l, en: "Tap or scan at the gate", zh: "刷码或刷卡进站", fr: "Bipper ou scanner au portique", ja: "改札でタッチ・QR利用", ru: "Проход по карте или QR", es: "Pasa con tarjeta o QR", ko: "카드·QR로 개찰구 통과", de: "Am Drehkreuz scannen oder auflegen"),
                LioTripLocaleCopy.pick(
                    l,
                    en: "Use the transit code in Alipay or the city operator app, or a supported contactless bank card.",
                    zh: "可使用支付宝乘车码、当地地铁 App，或支持拍卡的银行卡进站。",
                    fr: "Utilisez le code transport Alipay, l’app locale ou une carte sans contact compatible.",
                    ja: "Alipayの乗車コードや各都市公式アプリ、対応するタッチ決済カードが利用できます。",
                    ru: "Используйте транспортный код Alipay, приложение метро или поддерживаемую бесконтактную карту.",
                    es: "Usa el código de transporte de Alipay, la app local o una tarjeta sin contacto compatible.",
                    ko: "Alipay 교통 코드, 현지 지하철 앱 또는 지원되는 비접촉 카드로 이용할 수 있습니다.",
                    de: "Nutze den ÖPNV-Code in Alipay, die lokale U-Bahn-App oder eine unterstützte kontaktlose Bankkarte."
                )
            ),
            (
                "character.book.closed",
                LioTripLocaleCopy.pick(l, en: "Match Chinese & English names", zh: "对照中英文站名", fr: "Comparer chinois et anglais", ja: "中国語と英語の駅名を照合", ru: "Сверяйте китайские названия", es: "Compara nombres chino/inglés", ko: "중국어·영문 역명 대조", de: "Chinesische & englische Namen vergleichen"),
                LioTripLocaleCopy.pick(
                    l,
                    en: "Exit signs and announcements follow the Chinese name; tap any station above to keep it handy.",
                    zh: "站内导向和报站以中文站名为准，点选站点可查看换乘线路与高德导航。",
                    fr: "Les panneaux affichent le nom chinois ; touchez une station pour le garder sous la main.",
                    ja: "案内表示は中国語名が基準です。上の駅をタップして乗換や案内を確認できます。",
                    ru: "На указателях указано китайское название; нажмите на станцию выше для деталей.",
                    es: "La señalización sigue el nombre chino; toca una estación arriba para consultarlo.",
                    ko: "안내판은 중국어 역명 기준입니다. 위 역을 눌러 환승과 길찾기를 확인하세요.",
                    de: "Ausgangsschilder und Durchsagen folgen dem chinesischen Namen; tippe oben auf eine Station für Details."
                )
            ),
            (
                "bag",
                LioTripLocaleCopy.pick(l, en: "Quick bag security check", zh: "入站随身包安检", fr: "Contrôle rapide des sacs", ja: "手荷物検査あり", ru: "Досмотр сумок на входе", es: "Control rápido de bolsos", ko: "간단한 가방 보안 검색", de: "Kurze Taschenkontrolle"),
                LioTripLocaleCopy.pick(
                    l,
                    en: "Bags pass through an X-ray belt before the ticket gates. Allow a couple of extra minutes.",
                    zh: "进闸前行李需过安检仪，高峰时段请多预留几分钟。",
                    fr: "Les sacs passent aux rayons X avant les portiques ; prévoyez quelques minutes.",
                    ja: "改札前に手荷物検査があります。混雑時は数分の余裕を見てください。",
                    ru: "Сумки проходят сканер перед турникетами; заложите пару минут.",
                    es: "Los bolsos pasan por escáner antes de los tornos; deja unos minutos extra.",
                    ko: "개찰구 전에 가방 X-ray 검색이 있으니 몇 분 여유를 두세요.",
                    de: "Taschen laufen vor den Drehkreuzen durch einen Scanner. Plane ein paar Minuten extra ein."
                )
            ),
        ]
    }

    static func metroMapUnavailable(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Map unavailable", zh: "地图暂不可用", fr: "Plan indisponible", ja: "路線図を表示できません", ru: "Схема недоступна", es: "Mapa no disponible", ko: "노선도를 표시할 수 없습니다", de: "Netzplan nicht verfügbar")
    }

    static func metroMapUnavailableHint(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Use the operator's official map instead.", zh: "请改用运营方官方线路图。", fr: "Consultez le plan officiel de l’opérateur.", ja: "運営会社の公式路線図をご確認ください。", ru: "Используйте официальную схему оператора.", es: "Usa el mapa oficial del operador.", ko: "운영사 공식 노선도를 이용해 주세요.", de: "Nutze stattdessen den offiziellen Netzplan des Betreibers.")
    }

    static func close(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Close", zh: "关闭", fr: "Fermer", ja: "閉じる", ru: "Закрыть", es: "Cerrar", ko: "닫기", de: "Schließen")
    }

    static func citySearchPrompt(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "City or province", zh: "城市或省份", fr: "Ville ou province", ja: "都市・省名", ru: "Город или провинция", es: "Ciudad o provincia", ko: "도시 또는 성", de: "Stadt oder Provinz")
    }

    static func lookupUnavailable(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Flight lookup isn't available in this build yet.", zh: "这个版本暂时不能查航班。", fr: "La recherche de vol n’est pas disponible dans cette version.", ja: "このバージョンでは便名検索を利用できません。", ru: "Поиск рейса пока недоступен в этой сборке.", es: "La consulta de vuelos no está disponible en esta versión.", ko: "이 버전에서는 아직 항공편 조회를 이용할 수 없습니다.", de: "Die Flugsuche ist in dieser Version noch nicht verfügbar.")
    }

    static func lookingUp(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Looking up…", zh: "正在查找…", fr: "Recherche…", ja: "検索中…", ru: "Поиск…", es: "Buscando…", ko: "검색 중…", de: "Wird gesucht…")
    }

    static func flightLookupCTA(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Look up flight", zh: "查航班", fr: "Vérifier le vol", ja: "便を検索", ru: "Найти рейс", es: "Buscar vuelo", ko: "항공편 찾기", de: "Flug prüfen")
    }

    static func trainLookupCTA(_ l: LioLanguage) -> String {
        LioTripLocaleCopy.pick(l, en: "Check on 12306", zh: "去 12306 查车次", fr: "Vérifier sur 12306", ja: "12306 で確認", ru: "Проверить на 12306", es: "Consultar en 12306", ko: "12306에서 확인", de: "Auf 12306 prüfen")
    }
}

#if os(iOS)
import CJRunClient
import SwiftUI
import UIKit

// MARK: - Main 3-Tab Shell

struct LioBigTransportView: View {
    private struct HubsSheetTarget: Identifiable {
        let id = UUID()
        let cityID: String?
        let focusCode: String?
        let focusNameZH: String?
        let preferredKind: LioHubPlace.Kind?
    }

    let language: LioLanguage
    let service: LioTransportService
    let flight: String?
    let train: String?
    let defaultCity: String?

    @State private var tab: LioBigTransportTab
    @State private var metroCity: LioMetroCity
    @State private var fromText: String
    @State private var toText: String
    @State private var date: Date
    @State private var pack = LioHubPack.bundled()
    @State private var hubsSheet: HubsSheetTarget?
    @State private var legacyHubsPending: Bool

    /// `tab` accepts `metro`, `flight`, `train` (and legacy `compare`, `lookup`, `hubs`, `rail`);
    /// `flight` / `train` prefill the lower lookup boxes; `defaultCity` / `from` select the initial metro city.
    init(
        language: LioLanguage,
        service: LioTransportService,
        from: String = "",
        to: String = "",
        date: LioTripDay? = nil,
        tab: String? = nil,
        flight: String? = nil,
        train: String? = nil,
        defaultCity: String? = nil
    ) {
        self.language = language
        self.service = service
        self.flight = flight
        self.train = train
        self.defaultCity = defaultCity
        let resolved = LioBigTransportTab.resolveInitial(tab: tab, flight: flight, train: train, from: from, to: to)
        _tab = State(initialValue: resolved.tab)
        _legacyHubsPending = State(initialValue: resolved.opensLegacyHubs)
        _metroCity = State(initialValue: LioBigTransportCityResolver.resolveMetroCity(from: from, preferred: defaultCity))
        _fromText = State(initialValue: from)
        _toText = State(initialValue: to)
        _date = State(initialValue: date?.start() ?? Date())
    }

    private var hubsVisible: Bool {
        pack.isVisible(isDebug: LioTransportHubsBuild.isDebug, draftFlagOn: LioHubPack.draftFlagOn())
    }

    private var activeHubCityID: String {
        let primary = LioBigTransportCityResolver.resolveHubCityID(from: fromText, to: toText, preferred: defaultCity, in: pack)
        if !fromText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || !toText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || (defaultCity?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false) {
            return primary
        }
        return pack.cities.contains(metroCity.id) ? metroCity.id : primary
    }

    var body: some View {
        VStack(spacing: 0) {
            LioPicksGlassSegment(
                items: LioBigTransportTab.allCases,
                selection: $tab,
                title: { $0.name(language) },
                identifier: { "lio.bigtransport.tab." + $0.rawValue }
            )
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.xs)
            .padding(.bottom, LioTheme.Spacing.xs)
            .accessibilityElement(children: .contain)
            .accessibilityLabel(LioBigTransportCopy.sectionLabel(language))
            .accessibilityIdentifier("lio.bigtransport.tabs")

            activeContent
        }
        .lioPageCanvas()
        .navigationTitle(LioBigTransportCopy.pageTitle(language))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            if legacyHubsPending {
                legacyHubsPending = false
                if hubsVisible {
                    hubsSheet = HubsSheetTarget(
                        cityID: activeHubCityID,
                        focusCode: nil,
                        focusNameZH: nil,
                        preferredKind: tab == .train ? .rail : .airport
                    )
                }
            }
        }
        .sheet(item: $hubsSheet) { target in
            NavigationStack {
                LioTransportHubsView(
                    language: language,
                    pack: pack,
                    focus: target.focusCode,
                    initialCity: target.cityID ?? activeHubCityID,
                    focusNameZH: target.focusNameZH,
                    preferredKind: target.preferredKind
                )
                .lioPageCanvas()
                .navigationTitle(LioBigTransportCopy.airportsAndStationsTitle(language))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(LioBigTransportCopy.close(language)) { hubsSheet = nil }
                    }
                }
            }
        }
    }

    @ViewBuilder private var activeContent: some View {
        switch tab {
        case .metro:
            LioBigTransportMetroTab(
                language: language,
                city: $metroCity,
                hubsVisible: hubsVisible && pack.cities.contains(metroCity.id),
                onOpenCityHubs: {
                    hubsSheet = HubsSheetTarget(cityID: metroCity.id, focusCode: nil, focusNameZH: nil, preferredKind: nil)
                }
            )
        case .flight:
            LioBigTransportModeTab(
                language: language,
                service: service,
                mode: .flight,
                fromText: $fromText,
                toText: $toText,
                date: $date,
                flightPrefill: flight,
                trainPrefill: train,
                pack: hubsVisible ? pack : nil,
                hubCityID: activeHubCityID,
                onOpenAirportCode: { code in
                    hubsSheet = HubsSheetTarget(cityID: nil, focusCode: code, focusNameZH: nil, preferredKind: .airport)
                },
                onOpenHub: { hub in
                    hubsSheet = HubsSheetTarget(
                        cityID: activeHubCityID,
                        focusCode: hub.code,
                        focusNameZH: hub.nameZH,
                        preferredKind: hub.kind == .airport ? .airport : .rail
                    )
                },
                onOpenCityHubs: { kind in
                    hubsSheet = HubsSheetTarget(cityID: activeHubCityID, focusCode: nil, focusNameZH: nil, preferredKind: kind)
                }
            )
        case .train:
            LioBigTransportModeTab(
                language: language,
                service: service,
                mode: .rail,
                fromText: $fromText,
                toText: $toText,
                date: $date,
                flightPrefill: flight,
                trainPrefill: train,
                pack: hubsVisible ? pack : nil,
                hubCityID: activeHubCityID,
                onOpenAirportCode: { code in
                    hubsSheet = HubsSheetTarget(cityID: nil, focusCode: code, focusNameZH: nil, preferredKind: .airport)
                },
                onOpenHub: { hub in
                    hubsSheet = HubsSheetTarget(
                        cityID: activeHubCityID,
                        focusCode: hub.code,
                        focusNameZH: hub.nameZH,
                        preferredKind: hub.kind == .airport ? .airport : .rail
                    )
                },
                onOpenCityHubs: { kind in
                    hubsSheet = HubsSheetTarget(cityID: activeHubCityID, focusCode: nil, focusNameZH: nil, preferredKind: kind)
                }
            )
        }
    }
}

// MARK: - Metro Tab (Embedded Map + Riding Guide + Station Surroundings)

private struct LioBigTransportMetroTab: View {
    private struct TaxiTarget: Hashable {
        let place: LioTaxiPlace
        static func == (lhs: Self, rhs: Self) -> Bool { lhs.place.id == rhs.place.id }
        func hash(into hasher: inout Hasher) { hasher.combine(place.id) }
    }

    private enum MetroSheet: Identifiable {
        case cities
        case stations
        case station(LioMetroMap.Station)

        var id: String {
            switch self {
            case .cities: "cities"
            case .stations: "stations"
            case .station(let station): station.id
            }
        }
    }

    let language: LioLanguage
    @Binding var city: LioMetroCity
    let hubsVisible: Bool
    let onOpenCityHubs: () -> Void

    @Environment(\.lioTaxiEntry) private var taxiEntry
    @Environment(\.lioAskLioDraft) private var openAskDraft
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var map: LioMetroMap?
    @State private var failed = false
    @State private var sheet: MetroSheet?
    @State private var taxiDestination: TaxiTarget?
    @State private var deferredAsk: String?

    private var selectedStation: LioMetroMap.Station? {
        if case .station(let station) = sheet { return station }
        return nil
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                metroToolbar
                mapCard
                if let map {
                    interchangeSection(map)
                }
                LioBigTransportMetroGuideCard(language: language)
                if hubsVisible {
                    LioTransportHubEntryCard(
                        language: language,
                        cityName: city.name(in: language),
                        kind: nil,
                        identifier: "lio.bigtransport.metro.hubs",
                        action: onOpenCityHubs
                    )
                }
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.xs)
            .padding(.bottom, LioTheme.Spacing.lg)
        }
        .task(id: city.id) {
            failed = false
            if let cached = LioMetroMap.cachedBundled(city) {
                map = cached
                return
            }
            map = nil
            let targetCity = city
            do {
                let loaded = try await Task.detached(priority: .userInitiated) {
                    try LioMetroMap.bundled(targetCity)
                }.value
                guard !Task.isCancelled else { return }
                map = loaded
            } catch {
                if !Task.isCancelled { failed = true }
            }
        }
        .sheet(item: $sheet, onDismiss: {
            if let deferredAsk {
                self.deferredAsk = nil
                openAskDraft?(deferredAsk)
            }
        }) { item in
            sheetContent(item)
        }
        .navigationDestination(item: $taxiDestination) { target in
            if let taxiEntry {
                LioTaxiView(
                    language: language,
                    service: taxiEntry.service,
                    tripPlaces: taxiEntry.tripPlaces,
                    recentStore: taxiEntry.recentStore,
                    destination: target.place
                )
            }
        }
    }

    private var metroToolbar: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: LioTheme.Spacing.xs))
            : AnyLayout(HStackLayout(spacing: LioTheme.Spacing.xs))
        return layout {
            Button { sheet = .cities } label: {
                HStack(spacing: 6) {
                    Image(systemName: "mappin.and.ellipse")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                    Text(cityLabel)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                        .truncationMode(.tail)
                    Image(systemName: "chevron.down")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(.horizontal, 14)
                .frame(minHeight: 44)
                .lioFloatingSurface(Capsule(), interactive: true, style: .clear)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("\(LioBigTransportCopy.metroSwitchCity(language)), \(cityLabel)")
            .accessibilityIdentifier("lio.bigtransport.metro.city")

            if !typeSize.isAccessibilitySize { Spacer(minLength: 4) }

            HStack(spacing: LioTheme.Spacing.xs) {
                Button { sheet = .stations } label: {
                    Image(systemName: "magnifyingglass")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .frame(width: 44, height: 44)
                        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                }
                .buttonStyle(.plain)
                .disabled(map == nil)
                .accessibilityLabel(LioBigTransportCopy.metroFindStation(language))
                .accessibilityIdentifier("lio.bigtransport.metro.find")

                NavigationLink {
                    LioMetroMapScreen(language: language, city: city)
                } label: {
                    Image(systemName: "arrow.up.left.and.arrow.down.right")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .frame(width: 44, height: 44)
                        .lioFloatingSurface(Circle(), interactive: true, style: .clear)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioBigTransportCopy.metroFullScreen(language))
                .accessibilityIdentifier("lio.bigtransport.metro.fullscreen")
            }
        }
    }

    private var cityLabel: String {
        language == .chinese ? city.nameZH : "\(city.nameEN) · \(city.nameZH)"
    }

    private var mapCard: some View {
        VStack(spacing: 0) {
            Group {
                if let map {
                    LioMetroMapCanvas(
                        map: map,
                        language: language,
                        selected: selectedStation,
                        highPriorityGestures: true
                    ) { station in
                        sheet = .station(station)
                    }
                    .id(map.city.id)
                } else if failed {
                    LioStateView(
                        kind: .error,
                        title: LioBigTransportCopy.metroMapUnavailable(language),
                        identifier: "lio.bigtransport.metro.problem",
                        message: { Text(LioBigTransportCopy.metroMapUnavailableHint(language)) },
                        action: { EmptyView() }
                    )
                    .padding(LioTheme.Spacing.md)
                } else {
                    ProgressView()
                }
            }
            .frame(maxWidth: .infinity)
            .frame(height: 360)

            if let map {
                Link(destination: map.source.urls[0]) {
                    RunReadableText(text: map.sourceLine(in: language), style: .caption, color: LioTheme.porcelain)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .padding(.vertical, LioTheme.Spacing.xs)
                        .contentShape(Rectangle())
                }
                .background(LioTheme.surface)
                .overlay(alignment: .top) { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(map.sourceLine(in: language))
                .accessibilityAddTraits(.isLink)
                .accessibilityIdentifier("lio.bigtransport.metro.source")
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous)
                .stroke(LioTheme.hairline, lineWidth: LioTheme.outlineWidth)
                .allowsHitTesting(false)
        }
        .accessibilityIdentifier("lio.bigtransport.metro.mapcard")
    }

    private func interchangeSection(_ map: LioMetroMap) -> some View {
        let featured = Array(map.stations(matching: "").filter(\.isInterchange).prefix(8))
        let displayStations = featured.isEmpty ? Array(map.stations(matching: "").prefix(8)) : featured
        return VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
            Text(LioBigTransportCopy.metroInterchanges(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            Text(LioBigTransportCopy.metroInterchangesHint(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: LioTheme.Spacing.xs) {
                    ForEach(displayStations) { station in
                        Button { sheet = .station(station) } label: {
                            interchangeChip(station, map: map)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("lio.bigtransport.metro.interchange.\(station.id)")
                    }
                }
            }
        }
    }

    private func interchangeChip(_ station: LioMetroMap.Station, map: LioMetroMap) -> some View {
        HStack(spacing: 6) {
            HStack(spacing: 3) {
                ForEach(map.lines(at: station).prefix(4)) { line in
                    let rgb = line.rgb
                    Circle()
                        .fill(Color(red: rgb.red, green: rgb.green, blue: rgb.blue))
                        .frame(width: 8, height: 8)
                }
            }
            .accessibilityHidden(true)
            Text(station.name(in: language))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(LioTheme.ink)
                .lineLimit(1)
        }
        .padding(.horizontal, LioTheme.Spacing.sm)
        .frame(minHeight: 44)
        .lioCard(Capsule())
    }

    @ViewBuilder private func sheetContent(_ item: MetroSheet) -> some View {
        switch item {
        case .cities:
            LioBigTransportMetroCitySheet(language: language, selected: city) { picked in
                city = picked
                sheet = nil
            }
        case .stations:
            if let map {
                LioMetroStationList(map: map, language: language) { station in
                    sheet = .station(station)
                }
            }
        case .station(let station):
            if let map {
                LioMetroStationSheet(
                    map: map,
                    station: station,
                    language: language,
                    taxiEntry: taxiEntry,
                    onAsk: { prefix in
                        deferredAsk = prefix
                        sheet = nil
                    },
                    onTaxi: { place in
                        sheet = nil
                        taxiDestination = TaxiTarget(place: place)
                    }
                )
                .presentationDetents([.medium, .large])
            }
        }
    }
}

private struct LioBigTransportMetroCitySheet: View {
    let language: LioLanguage
    let selected: LioMetroCity
    let onSelect: (LioMetroCity) -> Void
    @State private var searchText = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List(LioMetroCity.cities(matching: searchText)) { city in
                Button { onSelect(city) } label: {
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(city.name(in: language)).foregroundStyle(LioTheme.ink)
                            Text(language == .chinese ? city.provinceZH : city.nameZH)
                                .font(.caption)
                                .foregroundStyle(LioTheme.inkSecondary)
                        }
                        Spacer(minLength: 8)
                        if city.id == selected.id {
                            Image(systemName: "checkmark")
                                .foregroundStyle(LioTheme.vermilion)
                        }
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.bigtransport.metro.city.\(city.id)")
            }
            .searchable(
                text: $searchText,
                placement: .navigationBarDrawer(displayMode: .always),
                prompt: LioBigTransportCopy.citySearchPrompt(language)
            )
            .navigationTitle(LioBigTransportCopy.metroSwitchCity(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(LioBigTransportCopy.close(language)) { dismiss() }
                }
            }
        }
    }
}

private struct LioBigTransportMetroGuideCard: View {
    let language: LioLanguage

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(LioBigTransportCopy.metroGuideHeading(language))
                .font(.headline)
                .foregroundStyle(LioTheme.ink)
                .accessibilityAddTraits(.isHeader)
            ForEach(Array(LioBigTransportCopy.metroGuideItems(language).enumerated()), id: \.offset) { index, item in
                if index > 0 { Rectangle().fill(LioTheme.hairline).frame(height: LioTheme.outlineWidth) }
                HStack(alignment: .top, spacing: LioTheme.Spacing.sm) {
                    Image(systemName: item.symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(LioTheme.vermilion)
                        .frame(width: 24, alignment: .center)
                        .padding(.top, 2)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.title)
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(LioTheme.ink)
                        Text(item.detail)
                            .font(.footnote)
                            .foregroundStyle(LioTheme.inkSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.bigtransport.metro.guide")
    }
}

// MARK: - Flight & Train Tabs (Upper: Route Search & Booking; Lower: Number Lookup + Hub Entry)

private struct LioBigTransportModeTab: View {
    let language: LioLanguage
    let service: LioTransportService
    let mode: LioTransportMode
    @Binding var fromText: String
    @Binding var toText: String
    @Binding var date: Date
    let flightPrefill: String?
    let trainPrefill: String?
    let pack: LioHubPack?
    let hubCityID: String
    let onOpenAirportCode: (String) -> Void
    let onOpenHub: (LioTransportHub) -> Void
    let onOpenCityHubs: (LioHubPlace.Kind) -> Void

    private var cityDisplayName: String {
        LioTransportCity.all.first { $0.id == hubCityID }?.name(in: language) ?? hubCityID
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.lg) {
                LioTransportRouteSection(
                    language: language,
                    service: service,
                    mode: mode,
                    fromText: $fromText,
                    toText: $toText,
                    date: $date,
                    hubPack: pack,
                    onOpenHub: onOpenHub
                )

                Rectangle()
                    .fill(LioTheme.hairline)
                    .frame(height: LioTheme.outlineWidth)

                lowerLookupSection

                if mode == .rail {
                    NavigationLink {
                        LioRail12306KitView(language: language, initialTrainCode: trainPrefill)
                    } label: {
                        HStack(spacing: LioTheme.Spacing.sm) {
                            Image(systemName: "tram.fill")
                                .font(.body.weight(.semibold))
                                .foregroundStyle(LioTheme.vermilion)
                                .frame(width: 40, height: 40)
                                .background(LioTheme.surfaceSunken, in: Circle())
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(LioRail12306Copy.title(language))
                                    .font(.subheadline.weight(.semibold))
                                    .foregroundStyle(LioTheme.ink)
                                Text(LioRail12306Copy.subtitle(language))
                                    .font(.footnote)
                                    .foregroundStyle(LioTheme.inkSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer(minLength: LioTheme.Spacing.xs)
                            Image(systemName: "chevron.forward")
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(LioTheme.inkSecondary)
                                .accessibilityHidden(true)
                        }
                        .padding(LioTheme.Spacing.md)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                        .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("lio.bigtransport.train.rail12306-kit")
                }

                if pack != nil {
                    LioTransportHubEntryCard(
                        language: language,
                        cityName: cityDisplayName,
                        kind: mode == .flight ? .airport : .rail,
                        identifier: mode == .flight ? "lio.bigtransport.flight.hubs" : "lio.bigtransport.train.hubs"
                    ) {
                        onOpenCityHubs(mode == .flight ? .airport : .rail)
                    }
                }

                Text(LioTransportCopy.footer(mode, language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityIdentifier("lio.transport.footer")
            }
            .padding(.horizontal, LioTheme.Spacing.md)
            .padding(.top, LioTheme.Spacing.xs)
            .padding(.bottom, LioTheme.Spacing.lg)
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .environment(\.calendar, LioTransportQuery.calendar)
        .environment(\.timeZone, LioTransportQuery.calendar.timeZone)
    }

    @ViewBuilder private var lowerLookupSection: some View {
        if mode == .flight {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(LioBigTransportCopy.flightStatusHeading(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityAddTraits(.isHeader)
                    Text(LioBigTransportCopy.flightStatusSubtitle(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                LioFlightLookupSection(
                    language: language,
                    initialFlight: flightPrefill,
                    pack: pack,
                    openAirport: onOpenAirportCode
                )
            }
            .accessibilityIdentifier("lio.bigtransport.flight.lookup")
        } else {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    Text(LioBigTransportCopy.trainLookupHeading(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.ink)
                        .accessibilityAddTraits(.isHeader)
                    Text(LioBigTransportCopy.trainLookupSubtitle(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                }
                LioTrainLookupSection(language: language, initialTrain: trainPrefill)
            }
            .accessibilityIdentifier("lio.bigtransport.train.lookup")
        }
    }
}

private struct LioTransportHubEntryCard: View {
    let language: LioLanguage
    let cityName: String
    let kind: LioHubPlace.Kind?
    let identifier: String
    let action: () -> Void

    private var iconName: String {
        switch kind {
        case .airport: "airplane.departure"
        case .rail: "building.columns"
        case nil: "signpost.right"
        }
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Image(systemName: iconName)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(LioTheme.vermilion)
                    .frame(width: 40, height: 40)
                    .background(LioTheme.surfaceSunken, in: Circle())
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(LioBigTransportCopy.hubCardTitle(kind: kind, language))
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                    Text(LioBigTransportCopy.hubCardSubtitle(cityName: cityName, kind: kind, language))
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: LioTheme.Spacing.xs)
                Image(systemName: "chevron.forward")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(LioTheme.inkSecondary)
                    .accessibilityHidden(true)
            }
            .padding(LioTheme.Spacing.md)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(identifier)
    }
}

// MARK: - Flight and Train Lookup (Reusable Sections + Standalone Wrapper)

struct LioTransportLookupView: View {
    private enum Kind: Hashable { case flight, train }

    let language: LioLanguage
    let flight: String?
    let train: String?
    let pack: LioHubPack?
    let openAirport: (String) -> Void
    @State private var kind: Kind

    init(language: LioLanguage, flight: String?, train: String?, pack: LioHubPack?,
         openAirport: @escaping (String) -> Void) {
        self.language = language
        self.flight = flight
        self.train = train
        self.pack = pack
        self.openAirport = openAirport
        _kind = State(initialValue: train != nil && flight == nil ? .train : .flight)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                Picker(LioTripLocaleCopy.pick(language, en: "Look up", zh: "查找", fr: "Rechercher", ja: "検索", ru: "Поиск", es: "Buscar", ko: "찾기", de: "Suchen"), selection: $kind) {
                    Text(LioTripLocaleCopy.pick(language, en: "Flight number", zh: "航班号", fr: "Numéro de vol", ja: "便名", ru: "Номер рейса", es: "Número de vuelo", ko: "항공편명", de: "Flugnummer")).tag(Kind.flight)
                    Text(LioTripLocaleCopy.pick(language, en: "Train number", zh: "车次", fr: "Numéro de train", ja: "列車番号", ru: "Номер поезда", es: "Número de tren", ko: "열차 번호", de: "Zugnummer")).tag(Kind.train)
                }
                .pickerStyle(.segmented)
                .accessibilityIdentifier("lio.bigtransport.kind")
                switch kind {
                case .flight:
                    LioFlightLookupSection(language: language, initialFlight: flight, pack: pack, openAirport: openAirport)
                case .train:
                    LioTrainLookupSection(language: language, initialTrain: train)
                }
            }
            .padding(18)
        }
        .scrollDismissesKeyboard(.interactively)
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .environment(\.calendar, LioTransportQuery.calendar)
        .environment(\.timeZone, LioTransportQuery.calendar.timeZone)
    }
}

private struct LioFlightLookupSection: View {
    let language: LioLanguage
    let pack: LioHubPack?
    let openAirport: (String) -> Void
    @Environment(\.lioTransportRelay) private var relay
    @State private var flightText: String
    @State private var date = Date()
    @State private var flightProblem: LioFlightQuery.Problem?
    @State private var pending: LioFlightQuery?
    @State private var result: LioFlightLookupResult?
    @State private var failure: LioTransportRelayFailure?

    init(language: LioLanguage, initialFlight: String?, pack: LioHubPack?, openAirport: @escaping (String) -> Void) {
        self.language = language
        self.pack = pack
        self.openAirport = openAirport
        _flightText = State(initialValue: initialFlight ?? "")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            flightFormCard
            flightFeedback
            if let result, pending == nil {
                flightResults(result)
            }
            Text(LioTripLocaleCopy.pick(
                language,
                en: "Times and status come from VariFlight and can change; check the airline or airport notice before you leave.",
                zh: "时间和状态来自飞常准，可能变动；出发前请以航空公司和机场通知为准。",
                fr: "Les horaires et statuts proviennent de VariFlight et peuvent évoluer ; vérifiez auprès de la compagnie ou de l’aéroport avant le départ.",
                ja: "時刻と運航状況は VariFlight の情報で変更される場合があります。出発前に航空会社や空港の案内をご確認ください。",
                ru: "Время и статус предоставлены VariFlight и могут меняться; перед выездом проверьте данные авиакомпании или аэропорта.",
                es: "Los horarios y el estado provienen de VariFlight y pueden cambiar; revisa el aviso de la aerolínea o aeropuerto antes de salir.",
                ko: "시간과 상태는 VariFlight 정보로 변동될 수 있으니 출발 전 항공사 및 공항 안내를 확인하세요.",
                de: "Zeiten und Status stammen von VariFlight und können sich ändern; prüfe vor Abfahrt die Angaben von Airline oder Flughafen."
            ))
            .font(.footnote)
            .foregroundStyle(LioTheme.inkSecondary)
        }
        .task(id: pending) {
            guard let pending, let relay else { return }
            do {
                let found = try await relay.flightStatus(pending)
                guard !Task.isCancelled, self.pending == pending else { return }
                result = found
            } catch {
                guard !Task.isCancelled, self.pending == pending else { return }
                failure = (error as? LioTransportRelayFailure) ?? .lookupUnavailable
            }
            self.pending = nil
        }
    }

    private var flightFormCard: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(spacing: LioTheme.Spacing.sm) {
                Text(LioBigTransportTab.flight.name(language))
                    .font(.subheadline)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .frame(minWidth: 44, alignment: .leading)
                TextField(LioTripLocaleCopy.pick(language, en: "e.g. MU5102", zh: "例如 MU5102", fr: "ex. MU5102", ja: "例：MU5102", ru: "напр. MU5102", es: "ej. MU5102", ko: "예: MU5102", de: "z. B. MU5102"), text: $flightText)
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .submitLabel(.search)
                    .onSubmit(searchFlight)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.bigtransport.flight")
            }
            DatePicker(
                LioBigTransportCopy.dateLabel(language),
                selection: $date,
                in: yesterday...LioTransportQuery.lastBookableDay(),
                displayedComponents: [.date]
            )
            .environment(\.locale, language.locale)
            .frame(minHeight: 44)
            .accessibilityIdentifier("lio.bigtransport.flightdate")
            Button(action: searchFlight) {
                Text(LioBigTransportCopy.flightLookupCTA(language))
                    .font(.headline)
                    .foregroundStyle(LioTheme.onVermilion)
                    .frame(maxWidth: .infinity, minHeight: 48)
                    .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
            }
            .buttonStyle(.plain)
            .disabled(pending != nil)
            .accessibilityIdentifier("lio.bigtransport.flightsearch")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }

    @ViewBuilder private var flightFeedback: some View {
        if relay == nil {
            Text(LioBigTransportCopy.lookupUnavailable(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.bigtransport.norelay")
        }
        if let flightProblem {
            let message = flightProblem.message(language)
            Text(message)
                .foregroundStyle(LioTheme.danger)
                .accessibilityIdentifier("lio.bigtransport.flightproblem")
                .lioStateNotice(.error, title: message, identifier: "lio.bigtransport.flightproblem")
        }
        if pending != nil {
            ProgressView(LioBigTransportCopy.lookingUp(language)).frame(maxWidth: .infinity)
        }
        if let failure {
            let message = failure.message(language)
            Text(message).accessibilityIdentifier("lio.bigtransport.flightfailed")
                .lioStateNotice(failure == .offline ? .offline : .error, title: message, identifier: "lio.bigtransport.flightfailed")
        }
    }

    private var yesterday: Date {
        let calendar = LioTransportQuery.calendar
        return calendar.date(byAdding: .day, value: -1, to: calendar.startOfDay(for: Date())) ?? Date()
    }

    private func searchFlight() {
        failure = nil
        switch LioFlightQuery.make(number: flightText, date: date) {
        case .success(let flightQuery):
            flightProblem = nil
            result = nil
            pending = flightQuery
        case .failure(let problem):
            flightProblem = problem
        }
    }

    @ViewBuilder private func flightResults(_ result: LioFlightLookupResult) -> some View {
        if result.flights.isEmpty {
            let (number, day) = (result.query.number, result.query.day)
            let message = LioTripLocaleCopy.pick(
                language,
                en: "No flight \(number) found on \(day). Check the number and date.",
                zh: "\(day) 没有查到航班 \(number)。请核对航班号和日期。",
                fr: "Aucun vol \(number) trouvé le \(day). Vérifiez le numéro et la date.",
                ja: "\(day) に便名 \(number) は見つかりませんでした。便名と日付を確認してください。",
                ru: "Рейс \(number) на \(day) не найден. Проверьте номер и дату.",
                es: "No se encontró el vuelo \(number) el \(day). Revisa el número y la fecha.",
                ko: "\(day)에 \(number)편을 찾을 수 없습니다. 편명과 날짜를 확인하세요.",
                de: "Kein Flug \(number) am \(day) gefunden. Prüfe Flugnummer und Datum."
            )
            Text(message).accessibilityIdentifier("lio.bigtransport.flightempty")
                .lioStateNotice(.empty, title: message, identifier: "lio.bigtransport.flightempty")
        } else {
            ForEach(result.flights) { item in flightCard(item, day: result.query.day) }
            if result.more {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "More flights match; showing the first ones.",
                    zh: "还有更多匹配的航班，这里只显示前面的。",
                    fr: "D’autres vols correspondent ; seuls les premiers sont affichés.",
                    ja: "ほかにも該当する便があります。先頭の便を表示しています。",
                    ru: "Есть и другие подходящие рейсы; показаны первые.",
                    es: "Hay más vuelos que coinciden; se muestran los primeros.",
                    ko: "일치하는 항공편이 더 있어 앞부분만 표시합니다.",
                    de: "Es gibt weitere passende Flüge; angezeigt werden die ersten."
                ))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private func flightCard(_ flight: LioFlightStatus, day: String) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            HStack(alignment: .firstTextBaseline) {
                Text(flight.flightNumber).font(.title3.weight(.semibold))
                if let airline = flight.airline(language) { Text(airline).foregroundStyle(LioTheme.inkSecondary) }
                Spacer()
                if let status = flight.status {
                    Text(status)
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .padding(.vertical, LioTheme.Spacing.xxs)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                }
            }
            .accessibilityElement(children: .combine)
            leg(LioBigTransportCopy.fromLabel(language), code: flight.departure, isDeparture: true, flight: flight,
                planned: flight.plannedDeparture, actual: flight.actualDeparture, terminal: flight.departureTerminal, day: day)
            leg(LioBigTransportCopy.toLabel(language), code: flight.arrival, isDeparture: false, flight: flight,
                planned: flight.plannedArrival, actual: flight.actualArrival, terminal: flight.arrivalTerminal, day: day)
            if flight.gate != nil || flight.checkInCounter != nil || flight.baggageCarousel != nil {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                    if let gate = flight.gate { fact(LioTripLocaleCopy.pick(language, en: "Gate", zh: "登机口", fr: "Porte", ja: "搭乗口", ru: "Выход", es: "Puerta", ko: "탑승구", de: "Gate"), gate) }
                    if let counter = flight.checkInCounter { fact(LioTripLocaleCopy.pick(language, en: "Check-in", zh: "值机柜台", fr: "Enregistrement", ja: "チェックイン", ru: "Регистрация", es: "Facturación", ko: "체크인 카운터", de: "Check-in"), counter) }
                    if let carousel = flight.baggageCarousel { fact(LioTripLocaleCopy.pick(language, en: "Baggage", zh: "行李转盘", fr: "Bagages", ja: "手荷物受取", ru: "Багаж", es: "Equipaje", ko: "수하물 수취대", de: "Gepäckband"), carousel) }
                }
            }
            if flight.codeshare == true {
                Text(LioTripLocaleCopy.pick(
                    language,
                    en: "This is a codeshare number; the flight is operated by another airline.",
                    zh: "这是共享航班号，实际由其他航司执飞。",
                    fr: "Il s’agit d’un vol en partage de code opéré par une autre compagnie.",
                    ja: "コードシェア便のため、実際の運航は別の航空会社です。",
                    ru: "Это код-шеринговый рейс, выполняемый другой авиакомпанией.",
                    es: "Es un vuelo de código compartido operado por otra aerolínea.",
                    ko: "공동운항 편명으로 실제 운항은 다른 항공사에서 담당합니다.",
                    de: "Dies ist eine Codeshare-Flugnummer; durchgeführt wird der Flug von einer anderen Airline."
                ))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
            }
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.bigtransport.flightcard")
    }

    private func leg(
        _ label: String,
        code: String?,
        isDeparture: Bool,
        flight: LioFlightStatus,
        planned: String?,
        actual: String?,
        terminal: String?,
        day: String
    ) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
                Text(label).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).frame(minWidth: 44, alignment: .leading)
                Text([code, flight.airportName(departure: isDeparture, language)]
                    .compactMap { $0 }
                    .reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
                    .joined(separator: " · "))
                    .font(.body.weight(.semibold))
            }
            if let planned { fact(LioTripLocaleCopy.pick(language, en: "Scheduled", zh: "计划", fr: "Prévu", ja: "予定", ru: "По расписанию", es: "Programado", ko: "예정", de: "Geplant"), LioFlightTimeText.display(planned, queriedDay: day)) }
            if let actual { fact(LioTripLocaleCopy.pick(language, en: "Actual", zh: "实际", fr: "Réel", ja: "実績", ru: "Фактически", es: "Real", ko: "실제", de: "Aktuell"), LioFlightTimeText.display(actual, queriedDay: day)) }
            if let terminal { fact(LioTripLocaleCopy.pick(language, en: "Terminal", zh: "航站楼", fr: "Terminal", ja: "ターミナル", ru: "Терминал", es: "Terminal", ko: "터미널", de: "Terminal"), terminal) }
            if let code, pack?.airport(code: code) != nil {
                Button(LioBigTransportCopy.airportInfoButton(language)) { openAirport(code) }
                    .font(.subheadline)
                    .frame(minHeight: 44, alignment: .leading)
                    .accessibilityIdentifier("lio.bigtransport.airportinfo.\(code)")
            }
        }
    }

    private func fact(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: LioTheme.Spacing.xs) {
            Text(label).font(.subheadline).foregroundStyle(LioTheme.inkSecondary).frame(minWidth: 72, alignment: .leading)
            Text(value).font(.subheadline)
        }
    }
}

private struct LioTrainLookupSection: View {
    let language: LioLanguage
    @State private var trainText: String
    @State private var trainProblem: LioTrainLookup.Problem?
    @State private var trainNumber: String?
    @State private var copied = false
    @State private var safariTarget: LioSafariDestination?

    init(language: LioLanguage, initialTrain: String?) {
        self.language = language
        _trainText = State(initialValue: initialTrain ?? "")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                HStack(spacing: LioTheme.Spacing.sm) {
                    Text(LioBigTransportTab.train.name(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .frame(minWidth: 44, alignment: .leading)
                    TextField(LioTripLocaleCopy.pick(language, en: "e.g. G1", zh: "例如 G1", fr: "ex. G1", ja: "例：G1", ru: "напр. G1", es: "ej. G1", ko: "예: G1", de: "z. B. G1"), text: $trainText)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                        .submitLabel(.go)
                        .onSubmit(checkTrain)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("lio.bigtransport.train")
                }
                Button(action: checkTrain) {
                    Text(LioBigTransportCopy.trainLookupCTA(language))
                        .font(.headline)
                        .foregroundStyle(LioTheme.onVermilion)
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .background(LioTheme.vermilion, in: RoundedRectangle(cornerRadius: LioTheme.Radius.small, style: .continuous))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.bigtransport.trainsearch")
            }
            .padding(LioTheme.Spacing.md)
            .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))

            if let trainProblem {
                let message = trainProblem.message(language)
                Text(message)
                    .foregroundStyle(LioTheme.danger)
                    .accessibilityIdentifier("lio.bigtransport.trainproblem")
                    .lioStateNotice(.error, title: message, identifier: "lio.bigtransport.trainproblem")
            }
            if let number = trainNumber { trainHandOff(number) }
            Text(LioTrainLookup.reason(language))
                .font(.footnote)
                .foregroundStyle(LioTheme.inkSecondary)
                .accessibilityIdentifier("lio.bigtransport.trainreason")
        }
        .lioInAppSafari(item: $safariTarget, language: language)
    }

    private func checkTrain() {
        switch LioTrainLookup.check(trainText) {
        case .success(let number):
            trainProblem = nil
            copied = false
            trainNumber = number
        case .failure(let problem):
            trainNumber = nil
            trainProblem = problem
        }
    }

    private func trainHandOff(_ number: String) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            Text(number).font(.title2.weight(.semibold)).accessibilityIdentifier("lio.bigtransport.trainnumber")
            Text(LioTripLocaleCopy.pick(
                language,
                en: "12306 asks for the train number and the date itself. Copy the number, then open the page.",
                zh: "12306 页面会让你自己输入车次和日期。先复制车次号，再打开页面。",
                fr: "12306 demande le numéro de train et la date sur sa page. Copiez le numéro, puis ouvrez le site.",
                ja: "12306 の画面で列車番号と日付を入力します。番号をコピーしてからページを開いてください。",
                ru: "На странице 12306 нужно ввести номер поезда и дату. Скопируйте номер и откройте сайт.",
                es: "12306 te pedirá el número de tren y la fecha. Copia el número y abre la página.",
                ko: "12306 페이지에서 열차 번호와 날짜를 직접 입력해야 합니다. 번호를 복사한 뒤 페이지를 여세요.",
                de: "Auf 12306 musst du Zugnummer und Datum selbst eingeben. Kopiere die Nummer und öffne dann die Seite."
            ))
            .font(.subheadline)
            Button {
                UIPasteboard.general.string = number
                copied = true
            } label: {
                Label(
                    copied
                        ? LioTripLocaleCopy.pick(language, en: "Copied", zh: "已复制", fr: "Copié", ja: "コピー済み", ru: "Скопировано", es: "Copiado", ko: "복사됨", de: "Kopiert")
                        : LioTripLocaleCopy.pick(language, en: "Copy train number", zh: "复制车次号", fr: "Copier le numéro", ja: "列車番号をコピー", ru: "Скопировать номер", es: "Copiar número de tren", ko: "열차 번호 복사", de: "Zugnummer kopieren"),
                    systemImage: copied ? "checkmark" : "doc.on.doc"
                )
                .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.bigtransport.traincopy")
            Button {
                safariTarget = LioSafariDestination.official(
                    url: LioTrainLookup.byNumberURL,
                    name: LioTransportBookingLink.Provider.railway12306.label(language),
                    language: language
                )
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Label(LioTripLocaleCopy.pick(language, en: "Open 12306 train lookup", zh: "打开 12306 查车次", fr: "Ouvrir la recherche 12306", ja: "12306 列車検索を開く", ru: "Открыть поиск поезда 12306", es: "Abrir búsqueda en 12306", ko: "12306 열차 조회 열기", de: "12306-Zugsuche öffnen"), systemImage: "arrow.up.right.square")
                    Spacer(minLength: 4)
                    LioChannelDisclosureBadge(isOfficial: true, language: language)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .lioExternalLink()
            .accessibilityIdentifier("lio.bigtransport.trainlink")
            Button {
                safariTarget = LioSafariDestination.official(
                    url: LioTrainLookup.englishURL,
                    name: LioTransportBookingLink.Provider.railway12306.label(language),
                    language: language
                )
            } label: {
                HStack(spacing: LioTheme.Spacing.xs) {
                    Label(LioTripLocaleCopy.pick(language, en: "12306 in English", zh: "12306 英文入口", fr: "12306 en anglais", ja: "12306 英語ページ", ru: "12306 на английском", es: "12306 en inglés", ko: "12306 영문 페이지", de: "12306 auf Englisch"), systemImage: "globe")
                    Spacer(minLength: 4)
                    LioChannelDisclosureBadge(isOfficial: true, language: language)
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .lioExternalLink()
            .accessibilityIdentifier("lio.bigtransport.trainlinken")
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
    }
}

// MARK: - Airports and Stations (On-Demand Sheet & Legacy Compatibility)

struct LioTransportHubsView: View {
    let language: LioLanguage
    let pack: LioHubPack
    let focus: String?
    let preferredKind: LioHubPlace.Kind?
    let initialFocusID: String?
    @State private var city: String
    @State private var expanded: Set<String>
    @State private var driver: LioHubPlace?
    @State private var safariTarget: LioSafariDestination?

    init(language: LioLanguage, pack: LioHubPack, focus: String?) {
        self.init(language: language, pack: pack, focus: focus, initialCity: nil, focusNameZH: nil, preferredKind: nil)
    }

    init(
        language: LioLanguage,
        pack: LioHubPack,
        focus: String?,
        initialCity: String? = nil,
        focusNameZH: String? = nil,
        preferredKind: LioHubPlace.Kind? = nil
    ) {
        self.language = language
        self.pack = pack
        self.focus = focus
        self.preferredKind = preferredKind
        let focusedByCode = focus.flatMap { pack.airport(code: $0) }
        let focusedByName = focusedByCode == nil ? focusNameZH.flatMap { name in pack.places.first { $0.nameZh == name } } : nil
        let focused = focusedByCode ?? focusedByName
        let fallbackCity = initialCity.flatMap { pack.cities.contains($0) ? $0 : nil } ?? pack.cities.first ?? "beijing"
        self.initialFocusID = focused?.id
        _city = State(initialValue: focused?.city ?? fallbackCity)
        _expanded = State(initialValue: focused.map { [$0.id] } ?? [])
    }

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    if pack.status == .draft {
                        Label(
                            LioTripLocaleCopy.pick(
                                language,
                                en: "Draft data for testing, not reviewed yet: check each entry",
                                zh: "草稿数据，仅供测试，尚未审核，每条都待核",
                                fr: "Données de test non vérifiées : contrôlez chaque entrée",
                                ja: "テスト用ドラフトデータ（未確認）：各項目をご確認ください",
                                ru: "Тестовые черновые данные без проверки: уточняйте каждую запись",
                                es: "Datos de borrador para pruebas sin revisar: comprueba cada entrada",
                                ko: "테스트용 초안 데이터(미검토): 각 항목을 직접 확인하세요",
                                de: "Entwurfsdaten zum Testen, noch nicht geprüft: bitte jeden Eintrag prüfen"
                            ),
                            systemImage: "testtube.2"
                        )
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.bigtransport.hubsdraft")
                    }
                    cityChips
                    hubSections
                    Text(LioTripLocaleCopy.pick(
                        language,
                        en: "Check the airport or station notice for the latest; each entry shows the day it was checked.",
                        zh: "最新情况以机场、车站公告为准；每条都标明了核对日期。",
                        fr: "Référez-vous aux avis de l’aéroport ou de la gare ; chaque fiche indique la date de vérification.",
                        ja: "最新情報は空港・駅の案内をご確認ください。各項目に確認日を記載しています。",
                        ru: "Актуальные сведения уточняйте в объявлениях аэропорта или вокзала; у каждой записи указана дата проверки.",
                        es: "Consulta los avisos del aeropuerto o la estación para lo último; cada ficha muestra su fecha de revisión.",
                        ko: "최신 정보는 공항 및 기차역 공지를 확인하세요. 각 항목에 확인일이 표시되어 있습니다.",
                        de: "Aktuelle Hinweise geben Flughafen oder Bahnhof bekannt; jeder Eintrag zeigt das Prüfdatum."
                    ))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                }
                .padding(18)
            }
            .onAppear {
                if let id = initialFocusID {
                    proxy.scrollTo(id, anchor: .top)
                }
            }
        }
        .foregroundStyle(LioTheme.ink)
        .tint(LioTheme.vermilion)
        .sheet(item: $driver) { hub in
            LioDriverSign(
                language: language,
                nameZH: hub.nameZh,
                nameEN: hub.driverNameEN,
                requestZH: hub.driverRequestZH,
                identifierPrefix: "lio.bigtransport.driver"
            )
        }
        .lioInAppSafari(item: $safariTarget, language: language)
    }

    @ViewBuilder private var hubSections: some View {
        if preferredKind == .rail {
            section(LioBigTransportCopy.stationsHeading(language), .rail)
            section(LioBigTransportCopy.airportsHeading(language), .airport)
        } else {
            section(LioBigTransportCopy.airportsHeading(language), .airport)
            section(LioBigTransportCopy.stationsHeading(language), .rail)
        }
    }

    private func cityName(_ id: String) -> String {
        LioTransportCity.all.first { $0.id == id }?.name(in: language) ?? id
    }

    private var cityChips: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: LioTheme.Spacing.xs) {
                ForEach(pack.cities, id: \.self) { id in
                    Button(cityName(id)) { city = id }
                        .buttonStyle(.plain)
                        .font(.subheadline)
                        .foregroundStyle(id == city ? LioTheme.onVermilion : LioTheme.ink)
                        .padding(.horizontal, LioTheme.Spacing.sm)
                        .frame(minHeight: 44)
                        .background(id == city ? LioTheme.vermilion : LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityAddTraits(id == city ? .isSelected : [])
                        .accessibilityIdentifier("lio.bigtransport.hubcity.\(id)")
                }
            }
        }
    }

    @ViewBuilder private func section(_ title: String, _ kind: LioHubPlace.Kind) -> some View {
        let hubs = pack.hubs(in: city, kind: kind)
        if !hubs.isEmpty {
            Text(title).font(.headline).accessibilityAddTraits(.isHeader)
            ForEach(hubs) { hub in hubRow(hub).id(hub.id) }
        }
    }

    private func hubRow(_ hub: LioHubPlace) -> some View {
        let open = Binding(
            get: { expanded.contains(hub.id) },
            set: { if $0 { expanded.insert(hub.id) } else { expanded.remove(hub.id) } }
        )
        return DisclosureGroup(isExpanded: open) {
            hubDetail(hub).padding(.top, LioTheme.Spacing.xs)
        } label: {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text([hub.name(language), hub.code].compactMap { $0 }.joined(separator: " · "))
                    .font(.body.weight(.semibold))
                if let other = hub.secondaryName(language) {
                    Text(other).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                }
                if pack.status == .draft {
                    Text(LioTripLocaleCopy.pick(language, en: "Unverified", zh: "待核", fr: "Non vérifié", ja: "未確認", ru: "Не проверено", es: "Sin verificar", ko: "미확인", de: "Ungeprüft"))
                        .font(.caption.weight(.semibold))
                        .padding(.horizontal, LioTheme.Spacing.xs)
                        .background(LioTheme.surfaceSunken, in: Capsule())
                        .accessibilityIdentifier("lio.bigtransport.hubdraftbadge.\(hub.id)")
                }
            }
            .frame(minHeight: 44, alignment: .leading)
        }
        .padding(LioTheme.Spacing.md)
        .lioCard(RoundedRectangle(cornerRadius: LioTheme.Radius.card, style: .continuous))
        .accessibilityIdentifier("lio.bigtransport.hub.\(hub.id)")
    }

    private func hubDetail(_ hub: LioHubPlace) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
            if let terminals = hub.terminals, !terminals.isEmpty {
                block(
                    LioTripLocaleCopy.pick(language, en: "Terminals", zh: "航站楼", fr: "Terminaux", ja: "ターミナル", ru: "Терминалы", es: "Terminales", ko: "터미널", de: "Terminals"),
                    terminals.map { [$0.name, hub.terminalNote($0, language)].compactMap { $0 }.joined(separator: ": ") }
                )
            }
            let toCity = hub.toCity(language)
            if !toCity.isEmpty {
                block(
                    hub.hubType == .airport
                        ? LioTripLocaleCopy.pick(language, en: "Getting to the city", zh: "去市区", fr: "Rejoindre le centre", ja: "市内へのアクセス", ru: "Как добраться в город", es: "Cómo ir al centro", ko: "시내로 이동", de: "In die Stadt")
                        : LioTripLocaleCopy.pick(language, en: "Getting around from here", zh: "从这里出发", fr: "Se déplacer depuis ici", ja: "ここからの移動", ru: "Транспорт отсюда", es: "Cómo moverse desde aquí", ko: "여기서 이동하기", de: "Weiterfahrt ab hier"),
                    toCity
                )
            }
            let tips = hub.tips(language)
            if !tips.isEmpty { block(LioTripLocaleCopy.pick(language, en: "Tips for visitors", zh: "给外国游客的提示", fr: "Conseils aux visiteurs", ja: "旅行者向けヒント", ru: "Советы путешественникам", es: "Consejos para visitantes", ko: "외국인 방문객 팁", de: "Tipps für Besucher"), tips) }
            Button {
                driver = hub
            } label: {
                Label(LioTripLocaleCopy.pick(language, en: "Show the driver", zh: "给司机看", fr: "Montrer au chauffeur", ja: "運転手に見せる", ru: "Показать водителю", es: "Mostrar al conductor", ko: "기사에게 보여주기", de: "Dem Fahrer zeigen"), systemImage: "person.text.rectangle")
                    .frame(minHeight: 44)
            }
            .accessibilityIdentifier("lio.bigtransport.hubdriver.\(hub.id)")
            if let url = hub.officialURL {
                Button {
                    safariTarget = LioSafariDestination.official(
                        url: url,
                        name: hub.name(language),
                        language: language
                    )
                } label: {
                    HStack(spacing: LioTheme.Spacing.xs) {
                        Label(LioTripLocaleCopy.pick(language, en: "Official page", zh: "官方页面", fr: "Page officielle", ja: "公式ページ", ru: "Официальная страница", es: "Página oficial", ko: "공식 페이지", de: "Offizielle Seite"), systemImage: "arrow.up.right.square")
                        LioChannelDisclosureBadge(isOfficial: true, language: language)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .lioExternalLink()
            }
            if let checked = hub.checkedOn {
                Text(LioTripLocaleCopy.pick(language, en: "Checked \(checked)", zh: "核对于 \(checked)", fr: "Vérifié le \(checked)", ja: "確認日 \(checked)", ru: "Проверено \(checked)", es: "Revisado el \(checked)", ko: "확인일 \(checked)", de: "Geprüft am \(checked)"))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
            }
        }
    }

    private func block(_ title: String, _ lines: [String]) -> some View {
        VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
            Text(title).font(.subheadline.weight(.semibold))
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in Text(line).font(.subheadline) }
        }
    }
}

extension LioHubPlace: Hashable {
    func hash(into hasher: inout Hasher) { hasher.combine(id) }
}
#endif
