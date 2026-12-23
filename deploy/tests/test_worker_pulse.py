"""worker_pulse only reports ready while the worker loop has recent progress."""
from contextlib import contextmanager, nullcontext
import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cj_api import worker_concurrency
from deploy.hk import entrypoint


def test_worker_pulse_threshold_exceeds_max_single_run_budget():
    assert entrypoint.WORKER_PULSE_MAX_STALE_SECONDS >= 720.0
    assert entrypoint.WORKER_PULSE_MAX_STALE_SECONDS > 600.0


def test_worker_pulse_marks_stalled_after_threshold_and_recovers(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(tmp_path / 'control'))
    monkeypatch.setattr(entrypoint, 'authorization', lambda: None)
    monkeypatch.setattr(entrypoint.local_postgres, 'require_serving', lambda ctrl: None)
    monkeypatch.setattr(entrypoint, 'local_database_target', lambda: False)
    database = SimpleNamespace(_open_runtime_connection=lambda: nullcontext(None))

    mono = [1000.0]
    real_monotonic = time.monotonic
    fake_time = SimpleNamespace(
        monotonic=lambda: mono[0],
        time=lambda: 2000.0,
    )
    monkeypatch.setattr(entrypoint, 'time', fake_time)
    worker_file = tmp_path / 'worker.json'

    def wait_for(predicate):
        deadline = real_monotonic() + 3.0
        while real_monotonic() < deadline:
            if worker_file.exists():
                state = json.loads(worker_file.read_bytes())
                if predicate(state):
                    return state
            time.sleep(0.01)
        raise AssertionError('timed out waiting for worker heartbeat state')

    with patch.object(entrypoint.checkpoint, 'require_release', return_value=None), \
            entrypoint.worker_pulse(max_stale=10.0, interval=0.02):
        assert wait_for(lambda s: s['status'] == 'ready')['component'] == 'worker'
        assert entrypoint.ready(database) is None

        mono[0] = 1011.0
        assert wait_for(lambda s: s['status'] == 'stalled')['component'] == 'worker'
        assert entrypoint.ready(database) == 'worker_unavailable'
        # Let multiple stalled pulses happen; alert should be emitted once per stall episode.
        time.sleep(0.08)
        err = capsys.readouterr().err
        assert err.count('ALERT worker_pulse_stalled') == 1

        entrypoint._mark_worker_progress()
        assert wait_for(lambda s: s['status'] == 'ready')['component'] == 'worker'
        assert entrypoint.ready(database) is None


def test_multi_scope_progress_prevents_false_stall_when_total_exceeds_threshold(tmp_path, monkeypatch):
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))
    monkeypatch.setenv('CJ_DEPLOY_CONTROL', str(tmp_path / 'control'))
    monkeypatch.setattr(entrypoint, 'authorization', lambda: None)
    monkeypatch.setattr(entrypoint.local_postgres, 'require_serving', lambda ctrl: None)
    monkeypatch.setattr(entrypoint, 'local_database_target', lambda: False)
    monkeypatch.delenv('CJ_WORKER_SCOPE_CONCURRENCY', raising=False)
    database = SimpleNamespace(_open_runtime_connection=lambda: nullcontext(None))

    mono = [1000.0]
    fake_time = SimpleNamespace(monotonic=lambda: mono[0], time=lambda: 2000.0)
    monkeypatch.setattr(entrypoint, 'time', fake_time)
    worker_file = tmp_path / 'worker.json'
    ticks = []

    def run_scope(scope):
        # Each scope takes 6s (< 10s max_stale), total is 18s (> 10s max_stale).
        mono[0] += 6.0
        if scope == 'scope-b':
            raise RuntimeError('isolated')
        return [scope]

    def on_progress():
        ticks.append(mono[0])
        entrypoint._mark_worker_progress()

    with patch.object(entrypoint.checkpoint, 'require_release', return_value=None), \
            entrypoint.worker_pulse(max_stale=10.0, interval=0.02):
        results, failure = worker_concurrency.run_scopes(
            ['scope-a', 'scope-b', 'scope-c'], run_scope, pool_size=8, on_progress=on_progress)
        assert results == ['scope-a', 'scope-c']
        assert isinstance(failure, RuntimeError)
        assert ticks == [1006.0, 1012.0, 1018.0]
        time.sleep(0.08)
        assert json.loads(worker_file.read_bytes())['status'] == 'ready'
        assert entrypoint.ready(database) is None


