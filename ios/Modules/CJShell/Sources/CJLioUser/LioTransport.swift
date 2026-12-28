import Foundation
import SwiftUI

/// Intercity transport search (#1517 / #1519): compare trains, flights and buses between two cities.
/// Booking and payment always happen outside the app (12306, Trip.com, the bus station).
/// The train / flight / bus tabs above the results.
enum LioTransportModeTabs {
    /// At accessibility sizes three side-by-side tabs split words ("Trai/n") and cut the price ("from ¥…"),
    /// so they stack one per row there.
    static func stacks(at size: DynamicTypeSize) -> Bool { size.isAccessibilitySize }
}

enum LioTransportMode: String, CaseIterable, Identifiable, Sendable {
    case rail, flight, bus

    var id: Self { self }

    var symbol: String {
        switch self {
        case .rail: "train.side.front.car"
        case .flight: "airplane"
        case .bus: "bus.fill"
        }
    }

    var identifier: String { "lio.transport.mode." + rawValue }

    func name(_ language: LioLanguage) -> String {
        switch self {
        case .rail:
            LioTripLocaleCopy.pick(
                language,
                en: "Train",
                zh: "火车",
                fr: "Train",
                ja: "列車",
                ru: "Поезд",
                es: "Tren",
                ko: "기차",
                de: "Zug"
            )
        case .flight:
            LioTripLocaleCopy.pick(
                language,
                en: "Flight",
                zh: "飞机",
                fr: "Vol",
                ja: "飛行機",
                ru: "Авиарейс",
                es: "Vuelo",
                ko: "항공",
                de: "Flug"
            )
        case .bus:
            LioTripLocaleCopy.pick(
                language,
                en: "Bus",
                zh: "大巴",
                fr: "Bus",
                ja: "長距離バス",
                ru: "Автобус",
                es: "Autobús",
                ko: "버스",
                de: "Bus"
            )
        }
    }

    /// What we can and cannot promise about seats and prices; we never show live availability.
    func availabilityNote(_ language: LioLanguage) -> String {
        switch self {
        case .rail:
            LioTripLocaleCopy.pick(
                language,
                en: "Some trains only. Seats and the full timetable: check on 12306",
                zh: "只列部分车次，余票和完整时刻以 12306 为准",
                fr: "Quelques trains seulement. Places et horaires complets : vérifier sur 12306",
                ja: "一部列車のみの表示です。空席と全時刻表は 12306 で確認してください",
                ru: "Показаны не все поезда. Места и полное расписание: проверяйте на 12306",
                es: "Solo algunos trenes. Plazas y horarios completos: consulta 12306",
                ko: "일부 열차만 표시됩니다. 잔여석과 전체 시간표는 12306에서 확인하세요",
                de: "Nur ausgewählte Züge. Sitzplätze und den vollständigen Fahrplan findest du auf 12306"
            )
        case .flight:
            LioTripLocaleCopy.pick(
                language,
                en: "Prices change often; check the final price when booking",
                zh: "价格随时变动，以订票页为准",
                fr: "Les tarifs évoluent souvent ; vérifiez le prix final lors de la réservation",
                ja: "運賃は変動します。予約画面で最終金額を確認してください",
                ru: "Цены часто меняются; проверяйте итоговую стоимость при бронировании",
                es: "Los precios cambian con frecuencia; confirma el importe final al reservar",
                ko: "운임은 수시로 변동되므로 예약 페이지에서 최종 금액을 확인하세요",
                de: "Preise ändern sich häufig; prüfe den Endpreis bei der Buchung"
            )
        case .bus:
            LioTripLocaleCopy.pick(
                language,
                en: "Times and fares: check at the bus station",
                zh: "班次和票价以车站为准",
                fr: "Horaires et tarifs : vérifier à la gare routière",
                ja: "時刻と運賃はバスターミナルで確認してください",
                ru: "Расписание и цены уточняйте на автовокзале",
                es: "Horarios y tarifas: consulta en la estación de autobuses",
                ko: "운행 시간과 요금은 터미널에서 확인하세요",
                de: "Zeiten und Preise bitte direkt am Busbahnhof prüfen"
            )
        }
    }
}

/// A railway station or airport, named in both languages so travellers can match signs and show a driver.
struct LioTransportHub: Equatable, Hashable, Sendable {
    enum Kind: String, Sendable { case station, airport }

    let kind: Kind
    let nameZH: String
    let nameEN: String
    /// IATA code for airports.
    let code: String?
    /// Only when a data source supplies it; the static city table has none, so taxi hand-off is hidden there.
    let coordinate: LioTaxiPlace.Coordinate?

