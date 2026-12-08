"""#2067: the read-only count of health/religion memory items prints counts only and never writes."""
from contextlib import contextmanager
import io
import json
from unittest.mock import patch

from cj_api.local_app import ISSUER, scope_for
from cj_memory.typed import STORED_VERSION, packed
from deploy.hk import memory_sensitive_count as count

TEST = 'm4-synthetic-l-0001'
DEMO = 'm4-synthetic-demo-aaaaaaaaaaaa'
SHORT = 'm4-synthetic-demo-bbbbbbbbbbbb'
OTHER = 'formal-0123'


def command(text, *, typed=False, extent='long_term'):
    value = dict(operation_id='op-1', item_id='item-1', subject='party', slot='diet', kind='preference', text=text,
                 extent=extent, context_id=None if extent == 'long_term' else 'trip-1', source_id='src-1',
                 source_version=1, occurred_at='2026-11-20')
    if typed:
        value.update(version=STORED_VERSION, context_kind='legacy' if extent == 'long_term' else 'travel',
                     context_version=None if extent == 'long_term' else 1)
    return packed(value)


def _roster():
    return count.roster([TEST, DEMO, SHORT], [DEMO, SHORT], [SHORT])


def test_internal_tests_are_non_demo_beta_subjects_and_short_codes_and_demo_invitations_are_the_rest():
    assert _roster() == ({scope_for(ISSUER, TEST), scope_for(ISSUER, SHORT)}, {scope_for(ISSUER, DEMO)})


def test_counts_use_the_guard_test_and_split_test_from_other_accounts():
    rows = [(scope_for(ISSUER, TEST), command('I am allergic to peanuts')),       # health
            (scope_for(ISSUER, TEST), command('靠窗的座位', typed=True)),           # plain
            (scope_for(ISSUER, SHORT), command('我是穆斯林，只吃清真', typed=True)),  # religion, typed V2
            (scope_for(ISSUER, DEMO), command('I have diabetes', extent='current', typed=True)),
            ('beta:issuer:' + OTHER, memoryview(command('no pork please'))),
            (scope_for(ISSUER, TEST), b'{"not":"a command"}')]
    assert count.tally(rows, _roster()) == dict(active=6, sensitive=4, sensitive_internal_test=2,
                                               sensitive_demo_invitation=1, sensitive_outside_roster=1, unreadable=1)


class Recorder:
    def __init__(self, rows):
        self.rows, self.statements, self.in_transaction = rows, [], False

    @contextmanager
    def transaction(self):
        self.in_transaction = True
        yield
        self.in_transaction = False

    def execute(self, statement, *args):
        assert self.in_transaction and not args
        self.statements.append(statement)
        return self

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return (self.sees_all,)

    sees_all = True


def test_one_read_only_transaction_with_only_the_select():
    db = Recorder([(scope_for(ISSUER, TEST), command('vegetarian'))])
    value = count.read(db, _roster())
    assert db.statements[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert db.statements[1:] == ["SET LOCAL statement_timeout='30s'", count.SEES_EVERY_SCOPE, count.QUERY]
    assert count.QUERY.lstrip().upper().startswith('SELECT ')
    assert value == dict(version=count.VERSION, active=1, sensitive=1, sensitive_internal_test=1,
                         sensitive_demo_invitation=0, sensitive_outside_roster=0, unreadable=0)


def test_a_role_that_rls_would_hide_rows_from_is_refused_not_counted_as_zero():
    db = Recorder([])
    db.sees_all = False
    try:
        count.read(db, _roster())
    except RuntimeError as error:
        assert str(error) == 'memory_count_role_does_not_see_every_scope'
    else:
        raise AssertionError('counted with a role that RLS hides rows from')
    assert count.QUERY not in db.statements


def test_main_prints_counts_and_nothing_that_names_an_account_or_an_item(monkeypatch):
    text, subject = 'I have asthma', 'formal-secret-subject'
    db = Recorder([('beta:issuer:' + subject, command(text)), (scope_for(ISSUER, TEST), command('quiet room'))])

    @contextmanager
    def operator():
        yield db, None

    out = io.StringIO()
    with patch('deploy.hk.configuration.load_secret_environment') as load, \
            patch('deploy.hk.configuration.beta_subjects', return_value=([TEST], frozenset())), \
            patch('deploy.hk.checkpoint.operator', operator), patch('sys.stdout', out):
        count.main()
    load.assert_called_once_with('migrate')
    printed = out.getvalue()
    assert json.loads(printed) == dict(version=count.VERSION, active=2, sensitive=1, sensitive_internal_test=0,
                                       sensitive_demo_invitation=0, sensitive_outside_roster=1, unreadable=0)
    for secret in (text, subject, 'asthma', 'quiet', TEST, 'beta:', 'local:'):
        assert secret not in printed
