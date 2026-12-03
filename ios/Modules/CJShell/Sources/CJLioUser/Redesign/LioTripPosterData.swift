struct LioTripPosterData {
    struct Day: Identifiable {
        let id: Int
        let names: String
    }

    let city: LioRoadbook.City?
    let cityID: String?
    let dateRange: String?
    let days: [Day]
    let route: [LioItinerary.Point]

    init(book: LioRoadbook, language: LioLanguage) {
        city = book.city
        let name = book.city?.nameZH
        cityID = LioMetroCity.allCases.first { $0.nameZH == name }?.id
        dateRange = book.dateRange(language)
        days = book.itinerary.days.map { day in
            Day(id: day.number, names: Self.publicStops(day).map { $0.place.displayName(language) }.joined(separator: " · "))
        }
        route = book.itinerary.days.flatMap(Self.publicStops).compactMap(\.place.mapPoint)
    }

    /// An unmatched place label can be traveller-entered text. Lodging and transport can show private reservations.
    private static func publicStops(_ day: LioRichItinerary.Day) -> [LioRichItinerary.Stop] {
        day.stops.filter { $0.place.matched && $0.kind != .hotel && $0.kind != .transport }
    }
}
