import Foundation
import SwiftUI
#if os(iOS)
import UIKit
#endif

/// A tool's stable name (#1724). The raw value is what routes and links carry, and the card's accessibility
/// identifier is `lio.tools.<raw value>`. Tools are declared once, in `LioToolRegistry.entries`.
struct LioTool: Hashable, Sendable, RawRepresentable, CaseIterable {
    let rawValue: String

    init(rawValue: String) { self.rawValue = rawValue }
    init(_ rawValue: String) { self.rawValue = rawValue }

    /// Every registered tool, in card order.
    static var allCases: [LioTool] { LioToolRegistry.entries.map(\.tool) }

    // The tools the rest of the app refers to by name. A new tool does not need a constant here.
    static let returnHotel = LioTool("return-hotel")
    static let arrival = LioTool("arrival")
    static let localSupport = LioTool("local-support")
    static let taxi = LioTool("taxi")
    static let hotels = LioTool("hotels")
    static let roadbook = LioTool("roadbook")
    static let transport = LioTool("transport")
    static let attractionBooking = LioTool("attraction-booking")
    static let menuOrder = LioTool("menu-order")
    static let nearby = LioTool("nearby")
    static let currency = LioTool("currency")
    static let metro = LioTool("metro-guide")
    static let payment = LioTool("payment-guide")
    static let translation = LioTool("translation")
    /// #1796: behind `G2CFaceToFaceEnabled`, off unless the build says YES.
    static let faceToFace = LioTool("face-to-face")
    static let reminders = LioTool("reminders")
    static let showCards = LioTool("show-cards")
    // #1980: three hubs and the essentials page. They are cards; the tools behind them stay routable.
    static let eatPlay = LioTool("eat-play")
    static let convenience = LioTool("convenience")
    static let money = LioTool("money")
    // Wave 1 (W1-INTEGRATE): registered as `.routeOnly` opening `LioScanHostView` and `LioPicksView`.
    static let scan = LioTool("scan")
    static let picks = LioTool("picks")
    // Build 111-A (#B05 China Sim): free offline 5-minute China survival sandbox mounted in Travel Essentials.
    static let chinaSim = LioTool("china-sim")
    // WP-09 (EX-01 / RT-24): 20-city offline GPS City Audio Guide mounted in Travel Essentials (always visible).
    static let audioGuide = LioTool("audio-guide")

    private var entry: LioToolEntry? {
        if self == .chinaSim { return LioToolRegistry.chinaSimEntry }
        if self == .audioGuide { return LioToolRegistry.audioGuideEntry }
        return LioToolRegistry.entry(for: self)
    }

    var identifier: String { "lio.tools." + rawValue }
    var symbol: String { entry?.symbol ?? "square.grid.2x2" }
    func name(_ language: LioLanguage) -> String {
        switch self {
        case .arrival: return LioNaming.arrivalDay.text(language)
        default: return entry.map { $0.name.text(language) } ?? rawValue
        }
    }
    /// One short sentence under the name; kept to two lines at the default text size.
    func summary(_ language: LioLanguage) -> String { entry.map { $0.summary.text(language) } ?? "" }

    func accessibilityLabel(_ language: LioLanguage) -> String {
        name(language)
            + language.pick(en: ", ", zh: "，", fr: ", ", ja: "、", ru: ", ", es: ", ", ko: ", ", de: ", ")
            + summary(language)
    }
}

/// One tool, declared in one place (#1724): its card, when it is shown, which route parameters it takes and the
/// page it opens. Adding a tool is adding one entry to `LioToolRegistry.entries`; the Tools tab, routes and links
/// pick it up from there. `LioHome` and the tab container do not change.
struct LioToolEntry: Sendable {
    struct Words: Sendable {
        let en: String
        let zh: String
        let fr: String
        let ja: String
        let ru: String
        let es: String
        let ko: String
        let de: String

        init(en: String, zh: String, fr: String, ja: String, ru: String, es: String, ko: String, de: String) {
            self.en = en
            self.zh = zh
            self.fr = fr
            self.ja = ja
            self.ru = ru
            self.es = es
            self.ko = ko
            self.de = de
        }

        init(en: String, zh: String) {
            self.init(en: en, zh: zh, fr: en, ja: en, ru: en, es: en, ko: en, de: en)
        }

        func text(_ language: LioLanguage) -> String {
            language.pick(en: en, zh: zh, fr: fr, ja: ja, ru: ru, es: es, ko: ko, de: de)
        }
    }

    /// When the card is shown.
    enum Gate: Sendable {
        /// Always.
        case always
        /// One of the switches tools had before the registry (`LioToolCatalog.Availability`'s named fields).
        case availability(@Sendable (LioToolCatalog.Availability) -> Bool)
        /// Only when this build's Info.plist sets the key to YES (Debug: or `--lio-tool-preview <raw value>`),
        /// and `requires` (if any) says the services it needs are there.
        case build(infoKey: String, requires: (@MainActor @Sendable (LioToolContext) -> Bool)? = nil)
        /// A hub (#1980): shown when at least one of these tools is.
        case anyOf([LioTool])
    }

    /// Where the entry appears (#1980). Every entry stays registered, so routes, links and the answer buttons'
    /// tool ids keep working; only `.card` entries are cards on the Tools tab.
    enum Placement: Sendable {
        /// A card on the Tools tab.
        case card
        /// Opened only by a route: from a hub page, the trip tab, a chat answer or a link.
        case routeOnly
    }

    typealias Page = @MainActor @Sendable (LioToolContext, LioRoute) -> AnyView

    let tool: LioTool
    let symbol: String
    let name: Words
    let summary: Words
    let gate: Gate
    let placement: Placement
    /// Route parameters this tool reads; any other key in a route or link is dropped.
    let parameters: Set<String>
    let page: Page

    init<Content: View>(_ tool: LioTool, symbol: String, name: Words,
                        summary: Words, gate: Gate = .always, placement: Placement = .card,
                        parameters: Set<String> = [],
                        @ViewBuilder page: @escaping @MainActor @Sendable (LioToolContext, LioRoute) -> Content) {
        self.tool = tool
        self.symbol = symbol
        self.name = name
        self.summary = summary
        self.gate = gate
        self.placement = placement
        self.parameters = parameters
        self.page = { context, route in AnyView(page(context, route)) }
    }

    init<Content: View>(_ tool: LioTool, symbol: String, name: (en: String, zh: String),
                        summary: (en: String, zh: String), gate: Gate = .always, placement: Placement = .card,
                        parameters: Set<String> = [],
                        @ViewBuilder page: @escaping @MainActor @Sendable (LioToolContext, LioRoute) -> Content) {
        self.init(tool, symbol: symbol, name: Words(en: name.en, zh: name.zh),
                  summary: Words(en: summary.en, zh: summary.zh), gate: gate, placement: placement,
                  parameters: parameters, page: page)
    }
}

