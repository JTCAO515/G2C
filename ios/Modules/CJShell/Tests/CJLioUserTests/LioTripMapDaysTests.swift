import Foundation
import Testing
@testable import CJLioUser

/// #2695: the trip map one day at a time, and leg labels only where they clear the markers.
struct LioTripMapDaysTests {
    private typealias Point = LioTripMapInput.Point
    private typealias Day = LioTripMapInput.Day
    private typealias Segment = LioTripMapInput.Segment

    private func point(_ id: String, _ number: Int, _ lat: Double?, _ lng: Double?) -> Point {
        Point(id: id, name: id, latitude: lat, longitude: lng, number: number)
    }

    /// Day 1: two points 0.1° apart with a labelled leg. Day 2: two points next to each other (a short leg) and one
    /// far away (a long leg), both labelled.
    private var input: LioTripMapInput {
        LioTripMapInput(days: [
            Day(number: 1, colorSlot: 0, points: [point("a", 1, 39.70, 116.30), point("b", 2, 39.80, 116.30)],
                segments: [Segment(fromID: "a", toID: "b", label: "Walk 15 min")]),
            Day(number: 2, colorSlot: 1, points: [point("c", 1, 39.900, 116.400), point("d", 2, 39.901, 116.401),
                                                   point("e", 3, 40.000, 116.500)],
                segments: [Segment(fromID: "c", toID: "d", label: "Walk 2 min"),
                           Segment(fromID: "d", toID: "e", label: "Taxi 30 min")]),
        ])
    }

    @Test func oneDayDrawsOnlyThatDayAndZoomsToIt() {
        let scene = LioTripMapScene(input.shown(day: 2), language: .english)
        #expect(Set(scene.pins.map(\.dayNumber)) == [2])
        #expect(scene.pins.map(\.id) == ["c", "d", "e"])
        let whole = LioTripMapScene(input, language: .english)
        #expect(scene.fit != whole.fit)
        #expect(LioTripMapScene(input.shown(day: 9), language: .english).isEmpty)
    }

    @Test func allDaysDrawEveryPointWithoutLegLabels() {
        let scene = LioTripMapScene(input.shown(day: nil), language: .english)
        #expect(scene.pins.count == 5)
        #expect(scene.lines.count == 3)
        #expect(scene.lines.allSatisfy { $0.label == nil })
        #expect(scene.legend.map(\.dayNumber) == [1, 2])
    }

    @Test func inADayOnlyLabelsLongEnoughToClearTheMarkersStay() {
        let day2 = LioTripMapScene(input.shown(day: 2), language: .english)
        #expect(day2.lines.map(\.label) == [nil, "Taxi 30 min"])
        let day1 = LioTripMapScene(input.shown(day: 1), language: .english)
        #expect(day1.lines.map(\.label) == ["Walk 15 min"])
    }

    @Test func pointsWithoutAPositionKeepTheirLabelsOutOfTheWay() {
        let unplaced = LioTripMapInput(days: [Day(number: 1, colorSlot: 0, points: [point("a", 1, nil, nil), point("b", 2, nil, nil)],
                                                  segments: [Segment(fromID: "a", toID: "b", label: "Walk")])])
        #expect(unplaced.labelsClearOfMarkers == unplaced)
    }

    @Test func theMapOpensOnTodayDayOneBeforeAndEveryDayAfter() throws {
        let dates: [String?] = ["2026-12-08", "2026-12-09", "2026-12-10"]
        let numbers = [1, 2, 3]
        func day(_ text: String) throws -> LioTripDay { try #require(LioTripDay(text)) }
        #expect(LioTripMapDays.initialDay(dates: dates, numbers: numbers, today: try day("2026-12-09")) == 2)
        #expect(LioTripMapDays.initialDay(dates: dates, numbers: numbers, today: try day("2026-11-30")) == 1)
        #expect(LioTripMapDays.initialDay(dates: dates, numbers: numbers, today: try day("2026-12-20")) == nil)
        #expect(LioTripMapDays.initialDay(dates: [nil, nil], numbers: [1, 2], today: try day("2026-12-20")) == 1)
        #expect(LioTripMapDays.initialDay(dates: [], numbers: [], today: try day("2026-12-20")) == nil)
    }

    @Test func aChosenDayWithNothingOnTheMapFallsBackToEveryDay() {
        #expect(LioTripMapDays.shown(2, in: [1, 2, 3]) == 2)
        #expect(LioTripMapDays.shown(4, in: [1, 2, 3]) == nil)
        #expect(LioTripMapDays.shown(nil, in: [1, 2]) == nil)
    }
}
