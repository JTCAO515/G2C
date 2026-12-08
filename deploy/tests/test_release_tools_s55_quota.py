"""#2536: s55-smoke's taxi/english program against a local fake API (search counts, QUOTA only for quota_exceeded)."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import runpy
import sys
import threading
import time

import pytest

import deploy.hk.server_smoke as smoke
from cj_api.taxi_tools import LINK, SEARCH

PROGRAM = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy/release-tools/s55-smoke.py'))['PROGRAM']
LINK_URL = 'https://v.didi.cn/XvYQEWe?slat=39.9&slng=116.4&dlat=39.9&dlng=116.4'


def fake_api(refusal):
    """`refusal` is None (answer everything) or (status, body) for the second taxi search."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen.append((self.path, body.get('city'), body.get('query'), body.get('locale')))
            searches = sum(path == SEARCH for path, *_ in seen)
            if self.path == SEARCH and refusal is not None and searches == 2:
                status, answer = refusal
            elif self.path == SEARCH:
                row = dict(name_zh='地点' + str(searches), address_zh='地址', city=body['city'], lat=39.9, lng=116.4,
                           coordinate_system='GCJ-02')
                if body.get('locale') == 'en':
                    row.update(name_en='Place ' + str(searches))
                status, answer = 200, dict(version='TAXI.1', items=[row])
            elif self.path == LINK:
                status, answer = 200, dict(version='TAXI.1', url=LINK_URL)
            else:
                status, answer = 404, dict(error='not_found')
            raw = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    return ThreadingHTTPServer(('127.0.0.1', 0), Handler), seen


def run(monkeypatch, capsys, feature, refusal=None):
    server, seen = fake_api(refusal)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(smoke, 'ORIGIN', f'http://127.0.0.1:{server.server_address[1]}')
    monkeypatch.setattr(smoke, 'build_opener', smoke.build_opener)   # the program wraps it; undone after the test
    monkeypatch.setattr(time, 'sleep', lambda seconds: None)
    packet = dict(feature=feature, credential='synthetic',
                  ends_at=(datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat())
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(packet)))
    code = 0
    try:
        exec(compile(PROGRAM, 's55-program', 'exec'), {'__name__': '__main__'})
    except SystemExit as exit:
        code = exit.code
    finally:
        server.shutdown()
        thread.join()
    return code, [json.loads(line) for line in capsys.readouterr().out.splitlines()], seen


def test_taxi_uses_three_searches_two_in_beijing_for_the_link_and_one_elsewhere(monkeypatch, capsys):
    code, lines, seen = run(monkeypatch, capsys, 'taxi')
    assert code == 0 and lines[-1] == dict(kind='taxi_search_to_link', status='PASS', checks=4)
    assert [(path, city) for path, city, *_ in seen] == [
        (SEARCH, '北京市'), (SEARCH, '北京市'), (SEARCH, '上海市'), (LINK, None)]


def test_english_uses_two_searches_and_reports_the_repeat(monkeypatch, capsys):
    code, lines, seen = run(monkeypatch, capsys, 'english')
    assert code == 0 and lines[-1] == dict(kind='english', status='PASS', checks=2)
    assert seen == [(SEARCH, '广州市', 'Canton Tower', 'en')] * 2
    assert lines[0]['english'] == 1 and lines[0]['status'] == 'PASS'
    assert lines[1] == dict(kind='english_cache_repeat', english=1, same=0)   # the fake translates afresh


@pytest.mark.parametrize('feature', ['taxi', 'english'])
def test_only_a_quota_exceeded_429_is_quota(monkeypatch, capsys, feature):
    code, lines, _ = run(monkeypatch, capsys, feature, (429, dict(error='quota_exceeded')))
    assert code == 3 and lines[-1] == dict(kind=feature, status='QUOTA', reason='quota_exceeded')


@pytest.mark.parametrize('refusal', [(429, dict(error='rate_limited')), (429, dict(error='quota_exceeded', extra=1)),
                                     (503, dict(error='quota_exceeded')), (502, dict(error='supplier_unavailable'))])
def test_any_other_refusal_stays_fail(monkeypatch, capsys, refusal):
    code, lines, _ = run(monkeypatch, capsys, 'taxi', refusal)
    assert code == 1 and lines[-1] == dict(kind='taxi', status='FAIL', reason=f'http_{refusal[0]}')
