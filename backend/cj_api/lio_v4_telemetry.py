"""G2C v4 (Build 109 Phase 3-A) — End-to-End Monotonic Clock Telemetry & 20x250ms SSE Zero-Buffering Probe.

Implements Spec §5, §7 Phase 3, and Adversarial Tests #24 & #25:
- **Strict monotonic clock discipline (`time.monotonic_ns()`)**:
  All server-side segment durations and milestones (`accept`, `queue`, `pg`, `ledger_wait`,
  `ledger_exec`, `tool`, `upstream_connect`, `model_ttfb`, `model_body`, `model_eof`,
  `verify`, `commit`, `proxy`) are computed strictly from `time.monotonic_ns()` (injectable
  for deterministic tests). Cross-machine wall-clock subtraction or cross-domain monotonic
  subtraction raises `ClockDomainMismatchError`.
- **Unified milestone metrics**:
  - `T_useful`: accept -> first *useful, verified, non-tombstone* traveler answer block.
  - `T_text`: accept -> first verified text-bearing output.
  - `T_model`: model execution latency (`upstream_connect`/`model_ttfb` .. `model_eof`).
  - `T_complete`: accept -> terminal (`end` / `stop`).
  - `T_save`: accept -> committed `receipt` (`SAVED`).
  - **IRON RULE**: `status` ("正在查询/正在思考"), `skeleton`, `clarify`, `help`, `tombstone`,
    `thinking`, unverified, fenced, or `provenance_complete=False` events are tracked in
    separate counters and NEVER pollute `T_useful` or `T_text`.
- **Complete-denominator quantile aggregation**:
  Failed / no-useful-output samples (`t_useful_ms is None`) are NEVER silently dropped from
  the denominator when computing `p50` / `p95` / `p99`. Unachieved turns occupy the `+inf`
  tail of the full `N`-sample distribution so any quantile landing in the failed tail reports
  `unbounded=True` and fails threshold gates (`p50 <= 3000ms`, `p95 <= 5000ms`, `#2505 <= 15000ms`).
- **20x250ms SSE Zero-Buffering & Proxy Delta Probe (Case #25)**:
  Verifies every compliant chunk arrives before terminal `end`, detects proxy batching /
  coalescing, checks proxy added first-chunk & per-chunk delta `p95 <= 100ms`, enforces
  strict cursor sequence continuity, checks `X-Accel-Buffering: no` + `no-transform`, and
  scans for zero hidden thinking leakage (`<think>`, `reasoning_content`, etc.).
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import math
import threading
import time
from typing import Any, Callable, Iterable, Iterator, Literal, Mapping, Sequence

ClockDomain = Literal['server_mono', 'client_mono', 'wall_clock']

# All 13 mandatory server-side latency segments (Spec §5 + Phase 3-A checklist)
SERVER_SEGMENT_NAMES: tuple[str, ...] = (
    'accept',
    'queue',
    'pg',
    'ledger_wait',
    'ledger_exec',
    'tool',
    'upstream_connect',
    'model_ttfb',
    'model_body',
    'model_eof',
    'verify',
    'commit',
    'proxy',
)
SERVER_SEGMENT_SET: frozenset[str] = frozenset(SERVER_SEGMENT_NAMES)

USEFUL_EVENT_KINDS: frozenset[str] = frozenset({'verified_block', 'proposal', 'receipt'})
NON_USEFUL_EVENT_KINDS: frozenset[str] = frozenset({
    'status', 'skeleton', 'clarify', 'help', 'progress', 'tombstone', 'thinking',
})
TERMINAL_EVENT_KINDS: frozenset[str] = frozenset({'end', 'stop'})
ALL_TELEMETRY_EVENT_KINDS: frozenset[str] = USEFUL_EVENT_KINDS | NON_USEFUL_EVENT_KINDS | TERMINAL_EVENT_KINDS

# Spec §5 target SLA thresholds
DEFAULT_P50_TARGET_MS: float = 3000.0
DEFAULT_P95_TARGET_MS: float = 5000.0
DEFAULT_CEILING_2505_MS: float = 15000.0
DEFAULT_MIN_COMPLETION_RATE: float = 0.95

# Spec §5.4 / Case #25 SSE zero-buffering probe defaults
DEFAULT_SSE_PROBE_CHUNKS: int = 20
DEFAULT_SSE_PROBE_INTERVAL_MS: float = 250.0
DEFAULT_MAX_PROXY_DELTA_P95_MS: float = 100.0

# Exact standalone placeholder phrases (matched strictly by equality after stripping punctuation)
_PROGRESS_PLACEHOLDER_EXACT: frozenset[str] = frozenset({
    'thinking', 'loading', 'searching', 'working', 'checking', 'please wait',
    '正在思考', '正在查询', '正在查找', '正在核对', '请稍候', '加载中',
    '確認中', '検索中', '확인 중', '검색 중', 'поиск', 'buscando', 'chargement', 'laden',
})

# Multi-word / unambiguous status prefixes (App 7 locales + web German)
_PROGRESS_PLACEHOLDER_PREFIXES: tuple[str, ...] = (
    '正在查询', '正在思考', '正在查找', '正在核对', '正在校验', '正在计算', '正在生成', '请稍候',
    'checking the details', 'searching matching places', 'checking place details',
    'checking the route', 'looking up metro', 'checking the weather',
    'checking official policy', 'checking reviewed', 'looking up the reference exchange rate',
    'preparing a trip change draft', 'vérification des informations', 'recherche en cours',
    '関連情報を確認しています', '関連情報を検索しています', '관련 정보를 확인하는 중',
    'проверяю подробности', 'идёт поиск', 'comprobando los detalles', 'buscando lugares',
    'details werden geprüft', 'suche läuft',
)


def is_progress_placeholder_text(text: str | None) -> bool:
    """Return True iff text is a short progress/loading placeholder rather than a real verified answer.

    Avoids false-rejecting real answers like "Thinking about visiting Guangzhou? Here are 3 stops."
    while catching multilingual status frames across zh/en/fr/ja/ko/ru/es/de.
    """
    if not text or not isinstance(text, str):
        return False
    stripped = ' '.join(text.split()).strip()
    if not stripped or len(stripped) > 72:
        return False
    lowered = stripped.casefold().rstrip('….。!！ ')
    if not lowered:
        return False
    if lowered in _PROGRESS_PLACEHOLDER_EXACT:
        return True
    return any(
        lowered == prefix or lowered.startswith(prefix)
        for prefix in _PROGRESS_PLACEHOLDER_PREFIXES
    )

# Hidden reasoning / chain-of-thought markers strictly forbidden on traveler-facing SSE streams
HIDDEN_THOUGHT_MARKERS: tuple[str, ...] = (
    '<think>', '</think>', '<reasoning>', '</reasoning>',
    'reasoning_content', 'chain-of-thought', 'chain_of_thought',
    'internal_thought', 'thought_signature', 'draft_reasoning',
)

# Mapping from server telemetry segment names to V4TurnEngine.record_timing_segments keys
_SEGMENT_TO_V4_TURN_KEY: Mapping[str, str] = {
    'queue': 'queue_wait_ms',
    'pg': 'pg_ms',
    'ledger_wait': 'ledger_wait_ms',
    'ledger_exec': 'ledger_exec_ms',
    'tool': 'tool_ms',
    'upstream_connect': 'connect_ms',
    'model_ttfb': 'model_first_byte_ms',
    'verify': 'verify_ms',
    'commit': 'commit_ms',
    'proxy': 'proxy_first_chunk_ms',
}


class ClockDomainMismatchError(ValueError):
    """Raised when subtracting timestamps across mismatched clock domains or wall clocks."""


def _validate_int_ns(value: int, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f'{label} must be a non-negative int (nanoseconds), got {value!r}')
    return value


def monotonic_delta_ms(
    start_ns: int,
    end_ns: int,
    *,
    start_domain: ClockDomain = 'server_mono',
    end_domain: ClockDomain = 'server_mono',
) -> float:
    """Compute elapsed milliseconds strictly within a single monotonic clock domain.

    Refuses wall-clock subtraction and cross-domain subtraction (e.g. server minus client).
    """
    if start_domain == 'wall_clock' or end_domain == 'wall_clock':
        raise ClockDomainMismatchError('wall-clock subtraction is forbidden; use time.monotonic_ns()')
    if start_domain != end_domain:
        raise ClockDomainMismatchError(
            f'cross-clock subtraction forbidden: {start_domain!r} vs {end_domain!r}'
        )
    s = _validate_int_ns(start_ns, 'start_ns')
    e = _validate_int_ns(end_ns, 'end_ns')
    if e < s:
        raise ValueError(f'monotonic clock went backwards: end_ns={e} < start_ns={s}')
    return (e - s) / 1_000_000.0


def contains_hidden_thought_marker(text: str | None) -> tuple[str, ...]:
    """Return any hidden-thought markers found in text (empty tuple when clean)."""
    if not text or not isinstance(text, str):
        return ()
    lowered = text.casefold()
    return tuple(marker for marker in HIDDEN_THOUGHT_MARKERS if marker in lowered)


# ---------------------------------------------------------------------------
# Per-Turn Segmented Monotonic Telemetry Tracker
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SegmentStat:
    name: str
    total_ns: int = 0
    count: int = 0
    max_ns: int = 0

    @property
    def total_ms(self) -> float:
        return self.total_ns / 1_000_000.0

    @property
    def max_ms(self) -> float:
        return self.max_ns / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'total_ms': round(self.total_ms, 3),
            'max_ms': round(self.max_ms, 3),
            'count': self.count,
        }


@dataclass(frozen=True)
class TurnTelemetryRecord:
    """Immutable end-to-end monotonic telemetry record for one turn."""
    turn_id: str
    region: str
    intent: str
    track: str
    accept_mono_ns: int
    # Core traveler-facing & lifecycle metrics (ms; None if not achieved)
    t_useful_ms: float | None
    t_text_ms: float | None
    t_model_ms: float | None
    t_complete_ms: float | None
    t_save_ms: float | None
    client_render_ms: float | None
    # Explicit non-useful event accounting (NEVER counted toward T_useful)
    has_useful_output: bool
    verified_block_count: int
    status_events_count: int
    skeleton_events_count: int
    clarify_events_count: int
    help_events_count: int
    tombstone_events_count: int
    rejected_useful_attempts: int
    hidden_thought_leaks: tuple[str, ...]
    # All 13 server-side segments
    segments: Mapping[str, SegmentStat]
    outcome: str
    # Explicit L0 pickup/queue & non-text progress milestones (backward-compatible optional fields)
    picked_up_mono_ns: int | None = None
    queue_ms: float | None = None
    t_first_progress_ms: float | None = None

    def segment_ms(self, name: str) -> float | None:
        stat = self.segments.get(name)
        if stat is None or stat.count == 0:
            return None
        return stat.total_ms

    def to_v4_turn_segments(self) -> dict[str, float]:
        """Project recorded server segments into `V4TurnEngine.record_timing_segments` keys."""
        out: dict[str, float] = {}
        for seg_name, turn_key in _SEGMENT_TO_V4_TURN_KEY.items():
            val = self.segment_ms(seg_name)
            if val is not None:
                out[turn_key] = val
        if self.client_render_ms is not None:
            out['client_render_ms'] = self.client_render_ms
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            'turn_id': self.turn_id,
            'region': self.region,
            'intent': self.intent,
            'track': self.track,
            'accepted_mono_ns': self.accept_mono_ns,
            'picked_up_mono_ns': self.picked_up_mono_ns,
            'queue_ms': self.queue_ms,
            't_first_progress_ms': self.t_first_progress_ms,
            't_useful_ms': self.t_useful_ms,
            't_text_ms': self.t_text_ms,
            't_model_ms': self.t_model_ms,
            't_complete_ms': self.t_complete_ms,
            't_save_ms': self.t_save_ms,
            'client_render_ms': self.client_render_ms,
            'has_useful_output': self.has_useful_output,
            'verified_block_count': self.verified_block_count,
            'non_useful_events': {
                'status': self.status_events_count,
                'skeleton': self.skeleton_events_count,
                'clarify': self.clarify_events_count,
                'help': self.help_events_count,
                'tombstone': self.tombstone_events_count,
            },
            'rejected_useful_attempts': self.rejected_useful_attempts,
            'hidden_thought_leaks': list(self.hidden_thought_leaks),
            'segments': {k: v.to_dict() for k, v in self.segments.items()},
            'outcome': self.outcome,
        }


class TurnTelemetryTracker:
    """Mutable single-turn collector using strictly `time.monotonic_ns()` (or injected mono clock)."""

    def __init__(
        self,
        *,
        turn_id: str,
        region: str = 'hk',
        intent: str = 'plan',
        track: str = 'tier1_curated',
        mono_ns_clock: Callable[[], int] = time.monotonic_ns,
        accept_mono_ns: int | None = None,
    ) -> None:
        if not turn_id or not isinstance(turn_id, str):
            raise ValueError('turn_id must be a non-empty string')
        self.turn_id = turn_id
        self.region = str(region or 'unknown').strip().lower()
        self.intent = str(intent or 'unknown').strip().lower()
        self.track = str(track or 'unknown').strip().lower()
        self._clock = mono_ns_clock
        self._accept_ns: int = (
            _validate_int_ns(accept_mono_ns, 'accept_mono_ns')
            if accept_mono_ns is not None
            else _validate_int_ns(self._clock(), 'clock()')
        )
        self._lock = threading.Lock()
        self._segments: dict[str, SegmentStat] = {
            name: SegmentStat(name=name) for name in SERVER_SEGMENT_NAMES
        }
        self._active_starts: dict[str, int] = {}

        self._picked_up_mono_ns: int | None = None
        self._queue_ms: float | None = None
        self._t_first_progress_ms: float | None = None
        self._t_useful_ms: float | None = None
        self._t_text_ms: float | None = None
        self._t_model_ms: float | None = None
        self._t_complete_ms: float | None = None
        self._terminal_recorded: bool = False
        self._t_save_ms: float | None = None
        self._client_render_ms: float | None = None

        self._verified_block_count: int = 0
        self._status_events_count: int = 0
        self._skeleton_events_count: int = 0
        self._clarify_events_count: int = 0
        self._help_events_count: int = 0
        self._tombstone_events_count: int = 0
        self._rejected_useful_attempts: int = 0
        self._hidden_thought_leaks: list[str] = []
        self._outcome: str = 'running'

    @property
    def accept_mono_ns(self) -> int:
        return self._accept_ns

    @property
    def picked_up_mono_ns(self) -> int | None:
        with self._lock:
            return self._picked_up_mono_ns

    @property
    def queue_ms(self) -> float | None:
        with self._lock:
            if self._queue_ms is not None:
                return self._queue_ms
            q_seg = self._segments['queue']
            return q_seg.total_ms if q_seg.count > 0 else None

    @property
    def t_first_progress_ms(self) -> float | None:
        with self._lock:
            return self._t_first_progress_ms

    def mark_picked_up(self, *, at_mono_ns: int | None = None) -> float:
        """Record first worker/planner pickup timestamp (`accepted_at -> picked_up_at` = `queue_ms`).

        Idempotent: the first pickup wins. Syncs the `'queue'` segment if not already recorded.
        """
        explicit_ns = None if at_mono_ns is None else _validate_int_ns(at_mono_ns, 'at_mono_ns')
        with self._lock:
            picked_ns = self.now_ns() if explicit_ns is None else explicit_ns
            delta = monotonic_delta_ms(
                self._accept_ns,
                picked_ns,
                start_domain='server_mono',
                end_domain='server_mono',
            )
            if self._picked_up_mono_ns is None:
                self._picked_up_mono_ns = picked_ns
                self._queue_ms = delta
                if self._segments['queue'].count == 0:
                    dur_ns = picked_ns - self._accept_ns
                    self._segments['queue'] = SegmentStat(
                        name='queue',
                        total_ns=dur_ns,
                        count=1,
                        max_ns=dur_ns,
                    )
            assert self._queue_ms is not None
            return self._queue_ms

    def now_ns(self) -> int:
        return _validate_int_ns(self._clock(), 'clock()')

    def elapsed_ms(self, at_mono_ns: int | None = None) -> float:
        now = self.now_ns() if at_mono_ns is None else _validate_int_ns(at_mono_ns, 'at_mono_ns')
        return monotonic_delta_ms(self._accept_ns, now, start_domain='server_mono', end_domain='server_mono')

    def record_segment_ns(self, name: str, duration_ns: int) -> SegmentStat:
        if name not in SERVER_SEGMENT_SET:
            raise ValueError(f'unknown server telemetry segment: {name!r}; expected one of {SERVER_SEGMENT_NAMES}')
        dur = _validate_int_ns(duration_ns, f'segment[{name}].duration_ns')
        with self._lock:
            prev = self._segments[name]
            updated = SegmentStat(
                name=name,
                total_ns=prev.total_ns + dur,
                count=prev.count + 1,
                max_ns=max(prev.max_ns, dur),
            )
            self._segments[name] = updated
            if name in ('model_ttfb', 'model_body', 'model_eof'):
                model_total_ns = (
                    self._segments['upstream_connect'].total_ns
                    + self._segments['model_ttfb'].total_ns
                    + self._segments['model_body'].total_ns
                    + self._segments['model_eof'].total_ns
                )
                self._t_model_ms = model_total_ns / 1_000_000.0
            return updated

    def start_segment(self, name: str) -> int:
        if name not in SERVER_SEGMENT_SET:
            raise ValueError(f'unknown server telemetry segment: {name!r}')
        now = self.now_ns()
        with self._lock:
            self._active_starts[name] = now
        return now

    def end_segment(self, name: str) -> SegmentStat:
        with self._lock:
            if name not in self._active_starts:
                raise KeyError(f'segment {name!r} was not started')
            start = self._active_starts.pop(name)
        end = self.now_ns()
        if end < start:
            raise ValueError(f'monotonic clock regressed inside segment {name!r}: {end} < {start}')
        return self.record_segment_ns(name, end - start)

    @contextmanager
    def segment(self, name: str) -> Iterator[None]:
        """Measure one server segment strictly with `time.monotonic_ns()`."""
        if name not in SERVER_SEGMENT_SET:
            raise ValueError(f'unknown server telemetry segment: {name!r}')
        start = self.now_ns()
        try:
            yield
        finally:
            end = self.now_ns()
            if end < start:
                raise ValueError(f'monotonic clock regressed inside segment {name!r}: {end} < {start}')
            self.record_segment_ns(name, end - start)

    def record_client_render_ms(self, *, client_sent_mono_ns: int, client_first_render_mono_ns: int) -> float:
        """Compute client-side render delta strictly within the client's own monotonic clock domain."""
        delta = monotonic_delta_ms(
            client_sent_mono_ns,
            client_first_render_mono_ns,
            start_domain='client_mono',
            end_domain='client_mono',
        )
        with self._lock:
            self._client_render_ms = delta
        return delta

    def record_event(
        self,
        kind: str,
        *,
        verified: bool = True,
        tombstone: bool = False,
        provenance_complete: bool = True,
        text: str | None = None,
        is_progress_placeholder: bool = False,
        commit_saved: bool = False,
        at_mono_ns: int | None = None,
    ) -> bool:
        """Record an outbound turn event; returns True iff it qualified as useful output.

        IRON RULES:
        - `status`, `skeleton`, `clarify`, `help`, `progress`, `tombstone`, `thinking` NEVER
          count toward `T_useful` or `T_text`.
        - Unverified, fenced, tombstone, `provenance_complete=False`, progress-placeholder,
          or hidden-thought-leaking payloads NEVER count toward `T_useful` or `T_text`.
        """
        if kind not in ALL_TELEMETRY_EVENT_KINDS:
            raise ValueError(f'unknown telemetry event kind: {kind!r}')

        elapsed = self.elapsed_ms(at_mono_ns)
        thought_hits = contains_hidden_thought_marker(text)

        with self._lock:
            for hit in thought_hits:
                if hit not in self._hidden_thought_leaks:
                    self._hidden_thought_leaks.append(hit)

            if kind == 'status' or kind == 'progress':
                self._status_events_count += 1
                if self._t_first_progress_ms is None:
                    self._t_first_progress_ms = elapsed
                return False
            if kind == 'skeleton':
                self._skeleton_events_count += 1
                return False
            if kind == 'clarify':
                self._clarify_events_count += 1
                return False
            if kind == 'help':
                self._help_events_count += 1
                return False
            if kind == 'tombstone' or kind == 'thinking':
                if kind == 'tombstone':
                    self._tombstone_events_count += 1
                else:
                    self._rejected_useful_attempts += 1
                return False
            if kind in TERMINAL_EVENT_KINDS:
                if not self._terminal_recorded:
                    self._terminal_recorded = True
                    self._t_complete_ms = elapsed
                self._outcome = 'completed' if kind == 'end' else 'stopped'
                return False

            # Candidate useful event: verified_block / proposal / receipt
            if tombstone:
                self._tombstone_events_count += 1
                self._rejected_useful_attempts += 1
                return False
            if (
                not verified
                or not provenance_complete
                or is_progress_placeholder
                or bool(thought_hits)
                or is_progress_placeholder_text(text)
            ):
                self._rejected_useful_attempts += 1
                return False

            # Text-bearing useful events MUST supply non-empty verified text (reject None / whitespace!)
            if kind in ('verified_block', 'proposal'):
                if not isinstance(text, str) or not text.strip():
                    self._rejected_useful_attempts += 1
                    return False

            # Receipt events ONLY qualify as saved / useful when commit_saved is explicitly True!
            if kind == 'receipt':
                if not commit_saved:
                    self._rejected_useful_attempts += 1
                    return False
                if self._t_useful_ms is None:
                    self._t_useful_ms = elapsed
                if self._t_save_ms is None:
                    self._t_save_ms = elapsed
                return True

            if kind == 'verified_block':
                self._verified_block_count += 1
            if self._t_useful_ms is None:
                self._t_useful_ms = elapsed
            if self._t_text_ms is None and kind in ('verified_block', 'proposal'):
                self._t_text_ms = elapsed
            return True

    def finalize(
        self,
        *,
        outcome: str | None = None,
        at_mono_ns: int | None = None,
        close_terminal: bool = True,
    ) -> TurnTelemetryRecord:
        elapsed = self.elapsed_ms(at_mono_ns)
        with self._lock:
            if outcome is not None:
                self._outcome = outcome
            effective_complete_ms = (
                self._t_complete_ms
                if self._terminal_recorded
                else (elapsed if close_terminal else self._t_complete_ms)
            )
            q_seg = self._segments['queue']
            effective_queue_ms = (
                self._queue_ms
                if self._queue_ms is not None
                else (q_seg.total_ms if q_seg.count > 0 else None)
            )
            return TurnTelemetryRecord(
                turn_id=self.turn_id,
                region=self.region,
                intent=self.intent,
                track=self.track,
                accept_mono_ns=self._accept_ns,
                t_useful_ms=self._t_useful_ms,
                t_text_ms=self._t_text_ms,
                t_model_ms=self._t_model_ms,
                t_complete_ms=effective_complete_ms,
                t_save_ms=self._t_save_ms,
                client_render_ms=self._client_render_ms,
                has_useful_output=self._t_useful_ms is not None,
                verified_block_count=self._verified_block_count,
                status_events_count=self._status_events_count,
                skeleton_events_count=self._skeleton_events_count,
                clarify_events_count=self._clarify_events_count,
                help_events_count=self._help_events_count,
                tombstone_events_count=self._tombstone_events_count,
                rejected_useful_attempts=self._rejected_useful_attempts,
                hidden_thought_leaks=tuple(self._hidden_thought_leaks),
                segments=dict(self._segments),
                outcome=self._outcome,
                picked_up_mono_ns=self._picked_up_mono_ns,
                queue_ms=effective_queue_ms,
                t_first_progress_ms=self._t_first_progress_ms,
            )


