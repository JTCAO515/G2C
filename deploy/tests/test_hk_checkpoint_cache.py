"""Bounded TTL cache and fail-closed eviction for deploy/hk/checkpoint.py (P1-2)."""
import base64
import json
import os
from types import SimpleNamespace

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

import migrate
from deploy.hk import checkpoint


@pytest.fixture(autouse=True)
def clean_caches(monkeypatch):
    checkpoint._VERIFIED_CACHE.clear()
    checkpoint._APPLIED_CACHE.clear()
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv('CJ_BETA_RECOVERY_PRIVATE_B64', base64.b64encode(private).decode())
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64', base64.b64encode(public).decode())
    monkeypatch.setattr(checkpoint, 'authorization', lambda: None)
    yield
    checkpoint._VERIFIED_CACHE.clear()
    checkpoint._APPLIED_CACHE.clear()


def _count_ed25519_verify(monkeypatch):
    calls = []
    real_from_public = checkpoint.Ed25519PublicKey.from_public_bytes

    def wrapped(raw):
        pub = real_from_public(raw)

        class Counting:
            def verify(self, sig, data):
                calls.append(1)
                return pub.verify(sig, data)

        return Counting()

    monkeypatch.setattr(checkpoint.Ed25519PublicKey, 'from_public_bytes', staticmethod(wrapped))
    return calls


def test_verified_caches_within_ttl_and_returns_independent_copies(tmp_path, monkeypatch):
    path = tmp_path / 'release.json'
    checkpoint.atomic(path, {'version': 'g2c-beta-release.1', 'nested': ['a']}, public=True)
    calls = _count_ed25519_verify(monkeypatch)

    first = checkpoint.verified(path)
    first['nested'].append('mutated')
    second = checkpoint.verified(path)
    assert second == {'version': 'g2c-beta-release.1', 'nested': ['a']}
    assert len(calls) == 1


def test_verified_rechecks_after_ttl_expiry(tmp_path, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(checkpoint.time, 'monotonic', lambda: now[0])
    path = tmp_path / 'release.json'
    checkpoint.atomic(path, {'version': 'g2c-beta-release.1'}, public=True)
    calls = _count_ed25519_verify(monkeypatch)

    checkpoint.verified(path)
    now[0] += checkpoint.VERIFIED_TTL_SECONDS - 0.1
    checkpoint.verified(path)
    assert len(calls) == 1
    now[0] += 0.2
    checkpoint.verified(path)
    assert len(calls) == 2


def test_verified_catches_same_size_same_inode_same_mtime_tamper_and_evicts(tmp_path, monkeypatch):
    path = tmp_path / 'release.json'
    checkpoint.atomic(path, {'version': 'original'}, public=True)
    assert checkpoint.verified(path) == {'version': 'original'}
    stat_before = path.stat()

    raw = path.read_text().replace('original', 'modified')
    assert len(raw) == len(path.read_text())
    path.write_text(raw)
    os.utime(path, ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns))
    stat_after = path.stat()
    assert stat_after.st_ino == stat_before.st_ino
    assert stat_after.st_size == stat_before.st_size
    assert stat_after.st_mtime_ns == stat_before.st_mtime_ns

    with pytest.raises(ValueError, match='checkpoint_signature_invalid'):
        checkpoint.verified(path)
    assert str(path.resolve()) not in checkpoint._VERIFIED_CACHE


def test_verified_invalidates_on_public_key_rotation_and_evicts_on_missing(tmp_path, monkeypatch):
    path = tmp_path / 'release.json'
    checkpoint.atomic(path, {'version': 'synthetic'}, public=True)
    assert checkpoint.verified(path) == {'version': 'synthetic'}

    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64', base64.b64encode(bytes(32)).decode())
    with pytest.raises(ValueError, match='checkpoint_signature_invalid'):
        checkpoint.verified(path)
    assert str(path.resolve()) not in checkpoint._VERIFIED_CACHE

    path.unlink()
    with pytest.raises(OSError):
        checkpoint.verified(path)


def test_verified_cache_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, '_VERIFIED_MAX', 3)
    for idx in range(5):
        path = tmp_path / f'item-{idx}.json'
        checkpoint.atomic(path, {'i': idx}, public=True)
        assert checkpoint.verified(path) == {'i': idx}
    assert len(checkpoint._VERIFIED_CACHE) == 3


def test_verified_rejects_non_regular_file(tmp_path):
    fifo = tmp_path / 'pipe.json'
    os.mkfifo(fifo, 0o600)
    fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
    try:
        with pytest.raises(ValueError, match='signed_checkpoint_required'):
            checkpoint.verified(fifo)
    finally:
        os.close(fd)


class FakeConn:
    def __init__(self, instance='inst-1', lineage='lin-1', host='/run/pg', port=5432, dbname='g2c'):
        self.instance = instance
        self.lineage = lineage
        self.info = SimpleNamespace(host=host, port=port, dbname=dbname)

    def execute(self, sql):
        assert 'cj.deployment_identity' in sql
        return SimpleNamespace(fetchone=lambda: (self.instance, self.lineage))


