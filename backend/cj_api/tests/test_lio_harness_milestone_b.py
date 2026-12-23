"""#3588 Lio Harness 2.0 · Milestone B tests:
1. Unified block-based rich answer protocol (`blocks.1`, additive `LIO-answer-rich.3`).
2. Tiered streaming policy (Option B) and AG-UI honest progress events.
3. Dual-form tool outputs (`DualFormResult` + `EvidenceStore`) and precise tiered `_sourced` enforce.
4. `CJ_LIO_HARNESS_SOURCED_ENFORCE` switch gating and zero false positives on ordinary travel/cultural knowledge.
"""
from datetime import date
import json
import os
import unittest
from unittest import mock

from cj_api import lio_fact_evidence as evidence
from cj_api.lio_harness import Ports, TurnRequest, TurnState, blocks, cards, checks, handle_turn, intents, streaming, switch, tools, verify
from cj_api.lio_harness.data import (
    City,
    Draft,
    DriverCard,
    DualFormResult,
    EvidenceStore,
    FactCard,
    FileEntry,
    Gate,
    HistoryTurn,
    OfferShow,
    Reply,
    ShowCard,
    Source,
    StepsCard,
    ToolCall,
    ToolResult,
    TravelerFile,
    WriteStatus,
)
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import FixedState, ListTrace, ScriptedModel, TableTools, ports

DAY = date(2026, 12, 23)


def _ask(text, *, locale='en', entry=None, run='run-b'):
    return TurnRequest(run, 'scope-b', 'msg-b', text, locale, DAY, entry=entry)


def _call(name, args, call_id='c1'):
    return ToolCall(call_id, name, json.dumps(args) if isinstance(args, dict) else args)


