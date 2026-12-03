enum LioToolSuggestions {
    /// #2347: the pictogram on a suggestion tile. Exchange rates shares the money key with the Payment guide, and the
    /// two are suggested together before the trip, so it shows two arrows while the guide keeps the card.
    static func symbol(for tool: LioTool) -> String? {
        guard let key = LioToolCatalog.badgeKeyByTool[tool] else { return nil }
        return tool == .currency ? currencySymbol : LioGlyphBadge.symbolName(for: key)
    }

    static let currencySymbol = "arrow.left.arrow.right"

    static func pick(stage: LioTripStage, hour: Int, available: Set<LioTool>) -> [LioTool] {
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
            candidates = [.returnHotel, .taxi, .showCards, .translation]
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
