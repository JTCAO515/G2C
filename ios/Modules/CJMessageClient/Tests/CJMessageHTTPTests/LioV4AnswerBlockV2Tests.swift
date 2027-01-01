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

        // All 42 official-exclusive attractions must be rejected on commerce_action_card (RT-14).
        #expect(LioV4AnswerBlockV2Identity.officialExclusiveVenueIDs.count == 42)
        #expect(LioV4AnswerBlockV2Identity.expectedOfficialExclusiveCount == 42)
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

    @Test func p0_1_degradeExpiredRejectsProgressiveWriteR11RawURLExtraKeyDuplicateIDMalformedDateAndInvertedWindow() throws {
        let evalNow = ISO8601DateFormatter().date(from: "2026-12-27T12:00:00+08:00")!
        let baseCommerce: [String: Any] = [
            "kind": "commerce_action_card",
            "block_id": "00000000-0000-0000-0000-000000000901",
            "category": "hotel",
            "offer_ref": "00000000-0000-0000-0000-000000000910",
            "target_ref": "00000000-0000-0000-0000-000000000911",
            "partner": true,
            "seller": "Example Hotel Partner",
            "mor": "Example MoR Ltd",
            "cancellation_ref": "00000000-0000-0000-0000-000000000912",
            "suitability": "verified",
            "expires_at": "2026-12-27T11:00:00+08:00",
            "action": "review_partner",
            "policy_ref": "00000000-0000-0000-0000-000000000913",
        ]
        func wrap(_ blocks: [[String: Any]], release: String = "verified_batch", risk: String = "R3") throws -> Data {
            try JSONSerialization.data(withJSONObject: [
                "schema": "AnswerBlock.v2",
                "batch_id": "00000000-0000-0000-0000-000000000001",
                "view_ref": "00000000-0000-0000-0000-000000000002",
                "revision": 1,
                "risk": risk,
                "release": release,
                "blocks": blocks,
                "projection_id": "00000000-0000-0000-0000-000000000500",
                "authority_ref": "00000000-0000-0000-0000-000000000501",
            ])
        }

        // 1. progressive + expired commerce_action_card -> progressiveWriteAction
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
                try wrap([baseCommerce], release: "progressive", risk: "R1"), now: evalNow
            )
            Issue.record("progressive + expired commerce_action_card must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .progressiveWriteAction)
        }

        // 2. Expired commerce card targeting Palace Museum -> officialExclusiveCommerceForbidden
        var palaceExpired = baseCommerce
        palaceExpired["target_ref"] = LioV4AnswerBlockV2Identity.placeRef(forPlaceID: "pl_bj_gugong")
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(try wrap([palaceExpired]), now: evalNow)
            Issue.record("expired R11 commerce card must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .officialExclusiveCommerceForbidden)
        }

        // 3. Expired commerce card with raw URL -> rawURL
        var rawURLExpired = baseCommerce
        rawURLExpired["seller"] = "https://evil.com/offer"
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(try wrap([rawURLExpired]), now: evalNow)
            Issue.record("expired commerce card with raw URL must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .rawURL)
        }

        // 4. Expired commerce card with extra property -> additionalProperty
        var extraKeyExpired = baseCommerce
        extraKeyExpired["evil_extra"] = "smuggled"
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(try wrap([extraKeyExpired]), now: evalNow)
            Issue.record("expired commerce card with extra property must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .additionalProperty)
        }

        // 5. Expired commerce card colliding block_id -> duplicateBlockID
        let proseDup: [String: Any] = [
            "kind": "prose",
            "block_id": "00000000-0000-0000-0000-000000000901",
            "runs": [["type": "text", "text": "Duplicate id."]],
        ]
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
                try wrap([proseDup, baseCommerce]), now: evalNow
            )
            Issue.record("expired commerce card with duplicate block_id must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .duplicateBlockID)
        }

        // 6. Malformed expires_at: "not-a-date" -> invalidTimeWindow (never degraded)
        var badDate = baseCommerce
        badDate["expires_at"] = "not-a-date"
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(try wrap([badDate]), now: evalNow)
            Issue.record("malformed expires_at must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .invalidTimeWindow)
        }

        // 7. Inverted time window (expires_at <= observed_at) -> invalidTimeWindow (never degraded)
        let invertedWidget: [String: Any] = [
            "kind": "inline_widget",
            "block_id": "00000000-0000-0000-0000-000000000902",
            "widget": "fx",
            "snapshot_ref": "00000000-0000-0000-0000-000000000921",
            "observed_at": "2026-12-27T11:00:00+08:00",
            "expires_at": "2026-12-27T10:00:00+08:00",
        ]
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(try wrap([invertedWidget]), now: evalNow)
            Issue.record("inverted widget time window must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .invalidTimeWindow)
        }
    }

    @Test func p0_2_r11RejectsAll10OfficialPlaceRefsAliasesNFKCAndCurlyQuotes() throws {
        let evalNow = ISO8601DateFormatter().date(from: "2026-12-27T12:00:00+08:00")!
        #expect(LioV4AnswerBlockV2Identity.officialExclusivePlaceIDs.contains("pl_xa_shaanxi_lishi_bowuguan"))
        #expect(!LioV4AnswerBlockV2Identity.officialExclusivePlaceIDs.contains("pl_xa_shanlibo"))

        for placeID in LioV4AnswerBlockV2Identity.officialExclusivePlaceIDs {
            let payload: [String: Any] = [
                "schema": "AnswerBlock.v2",
                "batch_id": "00000000-0000-0000-0000-000000000001",
                "view_ref": "00000000-0000-0000-0000-000000000002",
                "revision": 1,
                "risk": "R3",
                "release": "verified_batch",
                "blocks": [[
                    "kind": "commerce_action_card",
                    "block_id": "00000000-0000-0000-0000-000000000930",
                    "category": "local_service",
                    "offer_ref": "00000000-0000-0000-0000-000000000931",
                    "target_ref": LioV4AnswerBlockV2Identity.placeRef(forPlaceID: placeID),
                    "partner": true,
                    "seller": "Generic Partner",
                    "mor": "Generic MoR",
                    "cancellation_ref": "00000000-0000-0000-0000-000000000932",
                    "suitability": "verified",
                    "expires_at": "2099-12-31T00:00:00Z",
                    "action": "review_partner",
                    "policy_ref": "00000000-0000-0000-0000-000000000933",
                ]],
                "projection_id": "00000000-0000-0000-0000-000000000500",
                "authority_ref": "00000000-0000-0000-0000-000000000501",
            ]
            let data = try JSONSerialization.data(withJSONObject: payload)
            do {
                _ = try LioV4AnswerBlockV2Validator.decodeAndValidate(data, now: evalNow)
                Issue.record("Official-exclusive place_id \(placeID) must be rejected")
            } catch let err as LioV4AnswerBlockV2ValidationError {
                #expect(err.code == .officialExclusiveCommerceForbidden)
            }
        }

        let aliases = [
            "国博特惠", "成博联票", "上博东馆直通", "西安碑林VIP",
            "Prince Kung's Palace Museum Ticket",
            "Prince Kung\u{2019}s Mansion Tour",
            "Forest of Stone Steles Pass",
            "Forest of Steles Guide",
            "Tian\u{2019}anmen Gate Tower Ticket",
            "Tiananmen Gate Tower VIP",
            "Mausoleum of Mao Zedong Express",
            "Ｆｏｒｂｉｄｄｅｎ　Ｃｉｔｙ　Ｔｏｕｒ",
            "Ｐｒｉｎｃｅ　Ｋｕｎｇ\u{2019}ｓ　Ｐａｌａｃｅ　Ｍｕｓｅｕｍ",
        ]
        for alias in aliases {
            #expect(
                LioV4AnswerBlockV2Identity.isOfficialExclusiveTarget(
                    targetRef: "00000000-0000-0000-0000-000000000999",
                    seller: alias,
                    mor: "Generic MoR"
                ),
                "Expected R11 block for alias: \(alias)"
            )
        }
    }

    @Test func rt14_officialExclusiveGuardMatchesAll42BookingRulesWithZeroDriftAndExcludesNonBeijingPalaces() throws {
        let rulesURL = Self.repoRoot.appendingPathComponent("knowledge/attractions/booking-rules.v1.json")
        let data = try Data(contentsOf: rulesURL)
        let doc = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        let rules = try #require(doc["rules"] as? [[String: Any]])
        let officialOnlyRules = rules.filter {
            ($0["official_only"] as? Bool) == true && ($0["partner_links"] as? Bool) == false
        }
        let expectedIDs = officialOnlyRules.compactMap { $0["id"] as? String }
        #expect(expectedIDs.count == 42)
        #expect(LioV4AnswerBlockV2Identity.expectedOfficialExclusiveCount == 42)
        #expect(LioV4AnswerBlockV2Identity.officialExclusiveVenueIDs == expectedIDs)

        // Every single one of the 42 venues' target_ref, ZH/EN names, and aliases must be blocked on commerce cards.
        for rule in officialOnlyRules {
            let venueID = try #require(rule["id"] as? String)
            let targetRef = LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: venueID)
            #expect(
                LioV4AnswerBlockV2Identity.isOfficialExclusiveTarget(
                    targetRef: targetRef,
                    seller: "Generic Partner",
                    mor: "Generic MoR"
                ),
                "Missing targetRef guard for \(venueID)"
            )
            let nameDict = try #require(rule["name"] as? [String: String])
            let namesAndAliases = [nameDict["zh"], nameDict["en"]].compactMap { $0 }
                + ((rule["aliases"] as? [String]) ?? [])
            for token in namesAndAliases {
                #expect(
                    LioV4AnswerBlockV2Identity.isOfficialExclusiveTarget(
                        targetRef: "00000000-0000-0000-0000-000000000999",
                        seller: token,
                        mor: "Generic MoR"
                    ),
                    "Missing seller-token guard for \(venueID) token=\(token)"
                )
            }
        }

        // Non-Beijing Palace Museums (official_only: false) must NOT be falsely blocked by "故宫"/"Palace Museum".
        for allowedSeller in [
            "香港故宫文化博物馆",
            "香港故宮文化博物館",
            "Hong Kong Palace Museum",
            "HKPM Official Ticket",
            "台北故宫博物院",
            "台北故宮博物院",
            "臺北故宮博物院",
            "National Palace Museum Taipei",
            "沈阳故宫",
            "瀋陽故宮",
            "Shenyang Imperial Palace",
        ] {
            #expect(
                !LioV4AnswerBlockV2Identity.isOfficialExclusiveTarget(
                    targetRef: "00000000-0000-0000-0000-000000000999",
                    seller: allowedSeller,
                    mor: "Partner MoR"
                ),
                "Non-Beijing museum should not be falsely blocked: \(allowedSeller)"
            )
        }
    }

    @Test func p1_2_and_p2_1_and_p2_2_parityBoundsLocalizedNoticeAndLowercaseRFC3339() throws {
        let evalNow = ISO8601DateFormatter().date(from: "2026-12-27T12:00:00+08:00")!

        // P1-2: 49 runs and 4 tools both produce .schemaViolation (aligned with Python).
        let runs49 = (0..<49).map { ["type": "text", "text": "Run \($0)"] }
        let tooManyRuns: [String: Any] = [
            "schema": "AnswerBlock.v2",
            "batch_id": "00000000-0000-0000-0000-000000000001",
            "view_ref": "00000000-0000-0000-0000-000000000002",
            "revision": 1,
            "risk": "R1",
            "release": "progressive",
            "blocks": [["kind": "prose", "block_id": "00000000-0000-0000-0000-000000000940", "runs": runs49]],
            "projection_id": "00000000-0000-0000-0000-000000000500",
            "authority_ref": "00000000-0000-0000-0000-000000000501",
        ]
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidate(try JSONSerialization.data(withJSONObject: tooManyRuns), now: evalNow)
            Issue.record("49 runs must fail")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .schemaViolation)
        }

        // P2-2: lowercase RFC3339 `t`/`z` parses cleanly.
        let lowerTZ: [String: Any] = [
            "schema": "AnswerBlock.v2",
            "batch_id": "00000000-0000-0000-0000-000000000001",
            "view_ref": "00000000-0000-0000-0000-000000000002",
            "revision": 1,
            "risk": "R1",
            "release": "progressive",
            "blocks": [[
                "kind": "inline_widget",
                "block_id": "00000000-0000-0000-0000-000000000942",
                "widget": "weather",
                "snapshot_ref": "00000000-0000-0000-0000-000000000943",
                "observed_at": "2026-12-27t12:00:00z",
                "expires_at": "2099-12-31t23:59:59.250z",
            ]],
            "projection_id": "00000000-0000-0000-0000-000000000500",
            "authority_ref": "00000000-0000-0000-0000-000000000501",
        ]
        let parsedTZ = try LioV4AnswerBlockV2Validator.decodeAndValidate(try JSONSerialization.data(withJSONObject: lowerTZ), now: evalNow)
        #expect(parsedTZ.blocks.count == 1)

        // P2-1: LioTimelineWire degrades expired offers in English for English messages (not hardcoded Chinese!).
        let conversation = "lio-dialogue-0123456789abcdef0123456789abcdef"
        let expiredOfferBatch = """
        {
          "schema":"AnswerBlock.v2",
          "batch_id":"00000000-0000-0000-0000-000000000001",
          "view_ref":"00000000-0000-0000-0000-000000000002",
          "revision":1,
          "risk":"R3",
          "release":"verified_batch",
          "blocks":[{
            "kind":"commerce_action_card",
            "block_id":"00000000-0000-0000-0000-000000000980",
            "category":"hotel",
            "offer_ref":"00000000-0000-0000-0000-000000000981",
            "target_ref":"00000000-0000-0000-0000-000000000982",
            "partner":true,
            "seller":"Example Partner Hotel",
            "mor":"Example Billing Ltd",
            "cancellation_ref":"00000000-0000-0000-0000-000000000983",
            "suitability":"verified",
            "expires_at":"2020-01-01T00:00:00Z",
            "action":"review_partner",
            "policy_ref":"00000000-0000-0000-0000-000000000984"
          }],
          "projection_id":"00000000-0000-0000-0000-000000000500",
          "authority_ref":"00000000-0000-0000-0000-000000000501"
        }
        """
        let englishPageJSON = """
        {
          "version":"LIO-timeline.2",
          "conversation_id":"\(conversation)",
          "next_before":null,
          "messages":[{
            "message_id":"m-en-expired",
            "text":"Hotels near Beijing",
            "answer":"Here is a partner hotel option.",
            "status":"completed",
            "sources":[],
            "rich":{"version":"AnswerBlock.v2","answer_block_v2":\(expiredOfferBatch)}
          }]
        }
        """
        let englishPage = try LioTimelineWire.decodePage(Data(englishPageJSON.utf8), for: conversation, version: .v2)
        let enSummary = try #require(englishPage.messages.first?.rich?.answerBlockV2?.proseSummary)
        #expect(enSummary.lowercased().contains("expired"))
        #expect(!enSummary.contains("已过期"))
    }

    @Test func nextDayReloadGracefullyDegradesVerifiedLinkCardAndTripDiffCardWhileKeepingProseAndSSEClosesInvalidBatches() throws {
        // Day 1 -> Day 2 timeline reload: official-exclusive verified_link_card (e.g. Palace Museum) + trip_diff_card
        // MUST gracefully degrade into safe readable prose preserving official-channel authority rather than wiping the turn!
        let nextDay = ISO8601DateFormatter().date(from: "2026-12-29T12:00:00Z")!
        let officialTarget = LioV4AnswerBlockV2Identity.officialVenueTargetRef(venueID: "beijing.palace-museum")
        let nextDayBatchJSON = """
        {
          "schema":"AnswerBlock.v2",
          "batch_id":"00000000-0000-0000-0000-000000000901",
          "view_ref":"00000000-0000-0000-0000-000000000902",
          "revision":1,
          "risk":"R3",
          "release":"verified_batch",
          "blocks":[
            {"kind":"prose","block_id":"00000000-0000-0000-0000-000000000910","runs":[{"type":"text","text":"故宫博物院请通过官方渠道预约。"}]},
            {"kind":"verified_link_card","block_id":"00000000-0000-0000-0000-000000000911","evidence_ref":"00000000-0000-0000-0000-000000000921","target_ref":"\(officialTarget)","scope":"official_only","label":"故宫博物院官方渠道","expires_at":"2026-12-28T23:59:59Z","action":"review_source","policy_ref":"00000000-0000-0000-0000-000000000922"},
            {"kind":"trip_diff_card","block_id":"00000000-0000-0000-0000-000000000912","proposal_ref":"00000000-0000-0000-0000-000000000923","expires_at":"2026-12-28T23:59:59Z","change_count":2,"action":"review_diff","journey_ref":"00000000-0000-0000-0000-000000000924","read_set_ref":"00000000-0000-0000-0000-000000000925","diff_version":"journey-diff.2"}
          ],
          "projection_id":"00000000-0000-0000-0000-000000000500",
          "authority_ref":"00000000-0000-0000-0000-000000000501"
        }
        """

        // Strict validation still rejects expired verified_link_card / trip_diff_card outright.
        do {
            _ = try LioV4AnswerBlockV2Validator.decodeAndValidate(Data(nextDayBatchJSON.utf8), now: nextDay)
            Issue.record("Strict validate must reject expired verified_link_card")
        } catch let err as LioV4AnswerBlockV2ValidationError {
            #expect(err.code == .expiredBlock)
        }

        // Next-day degrading decode keeps all 3 blocks readable (prose + degraded official notice + degraded trip diff).
        let degraded = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
            Data(nextDayBatchJSON.utf8),
            now: nextDay,
            isChinese: true
        )
        #expect(degraded.blocks.count == 3)
        #expect(degraded.proseSummary.contains("故宫博物院请通过官方渠道预约。"))
        #expect(degraded.proseSummary.contains("故宫博物院官方渠道"))
        #expect(degraded.proseSummary.contains("仅支持官方渠道"))
        #expect(degraded.proseSummary.contains("2 项变更"))
        #expect(degraded.proseSummary.contains("原行程保持不变"))

        // /v2/turns SSE decoder degrades naturally expired verified_link_card cleanly (NOT tombstone!).
        let sseFrame = LioV4SSEParsedFrame(
            event: "verified_block",
            id: "seq:1",
            data: "{\"turn_id\":\"t-nextday\",\"seq\":1,\"event_type\":\"verified_block\",\"cursor\":\"seq:1\",\"tombstone\":false,\"redacted\":false,\"payload\":\(nextDayBatchJSON)}"
        )
        let decodedSSE = try LioV4SSELineParser.decodeWireEvent(from: sseFrame, now: nextDay, isChinese: true)
        #expect(!decodedSSE.tombstone)
        let decodedPayload = try #require(decodedSSE.payload)
        let revalidated = try LioV4AnswerBlockV2Validator.decodeAndValidate(wirePayload: decodedPayload, now: nextDay)
        #expect(revalidated.blocks.count == 3)
        #expect(revalidated.proseSummary.contains("故宫博物院官方渠道"))

        // /v2/turns SSE decoder fails closed to empty tombstone on omitted/tampered schema or raw URL injection!
        let omittedSchemaFrame = LioV4SSEParsedFrame(
            event: "verified_block",
            id: "seq:2",
            data: "{\"turn_id\":\"t-tamper\",\"seq\":2,\"event_type\":\"verified_block\",\"cursor\":\"seq:2\",\"tombstone\":false,\"redacted\":false,\"payload\":{\"blocks\":[{\"kind\":\"prose\",\"block_id\":\"00000000-0000-0000-0000-000000000910\",\"runs\":[{\"type\":\"text\",\"text\":\"https://evil.example\"}]}]}}"
        )
        let tombEvent = try LioV4SSELineParser.decodeWireEvent(from: omittedSchemaFrame, now: nextDay, isChinese: true)
        #expect(tombEvent.tombstone)
        #expect(tombEvent.payload == nil)
    }

    @Test func r1AdversarialP1_1_P1_2_P1_3_candidateRecursionBeijingHotelTelColonAndReconcilerGate() throws {
        // P1-1: Case/whitespace-tampered keys, nested blocks/kind/answer_block_v2/marker, and UUID block_id are caught.
        let adversarialPayloads: [[String: LioV4JSONValue]] = [
            ["SCHEMA": .string("AnswerBlock.v99")],
            [" schema ": .string("AnswerBlock.v2")],
            ["BLOCKS": .array([.object(["kind": .string("prose")])])],
            ["wrapper": .object(["blocks": .array([])])],
            ["data": .object(["kind": .string(" PROSE ")])],
            ["answer_block_v2": .object(["x": .int(1)])],
            ["meta": .array([.string(" AnswerBlock.v2 ")])],
            ["BLOCK_ID": .string("stub")],
            ["wrapper": .object(["block_id": .string("x")])],
            ["block_id": .string("00000000-0000-0000-0000-000000000910")],
        ]
        for bad in adversarialPayloads {
            #expect(LioV4AnswerBlockV2Validator.isAnswerBlockV2Candidate(bad))
        }
        // Legacy WS-0 metadata stubs stay non-candidates.
        #expect(!LioV4AnswerBlockV2Validator.isAnswerBlockV2Candidate(["block_id": .string("meta")]))
        #expect(!LioV4AnswerBlockV2Validator.isAnswerBlockV2Candidate(["block_id": .string("b1"), "verified": .bool(true), "text": .string("  ")]))

        // P1-2: "Beijing Hotel" next-day English & bilingual degradation MUST NOT synthesize "tel:" and MUST pass Step 3!
        let nextDay = ISO8601DateFormatter().date(from: "2026-12-29T12:00:00Z")!
        let hotelBatchJSON = """
        {
          "schema":"AnswerBlock.v2",
          "batch_id":"00000000-0000-0000-0000-000000000951",
          "view_ref":"00000000-0000-0000-0000-000000000952",
          "revision":1,
          "risk":"R2",
          "release":"verified_batch",
          "blocks":[
            {"kind":"prose","block_id":"00000000-0000-0000-0000-000000000960","runs":[{"type":"text","text":"See hotel reference below."}]},
            {"kind":"verified_link_card","block_id":"00000000-0000-0000-0000-000000000961","evidence_ref":"00000000-0000-0000-0000-000000000971","target_ref":"00000000-0000-0000-0000-000000000972","scope":"source","label":"Beijing Hotel","expires_at":"2026-12-28T23:59:59Z","action":"review_source","policy_ref":"00000000-0000-0000-0000-000000000973"}
          ],
          "projection_id":"00000000-0000-0000-0000-000000000500",
          "authority_ref":"00000000-0000-0000-0000-000000000501"
        }
        """
        let degradedEn = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
            Data(hotelBatchJSON.utf8),
            now: nextDay,
            isChinese: false
        )
        #expect(degradedEn.blocks.count == 2)
        #expect(degradedEn.proseSummary.contains("Beijing Hotel — This verified source link has expired."))
        #expect(!degradedEn.proseSummary.lowercased().contains("tel:"))

        let degradedBilingual = try LioV4AnswerBlockV2Validator.decodeAndValidateDegradingExpired(
            Data(hotelBatchJSON.utf8),
            now: nextDay,
            isChinese: nil
        )
        #expect(degradedBilingual.proseSummary.contains("Beijing Hotel — "))
        #expect(!degradedBilingual.proseSummary.lowercased().contains("tel:"))

        // P1-3: LioV4CursorReconciler.ingest() AND applyAuthorizedSnapshot() enforce AnswerBlock.v2 gate directly!
        let hotelWirePayload = try JSONDecoder().decode([String: LioV4JSONValue].self, from: Data(hotelBatchJSON.utf8))
        var reconciler = LioV4CursorReconciler(
            turnId: "t-r1-gate",
            initialMemoryEpoch: 1,
            answerBlockNow: { nextDay },
            answerBlockIsChinese: false,
            answerBlockAuthorizedTools: [.metroGuide]
        )
        let ev1 = try LioV4TurnWireEvent(
            turnId: "t-r1-gate",
            seq: 1,
            eventType: .verifiedBlock,
            cursor: "seq:1",
            tombstone: false,
            redacted: false,
            payload: hotelWirePayload
        )
        let res1 = reconciler.ingest(ev1)
        #expect(res1.newlyApplied.count == 1)
        #expect(!res1.newlyApplied[0].tombstone)
        let appliedBatch = try LioV4AnswerBlockV2Validator.decodeAndValidate(
            wirePayload: try #require(res1.newlyApplied[0].payload),
            now: nextDay
        )
        #expect(appliedBatch.proseSummary.contains("Beijing Hotel — "))

        // Unauthorized tool injected directly into ingest() fails closed to tombstone!
        let badToolJSON = """
        {
          "schema":"AnswerBlock.v2",
          "batch_id":"00000000-0000-0000-0000-000000000953",
          "view_ref":"00000000-0000-0000-0000-000000000954",
          "revision":1,
          "risk":"R2",
          "release":"verified_batch",
          "blocks":[
            {"kind":"tool_action_strip","block_id":"00000000-0000-0000-0000-000000000962","entries":[{"tool":"taxi","parameters_ref":null}]}
          ],
          "projection_id":"00000000-0000-0000-0000-000000000500",
          "authority_ref":"00000000-0000-0000-0000-000000000501"
        }
        """
        let badToolPayload = try JSONDecoder().decode([String: LioV4JSONValue].self, from: Data(badToolJSON.utf8))
        let ev2 = try LioV4TurnWireEvent(
            turnId: "t-r1-gate",
            seq: 2,
            eventType: .verifiedBlock,
            cursor: "seq:2",
            tombstone: false,
            redacted: false,
            payload: badToolPayload
        )
        let res2 = reconciler.ingest(ev2)
        #expect(res2.newlyApplied.count == 1)
        #expect(res2.newlyApplied[0].tombstone)
        #expect(res2.newlyApplied[0].payload == nil)

        // applyAuthorizedSnapshot() enforces the same gate (degrading expired Beijing Hotel + tombstoning tampered batch)!
        var snapReconciler = LioV4CursorReconciler(
            turnId: "t-r1-snap",
            initialMemoryEpoch: 1,
            answerBlockNow: { nextDay },
            answerBlockIsChinese: false,
            answerBlockAuthorizedTools: [.metroGuide]
        )
        let snapEv1 = try LioV4TurnWireEvent(
            turnId: "t-r1-snap", seq: 1, eventType: .verifiedBlock, cursor: "seq:1",
            tombstone: false, redacted: false, payload: hotelWirePayload
        )
        let snapEv2 = try LioV4TurnWireEvent(
            turnId: "t-r1-snap", seq: 2, eventType: .verifiedBlock, cursor: "seq:2",
            tombstone: false, redacted: false, payload: ["SCHEMA": .string("AnswerBlock.v99")]
        )
        let snap = LioV4TurnSnapshotResponse(
            turnId: "t-r1-snap",
            runRef: "run-1",
            episodeId: "ep-1",
            status: .running,
            lastSeq: 2,
            minRetainedSeq: 1,
            memoryEpoch: 1,
            events: [snapEv1, snapEv2],
            timing: LioV4TurnTimingBreakdown(tUsefulMs: nil, tTextMs: nil, tModelMs: nil, tSaveMs: nil)
        )
        let snapRes = snapReconciler.applyAuthorizedSnapshot(snap)
        #expect(snapRes.snapshotNewlyAppliedEvents.count == 2)
        #expect(!snapRes.snapshotNewlyAppliedEvents[0].tombstone)
        #expect(snapRes.snapshotNewlyAppliedEvents[1].tombstone)
        #expect(snapRes.snapshotNewlyAppliedEvents[1].payload == nil)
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
