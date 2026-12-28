"""Single-turn Lio PostgreSQL session reuse (B110-1, #I06).

Compresses a single Lio turn's peak physical DB connections from 7 down to <= 2 without
modifying pinned erasure-recovery sources (`local_app.py`, `supabase_test_database.py`).

Design invariants (fail-closed):
1. Strict single-scope binding: one `TurnDatabaseLease` serves ONLY one `scope`; any call to
   `connect(other_scope)` immediately raises `CompositionUnavailable('cross_scope_session_reuse_forbidden')`.
2. Hard physical connection cap (`max_connections <= 2`):
   - Slot 1 (primary): reused across sequential transactions within the turn.
   - Slot 2 (secondary): opened only when Slot 1 is actively inside an open transaction and a
     nested independent transaction is required.
   - Same-thread 3rd+ nested same-scope transaction when both physical slots are active: multiplexed
     over Slot 2 via PostgreSQL `SAVEPOINT` (`SAVEPOINT` / `RELEASE SAVEPOINT` / `ROLLBACK TO SAVEPOINT`),
     preserving RLS `SET LOCAL` authority and failing closed on incompatible isolation levels.
   - Cross-thread overflow or incompatible `usage_profile` when both slots are busy: raises
     `SessionCapExceeded` (never silently opens a 3rd physical connection).
3. Zero idle connection pinning during slow LLM/HTTP I/O: `release_idle()` returns idle physical
   connections to the underlying pool before network waits.
4. Poisoned/non-IDLE connection eviction: any physical connection that closes or fails to return
   to `TransactionStatus.IDLE` is closed immediately and never reused.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
import re
import threading
from typing import Any

from psycopg.pq import TransactionStatus

from .composition import CompositionUnavailable

DEFAULT_MAX_TURN_CONNECTIONS: int = 2
_READ_COMMITTED_SET_RE = re.compile(
    r'^\s*SET\s+(?:LOCAL\s+)?TRANSACTION\s+ISOLATION\s+LEVEL\s+READ\s+COMMITTED\s*;?\s*$',
    re.IGNORECASE,
)
_OTHER_ISOLATION_SET_RE = re.compile(
    r'^\s*SET\s+(?:LOCAL\s+)?TRANSACTION\s+ISOLATION\s+LEVEL\b',
    re.IGNORECASE,
)


class SessionCapExceeded(CompositionUnavailable):
    """Raised fail-closed if a single turn would exceed its hard physical DB connection cap."""


def session_reuse_enabled(environ=None) -> bool:
    """CJ_WORKER_DB_SESSION_REUSE=1 (default off): enable <=2 physical DB connection reuse per turn."""
    source = os.environ if environ is None else environ
    value = source.get('CJ_WORKER_DB_SESSION_REUSE', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit_worker_db_session_reuse_0_or_1_required')
    return value == '1'


@dataclass
class TurnSessionStats:
    """Observable counters proving single-turn peak physical DB connections <= 2."""

    physical_opens: int = 0
    active_physical: int = 0
    peak_physical: int = 0
    logical_checkouts: int = 0
    reused_checkouts: int = 0
    savepoint_checkouts: int = 0
    idle_releases: int = 0
    evictions: int = 0


def _is_idle(conn: Any) -> bool:
    if getattr(conn, 'closed', False):
        return False
    info = getattr(conn, 'info', None)
    if info is None:
        return True
    status = getattr(info, 'transaction_status', TransactionStatus.IDLE)
    return status == TransactionStatus.IDLE


class _Slot:
    __slots__ = ('conn', 'usage_profile', 'in_use', 'owner_thread', 'savepoint_depth')

    def __init__(self, conn: Any, usage_profile: Any) -> None:
        self.conn = conn
        self.usage_profile = usage_profile
        self.in_use = True
        self.owner_thread = threading.get_ident()
        self.savepoint_depth = 0


class _SavepointCursor:
    """Cursor wrapper inside a nested SAVEPOINT that skips redundant READ COMMITTED SET calls."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def execute(self, query: Any, params: Any = None, *args: Any, **kwargs: Any) -> Any:
        if isinstance(query, str):
            if _READ_COMMITTED_SET_RE.match(query):
                return self
            if _OTHER_ISOLATION_SET_RE.match(query):
                raise CompositionUnavailable('incompatible_isolation_level_inside_savepoint')
        if params is None and not args and not kwargs:
            return self._inner.execute(query)
        return self._inner.execute(query, params, *args, **kwargs)

    def __enter__(self) -> '_SavepointCursor':
        self._inner.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return self._inner.__exit__(exc_type, exc, tb)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _SavepointTransaction:
    """Nested PostgreSQL SAVEPOINT context manager on an active same-scope slot."""

    def __init__(self, conn: Any, name: str) -> None:
        self._conn = conn
        self._name = name

    def __enter__(self) -> '_SavepointTransaction':
        self._conn.execute(f'SAVEPOINT {self._name}')
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if exc_type is not None:
            try:
                self._conn.execute(f'ROLLBACK TO SAVEPOINT {self._name}')
                self._conn.execute(f'RELEASE SAVEPOINT {self._name}')
            except BaseException:
                pass
            return False
        self._conn.execute(f'RELEASE SAVEPOINT {self._name}')
        return False


