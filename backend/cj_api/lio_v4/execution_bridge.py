"""G2C Build 109 Phase 3-B — End-to-End v4 Execution Bridge (`/v2/turns` + `lio_harness` + `DualTrackPlanner`).

Implements Spec §2.2, §5, §6.1–§6.3, §7 Phase 3, and Adversarial Test #26 (plus #21/#24/#25/#27):
- **Single-version RUN lock (`v4_harness`)**:
  Every new `RUN` (`(scope, run_ref)`) locks its execution version once to `'v4_harness'`.
  Any attempt to downgrade or switch execution versions raises `ExecutionVersionLockError`.
- **Zero legacy planning fallback (Spec §6.2 / Case #26)**:
  Routes all `compare / draft / edit` and open planning requests strictly through `lio_harness.router.route_intent`
  with `v4_no_legacy_fallback=True, trip_harness=True`. On ANY failure (routing failure, tool timeout,
  cross-city geo violation #24, supplier 502 / stream break, budget exhaustion, privacy fence / dispatch block):
  1. Emits a structured fail-closed terminal `'stop'` event (`verified=False`, `verified_block_count=0`,
     `execution_version='v4_harness'`, `fallback_to_legacy=False`, `supplier_switched=False`).
  2. **NEVER** imports or calls `local_lio_planning` or `local_lio_national` (`legacy_planning_entry_count == 0`).
  3. **NEVER** silently switches suppliers or triggers duplicate billing (single-flight per `(scope, run_ref)` +
     authoritative `authorized_snapshot` check across instances/restarts).
  4. Replays ALWAYS re-project through the live privacy fence (`engine.authorized_snapshot`) and NEVER serve
     cached pre-revocation prose. Bounded LRU eviction caps process-local metadata growth.
  5. Preserves `'read'`, `'help'`, `'receipt'`, and `'erasure'` capabilities on the turn store.
- **Dual-Track + `TurnLatencyTracker` (`T_useful`) wiring**:
  Works identically over in-memory `V4TurnEngine` and PG17-backed `PgV4TurnStore`, keeping `/v2/turns`
  HTTP wire contracts 100% compatible with Web PR #3695 and iOS PR #3698.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import threading
import time
from typing import Any, Callable, Iterable, Literal, Sequence
from zoneinfo import ZoneInfo

from ..lio_harness.data import Gate, Stretch, TripFile, TurnRequest, TurnState
from ..lio_harness.gate import safety_gate
from ..lio_harness.intents import editable
from ..lio_harness.router import HarnessRoutingCounters, Route, route_intent
from ..lio_v4_geo import PlanMode, normalize_locale
from ..lio_v4_planner import (
    AmapLookupError,
    BudgetGateDeniedError,
    BudgetReceipt,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanResult,
    DualTrackPlanner,
    SupplierStreamBrokenError,
)
from ..lio_v4_telemetry import (
    SERVER_SEGMENT_NAMES,
    SegmentStat,
    TurnLatencyTracker,
    TurnTelemetryRecord,
)
from ..lio_v4_turns import (
    DispatchBlockedError,
    FocusMode,
    ServiceGateClosedError,
    StoredTurnEvent,
    TerminalStateViolationError,
    TurnCreateRequest,
    TurnCreateResponse,
    TurnSnapshotResponse,
)
from .ports_and_constants import (
    PRESERVED_FAILURE_CAPABILITIES,
    V4_EXECUTION_VERSION,
    PortAuthorizationError,
    UnknownBillingStateError,
    V4EngineUnavailableError,
    verify_port_authorized,
)

DEFAULT_MAX_CACHED_RUNS: int = 2048
_CHINA_TZ = ZoneInfo('Asia/Shanghai')


def _default_china_today() -> date:
    return datetime.now(_CHINA_TZ).date()


def _default_utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ExecutionVersionLockError(RuntimeError):
    """Raised when code attempts to switch a RUN's locked execution version (Spec §6.2)."""


class LegacyRouteForbiddenError(RuntimeError):
    """Raised when a router returns a retired `channel='legacy'` intent under v4 no-fallback mode."""


