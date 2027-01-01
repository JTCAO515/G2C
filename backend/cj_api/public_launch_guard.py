"""Public-launch anti-abuse, free-tier quota, suspension, and global LLM daily cost breaker (#3648).

Standalone, thread-safe guard module with pluggable storage protocols and bounded in-memory
defaults. Intentionally decoupled from backend/cj_api/local_app.py so the main entrypoint can
wire it in cleanly in a follow-up integration step.

Security & compliance invariants:
  - Fail-closed on invalid environment values, malformed JSON blocklists, invalid inputs, and
    unconfigured LLM daily budgets (default budget is 0 USD -> 503 service_budget_paused).
  - Zero PII in logs, alerts, and snapshots: email, IP, and subject identifiers are normalized
    and hashed with truncated SHA-256 before logging or storage in default memory stores.
  - Raw environment values are never echoed into logs or exception messages.
  - Suspended/blocked accounts return 403 account_suspended on guarded actions, while account
    deletion/erasure and post-purchase order lookup/refund paths remain exempt.
  - Global daily LLM cost accounting uses exact integer micro-USD (1 USD = 1_000_000 micro-USD)
    to eliminate floating-point rounding drift.
"""
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import bisect
import hashlib
import ipaddress
import logging
import math
import os
import re
import threading
import time
import unicodedata
from typing import Callable, Mapping, Protocol
from cj_strict_json import reject_duplicates

# Registered env switches (mirrored in jt/workbench/server_switches.tsv).
SWITCH_GUARD_ENABLED = 'CJ_PUBLIC_LAUNCH_GUARD_ENABLED'
SWITCH_SIGNUP_IP_HOURLY_LIMIT = 'CJ_PUBLIC_SIGNUP_IP_HOURLY_LIMIT'
SWITCH_SIGNUP_IP_DAILY_LIMIT = 'CJ_PUBLIC_SIGNUP_IP_DAILY_LIMIT'
SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS = 'CJ_PUBLIC_SIGNUP_EMAIL_COOLDOWN_SECONDS'
SWITCH_SIGNUP_EMAIL_DAILY_LIMIT = 'CJ_PUBLIC_SIGNUP_EMAIL_DAILY_LIMIT'
SWITCH_FREE_DAILY_TURNS_LIMIT = 'CJ_PUBLIC_FREE_DAILY_TURNS_LIMIT'
SWITCH_FREE_RPM_LIMIT = 'CJ_PUBLIC_FREE_RPM_LIMIT'
SWITCH_BLOCKED_SUBJECTS_JSON = 'CJ_PUBLIC_BLOCKED_SUBJECTS_JSON'
SWITCH_LLM_DAILY_BUDGET_USD = 'CJ_LLM_DAILY_BUDGET_USD'
SWITCH_LLM_DAILY_BUDGET_WARN_RATIO = 'CJ_LLM_DAILY_BUDGET_WARN_RATIO'
SWITCH_LLM_COST_BREAKER_FORCE_OPEN = 'CJ_LLM_COST_BREAKER_FORCE_OPEN'

ALL_SWITCHES: tuple[str, ...] = (
    SWITCH_SIGNUP_IP_HOURLY_LIMIT,
    SWITCH_SIGNUP_IP_DAILY_LIMIT,
    SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS,
    SWITCH_SIGNUP_EMAIL_DAILY_LIMIT,
    SWITCH_FREE_DAILY_TURNS_LIMIT,
    SWITCH_FREE_RPM_LIMIT,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    SWITCH_LLM_DAILY_BUDGET_USD,
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO,
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
)
ALL_RUNTIME_SWITCHES: tuple[str, ...] = (SWITCH_GUARD_ENABLED, *ALL_SWITCHES)

# Safe default ceilings and hard bounds.
DEFAULT_SIGNUP_IP_HOURLY_LIMIT = 10
DEFAULT_SIGNUP_IP_DAILY_LIMIT = 30
DEFAULT_SIGNUP_EMAIL_COOLDOWN_SECONDS = 60
DEFAULT_SIGNUP_EMAIL_DAILY_LIMIT = 10
DEFAULT_FREE_DAILY_TURNS_LIMIT = 30
DEFAULT_FREE_RPM_LIMIT = 10
DEFAULT_DAILY_BUDGET_USD = Decimal('0')
DEFAULT_WARN_RATIO = Decimal('0.8')

MAX_SIGNUP_IP_HOURLY_LIMIT = 1_000
MAX_SIGNUP_IP_DAILY_LIMIT = 10_000
MAX_SIGNUP_EMAIL_COOLDOWN_SECONDS = 86_400
MAX_SIGNUP_EMAIL_DAILY_LIMIT = 1_000
MAX_FREE_DAILY_TURNS_LIMIT = 100_000
MAX_FREE_RPM_LIMIT = 10_000
MAX_BLOCKED_SUBJECTS = 10_000
MAX_BLOCKED_SUBJECTS_BYTES = 262_144
MAX_SUBJECT_CHARS = 256
MAX_DAILY_BUDGET_USD = 100_000

USD_TO_MICRO_USD = 1_000_000
HOUR_SECONDS = 3_600.0
DAY_SECONDS = 86_400.0
MINUTE_SECONDS = 60.0
DEFAULT_MAX_BUCKETS = 10_000
DEFAULT_MAX_EVENTS_PER_BUCKET = 10_000
DEFAULT_HASH_LENGTH = 16
DEFAULT_PRUNE_INTERVAL_OPS = 256
DEFAULT_MAX_COST_DAYS = 32
DEFAULT_RECENT_ALERTS = 64
FORCE_OPEN_RETRY_AFTER_SECONDS = 300
MISCONFIGURED_RETRY_AFTER_SECONDS = 60

_MODES_OFF_ON = frozenset(('off', 'on'))
_ASCII_INT_RE = re.compile(r'^[0-9]+$', re.ASCII)
_DECIMAL_USD_RE = re.compile(r'^[0-9]+(?:\.[0-9]{1,6})?$', re.ASCII)
_SAFE_AUDIT_TOKEN_RE = re.compile(r'[^A-Za-z0-9._:/-]', re.ASCII)
_BEIJING_TZ = timezone(timedelta(hours=8))
_SUPPORTED_TIMEZONES: Mapping[str, timezone] = {
    'UTC': timezone.utc,
    'Asia/Shanghai': _BEIJING_TZ,
}

SUSPENSION_EXEMPT_ACTIONS: frozenset[str] = frozenset((
    'account_delete',
    'account_erasure',
    'order_status',
    'view_voucher',
    'cancel',
    'refund',
    'reconcile',
))
SUSPENSION_EXEMPT_PATH_PREFIXES: tuple[str, ...] = (
    '/v1/account/delete',
    '/v1/account/erasure',
    '/v1/account/cleanup',
    '/v1/account-cleanup-operations',
    '/v1/account-cleanup-preparations',
    '/v1/account-cleanup-progress',
    '/v1/memory-erasures',
    '/v1/memory-erasure-progress',
    '/v1/cleanup-devices',
    '/v1/cleanup-device-calls',
    '/v1/cleanup-device-receipts',
    '/v1/cleanup-device-completions',
    '/v2/cleanup-devices',
    '/v2/cleanup-device-calls',
    '/v2/cleanup-device-receipts',
    '/v2/cleanup-device-completions',
    '/v3/cleanup-devices',
    '/v3/cleanup-device-calls',
    '/v3/cleanup-device-receipts',
    '/v3/cleanup-device-registrations',
    '/v3/cleanup-device-call-actions',
    '/v4/cleanup-devices',
    '/v4/cleanup-device-calls',
    '/v4/cleanup-device-receipts',
    '/v4/cleanup-device-registrations',
    '/v4/cleanup-device-call-actions',
    '/v1/commerce/orders',
    '/v1/orders',
)

_audit = logging.getLogger('cj_usage.audit')


# ---------------------------------------------------------------------------
# Normalization, hashing, and strict env parsing helpers
# ---------------------------------------------------------------------------

def _resolve_timezone(name: str) -> timezone:
    tz = _SUPPORTED_TIMEZONES.get(name)
    if tz is None:
        raise ValueError('unsupported day_timezone; expected UTC or Asia/Shanghai')
    return tz


def _day_key(now: datetime, tz: timezone) -> str:
    if now.tzinfo is None or now.utcoffset() is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(tz).strftime('%Y-%m-%d')


def _seconds_until_next_day(now: datetime, tz: timezone) -> int:
    if now.tzinfo is None or now.utcoffset() is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(tz)
    next_midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int(math.ceil((next_midnight - local).total_seconds())))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _is_strict_int(value: object) -> bool:
    return type(value) is int


def hash_identifier(value: str, *, salt: str = '', length: int = DEFAULT_HASH_LENGTH) -> str:
    """Return a truncated lowercase SHA-256 hex digest for PII-safe logging and bucket keys."""
    if type(value) is not str or not value:
        raise ValueError('non-empty identifier string required')
    if type(salt) is not str:
        raise ValueError('salt must be a string')
    if not _is_strict_int(length) or not 8 <= length <= 64:
        raise ValueError('hash length must be an int between 8 and 64')
    payload = f'{salt}\x00{value}' if salt else value
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:length]


