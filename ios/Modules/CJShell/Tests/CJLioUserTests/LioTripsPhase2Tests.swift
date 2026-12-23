import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

struct LioTripsPhase2Tests {
    private let zone = TimeZone(identifier: "Asia/Shanghai")!

    private func makeSnapshot(
        journeyID: String = "j-1",
        tripID: String? = nil,
        factsJSON: String? = nil,
        wishes: [(id: String, text: String)] = []
    ) throws -> JourneyV1.Snapshot {
        let tripField: String
        if let tripID {
            var root = URL(fileURLWithPath: #filePath)
            for _ in 0..<6 { root.deleteLastPathComponent() }
            let data = try Data(contentsOf: root.appendingPathComponent("contracts/trip/structured-examples.4.json"))
            let file = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
            let cases = try #require(file["cases"] as? [String: [String: Any]])
            let content = try #require(cases["matched"]?["content"] as? [String: Any])
            let contentData = try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
            let hash = try RichStructuredTripDocument.decode(contentData).contentSHA256
            let contentText = String(decoding: contentData, as: UTF8.self)
            tripField = """
            {"trip_id":"\(tripID)","version":2,"content_sha256":"\(hash)","content":\(contentText),"origins":{}}
            """
        } else {
            tripField = "null"
        }
        let factsField = factsJSON.map { #"{"needs_version":3,"fields":\#($0)}"# } ?? "null"
        let wishRows = wishes.map {
            #"{"wish_id":"\#($0.id)","text":"\#($0.text)","place":null,"note":null,"origin":"user","added_at":"2026-12-01T09:00:00Z"}"#
        }.joined(separator: ",")
        let json = """
        {
          "version": "journey.1",
          "journey": {
            "journey_id": "\(journeyID)",
            "state": "active",
            "origin": "user",
            "created_at": "2026-12-01T09:00:00Z",
            "last_active_at": "2026-12-01T09:00:00Z"
          },
          "trip": \(tripField),
          "facts": \(factsField),
          "wishes": [\(wishRows)],
          "proposals": []
        }
        """
        return try JourneyV1.snapshot(Data(json.utf8))
    }

    private func shanghaiHotel(placeID: String? = "pl_sh_hotel_1", room: String? = "1208", phone: String? = "021 6666 8888") -> LioStayHotel {
        LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "外滩酒店",
                nameEN: "The Bund Hotel",
                addressZH: "上海市黄浦区中山东一路1号",
                addressEN: "1 Zhongshan East 1st Rd, Shanghai",
                coordinate: .init(latitude: 31.2397, longitude: 121.4904, referenceSystem: .gcj02)
            ),
            roomNumber: room,
            phone: phone,
            placeID: placeID,
            source: .manual
        )
    }

    private func stop(_ id: String, zh: String, en: String, lat: Double?, lon: Double?, time: String?) -> LioRichItinerary.Stop {
        LioRichItinerary.Stop(
            id: id,
            kind: .sight,
            text: "",
            time: time,
            place: .init(
                nameZH: zh,
                nameEN: en,
                address: lat == nil ? nil : zh,
                matched: lat != nil,
                point: (lat != nil && lon != nil) ? LioItinerary.Point(latitude: lat!, longitude: lon!) : nil
            ),
            note: nil,
            tip: nil,
            fixed: nil
        )
    }

