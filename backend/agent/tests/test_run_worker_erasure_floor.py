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
        self.assertEqual(cj_trace.floor_of('run-1', 'scope-1'), 7)

    def test_an_untraced_account_reads_nothing(self):
        import cj_trace
        calls = []
        with patch.object(cj_trace, 'traced_scope', return_value=False):
            self.worker(lambda b: calls.append(b) or 1)._note_erasure_floor(Binding('s', 'c', 'g', 'm', 'run-untraced', 1))
        self.assertEqual(calls, [])
        self.assertIsNone(cj_trace.floor_of('run-untraced', 's'))

    def test_without_a_reader_or_with_a_failing_one_the_run_goes_on(self):
        import cj_trace
        self.worker(None)._note_erasure_floor(self.binding())
        def broken(binding):
            raise RuntimeError('database unavailable')
        with patch.object(cj_trace, 'traced_scope', return_value=True), self.assertLogs('cj_usage.audit', 'WARNING') as logs:
            self.worker(broken)._note_erasure_floor(Binding('s', 'c', 'g', 'm', 'run-broken', 1))
        self.assertIn('LIO_TRACE_FLOOR_UNAVAILABLE', logs.output[0])
        self.assertIsNone(cj_trace.floor_of('run-broken', 's'))

    def test_a_bad_epoch_is_ignored_and_the_table_is_bounded(self):
        import cj_trace
        for bad in (-1, "3", None, True):
            cj_trace.run_floor(Binding('s', 'c', 'g', 'm', 'run-bad', 1), bad)
        self.assertIsNone(cj_trace.floor_of('run-bad', 's'))
        for index in range(4200):
            cj_trace.run_floor(Binding('s', 'c', 'g', 'm', f'run-{index}-b', 1), index)
        self.assertIsNone(cj_trace.floor_of('run-0-b', 's'))
        self.assertEqual(cj_trace.floor_of('run-4199-b', 's'), 4199)

    def test_an_unreadable_or_unusable_floor_blocks_every_trace_row_of_the_run(self):
        """FAIL CLOSED (#2731 review of #3288): no floor, no trace row for that RUN."""
        import cj_trace

        class Sink:
            def __init__(self):
                self.items = []

            def submit(self, item):
                self.items.append(item)

        def failing(binding):
            raise RuntimeError('database unavailable')

        sink = Sink()
        cj_trace.install(sink, lambda subject: subject)
        try:
            with patch.object(cj_trace, 'traced_scope', return_value=True), \
                    patch.object(cj_trace.recorder, 'traced_scope', return_value=True):
                for index, reader in enumerate((failing, lambda b: None, lambda b: -1, lambda b: 'x', lambda b: True)):
                    run_id = f'run-closed-{index}'
                    binding = Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', run_id, 1)
                    with self.assertLogs('cj_usage.audit', 'WARNING') as logs:
                        self.worker(reader)._note_erasure_floor(binding)
                    self.assertTrue(cj_trace.run_blocked(run_id, 'scope-1'), index)
                    self.assertIn('LIO_TRACE_RUN_BLOCKED', ' '.join(logs.output))
                    self.assertNotIn('unavailable', ' '.join(logs.output) if index else '')   # codes only, no content
                    self.assertIsNone(cj_trace.begin(binding, kind='model', name='model.answer', raw=b'x'))
                    cj_trace.record(binding, 'check', 'harness.facts', input={'a': 1})
                self.assertEqual(sink.items, [])
                # A readable floor, and another RUN, still record.
                good = Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', 'run-open', 1)
                self.worker(lambda b: 3)._note_erasure_floor(good)
                self.assertFalse(cj_trace.run_blocked('run-open', 'scope-1'))
                self.assertEqual(cj_trace.floor_of('run-open', 'scope-1'), 3)
                cj_trace.record(good, 'check', 'harness.facts', input={'a': 1})
                self.assertEqual(len(sink.items), 1)
        finally:
            cj_trace.uninstall()

    def test_untraced_accounts_and_hosts_without_a_reader_are_never_blocked(self):
        import cj_trace
        binding = Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', 'run-quiet', 1)
        with patch.object(cj_trace, 'traced_scope', return_value=False):
            self.worker(lambda b: 1 / 0)._note_erasure_floor(binding)
        self.worker(None)._note_erasure_floor(binding)
        self.assertFalse(cj_trace.run_blocked('run-quiet', 'scope-1'))

    def test_a_run_seen_again_keeps_the_larger_floor(self):
        """总控 12-15 批 (停点 6): the same run id noted again keeps the larger epoch, never a smaller one."""
        import cj_trace
        binding = Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', 'run-twice', 1)
        self.assertTrue(cj_trace.run_floor(binding, 5))
        self.assertTrue(cj_trace.run_floor(binding, 9))
        self.assertEqual(cj_trace.floor_of('run-twice', 'scope-1'), 9)
        self.assertTrue(cj_trace.run_floor(binding, 5))
        self.assertEqual(cj_trace.floor_of('run-twice', 'scope-1'), 9)
        for bad in (-1, 'x', None, True):
            self.assertFalse(cj_trace.run_floor(binding, bad))
        self.assertEqual(cj_trace.floor_of('run-twice', 'scope-1'), 9)
        # Another account's run id is not this run: its floor starts afresh.
        other = Binding('scope-2', 'conv-1', 'gen-1', 'msg-1', 'run-twice', 1)
        self.assertTrue(cj_trace.run_floor(other, 2))
        self.assertEqual(cj_trace.floor_of('run-twice', 'scope-2'), 2)

if __name__ == '__main__':
    unittest.main()
