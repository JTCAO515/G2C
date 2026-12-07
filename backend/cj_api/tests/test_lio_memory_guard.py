"""#2084 / #2067: every other path that hands the run's memory to a model follows the consent and health/religion rules
behind CJ_LIO_MEMORY_GUARD (off by default; off, every path is byte for byte as before)."""
from datetime import date
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from contextlib import contextmanager
from cj_api.lio_exploration_profile import memory_prefill, merge, snapshot
from cj_api.local_lio_rich_source import RichProfileSource
from cj_memory.runtime import RuntimeDenied
from cj_api.lio_planning_grounding import PlanningTurn
from cj_api.local_lio_exploration import ExplorationPlanning
from cj_api.local_lio_exploration_profile import ProfileContext
from cj_api.local_lio_national import NationalLioPlanning
from cj_api.local_lio_planning import discuss
from cj_message import lio_plan_memory as pm
from cj_run.core import Binding, State
from test_lio_plan_memory import MemoryRun, Worker as DiscussionWorker
from test_lio_planning_flow import flow

PREFIX = pm.MEMORY_PREFIX
TEXTS = ('我喜欢慢节奏的旅行', '我对花生过敏', 'I like museums')
CLEAN = ['我喜欢慢节奏的旅行', 'I like museums']
BINDING = Binding('scope', 'conversation', 'generation', 'message', 'run', 1)


def memory_texts(messages):
    memory = [m for m in messages if type(m.get('content')) is str and m['content'].startswith(PREFIX)]
    return [i['text'] for m in memory for i in json.loads(m['content'][len(PREFIX):])['items']]


def granted(value):
    return SimpleNamespace(plan_memory_allowed=lambda scope: value)


class Env(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('CJ_LIO_MEMORY_GUARD', 'CJ_LIO_PLAN_MEMORY', 'CJ_LIO_MEMORY_USED', 'CJ_LIO_MEMORY_CONSENT_REQUIRED'):
            os.environ.pop(name, None)

    def guard(self, consent=False):
        os.environ['CJ_LIO_MEMORY_GUARD'] = 'on'
        if consent:
            os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = '1'


class Helpers(Env):
    def test_given_payload_is_what_the_model_gets(self):
        # #2084 review P2: the intake rejection capture describes the memory actually sent, filtered or absent.
        payload = json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=[dict(text=t) for t in TEXTS]), ensure_ascii=False)
        messages = [dict(role='user', content=PREFIX + payload), dict(role='user', content='question')]
        self.assertEqual(pm.given_payload(messages), payload.encode('utf-8'))
        kept, _ = pm.shape(messages, True)
        self.assertEqual([i['text'] for i in json.loads(pm.given_payload(kept))['items']], CLEAN)
        self.assertIsNone(pm.given_payload(pm.shape(messages, False)[0]))
        self.assertIsNone(pm.given_payload([dict(role='user', content='question')]))

    def test_the_switch_is_off_by_default_and_strict(self):
        self.assertFalse(pm.guard_enabled())
        os.environ['CJ_LIO_MEMORY_GUARD'] = 'on'
        self.assertTrue(pm.guard_enabled())
        for bad in ('', '1', 'ON', 'true'):
            os.environ['CJ_LIO_MEMORY_GUARD'] = bad
            with self.assertRaises(ValueError):
                pm.guard_enabled()

    def test_off_returns_the_very_same_list_and_reads_nothing(self):
        messages = MemoryRun(list(TEXTS)).messages('北京一日游')
        worker = SimpleNamespace(lio_memory=SimpleNamespace(plan_memory_allowed=lambda scope: 1 / 0))
        os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = '1'
        out, given = pm.guarded(worker, BINDING, messages)
        self.assertIs(out, messages)
        self.assertIsNone(given)

    def test_on_removes_health_and_religion_items_and_keeps_the_rest(self):
        self.guard()
        out, given = pm.guarded(SimpleNamespace(), BINDING, MemoryRun(list(TEXTS)).messages('北京一日游'))
        self.assertEqual(memory_texts(out), CLEAN)
        self.assertEqual(out[-1], dict(role='user', content='北京一日游'))
        self.assertTrue(given)
        out, given = pm.guarded(SimpleNamespace(), BINDING, MemoryRun(['我对花生过敏']).messages('x'))
        self.assertEqual((out, given), ([dict(role='user', content='x')], False))

    def test_with_consent_required_only_a_granted_account_keeps_memory(self):
        self.guard(consent=True)
        cases = ((granted(True), CLEAN), (granted(False), []), (granted(None), []), (None, []),
                 (SimpleNamespace(plan_memory_allowed=lambda scope: 1 / 0), []), (SimpleNamespace(), []))
        for lio_memory, expected in cases:
            with self.subTest(lio_memory=lio_memory):
                worker = SimpleNamespace(lio_memory=lio_memory)
                out, given = pm.guarded(worker, BINDING, MemoryRun(list(TEXTS)).messages('北京一日游'))
                self.assertEqual(memory_texts(out), expected)
                self.assertEqual(given, bool(expected))
                self.assertEqual(out[-1], dict(role='user', content='北京一日游'))

    def test_an_unreadable_consent_switch_is_no(self):
        self.guard()
        os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = 'yes'
        self.assertFalse(pm.allowed(SimpleNamespace(lio_memory=granted(True)), BINDING))

    def test_the_used_filter_matches_the_shape(self):
        self.assertTrue(pm.kept_item(SimpleNamespace(text='I like museums')))
        self.assertFalse(pm.kept_item(SimpleNamespace(text='我对花生过敏')))


