import Foundation
import Testing
import CJMessageClient
import HTTPTypes
import OpenAPIRuntime
@testable import CJMessageHTTP

@MainActor struct LioTripHistoryV4Tests {
    private let conversation = "lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    private func fixture() throws -> [String: Any] {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let file = root.appendingPathComponent("contracts/message/lio-trip-history-examples.4.json")
        let samples = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
        return try #require(samples["mixed_history"] as? [String: Any])
    }

    private func data(_ value: Any) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .withoutEscapingSlashes])
    }

    @Test func mixedHistory() throws {
        let input = try data(fixture())
        let page = try LioTripHistoryWire.decodeV4(input, conversationID: conversation)
        #expect(page.undoTarget != nil)
        let target = try #require(page.undoTarget)
        guard case .rich(let current) = page.current, case .calendar(let prior) = page.history.first else {
            Issue.record("Expected the original mixed Card3 and Card2"); return
        }
        #expect(page.conversationID == conversation && page.nextBefore == "2")
        #expect(current.calendar == .undated && current.days.count == 3 && current.days.last?.items.isEmpty == true)
        #expect(prior.calendar == nil && prior.inputUTF8 == input && prior.contentVersion == .second)
        #expect(target.tripID == current.id && target.expectedVersion == 3 && target.contentVersion == "structured.4")
        #expect(target.originalHash == current.contentSHA256 && target.restore?.hash == prior.contentSHA256)
        #expect(target.restore?.version == 2 && target.restore?.contentVersion == "structured.2")
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodePage(input, conversationID: conversation, version: .v4) }
    }

    @Test func missingTargetIsNotPermissionAndAnUnknownCardNeverFallsBack() throws {
        var page = try fixture()
        page["undo_target"] = NSNull()
        let input = try data(page)
        let result = try LioTripHistoryWire.decodeV4(input, conversationID: conversation)
        #expect(result.undoTarget == nil && result.current != nil)
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodePage(input, conversationID: conversation, version: .v4) }
        var current = try #require(page["current"] as? [String: Any])
        current["version"] = "LIO-trip-card.9"
        page["current"] = current
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation) }
        page["current"] = NSNull()
        page["history"] = []
        page["next_before"] = NSNull()
        let empty = try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation)
        #expect(empty.history.isEmpty && empty.current == nil && empty.undoTarget == nil)
        page.removeValue(forKey: "undo_target")
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation) }
    }

    @Test func everyTargetFieldMustDescribeTheseTwoRevisions() throws {
        var page = try fixture()
        let original = try #require(page["undo_target"] as? [String: Any])
        let bad: [String: Any] = ["trip_id": "another", "expected_version": 4, "original_hash": String(repeating: "a", count: 64),
                                  "content_version": "structured.3", "restore_version": 1, "restore_hash": String(repeating: "b", count: 64),
                                  "restore_content_version": "structured.1", "extra": true]
        for (key, value) in bad {
            var target = original
            target[key] = value
            page["undo_target"] = target
            #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation) }
        }
        page["undo_target"] = "old_opaque_token"
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation) }
        page["undo_target"] = original
        page["history"] = []
        page["next_before"] = NSNull()
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: conversation) }
    }

    @Test func cursorAndOlderPagesStayBoundToOneTrip() throws {
        var page = try fixture()
        let history = try #require(page["history"] as? [[String: Any]])
        let item = try #require(history.first)
        let other = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), conversationID: other) }
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), before: "4", conversationID: conversation) }
        page["current"] = NSNull()
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), before: "3", conversationID: conversation) }
        page["undo_target"] = NSNull()
        let older = try LioTripHistoryWire.decodeV4(data(page), before: "3", conversationID: conversation)
        #expect(older.current == nil && older.undoTarget == nil && older.nextBefore == "2" && older.history.count == 1)
        for cursor in ["0", "03", "2", "9223372036854775808"] {
            #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), before: cursor, conversationID: conversation) }
        }
        page["next_before"] = "1"
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), before: "3", conversationID: conversation) }
        page["next_before"] = NSNull()
        var earlier = item
        earlier["trip_version"] = 1
        var unrelated = earlier
        unrelated["trip_id"] = "other"
        for rows in [[item, item], [earlier, item], [item, unrelated]] {
            page["history"] = rows
            #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(page), before: "3", conversationID: conversation) }
        }
    }

    @Test func onlyExplicitV4ReadsTheObjectAndOlderRoutesRemainSeparate() async throws {
        let original = try fixture()
        let session = try Session()
        let server = HistoryServer(response: try data(original))
        let timeline = try session.timeline(server)
        let page = try await timeline.readTripHistoryV4(conversationID: conversation, recovery: session.recovery)
        #expect(page.undoTarget?.restore?.version == 2)
        await #expect(throws: MessageHTTPFailure.invalidConfiguration) {
            try await timeline.tripHistory(before: nil, conversationID: conversation, version: .v4)
        }
        for version in [LioTimelineWire.Version.v1, .v2, .v3] {
            let cid = version == .v1 ? nil : conversation
            let old = try await timeline.tripHistory(before: nil, conversationID: cid, version: version)
            #expect(old.current == nil && old.undoTarget == nil && old.history.isEmpty)
        }
        #expect(await server.paths == ["/v4/lio/trip?conversation_id=" + conversation, "/v1/lio/trip",
                                       "/v2/lio/trip?conversation_id=" + conversation, "/v3/lio/trip?conversation_id=" + conversation])
        var downgraded = original
        downgraded["version"] = "LIO-trip-history.3"
        #expect(throws: MessageHTTPFailure.self) { try LioTripHistoryWire.decodeV4(data(downgraded), conversationID: conversation) }
    }

    @Test func anotherAccountOrALateSwitchCannotReadThePage() async throws {
        let left = try Session(), right = try Session()
        let server = HistoryServer(response: try data(fixture()))
        let timeline = try left.timeline(server)
        await #expect(throws: RecoveryError.self) {
            try await timeline.readTripHistoryV4(conversationID: conversation, recovery: right.recovery)
        }
        #expect(await server.paths.isEmpty)
        await #expect(throws: RecoveryError.self) {
            try await LioTimelineHTTP.observing({ observation in
                if observation.httpStatus == 200 { left.recovery.invalidate() }
            }) {
                try await timeline.readTripHistoryV4(conversationID: self.conversation, recovery: left.recovery)
            }
        }
        #expect(await server.paths.count == 1)
        await #expect(throws: RecoveryError.self) {
            try await timeline.readTripHistoryV4(conversationID: conversation, recovery: left.recovery)
        }
        #expect(await server.paths.count == 1)
    }
}

