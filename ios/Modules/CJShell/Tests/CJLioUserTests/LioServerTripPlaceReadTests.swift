import CJTripClient
import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// #1723. The server is the only copy. Two identically named stops, only one bound to a place snapshot.
@MainActor struct LioServerTripPlaceReadTests {
    private typealias JSON = [String: Any]

    private func record(id: String = "trip-a", version: Int = 1, crs: String = "GCJ-02",
                        address: String = "合成路", longitude: String = "116.1", provider: String = "gaode") throws -> StructuredTripRecord {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../CJTripClient/Tests/CJTripClientTests/Fixtures/STRUCTURED-V1.json")
            .standardizedFileURL
        let examples = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [JSON])
        let example = try #require(examples.first { $0["name"] as? String == "sources" })
        let encoded = try #require(example["canonical_utf8_base64"] as? String)
        let bytes = try #require(Data(base64Encoded: encoded))
        var content = try #require(JSONSerialization.jsonObject(with: bytes) as? JSON)
        let items = try #require(content["items"] as? [JSON])
        let bound = try #require(items.first { $0["id"] as? String == "source-item-2" })
        var other = bound
        other["id"] = "same-name"
        other["source_category"] = "unknown"
        other["source_refs"] = [String]()
        content["items"] = [other, bound]

        let sources = try #require(content["sources"] as? [JSON])
        var source = try #require(sources.first { $0["kind"] as? String == "place" })
        let original = try #require(source["snapshot_utf8_base64"] as? String)
        let snapshot = try #require(Data(base64Encoded: original))
        let changed = Data(String(decoding: snapshot, as: UTF8.self)
            .replacingOccurrences(of: "116.1", with: longitude)
            .replacingOccurrences(of: "gaode", with: provider)
            .replacingOccurrences(of: "GCJ-02", with: crs)
            .replacingOccurrences(of: "合成路", with: address).utf8)
        source["snapshot_utf8_base64"] = changed.base64EncodedString()
        source["snapshot_sha256"] = SHA256.hash(data: changed).map { String(format: "%02x", $0) }.joined()
        content["sources"] = [source]

