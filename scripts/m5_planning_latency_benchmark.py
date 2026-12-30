#!/usr/bin/env python3
"""M5 Issue #2505 (承接 #2467 / #2632) — L0 Planning Latency Contract, Zero-Cost v4 Benchmark & Live JSONL L2 Scorer.

Provides two auditable, $0-cost modes:
  1. `--mode local-v4`:
     Runs >= 12 real multi-city / multi-day / bilingual (zh/en) / cross-city planning scenarios
     through the REAL local `DualTrackPlanner` + `V4ExecutionBridge` + `V4TurnEngine` +
     `TurnTelemetryTracker` (Tier 1 curated 100-city catalog + controlled-latency stub
     `AmapPoiLookupPort` under `InMemoryMeteringBudgetGate` for Tier 2, strictly $0 cost, zero
     network calls, zero legacy planning imports). Also executes explicit fault-injected `failed`,
     `timeout`, and `missing_metric` samples to prove L0 denominator preservation end-to-end.
  2. `--mode evaluate-jsonl --input <path>`:
     Evaluates post-deployment HK / Build 109 JSONL logs (either direct L0 telemetry JSONL or
     HK `/lio-log/lio-*.jsonl` `LIO_TIMING_ACCEPTED` + `LIO_TIMING` streams) against the L0
     planning latency contract and outputs an authoritative L2 `#32` verdict:
     `PASS` (exit 0) | `FAIL` (exit 1) | `INSUFFICIENT_SAMPLES` (exit 2).

L0 IRON RULES:
  - Measurement origin is strictly `accepted_at` (includes `queue_ms = picked_up_at - accepted_at`).
  - `first_progress_at` (`status`, `progress`, `lio_tool:`, `lio_progress.1:`) NEVER counts as
    `first_text_at` / `t_useful_ms`.
  - Every planning sample falls into exactly one of 4 buckets: `valid`, `failed`, `timeout`,
    `missing_metric`. Non-valid samples are NEVER silently dropped and NEVER zero-filled; they
    occupy the `+inf` tail of the complete-denominator distribution (`complete_denominator_quantile_ms`).
  - Historical 2026-12-08 `plan3` failure baseline (18,046 ms from pickup, +3,046 ms over 15s
    excluding queue) is permanently preserved in every report.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Iterable, Literal, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'
for extra in (
    str(ROOT),
    str(ROOT / 'scripts'),
    str(BACKEND),
    *(str(p) for p in sorted(BACKEND.iterdir()) if p.is_dir()),
):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from cj_api.lio_v4.execution_bridge import V4ExecutionBridge  # noqa: E402
from cj_api.lio_v4_planner import (  # noqa: E402
    AmapPoiLookupBatch,
    AmapPoiRecord,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    InMemoryMeteringBudgetGate,
    PaceProfile,
    SoftPreferences,
    TravelerSafetyConstraints,
    get_tier1_catalog,
)
from cj_api.lio_v4_telemetry import (  # noqa: E402
    NON_USEFUL_EVENT_KINDS,
    TurnTelemetryTracker,
    complete_denominator_quantile_ms,
    contains_hidden_thought_marker,
    is_progress_placeholder_text,
)
from cj_api.lio_v4_turns import (  # noqa: E402
    FocusLegInput,
    FocusRefsInput,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
)

# ---------------------------------------------------------------------------
# L0 Contract Constants & Permanent Historical Failure Baseline
# ---------------------------------------------------------------------------

CONTRACT_VERSION: str = 'M5-2505-planning-latency-L0.1'
TARGET_P95_MS: float = 15_000.0
V4_STRETCH_P50_MS: float = 3_000.0
V4_STRETCH_P95_MS: float = 5_000.0
MIN_VALID_SAMPLES_L2: int = 10

SampleBucket = Literal['valid', 'failed', 'timeout', 'missing_metric']
Verdict = Literal['PASS', 'FAIL', 'INSUFFICIENT_SAMPLES', 'SYNTHETIC_NOT_L2']
EvidenceTier = Literal['L2', 'local_synthetic']
_SYNTHETIC_SOURCE_FORMATS: frozenset[str] = frozenset({'local_v4', 'local_v4_fault', 'synthetic'})

SAMPLE_BUCKETS: tuple[SampleBucket, ...] = ('valid', 'failed', 'timeout', 'missing_metric')

L0_EVENT_CONTRACT: dict[str, dict[str, Any]] = {
    'accepted_at': {
        'role': 'clock_origin',
        'description': 'Request accepted at API boundary (`accept_mono_ns` / `LIO_TIMING_ACCEPTED`). t = 0 ms.',
    },
    'picked_up_at': {
        'role': 'queue_end',
        'derived_metric': 'queue_ms = picked_up_at - accepted_at',
        'description': 'Worker / planner dequeues turn (`picked_up_mono_ns` / `LIO_TIMING.picked_up_ms`).',
    },
    'first_progress_at': {
        'role': 'non_text_progress',
        'counts_as_first_text': False,
        'derived_metric': 'first_progress_ms = first_progress_at - accepted_at',
        'description': 'First progress/status frame (`status`, `progress`, `lio_tool:`, `lio_progress.1:`). Explicitly EXCLUDED from first_text / t_useful_ms.',
    },
    'first_text_at': {
        'role': 'primary_sla_milestone',
        'counts_as_first_text': True,
        'derived_metric': 't_useful_ms = first_text_at - accepted_at (includes queue_ms)',
        'sla_gate': 'complete-denominator p95 <= 15,000 ms across n >= 10 consecutive valid planning samples',
        'description': 'First verified, non-tombstone, non-placeholder useful traveler planning output (`verified_block` / Tier 1 verified skeleton).',
    },
    'completed_at': {
        'role': 'terminal',
        'derived_metric': 'complete_ms = completed_at - accepted_at',
        'description': 'Terminal event (`end` / `stop` / `completed` / `failed` / `timeout`).',
    },
}

HISTORICAL_BASELINE_2026_12_08: dict[str, Any] = {
    'date': '2026-12-08',
    'release_step': 'S16 (Build 61 legacy non-streaming intake pipeline)',
    'sample_id': 'plan3',
    'sample_count': 1,
    'intent_category': 'planning',
    'clock_origin': 'picked_up_at (excludes queue_ms; NOTIFY disabled)',
    'intake_skipped': False,
    'queue_ms': None,
    'first_progress_ms': 18_046.0,
    'first_text_ms': 18_046.0,
    'complete_ms': 18_099.0,
    'target_p95_ms': TARGET_P95_MS,
    'delta_vs_15s_ms': 3_046.0,
    'verdict': 'FAIL',
    'note': 'From pickup only (true accepted_at -> first_text_at was even higher due to disabled NOTIFY queue wait).',
    'root_cause': (
        'Non-streaming intake model call blocked planning execution; no pre-planning progress frame '
        'was emitted, so first_progress_ms == first_text_ms == 18,046 ms (+3,046 ms over 15s target).'
    ),
    'consult_control_2026_12_07': {
        'date': '2026-12-07',
        'batch': 'idle5b',
        'intent_category': 'consult',
        'sample_count': 5,
        'clock_origin': 'accepted_at (includes queue_ms)',
        'first_text_p50_ms': 8_100.0,
        'first_text_p95_ms': 10_300.0,
    },
}

# Patterns matching HK `/lio-log` and `cj_agent.run_timing` lines (strict token boundaries)
_LIO_ACCEPTED_RE = re.compile(
    r'LIO_TIMING_ACCEPTED\s+message_key=(?P<key>[0-9a-f]{12,64})\s+accepted_ms=(?P<accepted>\d+)(?=\s|$)'
)
_LIO_RUN_RE = re.compile(
    r'LIO_TIMING\s+message_key=(?P<key>[0-9a-f]{12,64})\s+run_id=(?P<run>\S+)\s+'
    r'picked_up_ms=(?P<picked>\d+)\s+started_ms=(?P<started>\d+|-)\s+'
    r'first_progress_ms=(?P<first_progress>\d+|-)\s+first_text_ms=(?P<first_text>\d+|-)\s+'
    r'terminal_ms=(?P<terminal>\d+|-)\s+terminal=(?P<terminal_kind>\S+)\s+status=(?P<status>\S+)(?=\s|$)'
)
_RAW_LIO_TIMING_MARKER_RE = re.compile(r'(?:^|\s)LIO_TIMING(?:_ACCEPTED)?(?=\s|$)')

_NON_PLANNING_INTENTS: frozenset[str] = frozenset({
    'consult', 'idle', 'help', 'clarify', 'smalltalk', 'qa', 'info', 'identity', 'capability',
})
_TIMEOUT_TOKENS: frozenset[str] = frozenset({
    'timeout', 'timed_out', 'deadline_exceeded', 'tool_timeout', 'upstream_timeout', 'gateway_timeout',
})
_FAILED_STATUS_TOKENS: frozenset[str] = frozenset({
    'failed', 'error', 'exception', 'stopped', 'verification_failed', 'fail_closed', 'cancelled', 'canceled',
    'context_invalid', 'budget_denied', 'dispatch_blocked', 'supplier_error', 'aborted',
})
_OK_STATUS_TOKENS: frozenset[str] = frozenset({
    'completed', 'verified', 'ok', 'success', 'succeeded', 'done', 'end',
})
_ACCEPTED_CLOCK_ORIGINS: frozenset[str] = frozenset({
    'accepted_at', 'accepted', 'accepted_ms', 'accept_mono_ns',
})
_PICKED_UP_CLOCK_ORIGINS: frozenset[str] = frozenset({
    'picked_up_at', 'picked_up', 'picked_up_ms',
})
_NON_USEFUL_EFFECT_PREFIXES: tuple[str, ...] = ('lio_progress.1:', 'lio_tool:')


# ---------------------------------------------------------------------------
# Normalized L0 Planning Latency Sample & Evaluation Structures
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NormalizedLatencySample:
    """Single planning sample normalized & classified strictly under the L0 contract."""
    sample_id: str
    bucket: SampleBucket
    bucket_reason: str
    intent: str
    track: str
    locale: str
    region: str
    queue_ms: float | None
    first_progress_ms: float | None
    t_useful_ms: float | None
    complete_ms: float | None
    status: str
    error_code: str | None = None
    verified_block_count: int = 0
    real_cpu_ms: float | None = None
    simulated_queue_ms: float | None = None
    simulated_stub_ms: float | None = None
    source_format: str = 'l0_jsonl'
    raw_meta: Mapping[str, Any] = field(default_factory=dict)

    def to_jsonl_record(self) -> dict[str, Any]:
        """Serialize to canonical L0 JSONL schema suitable for `--mode evaluate-jsonl` round-trips."""
        is_synthetic = (
            self.source_format in _SYNTHETIC_SOURCE_FORMATS
            or self.simulated_queue_ms is not None
            or self.simulated_stub_ms is not None
            or bool(self.raw_meta.get('synthetic'))
        )
        return {
            'contract_version': CONTRACT_VERSION,
            'sample_id': self.sample_id,
            'intent_category': 'planning',
            'intent': self.intent,
            'track': self.track,
            'locale': self.locale,
            'region': self.region,
            'clock_origin': 'accepted_at',
            'queue_ms': round(self.queue_ms, 3) if self.queue_ms is not None else None,
            'first_progress_ms': round(self.first_progress_ms, 3) if self.first_progress_ms is not None else None,
            't_useful_ms': round(self.t_useful_ms, 3) if self.t_useful_ms is not None else None,
            'first_text_ms': round(self.t_useful_ms, 3) if self.t_useful_ms is not None else None,
            'complete_ms': round(self.complete_ms, 3) if self.complete_ms is not None else None,
            'status': self.status,
            'error_code': self.error_code,
            'verified': self.bucket == 'valid',
            'has_useful_output': self.bucket == 'valid' and self.t_useful_ms is not None,
            'verified_block_count': self.verified_block_count,
            'bucket': self.bucket,
            'bucket_reason': self.bucket_reason,
            'real_cpu_ms': round(self.real_cpu_ms, 3) if self.real_cpu_ms is not None else None,
            'simulated_queue_ms': round(self.simulated_queue_ms, 3) if self.simulated_queue_ms is not None else None,
            'simulated_stub_ms': round(self.simulated_stub_ms, 3) if self.simulated_stub_ms is not None else None,
            'source_format': self.source_format,
            'synthetic': is_synthetic,
        }


# ---------------------------------------------------------------------------
# Parsing & Strict L0 Classification (Zero Silent Drops, Zero Zero-Fills)
# ---------------------------------------------------------------------------

def _as_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str):
        s = val.strip()
        if not s or s == '-':
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    return None


def _parse_timestamp_ms(val: Any) -> float | None:
    """Parse an epoch-ms number or ISO-8601 timestamp into milliseconds."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip()
        if not s or s == '-':
            return None
        # Numeric string first
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            pass
        # ISO-8601 timestamp
        try:
            iso = s[:-1] + '+00:00' if s.endswith('Z') else s
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp() * 1000.0
        except ValueError:
            return None
    return None


def _delta_from_pair(start_val: Any, end_val: Any, *, ns: bool = False) -> float | None:
    if ns:
        s = _as_finite_float(start_val)
        e = _as_finite_float(end_val)
        if s is None or e is None:
            return None
        return (e - s) / 1_000_000.0
    s_ms = _parse_timestamp_ms(start_val)
    e_ms = _parse_timestamp_ms(end_val)
    if s_ms is None or e_ms is None:
        return None
    return e_ms - s_ms


def _is_non_planning_record(obj: Mapping[str, Any]) -> bool:
    for key in ('intent_category', 'intent', 'category', 'task_type'):
        val = obj.get(key)
        if isinstance(val, str) and val.strip().casefold() in _NON_PLANNING_INTENTS:
            return True
    return False


