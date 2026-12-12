"""#2690: action identity and lost receipts at the in-process WritePort boundary."""
from dataclasses import replace
from datetime import date
import unittest
from unittest.mock import call, create_autospec

from cj_api.lio_harness import TurnRequest, TurnState, intents
from cj_api.lio_harness.checks import write_claims
from cj_api.lio_harness.data import Draft, WriteStatus, write_action
from cj_api.lio_harness.ports import WritePort, perform
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import MemoryWrites


REQUEST = TurnRequest('run-1', 'account-a', 'message-1', 'Save it', 'en', date(2026, 12, 12))
TRIP = write_action(REQUEST, 'trip_save', 'Shanghai', 'trip:day-1', {'day': 1})


class WriteRecovery(unittest.TestCase):
    def test_new_run_of_the_same_message_deduplicates_but_another_account_or_message_does_not(self):
        port = MemoryWrites()
        resent = write_action(replace(REQUEST, run_id='run-2'), 'trip_save', 'Shanghai day one',
                              'trip:day-1', {'day': 1, 'note': 'morning'})
        self.assertEqual(perform(port, TRIP).state, 'done')
        self.assertEqual(perform(port, resent).state, 'done')
        self.assertEqual((port.submitted, port.writes), ([TRIP.key, TRIP.key], 1))

        for request in (replace(REQUEST, account='account-b'), replace(REQUEST, message_id='message-2')):
            with self.subTest(request=request):
                distinct = write_action(request, 'trip_save', 'Shanghai', 'trip:day-1', {'day': 1})
                self.assertEqual(port.query(distinct).state, 'failed')  # no receipt in this scope
                self.assertEqual(perform(port, distinct).state, 'done')
        self.assertEqual(port.writes, 3)

    def test_lost_reply_queries_only_the_original_action_and_keeps_the_receipt(self):
        unknown = WriteStatus(TRIP.kind, TRIP.label, 'submitted_unknown')
        for receipt in (unknown, WriteStatus(TRIP.kind, TRIP.label, 'proposed'),
                        WriteStatus(TRIP.kind, TRIP.label, 'failed', 'The trip changed.')):
            with self.subTest(receipt=receipt):
                port = create_autospec(WritePort, instance=True)
                port.submit.return_value = unknown
                port.query.return_value = receipt
                result = perform(port, TRIP)
                self.assertEqual(port.mock_calls, [call.submit(TRIP), call.query(TRIP)])
                self.assertEqual(result, receipt)
                problems = write_claims(Draft('I have saved your trip.'), REQUEST, TurnState(writes=(result,)),
                                        Route(intents.GENERAL), ())
                self.assertEqual([problem.code for problem in problems], ['unbacked_write'])

    def test_known_outcomes_do_not_trigger_reconciliation_or_an_implicit_retry(self):
        deletion = write_action(replace(REQUEST, text='Forget it'), 'memory_delete', 'Tea', 'memory:tea', {})
        for action, state in ((TRIP, 'proposed'), (TRIP, 'failed'), (TRIP, 'done'), (deletion, 'stopping')):
            with self.subTest(state=state):
                port = create_autospec(WritePort, instance=True)
                receipt = WriteStatus(action.kind, action.label, state)
                port.submit.return_value = receipt
                self.assertEqual(perform(port, action), receipt)
                self.assertEqual(port.mock_calls, [call.submit(action)])