        let data = try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
        let hash = try StructuredTripDocument.decode(data).contentSHA256
        let trace = "00000000-0000-4000-8000-000000000001"
        let response = Data("""
        {"version":"TRIP-structured-read.1","request_id":"\(trace)","trip":{"trip_id":"\(id)","version":\(version),
         "content_sha256":"\(hash)","content":\(String(decoding: data, as: UTF8.self))}}
        """.utf8)
        return try #require(try StructuredTripReadV1.detail(response, requestID: trace))
    }

    private func library(_ record: StructuredTripRecord, listedVersion: Int? = 1, hasHash: Bool = true) -> LioTripLibrary {
        LioTripLibrary(entries: {
            [.init(tripID: "trip-a", title: record.document.title, calendar: nil, dayCount: nil,
                   version: listedVersion, contentSHA256: hasHash ? record.document.contentSHA256 : nil)]
        }, record: { _ in .legacy(record) })
    }

    @Test func serverOnlyTripKeepsExactlyTheBoundDestination() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        await model.refresh(library: try library(record()), localIDs: [], owner: UUID())
        let home = LioTripChecklist(.init(now: .now, plans: model.plans))
        let plan = try #require(home.plan)
        #expect(plan.tripID == "trip-a" && plan.tripVersion == 1)
        #expect(home.schedule.flatMap(\.stops).map(\.name) == ["合成公园", "合成公园"])
        let book = LioRoadbook(savedPlan: plan)
        #expect(book.itinerary == plan.itinerary)
        let stops = book.itinerary.days.flatMap(\.stops)
        try #require(stops.map(\.id) == ["same-name", "source-item-2"])
        #expect(stops.allSatisfy { $0.kind == .unspecified })
        #expect(!stops[0].place.matched && stops[0].place.mapPoint == nil && stops[0].place.driverAddress == nil)
        #expect(LioPlaceActions(stop: stops[0], available: { _ in true }).taxi == nil)
        let destination = try #require(LioRoadbook.taxiDestination(stops[1].place))
        #expect(destination.addressZH == "合成路")
        #expect(destination.coordinate == .init(latitude: 39.1, longitude: 116.1, referenceSystem: .gcj02))
        let route = try #require(LioPlaceActions(stop: stops[1], available: { $0 == .taxi }).taxi)
        #expect(LioTaxiPlace(route: route) == destination)
        #expect(LioPlaceActions(stop: stops[1], available: { _ in false }).taxi == nil)
    }

    @Test func aMissingGateOrUnusableSnapshotCannotOfferARide() async throws {
        let signedIn = UUID()
        let normal = try library(record())
        for (source, enabled, owner) in [
            (normal, false, signedIn), (normal, true, nil as UUID?),
            (try library(record(), listedVersion: nil), true, signedIn),
            (try library(record(), hasHash: false), true, signedIn),
            (try library(record(crs: "WGS84")), true, signedIn),
            (try library(record(provider: "invalid")), true, signedIn),
            (try library(record(address: "调用高德 /v3/place")), true, signedIn)
        ] {
            let model = LioServerTripPlans(placesEnabled: enabled)
            await model.refresh(library: source, localIDs: [], owner: owner)
            let plan = try #require(model.plans.first)
            #expect(plan.stopCount == 2)
            #expect(plan.itinerary.days.flatMap(\.stops).allSatisfy { !$0.place.matched && $0.place.address == nil && $0.place.point == nil })
        }
    }

    @Test func aChangedTripCannotReuseOldCoordinatesOrCrossSessions() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let source = try library(record())
        await model.refresh(library: source, localIDs: [], owner: owner)
        #expect(LioTaxiTripPlaces.confirmed(in: model.plans).count == 1)
        await model.refresh(library: try library(record(), listedVersion: 2), localIDs: [], revision: 1, owner: owner)
        #expect(model.plans.first?.tripVersion == 1 && LioTaxiTripPlaces.confirmed(in: model.plans).isEmpty)
        await model.refresh(library: try library(record(version: 2), listedVersion: 2), localIDs: [], revision: 2, owner: owner)
        #expect(model.plans.first?.tripVersion == 2 && LioTaxiTripPlaces.confirmed(in: model.plans).count == 1)
        await model.refresh(library: source, localIDs: [], revision: 3, owner: owner)
        #expect(model.plans.first?.tripVersion == 2 && LioTaxiTripPlaces.confirmed(in: model.plans).isEmpty)
        await model.refresh(library: try library(record(id: "other")), localIDs: [], owner: UUID())
        #expect(model.plans.isEmpty)
        await model.refresh(library: source, localIDs: ["trip-a"], owner: owner)
        #expect(model.plans.isEmpty)
    }

    @Test func aRolledBackListingCannotMakeASummaryAPermanentCacheHit() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let reads = LioServerTripPlansTests.Reads()
        var counts: [Int] = []
        for (revision, version) in [2, 1, 2, 2].enumerated() {
            let detail = try record(version: version)
            let source = try listed(detail, detail: detail, reads: reads)
            await model.refresh(library: source, localIDs: [], revision: revision, owner: owner)
            #expect(model.plans.map(\.tripVersion) == [2])
            counts.append(LioTaxiTripPlaces.confirmed(in: model.plans).count)
        }
        #expect(counts == [1, 0, 1, 1])
        #expect(reads.details == ["trip-a", "trip-a", "trip-a"])
    }

    private func listingRow(_ listed: StructuredTripRecord) -> JSON {
        ["trip_id": listed.tripID, "version": listed.version, "title": listed.document.title,
         "content_version": listed.document.version.rawValue, "content_sha256": listed.document.contentSHA256]
    }

    /// Exercise the public list adapter so discarding content_sha256 fails this test.
    private func listed(_ listed: StructuredTripRecord, detail: StructuredTripRecord?,
                        reads: LioServerTripPlansTests.Reads, calendar: Bool = false) throws -> LioTripLibrary {
        let trace = "00000000-0000-4000-8000-000000000001"
        var row = listingRow(listed)
        if calendar {
            row["calendar"] = NSNull()
            row["day_count"] = NSNull()
        }
        let version = calendar ? "TRIP-structured-read.2" : "TRIP-structured-read.1"
        let body = try JSONSerialization.data(withJSONObject: ["version": version, "request_id": trace,
                                                               "trips": [row], "next_after": NSNull()] as JSON)
        if calendar {
            let page = try CalendarStructuredTripReadV2.page(body, requestID: trace)
            return LioTripLibrary(calendarList: { page.trips }, calendarDetail: { id in
                reads.details.append(id)
                return detail.map { .init(tripID: $0.tripID, version: $0.version, content: .legacy($0.document)) }
            })
        }
        let page = try StructuredTripReadV1.page(body, requestID: trace)
        return LioTripLibrary(list: { page.trips }, detail: { id in
            reads.details.append(id)
            return detail
        })
    }

    @Test(arguments: [false, true])
    func coldReadWithConflictingContentCannotOfferAPlace(calendar: Bool) async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let reads = LioServerTripPlansTests.Reads()
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        let owner = UUID()
        await model.refresh(library: try listed(a, detail: b, reads: reads, calendar: calendar), localIDs: [], owner: owner)
        let summary = try #require(model.plans.first)
        #expect(summary.stopCount == 2)
        for stop in summary.itinerary.days.flatMap(\.stops) {
            #expect(!stop.place.matched && stop.place.address == nil && stop.place.point == nil)
            #expect(LioPlaceActions(stop: stop, available: { _ in true }).taxi == nil)
        }
        #expect(LioTaxiTripPlaces.confirmed(in: model.plans).isEmpty)
        await model.refresh(library: try listed(a, detail: a, reads: reads, calendar: calendar), localIDs: [], revision: 1, owner: owner)
        #expect(LioTaxiTripPlaces.confirmed(in: model.plans).map(\.addressZH) == ["合成路"])
        #expect(reads.details.count == 2)
    }

    @Test func aMissingListingHashCannotReuseAConfirmedDestination() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let detail = try record()
        for (revision, hasHash) in [true, false, true].enumerated() {
            await model.refresh(library: library(detail, hasHash: hasHash), localIDs: [], revision: revision, owner: owner)
            let plan = try #require(model.plans.first)
            #expect(plan.stopCount == 2)
            #expect(LioTaxiTripPlaces.confirmed(in: [plan]).count == (hasHash ? 1 : 0))
        }
    }

    @Test func sameVersionWithDifferentListedContentMustReadAgain() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let reads = LioServerTripPlansTests.Reads()
        let owner = UUID()
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        for (revision, pair) in [(a, a), (b, b), (b, b), (a, b), (a, a)].enumerated() {
            let library = try listed(pair.0, detail: pair.1, reads: reads)
            await model.refresh(library: library, localIDs: [], revision: revision, owner: owner)
            let destinations = LioTaxiTripPlaces.confirmed(in: model.plans)
            if revision == 3 {
                #expect(destinations.isEmpty)
            } else {
                let taxi = try #require(destinations.first)
                let changed = revision == 1 || revision == 2
                #expect(taxi.addressZH == (changed ? "另一条路" : "合成路"))
                #expect(taxi.coordinate.longitude == (changed ? 116.5 : 116.1))
            }
        }
        #expect(reads.details.count == 4, "only the unchanged, verified B/B is a cache hit")
    }

    /// A read.3 reply alone is enough for a typed plan. The old library's read.1 decoder cannot consume it.
    @Test func richDetailSuppliesKindsWithoutALocalCopy() throws {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("contracts/trip/structured-examples.4.json"))
        let file = try #require(JSONSerialization.jsonObject(with: data) as? JSON)
        let cases = try #require(file["cases"] as? [String: JSON])
        let content = try #require(cases["matched"]?["content"] as? JSON)
        let bytes = try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys, .withoutEscapingSlashes])
        let hash = try RichStructuredTripDocument.decode(bytes).contentSHA256
        let trace = "00000000-0000-4000-8000-000000000001"
        let response = Data("""
        {"version":"TRIP-structured-read.3","request_id":"\(trace)","trip":{"trip_id":"trip-b","version":7,
         "content_sha256":"\(hash)","content":\(String(decoding: bytes, as: UTF8.self))}}
        """.utf8)
        #expect(throws: TripFailure.invalidResponse) { try StructuredTripReadV1.detail(response, requestID: trace) }
        let record = try #require(try RichStructuredTripReadV3.detail(response, requestID: trace))
        guard case .rich(let document) = record.content else { Issue.record("Expected structured.4"); return }
        let plan = try LioPlanSummary(chatTripID: record.tripID, version: Int64(record.version), document: document)
        let home = LioTripChecklist(.init(now: .now, plans: [plan]))
        let book = LioRoadbook(savedPlan: try #require(home.plan))
        let stops = book.itinerary.days.flatMap(\.stops)
        let sight = try #require(stops.first { $0.id == "item-1" })
        let meal = try #require(stops.first { $0.id == "item-2" })
        #expect(sight.kind == .sight && meal.kind == .meal)
        #expect(sight.place.driverAddress == "合成地址 / Synthetic address")
        #expect(sight.place.mapPoint == .init(latitude: 39.9, longitude: 116.3))
        #expect(LioTaxiTripPlaces.confirmed(in: [plan]).count == 2)
    }
}