class DiscussionWithM5Off(Env):
    def run_discussion(self, lio_memory=None):
        packet = dict(answer='可以这样安排。', days=[dict(day_index=1, activities=[dict(place_name='故宫博物院', verb='visit', period='morning')])])
        worker = DiscussionWorker(packet, MemoryRun(list(TEXTS)), lio_memory)
        state = discuss(worker, BINDING, State(BINDING, status='running'), 'zh', (PlanningTurn('北京一日游', date(2026, 11, 28)),), (),
                        day_count=1, destination='北京')
        return worker, state

    def test_off_everything_reaches_the_model_as_before(self):
        worker, _ = self.run_discussion()
        self.assertEqual(memory_texts(worker.messages), list(TEXTS))

    def test_on_the_discussion_gets_clean_memory_without_guidance_or_label(self):
        self.guard()
        os.environ['CJ_LIO_MEMORY_USED'] = 'on'
        worker, state = self.run_discussion()
        self.assertEqual(memory_texts(worker.messages), CLEAN)
        self.assertNotIn(pm.GUIDANCE, worker.prompt)
        self.assertFalse(any(e.startswith('lio_memory_used:') for e in state.effects))

    def test_on_a_withdrawn_account_gets_no_memory(self):
        self.guard(consent=True)
        worker, _ = self.run_discussion(granted(False))
        self.assertEqual(memory_texts(worker.messages), [])
        worker, _ = self.run_discussion(granted(True))
        self.assertEqual(memory_texts(worker.messages), CLEAN)


