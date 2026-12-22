"""P0-A (five-traveler drill 12-08): CJ_LIO_DIALOGUE_HISTORY gives the answer the real back-and-forth; off changes nothing."""
import json
import logging
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cj_api import lio_dialogue_history as history
from cj_api.lio_dialogue_history import (NO_ANSWER, NOT_SHOWN, REPLY_CHARACTERS, alternate, answer_context, cut,
                                         dialogue_history_enabled, read_answers)
from cj_message import lio_prompt
from cj_message.lio_prompt import render

SUBJECT = 'p0a-synthetic-one'


def scope(subject=SUBJECT):
    from cj_api.local_app import ISSUER, scope_for
    return scope_for(ISSUER, subject)


def on(subjects=None):
    return {history.SWITCH: '1', history.SUBJECTS: json.dumps([SUBJECT] if subjects is None else subjects)}


def ref(mid):
    return dict(conversation_id='c', generation='g', message_id=mid, sequence=int(mid[1:]), input_sha256='0' * 64)


def clean_env(**values):
    env = {k: v for k, v in os.environ.items() if not k.startswith('CJ_LIO_DIALOGUE_HISTORY')}
    env.update(values)
    return patch.dict(os.environ, env, clear=True)


class Switch(unittest.TestCase):
    def test_off_unless_one_and_the_account_is_listed_or_all(self):
        binding = SimpleNamespace(scope=scope())
        with clean_env():
            self.assertFalse(dialogue_history_enabled(binding))
        with clean_env(**on()):
            self.assertTrue(dialogue_history_enabled(binding))
            self.assertFalse(dialogue_history_enabled(SimpleNamespace(scope=scope('someone-else'))))
            self.assertFalse(dialogue_history_enabled(SimpleNamespace(scope=None)))
        with clean_env(**{history.SWITCH: '1', history.SUBJECTS: 'all'}):
            self.assertTrue(dialogue_history_enabled(SimpleNamespace(scope=scope('anyone'))))
        with clean_env(**{history.SWITCH: '0', history.SUBJECTS: 'all'}):
            self.assertFalse(dialogue_history_enabled(binding))
        for subjects in (None, '', '  ', '[', '{}', '["a","a"]', '[1]', '[""]', 'ALL', '"all"'):
            with self.subTest(subjects=subjects), clean_env(**({history.SWITCH: '1'} if subjects is None else
                                                               {history.SWITCH: '1', history.SUBJECTS: subjects})):
                self.assertFalse(dialogue_history_enabled(binding))

    def test_a_bad_switch_value_is_off_with_a_warning_never_a_failure(self):
        for value in ('true', 'on', ' 1', '2'):
            with self.subTest(value=value), clean_env(**{history.SWITCH: value, history.SUBJECTS: 'all'}), \
                    self.assertLogs('cj_usage.audit', level='WARNING') as logs:
                self.assertFalse(dialogue_history_enabled(SimpleNamespace(scope=scope())))
            self.assertIn('LIO_DIALOGUE_HISTORY_INVALID', logs.output[0])

    def test_off_never_reads_the_scope(self):
        with clean_env():
            self.assertFalse(dialogue_history_enabled(SimpleNamespace()))   # no scope attribute at all