def _looks_like_timeout(status: str, terminal: str, error_code: str | None, timed_out_flag: Any) -> bool:
    if timed_out_flag is True:
        return True
    for tok in (status, terminal, error_code or ''):
        low = tok.strip().casefold()
        if not low:
            continue
        if low in _TIMEOUT_TOKENS or 'timeout' in low or 'deadline_exceeded' in low:
            return True
    return False


def _looks_like_failed(
    status: str,
    terminal: str,
    error_code: str | None,
    verified_flag: Any,
) -> bool:
    if verified_flag is False:
        return True
    if error_code and str(error_code).strip():
        return True
    for tok in (status, terminal):
        low = tok.strip().casefold()
        if low in _FAILED_STATUS_TOKENS:
            return True
    return False


def classify_l0_record(
    obj: Mapping[str, Any],
    *,
    default_id: str,
    source_format: str = 'l0_jsonl',
) -> NormalizedLatencySample | None:
    """Classify one parsed JSON record into `valid` / `failed` / `timeout` / `missing_metric`.

    Returns `None` ONLY when the record explicitly declares a non-planning intent (e.g. `consult`).
    NEVER silently drops planning failures, timeouts, or missing metrics, and NEVER promotes
    `first_progress` or placeholder text to `first_text` / `t_useful_ms`.
    """
    if _is_non_planning_record(obj):
        return None

    sample_id = str(
        obj.get('sample_id')
        or obj.get('request_id')
        or obj.get('turn_id')
        or obj.get('run_id')
        or obj.get('message_key')
        or default_id
    )
    explicit_request_id = str(obj['request_id']).strip() if obj.get('request_id') else None
    has_explicit_id = any(
        bool(obj.get(k)) for k in ('sample_id', 'request_id', 'turn_id', 'run_id', 'message_key')
    )
    identity_meta: dict[str, Any] = {'has_explicit_id': has_explicit_id}
    if explicit_request_id:
        identity_meta['request_id'] = explicit_request_id

    # Codex S06: preserve synthetic / local-stub provenance markers so offline JSONL can NEVER masquerade as L2!
    sim_queue_ms = _as_finite_float(obj.get('simulated_queue_ms'))
    sim_stub_ms = _as_finite_float(obj.get('simulated_stub_ms'))
    real_cpu_ms = _as_finite_float(obj.get('real_cpu_ms'))
    declared_source_format = str(obj.get('source_format') or '').strip().casefold()
    explicit_synthetic = obj.get('synthetic') is True
    effective_source_format = source_format
    if declared_source_format in _SYNTHETIC_SOURCE_FORMATS:
        effective_source_format = declared_source_format
    elif explicit_synthetic or sim_queue_ms is not None or sim_stub_ms is not None:
        effective_source_format = 'synthetic'
    if explicit_synthetic or effective_source_format in _SYNTHETIC_SOURCE_FORMATS:
        identity_meta['synthetic'] = True
    source_format = effective_source_format

    intent = str(obj.get('intent') or obj.get('intent_category') or 'planning').strip().casefold()
    track = str(obj.get('track') or 'unknown').strip().casefold()
    locale = str(obj.get('locale') or 'unknown').strip().casefold()
    region = str(obj.get('region') or 'unknown').strip().casefold()
    status = str(obj.get('status') or obj.get('outcome') or '').strip().casefold()
    terminal = str(obj.get('terminal') or '').strip().casefold()
    error_code = str(obj['error_code']).strip() if obj.get('error_code') else None
    verified_flag = obj.get('verified')
    has_useful_flag = obj.get('has_useful_output')
    timed_out_flag = obj.get('timed_out')
    verified_block_count = int(obj['verified_block_count']) if isinstance(obj.get('verified_block_count'), int) else 0

    # Check explicit missing accepted_at anchor or unsupported clock_origin
    accepted_keys = ('accepted_at', 'accepted_ms', 'accept_mono_ns', 'accepted_mono_ns')
    has_any_accepted_key = any(k in obj for k in accepted_keys)
    accepted_missing = has_any_accepted_key and all(
        _parse_timestamp_ms(obj.get(k)) is None for k in accepted_keys if k in obj
    )
    if obj.get('accepted_at_missing') is True:
        accepted_missing = True

    raw_clock_origin = obj.get('clock_origin')
    clock_origin = (
        str(raw_clock_origin).strip().casefold()
        if raw_clock_origin is not None and str(raw_clock_origin).strip()
        else 'accepted_at'
    )
    clock_origin_unsupported = (
        clock_origin not in _ACCEPTED_CLOCK_ORIGINS
        and clock_origin not in _PICKED_UP_CLOCK_ORIGINS
    )
    is_pickup_origin = clock_origin in _PICKED_UP_CLOCK_ORIGINS

    # Resolve queue_ms (accepted_at -> picked_up_at)
    queue_ms = _as_finite_float(obj.get('queue_ms'))
    if queue_ms is None:
        queue_ms = _as_finite_float(obj.get('queue_wait_ms'))
    if queue_ms is None and ('accept_mono_ns' in obj or 'accepted_mono_ns' in obj) and 'picked_up_mono_ns' in obj:
        acc_ns = obj.get('accept_mono_ns', obj.get('accepted_mono_ns'))
        queue_ms = _delta_from_pair(acc_ns, obj.get('picked_up_mono_ns'), ns=True)
    if queue_ms is None and ('accepted_at' in obj or 'accepted_ms' in obj) and ('picked_up_at' in obj or 'picked_up_ms' in obj):
        acc_t = obj.get('accepted_at', obj.get('accepted_ms'))
        pk_t = obj.get('picked_up_at', obj.get('picked_up_ms'))
        queue_ms = _delta_from_pair(acc_t, pk_t, ns=False)

    negative_relative_reason: str | None = None

    # Resolve first_progress_ms (NEVER promoted to first_text / t_useful_ms!)
    fp_from_direct_duration = False
    first_progress_ms = _as_finite_float(obj.get('t_first_progress_ms'))
    if first_progress_ms is None:
        first_progress_ms = _as_finite_float(obj.get('first_progress_ms'))
    if first_progress_ms is not None:
        fp_from_direct_duration = True
    if first_progress_ms is None and ('accepted_at' in obj or 'accepted_ms' in obj) and 'first_progress_at' in obj:
        first_progress_ms = _delta_from_pair(obj.get('accepted_at', obj.get('accepted_ms')), obj.get('first_progress_at'))
    if first_progress_ms is None and 'first_progress_from_pickup_ms' in obj:
        fp_pickup = _as_finite_float(obj.get('first_progress_from_pickup_ms'))
        if fp_pickup is not None:
            if fp_pickup < 0:
                negative_relative_reason = f'NEGATIVE_FIRST_PROGRESS_FROM_PICKUP:{fp_pickup:.3f}'
            elif queue_ms is not None and queue_ms >= 0:
                first_progress_ms = queue_ms + fp_pickup

    # Resolve t_useful_ms / first_text_ms strictly from accepted_at (including queue_ms)
    ft_from_direct_duration = False
    t_useful_ms = _as_finite_float(obj.get('t_useful_ms'))
    if t_useful_ms is None:
        t_useful_ms = _as_finite_float(obj.get('first_text_ms'))
    if t_useful_ms is None:
        t_useful_ms = _as_finite_float(obj.get('t_text_ms'))
    if t_useful_ms is not None:
        ft_from_direct_duration = True
    if t_useful_ms is None and ('accepted_at' in obj or 'accepted_ms' in obj) and 'first_text_at' in obj:
        t_useful_ms = _delta_from_pair(obj.get('accepted_at', obj.get('accepted_ms')), obj.get('first_text_at'))
    if t_useful_ms is None and ('accept_mono_ns' in obj or 'accepted_mono_ns' in obj) and 'first_text_mono_ns' in obj:
        acc_ns = obj.get('accept_mono_ns', obj.get('accepted_mono_ns'))
        t_useful_ms = _delta_from_pair(acc_ns, obj.get('first_text_mono_ns'), ns=True)
    if t_useful_ms is None and 'first_text_from_pickup_ms' in obj:
        ft_pickup = _as_finite_float(obj.get('first_text_from_pickup_ms'))
        if ft_pickup is not None:
            if ft_pickup < 0:
                negative_relative_reason = negative_relative_reason or f'NEGATIVE_FIRST_TEXT_FROM_PICKUP:{ft_pickup:.3f}'
            elif queue_ms is not None and queue_ms >= 0:
                t_useful_ms = queue_ms + ft_pickup
            else:
                accepted_missing = True

    # Resolve complete_ms
    comp_from_direct_duration = False
    complete_ms = _as_finite_float(obj.get('t_complete_ms'))
    if complete_ms is None:
        complete_ms = _as_finite_float(obj.get('complete_ms'))
    if complete_ms is None:
        complete_ms = _as_finite_float(obj.get('terminal_ms'))
    if complete_ms is not None:
        comp_from_direct_duration = True
    if complete_ms is None and ('accepted_at' in obj or 'accepted_ms' in obj) and 'completed_at' in obj:
        complete_ms = _delta_from_pair(obj.get('accepted_at', obj.get('accepted_ms')), obj.get('completed_at'))
    if complete_ms is None and 'complete_from_pickup_ms' in obj:
        c_pickup = _as_finite_float(obj.get('complete_from_pickup_ms'))
        if c_pickup is not None:
            if c_pickup < 0:
                negative_relative_reason = negative_relative_reason or f'NEGATIVE_COMPLETE_FROM_PICKUP:{c_pickup:.3f}'
            elif queue_ms is not None and queue_ms >= 0:
                complete_ms = queue_ms + c_pickup

    # Symmetric queue_ms rebase when clock_origin is explicitly `picked_up*` (P2-2)
    if is_pickup_origin:
        if queue_ms is not None and queue_ms >= 0:
            if fp_from_direct_duration and first_progress_ms is not None:
                if first_progress_ms < 0:
                    negative_relative_reason = negative_relative_reason or f'NEGATIVE_FIRST_PROGRESS_FROM_PICKUP:{first_progress_ms:.3f}'
                else:
                    first_progress_ms = queue_ms + first_progress_ms
            if ft_from_direct_duration and t_useful_ms is not None:
                if t_useful_ms < 0:
                    negative_relative_reason = negative_relative_reason or f'NEGATIVE_FIRST_TEXT_FROM_PICKUP:{t_useful_ms:.3f}'
                else:
                    t_useful_ms = queue_ms + t_useful_ms
            if comp_from_direct_duration and complete_ms is not None:
                if complete_ms < 0:
                    negative_relative_reason = negative_relative_reason or f'NEGATIVE_COMPLETE_FROM_PICKUP:{complete_ms:.3f}'
                else:
                    complete_ms = queue_ms + complete_ms
        elif queue_ms is None:
            accepted_missing = True

    # 1. Explicit timeout takes precedence over generic failure/missing
    if _looks_like_timeout(status, terminal, error_code, timed_out_flag):
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='timeout',
            bucket_reason=f'TIMEOUT_OUTCOME:{error_code or status or terminal or "timed_out"}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms if (queue_ms is not None and queue_ms >= 0) else None,
            first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'timeout',
            error_code=error_code or 'TIMEOUT',
            verified_block_count=0,
            source_format=source_format,
            raw_meta=identity_meta,
        )

    # 2. Explicit failure / error / fail-closed stop
    if _looks_like_failed(status, terminal, error_code, verified_flag):
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='failed',
            bucket_reason=f'FAILED_OUTCOME:{error_code or status or terminal or "verified_false"}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms if (queue_ms is not None and queue_ms >= 0) else None,
            first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'failed',
            error_code=error_code or 'FAILED',
            verified_block_count=0,
            source_format=source_format,
            raw_meta=identity_meta,
        )

    # 3. Validate anti-pollution, clock_origin allowlist & strict L0 monotonic order
    ft_kind = str(obj.get('first_text_event_kind') or obj.get('first_text_source') or '').strip().casefold()
    has_ft_preview_key = 'first_text_preview' in obj and obj.get('first_text_preview') is not None
    ft_preview = obj.get('first_text_preview')
    if ft_kind and (ft_kind in NON_USEFUL_EVENT_KINDS or ft_kind.startswith(_NON_USEFUL_EFFECT_PREFIXES)):
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'NON_USEFUL_EVENT_COUNTED_AS_FIRST_TEXT:{ft_kind}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms if (queue_ms is not None and queue_ms >= 0) else None,
            first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'unknown',
            error_code='PROGRESS_MISCOUNTED_AS_FIRST_TEXT',
            verified_block_count=0,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if has_ft_preview_key:
        if not isinstance(ft_preview, str) or not ft_preview.strip():
            return NormalizedLatencySample(
                sample_id=sample_id,
                bucket='missing_metric',
                bucket_reason='EMPTY_FIRST_TEXT_PREVIEW',
                intent=intent,
                track=track,
                locale=locale,
                region=region,
                queue_ms=queue_ms if (queue_ms is not None and queue_ms >= 0) else None,
                first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
                t_useful_ms=None,
                complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
                status=status or 'unknown',
                error_code='EMPTY_FIRST_TEXT_PREVIEW',
                verified_block_count=0,
                source_format=source_format,
                raw_meta=identity_meta,
            )
        preview_cf = ft_preview.strip().casefold()
        if (
            preview_cf.startswith(_NON_USEFUL_EFFECT_PREFIXES)
            or is_progress_placeholder_text(ft_preview)
            or bool(contains_hidden_thought_marker(ft_preview))
        ):
            return NormalizedLatencySample(
                sample_id=sample_id,
                bucket='missing_metric',
                bucket_reason='PLACEHOLDER_OR_PROGRESS_OR_HIDDEN_THOUGHT_AS_FIRST_TEXT',
                intent=intent,
                track=track,
                locale=locale,
                region=region,
                queue_ms=queue_ms if (queue_ms is not None and queue_ms >= 0) else None,
                first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
                t_useful_ms=None,
                complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
                status=status or 'unknown',
                error_code='PLACEHOLDER_NOT_USEFUL_TEXT',
                verified_block_count=0,
                source_format=source_format,
                raw_meta=identity_meta,
            )
    if clock_origin_unsupported:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'UNSUPPORTED_CLOCK_ORIGIN:{clock_origin}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=None,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='UNSUPPORTED_CLOCK_ORIGIN',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if accepted_missing:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason='MISSING_ACCEPTED_AT_ORIGIN',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=None,
            first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'unknown',
            error_code='MISSING_ACCEPTED_AT',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if queue_ms is not None and queue_ms < 0:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'NEGATIVE_QUEUE_MS:{queue_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=None,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='NEGATIVE_QUEUE_CLOCK_SKEW',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if negative_relative_reason is not None:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=negative_relative_reason,
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if first_progress_ms is not None and first_progress_ms < 0:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'NEGATIVE_FIRST_PROGRESS_MS:{first_progress_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if queue_ms is not None and first_progress_ms is not None and first_progress_ms + 1e-6 < queue_ms:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'FIRST_PROGRESS_BEFORE_PICKUP:{first_progress_ms:.3f}<{queue_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if has_useful_flag is False or t_useful_ms is None or t_useful_ms < 0:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason='MISSING_OR_NEGATIVE_FIRST_TEXT_MS',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms if (first_progress_ms is not None and first_progress_ms >= 0) else None,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'unknown',
            error_code='MISSING_FIRST_TEXT_MS',
            verified_block_count=0,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if queue_ms is not None and t_useful_ms + 1e-6 < queue_ms:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'FIRST_TEXT_BEFORE_PICKUP:{t_useful_ms:.3f}<{queue_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=complete_ms if (complete_ms is not None and complete_ms >= 0) else None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if complete_ms is not None and complete_ms < 0:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'NEGATIVE_COMPLETE_MS:{complete_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if complete_ms is not None and complete_ms + 1e-6 < t_useful_ms:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'COMPLETE_BEFORE_FIRST_TEXT:{complete_ms:.3f}<{t_useful_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if complete_ms is not None and first_progress_ms is not None and complete_ms + 1e-6 < first_progress_ms:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'COMPLETE_BEFORE_FIRST_PROGRESS:{complete_ms:.3f}<{first_progress_ms:.3f}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=None,
            status=status or 'unknown',
            error_code='MONOTONIC_ORDER_VIOLATION',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if status and status not in _OK_STATUS_TOKENS:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'UNRECOGNIZED_STATUS:{status}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=complete_ms,
            status=status,
            error_code='UNRECOGNIZED_STATUS',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )
    if terminal and terminal != '-' and terminal not in _OK_STATUS_TOKENS:
        return NormalizedLatencySample(
            sample_id=sample_id,
            bucket='missing_metric',
            bucket_reason=f'UNRECOGNIZED_TERMINAL:{terminal}',
            intent=intent,
            track=track,
            locale=locale,
            region=region,
            queue_ms=queue_ms,
            first_progress_ms=first_progress_ms,
            t_useful_ms=None,
            complete_ms=complete_ms,
            status=status or terminal,
            error_code='UNRECOGNIZED_TERMINAL',
            verified_block_count=verified_block_count,
            source_format=source_format,
            raw_meta=identity_meta,
        )

    return NormalizedLatencySample(
        sample_id=sample_id,
        bucket='valid',
        bucket_reason='VALID_WITHIN_15S' if t_useful_ms <= TARGET_P95_MS else 'VALID_OVER_15S',
        intent=intent,
        track=track,
        locale=locale,
        region=region,
        queue_ms=queue_ms,
        first_progress_ms=first_progress_ms,
        t_useful_ms=t_useful_ms,
        complete_ms=complete_ms,
        status=status or 'completed',
        error_code=None,
        verified_block_count=max(1, verified_block_count),
        real_cpu_ms=real_cpu_ms,
        simulated_queue_ms=sim_queue_ms,
        simulated_stub_ms=sim_stub_ms,
        source_format=source_format,
        raw_meta=identity_meta,
    )


@dataclass(frozen=True)
class ParsedJsonlBatch:
    samples: list[NormalizedLatencySample]
    excluded_non_planning: int
    ignored_non_timing: int
    duplicate_lines_deduped: int


def _sample_equivalence_signature(sample: NormalizedLatencySample) -> tuple[Any, ...]:
    """Canonical signature for idempotent deduplication vs conflicting duplicate detection."""
    return (
        sample.bucket,
        sample.bucket_reason,
        sample.intent,
        sample.track,
        sample.locale,
        sample.region,
        _round_or_none(sample.queue_ms),
        _round_or_none(sample.first_progress_ms),
        _round_or_none(sample.t_useful_ms),
        _round_or_none(sample.complete_ms),
        sample.status,
        sample.error_code,
        sample.verified_block_count,
    )


def _dedup_and_flag_conflicts(
    raw_samples: Sequence[NormalizedLatencySample],
) -> tuple[list[NormalizedLatencySample], int]:
    """Idempotently deduplicate identical samples while failing closed on conflicting duplicates.

    - Exact duplicates with the same explicit `sample_id` / `request_id` / `(message_key, run_id)`
      collapse to 1 record (`duplicate_lines_deduped += 1`), preventing sample-count inflation.
    - Conflicting duplicates with the same identity collapse into a single `missing_metric` sample
      (`CONFLICTING_DUPLICATE_SAMPLE`) so tampered/divergent replays stay in the `+inf` tail.
    """
    deduped: list[NormalizedLatencySample] = []
    signatures: list[tuple[Any, ...]] = []
    index_by_key: dict[str, int] = {}
    dedup_count = 0

    for sample in raw_samples:
        has_explicit = bool(sample.raw_meta.get('has_explicit_id', True))
        req_id = sample.raw_meta.get('request_id')
        keys: list[str] = []
        if has_explicit:
            keys.append(f'id:{sample.sample_id}')
        if isinstance(req_id, str) and req_id:
            keys.append(f'req:{req_id}')

        matched_indices = {index_by_key[k] for k in keys if k in index_by_key}
        if not matched_indices:
            pos = len(deduped)
            deduped.append(sample)
            signatures.append(_sample_equivalence_signature(sample))
            for k in keys:
                index_by_key[k] = pos
            continue

        dedup_count += 1
        sig = _sample_equivalence_signature(sample)
        # If multiple keys map to different prior entries, or metrics/status differ -> conflict!
        primary_pos = min(matched_indices)
        is_conflict = (len(matched_indices) > 1) or (signatures[primary_pos] != sig)
        if deduped[primary_pos].bucket_reason == 'CONFLICTING_DUPLICATE_SAMPLE' or is_conflict:
            conflict_sample = NormalizedLatencySample(
                sample_id=deduped[primary_pos].sample_id,
                bucket='missing_metric',
                bucket_reason='CONFLICTING_DUPLICATE_SAMPLE',
                intent=deduped[primary_pos].intent,
                track=deduped[primary_pos].track,
                locale=deduped[primary_pos].locale,
                region=deduped[primary_pos].region,
                queue_ms=None,
                first_progress_ms=None,
                t_useful_ms=None,
                complete_ms=None,
                status='conflict',
                error_code='CONFLICTING_DUPLICATE_SAMPLE',
                verified_block_count=0,
                source_format=deduped[primary_pos].source_format,
                raw_meta=deduped[primary_pos].raw_meta,
            )
            for pos in matched_indices:
                deduped[pos] = conflict_sample
                signatures[pos] = _sample_equivalence_signature(conflict_sample)
        for k in keys:
            index_by_key.setdefault(k, primary_pos)

    return deduped, dedup_count


def _record_accepted_min(accepted_by_key: dict[str, int], key: str, accepted_ms: int) -> None:
    """Keep the earliest acceptance timestamp when out-of-order/retried `LIO_TIMING_ACCEPTED` lines arrive."""
    prev = accepted_by_key.get(key)
    accepted_by_key[key] = accepted_ms if prev is None else min(prev, accepted_ms)


def _malformed_lio_timing_sample(line_no: int) -> NormalizedLatencySample:
    return NormalizedLatencySample(
        sample_id=f'malformed_lio_timing:line_{line_no}',
        bucket='missing_metric',
        bucket_reason='MALFORMED_LIO_TIMING_LINE',
        intent='planning',
        track='hk_lio_timing',
        locale='unknown',
        region='hk',
        queue_ms=None,
        first_progress_ms=None,
        t_useful_ms=None,
        complete_ms=None,
        status='parse_error',
        error_code='MALFORMED_LIO_TIMING_LINE',
        source_format='hk_lio_log',
        raw_meta={'has_explicit_id': False},
    )


def _check_hk_run_monotonic_offsets(
    started_rel: float | None,
    fp_rel: float | None,
    ft_rel: float | None,
    term_rel: float | None,
) -> str | None:
    """Verify `started_ms <= first_progress_ms <= first_text_ms <= terminal_ms` across present HK offsets."""
    ordered_pairs = (
        ('started_ms', started_rel),
        ('first_progress_ms', fp_rel),
        ('first_text_ms', ft_rel),
        ('terminal_ms', term_rel),
    )
    prev_name: str | None = None
    prev_val: float | None = None
    for name, val in ordered_pairs:
        if val is None:
            continue
        if val < 0:
            return f'HK_NEGATIVE_OFFSET:{name}={val:.3f}'
        if prev_val is not None and val + 1e-6 < prev_val:
            return f'HK_MONOTONIC_ORDER_VIOLATION:{prev_name}({prev_val:.3f})>{name}({val:.3f})'
        prev_name, prev_val = name, val
    return None


def parse_jsonl_lines_detailed(lines: Iterable[str]) -> ParsedJsonlBatch:
    """Parse L0 JSONL samples AND/OR HK `/lio-log` (`LIO_TIMING_ACCEPTED` + `LIO_TIMING`) lines.

    Enforces:
    - Earliest `min` acceptance timestamp for out-of-order `LIO_TIMING_ACCEPTED` lines (P1-3);
    - Malformed/truncated/negative-offset `LIO_TIMING*` lines recorded as `missing_metric` (P1-4);
    - Orphan `LIO_TIMING_ACCEPTED` (never matched by a worker run) recorded as `missing_metric` (P1-1);
    - Chronological sorting of HK runs + orphans before consecutive-valid counting (P1-3);
    - Idempotent dedup + fail-closed conflict detection on duplicate IDs (P1-2).
    """
    direct_samples: list[NormalizedLatencySample] = []
    accepted_by_key: dict[str, int] = {}
    lio_runs: list[dict[str, str]] = []
    excluded_non_planning = 0
    ignored_non_timing = 0

    for line_no, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text:
            continue

        # Direct raw LIO_TIMING* line support
        if not text.startswith('{'):
            acc_m = _LIO_ACCEPTED_RE.search(text)
            if acc_m:
                _record_accepted_min(accepted_by_key, acc_m.group('key'), int(acc_m.group('accepted')))
                continue
            run_m = _LIO_RUN_RE.search(text)
            if run_m:
                lio_runs.append(run_m.groupdict())
                continue
            if _RAW_LIO_TIMING_MARKER_RE.search(text):
                direct_samples.append(_malformed_lio_timing_sample(line_no))
                continue

        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            direct_samples.append(
                NormalizedLatencySample(
                    sample_id=f'line_{line_no}',
                    bucket='missing_metric',
                    bucket_reason='MALFORMED_JSON_LINE',
                    intent='planning',
                    track='unknown',
                    locale='unknown',
                    region='unknown',
                    queue_ms=None,
                    first_progress_ms=None,
                    t_useful_ms=None,
                    complete_ms=None,
                    status='parse_error',
                    error_code='MALFORMED_JSON_LINE',
                    source_format='malformed',
                    raw_meta={'has_explicit_id': False},
                )
            )
            continue

        if not isinstance(obj, dict):
            direct_samples.append(
                NormalizedLatencySample(
                    sample_id=f'line_{line_no}',
                    bucket='missing_metric',
                    bucket_reason='NON_OBJECT_JSON_LINE',
                    intent='planning',
                    track='unknown',
                    locale='unknown',
                    region='unknown',
                    queue_ms=None,
                    first_progress_ms=None,
                    t_useful_ms=None,
                    complete_ms=None,
                    status='parse_error',
                    error_code='NON_OBJECT_JSON_LINE',
                    source_format='malformed',
                    raw_meta={'has_explicit_id': False},
                )
            )
            continue

        # HK `/lio-log` wrapper (`version == 'G2C-HK-lio-log.1'`)
        if obj.get('version') == 'G2C-HK-lio-log.1' and isinstance(obj.get('line'), str):
            inner = obj['line'].strip()
            first_tok = inner.split(None, 1)[0] if inner else ''
            if first_tok == 'LIO_TIMING_ACCEPTED':
                m_acc = _LIO_ACCEPTED_RE.fullmatch(inner)
                if m_acc:
                    _record_accepted_min(accepted_by_key, m_acc.group('key'), int(m_acc.group('accepted')))
                else:
                    direct_samples.append(_malformed_lio_timing_sample(line_no))
                continue
            if first_tok == 'LIO_TIMING':
                m_run = _LIO_RUN_RE.fullmatch(inner)
                if m_run:
                    lio_runs.append(m_run.groupdict())
                else:
                    direct_samples.append(_malformed_lio_timing_sample(line_no))
                continue
            ignored_non_timing += 1
            continue

        classified = classify_l0_record(obj, default_id=f'line_{line_no}', source_format='l0_jsonl')
        if classified is None:
            excluded_non_planning += 1
        else:
            direct_samples.append(classified)

    # Join HK `LIO_TIMING` runs with `LIO_TIMING_ACCEPTED`, sort stably chronologically, and include orphan accepts!
    hk_sortable: list[tuple[tuple[int, int, str], NormalizedLatencySample]] = []
    matched_accepted_keys: set[str] = set()

    for idx, run in enumerate(lio_runs, start=1):
        key = run['key']
        run_id = run['run']
        sample_id = f'lio_timing:{key}:{run_id}'
        status_str = run['status'].strip().casefold()
        term_kind = run['terminal_kind'].strip().casefold()
        picked_ms = int(run['picked'])
        acc_ms = accepted_by_key.get(key)
        sort_key = (acc_ms if acc_ms is not None else picked_ms, picked_ms, run_id)

        started_rel = None if run['started'] == '-' else float(int(run['started']))
        fp_rel = None if run['first_progress'] == '-' else float(int(run['first_progress']))
        ft_rel = None if run['first_text'] == '-' else float(int(run['first_text']))
        term_rel = None if run['terminal'] == '-' else float(int(run['terminal']))

        if acc_ms is None:
            # Timeout/failed still keep their explicit failure class; otherwise missing_metric!
            if _looks_like_timeout(status_str, term_kind, None, False):
                bucket: SampleBucket = 'timeout'
                reason = f'LIO_TIMING_TIMEOUT_UNMATCHED_ACCEPTED:{status_str}'
            elif _looks_like_failed(status_str, term_kind, None, None):
                bucket = 'failed'
                reason = f'LIO_TIMING_FAILED_UNMATCHED_ACCEPTED:{status_str}'
            else:
                bucket = 'missing_metric'
                reason = 'UNMATCHED_ACCEPTED_TIMESTAMP'
            hk_sortable.append((
                sort_key,
                NormalizedLatencySample(
                    sample_id=sample_id,
                    bucket=bucket,
                    bucket_reason=reason,
                    intent='planning',
                    track='hk_lio_timing',
                    locale='unknown',
                    region='hk',
                    queue_ms=None,
                    first_progress_ms=None,
                    t_useful_ms=None,
                    complete_ms=None,
                    status=status_str,
                    error_code=reason if bucket != 'valid' else None,
                    source_format='hk_lio_log',
                    raw_meta={'has_explicit_id': True},
                ),
            ))
            continue

        matched_accepted_keys.add(key)
        queue_ms = float(picked_ms - acc_ms)

        # Check HK internal offset monotonicity (`started_ms <= first_progress_ms <= first_text_ms <= terminal_ms`)
        hk_mono_err = _check_hk_run_monotonic_offsets(started_rel, fp_rel, ft_rel, term_rel)
        if hk_mono_err is not None and not _looks_like_timeout(status_str, term_kind, None, False) and not _looks_like_failed(status_str, term_kind, None, None):
            hk_sortable.append((
                sort_key,
                NormalizedLatencySample(
                    sample_id=sample_id,
                    bucket='missing_metric',
                    bucket_reason=hk_mono_err,
                    intent='planning',
                    track='hk_lio_timing',
                    locale='unknown',
                    region='hk',
                    queue_ms=queue_ms if queue_ms >= 0 else None,
                    first_progress_ms=None,
                    t_useful_ms=None,
                    complete_ms=None,
                    status=status_str,
                    error_code='MONOTONIC_ORDER_VIOLATION',
                    source_format='hk_lio_log',
                    raw_meta={'has_explicit_id': True},
                ),
            ))
            continue

        record_obj: dict[str, Any] = {
            'sample_id': sample_id,
            'intent': 'planning',
            'track': 'hk_lio_timing',
            'region': 'hk',
            'accepted_ms': acc_ms,
            'picked_up_ms': picked_ms,
            'queue_ms': queue_ms,
            'first_progress_ms': (queue_ms + fp_rel) if (fp_rel is not None and queue_ms >= 0) else None,
            'first_text_ms': (queue_ms + ft_rel) if (ft_rel is not None and queue_ms >= 0) else None,
            'complete_ms': (queue_ms + term_rel) if (term_rel is not None and queue_ms >= 0) else None,
            'status': status_str,
            'terminal': term_kind,
        }
        classified = classify_l0_record(record_obj, default_id=f'lio_run_{idx}', source_format='hk_lio_log')
        if classified is not None:
            hk_sortable.append((sort_key, classified))

    # P1-1: Orphan `LIO_TIMING_ACCEPTED` with zero matching worker runs MUST NOT be silently dropped!
    for key, acc_ms in sorted(accepted_by_key.items(), key=lambda kv: (kv[1], kv[0])):
        if key in matched_accepted_keys:
            continue
        orphan = NormalizedLatencySample(
            sample_id=f'lio_timing_orphan_accepted:{key}',
            bucket='missing_metric',
            bucket_reason='UNMATCHED_ACCEPTED_NO_WORKER_RUN',
            intent='planning',
            track='hk_lio_timing',
            locale='unknown',
            region='hk',
            queue_ms=None,
            first_progress_ms=None,
            t_useful_ms=None,
            complete_ms=None,
            status='accepted_unmatched',
            error_code='UNMATCHED_ACCEPTED_NO_WORKER_RUN',
            source_format='hk_lio_log',
            raw_meta={'has_explicit_id': True},
        )
        hk_sortable.append(((acc_ms, acc_ms, f'0_orphan:{key}'), orphan))

    hk_sortable.sort(key=lambda item: item[0])
    combined = [*direct_samples, *(sample for _, sample in hk_sortable)]
    deduped, dedup_count = _dedup_and_flag_conflicts(combined)
    return ParsedJsonlBatch(
        samples=deduped,
        excluded_non_planning=excluded_non_planning,
        ignored_non_timing=ignored_non_timing,
        duplicate_lines_deduped=dedup_count,
    )


def parse_jsonl_lines(
    lines: Iterable[str],
) -> tuple[list[NormalizedLatencySample], int, int]:
    """Backward-compatible 3-tuple wrapper over `parse_jsonl_lines_detailed`."""
    parsed = parse_jsonl_lines_detailed(lines)
    return parsed.samples, parsed.excluded_non_planning, parsed.ignored_non_timing


# ---------------------------------------------------------------------------
# Quantile Helpers & Authoritative L0/L2 Gate Evaluator
# ---------------------------------------------------------------------------

def _observed_quantile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values if math.isfinite(float(v)))
    if not ordered:
        return None
    idx = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def _round_or_none(val: float | None, digits: int = 3) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def _metric_distribution(values: Sequence[float]) -> dict[str, Any]:
    finite = [float(v) for v in values if math.isfinite(float(v))]
    if not finite:
        return {'count': 0, 'min_ms': None, 'p50_ms': None, 'p95_ms': None, 'p99_ms': None, 'max_ms': None, 'mean_ms': None}
    return {
        'count': len(finite),
        'min_ms': round(min(finite), 3),
        'p50_ms': _round_or_none(_observed_quantile(finite, 0.50)),
        'p95_ms': _round_or_none(_observed_quantile(finite, 0.95)),
        'p99_ms': _round_or_none(_observed_quantile(finite, 0.99)),
        'max_ms': round(max(finite), 3),
        'mean_ms': round(sum(finite) / len(finite), 3),
    }