    init(kind: Kind, nameZH: String, nameEN: String, code: String? = nil, coordinate: LioTaxiPlace.Coordinate? = nil) {
        self.kind = kind
        self.nameZH = nameZH
        self.nameEN = nameEN
        self.code = code
        self.coordinate = coordinate
    }

    static func station(_ nameZH: String, _ nameEN: String) -> Self {
        Self(kind: .station, nameZH: nameZH, nameEN: nameEN)
    }

    static func airport(_ nameZH: String, _ nameEN: String, _ code: String) -> Self {
        Self(kind: .airport, nameZH: nameZH, nameEN: nameEN, code: code)
    }

    func name(in language: LioLanguage) -> String {
        language == .chinese ? nameZH : nameEN
    }

    func secondaryName(in language: LioLanguage) -> String? {
        language != .chinese ? nameZH : nil
    }

    func with(coordinate: LioTaxiPlace.Coordinate) -> Self {
        Self(kind: kind, nameZH: nameZH, nameEN: nameEN, code: code, coordinate: coordinate)
    }

    /// The Chinese request shown above the name on the shared driver sign (`LioDriverSign`).
    var driverRequestZH: String {
        kind == .airport ? "请送我到这个机场" : "请送我到这个火车站"
    }

    /// The English line under the Chinese name; airports keep their code, which is on every booking.
    var driverNameEN: String {
        code.map { "\(nameEN) (\($0))" } ?? nameEN
    }

    /// A taxi destination when the hub has a coordinate; the driver sees the Chinese name.
    var taxiPlace: LioTaxiPlace? {
        guard let coordinate else { return nil }
        return LioTaxiPlace(nameZH: nameZH, nameEN: nameEN, addressZH: nil, coordinate: coordinate)
    }
}

struct LioTransportCity: Equatable, Hashable, Identifiable, Sendable {
    let id: String
    let nameZH: String
    let nameEN: String
    let aliases: [String]
    /// Trip.com China train route page slug (checked 2026-11-25, e.g. `/trains/china/route/shanghai-to-beijing/`).
    let railSlug: String
    /// Trip.com flight search city code (metropolitan code where a city has several airports).
    let flightCityCode: String
    let stations: [LioTransportHub]
    let airports: [LioTransportHub]

    func name(in language: LioLanguage) -> String {
        language == .chinese ? nameZH : nameEN
    }

    var hubs: [LioTransportHub] { stations + airports }

    /// Matches a Chinese or English city name exactly (after trimming "市", "City", "中国" and punctuation).
    /// Places outside the table (including Hong Kong, Macao and Taiwan) are not guessed.
    static func resolve(_ text: String) -> LioTransportCity? {
        let key = normalized(text)
        guard !key.isEmpty else { return nil }
        return all.first { city in
            ([city.nameZH, city.nameEN, city.id] + city.aliases).contains { normalized($0) == key }
        }
    }

    private static func normalized(_ text: String) -> String {
        var value = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        for prefix in ["中国", "中國", "china "] where value.hasPrefix(prefix) {
            value.removeFirst(prefix.count)
        }
        for suffix in [" city", "city", "市"] where value.hasSuffix(suffix) && value.count > suffix.count {
            value.removeLast(suffix.count)
        }
        return value.filter { !$0.isWhitespace && !"'’‘-·.".contains($0) }
    }

