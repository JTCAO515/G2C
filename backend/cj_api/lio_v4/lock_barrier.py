"""Account-level transaction lock barrier & partial lock ordering for G2C v4 (Build 109 Phase 1-B).

Closes the PostgreSQL 16/17 empty-row ``SELECT ... FOR SHARE`` vulnerability (Adversarial #12):
- Never issues ``SELECT ... FROM cj_memory_scope ... FOR SHARE`` against a potentially absent row
  (which locks zero rows in MVCC and fails to serialize against a concurrent first-time insert).
- Always locks the guaranteed-present account-level ``cj_message_scope`` barrier row first
  (``FOR KEY SHARE`` for concurrent readers, ``FOR UPDATE`` for writers/initializers/revokers —
  in PostgreSQL ``FOR KEY SHARE`` conflicts with ``FOR UPDATE`` while allowing concurrent readers).
- Explicitly models an absent ``cj_memory_scope`` row as ``MemoryEpochState(epoch=None, initialized=False)``
  (NULL = UNKNOWN), never silently coercing ``None`` to ``0``, and strictly compares epochs with
  SQL ``IS NOT DISTINCT FROM`` semantics.
- Enforces the canonical cross-domain lock partial order (``message_scope -> memory_scope ->
  needs_fence -> trip_scope``) and rejects reverse-order nested locks, cross-account nested locks,
  and same-row lock upgrades (``SHARE -> EXCLUSIVE``) with ``LockOrderViolationError``.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import threading
import time
from typing import Any, Protocol, runtime_checkable

try:
    from psycopg import Error as PsycopgError
except ImportError:  # pragma: no cover - psycopg is always installed in backend env
    PsycopgError = Exception  # type: ignore[misc, assignment]


class LockDomain(str, Enum):
    """Canonical cross-domain lock hierarchy (strictly ascending rank)."""

    MESSAGE_SCOPE = 'message_scope'
    MEMORY_SCOPE = 'memory_scope'
    NEEDS_FENCE = 'needs_fence'
    TRIP_SCOPE = 'trip_scope'


LOCK_DOMAIN_RANK: dict[LockDomain, int] = {
    LockDomain.MESSAGE_SCOPE: 10,
    LockDomain.MEMORY_SCOPE: 20,
    LockDomain.NEEDS_FENCE: 30,
    LockDomain.TRIP_SCOPE: 40,
}


class LockMode(str, Enum):
    """Row-level and advisory lock modes used across barrier domains."""

    FOR_KEY_SHARE = 'FOR KEY SHARE'
    FOR_UPDATE = 'FOR UPDATE'
    ADVISORY_SHARED = 'ADVISORY_SHARED'
    ADVISORY_EXCLUSIVE = 'ADVISORY_EXCLUSIVE'

    @property
    def is_exclusive(self) -> bool:
        return self in (LockMode.FOR_UPDATE, LockMode.ADVISORY_EXCLUSIVE)


class LockOrderViolationError(RuntimeError):
    """Raised when a caller attempts to acquire locks out of canonical partial order or upgrade a lock."""

    def __init__(
        self,
        reason: str,
        *,
        held: tuple[HeldLockRecord, ...],
        requested_domain: LockDomain,
        requested_scope: str,
        requested_mode: LockMode,
    ) -> None:
        super().__init__(
            f'lock order violation ({reason}): requested={requested_domain.value}/{requested_mode.value} '
            f'while holding={[record.domain.value for record in held]}'
        )
        self.reason = reason
        self.held = held
        self.requested_domain = requested_domain
        self.requested_scope = requested_scope
        self.requested_mode = requested_mode


class BarrierUnavailableError(RuntimeError):
    """Raised when a required barrier row or database transaction precondition cannot be established."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class HeldLockRecord:
    """One active lock held in the current thread/task execution context."""

    domain: LockDomain
    scope: str
    mode: LockMode
    acquired_at_mono: float