def normalize_email(value: str) -> str:
    """Normalize an email address consistently with cj_auth.formal_signin.normalize_email."""
    if type(value) is not str:
        raise ValueError('email required')
    email = unicodedata.normalize('NFKC', value.strip()).lower()
    local, at, domain = email.rpartition('@')
    if (
        not at
        or not local
        or not domain
        or len(email) > 254
        or '.' not in domain
        or any(ch.isspace() or ord(ch) < 0x21 for ch in email)
        or email.count('@') != 1
    ):
        raise ValueError('invalid email')
    return email


def normalize_ip(value: str) -> str:
    """Validate and canonicalize an IPv4/IPv6 string (unwrapping IPv4-mapped IPv6)."""
    if type(value) is not str:
        raise ValueError('ip required')
    text = value.strip()
    if not text or '%' in text:
        raise ValueError('invalid ip')
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        raise ValueError('invalid ip') from None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return str(addr)


def normalize_subject(value: str) -> str:
    """Validate and trim a subject identifier without echoing its value on error."""
    if type(value) is not str:
        raise ValueError('subject required')
    text = value.strip()
    if not text or len(text) > MAX_SUBJECT_CHARS or any(unicodedata.category(ch) == 'Cc' for ch in text):
        raise ValueError('invalid subject')
    return text


def usd_to_micro_usd(value: str | int | Decimal) -> int:
    """Convert an exact USD amount (str/int/Decimal, up to 6 decimals) into integer micro-USD."""
    if type(value) is bool:
        raise ValueError('USD amount must not be a boolean')
    if type(value) is int:
        if value < 0 or value > MAX_DAILY_BUDGET_USD:
            raise ValueError('USD amount out of bounds')
        return value * USD_TO_MICRO_USD
    if type(value) is Decimal:
        if not value.is_finite():
            raise ValueError('USD amount must be finite')
        text = format(value, 'f')
    elif type(value) is str:
        text = value.strip()
    else:
        raise ValueError('USD amount must be str, int, or Decimal')
    if _DECIMAL_USD_RE.fullmatch(text) is None:
        raise ValueError('USD amount must be a non-negative decimal with at most 6 fractional digits')
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError('invalid USD decimal') from None
    if not amount.is_finite() or amount < 0 or amount > MAX_DAILY_BUDGET_USD:
        raise ValueError('USD amount out of bounds')
    scaled = amount * USD_TO_MICRO_USD
    return int(scaled)


def _parse_int_env(
    env: Mapping[str, str],
    name: str,
    default: int,
    *,
    minimum: int = 0,
    maximum: int,
) -> tuple[int, bool]:
    raw = env.get(name)
    if raw is None:
        return default, True
    stripped = raw.strip()
    if _ASCII_INT_RE.fullmatch(stripped) is None:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return 0, False
    value = int(stripped)
    if not minimum <= value <= maximum:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return 0, False
    return value, True


def _parse_usd_micro_env(
    env: Mapping[str, str],
    name: str,
    default: Decimal,
) -> tuple[int, bool]:
    raw = env.get(name)
    if raw is None:
        return usd_to_micro_usd(default), True
    try:
        return usd_to_micro_usd(raw), True
    except ValueError:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return 0, False


def _parse_ratio_env(
    env: Mapping[str, str],
    name: str,
    default: Decimal,
) -> tuple[Decimal, bool]:
    raw = env.get(name)
    if raw is None:
        return default, True
    stripped = raw.strip()
    if _DECIMAL_USD_RE.fullmatch(stripped) is None:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return default, False
    try:
        ratio = Decimal(stripped)
    except InvalidOperation:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return default, False
    if not ratio.is_finite() or ratio <= 0 or ratio > 1:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
        return default, False
    return ratio, True


def _parse_force_open_env(env: Mapping[str, str], name: str) -> tuple[bool, bool]:
    raw = env.get(name)
    if raw is None:
        return False, True
    if raw not in _MODES_OFF_ON:
        _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=force_open', name, len(raw))
        return True, False
    return raw == 'on', True


def public_launch_guard_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Master runtime gate ``CJ_PUBLIC_LAUNCH_GUARD_ENABLED`` (default ``off``; invalid fails closed as ``on``)."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_GUARD_ENABLED)
    if raw is None or raw == 'off':
        return False
    if raw == 'on':
        return True
    _audit.warning('PUBLIC_GUARD_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', SWITCH_GUARD_ENABLED, len(raw))
    return True


def _sanitize_audit_token(value: object, *, fallback: str = 'unknown', max_len: int = 64) -> str:
    """Restrict audit log tokens to a safe ASCII charset to prevent log/CRLF injection."""
    if type(value) is not str or not value:
        return fallback
    sanitized = _SAFE_AUDIT_TOKEN_RE.sub('_', value)
    if len(sanitized) > max_len:
        return sanitized[:max_len]
    return sanitized


def _parse_blocked_subjects_env(
    env: Mapping[str, str],
    name: str,
    *,
    hash_salt: str = '',
) -> tuple[frozenset[str], bool]:
    """Return (hashed_subjects, valid). Invalid payload fails closed (valid=False -> block_all)."""
    import json

    raw = env.get(name)
    if raw is None or raw == '':
        return frozenset(), True
    if not raw.strip():
        _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
        return frozenset(), False
    if len(raw.encode('utf-8', 'replace')) > MAX_BLOCKED_SUBJECTS_BYTES:
        _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
        return frozenset(), False
    try:
        parsed = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate key'))
    except (ValueError, RecursionError):
        _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
        return frozenset(), False
    if type(parsed) is not list or len(parsed) > MAX_BLOCKED_SUBJECTS:
        _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
        return frozenset(), False
    hashed: set[str] = set()
    for item in parsed:
        try:
            normalized = normalize_subject(item)
        except ValueError:
            _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
            return frozenset(), False
        digest = hash_identifier(normalized, salt=hash_salt)
        if digest in hashed:
            _audit.warning('PUBLIC_GUARD_BLOCKLIST_INVALID name=%s value_length=%d mode=block_all', name, len(raw))
            return frozenset(), False
        hashed.add(digest)
    return frozenset(hashed), True


def _is_exempt_path(path: str | None, prefixes: tuple[str, ...]) -> bool:
    if type(path) is not str or not path:
        return False
    clean = path.split('?', 1)[0].split('#', 1)[0]
    if (
        not clean.startswith('/')
        or '//' in clean
        or '\\' in clean
        or '%' in clean
        or ';' in clean
        or any(ch.isspace() or unicodedata.category(ch).startswith('C') for ch in clean)
    ):
        return False
    segments = clean.split('/')
    if '.' in segments or '..' in segments:
        return False
    normalized = clean.rstrip('/') or '/'
    for prefix in prefixes:
        target = prefix.rstrip('/') or '/'
        if normalized == target or normalized.startswith(target + '/'):
            return True
    return False


# ---------------------------------------------------------------------------
# Decision & Alert Models
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GuardDecision:
    """Machine-readable allow/deny decision with zero raw PII."""
    allowed: bool
    status_code: int
    code: str
    retry_after_seconds: int = 0
    bucket_hash: str | None = None
    remaining: int | None = None
    metadata: Mapping[str, object] = field(default_factory=dict)

    def headers(self) -> dict[str, str]:
        if not self.allowed and self.retry_after_seconds > 0:
            return {'Retry-After': str(self.retry_after_seconds)}
        return {}


@dataclass(frozen=True)
class DailyCostState:
    day_key: str
    spent_micro_usd: int = 0
    warn_emitted: bool = False
    tripped: bool = False
    request_count: int = 0
    held_micro_usd: int = 0


@dataclass(frozen=True)
class CostAlertEvent:
    event_type: str  # 'budget_warning' | 'budget_tripped' | 'budget_reset'
    day_key: str
    day_timezone: str
    spent_micro_usd: int
    daily_budget_micro_usd: int
    warn_ratio: str
    reason: str
    request_count: int


@dataclass(frozen=True)
class SlidingWindowCheckResult:
    """Atomic result of checking (and recording when allowed) sliding-window limits."""
    allowed: bool
    violated_window_seconds: float | None = None
    cooldown_violated: bool = False
    retry_after_seconds: int = 0
    counts: tuple[int, ...] = ()


@dataclass(frozen=True)
class CostLedgerUpdate:
    """Atomic result of crediting micro-USD into a CostLedgerStore."""
    state: DailyCostState
    warn_triggered: bool
    trip_triggered: bool


# ---------------------------------------------------------------------------
# Pluggable Storage Protocols & Bounded Thread-Safe In-Memory Defaults
# ---------------------------------------------------------------------------

class SlidingWindowStore(Protocol):
    """Sliding-window timestamp store contract.

    Multi-process / multi-instance deployments MUST implement check_and_record atomically
    (e.g., Postgres transaction or Redis Lua script) to prevent cross-process races.
    """
    def count_since(self, bucket_key: str, cutoff: float) -> int: ...
    def oldest_since(self, bucket_key: str, cutoff: float) -> float | None: ...
    def latest(self, bucket_key: str) -> float | None: ...
    def record(self, bucket_key: str, timestamp: float, *, max_window: float) -> None: ...
    def check_and_record(
        self,
        bucket_key: str,
        timestamp: float,
        *,
        windows: tuple[tuple[float, int], ...],
        cooldown_seconds: float = 0.0,
        max_window: float | None = None,
    ) -> SlidingWindowCheckResult: ...
    def prune_expired(self, now: float) -> int: ...
    def bucket_count(self) -> int: ...