    private func samplePlan() -> LioPlanSummary {
        let day1 = LioRichItinerary.Day(
            number: 1,
            date: "2026-12-08",
            theme: "Arrival & the Bund",
            area: "Shanghai",
            stops: [
                stop("1a", zh: "豫园", en: "Yu Garden", lat: 31.2272, lon: 121.4921, time: "10:30"),
                stop("1b", zh: "老城厢午餐", en: "Lunch in Old Town", lat: nil, lon: nil, time: "12:30"),
                stop("1c", zh: "外滩", en: "The Bund", lat: 31.2400, lon: 121.4900, time: "14:30"),
            ],
            legs: []
        )
        let day2 = LioRichItinerary.Day(
            number: 2,
            date: "2026-12-09",
            theme: "West Lake",
            area: "Hangzhou",
            stops: [
                stop("2a", zh: "西湖", en: "West Lake", lat: 30.2590, lon: 120.1290, time: "09:00"),
            ],
            legs: []
        )
        return LioPlanSummary(
            tripID: "trip-sh-hz",
            tripVersion: 1,
            source: .template,
            startDate: "2026-12-08",
            itinerary: LioRichItinerary(
                title: "Shanghai & Hangzhou",
                undated: false,
                days: [day1, day2],
                lodgingArea: "",
                hotels: []
            )
        )
    }

    // MARK: - City resolver & distance estimate

    @Test func cityResolverNormalizesEnglishChineseAndIDsWithoutFabricating() {
        #expect(LioTripsCityResolver.cityID(from: "Shanghai") == "shanghai")
        #expect(LioTripsCityResolver.cityID(from: "上海") == "shanghai")
        #expect(LioTripsCityResolver.cityID(from: "上海市") == "shanghai")
        #expect(LioTripsCityResolver.cityID(from: "Arrival in Beijing") == "beijing")
        #expect(LioTripsCityResolver.cityID(from: "杭州西湖两日") == "hangzhou")
        #expect(LioTripsCityResolver.cityID(from: "Unknown Village") == nil)
        #expect(LioTripsCityResolver.cityID(from: "") == nil)
    }

    @Test func distanceEstimateUsesValidGCJ02CoordinatesAndNeverInventsMinutes() {
        let hotel = shanghaiHotel()
        let yuGarden = LioTripCanvas.Coordinate(latitude: 31.2272, longitude: 121.4921)
        let km = LioTripsDistanceEstimate.straightLineKilometres(from: hotel.place.coordinate, to: yuGarden)
        #expect(km != nil)
        if let km {
            #expect(km > 1.0 && km < 2.0)
            for lang in LioLanguage.allCases {
                let label = LioTripsDistanceEstimate.fromHotelLabel(kilometres: km, language: lang)
                #expect(label != nil)
                #expect(!label!.isEmpty)
                #expect(!label!.lowercased().contains("min"))
            }
        }
        // WGS84 or nil coordinates return nil honestly.
        let wgs = LioTaxiPlace.Coordinate(latitude: 31.2397, longitude: 121.4904, referenceSystem: .wgs84)
        #expect(LioTripsDistanceEstimate.straightLineKilometres(from: wgs, to: yuGarden) == nil)
        #expect(LioTripsDistanceEstimate.straightLineKilometres(from: hotel.place.coordinate, to: LioTripCanvas.Coordinate?.none) == nil)
        #expect(LioTripsDistanceEstimate.fromHotelLabel(kilometres: 0.05, language: .english) == "Near your hotel")
    }

    // MARK: - Hotel matching & booking isolation

    @Test func hotelMatchPrefersFixedItemsStrictlyAndScopesByCity() throws {
        let factsJSON = """
        {
          "fixed_items": [
            {
              "item_id": "h-sh",
              "kind": "hotel",
              "description": "外滩酒店 Shanghai",
              "applies_to": ["self"],
              "locked": {"state": "known", "value": true},
              "booking_status": {"state": "known", "value": "booked"}
            },
            {
              "item_id": "h-bj-cancelled",
              "kind": "hotel",
              "description": "Beijing Old Hotel",
              "applies_to": ["self"],
              "locked": {"state": "known", "value": false},
              "booking_status": {"state": "known", "value": "cancelled"}
            }
          ]
        }
        """
        let snap = try makeSnapshot(factsJSON: factsJSON)
        let fixed = LioTripsFactsProjection.fixedItems(from: snap)
        let saved = shanghaiHotel()

        let shMatch = LioTripsHotelMatch.resolve(
            cityName: "Shanghai",
            isSingleCityTrip: false,
            fixedItems: fixed,
            savedHotel: saved,
            itineraryHotels: [],
            language: .english
        )
        #expect(shMatch?.isConfirmedBooking == true)
        #expect(shMatch?.bookingStatus == .booked)
        #expect(shMatch?.placeID == "pl_sh_hotel_1")

        // Hangzhou must NOT inherit Shanghai's saved hotel or cancelled Beijing hotel.
        let hzMatch = LioTripsHotelMatch.resolve(
            cityName: "Hangzhou",
            isSingleCityTrip: false,
            fixedItems: fixed,
            savedHotel: saved,
            itineraryHotels: [],
            language: .english
        )
        #expect(hzMatch == nil)
    }

