import Foundation
import Testing
@testable import CJLioUser

/// #3588 Milestone B: `blocks.1` unified block-based rich answer protocol decoding, validation, and graceful fallback.
struct LioAnswerBlockTests {
    @Test func decodesAllSevenBlockTypes() throws {
        let json = """
        {
          "version": "blocks.1",
          "blocks": [
            {
              "type": "text",
              "lead": "I'd pick Hangzhou for you.",
              "body": "Slow mornings by West Lake and tea hills in the afternoon.",
              "entity_refs": [{"start": 18, "end": 27, "place_id": "pl_hz_west_lake"}]
            },
            {
              "type": "media_pick_card",
              "subject_kind": "city",
              "primary_id": "city_hangzhou",
              "title": "Hangzhou",
              "subtitle": "杭州",
              "media_key": "picks/city_hangzhou_v1",
              "primary_reason_keys": ["pace_relaxed", "scenic_photo"],
              "tradeoff": "Less garden density than Suzhou.",
              "alt_id": "city_suzhou",
              "alt_when": "If classic gardens matter more",
              "verified_status": "verified",
              "actions": ["preview_itinerary", "compare_alternative"]
            },
            {
              "type": "inline_tool_action",
              "action": "save_to_cards",
              "label": "Save to My Cards"
            },
            {
              "type": "legacy_card",
              "card": {
                "kind": "source",
                "title": "NIA",
                "url": "https://www.nia.gov.cn/",
                "observed_at": "2026-12-01",
                "publisher": "NIA",
                "published_on": "2024-12-17"
              }
            }
          ]
        }
        """
        let payload = try JSONDecoder().decode(LioAnswerBlocksPayload.self, from: Data(json.utf8))
        #expect(payload.version == "blocks.1")
        #expect(payload.blocks.count == 4)
        #expect(payload.blocks.map(\.typeName) == ["text", "media_pick_card", "inline_tool_action", "legacy_card"])

        let roundTripData = try JSONEncoder().encode(payload)
        let roundTripped = try JSONDecoder().decode(LioAnswerBlocksPayload.self, from: roundTripData)
        #expect(roundTripped == payload)

        // Verify driver_action_card, shop_card, and trip_diff_card independently
        let driver = LioAnswerBlock([
            "type": "driver_action_card",
            "destination_zh": "豫园",
            "address_zh": "福佑路168号",
            "gloss": "Yu Garden",
            "eyebrow": "Shanghai",
            "media_key": "thumbs/yu_garden",
            "primary_action": "show_fullscreen",
            "secondary_actions": ["play_audio", "get_a_ride"],
        ])
        #expect(driver?.typeName == "driver_action_card")

        let shop = LioAnswerBlock([
            "type": "shop_card",
            "mode": "price_compare",
            "item_label": "West Lake Tea Set",
            "price_verdict_scope": "sample_compared",
            "spec_checks": ["brand:match", "qty:unknown"],
            "quoted_price_cny": "320",
            "sample_min_cny": "180",
            "sample_max_cny": "260",
            "sample_count": 12,
            "observed_at": "2026-12-20",
            "actions": ["compare_prices", "ask_seller"],
        ])
        #expect(shop?.typeName == "shop_card")

        let diff = LioAnswerBlock([
            "type": "trip_diff_card",
            "summary": "Swap Day 2 afternoon indoors",
            "changes": [["op": "replace", "label": "Shanghai Museum", "day_label": "Day 2"]],
            "status": "proposed",
            "actions": ["preview_itinerary", "confirm_change", "discard_change"],
        ])
        #expect(diff?.typeName == "trip_diff_card")
    }

    @Test func skipsUnknownBlockAndEnforcesOnePrimaryVisualCard() throws {
        let json = """
        {
          "version": "blocks.1",
          "blocks": [
            {"type": "future_widget", "foo": "bar"},
            {"type": "text", "body": "Here is the updated plan."},
            {
              "type": "trip_diff_card",
              "summary": "Move Yu Garden to Day 3",
              "changes": [{"op": "move", "label": "Yu Garden", "day_label": "Day 3"}],
              "status": "proposed"
            },
            {
              "type": "driver_action_card",
              "destination_zh": "豫园",
              "primary_action": "show_fullscreen",
              "secondary_actions": ["play_audio"]
            },
            {"type": "inline_tool_action", "action": "preview_itinerary", "label": "Preview itinerary"},
            {
              "type": "legacy_card",
              "card": {"kind": "steps", "steps": ["Take Metro Line 10", "Leave from Exit 1"]}
            }
          ]
        }
        """
        let payload = try JSONDecoder().decode(LioAnswerBlocksPayload.self, from: Data(json.utf8))
        // Unknown block skipped, second primary visual card dropped, trip_diff_card coexists with text + action + legacy_card.
        #expect(payload.blocks.map(\.typeName) == ["text", "trip_diff_card", "inline_tool_action", "legacy_card"])
    }

    @Test func unknownVersionYieldsEmptyBlocksAndEffectParserHandlesInvalidPrefix() throws {
        let future = """
        {"version": "blocks.99", "blocks": [{"type": "text", "body": "hello"}]}
        """
        let decoded = try JSONDecoder().decode(LioAnswerBlocksPayload.self, from: Data(future.utf8))
        #expect(decoded.blocks.isEmpty)
        #expect(LioAnswerBlocksPayload.fromEffect("lio_show:{}") == nil)
        #expect(LioAnswerBlocksPayload.fromEffect("lio_blocks:{\"version\":\"blocks.1\",\"blocks\":[{\"type\":\"text\",\"body\":\"hi\"}]}")?.blocks.count == 1)
    }

    @Test func rejectsInventedActionsDeepLinksUrlsMediaTraversalAndForbiddenShopClaims() {
        #expect(LioAnswerBlock([
            "type": "inline_tool_action",
            "action": "open_arbitrary_url",
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "inline_tool_action",
            "action": "scan_tag",
            "url": "https://evil.example",
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "driver_action_card",
            "destination_zh": "豫园",
            "media_key": "https://evil.example/img.png",
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "driver_action_card",
            "destination_zh": "豫园",
            "media_key": "../secrets/file",
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "shop_card",
            "mode": "price_compare",
            "item_label": "Tea set",
            "price_verdict_scope": "local_only",
            "spec_checks": ["brand:unknown"],
            "is_fake": true,
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "shop_card",
            "mode": "price_compare",
            "item_label": "Fake designer bag",
            "price_verdict_scope": "local_only",
            "spec_checks": ["brand:mismatch"],
        ]) == nil)
        #expect(LioAnswerBlock([
            "type": "shop_card",
            "mode": "price_compare",
            "item_label": "Tea set",
            "price_verdict_scope": "sample_compared",
            "spec_checks": ["brand:match"],
            "sample_min_cny": "300",
            "sample_max_cny": "200",
        ]) == nil)
    }
}