class SubjectBlocklistStore(Protocol):
    def is_blocked(self, subject_hash: str) -> bool: ...
    def suspend(self, subject_hash: str) -> None: ...
    def unsuspend(self, subject_hash: str) -> None: ...


class DailyQuotaStore(Protocol):
    """Per-day quota counter store contract.

    Multi-process / multi-instance deployments MUST implement check_and_increment atomically
    (e.g., Postgres conditional UPSERT or Redis Lua script) to prevent quota overshoot.
    """
    def get_count(self, day_key: str, subject_hash: str) -> int: ...
    def increment(self, day_key: str, subject_hash: str) -> int: ...
    def check_and_increment(self, day_key: str, subject_hash: str, limit: int) -> tuple[bool, int]: ...
    def prune_other_days(self, current_day_key: str) -> int: ...
    def bucket_count(self) -> int: ...


class CostLedgerStore(Protocol):
    """Daily LLM cost ledger contract.

    Multi-process / multi-instance deployments MUST implement add_cost atomically
    (e.g., Postgres INSERT ... ON CONFLICT ... DO UPDATE ... RETURNING or Redis Lua script)
    to eliminate lost updates and duplicate threshold alerts.
    """
    def get_state(self, day_key: str) -> DailyCostState: ...
    def save_state(self, state: DailyCostState) -> None: ...
    def add_cost(
        self,
        day_key: str,
        delta_micro_usd: int,
        *,
        budget_micro_usd: int,
        warn_ratio: Decimal,
        allow_trip: bool = True,
    ) -> CostLedgerUpdate: ...


