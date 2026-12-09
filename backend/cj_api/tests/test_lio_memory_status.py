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
        # Without the guard the raw list is read; without the consent switch every account is "on".
        self.assertEqual(self.status(['I like museums'], guard=False)[2], 'saved')
        self.assertEqual(self.status([], consent=False)[2], 'empty')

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


class WorkerAnswer(Env):
    def run_worker(self, answer):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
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
        self.assertEqual(display_answer('慢节奏现在已经在你的偏好里。', 'zh'), FOLLOW_THIS_TURN[0])

    def test_on_readbacks_and_trip_saves_are_kept(self):
        os.environ['CJ_LIO_MEMORY_STATUS'] = 'on'
        for text, locale in (
            ("From what I can see, only one preference is recorded: nature, saved as a long-term interest.", 'en'),
            ('Your plan has been saved to your trip.', 'en'),
            ("I'll keep it in mind for this trip.", 'en'),
            ('Nothing about pace is saved in your preferences.', 'en'),
            ('目前已保存的偏好只有自然。', 'zh'),
            ('行程已经保存到你的行程卡。', 'zh'),
        ):
            with self.subTest(text=text):self.assertEqual(display_answer(text, locale), text)


if __name__ == '__main__':unittest.main()
