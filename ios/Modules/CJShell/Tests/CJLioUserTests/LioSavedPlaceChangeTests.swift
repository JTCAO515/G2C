import Foundation
import Testing
import Observation
@testable import CJLioUser

/// #2136 B / #1723. A local template has one saved itinerary even when the canvas already exists.
@MainActor struct LioSavedPlaceChangeTests {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let book = LioRoadbookTemplates.beijing(.chinese)

    @Test func aTypedNameEvenTheOriginalNameIsNotAConfirmedPlace() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let plan = try #require(model.saveTemplate(book))
        let canvas = LioTripCanvasStore(directory: directory, isCurrent: { true })
        let lookup = LioTripCanvasTemplateTests.FakeLookup([
            "天安门广场": .init(id: "old", city: "beijing", coordinate: .init(latitude: 39, longitude: 116))
        ])
        var previous = try canvas.useTemplate(book, lookup: lookup)
        #expect(previous.point("bj-001")?.placeID == "old")
        let edited = previous.edit("bj-002", time: .some("11:23"))
        let added = previous.addWish(id: "mine", name: "天安门广场")
        #expect(edited && added)
        try canvas.save(previous)
        let source = LioJourneySource()
        func places() -> [LioTaxiPlace] {
            LioTaxiTripPlaces.forTools(saved: model, store: store, source: source, client: nil,
                                       session: nil, isCurrent: { true })
        }
        let old = places()
        let chosen = try #require(old.first)
        let manual = chosen.independent
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name(" 天安门广场 ")))
        #expect(model.plans == [plan] && places() == old)
        let updated = try model.confirmPlaceChange(change, in: plan)
        #expect(model.plans == [updated] && updated != plan)
        #expect(LioSavedPlansModel(store: store).plans == [updated])
        let today = LioTripChecklist(.init(now: Date(), plans: model.plans))
        #expect(today.plan == updated)
        let route = LioRoadbook(savedPlan: updated)
        let first = try #require(route.itinerary.days.first?.stops.first)
        #expect(first.place.nameZH == "天安门广场" && first.place.nameEN == "天安门广场")
        #expect(first.kind == .unspecified && first.text.isEmpty && first.note == nil && first.tip == nil)
        #expect(first.place.mapPoint == nil && first.place.driverAddress == nil && !first.place.matched)
        #expect(first.unconfirmedNote(.chinese, placesRead: true) != nil)
        let actions = LioPlaceActions(stop: first, available: { _ in true })
        #expect(actions.taxi == nil && actions.navigation?.point == nil)
        #expect(actions.driver?.noteZH == "地址未确认" && actions.driver?.detailsZH.isEmpty == true)
        #expect(places() == Array(old.dropFirst()))
        let expired = LioTaxiEndpoints(pickup: nil, destination: chosen, candidates: old)
        #expect(expired.expired && expired.driver(chosen) == nil)
        #expect(!LioTaxiEndpoints(pickup: nil, destination: manual, candidates: places()).expired)
        for existing in [canvas, nil] {
            let map = LioTripCanvasModel(plan: updated, store: existing, lookup: lookup).mapCanvas
            let point = try #require(map.point("bj-001"))
            #expect(point.coordinate == nil && point.address == nil && point.placeID == nil)
            if existing != nil {
                #expect(map.point("bj-002")?.time == "11:23" && map.wishlist == previous.wishlist)
            }
        }
        #expect(try canvas.canvas(for: plan.tripID) == previous)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(change, in: updated) }
        #expect(try model.undoPlaceChange(change, in: updated) == plan)
        #expect(places() == old)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(change, in: plan) }
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: updated) }
    }
}

extension LioSavedPlaceChangeTests {
    private func expectationForPublication(_ model: LioSavedPlansModel) -> () -> Bool {
        let observed = LioJourneyStoreTests.Box(false)
        _ = withObservationTracking { model.plans } onChange: {
            MainActor.assumeIsolated { observed.value = true }
        }
        return { observed.value }
    }

