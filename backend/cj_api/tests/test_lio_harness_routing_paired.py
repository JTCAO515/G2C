"""Offline paired evaluation tests: pure rules vs rules+classify (#2688)."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from cj_api.lio_harness_host import memory_intent  # noqa: E402
from eval.lio_routing import paired, report  # noqa: E402


class PairedRoutingEval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = report.load_pairs()

    def test_baseline_matches_194_of_260(self):
        summary = paired.evaluate_paired(self.pairs, paired=True, memory_intent=memory_intent, stub='always_general', runs=3)
        self.assertEqual((summary['baseline_correct'], summary['cases']), (194, 260))
        self.assertEqual(summary['classify_total_correct'], 194 * 3)
        self.assertEqual(summary['delta_mean'], 0.0)
        self.assertEqual(summary['verdict'], 'NO_GAIN_KEEP_OFF')
        self.assertEqual(summary['unstable_cases'], 0)
        self.assertEqual(summary['classify_calls_per_run'], [47, 47, 47])

    def test_timeout_and_invalid_stubs_zero_regression(self):
        for stub, reason in (('timeout_all', 'timeout'), ('invalid_all', 'invalid_intent')):
            with self.subTest(stub=stub):
                summary = paired.evaluate_paired(
                    self.pairs, paired=True, memory_intent=memory_intent, stub=stub, runs=3, classify_ambiguous=True
                )
                self.assertEqual(summary['baseline_correct'], 194)
                self.assertEqual(summary['classify_total_correct'], 194 * 3)
                self.assertEqual(summary['regressions'], [])
                self.assertEqual(summary['fallback_counts'], {reason: 55 * 3})
                self.assertEqual(summary['verdict'], 'NO_GAIN_KEEP_OFF')

    def test_oracle_model_shows_default_only_vs_ambiguous_gain(self):
        default_only = paired.evaluate_paired(
            self.pairs, paired=True, memory_intent=memory_intent, stub='oracle_model', runs=3, classify_ambiguous=False
        )
        # All 47 default misses in pairs.v1.json belong to non-model channels (decline/emergency/memory_command).
        self.assertEqual(default_only['delta_mean'], 0.0)
        self.assertEqual(default_only['verdict'], 'NO_GAIN_KEEP_OFF')

        with_ambig = paired.evaluate_paired(
            self.pairs, paired=True, memory_intent=memory_intent, stub='oracle_model', runs=3, classify_ambiguous=True
        )
        self.assertGreater(with_ambig['delta_mean'], 0.0)
        self.assertEqual(with_ambig['regressions'], [])
        self.assertEqual(with_ambig['verdict'], 'GAIN_CONFIRMED')
        self.assertEqual(with_ambig['classify_calls_per_run'], [55, 55, 55])

    def test_replay_json_tracks_instability(self):
        target = '打车后怎么用微信支付？'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'replay.json'
            path.write_text(json.dumps({
                'responses': {
                    target: [{'intent': 'payment', 'confidence': 0.9}, 'general', {'intent': 'payment', 'confidence': 0.9}]
                }
            }))
            replay = paired.load_replay(path)
        summary = paired.evaluate_paired(
            self.pairs, paired=True, memory_intent=memory_intent, replay=replay, runs=3, classify_ambiguous=True
        )
        self.assertEqual(summary['unstable_cases'], 1)
        self.assertEqual(summary['classify_run_correct'], [195, 194, 195])
        miss = next(item for item in summary['misses'] if item['text'] == target)
        self.assertEqual(miss['classify'], ['payment', 'general', 'payment'])
        self.assertEqual(miss['route_source'], 'classify')
        self.assertIsNone(miss['fallback_reason'])

        fb_replay = {target: [{'intent': 'payment', 'confidence': 0.9}, 'not_a_valid_intent', {'intent': 'payment', 'confidence': 0.9}]}
        fb_summary = paired.evaluate_paired(
            self.pairs, paired=True, memory_intent=memory_intent, replay=fb_replay, runs=3, classify_ambiguous=True
        )
        fb_miss = next(item for item in fb_summary['misses'] if item['text'] == target)
        self.assertEqual(fb_miss['classify'], ['payment', 'general', 'payment'])
        self.assertEqual(fb_miss['route_source'], 'classify')
        self.assertEqual(fb_miss['fallback_reason'], 'invalid_intent')

    def test_load_replay_rejects_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'dup.json'
            path.write_text('{"responses":{"a":["food"],"a":["general"]}}', encoding='utf-8')
            with self.assertRaises(ValueError):
                paired.load_replay(path)

    def test_cli_json_and_text_output(self):
        buf = StringIO()
        with redirect_stdout(buf):
            rc = paired.main(['--pairs', '--stub', 'oracle_model', '--compare-both', '--runs', '3', '--json'])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(len(data), 2)
        self.assertFalse(data[0]['classify_ambiguous'])
        self.assertTrue(data[1]['classify_ambiguous'])

        text_buf = StringIO()
        with redirect_stdout(text_buf):
            rc = paired.main(['--pairs', '--stub', 'oracle_model', '--classify-ambiguous', '--runs', '3', '--misses'])
        self.assertEqual(rc, 0)
        self.assertIn('verdict=GAIN_CONFIRMED', text_buf.getvalue())
        self.assertIn('[GAIN near]', text_buf.getvalue())


if __name__ == '__main__':
    unittest.main()
