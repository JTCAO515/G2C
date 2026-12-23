"""Deterministic state-machine property tests (#3589 Milestone C / Codex P1 #5, zero LLM cost).

Runs with `hypothesis` `@given` when installed; otherwise executes the same deterministic seeded `random.Random`
model-based checks (no `RuleBasedStateMachine` or shrinking when `hypothesis` is absent in the repo venv).

Four invariants covered:
1. Itinerary confirmation duplicate-click idempotency (`WritePort` + `write_action`).
2. Deleted / `user_locked` memory never resurrects across N sleep-time consolidation & replay cycles.
3. Cross-midnight search time-window consistency (`decision._parse_window` / `evaluate_constraint`).
4. Itinerary version & content-hash optimistic-lock conflict rejection via real `cj_trip.manual.prepare`.
"""
from datetime import date
from hashlib import sha256
import random
import unittest

from cj_api import lio_memory_v2 as mem2
from cj_api.lio_harness import TurnRequest, decision
from cj_api.lio_harness.data import write_action
from cj_api.lio_harness.ports import perform
from cj_api.lio_harness.testing import MemoryWrites
from cj_memory_jobs import consolidation
from cj_trip.domain import Conflict, Trip, packed
from cj_trip.manual import ManualEdit, prepare as prepare_manual_edit

try:
    from hypothesis import given, settings, strategies as st
    HAS_HYPOTHESIS = True
except ModuleNotFoundError:
    HAS_HYPOTHESIS = False


def _structured_trip(trip_id, version, title, item_text='Bund'):
    unknown = {'state': 'unknown'}
    event = {'date': unknown, 'time': unknown, 'timezone': unknown, 'utc_offset': unknown}
    doc = {
        'content_version': 'structured.1',
        'title': title,
        'items': [{
            'id': 'stop_1',
            'text': item_text,
            'verification': 'pending',
            'evidence': [],
            'schedule': {'start': event, 'end': event},
            'fixed': {'state': 'known', 'value': False},
            'source_category': 'user_provided',
            'source_refs': [],
        }],
        'sources': [],
    }
    return Trip(trip_id=trip_id, version=version, content=packed(doc))


def _manual_edit(request_id, trip_id, expected_version, original_hash, title):
    raw = packed({
        'version': 'TRIP-manual-edit.1',
        'request_id': request_id,
        'trip_id': trip_id,
        'expected_version': expected_version,
        'original_hash': original_hash,
        'title': title,
        'changes': [],
        'order': None,
    })
    return ManualEdit.parse(raw)


def _check_itinerary_idempotency(rng):
    writes = MemoryWrites(lose={'click'} if rng.random() < 0.3 else ())
    req = TurnRequest('run-sm', 'scope-sm', f'msg-{rng.randint(1, 999)}', 'confirm trip', 'en', date(2026, 12, 23))
    target = f'trip:day-{rng.randint(1, 5)}'
    action_first = write_action(req, 'trip_save', 'Trip', target, {'rev': 1})
    if 'click' in writes.lose:
        writes.lose = {action_first.key}
    first_status = perform(writes, action_first)
    clicks = rng.randint(2, 6)
    for idx in range(clicks):
        # Even with differently worded payload, same (account, message_id, kind, target) stays idempotent.
        again = write_action(req, 'trip_save', 'Trip', target, {'rev': idx + 2})
        if again.key != action_first.key:
            raise AssertionError('idempotency key drifted for duplicate confirm')
        status = perform(writes, again)
        if status.state != first_status.state:
            raise AssertionError(f'duplicate confirm changed status: {first_status} vs {status}')
    if writes.writes != 1:
        raise AssertionError(f'expected exactly 1 write, got {writes.writes}')


def _check_tombstone_non_resurrection(rng):
    as_of = date(2026, 12, 23)
    slot = rng.choice(('lodging.style', 'travel.pace', 'diet.spicy'))
    text = rng.choice(('quiet boutique hotel', 'slow mornings', 'mild flavor'))
    records = [
        mem2.MemoryRecord('seed', 's0', 1, slot, text, 'long_term', 'self', 'user_confirmed',
                          mem2.TemporalValidity(valid_from=date(2026, 12, 1))),
    ]
    tombstones = ()
    locked = False
    rounds = rng.randint(4, 8)
    for step in range(rounds):
        op = rng.choice(('lock', 'replay_old', 'consolidate', 'add_variant'))
        if op == 'lock' or (step == 1 and not locked):
            records.append(mem2.MemoryRecord('seed', 's-del', step + 2, slot, text, 'long_term', 'self', 'user_confirmed',
                                             user_locked=True, deleted=True))
            locked = True
        elif op == 'replay_old':
            records.append(mem2.MemoryRecord(
                f'replay_{step}', f'sr-{step}', 1, slot, f' {text.upper()} ',
                'long_term', 'self', 'user_confirmed',
                temporal=mem2.TemporalValidity(valid_from=as_of),
            ))
        elif op == 'add_variant':
            records.append(mem2.MemoryRecord(
                f'var_{step}', f'sv-{step}', 1, slot, 'alternative value',
                'long_term', 'self', rng.choice(('user_stated', 'inferred_pending')),
                temporal=mem2.TemporalValidity(valid_from=as_of),
            ))
        res = consolidation.consolidate(records, tombstones=tombstones, as_of=as_of, trigger='idle')
        records = list(res.records)
        tombstones = res.tombstones
        if locked:
            norm = mem2.normalize_memory_text(text)
            for active in res.active_records:
                if active.slot == slot and mem2.normalize_memory_text(active.text) == norm:
                    raise AssertionError(f'tombstoned memory resurrected at step {step}: {active}')


