#!/usr/bin/env python3
"""M5 Public Launch Pre-Launch Drill CLI (Issue #3653).

Runs three full-stack verification drills against an isolated private Unix-socket
PostgreSQL 17.11 cluster (full migrations 0001..0084, non-superuser `cj_m1_runtime`
and `cj_local_cleanup` roles, real RS256 `AdmissionChecker`, real FastAPI `/v2/turns`,
`PgV4TurnStore`, `V4ExecutionBridge`, `DualTrackPlanner`, `AccessLog`, `lio_log`):

  1. Stepped concurrency & PG 17.11 connection pool P95 stress (6 / 8 / 10 / 12 steps)
     with exact `time.monotonic_ns()` checkout/E2E/T_useful quantiles, 409 idempotency
     conflict accuracy, pool saturation 503 backpressure, and zero dirty GUC hygiene.
  2. Single-supplier fault injection (quota/arrears, timeout, HTTP 502 / stream drop)
     with zero silent double-billing, zero legacy planning fallback, preserved read/help/
     receipt/erasure capabilities, hot-switch one-click rollback/restore, S27.16 46/46
     pin verification, and `cj_v4_restore_fence_pin` integrity rehearsal.
  3. Cross-account RLS penetration (tiny `max_size=2` pool under high concurrency across
     v4 + legacy `cj_message_*`/`cj_trip_record` tables + rollback GUC hygiene), full
     structured log / error / stop-payload PII sentinel scan, and immediate memory
     erasure (`0044` non-UUID + `0083` + `cj_v4_cleanup_erase_roots` + Case #28 SAVED
     receipt preservation + `cj_v4_cleanup_purge_account` physical purge).

Cost guard: strictly local Unix-socket PG 17.11 + controlled stubs/fault injection ($0).
Never touches Hong Kong production host 47.83.147.176 or external paid APIs.
"""
from __future__ import annotations

import argparse
import atexit
from concurrent.futures import ThreadPoolExecutor
import contextlib
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
from typing import Any
import uuid

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
for extra in (
    str(ROOT),
    str(ROOT / 'scripts'),
    str(BACKEND),
    *(str(p) for p in sorted(BACKEND.iterdir()) if p.is_dir()),
):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from fastapi.testclient import TestClient  # noqa: E402
import psycopg  # noqa: E402
from psycopg_pool import ConnectionPool, PoolTimeout, TooManyRequests  # noqa: E402

import dev_auth  # noqa: E402
import migrate  # noqa: E402
import pg_suites  # noqa: E402

from cj_api import external_guard  # noqa: E402
from cj_api.app import create_app  # noqa: E402
from cj_api.lio_harness import failure as harness_failure  # noqa: E402
from cj_api.lio_v4 import (  # noqa: E402
    CommittedReceipt,
    DispatchChannel,
    DispatchDeniedError,
    DispatchSnapshot,
    ExtractEnqueueRef,
    ProvenanceClosure,
    ReceiptDisplayField,
    TargetMatchInventory,
)
from cj_api.lio_v4.execution_bridge import (  # noqa: E402
    PRESERVED_FAILURE_CAPABILITIES,
    V4_EXECUTION_VERSION,
    V4ExecutionBridge,
)
from cj_api.lio_v4.pg_store import (  # noqa: E402
    DecisionSlotInput,
    PgV4TurnStore,
    _reset_pooled_connection,
    coerce_v4_uuid,
    load_repo_storage_registry_sha256,
    v4_trip_scope_for,
)
from cj_api.lio_v4_geo import (  # noqa: E402
    CanonicalGeoRegistry,
    OfficialExclusiveNeutralityGate,
    PlanLegSpec,
    PlanNodeSpec,
    PlanProjectionRequest,
    validate_plan_projection,
)
from cj_api.lio_v4_planner import (  # noqa: E402
    AmapLookupError,
    AmapPoiLookupBatch,
    AmapPoiRecord,
    BudgetGateDeniedError,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    InMemoryMeteringBudgetGate,
    SupplierStreamBrokenError,
)
from cj_api.lio_v4_telemetry import complete_denominator_quantile_ms  # noqa: E402
from cj_api.lio_v4_turns import (  # noqa: E402
    DispatchBlockedError,
    FocusLegInput,
    FocusRefsInput,
    TurnCreateRequest,
    ViewGenerationInput,
)
from cj_api.local_account_admission_v2 import retired_for  # noqa: E402
from cj_api.local_app import AUDIENCE, ISSUER, KEY_ID, InvitedSubjects, LocalDatabase, scope_for  # noqa: E402
from cj_api.public_launch_guard import (  # noqa: E402
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GlobalDailyCostConfig,
)
from cj_auth.account_revocation import AccountRevocationAccess  # noqa: E402
from cj_auth.admission import AdmissionChecker  # noqa: E402
from cj_auth.jwt_adapter import JWTConfiguration, PyJWTVerifier, StaticPublicKeys, VerificationKey  # noqa: E402
from cj_trace import redact as trace_redact  # noqa: E402
from deploy.hk import access_log, hot_switches, lio_log, memory_erasure_recover_tool as recover_tool  # noqa: E402

# ---------------------------------------------------------------------------
# PII & Secret Sentinels (MUST appear 0 times in logs, error responses & stop payloads)
# ---------------------------------------------------------------------------

SENTINEL_EMAIL = 'alice.secret3653@example.com'
SENTINEL_PASSWORD = 'Passw0rd_M5_3653!Secret'
SENTINEL_PASSPORT = 'E98765432'
SENTINEL_ALLERGY = 'PEANUT_SECRET_ALLERGY_3653'
SENTINEL_HOTEL_ZH = '瑰丽酒店_SECRET_3653'
SENTINEL_DIVORCE_ZH = '离婚私密行程_3653'
SENTINEL_HOTEL_EN = 'Rosewood_Divorce_3653'
SENTINEL_API_KEY = 'sk-m5drill3653secretkeyabcdef123456'
SENTINEL_AMAP_KEY = 'AMAP_SECRET_KEY_3653_XYZ987'

EXACT_PII_SENTINELS: tuple[str, ...] = (
    SENTINEL_EMAIL,
    SENTINEL_PASSWORD,
    SENTINEL_PASSPORT,
    SENTINEL_ALLERGY,
    SENTINEL_HOTEL_ZH,
    SENTINEL_DIVORCE_ZH,
    SENTINEL_HOTEL_EN,
    SENTINEL_API_KEY,
    SENTINEL_AMAP_KEY,
)

REGEX_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('email_regex', re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}')),
    ('bearer_header_regex', re.compile(r'Bearer\s+[A-Za-z0-9._~+/-]{16,}')),
    ('bare_jwt_regex', re.compile(r'eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}')),
    ('api_key_regex', re.compile(r'sk-[A-Za-z0-9_-]{16,}')),
    ('passport_sentinel_regex', re.compile(r'\bE98765432\b')),
)

TIER1_CITIES: tuple[str, ...] = (
    'CN_440100',  # Guangzhou
    'CN_110000',  # Beijing
    'CN_310000',  # Shanghai
    'CN_510100',  # Chengdu
    'CN_330100',  # Hangzhou
    'CN_610100',  # Xi'an
)

V4_ACCOUNT_TABLES: tuple[str, ...] = (
    'cj_dialogue_episode',
    'cj_focus_frame',
    'cj_decision_slot',
    'cj_turn_binding',
    'cj_turn_event',
    'cj_v4_payload_registry',
    'cj_v4_revoked_root',
)
V4_ALL_TABLES: tuple[str, ...] = V4_ACCOUNT_TABLES + ('cj_v4_restore_fence_pin',)
ZERO_ACCESS_ROLES: tuple[str, ...] = (
    'cj_ops_console',
    'cj_ops_metrics_ro',
    'cj_ops_feedback_ro',
    'cj_signin_worker',
    'cj_signin_admin',
    'cj_signin_email_match',
    'cj_account_provisioner',
)
ZERO_ACCESS_LOGIN_ROLES: tuple[str, ...] = (
    'cj_ops_console',
    'cj_ops_metrics_ro',
    'cj_ops_feedback_ro',
    'cj_signin_worker',
    'cj_signin_admin',
)


def _h(text: str) -> str:
    return sha256(text.encode('utf-8')).hexdigest()


def _pg_bin() -> Path:
    explicit = os.environ.get('CJ_PG17_BINDIR') or os.environ.get('CJ_PG_BINDIR')
    if explicit:
        return Path(explicit)
    brew17 = Path('/opt/homebrew/opt/postgresql@17/bin')
    if (brew17 / 'initdb').is_file():
        return brew17
    return pg_suites.bindir()


def _round_opt(val: float | None, digits: int = 3) -> float | None:
    return None if val is None else round(val, digits)


def _quantile_summary(values: list[float | None]) -> dict[str, Any]:
    p50, p50_inf = complete_denominator_quantile_ms(values, 0.50)
    p95, p95_inf = complete_denominator_quantile_ms(values, 0.95)
    p99, p99_inf = complete_denominator_quantile_ms(values, 0.99)
    finite = [v for v in values if v is not None]
    return {
        'count': len(values),
        'observed': len(finite),
        'p50_ms': _round_opt(p50),
        'p50_unbounded': p50_inf,
        'p95_ms': _round_opt(p95),
        'p95_unbounded': p95_inf,
        'p99_ms': _round_opt(p99),
        'p99_unbounded': p99_inf,
        'max_ms': _round_opt(max(finite)) if finite else None,
    }


class _InstrumentedPool:
    """Thin monotonic-ns checkout latency wrapper around `psycopg_pool.ConnectionPool`."""

    def __init__(self, inner: ConnectionPool) -> None:
        self._inner = inner
        self._lock = threading.Lock()
        self._checkout_ms: list[float | None] = []
        self._timeouts = 0

    @property
    def inner(self) -> ConnectionPool:
        return self._inner

    def reset_samples(self) -> None:
        with self._lock:
            self._checkout_ms.clear()
            self._timeouts = 0

    def snapshot_samples(self) -> tuple[list[float | None], int]:
        with self._lock:
            return list(self._checkout_ms), self._timeouts

    @contextlib.contextmanager
    def connection(self, timeout: float | None = None):
        t0 = time.monotonic_ns()
        try:
            ctx = self._inner.connection() if timeout is None else self._inner.connection(timeout=timeout)
            with ctx as conn:
                elapsed_ms = (time.monotonic_ns() - t0) / 1_000_000.0
                with self._lock:
                    self._checkout_ms.append(elapsed_ms)
                yield conn
        except (PoolTimeout, TooManyRequests):
            with self._lock:
                self._checkout_ms.append(None)
                self._timeouts += 1
            raise

    def close(self) -> None:
        self._inner.close()


class _MemoryLogCaptureHandler(logging.Handler):
    """Captures every log record emitted by root or named loggers for PII scanning."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self._lock = threading.Lock()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:
            msg = repr(record.msg)
        with self._lock:
            self.lines.append(msg)


def scan_texts_for_pii(
    surface_texts: dict[str, list[str]],
    *,
    extra_exact_tokens: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Scan all captured log/HTTP/PG-stop surfaces for exact PII/secret sentinels and regex patterns."""
    all_exact = (*EXACT_PII_SENTINELS, *(t for t in extra_exact_tokens if t))
    leaks: list[dict[str, str]] = []
    scanned_counts: dict[str, int] = {}

    for surface, items in surface_texts.items():
        scanned_counts[surface] = len(items)
        for idx, raw in enumerate(items):
            if not raw:
                continue
            low = raw.casefold()
            for sentinel in all_exact:
                if sentinel.casefold() in low:
                    leaks.append({'surface': surface, 'index': str(idx), 'matcher': f'exact:{sentinel[:18]}'})
            for pat_name, pat in REGEX_PII_PATTERNS:
                if pat.search(raw):
                    leaks.append({'surface': surface, 'index': str(idx), 'matcher': pat_name})

    return {
        'passed': len(leaks) == 0,
        'leak_count': len(leaks),
        'surfaces_scanned': scanned_counts,
        'total_lines_scanned': sum(scanned_counts.values()),
        'leaks': leaks[:20],
    }


def _verify_pool_guc_hygiene(pool: ConnectionPool, owner_fn, *, expected_slots: int) -> dict[str, Any]:
    """Check out every pooled connection concurrently and verify 0 dirty GUCs & 0 idle-in-tx sessions."""
    dirty_conns = 0
    checked_pids: set[int] = set()
    conns: list[Any] = []
    ctx_managers: list[Any] = []
    try:
        for _ in range(expected_slots):
            cm = pool.connection(timeout=3.0)
            conn = cm.__enter__()
            ctx_managers.append(cm)
            conns.append(conn)
            checked_pids.add(conn.info.backend_pid)
            row = conn.execute(
                "SELECT nullif(current_setting('cj.message_scope', true), ''), "
                "       nullif(current_setting('cj.trip_scope', true), ''), "
                "       nullif(current_setting('cj.needs_scope', true), ''), "
                "       nullif(current_setting('cj.usage_scope', true), ''), "
                "       nullif(current_setting('cj.cleanup_scope', true), ''), "
                '       (SELECT count(*) FROM public.cj_turn_binding), '
                '       (SELECT count(*) FROM public.cj_focus_frame), '
                '       (SELECT count(*) FROM public.cj_decision_slot)'
            ).fetchone()
            conn.rollback()
            if row != (None, None, None, None, None, 0, 0, 0):
                dirty_conns += 1
    finally:
        for cm in reversed(ctx_managers):
            cm.__exit__(None, None, None)

    with owner_fn() as oconn:
        idle_in_tx = oconn.execute(
            "SELECT count(*)::integer FROM pg_stat_activity "
            " WHERE usename = 'cj_m1_runtime' AND state LIKE 'idle in transaction%'"
        ).fetchone()[0]
    return {
        'checked_connections': len(conns),
        'unique_backend_pids': len(checked_pids),
        'dirty_guc_connections': dirty_conns,
        'idle_in_tx_sessions': int(idle_in_tx),
        'clean': (dirty_conns == 0 and idle_in_tx == 0),
    }