extension LioServerTripPlaceReadTests {
    @Test func sameVersionRouteChangesReachTheLibraryAndOpenCanvasWithoutReplacingTheArchive() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        let model = LioServerTripPlans(placesEnabled: true)
        let reads = LioServerTripPlansTests.Reads()
        let owner = UUID()
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        let v3 = try record(version: 3, address: "另一条路", longitude: "116.5")
        let cases: [(StructuredTripRecord, StructuredTripRecord, String?, Double?)] = [
            (a, a, "合成路", 116.1), (b, b, "另一条路", 116.5), (a, b, nil, nil), (v3, v3, "另一条路", 116.5)
        ]
        var open: LioTripCanvasModel?
        let stamp = Date(timeIntervalSince1970: 1_700_000_000)
        for (index, step) in cases.enumerated() {
            let (listing, detail, address, longitude) = step
            let library = try listed(listing, detail: detail, reads: reads)
            await model.refresh(library: library, localIDs: [], revision: index, owner: owner)
            let home = LioTripChecklist(.init(now: .now, plans: model.plans))
            let plan = try #require(home.plan)
            let fresh = LioRoadbook(savedPlan: plan)
            if index == 0 {
                try store.save(fresh.kept(at: stamp))
                open = LioTripCanvasModel(plan: plan, store: nil)
            }
            let kept = store.load()
            let books = LioRoadbook.library(kept: kept, candidates: [fresh], language: .chinese)
            let current = try #require(books.first { $0.id == fresh.id })
            #expect(books.filter { $0.id == fresh.id }.count == 1)
            #expect(current.itinerary == plan.itinerary)
            let stops = current.itinerary.days.flatMap(\.stops)
            let routes = stops.compactMap { LioPlaceActions(stop: $0, available: { $0 == .taxi }).taxi }
            let destinations = routes.compactMap(LioTaxiPlace.init(route:))
            #expect(destinations.count == (address == nil ? 0 : 1))
            #expect(destinations.first?.addressZH == address && destinations.first?.coordinate.longitude == longitude)
            #expect(stops.first?.place.driverAddress == nil && stops.first?.place.mapPoint == nil)

            let screen = try #require(open)
            screen.receive(plan)
            let points = LioTripMapPlaces.from(canvas: screen.mapCanvas)
            #expect(points.map(\.id) == ["same-name", "source-item-2"])
            #expect(points.first?.address == nil && points.first?.coordinate == nil)
            #expect(points.last?.address == address && points.last?.longitude == longitude)
            #expect(!screen.canvas.hasLocalChanges && screen.canvas.sourceVersion == plan.tripVersion)
            if index == 1 || index == 2 {
                let previous = try #require(current.earlierCopy(in: kept))
                #expect(previous.createdAt == stamp && previous.route != current.route)
                #expect(previous.itinerary.days.first?.stops.last?.place.driverAddress == "合成路")
                #expect(LioRoadbookOffline.read(current, store: store) == .different)
            } else {
                #expect(current.earlierCopy(in: kept) == nil)
            }
            #expect(store.load().first?.createdAt == stamp)
        }
        let offline = LioRoadbook.library(kept: store.load(), candidates: [], language: .english)
        #expect(offline.first?.itinerary.days.first?.stops.last?.place.driverAddress == "合成路")
        #expect(offline.first?.createdAt == stamp)
    }

    @Test func missingHashAndRollbackHideDestinationsUntilVerifiedAgain() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let a = try record(version: 2)
        let older = try record(version: 1)
        let sources = [library(a, listedVersion: 2), library(a, listedVersion: 2, hasHash: false),
                       library(a, listedVersion: 2), library(older), library(a, listedVersion: 2)]
        var screen: LioTripCanvasModel?
        var kept: [LioRoadbook] = []
        for (index, source) in sources.enumerated() {
            await model.refresh(library: source, localIDs: [], revision: index, owner: owner)
            let plan = try #require(model.plans.first)
            let fresh = LioRoadbook(savedPlan: plan)
            if index == 0 {
                screen = LioTripCanvasModel(plan: plan, store: nil)
                kept = [fresh.kept()]
            }
            let current = try #require(LioRoadbook.library(kept: kept, candidates: [fresh], language: .english).first)
            let address = index.isMultiple(of: 2) ? "合成路" : nil
            #expect(current.itinerary.days.first?.stops.last?.place.driverAddress == address)
            screen?.receive(plan)
            #expect(screen?.canvas.point("source-item-2")?.address == address)
            #expect(screen?.canvas.sourceVersion == 2)
        }
    }

    @Test func aSameVersionRefreshProtectsEditsWishesUndoAndOtherAccounts() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioTripCanvasStore(directory: directory, isCurrent: { true })
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        await model.refresh(library: try library(record()), localIDs: [], owner: owner)
        let a = try #require(model.plans.first)
        await model.refresh(library: try library(record(address: "另一条路", longitude: "116.5")),
                            localIDs: [], revision: 1, owner: owner)
        let b = try #require(model.plans.first)
        let untouched = LioTripCanvas(plan: a)
        try store.save(untouched)
        let updated = LioTripCanvasModel(plan: b, store: store)
        #expect(updated.canvas.point("source-item-2")?.address == "另一条路")
        #expect(try store.load() == [untouched], "refresh must not write")
        let edited = LioTripCanvasModel(plan: a, store: store)
        edited.addWish("胡同")
        edited.edit("same-name", name: "我的公园")
        let mine = edited.canvas
        edited.receive(b)
        #expect(edited.canvas == mine && edited.canUndo)
        #expect(edited.mapCanvas.point("source-item-2")?.coordinate == nil)
        #expect(edited.mapCanvas.point("source-item-2")?.address == nil)
        #expect(edited.mapCanvas.wishlist == mine.wishlist)
        let reopened = LioTripCanvasModel(plan: b, store: store)
        #expect(reopened.canvas == mine && reopened.mapCanvas == edited.mapCanvas)
        #expect(try store.load() == [mine])
        edited.undo()
        #expect(edited.canvas.wishlist.first?.nameZH == "胡同")
        #expect(edited.canvas.point("same-name")?.nameZH == "合成公园")

        let retired = LioTripCanvasStore(directory: directory, isCurrent: { false })
        let inactive = LioTripCanvasModel(plan: nil, store: retired)
        #expect(!inactive.sessionIsCurrent && inactive.canvas.isEmpty)
        #expect(throws: CancellationError.self) { try retired.load() }
        let books = LioRoadbookStore(directory: directory.appendingPathComponent("books"))
        try books.save(LioRoadbook(savedPlan: a))
        let other = LioRoadbookStore(directory: books.directory, isCurrent: { false })
        #expect(LioRoadbookCopies(store: other).books.isEmpty)
        #expect(LioRoadbookOffline.read(LioRoadbook(savedPlan: b), store: other) == .preview)
    }
}

