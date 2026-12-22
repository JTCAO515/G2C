"""W2-1 paired regression set, posture routing, switch isolation, and three-state decision invariants."""
from datetime import date, datetime
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from cj_api.lio_harness import TurnRequest, TurnState, cards, context as context_module  # noqa: E402
from cj_api.lio_harness import decision, intents, router, switch  # noqa: E402
from cj_api.lio_harness.data import Gate, ModelTurn, Usage  # noqa: E402
from cj_api.lio_harness.gate import safety_gate  # noqa: E402
from cj_api.lio_harness.testing import TableTools, ports  # noqa: E402
from cj_api.lio_harness.turn import handle_turn  # noqa: E402
from cj_strict_json import reject_duplicates  # noqa: E402

PAIRS_PATH = ROOT / 'eval' / 'lio_decision' / 'pairs.v1.json'
REQUIRED_PAIR_GROUPS = (
    'time_flip',
    'stale_verification_fallback',
    'missing_hard_constraint',
    'discriminating_question',
    'shop_price_boundary',
)


def _load_pairs():
    return json.loads(
        PAIRS_PATH.read_text(encoding='utf-8'),
        object_pairs_hook=reject_duplicates(ValueError, 'duplicate key in decision pairs'),
    )


def _build_constraints(rows, overrides=None):
    overrides = overrides or {}
    return tuple(
        decision.HardConstraint(
            key=row['key'],
            op=row['op'],
            target=overrides.get(row['key'], row.get('target')),
            question_key=row.get('question_key'),
        )
        for row in rows
    )


def _build_candidates(rows):
    built = []
    for row in rows:
        facts = {
            key: decision.FactValue(
                value=item.get('value'),
                status=item.get('status', 'unknown'),
                verified_on=item.get('verified_on'),
                review_due_on=item.get('review_due_on'),
                reason_key=item.get('reason_key'),
            )
            for key, item in row['facts'].items()
        }
        built.append(
            decision.Candidate(
                id=row['id'],
                facts=facts,
                reason_keys=tuple(row['reason_keys']),
                tradeoff=row['tradeoff'],
                rank=row.get('rank', 0),
                alt_when=row.get('alt_when'),
            )
        )
    return tuple(built)


def _check_expectation(test, outcome, expected):
    test.assertEqual(outcome.status, expected['status'])
    if 'primary_id' in expected:
        test.assertEqual(outcome.primary_id, expected['primary_id'])
    if 'alt_id' in expected:
        test.assertEqual(outcome.alt_id, expected['alt_id'])
    if 'verified_status' in expected:
        test.assertEqual(outcome.verified_status, expected['verified_status'])
    if 'discriminating_question' in expected:
        test.assertEqual(outcome.discriminating_question, expected['discriminating_question'])
    if 'fallback' in expected:
        test.assertEqual(outcome.fallback, expected['fallback'])
    if 'matrix' in expected:
        test.assertEqual(outcome.matrix, expected['matrix'])


