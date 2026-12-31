"""APNS-LIVE-ACTIVITY.2 contract builder, ES256 JWT signer & fail-closed dry-run validator.

Supports:
  - APNs Alert Push (`apns-push-type: alert`, topic `space.go2china.app`)
  - Live Activity Push-to-Start (`apns-push-type: liveactivity`, `event: "start"`,
    topic `space.go2china.app.push-type.liveactivity`)
  - Live Activity Remote Update & End (`event: "update" | "end"`)
  - ES256 JWT token signing cached for 45 minutes (Apple 20-60 min window)
  - Hard 4,096-byte payload cap, Zero-PII enforcement, and 410 Unregistered token revocation
  - Default `dry_run=True` and fail-closed switches (`$0` real network/paid API spend)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import time
from typing import Any, Callable, Literal, Mapping

import jwt

from .pii_guard import (
    MAX_APNS_PAYLOAD_BYTES,
    Proactive2PrivacyError,
    assert_zero_pii_payload,
    validate_deep_link,
    validate_gate_code,
    validate_platform_color,
    validate_proactive_route_key,
    validate_transit_code,
)
from .registry import PROACTIVE2_LIVE_ACTIVITY_VERSION, PriorityLevel, normalize_proactive_locale

APNS_BUNDLE_ID = 'space.go2china.app'
APNS_LIVE_ACTIVITY_TOPIC = f'{APNS_BUNDLE_ID}.push-type.liveactivity'
APNS_PROD_HOST = 'https://api.push.apple.com'
APNS_SANDBOX_HOST = 'https://api.sandbox.push.apple.com'
APNS_JWT_REFRESH_SECONDS = 45 * 60  # 45m (strictly inside Apple 20m..60m bounds)

ApnsEnv = Literal['production', 'sandbox']
LiveActivityEventKind = Literal['start', 'update', 'end']

_APNS_TOKEN_RE = re.compile(r'^[0-9a-fA-F]{64,256}$', re.ASCII)
_ALLOWED_LA_KINDS = frozenset((
    'next_stop',
    'transit_countdown',
    'visa_stay_countdown',
    'attraction_entry',
    'pickup_arrival',
    'layover_turnback',
))


class ApnsContractError(ValueError):
    """Raised fail-closed when an APNs request violates APNS-LIVE-ACTIVITY.2 invariants."""


@dataclass(frozen=True)
class ApnsAuthConfig:
    key_id: str
    team_id: str
    private_key_pem: str = field(repr=False)


class ApnsTokenProvider:
    """ES256 JWT bearer signer with 45-minute in-memory token reuse (clock-rollback safe)."""

    def __init__(self, config: ApnsAuthConfig, *, clock: Callable[[], float] = time.time) -> None:
        if not config.key_id.strip() or not config.team_id.strip() or 'PRIVATE KEY' not in config.private_key_pem:
            raise ApnsContractError('invalid APNs auth configuration')
        self._config = config
        self._clock = clock
        self._cached_token: str | None = None
        self._cached_at: float = 0.0

    def get_bearer_token(self) -> str:
        now = self._clock()
        elapsed = now - self._cached_at
        if self._cached_token is not None and 0.0 <= elapsed < APNS_JWT_REFRESH_SECONDS:
            return self._cached_token
        iat = int(now)
        token = jwt.encode(
            {'iss': self._config.team_id, 'iat': iat},
            self._config.private_key_pem,
            algorithm='ES256',
            headers={'alg': 'ES256', 'kid': self._config.key_id},
        )
        self._cached_token = token if isinstance(token, str) else token.decode('ascii')
        self._cached_at = now
        return self._cached_token


@dataclass(frozen=True)
class ApnsEnvelope:
    """Validated wire-ready APNs HTTP/2 envelope (never exposes device token or bearer JWT in repr)."""

    contract_version: str
    endpoint_url: str = field(repr=False)
    device_token_sha16: str
    headers: Mapping[str, str] = field(repr=False)
    payload: Mapping[str, Any] = field(repr=False)
    payload_bytes: bytes = field(repr=False)
    push_type: Literal['alert', 'liveactivity']
    event_kind: LiveActivityEventKind | None = None

    def __repr__(self) -> str:
        return (
            f'ApnsEnvelope(contract_version={self.contract_version!r}, '
            f'push_type={self.push_type!r}, event_kind={self.event_kind!r}, '
            f'device_token_sha16={self.device_token_sha16!r}, bytes={len(self.payload_bytes)})'
        )


@dataclass(frozen=True)
class ApnsDispatchResult:
    status: Literal['dry_run_valid', 'dispatched', 'retryable_failure', 'token_revoked', 'dead_letter']
    http_status: int | None
    apns_id: str | None
    revoke_token: bool
    reason: str
    envelope_bytes: int


def collapse_id_for_key(key: str) -> str:
    return hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]


def validate_apns_device_token(token: str) -> str:
    if not isinstance(token, str) or not _APNS_TOKEN_RE.fullmatch(token.strip()):
        raise ApnsContractError('invalid APNs device token format')
    return token.strip().lower()


def validate_live_activity_content_state(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and sanitize `LioJourneyLiveActivityContentState` v2 (5-color HSR + backward compat)."""
    if not isinstance(raw, Mapping):
        raise ApnsContractError('content-state must be a mapping')
    kind = str(raw.get('kind', ''))
    if kind not in _ALLOWED_LA_KINDS:
        raise ApnsContractError(f'unsupported live activity kind: {kind!r}')

    primary_title = str(raw.get('primaryTitle', '')).strip()
    if not primary_title or len(primary_title) > 48:
        raise ApnsContractError('primaryTitle must be 1..48 chars')

    secondary_raw = raw.get('secondarySubtitle')
    secondary = None if secondary_raw is None else str(secondary_raw).strip()[:64] or None
    transit_code = validate_transit_code(raw.get('transitCode'))
    progress = float(raw.get('progress', 0.0))
    progress = max(0.0, min(1.0, progress)) if math.isfinite(progress) else 0.0
    deep_link = validate_deep_link(str(raw.get('deepLinkPath', '')))
    platform_color = validate_platform_color(raw.get('platformColor'))
    gate_code = validate_gate_code(raw.get('gateCode'))
    route_key = validate_proactive_route_key(raw.get('proactiveRouteKey'))
    manual_lane_hint = bool(raw.get('manualLaneHint', False))

    sanitized = {
        'kind': kind,
        'primaryTitle': primary_title,
        'secondarySubtitle': secondary,
        'transitCode': transit_code,
        'progress': progress,
        'countdownTargetEpoch': raw.get('countdownTargetEpoch'),
        'countdownLabel': str(raw.get('countdownLabel', ''))[:24],
        'remainingStayDays': max(0, int(raw.get('remainingStayDays', 0))),
        'isStayOverdue': bool(raw.get('isStayOverdue', False)),
        'overdueDays': max(0, int(raw.get('overdueDays', 0))),
        'languageCode': normalize_proactive_locale(str(raw.get('languageCode', 'en'))),
        'deepLinkPath': deep_link,
        'updatedAtEpoch': int(raw.get('updatedAtEpoch', 0)),
        'platformColor': platform_color,
        'gateCode': gate_code,
        'manualLaneHint': manual_lane_hint,
        'proactiveRouteKey': route_key,
    }
    assert_zero_pii_payload(sanitized, context='apns.content_state')
    return sanitized


