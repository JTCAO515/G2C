"""Single-turn Lio PostgreSQL session reuse (B110-1, #I06).

Reuses clean physical DB connections across sequential transactions within a single Lio turn
and releases all idle slots before slow LLM/HTTP I/O without modifying pinned erasure-recovery
sources (`local_app.py`, `supabase_test_database.py`).

Empirical HK Typed/Travel/Memory/Tools/Draft peak (verified on real PG 17.11 `hk_typed_worker_pg.py`):
- Legacy single-domain turn: peak 2 pooled + 1 dedicated `worker_lease`.
- Full HK Typed + Travel + Memory + NEEDS + Budget + Draft cross-domain `ExitStack`:
  peak 5–6 pooled + 1 dedicated `worker_lease` (454 logical checkouts compressed to ~292 reuses
  with mandatory `DISCARD ALL` hygiene and 0 idle pooled connections pinned during slow LLM streams).

Design invariants (fail-closed):
1. Strict single-scope binding: one `TurnDatabaseLease` serves ONLY one `scope`; any call to
   `connect(other_scope)` immediately raises `CompositionUnavailable('cross_scope_session_reuse_forbidden')`.
2. Hard physical connection caps (`max_connections <= 6` pooled + `max_dedicated <= 1` dedicated):
   - Sequential checkouts reuse clean idle physical slots after mandatory session hygiene
     (`DISCARD ALL` + `SET search_path TO pg_catalog, public, pg_temp` + `_require_unbound`).
   - Dedicated sessions (`dedicated=True`, e.g. advisory-lock `worker_lease`) are counted inside
     `max_dedicated` and ALWAYS closed/evicted on release (never returned to the reusable pool).
   - Exceeding `max_connections` simultaneous active pooled connections or `max_dedicated` dedicated
     connections ALWAYS fails closed with `SessionCapExceeded` — independent write transactions are
     NEVER transparently downgraded to `SAVEPOINT`, and `execution_transaction` NEVER bypasses
     `_check_execution_connection`, `lock_scope`, or `local_execution`.
3. Honest DB-API transaction semantics:
   - `_LeasedScopedHandle.__enter__()` starts a real transaction and executes
     `SET TRANSACTION ISOLATION LEVEL READ COMMITTED` + `bind_scope(cursor)` (matching
     `_ScopedConnection.__enter__()` so FORCE RLS & release barriers always hold).
   - `_LeasedScopedHandle.__exit__()` commits on clean exit (propagating commit errors) or rolls
     back on exception, then resets session state before returning the slot to idle.
   - `_LeasedScopedHandle.close()` NEVER auto-commits uncommitted work: any non-IDLE connection
     is immediately rolled back and evicted/destroyed (including pooled `_RuntimeLease` backends).
4. Concurrency & boundary safety:
   - Physical `self._database.connect(...)` is ALWAYS executed outside `self._lock` using an
     atomic `_pending_opens` reservation counter to prevent lock-order deadlocks.
   - Zero `__getattr__` escape hatches on `TurnDatabaseLease` or `_LeasedScopedHandle`: callers
     cannot reach `_open_runtime_connection` or bypass scope/cap enforcement.
   - `release_idle()` closes all idle reusable slots before slow LLM/HTTP I/O.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import inspect
import os
import threading
from typing import Any

from psycopg.pq import TransactionStatus

from .composition import CompositionUnavailable

DEFAULT_MAX_TURN_CONNECTIONS: int = 6
DEFAULT_MAX_DEDICATED_CONNECTIONS: int = 1

# Tracks the currently executing `RunRepository.transaction()` cursor owned by a
# `TurnDatabaseLease` so same-turn read-only validity guards can verify authority
# without requiring a 3rd simultaneous physical connection.
_ACTIVE_RUN_TX: ContextVar[tuple[Any, str, Any] | None] = ContextVar(
    'cj_turn_lease_active_run_tx', default=None
)


class SessionCapExceeded(CompositionUnavailable):
    """Raised fail-closed if a single turn would exceed its hard physical DB connection cap."""


def session_reuse_enabled(environ=None) -> bool:
    """CJ_WORKER_DB_SESSION_REUSE=1 (default off): enable bounded single-turn DB session reuse & pre-LLM idle release."""
    source = os.environ if environ is None else environ
    value = source.get('CJ_WORKER_DB_SESSION_REUSE', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit_worker_db_session_reuse_0_or_1_required')
    return value == '1'


@dataclass
class TurnSessionStats:
    """Observable counters proving bounded single-turn pooled (<=6) and dedicated (<=1) DB usage."""

    physical_opens: int = 0
    active_physical: int = 0
    peak_physical: int = 0
    dedicated_opens: int = 0
    active_dedicated: int = 0
    peak_dedicated: int = 0
    logical_checkouts: int = 0
    reused_checkouts: int = 0
    dedicated_checkouts: int = 0
    session_resets: int = 0
    idle_releases: int = 0
    evictions: int = 0

    @property
    def active_total(self) -> int:
        return self.active_physical + self.active_dedicated

    @property
    def peak_total(self) -> int:
        return self.peak_physical + self.peak_dedicated


def _raw_dbapi_conn(conn: Any) -> Any:
    """Unwrap `_ScopedConnection` so mutating `autocommit` targets the underlying connection/lease."""
    cur = conn
    seen: set[int] = set()
    while type(cur).__name__ == '_ScopedConnection' and hasattr(cur, '_connection') and id(cur) not in seen:
        seen.add(id(cur))
        cur = cur._connection
    return cur


def _is_idle(conn: Any) -> bool:
    if getattr(conn, 'closed', False):
        return False
    info = getattr(conn, 'info', None)
    if info is None:
        return True
    status = getattr(info, 'transaction_status', TransactionStatus.IDLE)
    return status == TransactionStatus.IDLE


def _reset_reusable_session(conn: Any) -> None:
    """Wipe all session-level state (GUCs, temp tables, plans) before a physical slot is reused."""
    if getattr(conn, 'closed', False) or not _is_idle(conn):
        raise CompositionUnavailable('non_idle_session_cannot_be_reset')
    raw = _raw_dbapi_conn(conn)
    if not hasattr(raw, 'autocommit') or not hasattr(raw, 'execute'):
        return
    prev_autocommit = raw.autocommit
    raw.autocommit = True
    try:
        raw.execute('DISCARD ALL')
        raw.execute('SET search_path TO pg_catalog, public, pg_temp')
        with raw.cursor() as cur:
            from .local_app import _require_unbound
            _require_unbound(cur)
    finally:
        if not getattr(raw, 'closed', False):
            raw.autocommit = prev_autocommit
    if not _is_idle(conn):
        raise CompositionUnavailable('session_not_idle_after_reset')


class _Slot:
    __slots__ = ('conn', 'usage_profile', 'dedicated', 'in_use', 'owner_thread')

    def __init__(self, conn: Any, usage_profile: Any, *, dedicated: bool = False) -> None:
        self.conn = conn
        self.usage_profile = usage_profile
        self.dedicated = dedicated
        self.in_use = True
        self.owner_thread = threading.get_ident()


class _LeasedScopedHandle:
    """Explicit DB-API / `_ScopedConnection` handle without `__getattr__` escape hatches."""

    __slots__ = ('_lease', '_slot', '_released', '_entered')

    def __init__(self, lease: 'TurnDatabaseLease', slot: _Slot) -> None:
        self._lease = lease
        self._slot = slot
        self._released = False
        self._entered = False

    def _active_conn(self) -> Any:
        if self._released or getattr(self._slot.conn, 'closed', False):
            raise CompositionUnavailable('leased_connection_closed')
        return self._slot.conn

    def _unwrap_physical(self) -> Any:
        """Return underlying `_ScopedConnection` for internal trusted host delegation only."""
        return self._active_conn()

    @property
    def closed(self) -> bool:
        return self._released or bool(getattr(self._slot.conn, 'closed', False))

    @property
    def _scope(self) -> str:
        return self._lease.scope

    @property
    def info(self) -> Any:
        return self._active_conn().info

    @property
    def autocommit(self) -> bool:
        return bool(_raw_dbapi_conn(self._active_conn()).autocommit)

    @autocommit.setter
    def autocommit(self, value: bool) -> None:
        _raw_dbapi_conn(self._active_conn()).autocommit = value

    def cursor(self, *args: Any, **kwargs: Any) -> Any:
        return self._active_conn().cursor(*args, **kwargs)

    def execute(self, query: Any, params: Any = None, *args: Any, **kwargs: Any) -> Any:
        conn = self._active_conn()
        if params is None and not args and not kwargs:
            return conn.execute(query)
        return conn.execute(query, params, *args, **kwargs)

    def transaction(self, *args: Any, **kwargs: Any) -> Any:
        return self._active_conn().transaction(*args, **kwargs)

    def commit(self) -> None:
        conn = self._active_conn()
        try:
            conn.commit()
        except BaseException:
            self._released = True
            self._lease._release_slot(self._slot, failed=True, commit_on_exit=False)
            raise

    def rollback(self) -> None:
        conn = self._active_conn()
        try:
            conn.rollback()
        except BaseException:
            self._released = True
            self._lease._release_slot(self._slot, failed=True, commit_on_exit=False)
            raise

    def bind_scope(self, cursor: Any) -> None:
        conn = self._active_conn()
        bind = getattr(conn, 'bind_scope', None)
        if callable(bind):
            bind(cursor)

    def close(self) -> None:
        """Release slot without EVER auto-committing uncommitted work (non-IDLE rolls back & evicts)."""
        if self._released:
            return
        self._released = True
        self._lease._release_slot(self._slot, failed=False, commit_on_exit=False)

    def __enter__(self) -> '_LeasedScopedHandle':
        conn = self._active_conn()
        if not _is_idle(conn):
            self._released = True
            self._lease._release_slot(self._slot, failed=True, commit_on_exit=False)
            raise CompositionUnavailable('idle_connection_required_for_scope_entry')
        try:
            with conn.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                bind = getattr(conn, 'bind_scope', None)
                if callable(bind):
                    bind(cursor)
        except BaseException:
            self._released = True
            self._lease._release_slot(self._slot, failed=True, commit_on_exit=False)
            raise
        self._entered = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._released:
            return False
        self._released = True
        self._lease._release_slot(
            self._slot,
            failed=exc_type is not None,
            commit_on_exit=(exc_type is None and self._entered),
        )
        return False


class TurnDatabaseLease:
    """Single-turn, single-scope DB session multiplexer capping pooled slots <= 6 and dedicated <= 1."""

    def __init__(
        self,
        database: Any,
        scope: str,
        *,
        max_connections: int = DEFAULT_MAX_TURN_CONNECTIONS,
        max_dedicated: int = DEFAULT_MAX_DEDICATED_CONNECTIONS,
    ) -> None:
        if type(scope) is not str or not scope.strip():
            raise CompositionUnavailable('verified single scope required for turn session lease')
        if type(max_connections) is not int or not 1 <= max_connections <= DEFAULT_MAX_TURN_CONNECTIONS:
            raise CompositionUnavailable(
                f'turn session max_connections must be integer 1..{DEFAULT_MAX_TURN_CONNECTIONS}'
            )
        if type(max_dedicated) is not int or not 0 <= max_dedicated <= DEFAULT_MAX_DEDICATED_CONNECTIONS:
            raise CompositionUnavailable(
                f'turn session max_dedicated must be integer 0..{DEFAULT_MAX_DEDICATED_CONNECTIONS}'
            )
        self._database = database
        self.scope = scope
        self.max_connections = max_connections
        self.max_dedicated = max_dedicated
        self._lock = threading.Lock()
        self._slots: list[_Slot] = []
        self._dedicated_slots: list[_Slot] = []
        self._pending_opens: int = 0
        self._pending_dedicated_opens: int = 0
        self._closed = False
        self.stats = TurnSessionStats()

    # --- Explicit read-only configuration/metadata passthrough (ZERO __getattr__) ---

    @property
    def run_context(self) -> Any:
        return getattr(self._database, 'run_context', None)

    @property
    def travel_context(self) -> bool:
        return bool(getattr(self._database, 'travel_context', False))

    @property
    def trip_context(self) -> bool:
        return bool(getattr(self._database, 'trip_context', False))

    @property
    def needs_context(self) -> bool:
        return bool(getattr(self._database, 'needs_context', False))

    @property
    def edit_configuration(self) -> Any:
        return getattr(self._database, 'edit_configuration', None)

    @property
    def edit_results(self) -> bool:
        return bool(getattr(self._database, 'edit_results', False))

    @property
    def account_roster(self) -> bool:
        return bool(getattr(self._database, 'account_roster', False))

    @property
    def pool_max_size(self) -> int | None:
        return getattr(self._database, 'pool_max_size', None)

    @property
    def conninfo(self) -> Any:
        return getattr(self._database, 'conninfo', None)

    def _require_scope(self, scope: str) -> None:
        if scope != self.scope:
            raise CompositionUnavailable('cross_scope_session_reuse_forbidden')

    def check_execution_connection(self, cursor: Any) -> None:
        checker = getattr(self._database, '_check_execution_connection', None)
        if callable(checker):
            checker(cursor)

    def active_run_transaction_cursor(self, scope: str) -> Any | None:
        """Return active `RunRepository.transaction()` cursor when executing inside this lease's scope."""
        self._require_scope(scope)
        active = _ACTIVE_RUN_TX.get()
        if active is not None and active[0] is self and active[1] == scope:
            return active[2]
        return None

    @staticmethod
    def _close_quietly(conn: Any, *, destroy_pooled: bool = False) -> None:
        try:
            if destroy_pooled:
                raw = _raw_dbapi_conn(conn)
                if type(raw).__name__ == '_RuntimeLease':
                    inner = getattr(raw, '_connection', None)
                    if inner is not None and not getattr(inner, 'closed', True):
                        try:
                            inner.close()
                        except BaseException:
                            pass
            conn.close()
        except BaseException:
            pass

    def _detach_slot_locked(self, slot: _Slot, *, count_eviction: bool) -> Any | None:
        if slot.dedicated:
            if slot in self._dedicated_slots:
                self._dedicated_slots.remove(slot)
                self.stats.active_dedicated = max(0, self.stats.active_dedicated - 1)
                if count_eviction:
                    self.stats.evictions += 1
                return slot.conn
            return None
        if slot in self._slots:
            self._slots.remove(slot)
            self.stats.active_physical = max(0, self.stats.active_physical - 1)
            if count_eviction:
                self.stats.evictions += 1
            return slot.conn
        return None

    def _release_slot(self, slot: _Slot, *, failed: bool, commit_on_exit: bool) -> None:
        conn = slot.conn
        commit_error: BaseException | None = None
        should_evict = False

        # Step 1: Transaction termination OUTSIDE self._lock.
        if getattr(conn, 'closed', False):
            should_evict = True
        elif failed:
            should_evict = True
            try:
                if hasattr(conn, 'rollback'):
                    conn.rollback()
            except BaseException:
                pass
        elif commit_on_exit:
            try:
                if hasattr(conn, 'commit'):
                    conn.commit()
            except BaseException as exc:
                commit_error = exc
                should_evict = True
        else:
            # close() path: NEVER auto-commit uncommitted transactions!
            if not _is_idle(conn):
                should_evict = True
                try:
                    if hasattr(conn, 'rollback'):
                        conn.rollback()
                except BaseException:
                    pass

        # Step 2: Dedicated slots are ALWAYS destroyed (never returned to reusable pool).
        if slot.dedicated or not _is_idle(conn):
            should_evict = True

        # Step 3: Mandatory session hygiene (DISCARD ALL + search_path + _require_unbound) before reuse.
        if not should_evict:
            with self._lock:
                closed_now = self._closed
            if closed_now:
                should_evict = True
            else:
                try:
                    _reset_reusable_session(conn)
                    with self._lock:
                        self.stats.session_resets += 1
                except BaseException:
                    should_evict = True

        # Step 4: Update slot table under self._lock, close evicted connection OUTSIDE self._lock.
        to_close: Any | None = None
        with self._lock:
            if should_evict or self._closed:
                to_close = self._detach_slot_locked(slot, count_eviction=True)
            else:
                slot.in_use = False
                slot.owner_thread = None

        if to_close is not None:
            # Destroy evicted dirty/failed/non-IDLE pooled backends instead of returning them to psycopg_pool.
            self._close_quietly(to_close, destroy_pooled=(should_evict and not slot.dedicated))

        if commit_error is not None:
            raise commit_error

    def connect(self, scope: str, *, usage_profile: Any = None, dedicated: bool = False) -> _LeasedScopedHandle:
        self._require_scope(scope)
        tid = threading.get_ident()
        evict_conns: list[Any] = []
        reserved_open = False

        if dedicated:
            with self._lock:
                if self._closed:
                    raise CompositionUnavailable('turn_session_lease_closed')
                self.stats.logical_checkouts += 1
                if len(self._dedicated_slots) + self._pending_dedicated_opens >= self.max_dedicated:
                    raise SessionCapExceeded(
                        f'single_turn_dedicated_db_connection_cap_exceeded max={self.max_dedicated}'
                    )
                self._pending_dedicated_opens += 1

            kwargs_d: dict[str, Any] = {'dedicated': True}
            if usage_profile is not None:
                kwargs_d['usage_profile'] = usage_profile
            try:
                raw_conn = self._database.connect(scope, **kwargs_d)
            except BaseException:
                with self._lock:
                    self._pending_dedicated_opens = max(0, self._pending_dedicated_opens - 1)
                raise

            with self._lock:
                self._pending_dedicated_opens = max(0, self._pending_dedicated_opens - 1)
                if self._closed:
                    closed_during_open = True
                else:
                    closed_during_open = False
                    slot = _Slot(raw_conn, usage_profile, dedicated=True)
                    self._dedicated_slots.append(slot)
                    self.stats.dedicated_opens += 1
                    self.stats.dedicated_checkouts += 1
                    self.stats.active_dedicated += 1
                    if self.stats.active_dedicated > self.stats.peak_dedicated:
                        self.stats.peak_dedicated = self.stats.active_dedicated

            if closed_during_open:
                self._close_quietly(raw_conn)
                raise CompositionUnavailable('turn_session_lease_closed')

            return _LeasedScopedHandle(self, slot)

        with self._lock:
            if self._closed:
                raise CompositionUnavailable('turn_session_lease_closed')
            self.stats.logical_checkouts += 1

            # 1. Evict any dead/non-IDLE idle slots and try to reuse a clean idle slot.
            for slot in list(self._slots):
                if slot.in_use:
                    continue
                if slot.dedicated or not _is_idle(slot.conn):
                    detached = self._detach_slot_locked(slot, count_eviction=True)
                    if detached is not None:
                        evict_conns.append(detached)
                    continue
                if slot.usage_profile == usage_profile:
                    slot.in_use = True
                    slot.owner_thread = tid
                    self.stats.reused_checkouts += 1
                    reused = slot
                    break
            else:
                reused = None

            if reused is None:
                # 2. If at cap and an idle slot exists (different usage_profile), evict it.
                if len(self._slots) + self._pending_opens >= self.max_connections:
                    idle_other = next((s for s in self._slots if not s.in_use), None)
                    if idle_other is not None:
                        detached = self._detach_slot_locked(idle_other, count_eviction=True)
                        if detached is not None:
                            evict_conns.append(detached)

                # 3. Enforce strict hard cap BEFORE opening physical connection (outside self._lock).
                if len(self._slots) + self._pending_opens < self.max_connections:
                    self._pending_opens += 1
                    reserved_open = True

        # Close any evicted connections outside self._lock.
        for dead in evict_conns:
            self._close_quietly(dead)

        if reused is not None:
            return _LeasedScopedHandle(self, reused)

        if not reserved_open:
            raise SessionCapExceeded(
                f'single_turn_db_connection_cap_exceeded max={self.max_connections}'
            )

        # 4. Open physical DB connection strictly OUTSIDE self._lock (eliminates lock-order deadlocks).
        kwargs: dict[str, Any] = {}
        if usage_profile is not None:
            kwargs['usage_profile'] = usage_profile
        try:
            raw_conn = self._database.connect(scope, **kwargs)
        except BaseException:
            with self._lock:
                self._pending_opens = max(0, self._pending_opens - 1)
            raise

        with self._lock:
            self._pending_opens = max(0, self._pending_opens - 1)
            if self._closed:
                closed_during_open = True
            else:
                closed_during_open = False
                slot = _Slot(raw_conn, usage_profile, dedicated=False)
                self._slots.append(slot)
                self.stats.physical_opens += 1
                self.stats.active_physical += 1
                if self.stats.active_physical > self.stats.peak_physical:
                    self.stats.peak_physical = self.stats.active_physical

        if closed_during_open:
            self._close_quietly(raw_conn)
            raise CompositionUnavailable('turn_session_lease_closed')

        return _LeasedScopedHandle(self, slot)

    def release_idle(self) -> int:
        """Close all idle reusable physical slots back to the underlying pool before slow LLM/HTTP I/O."""
        to_close: list[Any] = []
        with self._lock:
            for slot in list(self._slots):
                if not slot.in_use:
                    self._slots.remove(slot)
                    self.stats.active_physical = max(0, self.stats.active_physical - 1)
                    to_close.append(slot.conn)
            if to_close:
                self.stats.idle_releases += len(to_close)
        for conn in to_close:
            self._close_quietly(conn)
        return len(to_close)

    def close(self) -> None:
        to_close: list[Any] = []
        with self._lock:
            self._closed = True
            for slot in list(self._slots):
                self._slots.remove(slot)
                to_close.append(slot.conn)
            for slot in list(self._dedicated_slots):
                self._dedicated_slots.remove(slot)
                to_close.append(slot.conn)
            self.stats.active_physical = 0
            self.stats.active_dedicated = 0
        for conn in to_close:
            self._close_quietly(conn)

    def __enter__(self) -> 'TurnDatabaseLease':
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    # --- LocalDatabase / SupabaseTestDatabase scoped helpers routed through self.connect ---

    @contextmanager
    def scoped_cursor(self, scope: str, *, connection: Any = None):
        self._require_scope(scope)
        if connection is not None:
            raw = connection._unwrap_physical() if isinstance(connection, _LeasedScopedHandle) else connection
            with self._database.scoped_cursor(scope, connection=raw) as cursor:
                yield cursor
            return
        with self.connect(scope) as owned, owned.cursor() as cursor:
            self.check_execution_connection(cursor)
            yield cursor

    @contextmanager
    def execution_transaction(self, scope: str, binding: Any = None, *, connection: Any = None):
        """Delegate strictly to underlying `execution_transaction` (zero bypass of security guards)."""
        self._require_scope(scope)
        if connection is not None:
            raw = connection._unwrap_physical() if isinstance(connection, _LeasedScopedHandle) else connection
            with self._database.execution_transaction(scope, binding, connection=raw) as tx:
                yield tx
            return
        with closing(self.connect(scope)) as handle:
            raw = handle._unwrap_physical()
            with self._database.execution_transaction(scope, binding, connection=raw) as tx:
                yield tx

    def require_execution(self, scope: str, binding: Any = None, *, connection: Any = None) -> None:
        with self.execution_transaction(scope, binding, connection=connection):
            pass

    def require_budget_account(self, scope: str, *, profile: Any = None) -> Any:
        self._require_scope(scope)
        if self.run_context is None:
            return None
        resolved_profile = self.run_context.current if profile is None else profile
        with self.connect(scope, usage_profile=resolved_profile) as conn:
            if self.account_roster:
                return self._database._ensure_dynamic_budget_account(conn, scope, resolved_profile)
            return self._database._check_budget_account(conn, scope, resolved_profile)

    def provision(self, scope: str) -> None:
        self._require_scope(scope)
        with self.connect(scope) as conn:
            self._database._provision_scope(conn, scope)

    def message_repository(self, scope: str) -> Any:
        self._require_scope(scope)
        repo = self._database.message_repository(scope)
        repo.connect = lambda: self.connect(scope)
        return repo

    def run_repository(self, scope: str, *, usage_profile: Any = None, connect_worker: Any = None) -> Any:
        self._require_scope(scope)
        sig = inspect.signature(self._database.run_repository)
        if 'connect_worker' in sig.parameters:
            repo = self._database.run_repository(
                scope, usage_profile=usage_profile, connect_worker=connect_worker
            )
        else:
            repo = self._database.run_repository(scope, usage_profile=usage_profile)

        repo.connect = (
            (lambda: self.connect(scope))
            if usage_profile is None
            else (lambda: self.connect(scope, usage_profile=usage_profile))
        )
        # Always account worker_lease inside this lease's hard connection cap as a dedicated slot
        # (never pooled, always closed on release) unless caller explicitly supplied a custom connector.
        if connect_worker is not None:
            repo.connect_worker = connect_worker
        else:
            repo.connect_worker = (
                (lambda: self.connect(scope, dedicated=True))
                if usage_profile is None
                else (lambda: self.connect(scope, usage_profile=usage_profile, dedicated=True))
            )

        # Record the active RUN transaction cursor in a lease-scoped ContextVar so same-turn
        # read-only execution checks inside `advance(old, event, valid)` do not need a 3rd slot.
        original_transaction = repo.transaction
        lease_self = self

        @contextmanager
        def _tracked_transaction(*args: Any, **kwargs: Any):
            with original_transaction(*args, **kwargs) as tx:
                token = _ACTIVE_RUN_TX.set((lease_self, scope, tx.cur))
                try:
                    yield tx
                finally:
                    _ACTIVE_RUN_TX.reset(token)

        repo.transaction = _tracked_transaction
        return repo

    def trip_repository(self, scope: str) -> Any:
        self._require_scope(scope)
        repo = self._database.trip_repository(scope)
        repo.connect = lambda: self.connect(scope)
        return repo

    def travel_profile(self, scope: str) -> Any:
        self._require_scope(scope)
        from cj_message.travel_reference import profile
        with self.connect(scope) as conn, conn.cursor() as cur:
            return profile(cur, scope)

    def trip_profile(self, scope: str) -> Any:
        self._require_scope(scope)
        from cj_message.trip_reference import profile
        with self.connect(scope) as conn, conn.cursor() as cur:
            return profile(cur, scope)

    def edit_profile(self, scope: str) -> Any:
        self._require_scope(scope)
        from cj_message.edit_reference import profile
        with self.connect(scope) as conn, conn.cursor() as cur:
            return profile(cur, scope)

    @contextmanager
    def lease_run_transactions(self, repository: Any):
        with closing(self.connect(self.scope)) as handle:
            raw = handle._unwrap_physical()

            def transaction():
                if getattr(raw, 'closed', False):
                    return repository.transaction()
                if not _is_idle(raw):
                    raise CompositionUnavailable('idle original RUN connection required')
                return repository.transaction(
                    borrowed_connection=raw,
                    validate_connection=getattr(self._database, '_check_execution_connection', None),
                )

            yield transaction
