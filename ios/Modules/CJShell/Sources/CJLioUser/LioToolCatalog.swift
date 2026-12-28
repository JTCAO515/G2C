/// The Tools tab (formerly "插件"): one card per tool with an icon, a name and one sentence.
/// Tools whose service is not enabled for this build are left out rather than shown disabled.
enum LioToolCatalog {
    struct Availability: Equatable, Sendable {
        var taxi = false
        var currency = false
        var hotels = false
        var nearby = false
        /// #1515: `G2CRoadbookEnabled`, off unless the build says YES.
        var roadbook = false
        /// #1519: `G2CTransportEnabled`, off unless the build says YES.
        var transport = false
        /// #1595: `G2CArrivalModeEnabled`, off unless the build says YES.
        var arrival = false
        /// #1591: `G2CAttractionBookingEnabled`, off unless the build says YES.
        var attractionBooking = false
        /// #1606: `G2CMenuOrderEnabled` (the host injects the service only then), or Debug's `--lio-menu-preview`.
        var menuOrder = false
        /// #1574: `G2CShowCardEnabled`, off unless the build says YES; first card when shown (JT).
        var returnHotel = false
        /// #1980: Nearby Essentials has its own card: the nearby service, with `G2CNearbyEssentialsEnabled` on.
        var convenience = false
        /// #1724: tools whose entry is gated by `.build(infoKey:)`, on in this build.
        var enabled: Set<LioTool> = []
    }

    /// Build 60 feedback (#2311, JT 2026-12-03): four groups by what the traveller is doing, instead of six of which
    /// three held a single card.
    enum Group: String, CaseIterable {
        case transit, eatStay, talkPay, help

        /// The key `LioGlyphBadge` draws the group's pictogram for.
        var glyph: Character {
            switch self {
            case .transit: "行"
            case .eatStay: "食"
            case .talkPay: "话"
            case .help: "急"
            }
        }

        func title(_ language: LioLanguage) -> String {
            switch self {
            case .transit:
                language.pick(en: "Getting around", zh: "出行", fr: "Se déplacer", ja: "移動", ru: "Передвижение", es: "Moverse", ko: "이동", de: "Unterwegs")
            case .eatStay:
                language.pick(en: "Eat & stay", zh: "吃住", fr: "Repas et séjour", ja: "食事と宿泊", ru: "Еда и жильё", es: "Comida y estancia", ko: "식사 및 숙소", de: "Essen & Wohnen")
            case .talkPay:
                language.pick(en: "Talk & pay", zh: "沟通与支付", fr: "Parler et payer", ja: "会話と決済", ru: "Общение и оплата", es: "Hablar y pagar", ko: "소통 및 결제", de: "Sprechen & Zahlen")
            case .help:
                language.pick(en: "Help", zh: "求助", fr: "Aide", ja: "サポート", ru: "Помощь", es: "Ayuda", ko: "도움", de: "Hilfe")
            }
        }
    }

    static let groupsByTool: [LioTool: Group] = [
        .taxi: .transit, .metro: .transit, .transport: .transit, .returnHotel: .transit, .roadbook: .transit,
        .reminders: .transit,
        .hotels: .eatStay, .arrival: .eatStay, .eatPlay: .eatStay, .nearby: .eatStay, .menuOrder: .eatStay,
        .attractionBooking: .eatStay, .picks: .eatStay,
        .translation: .talkPay, .faceToFace: .talkPay, .showCards: .talkPay, .money: .talkPay, .payment: .talkPay, .currency: .talkPay,
        .scan: .talkPay,
        .convenience: .help, .localSupport: .help
    ]

    /// The pictogram key of one tool's own badge ("Useful right now"). It names what the tool is for, which is finer
    /// than its group: the payment guide keeps the card pictogram although it sits under "Talk & pay".
    static let badgeKeyByTool: [LioTool: Character] = [
        .taxi: "行", .metro: "行", .transport: "行", .returnHotel: "行", .roadbook: "行", .reminders: "行",
        .hotels: "住", .arrival: "住",
        .eatPlay: "食", .nearby: "食", .menuOrder: "食", .attractionBooking: "食",
        .picks: "游",
        .translation: "话", .faceToFace: "话", .showCards: "话", .scan: "话",
        .money: "钱", .payment: "钱", .currency: "钱",
        .convenience: "急", .localSupport: "急"
    ]

    /// The tools that have no card of their own on the plain grid but get one in the grouped layout: Local Support
    /// (#2311), so "Help" holds more than one card and it stays reachable from SOS as before; and Back to Hotel
    /// (#2348, JT 2026-12-03), which closes "Getting around" instead of being found only through suggestions.
    /// In Wave 1 (`PR-W1-1`), `.returnHotel` is gated by `LioReturnHotelTools.standaloneEntryShown` (`false` by default).
    static let groupedOnlyCards: [LioTool] = [.returnHotel, .localSupport]

    static func groupedOnlyCards(standaloneReturnHotel: Bool = LioReturnHotelTools.standaloneEntryShown) -> [LioTool] {
        standaloneReturnHotel ? groupedOnlyCards : groupedOnlyCards.filter { $0 != .returnHotel }
    }