class Exploration(Env):
    def model_input(self, lio_memory=None):
        planner = ExplorationPlanning.__new__(ExplorationPlanning)
        worker = SimpleNamespace(memory_run=MemoryRun(list(TEXTS)), lio_memory=lio_memory)
        view = SimpleNamespace(profile={}, originals=(SimpleNamespace(text='成都有什么好吃的'),))
        return planner._input(worker, BINDING, view, '成都有什么好吃的', {})

    def test_off_the_memory_message_is_passed_unchanged(self):
        messages = self.model_input()
        self.assertEqual(messages[0], MemoryRun(list(TEXTS)).messages('x')[0])

    def test_on_health_items_and_a_withdrawn_account_are_kept_out(self):
        self.guard()
        self.assertEqual(memory_texts(self.model_input()), CLEAN)
        self.guard(consent=True)
        self.assertEqual(memory_texts(self.model_input(granted(False))), [])
        self.assertEqual(memory_texts(self.model_input(granted(True))), CLEAN)

    def test_the_pipeline_model_call_goes_through_the_same_input(self):
        # The skeleton/wording pipeline (local_lio_pipeline_calls.model_call) calls the planner's real _input: a
        # signature change that misses it fails here, not only in the PG suites.
        from cj_api import local_lio_pipeline_calls as calls
        planner = ExplorationPlanning.__new__(ExplorationPlanning)
        planner.database = None
        worker = SimpleNamespace(memory_run=MemoryRun(list(TEXTS)), lio_memory=None, provider=None,
                                 messages=SimpleNamespace(query=lambda message_id: None))
        view = SimpleNamespace(profile={}, originals=(SimpleNamespace(text='成都有什么好吃的'),), references=())
        self.guard()
        with mock.patch.object(calls, 'ExplorationOrigin'), mock.patch.object(calls, 'ExplorationInput') as packet:
            calls.model_call(planner, worker, BINDING, view, 'profile', 'system', {})
        self.assertEqual(memory_texts(json.loads(packet.call_args.args[1])), CLEAN)


def profile_run(*texts):
    return SimpleNamespace(payload=json.dumps(dict(version='MEMORY-RUN-CONSUME@2', items=[dict(
        subject='self', slot='travel.pace', text=text, kind='preference', extent='long_term',
        source_id=f'manual-v2:id-{index}', source_version=1, version=1, context=None) for index, text in enumerate(texts)])).encode())


class ProfilePrefill(Env):
    def facts(self, run, lio_memory=None):
        worker = SimpleNamespace(memory_run=run, lio_memory=lio_memory)
        return memory_prefill(*ProfileContext.memory_source(worker, BINDING))

    def test_off_the_run_is_used_as_is(self):
        run = profile_run('I prefer a slow travel pace because of my bad knee')
        self.assertEqual(ProfileContext.memory_source(SimpleNamespace(memory_run=run, lio_memory=None), BINDING), (run, None))
        self.assertEqual(len(self.facts(run)), 1)

    def test_on_a_health_item_is_not_prefilled_and_a_clean_one_is(self):
        self.guard()
        self.assertEqual(self.facts(profile_run('I prefer a slow travel pace because of my bad knee')), ())
        self.assertEqual(self.facts(profile_run('I prefer a slow travel pace.'))[0].value, 'relaxed')

    def test_on_a_withdrawn_account_gets_no_prefill(self):
        self.guard(consent=True)
        self.assertEqual(self.facts(profile_run('I prefer a slow travel pace.'), granted(False)), ())
        self.assertEqual(self.facts(profile_run('I prefer a slow travel pace.'), granted(True))[0].value, 'relaxed')

    def test_no_run_stays_no_run(self):
        self.guard(consent=True)
        self.assertEqual(ProfileContext.memory_source(SimpleNamespace(memory_run=None, lio_memory=granted(True)), BINDING), (None, None))