@MainActor private final class MemoryStore: SecureMessageStorage {
    private var snapshot: Snapshot?
    func load(scope: StorageScope) throws -> Snapshot? { snapshot }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws { self.snapshot = snapshot }
}

@MainActor private final class Session: MessageCredentialsProvider {
    let scope: StorageScope
    let recovery = MessageRecovery(storage: MemoryStore())
    let lease: Lease
    init() throws {
        scope = try StorageScope(environment: "synthetic", account: UUID().uuidString)
        lease = try recovery.activate(scope)
    }
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? {
        try recovery.validateScope(scope, lease: lease)
        return "fixture"
    }
    func timeline(_ server: HistoryServer) throws -> LioTimelineHTTP {
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://history.invalid")),
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 4_500_000)
        let transport = try NoRedirectTransport(interceptedTransport: server, messageEndpoint: endpoint,
            validateMessage: { [self] in try recovery.validateScope(scope, lease: lease) }, lio: true)
        return LioTimelineHTTP(scope: scope, lease: lease, credentials: self, transport: transport)
    }
}

private actor HistoryServer: ClientTransport {
    let response: Data
    private(set) var paths: [String] = []
    init(response: Data) { self.response = response }
    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let path = try #require(request.path)
        paths.append(path)
        try #require(request.method == .get && body == nil)
        var http = HTTPResponse(status: .ok)
        http.headerFields[.contentType] = "application/json"
        if operationID == "readLioTripHistoryV4" { return (http, HTTPBody(response)) }
        let version = try #require(operationID.last?.wholeNumberValue)
        let conversation = version == 1 ? "" : "\"conversation_id\":\"lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\","
        let empty = "{\(conversation)\"version\":\"LIO-trip-history.\(version)\",\"current\":null,\"history\":[],\"undo_target\":null,\"next_before\":null}"
        return (http, HTTPBody(empty.utf8))
    }
}