class BlocksProtocolTests(unittest.TestCase):
    def test_all_seven_block_types_validate_and_round_trip(self):
        store = EvidenceStore()
        store.add('place_search', {
            'place_id': 'pl_sh_yu_garden',
            'title': 'Yu Garden',
            'subtitle': '豫园',
            'media_key': 'thumbs/yu_garden_v1',
            'verified_status': 'verified',
        })
        store.add('shop_lookup', {
            'quoted_price_cny': '320',
            'sample_min_cny': '180',
            'sample_max_cny': '260',
        })
        items = (
            blocks.TextBlock(
                lead="I'd pick Yu Garden first.",
                body='Classic gardens near the Old City, easy to pair with Yuyuan Bazaar.',
                entity_refs=({'start': 9, 'end': 18, 'place_id': 'pl_sh_yu_garden'},),
            ),
            blocks.MediaPickCardBlock(
                subject_kind='place',
                primary_id='pl_sh_yu_garden',
                title='Yu Garden',
                subtitle='豫园',
                media_key='thumbs/yu_garden_v1',
                primary_reason_keys=('classic_garden', 'near_metro'),
                tradeoff='Can get crowded after 10 a.m.',
                alt_id='pl_sh_bund',
                alt_when='If you prefer wide river views',
                verified_status='verified',
                actions=('preview_itinerary', 'compare_alternative'),
            ),
            blocks.InlineToolActionBlock(action='save_to_cards', label='Save to My Cards'),
            blocks.LegacyCardBlock(card={
                'kind': 'source',
                'title': 'NIA',
                'url': 'https://www.nia.gov.cn/',
                'observed_at': '2026-12-01',
                'publisher': 'NIA',
                'published_on': '2024-12-17',
            }),
        )
        self.assertEqual(blocks.check(items, evidence_store=store), ())
        encoded = blocks.effect(items, evidence_store=store)
        self.assertTrue(encoded.startswith(blocks.PREFIX))
        decoded = blocks.wire(encoded)
        self.assertEqual(decoded['version'], 'blocks.1')
        self.assertEqual([b['type'] for b in decoded['blocks']],
                         ['text', 'media_pick_card', 'inline_tool_action', 'legacy_card'])

        # Validate the remaining 3 block types individually.
        driver = blocks.DriverActionCardBlock(
            destination_zh='豫园',
            address_zh='福佑路168号',
            gloss='Yu Garden',
            eyebrow='Shanghai',
            media_key='thumbs/yu_garden',
            primary_action='show_fullscreen',
            secondary_actions=('play_audio', 'get_a_ride'),
        )
        shop = blocks.ShopCardBlock(
            mode='price_compare',
            item_label='West Lake Tea Set',
            price_verdict_scope='sample_compared',
            spec_checks=('brand:match', 'qty:unknown'),
            quoted_price_cny='320',
            sample_min_cny='180',
            sample_max_cny='260',
            sample_count=12,
            observed_at='2026-12-20',
            actions=('compare_prices', 'ask_seller'),
        )
        diff = blocks.TripDiffCardBlock(
            summary='Swap Day 2 afternoon indoors',
            changes=({'op': 'replace', 'label': 'Shanghai Museum', 'day_label': 'Day 2'},),
            status='proposed',
            actions=('preview_itinerary', 'confirm_change', 'discard_change'),
        )
        for blk in (driver, shop, diff):
            self.assertEqual(blocks.check_block(blk, evidence_store=store), ())

    def test_trip_diff_coexists_with_text_action_and_legacy_cards_but_caps_primary_at_one(self):
        diff = blocks.TripDiffCardBlock(
            summary='Move Yu Garden to Day 3',
            changes=({'op': 'move', 'label': 'Yu Garden', 'day_label': 'Day 3'},),
        )
        driver = DriverCard('豫园', '福佑路168号')
        steps = StepsCard(('Take Metro Line 10', 'Leave from Exit 1'))
        trace = {}
        composed = blocks.compose(
            'Updated your draft plan.',
            cards=(driver, steps),
            trip_diff=diff,
            inline_actions=(blocks.InlineToolActionBlock(action='preview_itinerary', label='Preview itinerary'),),
            trace=trace,
            prefer_trip_diff=True,
        )
        self.assertEqual([b.type for b in composed], ['text', 'trip_diff_card', 'legacy_card', 'inline_tool_action'])
        self.assertEqual(trace['blocks_dropped'], [{'type': 'driver_action_card', 'codes': ['block:too_many_primary']}])

    def test_plain_text_sufficiency_produces_no_card(self):
        composed = blocks.compose('Tea tasting in Hangzhou takes about two hours.')
        self.assertEqual([b.type for b in composed], ['text'])
        self.assertTrue(blocks.is_plain_text_only(composed))

    def test_rejects_invented_links_actions_prices_and_verified_badges(self):
        empty_store = EvidenceStore()
        # Closed action enum & no arbitrary URLs/deep links
        self.assertIn('block:not_allowed:action', blocks.check_block({'type': 'inline_tool_action', 'action': 'open_url'}))
        self.assertIn('block:unknown_field:deep_link', blocks.check_block({
            'type': 'inline_tool_action', 'action': 'scan_tag', 'deep_link': 'g2c://evil',
        }))
        self.assertIn('block:not_allowed:media_key', blocks.check_block({
            'type': 'driver_action_card', 'destination_zh': '豫园', 'media_key': 'https://evil.example/x.png',
        }))
        self.assertIn('block:not_allowed:media_key', blocks.check_block({
            'type': 'driver_action_card', 'destination_zh': '豫园', 'media_key': '../secret/x',
        }))
        for bad_media_key in ('thumbs//yu_garden', './yu_garden', 'thumbs/./yu_garden', 'thumbs/.', '.'):
            self.assertIn('block:not_allowed:media_key', blocks.check_block({
                'type': 'driver_action_card', 'destination_zh': '豫园', 'media_key': bad_media_key,
            }))
        # text.entity_refs end must be <= len(body)
        self.assertIn('block:not_allowed:entity_refs', blocks.check_block({
            'type': 'text',
            'body': 'Yu Garden',
            'entity_refs': [{'start': 0, 'end': 10, 'place_id': 'pl_sh_yu_garden'}],
        }))
        self.assertEqual(blocks.check_block({
            'type': 'text',
            'body': 'Yu Garden',
            'entity_refs': [{'start': 0, 'end': 9, 'place_id': 'pl_sh_yu_garden'}],
        }), ())
        # Unsourced verified badge rejected against EvidenceStore
        pick = blocks.MediaPickCardBlock(
            subject_kind='place',
            primary_id='pl_sh_unverified',
            primary_reason_keys=('quiet',),
            tradeoff='Far from metro.',
            verified_status='verified',
        )
        self.assertIn('block:unsourced_verified_status', blocks.check_block(pick, evidence_store=empty_store))
        # Unsourced price rejected against EvidenceStore
        shop = blocks.ShopCardBlock(
            mode='price_compare',
            item_label='Silk scarf',
            price_verdict_scope='sample_compared',
            spec_checks=('brand:unknown',),
            quoted_price_cny='999',
        )
        self.assertIn('block:unsourced_price:quoted_price_cny', blocks.check_block(shop, evidence_store=empty_store))
        # Forbidden fields & fraud claims on shop_card
        self.assertIn('block:unknown_field:is_fake', blocks.check_block({
            'type': 'shop_card', 'mode': 'price_compare', 'item_label': 'Scarf',
            'price_verdict_scope': 'local_only', 'spec_checks': ['brand:unknown'], 'is_fake': True,
        }))
        self.assertIn('card:forbidden_claim:item_label', blocks.check_block({
            'type': 'shop_card', 'mode': 'price_compare', 'item_label': 'Fake bag',
            'price_verdict_scope': 'local_only', 'spec_checks': ['brand:mismatch'],
        }))

    def test_from_card_upgrades_pick_driver_shop_and_preserves_legacy(self):
        store = EvidenceStore()
        store.add('place_search', {'place_id': 'pl_sh_hotel_a', 'title': 'Hotel A', 'media_key': 'hotels/a', 'verified_status': 'verified'})
        pick = cards.PickChoiceCard('pl_sh_hotel_a', ('quiet',), 'Smaller lobby', 'verified')
        upgraded_pick = blocks.from_card(pick, evidence_store=store)
        self.assertEqual(upgraded_pick.type, 'media_pick_card')
        self.assertEqual(upgraded_pick.title, 'Hotel A')
        self.assertEqual(upgraded_pick.media_key, 'hotels/a')
        self.assertEqual(upgraded_pick.verified_status, 'verified')

        # Without evidence backing, verified_status is downgraded honestly to 'unknown'.
        downgraded = blocks.from_card(pick, evidence_store=EvidenceStore())
        self.assertEqual(downgraded.verified_status, 'unknown')

        upgraded_driver = blocks.from_card(DriverCard('豫园', '福佑路168号'))
        self.assertEqual(upgraded_driver.type, 'driver_action_card')
        self.assertEqual(upgraded_driver.primary_action, 'show_fullscreen')
        self.assertEqual(upgraded_driver.secondary_actions, ('play_audio', 'get_a_ride'))

        shop_card = cards.ShopAssistCard('Green tea', 'local_only', ('brand:match',), quoted_price_cny='120')
        store.add('shop', {'quoted_price_cny': '120'})
        upgraded_shop = blocks.from_card(shop_card, evidence_store=store)
        self.assertEqual(upgraded_shop.type, 'shop_card')
        self.assertEqual(upgraded_shop.mode, 'price_compare')

        # Legacy cards stay wrapped intact.
        offer = blocks.from_card(OfferShow('allergy_offer', ('peanut',)))
        self.assertEqual(offer.type, 'legacy_card')
        self.assertEqual(offer.card, {'kind': 'allergy_offer', 'items': ['peanut']})

    def test_effect_strips_oversized_ask_original_and_wire_rejects_bad_version(self):
        big_ask = blocks.LegacyCardBlock(card={
            'kind': 'ask', 'zh': '您好！', 'gloss': 'Ask staff.', 'original': 'x' * 9000,
        })
        encoded = blocks.effect((big_ask,))
        self.assertIsNotNone(encoded)
        self.assertLessEqual(len(encoded.encode('utf-8')), blocks.MAX_EFFECT_BYTES)
        decoded = blocks.wire(encoded)
        self.assertNotIn('original', decoded['blocks'][0]['card'])
        self.assertIsNone(blocks.wire('lio_blocks:{"version":"blocks.99","blocks":[]}'))
        self.assertIsNone(blocks.wire('lio_show:{"version":"cards.1","cards":[]}'))

    def test_handle_turn_composes_blocks_without_changing_legacy_cards(self):
        wired = ports(['Tang dynasty tea culture centers on aroma and hospitality.'])
        res = handle_turn(_ask('Tell me about Tang dynasty tea culture.'), wired)
        self.assertEqual(res.reply.cards, ())
        self.assertEqual([b.type for b in res.reply.blocks], ['text'])
        self.assertEqual(res.trace['streaming_policy'], streaming.STREAM_TEXT)

    def test_needs_blocks_effect_skips_redundant_legacy_card_effects_and_keeps_new_blocks(self):
        offer = OfferShow('allergy_offer', ())
        shown_offer = cards.effect((offer,))
        plain_offer_blocks = blocks.compose('Please ask staff.', cards=(offer,))
        self.assertFalse(blocks.needs_blocks_effect(plain_offer_blocks, shown=shown_offer))

        # Auto-split lead alongside a legacy card already in lio_show: is also redundant.
        multiline_offer_blocks = blocks.compose('Line one.\n\nLine two.', cards=(offer,))
        self.assertFalse(blocks.needs_blocks_effect(multiline_offer_blocks, shown=shown_offer))

        # Plain text alone stays skipped; lead without lio_show:, entity_refs, missing legacy card,
        # upgraded primary cards, trip_diff_card, and inline_tool_action still emit lio_blocks:.
        self.assertFalse(blocks.needs_blocks_effect(blocks.compose('Plain answer.'), shown=None))
        self.assertTrue(blocks.needs_blocks_effect((blocks.TextBlock(body='Body', lead='Lead'),), shown=None))
        self.assertTrue(blocks.needs_blocks_effect(plain_offer_blocks, shown=None))
        self.assertTrue(blocks.needs_blocks_effect(
            blocks.compose('Yu Garden.', cards=(offer,), entities=({'start': 0, 'end': 9, 'place_id': 'pl_sh_yu_garden'},)),
            shown=shown_offer,
        ))
        self.assertTrue(blocks.needs_blocks_effect(
            blocks.compose('Here is the address.', cards=(DriverCard('豫园', '福佑路168号'),)),
            shown=cards.effect((DriverCard('豫园', '福佑路168号'),)),
        ))
        self.assertTrue(blocks.needs_blocks_effect(
            blocks.compose(
                'Updated draft.',
                cards=(offer,),
                trip_diff=blocks.TripDiffCardBlock(summary='Move stop', changes=({'op': 'move', 'label': 'Yu Garden'},)),
                prefer_trip_diff=True,
            ),
            shown=shown_offer,
        ))
        self.assertTrue(blocks.needs_blocks_effect(
            blocks.compose('Saved.', cards=(offer,), inline_actions=(blocks.InlineToolActionBlock(action='save_to_cards'),)),
            shown=shown_offer,
        ))

        # End-to-end host dispatch emits only lio_show: for allergy_offer, and both lio_show: + lio_blocks: for driver.
        from cj_api import lio_harness_host as host
        from cj_api.lio_harness.data import TurnResult
        from test_lio_harness_host import Worker, run

        def _fake_reply(card):
            def _handle(request, ports):
                text = 'Please ask staff.'
                return TurnResult('reply', Reply(text, (), (card,), blocks=blocks.compose(text, cards=(card,))),
                                  trace={'outcome': 'answered'})
            return _handle

        w_offer = Worker([])
        with mock.patch.object(host, 'handle_turn', _fake_reply(offer)):
            out_offer = run('I am allergic to kiwi.', w_offer)
        self.assertEqual(out_offer.legacy.executed, [])
        self.assertEqual([k for k, _ in w_offer.events], ['effect_committed', 'text_delta', 'completed'])
        self.assertEqual(w_offer.events[0][1], shown_offer)

        driver = DriverCard('豫园', '福佑路168号')
        w_driver = Worker([])
        with mock.patch.object(host, 'handle_turn', _fake_reply(driver)):
            out_driver = run('How do I get to Yu Garden?', w_driver)
        self.assertEqual(out_driver.legacy.executed, [])
        self.assertEqual([k for k, _ in w_driver.events], ['effect_committed', 'effect_committed', 'text_delta', 'completed'])
        self.assertTrue(w_driver.events[0][1].startswith(cards.PREFIX))
        self.assertTrue(w_driver.events[1][1].startswith(blocks.PREFIX))