class Alternation(unittest.TestCase):
    texts = ('成都三天怎么玩', '第二天呢', '有什么吃的', '第二个推荐在哪')
    refs = tuple(ref(f'm{n}') for n in range(1, 4))

    def test_every_earlier_original_is_followed_by_its_reply_or_a_placeholder_in_order(self):
        replies = {'m1': '第一天看熊猫……', 'm3': '推荐钟水饺、龙抄手'}   # m2 failed or gave no text
        messages = alternate([dict(role='system', content='MEMORY')], self.texts, self.refs, replies, set(), 'zh')
        self.assertEqual(messages, [
            dict(role='system', content='MEMORY'),
            dict(role='user', content='成都三天怎么玩'), dict(role='assistant', content='第一天看熊猫……'),
            dict(role='user', content='第二天呢'), dict(role='assistant', content='（这一轮没有给出回答）'),
            dict(role='user', content='有什么吃的'), dict(role='assistant', content='推荐钟水饺、龙抄手'),
            dict(role='user', content='第二个推荐在哪')])
        self.assertEqual(history.roles(messages, len(messages) - 1), 'suauauaU')

    def test_placeholders_follow_the_interface_language(self):
        messages = alternate([], ('Where first?', 'And then?'), (ref('m1'),), {}, set(), 'en')
        self.assertEqual(messages[1], dict(role='assistant', content='(No answer was given for this message.)'))
        for locale in (None, 'fr'):
            self.assertEqual(alternate([], ('a', 'b'), (ref('m1'),), {}, set(), locale)[1]['content'], NO_ANSWER['en'])

    def test_long_replies_are_cut_and_marked(self):
        self.assertEqual(cut('  短  '), '短')
        exact = '字' * REPLY_CHARACTERS
        self.assertEqual(cut(exact), exact)
        long = cut('字' * (REPLY_CHARACTERS + 1))
        self.assertEqual(long, '字' * REPLY_CHARACTERS + '（已截断）')
        self.assertEqual(cut('w' * 2000, 'en'), 'w' * REPLY_CHARACTERS + ' (truncated)')
        messages = alternate([], ('a', 'b'), (ref('m1'),), {'m1': 'x' * 5000}, set(), 'zh')
        self.assertEqual(messages[1]['content'], 'x' * REPLY_CHARACTERS + '（已截断）')

    def test_when_memory_was_ever_stopped_no_reply_text_is_used(self):
        messages = alternate([], self.texts, self.refs, None, {'m1', 'm3'}, 'zh')
        self.assertEqual([m['content'] for m in messages if m['role'] == 'assistant'],
                         [NOT_SHOWN['zh'], NO_ANSWER['zh'], NOT_SHOWN['zh']])
        self.assertEqual(alternate([], ('a', 'b'), (ref('m1'),), None, {'m1'}, 'en')[1]['content'], NOT_SHOWN['en'])

    def test_misaligned_references_are_refused(self):
        with self.assertRaises(ValueError):
            alternate([], ('a', 'b'), (), {}, set(), 'zh')
        with self.assertRaises(ValueError):
            alternate([], (), (), {}, set(), 'zh')

    def test_7lang_placeholders_and_truncation_are_gated_by_i18n_switch(self):
        from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
        from cj_api.lio_harness import history as harness_history

        env_off = {SWITCH_7LANG: 'off', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
        env_on = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
        long_text = 'w' * (REPLY_CHARACTERS + 5)

        with patch.dict(os.environ, env_off, clear=False):
            for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
                with self.subTest(mode='off', locale=locale):
                    self.assertEqual(cut(long_text, locale), 'w' * REPLY_CHARACTERS + ' (truncated)')
                    msgs = alternate([], ('q1', 'q2', 'q3'), (ref('m1'), ref('m2')), None, {'m1'}, locale)
                    self.assertEqual(msgs[1]['content'], NOT_SHOWN['en'])
                    self.assertEqual(msgs[3]['content'], NO_ANSWER['en'])

        with patch.dict(os.environ, env_on, clear=False):
            for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
                with self.subTest(mode='on', locale=locale):
                    self.assertEqual(
                        cut(long_text, locale),
                        'w' * REPLY_CHARACTERS + harness_history.TRUNCATED_I18N[locale],
                    )
                    msgs = alternate([], ('q1', 'q2', 'q3'), (ref('m1'), ref('m2')), None, {'m1'}, locale)
                    self.assertEqual(msgs[1]['content'], harness_history.NOT_SHOWN_I18N[locale])
                    self.assertEqual(msgs[3]['content'], harness_history.NO_ANSWER_I18N[locale])

            # Subset enabled list falls back safely to 'en', never 'zh'.
            with patch.dict(os.environ, {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: 'zh,en,fr'}, clear=False):
                self.assertEqual(cut(long_text, 'ja'), 'w' * REPLY_CHARACTERS + ' (truncated)')
                msgs = alternate([], ('q1', 'q2', 'q3'), (ref('m1'), ref('m2')), None, {'m1'}, 'ja')
                self.assertEqual(msgs[1]['content'], NOT_SHOWN['en'])
                self.assertEqual(msgs[3]['content'], NO_ANSWER['en'])

    def test_intake_turns_7lang_placeholders_never_expose_reply_text(self):
        from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
        from cj_api.lio_harness import history as harness_history

        class FakeDb:
            def connect(self, _scope):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params):
                assert sql.startswith('SELECT m.message_id FROM ')
                return SimpleNamespace(fetchall=lambda: [('m1',)])

        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=4, run_id='r')
        messages = [dict(role='user', content='u1'), dict(role='user', content='u2'), dict(role='user', content='u3')]
        refs = (ref('m1'), ref('m2'))
        env_on = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}
        with patch.dict(os.environ, env_on, clear=False):
            for locale in ('fr', 'ja', 'ru', 'es', 'ko'):
                with self.subTest(locale=locale):
                    shown = history.intake_turns(FakeDb(), binding, messages, refs, locale)
                    self.assertEqual([m['role'] for m in shown], ['user', 'assistant', 'user', 'assistant', 'user'])
                    self.assertEqual(shown[1]['content'], harness_history.NOT_SHOWN_I18N[locale])
                    self.assertEqual(shown[3]['content'], harness_history.NO_ANSWER_I18N[locale])