def _complete_denominator_distribution(values: Sequence[float | None]) -> dict[str, Any]:
    p50, p50_unb = complete_denominator_quantile_ms(values, 0.50)
    p95, p95_unb = complete_denominator_quantile_ms(values, 0.95)
    p99, p99_unb = complete_denominator_quantile_ms(values, 0.99)
    return {
        'denominator_count': len(values),
        'finite_count': sum(1 for v in values if v is not None and math.isfinite(float(v))),
        'unbounded_tail_count': sum(1 for v in values if v is None or not math.isfinite(float(v))),
        'p50_ms': _round_or_none(p50),
        'p50_unbounded': p50_unb,
        'p95_ms': _round_or_none(p95),
        'p95_unbounded': p95_unb,
        'p99_ms': _round_or_none(p99),
        'p99_unbounded': p99_unb,
    }


def compute_max_consecutive_valid(samples: Sequence[NormalizedLatencySample]) -> int:
    best = 0
    cur = 0
    for s in samples:
        if s.bucket == 'valid':
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 0
    return best


def _is_synthetic_sample(sample: NormalizedLatencySample) -> bool:
    """Codex S06: identify local/stubbed/synthetic samples that MUST NEVER close an L2 production gate."""
    return (
        sample.source_format in _SYNTHETIC_SOURCE_FORMATS
        or sample.simulated_queue_ms is not None
        or sample.simulated_stub_ms is not None
        or bool(sample.raw_meta.get('synthetic'))
    )


