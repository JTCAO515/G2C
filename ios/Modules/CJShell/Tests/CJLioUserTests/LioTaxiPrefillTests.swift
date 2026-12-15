import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTaxiPrefillTests {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private let source = LioJourneySource()
    private let router = LioRouter(tab: .trips, toolsShown: true)
    private let pickup = LioTaxiPlace(nameZH: "合成起点", nameEN: "Origin", addressZH: nil,
                                      coordinate: .init(latitude: 39.8, longitude: 116.2, referenceSystem: .wgs84))

    private func route(_ plan: LioPlanSummary, saved: LioSavedPlansModel, candidates: [LioTaxiPlace],
                       id: String = "bj-002") throws -> LioRoute {
        let books = LioRoadbook.library(kept: [], candidates: [LioRoadbook(savedPlan: plan)], language: .chinese)
        let book = try #require(books.first { $0.source == .saved })
        let stop = try #require(book.itinerary.days.first?.stops.first { $0.id == id })
        let visible = LioToolCatalog.visible(.init(taxi: true))
        var actions = LioPlaceActions(stop: stop) { router.toolsShown && visible.contains($0) }
        actions.bindTaxi(in: book, stopID: stop.id, saved: saved, candidates: candidates)
        let taxi = try #require(actions.taxi)
        try #require(taxi.taxiReference?.key.item == .stop(id))
        let selected = try #require(LioTaxiPlace(route: taxi))
        try #require(selected.usable(in: candidates))
        let opened = router.open(taxi)
        try #require(opened && router.tab == .tools)
        return try #require(router.toolsPath.last)
    }

    private func rows(_ saved: LioSavedPlansModel, _ store: LioSavedPlans) -> [LioTaxiPlace] {
        LioTaxiTripPlaces.forTools(saved: saved, store: store, source: source, client: nil,
                                   session: nil, isCurrent: { true })
    }

    @Test(arguments: [false, true], [false, true])
    func prefill(typed: Bool, undoBeforeRedraw: Bool) throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioSavedPlans(directory: root.appendingPathComponent("plans"), isCurrent: { true })
        let saved = LioSavedPlansModel(store: store)
        let original = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let before = rows(saved, store)
        let routed = try route(original, saved: saved, candidates: before)
        let manual = before[1].independent
        let recent = LioTaxiRecentPlaces(directory: root.appendingPathComponent("recent"))
        _ = try recent.record(manual)
        let loaded = try #require(recent.load().first)
        let hotels = LioReturnHotelStore(directory: root.appendingPathComponent("hotels"), isCurrent: { true })
        try hotels.save(.init(place: manual, roomNumber: nil, source: .manual))
        var profile = LioTravelProfile()
        profile.hotel = try hotels.load()
        let hotel = try #require(profile.taxiDestination)
        let destination = try #require(LioTaxiPlace(route: routed) ?? profile.taxiDestination)
        try #require(destination == manual && destination.addressZH != nil)
        let unboundURL = try #require(routed.url.flatMap { LioRoute(url: $0) })
        let external = try #require(LioTaxiPlace(route: unboundURL))
        #expect(external.tripReference == nil)
        func endpoints(_ place: LioTaxiPlace, _ places: [LioTaxiPlace]) -> LioTaxiEndpoints {
            .init(pickup: pickup, destination: place, candidates: places)
        }
        let live = endpoints(destination, before)
        try #require(live.driver(destination) != nil)
        var estimate = LioTaxiRequestState(), handoff = LioTaxiRequestState()
        let path = try #require(live.route)
        estimate.start(.estimate, route: path)
        handoff.start(.handoff, route: path)
        let old = try #require(estimate.current), link = try #require(handoff.current)
        let target: LioSavedPlansModel.Destination = typed ? .name(manual.nameZH) : .templateStop("sh-001")
        let change = try #require(saved.preparePlaceChange(in: original, stopID: "bj-002", to: target))
        #expect(live.accepts(old, in: estimate))
        let b = try saved.confirmPlaceChange(change, in: original)
        if undoBeforeRedraw { _ = try saved.undoPlaceChange(change, in: b) }
        let now = rows(saved, store)
        let shown = endpoints(destination, now)
        let late = endpoints(destination, before)
        let driver = shown.driver(destination) != nil
        let accepted = late.accepts(old, in: estimate)
        let jump = late.accepts(link, in: handoff)
        #expect(shown.destination == nil && shown.route == nil)
        #expect(!driver)
        #expect(!accepted)
        #expect(!jump)
        for independent in [manual, loaded, hotel, external] {
            let selfChosen = endpoints(independent, now)
            #expect(selfChosen.driver(independent) != nil && selfChosen.route != nil)
            #expect(!selfChosen.accepts(old, in: estimate))
        }
        if !typed || undoBeforeRedraw {
            let current = try route(saved.plans[0], saved: saved, candidates: now)
            let selected = try #require(LioTaxiPlace(route: current))
            let new = endpoints(selected, now)
            #expect(new.driver(selected) != nil && !new.accepts(old, in: estimate))
            #expect(undoBeforeRedraw ? selected == manual : selected.coordinate != manual.coordinate)
        }
    }
}

