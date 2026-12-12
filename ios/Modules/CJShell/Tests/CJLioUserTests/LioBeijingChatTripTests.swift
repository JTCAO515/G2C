import CJMessageHTTP
import CJTripClient
import Foundation
import PDFKit
import Testing
@testable import CJLioUser

/// #1723: the undated chat card from #1721 (including its empty third day), with synthetic checked places.
/// Only the detail response supplies addresses, GCJ-02 coordinates and kinds. No map or taxi service is called.
@MainActor struct LioBeijingChatTripTests {
    private typealias JSON = [String: Any]
    private let trace = "00000000-0000-4000-8000-000000000001"
    private let stops: [(day: Int, id: String, zh: String, en: String, start: String, end: String)] = [
        (1, "d1a", "天安门广场", "Tiananmen Square", "08:30", "09:30"),
        (1, "d1b", "故宫博物院", "Palace Museum", "10:00", "13:00"),
        (1, "d1c", "景山公园", "Jingshan Park", "15:00", "16:30"),
        (2, "d2a", "慕田峪长城", "Mutianyu Great Wall", "09:00", "14:00")
    ]

    private func example(_ path: String) throws -> JSON {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("contracts/" + path))
        return try #require(JSONSerialization.jsonObject(with: data) as? JSON)
    }

    private func bytes(_ value: JSON) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
    }

    private func fixture() throws -> (LioExplorationWire.Trip, Data) {
        let examples = try example("message/lio-exploration-examples.4.json")
        var page = try #require(examples["structured4_undated"] as? JSON)
        var messages = try #require(page["messages"] as? [JSON])
        var card = try #require(messages[0]["trip"] as? JSON)
        card["title"] = "北京三日行"
        card["trip_id"] = "synthetic-plan-trip"
        card["trip_version"] = 1
        card["days"] = (1...3).map { day -> JSON in
            let items = stops.filter { $0.day == day }.map { stop -> JSON in
                ["item_id": stop.id, "label": stop.zh, "start_time": stop.start, "end_time": stop.end, "fixed": false]
            }
            return ["day_index": day, "items": items]
        }

        let trip = try example("trip/structured-examples.4.json")
        let cases = try #require(trip["cases"] as? [String: JSON])
        var content = try #require(cases["matched"]?["content"] as? JSON)
        content["title"] = card["title"]
        content["date_checks"] = card["date_checks"]
        content["days"] = (1...3).map { ["day_index": $0, "theme": "北京", "area": "北京"] as JSON }
        let original = try #require((content["items"] as? [JSON])?.first)
        content["items"] = try stops.enumerated().map { index, stop -> JSON in
            var item = original
            item["id"] = stop.id
            item["text"] = stop.zh
            var schedule = try #require(item["schedule"] as? [String: JSON])
            for (key, time) in [("start", stop.start), ("end", stop.end)] {
                schedule[key]?["day_index"] = stop.day
                schedule[key]?["time"] = ["state": "known", "value": time]
            }
            item["schedule"] = schedule
            var place = try #require(item["place"] as? JSON)
            place["amap_id"] = "synthetic-" + stop.id
            place["name_zh"] = stop.zh
            place["name_en"] = stop.en
            place["address"] = "合成地址 " + stop.id
            let lat = "39.90\(index)", lng = "116.30\(index)"
            place["coordinate"] = ["raw": "\(lng),\(lat)", "longitude": lng, "latitude": lat, "crs": "GCJ-02"]
            item["place"] = place
            return item
        }
        let leg = try #require((content["legs"] as? [JSON])?.first)
        content["legs"] = (0..<2).map { index -> JSON in
            var row = leg
            row["from_item_id"] = stops[index].id
            row["to_item_id"] = stops[index + 1].id
            return row
        }
        let hash = try RichStructuredTripDocument.decode(bytes(content)).contentSHA256
        card["content_sha256"] = hash
        messages[0]["trip"] = card
        page["messages"] = messages
        let wire = try LioExplorationWire.decodePage(bytes(page))
        let record: JSON = ["trip_id": "synthetic-plan-trip", "version": 1, "content_sha256": hash, "content": content]
        let response = try bytes(["version": "TRIP-structured-read.3", "request_id": trace, "trip": record])
        return (try #require(wire.messages.first?.trip), response)
    }

    @Test(arguments: [true, false])
    func savedChatTripAfterReopening(placesEnabled: Bool) async throws {
        let (wire, response) = try fixture()
        let card = LioPlanSummary(wire)
        let reference = try #require(LioChatTripReference(wire))
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LioSavedPlans(directory: directory, isCurrent: { true })
        let places = LioChatTripPlaces(enabled: placesEnabled) { [trace] id in
            #expect(placesEnabled && id == "synthetic-plan-trip")
            return .init(status: 200, requestID: trace, bytes: response)
        }
        let outcome = await LioSavedPlansModel(store: store).save(card, reference: reference, places: places)
        #expect(outcome == (placesEnabled ? .confirmed : .notRead))

        let local = LioSavedPlansModel(store: store).plans
        let saved = try #require(local.first)
        #expect(local.count == 1 && saved.source == .chat && saved.tripID == card.tripID && saved.tripVersion == 1)
        let plans = LioServerTripPlans.merged(local: local, server: [card], recent: [card.tripID])
        let home = LioTripChecklist(.init(now: Date(), plans: plans))
        #expect(plans == [saved] && home.plan == saved)
        #expect(home.schedule.map(\.number) == [1, 2] && home.moreDays == 1)
        #expect(home.schedule.flatMap(\.stops).map(\.name) == stops.map(\.zh))
        #expect(home.schedule.flatMap(\.stops).map(\.time) == stops.map(\.start))
        let book = LioRoadbook(savedPlan: saved)
        #expect(book.itinerary == saved.itinerary)
        #expect(book.itinerary.days.map { $0.stops.map(\.id) } == [["d1a", "d1b", "d1c"], ["d2a"], []])
        let destinations = LioTaxiTripPlaces.confirmed(in: local)
        let ordered = saved.itinerary.days.flatMap(\.stops)
        guard placesEnabled else {
            #expect(saved == card && destinations.isEmpty)
            for stop in ordered {
                #expect(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi == nil)
                #expect(LioRoadbook.taxiDestination(stop.place) == nil)
            }
            return
        }
        let pdf = try #require(PDFDocument(data: LioRoadbookPDF.data(for: book, language: .chinese))?.string)
        #expect(pdf.contains("故宫博物院") && pdf.contains("慕田峪长城"))
        #expect(home.schedule.flatMap(\.stops).map { $0.name(.english) } == stops.map(\.en))
        try #require(destinations.count == stops.count && ordered.count == stops.count)
        for (index, stop) in ordered.enumerated() {
            let expected = stops[index]
            let point = try #require(stop.place.mapPoint)
            #expect(stop.kind == .sight && stop.place.driverAddress == "合成地址 " + expected.id)
            #expect(abs(point.latitude - (39.90 + Double(index) / 1000)) < 1e-9)
            #expect(abs(point.longitude - (116.30 + Double(index) / 1000)) < 1e-9)
            let route = try #require(LioPlaceActions(stop: stop, available: { $0 == .taxi }).taxi)
            let taxi = try #require(LioTaxiPlace(route: route))
            #expect(taxi.nameZH == expected.zh && taxi.addressZH == stop.place.driverAddress)
            #expect(taxi.coordinate == .init(latitude: point.latitude, longitude: point.longitude, referenceSystem: .gcj02))
            #expect(taxi == destinations[index] && taxi == LioRoadbook.taxiDestination(stop.place))
            #expect(LioPlaceActions(stop: stop, available: { _ in false }).taxi == nil)
        }
    }
}
