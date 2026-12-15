import Foundation
import Observation
import Testing
@testable import CJLioUser

/// The host owns the account and the conversation. Simulate the same live list it
/// supplies to Tools and to a roadbook retained on a different tab.
@MainActor struct TaxiSelectedTests {
    @MainActor @Observable final class Host {
        let session = LioSessionAvailability(revision: UUID(), available: true)
        let source = LioJourneySource()
        let store: LioSavedPlans
        let saved: LioSavedPlansModel
        var generation = UUID()
        var active = true
        var current: LioPlanSummary?

        init() {
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            store = LioSavedPlans(directory: directory, isCurrent: { true })
            saved = LioSavedPlansModel(store: store)
        }

        var scope: LioTaxiTripPlaces.SelectedScope {
            let opened = generation
            return .init(generation: opened, session: session.revision, storeID: store.id) { [weak self] model in
                guard let self, active, generation == opened, model === saved else { return nil }
                return current.map { [$0] } ?? []
            }
        }

        func rows(_ opened: LioTaxiTripPlaces.SelectedScope) -> [LioTaxiPlace] {
            LioTaxiTripPlaces.forTools(saved: saved, store: store, source: source, client: nil, session: session,
                                       selectedScope: opened, isCurrent: { [weak self] in self?.active == true })
        }

        func route(_ book: LioRoadbook, _ opened: LioTaxiTripPlaces.SelectedScope,
                   _ rows: [LioTaxiPlace]) -> LioRoute? {
            let stop = book.itinerary.days[0].stops[0]
            var actions = LioPlaceActions(stop: stop, available: { $0 == .taxi })
            actions.bindTaxi(in: book, stopID: stop.id, saved: saved, candidates: rows, selectedScope: opened)
            return actions.taxi
        }
    }

    private func plan(address: String) -> LioPlanSummary {
        let place = LioRichItinerary.Place(nameZH: "合成站", nameEN: "Synthetic stop", address: address,
                                           matched: true, point: .init(latitude: 39.9, longitude: 116.3))
        let stop = LioRichItinerary.Stop(id: "same-stop", kind: .sight, text: "", time: nil,
                                        place: place, note: nil, tip: nil)
        let day = LioRichItinerary.Day(number: 1, date: nil, theme: "", area: "", stops: [stop], legs: [])
        return LioPlanSummary(tripID: "same-trip", tripVersion: 1, source: .chat, startDate: nil,
                              itinerary: .init(title: "合成行程", undated: true, days: [day], lodgingArea: "", hotels: []))
    }

    @Test func oldPageCannotAdoptAnotherConversationOrTurnIntoAManualDestination() throws {
        let host = Host(), plan = plan(address: "甲路")
        host.current = plan
        let book = LioRoadbook(savedPlan: plan)
        let opened = host.scope, rows = host.rows(opened)
        let old = try #require(host.route(book, opened, rows).flatMap(LioTaxiPlace.init(route:)))
        #expect(book.selectionAccess(opened: opened, current: host.scope, saved: host.saved) == .current)
        #expect(old.tripReference != nil && old.usable(in: rows))

        host.generation = UUID()
        let next = host.scope, fresh = host.rows(next)
        #expect(book.selectionAccess(opened: opened, current: next, saved: host.saved) == .expired)
        #expect(book.selectionAccess(opened: opened, current: nil, saved: host.saved) == .expired)
        #expect(book.selectionAccess(opened: nil, current: next, saved: host.saved) == .expired)
        #expect(host.route(book, opened, rows) == nil && host.route(book, opened, fresh) == nil)
        #expect(host.route(book, next, rows) == nil)
        let current = try #require(host.route(book, next, fresh).flatMap(LioTaxiPlace.init(route:)))
        #expect(current == old && !current.sameSelection(as: old))
        #expect(!old.usable(in: fresh) && current.usable(in: fresh))
        #expect(old.independent.usable(in: fresh))

        let other = Host()
        other.current = plan
        #expect(other.rows(next).isEmpty)
        #expect(book.selectionAccess(opened: next, current: other.scope, saved: other.saved) == .expired)
        #expect(!current.usable(in: other.rows(other.scope)))
        host.active = false
        #expect(host.rows(next).isEmpty && !current.usable(in: fresh))
        #expect(book.selectionAccess(opened: next, current: next, saved: host.saved) == .expired)
    }

