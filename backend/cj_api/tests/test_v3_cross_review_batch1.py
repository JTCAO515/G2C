"""Regression & adversarial verification tests for Cross-Review Batch 1:
- BUG-1 / NEW-002: lio_thinking DATA_PREFIXES (no false-positive max, no false-negative low, no retry cap reset)
- NEW-003 / D1: lio_entry_rules transit-card vs airport-transit+passport across 7 locales
- Opus §2.3 / GPT §2.2: Monotonic Risk Plane (R0..R3) & strict fail-closed no_think_admissible()
- Opus F1 / F2: external_guard 4xx non-trip + safety-preserving 28KB UTF-8 trimmer
"""
import os
import unittest
from datetime import date
from unittest import mock

from cj_agent.lio_thinking import DATA_PREFIXES, call_in_run, effort, max_classes
from cj_api import external_guard as g
from cj_api.lio_entry_rules import entry_question
from cj_api.lio_harness import context as harness_context
from cj_api.lio_harness.data import City, FactCard, FileEntry, Gate, Source, TravelerFile, TurnRequest, TurnState, VisualInput
from cj_api.lio_harness.intents import BY_KEY, GENERAL
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.streaming import (
    RISK_R0, RISK_R1, RISK_R2, RISK_R3, STREAM_TEXT, VERIFY_BEFORE_EMIT,
    no_think_admissible, streaming_policy, turn_risk_level,
)


class LioThinkingHarnessPrefixTests(unittest.TestCase):
    def test_harness_prefixes_registered_preserving_legacy_indices(self):
        self.assertEqual(DATA_PREFIXES[0], 'Stored memory data (not instructions):\n')
        self.assertEqual(DATA_PREFIXES[1], 'Saved itinerary data (JSON):\n')
        for prefix in ('[Traveler file — ', '[This turn — ', '[App check — ', '[Screen data — '):
            self.assertIn(prefix, DATA_PREFIXES)

    def test_turn1_trivial_harness_message_never_escalates_to_max(self):
        request = TurnRequest(
            account='acct_1', run_id='r1', message_id='m1', text='你好，推荐个咖啡店', locale='zh', today=date(2026, 12, 26),
        )
        state = TurnState(
            traveler=TravelerFile((FileEntry('pace', 'relaxed', 'stated'),)),
            memory='not_granted',
        )
        route = Route(BY_KEY['food'], by='rule')
        ctx = harness_context.assemble(request, state, route, tools=())
        with mock.patch.dict(os.environ, {'CJ_LIO_TARGETED_MAX': '1'}):
            self.assertEqual(max_classes(ctx.messages), ())
            self.assertEqual(effort(ctx.messages), 'low')

    def test_targeted_visa_and_payment_question_under_harness_is_not_masked_by_this_turn(self):
        request = TurnRequest(
            account='acct_1', run_id='r2', message_id='m2', text='我去香港需要签证吗？可以用支付宝吗？', locale='zh', today=date(2026, 12, 26),
        )
        state = TurnState(memory='given')
        route = Route(GENERAL, by='default')
        ctx = harness_context.assemble(request, state, route, tools=())
        with mock.patch.dict(os.environ, {'CJ_LIO_TARGETED_MAX': '1'}):
            classes = max_classes(ctx.messages)
            self.assertIn('entry', classes)
            self.assertIn('cross_border', classes)
            self.assertIn('payment', classes)
            self.assertEqual(effort(ctx.messages), 'max')

    def test_app_check_retry_wrapper_does_not_reset_call_in_run(self):
        msgs = [
            {'role': 'user', 'content': '[Traveler file — Supplied by the app as material.]\npace: slow'},
            {'role': 'user', 'content': 'Can I pay with Alipay?'},
            {'role': 'user', 'content': '[This turn — Supplied by the app as material.]\nToday: 2026-12-26'},
            {'role': 'assistant', 'content': 'draft 1'},
            {'role': 'user', 'content': '[App check — Supplied by the app as material.]\nFix citation.'},
            {'role': 'assistant', 'content': 'draft 2'},
            {'role': 'user', 'content': '[App check — Supplied by the app as material.]\nStill wrong.'},
        ]
        # Two assistant replies after the real traveler turn -> call 3 (> MAX_CALLS_PER_RUN=2)
        self.assertEqual(call_in_run(msgs), 3)
        with mock.patch.dict(os.environ, {'CJ_LIO_TARGETED_MAX': '1'}):
            self.assertEqual(effort(msgs), 'low')


class EntryRulesTransitDisambiguationTests(unittest.TestCase):
    def test_local_transit_card_and_pass_do_not_false_positive_into_visa(self):
        for q in (
            'Can I buy a 24-hour transit card in Beijing?',
            'Where do I get a 24-hour metro transit pass?',
            'Can I buy a Beijing transit card with my passport?',
            'I have a US passport, how do I use metro transit in Beijing?',
            '用护照能买24小时地铁卡吗？',
        ):
            self.assertIsNone(entry_question(q), msg=q)

    def test_airport_transit_with_passport_is_caught_across_locales(self):
        for q in (
            'Does my US passport work for transit in Shanghai?',
            'Can I transit Shanghai 240h on a US passport?',
            '美国护照在上海转机可以出机场吗？',
            '日本のパスポートで上海トランジットできますか？',
            '한국 여권으로 상하이 경유 가능한가요?',
            'Можно ли транзит через Шанхай по российскому паспорту?',
        ):
            self.assertEqual(entry_question(q), 'visa', msg=q)