def _serialize_and_check_budget(payload: Mapping[str, Any]) -> bytes:
    assert_zero_pii_payload(payload, context='apns.payload')
    try:
        raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except ValueError as exc:
        raise ApnsContractError(f'non-JSON-safe numeric value in APNs payload: {exc}') from exc
    if len(raw) > MAX_APNS_PAYLOAD_BYTES:
        raise ApnsContractError(f'APNs payload exceeds 4096 bytes ({len(raw)} bytes)')
    return raw


def build_alert_envelope(
    *,
    device_token: str,
    apns_env: ApnsEnv,
    scenario_id: str,
    dedupe_key: str,
    priority: PriorityLevel,
    expires_at: datetime,
    title_loc_key: str,
    body_loc_key: str,
    g2c_payload: Mapping[str, Any],
    title_loc_args: tuple[str, ...] = (),
    body_loc_args: tuple[str, ...] = (),
    interruption_level: Literal['passive', 'active', 'time-sensitive'] = 'active',
    bearer_token: str | None = None,
) -> ApnsEnvelope:
    token = validate_apns_device_token(device_token)
    deep_link = validate_deep_link(str(g2c_payload.get('deep_link', '')))
    safe_g2c = dict(g2c_payload)
    safe_g2c['deep_link'] = deep_link

    alert: dict[str, Any] = {
        'title-loc-key': title_loc_key,
        'loc-key': body_loc_key,
    }
    if title_loc_args:
        alert['title-loc-args'] = list(title_loc_args)
    if body_loc_args:
        alert['loc-args'] = list(body_loc_args)

    body = {
        'aps': {
            'alert': alert,
            'sound': 'default',
            'interruption-level': interruption_level,
            'thread-id': f'g2c.proactive.{scenario_id.lower()}',
        },
        'g2c': safe_g2c,
    }
    payload_bytes = _serialize_and_check_budget(body)
    host = APNS_PROD_HOST if apns_env == 'production' else APNS_SANDBOX_HOST
    headers: dict[str, str] = {
        'apns-topic': APNS_BUNDLE_ID,
        'apns-push-type': 'alert',
        'apns-priority': '10' if priority in ('P0', 'P1') else '5',
        'apns-expiration': str(int(expires_at.timestamp())),
        'apns-collapse-id': collapse_id_for_key(dedupe_key),
    }
    if bearer_token:
        headers['authorization'] = f'bearer {bearer_token}'
    return ApnsEnvelope(
        contract_version=PROACTIVE2_LIVE_ACTIVITY_VERSION,
        endpoint_url=f'{host}/3/device/{token}',
        device_token_sha16=hashlib.sha256(token.encode('ascii')).hexdigest()[:16],
        headers=headers,
        payload=body,
        payload_bytes=payload_bytes,
        push_type='alert',
        event_kind=None,
    )