    @Test func onlyExplicitCheckedSelectionReplacesTheTwoLegsAndPublishesToTheSameModel() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let source = book.itinerary
        let first = source.days[0]
        let legs = zip(first.stops, first.stops.dropFirst()).map { a, b in
            LioRichItinerary.Leg(fromID: a.id, toID: b.id, estimate: .init(mode: .walking, seconds: 60, metres: 80))
        }
        var days = source.days
        days[0] = .init(number: first.number, date: first.date, theme: first.theme, area: first.area,
                        stops: first.stops, legs: legs)
        let plan = LioPlanSummary(tripID: LioPlanSummary(template: book).tripID, tripVersion: 0, source: .template,
                                  startDate: nil, itinerary: .init(title: source.title, undated: true, days: days,
                                                                  lodgingArea: source.lodgingArea, hotels: source.hotels))
        try store.save(plan)
        let other = LioPlanSummaryTests.plan(version: 2, id: "other")
        try store.save(other)
        let model = LioSavedPlansModel(store: store)
        let previous = LioTripCanvas(plan: plan)
        let selected = try #require(LioRoadbookTemplates.shanghai(.english).itinerary.days.first?.stops.first)
        let draft = try #require(model.preparePlaceChange(in: plan, stopID: "bj-002", to: .templateStop(selected.id)))
        #expect(draft.before == first.stops[1] && draft.after.place == selected.place)
        let published = expectationForPublication(model)
        let result = try model.confirmPlaceChange(draft, in: plan)
        #expect(published())
        #expect(model.plans == [other, result])
        #expect(try store.load() == model.plans)
        #expect(model.saveTemplate(book) == result)
        let day = result.itinerary.days[0]
        #expect(day.stops[1] == draft.after && day.stops[1].time == draft.before.time)
        #expect(day.stops[1].kind == selected.kind && day.stops[1].id == "bj-002")
        #expect(day.stops[1].text.isEmpty && day.stops[1].note == nil && day.stops[1].tip == nil)
        #expect(day.legs == Array(legs.dropFirst(2)) && day.legs.count == 1)
        #expect(day.stops[0] == first.stops[0] && day.stops.dropFirst(2) == first.stops.dropFirst(2))
        #expect(result.itinerary.days.dropFirst() == source.days.dropFirst())
        let read = try #require(model.plans.last)
        let route = LioRoadbook(savedPlan: read)
        let driver = LioPlaceActions(stop: route.itinerary.days[0].stops[1], available: { $0 == .taxi })
        let destination = try #require(driver.taxi.flatMap(LioTaxiPlace.init(route:)))
        #expect(LioTaxiTripPlaces.confirmed(in: model.plans).contains(destination))
        #expect(destination.addressZH == selected.place.address)
        let new = LioTripCanvas.resolved(stored: previous, plan: read)
        let point = try #require(new.point("bj-002"))
        #expect(point.placeID == nil && point.nameZH == selected.place.nameZH && point.nameEN == selected.place.nameEN)
        #expect(point.coordinate?.latitude == selected.place.point?.latitude && point.address == selected.place.address)
        #expect(new.legs == Array(previous.legs.dropFirst(2)))
        let colliding = LioTripCanvasTemplateTests.FakeLookup([
            selected.place.nameZH: .init(id: "wrong", city: "beijing", coordinate: .init(latitude: 39, longitude: 116))
        ])
        let fresh = LioTripCanvasModel(plan: read, store: nil, lookup: colliding)
        #expect(fresh.mapCanvas.point("bj-002") == point)
        let map = try #require(LioTripMapPlaces.from(canvas: fresh.mapCanvas).first { $0.id == "bj-002" })
        #expect(map.address == destination.addressZH && map.longitude == destination.coordinate.longitude)
        let undone = expectationForPublication(model)
        #expect(try model.undoPlaceChange(draft, in: read) == plan)
        #expect(undone())
        let restored = LioTripCanvas.resolved(stored: new, plan: plan)
        #expect(restored.point("bj-002") == previous.point("bj-002"))
        for leg in previous.legs { #expect(restored.leg(from: leg.fromID, to: leg.toID) == leg) }
        #expect(try store.load() == [other, plan])
    }