def evaluate_planning_samples(
    samples: Sequence[NormalizedLatencySample],
    *,
    target_p95_ms: float = TARGET_P95_MS,
    min_valid_samples: int = MIN_VALID_SAMPLES_L2,
    candidate_version: str = 'unknown',
    excluded_non_planning_count: int = 0,
    ignored_non_timing_lines: int = 0,
    duplicate_lines_deduped: int = 0,
    evaluation_scope: str = 'l2_jsonl',
) -> dict[str, Any]:
    """Evaluate normalized planning samples strictly under L0 contract and produce L2 `#32` verdict."""
    if target_p95_ms <= 0:
        raise ValueError('target_p95_ms must be > 0')
    if min_valid_samples < 1:
        raise ValueError('min_valid_samples must be >= 1')

    synthetic_sample_count = sum(1 for s in samples if _is_synthetic_sample(s))
    evidence_tier: EvidenceTier = (
        'L2' if (evaluation_scope == 'l2_jsonl' and synthetic_sample_count == 0) else 'local_synthetic'
    )
    l2_eligible = evidence_tier == 'L2'

    by_bucket: dict[SampleBucket, list[NormalizedLatencySample]] = {b: [] for b in SAMPLE_BUCKETS}
    for s in samples:
        by_bucket[s.bucket].append(s)

    total = len(samples)
    valid_list = by_bucket['valid']
    failed_list = by_bucket['failed']
    timeout_list = by_bucket['timeout']
    missing_list = by_bucket['missing_metric']

    valid_count = len(valid_list)
    failed_count = len(failed_list)
    timeout_count = len(timeout_list)
    missing_count = len(missing_list)
    non_valid_count = failed_count + timeout_count + missing_count
    max_consecutive_valid = compute_max_consecutive_valid(samples)

    valid_within_15s = sum(1 for s in valid_list if s.t_useful_ms is not None and s.t_useful_ms <= target_p95_ms)
    valid_over_15s = valid_count - valid_within_15s

    # Complete-denominator authoritative series: non-valid samples are ALWAYS None (+inf tail), NEVER dropped or 0!
    complete_useful_series: list[float | None] = [
        s.t_useful_ms if s.bucket == 'valid' else None for s in samples
    ]
    complete_end_series: list[float | None] = [
        s.complete_ms if (s.bucket == 'valid' and s.complete_ms is not None) else None for s in samples
    ]

    auth_first_text = _complete_denominator_distribution(complete_useful_series)
    auth_complete = _complete_denominator_distribution(complete_end_series)

    valid_first_text_vals = [s.t_useful_ms for s in valid_list if s.t_useful_ms is not None]
    valid_complete_vals = [s.complete_ms for s in valid_list if s.complete_ms is not None]
    queue_vals = [s.queue_ms for s in samples if s.queue_ms is not None]
    progress_vals = [s.first_progress_ms for s in samples if s.first_progress_ms is not None]

    p95_ms = auth_first_text['p95_ms']
    p95_unbounded = bool(auth_first_text['p95_unbounded'])
    delta_vs_target_ms = _round_or_none(p95_ms - target_p95_ms) if (p95_ms is not None and not p95_unbounded) else None

    reasons: list[str] = []
    verdict: Verdict
    if evaluation_scope == 'l2_jsonl' and synthetic_sample_count > 0:
        # Codex S06: offline/synthetic JSONL MUST NEVER be labelled L2 PASS!
        verdict = 'SYNTHETIC_NOT_L2'
        reasons.append(
            f'SYNTHETIC_SAMPLES_FORBIDDEN_FOR_L2: detected {synthetic_sample_count}/{total} '
            'local/synthetic/simulated samples; downgraded to evidence_tier=local_synthetic (cannot close L2 #2505).'
        )
    elif total < min_valid_samples:
        verdict = 'INSUFFICIENT_SAMPLES'
        reasons.append(
            f'INSUFFICIENT_PLANNING_SAMPLES: total={total}, valid={valid_count} < required {min_valid_samples}'
        )
        if non_valid_count > 0:
            reasons.append(
                f'NON_VALID_SAMPLES_PRESENT: failed={failed_count}, timeout={timeout_count}, missing_metric={missing_count}'
            )
        if p95_ms is not None and p95_ms > target_p95_ms:
            reasons.append(
                f'OBSERVED_P95_EXCEEDS_TARGET: {p95_ms:.3f}ms > {target_p95_ms:.1f}ms (delta=+{p95_ms - target_p95_ms:.3f}ms)'
            )
    else:
        failed_checks: list[str] = []
        if p95_unbounded:
            failed_checks.append(
                f'COMPLETE_DENOMINATOR_P95_UNBOUNDED: {non_valid_count}/{total} non-valid samples pushed p95 into +inf tail '
                f'(failed={failed_count}, timeout={timeout_count}, missing_metric={missing_count})'
            )
        elif p95_ms is None or p95_ms > target_p95_ms:
            failed_checks.append(
                f'P95_EXCEEDS_TARGET: p95={p95_ms}ms > {target_p95_ms:.1f}ms '
                f'(delta={delta_vs_target_ms:+.3f}ms)' if delta_vs_target_ms is not None else 'P95_UNAVAILABLE'
            )
        if valid_count < min_valid_samples:
            failed_checks.append(
                f'VALID_SAMPLES_BELOW_MIN: valid={valid_count} < required {min_valid_samples}'
            )
        if max_consecutive_valid < min_valid_samples:
            failed_checks.append(
                f'CONSECUTIVE_VALID_BELOW_MIN: max_consecutive_valid={max_consecutive_valid} < required {min_valid_samples}'
            )
        if failed_checks:
            verdict = 'FAIL'
            reasons.extend(failed_checks)
        else:
            verdict = 'PASS'
            prefix = 'PASS_L2_2505' if l2_eligible else 'PASS_LOCAL_SYNTHETIC'
            reasons.append(
                f'{prefix}: valid={valid_count}/{total}, max_consecutive_valid={max_consecutive_valid}>={min_valid_samples}, '
                f'complete_denominator_p95={p95_ms:.3f}ms <= {target_p95_ms:.1f}ms (delta={delta_vs_target_ms:+.3f}ms)'
            )

    p50_ms = auth_first_text['p50_ms']
    p50_unbounded = bool(auth_first_text['p50_unbounded'])
    v4_stretch_5s_pass = (
        verdict == 'PASS'
        and (not p50_unbounded)
        and (p50_ms is not None)
        and (p50_ms <= V4_STRETCH_P50_MS)
        and (p95_ms is not None)
        and (p95_ms <= V4_STRETCH_P95_MS)
    )

    # Per-track summary
    by_track: dict[str, list[NormalizedLatencySample]] = {}
    for s in samples:
        by_track.setdefault(s.track, []).append(s)
    track_breakdown: dict[str, Any] = {}
    for tr_name in sorted(by_track.keys()):
        tr_items = by_track[tr_name]
        tr_series = [x.t_useful_ms if x.bucket == 'valid' else None for x in tr_items]
        tr_auth = _complete_denominator_distribution(tr_series)
        tr_p95 = tr_auth['p95_ms']
        track_breakdown[tr_name] = {
            'total': len(tr_items),
            'valid': sum(1 for x in tr_items if x.bucket == 'valid'),
            'failed': sum(1 for x in tr_items if x.bucket == 'failed'),
            'timeout': sum(1 for x in tr_items if x.bucket == 'timeout'),
            'missing_metric': sum(1 for x in tr_items if x.bucket == 'missing_metric'),
            'first_text_complete_denominator': tr_auth,
            'delta_vs_15s_ms': _round_or_none(tr_p95 - target_p95_ms) if (tr_p95 is not None and not tr_auth['p95_unbounded']) else None,
        }

    return {
        'contract_version': CONTRACT_VERSION,
        'evaluation_scope': evaluation_scope,
        'evidence_tier': evidence_tier,
        'l2_eligible': l2_eligible,
        'synthetic_sample_count': synthetic_sample_count,
        'candidate_version': candidate_version,
        'evaluated_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'target_p95_ms': target_p95_ms,
        'min_valid_samples': min_valid_samples,
        'verdict': verdict,
        'reasons': reasons,
        'v4_stretch_5s_pass': v4_stretch_5s_pass,
        'counts': {
            'total_planning_samples': total,
            'valid': valid_count,
            'valid_within_15s': valid_within_15s,
            'valid_over_15s': valid_over_15s,
            'failed': failed_count,
            'timeout': timeout_count,
            'missing_metric': missing_count,
            'non_valid_total': non_valid_count,
            'valid_rate': round(valid_count / total, 4) if total > 0 else 0.0,
            'max_consecutive_valid': max_consecutive_valid,
            'excluded_non_planning': excluded_non_planning_count,
            'ignored_non_timing_lines': ignored_non_timing_lines,
            'duplicate_lines_deduped': duplicate_lines_deduped,
        },
        'first_text_complete_denominator': auth_first_text,
        'delta_vs_15s_ms': delta_vs_target_ms,
        'first_text_valid_only_diagnostic': _metric_distribution(valid_first_text_vals),
        'complete_ms_complete_denominator': auth_complete,
        'complete_ms_valid_only_diagnostic': _metric_distribution(valid_complete_vals),
        'queue_ms_observed': _metric_distribution(queue_vals),
        'first_progress_ms_observed_not_counted_as_first_text': _metric_distribution(progress_vals),
        'track_breakdown': track_breakdown,
        'non_valid_details': [
            {
                'sample_id': s.sample_id,
                'bucket': s.bucket,
                'bucket_reason': s.bucket_reason,
                'status': s.status,
                'error_code': s.error_code,
                'first_progress_ms': _round_or_none(s.first_progress_ms),
                'queue_ms': _round_or_none(s.queue_ms),
            }
            for s in samples
            if s.bucket != 'valid'
        ],
        'historical_baseline_2026_12_08': HISTORICAL_BASELINE_2026_12_08,
        'l0_event_contract': L0_EVENT_CONTRACT,
    }


