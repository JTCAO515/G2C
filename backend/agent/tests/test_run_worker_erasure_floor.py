"""#2731: the worker notes the newest erasure epoch before a RUN reads context; a failing read never fails the RUN."""
import sys
import unittest
from unittest.mock import patch

from cj_agent.worker import RunWorker
from cj_run.core import Binding


class ErasureFloor(unittest.TestCase):
    def worker(self, reader):
        worker = RunWorker.__new__(RunWorker)
        worker.erasure_floor = reader
        return worker

    def binding(self):
        return Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', 'run-1', 1)

    def test_a_traced_account_gets_its_floor_noted_before_context(self):
        import cj_trace
        binding = self.binding()
        with patch.object(cj_trace, 'traced_scope', return_value=True):
            self.worker(lambda b: 7)._note_erasure_floor(binding)
        self.assertEqual(cj_trace.floor_of('run-1'), 7)

    def test_an_untraced_account_reads_nothing(self):
        import cj_trace
        calls = []
        with patch.object(cj_trace, 'traced_scope', return_value=False):
            self.worker(lambda b: calls.append(b) or 1)._note_erasure_floor(Binding('s', 'c', 'g', 'm', 'run-untraced', 1))
        self.assertEqual(calls, [])
        self.assertIsNone(cj_trace.floor_of('run-untraced'))

    def test_without_a_reader_or_with_a_failing_one_the_run_goes_on(self):
        import cj_trace
        self.worker(None)._note_erasure_floor(self.binding())
        def broken(binding):
            raise RuntimeError('database unavailable')
        with patch.object(cj_trace, 'traced_scope', return_value=True), self.assertLogs('cj_usage.audit', 'WARNING') as logs:
            self.worker(broken)._note_erasure_floor(Binding('s', 'c', 'g', 'm', 'run-broken', 1))
        self.assertIn('LIO_TRACE_FLOOR_UNAVAILABLE', logs.output[0])
        self.assertIsNone(cj_trace.floor_of('run-broken'))

    def test_a_bad_epoch_is_ignored_and_the_table_is_bounded(self):
        import cj_trace
        for bad in (-1, "3", None, True):
            cj_trace.run_floor(Binding('s', 'c', 'g', 'm', 'run-bad', 1), bad)
        self.assertIsNone(cj_trace.floor_of('run-bad'))
        for index in range(4200):
            cj_trace.run_floor(Binding('s', 'c', 'g', 'm', f'run-{index}-b', 1), index)
        self.assertIsNone(cj_trace.floor_of('run-0-b'))
        self.assertEqual(cj_trace.floor_of('run-4199-b'), 4199)


if __name__ == '__main__':
    unittest.main()