def build_live_activity_envelope(
    *,
    device_token: str,
    apns_env: ApnsEnv,
    event_kind: LiveActivityEventKind,
    activity_id: str,
    dedupe_key: str,
    priority: PriorityLevel,
    timestamp: datetime,
    expires_at: datetime,
    content_state: Mapping[str, Any],
    stale_date: datetime | None = None,
    dismissal_date: datetime | None = None,
    alert_title_loc_key: str | None = None,
    alert_body_loc_key: str | None = None,
    alert_title_args: tuple[str, ...] = (),
    alert_body_args: tuple[str, ...] = (),
    bearer_token: str | None = None,
) -> ApnsEnvelope:
    token = validate_apns_device_token(device_token)
    clean_state = validate_live_activity_content_state(content_state)
    if not activity_id or not re.fullmatch(r'^[A-Za-z0-9_.-]{1,64}$', activity_id):
        raise ApnsContractError('invalid activity_id')

    aps: dict[str, Any] = {
        'timestamp': int(timestamp.timestamp()),
        'event': event_kind,
        'content-state': clean_state,
    }
    if stale_date is not None:
        aps['stale-date'] = int(stale_date.timestamp())
    if dismissal_date is not None:
        aps['dismissal-date'] = int(dismissal_date.timestamp())
    if event_kind == 'start':
        aps['attributes-type'] = 'LioJourneyActivityAttributes'
        aps['attributes'] = {
            'activityID': activity_id,
            'kind': clean_state['kind'],
            'surfaceLabel': 'Go2China',
        }
        if alert_title_loc_key and alert_body_loc_key:
            alert: dict[str, Any] = {
                'title-loc-key': alert_title_loc_key,
                'loc-key': alert_body_loc_key,
            }
            if alert_title_args:
                alert['title-loc-args'] = list(alert_title_args)
            if alert_body_args:
                alert['loc-args'] = list(alert_body_args)
            aps['alert'] = alert

    body = {'aps': aps}
    payload_bytes = _serialize_and_check_budget(body)
    host = APNS_PROD_HOST if apns_env == 'production' else APNS_SANDBOX_HOST
    collapse_source = dedupe_key if event_kind == 'start' else activity_id
    headers: dict[str, str] = {
        'apns-topic': APNS_LIVE_ACTIVITY_TOPIC,
        'apns-push-type': 'liveactivity',
        'apns-priority': '10' if priority in ('P0', 'P1') else '5',
        'apns-expiration': str(int(expires_at.timestamp())),
        'apns-collapse-id': collapse_id_for_key(collapse_source),
    }
    if bearer_token:
        headers['authorization'] = f'bearer {bearer_token}'
    return ApnsEnvelope(
        contract_version=PROACTIVE2_LIVE_ACTIVITY_VERSION,
        endpoint_url=f'{host}/3/device/{token}',
        device_token_sha16=hashlib.sha256(token.encode('ascii')).hexdigest()[:16],
        headers=headers,
        payload=body,
        payload_bytes=payload_bytes,
        push_type='liveactivity',
        event_kind=event_kind,
    )


