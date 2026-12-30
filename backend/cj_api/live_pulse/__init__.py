"""Go2China Build 114 — Live Pulse 1-Second Crowdsourced Verification Core (#2969 / #KB42).

Strict compliance invariants:
- Default fail-closed feature switches (`CJ_LIVE_PULSE_ENABLED=0` / `'off'`). Invalid values fail closed.
- Strict 6 structured signal types × 16 closed enum values; zero free text, zero PII, zero GPS coords.
- Physical isolation from third-party map identifiers (`amap_id` / `gaode` / `autonavi` / OSM rejected).
- Permanent ADR-0020 M3 isolation: zero training-pool eligibility (`g2c_live_pulse_crowd_no_training`).
- Commercial neutrality (ADR-0018): zero commission/margin influence; 30 official-only venues protected;
  medical non-diagnostic boundary (§2.4, China emergency hotline `120`).
"""
from __future__ import annotations

import os
from collections.abc import Mapping

SWITCH_LIVE_PULSE_ENABLED = 'CJ_LIVE_PULSE_ENABLED'
SWITCH_LIVE_PULSE_GROUNDING_ENABLED = 'CJ_LIVE_PULSE_GROUNDING_ENABLED'
SWITCH_LIVE_PULSE_PUBLIC_EXPORT_ENABLED = 'CJ_LIVE_PULSE_PUBLIC_EXPORT_ENABLED'
SWITCH_OPS_LIVE_PULSE_ENABLED = 'CJ_OPS_LIVE_PULSE_ENABLED'

_ON_VALUES = frozenset({'1', 'on'})
_OFF_VALUES = frozenset({'', '0', 'off'})


def _flag_enabled(name: str, environ: Mapping[str, str] | None = None) -> bool:
    """Return True only when switch is explicitly `'1'` or `'on'`; unset/off/invalid fails closed."""
    source = os.environ if environ is None else environ
    raw = source.get(name, '0')
    if not isinstance(raw, str):
        return False
    value = raw.strip()
    if value in _ON_VALUES:
        return True
    if value in _OFF_VALUES:
        return False
    # Invalid / unrecognized switch value strictly fails closed.
    return False


def live_pulse_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Master Live Pulse switch (`CJ_LIVE_PULSE_ENABLED`, default `'0'` fail-closed)."""
    return _flag_enabled(SWITCH_LIVE_PULSE_ENABLED, environ)


def live_pulse_grounding_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Lio grounding & neutral usability weighting switch (requires master + grounding on)."""
    return live_pulse_enabled(environ) and _flag_enabled(SWITCH_LIVE_PULSE_GROUNDING_ENABLED, environ)


def live_pulse_public_export_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Public k>=5 SEO/GEO export switch (requires master + public export on)."""
    return live_pulse_enabled(environ) and _flag_enabled(SWITCH_LIVE_PULSE_PUBLIC_EXPORT_ENABLED, environ)


def ops_live_pulse_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Host OPS-LIVE-PULSE.1 Unix socket switch (`CJ_OPS_LIVE_PULSE_ENABLED`, default off)."""
    return _flag_enabled(SWITCH_OPS_LIVE_PULSE_ENABLED, environ)