class Reader(unittest.TestCase):
    def database(self, *, withdrawn=False, erased=False, paused=False, paused_during_read=False, memory_fails=False,
                 runs_fail=False, calls=None, text_rows=None, verdicts=()):
        calls = [] if calls is None else calls
        text_rows = [('m1', '你好，'), ('m1', '成都'), ('m2', '  ')] if text_rows is None else text_rows

        class Connection:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, sql, params):
                calls.append((sql, params))
                if sql.startswith('SELECT NOT EXISTS'):
                    if memory_fails:
                        from psycopg import errors
                        raise errors.InsufficientPrivilege('denied')
                    return SimpleNamespace(fetchone=lambda: (not (withdrawn or erased or paused),))
                if runs_fail:
                    from psycopg import errors
                    raise errors.InsufficientPrivilege('denied')
                if sql.startswith('SELECT m.message_id,CASE WHEN'):
                    if paused_during_read:
                        return SimpleNamespace(fetchall=lambda: [('m1', None)])
                    return SimpleNamespace(fetchall=lambda: list(text_rows))
                if sql.startswith('WITH verdicts'):
                    return SimpleNamespace(fetchall=lambda: list(verdicts))
                return SimpleNamespace(fetchall=lambda: [('m1',)])

        class Database:
            def connect(self, scope):
                return Connection()
        return Database()

    binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=5, run_id='r')

    def test_completed_text_per_message_in_this_conversation_only(self):
        calls = []
        replies, answered = read_answers(self.database(calls=calls), self.binding, ['m1', 'm2'])
        self.assertEqual((replies, answered), ({'m1': '你好，成都'}, set()))   # blank text counts as no answer
        sql, params = [call for call in calls if call[0].startswith('SELECT m.message_id,CASE WHEN')][0]
        for clause in ("r.status='completed'", "e.kind='text_delta'", 'm.conversation_id=%(conversation)s', 'm.generation=%(generation)s',
                       'm.sequence<%(sequence)s', 'm.message_id=ANY(%(ids)s)', 'ORDER BY m.sequence,e.sequence'):
            self.assertIn(clause, sql)
        from hashlib import sha256
        self.assertEqual(params, dict(scope='s', digest=sha256(b's').hexdigest(), conversation='c', generation='g',
                                      sequence=5, ids=['m1', 'm2']))
        # The stop is checked again inside the same statement that reads the text.
        self.assertIn("NOT EXISTS(SELECT 1 FROM cj_memory_item WHERE scope=%(scope)s AND status IN ('disabled','withdrawn'))", sql)
        self.assertIn('NOT EXISTS(SELECT 1 FROM cj_memory_erasure_fence WHERE scope_digest=%(digest)s)', sql)
        self.assertIn("NOT EXISTS(SELECT 1 FROM cj_memory_management_action WHERE scope=%(scope)s AND operation IN ('pause','withdraw'))", sql)
        self.assertEqual(read_answers(self.database(), self.binding, []), ({}, set()))

    def test_memory_ever_stopped_or_unreadable_reads_no_reply_text(self):
        for state in (dict(withdrawn=True), dict(erased=True), dict(paused=True), dict(memory_fails=True)):
            with self.subTest(**state):
                calls = []
                replies, answered = read_answers(self.database(calls=calls, **state), self.binding, ['m1', 'm2'])
                self.assertIsNone(replies)
                self.assertEqual(answered, {'m1'})
                runs = [call for call in calls if 'cj_message_receipt' in call[0]]
                self.assertEqual(len(runs), 1)
                sql, params = runs[0]
                self.assertTrue(sql.startswith('SELECT m.message_id FROM'))   # ids only, never text
                for clause in ("r.status='completed'", "e.kind='text_delta'", 'm.scope=%s', 'm.conversation_id=%s',
                               'm.generation=%s', 'm.sequence<%s', 'm.message_id=ANY(%s)', 'e.scope=m.scope',
                               'e.run_id=m.run_id', "btrim(e.value,E' \\t\\r\\n')"):
                    self.assertIn(clause, sql)
                self.assertEqual(params, ('s', 'c', 'g', 5, ['m1', 'm2']))

    def test_pause_committed_during_text_read_preserves_answered_placeholder(self):
        self.assertEqual(read_answers(self.database(paused_during_read=True), self.binding, ['m1']), (None, {'m1'}))

    def test_save_proof_on_old_chain_matches_api_display_before_and_after_switch_off(self):
        from hashlib import sha256
        from cj_api.lio_dialogue_routes import _message
        from cj_message import lio_memory_save_proof as proof
        question = '我的博物馆偏好存了吗'
        raw_reply = '好的。博物馆偏好已保存。推荐首都博物馆。'
        body = json.dumps(dict(version='MESSAGE-draft.1', conversation_id='c', message_id='m1', text=question,
                               trip_id=None, creation_intent='none')).encode()
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}):
            effect = proof.unproved_effect(raw_reply, 'saved', ())
        self.assertEqual(effect, 'lio_memory_save_unproved.1:1')
        expected = _message(SimpleNamespace(message_id='m1', text=question, locale='zh'),
                            SimpleNamespace(status='completed', text=raw_reply, effects=(effect,),
                                            draft_outcome=None))['answer']
        self.assertNotIn('博物馆偏好已保存', expected)
        verdict = ('m1', 'c', sha256(body).hexdigest(), body, 'zh', effect)

        # L0: switch off or on without effect leaves read_answers byte-for-byte identical.
        for switch in ('off', 'on'):
            with self.subTest(no_effect=switch), patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                replies, answered = read_answers(self.database(text_rows=[('m1', '  查询核实。  ')]),
                                                 self.binding, ['m1'])
                self.assertEqual((replies, answered), ({'m1': '  查询核实。  '}, set()))

        # L1: switch on with effect, and switch turned off after the effect was recorded.
        for switch in ('on', 'off'):
            with self.subTest(with_effect=switch), patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                db = self.database(text_rows=[('m1', raw_reply)], verdicts=[verdict])
                replies, answered = read_answers(db, self.binding, ['m1'])
                self.assertEqual((replies, answered), ({'m1': expected}, set()))
                messages = answer_context(db, self.binding, [], (question, '接下来去哪？'), (ref('m1'),), '接下来去哪？')
                self.assertEqual(messages[1], dict(role='assistant', content=expected))
                self.assertNotIn('博物馆偏好已保存', messages[1]['content'])

    def setUp(self):
        self.addCleanup(patch.stopall)
        self.original = patch('cj_message.lio_context.selected_lio_original_for',
                              return_value=SimpleNamespace(locale='zh')).start()

    def test_placeholders_follow_the_answer_language_as_the_worker_picks_it(self):
        texts, refs = ('秘密原话一', 'Which one is closer?'), (ref('m9'),)
        messages = answer_context(self.database(), self.binding, [], texts, refs, texts[-1])
        self.assertEqual(messages[1]['content'], NO_ANSWER['en'])   # Chinese interface, English question
        messages = answer_context(self.database(), self.binding, [], ('a', '哪个近？'), refs, '哪个近？')
        self.assertEqual(messages[1]['content'], NO_ANSWER['zh'])
        self.original.return_value = None
        messages = answer_context(self.database(), self.binding, [], ('a', '123'), refs, '123')
        self.assertEqual(messages[1]['content'], NO_ANSWER['en'])

    def test_context_logs_roles_and_size_only_and_a_read_failure_gives_none(self):
        texts, refs = ('秘密原话一', '秘密原话二', '当前问题'), (ref('m1'), ref('m2'))
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            messages = answer_context(self.database(), self.binding, [dict(role='system', content='MEM')], texts, refs, texts[-1])
        self.assertEqual([m['role'] for m in messages], ['system', 'user', 'assistant', 'user', 'assistant', 'user'])
        line = [entry for entry in logs.output if 'LIO_ANSWER_CONTEXT ' in entry][0]
        total = sum(len(m['content']) for m in messages)
        self.assertTrue(line.endswith(f'LIO_ANSWER_CONTEXT run_id=r roles=suauaU chars={total}'))
        self.assertNotIn('秘密', '\n'.join(logs.output))
        self.assertNotIn('成都', '\n'.join(logs.output))
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            self.assertIsNone(answer_context(self.database(runs_fail=True), self.binding, [], texts, refs, texts[-1]))
        self.assertIn('LIO_ANSWER_CONTEXT_SKIPPED run_id=r reason=replies_unavailable', logs.output[-1])
        from psycopg import errors
        self.original.side_effect = errors.InsufficientPrivilege('x')   # the locale read failing also falls back
        with self.assertLogs('cj_usage.audit', level='INFO'):
            self.assertIsNone(answer_context(self.database(), self.binding, [], texts, refs, texts[-1]))