def validate_envelope_dry_run(envelope: ApnsEnvelope) -> ApnsDispatchResult:
    """Strictly validate an APNs envelope offline with ZERO network calls."""
    if len(envelope.payload_bytes) > MAX_APNS_PAYLOAD_BYTES:
        raise ApnsContractError('payload exceeds 4096 bytes')
    assert_zero_pii_payload(envelope.payload, context='apns.dry_run')
    expected_topic = APNS_LIVE_ACTIVITY_TOPIC if envelope.push_type == 'liveactivity' else APNS_BUNDLE_ID
    if envelope.headers.get('apns-topic') != expected_topic:
        raise ApnsContractError(f'topic mismatch: expected {expected_topic}')
    if envelope.headers.get('apns-push-type') != envelope.push_type:
        raise ApnsContractError('push-type header mismatch')
    if envelope.headers.get('apns-priority') not in ('5', '10'):
        raise ApnsContractError('invalid apns-priority')
    if len(envelope.headers.get('apns-collapse-id', '')) != 32:
        raise ApnsContractError('apns-collapse-id must be 32-char sha256 prefix')
    if envelope.push_type == 'liveactivity':
        aps = envelope.payload.get('aps') or {}
        if aps.get('event') == 'start':
            if aps.get('attributes-type') != 'LioJourneyActivityAttributes':
                raise ApnsContractError('missing LioJourneyActivityAttributes on Push-to-Start')
            attrs = aps.get('attributes') or {}
            if not attrs.get('activityID'):
                raise ApnsContractError('missing activityID on Push-to-Start')
    return ApnsDispatchResult(
        status='dry_run_valid',
        http_status=None,
        apns_id=None,
        revoke_token=False,
        reason='validated_offline_zero_network',
        envelope_bytes=len(envelope.payload_bytes),
    )


# Injectable HTTP transport signature: `(url, headers, payload_bytes) -> (status_code, response_headers, reason_text)`
TransportFn = Callable[[str, Mapping[str, str], bytes], tuple[int, Mapping[str, str], str]]


class ApnsDryRunDispatcher:
    """APNs dispatcher defaulting strictly to offline `dry_run=True` ($0 external spend)."""

    def __init__(self, *, dry_run: bool = True, transport: TransportFn | None = None) -> None:
        self._dry_run = dry_run
        self._transport = transport

    def send(self, envelope: ApnsEnvelope) -> ApnsDispatchResult:
        dry_result = validate_envelope_dry_run(envelope)
        if self._dry_run or self._transport is None:
            return dry_result

        status_code, resp_headers, reason = self._transport(
            envelope.endpoint_url,
            envelope.headers,
            envelope.payload_bytes,
        )
        apns_id = resp_headers.get('apns-id')
        if status_code == 200:
            return ApnsDispatchResult(
                status='dispatched',
                http_status=200,
                apns_id=apns_id,
                revoke_token=False,
                reason='ok',
                envelope_bytes=len(envelope.payload_bytes),
            )
        if status_code == 410 or (status_code == 400 and 'BadDeviceToken' in reason):
            return ApnsDispatchResult(
                status='token_revoked',
                http_status=status_code,
                apns_id=apns_id,
                revoke_token=True,
                reason=reason or 'Unregistered',
                envelope_bytes=len(envelope.payload_bytes),
            )
        if status_code in (429, 500, 503):
            return ApnsDispatchResult(
                status='retryable_failure',
                http_status=status_code,
                apns_id=apns_id,
                revoke_token=False,
                reason=reason or f'http_{status_code}',
                envelope_bytes=len(envelope.payload_bytes),
            )
        return ApnsDispatchResult(
            status='dead_letter',
            http_status=status_code,
            apns_id=apns_id,
            revoke_token=False,
            reason=reason or f'http_{status_code}',
            envelope_bytes=len(envelope.payload_bytes),
        )