# Canonical alias referenced by Spec §5 & Build 109 Phase 3-B wiring
TurnLatencyTracker = TurnTelemetryTracker


# ---------------------------------------------------------------------------
# Complete-Denominator Quantiles & Threshold Gate (Spec §5)
# ---------------------------------------------------------------------------

def complete_denominator_quantile_ms(
    values: Sequence[float | None],
    q: float,
) -> tuple[float | None, bool]:
    """Compute nearest-rank quantile `q` preserving ALL missing/failed (`None`) samples in the denominator.

    Every `None` represents an unachieved milestone (`+inf`) placed at the tail of the `N`-element
    distribution so failed turns can NEVER be silently dropped to inflate p50/p95!
    Returns `(quantile_ms, unbounded)`:
    - When `values` is empty: `(None, False)`.
    - When rank lands in the `+inf` failed tail: `(None, True)`.
    - Otherwise: `(finite_ms, False)`.
    """
    if not (0.0 < q <= 1.0):
        raise ValueError(f'quantile q must be in (0, 1], got {q!r}')
    n = len(values)
    if n == 0:
        return None, False
    ordered = sorted(
        math.inf if (v is None or not math.isfinite(float(v))) else float(v)
        for v in values
    )
    idx = max(0, min(n - 1, math.ceil(q * n) - 1))
    picked = ordered[idx]
    if not math.isfinite(picked):
        return None, True
    return picked, False