class Intake(Env):
    def intake_messages(self, lio_memory=None):
        current = '帮我规划三天的旅行'
        turns = (PlanningTurn(current, date(2026, 11, 14)),)
        wire = flow(current, city=None, days=3, intent='plan', reply='你想去哪个城市？', questions=('city',), index=0)
        wire.update(version='LIO-planning-intake.8', planning_request_index=0, needs_tools=False)
        wire['field_sources'] = [dict(field='duration_days', source_index=0, quote='三天')]
        captured, events = [], []
        run = MemoryRun(list(TEXTS))

        class Worker:
            message_context = None; provider = object(); lio_city_context = None
            memory_run = run

            def _registered_stream(self, binding, key, registration, argument, **kwargs):
                captured.append(argument)
                yield json.dumps(wire, ensure_ascii=False)

            def _event(self, binding, state, kind, value='', **kwargs):
                events.append((kind, value))
                return SimpleNamespace(sequence=state.sequence + 1)
        worker = Worker()
        worker.lio_memory = lio_memory
        planner = NationalLioPlanning(None, SimpleNamespace(scene_context=lambda *a: None))
        planner.context = lambda *a: (turns, (), None)
        planner.execute(worker, SimpleNamespace(message_id='current', run_id='run', scope='scope'), SimpleNamespace(sequence=0),
                        current, SimpleNamespace(question_day=date(2026, 11, 14), locale='zh'))
        (messages, _, _, source_index), = captured
        context = json.loads(next(value.split(':', 1)[1] for kind, value in events if value.startswith('lio_planning_context.1:')))
        self.assertEqual(source_index, 0)
        self.assertEqual(context['facts']['duration_days']['value'], 3)   # the source index still binds after the memory slot moves
        self.assertTrue(messages[-1]['content'].startswith('Original traveler source_index=0'))
        return messages

    def test_off_the_memory_slot_is_unchanged(self):
        self.assertEqual(memory_texts(self.intake_messages()), list(TEXTS))

    def test_on_health_items_and_a_withdrawn_account_are_kept_out(self):
        self.guard()
        self.assertEqual(memory_texts(self.intake_messages()), CLEAN)
        self.guard(consent=True)
        messages = self.intake_messages(granted(False))
        self.assertEqual(memory_texts(messages), [])
        self.assertEqual(len(messages), 1)
        self.assertEqual(memory_texts(self.intake_messages(granted(True))), CLEAN)


ORIGINAL = SimpleNamespace(message_id='message', sequence=1, text='Plan now.')


class _Database:
    """The one row RichProfileSource._read reads besides the committed context: the question day."""
    @contextmanager
    def connect(self, scope):
        row = SimpleNamespace(fetchone=lambda: (date(2026, 12, 3),))
        yield SimpleNamespace(cursor=lambda: None, execute=lambda *args: row)


class RichSourceRead(Env):
    """#2084 review P1: plan-now and the trip calendar source rebuild the accepted profile from memory and compare it
    with what ProfileContext.accept committed. With the guard on, the rebuild must drop exactly what accept dropped,
    or a withdrawn account or a health item stops every plan with 'actual accepted planning profile differs'."""
    def read(self, text, lio_memory=None):
        run = profile_run(text)
        run.snapshot = SimpleNamespace(epoch=7)
        worker = SimpleNamespace(memory_run=run, lio_memory=lio_memory)
        accepted = merge({}, (), memory_prefill(*ProfileContext.memory_source(worker, BINDING)))
        raw = json.dumps(snapshot(accepted, memory_epoch=7), ensure_ascii=False, separators=(',', ':')).encode()
        source = RichProfileSource(_Database())
        source._effect = lambda binding, prefix: raw
        source.contexts = SimpleNamespace(read=lambda worker, binding: SimpleNamespace(originals=(ORIGINAL,), city_terms=()),
                                          memory_source=ProfileContext.memory_source)
        stored = SimpleNamespace(raw=json.dumps(dict(text='Plan now.')), receipt=SimpleNamespace(input_sha256='sha'))
        with mock.patch('cj_api.local_lio_rich_source.exploration_original_protocol'), \
                mock.patch('cj_api.local_lio_rich_source.plan_now_request', return_value=object()), \
                mock.patch('cj_api.local_lio_rich_source.default_proposals', return_value=()):
            _, rebuilt, context = source._read(worker, BINDING, stored)
        self.assertEqual(context, raw)
        return {key: fact.value for key, fact in rebuilt.items()}

    def test_off_the_rebuild_keeps_every_item(self):
        self.assertEqual(list(self.read('I prefer a slow travel pace because of my bad knee')), ['pace'])

    def test_on_a_health_item_is_dropped_on_both_sides(self):
        self.guard()
        self.assertEqual(self.read('I prefer a slow travel pace because of my bad knee'), {})
        self.assertEqual(self.read('I prefer a slow travel pace.'), {'pace': 'relaxed'})

    def test_on_a_withdrawn_account_rebuilds_without_memory(self):
        self.guard(consent=True)
        self.assertEqual(self.read('I prefer a slow travel pace.', granted(False)), {})
        self.assertEqual(self.read('I prefer a slow travel pace.', granted(True)), {'pace': 'relaxed'})

    def test_a_mismatch_is_still_refused(self):
        # The comparison itself is unchanged: an accepted profile the rebuild cannot reproduce is refused.
        self.guard()
        run = profile_run('I prefer a slow travel pace.')
        run.snapshot = SimpleNamespace(epoch=7)
        worker = SimpleNamespace(memory_run=run, lio_memory=None)
        raw = json.dumps(snapshot({}, memory_epoch=7), ensure_ascii=False, separators=(',', ':')).encode()
        source = RichProfileSource(_Database())
        source._effect = lambda binding, prefix: raw
        source.contexts = SimpleNamespace(read=lambda worker, binding: SimpleNamespace(originals=(ORIGINAL,), city_terms=()),
                                          memory_source=ProfileContext.memory_source)
        stored = SimpleNamespace(raw=json.dumps(dict(text='Plan now.')), receipt=SimpleNamespace(input_sha256='sha'))
        with mock.patch('cj_api.local_lio_rich_source.exploration_original_protocol'), \
                mock.patch('cj_api.local_lio_rich_source.plan_now_request', return_value=object()), \
                mock.patch('cj_api.local_lio_rich_source.default_proposals', return_value=()):
            with self.assertRaises(RuntimeDenied):
                source._read(worker, BINDING, stored)


