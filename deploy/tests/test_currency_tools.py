from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import threading
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from cj_api.currency_tools import CurrencyRates, IN_FLIGHT_LEASE, PENDING_PREFIX, RETRY_COOLDOWN, ROUTE, register_currency_route
from cj_api.plugin_tools import PluginCalls, PluginError
from cj_auth.interfaces import AdmissionDecision, AdmissionReason, AdmissionStatus
from deploy.hk.currency_runtime import configured_reference_subjects
from deploy.hk.plugin_roster import generate_plugin_subjects


FEED = b'''<Envelope xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
<Cube><Cube time="2026-11-23"><Cube currency="CNY" rate="8.2157"/>
<Cube currency="USD" rate="1.1823"/></Cube></Cube></Envelope>'''
REQUEST = {'version': 'CURRENCY.1'}


def client(path, fetch, clock, *, enabled=True):
    app = FastAPI()
    principal = SimpleNamespace(issuer='issuer', subject='internal')
    admitted = AdmissionDecision(AdmissionStatus.ALLOWED, AdmissionReason.ACCEPTED, principal)
    denied = AdmissionDecision(AdmissionStatus.DENIED, AdmissionReason.NOT_INVITED)
    checker = SimpleNamespace(check=lambda value: admitted if value == 'known' else denied)
    path.touch(mode=0o600, exist_ok=True)
    currency = CurrencyRates(path, fetch=fetch, clock=clock) if enabled else None
    register_currency_route(app, currency=currency, checker=checker, internal={'internal'},
                            calls=PluginCalls(path, require_existing=True))
    return TestClient(app, headers={'Authorization': 'Bearer known'})


def test_currency_reuses_the_reference_snapshot_on_restart_and_reports_the_ecb_date(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)

    def fetch():
        calls.append(now)
        return FEED

    expected = dict(version='CURRENCY.1', source='ECB', base='EUR', date='2026-11-23',
                    rates={'EUR': '1', 'CNY': '8.2157', 'USD': '1.1823'})
    with client(path, fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).json() == expected
    with client(path, fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).json() == expected
        assert len(calls) == 1
        now += timedelta(days=1)
        assert app.post(ROUTE, json=REQUEST).json() == expected
        assert len(calls) == 2


def test_invalid_provider_result_consumes_only_one_daily_fetch_and_does_not_return_stale_data(tmp_path):
    calls = []
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)

    def fetch():
        calls.append(now)
        if len(calls) == 1:
            return FEED
        raise PluginError(502, 'supplier_unavailable')

    with client(tmp_path / 'rates.sqlite', fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).status_code == 200
        now += timedelta(days=1)
        assert app.post(ROUTE, json=REQUEST).status_code == 502
        assert app.post(ROUTE, json=REQUEST).status_code == 503
        assert len(calls) == 2


def test_disabled_uninvited_and_invalid_requests_never_send_to_ecb(tmp_path):
    def unused():
        raise AssertionError('outbound request should not run')

    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    path = tmp_path / 'rates.sqlite'
    with client(path, unused, lambda: now, enabled=False) as app:
        assert app.post(ROUTE, json=REQUEST).json() == {'error': 'not_enabled'}
    with client(path, unused, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST, headers={'Authorization': 'Bearer other'}).status_code == 403
        assert app.post(ROUTE, json=REQUEST | {'query': 'unexpected'}).status_code == 400


def test_currency_can_be_enabled_for_an_explicit_internal_subset():
    first, second, *_ = generate_plugin_subjects()
    assert configured_reference_subjects(json.dumps([first, second])) == {first, second}
    for roster in ([], [first, first], [first, 'outside-internal-roster']):
        with pytest.raises(ValueError):
            configured_reference_subjects(json.dumps(roster))


EXPECTED = dict(version='CURRENCY.1', source='ECB', base='EUR', date='2026-11-23',
                rates={'EUR': '1', 'CNY': '8.2157', 'USD': '1.1823'})


def _plugin_counts(path):
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute('SELECT operation, used FROM plugin_call').fetchall()
    return dict(rows)


