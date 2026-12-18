"""#2654, CJ_LIO_INTAKE_TURNS: the planning intake gets traveler and Lio turns, with a fixed line in place of each reply.

The intake's parser checks that a quoted source is in a traveler original, not that the value came from it, so the point
of these tests is what the model is NOT given: any word Lio wrote.
"""
import os
import unittest
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from psycopg import OperationalError

from cj_api import lio_dialogue_history as history
from cj_api.lio_planning_grounding import PlanningTurn
from cj_api.local_lio_national import NationalLioPlanning
from test_lio_national_execution import NationalExecution

SWITCH = 'CJ_LIO_INTAKE_TURNS'
LIO_SAID = '那就五天？'
BINDING = SimpleNamespace(scope='scope', conversation_id='c', generation=1, message_sequence=3, run_id='run')
REFS = (dict(message_id='prior-0'), dict(message_id='prior-1'))
MESSAGES = [dict(role='user', content=text) for text in ('first', 'second', 'third')]


class Database:
    """Answers the one query with ids. It also holds a reply text, which nothing here may ever return."""

    def __init__(self, answered=('prior-0',), error=None):
        self.answered, self.error, self.queries = answered, error, []
        self.reply_text = LIO_SAID

    @contextmanager
    def connect(self, scope):
        if self.error is not None:
            raise self.error
        yield self

    def execute(self, sql, parameters):
        self.queries.append(sql)
        return SimpleNamespace(fetchall=lambda: [(mid,) for mid in self.answered])


class Shape(unittest.TestCase):
    def test_each_earlier_message_is_followed_by_whether_it_was_answered(self):
        for locale, language in (('zh', 'zh'), ('en', 'en'), (None, 'en')):
            with self.subTest(locale=locale):
                self.assertEqual(history.intake_turns(Database(), BINDING, MESSAGES, REFS, locale), [
                    MESSAGES[0], dict(role='assistant', content=history.NOT_SHOWN[language]),
                    MESSAGES[1], dict(role='assistant', content=history.NO_ANSWER[language]),
                    MESSAGES[2]])

    def test_the_only_read_selects_message_ids(self):
        database = Database()
        history.intake_turns(database, BINDING, MESSAGES, REFS, 'zh')
        query, = database.queries
        self.assertTrue(query.startswith('SELECT m.message_id FROM '), query)

    def test_an_assistant_message_is_always_one_of_the_fixed_lines(self):
        fixed = {*history.NOT_SHOWN.values(), *history.NO_ANSWER.values()}
        for answered in ((), ('prior-0',), ('prior-0', 'prior-1'), (LIO_SAID,)):
            shown = history.intake_turns(Database(answered), BINDING, MESSAGES, REFS, 'zh')
            self.assertTrue(all(m['content'] in fixed for m in shown if m['role'] == 'assistant'), shown)

    def test_nothing_changes_without_earlier_messages_or_alignment(self):
        for messages, refs in ((MESSAGES[-1:], ()), (MESSAGES, REFS[:1]), (MESSAGES[:2], REFS)):
            database = Database()
            self.assertIs(history.intake_turns(database, BINDING, messages, refs, 'zh'), messages)
            self.assertEqual(database.queries, [])

    def test_rows_that_cannot_be_read_leave_the_input_as_it_was(self):
        self.assertIs(history.intake_turns(Database(error=OperationalError('gone')), BINDING, MESSAGES, REFS, 'zh'), MESSAGES)


class Switch(unittest.TestCase):
    def test_only_the_exact_value_turns_it_on(self):
        for value, expected in ((None, False), ('0', False), ('1', True), ('on', False), ('', False), (' 1', False)):
            with self.subTest(value=value), patch.dict(os.environ):
                os.environ.pop(SWITCH, None)
                if value is not None:
                    os.environ[SWITCH] = value
                self.assertIs(history.intake_turns_enabled(), expected)


class ThroughThePlanningStep(unittest.TestCase):
    def given(self, value):
        texts = ('计划上海三天', '好的')
        turns = tuple(PlanningTurn(text, date(2026, 11, 11)) for text in texts)
        seen, real = [], NationalLioPlanning._intake_output

        def capture(planning, worker, binding, messages, *rest):
            seen.append([dict(message) for message in messages])
            return real(planning, worker, binding, messages, *rest)
        harness = NationalExecution()
        envelope = harness.envelope(texts[-1], intent='consult', start=None, party=None)
        with patch.dict(os.environ, {SWITCH: value}), \
                patch.object(NationalLioPlanning, '_intake_output', capture), \
                patch.object(history, 'answered_ids', lambda database, binding, ids: {'prior-0'}):
            harness.run_intake(envelope, turns=turns)
        messages, = seen
        return messages

    def test_off_the_intake_input_is_the_labelled_originals_alone(self):
        self.assertEqual(self.given('0'), [
            dict(role='user', content='Original traveler source_index=0 (quote only the following original text):\n计划上海三天'),
            dict(role='user', content='Original traveler source_index=1 (quote only the following original text):\n好的')])

    def test_on_exactly_one_fixed_line_is_added_between_them(self):
        off, on = self.given('0'), self.given('1')
        self.assertEqual(on, [off[0], dict(role='assistant', content=history.NOT_SHOWN['zh']), off[1]])


if __name__ == '__main__':
    unittest.main()
