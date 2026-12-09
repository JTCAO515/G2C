"""#2718: every 503 of the erasure routes writes one audit line naming the failing class, never content."""
import unittest

from cj_cleanup.core import Denied
from cj_memory_jobs.service import OperationWithheld
from cj_memory_withdrawal.erasure_api import _audit


class Audit(unittest.TestCase):
    def test_withheld_names_its_cause_and_never_the_message(self):
        try:
            try:
                raise Denied('unknown original model envelope secret-item')
            except Denied as error:
                raise OperationWithheld('secret-action') from error
        except OperationWithheld as withheld:
            with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
                _audit(True, 'ERASURE_OUTCOME_UNKNOWN', withheld)
                _audit(False, 'ERASURE_UNAVAILABLE', Denied('secret'))
        self.assertEqual(logs.output, [
            'WARNING:cj_usage.audit:MEMORY_ERASURE_FAILURE route=delete code=ERASURE_OUTCOME_UNKNOWN '
            'error_class=OperationWithheld cause_class=Denied stage=- commit_possible=True',
            'WARNING:cj_usage.audit:MEMORY_ERASURE_FAILURE route=progress code=ERASURE_UNAVAILABLE '
            'error_class=Denied cause_class=- stage=- commit_possible=-'])
        self.assertNotIn('secret', ''.join(logs.output))


if __name__ == '__main__':
    unittest.main()
