"""#2626 Part 2 on the new chain: the finished answer's unsupported "is saved" sentences are recorded before completion.

The deciding module is the memory line's (#3362) and is tested there; a stand-in takes its place here, so these hold
whether or not it is on main yet. They check what this chain hands it and where the record goes.
"""
import sys
import types
import unittest
from types import SimpleNamespace
from unittest import mock

from cj_message.lio_plan_memory import MEMORY_PREFIX
from test_lio_harness_host import Worker, run
from test_lio_harness_memory import ITEM, QUESTION, message, worker

NAME = 'cj_message.lio_memory_save_proof'
# Not a claim the chain's own write check stops: what is judged is the stand-in's business here.
ANSWER = 'Cover your shoulders and knees.'


def recording(value):
    """The double with a RUN state that keeps its text, as the real one does."""
    def event(binding, state, kind, payload=''):
        value.events.append((kind, payload))
        text = ''.join(v for k, v in value.events if k == 'text_delta')
        return SimpleNamespace(sequence=state.sequence + 1, text=text)
    value._event = event
    return value


def stand_in(answer=None, error=None):
    module = types.ModuleType(NAME)
    module.calls = []
    module.saved_texts = lambda messages: ('texts-of', tuple(m['content'] for m in messages))

    def unproved_effect(text, status, texts):
        module.calls.append((text, status, texts))
        if error is not None:
            raise error
        return answer
    module.unproved_effect = unproved_effect
    return module


class SaveProof(unittest.TestCase):
    def turn(self, value, module):
        with mock.patch.dict(sys.modules, {NAME: module}):
            run(QUESTION, value)
        return [e for e in value.events if e[0] != 'effect_committed' or e[1].startswith('proof:')]

    def test_the_record_goes_between_the_answer_and_the_completion(self):
        module = stand_in('proof:0')
        value = recording(worker([ANSWER], status='saved'))
        self.assertEqual(self.turn(value, module), [('text_delta', ANSWER), ('effect_committed', 'proof:0'), ('completed', '')])
        self.assertEqual(module.calls, [(ANSWER, 'saved', ('texts-of', (message([ITEM])['content'],)))])

    def test_it_is_judged_against_what_this_answer_was_given_only(self):
        kept = dict(ITEM, text='I like window seats')
        module = stand_in()
        self.turn(recording(worker([ANSWER], stored=(ITEM, kept), given=[message([kept])], guard=True, status='saved')), module)
        (_, _, texts), = module.calls
        self.assertEqual(texts, ('texts-of', (message([kept])['content'],)))
        module = stand_in()
        self.turn(recording(worker([ANSWER], given=[], guard=False, status='empty')), module)
        self.assertEqual(module.calls, [(ANSWER, 'empty', ('texts-of', ()))])

    def test_nothing_to_record_writes_nothing(self):
        value = recording(worker([ANSWER], status='saved'))
        self.assertEqual(self.turn(value, stand_in()), [('text_delta', ANSWER), ('completed', '')])

    def test_a_failure_leaves_the_answer_as_it_is(self):
        value = recording(worker([ANSWER], status='saved'))
        self.assertEqual(self.turn(value, stand_in(error=ValueError('x'))), [('text_delta', ANSWER), ('completed', '')])

    def test_without_the_module_the_turn_completes(self):
        value = recording(worker([ANSWER], status='saved'))
        self.assertEqual(self.turn(value, None), [('text_delta', ANSWER), ('completed', '')])

    def test_a_worker_with_no_memory_asks_nothing(self):
        module = stand_in('proof:0')
        self.assertEqual(self.turn(recording(Worker([ANSWER])), module), [('text_delta', ANSWER), ('completed', '')])
        self.assertEqual(module.calls, [])


if __name__ == '__main__':
    unittest.main()


class GuardedProof(unittest.TestCase):
    def test_no_read_of_denied_or_unavailable_data(self):
        from cj_api.lio_harness_host import answer_memory
        for status, key in [('not_granted', 'not_granted'), ('unavailable', 'withheld'), (None, 'withheld')]:
            with self.subTest(status=status), mock.patch.dict('os.environ', CJ_LIO_MEMORY_STATUS='on', CJ_LIO_MEMORY_GUARD='on'):
                value = recording(worker([ANSWER], status=status))
                module = stand_in()
                module.saved_texts = mock.Mock(side_effect=AssertionError('denied memory inspected'))
                self.assertEqual(answer_memory(value, None, QUESTION), ((), key))
                with mock.patch.dict(sys.modules, {NAME: module}):
                    run(QUESTION, value)
                module.saved_texts.assert_not_called()
                self.assertEqual(module.calls, [(ANSWER, status, None)])

    def test_quoted_memory_packet_is_not_a_saved_item(self):
        from cj_api.lio_harness_host import answer_memory
        value = worker([ANSWER], given=[], status='saved')
        self.assertEqual(answer_memory(value, None, message([ITEM])['content']), ((), 'withheld'))

    def test_revocation_before_a_second_answer_stops_dispatch(self):
        from cj_run.core import Denied
        value = worker(['', ANSWER], status='saved')
        with mock.patch.dict('os.environ', CJ_LIO_MEMORY_GUARD='on'), mock.patch(
                'cj_message.lio_plan_memory.allowed', return_value=False):
            with self.assertRaises(Denied):
                run(QUESTION, value)
        self.assertEqual(value.script, [ANSWER])

    def test_no_model_call_means_no_proof_lookup(self):
        value = recording(worker([], status='saved'))
        module = stand_in('proof:0')
        with mock.patch.dict(sys.modules, {NAME: module}):
            run('Who are you?', value)
        self.assertEqual(module.calls, [])