# ---------------------------------------------------------------------------
# Zero-Cost Deterministic Local-v4 Benchmark Harness
# ---------------------------------------------------------------------------

class _HybridMonotonicClockNs:
    """Measures REAL `time.monotonic_ns()` CPU execution plus explicit deterministic stub offsets.

    Guarantees strict monotonicity, $0 external cost, zero wall-clock sleep flakiness, and
    transparent decomposition between real local CPU time and simulated queue / Tier 2 network RTT.
    """

    def __init__(self) -> None:
        self._base_ns: int = time.monotonic_ns()
        self._sim_offset_ns: int = 0
        self._lock = threading.Lock()

    def now_ns(self) -> int:
        with self._lock:
            return time.monotonic_ns() + self._sim_offset_ns

    def now_ms(self) -> float:
        return self.now_ns() / 1_000_000.0

    def advance_simulated_ms(self, ms: float) -> int:
        if ms < 0:
            raise ValueError('simulated delay must be non-negative')
        with self._lock:
            self._sim_offset_ns += int(round(ms * 1_000_000))
            return time.monotonic_ns() + self._sim_offset_ns


class _ControlledLatencyAmapStub:
    """Zero-cost deterministic `AmapPoiLookupPort` with injectable simulated network RTT."""

    def __init__(
        self,
        fixtures: Mapping[tuple[str, str], tuple[AmapPoiRecord, ...]],
        *,
        clock: _HybridMonotonicClockNs,
        latency_by_city_ms: Mapping[str, float],
        default_latency_ms: float = 120.0,
    ) -> None:
        self._fixtures = fixtures
        self._clock = clock
        self._latency_by_city_ms = latency_by_city_ms
        self._default_latency_ms = float(default_latency_ms)
        self._lock = threading.Lock()
        self.call_count: int = 0
        self.total_simulated_stub_ms: float = 0.0

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        _ = (region_adcode, page_size)
        delay_ms = float(self._latency_by_city_ms.get(city_key, self._default_latency_ms))
        self._clock.advance_simulated_ms(delay_ms)
        with self._lock:
            self.call_count += 1
            self.total_simulated_stub_ms += delay_ms
        pois = self._fixtures.get((city_key, query), ())
        return AmapPoiLookupBatch(
            city_key=city_key,
            query=query,
            pois=pois,
            stream_complete=True,
            provider_name='amap_poi2_local_stub',
            raw_bytes=len(pois) * 192,
        )


class _TimeoutSelectorStub:
    """Zero-cost selector stub simulating an upstream model timeout (>15s)."""

    def __init__(self, *, clock: _HybridMonotonicClockNs, timeout_after_ms: float = 15_500.0) -> None:
        self._clock = clock
        self._timeout_after_ms = float(timeout_after_ms)

    def select_plan(self, **kwargs: Any) -> str:
        _ = kwargs
        self._clock.advance_simulated_ms(self._timeout_after_ms)
        raise TimeoutError('simulated_upstream_model_timeout')


def _tier2_local_stub_fixtures() -> dict[tuple[str, str], tuple[AmapPoiRecord, ...]]:
    """Curated, strictly offline Tier 2 Amap POI fixtures for non-100-city planning benchmarks ($0)."""
    return {
        # Dongguan (CN_441900) — outside 100 curated cities
        ('CN_441900', '景点'): (
            AmapPoiRecord('B0DG0001', '可园博物馆', '441900', 23.0432, 113.7438, 'attraction', subcategory='museum', name_en='Keyuan Garden Museum', district_zh='莞城街道'),
            AmapPoiRecord('B0DG0002', '松山湖风景区', '441900', 22.9278, 113.8842, 'attraction', subcategory='park', name_en='Songshan Lake Scenic Area', district_zh='松山湖园区'),
            AmapPoiRecord('B0DG0003', '东莞展览馆', '441900', 23.0215, 113.7518, 'attraction', subcategory='museum', name_en='Dongguan Exhibition Hall', district_zh='南城街道'),
            AmapPoiRecord('B0DG0004', '旗峰公园', '441900', 23.0128, 113.7765, 'attraction', subcategory='park', name_en='Qifeng Park', district_zh='东城街道'),
            AmapPoiRecord('B0DG0005', '西城楼公园', '441900', 23.0455, 113.7470, 'attraction', subcategory='history', name_en='Xichenglou Park', district_zh='莞城街道'),
            AmapPoiRecord('B0DG0006', '下坝坊文化街区', '441900', 23.0488, 113.7392, 'attraction', subcategory='street', name_en='Xiabafang Cultural Lane', district_zh='万江街道'),
        ),
        ('CN_441900', '美食'): (
            AmapPoiRecord('B0DGFD01', '莞城烧鹅濑粉老店', '441900', 23.0410, 113.7455, 'food', name_en='Guancheng Roast Goose Rice Noodles', district_zh='莞城街道'),
            AmapPoiRecord('B0DGFD02', '厚街地道粤菜茶楼', '441900', 22.9901, 113.7480, 'food', name_en='Houjie Cantonese Teahouse', district_zh='南城街道'),
        ),
        ('CN_441900', '火车站'): (
            AmapPoiRecord('B0DGHB01', '东莞站', '441900', 23.0955, 113.8548, 'hub', hub_type='rail', name_en='Dongguan Railway Station', district_zh='石龙镇'),
        ),
        # Zibo (CN_370300) — Tier 2 cross-city leg 1
        ('CN_370300', '景点'): (
            AmapPoiRecord('B0ZB0001', '淄博陶瓷琉璃博物馆', '370303', 36.8135, 118.0278, 'attraction', subcategory='museum', name_en='Zibo Ceramics and Glaze Museum', district_zh='张店区'),
            AmapPoiRecord('B0ZB0002', '海岱楼钟书阁', '370303', 36.8205, 118.0315, 'attraction', subcategory='landmark', name_en='Haidai Pavilion Zhongshuge', district_zh='张店区'),
            AmapPoiRecord('B0ZB0003', '齐盛湖公园', '370303', 36.8190, 118.0295, 'attraction', subcategory='park', name_en='Qisheng Lake Park', district_zh='张店区'),
            AmapPoiRecord('B0ZB0004', '八大局便民市场', '370303', 36.8131, 118.0549, 'attraction', subcategory='street', name_en='Badaju Market Street', district_zh='张店区'),
            AmapPoiRecord('B0ZB0005', '周村古商城', '370306', 36.8035, 117.8485, 'attraction', subcategory='history', name_en='Zhoucun Ancient Commercial Town', district_zh='周村区'),
            AmapPoiRecord('B0ZB0006', '人民公园', '370303', 36.8068, 118.0502, 'attraction', subcategory='park', name_en='Zibo Peoples Park', district_zh='张店区'),
        ),
        ('CN_370300', '美食'): (
            AmapPoiRecord('B0ZBFD01', '张店老字号博山菜馆', '370303', 36.8112, 118.0465, 'food', name_en='Zhangdian Boshan Cuisine House', district_zh='张店区'),
            AmapPoiRecord('B0ZBFD02', '八大局淄博风味小吃铺', '370303', 36.8125, 118.0535, 'food', name_en='Badaju Zibo Local Snacks', district_zh='张店区'),
        ),
        ('CN_370300', '火车站'): (
            AmapPoiRecord('B0ZBHB01', '淄博站', '370303', 36.7985, 118.0412, 'hub', hub_type='rail', name_en='Zibo Railway Station', district_zh='张店区'),
        ),
        # Baoji (CN_610300) — Tier 2 cross-city leg 2
        ('CN_610300', '景点'): (
            AmapPoiRecord('B0BJ0001', '宝鸡青铜器博物院', '610302', 34.3455, 107.1705, 'attraction', subcategory='museum', name_en='Baoji Bronzeware Museum', district_zh='渭滨区'),
            AmapPoiRecord('B0BJ0002', '中华石鼓园', '610302', 34.3468, 107.1720, 'attraction', subcategory='park', name_en='Chinese Stone Drum Garden', district_zh='渭滨区'),
            AmapPoiRecord('B0BJ0003', '陈仓老街', '610302', 34.3490, 107.1950, 'attraction', subcategory='street', name_en='Chencang Old Street', district_zh='渭滨区'),
            AmapPoiRecord('B0BJ0004', '金台观遗址公园', '610303', 34.3710, 107.1620, 'attraction', subcategory='history', name_en='Jintai Taoist Temple Park', district_zh='金台区'),
            AmapPoiRecord('B0BJ0005', '渭河生态公园', '610302', 34.3550, 107.2200, 'attraction', subcategory='park', name_en='Weihe Ecological Park', district_zh='渭滨区'),
            AmapPoiRecord('B0BJ0006', '宝鸡民俗博物馆', '610302', 34.3619, 107.2375, 'attraction', subcategory='museum', name_en='Baoji Folk Museum', district_zh='金台区'),
        ),
        ('CN_610300', '美食'): (
            AmapPoiRecord('B0BJFD01', '西府擀面皮臊子面馆', '610302', 34.3580, 107.1760, 'food', name_en='Xifu Rolled Noodles Kitchen', district_zh='渭滨区'),
            AmapPoiRecord('B0BJFD02', '陈仓老街秦味食府', '610302', 34.3485, 107.1935, 'food', name_en='Chencang Shaanxi Kitchen', district_zh='渭滨区'),
        ),
        ('CN_610300', '火车站'): (
            AmapPoiRecord('B0BJHB01', '宝鸡南站', '610302', 34.3412, 107.1965, 'hub', hub_type='rail', name_en='Baoji South Railway Station', district_zh='渭滨区'),
        ),
    }