    static let all: [LioTransportCity] = [
        LioTransportCity(id: "beijing", nameZH: "北京", nameEN: "Beijing", aliases: ["Peking"], railSlug: "beijing",
                         flightCityCode: "BJS",
                         stations: [.station("北京南站", "Beijing South Railway Station"),
                                    .station("北京西站", "Beijing West Railway Station"),
                                    .station("北京站", "Beijing Railway Station")],
                         airports: [.airport("北京首都国际机场", "Beijing Capital International Airport", "PEK"),
                                    .airport("北京大兴国际机场", "Beijing Daxing International Airport", "PKX")]),
        LioTransportCity(id: "shanghai", nameZH: "上海", nameEN: "Shanghai", aliases: [], railSlug: "shanghai",
                         flightCityCode: "SHA",
                         stations: [.station("上海虹桥站", "Shanghai Hongqiao Railway Station"),
                                    .station("上海站", "Shanghai Railway Station"),
                                    .station("上海南站", "Shanghai South Railway Station")],
                         airports: [.airport("上海浦东国际机场", "Shanghai Pudong International Airport", "PVG"),
                                    .airport("上海虹桥国际机场", "Shanghai Hongqiao International Airport", "SHA")]),
        LioTransportCity(id: "guangzhou", nameZH: "广州", nameEN: "Guangzhou", aliases: ["Canton"], railSlug: "guangzhou",
                         flightCityCode: "CAN",
                         stations: [.station("广州南站", "Guangzhou South Railway Station"),
                                    .station("广州东站", "Guangzhou East Railway Station"),
                                    .station("广州站", "Guangzhou Railway Station")],
                         airports: [.airport("广州白云国际机场", "Guangzhou Baiyun International Airport", "CAN")]),
        LioTransportCity(id: "shenzhen", nameZH: "深圳", nameEN: "Shenzhen", aliases: [], railSlug: "shenzhen",
                         flightCityCode: "SZX",
                         stations: [.station("深圳北站", "Shenzhen North Railway Station"),
                                    .station("福田站", "Futian Railway Station"),
                                    .station("深圳站", "Shenzhen Railway Station")],
                         airports: [.airport("深圳宝安国际机场", "Shenzhen Bao'an International Airport", "SZX")]),
        LioTransportCity(id: "chengdu", nameZH: "成都", nameEN: "Chengdu", aliases: [], railSlug: "chengdu",
                         flightCityCode: "CTU",
                         stations: [.station("成都东站", "Chengdu East Railway Station"),
                                    .station("成都西站", "Chengdu West Railway Station"),
                                    .station("成都南站", "Chengdu South Railway Station")],
                         airports: [.airport("成都天府国际机场", "Chengdu Tianfu International Airport", "TFU"),
                                    .airport("成都双流国际机场", "Chengdu Shuangliu International Airport", "CTU")]),
        LioTransportCity(id: "chongqing", nameZH: "重庆", nameEN: "Chongqing", aliases: ["Chungking"], railSlug: "chongqing",
                         flightCityCode: "CKG",
                         stations: [.station("重庆北站", "Chongqing North Railway Station"),
                                    .station("重庆西站", "Chongqing West Railway Station")],
                         airports: [.airport("重庆江北国际机场", "Chongqing Jiangbei International Airport", "CKG")]),
        LioTransportCity(id: "xian", nameZH: "西安", nameEN: "Xi'an", aliases: ["Sian"], railSlug: "xian",
                         flightCityCode: "SIA",
                         stations: [.station("西安北站", "Xi'an North Railway Station"),
                                    .station("西安站", "Xi'an Railway Station")],
                         airports: [.airport("西安咸阳国际机场", "Xi'an Xianyang International Airport", "XIY")]),
        LioTransportCity(id: "hangzhou", nameZH: "杭州", nameEN: "Hangzhou", aliases: [], railSlug: "hangzhou",
                         flightCityCode: "HGH",
                         stations: [.station("杭州东站", "Hangzhou East Railway Station"),
                                    .station("杭州西站", "Hangzhou West Railway Station"),
                                    .station("杭州站", "Hangzhou Railway Station")],
                         airports: [.airport("杭州萧山国际机场", "Hangzhou Xiaoshan International Airport", "HGH")]),
        LioTransportCity(id: "nanjing", nameZH: "南京", nameEN: "Nanjing", aliases: ["Nanking"], railSlug: "nanjing",
                         flightCityCode: "NKG",
                         stations: [.station("南京南站", "Nanjing South Railway Station"),
                                    .station("南京站", "Nanjing Railway Station")],
                         airports: [.airport("南京禄口国际机场", "Nanjing Lukou International Airport", "NKG")]),
        LioTransportCity(id: "wuhan", nameZH: "武汉", nameEN: "Wuhan", aliases: [], railSlug: "wuhan",
                         flightCityCode: "WUH",
                         stations: [.station("武汉站", "Wuhan Railway Station"),
                                    .station("汉口站", "Hankou Railway Station"),
                                    .station("武昌站", "Wuchang Railway Station")],
                         airports: [.airport("武汉天河国际机场", "Wuhan Tianhe International Airport", "WUH")]),
        LioTransportCity(id: "guilin", nameZH: "桂林", nameEN: "Guilin", aliases: [], railSlug: "guilin",
                         flightCityCode: "KWL",
                         stations: [.station("桂林北站", "Guilin North Railway Station"),
                                    .station("桂林西站", "Guilin West Railway Station"),
                                    .station("桂林站", "Guilin Railway Station")],
                         airports: [.airport("桂林两江国际机场", "Guilin Liangjiang International Airport", "KWL")]),
        LioTransportCity(id: "kunming", nameZH: "昆明", nameEN: "Kunming", aliases: [], railSlug: "kunming",
                         flightCityCode: "KMG",
                         stations: [.station("昆明南站", "Kunming South Railway Station"),
                                    .station("昆明站", "Kunming Railway Station")],
                         airports: [.airport("昆明长水国际机场", "Kunming Changshui International Airport", "KMG")]),
    ]
}

