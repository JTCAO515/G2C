import CJMessageClient
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJMessageHTTP

/// Build 109 WS-3 — Closed `AnswerBlock.v2` Swift Inbound Validator, Dual-End Corpus Parity,
/// RFC 4122 UUIDv5 Identity, R11 Official-Exclusive Guard, Expiry Degradation & Timeline Negotiation.
@MainActor
struct LioV4AnswerBlockV2Tests {
    private nonisolated static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJMessageHTTPTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJMessageClient
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    private nonisolated static func loadSharedCorpus() throws -> (evalNow: Date, positive: [(String, Data)], negative: [(String, String, Data)]) {
        let url = repoRoot.appendingPathComponent("contracts/ui/AnswerBlock-v2.examples.json")
        let data = try Data(contentsOf: url)
        let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        let nowStr = try #require(doc["evaluation_now"] as? String)
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        let evalNow = try #require(formatter.date(from: nowStr))

        let rawPos = try #require(doc["positive"] as? [[String: Any]])
        let positive: [(String, Data)] = try rawPos.map { item in
            let name = try #require(item["name"] as? String)
            let batch = try #require(item["batch"] as? [String: Any])
            let bytes = try JSONSerialization.data(withJSONObject: batch, options: .sortedKeys)
            return (name, bytes)
        }

        let rawNeg = try #require(doc["negative"] as? [[String: Any]])
        let negative: [(String, String, Data)] = try rawNeg.map { item in
            let name = try #require(item["name"] as? String)
            let expectedCode = try #require(item["expected_code"] as? String)
            let batch = try #require(item["batch"] as? [String: Any])
            let bytes = try JSONSerialization.data(withJSONObject: batch, options: .sortedKeys)
            return (name, expectedCode, bytes)
        }

        return (evalNow, positive, negative)
    }

