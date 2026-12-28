"""Short-lived outbound dispatch permit gate & snapshot fence verifier for G2C v4 (Build 109 Phase 1-B).

Covers Adversarial Cases #09, #10, #11, #19, #28:
- Per-account writer-preferring RWLock permit gate (``AccountDispatchPermitGate``) supporting both
  synchronous threads and ``asyncio`` coroutines with dead-loop waiter rollback (zero permanent
  slot leaks), explicit sync-in-event-loop rejection, bounded finite timeouts, and idle-slot cleanup.
- Covers all 6 outbound channels:
  ``llm_request``, ``tool_call``, ``sse_initial``, ``sse_replay``, ``notification``,
  ``memory_extract_enqueue_and_write``.
- Strong ``SnapshotFenceVerifier`` inside every shared permit: account identity, ``memory_epoch``
  (strict SQL ``IS NOT DISTINCT FROM``, ``None != 0``), effective consent, erasure fence completeness,
  and flat closure checks ``provenance_complete is True``, ``not (item_root_ids & denied_roots)``,
  and ``not (rank_root_ids & denied_roots)``.
- Parameterized closure scan cap (``MAX_PROVENANCE_SCAN = 1000``) + per-branch DAG cycle detection:
  any ``provenance_complete=False``, overflow (1001, 10000), or mixed valid-root + rootless-cycle
  graph fails closed unconditionally.
- Reverse-timing honesty: dispatches that left the outbound boundary before privacy revocation are
  reported truthfully via ``AlreadyDispatchedBoundary(recallable=False)``.
- Handle-only async extraction payload ``ExtractEnqueueRef`` statically rejects raw chat text,
  free-text/CJK/JSON scopes, Mapping/bytearray root containers, and sensitive fields.
- Committed ``SAVED`` receipts exposed across a post-commit revocation preserve ``status == 'SAVED'``
  truthfully while redacting revoked display fields (including fallback token checks) and recording
  surviving unredacted display provenance in the boundary ledger (#28).
"""
from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Callable, Iterable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from enum import Enum
import inspect
import json
import math
import re
import threading
import time
import unicodedata
from typing import Any

from .lock_barrier import MemoryEpochState, current_locks, epochs_match, validate_scope


MAX_PROVENANCE_SCAN = 1000
DEFAULT_PERMIT_TIMEOUT_SECONDS = 5.0
DEFAULT_DISPATCH_LEDGER_SIZE = 2048
DEFAULT_MAX_ACCOUNT_SLOTS = 10_000
DEFAULT_IDLE_SLOT_TTL_SECONDS = 3600.0

_OPAQUE_HANDLE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$')
_STRICT_ASCII_SCOPE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$')
_EXTRACT_ENQUEUE_ALLOWED_KEYS = frozenset({
    'account_scope',
    'run_id',
    'message_id',
    'source_handle',
    'source_version',
    'memory_epoch',
    'fence_epoch',
    'item_root_ids',
})
_FORBIDDEN_RAW_FIELD_NAMES = frozenset({
    'text',
    'raw_text',
    'raw_input',
    'original_text',
    'original_input',
    'content',
    'message',
    'messages',
    'quote',
    'quotes',
    'prompt',
    'body',
    'payload',
    'prepared_input_utf8',
    'ocr',
    'ocr_text',
    'ocr_excerpt',
    'transcript',
    'summary',
    'sensitive',
    'allergy',
    'diagnosis',
    'email',
    'phone',
    'passport',
    'card',
})


class DispatchChannel(str, Enum):
    """The six mandatory outbound channels gated by ``AccountDispatchPermitGate``."""

    LLM_REQUEST = 'llm_request'
    TOOL_CALL = 'tool_call'
    SSE_INITIAL = 'sse_initial'
    SSE_REPLAY = 'sse_replay'
    NOTIFICATION = 'notification'
    MEMORY_EXTRACT_ENQUEUE_AND_WRITE = 'memory_extract_enqueue_and_write'


ALL_DISPATCH_CHANNELS: frozenset[DispatchChannel] = frozenset(DispatchChannel)


class DispatchPermitError(RuntimeError):
    """Base error for dispatch permit failures (contains fixed codes only, never user prose)."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code


class DbLockHeldDuringDispatchError(DispatchPermitError):
    """Raised when a caller attempts to acquire or hold an outbound permit while holding a DB tx lock."""

    def __init__(self, held_domains: tuple[str, ...]) -> None:
        super().__init__(
            'db_lock_held_during_dispatch',
            f'DB transaction locks forbidden during outbound dispatch: {list(held_domains)}',
        )
        self.held_domains = held_domains


class DispatchPermitTimeoutError(DispatchPermitError):
    """Raised when a bounded permit wait exceeds its deadline."""

    def __init__(self, account_scope: str, kind: str) -> None:
        super().__init__('dispatch_permit_timeout', f'{kind} permit timed out')
        self.account_scope = account_scope
        self.kind = kind


class DispatchDeniedError(DispatchPermitError):
    """Raised when ``SnapshotFenceVerifier`` refuses outbound delivery under the current fence."""

    def __init__(self, reason: str, *, channel: DispatchChannel) -> None:
        super().__init__(reason, f'dispatch denied on {channel.value}: {reason}')
        self.reason = reason
        self.channel = channel


class RawPayloadRejectedError(ValueError):
    """Raised when raw chat text or disallowed sensitive fields are supplied to ``ExtractEnqueueRef``."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(detail or code)
        self.code = code


def _validate_timeout_seconds(value: Any, *, field_name: str = 'timeout_seconds') -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{field_name} must be a finite positive number (never bool)')
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{field_name} must be a finite positive number')
    return fval


def _assert_not_in_running_event_loop(api_name: str) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise DispatchPermitError(
        'sync_wait_in_event_loop_forbidden',
        f'{api_name} cannot block inside a running asyncio event loop; use the async_* API instead',
    )


def _validate_opaque_handle(value: Any, field_name: str) -> str:
    if type(value) is not str or _OPAQUE_HANDLE_RE.fullmatch(value) is None:
        raise RawPayloadRejectedError(
            f'invalid_opaque_handle:{field_name}',
            f'{field_name} must be an opaque ASCII identifier without whitespace or prose',
        )
    return value


def _validate_strict_ascii_scope(value: Any, field_name: str = 'account_scope') -> str:
    if type(value) is not str or _STRICT_ASCII_SCOPE_RE.fullmatch(value) is None:
        raise RawPayloadRejectedError(
            f'invalid_account_scope:{field_name}',
            f'{field_name} must be a restricted ASCII scope token (no spaces, CJK, or JSON)',
        )
    return value


