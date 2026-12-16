"""#2655: an answer call that ended with nothing to use is asked once more, behind CJ_LIO_EMPTY_REASK.

The errors carry the marks the provider puts on them (agent/tests/test_provider_unusable_output.py shows which wire
responses get which); everything from WorkerModel up is the real code.
"""
import os
import unittest
from unittest import mock

from cj_agent.provider import ProviderUnknown
from cj_api.lio_harness import failure
from cj_api.lio_harness.testing import ListTrace
from cj_api.lio_harness_host import memory_intent
from test_lio_harness_direct_failures import direct_failures
from test_lio_harness_host import Legacy, Worker, logged, run

SWITCH = 'CJ_LIO_EMPTY_REASK'
QUESTION = 'What should I wear to a temple?'
ANSWER = 'Cover your shoulders and knees.'
KINDS = {'length': ('output_truncated', True, 'empty_answer'),
         'empty': ('output_unusable', 'empty', 'empty_answer'),
         'arguments': ('output_unusable', 'arguments', 'bad_format')}


def ended(kind):
    error = ProviderUnknown('M4 streaming turn incomplete')
    name, value, _ = KINDS[kind]
    setattr(error, name, value)
    return error


def switch(value):
    return mock.patch.dict(os.environ, {SWITCH: value})


class Reask(unittest.TestCase):
    def test_off_or_mistyped_the_run_ends_as_the_worker_decides(self):
        for value in (None, '0', 'true'):
            for kind in KINDS:
                with self.subTest(value=value, kind=kind), mock.patch.dict(os.environ):
                    os.environ.pop(SWITCH, None)
                    if value is not None:
                        os.environ[SWITCH] = value
                    worker = Worker([ended(kind), ANSWER])
                    with self.assertRaises(ProviderUnknown):
                        run(QUESTION, worker)
                    self.assertEqual(worker.script, [ANSWER])
                    self.assertNotIn('completed', [event for event, _ in worker.events])

    def test_on_each_kind_is_asked_again_with_its_reason(self):
        for kind, (_, _, code) in KINDS.items():
            with self.subTest(kind=kind), switch('1'):
                worker, trace = Worker([ended(kind), ANSWER]), ListTrace()
                _, lines = logged(self, lambda: run(QUESTION, worker, trace=trace))
                self.assertEqual(lines, [f'LIO_HARNESS_MODEL_UNUSABLE run_id=run-1 step=0 kind={kind}',
                                         'LIO_HARNESS_TURN run_id=run-1 outcome=answered_after_retry intent=general'])
                self.assertEqual([event for event in worker.events if event[0] != 'effect_committed'],
                                 [('text_delta', ANSWER), ('completed', '')])
                self.assertEqual([key for key, name, _ in worker.operations if name == 'model.tool_turn'],
                                 ['model.tool_turn.0', 'model.tool_turn.1'])
                record, = trace.records
                first = [c for check in record['attempts'][0]['checks'] for c in check['codes']]
                self.assertIn(code, first)
                again = worker.operations[-1][2].messages[-1]['content']
                self.assertIn('could not be read' if kind == 'arguments' else 'answer was empty', again)

    def test_on_twice_is_the_conservative_answer_and_no_third_call(self):
        for kind in KINDS:
            with self.subTest(kind=kind), switch('1'):
                worker = Worker([ended(kind), ended(kind), ANSWER])
                run(QUESTION, worker)
                self.assertEqual(worker.script, [ANSWER])
                self.assertEqual([event for event in worker.events if event[0] != 'effect_committed'],
                                 [('text_delta', failure.CONSERVATIVE['en']), ('completed', '')])

    def test_on_any_other_unknown_outcome_still_ends_the_run(self):
        duplicate = ProviderUnknown('M4 original model outcome unknown')
        odd = ProviderUnknown('M4 streaming turn incomplete')
        odd.output_unusable = 'something else'
        for error in (ProviderUnknown('transport error'), duplicate, odd):
            with self.subTest(error=str(error)), switch('1'):
                worker = Worker([error, ANSWER])
                with self.assertRaises(ProviderUnknown):
                    run(QUESTION, worker)
                self.assertEqual(worker.script, [ANSWER])

    def test_on_an_emergency_keeps_its_reviewed_lines(self):
        from cj_message.lio_safety import supplement
        message = 'I lost my passport in a taxi'
        with switch('1'):
            worker = Worker([ended('empty'), ended('empty')])
            run(message, worker)
        self.assertEqual(worker.events[0], ('text_delta', supplement(message, '', 'en').strip()))

    def test_the_questions_that_failed_outright_on_12_08_are_answered(self):
        """Box 5 of #2655, the questions the new chain takes: each, with each kind of failed call, ends completed with
        text. The four it declines (planning, memory commands) go to the old chain and are not covered here."""
        declined = {('ft-01', 's3', 't23'), ('ft-01', 's5', 't32'), ('ft-02', 's2', 't14'), ('ft-04', 's2', 't09')}
        questions = [item for item in direct_failures() if item[0] not in declined]
        self.assertEqual(len(questions), 10)
        for key, turn, history in questions:
            for kind in KINDS:
                with self.subTest(question=key, kind=kind), switch('1'):
                    worker, trace = Worker([ended(kind), ended(kind)]), ListTrace()
                    outcome = run(turn['user'], worker, Legacy(texts=history), locale=turn['locale'],
                                  memory_intent=memory_intent, trace=trace)
                    self.assertEqual(outcome.legacy.executed, [])
                    self.assertEqual(worker.script, [])
                    record, = trace.records
                    self.assertEqual((record['outcome'], len(record['attempts'])), ('conservative', 2))
                    answer, = [value for event, value in worker.events if event == 'text_delta']
                    self.assertTrue(answer.strip())
                    self.assertEqual(worker.events[-1][0], 'completed')


if __name__ == '__main__':
    unittest.main()