def test_failed_fetch_recovers_after_cooldown_and_caches_snapshot_with_accurate_call_counts(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)

    def fetch():
        calls.append(now)
        if len(calls) == 1:
            raise PluginError(502, 'supplier_unavailable')
        return FEED

    with client(path, fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).status_code == 502
        assert app.post(ROUTE, json=REQUEST).status_code == 503
        now += RETRY_COOLDOWN - timedelta(seconds=1)
        assert app.post(ROUTE, json=REQUEST).status_code == 503
        assert len(calls) == 1

        now += timedelta(seconds=1)
        response = app.post(ROUTE, json=REQUEST)
        assert response.status_code == 200
        assert response.json() == EXPECTED
        assert len(calls) == 2

        now += timedelta(minutes=1)
        response = app.post(ROUTE, json=REQUEST)
        assert response.status_code == 200
        assert response.json() == EXPECTED
        assert len(calls) == 2

    assert _plugin_counts(path) == {ROUTE: 5, 'ecb:daily_reference': 2}
    with closing(sqlite3.connect(path)) as db:
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        columns = [row[1] for row in db.execute('PRAGMA table_info(ecb_rates)').fetchall()]
    assert tables == {'ecb_rates', 'plugin_call'}
    assert columns == ['window', 'snapshot']


@pytest.mark.parametrize('failure,expected_status', [
    (PluginError(504, 'supplier_timeout'), 504),
    (b'<broken/>', 502),
    (RuntimeError('boom'), None),
])
def test_timeout_invalid_xml_and_unexpected_error_cool_down_and_recover(tmp_path, failure, expected_status):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)

    def fetch():
        calls.append(now)
        if len(calls) == 1:
            if isinstance(failure, BaseException):
                raise failure
            return failure
        return FEED

    if expected_status is None:
        path.touch(mode=0o600)
        currency = CurrencyRates(path, fetch=fetch, clock=lambda: now)
        reserves = []
        with pytest.raises(RuntimeError, match='boom'):
            currency.rates(None, lambda op, limit: reserves.append((op, limit)))
        with pytest.raises(PluginError) as exc:
            currency.rates(None, lambda op, limit: reserves.append((op, limit)))
        assert exc.value.status == 503
        now += RETRY_COOLDOWN
        assert currency.rates(None, lambda op, limit: reserves.append((op, limit))) == EXPECTED
        assert currency.rates(None, lambda op, limit: reserves.append((op, limit))) == EXPECTED
        assert len(calls) == 2
        assert reserves == [('ecb:daily_reference', None)] * 2
        return

    with client(path, fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).status_code == expected_status
        assert app.post(ROUTE, json=REQUEST).status_code == 503
        now += RETRY_COOLDOWN
        assert app.post(ROUTE, json=REQUEST).json() == EXPECTED
        assert app.post(ROUTE, json=REQUEST).json() == EXPECTED
    assert len(calls) == 2
    assert _plugin_counts(path) == {ROUTE: 4, 'ecb:daily_reference': 2}


