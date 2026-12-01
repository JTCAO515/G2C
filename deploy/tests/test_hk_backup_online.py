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
