"""Container healthchecks. ``api`` (default, unchanged): /health/ready must answer 200.

``worker`` (#2196): the worker's own heartbeat (written every few seconds while it runs a pass, and after each
pass) must be fresh and report ``ready``. Docker does not restart an unhealthy container by itself; the health
status feeds ops_alerts (api/worker unhealthy for consecutive checks -> alert) and the release scripts.
"""
import json
import os
import sys
import time
from pathlib import Path

WORKER_STALE_SECONDS = 60


def api():
    from urllib.request import urlopen
    with urlopen('http://127.0.0.1:8765/health/ready', timeout=10) as response:
        if response.status != 200:
            raise SystemExit(1)


def worker(now=None):
    path = Path(os.environ['CJ_DEPLOY_HEARTBEAT']) / 'worker.json'
    try:
        state = json.loads(path.read_bytes())
        fresh = 0 <= (time.time() if now is None else now) - state['at'] < WORKER_STALE_SECONDS
        ok = fresh and state['status'] == 'ready'
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise SystemExit(1)


if __name__ == '__main__':
    role = sys.argv[1] if len(sys.argv) > 1 else 'api'
    {'api': api, 'worker': worker}[role]()
