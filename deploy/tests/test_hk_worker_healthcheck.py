"""#2196 worker healthcheck: fresh, ready heartbeat = healthy; the api check is unchanged."""
import json
import time
from pathlib import Path

import pytest

from deploy.hk import healthcheck


def write(tmp_path, **state):
    (tmp_path / 'worker.json').write_text(json.dumps(state))


@pytest.fixture(autouse=True)
def heartbeat_dir(monkeypatch, tmp_path):
    monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT', str(tmp_path))


def test_fresh_ready_heartbeat_is_healthy(tmp_path):
    write(tmp_path, at=time.time() - 5, component='worker', status='ready')
    healthcheck.worker()


# Offsets from "now" are applied when the test runs, not at collection time (CI collects long before it runs).
@pytest.mark.parametrize('offset,state', [
    (-120, dict(component='worker', status='ready')),                 # stale
    (0, dict(component='deployment_gate', status='unavailable')),     # running but not serving
    (30, dict(component='worker', status='ready')),                   # clock in the future
    (None, dict(component='worker', status='ready')),                 # malformed: no timestamp
])
def test_anything_else_is_unhealthy(tmp_path, offset, state):
    write(tmp_path, **(state if offset is None else dict(state, at=time.time() + offset)))
    with pytest.raises(SystemExit):
        healthcheck.worker()


def test_missing_heartbeat_is_unhealthy():
    with pytest.raises(SystemExit):
        healthcheck.worker()


def test_compose_gives_the_worker_a_heartbeat_healthcheck_and_keeps_the_api_one():
    text = (Path(__file__).resolve().parents[2] / 'deploy/hk/compose.yaml').read_text()
    assert 'test: [CMD, python, -B, -m, deploy.hk.healthcheck, worker]' in text
    assert 'test: [CMD, python, -m, deploy.hk.healthcheck]' in text
