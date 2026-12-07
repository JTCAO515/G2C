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

#if DEBUG
extension LioTripPosterData {
    /// `--lio-rd-gallery-poster`: three Beijing days with a route, for the poster's screenshots.
    init(gallery language: LioLanguage) {
        city = LioRoadbook.City(nameZH: "北京", nameEN: "Beijing")
        cityID = "beijing"
        dateRange = language.text("Dec 1 – Dec 3", "12月1日–12月3日")
        days = [
            Day(id: 1, names: language.text("Palace Museum · Jingshan Park · Wangfujing", "故宫 · 景山公园 · 王府井")),
            Day(id: 2, names: language.text("Temple of Heaven · Qianmen · Dashilan", "天坛 · 前门 · 大栅栏")),
            Day(id: 3, names: language.text("Summer Palace · Houhai", "颐和园 · 后海"))
        ]
        route = [
            LioItinerary.Point(latitude: 39.9163, longitude: 116.3972),
            LioItinerary.Point(latitude: 39.9254, longitude: 116.3966),
            LioItinerary.Point(latitude: 39.9149, longitude: 116.4109),
            LioItinerary.Point(latitude: 39.8822, longitude: 116.4066),
            LioItinerary.Point(latitude: 39.8994, longitude: 116.3976),
            LioItinerary.Point(latitude: 39.9999, longitude: 116.2755),
            LioItinerary.Point(latitude: 39.9405, longitude: 116.3803)
        ]
    }
}
#endif
