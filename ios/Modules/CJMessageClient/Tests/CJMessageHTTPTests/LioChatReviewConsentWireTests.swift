import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJMessageHTTP

/// #2790: the App's side of `LIO-chat-review-consent.1` (`contracts/message/LIO-CHAT-REVIEW-CONSENT-V1.md`).
@MainActor
struct LioChatReviewConsentWireTests {
    private func request(_ state: LioChatReviewConsentWire.State = .granted, id: String = "mc-7f3a") throws -> LioChatReviewConsentWire.Request {
        try #require(LioChatReviewConsentWire.Request(state: state, textVersion: "chat-review-2026-12", requestID: id))
    }

    @Test func theBodyHasExactlyTheContractsFields() throws {
        let object = try #require(JSONSerialization.jsonObject(with: request().originalUTF8) as? [String: String])
        #expect(object == ["version": "LIO-chat-review-consent.1", "state": "granted",
                           "consent_text_version": "chat-review-2026-12", "request_id": "mc-7f3a"])
        let withdrawn = try #require(JSONSerialization.jsonObject(with: request(.withdrawn).originalUTF8) as? [String: String])
        #expect(withdrawn["state"] == "withdrawn")
    }

    @Test func aRetryIsTheSameBytes() throws {
        #expect(try request().originalUTF8 == request().originalUTF8)
    }

    @Test func idsAndVersionsFollowTheContractsCharacterSetAndLengths() {
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "consent-2026-11", requestID: "c-7f3a") != nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "a.b:c_d-1", requestID: "A") != nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "", requestID: "x") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "v", requestID: "") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "has space", requestID: "x") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "v", requestID: "a/b") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "v", requestID: "é") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: String(repeating: "a", count: 64), requestID: "x") != nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: String(repeating: "a", count: 65), requestID: "x") == nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "v", requestID: String(repeating: "a", count: 128)) != nil)
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: "v", requestID: String(repeating: "a", count: 129)) == nil)
    }

    @Test func aReceiptIsReadForBothAnswersAndNeverChoosesForTheTraveller() throws {
        let granted = try LioChatReviewConsentWire.decodeReceipt(Data("""
            {"version":"LIO-chat-review-consent.1","state":"granted","recorded":true,
             "consent_text_version":"chat-review-2026-12","changed_at":"2026-11-27T01:02:03.456+00:00"}
            """.utf8))
        #expect(granted == .init(state: .granted, recorded: true, textVersion: "chat-review-2026-12"))
        // An account that has never chosen reads as withdrawn and not recorded.
        let never = try LioChatReviewConsentWire.decodeReceipt(Data("""
            {"version":"LIO-chat-review-consent.1","state":"withdrawn","recorded":false,"consent_text_version":null,"changed_at":null}
            """.utf8))
        #expect(never == .init(state: .withdrawn, recorded: false, textVersion: nil))
        // A PUT answer without `recorded` is a state that was just written.
        let put = try LioChatReviewConsentWire.decodeReceipt(Data(#"{"version":"LIO-chat-review-consent.1","state":"withdrawn"}"#.utf8))
        #expect(put == .init(state: .withdrawn, recorded: true, textVersion: nil))
    }

    @Test(arguments: [
        #"{"version":"LIO-chat-review-consent.2","state":"granted"}"#,
        #"{"version":"LIO-chat-review-consent.1","state":"maybe"}"#,
        #"{"version":"LIO-chat-review-consent.1"}"#,
        #"{"version":"LIO-memory-consent.1","state":"granted"}"#,
        #"{"version":"LIO-chat-review-consent.1","state":"granted","consent_text_version":"has space"}"#,
        #"{"state":"granted"}"#,
        #"{"version":"LIO-chat-review-consent.1","state":"granted","state":"withdrawn"}"#,
        "not json", "[]"
    ]) func aReceiptThatIsNotTheContractsIsRejected(body: String) {
        #expect(throws: (any Error).self) { try LioChatReviewConsentWire.decodeReceipt(Data(body.utf8)) }
    }

    @Test func putAndGetUseTheirOneRouteWithNoQueryAndTheSameBodyOnRetry() async throws {
        let exit = ChatReviewConsentExit()
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://synthetic.invalid")),
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 4_500_000)
        let transport = try NoRedirectTransport(interceptedTransport: exit, messageEndpoint: endpoint,
                                                validateMessage: {}, lio: true)
        let action = try request()
        _ = try await transport.sendLioChatReviewConsent(action, bearer: "fixture")
        _ = try await transport.sendLioChatReviewConsent(action, bearer: "fixture")
        _ = try await transport.readLioChatReviewConsent(bearer: "fixture")
        let calls = await exit.calls
        #expect(calls.map(\.method) == [.put, .put, .get])
        #expect(calls.map(\.path) == ["/v1/lio/chat-review/consent", "/v1/lio/chat-review/consent", "/v1/lio/chat-review/consent"])
        let bytes = try action.originalUTF8
        #expect(calls.map(\.body) == [bytes, bytes, nil], "\(calls.map { $0.body.map { String(decoding: $0, as: UTF8.self) } ?? "nil" })")
        #expect(calls.map(\.contentType) == ["application/octet-stream", "application/octet-stream", nil])
    }
}

private actor ChatReviewConsentExit: ClientTransport {
    struct Call: Sendable {
        let method: HTTPRequest.Method
        let path: String?
        let body: Data?
        let contentType: String?
    }

    private(set) var calls: [Call] = []

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let bytes = if let body { try await Data(collecting: body, upTo: 16_384) } else { nil as Data? }
        calls.append(Call(method: request.method, path: request.path, body: bytes,
                          contentType: request.headerFields[.contentType]))
        return (HTTPResponse(status: .ok), HTTPBody("{}"))
    }
}