def _observed_only_quantile_ms(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values if math.isfinite(float(v)))
    if not ordered:
        return None
    idx = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


@dataclass(frozen=True)
class LatencyThresholds:
    """Spec §5 SLA targets & #2505 redline ceiling."""
    p50_target_ms: float = DEFAULT_P50_TARGET_MS
    p95_target_ms: float = DEFAULT_P95_TARGET_MS
    ceiling_2505_ms: float = DEFAULT_CEILING_2505_MS
    min_useful_completion_rate: float = DEFAULT_MIN_COMPLETION_RATE

    def __post_init__(self) -> None:
        if self.p50_target_ms <= 0 or self.p95_target_ms <= 0 or self.ceiling_2505_ms <= 0:
            raise ValueError('latency targets must be positive')
        if not (0.0 < self.min_useful_completion_rate <= 1.0):
            raise ValueError('min_useful_completion_rate must be in (0, 1]')


@dataclass(frozen=True)
class LatencyGroupSummary:
    group_key: tuple[str, ...]
    total_samples: int
    useful_samples: int
    missing_useful_samples: int
    useful_completion_rate: float
    # Authoritative complete-denominator quantiles (missing samples stay in denominator as +inf!)
    p50_useful_ms: float | None
    p50_unbounded: bool
    p95_useful_ms: float | None
    p95_unbounded: bool
    p99_useful_ms: float | None
    p99_unbounded: bool
    # Diagnostic observed-only quantiles (explicitly NOT used for pass/fail gate)
    observed_only_p50_ms: float | None
    observed_only_p95_ms: float | None
    # Supporting metric quantiles
    p50_complete_ms: float | None
    p95_complete_ms: float | None
    p95_model_ms: float | None
    ceiling_2505_breaches: int
    # Per-segment p50 / p95 across observed segment calls
    segment_p50_ms: Mapping[str, float | None]
    segment_p95_ms: Mapping[str, float | None]
    # Threshold evaluation
    is_long_tail_group: bool
    p50_pass: bool
    p95_pass: bool
    ceiling_2505_pass: bool
    completion_rate_pass: bool
    overall_pass: bool


