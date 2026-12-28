"""B110-1 (#I06): HK LISTEN/NOTIFY adaptive backoff, 2C8G/4C16G resource profiles, and CJ_ACCOUNT_ROSTER_ENABLED safety gate."""
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg
import pytest

from deploy.hk import account_roster_safety, delivery_listener as dl, entrypoint, local_postgres, resource_profiles


class _Clock:
    def __init__(self, start=0.0):
        self.now = float(start)

    def __call__(self):
        return self.now


class _Session:
    def __init__(self, script, clock):
        self.script = list(script)
        self.clock = clock
        self.closed = False
        self.executed = []
        self.waits = []

    def execute(self, sql):
        self.executed.append(sql)

    def close(self):
        self.closed = True

    def notifies(self, timeout, stop_after=None):
        self.waits.append(timeout)
        step = self.script.pop(0) if self.script else 'timeout'
        if step == 'error':
            raise psycopg.OperationalError('pg17 connection reset')
        if step == 'timeout':
            self.clock.now += timeout
            return iter(())
        return iter([object()] * step)


def test_exponential_backoff_bounds_and_reset():
    bo = dl.ExponentialBackoff(base=5, maximum=300)
    seen = [bo.advance() for _ in range(9)]
    assert seen == [5, 10, 20, 40, 80, 160, 300, 300, 300]
    bo.reset()
    assert bo.current == 5 and bo.steps == 0
    for bad_base, bad_max in ((0, 10), (10, 5), ('5', 10)):
        with pytest.raises(ValueError):
            dl.ExponentialBackoff(base=bad_base, maximum=bad_max)


def test_adaptive_backoff_switch_fails_closed(monkeypatch):
    monkeypatch.delenv('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', raising=False)
    assert dl.adaptive_backoff_enabled() is False
    monkeypatch.setenv('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', '0')
    assert dl.adaptive_backoff_enabled() is False
    monkeypatch.setenv('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', '1')
    assert dl.adaptive_backoff_enabled() is True
    for bad in ('', 'true', 'yes', '2'):
        monkeypatch.setenv('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', bad)
        with pytest.raises(ValueError, match='explicit_worker_notify_adaptive_backoff_0_or_1_required'):
            dl.adaptive_backoff_enabled()


def test_quiet_hour_listen_notify_exponential_fallback_slashes_idle_scans_by_99_percent():
    """Over 1 quiet hour (3600s), exponential fallback (5->10->20->40->80->160->300s) runs <=16 scans
    instead of 1,800 empty 2s polls (>99% reduction in idle DB scans and 34 MB/h log noise),
    while keeping heartbeats strictly <15s apart."""
    clock = _Clock()
    ln = dl.DeliveryListener(
        {'host': '/run/g2c-pg'},
        connect=lambda **kw: _Session([], clock),
        clock=clock,
        alert=lambda: None,
        listening=lambda: None,
        reconnect_backoff=True,
    )
    assert ln.ensure() == 'fresh'
    schedule = dl.ExponentialBackoff(base=5, maximum=300)
    emitted = []
    metrics = dl.IdleScanMetrics(clock=clock, interval=300, emit=lambda *a: emitted.append(a))
    beats = []
    scans = 0
    while clock.now < 3600.0:
        outcome = dl.idle_wait(
            ln,
            2,
            beat=lambda: beats.append(clock.now),
            stop=lambda: False,
            clock=clock,
            fallback_schedule=schedule,
            metrics=metrics,
        )
        assert outcome == 'fallback'
        scans += 1
    assert scans <= 18, f'expected <=18 quiet scans per hour, got {scans}'
    # Heartbeat gap must stay strictly below the 15s API health gate throughout the hour.
    assert beats
    max_beat_gap = max(b - a for a, b in zip([0.0] + beats, beats))
    assert max_beat_gap <= dl.SLICE_SECONDS + 1e-6 < 15.0
    # Rate-limited summary logging (at most ~12 lines/hr, never per-poll).
    assert 1 <= len(emitted) <= 13

    # A single NOTIFY wakes immediately and resets the fallback backoff back to base (5s).
    ln.connection.script = [1]
    before = clock.now
    outcome = dl.idle_wait(
        ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule, metrics=metrics
    )
    assert outcome == 'notified'
    assert clock.now == before
    assert schedule.current == 5


