enum LioToolSuggestions {
    /// The pictogram on a suggestion tile: the tool's category pictogram, unless `ownSymbols` gives it one of its own.
    static func symbol(for tool: LioTool) -> String? {
        guard let key = LioToolCatalog.badgeKeyByTool[tool] else { return nil }
        return ownSymbols[tool] ?? LioGlyphBadge.symbolName(for: key)
    }

    /// Tools that `pick` puts in one row beside another tool of the same category, which would otherwise draw the
    /// same pictogram twice. #2347: Exchange rates beside the Payment guide (money) before the trip. #2377: Taxi beside
    /// Metro in the morning and beside Back to Hotel at night (getting around); Menu order beside Nearby at meal times
    /// (food); Show cards beside Translation at meal times and at night (talk). The tools grid and the category keys
    /// are unchanged.
    static let ownSymbols: [LioTool: String] = [
        .currency: currencySymbol,
        .taxi: "car.fill",
        .returnHotel: "house.fill",
        .menuOrder: "menucard.fill",
        .showCards: "person.text.rectangle.fill"
    ]

    static let currencySymbol = "arrow.left.arrow.right"

    static func pick(stage: LioTripStage, hour: Int, available: Set<LioTool>,
                     standaloneReturnHotel: Bool = LioReturnHotelTools.standaloneEntryShown) -> [LioTool] {
        let candidates: [LioTool]
        switch stage {
        case .beforeTrip:
            candidates = [.payment, .metro, .translation, .currency]
        case .arrivalDay:
            candidates = [.arrival, .payment, .taxi, .translation]
        case .inChina where (6...10).contains(hour):
            candidates = [.metro, .translation, .nearby, .taxi]
        case .inChina where isMealHour(hour):
            candidates = [.menuOrder, .showCards, .translation, .nearby]
        case .inChina where (14...16).contains(hour):
            candidates = [.translation, .metro, .nearby, .currency]
        case .inChina:
            candidates = standaloneReturnHotel
                ? [.returnHotel, .taxi, .showCards, .translation]
                : [.showCards, .taxi, .translation]
        case .departure:
            candidates = []
        }
        return candidates.filter(available.contains)
    }

    static func route(for tool: LioTool, stage: LioTripStage, hour: Int) -> LioRoute? {
        let parameters = tool == .showCards && stage == .inChina && isMealHour(hour)
            ? [LioShowCardSection.routeKey: restaurantSection] : [:]
        return LioRoute(tool: tool, parameters: parameters)
    }

    static let restaurantSection = "restaurant"

    private static func isMealHour(_ hour: Int) -> Bool {
        (11...13).contains(hour) || (17...19).contains(hour)
    }
}