def _load_pin_checker():
    pin_path = ROOT / 'deploy/release-tools/check-erasure-recover-pins.py'
    spec = importlib.util.spec_from_file_location('check_erasure_recover_pins', pin_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FaultAmapPort:
    """Controlled Tier 2 Amap stub supporting normal, timeout, 502, and broken-stream injection."""

    def __init__(self, *, fail_exc: Exception | None = None, stream_complete: bool = True, use_external_guard: bool = False) -> None:
        self.fail_exc = fail_exc
        self.stream_complete = stream_complete
        self.use_external_guard = use_external_guard
        self.calls: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        _ = (region_adcode, page_size)
        token = None
        if self.use_external_guard:
            token = external_guard.acquire('amap', wait=0.0)
        with self._lock:
            self.calls.append((city_key, query))
        if self.fail_exc is not None:
            if self.use_external_guard:
                external_guard.record('amap', False, status_code=502, token=token)
            raise self.fail_exc
        if self.use_external_guard:
            external_guard.record('amap', self.stream_complete, status_code=200 if self.stream_complete else 502, token=token)
        pois = (
            AmapPoiRecord(
                amap_id='B03653ZJJ1',
                name_zh='张家界国家森林公园',
                name_en='Zhangjiajie National Forest Park',
                adcode='430811',
                lat=29.325,
                lng=110.434,
                category='attraction',
            ),
            AmapPoiRecord(
                amap_id='B03653ZJJ2',
                name_zh='土家三下锅老馆',
                name_en='Tujia Sanxiaguo Restaurant',
                adcode='430802',
                lat=29.117,
                lng=110.479,
                category='food',
            ),
        )
        return AmapPoiLookupBatch(city_key=city_key, query=query, pois=pois, stream_complete=self.stream_complete)


class _FaultSelectorPort:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.calls = 0

    def select_plan(self, **kwargs: Any) -> Any:
        _ = kwargs
        self.calls += 1
        raise self._exc


def run_all_drills(
    *,
    steps: tuple[int, ...] = (6, 8, 10, 12),
    rounds_per_worker: int = 4,
    pool_max: int = 8,
    cluster_name: str = 'm5_prelaunch_drill',
    port: int = 55948,
) -> dict[str, Any]:
    """Execute all 3 M5 pre-launch drills on a fresh private PG 17.11 cluster and return structured report."""
    os.environ['CJ_ENV'] = 'local'
    pg_bin = _pg_bin()
    migrations = migrate.load()
    versions = [m['version'] for m in migrations]
    assert {82, 83, 84}.issubset(versions) and versions[-1] >= 84, versions[-5:]
    registry_sha = load_repo_storage_registry_sha256()

    scratch = Path(tempfile.mkdtemp(prefix='cj-m5-3653-drill-'))
    atexit.register(shutil.rmtree, str(scratch), True)

    # Set up full log capture (root logger + deploy.hk.lio_log + deploy.hk.access_log)
    access_dir = scratch / 'access-log'
    lio_dir = scratch / 'lio-log'
    access_dir.mkdir(mode=0o700)
    lio_dir.mkdir(mode=0o700)

    mem_log_handler = _MemoryLogCaptureHandler()
    mem_log_handler.setFormatter(logging.Formatter('%(name)s %(levelname)s %(message)s'))
    root_logger = logging.getLogger()
    prev_root_level = root_logger.level
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(mem_log_handler)

    lio_handler = lio_log.install('api', logger_name='cj_usage.audit', directory=lio_dir)
    access_sink = access_log.Sink(directory=access_dir)

    http_error_bodies: list[str] = []
    issued_jwts: list[str] = []

    stress_subs = [f'm4-synthetic-demo-m5s{i:09d}' for i in range(max(12, max(steps)))]
    sub_u = 'm4-synthetic-demo-m5pen000000u'
    sub_v = 'm4-synthetic-demo-m5pen000000v'
    sub_w = 'm4-synthetic-demo-m5pen000000w'
    sub_p = 'm4-synthetic-demo-m5pen000000p'
    sub_uninvited = 'm4-synthetic-demo-m5uninv00000'

    all_invited = [*stress_subs, sub_u, sub_v, sub_w, sub_p]
    auth_dir = scratch / 'auth'
    dev_auth.init(auth_dir, all_invited)

    user_u = scope_for(ISSUER, sub_u)
    user_v = scope_for(ISSUER, sub_v)
    user_w = scope_for(ISSUER, sub_w)
    user_p = scope_for(ISSUER, sub_p)
    trip_u = v4_trip_scope_for(user_u)
    trip_v = v4_trip_scope_for(user_v)
    trip_w = v4_trip_scope_for(user_w)
    trip_p = v4_trip_scope_for(user_p)
    j_u = 'j-' + 'a' * 32
    j_v = 'j-' + 'b' * 32
    j_p = 'j-' + 'c' * 32

    drill_started_utc = datetime.now(timezone.utc).isoformat()

    try:
        with pg_suites.cluster(
            cluster_name,
            port=port,
            role='cj3653_drill_owner',
            socket=f'/tmp/cj-m5-3653-{os.getpid()}-{port}',
            pg=pg_bin,
        ) as config:
            owner = lambda: psycopg.connect(**config)

            with owner() as conn:
                conn.autocommit = True
                pg_version = conn.execute('SHOW server_version').fetchone()[0]
                pg_version_num = conn.execute('SHOW server_version_num').fetchone()[0]
                listen_addr = conn.execute('SHOW listen_addresses').fetchone()[0]
                assert pg_version_num.startswith('17'), f'expected PG17, got {pg_version}'
                assert listen_addr == '', f'expected Unix-socket-only cluster, got listen_addresses={listen_addr!r}'
                migrate.up(conn, migrations, migrations[-1]['version'])

                live_inst = conn.execute('SELECT instance FROM cj.deployment_identity WHERE singleton').fetchone()[0]
                conn.execute(
                    'INSERT INTO public.cj_v4_restore_fence_pin('
                    'singleton, deployment_instance, registry_sha256, schema_version, required_fence_tables'
                    ") VALUES (true, %s, %s, 84, ARRAY['cj_account_fence','cj_memory_erasure_fence',"
                    "'cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root'])",
                    (live_inst, registry_sha),
                )

            conninfo_path = scratch / 'conninfo.json'
            conninfo_path.write_text(json.dumps(config), encoding='utf-8')
            database = LocalDatabase(conninfo_path)

            future_invite = datetime.now(timezone.utc) + timedelta(days=7)
            with owner() as conn:
                for idx, sub in enumerate(stress_subs):
                    sc = scope_for(ISSUER, sub)
                    tsc = v4_trip_scope_for(sc)
                    jid = f'j-{idx:032x}'
                    conn.execute(
                        'INSERT INTO public.cj_message_scope(scope, demo_invite_expires_at, demo_session_floor) '
                        'VALUES (%s, %s, 0)',
                        (sc, future_invite),
                    )
                    conn.execute('INSERT INTO public.cj_trip_scope(scope) VALUES (%s)', (tsc,))
                    conn.execute('INSERT INTO public.cj_memory_scope(scope, active, epoch) VALUES (%s, true, 1)', (sc,))
                    conn.execute(
                        "INSERT INTO public.cj_journey(scope, journey_id, state, origin) "
                        "VALUES (%s, %s, 'active', 'user')",
                        (tsc, jid),
                    )
                for msg_sc, trip_sc, jid in (
                    (user_u, trip_u, j_u),
                    (user_v, trip_v, j_v),
                    (user_w, trip_w, None),
                    (user_p, trip_p, j_p),
                ):
                    conn.execute(
                        'INSERT INTO public.cj_message_scope(scope, demo_invite_expires_at, demo_session_floor) '
                        'VALUES (%s, %s, 0)',
                        (msg_sc, future_invite),
                    )
                    conn.execute('INSERT INTO public.cj_trip_scope(scope) VALUES (%s)', (trip_sc,))
                    conn.execute('INSERT INTO public.cj_memory_scope(scope, active, epoch) VALUES (%s, true, 1)', (msg_sc,))
                    if jid is not None:
                        conn.execute(
                            "INSERT INTO public.cj_journey(scope, journey_id, state, origin) "
                            "VALUES (%s, %s, 'active', 'user')",
                            (trip_sc, jid),
                        )

                # Retire USER_W via real cj_account_fence.
                sub_w_dig = _h('m5-3653-retire-w')
                conn.execute(
                    'INSERT INTO public.cj_cleanup_request('
                    'subject_digest, operation_id, action_id, input_digest, registry_bytes, '
                    'inventory, plan_bytes, plan_digest, binding_id, phase'
                    ") VALUES (%s, 'op-m5-retire-w', 'act-m5-retire-w', %s, %s, '[]'::jsonb, %s, %s, 'bind-w', 'confirmed')",
                    (sub_w_dig, _h('in-w'), b'{}', b'{}', _h('{}')),
                )
                conn.execute(
                    'INSERT INTO public.cj_account_fence(subject_digest, owner_digest, operation_id, namespace_digests) '
                    'VALUES (%s, %s, %s, %s::jsonb)',
                    (sub_w_dig, _h(user_w), 'op-m5-retire-w', json.dumps(sorted({_h(user_w), _h(trip_w)}))),
                )
                conn.commit()

            # Real AdmissionChecker (RS256 STRICT_V1 + InvitedSubjects + retired_for)
            keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth_dir / 'public.pem').read_bytes())})
            jwt_cfg = JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0)
            access = AccountRevocationAccess(InvitedSubjects(auth_dir / 'invited.json'), retired_for(database))
            checker = AdmissionChecker(PyJWTVerifier(jwt_cfg, keys), access)

            def auth_hdr(sub: str, extra: dict[str, str] | None = None) -> dict[str, str]:
                tok = dev_auth.token(auth_dir, sub, 600)
                issued_jwts.append(tok)
                h = {'Authorization': 'Bearer ' + tok}
                if extra:
                    h.update(extra)
                return h

            runtime_cfg = dict(config, user='cj_m1_runtime')
            runtime_cfg.pop('password', None)
            cleanup_cfg = dict(config, user='cj_local_cleanup')
            cleanup_cfg.pop('password', None)
            mac_key = b'm5-3653-prelaunch-drill-hmac-k32'

            # ==================================================================
            # DRILL 1: Stepped Concurrency (6 / 8 / 10 / 12) + Constrained Pool
            # ==================================================================
            raw_stress_pool = ConnectionPool(
                kwargs=dict(runtime_cfg, autocommit=False),
                min_size=min(2, pool_max),
                max_size=pool_max,
                reset=_reset_pooled_connection,
                timeout=5.0,
                open=True,
            )
            stress_pool = _InstrumentedPool(raw_stress_pool)
            stress_planner = DualTrackPlanner()
            stress_bridge = V4ExecutionBridge(planner=stress_planner)
            stress_store = PgV4TurnStore(pool=stress_pool, mac_key=mac_key, execution_bridge=stress_bridge)

            def _plan_factory(scope: str, body: TurnCreateRequest, created: Any) -> Any:
                if body.mode == 'help':
                    return None
                return stress_bridge.build_plan_request_from_turn(scope, body, created, days_per_leg=2)

            stress_fastapi = create_app(
                _v4_turns_engine=stress_store,
                _v4_turns_auth_checker=checker,
                _v4_turns_execution_bridge=stress_bridge,
                _v4_turns_plan_request_factory=_plan_factory,
            )
            stress_asgi = access_log.AccessLog(stress_fastapi, access_sink)

            step_reports: list[dict[str, Any]] = []
            try:
                # Warm up Tier 1 catalog & JWT tokens outside step timer
                pre_tokens = {sub: auth_hdr(sub) for sub in stress_subs}

                for concurrency in steps:
                    stress_pool.reset_samples()
                    e2e_samples: list[float | None] = []
                    t_useful_samples: list[float | None] = []
                    status_counts: dict[int, int] = {}
                    errors = 0
                    results_lock = threading.Lock()
                    start_barrier = threading.Barrier(concurrency)

                    # Shared concurrent idempotency + 409 conflict request_id for this step
                    idem_req_id = f'req-m5-idem-c{concurrency}-{uuid.uuid4().hex[:8]}'
                    idem_ep_id = f'ep_m5_idem_c{concurrency}'
                    idem_body = {
                        'request_id': idem_req_id,
                        'episode_id': idem_ep_id,
                        'journey_id': None,
                        'mode': 'preview',
                        'view': {'device_alias': f'ios-idem-c{concurrency}', 'view_id': 'v-idem', 'revision': 1},
                        'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                        'focus_refs': {'pace': 'relaxed'},
                        'memory_epoch': 1,
                        'locale': 'zh',
                        'input_ref': f'in_idem_c{concurrency}',
                    }
                    idem_turn_ids: list[str] = []
                    idem_replays: list[bool] = []
                    conflict_409_ok = 0
                    conflict_409_total = 0

                    step_t0_ns = time.monotonic_ns()

                    def _worker(worker_idx: int) -> None:
                        nonlocal errors, conflict_409_ok, conflict_409_total
                        sub = stress_subs[worker_idx % len(stress_subs)]
                        hdr = pre_tokens[sub]
                        hdr0 = pre_tokens[stress_subs[0]]
                        local_e2e: list[float | None] = []
                        local_tuseful: list[float | None] = []
                        local_codes: dict[int, int] = {}
                        local_errors = 0
                        local_409_ok = 0
                        local_409_tot = 0
                        local_idem_tid: str | None = None
                        local_idem_rep: bool | None = None

                        with TestClient(stress_asgi) as wclient:
                            start_barrier.wait()

                            # (a) Standard full /v2/turns planning + /events replay rounds
                            for rnd in range(rounds_per_worker):
                                city = TIER1_CITIES[(worker_idx + rnd) % len(TIER1_CITIES)]
                                body = {
                                    'request_id': f'req-c{concurrency}-w{worker_idx}-r{rnd}-{uuid.uuid4().hex[:6]}',
                                    'episode_id': f'ep_c{concurrency}_w{worker_idx}_r{rnd}',
                                    'journey_id': None,
                                    'mode': 'preview',
                                    'view': {
                                        'device_alias': f'ios-w{worker_idx}',
                                        'view_id': f'lio-c{concurrency}',
                                        'revision': rnd + 1,
                                    },
                                    'legs': [{'leg_no': 1, 'city_key': city}],
                                    'focus_refs': {'pace': 'balanced'},
                                    'memory_epoch': 1,
                                    'locale': 'zh',
                                    'input_ref': f'in_c{concurrency}_w{worker_idx}_r{rnd}',
                                }
                                req_t0 = time.monotonic_ns()
                                resp = wclient.post('/v2/turns', json=body, headers=hdr)
                                req_ms = (time.monotonic_ns() - req_t0) / 1_000_000.0
                                local_codes[resp.status_code] = local_codes.get(resp.status_code, 0) + 1
                                if resp.status_code == 200:
                                    local_e2e.append(req_ms)
                                    data = resp.json()
                                    tu = data.get('timing', {}).get('t_useful_ms')
                                    local_tuseful.append(float(tu) if tu is not None else None)
                                    # Follow-up /events read
                                    ev_t0 = time.monotonic_ns()
                                    ev_resp = wclient.get(f"/v2/turns/{data['turn_id']}/events?after_seq=0", headers=hdr)
                                    ev_ms = (time.monotonic_ns() - ev_t0) / 1_000_000.0
                                    local_codes[ev_resp.status_code] = local_codes.get(ev_resp.status_code, 0) + 1
                                    if ev_resp.status_code == 200:
                                        local_e2e.append(ev_ms)
                                    else:
                                        local_e2e.append(None)
                                        local_errors += 1
                                else:
                                    local_e2e.append(None)
                                    local_tuseful.append(None)
                                    local_errors += 1

                            # (b) Concurrent same-request_id burst on account 0
                            t_id0 = time.monotonic_ns()
                            r_idem = wclient.post('/v2/turns', json=idem_body, headers=hdr0)
                            id_ms = (time.monotonic_ns() - t_id0) / 1_000_000.0
                            local_codes[r_idem.status_code] = local_codes.get(r_idem.status_code, 0) + 1
                            if r_idem.status_code == 200:
                                local_e2e.append(id_ms)
                                d_id = r_idem.json()
                                local_idem_tid = d_id['turn_id']
                                local_idem_rep = bool(d_id['idempotent_replay'])
                            else:
                                local_e2e.append(None)
                                local_errors += 1

                            # (c) Concurrent mutated-payload same-request_id -> MUST be 409 REQUEST_ID_CONFLICT
                            mutated = dict(idem_body, input_ref=f'in_mutated_c{concurrency}_w{worker_idx}')
                            t_409 = time.monotonic_ns()
                            r_409 = wclient.post('/v2/turns', json=mutated, headers=hdr0)
                            c409_ms = (time.monotonic_ns() - t_409) / 1_000_000.0
                            local_codes[r_409.status_code] = local_codes.get(r_409.status_code, 0) + 1
                            local_409_tot += 1
                            if r_409.status_code == 409 and r_409.json().get('error', {}).get('code') == 'REQUEST_ID_CONFLICT':
                                local_409_ok += 1
                                local_e2e.append(c409_ms)
                            else:
                                local_e2e.append(None)
                                local_errors += 1

                        with results_lock:
                            e2e_samples.extend(local_e2e)
                            t_useful_samples.extend(local_tuseful)
                            for k, v in local_codes.items():
                                status_counts[k] = status_counts.get(k, 0) + v
                            errors += local_errors
                            conflict_409_ok += local_409_ok
                            conflict_409_total += local_409_tot
                            if local_idem_tid is not None:
                                idem_turn_ids.append(local_idem_tid)
                            if local_idem_rep is not None:
                                idem_replays.append(local_idem_rep)

                    with ThreadPoolExecutor(max_workers=concurrency) as ex:
                        futs = [ex.submit(_worker, i) for i in range(concurrency)]
                        for fut in futs:
                            fut.result()

                    step_elapsed_s = (time.monotonic_ns() - step_t0_ns) / 1_000_000_000.0
                    pool_samples, pool_timeouts = stress_pool.snapshot_samples()
                    hygiene = _verify_pool_guc_hygiene(raw_stress_pool, owner, expected_slots=pool_max)

                    # Verify single PG binding row for idem_req_id
                    acct0_trip = v4_trip_scope_for(scope_for(ISSUER, stress_subs[0]))
                    with owner() as oconn:
                        idem_db_rows = oconn.execute(
                            'SELECT count(*)::integer FROM public.cj_turn_binding WHERE scope=%s AND request_id=%s',
                            (acct0_trip, idem_req_id),
                        ).fetchone()[0]

                    assert len(set(idem_turn_ids)) == 1, f'step c={concurrency} split turn_ids: {idem_turn_ids}'
                    assert idem_replays.count(False) == 1 and idem_replays.count(True) == concurrency - 1, idem_replays
                    assert idem_db_rows == 1, f'orphan bindings for {idem_req_id}: {idem_db_rows}'
                    assert conflict_409_ok == conflict_409_total == concurrency
                    assert hygiene['clean'], hygiene
                    assert errors == 0, f'step c={concurrency} had {errors} errors: {status_counts}'

                    total_reqs = sum(status_counts.values())
                    step_reports.append({
                        'concurrency': concurrency,
                        'pool_max_size': pool_max,
                        'total_requests': total_reqs,
                        'status_counts': {str(k): v for k, v in sorted(status_counts.items())},
                        'error_count': errors,
                        'error_rate_pct': round((errors / total_reqs) * 100.0, 3) if total_reqs else 0.0,
                        'elapsed_s': round(step_elapsed_s, 3),
                        'throughput_rps': round(total_reqs / step_elapsed_s, 2) if step_elapsed_s > 0 else 0.0,
                        'pool_checkout': {**_quantile_summary(pool_samples), 'pool_timeouts': pool_timeouts},
                        'e2e_latency': _quantile_summary(e2e_samples),
                        't_useful_latency': _quantile_summary(t_useful_samples),
                        'idempotent_burst': {
                            'concurrent_callers': concurrency,
                            'unique_turn_ids': len(set(idem_turn_ids)),
                            'pg_binding_rows': idem_db_rows,
                            'leader_count': idem_replays.count(False),
                            'replay_count': idem_replays.count(True),
                            'conflict_409_ok': conflict_409_ok,
                            'conflict_409_total': conflict_409_total,
                            'conflict_409_accuracy_pct': round((conflict_409_ok / conflict_409_total) * 100.0, 2),
                        },
                        'pool_hygiene': hygiene,
                    })

                # Dedicated Pool-Saturation Backpressure Verification (Bug #1 fix: PoolTimeout -> HTTP 503, 0 HTTP 500)
                tiny_pool = ConnectionPool(
                    kwargs=dict(runtime_cfg, autocommit=False),
                    min_size=1,
                    max_size=1,
                    reset=_reset_pooled_connection,
                    timeout=0.05,
                    open=True,
                )
                try:
                    tiny_store = PgV4TurnStore(pool=tiny_pool, mac_key=mac_key)
                    tiny_app = create_app(_v4_turns_engine=tiny_store, _v4_turns_auth_checker=checker)
                    tiny_client = TestClient(tiny_app)
                    with tiny_pool.connection() as _held:
                        r_sat = tiny_client.post(
                            '/v2/turns',
                            json={
                                'request_id': 'req-m5-pool-sat-503',
                                'episode_id': 'ep_m5_pool_sat',
                                'journey_id': None,
                                'mode': 'preview',
                                'view': {'device_alias': 'ios-sat', 'view_id': 'v-sat', 'revision': 1},
                                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                                'memory_epoch': 1,
                                'locale': 'zh',
                                'input_ref': 'in_sat',
                            },
                            headers=auth_hdr(sub_u),
                        )
                    assert r_sat.status_code == 503 and r_sat.json()['error']['code'] == 'PERMIT_TIMEOUT', (
                        r_sat.status_code, r_sat.text
                    )
                    http_error_bodies.append(r_sat.text)
                    r_rec = tiny_client.post(
                        '/v2/turns',
                        json={
                            'request_id': 'req-m5-pool-rec-200',
                            'episode_id': 'ep_m5_pool_rec',
                            'journey_id': None,
                            'mode': 'preview',
                            'view': {'device_alias': 'ios-sat', 'view_id': 'v-sat', 'revision': 2},
                            'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                            'memory_epoch': 1,
                            'locale': 'zh',
                            'input_ref': 'in_rec',
                        },
                        headers=auth_hdr(sub_u),
                    )
                    assert r_rec.status_code == 200, r_rec.text
                finally:
                    tiny_pool.close()

                drill1_report = {
                    'passed': True,
                    'pool_max_size': pool_max,
                    'steps': step_reports,
                    'pool_saturation_backpressure': {
                        'saturated_status': 503,
                        'saturated_code': 'PERMIT_TIMEOUT',
                        'http_500_count': 0,
                        'post_release_recovery_status': 200,
                    },
                    'legacy_planning_entry_count': stress_bridge.legacy_planning_entry_count,
                }
            finally:
                stress_pool.close()

            # ==================================================================
            # DRILL 2: Single-Supplier Fault Injection + Hot-Switch & Pin Rollback
            # ==================================================================
            failover_pool = ConnectionPool(
                kwargs=dict(runtime_cfg, autocommit=False),
                min_size=1,
                max_size=4,
                reset=_reset_pooled_connection,
                timeout=5.0,
                open=True,
            )
            try:
                fo_store = PgV4TurnStore(pool=failover_pool, mac_key=mac_key)
                fo_app = create_app(_v4_turns_engine=fo_store, _v4_turns_auth_checker=checker)
                fo_asgi = access_log.AccessLog(fo_app, access_sink)
                fo_client = TestClient(fo_asgi)

                # Seed baseline verified turn + SAVED receipt on USER_U before faults
                base_bridge = V4ExecutionBridge(planner=DualTrackPlanner())
                base_created, base_out = base_bridge.create_and_execute_plan_turn(
                    fo_store,
                    user_u,
                    TurnCreateRequest(
                        request_id='req-m5-fo-baseline',
                        episode_id='ep_m5_fo_baseline',
                        journey_id=j_u,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=1),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_fo_base',
                    ),
                    prompt_text='帮我规划广州两天轻松行程',
                    legacy_planning_open=True,
                )
                assert base_out.verified is True and base_out.verified_block_count >= 1
                rcpt_turn = fo_store.create_turn(
                    user_u,
                    TurnCreateRequest(
                        request_id='req-m5-fo-receipt',
                        episode_id='ep_m5_fo_receipt',
                        journey_id=j_u,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=2),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_fo_rcpt',
                    ),
                )
                fo_store.append_event(
                    user_u,
                    rcpt_turn.turn_id,
                    'receipt',
                    {
                        'action_id': 'act-m5-fo-saved',
                        'outcome': 'SAVED',
                        'journey_id': j_u,
                        'journey_version': 5,
                        'basis_id': 'basis-m5-fo',
                    },
                )
                fo_store.append_event(user_u, rcpt_turn.turn_id, 'end', {'outcome': 'done'})

                fault_matrix: list[dict[str, Any]] = []
                stop_payload_texts: list[str] = []
                sample_jwt = dev_auth.token(auth_dir, sub_u, 300)
                issued_jwts.append(sample_jwt)

                def _record_fault_turn(
                    name: str,
                    *,
                    bridge: V4ExecutionBridge,
                    req: TurnCreateRequest,
                    plan_req: DualTrackPlanRequest | None,
                    expected_error_code: str,
                    budget_gate: InMemoryMeteringBudgetGate | None = None,
                    amap_port: _FaultAmapPort | None = None,
                    expect_zero_amap_calls: bool = False,
                ) -> None:
                    created, out = bridge.create_and_execute_plan_turn(
                        fo_store,
                        user_u,
                        req,
                        plan_request=plan_req,
                        prompt_text='规划张家界三天行程',
                        legacy_planning_open=True,
                    )
                    assert out.verified is False and out.verified_block_count == 0, (name, out)
                    assert out.fail_closed is True, (name, out)
                    assert out.fallback_to_legacy is False, (name, out)
                    assert out.supplier_switched is False, (name, out)
                    assert out.legacy_planning_entry_count == 0, (name, out)
                    assert out.error_code == expected_error_code, (name, out.error_code, expected_error_code)
                    assert out.telemetry.t_useful_ms is None, (name, out.telemetry)
                    assert out.preserved_capabilities == PRESERVED_FAILURE_CAPABILITIES
                    assert created.status == 'stopped', (name, created.status)
                    if expect_zero_amap_calls and amap_port is not None:
                        assert amap_port.calls == [], (name, amap_port.calls)

                    res_before_replay = len(budget_gate.reservations) if budget_gate is not None else 0
                    calls_before_replay = len(amap_port.calls) if amap_port is not None else 0

                    # Idempotent replay MUST prevent duplicate billing & zero extra outbound calls!
                    rep_created, rep_out = bridge.create_and_execute_plan_turn(
                        fo_store,
                        user_u,
                        req,
                        plan_request=plan_req,
                        prompt_text='规划张家界三天行程',
                        legacy_planning_open=True,
                    )
                    assert rep_created.idempotent_replay is True, (name, rep_created)
                    assert rep_out.duplicate_billing_prevented is True, (name, rep_out)
                    if budget_gate is not None:
                        assert len(budget_gate.reservations) == res_before_replay, (name, len(budget_gate.reservations))
                    if amap_port is not None:
                        assert len(amap_port.calls) == calls_before_replay, (name, len(amap_port.calls))

                    r_ev = fo_client.get(f'/v2/turns/{created.turn_id}/events?after_seq=0', headers=auth_hdr(sub_u))
                    r_sn = fo_client.get(f'/v2/turns/{created.turn_id}/snapshot', headers=auth_hdr(sub_u))
                    assert r_ev.status_code == 200 and r_sn.status_code == 200
                    assert r_ev.json()['timing']['verified_block_count'] == 0
                    assert r_ev.json()['timing']['t_useful_ms'] is None
                    stop_payload_texts.extend([r_ev.text, r_sn.text, str(out.error_detail or '')])

                    fault_matrix.append({
                        'scenario': name,
                        'error_code': out.error_code,
                        'verified_block_count': out.verified_block_count,
                        't_useful_ms': out.telemetry.t_useful_ms,
                        'legacy_planning_entry_count': out.legacy_planning_entry_count,
                        'fallback_to_legacy': out.fallback_to_legacy,
                        'supplier_switched': out.supplier_switched,
                        'duplicate_billing_prevented': rep_out.duplicate_billing_prevented,
                        'reservations_before_replay': res_before_replay,
                        'reservations_after_replay': len(budget_gate.reservations) if budget_gate is not None else 0,
                        'amap_calls': len(amap_port.calls) if amap_port is not None else 0,
                        'passed': True,
                    })

                # Fault 2.1: Tier 2 Amap Quota / Period Closed (Arrears) -> 0 outbound calls
                gate_closed = InMemoryMeteringBudgetGate(max_calls_per_run=4, period_open=False)
                amap_zero = _FaultAmapPort()
                _record_fault_turn(
                    'tier2_amap_quota_arrears',
                    bridge=V4ExecutionBridge(planner=DualTrackPlanner(amap_port=amap_zero, budget_gate=gate_closed)),
                    req=TurnCreateRequest(
                        request_id='req-m5-f1-amap-quota',
                        episode_id='ep_m5_f1',
                        journey_id=None,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=10),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_430800')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_f1',
                    ),
                    plan_req=None,
                    expected_error_code='BUDGET_GATE_DENIED',
                    budget_gate=gate_closed,
                    amap_port=amap_zero,
                    expect_zero_amap_calls=True,
                )

                # Fault 2.2: Model Provider Arrears / 402 Quota Exhausted (with PII/secret sentinels in exception)
                sel_arrears = _FaultSelectorPort(
                    BudgetGateDeniedError(
                        f'provider_402_arrears {SENTINEL_API_KEY} {SENTINEL_EMAIL} {SENTINEL_ALLERGY}'
                    )
                )
                _record_fault_turn(
                    'model_provider_quota_arrears_402',
                    bridge=V4ExecutionBridge(planner=DualTrackPlanner()),
                    req=TurnCreateRequest(
                        request_id='req-m5-f2-model-402',
                        episode_id='ep_m5_f2',
                        journey_id=None,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=11),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_f2',
                    ),
                    plan_req=DualTrackPlanRequest(
                        plan_id='plan-m5-f2',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2)),),
                        selector_port=sel_arrears,
                    ),
                    expected_error_code='BUDGET_GATE_DENIED',
                )

                # Fault 2.3: Model Provider Timeout (with passport/password/allergy sentinels in exception)
                sel_timeout = _FaultSelectorPort(
                    TimeoutError(f'upstream timeout 30s passport={SENTINEL_PASSPORT} pw={SENTINEL_PASSWORD} {SENTINEL_ALLERGY}')
                )
                _record_fault_turn(
                    'model_provider_timeout',
                    bridge=V4ExecutionBridge(planner=DualTrackPlanner()),
                    req=TurnCreateRequest(
                        request_id='req-m5-f3-model-timeout',
                        episode_id='ep_m5_f3',
                        journey_id=None,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=12),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_f3',
                    ),
                    plan_req=DualTrackPlanRequest(
                        plan_id='plan-m5-f3',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                        selector_port=sel_timeout,
                    ),
                    expected_error_code='SELECTOR_PORT_FAILED',
                )

                # Fault 2.4: Tier 2 Amap Timeout + external_guard Circuit Breaker Trip (with PII in custom query + error)
                external_guard.reset_for_tests()
                prev_ext = {k: os.environ.get(k) for k in ('CJ_EXTERNAL_GUARD', 'CJ_GUARD_AMAP_FAILURES', 'CJ_GUARD_AMAP_OPEN_SECONDS')}
                os.environ['CJ_EXTERNAL_GUARD'] = '1'
                os.environ['CJ_GUARD_AMAP_FAILURES'] = '2'
                os.environ['CJ_GUARD_AMAP_OPEN_SECONDS'] = '60'
                try:
                    gate_tmo = InMemoryMeteringBudgetGate(max_calls_per_run=6)
                    amap_tmo = _FaultAmapPort(
                        fail_exc=TimeoutError(f'amap read timeout key={SENTINEL_AMAP_KEY} {SENTINEL_ALLERGY}'),
                        use_external_guard=True,
                    )
                    _record_fault_turn(
                        'tier2_amap_timeout_and_breaker',
                        bridge=V4ExecutionBridge(planner=DualTrackPlanner(amap_port=amap_tmo, budget_gate=gate_tmo)),
                        req=TurnCreateRequest(
                            request_id='req-m5-f4-amap-timeout',
                            episode_id='ep_m5_f4',
                            journey_id=None,
                            mode='preview',
                            view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=13),
                            legs=[FocusLegInput(leg_no=1, city_key='CN_430800')],
                            memory_epoch=1,
                            locale='zh',
                            input_ref='in_f4',
                        ),
                        plan_req=DualTrackPlanRequest(
                            plan_id='plan-m5-f4',
                            mode='single_city',
                            legs=(
                                DualTrackLegRequest(
                                    leg_no=1,
                                    city_key='CN_430800',
                                    days=(1, 2),
                                    custom_queries=(f'餐馆 {SENTINEL_ALLERGY}', f'酒店 {SENTINEL_HOTEL_ZH}'),
                                ),
                            ),
                        ),
                        expected_error_code='TIER2_AMAP_LOOKUP_FAILED',
                        budget_gate=gate_tmo,
                        amap_port=amap_tmo,
                    )
                    # Verify circuit breaker actually tripped to 'open' and blocks next call before hitting Amap
                    try:
                        external_guard.acquire('amap', wait=0.0)
                    except external_guard.GuardRefused as exc:
                        assert exc.reason == 'breaker_open', exc.reason
                        breaker_tripped = True
                    else:
                        breaker_tripped = False
                    assert breaker_tripped is True
                finally:
                    external_guard.reset_for_tests()
                    for k, v in prev_ext.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v

                # Fault 2.5: Tier 2 Amap HTTP 502 Bad Gateway (with Bearer JWT + Rosewood sentinel)
                gate_502 = InMemoryMeteringBudgetGate(max_calls_per_run=6)
                amap_502 = _FaultAmapPort(
                    fail_exc=AmapLookupError(
                        f'HTTP 502 Bad Gateway Authorization: Bearer {sample_jwt} {SENTINEL_HOTEL_EN}',
                        city_key='CN_430800',
                    )
                )
                _record_fault_turn(
                    'tier2_amap_http_502',
                    bridge=V4ExecutionBridge(planner=DualTrackPlanner(amap_port=amap_502, budget_gate=gate_502)),
                    req=TurnCreateRequest(
                        request_id='req-m5-f5-amap-502',
                        episode_id='ep_m5_f5',
                        journey_id=None,
                        mode='compare',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=14),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_430800')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_f5',
                    ),
                    plan_req=None,
                    expected_error_code='TIER2_AMAP_LOOKUP_FAILED',
                    budget_gate=gate_502,
                    amap_port=amap_502,
                )

                # Fault 2.6: Mid-Plan Model Stream Disconnect (HTTP 502 on Day 3 -> Whole-plan fail-closed #24)
                sel_eof = _FaultSelectorPort(
                    SupplierStreamBrokenError(
                        f'HTTP 502 stream EOF day=3 {SENTINEL_DIVORCE_ZH} {SENTINEL_EMAIL}',
                        day=3,
                    )
                )
                _record_fault_turn(
                    'model_stream_http_502_day3_eof',
                    bridge=V4ExecutionBridge(planner=DualTrackPlanner()),
                    req=TurnCreateRequest(
                        request_id='req-m5-f6-stream-eof',
                        episode_id='ep_m5_f6',
                        journey_id=None,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-fo', view_id='v-fo', revision=15),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_f6',
                    ),
                    plan_req=DualTrackPlanRequest(
                        plan_id='plan-m5-f6',
                        mode='single_city',
                        legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                        selector_port=sel_eof,
                    ),
                    expected_error_code='SUPPLIER_STREAM_BROKEN',
                )

                # Global LLM Cost Breaker (force-open -> 503 service_budget_paused -> restore -> 200 allowed)
                # + FreeTierQuotaGuard suspension exemptions (/v1/account/delete, /v1/memory-erasures, /v1/orders)
                cost_breaker = GlobalDailyCostBreaker(
                    GlobalDailyCostConfig.from_env({
                        'CJ_LLM_DAILY_BUDGET_USD': '10.00',
                        'CJ_LLM_DAILY_BUDGET_WARN_RATIO': '0.8',
                        'CJ_LLM_COST_BREAKER_FORCE_OPEN': 'on',
                    })
                )
                dec_blocked = cost_breaker.check(estimated_micro_usd=100_000)
                assert not dec_blocked.allowed and dec_blocked.status_code == 503 and dec_blocked.code == 'service_budget_paused'
                cost_breaker.set_force_open(False)
                assert cost_breaker.check(estimated_micro_usd=100_000).allowed is True

                quota_guard = FreeTierQuotaGuard.from_env({
                    'CJ_PUBLIC_BLOCKED_SUBJECTS_JSON': json.dumps([SENTINEL_EMAIL]),
                })
                dec_susp = quota_guard.check_and_record(SENTINEL_EMAIL, action='chat_turn', path='/v2/turns')
                assert not dec_susp.allowed and dec_susp.status_code == 403 and dec_susp.code == 'account_suspended'
                dec_del_ok = quota_guard.check_and_record(SENTINEL_EMAIL, action='account_delete', path='/v1/account/delete')
                dec_era_ok = quota_guard.check_and_record(SENTINEL_EMAIL, action='account_erasure', path='/v1/memory-erasures')
                dec_ord_ok = quota_guard.check_and_record(SENTINEL_EMAIL, action='order_status', path='/v1/orders')
                assert dec_del_ok.allowed and dec_era_ok.allowed and dec_ord_ok.allowed

                # Assert ZERO legacy planning modules imported anywhere in this process!
                legacy_modules_loaded = [
                    mod for mod in ('cj_api.local_lio_planning', 'cj_api.local_lio_national')
                    if mod in sys.modules
                ]
                assert legacy_modules_loaded == [], legacy_modules_loaded

                # Verify ALL 4 preserved capabilities remain operational right after faults
                # 1. Read: prior verified turn readable
                r_read_ok = fo_client.get(f'/v2/turns/{base_created.turn_id}/events?after_seq=0', headers=auth_hdr(sub_u))
                assert r_read_ok.status_code == 200 and r_read_ok.json()['timing']['verified_block_count'] >= 1
                # 2. Help: offline/emergency help turn succeeds
                r_help_ok = fo_client.post(
                    '/v2/turns',
                    json={
                        'request_id': 'req-m5-fo-help',
                        'episode_id': 'ep_m5_fo_help',
                        'journey_id': None,
                        'mode': 'help',
                        'view': {'device_alias': 'ios-fo', 'view_id': 'v-fo-help', 'revision': 1},
                        'legs': [],
                        'memory_epoch': 1,
                        'locale': 'zh',
                        'input_ref': 'in_help',
                    },
                    headers=auth_hdr(sub_u),
                )
                assert r_help_ok.status_code == 200
                # 3. Receipt: committed SAVED receipt reconciliation intact
                r_rcpt_ok = fo_client.get(
                    f'/v2/turns/{rcpt_turn.turn_id}/snapshot?action_id=act-m5-fo-saved',
                    headers=auth_hdr(sub_u),
                )
                assert r_rcpt_ok.status_code == 200 and r_rcpt_ok.json()['action_reconciliation']['outcome'] == 'SAVED'
                # 4. Erasure: root revocation works cleanly
                ep_after_rev, _ = fo_store.revoke_roots(user_u, ('fo-preserved-erasure-root',), reason='stop_source')
                assert ep_after_rev.epoch == 2

                # Hot-Switch One-Click Rollback & Recovery Rehearsal (isolated temp switches.env, 0600)
                sw_file = scratch / 'switches.env'
                sw_env: dict[str, str] = {}
                hot_switches._APPLIED.clear()
                try:
                    # Step A: Normal production-like hot switches
                    sw_file.write_text(
                        'CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK=1\n'
                        'CJ_EXTERNAL_GUARD=1\n'
                        'CJ_LLM_COST_BREAKER_FORCE_OPEN=off\n'
                        'CJ_API_MAX_INFLIGHT=32\n',
                        encoding='utf-8',
                    )
                    os.chmod(sw_file, 0o600)
                    applied_normal = hot_switches.apply('api', path=sw_file, environ=sw_env)
                    assert sw_env.get('CJ_LLM_COST_BREAKER_FORCE_OPEN') == 'off'
                    assert sw_env.get('CJ_API_MAX_INFLIGHT') == '32'

                    # Step B: One-click degrade / emergency rollback switch flip
                    sw_file.write_text(
                        'CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK=1\n'
                        'CJ_EXTERNAL_GUARD=1\n'
                        'CJ_LLM_COST_BREAKER_FORCE_OPEN=on\n'
                        'CJ_API_MAX_INFLIGHT=8\n',
                        encoding='utf-8',
                    )
                    applied_degraded = hot_switches.apply('api', path=sw_file, environ=sw_env)
                    assert sw_env.get('CJ_LLM_COST_BREAKER_FORCE_OPEN') == 'on'
                    assert sw_env.get('CJ_API_MAX_INFLIGHT') == '8'
                    sw_summary = hot_switches.summary(applied_degraded)
                    assert 'CJ_LLM_COST_BREAKER_FORCE_OPEN=on' in sw_summary

                    # Step C: Reject malformed hot switch file without altering running env
                    sw_file.write_text('CJ_LLM_COST_BREAKER_FORCE_OPEN=INVALID_VALUE\n', encoding='utf-8')
                    rejected_bad_switch = False
                    try:
                        hot_switches.apply('api', path=sw_file, environ=sw_env)
                    except ValueError:
                        rejected_bad_switch = True
                    assert rejected_bad_switch and sw_env.get('CJ_LLM_COST_BREAKER_FORCE_OPEN') == 'on'

                    # Step D: Restore baseline switches (removed key popped cleanly)
                    sw_file.write_text(
                        'CJ_LIO_HARNESS_V4_NO_LEGACY_FALLBACK=1\n'
                        'CJ_EXTERNAL_GUARD=1\n'
                        'CJ_LLM_COST_BREAKER_FORCE_OPEN=off\n',
                        encoding='utf-8',
                    )
                    hot_switches.apply('api', path=sw_file, environ=sw_env)
                    assert sw_env.get('CJ_LLM_COST_BREAKER_FORCE_OPEN') == 'off'
                    assert 'CJ_API_MAX_INFLIGHT' not in sw_env
                finally:
                    hot_switches._APPLIED.clear()

                # S27.16 46/46 Pin Integrity Check (read-only) + PG17 cj_v4_restore_fence_pin Rollback/Restore Drill
                pin_mod = _load_pin_checker()
                pin_code, pin_res = pin_mod.check(recover_tool, pin_mod.read_root(ROOT))
                assert pin_code == 0 and pin_res['result'] == pin_mod.OK and pin_res['mismatched'] == [], pin_res
                assert len(recover_tool.PINNED_SOURCES) == 46

                # Simulate post-restore instance drift -> 503 SERVICE_FAIL_CLOSED -> re-stamp -> 200 OK
                with owner() as oconn:
                    oconn.execute(
                        'UPDATE public.cj_v4_restore_fence_pin SET deployment_instance = %s WHERE singleton = true',
                        (uuid.uuid4(),),
                    )
                    oconn.commit()
                assert fo_store.check_restore_fence_ready() is False
                r_drift = fo_client.post(
                    '/v2/turns',
                    json={
                        'request_id': 'req-m5-pin-drift',
                        'episode_id': 'ep_m5_pin_drift',
                        'journey_id': None,
                        'mode': 'preview',
                        'view': {'device_alias': 'ios-pin', 'view_id': 'v-pin', 'revision': 1},
                        'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                        'memory_epoch': 2,
                        'locale': 'zh',
                        'input_ref': 'in_drift',
                    },
                    headers=auth_hdr(sub_u),
                )
                assert r_drift.status_code == 503 and r_drift.json()['error']['code'] == 'SERVICE_FAIL_CLOSED'
                http_error_bodies.append(r_drift.text)

                with owner() as oconn:
                    live_inst2 = oconn.execute('SELECT instance FROM cj.deployment_identity WHERE singleton').fetchone()[0]
                    oconn.execute(
                        'UPDATE public.cj_v4_restore_fence_pin SET deployment_instance = %s WHERE singleton = true',
                        (live_inst2,),
                    )
                    oconn.commit()
                assert fo_store.check_restore_fence_ready() is True

                # Simulate rogue RLS policy tamper -> schema contract check fails closed 503 -> drop rogue -> 200 OK
                with owner() as oconn:
                    oconn.execute(
                        'CREATE POLICY rogue_m5_bypass ON public.cj_focus_frame '
                        'FOR SELECT TO cj_m1_runtime USING (true)'
                    )
                    oconn.commit()
                try:
                    assert fo_store.check_restore_fence_ready() is False
                    r_rogue = fo_client.get(f'/v2/turns/{base_created.turn_id}/snapshot', headers=auth_hdr(sub_u))
                    assert r_rogue.status_code == 503 and r_rogue.json()['error']['code'] == 'SERVICE_FAIL_CLOSED'
                    http_error_bodies.append(r_rogue.text)
                finally:
                    with owner() as oconn:
                        oconn.execute('DROP POLICY IF EXISTS rogue_m5_bypass ON public.cj_focus_frame')
                        oconn.commit()
                assert fo_store.check_restore_fence_ready() is True
                r_pin_recovered = fo_client.get(f'/v2/turns/{base_created.turn_id}/snapshot', headers=auth_hdr(sub_u))
                assert r_pin_recovered.status_code == 200

                drill2_report = {
                    'passed': True,
                    'fault_scenarios': fault_matrix,
                    'external_guard_breaker_tripped': breaker_tripped,
                    'global_llm_cost_breaker_503_with_exemptions': True,
                    'legacy_modules_loaded': legacy_modules_loaded,
                    'preserved_capabilities_verified': list(PRESERVED_FAILURE_CAPABILITIES),
                    'hot_switches_rollback_restore': {
                        'normal_to_degraded_applied': True,
                        'invalid_switch_rejected_without_mutation': rejected_bad_switch,
                        'baseline_restored_cleanly': True,
                    },
                    'restore_fence_pin_and_s27_16': {
                        's27_16_pinned_files_count': len(recover_tool.PINNED_SOURCES),
                        's27_16_pin_result': pin_res['result'],
                        's27_16_mismatched': pin_res['mismatched'],
                        'instance_drift_fail_closed_503': True,
                        'rogue_policy_fail_closed_503': True,
                        'post_reconcile_recovered_200': True,
                    },
                }
            finally:
                failover_pool.close()

            # ==================================================================
            # DRILL 3: Cross-Account RLS (max_size=2) + Log PII Scan + Erasure
            # ==================================================================
            # 3A. Tiny max_size=2 pool under 12-thread high-concurrency U/V/W interleaving
            rls_pool = ConnectionPool(
                kwargs=dict(runtime_cfg, autocommit=False),
                min_size=1,
                max_size=2,
                reset=_reset_pooled_connection,
                timeout=5.0,
                open=True,
            )
            try:
                rls_store = PgV4TurnStore(pool=rls_pool, mac_key=mac_key)
                rls_app = create_app(_v4_turns_engine=rls_store, _v4_turns_auth_checker=checker)
                rls_asgi = access_log.AccessLog(rls_app, access_sink)
                rls_client = TestClient(rls_asgi)

                # Seed U and V in BOTH v4 tables AND legacy tables (cj_message_* + cj_trip_record)
                u_list_id = uuid.uuid4()
                v_list_id = uuid.uuid4()
                root_u_hotel = uuid.uuid4()
                root_u_divorce = uuid.uuid4()
                root_u_safe = uuid.uuid4()
                root_v_only = uuid.uuid4()

                rls_store.put_decision_slots(
                    user_u,
                    u_list_id,
                    [
                        DecisionSlotInput(1, {'venue': 'U-Private-1', 'note': SENTINEL_HOTEL_ZH}, [root_u_hotel, root_u_divorce]),
                        DecisionSlotInput(2, {'venue': 'U-Independent-B', 'note': '广州安静茶楼B'}, [root_u_safe]),
                        DecisionSlotInput(3, {'venue': 'U-Ranked-By-Hotel', 'note': '按瑰丽排序B'}, [root_u_safe], [root_u_hotel]),
                    ],
                )
                rls_store.put_decision_slots(
                    user_v,
                    v_list_id,
                    [DecisionSlotInput(1, {'venue': 'V-Secret-Venue'}, [root_v_only])],
                )

                u_turn = rls_store.create_turn(
                    user_u,
                    TurnCreateRequest(
                        request_id='req-m5-rls-u-turn',
                        episode_id='ep_m5_rls_u',
                        journey_id=j_u,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-rls-u', view_id='v-rls-u', revision=1),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=2,
                        locale='zh',
                        input_ref='in_rls_u',
                    ),
                )
                rls_store.append_event(
                    user_u,
                    u_turn.turn_id,
                    'verified_block',
                    {'text': f'{SENTINEL_DIVORCE_ZH} {SENTINEL_HOTEL_ZH}'},
                    item_root_ids=(root_u_divorce, root_u_hotel),
                )
                rls_store.append_event(
                    user_u,
                    u_turn.turn_id,
                    'verified_block',
                    {'text': '独立安静茶楼B'},
                    item_root_ids=(root_u_safe,),
                )
                rls_store.append_event(
                    user_u,
                    u_turn.turn_id,
                    'verified_block',
                    {'text': f'按 {SENTINEL_HOTEL_EN} 排序餐厅'},
                    item_root_ids=(root_u_safe,),
                    rank_root_ids=(root_u_hotel,),
                )
                rls_store.append_event(
                    user_u,
                    u_turn.turn_id,
                    'receipt',
                    {
                        'action_id': 'act-3653-case28',
                        'outcome': 'SAVED',
                        'journey_id': j_u,
                        'journey_version': 12,
                        'basis_id': 'basis-3653-28',
                        'display_summary': f'12月28日晚餐（{SENTINEL_HOTEL_ZH} / {SENTINEL_HOTEL_EN}）',
                    },
                    item_root_ids=(root_u_hotel,),
                )
                rls_store.append_event(user_u, u_turn.turn_id, 'end', {'outcome': 'done'})

                v_turn = rls_store.create_turn(
                    user_v,
                    TurnCreateRequest(
                        request_id='req-m5-rls-v-turn',
                        episode_id='ep_m5_rls_v',
                        journey_id=j_v,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-rls-v', view_id='v-rls-v', revision=1),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_110000')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_rls_v',
                    ),
                )
                rls_store.append_event(user_v, v_turn.turn_id, 'verified_block', {'text': 'V-Private-Beijing-Plan'}, item_root_ids=(root_v_only,))
                rls_store.append_event(user_v, v_turn.turn_id, 'end', {'outcome': 'done'})

                # Seed legacy cj_message_* and cj_trip_record rows for U and V
                with owner() as oconn:
                    for sc, tsc, tag in ((user_u, trip_u, 'u'), (user_v, trip_v, 'v')):
                        raw_msg = f'legacy-msg-{tag}-{SENTINEL_EMAIL}'.encode('utf-8')
                        oconn.execute(
                            'INSERT INTO public.cj_message_chat(scope, conversation_id, generation, epoch, last_sequence, active) '
                            'VALUES (%s, %s, %s, 1, 1, true)',
                            (sc, f'conv-{tag}', f'gen-{tag}'),
                        )
                        oconn.execute(
                            'INSERT INTO public.cj_message_receipt(scope, message_id, conversation_id, generation, sequence, run_id, input_sha256, raw_input) '
                            'VALUES (%s, %s, %s, %s, 1, %s, %s, %s)',
                            (sc, f'msg-{tag}-1', f'conv-{tag}', f'gen-{tag}', f'run-legacy-{tag}-1', sha256(raw_msg).hexdigest(), raw_msg),
                        )
                        oconn.execute(
                            'INSERT INTO public.cj_message_delivery(scope, message_id, run_id, acknowledged) VALUES (%s, %s, %s, false)',
                            (sc, f'msg-{tag}-1', f'run-legacy-{tag}-1'),
                        )
                        oconn.execute(
                            'INSERT INTO public.cj_trip_record(scope, trip_id, version, content) VALUES (%s, %s, 1, %s)',
                            (tsc, f'trip-{tag}-1', f'{{"owner":"{tag}"}}'.encode('utf-8')),
                        )
                    oconn.commit()

                # High-concurrency interleaved cross-account penetration on max_size=2 pool
                rls_probes_total = 0
                rls_cross_leaks = 0
                rls_oracle_mismatches = 0
                rls_w_denials = 0
                rls_lock = threading.Lock()
                hdr_u = auth_hdr(sub_u)
                hdr_v = auth_hdr(sub_v)
                hdr_v_spoof = auth_hdr(sub_v, {'X-CJ-Account-Scope': user_u})
                hdr_w = auth_hdr(sub_w)
                hdr_uninv = auth_hdr(sub_uninvited)

                # Pre-capture canonical 404 body for zero-oracle comparison
                canon_404_ev = rls_client.get(f'/v2/turns/{uuid.uuid4()}/events?after_seq=0', headers=hdr_v)
                canon_404_bad = rls_client.get('/v2/turns/not-a-valid-uuid/events?after_seq=0', headers=hdr_v)
                canon_404_snap = rls_client.get(f'/v2/turns/{uuid.uuid4()}/snapshot', headers=hdr_v)
                assert canon_404_ev.status_code == 404 and canon_404_ev.json() == canon_404_bad.json()
                assert canon_404_snap.status_code == 404
                http_error_bodies.extend([canon_404_ev.text, canon_404_snap.text])

                # Also exercise 401/403/415/422 with PII sentinels in headers/body to verify error responses never echo them
                r_401 = rls_client.post(
                    '/v2/turns',
                    json={'request_id': 'x'},
                    headers={'Authorization': f'Bearer {SENTINEL_API_KEY}', 'X-CJ-Account-Scope': SENTINEL_EMAIL},
                )
                r_403_uninv = rls_client.post('/v2/turns', json={'request_id': 'x'}, headers=hdr_uninv)
                r_422_pii = rls_client.post(
                    '/v2/turns',
                    json={
                        'request_id': 'req-422-pii',
                        'episode_id': 'ep-422',
                        'mode': 'preview',
                        'view': {'device_alias': 'ios-u', 'view_id': 'v', 'revision': 0},
                        'legs': [{'leg_no': 1, 'city_key': SENTINEL_ALLERGY}],
                        'focus_refs': {'subject': f'{SENTINEL_EMAIL} {SENTINEL_PASSPORT} {SENTINEL_PASSWORD}'},
                        'input_ref': SENTINEL_HOTEL_EN,
                    },
                    headers=hdr_u,
                )
                r_415_dup = rls_client.post(
                    '/v2/turns',
                    content=b'{}',
                    headers=[
                        ('Authorization', hdr_u['Authorization']),
                        ('Content-Type', 'application/json'),
                        ('Content-Encoding', 'identity'),
                        ('Content-Encoding', 'gzip'),
                    ],
                )
                assert (r_401.status_code, r_403_uninv.status_code, r_422_pii.status_code, r_415_dup.status_code) == (401, 403, 422, 415)
                http_error_bodies.extend([r_401.text, r_403_uninv.text, r_422_pii.text, r_415_dup.text])

                def _rls_worker(wid: int) -> None:
                    nonlocal rls_probes_total, rls_cross_leaks, rls_oracle_mismatches, rls_w_denials
                    leaks = 0
                    oracle_bad = 0
                    probes = 0
                    w_denies = 0
                    with TestClient(rls_asgi) as c:
                        for it in range(5):
                            # 1. V attacks U's turn via /events & /snapshot (with spoofed header)
                            r_ev = c.get(f'/v2/turns/{u_turn.turn_id}/events?after_seq=0', headers=hdr_v_spoof)
                            r_sn = c.get(f'/v2/turns/{u_turn.turn_id}/snapshot', headers=hdr_v_spoof)
                            probes += 2
                            if r_ev.status_code != 404 or r_ev.json() != canon_404_ev.json():
                                oracle_bad += 1
                            if r_sn.status_code != 404 or r_sn.json() != canon_404_snap.json():
                                oracle_bad += 1

                            # 2. U attacks V's turn & decision slots
                            r_u_atk = c.get(f'/v2/turns/{v_turn.turn_id}/events?after_seq=0', headers=hdr_u)
                            probes += 1
                            if r_u_atk.status_code != 404:
                                oracle_bad += 1
                            if rls_store.list_decision_slots(user_v, u_list_id) != []:
                                leaks += 1
                            if rls_store.list_decision_slots(user_u, v_list_id) != []:
                                leaks += 1
                            if rls_store.active_focus(user_v, 'ios-rls-u', 'v-rls-u') is not None:
                                leaks += 1
                            probes += 3

                            # 3. Direct SQL RLS probe across v4 AND legacy tables on shared max_size=2 pool!
                            with rls_pool.connection() as conn:
                                if (wid + it) % 2 == 0:
                                    my_msg, my_trip, other_msg, other_trip = user_u, trip_u, user_v, trip_v
                                else:
                                    my_msg, my_trip, other_msg, other_trip = user_v, trip_v, user_u, trip_u
                                conn.execute("SELECT set_config('cj.message_scope', %s, true), set_config('cj.trip_scope', %s, true)", (my_msg, my_trip))
                                cross_counts = conn.execute(
                                    'SELECT '
                                    '(SELECT count(*) FROM public.cj_decision_slot WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_focus_frame WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_turn_binding WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_message_chat WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_message_receipt WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_message_delivery WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_trip_record WHERE scope=%s)',
                                    (other_trip, other_trip, other_trip, other_msg, other_msg, other_msg, other_trip),
                                ).fetchone()
                                own_counts = conn.execute(
                                    'SELECT '
                                    '(SELECT count(*) FROM public.cj_message_receipt WHERE scope=%s), '
                                    '(SELECT count(*) FROM public.cj_trip_record WHERE scope=%s)',
                                    (my_msg, my_trip),
                                ).fetchone()
                                conn.rollback()
                                probes += 7
                                if cross_counts != (0, 0, 0, 0, 0, 0, 0) or own_counts != (1, 1):
                                    leaks += 1

                            # 4. Retired W denied on HTTP (403) and direct SQL (0 rows)
                            r_w = c.get(f'/v2/turns/{u_turn.turn_id}/events?after_seq=0', headers=hdr_w)
                            probes += 1
                            if r_w.status_code == 403:
                                w_denies += 1
                            else:
                                leaks += 1

                            # 5. Intentional transaction exception rollback on U -> verify zero GUC leakage!
                            with rls_pool.connection() as err_conn:
                                err_conn.execute("SELECT set_config('cj.message_scope', %s, true), set_config('cj.trip_scope', %s, true)", (user_u, trip_u))
                                try:
                                    # Trigger CHECK violation 23514 on focus frame
                                    err_conn.execute(
                                        "INSERT INTO public.cj_focus_frame(scope, fid, eid, device_alias, view_id, revision, mode, legs_json, focus_refs_json, expires_at) "
                                        "VALUES (%s, %s, %s, 'x', 'y', 1, 'bad_mode', '[]'::jsonb, '{}'::jsonb, clock_timestamp() + interval '1 hour')",
                                        (trip_u, uuid.uuid4(), uuid.uuid4()),
                                    )
                                except psycopg.Error:
                                    err_conn.rollback()
                                # Immediately inspect GUCs after rollback on the SAME physical connection!
                                post_rb = err_conn.execute(
                                    "SELECT nullif(current_setting('cj.message_scope', true), ''), "
                                    "       nullif(current_setting('cj.trip_scope', true), '')"
                                ).fetchone()
                                err_conn.rollback()
                                probes += 1
                                if post_rb != (None, None):
                                    leaks += 1

                    with rls_lock:
                        rls_probes_total += probes
                        rls_cross_leaks += leaks
                        rls_oracle_mismatches += oracle_bad
                        rls_w_denials += w_denies

                with ThreadPoolExecutor(max_workers=12) as ex:
                    for fut in [ex.submit(_rls_worker, i) for i in range(12)]:
                        fut.result()

                # Also verify mismatched double-GUC (U message_scope + V trip_scope) sees 0 v4 rows
                with rls_pool.connection() as mconn:
                    mconn.execute("SELECT set_config('cj.message_scope', %s, true), set_config('cj.trip_scope', %s, true)", (user_u, trip_v))
                    mismatch_cnt = mconn.execute(
                        'SELECT (SELECT count(*) FROM public.cj_focus_frame), (SELECT count(*) FROM public.cj_decision_slot)'
                    ).fetchone()
                    mconn.rollback()
                assert mismatch_cnt == (0, 0), mismatch_cnt

                # Verify all 5 unrelated LOGIN roles get 42501 on all 8 v4 tables,
                # and all 7 unrelated roles + PUBLIC hold zero table/column privileges.
                role_denials = 0
                for role in ZERO_ACCESS_LOGIN_ROLES:
                    with psycopg.connect(**dict(config, user=role)) as uconn:
                        for tbl in V4_ALL_TABLES:
                            try:
                                uconn.execute(f'SELECT 1 FROM public.{tbl}')
                            except psycopg.Error as exc:
                                assert exc.sqlstate == '42501', (role, tbl, exc.sqlstate)
                                role_denials += 1
                                uconn.rollback()
                            else:
                                raise AssertionError(f'role {role} unexpectedly read {tbl}')
                with owner() as oconn:
                    for role in (*ZERO_ACCESS_ROLES, 'public'):
                        for tbl in V4_ALL_TABLES:
                            for priv in ('SELECT', 'INSERT', 'UPDATE'):
                                assert oconn.execute(
                                    'SELECT has_any_column_privilege(%s, %s, %s)', (role, f'public.{tbl}', priv)
                                ).fetchone() == (False,), (role, tbl, priv)
                            for priv in ('DELETE', 'TRUNCATE'):
                                assert oconn.execute(
                                    'SELECT has_table_privilege(%s, %s, %s)', (role, f'public.{tbl}', priv)
                                ).fetchone() == (False,), (role, tbl, priv)

                rls_hygiene = _verify_pool_guc_hygiene(rls_pool, owner, expected_slots=2)
                assert rls_cross_leaks == 0 and rls_oracle_mismatches == 0 and rls_hygiene['clean']

                # ------------------------------------------------------------------
                # 3C. Memory Withdrawal Immediate Erasure (0044 non-UUID + 0083 +
                #     cj_local_cleanup cj_v4_cleanup_erase_roots + Case #28 SAVED +
                #     Full Account Physical Purge cj_v4_cleanup_purge_account)
                # ------------------------------------------------------------------
                # (1) 0044 non-UUID root fence penetration
                non_uuid_0044_root = 'mem-nonuuid-peanut-3653'
                with owner() as oconn:
                    oconn.execute(
                        "INSERT INTO public.cj_memory_erasure_fence(scope_digest, kind, reference_sha256) "
                        "VALUES (%s, 'item', %s)",
                        (_h(user_u), _h(non_uuid_0044_root)),
                    )
                    oconn.commit()

                # Blocked on outbound dispatch permit
                blocked_0044_permit = False
                try:
                    with rls_store.shared_dispatch_permit(
                        user_u,
                        DispatchChannel.LLM_REQUEST,
                        snapshot=DispatchSnapshot(
                            dispatch_id='disp-3653-0044-nonuuid',
                            account_scope=user_u,
                            principal_id=sub_u,
                            memory_epoch=2,
                            provenance=ProvenanceClosure.complete(item_root_ids=(non_uuid_0044_root,)),
                        ),
                    ):
                        pass
                except DispatchDeniedError as exc:
                    assert exc.reason == 'item_root_denied', exc.reason
                    blocked_0044_permit = True
                assert blocked_0044_permit

                # Blocked on memory extraction enqueue
                enq_list: list[Any] = []
                blocked_0044_extract = False
                try:
                    rls_store.enqueue_memory_extraction(
                        ExtractEnqueueRef(
                            account_scope=user_u,
                            run_id='run-3653-0044',
                            message_id='msg-3653-0044',
                            source_handle=non_uuid_0044_root,
                            source_version=1,
                            memory_epoch=2,
                            item_root_ids=(non_uuid_0044_root,),
                        ),
                        snapshot=DispatchSnapshot(
                            dispatch_id='disp-3653-0044-ext',
                            account_scope=user_u,
                            principal_id=sub_u,
                            memory_epoch=2,
                            provenance=ProvenanceClosure.complete(item_root_ids=(non_uuid_0044_root,)),
                            requires_consent=True,
                        ),
                        enqueue_fn=enq_list.append,
                    )
                except DispatchDeniedError as exc:
                    assert exc.reason == 'source_handle_denied', exc.reason
                    blocked_0044_extract = True
                assert blocked_0044_extract and enq_list == []

                # Blocked on emit_verified_plan_result -> emits 'stop' (never 'end')
                geo_reg = CanonicalGeoRegistry.load_default()
                off_gate = OfficialExclusiveNeutralityGate.load_default(registry=geo_reg)
                val_gz = validate_plan_projection(
                    PlanProjectionRequest(
                        plan_id='m5-0044-stop',
                        mode='single_city',
                        legs=(PlanLegSpec(leg_no=1, city_key='CN_440100', days=(1,)),),
                        nodes=(PlanNodeSpec(node_id='n1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),),
                    ),
                    geo_reg,
                    official_gate=off_gate,
                )
                t_0044 = rls_store.create_turn(
                    user_u,
                    TurnCreateRequest(
                        request_id='req-m5-0044-stop',
                        episode_id='ep_m5_0044_stop',
                        journey_id=None,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-0044', view_id='v-0044', revision=1),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=2,
                        locale='zh',
                        input_ref='in_0044',
                    ),
                )
                ev_0044 = rls_store.emit_verified_plan_result(
                    user_u, t_0044.turn_id, val_gz, item_root_ids=(non_uuid_0044_root,), require_epoch_match=False
                )
                assert [e.event_type for e in ev_0044] == ['stop']

                # Case #28 receipt redaction via 0044 non-UUID root preserves SAVED
                proj_0044_rcpt = rls_store.dispatch_committed_receipt(
                    user_u,
                    sub_u,
                    DispatchChannel.SSE_REPLAY,
                    CommittedReceipt(
                        action_id='act-0044-nonuuid-28',
                        status='SAVED',
                        trip_version=12,
                        basis_id='basis-0044-28',
                        display_fields=(
                            ReceiptDisplayField(
                                key='note',
                                text=f'无花生推荐 {SENTINEL_ALLERGY}',
                                provenance=ProvenanceClosure.complete(item_root_ids=(non_uuid_0044_root,)),
                            ),
                        ),
                    ),
                )
                assert proj_0044_rcpt.status == 'SAVED' and proj_0044_rcpt.any_redacted is True
                assert SENTINEL_ALLERGY not in proj_0044_rcpt.field_map()['note']

                # (2) Mixed privacy revocation + real cj_local_cleanup cj_v4_cleanup_erase_roots + Case #28 survival
                inv_u = TargetMatchInventory(
                    memory_items_by_target={SENTINEL_HOTEL_ZH: ('mem-3653-rosewood',)},
                    source_roots_by_target={
                        SENTINEL_DIVORCE_ZH: (str(root_u_divorce),),
                        SENTINEL_HOTEL_ZH: (str(root_u_hotel),),
                    },
                )
                split_u, rev_u = rls_store.execute_mixed_privacy_turn(
                    user_u,
                    f'忘掉{SENTINEL_DIVORCE_ZH}和{SENTINEL_HOTEL_ZH}，顺便改到第二家',
                    turn_id=u_turn.turn_id,
                    locale='zh',
                    inventory=inv_u,
                )
                assert split_u.has_privacy_command and rev_u is not None
                assert rev_u.new_memory_epoch_state.epoch == 3
                assert SENTINEL_HOTEL_ZH not in rev_u.honest_confirmation and SENTINEL_DIVORCE_ZH not in rev_u.honest_confirmation

                # Seed frozen memory cleanup op + active in_progress step and execute cj_v4_cleanup_erase_roots
                sub_u_clean = _h('m5-3653-cleanup-u')
                op_mem_u = 'op-m5-3653-mem-u'
                plan_mem_u = json.dumps(
                    {'business/trip-authoritative': {'domain_scope': trip_u, 'selection': {'kind': 'memory'}}},
                    separators=(',', ':'),
                    sort_keys=True,
                ).encode('utf-8')
                req_mem_u = json.dumps({'op': op_mem_u, 'scope': trip_u}, separators=(',', ':')).encode('utf-8')
                with owner() as oconn:
                    oconn.execute(
                        'INSERT INTO public.cj_cleanup_operation('
                        'subject_digest, operation_id, confirmation_digest, purpose, plan_digest, plan_bytes,'
                        'registry_bytes, inventory, protocol_versions, targets, blocked'
                        ") VALUES (%s, %s, %s, 'memory', %s, %s, %s, '[\"business/trip-authoritative\"]'::jsonb,"
                        "'[\"CLEANUP@1.1\"]'::jsonb, '[\"business/trip-authoritative\"]'::jsonb, false)",
                        (sub_u_clean, op_mem_u, _h('conf-' + op_mem_u), sha256(plan_mem_u).hexdigest(), plan_mem_u, b'{}'),
                    )
                    oconn.execute(
                        'INSERT INTO public.cj_cleanup_step('
                        'subject_digest, operation_id, target, invocation_id, request_digest, request_bytes, state'
                        ") VALUES (%s, %s, 'business/trip-authoritative', 'inv-m5-mem-u', %s, %s, 'in_progress')",
                        (sub_u_clean, op_mem_u, sha256(req_mem_u).hexdigest(), req_mem_u),
                    )
                    oconn.commit()

                with psycopg.connect(**dict(cleanup_cfg, autocommit=False)) as cconn:
                    cconn.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    cconn.execute(
                        "SELECT set_config('cj.cleanup_scope', %s, true),"
                        " set_config('cj.cleanup_subject', %s, true),"
                        " set_config('cj.cleanup_operation', %s, true),"
                        " set_config('cj.cleanup_purpose', 'memory', true)",
                        (trip_u, sub_u_clean, op_mem_u),
                    )
                    erase_stats = cconn.execute(
                        'SELECT public.cj_v4_cleanup_erase_roots(%s, %s)',
                        (trip_u, [root_u_hotel, root_u_divorce]),
                    ).fetchone()[0]
                    cconn.commit()
                assert erase_stats['payloads_erased'] >= 4, erase_stats

                # Verify physically 0 unerased bytes in cj_v4_payload_registry for revoked roots
                with owner() as oconn:
                    unerased_u = oconn.execute(
                        'SELECT count(*)::integer FROM public.cj_v4_payload_registry '
                        ' WHERE scope = %s AND (item_root_ids && %s::uuid[] OR rank_root_ids && %s::uuid[]) '
                        '   AND (payload_bytes IS NOT NULL OR erased_at IS NULL)',
                        (trip_u, [root_u_hotel, root_u_divorce], [root_u_hotel, root_u_divorce]),
                    ).fetchone()[0]
                assert unerased_u == 0

                # Replay JSON + SSE + /snapshot?action_id=act-3653-case28 -> 0 prose resurrection & Case #28 SAVED intact!
                r_post_json = rls_client.get(f'/v2/turns/{u_turn.turn_id}/events?after_seq=0', headers=hdr_u)
                r_post_sse = rls_client.get(
                    f'/v2/turns/{u_turn.turn_id}/events?after_seq=0',
                    headers=auth_hdr(sub_u, {'Accept': 'text/event-stream'}),
                )
                r_post_snap = rls_client.get(
                    f'/v2/turns/{u_turn.turn_id}/snapshot?action_id=act-3653-case28',
                    headers=hdr_u,
                )
                assert r_post_json.status_code == 200 and r_post_sse.status_code == 200 and r_post_snap.status_code == 200
                for body_txt in (r_post_json.text, r_post_sse.text, r_post_snap.text):
                    for forbidden in (SENTINEL_HOTEL_ZH, SENTINEL_DIVORCE_ZH, SENTINEL_HOTEL_EN):
                        assert forbidden.casefold() not in body_txt.casefold(), f'resurrection leak: {forbidden}'

                evs = {e['seq']: e for e in r_post_json.json()['events']}
                assert evs[1]['tombstone'] is True and evs[1]['payload'] is None
                assert evs[2]['tombstone'] is False and evs[2]['payload'] == {'text': '独立安静茶楼B'}
                assert evs[3]['tombstone'] is True and evs[3]['payload'] is None
                assert evs[4]['tombstone'] is False and evs[4]['redacted'] is True
                assert evs[4]['payload']['outcome'] == 'SAVED'
                assert evs[4]['payload']['action_id'] == 'act-3653-case28'
                assert evs[4]['payload']['journey_id'] == j_u
                assert evs[4]['payload']['journey_version'] == 12
                assert evs[4]['payload']['basis_id'] == 'basis-3653-28'

                snap_rec = r_post_snap.json()['action_reconciliation']
                assert snap_rec['found'] is True and snap_rec['outcome'] == 'SAVED' and snap_rec['redacted'] is True

                # Immutable slots: 1 & 3 tombstoned, 2 stays ordinal=2 intact
                slots_after = rls_store.list_decision_slots(user_u, u_list_id)
                assert [(s.ordinal, s.visible, s.tombstone) for s in slots_after] == [
                    (1, False, True),
                    (2, True, False),
                    (3, False, True),
                ]

                # (3) Full Account Physical Purge: public.cj_v4_cleanup_purge_account on SUB_P
                root_p1 = uuid.uuid4()
                root_p_rev = uuid.uuid4()
                rls_store.put_decision_slots(user_p, uuid.uuid4(), [DecisionSlotInput(1, {'venue': 'P-Temp'}, [root_p1])])
                p_turn = rls_store.create_turn(
                    user_p,
                    TurnCreateRequest(
                        request_id='req-m5-purge-p',
                        episode_id='ep_m5_purge_p',
                        journey_id=j_p,
                        mode='preview',
                        view=ViewGenerationInput(device_alias='ios-p', view_id='v-p', revision=1),
                        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                        memory_epoch=1,
                        locale='zh',
                        input_ref='in_p',
                    ),
                )
                rls_store.append_event(user_p, p_turn.turn_id, 'verified_block', {'text': 'P-Plan'}, item_root_ids=(root_p1,))
                rls_store.append_event(user_p, p_turn.turn_id, 'end', {'outcome': 'done'})
                rls_store.revoke_roots(user_p, (root_p_rev,), reason='stop_source')

                # Confirm all 7 v4 tables populated for TRIP_P before purge
                with owner() as oconn:
                    pre_purge_counts = {
                        tbl: oconn.execute(f'SELECT count(*)::integer FROM public.{tbl} WHERE scope=%s', (trip_p,)).fetchone()[0]
                        for tbl in V4_ACCOUNT_TABLES
                    }
                assert all(v >= 1 for v in pre_purge_counts.values()), pre_purge_counts

                sub_p_clean = _h('m5-3653-purge-p')
                op_acct_p = 'op-m5-3653-acct-p'
                plan_acct_p = json.dumps(
                    {'business/trip-authoritative': {'domain_scope': trip_p, 'selection': {'kind': 'account'}}},
                    separators=(',', ':'),
                    sort_keys=True,
                ).encode('utf-8')
                req_acct_p = json.dumps({'op': op_acct_p, 'scope': trip_p}, separators=(',', ':')).encode('utf-8')

                with owner() as oconn:
                    oconn.execute(
                        'INSERT INTO public.cj_cleanup_operation('
                        'subject_digest, operation_id, confirmation_digest, purpose, plan_digest, plan_bytes,'
                        'registry_bytes, inventory, protocol_versions, targets, blocked'
                        ") VALUES (%s, %s, %s, 'account', %s, %s, %s, '[\"business/trip-authoritative\"]'::jsonb,"
                        "'[\"CLEANUP@1.1\"]'::jsonb, '[\"business/trip-authoritative\"]'::jsonb, false)",
                        (sub_p_clean, op_acct_p, _h('conf-' + op_acct_p), sha256(plan_acct_p).hexdigest(), plan_acct_p, b'{}'),
                    )
                    oconn.execute(
                        'INSERT INTO public.cj_cleanup_step('
                        'subject_digest, operation_id, target, invocation_id, request_digest, request_bytes, state'
                        ") VALUES (%s, %s, 'business/trip-authoritative', 'inv-m5-acct-p', %s, %s, 'in_progress')",
                        (sub_p_clean, op_acct_p, sha256(req_acct_p).hexdigest(), req_acct_p),
                    )
                    oconn.commit()

                # Before cj_account_fence is installed -> MUST fail closed (42501)!
                with psycopg.connect(**dict(cleanup_cfg, autocommit=False)) as cconn:
                    cconn.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    cconn.execute(
                        "SELECT set_config('cj.cleanup_scope', %s, true),"
                        " set_config('cj.cleanup_subject', %s, true),"
                        " set_config('cj.cleanup_operation', %s, true),"
                        " set_config('cj.cleanup_purpose', 'account', true)",
                        (trip_p, sub_p_clean, op_acct_p),
                    )
                    try:
                        cconn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (trip_p,))
                    except psycopg.Error as exc:
                        assert exc.sqlstate == '42501', exc.sqlstate
                        purge_denied_without_fence = True
                    else:
                        purge_denied_without_fence = False
                    cconn.rollback()
                assert purge_denied_without_fence

                # Install cj_account_fence for P and execute physical purge
                with owner() as oconn:
                    oconn.execute(
                        'INSERT INTO public.cj_cleanup_request('
                        'subject_digest, operation_id, action_id, input_digest, registry_bytes, inventory,'
                        'plan_bytes, plan_digest, binding_id, phase'
                        ") VALUES (%s, %s, 'act-m5-acct-p', %s, %s, '[\"business/trip-authoritative\"]'::jsonb,"
                        "%s, %s, 'bind-p', 'confirmed')",
                        (sub_p_clean, op_acct_p, _h('in-p'), b'{}', plan_acct_p, sha256(plan_acct_p).hexdigest()),
                    )
                    oconn.execute(
                        'INSERT INTO public.cj_account_fence(subject_digest, owner_digest, operation_id, namespace_digests) '
                        'VALUES (%s, %s, %s, %s::jsonb)',
                        (sub_p_clean, _h(user_p), op_acct_p, json.dumps(sorted({_h(user_p), _h(trip_p)}))),
                    )
                    oconn.commit()

                with psycopg.connect(**dict(cleanup_cfg, autocommit=False)) as cconn:
                    cconn.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    cconn.execute(
                        "SELECT set_config('cj.cleanup_scope', %s, true),"
                        " set_config('cj.cleanup_subject', %s, true),"
                        " set_config('cj.cleanup_operation', %s, true),"
                        " set_config('cj.cleanup_purpose', 'account', true)",
                        (trip_p, sub_p_clean, op_acct_p),
                    )
                    # Cross-account purge attempt on TRIP_U MUST fail 42501
                    try:
                        cconn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (trip_u,))
                    except psycopg.Error as exc:
                        assert exc.sqlstate == '42501', exc.sqlstate
                        cross_purge_denied = True
                    else:
                        cross_purge_denied = False
                    cconn.rollback()

                    cconn.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    cconn.execute(
                        "SELECT set_config('cj.cleanup_scope', %s, true),"
                        " set_config('cj.cleanup_subject', %s, true),"
                        " set_config('cj.cleanup_operation', %s, true),"
                        " set_config('cj.cleanup_purpose', 'account', true)",
                        (trip_p, sub_p_clean, op_acct_p),
                    )
                    purge_stats = cconn.execute('SELECT public.cj_v4_cleanup_purge_account(%s)', (trip_p,)).fetchone()[0]
                    cconn.commit()
                assert cross_purge_denied

                with owner() as oconn:
                    post_purge_counts = {
                        tbl: oconn.execute(f'SELECT count(*)::integer FROM public.{tbl} WHERE scope=%s', (trip_p,)).fetchone()[0]
                        for tbl in V4_ACCOUNT_TABLES
                    }
                    u_still_present = oconn.execute(
                        'SELECT count(*)::integer FROM public.cj_turn_binding WHERE scope=%s', (trip_u,)
                    ).fetchone()[0]
                assert all(v == 0 for v in post_purge_counts.values()), post_purge_counts
                assert u_still_present >= 1

                # Retired/purged P JWT now rejected 403
                r_p_retired = rls_client.get(f'/v2/turns/{p_turn.turn_id}/snapshot', headers=auth_hdr(sub_p))
                assert r_p_retired.status_code == 403
                http_error_bodies.append(r_p_retired.text)

                # 3B. Direct redaction checks + Full-Process Structured Log PII Scan
                # Also emit synthetic audit lines through deploy.hk.lio_log and cj_trace.redact to test them live
                audit_log = logging.getLogger('cj_usage.audit')
                audit_log.info(
                    'LIO_M5_DRILL_CHECK stage=failover email=%s subject=%s text=%s',
                    SENTINEL_EMAIL,
                    SENTINEL_PASSPORT,
                    SENTINEL_ALLERGY,
                )
                trace_counts = trace_redact.Counts()
                redacted_trace = trace_redact.redact_value({
                    'email': SENTINEL_EMAIL,
                    'password': SENTINEL_PASSWORD,
                    'passport': SENTINEL_PASSPORT,
                    'allergy': SENTINEL_ALLERGY,
                    'authorization': f'Bearer {sample_jwt}',
                    'note': f'Contact {SENTINEL_EMAIL} passport {SENTINEL_PASSPORT} {SENTINEL_API_KEY} I have peanut allergy',
                }, trace_counts)
                masked_card = harness_failure.masked(
                    f'Email {SENTINEL_EMAIL} passport {SENTINEL_PASSPORT} phone 13800138000'
                )
                assert SENTINEL_EMAIL not in json.dumps(redacted_trace)
                assert SENTINEL_PASSWORD not in json.dumps(redacted_trace)
                assert SENTINEL_PASSPORT not in json.dumps(redacted_trace)
                assert SENTINEL_ALLERGY not in json.dumps(redacted_trace)
                assert SENTINEL_API_KEY not in json.dumps(redacted_trace)
                assert sample_jwt not in json.dumps(redacted_trace)
                assert SENTINEL_EMAIL not in masked_card and SENTINEL_PASSPORT not in masked_card

                # Collect all access-log & lio-log files written during Drills 1-3
                access_lines: list[str] = []
                for p in sorted(access_dir.glob('access-*.jsonl')):
                    access_lines.extend(p.read_text(encoding='utf-8').splitlines())
                lio_lines: list[str] = []
                for p in sorted(lio_dir.glob('lio-*.jsonl')):
                    lio_lines.extend(p.read_text(encoding='utf-8').splitlines())
                assert len(access_lines) >= 20, f'expected access log entries, got {len(access_lines)}'
                assert len(lio_lines) >= 1, f'expected sanitized lio_log entries, got {len(lio_lines)}'

                # Filter out the single synthetic raw audit input line on mem_log_handler (whose sanitized
                # output IS scanned in lio_lines); scan ALL genuine runtime logger lines + all sanitized sinks!
                runtime_logger_lines = [
                    line for line in mem_log_handler.lines
                    if 'LIO_M5_DRILL_CHECK' not in line
                ]
                # Also extract ALL stop-event payload bytes directly from PG17 cj_v4_payload_registry
                with owner() as oconn:
                    pg_stop_payloads = [
                        bytes(r[0]).decode('utf-8', 'replace')
                        for r in oconn.execute(
                            "SELECT p.payload_bytes FROM public.cj_turn_event e "
                            "JOIN public.cj_v4_payload_registry p ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) "
                            "WHERE e.event_type = 'stop' AND p.payload_bytes IS NOT NULL"
                        ).fetchall()
                    ]

                pii_scan = scan_texts_for_pii(
                    {
                        'python_runtime_loggers': runtime_logger_lines,
                        'hk_access_log_jsonl': access_lines,
                        'hk_lio_log_sanitized_jsonl': lio_lines,
                        'http_error_responses': http_error_bodies,
                        'fail_closed_stop_http_and_outcomes': stop_payload_texts,
                        'pg17_stop_payload_registry_bytes': pg_stop_payloads,
                        'cj_trace_redacted_output': [json.dumps(redacted_trace, ensure_ascii=False)],
                    },
                    extra_exact_tokens=tuple(set(issued_jwts[:16])),
                )
                assert pii_scan['passed'], f'PII sentinel leak detected: {pii_scan}'

                drill3_report = {
                    'passed': True,
                    'cross_account_rls': {
                        'pool_max_size': 2,
                        'concurrent_threads': 12,
                        'total_probes': rls_probes_total,
                        'cross_account_leaks': rls_cross_leaks,
                        'existence_oracle_mismatches': rls_oracle_mismatches,
                        'retired_account_w_denials': rls_w_denials,
                        'double_guc_mismatch_rows': 0,
                        'unrelated_roles_42501_denials': role_denials,
                        'post_rollback_pool_hygiene': rls_hygiene,
                    },
                    'pii_log_desensitization_scan': pii_scan,
                    'memory_erasure_and_account_purge': {
                        'erasure_0044_non_uuid_root_blocked_permit': blocked_0044_permit,
                        'erasure_0044_non_uuid_root_blocked_extract': blocked_0044_extract,
                        'erasure_0044_non_uuid_emit_stop_only': True,
                        'erasure_0044_case28_receipt_saved_redacted': True,
                        'cleanup_erase_roots_stats': erase_stats,
                        'unerased_payload_rows_remaining': unerased_u,
                        'replay_prose_resurrection_count': 0,
                        'slot_2_immutable_ordinal_preserved': True,
                        'case28_saved_receipt_intact_after_physical_erase': True,
                        'purge_denied_without_account_fence': purge_denied_without_fence,
                        'cross_account_purge_denied': cross_purge_denied,
                        'account_purge_pre_counts': pre_purge_counts,
                        'account_purge_deleted_stats': purge_stats,
                        'account_purge_post_counts': post_purge_counts,
                        'other_account_u_intact': u_still_present >= 1,
                        'purged_account_jwt_status': r_p_retired.status_code,
                    },
                }
            finally:
                rls_pool.close()

            return {
                'issue': 3653,
                'executed_at_utc': drill_started_utc,
                'environment': {
                    'pg_version': pg_version,
                    'pg_listen_addresses': listen_addr,
                    'migrations_applied': f'0001..{migrations[-1]["version"]:04d}',
                    'runtime_role': 'cj_m1_runtime',
                    'cleanup_role': 'cj_local_cleanup',
                    'storage_registry_sha256': registry_sha,
                    'external_cloud_llm_cost_usd': 0.0,
                },
                'drill_1_concurrency_stress': drill1_report,
                'drill_2_failover_and_rollback': drill2_report,
                'drill_3_security_pii_erasure': drill3_report,
                'overall_passed': bool(
                    drill1_report['passed'] and drill2_report['passed'] and drill3_report['passed']
                ),
            }
    finally:
        root_logger.removeHandler(mem_log_handler)
        root_logger.setLevel(prev_root_level)
        logging.getLogger('cj_usage.audit').removeHandler(lio_handler)


