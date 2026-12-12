import Foundation
import Testing
@testable import CJLioUser

/// #2691: which day the trip home's map card shows, and when it shows none.
struct LioTodayMapTests {
    private let zone = TimeZone(identifier: "Asia/Shanghai")!

    private func stop(_ id: String, _ name: String, _ point: (Double, Double)?) -> LioRichItinerary.Stop {
        LioRichItinerary.Stop(id: id, kind: .sight, text: "", time: nil,
                              place: .init(nameZH: name, nameEN: name, address: nil, matched: point != nil,
                                           point: point.map { LioItinerary.Point(latitude: $0.0, longitude: $0.1) }),
                              note: nil, tip: nil, fixed: nil)
    }

    private func plan(day2: [LioRichItinerary.Stop]) -> LioPlanSummary {
        let days = [
            LioRichItinerary.Day(number: 1, date: "2026-12-08", theme: "", area: "",
                                 stops: [stop("1a", "王府井大街", (39.9147, 116.4109))], legs: []),
            LioRichItinerary.Day(number: 2, date: "2026-12-09", theme: "", area: "", stops: day2, legs: []),
            LioRichItinerary.Day(number: 3, date: "2026-12-10", theme: "", area: "",
                                 stops: [stop("3a", "慕田峪长城", (40.4319, 116.5704))], legs: []),
        ]
        return LioPlanSummary(tripID: "t", tripVersion: 1, source: .template, startDate: "2026-12-08",
                              itinerary: LioRichItinerary(title: "北京", undated: false, days: days, lodgingArea: "", hotels: []))
    }

    private func list(_ plan: LioPlanSummary, on day: String) throws -> LioTripChecklist {
        let today = try #require(LioTripDay(day))
        let profile = LioTripProfile(arrival: LioTripDay("2026-12-08"), stayDays: 3, cityID: "beijing",
                                     startedAt: today.adding(days: -20).start(in: zone))
        return LioTripChecklist(.init(now: today.start(in: zone).addingTimeInterval(9 * 3600), timeZone: zone,
                                      profile: profile, plans: [plan]))
    }

    @Test func inChinaTheCardShowsTodayWithOnlyThePlacedStopsCounted() throws {
        let day2 = [stop("2a", "故宫博物院", (39.9163, 116.3972)), stop("2b", "景山公园", nil), stop("2c", "南锣鼓巷", (39.9372, 116.4033))]
        let map = try #require(LioTodayMap(list: try list(plan(day2: day2), on: "2026-12-09"), language: .chinese))
        #expect(map.dayNumber == 2)
        #expect(map.isToday)
        #expect(map.today.days.map(\.number) == [2])
        #expect(map.today.days.first?.points.map(\.number) == [1, 2, 3])
        #expect(map.placedCount == 2)
        #expect(map.wholeTrip.days.count == 3)
        #expect(map.title(.chinese) == "今天的地图")
        #expect(map.accessibilityLabel(.chinese) == "今天的地图，2 个地点")
        #expect(map.accessibilityLabel(.english) == "Today's map, 2 places")
    }

    @Test func beforeTheTripTheCardShowsDayOne() throws {
        let map = try #require(LioTodayMap(list: try list(plan(day2: []), on: "2026-11-30"), language: .english))
        #expect(map.dayNumber == 1)
        #expect(!map.isToday)
        #expect(map.title(.english) == "Day 1 map")
        #expect(map.accessibilityLabel(.english) == "Day 1 map, 1 place")
    }

    @Test func noCardWithoutPlacedStopsAfterTheTripOrWithoutAPlan() throws {
        let unplaced = [stop("2a", "故宫博物院", nil)]
        #expect(LioTodayMap(list: try list(plan(day2: unplaced), on: "2026-12-09"), language: .chinese) == nil)
        #expect(LioTodayMap(list: try list(plan(day2: []), on: "2026-12-20"), language: .chinese) == nil)
        #expect(LioTodayMap(list: LioTripChecklist(.init(now: .now)), language: .chinese) == nil)
    }

