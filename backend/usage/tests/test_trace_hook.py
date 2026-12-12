"""#2646: the registered exit hands its exact input and output to cj_trace, and nothing else changes."""
from types import SimpleNamespace
from unittest.mock import patch
import os
import unittest

import cj_trace
from cj_usage.core import Command, Config, Meter
from cj_usage.metered_exit import BudgetExceeded, _PreparedCall
from cj_usage.registered_exit import InvocationInput, RegisteredExit, Registration
from test_core import TransactionFake

SCOPE = 'local:test:alice'
BINDING = SimpleNamespace(scope=SCOPE, run_id='run', conversation_id='chat', message_id='msg')


class ScopedFake(TransactionFake):
    scope = 'account'


class Sink:
    def __init__(self):
        self.items = []

    def submit(self, item):
        self.items.append(item)


class Step:
    ledger_scope = 'account'

    def __init__(self, command):
        self.command, self.binding = command, BINDING


class TraceHook(unittest.TestCase):
    def setUp(self):
        self.time = 100
        self.repo = ScopedFake()
        self.config = Config('provider_call', 10, 0, 1000, 20, 3, 20, 50)
        self.meter = Meter(self.repo, self.config, lambda: self.time)
        self.exit = RegisteredExit(self.config, lambda binding, account: self.meter, clock=lambda: self.time,
                                   output_limits=dict(model=20, tool=20, memory=20), environment='local',
                                   registrations={'model.answer': Registration('model', lambda a: InvocationInput(
                                       b'{"messages":[{"role":"user","content":"hi"}]}', lambda: lambda: (chunk for chunk in ['o', 'k'])))})
        self.sink = Sink()
        cj_trace.install(self.sink, lambda subject: 'local:test:' + subject)
        self.env = patch.dict(os.environ, {cj_trace.SWITCH: '1', cj_trace.SUBJECTS: '["alice"]'})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        cj_trace.uninstall()

    def prepared(self, ident='a'):
        command = Command(ident, 'operation', 'run', 'model', 'a' * 64, 2, 2)
        def create(binding, key, registration, kind, raw, output_limit):
            self.created = raw
            return Step(command)
        with patch('cj_usage.registered_exit.OperationStore') as store:
            store.return_value.create.side_effect = create
            return self.exit.prepare_operation(SimpleNamespace(valid=lambda _: True), BINDING, 'op', 'model.answer',
                                               None, stage='answer')

    def test_traced_call_streams_the_same_chunks_and_records_input_and_output(self):
        call = self.prepared()
        self.assertIsNotNone(call.trace)
        self.assertEqual(list(self.exit.stream(call)), ['o', 'k'])
        self.assertEqual(self.repo.ledger.attempts['a'].state, 'settled')
        [item] = self.sink.items
        self.assertEqual((item['kind'], item['name'], item['attempt_id'], item['status'], item['output']),
                         ('model', 'model.answer', 'a', 'ok', 'ok'))
        self.assertEqual(item['input'], self.created)            # the exact bytes the Meter command digests

    def test_switch_off_leaves_no_trace_on_the_call(self):
        with patch.dict(os.environ, {cj_trace.SWITCH: '0'}):
            call = self.prepared()
        self.assertIsNone(call.trace)
        self.assertEqual(list(self.exit.stream(call)), ['o', 'k'])
        self.assertEqual(self.sink.items, [])

    def test_untraced_account_and_uninstalled_tracer_record_nothing(self):
        with patch.dict(os.environ, {cj_trace.SUBJECTS: '["bob"]'}):
            self.assertIsNone(self.prepared('b').trace)
        cj_trace.uninstall()
        self.assertIsNone(self.prepared('c').trace)

    def test_budget_failure_is_recorded_with_its_class_and_still_raised(self):
        call = self.prepared()
        self.time = 1000                                  # period over: refused before reserve
        with self.assertRaises(BudgetExceeded):
            list(self.exit.stream(call))
        self.assertEqual(self.sink.items[-1]['status'], 'error:BudgetExceeded')

    def test_plain_prepared_call_without_trace_field_value_streams_as_before(self):
        command = Command('p', 'operation', 'run', 'model', 'a' * 64, 2, 2)
        call = _PreparedCall(Step(command), lambda: (lambda: (chunk for chunk in ['x'])), 'answer', lambda: True)
        self.assertEqual(list(self.exit.stream(call)), ['x'])
        self.assertEqual(self.sink.items, [])


if __name__ == '__main__':
    unittest.main()