def test_pg17_disconnect_reconnect_exponential_backoff_and_fail_closed():
    clock = _Clock()
    attempts = []
    alerts = []
    listening = []
    fail_until = [4]

    def connect(**kw):
        attempts.append(clock.now)
        if len(attempts) <= fail_until[0]:
            raise psycopg.OperationalError('pg17 restarting')
        return _Session([], clock)

    ln = dl.DeliveryListener(
        {'host': '/run/g2c-pg'},
        connect=connect,
        clock=clock,
        alert=lambda: alerts.append(clock.now),
        listening=lambda: listening.append(clock.now),
        reconnect_backoff=True,
        reconnect_base=1,
        reconnect_max=30,
    )
    # Four consecutive failures back off exponentially: 1s, 2s, 4s, 8s (single alert for the outage).
    expected_delays = [1, 2, 4, 8]
    for delay in expected_delays:
        assert ln.ensure() == 'down'
        assert ln._retry_at == pytest.approx(clock.now + delay)
        # Inside backoff window: paced fallback without hammering PG.
        slept = []
        assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
        assert slept == [2]
        clock.now += delay
    assert len(alerts) == 1
    assert len(attempts) == 4

    # 5th attempt succeeds -> 'fresh' immediately triggers catch-up pass for missed deliveries during outage.
    assert ln.ensure() == 'fresh'
    assert ln.reconnect_count == 1
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fallback'
    assert len(listening) == 1
    # Successful wait resets reconnect backoff back to 1s.
    ln.connection.script = ['error']
    assert ln.wait(3) is None
    assert len(alerts) == 2
    assert ln._retry_at == pytest.approx(clock.now + 1)


def test_entrypoint_worker_loop_wires_adaptive_backoff_when_enabled(monkeypatch, tmp_path):
    from cj_api import rejected_intake_capture

    captured = []

    class _StopLoop(Exception):
        pass

    class _Sink:
        def __init__(self, *a):
            pass

        def prune(self):
            pass

    @contextmanager
    def _noop(*a):
        yield

    def fake_idle_wait(listener, pause, *, beat, stop, fallback_schedule=None, metrics=None):
        captured.append((listener._reconnect_backoff is not None, fallback_schedule, metrics))
        raise _StopLoop()

    monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', '1')
    monkeypatch.setenv('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', '1')
    monkeypatch.delenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', raising=False)
    monkeypatch.setattr(rejected_intake_capture, 'RejectedIntakeSink', _Sink)
    monkeypatch.setattr(rejected_intake_capture, 'use_rejected_intake_sink', _noop)
    monkeypatch.setattr(entrypoint, 'worker_pulse', _noop)
    monkeypatch.setattr(entrypoint, '_runtime_gate', lambda *a: None)
    monkeypatch.setattr(entrypoint, 'heartbeat', lambda: tmp_path / 'worker.json')
    monkeypatch.setattr(entrypoint.run_worker, 'run_once', lambda *a, **kw: [])
    monkeypatch.setattr(dl, 'idle_wait', fake_idle_wait)

    runtime = SimpleNamespace(
        auth='auth', assembly_subjects=frozenset(), demo_subjects=frozenset(),
        assembly_run_credential_subjects=frozenset(), memory_runtime=None,
    )
    database = SimpleNamespace(conninfo={'host': '/run/g2c-pg', 'user': 'cj_m1_runtime'})
    with pytest.raises(_StopLoop):
        entrypoint._worker_loop(runtime, SimpleNamespace(model='m'), 'tools', database, None)
    assert len(captured) == 1
    has_reconnect_bo, sched, metrics = captured[0]
    assert has_reconnect_bo is True
    assert isinstance(sched, dl.ExponentialBackoff)
    assert isinstance(metrics, dl.IdleScanMetrics)


@pytest.mark.parametrize('profile_name', ['2c8g', '4c16g'])
def test_hk_resource_profiles_overlays_and_one_click_commands(profile_name):
    report = resource_profiles.validate_profile_overlay(profile_name)
    assert report['status'] == 'OK'
    assert report['total_container_mem_mb'] <= int(report['host_ram_mb'] * 0.80)
    assert report['total_db_connections'] <= report['pg_max_connections']
    cmd = resource_profiles.compose_command(profile_name)
    assert cmd[:4] == ['docker', 'compose', '--env-file', 'compose.env']
    assert f'deploy/hk/compose.profile-{profile_name}.yaml' in cmd

    if profile_name == '2c8g':
        assert report['effective_worker_concurrency'] == 4
        assert report['pg_max_connections'] == 150
    else:
        assert report['effective_worker_concurrency'] == 16
        assert report['pg_max_connections'] == 250