/// What a tool page may use (#1724): the language, the session and the services this build has. Services added
/// for new tools go in `services` (set by the host with `.lioToolServices(_:)`), so the tab container and
/// `LioHome` do not need a new parameter for each one.
@MainActor struct LioToolContext {
    var language: LioLanguage
    var services = LioToolServices()
    /// Toolkit top-bar selected city propagated to Picks, Nearby, Metro, and Transport when routes omit `city`.
    var defaultCity: String? = nil
    /// Info.plist values, read through here so tests can supply their own.
    var info: @MainActor (String) -> Any? = { Bundle.main.object(forInfoDictionaryKey: $0) }
    var arguments: [String] = ProcessInfo.processInfo.arguments
    #if os(iOS)
    var enabled = true
    /// #1747: false when the traveller turned AI processing off; tools that send content to the model show that instead.
    var aiProcessingAllowed = true
    var sessionIsCurrent: @MainActor () -> Bool = { true }
    var translationHistory: LioTranslationHistory?
    var translationRelay: LioRelayTranslationClient?
    var currencyRelay: LioCurrencyRelayClient?
    var taxiEntry: LioTaxiEntry?
    var nearbyService: LioNearbyService?
    var hotelFinder: LioHotelFinder?
    var roadbookDirectory: URL?
    var savedPlans: LioSavedPlansModel?
    var journeyStore: LioJourneyStore?
    var menuService: LioMenuService?
    #endif

    init(language: LioLanguage) { self.language = language }

    func infoFlag(_ key: String) -> Bool { info(key) as? String == "YES" }
}

/// Services for tools, keyed by type (#1724). The host adds a tool's client once; the tool's entry reads it.
public struct LioToolServices: Sendable {
    private var services: [ObjectIdentifier: any Sendable] = [:]

    public init() {}

    /// This set plus `service` (nothing changes when it is nil).
    public func with<Service: Sendable>(_ service: Service?) -> Self {
        guard let service else { return self }
        var copy = self
        copy.services[ObjectIdentifier(Service.self)] = service
        return copy
    }

    public func get<Service: Sendable>(_ type: Service.Type = Service.self) -> Service? {
        services[ObjectIdentifier(type)] as? Service
    }
}

private struct LioToolServicesKey: EnvironmentKey {
    static let defaultValue = LioToolServices()
}

extension EnvironmentValues {
    var lioToolServices: LioToolServices {
        get { self[LioToolServicesKey.self] }
        set { self[LioToolServicesKey.self] = newValue }
    }
}

public extension View {
    /// Services that registered tools read (#1724), from the signed-in host.
    func lioToolServices(_ services: LioToolServices) -> some View {
        environment(\.lioToolServices, services)
    }
}

enum LioToolRegistry {
    static func entry(for tool: LioTool, in entries: [LioToolEntry] = entries) -> LioToolEntry? {
        entries.first { $0.tool == tool }
    }

    /// Resolves the initial mode for `go2china://tool/scan?mode=...`, falling back safely to `.askLio`.
    static func scanInitialMode(for route: LioRoute) -> LioScanMode {
        LioScanMode(routeParameter: route["mode"]) ?? .askLio
    }

    /// Resolves the category and normalized city for `go2china://tool/picks?category=...&city=...`,
    /// falling back safely to `.forYou` and treating blank cities as `nil`.
    static func picksDestination(for route: LioRoute) -> (category: LioPicksCategory, city: String?) {
        let category = LioPicksCategory(queryValue: route["category"]) ?? .forYou
        let trimmed = route["city"]?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return (category, (trimmed?.isEmpty == false) ? trimmed : nil)
    }

    /// Resolved launch destination for the Taxi tool (RT-16).
    struct TaxiLaunchTarget: Equatable, Sendable {
        let destination: LioTaxiPlace?
        let opensDestinationPicker: Bool
        let initialSearch: String
    }