    // MARK: - Quick tools, Today projection, city expansion

    @Test func quickToolsPickUpToFourRoutableToolsAndFoldTalkIntoTranslate() {
        let items = LioTripsQuickToolItem.resolve(
            available: [.taxi, .metro, .showCards, .translation, .nearby],
            language: .english
        )
        #expect(items.map(\.id) == ["ride", "metro", "show-card", "talk"])
        #expect(items[3].tool == .translation)

        let withFaceToFace = LioTripsQuickToolItem.resolve(
            available: [.taxi, .metro, .showCards, .faceToFace, .translation],
            language: .english
        )
        #expect(withFaceToFace[3].tool == .faceToFace)
    }

    @Test func todayProjectionExtractsNextStopLaterTimelineAndHonestDistance() throws {
        let plan = samplePlan()
        let arrival = try #require(LioTripDay("2026-12-08"))
        let nowDate = arrival.start(in: zone).addingTimeInterval(9 * 3600)
        let profile = LioTripProfile(arrival: arrival, stayDays: 2, cityID: "beijing", startedAt: nowDate.addingTimeInterval(-86_400))
        let list = LioTripChecklist(.init(
            now: nowDate,
            timeZone: zone,
            profile: profile,
            plans: [plan]
        ))
        // Switch phase to inChina by setting arrival one day earlier while plan starts today:
        let inChinaProfile = LioTripProfile(arrival: arrival.adding(days: -1), stayDays: 3, cityID: "beijing", startedAt: nowDate.addingTimeInterval(-86_400))
        let inChinaList = LioTripChecklist(.init(
            now: nowDate,
            timeZone: zone,
            profile: inChinaProfile,
            plans: [plan]
        ))
        #expect(list.phase == .arrivalDay)
        let projection = LioTripsTodayProjection.make(
            checklist: inChinaList,
            journeySnapshot: nil,
            profileCityID: "beijing",
            hotel: shanghaiHotel(),
            language: .english
        )
        // Day 1's area (Shanghai) overrides stale profile city (beijing).
        #expect(projection.activeCityID == "shanghai")
        #expect(projection.picksCityID == "shanghai")
        #expect(projection.nextStop?.nameEN == "Yu Garden")
        #expect(projection.nextStop?.nameZH == "豫园")
        #expect(projection.nextStop?.distanceFromHotel != nil)
        #expect(projection.laterStops.map(\.id) == ["1b", "1c"])
    }

    @Test func cityExpansionDefaultsToTodaysCityOrFirstCity() {
        var canvas = LioTripCanvas(emptyTripID: "trip-c", title: "China")
        canvas.segments = [
            .init(id: "seg-1", name: "Shanghai", days: [
                .init(id: "d1", date: nil, theme: "", area: "Shanghai", points: []),
                .init(id: "d2", date: nil, theme: "", area: "Shanghai", points: []),
            ]),
            .init(id: "seg-2", name: "Beijing", days: [
                .init(id: "d3", date: nil, theme: "", area: "Beijing", points: []),
            ]),
        ]
        #expect(LioTripsCityExpansion.defaultExpandedSegmentID(in: canvas, todayDayNumber: nil) == "seg-1")
        #expect(LioTripsCityExpansion.defaultExpandedSegmentID(in: canvas, todayDayNumber: 3) == "seg-2")
    }