struct LioTransportQuery: Equatable, Sendable {
    enum Problem: Error, Equatable, Sendable {
        case unknownFrom, unknownTo, sameCity, pastDate, tooFarAhead

        func message(_ language: LioLanguage) -> String {
            switch self {
            case .unknownFrom:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Choose a departure city from the list, e.g. Shanghai.",
                    zh: "请从列表选择出发城市，例如上海。",
                    fr: "Choisissez une ville de départ dans la liste, par ex. Shanghai.",
                    ja: "リストから出発都市を選んでください（例：上海）。",
                    ru: "Выберите город отправления из списка, например Шанхай.",
                    es: "Elige una ciudad de salida de la lista, p. ej., Shanghái.",
                    ko: "목록에서 출발 도시를 선택하세요(예: 상하이).",
                    de: "Wähle eine Abfahrtsstadt aus der Liste, z. B. Shanghai."
                )
            case .unknownTo:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Choose a destination city from the list, e.g. Beijing.",
                    zh: "请从列表选择到达城市，例如北京。",
                    fr: "Choisissez une ville d’arrivée dans la liste, par ex. Pékin.",
                    ja: "リストから到着都市を選んでください（例：北京）。",
                    ru: "Выберите город назначения из списка, например Пекин.",
                    es: "Elige una ciudad de destino de la lista, p. ej., Pekín.",
                    ko: "목록에서 도착 도시를 선택하세요(예: 베이징).",
                    de: "Wähle eine Zielstadt aus der Liste, z. B. Peking."
                )
            case .sameCity:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Departure and destination are the same city.",
                    zh: "出发和到达是同一个城市。",
                    fr: "Le départ et l’arrivée sont dans la même ville.",
                    ja: "出発都市と到着都市が同じです。",
                    ru: "Город отправления и город назначения совпадают.",
                    es: "La salida y el destino son la misma ciudad.",
                    ko: "출발 도시와 도착 도시가 같습니다.",
                    de: "Abfahrts- und Zielstadt sind identisch."
                )
            case .pastDate:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Choose today or a later date.",
                    zh: "请选择今天或以后的日期。",
                    fr: "Choisissez aujourd’hui ou une date ultérieure.",
                    ja: "本日以降の日付を選んでください。",
                    ru: "Выберите сегодняшнюю или более позднюю дату.",
                    es: "Elige hoy o una fecha posterior.",
                    ko: "오늘 이후 날짜를 선택하세요.",
                    de: "Wähle heute oder ein späteres Datum."
                )
            case .tooFarAhead:
                LioTripLocaleCopy.pick(
                    language,
                    en: "Choose a date within the next 60 days.",
                    zh: "请选择 60 天以内的日期。",
                    fr: "Choisissez une date dans les 60 prochains jours.",
                    ja: "60日以内の日付を選んでください。",
                    ru: "Выберите дату в ближайшие 60 дней.",
                    es: "Elige una fecha dentro de los próximos 60 días.",
                    ko: "60일 이내의 날짜를 선택하세요.",
                    de: "Wähle ein Datum innerhalb der nächsten 60 Tage."
                )
            }
        }
    }

    let from: LioTransportCity
    let to: LioTransportCity
    /// Travel day in China time, `YYYY-MM-DD`.
    let day: String

    var swapped: Self { Self(from: to, to: from, day: day) }

    static let calendar: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        return calendar
    }()

    static func make(from: String, to: String, date: Date, today: Date = Date()) -> Result<Self, Problem> {
        guard let origin = LioTransportCity.resolve(from) else { return .failure(.unknownFrom) }
        guard let destination = LioTransportCity.resolve(to) else { return .failure(.unknownTo) }
        guard origin != destination else { return .failure(.sameCity) }
        let day = dayString(date)
        guard day >= dayString(today) else { return .failure(.pastDate) }
        guard day <= dayString(lastBookableDay(today: today)) else { return .failure(.tooFarAhead) }
        return .success(Self(from: origin, to: destination, day: day))
    }

    /// TRANSPORT.1 accepts today to 60 days ahead in China time.
    static let daysAhead = 60

    static func lastBookableDay(today: Date = Date()) -> Date {
        let start = calendar.startOfDay(for: today)
        return calendar.date(byAdding: .day, value: daysAhead, to: start)
            .map { calendar.date(bySettingHour: 12, minute: 0, second: 0, of: $0) ?? $0 } ?? start
    }

    static func dayString(_ date: Date) -> String {
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        return String(format: "%04d-%02d-%02d", parts.year ?? 0, parts.month ?? 0, parts.day ?? 0)
    }

    /// Noon China time on the given day.
    static func date(year: Int, month: Int, day: Int) -> Date {
        calendar.date(from: DateComponents(year: year, month: month, day: day, hour: 12))!
    }
}

