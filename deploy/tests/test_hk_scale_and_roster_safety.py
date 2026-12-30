"""B110-1 (#I06): HK LISTEN/NOTIFY adaptive backoff, 2C8G/4C16G resource profiles, hot-switch separation, and CJ_ACCOUNT_ROSTER_ENABLED safety gate."""
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg
import pytest

from deploy.hk import (
    account_roster_safety,
    configuration,
    delivery_listener as dl,
    entrypoint,
    formal_signin,
    hot_switches,
    resource_profiles,
)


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


def test_untrusted_listener_never_escalates_adaptive_backoff_preserving_worker_before_api_invariant():
    """[P1-1] Starting Worker before API (zero NOTIFY received yet) MUST keep paced `pause` waits
    and NEVER escalate to 300s, even after healthy_listening() becomes True."""
    clock = _Clock()
    ln = dl.DeliveryListener(
        {'host': '/run/g2c-pg'},
        connect=lambda **kw: _Session([], clock),
        clock=clock,
        alert=lambda: None,
        listening=lambda: None,
        reconnect_backoff=True,
        trusted_seconds=dl.ADAPTIVE_TRUSTED_SECONDS,
    )
    assert ln.ensure() == 'fresh'
    schedule = dl.ExponentialBackoff(base=5, maximum=300)

    # Even over 5 consecutive quiet passes without a NOTIFY, healthy_listening() is True
    # but trusted() is False -> every pass waits strictly `pause` (2s) and never advances schedule!
    for _ in range(5):
        before = clock.now
        out = dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule)
        assert out == 'fallback'
        assert clock.now - before == pytest.approx(2.0)
        assert ln.healthy_listening() is True
        assert ln.trusted() is False
        assert schedule.current == 5
        assert schedule.steps == 0


def test_trusted_quiet_hour_listen_notify_exponential_fallback_and_reconnect_reset():
    """Once a real NOTIFY proves the API side is sending (`trusted()` is True), quiet passes
    back off exponentially (5->10->20->40->80->160->300s), keeping heartbeats <15s apart;
    disconnect/reconnect immediately clears trust so the new session never stalls at 300s."""
    clock = _Clock()
    sessions = []

    def _connect(**kw):
        s = _Session([], clock)
        sessions.append(s)
        return s

    ln = dl.DeliveryListener(
        {'host': '/run/g2c-pg'},
        connect=_connect,
        clock=clock,
        alert=lambda: None,
        listening=lambda: None,
        reconnect_backoff=True,
        trusted_seconds=dl.ADAPTIVE_TRUSTED_SECONDS,
    )
    assert ln.ensure() == 'fresh'
    schedule = dl.ExponentialBackoff(base=5, maximum=300)
    emitted = []
    metrics = dl.IdleScanMetrics(clock=clock, interval=300, emit=lambda *a: emitted.append(a))

    # Prove NOTIFY delivery first -> trusted() becomes True!
    ln.connection.script = [1]
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule, metrics=metrics) == 'notified'
    assert ln.trusted() is True
    assert schedule.current == 5

    beats = []
    scans = 0
    # Over the trusted quiet window (3500s < 3600s), exponential fallback executes <=17 scans (vs 1,750).
    while clock.now < 3500.0:
        outcome = dl.idle_wait(
            ln, 2,
            beat=lambda: beats.append(clock.now),
            stop=lambda: False,
            clock=clock,
            fallback_schedule=schedule,
            metrics=metrics,
        )
        assert outcome == 'fallback'
        scans += 1
    assert scans <= 17, f'expected <=17 quiet scans while trusted, got {scans}'
    assert beats
    max_beat_gap = max(b - a for a, b in zip([0.0] + beats, beats))
    assert max_beat_gap <= dl.SLICE_SECONDS + 1e-6 < 15.0
    assert 1 <= len(emitted) <= 13

    # Past ADAPTIVE_TRUSTED_SECONDS without a NOTIFY: trust expires and wait reverts to paced `pause` (2s)!
    clock.now = dl.ADAPTIVE_TRUSTED_SECONDS + 10.0
    assert ln.trusted() is False
    before = clock.now
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule) == 'fallback'
    assert clock.now - before == pytest.approx(2.0)
    assert schedule.current == 5

    # A fresh NOTIFY re-establishes trust and wakes immediately.
    ln.connection.script = [1]
    before = clock.now
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule, metrics=metrics) == 'notified'
    assert clock.now == before
    assert ln.trusted() is True

    # Disconnect drops trust immediately!
    ln.connection.script = ['error']
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, fallback_schedule=schedule) == 'failed'
    assert ln.trusted() is False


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
    expected_delays = [1, 2, 4, 8]
    for delay in expected_delays:
        assert ln.ensure() == 'down'
        assert ln._retry_at == pytest.approx(clock.now + delay)
        slept = []
        assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
        assert slept == [2]
        clock.now += delay
    assert len(alerts) == 1
    assert len(attempts) == 4

    assert ln.ensure() == 'fresh'
    assert ln.reconnect_count == 1
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fallback'
    assert len(listening) == 1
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
        captured.append((listener._reconnect_backoff is not None, listener._trusted_seconds, fallback_schedule, metrics))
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
    has_reconnect_bo, trusted_s, sched, metrics = captured[0]
    assert has_reconnect_bo is True
    assert trusted_s == dl.ADAPTIVE_TRUSTED_SECONDS
    assert isinstance(sched, dl.ExponentialBackoff)
    assert isinstance(metrics, dl.IdleScanMetrics)