    @Test func cancellationDuplicateCallbacksSessionAndChangedPlanAreNotWrites() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let active = LioJourneyStoreTests.Box(true)
        let store = LioSavedPlans(directory: directory, isCurrent: { active.value })
        let plan = try store.saveTemplate(book)
        let model = LioSavedPlansModel(store: store)
        let next = LioSavedPlansModel(store: store)
        func review() throws -> LioSavedPlansModel.PlaceChange {
            try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("另一站")))
        }
        let cancelled = try review()
        model.cancelPlaceChange(cancelled)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(cancelled, in: plan) }
        let stale = try review()
        let current = try review()
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(stale, in: plan) }
        #expect(throws: (any Error).self) { try next.confirmPlaceChange(current, in: plan) }
        let different = LioPlanSummary(template: LioRoadbookTemplates.shanghai(.chinese))
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(current, in: different) }
        let retiring = try review()
        active.value = false
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(retiring, in: plan) }
        #expect(model.plans.isEmpty)
        active.value = true
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(retiring, in: plan) }
        #expect(try store.load() == [plan])
        let delayed = try review()
        let other = try #require(next.preparePlaceChange(in: plan, stopID: "bj-002", to: .name("先保存")))
        let newer = try next.confirmPlaceChange(other, in: plan)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(delayed, in: plan) }
        #expect(model.plans == [newer])
        let latest = try #require(model.preparePlaceChange(in: newer, stopID: "bj-002", to: .name("再换")))
        let final = try model.confirmPlaceChange(latest, in: newer)
        #expect(throws: (any Error).self) { try next.undoPlaceChange(other, in: newer) }
        #expect(try store.load() == [final])
    }

    @Test func noAuthorityFromChatVersionOrNameAndNoLossOfUnreadableData() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let plan = try store.saveTemplate(book)
        let chat = LioPlanSummaryTests.plan(version: 1)
        try store.save(chat)
        let model = LioSavedPlansModel(store: store)
        #expect(model.preparePlaceChange(in: chat, stopID: "a", to: .name("乙")) == nil)
        #expect(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .templateStop("故宫博物院")) == nil)
        #expect(model.preparePlaceChange(in: plan, stopID: "absent", to: .name("乙")) == nil)
        for invalid in [" ", "甲\n乙", String(repeating: "甲", count: 121)] {
            #expect(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name(invalid)) == nil)
        }
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("甲")))
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        var object = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        var records = try #require(object["records"] as? [Any])
        records.append(["broken": true])
        object["records"] = records
        let damaged = try JSONSerialization.data(withJSONObject: object)
        try damaged.write(to: file)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(change, in: plan) }
        #expect(try Data(contentsOf: file) == damaged)
        #expect(model.plans == [chat, plan])
        let late = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("乙")))
        let v1 = LioPlanSummary(tripID: plan.tripID, tripVersion: 1, source: .template,
                                startDate: nil, itinerary: plan.itinerary)
        try store.save(v1)
        #expect(throws: (any Error).self) { try model.confirmPlaceChange(late, in: plan) }
        #expect(model.preparePlaceChange(in: v1, stopID: "bj-001", to: .name("乙")) == nil)
        #expect(try store.load() == [v1, chat])
    }

    @Test func lossOfSessionAfterAtomicWriteCannotReportSuccessOrReplay() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let plan = try store.saveTemplate(book)
        let url = directory.appendingPathComponent(LioSavedPlans.fileName)
        let original = try Data(contentsOf: url)
        let active = LioSavedPlans(directory: directory, isCurrent: { (try? Data(contentsOf: url)) == original })
        let model = LioSavedPlansModel(store: active)
        let draft = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("新地点")))
        do {
            _ = try model.confirmPlaceChange(draft, in: plan)
            Issue.record("A lost session cannot confirm readback")
        } catch LioSavedPlansModel.PlaceChangeError.readBackRequired {}
        #expect(model.plans.isEmpty)
        let fresh = LioSavedPlansModel(store: store)
        #expect(fresh.plans.first?.itinerary.days[0].stops[0] == draft.after)
        #expect(throws: (any Error).self) { try fresh.confirmPlaceChange(draft, in: plan) }
    }
}

