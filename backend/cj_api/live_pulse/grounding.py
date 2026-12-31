"""Zero-breaking AnswerBlock.v2 companion sidecar (`live-pulse-overlay.1`) and
Harness v4 non-official prompt grounding (`<live_pulse_grounding>`) for Live Pulse (#2969).

Hard invariants:
- `contracts/ui/AnswerBlock-v2.schema.json` SHA-256 stays 100% untouched.
- Companion overlay is strictly capped at <= 6 places, <= 2 pills/place, <= 4096 UTF-8 bytes.
- Prompt grounding is fail-closed behind `CJ_LIVE_PULSE_GROUNDING_ENABLED`, strictly <= 320 chars,
  and explicitly labeled `[Traveler Live Pulse · Non-Official]` so community pulse never impersonates S1 rules.
- Expired signals (especially 3h `queue_band`) are always stripped before emission.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
import json
from typing import Any

from .aggregator import SummarySnapshot
from .taxonomy import (
    OVERLAY_VERSION,
    SIGNAL_DISPLAY_PRIORITY,
    BadgeState,
    SignalType,
    SignalValue,
    validate_place_id,
)

MAX_OVERLAY_PLACES = 6
MAX_OVERLAY_PILLS_PER_PLACE = 2
MAX_OVERLAY_BYTES = 4096
MAX_GROUNDING_CHARS = 320

_PRIORITY_RANK: dict[SignalType, int] = {
    st: idx for idx, st in enumerate(SIGNAL_DISPLAY_PRIORITY)
}


def _has_valid_place_id(place_id: str) -> bool:
    try:
        validate_place_id(place_id)
        return True
    except ValueError:
        return False


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _pill_tone(summary: SummarySnapshot) -> str:
    if summary.badge_state in (BadgeState.ALERT_CAUTION, BadgeState.ADMIN_OVERRIDE_LOCKED):
        if summary.dominant_value in (SignalValue.UNEXPECTEDLY_CLOSED, SignalValue.GATE_FRICTION):
            return 'caution'
    if summary.badge_state is BadgeState.MIXED_SIGNAL:
        return 'neutral'
    if summary.dominant_value in (
        SignalValue.CARD_FAILED,
        SignalValue.GT_45M,
        SignalValue.GATE_FRICTION,
        SignalValue.UNEXPECTEDLY_CLOSED,
        SignalValue.WEAK_OR_DEAD_ZONE,
    ):
        return 'caution'
    if summary.dominant_value in (
        SignalValue.CARD_OK,
        SignalValue.LT_15M,
        SignalValue.DIRECT_SCAN_OK,
        SignalValue.AVAILABLE,
        SignalValue.OPEN_CONFIRMED,
        SignalValue.SIGNAL_OK,
    ):
        return 'positive'
    return 'neutral'


def build_live_pulse_overlay(
    summaries_by_place: Mapping[str, Sequence[SummarySnapshot]],
    *,
    now_utc: datetime | None = None,
    max_places: int = MAX_OVERLAY_PLACES,
) -> dict[str, Any]:
    """Build compact `live-pulse-overlay.1` companion sidecar keyed by deterministic UUIDv5 `place_ref`."""
    now = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    cap_places = max(1, min(max_places, MAX_OVERLAY_PLACES))

    by_place_ref: dict[str, dict[str, Any]] = {}
    for place_id in sorted(summaries_by_place):
        if len(by_place_ref) >= cap_places:
            break
        if not _has_valid_place_id(place_id):
            continue
        active = [
            s for s in summaries_by_place[place_id]
            if s.is_active_at(now) and s.dominant_value is not None and _has_valid_place_id(s.place_id)
        ]
        if not active:
            continue
        active.sort(key=lambda s: (_PRIORITY_RANK.get(s.signal_type, 99), s.signal_type.value))
        selected = active[:MAX_OVERLAY_PILLS_PER_PLACE]
        weekly_verified = any(s.verified_this_week for s in active)
        weekly_n = max((s.independent_n_7d for s in active), default=0)
        place_ref_str = str(selected[0].place_ref)
        entry = {
            'place_id': selected[0].place_id,
            'verified_this_week': weekly_verified,
            'weekly_traveler_count': weekly_n,
            'pills': [
                {
                    'signal_type': s.signal_type.value,
                    'badge_state': s.badge_state.value,
                    'dominant_value': s.dominant_value.value,
                    'tone': _pill_tone(s),
                    'independent_n': s.independent_n,
                    'observed_bucket_utc': _iso_utc(s.last_bucket_utc) if s.last_bucket_utc else None,
                    'expires_at': _iso_utc(s.summary_expires_at) if s.summary_expires_at else None,
                }
                for s in selected
            ],
        }
        candidate = {
            'overlay_version': OVERLAY_VERSION,
            'generated_at': _iso_utc(now),
            'by_place_ref': {**by_place_ref, place_ref_str: entry},
        }
        encoded = json.dumps(candidate, separators=(',', ':'), ensure_ascii=True).encode('utf-8')
        if len(encoded) > MAX_OVERLAY_BYTES:
            break
        by_place_ref[place_ref_str] = entry

    return {
        'overlay_version': OVERLAY_VERSION,
        'generated_at': _iso_utc(now),
        'by_place_ref': by_place_ref,
    }


def build_live_pulse_grounding_block(
    summaries: Sequence[SummarySnapshot],
    *,
    now_utc: datetime | None = None,
    enforce_switch: bool = True,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Construct compact `<live_pulse_grounding>` prompt block (`<= 320 chars`, Non-Official tag)."""
    if enforce_switch:
        from . import live_pulse_grounding_enabled
        if not live_pulse_grounding_enabled(environ):
            return ''

    now = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    active = [
        s for s in summaries
        if s.is_active_at(now) and s.dominant_value is not None and _has_valid_place_id(s.place_id)
    ]
    if not active:
        return ''
    active.sort(key=lambda s: (_PRIORITY_RANK.get(s.signal_type, 99), s.place_id, s.signal_type.value))

    header = '<live_pulse_grounding>\n'
    footer = '\n</live_pulse_grounding>'
    lines: list[str] = []

    for s in active:
        bucket = _iso_utc(s.last_bucket_utc) if s.last_bucket_utc else 'n/a'
        line = (
            f'[Traveler Live Pulse · Non-Official · N={s.independent_n} · Bucket={bucket}] '
            f'{s.place_id}:{s.signal_type.value}={s.dominant_value.value}({s.badge_state.value})'
        )
        candidate = header + '\n'.join([*lines, line]) + footer
        if len(candidate) > MAX_GROUNDING_CHARS:
            break
        lines.append(line)

    if not lines:
        return ''
    return header + '\n'.join(lines) + footer