@dataclass(frozen=True)
class LatencyEvaluationReport:
    overall: LatencyGroupSummary
    groups: Mapping[tuple[str, ...], LatencyGroupSummary]
    standard_groups_pass: bool
    ceiling_2505_all_pass: bool


class LatencyAggregator:
    """Aggregates `TurnTelemetryRecord`s with strict denominator preservation and region/intent grouping."""

    def __init__(
        self,
        records: Iterable[TurnTelemetryRecord] = (),
        *,
        thresholds: LatencyThresholds | None = None,
        long_tail_intents: frozenset[str] = frozenset({'tier2_long_tail', 'complex_multi_city'}),
    ) -> None:
        self._records: list[TurnTelemetryRecord] = list(records)
        self._thresholds = thresholds or LatencyThresholds()
        self._long_tail_intents = frozenset(i.casefold() for i in long_tail_intents)

    def add(self, record: TurnTelemetryRecord) -> None:
        self._records.append(record)

    @property
    def records(self) -> tuple[TurnTelemetryRecord, ...]:
        return tuple(self._records)

    def _summarize_slice(
        self,
        group_key: tuple[str, ...],
        items: Sequence[TurnTelemetryRecord],
        *,
        is_long_tail: bool,
    ) -> LatencyGroupSummary:
        total = len(items)
        useful_vals = [r.t_useful_ms for r in items]
        observed_useful = [r.t_useful_ms for r in items if r.t_useful_ms is not None]
        useful_count = len(observed_useful)
        missing_count = total - useful_count
        completion_rate = (useful_count / total) if total > 0 else 0.0

        p50_ms, p50_unbounded = complete_denominator_quantile_ms(useful_vals, 0.50)
        p95_ms, p95_unbounded = complete_denominator_quantile_ms(useful_vals, 0.95)
        p99_ms, p99_unbounded = complete_denominator_quantile_ms(useful_vals, 0.99)

        p50_comp, _ = complete_denominator_quantile_ms([r.t_complete_ms for r in items], 0.50)
        p95_comp, _ = complete_denominator_quantile_ms([r.t_complete_ms for r in items], 0.95)
        model_obs = [r.t_model_ms for r in items if r.t_model_ms is not None]
        p95_model = _observed_only_quantile_ms(model_obs, 0.95)

        th = self._thresholds
        breaches = sum(
            1 for r in items
            if r.t_useful_ms is None or r.t_useful_ms > th.ceiling_2505_ms
        )

        seg_p50: dict[str, float | None] = {}
        seg_p95: dict[str, float | None] = {}
        for seg_name in SERVER_SEGMENT_NAMES:
            seg_vals = [v for r in items if (v := r.segment_ms(seg_name)) is not None]
            seg_p50[seg_name] = _observed_only_quantile_ms(seg_vals, 0.50)
            seg_p95[seg_name] = _observed_only_quantile_ms(seg_vals, 0.95)

        p50_pass = (total > 0) and (not p50_unbounded) and (p50_ms is not None) and (p50_ms <= th.p50_target_ms)
        p95_pass = (total > 0) and (not p95_unbounded) and (p95_ms is not None) and (p95_ms <= th.p95_target_ms)
        # Consistent #2505 ceiling口径: passes iff total > 0 AND zero breaches (neither missing useful nor >15s)
        ceiling_pass = (total > 0) and (breaches == 0)
        completion_pass = (total > 0) and (completion_rate >= th.min_useful_completion_rate)
        overall_pass = (
            (ceiling_pass and completion_pass)
            if is_long_tail
            else (p50_pass and p95_pass and ceiling_pass and completion_pass)
        )
        return LatencyGroupSummary(
            group_key=group_key,
            total_samples=total,
            useful_samples=useful_count,
            missing_useful_samples=missing_count,
            useful_completion_rate=completion_rate,
            p50_useful_ms=p50_ms,
            p50_unbounded=p50_unbounded,
            p95_useful_ms=p95_ms,
            p95_unbounded=p95_unbounded,
            p99_useful_ms=p99_ms,
            p99_unbounded=p99_unbounded,
            observed_only_p50_ms=_observed_only_quantile_ms(observed_useful, 0.50),
            observed_only_p95_ms=_observed_only_quantile_ms(observed_useful, 0.95),
            p50_complete_ms=p50_comp,
            p95_complete_ms=p95_comp,
            p95_model_ms=p95_model,
            ceiling_2505_breaches=breaches,
            segment_p50_ms=seg_p50,
            segment_p95_ms=seg_p95,
            is_long_tail_group=is_long_tail,
            p50_pass=p50_pass,
            p95_pass=p95_pass,
            ceiling_2505_pass=ceiling_pass,
            completion_rate_pass=completion_pass,
            overall_pass=overall_pass,
        )

    def evaluate(
        self,
        *,
        group_by: Sequence[Literal['region', 'intent', 'track']] = ('region', 'intent'),
    ) -> LatencyEvaluationReport:
        buckets: dict[tuple[str, ...], list[TurnTelemetryRecord]] = {}
        for rec in self._records:
            key = tuple(getattr(rec, field_name) for field_name in group_by)
            buckets.setdefault(key, []).append(rec)

        groups: dict[tuple[str, ...], LatencyGroupSummary] = {}
        for key in sorted(buckets.keys()):
            items = buckets[key]
            is_lt = all(r.intent in self._long_tail_intents for r in items)
            groups[key] = self._summarize_slice(key, items, is_long_tail=is_lt)

        overall = self._summarize_slice(('__overall__',), self._records, is_long_tail=False)
        standard_groups = [g for g in groups.values() if not g.is_long_tail_group]
        standard_pass = bool(standard_groups) and all(g.overall_pass for g in standard_groups)
        ceiling_all_pass = bool(groups) and all(g.ceiling_2505_pass for g in groups.values())
        return LatencyEvaluationReport(
            overall=overall,
            groups=groups,
            standard_groups_pass=standard_pass,
            ceiling_2505_all_pass=ceiling_all_pass,
        )


