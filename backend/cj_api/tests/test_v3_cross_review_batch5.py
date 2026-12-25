"""Regression & concurrency tests for Cross-Review Batch 5:
- BDG-lite FactDependency revision pinning & STALE invalidation on FactCard change or hard expiry (Opus §1.3 / GPT §1.1)
- CP-SAT process-local Semaphore(1) serialization & queue-budget timeout guard (Opus C5 / GPT §3.6)
- trip_edit feasibility conflict surfacing without relaxing ADR-0014 / #3353 code-written state text
"""
from datetime import date
import threading
import time
from types import SimpleNamespace
import unittest

from cj_api.lio_harness import feasibility_adapter as fa
from cj_api.lio_harness.data import TurnRequest
from cj_api.lio_harness.intents import EDIT_TRIP
from cj_api.lio_harness.trip_edit import PROPOSED, outcome, settle
from cj_api.lio_trip_save import TripSavePort


class FactDependencyStaleDetectionTests(unittest.TestCase):
    def test_revision_change_and_hard_expiry_mark_plan_stale(self):
        card_v1 = SimpleNamespace(
            key='entry.transit.240h',
            verified_on='2026-12-09',
            review_on='2027-01-08',
            hard_deadline=date(2027, 1, 8),
            values={'hours': 240, 'ports': 60},
            text='240h transit policy',
        )
        sha_v1 = fa.fact_card_revision_sha256(card_v1)
        dep = fa.FactDependency(fact_key=card_v1.key, fact_sha256=sha_v1, hard_deadline='2027-01-08')

        # Unchanged before deadline -> VALID (real_feasibility remains UNKNOWN).
        ok = fa.check_fact_dependencies((dep,), {card_v1.key: card_v1}, today=date(2026, 12, 26))
        self.assertEqual(ok['status'], 'VALID')
        self.assertEqual(ok['real_feasibility'], 'UNKNOWN')
        self.assertEqual(ok['stale_keys'], ())

        # On 2027-01-08 hard deadline -> STALE!
        expired = fa.check_fact_dependencies((dep,), {card_v1.key: card_v1}, today=date(2027, 1, 8))
        self.assertEqual(expired['status'], 'STALE')
        self.assertIn(card_v1.key, expired['stale_keys'])
        self.assertEqual(expired['reasons'][card_v1.key], 'fact_hard_expired')

        # Card updated with new rule -> sha changes -> STALE!
        card_v2 = SimpleNamespace(
            key='entry.transit.240h',
            verified_on='2027-01-08',
            review_on='2027-02-07',
            hard_deadline=date(2027, 2, 7),
            values={'hours': 240, 'ports': 65},
            text='240h transit policy updated',
        )
        changed = fa.check_fact_dependencies((dep,), {card_v2.key: card_v2}, today=date(2027, 1, 9))
        self.assertEqual(changed['status'], 'STALE')
        self.assertEqual(changed['reasons'][card_v1.key], 'fact_revision_changed')


class CpSatSemaphoreQueueBudgetTests(unittest.TestCase):
    def test_queue_exhaustion_returns_timeout_without_starving_vcpus(self):
        # Hold the process-local CP-SAT semaphore in another thread to prove bounded wait returns TIMEOUT cleanly.
        held = threading.Event()
        release = threading.Event()

        def holder():
            fa._CPSAT_SEMAPHORE.acquire()
            held.set()
            release.wait(timeout=2.0)
            fa._CPSAT_SEMAPHORE.release()

        t = threading.Thread(target=holder)
        t.start()
        try:
            self.assertTrue(held.wait(timeout=1.0))
            visit = fa.DraftVisitSpec('v1', 1, 3600, ((32400, 61200),))
            t0 = time.monotonic()
            res = fa.check_draft_feasibility(1, (visit,), max_seconds=0.05)
            elapsed = time.monotonic() - t0
            self.assertEqual(res.status, 'TIMEOUT')
            self.assertEqual(res.reason, 'QUEUE_BUDGET_EXHAUSTED')
            self.assertEqual(res.real_feasibility, 'UNKNOWN')
            self.assertLess(elapsed, 0.5)
        finally:
            release.set()
            t.join(timeout=2.0)


class TripEditConflictSurfacingTests(unittest.TestCase):
    def test_settle_preserves_adr0014_pending_language_and_appends_code_conflict_lines(self):
        req_zh = TurnRequest(account='acct', run_id='r1', message_id='m1', text='把故宫改到周一上午', locale='zh', today=date(2026, 12, 26))
        req_en = TurnRequest(account='acct', run_id='r2', message_id='m2', text='Move Forbidden City to Monday morning', locale='en', today=date(2026, 12, 26))
        calls = [
            {
                'kind': 'tool',
                'name': EDIT_TRIP,
                'withheld': False,
                'content': PROPOSED + '\n! closed_on_date: Palace Museum closed on Mondays',
            },
        ]
        self.assertEqual(outcome(calls), 'proposed')
        # Even if model hallucinates "已改好", settle() uses code's ADR-0014 pending wording + code conflict note!
        zh_reply = settle('我已经帮你把故宫改好到周一上午了！', calls, req_zh)
        self.assertIn('确认之前，行程不会变', zh_reply)
        self.assertIn('Palace Museum closed on Mondays', zh_reply)
        self.assertNotIn('改好', zh_reply)

        en_reply = settle("I've moved it to Monday morning. You're all set!", calls, req_en)
        self.assertIn('until you confirm it there', en_reply)
        self.assertIn('Palace Museum closed on Mondays', en_reply)
        self.assertNotIn('all set', en_reply)

    def test_trip_save_port_extracts_conflict_lines_from_feasibility_findings(self):
        from cj_agent.draft import trip_scope_for
        fake_journey = SimpleNamespace(scope=trip_scope_for('acct'), needs_scope=None)
        req = TurnRequest(account='acct', run_id='r1', message_id='m1', text='edit', locale='en', today=date(2026, 12, 26))
        port = TripSavePort(req, fake_journey, n=1, handles_as_of=None)
        port._feasibility_box.append(
            SimpleNamespace(
                findings=(
                    SimpleNamespace(severity='CONFLICT', code='closed_on_date', message='Palace Museum is closed on Monday'),
                    SimpleNamespace(severity='INFO', code='ok', message='Ignored info note'),
                ),
            ),
        )
        self.assertEqual(port.last_conflict_lines(), ('Palace Museum is closed on Monday',))


if __name__ == '__main__':
    unittest.main()
