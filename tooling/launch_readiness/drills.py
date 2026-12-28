"""Pre-launch load/P95, provider failover/rollback, and security drill harness (#3653).

Reuses real G2C guards and contracts without modifying production code:
  - cj_api.public_launch_guard (anti-abuse, quota, suspension, daily LLM cost breaker)
  - cj_api.commerce.orders.pii_guard (passport/PAN/CVV detection & redaction, DOB key guard)
  - cj_api.external_guard (CircuitBreaker)
  - cj_api.travel_provider (check_status, SupplierPaymentRequired, PluginError)
  - cj_agent.provider (M4_SUPPLIERS: deepseek, dashscope)
  - cj_api.lio_harness.failure (CONSERVATIVE plain fallback)
  - cj_api.lio_safety_gate (id_mask under CJ_LIO_HARNESS_PII_MASK=1)
  - cj_api.worker_concurrency (PEAK_CONNECTIONS, effective_concurrency)
  - cj_api.supabase_test_database (POOL_MAX, LARGE_POOL_MAX, XLARGE_POOL_MAX, checkout logs)
  - deploy.hk.lio_log (sanitize)

Safety invariants:
  - Defaults to --dry-run (zero outbound network traffic).
  - Live HTTP requests to ANY non-loopback host are refused unless BOTH an exact
    --allow-target-host match (no wildcards) AND --confirm-drill are supplied.
  - Zero raw PII, credentials, or matched secret substrings are ever emitted in
    reports, logs, or exception messages.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import ipaddress
import json
import logging
import math
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import urlsplit

from cj_agent.provider import M4_SUPPLIERS
from cj_api.commerce.orders.pii_guard import (
    REDACTED,
    SensitiveDataError,
    _CARD_CANDIDATE_RE,
    _CVV_LABEL_RE,
    _PASSPORT_LABEL_RE,
    _PASSPORT_TOKEN_RE,
    _luhn_valid,
    assert_no_sensitive_data,
    find_sensitive_reason,
    is_dob_key,
    normalize_key_snake,
    redact_for_log,
)
from cj_api.external_guard import CircuitBreaker
from cj_api.lio_harness.failure import CONSERVATIVE
from cj_api.lio_safety_gate import id_mask
from cj_api.public_launch_guard import (
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GlobalDailyCostConfig,
    RegistrationAbuseConfig,
    RegistrationAbuseGuard,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    USD_TO_MICRO_USD,
    hash_identifier,
    normalize_email,
)
from cj_api.supabase_test_database import LARGE_POOL_MAX, POOL_MAX, XLARGE_POOL_MAX
from cj_api.travel_provider import PluginError, SupplierPaymentRequired, check_status
from cj_api.worker_concurrency import PEAK_CONNECTIONS, effective_concurrency
from deploy.hk.lio_log import sanitize as sanitize_lio_line

VERSION = 'G2C-launch-readiness-drills.1'
DRY_RUN_DEFAULT = True
ALLOWED_MODEL_PROVIDERS: frozenset[str] = frozenset(M4_SUPPLIERS.keys())
DEFAULT_ADMIN_CONNECTION_RESERVE = 10
MAX_HTTP_DISCARD_BYTES = 65_536
MAX_LOAD_REQUESTS = 10_000
MAX_LOAD_CONCURRENCY = 200
CORE_RLS_MIGRATIONS: tuple[str, ...] = (
    '0011_local_runtime_rls.sql',
    '0015_memory_runtime_rls.sql',
    '0044_memory_item_erasure.sql',
    '0045_memory_payload_erasure.sql',
)

_SHA40_RE = re.compile(r'^[0-9a-f]{40}$', re.ASCII)
_IMAGE_ID_RE = re.compile(r'^sha256:[0-9a-f]{64}$', re.ASCII)
_COMPOSE_ASSIGNMENT_RE = re.compile(r'^(CJ_BETA_IMAGE|CJ_BETA_OPERATOR_IMAGE)=([^\s]+)$')
_OPERATOR_IMAGE_RE = re.compile(r'^g2c-beta-operator:[0-9a-f]{40}$', re.ASCII)
_WORKER_PROVIDER_RE = re.compile(r'(?m)^CJ_MODEL_PROVIDER=([^\s]+)$')
_OPAQUE_ID_INLINE_RE = re.compile(
    r'(?<![A-Za-z0-9_])(?:co|cl|sb|ac|ed|er|med)_[0-9a-f]{32}(?![A-Za-z0-9_])',
    re.ASCII,
)
_EMAIL_RE = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9.-])')
_CN_MOBILE_RE = re.compile(r'(?<!\d)(?:\+?86[\s-]?)?(1[3-9]\d[\s-]?\d{4}[\s-]?\d{4})(?!\d)')
_CREDENTIAL_RE = re.compile(
    r'(?i)(?:\bBearer\s+(?!\[REDACTED\])[A-Za-z0-9._~+/=-]{12,}'
    r'|\bsk-[A-Za-z0-9_-]{16,}'
    r'|\bAIza[0-9A-Za-z_-]{20,}'
    r'|\bCJ_(?:MODEL_API_KEY|DEEPSEEK_API_KEY|AMAP_WEB_KEY|BETA_CONFIRMATION_B64|BETA_HISTORY_B64|'
    r'BETA_SIGNING_PRIVATE_B64|SUPABASE_RUNTIME_URI|SUPABASE_CLEANUP_URI)\s*[:=]\s*(?!\[REDACTED\])\S+'
    r'|\b(?:[a-z][a-z0-9_]*_)?(?:password|passwd)\s*[:=]\s*(?!\[REDACTED\])\S+)'
)
_CREDENTIAL_KEY_RE = re.compile(r'(?i)(?:^|[_.\s-])(?:password|passwd|pwd)(?:$|[_.\s-])')
_LABELED_IP_RE = re.compile(
    r'(?i)\b(?:ip|client|client_ip|remote|remote_addr|addr|x-forwarded-for)\s*[:=]\s*'
    r'(\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]{3,39})'
)
_LIO_MARKER_RE = re.compile(r'(?:^|[\s:])(LIO_[A-Z0-9_]+)(?:\s|$)')
_LIO_FORBIDDEN_TOKEN_RE = re.compile(
    r'(?:^|\s)(?:subject|scope|user|user_id|text|content|prompt|reply|answer|detail|'
    r'[a-z][a-z0-9_]*(?:_subject|_scope|_text|_content|_prompt))=\S+'
)
_DB_CHECKOUT_SUMMARY_RE = re.compile(
    r'M4_DB_CHECKOUT_SUMMARY\s+pooled=(true|false)\s+count=(\d+)\s+'
    r'p50_ms=([0-9]+(?:\.[0-9]+)?)\s+p95_ms=([0-9]+(?:\.[0-9]+)?)\s+max_ms=([0-9]+(?:\.[0-9]+)?)'
)
_DB_CHECKOUT_SLOW_RE = re.compile(
    r'M4_DB_CHECKOUT_SLOW\s+pid=(\d+)\s+pooled=(true|false)\s+elapsed_ms=([0-9]+(?:\.[0-9]+)?)'
)
_SQL_ENABLE_RLS_RE = re.compile(
    r'(?i)\bALTER\s+TABLE\s+(?:public\.)?([a-z_][a-z0-9_]*)\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY\b'
)
_SQL_FORCE_RLS_RE = re.compile(
    r'(?i)\bALTER\s+TABLE\s+(?:public\.)?([a-z_][a-z0-9_]*)\s+FORCE\s+ROW\s+LEVEL\s+SECURITY\b'
)
_SQL_CREATE_POLICY_RE = re.compile(
    r'(?i)\bCREATE\s+POLICY\s+[a-z_][a-z0-9_]*\s+ON\s+(?:public\.)?([a-z_][a-z0-9_]*)\b'
)
_SQL_DYNAMIC_POLICY_RE = re.compile(r'(?i)\bEXECUTE\s+format\(\s*\'\s*CREATE\s+POLICY\b')


class TargetAuthorizationError(ValueError):
    """Raised when a live load drill targets an unauthorized non-loopback host."""


@dataclass(frozen=True)
class TargetValidation:
    scheme: str
    hostname: str
    port: int | None
    path: str
    is_loopback: bool
    mode: str  # 'dry_run' | 'loopback_live' | 'authorized_live'


@dataclass(frozen=True)
class LoadSample:
    elapsed_ms: float
    ok: bool
    status_code: int = 200
    error_code: str | None = None


@dataclass(frozen=True)
class PercentileReport:
    count: int
    ok_count: int
    error_count: int
    error_rate: float
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    rps: float


@dataclass(frozen=True)
class LoadGateThresholds:
    max_p95_ms: float = 2000.0
    max_db_checkout_p95_ms: float = 50.0
    max_error_rate: float = 0.01
    min_headroom_connections: int = DEFAULT_ADMIN_CONNECTION_RESERVE


@dataclass(frozen=True)
class PoolCapacityAssessment:
    api_pool_size: int
    worker_pool_size: int
    pg_max_connections: int
    configured_worker_concurrency: int
    effective_worker_concurrency: int
    peak_connections_per_scope: int
    reserved_admin_connections: int
    total_reserved_connections: int
    headroom_connections: int
    api_pool_tier: str
    worker_pool_tier: str
    fits_max_connections: bool
    warnings: tuple[str, ...]
    # Codex S01 full connection budget components: (P + Δ) × A + W + D + L + X + R
    api_processes: int = 1
    rolling_overlap_processes: int = 0
    delivery_listener_connections: int = 0
    aux_listener_connections: int = 0
    run_lease_out_of_pool_connections: int = 0
    total_api_connections: int = 0
    total_out_of_pool_connections: int = 0


@dataclass(frozen=True)
class ProviderStepOutcome:
    served_by: str
    status_code: int
    degraded: bool
    failover_triggered: bool
    primary_state: str
    fallback_state: str
    error_code: str | None = None
    fallback_text: str | None = None


@dataclass(frozen=True)
class FailoverDrillSummary:
    execution_mode: str
    live_provider_auto_failover_wired: bool
    scenarios: dict[str, dict[str, Any]]
    rollback_verification: dict[str, Any]
    gate_passed: bool


# ---------------------------------------------------------------------------
# Safety / Double-Gate Target Authorization
# ---------------------------------------------------------------------------

def _is_loopback_host(hostname: str) -> bool:
    lower = hostname.strip().lower()
    if lower == 'localhost':
        return True
    try:
        addr = ipaddress.ip_address(lower)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_loopback
    return addr.is_loopback


def validate_target_url(
    url: str,
    *,
    dry_run: bool = DRY_RUN_DEFAULT,
    allow_target_host: str | None = None,
    confirm_drill: bool = False,
) -> TargetValidation:
    """Validate load-test target URL under strict dry-run / loopback / double-gate rules."""
    if type(dry_run) is not bool:
        raise TargetAuthorizationError('invalid_dry_run_flag')
    if type(url) is not str or not url.strip():
        raise TargetAuthorizationError('invalid_target_url')
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() for ch in url):
        raise TargetAuthorizationError('control_or_whitespace_in_url_forbidden')
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https'):
        raise TargetAuthorizationError('unsupported_scheme')
    if parsed.username is not None or parsed.password is not None:
        raise TargetAuthorizationError('credentials_in_url_forbidden')
    hostname = parsed.hostname
    if not hostname or any(ch.isspace() for ch in hostname):
        raise TargetAuthorizationError('missing_target_host')
    if '%' in hostname:
        raise TargetAuthorizationError('ipv6_zone_id_forbidden')
    try:
        port = parsed.port
    except ValueError:
        raise TargetAuthorizationError('invalid_target_port') from None

    normalized_host = hostname.lower()
    is_loopback = _is_loopback_host(normalized_host)
    path = parsed.path or '/'
    if parsed.query:
        path = f'{path}?{parsed.query}'

    if dry_run:
        return TargetValidation(
            scheme=parsed.scheme,
            hostname=normalized_host,
            port=port,
            path=path,
            is_loopback=is_loopback,
            mode='dry_run',
        )

    if is_loopback:
        return TargetValidation(
            scheme=parsed.scheme,
            hostname=normalized_host,
            port=port,
            path=path,
            is_loopback=True,
            mode='loopback_live',
        )

    if not allow_target_host or not allow_target_host.strip():
        raise TargetAuthorizationError('non_loopback_requires_allow_host')
    allowed = allow_target_host.strip().lower()
    if '*' in allowed or allowed != normalized_host:
        raise TargetAuthorizationError('allow_target_host_mismatch')
    if confirm_drill is not True:
        raise TargetAuthorizationError('non_loopback_requires_confirm_drill')

    return TargetValidation(
        scheme=parsed.scheme,
        hostname=normalized_host,
        port=port,
        path=path,
        is_loopback=False,
        mode='authorized_live',
    )


# ---------------------------------------------------------------------------
# 1. Concurrency Load & Postgres Connection Pool P95 Harness
# ---------------------------------------------------------------------------

def percentile_nearest_rank(sorted_values: Sequence[float], q: float) -> float:
    """Compute exact nearest-rank percentile on a non-empty ascending sequence."""
    if not sorted_values:
        raise ValueError('sorted_values must not be empty')
    if not math.isfinite(q) or q <= 0.0 or q > 1.0:
        raise ValueError('quantile q must be in (0, 1]')
    idx = min(len(sorted_values) - 1, max(0, math.ceil(q * len(sorted_values)) - 1))
    return float(sorted_values[idx])


def summarize_samples(samples: Sequence[LoadSample], *, duration_s: float) -> PercentileReport:
    """Aggregate latency samples into P50/P95/P99, error rate, and RPS."""
    if not samples:
        raise ValueError('samples must not be empty')
    latencies = sorted(max(0.0, float(s.elapsed_ms)) for s in samples)
    for val in latencies:
        if not math.isfinite(val):
            raise ValueError('sample elapsed_ms must be finite')
    count = len(samples)
    ok_count = sum(1 for s in samples if s.ok)
    error_count = count - ok_count
    safe_duration = max(float(duration_s), 1e-9)
    return PercentileReport(
        count=count,
        ok_count=ok_count,
        error_count=error_count,
        error_rate=round(error_count / count, 6),
        min_ms=round(latencies[0], 3),
        p50_ms=round(percentile_nearest_rank(latencies, 0.50), 3),
        p95_ms=round(percentile_nearest_rank(latencies, 0.95), 3),
        p99_ms=round(percentile_nearest_rank(latencies, 0.99), 3),
        max_ms=round(latencies[-1], 3),
        rps=round(count / safe_duration, 3),
    )


def _pool_tier(size: int) -> str:
    if size <= POOL_MAX:
        return 'standard'
    if size <= LARGE_POOL_MAX:
        return 'large'
    if size <= XLARGE_POOL_MAX:
        return 'xlarge'
    return 'over_limit'


def assess_pool_capacity(
    *,
    api_pool_size: int,
    worker_pool_size: int,
    pg_max_connections: int = 100,
    configured_worker_concurrency: int = 1,
    reserved_admin_connections: int = DEFAULT_ADMIN_CONNECTION_RESERVE,
    api_processes: int = 1,
    rolling_overlap_processes: int = 0,
    delivery_listener_connections: int = 0,
    aux_listener_connections: int = 0,
    run_lease_out_of_pool_connections: int = 0,
) -> PoolCapacityAssessment:
    """Evaluate full PG connection budget: (P + Δ) × A + W + D + L + X + R <= pg_max_connections.

    Codex S01: accounts for multi-process API replicas (`api_processes = P`), rolling-deploy overlap
    (`rolling_overlap_processes = Δ`), worker pool (`W`), delivery listener (`D`), auxiliary listeners
    (`L`), out-of-pool RUN-lease connections (`X`), and admin reserve (`R`). Fails closed whenever
    total reserved connections exceed `pg_max_connections`.
    """
    if (
        min(api_pool_size, worker_pool_size, pg_max_connections, configured_worker_concurrency, api_processes) < 1
        or min(
            reserved_admin_connections,
            rolling_overlap_processes,
            delivery_listener_connections,
            aux_listener_connections,
            run_lease_out_of_pool_connections,
        ) < 0
    ):
        raise ValueError('pool capacity parameters must be positive ints (reserve/overlap/listeners >= 0)')

    effective = effective_concurrency(configured_worker_concurrency, worker_pool_size)
    total_api = (api_processes + rolling_overlap_processes) * api_pool_size
    total_out_of_pool = (
        delivery_listener_connections
        + aux_listener_connections
        + run_lease_out_of_pool_connections
    )
    total_reserved = total_api + worker_pool_size + total_out_of_pool + reserved_admin_connections
    headroom = pg_max_connections - total_reserved
    api_tier = _pool_tier(api_pool_size)
    worker_tier = _pool_tier(worker_pool_size)
    warnings: list[str] = []

    if api_tier == 'over_limit':
        warnings.append(f'api_pool_exceeds_xlarge_max:{XLARGE_POOL_MAX}')
    elif api_tier == 'large':
        warnings.append('api_pool_requires_CJ_BETA_DB_POOL_LARGE=1')
    elif api_tier == 'xlarge':
        warnings.append('api_pool_requires_CJ_BETA_DB_POOL_XLARGE=1')

    if worker_tier == 'over_limit':
        warnings.append(f'worker_pool_exceeds_xlarge_max:{XLARGE_POOL_MAX}')
    elif worker_tier == 'large':
        warnings.append('worker_pool_requires_CJ_BETA_DB_POOL_LARGE=1')
    elif worker_tier == 'xlarge':
        warnings.append('worker_pool_requires_CJ_BETA_DB_POOL_XLARGE=1')

    if configured_worker_concurrency > effective:
        warnings.append(
            f'worker_concurrency_capped_by_pool:{configured_worker_concurrency}->{effective}'
        )
    if headroom < 0:
        warnings.append('pool_plus_reserve_exceeds_pg_max_connections')

    fits = headroom >= 0 and api_tier != 'over_limit' and worker_tier != 'over_limit'
    return PoolCapacityAssessment(
        api_pool_size=api_pool_size,
        worker_pool_size=worker_pool_size,
        pg_max_connections=pg_max_connections,
        configured_worker_concurrency=configured_worker_concurrency,
        effective_worker_concurrency=effective,
        peak_connections_per_scope=PEAK_CONNECTIONS,
        reserved_admin_connections=reserved_admin_connections,
        total_reserved_connections=total_reserved,
        headroom_connections=headroom,
        api_pool_tier=api_tier,
        worker_pool_tier=worker_tier,
        fits_max_connections=fits,
        warnings=tuple(warnings),
        api_processes=api_processes,
        rolling_overlap_processes=rolling_overlap_processes,
        delivery_listener_connections=delivery_listener_connections,
        aux_listener_connections=aux_listener_connections,
        run_lease_out_of_pool_connections=run_lease_out_of_pool_connections,
        total_api_connections=total_api,
        total_out_of_pool_connections=total_out_of_pool,
    )


def parse_db_checkout_logs(
    lines: Iterable[str],
    *,
    max_p95_ms: float = 50.0,
) -> dict[str, Any]:
    """Parse real M4_DB_CHECKOUT_SUMMARY and M4_DB_CHECKOUT_SLOW log lines."""
    summary_count = 0
    total_checkouts = 0
    slow_count = 0
    worst_p95_ms = 0.0
    worst_max_ms = 0.0
    by_mode: dict[str, dict[str, float | int]] = {
        'pooled': {'summaries': 0, 'checkouts': 0, 'worst_p95_ms': 0.0, 'worst_max_ms': 0.0, 'slow_count': 0},
        'unpooled': {'summaries': 0, 'checkouts': 0, 'worst_p95_ms': 0.0, 'worst_max_ms': 0.0, 'slow_count': 0},
    }

    for line in lines:
        m_sum = _DB_CHECKOUT_SUMMARY_RE.search(line)
        if m_sum is not None:
            mode = 'pooled' if m_sum.group(1) == 'true' else 'unpooled'
            count = int(m_sum.group(2))
            p95 = float(m_sum.group(4))
            mx = float(m_sum.group(5))
            summary_count += 1
            total_checkouts += count
            worst_p95_ms = max(worst_p95_ms, p95)
            worst_max_ms = max(worst_max_ms, mx)
            bucket = by_mode[mode]
            bucket['summaries'] = int(bucket['summaries']) + 1
            bucket['checkouts'] = int(bucket['checkouts']) + count
            bucket['worst_p95_ms'] = round(max(float(bucket['worst_p95_ms']), p95), 3)
            bucket['worst_max_ms'] = round(max(float(bucket['worst_max_ms']), mx), 3)
            continue
        m_slow = _DB_CHECKOUT_SLOW_RE.search(line)
        if m_slow is not None:
            mode = 'pooled' if m_slow.group(2) == 'true' else 'unpooled'
            elapsed = float(m_slow.group(3))
            slow_count += 1
            worst_max_ms = max(worst_max_ms, elapsed)
            bucket = by_mode[mode]
            bucket['slow_count'] = int(bucket['slow_count']) + 1
            bucket['worst_max_ms'] = round(max(float(bucket['worst_max_ms']), elapsed), 3)

    gate_passed = (
        summary_count > 0
        and total_checkouts > 0
        and worst_p95_ms <= max_p95_ms
        and slow_count == 0
    )
    return {
        'summary_lines': summary_count,
        'total_checkouts': total_checkouts,
        'slow_events': slow_count,
        'worst_p95_ms': round(worst_p95_ms, 3),
        'worst_max_ms': round(worst_max_ms, 3),
        'max_p95_threshold_ms': max_p95_ms,
        'by_mode': by_mode,
        'gate_passed': gate_passed,
    }


def make_http_load_invoker(
    target_url: str,
    *,
    dry_run: bool = DRY_RUN_DEFAULT,
    allow_target_host: str | None = None,
    confirm_drill: bool = False,
    timeout_s: float = 10.0,
) -> tuple[TargetValidation, Callable[[int], LoadSample]]:
    """Build a bounded GET invoker after passing validate_target_url double-gating."""
    if not math.isfinite(timeout_s) or timeout_s <= 0:
        raise ValueError('timeout_s must be positive and finite')
    validation = validate_target_url(
        target_url,
        dry_run=dry_run,
        allow_target_host=allow_target_host,
        confirm_drill=confirm_drill,
    )
    if validation.mode == 'dry_run':
        return validation, lambda _idx: LoadSample(elapsed_ms=0.0, ok=True, status_code=200)

    request_path = validation.path
    host = validation.hostname
    port = validation.port
    use_tls = validation.scheme == 'https'

    def _invoke(_idx: int) -> LoadSample:
        started = time.monotonic()
        conn: HTTPConnection | None = None
        try:
            if use_tls:
                conn = HTTPSConnection(host, port=port, timeout=timeout_s)
            else:
                conn = HTTPConnection(host, port=port, timeout=timeout_s)
            conn.request(
                'GET',
                request_path,
                headers={'Accept': 'application/json', 'User-Agent': 'G2C-launch-drill/1'},
            )
            resp = conn.getresponse()
            # Bound and discard body immediately so zero PII/payload is kept in memory or logs.
            remaining = MAX_HTTP_DISCARD_BYTES
            while remaining > 0:
                chunk = resp.read(min(8192, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
            elapsed_ms = (time.monotonic() - started) * 1000.0
            status = int(resp.status)
            ok = 200 <= status < 300
            return LoadSample(
                elapsed_ms=elapsed_ms,
                ok=ok,
                status_code=status,
                error_code=None if ok else f'http_{status}',
            )
        except TimeoutError:
            return LoadSample(
                elapsed_ms=(time.monotonic() - started) * 1000.0,
                ok=False,
                status_code=504,
                error_code='timeout',
            )
        except (HTTPException, OSError):
            return LoadSample(
                elapsed_ms=(time.monotonic() - started) * 1000.0,
                ok=False,
                status_code=502,
                error_code='transport_error',
            )
        finally:
            if conn is not None:
                conn.close()

    return validation, _invoke


def run_concurrent_load_drill(
    invoke: Callable[[int], LoadSample],
    *,
    total_requests: int,
    concurrency: int,
    mode: str = 'dry_run',
    clock: Callable[[], float] = time.monotonic,
    thresholds: LoadGateThresholds | None = None,
) -> dict[str, Any]:
    """Execute bounded concurrent requests via injected invoke callable and gate P95/errors."""
    if type(total_requests) is not int or not (1 <= total_requests <= MAX_LOAD_REQUESTS):
        raise ValueError(f'total_requests must be an int in [1, {MAX_LOAD_REQUESTS}]')
    if type(concurrency) is not int or not (1 <= concurrency <= MAX_LOAD_CONCURRENCY):
        raise ValueError(f'concurrency must be an int in [1, {MAX_LOAD_CONCURRENCY}]')
    limits = LoadGateThresholds() if thresholds is None else thresholds
    workers = min(concurrency, total_requests)

    def _safe_call(idx: int) -> LoadSample:
        t0 = clock()
        try:
            sample = invoke(idx)
        except Exception as exc:
            return LoadSample(
                elapsed_ms=max(0.0, (clock() - t0) * 1000.0),
                ok=False,
                status_code=500,
                error_code=type(exc).__name__,
            )
        return sample

    wall_start = clock()
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='g2c-load-drill') as pool:
        samples = list(pool.map(_safe_call, range(total_requests)))
    duration_s = max(0.0, clock() - wall_start)
    report = summarize_samples(samples, duration_s=duration_s)
    status_counts = dict(sorted((str(k), v) for k, v in Counter(s.status_code for s in samples).items()))
    error_codes = dict(sorted(Counter(s.error_code for s in samples if s.error_code).items()))

    gate_failures: list[str] = []
    if report.p95_ms > limits.max_p95_ms:
        gate_failures.append(f'p95_exceeded:{report.p95_ms}>{limits.max_p95_ms}')
    if report.error_rate > limits.max_error_rate:
        gate_failures.append(f'error_rate_exceeded:{report.error_rate}>{limits.max_error_rate}')

    return {
        'version': VERSION,
        'mode': mode,
        'total_requests': total_requests,
        'concurrency': workers,
        'duration_s': round(duration_s, 6),
        'percentiles': asdict(report),
        'status_counts': status_counts,
        'error_codes': error_codes,
        'thresholds': {
            'max_p95_ms': limits.max_p95_ms,
            'max_error_rate': limits.max_error_rate,
        },
        'gate_passed': not gate_failures,
        'gate_failures': gate_failures,
    }


def run_pool_contention_benchmark(
    *,
    pool_size: int,
    concurrency: int,
    total_ops: int,
    hold_ms: float = 0.0,
    acquire_timeout_s: float = 2.0,
    max_wait_p95_ms: float = 50.0,
) -> dict[str, Any]:
    """Offline bounded semaphore benchmark modeling checkout queuing and peak occupancy."""
    if min(pool_size, concurrency, total_ops) < 1:
        raise ValueError('pool_size, concurrency, and total_ops must be positive ints')
    if hold_ms < 0 or not math.isfinite(hold_ms):
        raise ValueError('hold_ms must be non-negative and finite')
    if acquire_timeout_s <= 0 or not math.isfinite(acquire_timeout_s):
        raise ValueError('acquire_timeout_s must be positive and finite')

    sem = threading.BoundedSemaphore(pool_size)
    lock = threading.Lock()
    active = 0
    peak_active = 0
    hold_s = hold_ms / 1000.0

    def _checkout(_idx: int) -> LoadSample:
        nonlocal active, peak_active
        started = time.monotonic()
        acquired = sem.acquire(timeout=acquire_timeout_s)
        wait_ms = (time.monotonic() - started) * 1000.0
        if not acquired:
            return LoadSample(elapsed_ms=wait_ms, ok=False, status_code=503, error_code='pool_timeout')
        try:
            with lock:
                active += 1
                if active > peak_active:
                    peak_active = active
            if hold_s > 0:
                time.sleep(hold_s)
        finally:
            with lock:
                active -= 1
            sem.release()
        return LoadSample(elapsed_ms=wait_ms, ok=True, status_code=200)

    result = run_concurrent_load_drill(
        _checkout,
        total_requests=total_ops,
        concurrency=concurrency,
        mode='simulated_pool_contention',
        thresholds=LoadGateThresholds(max_p95_ms=max_wait_p95_ms, max_error_rate=0.0),
    )
    result['pool_size'] = pool_size
    result['peak_active'] = peak_active
    result['bounded_invariant_ok'] = peak_active <= pool_size
    if peak_active > pool_size:
        result['gate_passed'] = False
        result['gate_failures'].append('peak_active_exceeded_pool_size')
    return result


# ---------------------------------------------------------------------------
# 2. Provider Failover (402 / Timeout / 429) & Rollback Drill Orchestrator
# ---------------------------------------------------------------------------

def classify_supplier_outcome(status_code: int | None, *, timed_out: bool = False) -> str:
    """Classify upstream status using real cj_api.travel_provider.check_status."""
    if timed_out or status_code == 504:
        return 'supplier_timeout'
    if status_code is None:
        return 'supplier_unavailable'
    try:
        check_status(status_code)
    except SupplierPaymentRequired:
        return 'payment_required'
    except PluginError as exc:
        return exc.code
    return 'ok'


class ProviderFailoverOrchestrator:
    """Failover drill state machine backed by real CircuitBreaker and GlobalDailyCostBreaker.

    Note: backend/cj_api/real_services.py currently selects CJ_MODEL_PROVIDER statically per
    process (dashscope or deepseek). This orchestrator validates the failover policy and
    circuit-breaking invariants deterministically for launch-readiness drills.
    """

    def __init__(
        self,
        *,
        primary_supplier: str = 'deepseek',
        fallback_supplier: str = 'dashscope',
        failures_to_open: int = 2,
        open_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        cost_breaker: GlobalDailyCostBreaker | None = None,
    ) -> None:
        if primary_supplier not in ALLOWED_MODEL_PROVIDERS:
            raise ValueError(f'unsupported primary supplier: {primary_supplier}')
        if fallback_supplier not in ALLOWED_MODEL_PROVIDERS:
            raise ValueError(f'unsupported fallback supplier: {fallback_supplier}')
        if primary_supplier == fallback_supplier:
            raise ValueError('primary and fallback suppliers must differ')
        self.primary_supplier = primary_supplier
        self.fallback_supplier = fallback_supplier
        self.primary_breaker = CircuitBreaker(failures_to_open, open_seconds, clock=clock)
        self.fallback_breaker = CircuitBreaker(failures_to_open, open_seconds, clock=clock)
        self.cost_breaker = cost_breaker

    def _trip_immediately(self, breaker: CircuitBreaker) -> None:
        for _ in range(breaker.failures):
            breaker.record(False)
            if breaker.state == 'open':
                return

    def _invoke_one(
        self,
        supplier: str,
        breaker: CircuitBreaker,
        call_fn: Callable[[str], int],
    ) -> tuple[bool, int, str]:
        if not breaker.allow():
            return False, 503, 'breaker_open'
        try:
            status = int(call_fn(supplier))
        except TimeoutError:
            breaker.record(False)
            return False, 504, 'supplier_timeout'
        except SupplierPaymentRequired:
            self._trip_immediately(breaker)
            return False, 402, 'payment_required'
        except PluginError as exc:
            if exc.status == 402:
                self._trip_immediately(breaker)
                return False, 402, 'payment_required'
            breaker.record(False)
            return False, exc.status, exc.code
        except Exception:
            breaker.record(False)
            return False, 502, 'supplier_unavailable'

        reason = classify_supplier_outcome(status)
        if reason == 'ok':
            breaker.record(True)
            return True, 200, 'ok'
        if reason == 'payment_required':
            # Exhausted balance will not recover on retry; open breaker immediately.
            self._trip_immediately(breaker)
            return False, status, reason
        breaker.record(False)
        return False, status, reason

    def execute(
        self,
        call_fn: Callable[[str], int],
        *,
        estimated_micro_usd: int = 0,
        locale: str = 'en',
    ) -> ProviderStepOutcome:
        """Attempt primary supplier, fail over to fallback, else return conservative reply."""
        if self.cost_breaker is not None:
            budget_decision = self.cost_breaker.check(estimated_micro_usd=estimated_micro_usd)
            if not budget_decision.allowed:
                return ProviderStepOutcome(
                    served_by='cost_breaker',
                    status_code=budget_decision.status_code,
                    degraded=True,
                    failover_triggered=False,
                    primary_state=self.primary_breaker.state,
                    fallback_state=self.fallback_breaker.state,
                    error_code=budget_decision.code,
                )

        ok, status, reason = self._invoke_one(self.primary_supplier, self.primary_breaker, call_fn)
        if ok:
            if self.cost_breaker is not None and estimated_micro_usd > 0:
                self.cost_breaker.record_cost_micro_usd(estimated_micro_usd)
            return ProviderStepOutcome(
                served_by=self.primary_supplier,
                status_code=200,
                degraded=False,
                failover_triggered=False,
                primary_state=self.primary_breaker.state,
                fallback_state=self.fallback_breaker.state,
            )

        fb_ok, fb_status, fb_reason = self._invoke_one(
            self.fallback_supplier, self.fallback_breaker, call_fn
        )
        if fb_ok:
            if self.cost_breaker is not None and estimated_micro_usd > 0:
                self.cost_breaker.record_cost_micro_usd(estimated_micro_usd)
            return ProviderStepOutcome(
                served_by=self.fallback_supplier,
                status_code=200,
                degraded=True,
                failover_triggered=True,
                primary_state=self.primary_breaker.state,
                fallback_state=self.fallback_breaker.state,
                error_code=reason,
            )

        copy_locale = 'zh' if locale == 'zh' else 'en'
        return ProviderStepOutcome(
            served_by='conservative_fallback',
            status_code=fb_status,
            degraded=True,
            failover_triggered=True,
            primary_state=self.primary_breaker.state,
            fallback_state=self.fallback_breaker.state,
            error_code=f'all_providers_unavailable:{reason}/{fb_reason}',
            fallback_text=CONSERVATIVE[copy_locale],
        )


def verify_rollback_plan(
    *,
    current_source: str,
    target_source: str,
    env_text: str,
    current_image_id: str,
    rollback_image_id: str,
    pending_count: int = 0,
    active_count: int = 0,
    background_active: int = 0,
    memory_inflight: int = 0,
    worker_env_text: str | None = None,
    model_provider_override: str | None = None,
) -> dict[str, Any]:
    """Validate an application_release_host.py-compatible compose.env rollback without mutating disk.

    In HK production, compose.env is pure LF and contains only CJ_BETA_IMAGE and
    CJ_BETA_OPERATOR_IMAGE; CJ_MODEL_PROVIDER lives in worker.env.
    """
    failures: list[str] = []
    if _SHA40_RE.fullmatch(current_source) is None:
        failures.append('invalid_current_source_sha')
    if _SHA40_RE.fullmatch(target_source) is None:
        failures.append('invalid_target_source_sha')
    if current_source == target_source:
        failures.append('rollback_target_equals_current')
    if (
        _IMAGE_ID_RE.fullmatch(current_image_id) is None
        or _IMAGE_ID_RE.fullmatch(rollback_image_id) is None
        or current_image_id == rollback_image_id
    ):
        failures.append('invalid_or_identical_image_ids')
    if any(
        type(n) is not int or n != 0
        for n in (pending_count, active_count, background_active, memory_inflight)
    ):
        failures.append('drain_not_empty')
    if model_provider_override is not None and model_provider_override not in ALLOWED_MODEL_PROVIDERS:
        failures.append('invalid_model_provider_override')

    selectors: dict[str, str] = {}
    if '\r' in env_text:
        failures.append('non_lf_compose_env')
    else:
        for raw_line in env_text.splitlines():
            if not raw_line.strip() or raw_line.startswith('#'):
                continue
            match = _COMPOSE_ASSIGNMENT_RE.fullmatch(raw_line)
            if match is None:
                key_hint = raw_line.split('=', 1)[0].strip()
                if key_hint == 'CJ_MODEL_PROVIDER':
                    failures.append('model_provider_forbidden_in_compose_env')
                else:
                    failures.append('unexpected_compose_env_line')
                continue
            key, value = match.group(1), match.group(2)
            if key in selectors:
                failures.append(f'duplicate_compose_selector:{key}')
                continue
            selectors[key] = value
        if set(selectors) != {'CJ_BETA_IMAGE', 'CJ_BETA_OPERATOR_IMAGE'}:
            failures.append('incomplete_compose_selectors')
        else:
            if selectors['CJ_BETA_IMAGE'] != f'g2c-beta:{current_source}':
                failures.append('compose_image_source_mismatch')
            if _OPERATOR_IMAGE_RE.fullmatch(selectors['CJ_BETA_OPERATOR_IMAGE']) is None:
                failures.append('invalid_operator_image_selector')

    worker_provider_before: str | None = None
    if worker_env_text is not None:
        if '\r' in worker_env_text:
            failures.append('non_lf_worker_env')
        else:
            provider_matches = _WORKER_PROVIDER_RE.findall(worker_env_text)
            if len(provider_matches) > 1:
                failures.append('duplicate_worker_model_provider')
            elif len(provider_matches) == 1:
                worker_provider_before = provider_matches[0]
                if worker_provider_before not in ALLOWED_MODEL_PROVIDERS:
                    failures.append('invalid_worker_model_provider')

    if failures:
        return {
            'gate_passed': False,
            'failures': failures,
            'current_source': current_source,
            'target_source': target_source,
            'model_provider_env_file': 'worker.env',
            'roundtrip_symmetric': False,
        }

    rolled_back = re.sub(
        r'(?m)^CJ_BETA_IMAGE=g2c-beta:' + re.escape(current_source) + r'$',
        'CJ_BETA_IMAGE=g2c-beta:' + target_source,
        env_text,
    )
    restored = re.sub(
        r'(?m)^CJ_BETA_IMAGE=g2c-beta:' + re.escape(target_source) + r'$',
        'CJ_BETA_IMAGE=g2c-beta:' + current_source,
        rolled_back,
    )
    sha_before = hashlib.sha256(env_text.encode('utf-8')).hexdigest()
    sha_after = hashlib.sha256(rolled_back.encode('utf-8')).hexdigest()
    sha_restored = hashlib.sha256(restored.encode('utf-8')).hexdigest()
    symmetric = (
        sha_before == sha_restored
        and sha_before != sha_after
        and f'CJ_BETA_OPERATOR_IMAGE={selectors["CJ_BETA_OPERATOR_IMAGE"]}' in rolled_back.splitlines()
    )
    if not symmetric:
        failures.append('roundtrip_sha_mismatch')

    return {
        'gate_passed': not failures,
        'failures': failures,
        'current_source': current_source,
        'target_source': target_source,
        'model_provider_env_file': 'worker.env',
        'worker_env_model_provider_before': worker_provider_before,
        'model_provider_override': model_provider_override,
        'compose_env_sha256_before': sha_before,
        'compose_env_sha256_after': sha_after,
        'roundtrip_symmetric': symmetric,
    }


def run_failover_and_rollback_drill() -> FailoverDrillSummary:
    """Run deterministic offline failover (402, timeout, total outage, budget cap, recovery) + rollback drill."""
    now = [1000.0]
    clock = lambda: now[0]
    scenarios: dict[str, dict[str, Any]] = {}

    # 1. Primary HTTP 402 (insufficient balance) -> immediate breaker open -> failover to dashscope.
    orch_402 = ProviderFailoverOrchestrator(failures_to_open=2, open_seconds=30.0, clock=clock)
    calls_402: list[str] = []
    out_402_a = orch_402.execute(lambda s: (calls_402.append(s), 402 if s == 'deepseek' else 200)[1])
    out_402_b = orch_402.execute(lambda s: (calls_402.append(s), 200)[1])
    scenarios['primary_402_failover'] = {
        'first': asdict(out_402_a),
        'second_bypassed_primary': asdict(out_402_b),
        'calls': calls_402,
        'passed': (
            out_402_a.served_by == 'dashscope'
            and out_402_a.failover_triggered
            and out_402_a.primary_state == 'open'
            and out_402_b.served_by == 'dashscope'
            and calls_402 == ['deepseek', 'dashscope', 'dashscope']
        ),
    }

    # 2. Primary timeout -> opens after threshold -> failover to dashscope, then half-open recovery.
    now_to = [2000.0]
    orch_to = ProviderFailoverOrchestrator(failures_to_open=2, open_seconds=30.0, clock=lambda: now_to[0])
    def _timeout_twice(supplier: str) -> int:
        if supplier == 'deepseek':
            raise TimeoutError()
        return 200
    t1 = orch_to.execute(_timeout_twice)
    t2 = orch_to.execute(_timeout_twice)
    now_to[0] += 31.0
    t3 = orch_to.execute(lambda _s: 200)
    scenarios['primary_timeout_failover_and_recovery'] = {
        'first': asdict(t1),
        'second_opened': asdict(t2),
        'recovered_after_open_window': asdict(t3),
        'passed': (
            t1.served_by == 'dashscope'
            and t1.primary_state == 'closed'
            and t2.served_by == 'dashscope'
            and t2.primary_state == 'open'
            and t3.served_by == 'deepseek'
            and not t3.degraded
            and t3.primary_state == 'closed'
        ),
    }

    # 3. Total dual-provider outage -> conservative plain fallback.
    orch_out = ProviderFailoverOrchestrator(failures_to_open=1, open_seconds=30.0, clock=clock)
    both_down = orch_out.execute(lambda _s: 503, locale='zh')
    scenarios['dual_provider_outage_conservative'] = {
        'outcome': asdict(both_down),
        'passed': (
            both_down.served_by == 'conservative_fallback'
            and both_down.fallback_text == CONSERVATIVE['zh']
            and both_down.error_code is not None
            and both_down.error_code.startswith('all_providers_unavailable:')
        ),
    }

    # 4. Daily LLM cost breaker blocks calls BEFORE touching any provider.
    breaker = GlobalDailyCostBreaker(
        GlobalDailyCostConfig(daily_budget_micro_usd=USD_TO_MICRO_USD, warn_ratio=Decimal('0.8')),
        wall_clock=lambda: datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc),
    )
    breaker.record_cost_micro_usd(USD_TO_MICRO_USD)
    orch_cost = ProviderFailoverOrchestrator(cost_breaker=breaker, clock=clock)
    cost_calls: list[str] = []
    cost_out = orch_cost.execute(lambda s: (cost_calls.append(s), 200)[1])
    scenarios['cost_breaker_blocks_before_provider'] = {
        'outcome': asdict(cost_out),
        'provider_calls': len(cost_calls),
        'passed': (
            cost_out.served_by == 'cost_breaker'
            and cost_out.status_code == 503
            and cost_out.error_code == 'service_budget_paused'
            and len(cost_calls) == 0
        ),
    }

    # 5. Simulated compose.env one-click rollback verification (mirrors application_release_host.py).
    # compose.env holds only CJ_BETA_IMAGE / CJ_BETA_OPERATOR_IMAGE (LF); CJ_MODEL_PROVIDER lives in worker.env.
    cur_sha = 'a' * 40
    old_sha = 'b' * 40
    op_sha = 'c' * 40
    synthetic_compose_env = (
        f'CJ_BETA_IMAGE=g2c-beta:{cur_sha}\n'
        f'CJ_BETA_OPERATOR_IMAGE=g2c-beta-operator:{op_sha}\n'
    )
    synthetic_worker_env = 'CJ_MODEL_PROVIDER=deepseek\n'
    rollback = verify_rollback_plan(
        current_source=cur_sha,
        target_source=old_sha,
        env_text=synthetic_compose_env,
        worker_env_text=synthetic_worker_env,
        current_image_id='sha256:' + '1' * 64,
        rollback_image_id='sha256:' + '2' * 64,
        pending_count=0,
        active_count=0,
        background_active=0,
        memory_inflight=0,
        model_provider_override='dashscope',
    )

    gate_passed = all(s['passed'] for s in scenarios.values()) and rollback['gate_passed']
    return FailoverDrillSummary(
        execution_mode='simulated_offline',
        live_provider_auto_failover_wired=False,
        scenarios=scenarios,
        rollback_verification=rollback,
        gate_passed=gate_passed,
    )


# ---------------------------------------------------------------------------
# 3. Security, PII Log Scanner & Static RLS / Erasure Policy Audit
# ---------------------------------------------------------------------------

def _is_credential_key(raw_key: str) -> bool:
    lower = raw_key.strip().lower()
    snake = normalize_key_snake(raw_key)
    return bool(_CREDENTIAL_KEY_RE.search(lower) or _CREDENTIAL_KEY_RE.search(snake))


def _has_lio_forbidden_token(text: str) -> bool:
    for match in _LIO_MARKER_RE.finditer(text):
        if _LIO_FORBIDDEN_TOKEN_RE.search(text[match.start(1):]):
            return True
    return False


def _scan_json_keys(obj: Any, *, line_number: int, findings: list[dict[str, Any]]) -> None:
    if isinstance(obj, Mapping):
        for raw_key, value in obj.items():
            key = str(raw_key)
            if is_dob_key(key):
                findings.append({'line_number': line_number, 'category': 'dob_key_detected', 'source': 'json_key'})
            if _is_credential_key(key) and value != REDACTED:
                findings.append({'line_number': line_number, 'category': 'credential_detected', 'source': 'json_key'})
                continue
            try:
                assert_no_sensitive_data({key: value}, context='log_json')
            except SensitiveDataError:
                reason = find_sensitive_reason(str(value)) if isinstance(value, str) else None
                cat = reason if reason is not None else 'sensitive_key_detected'
                findings.append({'line_number': line_number, 'category': cat, 'source': 'json_key'})
                continue
            if isinstance(value, (Mapping, list)):
                _scan_json_keys(value, line_number=line_number, findings=findings)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (Mapping, list)):
                _scan_json_keys(item, line_number=line_number, findings=findings)


def _has_non_loopback_labeled_ip(text: str) -> bool:
    for match in _LABELED_IP_RE.finditer(text):
        candidate = match.group(1)
        if not _is_loopback_host(candidate):
            try:
                ipaddress.ip_address(candidate)
            except ValueError:
                continue
            return True
    return False


def _find_all_sensitive_reasons(text: str) -> list[str]:
    """Return all distinct pii_guard violation categories present in text (no early stop)."""
    reasons: list[str] = []
    if not text:
        return reasons
    if _CVV_LABEL_RE.search(text):
        reasons.append('cvv_detected')
    if _PASSPORT_LABEL_RE.search(text) or _PASSPORT_TOKEN_RE.search(text):
        reasons.append('passport_detected')
    for match in _CARD_CANDIDATE_RE.finditer(text):
        digits = match.group(1).replace(' ', '').replace('-', '')
        if _luhn_valid(digits):
            reasons.append('payment_card_detected')
            break
    # Keep parity if pii_guard adds a new rule not listed above.
    primary = find_sensitive_reason(text)
    if primary is not None and primary not in reasons:
        reasons.append(primary)
    return reasons


def scan_log_lines_for_pii(lines: Iterable[str]) -> dict[str, Any]:
    """Scan log lines for PII, credentials, DOB keys, and raw LIO_ tokens without echoing secrets."""
    scanned = 0
    findings: list[dict[str, Any]] = []

    for idx, raw_line in enumerate(lines, start=1):
        scanned += 1
        line = raw_line.rstrip('\r\n')
        if not line:
            continue

        # Strip exact internal 32-hex commerce IDs (commit ae462e9af) before PAN scanning.
        scrubbed = _OPAQUE_ID_INLINE_RE.sub('opaque_id', line)
        line_cats: set[str] = set()

        stripped = line.lstrip()
        if (stripped.startswith('{') and stripped.endswith('}')) or (
            stripped.startswith('[') and stripped.endswith(']')
        ):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                parsed = None
            if isinstance(parsed, (dict, list)):
                json_findings: list[dict[str, Any]] = []
                _scan_json_keys(parsed, line_number=idx, findings=json_findings)
                for item in json_findings:
                    if item['category'] not in line_cats:
                        line_cats.add(item['category'])
                        findings.append(item)
                # Inspect nested 'line' inside deploy.hk.lio_log JSONL records (object or array).
                records = parsed if isinstance(parsed, list) else [parsed]
                for record in records:
                    if isinstance(record, dict):
                        nested_line = record.get('line')
                        if isinstance(nested_line, str) and _has_lio_forbidden_token(nested_line):
                            if 'lio_forbidden_token' not in line_cats:
                                findings.append({
                                    'line_number': idx,
                                    'category': 'lio_forbidden_token',
                                    'source': 'lio_log',
                                })
                                line_cats.add('lio_forbidden_token')

        for reason in _find_all_sensitive_reasons(scrubbed):
            if reason not in line_cats:
                line_cats.add(reason)
                findings.append({'line_number': idx, 'category': reason, 'source': 'text'})

        if _EMAIL_RE.search(scrubbed):
            findings.append({'line_number': idx, 'category': 'email_detected', 'source': 'text'})
        if _CN_MOBILE_RE.search(scrubbed):
            findings.append({'line_number': idx, 'category': 'phone_detected', 'source': 'text'})
        if 'credential_detected' not in line_cats and _CREDENTIAL_RE.search(scrubbed):
            line_cats.add('credential_detected')
            findings.append({'line_number': idx, 'category': 'credential_detected', 'source': 'text'})
        if _has_non_loopback_labeled_ip(scrubbed):
            findings.append({'line_number': idx, 'category': 'raw_ip_detected', 'source': 'text'})
        if _has_lio_forbidden_token(stripped):
            if 'lio_forbidden_token' not in line_cats:
                findings.append({
                    'line_number': idx,
                    'category': 'lio_forbidden_token',
                    'source': 'lio_log',
                })

    counts = dict(sorted(Counter(item['category'] for item in findings).items()))
    return {
        'lines_scanned': scanned,
        'finding_count': len(findings),
        'clean': len(findings) == 0,
        'categories': counts,
        'findings': findings,
    }


def verify_rls_and_erasure_migrations(migrations_dir: Path) -> dict[str, Any]:
    """Static read-only verification of core RLS & memory erasure SQL migrations."""
    missing: list[str] = []
    enabled_tables: set[str] = set()
    forced_tables: set[str] = set()
    policy_tables: set[str] = set()
    dynamic_policy_files: list[str] = []

    for name in CORE_RLS_MIGRATIONS:
        path = migrations_dir / name
        if not path.is_file():
            missing.append(name)
            continue
        sql = path.read_text(encoding='utf-8')
        enabled_tables.update(m.lower() for m in _SQL_ENABLE_RLS_RE.findall(sql))
        forced_tables.update(m.lower() for m in _SQL_FORCE_RLS_RE.findall(sql))
        policy_tables.update(m.lower() for m in _SQL_CREATE_POLICY_RE.findall(sql))
        if _SQL_DYNAMIC_POLICY_RE.search(sql):
            dynamic_policy_files.append(name)

    tables_without_policy = sorted(enabled_tables - policy_tables)
    tables_without_force = sorted(enabled_tables - forced_tables)
    erasure_tables_covered = (
        'cj_memory_erasure_fence' in policy_tables and 'cj_memory_erasure_manifest' in policy_tables
    )
    gate_passed = (
        not missing
        and not tables_without_policy
        and not tables_without_force
        and erasure_tables_covered
        and len(enabled_tables) > 0
    )
    return {
        'migrations_checked': list(CORE_RLS_MIGRATIONS),
        'missing_migrations': missing,
        'rls_enabled_count': len(enabled_tables),
        'rls_forced_count': len(forced_tables),
        'policy_table_count': len(policy_tables),
        'dynamic_policy_files': dynamic_policy_files,
        'tables_without_policy': tables_without_policy,
        'tables_without_force': tables_without_force,
        'erasure_tables_covered': erasure_tables_covered,
        'db_live_rls_probe_executed': False,
        'gate_passed': gate_passed,
    }


def _make_luhn_pan(prefix15: str) -> str:
    total = 0
    for idx, ch in enumerate(reversed(prefix15)):
        num = int(ch)
        if idx % 2 == 0:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    check = (10 - (total % 10)) % 10
    return prefix15 + str(check)


def run_security_penetration_smoke(
    *,
    log_samples: Iterable[str] | None = None,
    migrations_dir: Path | None = None,
) -> dict[str, Any]:
    """Offline cross-module security, PII redaction, anti-abuse, and RLS policy smoke."""
    synthetic_passport = 'E' + '12345678'
    synthetic_pan = _make_luhn_pan('400000000000001')
    synthetic_cvv = '842'
    synthetic_email = 'penetration.check@example.invalid'
    synthetic_ip = '203.0.113.77'
    synthetic_subject = 'subj-penetration-001'
    checks: dict[str, bool] = {}

    # 1. pii_guard blocks and redacts without echoing secrets.
    try:
        assert_no_sensitive_data({'passportNo': synthetic_passport, 'cardNumber': synthetic_pan, 'cvv': synthetic_cvv})
        checks['pii_guard_blocks_raw'] = False
    except SensitiveDataError as exc:
        msg = str(exc)
        checks['pii_guard_blocks_raw'] = (
            synthetic_passport not in msg and synthetic_pan not in msg and synthetic_cvv not in msg
        )

    redacted_payload = redact_for_log({
        'note': f'pp={synthetic_passport} pan={synthetic_pan} cvv={synthetic_cvv}',
        'passportNo': synthetic_passport,
    })
    redacted_text = json.dumps(redacted_payload)
    checks['pii_guard_redacts_cleanly'] = (
        REDACTED in redacted_text
        and synthetic_passport not in redacted_text
        and synthetic_pan not in redacted_text
        and synthetic_cvv not in redacted_text
    )

    # 2. lio_safety_gate.id_mask under CJ_LIO_HARNESS_PII_MASK=1.
    prev_mask = os.environ.get('CJ_LIO_HARNESS_PII_MASK')
    os.environ['CJ_LIO_HARNESS_PII_MASK'] = '1'
    try:
        masked_prompt = id_mask(f'my passport is {synthetic_passport} and card {synthetic_pan}')
    finally:
        if prev_mask is None:
            os.environ.pop('CJ_LIO_HARNESS_PII_MASK', None)
        else:
            os.environ['CJ_LIO_HARNESS_PII_MASK'] = prev_mask
    checks['lio_id_mask_hides_pii'] = (
        synthetic_passport not in masked_prompt and synthetic_pan not in masked_prompt
    )

    # 3. deploy.hk.lio_log.sanitize strips sensitive tokens and hashes IDs.
    sanitized_lio = sanitize_lio_line(
        f'LIO_PIPELINE_REFUSED run_id=run-123 subject={synthetic_subject} prompt=secret status=503'
    )
    checks['lio_log_sanitize_strips_pii'] = (
        sanitized_lio is not None
        and synthetic_subject not in sanitized_lio
        and 'prompt=' not in sanitized_lio
        and 'run-123' not in sanitized_lio
        and 'status=503' in sanitized_lio
    )

    # 4. public_launch_guard anti-abuse, suspension traversal block, deletion exemption, fail-closed $0 budget.
    reg_guard = RegistrationAbuseGuard(
        RegistrationAbuseConfig(ip_hourly_limit=1, ip_daily_limit=5, email_cooldown_seconds=60, email_daily_limit=5)
    )
    capture_records: list[str] = []

    class _MemHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            capture_records.append(record.getMessage())

    audit_logger = logging.getLogger('cj_usage.audit')
    mem_handler = _MemHandler()
    prev_level = audit_logger.level
    audit_logger.addHandler(mem_handler)
    audit_logger.setLevel(logging.INFO)
    try:
        d1 = reg_guard.check_and_record(synthetic_ip, synthetic_email)
        d2 = reg_guard.check_and_record(synthetic_ip, synthetic_email)
        quota_guard = FreeTierQuotaGuard.from_env(
            {SWITCH_BLOCKED_SUBJECTS_JSON: json.dumps([synthetic_subject])},
            wall_clock=lambda: datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc),
        )
        blocked_chat = quota_guard.check_and_record(synthetic_subject, action='chat_turn', path='/v1/messages')
        blocked_trav = quota_guard.check_and_record(synthetic_subject, action='http', path='/v1/orders/../chat')
        exempt_delete = quota_guard.check_and_record(synthetic_subject, action='account_delete', path='/v1/account/delete')
        default_cost = GlobalDailyCostBreaker.from_env({})
        cost_decision = default_cost.check()
    finally:
        audit_logger.removeHandler(mem_handler)
        audit_logger.setLevel(prev_level)

    audit_joined = '\n'.join(capture_records)
    checks['public_guard_rate_limit_and_fail_closed'] = (
        d1.allowed
        and (not d2.allowed and d2.status_code == 429)
        and (not blocked_chat.allowed and blocked_chat.status_code == 403)
        and (not blocked_trav.allowed and blocked_trav.status_code == 403)
        and exempt_delete.allowed
        and (not cost_decision.allowed and cost_decision.status_code == 503 and cost_decision.code == 'service_budget_paused')
    )
    checks['public_guard_zero_pii_in_audit'] = (
        synthetic_ip not in audit_joined
        and synthetic_email not in audit_joined
        and synthetic_subject not in audit_joined
        and hash_identifier(normalize_email(synthetic_email)) in audit_joined
    )

    # 5. PII log scanner catches planted leaks without echoing them, and passes clean sanitized logs.
    planted_scan = scan_log_lines_for_pii([
        f'ERR passport={synthetic_passport} ip={synthetic_ip}',
        json.dumps({'event': 'debug', 'cardNumber': synthetic_pan, 'email': synthetic_email}),
        f'LIO_DEBUG subject={synthetic_subject} status=200',
    ])
    planted_json = json.dumps(planted_scan)
    checks['log_scanner_detects_leaks_without_echo'] = (
        not planted_scan['clean']
        and planted_scan['finding_count'] >= 4
        and synthetic_passport not in planted_json
        and synthetic_pan not in planted_json
        and synthetic_email not in planted_json
        and synthetic_ip not in planted_json
        and synthetic_subject not in planted_json
    )

    clean_lines = list(log_samples) if log_samples is not None else [
        sanitized_lio or 'LIO_OK status=200',
        f'order_id=co_{"a1b2" * 8} status=200',
        f'M4_DB_CHECKOUT_SUMMARY pooled=true count=120 p50_ms=1.200 p95_ms=8.500 max_ms=19.400',
        *capture_records,
    ]
    clean_scan = scan_log_lines_for_pii(clean_lines)
    checks['clean_logs_pass_scanner'] = clean_scan['clean']

    # 6. Static SQL audit of core RLS & memory erasure migrations.
    resolved_migrations = (
        Path(__file__).resolve().parents[2] / 'backend' / 'migrations'
        if migrations_dir is None
        else Path(migrations_dir)
    )
    rls_audit = verify_rls_and_erasure_migrations(resolved_migrations)
    checks['rls_and_erasure_migrations_valid'] = rls_audit['gate_passed']

    return {
        'version': VERSION,
        'checks': checks,
        'clean_log_scan': clean_scan,
        'rls_static_audit': rls_audit,
        'db_live_rls_probe_executed': False,
        'gate_passed': all(checks.values()),
    }


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def _write_exclusive_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='write JSON report to a new 0600 file (never overwrites)')
    sub = parser.add_subparsers(dest='command')

    sub.add_parser('all', help='run full offline readiness suite (default)')

    load_p = sub.add_parser('load', help='run concurrent load drill (dry-run by default)')
    load_p.add_argument('--target-url', default='http://127.0.0.1:8765/health/ready')
    load_p.add_argument('--requests', type=int, default=40, help=f'total requests (1..{MAX_LOAD_REQUESTS})')
    load_p.add_argument('--concurrency', type=int, default=8, help=f'concurrent workers (1..{MAX_LOAD_CONCURRENCY})')
    load_p.add_argument('--live', action='store_true', help='send actual HTTP requests (double-gated for non-loopback)')
    load_p.add_argument('--allow-target-host', default=None, help='exact hostname allowed for non-loopback live drill')
    load_p.add_argument('--confirm-drill', action='store_true', help='explicit confirmation for non-loopback live drill')
    load_p.add_argument('--max-p95-ms', type=float, default=2000.0)
    load_p.add_argument('--max-error-rate', type=float, default=0.01)
    load_p.add_argument('--timeout-s', type=float, default=10.0)

    pool_p = sub.add_parser('pool-check', help='assess Postgres pool capacity & optional checkout logs')
    pool_p.add_argument('--api-pool', type=int, default=8)
    pool_p.add_argument('--api-processes', type=int, default=1)
    pool_p.add_argument('--rolling-overlap', type=int, default=0)
    pool_p.add_argument('--worker-pool', type=int, default=28)
    pool_p.add_argument('--delivery-listener-conns', type=int, default=0)
    pool_p.add_argument('--aux-listener-conns', type=int, default=0)
    pool_p.add_argument('--run-lease-conns', type=int, default=0)
    pool_p.add_argument('--pg-max-connections', type=int, default=100)
    pool_p.add_argument('--worker-concurrency', type=int, default=4)
    pool_p.add_argument('--db-log', type=Path, default=None)
    pool_p.add_argument('--max-db-p95-ms', type=float, default=50.0)

    sub.add_parser('failover-drill', help='run deterministic provider failover & rollback verification drill')

    scan_p = sub.add_parser('scan-logs', help='scan logs for PII/credentials without echoing secrets')
    scan_p.add_argument('--input', type=Path, default=None, help='input log file (defaults to stdin)')

    sub.add_parser('security-smoke', help='run offline security, PII, anti-abuse, and RLS policy smoke')
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    cmd = args.command or 'all'

    try:
        if cmd == 'load':
            validation, invoker = make_http_load_invoker(
                args.target_url,
                dry_run=not args.live,
                allow_target_host=args.allow_target_host,
                confirm_drill=args.confirm_drill,
                timeout_s=args.timeout_s,
            )
            result = run_concurrent_load_drill(
                invoker,
                total_requests=args.requests,
                concurrency=args.concurrency,
                mode=validation.mode,
                thresholds=LoadGateThresholds(
                    max_p95_ms=args.max_p95_ms,
                    max_error_rate=args.max_error_rate,
                ),
            )
            result['target'] = asdict(validation)
            ok = bool(result['gate_passed'])
        elif cmd == 'pool-check':
            capacity = assess_pool_capacity(
                api_pool_size=args.api_pool,
                worker_pool_size=args.worker_pool,
                pg_max_connections=args.pg_max_connections,
                configured_worker_concurrency=args.worker_concurrency,
                api_processes=args.api_processes,
                rolling_overlap_processes=args.rolling_overlap,
                delivery_listener_connections=args.delivery_listener_conns,
                aux_listener_connections=args.aux_listener_conns,
                run_lease_out_of_pool_connections=args.run_lease_conns,
            )
            checkout_report = None
            if args.db_log is not None:
                with args.db_log.open('r', encoding='utf-8', errors='replace') as fh:
                    checkout_report = parse_db_checkout_logs(fh, max_p95_ms=args.max_db_p95_ms)
            ok = capacity.fits_max_connections and (True if checkout_report is None else checkout_report['gate_passed'])
            result = {
                'version': VERSION,
                'capacity': asdict(capacity),
                'checkout_logs': checkout_report,
                'gate_passed': ok,
            }
        elif cmd == 'failover-drill':
            summary = run_failover_and_rollback_drill()
            result = asdict(summary)
            ok = summary.gate_passed
        elif cmd == 'scan-logs':
            if args.input is not None:
                with args.input.open('r', encoding='utf-8', errors='replace') as fh:
                    result = scan_log_lines_for_pii(fh)
            else:
                result = scan_log_lines_for_pii(sys.stdin)
            result['version'] = VERSION
            ok = bool(result['clean'])
        elif cmd == 'security-smoke':
            result = run_security_penetration_smoke()
            ok = bool(result['gate_passed'])
        else:  # 'all'
            capacity = assess_pool_capacity(
                api_pool_size=8,
                worker_pool_size=28,
                pg_max_connections=100,
                configured_worker_concurrency=4,
            )
            pool_bench = run_pool_contention_benchmark(
                pool_size=8, concurrency=16, total_ops=64, hold_ms=0.0, max_wait_p95_ms=50.0
            )
            dry_load = run_concurrent_load_drill(
                lambda _i: LoadSample(elapsed_ms=0.0, ok=True, status_code=200),
                total_requests=40,
                concurrency=8,
                mode='dry_run',
            )
            failover = asdict(run_failover_and_rollback_drill())
            security = run_security_penetration_smoke()
            ok = (
                capacity.fits_max_connections
                and pool_bench['gate_passed']
                and dry_load['gate_passed']
                and failover['gate_passed']
                and security['gate_passed']
            )
            result = {
                'version': VERSION,
                'mode': 'offline_suite',
                'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'pool_capacity_baseline': asdict(capacity),
                'pool_contention_benchmark': pool_bench,
                'load_drill_dry_run': dry_load,
                'failover_and_rollback_drill': failover,
                'security_penetration_smoke': security,
                'gate_passed': ok,
            }
    except TargetAuthorizationError as exc:
        print(json.dumps({'version': VERSION, 'error': 'target_unauthorized', 'reason': str(exc)}, sort_keys=True))
        return 2
    except (OSError, ValueError) as exc:
        print(json.dumps({'version': VERSION, 'error': type(exc).__name__}, sort_keys=True))
        return 2

    if args.output is not None:
        _write_exclusive_json(args.output, result)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
