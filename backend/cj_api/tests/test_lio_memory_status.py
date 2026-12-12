"""#2626: one way of saying what is saved (CJ_LIO_MEMORY_STATUS, off by default; off, nothing changes).

B: the worker's answer is told whether memory is on and whether anything is listed, in its system prompt; the memory
message itself is never changed (cleanup reads its exact envelope). A: an answer sentence saying this turn's preference
was just saved is replaced, because the answer is written before any suggestion exists."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_agent.worker import RunWorker
from cj_api.lio_dialogue_routes import _message
from cj_message import lio_plan_memory as pm
from cj_message.lio_context import FOLLOW_THIS_TURN, display_answer
from cj_run.core import Binding
from test_lio_plan_memory import MemoryRun

BINDING = Binding('scope', 'conversation', 'generation', 'message', 'run', 1)


def granted(value):
    return SimpleNamespace(plan_memory_allowed=lambda scope: value)


class Env(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_CONSENT_REQUIRED'):
            os.environ.pop(name, None)


class Status(Env):
    def status(self, texts, *, allowed=True, guard=True, consent=True):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        if guard:os.environ['CJ_LIO_MEMORY_GUARD'] = 'on'
        if consent:os.environ['CJ_LIO_MEMORY_CONSENT_REQUIRED'] = '1'
        worker = SimpleNamespace(lio_memory=granted(allowed))
        return pm.answer_guarded(worker, BINDING, MemoryRun(list(texts)).messages('q'))

    def test_the_switch_is_off_by_default_and_strict(self):
        self.assertFalse(pm.status_enabled())
        for bad in ('', '1', 'ON', 'true'):
            os.environ['CJ_LIO_MEMORY_STATUS'] = bad
            with self.assertRaises(ValueError):pm.status_enabled()

    def test_off_is_exactly_guarded_and_gives_no_status(self):
        messages = MemoryRun(['我喜欢慢节奏的旅行']).messages('q')
        worker = SimpleNamespace(lio_memory=SimpleNamespace(plan_memory_allowed=lambda scope: 1 / 0))
        out, given, status = pm.answer_guarded(worker, BINDING, messages)
        self.assertIs(out, messages)
        self.assertIsNone(given)
        self.assertIsNone(status)
        os.environ['CJ_LIO_MEMORY_GUARD'] = 'on'
        self.assertEqual(pm.answer_guarded(SimpleNamespace(lio_memory=granted(True)), BINDING, messages)[:2],
                         pm.guarded(SimpleNamespace(lio_memory=granted(True)), BINDING, messages))
        self.assertEqual(pm.status_prompt(None), '')

    def test_saved_empty_and_not_granted(self):
        self.assertEqual(self.status(['I like museums'])[2], 'saved')
        self.assertEqual(self.status([])[2], 'empty')
        self.assertEqual(self.status(['I like museums'], allowed=False)[2], 'not_granted')
        # A health or religion item is not given to the model, so it is not listed: "nothing saved" (#2626 C3, for now).
        self.assertEqual(self.status(['我对花生过敏'])[2], 'empty')
        # Without the consent switch every account is "on".
        self.assertEqual(self.status([], consent=False)[2], 'empty')

    def test_no_guard_or_an_unreadable_consent_gives_no_status(self):
        # Opus review: without the guard a health item would be listed as saved (against C3); an unreadable consent
        # record is no memory, but not "memory is not turned on".
        out, given, status = self.status(['我对花生过敏'], guard=False)
        self.assertIsNone(status)
        for unreadable in (None, 'yes'):
            out, given, status = self.status(['I like museums'], allowed=unreadable)
            self.assertIsNone(status)
            self.assertEqual(out, [dict(role='user', content='q')])
        def broken(scope):raise RuntimeError('db')
        out, _, status = pm.answer_guarded(SimpleNamespace(lio_memory=SimpleNamespace(plan_memory_allowed=broken)),
                                           BINDING, MemoryRun(['I like museums']).messages('q'))
        self.assertIsNone(status)
        self.assertEqual(out, [dict(role='user', content='q')])

    def test_the_state_reader_is_preferred_and_read_once(self):
        os.environ.update(CJ_LIO_MEMORY_STATUS='on', CJ_LIO_MEMORY_GUARD='on', CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
        calls = []
        lio_memory = SimpleNamespace(plan_memory_state=lambda scope: calls.append(scope) or None,
                                     plan_memory_allowed=lambda scope: 1 / 0)
        self.assertIsNone(pm.answer_guarded(SimpleNamespace(lio_memory=lio_memory), BINDING,
                                            MemoryRun(['I like museums']).messages('q'))[2])
        self.assertEqual(calls, ['scope'])

    def test_counts_only_are_logged(self):
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            self.status(['我喜欢慢节奏的旅行', '我对花生过敏', 'I like museums'])
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_MEMORY_STATUS run_id=run status=saved items=2 filtered=1'])
        with self.assertLogs('cj_usage.audit', 'INFO') as logs:
            self.status(['I like museums'], allowed=False)
        self.assertEqual(logs.output, ['INFO:cj_usage.audit:LIO_MEMORY_STATUS run_id=run status=not_granted items=0 filtered=1'])

    def test_the_memory_message_is_never_changed(self):
        messages = MemoryRun(['I like museums']).messages('q')
        out, _, status = self.status(['I like museums'])
        self.assertEqual(status, 'saved')
        self.assertEqual(out, messages)
        self.assertNotIn('status', json.loads(out[0]['content'][len(pm.MEMORY_PREFIX):]))

    def test_an_unreadable_memory_message_gives_no_status(self):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        messages = [dict(role='user', content=pm.MEMORY_PREFIX + '{not json'), dict(role='user', content='q')]
        self.assertIsNone(pm.answer_guarded(SimpleNamespace(), BINDING, messages)[2])

    def test_prompts(self):
        for status in ('saved', 'empty', 'not_granted'):
            text = pm.status_prompt(status)
            self.assertTrue(text.startswith(' Memory status:'))
            self.assertIn('never say it is saved', text)
        self.assertIn('目前没有保存的偏好', pm.status_prompt('empty'))
        self.assertIn('记忆未开启', pm.status_prompt('not_granted'))


class Unavailable(Env):
    """#2721: a fence-only RUN, or one whose every item is past the byte budget, gave the model no Memory although some may
    be saved: the status says Memory could not be read this time, never "nothing is saved"."""
    def status(self, texts, *, unavailable, allowed=True):
        os.environ.update(CJ_LIO_MEMORY_STATUS='on', CJ_LIO_MEMORY_GUARD='on', CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
        worker = SimpleNamespace(lio_memory=granted(allowed), memory_run=SimpleNamespace(memory_unavailable=unavailable))
        return pm.answer_guarded(worker, BINDING, MemoryRun(list(texts)).messages('q'))[2]

    def test_no_memory_this_run_is_unavailable_not_empty(self):
        self.assertEqual(self.status([], unavailable=True), 'unavailable')
        self.assertEqual(self.status([], unavailable=False), 'empty')
        self.assertEqual(self.status(['I like museums'], unavailable=True), 'saved')
        self.assertEqual(self.status([], unavailable=True, allowed=False), 'not_granted')
        self.assertIsNone(self.status([], unavailable=True, allowed=None))
        self.assertEqual(self.status([], unavailable='yes'), 'empty')   # only True counts

    def test_unreadable_memory_with_access_is_not_an_empty_list(self):
        os.environ.update(CJ_LIO_MEMORY_STATUS='on', CJ_LIO_MEMORY_GUARD='on', CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
        question = dict(role='user', content='What is saved?')
        for data in ('{not json', '{}', '{"items":{}}', '{"items":[null]}', '{"items":[{"text":42}]}'):
            with self.subTest(data=data):
                messages = [dict(role='user', content=pm.MEMORY_PREFIX + data), question]
                worker = SimpleNamespace(lio_memory=granted(True))
                self.assertEqual(pm.answer_guarded(worker, BINDING, messages), ([question], False, 'unavailable'))
                worker.lio_memory = granted(False)
                self.assertEqual(pm.answer_guarded(worker, BINDING, messages), ([question], False, 'not_granted'))
                worker.lio_memory = granted(None)
                self.assertEqual(pm.answer_guarded(worker, BINDING, messages), ([question], False, None))

    def test_the_unavailable_prompt_never_says_nothing_is_saved(self):
        text = pm.status_prompt('unavailable')
        self.assertTrue(text.startswith(' Memory status: on, but'))
        self.assertIn('暂时无法查看已保存的偏好', text)
        self.assertIn('never say that nothing is saved', text)
        self.assertNotIn('目前没有保存的偏好', text)
        self.assertIn('never say it is saved', text)

    def test_the_answer_filters_keep_the_cannot_check_sentence(self):
        # #2626 A and #1976 rewrite or drop save claims; this readback must reach the traveler as written.
        for text, locale in (('暂时无法查看已保存的偏好，这次先按你刚说的来安排。', 'zh'),
                             ("I can't check your saved preferences right now, so I'll go with what you said in this "
                              "chat.", 'en')):
            with mock.patch.dict(os.environ, {'CJ_LIO_MEMORY_STATUS': 'on'}):
                self.assertEqual(display_answer(text, locale), text)


class WorkerAnswer(Env):
    def run_worker(self, answer):
        os.environ.update(CJ_LIO_MEMORY_STATUS='on', CJ_LIO_MEMORY_GUARD='on')
        worker = SimpleNamespace(memory_run=MemoryRun(['I like museums']), lio_memory=granted(True),
                                 memory_given=None, lio_memory_status=None)
        messages = RunWorker._memory_messages(worker, BINDING, 'q', answer=answer)
        return worker, messages

    def test_only_the_answer_sets_a_status(self):
        worker, messages = self.run_worker(True)
        self.assertEqual(worker.lio_memory_status, 'saved')
        self.assertEqual(messages, MemoryRun(['I like museums']).messages('q'))
        worker, _ = self.run_worker(False)
        self.assertIsNone(worker.lio_memory_status)


class JustSaved(Env):
    T11 = ('Noted — "likes nature" is now on your saved preferences, so I\'ll lean toward parks.\n\n'
           "Your pace preference isn't among what's saved, though.")

    def test_off_nothing_changes(self):
        self.assertEqual(display_answer(self.T11, 'en'), self.T11)

    def test_on_a_just_saved_sentence_is_replaced_once(self):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        self.assertEqual(display_answer(self.T11, 'en'),
                         FOLLOW_THIS_TURN[1] + "\n\nYour pace preference isn't among what's saved, though.")
        self.assertEqual(display_answer("I've added that to your preferences. I’ve saved it to your memory too. Here is the plan.", 'en'),
                         FOLLOW_THIS_TURN[1] + ' Here is the plan.')
        self.assertEqual(display_answer('好的，已经帮你保存到偏好里了。我们按慢节奏来安排。', 'zh'),
                         FOLLOW_THIS_TURN[0] + '我们按慢节奏来安排。')
        self.assertEqual(display_answer('我已经把慢节奏加到你的偏好里。', 'zh'), FOLLOW_THIS_TURN[0])
        self.assertEqual(display_answer("I've saved it as a preference.", 'en'), FOLLOW_THIS_TURN[1])
        self.assertEqual(display_answer("Got it, I've saved that as a preference.", 'en'), FOLLOW_THIS_TURN[1])
        for text in ('好的，我已经帮你保存到偏好里。', '我已为你记到偏好里了。', '我刚把慢节奏存进你的偏好。', '帮你加到偏好了。'):
            with self.subTest(text=text):self.assertEqual(display_answer(text, 'zh'), FOLLOW_THIS_TURN[0])

    def test_timeline_keeps_a_readback_but_replaces_a_new_claim_with_a_candidate_present(self):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        for locale, question, saved, claim, neutral in (
            ('en', 'I enjoy museums.', 'Your only saved preference is luxury hotels. ',
             '"likes museums" is now on your saved preferences.', FOLLOW_THIS_TURN[1]),
            ('zh', '我喜欢博物馆。', '目前已保存的偏好只有豪华酒店。', '我已经把博物馆加到你的偏好里。', FOLLOW_THIS_TURN[0]),
        ):
            with self.subTest(locale=locale):
                item = SimpleNamespace(message_id='m1', text=question, locale=locale)
                state = SimpleNamespace(status='completed', text=saved + claim, effects=(), draft_outcome=None)
                candidate = dict(tags=[dict(text=question)])
                row = _message(item, state, memory=candidate)
                self.assertEqual(row['answer'], saved + neutral)
                self.assertEqual(row['memory'], candidate)

    def test_on_readbacks_and_trip_saves_are_kept(self):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        for text, locale in (
            ("From what I can see, only one preference is recorded: nature, saved as a long-term interest.", 'en'),
            ('Your plan has been saved to your trip.', 'en'),
            ("I'll keep it in mind for this trip.", 'en'),
            ('Nothing about pace is saved in your preferences.', 'en'),
            ('目前已保存的偏好只有自然。', 'zh'),
            ('行程已经保存到你的行程卡。', 'zh'),
            # The answers B asks for (Opus review P1): readbacks, empty, not turned on, and negations.
            ('No preferences have been saved yet.', 'en'),
            ('Memory is not turned on, so nothing has been saved to your preferences.', 'en'),
            ('Yes, your vegetarian preference has been saved.', 'en'),
            ("I haven't saved it to your preferences.", 'en'),
            ('是的，你的素食偏好已经保存了。', 'zh'),
            ('素食偏好已保存。', 'zh'),
            ('“喜欢自然”已经记录在你的偏好中。', 'zh'),
            ('我没有帮你保存到偏好。', 'zh'),
            # A plan saying which saved preference shaped it, and ordinary "now in/on" sentences (P2).
            ("I've added two parks to day 1 since your preferences include nature.", 'en'),
            ('根据你喜欢自然的偏好，我已经加入了两个公园。', 'zh'),
            ('你现在在成都，按你喜欢辣的偏好，推荐这三家：', 'zh'),
            ('Lychees are now in season, which fits your preference for fruit.', 'en'),
            ('These are now on your list, matching your preferences.', 'en'),
            # Second Opus pass: a plan "added for you … your preference" and past or readback sentences.
            ('给你加了一个公园，正合你的偏好。', 'zh'),
            ('为你加了一站，符合你的偏好。', 'zh'),
            ('我为你存了一份行程，偏好也考虑了。', 'zh'),
            ('第2天：帮你加了茶馆，照顾到你的偏好。\n第3天：故宫。', 'zh'),
            ('我存到你的偏好里的只有自然这一条。', 'zh'),
            ('我帮你记一下：偏好里目前只有自然。', 'zh'),
            ('Earlier I saved it to your preferences when you tapped Remember.', 'en'),
            # Third Opus pass: plan sentences that name the saved preference behind a stop.
            ("I've added a tea house, as your preferences favor tea.", 'en'),
            ("I've added a slow first day as your profile shows you like a relaxed pace.", 'en'),
            ("I've added a café as your profile suggests.", 'en'),
            ("I've added a quiet morning on Day 1, according to your preferences.", 'en'),
            ("I've added more museums, thanks to your preferences.", 'en'),
            ("I've added two parks, true to your preferences.", 'en'),
            ('我已经把它加到行程，偏好也满足了。', 'zh'),
            ('我把故宫加在第一天，偏好里你说过喜欢历史。', 'zh'),
            ('给你存到行程里，偏好不变。', 'zh'),
            ('我已经加到你的行程中，偏好照旧。', 'zh'),
        ):
            with self.subTest(text=text):self.assertEqual(display_answer(text, locale), text)


if __name__ == '__main__':unittest.main()