class _SavepointScopedHandle:
    """Logical connection handle backed by a SAVEPOINT on an already-active same-scope slot."""

    def __init__(self, lease: 'TurnDatabaseLease', slot: _Slot, sp_name: str) -> None:
        self._lease = lease
        self._slot = slot
        self._sp_name = sp_name
        self._closed = False
        self._entered_savepoint = False

    def _ensure_savepoint(self) -> None:
        if not self._entered_savepoint:
            self._slot.conn.execute(f'SAVEPOINT {self._sp_name}')
            self._entered_savepoint = True

    @property
    def closed(self) -> bool:
        return self._closed or bool(getattr(self._slot.conn, 'closed', False))

    @property
    def _scope(self) -> str:
        return self._lease.scope

    def cursor(self, *args: Any, **kwargs: Any) -> _SavepointCursor:
        self._ensure_savepoint()
        return _SavepointCursor(self._slot.conn.cursor(*args, **kwargs))

    def execute(self, query: Any, params: Any = None, *args: Any, **kwargs: Any) -> Any:
        self._ensure_savepoint()
        if isinstance(query, str):
            if _READ_COMMITTED_SET_RE.match(query):
                return self._slot.conn.cursor()
            if _OTHER_ISOLATION_SET_RE.match(query):
                raise CompositionUnavailable('incompatible_isolation_level_inside_savepoint')
        if params is None and not args and not kwargs:
            return self._slot.conn.execute(query)
        return self._slot.conn.execute(query, params, *args, **kwargs)

    def bind_scope(self, cursor: Any) -> None:
        raw = getattr(cursor, '_inner', cursor)
        bind = getattr(self._slot.conn, 'bind_scope', None)
        if callable(bind):
            bind(raw)

    def transaction(self) -> _SavepointTransaction:
        self._ensure_savepoint()
        return _SavepointTransaction(self._slot.conn, f'{self._sp_name}_tx')

    def commit(self) -> None:
        if self._entered_savepoint:
            self._slot.conn.execute(f'RELEASE SAVEPOINT {self._sp_name}')
            self._entered_savepoint = False

    def rollback(self) -> None:
        if self._entered_savepoint:
            self._slot.conn.execute(f'ROLLBACK TO SAVEPOINT {self._sp_name}')
            self._slot.conn.execute(f'RELEASE SAVEPOINT {self._sp_name}')
            self._entered_savepoint = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._entered_savepoint:
                self._slot.conn.execute(f'RELEASE SAVEPOINT {self._sp_name}')
                self._entered_savepoint = False
        finally:
            self._lease._release_savepoint(self._slot)

    def __enter__(self) -> '_SavepointScopedHandle':
        self._ensure_savepoint()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._closed:
            return False
        self._closed = True
        try:
            if self._entered_savepoint:
                if exc_type is not None:
                    try:
                        self._slot.conn.execute(f'ROLLBACK TO SAVEPOINT {self._sp_name}')
                        self._slot.conn.execute(f'RELEASE SAVEPOINT {self._sp_name}')
                    except BaseException:
                        pass
                else:
                    self._slot.conn.execute(f'RELEASE SAVEPOINT {self._sp_name}')
                self._entered_savepoint = False
        finally:
            self._lease._release_savepoint(self._slot)
        return False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._slot.conn, name)