    @Test func correctionAndWithdrawalRetireDriverAndPendingResponsesBeforeRedraw() throws {
        let host = Host(), a = plan(address: "甲路"), b = plan(address: "乙路")
        host.current = a
        let scope = host.scope, oldRows = host.rows(scope)
        let book = LioRoadbook(savedPlan: a)
        let old = try #require(host.route(book, scope, oldRows).flatMap(LioTaxiPlace.init(route:)))
        let pickup = LioTaxiPlace(nameZH: "起点", nameEN: "Pickup", addressZH: nil,
                                  coordinate: .init(latitude: 39.8, longitude: 116.2, referenceSystem: .wgs84))
        let live = LioTaxiEndpoints(pickup: pickup, destination: old, candidates: oldRows)
        var requests = LioTaxiRequestState()
        requests.start(.handoff, route: try #require(live.route))
        let request = try #require(requests.current)
        #expect(live.driver(old) != nil)
        host.current = b
        #expect(book.selectionAccess(opened: scope, current: scope, saved: host.saved) == .archive)
        #expect(host.route(book, scope, oldRows) == nil)
        let rows = host.rows(scope)
        let revised = LioRoadbook(savedPlan: b)
        let corrected = try #require(host.route(revised, scope, rows).flatMap(LioTaxiPlace.init(route:)))
        #expect(corrected.id == old.id && corrected.addressZH == "乙路" && corrected.usable(in: rows))
        host.current = nil
        #expect(host.rows(scope).isEmpty && host.route(revised, scope, rows) == nil)
        host.current = a
        let restored = host.rows(scope)
        let newChoice = try #require(host.route(book, scope, restored).flatMap(LioTaxiPlace.init(route:)))
        let newScreen = LioTaxiEndpoints(pickup: pickup, destination: newChoice, candidates: restored)
        #expect(live.driver(old) == nil && !live.accepts(request, in: requests))
        #expect(newScreen.driver(old) == nil && !newScreen.accepts(request, in: requests))
        #expect(newScreen.driver(newChoice) != nil)
    }
}

extension TaxiSelectedTests {
    @Test func toolsBeforeTripsUsesTheLiveProjectionAndNeverFallsBackToStaleCandidates() throws {
        let host = Host(), opened = host.scope
        let old = LioRoadbook(savedPlan: plan(address: "甲路"))
        let newer = plan(address: "乙路"), current = LioRoadbook(savedPlan: newer)
        let template = LioRoadbookTemplates.beijing(.chinese)
        let other = LioRoadbook(savedPlan: LioPlanSummary(template: template))
        let kept = [old.kept(), other.kept()]

        func shelf(_ candidates: [LioRoadbook], fromTrips: Bool = false, preview: Bool = false,
                   scope: LioTaxiTripPlaces.SelectedScope?, hadSelection: Bool = true) -> LioRoadbookShelf {
            LioRoadbookShelf(kept: kept, candidates: candidates, language: .chinese, fromTrips: fromTrips,
                             preview: preview, scope: scope, hadSelection: hadSelection, saved: host.saved,
                             missing: [], refused: false)
        }
        func shows(_ shelf: LioRoadbookShelf, _ book: LioRoadbook) -> Bool {
            shelf.books.contains { $0.route == book.route }
        }
        let waiting = shelf([old], scope: opened)
        #expect(!shows(waiting, old) && waiting.archives.map(\.route) == [old.route])
        host.current = newer
        let first = shelf([], scope: opened)
        let updated = shelf([old], scope: opened)
        #expect(shows(first, current) && shows(updated, current) && !shows(updated, old))
        #expect(current.earlierCopy(in: kept)?.route == old.route)
        #expect(shows(updated, other) && shows(updated, template))
        #expect(shows(shelf([current], fromTrips: true, scope: opened), current))
        #expect(!shows(shelf([old], fromTrips: true, scope: opened), old))
        let rows = host.rows(opened)
        #expect(host.route(old, opened, rows) == nil)
        #expect(host.route(current, opened, rows) != nil)
        #expect(shows(shelf([old], scope: nil, hadSelection: false), old))
        #expect(shows(shelf([old], preview: true, scope: opened), old))
        #expect(!shows(shelf([old], scope: nil), old))
        host.active = false
        let retired = shelf([old], scope: opened)
        #expect(!shows(retired, old) && !shows(retired, current))
        #expect(retired.archives.map(\.route) == [old.route])
        #expect(shows(retired, other))
    }

    @Test func projectionDoesNotHideOtherExplicitOfflineBooksOrReopenAWithdrawnCopy() {
        let host = Host(), archived = LioRoadbook(savedPlan: plan(address: "甲路")).kept()
        let planned = LioRoadbook(id: "offline", source: .planned, city: nil, createdAt: .now,
                                  itinerary: archived.itinerary)
        host.current = plan(address: "甲路")
        let shelf = LioRoadbookShelf(kept: [archived, planned], candidates: [], language: .english,
                                     fromTrips: false, preview: false, scope: host.scope,
                                     hadSelection: true, saved: host.saved, missing: ["same-trip"], refused: false)
        #expect(shelf.archives.map(\.route) == [archived.route])
        #expect(!shelf.books.contains { $0.route == archived.route })
        #expect(shelf.books.contains { $0.route == planned.route })
    }
}
