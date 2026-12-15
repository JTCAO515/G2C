import Testing
import Foundation
import HTTPTypes
import OpenAPIRuntime
import CJSession
@testable import CJMessageHTTP
@testable import CJTripClient

/// #3260's backend/trip/tests/test_stop_replacement.py candidate() and rich_card(TRIP),
/// inside a synthetic v4 page. No signer, server, provider, keychain or live transport.
@MainActor struct StopPreparationTests {
    private let cid = "lio-dialogue-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    private let now = 1_800_000_000

    private func fixture() throws -> [String: TripJSONValue] {
        let url = try #require(Bundle.module.url(forResource: "stop-preview", withExtension: "json", subdirectory: "Fixtures"))
        var parser = StrictTripJSON(bytes: Array(try Data(contentsOf: url)))
        return try parser.document().fields("history review")
    }

    private func make(_ h: Harness, _ server: Server, conversation: String? = nil,
                      version: Int = 3, time: Int? = nil, host: TripClient? = nil) throws -> StopPreparation {
        let history = try LioTripHistoryWire.decodeV4(tripCanonicalJSON(fixture().required("history")), conversationID: cid)
        let original = try RichStructuredTripTests().frozenCanonicalContent("matched")
        let body = """
        {"version":"TRIP-structured-read.3","request_id":"\(trace)","trip":{"trip_id":"synthetic-s4-trip",
        "version":\(version),"content_sha256":"\(digest(original))","content":\(String(decoding: original, as: UTF8.self))}}
        """
        let detail = try #require(try RichStructuredTripReadV3.detail(Data(body.utf8), requestID: trace))
        let folder = h.root.appendingPathComponent("stop")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let records = try TripEncryptedRecords<StopPreparationRecord>(directory: folder, maximumBytes: 100_000,
            maximumRecords: 3, namespace: h.namespace, keyID: h.keyID, domain: "isolated-stop", key: { h.key })
        let client = host ?? TripClient(endpoint: h.endpoint, credentials: { _ in "fixture" }, currentBinding: { h.current },
                                interceptedTransport: server)
        let instant = time ?? now
        return try StopPreparation(client: client, binding: h.binding, conversationID: conversation ?? cid, history: history,
                                   detail: detail, journal: records, now: { instant })
    }

    @Test func noLiveCapabilityOrImplicitMatchedSelection() throws {
        let h = try Harness(); defer { h.clean() }
        let session = SessionLifecycle(persistence: SyntheticSessionPersistence(), restorePolicy: .userInitiatedOnly)
        let host = TripClient(endpoint: h.endpoint, credentials: { _ in Issue.record("No credential request"); return nil },
                              currentBinding: { h.current }, session: session, sessionOperation: try session.beginTrustedSDKSave(),
                              pendingStore: try h.store(), liveTransport: try NoRedirectTransport(requestTimeout: 3, resourceTimeout: 5),
                              liveWrites: TripLiveWrites())
        let server = Server(.null)
        #expect(throws: TripFailure.liveWriteUnavailable) { try make(h, server, host: host) }

        // The contract's matched example requires a new authorized observation. The current producer
        // denies it, even though an old Trip may contain a place under the same name.
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let examples = try Data(contentsOf: root.appendingPathComponent("contracts/trip/stop-replacement-examples.1.json"))
        var reader = StrictTripJSON(bytes: Array(examples))
        let matched = try tripCanonicalJSON(reader.document().object().required("prepare"))
        #expect(throws: TripFailure.self) { try StopRequest(matched) }
    }