def test_new_b110_switches_registered_in_configuration_and_hot_switches():
    """[P0-7] CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF, CJ_WORKER_DB_SESSION_REUSE, and CJ_HK_PG_PROFILE
    are formally registered and hot-switch validated."""
    for name in ('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF', 'CJ_WORKER_DB_SESSION_REUSE'):
        assert name in configuration.PERF_SWITCHES_WORKER
        assert name in configuration.COMMON_ENV_NAMES
        assert name in hot_switches.HOT['worker']
        assert name not in hot_switches.HOT['api']
        assert hot_switches.valid_value(name, '0')
        assert hot_switches.valid_value(name, '1')
        assert not hot_switches.valid_value(name, 'true')
    assert 'CJ_HK_PG_PROFILE' in configuration.COMMON_ENV_NAMES
    assert set(hot_switches.VALUE_VALIDATORS) == hot_switches.KNOWN


@pytest.mark.parametrize('profile_name', ['2c8g', '4c16g'])
def test_hk_resource_profiles_overlays_s01_budget_oom_guard_and_hot_switch_compat(profile_name, tmp_path):
    """[P0-7 + P1-3] Verify overlays pass validation, enforce PG17 shared_buffers<=25% + shm_size,
    include full S01 DB connection budget, and NEVER conflict with CJ_HOT_SWITCHES=1."""
    report = resource_profiles.validate_profile_overlay(profile_name)
    assert report['status'] == 'OK'
    assert report['total_container_mem_mb'] <= int(report['host_ram_mb'] * 0.80)
    assert report['total_db_connections'] <= report['pg_max_connections']
    profile = resource_profiles.get_profile(profile_name)
    assert profile.pg.shared_buffers_mb <= int(profile.postgres.mem_mb * 0.25)
    assert profile.postgres_shm_size_mb >= profile.pg.shared_buffers_mb + 128

    cmd = resource_profiles.compose_command(profile_name)
    assert cmd[:4] == ['docker', 'compose', '--env-file', 'compose.env']
    assert f'deploy/hk/compose.profile-{profile_name}.yaml' in cmd

    if profile_name == '2c8g':
        assert report['effective_worker_concurrency'] == 4
        assert report['pg_max_connections'] == 150
        # S01 with honest real peak 6/scope (worker_pool=24): (1+1)*8 + 24 + 4 + 1 + 2 + 1 + 15 = 63
        assert report['total_db_connections'] == 63
        assert report['pg_shared_buffers_mb'] == 384
        assert report['postgres_shm_size_mb'] == 512
    else:
        assert report['effective_worker_concurrency'] == 16
        assert report['pg_max_connections'] == 250
        # S01 with honest real peak 6/scope (worker_pool=96): (2+1)*16 + 96 + 16 + 1 + 2 + 1 + 25 = 189
        assert report['total_db_connections'] == 189
        assert report['pg_shared_buffers_mb'] == 1024
        assert report['postgres_shm_size_mb'] == 1536
    assert profile.worker_pool_size >= profile.worker_scope_concurrency * profile.session_reuse_peak_connections

    # Prove overlay compose environments coexist cleanly with CJ_HOT_SWITCHES=1 switches.env!
    parsed = resource_profiles.parse_overlay_services(
        (resource_profiles.HK_DIR / profile.compose_overlay).read_text(encoding='utf-8')
    )
    switches_file = tmp_path / 'switches.env'
    recommended = resource_profiles.recommended_hot_switches(profile_name)
    switches_file.write_text(''.join(f'{k}={v}\n' for k, v in sorted(recommended.items())), encoding='utf-8')
    switches_file.chmod(0o600)

    for role in ('api', 'worker'):
        compose_env = dict(parsed[role]['environment'])
        assert not (set(compose_env) & hot_switches.KNOWN)
        checked = hot_switches.check(role, path=switches_file, environ=compose_env)
        assert checked


