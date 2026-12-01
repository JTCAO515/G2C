"""CJ_BACKUP_ONLINE switch parsing and the polled release barrier (#2196). Real-PG proof: scripts/hk_backup_online_local_check.py."""
import pytest

from deploy.hk import checkpoint


@pytest.mark.parametrize('value,expected', [(None, False), ('0', False), ('1', True)])
def test_switch_defaults_off(monkeypatch, value, expected):
    if value is None:monkeypatch.delenv('CJ_BACKUP_ONLINE', raising=False)
    else:monkeypatch.setenv('CJ_BACKUP_ONLINE', value)
    assert checkpoint.backup_online() is expected


@pytest.mark.parametrize('value', ['', 'true', '2', ' 1'])
def test_switch_refuses_anything_else(monkeypatch, value):
    monkeypatch.setenv('CJ_BACKUP_ONLINE', value)
    with pytest.raises(ValueError, match='explicit_backup_online_0_or_1_required'):checkpoint.backup_online()


class Connection:
    def __init__(self, free_after, busy_for=0):
        self.free_after = free_after;self.busy_for = busy_for;self.statements = []

    def execute(self, statement, parameters=None):
        if statement == checkpoint.ONLINE_BUSY_SQL:
            self.statements.append('BUSY?')
            result = self.statements.count('BUSY?') <= self.busy_for
        else:
            self.statements.append(statement.split('(')[0])
            result = self.statements.count('SELECT pg_try_advisory_lock') > self.free_after
        return type('Row', (), {'fetchone': lambda _: (result,)})()


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_POLL_SECONDS', 0)
    monkeypatch.setattr(checkpoint, 'ONLINE_QUIET_RETRY_SECONDS', 0)


def test_barrier_polls_without_blocking_and_always_unlocks(fast):
    connection = Connection(free_after=3)
    with pytest.raises(RuntimeError):
        with checkpoint.online_release_barrier(connection):raise RuntimeError
    assert connection.statements == ['SELECT pg_try_advisory_lock'] * 4 + ['BUSY?', 'SELECT pg_advisory_unlock']
    assert not any('pg_advisory_lock(' in s or 'xact' in s for s in connection.statements)


def test_barrier_is_released_and_retried_while_a_run_is_in_flight(fast):
    connection = Connection(free_after=0, busy_for=2)
    with checkpoint.online_release_barrier(connection):
        assert connection.statements == ['SELECT pg_try_advisory_lock', 'BUSY?', 'SELECT pg_advisory_unlock'] * 2 + [
            'SELECT pg_try_advisory_lock', 'BUSY?']
    assert connection.statements[-1] == 'SELECT pg_advisory_unlock'


def test_barrier_gives_up_without_holding_anything(fast, monkeypatch):
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_WAIT_SECONDS', 0.01)
    connection = Connection(free_after=10**9)
    with pytest.raises(ValueError, match='online_backup_release_barrier_unavailable'):
        with checkpoint.online_release_barrier(connection):pass
    assert set(connection.statements) == {'SELECT pg_try_advisory_lock'}


def test_a_host_that_never_goes_quiet_gives_up_released(fast, monkeypatch):
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_WAIT_SECONDS', 0.01)
    connection = Connection(free_after=0, busy_for=10**9)
    with pytest.raises(ValueError, match='online_backup_never_quiet'):
        with checkpoint.online_release_barrier(connection):pass
    locks = connection.statements.count('SELECT pg_try_advisory_lock')
    assert locks == connection.statements.count('SELECT pg_advisory_unlock') >= 1


class GateConnection:
    def __init__(self):self.events = []

    def __enter__(self):return self

    def __exit__(self, *exc):return False

    def execute(self, statement, parameters=None):self.events.append(statement)

    def transaction(self):
        events = self.events

        class Transaction:
            def __enter__(self):events.append('BEGIN')

            def __exit__(self, *exc):events.append('END')
        return Transaction()


@pytest.mark.parametrize('value,online', [('0', False), ('1', True), ('', False), ('true', False), (None, False)])
def test_runtime_gate_reads_the_release_behind_the_barrier_only_when_online(monkeypatch, value, online):
    from deploy.hk import entrypoint
    connection = GateConnection()
    seen = []
    if value is None:monkeypatch.delenv('CJ_BACKUP_ONLINE', raising=False)
    else:monkeypatch.setenv('CJ_BACKUP_ONLINE', value)
    monkeypatch.setattr(entrypoint, 'authorization', lambda: None)
    monkeypatch.setattr(entrypoint.local_postgres, 'require_serving', lambda control: None)
    monkeypatch.setattr(entrypoint, 'local_database_target', lambda: False)
    monkeypatch.setattr(entrypoint, 'control', lambda: 'control')
    monkeypatch.setattr(entrypoint.checkpoint, 'require_release',
                        lambda c, control: seen.append(list(connection.events)) or {'lineage': 'x'})
    database = type('Database', (), {'_open_runtime_connection': lambda self: connection})()
    entrypoint._runtime_gate(database, None)
    if online:
        assert seen == [['BEGIN', 'SELECT pg_advisory_xact_lock_shared(%s)']] and connection.events[-1] == 'END'
    else:
        assert seen == [[]] and connection.events == []


@pytest.mark.parametrize('reason,code,alert', [
    ('online_backup_never_quiet', 75, 'ALERT beta_backup_online_timeout'),
    ('online_backup_release_barrier_unavailable', 75, 'ALERT beta_backup_online_timeout'),
    ('irreversible_fence_regressed', 1, 'ALERT beta_backup_unavailable_original_journal_retained'),
])
def test_backup_exit_75_only_for_an_online_export_that_changed_nothing(monkeypatch, capsys, reason, code, alert):
    from deploy.hk import backup
    monkeypatch.setattr(backup, 'load_secret_environment', lambda role: None)
    monkeypatch.setattr(backup, 'run', lambda: (_ for _ in ()).throw(ValueError(reason)))
    with pytest.raises(SystemExit) as stop:backup.main([])
    assert stop.value.code == code and capsys.readouterr().err.strip() == alert
