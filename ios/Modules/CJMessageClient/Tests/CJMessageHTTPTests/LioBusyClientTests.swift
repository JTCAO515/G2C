import CJMessageClient
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJMessageHTTP

/// 58.2 overload protection: the server may turn a send away with 503 + `X-G2C-Busy` (contract of #2232 / #2235).
/// It did nothing, so the same message ID may be sent again as it was; 429 stays the daily limit.
@MainActor
struct LioBusyClientTests {
    private let cid = "lio-dialogue-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

    @Test func aBusyAnswerToAFirstMessageIsNotAFailureAndTheSameOriginalGoesOutAgainAtOnce() async throws {
        let (client, recovery, lease, exit) = try make(.init(busy: [.header(scope: "server", retryAfter: "3")]))
        let original = try LioTimelineWire.Send(messageID: "first", text: "Trip to Chengdu", locale: .english,
                                                destination: .newChat, version: .v2)
        guard case .busy(let advice) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(advice == LioBusyAdvice(retryAfter: .seconds(3), scope: .server))
        #expect(try recovery.action(messageID: "first", lease: lease)?.phase == .queryRequired,
                "no answer yet: a restart would look it up, as for any send without one")
        // A different first message is still refused while this one is open.
        let other = try LioTimelineWire.Send(messageID: "other", text: "Something else", locale: .english,
                                             destination: .newChat, version: .v2)
        await #expect(throws: RecoveryError.queryOnly) { _ = try await client.submit(other) }

        guard case .accepted(let id) = try await client.submit(original) else { Issue.record("expected accepted"); return }
        #expect(id == cid)
        #expect(try recovery.action(messageID: "first", lease: lease)?.phase == .accepted)
        let posts = await exit.posts
        #expect(posts.count == 2 && posts[0] == posts[1] && posts[0] == original.originalUTF8, "the same bytes, twice")
    }

    @Test func aRestartedProcessDoesNotResendABusyFirstMessageWithoutALookup() async throws {
        let store = BusyStore()
        let scope = try StorageScope(environment: "synthetic", account: UUID().uuidString)
        let recovery = MessageRecovery(storage: store)
        let lease = try recovery.activate(scope)
        let exit = BusyExit(.init(busy: [.header(scope: "user", retryAfter: "5")]), cid: cid)
        let client = try makeClient(recovery, scope: scope, lease: lease, exit: exit)
        let original = try LioTimelineWire.Send(messageID: "first", text: "Trip", locale: .english,
                                                destination: .newChat, version: .v2)
        guard case .busy(let advice) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(advice.scope == .user && advice.retryAfter == .seconds(5))
        recovery.invalidate()

        let restored = MessageRecovery(storage: store)
        let restoredLease = try restored.activate(scope)
        let reopened = try makeClient(restored, scope: scope, lease: restoredLease, exit: exit)
        await #expect(throws: RecoveryError.queryOnly) { _ = try await reopened.submit(original) }
        #expect(await exit.posts.count == 1, "nothing was posted again")
    }

    @Test func aBusyAnswerToASendInAnExistingChatIsReturnedAndTheOriginalCanGoOutAgain() async throws {
        let (client, _, _, exit) = try make(.init(busy: [.header(scope: "server", retryAfter: nil)]))
        let original = try LioTimelineWire.Send(messageID: "next", text: "And then?", locale: .english,
                                                destination: .existing(cid), version: .v2)
        guard case .busy(let advice) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(advice.retryAfter == .seconds(3), "no Retry-After: the server's default")
        guard case .accepted = try await client.submit(original) else { Issue.record("expected accepted"); return }
        let posts = await exit.posts
        #expect(posts == [original.originalUTF8, original.originalUTF8])
    }

    @Test func theBodyAloneIsEnoughWhenTheHeaderIsMissingAndAHeaderAloneIsEnoughWithoutABody() async throws {
        let (client, _, _, _) = try make(.init(busy: [.bodyOnly, .headerOnlyNoBody(scope: "user")]))
        let original = try LioTimelineWire.Send(messageID: "next", text: "And then?", locale: .english,
                                                destination: .existing(cid), version: .v2)
        guard case .busy(let first) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(first.scope == .server)
        guard case .busy(let second) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(second.scope == .user)
    }

    @Test(arguments: [("0", 1), ("1", 1), ("7", 7), ("30", 30), ("31", 30), ("999999", 30), ("99999999999", 3), ("abc", 3), ("-4", 3), ("2.5", 3), ("", 3)])
    func retryAfterIsKeptBetweenOneAndThirtySecondsAndADefaultOfThreeWhenItIsNotAWholeNumber(_ text: String, _ expected: Int) async throws {
        let (client, _, _, _) = try make(.init(busy: [.header(scope: "server", retryAfter: text)]))
        let original = try LioTimelineWire.Send(messageID: "next", text: "And then?", locale: .english,
                                                destination: .existing(cid), version: .v2)
        guard case .busy(let advice) = try await client.submit(original) else { Issue.record("expected busy"); return }
        #expect(advice.retryAfter == .seconds(expected), "Retry-After \(text)")
    }

    @Test func aPlain503WithoutTheBusyMarkIsStillAnUnknownSendAndTheDailyLimitIsStillA429() async throws {
        let (plain, _, _, _) = try make(.init(busy: [.plain503]))
        let original = try LioTimelineWire.Send(messageID: "next", text: "And then?", locale: .english,
                                                destination: .existing(cid), version: .v2)
        await #expect(throws: MessageHTTPFailure.exchangeUnknown) { _ = try await plain.submit(original) }

        let (limited, _, _, _) = try make(.init(busy: [.quota429]))
        guard case .dailyLimit = try await limited.submit(original) else { Issue.record("expected the daily limit"); return }
    }

    @Test func aBusyMarkOnAnyOtherStatusIsNotBusy() async throws {
        let (client, _, _, _) = try make(.init(busy: [.header(scope: "server", retryAfter: "3", status: 500)]))
        let original = try LioTimelineWire.Send(messageID: "next", text: "And then?", locale: .english,
                                                destination: .existing(cid), version: .v2)
        await #expect(throws: (any Error).self) { _ = try await client.submit(original) }
    }

    // MARK: harness

    private func make(_ script: BusyScript) throws -> (LioTimelineHTTP, MessageRecovery, Lease, BusyExit) {
        let scope = try StorageScope(environment: "synthetic", account: UUID().uuidString)
        let recovery = MessageRecovery(storage: BusyStore())
        let lease = try recovery.activate(scope)
        let exit = BusyExit(script, cid: cid)
        return (try makeClient(recovery, scope: scope, lease: lease, exit: exit), recovery, lease, exit)
    }

    private func makeClient(_ recovery: MessageRecovery, scope: StorageScope, lease: Lease, exit: BusyExit) throws -> LioTimelineHTTP {
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://synthetic.invalid")),
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 4_500_000)
        let transport = try NoRedirectTransport(interceptedTransport: exit, messageEndpoint: endpoint,
            validateMessage: { _ = try recovery.localProjection(scope: scope, lease: lease) }, lio: true)
        return LioTimelineHTTP(scope: scope, lease: lease, credentials: BusyCredentials(),
                               transport: transport, firstChatRecovery: recovery)
    }
}