class IntakeRejectionDescriptor(Env):
    """#2361 (review P2 of #2357): the intake.9 rejection capture records the memory the model was actually given, and
    the read-back's own rule (runtime_originals.memory_association) accepts it, with the guard off and on."""
    PAYLOAD = json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=[dict(text=t) for t in TEXTS]),
                         ensure_ascii=False, separators=(',', ':')).encode('utf-8')

    def memory_run(self):
        return SimpleNamespace(payload=self.PAYLOAD, snapshot=SimpleNamespace(epoch=4))

    def messages(self):
        return [dict(role='user', content=PREFIX + self.PAYLOAD.decode('utf-8')), dict(role='user', content='question')]

    def check(self, messages):
        from cj_api.rejected_intake_capture import intake_memory_descriptor
        from cj_api.runtime_originals import memory_association
        descriptor = intake_memory_descriptor(self.memory_run(), messages)
        memory_association(dict(messages=messages), descriptor)
        return descriptor

    def test_off_the_run_payload_is_described_as_before(self):
        import hashlib
        self.assertEqual(self.check(self.messages()),
                         dict(epoch=4, payload_sha256=hashlib.sha256(self.PAYLOAD).hexdigest()))

    def test_on_a_filtered_packet_is_described_and_read_back(self):
        self.guard()
        kept, used = pm.shape(self.messages(), True)
        self.assertTrue(used)
        descriptor = self.check(kept)
        self.assertEqual(descriptor['epoch'], 4)
        # The run's own payload no longer matches what was sent: describing it would fail the read-back.
        from cj_api.runtime_originals import memory_association
        from runtime_adapter.contract import Invalid
        import hashlib
        with self.assertRaisesRegex(Invalid, 'ORIGINAL_MEMORY_INPUT_ASSOCIATION_CHANGED'):
            memory_association(dict(messages=kept), dict(epoch=4, payload_sha256=hashlib.sha256(self.PAYLOAD).hexdigest()))

    def test_on_no_memory_given_is_no_descriptor(self):
        self.guard(consent=True)
        removed, used = pm.shape(self.messages(), False)
        self.assertFalse(used)
        self.assertIsNone(self.check(removed))

    def test_no_run_is_no_descriptor(self):
        from cj_api.rejected_intake_capture import intake_memory_descriptor
        self.guard()
        self.assertIsNone(intake_memory_descriptor(None, self.messages()))


if __name__ == '__main__':
    unittest.main()