    // MARK: - Device import builder

    @MainActor @Test func deviceImportBuilderExcludesAlreadySyncedFactsAndGeneratesValidOps() throws {
        let profile = LioTripProfile(
            arrival: LioTripDay("2026-12-20"),
            stayDays: 5,
            cityID: "shanghai",
            arrivalNumber: "CA988",
            startedAt: .now
        )
        let emptySnap = try makeSnapshot(factsJSON: "{}")
        let summary = LioJourneyDeviceImportBuilder.summary(profile: profile, hotel: shanghaiHotel(), snapshot: emptySnap)
        #expect(summary.hasArrivalDate)
        #expect(summary.hasFlight)
        #expect(summary.hasHotel)
        let ops = LioJourneyDeviceImportBuilder.ops(profile: profile, hotel: shanghaiHotel(), snapshot: emptySnap)
        #expect(ops.count == 3)
        // Must encode cleanly via `LioJourneyStore.deviceImportBody`.
        let body = try LioJourneyStore.deviceImportBody(actionID: "app-import-test", journeyID: "j-1", expectedNeedsVersion: 0, ops: ops)
        #expect(!body.isEmpty)

        // When arrival date is already present on journey, omit it.
        let syncedFacts = """
        {"arrival":{"date":{"state":"known","value":"2026-12-20"},"time":{"state":"missing"},"timezone":{"state":"missing"},"place":{"state":"missing"}}}
        """
        let partialSnap = try makeSnapshot(factsJSON: syncedFacts)
        let partialSummary = LioJourneyDeviceImportBuilder.summary(profile: profile, hotel: nil, snapshot: partialSnap)
        #expect(!partialSummary.hasArrivalDate)
        #expect(partialSummary.hasFlight)
        #expect(!partialSummary.hasHotel)
    }

    // MARK: - P1-09 corrupt archive guard & LioStayHotel.placeID backward compatibility