struct LioTransportFare: Equatable, Hashable, Sendable {
    let classZH: String
    let classEN: String
    /// CNY fen.
    let priceMinor: Int

    func className(_ language: LioLanguage) -> String {
        language == .chinese ? classZH : classEN
    }
}

struct LioTransportOption: Equatable, Hashable, Identifiable, Sendable {
    let mode: LioTransportMode
    /// Train or flight number, e.g. `G2`, `MU5101`.
    let number: String
    let carrierZH: String?
    let carrierEN: String?
    let departure: LioTransportHub
    let arrival: LioTransportHub
    /// Local times `HH:mm`.
    let departTime: String
    let arriveTime: String
    let durationMinutes: Int
    let fares: [LioTransportFare]

    var id: String { [mode.rawValue, number, departTime].joined(separator: "|") }

    var lowestPriceMinor: Int? { fares.map(\.priceMinor).min() }

    /// Days after the departure day on which the service arrives, from the departure clock time plus the
    /// duration (so trips longer than a day are counted correctly).
    var arrivalDayOffset: Int {
        let parts = departTime.split(separator: ":").compactMap { Int($0) }
        // An unreadable departure time never guesses a day change.
        guard parts.count == 2, (0..<24).contains(parts[0]), (0..<60).contains(parts[1]) else { return 0 }
        return (parts[0] * 60 + parts[1] + durationMinutes) / 1440
    }

    var arrivesNextDay: Bool { arrivalDayOffset > 0 }

    func carrier(_ language: LioLanguage) -> String? {
        language == .chinese ? carrierZH : carrierEN
    }
}

enum LioTransportModeResult: Equatable, Sendable {
    case options([LioTransportOption])
    /// No timetable source for this mode yet: show the guide and booking links only.
    case guideOnly
    /// The source failed for this mode only; other modes still show.
    case unavailable

    var options: [LioTransportOption] {
        if case .options(let options) = self { return options }
        return []
    }

    var fastestMinutes: Int? { options.map(\.durationMinutes).min() }
    var lowestPriceMinor: Int? { options.compactMap(\.lowestPriceMinor).min() }
}

struct LioTransportResult: Equatable, Sendable {
    let query: LioTransportQuery
    let rail: LioTransportModeResult
    let flight: LioTransportModeResult
    let bus: LioTransportModeResult
    /// Debug preview data; the screen labels it as a sample.
    let isSample: Bool

    /// What the page shows when a search fails: the guide and booking links still work.
    static func guideOnly(for query: LioTransportQuery) -> LioTransportResult {
        LioTransportResult(query: query, rail: .guideOnly, flight: .guideOnly, bus: .guideOnly, isSample: false)
    }

    func result(for mode: LioTransportMode) -> LioTransportModeResult {
        switch mode {
        case .rail: rail
        case .flight: flight
        case .bus: bus
        }
    }
}

struct LioTransportService: Sendable {
    let search: @Sendable (LioTransportQuery) async throws -> LioTransportResult
    /// Only the guide-only service gives way to the TRANSPORT.1 relay when the App host provides one.
    var isGuideOnly = false

    /// The first version without a timetable source (#1518 plan A): guide, stations and booking links only.
    static let guideOnly = LioTransportService(search: { query in
        LioTransportResult(query: query, rail: .guideOnly, flight: .guideOnly, bus: .guideOnly, isSample: false)
    }, isGuideOnly: true)

    static func relay(_ client: LioTransportRelayClient) -> LioTransportService {
        LioTransportService { query in try await client.search(query) }
    }

    /// The service the page actually uses: the relay replaces the guide, never the Debug sample.
    func upgraded(with relay: LioTransportRelayClient?) -> LioTransportService {
        guard isGuideOnly, let relay else { return self }
        return .relay(relay)
    }
}