class InMemorySlidingWindowStore:
    """Thread-safe bounded LRU sliding-window timestamp store (single-process only).

    Expects a monotonic clock (default: time.monotonic) for pruning assumptions. Out-of-order
    timestamps (e.g., from a non-monotonic clock) are inserted in sorted order so window
    queries stay accurate. Multi-process deployments must inject a shared atomic
    SlidingWindowStore backed by Postgres/Redis.
    """

    def __init__(
        self,
        *,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        default_ttl: float = DAY_SECONDS,
        max_events_per_bucket: int = DEFAULT_MAX_EVENTS_PER_BUCKET,
        prune_interval_ops: int = DEFAULT_PRUNE_INTERVAL_OPS,
    ) -> None:
        if not _is_strict_int(max_buckets) or max_buckets < 1:
            raise ValueError('max_buckets must be a positive int')
        if default_ttl <= 0 or not math.isfinite(default_ttl):
            raise ValueError('default_ttl must be a positive finite number')
        if not _is_strict_int(max_events_per_bucket) or max_events_per_bucket < 1:
            raise ValueError('max_events_per_bucket must be a positive int')
        if not _is_strict_int(prune_interval_ops) or prune_interval_ops < 1:
            raise ValueError('prune_interval_ops must be a positive int')
        self._max_buckets = max_buckets
        self._max_ttl = float(default_ttl)
        self._max_events_per_bucket = max_events_per_bucket
        self._prune_interval_ops = prune_interval_ops
        self._ops = 0
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def _trim_bucket(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def _insert_sorted_locked(self, bucket: deque[float], timestamp: float) -> None:
        if not bucket or timestamp >= bucket[-1]:
            if len(bucket) >= self._max_events_per_bucket:
                bucket.popleft()
            bucket.append(timestamp)
            return
        # Out-of-order timestamp fallback: keep sorted so count_since/oldest_since/latest stay exact.
        items = list(bucket)
        bisect.insort(items, timestamp)
        if len(items) > self._max_events_per_bucket:
            items = items[-self._max_events_per_bucket:]
        bucket.clear()
        bucket.extend(items)

    def _count_since_locked(self, bucket: deque[float], cutoff: float) -> int:
        count = 0
        for ts in reversed(bucket):
            if ts > cutoff:
                count += 1
            else:
                break
        return count

    def _oldest_since_locked(self, bucket: deque[float], cutoff: float) -> float | None:
        for ts in bucket:
            if ts > cutoff:
                return ts
        return None

    def _prune_locked(self, now: float) -> int:
        cutoff = now - self._max_ttl
        removed = 0
        for key in list(self._buckets.keys()):
            bucket = self._buckets[key]
            self._trim_bucket(bucket, cutoff)
            if not bucket:
                del self._buckets[key]
                removed += 1
        return removed

    def _append_locked(self, bucket_key: str, timestamp: float, max_window: float) -> None:
        if max_window > self._max_ttl and math.isfinite(max_window):
            self._max_ttl = float(max_window)
        self._ops += 1
        if self._ops >= self._prune_interval_ops:
            self._ops = 0
            self._prune_locked(timestamp)
        bucket = self._buckets.get(bucket_key)
        if bucket is None:
            if len(self._buckets) >= self._max_buckets:
                self._prune_locked(timestamp)
            while len(self._buckets) >= self._max_buckets:
                self._buckets.popitem(last=False)
            bucket = deque()
            self._buckets[bucket_key] = bucket
        else:
            self._trim_bucket(bucket, timestamp - self._max_ttl)
            self._buckets.move_to_end(bucket_key)
        self._insert_sorted_locked(bucket, timestamp)

    def count_since(self, bucket_key: str, cutoff: float) -> int:
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is None:
                return 0
            count = self._count_since_locked(bucket, cutoff)
            if count > 0:
                self._buckets.move_to_end(bucket_key)
            return count

    def oldest_since(self, bucket_key: str, cutoff: float) -> float | None:
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if bucket is None:
                return None
            found = self._oldest_since_locked(bucket, cutoff)
            if found is not None:
                self._buckets.move_to_end(bucket_key)
            return found

    def latest(self, bucket_key: str) -> float | None:
        with self._lock:
            bucket = self._buckets.get(bucket_key)
            if not bucket:
                return None
            self._buckets.move_to_end(bucket_key)
            return bucket[-1]

    def record(self, bucket_key: str, timestamp: float, *, max_window: float) -> None:
        with self._lock:
            self._append_locked(bucket_key, timestamp, max_window)

    def check_and_record(
        self,
        bucket_key: str,
        timestamp: float,
        *,
        windows: tuple[tuple[float, int], ...],
        cooldown_seconds: float = 0.0,
        max_window: float | None = None,
    ) -> SlidingWindowCheckResult:
        if not math.isfinite(cooldown_seconds) or cooldown_seconds < 0:
            raise ValueError('cooldown_seconds must be a non-negative finite number')
        effective_max_window = float(cooldown_seconds) if max_window is None else float(max_window)
        if not math.isfinite(effective_max_window) or effective_max_window < 0:
            raise ValueError('max_window must be a non-negative finite number')
        for window_seconds, limit in windows:
            if not math.isfinite(window_seconds) or window_seconds <= 0:
                raise ValueError('window_seconds must be a positive finite number')
            if not _is_strict_int(limit) or limit < 0:
                raise ValueError('window limit must be a non-negative int')
            if window_seconds > effective_max_window:
                effective_max_window = float(window_seconds)
        if cooldown_seconds > effective_max_window:
            effective_max_window = float(cooldown_seconds)

        with self._lock:
            if effective_max_window > self._max_ttl and math.isfinite(effective_max_window):
                self._max_ttl = effective_max_window
            bucket = self._buckets.get(bucket_key)
            if bucket is not None and bucket:
                self._trim_bucket(bucket, timestamp - self._max_ttl)
                if not bucket:
                    del self._buckets[bucket_key]
                    bucket = None
            if bucket is not None and cooldown_seconds > 0:
                elapsed = max(0.0, timestamp - bucket[-1])
                if elapsed < cooldown_seconds:
                    self._buckets.move_to_end(bucket_key)
                    retry_after = max(1, int(math.ceil(cooldown_seconds - elapsed)))
                    return SlidingWindowCheckResult(
                        allowed=False,
                        cooldown_violated=True,
                        retry_after_seconds=retry_after,
                    )
            counts: list[int] = []
            for window_seconds, limit in windows:
                if limit == 0:
                    if bucket is not None:
                        self._buckets.move_to_end(bucket_key)
                    return SlidingWindowCheckResult(
                        allowed=False,
                        violated_window_seconds=window_seconds,
                        retry_after_seconds=max(1, int(math.ceil(window_seconds))),
                    )
                cutoff = timestamp - window_seconds
                count = 0 if bucket is None else self._count_since_locked(bucket, cutoff)
                if count >= limit:
                    if bucket is not None:
                        self._buckets.move_to_end(bucket_key)
                        oldest = self._oldest_since_locked(bucket, cutoff)
                    else:
                        oldest = None
                    elapsed = 0.0 if oldest is None else max(0.0, timestamp - oldest)
                    retry_after = max(1, int(math.ceil(window_seconds - elapsed)))
                    return SlidingWindowCheckResult(
                        allowed=False,
                        violated_window_seconds=window_seconds,
                        retry_after_seconds=retry_after,
                    )
                counts.append(count)
            self._append_locked(bucket_key, timestamp, effective_max_window or self._max_ttl)
            return SlidingWindowCheckResult(allowed=True, counts=tuple(c + 1 for c in counts))

    def prune_expired(self, now: float) -> int:
        with self._lock:
            return self._prune_locked(now)

    def bucket_count(self) -> int:
        with self._lock:
            return len(self._buckets)


class InMemorySubjectBlocklistStore:
    """Thread-safe bounded store of truncated SHA-256 subject hashes (single-process only)."""

    def __init__(self, *, max_entries: int = MAX_BLOCKED_SUBJECTS) -> None:
        if not _is_strict_int(max_entries) or max_entries < 1:
            raise ValueError('max_entries must be a positive int')
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._blocked: OrderedDict[str, None] = OrderedDict()

    def is_blocked(self, subject_hash: str) -> bool:
        with self._lock:
            return subject_hash in self._blocked

    def suspend(self, subject_hash: str) -> None:
        with self._lock:
            if subject_hash in self._blocked:
                self._blocked.move_to_end(subject_hash)
                return
            if len(self._blocked) >= self._max_entries:
                raise RuntimeError('subject blocklist capacity exhausted')
            self._blocked[subject_hash] = None

    def unsuspend(self, subject_hash: str) -> None:
        with self._lock:
            self._blocked.pop(subject_hash, None)


class InMemoryDailyQuotaStore:
    """Thread-safe bounded per-day counter store keyed by (day_key, subject_hash) (single-process only).

    Multi-process deployments must inject a shared atomic DailyQuotaStore backed by Postgres/Redis.
    """

    def __init__(self, *, max_buckets: int = DEFAULT_MAX_BUCKETS) -> None:
        if not _is_strict_int(max_buckets) or max_buckets < 1:
            raise ValueError('max_buckets must be a positive int')
        self._max_buckets = max_buckets
        self._lock = threading.Lock()
        self._days: dict[str, OrderedDict[str, int]] = {}

    def get_count(self, day_key: str, subject_hash: str) -> int:
        with self._lock:
            day = self._days.get(day_key)
            if day is None:
                return 0
            count = day.get(subject_hash, 0)
            if count > 0:
                day.move_to_end(subject_hash)
            return count

    def increment(self, day_key: str, subject_hash: str) -> int:
        with self._lock:
            day = self._days.get(day_key)
            if day is None:
                day = OrderedDict()
                self._days[day_key] = day
            if subject_hash in day:
                day.move_to_end(subject_hash)
                new_count = day[subject_hash] + 1
                day[subject_hash] = new_count
                return new_count
            while len(day) >= self._max_buckets:
                day.popitem(last=False)
            day[subject_hash] = 1
            return 1

    def check_and_increment(self, day_key: str, subject_hash: str, limit: int) -> tuple[bool, int]:
        if not _is_strict_int(limit) or limit < 0:
            raise ValueError('limit must be a non-negative int')
        with self._lock:
            day = self._days.get(day_key)
            if day is not None and subject_hash in day:
                day.move_to_end(subject_hash)
                current = day[subject_hash]
                if current >= limit:
                    return False, current
                new_count = current + 1
                day[subject_hash] = new_count
                return True, new_count
            if limit == 0:
                return False, 0
            if day is None:
                day = OrderedDict()
                self._days[day_key] = day
            while len(day) >= self._max_buckets:
                day.popitem(last=False)
            day[subject_hash] = 1
            return True, 1

    def prune_other_days(self, current_day_key: str) -> int:
        with self._lock:
            removed = 0
            for key in list(self._days.keys()):
                if key != current_day_key:
                    removed += len(self._days.pop(key))
            return removed

    def bucket_count(self) -> int:
        with self._lock:
            return sum(len(day) for day in self._days.values())


class InMemoryCostLedgerStore:
    """Thread-safe bounded per-day cost ledger storing exact micro-USD totals (single-process only).

    Multi-process deployments must inject a shared atomic CostLedgerStore backed by Postgres/Redis.
    """

    def __init__(self, *, max_days: int = DEFAULT_MAX_COST_DAYS) -> None:
        if not _is_strict_int(max_days) or max_days < 1:
            raise ValueError('max_days must be a positive int')
        self._max_days = max_days
        self._lock = threading.Lock()
        self._states: OrderedDict[str, DailyCostState] = OrderedDict()

    def get_state(self, day_key: str) -> DailyCostState:
        with self._lock:
            state = self._states.get(day_key)
            if state is None:
                return DailyCostState(day_key=day_key)
            return state

    def save_state(self, state: DailyCostState) -> None:
        with self._lock:
            if state.day_key in self._states:
                self._states.move_to_end(state.day_key)
            else:
                while len(self._states) >= self._max_days:
                    self._states.popitem(last=False)
            self._states[state.day_key] = state

    def add_cost(
        self,
        day_key: str,
        delta_micro_usd: int,
        *,
        budget_micro_usd: int,
        warn_ratio: Decimal,
        allow_trip: bool = True,
    ) -> CostLedgerUpdate:
        if not _is_strict_int(delta_micro_usd) or delta_micro_usd < 0:
            raise ValueError('delta_micro_usd must be a non-negative int')
        if not _is_strict_int(budget_micro_usd) or budget_micro_usd < 0:
            raise ValueError('budget_micro_usd must be a non-negative int')
        if type(warn_ratio) is not Decimal or not warn_ratio.is_finite() or warn_ratio <= 0 or warn_ratio > 1:
            raise ValueError('warn_ratio must be a finite Decimal in (0, 1]')
        if type(allow_trip) is not bool:
            raise ValueError('allow_trip must be a bool')

        with self._lock:
            state = self._states.get(day_key)
            if state is None:
                state = DailyCostState(day_key=day_key)
                while len(self._states) >= self._max_days:
                    self._states.popitem(last=False)
            else:
                self._states.move_to_end(day_key)

            new_spent = state.spent_micro_usd + delta_micro_usd
            new_requests = state.request_count + 1
            warn_emitted = state.warn_emitted
            tripped = state.tripped
            warn_triggered = False
            trip_triggered = False

            if allow_trip and budget_micro_usd > 0 and not warn_emitted:
                if Decimal(new_spent) >= Decimal(budget_micro_usd) * warn_ratio:
                    warn_emitted = True
                    warn_triggered = True

            if allow_trip and not tripped and (budget_micro_usd == 0 or new_spent >= budget_micro_usd):
                tripped = True
                trip_triggered = True

            updated = DailyCostState(
                day_key=day_key,
                spent_micro_usd=new_spent,
                warn_emitted=warn_emitted,
                tripped=tripped,
                request_count=new_requests,
                held_micro_usd=state.held_micro_usd,
            )
            self._states[day_key] = updated
            return CostLedgerUpdate(
                state=updated,
                warn_triggered=warn_triggered,
                trip_triggered=trip_triggered,
            )

    def sync_day_state(
        self,
        day_key: str,
        *,
        spent_micro_usd: int,
        held_micro_usd: int,
        request_count: int,
        delta_spent_micro_usd: int = 0,
        budget_micro_usd: int,
        warn_ratio: Decimal,
        allow_trip: bool = True,
    ) -> CostLedgerUpdate:
        if not _is_strict_int(spent_micro_usd) or spent_micro_usd < 0:
            raise ValueError('spent_micro_usd must be a non-negative int')
        if not _is_strict_int(held_micro_usd) or held_micro_usd < 0:
            raise ValueError('held_micro_usd must be a non-negative int')
        if not _is_strict_int(request_count) or request_count < 0:
            raise ValueError('request_count must be a non-negative int')
        if not _is_strict_int(delta_spent_micro_usd) or delta_spent_micro_usd < 0:
            raise ValueError('delta_spent_micro_usd must be a non-negative int')
        if not _is_strict_int(budget_micro_usd) or budget_micro_usd < 0:
            raise ValueError('budget_micro_usd must be a non-negative int')
        if type(warn_ratio) is not Decimal or not warn_ratio.is_finite() or warn_ratio <= 0 or warn_ratio > 1:
            raise ValueError('warn_ratio must be a finite Decimal in (0, 1]')
        if type(allow_trip) is not bool:
            raise ValueError('allow_trip must be a bool')

        with self._lock:
            state = self._states.get(day_key)
            if state is None:
                state = DailyCostState(day_key=day_key)
                while len(self._states) >= self._max_days:
                    self._states.popitem(last=False)
            else:
                self._states.move_to_end(day_key)

            new_spent = max(spent_micro_usd, state.spent_micro_usd + delta_spent_micro_usd)
            new_requests = max(request_count, state.request_count)
            warn_emitted = state.warn_emitted
            tripped = state.tripped
            warn_triggered = False
            trip_triggered = False

            if allow_trip and budget_micro_usd > 0 and not warn_emitted:
                if Decimal(new_spent) >= Decimal(budget_micro_usd) * warn_ratio:
                    warn_emitted = True
                    warn_triggered = True

            if allow_trip and not tripped and (budget_micro_usd == 0 or new_spent >= budget_micro_usd):
                tripped = True
                trip_triggered = True

            updated = DailyCostState(
                day_key=day_key,
                spent_micro_usd=new_spent,
                warn_emitted=warn_emitted,
                tripped=tripped,
                request_count=new_requests,
                held_micro_usd=held_micro_usd,
            )
            self._states[day_key] = updated
            return CostLedgerUpdate(
                state=updated,
                warn_triggered=warn_triggered,
                trip_triggered=trip_triggered,
            )


# ---------------------------------------------------------------------------
# 1. Public Registration & Verification Code Anti-Abuse Guard
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RegistrationAbuseConfig:
    ip_hourly_limit: int = DEFAULT_SIGNUP_IP_HOURLY_LIMIT
    ip_daily_limit: int = DEFAULT_SIGNUP_IP_DAILY_LIMIT
    email_cooldown_seconds: int = DEFAULT_SIGNUP_EMAIL_COOLDOWN_SECONDS
    email_daily_limit: int = DEFAULT_SIGNUP_EMAIL_DAILY_LIMIT
    max_buckets: int = DEFAULT_MAX_BUCKETS
    config_invalid: bool = False

    def __post_init__(self) -> None:
        if (
            not _is_strict_int(self.ip_hourly_limit)
            or not 0 <= self.ip_hourly_limit <= MAX_SIGNUP_IP_HOURLY_LIMIT
            or not _is_strict_int(self.ip_daily_limit)
            or not 0 <= self.ip_daily_limit <= MAX_SIGNUP_IP_DAILY_LIMIT
            or not _is_strict_int(self.email_cooldown_seconds)
            or not 0 <= self.email_cooldown_seconds <= MAX_SIGNUP_EMAIL_COOLDOWN_SECONDS
            or not _is_strict_int(self.email_daily_limit)
            or not 0 <= self.email_daily_limit <= MAX_SIGNUP_EMAIL_DAILY_LIMIT
            or not _is_strict_int(self.max_buckets)
            or self.max_buckets < 1
        ):
            raise ValueError('invalid RegistrationAbuseConfig bounds')

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
    ) -> 'RegistrationAbuseConfig':
        source = os.environ if env is None else env
        ip_hourly, ok1 = _parse_int_env(
            source, SWITCH_SIGNUP_IP_HOURLY_LIMIT, DEFAULT_SIGNUP_IP_HOURLY_LIMIT,
            maximum=MAX_SIGNUP_IP_HOURLY_LIMIT,
        )
        ip_daily, ok2 = _parse_int_env(
            source, SWITCH_SIGNUP_IP_DAILY_LIMIT, DEFAULT_SIGNUP_IP_DAILY_LIMIT,
            maximum=MAX_SIGNUP_IP_DAILY_LIMIT,
        )
        cooldown, ok3 = _parse_int_env(
            source, SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS, DEFAULT_SIGNUP_EMAIL_COOLDOWN_SECONDS,
            maximum=MAX_SIGNUP_EMAIL_COOLDOWN_SECONDS,
        )
        email_daily, ok4 = _parse_int_env(
            source, SWITCH_SIGNUP_EMAIL_DAILY_LIMIT, DEFAULT_SIGNUP_EMAIL_DAILY_LIMIT,
            maximum=MAX_SIGNUP_EMAIL_DAILY_LIMIT,
        )
        all_ok = ok1 and ok2 and ok3 and ok4
        if not all_ok:
            return cls(
                ip_hourly_limit=0,
                ip_daily_limit=0,
                email_cooldown_seconds=0,
                email_daily_limit=0,
                max_buckets=max_buckets,
                config_invalid=True,
            )
        return cls(
            ip_hourly_limit=ip_hourly,
            ip_daily_limit=ip_daily,
            email_cooldown_seconds=cooldown,
            email_daily_limit=email_daily,
            max_buckets=max_buckets,
            config_invalid=False,
        )