class NationalAnswerContext(unittest.TestCase):
    def planner(self, texts, refs, locale='zh'):
        import cj_api.local_lio_national as national
        planner = national.NationalLioPlanning.__new__(national.NationalLioPlanning)
        planner.database = object()
        planner.context = lambda binding, current, answer_only=False: ((*texts, current.text), refs, None)
        self.addCleanup(patch.stopall)
        patch('cj_message.lio_context.selected_lio_original_for',
              return_value=SimpleNamespace(locale=locale)).start()
        return planner

    texts = ('成都三天怎么玩', '第二天呢')
    refs = (ref('m1'), ref('m2'))
    messages = [dict(role='system', content='MEMORY'), dict(role='user', content='第二个推荐在哪')]

    def binding(self, subject=SUBJECT):
        return SimpleNamespace(scope=scope(subject), conversation_id='c', generation='g', message_sequence=3, run_id='r')

    def test_off_and_unlisted_accounts_keep_the_old_context_byte_for_byte(self):
        planner = self.planner(self.texts, self.refs)
        with clean_env():
            before = planner.readonly_answer_context(self.binding(), list(self.messages))
        self.assertEqual(before[0], [self.messages[0], dict(role='user', content='成都三天怎么玩'),
                                     dict(role='user', content='第二天呢'), self.messages[1]])
        for env in ({history.SWITCH: '0', history.SUBJECTS: 'all'}, on(['someone-else']), {history.SWITCH: 'yes'}):
            with self.subTest(env=env), clean_env(**env), \
                    patch('cj_api.lio_dialogue_history.read_answers') as reader:
                after = planner.readonly_answer_context(self.binding(), list(self.messages))
            reader.assert_not_called()
            self.assertEqual(json.dumps(after, ensure_ascii=False), json.dumps(before, ensure_ascii=False))

    def test_on_alternates_with_the_same_originals_and_refs(self):
        planner = self.planner(self.texts, self.refs)
        with clean_env():
            _, off_refs = planner.readonly_answer_context(self.binding(), list(self.messages))
        with clean_env(**on()), patch('cj_api.lio_dialogue_history.read_answers',
                                      return_value=({'m1': '第一天看熊猫'}, set())) as reader:
            messages, refs = planner.readonly_answer_context(self.binding(), list(self.messages))
        reader.assert_called_once()
        self.assertEqual(reader.call_args.args[2], ['m1', 'm2'])
        self.assertEqual(refs, off_refs)
        self.assertEqual(messages, [self.messages[0],
                                    dict(role='user', content='成都三天怎么玩'), dict(role='assistant', content='第一天看熊猫'),
                                    dict(role='user', content='第二天呢'), dict(role='assistant', content='（这一轮没有给出回答）'),
                                    self.messages[1]])

    def test_a_read_failure_keeps_the_switch_off_context(self):
        from psycopg import errors
        planner = self.planner(self.texts, self.refs, locale='en')
        with clean_env():
            before, _ = planner.readonly_answer_context(self.binding(), list(self.messages))
        with clean_env(**on()), \
                patch('cj_api.lio_dialogue_history.read_answers', side_effect=errors.InsufficientPrivilege('x')):
            after, _ = planner.readonly_answer_context(self.binding(), list(self.messages))
        self.assertEqual(after, before)

    def test_a_standalone_question_still_keeps_no_earlier_words(self):
        planner = self.planner(self.texts, self.refs)
        messages = [dict(role='user', content='你好')]
        with clean_env(**on()), patch('cj_api.local_lio_national.standalone_question', return_value=True), \
                patch('cj_api.lio_dialogue_history.read_answers') as reader:
            self.assertEqual(planner.readonly_answer_context(self.binding(), messages), (messages, ()))
        reader.assert_not_called()