/// What the fake server answers to the first POSTs, in order; every POST after the script is accepted.
struct BusyScript: Sendable {
    enum Answer: Sendable {
        case header(scope: String, retryAfter: String?, status: Int = 503)
        case bodyOnly
        case headerOnlyNoBody(scope: String)
        case plain503
        case quota429
    }
    var busy: [Answer]
}

@MainActor private final class BusyStore: SecureMessageStorage {
    private var values: [String: Snapshot] = [:]
    func load(scope: StorageScope) throws -> Snapshot? { values[scope.environment + "\0" + scope.account] }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws { values[scope.environment + "\0" + scope.account] = snapshot }
}

@MainActor private final class BusyCredentials: MessageCredentialsProvider {
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? { "synthetic-only" }
}

private actor BusyExit: ClientTransport {
    private let script: BusyScript
    private let cid: String
    private(set) var posts: [Data] = []
    init(_ script: BusyScript, cid: String) { self.script = script; self.cid = cid }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let bytes: Data? = try await body.asyncMap { try await Data(collecting: $0, upTo: 16_384) }
        guard let bytes else { throw URLError(.badServerResponse) }
        defer { posts.append(bytes) }
        var response = HTTPResponse(status: .ok)
        response.headerFields[.contentType] = "application/json"
        if posts.count < script.busy.count {
            switch script.busy[posts.count] {
            case .header(let scope, let retryAfter, let status):
                response.status = .init(code: status)
                response.headerFields[LioBusyAdvice.header] = scope
                if let retryAfter { response.headerFields[.retryAfter] = retryAfter }
                return (response, HTTPBody(#"{"failure":"busy","retry_after":3,"busy":"\#(scope)"}"#))
            case .bodyOnly:
                response.status = .init(code: 503)
                return (response, HTTPBody(#"{"failure":"busy","retry_after":3,"busy":"server"}"#))
            case .headerOnlyNoBody(let scope):
                response.status = .init(code: 503)
                response.headerFields[.contentType] = "text/plain"
                response.headerFields[LioBusyAdvice.header] = scope
                return (response, HTTPBody("busy"))
            case .plain503:
                response.status = .init(code: 503)
                return (response, HTTPBody(#"{"failure":"unavailable"}"#))
            case .quota429:
                response.status = .init(code: 429)
                return (response, HTTPBody(#"{"failure":"quota"}"#))
            }
        }
        let fields = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
        let id = try #require(fields["message_id"] as? String)
        let receipt = "{\"version\":\"LIO-message-receipt.2\",\"message_id\":\"\(id)\",\"conversation_id\":\"\(cid)\"}"
        return (response, HTTPBody(receipt))
    }
}

private extension Optional {
    func asyncMap<T>(_ transform: (Wrapped) async throws -> T) async rethrows -> T? {
        guard let value = self else { return nil }
        return try await transform(value)
    }
}