@dataclass(frozen=True)
class MemoryEpochState:
    """Observed state of an account's ``cj_memory_scope`` row.

    ``epoch=None, initialized=False`` explicitly represents an absent row (NULL / UNKNOWN)
    and MUST NEVER be treated as ``epoch=0``.
    """

    epoch: int | None
    initialized: bool
    active: bool | None = None
    memory_updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if type(self.initialized) is not bool:
            raise ValueError('initialized must be a bool')
        if not self.initialized:
            if self.epoch is not None or self.active is not None or self.memory_updated_at is not None:
                raise ValueError('uninitialized MemoryEpochState must have epoch=None, active=None, memory_updated_at=None')
            return
        if type(self.epoch) is not int or self.epoch < 0:
            raise ValueError('initialized MemoryEpochState requires non-negative int epoch')
        if self.active is None:
            object.__setattr__(self, 'active', True)
        elif type(self.active) is not bool:
            raise ValueError('active must be a bool when initialized')

    @classmethod
    def uninitialized(cls) -> MemoryEpochState:
        """Explicit NULL/UNKNOWN state for an account without a ``cj_memory_scope`` row."""
        return cls(epoch=None, initialized=False, active=None, memory_updated_at=None)

    @classmethod
    def unknown(cls) -> MemoryEpochState:
        """Alias for ``uninitialized()`` (NULL semantics = UNKNOWN)."""
        return cls.uninitialized()

    def matches_epoch(self, expected_epoch: int | None) -> bool:
        """Compare observed epoch against ``expected_epoch`` using SQL ``IS NOT DISTINCT FROM``."""
        if not epochs_match(self.epoch, expected_epoch):
            return False
        if self.initialized and self.active is not True:
            return False
        return True

    def matches_state(self, other: MemoryEpochState) -> bool:
        if not isinstance(other, MemoryEpochState):
            return False
        return (
            self.initialized is other.initialized
            and self.active is other.active
            and epochs_match(self.epoch, other.epoch)
        )


def _validate_epoch_arg(value: int | None, name: str) -> None:
    if value is None:
        return
    if type(value) is not int or value < 0:
        raise ValueError(f'{name} must be None or a non-negative int (never bool)')


def epochs_match(left: int | None, right: int | None) -> bool:
    """Strict SQL ``IS NOT DISTINCT FROM`` comparison for ``memory_epoch``.

    - ``epochs_match(None, None)`` -> ``True``
    - ``epochs_match(None, 0)``    -> ``False``  (NULL is NEVER silently treated as 0)
    - ``epochs_match(0, None)``    -> ``False``
    - ``epochs_match(0, 0)``       -> ``True``
    - ``epochs_match(1, 2)``       -> ``False``
    """
    _validate_epoch_arg(left, 'left')
    _validate_epoch_arg(right, 'right')
    if left is None or right is None:
        return left is None and right is None
    return left == right


def validate_scope(scope: str, *, field_name: str = 'scope') -> str:
    """Validate a server-owned scope identifier (non-empty UTF-8, no NUL, bounded)."""
    if type(scope) is not str or not scope.strip() or '\x00' in scope or len(scope) > 256:
        raise ValueError(f'valid {field_name} required')
    try:
        scope.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError(f'{field_name} must be valid UTF-8') from exc
    return scope


# ContextVar ensures lock stacks are isolated per thread AND per asyncio Task.
_ACTIVE_LOCK_FRAMES: ContextVar[tuple[HeldLockRecord, ...]] = ContextVar(
    'cj_lio_v4_active_lock_frames',
    default=(),
)


def current_locks() -> tuple[HeldLockRecord, ...]:
    """Return all barrier locks currently held by this thread/task in acquisition order."""
    return _ACTIVE_LOCK_FRAMES.get()