    @MainActor @Test func stayHotelPlaceIDIsBackwardCompatibleWithOldV1JSON() throws {
        let oldJSON = """
        {"version":1,"hotel":{"place":{"nameZH":"外滩酒店","nameEN":"Bund Hotel","addressZH":"上海","coordinate":{"latitude":31.2,"longitude":121.4,"referenceSystem":"gcj02"}},"roomNumber":"501","phone":"021 1234 5678","source":"manual"}}
        """
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("stay-v1-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try Data(oldJSON.utf8).write(to: dir.appendingPathComponent(LioReturnHotelStore.fileName))

        let store = LioReturnHotelStore(directory: dir, isCurrent: { true })
        let loaded = try #require(try store.load(requiresReadableArchive: true))
        #expect(loaded.placeID == nil)
        #expect(loaded.roomNumber == "501")
        #expect(loaded.phone == "021 1234 5678")

        let updated = loaded.with(placeID: "pl_sh_bund")
        try store.save(updated)
        let reloaded = try #require(try store.load(requiresReadableArchive: true))
        #expect(reloaded.placeID == "pl_sh_bund")
        #expect(reloaded.with(roomNumber: "602", phone: reloaded.phone).placeID == "pl_sh_bund")
    }

    @MainActor @Test func returnHotelStoreRefusesOverwriteWhenCorruptAndModelTracksReadFailure() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("stay-corrupt-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try Data("{corrupt".utf8).write(to: dir.appendingPathComponent(LioReturnHotelStore.fileName))

        let store = LioReturnHotelStore(directory: dir, isCurrent: { true })
        #expect(try store.load(requiresReadableArchive: false) == nil)
        #expect(throws: CocoaError.self) {
            try store.load(requiresReadableArchive: true)
        }
        let model = LioReturnHotelModel(store: store)
        #expect(model.readFailed)
        #expect(model.hotel == nil)
        let revAfterCorrupt = model.revision
        model.reload()
        #expect(model.revision == revAfterCorrupt)
    }

    @MainActor @Test func returnHotelModelFailsClosedWhenSessionExpiresAndAvoidsNoOpRevisionBump() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("stay-session-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        var isCurrent = true
        let store = LioReturnHotelStore(directory: dir, isCurrent: { isCurrent })
        let hotel = shanghaiHotel()
        try store.save(hotel)

        let model = LioReturnHotelModel(store: store)
        #expect(model.hotel == hotel)
        let rev1 = model.revision
        model.reload()
        #expect(model.revision == rev1)

        isCurrent = false
        #expect(model.hotel == nil)
        #expect(!model.readFailed)
        model.reload()
        #expect(model.hotel == nil)
        #expect(!model.save(hotel))
    }

    @MainActor @Test func myCardsModelReportsHotelReadFailedOnCorruptArchive() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("mycards-hotel-corrupt-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let cardsDir = dir.appendingPathComponent("my-cards", isDirectory: true)
        let hotelDir = LioReturnHotelStore.storageDirectory(inMessageDirectory: dir)
        try FileManager.default.createDirectory(at: hotelDir, withIntermediateDirectories: true)
        try Data("{corrupt".utf8).write(to: hotelDir.appendingPathComponent(LioReturnHotelStore.fileName))

        let sources = LioMyCardsSources(
            store: LioMyCardsStore(directory: cardsDir, isCurrent: { true }),
            hotelStore: LioReturnHotelStore(directory: hotelDir, isCurrent: { true }),
            ownerKey: "acct-1",
            currentCity: "shanghai"
        )
        let model = LioMyCardsModel()
        model.bind(sources: sources)
        model.reload()
        #expect(model.hotelReadFailed)
        #expect(model.hotel == nil)
        model.clearMemoryState()
        #expect(!model.hotelReadFailed)
    }

    @MainActor @Test func deviceImportUnknownOutcomeReconcilesCleanly() async throws {
        let server = LioJourneyDeviceImportTests.Server()
        let snapJSON = #"{"version":"journey.1","journey":{"journey_id":"j-1","state":"active","origin":"user","created_at":"2026-12-22T08:00:00Z","last_active_at":"2026-12-22T08:00:00Z"},"trip":null,"facts":{"needs_version":0,"fields":{}},"wishes":[],"proposals":[]}"#
        let savedJSON = #"{"action_id":"app-imp-u1","state":"saved","reason":null,"trip":null,"needs_version":1,"diff":[],"summary":""}"#
        server.script = [
            .json(snapJSON),
            .offline,
            .offline,
            .json(savedJSON),
            .json(snapJSON),
        ]
        let client = LioJourneyClient(
            baseURL: URL(string: "https://api-beta.go2china.space")!,
            isCurrent: { true },
            bearer: { "tok" }
        ) { try await server.exchange($0) }
        let store = LioJourneyStore(client: client, pause: { _ in })
        await store.refresh(owner: UUID())
        let outcome = await store.deviceImport(consent: true, ops: [], actionID: "app-imp-u1")
        #expect(outcome == .unknown(actionID: "app-imp-u1"))
        #expect(store.unresolved == ["app-imp-u1"])

        await store.reconcile()
        #expect(store.unresolved.isEmpty)
        let settled = store.takeSettled("app-imp-u1")
        if case .result(let result)? = settled {
            #expect(result.state == .saved)
        } else {
            Issue.record("Expected settled saved result after reconcile, got \(String(describing: settled))")
        }
    }

    @Test func composerChipPrefersStableHotelPlaceIDAndSupportsCityAndTripKinds() throws {
        let hotelChip = try #require(LioComposerContextChip.hotel(shanghaiHotel(placeID: "pl_sh_hotel_99"), ownerAccountID: "acct-1"))
        #expect(hotelChip.id == "pl_sh_hotel_99")
        #expect(hotelChip.kind == .hotel)
        #expect(!hotelChip.promptReference(for: .english).contains("1208"))
        #expect(!hotelChip.promptReference(for: .english).contains("6666"))

        // Without placeID, a hotel name containing spaces still gets a safe opaque id (never rejected, never leaks name).
        let spacedChip = try #require(LioComposerContextChip.hotel(
            placeID: nil,
            nameZH: "上海 外滩 酒店",
            nameEN: "Shanghai Bund Hotel",
            ownerAccountID: "acct-1"
        ))
        #expect(spacedChip.id.hasPrefix("hotel-"))
        #expect(!spacedChip.id.contains("外滩"))
        #expect(!spacedChip.id.contains(" "))