def test_run_scopes_concurrent_ticks_progress_before_slower_first_scope_finishes(monkeypatch):
    monkeypatch.setenv('CJ_WORKER_SCOPE_CONCURRENCY', '2')
    first_tick = threading.Event()
    tick_count = [0]

    def on_progress():
        tick_count[0] += 1
        first_tick.set()

    def run_scope(scope):
        if scope == 'slow-first':
            assert first_tick.wait(timeout=2.0), 'on_progress must fire when fast-second finishes'
        return [scope]

    results, failure = worker_concurrency.run_scopes(
        ['slow-first', 'fast-second'],
        run_scope,
        pool_size=14,
        on_progress=on_progress,
    )
    assert failure is None
    assert results == ['slow-first', 'fast-second']
    assert tick_count[0] == 2


def test_worker_loop_passes_on_progress_to_run_once(monkeypatch, tmp_path):
    from cj_api import rejected_intake_capture

    class EndLoop(Exception):
        pass

    class Sink:
        def __init__(self, *a):
            pass

        def prune(self):
            pass

    @contextmanager
    def context(*a):
        yield

    captured = {}

    def fake_run_once(*args, **kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.delenv('CJ_WORKER_DELIVERY_NOTIFY', raising=False)
    monkeypatch.delenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', raising=False)
    monkeypatch.setattr(rejected_intake_capture, 'RejectedIntakeSink', Sink)
    monkeypatch.setattr(rejected_intake_capture, 'use_rejected_intake_sink', context)
    monkeypatch.setattr(entrypoint, 'worker_pulse', context)
    monkeypatch.setattr(entrypoint, '_runtime_gate', lambda *a: None)
    monkeypatch.setattr(entrypoint, 'heartbeat', lambda: tmp_path / 'worker.json')
    monkeypatch.setattr(entrypoint.time, 'sleep', lambda _: (_ for _ in ()).throw(EndLoop()))
    monkeypatch.setattr(entrypoint.run_worker, 'run_once', fake_run_once)
    runtime = SimpleNamespace(
        auth='auth', assembly_subjects=frozenset(), demo_subjects=frozenset(),
        assembly_run_credential_subjects=frozenset(), memory_runtime=None,
    )
    with pytest.raises(EndLoop):
        entrypoint._worker_loop(runtime, SimpleNamespace(model='model'), 'tools', SimpleNamespace(), None)
    assert captured['on_progress'] is entrypoint._mark_worker_progress


def test_run_once_forwards_on_progress_to_run_scopes(monkeypatch):
    from cj_agent.provider import FakeProvider
    import run_worker

    captured = {}

    def fake_run_scopes(scopes, run_scope, *, pool_size, on_progress=None):
        captured['scopes'] = scopes
        captured['on_progress'] = on_progress
        return [], None

    sentinel = lambda: None
    database = SimpleNamespace(run_context=SimpleNamespace(version='CJ-LOCAL-RUN@2'), pool_max_size=8)
    monkeypatch.setattr(run_worker, 'scopes', lambda db, auth_dir: ['scope-a'])
    monkeypatch.setattr(run_worker, 'checker_for', lambda auth_dir: object())
    monkeypatch.setattr(worker_concurrency, 'run_scopes', fake_run_scopes)
    assert run_worker.run_once(database, FakeProvider(), 'auth', on_progress=sentinel) == []
    assert captured == {'scopes': ['scope-a'], 'on_progress': sentinel}

