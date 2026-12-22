import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

struct LioTripHomeTabsTests {
    private let zone = TimeZone(identifier: "Asia/Shanghai")!

    private func stop(
        _ id: String,
        zh: String,
        en: String,
        point: (Double, Double)?,
        time: String? = nil
    ) -> LioRichItinerary.Stop {
        LioRichItinerary.Stop(
            id: id,
            kind: .sight,
            text: "",
            time: time,
            place: .init(
                nameZH: zh,
                nameEN: en,
                address: point == nil ? nil : zh,
                matched: point != nil,
                point: point.map { LioItinerary.Point(latitude: $0.0, longitude: $0.1) }
            ),
            note: nil,
            tip: nil,
            fixed: nil
        )
    }

    private func multiCityPlan() -> LioPlanSummary {
        let days = [
            LioRichItinerary.Day(
                number: 1,
                date: "2026-12-08",
                theme: "Imperial centre",
                area: "Beijing",
                stops: [
                    stop("1a", zh: "故宫博物院", en: "Palace Museum", point: (39.9163, 116.3972), time: "09:00"),
                    stop("1b", zh: "景山公园", en: "Jingshan Park", point: nil, time: "14:00"),
                ],
                legs: []
            ),
            LioRichItinerary.Day(
                number: 2,
                date: "2026-12-09",
                theme: "Riverfront",
                area: "Shanghai",
                stops: [
                    stop("2a", zh: "外滩", en: "The Bund", point: (31.2400, 121.4900), time: "10:00"),
                ],
                legs: []
            ),
            LioRichItinerary.Day(
                number: 3,
                date: "2026-12-10",
                theme: "Old town",
                area: "Shanghai",
                stops: [
                    stop("3a", zh: "豫园", en: "Yu Garden", point: nil, time: "11:00"),
                ],
                legs: []
            ),
        ]
        return LioPlanSummary(
            tripID: "trip-multi",
            tripVersion: 1,
            source: .template,
            startDate: "2026-12-08",
            itinerary: LioRichItinerary(
                title: "Beijing & Shanghai",
                undated: false,
                days: days,
                lodgingArea: "",
                hotels: []
            )
        )
    }

    private func checklist(plan: LioPlanSummary, on dayText: String) throws -> LioTripChecklist {
        let today = try #require(LioTripDay(dayText))
        let profile = LioTripProfile(
            arrival: LioTripDay("2026-12-08"),
            stayDays: 3,
            cityID: "beijing",
            startedAt: today.adding(days: -10).start(in: zone)
        )
        return LioTripChecklist(.init(
            now: today.start(in: zone).addingTimeInterval(9 * 3600),
            timeZone: zone,
            profile: profile,
            plans: [plan]
        ))
    }

    private func snapshot(factsJSON: String?, wishes: [(id: String, text: String)] = []) throws -> JourneyV1.Snapshot {
        let factsField: String
        if let factsJSON {
            factsField = #"{"needs_version":2,"fields":\#(factsJSON)}"#
        } else {
            factsField = "null"
        }
        let wishRows = wishes.map { wish in
            #"{"wish_id":"\#(wish.id)","text":"\#(wish.text)","place":null,"note":null,"origin":"user","added_at":"2026-12-01T09:00:00Z"}"#
        }.joined(separator: ",")
        let json = """
        {
          "version": "journey.1",
          "journey": {
            "journey_id": "j-1",
            "state": "active",
            "origin": "user",
            "created_at": "2026-12-01T09:00:00Z",
            "last_active_at": "2026-12-01T09:00:00Z"
          },
          "trip": null,
          "facts": \(factsField),
          "wishes": [\(wishRows)],
          "proposals": []
        }
        """
        return try JourneyV1.snapshot(Data(json.utf8))
    }

    // MARK: - Segment metadata & copy

    @Test func segmentsHaveFixedOrderBilingualTitlesAndStableIDs() {
        #expect(LioTripsSegment.allCases == [.today, .itinerary, .map])
        #expect(LioTripsSegment.today.title(.english) == "Today")
        #expect(LioTripsSegment.today.title(.chinese) == "今天")
        #expect(LioTripsSegment.itinerary.title(.english) == "Itinerary")
        #expect(LioTripsSegment.itinerary.title(.chinese) == "行程")
        #expect(LioTripsSegment.map.title(.english) == "Map")
        #expect(LioTripsSegment.map.title(.chinese) == "地图")

        #expect(LioTripsSegment.today.accessibilityIdentifier == "lio.trips.segment.today")
        #expect(LioTripsSegment.itinerary.accessibilityIdentifier == "lio.trips.segment.itinerary")
        #expect(LioTripsSegment.map.accessibilityIdentifier == "lio.trips.segment.map")

        for segment in LioTripsSegment.allCases {
            #expect(!segment.title(.english).isEmpty)
            #expect(!segment.title(.chinese).isEmpty)
        }
    }

    // MARK: - Default landing & manual session persistence

