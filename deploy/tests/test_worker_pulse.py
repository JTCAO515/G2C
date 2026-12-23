"""worker_pulse only reports ready while the worker loop has recent progress."""
from contextlib import nullcontext
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from deploy.hk import entrypoint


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