class DecisionPairsRegressionTest(unittest.TestCase):
    def setUp(self):
        self.fixture = _load_pairs()
        self.as_of = self.fixture['as_of']

    def test_all_five_balanced_pair_groups_are_present(self):
        self.assertEqual(self.fixture['version'], 'lio-decision-pairs.1')
        self.assertEqual(set(self.fixture['pairs']), set(REQUIRED_PAIR_GROUPS))
        for name, group in self.fixture['pairs'].items():
            with self.subTest(group=name):
                self.assertIn('side_a', group)
                self.assertIn('side_b', group)

    def test_pair_1_time_flip(self):
        group = self.fixture['pairs']['time_flip']
        candidates = _build_candidates(group['candidates'])
        for side_name in ('side_a', 'side_b'):
            side = group[side_name]
            with self.subTest(side=side['label']):
                constraints = _build_constraints(group['constraints'], side.get('override_target'))
                outcome = decision.evaluate_candidates(candidates, constraints, as_of=self.as_of)
                _check_expectation(self, outcome, side['expect'])
                card = outcome.to_pick_choice()
                self.assertIsNotNone(card)
                self.assertEqual(cards.check('pick_choice', cards.values_of(card)), ())
                self.assertEqual(card.primary_id, side['expect']['primary_id'])

    def test_pair_2_stale_verification_falls_back_to_ask(self):
        group = self.fixture['pairs']['stale_verification_fallback']
        constraints = _build_constraints(group['constraints'])
        fresh = decision.evaluate_candidates(_build_candidates(group['side_a']['candidates']), constraints, as_of=self.as_of)
        stale = decision.evaluate_candidates(_build_candidates(group['side_b']['candidates']), constraints, as_of=self.as_of)
        _check_expectation(self, fresh, group['side_a']['expect'])
        self.assertIsNotNone(fresh.to_pick_choice())
        _check_expectation(self, stale, group['side_b']['expect'])
        self.assertNotEqual(stale.verified_status, 'verified')
        self.assertIsNone(stale.to_pick_choice())
        self.assertIn('english_front_desk', stale.stale_keys)

    def test_pair_3_missing_hard_constraint_is_never_satisfied(self):
        group = self.fixture['pairs']['missing_hard_constraint']
        constraints = _build_constraints(group['constraints'])
        present = decision.evaluate_candidates(_build_candidates(group['side_a']['candidates']), constraints, as_of=self.as_of)
        missing = decision.evaluate_candidates(_build_candidates(group['side_b']['candidates']), constraints, as_of=self.as_of)
        _check_expectation(self, present, group['side_a']['expect'])
        _check_expectation(self, missing, group['side_b']['expect'])
        self.assertIsNone(missing.to_pick_choice())
        for result in missing.matrix['pl_sh_sample_food_a'].values():
            self.assertIn(result, decision.CONSTRAINT_RESULTS)

    def test_pair_4_discriminating_question_only_when_choice_flips(self):
        group = self.fixture['pairs']['discriminating_question']
        constraints = _build_constraints(group['constraints'])
        flips = decision.evaluate_candidates(_build_candidates(group['side_a']['candidates']), constraints, as_of=self.as_of)
        stable = decision.evaluate_candidates(_build_candidates(group['side_b']['candidates']), constraints, as_of=self.as_of)
        _check_expectation(self, flips, group['side_a']['expect'])
        self.assertIsNone(flips.to_pick_choice())
        _check_expectation(self, stable, group['side_b']['expect'])
        self.assertIsNotNone(stable.to_pick_choice())

    def test_pair_5_shop_price_boundary_rejects_fraud_verdicts_and_fields(self):
        group = self.fixture['pairs']['shop_price_boundary']
        valid_card = group['side_a']['card']
        values = {k: v for k, v in valid_card.items() if k != 'kind'}
        self.assertEqual(list(cards.check('shop_assist', values)), group['side_a']['expect_problems'])
        for case in group['side_b']['rejected_cards']:
            with self.subTest(code=case['code'], card=case['card']):
                bad_values = {k: v for k, v in case['card'].items() if k != 'kind'}
                self.assertEqual(cards.check('shop_assist', bad_values)[:1], (case['code'],))

    def test_posture_pairs_cover_all_five_postures(self):
        seen = set()
        for case in self.fixture['posture_pairs']:
            with self.subTest(text=case['text']):
                request = TurnRequest('r', 'acc', 'm', case['text'], 'en', date(2026, 12, 22), entry=case.get('entry'))
                route = router.Route(intents.BY_KEY[case['intent_key']] if case['intent_key'] != 'trip_edit' else intents.TRIP_EDIT)
                got = decision.classify_posture(request, route, Gate())
                self.assertEqual(got, case['posture'])
                self.assertIn(got, decision.POSTURES)
                seen.add(got)
        self.assertEqual(seen, set(decision.POSTURES))