    /// The cards of the grouped layout: the grid's cards, then each `groupedOnlyCards` tool this build can open.
    /// `standaloneStayCard` defaults to `LioPlaceToolsFeature.standaloneStayCardShown` (DEC-01: hidden in favor of `Lio's Picks → Hotels`).
    static func groupedCards(_ cards: [LioTool], visible: [LioTool],
                             standaloneReturnHotel: Bool = LioReturnHotelTools.standaloneEntryShown,
                             standaloneStayCard: Bool = LioPlaceToolsFeature.standaloneStayCardShown) -> [LioTool] {
        let base = standaloneStayCard ? cards : cards.filter { $0 != .hotels }
        return base + groupedOnlyCards(standaloneReturnHotel: standaloneReturnHotel)
            .filter { visible.contains($0) && !base.contains($0) }
    }

    /// Move cards, rather than duplicating them under their original headings.
    static func home(cards: [LioTool], visible: [LioTool],
                     standaloneReturnHotel: Bool = LioReturnHotelTools.standaloneEntryShown,
                     standaloneStayCard: Bool = LioPlaceToolsFeature.standaloneStayCardShown) -> (quick: [LioTool], sections: [GroupedTools]) {
        let shown = groupedCards(cards, visible: visible, standaloneReturnHotel: standaloneReturnHotel,
                                 standaloneStayCard: standaloneStayCard)
        let quickCandidates: [LioTool] = standaloneReturnHotel
            ? [.translation, .showCards, .returnHotel]
            : [.translation, .showCards]
        let quick = quickCandidates.filter(shown.contains)
        return (quick, grouped(shown.filter { !quick.contains($0) }))
    }

    /// Keep the hub itself for its overview. Its registry gate supplies the order of direct links.
    static func shortcuts(in section: GroupedTools, visible: [LioTool]) -> [LioTool] {
        section.tools.flatMap { tool -> [LioTool] in
            guard case .anyOf(let children) = LioToolRegistry.entry(for: tool)?.gate else { return [] }
            return children.filter { visible.contains($0) && !section.tools.contains($0) }
        }
    }

    struct GroupedTools: Identifiable {
        let group: Group
        let tools: [LioTool]
        var id: Group { group }
    }

    static func grouped(_ tools: [LioTool]) -> [GroupedTools] {
        Group.allCases.compactMap { group in
            let matching = tools.filter { groupsByTool[$0] == group }
            return matching.isEmpty ? nil : GroupedTools(group: group, tools: matching)
        }
    }

    static func title(_ language: LioLanguage) -> String {
        language.pick(en: "Tools", zh: "工具", fr: "Outils", ja: "ツール", ru: "Инструменты", es: "Herramientas", ko: "도구", de: "Tools")
    }

    /// The tools this build has, in registry order (#1724): every tool whose gate is open, cards or not. A route
    /// opens exactly these (#1980: route-only tools such as `payment-guide` stay reachable).
    static func visible(_ availability: Availability, entries: [LioToolEntry] = LioToolRegistry.entries) -> [LioTool] {
        entries.filter { isShown($0, availability, entries: entries) }.map(\.tool)
    }

    /// The cards on the Tools tab (#1980, DEC-01): the available tools that are cards, in registry order.
    /// Passing `standaloneStayCard: true` keeps the legacy standalone `.hotels` card for regression tests.
    static func cards(_ availability: Availability, entries: [LioToolEntry] = LioToolRegistry.entries,
                      standaloneStayCard: Bool = LioPlaceToolsFeature.standaloneStayCardShown) -> [LioTool] {
        entries.filter {
            ($0.placement == .card || (standaloneStayCard && $0.tool == .hotels))
                && isShown($0, availability, entries: entries)
        }.map(\.tool)
    }

    private static func isShown(_ entry: LioToolEntry, _ availability: Availability, entries: [LioToolEntry]) -> Bool {
        switch entry.gate {
        case .always: true
        case .availability(let shown): shown(availability)
        case .build: availability.enabled.contains(entry.tool)
        case .anyOf(let tools):
            tools.contains { tool in
                entries.first { $0.tool == tool }.map { $0.tool != entry.tool && isShown($0, availability, entries: entries) } ?? false
            }
        }
    }
}

extension LioToolCatalog {
    /// The saved plan Arrival Mode starts from: among plans whose first day is today or later, the one starting
    /// soonest (on a tie, the one saved most recently, since `plans` is newest first); with none, the most recently
    /// saved. Unlike the trip home's current plan, a trip already under way is skipped: Arrival Mode is about the
    /// first day.
    static func arrivalPlan(_ plans: [LioPlanSummary], today: LioArrivalDay) -> LioPlanSummary? {
        let upcoming = plans.compactMap { plan in plan.startDate.flatMap(LioArrivalDay.init).map { (plan, $0) } }
            .filter { $0.1 >= today }
            .min { $0.1 < $1.1 }?.0
        return upcoming ?? plans.first
    }
}

extension LioToolCatalog {
    /// #2675: with the groups on (RDToolsGroups), a card alone in its row takes the whole row; the flat grid of
    /// nine (switch off) keeps its last card in one column, as on main.
    static func cardSpansRow(cardsInRow: Int, grouped: Bool) -> Bool { grouped && cardsInRow == 1 }
}