extension LioTaxiPrefillTests {
    @Test func leaveAndRevisit() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioSavedPlans(directory: root, isCurrent: { true })
        let saved = LioSavedPlansModel(store: store)
        let original = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let before = rows(saved, store)
        let a = try route(original, saved: saved, candidates: before)
        let destination = try #require(LioTaxiPlace(route: a))
        let live = LioTaxiEndpoints(pickup: pickup, destination: destination, candidates: before)
        var request = LioTaxiRequestState()
        request.start(.estimate, route: try #require(live.route))
        let old = try #require(request.current)
        router.tab = .trips
        request.retire() // LioTaxiView.onDisappear
        let change = try #require(saved.preparePlaceChange(in: original, stopID: "bj-002", to: .templateStop("sh-001")))
        let b = try saved.confirmPlaceChange(change, in: original)
        router.tab = .tools
        let reopened = try #require(router.toolsPath.first)
        let place = try #require(LioTaxiPlace(route: reopened))
        let revisited = LioTaxiEndpoints(pickup: pickup, destination: place, candidates: rows(saved, store))
        #expect(!revisited.accepts(old, in: request))
        #expect(revisited.destination == nil && revisited.driver(destination) == nil)
        let back = try saved.undoPlaceChange(change, in: b)
        let rebound = try route(back, saved: saved, candidates: rows(saved, store))
        #expect(rebound != a)
        let replacement = try #require(LioTaxiPlace(route: rebound))
        #expect(replacement.usable(in: rows(saved, store)) && !destination.usable(in: rows(saved, store)))
    }

    @Test func duplicateStopHasItsOwnBindingThroughSwapCancellationAndUndo() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioSavedPlans(directory: root, isCurrent: { true })
        let saved = LioSavedPlansModel(store: store)
        let original = try #require(saved.saveTemplate(LioRoadbookTemplates.beijing(.chinese)))
        let before = rows(saved, store)
        let oldRoute = try route(original, saved: saved, candidates: before)
        let oldSecond = try #require(LioTaxiPlace(route: oldRoute))
        var state = LioTaxiPickupState()
        state.begin(consent: nil, isCurrent: { true })
        let read = try #require(state.pending)
        state.finish(read, result: .success(pickup))
        state.swap(with: oldSecond)
        state.begin(consent: nil, isCurrent: { true })