class RegistrationAbuseGuard:
    """Thread-safe anti-abuse limiter for public signup and email OTP issuance.

    Uses separate sliding-window stores for IP hashes and normalized email hashes so a random-IP
    flood cannot evict an active email cooldown bucket (and vice versa). All checks run
    atomically before recording an accepted attempt.
    """

    def __init__(
        self,
        config: RegistrationAbuseConfig | None = None,
        *,
        ip_store: SlidingWindowStore | None = None,
        email_store: SlidingWindowStore | None = None,
        clock: Callable[[], float] = time.monotonic,
        hash_salt: str = '',
    ) -> None:
        self.config = RegistrationAbuseConfig() if config is None else config
        self._ip_store: SlidingWindowStore = (
            InMemorySlidingWindowStore(max_buckets=self.config.max_buckets, default_ttl=DAY_SECONDS)
            if ip_store is None
            else ip_store
        )
        email_ttl = max(DAY_SECONDS, float(self.config.email_cooldown_seconds))
        self._email_store: SlidingWindowStore = (
            InMemorySlidingWindowStore(max_buckets=self.config.max_buckets, default_ttl=email_ttl)
            if email_store is None
            else email_store
        )
        self._clock = clock
        self._hash_salt = hash_salt
        self._lock = threading.Lock()

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        ip_store: SlidingWindowStore | None = None,
        email_store: SlidingWindowStore | None = None,
        clock: Callable[[], float] = time.monotonic,
        hash_salt: str = '',
    ) -> 'RegistrationAbuseGuard':
        return cls(
            RegistrationAbuseConfig.from_env(env, max_buckets=max_buckets),
            ip_store=ip_store,
            email_store=email_store,
            clock=clock,
            hash_salt=hash_salt,
        )

    @staticmethod
    def _retry_after(now: float, oldest: float | None, window: float) -> int:
        if oldest is None:
            return max(1, int(math.ceil(window)))
        elapsed = max(0.0, now - oldest)
        return max(1, int(math.ceil(window - elapsed)))

    def check_and_record(
        self,
        ip: str,
        email: str | None = None,
        *,
        action: str = 'signup',
    ) -> GuardDecision:
        safe_action = _sanitize_audit_token(action)
        if self.config.config_invalid:
            _audit.warning('PUBLIC_SIGNUP_GUARD action=%s outcome=guard_misconfigured', safe_action)
            return GuardDecision(
                allowed=False,
                status_code=503,
                code='guard_misconfigured',
                retry_after_seconds=MISCONFIGURED_RETRY_AFTER_SECONDS,
                metadata={'action': action},
            )

        try:
            normalized_ip = normalize_ip(ip)
        except ValueError:
            _audit.warning('PUBLIC_SIGNUP_GUARD action=%s outcome=invalid_ip', safe_action)
            return GuardDecision(
                allowed=False,
                status_code=400,
                code='invalid_ip',
                metadata={'action': action},
            )

        ip_hash = hash_identifier(normalized_ip, salt=self._hash_salt)
        email_hash: str | None = None
        if email is not None:
            try:
                normalized_email = normalize_email(email)
            except ValueError:
                _audit.warning(
                    'PUBLIC_SIGNUP_GUARD action=%s ip_hash=%s outcome=invalid_email',
                    safe_action,
                    ip_hash,
                )
                return GuardDecision(
                    allowed=False,
                    status_code=400,
                    code='invalid_email',
                    bucket_hash=ip_hash,
                    metadata={'action': action, 'ip_hash': ip_hash},
                )
            email_hash = hash_identifier(normalized_email, salt=self._hash_salt)

        refusal: GuardDecision | None = None
        allowed_decision: GuardDecision | None = None
        email_window = max(DAY_SECONDS, float(self.config.email_cooldown_seconds))
        ip_windows: tuple[tuple[float, int], ...] = (
            (HOUR_SECONDS, self.config.ip_hourly_limit),
            (DAY_SECONDS, self.config.ip_daily_limit),
        )

        with self._lock:
            now = self._clock()
            if email_hash is not None:
                # Pre-check IP windows before calling email_store.check_and_record so a rate-limited
                # IP cannot consume a victim email's cooldown/daily quota.
                hour_cutoff = now - HOUR_SECONDS
                day_cutoff = now - DAY_SECONDS
                if self.config.ip_hourly_limit == 0:
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='signup_ip_hourly_limit_exceeded',
                        retry_after_seconds=int(HOUR_SECONDS),
                        bucket_hash=ip_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash},
                    )
                elif self.config.ip_daily_limit == 0:
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='signup_ip_daily_limit_exceeded',
                        retry_after_seconds=int(DAY_SECONDS),
                        bucket_hash=ip_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash},
                    )
                elif self._ip_store.count_since(ip_hash, hour_cutoff) >= self.config.ip_hourly_limit:
                    oldest = self._ip_store.oldest_since(ip_hash, hour_cutoff)
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='signup_ip_hourly_limit_exceeded',
                        retry_after_seconds=self._retry_after(now, oldest, HOUR_SECONDS),
                        bucket_hash=ip_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash},
                    )
                elif self._ip_store.count_since(ip_hash, day_cutoff) >= self.config.ip_daily_limit:
                    oldest = self._ip_store.oldest_since(ip_hash, day_cutoff)
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='signup_ip_daily_limit_exceeded',
                        retry_after_seconds=self._retry_after(now, oldest, DAY_SECONDS),
                        bucket_hash=ip_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash},
                    )

            email_result: SlidingWindowCheckResult | None = None
            if refusal is None and email_hash is not None:
                email_result = self._email_store.check_and_record(
                    email_hash,
                    now,
                    windows=((DAY_SECONDS, self.config.email_daily_limit),),
                    cooldown_seconds=float(self.config.email_cooldown_seconds),
                    max_window=email_window,
                )
                if not email_result.allowed:
                    code = (
                        'signup_email_cooldown_active'
                        if email_result.cooldown_violated
                        else 'signup_email_daily_limit_exceeded'
                    )
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code=code,
                        retry_after_seconds=email_result.retry_after_seconds,
                        bucket_hash=email_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash, 'email_hash': email_hash},
                    )

            if refusal is None:
                ip_result = self._ip_store.check_and_record(
                    ip_hash,
                    now,
                    windows=ip_windows,
                    max_window=DAY_SECONDS,
                )
                if not ip_result.allowed:
                    code = (
                        'signup_ip_hourly_limit_exceeded'
                        if ip_result.violated_window_seconds == HOUR_SECONDS
                        else 'signup_ip_daily_limit_exceeded'
                    )
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code=code,
                        retry_after_seconds=ip_result.retry_after_seconds,
                        bucket_hash=ip_hash,
                        remaining=0,
                        metadata={'action': action, 'ip_hash': ip_hash},
                    )
                else:
                    new_ip_hour, new_ip_day = ip_result.counts
                    remaining = min(
                        self.config.ip_hourly_limit - new_ip_hour,
                        self.config.ip_daily_limit - new_ip_day,
                    )
                    meta: dict[str, object] = {'action': action, 'ip_hash': ip_hash}
                    if email_hash is not None and email_result is not None:
                        (new_email_day,) = email_result.counts
                        remaining = min(remaining, self.config.email_daily_limit - new_email_day)
                        meta['email_hash'] = email_hash
                    allowed_decision = GuardDecision(
                        allowed=True,
                        status_code=200,
                        code='allowed',
                        bucket_hash=ip_hash,
                        remaining=max(0, remaining),
                        metadata=meta,
                    )

        if refusal is not None:
            _audit.info(
                'PUBLIC_SIGNUP_GUARD action=%s ip_hash=%s email_hash=%s outcome=%s retry_after=%d',
                safe_action,
                ip_hash,
                email_hash or 'none',
                refusal.code,
                refusal.retry_after_seconds,
            )
            return refusal

        assert allowed_decision is not None
        return allowed_decision

    def prune_expired(self, now: float | None = None) -> dict[str, int]:
        stamp = self._clock() if now is None else now
        with self._lock:
            return {
                'ip_buckets_pruned': self._ip_store.prune_expired(stamp),
                'email_buckets_pruned': self._email_store.prune_expired(stamp),
            }

    def bucket_counts(self) -> dict[str, int]:
        return {
            'ip_buckets': self._ip_store.bucket_count(),
            'email_buckets': self._email_store.bucket_count(),
        }