    /// RT-16 hard guard: when a taxi route specifies an explicit `destination` parameter without usable
    /// coordinates, NEVER fall back to `fallbackHotel` (`profile.taxiDestination`). Instead open the
    /// destination search prefilled with that plain place name so the user confirms the real address.
    /// A blank taxi route (no explicit `destination`) still keeps `fallbackHotel` (#1739).
    static func taxiLaunchTarget(
        route: LioRoute,
        fallbackHotel: LioTaxiPlace?
    ) -> TaxiLaunchTarget {
        if let resolved = LioTaxiPlace(route: route) {
            return TaxiLaunchTarget(destination: resolved, opensDestinationPicker: false, initialSearch: "")
        }
        if let explicitDestination = route["destination"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !explicitDestination.isEmpty {
            return TaxiLaunchTarget(
                destination: nil,
                opensDestinationPicker: true,
                initialSearch: explicitDestination
            )
        }
        return TaxiLaunchTarget(destination: fallbackHotel, opensDestinationPicker: false, initialSearch: "")
    }

    /// Build 111-A (#B05 China Sim): dedicated registry entry kept alongside `entries` so the
    /// core 22-tool grid contract stays intact while Toolkit Essentials mounts the free 5-min sandbox.
    static let chinaSimEntry = LioToolEntry(
        .chinaSim,
        symbol: "flag.checkered",
        name: .init(
            en: "China Sim",
            zh: "5分钟中国模拟",
            fr: "China Sim",
            ja: "5分中国シミュレーター",
            ru: "China Sim",
            es: "China Sim",
            ko: "5분 중국 시뮬레이터",
            de: "China Sim"
        ),
        summary: .init(
            en: "5-min survival drill · Free",
            zh: "5关行前免费沙盒演练",
            fr: "Entraînement 5 min · Gratuit",
            ja: "5分間の無料事前練習",
            ru: "5-мин тренировка · Бесплатно",
            es: "Ensayo de 5 min · Gratis",
            ko: "5분 무료 사전 리허설",
            de: "5-Min.-Training · Kostenlos"
        ),
        placement: .routeOnly
    ) { context, _ in
        #if os(iOS)
        LioChinaSimView(language: context.language)
        #endif
    }

    /// WP-09 (EX-01 / RT-24): dedicated registry entry for the 20-city offline GPS City Audio Guide,
    /// mounted unconditionally in Travel Essentials (including App Store Release) to legally support
    /// `UIBackgroundModes: audio` under Apple Guideline 2.5.4 while preserving the 22-tool grid contract.
    static let audioGuideEntry = LioToolEntry(
        .audioGuide,
        symbol: "headphones",
        name: .init(
            en: "Audio Guides",
            zh: "城市语音导览",
            fr: "Audioguides",
            ja: "音声ガイド",
            ru: "Аудиогиды",
            es: "Audioguías",
            ko: "음성 가이드",
            de: "Audioguides"
        ),
        summary: .init(
            en: "20 cities · Offline GPS voice",
            zh: "20城离线GPS景点讲解",
            fr: "20 villes · GPS vocal hors ligne",
            ja: "20都市・オフラインGPS解説",
            ru: "20 городов · Офлайн GPS-гид",
            es: "20 ciudades · GPS de voz offline",
            ko: "20개 도시 · 오프라인 GPS 해설",
            de: "20 Städte · Offline-GPS-Audio"
        ),
        gate: .always,
        placement: .routeOnly,
        parameters: ["city"]
    ) { context, route in
        #if os(iOS)
        LioAudioGuideView(
            language: context.language,
            initialCity: LioAudioGuideCity.resolve(cityID: route["city"] ?? context.defaultCity)
        )
        #endif
    }

    /// Every tool, in card order. One entry per tool; this is the only place a tool is declared.
    static let entries: [LioToolEntry] = [
        // #1742: one tool for everything shown to someone. It took over the Phrase Cards card and slot; phrases and
        // help cards are always there, the cards with the traveller's details follow `G2CShowCardEnabled`.
        // `section=business` lands on the Business section (#1765: the trip home's meeting item).
        LioToolEntry(.showCards, symbol: "person.text.rectangle",
                     name: .init(
                        en: "Show Cards",
                        zh: "出示卡",
                        fr: "Cartes à montrer",
                        ja: "提示カード",
                        ru: "Карточки",
                        es: "Tarjetas",
                        ko: "제시 카드",
                        de: "Zeigekarten"
                     ),
                     summary: .init(
                        en: "Phrases and help cards in large Chinese",
                        zh: "常用语和求助，给对方看",
                        fr: "Phrases et cartes d’aide en grand chinois",
                        ja: "大きな中国語のフレーズと助けカード",
                        ru: "Фразы и карточки помощи крупным шрифтом",
                        es: "Frases y tarjetas de ayuda en chino grande",
                        ko: "큰 중국어 회화와 도움 카드",
                        de: "Sätze und Hilfekarten in großem Chinesisch"
                     ),
                     parameters: [LioShowCardSection.routeKey]) { context, route in
            #if os(iOS)
            LioShowCardTool.page(language: context.language, roadbookDirectory: context.roadbookDirectory,
                                 isCurrent: context.sessionIsCurrent, section: LioShowCardSection(route: route),
                                 hotelContext: context.stayHotelContext)
            #endif
        },
        LioToolEntry(.translation, symbol: "bubble.left.and.text.bubble.right",
                     name: .init(
                        en: "Translation",
                        zh: "翻译",
                        fr: "Traduction",
                        ja: "翻訳",
                        ru: "Перевод",
                        es: "Traducción",
                        ko: "번역",
                        de: "Übersetzung"
                     ),
                     summary: .init(
                        en: "Type, speak or snap a photo",
                        zh: "打字、说话或拍照翻译",
                        fr: "Écrire, parler ou prendre une photo",
                        ja: "入力・音声・写真で翻訳",
                        ru: "Текст, голос или фото",
                        es: "Escribe, habla o haz una foto",
                        ko: "입력·음성·사진 번역",
                        de: "Tippen, sprechen oder fotografieren"
                     )) { context, _ in
            #if os(iOS)
            context.translationPage()
            #endif
        },
        // #1796: two people, one phone, each hearing the other in their own language.
        LioToolEntry(.faceToFace, symbol: "person.2.wave.2",
                     name: .init(
                        en: "Face to Face",
                        zh: "面对面翻译",
                        fr: "Face à face",
                        ja: "対面通訳",
                        ru: "Лицом к лицу",
                        es: "Cara a cara",
                        ko: "대면 통역",
                        de: "Gesprächsmodus"
                     ),
                     summary: .init(
                        en: "Take turns; each hears their own language",
                        zh: "轮流说话，各听各的语言",
                        fr: "Chacun parle à son tour dans sa langue",
                        ja: "交互に話して自分の言語で聞けます",
                        ru: "Говорите по очереди на своём языке",
                        es: "Hablad por turnos en vuestro idioma",
                        ko: "번갈아 말하면 각자 언어로 들어요",
                        de: "Abwechselnd sprechen in der eigenen Sprache"
                     ),
                     gate: .build(infoKey: LioFaceToFaceFeature.infoKey, requires: { context in
            #if os(iOS)
            context.translationRelay != nil
            #else
            false
            #endif
        })) { context, _ in
            #if os(iOS)
            if context.aiProcessingAllowed {
                LioFaceToFaceView(language: context.language, history: context.translationHistory,
                                  enabled: context.enabled, isCurrent: {
                    UIApplication.shared.applicationState != .background && context.sessionIsCurrent()
                }, relay: context.translationRelay)
            } else {
                LioAIOffNotice(language: context.language)
            }
            #endif
        },
        LioToolEntry(.taxi, symbol: "car.fill",
                     name: .init(
                        en: LioRideFeature.english("Ride"),
                        zh: "打车",
                        fr: "Taxi",
                        ja: "タクシー",
                        ru: "Такси",
                        es: "Taxi",
                        ko: "택시",
                        de: "Taxi"
                     ),
                     summary: .init(
                        en: "Find a place and open DiDi",
                        zh: "搜地点，用滴滴打车",
                        fr: "Chercher un lieu et ouvrir DiDi",
                        ja: "行き先を探して DiDi を開く",
                        ru: "Найдите адрес и откройте DiDi",
                        es: "Busca un lugar y abre DiDi",
                        ko: "장소를 찾아 DiDi 열기",
                        de: "Ort finden und DiDi öffnen"
                     ),
                     gate: .availability { $0.taxi }, parameters: LioTaxiPlace.routeParameters) { context, route in
            #if os(iOS)
            if let taxiEntry = context.taxiEntry {
                let target = LioToolRegistry.taxiLaunchTarget(
                    route: route,
                    fallbackHotel: context.travelProfile().profile.taxiDestination
                )
                LioTaxiView(language: context.language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                            // RT-16: an explicit route destination without coordinates opens address search instead
                            // of silently falling back to My Hotel; blank taxi launch keeps My Hotel (#1739).
                            recentStore: taxiEntry.recentStore,
                            destination: target.destination,
                            opensDestinationPicker: target.opensDestinationPicker,
                            initialSearch: target.initialSearch)
            }
            #endif
        },
        LioToolEntry(.metro, symbol: "tram.fill",
                     name: .init(
                        en: "Metro",
                        zh: "地铁",
                        fr: "Métro",
                        ja: "地下鉄",
                        ru: "Метро",
                        es: "Metro",
                        ko: "지하철",
                        de: "U-Bahn"
                     ),
                     summary: .init(
                        en: "Interactive line maps by city",
                        zh: "各城市可交互线路图",
                        fr: "Plans interactifs par ville",
                        ja: "都市別のインタラクティブ路線図",
                        ru: "Интерактивные схемы по городам",
                        es: "Mapas interactivos por ciudad",
                        ko: "도시별 인터랙티브 노선도",
                        de: "Interaktive Linienpläne nach Stadt"
                     )) { context, _ in
            #if os(iOS)
            LioMetroGuideView(language: context.language, defaultCity: context.defaultCity)
            #endif
        },
        LioToolEntry(.transport, symbol: "train.side.front.car",
                     name: .init(
                        en: "Transport",
                        zh: "大交通",
                        fr: "Transport",
                        ja: "長距離移動",
                        ru: "Транспорт",
                        es: "Transporte",
                        ko: "교통",
                        de: "Fernverkehr"
                     ),
                     summary: .init(
                        en: "Flights, trains, airports and stations",
                        zh: "航班车次、机场车站",
                        fr: "Vols, trains, aéroports et gares",
                        ja: "航空便・鉄道・空港・駅",
                        ru: "Рейсы, поезда, аэропорты и вокзалы",
                        es: "Vuelos, trenes, aeropuertos y estaciones",
                        ko: "항공편·열차·공항·기차역",
                        de: "Flüge, Züge, Flughäfen und Bahnhöfe"
                     ),
                     gate: .availability { $0.transport },
                     parameters: ["from", "to", "tab", "flight", "train"]) { context, route in
            #if os(iOS)
            if let service = LioTransportService.fromBuild() {
                let (profile, today) = context.travelProfile()
                let trip = profile.transport(routeFrom: route["from"], routeTo: route["to"], today: today)
                let preferredCity = route["from"] == nil ? context.defaultCity : nil
                LioBigTransportView(language: context.language, service: service, from: trip.from, to: trip.to,
                                    date: trip.date, tab: route["tab"], flight: route["flight"], train: route["train"],
                                    defaultCity: preferredCity)
            }
            #endif
        },
        // DEC-01: Stay lives inside `Lio's Picks → Hotels`; keep `hotels` registered as `.routeOnly` for legacy deep links.
        LioToolEntry(.hotels, symbol: "bed.double",
                     name: .init(
                        en: "Stay",
                        zh: "住",
                        fr: "Séjour",
                        ja: "宿泊",
                        ru: "Отели",
                        es: "Alojamiento",
                        ko: "숙소",
                        de: "Übernachten"
                     ),
                     summary: .init(
                        en: "Find hotels by city and dates",
                        zh: "按城市和日期找酒店",
                        fr: "Trouver un hôtel par ville et dates",
                        ja: "都市と日程でホテルを探す",
                        ru: "Поиск отелей по городу и датам",
                        es: "Busca hoteles por ciudad y fechas",
                        ko: "도시와 날짜로 호텔 찾기",
                        de: "Hotels nach Stadt und Datum finden"
                     ),
                     gate: .availability { $0.hotels }, placement: .routeOnly, parameters: ["city"]) { context, route in
            #if os(iOS)
            context.hotelPage(route: route)
            #endif
        },
        // #1980: eat, drink and play in one card: nearby places, sight bookings and the menu helper.
        LioToolEntry(.eatPlay, symbol: "fork.knife.circle",
                     name: .init(
                        en: "Eat & Play",
                        zh: "吃喝玩",
                        fr: "Sorties & repas",
                        ja: "グルメ・観光",
                        ru: "Еда и досуг",
                        es: "Comer y visitar",
                        ko: "맛집·관광",
                        de: "Essen & Erleben"
                     ),
                     summary: .init(
                        en: "Nearby spots, sight bookings, menus",
                        zh: "身边去处、预约、点餐",
                        fr: "Lieux proches, billets et menus",
                        ja: "周辺スポット・予約・メニュー",
                        ru: "Места рядом, билеты и меню",
                        es: "Lugares cercanos, reservas y menús",
                        ko: "주변 장소·명소 예약·메뉴",
                        de: "Orte in der Nähe, Tickets und Menüs"
                     ),
                     gate: .anyOf([.nearby, .attractionBooking, .menuOrder])) { context, _ in
            #if os(iOS)
            LioToolHubView(language: context.language, title: LioTool.eatPlay.name(context.language),
                           rows: LioToolHubView.rows([.nearby, .attractionBooking, .menuOrder], in: context))
            #endif
        },
        // #1980: "Nearby Essentials" renamed; the same search, essentials only (ATM, pharmacy, toilet, luggage).
        LioToolEntry(.convenience, symbol: "cross.case",
                     name: .init(
                        en: "Nearby Essentials",
                        zh: "附近便利",
                        fr: "Services proches",
                        ja: "周辺の便利施設",
                        ru: "Важное рядом",
                        es: "Esenciales cerca",
                        ko: "주변 편의시설",
                        de: "Wichtiges in der Nähe"
                     ),
                     summary: .init(
                        en: "ATM, pharmacy, toilets, luggage",
                        zh: "取款、药房、厕所、寄存",
                        fr: "Distributeur, pharmacie, toilettes, bagages",
                        ja: "ATM・薬局・トイレ・荷物預かり",
                        ru: "Банкомат, аптека, туалет, багаж",
                        es: "Cajero, farmacia, aseos y equipaje",
                        ko: "ATM·약국·화장실·짐 보관",
                        de: "Geldautomat, Apotheke, WC, Gepäck"
                     ),
                     gate: .availability { $0.convenience }) { context, _ in
            #if os(iOS)
            if let nearbyService = context.nearbyService {
                LioNearbyView(language: context.language, service: nearbyService, group: .essentials)
            }
            #endif
        },
        // #1980: money in one card: the payment setup guide and the currency converter.
        LioToolEntry(.money, symbol: "yensign.circle",
                     name: .init(
                        en: "Money",
                        zh: "钱",
                        fr: "Argent",
                        ja: "お金・決済",
                        ru: "Деньги",
                        es: "Dinero",
                        ko: "결제·환율",
                        de: "Geld"
                     ),
                     summary: .init(
                        en: "Pay with Alipay, convert yuan",
                        zh: "支付开通、汇率换算",
                        fr: "Payer avec Alipay, convertir en yuans",
                        ja: "Alipay 設定と人民元換算",
                        ru: "Оплата через Alipay и курс юаня",
                        es: "Paga con Alipay y convierte yuanes",
                        ko: "Alipay 설정 및 위안화 환산",
                        de: "Mit Alipay zahlen, Yuan umrechnen"
                     ),
                     gate: .anyOf([.payment, .currency])) { context, _ in
            #if os(iOS)
            LioToolHubView(language: context.language, title: LioTool.money.name(context.language),
                           rows: LioToolHubView.rows([.payment, .currency], in: context))
            #endif
        },
        // Route-only (#1980): not cards. A hub, the trip tab, an answer button or a link opens them.
        LioToolEntry(.nearby, symbol: "mappin.and.ellipse",
                     name: .init(
                        en: "Nearby",
                        zh: "附近",
                        fr: "À proximité",
                        ja: "周辺",
                        ru: "Рядом",
                        es: "Cerca",
                        ko: "주변",
                        de: "In der Nähe"
                     ),
                     summary: .init(
                        en: "Food, sights and shops around you",
                        zh: "身边的美食和景点",
                        fr: "Restaurants, visites et boutiques autour",
                        ja: "周辺のグルメ・名所・お店",
                        ru: "Еда, места и магазины вокруг",
                        es: "Comida, visitas y tiendas cercanas",
                        ko: "주변 맛집·명소·상점",
                        de: "Essen, Sehenswertes und Läden"
                     ),
                     gate: .availability { $0.nearby }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            context.nearbyCatalogPage()
            #endif
        },
        LioToolEntry(.attractionBooking, symbol: "ticket",
                     name: .init(
                        en: "Sight Bookings",
                        zh: "景点预约",
                        fr: "Billets & visites",
                        ja: "名所予約",
                        ru: "Бронь билетов",
                        es: "Reservas",
                        ko: "명소 예약",
                        de: "Ticketbuchung"
                     ),
                     summary: .init(
                        en: "When tickets open, with reminders",
                        zh: "预约规则与放票提醒",
                        fr: "Ouverture des billets et rappels",
                        ja: "予約開始ルールとリマインダー",
                        ru: "Время старта продаж и напоминания",
                        es: "Cuándo abren las entradas y avisos",
                        ko: "예약 규정 및 티켓 오픈 알림",
                        de: "Ticketstart-Zeiten mit Erinnerungen"
                     ),
                     gate: .availability { $0.attractionBooking }, placement: .routeOnly, parameters: ["sight"]) { context, route in
            #if os(iOS)
            // A trip place (#1740) opens its sight's rule; otherwise the list, with this trip's city first (#1739).
            if let rule = LioAttractionBookingRule.rule(route: route) {
                LioAttractionBookingRouteDetail(rule: rule, language: context.language)
            } else {
                let (profile, today) = context.travelProfile()
                let booking = profile.attractionBooking(today: today)
                LioAttractionBookingView(language: context.language, tripCityZH: booking.cityZH, visit: booking.visit)
            }
            #endif
        },
        LioToolEntry(.menuOrder, symbol: "fork.knife",
                     name: .init(
                        en: "Menu Helper",
                        zh: "点餐",
                        fr: "Aide menu",
                        ja: "メニュー注文",
                        ru: "Меню",
                        es: "Ayuda de menú",
                        ko: "메뉴 주문",
                        de: "Menü-Hilfe"
                     ),
                     summary: .init(
                        en: "Snap a menu, order in Chinese",
                        zh: "拍菜单，用中文点菜",
                        fr: "Photographiez le menu et commandez en chinois",
                        ja: "メニューを撮って中国語で注文",
                        ru: "Сфотографируйте меню и закажите на китайском",
                        es: "Fotografía el menú y pide en chino",
                        ko: "메뉴판을 찍고 중국어로 주문",
                        de: "Menü fotografieren, auf Chinesisch bestellen"
                     ),
                     gate: .availability { $0.menuOrder }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            if !context.aiProcessingAllowed {
                LioAIOffNotice(language: context.language)
            } else if let menuService = context.menuService {
                LioMenuOrderView.inTools(context, service: menuService)
            }
            #endif
        },
        LioToolEntry(.payment, symbol: "wallet.pass",
                     name: .init(
                        en: "Payment setup guide",
                        zh: "支付开通指南",
                        fr: "Guide de paiement",
                        ja: "決済設定ガイド",
                        ru: "Настройка оплаты",
                        es: "Guía de pagos",
                        ko: "결제 설정 가이드",
                        de: "Zahlungs-Leitfaden"
                     ),
                     summary: .init(
                        en: "Set up Alipay and Weixin Pay",
                        zh: "开通支付宝和微信支付",
                        fr: "Configurer Alipay et Weixin Pay",
                        ja: "Alipay と Weixin Pay を設定",
                        ru: "Настройте Alipay и Weixin Pay",
                        es: "Configura Alipay y Weixin Pay",
                        ko: "Alipay와 Weixin Pay 설정",
                        de: "Alipay und Weixin Pay einrichten"
                     ), placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioPaymentGuideView(language: context.language)
            #endif
        },
        LioToolEntry(.currency, symbol: "yensign.circle",
                     name: .init(
                        en: "Currency Converter",
                        zh: "汇率换算",
                        fr: "Convertisseur",
                        ja: "通貨換算",
                        ru: "Конвертер валют",
                        es: "Conversor",
                        ko: "환율 계산기",
                        de: "Währungsrechner"
                     ),
                     summary: .init(
                        en: "Convert yuan at ECB reference rates",
                        zh: "人民币外币参考换算",
                        fr: "Convertir le yuan aux taux BCE",
                        ja: "ECB 参考レートで人民元を換算",
                        ru: "Перевод юаней по курсу ЕЦБ",
                        es: "Convierte yuanes con tasas del BCE",
                        ko: "ECB 기준 환율로 위안화 계산",
                        de: "Yuan zu EZB-Referenzkursen umrechnen"
                     ),
                     gate: .availability { $0.currency }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            if let currencyRelay = context.currencyRelay {
                LioCurrencyView(language: context.language, load: currencyRelay.load)
            }
            #endif
        },
        LioToolEntry(.returnHotel, symbol: "house.and.flag",
                     name: .init(
                        en: "Back to Hotel",
                        zh: "回酒店",
                        fr: "Retour hôtel",
                        ja: "ホテルへ戻る",
                        ru: "В отель",
                        es: "Volver al hotel",
                        ko: "호텔 복귀",
                        de: "Zurück zum Hotel"
                     ),
                     summary: .init(
                        en: LioRideFeature.english("Ride back, show cards for locals"),
                        zh: "打车回酒店、出示卡",
                        fr: "Taxi retour et cartes à montrer",
                        ja: "タクシーで戻る・提示カード",
                        ru: "Такси обратно и карточки показа",
                        es: "Vuelve en taxi con tarjetas locales",
                        ko: "택시로 복귀 및 현지 제시 카드",
                        de: "Rückfahrt und Zeigekarten vor Ort"
                     ),
                     gate: .availability { $0.returnHotel }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioReturnHotelTools.page(language: context.language, roadbookDirectory: context.roadbookDirectory,
                                     taxiEntry: context.taxiEntry, isCurrent: context.sessionIsCurrent,
                                     bindingContext: context.stayHotelContext)
            #endif
        },
        LioToolEntry(.arrival, symbol: "airplane.arrival",
                     name: .init(
                        en: "Arrival Mode",
                        zh: "落地模式",
                        fr: "Jour d’arrivée",
                        ja: "到着日モード",
                        ru: "День прибытия",
                        es: "Modo llegada",
                        ko: "도착일 모드",
                        de: "Ankunftsmodus"
                     ),
                     summary: .init(
                        en: "Your first hours in China, step by step",
                        zh: "落地首日要做的事",
                        fr: "Vos premières heures en Chine, étape par étape",
                        ja: "到着直後の手順をステップごとに案内",
                        ru: "Первые часы в Китае шаг за шагом",
                        es: "Tus primeras horas en China paso a paso",
                        ko: "중국 도착 첫날 할 일을 단계별로",
                        de: "Deine ersten Stunden in China Schritt für Schritt"
                     ),
                     gate: .availability { $0.arrival }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            let trip = context.arrivalTrip
            LioArrivalView(language: context.language, hotels: trip?.hotels ?? [], arrival: trip?.arrival)
                // #1741: the taxi step reads Back to Hotel's "my hotel" whenever stay-hotel storage access is enabled.
                .environment(\.lioReturnHotelStore, LioReturnHotelTools.storeForHotelSearch(
                    shown: LioReturnHotelTools.storageAccessEnabled, roadbookDirectory: context.roadbookDirectory,
                    isCurrent: context.sessionIsCurrent))
                .environment(\.lioStayHotelContext, context.stayHotelContext)
            #endif
        },
        LioToolEntry(.reminders, symbol: "bell.badge",
                     name: .init(
                        en: "Reminders",
                        zh: "提醒",
                        fr: "Rappels",
                        ja: "リマインダー",
                        ru: "Напоминания",
                        es: "Avisos",
                        ko: "알림",
                        de: "Erinnerungen"
                     ),
                     summary: .init(
                        en: "Time to leave, visa-free days",
                        zh: "该出发了、免签天数",
                        fr: "Heure de départ et jours sans visa",
                        ja: "出発時刻とビザ免除の日数",
                        ru: "Время выезда и дни без визы",
                        es: "Hora de salir y días sin visado",
                        ko: "출발 시각과 무비자 체류 일수",
                        de: "Abfahrtszeit und visafreie Tage"
                     ),
                     gate: .build(infoKey: LioReminderFeature.infoKey)) { context, _ in
            #if os(iOS)
            #if DEBUG
            if context.arguments.contains("--lio-reminders-sample") {
                LioRemindersView.sample(language: context.language)
            } else {
                LioRemindersView(language: context.language, profile: { context.travelProfile().profile })
            }
            #else
            LioRemindersView(language: context.language, profile: { context.travelProfile().profile })
            #endif
            #endif
        },
        LioToolEntry(.roadbook, symbol: "book.closed",
                     name: .init(
                        en: "Roadbook",
                        zh: "路书",
                        fr: "Carnet de route",
                        ja: "旅のしおり",
                        ru: "Путеводитель",
                        es: "Cuaderno de viaje",
                        ko: "여행 로드북",
                        de: "Reisehandbuch"
                     ),
                     summary: .init(
                        en: "Your trip day by day, offline",
                        zh: "按天离线看的旅行手册",
                        fr: "Votre voyage jour par jour, hors ligne",
                        ja: "日ごとの旅程をオフラインで確認",
                        ru: "Ваш маршрут по дням без сети",
                        es: "Tu viaje día a día sin conexión",
                        ko: "날짜별 여행 일정을 오프라인으로",
                        de: "Deine Reise Tag für Tag offline"
                     ),
                     gate: .availability { $0.roadbook }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioRoadbookLibraryView(language: context.language, store: context.roadbookStore,
                                   candidates: context.roadbookCandidates, savedPlans: context.savedPlans,
                                   canvasStore: context.roadbookCanvasStore)
            #endif
        },
        LioToolEntry(.localSupport, symbol: "lifepreserver",
                     name: .init(
                        en: "Local Support",
                        zh: "本地协助",
                        fr: "Aide locale",
                        ja: "現地サポート",
                        ru: "Помощь на месте",
                        es: "Ayuda local",
                        ko: "현지 지원",
                        de: "Hilfe vor Ort"
                     ),
                     summary: .init(
                        en: "Emergency numbers, embassies, help cards",
                        zh: "急救、使领馆和求助卡",
                        fr: "Numéros d’urgence, ambassades et cartes d’aide",
                        ja: "緊急連絡先・大使館・助けカード",
                        ru: "Экстренные номера, посольства и карточки",
                        es: "Emergencias, embajadas y tarjetas de ayuda",
                        ko: "긴급 번호·대사관·도움 카드",
                        de: "Notrufe, Botschaften und Hilfekarten"
                     ), placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioLocalSupportView(language: context.language, directory: try? LocalSupportDirectory.bundled())
            #endif
        },
        // Wave 1 (W1-INTEGRATE): dedicated screens for unified Scan and Lio's Picks.
        LioToolEntry(.scan, symbol: "viewfinder",
                     name: .init(
                        en: "Scan",
                        zh: "扫一扫",
                        fr: "Scanner",
                        ja: "スキャン",
                        ru: "Скан",
                        es: "Escanear",
                        ko: "스캔",
                        de: "Scannen"
                     ),
                     summary: .init(
                        en: "Ask, read menus, or check items",
                        zh: "拍菜单、识商品或提问",
                        fr: "Demander, lire un menu ou vérifier un article",
                        ja: "メニュー読み取り・商品確認・質問",
                        ru: "Спросить, прочесть меню или товар",
                        es: "Pregunta, lee menús o revisa artículos",
                        ko: "메뉴 읽기·상품 확인·질문하기",
                        de: "Fragen, Menüs lesen oder Artikel prüfen"
                     ),
                     placement: .routeOnly, parameters: ["mode"]) { context, route in
            #if os(iOS)
            context.scanPage(route: route)
            #endif
        },
        LioToolEntry(.picks, symbol: "sparkles",
                     name: .init(
                        en: "Lio's Picks",
                        zh: "Lio 精选",
                        fr: "Sélection Lio",
                        ja: "Lio おすすめ",
                        ru: "Выбор Lio",
                        es: "Selección Lio",
                        ko: "Lio 추천",
                        de: "Lios Tipps"
                     ),
                     summary: .init(
                        en: "Curated hotels, food and sights",
                        zh: "精选酒店、美食与景点",
                        fr: "Hôtels, tables et visites choisis",
                        ja: "厳選ホテル・グルメ・名所",
                        ru: "Отели, еда и интересные места",
                        es: "Hoteles, comida y visitas elegidas",
                        ko: "엄선한 호텔·맛집·명소",
                        de: "Ausgewählte Hotels, Essen und Orte"
                     ),
                     placement: .routeOnly, parameters: ["category", "city"]) { context, route in
            #if os(iOS)
            context.picksPage(route: route)
            #endif
        },
    ]
}

extension LioToolContext {
    /// Which gated tools this build shows (#1724): the switches tools had before the registry, then each
    /// `.build` entry's own Info.plist key and services.
    func availability(entries: [LioToolEntry] = LioToolRegistry.entries) -> LioToolCatalog.Availability {
        var available = LioToolCatalog.Availability()
        available.roadbook = LioRoadbookFeature.shownInQuickAccess(roadbookInfo: info("G2CRoadbookEnabled"))
        #if os(iOS)
        available.taxi = taxiEntry != nil
        available.currency = currencyRelay != nil
        available.nearby = nearbyService != nil
        available.convenience = nearbyService != nil && LioNearbyPlace.essentialsEnabled
        // The place library's Stay page (#2004) needs no search service, so its card shows when the switch is on.
        available.hotels = hotelSearch != nil || LioPlaceToolsFeature.enabledInBuild
        available.transport = LioTransportService.fromBuild() != nil
        available.menuOrder = menuService != nil
        available.returnHotel = LioReturnHotelTools.storageAccessEnabled
        available.arrival = LioArrivalFeature.enabled(infoValue: info(LioArrivalFeature.infoKey))
        available.attractionBooking = LioAttractionBookingFeature.enabled(infoValue: info(LioAttractionBookingFeature.infoKey))
        #if DEBUG
        available.hotels = available.hotels || arguments.contains("--lio-hotels-preview")
        if LioRoadbookPreview.requested { available.roadbook = true }
        if LioArrivalPreview.requested { available.arrival = true }
        if LioAttractionBookingFeature.previewRequested { available.attractionBooking = true }
        #endif
        #endif
        for entry in entries {
            guard case .build(let key, let requires) = entry.gate else { continue }
            var on = infoFlag(key)
            #if DEBUG
            if let index = arguments.firstIndex(of: "--lio-tool-preview"), index + 1 < arguments.count,
               arguments[index + 1] == entry.tool.rawValue { on = true }
            #endif
            if on, requires?(self) ?? true { available.enabled.insert(entry.tool) }
        }
        return available
    }
}

#if os(iOS)
extension LioToolContext {
    /// Hotel search (#1510) only when the build enables it (`G2CHotelEnabled`, off by default), or with the
    /// Debug preview fixture (`--lio-hotel-search-preview`).
    var hotelSearch: LioHotelFinder? {
        #if DEBUG
        if arguments.contains("--lio-hotel-search-preview") { return .preview }
        #endif
        return hotelFinder
    }