def assert_can_acquire_lock(domain: LockDomain, scope: str, mode: LockMode) -> None:
    """Validate canonical lock partial order before acquiring ``(domain, scope, mode)``.

    Enforced invariants:
    1. Canonical rank order: ``message_scope (10) -> memory_scope (20) -> needs_fence (30) -> trip_scope (40)``.
       Acquiring a lower-rank domain while holding a higher-rank domain raises ``LockOrderViolationError``.
    2. No same-domain cross-scope nesting (prevents multi-account AB-BA deadlocks and RLS violations).
    3. No lock upgrade on the same ``(domain, scope)`` from shared to exclusive (classic PG deadlock).
    """
    validate_scope(scope)
    if not isinstance(domain, LockDomain):
        raise ValueError('domain must be a LockDomain')
    if not isinstance(mode, LockMode):
        raise ValueError('mode must be a LockMode')
    held = _ACTIVE_LOCK_FRAMES.get()
    if not held:
        return
    req_rank = LOCK_DOMAIN_RANK[domain]
    for record in held:
        held_rank = LOCK_DOMAIN_RANK[record.domain]
        if req_rank < held_rank:
            raise LockOrderViolationError(
                f'reverse_order:{record.domain.value}_before_{domain.value}',
                held=held,
                requested_domain=domain,
                requested_scope=scope,
                requested_mode=mode,
            )
        if record.domain is domain:
            if record.scope != scope:
                raise LockOrderViolationError(
                    f'cross_scope_same_domain:{domain.value}',
                    held=held,
                    requested_domain=domain,
                    requested_scope=scope,
                    requested_mode=mode,
                )
            if not record.mode.is_exclusive and mode.is_exclusive:
                raise LockOrderViolationError(
                    f'lock_upgrade_forbidden:{domain.value}',
                    held=held,
                    requested_domain=domain,
                    requested_scope=scope,
                    requested_mode=mode,
                )


@contextmanager
def track_lock(domain: LockDomain, scope: str, mode: LockMode) -> Iterator[HeldLockRecord]:
    """Record a lock acquisition on the current thread/task stack after verifying partial order."""
    assert_can_acquire_lock(domain, scope, mode)
    record = HeldLockRecord(
        domain=domain,
        scope=scope,
        mode=mode,
        acquired_at_mono=time.monotonic(),
    )
    prev = _ACTIVE_LOCK_FRAMES.get()
    token = _ACTIVE_LOCK_FRAMES.set(prev + (record,))
    try:
        yield record
    finally:
        _ACTIVE_LOCK_FRAMES.reset(token)


@dataclass(frozen=True)
class BarrierHandle:
    """Result returned when holding an account/domain barrier within a transaction."""

    domain: LockDomain
    scope: str
    mode: LockMode
    memory_epoch_state: MemoryEpochState | None = None
    lock_sequence: tuple[LockDomain, ...] = ()