    @Test func aChatPlanWithoutPlacesHasNoCard() throws {
        let chat = LioPlanSummary(tripID: "c", tripVersion: 1, title: "北京", startDate: "2026-12-08", undated: false, days: [
            .init(number: 1, date: "2026-12-08", items: [.init(id: "a", label: "故宫", startTime: nil, endTime: nil, fixed: nil)]),
        ])
        #expect(LioTodayMap(list: try list(chat, on: "2026-12-08"), language: .chinese) == nil)
    }

    /// #2826: the sheet's places are the map's points: same ids, days and stop numbers; an unplaced stop is listed
    /// with no position.
    @Test func theSheetPlacesMatchTheWholeTripPoints() throws {
        let day2 = [stop("2a", "故宫博物院", (39.9163, 116.3972)), stop("2b", "景山公园", nil)]
        let map = try #require(LioTodayMap(list: try list(plan(day2: day2), on: "2026-12-09"), language: .chinese))
        let points = map.wholeTrip.days.flatMap { day in day.points.map { (day.number, $0) } }
        #expect(map.places.map(\.id) == points.map(\.1.id))
        for (dayNumber, point) in points {
            let place = try #require(map.places.first { $0.id == point.id })
            #expect(place.day == dayNumber)
            #expect(place.number == point.number)
            #expect((place.coordinate == nil) == (point.coordinate == nil))
        }
        #expect(LioTripMapPlaces.places(map.places, day: map.dayNumber).map(\.nameZH) == ["故宫博物院", "景山公园"])
    }

    @Test func standaloneTodayMapKeepsMatchedAddressesWithoutPins() throws {
        let flags = LioRedesignFlags(info: [LioRedesignFlags.Flag.todayMap.rawValue: "YES"])
        #expect(!LioTodayMap.opensSheet(flags))
        let unplaced = [true, false].map { matched in
            LioRichItinerary.Stop(id: matched ? "2b" : "2c", kind: .sight, text: "", time: nil,
                                  place: .init(nameZH: "景山公园", nameEN: "Jingshan Park", address: "景山西街44号",
                                               matched: matched, point: nil), note: nil, tip: nil)
        }
        let day = [stop("2a", "故宫博物院", (39.9163, 116.3972))] + unplaced
        let map = try #require(LioTodayMap(list: try list(plan(day2: day), on: "2026-12-09"), language: .chinese))
        for input in [map.today, map.wholeTrip] {
            let rows = LioTripMapScene(input, language: .chinese).unplaced
            #expect(rows.map(\.pointID) == ["2b", "2c"])
            let addresses = rows.map { row in map.places.first { $0.id == row.pointID }?.address }
            #expect(addresses == ["景山西街44号", nil])
        }
    }

    /// #2826: the card opens the trip map's sheet only when both maps are on; with the today map alone it keeps its page.
    @Test func theCardOpensTheSheetOnlyWithBothFlags() {
        let today = LioRedesignFlags.Flag.todayMap.rawValue, sheet = LioRedesignFlags.Flag.tripMapSheet.rawValue
        #expect(LioTodayMap.opensSheet(LioRedesignFlags(info: [today: "YES", sheet: "YES"])))
        #expect(!LioTodayMap.opensSheet(LioRedesignFlags(info: [today: "YES"])))
        #expect(!LioTodayMap.opensSheet(LioRedesignFlags(info: [sheet: "YES"])))
        #expect(!LioTodayMap.opensSheet(LioRedesignFlags(info: [:])))
    }

    /// #2871: the today map's full-screen sheet hides the home like a pushed page does, so the arrival-day welcome waits.
    @Test func theTodayMapSheetHidesTheHome() {
        #expect(LioTripHomeVisibility.isVisible(pushed: false, sheet: false, medicalCard: false, confirmsEnd: false,
                                                todayMapFullScreen: false))
        #expect(!LioTripHomeVisibility.isVisible(pushed: false, sheet: false, medicalCard: false, confirmsEnd: false,
                                                 todayMapFullScreen: true))
        for covered in [(true, false, false, false), (false, true, false, false), (false, false, true, false), (false, false, false, true)] {
            #expect(!LioTripHomeVisibility.isVisible(pushed: covered.0, sheet: covered.1, medicalCard: covered.2,
                                                     confirmsEnd: covered.3, todayMapFullScreen: false))
        }
    }
}