extension LioServerTripPlaceReadTests {
    @Test func replacingAnEarlierCopyRequiresTheExactCopyAndTheCurrentAccount() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioRoadbookStore(directory: directory)
        let plan = LioTripCanvasTests.plan()
        let old = LioRoadbook(savedPlan: plan, createdAt: Date(timeIntervalSince1970: 100))
        let current = LioRoadbook(savedPlan: LioPlanSummary(tripID: plan.tripID, tripVersion: plan.tripVersion,
                                                           title: plan.title, startDate: plan.startDate,
                                                           undated: plan.undated, days: plan.days))
        try store.save(old)
        guard case .confirm(let copy) = try current.keepOffline(in: store) else {
            Issue.record("Replacing a different route needs confirmation")
            return
        }
        #expect(copy.route == old.route && copy.route != current.route)
        #expect(try #require(store.load().first).route == old.route)
        let retired = LioRoadbookStore(directory: directory, isCurrent: { false })
        #expect(throws: LioRoadbookStore.Failure.notCurrent) { try current.keepOffline(in: retired, replacing: copy) }
        let detail = try #require(try LioRoadbookWire.read(Data(LioRoadbookDetailTests.reply.utf8),
            asked: LioRoadbookDetailTests.places.map(\.id))["d1s2"]?.detail)
        let enriched = old.with(details: ["a": detail])
        try store.save(enriched)
        guard case .changed = try old.keepOffline(in: store) else {
            Issue.record("A stale save cannot strip details from the same route")
            return
        }
        guard case .changed = try current.keepOffline(in: store, replacing: copy) else {
            Issue.record("Confirmation cannot overwrite a later edit")
            return
        }
        let matching = LioRoadbook.library(kept: store.load(), candidates: [old], language: .english)
        #expect(matching.first?.details["a"] == detail)
        let offered = LioRoadbook.library(kept: store.load(), candidates: [current], language: .chinese)
        #expect(offered.first?.details.isEmpty == true)
        try store.remove(old.id)
        guard case .changed = try current.keepOffline(in: store, replacing: enriched) else {
            Issue.record("A removed copy must not be recreated")
            return
        }
        #expect(store.load().isEmpty)
        try store.save(enriched)
        guard case .saved = try current.keepOffline(in: store, replacing: enriched) else {
            Issue.record("Confirmed replacement failed")
            return
        }
        #expect(store.load().first?.route == current.route)
    }

    @Test func sameVersionRefreshAndReopenRetainTheTravellersUndo() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioTripCanvasStore(directory: directory, isCurrent: { true })
        let original = LioTripCanvasTests.plan(version: 1)
        let checked = LioTripCanvasTests.plan(version: 2)
        let summary = LioPlanSummary(tripID: checked.tripID, tripVersion: 2, title: checked.title,
                                     startDate: checked.startDate, undated: checked.undated, days: checked.days)
        let model = LioTripCanvasModel(plan: original, store: store)
        model.remove("a")
        let mine = model.canvas
        model.receive(checked)
        model.takeNewer()
        #expect(model.canUndo && model.canvas.point("a")?.coordinate != nil)
        model.receive(summary)
        #expect(model.canUndo && model.canvas.point("a")?.coordinate == nil)
        let reopened = LioTripCanvasModel(plan: summary, store: store)
        #expect(reopened.canUndo && reopened.canvas.point("a")?.coordinate == nil)
        #expect(try store.entry(for: checked.tripID).undo == mine)
        reopened.undo()
        #expect(reopened.canvas == mine && reopened.newerPlan == summary)
        #expect(try store.load() == [mine])
    }
}

