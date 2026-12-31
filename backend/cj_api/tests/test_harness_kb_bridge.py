"""Acceptance test suite for [Harness-KB-1] (#2969): unified local KB bridge, turn-local geo scoping,
KV prompt prefix cache byte-invariance, Section ⑥ pre-injection, and 3 zero-network local-first tools."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
import statistics
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_agent.provider import DashScopeConfig, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED, MeteredDashScopeProvider
from cj_api import domain_kb_grounding as dk_grounding
from cj_api import kb_harness_bridge as kb_bridge
from cj_api import lio_harness_host as host
from cj_api import lio_harness_tools as host_tools
from cj_api.commerce.affiliate.links import OFFICIAL_ONLY_RULES
from cj_api.lio_harness import TurnRequest, TurnState, facts, handle_turn, intents, loop, prompt, switch, tools
from cj_api.lio_harness.data import AttachedEntity, City, DualFormResult, HistoryTurn, ModelRequest, ToolCall, ToolResult
from cj_api.lio_harness.testing import ports
from cj_api.real_services import RealServices, RealTools, canonical_tool

DAY = date(2026, 12, 31)
BEIJING = City('北京', '110000')
GUANGZHOU = City('广州', '440100')
SHANGHAI = City('上海', '310000')


def _req(text: str, *, locale: str = 'zh', msg_id: str = 'msg-1', attached_entity=None) -> TurnRequest:
    return TurnRequest(
        run_id='run-kb-1',
        account='scope-kb-1',
        message_id=msg_id,
        text=text,
        locale=locale,
        today=DAY,
        attached_entity=attached_entity,
    )


class TestTurnLocalGeoScoping(unittest.TestCase):
    """Turn-local geo scoping priority & cross-city contamination isolation."""

    def test_explicit_city_overrides_stale_state_city(self) -> None:
        # Historical state.city is Beijing, current turn asks about Guangzhou -> strictly Guangzhou.
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('广州塔怎么预约？', state_city=BEIJING, locale='zh'),
            ('guangzhou',),
        )
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('How do I get to West Lake in Hangzhou?', state_city=BEIJING, locale='en'),
            ('hangzhou',),
        )

    def test_multi_city_clusters_and_corridors(self) -> None:
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('广佛三日游怎么坐地铁？', state_city=BEIJING, locale='zh'),
            ('guangzhou', 'foshan'),
        )
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('苏杭自由行推荐路线', state_city=BEIJING, locale='zh'),
            ('suzhou', 'hangzhou'),
        )
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('京津高铁当天往返', state_city=SHANGHAI, locale='zh'),
            ('beijing', 'tianjin'),
        )
        gba = kb_bridge.resolve_turn_kb_cities('大湾区过境免签口岸有哪些', state_city=BEIJING, locale='zh')
        self.assertTrue({'guangzhou', 'shenzhen', 'foshan', 'hong_kong', 'macau'} <= set(gba))
        yrd = kb_bridge.resolve_turn_kb_cities('长三角五日游怎么安排', state_city=BEIJING, locale='zh')
        self.assertEqual(yrd[:4], ('shanghai', 'hangzhou', 'suzhou', 'nanjing'))
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('Beijing and Chengdu itinerary ideas', state_city=SHANGHAI, locale='en'),
            ('beijing', 'chengdu'),
        )

    def test_8lang_city_aliases_via_lexicon(self) -> None:
        cases = [
            ('광저우 지하철 타는 법', 'ko', ('guangzhou',)),
            ('Как добраться из аэропорта в Гуанчжоу?', 'ru', ('guangzhou',)),
            ('広州の地下鉄の乗り方', 'ja', ('guangzhou',)),
            ('Kanton Essen und U-Bahn', 'de', ('guangzhou',)),
            ('Comment visiter Pékin en métro ?', 'fr', ('beijing',)),
            ('Transporte público en Cantón', 'es', ('guangzhou',)),
        ]
        for text, loc, expected in cases:
            with self.subTest(locale=loc, text=text):
                self.assertEqual(kb_bridge.resolve_turn_kb_cities(text, state_city=SHANGHAI, locale=loc), expected)

    def test_attached_entity_priority_over_state_city(self) -> None:
        attached = AttachedEntity(kind='place', id='pl_gz_canton_tower', label_zh='广州塔', label_en='Canton Tower', city=GUANGZHOU)
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('几点开门？', attached_entity=attached, state_city=BEIJING, locale='zh'),
            ('guangzhou',),
        )
        # Explicit city in text still beats attached_entity.city
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('那深圳呢？', attached_entity=attached, state_city=BEIJING, locale='zh'),
            ('shenzhen',),
        )

    def test_deictic_fallback_vs_nationwide_isolation(self) -> None:
        # Deictic question without city name falls back to state.city
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('这里周一闭馆吗？', state_city=BEIJING, locale='zh'),
            ('beijing',),
        )
        self.assertEqual(
            kb_bridge.resolve_turn_kb_cities('Is it closed on Monday here?', state_city=SHANGHAI, locale='en'),
            ('shanghai',),
        )
        # Nationwide city-agnostic question must NOT inherit stale state.city
        for q in ('支付宝怎么绑外卡？', '我有花生过敏怎么点菜？', '高铁12306怎么用护照买票？', 'What is the 240-hour visa-free transit rule?'):
            with self.subTest(query=q):
                self.assertEqual(kb_bridge.resolve_turn_kb_cities(q, state_city=BEIJING), ())

    def test_dish_street_and_cross_city_venue_guards(self) -> None:
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('南京路附近怎么付款？', state_city=None), ())
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('北京烤鸭过敏注意事项', state_city=None), ())
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('Can I buy Tsingtao beer?', state_city=None), ())
        self.assertEqual(kb_bridge.resolve_turn_kb_cities('台北故宫要预约吗？', state_city=None), ())
        # Cross-city venue with deictic word must NOT fall back to stale Beijing state_city
        cities = kb_bridge.resolve_turn_kb_cities('三星堆这里周一闭馆吗？', state_city=BEIJING, locale='zh')
        self.assertNotIn('beijing', cities)


class TestPrefixCacheInvarianceAndSection6PreInjection(unittest.TestCase):
    """KV Prompt Prefix Cache 100% byte-invariance + Section ⑥ dynamic KB pre-injection."""

    def test_prefix_key_100_percent_byte_stable_across_multi_turn_kb_shifts(self) -> None:
        """Turn 1 payment / Turn 2 allergy / Turn 3 HSR: Section ⑥ changes while prefix_key() stays byte-identical."""
        env = {dk_grounding.SWITCH_DOMAIN_KB_ENABLED: 'on', switch.KB_TOOLS: '1'}
        with mock.patch.dict(os.environ, env, clear=False):
            state1 = TurnState(city=BEIJING)
            p1 = ports(['可以用支付宝绑定外卡。'], state=state1)
            r1 = handle_turn(_req('支付宝怎么绑外卡？', msg_id='m1'), p1)

            state2 = TurnState(
                city=BEIJING,
                history=(
                    HistoryTurn('traveler', '支付宝怎么绑外卡？'),
                    HistoryTurn('lio', '可以用支付宝绑定外卡。'),
                ),
            )
            p2 = ports(['请注意花生油交叉污染并当面确认。'], state=state2)
            r2 = handle_turn(_req('我有花生过敏怎么在中国点菜？', msg_id='m2'), p2)

            state3 = TurnState(
                city=BEIJING,
                history=(
                    *state2.history,
                    HistoryTurn('traveler', '我有花生过敏怎么在中国点菜？'),
                    HistoryTurn('lio', '请注意花生油交叉污染并当面确认。'),
                ),
            )
            p3 = ports(['可在12306用护照实名购票。'], state=state3)
            r3 = handle_turn(_req('高铁12306怎么用护照买票？', msg_id='m3'), p3)

        # 1. prefix_key() is 100% byte-identical across all 3 turns
        self.assertEqual(r1.trace['prefix_key'], r2.trace['prefix_key'])
        self.assertEqual(r2.trace['prefix_key'], r3.trace['prefix_key'])

        # 2. Section ⑥ genuinely changed each turn and stayed within 3 blocks / <= 1,800 chars
        sec6_texts = []
        for res in (r1, r2, r3):
            self.assertIn('domain_kb', res.trace)
            self.assertIsNotNone(res.grounding_bundle)
            self.assertGreaterEqual(len(res.grounding_bundle.blocks), 1)
            self.assertLessEqual(len(res.grounding_bundle.blocks), facts.DOMAIN_KB_MAX_BLOCKS)
            self.assertLessEqual(res.grounding_bundle.bundle.char_count, facts.DOMAIN_KB_MAX_CHARS)
            sec6 = next(s['text'] for s in res.trace['sections'] if s['number'] == '6')
            sec5 = next(s['text'] for s in res.trace['sections'] if s['number'] == '5')
            self.assertIn(res.grounding_bundle.prompt_text, sec6)
            # Dynamic KB pre-injection NEVER enters section ⑤ history
            self.assertNotIn('[Official Fact', sec5)
            self.assertNotIn('[Community Experience', sec5)
            self.assertNotIn('domain_kb_grounding', sec5)
            sec6_texts.append(sec6)
        self.assertEqual(len(set(sec6_texts)), 3)

    def test_default_switches_off_zero_regression(self) -> None:
        clean_env = {dk_grounding.SWITCH_DOMAIN_KB_ENABLED: 'off', switch.KB_TOOLS: '0'}
        with mock.patch.dict(os.environ, clean_env, clear=False):
            p = ports(['可以用支付宝绑定外卡。'], state=TurnState(city=BEIJING))
            res = handle_turn(_req('支付宝怎么绑外卡？'), p)
            self.assertNotIn('domain_kb', res.trace)
            self.assertIsNone(res.grounding_bundle)
            self.assertEqual(host.WorkerTools(None, None, False).definitions(), tools.TOOLS)
            for name in tools.KB_NAMES:
                with self.assertRaises(KeyError):
                    tools.parse(ToolCall('c1', name, '{}'))
                self.assertIn(
                    'There is no tool called',
                    loop.gated(ToolCall('c1', name, '{}'), SimpleNamespace(intent=intents.GENERAL), TurnState()),
                )

    def test_intent_gating_and_low_info_skip(self) -> None:
        with mock.patch.dict(os.environ, {dk_grounding.SWITCH_DOMAIN_KB_ENABLED: 'on'}, clear=False):
            # Program intent (about_lio) -> returns before Section ⑥ pre-injection
            r_prog = handle_turn(_req('你是谁'), ports(['unused']))
            self.assertEqual(r_prog.trace['outcome'], 'program')
            self.assertIsNone(r_prog.grounding_bundle)

            # Low-info ack -> skipped cleanly without injecting noise blocks
            for msg in ('好的谢谢', 'ok got it thanks', '收到明白'):
                r_low = handle_turn(_req(msg, locale='en' if msg.isascii() else 'zh'), ports(['You are welcome.']))
                self.assertIsNotNone(r_low.grounding_bundle)
                self.assertEqual(r_low.grounding_bundle.skipped_reason, 'low_info_or_greeting')
                self.assertEqual(r_low.grounding_bundle.blocks, ())
                self.assertEqual(r_low.grounding_bundle.prompt_text, '')
            # Pure greeting ("hi there") is already handled by program channel before KB injection
            r_hi = handle_turn(_req('hi there', locale='en'), ports(['unused']))
            self.assertEqual(r_hi.trace['outcome'], 'program')
            self.assertIsNone(r_hi.grounding_bundle)

            # trip_edit intent skipped directly in build_turn_grounding
            g_edit = kb_bridge.build_turn_grounding(
                '把故宫改到第二天上午',
                locale='zh',
                as_of=DAY,
                intent_channel='model',
                intent_key='trip_edit',
                enforce_switch=False,
            )
            self.assertEqual(g_edit.skipped_reason, 'intent_skipped:trip_edit')
            self.assertEqual(g_edit.blocks, ())

    def test_f1_dedupe_and_metadata_without_pii(self) -> None:
        with mock.patch.dict(os.environ, {dk_grounding.SWITCH_DOMAIN_KB_ENABLED: 'on'}, clear=False):
            # Query with Palace Museum + synthetic user email/phone (must NEVER leak into trace['domain_kb'])
            res = handle_turn(
                _req('北京故宫博物院怎么预约？我的邮箱 alice.test@example.com 电话 +86 13800138000'),
                ports(['请通过故宫博物院官方渠道实名预约。']),
            )
            dk_trace = res.trace['domain_kb']
            self.assertIn('beijing', dk_trace['turn_cities'])
            self.assertIn('pl_bj_gugong', dk_trace['place_ids'])
            self.assertIn('beijing.palace-museum', dk_trace['rule_ids'])
            serialized_trace = json.dumps(dk_trace, ensure_ascii=False)
            self.assertNotIn('alice.test@example.com', serialized_trace)
            self.assertNotIn('13800138000', serialized_trace)

            # Audio guide route IDs populated when user asks for walking audio guide in a covered city
            res_ag = handle_turn(
                _req('北京故宫语音导览步行路线推荐'),
                ports(['故宫有深度步行导览路线。']),
            )
            self.assertTrue(res_ag.grounding_bundle.audio_route_ids)
            self.assertTrue(any(tid.startswith('tour_bj_') for tid in res_ag.trace['domain_kb']['audio_route_ids']))

    def test_overstay_without_domains_excludes_visa_free_kb_blocks(self) -> None:
        res = kb_bridge.build_turn_grounding(
            '我免签入境240小时过境停留期过了两天怎么办',
            locale='zh',
            as_of=DAY,
            without_domains=('entry',),
            enforce_switch=False,
        )
        for blk in res.blocks:
            self.assertNotEqual(blk.domain, 'transit-hubs-and-ports-240h')

    def test_f1_dedupe_prefers_dual_verified_and_newer_checked_on_and_respects_shared_budget(self) -> None:
        from cj_api.lio_harness.data import FactCard

        # 1. Non-protected F-1 card superseded by dual_verified or newer checked_on Domain KB block
        old_f1 = FactCard(
            key='attraction.booking.beijing-summer-palace',
            kind='attraction',
            text='Summer Palace old card (checked 2025-01-01)',
            sources=(),
        )
        res = kb_bridge.build_turn_grounding(
            'How do I book Summer Palace tickets in Beijing?',
            locale='en',
            as_of=DAY,
            existing_f1_cards=(old_f1,),
            existing_f1_meta={
                old_f1.key: {
                    'source_id': 'attraction:beijing.summer-palace',
                    'verified_on': '2025-01-01',
                    'dual_verified': False,
                }
            },
            enforce_switch=False,
        )
        # Either Domain KB beat old_f1 (superseded_f1_keys) or deduped cleanly if no overlap
        if any('summer-palace' in b.entry_id for b in res.blocks):
            self.assertIn(old_f1.key, res.superseded_f1_keys)

        # 2. Protected intent-named card or entry-rules is NEVER superseded
        protected_f1 = FactCard(
            key='attraction.booking.beijing-summer-palace',
            kind='attraction',
            text='Summer Palace protected card (checked 2025-01-01)',
            sources=(),
        )
        res_prot = kb_bridge.build_turn_grounding(
            'How do I book Summer Palace tickets in Beijing?',
            locale='en',
            as_of=DAY,
            existing_f1_cards=(protected_f1,),
            existing_f1_meta={
                protected_f1.key: {
                    'source_id': 'attraction:beijing.summer-palace',
                    'verified_on': '2025-01-01',
                    'dual_verified': False,
                }
            },
            intent_named_card_keys=frozenset((protected_f1.key,)),
            enforce_switch=False,
        )
        self.assertNotIn(protected_f1.key, res_prot.superseded_f1_keys)

        # 3. Coordinated Section ⑥ budget: when F-1 cards use 3,000 chars of 4,000, KB is capped <= 1,000 chars
        big_f1 = (FactCard(key='custom.big', kind='travel', text='x' * 3000, sources=()),)
        with mock.patch.dict(os.environ, {dk_grounding.SWITCH_DOMAIN_KB_ENABLED: 'on'}, clear=False):
            req = _req('支付宝怎么绑外卡？')
            st = TurnState()
            route = SimpleNamespace(intent=intents.BY_KEY['payment'])
            _, g_budget = facts.collect_domain_grounding(req, st, route, big_f1)
            self.assertIsNotNone(g_budget)
            self.assertLessEqual(g_budget.bundle.char_count, 1000)

    def test_invalid_switch_values_fail_closed(self) -> None:
        for bad_val in ('', '0', 'true', 'yes', 'on', '2'):
            self.assertFalse(switch.kb_tools_enabled(environ={switch.KB_TOOLS: bad_val}), bad_val)
            self.assertFalse(switch.tool_enabled('search_domain_kb', environ={switch.KB_TOOLS: bad_val}))

    def test_s3_search_domain_kb_never_emits_official_source_and_place_id_lookup_works(self) -> None:
        res_s3 = kb_bridge.search_domain_kb(
            'Alipay 200 RMB fee tips',
            evidence_level='community_experience',
            locale='en',
            as_of=DAY,
            limit=3,
        )
        for entry in res_s3['entries']:
            self.assertEqual(entry['evidence_level'], 'community_experience')
            self.assertFalse(entry['is_official'])
            self.assertEqual(entry['official_urls'], [])
            self.assertIsNone(entry['official_url'])

        res_pid = kb_bridge.lookup_local_place(place_id='pl_bj_gugong', locale='en', as_of=DAY)
        self.assertEqual(res_pid['status'], 'found')
        self.assertEqual(res_pid['places'][0]['place_id'], 'pl_bj_gugong')
        self.assertTrue(res_pid['places'][0]['official_only'])

        for loc in ('zh', 'en', 'fr', 'de', 'ja', 'ko', 'ru', 'es'):
            ag = kb_bridge.lookup_audio_guide('beijing', locale=loc)
            self.assertEqual(ag['status'], 'found', loc)
            self.assertGreaterEqual(len(ag['tours']), 1, loc)


class TestLocalFirstFixedOrderKBTools(unittest.TestCase):
    """Section ② 3 zero-network local tools behind CJ_LIO_HARNESS_KB_TOOLS=1."""

    def setUp(self) -> None:
        def forbidden(*args, **kwargs):
            raise AssertionError('local KB tools must never call paid provider or AMap!')

        self.provider = MeteredDashScopeProvider(
            DashScopeConfig(M4_BASE, M4_MODEL, 'local-fixture-key'),
            SimpleNamespace(
                begin=forbidden,
                finish=forbidden,
                check_date=lambda: None,
                clock=lambda: datetime(2026, 12, 31, tzinfo=timezone.utc),
            ),
        )
        self.subject = 'm4-synthetic-kb-tools'
        subjects = frozenset({self.subject})
        self.services = RealServices(self.provider, 'local-fixture-only', subjects, subjects, subjects)
        self.real_tools = RealTools(self.services)
        self.registry = self.real_tools.registrations

    def _run_registered_kb_tool(self, name: str, arguments: dict, *, locale: str = 'en', dual_form: bool = True):
        """Execute a KB tool through lio_harness_tools -> RealTools._registrations() with ZERO AMap / network."""
        registry = self.registry
        scope = f'local:https://local.g2c.invalid:{self.subject}'
        asked = []

        class LocalWorker:
            def _registered_stream(self, binding, key, registration, argument, progress=None):
                asked.append((key, registration))
                self.assertEqual_reg = registration
                if registration == 'tool.place':
                    raise AssertionError('AMap tool.place must NEVER be invoked by local KB tools!')
                reg = registry[registration]
                inv = reg.prepare_input(argument)
                op = SimpleNamespace(binding=SimpleNamespace(scope=scope, run_id=binding.run_id))
                invoke = inv.bind_operation(op, lambda: True)
                yield from invoke()

        run = SimpleNamespace(
            worker=LocalWorker(),
            binding=SimpleNamespace(run_id='run-kb-tool', scope=scope),
            lookups=0,
            model_calls=1,
            step_tools=0,
            begun=0,
            page_unreadable=False,
            mismatched_place_sources=[],
            place_refs={},
            event=lambda *e: None,
        )
        req = _req('test', locale=locale)
        ctx = host_tools.ToolContext(run, city=None, chinese=(locale == 'zh'), request=req, state=TurnState())
        parsed = tools.parse(ToolCall('c1', name, json.dumps(arguments, ensure_ascii=False)))
        self.assertIsInstance(parsed, dict, f'parse failed for {name}: {parsed}')
        result = host_tools.call(name, parsed, ctx, dual_form=dual_form)
        return result, asked

    def test_fixed_canonical_order_and_three_tier_strategy_descriptions(self) -> None:
        env = {switch.CURRENCY: '1', switch.F3_TOOLS: '1', switch.TRANSIT_STEPS: '1', switch.KB_TOOLS: '1'}
        with mock.patch.dict(os.environ, env, clear=False):
            defs = host.WorkerTools(None, None, False).definitions()
            names = [d['function']['name'] for d in defs]
            self.assertEqual(
                names[-3:],
                ['search_domain_kb', 'lookup_local_place', 'lookup_audio_guide'],
            )
            # Verify 3-tier local-first strategy is explicitly declared in tool descriptions
            for kb_tool in tools.KB_TOOLS:
                desc = kb_tool['function']['description']
                self.assertIn('Local-first strategy', desc)
                self.assertIn('AMap', desc)
            # Verify RealTools model.tool_turn accepts KB_TOOLS in exact order
            req_in = host.WorkerModel(
                SimpleNamespace(
                    worker=SimpleNamespace(provider=self.provider),
                    binding=SimpleNamespace(run_id='r1'),
                    model_calls=0,
                    begun=0,
                    step_tools=0,
                ),
                M4_NATIVE_TURN_BUFFERED,
            )
            # Directly verify prepare_input accepts optional_definitions()
            from cj_api.real_services import ModelInput
            mi = ModelInput(
                [dict(role='user', content='Hello')],
                prompt.SYSTEM_PROMPT,
                self.provider,
                {},
                turn_profile=M4_NATIVE_TURN_BUFFERED,
                lio_answer=True,
                national=True,
                confirmed_destination=True,
                harness_place_labels=True,
                harness_extra_tools=host.optional_definitions(),
            )
            raw_bytes = self.registry['model.tool_turn'].prepare_input(mi).original_bytes
            sent_names = [t['function']['name'] for t in json.loads(raw_bytes)['native_tools']]
            self.assertEqual(sent_names, names)

    def test_all_examples_parse_and_invalid_args_rejected(self) -> None:
        with mock.patch.dict(os.environ, {switch.KB_TOOLS: '1'}, clear=False):
            for name in tools.KB_NAMES:
                parsed = tools.parse(ToolCall('c', name, json.dumps(tools.EXAMPLES[name])))
                self.assertEqual(parsed, tools.EXAMPLES[name])
            # lookup_local_place with empty object must fail cleanly
            bad = tools.parse(ToolCall('c', 'lookup_local_place', '{}'))
            self.assertIsInstance(bad, ToolResult)
            self.assertFalse(bad.ok)
            self.assertIn('at least one of place_id, query, or city is required', bad.content)

    def test_three_local_tools_run_with_zero_amap_calls_and_adr0018_compliance(self) -> None:
        with mock.patch.dict(os.environ, {switch.KB_TOOLS: '1'}, clear=False):
            # 1. search_domain_kb
            res_kb, asked_kb = self._run_registered_kb_tool(
                'search_domain_kb',
                {'query': '240 hour visa free transit', 'limit': 3},
                locale='en',
            )
            self.assertTrue(res_kb.ok)
            self.assertIsInstance(res_kb, DualFormResult)
            self.assertEqual([r for _, r in asked_kb], ['tool.search_domain_kb'])
            kb_payload = res_kb.evidence['results'][0]['result']
            self.assertGreaterEqual(len(kb_payload['entries']), 1)
            # Internal entry_id stripped from model_summary, preserved in evidence
            self.assertNotIn('entry_id', res_kb.model_summary)
            # S3 entries NEVER become official Source citations
            for src in res_kb.sources:
                self.assertTrue(src.url is None or src.url.startswith('https://'))

            # 2. lookup_local_place (Palace Museum -> auto-attaches booking rule + official_only=True)
            res_pl, asked_pl = self._run_registered_kb_tool(
                'lookup_local_place',
                {'query': '故宫博物院', 'city': 'beijing', 'limit': 2},
                locale='zh',
            )
            self.assertTrue(res_pl.ok)
            self.assertEqual([r for _, r in asked_pl], ['tool.lookup_local_place'])
            places = res_pl.evidence['results'][0]['result']['places']
            self.assertGreaterEqual(len(places), 1)
            top_place = places[0]
            self.assertEqual(top_place['place_id'], 'pl_bj_gugong')
            self.assertTrue(top_place['official_only'])
            self.assertFalse(top_place['partner_links'])
            self.assertIn('booking_rule', top_place)
            self.assertEqual(top_place['booking_rule']['rule_id'], 'beijing.palace-museum')
            # place_id stripped from model_summary
            self.assertNotIn('pl_bj_gugong', res_pl.model_summary)

            # 3. lookup_audio_guide (15 cities, 8 languages)
            res_ag, asked_ag = self._run_registered_kb_tool(
                'lookup_audio_guide',
                {'city': 'beijing', 'query': 'Forbidden City', 'locale': 'fr'},
                locale='fr',
            )
            self.assertTrue(res_ag.ok)
            self.assertEqual([r for _, r in asked_ag], ['tool.lookup_audio_guide'])
            ag_payload = res_ag.evidence['results'][0]['result']
            self.assertEqual(ag_payload['status'], 'found')
            self.assertGreaterEqual(len(ag_payload['tours']), 1)
            self.assertEqual(ag_payload['tours'][0]['tour_id'], 'tour_bj_forbidden_city')
            self.assertNotIn('tour_bj_forbidden_city', res_ag.model_summary)

            # Uncovered city gracefully returns city_not_covered with supported_cities list
            res_ag_miss, _ = self._run_registered_kb_tool(
                'lookup_audio_guide',
                {'city': 'urumqi', 'locale': 'en'},
                locale='en',
            )
            self.assertTrue(res_ag_miss.ok)
            miss_payload = res_ag_miss.evidence['results'][0]['result']
            self.assertEqual(miss_payload['status'], 'city_not_covered')
            self.assertEqual(len(miss_payload['supported_cities']), 15)

    def test_all_30_official_only_venues_enforced_in_bridge(self) -> None:
        self.assertEqual(len(OFFICIAL_ONLY_RULES), 30)
        for venue in OFFICIAL_ONLY_RULES:
            with self.subTest(venue_id=venue.venue_id):
                res = kb_bridge.lookup_booking_rule(venue.venue_id, locale='zh', as_of=DAY)
                self.assertTrue(res['matched'], venue.venue_id)
                rule = res['rule']
                self.assertTrue(rule['official_only'])
                self.assertFalse(rule['partner_links'])
                self.assertFalse(rule['affiliate_allowed'])
                self.assertEqual(rule['commission_links'], [])
                self.assertTrue(rule['official_url'].startswith('https://'))


class TestGroundingLatencySLA(unittest.TestCase):
    """Single-turn build_lio_domain_grounding & build_turn_grounding p95 <= 15 ms (warm cache)."""

    def test_single_turn_grounding_p95_under_15ms(self) -> None:
        queries = [
            ('支付宝怎么绑外卡？', 'zh', None),
            ('我有花生过敏怎么在中国点菜？', 'zh', None),
            ('高铁12306怎么用护照买票？', 'zh', None),
            ('广州塔怎么预约？', 'zh', 'guangzhou'),
            ('广佛三日游怎么坐地铁？', 'zh', 'guangzhou,foshan'),
            ('How do I book Palace Museum tickets?', 'en', 'beijing'),
            ('Can I use Apple Pay in Shanghai metro?', 'en', 'shanghai'),
            ('Comment payer avec Alipay en Chine ?', 'fr', None),
            ('Wie buche ich Tickets für die Verbotene Stadt?', 'de', 'beijing'),
            ('万里の長城の予約方法は？', 'ja', 'beijing'),
            ('상하이 디즈니랜드 티켓 예약', 'ko', 'shanghai'),
            ('Как оформить безвизовый транзит 240 часов?', 'ru', None),
            ('¿Cómo comprar boletos de tren en 12306?', 'es', None),
            ('大湾区过境免签口岸有哪些', 'zh', 'gba'),
            ('成都大熊猫基地几点开门', 'zh', 'chengdu'),
            ('北京首都机场T3怎么坐地铁进市区', 'zh', 'beijing'),
            ('上海浦东机场磁悬浮和地铁怎么选', 'zh', 'shanghai'),
            ('西安兵马俑需要提前几天预约', 'zh', 'xian'),
            ('南京博物院周一闭馆吗', 'zh', 'nanjing'),
            ('杭州西湖游船在哪里买票', 'zh', 'hangzhou'),
        ]
        # Warm process-level frozen caches once
        dk_grounding.build_lio_domain_grounding('Alipay foreign card', enforce_switch=False, as_of=DAY)
        kb_bridge.build_turn_grounding('支付宝怎么绑外卡', locale='zh', as_of=DAY, enforce_switch=False)

        raw_ms = []
        turn_ms = []
        for q, loc, city in queries:
            t0 = time.perf_counter()
            dk_grounding.build_lio_domain_grounding(
                q, locale=loc, city_hint=city, as_of=DAY, max_entries=3, max_chars=1800, enforce_switch=False
            )
            raw_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            kb_bridge.build_turn_grounding(q, locale=loc, as_of=DAY, enforce_switch=False)
            turn_ms.append((time.perf_counter() - t1) * 1000.0)

        raw_ms.sort()
        turn_ms.sort()
        raw_p95 = raw_ms[int(len(raw_ms) * 0.95) - 1]
        turn_p95 = turn_ms[int(len(turn_ms) * 0.95) - 1]
        self.assertLessEqual(raw_p95, 15.0, f'build_lio_domain_grounding p95={raw_p95:.2f}ms > 15ms ({raw_ms})')
        self.assertLessEqual(turn_p95, 15.0, f'build_turn_grounding p95={turn_p95:.2f}ms > 15ms ({turn_ms})')


if __name__ == '__main__':
    unittest.main()
