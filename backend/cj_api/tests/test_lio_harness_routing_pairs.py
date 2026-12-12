"""Balanced synthetic routing set (#2688), separate from the original known-miss regression set."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from cj_api.lio_harness.intents import BY_KEY  # noqa: E402
from eval.lio_routing import report  # noqa: E402


class RoutingPairs(unittest.TestCase):
    def test_balanced_and_independent(self):
        cases = report.load_pairs()
        baseline = {c['text'].strip().casefold() for c in report.load()}
        self.assertFalse(baseline.intersection(c['text'].strip().casefold() for c in cases))
        for row in BY_KEY:
            self.assertEqual(sum(c['side'] == 'hit' and c['intent'] == row for c in cases), 10, row)
            self.assertEqual(sum(c.get('near') == row for c in cases), 10, row)

    def test_rejects_incomplete_or_mislabelled_pairs(self):
        pairs = json.loads(report.CASES.with_name('pairs.v1.json').read_text())
        hit = '附近有什么川菜餐厅？'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pairs.json'
            for bad in (['餐厅', hit, '附近有书店吗？', 'general'],
                        ['餐厅', hit, '餐厅怎么走？', 'food'],
                        ['餐厅', hit, '餐厅怎么走？', 'unknown'],
                        ['餐厅', hit, hit, 'general']):
                with self.subTest(pair=bad):
                    path.write_text(json.dumps({**pairs, 'food': [bad, *pairs['food'][1:]]}))
                    with self.assertRaises(ValueError):
                        report.load_pairs(path)
            del pairs['general']
            path.write_text(json.dumps(pairs))
            with self.assertRaises(ValueError):
                report.load_pairs(path)

    def test_pairs_use_host_memory_and_count_wrong_third_rows_as_misses(self):
        # Force a third-row error with a synthetic label, independent of which errors the real set exposes.
        cases = [
            dict(text='你记得我什么？', side='hit', intent='memory_query'),
            dict(text='明天会下雨吗？', side='near', near='memory_query', intent='weather'),
            dict(text='你好', side='near', near='memory_query', intent='weather'),
        ]
        output = StringIO()
        with patch.object(report, 'load_pairs', return_value=cases), redirect_stdout(output):
            report.main(['--pairs', '--misses'])
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[1].split(), ['memory_query', '1/1', '2/2', '2/3', '(67%)'])
        self.assertEqual(lines[2].split(), ['all', '2/3'])
        self.assertIn('[memory_query near] weather -> about_lio', lines[3])