@dataclass(frozen=True)
class _LocalV4Scenario:
    scenario_id: str
    description: str
    mode: Literal['single_city', 'multi_leg', 'compare']
    focus_mode: Literal['preview', 'compare']
    legs: tuple[DualTrackLegRequest, ...]
    locale: str
    pace: str
    prompt_text: str
    queue_stub_ms: float
    safety_constraints: TravelerSafetyConstraints = field(default_factory=TravelerSafetyConstraints)
    soft_preferences: SoftPreferences = field(default_factory=SoftPreferences)
    start_date: date | None = date(2027, 4, 14)  # Wednesday (avoids Monday closures unless intended)


def default_local_v4_scenarios() -> tuple[_LocalV4Scenario, ...]:
    """14 diverse real planning scenarios covering Tier 1 (12) + Tier 2 (2), zh/en, multi-day & cross-city."""
    return (
        _LocalV4Scenario(
            scenario_id='t1_gz_3d_zh',
            description='广州 3 天均衡行程（中文 / Tier 1）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'guangzhou', (1, 2, 3)),),
            locale='zh',
            pace='balanced',
            prompt_text='帮我规划广州三天均衡行程，想看岭南建筑和早茶',
            queue_stub_ms=12.0,
            soft_preferences=SoftPreferences(interests=frozenset({'tea', 'history', 'architecture'})),
        ),
        _LocalV4Scenario(
            scenario_id='t1_bj_4d_en',
            description='Beijing 4-day balanced + official-exclusive neutrality (en / Tier 1)',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'beijing', (1, 2, 3, 4)),),
            locale='en',
            pace='balanced',
            prompt_text='Plan a 4-day Beijing heritage and museum itinerary in English',
            queue_stub_ms=18.0,
            soft_preferences=SoftPreferences(interests=frozenset({'museum', 'history'}), prefer_official_booking_friendly=True),
        ),
        _LocalV4Scenario(
            scenario_id='t1_sh_3d_zh_wheelchair',
            description='上海 3 天无障碍轮椅轻松游（中文 / Tier 1 / 安全硬约束）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'shanghai', (1, 2, 3)),),
            locale='zh',
            pace='relaxed',
            prompt_text='带坐轮椅的家人去上海玩三天，节奏轻松',
            queue_stub_ms=15.0,
            safety_constraints=TravelerSafetyConstraints(wheelchair_required=True, mobility_subject='companion:parent'),
        ),
        _LocalV4Scenario(
            scenario_id='t1_cd_3d_zh_dietary',
            description='成都 3 天不吃辣+花生过敏核对卡（中文 / Tier 1 / 饮食约束）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'chengdu', (1, 2, 3)),),
            locale='zh',
            pace='balanced',
            prompt_text='帮我排成都三天行程，不吃辣且对花生过敏',
            queue_stub_ms=20.0,
            safety_constraints=TravelerSafetyConstraints(
                dietary_requirements=frozenset({'no_spicy'}),
                allergies=frozenset({'peanut'}),
            ),
        ),
        _LocalV4Scenario(
            scenario_id='t1_xa_2d_en',
            description='Xi\'an 2-day packed history trip (en / Tier 1)',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'xian', (1, 2)),),
            locale='en',
            pace='packed',
            prompt_text='Plan a packed 2-day Xi\'an historical itinerary',
            queue_stub_ms=10.0,
            soft_preferences=SoftPreferences(interests=frozenset({'history', 'museum'})),
        ),
        _LocalV4Scenario(
            scenario_id='t1_hz_2d_zh',
            description='杭州 2 天西湖园林轻松游（中文 / Tier 1）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'hangzhou', (1, 2)),),
            locale='zh',
            pace='relaxed',
            prompt_text='规划杭州两天轻松园林茶文化行程',
            queue_stub_ms=14.0,
            soft_preferences=SoftPreferences(interests=frozenset({'garden', 'tea'})),
        ),
        _LocalV4Scenario(
            scenario_id='t1_suzhou_2d_en',
            description='Suzhou 2-day relaxed garden itinerary (en / Tier 1)',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'suzhou', (1, 2)),),
            locale='en',
            pace='relaxed',
            prompt_text='Plan a relaxed 2-day Suzhou classical gardens trip',
            queue_stub_ms=16.0,
            soft_preferences=SoftPreferences(interests=frozenset({'garden', 'architecture'})),
        ),
        _LocalV4Scenario(
            scenario_id='t1_cq_3d_zh',
            description='重庆 3 天山城夜景紧凑游（中文 / Tier 1）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'chongqing', (1, 2, 3)),),
            locale='zh',
            pace='packed',
            prompt_text='帮我规划重庆三天紧凑行程，含夜景与老街',
            queue_stub_ms=22.0,
            soft_preferences=SoftPreferences(interests=frozenset({'night', 'street'})),
        ),
        _LocalV4Scenario(
            scenario_id='t1_gz_sz_4d_multileg_zh',
            description='跨城 2 段：广州 2 天 → 深圳 2 天（中文 / Tier 1 multi_leg）',
            mode='multi_leg',
            focus_mode='preview',
            legs=(
                DualTrackLegRequest(1, 'guangzhou', (1, 2)),
                DualTrackLegRequest(2, 'shenzhen', (3, 4)),
            ),
            locale='zh',
            pace='balanced',
            prompt_text='规划广州两天加深圳两天的跨城四日行程',
            queue_stub_ms=25.0,
        ),
        _LocalV4Scenario(
            scenario_id='t1_bj_xa_5d_multileg_en',
            description='Cross-city 2-leg: Beijing 3d -> Xi\'an 2d (en / Tier 1 multi_leg)',
            mode='multi_leg',
            focus_mode='preview',
            legs=(
                DualTrackLegRequest(1, 'beijing', (1, 2, 3)),
                DualTrackLegRequest(2, 'xian', (4, 5)),
            ),
            locale='en',
            pace='balanced',
            prompt_text='Plan a 5-day multi-city trip from Beijing to Xi\'an',
            queue_stub_ms=30.0,
        ),
        _LocalV4Scenario(
            scenario_id='t1_sh_hz_sz_5d_multileg_zh',
            description='跨城 3 段：上海 2 天 → 杭州 2 天 → 苏州 1 天（中文 / Tier 1 multi_leg）',
            mode='multi_leg',
            focus_mode='preview',
            legs=(
                DualTrackLegRequest(1, 'shanghai', (1, 2)),
                DualTrackLegRequest(2, 'hangzhou', (3, 4)),
                DualTrackLegRequest(3, 'suzhou', (5,)),
            ),
            locale='zh',
            pace='relaxed',
            prompt_text='帮我规划江南五天跨城行程：上海两天、杭州两天、苏州一天',
            queue_stub_ms=28.0,
        ),
        _LocalV4Scenario(
            scenario_id='t1_nj_qd_compare_en',
            description='Cross-city compare: Nanjing vs Qingdao (en / Tier 1 compare)',
            mode='compare',
            focus_mode='compare',
            legs=(
                DualTrackLegRequest(1, 'nanjing', (1, 2)),
                DualTrackLegRequest(2, 'qingdao', (1, 2)),
            ),
            locale='en',
            pace='balanced',
            prompt_text='Compare a 2-day trip to Nanjing versus Qingdao',
            queue_stub_ms=11.0,
        ),
        _LocalV4Scenario(
            scenario_id='t2_dongguan_2d_zh',
            description='东莞 2 天（非 100 城 / 中文 / Tier 2 Amap 可控延迟 stub）',
            mode='single_city',
            focus_mode='preview',
            legs=(DualTrackLegRequest(1, 'CN_441900', (1, 2), region_adcode='441900'),),
            locale='zh',
            pace='balanced',
            prompt_text='帮我规划东莞可园与松山湖两天行程',
            queue_stub_ms=18.0,
        ),
        _LocalV4Scenario(
            scenario_id='t2_zibo_baoji_4d_en',
            description='Cross-city Tier 2: Zibo 2d -> Baoji 2d (en / Tier 2 Amap stub)',
            mode='multi_leg',
            focus_mode='preview',
            legs=(
                DualTrackLegRequest(1, 'CN_370300', (1, 2), region_adcode='370300'),
                DualTrackLegRequest(2, 'CN_610300', (3, 4), region_adcode='610300'),
            ),
            locale='en',
            pace='relaxed',
            prompt_text='Plan a 4-day trip covering Zibo and Baoji',
            queue_stub_ms=24.0,
        ),
    )