    /// Offline copies live in the signed-in account's folder (#1553) and stop when the session changes.
    var roadbookStore: LioRoadbookStore? {
        #if DEBUG
        if LioRoadbookPreview.requested { return try? LioRoadbookStore.preview() }
        #endif
        guard let roadbookDirectory else { return nil }
        return LioRoadbookStore(directory: roadbookDirectory, isCurrent: sessionIsCurrent)
    }

    /// P0 / P1-5: active trip/city/date context built from the signed-in account's `trip-home.json`,
    /// `savedPlans`, and `journeyStore` for Show Cards, Back to Hotel, Arrival Mode, and Hotel Search.
    var stayHotelContext: LioStayHotelContext {
        LioStayHotelContext.activeFromDisk(
            roadbookDirectory: roadbookDirectory,
            isCurrent: sessionIsCurrent,
            savedPlans: savedPlans,
            journey: journeyStore,
            fallbackCityID: defaultCity,
            language: language
        )
    }

    /// P05: local trip canvas store beside the account's roadbooks folder, used to keep saved-trip
    /// roadbooks and exported PDFs aligned with the latest confirmed canvas edits.
    var roadbookCanvasStore: LioTripCanvasStore? {
        #if DEBUG
        if LioRoadbookPreview.requested { return nil }
        #endif
        guard let roadbookDirectory else { return nil }
        let messageDirectory = roadbookDirectory.deletingLastPathComponent()
        return LioTripCanvasStore(
            directory: LioTripHomeStore.storageDirectory(inMessageDirectory: messageDirectory),
            isCurrent: sessionIsCurrent
        )
    }