@dataclass(frozen=True)
class ProvenanceClosure:
    """Write-time materialized flat root closure for ``item`` and ``rank`` dependencies.

    Fail-closed invariants:
    - ``provenance_complete`` MUST be ``True`` for any read/dispatch to succeed.
    - Any derivation exceeding ``max_scan`` (default 1000) or containing ANY cyclic/unrooted
      upstream branch sets ``provenance_complete=False``.
    - ``item_root_ids`` and ``rank_root_ids`` are checked independently against ``denied_root_ids``.
    """

    item_root_ids: frozenset[str]
    rank_root_ids: frozenset[str] = frozenset()
    provenance_complete: bool = True
    scanned_nodes: int = 0
    max_scan: int = MAX_PROVENANCE_SCAN

    def __post_init__(self) -> None:
        if type(self.provenance_complete) is not bool:
            raise ValueError('provenance_complete must be bool')
        if type(self.scanned_nodes) is not int or self.scanned_nodes < 0:
            raise ValueError('scanned_nodes must be a non-negative int')
        if type(self.max_scan) is not int or self.max_scan < 1:
            raise ValueError('max_scan must be a positive int')
        if not isinstance(self.item_root_ids, frozenset):
            object.__setattr__(self, 'item_root_ids', frozenset(self.item_root_ids))
        if not isinstance(self.rank_root_ids, frozenset):
            object.__setattr__(self, 'rank_root_ids', frozenset(self.rank_root_ids))
        for root_id in self.item_root_ids | self.rank_root_ids:
            if type(root_id) is not str or not root_id.strip() or '\x00' in root_id:
                raise ValueError('root IDs must be non-empty UTF-8 strings without NUL')

    @classmethod
    def complete(
        cls,
        *,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        scanned_nodes: int = 0,
        max_scan: int = MAX_PROVENANCE_SCAN,
    ) -> ProvenanceClosure:
        items = frozenset(item_root_ids)
        ranks = frozenset(rank_root_ids)
        effective_scanned = max(scanned_nodes, len(items | ranks))
        within_bound = (
            effective_scanned <= max_scan
            and len(items) <= max_scan
            and len(ranks) <= max_scan
        )
        return cls(
            item_root_ids=items,
            rank_root_ids=ranks,
            provenance_complete=within_bound,
            scanned_nodes=effective_scanned,
            max_scan=max_scan,
        )

    @classmethod
    def incomplete(
        cls,
        *,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        scanned_nodes: int = 0,
        max_scan: int = MAX_PROVENANCE_SCAN,
    ) -> ProvenanceClosure:
        return cls(
            item_root_ids=frozenset(item_root_ids),
            rank_root_ids=frozenset(rank_root_ids),
            provenance_complete=False,
            scanned_nodes=scanned_nodes,
            max_scan=max_scan,
        )

    @classmethod
    def merge(
        cls,
        *parents: ProvenanceClosure,
        extra_item_roots: Iterable[str] = (),
        extra_rank_roots: Iterable[str] = (),
        max_scan: int = MAX_PROVENANCE_SCAN,
    ) -> ProvenanceClosure:
        """Materialize a derived object's flat closure from all parent closures (no post-hoc laundering)."""
        item_roots: set[str] = set(extra_item_roots)
        rank_roots: set[str] = set(extra_rank_roots)
        complete = True
        scanned = 0
        for parent in parents:
            if not parent.provenance_complete:
                complete = False
            item_roots |= parent.item_root_ids
            rank_roots |= parent.rank_root_ids
            scanned += max(parent.scanned_nodes, 1)
        scanned = max(scanned, len(item_roots | rank_roots))
        if scanned > max_scan or len(item_roots) > max_scan or len(rank_roots) > max_scan:
            complete = False
        return cls(
            item_root_ids=frozenset(item_roots),
            rank_root_ids=frozenset(rank_roots),
            provenance_complete=complete,
            scanned_nodes=scanned,
            max_scan=max_scan,
        )

    @classmethod
    def materialize_from_graph(
        cls,
        item_node_ids: Iterable[str],
        *,
        rank_node_ids: Iterable[str] = (),
        parents_of: Callable[[str], Iterable[str] | None],
        root_ids: frozenset[str] | None = None,
        max_scan: int = MAX_PROVENANCE_SCAN,
    ) -> ProvenanceClosure:
        """Walk derivation edges up to ``max_scan`` and verify EVERY upstream branch converges to a valid root.

        Fail-closed triggers:
        - Exceeding ``max_scan`` nodes (e.g. 1001 or 10000 with ``max_scan=1000``).
        - ``parents_of(node_id)`` returning ``None`` (missing/unknown provenance).
        - ANY cycle in ANY reachable upstream branch — even if a sibling branch reached a valid root!
        """
        if type(max_scan) is not int or max_scan < 1:
            raise ValueError('max_scan must be a positive int')

        def walk(seeds: Iterable[str]) -> tuple[frozenset[str], bool, int]:
            seed_list = tuple(seeds)
            if not seed_list:
                return frozenset(), True, 0
            visited: set[str] = set()
            roots: set[str] = set()
            edges: dict[str, tuple[str, ...]] = {}
            queue: deque[str] = deque(seed_list)
            complete = True
            scanned = 0
            while queue:
                node = queue.popleft()
                if node in visited:
                    continue
                visited.add(node)
                scanned += 1
                if scanned > max_scan:
                    complete = False
                    break
                if root_ids is not None and node in root_ids:
                    roots.add(node)
                    edges[node] = ()
                    continue
                parents = parents_of(node)
                if parents is None:
                    complete = False
                    continue
                parent_list = tuple(parents)
                edges[node] = parent_list
                if not parent_list:
                    roots.add(node)
                else:
                    for parent in parent_list:
                        if parent not in visited:
                            queue.append(parent)
            if complete:
                # Verify per-branch convergence with iterative 3-color DFS (catches mixed valid-root + cycle graphs!).
                color: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=converged
                for start in seed_list:
                    if color.get(start, 0) == 2:
                        continue
                    stack: list[tuple[str, int]] = [(start, 0)]
                    color[start] = 1
                    while stack:
                        curr, idx = stack[-1]
                        plist = edges.get(curr)
                        if plist is None:
                            complete = False
                            break
                        if idx < len(plist):
                            stack[-1] = (curr, idx + 1)
                            nxt = plist[idx]
                            nxt_color = color.get(nxt, 0)
                            if nxt_color == 1:
                                # Back-edge cycle detected in an upstream branch -> fail closed!
                                complete = False
                                break
                            if nxt_color == 0:
                                color[nxt] = 1
                                stack.append((nxt, 0))
                        else:
                            color[curr] = 2
                            stack.pop()
                    if not complete:
                        break
            if complete and not roots:
                complete = False
            return frozenset(roots), complete, scanned

        item_roots, item_ok, item_scanned = walk(item_node_ids)
        rank_roots, rank_ok, rank_scanned = walk(rank_node_ids)
        total_scanned = item_scanned + rank_scanned
        complete = item_ok and rank_ok and total_scanned <= max_scan
        return cls(
            item_root_ids=item_roots,
            rank_root_ids=rank_roots,
            provenance_complete=complete,
            scanned_nodes=total_scanned,
            max_scan=max_scan,
        )

    def check_allowed(self, denied_root_ids: frozenset[str]) -> tuple[bool, str | None]:
        """Return ``(True, None)`` iff closure is complete, within bound, and disjoint from ``denied_root_ids``."""
        if not self.provenance_complete:
            return False, 'provenance_incomplete'
        if self.scanned_nodes > self.max_scan:
            return False, 'provenance_scan_limit_exceeded'
        if len(self.item_root_ids) > self.max_scan or len(self.rank_root_ids) > self.max_scan:
            return False, 'provenance_root_limit_exceeded'
        if self.item_root_ids & denied_root_ids:
            return False, 'item_root_denied'
        if self.rank_root_ids & denied_root_ids:
            return False, 'rank_root_denied'
        return True, None