extension LioServerTripPlaceReadTests {
    private func nullDetail() throws -> StructuredTripRecord? {
        let trace = "00000000-0000-4000-8000-000000000001"
        let response = Data("""
        {"version":"TRIP-structured-read.1","request_id":"\(trace)","trip":null}
        """.utf8)
        return try StructuredTripReadV1.detail(response, requestID: trace)
    }

    private func missingDetail(_ entry: StructuredTripRecord, reads: LioServerTripPlansTests.Reads) throws -> LioTripLibrary {
        try listed(entry, detail: nullDetail(), reads: reads)
    }

    @Test func confirmedAbsenceRetiresOldLocationsUntilTheDetailReturns() async throws {
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let reads = LioServerTripPlansTests.Reads()
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        let c = try record(version: 2, address: "第三条路", longitude: "116.7")
        await model.refresh(library: try listed(a, detail: a, reads: reads), localIDs: [], owner: owner)
        let first = try #require(model.plans.first)
        let copy = LioRoadbook(savedPlan: first, createdAt: Date(timeIntervalSince1970: 1_700_000_000))
        let screen = LioTripCanvasModel(plan: first, store: nil)
        let sources = [try listed(b, detail: b, reads: reads), try missingDetail(c, reads: reads), try listed(c, detail: c, reads: reads)]
        for (index, source) in sources.enumerated() {
            await model.refresh(library: source, localIDs: [], revision: index + 1, owner: owner)
            screen.receive(model.plans.first)
            let expected: [Double?] = [116.5, nil, 116.7]
            #expect(model.plans.count == (index == 1 ? 0 : 1))
            let candidates = model.plans.map { LioRoadbook(savedPlan: $0) }
            let missing = model.missingDetails(for: owner)
            let books = LioRoadbook.library(kept: [copy], candidates: candidates, language: .chinese, missingDetails: missing)
            let book = books.first { $0.id == copy.id }
            #expect(copy.isWithdrawn(missing) == (index == 1))
            #expect((book == nil) == (index == 1))
            let places = LioTripMapPlaces.from(canvas: screen.mapCanvas)
            let destinations = (book?.itinerary.days ?? []).flatMap(\.stops).compactMap {
                LioPlaceActions(stop: $0, available: { $0 == .taxi }).taxi.flatMap(LioTaxiPlace.init(route:))
            }
            #expect(destinations.first?.coordinate.longitude == expected[index])
            #expect(places.last?.longitude == expected[index])
            if index == 1 {
                #expect(destinations.isEmpty)
                #expect(places.allSatisfy { $0.address == nil && $0.coordinate == nil })
            }
        }
    }