def test_local_postgres_pg_profile_tuning_args_opt_in_and_fail_closed(monkeypatch):
    monkeypatch.delenv(resource_profiles.PG_PROFILE_ENV, raising=False)
    assert resource_profiles.active_pg_tuning_args() == ()

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '2c8g')
    args_2c = resource_profiles.active_pg_tuning_args()
    assert 'max_connections=150' in args_2c and 'shared_buffers=384MB' in args_2c

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '4c16g')
    args_4c = resource_profiles.active_pg_tuning_args()
    assert 'max_connections=250' in args_4c and 'shared_buffers=1024MB' in args_4c

    monkeypatch.setenv(resource_profiles.PG_PROFILE_ENV, '99c999g')
    with pytest.raises(ValueError, match='unknown_hk_resource_profile'):
        resource_profiles.active_pg_tuning_args()


def test_jt_workbench_mem_limit_512m_and_cohosted_host_budget(tmp_path):
    """Audit #10 / §5.2-5.3: jt-workbench mem_limit >= 512m and co-hosted 2C8G/4C16G budgets stay <= 80% RAM."""
    wb_compose = resource_profiles.HK_DIR / 'jt-workbench' / 'compose.yaml'
    assert resource_profiles.parse_jt_workbench_mem_mb(wb_compose) == 512

    report_2c = resource_profiles.validate_profile_overlay('2c8g')
    assert report_2c['jt_workbench_mem_mb'] == 512
    assert report_2c['total_cohosted_mem_mb'] == 4288 + 512 == 4800
    assert report_2c['total_cohosted_mem_mb'] <= int(8192 * 0.80)
    assert report_2c['ram_headroom_mb'] == 8192 - 4800

    report_4c = resource_profiles.validate_profile_overlay('4c16g')
    assert report_4c['jt_workbench_mem_mb'] == 512
    assert report_4c['total_cohosted_mem_mb'] == 8448 + 512 == 8960
    assert report_4c['total_cohosted_mem_mb'] <= int(16384 * 0.80)
    assert report_4c['ram_headroom_mb'] == 16384 - 8960

    # Fail-closed guard: regressing jt-workbench back to 256m is rejected.
    hk_low = tmp_path / 'hk_low'
    (hk_low / 'jt-workbench').mkdir(parents=True)
    (hk_low / 'compose.profile-2c8g.yaml').write_text(
        (resource_profiles.HK_DIR / 'compose.profile-2c8g.yaml').read_text(encoding='utf-8'),
        encoding='utf-8',
    )
    (hk_low / 'jt-workbench' / 'compose.yaml').write_text(
        wb_compose.read_text(encoding='utf-8').replace('mem_limit: 512m', 'mem_limit: 256m'),
        encoding='utf-8',
    )
    with pytest.raises(ValueError, match='jt_workbench_mem_below_oom_floor'):
        resource_profiles.validate_profile_overlay('2c8g', hk_dir=hk_low)

    # Fail-closed guard: excessive jt-workbench allocation pushing 2C8G over 80% host RAM is rejected.
    (hk_low / 'jt-workbench' / 'compose.yaml').write_text(
        wb_compose.read_text(encoding='utf-8').replace('mem_limit: 512m', 'mem_limit: 4096m'),
        encoding='utf-8',
    )
    with pytest.raises(ValueError, match='cohosted_container_ram_exceeds_80pct_host_budget'):
        resource_profiles.validate_profile_overlay('2c8g', hk_dir=hk_low)


