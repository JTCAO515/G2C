"""#2627: the trailing-question count prints counts only and never writes."""
from contextlib import contextmanager
from datetime import date
import json
import re
from unittest.mock import patch

import pytest

from cj_api.local_app import ISSUER, scope_for
from deploy.hk import lio_trailing_question_count as count

TESTS = frozenset({scope_for(ISSUER, 'm4-synthetic-l-0001')})
DEMO = frozenset({scope_for(ISSUER, 'm4-synthetic-demo-aaaaaaaaaaaa')})
RANGES = count.windows(('2026-12-10', '2026-12-16'), ('2026-12-18', '2026-12-18'))
ROWS = [('internal_test', 40, 26, 3), ('demo_invitation', 12, 7, 1), ('other', 4, 4, 2)]


class Recorder:
    sees_all = True

    def __init__(self, rows=ROWS):
        self.rows, self.calls, self.in_transaction = rows, [], False

    @contextmanager
    def transaction(self):
        self.in_transaction = True
        yield
        self.in_transaction = False

    def execute(self, statement, params=None):
        assert self.in_transaction
        self.calls.append((statement, params))
        return self

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return (self.sees_all,)


def test_one_read_only_transaction_and_one_select_per_window():
    db = Recorder()
    count.read(db, (TESTS, DEMO), RANGES)
    statements = [statement for statement, _ in db.calls]
    assert statements == ['SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY', "SET LOCAL statement_timeout='60s'",
                          count.SEES_EVERY_SCOPE, count.QUERY, count.QUERY]
    days = [(params['first'], params['last']) for _, params in db.calls[3:]]
    assert days == [(date(2026, 12, 10), date(2026, 12, 16)), (date(2026, 12, 18), date(2026, 12, 18))]


def test_the_statement_is_a_select_whose_output_columns_are_a_group_label_and_three_counts():
    assert count.QUERY.lstrip().startswith('SELECT grp,')
    assert not re.search(r'\b(insert|update|delete|truncate|alter|drop|create|grant|copy|into)\b', count.QUERY, re.I)
    outer = count.QUERY.split('\nFROM (', 1)[0]
    assert outer.count('count(*)') == 3 and 'string_agg' not in outer and 'raw_input' not in count.QUERY


def test_output_is_counts_per_window_and_group_with_small_groups_suppressed():
    value = count.read(Recorder(), (TESTS, DEMO), RANGES)
    window = dict(internal_test=dict(answers=40, question_end=26, short_question=3),
                  demo_invitation=dict(answers=12, question_end=7, short_question=1), other=dict(suppressed=True))
    assert value == dict(version=count.VERSION, windows=dict(before=window, after=window))


def test_nothing_identifying_or_dated_is_printed():
    printed = json.dumps(count.read(Recorder(), (TESTS, DEMO), RANGES))
    assert not any(scope in printed for scope in TESTS | DEMO)
    assert 'm4-synthetic' not in printed and '2026' not in printed and '12-1' not in printed


def test_a_group_with_no_rows_reads_the_same_as_a_small_one():
    assert count.shape([]) == {group: dict(suppressed=True) for group in count.GROUPS}
    assert count.shape([('other', count.FLOOR - 1, 0, 0)])['other'] == dict(suppressed=True)
    assert count.shape([('other', count.FLOOR, 0, 0)])['other'] == dict(answers=5, question_end=0, short_question=0)


@pytest.mark.parametrize('rows', [[('someone', 9, 1, 0)], [('other', '9', 1, 0)], [('other', 9, 'text of an answer', 0)],
                                  [('other', 9, 1, 0), ('other', 9, 1, 0)]])
def test_anything_but_known_groups_with_integer_counts_is_refused(rows):
    with pytest.raises(RuntimeError, match='unexpected_count_row'):
        count.shape(rows)


def test_a_role_that_rls_would_hide_rows_from_is_refused_not_counted_as_zero():
    db = Recorder()
    db.sees_all = False
    with pytest.raises(RuntimeError, match='does_not_see_every_scope'):
        count.read(db, (TESTS, DEMO), RANGES)
    assert count.QUERY not in [statement for statement, _ in db.calls]


@pytest.mark.parametrize('before,after', [(('2026-12-16', '2026-12-10'), ('2026-12-18', '2026-12-18')),
                                          (('2026-12-10', '2026-12-18'), ('2026-12-18', '2026-12-19')),
                                          (('2026-12-18', '2026-12-19'), ('2026-12-10', '2026-12-16')),
                                          (('yesterday', '2026-12-16'), ('2026-12-18', '2026-12-18'))])
def test_windows_must_be_dates_in_order_without_overlap(before, after):
    with pytest.raises(ValueError):
        count.windows(before, after)


def test_a_failure_prints_only_the_exception_type(capsys):
    @contextmanager
    def operator():
        raise RuntimeError('duplicate key value: (scope)=(beta:secret) text=Where are you staying?')
        yield

    with patch('deploy.hk.configuration.load_secret_environment'), \
         patch('deploy.hk.configuration.beta_subjects', return_value=([], [])), \
         patch('deploy.hk.checkpoint.operator', operator):
        assert count.main(['--before', '2026-12-10', '2026-12-16', '--after', '2026-12-18', '2026-12-18']) == 1
    out = capsys.readouterr()
    assert json.loads(out.out) == dict(version=count.VERSION, error='RuntimeError')
    assert 'secret' not in out.out + out.err and 'staying' not in out.out + out.err