struct LioTransportBookingLink: Equatable, Sendable {
    enum Provider: Equatable, Sendable {
        case railway12306, tripCom

        func label(_ language: LioLanguage) -> String {
            switch self {
            case .railway12306:
                LioTripLocaleCopy.pick(
                    language,
                    en: "12306 (China Railway)",
                    zh: "12306 铁路官网",
                    fr: "12306 (Chemins de fer chinois)",
                    ja: "12306（中国鉄道公式）",
                    ru: "12306 (Железные дороги Китая)",
                    es: "12306 (Ferrocarriles de China)",
                    ko: "12306(중국 철도 공식)",
                    de: "12306 (China Railway)"
                )
            case .tripCom: "Trip.com"
            }
        }
    }

    let provider: Provider
    let url: URL
    /// True only for a server hand-off link that carries an affiliate ID (after the Trip.com credentials are
    /// handed over, #1368); the links built in the app are plain public pages.
    let affiliate: Bool

    init(provider: Provider, url: URL, affiliate: Bool = false) {
        self.provider = provider
        self.url = url
        self.affiliate = affiliate
    }
}

/// Booking copy (#225, wording confirmed by JT 2026-11-25; same as Hotels).
enum LioTransportCopy {
    static func disclosure(_ language: LioLanguage) -> String {
        LioTripLocaleCopy.pick(
            language,
            en: "Some links are affiliate links. If you book through them, Go2China may earn a commission at no extra cost to you.",
            zh: "部分链接为推广链接，你通过它预订时，Go2China 可能获得佣金，价格不受影响。",
            fr: "Certains liens sont des liens affiliés. Si vous réservez par leur intermédiaire, Go2China peut percevoir une commission sans frais supplémentaires pour vous.",
            ja: "一部のリンクは提携リンクです。経由して予約された場合、追加料金なしで Go2China が手数料を受け取ることがあります。",
            ru: "Некоторые ссылки — партнёрские. Если вы бронируете через них, Go2China может получить комиссию без доплаты для вас.",
            es: "Algunos enlaces son de afiliados. Si reservas a través de ellos, Go2China puede recibir una comisión sin coste adicional para ti.",
            ko: "일부 링크는 제휴 링크입니다. 해당 링크로 예약하시면 추가 비용 없이 Go2China가 수수료를 받을 수 있습니다.",
            de: "Einige Links sind Partnerlinks. Wenn du darüber buchst, erhält Go2China möglicherweise eine Provision – ohne Mehrkosten für dich."
        )
    }

    /// The disclosure appears once under the list, and only when a shown link really carries an affiliate ID.
    static func showsDisclosure(_ links: [LioTransportBookingLink]) -> Bool {
        links.contains(where: \.affiliate)
    }

