"""Unit tests for the closed-enum classifier contract, thinking levels, and router integration (#2688)."""
from collections.abc import Mapping
from datetime import date
import json
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from cj_api.lio_harness import TurnRequest, TurnState, classify, intents, router  # noqa: E402
from cj_api.lio_harness.data import Gate  # noqa: E402
from cj_api.lio_harness.classify import (  # noqa: E402
    ALLOWED_INTENTS,
    ClassifyResult,
    build_classify_request,
    classify_intent,
    classify_schema,
    may_consult_in_planning,
    parse_classify_output,
)


def _req(text='故宫值得去吗', *, locale='zh', entry=None):
    return TurnRequest('run-secret-1', 'acct-secret-1', 'msg-secret-1', text, locale, date(2026, 12, 22), entry=entry)


def _raw_result(**overrides):
    obj = object.__new__(ClassifyResult)
    defaults = {
        'intent': 'general',
        'confidence': None,
        'fallback_reason': None,
        'is_plain_fact_consult': None,
        'thinking_level': intents.GENERAL.effort,
        'budget_tier': intents.BUDGET_TIERS[intents.GENERAL.effort],
        'source': 'classify',
    }
    defaults.update(overrides)
    for key, value in defaults.items():
        object.__setattr__(obj, key, value)
    return obj


class _BadMap(Mapping):
    def __getitem__(self, key):
        raise RuntimeError('secret-123')

    def __iter__(self):
        return iter(('intent',))

    def __len__(self):
        return 1


class IntentSingleSourceOfTruth(unittest.TestCase):
    def test_classifiable_keys_only_model_channel(self):
        expected = tuple(i.key for i in intents.INTENTS if i.channel == 'model')
        self.assertEqual(ALLOWED_INTENTS, expected)
        self.assertEqual(ALLOWED_INTENTS[-1], 'general')
        for forbidden in ('emergency', 'overstay', 'decline', 'memory_command', 'memory_query', 'about_lio', 'trip_plan', 'trip_edit'):
            self.assertNotIn(forbidden, ALLOWED_INTENTS)

    def test_thinking_specs_match_intents_table(self):
        self.assertEqual(set(intents.THINKING_SPECS), set(intents.BY_KEY))
        for intent in intents.INTENTS:
            spec = intents.thinking_spec(intent.key)
            self.assertEqual(spec.effort, intent.effort)
            self.assertEqual(spec.step_limit, intent.step_limit)
            self.assertEqual(spec.budget_tier, intents.BUDGET_TIERS[intent.effort])
            self.assertEqual(classify.thinking_level(intent.key), intent.effort)
            self.assertEqual(classify.thinking_spec(intent.key), spec)
        # Unknown key falls back cleanly to general.
        self.assertEqual(classify.thinking_spec('unknown'), intents.THINKING_SPECS['general'])
        self.assertEqual(classify.thinking_level('unknown'), intents.GENERAL.effort)
        # Read-only mapping cannot be mutated by callers.
        with self.assertRaises(TypeError):
            intents.THINKING_SPECS['food'] = intents.THINKING_SPECS['general']

    def test_table_version_preserved(self):
        self.assertEqual(intents.TABLE_VERSION, 'intents.2')