extension LioSavedPlaceChangeTests {
    @Test func delayedUseAsTripReadsTheConfirmedPlaceAndLeavesUndoIntact() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let delayed = LioSavedPlansModel(store: store)
        let writer = LioSavedPlansModel(store: store)
        let plan = try #require(writer.saveTemplate(book))
        let stale = LioSavedPlansModel(store: store)
        let change = try #require(writer.preparePlaceChange(in: plan, stopID: "bj-001", to: .templateStop("sh-001")))
        let revised = try writer.confirmPlaceChange(change, in: plan)
        let other = LioPlanSummaryTests.plan(version: 2, id: "other")
        writer.save(other)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let before = try Data(contentsOf: file)
        #expect(try store.load() == [other, revised])
        #expect(revised.itinerary.days[0].stops[0].place.nameZH == "豫园")
        #expect(revised.itinerary.days[0].stops[1] == plan.itinerary.days[0].stops[1])
        for model in [delayed, stale] {
            let result = model.saveTemplate(book)
            #expect(result == revised)
            #expect(model.plans == writer.plans)
            #expect(try Data(contentsOf: file) == before)
            #expect(LioSavedPlansModel(store: store).plans == [other, revised])
        }
        let inEnglish = try store.saveTemplate(LioRoadbookTemplates.beijing(.english))
        #expect(inEnglish == revised)
        #expect(try Data(contentsOf: file) == before)
        #expect(try writer.undoPlaceChange(change, in: revised) == plan)
        #expect(delayed.saveTemplate(book) == plan)
        #expect(try store.load() == [other, plan])
    }

    @Test func useAsTripRecoversTheCommittedPlaceAfterReadBackWasUnavailable() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let disk = LioSavedPlans(directory: directory, isCurrent: { true })
        let plan = try disk.saveTemplate(book)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let original = try Data(contentsOf: file)
        let recovered = LioJourneyStoreTests.Box(false)
        let store = LioSavedPlans(directory: directory, isCurrent: {
            recovered.value || (try? Data(contentsOf: file)) == original
        })
        let model = LioSavedPlansModel(store: store)
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("新地点")))
        do {
            _ = try model.confirmPlaceChange(change, in: plan)
            Issue.record("The write cannot be reported as read back")
        } catch LioSavedPlansModel.PlaceChangeError.readBackRequired {}
        #expect(model.saveTemplate(book) == nil)
        recovered.value = true
        let revised = try #require(try disk.load().first)
        #expect(revised.itinerary.days[0].stops[0] == change.after)
        let before = try Data(contentsOf: file)
        let result = model.saveTemplate(book)
        #expect(result == revised)
        #expect(model.plans == [revised])
        #expect(try Data(contentsOf: file) == before)
        #expect(LioSavedPlansModel(store: disk).plans == [revised])
    }
}

