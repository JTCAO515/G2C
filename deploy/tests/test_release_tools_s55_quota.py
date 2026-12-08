"""#2536: s55-smoke's taxi/english program against a local fake API (search counts, QUOTA only for quota_exceeded)."""
from datetime import date, datetime, timedelta, timezone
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
from cj_api.currency_tools import ROUTE as CURRENCY, ecb_snapshot
from deploy.hk.plugin_roster import (EXTRA_TRANSLATION_SUBJECTS_SHA256, configured_translation_subjects,
                                     generate_plugin_subjects)
from hashlib import sha256
from cj_strict_json import compact

PROGRAM = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy/release-tools/s55-smoke.py'))['PROGRAM']
LINK_URL = 'https://v.didi.cn/XvYQEWe?slat=39.9&slng=116.4&dlat=39.9&dlng=116.4'


ECB_XML = (b'<?xml version="1.0" encoding="UTF-8"?><gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"'
           b' xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube><Cube time="2026-12-08">'
           b'<Cube currency="USD" rate="1.0812"/><Cube currency="CNY" rate="7.6543"/></Cube></Cube></gesmes:Envelope>')
# #2611 review P3-3: the fake answers with what the route itself builds (stored as JSON and read back), not a hand copy.
RATES = json.loads(json.dumps(ecb_snapshot(ECB_XML, date(2026, 12, 9))))


def fake_api(refusal, currency=(200, RATES)):
    """`refusal` is None (answer everything) or (status, body) for the second taxi search; `currency` is the
    (status, body) of the rates route."""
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
            elif self.path == CURRENCY:
                status, answer = currency
            else:
                status, answer = 404, dict(error='not_found')
            raw = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    return ThreadingHTTPServer(('127.0.0.1', 0), Handler), seen


def run(monkeypatch, capsys, feature, refusal=None, currency=(200, RATES)):
    server, seen = fake_api(refusal, currency)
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


def test_currency_is_one_rates_call_and_reports_only_date_and_count(monkeypatch, capsys):
    code, lines, seen = run(monkeypatch, capsys, 'currency')
    assert code == 0 and lines == [dict(kind='currency', status='PASS', date='2026-12-08', currencies=3)]
    assert seen == [(CURRENCY, None, None, None)]


@pytest.mark.parametrize('body', [
    dict(RATES, rates={'EUR': '1', 'USD': '1.08'}),          # no CNY
    dict(RATES, source='other'),
    dict(RATES, base='USD'),
    dict(RATES, date='08/12/2026'),
    dict(RATES, rates={'EUR': '1', 'CNY': 'abc'}),
    dict(RATES, rates={'EUR': '1', 'CNY': '-1'}),
    dict(RATES, rates={'EUR': '1', 'CNY': 7.6}),
])
def test_currency_bad_rates_are_a_structure_fail(monkeypatch, capsys, body):
    code, lines, _ = run(monkeypatch, capsys, 'currency', currency=(200, body))
    assert code == 2 and lines[-1] == dict(kind='currency', status='FAIL', reason='response_structure')


@pytest.mark.parametrize('status', [403, 404, 429, 503])
def test_currency_refused_is_fail_never_quota(monkeypatch, capsys, status):
    code, lines, _ = run(monkeypatch, capsys, 'currency', currency=(status, dict(error='quota_exceeded')))
    assert code == 1 and lines[-1] == dict(kind='currency', status='FAIL', reason=f'http_{status}')


TOOL = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy/release-tools/s55-smoke.py'))


@pytest.mark.parametrize('feature', ['currency6', 'currency1', 'Currency', 'currency22', 'menu', 'taxi2'])
def test_unknown_feature_is_refused_before_anything_runs(monkeypatch, tmp_path, feature):
    # Review P3-1: an empty state directory and an unused R, so a regression cannot reach Hong Kong.
    monkeypatch.setitem(TOOL['main'].__globals__, 'STATE', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['s55-smoke.py', 'b-smoke-20261118-99', feature])
    with pytest.raises(ValueError, match='feature must be'):
        TOOL['main']()


