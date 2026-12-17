"""#3325 (CJ_LIO_SAVE_WORDING): the worker's answer prompt says the trip card does not save a remembered preference."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_message import lio_prompt
from cj_message.lio_prompt import TRIP_ONLY_SAVING, save_wording
from deploy.hk import configuration

SWITCH = 'CJ_LIO_SAVE_WORDING'


class Switch(unittest.TestCase):
    def test_off_unless_exactly_one(self):
        with patch.dict(os.environ, {}):
            os.environ.pop(SWITCH, None)
            self.assertEqual(save_wording(), '')
        for value, expected in (('0', ''), ('1', TRIP_ONLY_SAVING)):
            with patch.dict(os.environ, {SWITCH: value}):
                self.assertEqual(save_wording(), expected)
        for value in ('on', 'true', ' 1', ''):
            with self.subTest(value=value), patch.dict(os.environ, {SWITCH: value}), \
                    self.assertLogs('cj_usage.audit', level='WARNING') as audit:
                self.assertEqual(save_wording(), '')
            self.assertEqual(audit.output, ['WARNING:cj_usage.audit:LIO_SWITCH_INVALID name=' + SWITCH])

    def test_registered_for_env_files_and_not_a_common_env_name(self):
        self.assertIn(SWITCH, configuration.LIO_SWITCHES)
        self.assertNotIn(SWITCH, configuration.COMMON_ENV_NAMES)
        self.assertNotIn(SWITCH, configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER)


class AnswerPath(unittest.TestCase):
    def system_for(self, env, *, worker_answer=True):
        from test_m4_real_services import KEY, Boundaries, sse
        from cj_api.local_app import ISSUER, scope_for
        from cj_api.real_services import RealServices, RealTools
        fixture = Boundaries('test_native_tool_and_original_receipt')
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        provider = fixture.provider(sse())
        subject = 'm4-synthetic-one'
        subjects = frozenset({subject})
        tools = RealTools(RealServices(provider, KEY, subjects, demo_subjects=subjects, national_subjects=subjects))
        binding = SimpleNamespace(scope=scope_for(ISSUER, subject), run_id='save-wording-original')
        systems = []

        class Worker:
            lio_planning = None
            def _model_history(self, *args): pass
            def _registered_stream(self, original, key, registration, argument, **kwargs):
                systems.append(argument.system)
                yield json.dumps(dict(version='MODEL-tool-turn.1', kind='answer', answer=dict(zh='好。', en='OK.'), calls=[]))
        worker = Worker()
        worker.provider = provider
        with patch.dict(os.environ, env):
            if SWITCH not in env:
                os.environ.pop(SWITCH, None)
            list(tools.answer(worker, binding, [dict(role='user', content='Please remember that I like museums.')],
                              lio_locale='en', **(dict(lio_layout=True) if worker_answer else {})))
        return systems[0]

    def test_off_is_byte_for_byte_and_on_adds_the_one_sentence_to_every_prompt_version(self):
        for name, env in (('persona', {'CJ_LIO_PROMPT_TEMPLATE': '0'}),
                          ('template', {'CJ_LIO_PROMPT_TEMPLATE': '1', 'CJ_LIO_PROMPT_V2': '0'}),
                          ('lab', {'CJ_LIO_PROMPT_TEMPLATE': '1', 'CJ_LIO_PROMPT_V2': '1'})):
            with self.subTest(prompt=name):
                unset = self.system_for(env)
                self.assertEqual(self.system_for({**env, SWITCH: '0'}), unset)
                self.assertNotIn(TRIP_ONLY_SAVING, unset)
                on = self.system_for({**env, SWITCH: '1'})
                self.assertEqual(on.count(TRIP_ONLY_SAVING), 1)
                self.assertEqual(on.replace(TRIP_ONLY_SAVING, ''), unset)

    def test_a_caller_that_is_not_the_worker_answer_never_gets_it(self):
        env = {'CJ_LIO_PROMPT_TEMPLATE': '1'}
        self.assertNotIn(TRIP_ONLY_SAVING, self.system_for({**env, SWITCH: '1'}, worker_answer=False))


if __name__ == '__main__':
    unittest.main()
