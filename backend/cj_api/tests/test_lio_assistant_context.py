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

    def database(self, *, withdrawn=False, erased=False, paused=False, fail=False, calls=None,
                 rows=None, verdicts=()):
        calls = [] if calls is None else calls
        rows = [('m1', '你好，'), ('m1', '成都'), ('m2', 'OK')] if rows is None else rows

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
                if sql.startswith('WITH verdicts'):
                    return SimpleNamespace(fetchall=lambda: list(verdicts))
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

    def test_save_proof_matches_display_and_keeps_effectless_replies_unchanged(self):
        import json
        from hashlib import sha256
        from cj_api.lio_dialogue_routes import _message
        from cj_message import lio_memory_save_proof as proof
        binding = SimpleNamespace(scope='s', conversation_id='c', generation='g', message_sequence=5)

        def receipt_row(mid, text, locale, effect):
            body = json.dumps(dict(version='MESSAGE-draft.1', conversation_id='c', message_id=mid, text=text,
                                   trip_id=None, creation_intent='none')).encode()
            return (mid, 'c', sha256(body).hexdigest(), body, locale, effect)

        def display(mid, question, locale, reply, effect):
            item = SimpleNamespace(message_id=mid, text=question, locale=locale)
            state = SimpleNamespace(status='completed', text=reply, effects=(effect,) if effect else (),
                                    draft_outcome=None)
            return _message(item, state)['answer']

        # L0: switch off or on without effect returns raw bytes untouched (including whitespace and wording).
        raw_reply = '  查询核实，博物馆偏好已保存。  '
        for switch in ('off', 'on'):
            with self.subTest(switch=switch), patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                got = visible_replies(self.database(rows=[('m1', raw_reply)]), binding, ['m1'])
                self.assertEqual(got, {'m1': raw_reply})

        # L1: effect replaces the unproved sentence identically to API display; original claim disappears.
        zh_q, zh_reply = '我的博物馆偏好存了吗', '好的。博物馆偏好已保存。推荐首都博物馆。'
        en_q, en_reply = 'Is it saved?', 'Sure. Your museum preference is now saved. Try the Capital Museum.'
        tr_q, tr_reply = 'Translate into Chinese: Your museum preference is now saved.', '博物馆偏好已保存。'
        with patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}):
            zh_effect = proof.unproved_effect(zh_reply, 'saved', ())
            en_effect = proof.unproved_effect(en_reply, 'saved', ())
            tr_effect = proof.unproved_effect(tr_reply, 'saved', ())
        verdicts = [
            receipt_row('m1', zh_q, 'zh', zh_effect),
            receipt_row('m2', en_q, 'en', en_effect),
            receipt_row('m3', tr_q, 'en', tr_effect),
        ]
        rows = [('m1', zh_reply), ('m2', en_reply), ('m3', tr_reply)]
        # Also test turning the switch off AFTER the effect was recorded: both history and display keep the verdict.
        for switch in ('on', 'off'):
            with self.subTest(recorded_then=switch), patch.dict(os.environ, {'CJ_LIO_MEMORY_SAVE_PROOF': switch}):
                got = visible_replies(self.database(rows=rows, verdicts=verdicts), binding, ['m1', 'm2', 'm3'])
                self.assertEqual(got['m1'], display('m1', zh_q, 'zh', zh_reply, zh_effect))
                self.assertEqual(got['m2'], display('m2', en_q, 'en', en_reply, en_effect))
                self.assertEqual(got['m3'], display('m3', tr_q, 'en', tr_reply, tr_effect))
                self.assertNotIn('博物馆偏好已保存', got['m1'])
                self.assertNotIn('Your museum preference is now saved', got['m2'])

        # Corrupted original fails closed (no translation exemption); malformed effect leaves text unchanged.
        bad_raw = ('m1', 'c', '0' * 64, b'corrupt', 'en', tr_effect)
        malformed = receipt_row('m2', en_q, 'en', proof.EFFECT + 'bad')
        got = visible_replies(self.database(rows=[('m1', tr_reply), ('m2', en_reply)],
                                            verdicts=[bad_raw, malformed]), binding, ['m1', 'm2'])
        self.assertNotIn('博物馆偏好已保存', got['m1'])
        self.assertEqual(got['m2'], display('m2', en_q, 'en', en_reply, proof.EFFECT + 'bad'))

        # Pause committed between text read and verdict read returns None.
        self.assertIsNone(visible_replies(
            self.database(rows=[('m1', zh_reply)], verdicts=[(None, None, None, None, None, None)]), binding, ['m1']))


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
