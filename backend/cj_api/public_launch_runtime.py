"""Runtime wiring for #3648 public-launch guard across API and worker processes.

Gated behind ``CJ_PUBLIC_LAUNCH_GUARD_ENABLED`` (default ``off``; invalid values fail closed
as ``on``). When ``off``, middleware passes straight through with zero I/O or behavioral change.

Cross-process daily LLM cost sharing (zero new DB migration, zero new Docker volume):
  - ``worker`` holds ``/srv/g2c-beta/control/budget:/control/budget`` (read-write) and records
    every settled ``kind='model'`` receipt into ``/control/budget/public-launch-daily-llm-cost.json``
    using ``fcntl.flock`` + ``os.fsync`` + atomic ``os.replace``.
  - ``api`` already mounts ``/srv/g2c-beta/control:/control:ro`` (read-only) and reads that file
    without creating any lock file. Missing file before the first call reads as 0 spent; any
    corrupt, oversized, symlinked, or unreadable existing file fails closed (``tripped=True``).
  - ``adoption.json`` and ``adoption.lock`` are never touched.

Note on scope: ``RegistrationAbuseGuard`` and ``FreeTierQuotaGuard`` keep bounded per-process
in-memory sliding windows (matching ``deploy/hk/login_throttle.py`` and ``deploy/hk/admission.py``);
``GlobalDailyCostBreaker`` shares exact daily micro-USD spend across worker and API via the
atomic JSON ledger file.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
import fcntl
import json
import logging
import os
from pathlib import Path
import re
import stat
import threading
import time
from typing import Any
from uuid import uuid4

from cj_strict_json import compact, reject_duplicates

from .public_launch_guard import (
    ALL_RUNTIME_SWITCHES,
    CostAlertEvent,
    CostLedgerStore,
    CostLedgerUpdate,
    DEFAULT_MAX_COST_DAYS,
    DailyCostState,
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GuardDecision,
    InMemoryCostLedgerStore,
    RegistrationAbuseGuard,
    SUSPENSION_EXEMPT_PATH_PREFIXES,
    _is_exempt_path,
    normalize_email,
    normalize_ip,
    public_launch_guard_enabled,
)

DEFAULT_COST_LEDGER_PATH = Path('/control/budget/public-launch-daily-llm-cost.json')
COST_LEDGER_VERSION = 'public-launch-cost-ledger.1'
MAX_COST_LEDGER_BYTES = 262_144
DEFAULT_DAY_TIMEZONE = 'UTC'
# Conservative FX floor (7.0 CNY = 1.0 USD) so CNY-priced model receipts never under-count USD spend.
# AuthorizationBudget stores CNY fixed-point in 10^-7 CNY; 1 micro-USD = 10^-6 USD = 7 * 10^-6 CNY = 70 units.
CONSERVATIVE_CNY_PER_USD = Decimal('7.0')
CNY_FIXED_PER_MICRO_USD = 70
UNATTRIBUTED_IP = '0.0.0.0'
MAX_SIGNUP_BODY_BYTES = 8192

ALWAYS_EXEMPT_PATH_PREFIXES: tuple[str, ...] = (
    '/health',
    '/v1/probe',
    '/v1/notice',
    *SUSPENSION_EXEMPT_PATH_PREFIXES,
)

# (method, path) -> (audit action, extract email from JSON body when present)
# Keep POST /v2/account-sessions out of this email-cooldown/signup-IP bucket: it serves password,
# Apple, Google, email-code, and link sign-ins (and formal_signin.py enforces its own Throttle).
SIGNUP_ROUTE_ACTIONS: Mapping[tuple[str, str], tuple[str, bool]] = {
    ('POST', '/v2/account-email-challenges'): ('email_challenge', True),
    ('POST', '/v2/account-signin-nonces'): ('signin_nonce', False),
    ('POST', '/v1/demo-invite-sessions'): ('demo_invite', False),
    ('POST', '/v2/demo-invite-sessions'): ('demo_invite', False),
}

LLM_GUARDED_ROUTES: frozenset[tuple[str, str]] = frozenset((
    ('POST', '/v1/messages'),
    ('POST', '/v2/messages'),
    ('POST', '/v3/messages'),
    ('POST', '/v4/messages'),
    ('POST', '/v1/demo-dialogue/messages'),
    ('POST', '/v1/lio/messages'),
    ('POST', '/v2/lio/messages'),
    ('POST', '/v3/lio/messages'),
    ('POST', '/v4/lio/messages'),
    ('POST', '/v1/tools/translate'),
    ('POST', '/v1/tools/tts'),
    ('POST', '/v1/tools/translate/image-layout'),
    ('POST', '/v1/tools/roadbook/places'),
    ('POST', '/v1/tools/menu/explain'),
))

_DAY_KEY_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', re.ASCII)
_STATE_KEYS = frozenset(('spent_micro_usd', 'warn_emitted', 'tripped', 'request_count'))
_ROOT_KEYS = frozenset(('version', 'days'))
_audit = logging.getLogger('cj_usage.audit')

_ERROR_MESSAGES: Mapping[str, tuple[str, str, str, str]] = {
    # code: (category, recovery, message_en, message_zh)
    'signup_ip_hourly_limit_exceeded': (
        'rate_limit', 'retry_later',
        'Too many sign-up attempts; please try again later',
        '注册尝试过于频繁，请稍后再试',
    ),
    'signup_ip_daily_limit_exceeded': (
        'rate_limit', 'retry_later',
        'Daily sign-up limit reached; please try again tomorrow',
        '今日注册尝试次数已达上限，请明天再试',
    ),
    'signup_email_cooldown_active': (
        'rate_limit', 'retry_later',
        'Please wait before requesting another verification code',
        '请稍候再重新获取验证码',
    ),
    'signup_email_daily_limit_exceeded': (
        'rate_limit', 'retry_later',
        'Daily verification code limit reached; please try again tomorrow',
        '今日验证码获取次数已达上限，请明天再试',
    ),
    'free_rpm_limit_exceeded': (
        'rate_limit', 'retry_later',
        'Too many requests right now; please retry shortly',
        '请求过于频繁，请稍后重试',
    ),
    'free_daily_quota_exceeded': (
        'quota', 'retry_later',
        'Daily free question limit reached; please come back tomorrow',
        '今日免费提问次数已用完，请明天再来',
    ),
    'account_suspended': (
        'access', 'do_not_retry',
        'This account is temporarily suspended; account deletion and order support remain available',
        '当前账号已被暂停使用；注销账号与订单查询/退款功能仍可正常访问',
    ),
    'service_budget_paused': (
        'capacity', 'retry_later',
        'Lio is temporarily paused due to daily capacity limits; please try again later',
        '服务今日已达容量上限，暂时休息中，请稍后再试',
    ),
    'guard_misconfigured': (
        'capacity', 'retry_later',
        'Service protection is temporarily unavailable; please retry shortly',
        '服务暂不可用，请稍后重试',
    ),
}


def cny_fixed_to_micro_usd(cny_fixed: int) -> int:
    """Convert non-negative fixed-point CNY (10^-7 CNY) conservatively up to integer micro-USD."""
    if type(cny_fixed) is not int or cny_fixed < 0:
        raise ValueError('cny_fixed must be a non-negative int')
    if cny_fixed == 0:
        return 0
    return (cny_fixed + CNY_FIXED_PER_MICRO_USD - 1) // CNY_FIXED_PER_MICRO_USD


def model_receipt_micro_usd(raw_receipt: str) -> int:
    """Compute conservative integer micro-USD cost for a settled ``kind='model'`` receipt."""
    from cj_usage.authorization_budget import CNY_SCALE, LIMITS, _price_receipt

    estimate = _price_receipt('model', raw_receipt)
    if estimate is None:
        # Unpriceable model receipt keeps the conservative 1 CNY hold (matches AuthorizationBudget).
        estimate = LIMITS['model'][1] * CNY_SCALE
    return cny_fixed_to_micro_usd(estimate)


def _corrupt_state(day_key: str) -> DailyCostState:
    return DailyCostState(day_key=day_key, spent_micro_usd=0, warn_emitted=True, tripped=True, request_count=0)


def _validate_day_entry(entry: object, day_key: str) -> DailyCostState:
    if type(entry) is not dict or set(entry) != _STATE_KEYS:
        raise ValueError('invalid ledger day entry')
    spent = entry['spent_micro_usd']
    requests = entry['request_count']
    warn_emitted = entry['warn_emitted']
    tripped = entry['tripped']
    if (
        type(spent) is not int or spent < 0
        or type(requests) is not int or requests < 0
        or type(warn_emitted) is not bool
        or type(tripped) is not bool
    ):
        raise ValueError('invalid ledger day values')
    return DailyCostState(
        day_key=day_key,
        spent_micro_usd=spent,
        warn_emitted=warn_emitted,
        tripped=tripped,
        request_count=requests,
    )


def _parse_ledger_bytes(raw: bytes) -> dict[str, DailyCostState]:
    if len(raw) > MAX_COST_LEDGER_BYTES:
        raise ValueError('ledger file exceeds size bound')
    parsed = json.loads(
        raw.decode('utf-8'),
        object_pairs_hook=reject_duplicates(ValueError, 'duplicate ledger key'),
    )
    if type(parsed) is not dict or set(parsed) != _ROOT_KEYS or parsed['version'] != COST_LEDGER_VERSION:
        raise ValueError('invalid ledger root')
    days_raw = parsed['days']
    if type(days_raw) is not dict or len(days_raw) > DEFAULT_MAX_COST_DAYS:
        raise ValueError('invalid ledger days')
    days: dict[str, DailyCostState] = {}
    for key, entry in days_raw.items():
        if type(key) is not str or _DAY_KEY_RE.fullmatch(key) is None:
            raise ValueError('invalid ledger day key')
        days[key] = _validate_day_entry(entry, key)
    return days


def _encode_ledger_days(days: Mapping[str, DailyCostState], *, max_days: int) -> bytes:
    kept_keys = sorted(days.keys())[-max_days:]
    payload = {
        'version': COST_LEDGER_VERSION,
        'days': {
            key: {
                'spent_micro_usd': days[key].spent_micro_usd,
                'warn_emitted': days[key].warn_emitted,
                'tripped': days[key].tripped,
                'request_count': days[key].request_count,
            }
            for key in kept_keys
        },
    }
    return compact(payload, sort_keys=True)


def _fsync_dir(directory: Path) -> None:
    try:
        dir_fd = os.open(directory, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


class FileCostLedgerStore:
    """Atomic cross-process daily LLM cost ledger backed by a single JSON file.

    Writers (``worker``) serialize with an in-process lock plus ``fcntl.flock`` on a sibling
    ``.lock`` file and replace the ledger via ``fsync`` + ``os.replace``. Readers (``api`` on
    a read-only ``/control:ro`` mount) open the file directly with ``O_RDONLY | O_NOFOLLOW`` and
    never create or touch any lock file.
    """

    def __init__(self, path: str | Path = DEFAULT_COST_LEDGER_PATH, *, max_days: int = DEFAULT_MAX_COST_DAYS) -> None:
        if type(max_days) is not int or max_days < 1:
            raise ValueError('max_days must be a positive int')
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + '.lock')
        self._max_days = max_days
        self._thread_lock = threading.Lock()

    def _read_days(self) -> tuple[dict[str, DailyCostState] | None, bool]:
        """Return ``(days, corrupt)``. Missing file returns ``({}, False)``."""
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        try:
            fd = os.open(self.path, flags)
        except FileNotFoundError:
            return {}, False
        except OSError:
            return None, True
        try:
            with os.fdopen(fd, 'rb') as source:
                metadata = os.fstat(source.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_COST_LEDGER_BYTES:
                    return None, True
                raw = source.read(MAX_COST_LEDGER_BYTES + 1)
            return _parse_ledger_bytes(raw), False
        except (OSError, ValueError, UnicodeError, RecursionError):
            return None, True

    def _write_days_atomic(self, days: Mapping[str, DailyCostState]) -> None:
        encoded = _encode_ledger_days(days, max_days=self._max_days)
        if len(encoded) > MAX_COST_LEDGER_BYTES:
            raise ValueError('encoded ledger exceeds size bound')
        tmp_name = f'.{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp'
        tmp_path = self.path.with_name(tmp_name)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
        try:
            fd = os.open(tmp_path, flags, 0o600)
        except FileExistsError:
            tmp_path.unlink(missing_ok=True)
            fd = os.open(tmp_path, flags, 0o600)
        try:
            with os.fdopen(fd, 'wb') as output:
                output.write(encoded)
                output.flush()
                os.fsync(output.fileno())
            os.replace(tmp_path, self.path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        _fsync_dir(self.path.parent)

    def _open_lock_fd(self) -> int:
        flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
        return os.open(self._lock_path, flags, 0o600)

    def get_state(self, day_key: str) -> DailyCostState:
        days, corrupt = self._read_days()
        if corrupt or days is None:
            _audit.warning('PUBLIC_COST_LEDGER_CORRUPT mode=fail_closed')
            return _corrupt_state(day_key)
        return days.get(day_key, DailyCostState(day_key=day_key))

    def save_state(self, state: DailyCostState) -> None:
        if _DAY_KEY_RE.fullmatch(state.day_key) is None:
            raise ValueError('invalid day_key')
        with self._thread_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock_fd = self._open_lock_fd()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                days, corrupt = self._read_days()
                if corrupt or days is None:
                    _audit.warning('PUBLIC_COST_LEDGER_CORRUPT mode=refuse_overwrite')
                    raise RuntimeError('public_cost_ledger_corrupt')
                days[state.day_key] = state
                self._write_days_atomic(days)
            finally:
                os.close(lock_fd)

    def add_cost(
        self,
        day_key: str,
        delta_micro_usd: int,
        *,
        budget_micro_usd: int,
        warn_ratio: Decimal,
        allow_trip: bool = True,
    ) -> CostLedgerUpdate:
        if _DAY_KEY_RE.fullmatch(day_key) is None:
            raise ValueError('invalid day_key')
        if type(delta_micro_usd) is not int or delta_micro_usd < 0:
            raise ValueError('delta_micro_usd must be a non-negative int')
        if type(budget_micro_usd) is not int or budget_micro_usd < 0:
            raise ValueError('budget_micro_usd must be a non-negative int')
        if type(warn_ratio) is not Decimal or not warn_ratio.is_finite() or warn_ratio <= 0 or warn_ratio > 1:
            raise ValueError('warn_ratio must be a finite Decimal in (0, 1]')
        if type(allow_trip) is not bool:
            raise ValueError('allow_trip must be a bool')

        with self._thread_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock_fd = self._open_lock_fd()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                days, corrupt = self._read_days()
                if corrupt or days is None:
                    # Preserve corrupt evidence on disk and fail closed instead of resetting spend to 0.
                    _audit.warning('PUBLIC_COST_LEDGER_CORRUPT mode=fail_closed_preserve')
                    return CostLedgerUpdate(
                        state=_corrupt_state(day_key),
                        warn_triggered=False,
                        trip_triggered=False,
                    )
                state = days.get(day_key, DailyCostState(day_key=day_key))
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
                )
                days[day_key] = updated
                self._write_days_atomic(days)
                return CostLedgerUpdate(
                    state=updated,
                    warn_triggered=warn_triggered,
                    trip_triggered=trip_triggered,
                )
            finally:
                os.close(lock_fd)


def extract_client_ip(headers: Mapping[str, Any] | list[tuple[bytes, bytes]], client_host: str | None = None) -> str:
    """Extract a canonical client IP without trusting attacker-spoofed multi-hop headers.

    Current HK architecture: Caddy (``api-beta.go2china.space``) has no ``trusted_proxies``
    configured, so it strips client-supplied ``X-Forwarded-For`` and writes a single peer IP.
    Do NOT enable ``trusted_proxies`` in ``deploy/hk/Caddyfile`` (e.g., behind a CDN/SLB) without
    first updating this helper to peel trusted proxy hops from right to left; otherwise all
    proxied multi-hop requests will collapse into ``UNATTRIBUTED_IP``. If multiple header
    entries or comma-separated values appear today, never read the leftmost untrusted address:
    collapse onto ``UNATTRIBUTED_IP`` so spoofers share one conservative bucket instead of
    evading per-IP limits.
    """
    xff_values: list[str] = []
    if isinstance(headers, (list, tuple)):
        for raw_key, raw_value in headers:
            key = raw_key.decode('latin-1') if isinstance(raw_key, (bytes, bytearray)) else str(raw_key)
            if key.lower() == 'x-forwarded-for':
                val = raw_value.decode('latin-1') if isinstance(raw_value, (bytes, bytearray)) else str(raw_value)
                xff_values.append(val)
    else:
        getlist = getattr(headers, 'getlist', None)
        if callable(getlist):
            xff_values = list(getlist('x-forwarded-for'))
        else:
            for key, value in headers.items():
                if str(key).lower() == 'x-forwarded-for':
                    xff_values.append(str(value))

    if xff_values:
        if len(xff_values) != 1 or ',' in xff_values[0]:
            return UNATTRIBUTED_IP
        try:
            return normalize_ip(xff_values[0])
        except ValueError:
            return UNATTRIBUTED_IP

    if type(client_host) is str and client_host:
        try:
            return normalize_ip(client_host)
        except ValueError:
            return UNATTRIBUTED_IP
    return UNATTRIBUTED_IP


def _extract_bearer_token(raw_headers: list[tuple[bytes, bytes]]) -> str | None:
    values = [v.decode('latin-1') for k, v in raw_headers if k.lower() == b'authorization']
    if len(values) != 1:
        return None
    scheme, separator, token = values[0].partition(' ')
    if scheme.lower() != 'bearer' or not separator or not token or ',' in token or any(ch.isspace() for ch in token):
        return None
    return token


def _extract_email_from_json(body: bytes) -> str | None:
    if not body or len(body) > MAX_SIGNUP_BODY_BYTES:
        return None
    try:
        parsed = json.loads(body.decode('utf-8'), object_pairs_hook=reject_duplicates(ValueError, 'dup'))
    except (ValueError, UnicodeError, RecursionError):
        return None
    if type(parsed) is not dict:
        return None
    email = parsed.get('email')
    if type(email) is not str:
        return None
    try:
        return normalize_email(email)
    except ValueError:
        return None


def decision_response_body(decision: GuardDecision, *, request_id: str) -> bytes:
    """Build a zero-PII JSON error body aligned with G2C ErrorResponse and LioRecoveryState."""
    category, recovery, msg_en, msg_zh = _ERROR_MESSAGES.get(
        decision.code,
        ('capacity', 'retry_later', 'Request temporarily unavailable', '请求暂不可用'),
    )
    payload: dict[str, Any] = {
        'request_id': request_id,
        'code': decision.code,
        'error': {
            'code': decision.code,
            'category': category,
            'message_en': msg_en,
            'message_zh': msg_zh,
            'outcome': 'failed',
            'recovery': recovery,
        },
    }
    if decision.retry_after_seconds > 0:
        payload['retry_after'] = decision.retry_after_seconds
    return compact(payload, ensure_ascii=False)


class PublicLaunchGuardRuntime:
    """Lazy, thread-safe coordinator binding #3648 guards to API and worker lifecycles."""

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        cost_ledger_path: str | Path | None = None,
        cost_store: CostLedgerStore | None = None,
        day_timezone: str = DEFAULT_DAY_TIMEZONE,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] | None = None,
        on_alert: Callable[[CostAlertEvent], None] | None = None,
        hash_salt: str = '',
    ) -> None:
        self._env = env
        self._day_timezone = day_timezone
        self._clock = clock
        self._wall_clock = wall_clock
        self._on_alert = on_alert
        self._hash_salt = hash_salt
        if cost_store is not None:
            self.cost_store: CostLedgerStore = cost_store
        elif cost_ledger_path is not None:
            self.cost_store = FileCostLedgerStore(cost_ledger_path)
        else:
            self.cost_store = InMemoryCostLedgerStore()
        self._lock = threading.Lock()
        self._signature: tuple[str | None, ...] | None = None
        self._reg_guard: RegistrationAbuseGuard | None = None
        self._quota_guard: FreeTierQuotaGuard | None = None
        self._cost_breaker: GlobalDailyCostBreaker | None = None

    def _source_env(self) -> Mapping[str, str]:
        return os.environ if self._env is None else self._env

    def enabled(self) -> bool:
        return public_launch_guard_enabled(self._source_env())

    def _guards(self) -> tuple[RegistrationAbuseGuard, FreeTierQuotaGuard, GlobalDailyCostBreaker]:
        source = self._source_env()
        signature = tuple(source.get(name) for name in ALL_RUNTIME_SWITCHES)
        with self._lock:
            if (
                self._signature != signature
                or self._reg_guard is None
                or self._quota_guard is None
                or self._cost_breaker is None
            ):
                quota_kwargs: dict[str, Any] = {
                    'day_timezone': self._day_timezone,
                    'clock': self._clock,
                    'hash_salt': self._hash_salt,
                }
                cost_kwargs: dict[str, Any] = {
                    'day_timezone': self._day_timezone,
                    'store': self.cost_store,
                    'on_alert': self._on_alert,
                }
                if self._wall_clock is not None:
                    quota_kwargs['wall_clock'] = self._wall_clock
                    cost_kwargs['wall_clock'] = self._wall_clock
                self._reg_guard = RegistrationAbuseGuard.from_env(
                    source, clock=self._clock, hash_salt=self._hash_salt,
                )
                self._quota_guard = FreeTierQuotaGuard.from_env(source, **quota_kwargs)
                self._cost_breaker = GlobalDailyCostBreaker.from_env(source, **cost_kwargs)
                self._signature = signature
            return self._reg_guard, self._quota_guard, self._cost_breaker

    def is_exempt_path(self, path: str | None) -> bool:
        return _is_exempt_path(path, ALWAYS_EXEMPT_PATH_PREFIXES)

    def check_signup(self, ip: str, email: str | None = None, *, action: str = 'signup') -> GuardDecision:
        if not self.enabled():
            return GuardDecision(allowed=True, status_code=200, code='guard_disabled')
        reg_guard, _, _ = self._guards()
        return reg_guard.check_and_record(ip, email, action=action)

    def check_request(self, subject: str, *, path: str, is_llm_route: bool) -> GuardDecision:
        if not self.enabled():
            return GuardDecision(allowed=True, status_code=200, code='guard_disabled')
        if self.is_exempt_path(path):
            return GuardDecision(allowed=True, status_code=200, code='exempt_path')
        _, quota_guard, cost_breaker = self._guards()
        # 1. Check suspension first (without consuming quota).
        suspension = quota_guard.check_and_record(subject, action='request', path=path, consume_quota=False)
        if not suspension.allowed:
            return suspension
        if not is_llm_route:
            return suspension
        # 2. Check global LLM daily budget before burning a traveler's RPM or daily quota.
        budget = cost_breaker.check()
        if not budget.allowed:
            return budget
        # 3. Enforce per-user RPM burst and daily free-tier turns limit.
        return quota_guard.check_and_record(subject, action='chat_turn', path=path, consume_quota=True)

    def check_llm_budget(self) -> GuardDecision:
        if not self.enabled():
            return GuardDecision(allowed=True, status_code=200, code='guard_disabled')
        _, _, cost_breaker = self._guards()
        return cost_breaker.check()

    def record_model_receipt(self, attempt: str, raw_receipt: str) -> DailyCostState | None:
        del attempt  # never logged to keep logs identifier-minimal
        if not self.enabled():
            return None
        try:
            micro_usd = model_receipt_micro_usd(raw_receipt)
            _, _, cost_breaker = self._guards()
            return cost_breaker.record_cost_micro_usd(micro_usd)
        except Exception as exc:
            # Never turn an already-settled supplier receipt into UNKNOWN.
            _audit.warning('PUBLIC_COST_LEDGER_RECORD_ERROR error=%s', type(exc).__name__)
            return None

    def install_worker_hooks(self) -> None:
        from cj_usage.authorization_budget import set_model_cost_hooks
        from cj_usage.metered_exit import BudgetUnknown

        def before_begin() -> None:
            decision = self.check_llm_budget()
            if not decision.allowed:
                raise BudgetUnknown(decision.code)

        def after_finish(attempt: str, raw_receipt: str) -> None:
            self.record_model_receipt(attempt, raw_receipt)

        set_model_cost_hooks(before_begin=before_begin, after_finish=after_finish)

    @staticmethod
    def uninstall_worker_hooks() -> None:
        from cj_usage.authorization_budget import set_model_cost_hooks

        set_model_cost_hooks(before_begin=None, after_finish=None)