    @Test func initialSegmentResolvesEveryPhaseAndNoTrip() {
        // Before trip with a trip -> Itinerary
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: 10), hasTrip: true, manualChoice: nil) == .itinerary)
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: true, manualChoice: nil) == .itinerary)

        // Arrival, in China, departure, ended -> Today
        #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: true, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 2), hasTrip: true, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 3), hasTrip: true, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .ended, hasTrip: true, manualChoice: nil) == .today)

        // No trip -> Today (even in beforeTrip phase)
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: false, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: false, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 1), hasTrip: false, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 1), hasTrip: false, manualChoice: nil) == .today)
        #expect(LioTripsInitialSegment.resolve(phase: .ended, hasTrip: false, manualChoice: nil) == .today)

        // Manual choice overrides default across all phases
        for choice in LioTripsSegment.allCases {
            #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: 5), hasTrip: true, manualChoice: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: true, manualChoice: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 2), hasTrip: true, manualChoice: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 3), hasTrip: true, manualChoice: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: false, manualChoice: choice) == choice)
        }
    }

    @Test func sessionKeepsManualChoiceOnRefreshAndResetsOnTripOrAccountChange() {
        var session = LioTripsTabSession()
        let firstSync = session.sync(tripID: "trip-a", accountKey: "acct-1")
        #expect(firstSync)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 7), hasTrip: true) == .itinerary)

        session.select(.today)
        // Refresh on same trip and same account preserves manual selection
        let refreshSync = session.sync(tripID: "trip-a", accountKey: "acct-1")
        #expect(!refreshSync)
        #expect(session.manualChoice == .today)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 7), hasTrip: true) == .today)

        // Today mini-map tap jumps straight to .map locked to day 2
        session.openMap(day: 2)
        #expect(session.manualChoice == .map)
        #expect(session.mapScope == .day(2))
        let sameTripSync = session.sync(tripID: "trip-a", accountKey: "acct-1")
        #expect(!sameTripSync)
        #expect(session.mapScope == .day(2))

        // Switching trip ID resets manual choice and map filter
        let nextTripSync = session.sync(tripID: "trip-b", accountKey: "acct-1")
        #expect(nextTripSync)
        #expect(session.manualChoice == nil)
        #expect(session.mapScope == .wholeTrip)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 3), hasTrip: true) == .itinerary)

        // Switching account resets manual choice and map filter even if trip ID matches
        session.select(.map)
        session.selectMapScope(.city("Shanghai"))
        let nextAccountSync = session.sync(tripID: "trip-b", accountKey: "acct-2")
        #expect(nextAccountSync)
        #expect(session.manualChoice == nil)
        #expect(session.mapScope == .wholeTrip)

        // Sign-out / end trip clears state
        session.select(.itinerary)
        session.reset()
        #expect(session.tripID == nil)
        #expect(session.accountKey == nil)
        #expect(session.manualChoice == nil)
        #expect(session.mapScope == .wholeTrip)
    }

    // MARK: - Map projection & Today single-source parity

    @Test func mapProjectionFiltersWholeTripCityAndDayWithoutFabricatingCoordinates() throws {
        let plan = multiCityPlan()
        let projection = LioTripsMapProjection(plan: plan, language: .english)

        #expect(projection.cities == ["Beijing", "Shanghai"])
        #expect(projection.dayNumbers == [1, 2, 3])

        let wholeScene = LioTripMapScene(projection.input(for: .wholeTrip), language: .english)
        #expect(wholeScene.pins.map(\.id) == ["1a", "2a"])
        #expect(wholeScene.unplaced.map(\.pointID) == ["1b", "3a"])

        let beijingScene = LioTripMapScene(projection.input(for: .city("Beijing")), language: .english)
        #expect(beijingScene.pins.map(\.id) == ["1a"])
        #expect(beijingScene.unplaced.map(\.pointID) == ["1b"])
        #expect(projection.hasCoordinates(for: .city("Beijing"), language: .english))

        let shanghaiScene = LioTripMapScene(projection.input(for: .city("Shanghai")), language: .english)
        #expect(shanghaiScene.pins.map(\.id) == ["2a"])
        #expect(shanghaiScene.unplaced.map(\.pointID) == ["3a"])

        // Day 3 has a stop with nil coordinates -> honest empty scene with unplaced row, no fabricated pin
        let day3Scene = LioTripMapScene(projection.input(for: .day(3)), language: .english)
        #expect(day3Scene.isEmpty)
        #expect(day3Scene.emptyMessage == .noCoordinates)
        #expect(day3Scene.unplaced.map(\.pointID) == ["3a"])
        #expect(!projection.hasCoordinates(for: .day(3), language: .english))

        // Unknown city/day safely falls back to wholeTrip
        #expect(projection.resolvedScope(.city("Chengdu")) == .wholeTrip)
        #expect(projection.resolvedScope(.day(99)) == .wholeTrip)
    }

    @Test func mapProjectionMatchesTodayMapCardAndHandlesNoTripHonestly() throws {
        let plan = multiCityPlan()
        let list = try checklist(plan: plan, on: "2026-12-09")
        let todayMap = try #require(LioTodayMap(list: list, language: .english))
        let projection = LioTripsMapProjection(checklist: list, language: .english)

        var session = LioTripsTabSession(tripID: plan.tripID, accountKey: "acct-1")
        session.openMap(day: todayMap.dayNumber)
        #expect(session.activeSegment(phase: list.phase, hasTrip: list.hasTrip) == .map)
        #expect(session.mapScope == .day(2))
        #expect(projection.input(for: session.mapScope) == todayMap.today)
        #expect(projection.places(for: session.mapScope) == LioTripMapPlaces.places(todayMap.places, day: todayMap.dayNumber))

        // Empty / no-trip projection stays empty without crashing or inventing pins
        let empty = LioTripsMapProjection(plan: nil, language: .chinese)
        #expect(empty.cities.isEmpty)
        #expect(empty.dayNumbers.isEmpty)
        #expect(empty.places.isEmpty)
        #expect(!empty.hasCoordinates(for: .wholeTrip, language: .chinese))
        let emptyScene = LioTripMapScene(empty.input(for: .wholeTrip), language: .chinese)
        #expect(emptyScene.isEmpty)
        #expect(emptyScene.emptyMessage == .noStops)
    }

    @Test func canvasProjectionReadsCitySegmentsAndKeepsUnplacedStopsHonest() {
        var canvas = LioTripCanvas(emptyTripID: "multi-canvas", title: "China")
        canvas.segments = [
            .init(
                id: "seg-bj",
                name: "Beijing",
                days: [
                    .init(
                        id: "d1",
                        date: "2026-12-08",
                        theme: "",
                        area: "",
                        points: [
                            .init(id: "p1", placeID: nil, nameZH: "故宫", nameEN: "Palace Museum", address: nil,
                                  coordinate: .init(latitude: 39.9163, longitude: 116.3972), time: "09:00", kind: .sight, origin: .user),
                        ]
                    ),
                ]
            ),
            .init(
                id: "seg-cd",
                name: "Chengdu",
                days: [
                    .init(
                        id: "d2",
                        date: "2026-12-09",
                        theme: "",
                        area: "",
                        points: [
                            .init(id: "p2", placeID: nil, nameZH: "宽窄巷子", nameEN: "Kuanzhai Alley", address: nil,
                                  coordinate: nil, time: "15:00", kind: .sight, origin: .user),
                        ]
                    ),
                ]
            ),
        ]
        let projection = LioTripsMapProjection(canvas: canvas, language: .english)
        #expect(projection.cities == ["Beijing", "Chengdu"])
        #expect(projection.hasCoordinates(for: .city("Beijing"), language: .english))
        #expect(!projection.hasCoordinates(for: .city("Chengdu"), language: .english))
    }

    // MARK: - Wishes vs self-reported booking status separation

    @Test func bookingStatusReadsOnlyFactsFixedItemsSeparatelyFromWishes() throws {
        let factsJSON = """
        {
          "fixed_items": [
            {
              "item_id": "hotel-1",
              "kind": "hotel",
              "description": "Hilton Beijing Wangfujing",
              "applies_to": ["self"],
              "locked": {"state": "known", "value": true},
              "booking_status": {"state": "known", "value": "booked"}
            },
            {
              "item_id": "train-1",
              "kind": "transport",
              "description": "G1 Beijing to Shanghai",
              "applies_to": ["self"],
              "locked": {"state": "known", "value": false},
              "booking_status": {"state": "known", "value": "intended"}
            },
            {
              "item_id": "appt-1",
              "kind": "appointment",
              "description": "Unconfirmed museum hold",
              "applies_to": ["self"],
              "locked": {"state": "unknown"},
              "booking_status": {"state": "unknown"}
            }
          ]
        }
        """
        let snap = try snapshot(
            factsJSON: factsJSON,
            wishes: [("w-1", "Jingshan Park"), ("w-2", "Yu Garden")]
        )
        let items = LioTripsFactsProjection.fixedItems(from: snap)
        #expect(items.count == 2)
        #expect(items[0].id == "hotel-1")
        #expect(items[0].bookingStatus == .booked)
        #expect(items[0].bookingStatus.label(.chinese) == "已预订")
        #expect(items[1].id == "train-1")
        #expect(items[1].bookingStatus == .intended)

        let summary = LioTripsOverviewSummary.make(
            plan: multiCityPlan(),
            journeySnapshot: snap,
            language: .chinese
        )
        #expect(summary.cities == ["Beijing", "Shanghai"])
        #expect(summary.dayCount == 3)
        #expect(summary.stopCount == 4)
        #expect(summary.wishCount == 2)
        #expect(summary.bookedCount == 1)
        #expect(summary.summaryLine(.chinese).contains("想去 2 个"))
        #expect(summary.summaryLine(.chinese).contains("已预订 1 项"))
        #expect(summary.summaryLine(.english).contains("3 days"))
        #expect(summary.summaryLine(.english).contains("4 stops"))
        #expect(summary.summaryLine(.english).contains("2 want to go"))
        #expect(summary.summaryLine(.english).contains("1 booked"))
    }
}
