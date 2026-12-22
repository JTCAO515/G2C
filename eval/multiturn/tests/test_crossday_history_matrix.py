"""Offline unit tests for the P-5 (#2645) cross-day history length regression matrix."""
import json
from pathlib import Path
import tempfile
import unittest

from eval.multiturn import crossday_history_matrix as matrix


class CrossDayHistoryMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = matrix.run_matrix()

    def test_all_invariants_pass_offline_with_zero_paid_calls(self):
        self.assertTrue(self.report['meta']['offline'])
        self.assertEqual(self.report['meta']['paid_calls'], 0)
        self.assertTrue(self.report['all_invariants_passed'], self.report['invariants'])
        for key, value in self.report['invariants'].items():
            self.assertTrue(value, key)

    def test_buckets_cover_every_length_and_mode(self):
        self.assertEqual(sorted(int(k) for k in self.report['buckets']), list(matrix.LENGTHS))
        for length in matrix.LENGTHS:
            for mode in matrix.MODES:
                bucket = self.report['buckets'][str(length)][mode]
                self.assertEqual(bucket['cells'], len(matrix.SEED_CASES) * len(matrix.GAPS_DAYS))
                self.assertEqual(bucket['snapshot_fact_retention'], 1.0)
                self.assertEqual(bucket['mask_rate'], 1.0)
                self.assertTrue(bucket['within_stretch_prefix_stable'])
                self.assertTrue(bucket['append_only_prefix_ok'])
                self.assertTrue(bucket['static_prefix_stable'])

    def test_day1_packed_reflects_per_day_turn_cap_honestly(self):
        b4 = self.report['buckets']['4']['day1_packed']
        self.assertEqual(b4['chat_fact_retention'], 1.0)
        for length in (16, 40, 80):
            bucket = self.report['buckets'][str(length)]['day1_packed']
            self.assertEqual(bucket['chat_fact_retention'], 0.0, length)
            self.assertEqual(bucket['snapshot_fact_retention'], 1.0, length)

    def test_spread_budget_retains_day1_until_budget_or_cap_evicts_it(self):
        def rate(gap, length):
            sub = [r for r in self.report['retention_cells']
                   if r['mode'] == 'spread_budget' and r['gap_days'] == gap and r['length'] == length]
            return sum(r['chat_hits'] for r in sub) / sum(r['chat_total'] for r in sub)

        self.assertEqual(rate(1, 4), 1.0)
        self.assertEqual(rate(3, 4), 1.0)
        self.assertEqual(rate(7, 4), 1.0)
        # Across 3 days, 16 turns fit cleanly inside the 2000-char day_digest budget while 1 day overflows turns[-5:].
        self.assertEqual(rate(1, 16), 0.0)
        self.assertGreater(rate(3, 16), 0.0)
        self.assertGreaterEqual(rate(3, 16), rate(7, 80))

    def test_masking_and_deletion_have_zero_leakage_and_break_prefix(self):
        self.assertEqual(len(self.report['masking_cells']), len(matrix.GAPS_DAYS) * len(matrix.LENGTHS))
        for cell in self.report['masking_cells']:
            self.assertEqual(cell['masked_pass'], cell['masked_total'], cell)
            self.assertTrue(cell['prefix_breaks_ok'], cell)
            self.assertTrue(cell['role_pattern_ok'], cell)
            for check in cell['checks']:
                self.assertFalse(check['leaked'], (cell['gap_days'], cell['length'], check))

    def test_boundaries_and_negation_guard(self):
        boundaries = self.report['boundaries']
        self.assertTrue(boundaries['gap_6h_exact_keeps_stretch'])
        self.assertTrue(boundaries['gap_6h_plus_1s_cuts_stretch'])
        self.assertFalse(boundaries['turn_cap_checks']['39']['forced'])
        self.assertTrue(boundaries['turn_cap_checks']['40']['forced'])
        self.assertTrue(boundaries['turn_cap_checks']['41']['forced'])
        self.assertTrue(boundaries['char_cap_forced'])
        self.assertTrue(boundaries['negation_quote_safe'])

    def test_corpus_probes_never_use_sealed_and_keep_partial_truncation_honest(self):
        rows = self.report['corpus_probes']
        self.assertTrue(rows)
        self.assertTrue(all(r['split'] in ('optimize', 'validate') for r in rows))
        gp02_4 = next(r for r in rows if r['case_id'] == 'gp-02' and r['length'] == 4)
        self.assertEqual((gp02_4['digest_hits'], gp02_4['fact_total']), (3, 4))
        self.assertIn('Friday', gp02_4['missing'])
        gp02_16 = next(r for r in rows if r['case_id'] == 'gp-02' and r['length'] == 16)
        self.assertEqual(gp02_16['digest_hits'], 0)
        ft01_7 = next(r for r in rows if r['case_id'] == 'ft-01' and r['length'] == 7)
        self.assertTrue(ft01_7['handled'])
        self.assertEqual((ft01_7['digest_hits'], ft01_7['model_hits']), (1, 1))
        ft02_7 = next(r for r in rows if r['case_id'] == 'ft-02' and r['length'] == 7)
        self.assertFalse(ft02_7['handled'])
        self.assertEqual((ft02_7['digest_hits'], ft02_7['model_hits']), (1, 0))
        ft03_8 = next(r for r in rows if r['case_id'] == 'ft-03' and r['length'] == 8)
        self.assertFalse(ft03_8['handled'])
        self.assertEqual((ft03_8['digest_hits'], ft03_8['model_hits']), (1, 0))
        for row in rows:
            if not row['handled']:
                self.assertEqual(row['model_hits'], 0)

    def test_cli_writes_markdown_and_json_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / 'matrix.json'
            md_path = Path(tmp) / 'matrix.md'
            code = matrix.main(['--json', str(json_path), '--markdown', str(md_path)])
            self.assertEqual(code, 0)
            loaded = json.loads(json_path.read_text(encoding='utf-8'))
            self.assertTrue(loaded['all_invariants_passed'])
            md = md_path.read_text(encoding='utf-8')
            self.assertIn('P-5 (#2645)', md)
            self.assertIn('day1_packed', md)
            self.assertIn('spread_budget', md)


if __name__ == '__main__':
    unittest.main()