    /// Always shown at the bottom, naming the platforms the page actually links to.
    static func footer(_ mode: LioTransportMode?, _ language: LioLanguage) -> String {
        switch mode {
        case .rail:
            LioTripLocaleCopy.pick(
                language,
                en: "Booking and payment happen on 12306 or Trip.com, not in Go2China.",
                zh: "预订和付款在 12306 或 Trip.com 完成，不在 Go2China 内进行。",
                fr: "La réservation et le paiement se font sur 12306 ou Trip.com, pas dans Go2China.",
                ja: "予約と支払いは 12306 または Trip.com で行います（Go2China 内では行いません）。",
                ru: "Бронирование и оплата проходят на 12306 или Trip.com, не в Go2China.",
                es: "La reserva y el pago se realizan en 12306 o Trip.com, no en Go2China.",
                ko: "예약과 결제는 Go2China가 아닌 12306 또는 Trip.com에서 진행됩니다.",
                de: "Buchung und Zahlung erfolgen auf 12306 oder Trip.com, nicht in Go2China."
            )
        case .flight:
            LioTripLocaleCopy.pick(
                language,
                en: "Booking and payment happen on Trip.com, not in Go2China.",
                zh: "预订和付款在 Trip.com 完成，不在 Go2China 内进行。",
                fr: "La réservation et le paiement se font sur Trip.com, pas dans Go2China.",
                ja: "予約と支払いは Trip.com で行います（Go2China 内では行いません）。",
                ru: "Бронирование и оплата проходят на Trip.com, не в Go2China.",
                es: "La reserva y el pago se realizan en Trip.com, no en Go2China.",
                ko: "예약과 결제는 Go2China가 아닌 Trip.com에서 진행됩니다.",
                de: "Buchung und Zahlung erfolgen auf Trip.com, nicht in Go2China."
            )
        case .bus:
            LioTripLocaleCopy.pick(
                language,
                en: "Tickets are bought and paid for at the bus station, not in Go2China.",
                zh: "购票和付款在客运站完成，不在 Go2China 内进行。",
                fr: "Les billets s’achètent et se paient à la gare routière, pas dans Go2China.",
                ja: "乗車券の購入と支払いはバスターミナルで行います（Go2China 内では行いません）。",
                ru: "Билеты покупаются и оплачиваются на автовокзале, не в Go2China.",
                es: "Los billetes se compran y se pagan en la estación de autobuses, no en Go2China.",
                ko: "승차권 구매와 결제는 Go2China가 아닌 버스 터미널에서 진행됩니다.",
                de: "Tickets werden am Busbahnhof gekauft und bezahlt, nicht in Go2China."
            )
        case nil:
            LioTripLocaleCopy.pick(
                language,
                en: "Booking and payment happen on 12306, Trip.com or at the station, not in Go2China.",
                zh: "预订和付款在 12306、Trip.com 或车站完成，不在 Go2China 内进行。",
                fr: "La réservation et le paiement se font sur 12306, Trip.com ou en gare, pas dans Go2China.",
                ja: "予約と支払いは 12306・Trip.com または駅で行います（Go2China 内では行いません）。",
                ru: "Бронирование и оплата проходят на 12306, Trip.com или на вокзале, не в Go2China.",
                es: "La reserva y el pago se realizan en 12306, Trip.com o en la estación, no en Go2China.",
                ko: "예약과 결제는 Go2China가 아닌 12306, Trip.com 또는 역에서 진행됩니다.",
                de: "Buchung und Zahlung erfolgen auf 12306, Trip.com oder am Bahnhof, nicht in Go2China."
            )
        }
    }
}

/// Plain public pages (no affiliate tag; that would need JT's approval, #1518).
enum LioTransportLinks {
    static func booking(_ mode: LioTransportMode, query: LioTransportQuery,
                        language: LioLanguage) -> [LioTransportBookingLink] {
        switch mode {
        case .rail:
            let official = language == .chinese ? "https://www.12306.cn/index/" : "https://www.12306.cn/en/index.html"
            let (origin, destination) = (query.from.railSlug, query.to.railSlug)
            let route = "https://www.trip.com/trains/china/route/\(origin)-to-\(destination)/"
            return [LioTransportBookingLink(provider: .railway12306, url: URL(string: official)!),
                    LioTransportBookingLink(provider: .tripCom, url: URL(string: route)!)]
        case .flight:
            var components = URLComponents(string: "https://www.trip.com/flights/showfarefirst")!
            components.queryItems = [
                URLQueryItem(name: "dcity", value: query.from.flightCityCode.lowercased()),
                URLQueryItem(name: "acity", value: query.to.flightCityCode.lowercased()),
                URLQueryItem(name: "ddate", value: query.day),
                URLQueryItem(name: "triptype", value: "ow"),
                URLQueryItem(name: "class", value: "y"),
                URLQueryItem(name: "quantity", value: "1"),
            ]
            return [LioTransportBookingLink(provider: .tripCom, url: components.url!)]
        case .bus:
            return []
        }
    }

    /// L1-attributed transport links via `LioAffiliateLinkBuilder`.
    /// 12306 remains strictly official (`isOfficial = true`, never tagged); Trip.com downgrades safely
    /// to unmodified public pages when no affiliate ID is configured.
    static func affiliateBooking(
        _ mode: LioTransportMode,
        query: LioTransportQuery,
        language: LioLanguage,
        config: LioAffiliateConfig = .fromBundle(),
        subID: String? = nil
    ) -> [LioAffiliateLinkResult] {
        booking(mode, query: query, language: language).compactMap { link in
            LioAffiliateLinkBuilder.buildTransportLink(link, mode: mode, config: config, subID: subID)
        }
    }
}