    @Test(arguments: [
        (503, "TRIP_OUTCOME_UNKNOWN", "dependency", "unknown", "reconcile_original"),
        (409, "TRIP_OUTCOME_UNKNOWN", "dependency", "unknown", "reconcile_original"),
        (409, "TRIP_OUTCOME_UNKNOWN", "dependency", "partial", "reconcile_original"),
        (409, "TRIP_OUTCOME_UNKNOWN", "dependency", "failed", "reconcile_original"),
        (409, "TRIP_CONFLICT", "dependency", "failed", "do_not_retry"),
        (409, "TRIP_CONFLICT", "conflict", "failed", "retry_safe_read"),
        (409, "TRIP_CONFLICT", "conflict", "unknown", "do_not_retry"),
        (409, "NEW_CODE", "conflict", "failed", "do_not_retry"),
        (503, "TRIP_UNAVAILABLE", "dependency", "failed", "reconcile_original")
    ])
    func uncertainPrepareCanOnlyReadItsOriginalAfterReopen(_ status: Int, _ code: String, _ category: String,
                                                          _ outcome: String, _ recovery: String) async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        await server.respond(.failure(status, code, category, outcome, recovery))
        let first = try make(h, server)
        await #expect(throws: TripFailure.exchangeUnknown) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        let reopened = try make(h, server)
        await #expect(throws: TripFailure.pendingRequiresQuery) {
            try await reopened.prepare(requestID: "new-id", itemID: "item-2", manualName: "改名")
        }
        await server.respond(.review(held))
        guard case .pending(let review) = try await reopened.readOriginal() else {
            Issue.record("Expected the original pending review"); return
        }
        #expect(review.bytes == tripCanonicalJSON(held))
        let calls = await server.calls
        #expect(calls.map(\.method) == [.post, .get])
        #expect(calls.last?.path == "/v1/trip-stop-replacements?request_id=prep-9")
    }

    @Test func explicitInputRejectionIsNotAnUnknownWrite() async throws {
        let h = try Harness(); defer { h.clean() }
        let server = Server(.null)
        await server.respond(.failure(400, "INVALID_INPUT", "input", "failed", "do_not_retry"))
        let first = try make(h, server)
        await #expect(throws: TripFailure.rejected(400, "TRIP_UNAVAILABLE")) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        #expect(await server.calls.map(\.method) == [.post])
    }

    @Test(arguments: [("unexpected", "do_not_retry"), ("failed", "unexpected")])
    func invalidBaseEnumsCannotProveConflict(_ outcome: String, _ recovery: String) async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        await server.respond(.failure(409, "TRIP_CONFLICT", "conflict", outcome, recovery))
        let first = try make(h, server)
        await #expect(throws: DecodingError.self) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        await server.respond(.review(held))
        guard case .pending = try await make(h, server).readOriginal() else { Issue.record("Original blocked"); return }
        #expect(await server.calls.map(\.method) == [.post, .get])
    }

    @Test func explicitTripConflictStaysBlockedAfterReopen() async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        await server.respond(.failure(409, "TRIP_CONFLICT", "conflict", "failed", "do_not_retry"))
        let first = try make(h, server)
        await #expect(throws: TripFailure.rejected(409, "TRIP_CONFLICT")) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        await server.respond(.review(held))
        await #expect(throws: TripFailure.rejected(409, "TRIP_CONFLICT")) { try await make(h, server).readOriginal() }
        #expect(await server.calls.map(\.method) == [.post])
    }

    @Test func uncertainLookupNeverDecidesThePreparation() async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        let first = try make(h, server)
        _ = try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        await server.respond(.failure(409, "TRIP_OUTCOME_UNKNOWN", "dependency", "unknown", "reconcile_original"))
        await #expect(throws: TripFailure.rejected(409, "TRIP_UNAVAILABLE")) { try await first.readOriginal() }
        await server.respond(.review(held))
        guard case .pending = try await make(h, server).readOriginal() else {
            Issue.record("The query cannot invalidate the original"); return
        }
        #expect(await server.calls.map(\.method) == [.post, .get, .get])
    }

    @Test func aConflictRemainsBlockedAcrossReopen() async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        await server.respond(.conflict)
        let preview = try make(h, server)
        await #expect(throws: TripFailure.rejected(409, "TRIP_CONFLICT")) {
            try await preview.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        await server.respond(.review(held))
        await #expect(throws: TripFailure.rejected(409, "TRIP_CONFLICT")) {
            try await make(h, server).readOriginal()
        }
        #expect(await server.calls.map(\.method) == [.post])
    }

    @Test func anEndedReviewCannotReturnToPending() async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        let preview = try make(h, server)
        _ = try await preview.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        var terminal = try held.object()
        terminal["status"] = .string("superseded")
        await server.respond(.review(.object(terminal)))
        guard case .ended = try await preview.readOriginal() else { Issue.record("No longer pending"); return }
        await server.respond(.review(held))
        guard case .ended = try await make(h, server).readOriginal() else { Issue.record("Revived proposal"); return }
        #expect(await server.calls.count == 2)
    }

    @Test func changedSlotEvenWithFreshDigestIsRefused() async throws {
        let h = try Harness(); defer { h.clean() }
        var fields = try fixture().required("review").object()
        var content = try fields.required("content").object()
        var items = try content.required("items").elements()
        var item = try items[1].object()
        var schedule = try item.required("schedule").object()
        var start = try schedule.required("start").object()
        start["time"] = .object(["state": .string("known"), "value": .string("12:01")])
        schedule["start"] = .object(start)
        item["schedule"] = .object(schedule)
        items[1] = .object(item)
        content["items"] = .array(items)
        fields["content"] = .object(content)
        fields["content_sha256"] = .string(digest(tripCanonicalJSON(.object(content))))
        let preview = try make(h, Server(.object(fields)))
        await #expect(throws: TripFailure.invalidResponse) {
            try await preview.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
    }

    @Test func prepareAndReopenPreserveTheExactReviewAndOnlyQueryTheOriginal() async throws {
        let h = try Harness(); defer { h.clean() }
        let review = try fixture().required("review")
        let server = Server(review)
        let preview = try make(h, server)
        guard case .pending(let first) = try await preview.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        else { Issue.record("Expected preview"); return }
        #expect(first.bytes == tripCanonicalJSON(review))
        #expect(first.slot == 1 && first.marks == ["user"] && first.expiresAt == now + 300)
        #expect(first.original.items[1].place.address != nil)
        let after = first.candidate.items[1]
        #expect(!after.place.matched && after.place.address == nil && after.place.coordinate == nil)
        #expect(first.candidate.legs[0].estimate == nil && first.candidate.legs[1].estimate == nil)
        let reopened = try make(h, server)
        guard case .pending(let read) = try await reopened.readOriginal() else { Issue.record("Expected original"); return }
        #expect(read.bytes == first.bytes)
        let calls = await server.calls
        #expect(calls.map(\.path) == ["/v1/trip-stop-replacements", "/v1/trip-stop-replacements?request_id=prep-9"])
        #expect(try calls[0].bytes == tripCanonicalJSON(review.object().required("request")))
        #expect(calls[1].bytes == nil)
    }

    @Test func lostResponseAndMissingGetDoNotAllowAnotherPost() async throws {
        let h = try Harness(); defer { h.clean() }
        let held = try fixture().required("review")
        let server = Server(held)
        await server.respond(.lost)
        let first = try make(h, server)
        await #expect(throws: TripFailure.exchangeUnknown) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
        let reopened = try make(h, server)
        await server.respond(.review(.null))
        guard case .notObserved = try await reopened.readOriginal() else { Issue.record("Missing GET"); return }
        await #expect(throws: TripFailure.pendingRequiresQuery) {
            try await reopened.prepare(requestID: "another", itemID: "item-2", manualName: "改名")
        }
        await server.respond(.review(held))
        guard case .pending = try await reopened.readOriginal() else { Issue.record("Expected original"); return }
        #expect(await server.calls.map(\.method) == [.post, .get, .get])
    }

    @Test func expiryAndTerminalResponsesExposeNoPreview() async throws {
        let h = try Harness(); defer { h.clean() }
        let server = Server(try fixture().required("review"))
        let first = try make(h, server)
        _ = try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        guard case .expired = try await make(h, server, time: now + 300).readOriginal()
        else { Issue.record("Must expire at the boundary"); return }
        guard case .ended = try await first.readOriginal() else { Issue.record("Must stay closed"); return }
        #expect(await server.calls.count == 2)
    }

    @Test func wrongOwnerSelectionConversationAndVersionAreRejected() async throws {
        let h = try Harness(); defer { h.clean() }
        let server = Server(try fixture().required("review"))
        #expect(throws: TripFailure.staleBinding) { try make(h, server, conversation: "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb") }
        #expect(throws: TripFailure.staleBinding) { try make(h, server, version: 4) }
        let first = try make(h, server)
        let b = h.binding
        for other in [TripBinding(environment: b.environment, account: UUID(), generation: b.generation, selection: b.selection),
                      TripBinding(environment: b.environment, account: b.account, generation: b.generation, selection: UUID())] {
            h.current = other
            await #expect(throws: TripFailure.staleBinding) { try await first.readOriginal() }
        }
        #expect(await server.calls.isEmpty)
        h.current = b
        await server.switchAccount { h.current = nil }
        await #expect(throws: TripFailure.staleBinding) {
            try await first.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        }
    }

    @Test(arguments: ["wrongRequest", "wrongHash", "newMarks", "extendedExpiry", "badTrace", "noCacheGuard", "postNull", "serverError"])
    func failedOrChangedRepliesAreNotMissing(_ change: String) async throws {
        let h = try Harness(); defer { h.clean() }
        var fields = try fixture().required("review").object()
        let server = Server(.object(fields))
        let client = try make(h, server)
        if change == "postNull" {
            await server.respond(.review(.null))
            await #expect(throws: TripFailure.invalidResponse) {
                try await client.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
            }
            return
        }
        _ = try await client.prepare(requestID: "prep-9", itemID: "item-2", manualName: "演示地点2")
        switch change {
        case "wrongRequest":
            var request = try fields.required("request").object()
            request["conversation_id"] = .string("lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
            fields["request"] = .object(request)
        case "wrongHash": fields["content_sha256"] = .string(String(repeating: "0", count: 64))
        case "newMarks": fields["marks"] = .array([])
        case "extendedExpiry": fields["expires_at"] = .number("1800000301")
        case "serverError":
            await server.respond(.error)
            await #expect(throws: TripFailure.rejected(503, "TRIP_UNAVAILABLE")) { try await client.readOriginal() }
            return
        default: break
        }
        await server.respond(.review(.object(fields)), badTrace: change == "badTrace", noCacheGuard: change == "noCacheGuard")
        await #expect(throws: TripFailure.invalidResponse) { try await client.readOriginal() }
    }
}