extension LioSavedPlaceChangeTests {
    @Test func useAsTripDoesNotRecreateACachedTripAfterCleanupOrWriteAnotherSession() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let active = LioJourneyStoreTests.Box(true)
        let store = LioSavedPlans(directory: directory, isCurrent: { active.value })
        let plan = try store.saveTemplate(book)
        let stale = LioSavedPlansModel(store: store)
        let other = LioSavedPlans(directory: directory.appendingPathComponent("other"), isCurrent: { true })
        let otherPlan = try other.saveTemplate(LioRoadbookTemplates.shanghai(.chinese))
        try store.remove(plan.tripID)
        #expect(stale.saveTemplate(book) == nil)
        #expect(stale.plans.isEmpty)
        #expect(try store.load().isEmpty)
        active.value = false
        #expect(stale.saveTemplate(book) == nil)
        #expect(try other.load() == [otherPlan])
        let reopened = LioSavedPlans(directory: directory, isCurrent: { true })
        #expect(try reopened.load().isEmpty)
    }

    @Test func useAsTripRejectsSourceConflictAndPartlyUnreadableArchive() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let template = LioPlanSummary(template: book)
        let collision = LioPlanSummary(tripID: template.tripID, tripVersion: 0, source: .chat,
                                        startDate: nil, itinerary: template.itinerary)
        try store.save(collision)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let before = try Data(contentsOf: file)
        #expect(model.saveTemplate(book) == nil)
        #expect(try Data(contentsOf: file) == before)
        #expect(try store.load() == [collision])
        #expect(!model.isSavedTemplate(book))
        var object = try #require(JSONSerialization.jsonObject(with: before) as? [String: Any])
        object["records"] = [["tripID": template.tripID, "version": 0]]
        let damaged = try JSONSerialization.data(withJSONObject: object)
        try damaged.write(to: file)
        let delayed = LioSavedPlansModel(store: store)
        #expect(delayed.saveTemplate(book) == nil)
        #expect(try Data(contentsOf: file) == damaged)
    }
}

extension LioSavedPlaceChangeTests {
    @Test func aFailedReadBeforeUndoCanBeRetriedOnlyAgainstTheSameSavedTrip() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let plan = try #require(model.saveTemplate(book))
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .templateStop("sh-001")))
        let revised = try model.confirmPlaceChange(change, in: plan)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let committed = try Data(contentsOf: file)
        let damaged = Data("{".utf8)
        try damaged.write(to: file)
        #expect(throws: DecodingError.self) { try model.undoPlaceChange(change, in: revised) }
        #expect(try Data(contentsOf: file) == damaged)
        #expect(model.plans == [revised])
        try committed.write(to: file)
        let result = try model.undoPlaceChange(change, in: revised)
        #expect(result == plan && model.plans == [plan])
        #expect(try store.load() == [plan])
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: revised) }
    }
}

extension LioSavedPlaceChangeTests {
    enum Interruption: CaseIterable { case session, selectedPlan, content, version, archiveVersion, deleted }

    @Test(arguments: Interruption.allCases)
    func rejectedUndoCannotBecomeValidWhenTheSameBytesReturn(_ interruption: Interruption) throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let active = LioJourneyStoreTests.Box(true)
        let store = LioSavedPlans(directory: directory, isCurrent: { active.value })
        let model = LioSavedPlansModel(store: store)
        let plan = try #require(model.saveTemplate(book))
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("新地点")))
        let revised = try model.confirmPlaceChange(change, in: plan)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let committed = try Data(contentsOf: file)
        try Data("{".utf8).write(to: file)
        #expect(throws: DecodingError.self) { try model.undoPlaceChange(change, in: revised) }
        try committed.write(to: file)
        var selected = revised
        switch interruption {
        case .session: active.value = false
        case .selectedPlan: selected = LioPlanSummary(template: LioRoadbookTemplates.shanghai(.english))
        case .content: try store.save(plan)
        case .version:
            try store.save(LioPlanSummary(tripID: plan.tripID, tripVersion: 1, source: .template,
                                          startDate: nil, itinerary: revised.itinerary))
        case .archiveVersion: try Data(#"{"version":3,"records":[]}"#.utf8).write(to: file)
        case .deleted: try store.remove(plan.tripID)
        }
        let before = try Data(contentsOf: file)
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: selected) }
        #expect(try Data(contentsOf: file) == before)
        active.value = true
        try committed.write(to: file)
        #expect(model.saveTemplate(book) == revised)
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: revised) }
        #expect(try Data(contentsOf: file) == committed)
    }

    @Test func undoWithLostReadbackIsReconciledWithoutReplayingTheWrite() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let required = LioJourneyStoreTests.Box<Data?>(nil)
        let store = LioSavedPlans(directory: directory, isCurrent: {
            guard let data = required.value else { return true }
            return (try? Data(contentsOf: file)) == data
        })
        let model = LioSavedPlansModel(store: store)
        let plan = try #require(model.saveTemplate(book))
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-002", to: .name("另一站")))
        let revised = try model.confirmPlaceChange(change, in: plan)
        let committed = try Data(contentsOf: file)
        required.value = committed
        do {
            _ = try model.undoPlaceChange(change, in: revised)
            Issue.record("Readback was unavailable")
        } catch LioSavedPlansModel.PlaceChangeError.readBackRequired {}
        required.value = nil
        let after = try Data(contentsOf: file)
        #expect(model.saveTemplate(book) == plan)
        #expect(try Data(contentsOf: file) == after)
        try committed.write(to: file)
        #expect(model.saveTemplate(book) == revised)
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: revised) }
        #expect(try Data(contentsOf: file) == committed)
    }
}