def run_local_v4_benchmark(
    *,
    tier2_stub_latency_ms: float = 120.0,
    candidate_version: str = 'local-v4-build109',
    target_p95_ms: float = TARGET_P95_MS,
) -> dict[str, Any]:
    """Run the zero-cost deterministic local v4 planning latency benchmark + fault-injection audit."""
    catalog = get_tier1_catalog()  # Warm curated 100-city read-only index once (matches server runtime)
    clock = _HybridMonotonicClockNs()
    budget_gate = InMemoryMeteringBudgetGate(
        max_calls_per_run=12,
        max_calls_per_period=500,
        mono_ns_clock=clock.now_ns,
    )
    amap_stub = _ControlledLatencyAmapStub(
        _tier2_local_stub_fixtures(),
        clock=clock,
        latency_by_city_ms={
            'CN_441900': tier2_stub_latency_ms,
            'CN_370300': tier2_stub_latency_ms * 0.75,
            'CN_610300': tier2_stub_latency_ms * 0.75,
        },
        default_latency_ms=tier2_stub_latency_ms,
    )
    planner = DualTrackPlanner(
        catalog=catalog,
        amap_port=amap_stub,
        budget_gate=budget_gate,
        mono_ns_clock=clock.now_ns,
    )
    bridge = V4ExecutionBridge(planner=planner, mono_ns_clock=clock.now_ns, region='hk')
    engine = V4TurnEngine(
        mac_key=b'm5-2505-local-v4-bench-key-32b!!',
        mono_clock_ms=clock.now_ms,
        wall_clock=lambda: datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc),
        execution_bridge=bridge,
    )

    clean_samples: list[NormalizedLatencySample] = []
    scenario_rows: list[dict[str, Any]] = []
    scope = 'acct:m5_2505_bench'

    # --- Part 1: 14 Real Local v4 Planning Scenarios (12 Tier 1 + 2 Tier 2) ---
    for idx, sc in enumerate(default_local_v4_scenarios(), start=1):
        stub_before_ms = amap_stub.total_simulated_stub_ms
        accept_mono_ns = clock.now_ns()
        cpu_start_ns = time.monotonic_ns()

        turn_req = TurnCreateRequest(
            request_id=f'req-m5-2505-{idx:02d}-{sc.scenario_id}',
            episode_id=f'ep-m5-2505-{idx:02d}',
            journey_id=None,
            mode=sc.focus_mode,
            view=ViewGenerationInput(device_alias='bench_ios', view_id=f'v_{idx:02d}', revision=1),
            legs=[
                FocusLegInput(leg_no=leg.leg_no, city_key=leg.normalized_leg_spec().city_key)
                for leg in sc.legs
            ],
            focus_refs=FocusRefsInput(pace=sc.pace),
            memory_epoch=1,
            locale=sc.locale,
            input_ref=f'bench_{sc.scenario_id}',
        )
        created = engine.create_turn(scope, turn_req)

        # Simulate realistic queue wait between API acceptance and worker pickup
        clock.advance_simulated_ms(sc.queue_stub_ms)

        plan_req = DualTrackPlanRequest(
            plan_id=f'plan-{sc.scenario_id}',
            mode=sc.mode,
            legs=sc.legs,
            scope=scope,
            run_id=created.run_ref,
            pace=PaceProfile.for_level(sc.pace),  # type: ignore[arg-type]
            safety_constraints=sc.safety_constraints,
            soft_preferences=sc.soft_preferences,
            start_date=sc.start_date,
            locale=sc.locale,
            region='hk',
        )
        outcome = bridge.execute_plan_for_turn(
            engine,
            scope,
            created.turn_id,
            plan_req,
            prompt_text=sc.prompt_text,
            mode=sc.focus_mode,
            emit_progress_status=True,
            accept_mono_ns=accept_mono_ns,
        )
        real_cpu_ms = (time.monotonic_ns() - cpu_start_ns) / 1_000_000.0
        sim_stub_delta = amap_stub.total_simulated_stub_ms - stub_before_ms
        tele = outcome.telemetry

        # Enforce L0 invariants during benchmark collection
        assert outcome.verified, f'Scenario {sc.scenario_id} failed verification: {outcome.error_code}'
        assert tele.picked_up_mono_ns is not None
        assert tele.queue_ms is not None and tele.queue_ms >= sc.queue_stub_ms - 0.01
        assert tele.t_first_progress_ms is not None
        assert tele.t_useful_ms is not None
        assert tele.t_first_progress_ms <= tele.t_useful_ms

        sample = NormalizedLatencySample(
            sample_id=sc.scenario_id,
            bucket='valid',
            bucket_reason='VALID_WITHIN_15S' if tele.t_useful_ms <= target_p95_ms else 'VALID_OVER_15S',
            intent=tele.intent,
            track=tele.track,
            locale=sc.locale,
            region=tele.region,
            queue_ms=tele.queue_ms,
            first_progress_ms=tele.t_first_progress_ms,
            t_useful_ms=tele.t_useful_ms,
            complete_ms=tele.t_complete_ms,
            status=tele.outcome,
            error_code=None,
            verified_block_count=tele.verified_block_count,
            real_cpu_ms=real_cpu_ms,
            simulated_queue_ms=sc.queue_stub_ms,
            simulated_stub_ms=sim_stub_delta,
            source_format='local_v4',
            raw_meta={
                'description': sc.description,
                'mode': sc.mode,
                'compact_vector_tokens': outcome.plan_result.compact_vector_tokens if outcome.plan_result else 0,
            },
        )
        clean_samples.append(sample)
        scenario_rows.append({
            **sample.to_jsonl_record(),
            'description': sc.description,
            'mode': sc.mode,
            'compact_vector_tokens': outcome.plan_result.compact_vector_tokens if outcome.plan_result else 0,
        })

    # --- Part 2: Explicit Fault-Injected Samples (failed, timeout, missing_metric) ---
    fault_samples: list[NormalizedLatencySample] = []

    # Fault 1: `failed` — Case #24 supplier stream drop mid-plan (whole-plan fail-closed, verified_block_count=0)
    f1_accept_ns = clock.now_ns()
    f1_req = TurnCreateRequest(
        request_id='req-m5-2505-fault-failed',
        episode_id='ep-m5-2505-fault-failed',
        journey_id=None,
        mode='preview',
        view=ViewGenerationInput(device_alias='bench_ios', view_id='v_f1', revision=1),
        legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
        focus_refs=FocusRefsInput(pace='balanced'),
        memory_epoch=1,
        locale='zh',
        input_ref='fault_failed',
    )
    f1_created = engine.create_turn(scope, f1_req)
    clock.advance_simulated_ms(15.0)
    f1_plan = DualTrackPlanRequest(
        plan_id='plan-fault-failed',
        mode='single_city',
        legs=(DualTrackLegRequest(1, 'guangzhou', (1, 2, 3)),),
        scope=scope,
        run_id=f1_created.run_ref,
        locale='zh',
        region='hk',
        supplier_stream_broken=True,
    )
    f1_out = bridge.execute_plan_for_turn(
        engine,
        scope,
        f1_created.turn_id,
        f1_plan,
        prompt_text='帮我规划广州三天行程',
        mode='preview',
        emit_progress_status=True,
        accept_mono_ns=f1_accept_ns,
    )
    assert not f1_out.verified and f1_out.verified_block_count == 0 and f1_out.telemetry.t_useful_ms is None
    f1_classified = classify_l0_record(
        {
            **f1_out.telemetry.to_dict(),
            'sample_id': 'fault_failed_supplier_stream_broken',
            'verified': f1_out.verified,
            'error_code': f1_out.error_code or 'SUPPLIER_STREAM_BROKEN',
        },
        default_id='fault_failed_supplier_stream_broken',
        source_format='local_v4_fault',
    )
    assert f1_classified is not None and f1_classified.bucket == 'failed'
    fault_samples.append(f1_classified)

    # Fault 2: `timeout` — Upstream selector TimeoutError after simulated 15,500ms wait
    f2_accept_ns = clock.now_ns()
    f2_req = TurnCreateRequest(
        request_id='req-m5-2505-fault-timeout',
        episode_id='ep-m5-2505-fault-timeout',
        journey_id=None,
        mode='preview',
        view=ViewGenerationInput(device_alias='bench_ios', view_id='v_f2', revision=1),
        legs=[FocusLegInput(leg_no=1, city_key='CN_110000')],
        focus_refs=FocusRefsInput(pace='balanced'),
        memory_epoch=1,
        locale='en',
        input_ref='fault_timeout',
    )
    f2_created = engine.create_turn(scope, f2_req)
    clock.advance_simulated_ms(20.0)
    f2_plan = DualTrackPlanRequest(
        plan_id='plan-fault-timeout',
        mode='single_city',
        legs=(DualTrackLegRequest(1, 'beijing', (1, 2)),),
        scope=scope,
        run_id=f2_created.run_ref,
        locale='en',
        region='hk',
        selector_port=_TimeoutSelectorStub(clock=clock, timeout_after_ms=15_500.0),
    )
    f2_out = bridge.execute_plan_for_turn(
        engine,
        scope,
        f2_created.turn_id,
        f2_plan,
        prompt_text='Plan a 2-day Beijing itinerary',
        mode='preview',
        emit_progress_status=True,
        accept_mono_ns=f2_accept_ns,
    )
    assert not f2_out.verified and f2_out.telemetry.t_useful_ms is None
    f2_classified = classify_l0_record(
        {
            **f2_out.telemetry.to_dict(),
            'sample_id': 'fault_timeout_upstream_selector',
            'status': 'timeout',
            'timed_out': True,
            'error_code': 'TOOL_TIMEOUT',
        },
        default_id='fault_timeout_upstream_selector',
        source_format='local_v4_fault',
    )
    assert f2_classified is not None and f2_classified.bucket == 'timeout'
    fault_samples.append(f2_classified)

    # Fault 3: `missing_metric` — Progress-only tracker (no verified text; status NEVER counts as first_text)
    f3_tracker = TurnTelemetryTracker(
        turn_id='fault_missing_metric_progress_only',
        region='hk',
        intent='tier1_plan',
        track='tier1_curated',
        mono_ns_clock=clock.now_ns,
    )
    clock.advance_simulated_ms(12.0)
    f3_tracker.mark_picked_up()
    clock.advance_simulated_ms(38.0)
    f3_tracker.record_event('status', text='正在核对景点开放时间…')
    clock.advance_simulated_ms(50.0)
    f3_rec = f3_tracker.finalize(outcome='completed')
    assert f3_rec.t_first_progress_ms is not None and f3_rec.t_useful_ms is None
    f3_classified = classify_l0_record(
        {
            **f3_rec.to_dict(),
            'sample_id': 'fault_missing_metric_progress_only',
        },
        default_id='fault_missing_metric_progress_only',
        source_format='local_v4_fault',
    )
    assert f3_classified is not None and f3_classified.bucket == 'missing_metric'
    fault_samples.append(f3_classified)

    # Evaluate BOTH the clean 14-sample v4 benchmark AND the 17-sample fault-injection audit
    clean_eval = evaluate_planning_samples(
        clean_samples,
        target_p95_ms=target_p95_ms,
        min_valid_samples=MIN_VALID_SAMPLES_L2,
        candidate_version=candidate_version,
        evaluation_scope='local_v4_clean_benchmark',
    )
    combined_samples = [*clean_samples, *fault_samples]
    fault_audit_eval = evaluate_planning_samples(
        combined_samples,
        target_p95_ms=target_p95_ms,
        min_valid_samples=MIN_VALID_SAMPLES_L2,
        candidate_version=f'{candidate_version}+fault_injection',
        evaluation_scope='local_v4_fault_injection_audit',
    )

    # Assert strict L0 self-check: 14 valid + 3 non-valid MUST fail complete-denominator p95 (never dropped!)
    fault_audit_verified = (
        fault_audit_eval['verdict'] == 'FAIL'
        and fault_audit_eval['first_text_complete_denominator']['p95_unbounded'] is True
        and fault_audit_eval['counts']['valid'] == len(clean_samples)
        and fault_audit_eval['counts']['failed'] == 1
        and fault_audit_eval['counts']['timeout'] == 1
        and fault_audit_eval['counts']['missing_metric'] == 1
    )

    real_cpu_vals = [s.real_cpu_ms for s in clean_samples if s.real_cpu_ms is not None]
    tier1_cpu_vals = [s.real_cpu_ms for s in clean_samples if s.track == 'tier1_curated' and s.real_cpu_ms is not None]
    tier2_cpu_vals = [s.real_cpu_ms for s in clean_samples if s.track == 'tier2_amap' and s.real_cpu_ms is not None]

    return {
        'mode': 'local-v4',
        'contract_version': CONTRACT_VERSION,
        'candidate_version': candidate_version,
        'catalog_version': catalog.catalog_version,
        'catalog_city_count': len(catalog.city_keys),
        'catalog_place_count': catalog.place_count,
        'cost_usd': 0.0,
        'network_calls': 0,
        'legacy_planning_entry_count': bridge.legacy_planning_entry_count,
        'v4_harness_entry_count': bridge.v4_harness_entry_count,
        'tier2_amap_stub_calls': amap_stub.call_count,
        'tier2_budget_reservations': len(budget_gate.reservations),
        'tier2_budget_receipts': len(budget_gate.receipts),
        'clean_v4_benchmark': clean_eval,
        'real_local_cpu_ms': {
            'all_14_scenarios': _metric_distribution(real_cpu_vals),
            'tier1_12_scenarios': _metric_distribution(tier1_cpu_vals),
            'tier2_2_scenarios': _metric_distribution(tier2_cpu_vals),
        },
        'scenarios': scenario_rows,
        'fault_injection_audit': {
            'verified_fail_closed_denominator': fault_audit_verified,
            'injected_buckets': {'failed': 1, 'timeout': 1, 'missing_metric': 1},
            'evaluation': fault_audit_eval,
        },
        'historical_baseline_2026_12_08': HISTORICAL_BASELINE_2026_12_08,
        'l2_production_closure_required': (
            'local-v4 proves L0 contract + zero-cost deterministic v4 planner skeleton latency; '
            'closing Issue #2505 still requires >= 10 consecutive real HK Build 109 planning samples '
            'scored via `--mode evaluate-jsonl`.'
        ),
    }


# ---------------------------------------------------------------------------
# Markdown Report Renderers
# ---------------------------------------------------------------------------

def _fmt_ms(val: float | None, *, unbounded: bool = False) -> str:
    if unbounded:
        return '+inf (UNBOUNDED)'
    if val is None:
        return 'N/A'
    return f'{val:,.2f} ms'


def _fmt_delta(val: float | None, *, unbounded: bool = False) -> str:
    if unbounded:
        return '+inf (FAIL)'
    if val is None:
        return 'N/A'
    return f'{val:+,.2f} ms'


def render_evaluation_markdown(report: Mapping[str, Any]) -> str:
    """Render an L2 `#32` evaluation dict as a clean Markdown summary."""
    c = report['counts']
    ft = report['first_text_complete_denominator']
    ft_diag = report['first_text_valid_only_diagnostic']
    comp = report['complete_ms_complete_denominator']
    q_obs = report['queue_ms_observed']
    fp_obs = report['first_progress_ms_observed_not_counted_as_first_text']
    hist = report['historical_baseline_2026_12_08']

    evidence_tier = report.get('evidence_tier', 'L2')
    is_l2 = evidence_tier == 'L2' and report.get('l2_eligible', True) is True
    heading = (
        f"# Issue #2505 L2 规划类首段正文延迟评分报告（`{report['verdict']}`）"
        if is_l2 else
        f"# Issue #2505 本地/合成样本延迟评分报告（非 L2，`{evidence_tier}` / `{report['verdict']}`）"
    )
    lines = [
        heading,
        '',
        f"- **合约版本**：`{report['contract_version']}`",
        f"- **证据层级**：`{evidence_tier}`（`l2_eligible={is_l2}`，合成/本地样本数：`{report.get('synthetic_sample_count', 0)}`）",
        f"- **候选版本**：`{report['candidate_version']}`",
        f"- **评估时间（UTC）**：`{report['evaluated_at_utc']}`",
        f"- **权威判定**：**`{report['verdict']}`**（门禁：`n >= {report['min_valid_samples']}` 连续有效规划样本，完整分母 `p95 <= {report['target_p95_ms']:,.0f} ms`）",
        f"- **Spec §5 / #2467 5 秒进阶参考**：`{'PASS' if report['v4_stretch_5s_pass'] else 'NOT_MET'}`（`p50 <= 3,000 ms` 且 `p95 <= 5,000 ms`）",
        '',
        '## 一、L0 四类样本桶统计（严禁静默丢弃或 0 填充）',
        '',
        '| 样本桶 | 数量 | 占比 | 分位数处理规则 |',
        '|---|---:|---:|---|',
        f"| `valid`（有效样本；其中 `<=15s`: {c['valid_within_15s']}，`>15s`: {c['valid_over_15s']}） | {c['valid']} | {c['valid_rate'] * 100:.1f}% | 实测 `t_useful_ms`（从 `accepted_at` 含排队）进入分布 |",
        f"| `failed`（报错/失败/fail-closed） | {c['failed']} | {(c['failed'] / c['total_planning_samples'] * 100 if c['total_planning_samples'] else 0.0):.1f}% | 保留于分母 `+inf` 尾部 |",
        f"| `timeout`（超时） | {c['timeout']} | {(c['timeout'] / c['total_planning_samples'] * 100 if c['total_planning_samples'] else 0.0):.1f}% | 保留于分母 `+inf` 尾部 |",
        f"| `missing_metric`（缺关键时间戳/缺测/进度误记） | {c['missing_metric']} | {(c['missing_metric'] / c['total_planning_samples'] * 100 if c['total_planning_samples'] else 0.0):.1f}% | 保留于分母 `+inf` 尾部 |",
        f"| **规划类总样本（完整分母 `N`）** | **{c['total_planning_samples']}** | **100.0%** | 最长连续有效样本：`{c['max_consecutive_valid']}`（剔除非规划类：`{c['excluded_non_planning']}`，幂等去重：`{c.get('duplicate_lines_deduped', 0)}`） |",
        '',
        '## 二、分位数与 15,000 ms 门禁差值（含 2026-12-08 历史失败基线对照）',
        '',
        '| 指标口径 | 样本数 | P50 | P95 | P99 | 与 15,000 ms 差值 |',
        '|---|---:|---:|---:|---:|---:|',
        f"| **权威主指标：`first_text / t_useful_ms`（完整分母，含排队）** | {ft['denominator_count']} | {_fmt_ms(ft['p50_ms'], unbounded=ft['p50_unbounded'])} | **{_fmt_ms(ft['p95_ms'], unbounded=ft['p95_unbounded'])}** | {_fmt_ms(ft['p99_ms'], unbounded=ft['p99_unbounded'])} | **{_fmt_delta(report['delta_vs_15s_ms'], unbounded=ft['p95_unbounded'])}** |",
        f"| 诊断参考：`first_text`（仅 `valid` 桶，不用于放行判定） | {ft_diag['count']} | {_fmt_ms(ft_diag['p50_ms'])} | {_fmt_ms(ft_diag['p95_ms'])} | {_fmt_ms(ft_diag['p99_ms'])} | {_fmt_delta(ft_diag['p95_ms'] - report['target_p95_ms'] if ft_diag['p95_ms'] is not None else None)} |",
        f"| `queue_ms`（`accepted_at -> picked_up_at`） | {q_obs['count']} | {_fmt_ms(q_obs['p50_ms'])} | {_fmt_ms(q_obs['p95_ms'])} | {_fmt_ms(q_obs['p99_ms'])} | — |",
        f"| `first_progress_ms`（进度行，**明确不计入首段正文**） | {fp_obs['count']} | {_fmt_ms(fp_obs['p50_ms'])} | {_fmt_ms(fp_obs['p95_ms'])} | {_fmt_ms(fp_obs['p99_ms'])} | — |",
        f"| `complete_ms`（完整回答终态，完整分母） | {comp['denominator_count']} | {_fmt_ms(comp['p50_ms'], unbounded=comp['p50_unbounded'])} | {_fmt_ms(comp['p95_ms'], unbounded=comp['p95_unbounded'])} | {_fmt_ms(comp['p99_ms'], unbounded=comp['p99_unbounded'])} | — |",
        f"| 历史失败基线（`2026-12-08 plan3`，取件起、未含排队） | {hist['sample_count']} | — | {hist['first_text_ms']:,.2f} ms | — | **{hist['delta_vs_15s_ms']:+,.2f} ms (FAIL)** |",
        '',
        '## 三、判定明细',
        '',
    ]
    for r in report['reasons']:
        lines.append(f'- {r}')
    if report['non_valid_details']:
        lines.extend([
            '',
            '## 四、非有效样本单列明细（`failed` / `timeout` / `missing_metric`）',
            '',
            '| `sample_id` | 桶分类 | 原因 | `queue_ms` | `first_progress_ms` |',
            '|---|---|---|---:|---:|',
        ])
        for item in report['non_valid_details']:
            lines.append(
                f"| `{item['sample_id']}` | `{item['bucket']}` | `{item['bucket_reason']}` | "
                f"{_fmt_ms(item['queue_ms'])} | {_fmt_ms(item['first_progress_ms'])} |"
            )
    return '\n'.join(lines) + '\n'