# ---------------------------------------------------------------------------
# 2. Per-User Free-Tier Quota, RPM Burst, and Account Suspension Guard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, repr=False)
class FreeTierQuotaConfig:
    daily_turns_limit: int = DEFAULT_FREE_DAILY_TURNS_LIMIT
    rpm_limit: int = DEFAULT_FREE_RPM_LIMIT
    blocked_subject_hashes: frozenset[str] = frozenset()
    block_all: bool = False
    max_buckets: int = DEFAULT_MAX_BUCKETS
    day_timezone: str = 'UTC'
    config_invalid: bool = False

    def __post_init__(self) -> None:
        _resolve_timezone(self.day_timezone)
        if (
            not _is_strict_int(self.daily_turns_limit)
            or not 0 <= self.daily_turns_limit <= MAX_FREE_DAILY_TURNS_LIMIT
            or not _is_strict_int(self.rpm_limit)
            or not 0 <= self.rpm_limit <= MAX_FREE_RPM_LIMIT
            or not _is_strict_int(self.max_buckets)
            or self.max_buckets < 1
            or type(self.block_all) is not bool
            or type(self.config_invalid) is not bool
        ):
            raise ValueError('invalid FreeTierQuotaConfig bounds')

    def __repr__(self) -> str:
        return (
            f'FreeTierQuotaConfig(daily_turns_limit={self.daily_turns_limit}, '
            f'rpm_limit={self.rpm_limit}, blocked_count={len(self.blocked_subject_hashes)}, '
            f'block_all={self.block_all}, day_timezone={self.day_timezone!r}, '
            f'config_invalid={self.config_invalid})'
        )

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        hash_salt: str = '',
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        day_timezone: str = 'UTC',
    ) -> 'FreeTierQuotaConfig':
        source = os.environ if env is None else env
        daily_turns, ok_daily = _parse_int_env(
            source, SWITCH_FREE_DAILY_TURNS_LIMIT, DEFAULT_FREE_DAILY_TURNS_LIMIT,
            maximum=MAX_FREE_DAILY_TURNS_LIMIT,
        )
        rpm, ok_rpm = _parse_int_env(
            source, SWITCH_FREE_RPM_LIMIT, DEFAULT_FREE_RPM_LIMIT,
            maximum=MAX_FREE_RPM_LIMIT,
        )
        blocked_hashes, ok_blocked = _parse_blocked_subjects_env(
            source, SWITCH_BLOCKED_SUBJECTS_JSON, hash_salt=hash_salt,
        )
        limits_ok = ok_daily and ok_rpm
        return cls(
            daily_turns_limit=daily_turns if limits_ok else 0,
            rpm_limit=rpm if limits_ok else 0,
            blocked_subject_hashes=blocked_hashes,
            block_all=not ok_blocked,
            max_buckets=max_buckets,
            day_timezone=day_timezone,
            config_invalid=not limits_ok,
        )