# ---------------------------------------------------------------------------
# 20x250ms SSE Zero-Buffering & Proxy Delta Probe (Spec §5.4 / Case #25)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SseChunkObservation:
    """Single observed SSE chunk measured on a shared single-host monotonic clock."""
    seq: int
    event_type: str
    server_emit_mono_ns: int
    client_recv_mono_ns: int
    payload_text: str
    byte_length: int = 0

    def proxy_delta_ms(self) -> float:
        return monotonic_delta_ms(
            self.server_emit_mono_ns,
            self.client_recv_mono_ns,
            start_domain='server_mono',
            end_domain='server_mono',
        )


@dataclass(frozen=True)
class SseZeroBufferingProbeConfig:
    expected_chunks: int = DEFAULT_SSE_PROBE_CHUNKS
    interval_ms: float = DEFAULT_SSE_PROBE_INTERVAL_MS
    max_proxy_delta_p95_ms: float = DEFAULT_MAX_PROXY_DELTA_P95_MS
    max_first_chunk_delta_ms: float = DEFAULT_MAX_PROXY_DELTA_P95_MS
    min_arrival_spread_ratio: float = 0.50
    min_emit_spread_ratio: float = 0.50

    def __post_init__(self) -> None:
        if self.expected_chunks < 1:
            raise ValueError('expected_chunks must be >= 1')
        if self.interval_ms < 0:
            raise ValueError('interval_ms must be >= 0')
        if self.max_proxy_delta_p95_ms <= 0 or self.max_first_chunk_delta_ms <= 0:
            raise ValueError('max proxy delta bounds must be > 0')
        if not (0.0 < self.min_arrival_spread_ratio <= 1.0):
            raise ValueError('min_arrival_spread_ratio must be in (0, 1]')
        if not (0.0 < self.min_emit_spread_ratio <= 1.0):
            raise ValueError('min_emit_spread_ratio must be in (0, 1]')