def _safe_roster_env(profile_name='2c8g'):
    p = resource_profiles.get_profile(profile_name)
    return {
        'CJ_ACCOUNT_ROSTER_ENABLED': 'on',
        'CJ_BETA_DB_TARGET': 'hk-local',
        formal_signin.DATABASE_ENV: 'postgresql://cj_signin_worker:fixture@/postgres?host=/run/g2c-pg&port=5432&sslmode=disable',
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


def test_account_roster_safety_uses_exact_formal_signin_database_env():
    """[P0-6] Verify SIGNIN_WORKER_URI_ENV matches formal_signin.DATABASE_ENV (`CJ_SIGNIN_WORKER_URI`)."""
    assert account_roster_safety.SIGNIN_WORKER_URI_ENV == formal_signin.DATABASE_ENV == 'CJ_SIGNIN_WORKER_URI'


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

    # 2. Schema < 81 or unsealed intermediate chain version (82, 83) blocked
    for ver in (80, 82, 83):
        r = account_roster_safety.assess_account_roster_safety(base, schema_version=ver, signed_anchor_versions={81, ver})
        assert not r.safe and 'schema_0081_ready' in r.blockers

    # 3. Missing CJ_SIGNIN_WORKER_URI (and wrong legacy name CJ_SIGNIN_WORKER_DB_URI) blocked
    no_uri = dict(base)
    no_uri.pop('CJ_SIGNIN_WORKER_URI')
    no_uri['CJ_SIGNIN_WORKER_DB_URI'] = 'postgresql://wrong-key@/postgres'
    r = account_roster_safety.assess_account_roster_safety(no_uri, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'signin_worker_uri_present' in r.blockers

    # 4. Missing anti-empty-polling guard blocked
    no_notify = dict(base, CJ_WORKER_DELIVERY_NOTIFY='0')
    r = account_roster_safety.assess_account_roster_safety(no_notify, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'anti_empty_polling_guard' in r.blockers

    # 5. Missing single-turn DB session reuse blocked
    no_reuse = dict(base, CJ_WORKER_DB_SESSION_REUSE='0')
    r = account_roster_safety.assess_account_roster_safety(no_reuse, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'db_pool_and_session_reuse' in r.blockers

    # 6. Pool exceeding PG max_connections OR under-provisioned below real_peak*concurrency blocked
    oversub = dict(base, CJ_BETA_DB_POOL_SIZE_WORKER='120')
    r = account_roster_safety.assess_account_roster_safety(oversub, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'db_pool_and_session_reuse' in r.blockers

    underprov = dict(base, CJ_BETA_DB_POOL_SIZE_WORKER='16', CJ_WORKER_SCOPE_CONCURRENCY='4')
    r = account_roster_safety.assess_account_roster_safety(underprov, schema_version=84, signed_anchor_versions={81, 84})
    assert not r.safe and 'db_pool_and_session_reuse' in r.blockers

    # 7. Switch off or malformed blocked
    for bad_val in ('off', 'true'):
        r = account_roster_safety.assess_account_roster_safety(
            dict(base, CJ_ACCOUNT_ROSTER_ENABLED=bad_val), schema_version=84, signed_anchor_versions={81, 84}
        )
        assert not r.safe