class PublicLaunchGuardMiddleware:
    """Pure ASGI middleware (SSE-safe) enforcing #3648 when CJ_PUBLIC_LAUNCH_GUARD_ENABLED=on."""

    def __init__(
        self,
        app: Any,
        runtime: PublicLaunchGuardRuntime,
        *,
        verify_subject: Callable[[str], str | None] | None = None,
    ) -> None:
        self.app = app
        self.runtime = runtime
        self._verify_subject = verify_subject

    async def _send_decision(self, send: Any, decision: GuardDecision) -> None:
        request_id = str(uuid4())
        body = decision_response_body(decision, request_id=request_id)
        headers: list[tuple[bytes, bytes]] = [
            (b'content-type', b'application/json'),
            (b'content-length', str(len(body)).encode('ascii')),
            (b'cache-control', b'no-store'),
            (b'x-request-id', request_id.encode('ascii')),
        ]
        if decision.retry_after_seconds > 0:
            headers.append((b'retry-after', str(decision.retry_after_seconds).encode('ascii')))
        await send({'type': 'http.response.start', 'status': decision.status_code, 'headers': headers})
        await send({'type': 'http.response.body', 'body': body})

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get('type') != 'http' or not self.runtime.enabled():
            await self.app(scope, receive, send)
            return

        path = scope.get('path', '')
        if self.runtime.is_exempt_path(path):
            await self.app(scope, receive, send)
            return

        method = str(scope.get('method', '')).upper()
        raw_headers = list(scope.get('headers') or ())

        signup_spec = SIGNUP_ROUTE_ACTIONS.get((method, path))
        if signup_spec is not None:
            action, wants_email = signup_spec
            client = scope.get('client')
            client_host = client[0] if isinstance(client, (tuple, list)) and client else None
            client_ip = extract_client_ip(raw_headers, client_host)
            email: str | None = None
            replay_messages: list[dict[str, Any]] | None = None

            if wants_email:
                replay_messages = []
                chunks: list[bytes] = []
                total = 0
                oversized = False
                while True:
                    message = await receive()
                    replay_messages.append(message)
                    if message.get('type') != 'http.request':
                        break
                    chunk = message.get('body', b'')
                    total += len(chunk)
                    if total > MAX_SIGNUP_BODY_BYTES:
                        oversized = True
                        break
                    chunks.append(chunk)
                    if not message.get('more_body', False):
                        break
                if not oversized:
                    email = _extract_email_from_json(b''.join(chunks))

            decision = self.runtime.check_signup(client_ip, email, action=action)
            if not decision.allowed:
                await self._send_decision(send, decision)
                return

            if replay_messages is not None:
                buffered = list(replay_messages)
                index = 0

                async def replay_receive() -> dict[str, Any]:
                    nonlocal index
                    if index < len(buffered):
                        item = buffered[index]
                        index += 1
                        return item
                    return await receive()

                await self.app(scope, replay_receive, send)
                return

            await self.app(scope, receive, send)
            return

        token = _extract_bearer_token(raw_headers)
        if token is not None and self._verify_subject is not None:
            try:
                subject = self._verify_subject(token)
            except Exception:
                subject = None
            if type(subject) is str and subject:
                decision = self.runtime.check_request(
                    subject,
                    path=path,
                    is_llm_route=(method, path) in LLM_GUARDED_ROUTES,
                )
                if not decision.allowed:
                    await self._send_decision(send, decision)
                    return

        await self.app(scope, receive, send)


def install_public_launch_guard(
    app: Any,
    *,
    runtime: PublicLaunchGuardRuntime | None = None,
    verify_subject: Callable[[str], str | None] | None = None,
) -> PublicLaunchGuardRuntime:
    """Install ``PublicLaunchGuardMiddleware`` once on ``app`` and expose runtime on ``app.state``."""
    existing = getattr(getattr(app, 'state', None), 'public_launch_guard', None)
    if existing is not None:
        return existing
    if runtime is None:
        ledger_path = DEFAULT_COST_LEDGER_PATH if os.environ.get('CJ_DEPLOY_TARGET') == 'hk-beta' else None
        runtime = PublicLaunchGuardRuntime(cost_ledger_path=ledger_path)
    app.state.public_launch_guard = runtime
    app.add_middleware(PublicLaunchGuardMiddleware, runtime=runtime, verify_subject=verify_subject)
    return runtime
