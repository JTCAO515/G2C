"""End-to-end L1 consolidation tests for M-1 intent table (#2652)."""
import ast
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from cj_api import lio_harness_host  # noqa: E402
from cj_api.lio_harness import (  # noqa: E402
    TurnRequest,
    TurnState,
    contracts,
    data,
    handle_turn,
    intents,
    packs,
    router,
    turn,
)
from cj_api.lio_harness.data import Gate  # noqa: E402
from cj_api.lio_harness.gate import safety_gate  # noqa: E402
from cj_api.lio_harness.testing import ports  # noqa: E402
from cj_api.lio_harness.tools import F3_NAMES, OPTIONAL_NAMES, TRANSIT_NAMES  # noqa: E402
from cj_fact.card_adapters import all_cards  # noqa: E402
from eval.lio_routing import report  # noqa: E402

ALL_ALLOWED_TOOLS = intents.TOOL_NAMES + OPTIONAL_NAMES + F3_NAMES + TRANSIT_NAMES
RECOGNISED_WITHOUT_PATTERNS = {
    'emergency': 'safety_gate',
    'overstay': 'safety_gate',
    'decline': 'safety_gate',
    'memory_command': 'memory_intent',
    'memory_query': 'memory_intent',
    'about_lio': 'about_lio_program',
    'entry_policy': 'entry_question',
    'general': 'default_fallback',
}


def _req(text, *, locale='zh', entry=None, message_id='msg-m1-1'):
    return TurnRequest('run-m1-1', 'acct-m1-1', message_id, text, locale, date(2026, 12, 22), entry=entry)


def _route(text, *, state=None, gate=None, memory_intent=None, entry=None, locale='zh'):
    req = _req(text, locale=locale, entry=entry)
    st = TurnState() if state is None else state
    gt = safety_gate(req, st) if gate is None else gate
    return router.route_intent(req, st, gt, memory_intent=memory_intent)