class _LeasedScopedHandle:
    """Logical connection handle that returns its physical slot to idle instead of closing it."""

    def __init__(self, lease: 'TurnDatabaseLease', slot: _Slot) -> None:
        self._lease = lease
        self._slot = slot
        self._released = False

    @property
    def closed(self) -> bool:
        return self._released or bool(getattr(self._slot.conn, 'closed', False))

    @property
    def _scope(self) -> str:
        return self._lease.scope

    def _finish(self, *, failed: bool) -> None:
        if self._released:
            return
        self._released = True
        self._lease._release_slot(self._slot, failed=failed)

    def close(self) -> None:
        self._finish(failed=False)

    def __enter__(self) -> '_LeasedScopedHandle':
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self._finish(failed=exc_type is not None)
        return False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._slot.conn, name)


class TurnDatabaseLease:
    """Single-turn, single-scope DB session multiplexer capping peak physical connections at <= 2."""

    def __init__(
        self,
        database: Any,
        scope: str,
        *,
        max_connections: int = DEFAULT_MAX_TURN_CONNECTIONS,
        allow_savepoint: bool = True,
    ) -> None:
        if type(scope) is not str or not scope.strip():
            raise CompositionUnavailable('verified single scope required for turn session lease')
        if type(max_connections) is not int or not 1 <= max_connections <= DEFAULT_MAX_TURN_CONNECTIONS:
            raise CompositionUnavailable(
                f'turn session max_connections must be integer 1..{DEFAULT_MAX_TURN_CONNECTIONS}'
            )
        self._database = database
        self.scope = scope
        self.max_connections = max_connections
        self._allow_savepoint = bool(allow_savepoint)
        self._lock = threading.RLock()
        self._slots: list[_Slot] = []
        self._sp_counter = 0
        self._closed = False
        self.stats = TurnSessionStats()

    def _require_scope(self, scope: str) -> None:
        if scope != self.scope:
            raise CompositionUnavailable('cross_scope_session_reuse_forbidden')

    def _evict_slot(self, slot: _Slot) -> None:
        if slot in self._slots:
            self._slots.remove(slot)
            self.stats.active_physical = max(0, self.stats.active_physical - 1)
            self.stats.evictions += 1
        try:
            slot.conn.close()
        except BaseException:
            pass

    def _release_slot(self, slot: _Slot, *, failed: bool) -> None:
        with self._lock:
            conn = slot.conn
            if not getattr(conn, 'closed', False):
                try:
                    if failed:
                        if hasattr(conn, 'rollback'):
                            conn.rollback()
                    elif not _is_idle(conn):
                        if hasattr(conn, 'commit'):
                            conn.commit()
                except BaseException:
                    self._evict_slot(slot)
                    return
            if self._closed or not _is_idle(conn):
                self._evict_slot(slot)
                return
            slot.in_use = False
            slot.owner_thread = None

    def _release_savepoint(self, slot: _Slot) -> None:
        with self._lock:
            slot.savepoint_depth = max(0, slot.savepoint_depth - 1)

    def connect(self, scope: str, *, usage_profile: Any = None, dedicated: bool = False) -> Any:
        self._require_scope(scope)
        tid = threading.get_ident()
        with self._lock:
            if self._closed:
                raise CompositionUnavailable('turn_session_lease_closed')
            self.stats.logical_checkouts += 1

            # 1. Reuse an idle healthy slot matching usage_profile (unless dedicated requested).
            if not dedicated:
                for slot in list(self._slots):
                    if slot.in_use:
                        continue
                    if not _is_idle(slot.conn):
                        self._evict_slot(slot)
                        continue
                    if slot.usage_profile == usage_profile:
                        slot.in_use = True
                        slot.owner_thread = tid
                        self.stats.reused_checkouts += 1
                        return _LeasedScopedHandle(self, slot)

            # 2. If at cap and an idle slot exists with another usage_profile, evict it to keep cap <= 2.
            if len(self._slots) >= self.max_connections:
                idle_other = next((s for s in self._slots if not s.in_use), None)
                if idle_other is not None:
                    self._evict_slot(idle_other)

            # 3. Open a fresh physical slot if strictly below max_connections (<= 2).
            if len(self._slots) < self.max_connections:
                kwargs: dict[str, Any] = {}
                if usage_profile is not None:
                    kwargs['usage_profile'] = usage_profile
                if dedicated:
                    kwargs['dedicated'] = True
                raw_conn = self._database.connect(scope, **kwargs)
                slot = _Slot(raw_conn, usage_profile)
                self._slots.append(slot)
                self.stats.physical_opens += 1
                self.stats.active_physical += 1
                if self.stats.active_physical > self.stats.peak_physical:
                    self.stats.peak_physical = self.stats.active_physical
                return _LeasedScopedHandle(self, slot)

            # 4. Both physical slots are active: multiplex same-thread nested same-scope checkout via SAVEPOINT.
            if self._allow_savepoint and not dedicated:
                # Prefer the secondary slot (index -1) so Slot 0's outer RUN tx stays clean.
                candidate = next(
                    (
                        s for s in reversed(self._slots)
                        if s.in_use and s.owner_thread == tid and s.usage_profile == usage_profile
                        and not getattr(s.conn, 'closed', False)
                    ),
                    None,
                )
                if candidate is not None:
                    self._sp_counter += 1
                    candidate.savepoint_depth += 1
                    self.stats.savepoint_checkouts += 1
                    return _SavepointScopedHandle(self, candidate, f'cj_turn_sp_{self._sp_counter}')

            raise SessionCapExceeded(
                f'single_turn_db_connection_cap_exceeded max={self.max_connections}'
            )

    def release_idle(self) -> int:
        """Close all idle physical slots back to the underlying pool (call before slow LLM/HTTP I/O)."""
        released = 0
        with self._lock:
            for slot in list(self._slots):
                if not slot.in_use:
                    self._slots.remove(slot)
                    self.stats.active_physical = max(0, self.stats.active_physical - 1)
                    released += 1
                    try:
                        slot.conn.close()
                    except BaseException:
                        pass
            if released:
                self.stats.idle_releases += released
        return released

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for slot in list(self._slots):
                self._slots.remove(slot)
                try:
                    slot.conn.close()
                except BaseException:
                    pass
            self.stats.active_physical = 0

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
            raw = connection._slot.conn if isinstance(connection, _LeasedScopedHandle) else connection
            with self._database.scoped_cursor(scope, connection=raw) as cursor:
                yield cursor
            return
        with self.connect(scope) as conn:
            with conn.cursor() as cursor:
                if hasattr(conn, 'bind_scope'):
                    conn.bind_scope(cursor)
                yield cursor

    @contextmanager
    def execution_transaction(self, scope: str, binding: Any = None, *, connection: Any = None):
        self._require_scope(scope)
        if connection is not None:
            raw = connection._slot.conn if isinstance(connection, _LeasedScopedHandle) else connection
            with self._database.execution_transaction(scope, binding, connection=raw) as tx:
                yield tx
            return
        with self.connect(scope) as conn:
            raw = conn._slot.conn if isinstance(conn, _LeasedScopedHandle) else None
            if raw is not None and _is_idle(raw) and hasattr(self._database, 'execution_transaction'):
                with self._database.execution_transaction(scope, binding, connection=raw) as tx:
                    yield tx
            else:
                # Fallback when executing inside a savepoint handle or lightweight test double.
                with conn.transaction():
                    with conn.cursor() as cur:
                        if hasattr(conn, 'bind_scope'):
                            conn.bind_scope(cur)
                        yield _MinimalTx(cur)

    def require_execution(self, scope: str, binding: Any = None, *, connection: Any = None) -> None:
        with self.execution_transaction(scope, binding, connection=connection):
            pass

    def message_repository(self, scope: str) -> Any:
        self._require_scope(scope)
        repo = self._database.message_repository(scope)
        repo.connect = lambda: self.connect(scope)
        return repo

    def run_repository(self, scope: str, *, usage_profile: Any = None, connect_worker: Any = None) -> Any:
        self._require_scope(scope)
        repo = self._database.run_repository(scope, usage_profile=usage_profile, connect_worker=connect_worker)
        repo.connect = (
            (lambda: self.connect(scope))
            if usage_profile is None
            else (lambda: self.connect(scope, usage_profile=usage_profile))
        )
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
        with self.connect(self.scope) as handle:
            raw = handle._slot.conn if isinstance(handle, _LeasedScopedHandle) else handle

            def transaction():
                if getattr(raw, 'closed', False):
                    return repository.transaction()
                if not _is_idle(raw):
                    return repository.transaction()
                return repository.transaction(
                    borrowed_connection=raw,
                    validate_connection=getattr(self._database, '_check_execution_connection', None),
                )

            yield transaction

    def __getattr__(self, name: str) -> Any:
        return getattr(self._database, name)


class _MinimalTx:
    __slots__ = ('cur',)

    def __init__(self, cur: Any) -> None:
        self.cur = cur