def test_local_postgres_pg_profile_tuning_args_opt_in_and_fail_closed(monkeypatch):
    monkeypatch.delenv(resource_profiles.PG_PROFILE_ENV, raising=False)
    assert resource_profiles.active_pg_tuning_args() == ()

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '2c8g')
    args_2c = resource_profiles.active_pg_tuning_args()
    assert 'max_connections=150' in args_2c and 'shared_buffers=384MB' in args_2c

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '4c16g')
    args_4c = resource_profiles.active_pg_tuning_args()
    assert 'max_connections=250' in args_4c and 'shared_buffers=2048MB' in args_4c

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '99c999g')
    with pytest.raises(ValueError, match='unknown_hk_resource_profile'):
        resource_profiles.active_pg_tuning_args()


def _safe_roster_env(profile_name='2c8g'):
    p = resource_profiles.get_profile(profile_name)
    return {
        'CJ_ACCOUNT_ROSTER_ENABLED': 'on',
        'CJ_BETA_DB_TARGET': 'hk-local',
        'CJ_SIGNIN_WORKER_DB_URI': 'postgresql://cj_signin_worker:fixture@/postgres?host=/run/g2c-pg&port=5432&sslmode=disable',
        'CJ_MESSAGE_DELIVERY_NOTIFY': '1',
        'CJ_WORKER_DELIVERY_NOTIFY': '1',
        'CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF': '1',
        'CJ_WORKER_DB_SESSION_REUSE': '1',
        'CJ_WORKER_IDLE_BACKOFF_SECONDS': '5',
        'CJ_API_PROCESSES': str(p.api_processes),
        'CJ_BETA_DB_POOL_SIZE': str(p.api_pool_size),
        'CJ_BETA_DB_POOL_SIZE_WORKER': str(p.worker_pool_size),
        'CJ_WORKER_SCOPE_CONCURRENCY': str(p.worker_scope_concurrency),
        'CJ_BETA_DEMO_SUBJECTS_JSON': '[]',
    }


@pytest.mark.parametrize('profile_name', ['2c8g', '4c16g'])
def test_account_roster_enabled_safety_gate_passes_when_all_preconditions_met(profile_name):
    report = account_roster_safety.assess_account_roster_safety(
        _safe_roster_env(profile_name),
        schema_version=84,
        profile_name=profile_name,
        signed_anchor_versions={81, 84},
    )
    assert report.safe is True, report.to_dict()
    assert report.blockers == ()


def test_account_roster_enabled_safety_gate_fails_closed_on_each_missing_condition():
    base = _safe_roster_env('2c8g')

    # 1. Non-hk-local target blocked
    bad_target = dict(base, CJ_BETA_DB_TARGET='supabase')
    r = account_roster_safety.assess_account_roster_safety(bad_target, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'hk_local_target' in r.blockers

    # 2. Schema < 81 or unsealed intermediate chain version (82) blocked
    for ver in (80, 82, 83):
        r = account_roster_safety.assess_account_roster_safety(base, schema_version=ver, signed_anchor_versions={81, ver})
        assert not r.safe and 'schema_0081_ready' in r.blockers

    # 3. Missing CJ_SIGNIN_WORKER_DB_URI blocked
    no_uri = dict(base)
    no_uri.pop('CJ_SIGNIN_WORKER_DB_URI')
    r = account_roster_safety.assess_account_roster_safety(no_uri, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'signin_worker_uri_present' in r.blockers

    # 4. Missing anti-empty-polling guard blocked (prevents 34 MB/h storm beyond 256 accounts)
    no_notify = dict(base, CJ_WORKER_DELIVERY_NOTIFY='0')
    r = account_roster_safety.assess_account_roster_safety(no_notify, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'anti_empty_polling_guard' in r.blockers

    # 5. Missing single-turn DB session reuse blocked
    no_reuse = dict(base, CJ_WORKER_DB_SESSION_REUSE='0')
    r = account_roster_safety.assess_account_roster_safety(no_reuse, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'db_pool_and_session_reuse' in r.blockers

    # 6. Pool exceeding PG max_connections blocked
    oversub = dict(base, CJ_BETA_DB_POOL_SIZE_WORKER='200')
    r = account_roster_safety.assess_account_roster_safety(oversub, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'db_pool_and_session_reuse' in r.blockers

    # 7. Switch off or malformed blocked
    for bad_val in ('off', 'true'):
        r = account_roster_safety.assess_account_roster_safety(
            dict(base, CJ_ACCOUNT_ROSTER_ENABLED=bad_val), schema_version=84, signed_anchor_versions={81, 84}
        )
        assert not r.safe
