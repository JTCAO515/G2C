"""PostgreSQL 17.11 storage adapter & v4 turn engine for G2C Build 109 Phase 1 Integration.

Bridges all three Phase 1 pillars directly onto physical tables created by migrations `0082..0084`:
- **Phase 1-A (`0082..0084`)**:
  `public.cj_dialogue_episode`, `public.cj_focus_frame`, `public.cj_decision_slot`,
  `public.cj_turn_binding`, `public.cj_turn_event`, `public.cj_v4_revoked_root`,
  `public.cj_v4_payload_registry`, `public.cj_v4_restore_fence_pin`.
- **Phase 1-B (`lio_v4/lock_barrier.py`, `dispatch_permit.py`, `privacy_split.py`)**:
  - `PgAccountLockBarrier`: locks guaranteed-present `cj_message_scope` first (never empty-row
    `FOR SHARE` on `cj_memory_scope`), preserves SQL `NULL != 0` (`IS NOT DISTINCT FROM`, #12).
  - `AccountDispatchPermitGate` + `SnapshotFenceVerifier`: short-lived per-account writer-preferring
    dispatch permits across all 6 outbound channels; never holds DB transaction locks while waiting (#11).
  - `MixedPrivacyCommandSplitter` + `execute_privacy_revocation_plan`: pre-model split -> single short
    transaction writing `cj_v4_revoked_root` + bumping `cj_memory_scope.epoch` -> clean `ResidualIntent`
    bound to the new epoch (#08/#09/#11/#28).
- **Phase 1-C (`lio_v4_turns.py` + `lio_v4_geo.py`)**:
  - Implements the complete turn engine interface mounted by `/v2/turns`, `/v2/turns/{turn_id}/events`,
    and `/v2/turns/{turn_id}/snapshot`.
  - Enforces non-superuser `cj_m1_runtime` least privilege, double-GUC (`cj.message_scope` +
    `trip_scope_for` derived `cj.trip_scope`) transaction-local scope binding, `FORCE RLS`,
    `RESTRICTIVE` `account_retired`, and zero dirty state across pooled connection reuse (#22).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
import copy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any
import uuid

import psycopg
from psycopg import Error as PsycopgError
from psycopg.pq import TransactionStatus

from ..lio_v4_turns import (
    ALL_EVENT_TYPES,
    TERMINAL_EVENT_TYPES,
    USEFUL_EVENT_TYPES,
    CursorExpiredError,
    DispatchBlockedError,
    FocusFrameRecord,
    FocusRevisionConflictError,
    PermitTimeoutError,
    RequestIdConflictError,
    ScopeRequiredError,
    ServiceGateClosedError,
    StoredTurnEvent,
    TerminalStateViolationError,
    TurnAccessDeniedError,
    TurnBindingRecord,
    TurnCreateRequest,
    TurnCreateResponse,
    TurnEventType,
    TurnEventsReplayResponse,
    TurnSnapshotResponse,
    TurnStatus,
    TurnTimingBreakdown,
    TurnWireEvent,
    _epochs_equal,
    compute_request_mac,
)
from .dispatch_permit import (
    MAX_PROVENANCE_SCAN,
    AccountDispatchPermitGate,
    AlreadyDispatchedBoundary,
    CommittedReceipt,
    CurrentAccountFenceState,
    DispatchChannel,
    DispatchDeniedError,
    DispatchPermitTimeoutError,
    DispatchSnapshot,
    ExtractEnqueueRef,
    ProjectedCommittedReceipt,
    ProvenanceClosure,
    ReceiptDisplayField,
    SharedPermitLease,
    _assert_no_db_locks_held,
    project_committed_receipt_for_outbound,
)
from .lock_barrier import (
    BarrierUnavailableError,
    LockMode,
    MemoryEpochState,
    PgAccountLockBarrier,
    epochs_match,
    release_connection_locks,
    validate_scope,
)
from .privacy_split import (
    MixedPrivacyCommandSplitter,
    MixedSplitResult,
    PrivacyRevocationPlan,
    RevocationActionKind,
    RevocationExecutionResult,
    TargetMatchInventory,
    execute_privacy_revocation_plan,
)

# Deterministic namespace for mapping non-UUID opaque handles onto PG uuid columns.
G2C_V4_UUID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'https://go2china.space/ns/v4-focus-first')

_V4_TOKEN_64_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$')
_V4_TOKEN_128_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
_JOURNEY_ID_RE = re.compile(r'^j-[0-9a-f]{32}$')
_PG_MAX_ROOT_ARRAY_LEN = 1024

_RECEIPT_AUTHORITATIVE_KEYS = (
    'action_id',
    'outcome',
    'journey_id',
    'journey_version',
    'basis_id',
    'committed_at',
)

_MODE_TO_EPISODE_KIND: dict[str, str] = {
    'preview': 'explore',
    'compare': 'explore',
    'clarify': 'explore',
    'append': 'plan',
    'replace': 'plan',
    'edit': 'plan',
    'inspect': 'object',
    'help': 'help',
}


def v4_trip_scope_for(message_scope: str) -> str:
    """Derive the canonical 41-char `cj.trip_scope` matching `public.cj_v4_trip_scope_for(text)`."""
    validate_scope(message_scope, field_name='message_scope')
    return 't' + sha256(message_scope.encode('utf-8')).hexdigest()[:40]


def coerce_v4_uuid(value: str | uuid.UUID) -> uuid.UUID:
    """Preserve canonical UUID strings verbatim; deterministically map opaque non-UUID handles via UUID5."""
    if isinstance(value, uuid.UUID):
        return value
    if not isinstance(value, str) or not value.strip():
        raise ValueError('non-empty UUID or opaque identifier string required')
    raw = value.strip()
    try:
        return uuid.UUID(raw)
    except ValueError:
        return uuid.uuid5(G2C_V4_UUID_NAMESPACE, raw)


def _parse_strict_uuid(value: str) -> uuid.UUID | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return uuid.UUID(value.strip())
    except ValueError:
        return None


def _coerce_root_uuids(root_ids: Iterable[str | uuid.UUID]) -> tuple[list[uuid.UUID], bool]:
    """Convert root identifiers to a deduplicated 1-D list of UUIDs; flag overflow > MAX_PROVENANCE_SCAN."""
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    overflow = False
    for raw in root_ids:
        uid = coerce_v4_uuid(raw)
        if uid in seen:
            continue
        seen.add(uid)
        if len(out) >= MAX_PROVENANCE_SCAN:
            overflow = True
            if len(out) >= _PG_MAX_ROOT_ARRAY_LEN:
                break
        out.append(uid)
    return out, overflow


def _canonical_json_bytes(payload: Mapping[str, Any]) -> tuple[bytes, str]:
    raw = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    if not 1 <= len(raw) <= 262144:
        raise ValueError('v4 payload bytes must be between 1 and 262144 bytes')
    return raw, sha256(raw).hexdigest()


def _default_mono_ms() -> float:
    return time.monotonic_ns() / 1_000_000.0


def _reset_pooled_connection(conn: psycopg.Connection[Any]) -> None:
    """Ensure pooled runtime connections return IDLE with zero session GUC leakage."""
    release_connection_locks(conn)
    if conn.closed:
        return
    if conn.info.transaction_status != TransactionStatus.IDLE:
        conn.rollback()
    # Belt-and-suspenders: transaction-local GUCs already vanish on commit/rollback;
    # ensure autocommit remains False and no session-level custom GUC lingers.
    if conn.autocommit:
        conn.autocommit = False


@dataclass(frozen=True)
class DecisionSlotInput:
    """Immutable slot specification written to `cj_v4_payload_registry` + `cj_decision_slot`."""

    ordinal: int
    payload: Mapping[str, Any]
    item_root_ids: Iterable[str | uuid.UUID] = ()
    rank_root_ids: Iterable[str | uuid.UUID] = ()
    provenance_complete: bool = True
    item_ref: str | uuid.UUID | None = None

    def __post_init__(self) -> None:
        if type(self.ordinal) is not int or self.ordinal < 1:
            raise ValueError('decision slot ordinal must be int >= 1')
        if type(self.provenance_complete) is not bool:
            raise ValueError('provenance_complete must be bool')


@dataclass(frozen=True)
class DecisionSlotView:
    """Fence-projected read view of a `cj_decision_slot` row (preserves original ordinal on tombstones)."""

    scope: str
    list_id: str
    ordinal: int
    item_ref: str
    visible: bool
    tombstone: bool
    provenance_complete: bool
    item_root_ids: tuple[str, ...]
    rank_root_ids: tuple[str, ...]
    payload: dict[str, Any] | None
    created_at: str
    expires_at: str


@dataclass
class _TurnProcessOverlay:
    """Non-authoritative process-local monotonic timing & cursor-window overlay."""

    accepted_mono_ms: float
    client_sent_mono_ms: float | None = None
    t_useful_ms: float | None = None
    t_text_ms: float | None = None
    t_model_ms: float | None = None
    t_complete_ms: float | None = None
    t_save_ms: float | None = None
    segments: dict[str, float] | None = None
    min_retained_seq: int = 1
    force_cursor_expired: bool = False


class PgV4TurnStore:
    """Real PG 17.11 storage adapter & turn engine running strictly as `cj_m1_runtime`.

    Security & concurrency invariants:
    1. Every DB connection is verified to run as non-superuser, non-BYPASSRLS `cj_m1_runtime`.
    2. Every transaction starts in `READ COMMITTED`, asserts both `cj.message_scope` and
       `cj.trip_scope` are unbound on checkout (rejecting dirty pooled connections), and binds
       both GUCs transaction-locally (`is_local=true`).
    3. Account memory-epoch reads/writes go strictly through `PgAccountLockBarrier` (locking
       `cj_message_scope` first, never empty-row `FOR SHARE` on `cj_memory_scope`, preserving
       SQL `NULL != 0`).
    4. All outbound dispatches, event writes/replays, and privacy revocations coordinate through
       the shared per-account `AccountDispatchPermitGate` (never holding DB locks while waiting).
    """

    def __init__(
        self,
        *,
        pool: Any = None,
        connect_fn: Callable[[], psycopg.Connection[Any]] | None = None,
        database: Any = None,
        mac_key: bytes | None = None,
        permit_gate: AccountDispatchPermitGate | None = None,
        lock_barrier: PgAccountLockBarrier | None = None,
        splitter: MixedPrivacyCommandSplitter | None = None,
        expected_registry_sha256: str | None = None,
        auto_provision_scopes: bool = False,
        default_episode_ttl: timedelta = timedelta(hours=24),
        default_frame_ttl: timedelta = timedelta(hours=24),
        default_cursor_ttl: timedelta = timedelta(hours=2),
        default_payload_ttl: timedelta = timedelta(hours=24),
        mono_clock_ms: Callable[[], float] = _default_mono_ms,
    ) -> None:
        """Initialize the PG17 v4 store with a host-owned runtime connection source.

        Connections MUST be injected from a host-owned `pool` (e.g. `psycopg_pool.ConnectionPool`
        running as `cj_m1_runtime`), `database` (e.g. `LocalDatabase` / `SupabaseTestDatabase`
        exposing `_open_runtime_connection`), or `connect_fn` — never opened ad-hoc here so
        connection pooling and worker noting-cursor instrumentation stay host-controlled.
        """
        sources = sum(1 for s in (pool, connect_fn, database) if s is not None)
        if sources != 1:
            raise ValueError('provide exactly one of pool, connect_fn, or database')
        self._mac_key = mac_key if mac_key is not None else secrets.token_bytes(32)
        if not isinstance(self._mac_key, bytes) or len(self._mac_key) < 32:
            raise ValueError('mac_key must be bytes of length >= 32')

        self._permit_gate = permit_gate if permit_gate is not None else AccountDispatchPermitGate()
        self._lock_barrier = lock_barrier if lock_barrier is not None else PgAccountLockBarrier()
        self._splitter = splitter if splitter is not None else MixedPrivacyCommandSplitter()
        self._expected_registry_sha256 = expected_registry_sha256
        self._auto_provision_scopes = bool(auto_provision_scopes)
        self._default_episode_ttl = default_episode_ttl
        self._default_frame_ttl = default_frame_ttl
        self._default_cursor_ttl = default_cursor_ttl
        self._default_payload_ttl = default_payload_ttl
        self._mono_ms = mono_clock_ms

        self._pool: Any = None
        self._connect_fn: Callable[[], psycopg.Connection[Any]] | None = None

        if pool is not None:
            self._pool = pool
        elif database is not None:
            open_fn = getattr(database, '_open_runtime_connection', None)
            if not callable(open_fn):
                raise ValueError('database must expose _open_runtime_connection()')

            def _open_from_db() -> psycopg.Connection[Any]:
                conn = open_fn()
                if conn.autocommit:
                    conn.autocommit = False
                return conn

            self._connect_fn = _open_from_db
        else:
            self._connect_fn = connect_fn

        self._meta_lock = threading.Lock()
        self._overlays: dict[tuple[str, str], _TurnProcessOverlay] = {}
        self._redact_tokens_by_scope: dict[str, set[str]] = {}

    @property
    def permit_gate(self) -> AccountDispatchPermitGate:
        return self._permit_gate

    @property
    def lock_barrier(self) -> PgAccountLockBarrier:
        return self._lock_barrier

    @property
    def splitter(self) -> MixedPrivacyCommandSplitter:
        return self._splitter

    @property
    def expected_registry_sha256(self) -> str | None:
        return self._expected_registry_sha256

    def set_expected_registry_sha256(self, digest: str | None) -> None:
        self._expected_registry_sha256 = digest

    def close(self) -> None:
        return None

    def __enter__(self) -> PgV4TurnStore:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Low-Level Connection Pool & Double-GUC Transaction Hygiene (#22)
    # ------------------------------------------------------------------

    @contextmanager
    def _checkout_connection(self) -> Iterator[psycopg.Connection[Any]]:
        if self._pool is not None:
            with self._pool.connection() as conn:
                yield conn
            return
        assert self._connect_fn is not None
        conn = self._connect_fn()
        try:
            yield conn
        finally:
            release_connection_locks(conn)
            if not conn.closed:
                if conn.info.transaction_status != TransactionStatus.IDLE:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                conn.close()

    def _verify_clean_runtime_connection(self, cur: psycopg.Cursor[Any], conn: psycopg.Connection[Any]) -> None:
        row = cur.execute(
            "SELECT current_user, r.rolsuper, r.rolbypassrls, "
            "nullif(pg_catalog.current_setting('cj.message_scope', true), ''), "
            "nullif(pg_catalog.current_setting('cj.trip_scope', true), '') "
            "FROM pg_catalog.pg_roles r WHERE r.rolname = current_user"
        ).fetchone()
        if row is None or row[0] != 'cj_m1_runtime' or row[1] is not False or row[2] is not False:
            conn.close()
            raise ScopeRequiredError('v4 store requires least-privilege non-superuser cj_m1_runtime role')
        if row[3] is not None or row[4] is not None:
            conn.close()
            raise ScopeRequiredError('dirty pooled connection already has bound tenant scope')

    @contextmanager
    def _scoped_tx(
        self,
        message_scope: str,
        *,
        read_only: bool = False,
        check_restore_pin: bool = True,
    ) -> Iterator[tuple[psycopg.Connection[Any], psycopg.Cursor[Any], str, str]]:
        """Open a READ COMMITTED transaction bound strictly with double GUCs for `message_scope`."""
        try:
            validate_scope(message_scope, field_name='message_scope')
        except ValueError as exc:
            raise ScopeRequiredError(str(exc)) from exc
        trip_scope = v4_trip_scope_for(message_scope)

        with self._checkout_connection() as conn:
            if conn.closed:
                raise ScopeRequiredError('runtime database connection closed')
            if conn.autocommit:
                conn.autocommit = False
            if conn.info.transaction_status != TransactionStatus.IDLE:
                conn.rollback()
            try:
                with conn.cursor() as cur:
                    if read_only:
                        cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')
                    else:
                        cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    self._verify_clean_runtime_connection(cur, conn)
                    cur.execute(
                        "SELECT pg_catalog.set_config('cj.message_scope', %s, true), "
                        "pg_catalog.set_config('cj.trip_scope', %s, true)",
                        (message_scope, trip_scope),
                    )
                    if check_restore_pin and self._expected_registry_sha256 is not None:
                        ready = cur.execute(
                            'SELECT public.cj_v4_restore_fence_ready(%s, 84)',
                            (self._expected_registry_sha256,),
                        ).fetchone()
                        if ready != (True,):
                            raise ServiceGateClosedError(
                                'service fail-closed: restore fence or pin reconciliation pending'
                            )
                    yield conn, cur, message_scope, trip_scope
                conn.commit()
            except BaseException:
                if not conn.closed and conn.info.transaction_status != TransactionStatus.IDLE:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                raise
            finally:
                release_connection_locks(conn)

    @contextmanager
    def _shared_gate(self, message_scope: str, *, timeout_seconds: float | None = None) -> Iterator[None]:
        """Acquire a short-lived shared permit on `AccountDispatchPermitGate` (never with DB locks held)."""
        _assert_no_db_locks_held()
        timeout = self._permit_gate._resolve_timeout(timeout_seconds)
        slot = self._permit_gate._slot(message_scope)
        try:
            slot.acquire_shared_sync(timeout)
        except DispatchPermitTimeoutError as exc:
            raise PermitTimeoutError(str(exc)) from exc
        try:
            yield
        finally:
            slot.release_shared()

    # ------------------------------------------------------------------
    # Restore Fence Pin & Account Scope Helpers (#12, #22, #23)
    # ------------------------------------------------------------------

    def check_restore_fence_ready(self, expected_registry_sha256: str | None = None) -> bool:
        """Query `public.cj_v4_restore_fence_ready(...)` as `cj_m1_runtime` (Case #23)."""
        digest = expected_registry_sha256 if expected_registry_sha256 is not None else self._expected_registry_sha256
        if not digest:
            return False
        with self._checkout_connection() as conn:
            if conn.autocommit:
                conn.autocommit = False
            try:
                with conn.cursor() as cur:
                    cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')
                    self._verify_clean_runtime_connection(cur, conn)
                    row = cur.execute('SELECT public.cj_v4_restore_fence_ready(%s, 84)', (digest,)).fetchone()
                    return row == (True,)
            finally:
                conn.rollback()
                release_connection_locks(conn)

    def ensure_account_scopes(self, message_scope: str) -> str:
        """Idempotently ensure `cj_message_scope` & `cj_trip_scope` exist without touching `cj_memory_scope`."""
        with self._scoped_tx(message_scope, read_only=False, check_restore_pin=False) as (_conn, cur, msg_sc, trip_sc):
            try:
                cur.execute(
                    'INSERT INTO public.cj_message_scope(scope) VALUES (%s) ON CONFLICT (scope) DO NOTHING',
                    (msg_sc,),
                )
                cur.execute(
                    'INSERT INTO public.cj_trip_scope(scope) VALUES (%s) ON CONFLICT (scope) DO NOTHING',
                    (trip_sc,),
                )
            except PsycopgError as exc:
                if exc.sqlstate == '42501':
                    raise TurnAccessDeniedError('account scope retired or unavailable') from exc
                raise
            return trip_sc

    def read_memory_epoch(
        self,
        message_scope: str,
        *,
        ensure_message_scope: bool = False,
        on_barrier_held: Callable[[MemoryEpochState], None] | None = None,
    ) -> MemoryEpochState:
        """Read `cj_memory_scope` via `PgAccountLockBarrier` (locks `cj_message_scope FOR KEY SHARE`, NULL != 0)."""
        with self._scoped_tx(message_scope, read_only=False, check_restore_pin=False) as (_conn, cur, msg_sc, _trip_sc):
            try:
                with self._lock_barrier.read_memory_epoch(
                    cur,
                    msg_sc,
                    barrier_mode=LockMode.FOR_KEY_SHARE,
                    ensure_message_scope=ensure_message_scope or self._auto_provision_scopes,
                ) as state:
                    if on_barrier_held is not None:
                        on_barrier_held(state)
                    return state
            except BarrierUnavailableError as exc:
                if exc.code == 'message_scope_missing':
                    return MemoryEpochState.uninitialized()
                raise

    def ensure_memory_scope(
        self,
        message_scope: str,
        *,
        initial_epoch: int = 1,
        ensure_message_scope: bool = False,
        on_barrier_held: Callable[[MemoryEpochState], None] | None = None,
    ) -> MemoryEpochState:
        """Initialize `cj_memory_scope` under `cj_message_scope FOR UPDATE` barrier (Case #12)."""
        with self._scoped_tx(message_scope, read_only=False, check_restore_pin=False) as (_conn, cur, msg_sc, _trip_sc):
            with self._lock_barrier.ensure_memory_scope(
                cur,
                msg_sc,
                initial_epoch=initial_epoch,
                ensure_message_scope=ensure_message_scope or self._auto_provision_scopes,
            ) as state:
                if on_barrier_held is not None:
                    on_barrier_held(state)
                return state

    def fetch_current_fence_state(
        self,
        message_scope: str,
        *,
        principal_id: str | None = None,
        consent_state: str = 'granted',
        check_roots: Iterable[str | uuid.UUID] = (),
    ) -> CurrentAccountFenceState:
        """Fetch fresh authoritative fence state in a short PG tx (releases DB locks before return)."""
        eff_principal = principal_id or message_scope
        candidate_uuids, _ = _coerce_root_uuids(check_roots)
        with self._scoped_tx(message_scope, read_only=False, check_restore_pin=False) as (_conn, cur, msg_sc, trip_sc):
            active_row = cur.execute('SELECT public.cj_account_scope_current(%s)', (trip_sc,)).fetchone()
            account_active = active_row == (True,)
            restore_ok = True
            if self._expected_registry_sha256 is not None:
                ready_row = cur.execute(
                    'SELECT public.cj_v4_restore_fence_ready(%s, 84)',
                    (self._expected_registry_sha256,),
                ).fetchone()
                restore_ok = ready_row == (True,)

            if account_active:
                try:
                    with self._lock_barrier.read_memory_epoch(
                        cur,
                        msg_sc,
                        barrier_mode=LockMode.FOR_KEY_SHARE,
                        ensure_message_scope=False,
                    ) as epoch_state:
                        mem_state = epoch_state
                except BarrierUnavailableError as exc:
                    if exc.code == 'message_scope_missing':
                        mem_state = MemoryEpochState.uninitialized()
                    else:
                        raise
                revoked_rows = cur.execute(
                    'SELECT root_id::text FROM public.cj_v4_revoked_root WHERE scope = %s',
                    (trip_sc,),
                ).fetchall()
                denied_set = {r[0] for r in revoked_rows}
                # Also detect any candidate root fenced in 0044 cj_memory_erasure_fence!
                if candidate_uuids:
                    scope_digest = sha256(msg_sc.encode('utf-8')).hexdigest()
                    hash_to_root = {sha256(str(u).encode('utf-8')).hexdigest(): str(u) for u in candidate_uuids}
                    fenced_rows = cur.execute(
                        "SELECT reference_sha256 FROM public.cj_memory_erasure_fence "
                        " WHERE scope_digest = %s "
                        "   AND kind IN ('item', 'source', 'operation', 'message', 'decision') "
                        "   AND reference_sha256 = ANY(%s::text[])",
                        (scope_digest, list(hash_to_root.keys())),
                    ).fetchall()
                    for (ref_sha,) in fenced_rows:
                        matched_root = hash_to_root.get(ref_sha)
                        if matched_root is not None:
                            denied_set.add(matched_root)
                denied_roots = frozenset(denied_set)
                fence_epoch = len(denied_roots) + (mem_state.epoch or 0)
            else:
                mem_state = MemoryEpochState.uninitialized()
                denied_roots = frozenset()
                fence_epoch = 0

        # Transaction is committed & DB locks are released here before returning!
        return CurrentAccountFenceState(
            account_scope=message_scope,
            principal_id=eff_principal,
            memory_epoch_state=mem_state,
            consent_state=consent_state,
            denied_root_ids=denied_roots,
            fence_epoch=fence_epoch,
            account_active=account_active,
            erasure_fence_complete=restore_ok,
        )

    # ------------------------------------------------------------------
    # Outbound Dispatch Permit Integration (All 6 Channels, #11/#19/#28)
    # ------------------------------------------------------------------

    @contextmanager
    def shared_dispatch_permit(
        self,
        message_scope: str,
        channel: DispatchChannel,
        *,
        snapshot: DispatchSnapshot,
        consent_state: str = 'granted',
        timeout_seconds: float | None = None,
    ) -> Iterator[SharedPermitLease]:
        """Acquire a short-lived shared permit re-verifying fresh PG17 fence/epoch/root closures."""
        normalized_prov = ProvenanceClosure(
            item_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in snapshot.provenance.item_root_ids),
            rank_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in snapshot.provenance.rank_root_ids),
            provenance_complete=snapshot.provenance.provenance_complete,
            scanned_nodes=snapshot.provenance.scanned_nodes,
            max_scan=snapshot.provenance.max_scan,
        )
        normalized_snap = DispatchSnapshot(
            dispatch_id=snapshot.dispatch_id,
            account_scope=snapshot.account_scope,
            principal_id=snapshot.principal_id,
            memory_epoch=snapshot.memory_epoch,
            provenance=normalized_prov,
            fence_epoch=snapshot.fence_epoch,
            requires_consent=snapshot.requires_consent,
            external_target=snapshot.external_target,
        )
        with self._permit_gate.shared_permit(
            message_scope,
            channel,
            snapshot=normalized_snap,
            fetch_current_state=lambda: self.fetch_current_fence_state(
                message_scope,
                principal_id=snapshot.principal_id,
                consent_state=consent_state,
                check_roots=normalized_prov.item_root_ids | normalized_prov.rank_root_ids,
            ),
            timeout_seconds=timeout_seconds,
        ) as lease:
            yield lease

    def enqueue_memory_extraction(
        self,
        ref: ExtractEnqueueRef,
        *,
        snapshot: DispatchSnapshot,
        enqueue_fn: Callable[[ExtractEnqueueRef], Any],
        consent_state: str = 'granted',
        timeout_seconds: float | None = None,
    ) -> Any:
        """Gate async `memory.extract` enqueue with handle-only `ExtractEnqueueRef` + fresh PG17 fence."""
        normalized_ref = ExtractEnqueueRef(
            account_scope=ref.account_scope,
            run_id=ref.run_id,
            message_id=ref.message_id,
            source_handle=str(coerce_v4_uuid(ref.source_handle)),
            source_version=ref.source_version,
            memory_epoch=ref.memory_epoch,
            fence_epoch=ref.fence_epoch,
            item_root_ids=tuple(str(coerce_v4_uuid(r)) for r in ref.item_root_ids),
        )
        normalized_prov = ProvenanceClosure(
            item_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in snapshot.provenance.item_root_ids),
            rank_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in snapshot.provenance.rank_root_ids),
            provenance_complete=snapshot.provenance.provenance_complete,
            scanned_nodes=snapshot.provenance.scanned_nodes,
            max_scan=snapshot.provenance.max_scan,
        )
        normalized_snap = DispatchSnapshot(
            dispatch_id=snapshot.dispatch_id,
            account_scope=snapshot.account_scope,
            principal_id=snapshot.principal_id,
            memory_epoch=snapshot.memory_epoch,
            provenance=normalized_prov,
            fence_epoch=snapshot.fence_epoch,
            requires_consent=snapshot.requires_consent,
            external_target=snapshot.external_target,
        )
        return self._permit_gate.enqueue_extraction(
            normalized_ref,
            snapshot=normalized_snap,
            fetch_current_state=lambda: self.fetch_current_fence_state(
                ref.account_scope,
                principal_id=snapshot.principal_id,
                consent_state=consent_state,
                check_roots=(
                    normalized_prov.item_root_ids
                    | normalized_prov.rank_root_ids
                    | {normalized_ref.source_handle}
                ),
            ),
            enqueue_fn=enqueue_fn,
            timeout_seconds=timeout_seconds,
        )

    def dispatch_committed_receipt(
        self,
        message_scope: str,
        principal_id: str,
        channel: DispatchChannel,
        receipt: CommittedReceipt,
        *,
        redact_tokens: Iterable[str] = (),
        placeholder: str = '[已按隐私设置隐藏]',
        timeout_seconds: float | None = None,
    ) -> ProjectedCommittedReceipt:
        """Emit/replay a committed `SAVED` receipt under fresh PG17 fence without denying `SAVED` (#28)."""
        normalized_fields = tuple(
            ReceiptDisplayField(
                key=f.key,
                text=f.text,
                provenance=ProvenanceClosure(
                    item_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in f.provenance.item_root_ids),
                    rank_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in f.provenance.rank_root_ids),
                    provenance_complete=f.provenance.provenance_complete,
                    scanned_nodes=f.provenance.scanned_nodes,
                    max_scan=f.provenance.max_scan,
                ),
                redacted_fallback=f.redacted_fallback,
            )
            for f in receipt.display_fields
        )
        normalized_receipt = CommittedReceipt(
            action_id=receipt.action_id,
            status=receipt.status,
            trip_version=receipt.trip_version,
            basis_id=receipt.basis_id,
            display_fields=normalized_fields,
            snapshot_memory_epoch=receipt.snapshot_memory_epoch,
        )
        with self._meta_lock:
            scope_tokens = set(self._redact_tokens_by_scope.get(message_scope, ()))
        combined_tokens = tuple(scope_tokens | set(redact_tokens))
        return self._permit_gate.dispatch_committed_receipt(
            message_scope,
            principal_id,
            channel,
            normalized_receipt,
            fetch_current_state=lambda: self.fetch_current_fence_state(
                message_scope,
                principal_id=principal_id,
            ),
            redact_tokens=combined_tokens,
            placeholder=placeholder,
            timeout_seconds=timeout_seconds,
        )

    # ------------------------------------------------------------------
    # Mixed Privacy Command Split & Atomic Revocation (#08/#09/#11/#28)
    # ------------------------------------------------------------------

    def revoke_roots(
        self,
        message_scope: str,
        root_ids: Iterable[str | uuid.UUID],
        *,
        reason: str = 'memory_erasure',
        operation_ref: str | None = None,
        bump_epoch: bool = True,
        redact_tokens: Iterable[str] = (),
        target_dispatch_ids: Iterable[str] = (),
    ) -> tuple[MemoryEpochState, AlreadyDispatchedBoundary]:
        """Atomically install `cj_v4_revoked_root` + bump `cj_memory_scope.epoch` under exclusive permit."""
        if reason not in ('memory_erasure', 'stop_source', 'consent_withdrawn', 'account_erasure', 'menu_invalidated'):
            raise ValueError(f'invalid revocation reason: {reason!r}')
        root_uuids, _ = _coerce_root_uuids(root_ids)
        root_strs = frozenset(str(u) for u in root_uuids)
        if redact_tokens:
            with self._meta_lock:
                self._redact_tokens_by_scope.setdefault(message_scope, set()).update(redact_tokens)

        with self._permit_gate.exclusive_permit(message_scope, reason=reason) as excl:
            boundary = excl.assess_already_dispatched(
                revoked_root_ids=root_strs,
                target_dispatch_ids=target_dispatch_ids,
            )
            with self._scoped_tx(message_scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
                if bump_epoch:
                    with self._lock_barrier.bump_memory_epoch(
                        cur,
                        msg_sc,
                        initialize_if_missing=True,
                        ensure_message_scope=self._auto_provision_scopes,
                    ) as epoch_state:
                        for uid in root_uuids:
                            cur.execute(
                                'INSERT INTO public.cj_v4_revoked_root('
                                'scope, root_id, reason, revoked_epoch, operation_ref'
                                ') VALUES (%s, %s, %s, %s, %s) ON CONFLICT (scope, root_id) DO NOTHING',
                                (trip_sc, uid, reason, epoch_state.epoch, operation_ref),
                            )
                        return epoch_state, boundary
                else:
                    with self._lock_barrier.read_memory_epoch(
                        cur,
                        msg_sc,
                        barrier_mode=LockMode.FOR_UPDATE,
                        ensure_message_scope=self._auto_provision_scopes,
                    ) as epoch_state:
                        for uid in root_uuids:
                            cur.execute(
                                'INSERT INTO public.cj_v4_revoked_root('
                                'scope, root_id, reason, revoked_epoch, operation_ref'
                                ') VALUES (%s, %s, %s, %s, %s) ON CONFLICT (scope, root_id) DO NOTHING',
                                (trip_sc, uid, reason, epoch_state.epoch, operation_ref),
                            )
                        return epoch_state, boundary

    def execute_mixed_privacy_turn(
        self,
        message_scope: str,
        text: str,
        *,
        turn_id: str,
        locale: str | None = None,
        inventory: TargetMatchInventory | None = None,
        untrusted_ocr_text: str | None = None,
        journey_id: str | None = None,
        day_iso: str | None = None,
        target_dispatch_ids: Iterable[str] = (),
    ) -> tuple[MixedSplitResult, RevocationExecutionResult | None]:
        """Pre-model split of mixed privacy command -> single short PG tx revocation + epoch bump."""
        split_result = self._splitter.split(
            text,
            account_scope=message_scope,
            turn_id=turn_id,
            locale=locale,
            inventory=inventory,
            untrusted_ocr_text=untrusted_ocr_text,
            journey_id=journey_id,
            day_iso=day_iso,
        )
        if not split_result.has_privacy_command or split_result.revocation_plan is None:
            return split_result, None

        plan = split_result.revocation_plan
        if plan.redact_tokens:
            with self._meta_lock:
                self._redact_tokens_by_scope.setdefault(message_scope, set()).update(plan.redact_tokens)

        @contextmanager
        def _tx_factory() -> Iterator[psycopg.Cursor[Any]]:
            with self._scoped_tx(message_scope, read_only=False) as (_conn, cur, _msg_sc, _trip_sc):
                yield cur

        trip_scope = v4_trip_scope_for(message_scope)

        def _install_in_tx(
            cur: psycopg.Cursor[Any],
            rev_plan: PrivacyRevocationPlan,
            new_epoch_state: MemoryEpochState,
        ) -> int:
            for action in rev_plan.actions:
                pg_reason = (
                    'memory_erasure'
                    if action.action_kind in (RevocationActionKind.ERASE_MEMORY_ITEM, RevocationActionKind.ERASE_ALL_MEMORY)
                    else 'stop_source'
                )
                for raw_root in action.denied_root_ids:
                    uid = coerce_v4_uuid(raw_root)
                    cur.execute(
                        'INSERT INTO public.cj_v4_revoked_root('
                        'scope, root_id, reason, revoked_epoch, operation_ref'
                        ') VALUES (%s, %s, %s, %s, %s) ON CONFLICT (scope, root_id) DO NOTHING',
                        (trip_scope, uid, pg_reason, new_epoch_state.epoch, action.cleanup_intent_id),
                    )
            count_row = cur.execute(
                'SELECT count(*)::integer FROM public.cj_v4_revoked_root WHERE scope = %s',
                (trip_scope,),
            ).fetchone()
            return (count_row[0] if count_row else 0) + (new_epoch_state.epoch or 0)

        exec_result = execute_privacy_revocation_plan(
            plan,
            residual_intent=split_result.residual_intent,
            permit_gate=self._permit_gate,
            lock_barrier=self._lock_barrier,
            tx_factory=_tx_factory,
            install_prohibition_in_tx=_install_in_tx,
            ensure_message_scope=self._auto_provision_scopes,
            target_dispatch_ids=target_dispatch_ids,
        )
        return split_result, exec_result

    # ------------------------------------------------------------------
    # Immutable Decision Slots (`cj_decision_slot` + GIN + Fail-Closed)
    # ------------------------------------------------------------------

    def put_decision_slots(
        self,
        message_scope: str,
        list_id: str | uuid.UUID,
        slots: Iterable[DecisionSlotInput],
        *,
        ttl: timedelta | None = None,
    ) -> list[DecisionSlotView]:
        """Persist immutable rendered decision slots + authoritative payloads in one transaction."""
        list_uuid = coerce_v4_uuid(list_id)
        eff_ttl = ttl if ttl is not None else self._default_payload_ttl
        slot_list = list(slots)
        if not slot_list:
            return []

        with self._scoped_tx(message_scope, read_only=False) as (_conn, cur, _msg_sc, trip_sc):
            created_views: list[DecisionSlotView] = []
            for slot in slot_list:
                item_uuid = coerce_v4_uuid(slot.item_ref) if slot.item_ref is not None else uuid.uuid4()
                item_roots, item_ovf = _coerce_root_uuids(slot.item_root_ids)
                rank_roots, rank_ovf = _coerce_root_uuids(slot.rank_root_ids)
                complete = bool(
                    slot.provenance_complete
                    and not item_ovf
                    and not rank_ovf
                    and (len(item_roots) + len(rank_roots) <= MAX_PROVENANCE_SCAN)
                )
                payload_bytes, payload_sha = _canonical_json_bytes(slot.payload)
                try:
                    cur.execute(
                        'INSERT INTO public.cj_v4_payload_registry('
                        'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                        'provenance_complete, payload_bytes, payload_sha256, expires_at'
                        ") VALUES (%s, %s, 'slot_item', %s, %s, %s, %s, %s, pg_catalog.clock_timestamp() + %s)",
                        (trip_sc, item_uuid, item_roots, rank_roots, complete, payload_bytes, payload_sha, eff_ttl),
                    )
                    row = cur.execute(
                        'INSERT INTO public.cj_decision_slot('
                        'scope, list_id, ordinal, item_ref, item_root_ids, rank_root_ids, '
                        'provenance_complete, expires_at'
                        ') VALUES (%s, %s, %s, %s, %s, %s, %s, pg_catalog.clock_timestamp() + %s) '
                        'RETURNING created_at, expires_at',
                        (trip_sc, list_uuid, slot.ordinal, item_uuid, item_roots, rank_roots, complete, eff_ttl),
                    ).fetchone()
                except PsycopgError as exc:
                    if exc.sqlstate == '42501':
                        raise DispatchBlockedError('decision slot write blocked by revocation or account fence') from exc
                    raise
                assert row is not None
                created_views.append(
                    DecisionSlotView(
                        scope=trip_sc,
                        list_id=str(list_uuid),
                        ordinal=slot.ordinal,
                        item_ref=str(item_uuid),
                        visible=complete,
                        tombstone=not complete,
                        provenance_complete=complete,
                        item_root_ids=tuple(str(u) for u in item_roots),
                        rank_root_ids=tuple(str(u) for u in rank_roots),
                        payload=copy.deepcopy(dict(slot.payload)) if complete else None,
                        created_at=row[0].isoformat(),
                        expires_at=row[1].isoformat(),
                    )
                )
            return created_views

    def list_decision_slots(
        self,
        message_scope: str,
        list_id: str | uuid.UUID,
        *,
        extra_denied_roots: Iterable[str | uuid.UUID] = (),
    ) -> list[DecisionSlotView]:
        """Read decision slots with PG fail-closed visibility & tombstones (never renumbering ordinals)."""
        list_uuid = coerce_v4_uuid(list_id)
        extra_uuids, _ = _coerce_root_uuids(extra_denied_roots)
        with self._shared_gate(message_scope):
            with self._scoped_tx(message_scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
                rows = cur.execute(
                    'SELECT s.ordinal, s.item_ref, s.item_root_ids, s.rank_root_ids, '
                    '       s.provenance_complete, s.created_at, s.expires_at, '
                    '       (s.expires_at > pg_catalog.clock_timestamp()) AS not_expired, '
                    '       public.cj_v4_slot_visible(s.scope, s.item_root_ids, s.rank_root_ids, s.provenance_complete) AS slot_vis, '
                    '       public.cj_v4_payload_visible(s.scope, s.item_ref) AS payload_vis, '
                    '       (NOT (s.item_root_ids && %s::uuid[]) AND NOT (s.rank_root_ids && %s::uuid[])) AS extra_ok, '
                    '       p.payload_bytes '
                    '  FROM public.cj_decision_slot s '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (s.scope, s.item_ref) '
                    ' WHERE s.scope = %s AND s.list_id = %s '
                    ' ORDER BY s.ordinal ASC',
                    (extra_uuids, extra_uuids, trip_sc, list_uuid),
                ).fetchall()

        views: list[DecisionSlotView] = []
        for (
            ordinal,
            item_ref,
            item_roots,
            rank_roots,
            prov_complete,
            created_at,
            expires_at,
            not_expired,
            slot_vis,
            payload_vis,
            extra_ok,
            payload_bytes,
        ) in rows:
            is_visible = bool(not_expired and slot_vis and payload_vis and extra_ok and payload_bytes is not None)
            decoded = json.loads(bytes(payload_bytes).decode('utf-8')) if is_visible else None
            views.append(
                DecisionSlotView(
                    scope=trip_sc,
                    list_id=str(list_uuid),
                    ordinal=ordinal,
                    item_ref=str(item_ref),
                    visible=is_visible,
                    tombstone=not is_visible,
                    provenance_complete=bool(prov_complete),
                    item_root_ids=tuple(str(u) for u in (item_roots or ())),
                    rank_root_ids=tuple(str(u) for u in (rank_roots or ())),
                    payload=decoded,
                    created_at=created_at.isoformat(),
                    expires_at=expires_at.isoformat(),
                )
            )
        return views

    def get_decision_slot(
        self,
        message_scope: str,
        list_id: str | uuid.UUID,
        ordinal: int,
        *,
        extra_denied_roots: Iterable[str | uuid.UUID] = (),
    ) -> DecisionSlotView | None:
        """Resolve one slot strictly by its immutable original ordinal (never shifts ordinal 2 -> 1)."""
        for slot in self.list_decision_slots(message_scope, list_id, extra_denied_roots=extra_denied_roots):
            if slot.ordinal == ordinal:
                return slot
        return None

    def find_slots_referencing_roots(
        self,
        message_scope: str,
        root_ids: Iterable[str | uuid.UUID],
    ) -> list[tuple[str, int]]:
        """Reverse GIN lookup of all `(list_id, ordinal)` slots referencing any root in `item` or `rank` closures."""
        root_uuids, _ = _coerce_root_uuids(root_ids)
        if not root_uuids:
            return []
        with self._scoped_tx(message_scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
            rows = cur.execute(
                'SELECT list_id::text, ordinal FROM public.cj_decision_slot '
                ' WHERE scope = %s AND (item_root_ids && %s::uuid[] OR rank_root_ids && %s::uuid[]) '
                ' ORDER BY list_id, ordinal',
                (trip_sc, root_uuids, root_uuids),
            ).fetchall()
            return [(r[0], r[1]) for r in rows]

    # ------------------------------------------------------------------
    # `/v2/turns` Engine Interface (100% compatible with create_v2_turns_router)
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_pg_turn_request(req: TurnCreateRequest) -> None:
        if not _V4_TOKEN_128_RE.fullmatch(req.request_id):
            raise ValueError('request_id must match ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
        if not _V4_TOKEN_64_RE.fullmatch(req.view.device_alias):
            raise ValueError('view.device_alias must match ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$')
        if not _V4_TOKEN_64_RE.fullmatch(req.view.view_id):
            raise ValueError('view.view_id must match ^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$')
        if req.view.revision < 1:
            raise FocusRevisionConflictError('view.revision must be >= 1 for PG v4 focus frame')
        if req.journey_id is not None and not _JOURNEY_ID_RE.fullmatch(req.journey_id):
            raise ValueError('journey_id must match ^j-[0-9a-f]{32}$')
        refs = {k: v for k, v in req.focus_refs.model_dump(by_alias=True).items() if v is not None}
        for key, val in refs.items():
            if not _V4_TOKEN_128_RE.fullmatch(val):
                raise ValueError(f'focus_refs.{key} must be an opaque token matching ^[A-Za-z0-9][A-Za-z0-9_.:-]{{0,127}}$')

    def _get_or_init_overlay(
        self,
        trip_scope: str,
        turn_id: str,
        *,
        accepted_mono_ms: float | None = None,
        client_sent_mono_ms: float | None = None,
    ) -> _TurnProcessOverlay:
        key = (trip_scope, turn_id)
        with self._meta_lock:
            ov = self._overlays.get(key)
            if ov is None:
                ov = _TurnProcessOverlay(
                    accepted_mono_ms=self._mono_ms() if accepted_mono_ms is None else accepted_mono_ms,
                    client_sent_mono_ms=client_sent_mono_ms,
                    segments={},
                )
                self._overlays[key] = ov
            return ov

    def _build_timing_from_db(
        self,
        trip_scope: str,
        turn_id: str,
        binding_created_at: datetime,
        event_rows: list[tuple[Any, ...]],
    ) -> tuple[TurnTimingBreakdown, TurnStatus, bool, int]:
        with self._meta_lock:
            ov = self._overlays.get((trip_scope, turn_id))
            accepted_mono = ov.accepted_mono_ms if ov is not None else 0.0
            client_sent = ov.client_sent_mono_ms if ov is not None else None
            t_model_ms = ov.t_model_ms if ov is not None else None
            segments = dict(ov.segments or {}) if ov is not None else {}

        status: TurnStatus = 'accepted'
        terminal = False
        last_seq = 0
        status_count = 0
        verified_block_count = 0
        t_useful_ms: float | None = ov.t_useful_ms if ov is not None else None
        t_text_ms: float | None = ov.t_text_ms if ov is not None else None
        t_complete_ms: float | None = ov.t_complete_ms if ov is not None else None
        t_save_ms: float | None = ov.t_save_ms if ov is not None else None

        for row in event_rows:
            seq, ev_type, payload_ref, ev_created_at, prov_complete, payload_bytes, _erased_at, payload_vis = row[:8]
            payload_not_expired = row[8] if len(row) > 8 else True
            last_seq = seq
            elapsed_db = max(0.0, (ev_created_at - binding_created_at).total_seconds() * 1000.0)
            if ev_type == 'status':
                if not terminal:
                    status = 'running'
                status_count += 1
            elif ev_type in USEFUL_EVENT_TYPES:
                if not terminal:
                    status = 'running'
                is_useful = bool(
                    payload_ref is not None
                    and payload_bytes is not None
                    and prov_complete is True
                    and payload_not_expired is True
                    and (payload_vis is True or ev_type == 'receipt')
                )
                if is_useful:
                    if ev_type == 'verified_block':
                        verified_block_count += 1
                    if t_useful_ms is None:
                        t_useful_ms = elapsed_db
                    if t_text_ms is None and ev_type in ('verified_block', 'proposal'):
                        t_text_ms = elapsed_db
                    if ev_type == 'receipt' and t_save_ms is None:
                        t_save_ms = elapsed_db
            elif ev_type in TERMINAL_EVENT_TYPES:
                terminal = True
                status = 'completed' if ev_type == 'end' else 'stopped'
                if t_complete_ms is None:
                    t_complete_ms = elapsed_db

        timing = TurnTimingBreakdown(
            accepted_mono_ms=accepted_mono,
            client_sent_mono_ms=client_sent,
            t_useful_ms=t_useful_ms,
            t_text_ms=t_text_ms,
            t_model_ms=t_model_ms,
            t_complete_ms=t_complete_ms,
            t_save_ms=t_save_ms,
            has_useful_output=t_useful_ms is not None,
            status_events_count=status_count,
            verified_block_count=verified_block_count,
            queue_wait_ms=segments.get('queue_wait_ms'),
            pg_ms=segments.get('pg_ms'),
            ledger_wait_ms=segments.get('ledger_wait_ms'),
            ledger_exec_ms=segments.get('ledger_exec_ms'),
            tool_ms=segments.get('tool_ms'),
            connect_ms=segments.get('connect_ms'),
            model_first_byte_ms=segments.get('model_first_byte_ms'),
            verify_ms=segments.get('verify_ms'),
            commit_ms=segments.get('commit_ms'),
            proxy_first_chunk_ms=segments.get('proxy_first_chunk_ms'),
            client_render_ms=segments.get('client_render_ms'),
        )
        return timing, status, terminal, last_seq

    def active_focus(self, scope: str, device_alias: str, view_id: str) -> FocusFrameRecord | None:
        with self._scoped_tx(scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
            row = cur.execute(
                'SELECT fid, eid, device_alias, view_id, revision, mode, memory_epoch, '
                '       legs_json, focus_refs_json, created_at '
                '  FROM public.cj_focus_frame '
                ' WHERE scope = %s AND device_alias = %s AND view_id = %s '
                ' ORDER BY revision DESC LIMIT 1',
                (trip_sc, device_alias, view_id),
            ).fetchone()
            if row is None:
                return None
            return FocusFrameRecord(
                scope=scope,
                fid=str(row[0]),
                eid=str(row[1]),
                device_alias=row[2],
                view_id=row[3],
                revision=row[4],
                mode=row[5],
                memory_epoch=row[6],
                legs=tuple((int(x['leg_no']), str(x['city_key'])) for x in (row[7] or ())),
                focus_refs=dict(row[8] or {}),
                created_at=row[9].isoformat(),
            )

    def get_binding(self, scope: str, turn_id: str) -> TurnBindingRecord:
        turn_uuid = _parse_strict_uuid(turn_id)
        if turn_uuid is None:
            raise TurnAccessDeniedError('turn unavailable')
        with self._scoped_tx(scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
            row = cur.execute(
                'SELECT b.turn_id, b.run_ref, b.request_id, b.request_mac, b.fid, b.created_at, '
                '       f.eid, f.device_alias, f.view_id, f.revision, f.memory_epoch, e.journey_id '
                '  FROM public.cj_turn_binding b '
                '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                '  JOIN public.cj_dialogue_episode e ON (e.scope, e.eid) = (f.scope, f.eid) '
                ' WHERE b.scope = %s AND b.turn_id = %s',
                (trip_sc, turn_uuid),
            ).fetchone()
            if row is None:
                raise TurnAccessDeniedError('turn unavailable')
            active_row = cur.execute(
                'SELECT revision FROM public.cj_focus_frame '
                ' WHERE scope = %s AND device_alias = %s AND view_id = %s '
                ' ORDER BY revision DESC LIMIT 1',
                (trip_sc, row[7], row[8]),
            ).fetchone()
            active_rev = active_row[0] if active_row is not None else row[9]
            return TurnBindingRecord(
                scope=scope,
                turn_id=str(row[0]),
                run_ref=row[1],
                request_id=row[2],
                request_mac=bytes(row[3]),
                episode_id=str(row[6]),
                journey_id=row[11],
                focus_frame_id=str(row[4]),
                focus_applied=(row[9] >= active_rev),
                routed_to_origin_task=(row[9] < active_rev),
                view_device_alias=row[7],
                view_id=row[8],
                view_revision=row[9],
                memory_epoch=row[10],
                locale='zh',
                created_at=row[5].isoformat(),
            )

    def create_turn(
        self,
        scope: str,
        req: TurnCreateRequest,
        *,
        cursor_ttl: timedelta | None = None,
    ) -> TurnCreateResponse:
        """Idempotently create or replay a PG-backed turn binding + immutable focus frame (#06/#12/#14/#22)."""
        self._validate_pg_turn_request(req)
        incoming_mac = compute_request_mac(self._mac_key, scope, req)
        eid_uuid = coerce_v4_uuid(req.episode_id)
        episode_kind = _MODE_TO_EPISODE_KIND[req.mode]
        legs_payload = [{'leg_no': leg.leg_no, 'city_key': leg.city_key} for leg in req.legs]
        refs_payload = {k: v for k, v in req.focus_refs.model_dump(by_alias=True).items() if v is not None}
        eff_cursor_ttl = cursor_ttl if cursor_ttl is not None else self._default_cursor_ttl
        now_mono = self._mono_ms()

        with self._scoped_tx(scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
            active_ok = cur.execute('SELECT public.cj_account_scope_current(%s)', (trip_sc,)).fetchone()
            if active_ok != (True,):
                raise TurnAccessDeniedError('account scope retired or unavailable')

            if self._auto_provision_scopes:
                cur.execute(
                    'INSERT INTO public.cj_message_scope(scope) VALUES (%s) ON CONFLICT (scope) DO NOTHING',
                    (msg_sc,),
                )
                cur.execute(
                    'INSERT INTO public.cj_trip_scope(scope) VALUES (%s) ON CONFLICT (scope) DO NOTHING',
                    (trip_sc,),
                )

            # Serialize concurrent same-(scope, request_id) calls so conflicting inputs leave zero orphans (#14).
            cur.execute(
                "SELECT pg_catalog.pg_advisory_xact_lock("
                "pg_catalog.hashtextextended('cj-v4-turn-req:' || %s || ':' || %s, 0))",
                (trip_sc, req.request_id),
            )

            existing = cur.execute(
                'SELECT b.turn_id, b.fid, b.request_id, b.request_mac, b.run_ref, b.created_at, '
                '       f.eid, f.device_alias, f.view_id, f.revision, f.memory_epoch '
                '  FROM public.cj_turn_binding b '
                '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                ' WHERE b.scope = %s AND b.request_id = %s',
                (trip_sc, req.request_id),
            ).fetchone()

            if existing is not None:
                if not hmac.compare_digest(bytes(existing[3]), incoming_mac):
                    raise RequestIdConflictError(
                        f'request_id {req.request_id!r} already bound to different input'
                    )
                ex_turn_id = str(existing[0])
                active_row = cur.execute(
                    'SELECT fid, revision FROM public.cj_focus_frame '
                    ' WHERE scope = %s AND device_alias = %s AND view_id = %s '
                    ' ORDER BY revision DESC LIMIT 1',
                    (trip_sc, existing[7], existing[8]),
                ).fetchone()
                active_fid = str(active_row[0]) if active_row is not None else str(existing[1])
                active_rev = active_row[1] if active_row is not None else existing[9]
                ev_rows = cur.execute(
                    'SELECT e.seq, e.event_type, e.payload_ref, e.created_at, '
                    '       p.provenance_complete, p.payload_bytes, p.erased_at, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END '
                    '  FROM public.cj_turn_event e '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) '
                    ' WHERE e.scope = %s AND e.turn_id = %s ORDER BY e.seq ASC',
                    (trip_sc, existing[0]),
                ).fetchall()
                timing, status, _term, _last_seq = self._build_timing_from_db(
                    trip_sc, ex_turn_id, existing[5], ev_rows
                )
                return TurnCreateResponse(
                    turn_id=ex_turn_id,
                    run_ref=existing[4],
                    request_id=existing[2],
                    episode_id=str(existing[6]),
                    idempotent_replay=True,
                    focus_frame_id=str(existing[1]),
                    focus_applied=(existing[9] >= active_rev),
                    routed_to_origin_task=(existing[9] < active_rev),
                    active_view_revision=active_rev,
                    active_focus_frame_id=active_fid,
                    status=status,
                    memory_epoch=existing[10],
                    timing=timing,
                )

            # New turn creation: explicitly verify referenced journey belongs to THIS scope even if eid exists!
            if req.journey_id is not None:
                j_row = cur.execute(
                    'SELECT 1 FROM public.cj_journey WHERE scope = %s AND journey_id = %s',
                    (trip_sc, req.journey_id),
                ).fetchone()
                if j_row is None:
                    raise TurnAccessDeniedError('referenced journey unavailable in current scope')
            try:
                cur.execute(
                    'INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) '
                    'VALUES (%s, %s, %s, %s, pg_catalog.clock_timestamp() + %s) '
                    'ON CONFLICT (scope, eid) DO NOTHING',
                    (trip_sc, eid_uuid, req.journey_id, episode_kind, self._default_episode_ttl),
                )
            except PsycopgError as exc:
                if exc.sqlstate in ('23503', '42501'):
                    raise TurnAccessDeniedError('referenced journey unavailable in current scope') from exc
                raise

            # Serialize per-view revision creation / active focus calculation (#06).
            cur.execute(
                "SELECT pg_catalog.pg_advisory_xact_lock("
                "pg_catalog.hashtextextended('cj-v4-view:' || %s || ':' || %s || ':' || %s, 0))",
                (trip_sc, req.view.device_alias, req.view.view_id),
            )
            existing_frame = cur.execute(
                'SELECT fid, eid, mode, memory_epoch, legs_json, focus_refs_json '
                '  FROM public.cj_focus_frame '
                ' WHERE scope = %s AND device_alias = %s AND view_id = %s AND revision = %s',
                (trip_sc, req.view.device_alias, req.view.view_id, req.view.revision),
            ).fetchone()
            if existing_frame is not None:
                if (
                    existing_frame[1] != eid_uuid
                    or existing_frame[2] != req.mode
                    or not _epochs_equal(existing_frame[3], req.memory_epoch)
                    or list(existing_frame[4] or ()) != legs_payload
                    or dict(existing_frame[5] or {}) != refs_payload
                ):
                    raise FocusRevisionConflictError(
                        f'immutable focus frame already exists for revision {req.view.revision}'
                    )
                fid_uuid = existing_frame[0]
            else:
                fid_uuid = uuid.uuid4()
                cur.execute(
                    'INSERT INTO public.cj_focus_frame('
                    'scope, fid, eid, device_alias, view_id, revision, mode, memory_epoch, '
                    'legs_json, focus_refs_json, expires_at'
                    ') VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, '
                    'pg_catalog.clock_timestamp() + %s)',
                    (
                        trip_sc,
                        fid_uuid,
                        eid_uuid,
                        req.view.device_alias,
                        req.view.view_id,
                        req.view.revision,
                        req.mode,
                        req.memory_epoch,  # None -> SQL NULL (never coerced to 0!)
                        json.dumps(legs_payload, separators=(',', ':')),
                        json.dumps(refs_payload, separators=(',', ':')),
                        self._default_frame_ttl,
                    ),
                )

            active_row = cur.execute(
                'SELECT fid, revision FROM public.cj_focus_frame '
                ' WHERE scope = %s AND device_alias = %s AND view_id = %s '
                ' ORDER BY revision DESC LIMIT 1',
                (trip_sc, req.view.device_alias, req.view.view_id),
            ).fetchone()
            assert active_row is not None
            active_fid = str(active_row[0])
            active_rev = active_row[1]
            focus_applied = req.view.revision >= active_rev
            routed_to_origin_task = req.view.revision < active_rev

            turn_uuid = uuid.uuid4()
            run_ref = f'run-{uuid.uuid4().hex}'
            cur.execute(
                'INSERT INTO public.cj_turn_binding('
                'scope, turn_id, fid, request_id, request_mac, run_ref, expires_at'
                ') VALUES (%s, %s, %s, %s, %s, %s, pg_catalog.clock_timestamp() + %s)',
                (trip_sc, turn_uuid, fid_uuid, req.request_id, incoming_mac, run_ref, eff_cursor_ttl),
            )

        turn_id_str = str(turn_uuid)
        ov = self._get_or_init_overlay(
            trip_sc,
            turn_id_str,
            accepted_mono_ms=now_mono,
            client_sent_mono_ms=req.client_sent_mono_ms,
        )
        timing = TurnTimingBreakdown(
            accepted_mono_ms=ov.accepted_mono_ms,
            client_sent_mono_ms=ov.client_sent_mono_ms,
        )
        return TurnCreateResponse(
            turn_id=turn_id_str,
            run_ref=run_ref,
            request_id=req.request_id,
            episode_id=str(eid_uuid),
            idempotent_replay=False,
            focus_frame_id=str(fid_uuid),
            focus_applied=focus_applied,
            routed_to_origin_task=routed_to_origin_task,
            active_view_revision=active_rev,
            active_focus_frame_id=active_fid,
            status='accepted',
            memory_epoch=req.memory_epoch,
            timing=timing,
        )

    def resolve_late_response(
        self,
        scope: str,
        *,
        turn_id: str,
        device_alias: str | None = None,
        view_id: str | None = None,
        response_revision: int | None = None,
    ) -> dict[str, Any]:
        """Authoritatively decide whether a response may update active focus using DB `cj_turn_binding` (#06)."""
        turn_uuid = _parse_strict_uuid(turn_id)
        if turn_uuid is None:
            raise TurnAccessDeniedError('turn unavailable')
        with self._scoped_tx(scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
            row = cur.execute(
                'SELECT b.fid, f.eid, f.device_alias, f.view_id, f.revision '
                '  FROM public.cj_turn_binding b '
                '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                ' WHERE b.scope = %s AND b.turn_id = %s',
                (trip_sc, turn_uuid),
            ).fetchone()
            if row is None:
                raise TurnAccessDeniedError('turn unavailable')
            b_fid, b_eid, b_dev, b_vid, b_rev = row
            if device_alias is not None and device_alias != b_dev:
                raise FocusRevisionConflictError('device_alias disagrees with authoritative turn binding')
            if view_id is not None and view_id != b_vid:
                raise FocusRevisionConflictError('view_id disagrees with authoritative turn binding')
            if response_revision is not None and (type(response_revision) is not int or response_revision != b_rev):
                raise FocusRevisionConflictError('response_revision disagrees with authoritative turn binding')

            active = cur.execute(
                'SELECT fid, revision, eid FROM public.cj_focus_frame '
                ' WHERE scope = %s AND device_alias = %s AND view_id = %s '
                ' ORDER BY revision DESC LIMIT 1',
                (trip_sc, b_dev, b_vid),
            ).fetchone()
            assert active is not None
            a_fid, a_rev, a_eid = active
            if b_rev < a_rev:
                return {
                    'focus_applied': False,
                    'routed_to_origin_task': True,
                    'origin_episode_id': str(b_eid),
                    'active_focus_frame_id': str(a_fid),
                    'active_revision': a_rev,
                    'active_episode_id': str(a_eid),
                }
            return {
                'focus_applied': True,
                'routed_to_origin_task': False,
                'origin_episode_id': str(b_eid),
                'active_focus_frame_id': str(a_fid),
                'active_revision': a_rev,
                'active_episode_id': str(a_eid),
            }

    def record_timing_segments(
        self,
        scope: str,
        turn_id: str,
        *,
        t_model_ms: float | None = None,
        t_save_ms: float | None = None,
        segments: Mapping[str, float] | None = None,
    ) -> TurnTimingBreakdown:
        # Verify turn ownership in PG first (cross-tenant fails 404).
        binding = self.get_binding(scope, turn_id)
        trip_sc = v4_trip_scope_for(scope)
        ov = self._get_or_init_overlay(trip_sc, binding.turn_id)
        with self._meta_lock:
            if t_model_ms is not None:
                ov.t_model_ms = float(t_model_ms)
            if t_save_ms is not None:
                ov.t_save_ms = float(t_save_ms)
            if segments:
                if ov.segments is None:
                    ov.segments = {}
                for k, v in segments.items():
                    ov.segments[k] = float(v)
        snap = self.authorized_snapshot(scope, binding.turn_id)
        return snap.timing

    def append_event(
        self,
        scope: str,
        turn_id: str,
        event_type: TurnEventType,
        payload: Mapping[str, Any] | None = None,
        *,
        item_root_ids: Iterable[str | uuid.UUID] = (),
        rank_root_ids: Iterable[str | uuid.UUID] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        payload_ttl: timedelta | None = None,
    ) -> StoredTurnEvent:
        """Persist a contiguous `cj_turn_event` + optional `cj_v4_payload_registry` row under permit & fence."""
        if event_type not in ALL_EVENT_TYPES:
            raise ValueError(f'invalid event_type: {event_type!r}')
        turn_uuid = _parse_strict_uuid(turn_id)
        if turn_uuid is None:
            raise TurnAccessDeniedError('turn unavailable')

        item_uuids, item_ovf = _coerce_root_uuids(item_root_ids)
        rank_uuids, rank_ovf = _coerce_root_uuids(rank_root_ids)
        eff_complete = bool(
            provenance_complete
            and not item_ovf
            and not rank_ovf
            and (len(item_uuids) + len(rank_uuids) <= MAX_PROVENANCE_SCAN)
        )
        eff_payload_ttl = payload_ttl if payload_ttl is not None else self._default_payload_ttl

        with self._shared_gate(scope):
            with self._scoped_tx(scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
                binding_row = cur.execute(
                    'SELECT turn_id FROM public.cj_turn_binding WHERE scope = %s AND turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                if binding_row is None:
                    raise TurnAccessDeniedError('turn unavailable')

                # Observe authoritative memory_epoch via PgAccountLockBarrier (never empty-row FOR SHARE).
                try:
                    with self._lock_barrier.read_memory_epoch(
                        cur,
                        msg_sc,
                        barrier_mode=LockMode.FOR_KEY_SHARE,
                        ensure_message_scope=False,
                    ) as epoch_state:
                        observed_epoch = epoch_state.epoch
                except BarrierUnavailableError as exc:
                    if exc.code == 'message_scope_missing':
                        observed_epoch = None
                    else:
                        raise

                if require_epoch_match and not epochs_match(observed_epoch, expected_epoch):
                    raise DispatchBlockedError(
                        f'dispatch blocked: memory_epoch drifted ({expected_epoch!r} -> {observed_epoch!r})'
                    )

                vis_row = cur.execute(
                    'SELECT public.cj_v4_slot_visible(%s, %s::uuid[], %s::uuid[], %s)',
                    (trip_sc, item_uuids, rank_uuids, eff_complete),
                ).fetchone()
                fenced_now = vis_row != (True,)
                if require_epoch_match and fenced_now:
                    raise DispatchBlockedError('dispatch blocked by active privacy fence or incomplete provenance')

                # Acquire the same advisory lock key as 0082 cj_v4_turn_event_order to compute contiguous seq.
                cur.execute(
                    "SELECT pg_catalog.pg_advisory_xact_lock("
                    "pg_catalog.hashtextextended('cj-v4-turn-event:' || %s || ':' || %s, 0))",
                    (trip_sc, str(turn_uuid)),
                )
                agg = cur.execute(
                    "SELECT coalesce(max(seq), 0), coalesce(bool_or(event_type IN ('end', 'stop')), FALSE) "
                    '  FROM public.cj_turn_event WHERE scope = %s AND turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                assert agg is not None
                max_seq, has_terminal = int(agg[0]), bool(agg[1])
                if has_terminal:
                    raise TerminalStateViolationError(
                        f'turn {turn_id} already reached terminal state; cannot emit {event_type!r}'
                    )
                next_seq = max_seq + 1

                payload_ref_uuid: uuid.UUID | None = None
                if payload is not None:
                    payload_ref_uuid = uuid.uuid4()
                    payload_bytes, payload_sha = _canonical_json_bytes(payload)
                    try:
                        cur.execute(
                            'INSERT INTO public.cj_v4_payload_registry('
                            'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                            'provenance_complete, payload_bytes, payload_sha256, expires_at'
                            ") VALUES (%s, %s, 'turn_event', %s, %s, %s, %s, %s, pg_catalog.clock_timestamp() + %s)",
                            (
                                trip_sc,
                                payload_ref_uuid,
                                item_uuids,
                                rank_uuids,
                                eff_complete,
                                payload_bytes,
                                payload_sha,
                                eff_payload_ttl,
                            ),
                        )
                    except PsycopgError as exc:
                        if exc.sqlstate == '42501':
                            raise DispatchBlockedError(
                                'event payload write blocked by revoked root or 0044 erasure fence'
                            ) from exc
                        raise

                try:
                    ev_row = cur.execute(
                        'INSERT INTO public.cj_turn_event(scope, turn_id, seq, event_type, payload_ref) '
                        'VALUES (%s, %s, %s, %s, %s) RETURNING created_at',
                        (trip_sc, turn_uuid, next_seq, event_type, payload_ref_uuid),
                    ).fetchone()
                except PsycopgError as exc:
                    if exc.sqlstate in ('23505', '42501'):
                        raise TerminalStateViolationError(
                            f'turn {turn_id} rejected event {event_type!r} at seq={next_seq}'
                        ) from exc
                    raise
                assert ev_row is not None
                ev_created_at = ev_row[0]

        now_mono = self._mono_ms()
        ov = self._get_or_init_overlay(trip_sc, str(turn_uuid))
        elapsed = max(0.0, now_mono - ov.accepted_mono_ms)
        with self._meta_lock:
            if event_type in USEFUL_EVENT_TYPES and (not fenced_now) and (payload is not None):
                if ov.t_useful_ms is None:
                    ov.t_useful_ms = elapsed
                if ov.t_text_ms is None and event_type in ('verified_block', 'proposal'):
                    ov.t_text_ms = elapsed
                if event_type == 'receipt' and ov.t_save_ms is None:
                    ov.t_save_ms = elapsed
            elif event_type in TERMINAL_EVENT_TYPES:
                ov.t_complete_ms = elapsed

        return StoredTurnEvent(
            scope=scope,
            turn_id=str(turn_uuid),
            seq=next_seq,
            event_type=event_type,
            payload_ref=str(payload_ref_uuid) if payload_ref_uuid is not None else None,
            item_root_ids=frozenset(str(u) for u in item_uuids),
            rank_root_ids=frozenset(str(u) for u in rank_uuids),
            provenance_complete=eff_complete,
            created_mono_ms=now_mono,
            created_at=ev_created_at.isoformat(),
            source_memory_epoch=observed_epoch,
        )

    def emit_verified_plan_result(
        self,
        scope: str,
        turn_id: str,
        validation: Any,
        *,
        item_root_ids: Iterable[str | uuid.UUID] = (),
        rank_root_ids: Iterable[str | uuid.UUID] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        finalize: bool = True,
    ) -> list[StoredTurnEvent]:
        """Bridge whole-plan `VERIFY_BEFORE_EMIT` validation into PG-backed turn events (#24)."""
        emitted: list[StoredTurnEvent] = []
        if getattr(validation, 'verified', False) and getattr(validation, 'emittable_blocks', ()):
            for blk in validation.emittable_blocks:
                emitted.append(
                    self.append_event(
                        scope,
                        turn_id,
                        'verified_block',
                        dict(blk),
                        item_root_ids=item_root_ids,
                        rank_root_ids=rank_root_ids,
                        provenance_complete=provenance_complete,
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
            if finalize:
                emitted.append(
                    self.append_event(
                        scope,
                        turn_id,
                        'end',
                        {'outcome': 'verified'},
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
        else:
            codes = [getattr(v, 'code', 'VERIFICATION_FAILED') for v in getattr(validation, 'violations', ())]
            if finalize:
                emitted.append(
                    self.append_event(
                        scope,
                        turn_id,
                        'stop',
                        {
                            'outcome': 'verification_failed',
                            'verified': False,
                            'verified_block_count': 0,
                            'violation_codes': codes,
                        },
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
        return emitted

    def expire_cursor(
        self,
        scope: str,
        turn_id: str,
        *,
        new_min_retained_seq: int | None = None,
        force_expired: bool = False,
    ) -> None:
        """Advance retention window or mark cursor expired (triggers 410 Gone on old cursors)."""
        binding = self.get_binding(scope, turn_id)
        trip_sc = v4_trip_scope_for(scope)
        ov = self._get_or_init_overlay(trip_sc, binding.turn_id)
        with self._meta_lock:
            if new_min_retained_seq is not None:
                if type(new_min_retained_seq) is not int or new_min_retained_seq < 1:
                    raise ValueError('new_min_retained_seq must be int >= 1')
                ov.min_retained_seq = max(ov.min_retained_seq, new_min_retained_seq)
            if force_expired:
                ov.force_cursor_expired = True

    def _redact_committed_receipt_payload(
        self,
        scope: str,
        raw_payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Preserve authoritative `SAVED` status while redacting revoked display fields (Case #28)."""
        safe: dict[str, Any] = {}
        for key in _RECEIPT_AUTHORITATIVE_KEYS:
            if key in raw_payload:
                safe[key] = copy.deepcopy(raw_payload[key])
        safe['display_redacted'] = True
        safe['display_summary'] = '[redacted by privacy fence]'
        return safe

    def _project_db_event(
        self,
        scope: str,
        turn_id: str,
        row: tuple[Any, ...],
    ) -> TurnWireEvent:
        seq, ev_type, payload_ref, _created_at, prov_complete, payload_bytes, _erased_at, payload_vis = row[:8]
        payload_not_expired = row[8] if len(row) > 8 else True
        cursor = f'seq:{seq}'
        if payload_ref is None:
            return TurnWireEvent(
                turn_id=turn_id,
                seq=seq,
                event_type=ev_type,
                cursor=cursor,
                tombstone=False,
                redacted=False,
                payload=None,
            )

        if payload_vis is True and payload_not_expired is True and payload_bytes is not None:
            decoded = json.loads(bytes(payload_bytes).decode('utf-8'))
            return TurnWireEvent(
                turn_id=turn_id,
                seq=seq,
                event_type=ev_type,
                cursor=cursor,
                tombstone=False,
                redacted=False,
                payload=decoded,
            )

        # Case #28: committed receipt retains authoritative SAVED status while redacting revoked display fields.
        if ev_type == 'receipt' and prov_complete is True and payload_not_expired is True and payload_bytes is not None:
            decoded = json.loads(bytes(payload_bytes).decode('utf-8'))
            redacted = self._redact_committed_receipt_payload(scope, decoded)
            return TurnWireEvent(
                turn_id=turn_id,
                seq=seq,
                event_type=ev_type,
                cursor=cursor,
                tombstone=False,
                redacted=True,
                payload=redacted,
            )

        # Fail-closed empty tombstone (revoked root, 0044 erasure fence, incomplete provenance, erased/expired).
        return TurnWireEvent(
            turn_id=turn_id,
            seq=seq,
            event_type=ev_type,
            cursor=cursor,
            tombstone=True,
            redacted=False,
            payload=None,
        )

    def replay_events(
        self,
        scope: str,
        turn_id: str,
        *,
        after_seq: int = 0,
    ) -> TurnEventsReplayResponse:
        """Replay events with `seq > after_seq`, re-authorizing every payload through live PG17 fences."""
        if type(after_seq) is not int or after_seq < 0:
            raise ValueError('after_seq must be an integer >= 0')
        turn_uuid = _parse_strict_uuid(turn_id)
        if turn_uuid is None:
            raise TurnAccessDeniedError('turn unavailable')

        with self._shared_gate(scope):
            with self._scoped_tx(scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
                b_row = cur.execute(
                    'SELECT b.turn_id, b.created_at, b.expires_at, pg_catalog.clock_timestamp() AS db_now '
                    '  FROM public.cj_turn_binding b '
                    ' WHERE b.scope = %s AND b.turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                if b_row is None:
                    raise TurnAccessDeniedError('turn unavailable')

                turn_id_str = str(b_row[0])
                binding_created_at, binding_expires_at, db_now = b_row[1], b_row[2], b_row[3]
                with self._meta_lock:
                    ov = self._overlays.get((trip_sc, turn_id_str))
                    min_retained = ov.min_retained_seq if ov is not None else 1
                    force_expired = ov.force_cursor_expired if ov is not None else False

                if force_expired or binding_expires_at <= db_now:
                    raise CursorExpiredError(turn_id_str, after_seq, min_retained)
                if after_seq < min_retained - 1:
                    raise CursorExpiredError(turn_id_str, after_seq, min_retained)

                ev_rows = cur.execute(
                    'SELECT e.seq, e.event_type, e.payload_ref, e.created_at, '
                    '       p.provenance_complete, p.payload_bytes, p.erased_at, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE (p.expires_at > pg_catalog.clock_timestamp()) END '
                    '  FROM public.cj_turn_event e '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) '
                    ' WHERE e.scope = %s AND e.turn_id = %s '
                    ' ORDER BY e.seq ASC',
                    (trip_sc, turn_uuid),
                ).fetchall()

        timing, _status, terminal, last_seq = self._build_timing_from_db(
            trip_sc, turn_id_str, binding_created_at, ev_rows
        )
        wire_events = [
            self._project_db_event(scope, turn_id_str, row)
            for row in ev_rows
            if row[0] > after_seq
        ]
        return TurnEventsReplayResponse(
            turn_id=turn_id_str,
            after_seq=after_seq,
            last_seq=last_seq,
            terminal=terminal,
            events=wire_events,
            timing=timing,
        )

    def authorized_snapshot(
        self,
        scope: str,
        turn_id: str,
        *,
        action_id: str | None = None,
    ) -> TurnSnapshotResponse:
        """Return freshly fence-authorized snapshot for 410 recovery and `UNKNOWN` `action_id` reconciliation."""
        turn_uuid = _parse_strict_uuid(turn_id)
        if turn_uuid is None:
            raise TurnAccessDeniedError('turn unavailable')

        with self._shared_gate(scope):
            with self._scoped_tx(scope, read_only=True) as (_conn, cur, msg_sc, trip_sc):
                b_row = cur.execute(
                    'SELECT b.turn_id, b.run_ref, b.created_at, f.eid '
                    '  FROM public.cj_turn_binding b '
                    '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                    ' WHERE b.scope = %s AND b.turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                if b_row is None:
                    raise TurnAccessDeniedError('turn unavailable')

                turn_id_str, run_ref, binding_created_at, eid = str(b_row[0]), b_row[1], b_row[2], str(b_row[3])
                mem_row = cur.execute(
                    'SELECT epoch FROM public.cj_memory_scope WHERE scope = %s AND active',
                    (msg_sc,),
                ).fetchone()
                live_epoch = int(mem_row[0]) if mem_row is not None else None

                ev_rows = cur.execute(
                    'SELECT e.seq, e.event_type, e.payload_ref, e.created_at, '
                    '       p.provenance_complete, p.payload_bytes, p.erased_at, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE (p.expires_at > pg_catalog.clock_timestamp()) END '
                    '  FROM public.cj_turn_event e '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) '
                    ' WHERE e.scope = %s AND e.turn_id = %s '
                    ' ORDER BY e.seq ASC',
                    (trip_sc, turn_uuid),
                ).fetchall()

        with self._meta_lock:
            ov = self._overlays.get((trip_sc, turn_id_str))
            min_retained = ov.min_retained_seq if ov is not None else 1

        timing, status, terminal, last_seq = self._build_timing_from_db(
            trip_sc, turn_id_str, binding_created_at, ev_rows
        )
        wire_events = [
            self._project_db_event(scope, turn_id_str, row)
            for row in ev_rows
            if row[0] >= min_retained
        ]
        reconciliation = _reconcile_action_from_events(wire_events, action_id, terminal=terminal)
        return TurnSnapshotResponse(
            turn_id=turn_id_str,
            run_ref=run_ref,
            episode_id=eid,
            status=status,
            last_seq=last_seq,
            memory_epoch=live_epoch,
            events=wire_events,
            timing=timing,
            action_reconciliation=reconciliation,
        )


def _reconcile_action_from_events(
    events: list[TurnWireEvent],
    action_id: str | None,
    *,
    terminal: bool,
) -> dict[str, Any] | None:
    if not action_id:
        return None
    for ev in reversed(events):
        if ev.event_type == 'receipt' and ev.payload is not None and ev.payload.get('action_id') == action_id:
            return {
                'action_id': action_id,
                'found': True,
                'outcome': ev.payload.get('outcome'),
                'redacted': ev.redacted,
                'seq': ev.seq,
                'receipt': copy.deepcopy(ev.payload),
            }
    return {
        'action_id': action_id,
        'found': False,
        'outcome': 'not_found' if terminal else 'pending',
    }
