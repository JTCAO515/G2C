import CJLioLiveActivity
import CJTripClient
import Foundation
import Testing
@testable import CJLioUser

/// Regression test suite for `[CODEX-FIX-2]` covering all 7 traveler-safety and trip-loop defects:
/// `P02` (city/trip/date hotel binding), `P03` (direction/date/station transit binding),
/// `D01` (same-name cross-city mismatch & Suzhou taxi auto-guess), `P01` (unified wishlist & jump),
/// `P05` (Roadbook & PDF synchronized with confirmed canvas), `P06` (end-trip scope, failure
/// preservation & persistent ended-trip history), and `P04` (offline cold-launch boundary copy + 7-lang parity).
@MainActor struct LioCodexFix2SafetyTests {

    // MARK: - Helpers

    private func tempDir(_ tag: String) -> URL {
        FileManager.default.temporaryDirectory
            .appendingPathComponent("codex-fix-2-\(tag)-\(UUID().uuidString)", isDirectory: true)
    }

    private func beijingHotel(
        journeyID: String? = "j-1",
        cityKey: String? = "beijing",
        checkIn: LioTripDay? = LioTripDay("2026-10-01"),
        checkOut: LioTripDay? = LioTripDay("2026-10-03"),
        withBinding: Bool = true
    ) -> LioStayHotel {
        let place = LioTaxiPlace(
            nameZH: "北京王府井希尔顿酒店",
            nameEN: "Hilton Beijing Wangfujing",
            addressZH: "北京市东城区王府井东街8号",
            addressEN: "8 Wangfujing East Street, Beijing",
            coordinate: .init(latitude: 39.9139, longitude: 116.4143, referenceSystem: .gcj02)
        )
        let binding = withBinding ? LioStayHotel.StayBinding(
            journeyID: journeyID,
            cityKey: cityKey,
            checkIn: checkIn,
            checkOut: checkOut
        ) : nil
        return LioStayHotel(place: place, roomNumber: "1208", stayBinding: binding, source: .manual)
    }

    private func shanghaiHotel(
        journeyID: String? = "j-1",
        checkIn: LioTripDay? = LioTripDay("2026-10-04"),
        checkOut: LioTripDay? = LioTripDay("2026-10-06")
    ) -> LioStayHotel {
        let place = LioTaxiPlace(
            nameZH: "上海和平饭店",
            nameEN: "Fairmont Peace Hotel Shanghai",
            addressZH: "上海市黄浦区南京东路20号",
            addressEN: "20 Nanjing Road East, Shanghai",
            coordinate: .init(latitude: 31.2402, longitude: 121.4906, referenceSystem: .gcj02)
        )
        return LioStayHotel(
            place: place,
            roomNumber: "808",
            stayBinding: .init(journeyID: journeyID, cityKey: "shanghai", checkIn: checkIn, checkOut: checkOut),
            source: .manual
        )
    }

    private func multiCityPlan(tripID: String = "trip-bj-sh") -> LioPlanSummary {
        let d1Place = LioRichItinerary.Place(
            nameZH: "故宫博物院", nameEN: "The Palace Museum",
            address: "北京市东城区景山前街4号", matched: true, point: .init(latitude: 39.9163, longitude: 116.3971)
        )
        let d2Place = LioRichItinerary.Place(
            nameZH: "外滩", nameEN: "The Bund",
            address: "上海市黄浦区中山东一路", matched: true, point: .init(latitude: 31.2400, longitude: 121.4900)
        )
        let itinerary = LioRichItinerary(
            title: "北京上海双城游",
            undated: false,
            days: [
                .init(number: 1, date: "2026-10-01", theme: "北京经典", area: "北京 · 东城", stops: [
                    .init(id: "stop-bj-1", kind: .sight, text: "", time: "09:00", place: d1Place, note: nil, tip: nil),
                ], legs: []),
                .init(number: 2, date: "2026-10-04", theme: "上海外滩", area: "上海 · 黄浦", stops: [
                    .init(id: "stop-sh-1", kind: .sight, text: "", time: "10:00", place: d2Place, note: nil, tip: nil),
                ], legs: []),
            ],
            lodgingArea: "",
            hotels: []
        )
        return LioPlanSummary(tripID: tripID, tripVersion: 1, source: .template, startDate: "2026-10-01", itinerary: itinerary)
    }

    private func makePlace(id: String, nameZH: String, nameEN: String, city: String = "beijing", addressZH: String? = nil) throws -> LioPlace {
        var row: [String: Any] = [
            "id": id,
            "city": city,
            "category": "attraction",
            "tier": "main",
            "name_zh": nameZH,
            "name_en": nameEN,
            "review": ["status": "approved"],
        ]
        if let addressZH {
            row["location"] = ["address_zh": addressZH]
        }
        let data = try JSONSerialization.data(withJSONObject: ["places": [row]])
        let catalog = LioPlaceCatalog(library: data)
        return try #require(catalog.entries.first?.place)
    }