@dataclass(frozen=True)
class DispatchSnapshot:
    """Caller-captured snapshot metadata re-verified inside the short-lived shared dispatch permit."""

    dispatch_id: str
    account_scope: str
    principal_id: str
    memory_epoch: int | None
    provenance: ProvenanceClosure
    fence_epoch: int | None = None
    requires_consent: bool = False
    external_target: str = 'outbound'

    def __post_init__(self) -> None:
        validate_scope(self.account_scope, field_name='account_scope')
        _validate_opaque_handle(self.dispatch_id, 'dispatch_id')
        if type(self.principal_id) is not str or not self.principal_id.strip():
            raise ValueError('principal_id required')
        if self.memory_epoch is not None and (type(self.memory_epoch) is not int or self.memory_epoch < 0):
            raise ValueError('memory_epoch must be None or non-negative int')
        if self.fence_epoch is not None and (type(self.fence_epoch) is not int or self.fence_epoch < 0):
            raise ValueError('fence_epoch must be None or non-negative int')
        if not isinstance(self.provenance, ProvenanceClosure):
            raise ValueError('provenance must be a ProvenanceClosure')
        if type(self.requires_consent) is not bool:
            raise ValueError('requires_consent must be bool')


@dataclass(frozen=True)
class CurrentAccountFenceState:
    """Fresh authoritative fence state fetched inside the short-lived dispatch permit."""

    account_scope: str
    principal_id: str
    memory_epoch_state: MemoryEpochState
    consent_state: str  # 'granted' | 'withdrawn' | 'unrecorded' | 'unreadable'
    denied_root_ids: frozenset[str] = frozenset()
    fence_epoch: int = 0
    account_active: bool = True
    erasure_fence_complete: bool = True

    def __post_init__(self) -> None:
        validate_scope(self.account_scope, field_name='account_scope')
        if type(self.principal_id) is not str or not self.principal_id.strip():
            raise ValueError('principal_id required')
        if not isinstance(self.memory_epoch_state, MemoryEpochState):
            raise ValueError('memory_epoch_state must be a MemoryEpochState')
        if self.consent_state not in ('granted', 'withdrawn', 'unrecorded', 'unreadable'):
            raise ValueError(f'invalid consent_state: {self.consent_state!r}')
        if not isinstance(self.denied_root_ids, frozenset):
            object.__setattr__(self, 'denied_root_ids', frozenset(self.denied_root_ids))
        if type(self.fence_epoch) is not int or self.fence_epoch < 0:
            raise ValueError('fence_epoch must be a non-negative int')
        if type(self.account_active) is not bool or type(self.erasure_fence_complete) is not bool:
            raise ValueError('account_active and erasure_fence_complete must be bool')


@dataclass(frozen=True)
class FenceVerificationResult:
    """Result of ``SnapshotFenceVerifier.verify``."""

    allowed: bool
    reason: str | None = None
    verified_memory_epoch: int | None = None
    verified_fence_epoch: int = 0


class SnapshotFenceVerifier:
    """Mandatory fence re-verification executed strictly inside every outbound ``shared`` permit."""

    def verify(
        self,
        snapshot: DispatchSnapshot,
        current: CurrentAccountFenceState,
        channel: DispatchChannel,
    ) -> FenceVerificationResult:
        if not isinstance(channel, DispatchChannel):
            raise ValueError(f'channel must be a DispatchChannel, got {channel!r}')
        if snapshot.account_scope != current.account_scope:
            return FenceVerificationResult(False, 'account_scope_mismatch')
        if not current.account_active:
            return FenceVerificationResult(False, 'account_inactive')
        if snapshot.principal_id != current.principal_id:
            return FenceVerificationResult(False, 'principal_mismatch')
        if not current.erasure_fence_complete:
            return FenceVerificationResult(False, 'erasure_fence_incomplete')
        if current.memory_epoch_state.initialized and current.memory_epoch_state.active is not True:
            return FenceVerificationResult(False, 'memory_scope_inactive')
        if not epochs_match(snapshot.memory_epoch, current.memory_epoch_state.epoch):
            return FenceVerificationResult(False, 'memory_epoch_mismatch')
        if snapshot.fence_epoch is not None and snapshot.fence_epoch != current.fence_epoch:
            return FenceVerificationResult(False, 'fence_epoch_mismatch')
        consent_needed = snapshot.requires_consent or channel is DispatchChannel.MEMORY_EXTRACT_ENQUEUE_AND_WRITE
        if consent_needed and current.consent_state != 'granted':
            return FenceVerificationResult(False, f'consent_not_granted:{current.consent_state}')
        prov_ok, prov_reason = snapshot.provenance.check_allowed(current.denied_root_ids)
        if not prov_ok:
            return FenceVerificationResult(False, prov_reason)
        return FenceVerificationResult(
            allowed=True,
            reason=None,
            verified_memory_epoch=current.memory_epoch_state.epoch,
            verified_fence_epoch=current.fence_epoch,
        )


@dataclass(frozen=True)
class ExtractEnqueueRef:
    """Handle-only async queue payload for ``memory.extract`` jobs.

    Statically forbids raw chat text, free-text/CJK/JSON scopes, Mapping/bytearray root containers,
    quotes, OCR text, or sensitive fields so unverified prose can NEVER enter the async queue.
    """

    account_scope: str
    run_id: str
    message_id: str
    source_handle: str
    source_version: int
    memory_epoch: int | None
    fence_epoch: int = 0
    item_root_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_strict_ascii_scope(self.account_scope, 'account_scope')
        _validate_opaque_handle(self.run_id, 'run_id')
        _validate_opaque_handle(self.message_id, 'message_id')
        _validate_opaque_handle(self.source_handle, 'source_handle')
        if type(self.source_version) is not int or self.source_version < 1:
            raise RawPayloadRejectedError('invalid_source_version', 'source_version must be int >= 1')
        if self.memory_epoch is not None and (type(self.memory_epoch) is not int or self.memory_epoch < 0):
            raise RawPayloadRejectedError('invalid_memory_epoch', 'memory_epoch must be None or int >= 0')
        if type(self.fence_epoch) is not int or self.fence_epoch < 0:
            raise RawPayloadRejectedError('invalid_fence_epoch', 'fence_epoch must be int >= 0')
        if not isinstance(self.item_root_ids, (tuple, list, set, frozenset)):
            raise RawPayloadRejectedError(
                'invalid_item_root_ids',
                'item_root_ids must be a tuple, list, set, or frozenset of opaque handles',
            )
        roots = tuple(self.item_root_ids)
        if len(roots) > MAX_PROVENANCE_SCAN:
            raise RawPayloadRejectedError('item_root_ids_exceeds_bound', 'too many item_root_ids')
        for root_id in roots:
            _validate_opaque_handle(root_id, 'item_root_ids')
        object.__setattr__(self, 'item_root_ids', roots)

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> ExtractEnqueueRef:
        """Strictly construct from a mapping, rejecting any raw text or unknown keys."""
        if not isinstance(payload, Mapping):
            raise RawPayloadRejectedError('mapping_required', 'ExtractEnqueueRef payload must be a mapping')
        keys = set(payload.keys())
        forbidden = keys & _FORBIDDEN_RAW_FIELD_NAMES
        if forbidden:
            raise RawPayloadRejectedError(
                'forbidden_raw_fields',
                f'raw/sensitive fields forbidden in ExtractEnqueueRef: {sorted(forbidden)}',
            )
        unknown = keys - _EXTRACT_ENQUEUE_ALLOWED_KEYS
        if unknown:
            raise RawPayloadRejectedError(
                'unknown_enqueue_fields',
                f'only handle/version/epoch fields allowed in ExtractEnqueueRef: {sorted(unknown)}',
            )
        required = {'account_scope', 'run_id', 'message_id', 'source_handle', 'source_version', 'memory_epoch'}
        missing = required - keys
        if missing:
            raise RawPayloadRejectedError(
                'missing_enqueue_fields',
                f'missing required ExtractEnqueueRef fields: {sorted(missing)}',
            )
        raw_roots = payload.get('item_root_ids', ())
        if not isinstance(raw_roots, (tuple, list, set, frozenset)):
            raise RawPayloadRejectedError(
                'invalid_item_root_ids',
                'item_root_ids must be a tuple, list, set, or frozenset of opaque handles',
            )
        return cls(
            account_scope=payload['account_scope'],
            run_id=payload['run_id'],
            message_id=payload['message_id'],
            source_handle=payload['source_handle'],
            source_version=payload['source_version'],
            memory_epoch=payload['memory_epoch'],
            fence_epoch=payload.get('fence_epoch', 0),
            item_root_ids=tuple(raw_roots),
        )

    def to_queue_dict(self) -> dict[str, Any]:
        return {
            'account_scope': self.account_scope,
            'run_id': self.run_id,
            'message_id': self.message_id,
            'source_handle': self.source_handle,
            'source_version': self.source_version,
            'memory_epoch': self.memory_epoch,
            'fence_epoch': self.fence_epoch,
            'item_root_ids': list(self.item_root_ids),
        }

    def to_queue_bytes(self) -> bytes:
        return json.dumps(self.to_queue_dict(), sort_keys=True, separators=(',', ':')).encode('utf-8')