extension LioSavedPlaceChangeTests {
    @Test func anAttemptedWriteThatThrowsIsReadBackAndCannotReplay() throws {
        defer {
            try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            try? FileManager.default.removeItem(at: directory)
        }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let plan = try #require(model.saveTemplate(book))
        let change = try #require(model.preparePlaceChange(in: plan, stopID: "bj-001", to: .name("手动地点")))
        let revised = try model.confirmPlaceChange(change, in: plan)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let committed = try Data(contentsOf: file)
        try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: directory.path)
        do {
            _ = try model.undoPlaceChange(change, in: revised)
            Issue.record("The atomic write should have failed")
        } catch LioSavedPlansModel.PlaceChangeError.readBackRequired {}
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
        #expect(model.plans == [revised])
        #expect(throws: (any Error).self) { try model.undoPlaceChange(change, in: revised) }
        #expect(try Data(contentsOf: file) == committed)
    }
}

extension LioSavedPlaceChangeTests {
    @Test(arguments: [false, true], [false, true])
    func ordinarySaveCannotReverseAConfirmedPlaceOrItsUndo(afterUndo: Bool, emptyCache: Bool) throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let writer = LioSavedPlansModel(store: store)
        let delayed = emptyCache ? LioSavedPlansModel(store: store) : writer
        let a = try #require(writer.saveTemplate(book))
        let other = try #require(writer.saveTemplate(LioRoadbookTemplates.shanghai(.english)))
        let change = try #require(writer.preparePlaceChange(in: a, stopID: "bj-002", to: .templateStop("sh-001")))
        let b = try writer.confirmPlaceChange(change, in: a)
        let latest = afterUndo ? try writer.undoPlaceChange(change, in: b) : b
        let stale = afterUndo ? b : a
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let currentBytes = try Data(contentsOf: file)
        #expect(!delayed.isSaved(stale))
        delayed.save(stale)
        #expect(delayed.saveFailed(stale))
        #expect(delayed.plans == [other, latest])
        #expect(try Data(contentsOf: file) == currentBytes)
        let reopened = LioSavedPlansModel(store: store)
        let place = try #require(reopened.plans.first { $0.tripID == a.tripID }?.itinerary.days[0].stops[1].place)
        #expect(place == (afterUndo ? change.before.place : change.after.place))
        #expect(reopened.plans == [other, latest])
        #expect(writer.plans == reopened.plans)
        if !afterUndo {
            #expect(try writer.undoPlaceChange(change, in: latest) == a)
        }
    }
}