    /// Roadbooks that can be made now: the account's saved plans (#1547), reconciled with confirmed local
    /// canvas edits (P05). Debug previews show only preview roadbooks, because their copies are kept outside
    /// the account folder.
    var roadbookCandidates: [LioRoadbook] {
        #if DEBUG
        if LioRoadbookPreview.requested { return LioRoadbookPreview.library(language) }
        #endif
        let store = roadbookCanvasStore
        return (savedPlans?.plans ?? []).map { plan in
            LioRoadbook(savedPlan: plan, canvas: try? store?.canvas(for: plan.tripID))
        }
    }

    /// Arrival mode (#1595) uses the next dated saved plan, else the first one. Summaries usually carry no
    /// hotels or dates yet: the taxi step then asks for the hotel and the arrival day defaults to today.
    var arrivalTrip: (hotels: [LioRichItinerary.Hotel], arrival: LioArrivalDay?)? {
        #if DEBUG
        if LioArrivalPreview.requested { return (LioArrivalPreview.hotels, nil) }
        #endif
        guard let plan = LioToolCatalog.arrivalPlan(savedPlans?.plans ?? [], today: LioArrivalDay(date: .now)) else {
            return nil
        }
        return (plan.itinerary.hotels, plan.startDate.flatMap(LioArrivalDay.init))
    }