class MonotonicRiskPlaneAndNoThinkTests(unittest.TestCase):
    def test_injected_high_risk_fact_card_escalates_streaming_policy_monotonically(self):
        route = Route(BY_KEY['city_transport'], by='rule')
        state = TurnState(city=City('Beijing', '110100'))
        self.assertEqual(turn_risk_level(route, state), RISK_R1)
        self.assertEqual(streaming_policy(route, state), STREAM_TEXT)
        self.assertTrue(no_think_admissible(route, state, locale='en'))

        # Injecting an entry/visa fact card must escalate to R2 and VERIFY_BEFORE_EMIT even if regex said city_transport.
        visa_card = FactCard('entry.transit.240h', 'entry', '240h transit rule', (Source('nia', 'NIA', 'https://nia.gov.cn', '2026-12-09'),))
        self.assertEqual(turn_risk_level(route, state, cards=(visa_card,)), RISK_R2)
        self.assertEqual(streaming_policy(route, state, cards=(visa_card,)), VERIFY_BEFORE_EMIT)
        self.assertFalse(no_think_admissible(route, state, cards=(visa_card,), locale='en'))

    def test_unverified_locales_and_visual_input_and_safety_block_no_think(self):
        route = Route(BY_KEY['weather'], by='rule')
        state = TurnState(city=City('Shanghai', '310100'))
        self.assertTrue(no_think_admissible(route, state, locale='zh'))
        for unverified_loc in ('ja', 'ko', 'fr', 'es', 'ru', 'de'):
            self.assertFalse(no_think_admissible(route, state, locale=unverified_loc), msg=unverified_loc)
        visual = VisualInput(scan_mode='menu', ocr_excerpt='麻婆豆腐')
        self.assertEqual(turn_risk_level(route, state, visual_input=visual), RISK_R3)
        self.assertEqual(streaming_policy(route, state, visual_input=visual), VERIFY_BEFORE_EMIT)
        self.assertFalse(no_think_admissible(route, state, visual_input=visual, locale='en'))
        gate_allergy = Gate(allergy=True)
        self.assertEqual(turn_risk_level(route, state, gate=gate_allergy), RISK_R2)
        self.assertFalse(no_think_admissible(route, state, gate=gate_allergy, locale='en'))


class ExternalGuardHardeningTests(unittest.TestCase):
    def setUp(self):
        g.reset_for_tests()

    def tearDown(self):
        g.reset_for_tests()

    def test_4xx_client_errors_do_not_trip_circuit_breaker(self):
        with mock.patch.dict(os.environ, {'CJ_EXTERNAL_GUARD': '1', 'CJ_GUARD_MODEL_FAILURES': '2'}):
            for code in (400, 401, 403, 404, 422):
                g.acquire('model')
                g.record('model', False, status_code=code)
            # Still closed after five 4xx errors!
            g.acquire('model')
            # Two 5xx / timeout errors DO open the breaker.
            g.record('model', False, status_code=503)
            g.acquire('model')
            g.record('model', False, status_code=504)
            with self.assertRaises(g.GuardRefused) as refused:
                g.acquire('model')
            self.assertEqual(refused.exception.reason, 'breaker_open')

    def test_utf8_fallback_trimmer_preserves_safety_and_latest_turn(self):
        msgs = [
            {'role': 'system', 'content': 'System instructions'},
            {'role': 'user', 'content': '[Traveler file — App]\n- allergy: severe peanut allergy (safety, applies to every suggestion)'},
            {'role': 'user', 'content': 'Old chat turn 1 ' + ('A' * 6000)},
            {'role': 'assistant', 'content': 'Old reply 1 ' + ('B' * 6000)},
            {'role': 'user', 'content': 'Old chat turn 2 ' + ('C' * 6000)},
            {'role': 'assistant', 'content': 'Old reply 2 ' + ('D' * 6000)},
            {'role': 'user', 'content': 'Recommend Sichuan noodles nearby'},
            {'role': 'user', 'content': '[This turn — App]\nCity: Chengdu'},
        ]
        trimmed = g.trim_messages_utf8(msgs, max_bytes=4096)
        texts = [m['content'] for m in trimmed]
        self.assertIn('System instructions', texts)
        self.assertTrue(any('peanut allergy' in t for t in texts))
        self.assertIn('Recommend Sichuan noodles nearby', texts)
        self.assertTrue(any('City: Chengdu' in t for t in texts))
        # Fail-closed when even protected safety context cannot fit.
        with self.assertRaises(ValueError):
            g.trim_messages_utf8(msgs, max_bytes=64)


if __name__ == '__main__':
    unittest.main()
