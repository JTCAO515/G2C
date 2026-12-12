"""#2990: a fixed-only refusal must not start a second model path through memory."""
import unittest
from unittest.mock import Mock, patch

from cj_api.lio_harness.data import Gate
from cj_api.lio_harness.testing import ListTrace

from test_lio_harness_host import Worker, run


class DeclineMemory(unittest.TestCase):
    def test_fixed_only_skips_extraction_and_publication_even_when_allowed(self):
        # Supply only the gate decision and copy. The host and handle_turn each route the request.
        declined = Gate('decline', ('synthetic',))
        for line in ('Synthetic refusal.', ''):
            with self.subTest(line=line):
                worker = Worker()
                worker.lio_memory = Mock(spec=['extract'])
                trace = ListTrace()
                with patch('cj_api.lio_harness_host.safety_gate', return_value=declined), \
                        patch('cj_api.lio_harness.turn.safety_gate', return_value=declined), \
                        patch('cj_api.lio_harness.turn.fixed_lines', return_value=line):
                    outcome = run('Synthetic request', worker, trace=trace)
                self.assertEqual(outcome.legacy.executed, [])
                self.assertEqual(trace.records[0]['route']['channel'], 'fixed_only')
                self.assertEqual(worker.operations, [])
                self.assertEqual([kind for kind, _ in worker.events], ['text_delta', 'completed'])
                self.assertTrue(worker.events[0][1])
                if line:
                    self.assertEqual(worker.events[0][1], line)
                worker.lio_memory.extract.assert_not_called()
                worker.lio_memory.extract.return_value.assert_not_called()