    @ViewBuilder var hotelLinks: some View {
        #if DEBUG
        let partial = arguments.contains("--lio-hotels-preview-partial")
        LioHotelsView(language: language, service: .preview(unapplied: partial ? [.guests] : []),
                      suggestedArea: LioHotelService.previewArea)
        #else
        EmptyView()
        #endif
    }

    @ViewBuilder fileprivate func translationPage() -> some View {
        if aiProcessingAllowed {
            let language = language
            let menuService = menuService
            let translationRelay = translationRelay
            let translationHistory = translationHistory
            let aiProcessingAllowed = aiProcessingAllowed
            let sessionIsCurrent = sessionIsCurrent
            LioTextTranslationView(
                language: language,
                history: translationHistory,
                enabled: enabled,
                isCurrent: {
                    UIApplication.shared.applicationState != .background && sessionIsCurrent()
                },
                relay: translationRelay,
                scanBuilder: { mode in
                    AnyView(
                        LioScanHostView(
                            language: language,
                            initialMode: mode,
                            menuService: menuService,
                            translationRelay: translationRelay,
                            translationHistory: translationHistory,
                            aiProcessingAllowed: aiProcessingAllowed,
                            embedded: true,
                            isCurrent: {
                                UIApplication.shared.applicationState != .background && sessionIsCurrent()
                            }
                        )
                    )
                }
            )
        } else {
            LioAIOffNotice(language: language)
        }
    }

