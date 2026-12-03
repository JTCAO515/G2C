import CJMessageClient
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJMessageHTTP

/// LIO-timeline-status.1 (client): the strict decoder, the route, and what the probe does with each status.
struct LioTimelineStatusWireTests {
    private static let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"

    private func decode(_ json: String, for expected: String? = nil) throws -> LioTimelineStatusWire.Status {
        try LioTimelineStatusWire.decode(Data(json.utf8), for: expected)
    }

    private func reply(version: String = "LIO-timeline-status.1", conversation: String = conversation,
                       message: String = "first-question", position: String = "3", revision: String = "17",
                       settled: String = "false") -> String {
        """
        {"version":"\(version)","conversation_id":"\(conversation)",
         "latest":{"message_id":"\(message)","position":\(position),"revision":\(revision),"settled":\(settled)}}
        """
    }

    @Test func theContractsExampleDecodes() throws {
        let status = try decode(reply(), for: Self.conversation)
        #expect(status.conversationID == Self.conversation)
        #expect(status.latest == .init(messageID: "first-question", position: 3, revision: 17, settled: false))
        #expect(try decode(reply(settled: "true")).latest?.settled == true)
    }

    @Test func beforeTheFirstMessageBothAreNullOrAbsent() throws {
        #expect(try decode(#"{"version":"LIO-timeline-status.1","conversation_id":null,"latest":null}"#)
                == .init(conversationID: nil, latest: nil))
        #expect(try decode(#"{"version":"LIO-timeline-status.1"}"#) == .init(conversationID: nil, latest: nil),
                "a missing latest is nil")
        // An existing conversation that was asked for by id may still be empty.
        #expect(try decode(#"{"version":"LIO-timeline-status.1","conversation_id":null,"latest":null}"#,
                           for: Self.conversation).latest == nil)
    }

    @Test func unknownFieldsAreIgnored() throws {
        let json = """
            {"version":"LIO-timeline-status.1","extra":[1,2],"conversation_id":"\(Self.conversation)",
             "latest":{"message_id":"m","position":0,"revision":0,"settled":false,"later":"field"}}
            """
        #expect(try decode(json).latest == .init(messageID: "m", position: 0, revision: 0, settled: false))
    }

    @Test(arguments: [
        #"{"version":"LIO-timeline-status.2","conversation_id":null,"latest":null}"#,
        #"{"version":"LIO-timeline.1","conversation_id":null,"latest":null}"#,
        #"{"conversation_id":null,"latest":null}"#,
        #"{"version":null,"conversation_id":null,"latest":null}"#,
        "", "{}", "[]", "null", #""LIO-timeline-status.1""#, #"{"version":"LIO-timeline-status.1""#,
    ])
    func aBadOrMissingVersionIsADamagedReply(json: String) {
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(json) }
    }

    @Test(arguments: [
        // a field missing
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"position":1,"revision":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","revision":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":1,"revision":1}}"#,
        // a field of the wrong type
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":7,"position":1,"revision":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":"1","revision":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":1,"revision":1.5,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":1,"revision":1,"settled":"yes"}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":{"message_id":"m","position":1,"revision":1,"settled":1}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":[]}"#,
        // one of the pair without the other
        #"{"version":"LIO-timeline-status.1","conversation_id":null,"latest":{"message_id":"m","position":1,"revision":1,"settled":false}}"#,
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-0123456789abcdef0123456789abcdef","latest":null}"#,
        // a conversation that is not one
        #"{"version":"LIO-timeline-status.1","conversation_id":"lio-dialogue-XYZ","latest":{"message_id":"m","position":1,"revision":1,"settled":false}}"#,
        // duplicate keys
        #"{"version":"LIO-timeline-status.1","version":"LIO-timeline-status.1","conversation_id":null,"latest":null}"#,
    ])
    func aMissingOrWrongTypedFieldIsADamagedReply(json: String) {
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(json) }
    }

    @Test(arguments: ["-1", "1000000001", "9223372036854775807", "9223372036854775808", "99999999999999999999", "-0.5"])
    func aCounterOutOfRangeIsADamagedReply(counter: String) {
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(position: counter)) }
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(revision: counter)) }
    }

    @Test func theCountersBoundsThemselvesAreAccepted() throws {
        #expect(try decode(reply(position: "0", revision: "0")).latest?.revision == 0)
        #expect(try decode(reply(position: "1000000000", revision: "1000000000")).latest?.position == 1_000_000_000)
    }

    @Test func aMessageIDIsBoundedAndNotBlank() throws {
        #expect(try decode(reply(message: String(repeating: "a", count: 256))).latest?.messageID.count == 256)
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(message: String(repeating: "a", count: 257))) }
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(message: "")) }
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(message: "   ")) }
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(message: "a\\u0000b")) }
    }

    @Test func aReplyForAnotherConversationThanTheOneAskedIsDamaged() {
        let other = "lio-dialogue-fedcba9876543210fedcba9876543210"
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(reply(conversation: other), for: Self.conversation) }
        #expect(throws: Never.self) { try decode(reply(conversation: other)) }
    }

    @Test func aReplyOverTheSizeBoundIsDamagedWhateverItSays() {
        let padded = reply() + String(repeating: " ", count: LioTimelineStatusWire.maximumBytes)
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(padded) }
        let huge = reply(message: String(repeating: "a", count: 300_000))
        #expect(throws: MessageHTTPFailure.invalidResponse) { try decode(huge) }
    }

    @Test func garbageNeverCrashes() {
        for bytes in [Data(), Data([0xFF, 0xFE, 0x00]), Data(repeating: 0x7B, count: 5_000), Data("{".utf8),
                      Data(String(repeating: "[", count: 100_000).utf8)] {
            #expect(throws: (any Error).self) { try LioTimelineStatusWire.decode(bytes) }
        }
    }
}