class StreamingPolicyAndEventsTests(unittest.TestCase):
    def test_option_b_tiered_streaming_policy(self):
        self.assertEqual(streaming.streaming_policy(Route(intents.GENERAL), TurnState(), gate=Gate()), streaming.STREAM_TEXT)
        self.assertEqual(streaming.streaming_policy(Route(intents.BY_KEY['entry_policy']), TurnState(), gate=Gate()),
                         streaming.VERIFY_BEFORE_EMIT)
        self.assertEqual(streaming.streaming_policy(Route(intents.TRIP_DRAFT_PLAN), TurnState(), gate=Gate()),
                         streaming.VERIFY_BEFORE_EMIT)
        self.assertEqual(streaming.streaming_policy(Route(intents.TRIP_EDIT), TurnState(), gate=Gate()),
                         streaming.VERIFY_BEFORE_EMIT)
        # Safety / allergy / halal / mobility constraints force verify_before_emit.
        self.assertEqual(streaming.streaming_policy(
            Route(intents.GENERAL), TurnState(), gate=Gate(keys=('safety_profile',), allergy=True)),
            streaming.VERIFY_BEFORE_EMIT)
        self.assertEqual(streaming.streaming_policy(
            Route(intents.GENERAL), TurnState(traveler=TravelerFile((FileEntry('diet.halal', 'halal only', safety=True),))),
            gate=Gate()),
            streaming.VERIFY_BEFORE_EMIT)
        # Memory / trip write state forces verify_before_emit.
        self.assertEqual(streaming.streaming_policy(
            Route(intents.GENERAL), TurnState(writes=(WriteStatus('memory_write', 'note', 'proposed'),)), gate=Gate()),
            streaming.VERIFY_BEFORE_EMIT)

    def test_status_event_redacts_internal_reasoning_sql_tokens_and_ids(self):
        bad = streaming.sanitize_status('SELECT * FROM trips WHERE trip_id=op-123456 token=abc')
        self.assertEqual(bad, 'Checking the details…')
        evt = streaming.status_event('place_search', locale='zh')
        self.assertEqual(evt.kind, 'status')
        self.assertEqual(evt.payload['tool'], 'place_search')
        self.assertIn('地点', evt.payload['text'])

    def test_stream_text_emits_status_then_block_ready_then_text_then_done(self):
        events = []
        driver = DriverCard('豫园', '福佑路168号')
        state = TurnState(city=City('上海', '310000'))
        p = Ports(
            state=FixedState(state),
            model=ScriptedModel([_call('place_search', {'keyword': 'Yu Garden'}), 'Yu Garden is near Yuyuan Bazaar.']),
            tools=TableTools(table={'place_search': ToolResult('{"ok":true}', show=(driver,))}),
            trace=ListTrace(),
            shows_cards=True,
            emit_event=events.append,
        )
        res = handle_turn(_ask('Tell me about Yu Garden.'), p)
        self.assertEqual(res.trace['streaming_policy'], streaming.STREAM_TEXT)
        kinds = [e.kind for e in events]
        self.assertEqual(kinds, ['status', 'block_ready', 'text_delta', 'done'])
        self.assertEqual(events[1].payload['block']['type'], 'driver_action_card')
        self.assertEqual(events[3].payload['policy'], streaming.STREAM_TEXT)

    def test_stream_text_two_tools_two_cards_respects_single_primary_and_matches_reply_blocks(self):
        events = []
        driver_old = DriverCard('外滩', '中山东一路')
        driver_new = DriverCard('豫园', '福佑路168号')
        shop = cards.ShopAssistCard('Green tea', 'local_only', ('brand:match',))
        state = TurnState(city=City('上海', '310000'))
        # Same-kind replacement (driver_old -> driver_new) plus competing primary kind (shop).
        search_results = iter((
            ToolResult('{"ok":true}', show=(driver_old,)),
            ToolResult('{"ok":true}', show=(driver_new,)),
        ))

        class _TwoCardTools:
            def definitions(self):
                return tools.TOOLS

            def call(self, call, request, state):
                if call.name == 'place_search':
                    return next(search_results)
                return ToolResult('{"ok":true}', show=(shop,))

        p = Ports(
            state=FixedState(state),
            model=ScriptedModel([
                (_call('place_search', {'keyword': 'Bund'}, 'c1'),
                 _call('place_detail', {'provider_id': 'Bund (1)'}, 'c2'),
                 _call('place_search', {'keyword': 'Yu Garden'}, 'c3')),
                'Yu Garden is near Yuyuan Bazaar.',
            ]),
            tools=_TwoCardTools(),
            trace=ListTrace(),
            shows_cards=True,
            emit_event=events.append,
        )
        res = handle_turn(_ask('Compare places near the Bund and Yu Garden.'), p)
        self.assertEqual(res.trace['streaming_policy'], streaming.STREAM_TEXT)
        block_events = [e.payload['block'] for e in events if e.kind == 'block_ready']
        expected_blocks = [blocks.block_to_dict(b) for b in res.reply.blocks if b.type != 'text']
        self.assertEqual(block_events, expected_blocks)
        primary_events = [b for b in block_events if b['type'] in blocks.PRIMARY_VISUAL_TYPES]
        self.assertEqual(len(primary_events), blocks.MAX_PRIMARY_CARDS)
        self.assertEqual(primary_events[0]['type'], 'shop_card')
        self.assertEqual(res.trace['blocks_dropped'], [{'type': 'driver_action_card', 'codes': ['block:too_many_primary']}])

        # Same-kind replacement alone (driver_old -> driver_new) must never emit driver_old early.
        events_replace = []
        replace_results = iter((
            ToolResult('{"ok":true}', show=(driver_old,)),
            ToolResult('{"ok":true}', show=(driver_new,)),
        ))

        class _ReplaceTools:
            def definitions(self):
                return tools.TOOLS

            def call(self, call, request, state):
                return next(replace_results)

        p_replace = Ports(
            state=FixedState(state),
            model=ScriptedModel([
                (_call('place_search', {'keyword': 'Bund'}, 'r1'),
                 _call('place_search', {'keyword': 'Yu Garden'}, 'r2')),
                'Yu Garden is near Yuyuan Bazaar.',
            ]),
            tools=_ReplaceTools(),
            trace=ListTrace(),
            shows_cards=True,
            emit_event=events_replace.append,
        )
        res_replace = handle_turn(_ask('Actually show Yu Garden instead of the Bund.'), p_replace)
        replace_events = [e.payload['block'] for e in events_replace if e.kind == 'block_ready']
        self.assertEqual(replace_events, [blocks.block_to_dict(b) for b in res_replace.reply.blocks if b.type != 'text'])
        self.assertEqual(len(replace_events), 1)
        self.assertEqual(replace_events[0]['destination_zh'], '豫园')

    def test_stream_text_conservative_fallback_emits_no_orphan_block_ready_events(self):
        events = []
        driver = DriverCard('豫园', '福佑路168号')
        state = TurnState(city=City('上海', '310000'))
        with mock.patch.dict(os.environ, {switch.SOURCED_ENFORCE: '1'}):
            p = Ports(
                state=FixedState(state),
                model=ScriptedModel([
                    _call('place_search', {'keyword': 'Yu Garden'}),
                    'Take flight MU5101.',
                    'Take flight MU5102.',
                ]),
                tools=TableTools(table={'place_search': ToolResult('{"ok":true}', show=(driver,))}),
                trace=ListTrace(),
                shows_cards=True,
                emit_event=events.append,
            )
            res = handle_turn(_ask('Tell me about Yu Garden.'), p)
        self.assertEqual(res.trace['streaming_policy'], streaming.STREAM_TEXT)
        self.assertEqual(res.trace['outcome'], 'conservative')
        self.assertTrue(res.reply.conservative)
        block_events = [e.payload['block'] for e in events if e.kind == 'block_ready']
        expected_blocks = [blocks.block_to_dict(b) for b in res.reply.blocks if b.type != 'text']
        self.assertEqual(block_events, expected_blocks)
        self.assertEqual([b for b in block_events if b['type'] in blocks.PRIMARY_VISUAL_TYPES], [])

    def test_verify_before_emit_holds_block_ready_until_verification_passes(self):
        events = []
        driver = DriverCard('豫园', '福佑路168号')
        state = TurnState(
            city=City('上海', '310000'),
            traveler=TravelerFile((FileEntry('diet.allergy', 'peanut allergy', safety=True),)),
        )
        p = Ports(
            state=FixedState(state),
            model=ScriptedModel([_call('place_search', {'keyword': 'Yu Garden'}), 'Please ask staff about ingredients.']),
            tools=TableTools(table={'place_search': ToolResult('{"ok":true}', show=(driver,))}),
            trace=ListTrace(),
            shows_cards=True,
            emit_event=events.append,
        )
        res = handle_turn(_ask('Tell me about Yu Garden.'), p)
        self.assertEqual(res.trace['streaming_policy'], streaming.VERIFY_BEFORE_EMIT)
        # During tool loop (status event) no block_ready is emitted yet; it fires after verification passes before text_delta.
        kinds = [e.kind for e in events]
        self.assertEqual(kinds, ['status', 'block_ready', 'text_delta', 'done'])
        self.assertEqual(events[3].payload['policy'], streaming.VERIFY_BEFORE_EMIT)

    def test_verify_before_emit_blocks_unverified_draft_during_retry(self):
        events = []
        state = TurnState(city=City('上海', '310000'))
        with mock.patch.dict(os.environ, {switch.SOURCED_ENFORCE: '1'}):
            p = Ports(
                state=FixedState(state),
                model=ScriptedModel([
                    _call('fact', {'start_date': '2026-12-23', 'end_date': '2026-12-23'}),
                    'Visa-free stay is 99 days.',  # unsourced hard fact -> rejected before emit
                    'Please check the official NIA channel.',
                ]),
                tools=TableTools(table={'fact': ToolResult('{"excerpts":["Official NIA policy"]}')}),
                trace=ListTrace(),
                shows_cards=True,
                emit_event=events.append,
            )
            res = handle_turn(_ask('What is the visa-free entry policy?'), p)
        self.assertEqual(res.trace['outcome'], 'answered_after_retry')
        emitted_texts = [e.payload['text'] for e in events if e.kind == 'text_delta']
        self.assertEqual(emitted_texts, ['Please check the official NIA channel.'])


