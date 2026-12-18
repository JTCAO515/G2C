"""#2647: the new chain's answer models get the RUN's Memory, as the old chain's do, and are told when they did not.

The worker here is the recording double of test_lio_harness_host with a Memory run and a `_memory_messages`; what that
method does (consent, guard, status) is the worker's own and is tested with it. lio_harness_memory_pg runs the real one.
"""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from cj_agent.provider import ProviderUnknown
from cj_api.lio_harness import context
from cj_api.lio_harness.testing import ListTrace
from cj_api.lio_harness_host import answer_memory
from cj_message.lio_plan_memory import MEMORY_PREFIX
from test_lio_harness_host import Legacy, Worker, call, run

QUESTION = 'What should I wear to a temple?'
ANSWER = 'Cover your shoulders and knees.'
ITEM = dict(slot='style', text='I like slow museum days', source_id='00000000-0000-4000-8000-000000000001', source_version=1)


def packet(items):
    return json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=items), ensure_ascii=False, separators=(',', ':'))


def message(items):
    return dict(role='user', content=MEMORY_PREFIX + packet(items))


def worker(script, *, stored=(ITEM,), given=None, status=None, unavailable=False, payload=None, guard=None, **options):
    """`stored`: the items the RUN captured. `given`: the Memory messages the guard leaves (None: all, unchanged)."""
    value = Worker(script, **options)
    raw = packet(list(stored)).encode() if payload is None else payload
    value.memory_run = SimpleNamespace(payload=raw, memory_unavailable=unavailable)
    value.memory_given = value.lio_memory_status = None
    value.reads = []

    def read(binding, text, *, answer=False):
        value.reads.append((text, answer))
        value.memory_given, value.lio_memory_status = guard, status
        kept = [dict(role='user', content=MEMORY_PREFIX + raw.decode())] if given is None else list(given)
        return [*kept, dict(role='user', content=text)]
    value._memory_messages = read
    return value


def models(value):
    return [argument for _, name, argument in value.operations if name == 'model.tool_turn']


def note(value):
    return models(value)[0].messages[-1]['content']


class Given(unittest.TestCase):
    def test_the_memory_message_is_first_and_byte_for_byte(self):
        value = worker([ANSWER])
        outcome = run(QUESTION, value)
        self.assertEqual(outcome.legacy.executed, [])
        self.assertEqual(value.reads, [(QUESTION, True)])
        sent = models(value)[0].messages
        self.assertEqual(sent[0], message([ITEM]))
        self.assertEqual(sum(m.get('content', '').startswith(MEMORY_PREFIX) for m in sent), 1)
        self.assertNotIn('museum', models(value)[0].system)
        self.assertIn(context.MEMORY_LINES['given'], note(value))
        self.assertIn('Known: saved preferences', note(value))
        self.assertNotIn('nothing on file', note(value))

    def test_every_model_call_of_the_turn_has_it(self):
        value = worker([[call('visitor_fact', {'topic': 'payment'})], ANSWER],
                       tools_table={'tool.visitor_fact': ProviderUnknown('unavailable')})
        run('How do I pay for things in China?', value)
        calls = models(value)
        self.assertEqual(len(calls), 2)
        for argument in calls:
            self.assertEqual(argument.messages[0], message([ITEM]))
            self.assertEqual(sum(m.get('content') == message([ITEM])['content'] for m in argument.messages), 1)

    def test_a_retry_has_it_too(self):
        value = worker(['', ANSWER])
        run(QUESTION, value)
        self.assertEqual([argument.messages[0] for argument in models(value)], [message([ITEM])] * 2)

    def test_the_erasure_fence_reads_the_input_with_it(self):
        value = worker([ANSWER])
        run(QUESTION, value)
        (messages, _, _), = value.histories
        self.assertEqual(messages[0], message([ITEM]))

    def test_the_turns_own_trace_does_not_hold_it(self):
        value, trace = worker([ANSWER]), ListTrace()
        run(QUESTION, value, trace=trace)
        self.assertNotIn('slow museum days', json.dumps(trace.records, default=str))

    def test_only_what_the_guard_left_is_sent(self):
        kept = dict(ITEM, text='I like window seats')
        value = worker([ANSWER], stored=(ITEM, kept), given=[message([kept])], guard=True)
        run(QUESTION, value)
        text = json.dumps(models(value)[0].messages)
        self.assertIn('window seats', text)
        self.assertNotIn('museum', text)