class ThreeStateConstraintInvariantsTest(unittest.TestCase):
    def test_expired_and_unverified_facts_downgrade_both_satisfied_and_unsatisfied_to_unknown(self):
        hc = decision.HardConstraint('english_front_desk', 'truthy', True)
        as_of = date(2026, 12, 22)
        for status in ('satisfied', 'unsatisfied', 'unknown'):
            expired = decision.FactValue(value=True, status=status, verified_on='2026-11-01', review_due_on='2026-12-21')
            self.assertEqual(decision.evaluate_constraint(expired, hc, as_of=as_of), ('unknown', True))
            unverified = decision.FactValue(value=True, status=status, verified_on=None, review_due_on='2027-01-01')
            self.assertEqual(decision.evaluate_constraint(unverified, hc, as_of=as_of), ('unknown', False))
            undated_due = decision.FactValue(value=True, status=status, verified_on='2026-12-01', review_due_on=None)
            self.assertEqual(decision.evaluate_constraint(undated_due, hc, as_of=as_of), ('unknown', False))
            inverted = decision.FactValue(value=True, status=status, verified_on='2026-12-20', review_due_on='2026-12-10')
            self.assertEqual(decision.evaluate_constraint(inverted, hc, as_of=as_of), ('unknown', False))
        # Boundary: review_due_on == as_of is still fresh.
        due_today = decision.FactValue(value=True, status='satisfied', verified_on='2026-12-01', review_due_on='2026-12-22')
        self.assertEqual(decision.evaluate_constraint(due_today, hc, as_of=as_of), ('satisfied', False))
        self.assertEqual(decision.evaluate_constraint(None, hc, as_of=as_of), ('unknown', False))

    def test_no_match_when_all_candidates_are_verified_unsatisfied(self):
        hc = decision.HardConstraint('price_cny', 'max', 500)
        cand = decision.Candidate(
            id='pl_bj_a',
            facts={'price_cny': decision.FactValue(900, 'satisfied', '2026-12-01', '2027-01-01')},
            reason_keys=('r1',),
            tradeoff='Over budget.',
        )
        outcome = decision.evaluate_candidates((cand,), (hc,), as_of='2026-12-22')
        self.assertEqual(outcome.status, 'no_match')
        self.assertEqual(outcome.fallback, 'ask')
        self.assertEqual(outcome.matrix, {'pl_bj_a': {'price_cny': 'unsatisfied'}})
        self.assertIsNone(outcome.to_pick_choice())

    def test_overnight_window_covers_late_and_early_hours(self):
        hc = decision.HardConstraint('desk', 'covers_time', '01:00')
        fact = decision.FactValue('20:00-02:00', 'satisfied', '2026-12-01', '2027-01-01')
        self.assertEqual(decision.evaluate_constraint(fact, hc, as_of='2026-12-22'), ('satisfied', False))
        hc_day = decision.HardConstraint('desk', 'covers_time', '12:00')
        self.assertEqual(decision.evaluate_constraint(fact, hc_day, as_of='2026-12-22'), ('unsatisfied', False))

    def test_zero_window_matches_midnight_only_not_full_day(self):
        fact = decision.FactValue('00:00', 'satisfied', '2026-12-01', '2027-01-01')
        self.assertEqual(
            decision.evaluate_constraint(fact, decision.HardConstraint('desk', 'covers_time', '00:00'), as_of='2026-12-22'),
            ('satisfied', False),
        )
        for target in ('00:01', '12:00', '22:00', '23:30'):
            with self.subTest(target=target):
                self.assertEqual(
                    decision.evaluate_constraint(fact, decision.HardConstraint('desk', 'covers_time', target), as_of='2026-12-22'),
                    ('unsatisfied', False),
                )

    def test_non_truthy_ops_strictly_respect_fact_status(self):
        cases = (
            (decision.HardConstraint('price', 'max', 850), 780),
            (decision.HardConstraint('score', 'min', 4.0), 4.8),
            (decision.HardConstraint('tier', 'equals', 'quiet'), 'quiet'),
            (decision.HardConstraint('desk', 'covers_time', '20:00'), '24h'),
        )
        for hc, value in cases:
            for status in ('unknown', 'unsatisfied'):
                with self.subTest(op=hc.op, status=status):
                    fact = decision.FactValue(value=value, status=status, verified_on='2026-12-01', review_due_on='2027-01-01')
                    self.assertEqual(decision.evaluate_constraint(fact, hc, as_of='2026-12-22'), (status, False))

    def test_datetime_subclass_is_rejected_without_type_error(self):
        hc = decision.HardConstraint('english_front_desk', 'truthy', True)
        dt = datetime(2026, 12, 1, 12, 0)
        fact_bad_verified = decision.FactValue(True, 'satisfied', verified_on=dt, review_due_on='2027-01-01')
        fact_bad_due = decision.FactValue(True, 'satisfied', verified_on='2026-12-01', review_due_on=dt)
        self.assertEqual(decision.evaluate_constraint(fact_bad_verified, hc, as_of='2026-12-22'), ('unknown', False))
        self.assertEqual(decision.evaluate_constraint(fact_bad_due, hc, as_of='2026-12-22'), ('unknown', False))
        good_fact = decision.FactValue(True, 'satisfied', verified_on='2026-12-01', review_due_on='2027-01-01')
        with self.assertRaises(ValueError):
            decision.evaluate_constraint(good_fact, hc, as_of=dt)

    def test_empty_constraints_return_indeterminate_not_verified(self):
        cand = decision.Candidate(
            id='pl_bj_a',
            facts={'price_cny': decision.FactValue(500, 'satisfied', '2026-12-01', '2027-01-01')},
            reason_keys=('r1',),
            tradeoff='No constraints supplied.',
        )
        outcome = decision.evaluate_candidates((cand,), (), as_of='2026-12-22')
        self.assertEqual(outcome.status, 'indeterminate')
        self.assertEqual(outcome.verified_status, 'unknown')
        self.assertEqual(outcome.fallback, 'ask')
        self.assertIsNone(outcome.primary_id)
        self.assertIsNone(outcome.to_pick_choice())

    def test_would_flip_scales_linearly_for_500_candidates(self):
        n = 500
        # Worst-case no-flip with 0 survivors on dual constraints (previously ~858ms O(N^2)).
        cands_no_survivor = tuple(
            decision.Candidate(
                id=f'pl_bj_{i:04d}',
                rank=i,
                facts={
                    'price_cny': decision.FactValue(500 + i, 'satisfied', '2026-12-01', '2027-01-01'),
                    'ok': decision.FactValue(False, 'unsatisfied', '2026-12-01', '2027-01-01'),
                },
                reason_keys=('r1',),
                tradeoff='t',
            )
            for i in range(n)
        )
        constraints_max = (
            decision.HardConstraint('price_cny', 'max', None, 'budget_cny'),
            decision.HardConstraint('ok', 'truthy', True, 'ok'),
        )
        # Hardest covers_time no-flip: all 500 survive, winner 0 is 24h while 1..499 have distinct windows.
        cands_time = tuple(
            decision.Candidate(
                id=f'pl_sh_{i:04d}',
                rank=i,
                facts={
                    'desk': decision.FactValue(
                        '24h' if i == 0 else f'{(i % 20):02d}:{(i % 60):02d}',
                        'satisfied',
                        '2026-12-01',
                        '2027-01-01',
                    ),
                    'ok': decision.FactValue(True, 'satisfied', '2026-12-01', '2027-01-01'),
                },
                reason_keys=('r1',),
                tradeoff='t',
            )
            for i in range(n)
        )
        constraints_time = (
            decision.HardConstraint('desk', 'covers_time', None, 'arrival_time'),
            decision.HardConstraint('ok', 'truthy', True, 'ok'),
        )
        start = time.perf_counter()
        out_max = decision.evaluate_candidates(cands_no_survivor, constraints_max, as_of='2026-12-22')
        elapsed_max_ms = (time.perf_counter() - start) * 1000.0
        start = time.perf_counter()
        out_time = decision.evaluate_candidates(cands_time, constraints_time, as_of='2026-12-22')
        elapsed_time_ms = (time.perf_counter() - start) * 1000.0

        self.assertEqual(out_max.status, 'indeterminate')
        self.assertEqual(out_time.status, 'decided')
        self.assertEqual(out_time.primary_id, 'pl_sh_0000')
        self.assertLess(elapsed_max_ms, 50.0, f'max N=500 took {elapsed_max_ms:.2f}ms')
        self.assertLess(elapsed_time_ms, 50.0, f'covers_time N=500 took {elapsed_time_ms:.2f}ms')

    def test_would_flip_helpers_match_exact_semantics_across_ops(self):
        as_of = date(2026, 12, 22)
        # Single survivor still flips between winner and None on max/min.
        only = (
            decision.Candidate(
                id='pl_bj_only',
                facts={'price': decision.FactValue(500, 'satisfied', '2026-12-01', '2027-01-01')},
                reason_keys=('r1',),
                tradeoff='t',
            ),
        )
        self.assertTrue(decision._would_flip(only, (decision.HardConstraint('price', 'max', None),), decision.HardConstraint('price', 'max', None), as_of))
        self.assertTrue(decision._would_flip(only, (decision.HardConstraint('price', 'min', None),), decision.HardConstraint('price', 'min', None), as_of))
        # equals with distinct survivor values flips; single distinct value does not.
        eq_cands = (
            decision.Candidate('pl_bj_a', {'tag': decision.FactValue('x', 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=0),
            decision.Candidate('pl_bj_b', {'tag': decision.FactValue('y', 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=1),
        )
        eq_hc = (decision.HardConstraint('tag', 'equals', None),)
        self.assertEqual(decision.evaluate_candidates(eq_cands, eq_hc, as_of=as_of).status, 'needs_question')
        # Zero-window covers_time flips between midnight and other minutes.
        zero_cands = (
            decision.Candidate('pl_bj_a', {'desk': decision.FactValue('00:00', 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=0),
            decision.Candidate('pl_bj_b', {'desk': decision.FactValue('24h', 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=1),
        )
        self.assertEqual(
            decision.evaluate_candidates(zero_cands, (decision.HardConstraint('desk', 'covers_time', None, 'arrival_time'),), as_of=as_of).status,
            'needs_question',
        )

    def test_same_key_range_constraints_merge_by_severity_and_reject_over_budget(self):
        as_of = date(2026, 12, 22)
        over = (decision.Candidate('pl_bj_a', {'price': decision.FactValue(900, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 'over budget'),)
        for hc in (
            (decision.HardConstraint('price', 'max', 500), decision.HardConstraint('price', 'min', 100)),
            (decision.HardConstraint('price', 'min', 100), decision.HardConstraint('price', 'max', 500)),
        ):
            with self.subTest(hc=hc):
                out = decision.evaluate_candidates(over, hc, as_of=as_of)
                self.assertEqual(out.status, 'no_match')
                self.assertEqual(out.matrix, {'pl_bj_a': {'price': 'unsatisfied'}})
                self.assertIsNone(out.primary_id)
                self.assertIsNone(out.to_pick_choice())

        in_range = (decision.Candidate('pl_bj_a', {'price': decision.FactValue(300, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 'fits'),)
        decided = decision.evaluate_candidates(
            in_range,
            (decision.HardConstraint('price', 'max', 500), decision.HardConstraint('price', 'min', 100)),
            as_of=as_of,
        )
        self.assertEqual(decided.status, 'decided')
        self.assertEqual(decided.primary_id, 'pl_bj_a')
        self.assertEqual(decided.verified_status, 'verified')

        # Over-budget candidate must fail sibling max=500 before probing min=None.
        mixed_no_match = decision.evaluate_candidates(
            over,
            (decision.HardConstraint('price', 'max', 500), decision.HardConstraint('price', 'min', None, 'min_budget')),
            as_of=as_of,
        )
        self.assertEqual(mixed_no_match.status, 'no_match')
        self.assertEqual(mixed_no_match.matrix, {'pl_bj_a': {'price': 'unsatisfied'}})

        # When multiple survivors exist within max=500, missing min=None asks discriminating question.
        mixed_cands = (
            decision.Candidate('pl_bj_over', {'price': decision.FactValue(900, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=0),
            decision.Candidate('pl_bj_low', {'price': decision.FactValue(200, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=1),
            decision.Candidate('pl_bj_mid', {'price': decision.FactValue(400, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=2),
        )
        mixed_q = decision.evaluate_candidates(
            mixed_cands,
            (decision.HardConstraint('price', 'max', 500), decision.HardConstraint('price', 'min', None, 'min_budget')),
            as_of=as_of,
        )
        self.assertEqual(mixed_q.status, 'needs_question')
        self.assertEqual(mixed_q.discriminating_question, 'min_budget')

    def test_same_key_same_op_sibling_filters_survivors_without_false_needs_question(self):
        as_of = date(2026, 12, 22)
        over = (decision.Candidate('pl_bj_a', {'price': decision.FactValue(600, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 'over budget'),)
        hc = (
            decision.HardConstraint('price', 'max', 500, 'budget_cap'),
            decision.HardConstraint('price', 'max', None, 'budget_alt'),
        )
        out = decision.evaluate_candidates(over, hc, as_of=as_of)
        self.assertEqual(out.status, 'no_match')
        self.assertEqual(out.matrix, {'pl_bj_a': {'price': 'unsatisfied'}})
        self.assertIsNone(out.discriminating_question)

        both_missing = decision.evaluate_candidates(
            over,
            (decision.HardConstraint('price', 'max', None), decision.HardConstraint('price', 'min', None)),
            as_of=as_of,
        )
        self.assertEqual(both_missing.status, 'indeterminate')

    def test_same_key_n500_would_flip_scales_under_50ms(self):
        n = 500
        cands = tuple(
            decision.Candidate(
                id=f'pl_bj_{i:04d}',
                rank=i,
                facts={'price_cny': decision.FactValue(500 + i, 'satisfied', '2026-12-01', '2027-01-01')},
                reason_keys=('r1',),
                tradeoff='t',
            )
            for i in range(n)
        )
        scenarios = (
            (
                'mixed_max_min',
                (decision.HardConstraint('price_cny', 'max', 750), decision.HardConstraint('price_cny', 'min', None, 'min_budget')),
                'needs_question',
            ),
            (
                'same_op_max_max',
                (decision.HardConstraint('price_cny', 'max', 750), decision.HardConstraint('price_cny', 'max', None, 'max_budget')),
                'needs_question',
            ),
            (
                'both_none',
                (decision.HardConstraint('price_cny', 'max', None), decision.HardConstraint('price_cny', 'min', None)),
                'indeterminate',
            ),
        )
        for label, hc, expected_status in scenarios:
            with self.subTest(label=label):
                start = time.perf_counter()
                out = decision.evaluate_candidates(cands, hc, as_of='2026-12-22')
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                self.assertEqual(out.status, expected_status)
                self.assertLess(elapsed_ms, 50.0, f'{label} N=500 took {elapsed_ms:.2f}ms')

    def test_equals_distinguishes_bool_and_int(self):
        as_of = date(2026, 12, 22)
        for fact_val, target, expected in (
            (True, 1, 'unsatisfied'),
            (False, 0, 'unsatisfied'),
            (1, True, 'unsatisfied'),
            (0, False, 'unsatisfied'),
            (True, True, 'satisfied'),
            (False, False, 'satisfied'),
            (1, 1, 'satisfied'),
            (0, 0, 'satisfied'),
        ):
            with self.subTest(fact_val=fact_val, target=target):
                fact = decision.FactValue(fact_val, 'satisfied', '2026-12-01', '2027-01-01')
                hc = decision.HardConstraint('flag', 'equals', target)
                self.assertEqual(decision.evaluate_constraint(fact, hc, as_of=as_of), (expected, False))

        cand_true = decision.Candidate('pl_bj_true', {'flag': decision.FactValue(True, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=0)
        cand_one = decision.Candidate('pl_bj_one', {'flag': decision.FactValue(1, 'satisfied', '2026-12-01', '2027-01-01')}, ('r1',), 't', rank=1)
        mismatch = decision.evaluate_candidates((cand_true,), (decision.HardConstraint('flag', 'equals', 1),), as_of=as_of)
        self.assertEqual(mismatch.status, 'no_match')
        flip = decision.evaluate_candidates((cand_true, cand_one), (decision.HardConstraint('flag', 'equals', None, 'flag_q'),), as_of=as_of)
        self.assertEqual(flip.status, 'needs_question')
        self.assertEqual(flip.discriminating_question, 'flag_q')


class DecisionSwitchAndPrefixInvariantTest(unittest.TestCase):
    def test_switch_defaults_off_and_rejects_invalid_values(self):
        self.assertEqual(switch.DECISION, 'CJ_LIO_HARNESS_DECISION')
        self.assertFalse(switch.decision_enabled(environ={}))
        self.assertFalse(switch.decision_enabled(environ={switch.DECISION: '0'}))
        self.assertTrue(switch.decision_enabled(environ={switch.DECISION: '1'}))
        with self.assertLogs('cj_usage.audit', 'WARNING'):
            self.assertFalse(switch.decision_enabled(environ={switch.DECISION: 'yes'}))

    def test_off_preserves_route_context_and_trace_byte_for_byte(self):
        request = TurnRequest('run-1', 'acc-1', 'msg-1', 'Which hotel should I choose, A or B?', 'en', date(2026, 12, 22))
        state = TurnState()
        gate = safety_gate(request, state)
        tools = TableTools().definitions()

        with mock.patch.dict(os.environ, {switch.DECISION: '0'}, clear=False):
            route_off = router.route_intent(request, state, gate)
            ctx_off = context_module.assemble(request, state, route_off, tools)
            manual_posture_off = context_module.assemble(
                request, state, router.Route(route_off.intent, route_off.missing, route_off.by, posture='decide'), tools
            )
            res_off = handle_turn(request, ports([ModelTurn(text='Pick A.', usage=Usage())]))

        self.assertIsNone(route_off.posture)
        self.assertEqual(ctx_off, manual_posture_off)
        self.assertNotIn('Response posture:', ctx_off.sections[7].text)
        self.assertNotIn('posture', res_off.trace['route'])
        from cj_api.lio_harness.turn import _trace
        with mock.patch.dict(os.environ, {switch.DECISION: '0'}, clear=False):
            manual_trace = _trace(request, gate, router.Route(route_off.intent, route_off.missing, route_off.by, posture='decide'))
        self.assertNotIn('posture', manual_trace['route'])

    def test_on_injects_posture_only_in_section_7_and_keeps_prefix_key_identical(self):
        request = TurnRequest('run-1', 'acc-1', 'msg-1', 'Which hotel should I choose, A or B?', 'en', date(2026, 12, 22))
        state = TurnState()
        gate = safety_gate(request, state)
        tools = TableTools().definitions()

        with mock.patch.dict(os.environ, {switch.DECISION: '0'}, clear=False):
            route_off = router.route_intent(request, state, gate)
            ctx_off = context_module.assemble(request, state, route_off, tools)

        with mock.patch.dict(os.environ, {switch.DECISION: '1'}, clear=False):
            route_on = router.route_intent(request, state, gate)
            ctx_on = context_module.assemble(request, state, route_on, tools)
            res_on = handle_turn(request, ports([ModelTurn(text='Pick A.', usage=Usage())]))
            res_off_cmp = None
        with mock.patch.dict(os.environ, {switch.DECISION: '0'}, clear=False):
            res_off_cmp = handle_turn(request, ports([ModelTurn(text='Pick A.', usage=Usage())]))

        self.assertEqual(route_on.posture, 'decide')
        self.assertEqual(ctx_on.prefix_key(), ctx_off.prefix_key())
        self.assertEqual(ctx_on.system, ctx_off.system)
        self.assertEqual(ctx_on.tools, ctx_off.tools)
        self.assertEqual([s.text for s in ctx_on.sections[:7]], [s.text for s in ctx_off.sections[:7]])
        self.assertIn(decision.POSTURE_NOTES['decide'], ctx_on.sections[7].text)
        self.assertEqual(res_on.trace['route']['posture'], 'decide')
        self.assertEqual(res_on.trace['prefix_key'], ctx_off.prefix_key())
        self.assertEqual(res_on.trace['sections'][:7], res_off_cmp.trace['sections'][:7])
        self.assertNotIn('posture', res_off_cmp.trace['route'])

    def test_task_text_accepts_route_stub_without_posture_attribute(self):
        from types import SimpleNamespace

        request = TurnRequest('run-1', 'acc-1', 'msg-1', 'Hello', 'en', date(2026, 12, 22))
        state = TurnState()
        stub_route = SimpleNamespace(missing=())
        with mock.patch.dict(os.environ, {switch.DECISION: '0'}, clear=False):
            note_off = context_module.task_text(request, state, stub_route)
        with mock.patch.dict(os.environ, {switch.DECISION: '1'}, clear=False):
            note_on = context_module.task_text(request, state, stub_route)
        self.assertEqual(note_off, note_on)
        self.assertNotIn('Response posture:', note_on)


if __name__ == '__main__':
    unittest.main()
