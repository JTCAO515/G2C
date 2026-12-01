enum LioToolSuggestions {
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