@dataclass(frozen=True)
class SseZeroBufferingProbeResult:
    passed: bool
    expected_chunks: int
    observed_chunks: int
    chunks_before_terminal: int
    all_chunks_before_terminal: bool
    zero_buffering: bool
    buffered_batch_detected: bool
    cursor_contiguous: bool
    headers_ok: bool
    first_chunk_delta_ms: float | None
    proxy_delta_p50_ms: float | None
    proxy_delta_p95_ms: float | None
    proxy_delta_max_ms: float | None
    emit_spread_ms: float
    recv_spread_ms: float
    hidden_thought_leaks: tuple[str, ...]
    failure_reasons: tuple[str, ...]


def evaluate_sse_zero_buffering_probe(
    observations: Sequence[SseChunkObservation],
    *,
    terminal_emit_mono_ns: int,
    terminal_recv_mono_ns: int,
    response_headers: Mapping[str, str] | None = None,
    config: SseZeroBufferingProbeConfig | None = None,
) -> SseZeroBufferingProbeResult:
    """Validate 20x250ms SSE stream for zero buffering, proxy delta p95 <= 100ms, and zero thought leakage.

    Fail-closed on clock regressions, out-of-order timestamps, burst/fake emitters, tail-19 buffering,
    proxy delta > 100ms, hidden thought leakage, or missing anti-buffering headers (never raises uncaught ValueError).
    """
    cfg = config or SseZeroBufferingProbeConfig()
    reasons: list[str] = []

    if type(terminal_emit_mono_ns) is not int or terminal_emit_mono_ns < 0:
        reasons.append(f'INVALID_TERMINAL_EMIT_NS: {terminal_emit_mono_ns!r}')
    if type(terminal_recv_mono_ns) is not int or terminal_recv_mono_ns < 0:
        reasons.append(f'INVALID_TERMINAL_RECV_NS: {terminal_recv_mono_ns!r}')
    if (
        type(terminal_emit_mono_ns) is int
        and type(terminal_recv_mono_ns) is int
        and terminal_recv_mono_ns < terminal_emit_mono_ns
    ):
        reasons.append(
            f'TERMINAL_CLOCK_REGRESSION: recv={terminal_recv_mono_ns} < emit={terminal_emit_mono_ns}'
        )

    obs = list(observations)
    observed_chunks = len(obs)
    if observed_chunks != cfg.expected_chunks:
        reasons.append(f'CHUNK_COUNT_MISMATCH: expected {cfg.expected_chunks}, got {observed_chunks}')

    # 1. Strict sequence continuity (1..N)
    expected_seqs = list(range(1, observed_chunks + 1))
    actual_seqs = [o.seq for o in obs]
    cursor_contiguous = (observed_chunks > 0) and (actual_seqs == expected_seqs)
    if not cursor_contiguous:
        reasons.append(f'CURSOR_DISCONTINUITY: expected {expected_seqs[:5]}.., got {actual_seqs[:5]}..')

    # 2. Every chunk must arrive strictly BEFORE terminal event
    chunks_before_terminal = sum(
        1 for o in obs
        if type(o.client_recv_mono_ns) is int and type(terminal_recv_mono_ns) is int
        and o.client_recv_mono_ns < terminal_recv_mono_ns
    )
    all_before_terminal = (observed_chunks == cfg.expected_chunks) and (chunks_before_terminal == observed_chunks)
    if not all_before_terminal:
        reasons.append(
            f'CHUNKS_NOT_BEFORE_TERMINAL: {chunks_before_terminal}/{cfg.expected_chunks} arrived before end'
        )

    # 3. Monotonicity across consecutive emit/recv timestamps + per-chunk proxy delta
    clock_regression_seen = False
    for idx in range(1, observed_chunks):
        if obs[idx].server_emit_mono_ns < obs[idx - 1].server_emit_mono_ns:
            clock_regression_seen = True
            reasons.append(
                f'NON_MONOTONIC_EMIT_ORDER: seq {obs[idx].seq} ({obs[idx].server_emit_mono_ns}) '
                f'< seq {obs[idx - 1].seq} ({obs[idx - 1].server_emit_mono_ns})'
            )
        if obs[idx].client_recv_mono_ns < obs[idx - 1].client_recv_mono_ns:
            clock_regression_seen = True
            reasons.append(
                f'NON_MONOTONIC_RECV_ORDER: seq {obs[idx].seq} ({obs[idx].client_recv_mono_ns}) '
                f'< seq {obs[idx - 1].seq} ({obs[idx - 1].client_recv_mono_ns})'
            )

    deltas_ms: list[float] = []
    for o in obs:
        try:
            deltas_ms.append(o.proxy_delta_ms())
        except ValueError as exc:
            clock_regression_seen = True
            reasons.append(f'CLOCK_REGRESSION_SEQ_{o.seq}: {exc}')

    first_delta = deltas_ms[0] if (deltas_ms and not clock_regression_seen) else None
    p50_delta = _observed_only_quantile_ms(deltas_ms, 0.50) if (deltas_ms and not clock_regression_seen) else None
    p95_delta = _observed_only_quantile_ms(deltas_ms, 0.95) if (deltas_ms and not clock_regression_seen) else None
    max_delta = max(deltas_ms) if (deltas_ms and not clock_regression_seen) else None

    first_delta_ok = (first_delta is not None) and (first_delta <= cfg.max_first_chunk_delta_ms)
    p95_delta_ok = (p95_delta is not None) and (p95_delta <= cfg.max_proxy_delta_p95_ms)
    if not first_delta_ok:
        reasons.append(
            f'FIRST_CHUNK_DELTA_EXCEEDED: {first_delta}ms > {cfg.max_first_chunk_delta_ms}ms'
        )
    if not p95_delta_ok:
        reasons.append(
            f'PROXY_DELTA_P95_EXCEEDED: {p95_delta}ms > {cfg.max_proxy_delta_p95_ms}ms'
        )

    # 4. Real emission pacing + zero-buffering (catches BOTH full-batching AND first-fast + tail-19 batching!)
    emit_spread_ms = 0.0
    recv_spread_ms = 0.0
    emit_spread_ok = True
    buffered_batch_detected = False
    if observed_chunks >= 2 and not clock_regression_seen:
        emit_spread_ms = (obs[-1].server_emit_mono_ns - obs[0].server_emit_mono_ns) / 1_000_000.0
        recv_spread_ms = (obs[-1].client_recv_mono_ns - obs[0].client_recv_mono_ns) / 1_000_000.0

        # Require genuine emission spread matching configured interval_ms (blocks 2ms burst emitters!)
        if cfg.interval_ms > 0:
            min_expected_emit_spread = (cfg.expected_chunks - 1) * cfg.interval_ms * cfg.min_emit_spread_ratio
            if emit_spread_ms < min_expected_emit_spread:
                emit_spread_ok = False
                reasons.append(
                    f'INSUFFICIENT_EMIT_SPREAD: emit_spread={emit_spread_ms:.1f}ms '
                    f'< required {min_expected_emit_spread:.1f}ms'
                )

        if emit_spread_ms >= max(cfg.interval_ms, 100.0):
            # Check A: overall arrival spread collapse
            if recv_spread_ms < emit_spread_ms * cfg.min_arrival_spread_ratio:
                buffered_batch_detected = True
                reasons.append(
                    f'PROXY_BUFFERING_DETECTED: recv_spread={recv_spread_ms:.1f}ms '
                    f'<< emit_spread={emit_spread_ms:.1f}ms'
                )
            # Check B: tail-bunching ("first chunk fast + remaining N-1 chunks buffered & flushed together")
            if observed_chunks >= 3:
                tail_emit_ms = (obs[-1].server_emit_mono_ns - obs[1].server_emit_mono_ns) / 1_000_000.0
                tail_recv_ms = (obs[-1].client_recv_mono_ns - obs[1].client_recv_mono_ns) / 1_000_000.0
                emit_gaps = [
                    (obs[i].server_emit_mono_ns - obs[i - 1].server_emit_mono_ns) / 1_000_000.0
                    for i in range(1, observed_chunks)
                ]
                recv_gaps = [
                    (obs[i].client_recv_mono_ns - obs[i - 1].client_recv_mono_ns) / 1_000_000.0
                    for i in range(1, observed_chunks)
                ]
                med_emit_gap = _observed_only_quantile_ms(emit_gaps, 0.50) or 0.0
                collapsed_gaps = sum(1 for g in recv_gaps if med_emit_gap > 0 and g < med_emit_gap * 0.20)
                if (
                    (tail_emit_ms >= max(cfg.interval_ms, 100.0) and tail_recv_ms < tail_emit_ms * cfg.min_arrival_spread_ratio)
                    or (med_emit_gap >= 50.0 and collapsed_gaps >= math.ceil(len(recv_gaps) * 0.50))
                ):
                    buffered_batch_detected = True
                    reasons.append(
                        f'PROXY_TAIL_BUFFERING_DETECTED: tail_recv={tail_recv_ms:.1f}ms vs tail_emit={tail_emit_ms:.1f}ms, '
                        f'collapsed_gaps={collapsed_gaps}/{len(recv_gaps)}'
                    )

    zero_buffering = (
        all_before_terminal
        and (not buffered_batch_detected)
        and (not clock_regression_seen)
        and emit_spread_ok
        and first_delta_ok
        and p95_delta_ok
    )

    # 5. Zero hidden thinking leakage across every chunk
    leaks: list[str] = []
    for o in obs:
        for hit in contains_hidden_thought_marker(o.payload_text):
            if hit not in leaks:
                leaks.append(hit)
    if leaks:
        reasons.append(f'HIDDEN_THOUGHT_LEAKAGE: {leaks}')

    # 6. Anti-buffering HTTP headers when supplied
    headers_ok = True
    if response_headers is not None:
        norm_headers = {str(k).casefold(): str(v).casefold() for k, v in response_headers.items()}
        if norm_headers.get('x-accel-buffering') != 'no':
            headers_ok = False
            reasons.append('MISSING_X_ACCEL_BUFFERING_NO')
        cc = norm_headers.get('cache-control', '')
        if 'no-transform' not in cc:
            headers_ok = False
            reasons.append('MISSING_CACHE_CONTROL_NO_TRANSFORM')

    passed = len(reasons) == 0
    return SseZeroBufferingProbeResult(
        passed=passed,
        expected_chunks=cfg.expected_chunks,
        observed_chunks=observed_chunks,
        chunks_before_terminal=chunks_before_terminal,
        all_chunks_before_terminal=all_before_terminal,
        zero_buffering=zero_buffering,
        buffered_batch_detected=buffered_batch_detected,
        cursor_contiguous=cursor_contiguous,
        headers_ok=headers_ok,
        first_chunk_delta_ms=first_delta,
        proxy_delta_p50_ms=p50_delta,
        proxy_delta_p95_ms=p95_delta,
        proxy_delta_max_ms=max_delta,
        emit_spread_ms=emit_spread_ms,
        recv_spread_ms=recv_spread_ms,
        hidden_thought_leaks=tuple(leaks),
        failure_reasons=tuple(reasons),
    )


