import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioTaxiTripPlacesTests {
    private final class Session {
        var active = true
    }

    private func plan(_ address: String?, id: String = "template:route") -> LioPlanSummary {
        let name = id == "template:route" ? "同名站" : "其他站"
        func stop(_ id: String, _ street: String?, _ longitude: Double) -> LioRichItinerary.Stop {
            let point = LioItinerary.Point(latitude: 39.9, longitude: longitude)
            return .init(id: id, kind: .sight, text: "", time: nil,
                         place: .init(nameZH: name, nameEN: "Station", address: street,
                                      matched: street != nil, point: street == nil ? nil : point),
                         note: nil, tip: nil)
        }
        let stops = [stop("first", address, 116.3), stop("second", "另一条路", 116.4)]
        let day = LioRichItinerary.Day(number: 1, date: nil, theme: "", area: "", stops: stops, legs: [])
        return .init(tripID: id, tripVersion: 0, source: .template, startDate: nil,
                     itinerary: .init(title: "合成行程", undated: true, days: [day], lodgingArea: "", hotels: []))
    }

    @Test(arguments: [false, true], [false, true])
    func localUndoNeverRevivesASelection(withJourney: Bool, unconfirmed: Bool) async throws {
        let owner = LioJourneyClient.Owner(environment: UUID(), account: UUID())
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let folder = root.appendingPathComponent(owner.environment.uuidString).appendingPathComponent(owner.account.uuidString)
        let session = Session(), availability = LioSessionAvailability(revision: UUID(), available: true)
        let store = LioSavedPlans(directory: LioSavedPlans.storageDirectory(inMessageDirectory: folder),
                                  isCurrent: { session.active })
        let original = plan("甲路")
        try store.save(original)
        defer { try? FileManager.default.removeItem(at: root) }
        let saved = LioSavedPlansModel(store: store), source = LioJourneySource()
        let server = LioJourneyStoreTests.Server()
        let client = withJourney ? LioJourneyClient(baseURL: URL(string: "https://fixture.invalid")!, owner: owner,
                                                    isCurrent: { true }, bearer: { "synthetic" }, exchange: server.exchange) : nil
        if let client {
            server.script = [.json(#"{"version":"journey.1","journey":null,"trip":null,"facts":null,"wishes":[],"proposals":[]}"#)]
            await source.refresh(client: client, session: availability.revision)
        }
        func rows() -> [LioTaxiPlace] {
            LioTaxiTripPlaces.forTools(saved: saved, store: store, source: source, client: client,
                                       session: availability, isCurrent: { session.active })
        }

        let before = rows()
        try #require(before.count == 2)
        let chosen = before[0], other = before[1], manual = chosen.independent
        let endpoints = LioTaxiEndpoints(pickup: other, destination: chosen, candidates: before)
        #expect(endpoints.driver(chosen) != nil)
        var requests = LioTaxiRequestState()
        requests.start(.estimate, route: try #require(endpoints.route))
        let pending = try #require(requests.current)

        var pickup = LioTaxiPickupState()
        pickup.choose(chosen)
        pickup.begin(consent: nil, isCurrent: { session.active })
        let read = try #require(pickup.pending)
        saved.save(plan("甲路", id: "template:unrelated"))
        #expect(chosen.usable(in: rows()) && endpoints.accepts(pending, in: requests))
        // The same saved model publishes both edits before SwiftUI redraws or the callback runs.
        saved.save(plan(unconfirmed ? nil : "乙路"))
        try #require(saved.plans.first == plan(unconfirmed ? nil : "乙路"))
        saved.save(original)
        let after = rows()
        try #require(Array(after.prefix(2)) == before)
        pickup.cancelPending(candidates: after)
        pickup.finish(read, result: .success(manual), candidates: after)
        #expect(pickup.place == nil && pickup.pending == nil)
        #expect(other.usable(in: after) && manual.usable(in: after))
        #expect(!chosen.usable(in: before))
        #expect(!chosen.usable(in: after))
        #expect(endpoints.driver(chosen) == nil)
        #expect(!endpoints.accepts(pending, in: requests))
        let fresh = LioTaxiEndpoints(pickup: other, destination: after[0], candidates: after)
        #expect(fresh.driver(after[0]) != nil && fresh.driver(chosen) == nil)
        #expect(!fresh.accepts(pending, in: requests))
        session.active = false
        #expect(!after[0].usable(in: after))
    }
}

extension LioTaxiTripPlacesTests {
    @Test func rebuildingRowsDoesNotObserveEveryPlaceOrRetainTheSession() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        try store.save(plan("甲路"))
        defer { try? FileManager.default.removeItem(at: directory) }
        let saved = LioSavedPlansModel(store: store), source = LioJourneySource()
        weak var released: Session?
        do {
            let session = Session()
            released = session
            var checks = 0
            func rows() -> [LioTaxiPlace] {
                LioTaxiTripPlaces.forTools(saved: saved, store: store, source: source, client: nil, session: nil) {
                    checks += 1
                    return session.active
                }
            }
            let lists = (0..<20).map { _ in rows() }
            let count = checks
            saved.save(plan("甲路"))
            #expect(checks == count)
            let list = try #require(lists.first)
            let chosen = try #require(list.first)
            #expect(chosen.usable(in: list))
            saved.save(plan("乙路"))
            saved.save(plan("甲路"))
            #expect(!chosen.usable(in: list))
            let retired = checks
            saved.save(plan("丙路"))
            saved.save(plan("甲路"))
            #expect(checks == retired)
            // Drop a still-current selection too. The observation must not own its callback.
            let active = rows()
            let current = try #require(active.first)
            #expect(current.usable(in: active))
        }
        #expect(released == nil)
        saved.save(plan("乙路"))
        #expect(released == nil)
    }
}