        let cityChip = try #require(LioComposerContextChip.city(id: "shanghai", nameZH: "上海", nameEN: "Shanghai", ownerAccountID: "acct-1"))
        #expect(cityChip.kind == .city)
        #expect(cityChip.explicitReference(forAccountID: "acct-2") == nil)

        let tripChip = try #require(LioComposerContextChip.trip(id: "trip-1", titleZH: "中国行程", titleEN: "My China trip", ownerAccountID: "acct-1"))
        #expect(tripChip.kind == .trip)
        #expect(tripChip.explicitReference(forAccountID: "acct-1")?.id == "trip-1")
    }

    // MARK: - 7-language copy coverage

    @Test func phase2CopyCoversAllSevenLanguages() {
        for language in LioLanguage.allCases {
            #expect(!LioTripsPhase2Copy.upNext(language, time: "10:30").isEmpty)
            #expect(!LioTripsPhase2Copy.letsGo(language).isEmpty)
            #expect(!LioTripsPhase2Copy.usefulRightNow(language).isEmpty)
            #expect(!LioTripsPhase2Copy.allTools(language).isEmpty)
            #expect(!LioTripsPhase2Copy.laterToday(language).isEmpty)
            #expect(!LioTripsPhase2Copy.picksInCity("Shanghai", language).isEmpty)
            #expect(!LioTripsPhase2Copy.adjustWithLio(language).isEmpty)
            #expect(!LioTripsPhase2Copy.daysAndCities(days: 12, cities: 3, language).isEmpty)
            #expect(!LioTripsPhase2Copy.topPriority(language).isEmpty)
            #expect(!LioTripsPhase2Copy.honestChecklistNote(language).isEmpty)
            #expect(!LioTripsPhase2Copy.noStayYet("Shanghai", language).isEmpty)
            #expect(!LioTripsPhase2Copy.browseHotels(language).isEmpty)
            #expect(!LioTripsPhase2Copy.nothingLaterToday(language).isEmpty)
            #expect(!LioTripsPhase2Copy.noFullPlanYet(language).isEmpty)
            #expect(!LioTripsPhase2Copy.wantToGoCount(2, language).isEmpty)
            #expect(!LioTripsPhase2Copy.bookedCount(1, language).isEmpty)
            #expect(!LioTripsPhase2Copy.readyChecklistTitle(language).isEmpty)
            #expect(!LioTripsPhase2Copy.removedFromTrip(language).isEmpty)
            #expect(!LioTripsPhase2Copy.stillUpdating(language).isEmpty)
            #expect(!LioTripsPhase2Copy.removeFailed(language).isEmpty)
            #expect(!LioTripsPhase2Copy.addStop(language).isEmpty)
            #expect(!LioTripsPhase2Copy.addStopToDay(2, language).isEmpty)
            #expect(!LioTripsPhase2Copy.emptyDayDropHint(language).isEmpty)
            #expect(!LioTripsPhase2Copy.openDay(language).isEmpty)
            #expect(!LioTripsPhase2Copy.checkImportStatus(language).isEmpty)
            #expect(!LioTripsPhase2Copy.toolTalk(language).isEmpty)
        }
        #expect(LioTripsPhase2Copy.toolTalk(.english) == "Translate")
        #expect(LioTripsPhase2Copy.toolTalk(.french) == "Traduire")
    }
}
