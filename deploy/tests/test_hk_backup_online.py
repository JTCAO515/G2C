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
    def __init__(self, free_after):
        self.free_after = free_after;self.statements = []

    def execute(self, statement, parameters=None):
        self.statements.append(statement.split('(')[0])
        result = len([s for s in self.statements if 'try' in s]) > self.free_after
        return type('Row', (), {'fetchone': lambda _: (result,)})()


def test_barrier_polls_without_blocking_and_always_unlocks(monkeypatch):
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_POLL_SECONDS', 0)
    connection = Connection(free_after=3)
    with pytest.raises(RuntimeError):
        with checkpoint.online_release_barrier(connection):raise RuntimeError
    assert connection.statements == ['SELECT pg_try_advisory_lock'] * 4 + ['SELECT pg_advisory_unlock']
    assert not any('pg_advisory_lock(' in s or 'xact' in s for s in connection.statements)


def test_barrier_gives_up_without_holding_anything(monkeypatch):
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_POLL_SECONDS', 0)
    monkeypatch.setattr(checkpoint, 'ONLINE_BARRIER_WAIT_SECONDS', 0.01)
    connection = Connection(free_after=10**9)
    with pytest.raises(ValueError, match='online_backup_release_barrier_unavailable'):
        with checkpoint.online_release_barrier(connection):pass
    assert set(connection.statements) == {'SELECT pg_try_advisory_lock'}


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


@pytest.mark.parametrize('online', [False, True])
def test_runtime_gate_reads_the_release_behind_the_barrier_only_when_online(monkeypatch, online):
    from deploy.hk import entrypoint
    connection = GateConnection()
    seen = []
    monkeypatch.setenv('CJ_BACKUP_ONLINE', '1' if online else '0')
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