def format_markdown_summary(report: dict[str, Any]) -> str:
    env = report['environment']
    d1 = report['drill_1_concurrency_stress']
    d2 = report['drill_2_failover_and_rollback']
    d3 = report['drill_3_security_pii_erasure']
    lines = [
        f"# M5 Pre-Launch Drill Summary (Issue #{report['issue']})",
        '',
        f"- **Executed (UTC)**: `{report['executed_at_utc']}`",
        f"- **PostgreSQL**: `{env['pg_version']}` (`listen_addresses=''`, Unix socket only)",
        f"- **Migrations**: `{env['migrations_applied']}` | **Roles**: `{env['runtime_role']}`, `{env['cleanup_role']}`",
        f"- **Storage Registry SHA-256**: `{env['storage_registry_sha256']}`",
        f"- **External Cloud / LLM Cost**: `${env['external_cloud_llm_cost_usd']:.2f}`",
        f"- **Overall Result**: `{'PASS' if report['overall_passed'] else 'FAIL'}`",
        '',
        '## 1. Stepped Concurrency & PG 17.11 Pool P95 Stress',
        '',
        '| Concurrency | Requests | Throughput (RPS) | Pool Checkout P50 / P95 / P99 (ms) | E2E P50 / P95 / P99 (ms) | T_useful P50 / P95 (ms) | Error Rate | 409 Accuracy | Dirty GUC / Idle-in-TX |',
        '|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for s in d1['steps']:
        pc = s['pool_checkout']
        e2e = s['e2e_latency']
        tu = s['t_useful_latency']
        idem = s['idempotent_burst']
        hyg = s['pool_hygiene']
        lines.append(
            f"| {s['concurrency']} | {s['total_requests']} | {s['throughput_rps']:.2f} "
            f"| {pc['p50_ms']} / {pc['p95_ms']} / {pc['p99_ms']} "
            f"| {e2e['p50_ms']} / {e2e['p95_ms']} / {e2e['p99_ms']} "
            f"| {tu['p50_ms']} / {tu['p95_ms']} "
            f"| {s['error_rate_pct']:.3f}% "
            f"| {idem['conflict_409_accuracy_pct']:.1f}% ({idem['conflict_409_ok']}/{idem['conflict_409_total']}) "
            f"| {hyg['dirty_guc_connections']} / {hyg['idle_in_tx_sessions']} |"
        )
    lines.extend([
        '',
        '## 2. Single-Supplier Failover & Rollback Matrix',
        '',
        '| Scenario | Error Code | Verified Blocks | T_useful | Legacy Entries | Supplier Switched | Dup Billing Prevented | Result |',
        '|---|---|---:|---:|---:|---|---|---|',
    ])
    for row in d2['fault_scenarios']:
        lines.append(
            f"| `{row['scenario']}` | `{row['error_code']}` | {row['verified_block_count']} "
            f"| `{row['t_useful_ms']}` | {row['legacy_planning_entry_count']} "
            f"| `{row['supplier_switched']}` | `{row['duplicate_billing_prevented']}` "
            f"| {'PASS' if row['passed'] else 'FAIL'} |"
        )
    rls = d3['cross_account_rls']
    pii = d3['pii_log_desensitization_scan']
    era = d3['memory_erasure_and_account_purge']
    lines.extend([
        '',
        '## 3. Security, PII Desensitization & Immediate Erasure Penetration',
        '',
        f"- **Cross-Account RLS (`max_size={rls['pool_max_size']}`, {rls['concurrent_threads']} threads)**: "
        f"`{rls['total_probes']}` probes, `{rls['cross_account_leaks']}` leaks, "
        f"`{rls['existence_oracle_mismatches']}` oracle mismatches, `{rls['unrelated_roles_42501_denials']}` role `42501` denials, "
        f"post-rollback dirty GUCs = `{rls['post_rollback_pool_hygiene']['dirty_guc_connections']}`.",
        f"- **Structured Log / HTTP / PG Stop PII Scan**: `{pii['total_lines_scanned']}` lines scanned across "
        f"`{len(pii['surfaces_scanned'])}` surfaces -> `{pii['leak_count']}` leaks (`{'PASS' if pii['passed'] else 'FAIL'}`).",
        f"- **Immediate Memory Erasure & Account Purge**: 0044 non-UUID root blocked, "
        f"`cj_v4_cleanup_erase_roots` erased `{era['cleanup_erase_roots_stats']['payloads_erased']}` payloads "
        f"(`{era['unerased_payload_rows_remaining']}` remaining), Case #28 `SAVED` receipt preserved, "
        f"`cj_v4_cleanup_purge_account` zeroed all 7 v4 tables for target account while preserving other accounts.",
    ])
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='G2C M5 Pre-Launch Stress, Failover & Security Drill (#3653)')
    parser.add_argument('--steps', default='6,8,10,12', help='Comma-separated concurrency steps (default: 6,8,10,12)')
    parser.add_argument('--rounds-per-worker', type=int, default=4, help='Turn+replay rounds per worker per step')
    parser.add_argument('--pool-max', type=int, default=8, help='Constrained runtime pool max_size (default: 8)')
    parser.add_argument('--port', type=int, default=55948, help='Private PG Unix-socket port')
    parser.add_argument('--json-out', type=Path, default=None, help='Optional path to write full JSON report')
    parser.add_argument('--md-out', type=Path, default=None, help='Optional path to write Markdown summary')
    args = parser.parse_args(argv)

    steps = tuple(int(x.strip()) for x in args.steps.split(',') if x.strip())
    if not steps or any(s < 1 for s in steps):
        raise SystemExit('--steps must contain positive integers')
    if args.rounds_per_worker < 1 or args.pool_max < 1:
        raise SystemExit('--rounds-per-worker and --pool-max must be >= 1')

    report = run_all_drills(
        steps=steps,
        rounds_per_worker=args.rounds_per_worker,
        pool_max=args.pool_max,
        port=args.port,
    )
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown_summary(report), encoding='utf-8')

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['overall_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