@runtime_checkable
class AccountLockBarrier(Protocol):
    """Transaction-level lock barrier protocol implemented by PG and in-memory backends."""

    @contextmanager
    def hold_message_barrier(
        self,
        tx: Any,
        scope: str,
        *,
        mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_exists: bool = False,
    ) -> Iterator[BarrierHandle]:
        ...

    @contextmanager
    def read_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        barrier_mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        ...

    @contextmanager
    def ensure_memory_scope(
        self,
        tx: Any,
        scope: str,
        *,
        initial_epoch: int = 1,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        ...

    @contextmanager
    def bump_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        initialize_if_missing: bool = True,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        ...

    @contextmanager
    def hold_needs_fence(
        self,
        tx: Any,
        needs_scope: str,
        *,
        mode: LockMode = LockMode.ADVISORY_SHARED,
    ) -> Iterator[BarrierHandle]:
        ...

    @contextmanager
    def hold_trip_scope(
        self,
        tx: Any,
        trip_scope: str,
        *,
        mode: LockMode = LockMode.FOR_UPDATE,
    ) -> Iterator[BarrierHandle]:
        ...


def _extract_cursor(tx: Any) -> Any:
    """Accept either a DB-API cursor directly or a transaction wrapper exposing ``.cur``."""
    cur = getattr(tx, 'cur', tx)
    if not hasattr(cur, 'execute') or not hasattr(cur, 'fetchone'):
        raise BarrierUnavailableError('invalid_cursor', 'DB-API cursor or transaction with .cur required')
    conn = getattr(cur, 'connection', None)
    if conn is not None:
        if getattr(conn, 'autocommit', False):
            raise BarrierUnavailableError('autocommit_forbidden', 'autocommit connection cannot hold transaction locks')
        if getattr(conn, 'closed', False):
            raise BarrierUnavailableError('connection_closed', 'closed connection cannot hold transaction locks')
    return cur


class PgAccountLockBarrier:
    """Real PostgreSQL (PG16/PG17) psycopg implementation of ``AccountLockBarrier``.

    SQL design guarantees:
    - NEVER executes ``SELECT ... FROM cj_memory_scope ... FOR SHARE``.
    - Always locks ``public.cj_message_scope`` first using ``FOR KEY SHARE`` (readers) or
      ``FOR UPDATE`` (writers/initializers/revokers).
    - Reads ``public.cj_memory_scope`` via plain ``SELECT`` (under ``cj_message_scope`` barrier)
      or ``FOR UPDATE`` (under ``cj_message_scope FOR UPDATE`` after ensuring row existence).
    - Uses ``INSERT INTO public.cj_memory_scope(scope, active, epoch)`` matching migration 0076's
      column-restricted runtime INSERT grant.
    - Enforces ``message_scope -> memory_scope -> needs_fence -> trip_scope`` lock partial order.
    """

    def __init__(
        self,
        *,
        use_needs_fence_function: bool = True,
        lock_timeout_ms: int | None = None,
    ) -> None:
        if type(use_needs_fence_function) is not bool:
            raise ValueError('use_needs_fence_function must be bool')
        if lock_timeout_ms is not None and (type(lock_timeout_ms) is not int or lock_timeout_ms <= 0):
            raise ValueError('lock_timeout_ms must be a positive int or None')
        self.use_needs_fence_function = use_needs_fence_function
        self.lock_timeout_ms = lock_timeout_ms

    def _apply_lock_timeout(self, cur: Any) -> None:
        if self.lock_timeout_ms is not None:
            cur.execute("SELECT set_config('lock_timeout', %s, true)", (f'{self.lock_timeout_ms}ms',))

    @staticmethod
    def _validate_row_mode(mode: LockMode) -> str:
        if mode is LockMode.FOR_KEY_SHARE:
            return 'FOR KEY SHARE'
        if mode is LockMode.FOR_UPDATE:
            return 'FOR UPDATE'
        raise ValueError(f'row lock requires FOR_KEY_SHARE or FOR_UPDATE, got {mode!r}')

    @staticmethod
    def _validate_advisory_mode(mode: LockMode) -> str:
        if mode is LockMode.ADVISORY_SHARED:
            return 'pg_catalog.pg_advisory_xact_lock_shared'
        if mode is LockMode.ADVISORY_EXCLUSIVE:
            return 'pg_catalog.pg_advisory_xact_lock'
        raise ValueError(f'advisory fence requires ADVISORY_SHARED or ADVISORY_EXCLUSIVE, got {mode!r}')

    @staticmethod
    def _parse_memory_row(row: Any) -> MemoryEpochState:
        if row is None:
            return MemoryEpochState.uninitialized()
        active, epoch, updated_raw = row[0], row[1], row[2]
        if type(active) is not bool:
            raise BarrierUnavailableError('memory_scope_corrupt', 'unexpected active column type')
        if not active:
            raise BarrierUnavailableError('memory_scope_inactive', 'memory scope is inactive')
        if type(epoch) is not int or epoch < 0:
            raise BarrierUnavailableError('memory_scope_corrupt', 'unexpected epoch value')
        updated_at: datetime | None = None
        if isinstance(updated_raw, datetime):
            updated_at = updated_raw
        elif isinstance(updated_raw, str) and updated_raw:
            updated_at = datetime.fromisoformat(updated_raw)
        return MemoryEpochState(
            epoch=epoch,
            initialized=True,
            active=active,
            memory_updated_at=updated_at,
        )

    @contextmanager
    def hold_message_barrier(
        self,
        tx: Any,
        scope: str,
        *,
        mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_exists: bool = False,
    ) -> Iterator[BarrierHandle]:
        """Acquire the guaranteed-present ``cj_message_scope`` barrier row first."""
        validate_scope(scope)
        clause = self._validate_row_mode(mode)
        cur = _extract_cursor(tx)
        with track_lock(LockDomain.MESSAGE_SCOPE, scope, mode):
            try:
                self._apply_lock_timeout(cur)
                if ensure_exists:
                    cur.execute(
                        'INSERT INTO public.cj_message_scope(scope) VALUES (%s) ON CONFLICT (scope) DO NOTHING',
                        (scope,),
                    )
                cur.execute(f'SELECT scope FROM public.cj_message_scope WHERE scope = %s {clause}', (scope,))
                row = cur.fetchone()
            except PsycopgError as exc:
                raise BarrierUnavailableError('message_barrier_db_error', type(exc).__name__) from exc
            if row is None:
                raise BarrierUnavailableError('message_scope_missing', 'account message_scope barrier row absent')
            yield BarrierHandle(
                domain=LockDomain.MESSAGE_SCOPE,
                scope=scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )

    @contextmanager
    def read_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        barrier_mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        """Read ``cj_memory_scope`` safely under the ``cj_message_scope`` barrier (never empty-row ``FOR SHARE``)."""
        validate_scope(scope)
        cur = _extract_cursor(tx)
        with self.hold_message_barrier(cur, scope, mode=barrier_mode, ensure_exists=ensure_message_scope):
            with track_lock(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_KEY_SHARE):
                try:
                    # Plain SELECT under the cj_message_scope row barrier: never FOR SHARE on a possibly empty table.
                    cur.execute(
                        "SELECT s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at') "
                        'FROM public.cj_memory_scope s WHERE s.scope = %s',
                        (scope,),
                    )
                    state = self._parse_memory_row(cur.fetchone())
                except BarrierUnavailableError:
                    raise
                except PsycopgError as exc:
                    raise BarrierUnavailableError('memory_epoch_read_db_error', type(exc).__name__) from exc
                yield state

    @contextmanager
    def ensure_memory_scope(
        self,
        tx: Any,
        scope: str,
        *,
        initial_epoch: int = 1,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        """Serialize on ``cj_message_scope FOR UPDATE``, initialize ``cj_memory_scope`` if missing, lock ``FOR UPDATE``."""
        validate_scope(scope)
        if type(initial_epoch) is not int or initial_epoch < 1:
            raise ValueError('initial_epoch must be a positive int')
        cur = _extract_cursor(tx)
        with self.hold_message_barrier(cur, scope, mode=LockMode.FOR_UPDATE, ensure_exists=ensure_message_scope):
            with track_lock(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_UPDATE):
                try:
                    cur.execute(
                        'INSERT INTO public.cj_memory_scope(scope, active, epoch) VALUES (%s, true, %s) '
                        'ON CONFLICT (scope) DO NOTHING',
                        (scope, initial_epoch),
                    )
                    cur.execute(
                        "SELECT s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at') "
                        'FROM public.cj_memory_scope s WHERE s.scope = %s FOR UPDATE',
                        (scope,),
                    )
                    state = self._parse_memory_row(cur.fetchone())
                except BarrierUnavailableError:
                    raise
                except PsycopgError as exc:
                    raise BarrierUnavailableError('memory_scope_init_db_error', type(exc).__name__) from exc
                if not state.initialized:
                    raise BarrierUnavailableError('memory_scope_missing', 'memory scope could not be initialized')
                yield state

    @contextmanager
    def bump_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        initialize_if_missing: bool = True,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        """Atomically advance ``memory_epoch`` under ``message_scope -> memory_scope`` ``FOR UPDATE`` order.

        If no ``cj_memory_scope`` row exists yet:
        - When ``initialize_if_missing=True``: creates the row at ``epoch=1`` (distinct from ``None``!)
          so any reader that captured ``epoch=None`` is immediately invalidated via ``IS NOT DISTINCT FROM``.
        - When ``initialize_if_missing=False``: returns ``MemoryEpochState.uninitialized()`` without creating a row.
        """
        validate_scope(scope)
        cur = _extract_cursor(tx)
        with self.hold_message_barrier(cur, scope, mode=LockMode.FOR_UPDATE, ensure_exists=ensure_message_scope):
            with track_lock(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_UPDATE):
                try:
                    cur.execute(
                        "SELECT s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at') "
                        'FROM public.cj_memory_scope s WHERE s.scope = %s FOR UPDATE',
                        (scope,),
                    )
                    existing = cur.fetchone()
                    if existing is None:
                        if not initialize_if_missing:
                            state = MemoryEpochState.uninitialized()
                        else:
                            cur.execute(
                                'INSERT INTO public.cj_memory_scope(scope, active, epoch) VALUES (%s, true, 1) '
                                'ON CONFLICT (scope) DO NOTHING',
                                (scope,),
                            )
                            cur.execute(
                                "SELECT s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at') "
                                'FROM public.cj_memory_scope s WHERE s.scope = %s FOR UPDATE',
                                (scope,),
                            )
                            state = self._parse_memory_row(cur.fetchone())
                    else:
                        parsed = self._parse_memory_row(existing)
                        assert parsed.initialized
                        cur.execute(
                            "UPDATE public.cj_memory_scope s SET epoch = s.epoch + 1 "
                            "WHERE s.scope = %s AND s.active "
                            "RETURNING s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at')",
                            (scope,),
                        )
                        state = self._parse_memory_row(cur.fetchone())
                except BarrierUnavailableError:
                    raise
                except PsycopgError as exc:
                    raise BarrierUnavailableError('memory_epoch_bump_db_error', type(exc).__name__) from exc
                yield state

    @contextmanager
    def hold_needs_fence(
        self,
        tx: Any,
        needs_scope: str,
        *,
        mode: LockMode = LockMode.ADVISORY_SHARED,
    ) -> Iterator[BarrierHandle]:
        """Acquire the transaction-scoped NEEDS advisory fence (must precede ``trip_scope``)."""
        validate_scope(needs_scope, field_name='needs_scope')
        fn = self._validate_advisory_mode(mode)
        cur = _extract_cursor(tx)
        with track_lock(LockDomain.NEEDS_FENCE, needs_scope, mode):
            try:
                self._apply_lock_timeout(cur)
                if self.use_needs_fence_function:
                    cur.execute(f'SELECT {fn}(public.cj_needs_fence_key(%s))', (needs_scope,))
                else:
                    cur.execute(
                        f"SELECT {fn}(pg_catalog.hashtextextended('CJ-NEEDS-FENCE@1:' || %s, 0))",
                        (needs_scope,),
                    )
            except PsycopgError as exc:
                raise BarrierUnavailableError('needs_fence_db_error', type(exc).__name__) from exc
            yield BarrierHandle(
                domain=LockDomain.NEEDS_FENCE,
                scope=needs_scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )

    @contextmanager
    def hold_trip_scope(
        self,
        tx: Any,
        trip_scope: str,
        *,
        mode: LockMode = LockMode.FOR_UPDATE,
    ) -> Iterator[BarrierHandle]:
        """Acquire ``cj_trip_scope`` row lock (strictly after ``needs_fence`` when both are used)."""
        validate_scope(trip_scope, field_name='trip_scope')
        clause = self._validate_row_mode(mode)
        cur = _extract_cursor(tx)
        with track_lock(LockDomain.TRIP_SCOPE, trip_scope, mode):
            try:
                self._apply_lock_timeout(cur)
                cur.execute(f'SELECT scope FROM public.cj_trip_scope WHERE scope = %s {clause}', (trip_scope,))
                row = cur.fetchone()
            except PsycopgError as exc:
                raise BarrierUnavailableError('trip_scope_db_error', type(exc).__name__) from exc
            if row is None:
                raise BarrierUnavailableError('trip_scope_missing', 'trip_scope row absent')
            yield BarrierHandle(
                domain=LockDomain.TRIP_SCOPE,
                scope=trip_scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )


class _SyncRWLock:
    """Writer-preferring reader-writer lock for ``InMemoryAccountLockBarrier``."""

    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._readers = 0
        self._reader_threads: dict[int, int] = {}
        self._writer = False
        self._waiting_writers = 0
        self._owner_thread: int | None = None
        self._owner_depth = 0

    def acquire_shared(self, timeout: float | None = None) -> None:
        tid = threading.get_ident()
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            if self._writer and self._owner_thread == tid:
                self._owner_depth += 1
                return
            if tid in self._reader_threads:
                # Re-entrant shared acquisition by an existing reader cannot block behind a waiting writer.
                self._reader_threads[tid] += 1
                self._readers += 1
                return
            while self._writer or self._waiting_writers > 0:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise TimeoutError('shared barrier lock timed out')
                self._cond.wait(remaining)
            self._readers += 1
            self._reader_threads[tid] = 1

    def release_shared(self) -> None:
        tid = threading.get_ident()
        with self._cond:
            if self._writer and self._owner_thread == tid:
                self._owner_depth -= 1
                return
            depth = self._reader_threads.get(tid, 0)
            if depth <= 1:
                self._reader_threads.pop(tid, None)
            else:
                self._reader_threads[tid] = depth - 1
            self._readers -= 1
            if self._readers == 0:
                self._cond.notify_all()

    def acquire_exclusive(self, timeout: float | None = None) -> None:
        tid = threading.get_ident()
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            if self._writer and self._owner_thread == tid:
                self._owner_depth += 1
                return
            self._waiting_writers += 1
            try:
                while self._writer or self._readers > 0:
                    remaining = None if deadline is None else deadline - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        raise TimeoutError('exclusive barrier lock timed out')
                    self._cond.wait(remaining)
                self._writer = True
                self._owner_thread = tid
                self._owner_depth = 1
            finally:
                self._waiting_writers -= 1
                if not self._writer:
                    self._cond.notify_all()

    def release_exclusive(self) -> None:
        tid = threading.get_ident()
        with self._cond:
            if not self._writer or self._owner_thread != tid:
                raise RuntimeError('exclusive lock not held by current thread')
            self._owner_depth -= 1
            if self._owner_depth == 0:
                self._writer = False
                self._owner_thread = None
                self._cond.notify_all()


class InMemoryAccountLockBarrier:
    """Thread-safe in-memory implementation of ``AccountLockBarrier`` for deterministic unit & concurrency tests.

    Mirrors ``PgAccountLockBarrier`` semantics exactly:
    - ``FOR KEY SHARE`` / ``ADVISORY_SHARED`` acquire shared locks (concurrent readers allowed).
    - ``FOR UPDATE`` / ``ADVISORY_EXCLUSIVE`` acquire writer-preferring exclusive locks.
    - Enforces the identical ``LockOrderTracker`` partial order and ``MemoryEpochState`` NULL semantics.
    """

    def __init__(self, *, lock_timeout_seconds: float | None = 5.0) -> None:
        self._mu = threading.Lock()
        self._lock_timeout = lock_timeout_seconds
        self._message_scopes: set[str] = set()
        self._memory_scopes: dict[str, MemoryEpochState] = {}
        self._trip_scopes: set[str] = set()
        self._locks: dict[tuple[LockDomain, str], _SyncRWLock] = {}

    def provision_message_scope(self, scope: str) -> None:
        validate_scope(scope)
        with self._mu:
            self._message_scopes.add(scope)

    def provision_trip_scope(self, trip_scope: str) -> None:
        validate_scope(trip_scope, field_name='trip_scope')
        with self._mu:
            self._trip_scopes.add(trip_scope)

    def set_memory_scope_state(self, scope: str, state: MemoryEpochState) -> None:
        """Test helper to inject an explicit ``MemoryEpochState`` (including ``epoch=0`` or ``active=False``)."""
        validate_scope(scope)
        with self._mu:
            if not state.initialized:
                self._memory_scopes.pop(scope, None)
            else:
                self._memory_scopes[scope] = state

    def _rwlock(self, domain: LockDomain, scope: str) -> _SyncRWLock:
        with self._mu:
            lock = self._locks.get((domain, scope))
            if lock is None:
                lock = _SyncRWLock()
                self._locks[(domain, scope)] = lock
            return lock

    @contextmanager
    def _acquire_domain(self, domain: LockDomain, scope: str, mode: LockMode) -> Iterator[HeldLockRecord]:
        with track_lock(domain, scope, mode) as record:
            rw = self._rwlock(domain, scope)
            if mode.is_exclusive:
                rw.acquire_exclusive(self._lock_timeout)
            else:
                rw.acquire_shared(self._lock_timeout)
            try:
                yield record
            finally:
                if mode.is_exclusive:
                    rw.release_exclusive()
                else:
                    rw.release_shared()

    @contextmanager
    def hold_message_barrier(
        self,
        tx: Any,
        scope: str,
        *,
        mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_exists: bool = False,
    ) -> Iterator[BarrierHandle]:
        del tx
        validate_scope(scope)
        if mode not in (LockMode.FOR_KEY_SHARE, LockMode.FOR_UPDATE):
            raise ValueError(f'row lock requires FOR_KEY_SHARE or FOR_UPDATE, got {mode!r}')
        with self._acquire_domain(LockDomain.MESSAGE_SCOPE, scope, mode):
            with self._mu:
                if ensure_exists:
                    self._message_scopes.add(scope)
                if scope not in self._message_scopes:
                    raise BarrierUnavailableError('message_scope_missing', 'account message_scope barrier row absent')
            yield BarrierHandle(
                domain=LockDomain.MESSAGE_SCOPE,
                scope=scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )

    @contextmanager
    def read_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        barrier_mode: LockMode = LockMode.FOR_KEY_SHARE,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        validate_scope(scope)
        with self.hold_message_barrier(tx, scope, mode=barrier_mode, ensure_exists=ensure_message_scope):
            with self._acquire_domain(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_KEY_SHARE):
                with self._mu:
                    state = self._memory_scopes.get(scope, MemoryEpochState.uninitialized())
                if state.initialized and state.active is not True:
                    raise BarrierUnavailableError('memory_scope_inactive', 'memory scope is inactive')
                yield state

    @contextmanager
    def ensure_memory_scope(
        self,
        tx: Any,
        scope: str,
        *,
        initial_epoch: int = 1,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        validate_scope(scope)
        if type(initial_epoch) is not int or initial_epoch < 1:
            raise ValueError('initial_epoch must be a positive int')
        with self.hold_message_barrier(tx, scope, mode=LockMode.FOR_UPDATE, ensure_exists=ensure_message_scope):
            with self._acquire_domain(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_UPDATE):
                with self._mu:
                    state = self._memory_scopes.get(scope)
                    if state is None:
                        state = MemoryEpochState(epoch=initial_epoch, initialized=True, active=True)
                        self._memory_scopes[scope] = state
                if state.active is not True:
                    raise BarrierUnavailableError('memory_scope_inactive', 'memory scope is inactive')
                yield state

    @contextmanager
    def bump_memory_epoch(
        self,
        tx: Any,
        scope: str,
        *,
        initialize_if_missing: bool = True,
        ensure_message_scope: bool = False,
    ) -> Iterator[MemoryEpochState]:
        validate_scope(scope)
        with self.hold_message_barrier(tx, scope, mode=LockMode.FOR_UPDATE, ensure_exists=ensure_message_scope):
            with self._acquire_domain(LockDomain.MEMORY_SCOPE, scope, LockMode.FOR_UPDATE):
                with self._mu:
                    existing = self._memory_scopes.get(scope)
                    if existing is None:
                        if not initialize_if_missing:
                            state = MemoryEpochState.uninitialized()
                        else:
                            state = MemoryEpochState(epoch=1, initialized=True, active=True)
                            self._memory_scopes[scope] = state
                    else:
                        if existing.active is not True:
                            raise BarrierUnavailableError('memory_scope_inactive', 'memory scope is inactive')
                        assert existing.epoch is not None
                        state = MemoryEpochState(
                            epoch=existing.epoch + 1,
                            initialized=True,
                            active=True,
                            memory_updated_at=existing.memory_updated_at,
                        )
                        self._memory_scopes[scope] = state
                yield state

    @contextmanager
    def hold_needs_fence(
        self,
        tx: Any,
        needs_scope: str,
        *,
        mode: LockMode = LockMode.ADVISORY_SHARED,
    ) -> Iterator[BarrierHandle]:
        del tx
        validate_scope(needs_scope, field_name='needs_scope')
        if mode not in (LockMode.ADVISORY_SHARED, LockMode.ADVISORY_EXCLUSIVE):
            raise ValueError(f'advisory fence requires ADVISORY_SHARED or ADVISORY_EXCLUSIVE, got {mode!r}')
        with self._acquire_domain(LockDomain.NEEDS_FENCE, needs_scope, mode):
            yield BarrierHandle(
                domain=LockDomain.NEEDS_FENCE,
                scope=needs_scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )

    @contextmanager
    def hold_trip_scope(
        self,
        tx: Any,
        trip_scope: str,
        *,
        mode: LockMode = LockMode.FOR_UPDATE,
    ) -> Iterator[BarrierHandle]:
        del tx
        validate_scope(trip_scope, field_name='trip_scope')
        if mode not in (LockMode.FOR_KEY_SHARE, LockMode.FOR_UPDATE):
            raise ValueError(f'row lock requires FOR_KEY_SHARE or FOR_UPDATE, got {mode!r}')
        with self._acquire_domain(LockDomain.TRIP_SCOPE, trip_scope, mode):
            with self._mu:
                if trip_scope not in self._trip_scopes:
                    raise BarrierUnavailableError('trip_scope_missing', 'trip_scope row absent')
            yield BarrierHandle(
                domain=LockDomain.TRIP_SCOPE,
                scope=trip_scope,
                mode=mode,
                lock_sequence=tuple(rec.domain for rec in current_locks()),
            )