enum LioTransportFormat {
    static func duration(_ minutes: Int, _ language: LioLanguage) -> String {
        let hours = minutes / 60
        let rest = minutes % 60
        switch (hours, rest) {
        case (0, _):
            return LioTripLocaleCopy.pick(
                language,
                en: "\(rest)m",
                zh: "\(rest)分",
                fr: "\(rest) min",
                ja: "\(rest)分",
                ru: "\(rest) мин",
                es: "\(rest) min",
                ko: "\(rest)분",
                de: "\(rest) Min."
            )
        case (_, 0):
            return LioTripLocaleCopy.pick(
                language,
                en: "\(hours)h",
                zh: "\(hours)小时",
                fr: "\(hours) h",
                ja: "\(hours)時間",
                ru: "\(hours) ч",
                es: "\(hours) h",
                ko: "\(hours)시간",
                de: "\(hours) Std."
            )
        default:
            return LioTripLocaleCopy.pick(
                language,
                en: "\(hours)h \(rest)m",
                zh: "\(hours)小时\(rest)分",
                fr: "\(hours) h \(rest) min",
                ja: "\(hours)時間\(rest)分",
                ru: "\(hours) ч \(rest) мин",
                es: "\(hours) h \(rest) min",
                ko: "\(hours)시간 \(rest)분",
                de: "\(hours) Std. \(rest) Min."
            )
        }
    }

    static func price(_ minor: Int) -> String {
        let yuan = minor / 100
        let fen = minor % 100
        if fen == 0 { return "¥\(yuan)" }
        if fen % 10 == 0 { return "¥\(yuan).\(fen / 10)" }
        return "¥\(yuan)." + String(format: "%02d", fen)
    }

    static func arrival(_ option: LioTransportOption, _ language: LioLanguage) -> String {
        let offset = option.arrivalDayOffset
        return offset > 0 ? "\(option.arriveTime) +\(offset)" : option.arriveTime
    }

    /// What VoiceOver reads for the arrival: the day change in words rather than "+1".
    static func arrivalSpoken(_ option: LioTransportOption, _ language: LioLanguage) -> String {
        let time = option.arriveTime
        switch option.arrivalDayOffset {
        case 0:
            return LioTripLocaleCopy.pick(
                language,
                en: "Arrives \(time)",
                zh: "\(time) 到达",
                fr: "Arrivée à \(time)",
                ja: "\(time) 着",
                ru: "Прибытие в \(time)",
                es: "Llega a las \(time)",
                ko: "\(time) 도착",
                de: "Ankunft \(time) Uhr"
            )
        case 1:
            return LioTripLocaleCopy.pick(
                language,
                en: "Arrives \(time) the next day",
                zh: "次日 \(time) 到达",
                fr: "Arrivée à \(time) le lendemain",
                ja: "翌日 \(time) 着",
                ru: "Прибытие в \(time) на следующий день",
                es: "Llega a las \(time) del día siguiente",
                ko: "다음 날 \(time) 도착",
                de: "Ankunft \(time) Uhr am nächsten Tag"
            )
        case let days:
            let span = LioTripLocaleCopy.days(days, language)
            return LioTripLocaleCopy.pick(
                language,
                en: "Arrives \(time), \(span) later",
                zh: "\(days) 天后 \(time) 到达",
                fr: "Arrivée à \(time), \(span) plus tard",
                ja: "\(span)後 \(time) 着",
                ru: "Прибытие в \(time), через \(span)",
                es: "Llega a las \(time), \(span) después",
                ko: "\(span) 뒤 \(time) 도착",
                de: "Ankunft \(time) Uhr, \(span) später"
            )
        }
    }

    static func from(_ minor: Int, _ language: LioLanguage) -> String {
        let formatted = price(minor)
        return LioTripLocaleCopy.pick(
            language,
            en: "from \(formatted)",
            zh: "\(formatted) 起",
            fr: "dès \(formatted)",
            ja: "\(formatted)〜",
            ru: "от \(formatted)",
            es: "desde \(formatted)",
            ko: "\(formatted)부터",
            de: "ab \(formatted)"
        )
    }
}

extension LioTransportService {
    /// The service for this build, or `nil` to hide the tool. Off unless Info.plist sets
    /// `G2CTransportEnabled = YES` (JT decides when); Debug can show sample data with `--lio-transport-preview`.
    /// With the TRANSPORT.1 relay (#1521) the page shows real trains and flights; without it, the guide only.
    static func fromBuild(arguments: [String] = ProcessInfo.processInfo.arguments,
                          info: [String: Any]? = Bundle.main.infoDictionary,
                          relay: LioTransportRelayClient? = nil) -> LioTransportService? {
        #if DEBUG
        if arguments.contains("--lio-transport-preview") { return .preview }
        #endif
        guard info?["G2CTransportEnabled"] as? String == "YES" else { return nil }
        return LioTransportService.guideOnly.upgraded(with: relay)
    }
}