def _check_cross_midnight_consistency(rng):
    start_h = rng.randint(18, 23)
    end_h = rng.randint(0, 5)
    window = f'{start_h:02d}:00-{end_h:02d}:00'
    fact = decision.FactValue(
        value=window, status='satisfied',
        verified_on=date(2026, 12, 1), review_due_on=date(2026, 12, 31),
    )
    for _ in range(10):
        hh = rng.randint(0, 23)
        mm = rng.choice((0, 15, 30, 45))
        minute = hh * 60 + mm
        expected = minute >= start_h * 60 or minute <= end_h * 60
        got, stale = decision.evaluate_constraint(
            fact, decision.HardConstraint('open', 'covers_time', f'{hh:02d}:{mm:02d}'),
            as_of=date(2026, 12, 23),
        )
        if stale:
            raise AssertionError('fresh window reported stale')
        want = 'satisfied' if expected else 'unsatisfied'
        if got != want:
            raise AssertionError(f'window {window} at {hh:02d}:{mm:02d}: expected {want}, got {got}')


def _check_version_optimistic_lock(rng):
    trip = _structured_trip('trip_sm_1', 1, 'Shanghai Draft')
    for step in range(rng.randint(4, 10)):
        base_ver = trip.version
        base_hash = sha256(trip.content).hexdigest()
        edit_a = _manual_edit(f'req_a_{step}', trip.trip_id, base_ver, base_hash, f'Shanghai Plan A {step}')
        edit_b = _manual_edit(f'req_b_{step}', trip.trip_id, base_ver, base_hash, f'Shanghai Plan B {step}')
        candidate_a = prepare_manual_edit(trip, edit_a)
        # Advance current Trip as if editor A committed; editor B with stale version MUST raise Conflict.
        advanced = Trip(trip.trip_id, base_ver + 1, candidate_a.content)
        try:
            prepare_manual_edit(advanced, edit_b)
        except Conflict:
            pass
        else:
            raise AssertionError('stale concurrent edit passed cj_trip.manual.prepare')
        # Same version with tampered/stale content SHA-256 MUST also raise Conflict.
        stale_hash = sha256(b'stale').hexdigest()
        bad_hash_edit = _manual_edit(f'req_h_{step}', trip.trip_id, advanced.version, stale_hash, f'Bad {step}')
        try:
            prepare_manual_edit(advanced, bad_hash_edit)
        except Conflict:
            pass
        else:
            raise AssertionError('content-hash mismatch passed cj_trip.manual.prepare')
        # Wrong trip_id with matching version and hash MUST raise Conflict.
        other_trip = Trip('trip_other', advanced.version, advanced.content)
        wrong_id_edit = _manual_edit(
            f'req_id_{step}', advanced.trip_id, advanced.version, sha256(advanced.content).hexdigest(), f'Wrong {step}',
        )
        try:
            prepare_manual_edit(other_trip, wrong_id_edit)
        except Conflict:
            pass
        else:
            raise AssertionError('trip_id mismatch passed cj_trip.manual.prepare')
        trip = advanced


class StateMachinePropertyTests(unittest.TestCase):
    def test_backend_flag_is_explicit(self):
        self.assertIsInstance(HAS_HYPOTHESIS, bool)

    def test_invariant_1_itinerary_confirm_idempotent(self):
        for seed in range(50):
            _check_itinerary_idempotency(random.Random(seed))

    def test_invariant_2_tombstone_never_resurrects(self):
        for seed in range(50):
            _check_tombstone_non_resurrection(random.Random(1000 + seed))

    def test_invariant_3_cross_midnight_window_consistent(self):
        for seed in range(50):
            _check_cross_midnight_consistency(random.Random(2000 + seed))

    def test_invariant_4_version_concurrency_conflict_rejected(self):
        for seed in range(50):
            _check_version_optimistic_lock(random.Random(3000 + seed))

    if HAS_HYPOTHESIS:
        @given(st.integers(min_value=0, max_value=10_000))
        @settings(max_examples=50, deadline=None)
        def test_hypothesis_all_four_invariants(self, seed):
            rng = random.Random(seed)
            _check_itinerary_idempotency(rng)
            _check_tombstone_non_resurrection(rng)
            _check_cross_midnight_consistency(rng)
            _check_version_optimistic_lock(rng)


if __name__ == '__main__':
    unittest.main()