    @Test func savedTimeBelongsOnlyToTheMatchingOfflineRoute() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let account = LioOfflineAccount(messageDirectory: directory, accountID: "fixture", isCurrent: { true })
        let store = LioRoadbookStore(directory: LioAccountFolders.roadbooks(inMessageDirectory: directory))
        let saved = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: directory), isCurrent: { true })
        let model = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        await model.refresh(library: try library(record()), localIDs: [], owner: owner)
        let first = try #require(model.plans.first)
        let stamp = Date(timeIntervalSince1970: 1_700_000_000)
        try store.save(LioRoadbook(savedPlan: first, createdAt: stamp))
        await model.refresh(library: try library(record(address: "另一条路", longitude: "116.5")), localIDs: [], revision: 1, owner: owner)
        let changed = try #require(model.plans.first)
        try saved.save(changed)
        let trips = account.offlineTrips(language: .chinese)
        let plan = try #require(trips.books.first)
        #expect(plan.itinerary == changed.itinerary)
        #expect(LioRoadbookOffline.read(plan, store: store) == .different)
        #expect(trips.keptIDs.isEmpty)
        #expect(trips.source(plan, .chinese) == "本机已保存行程")
        #expect(trips.source(plan, .english) == "Saved trip on this phone")
        try saved.remove(changed.tripID)
        let archived = account.offlineTrips(language: .english)
        let book = try #require(archived.books.first)
        #expect(book.createdAt == stamp && archived.source(book, .english).contains("2023"))
        #expect(archived.source(LioRoadbook(savedPlan: first), .chinese).contains("2023"))
        #expect(archived.source(plan, .chinese) == "本机已保存行程")
    }
}

extension LioServerTripPlaceReadTests {
    @Test func anOutageIsNotAWithdrawalAndCannotUndoOne() async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let owner = UUID(), other = UUID()
        let reads = LioServerTripPlansTests.Reads()
        let a = try record(id: "trip-a.v1", version: 2)
        let b = try record(id: a.tripID, version: 2, address: "另一条路", longitude: "116.5")
        let stale = try record(id: a.tripID, version: 1)
        let offline = LioTripLibrary(list: { throw URLError(.notConnectedToInternet) }, detail: { _ in
            Issue.record("No detail read after a failed listing")
            return nil
        })
        await server.refresh(library: try listed(a, detail: a, reads: reads), localIDs: [], owner: owner)
        let plan = try #require(server.plans.first)
        let copy = LioRoadbook(savedPlan: plan)
        let unrelated = LioRoadbook(savedPlan: LioTripCanvasTests.plan(id: "trip-a"))
        let screen = LioTripCanvasModel(plan: plan, store: nil)
        screen.addWish("公园")
        screen.edit("same-name", name: "保留我的调整")
        let edited = screen.canvas
        await server.refresh(library: offline, localIDs: [], revision: 1, owner: owner)
        #expect(server.plans == [plan] && server.missingDetails(for: owner).isEmpty)
        screen.receive(server.plans.first)
        #expect(screen.mapCanvas.point("source-item-2")?.coordinate?.longitude == 116.1)
        let offlineBooks = LioRoadbook.library(kept: [copy], candidates: [], language: .english)
        #expect(offlineBooks.first?.route == copy.route)

        let missing = try missingDetail(b, reads: reads)
        let rollback = try listed(stale, detail: stale, reads: reads)
        let mismatch = try listed(b, detail: a, reads: reads)
        for (index, source) in [missing, offline, rollback, mismatch].enumerated() {
            await server.refresh(library: source, localIDs: [], revision: index + 2, owner: owner)
            let withdrawn = server.missingDetails(for: owner)
            #expect(server.plans.isEmpty && withdrawn == [a.tripID])
            #expect(server.missingDetails(for: other).isEmpty)
            let books = LioRoadbook.library(kept: [copy, unrelated], candidates: [copy], language: .english,
                                           missingDetails: withdrawn)
            #expect(!books.contains { $0.id == copy.id })
            #expect(books.contains { $0.id == unrelated.id })
            #expect(copy.isWithdrawn(withdrawn) && !unrelated.isWithdrawn(withdrawn))
            screen.receive(plan, missingDetails: withdrawn)
            #expect(screen.canvas == edited && screen.canUndo && screen.sourceUnavailable)
            #expect(screen.mapCanvas.point("source-item-2")?.coordinate == nil)
        }
        screen.undo()
        #expect(screen.canvas.wishlist.first?.nameZH == "公园")
        #expect(screen.canvas.point("same-name")?.nameZH == "合成公园")
        #expect(screen.mapCanvas.point("source-item-2")?.address == nil)
        await server.refresh(library: try listed(b, detail: b, reads: reads), localIDs: [], revision: 6, owner: owner)
        #expect(server.missingDetails(for: owner).isEmpty)
        screen.receive(server.plans.first)
        #expect(!screen.sourceUnavailable && screen.canvas.wishlist.first?.nameZH == "公园")
        #expect(screen.mapCanvas.point("source-item-2")?.address == nil, "the edited copy still contains the old point")
        await server.refresh(library: try missingDetail(a, reads: reads), localIDs: [], revision: 7, owner: owner)
        #expect(server.missingDetails(for: owner) == [a.tripID])
        await server.refresh(library: offline, localIDs: [], owner: other)
        #expect(server.missingDetails(for: owner).isEmpty && server.missingDetails(for: other).isEmpty)
        await server.refresh(library: try listed(a, detail: a, reads: reads), localIDs: [], revision: 1, owner: other)
        #expect(server.plans == [plan])
    }
}

