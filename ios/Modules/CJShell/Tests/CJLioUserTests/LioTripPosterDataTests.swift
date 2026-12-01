import Foundation
import Testing
@testable import CJLioUser

struct LioTripPosterDataTests {
    @Test func exportsOnlyCheckedPublicStops() {
        let site = LioItinerary.Point(latitude: 39.9163, longitude: 116.3972)
        func stop(_ title: String, kind: LioRichItinerary.Kind, matched: Bool) -> LioRichItinerary.Stop {
            .init(id: title, kind: kind, text: "A private note", time: "10:00",
                  place: .init(nameZH: title, nameEN: title, address: "private address", matched: matched, point: site),
                  note: "Do not share", tip: nil)
        }
        let stops = [stop("Palace Museum", kind: .sight, matched: true),
                     stop("Meet private contact", kind: .unspecified, matched: false),
                     stop("Night booking", kind: .hotel, matched: true),
                     stop("My train", kind: .transport, matched: true)]
        let day = LioRichItinerary.Day(number: 1, date: nil, theme: "Private theme", area: "Private area", stops: stops, legs: [])
        let book = LioRoadbook(id: "poster-test", source: .saved, city: nil, createdAt: .now,
                               itinerary: .init(title: "Private trip title", undated: true, days: [day], lodgingArea: "", hotels: []))
        let data = LioTripPosterData(book: book, language: .english)
        #expect(data.days.map(\.names) == ["Palace Museum"])
        #expect(data.route == [site])
        #expect(data.city == nil)
    }
}
