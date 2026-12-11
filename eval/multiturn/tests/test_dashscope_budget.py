from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from eval.dashscope_budget import DAILY_CAP, SHANGHAI, DashScopeDay, RunGuard
from eval.multiturn import judge as judge_lib
from eval.multiturn.runner import run


class DashScopeDayTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'dashscope.json'
        self.clock = datetime(2026, 12, 11, 9, tzinfo=SHANGHAI)

    def day(self, cap=DAILY_CAP):
        return DashScopeDay(cap, self.path, now=lambda: self.clock)

    def test_adds_up_across_instances_and_resets_next_shanghai_day(self):
        self.assertEqual(DAILY_CAP, Decimal('30'))
        self.day().add(Decimal('12.5'))
        self.day().add(Decimal('17.4'))
        self.day().check()
        self.day().add(Decimal('0.1'))
        with self.assertRaises(SystemExit):
            self.day().check()
        self.clock = datetime(2026, 12, 12, 0, 1, tzinfo=SHANGHAI)
        self.assertEqual(self.day().spent(), Decimal('0'))

    def test_unreadable_state_stops(self):
        for text in ('', '[]', '{"2026-12-11": "-1"}', '{"2026-12-11": 3}'):
            self.path.write_text(text)
            with self.assertRaises(SystemExit):
                self.day().spent()

    def test_guard_records_only_the_increase(self):
        class Chain:
            total = Decimal('1')

            def dashscope_spent(self):
                return self.total
        chain = Chain()
        guard = RunGuard(self.day(Decimal('2')), chain)
        self.assertIsNone(guard())
        self.assertIsNone(guard())
        self.assertEqual(json.loads(self.path.read_text()), {'2026-12-11': '1'})
        chain.total = Decimal('2')
        self.assertIn('百炼今日费用到上限', guard())

    def test_run_stops_before_the_next_dialogue(self):
        self.day().add(DAILY_CAP)
        with tempfile.TemporaryDirectory() as out:
            rows = run(None, None, [{'id': 'd'}], reps=1, out_dir=out, daily=RunGuard(self.day()))
        self.assertEqual(list(rows), [])
        self.assertIn('百炼今日费用到上限', rows.stopped)

    def test_judge_reports_each_charge(self):
        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {'usage': {'prompt_tokens': 1000, 'completion_tokens': 1000},
                        'choices': [{'message': {'content': '{}'}}]}

        class Client:
            def post(self, *args, **kwargs):
                return Response()
        charged = []
        judge = judge_lib.ChatJudge('dashscope', 'qwen-max', 'k', client=Client(), backoff=0, on_cost=charged.append)
        verdicts = judge.judge({'history': [], 'state': {}, 'evidence': {}}, {'checks': [], 'user': 'u'}, 'a', [])
        self.assertTrue(charged)
        self.assertEqual(sum(charged), verdicts.cost_cny)


if __name__ == '__main__':
    unittest.main()