class IntakeReply(unittest.TestCase):
    """The intake model's `reply` is no longer the answer body when the switch is on (P0-A point 3)."""
    def run_case(self, intent, enabled):
        from test_lio_national_execution import NationalExecution
        fixture = NationalExecution('run_intake')
        if intent == 'discuss':   # the discussion reply before any city lookup
            value = fixture.envelope('我们先随便聊聊', intent=intent, start=None, party=None)
            value['city'] = None
        else:   # a plan request without planning authority: the non-planning side reply (old line 586)
            value = fixture.envelope('上海2026-11-20，两个人', intent=intent)
        import cj_api.local_lio_national as national
        workers, execute = [], national.NationalLioPlanning.execute
        def spy(planner, worker, *args):
            workers.append(worker)
            return execute(planner, worker, *args)
        with patch('cj_api.local_lio_national.dialogue_history_enabled', return_value=enabled) as switch, \
                patch.object(national.NationalLioPlanning, 'execute', spy):
            _, events, lookups, result = fixture.run_intake(value, previous=dict(authority='none', status='discussion'))
        self.flag = getattr(workers[0], 'lio_no_memory_extract', None)
        return events, result, switch

    def test_discussion_and_other_side_replies_go_to_the_answer_model(self):
        for intent in ('discuss', 'plan'):
            with self.subTest(intent=intent):
                events, result, switch = self.run_case(intent, False)
                self.assertIn(('text_delta', '可以先比较旅行安排。'), events)
                self.assertEqual(events[-1][0], 'completed')
                self.assertIsNone(self.flag)
                events, result, switch = self.run_case(intent, True)
                self.assertIsNone(result)
                self.assertTrue(switch.called)
                self.assertEqual(self.flag, 'national-run')   # no Memory extraction, as the side reply never had
                self.assertFalse([e for e in events if e[0] in ('text_delta', 'completed')])
                context = [v for k, v in events if v.startswith('lio_planning_context.1:')]
                self.assertEqual(len(context), 1)
                self.assertEqual(json.loads(context[0].split(':', 1)[1])['authority'], 'none')


