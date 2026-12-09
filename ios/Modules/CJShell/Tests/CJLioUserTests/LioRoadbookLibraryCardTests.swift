import Foundation
import Testing
@testable import CJLioUser

struct LioRoadbookLibraryCardTests {
    private func book(_ title: String, city: LioRoadbook.City? = nil, dated: Bool = true) -> LioRoadbook {
        let days = [LioRichItinerary.Day(number: 1, date: dated ? "2026-12-08" : nil, theme: "", area: "", stops: [], legs: []),
                    LioRichItinerary.Day(number: 2, date: dated ? "2026-12-09" : nil, theme: "", area: "", stops: [], legs: [])]
        return LioRoadbook(id: "t", source: city == nil ? .saved : .template, city: city, createdAt: .now,
                           itinerary: .init(title: title, undated: !dated, days: days, lodgingArea: "", hotels: []))
    }

    @Test func myTripGetsTheCityItsTitleNamesInEitherLanguage() {
        #expect(LioRoadbookLibraryCardCopy.city(of: book("北京五日"))?.nameEN == "Beijing")
        #expect(LioRoadbookLibraryCardCopy.city(of: book("Five days in beijing"))?.nameZH == "北京")
        #expect(LioRoadbookLibraryCardCopy.city(of: book("周末出去走走")) == nil)
        // An English name only as a whole word; the city named first wins.
        #expect(LioRoadbookLibraryCardCopy.city(of: book("Three days in Changzhou"))?.nameZH != "杭州")
        #expect(LioRoadbookLibraryCardCopy.city(of: book("Hangzhou, slowly"))?.nameZH == "杭州")
        #expect(LioRoadbookLibraryCardCopy.city(of: book("广州三日：北京路"))?.nameZH == "广州")
        let own = LioRoadbook.City(nameZH: "上海", nameEN: "Shanghai")
        #expect(LioRoadbookLibraryCardCopy.city(of: book("北京五日", city: own)) == own)
    }

    @Test func theTitleIsLeftOutWhenTheCoverAlreadySaysIt() {
        let city = LioRoadbook.City(nameZH: "北京", nameEN: "Beijing")
        #expect(LioRoadbookLibraryCardCopy.title(of: book("北京"), city: city, language: .chinese) == nil)
        #expect(LioRoadbookLibraryCardCopy.title(of: book("Beijing"), city: city, language: .english) == nil)
        #expect(LioRoadbookLibraryCardCopy.title(of: book("北京五日"), city: city, language: .chinese) == "北京五日")
        #expect(LioRoadbookLibraryCardCopy.title(of: book("  "), city: nil, language: .chinese) == nil)
    }

    @Test func daysAndDatesAreSeparateShortLines() {
        #expect(LioRoadbookLibraryCardCopy.days(of: book("x"), language: .chinese) == "2 天")
        #expect(LioRoadbookLibraryCardCopy.dates(of: book("x"), language: .chinese) == "12月8日–12月9日")
        #expect(LioRoadbookLibraryCardCopy.dates(of: book("x", dated: false), language: .english) == "Dates not set")
    }

    @Test func thePreviewLibraryShowsMyTripsWithAndWithoutACity() {
        let mine = LioRoadbookPreview.myTrips(.chinese)
        #expect(mine.map { LioRoadbookLibraryCardCopy.city(of: $0)?.nameZH } == ["北京", nil])
    }
}