private actor Server: ClientTransport {
    enum Reply: Sendable {
        case review(TripJSONValue), lost, error, conflict
        case failure(Int, String, String, String, String)
    }
    struct Call: Sendable { let path: String; let method: HTTPRequest.Method; let bytes: Data? }
    private(set) var calls = [Call]()
    private var reply: Reply
    private var badTrace = false
    private var noCacheGuard = false
    private var onSend: (@MainActor @Sendable () -> Void)?
    init(_ value: TripJSONValue) { reply = .review(value) }
    func respond(_ value: Reply, badTrace: Bool = false, noCacheGuard: Bool = false) {
        reply = value; self.badTrace = badTrace; self.noCacheGuard = noCacheGuard
    }
    func switchAccount(_ change: @escaping @MainActor @Sendable () -> Void) { onSend = change }
    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let data: Data?
        if let body { data = try await Data(collecting: body, upTo: 100_000) } else { data = nil }
        calls.append(Call(path: try #require(request.path), method: request.method, bytes: data))
        await onSend?()
        let id = UUID().uuidString
        var response = HTTPResponse(status: .ok)
        response.headerFields[.contentType] = "application/json"
        if !noCacheGuard { response.headerFields[.cacheControl] = "private, no-store" }
        response.headerFields[HTTPField.Name("X-Request-ID")!] = badTrace ? trace : id
        switch reply {
        case .failure(let status, let code, let category, let outcome, let recovery):
            response.status = .init(code: status)
            let error = #"{"request_id":"\#(id)","error":{"code":"\#(code)","category":"\#(category)","message_en":"failure","message_zh":"失败","outcome":"\#(outcome)","recovery":"\#(recovery)"}}"#
            return (response, HTTPBody(error.utf8))
        case .lost: throw URLError(.networkConnectionLost)
        case .review(let value):
            return (response, HTTPBody(tripCanonicalJSON(.object(["request_id": .string(id), "review": value]))))
        case .conflict:
            response.status = .conflict
            let error = #"{"request_id":"\#(id)","error":{"code":"VERSION_CONFLICT","category":"conflict","message_en":"conflict","message_zh":"冲突","outcome":"failed","recovery":"reconcile_original"}}"#
            return (response, HTTPBody(error.utf8))
        case .error:
            response.status = .serviceUnavailable
            let error = #"{"request_id":"\#(id)","error":{"code":"OUTCOME_UNKNOWN","category":"dependency","message_en":"unknown","message_zh":"未知","outcome":"unknown","recovery":"reconcile_original"}}"#
            return (response, HTTPBody(error.utf8))
        }
    }
}