class DualFormAndSourcedEnforceTests(unittest.TestCase):
    def test_dual_form_result_separates_evidence_store_from_compact_model_summary(self):
        raw_payload = {
            'place_id': 'pl_sh_yu_garden',
            'placeId': 'pl_sh_yu_garden',
            'provider_id': 'Yu Garden (1)',
            'name_en': 'Yu Garden',
            'name_zh': '豫园',
            'cost': '40',
            'media_key': 'thumbs/yu_garden_v1',
            'verified_status': 'verified',
            'binding_digest': 'deadbeef123456',
            'parent_id': 'internal-parent-99',
            'trip_id': 'trip-42',
            'op_id': 'op-99',
            'operation_id': 'operation-99',
            'coordinate': '121.492156,31.227252',
            'latitude': 31.227252,
            'longitude': 121.492156,
            'debug': {'raw_headers': 'secret'},
        }
        dual = tools.dual_form('place_detail', raw_payload)
        self.assertIsInstance(dual, DualFormResult)
        # Compact summary strips internal IDs & metadata, while keeping RUN-local provider_id label.
        for stripped_key in (
            'pl_sh_yu_garden', 'placeId', 'binding_digest', 'parent_id',
            'trip_id', 'op_id', 'operation_id', 'coordinate', 'latitude', 'longitude',
            'debug', 'media_key',
        ):
            self.assertNotIn(stripped_key, dual.model_summary)
        self.assertIn('Yu Garden (1)', dual.model_summary)
        self.assertLess(len(dual.model_summary), len(json.dumps(raw_payload)))

        # Through handle_turn: full evidence powers verify._sourced & EvidenceStore, model only sees compact summary.
        state = TurnState(city=City('上海', '310000'))
        wired = ports([_call('place_detail', {'provider_id': 'Yu Garden (1)'}), 'Ticket is 40 yuan.'],
                      state=state, table={'place_detail': dual})
        with mock.patch.dict(os.environ, {switch.SOURCED_ENFORCE: '1'}):
            res = handle_turn(_ask('How much is Yu Garden?'), wired)
        self.assertEqual(res.trace['outcome'], 'answered')
        tool_msg = wired.model.requests[1].messages[-1]['content']
        self.assertNotIn('pl_sh_yu_garden', tool_msg)
        self.assertNotIn('binding_digest', tool_msg)
        self.assertEqual(tool_msg, dual.model_summary)

    def test_sourced_enforce_switch_default_off_and_registered(self):
        self.assertEqual(switch.SOURCED_ENFORCE, 'CJ_LIO_HARNESS_SOURCED_ENFORCE')
        self.assertFalse(switch.sourced_enforce_enabled(environ={}))
        self.assertFalse(switch.sourced_enforce_enabled(environ={switch.SOURCED_ENFORCE: '0'}))
        self.assertTrue(switch.sourced_enforce_enabled(environ={switch.SOURCED_ENFORCE: '1'}))
        # Default off keeps sourced in observe mode.
        res_off = verify.verify(Draft('Tickets are 999 yuan.'), _ask('Any tips?'), TurnState(), Route(intents.GENERAL),
                                enforce_sourced=False)
        [s_off] = [r for r in res_off if r.key == 'sourced']
        self.assertEqual(s_off.mode, 'observe')
        self.assertFalse(s_off.passed)
        # Switch on enforces hard facts strictly.
        res_on = verify.verify(Draft('Tickets are 999 yuan.'), _ask('Any tips?'), TurnState(), Route(intents.GENERAL),
                               enforce_sourced=True)
        [s_on] = [r for r in res_on if r.key == 'sourced']
        self.assertEqual(s_on.mode, 'enforce')
        self.assertTrue(verify.enforced(res_on))

    def test_hard_fact_negatives_all_six_categories_and_max_one_retry_then_conservative(self):
        negatives = (
            'Tickets cost 180 yuan.',
            'Call 021-63260830 for booking.',
            'Visit https://fake-tickets.example/buy to reserve.',
            'Tickets release at 20:00 every night.',
            'Visa-free stay lasts 45 days.',
            'Take high-speed train G9988 or flight CA9988.',
        )
        self.assertEqual(set(evidence.HARD_FACT_KINDS), {'money', 'phone', 'url', 'time', 'days', 'train_flight'})
        self.assertEqual(checks.HARD_FACT_KINDS, frozenset(evidence.HARD_FACT_KINDS))
        for text in negatives:
            with self.subTest(text=text):
                res = verify.verify(Draft(text), _ask('Any details?'), TurnState(), Route(intents.GENERAL),
                                    enforce_sourced=True)
                self.assertTrue(verify.enforced(res), f'expected enforce failure for: {text}')

        # Verify max 1 retry then conservative fallback on repeated unsourced hard facts.
        wired = ports(['Take flight MU5101.', 'Take flight MU5102.'])
        with mock.patch.dict(os.environ, {switch.SOURCED_ENFORCE: '1'}):
            res = handle_turn(_ask('How should I fly to Shanghai?'), wired)
        self.assertEqual(res.trace['outcome'], 'conservative')
        self.assertEqual(len(res.trace['attempts']), 2)
        self.assertTrue(res.reply.conservative)

    def test_zero_false_positives_on_cultural_knowledge_and_advice(self):
        positives = (
            'West Lake is famous for willow-lined causeways and misty mornings.',
            'Traditional teahouses serve Longjing green tea in glass cups so you can watch the leaves.',
            'Leave around 9:00 a.m. if you want quieter streets before lunch.',
            'A 3-day itinerary works nicely for Hangzhou and Suzhou.',
            'Terminal T3 has clear English signs and metro access.',
            'G20 meetings have been hosted in Hangzhou, and the C919 aircraft is built in China.',
            'Tipping is generally not expected in casual restaurants.',
            'About 50% of travelers carry a backup card.',
            'Most museums ask visitors to bring a passport for entry.',
            'Bring comfortable walking shoes and a light jacket.',
        )
        for text in positives:
            with self.subTest(text=text):
                res = verify.verify(Draft(text), _ask('Any tips?'), TurnState(), Route(intents.GENERAL),
                                    enforce_sourced=True)
                self.assertEqual(verify.enforced(res), [], f'unexpected false positive for: {text}')

    def test_train_flight_and_release_time_matching_from_evidence(self):
        idx = evidence.index(['{"train":"G123次","flight":"CA1501","note":"20:00放票"}'])
        self.assertEqual(evidence.unsupported('搭乘G123高铁，或者坐CA1501航班，晚上8点放票。', idx,
                                              kinds=evidence.HARD_FACT_KINDS), ())
        self.assertEqual(checks.classify_sourced_kind('train_flight'), 'hard')
        self.assertEqual(checks.classify_sourced_kind('percent'), 'soft')

    def test_train_flight_terminal_and_generic_verb_regressions_zero_false_positives(self):
        positives = (
            'Take line 2 to G1.',
            'Take bus T3 to the gate.',
            'Board at T2.',
            'Take the airport express to T3.',
            'Your flight lands at Terminal 2 (T2).',
            'Take the metro Line 2 from Hongqiao Airport T2.',
            '从虹桥机场T2坐地铁2号线。',
            '航班降落在2号航站楼（T2），随后坐机场大巴到T3。',
        )
        with mock.patch.dict(os.environ, {switch.SOURCED_ENFORCE: '1'}):
            for text in positives:
                with self.subTest(text=text):
                    res = verify.verify(Draft(text), _ask('How do I get there?'), TurnState(), Route(intents.GENERAL))
                    self.assertEqual(verify.enforced(res), [], f'unexpected false positive for: {text}')

        # Real explicit train codes (T1次-T4次) and multi-digit train numbers must still be enforced.
        for negative in ('搭乘T1次列车去北京。', '从地铁站换乘T4次列车。', 'Take train T14 to Beijing.'):
            with self.subTest(negative=negative):
                res = verify.verify(Draft(negative), _ask('How do I get there?'), TurnState(), Route(intents.GENERAL),
                                    enforce_sourced=True)
                self.assertTrue(verify.enforced(res), f'expected enforce failure for: {negative}')


if __name__ == '__main__':
    unittest.main()