class IntentTableIntegrity(unittest.TestCase):
    def test_all_rows_valid_and_references_exist(self):
        intents.validate()
        self.assertEqual(intents.TABLE_VERSION, 'intents.2')
        self.assertEqual(intents.INTENTS[-1].key, 'general')
        self.assertEqual(len({i.key for i in intents.INTENTS}), len(intents.INTENTS))
        self.assertEqual(set(intents.BY_KEY), {i.key for i in intents.INTENTS})
        self.assertEqual(set(intents.THINKING_SPECS), set(intents.BY_KEY))
        self.assertEqual(set(intents.BUDGET_TIERS), set(data.EFFORTS))

        catalogue = {card.key for card in all_cards()}
        for row in intents.INTENTS:
            with self.subTest(intent=row.key):
                self.assertIn(row.channel, intents.CHANNELS)
                self.assertIn(row.effort, data.EFFORTS)
                self.assertIn(row.risk, ('low', 'high'))
                self.assertTrue(1 <= row.step_limit <= 8)
                self.assertLessEqual(len(row.aux_packs), 2)
                self.assertIn(row.contract, contracts.CONTRACTS)
                self.assertIn('traveler', contracts.CONTRACTS[row.contract])
                self.assertIn(row.contract, intents.CONTRACTS)
                if row.pack is not None:
                    self.assertIn(row.pack, packs.PACKS)
                for aux in row.aux_packs:
                    self.assertIn(aux, packs.PACKS)
                for tool in row.tools:
                    self.assertIn(tool, ALL_ALLOWED_TOOLS)
                for card_key in row.cards:
                    self.assertIn(card_key, catalogue)
                if row.channel in ('program', 'legacy', 'fixed_only'):
                    self.assertIsNone(row.pack)
                    self.assertEqual(row.aux_packs, ())
                    self.assertEqual(row.tools, ())
                    self.assertEqual(row.cards, ())
                if row.patterns:
                    self.assertTrue(all(hasattr(p, 'search') for p in row.patterns))
                else:
                    self.assertIn(row.key, RECOGNISED_WITHOUT_PATTERNS)
                spec = intents.thinking_spec(row.key)
                self.assertEqual(
                    (spec.effort, spec.budget_tier, spec.step_limit),
                    (row.effort, intents.BUDGET_TIERS[row.effort], row.step_limit),
                )

        with self.assertRaises(TypeError):
            intents.THINKING_SPECS['general'] = intents.THINKING_SPECS['food']

        expected_classifiable = tuple(i.key for i in intents.INTENTS if i.channel == 'model')
        self.assertEqual(intents.CLASSIFIABLE_KEYS, expected_classifiable)
        self.assertEqual(intents.CLASSIFIABLE_KEYS[-1], 'general')

    def test_memory_and_high_risk_channels_are_independent_and_prioritised(self):
        for key in ('emergency', 'overstay', 'decline', 'memory_command', 'memory_query'):
            row = intents.BY_KEY[key]
            self.assertEqual(row.patterns, (), key)
            self.assertEqual(row.unless, (), key)

        for key in ('emergency', 'overstay', 'decline', 'entry_policy'):
            self.assertEqual(intents.BY_KEY[key].risk, 'high', key)
        self.assertEqual(intents.BY_KEY['emergency'].channel, 'fixed')
        self.assertEqual(intents.BY_KEY['overstay'].channel, 'fixed')
        self.assertEqual(intents.BY_KEY['decline'].channel, 'fixed_only')
        self.assertEqual(intents.BY_KEY['overstay'].pack, None)
        self.assertIn('entry.stay_overstay.stay-overstay', intents.BY_KEY['overstay'].cards)
        self.assertEqual(intents.BY_KEY['memory_command'].channel, 'program')
        self.assertEqual(intents.BY_KEY['memory_query'].channel, 'program')
        self.assertEqual(intents.BY_KEY['entry_policy'].needs, ('nationality',))
        self.assertEqual(intents.BY_KEY['entry_policy'].pack, 'entry-policy')

        always_mem = lambda rq, st: 'memory_command'
        must_not_classify = lambda rq, st: self.fail('classify must not run on gated or memory turns')

        # Safety gate beats entry override, legacy_planning_open, entry_policy, trip_plan, memory_intent, classify.
        for gate, expected in (
            (Gate(risk='emergency', keys=('crisis',)), 'emergency'),
            (Gate(risk='emergency', keys=('overstay',)), 'overstay'),
            (Gate(risk='emergency', keys=('overstay', 'lost_passport')), 'overstay'),
            (Gate(risk='emergency', keys=('overstay', 'police')), 'emergency'),
            (Gate(risk='emergency', keys=('overstay', 'medical')), 'emergency'),
            (Gate(risk='decline', keys=('decline',)), 'decline'),
        ):
            with self.subTest(gate_keys=gate.keys, risk=gate.risk):
                res = router.route_intent(
                    _req('请记住我喜欢北京三天行程，去上海要签证吗', entry='food'),
                    TurnState(legacy_planning_open=True),
                    gate,
                    classify=must_not_classify,
                    memory_intent=always_mem,
                )
                self.assertEqual((res.intent.key, res.by), (expected, 'gate'))

        # Entry point cannot open fixed or fixed_only safety channels.
        for forbidden_entry in ('emergency', 'overstay', 'decline'):
            with self.subTest(entry=forbidden_entry):
                res = _route('故宫值得去吗', entry=forbidden_entry)
                self.assertEqual(res.intent.key, 'general')
                self.assertEqual(res.by, 'default')

        # Memory channel beats ordinary keyword rows, but yields to safety, entry_policy, trip_plan, and about_lio.
        mem_food = _route('请记住我不吃辣', memory_intent=always_mem)
        self.assertEqual((mem_food.intent.key, mem_food.by), ('memory_command', 'memory'))
        mem_query = _route('你记得我的哪些偏好', memory_intent=lambda rq, st: 'memory_query')
        self.assertEqual((mem_query.intent.key, mem_query.by), ('memory_query', 'memory'))
        self.assertEqual(_route('删掉这条行程', memory_intent=always_mem).intent.key, 'trip_plan')
        self.assertEqual(_route('记住我是美国护照，去上海需要签证吗', memory_intent=always_mem).intent.key, 'entry_policy')
        self.assertEqual(_route('你是谁', memory_intent=always_mem).intent.key, 'about_lio')
        self.assertEqual(_route('请记住我不吃辣', memory_intent=lambda rq, st: 'emergency').intent.key, 'food')
        self.assertEqual(_route('Do I need a visa for China?', locale='en').missing, ('nationality',))