extension LioSavedPlaceChangeTests {
    @Test func anOldSheetCannotRecreateAnEditedTemplateOrCopyItToAnotherAccount() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let active = LioJourneyStoreTests.Box(true)
        let store = LioSavedPlans(directory: directory, isCurrent: { active.value })
        let model = LioSavedPlansModel(store: store)
        let a = try #require(model.saveTemplate(book))
        let change = try #require(model.preparePlaceChange(in: a, stopID: "bj-002", to: .name("新地点")))
        let b = try model.confirmPlaceChange(change, in: a)
        let stale = LioSavedPlansModel(store: store)
        model.remove(b)
        stale.save(b)
        #expect(stale.plans.isEmpty && stale.saveFailed(b))
        #expect(try store.load().isEmpty)
        let fresh = try #require(stale.saveTemplate(LioRoadbookTemplates.beijing(.english)))
        #expect(fresh == LioPlanSummary(template: LioRoadbookTemplates.beijing(.english)))
        #expect(!stale.saveFailed(fresh))
        stale.save(b)
        #expect(try store.load() == [fresh])
        active.value = false
        stale.save(a)
        #expect(stale.plans.isEmpty)
        let separate = LioSavedPlans(directory: directory.appendingPathComponent("second"), isCurrent: { true })
        let second = LioSavedPlansModel(store: separate)
        second.save(b)
        #expect(second.plans.isEmpty && second.saveFailed(b))
        #expect(try separate.load().isEmpty)
        active.value = true
        #expect(try store.load() == [fresh])
    }

    @Test func ordinarySaveChecksTheFileEvenWhenTheSheetStillMatchesItsCache() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let writer = LioSavedPlansModel(store: store)
        let a = try #require(writer.saveTemplate(book))
        let stale = LioSavedPlansModel(store: store)
        let change = try #require(writer.preparePlaceChange(in: a, stopID: "bj-001", to: .templateStop("sh-001")))
        let b = try writer.confirmPlaceChange(change, in: a)
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        let committed = try Data(contentsOf: file)
        #expect(stale.isSaved(a))
        stale.save(a)
        #expect(stale.plans == [b] && stale.saveFailed(a))
        let collision = LioPlanSummaryTests.plan(version: 3, id: a.tripID)
        stale.save(collision)
        #expect(stale.plans == [b] && stale.saveFailed(collision))
        stale.save(b)
        #expect(stale.isSaved(b) && !stale.saveFailed(b))
        #expect(try Data(contentsOf: file) == committed)
        let chat = LioPlanSummaryTests.plan(version: 1)
        let newer = LioPlanSummaryTests.plan(version: 2)
        stale.save(chat)
        stale.save(newer)
        stale.save(chat)
        #expect(try store.load() == [newer, b])
        #expect(try writer.undoPlaceChange(change, in: b) == a)
        #expect(try store.load() == [newer, a])
    }

    @Test func ordinaryTemplateSaveCannotReplaceUnreadableOrPartlyDamagedData() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let a = try #require(model.saveTemplate(book))
        let file = directory.appendingPathComponent(LioSavedPlans.fileName)
        var object = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        var records = try #require(object["records"] as? [Any])
        records.append(["tripID": "unreadable"])
        object["records"] = records
        for data in [try JSONSerialization.data(withJSONObject: object), Data("{".utf8),
                     Data(#"{"version":3,"records":[]}"#.utf8)] {
            try data.write(to: file)
            model.save(a)
            #expect(model.saveFailed(a))
            #expect(try Data(contentsOf: file) == data)
        }
    }
}

extension LioSavedPlaceChangeTests {
    @Test func aChatMayHaveTheSameIDAsACatalogRouteWithoutBeingThatRoute() throws {
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let model = LioSavedPlansModel(store: store)
        let route = LioPlanSummary(template: book)
        let first = LioPlanSummaryTests.plan(version: 1, id: route.tripID)
        let next = LioPlanSummaryTests.plan(version: 2, id: route.tripID)
        model.save(first)
        #expect(model.isSaved(first) && !model.isSavedTemplate(book))
        model.save(route)
        #expect(model.saveFailed(route) && model.plans == [first])
        model.save(next)
        #expect(!model.saveFailed(next) && model.isSaved(next))
        #expect(try store.load() == [next])
    }
}
