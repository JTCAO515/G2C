import Foundation
import Testing
@testable import CJLioUser

/// JT-20261217-001 items 08-09: the Stay drawers' state, the stay window and the default-off switch.
struct LioStaySelectionTests {
    private func hotels(_ rows: String) -> LioPlaceCatalog {
        LioPlaceCatalog(library: Data(#"{"version":1,"places":[\#(rows)]}"#.utf8))
    }

    private let sample = """
    {"id":"a","city":"guangzhou","category":"hotel","kind":"hotel","tier":"main","name_zh":"甲酒店","name_en":"Zeta Hotel","star":5,"accepts_foreigners":true,"price_band":"1000-2000"},
    {"id":"b","city":"guangzhou","category":"hotel","kind":"hotel","tier":"main","name_zh":"乙酒店","name_en":"Alpha Hotel","star":4,"accepts_foreigners":true,"price_band":"500-1000"},
    {"id":"c","city":"guangzhou","category":"hotel","kind":"hotel","tier":"backup","name_zh":"丙酒店","name_en":"Beta Hotel","star":null,"accepts_foreigners":null,"price_band":"<500"}
    """

    @Test func defaultsAreSmartSortAndNoExtraFilters() {
        let state = LioStaySelection()
        #expect(!state.byName && !state.recommendedOnly && state.searchTerm.isEmpty && state.panel == nil)
        let catalog = hotels(sample)
        #expect(state.results(in: catalog, language: .english) == LioStayFilter().apply(to: catalog))
    }

    @Test func nameSortSearchAndRecommendedOnly() {
        let catalog = hotels(sample)
        var state = LioStaySelection()
        state.byName = true
        #expect(state.results(in: catalog, language: .english).map(\.id) == ["b", "c", "a"])
        state.keyword = "  alpha "
        #expect(state.results(in: catalog, language: .english).map(\.id) == ["b"])
        state.keyword = "甲"
        #expect(state.results(in: catalog, language: .chinese).map(\.id) == ["a"])
        state.keyword = ""
        state.recommendedOnly = true
        // Only a main-tier hotel that is known to take foreign guests is recommended.
        #expect(state.results(in: catalog, language: .english).map(\.id) == ["b", "a"])
    }

    @Test func starsComeOnlyFromTheStarField() {
        let catalog = hotels(sample)
        var state = LioStaySelection()
        state.filter.minimumStar = 5
        #expect(state.results(in: catalog, language: .english).map(\.id) == ["a"])
        state.filter.minimumStar = 4
        #expect(Set(state.results(in: catalog, language: .english).map(\.id)) == ["a", "b"])
    }

    @Test func choosingACityClosesTheDrawer() {
        var state = LioStaySelection()
        state.panel = .city
        state.selectCity("shanghai")
        #expect(state.panel == nil && state.filter.city == "shanghai")
    }

    @Test func aChangedDateNeverKeepsTheOldRateIdentity() throws {
        let calendar = LioHotelSearch.calendar
        let today = try #require(calendar.date(from: DateComponents(year: 2028, month: 2, day: 28, hour: 23)))
        func day(_ n: Int) -> Date { calendar.date(byAdding: .day, value: n, to: calendar.startOfDay(for: today))! }
        var stay = LioStayWindow(today: today)
        #expect(stay.arrival == day(0) && stay.departure == day(1))
        let first = stay.rateIdentity
        stay.checkIn(today)
        #expect(stay.rateIdentity == first)
        stay.checkOut(day(3))
        let second = stay.rateIdentity
        #expect(second != first)
        // Going back to the first interval is still a new presentation.
        stay.checkOut(day(1))
        #expect(stay.rateIdentity != first && stay.rateIdentity != second)
        #expect(stay.departureRange.contains(day(30)) && !stay.departureRange.contains(day(31)))
        stay.checkOut(day(30))
        stay.checkIn(day(5))
        #expect(stay.departure == day(30))
        // A check-in that leaves the old check-out out of range moves the check-out to the first legal night.
        stay.checkIn(day(40))
        #expect(stay.departure == day(41))
    }

    @Test func theDrawersAreOffUnlessTheBuildSaysYes() {
        #expect(LioPlaceToolsFeature.drawersInfoKey == "G2CPlaceDrawersEnabled")
        #expect(!LioPlaceToolsFeature.enabled(infoValue: nil))
        #expect(!LioPlaceToolsFeature.enabled(infoValue: "NO"))
        #if !DEBUG
        #expect(!LioPlaceToolsFeature.drawersInBuild)
        #endif
    }

    @Test func picksCatalogMatchesBundledStayHotelsWithoutFabricatingStarsOrBadges() {
        let bundled = LioPlaceCatalog.current
        #expect(!LioStayFilter.offersStars(in: bundled))
        let stayHotels = LioStaySelection().results(in: bundled, language: .english)
        let picks = LioPicksCatalog(base: bundled, overlay: nil)
        #expect(!picks.offersStars)
        let pickHotels = picks.items(category: .hotels, language: .english)
        #expect(pickHotels.map(\.id) == stayHotels.map(\.id))
        #expect(pickHotels.allSatisfy { !$0.hasStarRating && !$0.editorialRecommended && !$0.hasVerifiedBadge() })
    }
}