    @ViewBuilder fileprivate func hotelPage(route: LioRoute) -> some View {
        if LioPlaceToolsFeature.enabledInBuild {
            // #2004 / DEC-01: keep legacy `hotels` deep links routed into Lio's Picks → Hotels.
            LioPicksView(
                language: language,
                initialCategory: .hotels,
                initialCity: route["city"] ?? defaultCity,
                catalog: .current
            )
        } else if let finder = hotelSearch {
            let (profile, today) = travelProfile()
            let search = profile.hotelSearch(routeCity: route["city"], today: today)
            let activeHotelContext = stayHotelContext
            LioHotelOffersView(language: language, finder: finder, city: search.city,
                               checkIn: search.checkIn, nights: search.nights,
                               stayHotelContext: activeHotelContext)
                // "Set as my hotel" saves whenever stay-hotel storage access is enabled (decoupled from entry visibility).
                .environment(\.lioReturnHotelStore, LioReturnHotelTools.storeForHotelSearch(
                    shown: LioReturnHotelTools.storageAccessEnabled, roadbookDirectory: roadbookDirectory,
                    isCurrent: sessionIsCurrent))
                .environment(\.lioStayHotelContext, activeHotelContext)
        } else {
            hotelLinks
        }
    }

    @ViewBuilder fileprivate func nearbyCatalogPage() -> some View {
        if let nearbyService, LioPlaceToolsFeature.nearbyCatalogEnabled {
            // #2005: nearby places that are also in our place library; booking and menus open from there.
            LioExploreView(language: language, service: nearbyService, defaultCity: defaultCity)
        } else if let nearbyService {
            // Essentials have their own card (#1980); this one is food, sights and shops.
            LioNearbyView(language: language, service: nearbyService,
                          group: LioNearbyPlace.essentialsEnabled ? .leisure : .all)
        }
    }

