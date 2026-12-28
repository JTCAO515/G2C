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

    // MARK: - Segment metadata & copy (Plan E: Now / Full Plan)

    @Test func segmentsHaveFixedOrderBilingualTitlesAndStableIDs() {
        #expect(LioTripsSegment.allCases == [.now, .fullPlan])
        #expect(LioTripsSegment.now.title(.english) == "Now")
        #expect(LioTripsSegment.now.title(.chinese) == "此刻")
        #expect(LioTripsSegment.fullPlan.title(.english) == "Full Plan")
        #expect(LioTripsSegment.fullPlan.title(.chinese) == "全程")

        #expect(LioTripsSegment.now.accessibilityIdentifier == "lio.trips.segment.now")
        #expect(LioTripsSegment.fullPlan.accessibilityIdentifier == "lio.trips.segment.full-plan")

        for segment in LioTripsSegment.allCases {
            for language in LioLanguage.allCases {
                #expect(!segment.title(language).isEmpty)
            }
        }
    }

    // MARK: - Default landing & manual session persistence

    @Test func initialSegmentResolvesEveryPhaseAndNoTrip() {
        // Before trip with a trip -> Full Plan
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: 10), hasTrip: true, lockedSegment: nil) == .fullPlan)
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: true, lockedSegment: nil) == .fullPlan)

        // Arrival, in China, departure, ended -> Now
        #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: true, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 2), hasTrip: true, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 3), hasTrip: true, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .ended, hasTrip: true, lockedSegment: nil) == .now)

        // No trip -> Now (even in beforeTrip phase)
        #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: false, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: false, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 1), hasTrip: false, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 1), hasTrip: false, lockedSegment: nil) == .now)
        #expect(LioTripsInitialSegment.resolve(phase: .ended, hasTrip: false, lockedSegment: nil) == .now)

        // Locked choice overrides default across all phases
        for choice in LioTripsSegment.allCases {
            #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: 5), hasTrip: true, lockedSegment: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .arrivalDay, hasTrip: true, lockedSegment: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .inChina(day: 2), hasTrip: true, lockedSegment: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .departureDay(day: 3), hasTrip: true, lockedSegment: choice) == choice)
            #expect(LioTripsInitialSegment.resolve(phase: .beforeTrip(daysToGo: nil), hasTrip: false, lockedSegment: choice) == choice)
        }
    }

    @Test func sessionKeepsManualChoiceOnRefreshAndResetsOnTripOrAccountChange() {
        var session = LioTripsTabSession()
        let firstSync = session.sync(tripID: "trip-a", accountKey: "acct-1", phase: .beforeTrip(daysToGo: 7), hasTrip: true)
        #expect(firstSync)
        #expect(session.hasUserOrSessionSelectedMode)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 7), hasTrip: true) == .fullPlan)
        // Phase tick during same session must NOT auto-jump away from latched .fullPlan
        #expect(session.activeSegment(phase: .inChina(day: 1), hasTrip: true) == .fullPlan)

        session.select(.now)
        // Refresh on same trip and same account preserves manual selection
        let refreshSync = session.sync(tripID: "trip-a", accountKey: "acct-1", phase: .beforeTrip(daysToGo: 7), hasTrip: true)
        #expect(!refreshSync)
        #expect(session.lockedSegment == .now)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 7), hasTrip: true) == .now)

        // Opening fullscreen map overlay locked to day 2 does NOT alter lockedSegment
        session.openMap(day: 2)
        #expect(session.isMapOverlayPresented)
        #expect(session.lockedSegment == .now)
        #expect(session.mapScope == .day(2))
        let sameTripSync = session.sync(tripID: "trip-a", accountKey: "acct-1", phase: .inChina(day: 2), hasTrip: true)
        #expect(!sameTripSync)
        #expect(session.mapScope == .day(2))
        #expect(session.isMapOverlayPresented)
        session.closeMapOverlay()
        #expect(!session.isMapOverlayPresented)
        #expect(session.lockedSegment == .now)

        // Switching trip ID resets locked choice, closes map overlay, and resets map filter
        let nextTripSync = session.sync(tripID: "trip-b", accountKey: "acct-1")
        #expect(nextTripSync)
        #expect(!session.hasUserOrSessionSelectedMode)
        #expect(session.lockedSegment == nil)
        #expect(!session.isMapOverlayPresented)
        #expect(session.mapScope == .wholeTrip)
        #expect(session.activeSegment(phase: .beforeTrip(daysToGo: 3), hasTrip: true) == .fullPlan)

        // Switching account resets locked choice and map filter even if trip ID matches
        session.select(.fullPlan)
        session.openMapOverlay(scope: .city("Shanghai"))
        let nextAccountSync = session.sync(tripID: "trip-b", accountKey: "acct-2")
        #expect(nextAccountSync)
        #expect(session.lockedSegment == nil)
        #expect(!session.isMapOverlayPresented)
        #expect(session.mapScope == .wholeTrip)

        // Sign-out / end trip clears state
        session.select(.fullPlan)
        session.openMapOverlay()
        session.reset()
        #expect(session.tripID == nil)
        #expect(session.accountKey == nil)
        #expect(session.lockedSegment == nil)
        #expect(!session.isMapOverlayPresented)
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
        #expect(session.isMapOverlayPresented)
        #expect(session.activeSegment(phase: list.phase, hasTrip: list.hasTrip) == .now)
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

    @Test func fixedItemsStrictJSONFiltersCancelledAndMalformedEntries() throws {
        let factsJSON = """
        {
          "fixed_items": [
            {
              "item_id": "hotel-c",
              "kind": "hotel",
              "description": "Old Hotel",
              "applies_to": ["self"],
              "locked": {"state": "known", "value": false},
              "booking_status": {"state": "known", "value": "cancelled"}
            },
            {
              "item_id": "bad-status",
              "kind": "hotel",
              "description": "Unknown Status",
              "booking_status": {"state": "known", "value": "pending"}
            },
            {
              "item_id": "",
              "kind": "hotel",
              "description": "Empty ID",
              "booking_status": {"state": "known", "value": "booked"}
            },
            {
              "item_id": 123,
              "kind": "hotel",
              "description": "Non-string ID",
              "booking_status": {"state": "known", "value": "booked"}
            },
            {
              "item_id": "bad-state",
              "kind": "hotel",
              "description": "Uncertain Status",
              "booking_status": {"state": "uncertain", "note": "maybe"}
            }
          ]
        }
        """
        let snap = try snapshot(factsJSON: factsJSON)
        let items = LioTripsFactsProjection.fixedItems(from: snap)
        #expect(items.count == 1)
        #expect(items[0].id == "hotel-c")
        #expect(items[0].bookingStatus == .cancelled)
        #expect(items[0].bookingStatus.label(.chinese) == "已取消")
    }

    // MARK: - Change board isolation & embedded map canvas withdrawal boundaries

    private static var repoRoot: URL {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        return root
    }

    private static func journeyJSON(
        journeyID: String = "j-1",
        tripID: String? = "trip-j-1",
        tripVersion: Int = 1,
        tripTitleSuffix: String = "",
        proposalRef: String? = "p-1"
    ) throws -> String {
        let tripObject: Any
        if let tripID {
            let data = try Data(contentsOf: repoRoot.appendingPathComponent("contracts/trip/structured-examples.4.json"))
            let file = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
            let cases = try #require(file["cases"] as? [String: [String: Any]])
            var content = try #require(cases["matched"]?["content"] as? [String: Any])
            if !tripTitleSuffix.isEmpty, let title = content["title"] as? String {
                content["title"] = title + tripTitleSuffix
            }
            let contentData = try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
            let hash = try RichStructuredTripDocument.decode(contentData).contentSHA256
            tripObject = [
                "trip_id": tripID,
                "version": tripVersion,
                "content_sha256": hash,
                "content": content,
                "origins": [String: Any](),
            ] as [String: Any]
        } else {
            tripObject = NSNull()
        }
        let proposalObject: Any
        if let proposalRef {
            proposalObject = [[
                "proposal_ref": proposalRef,
                "base_version": 1,
                "expires_at": "2026-12-09T04:00:00Z",
                "summary": "加天坛",
                "ops": [[
                    "op": 0,
                    "depends_on": [Int](),
                    "diff": [[
                        "op": 0,
                        "kind": "add_item",
                        "item": "n1",
                        "before": NSNull(),
                        "after": ["day": 1, "time": NSNull(), "name": "天坛 / Temple of Heaven"],
                        "time_cleared": false,
                    ] as [String: Any]],
                ] as [String: Any]],
            ] as [String: Any]]
        } else {
            proposalObject = [Any]()
        }
        let root: [String: Any] = [
            "version": "journey.1",
            "journey": [
                "journey_id": journeyID,
                "state": "active",
                "origin": "user",
                "created_at": "2026-12-01T09:00:00Z",
                "last_active_at": "2026-12-01T09:00:00Z",
            ],
            "trip": tripObject,
            "facts": ["needs_version": 1, "fields": [String: Any]()],
            "wishes": [Any](),
            "proposals": proposalObject,
        ]
        let jsonData = try JSONSerialization.data(withJSONObject: root, options: [.sortedKeys, .withoutEscapingSlashes])
        return String(decoding: jsonData, as: UTF8.self)
    }

    @MainActor
    private func makeJourneyStore(_ server: LioJourneyStoreTests.Server) -> LioJourneyStore {
        let client = LioJourneyClient(
            baseURL: URL(string: "https://fixture.invalid")!,
            isCurrent: { true },
            bearer: { "synthetic" },
            exchange: server.exchange
        )
        return LioJourneyStore(client: client, pause: { _ in })
    }

    private func chatPlan(
        tripID: String = "trip-chat-1",
        version: Int64 = 1,
        point: (Double, Double)? = (39.9163, 116.3972),
        address: String? = "景山前街4号"
    ) -> LioPlanSummary {
        let chatStop = LioRichItinerary.Stop(
            id: "s1",
            kind: .sight,
            text: "",
            time: "09:00",
            place: .init(
                nameZH: "故宫博物院",
                nameEN: "Palace Museum",
                address: address,
                matched: point != nil,
                point: point.map { LioItinerary.Point(latitude: $0.0, longitude: $0.1) }
            ),
            note: nil,
            tip: nil,
            fixed: nil
        )
        let day = LioRichItinerary.Day(number: 1, date: "2026-12-08", theme: "Centre", area: "Beijing", stops: [chatStop], legs: [])
        return LioPlanSummary(
            tripID: tripID,
            tripVersion: version,
            source: .chat,
            startDate: "2026-12-08",
            itinerary: LioRichItinerary(title: "Beijing", undated: false, days: [day], lodgingArea: "", hotels: [])
        )
    }

    @MainActor @Test func changeBoardGateDropsActedOnCardOnAccessRefusalAndRestoresFresh() async throws {
        for refusalStatus in [401, 403] {
            let server = LioJourneyStoreTests.Server()
            let owner = UUID()
            let store = makeJourneyStore(server)
            let storeID = UUID()
            server.script = [
                .json(try Self.journeyJSON(journeyID: "j-1", proposalRef: "p-1")),
                .json(#"{"action_id":"a-1","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#),
                .json(try Self.journeyJSON(journeyID: "j-1", proposalRef: nil)),
                .status(refusalStatus, "{}"),
                .json(try Self.journeyJSON(journeyID: "j-1", proposalRef: "p-1")),
            ]
            #expect(await store.refresh(owner: owner))

            let initial = LioTripChangeBoardGate.sync(
                existing: nil,
                existingScope: nil,
                journey: store,
                storeID: storeID,
                language: .chinese
            )
            let board = try #require(initial.board)
            let flow = try #require(board.flows.first)
            #expect(LioTripChangeBoardGate.activeBoard(board, boardScope: initial.scope, journey: store, storeID: storeID, journeyActive: true) === board)

            // Decline so retainForSnapshot(nil) would normally keep the card visible.
            await flow.declineAll()
            #expect(flow.status == .declined)
            #expect(flow.retainForSnapshot(nil))

            // 401/403 triggers accessRefused and visibleSnapshot == nil.
            _ = await store.refresh(owner: owner)
            #expect(store.accessRefused)
            #expect(store.visibleSnapshot == nil)
            #expect(!LioTripChangeBoardGate.allowsJourney(store))

            // Synchronously hidden BEFORE sync runs (no one-frame flash).
            #expect(LioTripChangeBoardGate.activeBoard(board, boardScope: initial.scope, journey: store, storeID: storeID, journeyActive: true) == nil)

            // Sync discards the old board and all of its flows completely.
            let refusedSync = LioTripChangeBoardGate.sync(
                existing: board,
                existingScope: initial.scope,
                journey: store,
                storeID: storeID,
                language: .chinese
            )
            #expect(refusedSync.board == nil)
            #expect(refusedSync.scope == nil)

            // Later recovery on the same journey ID creates a brand-new board and fresh undecided flow.
            #expect(await store.refresh(owner: owner))
            let recovered = LioTripChangeBoardGate.sync(
                existing: refusedSync.board,
                existingScope: refusedSync.scope,
                journey: store,
                storeID: storeID,
                language: .chinese
            )
            let freshBoard = try #require(recovered.board)
            #expect(freshBoard !== board)
            #expect(freshBoard.flows.first?.status == nil)
        }
    }

    @MainActor @Test func changeBoardGateIsolatesStoreOwnerStoreIDJourneyIDAndInstance() async throws {
        let server = LioJourneyStoreTests.Server()
        let ownerA = UUID()
        let ownerB = UUID()
        let storeA = makeJourneyStore(server)
        let storeID1 = UUID()
        let storeID2 = UUID()

        server.script = [
            .json(try Self.journeyJSON(journeyID: "j-1", proposalRef: "p-1")),
            .json(#"{"action_id":"a-1","state":"saved","reason":null,"trip":null,"needs_version":null,"diff":[],"summary":""}"#),
            .json(try Self.journeyJSON(journeyID: "j-1", proposalRef: nil)),
            .json(try Self.journeyJSON(journeyID: "j-2", proposalRef: "p-1")),
            .offline,
            .json(try Self.journeyJSON(journeyID: "j-2", proposalRef: "p-1")),
        ]
        #expect(await storeA.refresh(owner: ownerA))

        let syncedA = LioTripChangeBoardGate.sync(
            existing: nil,
            existingScope: nil,
            journey: storeA,
            storeID: storeID1,
            language: .english
        )
        let boardA = try #require(syncedA.board)
        await boardA.flows[0].declineAll()
        #expect(boardA.flows[0].status == .declined)

        // Switching local storeID hides boardA immediately and forces a fresh board.
        #expect(LioTripChangeBoardGate.activeBoard(boardA, boardScope: syncedA.scope, journey: storeA, storeID: storeID2, journeyActive: true) == nil)
        let syncedStoreID2 = LioTripChangeBoardGate.sync(
            existing: boardA,
            existingScope: syncedA.scope,
            journey: storeA,
            storeID: storeID2,
            language: .english
        )
        let boardStoreID2 = try #require(syncedStoreID2.board)
        #expect(boardStoreID2 !== boardA)
        #expect(boardStoreID2.flows.first?.status == nil)

        // Switching journeyID on the same store instance hides the old board synchronously and discards it.
        #expect(await storeA.refresh(owner: ownerA))
        #expect(storeA.visibleSnapshot?.journey?.journeyID == "j-2")
        #expect(LioTripChangeBoardGate.activeBoard(boardStoreID2, boardScope: syncedStoreID2.scope, journey: storeA, storeID: storeID2, journeyActive: true) == nil)
        let syncedJ2 = LioTripChangeBoardGate.sync(
            existing: boardStoreID2,
            existingScope: syncedStoreID2.scope,
            journey: storeA,
            storeID: storeID2,
            language: .english
        )
        let boardJ2 = try #require(syncedJ2.board)
        #expect(boardJ2 !== boardStoreID2)
        #expect(boardJ2.flows.first?.status == nil)

        // Switching owner on the same LioJourneyStore instance drops the previous owner's snapshot and board.
        let ownerBOffline = await storeA.refresh(owner: ownerB)
        #expect(!ownerBOffline)
        #expect(storeA.visibleSnapshot == nil)
        #expect(LioTripChangeBoardGate.activeBoard(boardJ2, boardScope: syncedJ2.scope, journey: storeA, storeID: storeID2, journeyActive: true) == nil)
        let syncedOwnerB = LioTripChangeBoardGate.sync(
            existing: boardJ2,
            existingScope: syncedJ2.scope,
            journey: storeA,
            storeID: storeID2,
            language: .english
        )
        #expect(syncedOwnerB.board == nil)
        #expect(syncedOwnerB.scope == nil)
        #expect(await storeA.refresh(owner: ownerB))
        let syncedOwnerBLoaded = LioTripChangeBoardGate.sync(
            existing: syncedOwnerB.board,
            existingScope: syncedOwnerB.scope,
            journey: storeA,
            storeID: storeID2,
            language: .english
        )
        let boardOwnerB = try #require(syncedOwnerBLoaded.board)
        #expect(boardOwnerB !== boardJ2)
        #expect(boardOwnerB.flows.first?.status == nil)

        // Switching LioJourneyStore instance (different ObjectIdentifier) with identical storeID & journeyID.
        let otherServer = LioJourneyStoreTests.Server()
        otherServer.script = [.json(try Self.journeyJSON(journeyID: "j-1", proposalRef: "p-1"))]
        let storeB = makeJourneyStore(otherServer)
        #expect(await storeB.refresh(owner: ownerB))
        #expect(LioTripChangeBoardGate.activeBoard(boardA, boardScope: syncedA.scope, journey: storeB, storeID: storeID1, journeyActive: true) == nil)
        let syncedB = LioTripChangeBoardGate.sync(
            existing: boardA,
            existingScope: syncedA.scope,
            journey: storeB,
            storeID: storeID1,
            language: .english
        )
        let boardB = try #require(syncedB.board)
        #expect(boardB !== boardA)
        #expect(boardB.flows.first?.status == nil)

        // Non-journey canvas hides even a matching board.
        #expect(LioTripChangeBoardGate.activeBoard(boardB, boardScope: syncedB.scope, journey: storeB, storeID: storeID1, journeyActive: false) == nil)
    }

    @MainActor @Test func embeddedCanvasGateHidesWithdrawnSupersededUnavailableAndRefusedCoordinates() async throws {
        // 1. Chat plan withdrawn via missingDetails: raw model.canvas keeps coords, gate publishes mapCanvas with coords/address stripped.
        let initialChat = chatPlan(tripID: "trip-chat-1", version: 1, point: (39.9163, 116.3972), address: "景山前街4号")
        let chatModel = LioTripCanvasModel(plan: initialChat, store: nil)
        let healthy = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: chatModel, journey: nil, storeCurrent: nil))
        #expect(LioTripsMapProjection(canvas: healthy, language: .english).hasCoordinates(for: .wholeTrip, language: .english))

        chatModel.receive(initialChat, missingDetails: ["trip-chat-1"])
        #expect(chatModel.sourceUnavailable)
        #expect(chatModel.canvas.point("s1")?.coordinate != nil) // raw canvas untouched
        let withdrawn = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: chatModel, journey: nil, storeCurrent: nil))
        #expect(withdrawn.point("s1")?.coordinate == nil)
        #expect(withdrawn.point("s1")?.address == nil)
        #expect(!LioTripsMapProjection(canvas: withdrawn, language: .english).hasCoordinates(for: .wholeTrip, language: .english))

        // 2. Chat plan withdrawn via plan == nil keeps coordinates hidden on mapCanvas.
        let nilModel = LioTripCanvasModel(plan: initialChat, store: nil)
        nilModel.receive(nil)
        #expect(nilModel.sourceUnavailable)
        let nilWithdrawn = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: nilModel, journey: nil, storeCurrent: nil))
        #expect(nilWithdrawn.point("s1")?.coordinate == nil)
        #expect(nilWithdrawn.point("s1")?.address == nil)

        // 3. Conflicting/superseded local edit hides replaced stop coordinates on mapCanvas while keeping raw canvas.
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("w1-trips-fix-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let localStore = LioTripCanvasStore(directory: dir, isCurrent: { true })
        let editedModel = LioTripCanvasModel(plan: initialChat, store: localStore)
        editedModel.addWish("胡同")
        let updatedChat = chatPlan(tripID: "trip-chat-1", version: 2, point: (31.2400, 121.4900), address: "另一条路")
        editedModel.receive(updatedChat)
        #expect(editedModel.canvas.point("s1")?.coordinate?.latitude == 39.9163) // raw canvas keeps old point
        let conflictMap = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: editedModel, journey: nil, storeCurrent: nil))
        #expect(conflictMap.point("s1")?.coordinate == nil)
        #expect(conflictMap.point("s1")?.address == nil)
        #expect(!LioTripsMapProjection(canvas: conflictMap, language: .english).hasCoordinates(for: .wholeTrip, language: .english))

        // 4. Stale store clears host cache immediately.
        #expect(LioTripsEmbeddedCanvasGate.mapCanvas(for: editedModel, journey: nil, storeCurrent: false) == nil)

        // 5. Unavailable template plan publishes empty canvas (no stops or pins).
        let template = multiCityPlan()
        let templateModel = LioTripCanvasModel(plan: template, store: nil)
        templateModel.receive(template, missingDetails: [template.tripID])
        #expect(templateModel.sourceUnavailable)
        let templateMap = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: templateModel, journey: nil, storeCurrent: nil))
        #expect(templateMap.days.isEmpty)
        #expect(!LioTripsMapProjection(canvas: templateMap, language: .english).hasCoordinates(for: .wholeTrip, language: .english))

        // 6. Journey canvas clears host cache to nil on accessRefused.
        let server = LioJourneyStoreTests.Server()
        let owner = UUID()
        let journeyStore = makeJourneyStore(server)
        server.script = [
            .json(try Self.journeyJSON(journeyID: "j-1", tripID: "trip-j-1", proposalRef: nil)),
            .status(403, "{}"),
        ]
        #expect(await journeyStore.refresh(owner: owner))
        let journeyModel = LioTripCanvasModel(journey: journeyStore)
        #expect(LioTripsEmbeddedCanvasGate.mapCanvas(for: journeyModel, journey: journeyStore, storeCurrent: nil)?.days.isEmpty == false)
        _ = await journeyStore.refresh(owner: owner)
        #expect(journeyStore.accessRefused)
        #expect(LioTripsEmbeddedCanvasGate.mapCanvas(for: journeyModel, journey: journeyStore, storeCurrent: nil) == nil)

        // 7. activeCanvas never returns dangling cache when both trip IDs are nil or mismatched.
        let cachedChat = LioTripsEmbeddedCanvasGate.CachedCanvas(canvas: healthy, plan: initialChat, journeyIdentity: nil)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: nil, journeyIdentity: nil, storeCurrent: nil) == nil)
        let otherPlan = chatPlan(tripID: "other", version: 1)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: otherPlan, journeyIdentity: nil, storeCurrent: nil) == nil)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: false, plan: initialChat, journeyIdentity: nil, storeCurrent: nil) == nil)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: initialChat, journeyIdentity: nil, storeCurrent: nil) == healthy)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: initialChat, journeyIdentity: nil, storeCurrent: true) == healthy)

        // 8. activeCanvas rejects stale cache on storeCurrent == false, same-tripID version advance (v1->v2),
        //    and same-version place detail changes (#1723).
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: initialChat, journeyIdentity: nil, storeCurrent: false) == nil)
        let bumpedChat = chatPlan(tripID: "trip-chat-1", version: 2, point: (31.2400, 121.4900), address: "外滩")
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: bumpedChat, journeyIdentity: nil, storeCurrent: nil) == nil)
        let detailChangedSameVersionChat = chatPlan(tripID: "trip-chat-1", version: 1, point: nil, address: nil)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedChat, canvasEnabled: true, plan: detailChangedSameVersionChat, journeyIdentity: nil, storeCurrent: nil) == nil)

        // 9. Journey-backed cache validates DisplayIdentity (version & contentSHA256) and storeCurrent.
        let jServer = LioJourneyStoreTests.Server()
        let jOwner = UUID()
        let jStore = makeJourneyStore(jServer)
        jServer.script = [
            .json(try Self.journeyJSON(journeyID: "j-1", tripID: "trip-j-1", tripVersion: 1, proposalRef: nil)),
            .json(try Self.journeyJSON(journeyID: "j-1", tripID: "trip-j-1", tripVersion: 1, tripTitleSuffix: " (rev)", proposalRef: nil)),
            .json(try Self.journeyJSON(journeyID: "j-1", tripID: "trip-j-1", tripVersion: 2, tripTitleSuffix: " (rev)", proposalRef: nil)),
        ]
        #expect(await jStore.refresh(owner: jOwner))
        let jModel = LioTripCanvasModel(journey: jStore)
        let jCanvasV1 = try #require(LioTripsEmbeddedCanvasGate.mapCanvas(for: jModel, journey: jStore, storeCurrent: nil))
        let jIdentityV1 = try #require(jStore.displayIdentity)
        let cachedJourney = LioTripsEmbeddedCanvasGate.CachedCanvas(canvas: jCanvasV1, plan: nil, journeyIdentity: jIdentityV1)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedJourney, canvasEnabled: true, plan: nil, journeyIdentity: jIdentityV1, storeCurrent: nil) == jCanvasV1)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedJourney, canvasEnabled: true, plan: nil, journeyIdentity: jIdentityV1, storeCurrent: false) == nil)

        // Same version with updated contentSHA256 (#1723 / content refresh) rejects old cache.
        #expect(await jStore.refresh(owner: jOwner))
        let jIdentityV1Rev = try #require(jStore.displayIdentity)
        #expect(jIdentityV1Rev.trip?.version == 1)
        #expect(jIdentityV1Rev != jIdentityV1)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedJourney, canvasEnabled: true, plan: nil, journeyIdentity: jIdentityV1Rev, storeCurrent: nil) == nil)

        // Version advance (v1 -> v2) on the same tripID rejects old cache.
        #expect(await jStore.refresh(owner: jOwner))
        let jIdentityV2 = try #require(jStore.displayIdentity)
        #expect(jIdentityV2.trip?.version == 2)
        #expect(LioTripsEmbeddedCanvasGate.activeCanvas(cachedJourney, canvasEnabled: true, plan: nil, journeyIdentity: jIdentityV2, storeCurrent: nil) == nil)
    }

    // MARK: - Phase 1 header copy, map scope controls & Today shortcut cleanup

    @Test func headerSubtitleLocalizesAcrossLanguagesWithoutFabricatingMissingFacts() throws {
        let arrival = try #require(LioTripDay("2026-12-08"))
        let lastDay = try #require(LioTripDay("2026-12-19"))

        // In China with known city & stayDays -> "Shanghai · Day 3 of 12"
        #expect(LioTripsHeaderCopy.subtitle(
            city: "Shanghai",
            planTitle: nil,
            phase: .inChina(day: 3),
            stayDays: 12,
            arrival: arrival,
            lastDay: lastDay,
            planDayCount: 12,
            language: .english
        ) == "Shanghai · Day 3 of 12")
        #expect(LioTripsHeaderCopy.subtitle(
            city: "上海",
            planTitle: nil,
            phase: .inChina(day: 3),
            stayDays: 12,
            arrival: arrival,
            lastDay: lastDay,
            planDayCount: 12,
            language: .chinese
        ) == "上海 · 第 3/12 天")

        // Arrival day and departure day with known total
        #expect(LioTripsHeaderCopy.subtitle(
            city: "Beijing",
            planTitle: nil,
            phase: .arrivalDay,
            stayDays: 5,
            arrival: arrival,
            lastDay: arrival.adding(days: 4),
            planDayCount: 5,
            language: .english
        ) == "Beijing · Day 1 of 5")
        #expect(LioTripsHeaderCopy.subtitle(
            city: "Beijing",
            planTitle: nil,
            phase: .departureDay(day: 5),
            stayDays: 5,
            arrival: arrival,
            lastDay: arrival.adding(days: 4),
            planDayCount: 5,
            language: .english
        ) == "Beijing · Day 5 of 5")

        // Missing total days -> honest phase text without inventing "of N"
        #expect(LioTripsHeaderCopy.subtitle(
            city: "Chengdu",
            planTitle: nil,
            phase: .inChina(day: 2),
            stayDays: nil,
            arrival: nil,
            lastDay: nil,
            planDayCount: nil,
            language: .english
        ) == "Chengdu · Day 2 in China")

        // No dates & no city -> "Dates not set"
        #expect(LioTripsHeaderCopy.subtitle(
            city: nil,
            planTitle: nil,
            phase: .beforeTrip(daysToGo: nil),
            stayDays: nil,
            arrival: nil,
            lastDay: nil,
            planDayCount: nil,
            language: .english
        ) == "Dates not set")

        // All 7 languages produce non-empty header menu copy
        for language in LioLanguage.allCases {
            #expect(!LioTripsHeaderCopy.menuLabel(language).isEmpty)
            #expect(!LioTripsHeaderCopy.allTrips(language).isEmpty)
            #expect(!LioTripsHeaderCopy.editDatesAndCity(language).isEmpty)
            #expect(!LioTripsHeaderCopy.endTrip(language).isEmpty)
        }
    }

    @Test func mapScopeCopyStopCounterAndPreferredSelectionStayHonest() {
        #expect(LioTripsMapScopeCopy.title(for: .wholeTrip, language: .english) == "Whole trip")
        #expect(LioTripsMapScopeCopy.title(for: .wholeTrip, language: .chinese) == "整趟行程")
        #expect(LioTripsMapScopeCopy.title(for: .city("Shanghai"), language: .english) == "Shanghai")
        #expect(LioTripsMapScopeCopy.title(for: .day(3), language: .english) == "Day 3 route")
        #expect(LioTripsMapScopeCopy.title(for: .day(3), language: .chinese) == "第 3 天路线")

        #expect(LioTripsMapScopeCopy.stopCounter(index: 1, total: 3, time: "10:30 AM", language: .english) == "STOP 1 OF 3 · 10:30 AM")
        #expect(LioTripsMapScopeCopy.stopCounter(index: 1, total: 3, time: nil, language: .english) == "STOP 1 OF 3")
        #expect(LioTripsMapScopeCopy.stopCounter(index: 2, total: 4, time: "14:00", language: .chinese) == "第 2/4 站 · 14:00")

        // Preferred selection keeps valid current stop, else chooses first placed pin, else first place
        let projection = LioTripsMapProjection(plan: multiCityPlan(), language: .english)
        let wholeScene = LioTripMapScene(projection.input(for: .wholeTrip), language: .english)
        #expect(LioTripsMapScopeCopy.preferredSelection(current: "2a", places: projection.places, scene: wholeScene) == "2a")
        #expect(LioTripsMapScopeCopy.preferredSelection(current: "missing", places: projection.places, scene: wholeScene) == "1a")
        #expect(LioTripsMapScopeCopy.preferredSelection(current: nil, places: projection.places, scene: wholeScene) == "1a")

        let day3Places = projection.places(for: .day(3))
        let day3Scene = LioTripMapScene(projection.input(for: .day(3)), language: .english)
        #expect(day3Scene.pins.isEmpty)
        #expect(LioTripsMapScopeCopy.preferredSelection(current: nil, places: day3Places, scene: day3Scene) == "3a")
        #expect(LioTripsMapScopeCopy.preferredSelection(current: nil, places: [], scene: day3Scene) == nil)

        // All 7 languages produce non-empty Map control & action copy, with accurate Russian "show card"
        // and consistent "stops stay visible" guidance across all 7 languages.
        #expect(LioTripsMapScopeCopy.showCard(.russian) == "Показать карточку")
        for language in LioLanguage.allCases {
            #expect(!LioTripsMapScopeCopy.directions(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.showCard(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.locateLabel(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.scopePickerLabel(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.locationUnavailableTitle(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.locationUnavailableMessage(language).isEmpty)
            #expect(!LioTripsMapScopeCopy.unplacedCount(1, language: language).isEmpty)
            #expect(!LioTripsMapScopeCopy.unplacedCount(3, language: language).isEmpty)
            #expect(!LioTripsMapScopeCopy.toggleStopsList(expanded: false, language: language).isEmpty)
            #expect(!LioTripsMapScopeCopy.toggleStopsList(expanded: true, language: language).isEmpty)
        }
        #expect(LioTripsMapScopeCopy.locationUnavailableMessage(.french).contains("étapes restent visibles"))
        #expect(LioTripsMapScopeCopy.locationUnavailableMessage(.russian).contains("останутся видны"))
        #expect(LioTripsMapScopeCopy.locationUnavailableMessage(.spanish).contains("siguen visibles"))
        #expect(LioTripsMapScopeCopy.locationUnavailableMessage(.korean).contains("그대로 표시됩니다"))
    }

    @MainActor @Test func mapLocationGateEnforcesConsentTokenAndWithdrawal() {
        // Without an in-app consent controller, map locate proceeds with no token.
        #expect(LioTripsMapLocationGate.decide(consent: nil) == .proceed(token: nil))
        #expect(LioTripsMapLocationGate.admit(consent: nil, token: nil))
        #expect(LioTripsMapLocationGate.showsUserDot(requested: true, consent: nil))
        #expect(!LioTripsMapLocationGate.showsUserDot(requested: false, consent: nil))

        // Before allowing, locate asks for in-app consent instead of showing a Settings alert or blue dot.
        let consent = LioLocationConsent(store: nil, isCurrent: { true })
        #expect(LioTripsMapLocationGate.decide(consent: consent) == .requestConsent)
        #expect(!LioTripsMapLocationGate.showsUserDot(requested: true, consent: consent))

        // Allowing yields a revision token; withdrawing before async callback rejects admission and hides the dot.
        #expect(consent.allow())
        let firstDecision = LioTripsMapLocationGate.decide(consent: consent)
        guard case .proceed(let firstToken?) = firstDecision else {
            Issue.record("Expected proceed with token after consent allow")
            return
        }
        #expect(LioTripsMapLocationGate.admit(consent: consent, token: firstToken))
        #expect(LioTripsMapLocationGate.showsUserDot(requested: true, consent: consent))

        consent.withdraw()
        #expect(!LioTripsMapLocationGate.admit(consent: consent, token: firstToken))
        #expect(!LioTripsMapLocationGate.showsUserDot(requested: true, consent: consent))

        // Re-allowing advances the revision, so the older prompt's token stays rejected.
        #expect(consent.allow())
        #expect(!LioTripsMapLocationGate.admit(consent: consent, token: firstToken))
        guard case .proceed(let secondToken?) = LioTripsMapLocationGate.decide(consent: consent) else {
            Issue.record("Expected proceed with new token after re-allow")
            return
        }
        #expect(secondToken != firstToken)
        #expect(LioTripsMapLocationGate.admit(consent: consent, token: secondToken))

        // Same-frame revision race guard: matching token while allowed must NOT cancel the pending request;
        // mismatched revision or disallowed state MUST cancel it.
        #expect(!LioTripsMapLocationGate.shouldCancelPending(pendingToken: secondToken, currentRevision: secondToken, allowed: true))
        #expect(LioTripsMapLocationGate.shouldCancelPending(pendingToken: firstToken, currentRevision: secondToken, allowed: true))
        #expect(LioTripsMapLocationGate.shouldCancelPending(pendingToken: secondToken, currentRevision: secondToken, allowed: false))
        #expect(LioTripsMapLocationGate.shouldCancelPending(pendingToken: secondToken, currentRevision: nil, allowed: true))
        #expect(!LioTripsMapLocationGate.shouldCancelPending(pendingToken: nil, currentRevision: secondToken, allowed: true))
        #expect(LioTripsMapLocationGate.shouldCancelPending(pendingToken: nil, currentRevision: secondToken, allowed: false))
    }

    @Test func todayShortcutsExcludeStandaloneHotelAndDuplicateCanvas() {
        #expect(LioTripHomeShortcuts.visibleIDs(hasArrival: true, hasRoadbooks: true) == ["arrival", "roadbook"])
        #expect(LioTripHomeShortcuts.visibleIDs(hasArrival: true, hasRoadbooks: false) == ["arrival"])
        #expect(LioTripHomeShortcuts.visibleIDs(hasArrival: false, hasRoadbooks: true) == ["roadbook"])
        #expect(LioTripHomeShortcuts.visibleIDs(hasArrival: false, hasRoadbooks: false).isEmpty)

        let all = Set(LioTripHomeShortcuts.visibleIDs(hasArrival: true, hasRoadbooks: true))
        #expect(all.isDisjoint(with: LioTripHomeShortcuts.removedIDs))
        #expect(!all.contains("hotel"))
        #expect(!all.contains("canvas"))
    }
}