@dataclass(frozen=True)
class DispatchedBoundaryEntry:
    """Metadata-only record of a packet that already crossed the outbound boundary."""

    dispatch_id: str
    channel: DispatchChannel
    memory_epoch: int | None
    fence_epoch: int
    item_root_ids: frozenset[str]
    rank_root_ids: frozenset[str]
    dispatched_at_mono: float
    external_target: str


@dataclass(frozen=True)
class AlreadyDispatchedBoundary:
    """Honest boundary report when revocation/erasure arrives after packets already left the boundary."""

    account_scope: str
    already_left_boundary: bool
    recallable: bool
    honest_status: str
    dispatched_records: tuple[DispatchedBoundaryEntry, ...]
    limits: tuple[str, ...] = (
        'already_sent_model_requests',
        'already_displayed_history',
        'external_provider_retention',
    )

    def __post_init__(self) -> None:
        if self.already_left_boundary and self.recallable:
            raise ValueError('already dispatched packets can NEVER be claimed recallable')


@dataclass(frozen=True)
class ReceiptDisplayField:
    """One display field on an already-committed server receipt, carrying its own root provenance."""

    key: str
    text: str
    provenance: ProvenanceClosure
    redacted_fallback: str | None = None


@dataclass(frozen=True)
class CommittedReceipt:
    """Server-committed receipt (e.g. ``status='SAVED'``) awaiting outbound delivery or reconnect query."""

    action_id: str
    status: str
    trip_version: int
    basis_id: str
    display_fields: tuple[ReceiptDisplayField, ...]
    snapshot_memory_epoch: int | None = None

    def __post_init__(self) -> None:
        if type(self.status) is not str or not self.status.strip():
            raise ValueError('receipt status required')
        if type(self.trip_version) is not int or self.trip_version < 1:
            raise ValueError('trip_version must be int >= 1')


@dataclass(frozen=True)
class ProjectedReceiptField:
    key: str
    text: str
    redacted: bool
    redaction_reason: str | None = None


@dataclass(frozen=True)
class ProjectedCommittedReceipt:
    """Fence-projected receipt: preserves committed ``SAVED`` truth while redacting revoked display fields."""

    action_id: str
    status: str
    trip_version: int
    basis_id: str
    display_fields: tuple[ProjectedReceiptField, ...]
    fence_epoch: int
    memory_epoch: int | None
    any_redacted: bool

    def field_map(self) -> dict[str, str]:
        return {item.key: item.text for item in self.display_fields}


