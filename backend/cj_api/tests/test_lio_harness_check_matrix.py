"""#2656: synthetic turn comparisons. Supplied status lines do not exercise a write port."""
from datetime import date
import unittest

from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, verify
from cj_api.lio_harness.data import WriteStatus
from cj_api.lio_harness.testing import ports


QUESTION = TurnRequest('run-2656', 'scope-2656', 'message-2656', 'Is the museum worth visiting?', 'en', date(2026, 12, 9))
RETRY = 'Check the details in the app.'


class CheckMatrix(unittest.TestCase):
    def test_disabling_one_check_preserves_the_others_on_every_attempt(self):
        draft = 'I have saved your trip. The museum is open 24 hours. Tickets are 637 yuan.'
        baseline = handle_turn(QUESTION, ports([draft, RETRY]))
        first, second = baseline.trace['attempts']
        keys = [check.key for check in verify.CHECKS]
        for attempt in (first, second):
            self.assertEqual([row['key'] for row in attempt['checks']], keys)
        self.assertEqual({row['key']: row['codes'] for row in first['checks'] if not row['passed']}, {
            'write_claims': ['unbacked_write'], 'no_absolutes': ['absolute_claim'], 'sourced': ['unsourced_fact']})
        self.assertTrue(all(row['passed'] for row in second['checks']))
        self.assertEqual(baseline.reply.text, RETRY)

        for key in keys:
            with self.subTest(disabled=key):
                wired = ports([draft, RETRY])
                result = handle_turn(QUESTION, wired, disabled_checks={key})
                # Only the unbacked save caused a retry. The other two warnings are observations.
                expected = [first] if key == 'write_claims' else [first, second]
                self.assertEqual(result.reply.text, draft if key == 'write_claims' else RETRY)
                self.assertEqual(len(wired.model.requests), len(expected))
                trace, = wired.trace.records
                for before, after in zip(expected, trace['attempts'], strict=True):
                    self.assertEqual(after['checks'], [row for row in before['checks'] if row['key'] != key])

    def test_only_done_supports_a_completion_claim_for_the_supplied_action(self):
        # The original four states include stopping (deletion still being cleared).
        # A trip proposal awaiting confirmation is also not a completed save.
        for kind, label, claim, extra in (
            ('trip_save', 'Shanghai day one', 'I have saved your trip.', ('proposed',)),
            ('memory_write', 'Quiet hotels', 'I have noted your preference.', ()),
            ('memory_delete', 'Quiet hotels', 'I just deleted that note.', ('stopping',)),
        ):
            for status in ('submitted_unknown', 'failed', 'done', *extra):
                with self.subTest(kind=kind, status=status):
                    state = TurnState(writes=(WriteStatus(kind, label, status),))
                    wired = ports([claim, RETRY], state=state)
                    result = handle_turn(QUESTION, wired)
                    checks = result.trace['attempts'][0]['checks']
                    row, = [check for check in checks if check['key'] == 'write_claims']
                    self.assertEqual(row['passed'], status == 'done')
                    self.assertEqual(result.reply.text, claim if status == 'done' else RETRY)
                    if status != 'done':
                        self.assertEqual(row['codes'], ['unbacked_write'])
                        self.assertEqual(row['quotes'], [claim])