class WorkerExtraction(unittest.TestCase):
    """The worker skips Memory extraction only for the run national marked; any other run is as before."""
    def run_worker(self, mark):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'agent' / 'tests'))
        from test_worker_memory_guard import Memory, Recording, Run
        from test_worker_cancel import Drafts
        from test_worker_followups import Messages, TICKETS
        from cj_agent.worker import RunWorker
        from cj_message.lio_context import LioOriginal
        from cj_run.core import Service
        from cj_run.fixture import MemoryRepository
        calls = []

        class Extracting:
            def extract(self, worker, binding):
                calls.append(binding.run_id)
                return None

        class Planning:
            def execute(self, worker, binding, state, text, original):
                if mark:
                    worker.lio_no_memory_extract = binding.run_id
                return None
            def readonly_answer_context(self, binding, messages):
                return messages, ()
            def scene_context(self, binding, now):
                return ''

        worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=Service(MemoryRepository(), lambda _: True),
                           provider=None, tools=Recording(), drafts=Drafts(), memory=Memory(Run()), lio_memory=Extracting(),
                           lio_planning=Planning(), lio_original=lambda binding: LioOriginal('zh', None))
        self.assertIsNone(worker.lio_no_memory_extract)
        outcome, = worker.process()
        self.assertEqual(outcome.status, 'completed')
        return calls

    def test_marked_run_is_answered_without_extraction_and_unmarked_runs_extract_once(self):
        self.assertEqual(len(self.run_worker(False)), 1)
        self.assertEqual(self.run_worker(True), [])