class FreeTierQuotaGuard:
    """Enforces per-user suspension, RPM burst cap, and daily free-tier turn cap.

    Account deletion/erasure and post-purchase order lookup/refund paths are explicitly exempt
    so suspended or quota-exhausted users can always delete their account or inspect orders.
    """

    def __init__(
        self,
        config: FreeTierQuotaConfig | None = None,
        *,
        blocklist_store: SubjectBlocklistStore | None = None,
        daily_store: DailyQuotaStore | None = None,
        rpm_store: SlidingWindowStore | None = None,
        exempt_actions: frozenset[str] = SUSPENSION_EXEMPT_ACTIONS,
        exempt_path_prefixes: tuple[str, ...] = SUSPENSION_EXEMPT_PATH_PREFIXES,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = _utc_now,
        hash_salt: str = '',
    ) -> None:
        self.config = FreeTierQuotaConfig() if config is None else config
        self._tz = _resolve_timezone(self.config.day_timezone)
        self._blocklist_store: SubjectBlocklistStore = (
            InMemorySubjectBlocklistStore() if blocklist_store is None else blocklist_store
        )
        self._daily_store: DailyQuotaStore = (
            InMemoryDailyQuotaStore(max_buckets=self.config.max_buckets)
            if daily_store is None
            else daily_store
        )
        self._rpm_store: SlidingWindowStore = (
            InMemorySlidingWindowStore(max_buckets=self.config.max_buckets, default_ttl=MINUTE_SECONDS)
            if rpm_store is None
            else rpm_store
        )
        self._exempt_actions = frozenset(exempt_actions)
        self._exempt_path_prefixes = tuple(exempt_path_prefixes)
        self._clock = clock
        self._wall_clock = wall_clock
        self._hash_salt = hash_salt
        self._lock = threading.Lock()
        self._last_day_key: str | None = None

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        day_timezone: str = 'UTC',
        blocklist_store: SubjectBlocklistStore | None = None,
        daily_store: DailyQuotaStore | None = None,
        rpm_store: SlidingWindowStore | None = None,
        exempt_actions: frozenset[str] = SUSPENSION_EXEMPT_ACTIONS,
        exempt_path_prefixes: tuple[str, ...] = SUSPENSION_EXEMPT_PATH_PREFIXES,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = _utc_now,
        hash_salt: str = '',
    ) -> 'FreeTierQuotaGuard':
        return cls(
            FreeTierQuotaConfig.from_env(
                env, hash_salt=hash_salt, max_buckets=max_buckets, day_timezone=day_timezone,
            ),
            blocklist_store=blocklist_store,
            daily_store=daily_store,
            rpm_store=rpm_store,
            exempt_actions=exempt_actions,
            exempt_path_prefixes=exempt_path_prefixes,
            clock=clock,
            wall_clock=wall_clock,
            hash_salt=hash_salt,
        )

    def _subject_hash(self, subject: str) -> str:
        return hash_identifier(normalize_subject(subject), salt=self._hash_salt)

    def is_exempt(self, *, action: str | None = None, path: str | None = None) -> bool:
        if action is not None and action in self._exempt_actions:
            return True
        return _is_exempt_path(path, self._exempt_path_prefixes)

    def suspend(self, subject: str) -> str:
        subject_hash = self._subject_hash(subject)
        with self._lock:
            self._blocklist_store.suspend(subject_hash)
        _audit.warning('PUBLIC_ACCOUNT_SUSPENDED subject_hash=%s', subject_hash)
        return subject_hash

    def unsuspend(self, subject: str) -> str:
        subject_hash = self._subject_hash(subject)
        with self._lock:
            self._blocklist_store.unsuspend(subject_hash)
        _audit.info('PUBLIC_ACCOUNT_UNSUSPENDED subject_hash=%s', subject_hash)
        return subject_hash

    def is_suspended(self, subject: str) -> bool:
        subject_hash = self._subject_hash(subject)
        with self._lock:
            return (
                self.config.block_all
                or subject_hash in self.config.blocked_subject_hashes
                or self._blocklist_store.is_blocked(subject_hash)
            )

    def check_and_record(
        self,
        subject: str,
        *,
        action: str = 'chat_turn',
        path: str | None = None,
        consume_quota: bool = True,
    ) -> GuardDecision:
        safe_action = _sanitize_audit_token(action)
        try:
            subject_hash = self._subject_hash(subject)
        except ValueError:
            _audit.warning('PUBLIC_QUOTA_GUARD action=%s outcome=invalid_subject', safe_action)
            return GuardDecision(
                allowed=False,
                status_code=400,
                code='invalid_subject',
                metadata={'action': action},
            )

        if self.is_exempt(action=action, path=path):
            return GuardDecision(
                allowed=True,
                status_code=200,
                code='exempt_path',
                bucket_hash=subject_hash,
                metadata={'action': action, 'subject_hash': subject_hash},
            )

        refusal: GuardDecision | None = None
        allowed_decision: GuardDecision | None = None

        with self._lock:
            now_dt = self._wall_clock()
            day_key = _day_key(now_dt, self._tz)
            if self._last_day_key is None or day_key > self._last_day_key:
                self._daily_store.prune_other_days(day_key)
                self._last_day_key = day_key

            suspended = (
                self.config.block_all
                or subject_hash in self.config.blocked_subject_hashes
                or self._blocklist_store.is_blocked(subject_hash)
            )
            if suspended:
                refusal = GuardDecision(
                    allowed=False,
                    status_code=403,
                    code='account_suspended',
                    bucket_hash=subject_hash,
                    metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                )
            elif self.config.config_invalid:
                refusal = GuardDecision(
                    allowed=False,
                    status_code=503,
                    code='guard_misconfigured',
                    retry_after_seconds=MISCONFIGURED_RETRY_AFTER_SECONDS,
                    bucket_hash=subject_hash,
                    metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                )
            elif consume_quota:
                now = self._clock()
                rpm_cutoff = now - MINUTE_SECONDS
                if self.config.rpm_limit == 0:
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='free_rpm_limit_exceeded',
                        retry_after_seconds=int(MINUTE_SECONDS),
                        bucket_hash=subject_hash,
                        remaining=0,
                        metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                    )
                elif self.config.daily_turns_limit == 0:
                    refusal = GuardDecision(
                        allowed=False,
                        status_code=429,
                        code='free_daily_quota_exceeded',
                        retry_after_seconds=_seconds_until_next_day(now_dt, self._tz),
                        bucket_hash=subject_hash,
                        remaining=0,
                        metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                    )
                else:
                    # Check RPM before daily quota so a burst refusal never consumes daily quota,
                    # and pre-check daily quota before recording RPM so a daily refusal does not
                    # burn an RPM slot; then commit via each store's atomic protocol method.
                    rpm_count = self._rpm_store.count_since(subject_hash, rpm_cutoff)
                    if rpm_count >= self.config.rpm_limit:
                        oldest = self._rpm_store.oldest_since(subject_hash, rpm_cutoff)
                        elapsed = 0.0 if oldest is None else max(0.0, now - oldest)
                        retry_after = max(1, int(math.ceil(MINUTE_SECONDS - elapsed)))
                        refusal = GuardDecision(
                            allowed=False,
                            status_code=429,
                            code='free_rpm_limit_exceeded',
                            retry_after_seconds=retry_after,
                            bucket_hash=subject_hash,
                            remaining=0,
                            metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                        )
                    elif self._daily_store.get_count(day_key, subject_hash) >= self.config.daily_turns_limit:
                        refusal = GuardDecision(
                            allowed=False,
                            status_code=429,
                            code='free_daily_quota_exceeded',
                            retry_after_seconds=_seconds_until_next_day(now_dt, self._tz),
                            bucket_hash=subject_hash,
                            remaining=0,
                            metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                        )
                    else:
                        rpm_result = self._rpm_store.check_and_record(
                            subject_hash,
                            now,
                            windows=((MINUTE_SECONDS, self.config.rpm_limit),),
                            max_window=MINUTE_SECONDS,
                        )
                        if not rpm_result.allowed:
                            refusal = GuardDecision(
                                allowed=False,
                                status_code=429,
                                code='free_rpm_limit_exceeded',
                                retry_after_seconds=rpm_result.retry_after_seconds,
                                bucket_hash=subject_hash,
                                remaining=0,
                                metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                            )
                        else:
                            daily_allowed, new_used = self._daily_store.check_and_increment(
                                day_key,
                                subject_hash,
                                self.config.daily_turns_limit,
                            )
                            if not daily_allowed:
                                refusal = GuardDecision(
                                    allowed=False,
                                    status_code=429,
                                    code='free_daily_quota_exceeded',
                                    retry_after_seconds=_seconds_until_next_day(now_dt, self._tz),
                                    bucket_hash=subject_hash,
                                    remaining=0,
                                    metadata={'action': action, 'subject_hash': subject_hash, 'day_key': day_key},
                                )
                            else:
                                allowed_decision = GuardDecision(
                                    allowed=True,
                                    status_code=200,
                                    code='allowed',
                                    bucket_hash=subject_hash,
                                    remaining=max(0, self.config.daily_turns_limit - new_used),
                                    metadata={
                                        'action': action,
                                        'subject_hash': subject_hash,
                                        'day_key': day_key,
                                        'daily_used': new_used,
                                    },
                                )
            else:
                used_today = self._daily_store.get_count(day_key, subject_hash)
                allowed_decision = GuardDecision(
                    allowed=True,
                    status_code=200,
                    code='allowed',
                    bucket_hash=subject_hash,
                    remaining=max(0, self.config.daily_turns_limit - used_today),
                    metadata={
                        'action': action,
                        'subject_hash': subject_hash,
                        'day_key': day_key,
                        'daily_used': used_today,
                    },
                )

        if refusal is not None:
            _audit.info(
                'PUBLIC_QUOTA_GUARD action=%s subject_hash=%s outcome=%s retry_after=%d',
                safe_action,
                subject_hash,
                refusal.code,
                refusal.retry_after_seconds,
            )
            return refusal

        assert allowed_decision is not None
        return allowed_decision

    def prune_expired(self, now: float | None = None) -> dict[str, int]:
        stamp = self._clock() if now is None else now
        with self._lock:
            current_day = _day_key(self._wall_clock(), self._tz)
            return {
                'rpm_buckets_pruned': self._rpm_store.prune_expired(stamp),
                'daily_buckets_pruned': self._daily_store.prune_other_days(current_day),
            }


# ---------------------------------------------------------------------------
# 3. Global LLM Daily Cost Hard Circuit Breaker
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GlobalDailyCostConfig:
    daily_budget_micro_usd: int = 0
    warn_ratio: Decimal = DEFAULT_WARN_RATIO
    force_open: bool = False
    day_timezone: str = 'UTC'
    config_invalid: bool = False

    def __post_init__(self) -> None:
        _resolve_timezone(self.day_timezone)
        if (
            not _is_strict_int(self.daily_budget_micro_usd)
            or not 0 <= self.daily_budget_micro_usd <= MAX_DAILY_BUDGET_USD * USD_TO_MICRO_USD
            or type(self.warn_ratio) is not Decimal
            or not self.warn_ratio.is_finite()
            or self.warn_ratio <= 0
            or self.warn_ratio > 1
            or type(self.force_open) is not bool
            or type(self.config_invalid) is not bool
        ):
            raise ValueError('invalid GlobalDailyCostConfig bounds')

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        day_timezone: str = 'UTC',
    ) -> 'GlobalDailyCostConfig':
        source = os.environ if env is None else env
        budget_micro, ok_budget = _parse_usd_micro_env(
            source, SWITCH_LLM_DAILY_BUDGET_USD, DEFAULT_DAILY_BUDGET_USD,
        )
        warn_ratio, ok_ratio = _parse_ratio_env(
            source, SWITCH_LLM_DAILY_BUDGET_WARN_RATIO, DEFAULT_WARN_RATIO,
        )
        force_open, ok_force = _parse_force_open_env(
            source, SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
        )
        all_ok = ok_budget and ok_ratio and ok_force
        return cls(
            daily_budget_micro_usd=budget_micro if (ok_budget and ok_ratio) else 0,
            warn_ratio=warn_ratio if ok_ratio else DEFAULT_WARN_RATIO,
            force_open=force_open,
            day_timezone=day_timezone,
            config_invalid=not all_ok,
        )


