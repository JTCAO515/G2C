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

    private var entry: LioToolEntry? { LioToolRegistry.entry(for: self) }

    var identifier: String { "lio.tools." + rawValue }
    var symbol: String { entry?.symbol ?? "square.grid.2x2" }
    func name(_ language: LioLanguage) -> String {
        switch self {
        case .arrival: return LioNaming.arrivalDay.text(language)
        default: return entry.map { language.text($0.name.en, $0.name.zh) } ?? rawValue
        }
    }
    /// One short sentence under the name; kept to two lines at the default text size.
    func summary(_ language: LioLanguage) -> String { entry.map { language.text($0.summary.en, $0.summary.zh) } ?? "" }

    func accessibilityLabel(_ language: LioLanguage) -> String {
        name(language) + language.text(", ", "，") + summary(language)
    }
}

/// One tool, declared in one place (#1724): its card, when it is shown, which route parameters it takes and the
/// page it opens. Adding a tool is adding one entry to `LioToolRegistry.entries`; the Tools tab, routes and links
/// pick it up from there. `LioHome` and the tab container do not change.
struct LioToolEntry: Sendable {
    struct Words: Sendable {
        let en: String
        let zh: String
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

    init<Content: View>(_ tool: LioTool, symbol: String, name: (en: String, zh: String),
                        summary: (en: String, zh: String), gate: Gate = .always, placement: Placement = .card,
                        parameters: Set<String> = [],
                        @ViewBuilder page: @escaping @MainActor @Sendable (LioToolContext, LioRoute) -> Content) {
        self.tool = tool
        self.symbol = symbol
        self.name = Words(en: name.en, zh: name.zh)
        self.summary = Words(en: summary.en, zh: summary.zh)
        self.gate = gate
        self.placement = placement
        self.parameters = parameters
        self.page = { context, route in AnyView(page(context, route)) }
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

    /// Every tool, in card order. One entry per tool; this is the only place a tool is declared.
    static let entries: [LioToolEntry] = [
        // #1742: one tool for everything shown to someone. It took over the Phrase Cards card and slot; phrases and
        // help cards are always there, the cards with the traveller's details follow `G2CShowCardEnabled`.
        // `section=business` lands on the Business section (#1765: the trip home's meeting item).
        LioToolEntry(.showCards, symbol: "person.text.rectangle",
                     name: ("Show Cards", "出示卡"),
                     summary: ("Phrases and help cards in large Chinese", "常用语和求助，给对方看"),
                     parameters: [LioShowCardSection.routeKey]) { context, route in
            #if os(iOS)
            LioShowCardTool.page(language: context.language, roadbookDirectory: context.roadbookDirectory,
                                 isCurrent: context.sessionIsCurrent, section: LioShowCardSection(route: route),
                                 hotelContext: context.stayHotelContext)
            #endif
        },
        LioToolEntry(.translation, symbol: "bubble.left.and.text.bubble.right",
                     name: ("Translation", "翻译"), summary: ("Type, speak or snap a photo", "打字、说话或拍照翻译")) { context, _ in
            #if os(iOS)
            context.translationPage()
            #endif
        },
        // #1796: two people, one phone, each hearing the other in their own language.
        LioToolEntry(.faceToFace, symbol: "person.2.wave.2",
                     name: ("Face to Face", "面对面翻译"),
                     summary: ("Take turns; each hears their own language", "轮流说话，各听各的语言"),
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
                     name: (LioRideFeature.english("Ride"), "打车"), summary: ("Find a place and open DiDi", "搜地点，用滴滴打车"),
                     gate: .availability { $0.taxi }, parameters: LioTaxiPlace.routeParameters) { context, route in
            #if os(iOS)
            if let taxiEntry = context.taxiEntry {
                LioTaxiView(language: context.language, service: taxiEntry.service, tripPlaces: taxiEntry.tripPlaces,
                            // A place chosen on a trip row (#1740) wins; otherwise My Hotel (#1739).
                            recentStore: taxiEntry.recentStore,
                            destination: LioTaxiPlace(route: route) ?? context.travelProfile().profile.taxiDestination)
            }
            #endif
        },
        LioToolEntry(.metro, symbol: "tram.fill",
                     name: ("Metro", "地铁"), summary: ("Interactive line maps by city", "各城市可交互线路图")) { context, _ in
            #if os(iOS)
            LioMetroGuideView(language: context.language, defaultCity: context.defaultCity)
            #endif
        },
        LioToolEntry(.transport, symbol: "train.side.front.car",
                     name: ("Transport", "大交通"),
                     summary: ("Flights, trains, airports and stations", "航班车次、机场车站"),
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
                     name: ("Stay", "住"), summary: ("Find hotels by city and dates", "按城市和日期找酒店"),
                     gate: .availability { $0.hotels }, placement: .routeOnly, parameters: ["city"]) { context, route in
            #if os(iOS)
            context.hotelPage(route: route)
            #endif
        },
        // #1980: eat, drink and play in one card: nearby places, sight bookings and the menu helper.
        LioToolEntry(.eatPlay, symbol: "fork.knife.circle",
                     name: ("Eat & Play", "吃喝玩"),
                     summary: ("Nearby spots, sight bookings, menus", "身边去处、预约、点餐"),
                     gate: .anyOf([.nearby, .attractionBooking, .menuOrder])) { context, _ in
            #if os(iOS)
            LioToolHubView(language: context.language, title: LioTool.eatPlay.name(context.language),
                           rows: LioToolHubView.rows([.nearby, .attractionBooking, .menuOrder], in: context))
            #endif
        },
        // #1980: "Nearby Essentials" renamed; the same search, essentials only (ATM, pharmacy, toilet, luggage).
        LioToolEntry(.convenience, symbol: "cross.case",
                     name: ("Nearby Essentials", "附近便利"),
                     summary: ("ATM, pharmacy, toilets, luggage", "取款、药房、厕所、寄存"),
                     gate: .availability { $0.convenience }) { context, _ in
            #if os(iOS)
            if let nearbyService = context.nearbyService {
                LioNearbyView(language: context.language, service: nearbyService, group: .essentials)
            }
            #endif
        },
        // #1980: money in one card: the payment setup guide and the currency converter.
        LioToolEntry(.money, symbol: "yensign.circle",
                     name: ("Money", "钱"),
                     summary: ("Pay with Alipay, convert yuan", "支付开通、汇率换算"),
                     gate: .anyOf([.payment, .currency])) { context, _ in
            #if os(iOS)
            LioToolHubView(language: context.language, title: LioTool.money.name(context.language),
                           rows: LioToolHubView.rows([.payment, .currency], in: context))
            #endif
        },
        // Route-only (#1980): not cards. A hub, the trip tab, an answer button or a link opens them.
        LioToolEntry(.nearby, symbol: "mappin.and.ellipse",
                     name: ("Nearby", "附近"), summary: ("Food, sights and shops around you", "身边的美食和景点"),
                     gate: .availability { $0.nearby }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            context.nearbyCatalogPage()
            #endif
        },
        LioToolEntry(.attractionBooking, symbol: "ticket",
                     name: ("Sight Bookings", "景点预约"),
                     summary: ("When tickets open, with reminders", "预约规则与放票提醒"),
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
                     name: ("Menu Helper", "点餐"), summary: ("Snap a menu, order in Chinese", "拍菜单，用中文点菜"),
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
                     name: ("Payment setup guide", "支付开通指南"),
                     summary: ("Set up Alipay and Weixin Pay", "开通支付宝和微信支付"), placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioPaymentGuideView(language: context.language)
            #endif
        },
        LioToolEntry(.currency, symbol: "yensign.circle",
                     name: ("Currency Converter", "汇率换算"),
                     summary: ("Convert yuan at ECB reference rates", "人民币外币参考换算"),
                     gate: .availability { $0.currency }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            if let currencyRelay = context.currencyRelay {
                LioCurrencyView(language: context.language, load: currencyRelay.load)
            }
            #endif
        },
        LioToolEntry(.returnHotel, symbol: "house.and.flag",
                     name: ("Back to Hotel", "回酒店"), summary: (LioRideFeature.english("Ride back, show cards for locals"), "打车回酒店、出示卡"),
                     gate: .availability { $0.returnHotel }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioReturnHotelTools.page(language: context.language, roadbookDirectory: context.roadbookDirectory,
                                     taxiEntry: context.taxiEntry, isCurrent: context.sessionIsCurrent,
                                     bindingContext: context.stayHotelContext)
            #endif
        },
        LioToolEntry(.arrival, symbol: "airplane.arrival",
                     name: ("Arrival Mode", "落地模式"),
                     summary: ("Your first hours in China, step by step", "落地首日要做的事"),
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
                     name: ("Reminders", "提醒"),
                     summary: ("Time to leave, visa-free days", "该出发了、免签天数"),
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
                     name: ("Roadbook", "路书"), summary: ("Your trip day by day, offline", "按天离线看的旅行手册"),
                     gate: .availability { $0.roadbook }, placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioRoadbookLibraryView(language: context.language, store: context.roadbookStore,
                                   candidates: context.roadbookCandidates, savedPlans: context.savedPlans,
                                   canvasStore: context.roadbookCanvasStore)
            #endif
        },
        LioToolEntry(.localSupport, symbol: "lifepreserver",
                     name: ("Local Support", "本地协助"),
                     summary: ("Emergency numbers, embassies, help cards", "急救、使领馆和求助卡"), placement: .routeOnly) { context, _ in
            #if os(iOS)
            LioLocalSupportView(language: context.language, directory: try? LocalSupportDirectory.bundled())
            #endif
        },
        // Wave 1 (W1-INTEGRATE): dedicated screens for unified Scan and Lio's Picks.
        LioToolEntry(.scan, symbol: "viewfinder",
                     name: ("Scan", "扫一扫"),
                     summary: ("Ask, read menus, or check items", "拍菜单、识商品或提问"),
                     placement: .routeOnly, parameters: ["mode"]) { context, route in
            #if os(iOS)
            context.scanPage(route: route)
            #endif
        },
        LioToolEntry(.picks, symbol: "sparkles",
                     name: ("Lio's Picks", "Lio 精选"),
                     summary: ("Curated hotels, food and sights", "精选酒店、美食与景点"),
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
