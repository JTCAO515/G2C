import CJTripClient
import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// #1723. The server is the only copy. Two identically named stops, only one bound to a place snapshot.
@MainActor struct LioServerTripPlaceReadTests {
    private typealias JSON = [String: Any]

    private func record(id: String = "trip-a", version: Int = 1, crs: String = "GCJ-02",
                        address: String = "合成路", provider: String = "gaode") throws -> StructuredTripRecord {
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

    private func library(_ record: StructuredTripRecord, listedVersion: Int? = 1) -> LioTripLibrary {
        LioTripLibrary(entries: {
            [.init(tripID: "trip-a", title: record.document.title, calendar: nil, dayCount: nil, version: listedVersion)]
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
