"""#2807: the local evaluation budget keeps its fixed ledger clock, but AMap credentials it hands out are valid against
the real clock. With the old default (m4_original_period_end, 2026-12-01) every place and route call stopped unsent as
credentials_expired and the run ended as unknown."""
from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path

from eval.runtime import EVAL_LEDGER_CLOCK, eval_budget


class EvalBudget(unittest.TestCase):
    def test_the_ledger_clock_is_fixed_and_the_credentials_follow_the_mac_acceptance_approval(self):
        from cj_usage.authorization_deadlines import boundary, deadline
        with tempfile.TemporaryDirectory() as folder:
            budget = eval_budget(Path(folder) / 'journal')
            self.assertEqual(budget.deadline, deadline('mac_provider_acceptance'))
            self.assertEqual(budget.clock(), datetime(*EVAL_LEDGER_CLOCK, tzinfo=timezone.utc))
            self.assertLess(budget.clock(), boundary('m4_original_period_end'))   # the Meter's original period
            budget.check_date()

    def test_the_2807_day_is_inside_the_credentials_window(self):
        """2026-12-09: after m4_original_period_end (the old credentials expiry, so every AMap request was refused as
        credentials_expired before it was sent) and before the Mac acceptance deadline the credentials now carry."""
        from cj_usage.authorization_deadlines import boundary
        day = datetime(2026, 12, 9, 13, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            budget = eval_budget(Path(folder) / 'journal')
        self.assertLess(boundary('m4_original_period_end'), day)
        self.assertLess(day, budget.deadline)
        self.assertNotEqual(budget.deadline, boundary('m4_original_period_end'))

if __name__ == '__main__':
    unittest.main()
