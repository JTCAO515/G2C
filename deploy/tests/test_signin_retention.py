"""Scheduled formal sign-in retention (#1883): guarded, bounded, and logs only counts or a fixed code."""
from pathlib import Path

import pytest

from deploy.hk import signin_retention

ROOT = Path(__file__).resolve().parents[2]


class Cursor:
    def __init__(self):
        self.statements = []

    def execute(self, statement):
        self.statements.append(statement)


class FakeRuntime:
    closed = False

    def __init__(self, root):
        self.root = root

    @classmethod
    def load(cls, root):
        cls.instance = cls(root)
        return cls.instance

    def database(self):
        return 'database'

    def close(self):
        type(self).closed = True


class FakeCleanup:
    def __init__(self, database, configuration, scope_for):
        self.guarded = []
        FakeCleanup.instance = self

    def connect(self):
        return 'connection'

    def transaction_guard(self, cursor):
        self.guarded.append(cursor)


@pytest.fixture
def wired(monkeypatch):
    monkeypatch.setattr(signin_retention, 'load_secret_environment', lambda role: None)
    monkeypatch.setattr(signin_retention, 'local_database_target', lambda: True)
    monkeypatch.setattr(signin_retention, 'Runtime', FakeRuntime)
    monkeypatch.setattr(signin_retention, 'assembly_cleanup', lambda database: 'configuration')
    monkeypatch.setattr(signin_retention, 'SupabaseCleanupRuntime', FakeCleanup)
    FakeRuntime.closed = False
    return monkeypatch


def test_retention_runs_the_release_guard_with_bounded_waits_before_deleting(wired, capsys):
    calls = []

    def purge(connect, *, before_transaction):
        cursor = Cursor()
        before_transaction(cursor)
        calls.append((connect(), cursor.statements, FakeCleanup.instance.guarded == [cursor]))
        return 3, 1, 2

    wired.setattr(signin_retention, 'purge_expired', purge)
    assert signin_retention.main() == 0
    assert calls == [('connection', ["SET LOCAL lock_timeout = '3s'", "SET LOCAL statement_timeout = '10s'"], True)]
    assert capsys.readouterr().out.strip() == ('{"challenges_deleted": 3, "revocations_deleted": 1, '
                                               '"staff_audit_deleted": 2}')
    assert FakeRuntime.closed


@pytest.mark.parametrize('failure', ('remote-database', 'guard', 'secrets'))
def test_any_refusal_prints_only_the_fixed_failure_code(wired, capsys, failure):
    def purge(connect, *, before_transaction):
        before_transaction(Cursor())
        return 0, 0, 0

    wired.setattr(signin_retention, 'purge_expired', purge)
    if failure == 'remote-database':
        wired.setattr(signin_retention, 'local_database_target', lambda: False)
    elif failure == 'guard':
        def refuse(self, cursor):
            raise ValueError('release checkpoint mismatch with private detail')
        wired.setattr(FakeCleanup, 'transaction_guard', refuse)
    else:
        def missing(role):
            raise KeyError('CJ_PRIVATE_NAME')
        wired.setattr(signin_retention, 'load_secret_environment', missing)
    assert signin_retention.main() == 1
    output = capsys.readouterr()
    assert output.out == '' and output.err == 'ACCOUNT_SIGNIN_RETENTION_FAILED\n'


def test_units_run_in_the_api_container_every_five_minutes():
    service = (ROOT / 'deploy/hk/g2c-signin-retention.service').read_text()
    timer = (ROOT / 'deploy/hk/g2c-signin-retention.timer').read_text()
    assert 'Type=oneshot' in service
    assert 'ExecStart=/usr/bin/docker exec g2c-beta-api-1 python -B -m deploy.hk.signin_retention' in service
    assert 'OnCalendar=*:0/5' in timer and 'Persistent=true' in timer