class Prompt(unittest.TestCase):
    def test_off_adds_nothing_on_both_paths(self):
        for v2 in ('0', '1'):
            for locale in ('zh', 'en'):
                for layout in ('flat', 'one-screen'):
                    with self.subTest(v2=v2, locale=locale, layout=layout), \
                            patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': v2}):
                        plain = render(locale, layout=layout, detailed=True, tools=True, sources=True)
                        self.assertEqual(render(locale, layout=layout, detailed=True, tools=True, sources=True,
                                                dialogue=False), plain)
                        self.assertNotIn(lio_prompt.DIALOGUE, plain)
                        self.assertNotIn(lio_prompt.ALLERGY, plain)

    def test_on_puts_both_sections_right_after_the_role_and_keeps_every_other_sentence(self):
        for v2, first in (('0', lio_prompt.ROLE), ('1', lio_prompt.V2_PARAGRAPHS[0])):
            for locale in ('zh', 'en'):
                with self.subTest(v2=v2, locale=locale), patch.dict(os.environ, {'CJ_LIO_PROMPT_V2': v2}):
                    plain = render(locale, detailed=True, tools=True)
                    added = render(locale, detailed=True, tools=True, dialogue=True)
                    self.assertTrue(added.startswith(first + ' ' + lio_prompt.DIALOGUE + ' ' + lio_prompt.ALLERGY + ' '))
                    self.assertEqual(added.replace(' ' + lio_prompt.DIALOGUE + ' ' + lio_prompt.ALLERGY, '', 1), plain)
        self.assertIn('The last user message is the current request.', lio_prompt.DIALOGUE)
        self.assertIn('never suggest tasting, testing or trying a small amount', lio_prompt.ALLERGY)

    def test_the_real_answer_adds_them_only_for_an_enabled_account(self):
        from test_lio_prompt_template import RealAnswerPath
        fixture = RealAnswerPath('system_for')
        fixture.addCleanup = self.addCleanup
        subject = 'm4-synthetic-one'
        for env, expected in (({}, False), (on([subject]), True), (on(['someone-else']), False),
                              ({history.SWITCH: '0', history.SUBJECTS: 'all'}, False)):
            with self.subTest(env=env), clean_env(**env):
                system = fixture.system_for('外国游客在中国怎么用支付宝？', 'zh', switch='1')
            self.assertEqual(lio_prompt.DIALOGUE in system, expected)
            self.assertEqual(lio_prompt.ALLERGY in system, expected)


if __name__ == '__main__':
    unittest.main()