class ClassifyContract(unittest.TestCase):
    def test_schema_and_prompt_use_closed_enum(self):
        schema = classify_schema()
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['intent']['enum'], list(ALLOWED_INTENTS))
        self.assertIn('is_plain_fact_consult', schema['properties'])
        for key in ALLOWED_INTENTS:
            self.assertIn(key, classify.CLASSIFY_SYSTEM_PROMPT)
        req = build_classify_request(_req('上海の天気はどうですか？', locale='ja'), TurnState())
        self.assertEqual(req.purpose, 'route')
        self.assertFalse(req.allow_tools)
        self.assertEqual(req.tools, ())
        self.assertEqual(req.effort, 'low')
        self.assertEqual(req.messages, ({'role': 'user', 'content': '上海の天気はどうですか？'},))

    def test_accepts_valid_enum_string_mapping_json_and_result(self):
        for raw, want_intent, want_conf, want_fact in (
            ('food', 'food', None, None),
            ('  city_transport  ', 'city_transport', None, None),
            ({'intent': 'payment', 'confidence': 0.85, 'is_plain_fact_consult': True}, 'payment', 0.85, True),
            ('{"intent":"weather","confidence":0.9,"is_plain_fact_consult":false}', 'weather', 0.9, False),
            ({'intent': 'general', 'confidence': 1}, 'general', 1.0, None),
            (ClassifyResult(intent='entry_policy', confidence=0.7, is_plain_fact_consult=True), 'entry_policy', 0.7, True),
        ):
            with self.subTest(raw=raw):
                res = parse_classify_output(raw)
                self.assertTrue(res.accepted)
                self.assertEqual(res.intent, want_intent)
                self.assertEqual(res.confidence, want_conf)
                self.assertEqual(res.is_plain_fact_consult, want_fact)
                self.assertIsNone(res.fallback_reason)
                self.assertEqual(res.thinking_level, intents.thinking_level(want_intent))
                self.assertEqual(res.budget_tier, intents.thinking_spec(want_intent).budget_tier)

    def test_disallowed_channel_and_invalid_intent_fail_closed(self):
        for key in ('emergency', 'overstay', 'decline', 'memory_command', 'memory_query', 'about_lio', 'trip_plan'):
            res = parse_classify_output(key)
            self.assertFalse(res.accepted)
            self.assertEqual((res.intent, res.fallback_reason, res.is_plain_fact_consult), ('general', 'disallowed_channel', None))
        for bad in ('made_up', 'trip_edit', '', '   ', 'Sure, the intent is food.'):
            res = parse_classify_output(bad)
            self.assertFalse(res.accepted)
            self.assertEqual((res.intent, res.fallback_reason), ('general', 'invalid_intent'))

    def test_malformed_outputs_fail_closed_without_leakage(self):
        bad_payloads = (
            None,
            123,
            True,
            ['food'],
            {'confidence': 0.8},
            {'intent': 'food', 'extra': 'leak-secret'},
            {'intent': 123},
            {'intent': 'food', 'confidence': 1.5},
            {'intent': 'food', 'confidence': -0.1},
            {'intent': 'food', 'confidence': True},
            {'intent': 'food', 'confidence': float('nan')},
            {'intent': 'food', 'confidence': float('inf')},
            {'intent': 'food', 'confidence': float('-inf')},
            {'intent': 'food', 'confidence': 10**400},
            {'intent': 'food', 'is_plain_fact_consult': 'true'},
            {'intent': 'food', 'is_plain_fact_consult': 1},
            '{"intent":"food","intent":"payment"}',
            r'{"intent":"food","\u0069ntent":"payment"}',
            '{"intent":"food","confidence":NaN}',
            '{"intent":"food","confidence":Infinity}',
            '{"intent":"food","confidence":-Infinity}',
            '{"intent":"food","confidence":' + '9' * 400 + '}',
            '{"intent":"food","confidence":1' + '0' * 4299 + '}',
            '{not valid json',
            _raw_result(intent='decline', fallback_reason=None),
            _raw_result(intent='food', confidence=float('nan')),
            _raw_result(intent='food', confidence=0.8, source='none'),
            ClassifyResult(intent='general', fallback_reason='unconfigured', source='none'),
        )
        for raw in bad_payloads:
            with self.subTest(raw=raw):
                res = parse_classify_output(raw)
                self.assertEqual(res.intent, 'general')
                self.assertIsNone(res.is_plain_fact_consult)
                self.assertIsNotNone(res.fallback_reason)
                trace_json = json.dumps(res.as_trace(), ensure_ascii=False)
                self.assertNotIn('leak-secret', trace_json)

        neg_zero = parse_classify_output('{"intent":"food","confidence":-0.0}')
        self.assertTrue(neg_zero.accepted)
        self.assertEqual(neg_zero.confidence, 0.0)
        self.assertEqual(math.copysign(1.0, neg_zero.confidence), 1.0)

        for huge in (
            10**400,
            float('inf'),
            float('-inf'),
        ):
            with self.subTest(min_confidence=huge):
                with self.assertRaises(ValueError):
                    parse_classify_output('food', min_confidence=huge)
                with self.assertRaises(ValueError):
                    classify_intent(_req(), TurnState(), None, min_confidence=huge)
                with self.assertRaises(ValueError):
                    may_consult_in_planning(ClassifyResult(intent='food', confidence=0.8), min_confidence=huge)

        for huge_json in (
            '{"intent":"food","confidence":' + '9' * 400 + '}',
            '{"intent":"food","confidence":1' + '0' * 4299 + '}',
        ):
            with self.subTest(huge_json_len=len(huge_json)):
                res = classify_intent(_req(), TurnState(), lambda rq, st, payload=huge_json: payload)
                self.assertEqual((res.intent, res.fallback_reason, res.source), ('general', 'invalid_output', 'classify'))
                route = router.route_intent(_req('故宫值得去吗'), TurnState(), Gate(),
                                            classify=lambda rq, st, payload=huge_json: payload)
                self.assertEqual((route.intent.key, route.by, route.route_source, route.classify_fallback),
                                 ('general', 'default', 'classify', 'invalid_output'))

    def test_classify_result_validates_on_construction(self):
        for kwargs in (
            {'intent': 'decline'},
            {'intent': 'made_up'},
            {'intent': 'food', 'confidence': float('nan')},
            {'intent': 'food', 'confidence': 10**400},
            {'intent': 'food', 'confidence': True},
            {'intent': 'food', 'confidence': 1.2},
            {'intent': 'food', 'is_plain_fact_consult': 1},
            {'intent': 'food', 'source': 'other'},
            {'intent': 'food', 'source': 'none'},
            {'intent': 'general', 'fallback_reason': 'error', 'source': 'none'},
            {'intent': 'general', 'fallback_reason': 'unconfigured', 'source': 'classify'},
            {'intent': 'general', 'fallback_reason': 'bogus'},
            {'intent': 'food', 'fallback_reason': 'error'},
            {'intent': 'general', 'fallback_reason': 'error', 'is_plain_fact_consult': True},
            {'intent': 'food', 'thinking_level': 'unknown'},
            {'intent': 'food', 'thinking_level': 'low', 'budget_tier': 'deep'},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    ClassifyResult(**kwargs)
        valid = ClassifyResult(intent='food', confidence=-0.0)
        self.assertEqual(valid.confidence, 0.0)
        self.assertEqual(math.copysign(1.0, valid.confidence), 1.0)
        self.assertEqual(
            ClassifyResult(intent='general', fallback_reason='unconfigured', source='none').source,
            'none',
        )

    def test_low_confidence_threshold_fails_closed(self):
        res = parse_classify_output({'intent': 'food', 'confidence': 0.4, 'is_plain_fact_consult': True}, min_confidence=0.6)
        self.assertEqual((res.intent, res.fallback_reason, res.confidence, res.is_plain_fact_consult),
                         ('general', 'low_confidence', 0.4, None))
        missing = parse_classify_output('food', min_confidence=0.6)
        self.assertEqual((missing.intent, missing.fallback_reason, missing.confidence), ('general', 'low_confidence', None))
        ok = parse_classify_output({'intent': 'food', 'confidence': 0.6}, min_confidence=0.6)
        self.assertTrue(ok.accepted)
        self.assertEqual(ok.intent, 'food')

    def test_unconfigured_timeout_and_exception_fail_closed_without_leakage(self):
        req = _req('我的私人秘密原话 13800138000')
        st = TurnState()
        self.assertEqual(classify_intent(req, st, None).fallback_reason, 'unconfigured')
        self.assertEqual(classify_intent(req, st, None).source, 'none')
        self.assertEqual(classify_intent(req, st, 'not-callable').fallback_reason, 'invalid_output')

        def boom_timeout(request, state):
            raise TimeoutError(f'timeout on {request.text} {request.account}')

        def boom_err(request, state):
            raise RuntimeError(f'boom on {request.text} {request.message_id}')

        def bad_map_port(request, state):
            return _BadMap()

        for fn, expected in ((boom_timeout, 'timeout'), (boom_err, 'error'), (bad_map_port, 'error')):
            res = classify_intent(req, st, fn)
            self.assertEqual((res.intent, res.fallback_reason, res.source), ('general', expected, 'classify'))
            blob = json.dumps(res.as_trace(), ensure_ascii=False)
            for secret in ('13800138000', 'acct-secret-1', 'msg-secret-1', 'run-secret-1', '我的私人秘密原话', 'secret-123'):
                self.assertNotIn(secret, blob)

    def test_may_consult_in_planning_for_multilingual_turns(self):
        good = parse_classify_output({'intent': 'weather', 'confidence': 0.85, 'is_plain_fact_consult': True})
        self.assertTrue(may_consult_in_planning(good, min_confidence=0.6))
        self.assertFalse(may_consult_in_planning(good, min_confidence=0.9))
        no_flag = parse_classify_output({'intent': 'weather', 'confidence': 0.95})
        self.assertFalse(may_consult_in_planning(no_flag))
        false_flag = parse_classify_output({'intent': 'weather', 'confidence': 0.95, 'is_plain_fact_consult': False})
        self.assertFalse(may_consult_in_planning(false_flag))
        fallback = parse_classify_output({'intent': 'trip_plan', 'confidence': 0.99, 'is_plain_fact_consult': True})
        self.assertFalse(may_consult_in_planning(fallback))


class RouterClassifyIntegration(unittest.TestCase):
    def test_classify_none_preserves_default_route_fields(self):
        route = router.route_intent(_req('故宫值得去吗'), TurnState(), Gate())
        self.assertEqual(route.intent.key, 'general')
        self.assertEqual(route.by, 'default')
        self.assertIsNone(route.route_source)
        self.assertIsNone(route.classify_fallback)

    def test_rule_fast_path_never_calls_classify(self):
        def must_not_call(request, state):
            self.fail('classify must not be called on deterministic rule hits')

        for text, want in (
            ('明天上海天气怎么样', 'weather'),
            ('附近有什么好吃的', 'food'),
            ('从浦东机场到外滩怎么去', 'city_transport'),
            ('支付宝绑不上外国卡怎么办', 'payment'),
            ('Do I need a visa for China?', 'entry_policy'),
            ('帮我规划北京三天的行程', 'trip_plan'),
            ('你是谁', 'about_lio'),
        ):
            with self.subTest(text=text):
                route = router.route_intent(_req(text), TurnState(), Gate(), classify=must_not_call)
                self.assertEqual(route.intent.key, want)
                self.assertIsNone(route.route_source)
                self.assertIsNone(route.classify_fallback)

        for label, req, state, gate, memory_intent, want in (
            ('emergency', _req('故宫值得去吗'), TurnState(), Gate(risk='emergency', keys=('crisis',)), None, 'emergency'),
            ('overstay', _req('故宫值得去吗'), TurnState(), Gate(risk='emergency', keys=('overstay',)), None, 'overstay'),
            ('decline', _req('故宫值得去吗'), TurnState(), Gate(risk='decline', keys=('decline',)), None, 'decline'),
            ('entry', _req('故宫值得去吗', entry='food'), TurnState(), Gate(), None, 'food'),
            ('legacy_planning_open', _req('故宫值得去吗'), TurnState(legacy_planning_open=True), Gate(), None, 'trip_plan'),
            ('memory_command', _req('故宫值得去吗'), TurnState(), Gate(), lambda rq, st: 'memory_command', 'memory_command'),
            ('memory_query', _req('故宫值得去吗'), TurnState(), Gate(), lambda rq, st: 'memory_query', 'memory_query'),
        ):
            for ambig in (False, True):
                with self.subTest(path=label, classify_ambiguous=ambig):
                    route = router.route_intent(
                        req, state, gate,
                        classify=must_not_call,
                        memory_intent=memory_intent,
                        classify_ambiguous=ambig,
                    )
                    self.assertEqual(route.intent.key, want)
                    self.assertIsNone(route.route_source)
                    self.assertIsNone(route.classify_fallback)

    def test_default_miss_calls_classify_and_records_route_source(self):
        route = router.route_intent(
            _req('故宫值得去吗'),
            TurnState(),
            Gate(),
            classify=lambda req, st: {'intent': 'food', 'confidence': 0.88, 'is_plain_fact_consult': True},
        )
        self.assertEqual(route.intent.key, 'food')
        self.assertEqual(route.by, 'model')
        self.assertEqual(route.route_source, 'classify')
        self.assertIsNone(route.classify_fallback)

    def test_classify_failure_records_fallback_and_stays_general(self):
        def raise_timeout(req, st):
            raise TimeoutError('timed out')

        route = router.route_intent(_req('故宫值得去吗'), TurnState(), Gate(), classify=raise_timeout)
        self.assertEqual(route.intent.key, 'general')
        self.assertEqual(route.by, 'default')
        self.assertEqual(route.route_source, 'classify')
        self.assertEqual(route.classify_fallback, 'timeout')

        bad = router.route_intent(_req('故宫值得去吗'), TurnState(), Gate(), classify=lambda req, st: 'decline')
        self.assertEqual((bad.intent.key, bad.by, bad.route_source, bad.classify_fallback),
                         ('general', 'default', 'classify', 'disallowed_channel'))

    def test_ambiguous_multi_row_opt_in_only(self):
        text = '打车后怎么用微信支付？'  # matches both city_transport and payment -> GENERAL
        off = router.route_intent(_req(text), TurnState(), Gate(), classify=lambda req, st: self.fail('unexpected call'))
        self.assertEqual((off.intent.key, off.by, off.route_source), ('general', 'rule', None))

        on = router.route_intent(
            _req(text), TurnState(), Gate(),
            classify=lambda req, st: {'intent': 'payment', 'confidence': 0.9},
            classify_ambiguous=True,
        )
        self.assertEqual((on.intent.key, on.by, on.route_source, on.classify_fallback), ('payment', 'model', 'classify', None))

        on_fb = router.route_intent(
            _req(text), TurnState(), Gate(),
            classify=lambda req, st: 'invalid_key',
            classify_ambiguous=True,
        )
        self.assertEqual((on_fb.intent.key, on_fb.by, on_fb.route_source, on_fb.classify_fallback),
                         ('general', 'rule', 'classify', 'invalid_intent'))


if __name__ == '__main__':
    unittest.main()
