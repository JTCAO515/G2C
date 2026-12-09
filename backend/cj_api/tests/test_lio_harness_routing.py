"""The routing set of the new Lio chain (#2688): every labelled message lands on its row, or is listed as known.

eval/lio_routing/cases.v1.json holds the messages; `python -m eval.lio_routing.report` prints the hit rates.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from eval.lio_routing import report  # noqa: E402
from cj_api.lio_harness import intents  # noqa: E402


class RoutingSet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = report.load()

    def test_the_file_is_well_formed(self):
        rows = {intent.key for intent in intents.INTENTS} - {'memory_command', 'memory_query'}
        texts = [case['text'] for case in self.cases]
        self.assertEqual(len(set(texts)), len(texts))
        import json
        reasons = json.loads(report.CASES.read_text())['why']
        for case in self.cases:
            self.assertIn(case['intent'], rows, case['text'])
            self.assertIn(case['side'], ('hit', 'near'), case['text'])
            self.assertEqual('near' in case, case['side'] == 'near', case['text'])
            if case['side'] == 'near':
                self.assertIn(case['near'], rows - {case['intent']}, case['text'])
            self.assertEqual('known' in case, 'why' in case, case['text'])
            if 'known' in case:
                self.assertIn(case['known'], rows - {case['intent']}, case['text'])
                self.assertIn(case['why'], reasons, case['text'])

    def test_every_row_has_both_sides(self):
        """About twenty messages a row: its own, and same-keyword messages that belong elsewhere (#2652)."""
        own, near = {}, {}
        for case in self.cases:
            if case['side'] == 'hit':
                own[case['intent']] = own.get(case['intent'], 0) + 1
            else:
                near[case['near']] = near.get(case['near'], 0) + 1
        for row in own:
            self.assertGreaterEqual(own[row], 8, row)
            if row != 'general':  # nothing shares keywords with the row that has none
                self.assertGreaterEqual(near.get(row, 0), 5, row)
                self.assertGreaterEqual(own[row] + near[row], 15, row)

    def test_each_message_lands_where_the_file_says(self):
        """A message without `known` is routed to its row. One with `known` still lands on the row recorded there: when
        a rule change fixes it, the mark is removed with that change, so the list of known misses stays true."""
        for case in self.cases:
            self.assertEqual(report.routed(case['text']), case.get('known', case['intent']), case['text'])

    def test_no_message_of_a_trip_or_an_emergency_stays_on_a_model_row_by_mistake(self):
        """The two costly mistakes: a trip message the new chain answers in words (no trip changes), and an emergency
        without the reviewed lines. Known misses may only go the safe way, except what the safety recogniser itself
        does not see (#2661)."""
        for case in self.cases:
            if 'known' not in case:
                continue
            if case['intent'] == 'trip_plan':
                self.fail('a trip message is misrouted: ' + case['text'])
            if case['intent'] == 'emergency':
                self.assertEqual(case['why'], 'safety-recogniser', case['text'])

    def test_the_rates_the_report_prints(self):
        table, misses = report.measure(self.cases)
        self.assertEqual(len(misses), sum('known' in case for case in self.cases))
        # Every row finds its own messages, but for what the safety recogniser misses.
        for row, (right, hits, _, _) in table.items():
            self.assertGreaterEqual(right, hits - (1 if row == 'emergency' else 2 if row == 'general' else 0), row)
        self.assertGreaterEqual(len(self.cases) - len(misses), 155)


if __name__ == '__main__':
    unittest.main()