    @ViewBuilder fileprivate func scanPage(route: LioRoute) -> some View {
        if !aiProcessingAllowed {
            LioAIOffNotice(language: language)
        } else {
            LioScanHostView(
                language: language,
                initialMode: LioToolRegistry.scanInitialMode(for: route),
                menuService: menuService,
                translationRelay: translationRelay,
                translationHistory: translationHistory,
                aiProcessingAllowed: aiProcessingAllowed,
                isCurrent: {
                    UIApplication.shared.applicationState != .background && sessionIsCurrent()
                }
            )
        }
    }

    @ViewBuilder fileprivate func picksPage(route: LioRoute) -> some View {
        let destination = LioToolRegistry.picksDestination(for: route)
        if destination.category == .hotels && !LioPlaceToolsFeature.enabledInBuild {
            hotelPage(route: route)
        } else {
            LioPicksView(
                language: language,
                initialCategory: destination.category,
                initialCity: destination.city ?? defaultCity,
                catalog: .current
            )
        }
    }
}

/// Stateful host for `LioScanView` so parent SwiftUI re-renders never recreate `LioScanSession`
/// and drop the selected photo, crop region, drafts, or in-flight request token.
struct LioScanHostView: View {
    @MainActor private final class Gate {
        var aiProcessingAllowed: Bool
        var isCurrent: () -> Bool
        var relayOriginals = LioRelayOriginalRequests()

        init(aiProcessingAllowed: Bool, isCurrent: @escaping @MainActor () -> Bool) {
            self.aiProcessingAllowed = aiProcessingAllowed
            self.isCurrent = isCurrent
        }

        func isAllowed() -> Bool {
            aiProcessingAllowed && isCurrent()
        }
    }

    let language: LioLanguage
    let menuService: LioMenuService?
    let translationRelay: LioRelayTranslationClient?
    let translationHistory: LioTranslationHistory?
    let aiProcessingAllowed: Bool
    let embedded: Bool
    let isCurrent: @MainActor () -> Bool
    @State private var session: LioScanSession
    @State private var gate: Gate

    init(
        language: LioLanguage,
        initialMode: LioScanMode,
        menuService: LioMenuService?,
        translationRelay: LioRelayTranslationClient?,
        translationHistory: LioTranslationHistory?,
        aiProcessingAllowed: Bool,
        embedded: Bool = false,
        isCurrent: @escaping @MainActor () -> Bool
    ) {
        self.language = language
        self.menuService = menuService
        self.translationRelay = translationRelay
        self.translationHistory = translationHistory
        self.aiProcessingAllowed = aiProcessingAllowed
        self.embedded = embedded
        self.isCurrent = isCurrent
        _session = State(initialValue: LioScanSession(initialMode: initialMode))
        _gate = State(initialValue: Gate(aiProcessingAllowed: aiProcessingAllowed, isCurrent: isCurrent))
    }

    private var dependencies: LioScanDependencies {
        let gate = gate
        let askHandler: (@MainActor @Sendable (LioScanSubmission) async throws -> LioScanResult)? =
            translationRelay.map { relay in
                let history = translationHistory
                let source: LioTranslationLanguage = language == .chinese ? .english : .chinese
                let target: LioTranslationLanguage = language == .chinese ? .chinese : .english
                return { submission in
                    guard gate.isAllowed() else { throw LioScanFailure.aiProcessingNotAllowed }
                    guard !relay.requiresOriginalStore || history != nil else {
                        throw LioScanFailure.serviceUnavailable
                    }
                    let original: LioRelayTranslationRequest
                    do {
                        original = try gate.relayOriginals.request(
                            source: source,
                            target: target,
                            payload: .jpeg(submission.asset.jpegData),
                            storage: history,
                            prefersImageLayout: false
                        )
                    } catch LioRelayTranslationFailure.invalidInput {
                        throw LioScanFailure.unreadableImage
                    } catch {
                        throw LioScanFailure.serviceUnavailable
                    }
                    let reply: LioRelayTranslationResponse
                    do {
                        reply = try await relay.translate(original)
                    } catch is CancellationError {
                        throw CancellationError()
                    } catch LioRelayTranslationFailure.alreadyAccepted {
                        guard gate.isAllowed() else { throw CancellationError() }
                        try? gate.relayOriginals.accept(original, storage: history)
                        throw LioScanFailure.serviceUnavailable
                    } catch LioRelayTranslationFailure.signInRequired {
                        throw LioScanFailure.signInRequired
                    } catch LioRelayTranslationFailure.invalidInput {
                        throw LioScanFailure.unreadableImage
                    } catch LioTranslationFailure.quota {
                        throw LioScanFailure.quota
                    } catch LioTranslationFailure.timedOut {
                        throw LioScanFailure.timedOut
                    } catch LioTranslationFailure.network {
                        throw LioScanFailure.offline
                    } catch {
                        throw LioScanFailure.serviceUnavailable
                    }
                    guard gate.isAllowed() else { throw CancellationError() }
                    guard !reply.items.isEmpty else {
                        try? gate.relayOriginals.accept(original, storage: history)
                        throw LioScanFailure.noText
                    }
                    let lines = reply.items.enumerated().map { index, item in
                        LioScanTextLine(id: index, original: item.sourceText, translated: item.translatedText)
                    }
                    let entry = LioRecentTranslation(
                        source: source,
                        target: target,
                        input: reply.items.map(\.sourceText).joined(separator: "\n"),
                        output: reply.items.map(\.translatedText).joined(separator: "\n"),
                        offline: false
                    )
                    _ = try? gate.relayOriginals.deliver(original, entry: entry, storage: history)
                    let summary = lines.map(\.translated).joined(separator: "\n")
                    return .ask(LioScanAskResult(summary: summary, lines: lines, question: submission.askQuestion))
                }
            }
        return LioScanDependencies.localOnly(
            aiProcessingAllowed: { gate.isAllowed() },
            menuService: menuService,
            askHandler: askHandler
        )
    }

    var body: some View {
        let _ = {
            gate.aiProcessingAllowed = aiProcessingAllowed
            gate.isCurrent = isCurrent
        }()
        LioScanView(
            language: language,
            session: session,
            dependencies: dependencies,
            embedded: embedded,
            isCurrent: isCurrent
        )
    }
}
#endif
