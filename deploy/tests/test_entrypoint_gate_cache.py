"""Tests for #A05 SRE-07 & #A01 P1-02: entrypoint deployment_gate mtime/inode/pubkey cache & single-flight ready cache."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest


def test_verified_cached_hits_cache_and_invalidates_on_mtime_size_or_pubkey_change(tmp_path, monkeypatch):
    monkeypatch.setenv('CJ_ENV', 'local')
    from deploy.hk import checkpoint, entrypoint
    entrypoint._reset_gate_caches()
    marker = tmp_path / 'demo-schema52.json'
    marker.write_text('{"v":1}')
    calls = []

    def fake_verified(path):
        calls.append(str(path))
        return json.loads(path.read_text())

    monkeypatch.setattr(checkpoint, 'verified', fake_verified)
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64', 'pubA')

    assert entrypoint._verified_cached(marker) == {'v': 1}
    assert entrypoint._verified_cached(marker) == {'v': 1}
    assert len(calls) == 1  # cache hit!

    # Mutate file content/size -> immediate cache invalidation!
    marker.write_text('{"v":2,"extra":true}')
    assert entrypoint._verified_cached(marker) == {'v': 2, 'extra': True}
    assert len(calls) == 2

    # Change pubkey env -> immediate cache invalidation!
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64', 'pubB')
    assert entrypoint._verified_cached(marker) == {'v': 2, 'extra': True}
    assert len(calls) == 3

    # Verification failure MUST evict & propagate fail-closed!
    def fail_verified(path):
        raise ValueError('bad_signature')

    monkeypatch.setattr(checkpoint, 'verified', fail_verified)
    marker.write_text('{"v":3,"tampered":true}')
    with pytest.raises(ValueError, match='bad_signature'):
        entrypoint._verified_cached(marker)


def test_ready_single_flight_and_short_ttl_prevents_db_pool_exhaustion(tmp_path, monkeypatch):
    """#A01 P1-02: concurrent /health/ready floods coalesce onto a single DB check within TTL."""
    monkeypatch.setenv('CJ_ENV', 'local')
    from deploy.hk import entrypoint
    entrypoint._reset_gate_caches()
    hb = tmp_path / 'worker.json'
    hb.write_text(json.dumps({'at': time.time(), 'component': 'worker', 'status': 'ready'}))
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(tmp_path))
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))

    db_calls = 0
    db_lock = threading.Lock()
    entered = threading.Event()
    release = threading.Event()

    def slow_gate(database, runtime):
        nonlocal db_calls
        with db_lock:
            db_calls += 1
        entered.set()
        release.wait(timeout=2.0)

    monkeypatch.setattr(entrypoint, '_runtime_gate', slow_gate)
    db = SimpleNamespace(tag='db1')

    def probe(_):
        return entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5)

    with ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(probe, i) for i in range(12)]
        assert entered.wait(timeout=2.0)
        time.sleep(0.05)  # let remaining 11 threads queue on single-flight event
        release.set()
        results = [f.result(timeout=3.0) for f in futs]

    assert results == [None] * 12
    assert db_calls == 1  # 12 concurrent probes hit DB exactly ONCE!

    # Subsequent calls within TTL hit cache without touching DB
    assert entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5) is None
    assert db_calls == 1

    # Explicit uncached call bypasses cache immediately
    assert entrypoint.ready(db, None, use_cache=False) is None
    assert db_calls == 2


def test_ready_single_flight_timeout_fails_closed_never_returns_none(tmp_path, monkeypatch):
    """P0-1: if single-flight leader hangs past wait_timeout_seconds or crashes unexpectedly, followers fail closed (never None)."""
    monkeypatch.setenv('CJ_ENV', 'local')
    from deploy.hk import entrypoint
    entrypoint._reset_gate_caches()
    hb = tmp_path / 'worker.json'
    hb.write_text(json.dumps({'at': time.time(), 'component': 'worker', 'status': 'ready'}))
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(tmp_path))
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))

    entered = threading.Event()
    release = threading.Event()

    def hanging_gate(database, runtime):
        entered.set()
        release.wait(timeout=5.0)
        raise OSError('db_down')

    monkeypatch.setattr(entrypoint, '_runtime_gate', hanging_gate)
    db = SimpleNamespace(tag='db-hang')

    leader_result = []
    leader = threading.Thread(
        target=lambda: leader_result.append(entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5)),
        daemon=True,
    )
    leader.start()
    try:
        assert entered.wait(timeout=2.0)
        # Follower times out waiting for hung leader -> MUST fail closed, NEVER return None (HTTP 200)!
        follower_status = entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5, wait_timeout_seconds=0.05)
        assert follower_status == 'deployment_gate_unavailable'
    finally:
        release.set()
        leader.join(timeout=2.0)
    assert leader_result == ['deployment_gate_unavailable']

    # Also verify unexpected BaseException in leader wakes waiting follower with fail-closed status (never None).
    entrypoint._reset_gate_caches()
    entered2 = threading.Event()
    release2 = threading.Event()

    def crashing_gate(database, runtime):
        entered2.set()
        release2.wait(timeout=5.0)
        raise RuntimeError('unexpected_boom')

    monkeypatch.setattr(entrypoint, '_runtime_gate', crashing_gate)
    leader_exc = []
    follower_res = []

    def run_leader():
        try:
            entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5)
        except RuntimeError as exc:
            leader_exc.append(str(exc))

    t_lead = threading.Thread(target=run_leader, daemon=True)
    t_foll = threading.Thread(
        target=lambda: follower_res.append(entrypoint.ready(db, None, use_cache=True, ttl_seconds=1.5, wait_timeout_seconds=2.0)),
        daemon=True,
    )
    t_lead.start()
    try:
        assert entered2.wait(timeout=2.0)
        t_foll.start()
        time.sleep(0.05)
    finally:
        release2.set()
        t_lead.join(timeout=2.0)
        t_foll.join(timeout=2.0)
    assert leader_exc == ['unexpected_boom']
    assert follower_res == ['deployment_gate_unavailable']
