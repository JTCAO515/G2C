"""G2C v4 (Build 109) `/v2/turns` & `/v2/turns/{turn_id}/events` Contract, Engine & FastAPI Router.

Implements spec §1.1, §3.2 (`cj_turn_binding` / `cj_turn_event` / `cj_focus_frame`), §3.3, §5, and §8:
- **`POST /v2/turns`**:
  - Mandatory `request_id` idempotency with **32-byte server-side HMAC `request_mac`** (never low-entropy
    plaintext hashes): same `(scope, request_id)` + same input returns the original `(turn_id, run_ref)`
    idempotently; same `(scope, request_id)` + different input returns **`409 Conflict`**.
  - Strict 1:1 `turn_id <-> run_ref` binding (never creates a second state machine).
  - Per-view generation anti-hijacking `(device_alias, view_id, revision)`: late responses for an older
    revision fall back strictly to their original task record and NEVER overwrite the higher-revision
    active focus frame (Case #06). Immutable frame conflict checks include `memory_epoch` (`None` vs `0`).
  - `memory_epoch` preserves `None` (`NULL` = unobserved `cj_memory_scope` row) distinct from `0`
    (`IS NOT DISTINCT FROM` comparison semantics, Case #12) and rejects `bool` coercion.
  - `focus_refs` permits only minimal opaque handles (rejects raw chat/POI/OCR/allergy prose).
- **`GET /v2/turns/{turn_id}/events?after_seq=<n>`**:
  - Strictly monotonic `seq` cursor resume (`after_seq` or `Last-Event-ID: seq:<n>`).
  - Re-authorizes every replayed event through the current fence / denied-roots set & ref-counted
    short-lived dispatch permit (with bounded timeout + same-thread reentrancy guard, running in
    Starlette worker threadpool so the asyncio event loop NEVER blocks):
    - Withdrawn content or `provenance_complete=False` emits an empty tombstone
      (`tombstone=True, payload=None`, fail-closed, Cases #07/#09/#10) and NEVER pollutes `T_useful`.
    - Committed `'receipt'` events retain authoritative `SAVED` status while redacting withdrawn
      display fields (`redacted=True`, Case #28).
    - Expired/evicted cursors return **`410 Gone`** with a pointer to refetch an authorized snapshot
      (`GET /v2/turns/{turn_id}/snapshot`, Case #16).
  - Single terminal event constraint per `turn_id` (at most 1 `'end'` or `'stop'`).
  - Fail-closed default scope resolver: reads ONLY trusted middleware `request.state.account_scope`
    (never trusts client-spoofable HTTP headers); cross-tenant accesses see uniform 404 (zero oracle).
- **Unified monotonic clock timing (`TurnTimingBreakdown`)**:
  - Explicitly distinguishes `T_useful`, `T_text`, `T_model`, `T_complete`, `T_save`, plus informational
    `client_sent_mono_ms` and segmented server/proxy latencies. Strictly forbids counting `'status'`,
    fenced, or `provenance_complete=False` events toward `T_useful` (Case #24).
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any, Callable, Iterable, Iterator, Literal, Mapping, Protocol
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator, model_validator
from starlette.concurrency import run_in_threadpool

from .sse_direct_token import (
    DEFAULT_SSE_TOKEN_TTL_SECONDS,
    SSE_TOKEN_PREFIX,
    SseConcurrencyLimitError,
    SseDirectTokenService,
    SseStreamTokenError,
    SseStreamTokenNotConfiguredError,
    SseStreamTokenRateLimitError,
)
from .lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_SCHEMA_VERSION,
    AnswerBlockV2ValidationError,
    degrade_expired_answer_blocks,
    is_answer_block_v2_candidate,
    validate_answer_block_v2_batch,
)
from .lio_v4.ports_and_constants import (
    MODE_TO_EPISODE_KIND,
    RECEIPT_AUTHORITATIVE_KEYS,
    REDACTED_RECEIPT_PLACEHOLDER,
    is_readable_useful_payload,
    payload_has_readable_prose,
)

FocusMode = Literal['preview', 'append', 'replace', 'inspect', 'compare', 'edit', 'clarify', 'help']
TurnEventType = Literal['status', 'verified_block', 'proposal', 'receipt', 'end', 'stop']
TurnStatus = Literal['accepted', 'running', 'completed', 'stopped']

TERMINAL_EVENT_TYPES: frozenset[str] = frozenset({'end', 'stop'})
USEFUL_EVENT_TYPES: frozenset[str] = frozenset({'verified_block', 'proposal', 'receipt'})
ALL_EVENT_TYPES: frozenset[str] = frozenset({'status', 'verified_block', 'proposal', 'receipt', 'end', 'stop'})

CITY_KEY_RE = re.compile(r'^[A-Z0-9_-]{1,32}$')
# Aligned 1:1 with PG 0082 & pg_store.py: rejects `/`, whitespace, and leading punctuation.
OPAQUE_HANDLE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$')
OPAQUE_TOKEN_64_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$')
OPAQUE_TOKEN_128_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')
CURSOR_HEADER_RE = re.compile(r'^(?:seq:)?([0-9]{1,12})$')


# ---------------------------------------------------------------------------
# Domain Exceptions (mapped cleanly to HTTP status codes in router)
# ---------------------------------------------------------------------------

class TurnEngineError(Exception):
    """Base error for V4TurnEngine."""


class ScopeRequiredError(TurnEngineError):
    """Missing or unbound tenant scope (fail-closed, Case #22)."""


class TurnAccessDeniedError(TurnEngineError):
    """Cross-tenant or missing turn access (conflated to avoid existence oracle, Case #22)."""


class RequestIdConflictError(TurnEngineError):
    """Same (scope, request_id) reused with a different payload HMAC -> 409 Conflict."""


class FocusRevisionConflictError(TurnEngineError):
    """Attempt to mutate an immutable (scope, device_alias, view_id, revision) frame or spoof binding."""


class CursorExpiredError(TurnEngineError):
    """Requested after_seq is older than retained cursor window -> 410 Gone."""

    def __init__(
        self,
        turn_id: str,
        after_seq: int,
        min_retained_seq: int,
        *,
        memory_epoch: int | None = None,
    ) -> None:
        super().__init__(f'cursor expired for turn {turn_id}: after_seq={after_seq}, min={min_retained_seq}')
        self.turn_id = turn_id
        self.after_seq = after_seq
        self.min_retained_seq = min_retained_seq
        self.memory_epoch = memory_epoch


class TerminalStateViolationError(TurnEngineError):
    """Attempt to append an event after terminal end/stop or emit a second terminal event."""


class DispatchBlockedError(TurnEngineError):
    """Outbound dispatch blocked by epoch/fence re-check under short-lived dispatch permit."""


class MemoryScopeInactiveError(DispatchBlockedError):
    """Account cj_memory_scope row exists with active=false -> fail-closed 403."""


class PermitTimeoutError(TurnEngineError):
    """Bounded wait for short-lived dispatch permit timed out -> 503 Service Busy."""


class PermitReentrancyError(TurnEngineError):
    """Same-thread nested permit acquisition attempted (fail-closed self-deadlock guard)."""


class ServiceGateClosedError(TurnEngineError):
    """Restore fence / pin verification failed; serving traffic is fail-closed (Case #23)."""


class AuthResolutionError(TurnEngineError):
    """Authenticated scope resolution failure with exact fail-closed HTTP mapping (401/403/503)."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# Strictly Typed Request / Response / Event Contracts
# ---------------------------------------------------------------------------

class FocusLegInput(BaseModel):
    model_config = ConfigDict(extra='forbid')

    leg_no: StrictInt = Field(..., ge=1)
    city_key: str = Field(..., min_length=1, max_length=32)

    @field_validator('city_key')
    @classmethod
    def _validate_city_key(cls, value: str) -> str:
        if not CITY_KEY_RE.fullmatch(value):
            raise ValueError(f'city_key must match ^[A-Z0-9_-]{{1,32}}$, got {value!r}')
        return value


class FocusRefsInput(BaseModel):
    """Opaque handle-only focus references (spec §3.2: forbids raw chat/POI/OCR/allergy prose)."""
    model_config = ConfigDict(extra='forbid', populate_by_name=True)

    subject: str | None = None
    selection: str | None = None
    list_ref: str | None = Field(default=None, alias='list')
    pace: str | None = None
    route: str | None = None

    @field_validator('subject', 'selection', 'list_ref', 'pace', 'route')
    @classmethod
    def _validate_opaque_handle(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not OPAQUE_HANDLE_RE.fullmatch(value):
            raise ValueError(
                'focus_refs values must be compact opaque handles (no whitespace or raw prose)'
            )
        return value


class ViewGenerationInput(BaseModel):
    """Per-view monotonic generation tuple `(device_alias, view_id, revision)`."""
    model_config = ConfigDict(extra='forbid')

    device_alias: str = Field(..., min_length=1, max_length=64)
    view_id: str = Field(..., min_length=1, max_length=64)
    revision: StrictInt = Field(..., ge=1)

    @field_validator('device_alias', 'view_id')
    @classmethod
    def _validate_id(cls, value: str) -> str:
        if not OPAQUE_TOKEN_64_RE.fullmatch(value):
            raise ValueError(f'invalid view identifier: {value!r}')
        return value


class TurnCreateRequest(BaseModel):
    """`POST /v2/turns` request contract (StrictInt rejects bool coercion on epoch/revision)."""
    model_config = ConfigDict(extra='forbid')

    request_id: str = Field(..., min_length=1, max_length=128)
    episode_id: str = Field(..., min_length=1, max_length=128)
    journey_id: str | None = Field(default=None, max_length=128)
    mode: FocusMode
    view: ViewGenerationInput
    legs: list[FocusLegInput] = Field(default_factory=list, max_length=16)
    focus_refs: FocusRefsInput = Field(default_factory=FocusRefsInput)
    memory_epoch: StrictInt | None = Field(default=None, ge=0)
    locale: str = Field(default='zh', min_length=2, max_length=16)
    input_ref: str = Field(..., min_length=1, max_length=128)
    action_id: str | None = Field(default=None, max_length=128)
    expected_journey_version: StrictInt | None = Field(default=None, ge=0)
    client_sent_mono_ms: float | None = Field(default=None, ge=0.0)

    @field_validator('request_id', 'episode_id', 'input_ref')
    @classmethod
    def _validate_opaque_ids(cls, value: str) -> str:
        if not OPAQUE_TOKEN_128_RE.fullmatch(value):
            raise ValueError(f'identifier must match ^[A-Za-z0-9][A-Za-z0-9_.:-]{{0,127}}$, got {value!r}')
        return value

    @field_validator('journey_id', 'action_id')
    @classmethod
    def _validate_optional_opaque_ids(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not OPAQUE_TOKEN_128_RE.fullmatch(value):
            raise ValueError(f'optional identifier must match ^[A-Za-z0-9][A-Za-z0-9_.:-]{{0,127}}$, got {value!r}')
        return value

    @field_validator('legs')
    @classmethod
    def _validate_legs_sequential(cls, legs: list[FocusLegInput]) -> list[FocusLegInput]:
        if len(legs) > 16:
            raise ValueError('legs must contain at most 16 items')
        for idx, leg in enumerate(legs, start=1):
            if leg.leg_no != idx:
                raise ValueError(f'legs must have sequential leg_no starting at 1; index {idx} had {leg.leg_no}')
        serialized = json.dumps(
            [{'leg_no': leg.leg_no, 'city_key': leg.city_key} for leg in legs],
            separators=(',', ':'),
        ).encode('utf-8')
        if len(serialized) > 4096:
            raise ValueError('legs serialized JSON must not exceed 4096 bytes')
        return legs

    @field_validator('client_sent_mono_ms', mode='before')
    @classmethod
    def _reject_bool_mono_ms(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError('client_sent_mono_ms must be numeric, not bool')
        return value

    @model_validator(mode='after')
    def _validate_journey_binding_for_mutating_modes(self) -> 'TurnCreateRequest':
        if self.mode in ('append', 'replace', 'edit') and not self.journey_id:
            raise ValueError(f'mode={self.mode!r} requires an explicit journey_id target')
        return self


class TurnTimingBreakdown(BaseModel):
    """Unified monotonic-clock end-to-end latency breakdown (spec §5).

    IRON RULE: `status` events, skeletons, fenced events, and `provenance_complete=False` events
    NEVER set `t_useful_ms` or `t_text_ms`. Server timings are computed strictly on server
    monotonic clock (never subtracting uncalibrated `client_sent_mono_ms`).
    """
    model_config = ConfigDict(extra='forbid')

    accepted_mono_ms: float
    client_sent_mono_ms: float | None = None
    # Core traveler-facing monotonic milestones (ms elapsed from accepted_mono_ms)
    t_useful_ms: float | None = None
    t_text_ms: float | None = None
    t_model_ms: float | None = None
    t_complete_ms: float | None = None
    t_save_ms: float | None = None
    has_useful_output: bool = False
    status_events_count: int = 0
    verified_block_count: int = 0
    # Fine-grained server/proxy/client segment timings (ms)
    queue_wait_ms: float | None = None
    pg_ms: float | None = None
    ledger_wait_ms: float | None = None
    ledger_exec_ms: float | None = None
    tool_ms: float | None = None
    connect_ms: float | None = None
    model_first_byte_ms: float | None = None
    verify_ms: float | None = None
    commit_ms: float | None = None
    proxy_first_chunk_ms: float | None = None
    client_render_ms: float | None = None


class TurnCreateResponse(BaseModel):
    """`POST /v2/turns` response contract."""
    model_config = ConfigDict(extra='forbid')

    turn_id: str
    run_ref: str
    request_id: str
    episode_id: str
    idempotent_replay: bool
    focus_frame_id: str
    focus_applied: bool
    routed_to_origin_task: bool
    active_view_revision: int
    active_focus_frame_id: str
    status: TurnStatus
    memory_epoch: StrictInt | None = Field(default=None, ge=0)
    timing: TurnTimingBreakdown


class TurnWireEvent(BaseModel):
    """Wire event emitted by `GET /v2/turns/{turn_id}/events` (SSE or JSON)."""
    model_config = ConfigDict(extra='forbid')

    turn_id: str
    seq: StrictInt = Field(..., ge=1)
    event_type: TurnEventType
    cursor: str
    tombstone: bool = False
    redacted: bool = False
    payload: dict[str, Any] | None = None

    @field_validator('payload')
    @classmethod
    def _validate_tombstone_empty_payload(cls, value: dict[str, Any] | None, info: Any) -> dict[str, Any] | None:
        if info.data.get('tombstone') is True and value is not None:
            raise ValueError('tombstone events MUST have payload=None')
        return value


class TurnEventsReplayResponse(BaseModel):
    """JSON replay envelope for `GET /v2/turns/{turn_id}/events`."""
    model_config = ConfigDict(extra='forbid')

    turn_id: str
    after_seq: StrictInt = Field(..., ge=0)
    last_seq: StrictInt = Field(..., ge=0)
    terminal: bool
    events: list[TurnWireEvent]
    timing: TurnTimingBreakdown


class TurnSnapshotResponse(BaseModel):
    """Authorized snapshot fallback returned after 410 Gone cursor expiry or UNKNOWN action reconciliation."""
    model_config = ConfigDict(extra='forbid')

    turn_id: str
    run_ref: str
    episode_id: str
    status: TurnStatus
    last_seq: StrictInt
    min_retained_seq: StrictInt = Field(default=1, ge=1)
    memory_epoch: StrictInt | None = Field(default=None, ge=0)
    events: list[TurnWireEvent]
    timing: TurnTimingBreakdown
    action_reconciliation: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Ref-Counted Short-Lived Dispatch Permit & Fence Re-Authorization Protocol
# ---------------------------------------------------------------------------

@dataclass
class _ScopeEntry:
    lock: '_ScopePermitLock'
    refcount: int = 0


class DispatchPermitCoordinator:
    """Per-scope readers-writer short-lived dispatch permit (spec §3.3).

    Hardening:
    - Reference-counted `_scopes` map evicts idle scopes when `refcount == 0` (zero memory leak).
    - Bounded wait timeout (`default_timeout_seconds`) raises `PermitTimeoutError` instead of hanging.
    - Same-thread nested acquisition guard raises `PermitReentrancyError` (prevents self-deadlock).
    """

    def __init__(self, *, default_timeout_seconds: float = 5.0) -> None:
        if default_timeout_seconds <= 0:
            raise ValueError('default_timeout_seconds must be > 0')
        self._default_timeout = float(default_timeout_seconds)
        self._guard = threading.Lock()
        self._scopes: dict[str, _ScopeEntry] = {}

    @property
    def active_scope_count(self) -> int:
        with self._guard:
            return len(self._scopes)

    def _checkout(self, scope: str) -> '_ScopePermitLock':
        with self._guard:
            entry = self._scopes.get(scope)
            if entry is None:
                entry = _ScopeEntry(lock=_ScopePermitLock())
                self._scopes[scope] = entry
            entry.refcount += 1
            return entry.lock

    def _checkin(self, scope: str) -> None:
        with self._guard:
            entry = self._scopes.get(scope)
            if entry is None:
                return
            entry.refcount -= 1
            if entry.refcount <= 0:
                self._scopes.pop(scope, None)

    @contextmanager
    def shared(self, scope: str, *, timeout: float | None = None) -> Iterator[None]:
        eff_timeout = self._default_timeout if timeout is None else float(timeout)
        sl = self._checkout(scope)
        acquired = False
        try:
            sl.acquire_shared(timeout=eff_timeout)
            acquired = True
            yield
        finally:
            if acquired:
                sl.release_shared()
            self._checkin(scope)

    @contextmanager
    def exclusive(self, scope: str, *, timeout: float | None = None) -> Iterator[None]:
        eff_timeout = self._default_timeout if timeout is None else float(timeout)
        sl = self._checkout(scope)
        acquired = False
        try:
            sl.acquire_exclusive(timeout=eff_timeout)
            acquired = True
            yield
        finally:
            if acquired:
                sl.release_exclusive()
            self._checkin(scope)


class _ScopePermitLock:
    """Writer-preferring RWLock with bounded timeout and same-thread reentrancy guard."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._reader_threads: set[int] = set()
        self._writers_waiting = 0
        self._writer_active = False
        self._writer_thread: int | None = None

    def acquire_shared(self, *, timeout: float) -> None:
        tid = threading.get_ident()
        deadline = time.monotonic() + timeout
        with self._cond:
            if self._writer_thread == tid or tid in self._reader_threads:
                raise PermitReentrancyError('same-thread nested permit acquisition forbidden')
            while self._writer_active or self._writers_waiting > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise PermitTimeoutError('timed out waiting for shared dispatch permit')
                self._cond.wait(timeout=remaining)
            self._readers += 1
            self._reader_threads.add(tid)

    def release_shared(self) -> None:
        tid = threading.get_ident()
        with self._cond:
            self._readers -= 1
            self._reader_threads.discard(tid)
            if self._readers == 0:
                self._cond.notify_all()

    def acquire_exclusive(self, *, timeout: float) -> None:
        tid = threading.get_ident()
        deadline = time.monotonic() + timeout
        with self._cond:
            if self._writer_thread == tid or tid in self._reader_threads:
                raise PermitReentrancyError('same-thread nested/upgraded exclusive permit acquisition forbidden')
            self._writers_waiting += 1
            try:
                while self._writer_active or self._readers > 0:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise PermitTimeoutError('timed out waiting for exclusive withdrawal permit')
                    self._cond.wait(timeout=remaining)
                self._writer_active = True
                self._writer_thread = tid
            finally:
                self._writers_waiting -= 1
                if not self._writer_active and self._writers_waiting == 0:
                    self._cond.notify_all()

    def release_exclusive(self) -> None:
        with self._cond:
            self._writer_active = False
            self._writer_thread = None
            self._cond.notify_all()


@dataclass(frozen=True)
class FenceSnapshot:
    scope: str
    memory_epoch: int | None  # None = cj_memory_scope row unobserved (distinct from 0)
    denied_roots: frozenset[str] = frozenset()
    service_open: bool = True


class FenceAuthorizer(Protocol):
    """Protocol for current-fence & root-closure re-authorization on dispatch and SSE replay."""

    def snapshot(self, scope: str) -> FenceSnapshot: ...

    def redact_committed_receipt(
        self,
        scope: str,
        payload: Mapping[str, Any],
        denied_roots: frozenset[str],
    ) -> tuple[dict[str, Any], bool]: ...


class InMemoryFenceAuthorizer:
    """Reference in-memory fence authorizer implementing flat root-closure checks & epoch bumps."""

    def __init__(self, permits: DispatchPermitCoordinator | None = None) -> None:
        self._permits = permits or DispatchPermitCoordinator()
        self._lock = threading.Lock()
        self._epochs: dict[str, int | None] = {}
        self._denied_roots: dict[str, set[str]] = {}
        self._service_open: bool = True

    @property
    def permits(self) -> DispatchPermitCoordinator:
        return self._permits

    def set_service_open(self, is_open: bool) -> None:
        with self._lock:
            self._service_open = bool(is_open)

    def get_epoch(self, scope: str) -> int | None:
        with self._lock:
            return self._epochs.get(scope, None)

    def initialize_epoch(self, scope: str, epoch: int = 1) -> int:
        if type(epoch) is not int or epoch < 0:
            raise ValueError('epoch must be int >= 0')
        with self._permits.exclusive(scope):
            with self._lock:
                self._epochs[scope] = epoch
                return epoch

    def revoke_roots(self, scope: str, root_ids: Iterable[str]) -> int:
        """Atomically install irreversible deny roots & bump memory_epoch under exclusive permit."""
        with self._permits.exclusive(scope):
            with self._lock:
                current = self._epochs.get(scope)
                next_epoch = 1 if current is None else current + 1
                self._epochs[scope] = next_epoch
                self._denied_roots.setdefault(scope, set()).update(root_ids)
                return next_epoch

    def snapshot(self, scope: str) -> FenceSnapshot:
        with self._lock:
            return FenceSnapshot(
                scope=scope,
                memory_epoch=self._epochs.get(scope, None),
                denied_roots=frozenset(self._denied_roots.get(scope, ())),
                service_open=self._service_open,
            )

    def redact_committed_receipt(
        self,
        scope: str,
        payload: Mapping[str, Any],
        denied_roots: frozenset[str],
    ) -> tuple[dict[str, Any], bool]:
        """Preserve authoritative SAVED status while stripping withdrawn display fields (Case #28 / P03)."""
        _ = (scope, denied_roots)
        safe: dict[str, Any] = {}
        for key in RECEIPT_AUTHORITATIVE_KEYS:
            if key in payload:
                safe[key] = copy.deepcopy(payload[key])
        safe['display_redacted'] = True
        safe['display_summary'] = REDACTED_RECEIPT_PLACEHOLDER
        return safe, True


# ---------------------------------------------------------------------------
# Internal Immutable Records (mirroring cj_focus_frame / cj_turn_binding / cj_turn_event)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FocusFrameRecord:
    scope: str
    fid: str
    eid: str
    device_alias: str
    view_id: str
    revision: int
    mode: FocusMode
    memory_epoch: int | None
    legs: tuple[tuple[int, str], ...]
    focus_refs: Mapping[str, str]
    created_at: str


@dataclass(frozen=True)
class TurnBindingRecord:
    """Mirrors `cj_turn_binding`: 32-byte HMAC request_mac, 1:1 turn_id <-> run_ref."""
    scope: str
    turn_id: str
    run_ref: str
    request_id: str
    request_mac: bytes  # exact 32-byte server HMAC-SHA256
    episode_id: str
    journey_id: str | None
    focus_frame_id: str
    focus_applied: bool
    routed_to_origin_task: bool
    view_device_alias: str
    view_id: str
    view_revision: int
    memory_epoch: int | None
    locale: str
    created_at: str

    def __post_init__(self) -> None:
        if not isinstance(self.request_mac, bytes) or len(self.request_mac) != 32:
            raise ValueError('request_mac MUST be an exact 32-byte server-side HMAC digest')


@dataclass(frozen=True)
class StoredTurnEvent:
    """Mirrors `cj_turn_event`: opaque payload_ref + flattened item/rank root closures."""
    scope: str
    turn_id: str
    seq: int
    event_type: TurnEventType
    payload_ref: str | None
    item_root_ids: frozenset[str]
    rank_root_ids: frozenset[str]
    provenance_complete: bool
    created_mono_ms: float
    created_at: str
    source_memory_epoch: int | None = None


@dataclass
class _TurnRuntimeState:
    binding: TurnBindingRecord
    status: TurnStatus
    accepted_mono_ms: float
    client_sent_mono_ms: float | None = None
    events: list[StoredTurnEvent] = field(default_factory=list)
    min_retained_seq: int = 1
    cursor_expires_mono_ms: float | None = None
    terminal_emitted: bool = False
    # Timing milestones (monotonic ms)
    t_useful_ms: float | None = None
    t_text_ms: float | None = None
    t_model_ms: float | None = None
    t_complete_ms: float | None = None
    t_save_ms: float | None = None
    status_events_count: int = 0
    verified_block_count: int = 0
    segments: dict[str, float] = field(default_factory=dict)
    writer_lock: threading.Lock = field(default_factory=threading.Lock)

    def build_timing(self) -> TurnTimingBreakdown:
        return TurnTimingBreakdown(
            accepted_mono_ms=self.accepted_mono_ms,
            client_sent_mono_ms=self.client_sent_mono_ms,
            t_useful_ms=self.t_useful_ms,
            t_text_ms=self.t_text_ms,
            t_model_ms=self.t_model_ms,
            t_complete_ms=self.t_complete_ms,
            t_save_ms=self.t_save_ms,
            has_useful_output=self.t_useful_ms is not None,
            status_events_count=self.status_events_count,
            verified_block_count=self.verified_block_count,
            queue_wait_ms=self.segments.get('queue_wait_ms'),
            pg_ms=self.segments.get('pg_ms'),
            ledger_wait_ms=self.segments.get('ledger_wait_ms'),
            ledger_exec_ms=self.segments.get('ledger_exec_ms'),
            tool_ms=self.segments.get('tool_ms'),
            connect_ms=self.segments.get('connect_ms'),
            model_first_byte_ms=self.segments.get('model_first_byte_ms'),
            verify_ms=self.segments.get('verify_ms'),
            commit_ms=self.segments.get('commit_ms'),
            proxy_first_chunk_ms=self.segments.get('proxy_first_chunk_ms'),
            client_render_ms=self.segments.get('client_render_ms'),
        )


# ---------------------------------------------------------------------------
# Client / Gateway Out-of-Order & Duplicate Sequence Reconciler (Cases #16 / P01-P06 / R03-R04)
# ---------------------------------------------------------------------------

def _wire_restriction_rank(event: TurnWireEvent) -> int:
    if event.tombstone:
        return 2
    if event.redacted:
        return 1
    return 0


class CursorStreamReconciler:
    """Strictly ordered reconciler with monotonic epoch gate, one-way tombstone lattice,
    contiguous-prefix gap guard (`[1, 3]` stops at `1`), and same-seq conflict fail-closed."""

    def __init__(self, *, initial_memory_epoch: int | None = None, turn_id: str | None = None) -> None:
        self.turn_id: str | None = turn_id
        self.last_known_memory_epoch: int | None = initial_memory_epoch
        self.last_applied_seq: int = 0
        self.applied_events: list[TurnWireEvent] = []
        self._applied_by_seq: dict[int, int] = {}
        self._buffered: dict[int, TurnWireEvent] = {}
        self._tombstoned_seqs: set[int] = set()
        self._redacted_seqs: set[int] = set()
        self.terminal_reached: bool = False
        self.duplicate_count: int = 0
        self.out_of_order_count: int = 0
        self.stale_epoch_rejected_count: int = 0
        self.sequence_conflict_count: int = 0
        self.needs_resync: bool = False
        self.missing_gap_seqs: list[int] = []

    def _record_restriction(self, event: TurnWireEvent) -> None:
        if event.tombstone:
            self._tombstoned_seqs.add(event.seq)
            self._redacted_seqs.discard(event.seq)
        elif event.redacted:
            self._redacted_seqs.add(event.seq)

    def _existing_rank(self, seq: int, event: TurnWireEvent | None) -> int:
        rank = _wire_restriction_rank(event) if event is not None else 0
        if seq in self._tombstoned_seqs:
            rank = max(rank, 2)
        elif seq in self._redacted_seqs:
            rank = max(rank, 1)
        return rank

    def clear_buffer(self) -> None:
        self._buffered.clear()

    def ingest(self, event: TurnWireEvent) -> list[TurnWireEvent]:
        """Ingest one wire event; returns newly applied contiguous events or in-place fence upgrades."""
        if self.turn_id is not None and event.turn_id != self.turn_id:
            self.sequence_conflict_count += 1
            self.needs_resync = True
            return []
        in_rank = _wire_restriction_rank(event)

        if event.seq in self._applied_by_seq:
            idx = self._applied_by_seq[event.seq]
            prev = self.applied_events[idx]
            prev_rank = self._existing_rank(event.seq, prev)
            if in_rank > prev_rank:
                self.applied_events[idx] = event
                self._record_restriction(event)
                if event.event_type in TERMINAL_EVENT_TYPES:
                    self.terminal_reached = True
                return [event]
            if in_rank < prev_rank:
                self.sequence_conflict_count += 1
                self.needs_resync = True
                return []
            if prev == event:
                self.duplicate_count += 1
                return []
            self.sequence_conflict_count += 1
            self.needs_resync = True
            return []

        if event.seq in self._buffered:
            prev_buf = self._buffered[event.seq]
            prev_rank = self._existing_rank(event.seq, prev_buf)
            if in_rank > prev_rank:
                self._buffered[event.seq] = event
                self._record_restriction(event)
                return []
            if in_rank < prev_rank:
                self.sequence_conflict_count += 1
                self.needs_resync = True
                return []
            if prev_buf == event:
                self.duplicate_count += 1
                return []
            self.sequence_conflict_count += 1
            self.needs_resync = True
            return []

        if (event.seq in self._tombstoned_seqs and in_rank < 2) or (
            event.seq in self._redacted_seqs and in_rank < 1
        ):
            self.sequence_conflict_count += 1
            self.needs_resync = True
            return []

        if self.terminal_reached or event.seq <= self.last_applied_seq:
            self.duplicate_count += 1
            return []
        if event.seq > self.last_applied_seq + 1:
            self.out_of_order_count += 1
            self._buffered[event.seq] = event
            self._record_restriction(event)
            return []
        newly_applied: list[TurnWireEvent] = []
        self._buffered[event.seq] = event
        while (self.last_applied_seq + 1) in self._buffered:
            if self.terminal_reached:
                self._buffered.clear()
                break
            nxt = self._buffered.pop(self.last_applied_seq + 1)
            self.last_applied_seq = nxt.seq
            self._applied_by_seq[nxt.seq] = len(self.applied_events)
            self.applied_events.append(nxt)
            self._record_restriction(nxt)
            newly_applied.append(nxt)
            if nxt.event_type in TERMINAL_EVENT_TYPES:
                self.terminal_reached = True
                self._buffered.clear()
                break
        return newly_applied

    def apply_snapshot(self, snapshot: TurnSnapshotResponse) -> dict[str, Any]:
        """Apply an authorized snapshot with strict monotonic epoch & contiguous-prefix gap checks."""
        if self.turn_id is not None and snapshot.turn_id != self.turn_id:
            self.sequence_conflict_count += 1
            self.needs_resync = True
            return {'stale_epoch_rejected': False, 'has_internal_gap': False, 'has_sequence_conflict': True, 'needs_resync': True, 'missing_seqs': []}

        if self.last_known_memory_epoch is not None and (
            snapshot.memory_epoch is None or snapshot.memory_epoch < self.last_known_memory_epoch
        ):
            self.stale_epoch_rejected_count += 1
            return {'stale_epoch_rejected': True, 'has_internal_gap': False, 'has_sequence_conflict': False, 'needs_resync': False, 'missing_seqs': []}

        self._buffered.clear()
        raw_sorted = sorted(snapshot.events, key=lambda e: e.seq)
        deduped: list[TurnWireEvent] = []
        for ev in raw_sorted:
            if deduped and deduped[-1].seq == ev.seq:
                if deduped[-1] == ev:
                    continue
                self.sequence_conflict_count += 1
                self.needs_resync = True
                return {'stale_epoch_rejected': False, 'has_internal_gap': False, 'has_sequence_conflict': True, 'needs_resync': True, 'missing_seqs': []}
            deduped.append(ev)

        window_start = snapshot.min_retained_seq if snapshot.min_retained_seq >= 1 else 1

        # P1-1 / R03: Symmetric 410 pre-window fail-closed purge on retention eviction with unknown or drifted epoch.
        epoch_drifted_or_unknown = (
            self.last_known_memory_epoch is None
            or snapshot.memory_epoch != self.last_known_memory_epoch
        )
        pre_window_reconciled: list[TurnWireEvent] = []
        if window_start > 1 and epoch_drifted_or_unknown:
            for idx, existing in enumerate(self.applied_events):
                if existing.seq >= window_start:
                    continue
                if existing.event_type == 'receipt' and not existing.tombstone and not existing.redacted:
                    raw = existing.payload or {}
                    safe_payload: dict[str, Any] = {
                        k: copy.deepcopy(raw[k])
                        for k in RECEIPT_AUTHORITATIVE_KEYS
                        if k in raw
                    }
                    safe_payload['display_redacted'] = True
                    safe_payload['display_summary'] = REDACTED_RECEIPT_PLACEHOLDER
                    redacted_ev = TurnWireEvent(
                        turn_id=existing.turn_id,
                        seq=existing.seq,
                        event_type='receipt',
                        cursor=existing.cursor,
                        tombstone=False,
                        redacted=True,
                        payload=safe_payload,
                    )
                    self.applied_events[idx] = redacted_ev
                    self._record_restriction(redacted_ev)
                    pre_window_reconciled.append(redacted_ev)
                elif existing.event_type != 'status' and not existing.tombstone:
                    tomb_ev = TurnWireEvent(
                        turn_id=existing.turn_id,
                        seq=existing.seq,
                        event_type=existing.event_type,
                        cursor=existing.cursor,
                        tombstone=True,
                        redacted=False,
                        payload=None,
                    )
                    self.applied_events[idx] = tomb_ev
                    self._record_restriction(tomb_ev)
                    pre_window_reconciled.append(tomb_ev)

        contiguous: list[TurnWireEvent] = []
        missing: list[int] = []
        has_gap = False
        if not deduped:
            if snapshot.last_seq > self.last_applied_seq:
                has_gap = True
                missing = list(range(max(window_start, self.last_applied_seq + 1), snapshot.last_seq + 1))
        else:
            expected = window_start
            if deduped[0].seq > expected:
                has_gap = True
                unapplied_missing = [s for s in range(expected, deduped[0].seq) if s not in self._applied_by_seq]
                missing = unapplied_missing or list(range(expected, deduped[0].seq))
            else:
                for ev in deduped:
                    if ev.seq == expected:
                        contiguous.append(ev)
                        expected += 1
                    elif ev.seq > expected:
                        has_gap = True
                        missing = list(range(expected, ev.seq))
                        break
                if not has_gap and snapshot.last_seq >= expected:
                    has_gap = True
                    missing = list(range(expected, snapshot.last_seq + 1))

        has_conflict = False
        max_safe = self.last_applied_seq
        for ev in contiguous:
            in_rank = _wire_restriction_rank(ev)
            if ev.seq in self._applied_by_seq:
                idx = self._applied_by_seq[ev.seq]
                prev = self.applied_events[idx]
                prev_rank = self._existing_rank(ev.seq, prev)
                if in_rank > prev_rank:
                    self.applied_events[idx] = ev
                    self._record_restriction(ev)
                elif in_rank < prev_rank or prev != ev:
                    has_conflict = True
                    self.sequence_conflict_count += 1
                    break
                max_safe = max(max_safe, ev.seq)
            else:
                if self.terminal_reached:
                    break
                if (ev.seq in self._tombstoned_seqs and in_rank < 2) or (
                    ev.seq in self._redacted_seqs and in_rank < 1
                ):
                    has_conflict = True
                    self.sequence_conflict_count += 1
                    break
                self.applied_events.append(ev)
                self._record_restriction(ev)
                max_safe = max(max_safe, ev.seq)
                if ev.event_type in TERMINAL_EVENT_TYPES:
                    self.terminal_reached = True

        self.applied_events.sort(key=lambda e: e.seq)
        self._applied_by_seq = {e.seq: i for i, e in enumerate(self.applied_events)}
        self.last_applied_seq = max(self.last_applied_seq, max_safe)
        if snapshot.memory_epoch is not None:
            self.last_known_memory_epoch = (
                max(self.last_known_memory_epoch, snapshot.memory_epoch)
                if self.last_known_memory_epoch is not None
                else snapshot.memory_epoch
            )
        self.needs_resync = has_gap or has_conflict
        self.missing_gap_seqs = list(missing)
        if not self.needs_resync and snapshot.status in ('completed', 'stopped') and self.last_applied_seq >= snapshot.last_seq:
            self.terminal_reached = True
        return {
            'stale_epoch_rejected': False,
            'has_internal_gap': has_gap,
            'has_sequence_conflict': has_conflict,
            'needs_resync': self.needs_resync,
            'missing_seqs': list(missing),
            'pre_window_fail_closed_triggered': bool(pre_window_reconciled),
            'reconciled_pre_window_events': pre_window_reconciled,
        }

    @property
    def resume_after_seq(self) -> int:
        return self.last_applied_seq

    @property
    def pending_seqs(self) -> tuple[int, ...]:
        return tuple(sorted(self._buffered.keys()))


# ---------------------------------------------------------------------------
# Protocol-Agnostic Turn Service Engine (`V4TurnEngine`)
# ---------------------------------------------------------------------------

def compute_request_mac(mac_key: bytes, scope: str, req: TurnCreateRequest) -> bytes:
    """Compute exact 32-byte server-side HMAC-SHA256 over the canonicalized turn request."""
    if not isinstance(mac_key, bytes) or len(mac_key) < 32:
        raise ValueError('server mac_key must be >= 32 bytes')
    canonical_obj = {
        'scope': scope,
        'request_id': req.request_id,
        'episode_id': req.episode_id,
        'journey_id': req.journey_id,
        'mode': req.mode,
        'view': {
            'device_alias': req.view.device_alias,
            'view_id': req.view.view_id,
            'revision': req.view.revision,
        },
        'legs': [[leg.leg_no, leg.city_key] for leg in req.legs],
        'focus_refs': req.focus_refs.model_dump(by_alias=True),
        'memory_epoch': None if req.memory_epoch is None else int(req.memory_epoch),
        'locale': req.locale,
        'input_ref': req.input_ref,
        'action_id': req.action_id,
        'expected_journey_version': req.expected_journey_version,
    }
    raw = json.dumps(canonical_obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    digest = hmac.new(mac_key, raw, hashlib.sha256).digest()
    assert len(digest) == 32
    return digest


def _default_mono_ms() -> float:
    return time.monotonic_ns() / 1_000_000.0


def _default_utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _epochs_equal(a: int | None, b: int | None) -> bool:
    """SQL `IS NOT DISTINCT FROM` equality for `memory_epoch` (None != 0)."""
    return (a is None and b is None) or (type(a) is int and type(b) is int and a == b)


class V4TurnEngine:
    """Protocol-agnostic Build 109 `/v2/turns` state & event engine."""

    def __init__(
        self,
        *,
        mac_key: bytes | None = None,
        fence_authorizer: FenceAuthorizer | None = None,
        permits: DispatchPermitCoordinator | None = None,
        mono_clock_ms: Callable[[], float] = _default_mono_ms,
        wall_clock: Callable[[], datetime] = _default_utc_now,
        default_cursor_ttl_ms: float | None = None,
        execution_bridge: Any | None = None,
        planner: Any | None = None,
    ) -> None:
        self._mac_key: bytes = mac_key if mac_key is not None else secrets.token_bytes(32)
        if len(self._mac_key) < 32:
            raise ValueError('mac_key must be at least 32 bytes')

        # P1-3: Never silently split permit coordinators between fence_authorizer and engine!
        fence_permits = getattr(fence_authorizer, 'permits', None) if fence_authorizer is not None else None
        if permits is not None and fence_permits is not None and permits is not fence_permits:
            raise ValueError('explicit permits must be the same instance as fence_authorizer.permits')
        if permits is not None:
            self._permits = permits
        elif isinstance(fence_permits, DispatchPermitCoordinator):
            self._permits = fence_permits
        else:
            self._permits = DispatchPermitCoordinator()

        self._fence: FenceAuthorizer = (
            fence_authorizer if fence_authorizer is not None else InMemoryFenceAuthorizer(self._permits)
        )
        self._mono_ms = mono_clock_ms
        self._wall_clock = wall_clock
        self._default_cursor_ttl_ms = default_cursor_ttl_ms
        self._execution_bridge: Any | None = execution_bridge
        self._planner: Any | None = planner

        self._lock = threading.Lock()
        self._bindings_by_req: dict[tuple[str, str], TurnBindingRecord] = {}
        self._turn_by_run: dict[tuple[str, str], str] = {}
        self._turns: dict[str, _TurnRuntimeState] = {}
        self._payloads: dict[tuple[str, str], dict[str, Any]] = {}
        self._episodes: dict[tuple[str, str], tuple[str, str | None]] = {}
        self._authorized_journeys: dict[str, set[str]] = {}
        self._require_registered_journeys: bool = False
        self._focus_frames: dict[tuple[str, str, str, int], FocusFrameRecord] = {}
        self._active_view_focus: dict[tuple[str, str, str], FocusFrameRecord] = {}

    def register_journey(self, scope: str, journey_id: str) -> None:
        """Register an authorized journey for `scope` (enables strict R01 journey ownership checks)."""
        scope = self._require_scope(scope)
        with self._lock:
            self._require_registered_journeys = True
            self._authorized_journeys.setdefault(scope, set()).add(journey_id)

    @property
    def permits(self) -> DispatchPermitCoordinator:
        return self._permits

    @property
    def fence(self) -> FenceAuthorizer:
        return self._fence

    @property
    def execution_bridge(self) -> Any | None:
        return self._execution_bridge

    def attach_execution_bridge(self, bridge: Any) -> None:
        """Inject a `V4ExecutionBridge` orchestrating dual-track planning & `T_useful` telemetry."""
        self._execution_bridge = bridge

    def read_fence_snapshot(self, scope: str, *, check_roots: Iterable[str] = ()) -> FenceSnapshot:
        """Read current live fence snapshot (common protocol shared with `PgV4TurnStore`)."""
        _ = check_roots
        return self._fence.snapshot(self._require_scope(scope))

    def _resolve_execution_bridge(self) -> Any:
        if self._execution_bridge is not None:
            return self._execution_bridge
        from .lio_v4.execution_bridge import V4ExecutionBridge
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
        """Run dual-track planning through the injected `V4ExecutionBridge` for an existing turn."""
        bridge = self._resolve_execution_bridge()
        return bridge.execute_plan_for_turn(self, scope, turn_id, plan_request, **kwargs)

    def create_and_execute_plan_turn(
        self,
        scope: str,
        req: TurnCreateRequest,
        plan_request: Any = None,
        **kwargs: Any,
    ) -> tuple[TurnCreateResponse, Any]:
        """Idempotently create a turn and execute dual-track planning through `V4ExecutionBridge`."""
        bridge = self._resolve_execution_bridge()
        return bridge.create_and_execute_plan_turn(self, scope, req, plan_request=plan_request, **kwargs)

    def _require_scope(self, scope: str | None) -> str:
        if not scope or not isinstance(scope, str) or not scope.strip():
            raise ScopeRequiredError('explicit authenticated tenant scope required')
        return scope.strip()

    def _check_service_open(self, scope: str) -> FenceSnapshot:
        snap = self._fence.snapshot(scope)
        if not snap.service_open:
            raise ServiceGateClosedError('service fail-closed: restore fence or pin reconciliation pending')
        return snap

    def active_focus(self, scope: str, device_alias: str, view_id: str) -> FocusFrameRecord | None:
        scope = self._require_scope(scope)
        with self._lock:
            return self._active_view_focus.get((scope, device_alias, view_id))

    def get_binding(self, scope: str, turn_id: str) -> TurnBindingRecord:
        scope = self._require_scope(scope)
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')
            return rt.binding

    def create_turn(self, scope: str, req: TurnCreateRequest) -> TurnCreateResponse:
        """Idempotently create or replay a turn binding + per-view focus frame."""
        scope = self._require_scope(scope)
        self._check_service_open(scope)
        incoming_mac = compute_request_mac(self._mac_key, scope, req)
        now_mono = self._mono_ms()
        now_iso = self._wall_clock().isoformat()

        replay_tuple: tuple[TurnBindingRecord, _TurnRuntimeState, int, str] | None = None
        created_resp: TurnCreateResponse | None = None

        with self._lock:
            req_key = (scope, req.request_id)
            existing = self._bindings_by_req.get(req_key)
            if existing is not None:
                if not hmac.compare_digest(existing.request_mac, incoming_mac):
                    raise RequestIdConflictError(
                        f'request_id {req.request_id!r} already bound to different input'
                    )
                rt = self._turns[existing.turn_id]
                active_frame = self._active_view_focus.get(
                    (scope, existing.view_device_alias, existing.view_id)
                )
                active_rev = active_frame.revision if active_frame is not None else existing.view_revision
                active_fid = active_frame.fid if active_frame is not None else existing.focus_frame_id
                # P1-3: defer reading mutable rt.status/timing until AFTER self._lock is released
                replay_tuple = (existing, rt, active_rev, active_fid)
            else:
                if (
                    req.journey_id is not None
                    and self._require_registered_journeys
                    and req.journey_id not in self._authorized_journeys.get(scope, ())
                ):
                    raise TurnAccessDeniedError('referenced journey unavailable in current scope')

                # P09 / R01 parity with PG `pg_store.py:1880-1886`: enforce immutable (episode_kind, journey_id)!
                episode_kind = MODE_TO_EPISODE_KIND[req.mode]
                ep_key = (scope, req.episode_id)
                existing_ep = self._episodes.get(ep_key)
                if existing_ep is not None:
                    ex_kind, ex_journey_id = existing_ep
                    if ex_kind != episode_kind:
                        raise FocusRevisionConflictError(
                            f'dialogue episode kind mismatch: existing={ex_kind!r}, requested={episode_kind!r}'
                        )
                    if ex_journey_id != req.journey_id:
                        raise FocusRevisionConflictError(
                            'dialogue episode journey_id conflicts with existing episode binding'
                        )

                view_key = (scope, req.view.device_alias, req.view.view_id)
                frame_key = (scope, req.view.device_alias, req.view.view_id, req.view.revision)
                legs_tuple = tuple((leg.leg_no, leg.city_key) for leg in req.legs)
                refs_dict = {
                    k: v for k, v in req.focus_refs.model_dump(by_alias=True).items() if v is not None
                }

                existing_frame = self._focus_frames.get(frame_key)
                if existing_frame is not None:
                    # P1-5: immutable frame conflict check includes memory_epoch (strict None vs 0!)
                    if (
                        existing_frame.eid != req.episode_id
                        or existing_frame.mode != req.mode
                        or existing_frame.legs != legs_tuple
                        or dict(existing_frame.focus_refs) != refs_dict
                        or not _epochs_equal(existing_frame.memory_epoch, req.memory_epoch)
                    ):
                        raise FocusRevisionConflictError(
                            f'immutable focus frame already exists for revision {req.view.revision}'
                        )
                    frame = existing_frame
                else:
                    frame = FocusFrameRecord(
                        scope=scope,
                        fid=f'fid_{uuid4().hex[:16]}',
                        eid=req.episode_id,
                        device_alias=req.view.device_alias,
                        view_id=req.view.view_id,
                        revision=req.view.revision,
                        mode=req.mode,
                        memory_epoch=req.memory_epoch,
                        legs=legs_tuple,
                        focus_refs=refs_dict,
                        created_at=now_iso,
                    )
                    self._focus_frames[frame_key] = frame

                if existing_ep is None:
                    self._episodes[ep_key] = (episode_kind, req.journey_id)

                current_active = self._active_view_focus.get(view_key)
                if current_active is None or frame.revision >= current_active.revision:
                    self._active_view_focus[view_key] = frame
                    focus_applied = True
                    routed_to_origin_task = False
                    active_frame = frame
                else:
                    focus_applied = False
                    routed_to_origin_task = True
                    active_frame = current_active

                turn_id = f'turn_{uuid4().hex[:16]}'
                run_ref = f'run_{uuid4().hex[:16]}'
                while (scope, run_ref) in self._turn_by_run:
                    run_ref = f'run_{uuid4().hex[:16]}'

                binding = TurnBindingRecord(
                    scope=scope,
                    turn_id=turn_id,
                    run_ref=run_ref,
                    request_id=req.request_id,
                    request_mac=incoming_mac,
                    episode_id=req.episode_id,
                    journey_id=req.journey_id,
                    focus_frame_id=frame.fid,
                    focus_applied=focus_applied,
                    routed_to_origin_task=routed_to_origin_task,
                    view_device_alias=req.view.device_alias,
                    view_id=req.view.view_id,
                    view_revision=req.view.revision,
                    memory_epoch=req.memory_epoch,
                    locale=req.locale,
                    created_at=now_iso,
                )
                cursor_expires = (
                    now_mono + self._default_cursor_ttl_ms
                    if self._default_cursor_ttl_ms is not None
                    else None
                )
                rt = _TurnRuntimeState(
                    binding=binding,
                    status='accepted',
                    accepted_mono_ms=now_mono,
                    client_sent_mono_ms=req.client_sent_mono_ms,
                    cursor_expires_mono_ms=cursor_expires,
                )
                self._bindings_by_req[req_key] = binding
                self._turn_by_run[(scope, run_ref)] = turn_id
                self._turns[turn_id] = rt

                created_resp = TurnCreateResponse(
                    turn_id=turn_id,
                    run_ref=run_ref,
                    request_id=req.request_id,
                    episode_id=req.episode_id,
                    idempotent_replay=False,
                    focus_frame_id=frame.fid,
                    focus_applied=focus_applied,
                    routed_to_origin_task=routed_to_origin_task,
                    active_view_revision=active_frame.revision,
                    active_focus_frame_id=active_frame.fid,
                    status=rt.status,
                    memory_epoch=binding.memory_epoch,
                    timing=rt.build_timing(),
                )

        if replay_tuple is not None:
            existing, rt, active_rev, active_fid = replay_tuple
            # Acquire rt.writer_lock outside self._lock for tear-free status/timing snapshot
            with rt.writer_lock:
                snap_status = rt.status
                snap_timing = rt.build_timing()
            return TurnCreateResponse(
                turn_id=existing.turn_id,
                run_ref=existing.run_ref,
                request_id=existing.request_id,
                episode_id=existing.episode_id,
                idempotent_replay=True,
                focus_frame_id=existing.focus_frame_id,
                focus_applied=existing.focus_applied,
                routed_to_origin_task=existing.routed_to_origin_task,
                active_view_revision=active_rev,
                active_focus_frame_id=active_fid,
                status=snap_status,
                memory_epoch=existing.memory_epoch,
                timing=snap_timing,
            )

        assert created_resp is not None
        return created_resp

    def resolve_late_response(
        self,
        scope: str,
        *,
        turn_id: str,
        device_alias: str | None = None,
        view_id: str | None = None,
        response_revision: int | None = None,
    ) -> dict[str, Any]:
        """Authoritatively decide whether a response may update active focus using `rt.binding`.

        P1-5: NEVER trusts caller-supplied `(device_alias, view_id, response_revision)` over the
        stored binding; any supplied value mismatching `rt.binding` raises `FocusRevisionConflictError`.
        """
        scope = self._require_scope(scope)
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')
            b = rt.binding
            if device_alias is not None and device_alias != b.view_device_alias:
                raise FocusRevisionConflictError('device_alias disagrees with authoritative turn binding')
            if view_id is not None and view_id != b.view_id:
                raise FocusRevisionConflictError('view_id disagrees with authoritative turn binding')
            if response_revision is not None and (type(response_revision) is not int or response_revision != b.view_revision):
                raise FocusRevisionConflictError('response_revision disagrees with authoritative turn binding')

            active = self._active_view_focus.get((scope, b.view_device_alias, b.view_id))
            if active is not None and b.view_revision < active.revision:
                return {
                    'focus_applied': False,
                    'routed_to_origin_task': True,
                    'origin_episode_id': b.episode_id,
                    'active_focus_frame_id': active.fid,
                    'active_revision': active.revision,
                    'active_episode_id': active.eid,
                }
            return {
                'focus_applied': True,
                'routed_to_origin_task': False,
                'origin_episode_id': b.episode_id,
                'active_focus_frame_id': active.fid if active else b.focus_frame_id,
                'active_revision': active.revision if active else b.view_revision,
                'active_episode_id': active.eid if active else b.episode_id,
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
        """Record server/model/proxy/client monotonic timing segments on a turn."""
        scope = self._require_scope(scope)
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')
        with rt.writer_lock:
            if t_model_ms is not None:
                rt.t_model_ms = float(t_model_ms)
            if t_save_ms is not None:
                rt.t_save_ms = float(t_save_ms)
            if segments:
                for key, val in segments.items():
                    rt.segments[key] = float(val)
            return rt.build_timing()

    def append_event(
        self,
        scope: str,
        turn_id: str,
        event_type: TurnEventType,
        payload: Mapping[str, Any] | None = None,
        *,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
    ) -> StoredTurnEvent:
        """Append a strictly sequential event under the turn writer lock & short-lived dispatch permit.

        Enforces:
        - Single terminal constraint (`end` or `stop` at most once; nothing after terminal).
        - `status`, fenced, empty-payload, or `provenance_complete=False` events NEVER count toward
          `T_useful`, `T_text`, or `verified_block_count` (P1-5).
        - Deep-copied opaque `payload_ref` stored separately from event index (P2-3).
        - Optional short-lived dispatch permit epoch check (`IS NOT DISTINCT FROM` semantics).
        """
        scope = self._require_scope(scope)
        if event_type not in ALL_EVENT_TYPES:
            raise ValueError(f'invalid event_type: {event_type!r}')
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')

        with self._permits.shared(scope):
            snap = self._check_service_open(scope)
            if require_epoch_match and not _epochs_equal(snap.memory_epoch, expected_epoch):
                raise DispatchBlockedError(
                    f'dispatch blocked: memory_epoch drifted ({expected_epoch!r} -> {snap.memory_epoch!r})'
                )
            item_roots = frozenset(item_root_ids)
            rank_roots = frozenset(rank_root_ids)
            fenced_now = (
                not provenance_complete
                or bool(item_roots & snap.denied_roots)
                or bool(rank_roots & snap.denied_roots)
            )
            if require_epoch_match and fenced_now:
                raise DispatchBlockedError('dispatch blocked by active privacy fence or incomplete provenance')

            with rt.writer_lock:
                if rt.terminal_emitted:
                    raise TerminalStateViolationError(
                        f'turn {turn_id} already reached terminal state; cannot emit {event_type!r}'
                    )
                seq = len(rt.events) + 1
                now_mono = self._mono_ms()
                elapsed = max(0.0, now_mono - rt.accepted_mono_ms)

                payload_ref: str | None = None
                if payload is not None:
                    # WS-3 closed outbound gate: validate AnswerBlock.v2 (and any omitted/tampered-schema candidate) fail-closed.
                    if event_type == 'verified_block' and is_answer_block_v2_candidate(payload):
                        stored_payload = validate_answer_block_v2_batch(payload, now=self._wall_clock())
                    else:
                        # P2-3: deep copy on write so post-call nested dict mutation cannot corrupt stored event
                        stored_payload = copy.deepcopy(dict(payload))
                    payload_ref = f'plref_{uuid4().hex[:16]}'
                    with self._lock:
                        self._payloads[(scope, payload_ref)] = stored_payload

                stored = StoredTurnEvent(
                    scope=scope,
                    turn_id=turn_id,
                    seq=seq,
                    event_type=event_type,
                    payload_ref=payload_ref,
                    item_root_ids=item_roots,
                    rank_root_ids=rank_roots,
                    provenance_complete=bool(provenance_complete),
                    created_mono_ms=now_mono,
                    created_at=self._wall_clock().isoformat(),
                    source_memory_epoch=snap.memory_epoch,
                )
                rt.events.append(stored)

                if event_type == 'status':
                    rt.status = 'running'
                    rt.status_events_count += 1
                elif event_type in USEFUL_EVENT_TYPES:
                    rt.status = 'running'
                    # P1-5 & P07/P08/R05: only genuinely emittable (provenance_complete, non-fenced, readable)
                    # content counts as useful — bare metadata like `{'block_id': 'meta'}` NEVER pollutes T_useful!
                    is_actually_useful = (not fenced_now) and is_readable_useful_payload(event_type, payload)
                    if is_actually_useful:
                        if event_type == 'verified_block':
                            rt.verified_block_count += 1
                        if rt.t_useful_ms is None:
                            rt.t_useful_ms = elapsed
                        if rt.t_text_ms is None and event_type in ('verified_block', 'proposal') and payload_has_readable_prose(payload):
                            rt.t_text_ms = elapsed
                        if event_type == 'receipt' and rt.t_save_ms is None:
                            rt.t_save_ms = elapsed
                elif event_type in TERMINAL_EVENT_TYPES:
                    rt.terminal_emitted = True
                    rt.status = 'completed' if event_type == 'end' else 'stopped'
                    rt.t_complete_ms = elapsed

                return stored

    def emit_verified_plan_result(
        self,
        scope: str,
        turn_id: str,
        validation: Any,
        *,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        finalize: bool = True,
    ) -> list[StoredTurnEvent]:
        """Bridge whole-plan `VERIFY_BEFORE_EMIT` validation into turn events with fail-closed fence enforcement."""
        emitted: list[StoredTurnEvent] = []
        item_roots = frozenset(item_root_ids)
        rank_roots = frozenset(rank_root_ids)
        if getattr(validation, 'verified', False) and getattr(validation, 'emittable_blocks', ()):
            snap = self.read_fence_snapshot(scope, check_roots=(*item_roots, *rank_roots))
            fenced_now = (
                not provenance_complete
                or bool(item_roots & snap.denied_roots)
                or bool(rank_roots & snap.denied_roots)
            )
            if fenced_now:
                if require_epoch_match:
                    raise DispatchBlockedError(
                        'emission blocked by active privacy fence or incomplete provenance'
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
                        item_root_ids=item_roots,
                        rank_root_ids=rank_roots,
                        provenance_complete=provenance_complete,
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
            if finalize:
                post_snap = self.read_fence_snapshot(scope, check_roots=(*item_roots, *rank_roots))
                post_fenced = (
                    not provenance_complete
                    or bool(item_roots & post_snap.denied_roots)
                    or bool(rank_roots & post_snap.denied_roots)
                )
                if post_fenced:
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
        """Advance retention window or expire cursor for a turn (triggers 410 Gone on old cursors)."""
        scope = self._require_scope(scope)
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')
        with rt.writer_lock:
            if new_min_retained_seq is not None:
                if type(new_min_retained_seq) is not int or new_min_retained_seq < 1:
                    raise ValueError('new_min_retained_seq must be int >= 1')
                rt.min_retained_seq = max(rt.min_retained_seq, new_min_retained_seq)
            if force_expired:
                rt.cursor_expires_mono_ms = self._mono_ms() - 1.0

    def erase_payload(self, scope: str, payload_ref: str) -> bool:
        """Physically erase an authoritative payload handle (e.g. cleanup hook)."""
        scope = self._require_scope(scope)
        with self._lock:
            return self._payloads.pop((scope, payload_ref), None) is not None

    def _project_event_under_fence(
        self,
        scope: str,
        ev: StoredTurnEvent,
        snap: FenceSnapshot,
    ) -> TurnWireEvent:
        """Project one stored event into a wire event under current fence & root-closure checks."""
        cursor = f'seq:{ev.seq}'
        denied_hit = (
            not ev.provenance_complete
            or bool(ev.item_root_ids & snap.denied_roots)
            or bool(ev.rank_root_ids & snap.denied_roots)
        )
        with self._lock:
            # P2-3: deep copy on read so caller mutation never corrupts internal store
            raw_payload = (
                copy.deepcopy(self._payloads[(scope, ev.payload_ref)])
                if (ev.payload_ref is not None and (scope, ev.payload_ref) in self._payloads)
                else None
            )
            rt_ref = self._turns.get(ev.turn_id)
            turn_locale = (
                rt_ref.binding.locale
                if (rt_ref is not None and rt_ref.binding.scope == scope and rt_ref.binding.locale)
                else 'zh'
            )

        if denied_hit:
            if ev.event_type == 'receipt' and raw_payload is not None and ev.provenance_complete:
                redacted_payload, was_redacted = self._fence.redact_committed_receipt(
                    scope, raw_payload, snap.denied_roots
                )
                return TurnWireEvent(
                    turn_id=ev.turn_id,
                    seq=ev.seq,
                    event_type=ev.event_type,
                    cursor=cursor,
                    tombstone=False,
                    redacted=was_redacted,
                    payload=redacted_payload,
                )
            return TurnWireEvent(
                turn_id=ev.turn_id,
                seq=ev.seq,
                event_type=ev.event_type,
                cursor=cursor,
                tombstone=True,
                redacted=False,
                payload=None,
            )

        if ev.payload_ref is not None and raw_payload is None:
            return TurnWireEvent(
                turn_id=ev.turn_id,
                seq=ev.seq,
                event_type=ev.event_type,
                cursor=cursor,
                tombstone=True,
                redacted=False,
                payload=None,
            )

        # WS-3 P1-3: degrade naturally expired AnswerBlock.v2 cards/widgets at snapshot/replay read time
        # so historical turn snapshots never resurface stale prices/widgets or evaporate verified_link_card.
        if ev.event_type == 'verified_block' and is_answer_block_v2_candidate(raw_payload):
            try:
                raw_payload, _ = degrade_expired_answer_blocks(
                    raw_payload,
                    now=self._wall_clock(),
                    locale=turn_locale,
                )
            except AnswerBlockV2ValidationError:
                return TurnWireEvent(
                    turn_id=ev.turn_id,
                    seq=ev.seq,
                    event_type=ev.event_type,
                    cursor=cursor,
                    tombstone=True,
                    redacted=False,
                    payload=None,
                )

        return TurnWireEvent(
            turn_id=ev.turn_id,
            seq=ev.seq,
            event_type=ev.event_type,
            cursor=cursor,
            tombstone=False,
            redacted=False,
            payload=raw_payload,
        )

    def replay_events(
        self,
        scope: str,
        turn_id: str,
        *,
        after_seq: int = 0,
    ) -> TurnEventsReplayResponse:
        """Replay events with `seq > after_seq` after re-authorizing through current fence & permit."""
        scope = self._require_scope(scope)
        if type(after_seq) is not int or after_seq < 0:
            raise ValueError('after_seq must be an integer >= 0')

        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')

        with self._permits.shared(scope):
            snap = self._check_service_open(scope)
            with rt.writer_lock:
                now_mono = self._mono_ms()
                if rt.cursor_expires_mono_ms is not None and now_mono > rt.cursor_expires_mono_ms:
                    raise CursorExpiredError(
                        turn_id,
                        after_seq,
                        rt.min_retained_seq,
                        memory_epoch=snap.memory_epoch,
                    )
                if after_seq < rt.min_retained_seq - 1:
                    raise CursorExpiredError(
                        turn_id,
                        after_seq,
                        rt.min_retained_seq,
                        memory_epoch=snap.memory_epoch,
                    )
                prior = [ev for ev in rt.events if ev.seq <= after_seq] if after_seq > 0 else []
                selected = [ev for ev in rt.events if ev.seq > after_seq]
                last_seq = rt.events[-1].seq if rt.events else 0
                terminal = rt.terminal_emitted
                timing = rt.build_timing()

            if after_seq > 0:
                # WS0-P0-1: reconnect with after_seq > 0 MUST fail closed with 410 Gone whenever
                # memory_epoch drifted or any previously delivered event (seq <= after_seq) turned
                # tombstone / redacted under the live fence, forcing /snapshot recovery.
                if prior:
                    for prior_ev in prior:
                        if not _epochs_equal(snap.memory_epoch, prior_ev.source_memory_epoch):
                            raise CursorExpiredError(
                                turn_id,
                                after_seq,
                                rt.min_retained_seq,
                                memory_epoch=snap.memory_epoch,
                            )
                        prior_we = self._project_event_under_fence(scope, prior_ev, snap)
                        if prior_we.tombstone or prior_we.redacted:
                            raise CursorExpiredError(
                                turn_id,
                                after_seq,
                                rt.min_retained_seq,
                                memory_epoch=snap.memory_epoch,
                            )
                elif not _epochs_equal(snap.memory_epoch, rt.binding.memory_epoch):
                    raise CursorExpiredError(
                        turn_id,
                        after_seq,
                        rt.min_retained_seq,
                        memory_epoch=snap.memory_epoch,
                    )

            wire_events = [self._project_event_under_fence(scope, ev, snap) for ev in selected]
            return TurnEventsReplayResponse(
                turn_id=turn_id,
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
        """Return a freshly fence-authorized snapshot for clients recovering from 410 Gone or UNKNOWN action."""
        scope = self._require_scope(scope)
        with self._lock:
            rt = self._turns.get(turn_id)
            if rt is None or rt.binding.scope != scope:
                raise TurnAccessDeniedError('turn unavailable')

        with self._permits.shared(scope):
            snap = self._check_service_open(scope)
            with rt.writer_lock:
                min_retained = rt.min_retained_seq
                retained = [ev for ev in rt.events if ev.seq >= min_retained]
                last_seq = rt.events[-1].seq if rt.events else 0
                status = rt.status
                terminal = rt.terminal_emitted
                timing = rt.build_timing()
                binding = rt.binding
            wire_events = [self._project_event_under_fence(scope, ev, snap) for ev in retained]
            reconciliation: dict[str, Any] | None = None
            if action_id:
                matched = None
                for ev in reversed(wire_events):
                    if ev.event_type == 'receipt' and ev.payload is not None and ev.payload.get('action_id') == action_id:
                        matched = ev
                        break
                if matched is not None and matched.payload is not None:
                    reconciliation = {
                        'action_id': action_id,
                        'found': True,
                        'outcome': matched.payload.get('outcome'),
                        'redacted': matched.redacted,
                        'seq': matched.seq,
                        'receipt': copy.deepcopy(matched.payload),
                    }
                else:
                    reconciliation = {
                        'action_id': action_id,
                        'found': False,
                        'outcome': 'not_found' if terminal else 'pending',
                    }
            return TurnSnapshotResponse(
                turn_id=binding.turn_id,
                run_ref=binding.run_ref,
                episode_id=binding.episode_id,
                status=status,
                last_seq=last_seq,
                min_retained_seq=min_retained,
                memory_epoch=snap.memory_epoch,
                events=wire_events,
                timing=timing,
                action_reconciliation=reconciliation,
            )


# ---------------------------------------------------------------------------
# SSE Wire Formatting & Standalone FastAPI APIRouter
# ---------------------------------------------------------------------------

def format_sse_frame(event: TurnWireEvent) -> bytes:
    """Format a `TurnWireEvent` as a standard SSE frame with `id: seq:<N>`."""
    data = event.model_dump(mode='json')
    lines = [
        f'event: {event.event_type}',
        f'id: {event.cursor}',
        'data: ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')),
    ]
    return ('\n'.join(lines) + '\n\n').encode('utf-8')


def parse_last_event_id(raw: str | None) -> int:
    """Parse `Last-Event-ID: seq:<N>` or `<N>` into an integer `after_seq`."""
    if raw is None or not raw.strip():
        return 0
    m = CURSOR_HEADER_RE.fullmatch(raw.strip())
    if not m:
        raise ValueError(f'invalid Last-Event-ID cursor: {raw!r}')
    return int(m.group(1))


ScopeResolver = Callable[[Request], str | None]


def _default_scope_resolver(request: Request) -> str | None:
    """P0-1 Fail-closed default scope resolver: trusts ONLY auth-middleware `request.state.account_scope`.

    Never reads client-supplied HTTP headers (such as `X-CJ-Account-Scope`), preventing header-spoofing
    tenant takeover when mounted without a custom auth resolver.
    """
    state_scope = getattr(request.state, 'account_scope', None)
    if isinstance(state_scope, str) and state_scope.strip():
        return state_scope.strip()
    return None


MAX_V2_TURN_BODY_BYTES = 65536


def _extract_bearer_token(request: Request) -> str | None:
    """Strict single-header Bearer token extractor (identical to `message_routes._token`, zero legacy imports)."""
    values = request.headers.getlist('authorization')
    if len(values) != 1:
        return None
    scheme, separator, token = values[0].partition(' ')
    if (
        scheme.lower() != 'bearer'
        or not separator
        or not token
        or ',' in token
        or any(c.isspace() for c in token)
    ):
        return None
    return token


def _default_account_scope(principal: Any) -> str:
    """Canonical account scope formatter matching `local_app.scope_for(issuer, subject)` with zero legacy imports."""
    return f'local:{principal.issuer}:{principal.subject}'


def create_admission_scope_resolver(
    checker: Any,
    *,
    scope_mapper: Callable[[Any], str] | None = None,
) -> ScopeResolver:
    """Reuse `cj_api`'s canonical `AdmissionChecker` + strict Bearer extraction to resolve `account_scope`.

    IRON SECURITY RULE:
    - Extracts ONLY a single signed `Authorization: Bearer <token>` header.
    - NEVER reads or trusts client-supplied `X-CJ-Account-Scope`, query params, or request body scope fields.
    - Maps `IDENTITY_INVALID` -> 401, non-invited/retired -> 403, `UNKNOWN` -> 503 fail-closed.
    """
    from cj_auth.interfaces import AdmissionReason, AdmissionStatus

    mapper: Callable[[Any], str] = _default_account_scope if scope_mapper is None else scope_mapper

    def _resolve(request: Request) -> str | None:
        token = _extract_bearer_token(request)
        if token is None:
            raise AuthResolutionError(401, 'ACCESS_DENIED', 'Authenticated bearer token required.')
        try:
            decision = checker.check(token)
        except Exception as exc:
            raise AuthResolutionError(503, 'ACCESS_UNKNOWN', 'Authentication check unavailable.') from exc
        if decision.status is AdmissionStatus.ALLOWED and decision.principal is not None:
            account_scope = mapper(decision.principal)
            if not isinstance(account_scope, str) or not account_scope.strip():
                raise AuthResolutionError(503, 'ACCESS_UNKNOWN', 'Resolved account scope invalid.')
            request.state.account_scope = account_scope.strip()
            request.state.principal = decision.principal
            return account_scope.strip()
        if decision.status is AdmissionStatus.DENIED:
            status = 401 if decision.reason is AdmissionReason.IDENTITY_INVALID else 403
            raise AuthResolutionError(status, 'ACCESS_DENIED', 'Access denied.')
        raise AuthResolutionError(503, 'ACCESS_UNKNOWN', 'Authentication state unknown.')

    return _resolve


def _resolve_request_scope(request: Request, scope_resolver: ScopeResolver) -> str:
    scope = scope_resolver(request)
    if not scope or not isinstance(scope, str) or not scope.strip():
        raise AuthResolutionError(401, 'ACCESS_DENIED', 'Authenticated account scope required.')
    return scope.strip()


def _parse_json_no_duplicates(raw: bytes) -> Any:
    def _reject_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f'duplicate JSON key: {k!r}')
            out[k] = v
        return out

    return json.loads(raw.decode('utf-8'), object_pairs_hook=_reject_dups)


def _v2_error(status_code: int, code: str, message: str, *, extra: Mapping[str, Any] | None = None) -> JSONResponse:
    body: dict[str, Any] = {'error': {'code': code, 'message': message}}
    if extra:
        body['error'].update(extra)
    return JSONResponse(status_code=status_code, content=body, headers={'Cache-Control': 'no-store'})


PlanRequestFactory = Callable[[str, TurnCreateRequest, TurnCreateResponse], Any]


class StreamTokenIssueRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    turn_id: str = Field(..., min_length=1, max_length=128)
    ttl_seconds: StrictInt = Field(default=DEFAULT_SSE_TOKEN_TTL_SECONDS, ge=15, le=90)


_ALLOWED_DIRECT_SSE_ORIGINS: frozenset[str] = frozenset(('https://go2china.space',))


def _direct_sse_cors_headers(origin: str | None) -> dict[str, str]:
    clean = (origin or '').strip().lower()
    if clean not in _ALLOWED_DIRECT_SSE_ORIGINS:
        return {}
    return {
        'Access-Control-Allow-Origin': clean,
        'Access-Control-Allow-Methods': 'GET, OPTIONS',
        'Access-Control-Allow-Headers': 'Authorization, Last-Event-ID, Accept',
        'Access-Control-Max-Age': '600',
        'Vary': 'Origin',
    }


def _mount_v2_turn_handlers(
    target: Any,
    engine: Any,
    *,
    scope_resolver: ScopeResolver,
    path_prefix: str,
    execution_bridge: Any | None = None,
    plan_request_factory: PlanRequestFactory | None = None,
    sse_token_service: SseDirectTokenService | None = None,
    direct_sse_base_url: str | None = None,
    account_active_checker: Callable[[str], bool] | None = None,
    sse_heartbeat_interval_seconds: float = 15.0,
    sse_poll_interval_seconds: float = 0.25,
    sse_max_poll_interval_seconds: float = 1.0,
    sse_max_stream_seconds: float = 300.0,
) -> None:
    """Attach `/v2/turns`, `/v2/turns/stream-tokens`, `/v2/turns/{turn_id}/events`, and `/snapshot` handlers."""

    def _resolve_events_scope(request: Request, turn_id: str) -> tuple[str, bool]:
        """Accept either standard authenticated session OR a single-use short-lived Bearer SSE token (Header ONLY)."""
        # P0-6: Reject query-string ?stream_token= fail-closed so tokens never enter URLs/logs/Referer.
        if 'stream_token' in request.query_params:
            raise AuthResolutionError(400, 'STREAM_TOKEN_QUERY_FORBIDDEN', 'Pass SSE stream token via Authorization Bearer header only.')
        raw_auth = (request.headers.get('authorization') or '').strip()
        if raw_auth.lower().startswith('bearer ') and raw_auth[7:].strip().startswith(SSE_TOKEN_PREFIX):
            if sse_token_service is None:
                raise AuthResolutionError(401, 'SSE_STREAM_TOKEN_UNAVAILABLE', 'SSE stream token verification not configured.')
            origin = (request.headers.get('origin') or '').strip().lower()
            if origin and origin not in _ALLOWED_DIRECT_SSE_ORIGINS:
                raise AuthResolutionError(403, 'ORIGIN_DENIED', 'Direct SSE origin not permitted.')
            candidate = raw_auth[7:].strip()
            try:
                claims = sse_token_service.verify(candidate, expected_turn_id=turn_id, consume=True)
            except (SseStreamTokenError, SseStreamTokenNotConfiguredError) as exc:
                raise AuthResolutionError(401, 'INVALID_SSE_STREAM_TOKEN', 'Invalid, expired, or replayed SSE stream token.') from exc
            if account_active_checker is not None:
                try:
                    is_active = bool(account_active_checker(claims.scope))
                except Exception as exc:
                    raise AuthResolutionError(503, 'ACCOUNT_STATUS_UNAVAILABLE', 'Account status check unavailable.') from exc
                if not is_active:
                    raise AuthResolutionError(403, 'ACCOUNT_INACTIVE', 'Account is not permitted to stream events.')
            request.state.account_scope = claims.scope
            return claims.scope, True
        return _resolve_request_scope(request, scope_resolver), False

    def _run_optional_bridge(scope: str, body: TurnCreateRequest, created: TurnCreateResponse) -> TurnCreateResponse:
        bridge = execution_bridge if execution_bridge is not None else getattr(engine, 'execution_bridge', None)
        if bridge is None or plan_request_factory is None:
            return created
        if created.idempotent_replay:
            # Never re-execute or double-bill on idempotent request_id replay (Spec §6.2 / Case #14/#26).
            # If an earlier leader for the same (scope, run_ref) is still in-flight, wait for it and
            # project fresh status/timing strictly from the live-fenced authoritative snapshot.
            wait_fn = getattr(bridge, 'wait_if_inflight', None)
            if callable(wait_fn):
                wait_fn(scope, created.run_ref)
            try:
                snap = engine.authorized_snapshot(scope, created.turn_id)
                return created.model_copy(
                    update={'status': snap.status, 'timing': snap.timing, 'memory_epoch': snap.memory_epoch}
                )
            except Exception:
                return created
        plan_req = plan_request_factory(scope, body, created)
        if plan_req is None:
            return created
        # Always enforce IS NOT DISTINCT FROM epoch check (including body.memory_epoch=None vs drifted 0/1, Case #12).
        bridge.execute_plan_for_turn(
            engine,
            scope,
            created.turn_id,
            plan_req,
            mode=body.mode,
            require_epoch_match=True,
            expected_epoch=body.memory_epoch,
        )
        snap = engine.authorized_snapshot(scope, created.turn_id)
        return created.model_copy(
            update={'status': snap.status, 'timing': snap.timing, 'memory_epoch': snap.memory_epoch}
        )

    @target.post(f'{path_prefix}/turns', response_model=TurnCreateResponse)
    async def post_v2_turns(request: Request) -> Any:
        if engine is None:
            return _v2_error(503, 'V2_TURNS_UNAVAILABLE', 'v2 turns engine is not configured.')
        try:
            scope = await run_in_threadpool(_resolve_request_scope, request, scope_resolver)
        except AuthResolutionError as exc:
            return _v2_error(exc.status_code, exc.code, exc.message)

        media_headers = request.headers.getlist('content-type')
        media = (media_headers[0] if len(media_headers) == 1 else ('application/json' if not media_headers else '')).split(';', 1)[0].strip().lower()
        enc_headers = request.headers.getlist('content-encoding')
        if len(enc_headers) > 1:
            return _v2_error(415, 'UNSUPPORTED_MEDIA_TYPE', 'Duplicate Content-Encoding headers are not permitted.')
        encoding = (enc_headers[0] if len(enc_headers) == 1 else 'identity').strip().lower()
        if media not in ('application/json', 'application/octet-stream') or encoding != 'identity':
            return _v2_error(415, 'UNSUPPORTED_MEDIA_TYPE', 'application/json or application/octet-stream with identity encoding required.')

        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_V2_TURN_BODY_BYTES:
                return _v2_error(413, 'BODY_TOO_LARGE', 'Request body exceeds maximum size.')
            chunks.append(chunk)
        raw = b''.join(chunks)
        try:
            parsed = _parse_json_no_duplicates(raw)
        except (UnicodeError, ValueError, RecursionError):
            raise RequestValidationError([{'loc': ('body',), 'msg': 'invalid JSON body', 'type': 'json_invalid'}])
        try:
            body = TurnCreateRequest.model_validate(parsed)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors())

        try:
            from cj_message.auth_boundary import UserBusy
        except Exception:  # pragma: no cover - defensive fallback if message package unavailable
            class UserBusy(Exception):  # type: ignore[no-redef]
                pass

        try:
            resp = await run_in_threadpool(engine.create_turn, scope, body)
            if plan_request_factory is not None:
                resp = await run_in_threadpool(_run_optional_bridge, scope, body, resp)
            if resp.memory_epoch is None:
                snap = await run_in_threadpool(engine.authorized_snapshot, scope, resp.turn_id)
                if snap.memory_epoch is not None:
                    resp = resp.model_copy(update={'memory_epoch': snap.memory_epoch})
        except UserBusy:
            # Codex S05: preserve explicit UserBusy 503 classification in v4 (aligned with /v2/lio-messages).
            return JSONResponse(
                status_code=503,
                content={
                    'error': {
                        'code': 'USER_BUSY',
                        'message': 'Too many pending requests for this account; retry shortly.',
                        'busy': 'user',
                        'retry_after': 5,
                    }
                },
                headers={
                    'Cache-Control': 'no-store',
                    'Retry-After': '5',
                    'X-G2C-Busy': 'user',
                },
            )
        except RequestIdConflictError:
            return _v2_error(
                409,
                'REQUEST_ID_CONFLICT',
                'request_id already bound to different request payload.',
            )
        except FocusRevisionConflictError:
            return _v2_error(
                409,
                'FOCUS_REVISION_CONFLICT',
                'Immutable focus frame conflict for view revision.',
            )
        except MemoryScopeInactiveError:
            return _v2_error(403, 'MEMORY_SCOPE_INACTIVE', 'Account memory scope is inactive.')
        except TurnAccessDeniedError:
            return _v2_error(403, 'ACCESS_DENIED', 'Referenced scope or journey unavailable.')
        except ValueError:
            raise RequestValidationError([{'loc': ('body',), 'msg': 'invalid turn parameters', 'type': 'value_error'}])
        except PermitTimeoutError:
            return _v2_error(503, 'PERMIT_TIMEOUT', 'Dispatch permit busy; retry shortly.')
        except ServiceGateClosedError:
            return _v2_error(503, 'SERVICE_FAIL_CLOSED', 'Service closed pending fence/pin reconciliation.')
        except ScopeRequiredError:
            return _v2_error(503, 'SCOPE_BINDING_FAILED', 'Runtime scope binding invariant failed.')
        return JSONResponse(
            status_code=200,
            content=resp.model_dump(mode='json'),
            headers={'Cache-Control': 'no-store'},
        )

    @target.post(f'{path_prefix}/turns/stream-tokens')
    async def post_v2_turn_stream_token(request: Request, body: StreamTokenIssueRequest) -> Any:
        if engine is None:
            return _v2_error(503, 'V2_TURNS_UNAVAILABLE', 'v2 turns engine is not configured.')
        if sse_token_service is None:
            return _v2_error(503, 'SSE_STREAM_TOKEN_UNAVAILABLE', 'SSE direct stream tokens are not configured.')
        try:
            scope = await run_in_threadpool(_resolve_request_scope, request, scope_resolver)
        except AuthResolutionError as exc:
            return _v2_error(exc.status_code, exc.code, exc.message)
        # Verify caller owns this turn_id before issuing a short-lived direct SSE token (zero existence oracle).
        try:
            await run_in_threadpool(lambda: engine.authorized_snapshot(scope, body.turn_id))
        except MemoryScopeInactiveError:
            return _v2_error(403, 'MEMORY_SCOPE_INACTIVE', 'Account memory scope is inactive.')
        except TurnAccessDeniedError:
            return _v2_error(404, 'TURN_NOT_FOUND', 'Turn not found.')
        except PermitTimeoutError:
            return _v2_error(503, 'PERMIT_TIMEOUT', 'Dispatch permit busy; retry shortly.')
        except ServiceGateClosedError:
            return _v2_error(503, 'SERVICE_FAIL_CLOSED', 'Service closed pending fence/pin reconciliation.')
        except ScopeRequiredError:
            return _v2_error(503, 'SCOPE_BINDING_FAILED', 'Runtime scope binding invariant failed.')
        try:
            issued = await run_in_threadpool(
                lambda: sse_token_service.issue(
                    scope=scope,
                    turn_id=body.turn_id,
                    ttl_seconds=body.ttl_seconds,
                )
            )
        except SseStreamTokenRateLimitError as exc:
            return JSONResponse(
                status_code=429,
                content={'error': {'code': 'RATE_LIMITED', 'message': 'Too many stream token requests.'}},
                headers={'Cache-Control': 'no-store', 'Retry-After': str(exc.retry_after_seconds)},
            )
        except SseStreamTokenNotConfiguredError:
            return _v2_error(503, 'SSE_STREAM_TOKEN_UNAVAILABLE', 'SSE direct stream token signing not configured.')
        except ValueError:
            return _v2_error(400, 'INVALID_STREAM_TOKEN_REQUEST', 'Invalid stream token parameters.')
        return JSONResponse(
            status_code=200,
            content=issued.to_public_dict(direct_base_url=direct_sse_base_url),
            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'},
        )

    @target.options(f'{path_prefix}/turns/{{turn_id}}/events')
    async def options_v2_turn_events(request: Request, turn_id: str) -> Any:
        cors = _direct_sse_cors_headers(request.headers.get('origin'))
        if not cors:
            return JSONResponse(status_code=403, content={'error': {'code': 'ORIGIN_DENIED'}})
        return JSONResponse(status_code=204, content=None, headers={**cors, 'Cache-Control': 'no-store'})

    @target.get(f'{path_prefix}/turns/{{turn_id}}/events')
    async def get_v2_turn_events(
        request: Request,
        turn_id: str,
        after_seq: int | None = Query(default=None, ge=0),
        follow: bool = Query(default=True),
        last_event_id: str | None = Header(default=None, alias='Last-Event-ID'),
    ) -> Any:
        cors = _direct_sse_cors_headers(request.headers.get('origin'))

        def _cors_error(
            status_code: int,
            code: str,
            message: str,
            *,
            extra: Mapping[str, Any] | None = None,
        ) -> JSONResponse:
            resp = _v2_error(status_code, code, message, extra=extra)
            if cors:
                resp.headers.update(cors)
            return resp

        if engine is None:
            return _cors_error(503, 'V2_TURNS_UNAVAILABLE', 'v2 turns engine is not configured.')
        try:
            scope, used_direct_token = await run_in_threadpool(_resolve_events_scope, request, turn_id)
        except AuthResolutionError as exc:
            return _cors_error(exc.status_code, exc.code, exc.message)
        raw_last_ids = request.headers.getlist('last-event-id')
        if len(raw_last_ids) > 1:
            return _cors_error(400, 'INVALID_CURSOR', 'Duplicate Last-Event-ID headers are not permitted.')
        header_cursor = raw_last_ids[0] if len(raw_last_ids) == 1 else last_event_id
        parsed_last_id: int | None = None
        if header_cursor is not None:
            if not header_cursor.strip():
                return _cors_error(400, 'INVALID_CURSOR', 'Invalid empty Last-Event-ID cursor.')
            try:
                parsed_last_id = parse_last_event_id(header_cursor)
            except ValueError:
                return _cors_error(400, 'INVALID_CURSOR', 'Invalid Last-Event-ID or after_seq cursor.')
        if after_seq is not None and parsed_last_id is not None:
            effective_after = max(after_seq, parsed_last_id)
        elif after_seq is not None:
            effective_after = after_seq
        elif parsed_last_id is not None:
            effective_after = parsed_last_id
        else:
            effective_after = 0

        try:
            replay = await run_in_threadpool(lambda: engine.replay_events(scope, turn_id, after_seq=effective_after))
        except MemoryScopeInactiveError:
            return _cors_error(403, 'MEMORY_SCOPE_INACTIVE', 'Account memory scope is inactive.')
        except TurnAccessDeniedError:
            # Uniform 404 prevents cross-tenant existence oracle (Case #22)
            return _cors_error(404, 'TURN_NOT_FOUND', 'Turn not found.')
        except CursorExpiredError as exc:
            return _cors_error(
                410,
                'CURSOR_EXPIRED',
                'Event cursor expired; refetch authorized snapshot.',
                extra={
                    'recovery': 'refetch_authorized_snapshot',
                    'snapshot_url': f'/v2/turns/{turn_id}/snapshot',
                    'min_retained_seq': exc.min_retained_seq,
                    'memory_epoch': exc.memory_epoch,
                },
            )
        except PermitTimeoutError:
            return _cors_error(503, 'PERMIT_TIMEOUT', 'Dispatch permit busy; retry shortly.')
        except ServiceGateClosedError:
            return _cors_error(503, 'SERVICE_FAIL_CLOSED', 'Service closed pending fence/pin reconciliation.')
        except ScopeRequiredError:
            return _cors_error(503, 'SCOPE_BINDING_FAILED', 'Runtime scope binding invariant failed.')

        accept = (request.headers.get('accept') or '').casefold()
        if 'text/event-stream' in accept:
            slot_acquired = False
            if used_direct_token and sse_token_service is not None:
                try:
                    sse_token_service.acquire_stream_slot(scope)
                    slot_acquired = True
                except SseConcurrencyLimitError:
                    return _cors_error(429, 'SSE_CONCURRENCY_LIMIT', 'Too many concurrent direct SSE streams for this account.')

            hb_interval = max(0.01, float(sse_heartbeat_interval_seconds))
            poll_interval = max(0.005, float(sse_poll_interval_seconds))
            max_poll_interval = max(poll_interval, float(sse_max_poll_interval_seconds))
            max_stream = max(0.05, float(sse_max_stream_seconds))

            async def _stream() -> Any:
                try:
                    cursor = effective_after
                    for ev in replay.events:
                        yield format_sse_frame(ev)
                        if ev.seq > cursor:
                            cursor = ev.seq
                    if replay.last_seq > cursor:
                        cursor = replay.last_seq
                    if not follow or replay.terminal:
                        return
                    started = time.monotonic()
                    last_emit = started
                    current_poll = poll_interval
                    terminal = replay.terminal
                    while not terminal:
                        if await request.is_disconnected():
                            return
                        now = time.monotonic()
                        remaining_total = max_stream - (now - started)
                        if remaining_total <= 0:
                            return
                        wait_s = min(current_poll, remaining_total)
                        await asyncio.sleep(wait_s)
                        if await request.is_disconnected():
                            return
                        try:
                            next_replay = await run_in_threadpool(
                                lambda c=cursor: engine.replay_events(scope, turn_id, after_seq=c)
                            )
                        except (
                            CursorExpiredError,
                            TurnAccessDeniedError,
                            MemoryScopeInactiveError,
                            PermitTimeoutError,
                            ServiceGateClosedError,
                            ScopeRequiredError,
                        ):
                            return
                        if next_replay.events:
                            for ev in next_replay.events:
                                yield format_sse_frame(ev)
                                if ev.seq > cursor:
                                    cursor = ev.seq
                            if next_replay.last_seq > cursor:
                                cursor = next_replay.last_seq
                            last_emit = time.monotonic()
                            current_poll = poll_interval
                        else:
                            now = time.monotonic()
                            if now - last_emit >= hb_interval:
                                yield b': keepalive\n\n'
                                last_emit = now
                            current_poll = min(max_poll_interval, current_poll * 2.0)
                        terminal = next_replay.terminal
                finally:
                    if slot_acquired and sse_token_service is not None:
                        sse_token_service.release_stream_slot(scope)

            return StreamingResponse(
                _stream(),
                media_type='text/event-stream',
                headers={
                    'Cache-Control': 'no-store, no-transform',
                    'X-Accel-Buffering': 'no',
                    'Connection': 'keep-alive',
                    **cors,
                },
            )

        return JSONResponse(
            status_code=200,
            content=replay.model_dump(mode='json'),
            headers={'Cache-Control': 'no-store', **cors},
        )

    @target.get(f'{path_prefix}/turns/{{turn_id}}/snapshot', response_model=TurnSnapshotResponse)
    async def get_v2_turn_snapshot(
        request: Request,
        turn_id: str,
        action_id: str | None = Query(default=None, min_length=1, max_length=128),
    ) -> Any:
        if engine is None:
            return _v2_error(503, 'V2_TURNS_UNAVAILABLE', 'v2 turns engine is not configured.')
        try:
            scope = await run_in_threadpool(_resolve_request_scope, request, scope_resolver)
        except AuthResolutionError as exc:
            return _v2_error(exc.status_code, exc.code, exc.message)
        try:
            snap = await run_in_threadpool(lambda: engine.authorized_snapshot(scope, turn_id, action_id=action_id))
        except MemoryScopeInactiveError:
            return _v2_error(403, 'MEMORY_SCOPE_INACTIVE', 'Account memory scope is inactive.')
        except TurnAccessDeniedError:
            return _v2_error(404, 'TURN_NOT_FOUND', 'Turn not found.')
        except PermitTimeoutError:
            return _v2_error(503, 'PERMIT_TIMEOUT', 'Dispatch permit busy; retry shortly.')
        except ServiceGateClosedError:
            return _v2_error(503, 'SERVICE_FAIL_CLOSED', 'Service closed pending fence/pin reconciliation.')
        except ScopeRequiredError:
            return _v2_error(503, 'SCOPE_BINDING_FAILED', 'Runtime scope binding invariant failed.')
        return JSONResponse(
            status_code=200,
            content=snap.model_dump(mode='json'),
            headers={'Cache-Control': 'no-store'},
        )


def create_v2_turns_router(
    engine: Any,
    *,
    scope_resolver: ScopeResolver = _default_scope_resolver,
    execution_bridge: Any | None = None,
    plan_request_factory: PlanRequestFactory | None = None,
    sse_token_service: SseDirectTokenService | None = None,
    direct_sse_base_url: str | None = None,
    account_active_checker: Callable[[str], bool] | None = None,
    sse_heartbeat_interval_seconds: float = 15.0,
    sse_poll_interval_seconds: float = 0.25,
    sse_max_poll_interval_seconds: float = 1.0,
    sse_max_stream_seconds: float = 300.0,
) -> APIRouter:
    """Build a standalone FastAPI `APIRouter` for `/v2/turns`, `/events` & `/snapshot`.

    Compatible with both `V4TurnEngine` and PG-backed `PgV4TurnStore`. All auth/permit/storage work
    runs in Starlette's worker threadpool (`run_in_threadpool`), so blocking permits or PG I/O NEVER
    freeze the process asyncio event loop (P0-3).
    """
    router = APIRouter(prefix='/v2', tags=['v2-turns'])
    _mount_v2_turn_handlers(
        router,
        engine,
        scope_resolver=scope_resolver,
        path_prefix='',
        execution_bridge=execution_bridge,
        plan_request_factory=plan_request_factory,
        sse_token_service=sse_token_service,
        direct_sse_base_url=direct_sse_base_url,
        account_active_checker=account_active_checker,
        sse_heartbeat_interval_seconds=sse_heartbeat_interval_seconds,
        sse_poll_interval_seconds=sse_poll_interval_seconds,
        sse_max_poll_interval_seconds=sse_max_poll_interval_seconds,
        sse_max_stream_seconds=sse_max_stream_seconds,
    )
    return router


def derive_account_active_checker(
    *,
    auth_checker: Any = None,
    message_boundary: Any = None,
    engine: Any = None,
) -> Callable[[str], bool] | None:
    """Derive a live account-active status predicate from the composed auth checker or engine.

    Ensures direct SSE Bearer tokens (`g2csse1.*`) immediately fail closed with 403 ACCOUNT_INACTIVE
    whenever an account is retired, deleted, or suspended after token minting.
    """
    checker = auth_checker if auth_checker is not None else getattr(message_boundary, 'checker', None)
    candidates = [
        checker,
        getattr(checker, '_session_access', None) if checker is not None else None,
        getattr(checker, '_access', None) if checker is not None else None,
        getattr(message_boundary, 'signin_service', None) if message_boundary is not None else None,
        engine,
    ]
    for obj in candidates:
        if obj is None:
            continue
        for attr in ('account_active', 'is_account_active', 'is_scope_active'):
            fn = getattr(obj, attr, None)
            if callable(fn):
                return lambda scope, _fn=fn: bool(_fn(scope))
    return None


def register_v2_turns_routes(
    app: FastAPI,
    engine: Any = None,
    *,
    auth_checker: Any = None,
    message_boundary: Any = None,
    scope_resolver: ScopeResolver | None = None,
    scope_mapper: Callable[[Any], str] | None = None,
    execution_bridge: Any | None = None,
    plan_request_factory: PlanRequestFactory | None = None,
    sse_token_service: SseDirectTokenService | None = None,
    direct_sse_base_url: str | None = None,
    account_active_checker: Callable[[str], bool] | None = None,
    sse_heartbeat_interval_seconds: float = 15.0,
    sse_poll_interval_seconds: float = 0.25,
    sse_max_poll_interval_seconds: float = 1.0,
    sse_max_stream_seconds: float = 300.0,
) -> None:
    """Mount `/v2/turns`, `/v2/turns/{turn_id}/events`, and `/v2/turns/{turn_id}/snapshot` directly on `app`.

    Registers routes directly via `@app.post`/`@app.get` (consistent with every other `cj_api` route
    registrar so `app.routes` contains flat `APIRoute` entries with `.path`).

    Authentication resolution precedence (strictly fail-closed, never trusts unsigned client headers):
    1. Explicit `auth_checker` (canonical `cj_auth.admission.AdmissionChecker`) -> `create_admission_scope_resolver`.
    2. Reused `message_boundary.checker` (from `cj_api`'s composed MESSAGE boundary).
    3. Explicit `scope_resolver` callable (if explicitly injected by host).
    4. Default `_default_scope_resolver` (`request.state.account_scope` only; rejects `X-CJ-Account-Scope`).
    """
    checker = auth_checker if auth_checker is not None else getattr(message_boundary, 'checker', None)
    if checker is not None:
        effective_resolver = create_admission_scope_resolver(checker, scope_mapper=scope_mapper)
    elif scope_resolver is not None:
        if not callable(scope_resolver):
            raise ValueError('scope_resolver must be callable')
        effective_resolver = scope_resolver
    else:
        effective_resolver = _default_scope_resolver

    effective_account_active = (
        account_active_checker
        if account_active_checker is not None
        else derive_account_active_checker(
            auth_checker=auth_checker,
            message_boundary=message_boundary,
            engine=engine,
        )
    )

    _mount_v2_turn_handlers(
        app,
        engine,
        scope_resolver=effective_resolver,
        path_prefix='/v2',
        execution_bridge=execution_bridge,
        plan_request_factory=plan_request_factory,
        sse_token_service=sse_token_service,
        direct_sse_base_url=direct_sse_base_url,
        account_active_checker=effective_account_active,
        sse_heartbeat_interval_seconds=sse_heartbeat_interval_seconds,
        sse_poll_interval_seconds=sse_poll_interval_seconds,
        sse_max_poll_interval_seconds=sse_max_poll_interval_seconds,
        sse_max_stream_seconds=sse_max_stream_seconds,
    )