    private func makeJourneyStore(wishesJSON: String) async throws -> LioJourneyStore {
        let json = """
        {
          "version": "journey.1",
          "journey": {
            "journey_id": "j-1",
            "state": "active",
            "origin": "auto",
            "created_at": "2026-10-01T01:00:00Z",
            "last_active_at": "2026-10-01T01:00:00Z"
          },
          "trip": null,
          "facts": {"needs_version": 0, "fields": {}},
          "wishes": \(wishesJSON),
          "proposals": []
        }
        """
        let client = LioJourneyClient(
            baseURL: URL(string: "https://api-beta.go2china.space")!,
            isCurrent: { true },
            bearer: { "fixture-token" }
        ) { request in
            (Data(json.utf8), HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        let store = LioJourneyStore(client: client, pause: { _ in })
        await store.refresh(owner: UUID())
        return store
    }

    // MARK: - P02: Strict Hotel (journeyID, cityKey, checkIn..checkOut) Binding

    @Test func p02BeijingSavedHotelIsBlockedInShanghaiAndMarkedLastSaved() {
        let bjHotel = beijingHotel(journeyID: "j-1", cityKey: "beijing",
                                   checkIn: LioTripDay("2026-10-01"), checkOut: LioTripDay("2026-10-03"))
        let shanghaiContext = LioStayHotelContext(
            journeyID: "j-1",
            activeCityKey: "shanghai",
            today: LioTripDay("2026-10-04")!,
            tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"),
            phase: .inChina(day: 4),
            isMultiCityTrip: true
        )

        let resolution = LioStayHotelMatcher.resolve(hotel: bjHotel, context: shanghaiContext)
        #expect(resolution.confirmedHotel == nil)
        #expect(resolution.lastSavedHotel == bjHotel)
        #expect(resolution.canConfirmInPlace == false)
        if case .lastSavedNeedsConfirmation(_, .differentCity(let saved, let current)) = resolution {
            #expect(saved == "beijing")
            #expect(current == "shanghai")
        } else {
            Issue.record("Expected differentCity mismatch, got \(resolution)")
        }

        // Confirmed Shanghai hotel for the same journey and date window succeeds.
        let shHotel = shanghaiHotel(journeyID: "j-1",
                                    checkIn: LioTripDay("2026-10-04"), checkOut: LioTripDay("2026-10-06"))
        #expect(LioStayHotelMatcher.resolve(hotel: shHotel, context: shanghaiContext) == .confirmed(shHotel))
    }

    @Test func p02CrossJourneyOutOfDateAndUnboundHotelsRequireConfirmation() {
        let context = LioStayHotelContext(
            journeyID: "j-new",
            activeCityKey: "beijing",
            today: LioTripDay("2026-10-02")!,
            tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-05"),
            phase: .inChina(day: 2),
            isMultiCityTrip: false
        )

        // Different journeyID
        let oldTripHotel = beijingHotel(journeyID: "j-old", cityKey: "beijing")
        let diffJourney = LioStayHotelMatcher.resolve(hotel: oldTripHotel, context: context)
        #expect(diffJourney.confirmedHotel == nil)
        #expect(diffJourney.mismatchReason == .differentJourney)
        #expect(diffJourney.canConfirmInPlace == true)

        // Outside stay dates (checkOut before today)
        let expiredDatesHotel = beijingHotel(journeyID: "j-new", cityKey: "beijing",
                                             checkIn: LioTripDay("2026-09-20"), checkOut: LioTripDay("2026-09-25"))
        let outOfDate = LioStayHotelMatcher.resolve(hotel: expiredDatesHotel, context: context)
        #expect(outOfDate.confirmedHotel == nil)
        if case .outsideStayDates = outOfDate.mismatchReason {} else {
            Issue.record("Expected outsideStayDates mismatch")
        }

        // Unbound legacy save (nil stayBinding)
        let legacyHotel = beijingHotel(withBinding: false)
        let unbound = LioStayHotelMatcher.resolve(hotel: legacyHotel, context: context)
        #expect(unbound.confirmedHotel == nil)
        #expect(unbound.mismatchReason == .unconfirmedBinding)
    }

    @Test func p02SingleSegmentMultiCityCanvasDetectsMultiCityAndBlocksCrossCityHotelMatch() {
        let plan = multiCityPlan()
        let canvas = LioTripCanvas(plan: plan)
        #expect(canvas.segments.count == 1)
        #expect(canvas.isMultiCity == true)

        let bjHotel = beijingHotel()
        // Even if caller mistakenly passes isSingleCityTrip: true, Beijing hotel MUST NOT match Shanghai segment!
        let shMatch = LioTripsHotelMatch.resolve(
            cityName: "Shanghai",
            isSingleCityTrip: true,
            fixedItems: [],
            savedHotel: bjHotel,
            itineraryHotels: [],
            language: .english
        )
        #expect(shMatch == nil)
    }

    @Test func p02ChecklistTreatsUnconfirmedHotelAsNotSavedForBackToHotel() {
        let bjHotel = beijingHotel()
        let shContext = LioStayHotelContext(
            journeyID: "j-1",
            activeCityKey: "shanghai",
            today: LioTripDay("2026-10-04")!,
            tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"),
            phase: .inChina(day: 4),
            isMultiCityTrip: true
        )
        let resolution = LioStayHotelMatcher.resolve(hotel: bjHotel, context: shContext)
        let profile = LioTripProfile(
            arrival: LioTripDay("2026-10-01"),
            stayDays: 6,
            cityID: "shanghai",
            planID: nil,
            onwardToThirdCountry: nil,
            purpose: .leisure,
            arrivalNumber: nil,
            stayStars: nil,
            startedAt: Date(timeIntervalSince1970: 1_790_000_000)
        )
        // 21:00 on Day 4 triggers `.backToHotel` now card
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        let evening = cal.date(from: DateComponents(year: 2026, month: 10, day: 4, hour: 21, minute: 0))!
        let checklist = LioTripChecklist(.init(
            now: evening,
            timeZone: cal.timeZone,
            profile: profile,
            plans: [],
            endedPlanIDs: [],
            ticks: LioTripTicks(),
            entry: nil,
            arrivalChecklist: nil,
            hotelSaved: true,
            hotelResolution: resolution,
            showCards: true,
            attractionBooking: false,
            scheduledReminders: [],
            reminderScope: LioAttractionReminderScope(account: nil),
            business: nil,
            routableTools: []
        ))
        #expect(checklist.now == LioTripNow.backToHotel(saved: false))
    }

    @Test func p02StayHotelCodableRoundTripPreservesBindingAndLegacyDecoding() throws {
        let hotel = shanghaiHotel(journeyID: "j-99", checkIn: LioTripDay("2026-11-01"), checkOut: LioTripDay("2026-11-05"))
        let encoded = try JSONEncoder().encode(hotel)
        let decoded = try JSONDecoder().decode(LioStayHotel.self, from: encoded)
        #expect(decoded.stayBinding == hotel.stayBinding)
        #expect(decoded.resolvedCityKey == "shanghai")

        // Legacy JSON without `stayBinding` still decodes cleanly with nil binding.
        let legacy = beijingHotel(withBinding: false)
        let legacyData = try JSONEncoder().encode(legacy)
        let decodedLegacy = try JSONDecoder().decode(LioStayHotel.self, from: legacyData)
        #expect(decodedLegacy.stayBinding == nil)
        #expect(decodedLegacy.resolvedCityKey == "beijing")
    }

    // MARK: - P03: Direction-, Date-, and Station-Bound Transit

    @Test func p03DepartureDayNeverBorrowsArrivalFlightAndShowsPendingConfirmation() {
        let arrivalDay = LioTripDay("2026-10-01")!
        let departureDay = LioTripDay("2026-10-05")!

        // Only inbound CA981 is saved; no return flight recorded.
        let depResolved = LioTripTransitResolver.resolveTodayTransit(
            phase: .departureDay(day: 5),
            today: departureDay,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: "CA981",
            fixedItems: []
        )
        #expect(depResolved == .departurePendingConfirmation)

        // Live Activity on departure day must NOT show CA981.
        let liveNumbers = LioTripTransitResolver.resolveLiveActivityNumbers(
            phase: .departureDay(day: 5),
            today: departureDay,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: "CA981",
            fixedItems: []
        )
        #expect(liveNumbers.arrival == "CA981")
        #expect(liveNumbers.departure == nil)
        let liveSnapshot = LioLiveActivitySnapshotBuilder.build(
            phase: .departureDay(day: 5),
            cityName: "Shanghai",
            nextStopNameZH: nil,
            nextStopNameEN: nil,
            nextStopTime: nil,
            minutesUntilNextStop: nil,
            arrivalTransitNumber: liveNumbers.arrival,
            departureTransitNumber: liveNumbers.departure,
            intercityTransitNumber: liveNumbers.intercity,
            stayCountdown: nil,
            language: .english
        )
        #expect(liveSnapshot == nil)

        // When a confirmed departure flight exists, both Trips → Now and Live Activity show MU5102.
        let returnItem = LioTripsFixedItemStatus(
            id: "dep-1",
            description: "返程航班 MU5102 上海浦东T1",
            kind: "transport",
            bookingStatus: .booked,
            startDate: departureDay,
            startPlace: "上海浦东机场",
            directionHint: .departure
        )
        let depConfirmed = LioTripTransitResolver.resolveTodayTransit(
            phase: .departureDay(day: 5),
            today: departureDay,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: "CA981",
            fixedItems: [returnItem]
        )
        if case .confirmed(let model, let dir)? = depConfirmed {
            #expect(model.code == "MU5102")
            #expect(dir == .departure)
        } else {
            Issue.record("Expected confirmed departure MU5102, got \(String(describing: depConfirmed))")
        }
    }

    @Test func p03StopPassResolverNeverBorrowsArrivalFlightForIntercityOrDepartureStops() {
        let arrivalDay = LioTripDay("2026-10-01")!
        let midDay = LioTripDay("2026-10-03")!
        let departureDay = LioTripDay("2026-10-05")!

        // Day 3 mid-trip HSR stop must NOT borrow inbound arrival flight CA981.
        let midPasses = LioTripStopPassResolver.passes(
            stopID: "s-hsr",
            kind: .transport,
            nameZH: "北京南站乘高铁去上海",
            nameEN: "High-speed train to Shanghai",
            addressZH: "北京市丰台区永外大街12号",
            time: "09:00",
            savedHotel: nil,
            fixedItems: [],
            arrivalNumber: "CA981",
            stopDate: midDay,
            tripArrivalDate: arrivalDay,
            tripDepartureDate: departureDay,
            dayNumber: 3,
            totalDays: 5,
            language: .chinese
        )
        let midTransitPass = midPasses.first { $0.kind == .transitPass }
        #expect(midTransitPass?.chipTitle != "CA981")
        #expect(midTransitPass?.publicShowCard?.publicTransitCode == nil)

        // Day 5 departure stop with no return flight shows "返程班次待确认" and never CA981.
        let depPasses = LioTripStopPassResolver.passes(
            stopID: "s-dep",
            kind: .transport,
            nameZH: "上海浦东机场离境",
            nameEN: "Shanghai Pudong Departure",
            addressZH: "上海市浦东新区迎宾大道6000号",
            time: "14:00",
            savedHotel: nil,
            fixedItems: [],
            arrivalNumber: "CA981",
            stopDate: departureDay,
            tripArrivalDate: arrivalDay,
            tripDepartureDate: departureDay,
            dayNumber: 5,
            totalDays: 5,
            language: .chinese
        )
        let depTransitPass = depPasses.first { $0.kind == .transitPass }
        #expect(depTransitPass?.chipTitle != "CA981")
        #expect(depTransitPass?.subtitle == LioTripTransitSafetyCopy.departureTransitPendingTitle(.chinese))
        #expect(depTransitPass?.personalLines.contains(LioTripTransitSafetyCopy.departureTransitPendingTitle(.chinese)) == true)
        #expect(depTransitPass?.publicShowCard?.publicTransitCode == nil)

        // Day 1 arrival stop legitimately uses CA981.
        let arrPasses = LioTripStopPassResolver.passes(
            stopID: "s-arr",
            kind: .transport,
            nameZH: "北京首都机场抵达",
            nameEN: "Beijing Capital Airport Arrival",
            addressZH: "北京市顺义区机场西路",
            time: "13:00",
            savedHotel: nil,
            fixedItems: [],
            arrivalNumber: "CA981",
            stopDate: arrivalDay,
            tripArrivalDate: arrivalDay,
            tripDepartureDate: departureDay,
            dayNumber: 1,
            totalDays: 5,
            language: .chinese
        )
        let arrTransitPass = arrPasses.first { $0.kind == .transitPass }
        #expect(arrTransitPass?.chipTitle == "CA981")
        #expect(arrTransitPass?.publicShowCard?.publicTransitCode == "CA981")
    }

    // MARK: - D01: City Parser Anti-False-Positive Guard

    @Test func d01NearbyCityParserExtractsAdminCityAndIgnoresStreetNames() {
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "山东省青岛市市南区琴屿路1号") == "qingdao")
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "上海市虹口区四川北路2288号") == "shanghai")
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "江苏省苏州市姑苏区东北街178号") == "suzhou")
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "广州市越秀区北京路步行街") == "guangzhou")
        // Street named after a city without administrative prefix must NOT be mistaken for that city!
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "北京路步行街88号") == nil)
        #expect(LioNearbyCityParser.confirmedCityKey(city: nil, address: "上海路100号") == nil)
    }

    // MARK: - P01: Unified Wishlist Merge, Deduplication & Direct Jump

    @Test func p01LocalSavedPlaceAppearsInJourneyWishlistWithDeduplicationAndJump() async throws {
        let dir = tempDir("p01")
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = LioTripCanvasStore(directory: dir, isCurrent: { true })

        let placeA = try makePlace(id: "pl_bj_yhy", nameZH: "颐和园", nameEN: "Summer Palace",
                                   addressZH: "北京市海淀区新建宫门路19号")
        let dupOfJourneyWish = try makePlace(id: "pl_bj_tt", nameZH: "天坛公园", nameEN: "Temple of Heaven",
                                             addressZH: "北京市东城区天坛内东里7号")

        // Save locally (standalone "local" canvas, simulating PlaceToolsAdd when no plan is passed).
        #expect(store.addWish(placeA, plan: nil) == .added)
        #expect(store.addWish(placeA, plan: nil) == .alreadyThere)
        #expect(store.addWish(dupOfJourneyWish, plan: nil) == .added)

        // Journey already has "天坛公园" as a wish.
        let journey = try await makeJourneyStore(wishesJSON: """
        [{"wish_id":"w-1","text":"天坛公园","note":null,"place":null,"origin":"user","added_at":"2026-10-01T02:00:00Z"}]
        """)
        let snapshot = try #require(journey.visibleSnapshot)
        let canvasModel = LioTripCanvasModel(journey: journey, store: store)

        // Both "天坛公园" (from Journey) and "颐和园" (from local store) appear, with ZERO duplicates!
        #expect(canvasModel.canvas.wishlist.count == 2)
        #expect(canvasModel.canvas.wishlist.contains { $0.nameZH == "天坛公园" })
        #expect(canvasModel.canvas.wishlist.contains { $0.nameZH == "颐和园" })
        #expect(canvasModel.localOnlyWishIDs.count == 1)

        // Overview summary reflects merged deduplicated wish count.
        let localWishes = LioUnifiedWishlist.localWishes(in: store, tripID: nil)
        let overview = LioTripsOverviewSummary.make(
            plan: nil,
            canvas: nil,
            journeySnapshot: snapshot,
            localWishes: localWishes,
            defaultCity: "北京",
            language: .chinese
        )
        #expect(overview.wishCount == 2)

        // Removing the local-only wish removes it cleanly from both canvas and local store.
        let localID = try #require(canvasModel.localOnlyWishIDs.first)
        canvasModel.remove(localID)
        #expect(canvasModel.canvas.wishlist.count == 1)
        #expect(LioUnifiedWishlist.localWishes(in: store, tripID: nil).contains { $0.nameZH == "颐和园" } == false)

        // Direct jump via LioRouter.openTripsWishlist() switches to .trips and triggers wishlist scroll.
        let router = LioRouter(tab: .tools, toolsShown: true)
        router.openTripsWishlist()
        #expect(router.tab == .trips)
        #expect(router.toolsPath.isEmpty)
        #expect(router.tripsWishlistRequest != nil)
    }

    // MARK: - P05: Confirmed Canvas <-> Roadbook & PDF Export Consistency

    @Test func p05DeletingStopOnTemplateCanvasUpdatesRoadbookOfflineAndRejectsStalePDF() throws {
        let root = tempDir("p05")
        defer { try? FileManager.default.removeItem(at: root) }

        let plan = multiCityPlan(tripID: "tpl-bj-sh")
        let savedPlansDir = LioSavedPlans.storageDirectory(inMessageDirectory: root)
        let tripHomeDir = LioTripHomeStore.storageDirectory(inMessageDirectory: root)
        let savedPlansStore = LioSavedPlans(directory: savedPlansDir, isCurrent: { true })
        try savedPlansStore.save(plan)
        let canvasStore = LioTripCanvasStore(directory: tripHomeDir, isCurrent: { true })

        // Edit the local template canvas: delete Day 2 stop ("外滩").
        let canvasModel = LioTripCanvasModel(plan: plan, store: canvasStore)
        canvasModel.remove("stop-sh-1")
        let confirmedCanvas = try #require(try canvasStore.canvas(for: plan.tripID))
        #expect(confirmedCanvas.days.flatMap(\.points).map(\.id) == ["stop-bj-1"])

        // 1. Stale unedited roadbook fails pre-export canvas verification!
        let staleBook = LioRoadbook(savedPlan: plan)
        #expect(staleBook.matchesCanvas(confirmedCanvas) == false)
        #expect(throws: LioRoadbookPDF.ExportError.canvasMismatch) {
            try LioRoadbookPDF.verifiedData(for: staleBook, canvas: confirmedCanvas, language: .chinese)
        }

        // 2. Canvas-reconciled roadbook omits deleted stop and passes PDF verification!
        let reconciled = staleBook.reconciled(with: canvasStore, plan: plan)
        #expect(reconciled.book.itinerary.days.flatMap(\.stops).map(\.id) == ["stop-bj-1"])
        #expect(reconciled.confirmedCanvas == confirmedCanvas)
        #expect(reconciled.book.matchesCanvas(confirmedCanvas) == true)
        let pdfBytes = try LioRoadbookPDF.verifiedData(
            for: reconciled.book,
            canvas: reconciled.confirmedCanvas,
            language: .chinese
        )
        #expect(pdfBytes.starts(with: Data("%PDF-".utf8)))

        // 3. Offline trips view also reads the confirmed canvas and omits the deleted stop!
        let offlineAccount = LioOfflineAccount(messageDirectory: root, accountID: "acct-1", isCurrent: { true })
        let offlineTrips = offlineAccount.offlineTrips(language: .chinese)
        let offlineBook = try #require(offlineTrips.books.first { $0.savedTripID == plan.tripID })
        #expect(offlineBook.itinerary.days.flatMap(\.stops).map(\.id) == ["stop-bj-1"])
    }

    // MARK: - P06: End Trip Scope Honesty & Persistent Ended-Trip History

    @Test func p06EndedJourneyHistoryPersistsAcrossRestartAndRespectsAccessRefused() throws {
        let dir = tempDir("p06")
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = LioTripHomeStore(directory: dir, isCurrent: { true })

        let model1 = LioTripHomeModel(store: store)
        model1.recordEndedJourney(id: "j-ended-1", title: "北京上海五日游", endedAt: Date(timeIntervalSince1970: 1_790_000_000))
        model1.end(plan: "trip-1")

        // Simulate full app restart by instantiating a brand-new model reading from disk.
        let model2 = LioTripHomeModel(store: store)
        #expect(model2.endedJourneys.count == 1)
        #expect(model2.endedJourneys.first?.journeyID == "j-ended-1")
        #expect(model2.endedJourneys.first?.title == "北京上海五日游")

        // Visible history merges session IDs + persisted records, deduplicated, and fails closed when access is refused.
        let visible = LioEndedJourneyHistory.visible(
            persisted: model2.endedJourneys,
            sessionArchivedIDs: ["j-ended-2", "j-ended-1"],
            journeyAccessRefused: false,
            hasJourneyStore: true
        )
        #expect(visible.map(\.journeyID) == ["j-ended-2", "j-ended-1"])
        #expect(LioEndedJourneyHistory.visible(
            persisted: model2.endedJourneys,
            sessionArchivedIDs: ["j-ended-1"],
            journeyAccessRefused: true,
            hasJourneyStore: true
        ).isEmpty)
        #expect(LioEndedJourneyHistory.visible(
            persisted: model2.endedJourneys,
            sessionArchivedIDs: ["j-ended-1"],
            journeyAccessRefused: false,
            hasJourneyStore: false
        ).isEmpty)

        // Failure messages return explicit non-empty reasons for .notSaved and .failed.
        let notSavedResult = try JourneyV1.writeResult(
            Data(#"{"action_id":"a-1","state":"not_saved","reason":"busy","trip":null,"needs_version":null,"diff":[],"summary":""}"#.utf8)
        )
        #expect(LioTripEndCopy.failureMessage(for: .failed(.busy), .chinese)?.isEmpty == false)
        #expect(LioTripEndCopy.failureMessage(for: .failed(.signInRequired), .english)?.isEmpty == false)
        #expect(LioTripEndCopy.failureMessage(for: .failed(.denied), .english)?.isEmpty == false)
        #expect(LioTripEndCopy.failureMessage(for: .notSaved(notSavedResult), .chinese)?.isEmpty == false)
    }

    // MARK: - P04 + 7-Language Parity Across All New Copy

    @Test func allNewSafetyCopyCoversAll7LanguagesWithoutPlaceholders() {
        let sampleDate = Date(timeIntervalSince1970: 1_790_000_000)
        let reasons: [LioStayHotelResolution.MismatchReason] = [
            .differentCity(savedCityKey: "beijing", currentCityKey: "shanghai"),
            .differentJourney,
            .outsideStayDates(checkIn: LioTripDay("2026-10-01"), checkOut: LioTripDay("2026-10-03")),
            .unconfirmedBinding,
        ]
        for language in LioLanguage.allCases {
            var strings: [String] = [
                LioStayHotelSafetyCopy.lastSavedBadge(language),
                LioStayHotelSafetyCopy.chooseHotelAction(language),
                LioStayHotelSafetyCopy.confirmForThisStayAction(language),
                LioTripTransitSafetyCopy.directionBadge(.arrival, language),
                LioTripTransitSafetyCopy.directionBadge(.intercity, language),
                LioTripTransitSafetyCopy.directionBadge(.departure, language),
                LioTripTransitSafetyCopy.departureTransitPendingTitle(language),
                LioTripTransitSafetyCopy.departureTransitPendingDetail(language),
                LioTripEndCopy.dialogTitle(language),
                LioTripEndCopy.dialogMessage(hasCloudJourney: true, language),
                LioTripEndCopy.dialogMessage(hasCloudJourney: false, language),
                LioTripEndCopy.clearLocalOnlyAction(language),
                LioTripEndCopy.endCloudTripAction(language),
                LioTripEndCopy.cancelAction(language),
                LioTripEndCopy.failureTitle(language),
                LioTripEndCopy.pastTripsListTitle(language),
                LioTripEndCopy.pastTripsListEmpty(language),
                LioWishlistCopy.viewInWantToGo(language),
                LioTaxiCityConfirmation.chooseCityLabel(language),
                LioTaxiCityConfirmation.confirmCityPrompt(language),
                LioTaxiCityConfirmation.unsupportedDetectedCityNotice(detectedCity: "苏州", language),
                LioRoadbookOfflineCopy.coldLaunchBoundary(language),
                LioRoadbookOfflineCopy.exportPDFToFiles(language),
                LioLiveActivityCopy.arrivalToday(language),
                LioLiveActivityCopy.departureToday(language),
                LioLiveActivityCopy.departureTomorrow(language),
                LioLiveActivityCopy.intercityToday(language),
                LioLiveActivityCopy.todayLabel(language),
            ]
            for reason in reasons {
                strings.append(LioStayHotelSafetyCopy.mismatchNotice(reason: reason, hotelName: "Test Hotel", language: language))
            }
            if let ended = LioTripEndCopy.endedOnLabel(sampleDate, language) {
                strings.append(ended)
            }
            for text in strings {
                let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!trimmed.isEmpty, "Empty copy for \(language)")
                #expect(!trimmed.contains("TODO") && !trimmed.contains("TBD"))
            }
            if language != .english {
                // Non-English locales must be genuinely localized, never silently falling back to English.
                #expect(LioRoadbookOfflineCopy.coldLaunchBoundary(language) != LioRoadbookOfflineCopy.coldLaunchBoundary(.english))
                #expect(LioTripTransitSafetyCopy.departureTransitPendingTitle(language) != LioTripTransitSafetyCopy.departureTransitPendingTitle(.english))
                #expect(LioStayHotelSafetyCopy.lastSavedBadge(language) != LioStayHotelSafetyCopy.lastSavedBadge(.english))
                #expect(LioTripEndCopy.endCloudTripAction(language) != LioTripEndCopy.endCloudTripAction(.english))
                #expect(LioTaxiCityConfirmation.chooseCityLabel(language) != LioTaxiCityConfirmation.chooseCityLabel(.english))
                #expect(LioWishlistCopy.viewInWantToGo(language) != LioWishlistCopy.viewInWantToGo(.english))
            }
        }
    }

    // MARK: - R1 Adversarial Review Regression Tests (P0 + P1-1..P1-6 + P2)

    @Test func r1P0ToolAndPassGatesRejectUnboundCrossCityAndExpiredHotels() {
        let legacyUnbound = beijingHotel(withBinding: false)
        let bjBound = beijingHotel(journeyID: "j-1", cityKey: "beijing",
                                   checkIn: LioTripDay("2026-10-01"), checkOut: LioTripDay("2026-10-03"))
        let shContext = LioStayHotelContext(
            journeyID: "j-1",
            activeCityKey: "shanghai",
            today: LioTripDay("2026-10-04")!,
            tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"),
            phase: .arrivalDay,
            isMultiCityTrip: true
        )

        // 1. Tool gate fails closed on legacy unbound hotel even when context == nil, and blocks Beijing hotel in Shanghai.
        #expect(LioStayHotelMatcher.confirmedHotelForTool(legacyUnbound, context: nil) == nil)
        #expect(LioStayHotelMatcher.confirmedHotelForTool(bjBound, context: shContext) == nil)
        #expect(LioArrivalHotel.confirmedDestination(myHotel: bjBound, context: shContext, tripHotels: []) == nil)
        #expect(LioArrivalHotel.confirmedDestination(myHotel: legacyUnbound, context: nil, tripHotels: []) == nil)

        // 2. Full Plan tripScopedHotel rejects unbound saves, other journeys, and expired stay dates.
        #expect(LioStayHotelMatcher.tripScopedHotel(
            legacyUnbound, journeyID: "j-1", tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"), today: LioTripDay("2026-10-04")!, phase: .inChina(day: 4)
        ) == nil)
        let expiredHotel = beijingHotel(journeyID: "j-1", cityKey: "beijing",
                                        checkIn: LioTripDay("2026-09-01"), checkOut: LioTripDay("2026-09-05"))
        #expect(LioStayHotelMatcher.tripScopedHotel(
            expiredHotel, journeyID: "j-1", tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"), today: LioTripDay("2026-10-04")!, phase: .inChina(day: 4)
        ) == nil)
        // Valid stay within trip window passes tripScopedHotel (per-city isolation then filters per segment).
        #expect(LioStayHotelMatcher.tripScopedHotel(
            bjBound, journeyID: "j-1", tripArrival: LioTripDay("2026-10-01"),
            tripLastDay: LioTripDay("2026-10-06"), today: LioTripDay("2026-10-04")!, phase: .inChina(day: 4)
        ) == bjBound)

        // 3. Stop pass resolver refuses unbound legacy hotel AND refuses unnamed Shanghai hotel stop binding Beijing hotel.
        let unnamedSHPasses = LioTripStopPassResolver.passes(
            stopID: "s-sh-unnamed",
            kind: .hotel,
            nameZH: "",
            nameEN: "",
            addressZH: nil,
            time: "21:00",
            savedHotel: bjBound,
            fixedItems: [],
            arrivalNumber: nil,
            stopCityKey: "shanghai",
            stopDate: LioTripDay("2026-10-04"),
            language: .chinese
        )
        let unnamedSHHotelPass = unnamedSHPasses.first { $0.kind == .hotelConfirmation }
        #expect(unnamedSHHotelPass?.publicShowCard == nil)
        #expect(unnamedSHHotelPass?.personalLines.contains { $0.contains("王府井") } != true)

        let unboundPasses = LioTripStopPassResolver.passes(
            stopID: "s-bj-unbound",
            kind: .hotel,
            nameZH: "北京王府井希尔顿酒店",
            nameEN: "Hilton Beijing Wangfujing",
            addressZH: "北京市东城区王府井东街8号",
            time: "15:00",
            savedHotel: legacyUnbound,
            fixedItems: [],
            arrivalNumber: nil,
            stopCityKey: "beijing",
            language: .chinese
        )
        let unboundHotelPass = unboundPasses.first { $0.kind == .hotelConfirmation }
        #expect(unboundHotelPass?.personalLines.contains { $0.contains("1208") } != true)
    }

    @Test func r1P1_1StreetNamesNeverHijackAdministrativeCity() {
        #expect(LioTripsCityResolver.cityID(fromAddress: "广州市越秀区北京路88号") == "guangzhou")
        #expect(LioTripsCityResolver.cityID(from: "广州市越秀区北京路88号") == "guangzhou")
        #expect(LioTripsCityResolver.cityID(fromAddress: "南京市鼓楼区上海路10号") == "nanjing")
        #expect(LioTripsCityResolver.cityID(from: "南京市鼓楼区上海路10号") == "nanjing")
        #expect(LioTripsCityResolver.cityID(fromAddress: "江苏省苏州市姑苏区上海路5号") == "suzhou")
        #expect(LioTripsCityResolver.cityID(fromAddress: "北京路步行街88号") == nil)
        #expect(LioTripsCityResolver.cityID(from: "北京路步行街88号") == nil)

        let gzHotel = LioStayHotel(
            place: LioTaxiPlace(
                nameZH: "北京路假日酒店",
                nameEN: "Holiday Inn Beijing Road",
                addressZH: "广州市越秀区北京路88号",
                addressEN: "88 Beijing Road, Yuexiu, Guangzhou",
                coordinate: .init(latitude: 23.1260, longitude: 113.2689, referenceSystem: .gcj02)
            ),
            roomNumber: nil,
            source: .manual
        )
        #expect(gzHotel.resolvedCityKey == "guangzhou")
    }

    @Test func r1P1_3FromRoadbookKeepsTaxiBindingForRemainingStopsAfterCanvasDelete() throws {
        let root = tempDir("r1-p1-3")
        defer { try? FileManager.default.removeItem(at: root) }

        let plan = multiCityPlan(tripID: LioPlanSummary.templatePrefix + "bj-sh")
        let savedPlansStore = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: root), isCurrent: { true })
        try savedPlansStore.save(plan)
        let savedPlansModel = LioSavedPlansModel(store: savedPlansStore)
        let canvasStore = LioTripCanvasStore(directory: LioTripHomeStore.storageDirectory(inMessageDirectory: root), isCurrent: { true })

        // Delete Day 2 stop on the template canvas.
        let canvasModel = LioTripCanvasModel(plan: plan, store: canvasStore)
        canvasModel.remove("stop-sh-1")
        let confirmedCanvas = try #require(try canvasStore.canvas(for: plan.tripID))
        let editedBook = LioRoadbook(savedPlan: plan, canvas: confirmedCanvas)

        // Build candidate taxi places from savedPlansModel for remaining stop-bj-1.
        let candidates = LioTaxiTripPlaces.forTools(
            saved: savedPlansModel,
            store: savedPlansStore,
            source: LioJourneySource(),
            client: nil,
            session: nil,
            isCurrent: { true }
        )
        let stop = try #require(editedBook.itinerary.days.first?.stops.first)
        var actions = LioPlaceActions(stop: stop) { _ in true }
        actions.bindTaxi(in: editedBook, stopID: stop.id, saved: savedPlansModel, candidates: candidates,
                         selectedScope: nil, canvasStore: canvasStore)
        #expect(actions.taxi != nil)
        #expect(actions.taxi?.taxiReference != nil)
    }

    @Test func r1P1_4LocalPlanDeletingAndPromotingMergedLocalWishesNeverResurrects() throws {
        let dir = tempDir("r1-p1-4")
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = LioTripCanvasStore(directory: dir, isCurrent: { true })

        let plan = multiCityPlan(tripID: "chat-bj-sh")
        let chatPlan = LioPlanSummary(tripID: plan.tripID, tripVersion: 1, source: .chat,
                                      startDate: plan.startDate, itinerary: plan.itinerary)
        let place1 = try makePlace(id: "pl_bj_yhy", nameZH: "颐和园", nameEN: "Summer Palace")
        let place2 = try makePlace(id: "pl_sh_yuyuan", nameZH: "豫园", nameEN: "Yu Garden", city: "shanghai")

        // Save both places into standalone `"local"` canvas.
        #expect(store.addWish(place1, plan: nil) == .added)
        #expect(store.addWish(place2, plan: nil) == .added)

        // Open local plan canvas: both `"local"` wishes merge in.
        let model = LioTripCanvasModel(plan: chatPlan, store: store)
        #expect(model.canvas.wishlist.count == 2)
        #expect(model.localOnlyWishIDs.count == 2)

        // 1. Delete "颐和园" -> must delete from standalone `"local"` so reopening NEVER resurrects it!
        let yhyID = try #require(model.canvas.wishlist.first { $0.nameZH == "颐和园" }?.id)
        model.remove(yhyID)
        #expect(model.canvas.wishlist.count == 1)

        // 2. Make an unrelated edit (add a day) -> plan disk archive must NOT persist the untouched `"local"` wish!
        model.addDay()
        let savedPlanCanvas = try #require(try store.canvas(for: chatPlan.tripID))
        #expect(savedPlanCanvas.wishlist.isEmpty)

        // 3. Reopen the local plan -> "颐和园" stays gone, "豫园" still visible once.
        let reopened = LioTripCanvasModel(plan: chatPlan, store: store)
        #expect(reopened.canvas.wishlist.map(\.nameZH) == ["豫园"])

        // 3b. Edit "豫园" in English mode -> persists `nameEN` cleanly to standalone `"local"`.
        let yuyuanID = try #require(reopened.canvas.wishlist.first?.id)
        reopened.edit(yuyuanID, name: "Yu Garden Tea House", in: .english, time: .some("14:00"))
        let editedLocal = try #require(LioUnifiedWishlist.localWishes(in: store, tripID: nil).first)
        #expect(editedLocal.nameEN == "Yu Garden Tea House")
        #expect(editedLocal.time == "14:00")

        // 4. Promote "豫园" to Day 1 -> moves into plan Day 1 AND removes from standalone `"local"`.
        let day1ID = try #require(reopened.canvas.days.first?.id)
        reopened.moveToEnd(yuyuanID, ofDay: day1ID)
        #expect(LioUnifiedWishlist.localWishes(in: store, tripID: nil).isEmpty)
        let afterPromote = try #require(try store.canvas(for: chatPlan.tripID))
        #expect(afterPromote.days.first?.points.contains { $0.nameZH == "豫园" } == true)
    }

    @Test func r1P1_6MidTripDomesticFlightAndDepartureCrossBorderHSRDirections() {
        let arrivalDay = LioTripDay("2026-10-01")!
        let midDay = LioTripDay("2026-10-03")!
        let departureDay = LioTripDay("2026-10-05")!

        // 1. Mid-trip domestic flight containing generic "depart" must classify as `.intercity` (NOT `.departure`).
        let domesticFlight = LioTripsFixedItemStatus(
            id: "dom-1",
            description: "MU5101 Beijing to Shanghai depart 10:00",
            kind: "transport",
            bookingStatus: .booked,
            startDate: midDay
        )
        #expect(LioTripTransitResolver.direction(of: domesticFlight, arrivalDay: arrivalDay, departureDay: departureDay) == .intercity)
        let midResolved = LioTripTransitResolver.resolveTodayTransit(
            phase: .inChina(day: 3),
            today: midDay,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: "CA981",
            fixedItems: [domesticFlight]
        )
        if case .confirmed(let model, .intercity)? = midResolved {
            #expect(model.code == "MU5101")
        } else {
            Issue.record("Expected mid-trip domestic flight MU5101 as .intercity, got \(String(describing: midResolved))")
        }

        // 2. Departure-day cross-border HSR (G99 West Kowloon) must classify as `.departure` (NOT downgraded to `.intercity`).
        let crossBorderHSR = LioTripsFixedItemStatus(
            id: "hsr-dep-1",
            description: "G99 深圳北 -> 香港西九龙 departure",
            kind: "transport",
            bookingStatus: .booked,
            startDate: departureDay
        )
        #expect(LioTripTransitResolver.direction(of: crossBorderHSR, arrivalDay: arrivalDay, departureDay: departureDay) == .departure)
        let depResolved = LioTripTransitResolver.resolveTodayTransit(
            phase: .departureDay(day: 5),
            today: departureDay,
            arrivalDay: arrivalDay,
            departureDay: departureDay,
            arrivalNumber: "CA981",
            fixedItems: [crossBorderHSR]
        )
        if case .confirmed(let model, .departure)? = depResolved {
            #expect(model.code == "G99")
        } else {
            Issue.record("Expected departure-day cross-border HSR G99 as .departure, got \(String(describing: depResolved))")
        }
    }

    @Test func r1P2_2SameNameDistinctPlaceIDsAreNeverFalselyDeduplicated() throws {
        let dir = tempDir("r1-p2-2")
        defer { try? FileManager.default.removeItem(at: dir) }
        let store = LioTripCanvasStore(directory: dir, isCurrent: { true })

        let shLuXun = try makePlace(id: "pl_sh_luxun", nameZH: "鲁迅公园", nameEN: "Lu Xun Park", city: "shanghai")
        let qdLuXun = try makePlace(id: "pl_qd_luxun", nameZH: "鲁迅公园", nameEN: "Lu Xun Park", city: "qingdao")

        #expect(store.addWish(shLuXun, plan: nil) == .added)
        #expect(store.addWish(qdLuXun, plan: nil) == .added)
        #expect(store.addWish(shLuXun, plan: nil) == .alreadyThere)

        let wishes = LioUnifiedWishlist.localWishes(in: store, tripID: nil)
        #expect(wishes.count == 2)
        #expect(Set(wishes.compactMap(\.placeID)) == ["pl_sh_luxun", "pl_qd_luxun"])
    }
}