        // The new first stop takes the one picker row. The second stop has not moved.
        let change = try #require(saved.preparePlaceChange(in: original, stopID: "bj-001", to: .templateStop("bj-002")))
        let both = try saved.confirmPlaceChange(change, in: original)
        let list = rows(saved, store)
        #expect(list.count == before.count - 1)
        #expect(list.filter { $0.id == oldSecond.id }.count == 1)
        #expect(list.first?.tripReference?.key.item == .stop("bj-001"))
        let one = try route(both, saved: saved, candidates: list, id: "bj-001")
        let two = try route(both, saved: saved, candidates: list)
        let first = try #require(LioTaxiPlace(route: one))
        let second = try #require(LioTaxiPlace(route: two))
        #expect(first == second && !second.sameSelection(as: first))
        #expect(first.tripReference?.key.item == .stop("bj-001"))
        #expect(second.tripReference?.key.item == .stop("bj-002"))
        #expect(!second.usable(in: [first.independent]))
        #expect(!first.usable(in: [second]))
        #expect(!second.usable(in: [first]))
        #expect(!second.sameSelection(as: first.independent))
        #expect(oldSecond.sameSelection(as: second) && oldSecond.usable(in: list))
        state.cancelPending(candidates: list)
        #expect(state.place?.sameSelection(as: second) == true)
        let endpoints = LioTaxiEndpoints(pickup: pickup, destination: second, candidates: list)
        #expect(endpoints.driver(first) == nil && endpoints.driver(second) != nil)
        var requests = LioTaxiRequestState()
        requests.start(.estimate, route: .init(pickup: pickup, destination: first))
        let pending = try #require(requests.current)
        #expect(!endpoints.accepts(pending, in: requests))
        _ = try saved.undoPlaceChange(change, in: both)
        let undone = rows(saved, store)
        #expect(!first.usable(in: undone) && !first.usable(in: list))
        #expect(second.usable(in: undone) && endpoints.driver(second) != nil)
        #expect(!endpoints.accepts(pending, in: requests))
    }

    @Test func noFallbackFromUnverifiedBindings() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LioSavedPlans(directory: root, isCurrent: { true })
        let saved = LioSavedPlansModel(store: store)
        let book = LioRoadbookTemplates.beijing(.chinese)
        let original = try #require(saved.saveTemplate(book))
        let savedBook = LioRoadbook(savedPlan: original)
        let stop = savedBook.itinerary.days[0].stops[1]
        let plain = try #require(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi)
        let local = rows(saved, store)
        #expect(plain.fromRoadbook(book, stopID: stop.id, saved: nil, candidates: []) == plain)
        #expect(plain.fromRoadbook(savedBook, stopID: stop.id, saved: saved, candidates: []) == nil)
        #expect(plain.fromRoadbook(savedBook, stopID: "bj-003", saved: saved, candidates: local) == nil)
        #expect(plain.fromRoadbook(savedBook, stopID: stop.id, saved: saved, candidates: [local[1].independent]) == nil)
        let other = LioSavedPlansModel(store: LioSavedPlans(directory: root, isCurrent: { true }))
        #expect(plain.fromRoadbook(savedBook, stopID: stop.id, saved: other, candidates: local) == nil)
        let ready = try #require(plain.fromRoadbook(savedBook, stopID: stop.id, saved: saved, candidates: local))
        #expect(ready.parameters == plain.parameters && ready.url == plain.url)
        #expect(LioTaxiPlace(route: plain)?.tripReference == nil)
        let spoof = try #require(LioRoute(tool: .taxi, parameters: plain.parameters.merging(
            ["tripID": original.tripID, "stopID": stop.id, "tripReference": "fake"]) { _, new in new }))
        #expect(spoof == plain && spoof.taxiReference == nil)
        let change = try #require(saved.preparePlaceChange(in: original, stopID: stop.id, to: .name("新地点")))
        _ = try saved.confirmPlaceChange(change, in: original)
        #expect(plain.fromRoadbook(savedBook, stopID: stop.id, saved: saved, candidates: local) == nil)
        #expect(LioTaxiPlace(route: ready)?.usable(in: local) == false)
    }
}