extension LioServerTripPlaceReadTests {
    private func listingPage(_ listing: [StructuredTripRecord]) throws -> StructuredTripPage {
        let trace = "00000000-0000-4000-8000-000000000001"
        let body = try JSONSerialization.data(withJSONObject: ["version": "TRIP-structured-read.1", "request_id": trace,
                                                               "trips": listing.map(listingRow), "next_after": NSNull()] as JSON)
        return try StructuredTripReadV1.page(body, requestID: trace)
    }

    /// A real decoded list and null detail, with one response held until the test releases it.
    /// The transport intentionally ignores cancellation so the caller must reject a late response.
    private func pausedRefresh(_ model: LioServerTripPlans, owner: UUID, now: ContinuousClock.Instant,
                               listing: [StructuredTripRecord], missing: String? = nil, pauseAt: String,
                               revision: Int = 0) async throws -> (Task<Void, Never>, CheckedContinuation<Void, Never>) {
        let page = try listingPage(listing)
        let absent = try nullDetail()
        let (started, signal) = AsyncStream<CheckedContinuation<Void, Never>>.makeStream()
        let library = LioTripLibrary(list: { page.trips }, detail: { id in
            if id == pauseAt {
                await withCheckedContinuation { signal.yield($0) }
            }
            return id == missing ? absent : listing.first { $0.tripID == id }
        })
        let task = Task {
            defer { signal.finish() }
            await model.refresh(library: library, localIDs: [], revision: revision, owner: owner, now: now)
        }
        var events = started.makeAsyncIterator()
        let resume = try #require(await events.next())
        return (task, resume)
    }

    @Test(arguments: [false, true])
    func cancellationAfterNullWithdrawsOnlyThatTrip(positiveFirst: Bool) async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let reads = LioServerTripPlansTests.Reads()
        let start = ContinuousClock.now
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        let c = try record(version: 2, address: "第三条路", longitude: "116.7")
        let x = try record(id: "trip-x")
        let earlier = try record(id: "trip-0")
        let offline = LioTripLibrary(list: { throw URLError(.notConnectedToInternet) }, detail: { _ in
            Issue.record("An offline listing cannot supply a detail")
            return nil
        })
        await server.refresh(library: try listed(a, detail: a, reads: reads), localIDs: [], owner: owner, now: start)
        let first = try #require(server.plans.first)
        let copy = LioRoadbook(savedPlan: first)
        let canvas = LioTripCanvasModel(plan: first, store: nil)
        await server.refresh(library: try listed(b, detail: b, reads: reads), localIDs: [], owner: owner,
                             now: start.advanced(by: .seconds(40)))
        let second = try #require(server.plans.first)
        canvas.receive(second)
        let edited = LioTripCanvasModel(plan: second, store: nil)
        edited.addWish("胡同")
        edited.edit("same-name", name: "我的公园")
        let mine = edited.canvas
        await server.refresh(library: offline, localIDs: [], owner: owner, now: start.advanced(by: .seconds(80)))
        #expect(canvas.mapCanvas.point("source-item-2")?.coordinate?.longitude == 116.5)
        #expect(server.plans == [second] && server.missingDetails(for: owner).isEmpty)

