import CJMessageClient
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJMessageHTTP

/// #2836: `rich.show` (LIO-answer-rich.2) on the v2 timeline, with the contract's own examples.
@MainActor
struct LioShowCardsWireTests {
    private let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"

    private func decoded(rich: String, status: String = "completed", answer: String = "可以问问身边的人。") throws -> LioTimelineWire.Message {
        let answerJSON = String(decoding: try JSONEncoder().encode(answer), as: UTF8.self)
        let page = """
            {"version":"LIO-timeline.2","conversation_id":"\(conversation)","next_before":null,
            "messages":[{"message_id":"m1","text":"Q","answer":\(answerJSON),"status":"\(status)","sources":[],"rich":\(rich)}]}
            """
        return try #require(try LioTimelineWire.decodePage(Data(page.utf8), for: conversation, version: .v2).messages.first)
    }

    private func validExamples() throws -> [(name: String, rich: String, cards: Int)] {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 { root.deleteLastPathComponent() }
        let data = try Data(contentsOf: root.appendingPathComponent("contracts/message/lio-answer-rich-examples.2.json"))
        let object = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        return try #require(object["valid"] as? [[String: Any]]).map { example in
            let rich = try #require(example["rich"] as? [String: Any])
            let cards = ((rich["show"] as? [String: Any])?["cards"] as? [Any])?.count ?? 0
            return (try #require(example["name"] as? String),
                    String(decoding: try JSONSerialization.data(withJSONObject: rich), as: UTF8.self), cards)
        }
    }

    @Test func rich2IsReadWithEveryCardOfTheContractsExamples() throws {
        let examples = try validExamples()
        #expect(examples.contains { $0.cards == 4 })
        for example in examples {
            let message = try decoded(rich: example.rich)
            #expect(message.rich?.show.count ?? 0 == example.cards, "\(example.name)")
        }
    }

    @Test func showIsReadOnlyUnderRich2AndItsCatalogueVersion() throws {
        let card = #"{"kind":"steps","steps":["坐地铁","出站"]}"#
        func show(_ rich: String, _ catalogue: String) -> String {
            #"{"version":"\#(rich)","show":{"version":"\#(catalogue)","cards":[\#(card)]}}"#
        }
        #expect(try decoded(rich: show("LIO-answer-rich.2", "cards.1")).rich?.show.count == 1)
        #expect(try decoded(rich: show("LIO-answer-rich.1", "cards.1")).rich == nil)
        #expect(try decoded(rich: show("LIO-answer-rich.2", "cards.2")).rich == nil)
        #expect(try decoded(rich: show("LIO-answer-rich.2", "cards.1"), status: "answering").rich == nil)
        #expect(try decoded(rich: show("LIO-answer-rich.2", "cards.1"), answer: "").rich == nil)
        // A broken `show` leaves the other parts of `rich` in place.
        let broken = #"{"version":"LIO-answer-rich.2","show":"x","memory":{"prompt":"consent"}}"#
        #expect(try decoded(rich: broken).rich?.memoryPrompt == true)
    }

    @Test(arguments: [false, true])
    func aServerThatRefusesRich2IsReadAgainWithRich1ThenFollowups(refusesRich1: Bool) async throws {
        let exit = ShowExit(refused: refusesRich1 ? ["LIO-answer-rich.2", "LIO-answer-rich.1"] : ["LIO-answer-rich.2"])
        let scope = try StorageScope(environment: "synthetic-show", account: "synthetic-owner")
        let recovery = MessageRecovery(storage: ShowStore())
        let lease = try recovery.activate(scope)
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://synthetic.invalid")),
                                           maximumRequestBytes: 16_384, maximumResponseBytes: 4_500_000)
        let transport = try NoRedirectTransport(interceptedTransport: exit, messageEndpoint: endpoint,
                                                validateMessage: {}, lio: true)
        let client = LioTimelineHTTP(scope: scope, lease: lease, credentials: ShowCredentials(), transport: transport)
        for _ in 0..<2 {
            _ = try await client.timeline(conversationID: nil, version: .v2, declaresAnswerRich: true,
                                          declaresAnswerShow: true)
        }
        let asked = await exit.accepts
        #expect(asked == (refusesRich1
            ? ["LIO-answer-rich.2", "LIO-answer-rich.1", "LIO-answer-followups.1", "LIO-answer-followups.1"]
            : ["LIO-answer-rich.2", "LIO-answer-rich.1", "LIO-answer-rich.1"]))
    }
}

@MainActor private final class ShowCredentials: MessageCredentialsProvider {
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? { "synthetic-only" }
}

@MainActor private final class ShowStore: SecureMessageStorage {
    func load(scope: StorageScope) throws -> Snapshot? { nil }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws {}
}

private actor ShowExit: ClientTransport {
    private(set) var accepts: [String] = []
    let refused: Set<String>
    init(refused: Set<String>) { self.refused = refused }

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws -> (HTTPResponse, HTTPBody?) {
        let value = (request.path ?? "").components(separatedBy: "accepts=").dropFirst().first ?? ""
        accepts.append(value)
        var response = HTTPResponse(status: refused.contains(value) ? .badRequest : .ok)
        response.headerFields[.contentType] = "application/json"
        if refused.contains(value) { return (response, HTTPBody("{}")) }
        return (response, HTTPBody(#"{"version":"LIO-timeline.2","conversation_id":null,"messages":[],"next_before":null}"#))
    }
}