def _write_release(control, instance='inst-1', lineage='lin-1'):
    checkpoint.atomic(control / 'release.json', dict(version='g2c-beta-release.1', instance=instance, lineage=lineage),
                      public=True)


def test_require_release_caches_applied_within_ttl_and_respects_fresh(tmp_path, monkeypatch):
    now = [200.0]
    monkeypatch.setattr(checkpoint.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1, 2, 3])
    calls = []
    monkeypatch.setattr(migrate, 'applied', lambda conn: calls.append(conn.info.dbname) or [1, 2, 3])
    _write_release(tmp_path)
    conn = FakeConn()

    checkpoint.require_release(conn, tmp_path)
    checkpoint.require_release(conn, tmp_path)
    assert len(calls) == 1

    checkpoint.require_release(conn, tmp_path, fresh=True)
    assert len(calls) == 2

    now[0] += checkpoint.APPLIED_TTL_SECONDS + 0.1
    checkpoint.require_release(conn, tmp_path)
    assert len(calls) == 3


def test_require_release_invalidates_on_identity_db_callable_and_version_change(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1, 2])
    calls = []

    def applied_v1(conn):
        calls.append(('v1', conn.instance, conn.info.dbname))
        return [1, 2]

    monkeypatch.setattr(migrate, 'applied', applied_v1)
    _write_release(tmp_path, instance='inst-1', lineage='lin-1')
    checkpoint.require_release(FakeConn(instance='inst-1', dbname='db-a'), tmp_path)
    assert len(calls) == 1

    # Different database name with same instance/lineage must miss cache.
    checkpoint.require_release(FakeConn(instance='inst-1', dbname='db-b'), tmp_path)
    assert len(calls) == 2

    # Rotated instance must miss cache immediately.
    _write_release(tmp_path, instance='inst-2', lineage='lin-1')
    checkpoint.require_release(FakeConn(instance='inst-2', dbname='db-a'), tmp_path)
    assert len(calls) == 3

    # Expected version change must miss cache immediately.
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1, 2, 3])
    with pytest.raises(ValueError, match='beta_database_not_released'):
        checkpoint.require_release(FakeConn(instance='inst-2', dbname='db-a'), tmp_path)
    assert len(calls) == 4

    # Monkeypatched migrate.applied callable must miss cache immediately.
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1, 2])
    monkeypatch.setattr(migrate, 'applied', lambda conn: calls.append(('v2', conn.instance, conn.info.dbname)) or [1, 2])
    checkpoint.require_release(FakeConn(instance='inst-2', dbname='db-a'), tmp_path)
    assert calls[-1][0] == 'v2'


def test_require_release_evicts_on_mismatch_and_exception_and_skips_info_less_stubs(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1, 2])
    state = {'result': [1, 2], 'error': None, 'calls': 0}

    def fake_applied(conn):
        state['calls'] += 1
        if state['error'] is not None:
            raise state['error']
        return state['result']

    monkeypatch.setattr(migrate, 'applied', fake_applied)
    _write_release(tmp_path)
    conn = FakeConn()
    checkpoint.require_release(conn, tmp_path)
    assert state['calls'] == 1
    assert len(checkpoint._APPLIED_CACHE) == 1

    # Fresh failure evicts the cached positive entry (fail-closed).
    state['error'] = RuntimeError('db hiccup')
    with pytest.raises(RuntimeError, match='db hiccup'):
        checkpoint.require_release(conn, tmp_path, fresh=True)
    assert checkpoint._APPLIED_CACHE == {}

    # Recovery re-queries and re-populates; mismatch does not cache.
    state['error'] = None
    state['result'] = [1]
    with pytest.raises(ValueError, match='beta_database_not_released'):
        checkpoint.require_release(conn, tmp_path)
    assert checkpoint._APPLIED_CACHE == {}

    # Stub without `.info` is never cached.
    state['result'] = [1, 2]
    stub = SimpleNamespace(execute=lambda sql: SimpleNamespace(fetchone=lambda: ('inst-1', 'lin-1')))
    calls_before = state['calls']
    checkpoint.require_release(stub, tmp_path)
    checkpoint.require_release(stub, tmp_path)
    assert state['calls'] == calls_before + 2
    assert checkpoint._APPLIED_CACHE == {}


def test_require_release_applied_cache_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, '_APPLIED_MAX', 2)
    monkeypatch.setattr(checkpoint, 'versions', lambda: [1])
    monkeypatch.setattr(migrate, 'applied', lambda conn: [1])
    for idx in range(4):
        instance = f'inst-{idx}'
        _write_release(tmp_path, instance=instance)
        checkpoint.require_release(FakeConn(instance=instance), tmp_path)
    assert len(checkpoint._APPLIED_CACHE) == 2