@MainActor private final class StatusStore: SecureMessageStorage {
    func load(scope: StorageScope) throws -> Snapshot? { nil }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws {}
}

@MainActor private final class StatusCredentials: MessageCredentialsProvider {
    var token: String?
    init(_ token: String? = "synthetic-bearer") { self.token = token }
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? { token }
}

private actor StatusServer: ClientTransport {
    struct Call: Sendable, Equatable {
        let method: HTTPRequest.Method
        let path: String?
        let authorization: String?
        let hadBody: Bool
        let operation: String
    }
    private(set) var calls: [Call] = []
    var status: Int
    var body: String
    var contentType: String?

    init(status: Int = 200, body: String, contentType: String? = "application/json") {
        self.status = status
        self.body = body
        self.contentType = contentType
    }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        calls.append(Call(method: request.method, path: request.path, authorization: request.headerFields[.authorization],
                          hadBody: body != nil, operation: operationID))
        var response = HTTPResponse(status: .init(code: status))
        if let contentType { response.headerFields[.contentType] = contentType }
        return (response, HTTPBody(self.body))
    }
}

@MainActor
struct LioTimelineStatusClientTests {
    private static let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"
    private static let ok = """
        {"version":"LIO-timeline-status.1","conversation_id":"\(conversation)",
         "latest":{"message_id":"m1","position":2,"revision":5,"settled":false}}
        """

