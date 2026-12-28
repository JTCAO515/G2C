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

from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
import copy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any
import uuid

import psycopg
from psycopg import Error as PsycopgError
from psycopg.pq import TransactionStatus
try:
    from psycopg_pool import PoolTimeout as _PoolTimeout, TooManyRequests as _PoolTooManyRequests
    _POOL_BUSY_ERRORS: tuple[type[BaseException], ...] = (_PoolTimeout, _PoolTooManyRequests)
except ImportError:
    _POOL_BUSY_ERRORS = ()

from ..lio_v4_turns import (
    ALL_EVENT_TYPES,
    TERMINAL_EVENT_TYPES,
    USEFUL_EVENT_TYPES,
    CursorExpiredError,
    DispatchBlockedError,
    FenceSnapshot,
    FocusFrameRecord,
    FocusRevisionConflictError,
    MemoryScopeInactiveError,
    PermitReentrancyError,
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
from .answer_block_v2 import (
    AnswerBlockV2ValidationError,
    degrade_expired_answer_blocks,
    is_answer_block_v2_candidate,
    validate_answer_block_v2_batch,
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
    DispatchedBoundaryEntry,
    ExtractEnqueueRef,
    ProjectedCommittedReceipt,
    ProvenanceClosure,
    ReceiptDisplayField,
    SharedPermitLease,
    _assert_no_db_locks_held,
    _assert_not_in_running_event_loop,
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
from .ports_and_constants import (
    MODE_TO_EPISODE_KIND as _MODE_TO_EPISODE_KIND,
    RECEIPT_AUTHORITATIVE_KEYS as _RECEIPT_AUTHORITATIVE_KEYS,
    REDACTED_RECEIPT_PLACEHOLDER as _REDACTED_RECEIPT_PLACEHOLDER,
    is_readable_useful_payload as _is_readable_useful_payload,
    payload_has_readable_prose as _payload_has_readable_prose,
)
from .privacy_split import (
    MixedPrivacyCommandSplitter,
    MixedSplitResult,
    PrivacyRevocationPlan,
    RevocationActionKind,
    RevocationExecutionResult,
    RevocationTargetAction,
    TargetMatchInventory,
    contains_redacted_token,
    execute_privacy_revocation_plan,
)

# Deterministic namespace for mapping non-UUID opaque handles onto PG uuid columns.
G2C_V4_UUID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'https://go2china.space/ns/v4-focus-first')

_V4_TOKEN_64_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$')
_V4_TOKEN_128_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
_JOURNEY_ID_RE = re.compile(r'^j-[0-9a-f]{32}$')
_HEX_64_RE = re.compile(r'^[0-9a-f]{64}$')
_PG_MAX_ROOT_ARRAY_LEN = 1024
_PG_REVOKE_BATCH_SIZE = 512
_STORAGE_REGISTRY_PATH = Path(__file__).resolve().parents[3] / 'backend/storage-registry.json'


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


def _validate_registry_sha256(digest: Any) -> str:
    if type(digest) is not str or _HEX_64_RE.fullmatch(digest) is None:
        raise ValueError('expected_registry_sha256 must be a 64-char lowercase hex SHA-256 string')
    return digest


def load_repo_storage_registry_sha256() -> str:
    """Compute the canonical SHA-256 digest of `backend/storage-registry.json` for fail-closed restore pins."""
    if not _STORAGE_REGISTRY_PATH.is_file():
        raise FileNotFoundError(f'storage registry not found at {_STORAGE_REGISTRY_PATH}')
    return _validate_registry_sha256(sha256(_STORAGE_REGISTRY_PATH.read_bytes()).hexdigest())


def _episode_meta_ref(trip_scope: str, eid_uuid: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(G2C_V4_UUID_NAMESPACE, f'episode-meta:{trip_scope}:{eid_uuid}')


def _turn_meta_ref(trip_scope: str, turn_uuid: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(G2C_V4_UUID_NAMESPACE, f'turn-meta:{trip_scope}:{turn_uuid}')


def _collect_root_candidates(
    root_ids: Iterable[str | uuid.UUID],
) -> tuple[list[tuple[str, uuid.UUID]], list[uuid.UUID], bool]:
    """Normalize roots while retaining exact raw strings alongside coerced UUIDs.

    Returns ``(pairs, pg_uuids, overflow)`` where ``overflow=True`` whenever unique root count
    exceeds ``MAX_PROVENANCE_SCAN`` (1000). Callers MUST fail closed whenever ``overflow`` is True.
    """
    seen_pairs: set[tuple[str, uuid.UUID]] = set()
    seen_uuids: set[uuid.UUID] = set()
    seen_raws: set[str] = set()
    pairs: list[tuple[str, uuid.UUID]] = []
    pg_uuids: list[uuid.UUID] = []
    overflow = False
    for raw in root_ids:
        uid = coerce_v4_uuid(raw)
        raw_str = str(uid) if isinstance(raw, uuid.UUID) else raw.strip()
        if uid not in seen_uuids:
            seen_uuids.add(uid)
            if len(seen_uuids) > MAX_PROVENANCE_SCAN:
                overflow = True
            if len(pg_uuids) < _PG_MAX_ROOT_ARRAY_LEN:
                pg_uuids.append(uid)
        if raw_str not in seen_raws:
            seen_raws.add(raw_str)
            if len(seen_raws) > MAX_PROVENANCE_SCAN:
                overflow = True
        pair = (raw_str, uid)
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            if len(pairs) < _PG_MAX_ROOT_ARRAY_LEN * 2:
                pairs.append(pair)
    return pairs, pg_uuids, overflow


def _coerce_root_uuids(root_ids: Iterable[str | uuid.UUID]) -> tuple[list[uuid.UUID], bool]:
    """Convert root identifiers to a deduplicated 1-D list of UUIDs; flag overflow > MAX_PROVENANCE_SCAN."""
    _pairs, pg_uuids, overflow = _collect_root_candidates(root_ids)
    return pg_uuids, overflow


def _coerce_all_root_uuids(root_ids: Iterable[str | uuid.UUID]) -> list[uuid.UUID]:
    """Convert ALL root identifiers to a deduplicated ordered UUID list with ZERO silent truncation."""
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    for raw in root_ids:
        uid = coerce_v4_uuid(raw)
        if uid not in seen:
            seen.add(uid)
            out.append(uid)
    return out


def _query_0044_fenced_roots(
    cur: psycopg.Cursor[Any],
    msg_sc: str,
    candidates: list[tuple[str, uuid.UUID]],
) -> set[str]:
    """Check BOTH raw string SHA-256 and coerced UUID SHA-256 against 0044 `cj_memory_erasure_fence`."""
    if not candidates:
        return set()
    scope_digest = sha256(msg_sc.encode('utf-8')).hexdigest()
    hash_to_matches: dict[str, set[str]] = {}
    for raw_str, uid in candidates:
        uid_str = str(uid)
        uid_hash = sha256(uid_str.encode('utf-8')).hexdigest()
        raw_hash = sha256(raw_str.encode('utf-8')).hexdigest()
        hash_to_matches.setdefault(uid_hash, set()).update((uid_str, raw_str))
        hash_to_matches.setdefault(raw_hash, set()).update((uid_str, raw_str))
    fenced_rows = cur.execute(
        "SELECT reference_sha256 FROM public.cj_memory_erasure_fence "
        " WHERE scope_digest = %s "
        "   AND kind IN ('item', 'source', 'operation', 'message', 'decision') "
        "   AND reference_sha256 = ANY(%s::text[])",
        (scope_digest, list(hash_to_matches.keys())),
    ).fetchall()
    hits: set[str] = set()
    for (ref_sha,) in fenced_rows:
        matched = hash_to_matches.get(ref_sha)
        if matched:
            hits.update(matched)
    return hits


def _mapping_hits_redact_tokens(node: Any, tokens: Iterable[str]) -> bool:
    token_tuple = tuple(tokens)
    if not token_tuple:
        return False

    def _walk(val: Any) -> bool:
        if isinstance(val, str):
            return contains_redacted_token(val, token_tuple)
        if isinstance(val, Mapping):
            return any(_walk(k) or _walk(v) for k, v in val.items())
        if isinstance(val, (list, tuple, set, frozenset)):
            return any(_walk(item) for item in val)
        return False

    return _walk(node)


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
        require_restore_pin: bool = True,
        auto_provision_scopes: bool = False,
        default_episode_ttl: timedelta = timedelta(hours=24),
        default_frame_ttl: timedelta = timedelta(hours=24),
        default_cursor_ttl: timedelta = timedelta(hours=2),
        default_payload_ttl: timedelta = timedelta(hours=24),
        mono_clock_ms: Callable[[], float] = _default_mono_ms,
        wall_clock: Callable[[], datetime] | None = None,
        require_answer_block_v2: bool = False,
        execution_bridge: Any | None = None,
        planner: Any | None = None,
    ) -> None:
        """Initialize the PG17 v4 store with a host-owned runtime connection source.

        Connections MUST be injected from a host-owned `pool` (e.g. `psycopg_pool.ConnectionPool`
        running as `cj_m1_runtime`), `database` (e.g. `LocalDatabase` / `SupabaseTestDatabase`
        exposing `_open_runtime_connection`), or `connect_fn` — never opened ad-hoc here so
        connection pooling and worker noting-cursor instrumentation stay host-controlled.

        By default (`require_restore_pin=True`), serving fails closed (Case #23) unless the live
        PG17 `cj_v4_restore_fence_pin` matches `cj.deployment_identity.instance` and the pinned
        `backend/storage-registry.json` SHA-256.
        """
        sources = sum(1 for s in (pool, connect_fn, database) if s is not None)
        if sources != 1:
            raise ValueError('provide exactly one of pool, connect_fn, or database')
        if type(require_restore_pin) is not bool:
            raise ValueError('require_restore_pin must be bool')
        self._mac_key = mac_key if mac_key is not None else secrets.token_bytes(32)
        if not isinstance(self._mac_key, bytes) or len(self._mac_key) < 32:
            raise ValueError('mac_key must be bytes of length >= 32')

        self._permit_gate = permit_gate if permit_gate is not None else AccountDispatchPermitGate()
        self._lock_barrier = lock_barrier if lock_barrier is not None else PgAccountLockBarrier()
        self._splitter = splitter if splitter is not None else MixedPrivacyCommandSplitter()
        self._require_restore_pin = require_restore_pin
        if require_restore_pin:
            resolved_digest = (
                expected_registry_sha256
                if expected_registry_sha256 is not None
                else load_repo_storage_registry_sha256()
            )
            self._expected_registry_sha256: str | None = _validate_registry_sha256(resolved_digest)
        else:
            self._expected_registry_sha256 = (
                _validate_registry_sha256(expected_registry_sha256)
                if expected_registry_sha256 is not None
                else None
            )
        self._auto_provision_scopes = bool(auto_provision_scopes)
        self._default_episode_ttl = default_episode_ttl
        self._default_frame_ttl = default_frame_ttl
        self._default_cursor_ttl = default_cursor_ttl
        self._default_payload_ttl = default_payload_ttl
        self._mono_ms = mono_clock_ms
        self._wall_clock = wall_clock
        self._require_answer_block_v2 = bool(require_answer_block_v2)
        self._execution_bridge: Any | None = execution_bridge
        self._planner: Any | None = planner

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
        self._held_permits_tls = threading.local()
        # #A05 SRE-07: bounded LRU process caches (eliminates unbounded memory growth on long-lived workers)
        self._max_overlay_entries = 4096
        self._max_redact_scopes = 4096
        self._overlays: OrderedDict[tuple[str, str], _TurnProcessOverlay] = OrderedDict()
        self._redact_tokens_by_scope: OrderedDict[str, set[str]] = OrderedDict()
        # #A05 SRE-07: cache full schema-contract introspection for 60s while ALWAYS performing a live
        # 1-row PK pin + deployment_instance check on every transaction (instant fail-closed on restore/rotation).
        self._schema_contract_cache_ttl_seconds = 60.0
        self._schema_contract_verified_at: float | None = None
        self._schema_contract_verified_key: tuple[str, str] | None = None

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

    @property
    def execution_bridge(self) -> Any | None:
        return self._execution_bridge

    def attach_execution_bridge(self, bridge: Any) -> None:
        """Inject a `V4ExecutionBridge` orchestrating dual-track planning & `T_useful` telemetry."""
        self._execution_bridge = bridge

    def read_fence_snapshot(
        self,
        message_scope: str,
        *,
        check_roots: Iterable[str | uuid.UUID] = (),
    ) -> FenceSnapshot:
        """Read current live PG17 fence snapshot including 0044 erasure checks for `check_roots`."""
        state = self.fetch_current_fence_state(message_scope, check_roots=check_roots)
        return FenceSnapshot(
            scope=message_scope,
            memory_epoch=state.memory_epoch_state.epoch,
            denied_roots=state.denied_root_ids,
            service_open=bool(state.erasure_fence_complete and state.account_active),
        )

    def _resolve_execution_bridge(self) -> Any:
        if self._execution_bridge is not None:
            return self._execution_bridge
        from .execution_bridge import V4ExecutionBridge
        bridge = V4ExecutionBridge(planner=self._planner)
        self._execution_bridge = bridge
        return bridge

    def execute_plan_for_turn(
        self,
        scope: str,
        turn_id: str,
        plan_request: Any,
        **kwargs: Any,
    ) -> Any:
        """Run dual-track planning through the injected `V4ExecutionBridge` for an existing PG turn."""
        bridge = self._resolve_execution_bridge()
        return bridge.execute_plan_for_turn(self, scope, turn_id, plan_request, **kwargs)

    def create_and_execute_plan_turn(
        self,
        scope: str,
        req: TurnCreateRequest,
        plan_request: Any = None,
        **kwargs: Any,
    ) -> tuple[TurnCreateResponse, Any]:
        """Idempotently create a PG turn and execute dual-track planning through `V4ExecutionBridge`."""
        bridge = self._resolve_execution_bridge()
        return bridge.create_and_execute_plan_turn(self, scope, req, plan_request=plan_request, **kwargs)

    def set_expected_registry_sha256(self, digest: str) -> None:
        """Pin a new 64-hex storage-registry SHA-256 (never accepts None to weaken fail-closed protection)."""
        self._expected_registry_sha256 = _validate_registry_sha256(digest)
        self._require_restore_pin = True
        with self._meta_lock:
            self._schema_contract_verified_at = None
            self._schema_contract_verified_key = None

    def invalidate_schema_contract_cache(self) -> None:
        """Explicitly evict the cached schema-contract verification so the next tx runs full introspection."""
        with self._meta_lock:
            self._schema_contract_verified_at = None
            self._schema_contract_verified_key = None

    def _verify_restore_fence_pin_in_tx(self, cur: psycopg.Cursor[Any]) -> None:
        """#A05 SRE-07: verify restore fence & pin inside tx with 60s schema-contract caching.

        Every transaction STILL verifies the live 1-row `cj.deployment_identity` + `cj_v4_restore_fence_pin`
        match (instant fail-closed on restore/rotation/pin tampering). Only the heavy `pg_class`/`pg_policies`/
        `pg_roles` catalog introspection inside `cj_v4_restore_fence_ready()` is cached for 60s per
        `(registry_sha256, deployment_instance)` and immediately evicted on any mismatch or error.
        """
        digest = self._expected_registry_sha256
        if digest is None:
            raise ServiceGateClosedError('service fail-closed: restore fence pin digest missing')
        now_s = self._mono_ms() / 1000.0
        with self._meta_lock:
            cached_at = self._schema_contract_verified_at
            cached_key = self._schema_contract_verified_key
        if (
            cached_at is not None
            and cached_key is not None
            and cached_key[0] == digest
            and (now_s - cached_at) < self._schema_contract_cache_ttl_seconds
        ):
            pin_row = cur.execute(
                'SELECT d.instance::text '
                '  FROM cj.deployment_identity d '
                '  JOIN public.cj_v4_restore_fence_pin p ON p.singleton = true '
                ' WHERE d.singleton = true '
                '   AND p.deployment_instance = d.instance '
                '   AND p.registry_sha256 = %s '
                '   AND p.schema_version >= 84',
                (digest,),
            ).fetchone()
            if pin_row is not None and pin_row[0] == cached_key[1]:
                return
            # Live pin or instance changed -> immediately evict cache and fall through to full fail-closed check!
            with self._meta_lock:
                self._schema_contract_verified_at = None
                self._schema_contract_verified_key = None

        ready = cur.execute(
            'SELECT public.cj_v4_restore_fence_ready(%s, 84)',
            (digest,),
        ).fetchone()
        if ready != (True,):
            with self._meta_lock:
                self._schema_contract_verified_at = None
                self._schema_contract_verified_key = None
            raise ServiceGateClosedError(
                'service fail-closed: restore fence or pin reconciliation pending'
            )
        inst_row = cur.execute(
            'SELECT d.instance::text FROM cj.deployment_identity d WHERE d.singleton = true'
        ).fetchone()
        if inst_row is not None and isinstance(inst_row[0], str) and inst_row[0]:
            with self._meta_lock:
                self._schema_contract_verified_at = self._mono_ms() / 1000.0
                self._schema_contract_verified_key = (digest, inst_row[0])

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
            try:
                with self._pool.connection() as conn:
                    yield conn
            except _POOL_BUSY_ERRORS as exc:
                raise PermitTimeoutError('runtime connection pool busy; retry shortly') from exc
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
            "SELECT current_user, r.rolsuper, r.rolbypassrls, r.rolcreatedb, "
            "       r.rolcreaterole, r.rolreplication, "
            "       EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members m WHERE m.member = r.oid), "
            "       EXISTS ("
            "           SELECT 1 FROM pg_catalog.pg_class c "
            "           JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "           WHERE n.nspname = 'public' AND c.relowner = r.oid AND c.relname LIKE 'cj_%'"
            "       ), "
            "       nullif(pg_catalog.current_setting('cj.message_scope', true), ''), "
            "       nullif(pg_catalog.current_setting('cj.trip_scope', true), ''), "
            "       nullif(pg_catalog.current_setting('cj.needs_scope', true), ''), "
            "       nullif(pg_catalog.current_setting('cj.usage_scope', true), ''), "
            "       nullif(pg_catalog.current_setting('cj.cleanup_scope', true), '') "
            "  FROM pg_catalog.pg_roles r WHERE r.rolname = current_user"
        ).fetchone()
        if (
            row is None
            or row[0] != 'cj_m1_runtime'
            or any(flag is not False for flag in row[1:8])
        ):
            conn.close()
            raise ScopeRequiredError('v4 store requires least-privilege non-superuser cj_m1_runtime role')
        if any(guc is not None for guc in row[8:13]):
            conn.close()
            raise ScopeRequiredError('dirty pooled connection already has bound tenant or cleanup scope')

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
                    if check_restore_pin and (self._require_restore_pin or self._expected_registry_sha256 is not None):
                        self._verify_restore_fence_pin_in_tx(cur)
                    yield conn, cur, message_scope, trip_scope
                conn.commit()
            except BaseException as exc:
                if not conn.closed and conn.info.transaction_status != TransactionStatus.IDLE:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                if isinstance(exc, PsycopgError) and exc.sqlstate in ('40001', '55P03'):
                    raise PermitTimeoutError(
                        'v4 scope cleanup or serialization barrier active; retry shortly'
                    ) from exc
                if (
                    isinstance(exc, BarrierUnavailableError)
                    and isinstance(exc.__cause__, PsycopgError)
                    and exc.__cause__.sqlstate in ('40001', '55P03')
                ):
                    raise PermitTimeoutError(
                        'v4 lock barrier timed out or serialization retry required'
                    ) from exc
                raise
            finally:
                release_connection_locks(conn)

    @contextmanager
    def _track_thread_permit(self, message_scope: str) -> Iterator[None]:
        held = getattr(self._held_permits_tls, 'scopes', None)
        if held is None:
            held = set()
            self._held_permits_tls.scopes = held
        if message_scope in held:
            raise PermitReentrancyError('same-thread nested permit acquisition forbidden')
        held.add(message_scope)
        try:
            yield
        finally:
            held.discard(message_scope)

    @contextmanager
    def _shared_gate(self, message_scope: str, *, timeout_seconds: float | None = None) -> Iterator[Any]:
        """Acquire a short-lived shared permit on `AccountDispatchPermitGate` (never in loop or nested)."""
        _assert_not_in_running_event_loop('_shared_gate')
        _assert_no_db_locks_held()
        timeout = self._permit_gate._resolve_timeout(timeout_seconds)
        with self._permit_gate.checkout_slot(message_scope) as slot:
            with self._track_thread_permit(message_scope):
                try:
                    slot.acquire_shared_sync(timeout)
                except DispatchPermitTimeoutError as exc:
                    raise PermitTimeoutError('dispatch permit busy; retry shortly') from exc
                try:
                    yield slot
                finally:
                    slot.release_shared()

    def _read_memory_epoch_under_barrier(
        self,
        cur: psycopg.Cursor[Any],
        msg_sc: str,
        *,
        barrier_mode: LockMode = LockMode.FOR_KEY_SHARE,
    ) -> MemoryEpochState:
        """Read `cj_memory_scope` under `cj_message_scope` barrier, preserving `active=False` explicitly."""
        try:
            with self._lock_barrier.read_memory_epoch(
                cur,
                msg_sc,
                barrier_mode=barrier_mode,
                ensure_message_scope=False,
            ) as epoch_state:
                return epoch_state
        except BarrierUnavailableError as exc:
            if exc.code == 'message_scope_missing':
                return MemoryEpochState.uninitialized()
            if exc.code == 'memory_scope_inactive':
                row = cur.execute(
                    "SELECT s.active, s.epoch, (to_jsonb(s)->>'memory_updated_at') "
                    'FROM public.cj_memory_scope s WHERE s.scope = %s',
                    (msg_sc,),
                ).fetchone()
                if row is not None and row[0] is False and type(row[1]) is int and row[1] >= 0:
                    updated_raw = row[2]
                    updated_at: datetime | None = None
                    if isinstance(updated_raw, datetime):
                        updated_at = updated_raw
                    elif isinstance(updated_raw, str) and updated_raw:
                        updated_at = datetime.fromisoformat(updated_raw)
                    return MemoryEpochState(
                        epoch=row[1],
                        initialized=True,
                        active=False,
                        memory_updated_at=updated_at,
                    )
                raise MemoryScopeInactiveError('account memory scope is inactive') from exc
            raise

    @staticmethod
    def _store_episode_meta(
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        eid_uuid: uuid.UUID,
        external_episode_id: str,
        ttl: timedelta,
    ) -> None:
        meta_ref = _episode_meta_ref(trip_sc, eid_uuid)
        meta_bytes, meta_sha = _canonical_json_bytes(
            {'_v4_episode_meta': 1, 'external_episode_id': external_episode_id}
        )
        cur.execute(
            'INSERT INTO public.cj_v4_payload_registry('
            'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
            'provenance_complete, payload_bytes, payload_sha256, expires_at'
            ") VALUES (%s, %s, 'focus_object', ARRAY[]::uuid[], ARRAY[]::uuid[], true, %s, %s, "
            'pg_catalog.clock_timestamp() + %s) '
            'ON CONFLICT (scope, payload_ref) DO NOTHING',
            (trip_sc, meta_ref, meta_bytes, meta_sha, ttl),
        )

    @staticmethod
    def _read_episode_meta(
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        eid_uuid: uuid.UUID,
    ) -> str | None:
        row = cur.execute(
            'SELECT payload_bytes FROM public.cj_v4_payload_registry '
            ' WHERE scope = %s AND payload_ref = %s AND payload_bytes IS NOT NULL',
            (trip_sc, _episode_meta_ref(trip_sc, eid_uuid)),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        decoded = json.loads(bytes(row[0]).decode('utf-8'))
        if isinstance(decoded, dict) and decoded.get('_v4_episode_meta') == 1:
            ext = decoded.get('external_episode_id')
            if isinstance(ext, str) and ext:
                return ext
        return None

    @staticmethod
    def _resolve_external_episode_ids(
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        eids: Iterable[uuid.UUID],
    ) -> dict[uuid.UUID, str]:
        unique_eids = list(dict.fromkeys(eids))
        out = {eid: str(eid) for eid in unique_eids}
        if not unique_eids:
            return out
        ref_to_eid = {_episode_meta_ref(trip_sc, eid): eid for eid in unique_eids}
        rows = cur.execute(
            'SELECT payload_ref, payload_bytes FROM public.cj_v4_payload_registry '
            ' WHERE scope = %s AND payload_ref = ANY(%s::uuid[]) AND payload_bytes IS NOT NULL',
            (trip_sc, list(ref_to_eid.keys())),
        ).fetchall()
        for pref, pbytes in rows:
            eid = ref_to_eid.get(pref)
            if eid is None or pbytes is None:
                continue
            decoded = json.loads(bytes(pbytes).decode('utf-8'))
            if isinstance(decoded, dict) and decoded.get('_v4_episode_meta') == 1:
                ext = decoded.get('external_episode_id')
                if isinstance(ext, str) and ext:
                    out[eid] = ext
        return out

    @staticmethod
    def _store_turn_meta(
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        turn_uuid: uuid.UUID,
        external_episode_id: str,
        locale: str,
        ttl: timedelta,
    ) -> None:
        meta_ref = _turn_meta_ref(trip_sc, turn_uuid)
        meta_bytes, meta_sha = _canonical_json_bytes(
            {'_v4_turn_meta': 1, 'external_episode_id': external_episode_id, 'locale': locale}
        )
        cur.execute(
            'INSERT INTO public.cj_v4_payload_registry('
            'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
            'provenance_complete, payload_bytes, payload_sha256, expires_at'
            ") VALUES (%s, %s, 'focus_object', ARRAY[]::uuid[], ARRAY[]::uuid[], true, %s, %s, "
            'pg_catalog.clock_timestamp() + %s) '
            'ON CONFLICT (scope, payload_ref) DO NOTHING',
            (trip_sc, meta_ref, meta_bytes, meta_sha, ttl),
        )

    @classmethod
    def _resolve_turn_meta(
        cls,
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        turn_uuid: uuid.UUID,
        fallback_eid: uuid.UUID,
    ) -> tuple[str, str]:
        row = cur.execute(
            'SELECT payload_bytes FROM public.cj_v4_payload_registry '
            ' WHERE scope = %s AND payload_ref = %s AND payload_bytes IS NOT NULL',
            (trip_sc, _turn_meta_ref(trip_sc, turn_uuid)),
        ).fetchone()
        if row is not None and row[0] is not None:
            decoded = json.loads(bytes(row[0]).decode('utf-8'))
            if isinstance(decoded, dict) and decoded.get('_v4_turn_meta') == 1:
                ext = decoded.get('external_episode_id')
                loc = decoded.get('locale')
                ext_str = ext if isinstance(ext, str) and ext else str(fallback_eid)
                loc_str = loc if isinstance(loc, str) and loc else 'zh'
                return ext_str, loc_str
        ext_ep = cls._read_episode_meta(cur, trip_sc, fallback_eid) or str(fallback_eid)
        return ext_ep, 'zh'

    @classmethod
    def _read_turn_locale(
        cls,
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        turn_uuid: uuid.UUID,
    ) -> str:
        row = cur.execute(
            'SELECT payload_bytes FROM public.cj_v4_payload_registry '
            ' WHERE scope = %s AND payload_ref = %s AND payload_bytes IS NOT NULL',
            (trip_sc, _turn_meta_ref(trip_sc, turn_uuid)),
        ).fetchone()
        if row is not None and row[0] is not None:
            decoded = json.loads(bytes(row[0]).decode('utf-8'))
            if isinstance(decoded, dict) and decoded.get('_v4_turn_meta') == 1:
                loc = decoded.get('locale')
                if isinstance(loc, str) and loc:
                    return loc
        return 'zh'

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
        candidates, _pg_uuids, roots_overflow = _collect_root_candidates(check_roots)
        with self._scoped_tx(message_scope, read_only=False, check_restore_pin=False) as (_conn, cur, msg_sc, trip_sc):
            active_row = cur.execute('SELECT public.cj_account_scope_current(%s)', (trip_sc,)).fetchone()
            account_active = active_row == (True,)
            restore_ok = True
            if self._require_restore_pin or self._expected_registry_sha256 is not None:
                if self._expected_registry_sha256 is None:
                    restore_ok = False
                else:
                    ready_row = cur.execute(
                        'SELECT public.cj_v4_restore_fence_ready(%s, 84)',
                        (self._expected_registry_sha256,),
                    ).fetchone()
                    restore_ok = ready_row == (True,)

            if account_active:
                mem_state = self._read_memory_epoch_under_barrier(cur, msg_sc)
                revoked_rows = cur.execute(
                    'SELECT root_id::text FROM public.cj_v4_revoked_root WHERE scope = %s',
                    (trip_sc,),
                ).fetchall()
                denied_set = {r[0] for r in revoked_rows}
                for raw_str, uid in candidates:
                    if str(uid) in denied_set:
                        denied_set.add(raw_str)
                # Detect ANY candidate root (raw string OR coerced UUID) fenced in 0044 cj_memory_erasure_fence!
                if candidates:
                    denied_set.update(_query_0044_fenced_roots(cur, msg_sc, candidates))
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
            erasure_fence_complete=bool(restore_ok and not roots_overflow),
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
        raw_items = list(snapshot.provenance.item_root_ids)
        raw_ranks = list(snapshot.provenance.rank_root_ids)
        norm_items = frozenset(str(coerce_v4_uuid(r)) for r in raw_items)
        norm_ranks = frozenset(str(coerce_v4_uuid(r)) for r in raw_ranks)
        within_bound = (
            len(norm_items) + len(norm_ranks) <= MAX_PROVENANCE_SCAN
            and len(raw_items) + len(raw_ranks) <= MAX_PROVENANCE_SCAN
        )
        normalized_prov = ProvenanceClosure(
            item_root_ids=norm_items,
            rank_root_ids=norm_ranks,
            provenance_complete=bool(snapshot.provenance.provenance_complete and within_bound),
            scanned_nodes=max(snapshot.provenance.scanned_nodes, len(norm_items | norm_ranks)),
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
        raw_check_roots = raw_items + raw_ranks
        with self._track_thread_permit(message_scope):
            with self._permit_gate.shared_permit(
                message_scope,
                channel,
                snapshot=normalized_snap,
                fetch_current_state=lambda: self.fetch_current_fence_state(
                    message_scope,
                    principal_id=snapshot.principal_id,
                    consent_state=consent_state,
                    check_roots=raw_check_roots,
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
        raw_items = list(snapshot.provenance.item_root_ids)
        raw_ranks = list(snapshot.provenance.rank_root_ids)
        norm_items = frozenset(str(coerce_v4_uuid(r)) for r in raw_items)
        norm_ranks = frozenset(str(coerce_v4_uuid(r)) for r in raw_ranks)
        within_bound = (
            len(norm_items) + len(norm_ranks) <= MAX_PROVENANCE_SCAN
            and len(raw_items) + len(raw_ranks) <= MAX_PROVENANCE_SCAN
        )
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
            item_root_ids=norm_items,
            rank_root_ids=norm_ranks,
            provenance_complete=bool(snapshot.provenance.provenance_complete and within_bound),
            scanned_nodes=max(snapshot.provenance.scanned_nodes, len(norm_items | norm_ranks)),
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
        raw_check_roots = raw_items + raw_ranks + [ref.source_handle] + list(ref.item_root_ids)
        with self._track_thread_permit(ref.account_scope):
            return self._permit_gate.enqueue_extraction(
                normalized_ref,
                snapshot=normalized_snap,
                fetch_current_state=lambda: self.fetch_current_fence_state(
                    ref.account_scope,
                    principal_id=snapshot.principal_id,
                    consent_state=consent_state,
                    check_roots=raw_check_roots,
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
        normalized_field_list: list[ReceiptDisplayField] = []
        raw_check_roots: list[str] = []
        for f in receipt.display_fields:
            raw_items = list(f.provenance.item_root_ids)
            raw_ranks = list(f.provenance.rank_root_ids)
            norm_items = frozenset(str(coerce_v4_uuid(r)) for r in raw_items)
            norm_ranks = frozenset(str(coerce_v4_uuid(r)) for r in raw_ranks)
            within_bound = (
                len(norm_items) + len(norm_ranks) <= MAX_PROVENANCE_SCAN
                and len(raw_items) + len(raw_ranks) <= MAX_PROVENANCE_SCAN
            )
            field_complete = bool(f.provenance.provenance_complete and within_bound)
            if field_complete:
                raw_check_roots.extend(raw_items)
                raw_check_roots.extend(raw_ranks)
            normalized_field_list.append(
                ReceiptDisplayField(
                    key=f.key,
                    text=f.text,
                    provenance=ProvenanceClosure(
                        item_root_ids=norm_items,
                        rank_root_ids=norm_ranks,
                        provenance_complete=field_complete,
                        scanned_nodes=max(f.provenance.scanned_nodes, len(norm_items | norm_ranks)),
                        max_scan=f.provenance.max_scan,
                    ),
                    redacted_fallback=f.redacted_fallback,
                )
            )
        normalized_receipt = CommittedReceipt(
            action_id=receipt.action_id,
            status=receipt.status,
            trip_version=receipt.trip_version,
            basis_id=receipt.basis_id,
            display_fields=tuple(normalized_field_list),
            snapshot_memory_epoch=receipt.snapshot_memory_epoch,
        )
        with self._meta_lock:
            scope_tokens = set(self._redact_tokens_by_scope.get(message_scope, ()))
        combined_tokens = tuple(scope_tokens | set(redact_tokens))
        with self._track_thread_permit(message_scope):
            return self._permit_gate.dispatch_committed_receipt(
                message_scope,
                principal_id,
                channel,
                normalized_receipt,
                fetch_current_state=lambda: self.fetch_current_fence_state(
                    message_scope,
                    principal_id=principal_id,
                    check_roots=raw_check_roots,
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
        """Atomically install `cj_v4_revoked_root` + bump `cj_memory_scope.epoch` under exclusive permit.

        Large revocations (>1024 roots) are explicitly written in bounded batches inside the single
        atomic transaction with ZERO silent truncation.
        """
        if reason not in ('memory_erasure', 'stop_source', 'consent_withdrawn', 'account_erasure', 'menu_invalidated'):
            raise ValueError(f'invalid revocation reason: {reason!r}')
        root_uuids = _coerce_all_root_uuids(root_ids)
        root_strs = frozenset(str(u) for u in root_uuids)
        if redact_tokens:
            self._record_redact_tokens(message_scope, redact_tokens)

        def _insert_revoked_batches(
            cur: psycopg.Cursor[Any],
            trip_sc: str,
            revoked_epoch: int | None,
        ) -> None:
            for offset in range(0, len(root_uuids), _PG_REVOKE_BATCH_SIZE):
                batch = root_uuids[offset:offset + _PG_REVOKE_BATCH_SIZE]
                cur.execute(
                    'INSERT INTO public.cj_v4_revoked_root('
                    'scope, root_id, reason, revoked_epoch, operation_ref'
                    ') SELECT %s, u, %s, %s, %s FROM pg_catalog.unnest(%s::uuid[]) AS u '
                    'ON CONFLICT (scope, root_id) DO NOTHING',
                    (trip_sc, reason, revoked_epoch, operation_ref, batch),
                )

        with self._track_thread_permit(message_scope):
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
                            _insert_revoked_batches(cur, trip_sc, epoch_state.epoch)
                            return epoch_state, boundary
                    else:
                        with self._lock_barrier.read_memory_epoch(
                            cur,
                            msg_sc,
                            barrier_mode=LockMode.FOR_UPDATE,
                            ensure_message_scope=self._auto_provision_scopes,
                        ) as epoch_state:
                            _insert_revoked_batches(cur, trip_sc, epoch_state.epoch)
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
            self._record_redact_tokens(message_scope, plan.redact_tokens)

        # Normalize all denied_root_ids to canonical PG UUID strings so Case #11 boundary assessment
        # matches coerced UUIDs recorded in _dispatched_ledger and cj_v4_revoked_root.root_id!
        normalized_actions = tuple(
            RevocationTargetAction(
                target_digest=action.target_digest,
                action_kind=action.action_kind,
                memory_item_ids=action.memory_item_ids,
                denied_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in action.denied_root_ids),
                cleanup_intent_id=action.cleanup_intent_id,
                claims_memory_erased=action.claims_memory_erased,
            )
            for action in plan.actions
        )
        normalized_plan = PrivacyRevocationPlan(
            account_scope=plan.account_scope,
            turn_id=plan.turn_id,
            locale=plan.locale,
            actions=normalized_actions,
            all_denied_root_ids=frozenset(str(coerce_v4_uuid(r)) for r in plan.all_denied_root_ids),
            redact_tokens=plan.redact_tokens,
            bump_memory_epoch=plan.bump_memory_epoch,
            single_short_transaction=plan.single_short_transaction,
            honest_confirmation=plan.honest_confirmation,
        )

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

        with self._track_thread_permit(message_scope):
            exec_result = execute_privacy_revocation_plan(
                normalized_plan,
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

        with self._scoped_tx(message_scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
            created_views: list[DecisionSlotView] = []
            for slot in slot_list:
                item_uuid = coerce_v4_uuid(slot.item_ref) if slot.item_ref is not None else uuid.uuid4()
                item_pairs, item_roots, item_ovf = _collect_root_candidates(slot.item_root_ids)
                rank_pairs, rank_roots, rank_ovf = _collect_root_candidates(slot.rank_root_ids)
                if _query_0044_fenced_roots(cur, msg_sc, item_pairs + rank_pairs):
                    raise DispatchBlockedError('decision slot write blocked by 0044 erasure fence')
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
        extra_uuids = _coerce_all_root_uuids(extra_denied_roots)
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
        root_uuids = _coerce_all_root_uuids(root_ids)
        if not root_uuids:
            return []
        found: set[tuple[str, int]] = set()
        with self._scoped_tx(message_scope, read_only=True) as (_conn, cur, _msg_sc, trip_sc):
            for offset in range(0, len(root_uuids), _PG_REVOKE_BATCH_SIZE):
                batch = root_uuids[offset:offset + _PG_REVOKE_BATCH_SIZE]
                rows = cur.execute(
                    'SELECT list_id::text, ordinal FROM public.cj_decision_slot '
                    ' WHERE scope = %s AND (item_root_ids && %s::uuid[] OR rank_root_ids && %s::uuid[]) '
                    ' ORDER BY list_id, ordinal',
                    (trip_sc, batch, batch),
                ).fetchall()
                for r in rows:
                    found.add((r[0], r[1]))
        return sorted(found)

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
            raise ValueError('view.revision must be >= 1 for PG v4 focus frame')
        if req.journey_id is not None and not _JOURNEY_ID_RE.fullmatch(req.journey_id):
            raise ValueError('journey_id must match ^j-[0-9a-f]{32}$')
        refs = {k: v for k, v in req.focus_refs.model_dump(by_alias=True).items() if v is not None}
        for key, val in refs.items():
            if not _V4_TOKEN_128_RE.fullmatch(val):
                raise ValueError(f'focus_refs.{key} must be an opaque token matching ^[A-Za-z0-9][A-Za-z0-9_.:-]{{0,127}}$')

    def _record_redact_tokens(self, message_scope: str, tokens: Iterable[str]) -> None:
        with self._meta_lock:
            existing = self._redact_tokens_by_scope.get(message_scope)
            if existing is None:
                while len(self._redact_tokens_by_scope) >= self._max_redact_scopes:
                    self._redact_tokens_by_scope.popitem(last=False)
                existing = set()
                self._redact_tokens_by_scope[message_scope] = existing
            else:
                self._redact_tokens_by_scope.move_to_end(message_scope)
            existing.update(tokens)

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
                while len(self._overlays) >= self._max_overlay_entries:
                    self._overlays.popitem(last=False)
                ov = _TurnProcessOverlay(
                    accepted_mono_ms=self._mono_ms() if accepted_mono_ms is None else accepted_mono_ms,
                    client_sent_mono_ms=client_sent_mono_ms,
                    segments={},
                )
                self._overlays[key] = ov
            else:
                self._overlays.move_to_end(key)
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
                parsed_payload: Mapping[str, Any] | None = None
                if payload_bytes is not None:
                    try:
                        decoded_obj = json.loads(bytes(payload_bytes).decode('utf-8'))
                        if isinstance(decoded_obj, Mapping):
                            parsed_payload = decoded_obj
                    except Exception:
                        parsed_payload = None
                effective_payload: Mapping[str, Any] | None = parsed_payload
                if (
                    ev_type == 'receipt'
                    and isinstance(parsed_payload, Mapping)
                    and parsed_payload.get('_v4_receipt_envelope') == 1
                ):
                    auth_inner = parsed_payload.get('authoritative')
                    effective_payload = auth_inner if isinstance(auth_inner, Mapping) else None
                is_useful = bool(
                    payload_ref is not None
                    and effective_payload is not None
                    and prov_complete is True
                    and payload_not_expired is True
                    and (payload_vis is True or ev_type == 'receipt')
                    and _is_readable_useful_payload(ev_type, effective_payload)
                )
                if is_useful:
                    if ev_type == 'verified_block':
                        verified_block_count += 1
                    if t_useful_ms is None:
                        t_useful_ms = elapsed_db
                    if (
                        t_text_ms is None
                        and ev_type in ('verified_block', 'proposal')
                        and _payload_has_readable_prose(parsed_payload)
                    ):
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
            ext_eid = self._read_episode_meta(cur, trip_sc, row[1]) or str(row[1])
            return FocusFrameRecord(
                scope=scope,
                fid=str(row[0]),
                eid=ext_eid,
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
            ext_episode_id, saved_locale = self._resolve_turn_meta(cur, trip_sc, row[0], row[6])
            return TurnBindingRecord(
                scope=scope,
                turn_id=str(row[0]),
                run_ref=row[1],
                request_id=row[2],
                request_mac=bytes(row[3]),
                episode_id=ext_episode_id,
                journey_id=row[11],
                focus_frame_id=str(row[4]),
                focus_applied=(row[9] >= active_rev),
                routed_to_origin_task=(row[9] < active_rev),
                view_device_alias=row[7],
                view_id=row[8],
                view_revision=row[9],
                memory_epoch=row[10],
                locale=saved_locale,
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
        meta_ttl = max(self._default_episode_ttl, self._default_frame_ttl, self._default_payload_ttl, eff_cursor_ttl)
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

            mem_state = self._read_memory_epoch_under_barrier(cur, msg_sc)
            if mem_state.initialized and mem_state.active is not True:
                raise MemoryScopeInactiveError('account memory scope is inactive')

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
                ext_episode_id, _saved_locale = self._resolve_turn_meta(cur, trip_sc, existing[0], existing[6])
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
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE (p.expires_at > pg_catalog.clock_timestamp()) END '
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
                    episode_id=ext_episode_id,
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
                ins_ep = cur.execute(
                    'INSERT INTO public.cj_dialogue_episode(scope, eid, journey_id, kind, expires_at) '
                    'VALUES (%s, %s, %s, %s, pg_catalog.clock_timestamp() + %s) '
                    'ON CONFLICT (scope, eid) DO NOTHING RETURNING eid',
                    (trip_sc, eid_uuid, req.journey_id, episode_kind, self._default_episode_ttl),
                ).fetchone()
            except PsycopgError as exc:
                if exc.sqlstate in ('23503', '42501'):
                    raise TurnAccessDeniedError('referenced journey unavailable in current scope') from exc
                raise

            if ins_ep is not None:
                self._store_episode_meta(cur, trip_sc, eid_uuid, req.episode_id, meta_ttl)
            else:
                ex_ep = cur.execute(
                    'SELECT journey_id, kind, (expires_at > pg_catalog.clock_timestamp()) '
                    '  FROM public.cj_dialogue_episode '
                    ' WHERE scope = %s AND eid = %s',
                    (trip_sc, eid_uuid),
                ).fetchone()
                if ex_ep is None:
                    raise TurnAccessDeniedError('referenced episode unavailable in current scope')
                ex_journey_id, ex_kind, not_expired = ex_ep
                if not not_expired:
                    raise FocusRevisionConflictError('cannot reuse expired dialogue episode')
                if ex_kind != episode_kind:
                    raise FocusRevisionConflictError(
                        f'dialogue episode kind mismatch: existing={ex_kind!r}, requested={episode_kind!r}'
                    )
                if ex_journey_id != req.journey_id:
                    raise FocusRevisionConflictError(
                        'dialogue episode journey_id conflicts with existing episode binding'
                    )
                stored_ext_ep = self._read_episode_meta(cur, trip_sc, eid_uuid)
                if stored_ext_ep is not None and stored_ext_ep != req.episode_id:
                    raise FocusRevisionConflictError('episode_id alias conflicts with existing episode')
                if stored_ext_ep is None:
                    self._store_episode_meta(cur, trip_sc, eid_uuid, req.episode_id, meta_ttl)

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
            self._store_turn_meta(cur, trip_sc, turn_uuid, req.episode_id, req.locale, meta_ttl)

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
            episode_id=req.episode_id,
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
            ext_map = self._resolve_external_episode_ids(cur, trip_sc, (b_eid, a_eid))
            if b_rev < a_rev:
                return {
                    'focus_applied': False,
                    'routed_to_origin_task': True,
                    'origin_episode_id': ext_map[b_eid],
                    'active_focus_frame_id': str(a_fid),
                    'active_revision': a_rev,
                    'active_episode_id': ext_map[a_eid],
                }
            return {
                'focus_applied': True,
                'routed_to_origin_task': False,
                'origin_episode_id': ext_map[b_eid],
                'active_focus_frame_id': str(a_fid),
                'active_revision': a_rev,
                'active_episode_id': ext_map[a_eid],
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

        item_pairs, item_uuids, item_ovf = _collect_root_candidates(item_root_ids)
        rank_pairs, rank_uuids, rank_ovf = _collect_root_candidates(rank_root_ids)
        eff_complete = bool(
            provenance_complete
            and not item_ovf
            and not rank_ovf
            and (len(item_uuids) + len(rank_uuids) <= MAX_PROVENANCE_SCAN)
        )
        eff_payload_ttl = payload_ttl if payload_ttl is not None else self._default_payload_ttl
        event_is_useful = False

        with self._shared_gate(scope):
            with self._scoped_tx(scope, read_only=False) as (conn, cur, msg_sc, trip_sc):
                binding_row = cur.execute(
                    'SELECT turn_id, pg_catalog.clock_timestamp() '
                    '  FROM public.cj_turn_binding WHERE scope = %s AND turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                if binding_row is None:
                    raise TurnAccessDeniedError('turn unavailable')
                db_now = binding_row[1]
                eval_now = self._wall_clock() if self._wall_clock is not None else db_now

                # Closed AnswerBlock.v2 outbound gate (#A01 P0-03 / #A02 ARCH-P0-4):
                # Validate BEFORE inserting into cj_v4_payload_registry or cj_turn_event so invalid
                # or tampered/omitted-schema batches fail closed with zero DB side effects.
                effective_payload: Mapping[str, Any] | None = payload
                if event_type == 'verified_block' and payload is not None:
                    if self._require_answer_block_v2 or is_answer_block_v2_candidate(payload):
                        effective_payload = validate_answer_block_v2_batch(payload, now=eval_now)

                # Observe authoritative memory_epoch via PgAccountLockBarrier (never empty-row FOR SHARE).
                mem_state = self._read_memory_epoch_under_barrier(cur, msg_sc)
                if mem_state.initialized and mem_state.active is not True:
                    raise MemoryScopeInactiveError('account memory scope is inactive')
                observed_epoch = mem_state.epoch

                if require_epoch_match and not epochs_match(observed_epoch, expected_epoch):
                    raise DispatchBlockedError(
                        f'dispatch blocked: memory_epoch drifted ({expected_epoch!r} -> {observed_epoch!r})'
                    )

                vis_row = cur.execute(
                    'SELECT public.cj_v4_slot_visible(%s, %s::uuid[], %s::uuid[], %s)',
                    (trip_sc, item_uuids, rank_uuids, eff_complete),
                ).fetchone()
                fenced_0044 = bool(_query_0044_fenced_roots(cur, msg_sc, item_pairs + rank_pairs))
                fenced_now = (vis_row != (True,)) or fenced_0044
                if require_epoch_match and fenced_now:
                    raise DispatchBlockedError('dispatch blocked by active privacy fence or incomplete provenance')
                if event_type != 'receipt' and fenced_0044:
                    raise DispatchBlockedError('event payload write blocked by 0044 erasure fence')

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
                event_has_prose = False
                if effective_payload is not None:
                    if event_type == 'receipt' and eff_complete:
                        # Two-carrier receipt persistence (Case #28):
                        # - Carrier 2 (non-PII authoritative commitment envelope) has empty roots so
                        #   late writes after revocation succeed AND survive cj_v4_cleanup_erase_roots.
                        # - Carrier 1 (erasable display payload, focus_object) holds sensitive display
                        #   fields tagged with item/rank roots so revocation/cleanup physically blanks it.
                        authoritative = {
                            k: copy.deepcopy(effective_payload[k])
                            for k in _RECEIPT_AUTHORITATIVE_KEYS
                            if k in effective_payload
                        }
                        display_only = {
                            k: copy.deepcopy(v)
                            for k, v in effective_payload.items()
                            if k not in _RECEIPT_AUTHORITATIVE_KEYS
                        }
                        already_redacted = effective_payload.get('display_redacted') is True
                        with self._meta_lock:
                            scope_tokens = tuple(self._redact_tokens_by_scope.get(scope, ()))
                        token_fenced = bool(display_only) and _mapping_hits_redact_tokens(display_only, scope_tokens)

                        if fenced_now or already_redacted or token_fenced:
                            envelope_ref = uuid.uuid4()
                            env_bytes, env_sha = _canonical_json_bytes(
                                {
                                    '_v4_receipt_envelope': 1,
                                    'authoritative': authoritative,
                                    'display_ref': None,
                                    'pre_redacted': True,
                                }
                            )
                            cur.execute(
                                'INSERT INTO public.cj_v4_payload_registry('
                                'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                                'provenance_complete, payload_bytes, payload_sha256, expires_at'
                                ") VALUES (%s, %s, 'turn_event', ARRAY[]::uuid[], ARRAY[]::uuid[], true, %s, %s, "
                                'pg_catalog.clock_timestamp() + %s)',
                                (trip_sc, envelope_ref, env_bytes, env_sha, eff_payload_ttl),
                            )
                            payload_ref_uuid = envelope_ref
                            event_is_useful = _is_readable_useful_payload('receipt', effective_payload)
                        elif item_uuids or rank_uuids:
                            display_ref = uuid.uuid4()
                            disp_bytes, disp_sha = _canonical_json_bytes(
                                {'_v4_receipt_display': 1, 'display': display_only}
                            )
                            try:
                                with conn.transaction():
                                    cur.execute(
                                        'INSERT INTO public.cj_v4_payload_registry('
                                        'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                                        'provenance_complete, payload_bytes, payload_sha256, expires_at'
                                        ") VALUES (%s, %s, 'focus_object', %s, %s, true, %s, %s, "
                                        'pg_catalog.clock_timestamp() + %s)',
                                        (trip_sc, display_ref, item_uuids, rank_uuids, disp_bytes, disp_sha, eff_payload_ttl),
                                    )
                            except PsycopgError as exc:
                                if exc.sqlstate == '42501':
                                    # Concurrent revocation landed between check and insert: savepoint rolled back;
                                    # fall back to pre-redacted authoritative SAVED envelope with zero sensitive bytes!
                                    display_ref = None
                                else:
                                    raise
                            envelope_ref = uuid.uuid4()
                            env_bytes, env_sha = _canonical_json_bytes(
                                {
                                    '_v4_receipt_envelope': 1,
                                    'authoritative': authoritative,
                                    'display_ref': str(display_ref) if display_ref is not None else None,
                                    'pre_redacted': display_ref is None,
                                }
                            )
                            cur.execute(
                                'INSERT INTO public.cj_v4_payload_registry('
                                'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                                'provenance_complete, payload_bytes, payload_sha256, expires_at'
                                ") VALUES (%s, %s, 'turn_event', ARRAY[]::uuid[], ARRAY[]::uuid[], true, %s, %s, "
                                'pg_catalog.clock_timestamp() + %s)',
                                (trip_sc, envelope_ref, env_bytes, env_sha, eff_payload_ttl),
                            )
                            payload_ref_uuid = envelope_ref
                            event_is_useful = _is_readable_useful_payload('receipt', effective_payload)
                        else:
                            payload_ref_uuid = uuid.uuid4()
                            payload_bytes, payload_sha = _canonical_json_bytes(effective_payload)
                            cur.execute(
                                'INSERT INTO public.cj_v4_payload_registry('
                                'scope, payload_ref, payload_kind, item_root_ids, rank_root_ids, '
                                'provenance_complete, payload_bytes, payload_sha256, expires_at'
                                ") VALUES (%s, %s, 'turn_event', ARRAY[]::uuid[], ARRAY[]::uuid[], true, %s, %s, "
                                'pg_catalog.clock_timestamp() + %s)',
                                (trip_sc, payload_ref_uuid, payload_bytes, payload_sha, eff_payload_ttl),
                            )
                            event_is_useful = _is_readable_useful_payload('receipt', effective_payload)
                    else:
                        payload_ref_uuid = uuid.uuid4()
                        payload_bytes, payload_sha = _canonical_json_bytes(effective_payload)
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
                        event_is_useful = (
                            (event_type in USEFUL_EVENT_TYPES)
                            and (not fenced_now)
                            and eff_complete
                            and _is_readable_useful_payload(event_type, effective_payload)
                        )
                        event_has_prose = event_is_useful and _payload_has_readable_prose(effective_payload)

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
            if event_is_useful:
                if ov.t_useful_ms is None:
                    ov.t_useful_ms = elapsed
                if ov.t_text_ms is None and event_type in ('verified_block', 'proposal') and event_has_prose:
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
        """Bridge whole-plan `VERIFY_BEFORE_EMIT` validation into PG-backed turn events with fail-closed fence checks (#24)."""
        emitted: list[StoredTurnEvent] = []
        raw_items = tuple(item_root_ids)
        raw_ranks = tuple(rank_root_ids)
        _ip, item_uuids, item_ovf = _collect_root_candidates(raw_items)
        _rp, rank_uuids, rank_ovf = _collect_root_candidates(raw_ranks)
        eff_complete = bool(
            provenance_complete
            and not item_ovf
            and not rank_ovf
            and (len(item_uuids) + len(rank_uuids) <= MAX_PROVENANCE_SCAN)
        )
        all_check_roots = (*raw_items, *raw_ranks)
        check_strs = frozenset(
            {*(str(r) for r in raw_items), *(str(r) for r in raw_ranks), *(str(u) for u in item_uuids), *(str(u) for u in rank_uuids)}
        )

        if getattr(validation, 'verified', False) and getattr(validation, 'emittable_blocks', ()):
            snap = self.read_fence_snapshot(scope, check_roots=all_check_roots)
            fenced_now = (not eff_complete) or bool(check_strs & snap.denied_roots)
            if fenced_now:
                if require_epoch_match:
                    raise DispatchBlockedError(
                        'emission blocked by active privacy fence, 0044 erasure fence, or incomplete provenance'
                    )
                if finalize:
                    emitted.append(
                        self.append_event(
                            scope,
                            turn_id,
                            'stop',
                            {
                                'outcome': 'emission_fenced',
                                'execution_version': 'v4_harness',
                                'fallback_to_legacy': False,
                                'supplier_switched': False,
                                'verified': False,
                                'verified_block_count': 0,
                                'violation_codes': ['EMISSION_FENCED_OR_INCOMPLETE_PROVENANCE'],
                            },
                            require_epoch_match=False,
                        )
                    )
                return emitted

            for blk in validation.emittable_blocks:
                emitted.append(
                    self.append_event(
                        scope,
                        turn_id,
                        'verified_block',
                        dict(blk),
                        item_root_ids=raw_items,
                        rank_root_ids=raw_ranks,
                        provenance_complete=eff_complete,
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
            if finalize:
                post_snap = self.read_fence_snapshot(scope, check_roots=all_check_roots)
                if (not eff_complete) or bool(check_strs & post_snap.denied_roots):
                    emitted.append(
                        self.append_event(
                            scope,
                            turn_id,
                            'stop',
                            {
                                'outcome': 'emission_fenced',
                                'execution_version': 'v4_harness',
                                'fallback_to_legacy': False,
                                'supplier_switched': False,
                                'verified': False,
                                'verified_block_count': 0,
                                'violation_codes': ['EMISSION_FENCED_OR_INCOMPLETE_PROVENANCE'],
                            },
                            require_epoch_match=False,
                        )
                    )
                else:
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
        safe['display_summary'] = _REDACTED_RECEIPT_PLACEHOLDER
        return safe

    @staticmethod
    def _fetch_receipt_display_map(
        cur: psycopg.Cursor[Any],
        trip_sc: str,
        ev_rows: list[tuple[Any, ...]],
    ) -> dict[str, tuple[Any, ...]]:
        """Batch-fetch Carrier 1 display payloads referenced by Carrier 2 receipt envelopes in the same tx."""
        display_uuids: list[uuid.UUID] = []
        seen: set[uuid.UUID] = set()
        for row in ev_rows:
            ev_type, payload_bytes = row[1], row[5]
            if ev_type != 'receipt' or payload_bytes is None:
                continue
            try:
                decoded = json.loads(bytes(payload_bytes).decode('utf-8'))
            except Exception:
                continue
            if isinstance(decoded, dict) and decoded.get('_v4_receipt_envelope') == 1:
                disp_ref = decoded.get('display_ref')
                disp_uuid = _parse_strict_uuid(disp_ref) if isinstance(disp_ref, str) else None
                if disp_uuid is not None and disp_uuid not in seen:
                    seen.add(disp_uuid)
                    display_uuids.append(disp_uuid)
        if not display_uuids:
            return {}
        rows = cur.execute(
            'SELECT p.payload_ref::text, p.payload_bytes, p.erased_at, '
            '       p.item_root_ids, p.rank_root_ids, '
            '       public.cj_v4_payload_visible(p.scope, p.payload_ref), '
            '       (p.expires_at > pg_catalog.clock_timestamp()) '
            '  FROM public.cj_v4_payload_registry p '
            ' WHERE p.scope = %s AND p.payload_ref = ANY(%s::uuid[])',
            (trip_sc, display_uuids),
        ).fetchall()
        return {r[0]: r for r in rows}

    def _project_db_event_with_provenance(
        self,
        scope: str,
        turn_id: str,
        row: tuple[Any, ...],
        *,
        display_map: Mapping[str, tuple[Any, ...]],
        scope_redact_tokens: tuple[str, ...],
        now: datetime | None = None,
        locale: str = 'zh',
    ) -> tuple[TurnWireEvent, tuple[str, ...], tuple[str, ...]]:
        seq, ev_type, payload_ref, _created_at, prov_complete, payload_bytes, _erased_at, payload_vis = row[:8]
        payload_not_expired = row[8] if len(row) > 8 else True
        item_roots = tuple(str(u) for u in (row[9] or ())) if len(row) > 9 else ()
        rank_roots = tuple(str(u) for u in (row[10] or ())) if len(row) > 10 else ()
        cursor = f'seq:{seq}'
        if payload_ref is None:
            return (
                TurnWireEvent(
                    turn_id=turn_id,
                    seq=seq,
                    event_type=ev_type,
                    cursor=cursor,
                    tombstone=False,
                    redacted=False,
                    payload=None,
                ),
                (),
                (),
            )

        if ev_type == 'receipt' and payload_not_expired is True and payload_bytes is not None:
            decoded = json.loads(bytes(payload_bytes).decode('utf-8'))
            if isinstance(decoded, dict) and decoded.get('_v4_receipt_envelope') == 1:
                authoritative = copy.deepcopy(decoded.get('authoritative') or {})
                pre_redacted = bool(decoded.get('pre_redacted'))
                display_ref_str = decoded.get('display_ref')
                if pre_redacted or payload_vis is not True:
                    redacted = self._redact_committed_receipt_payload(scope, authoritative)
                    return (
                        TurnWireEvent(
                            turn_id=turn_id,
                            seq=seq,
                            event_type=ev_type,
                            cursor=cursor,
                            tombstone=False,
                            redacted=True,
                            payload=redacted,
                        ),
                        (),
                        (),
                    )
                if isinstance(display_ref_str, str) and display_ref_str:
                    drow = display_map.get(display_ref_str)
                    d_visible = bool(
                        drow is not None
                        and drow[1] is not None
                        and drow[2] is None
                        and drow[5] is True
                        and drow[6] is True
                    )
                    if d_visible:
                        assert drow is not None
                        d_obj = json.loads(bytes(drow[1]).decode('utf-8'))
                        d_fields = d_obj.get('display') if isinstance(d_obj, dict) else {}
                        if isinstance(d_fields, dict) and not _mapping_hits_redact_tokens(d_fields, scope_redact_tokens):
                            merged = {**authoritative, **d_fields}
                            d_items = tuple(str(u) for u in (drow[3] or ()))
                            d_ranks = tuple(str(u) for u in (drow[4] or ()))
                            return (
                                TurnWireEvent(
                                    turn_id=turn_id,
                                    seq=seq,
                                    event_type=ev_type,
                                    cursor=cursor,
                                    tombstone=False,
                                    redacted=False,
                                    payload=merged,
                                ),
                                d_items,
                                d_ranks,
                            )
                    redacted = self._redact_committed_receipt_payload(scope, authoritative)
                    return (
                        TurnWireEvent(
                            turn_id=turn_id,
                            seq=seq,
                            event_type=ev_type,
                            cursor=cursor,
                            tombstone=False,
                            redacted=True,
                            payload=redacted,
                        ),
                        (),
                        (),
                    )
                return (
                    TurnWireEvent(
                        turn_id=turn_id,
                        seq=seq,
                        event_type=ev_type,
                        cursor=cursor,
                        tombstone=False,
                        redacted=False,
                        payload=authoritative,
                    ),
                    (),
                    (),
                )

            # Legacy single-carrier receipt fallback
            if payload_vis is True:
                already_red = isinstance(decoded, dict) and decoded.get('display_redacted') is True
                non_auth = (
                    {k: v for k, v in decoded.items() if k not in _RECEIPT_AUTHORITATIVE_KEYS}
                    if isinstance(decoded, dict)
                    else {}
                )
                if not already_red and _mapping_hits_redact_tokens(non_auth, scope_redact_tokens):
                    redacted = self._redact_committed_receipt_payload(scope, decoded)
                    return (
                        TurnWireEvent(
                            turn_id=turn_id,
                            seq=seq,
                            event_type=ev_type,
                            cursor=cursor,
                            tombstone=False,
                            redacted=True,
                            payload=redacted,
                        ),
                        (),
                        (),
                    )
                return (
                    TurnWireEvent(
                        turn_id=turn_id,
                        seq=seq,
                        event_type=ev_type,
                        cursor=cursor,
                        tombstone=False,
                        redacted=already_red,
                        payload=decoded,
                    ),
                    () if already_red else item_roots,
                    () if already_red else rank_roots,
                )
            if prov_complete is True:
                redacted = self._redact_committed_receipt_payload(scope, decoded)
                return (
                    TurnWireEvent(
                        turn_id=turn_id,
                        seq=seq,
                        event_type=ev_type,
                        cursor=cursor,
                        tombstone=False,
                        redacted=True,
                        payload=redacted,
                    ),
                    (),
                    (),
                )

        if payload_vis is True and payload_not_expired is True and payload_bytes is not None:
            decoded = json.loads(bytes(payload_bytes).decode('utf-8'))
            # Closed AnswerBlock.v2 read-time validation & natural expiry degradation (#A01 P0-03 / #A02 ARCH-P0-4 & WS3-P0-1):
            # - Naturally expired commerce_action_card / inline_widget / verified_link_card / trip_diff_card degrade
            #   in-place into safe localized prose preserving readable subject & official authority.
            # - Any schema/security/R11/tampered-schema violation fails closed to empty tombstone (never surfaces raw).
            if ev_type == 'verified_block' and isinstance(decoded, Mapping) and (
                self._require_answer_block_v2 or is_answer_block_v2_candidate(decoded)
            ):
                eval_now = now if now is not None else (
                    self._wall_clock() if self._wall_clock is not None else datetime.now(timezone.utc)
                )
                try:
                    decoded, _ = degrade_expired_answer_blocks(
                        decoded,
                        now=eval_now,
                        locale=locale,
                    )
                except AnswerBlockV2ValidationError:
                    return (
                        TurnWireEvent(
                            turn_id=turn_id,
                            seq=seq,
                            event_type=ev_type,
                            cursor=cursor,
                            tombstone=True,
                            redacted=False,
                            payload=None,
                        ),
                        (),
                        (),
                    )
            return (
                TurnWireEvent(
                    turn_id=turn_id,
                    seq=seq,
                    event_type=ev_type,
                    cursor=cursor,
                    tombstone=False,
                    redacted=False,
                    payload=decoded,
                ),
                item_roots,
                rank_roots,
            )

        # Fail-closed empty tombstone (revoked root, 0044 erasure fence, incomplete provenance, erased/expired).
        return (
            TurnWireEvent(
                turn_id=turn_id,
                seq=seq,
                event_type=ev_type,
                cursor=cursor,
                tombstone=True,
                redacted=False,
                payload=None,
            ),
            (),
            (),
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

        with self._shared_gate(scope) as slot:
            with self._scoped_tx(scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
                mem_state = self._read_memory_epoch_under_barrier(cur, msg_sc)
                if mem_state.initialized and mem_state.active is not True:
                    raise MemoryScopeInactiveError('account memory scope is inactive')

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
                    scope_redact_tokens = tuple(self._redact_tokens_by_scope.get(scope, ()))

                if force_expired or binding_expires_at <= db_now:
                    raise CursorExpiredError(
                        turn_id_str,
                        after_seq,
                        min_retained,
                        memory_epoch=mem_state.epoch,
                    )
                if after_seq < min_retained - 1:
                    raise CursorExpiredError(
                        turn_id_str,
                        after_seq,
                        min_retained,
                        memory_epoch=mem_state.epoch,
                    )
                if after_seq > 0:
                    # WS0-P0-1: reconnect with after_seq > 0 MUST force 410 Gone snapshot recovery on
                    # memory_epoch drift or any revocation installed since turn binding creation.
                    f_epoch_row = cur.execute(
                        'SELECT f.memory_epoch '
                        '  FROM public.cj_turn_binding b '
                        '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                        ' WHERE b.scope = %s AND b.turn_id = %s',
                        (trip_sc, turn_uuid),
                    ).fetchone()
                    if f_epoch_row is not None and not epochs_match(mem_state.epoch, f_epoch_row[0]):
                        raise CursorExpiredError(
                            turn_id_str,
                            after_seq,
                            min_retained,
                            memory_epoch=mem_state.epoch,
                        )
                    revoked_since = cur.execute(
                        'SELECT 1 FROM public.cj_v4_revoked_root '
                        ' WHERE scope = %s AND revoked_at >= %s LIMIT 1',
                        (trip_sc, binding_created_at),
                    ).fetchone()
                    if revoked_since is not None:
                        raise CursorExpiredError(
                            turn_id_str,
                            after_seq,
                            min_retained,
                            memory_epoch=mem_state.epoch,
                        )

                ev_rows = cur.execute(
                    'SELECT e.seq, e.event_type, e.payload_ref, e.created_at, '
                    '       p.provenance_complete, p.payload_bytes, p.erased_at, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE (p.expires_at > pg_catalog.clock_timestamp()) END, '
                    '       p.item_root_ids, p.rank_root_ids '
                    '  FROM public.cj_turn_event e '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) '
                    ' WHERE e.scope = %s AND e.turn_id = %s '
                    ' ORDER BY e.seq ASC',
                    (trip_sc, turn_uuid),
                ).fetchall()
                display_map = self._fetch_receipt_display_map(cur, trip_sc, ev_rows)
                rev_cnt_row = cur.execute(
                    'SELECT count(*)::integer FROM public.cj_v4_revoked_root WHERE scope = %s',
                    (trip_sc,),
                ).fetchone()
                fence_epoch = (int(rev_cnt_row[0]) if rev_cnt_row else 0) + (mem_state.epoch or 0)
                replay_locale = self._read_turn_locale(cur, trip_sc, b_row[0])

            replay_eval_now = self._wall_clock() if self._wall_clock is not None else db_now
            if after_seq > 0:
                # WS0-P0-1: if any already-delivered slot (seq <= after_seq) turned tombstone or
                # redacted (e.g. 0044 erasure fence, single-item blanking, or token redaction),
                # refuse incremental replay with 410 Gone so the client refetches /snapshot.
                for prior_row in ev_rows:
                    if prior_row[0] > after_seq:
                        break
                    prior_we, _, _ = self._project_db_event_with_provenance(
                        scope,
                        turn_id_str,
                        prior_row,
                        display_map=display_map,
                        scope_redact_tokens=scope_redact_tokens,
                        now=replay_eval_now,
                        locale=replay_locale,
                    )
                    if prior_we.tombstone or prior_we.redacted:
                        raise CursorExpiredError(
                            turn_id_str,
                            after_seq,
                            min_retained,
                            memory_epoch=mem_state.epoch,
                        )

            timing, _status, terminal, last_seq = self._build_timing_from_db(
                trip_sc, turn_id_str, binding_created_at, ev_rows
            )
            wire_events: list[TurnWireEvent] = []
            emitted_items: set[str] = set()
            emitted_ranks: set[str] = set()
            for row in ev_rows:
                if row[0] <= after_seq:
                    continue
                we, e_items, e_ranks = self._project_db_event_with_provenance(
                    scope,
                    turn_id_str,
                    row,
                    display_map=display_map,
                    scope_redact_tokens=scope_redact_tokens,
                    now=replay_eval_now,
                    locale=replay_locale,
                )
                wire_events.append(we)
                if not we.tombstone:
                    emitted_items.update(e_items)
                    emitted_ranks.update(e_ranks)

            # Record emitted non-tombstone provenance in boundary ledger before releasing shared permit (#11).
            if any(not ev.tombstone for ev in wire_events):
                slot.record_dispatched(
                    DispatchedBoundaryEntry(
                        dispatch_id=f'replay:{turn_id_str}:{after_seq}:{last_seq}',
                        channel=DispatchChannel.SSE_REPLAY,
                        memory_epoch=mem_state.epoch,
                        fence_epoch=fence_epoch,
                        item_root_ids=frozenset(emitted_items),
                        rank_root_ids=frozenset(emitted_ranks),
                        dispatched_at_mono=time.monotonic(),
                        external_target='http_v2_turns_events',
                    )
                )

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

        with self._shared_gate(scope) as slot:
            with self._scoped_tx(scope, read_only=False) as (_conn, cur, msg_sc, trip_sc):
                mem_state = self._read_memory_epoch_under_barrier(cur, msg_sc)
                if mem_state.initialized and mem_state.active is not True:
                    raise MemoryScopeInactiveError('account memory scope is inactive')

                b_row = cur.execute(
                    'SELECT b.turn_id, b.run_ref, b.created_at, f.eid, pg_catalog.clock_timestamp() AS db_now '
                    '  FROM public.cj_turn_binding b '
                    '  JOIN public.cj_focus_frame f ON (f.scope, f.fid) = (b.scope, b.fid) '
                    ' WHERE b.scope = %s AND b.turn_id = %s',
                    (trip_sc, turn_uuid),
                ).fetchone()
                if b_row is None:
                    raise TurnAccessDeniedError('turn unavailable')

                turn_id_str, run_ref, binding_created_at, eid_uuid, snap_db_now = (
                    str(b_row[0]),
                    b_row[1],
                    b_row[2],
                    b_row[3],
                    b_row[4],
                )
                ext_episode_id, saved_locale = self._resolve_turn_meta(cur, trip_sc, b_row[0], eid_uuid)
                live_epoch = mem_state.epoch

                ev_rows = cur.execute(
                    'SELECT e.seq, e.event_type, e.payload_ref, e.created_at, '
                    '       p.provenance_complete, p.payload_bytes, p.erased_at, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE public.cj_v4_payload_visible(p.scope, p.payload_ref) END, '
                    '       CASE WHEN e.payload_ref IS NULL THEN TRUE '
                    '            ELSE (p.expires_at > pg_catalog.clock_timestamp()) END, '
                    '       p.item_root_ids, p.rank_root_ids '
                    '  FROM public.cj_turn_event e '
                    '  LEFT JOIN public.cj_v4_payload_registry p '
                    '    ON (p.scope, p.payload_ref) = (e.scope, e.payload_ref) '
                    ' WHERE e.scope = %s AND e.turn_id = %s '
                    ' ORDER BY e.seq ASC',
                    (trip_sc, turn_uuid),
                ).fetchall()
                display_map = self._fetch_receipt_display_map(cur, trip_sc, ev_rows)
                rev_cnt_row = cur.execute(
                    'SELECT count(*)::integer FROM public.cj_v4_revoked_root WHERE scope = %s',
                    (trip_sc,),
                ).fetchone()
                fence_epoch = (int(rev_cnt_row[0]) if rev_cnt_row else 0) + (live_epoch or 0)

            with self._meta_lock:
                ov = self._overlays.get((trip_sc, turn_id_str))
                min_retained = ov.min_retained_seq if ov is not None else 1
                scope_redact_tokens = tuple(self._redact_tokens_by_scope.get(scope, ()))

            timing, status, terminal, last_seq = self._build_timing_from_db(
                trip_sc, turn_id_str, binding_created_at, ev_rows
            )
            wire_events: list[TurnWireEvent] = []
            emitted_items: set[str] = set()
            emitted_ranks: set[str] = set()
            snap_eval_now = self._wall_clock() if self._wall_clock is not None else snap_db_now
            for row in ev_rows:
                if row[0] < min_retained:
                    continue
                we, e_items, e_ranks = self._project_db_event_with_provenance(
                    scope,
                    turn_id_str,
                    row,
                    display_map=display_map,
                    scope_redact_tokens=scope_redact_tokens,
                    now=snap_eval_now,
                    locale=saved_locale or 'zh',
                )
                wire_events.append(we)
                if not we.tombstone:
                    emitted_items.update(e_items)
                    emitted_ranks.update(e_ranks)

            # Record emitted non-tombstone provenance in boundary ledger before releasing shared permit (#11).
            if any(not ev.tombstone for ev in wire_events):
                slot.record_dispatched(
                    DispatchedBoundaryEntry(
                        dispatch_id=f'snapshot:{turn_id_str}:{last_seq}',
                        channel=DispatchChannel.SSE_REPLAY,
                        memory_epoch=live_epoch,
                        fence_epoch=fence_epoch,
                        item_root_ids=frozenset(emitted_items),
                        rank_root_ids=frozenset(emitted_ranks),
                        dispatched_at_mono=time.monotonic(),
                        external_target='http_v2_turns_snapshot',
                    )
                )

        reconciliation = _reconcile_action_from_events(wire_events, action_id, terminal=terminal)
        return TurnSnapshotResponse(
            turn_id=turn_id_str,
            run_ref=run_ref,
            episode_id=ext_episode_id,
            status=status,
            last_seq=last_seq,
            min_retained_seq=min_retained,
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
