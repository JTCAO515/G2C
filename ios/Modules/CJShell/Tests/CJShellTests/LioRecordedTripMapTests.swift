import CJTripClient
import CryptoKit
import Foundation
import Testing
@testable import CJShell

struct LioRecordedTripMapTests {
    // Rebuild a valid snapshot so these cases exercise the display boundary after source validation.
    private func place(name: String = "合成公园", address: String = "合成路", located: Bool) throws -> TripPlaceProjection {
        typealias Object = [String: Any]
        func data(_ value: Object) throws -> Data {
            try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
        }
        let path = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../CJTripClient/Tests/CJTripClientTests/Fixtures/STRUCTURED-V1.json")
            .standardizedFileURL
        let fixtures = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: path)) as? [Object])
        let encoded = try #require(fixtures.first { $0["name"] as? String == "sources" }?["canonical_utf8_base64"] as? String)
        let decoded = try #require(Data(base64Encoded: encoded))
        let document = try #require(JSONSerialization.jsonObject(with: decoded) as? Object)
        let sources = try #require(document["sources"] as? [Object])
        var source = try #require(sources.first { $0["kind"] as? String == "place" })
        let items = try #require(document["items"] as? [Object])
        var item = try #require(items.first { $0["id"] as? String == "source-item-2" })
        let base64 = try #require(source["snapshot_utf8_base64"] as? String)
        let bytes = try #require(Data(base64Encoded: base64))
        var snapshot = try #require(JSONSerialization.jsonObject(with: bytes) as? Object)
        var record = try #require(snapshot["record"] as? Object)
        var fields = try #require(record["place"] as? Object)
        fields["name_zh"] = name
        fields["address_zh"] = ["state": "present", "value": address]
        if !located { fields["coordinate"] = ["state": "unknown", "value": NSNull()] as Object }
        record["place"] = fields
        snapshot["record"] = record
        snapshot["display_text"] = name
        let updated = try data(snapshot)
        source["snapshot_utf8_base64"] = updated.base64EncodedString()
        source["snapshot_sha256"] = SHA256.hash(data: updated).map { String(format: "%02x", $0) }.joined()
        source["text"] = name
        item["text"] = name
        let trip = try StructuredTripDocument.decode(data([
            "content_version": "structured.1", "title": "Trip", "items": [item], "sources": [source]
        ]))
        return try #require(TripPlaceProjection.read(from: trip).first)
    }

    @Test(arguments: [false, true])
    func publicTextForUnplacedAndFailedSnapshot(located: Bool) throws {
        let safe = try place(located: located)
        let rejected = try place(name: "调用高德 /v3/place", located: located)
        let hiddenAddress = try place(name: "博物馆", address: "run_id", located: located)
        let map = LioRecordedMapContent([safe, rejected, hiddenAddress])
        let list = map.list(unavailable: located)
        #expect(list.map(\.name) == ["合成公园", "博物馆"])
        #expect(list.map(\.address) == ["合成路", nil])
        #expect(map.markers.map(\.nameZH) == (located ? ["合成公园", "博物馆"] : []))
        if located { #expect(map.list(unavailable: false).isEmpty) }
        let empty = LioRecordedMapContent([rejected])
        #expect(empty.markers.isEmpty)
        #expect(empty.list(unavailable: located).isEmpty)
    }
}
