"""Runtime wiring for #3648 public-launch guard across API and worker processes.

Gated behind ``CJ_PUBLIC_LAUNCH_GUARD_ENABLED`` (default ``off``; invalid values fail closed
as ``on``). When ``off``, middleware passes straight through with zero I/O or behavioral change.

Cross-process state sharing (zero new DB migration, zero new Docker volume):
  - ``worker`` holds ``/srv/g2c-beta/control/budget:/control/budget`` (read-write) and records
    every settled ``kind='model'`` receipt into ``/control/budget/public-launch-daily-llm-cost.json``
    using ``fcntl.flock`` + ``os.fsync`` + atomic ``os.replace``.
  - ``api`` already mounts ``/srv/g2c-beta/control:/control:ro`` (read-only) and reads that file
    without creating any lock file. Missing file before the first call reads as 0 spent; any
    corrupt, oversized, symlinked, or unreadable existing file fails closed (``tripped=True``).
  - ``api`` runs multiple processes (``CJ_API_PROCESSES=4``) sharing ``/plugin-state`` (rw).
    ``FileDailyQuotaStore`` and ``FileSlidingWindowStore`` persist RPM burst windows, daily
    free-tier turn counters, and signup anti-abuse windows in atomic ``fcntl.flock``-serialized
    JSON files under ``shared_state_dir`` so all 4 processes enforce exact combined limits.
  - ``adoption.json`` and ``adoption.lock`` are never touched.
"""
from __future__ import annotations

import bisect
from collections import OrderedDict
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
import fcntl
import json
import logging
import math
import os
from pathlib import Path
import re
import stat
import threading
import time
from typing import Any
from uuid import uuid4

from starlette.concurrency import run_in_threadpool

from cj_strict_json import compact, reject_duplicates

from .public_launch_guard import (
    ALL_RUNTIME_SWITCHES,
    CostAlertEvent,
    CostLedgerStore,
    CostLedgerUpdate,
    DAY_SECONDS,
    DEFAULT_MAX_BUCKETS,
    DEFAULT_MAX_COST_DAYS,
    DEFAULT_MAX_EVENTS_PER_BUCKET,
    DailyCostState,
    DailyQuotaStore,
    FORCE_OPEN_RETRY_AFTER_SECONDS,
    FreeTierQuotaGuard,
    GlobalDailyCostBreaker,
    GuardDecision,
    InMemoryCostLedgerStore,
    MINUTE_SECONDS,
    RegistrationAbuseGuard,
    SUSPENSION_EXEMPT_PATH_PREFIXES,
    SlidingWindowCheckResult,
    SlidingWindowStore,
    _day_key,
    _is_exempt_path,
    _resolve_timezone,
    _utc_now,
    normalize_email,
    normalize_ip,
    public_launch_guard_enabled,
)

DEFAULT_COST_LEDGER_PATH = Path('/control/budget/public-launch-daily-llm-cost.json')
DEFAULT_SHARED_STATE_DIR = Path('/plugin-state/public-launch-guard')
FALLBACK_SHARED_STATE_DIR = Path(f'/tmp/g2c-public-launch-guard-{os.getuid()}')
COST_LEDGER_VERSION = 'public-launch-cost-ledger.1'
DAILY_QUOTA_STORE_VERSION = 'public-launch-daily-quota.1'
SLIDING_WINDOW_STORE_VERSION = 'public-launch-sliding-window.1'
MAX_COST_LEDGER_BYTES = 262_144
MAX_QUOTA_STORE_BYTES = 2 * 1024 * 1024
MAX_WINDOW_STORE_BYTES = 4 * 1024 * 1024
DEFAULT_DAY_TIMEZONE = 'UTC'
# Conservative FX floor (7.0 CNY = 1.0 USD) so CNY-priced model receipts never under-count USD spend.
# AuthorizationBudget stores CNY fixed-point in 10^-7 CNY; 1 micro-USD = 10^-6 USD = 7 * 10^-6 CNY = 70 units.
CONSERVATIVE_CNY_PER_USD = Decimal('7.0')
CNY_FIXED_PER_MICRO_USD = 70
# Conservative per-call model hold: matches AuthorizationBudget's 1 CNY model unit hold
# (ceil(10_000_000 / 70) = 142_858 micro-USD, >3x worst-case 32KB qwen4-max call).
DEFAULT_MODEL_HOLD_MICRO_USD = 142_858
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
    ('POST', '/v2/turns'),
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
    ('POST', '/v1/call-lio/session/start'),
    ('POST', '/v1/voice/call-lio/ticket'),
))