    @Test func sharedCrossStackCorpusMatchesPython100PercentOnAllPositiveAndNegativeCases() throws {
        let (evalNow, positive, negative) = try Self.loadSharedCorpus()
        #expect(positive.count >= 35)
        #expect(negative.count >= 31)

        var seenKinds = Set<String>()
        var seenTools = Set<LioV4AnswerBlockV2Tool>()

        for (name, bytes) in positive {
            let batch = try LioV4AnswerBlockV2Validator.decodeAndValidate(bytes, now: evalNow)
            #expect(batch.schema == "AnswerBlock.v2", "\(name)")
            for block in batch.blocks {
                seenKinds.insert(block.kindName)
                if case .toolActionStrip(let strip) = block {
                    for entry in strip.entries {
                        seenTools.insert(entry.tool)
                    }
                }
            }
        }

        // All 9 closed block kinds and all 22 registered tools must be decoded and verified.
        #expect(seenKinds == [
            "prose", "place_card", "place_carousel", "trip_draft_card", "trip_diff_card",
            "tool_action_strip", "inline_widget", "verified_link_card", "commerce_action_card",
        ])
        #expect(seenTools.count == 22)
        #expect(seenTools == Set(LioV4AnswerBlockV2Tool.allCases))

        // Every single invalid counterexample MUST be rejected with the exact same canonical error code as Python!
        for (name, expectedCode, bytes) in negative {
            do {
                _ = try LioV4AnswerBlockV2Validator.decodeAndValidate(bytes, now: evalNow)
                Issue.record("Negative case '\(name)' was unexpectedly accepted by Swift validator!")
            } catch let error as LioV4AnswerBlockV2ValidationError {
                #expect(error.code.rawValue == expectedCode, "Mismatch on '\(name)': expected \(expectedCode), got \(error.code.rawValue)")
            } catch {
                Issue.record("Unexpected error type on '\(name)': \(error)")
            }
        }
    }

    @Test func deterministicUUIDv5IdentityMatchesPythonAndGuardsAll10OfficialExclusiveAttractions() throws {
        // Verify deterministic UUIDv5 values match Python's generated corpus for pl_bj_gugong.
        let (evalNow, positive, _) = try Self.loadSharedCorpus()
        let placeCardEntry = try #require(positive.first(where: { $0.0 == "verified_place_card" }))
        let batch = try LioV4AnswerBlockV2Validator.decodeAndValidate(placeCardEntry.1, now: evalNow)
        guard case .placeCard(let card) = batch.blocks.first else {
            Issue.record("Expected place_card block")
            return
        }
        #expect(card.place.placeRef == LioV4AnswerBlockV2Identity.placeRef(forPlaceID: "pl_bj_gugong"))
        #expect(card.place.media.first?.assetRef == LioV4AnswerBlockV2Identity.placeThumbAssetRef(
            placeID: "pl_bj_gugong",
            jpgFilename: "pl_bj_gugong_thumb.jpg"
        ))
        #expect(card.place.media.first?.creditRef == LioV4AnswerBlockV2Identity.placeThumbCreditRef(
            placeID: "pl_bj_gugong",
            label: "illustration"
        ))

        // All 10 official-exclusive attractions must be rejected on commerce_action_card.
        #expect(LioV4AnswerBlockV2Identity.officialExclusiveVenueIDs.count == 10)
        for venueID in LioV4AnswerBlockV2Identity.officialExclusiveVenueIDs {
            let targetRef = LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: venueID)
            let payload: [String: Any] = [
                "schema": "AnswerBlock.v2",
                "batch_id": "00000000-0000-0000-0000-000000000001",
                "view_ref": "00000000-0000-0000-0000-000000000002",
                "revision": 1,
                "risk": "R3",
                "release": "verified_batch",
                "blocks": [[
                    "kind": "commerce_action_card",
                    "block_id": "00000000-0000-0000-0000-000000000072",
                    "category": "local_service",
                    "offer_ref": "00000000-0000-0000-0000-000000000011",
                    "target_ref": targetRef,
                    "partner": true,
                    "seller": "第三方代抢",
                    "mor": "代理方",
                    "cancellation_ref": "00000000-0000-0000-0000-000000000013",
                    "suitability": "unknown",
                    "expires_at": "2099-12-31T23:59:59Z",
                    "action": "review_partner",
                    "policy_ref": "00000000-0000-0000-0000-000000000513",
                ]],
                "projection_id": "00000000-0000-0000-0000-000000000500",
                "authority_ref": "00000000-0000-0000-0000-000000000501",
            ]
            let bytes = try JSONSerialization.data(withJSONObject: payload)
            do {
                _ = try LioV4AnswerBlockV2Validator.decodeAndValidate(bytes, now: evalNow)
                Issue.record("Official-exclusive venue \(venueID) was accepted as commerce_action_card")
            } catch let err as LioV4AnswerBlockV2ValidationError {
                #expect(err.code == .officialExclusiveCommerceForbidden)
            }
        }
    }

    @Test func expiredCommerceAndWidgetDegradeExplicitlyWithoutShowingStalePrices() throws {
        let (evalNow, _, negative) = try Self.loadSharedCorpus()
        let expiredCommerce = try #require(negative.first(where: { $0.0 == "expired_commerce_offer" }))
        let expiredWidget = try #require(negative.first(where: { $0.0 == "expired_widget" }))

        let degradedCommerce = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
            expiredCommerce.2, now: evalNow, isChinese: true
        )
        #expect(degradedCommerce.blocks.count == 1)
        if case .prose(let prose) = degradedCommerce.blocks[0] {
            #expect(prose.plainText.contains("已过期"))
            #expect(prose.plainText.contains("旧价格"))
        } else {
            Issue.record("Expected expired commerce card to degrade into explicit expiry prose")
        }

        let degradedWidget = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
            expiredWidget.2, now: evalNow, isChinese: false
        )
        #expect(degradedWidget.blocks.count == 1)
        if case .prose(let prose) = degradedWidget.blocks[0] {
            #expect(prose.plainText.lowercased().contains("expired"))
        } else {
            Issue.record("Expected expired widget to degrade into explicit expiry prose")
        }

        // Non-expiry violations (e.g. raw_url) are STILL rejected even in degrading mode!
        let rawURL = try #require(negative.first(where: { $0.0 == "raw_url_http" }))
        #expect(throws: LioV4AnswerBlockV2ValidationError.self) {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(rawURL.2, now: evalNow)
        }
    }

    @Test func timelineNegotiatesAnswerBlockV2DecodesRichPayloadAndDegradesSmoothlyOn400() async throws {
        let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"
        let batchJSON = """
        {
          "schema":"AnswerBlock.v2",
          "batch_id":"00000000-0000-0000-0000-000000000001",
          "view_ref":"00000000-0000-0000-0000-000000000002",
          "revision":1,
          "risk":"R1",
          "release":"progressive",
          "blocks":[
            {"kind":"prose","block_id":"00000000-0000-0000-0000-000000000010","runs":[{"type":"text","text":"欢迎来到北京。"}]},
            {"kind":"tool_action_strip","block_id":"00000000-0000-0000-0000-000000000011","entries":[{"tool":"metro-guide","parameters_ref":null}]}
          ],
          "projection_id":"00000000-0000-0000-0000-000000000500",
          "authority_ref":"00000000-0000-0000-0000-000000000501"
        }
        """
        let pageJSON = """
        {
          "version":"LIO-timeline.2",
          "conversation_id":"\(conversation)",
          "next_before":null,
          "messages":[{
            "message_id":"m-v2-1",
            "text":"北京怎么坐地铁",
            "answer":"欢迎来到北京。",
            "status":"completed",
            "sources":[],
            "rich":{"version":"AnswerBlock.v2","answer_block_v2":\(batchJSON)}
          }]
        }
        """
        let page = try LioTimelineWire.decodePage(Data(pageJSON.utf8), for: conversation, version: .v2)
        let msg = try #require(page.messages.first)
        #expect(msg.rich?.answerBlockV2?.blocks.count == 2)
        #expect(msg.rich?.answerBlockV2?.proseSummary == "欢迎来到北京。")

        // Negotiation fallback test when an older server returns 400 to AnswerBlock.v2.
        let exit = AnswerBlockV2NegotiationExit(refused: ["AnswerBlock.v2"])
        let scope = try StorageScope(environment: "ws3-test", account: "ws3-owner")
        let recovery = MessageRecovery(storage: AnswerBlockV2MemoryStore())
        let lease = try recovery.activate(scope)
        let endpoint = try MessageEndpoint(
            url: #require(URL(string: "https://synthetic.invalid")),
            maximumRequestBytes: 16_384,
            maximumResponseBytes: 4_500_000
        )
        let transport = try NoRedirectTransport(
            interceptedTransport: exit,
            messageEndpoint: endpoint,
            validateMessage: {},
            lio: true
        )
        let client = LioTimelineHTTP(scope: scope, lease: lease, credentials: AnswerBlockV2Creds(), transport: transport)
        _ = try await client.timeline(
            conversationID: nil,
            version: .v2,
            declaresAnswerLayout: true,
            declaresAnswerRich: true,
            declaresAnswerShow: true,
            declaresAnswerBlockV2: true
        )
        #expect(await exit.accepts == ["AnswerBlock.v2", "LIO-answer-rich.2"])
    }

    @Test func v4TurnMetricsRecognizeAnswerBlockV2ProseAndCardsWhileRejectingToolStripOnly() throws {
        var metrics = LioV4TurnMetrics(sentMonoMs: 100.0)
        let toolsOnlyEvent = try LioV4TurnWireEvent(
            turnId: "t1",
            seq: 1,
            eventType: .verifiedBlock,
            payload: [
                "schema": .string("AnswerBlock.v2"),
                "blocks": .array([
                    .object([
                        "kind": .string("tool_action_strip"),
                        "block_id": .string("00000000-0000-0000-0000-000000000010"),
                        "entries": .array([.object(["tool": .string("metro-guide"), "parameters_ref": .null])]),
                    ])
                ]),
            ]
        )
        metrics.recordAppliedEvent(toolsOnlyEvent, atMonoMs: 150.0)
        #expect(metrics.tUsefulMs == nil)
        #expect(metrics.tTextMs == nil)

        let proseEvent = try LioV4TurnWireEvent(
            turnId: "t1",
            seq: 2,
            eventType: .verifiedBlock,
            payload: [
                "schema": .string("AnswerBlock.v2"),
                "blocks": .array([
                    .object([
                        "kind": .string("prose"),
                        "block_id": .string("00000000-0000-0000-0000-000000000011"),
                        "runs": .array([.object(["type": .string("text"), "text": .string("顺德早茶推荐")])]),
                    ])
                ]),
            ]
        )
        metrics.recordAppliedEvent(proseEvent, atMonoMs: 220.0)
        #expect(metrics.tUsefulMs == 120.0)
        #expect(metrics.tTextMs == 120.0)
    }
}

@MainActor private final class AnswerBlockV2Creds: MessageCredentialsProvider {
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? { "synthetic-ws3" }
}

@MainActor private final class AnswerBlockV2MemoryStore: SecureMessageStorage {
    func load(scope: StorageScope) throws -> Snapshot? { nil }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws {}
}

private actor AnswerBlockV2NegotiationExit: ClientTransport {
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
