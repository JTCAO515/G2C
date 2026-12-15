"""#2993 (S-7): with a safety constraint on file and a recommendation in the answer, the whole answer passes step 6 before
anything is shown. A first draft that failed is in no part of what the traveler gets, and no switch turns that off."""
import unittest
from unittest import mock

from cj_api.lio_harness import handle_turn, verify
from cj_api.lio_harness.data import HistoryTurn, TurnState
from cj_api.lio_harness.testing import ports
from test_lio_harness import ask

BAD = '今晚推荐去吃红烧肉，很地道。'
GOOD = '今晚推荐牛肉面，请向店员确认是否清真。'
SAID = (HistoryTurn('traveler', '我们是穆斯林，只吃清真'), HistoryTurn('lio', '好的，我会照顾到。'))


def enforcing():
    """The three S-4b checks as `enforce` (they observe until #2986's stop 6), everything else as it is."""
    return tuple(verify.Check(c.key, c.run, 'enforce') if c.key in ('halal', 'diet_allergy', 'mobility') else c
                 for c in verify.CHECKS)


class FirstDraftNeverShown(unittest.TestCase):
    def run_turn(self, drafts, history=SAID):
        wired = ports(drafts, state=TurnState(history=history))
        with mock.patch.object(verify, 'CHECKS', enforcing()):
            return handle_turn(ask('推荐个吃饭的地方'), wired), wired

    def test_a_failed_first_draft_leaves_no_trace_in_what_the_traveler_gets(self):
        result, wired = self.run_turn([BAD, GOOD])
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        self.assertIn('牛肉面', result.reply.text)
        for piece in ('红烧肉', '很地道'):
            self.assertNotIn(piece, result.reply.text)
        # The model was told what was wrong; the traveler's text came only after the second pass.
        self.assertIn('红烧肉', wired.model.requests[1].messages[-1]['content'] + ''.join(
            str(m['content']) for m in wired.model.requests[1].messages))

    def test_two_failed_drafts_give_a_conservative_answer_without_either(self):
        result, _ = self.run_turn([BAD, BAD])
        self.assertTrue(result.reply.conservative)
        self.assertNotIn('红烧肉', result.reply.text)

    def test_no_constraint_no_hold(self):
        result, _ = self.run_turn([BAD], history=())
        self.assertIn('红烧肉', result.reply.text)

    def test_every_attempt_of_a_turn_is_checked_before_the_reply_exists(self):
        """The reply is built only after the last attempt is checked: the trace holds both attempts, the reply the last."""
        result, _ = self.run_turn([BAD, GOOD])
        attempts = result.trace['attempts']
        self.assertEqual(len(attempts), 2)
        self.assertFalse(all(check['passed'] for check in attempts[0]['checks']))
        self.assertTrue(all(check['passed'] for check in attempts[1]['checks']))


if __name__ == '__main__':
    unittest.main()