class V4ExecutionCounters:
    """Thread-safe runtime telemetry counters for v4 harness execution & zero-legacy-entry guard."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._v4_harness_entry_count = 0
        self._legacy_planning_entry_count = 0
        self._compare_entry_count = 0
        self._draft_entry_count = 0
        self._edit_entry_count = 0
        self._verified_delivery_count = 0
        self._fail_closed_count = 0
        self._fallback_blocked_count = 0
        self._duplicate_billing_prevented_count = 0

    @property
    def v4_harness_entry_count(self) -> int:
        with self._lock:
            return self._v4_harness_entry_count

    @property
    def legacy_planning_entry_count(self) -> int:
        with self._lock:
            return self._legacy_planning_entry_count

    @property
    def compare_entry_count(self) -> int:
        with self._lock:
            return self._compare_entry_count

    @property
    def draft_entry_count(self) -> int:
        with self._lock:
            return self._draft_entry_count

    @property
    def edit_entry_count(self) -> int:
        with self._lock:
            return self._edit_entry_count

    @property
    def verified_delivery_count(self) -> int:
        with self._lock:
            return self._verified_delivery_count

    @property
    def fail_closed_count(self) -> int:
        with self._lock:
            return self._fail_closed_count

    @property
    def fallback_blocked_count(self) -> int:
        with self._lock:
            return self._fallback_blocked_count

    @property
    def duplicate_billing_prevented_count(self) -> int:
        with self._lock:
            return self._duplicate_billing_prevented_count

    def record_v4_entry(self, intent_key: str) -> None:
        with self._lock:
            self._v4_harness_entry_count += 1
            if intent_key == 'trip_compare_decide':
                self._compare_entry_count += 1
            elif intent_key == 'trip_draft_plan':
                self._draft_entry_count += 1
            elif intent_key == 'trip_edit':
                self._edit_entry_count += 1

    def record_verified_delivery(self) -> None:
        with self._lock:
            self._verified_delivery_count += 1

    def record_fail_closed(self, *, fallback_blocked: bool = True) -> None:
        with self._lock:
            self._fail_closed_count += 1
            if fallback_blocked:
                self._fallback_blocked_count += 1

    def record_fallback_blocked(self) -> None:
        with self._lock:
            self._fallback_blocked_count += 1

    def record_duplicate_billing_prevented(self) -> None:
        with self._lock:
            self._duplicate_billing_prevented_count += 1

    def assert_zero_legacy_entries(self) -> None:
        with self._lock:
            if self._legacy_planning_entry_count != 0:
                raise AssertionError(
                    f'v4 execution violated Spec §6.2: legacy_planning_entry_count={self._legacy_planning_entry_count}'
                )

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                'v4_harness_entry_count': self._v4_harness_entry_count,
                'legacy_planning_entry_count': self._legacy_planning_entry_count,
                'compare_entry_count': self._compare_entry_count,
                'draft_entry_count': self._draft_entry_count,
                'edit_entry_count': self._edit_entry_count,
                'verified_delivery_count': self._verified_delivery_count,
                'fail_closed_count': self._fail_closed_count,
                'fallback_blocked_count': self._fallback_blocked_count,
                'duplicate_billing_prevented_count': self._duplicate_billing_prevented_count,
            }


@dataclass(frozen=True)
class _CompletedRunMeta:
    """Strictly non-PII, non-content run metadata stored in bounded LRU cache (never caches rendered text!)."""
    turn_id: str
    run_ref: str
    routed_intent: str
    routed_channel: str
    track: str
    region: str
    error_code: str | None
    error_detail: str | None
    budget_receipts: tuple[BudgetReceipt, ...]


@dataclass(frozen=True)
class V4TurnExecutionOutcome:
    """Immutable audit & runtime result of one v4 turn execution through `V4ExecutionBridge`."""
    turn_id: str
    run_ref: str
    execution_version: Literal['v4_harness']
    routed_intent: str
    routed_channel: str
    verified: bool
    verified_block_count: int
    fail_closed: bool
    fallback_to_legacy: bool
    supplier_switched: bool
    duplicate_billing_prevented: bool
    error_code: str | None
    error_detail: str | None
    preserved_capabilities: tuple[str, ...]
    plan_result: DualTrackPlanResult | None
    emitted_events: tuple[StoredTurnEvent, ...]
    budget_receipts: tuple[BudgetReceipt, ...]
    telemetry: TurnTelemetryRecord
    legacy_planning_entry_count: int
    v4_harness_entry_count: int


_SAFE_ERROR_DETAILS: dict[str, str] = {
    'BUDGET_GATE_DENIED': 'Outbound provider budget gate denied request.',
    'SUPPLIER_STREAM_BROKEN': 'Upstream provider stream disconnected before verification.',
    'SUPPLIER_AMAP_FAILED': 'Upstream Amap POI provider lookup failed.',
    'TIER2_AMAP_LOOKUP_FAILED': 'Upstream Amap POI provider lookup failed.',
    'SELECTOR_PORT_FAILED': 'Upstream model selector failed before verification.',
    'COMPACT_VECTOR_INVALID': 'Compact selection vector invalid or exceeded token budget.',
    'TOOL_TIMEOUT': 'Upstream provider or tool timed out.',
    'DISPATCH_BLOCKED': 'Dispatch blocked by active privacy fence or memory epoch.',
    'SERVICE_FAIL_CLOSED': 'Service fail-closed pending fence or pin reconciliation.',
    'LEGACY_ROUTE_FORBIDDEN': 'Legacy planning fallback is retired under v4.',
    'EXECUTION_VERSION_LOCKED': 'Execution version is permanently locked to v4_harness.',
    'ENGINE_UNAVAILABLE': 'v4 turn engine is not configured; execution failed closed.',
    'PORT_UNAUTHORIZED': 'Unapproved, forbidden-vendor, or drill-only port rejected fail-closed.',
    'UNKNOWN_BILLING_RECONCILE_REQUIRED': 'Billing/metering state is UNKNOWN; reconcile original receipt without retrying.',
    'INCOMPLETE_TURN_RECONCILE_REQUIRED': 'Prior execution wrote status without terminal event; reconcile original turn before retrying.',
    'VERIFICATION_FAILED': 'Whole-plan verification failed closed.',
    'V4_EXECUTION_FAILED': 'Turn execution failed closed.',
}


def _safe_error_detail(error_code: str) -> str:
    """Return a closed non-PII diagnostic summary for persisted stop events & outcomes."""
    return _SAFE_ERROR_DETAILS.get(error_code, 'Turn execution failed closed.')


def _classify_exception_code(exc: BaseException) -> str:
    if isinstance(exc, V4EngineUnavailableError):
        return 'ENGINE_UNAVAILABLE'
    if isinstance(exc, PortAuthorizationError):
        return 'PORT_UNAUTHORIZED'
    if isinstance(exc, UnknownBillingStateError):
        return 'UNKNOWN_BILLING_RECONCILE_REQUIRED'
    if isinstance(exc, BudgetGateDeniedError):
        return 'BUDGET_GATE_DENIED'
    if isinstance(exc, SupplierStreamBrokenError):
        return 'SUPPLIER_STREAM_BROKEN'
    if isinstance(exc, AmapLookupError):
        return 'SUPPLIER_AMAP_FAILED'
    if isinstance(exc, TimeoutError):
        return 'TOOL_TIMEOUT'
    if isinstance(exc, DispatchBlockedError):
        return 'DISPATCH_BLOCKED'
    if isinstance(exc, ServiceGateClosedError):
        return 'SERVICE_FAIL_CLOSED'
    if isinstance(exc, LegacyRouteForbiddenError):
        return 'LEGACY_ROUTE_FORBIDDEN'
    if isinstance(exc, ExecutionVersionLockError):
        return 'EXECUTION_VERSION_LOCKED'
    return 'V4_EXECUTION_FAILED'


def _default_prompt_for_mode(mode: FocusMode | None, plan_mode: PlanMode | None) -> str:
    if mode == 'compare' or plan_mode == 'compare':
        return '对比这两个城市的行程怎么选'
    if mode == 'edit':
        return '把第2天行程换成新安排'
    if mode == 'help':
        return '紧急求助'
    return '帮我规划三天行程'


def _plan_mode_for_focus_mode(mode: FocusMode, leg_count: int) -> PlanMode:
    if mode == 'compare':
        return 'compare'
    if leg_count > 1:
        return 'multi_leg'
    return 'single_city'


class V4ExecutionBridge:
    """End-to-end Build 109 Phase 3-B orchestrator uniting `lio_harness`, `DualTrackPlanner`,
    `TurnLatencyTracker` (`T_useful`), and `V4TurnEngine` / `PgV4TurnStore`.
    """

    def __init__(
        self,
        *,
        planner: DualTrackPlanner | None = None,
        counters: V4ExecutionCounters | None = None,
        routing_counters: HarnessRoutingCounters | None = None,
        mono_ns_clock: Callable[[], int] = time.monotonic_ns,
        today_provider: Callable[[], date] = _default_china_today,
        now_utc_provider: Callable[[], datetime] = _default_utc_now,
        region: str = 'hk',
        max_cached_runs: int = DEFAULT_MAX_CACHED_RUNS,
    ) -> None:
        if type(max_cached_runs) is not int or max_cached_runs < 1:
            raise ValueError('max_cached_runs must be an integer >= 1')
        self._planner = planner if planner is not None else DualTrackPlanner(mono_ns_clock=mono_ns_clock)
        self._counters = counters if counters is not None else V4ExecutionCounters()
        self._routing_counters = routing_counters if routing_counters is not None else HarnessRoutingCounters()
        self._mono_ns_clock = mono_ns_clock
        self._today_provider = today_provider
        self._now_utc_provider = now_utc_provider
        self._region = region
        self._max_cached_runs = max_cached_runs
        self._lock = threading.Lock()
        self._run_versions: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._completed_meta: OrderedDict[tuple[str, str], _CompletedRunMeta] = OrderedDict()
        self._inflight: dict[tuple[str, str], threading.Event] = {}

    @property
    def planner(self) -> DualTrackPlanner:
        return self._planner

    @property
    def counters(self) -> V4ExecutionCounters:
        return self._counters

    @property
    def routing_counters(self) -> HarnessRoutingCounters:
        return self._routing_counters

    @property
    def v4_harness_entry_count(self) -> int:
        return self._counters.v4_harness_entry_count

    @property
    def legacy_planning_entry_count(self) -> int:
        # Strict sum across bridge + harness router (guaranteed 0 under v4 execution).
        return self._counters.legacy_planning_entry_count + self._routing_counters.legacy_planning_entry_count

    @property
    def cached_run_count(self) -> int:
        with self._lock:
            return len(self._completed_meta)

    def _put_run_version_locked(self, key: tuple[str, str], version: str) -> None:
        self._run_versions[key] = version
        self._run_versions.move_to_end(key)
        while len(self._run_versions) > self._max_cached_runs:
            self._run_versions.popitem(last=False)

    def _put_completed_meta(self, key: tuple[str, str], meta: _CompletedRunMeta) -> None:
        with self._lock:
            self._completed_meta[key] = meta
            self._completed_meta.move_to_end(key)
            while len(self._completed_meta) > self._max_cached_runs:
                self._completed_meta.popitem(last=False)

    def _get_completed_meta(self, key: tuple[str, str]) -> _CompletedRunMeta | None:
        with self._lock:
            meta = self._completed_meta.get(key)
            if meta is not None:
                self._completed_meta.move_to_end(key)
            return meta

    def wait_if_inflight(self, scope: str, run_ref: str, *, timeout: float | None = 30.0) -> bool:
        """If another thread is currently executing `(scope, run_ref)`, block until it completes."""
        with self._lock:
            ev = self._inflight.get((scope, run_ref))
        if ev is None:
            return False
        ev.wait(timeout=timeout)
        return True

    def lock_run_execution_version(
        self,
        scope: str,
        run_ref: str,
        version: str = V4_EXECUTION_VERSION,
    ) -> str:
        """Lock a RUN's execution version once; forbid any switch or legacy downgrade (Spec §6.2)."""
        if version != V4_EXECUTION_VERSION:
            self._counters.record_fallback_blocked()
            raise ExecutionVersionLockError(
                f'cannot bind RUN ({scope}, {run_ref}) to non-v4 execution version {version!r}'
            )
        key = (scope, run_ref)
        with self._lock:
            existing = self._run_versions.get(key)
            if existing is not None and existing != version:
                self._counters.record_fallback_blocked()
                raise ExecutionVersionLockError(
                    f'RUN ({scope}, {run_ref}) is permanently locked to {existing!r}; cannot switch to {version!r}'
                )
            self._put_run_version_locked(key, version)
            return version

    def get_run_execution_version(self, scope: str, run_ref: str) -> str | None:
        with self._lock:
            return self._run_versions.get((scope, run_ref))

    def route_v4_turn(
        self,
        *,
        scope: str,
        run_ref: str,
        message_id: str,
        prompt_text: str,
        mode: FocusMode | None = None,
        locale: str = 'zh',
        today: date | None = None,
        has_saved_trip: bool = False,
        saved_trip: TripFile | None = None,
        saved_stretch: Stretch | None = None,
        trip_version: str | None = None,
        legacy_planning_open: bool = False,
        custom_router: Callable[..., Route] | None = None,
    ) -> Route:
        """Route a v4 turn through `lio_harness.router.route_intent` with zero legacy fallback."""
        self.lock_run_execution_version(scope, run_ref, V4_EXECUTION_VERSION)
        eff_today = today if today is not None else self._today_provider()
        eff_locale = normalize_locale(locale)

        # P2-3 & R14: `preview` and `compare` are non-mutating previews and MUST NEVER enable `trip_edit`.
        # `edit` enables `trip_edit` ONLY when a genuine saved Trip exists (never fabricating stub `'existing_trip'` v7
        # and never treating `journey_id != None` with no Trip as a saved Trip!).
        has_real_trip = (saved_trip is not None) or bool(has_saved_trip)
        allow_trip_edit = bool(has_real_trip and mode not in ('preview', 'compare', 'help', 'inspect', 'clarify'))

        entry: str | None = None
        if mode == 'compare':
            entry = 'trip_compare_decide'
        elif mode == 'edit':
            entry = 'trip_edit' if allow_trip_edit else 'trip_draft_plan'
        elif mode in ('preview', 'append', 'replace') and not prompt_text.strip():
            entry = 'trip_draft_plan'

        req = TurnRequest(
            run_id=run_ref,
            account=scope,
            message_id=message_id,
            text=prompt_text,
            locale=eff_locale,
            today=eff_today,
            entry=entry,
        )
        effective_trip: TripFile | None = None
        effective_stretch: Stretch | None = None
        if allow_trip_edit:
            if saved_trip is not None:
                effective_trip = saved_trip
            else:
                ver = str(trip_version) if trip_version is not None else '1'
                effective_trip = TripFile((), (), ver)
            effective_stretch = (
                saved_stretch
                if saved_stretch is not None
                else Stretch(message_id, self._now_utc_provider(), 0)
            )
        state = TurnState(
            trip=effective_trip,
            stretch=effective_stretch,
            legacy_planning_open=bool(legacy_planning_open),
        )
        gate: Gate = safety_gate(req, state)
        trip_edit_cb = editable if allow_trip_edit else None

        router_fn = route_intent if custom_router is None else custom_router
        routed = router_fn(
            req,
            state,
            gate,
            trip_edit=trip_edit_cb,
            trip_harness=True,
            v4_no_legacy_fallback=True,
            counters=self._routing_counters,
        )
        if routed.intent.channel == 'legacy':
            self._counters.record_fallback_blocked()
            raise LegacyRouteForbiddenError(
                f'router attempted forbidden legacy channel for intent {routed.intent.key!r}'
            )
        return routed

    def build_plan_request_from_turn(
        self,
        scope: str,
        turn_req: TurnCreateRequest,
        created: TurnCreateResponse,
        *,
        days_per_leg: int = 2,
        **overrides: Any,
    ) -> DualTrackPlanRequest:
        """Build a `DualTrackPlanRequest` directly from a `/v2/turns` `TurnCreateRequest`."""
        legs_list: list[DualTrackLegRequest] = []
        day_cursor = 1
        span = max(1, int(days_per_leg))
        for leg in turn_req.legs:
            leg_days = tuple(range(day_cursor, day_cursor + span))
            day_cursor += span
            legs_list.append(DualTrackLegRequest(leg_no=leg.leg_no, city_key=leg.city_key, days=leg_days))
        pace_ref = turn_req.focus_refs.pace if turn_req.focus_refs.pace in ('relaxed', 'balanced', 'packed') else 'balanced'
        plan_mode = _plan_mode_for_focus_mode(turn_req.mode, len(legs_list))
        base_kwargs: dict[str, Any] = {
            'plan_id': f'plan-{created.turn_id}',
            'mode': plan_mode,
            'legs': tuple(legs_list),
            'scope': scope,
            'run_id': created.run_ref,
            'pace': pace_ref,
            'locale': normalize_locale(turn_req.locale),
            'region': self._region,
        }
        base_kwargs.update(overrides)
        return DualTrackPlanRequest(**base_kwargs)

    def _outcome_from_authorized_snapshot(
        self,
        binding: Any,
        snap: TurnSnapshotResponse,
        *,
        meta: _CompletedRunMeta | None,
        duplicate_billing_prevented: bool,
    ) -> V4TurnExecutionOutcome | None:
        """Reconstruct a strictly live-fenced outcome from `engine.authorized_snapshot` (zero cached PII!).

        Returns `None` iff the turn has not yet started or persisted any event (`status == 'accepted'`
        and `last_seq == 0`).
        """
        if snap.status == 'accepted' and snap.last_seq == 0 and not snap.events:
            return None

        live_verified_blocks = [
            ev for ev in snap.events
            if ev.event_type == 'verified_block' and not ev.tombstone and ev.payload is not None
        ]
        tombstoned_count = sum(1 for ev in snap.events if ev.tombstone)
        status_count = sum(1 for ev in snap.events if ev.event_type == 'status')
        stop_ev = next((ev for ev in reversed(snap.events) if ev.event_type == 'stop'), None)
        stop_payload = stop_ev.payload if (stop_ev is not None and isinstance(stop_ev.payload, dict)) else {}

        routed_intent = (
            meta.routed_intent
            if meta is not None
            else str(stop_payload.get('routed_intent') or 'trip_draft_plan')
        )
        routed_channel = meta.routed_channel if meta is not None else 'model'
        track = meta.track if meta is not None else 'tier1_curated'
        region = meta.region if meta is not None else self._region
        budget_receipts = meta.budget_receipts if meta is not None else ()

        verified = bool(
            snap.status == 'completed'
            and len(live_verified_blocks) > 0
            and tombstoned_count == 0
        )
        if verified:
            error_code = None
            error_detail = None
            t_useful_ms = snap.timing.t_useful_ms
            t_text_ms = snap.timing.t_text_ms
        else:
            t_useful_ms = None
            t_text_ms = None
            if tombstoned_count > 0:
                error_code = 'FENCED_ON_REPLAY'
                error_detail = 'Stored verified blocks were tombstoned by active privacy fence.'
            elif snap.status == 'running' and stop_ev is None:
                # R14: Crash after writing `status` without a terminal event MUST reconcile fail-closed,
                # NEVER masquerading as completed and NEVER authorizing a second paid run!
                error_code = 'INCOMPLETE_TURN_RECONCILE_REQUIRED'
                error_detail = _safe_error_detail('INCOMPLETE_TURN_RECONCILE_REQUIRED')
            elif meta is not None and meta.error_code:
                error_code = meta.error_code
                error_detail = meta.error_detail
            else:
                v_codes = stop_payload.get('violation_codes')
                first_v = v_codes[0] if isinstance(v_codes, list) and v_codes else None
                error_code = str(stop_payload.get('error_code') or first_v or 'VERIFICATION_FAILED')
                error_detail = str(stop_payload.get('error_detail') or stop_payload.get('detail') or 'Turn stopped fail-closed.')

        telemetry = TurnTelemetryRecord(
            turn_id=binding.turn_id,
            region=region,
            intent='tier1_plan' if track == 'tier1_curated' else 'tier2_long_tail',
            track=track,
            accept_mono_ns=int(max(0.0, snap.timing.accepted_mono_ms) * 1_000_000),
            t_useful_ms=t_useful_ms,
            t_text_ms=t_text_ms,
            t_model_ms=snap.timing.t_model_ms,
            t_complete_ms=snap.timing.t_complete_ms,
            t_save_ms=snap.timing.t_save_ms,
            client_render_ms=snap.timing.client_render_ms,
            has_useful_output=(t_useful_ms is not None),
            verified_block_count=len(live_verified_blocks),
            status_events_count=status_count,
            skeleton_events_count=0,
            clarify_events_count=0,
            help_events_count=0,
            tombstone_events_count=tombstoned_count,
            rejected_useful_attempts=tombstoned_count,
            hidden_thought_leaks=(),
            segments={name: SegmentStat(name=name) for name in SERVER_SEGMENT_NAMES},
            outcome='verified' if verified else 'fail_closed',
            queue_ms=snap.timing.queue_wait_ms,
        )

        # plan_result is intentionally None on replay so pre-revocation rendered prose can NEVER leak!
        return V4TurnExecutionOutcome(
            turn_id=binding.turn_id,
            run_ref=binding.run_ref,
            execution_version=V4_EXECUTION_VERSION,
            routed_intent=routed_intent,
            routed_channel=routed_channel,
            verified=verified,
            verified_block_count=len(live_verified_blocks),
            fail_closed=(not verified),
            fallback_to_legacy=False,
            supplier_switched=False,
            duplicate_billing_prevented=duplicate_billing_prevented,
            error_code=error_code,
            error_detail=error_detail,
            preserved_capabilities=PRESERVED_FAILURE_CAPABILITIES,
            plan_result=None,
            emitted_events=(),
            budget_receipts=budget_receipts,
            telemetry=telemetry,
            legacy_planning_entry_count=self.legacy_planning_entry_count,
            v4_harness_entry_count=self.v4_harness_entry_count,
        )

    def _emit_fail_closed_stop(
        self,
        engine: Any,
        scope: str,
        turn_id: str,
        *,
        error_code: str,
        error_detail: str,
        violation_codes: Sequence[str] = (),
        routed_intent: str,
    ) -> StoredTurnEvent | None:
        payload = {
            'outcome': 'fail_closed',
            'execution_version': V4_EXECUTION_VERSION,
            'routed_intent': routed_intent,
            'verified': False,
            'verified_block_count': 0,
            'fallback_to_legacy': False,
            'supplier_switched': False,
            'error_code': error_code,
            'error_detail': error_detail,
            'violation_codes': list(violation_codes) if violation_codes else [error_code],
            'preserved_capabilities': list(PRESERVED_FAILURE_CAPABILITIES),
        }
        try:
            return engine.append_event(
                scope,
                turn_id,
                'stop',
                payload,
                require_epoch_match=False,
            )
        except TerminalStateViolationError:
            return None
        except Exception:
            return None

    def _require_engine(self, engine: Any) -> None:
        if engine is None or not all(
            callable(getattr(engine, attr, None))
            for attr in ('get_binding', 'authorized_snapshot', 'append_event')
        ):
            self._counters.record_fail_closed(fallback_blocked=True)
            raise V4EngineUnavailableError('v4 turn engine is missing or does not satisfy engine protocol')

    def _verify_ports_and_billing_state(
        self,
        scope: str,
        run_ref: str,
        plan_request: DualTrackPlanRequest,
    ) -> None:
        """Fail-closed R14 preflight: reject unauthorized/forbidden/drill ports and UNKNOWN billing states."""
        verify_port_authorized(self._planner, port_kind='planner', required=True)
        eff_selector = getattr(plan_request, 'selector_port', None) or getattr(self._planner, '_selector_port', None)
        eff_amap = getattr(plan_request, 'amap_port', None) or getattr(self._planner, '_amap_port', None)
        eff_budget = getattr(plan_request, 'budget_gate', None) or getattr(self._planner, '_budget_gate', None)
        verify_port_authorized(eff_selector, port_kind='selector_port', required=False)
        verify_port_authorized(eff_amap, port_kind='amap_port', required=False)
        verify_port_authorized(eff_budget, port_kind='budget_gate', required=False)

        if eff_budget is not None:
            for probe_name in ('reconcile_status', 'check_run_billing_state', 'billing_state'):
                probe = getattr(eff_budget, probe_name, None)
                if callable(probe):
                    state = probe(scope, run_ref)
                    if str(state or '').upper() == 'UNKNOWN':
                        raise UnknownBillingStateError(
                            f'billing state for run {run_ref!r} is UNKNOWN; reconcile before retrying'
                        )
                    break

    def execute_plan_for_turn(
        self,
        engine: Any,
        scope: str,
        turn_id: str,
        plan_request: DualTrackPlanRequest,
        *,
        prompt_text: str = '',
        mode: FocusMode | None = None,
        has_saved_trip: bool = False,
        saved_trip: TripFile | None = None,
        saved_stretch: Stretch | None = None,
        trip_version: str | None = None,
        legacy_planning_open: bool = False,
        emit_progress_status: bool = True,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        custom_router: Callable[..., Route] | None = None,
        accept_mono_ns: int | None = None,
    ) -> V4TurnExecutionOutcome:
        """Execute a dual-track plan for `turn_id` on `V4TurnEngine` or `PgV4TurnStore`.

        Guarantees:
        - Fails closed immediately if `engine` is missing (`V4EngineUnavailableError`).
        - Locks `(scope, binding.run_ref)` once to `'v4_harness'`.
        - Single-flight per `(scope, binding.run_ref)` + authoritative `authorized_snapshot` check:
          concurrent threads AND cross-instance / post-restart replays (including crashes after writing
          `status`!) NEVER double-run `DualTrackPlanner` or double-charge Tier 2 Amap budgets, and ALWAYS
          re-project through the live privacy fence.
        - Routes strictly via `lio_harness` (`v4_no_legacy_fallback=True`); `legacy_planning_entry_count == 0`.
        - Enforces R14 port authorization & UNKNOWN billing reconciliation before any provider call.
        - Records unified monotonic `T_useful` telemetry via `TurnLatencyTracker`.
        - Fails closed with structured error on any routing/tool/verification/supplier/budget/port/billing fault.
        """
        self._require_engine(engine)
        binding = engine.get_binding(scope, turn_id)
        run_key = (scope, binding.run_ref)
        self.lock_run_execution_version(scope, binding.run_ref, V4_EXECUTION_VERSION)

        # Single-flight coordination across concurrent callers sharing `(scope, run_ref)`!
        while True:
            with self._lock:
                inflight_ev = self._inflight.get(run_key)
                if inflight_ev is None:
                    my_event = threading.Event()
                    self._inflight[run_key] = my_event
                    break
            # Follower waits outside self._lock until leader completes, then projects live-fenced snapshot!
            inflight_ev.wait()
            snap = engine.authorized_snapshot(scope, turn_id)
            projected = self._outcome_from_authorized_snapshot(
                binding,
                snap,
                meta=self._get_completed_meta(run_key),
                duplicate_billing_prevented=True,
            )
            if projected is not None:
                self._counters.record_duplicate_billing_prevented()
                return projected

        try:
            # Cross-instance / restart / crash-after-status idempotency check BEFORE planning!
            existing_snap = engine.authorized_snapshot(scope, turn_id)
            projected_existing = self._outcome_from_authorized_snapshot(
                binding,
                existing_snap,
                meta=self._get_completed_meta(run_key),
                duplicate_billing_prevented=True,
            )
            if projected_existing is not None:
                self._counters.record_duplicate_billing_prevented()
                return projected_existing

            track = self._planner.select_track(plan_request)
            eff_region = plan_request.region or self._region
            tracker = TurnLatencyTracker(
                turn_id=turn_id,
                region=eff_region,
                intent='tier1_plan' if track == 'tier1_curated' else 'tier2_long_tail',
                track=track,
                mono_ns_clock=self._mono_ns_clock,
                accept_mono_ns=accept_mono_ns,
            )
            tracker.mark_picked_up()

            eff_prompt = prompt_text if prompt_text.strip() else _default_prompt_for_mode(mode, plan_request.mode)
            # P2-3 & R14: Never enable `trip_edit` on `preview`/`compare`, and NEVER assume a Journey without
            # a Trip (`binding.journey_id is not None` with `has_saved_trip=False`) has an editable saved Trip!
            if mode in ('preview', 'compare', 'help', 'inspect', 'clarify'):
                eff_has_saved = False
            else:
                eff_has_saved = bool(has_saved_trip or saved_trip is not None)

            # 1. Route strictly inside lio_harness with zero legacy fallback (Spec §6.2 / Case #26)
            try:
                with tracker.segment('accept'):
                    routed = self.route_v4_turn(
                        scope=scope,
                        run_ref=binding.run_ref,
                        message_id=binding.request_id,
                        prompt_text=eff_prompt,
                        mode=mode,
                        locale=plan_request.locale or binding.locale,
                        has_saved_trip=eff_has_saved,
                        saved_trip=saved_trip if eff_has_saved else None,
                        saved_stretch=saved_stretch if eff_has_saved else None,
                        trip_version=trip_version,
                        legacy_planning_open=legacy_planning_open,
                        custom_router=custom_router,
                    )
            except Exception as exc:
                err_code = _classify_exception_code(exc)
                safe_detail = _safe_error_detail(err_code)
                self._counters.record_v4_entry('trip_draft_plan')
                self._counters.record_fail_closed(fallback_blocked=True)
                stop_ev = self._emit_fail_closed_stop(
                    engine,
                    scope,
                    turn_id,
                    error_code=err_code,
                    error_detail=safe_detail,
                    routed_intent='routing_failed',
                )
                tracker.record_event('stop', verified=False)
                record = tracker.finalize(outcome='fail_closed')
                try:
                    engine.record_timing_segments(
                        scope,
                        turn_id,
                        t_model_ms=record.t_model_ms,
                        segments=record.to_v4_turn_segments(),
                    )
                except Exception:
                    pass
                self._put_completed_meta(
                    run_key,
                    _CompletedRunMeta(
                        turn_id=turn_id,
                        run_ref=binding.run_ref,
                        routed_intent='routing_failed',
                        routed_channel='model',
                        track=track,
                        region=eff_region,
                        error_code=err_code,
                        error_detail=safe_detail,
                        budget_receipts=(),
                    ),
                )
                self._counters.assert_zero_legacy_entries()
                return V4TurnExecutionOutcome(
                    turn_id=turn_id,
                    run_ref=binding.run_ref,
                    execution_version=V4_EXECUTION_VERSION,
                    routed_intent='routing_failed',
                    routed_channel='model',
                    verified=False,
                    verified_block_count=0,
                    fail_closed=True,
                    fallback_to_legacy=False,
                    supplier_switched=False,
                    duplicate_billing_prevented=False,
                    error_code=err_code,
                    error_detail=safe_detail,
                    preserved_capabilities=PRESERVED_FAILURE_CAPABILITIES,
                    plan_result=None,
                    emitted_events=(stop_ev,) if stop_ev is not None else (),
                    budget_receipts=(),
                    telemetry=record,
                    legacy_planning_entry_count=self.legacy_planning_entry_count,
                    v4_harness_entry_count=self.v4_harness_entry_count,
                )

            routed_intent = routed.intent.key
            routed_channel = routed.intent.channel
            self._counters.record_v4_entry(routed_intent)

            # 2. R14 preflight: verify port authorization & billing state BEFORE calling planner/supplier!
            bound_plan_req = replace(plan_request, scope=scope, run_id=binding.run_ref)
            try:
                self._verify_ports_and_billing_state(scope, binding.run_ref, bound_plan_req)
                plan_result, emitted_events = self._planner.execute_and_emit_to_turn(
                    engine=engine,
                    scope=scope,
                    turn_id=turn_id,
                    request=bound_plan_req,
                    emit_progress_status=emit_progress_status,
                    item_root_ids=item_root_ids,
                    rank_root_ids=rank_root_ids,
                    provenance_complete=provenance_complete,
                    require_epoch_match=require_epoch_match,
                    expected_epoch=expected_epoch,
                    telemetry=tracker,
                )
            except Exception as exc:
                err_code = _classify_exception_code(exc)
                safe_detail = _safe_error_detail(err_code)
                is_unknown_billing = isinstance(exc, UnknownBillingStateError)
                self._counters.record_fail_closed(fallback_blocked=True)
                if is_unknown_billing:
                    self._counters.record_duplicate_billing_prevented()
                stop_ev = self._emit_fail_closed_stop(
                    engine,
                    scope,
                    turn_id,
                    error_code=err_code,
                    error_detail=safe_detail,
                    routed_intent=routed_intent,
                )
                tracker.record_event('stop', verified=False)
                record = tracker.finalize(outcome='fail_closed')
                try:
                    engine.record_timing_segments(
                        scope,
                        turn_id,
                        t_model_ms=record.t_model_ms,
                        segments=record.to_v4_turn_segments(),
                    )
                except Exception:
                    pass
                self._put_completed_meta(
                    run_key,
                    _CompletedRunMeta(
                        turn_id=turn_id,
                        run_ref=binding.run_ref,
                        routed_intent=routed_intent,
                        routed_channel=routed_channel,
                        track=track,
                        region=eff_region,
                        error_code=err_code,
                        error_detail=safe_detail,
                        budget_receipts=(),
                    ),
                )
                self._counters.assert_zero_legacy_entries()
                return V4TurnExecutionOutcome(
                    turn_id=turn_id,
                    run_ref=binding.run_ref,
                    execution_version=V4_EXECUTION_VERSION,
                    routed_intent=routed_intent,
                    routed_channel=routed_channel,
                    verified=False,
                    verified_block_count=0,
                    fail_closed=True,
                    fallback_to_legacy=False,
                    supplier_switched=False,
                    duplicate_billing_prevented=is_unknown_billing,
                    error_code=err_code,
                    error_detail=safe_detail,
                    preserved_capabilities=PRESERVED_FAILURE_CAPABILITIES,
                    plan_result=None,
                    emitted_events=(stop_ev,) if stop_ev is not None else (),
                    budget_receipts=(),
                    telemetry=record,
                    legacy_planning_entry_count=self.legacy_planning_entry_count,
                    v4_harness_entry_count=self.v4_harness_entry_count,
                )

            if plan_result.verified and plan_result.verified_block_count > 0:
                self._counters.record_verified_delivery()
                self._put_completed_meta(
                    run_key,
                    _CompletedRunMeta(
                        turn_id=turn_id,
                        run_ref=binding.run_ref,
                        routed_intent=routed_intent,
                        routed_channel=routed_channel,
                        track=plan_result.track,
                        region=eff_region,
                        error_code=None,
                        error_detail=None,
                        budget_receipts=plan_result.budget_receipts,
                    ),
                )
                self._counters.assert_zero_legacy_entries()
                return V4TurnExecutionOutcome(
                    turn_id=turn_id,
                    run_ref=binding.run_ref,
                    execution_version=V4_EXECUTION_VERSION,
                    routed_intent=routed_intent,
                    routed_channel=routed_channel,
                    verified=True,
                    verified_block_count=plan_result.verified_block_count,
                    fail_closed=False,
                    fallback_to_legacy=False,
                    supplier_switched=False,
                    duplicate_billing_prevented=False,
                    error_code=None,
                    error_detail=None,
                    preserved_capabilities=PRESERVED_FAILURE_CAPABILITIES,
                    plan_result=plan_result,
                    emitted_events=tuple(emitted_events),
                    budget_receipts=plan_result.budget_receipts,
                    telemetry=plan_result.telemetry,
                    legacy_planning_entry_count=self.legacy_planning_entry_count,
                    v4_harness_entry_count=self.v4_harness_entry_count,
                )

            self._counters.record_fail_closed(fallback_blocked=True)
            first_code = plan_result.violations[0].code if plan_result.violations else 'VERIFICATION_FAILED'
            first_detail = (
                _safe_error_detail(first_code)
                if first_code in _SAFE_ERROR_DETAILS
                else (plan_result.violations[0].detail if plan_result.violations else 'Whole-plan verification failed.')
            )
            self._put_completed_meta(
                run_key,
                _CompletedRunMeta(
                    turn_id=turn_id,
                    run_ref=binding.run_ref,
                    routed_intent=routed_intent,
                    routed_channel=routed_channel,
                    track=plan_result.track,
                    region=eff_region,
                    error_code=first_code,
                    error_detail=first_detail,
                    budget_receipts=plan_result.budget_receipts,
                ),
            )
            self._counters.assert_zero_legacy_entries()
            return V4TurnExecutionOutcome(
                turn_id=turn_id,
                run_ref=binding.run_ref,
                execution_version=V4_EXECUTION_VERSION,
                routed_intent=routed_intent,
                routed_channel=routed_channel,
                verified=False,
                verified_block_count=0,
                fail_closed=True,
                fallback_to_legacy=False,
                supplier_switched=False,
                duplicate_billing_prevented=False,
                error_code=first_code,
                error_detail=first_detail,
                preserved_capabilities=PRESERVED_FAILURE_CAPABILITIES,
                plan_result=plan_result,
                emitted_events=tuple(emitted_events),
                budget_receipts=plan_result.budget_receipts,
                telemetry=plan_result.telemetry,
                legacy_planning_entry_count=self.legacy_planning_entry_count,
                v4_harness_entry_count=self.v4_harness_entry_count,
            )
        finally:
            with self._lock:
                self._inflight.pop(run_key, None)
                my_event.set()

    def create_and_execute_plan_turn(
        self,
        engine: Any,
        scope: str,
        turn_req: TurnCreateRequest,
        *,
        plan_request: DualTrackPlanRequest | None = None,
        prompt_text: str = '',
        has_saved_trip: bool = False,
        saved_trip: TripFile | None = None,
        saved_stretch: Stretch | None = None,
        trip_version: str | None = None,
        legacy_planning_open: bool = False,
        emit_progress_status: bool = True,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        custom_router: Callable[..., Route] | None = None,
        days_per_leg: int = 2,
        accept_mono_ns: int | None = None,
    ) -> tuple[TurnCreateResponse, V4TurnExecutionOutcome]:
        """Idempotently create a `/v2/turns` turn and run it end-to-end through `V4ExecutionBridge`.

        Concurrent duplicates, same-instance replays, and cross-instance replays NEVER re-execute
        the planner or double-charge Tier 2 metering budgets, and ALWAYS re-project live fences.
        """
        self._require_engine(engine)
        created = engine.create_turn(scope, turn_req)
        eff_plan_req = (
            plan_request
            if plan_request is not None
            else self.build_plan_request_from_turn(scope, turn_req, created, days_per_leg=days_per_leg)
        )
        outcome = self.execute_plan_for_turn(
            engine,
            scope,
            created.turn_id,
            eff_plan_req,
            prompt_text=prompt_text,
            mode=turn_req.mode,
            has_saved_trip=has_saved_trip,
            saved_trip=saved_trip,
            saved_stretch=saved_stretch,
            trip_version=trip_version,
            legacy_planning_open=legacy_planning_open,
            emit_progress_status=emit_progress_status,
            item_root_ids=item_root_ids,
            rank_root_ids=rank_root_ids,
            provenance_complete=provenance_complete,
            require_epoch_match=require_epoch_match,
            expected_epoch=expected_epoch,
            custom_router=custom_router,
            accept_mono_ns=accept_mono_ns,
        )
        try:
            snap = engine.authorized_snapshot(scope, created.turn_id)
            created = created.model_copy(update={'status': snap.status, 'timing': snap.timing})
        except Exception:
            pass
        return created, outcome