@pytest.mark.parametrize('feature,kind', [('taxi', 'taxi'), ('nearby', 'nearby'), ('english', 'english'),
                                          ('currency', 'currency'), ('currency2', 'currency'), ('currency5', 'currency')])
def test_repeats_run_the_same_program_feature(feature, kind):
    # #2611 review P3-2: the evidence name keeps the suffix (main: run + '-s55-' + feature), the program does not.
    assert TOOL['program_feature'](feature) == kind


LOGIN = runpy.run_path(str(Path(__file__).resolve().parents[2] / 'deploy/release-tools/build52-quick-translation.py'))[
    'login'].__globals__['LOGIN']


def old_translation_subjects(raw):
    """configured_translation_subjects as it was before #2565 (88b01d6b^, deploy/hk/plugin_roster.py:30-44): one
    argument; beyond G2C@01-99 only the two fixed translation subjects, by digest."""
    subjects = json.loads(raw)
    expected = frozenset(generate_plugin_subjects())
    if type(subjects) is not list or any(type(subject) is not str for subject in subjects):
        raise ValueError('exact_internal_translation_roster_required')
    supplied = frozenset(subjects)
    extra = supplied - expected
    if (len(subjects) != len(supplied) or not expected <= supplied or
            extra and (len(extra) != 2 or
                       sha256(compact(sorted(extra))).hexdigest() != EXTRA_TRANSLATION_SUBJECTS_SHA256)):
        raise ValueError('exact_internal_translation_roster_required')
    return supplied


def roster_check(code, environ, monkeypatch, hide_pool=False):
    """Runs the rewritten LOGIN's roster lines (its plug-in imports and the roster line) against `environ`."""
    lines = code.splitlines()
    start = lines.index('from deploy.hk.plugin_roster import configured_translation_subjects')
    block = '\n'.join(lines[start:start + 5])
    roster = next(line.strip() for line in lines if line.strip().startswith('roster=configured_translation_subjects('))
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    namespace = dict(os=__import__('os'), TRANSLATION_INTERNAL_SUBJECTS='CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON')
    if hide_pool:   # an image without #2565: no formal_pool, and the one-argument check (review P2-1)
        import deploy.hk.plugin_roster as module
        monkeypatch.delattr(module, 'formal_pool', raising=False)
        monkeypatch.setattr(module, 'configured_translation_subjects', old_translation_subjects)
    exec(block, namespace)
    exec(roster, namespace)
    return namespace['roster']


POOL = ['m4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-demo-bbbbbbbbbbbb']


def test_login_admits_a_translation_roster_that_holds_pool_subjects(monkeypatch):
    # #2611 review P1-1: after `s-signin-pool-roster.py plugins` the translation roster holds pool subjects too.
    code = TOOL['login_code'](LOGIN)
    roster = sorted(generate_plugin_subjects()) + POOL
    environ = dict(CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON=json.dumps(roster),
                   CJ_SIGNIN_POOL_SUBJECTS_JSON=json.dumps(POOL))
    assert roster_check(code, environ, monkeypatch) == frozenset(roster)
    with pytest.raises(ValueError):   # the unpatched check refuses the same roster
        configured_translation_subjects(json.dumps(roster))


def test_login_without_formal_pool_keeps_the_old_check(monkeypatch):
    code = TOOL['login_code'](LOGIN)
    roster = sorted(generate_plugin_subjects())
    environ = dict(CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON=json.dumps(roster))
    assert roster_check(code, environ, monkeypatch, hide_pool=True) == frozenset(roster)
    with pytest.raises(ValueError):
        roster_check(code, dict(CJ_TRANSLATION_INTERNAL_SUBJECTS_JSON=json.dumps(roster + POOL)), monkeypatch,
                     hide_pool=True)


def test_login_code_also_asks_for_consent_and_is_valid_python():
    code = TOOL['login_code'](LOGIN)
    compile(code, 'login', 'exec')
    assert "invite_code=packet['code'], consent=True))" in code and 'configured_plugin_subjects' not in code