class Told(unittest.TestCase):
    def test_each_state_has_its_line(self):
        cases = (('empty', dict(stored=())),
                 ('empty', dict(given=[], guard=False, status='empty')),
                 ('not_granted', dict(given=[], guard=False, status='not_granted')),
                 ('withheld', dict(given=[], guard=False, status='unavailable')),
                 ('withheld', dict(given=[], guard=False)),
                 ('withheld', dict(stored=(), unavailable=True)),
                 ('withheld', dict(payload=b'not json')))
        for key, options in cases:
            with self.subTest(key=key, options=options):
                value = worker([ANSWER], **options)
                run(QUESTION, value)
                self.assertIn(context.MEMORY_LINES[key], note(value))
                for other in set(context.MEMORY_LINES) - {key}:
                    self.assertNotIn(context.MEMORY_LINES[other], note(value))

    def test_a_worker_with_no_memory_reads_nothing_and_says_nothing(self):
        value = Worker([ANSWER])
        run(QUESTION, value)
        self.assertNotIn('Saved preferences', note(value))
        self.assertEqual(answer_memory(value, None, QUESTION), ((), ''))

    def test_a_reply_that_calls_no_model_reads_no_memory(self):
        value = worker([])
        run('Who are you?', value)
        self.assertEqual((value.reads, value.operations), ([], []))

    def test_a_read_that_fails_gives_nothing_and_is_told_as_withheld(self):
        value = worker([ANSWER])

        def broken(binding, text, *, answer=False):
            raise LookupError('no reader')
        value._memory_messages = broken
        outcome = run(QUESTION, value)
        self.assertEqual(outcome.legacy.executed, [])
        self.assertIn(context.MEMORY_LINES['withheld'], note(value))
        self.assertFalse(any(m.get('content', '').startswith(MEMORY_PREFIX) for m in models(value)[0].messages))


class SafetyLead(unittest.TestCase):
    def test_a_turn_with_reviewed_safety_lines_keeps_them_whatever_memory_says(self):
        from cj_message.lio_safety import supplement
        text = 'I lost my passport in a taxi'
        lines = supplement(text, '', 'en').strip()
        self.assertTrue(lines)
        for switch in ('0', '1'):
            for options in (dict(), dict(unavailable=True), dict(given=[], guard=False, status='not_granted')):
                with self.subTest(safety_first=switch, options=options), \
                        mock.patch.dict(os.environ, {'CJ_LIO_SAFETY_FIRST': switch}):
                    value = worker([ANSWER], **options)
                    outcome = run(text, value)
                    self.assertEqual(outcome.legacy.executed, [])
                    said = ''.join(v for kind, v in value.events if kind == 'text_delta')
                    self.assertIn(lines.splitlines()[0], said)


class Recorded(unittest.TestCase):
    def effects(self, value):
        seen = []

        def used(captured, keep=None):
            seen.append(('used', keep is not None))
            return 'used-record'

        def given(captured, keep=None, *, given=True):
            seen.append(('given', keep is not None, given))
            return 'given-record'
        with mock.patch('cj_memory.titles.used_effect', used), mock.patch('cj_memory.given.given_effect', given):
            run(QUESTION, value)
        events = [e for e in value.events if e[0] != 'effect_committed' or e[1] in ('used-record', 'given-record')]
        return seen, events

    def test_handed_without_a_guard(self):
        seen, events = self.effects(worker([ANSWER]))
        self.assertEqual(seen, [('used', False), ('given', False, True)])
        self.assertEqual(events, [('text_delta', ANSWER), ('effect_committed', 'used-record'),
                                  ('effect_committed', 'given-record'), ('completed', '')])

    def test_handed_through_the_guard(self):
        seen, _ = self.effects(worker([ANSWER], given=[message([ITEM])], guard=True))
        self.assertEqual(seen, [('used', True), ('given', True, True)])

    def test_none_handed_is_recorded_as_none_and_shows_nothing_used(self):
        seen, events = self.effects(worker([ANSWER], given=[], guard=False, status='not_granted'))
        self.assertEqual(seen, [('given', False, False)])
        self.assertEqual(events, [('text_delta', ANSWER), ('effect_committed', 'given-record'), ('completed', '')])

    def test_the_context_record_says_whether_the_run_had_memory(self):
        for value, expected in ((worker([ANSWER]), True), (Worker([ANSWER]), False)):
            taken = []
            with mock.patch('cj_memory.given.mask_enabled', lambda: True), \
                    mock.patch('cj_message.lio_context_given.take', lambda run_id, *, memory: taken.append(memory)), \
                    mock.patch('cj_memory.given.given_effect', lambda *a, **k: None):
                run(QUESTION, value)
            self.assertEqual(taken, [expected])


if __name__ == '__main__':
    unittest.main()