from .taxonomy import (  # noqa: E402
    LIVE_PULSE_NO_TRAINING_CLAUSE,
    MEDICAL_EMERGENCY_HOTLINE,
    OPS_PROTOCOL_VERSION,
    OVERLAY_VERSION,
    PLACE_REF_NAMESPACE,
    PUBLIC_SNAPSHOT_VERSION,
    SCHEMA_VERSION,
    SIGNAL_ALLOWED_CATEGORIES,
    SIGNAL_SPECS,
    SIGNAL_VALUE_MATRIX,
    SUMMARY_VERSION,
    SUPPORTED_LOCALES,
    AnomalyRuleCode,
    AnomalySeverity,
    BadgeState,
    CanonicalPlaceIndex,
    CanonicalPlaceMeta,
    EventStatus,
    OpsAction,
    ProximityHint,
    SignalSpec,
    SignalType,
    SignalValue,
    TriggerSurface,
    assert_not_training_payload,
    contains_live_pulse_training_markers,
    localized_pill_label,
    place_ref_for,
    validate_place_id,
)
from .aggregator import (  # noqa: E402
    CONSENSUS_MIN_INDEPENDENT_N,
    CONSENSUS_MIN_RATIO_BPS,
    CONSENSUS_MIN_WEIGHTED_TOTAL,
    CONSENSUS_MIN_WILSON_BPS,
    PUBLIC_EXPORT_MIN_K,
    SHIELD_MIN_INDEPENDENT_N,
    TRUST_TIER_WEIGHTS,
    WILSON_Z_90,
    EventSample,
    SummarySnapshot,
    aggregate_events,
    compute_live_usability_adjustment,
    rank_places_with_live_pulse,
    time_decay_weight,
    wilson_lower_bound,
)
from .anomaly import (  # noqa: E402
    AnomalyCandidate,
    LivePulseAnomalyWindowTracker,
    RecentObservation,
    detect_anomalies,
)
from .crypto import (  # noqa: E402
    bucket_floor_utc,
    quarantine_bucket_cutoff,
)
from .grounding import (  # noqa: E402
    MAX_GROUNDING_CHARS,
    MAX_OVERLAY_BYTES,
    MAX_OVERLAY_PILLS_PER_PLACE,
    MAX_OVERLAY_PLACES,
    build_live_pulse_grounding_block,
    build_live_pulse_overlay,
)
from .repository import (  # noqa: E402
    InMemoryLivePulseRepository,
    LivePulseRateLimiter,
    PgLivePulseRepository,
    load_peppers_from_env,
)
from .ops_socket import (  # noqa: E402
    LivePulseOpsService,
    answer as ops_socket_answer,
)
from .routes import register_live_pulse_routes  # noqa: E402

__all__ = (
    'SWITCH_LIVE_PULSE_ENABLED',
    'SWITCH_LIVE_PULSE_GROUNDING_ENABLED',
    'SWITCH_LIVE_PULSE_PUBLIC_EXPORT_ENABLED',
    'SWITCH_OPS_LIVE_PULSE_ENABLED',
    'live_pulse_enabled',
    'live_pulse_grounding_enabled',
    'live_pulse_public_export_enabled',
    'ops_live_pulse_enabled',
    'SCHEMA_VERSION',
    'SUMMARY_VERSION',
    'OVERLAY_VERSION',
    'PUBLIC_SNAPSHOT_VERSION',
    'OPS_PROTOCOL_VERSION',
    'LIVE_PULSE_NO_TRAINING_CLAUSE',
    'MEDICAL_EMERGENCY_HOTLINE',
    'PLACE_REF_NAMESPACE',
    'SUPPORTED_LOCALES',
    'SignalType',
    'SignalValue',
    'TriggerSurface',
    'ProximityHint',
    'BadgeState',
    'EventStatus',
    'AnomalyRuleCode',
    'AnomalySeverity',
    'OpsAction',
    'SignalSpec',
    'SIGNAL_VALUE_MATRIX',
    'SIGNAL_ALLOWED_CATEGORIES',
    'SIGNAL_SPECS',
    'CanonicalPlaceMeta',
    'CanonicalPlaceIndex',
    'validate_place_id',
    'place_ref_for',
    'localized_pill_label',
    'contains_live_pulse_training_markers',
    'assert_not_training_payload',
    'TRUST_TIER_WEIGHTS',
    'WILSON_Z_90',
    'CONSENSUS_MIN_INDEPENDENT_N',
    'SHIELD_MIN_INDEPENDENT_N',
    'CONSENSUS_MIN_WEIGHTED_TOTAL',
    'CONSENSUS_MIN_RATIO_BPS',
    'CONSENSUS_MIN_WILSON_BPS',
    'PUBLIC_EXPORT_MIN_K',
    'EventSample',
    'SummarySnapshot',
    'wilson_lower_bound',
    'time_decay_weight',
    'aggregate_events',
    'compute_live_usability_adjustment',
    'rank_places_with_live_pulse',
    'AnomalyCandidate',
    'RecentObservation',
    'LivePulseAnomalyWindowTracker',
    'detect_anomalies',
    'bucket_floor_utc',
    'quarantine_bucket_cutoff',
    'MAX_GROUNDING_CHARS',
    'MAX_OVERLAY_BYTES',
    'MAX_OVERLAY_PLACES',
    'MAX_OVERLAY_PILLS_PER_PLACE',
    'build_live_pulse_overlay',
    'build_live_pulse_grounding_block',
    'LivePulseRateLimiter',
    'InMemoryLivePulseRepository',
    'PgLivePulseRepository',
    'load_peppers_from_env',
    'LivePulseOpsService',
    'ops_socket_answer',
    'register_live_pulse_routes',
)