        let rows = positiveFirst ? [earlier, c, x] : [c, x]
        let (task, resume) = try await pausedRefresh(server, owner: owner, now: start.advanced(by: .seconds(120)),
                                                     listing: rows, missing: c.tripID, pauseAt: x.tripID)
        // No other result, including a successful one before the null, is published early.
        #expect(server.missingDetails(for: owner) == [c.tripID])
        #expect(server.plans.isEmpty)
        task.cancel()
        resume.resume()
        await task.value
        let rollback = try record(version: 1)
        let attempts = [offline, try listed(rollback, detail: rollback, reads: reads), try listed(c, detail: b, reads: reads)]
        for (index, source) in attempts.enumerated() {
            await server.refresh(library: source, localIDs: [], owner: owner, now: start.advanced(by: .seconds(160 + index * 40)))
            let missing = server.missingDetails(for: owner)
            #expect(missing == [a.tripID] && server.plans.isEmpty)
            let candidates = server.plans.map { LioRoadbook(savedPlan: $0) }
            let books = LioRoadbook.library(kept: [copy], candidates: candidates, language: .chinese, missingDetails: missing)
            #expect(copy.isWithdrawn(missing) && !books.contains { $0.id == copy.id })
            #expect(LioTaxiTripPlaces.confirmed(in: server.plans).isEmpty)
            canvas.receive(server.plans.first, missingDetails: missing)
            edited.receive(server.plans.first, missingDetails: missing)
            #expect(edited.canvas == mine && edited.canUndo)
            for view in [canvas, edited] {
                #expect(LioTripMapPlaces.from(canvas: view.mapCanvas).allSatisfy { $0.address == nil && $0.coordinate == nil })
            }
        }
        edited.undo()
        #expect(edited.canvas.wishlist.first?.nameZH == "胡同" && edited.canvas.point("same-name")?.nameZH == "合成公园")
        #expect(edited.mapCanvas.point("source-item-2")?.coordinate == nil)
        await server.refresh(library: try listed(c, detail: c, reads: reads), localIDs: [], owner: owner,
                             now: start.advanced(by: .seconds(280)))
        let recovered = try #require(server.plans.first)
        #expect(server.missingDetails(for: owner).isEmpty)
        canvas.receive(recovered)
        #expect(canvas.mapCanvas.point("source-item-2")?.coordinate?.longitude == 116.7)
        let books = LioRoadbook.library(kept: [copy], candidates: [LioRoadbook(savedPlan: recovered)], language: .chinese)
        let stop = try #require(books.first { $0.id == copy.id }?.itinerary.days.first?.stops.last)
        let route = try #require(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi)
        #expect(LioTaxiPlace(route: route)?.coordinate.longitude == 116.7)
    }

    @Test func cancellationLeavesUnrelatedTripsAndDoesNotPublishAPartialRecovery() async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let start = ContinuousClock.now
        let a = try record(version: 2)
        let c = try record(version: 2, address: "第三条路", longitude: "116.7")
        let x = try record(id: "trip-x")
        let z = try record(id: "trip-z", address: "独立地点", longitude: "116.8")
        let page = try listingPage([a, z])
        let initial = LioTripLibrary(list: { page.trips }, detail: { $0 == a.tripID ? a : z })
        await server.refresh(library: initial, localIDs: [], owner: owner, now: start)
        let other = try #require(server.plans.first { $0.tripID == z.tripID })
        #expect(server.plans.count == 2)

        // First withdraw A. Next, a matching C detail is staged but that visit never completes.
        for revision in 1...2 {
            let (task, resume) = try await pausedRefresh(server, owner: owner, now: start, listing: [c, x],
                                                         missing: revision == 1 ? c.tripID : nil, pauseAt: x.tripID,
                                                         revision: revision)
            #expect(server.plans == [other] && server.missingDetails(for: owner) == [a.tripID])
            task.cancel()
            resume.resume()
            await task.value
            #expect(server.plans == [other] && server.missingDetails(for: owner) == [a.tripID])
        }
        // A new complete visit with the original key must bypass the pre-withdrawal throttle.
        let reads = LioServerTripPlansTests.Reads()
        await server.refresh(library: try listed(c, detail: c, reads: reads), localIDs: [], owner: owner, now: start)
        #expect(server.missingDetails(for: owner).isEmpty && reads.details == [a.tripID])
        #expect(LioTaxiTripPlaces.confirmed(in: server.plans).first?.coordinate.longitude == 116.7)
    }

    enum Interruption: CaseIterable, Sendable { case cancel, supersede, changeAccount, cachedVisit }

    @Test(arguments: Interruption.allCases)
    func aNullArrivingAfterInterruptionCannotWithdrawTheCurrentTrip(_ interruption: Interruption) async throws {
        let server = LioServerTripPlans(placesEnabled: true)
        let owner = UUID()
        let reads = LioServerTripPlansTests.Reads()
        let start = ContinuousClock.now
        let a = try record(version: 2)
        let b = try record(version: 2, address: "另一条路", longitude: "116.5")
        let c = try record(version: 2, address: "第三条路", longitude: "116.7")
        let original = try listed(a, detail: a, reads: reads)
        await server.refresh(library: original, localIDs: [], owner: owner, now: start)
        let (task, resume) = try await pausedRefresh(server, owner: owner, now: start.advanced(by: .seconds(1)),
                                                     listing: [c], missing: c.tripID, pauseAt: c.tripID, revision: 1)
        let current = interruption == .changeAccount ? UUID() : owner
        switch interruption {
        case .cancel: task.cancel()
        case .cachedVisit:
            await server.refresh(library: original, localIDs: [], owner: owner, now: start.advanced(by: .seconds(2)))
        case .supersede, .changeAccount:
            await server.refresh(library: try listed(b, detail: b, reads: reads), localIDs: [], revision: 2,
                                 owner: current, now: start.advanced(by: .seconds(2)))
        }
        resume.resume()
        await task.value
        #expect(server.missingDetails(for: owner).isEmpty && server.missingDetails(for: current).isEmpty)
        let expected = interruption == .supersede || interruption == .changeAccount ? 116.5 : 116.1
        #expect(LioTaxiTripPlaces.confirmed(in: server.plans).first?.coordinate.longitude == expected)
    }
}