def run_sse_zero_buffering_probe(
    *,
    emit_and_deliver: Callable[[int, str], tuple[int, int, str]],
    terminal_deliver: Callable[[], tuple[int, int]],
    response_headers: Mapping[str, str] | None = None,
    config: SseZeroBufferingProbeConfig | None = None,
    chunk_text_factory: Callable[[int], str] | None = None,
) -> SseZeroBufferingProbeResult:
    """Execute a 20x250ms SSE zero-buffering probe via caller-supplied transport/proxy callback.

    `emit_and_deliver(seq, text) -> (server_emit_mono_ns, client_recv_mono_ns, received_text)`
    `terminal_deliver() -> (terminal_emit_mono_ns, terminal_recv_mono_ns)`
    """
    cfg = config or SseZeroBufferingProbeConfig()
    observations: list[SseChunkObservation] = []
    for seq in range(1, cfg.expected_chunks + 1):
        chunk_text = (
            chunk_text_factory(seq)
            if chunk_text_factory is not None
            else f'Verified low-risk guidance chunk {seq}/{cfg.expected_chunks}.'
        )
        emit_ns, recv_ns, wire_text = emit_and_deliver(seq, chunk_text)
        observations.append(
            SseChunkObservation(
                seq=seq,
                event_type='verified_block',
                server_emit_mono_ns=emit_ns,
                client_recv_mono_ns=recv_ns,
                payload_text=wire_text,
                byte_length=len(wire_text.encode('utf-8')),
            )
        )
    term_emit_ns, term_recv_ns = terminal_deliver()
    return evaluate_sse_zero_buffering_probe(
        observations,
        terminal_emit_mono_ns=term_emit_ns,
        terminal_recv_mono_ns=term_recv_ns,
        response_headers=response_headers,
        config=cfg,
    )