_DAY_KEY_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', re.ASCII)
_STATE_KEYS = frozenset(('spent_micro_usd', 'warn_emitted', 'tripped', 'request_count'))
_STATE_KEYS_WITH_HELD = frozenset((*_STATE_KEYS, 'held_micro_usd'))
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
    if type(entry) is not dict or set(entry) not in (_STATE_KEYS, _STATE_KEYS_WITH_HELD):
        raise ValueError('invalid ledger day entry')
    spent = entry['spent_micro_usd']
    requests = entry['request_count']
    warn_emitted = entry['warn_emitted']
    tripped = entry['tripped']
    held = entry.get('held_micro_usd', 0)
    if (
        type(spent) is not int or spent < 0
        or type(requests) is not int or requests < 0
        or type(held) is not int or held < 0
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
        held_micro_usd=held,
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
                'held_micro_usd': days[key].held_micro_usd,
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
                    held_micro_usd=state.held_micro_usd,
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

    def sync_day_state(
        self,
        day_key: str,
        *,
        spent_micro_usd: int,
        held_micro_usd: int,
        request_count: int,
        budget_micro_usd: int,
        warn_ratio: Decimal,
        allow_trip: bool = True,
    ) -> CostLedgerUpdate:
        if _DAY_KEY_RE.fullmatch(day_key) is None:
            raise ValueError('invalid day_key')
        if type(spent_micro_usd) is not int or spent_micro_usd < 0:
            raise ValueError('spent_micro_usd must be a non-negative int')
        if type(held_micro_usd) is not int or held_micro_usd < 0:
            raise ValueError('held_micro_usd must be a non-negative int')
        if type(request_count) is not int or request_count < 0:
            raise ValueError('request_count must be a non-negative int')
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
                    # Preserve corrupt evidence on disk; caller must latch fail-closed.
                    _audit.warning('PUBLIC_COST_LEDGER_CORRUPT mode=fail_closed_preserve')
                    raise RuntimeError('public_cost_ledger_corrupt')
                state = days.get(day_key, DailyCostState(day_key=day_key))
                # Authoritative SQLite totals (serialized under mutation lock; never re-add delta).
                new_spent = max(spent_micro_usd, state.spent_micro_usd)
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
                days[day_key] = updated
                self._write_days_atomic(days)
                return CostLedgerUpdate(
                    state=updated,
                    warn_triggered=warn_triggered,
                    trip_triggered=trip_triggered,
                )
            finally:
                os.close(lock_fd)


def _open_private_dir_fd(directory: Path) -> int:
    """Create (0o700) or verify a non-symlink, current-UID-owned, mode-0700 state directory and return its dir_fd."""
    open_flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        dir_fd = os.open(directory, open_flags)
    except FileNotFoundError:
        directory.parent.mkdir(parents=True, exist_ok=True)
        created = False
        try:
            os.mkdir(directory, 0o700)
            created = True
        except FileExistsError:
            pass
        if created:
            os.chmod(directory, 0o700)
        dir_fd = os.open(directory, open_flags)
    try:
        info = os.fstat(dir_fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or (stat.S_IMODE(info.st_mode) & 0o077):
            raise OSError('public_guard_state_dir_not_private')
    except BaseException:
        os.close(dir_fd)
        raise
    return dir_fd


def _open_private_lock_fd(lock_path: Path) -> int:
    """Open a regular, current-UID lock file inside a verified private (0o700, non-symlink) directory."""
    dir_fd = _open_private_dir_fd(lock_path.parent)
    try:
        nofollow = getattr(os, 'O_NOFOLLOW', 0)
        # R2-P1-1: avoid macOS/APFS concurrent openat(O_CREAT|O_NOFOLLOW) ENOENT race by
        # creating exclusively first and falling back to non-creating O_RDWR|O_NOFOLLOW.
        try:
            fd = os.open(lock_path.name, os.O_CREAT | os.O_EXCL | os.O_RDWR | nofollow, 0o600, dir_fd=dir_fd)
        except FileExistsError:
            fd = os.open(lock_path.name, os.O_RDWR | nofollow, dir_fd=dir_fd)
    finally:
        os.close(dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or (stat.S_IMODE(info.st_mode) & 0o077):
            raise OSError('public_guard_lock_not_private')
    except BaseException:
        os.close(fd)
        raise
    return fd


def _write_json_atomic(path: Path, payload: Mapping[str, Any], *, max_bytes: int) -> None:
    encoded = compact(payload)
    if len(encoded) > max_bytes:
        raise ValueError('encoded guard state exceeds size bound')
    dir_fd = _open_private_dir_fd(path.parent)
    tmp_name = f'.{path.name}.{os.getpid()}.{threading.get_ident()}.tmp'
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        try:
            fd = os.open(tmp_name, flags, 0o600, dir_fd=dir_fd)
        except FileExistsError:
            try:
                os.unlink(tmp_name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
            fd = os.open(tmp_name, flags, 0o600, dir_fd=dir_fd)
        try:
            with os.fdopen(fd, 'wb') as output:
                output.write(encoded)
                output.flush()
                os.fsync(output.fileno())
            os.replace(tmp_name, path.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            try:
                os.unlink(tmp_name, dir_fd=dir_fd)
            except OSError:
                pass
            raise
        try:
            os.fsync(dir_fd)
        except OSError:
            pass
    finally:
        os.close(dir_fd)


def _read_regular_bytes(path: Path, *, max_bytes: int) -> tuple[bytes | None, bool]:
    """Return ``(raw_or_None_if_missing, corrupt)``. Verifies private parent dir; never follows symlinks or blocks on FIFOs."""
    dir_flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        dir_fd = os.open(path.parent, dir_flags)
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True
    try:
        dir_info = os.fstat(dir_fd)
        if not stat.S_ISDIR(dir_info.st_mode) or dir_info.st_uid != os.getuid() or (stat.S_IMODE(dir_info.st_mode) & 0o077):
            return None, True
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        try:
            fd = os.open(path.name, flags, dir_fd=dir_fd)
        except FileNotFoundError:
            return None, False
        except OSError:
            return None, True
    finally:
        os.close(dir_fd)
    try:
        with os.fdopen(fd, 'rb') as source:
            metadata = os.fstat(source.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_size > max_bytes:
                return None, True
            raw = source.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return None, True
            return raw, False
    except OSError:
        return None, True


class FileDailyQuotaStore:
    """Atomic cross-process per-day counter store serialized via ``fcntl.flock`` + ``os.replace``.

    Fail-closed on corrupt/oversized/symlinked files without overwriting evidence.
    """

    def __init__(self, path: str | Path, *, max_buckets: int = DEFAULT_MAX_BUCKETS) -> None:
        if type(max_buckets) is not int or max_buckets < 1:
            raise ValueError('max_buckets must be a positive int')
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + '.lock')
        self._max_buckets = max_buckets
        self._thread_lock = threading.Lock()

    def _open_lock_fd(self) -> int:
        return _open_private_lock_fd(self._lock_path)

    def _read_days(self) -> tuple[dict[str, OrderedDict[str, int]] | None, bool]:
        raw, corrupt = _read_regular_bytes(self.path, max_bytes=MAX_QUOTA_STORE_BYTES)
        if corrupt:
            return None, True
        if raw is None:
            return {}, False
        try:
            parsed = json.loads(
                raw.decode('utf-8'),
                object_pairs_hook=reject_duplicates(ValueError, 'duplicate quota key'),
            )
            if (
                type(parsed) is not dict
                or set(parsed) != {'version', 'days'}
                or parsed['version'] != DAILY_QUOTA_STORE_VERSION
                or type(parsed['days']) is not dict
                or len(parsed['days']) > 4
            ):
                return None, True
            out: dict[str, OrderedDict[str, int]] = {}
            for day_key, buckets in parsed['days'].items():
                if type(day_key) is not str or _DAY_KEY_RE.fullmatch(day_key) is None or type(buckets) is not dict:
                    return None, True
                day_map: OrderedDict[str, int] = OrderedDict()
                for subj, count in buckets.items():
                    if type(subj) is not str or not subj or type(count) is not int or count < 0:
                        return None, True
                    day_map[subj] = count
                out[day_key] = day_map
            return out, False
        except (ValueError, UnicodeError, RecursionError):
            return None, True

    def _write_days(self, days: Mapping[str, OrderedDict[str, int]]) -> None:
        kept_keys = sorted(days.keys())[-2:]
        payload = {
            'version': DAILY_QUOTA_STORE_VERSION,
            'days': {key: dict(days[key]) for key in kept_keys},
        }
        _write_json_atomic(self.path, payload, max_bytes=MAX_QUOTA_STORE_BYTES)

    def get_count(self, day_key: str, subject_hash: str) -> int:
        days, corrupt = self._read_days()
        if corrupt or days is None:
            _audit.warning('PUBLIC_QUOTA_STORE_CORRUPT mode=fail_closed')
            return 10**9
        day = days.get(day_key)
        return 0 if day is None else day.get(subject_hash, 0)

    def increment(self, day_key: str, subject_hash: str) -> int:
        if _DAY_KEY_RE.fullmatch(day_key) is None:
            raise ValueError('invalid day_key')
        with self._thread_lock:
            lock_fd = self._open_lock_fd()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                days, corrupt = self._read_days()
                if corrupt or days is None:
                    _audit.warning('PUBLIC_QUOTA_STORE_CORRUPT mode=fail_closed_preserve')
                    raise RuntimeError('public_quota_store_corrupt')
                day = days.get(day_key)
                if day is None:
                    day = OrderedDict()
                    days[day_key] = day
                if subject_hash in day:
                    day.move_to_end(subject_hash)
                    day[subject_hash] += 1
                else:
                    while len(day) >= self._max_buckets:
                        day.popitem(last=False)
                    day[subject_hash] = 1
                new_count = day[subject_hash]
                self._write_days(days)
                return new_count
            finally:
                os.close(lock_fd)

    def check_and_increment(self, day_key: str, subject_hash: str, limit: int) -> tuple[bool, int]:
        if _DAY_KEY_RE.fullmatch(day_key) is None:
            raise ValueError('invalid day_key')
        if type(limit) is not int or limit < 0:
            raise ValueError('limit must be a non-negative int')
        with self._thread_lock:
            try:
                lock_fd = self._open_lock_fd()
            except OSError as exc:
                _audit.warning('PUBLIC_QUOTA_STORE_IO_ERROR mode=fail_closed error=%s', type(exc).__name__)
                return False, limit
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                days, corrupt = self._read_days()
                if corrupt or days is None:
                    _audit.warning('PUBLIC_QUOTA_STORE_CORRUPT mode=fail_closed_preserve')
                    return False, limit
                day = days.get(day_key)
                if day is not None and subject_hash in day:
                    day.move_to_end(subject_hash)
                    current = day[subject_hash]
                    if current >= limit:
                        return False, current
                    day[subject_hash] = current + 1
                    self._write_days(days)
                    return True, current + 1
                if limit == 0:
                    return False, 0
                if day is None:
                    day = OrderedDict()
                    days[day_key] = day
                while len(day) >= self._max_buckets:
                    day.popitem(last=False)
                day[subject_hash] = 1
                self._write_days(days)
                return True, 1
            except (OSError, ValueError) as exc:
                _audit.warning('PUBLIC_QUOTA_STORE_IO_ERROR mode=fail_closed error=%s', type(exc).__name__)
                return False, limit
            finally:
                os.close(lock_fd)

    def prune_other_days(self, current_day_key: str) -> int:
        if _DAY_KEY_RE.fullmatch(current_day_key) is None:
            return 0
        with self._thread_lock:
            if not self.path.exists():
                return 0
            try:
                lock_fd = self._open_lock_fd()
            except OSError:
                return 0
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                days, corrupt = self._read_days()
                if corrupt or days is None:
                    return 0
                removed = 0
                for key in list(days.keys()):
                    if key != current_day_key:
                        removed += len(days.pop(key))
                if removed:
                    self._write_days(days)
                return removed
            except (OSError, ValueError):
                return 0
            finally:
                os.close(lock_fd)

    def bucket_count(self) -> int:
        days, corrupt = self._read_days()
        if corrupt or days is None:
            return 0
        return sum(len(day) for day in days.values())


class FileSlidingWindowStore:
    """Atomic cross-process sliding-window store serialized via ``fcntl.flock`` + ``os.replace``.

    Fail-closed on corrupt/oversized/symlinked files without overwriting evidence.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        max_buckets: int = DEFAULT_MAX_BUCKETS,
        default_ttl: float = DAY_SECONDS,
        max_events_per_bucket: int = DEFAULT_MAX_EVENTS_PER_BUCKET,
    ) -> None:
        if type(max_buckets) is not int or max_buckets < 1:
            raise ValueError('max_buckets must be a positive int')
        if default_ttl <= 0 or not math.isfinite(default_ttl):
            raise ValueError('default_ttl must be a positive finite number')
        if type(max_events_per_bucket) is not int or max_events_per_bucket < 1:
            raise ValueError('max_events_per_bucket must be a positive int')
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + '.lock')
        self._max_buckets = max_buckets
        self._max_ttl = float(default_ttl)
        self._max_events_per_bucket = max_events_per_bucket
        self._thread_lock = threading.Lock()

    def _open_lock_fd(self) -> int:
        return _open_private_lock_fd(self._lock_path)

    def _read_buckets(self) -> tuple[OrderedDict[str, list[float]] | None, bool]:
        raw, corrupt = _read_regular_bytes(self.path, max_bytes=MAX_WINDOW_STORE_BYTES)
        if corrupt:
            return None, True
        if raw is None:
            return OrderedDict(), False
        try:
            parsed = json.loads(
                raw.decode('utf-8'),
                object_pairs_hook=reject_duplicates(ValueError, 'duplicate window key'),
            )
            if (
                type(parsed) is not dict
                or set(parsed) != {'version', 'buckets'}
                or parsed['version'] != SLIDING_WINDOW_STORE_VERSION
                or type(parsed['buckets']) is not dict
            ):
                return None, True
            out: OrderedDict[str, list[float]] = OrderedDict()
            for key, items in parsed['buckets'].items():
                if type(key) is not str or not key or type(items) is not list:
                    return None, True
                stamps: list[float] = []
                for ts in items:
                    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not math.isfinite(ts):
                        return None, True
                    stamps.append(float(ts))
                if stamps:
                    out[key] = stamps[-self._max_events_per_bucket:]
            return out, False
        except (ValueError, UnicodeError, RecursionError):
            return None, True

    def _write_buckets(self, buckets: OrderedDict[str, list[float]]) -> None:
        payload = {
            'version': SLIDING_WINDOW_STORE_VERSION,
            'buckets': {k: v for k, v in buckets.items() if v},
        }
        _write_json_atomic(self.path, payload, max_bytes=MAX_WINDOW_STORE_BYTES)

    @staticmethod
    def _trim(stamps: list[float], cutoff: float) -> list[float]:
        idx = bisect.bisect_right(stamps, cutoff)
        return stamps[idx:] if idx else stamps

    def _prune_map(self, buckets: OrderedDict[str, list[float]], now: float) -> int:
        cutoff = now - self._max_ttl
        removed = 0
        for key in list(buckets.keys()):
            trimmed = self._trim(buckets[key], cutoff)
            if trimmed:
                buckets[key] = trimmed
            else:
                del buckets[key]
                removed += 1
        return removed

    def count_since(self, bucket_key: str, cutoff: float) -> int:
        buckets, corrupt = self._read_buckets()
        if corrupt or buckets is None:
            _audit.warning('PUBLIC_WINDOW_STORE_CORRUPT mode=fail_closed')
            return 10**9
        stamps = buckets.get(bucket_key)
        if not stamps:
            return 0
        idx = bisect.bisect_right(stamps, cutoff)
        return len(stamps) - idx

    def oldest_since(self, bucket_key: str, cutoff: float) -> float | None:
        buckets, corrupt = self._read_buckets()
        if corrupt or buckets is None:
            return None
        stamps = buckets.get(bucket_key)
        if not stamps:
            return None
        idx = bisect.bisect_right(stamps, cutoff)
        return stamps[idx] if idx < len(stamps) else None

    def latest(self, bucket_key: str) -> float | None:
        buckets, corrupt = self._read_buckets()
        if corrupt or buckets is None:
            return None
        stamps = buckets.get(bucket_key)
        return stamps[-1] if stamps else None

    def record(self, bucket_key: str, timestamp: float, *, max_window: float) -> None:
        with self._thread_lock:
            lock_fd = self._open_lock_fd()
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                buckets, corrupt = self._read_buckets()
                if corrupt or buckets is None:
                    _audit.warning('PUBLIC_WINDOW_STORE_CORRUPT mode=fail_closed_preserve')
                    raise RuntimeError('public_window_store_corrupt')
                if max_window > self._max_ttl and math.isfinite(max_window):
                    self._max_ttl = float(max_window)
                self._prune_map(buckets, timestamp)
                stamps = buckets.get(bucket_key, [])
                bisect.insort(stamps, float(timestamp))
                if len(stamps) > self._max_events_per_bucket:
                    stamps = stamps[-self._max_events_per_bucket:]
                if bucket_key in buckets:
                    buckets.move_to_end(bucket_key)
                else:
                    while len(buckets) >= self._max_buckets:
                        buckets.popitem(last=False)
                buckets[bucket_key] = stamps
                self._write_buckets(buckets)
            finally:
                os.close(lock_fd)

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
            if type(limit) is not int or limit < 0:
                raise ValueError('window limit must be a non-negative int')
            if window_seconds > effective_max_window:
                effective_max_window = float(window_seconds)
        if cooldown_seconds > effective_max_window:
            effective_max_window = float(cooldown_seconds)

        with self._thread_lock:
            try:
                lock_fd = self._open_lock_fd()
            except OSError as exc:
                _audit.warning('PUBLIC_WINDOW_STORE_IO_ERROR mode=fail_closed error=%s', type(exc).__name__)
                return SlidingWindowCheckResult(
                    allowed=False,
                    cooldown_violated=bool(cooldown_seconds > 0),
                    violated_window_seconds=(windows[0][0] if windows else None),
                    retry_after_seconds=60,
                )
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                buckets, corrupt = self._read_buckets()
                if corrupt or buckets is None:
                    _audit.warning('PUBLIC_WINDOW_STORE_CORRUPT mode=fail_closed_preserve')
                    return SlidingWindowCheckResult(
                        allowed=False,
                        cooldown_violated=bool(cooldown_seconds > 0),
                        violated_window_seconds=(windows[0][0] if windows else None),
                        retry_after_seconds=60,
                    )
                if effective_max_window > self._max_ttl and math.isfinite(effective_max_window):
                    self._max_ttl = effective_max_window
                self._prune_map(buckets, timestamp)
                stamps = buckets.get(bucket_key)
                if stamps and cooldown_seconds > 0:
                    elapsed = max(0.0, timestamp - stamps[-1])
                    if elapsed < cooldown_seconds:
                        retry_after = max(1, int(math.ceil(cooldown_seconds - elapsed)))
                        return SlidingWindowCheckResult(
                            allowed=False,
                            cooldown_violated=True,
                            retry_after_seconds=retry_after,
                        )
                counts: list[int] = []
                for window_seconds, limit in windows:
                    if limit == 0:
                        return SlidingWindowCheckResult(
                            allowed=False,
                            violated_window_seconds=window_seconds,
                            retry_after_seconds=max(1, int(math.ceil(window_seconds))),
                        )
                    cutoff = timestamp - window_seconds
                    if stamps:
                        idx = bisect.bisect_right(stamps, cutoff)
                        count = len(stamps) - idx
                        oldest = stamps[idx] if idx < len(stamps) else None
                    else:
                        count = 0
                        oldest = None
                    if count >= limit:
                        elapsed = 0.0 if oldest is None else max(0.0, timestamp - oldest)
                        retry_after = max(1, int(math.ceil(window_seconds - elapsed)))
                        return SlidingWindowCheckResult(
                            allowed=False,
                            violated_window_seconds=window_seconds,
                            retry_after_seconds=retry_after,
                        )
                    counts.append(count)
                updated = list(stamps) if stamps else []
                bisect.insort(updated, float(timestamp))
                if len(updated) > self._max_events_per_bucket:
                    updated = updated[-self._max_events_per_bucket:]
                if bucket_key in buckets:
                    buckets.move_to_end(bucket_key)
                else:
                    while len(buckets) >= self._max_buckets:
                        buckets.popitem(last=False)
                buckets[bucket_key] = updated
                self._write_buckets(buckets)
                return SlidingWindowCheckResult(allowed=True, counts=tuple(c + 1 for c in counts))
            except (OSError, ValueError) as exc:
                _audit.warning('PUBLIC_WINDOW_STORE_IO_ERROR mode=fail_closed error=%s', type(exc).__name__)
                return SlidingWindowCheckResult(
                    allowed=False,
                    cooldown_violated=bool(cooldown_seconds > 0),
                    violated_window_seconds=(windows[0][0] if windows else None),
                    retry_after_seconds=60,
                )
            finally:
                os.close(lock_fd)

    def prune_expired(self, now: float) -> int:
        with self._thread_lock:
            if not self.path.exists():
                return 0
            try:
                lock_fd = self._open_lock_fd()
            except OSError:
                return 0
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                buckets, corrupt = self._read_buckets()
                if corrupt or buckets is None:
                    return 0
                removed = self._prune_map(buckets, now)
                if removed:
                    self._write_buckets(buckets)
                return removed
            except (OSError, ValueError):
                return 0
            finally:
                os.close(lock_fd)

    def bucket_count(self) -> int:
        buckets, corrupt = self._read_buckets()
        if corrupt or buckets is None:
            return 0
        return len(buckets)


def _resolve_shared_state_dir(
    env: Mapping[str, str],
    *,
    live_process: bool,
    cost_ledger_path: str | Path | None,
) -> Path | None:
    explicit = env.get('CJ_PUBLIC_LAUNCH_STATE_DIR')
    if type(explicit) is str and explicit.strip():
        return Path(explicit.strip())
    if not live_process:
        return None
    raw_procs = env.get('CJ_API_PROCESSES', '1')
    try:
        processes = int(str(raw_procs).strip())
    except ValueError:
        processes = 1
    wants_shared = (
        env.get('CJ_DEPLOY_TARGET') == 'hk-beta'
        or processes > 1
        or (cost_ledger_path is not None and Path(cost_ledger_path) == DEFAULT_COST_LEDGER_PATH)
    )
    if not wants_shared:
        return None
    parent = DEFAULT_SHARED_STATE_DIR.parent
    if parent.is_dir() and os.access(parent, os.W_OK | os.X_OK):
        return DEFAULT_SHARED_STATE_DIR
    return FALLBACK_SHARED_STATE_DIR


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
        shared_state_dir: str | Path | None = None,
        daily_store: DailyQuotaStore | None = None,
        rpm_store: SlidingWindowStore | None = None,
        ip_store: SlidingWindowStore | None = None,
        email_store: SlidingWindowStore | None = None,
        day_timezone: str = DEFAULT_DAY_TIMEZONE,
        clock: Callable[[], float] | None = None,
        wall_clock: Callable[[], datetime] | None = None,
        on_alert: Callable[[CostAlertEvent], None] | None = None,
        hash_salt: str = '',
        model_hold_micro_usd: int = DEFAULT_MODEL_HOLD_MICRO_USD,
    ) -> None:
        if type(model_hold_micro_usd) is not int or model_hold_micro_usd < 1:
            raise ValueError('model_hold_micro_usd must be a positive int')
        self._env = env
        self._day_timezone = day_timezone
        self._tz = _resolve_timezone(day_timezone)
        self._wall_clock = wall_clock
        self._on_alert = on_alert
        self._hash_salt = hash_salt
        self._model_hold_micro_usd = model_hold_micro_usd
        self._ledger_fault_latched = False
        source = os.environ if env is None else env
        resolved_state_dir: Path | None = (
            Path(shared_state_dir)
            if shared_state_dir is not None
            else _resolve_shared_state_dir(source, live_process=(env is None), cost_ledger_path=cost_ledger_path)
        )
        self.shared_state_dir = resolved_state_dir
        if resolved_state_dir is not None:
            self._daily_store: DailyQuotaStore | None = (
                daily_store if daily_store is not None else FileDailyQuotaStore(resolved_state_dir / 'free-daily-quota.json')
            )
            self._rpm_store: SlidingWindowStore | None = (
                rpm_store
                if rpm_store is not None
                else FileSlidingWindowStore(resolved_state_dir / 'free-rpm.json', default_ttl=MINUTE_SECONDS)
            )
            self._ip_store: SlidingWindowStore | None = (
                ip_store
                if ip_store is not None
                else FileSlidingWindowStore(resolved_state_dir / 'signup-ip.json', default_ttl=DAY_SECONDS)
            )
            self._email_store: SlidingWindowStore | None = (
                email_store
                if email_store is not None
                else FileSlidingWindowStore(resolved_state_dir / 'signup-email.json', default_ttl=DAY_SECONDS)
            )
        else:
            self._daily_store = daily_store
            self._rpm_store = rpm_store
            self._ip_store = ip_store
            self._email_store = email_store
        # Shared cross-process sliding windows need a cross-process epoch clock (time.time) unless injected.
        if clock is not None:
            self._clock = clock
        elif any(s is not None for s in (self._rpm_store, self._ip_store, self._email_store)):
            self._clock = time.time
        else:
            self._clock = time.monotonic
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
                    'daily_store': self._daily_store,
                    'rpm_store': self._rpm_store,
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
                    source,
                    ip_store=self._ip_store,
                    email_store=self._email_store,
                    clock=self._clock,
                    hash_salt=self._hash_salt,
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

    def _now_dt(self) -> datetime:
        return _utc_now() if self._wall_clock is None else self._wall_clock()

    def _current_day_key(self) -> str:
        return _day_key(self._now_dt(), self._tz)

    def latch_ledger_fault(self, exc: BaseException | str | None = None) -> None:
        """Fail-closed process latch tripped whenever daily budget storage/lock/export fails."""
        with self._lock:
            self._ledger_fault_latched = True
        err_name = type(exc).__name__ if isinstance(exc, BaseException) else str(exc or 'fault')
        _audit.warning('PUBLIC_COST_LEDGER_FAIL_CLOSED_LATCHED error=%s', err_name)

    def is_ledger_fault_latched(self) -> bool:
        with self._lock:
            return self._ledger_fault_latched

    def _fault_decision(self) -> GuardDecision:
        return GuardDecision(
            allowed=False,
            status_code=503,
            code='service_budget_paused',
            retry_after_seconds=FORCE_OPEN_RETRY_AFTER_SECONDS,
            metadata={
                'reason': 'ledger_fault_fail_closed',
                'day_timezone': self._day_timezone,
            },
        )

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
        if self.is_ledger_fault_latched():
            return self._fault_decision()
        budget = cost_breaker.check()
        if not budget.allowed:
            return budget
        # 3. Enforce per-user RPM burst and daily free-tier turns limit.
        return quota_guard.check_and_record(subject, action='chat_turn', path=path, consume_quota=True)

    def check_llm_budget(self, *, estimated_micro_usd: int = 0) -> GuardDecision:
        if not self.enabled():
            return GuardDecision(allowed=True, status_code=200, code='guard_disabled')
        if self.is_ledger_fault_latched():
            return self._fault_decision()
        _, _, cost_breaker = self._guards()
        return cost_breaker.check(estimated_micro_usd=estimated_micro_usd)

    def _emit_sync_alerts(self, cost_breaker: GlobalDailyCostBreaker, update: CostLedgerUpdate) -> None:
        budget = cost_breaker.config.daily_budget_micro_usd
        warn_ratio_str = format(cost_breaker.config.warn_ratio, 'f')
        updated = update.state
        events: list[CostAlertEvent] = []
        if update.warn_triggered:
            events.append(CostAlertEvent(
                event_type='budget_warning',
                day_key=updated.day_key,
                day_timezone=cost_breaker.config.day_timezone,
                spent_micro_usd=updated.spent_micro_usd,
                daily_budget_micro_usd=budget,
                warn_ratio=warn_ratio_str,
                reason='warn_threshold_reached',
                request_count=updated.request_count,
            ))
        if update.trip_triggered:
            events.append(CostAlertEvent(
                event_type='budget_tripped',
                day_key=updated.day_key,
                day_timezone=cost_breaker.config.day_timezone,
                spent_micro_usd=updated.spent_micro_usd,
                daily_budget_micro_usd=budget,
                warn_ratio=warn_ratio_str,
                reason='budget_exhausted',
                request_count=updated.request_count,
            ))
        if events:
            with cost_breaker._lock:
                for event in events:
                    cost_breaker._recent_alerts.append(event)
            cost_breaker._emit_alerts(events)

    def _tx_reserve_model_budget(self, db: Any, attempt: str, estimated_micro_usd: int | None = None) -> tuple[str, int, int, int] | None:
        """Atomically reserve a conservative HELD daily USD amount inside `AuthorizationBudget.mutation()`."""
        from cj_usage.authorization_budget import daily_budget_totals, ensure_daily_budget_table
        from cj_usage.metered_exit import BudgetUnknown

        if not self.enabled():
            return None
        if self.is_ledger_fault_latched():
            raise BudgetUnknown('service_budget_paused')
        _, _, cost_breaker = self._guards()
        cfg = cost_breaker.config
        if cfg.config_invalid or cost_breaker._force_open or cfg.daily_budget_micro_usd == 0:
            raise BudgetUnknown('service_budget_paused')

        now_dt = self._now_dt()
        auth_day_key = _day_key(now_dt, self._tz)
        # Fail closed if the exported cost file on disk is corrupt or already tripped.
        try:
            store_state = self.cost_store.get_state(auth_day_key)
        except Exception as exc:
            self.latch_ledger_fault(exc)
            raise BudgetUnknown('service_budget_paused') from None
        if store_state.tripped:
            raise BudgetUnknown('service_budget_paused')

        ensure_daily_budget_table(db)
        sql_spent, sql_held, sql_count, _, _, _ = daily_budget_totals(db, auth_day_key)
        effective_spent = max(sql_spent, store_state.spent_micro_usd)
        hold_micro = self._model_hold_micro_usd if estimated_micro_usd is None else max(
            self._model_hold_micro_usd, estimated_micro_usd,
        )
        if effective_spent + sql_held >= cfg.daily_budget_micro_usd:
            raise BudgetUnknown('service_budget_paused')
        if effective_spent + sql_held + hold_micro > cfg.daily_budget_micro_usd:
            raise BudgetUnknown('service_budget_paused')

        db.execute(
            "INSERT INTO daily_budget_entry("
            "auth_day_key, attempt_id, state, held_micro_usd, settled_micro_usd, created_at, settled_at"
            ") VALUES (?, ?, 'HELD', ?, NULL, ?, NULL)",
            (auth_day_key, attempt, hold_micro, now_dt.isoformat()),
        )
        return (auth_day_key, sql_spent, sql_held + hold_micro, sql_count + 1)

    def _tx_settle_model_budget(self, db: Any, attempt: str, raw_receipt: str) -> tuple[str, int, int, int] | None:
        """Atomically settle a model receipt against its original `(auth_day_key, attempt_id)` inside SQLite."""
        from cj_usage.authorization_budget import daily_budget_totals, ensure_daily_budget_table

        now_dt = self._now_dt()
        if not self.enabled():
            # P2-1: even after hot-toggling guard=off, settle any pre-existing HELD row for this attempt
            # so it never remains stuck as a zombie hold if the guard is re-enabled later the same day.
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_budget_entry'"
            ).fetchone() is None:
                return None
            existing = db.execute(
                "SELECT auth_day_key, state FROM daily_budget_entry WHERE attempt_id=?",
                (attempt,),
            ).fetchone()
            if existing is None or existing[1] != 'HELD':
                return None
            auth_day_key = existing[0]
            actual_micro_usd = model_receipt_micro_usd(raw_receipt)
            db.execute(
                "UPDATE daily_budget_entry SET state='SETTLED', settled_micro_usd=?, settled_at=? "
                "WHERE auth_day_key=? AND attempt_id=? AND state='HELD'",
                (actual_micro_usd, now_dt.isoformat(), auth_day_key, attempt),
            )
            sql_spent, sql_held, sql_count, _, _, _ = daily_budget_totals(db, auth_day_key)
            return (auth_day_key, sql_spent, sql_held, sql_count)

        actual_micro_usd = model_receipt_micro_usd(raw_receipt)
        ensure_daily_budget_table(db)
        existing = db.execute(
            "SELECT auth_day_key, state, held_micro_usd, settled_micro_usd "
            "FROM daily_budget_entry WHERE attempt_id=?",
            (attempt,),
        ).fetchone()
        if existing is not None:
            auth_day_key, state, _, _ = existing
            if state == 'SETTLED':
                # Strictly idempotent: repeat settlement never double-counts.
                return None
            db.execute(
                "UPDATE daily_budget_entry SET state='SETTLED', settled_micro_usd=?, settled_at=? "
                "WHERE auth_day_key=? AND attempt_id=? AND state IN ('HELD','RELEASED')",
                (actual_micro_usd, now_dt.isoformat(), auth_day_key, attempt),
            )
        else:
            auth_day_key = _day_key(now_dt, self._tz)
            db.execute(
                "INSERT INTO daily_budget_entry("
                "auth_day_key, attempt_id, state, held_micro_usd, settled_micro_usd, created_at, settled_at"
                ") VALUES (?, ?, 'SETTLED', 0, ?, ?, ?)",
                (auth_day_key, attempt, actual_micro_usd, now_dt.isoformat(), now_dt.isoformat()),
            )
        sql_spent, sql_held, sql_count, _, _, _ = daily_budget_totals(db, auth_day_key)
        return (auth_day_key, sql_spent, sql_held, sql_count)

    def _after_budget_commit(self, snapshot_info: tuple[str, int, int, int], *, phase: str = 'settle') -> None:
        """Export authoritative SQLite day state to the read-only JSON snapshot while still holding the journal lock.

        On export failure:
        - Always preserves disk evidence and trips `_ledger_fault_latched` fail-closed.
        - During `phase='reserve'` (before upstream dispatch), also raises `BudgetUnknown('service_budget_paused')`
          to immediately block the current outbound call while retaining the SQLite HELD entry (RT-28 P1-2).
        - During `phase='settle'` / `'release'`, does not raise so an already-settled supplier receipt never
          turns into UNKNOWN.
        """
        from cj_usage.metered_exit import BudgetUnknown

        auth_day_key, sql_spent, sql_held, sql_count = snapshot_info
        try:
            _, _, cost_breaker = self._guards()
            allow_trip = self.enabled() and not cost_breaker.config.config_invalid and not cost_breaker._force_open
            sync_fn = getattr(self.cost_store, 'sync_day_state', None)
            if callable(sync_fn):
                update = sync_fn(
                    auth_day_key,
                    spent_micro_usd=sql_spent,
                    held_micro_usd=sql_held,
                    request_count=sql_count,
                    budget_micro_usd=cost_breaker.config.daily_budget_micro_usd,
                    warn_ratio=cost_breaker.config.warn_ratio,
                    allow_trip=allow_trip,
                )
            else:
                prev = self.cost_store.get_state(auth_day_key)
                delta = max(0, sql_spent - prev.spent_micro_usd)
                update = self.cost_store.add_cost(
                    auth_day_key,
                    delta,
                    budget_micro_usd=cost_breaker.config.daily_budget_micro_usd,
                    warn_ratio=cost_breaker.config.warn_ratio,
                    allow_trip=allow_trip,
                )
            if self.enabled():
                self._emit_sync_alerts(cost_breaker, update)
        except Exception as exc:
            _audit.warning('PUBLIC_COST_LEDGER_RECORD_ERROR phase=%s error=%s', phase, type(exc).__name__)
            self.latch_ledger_fault(exc)
            if phase == 'reserve':
                raise BudgetUnknown('service_budget_paused') from None

    def record_model_receipt(self, attempt: str, raw_receipt: str) -> DailyCostState | None:
        del attempt  # never logged to keep logs identifier-minimal
        if not self.enabled():
            return None
        try:
            micro_usd = model_receipt_micro_usd(raw_receipt)
            _, _, cost_breaker = self._guards()
            state = cost_breaker.record_cost_micro_usd(micro_usd)
            if state.tripped and state.spent_micro_usd == 0 and state.request_count == 0 and cost_breaker.config.daily_budget_micro_usd > 0:
                self.latch_ledger_fault('corrupt_ledger_state')
            return state
        except Exception as exc:
            # Never turn an already-settled supplier receipt into UNKNOWN, but latch fail-closed
            # so subsequent authorizations cannot proceed while accounting is failing.
            _audit.warning('PUBLIC_COST_LEDGER_RECORD_ERROR error=%s', type(exc).__name__)
            self.latch_ledger_fault(exc)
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

        set_model_cost_hooks(
            before_begin=before_begin,
            after_finish=after_finish,
            tx_reserve=self._tx_reserve_model_budget,
            tx_settle=self._tx_settle_model_budget,
            after_commit=self._after_budget_commit,
            on_fault=self.latch_ledger_fault,
        )

    @staticmethod
    def uninstall_worker_hooks() -> None:
        from cj_usage.authorization_budget import set_model_cost_hooks

        set_model_cost_hooks(
            before_begin=None,
            after_finish=None,
            tx_reserve=None,
            tx_settle=None,
            after_commit=None,
            on_fault=None,
        )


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

            decision = await run_in_threadpool(self.runtime.check_signup, client_ip, email, action=action)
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
                subject = await run_in_threadpool(self._verify_subject, token)
            except Exception:
                subject = None
            if type(subject) is str and subject:
                decision = await run_in_threadpool(
                    self.runtime.check_request,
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