class SingleIntakeConsolidation(unittest.TestCase):
    def test_host_and_turn_share_exact_same_router_and_table(self):
        self.assertIs(lio_harness_host.route_intent, router.route_intent)
        self.assertIs(turn.route_intent, router.route_intent)
        self.assertIs(turn.TABLE_VERSION, intents.TABLE_VERSION)

        host_path = Path(lio_harness_host.__file__)
        turn_path = Path(turn.__file__)
        host_tree = ast.parse(host_path.read_text(encoding='utf-8'))
        turn_tree = ast.parse(turn_path.read_text(encoding='utf-8'))

        # Neither host nor turn defines a second INTENTS table or local route_intent function.
        for name, tree in (('lio_harness_host', host_tree), ('turn', turn_tree)):
            defined_funcs = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            assigned_names = {
                t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)
            }
            self.assertNotIn('route_intent', defined_funcs, name)
            self.assertNotIn('INTENTS', assigned_names, name)

        host_calls = [
            n for n in ast.walk(host_tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'route_intent'
        ]
        turn_calls = [
            n for n in ast.walk(turn_tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'route_intent'
        ]
        self.assertEqual(len(host_calls), 1)
        self.assertEqual(len(turn_calls), 1)

        sample_messages = (
            ('你好', 'zh', None),
            ('故宫值得去吗', 'zh', None),
            ('明天上海天气怎么样', 'zh', None),
            ('附近有什么好吃的', 'zh', None),
            ('支付宝怎么绑定海外卡', 'zh', None),
            ('从浦东机场怎么去外滩', 'zh', None),
            ('Do I need a visa for China?', 'en', None),
            ('帮我规划北京三天的行程', 'zh', None),
            ('我朋友晕倒了叫不醒', 'zh', None),
            ('我签证过期了还在中国怎么办', 'zh', None),
            ('请记住我不吃辣', 'zh', lio_harness_host.memory_intent),
            ('你记得我什么？', 'zh', lio_harness_host.memory_intent),
        )
        for text, locale, mem_fn in sample_messages:
            with self.subTest(text=text):
                req = _req(text, locale=locale)
                st = TurnState()
                gt = safety_gate(req, st)
                r_host = lio_harness_host.route_intent(req, st, gt, memory_intent=mem_fn)
                r_turn = turn.route_intent(req, st, gt, memory_intent=mem_fn)
                self.assertEqual(
                    (r_host.intent.key, r_host.intent.channel, r_host.by, r_host.missing),
                    (r_turn.intent.key, r_turn.intent.channel, r_turn.by, r_turn.missing),
                )


class OutOfTableGeneralPath(unittest.TestCase):
    def test_out_of_table_messages_route_to_general_without_packs_or_refusal(self):
        samples = (
            ('故宫值得去吗', 'zh', '故宫值得去，建议提前关注官方预约公告。'),
            ('What etiquette should I follow when visiting a temple in China?', 'en',
             'Dress modestly, keep quiet in halls, and ask before taking photos.'),
            ('Where can I buy silk souvenirs in Hangzhou?', 'en',
             'You can check established silk markets and museum shops in Hangzhou.'),
            ('在中国怎么买本地电话卡？', 'zh', '可在机场柜台或运营商营业厅凭护照办理。'),
        )
        for text, locale, reply_text in samples:
            with self.subTest(text=text):
                wired = ports([reply_text])
                result = handle_turn(_req(text, locale=locale), wired)
                self.assertTrue(result.handled)
                self.assertEqual(result.kind, 'reply')
                self.assertEqual(result.trace['intents'], intents.TABLE_VERSION)
                self.assertEqual(result.trace['outcome'], 'answered')
                route_trace = result.trace['route']
                self.assertEqual(route_trace['intent'], 'general')
                self.assertEqual(route_trace['channel'], 'model')
                self.assertEqual(route_trace['by'], 'default')
                self.assertEqual(route_trace['packs'], {})
                self.assertEqual(intents.GENERAL.pack, None)
                self.assertEqual(intents.GENERAL.aux_packs, ())
                self.assertEqual(intents.GENERAL.tools, ALL_ALLOWED_TOOLS)
                sections = {s['number']: s['text'] for s in result.trace['sections']}
                self.assertNotIn('Task guide:', sections['6'])
                self.assertNotIn('超出范围', result.reply.text)
                self.assertNotIn('out of scope', result.reply.text.casefold())
                self.assertEqual(len(wired.model.requests), 1)
                self.assertNotIn('Task guide:', wired.model.requests[0].messages[-1]['content'])

        unknown_entry = _route('故宫值得去吗', entry='does_not_exist')
        self.assertEqual((unknown_entry.intent.key, unknown_entry.by), ('general', 'default'))


class RepeatedRoutingEval(unittest.TestCase):
    def test_cases_v1_repeated_3x_zero_flakiness_and_full_intent_coverage(self):
        summary = report.run_repeated(runs=3)
        self.assertEqual(summary['dataset'], 'cases.v1.json')
        self.assertEqual(summary['intents_table_version'], intents.TABLE_VERSION)
        self.assertEqual(summary['runs'], 3)
        self.assertEqual(summary['cases'], len(report.load()))
        self.assertEqual(summary['total_attempts'], summary['cases'] * 3)
        self.assertEqual(summary['unstable_count'], 0)
        self.assertEqual(summary['unstable_cases'], [])
        self.assertEqual(summary['consistent_cases'], summary['cases'])
        self.assertEqual(summary['consistency_rate'], 1.0)
        self.assertEqual(summary['run_correct'], [summary['first_run_correct']] * 3)
        self.assertEqual(summary['correct_attempts'], summary['first_run_correct'] * 3)
        self.assertGreaterEqual(summary['first_run_correct'], 177)
        self.assertGreaterEqual(summary['accuracy'], 177 / summary['cases'])
        self.assertEqual(set(summary['per_intent']), set(intents.BY_KEY))
        self.assertEqual(summary['intents_total'], len(intents.INTENTS))
        self.assertGreater(summary['near_counterexamples']['total'], 0)
        self.assertEqual(
            summary['near_counterexamples']['kept_out_attempts'] + summary['near_counterexamples']['leaked_attempts'],
            summary['near_counterexamples']['total'] * 3,
        )
        # Rows absent from cases.v1.json buckets carry explicit reasons rather than silent omission.
        for key in ('memory_command', 'memory_query', 'decline'):
            self.assertIsNotNone(summary['per_intent'][key]['coverage_note'])
        self.assertEqual(summary['per_intent']['overstay']['target_cases'], 2)
        self.assertIsNotNone(summary['per_intent']['overstay']['coverage_note'])

    def test_pairs_v1_repeated_3x_zero_flakiness_covers_all_13_intents(self):
        summary = report.run_repeated(runs=3, paired=True, memory_intent=lio_harness_host.memory_intent)
        self.assertEqual(summary['dataset'], 'pairs.v1.json')
        self.assertEqual(summary['cases'], 260)
        self.assertEqual(summary['first_run_correct'], 194)
        self.assertEqual(summary['unstable_count'], 0)
        self.assertEqual(summary['consistency_rate'], 1.0)
        self.assertEqual(summary['intents_missing_from_set'], [])
        for key in intents.BY_KEY:
            self.assertEqual(summary['per_intent'][key]['hits'], 10, key)
            self.assertEqual(summary['per_intent'][key]['near'], 10, key)

    def test_run_repeated_detects_flakiness_and_rejects_bad_runs(self):
        with self.assertRaises(ValueError):
            report.run_repeated(runs=0)
        cases = [{'text': 'q1', 'intent': 'general', 'side': 'hit'}]
        with patch.object(report, 'routed', side_effect=['general', 'food', 'general']):
            summary = report.run_repeated(cases=cases, runs=3)
        self.assertEqual(summary['unstable_count'], 1)
        self.assertEqual(summary['consistent_cases'], 0)
        self.assertEqual(summary['consistency_rate'], 0.0)
        self.assertEqual(summary['unstable_cases'][0]['outcomes'], ['general', 'food', 'general'])

    def test_cli_runs_and_json_flags(self):
        text_buf = StringIO()
        with redirect_stdout(text_buf):
            rc = report.main(['--runs', '3'])
        self.assertEqual(rc, 0)
        text_out = text_buf.getvalue()
        self.assertIn('runs=3', text_out)
        self.assertIn('unstable=0', text_out)
        self.assertIn('near-miss', text_out)
        for key in intents.BY_KEY:
            self.assertIn(key, text_out)

        json_buf = StringIO()
        with redirect_stdout(json_buf):
            rc = report.main(['--runs', '3', '--json'])
        self.assertEqual(rc, 0)
        payload = json.loads(json_buf.getvalue())
        self.assertEqual(payload['runs'], 3)
        self.assertEqual(payload['unstable_count'], 0)
        self.assertEqual(set(payload['per_intent']), set(intents.BY_KEY))


if __name__ == '__main__':
    unittest.main()