    private func client(_ server: StatusServer, credentials: StatusCredentials = StatusCredentials(),
                        validate: @escaping @MainActor @Sendable () throws -> Void = {}) throws -> LioTimelineHTTP {
        let scope = try StorageScope(environment: "synthetic-status", account: "synthetic-owner")
        let recovery = MessageRecovery(storage: StatusStore())
        let lease = try recovery.activate(scope)
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://synthetic.invalid")),
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 4_500_000)
        let transport = try NoRedirectTransport(interceptedTransport: server, messageEndpoint: endpoint,
                                                validateMessage: validate, lio: true)
        return LioTimelineHTTP(scope: scope, lease: lease, credentials: credentials, transport: transport)
    }

    @Test func itAsksTheStatusRouteWithTheSameBearerAndNothingElse() async throws {
        let server = StatusServer(body: Self.ok)
        let http = try client(server)
        let status = try await http.timelineStatus(conversationID: Self.conversation)
        _ = try await http.timelineStatus()
        #expect(status.latest == .init(messageID: "m1", position: 2, revision: 5, settled: false))
        let calls = await server.calls
        #expect(calls.map(\.path) == ["/v4/lio/timeline/status?conversation_id=\(Self.conversation)", "/v4/lio/timeline/status"])
        #expect(calls.map(\.method) == [.get, .get])
        #expect(calls.map(\.authorization) == ["Bearer synthetic-bearer", "Bearer synthetic-bearer"])
        #expect(calls.map(\.hadBody) == [false, false])
        #expect(http.lastObservation == nil, "a probe records nothing a person's problem note could pick up")
    }

    @Test func aMalformedConversationIDMakesNoRequest() async throws {
        let server = StatusServer(body: Self.ok)
        let http = try client(server)
        await #expect(throws: MessageHTTPFailure.invalidConfiguration) { _ = try await http.timelineStatus(conversationID: "nope") }
        #expect(await server.calls.isEmpty)
    }

    @Test func noBearerMakesNoRequest() async throws {
        let server = StatusServer(body: Self.ok)
        let http = try client(server, credentials: StatusCredentials(nil))
        await #expect(throws: MessageHTTPFailure.credentialsUnavailable) { _ = try await http.timelineStatus() }
        #expect(await server.calls.isEmpty)
    }

    @Test func aRevokedSessionMakesNoRequest() async throws {
        let server = StatusServer(body: Self.ok)
        let http = try client(server, validate: { throw RecoveryError.inactive })
        await #expect(throws: RecoveryError.inactive) { _ = try await http.timelineStatus() }
        #expect(await server.calls.isEmpty)
    }

    @Test(arguments: [(404, LioTimelineStatusFailure.unavailable), (429, .rateLimited), (401, .sessionInvalid), (403, .sessionInvalid)])
    func eachStatusTheProbeActsOnIsTold(status: Int, expected: LioTimelineStatusFailure) async throws {
        let bodies = [404: #"{"failure":"unavailable"}"#, 429: #"{"failure":"quota"}"#, 401: #"{"failure":"unavailable"}"#, 403: "{}"]
        let http = try client(StatusServer(status: status, body: bodies[status] ?? "{}"))
        await #expect(throws: expected) { _ = try await http.timelineStatus() }
    }

    @Test func aMissingRouteOfAnOlderServerIsAlsoUnavailable() async throws {
        let http = try client(StatusServer(status: 404, body: #"{"detail":"Not Found"}"#, contentType: "text/plain"))
        await #expect(throws: LioTimelineStatusFailure.unavailable) { _ = try await http.timelineStatus() }
    }

    @Test(arguments: [400, 500, 502, 503, 204, 202])
    func anyOtherStatusIsADamagedAnswerNotATypedOne(status: Int) async throws {
        let http = try client(StatusServer(status: status, body: #"{"failure":"unavailable"}"#))
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await http.timelineStatus() }
    }

    @Test func aRedirectIsRefused() async throws {
        let http = try client(StatusServer(status: 302, body: "{}"))
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await http.timelineStatus() }
    }

    @Test func a200ThatIsNotJSONOrNotTheContractIsDamaged() async throws {
        let wrongType = try client(StatusServer(body: Self.ok, contentType: "text/html"))
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await wrongType.timelineStatus() }
        let noType = try client(StatusServer(body: Self.ok, contentType: nil))
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await noType.timelineStatus() }
        let wrongVersion = try client(StatusServer(body: Self.ok.replacingOccurrences(of: "status.1", with: "status.9")))
        await #expect(throws: MessageHTTPFailure.invalidResponse) { _ = try await wrongVersion.timelineStatus() }
        let other = try client(StatusServer(body: Self.ok.replacingOccurrences(of: "0123456789abcdef0123456789abcdef",
                                                                              with: "fedcba9876543210fedcba9876543210")))
        await #expect(throws: MessageHTTPFailure.invalidResponse) {
            _ = try await other.timelineStatus(conversationID: Self.conversation)
        }
    }
}