def test_legacy_null_row_recovers_without_waiting_for_next_window(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE ecb_rates (window TEXT PRIMARY KEY, snapshot TEXT)')
        db.execute('INSERT INTO ecb_rates VALUES (?, NULL)', ('2026-11-23',))
    path.chmod(0o600)

    def fetch():
        calls.append(now)
        return FEED

    with client(path, fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).json() == EXPECTED
        assert app.post(ROUTE, json=REQUEST).json() == EXPECTED
    assert len(calls) == 1
    assert _plugin_counts(path) == {ROUTE: 2, 'ecb:daily_reference': 1}


def test_concurrent_requests_fetch_once_and_block_others_during_inflight_and_cooldown(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    entered = threading.Event()
    release = threading.Event()
    reserves = []
    lock = threading.Lock()
    results = {}

    def fetch():
        with lock:
            calls.append(now)
            attempt = len(calls)
        entered.set()
        release.wait(timeout=5)
        if attempt == 1:
            raise PluginError(502, 'supplier_unavailable')
        return FEED

    path.touch(mode=0o600)
    currency = CurrencyRates(path, fetch=fetch, clock=lambda: now)

    def call(name):
        try:
            results[name] = ('ok', currency.rates(None, lambda op, limit: reserves.append((op, limit))))
        except PluginError as error:
            results[name] = ('err', error.status)

    first = threading.Thread(target=call, args=('first',))
    first.start()
    assert entered.wait(timeout=5)
    call('during_first_inflight')
    assert results['during_first_inflight'] == ('err', 503)
    release.set()
    first.join(timeout=5)
    assert results['first'] == ('err', 502)
    assert len(calls) == 1

    # Race right after cooldown expires: only one caller claims the retry slot.
    now += RETRY_COOLDOWN
    entered.clear()
    release.clear()
    retry_winner = threading.Thread(target=call, args=('retry_winner',))
    retry_winner.start()
    assert entered.wait(timeout=5)
    call('during_retry_inflight')
    assert results['during_retry_inflight'] == ('err', 503)
    release.set()
    retry_winner.join(timeout=5)
    assert results['retry_winner'] == ('ok', EXPECTED)
    assert len(calls) == 2
    assert reserves == [('ecb:daily_reference', None)] * 2


def test_expired_inflight_lease_recovers_and_stale_worker_cannot_clobber_winner(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    stale_entered = threading.Event()
    stale_release = threading.Event()
    reserves = []
    results = {}

    def fetch():
        calls.append(now)
        if len(calls) == 1:
            stale_entered.set()
            stale_release.wait(timeout=5)
            raise PluginError(502, 'supplier_unavailable')
        return FEED

    path.touch(mode=0o600)
    currency = CurrencyRates(path, fetch=fetch, clock=lambda: now)

    def run_stale():
        try:
            currency.rates(None, lambda op, limit: reserves.append((op, limit)))
        except PluginError as error:
            results['stale'] = error.status

    stale = threading.Thread(target=run_stale)
    stale.start()
    assert stale_entered.wait(timeout=5)

    now += IN_FLIGHT_LEASE
    assert currency.rates(None, lambda op, limit: reserves.append((op, limit))) == EXPECTED

    stale_release.set()
    stale.join(timeout=5)
    assert results['stale'] == 502
    assert currency.rates(None, lambda op, limit: reserves.append((op, limit))) == EXPECTED
    assert len(calls) == 2
    assert reserves == [('ecb:daily_reference', None)] * 2


def test_reserve_failure_releases_claim_without_cooldown(tmp_path):
    calls = []
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    attempts = 0

    def reserve(op, limit):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PluginError(401, 'sign_in_required')

    def fetch():
        calls.append(now)
        return FEED

    path.touch(mode=0o600)
    currency = CurrencyRates(path, fetch=fetch, clock=lambda: now)
    with pytest.raises(PluginError) as exc:
        currency.rates(None, reserve)
    assert exc.value.status == 401
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT window, snapshot FROM ecb_rates').fetchall() == []
    assert currency.rates(None, reserve) == EXPECTED
    assert len(calls) == 1


@pytest.mark.parametrize('stored', [
    f'{PENDING_PREFIX}bad',
    f'{PENDING_PREFIX}nan:abc',
    f'{PENDING_PREFIX}123:',
    'retry:inf',
    'corrupt',
])
def test_malformed_state_fails_closed_without_fetching(tmp_path, stored):
    path = tmp_path / 'rates.sqlite'
    now = datetime(2026, 11, 23, 18, tzinfo=timezone.utc)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE ecb_rates (window TEXT PRIMARY KEY, snapshot TEXT)')
        db.execute('INSERT INTO ecb_rates VALUES (?, ?)', ('2026-11-23', stored))
    path.chmod(0o600)

    def unused():
        raise AssertionError('outbound request should not run')

    with client(path, unused, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).status_code == 503


def test_new_frankfurt_window_fetches_immediately_even_if_previous_window_is_in_cooldown(tmp_path):
    berlin = ZoneInfo('Europe/Berlin')
    now = datetime(2026, 11, 24, 16, 58, tzinfo=berlin)
    calls = []

    def fetch():
        calls.append(now)
        if len(calls) == 1:
            raise PluginError(502, 'supplier_unavailable')
        return FEED

    with client(tmp_path / 'rates.sqlite', fetch, lambda: now) as app:
        assert app.post(ROUTE, json=REQUEST).status_code == 502
        now = datetime(2026, 11, 24, 17, 0, tzinfo=berlin)
        assert app.post(ROUTE, json=REQUEST).json() == EXPECTED
    assert len(calls) == 2