def render_local_v4_markdown(bundle: Mapping[str, Any]) -> str:
    """Render `local-v4` benchmark bundle (14 clean scenarios + 3 fault-injection audit) as Markdown."""
    clean = bundle['clean_v4_benchmark']
    fault = bundle['fault_injection_audit']
    fault_eval = fault['evaluation']
    fault_counts = fault_eval['counts']
    fault_ft = fault_eval['first_text_complete_denominator']
    cpu = bundle['real_local_cpu_ms']
    ft = clean['first_text_complete_denominator']
    hist = bundle['historical_baseline_2026_12_08']

    lines = [
        '# M5 Issue #2505 — 本地零费用确定性 v4 规划延迟基准报告（`local-v4`）',
        '',
        f"- **合约版本**：`{bundle['contract_version']}`",
        f"- **候选版本**：`{bundle['candidate_version']}`（Tier 1 索引：`{bundle['catalog_version']}`，{bundle['catalog_city_count']} 城 / {bundle['catalog_place_count']} 已核地点）",
        f"- **外部费用 / 出网次数**：`${bundle['cost_usd']:.2f}` / `{bundle['network_calls']}` 次（100% 本地确定性，Tier 2 使用受计量门控的可控延迟 stub）",
        f"- **旧规划链零入口验证**：`legacy_planning_entry_count = {bundle['legacy_planning_entry_count']}`，`v4_harness_entry_count = {bundle['v4_harness_entry_count']}`",
        f"- **Clean 14 题基准判定**：**`{clean['verdict']}`**（`t_useful_ms` 完整分母 `p50 = {_fmt_ms(ft['p50_ms'])}`，`p95 = {_fmt_ms(ft['p95_ms'])}`，`p99 = {_fmt_ms(ft['p99_ms'])}`，与 15,000 ms 差值 **`{_fmt_delta(clean['delta_vs_15s_ms'])}`**）",
        f"- **3 题故障注入（failed/timeout/missing_metric）完整分母自检**：**`{'PASS' if fault['verified_fail_closed_denominator'] else 'FAIL'}`**（注入后 `{fault_counts['valid']}/{fault_counts['total_planning_samples']}` 有效，`p95 = {_fmt_ms(fault_ft['p95_ms'], unbounded=fault_ft['p95_unbounded'])}`，判定 `{fault_eval['verdict']}`，零静默丢弃、零 0 填充）",
        '',
        '## 一、汇总分位数对照（v4 本地实测 vs 2026-12-08 历史失败基线）',
        '',
        '| 维度 | 样本数 (`valid/total`) | P50 | P95 | P99 | 与 15,000 ms 差值 |',
        '|---|---:|---:|---:|---:|---:|',
        f"| **v4 全部 14 题（含排队 + Tier 2 Stub）** | {clean['counts']['valid']}/{clean['counts']['total_planning_samples']} | {_fmt_ms(ft['p50_ms'])} | **{_fmt_ms(ft['p95_ms'])}** | {_fmt_ms(ft['p99_ms'])} | **{_fmt_delta(clean['delta_vs_15s_ms'])}** |",
    ]
    for tr_key, label in (
        ('tier1_curated', 'Tier 1 精选快轨（12 题：含单城/跨城/约束/对比）'),
        ('tier2_amap', 'Tier 2 Amap 动态白名单（2 题：含受控 Stub RTT）'),
    ):
        tr = clean['track_breakdown'].get(tr_key)
        if tr:
            t_ft = tr['first_text_complete_denominator']
            lines.append(
                f"| {label} | {tr['valid']}/{tr['total']} | {_fmt_ms(t_ft['p50_ms'])} | "
                f"{_fmt_ms(t_ft['p95_ms'])} | {_fmt_ms(t_ft['p99_ms'])} | {_fmt_delta(tr['delta_vs_15s_ms'])} |"
            )
    lines.extend([
        f"| 纯本地真实 CPU 耗时（Tier 1 12 题） | {cpu['tier1_12_scenarios']['count']} | {_fmt_ms(cpu['tier1_12_scenarios']['p50_ms'])} | {_fmt_ms(cpu['tier1_12_scenarios']['p95_ms'])} | {_fmt_ms(cpu['tier1_12_scenarios']['p99_ms'])} | — |",
        f"| 故障注入混跑自检（{fault_counts['valid']} valid + {fault_counts['failed']} failed + {fault_counts['timeout']} timeout + {fault_counts['missing_metric']} missing） | {fault_counts['valid']}/{fault_counts['total_planning_samples']} | {_fmt_ms(fault_ft['p50_ms'], unbounded=fault_ft['p50_unbounded'])} | **{_fmt_ms(fault_ft['p95_ms'], unbounded=fault_ft['p95_unbounded'])}** | **{_fmt_ms(fault_ft['p99_ms'], unbounded=fault_ft['p99_unbounded'])}** | **{_fmt_delta(fault_eval['delta_vs_15s_ms'], unbounded=fault_ft['p95_unbounded'])}** |",
        f"| 2026-12-08 `plan3` 历史失败基线（取件起、未含排队） | 1/1 | — | {hist['first_text_ms']:,.2f} ms | — | **{hist['delta_vs_15s_ms']:+,.2f} ms (FAIL)** |",
        '',
        '## 二、14 条真实规划样题逐条明细',
        '',
        '| 样题 ID | 轨道 | 语言 | `queue_ms` | `first_progress_ms` | `t_useful_ms` (首段正文) | `complete_ms` | 真实 CPU | 紧凑向量 Tokens |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|',
    ])
    for row in bundle['scenarios']:
        lines.append(
            f"| `{row['sample_id']}` | `{row['track']}` | `{row['locale']}` | "
            f"{_fmt_ms(row['queue_ms'])} | {_fmt_ms(row['first_progress_ms'])} | "
            f"**{_fmt_ms(row['t_useful_ms'])}** | {_fmt_ms(row['complete_ms'])} | "
            f"{_fmt_ms(row['real_cpu_ms'])} | {row['compact_vector_tokens']} |"
        )
    lines.extend([
        '',
        '## 三、故障注入 3 类非有效样本单列明细',
        '',
        '| `sample_id` | 桶分类 | 判定原因 | `first_progress_ms` | `t_useful_ms` |',
        '|---|---|---|---:|---|',
    ])
    for item in fault_eval['non_valid_details']:
        lines.append(
            f"| `{item['sample_id']}` | `{item['bucket']}` | `{item['bucket_reason']}` | "
            f"{_fmt_ms(item['first_progress_ms'])} | `None (+inf tail)` |"
        )
    lines.extend([
        '',
        f"> **说明**：{bundle['l2_production_closure_required']}",
        '',
    ])
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def _write_optional(path_str: str | None, content: str) -> None:
    if not path_str:
        return
    p = Path(path_str)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding='utf-8')


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='M5 Issue #2505 planning latency L0 harness (local-v4 zero-cost benchmark & evaluate-jsonl L2 scorer).'
    )
    parser.add_argument(
        '--mode',
        choices=('local-v4', 'evaluate-jsonl'),
        required=True,
        help='`local-v4` runs deterministic zero-cost v4 benchmark; `evaluate-jsonl` scores HK/Build 109 JSONL logs.',
    )
    parser.add_argument('--input', help='Input JSONL/log file path (or "-" for stdin) for `--mode evaluate-jsonl`.')
    parser.add_argument('--candidate-version', default='Build 109', help='Candidate build/commit identifier stamped on report.')
    parser.add_argument('--target-p95-ms', type=float, default=TARGET_P95_MS, help='Authoritative #2505 p95 ceiling (ms).')
    parser.add_argument('--min-samples', type=int, default=MIN_VALID_SAMPLES_L2, help='Minimum consecutive valid planning samples.')
    parser.add_argument(
        '--tier2-stub-latency-ms',
        type=float,
        default=120.0,
        help='Simulated Tier 2 Amap stub RTT (ms) in `--mode local-v4` (strictly $0 cost).',
    )
    parser.add_argument('--json-out', help='Optional path to write full JSON output.')
    parser.add_argument('--md-out', help='Optional path to write Markdown summary.')
    parser.add_argument('--jsonl-out', help='Optional path (in `local-v4` mode) to export raw clean L0 JSONL samples.')
    parser.add_argument('--print-md', action='store_true', help='Print Markdown summary to stdout instead of JSON.')
    args = parser.parse_args(argv)

    if args.mode == 'local-v4':
        bundle = run_local_v4_benchmark(
            tier2_stub_latency_ms=args.tier2_stub_latency_ms,
            candidate_version=args.candidate_version,
            target_p95_ms=args.target_p95_ms,
        )
        json_text = json.dumps(bundle, ensure_ascii=False, indent=2) + '\n'
        md_text = render_local_v4_markdown(bundle)
        _write_optional(args.json_out, json_text)
        _write_optional(args.md_out, md_text)
        if args.jsonl_out:
            jsonl_lines = [json.dumps(row, ensure_ascii=False, separators=(',', ':')) for row in bundle['scenarios']]
            _write_optional(args.jsonl_out, '\n'.join(jsonl_lines) + '\n')
        sys.stdout.write(md_text if args.print_md else json_text)
        ok = (
            bundle['clean_v4_benchmark']['verdict'] == 'PASS'
            and bundle['fault_injection_audit']['verified_fail_closed_denominator'] is True
            and bundle['legacy_planning_entry_count'] == 0
            and bundle['cost_usd'] == 0.0
        )
        return 0 if ok else 1

    # `--mode evaluate-jsonl`
    if not args.input:
        parser.error('--input is required when --mode evaluate-jsonl')
    if args.input == '-':
        raw_lines = list(sys.stdin)
    else:
        raw_lines = Path(args.input).read_text(encoding='utf-8', errors='replace').splitlines()

    parsed = parse_jsonl_lines_detailed(raw_lines)
    report = evaluate_planning_samples(
        parsed.samples,
        target_p95_ms=args.target_p95_ms,
        min_valid_samples=args.min_samples,
        candidate_version=args.candidate_version,
        excluded_non_planning_count=parsed.excluded_non_planning,
        ignored_non_timing_lines=parsed.ignored_non_timing,
        duplicate_lines_deduped=parsed.duplicate_lines_deduped,
        evaluation_scope='l2_jsonl',
    )
    json_text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    md_text = render_evaluation_markdown(report)
    _write_optional(args.json_out, json_text)
    _write_optional(args.md_out, md_text)
    sys.stdout.write(md_text if args.print_md else json_text)

    if report['verdict'] == 'PASS' and report.get('l2_eligible') is True:
        return 0
    if report['verdict'] == 'SYNTHETIC_NOT_L2':
        return 3
    if report['verdict'] == 'INSUFFICIENT_SAMPLES':
        return 2
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
