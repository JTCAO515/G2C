"""FastAPI routes for Live Pulse (`live-pulse.1`) — strictly fail-closed when `CJ_LIVE_PULSE_ENABLED=0`.

Endpoints:
  POST   /v1/live-pulse/votes                  1-second structured vote submission (zero free text/PII)
  POST   /v1/live-pulse/votes/{event_id}/undo  10-minute accidental-tap undo
  DELETE /v1/live-pulse/identity-salt          Instant per-account salt rotation (crypto-shredding)
  GET    /v1/live-pulse/summaries              Batch hydration by place_ids or place_refs (ETag, <=50)
  GET    /v1/public/live-pulse/export          Public SEO/GEO k>=5 sanitized export (dual-gated)
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Literal
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from cj_strict_json import reject_duplicates

from ..public_launch_runtime import extract_client_ip
from . import (
    live_pulse_enabled,
    live_pulse_public_export_enabled,
)
from .aggregator import SummarySnapshot
from .crypto import SHANGHAI_TZ
from .repository import (
    LivePulseError,
    LivePulseRateLimiter,
    LivePulseRepository,
)
from .taxonomy import (
    EVENT_ID_RE,
    PUBLIC_SNAPSHOT_VERSION,
    SCHEMA_VERSION,
    SIGNAL_ALLOWED_CATEGORIES,
    SIGNAL_SPECS,
    SUMMARY_VERSION,
    ProximityHint,
    SignalType,
    SignalValue,
    TriggerSurface,
    place_ref_for,
    validate_signal_pair,
)

MAX_VOTE_BODY_BYTES = 2048
MAX_BATCH_PLACES = 50


class VoteRequestBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    schema_version: Literal['live-pulse.1']
    place_id: str = Field(min_length=7, max_length=96)
    signal_type: str
    signal_value: str
    trigger_surface: str
    proximity_hint: str = ProximityHint.UNKNOWN.value
    client_queued_age_seconds: int = Field(default=0, ge=0, le=86400)


class UndoRequestBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    undo_token: str = Field(min_length=16, max_length=128)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _bearer_token(request: Request) -> str | None:
    auth = request.headers.get('authorization') or ''
    if not auth.lower().startswith('bearer '):
        return None
    token = auth[7:].strip()
    return token if token else None


def _client_ip(request: Request) -> str:
    return extract_client_ip(
        request.headers,
        request.client.host if request.client else None,
    )


def _error_response(status_code: int, code: str, *, retry_after: int | None = None) -> JSONResponse:
    headers = {'Cache-Control': 'no-store'}
    if retry_after is not None:
        headers['Retry-After'] = str(max(1, int(retry_after)))
    return JSONResponse({'version': SCHEMA_VERSION, 'error': code}, status_code=status_code, headers=headers)


def _parse_json_strict(raw: bytes, max_bytes: int) -> dict[str, Any]:
    if not raw or len(raw) > max_bytes:
        raise LivePulseError('invalid_body_size', 400)
    try:
        parsed = json.loads(
            raw.decode('utf-8'),
            object_pairs_hook=reject_duplicates(ValueError, 'duplicate_json_key'),
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise LivePulseError('invalid_json', 400) from exc
    if type(parsed) is not dict:
        raise LivePulseError('invalid_json_object', 400)
    return parsed


def _summary_item_payload(place_id: str, summaries: list[SummarySnapshot]) -> dict[str, Any]:
    weekly_verified = any(s.verified_this_week for s in summaries)
    weekly_n = max((s.independent_n_7d for s in summaries), default=0)
    return {
        'place_id': place_id,
        'place_ref': str(place_ref_for(place_id)),
        'verified_this_week': weekly_verified,
        'weekly_traveler_count': weekly_n,
        'signals': [
            {
                'signal_type': s.signal_type.value,
                'badge_state': s.badge_state.value,
                'dominant_value': s.dominant_value.value if s.dominant_value else None,
                'independent_n': s.independent_n,
                'consensus_ratio_bps': s.consensus_ratio_bps,
                'observed_bucket_utc': _iso_utc(s.last_bucket_utc) if s.last_bucket_utc else None,
                'expires_at': _iso_utc(s.summary_expires_at) if s.summary_expires_at else None,
            }
            for s in summaries
        ],
    }


def _helped_bucket(independent_n: int) -> str:
    if independent_n >= 50:
        return '50+'
    if independent_n >= 10:
        return '10+'
    return '1+'


def _default_scope_resolver(boundary: Any) -> Callable[[str], tuple[str, int]] | None:
    if boundary is None:
        return None
    checker = getattr(boundary, 'checker', None)
    if checker is None:
        return None

    def _resolve(token: str) -> tuple[str, int]:
        decision = checker.check(token)
        principal = getattr(decision, 'principal', None)
        allowed = getattr(decision, 'allowed', False)
        if not allowed or principal is None:
            raise LivePulseError('unauthorized', 401)
        scope = f'local:{principal.issuer}:{principal.subject}'
        return scope, 2

    return _resolve


def register_live_pulse_routes(
    app: FastAPI,
    *,
    boundary: Any = None,
    repository: LivePulseRepository | None = None,
    scope_resolver: Callable[[str], tuple[str, int]] | None = None,
    limiter: LivePulseRateLimiter | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> None:
    """Mount all 5 Live Pulse routes (100% fail-closed 404 while `CJ_LIVE_PULSE_ENABLED` is off)."""
    rate_limiter = limiter if limiter is not None else LivePulseRateLimiter()
    resolver = scope_resolver if scope_resolver is not None else _default_scope_resolver(boundary)
    now_fn = clock or (lambda: datetime.now(timezone.utc))

    def _require_enabled() -> JSONResponse | None:
        if not live_pulse_enabled(environ):
            return _error_response(404, 'live_pulse_disabled')
        if repository is None:
            return _error_response(503, 'live_pulse_unconfigured')
        return None

    def _authenticate(request: Request) -> tuple[str, int]:
        token = _bearer_token(request)
        if token is None or resolver is None:
            raise LivePulseError('unauthorized', 401)
        return resolver(token)

    @app.post('/v1/live-pulse/votes')
    async def post_live_pulse_vote(request: Request):
        blocked = _require_enabled()
        if blocked is not None:
            return blocked
        try:
            scope, base_tier = await run_in_threadpool(_authenticate, request)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except Exception:
            return _error_response(401, 'unauthorized')

        raw = await request.body()
        try:
            parsed = _parse_json_strict(raw, MAX_VOTE_BODY_BYTES)
            body = VoteRequestBody.model_validate(parsed)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except ValidationError:
            return _error_response(400, 'invalid_payload')

        # Validate closed enums & all 422 domain constraints BEFORE touching rate-limit quotas.
        try:
            st = SignalType(body.signal_type)
            sv = SignalValue(body.signal_value)
        except ValueError:
            return _error_response(422, 'invalid_signal_enum')
        try:
            validate_signal_pair(st, sv)
        except ValueError as exc:
            return _error_response(422, str(exc))
        try:
            surface = TriggerSurface(body.trigger_surface)
            ProximityHint(body.proximity_hint)
        except ValueError:
            return _error_response(400, 'invalid_trigger_or_proximity')

        meta = repository.place_index.get(body.place_id)
        if meta is None:
            return _error_response(422, 'unknown_place_id')
        if meta.category not in SIGNAL_ALLOWED_CATEGORIES[st]:
            return _error_response(422, 'signal_category_mismatch')
        spec = SIGNAL_SPECS[st]
        if body.client_queued_age_seconds < 0 or body.client_queued_age_seconds > spec.max_offline_age_seconds:
            return _error_response(422, 'offline_event_too_stale')

        now = now_fn().astimezone(timezone.utc)
        ip_addr = _client_ip(request)
        try:
            impossible_velocity = rate_limiter.check_and_record(
                account_key=scope,
                city_slug=meta.city_slug,
                ip_addr=ip_addr,
                now_utc=now,
            )
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code, retry_after=exc.retry_after)

        # Never allow client proximity_hint to elevate trust_tier; impossible velocity downgrades to 1.
        effective_tier = 1 if impossible_velocity else max(1, min(3, int(base_tier)))
        device_token = (request.headers.get('x-g2c-device-token') or '').strip()

        try:
            result = await run_in_threadpool(
                repository.submit_vote,
                scope=scope,
                place_id=body.place_id,
                signal_type=st,
                signal_value=sv,
                trigger_surface=surface,
                trust_tier=effective_tier,
                device_token=device_token,
                client_queued_age_seconds=body.client_queued_age_seconds,
                now_utc=now,
            )
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code, retry_after=exc.retry_after)

        if result.outcome == 'idempotent_noop':
            return JSONResponse(
                {
                    'version': SCHEMA_VERSION,
                    'outcome': 'idempotent_noop',
                    'event_id': result.event_id,
                    'place_id': result.place_id,
                    'signal_type': result.signal_type.value,
                    'signal_value': result.signal_value.value,
                },
                status_code=200,
                headers={'Cache-Control': 'no-store'},
            )

        return JSONResponse(
            {
                'version': SCHEMA_VERSION,
                'outcome': 'recorded',
                'event_id': result.event_id,
                'place_id': result.place_id,
                'signal_type': result.signal_type.value,
                'signal_value': result.signal_value.value,
                'time_bucket_utc': _iso_utc(result.time_bucket_utc),
                'expires_at': _iso_utc(result.expires_at),
                'undo_token': result.undo_token,
                'undo_expires_in_seconds': result.undo_expires_in_seconds,
                'updated_summary': {
                    'badge_state': result.summary.badge_state.value,
                    'dominant_value': result.summary.dominant_value.value if result.summary.dominant_value else None,
                    'independent_n': result.summary.independent_n,
                    'verified_this_week': result.summary.verified_this_week,
                },
                'community_impact_hint': {
                    'helped_travelers_bucket': _helped_bucket(result.summary.independent_n),
                },
            },
            status_code=201,
            headers={'Cache-Control': 'no-store'},
        )

    @app.post('/v1/live-pulse/votes/{event_id}/undo')
    async def post_live_pulse_undo(event_id: str, request: Request):
        blocked = _require_enabled()
        if blocked is not None:
            return blocked
        if EVENT_ID_RE.fullmatch(event_id) is None:
            return _error_response(400, 'invalid_event_id')
        try:
            scope, _ = await run_in_threadpool(_authenticate, request)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except Exception:
            return _error_response(401, 'unauthorized')

        raw = await request.body()
        try:
            parsed = _parse_json_strict(raw, 512)
            body = UndoRequestBody.model_validate(parsed)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except ValidationError:
            return _error_response(400, 'invalid_payload')

        try:
            summary = await run_in_threadpool(
                repository.undo_vote,
                scope=scope,
                event_id=event_id,
                undo_token=body.undo_token,
                now_utc=now_fn().astimezone(timezone.utc),
            )
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)

        return JSONResponse(
            {
                'version': SCHEMA_VERSION,
                'outcome': 'undone',
                'event_id': event_id,
                'updated_summary': {
                    'badge_state': summary.badge_state.value,
                    'dominant_value': summary.dominant_value.value if summary.dominant_value else None,
                    'independent_n': summary.independent_n,
                    'verified_this_week': summary.verified_this_week,
                },
            },
            status_code=200,
            headers={'Cache-Control': 'no-store'},
        )

    @app.delete('/v1/live-pulse/identity-salt')
    async def delete_live_pulse_identity_salt(request: Request):
        blocked = _require_enabled()
        if blocked is not None:
            return blocked
        try:
            scope, _ = await run_in_threadpool(_authenticate, request)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except Exception:
            return _error_response(401, 'unauthorized')

        rotated_at = await run_in_threadpool(
            repository.rotate_identity_salt,
            scope=scope,
            now_utc=now_fn().astimezone(timezone.utc),
        )
        return JSONResponse(
            {'version': SCHEMA_VERSION, 'status': 'rotated', 'rotated_at': _iso_utc(rotated_at)},
            status_code=200,
            headers={'Cache-Control': 'no-store'},
        )

    @app.get('/v1/live-pulse/summaries')
    async def get_live_pulse_summaries(request: Request):
        blocked = _require_enabled()
        if blocked is not None:
            return blocked
        try:
            scope, _ = await run_in_threadpool(_authenticate, request)
        except LivePulseError as exc:
            return _error_response(exc.status_code, exc.code)
        except Exception:
            return _error_response(401, 'unauthorized')

        qp = request.query_params
        raw_ids = (qp.get('place_ids') or '').strip()
        raw_refs = (qp.get('place_refs') or '').strip()
        if bool(raw_ids) == bool(raw_refs):
            return _error_response(400, 'provide_exactly_one_of_place_ids_or_place_refs')

        place_ids: list[str] = []
        place_refs: list[UUID] = []
        if raw_ids:
            place_ids = [item.strip() for item in raw_ids.split(',') if item.strip()]
            if not place_ids or len(place_ids) > MAX_BATCH_PLACES:
                return _error_response(400, 'invalid_batch_size')
        else:
            raw_list = [item.strip() for item in raw_refs.split(',') if item.strip()]
            if not raw_list or len(raw_list) > MAX_BATCH_PLACES:
                return _error_response(400, 'invalid_batch_size')
            try:
                place_refs = [UUID(item) for item in raw_list]
            except ValueError:
                return _error_response(400, 'invalid_place_ref_uuid')

        now = now_fn().astimezone(timezone.utc)
        grouped = await run_in_threadpool(
            repository.get_summaries,
            scope=scope,
            place_ids=place_ids,
            place_refs=place_refs,
            now_utc=now,
        )
        items = [_summary_item_payload(pid, snaps) for pid, snaps in grouped.items()]
        payload = {
            'version': SUMMARY_VERSION,
            'generated_at': _iso_utc(now),
            'items': items,
        }
        digest = hashlib.sha256(
            json.dumps(items, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()[:16]
        etag = f'W/"lp-{digest}"'
        if request.headers.get('if-none-match') == etag:
            return Response(status_code=304, headers={
                'ETag': etag,
                'Cache-Control': 'private, max-age=60',
            })
        return JSONResponse(
            payload,
            status_code=200,
            headers={
                'ETag': etag,
                'Cache-Control': 'private, max-age=60',
            },
        )

    @app.get('/v1/public/live-pulse/export')
    async def get_public_live_pulse_export(request: Request):
        if not live_pulse_public_export_enabled(environ):
            return _error_response(404, 'live_pulse_public_export_disabled')
        if repository is None:
            return _error_response(503, 'live_pulse_unconfigured')

        now = now_fn().astimezone(timezone.utc)
        snaps = await run_in_threadpool(repository.export_public_k5, now_utc=now)
        by_place: dict[str, dict[str, Any]] = {}
        for snap in snaps:
            # Double fail-closed k>=5 gate at the API serialization boundary.
            if snap.independent_n_90d < 5 or snap.dominant_value is None:
                continue
            meta = repository.place_index.get(snap.place_id)
            if meta is None:
                continue
            entry = by_place.setdefault(snap.place_id, {
                'place_id': snap.place_id,
                'city': snap.city_slug,
                'category': meta.category,
                'official_only': meta.official_only,
                'verified_this_week': False,
                'signals': [],
            })
            if snap.verified_this_week:
                entry['verified_this_week'] = True
            obs_day = (
                snap.last_bucket_utc.astimezone(SHANGHAI_TZ).strftime('%Y-%m-%d')
                if snap.last_bucket_utc else now.astimezone(SHANGHAI_TZ).strftime('%Y-%m-%d')
            )
            entry['signals'].append({
                'signal_type': snap.signal_type.value,
                'badge_state': snap.badge_state.value,
                'dominant_value': snap.dominant_value.value,
                'independent_travelers_90d': snap.independent_n_90d,
                'consensus_ratio_bps': snap.consensus_ratio_bps,
                'last_observed_day': obs_day,
            })

        return JSONResponse(
            {
                'schema_version': PUBLIC_SNAPSHOT_VERSION,
                'evidence_type': 'community_experience',
                'source_tier': 'S3',
                'k_anonymity_min_travelers': 5,
                'generated_on': now.strftime('%Y-%m-%d'),
                'generated_at_utc': _iso_utc(now),
                'places': list(by_place.values()),
            },
            status_code=200,
            headers={
                'Cache-Control': 'public, max-age=900, s-maxage=900',
                'X-Content-Type-Options': 'nosniff',
            },
        )