def _normalize_match_text(text: str) -> str:
    stripped = ''.join(ch for ch in text if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return unicodedata.normalize('NFKC', stripped).casefold()


def _text_hits_tokens(text: str, normalized_tokens: tuple[str, ...]) -> bool:
    if not normalized_tokens:
        return False
    norm_text = _normalize_match_text(text)
    compact_text = ''.join(norm_text.split())
    for tok in normalized_tokens:
        if tok in norm_text:
            return True
        compact_tok = ''.join(tok.split())
        if len(compact_tok) >= 2 and compact_tok in compact_text:
            return True
    return False


def project_committed_receipt_for_outbound(
    receipt: CommittedReceipt,
    current_state: CurrentAccountFenceState,
    *,
    redact_tokens: Iterable[str] = (),
    placeholder: str = '[已按隐私设置隐藏]',
) -> ProjectedCommittedReceipt:
    """Project a server-committed receipt under the current fence (Adversarial #28).

    Hard guarantees:
    1. ``status`` (e.g. ``'SAVED'``), ``trip_version``, ``action_id``, and ``basis_id`` remain
       100% immutable — a post-commit memory revocation NEVER denies a committed save.
    2. Any display field whose provenance is incomplete, hits ``denied_root_ids`` (item OR rank),
       or contains any revoked ``redact_tokens`` is replaced with a safe fallback (itself verified
       against ``redact_tokens`` before emission, falling back to ``placeholder`` if tainted).
    3. Old raw text can never bypass the new fence.
    """
    normalized_tokens = tuple(
        tok for tok in (_normalize_match_text(t).strip() for t in redact_tokens if isinstance(t, str))
        if tok
    )
    projected_fields: list[ProjectedReceiptField] = []
    any_redacted = False
    for item in receipt.display_fields:
        allowed, reason = item.provenance.check_allowed(current_state.denied_root_ids)
        token_hit = _text_hits_tokens(item.text, normalized_tokens) if allowed else False
        if not allowed or token_hit:
            any_redacted = True
            safe_text = item.redacted_fallback if item.redacted_fallback is not None else placeholder
            if _text_hits_tokens(safe_text, normalized_tokens):
                safe_text = placeholder
            projected_fields.append(
                ProjectedReceiptField(
                    key=item.key,
                    text=safe_text,
                    redacted=True,
                    redaction_reason=reason if not allowed else 'redact_token_matched',
                )
            )
        else:
            projected_fields.append(
                ProjectedReceiptField(
                    key=item.key,
                    text=item.text,
                    redacted=False,
                    redaction_reason=None,
                )
            )
    return ProjectedCommittedReceipt(
        action_id=receipt.action_id,
        status=receipt.status,
        trip_version=receipt.trip_version,
        basis_id=receipt.basis_id,
        display_fields=tuple(projected_fields),
        fence_epoch=current_state.fence_epoch,
        memory_epoch=current_state.memory_epoch_state.epoch,
        any_redacted=any_redacted,
    )


class _Waiter:
    """Unified sync/async waiter slot for the per-account writer-preferring RWLock."""

    __slots__ = ('is_async', 'event', 'loop', 'future', 'granted', 'cancelled')

    def __init__(self, *, is_async: bool) -> None:
        self.is_async = is_async
        self.granted = False
        self.cancelled = False
        if is_async:
            self.event = None
            self.loop = asyncio.get_running_loop()
            self.future: asyncio.Future[bool] | None = self.loop.create_future()
        else:
            self.event = threading.Event()
            self.loop = None
            self.future = None

    def is_dead(self) -> bool:
        if self.cancelled:
            return True
        if self.is_async:
            assert self.loop is not None and self.future is not None
            return self.loop.is_closed() or self.future.done()
        return False

    def wake(self) -> bool:
        """Attempt to deliver grant to waiter; returns ``False`` if loop closed or future already done."""
        if self.is_dead():
            return False
        if self.is_async:
            assert self.loop is not None and self.future is not None
            fut = self.future

            def _resolve() -> None:
                if not fut.done():
                    fut.set_result(True)

            try:
                self.loop.call_soon_threadsafe(_resolve)
            except RuntimeError:
                return False
            self.granted = True
            return True
        assert self.event is not None
        self.granted = True
        self.event.set()
        return True


class _AccountPermitSlot:
    """Writer-preferring RWLock + bounded outbound boundary ledger for one account."""

    def __init__(self, account_scope: str, *, ledger_size: int = DEFAULT_DISPATCH_LEDGER_SIZE) -> None:
        self.account_scope = account_scope
        self._mu = threading.Lock()
        self._active_readers = 0
        self._active_writer = False
        self._waiting_writers = 0
        self._writer_generation = 0
        self._reader_waiters: deque[_Waiter] = deque()
        self._writer_waiters: deque[_Waiter] = deque()
        self._dispatched_ledger: deque[DispatchedBoundaryEntry] = deque(maxlen=ledger_size)
        self._checkout_refcount = 0
        self.last_used_mono = time.monotonic()

    def _prune_dead_writers_locked(self) -> None:
        if not self._writer_waiters:
            return
        kept: deque[_Waiter] = deque()
        for waiter in self._writer_waiters:
            if waiter.cancelled:
                continue
            if waiter.is_dead():
                waiter.cancelled = True
                self._waiting_writers -= 1
                continue
            kept.append(waiter)
        self._writer_waiters = kept

    def _wake_next_locked(self) -> None:
        if self._active_writer:
            return
        self._prune_dead_writers_locked()
        while self._writer_waiters:
            if self._active_readers > 0:
                return
            waiter = self._writer_waiters.popleft()
            if waiter.cancelled:
                continue
            self._waiting_writers -= 1
            if not waiter.wake():
                waiter.cancelled = True
                continue
            self._active_writer = True
            self._writer_generation += 1
            return
        if self._waiting_writers > 0:
            return
        while self._reader_waiters:
            waiter = self._reader_waiters.popleft()
            if waiter.is_dead():
                waiter.cancelled = True
                continue
            if not waiter.wake():
                waiter.cancelled = True
                continue
            self._active_readers += 1

    def _try_or_queue_shared(self, *, is_async: bool) -> _Waiter | None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            self._prune_dead_writers_locked()
            if not self._active_writer and self._waiting_writers == 0:
                self._active_readers += 1
                return None
            waiter = _Waiter(is_async=is_async)
            self._reader_waiters.append(waiter)
            return waiter

    def _cancel_or_release_shared(self, waiter: _Waiter) -> None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            if waiter.granted:
                self._active_readers -= 1
                if self._active_readers == 0:
                    self._wake_next_locked()
            else:
                waiter.cancelled = True

    def acquire_shared_sync(self, timeout: float) -> None:
        waiter = self._try_or_queue_shared(is_async=False)
        if waiter is None:
            return
        assert waiter.event is not None
        if not waiter.event.wait(timeout):
            self._cancel_or_release_shared(waiter)
            raise DispatchPermitTimeoutError(self.account_scope, 'shared')

    async def acquire_shared_async(self, timeout: float) -> None:
        waiter = self._try_or_queue_shared(is_async=True)
        if waiter is None:
            return
        assert waiter.future is not None
        try:
            await asyncio.wait_for(asyncio.shield(waiter.future), timeout=timeout)
        except (TimeoutError, asyncio.TimeoutError):
            self._cancel_or_release_shared(waiter)
            raise DispatchPermitTimeoutError(self.account_scope, 'shared') from None
        except BaseException:
            self._cancel_or_release_shared(waiter)
            raise

    def release_shared(self) -> None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            self._active_readers -= 1
            if self._active_readers == 0:
                self._wake_next_locked()

    def _try_or_queue_exclusive(self, *, is_async: bool) -> tuple[_Waiter | None, int]:
        with self._mu:
            self.last_used_mono = time.monotonic()
            self._prune_dead_writers_locked()
            if not self._active_writer and self._active_readers == 0 and self._waiting_writers == 0:
                self._active_writer = True
                self._writer_generation += 1
                return None, self._writer_generation
            self._waiting_writers += 1
            waiter = _Waiter(is_async=is_async)
            self._writer_waiters.append(waiter)
            return waiter, 0

    def _cancel_or_release_exclusive(self, waiter: _Waiter) -> None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            if waiter.granted:
                self._active_writer = False
                self._wake_next_locked()
            else:
                if not waiter.cancelled:
                    waiter.cancelled = True
                    self._waiting_writers -= 1
                self._wake_next_locked()

    def acquire_exclusive_sync(self, timeout: float) -> int:
        waiter, gen = self._try_or_queue_exclusive(is_async=False)
        if waiter is None:
            return gen
        assert waiter.event is not None
        if not waiter.event.wait(timeout):
            self._cancel_or_release_exclusive(waiter)
            raise DispatchPermitTimeoutError(self.account_scope, 'exclusive')
        with self._mu:
            return self._writer_generation

    async def acquire_exclusive_async(self, timeout: float) -> int:
        waiter, gen = self._try_or_queue_exclusive(is_async=True)
        if waiter is None:
            return gen
        assert waiter.future is not None
        try:
            await asyncio.wait_for(asyncio.shield(waiter.future), timeout=timeout)
        except (TimeoutError, asyncio.TimeoutError):
            self._cancel_or_release_exclusive(waiter)
            raise DispatchPermitTimeoutError(self.account_scope, 'exclusive') from None
        except BaseException:
            self._cancel_or_release_exclusive(waiter)
            raise
        with self._mu:
            return self._writer_generation

    def release_exclusive(self) -> None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            self._active_writer = False
            self._wake_next_locked()

    def record_dispatched(self, entry: DispatchedBoundaryEntry) -> None:
        with self._mu:
            self.last_used_mono = time.monotonic()
            self._dispatched_ledger.append(entry)

    def assess_already_dispatched(
        self,
        *,
        revoked_root_ids: Iterable[str] = (),
        target_dispatch_ids: Iterable[str] = (),
        since_mono: float | None = None,
    ) -> AlreadyDispatchedBoundary:
        revoked_set = frozenset(revoked_root_ids)
        dispatch_set = frozenset(target_dispatch_ids)
        with self._mu:
            entries = tuple(self._dispatched_ledger)
        matched: list[DispatchedBoundaryEntry] = []
        for entry in entries:
            if since_mono is not None and entry.dispatched_at_mono < since_mono:
                continue
            by_id = bool(dispatch_set) and entry.dispatch_id in dispatch_set
            by_root = bool(revoked_set) and bool((entry.item_root_ids | entry.rank_root_ids) & revoked_set)
            if by_id or by_root:
                matched.append(entry)
        already_left = bool(matched)
        return AlreadyDispatchedBoundary(
            account_scope=self.account_scope,
            already_left_boundary=already_left,
            recallable=False,
            honest_status='already_dispatched_cannot_recall' if already_left else 'intercepted_before_boundary',
            dispatched_records=tuple(matched),
        )

    def is_idle(self) -> bool:
        with self._mu:
            self._prune_dead_writers_locked()
            live_readers = any(not w.is_dead() for w in self._reader_waiters)
            return (
                self._active_readers == 0
                and not self._active_writer
                and self._waiting_writers == 0
                and not live_readers
            )

    def stats(self) -> dict[str, Any]:
        with self._mu:
            self._prune_dead_writers_locked()
            return {
                'active_readers': self._active_readers,
                'active_writer': self._active_writer,
                'waiting_writers': self._waiting_writers,
                'writer_generation': self._writer_generation,
                'dispatched_count': len(self._dispatched_ledger),
            }


class SharedPermitLease:
    """Active short-lived shared dispatch permit granted for one outbound transmission."""

    def __init__(
        self,
        slot: _AccountPermitSlot,
        channel: DispatchChannel,
        snapshot: DispatchSnapshot,
        verification: FenceVerificationResult,
    ) -> None:
        self._slot = slot
        self.channel = channel
        self.snapshot = snapshot
        self.verification = verification
        self._active = True
        self._marked = False
        self.acquired_at_mono = time.monotonic()

    def _close(self) -> None:
        self._active = False

    def mark_dispatched(self) -> DispatchedBoundaryEntry:
        """Record that this packet has crossed the outbound boundary (cannot be recalled retroactively)."""
        if not self._active:
            raise DispatchPermitError('permit_expired', 'cannot mark_dispatched after permit release')
        if self._marked:
            raise DispatchPermitError('already_marked', 'dispatch already recorded for this permit')
        entry = DispatchedBoundaryEntry(
            dispatch_id=self.snapshot.dispatch_id,
            channel=self.channel,
            memory_epoch=self.verification.verified_memory_epoch,
            fence_epoch=self.verification.verified_fence_epoch,
            item_root_ids=self.snapshot.provenance.item_root_ids,
            rank_root_ids=self.snapshot.provenance.rank_root_ids,
            dispatched_at_mono=time.monotonic(),
            external_target=self.snapshot.external_target,
        )
        self._slot.record_dispatched(entry)
        self._marked = True
        return entry


class ExclusivePermitLease:
    """Active exclusive permit held during privacy revocation / erasure fence installation."""

    def __init__(self, slot: _AccountPermitSlot, *, reason: str, generation: int) -> None:
        self._slot = slot
        self.account_scope = slot.account_scope
        self.reason = reason
        self.generation = generation
        self._active = True
        self.acquired_at_mono = time.monotonic()

    def _close(self) -> None:
        self._active = False

    def assess_already_dispatched(
        self,
        *,
        revoked_root_ids: Iterable[str] = (),
        target_dispatch_ids: Iterable[str] = (),
        since_mono: float | None = None,
    ) -> AlreadyDispatchedBoundary:
        """Honestly report any packets that already left the outbound boundary before this revocation."""
        if not self._active:
            raise DispatchPermitError('permit_expired', 'exclusive permit already released')
        return self._slot.assess_already_dispatched(
            revoked_root_ids=revoked_root_ids,
            target_dispatch_ids=target_dispatch_ids,
            since_mono=since_mono,
        )


def _assert_no_db_locks_held() -> None:
    held = current_locks()
    if held:
        raise DbLockHeldDuringDispatchError(tuple(rec.domain.value for rec in held))


def _unredacted_receipt_roots(
    receipt: CommittedReceipt,
    projected: ProjectedCommittedReceipt,
) -> tuple[frozenset[str], frozenset[str]]:
    item_roots: set[str] = set()
    rank_roots: set[str] = set()
    for raw_field, proj_field in zip(receipt.display_fields, projected.display_fields):
        if not proj_field.redacted:
            item_roots |= raw_field.provenance.item_root_ids
            rank_roots |= raw_field.provenance.rank_root_ids
    return frozenset(item_roots), frozenset(rank_roots)


class AccountDispatchPermitGate:
    """Process-local per-account writer-preferring dispatch permit gate for all 6 outbound channels.

    Usage contract:
    - NEVER hold a DB transaction lock across LLM / tool / SSE / notification waits.
    - NEVER call synchronous permit methods inside a running ``asyncio`` event loop (use ``async_*``).
    - Outbound dispatchers acquire a bounded ``shared_permit`` / ``async_shared_permit`` at the
      exact moment of outbound transmission; ``SnapshotFenceVerifier`` re-checks fresh account
      fence state inside the permit.
    - Privacy revocation / erasure acquires ``exclusive_permit`` / ``async_exclusive_permit``
      (writer-preferring, so slow readers cannot starve revocation).
    """

    def __init__(
        self,
        *,
        verifier: SnapshotFenceVerifier | None = None,
        default_timeout_seconds: float = DEFAULT_PERMIT_TIMEOUT_SECONDS,
        ledger_size: int = DEFAULT_DISPATCH_LEDGER_SIZE,
        max_account_slots: int = DEFAULT_MAX_ACCOUNT_SLOTS,
        idle_slot_ttl_seconds: float = DEFAULT_IDLE_SLOT_TTL_SECONDS,
    ) -> None:
        self._verifier = verifier or SnapshotFenceVerifier()
        self._default_timeout = _validate_timeout_seconds(default_timeout_seconds, field_name='default_timeout_seconds')
        if type(ledger_size) is not int or ledger_size < 1:
            raise ValueError('ledger_size must be a positive int')
        if type(max_account_slots) is not int or max_account_slots < 1:
            raise ValueError('max_account_slots must be a positive int')
        self._idle_slot_ttl = _validate_timeout_seconds(idle_slot_ttl_seconds, field_name='idle_slot_ttl_seconds')
        self._ledger_size = ledger_size
        self._max_account_slots = max_account_slots
        self._mu = threading.Lock()
        self._slots: dict[str, _AccountPermitSlot] = {}

    def prune_idle_slots(self, *, max_idle_seconds: float | None = None) -> int:
        """Evict idle per-account slots older than ``max_idle_seconds`` (returns count removed)."""
        ttl = self._idle_slot_ttl if max_idle_seconds is None else _validate_timeout_seconds(
            max_idle_seconds, field_name='max_idle_seconds'
        )
        cutoff = time.monotonic() - ttl
        removed = 0
        with self._mu:
            for scope in list(self._slots):
                slot = self._slots[scope]
                if slot._checkout_refcount == 0 and slot.last_used_mono <= cutoff and slot.is_idle():
                    del self._slots[scope]
                    removed += 1
        return removed

    def _evict_overflow_locked(self) -> None:
        if len(self._slots) < self._max_account_slots:
            return
        idle_candidates = [
            (slot.last_used_mono, scope)
            for scope, slot in self._slots.items()
            if slot._checkout_refcount == 0 and slot.is_idle()
        ]
        idle_candidates.sort()
        excess = len(self._slots) - self._max_account_slots + 1
        for _, scope in idle_candidates[:excess]:
            self._slots.pop(scope, None)

    def _slot(self, account_scope: str) -> _AccountPermitSlot:
        validate_scope(account_scope, field_name='account_scope')
        with self._mu:
            slot = self._slots.get(account_scope)
            if slot is None:
                self._evict_overflow_locked()
                slot = _AccountPermitSlot(account_scope, ledger_size=self._ledger_size)
                self._slots[account_scope] = slot
            slot.last_used_mono = time.monotonic()
            return slot

    @contextmanager
    def checkout_slot(self, account_scope: str) -> Iterator[_AccountPermitSlot]:
        """Pin an account slot with ``_checkout_refcount`` under ``self._mu`` so concurrent eviction cannot split-brain it."""
        validate_scope(account_scope, field_name='account_scope')
        with self._mu:
            slot = self._slots.get(account_scope)
            if slot is None:
                self._evict_overflow_locked()
                slot = _AccountPermitSlot(account_scope, ledger_size=self._ledger_size)
                self._slots[account_scope] = slot
            slot._checkout_refcount += 1
            slot.last_used_mono = time.monotonic()
        try:
            yield slot
        finally:
            with self._mu:
                slot._checkout_refcount -= 1
                slot.last_used_mono = time.monotonic()

    def slot_count(self) -> int:
        with self._mu:
            return len(self._slots)

    def account_stats(self, account_scope: str) -> dict[str, Any]:
        with self.checkout_slot(account_scope) as slot:
            return slot.stats()

    def assess_already_dispatched(
        self,
        account_scope: str,
        *,
        revoked_root_ids: Iterable[str] = (),
        target_dispatch_ids: Iterable[str] = (),
        since_mono: float | None = None,
    ) -> AlreadyDispatchedBoundary:
        with self.checkout_slot(account_scope) as slot:
            return slot.assess_already_dispatched(
                revoked_root_ids=revoked_root_ids,
                target_dispatch_ids=target_dispatch_ids,
                since_mono=since_mono,
            )

    def _resolve_timeout(self, timeout_seconds: float | None) -> float:
        if timeout_seconds is None:
            return self._default_timeout
        return _validate_timeout_seconds(timeout_seconds, field_name='timeout_seconds')

    @staticmethod
    def _validate_shared_request(account_scope: str, channel: DispatchChannel, snapshot: DispatchSnapshot) -> None:
        if not isinstance(channel, DispatchChannel):
            raise ValueError(f'channel must be a DispatchChannel, got {channel!r}')
        validate_scope(account_scope, field_name='account_scope')
        if not isinstance(snapshot, DispatchSnapshot):
            raise DispatchDeniedError('invalid_snapshot', channel=channel)
        if snapshot.account_scope != account_scope:
            raise DispatchDeniedError('account_scope_mismatch', channel=channel)

    @contextmanager
    def shared_permit(
        self,
        account_scope: str,
        channel: DispatchChannel,
        *,
        snapshot: DispatchSnapshot,
        fetch_current_state: Callable[[], CurrentAccountFenceState],
        timeout_seconds: float | None = None,
    ) -> Iterator[SharedPermitLease]:
        """Acquire a short-lived synchronous shared permit and re-verify the snapshot fence."""
        _assert_not_in_running_event_loop('shared_permit')
        self._validate_shared_request(account_scope, channel, snapshot)
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            slot.acquire_shared_sync(timeout)
            lease: SharedPermitLease | None = None
            try:
                current = fetch_current_state()
                _assert_no_db_locks_held()
                if not isinstance(current, CurrentAccountFenceState):
                    raise DispatchDeniedError('fence_state_unavailable', channel=channel)
                result = self._verifier.verify(snapshot, current, channel)
                if not result.allowed:
                    raise DispatchDeniedError(result.reason or 'fence_denied', channel=channel)
                lease = SharedPermitLease(slot, channel, snapshot, result)
                yield lease
            finally:
                if lease is not None:
                    lease._close()
                slot.release_shared()

    @asynccontextmanager
    async def async_shared_permit(
        self,
        account_scope: str,
        channel: DispatchChannel,
        *,
        snapshot: DispatchSnapshot,
        fetch_current_state: Callable[[], Any],
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[SharedPermitLease]:
        """Acquire a short-lived async shared permit and re-verify the snapshot fence."""
        self._validate_shared_request(account_scope, channel, snapshot)
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            await slot.acquire_shared_async(timeout)
            lease: SharedPermitLease | None = None
            try:
                fetched = fetch_current_state()
                current = await fetched if inspect.isawaitable(fetched) else fetched
                _assert_no_db_locks_held()
                if not isinstance(current, CurrentAccountFenceState):
                    raise DispatchDeniedError('fence_state_unavailable', channel=channel)
                result = self._verifier.verify(snapshot, current, channel)
                if not result.allowed:
                    raise DispatchDeniedError(result.reason or 'fence_denied', channel=channel)
                lease = SharedPermitLease(slot, channel, snapshot, result)
                yield lease
            finally:
                if lease is not None:
                    lease._close()
                slot.release_shared()

    @contextmanager
    def exclusive_permit(
        self,
        account_scope: str,
        *,
        reason: str = 'privacy_revocation',
        timeout_seconds: float | None = None,
    ) -> Iterator[ExclusivePermitLease]:
        """Acquire a writer-preferring synchronous exclusive permit for privacy revocation / erasure."""
        _assert_not_in_running_event_loop('exclusive_permit')
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            generation = slot.acquire_exclusive_sync(timeout)
            lease = ExclusivePermitLease(slot, reason=reason, generation=generation)
            try:
                yield lease
            finally:
                lease._close()
                slot.release_exclusive()

    @asynccontextmanager
    async def async_exclusive_permit(
        self,
        account_scope: str,
        *,
        reason: str = 'privacy_revocation',
        timeout_seconds: float | None = None,
    ) -> AsyncIterator[ExclusivePermitLease]:
        """Acquire a writer-preferring async exclusive permit for privacy revocation / erasure."""
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            generation = await slot.acquire_exclusive_async(timeout)
            lease = ExclusivePermitLease(slot, reason=reason, generation=generation)
            try:
                yield lease
            finally:
                lease._close()
                slot.release_exclusive()

    @staticmethod
    def _validate_enqueue_preconditions(ref: ExtractEnqueueRef, snapshot: DispatchSnapshot) -> None:
        ch = DispatchChannel.MEMORY_EXTRACT_ENQUEUE_AND_WRITE
        if not isinstance(ref, ExtractEnqueueRef):
            raise RawPayloadRejectedError('extract_enqueue_ref_required', 'only ExtractEnqueueRef may be enqueued')
        if not isinstance(snapshot, DispatchSnapshot):
            raise DispatchDeniedError('invalid_snapshot', channel=ch)
        if ref.account_scope != snapshot.account_scope:
            raise DispatchDeniedError('account_scope_mismatch', channel=ch)
        if not epochs_match(ref.memory_epoch, snapshot.memory_epoch):
            raise DispatchDeniedError('memory_epoch_mismatch', channel=ch)
        if snapshot.fence_epoch is not None and ref.fence_epoch != snapshot.fence_epoch:
            raise DispatchDeniedError('fence_epoch_mismatch', channel=ch)
        if not ref.item_root_ids or not snapshot.provenance.item_root_ids:
            raise DispatchDeniedError('empty_extraction_provenance_forbidden', channel=ch)
        if not frozenset(ref.item_root_ids).issubset(snapshot.provenance.item_root_ids):
            raise DispatchDeniedError('enqueue_ref_provenance_mismatch', channel=ch)

    def enqueue_extraction(
        self,
        ref: ExtractEnqueueRef,
        *,
        snapshot: DispatchSnapshot,
        fetch_current_state: Callable[[], CurrentAccountFenceState],
        enqueue_fn: Callable[[ExtractEnqueueRef], Any],
        timeout_seconds: float | None = None,
    ) -> Any:
        """Gate synchronous ``memory.extract`` enqueue with handle-only ``ExtractEnqueueRef`` and fence re-check."""
        _assert_not_in_running_event_loop('enqueue_extraction')
        self._validate_enqueue_preconditions(ref, snapshot)
        ch = DispatchChannel.MEMORY_EXTRACT_ENQUEUE_AND_WRITE

        def _checked_fetch() -> CurrentAccountFenceState:
            current = fetch_current_state()
            if isinstance(current, CurrentAccountFenceState) and ref.source_handle in current.denied_root_ids:
                raise DispatchDeniedError('source_handle_denied', channel=ch)
            return current

        with self.shared_permit(
            ref.account_scope,
            ch,
            snapshot=snapshot,
            fetch_current_state=_checked_fetch,
            timeout_seconds=timeout_seconds,
        ) as lease:
            result = enqueue_fn(ref)
            lease.mark_dispatched()
            return result

    async def async_enqueue_extraction(
        self,
        ref: ExtractEnqueueRef,
        *,
        snapshot: DispatchSnapshot,
        fetch_current_state: Callable[[], Any],
        enqueue_fn: Callable[[ExtractEnqueueRef], Any],
        timeout_seconds: float | None = None,
    ) -> Any:
        """Gate async ``memory.extract`` enqueue with handle-only ``ExtractEnqueueRef`` and fence re-check."""
        self._validate_enqueue_preconditions(ref, snapshot)
        ch = DispatchChannel.MEMORY_EXTRACT_ENQUEUE_AND_WRITE

        async def _checked_fetch() -> Any:
            fetched = fetch_current_state()
            current = await fetched if inspect.isawaitable(fetched) else fetched
            if isinstance(current, CurrentAccountFenceState) and ref.source_handle in current.denied_root_ids:
                raise DispatchDeniedError('source_handle_denied', channel=ch)
            return current

        async with self.async_shared_permit(
            ref.account_scope,
            ch,
            snapshot=snapshot,
            fetch_current_state=_checked_fetch,
            timeout_seconds=timeout_seconds,
        ) as lease:
            enqueued = enqueue_fn(ref)
            result = await enqueued if inspect.isawaitable(enqueued) else enqueued
            lease.mark_dispatched()
            return result

    @staticmethod
    def _verify_receipt_state(
        account_scope: str,
        principal_id: str,
        channel: DispatchChannel,
        current: Any,
    ) -> CurrentAccountFenceState:
        if not isinstance(current, CurrentAccountFenceState):
            raise DispatchDeniedError('fence_state_unavailable', channel=channel)
        if current.account_scope != account_scope:
            raise DispatchDeniedError('account_scope_mismatch', channel=channel)
        if not current.account_active:
            raise DispatchDeniedError('account_inactive', channel=channel)
        if current.principal_id != principal_id:
            raise DispatchDeniedError('principal_mismatch', channel=channel)
        if not current.erasure_fence_complete:
            raise DispatchDeniedError('erasure_fence_incomplete', channel=channel)
        return current

    def dispatch_committed_receipt(
        self,
        account_scope: str,
        principal_id: str,
        channel: DispatchChannel,
        receipt: CommittedReceipt,
        *,
        fetch_current_state: Callable[[], CurrentAccountFenceState],
        redact_tokens: Iterable[str] = (),
        placeholder: str = '[已按隐私设置隐藏]',
        timeout_seconds: float | None = None,
    ) -> ProjectedCommittedReceipt:
        """Emit or replay a server-committed ``SAVED`` receipt under a fresh short shared permit (#28).

        Never refuses a committed ``SAVED`` receipt solely because a related memory was revoked after commit;
        projects display fields through the fresh fence while keeping ``SAVED`` immutable and recording all
        unredacted display field provenance roots in the boundary ledger.
        """
        _assert_not_in_running_event_loop('dispatch_committed_receipt')
        if channel not in (DispatchChannel.SSE_INITIAL, DispatchChannel.SSE_REPLAY, DispatchChannel.NOTIFICATION):
            raise ValueError('committed receipt dispatch requires sse_initial, sse_replay, or notification channel')
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            slot.acquire_shared_sync(timeout)
            try:
                raw_current = fetch_current_state()
                _assert_no_db_locks_held()
                current = self._verify_receipt_state(account_scope, principal_id, channel, raw_current)
                projected = project_committed_receipt_for_outbound(
                    receipt,
                    current,
                    redact_tokens=redact_tokens,
                    placeholder=placeholder,
                )
                item_roots, rank_roots = _unredacted_receipt_roots(receipt, projected)
                slot.record_dispatched(
                    DispatchedBoundaryEntry(
                        dispatch_id=f'receipt:{receipt.action_id}',
                        channel=channel,
                        memory_epoch=current.memory_epoch_state.epoch,
                        fence_epoch=current.fence_epoch,
                        item_root_ids=item_roots,
                        rank_root_ids=rank_roots,
                        dispatched_at_mono=time.monotonic(),
                        external_target=channel.value,
                    )
                )
                return projected
            finally:
                slot.release_shared()

    async def async_dispatch_committed_receipt(
        self,
        account_scope: str,
        principal_id: str,
        channel: DispatchChannel,
        receipt: CommittedReceipt,
        *,
        fetch_current_state: Callable[[], Any],
        redact_tokens: Iterable[str] = (),
        placeholder: str = '[已按隐私设置隐藏]',
        timeout_seconds: float | None = None,
    ) -> ProjectedCommittedReceipt:
        """Async equivalent of ``dispatch_committed_receipt`` for FastAPI SSE / notification handlers."""
        if channel not in (DispatchChannel.SSE_INITIAL, DispatchChannel.SSE_REPLAY, DispatchChannel.NOTIFICATION):
            raise ValueError('committed receipt dispatch requires sse_initial, sse_replay, or notification channel')
        timeout = self._resolve_timeout(timeout_seconds)
        _assert_no_db_locks_held()
        with self.checkout_slot(account_scope) as slot:
            await slot.acquire_shared_async(timeout)
            try:
                fetched = fetch_current_state()
                raw_current = await fetched if inspect.isawaitable(fetched) else fetched
                _assert_no_db_locks_held()
                current = self._verify_receipt_state(account_scope, principal_id, channel, raw_current)
                projected = project_committed_receipt_for_outbound(
                    receipt,
                    current,
                    redact_tokens=redact_tokens,
                    placeholder=placeholder,
                )
                item_roots, rank_roots = _unredacted_receipt_roots(receipt, projected)
                slot.record_dispatched(
                    DispatchedBoundaryEntry(
                        dispatch_id=f'receipt:{receipt.action_id}',
                        channel=channel,
                        memory_epoch=current.memory_epoch_state.epoch,
                        fence_epoch=current.fence_epoch,
                        item_root_ids=item_roots,
                        rank_root_ids=rank_roots,
                        dispatched_at_mono=time.monotonic(),
                        external_target=channel.value,
                    )
                )
                return projected
            finally:
                slot.release_shared()