class GlobalDailyCostBreaker:
    """Tracks daily cumulative LLM cost in integer micro-USD with soft-warn and hard-trip.

    Defaults fail-closed: a 0 USD budget, invalid env configuration, or
    CJ_LLM_COST_BREAKER_FORCE_OPEN=on immediately returns 503 service_budget_paused.
    Daily exhaustion resets automatically at the configured midnight boundary (UTC or
    Asia/Shanghai); force-open and invalid-config states never auto-reset across days.
    """

    def __init__(
        self,
        config: GlobalDailyCostConfig | None = None,
        *,
        store: CostLedgerStore | None = None,
        on_alert: Callable[[CostAlertEvent], None] | None = None,
        wall_clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.config = GlobalDailyCostConfig() if config is None else config
        self._tz = _resolve_timezone(self.config.day_timezone)
        self._store: CostLedgerStore = InMemoryCostLedgerStore() if store is None else store
        self._on_alert = on_alert
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._force_open = self.config.force_open
        self._last_day_key: str | None = None
        self._recent_alerts: deque[CostAlertEvent] = deque(maxlen=DEFAULT_RECENT_ALERTS)

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        day_timezone: str = 'UTC',
        store: CostLedgerStore | None = None,
        on_alert: Callable[[CostAlertEvent], None] | None = None,
        wall_clock: Callable[[], datetime] = _utc_now,
    ) -> 'GlobalDailyCostBreaker':
        return cls(
            GlobalDailyCostConfig.from_env(env, day_timezone=day_timezone),
            store=store,
            on_alert=on_alert,
            wall_clock=wall_clock,
        )

    def _emit_alerts(self, events: list[CostAlertEvent]) -> None:
        for event in events:
            _audit.warning(
                'PUBLIC_COST_BREAKER event=%s day_key=%s tz=%s spent_micro_usd=%d '
                'budget_micro_usd=%d reason=%s requests=%d',
                event.event_type,
                event.day_key,
                event.day_timezone,
                event.spent_micro_usd,
                event.daily_budget_micro_usd,
                event.reason,
                event.request_count,
            )
            if self._on_alert is not None:
                try:
                    self._on_alert(event)
                except Exception as exc:
                    _audit.warning('PUBLIC_COST_BREAKER_ALERT_ERROR error=%s', type(exc).__name__)

    def _sync_day_locked(self, now_dt: datetime) -> tuple[DailyCostState, list[CostAlertEvent]]:
        day_key = _day_key(now_dt, self._tz)
        state = self._store.get_state(day_key)
        events: list[CostAlertEvent] = []
        if self._last_day_key is None:
            self._last_day_key = day_key
        elif day_key > self._last_day_key:
            if not self.config.config_invalid and not self._force_open and self.config.daily_budget_micro_usd > 0:
                event = CostAlertEvent(
                    event_type='budget_reset',
                    day_key=day_key,
                    day_timezone=self.config.day_timezone,
                    spent_micro_usd=state.spent_micro_usd,
                    daily_budget_micro_usd=self.config.daily_budget_micro_usd,
                    warn_ratio=format(self.config.warn_ratio, 'f'),
                    reason='day_rollover',
                    request_count=state.request_count,
                )
                events.append(event)
                self._recent_alerts.append(event)
            self._last_day_key = day_key
        return state, events

    def _blocked_reason_locked(self, state: DailyCostState) -> str | None:
        if self.config.config_invalid:
            return 'config_invalid'
        if self._force_open:
            return 'force_open'
        if self.config.daily_budget_micro_usd == 0:
            return 'budget_exhausted'
        exposure = state.spent_micro_usd + state.held_micro_usd
        if state.tripped or exposure >= self.config.daily_budget_micro_usd:
            return 'budget_exhausted'
        return None

    def set_force_open(self, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise ValueError('enabled must be a bool')
        with self._lock:
            self._force_open = enabled
        _audit.warning('PUBLIC_COST_BREAKER_FORCE_OPEN enabled=%s', enabled)

    def check(self, estimated_micro_usd: int = 0) -> GuardDecision:
        if not _is_strict_int(estimated_micro_usd) or estimated_micro_usd < 0:
            raise ValueError('estimated_micro_usd must be a non-negative int')
        events: list[CostAlertEvent] = []
        decision: GuardDecision
        with self._lock:
            now_dt = self._wall_clock()
            state, events = self._sync_day_locked(now_dt)
            reason = self._blocked_reason_locked(state)
            exposure = state.spent_micro_usd + state.held_micro_usd
            if reason is None and estimated_micro_usd > 0:
                if exposure + estimated_micro_usd > self.config.daily_budget_micro_usd:
                    reason = 'budget_would_exceed'
            if reason is not None:
                retry_after = (
                    FORCE_OPEN_RETRY_AFTER_SECONDS
                    if reason in ('config_invalid', 'force_open')
                    else _seconds_until_next_day(now_dt, self._tz)
                )
                decision = GuardDecision(
                    allowed=False,
                    status_code=503,
                    code='service_budget_paused',
                    retry_after_seconds=retry_after,
                    metadata={
                        'reason': reason,
                        'day_key': state.day_key,
                        'day_timezone': self.config.day_timezone,
                        'spent_micro_usd': state.spent_micro_usd,
                        'held_micro_usd': state.held_micro_usd,
                        'daily_budget_micro_usd': self.config.daily_budget_micro_usd,
                    },
                )
            else:
                remaining = max(0, self.config.daily_budget_micro_usd - exposure)
                decision = GuardDecision(
                    allowed=True,
                    status_code=200,
                    code='allowed',
                    remaining=remaining,
                    metadata={
                        'day_key': state.day_key,
                        'day_timezone': self.config.day_timezone,
                        'spent_micro_usd': state.spent_micro_usd,
                        'held_micro_usd': state.held_micro_usd,
                        'daily_budget_micro_usd': self.config.daily_budget_micro_usd,
                    },
                )
        self._emit_alerts(events)
        return decision

    def record_cost_micro_usd(self, micro_usd: int) -> DailyCostState:
        if not _is_strict_int(micro_usd) or micro_usd < 0:
            raise ValueError('micro_usd must be a non-negative int')
        events: list[CostAlertEvent] = []
        with self._lock:
            now_dt = self._wall_clock()
            synced_state, events = self._sync_day_locked(now_dt)
            budget = self.config.daily_budget_micro_usd
            allow_trip = not self.config.config_invalid and not self._force_open
            update = self._store.add_cost(
                synced_state.day_key,
                micro_usd,
                budget_micro_usd=budget,
                warn_ratio=self.config.warn_ratio,
                allow_trip=allow_trip,
            )
            updated = update.state
            warn_ratio_str = format(self.config.warn_ratio, 'f')

            if update.warn_triggered:
                warn_event = CostAlertEvent(
                    event_type='budget_warning',
                    day_key=updated.day_key,
                    day_timezone=self.config.day_timezone,
                    spent_micro_usd=updated.spent_micro_usd,
                    daily_budget_micro_usd=budget,
                    warn_ratio=warn_ratio_str,
                    reason='warn_threshold_reached',
                    request_count=updated.request_count,
                )
                events.append(warn_event)
                self._recent_alerts.append(warn_event)

            if update.trip_triggered:
                trip_event = CostAlertEvent(
                    event_type='budget_tripped',
                    day_key=updated.day_key,
                    day_timezone=self.config.day_timezone,
                    spent_micro_usd=updated.spent_micro_usd,
                    daily_budget_micro_usd=budget,
                    warn_ratio=warn_ratio_str,
                    reason='budget_exhausted',
                    request_count=updated.request_count,
                )
                events.append(trip_event)
                self._recent_alerts.append(trip_event)

        self._emit_alerts(events)
        return updated

    def record_cost_usd(self, usd: str | int | Decimal) -> DailyCostState:
        return self.record_cost_micro_usd(usd_to_micro_usd(usd))

    def snapshot(self) -> dict[str, object]:
        events: list[CostAlertEvent] = []
        with self._lock:
            now_dt = self._wall_clock()
            state, events = self._sync_day_locked(now_dt)
            reason = self._blocked_reason_locked(state)
            result: dict[str, object] = {
                'day_key': state.day_key,
                'day_timezone': self.config.day_timezone,
                'spent_micro_usd': state.spent_micro_usd,
                'held_micro_usd': state.held_micro_usd,
                'daily_budget_micro_usd': self.config.daily_budget_micro_usd,
                'remaining_micro_usd': max(
                    0, self.config.daily_budget_micro_usd - (state.spent_micro_usd + state.held_micro_usd)
                ),
                'warn_ratio': format(self.config.warn_ratio, 'f'),
                'warn_emitted': state.warn_emitted,
                'tripped': reason is not None,
                'force_open': self._force_open,
                'config_invalid': self.config.config_invalid,
                'request_count': state.request_count,
                'reason': reason,
            }
        self._emit_alerts(events)
        return result

    def recent_alerts(self) -> tuple[CostAlertEvent, ...]:
        with self._lock:
            return tuple(self._recent_alerts)
