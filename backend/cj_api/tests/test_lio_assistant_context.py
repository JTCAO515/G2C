"""The shared reply reader and its Memory rule (W2-2, #1728; the CJ_LIO_ASSISTANT_CONTEXT switch was retired in #2657)."""
import os
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from cj_api import lio_assistant_context as context
from cj_api.lio_assistant_context import shorten, visible_replies


def ref(mid):
    return dict(conversation_id='c', generation='g', message_id=mid, sequence=int(mid[1:]), input_sha256='0' * 64)


class AssistantContext(unittest.TestCase):
    def test_long_replies_are_cut_with_an_ellipsis(self):
        self.assertEqual(shorten('短'), '短')
        long = '字' * 1000
        cut = shorten(long)
        self.assertEqual(len(cut), context.REPLY_CHARACTERS)
        self.assertTrue(cut.endswith('…'))

    def database(self, *, withdrawn=False, erased=False, paused=False, fail=False, calls=None):
        calls = [] if calls is None else calls
        rows = [('m1', '你好，'), ('m1', '成都'), ('m2', 'OK')]

        class Connection:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def execute(self, sql, params):
                calls.append((sql, params))
                if sql.startswith('SELECT NOT EXISTS'):
                    if fail:
                        from psycopg import errors
                        raise errors.InsufficientPrivilege('denied')
                    return SimpleNamespace(fetchone=lambda: (not (withdrawn or erased or paused),))
                return SimpleNamespace(fetchall=lambda: rows)

        class Database:
            def connect(self, scope):
                calls.append(scope)
                return Connection()
        return Database()

    def test_reader_returns_completed_text_per_message_in_this_conversation(self):
        calls = []
        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=5)
        self.assertEqual(visible_replies(self.database(calls=calls), binding, ['m1', 'm2']), {'m1': '你好，成都', 'm2': 'OK'})
        memory_sql, memory_params = calls[1]
        self.assertIn("status IN ('disabled','withdrawn')", memory_sql)
        self.assertIn('cj_memory_erasure_fence WHERE scope_digest=%(digest)s', memory_sql)
        from hashlib import sha256
        self.assertEqual(memory_params, dict(scope='s', digest=sha256(b's').hexdigest()))
        self.assertIn("operation IN ('pause','withdraw')", memory_sql)
        sql, params = calls[3]
        for clause in ("r.status='completed'", "e.kind='text_delta'", 'm.conversation_id=%(conversation)s', 'm.sequence<%(sequence)s',
                       'm.message_id=ANY(%(ids)s)'):
            self.assertIn(clause, sql)
        self.assertEqual(params, dict(memory_params, conversation='c', generation='g', sequence=5, ids=['m1', 'm2']))
        self.assertEqual(visible_replies(self.database(), binding, []), {})

    def test_no_reply_once_any_memory_was_paused_withdrawn_or_erased_or_unreadable(self):
        # Review of #1827: a reply may repeat a Memory item that was later stopped or erased.
        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=5)
        for state in (dict(withdrawn=True), dict(erased=True), dict(paused=True), dict(fail=True)):
            with self.subTest(**state):
                calls = []
                self.assertIsNone(visible_replies(self.database(calls=calls, **state), binding, ['m1']))
                self.assertFalse(any('text_delta' in call[0] for call in calls if isinstance(call, tuple)))


class NationalAnswerContext(unittest.TestCase):
    def planner(self, texts, refs):
        from cj_api.local_lio_national import NationalLioPlanning
        planner = NationalLioPlanning.__new__(NationalLioPlanning)
        planner.database = object()
        planner.context = lambda binding, current, answer_only=False: ((*texts, current.text), refs, None)
        return planner

    def test_without_dialogue_history_the_context_keeps_user_turns_only(self):
        refs = (ref('m1'),)
        planner = self.planner(('成都三天怎么玩',), refs)
        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=2)
        messages = [dict(role='system', content='MEMORY'), dict(role='user', content='第二天呢')]
        # The retired CJ_LIO_ASSISTANT_CONTEXT is no longer read: 1 adds no reply and never fails the answer.
        for env in ({}, {'CJ_LIO_ASSISTANT_CONTEXT': '1'}, {'CJ_LIO_ASSISTANT_CONTEXT': 'true'}):
            with self.subTest(env=env), patch.dict(os.environ, env):
                if not env:
                    os.environ.pop('CJ_LIO_ASSISTANT_CONTEXT', None)
                off, off_refs = planner.readonly_answer_context(binding, messages)
            self.assertEqual(off, [messages[0], dict(role='user', content='成都三天怎么玩'), messages[1]])
            self.assertEqual(off_refs, refs)

if __name__ == '__main__':
    unittest.main()
