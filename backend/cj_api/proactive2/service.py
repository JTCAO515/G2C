"""High-level Proactive 2.0 orchestration service (in-memory & contract-ready).

Coordinates:
  - Fail-closed `Proactive2Switches` enforcement (`CJ_PROACTIVE_2_ENABLED=0` default)
  - `PROACTIVE-TOKENS.2` device token registration, 410 auto-revocation & atomic account erasure
  - Per-account preferences, quiet hours, one-tap `mute_kind` & `X-Lio-Muted-Reminders` headers
  - Idempotent `(scope, dedupe_key)` event outbox + dry-run/injectable APNs dispatch
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import re
from typing import Any, Literal, Mapping

from .apns import (
    ApnsDispatchResult,
    ApnsDryRunDispatcher,
    ApnsEnv,
    build_alert_envelope,
    build_live_activity_envelope,
    validate_apns_device_token,
)
from .pii_guard import (
    Proactive2PrivacyError,
    assert_zero_pii_payload,
    generate_event_id,
    generate_token_id,
)
from .registry import (
    PROACTIVE2_TOKENS_VERSION,
    SCENARIO_REGISTRY,
    ScenarioID,
    normalize_proactive_locale,
)
from .rules import ProactiveCandidate
from .state_machine import (
    DeliveryChannel,
    DispatchHistoryRecord,
    EventState,
    MAX_RETRY_ATTEMPTS,
    UserProactivePreferences,
    assert_valid_transition,
    ensure_beijing_dt,
    evaluate_delivery_gate,
)
from .switches import Proactive2Switches

TokenKind = Literal['alert', 'live_activity_push_to_start', 'live_activity_update']
_INSTALL_HASH_RE = re.compile(r'^[0-9a-f]{32,64}$', re.ASCII)


@dataclass
class DeviceTokenRecord:
    token_id: str
    scope: str
    device_install_hash: str
    token_kind: TokenKind
    activity_id: str | None
    apns_token: str | None
    apns_env: ApnsEnv
    locale: str
    utc_offset_minutes: int
    last_seen_at: datetime
    revoked_at: datetime | None = None
    erased_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.erased_at is None and self.apns_token is not None


@dataclass
class ProactiveEventRecord:
    event_id: str
    scope: str
    scenario_id: ScenarioID
    dedupe_key: str
    priority: Literal['P0', 'P1', 'P2', 'P3']
    state: EventState
    delivery_channel: DeliveryChannel
    payload: dict[str, Any]
    scheduled_at: datetime
    expires_at: datetime
    dispatched_at: datetime | None = None
    attempt_count: int = 0
    apns_id: str | None = None
    feedback_action: Literal['actioned', 'dismissed', 'muted_kind'] | None = None
    feedback_at: datetime | None = None
    erased_at: datetime | None = None
    reason: str = ''
    suggest_in_app_downgrade: bool = False
    bypass_quiet_hours: bool = False


class Proactive2Service:
    """Deterministic Proactive 2.0 orchestrator with fail-closed gates and zero-PII enforcement."""

    def __init__(
        self,
        *,
        switches: Proactive2Switches | None = None,
        dispatcher: ApnsDryRunDispatcher | None = None,
    ) -> None:
        self.switches = switches if switches is not None else Proactive2Switches()
        self.dispatcher = dispatcher if dispatcher is not None else ApnsDryRunDispatcher(dry_run=True)
        self._preferences: dict[str, UserProactivePreferences] = {}
        self._tokens: dict[str, DeviceTokenRecord] = {}
        self._events_by_id: dict[str, ProactiveEventRecord] = {}
        self._dedupe_index: dict[tuple[str, str], str] = {}

    # ------------------------------------------------------------------
    # Preferences & One-Tap Unsubscribe
    # ------------------------------------------------------------------

    def get_preferences(self, scope: str) -> UserProactivePreferences:
        return self._preferences.get(scope, UserProactivePreferences(scope=scope))

    def set_preferences(self, prefs: UserProactivePreferences) -> UserProactivePreferences:
        if not prefs.remote_push_enabled and not prefs.live_activity_push_enabled and not prefs.muted_scenarios:
            # Closing all remote push removes server preference row (Track A only).
            self._preferences.pop(prefs.scope, None)
            return UserProactivePreferences(scope=prefs.scope)
        self._preferences[prefs.scope] = prefs
        return prefs

    def mute_scenario_one_tap(self, scope: str, scenario_id: ScenarioID, *, now: datetime) -> dict[str, Any]:
        """Atomically mute a scenario, cancel pending deliveries, and emit `X-Lio-Muted-Reminders`."""
        now_bj = ensure_beijing_dt(now)
        prefs = self.get_preferences(scope).with_muted_scenario(scenario_id)
        self._preferences[scope] = prefs

        cancelled = 0
        for ev in self._events_by_id.values():
            if ev.scope == scope and ev.scenario_id == scenario_id and ev.state in ('DISPATCH_PENDING', 'SUPPRESSED_QUIET'):
                assert_valid_transition(ev.state, 'SUPPRESSED_MUTED')
                ev.state = 'SUPPRESSED_MUTED'
                ev.feedback_action = 'muted_kind'
                ev.feedback_at = now_bj
                cancelled += 1

        return {
            'scope': scope,
            'muted_scenario': scenario_id,
            'cancelled_pending_events': cancelled,
            'x_lio_muted_reminders': ','.join(prefs.muted_header_tokens()),
        }

    def record_feedback(
        self,
        scope: str,
        event_id: str,
        action: Literal['actioned', 'dismissed'],
        *,
        now: datetime,
    ) -> ProactiveEventRecord:
        ev = self._events_by_id.get(event_id)
        if ev is None or ev.scope != scope:
            raise KeyError('proactive event not found')
        target: EventState = 'ACTIONED' if action == 'actioned' else 'DISMISSED'
        assert_valid_transition(ev.state, target)
        ev.state = target
        ev.feedback_action = action
        ev.feedback_at = ensure_beijing_dt(now)
        return ev

    # ------------------------------------------------------------------
    # PROACTIVE-TOKENS.2 Token Registration & Erasure
    # ------------------------------------------------------------------

    def register_push_token(
        self,
        *,
        scope: str,
        device_install_hash: str,
        token_kind: TokenKind,
        apns_token: str,
        apns_env: ApnsEnv,
        activity_id: str | None = None,
        locale: str = 'en',
        utc_offset_minutes: int = 480,
        now: datetime,
    ) -> dict[str, Any]:
        self.switches.require_enabled(scope)
        if not _INSTALL_HASH_RE.fullmatch(device_install_hash):
            raise Proactive2PrivacyError('device_install_hash must be 32..64 lowercase hex')
        if token_kind == 'live_activity_update' and not activity_id:
            raise Proactive2PrivacyError('activity_id required for live_activity_update token')
        if token_kind != 'live_activity_update' and activity_id is not None:
            raise Proactive2PrivacyError('activity_id forbidden for non-update token kinds')
        if not (-720 <= utc_offset_minutes <= 840):
            raise ValueError('utc_offset_minutes out of range')

        clean_token = validate_apns_device_token(apns_token)
        clean_locale = normalize_proactive_locale(locale)
        now_bj = ensure_beijing_dt(now)

        # Upsert active token for same (scope, device_install_hash, token_kind, activity_id)
        for existing in self._tokens.values():
            if (
                existing.scope == scope
                and existing.device_install_hash == device_install_hash
                and existing.token_kind == token_kind
                and existing.activity_id == activity_id
                and existing.is_active
            ):
                existing.apns_token = clean_token
                existing.apns_env = apns_env
                existing.locale = clean_locale
                existing.utc_offset_minutes = utc_offset_minutes
                existing.last_seen_at = now_bj
                return {
                    'version': PROACTIVE2_TOKENS_VERSION,
                    'token_id': existing.token_id,
                    'status': 'registered',
                }

        token_id = generate_token_id()
        rec = DeviceTokenRecord(
            token_id=token_id,
            scope=scope,
            device_install_hash=device_install_hash,
            token_kind=token_kind,
            activity_id=activity_id,
            apns_token=clean_token,
            apns_env=apns_env,
            locale=clean_locale,
            utc_offset_minutes=utc_offset_minutes,
            last_seen_at=now_bj,
        )
        self._tokens[token_id] = rec
        return {
            'version': PROACTIVE2_TOKENS_VERSION,
            'token_id': token_id,
            'status': 'registered',
        }

    def revoke_token(self, scope: str, token_id: str, *, now: datetime) -> bool:
        rec = self._tokens.get(token_id)
        if rec is None or rec.scope != scope or rec.revoked_at is not None:
            return False
        rec.revoked_at = ensure_beijing_dt(now)
        return True

    def erase_account_data(self, scope: str, *, now: datetime) -> dict[str, int]:
        """CLEANUP@1.1 atomic erasure: clear APNs tokens, delete prefs, blank event payloads."""
        now_bj = ensure_beijing_dt(now)
        tokens_erased = 0
        for rec in self._tokens.values():
            if rec.scope == scope and rec.erased_at is None:
                rec.apns_token = None
                rec.revoked_at = rec.revoked_at or now_bj
                rec.erased_at = now_bj
                tokens_erased += 1

        prefs_removed = 1 if self._preferences.pop(scope, None) is not None else 0

        events_erased = 0
        for ev in self._events_by_id.values():
            if ev.scope == scope and ev.erased_at is None:
                ev.payload = {}
                ev.apns_id = None
                ev.erased_at = now_bj
                events_erased += 1

        return {
            'tokens_erased': tokens_erased,
            'preferences_deleted': prefs_removed,
            'events_erased': events_erased,
        }

    # ------------------------------------------------------------------
    # Candidate Ingestion & Outbox Dispatch
    # ------------------------------------------------------------------

    def _history_for_scope(
        self,
        scope: str,
        *,
        exclude_event_id: str | None = None,
    ) -> tuple[DispatchHistoryRecord, ...]:
        """Collect remote-channel dispatched & active pending/retryable reservations for cap checks."""
        records: list[DispatchHistoryRecord] = []
        for ev in self._events_by_id.values():
            if ev.scope != scope or ev.erased_at is not None or ev.event_id == exclude_event_id:
                continue
            if ev.delivery_channel == 'in_app_only':
                continue
            if ev.state in ('DISPATCHED', 'ACTIONED', 'DISMISSED', 'DISPATCH_PENDING', 'FAILED_RETRYABLE'):
                records.append(
                    DispatchHistoryRecord(
                        scenario_id=ev.scenario_id,
                        priority=ev.priority,
                        dedupe_key=ev.dedupe_key,
                        dispatched_at=ev.dispatched_at or ev.scheduled_at,
                        delivery_channel=ev.delivery_channel,
                        feedback_action=ev.feedback_action,
                        feedback_at=ev.feedback_at,
                    )
                )
        return tuple(records)

    def submit_candidate(
        self,
        scope: str,
        candidate: ProactiveCandidate,
        *,
        now: datetime,
    ) -> ProactiveEventRecord:
        """Evaluate quiet/freq/mute/dedupe gates and store candidate in idempotent outbox."""
        self.switches.require_enabled(scope)
        assert_zero_pii_payload(candidate.payload, context='service.submit_candidate')

        key = (scope, candidate.dedupe_key)
        if key in self._dedupe_index:
            return self._events_by_id[self._dedupe_index[key]]

        prefs = self.get_preferences(scope)
        history = self._history_for_scope(scope)
        decision = evaluate_delivery_gate(
            scenario_id=candidate.scenario_id,
            priority=candidate.priority,
            dedupe_key=candidate.dedupe_key,
            requested_channel=candidate.delivery_channel,
            now=now,
            expires_at=candidate.expires_at,
            prefs=prefs,
            history=history,
            bypass_quiet_override=candidate.bypass_quiet_hours,
        )

        event_id = generate_event_id()
        record = ProactiveEventRecord(
            event_id=event_id,
            scope=scope,
            scenario_id=candidate.scenario_id,
            dedupe_key=candidate.dedupe_key,
            priority=candidate.priority,
            state=decision.state,
            delivery_channel=decision.delivery_channel,
            payload=dict(candidate.payload),
            scheduled_at=decision.scheduled_at,
            expires_at=ensure_beijing_dt(candidate.expires_at),
            reason=decision.reason,
            suggest_in_app_downgrade=decision.suggest_in_app_downgrade,
            bypass_quiet_hours=candidate.bypass_quiet_hours,
        )
        self._events_by_id[event_id] = record
        self._dedupe_index[key] = event_id
        return record

    def _find_active_token(self, scope: str, channel: DeliveryChannel) -> DeviceTokenRecord | None:
        wanted_kind: TokenKind = 'live_activity_push_to_start' if channel == 'apns_live_start' else (
            'live_activity_update' if channel in ('apns_live_update', 'apns_live_end') else 'alert'
        )
        matches = [
            t for t in self._tokens.values()
            if t.scope == scope and t.token_kind == wanted_kind and t.is_active
        ]
        if not matches:
            return None
        matches.sort(key=lambda t: t.last_seen_at, reverse=True)
        return matches[0]

    def dispatch_event(self, scope: str, event_id: str, *, now: datetime) -> ApnsDispatchResult | None:
        """Dispatch a single due event via APNs (re-checking latest prefs, quiet hours, backoff & caps)."""
        self.switches.require_enabled(scope)
        ev = self._events_by_id.get(event_id)
        if ev is None or ev.scope != scope or ev.erased_at is not None:
            raise KeyError('proactive event not found')

        now_bj = ensure_beijing_dt(now)
        if now_bj >= ev.expires_at:
            if ev.state in ('DISPATCH_PENDING', 'FAILED_RETRYABLE', 'SUPPRESSED_QUIET'):
                assert_valid_transition(ev.state, 'EXPIRED')
                ev.state = 'EXPIRED'
            return None

        # Respect scheduled wake-up for quiet-deferred and retry-backoff events
        if ev.state in ('SUPPRESSED_QUIET', 'FAILED_RETRYABLE'):
            if now_bj < ev.scheduled_at:
                return None
            assert_valid_transition(ev.state, 'DISPATCH_PENDING')
            ev.state = 'DISPATCH_PENDING'

        if ev.state != 'DISPATCH_PENDING':
            return None

        if ev.delivery_channel == 'in_app_only':
            assert_valid_transition(ev.state, 'DISPATCHED')
            ev.state = 'DISPATCHED'
            ev.dispatched_at = now_bj
            return None

        # Re-evaluate latest user preferences, mute state, quiet hours & caps right before APNs dispatch
        prefs = self.get_preferences(scope)
        history = self._history_for_scope(scope, exclude_event_id=ev.event_id)
        recheck = evaluate_delivery_gate(
            scenario_id=ev.scenario_id,
            priority=ev.priority,
            dedupe_key=ev.dedupe_key,
            requested_channel=ev.delivery_channel,
            now=now_bj,
            expires_at=ev.expires_at,
            prefs=prefs,
            history=history,
            bypass_quiet_override=ev.bypass_quiet_hours,
        )
        if recheck.state == 'SUPPRESSED_MUTED':
            assert_valid_transition(ev.state, 'SUPPRESSED_MUTED')
            ev.state = 'SUPPRESSED_MUTED'
            ev.reason = recheck.reason
            return None
        if recheck.state == 'SUPPRESSED_QUIET':
            assert_valid_transition(ev.state, 'SUPPRESSED_QUIET')
            ev.state = 'SUPPRESSED_QUIET'
            ev.scheduled_at = recheck.scheduled_at
            ev.reason = recheck.reason
            return None
        if recheck.state == 'SUPPRESSED_CAP':
            assert_valid_transition(ev.state, 'SUPPRESSED_CAP')
            ev.state = 'SUPPRESSED_CAP'
            ev.reason = recheck.reason
            return None
        if recheck.state == 'EXPIRED':
            assert_valid_transition(ev.state, 'EXPIRED')
            ev.state = 'EXPIRED'
            ev.reason = recheck.reason
            return None
        if recheck.delivery_channel == 'in_app_only':
            # User paused pushes, revoked remote opt-in, or switched scenario to inApp after enqueueing
            ev.delivery_channel = 'in_app_only'
            ev.reason = recheck.reason
            assert_valid_transition(ev.state, 'DISPATCHED')
            ev.state = 'DISPATCHED'
            ev.dispatched_at = now_bj
            return None

        is_live = ev.delivery_channel in ('apns_live_start', 'apns_live_update', 'apns_live_end')
        if is_live and not self.switches.can_send_live_activity_push(scope):
            return None
        if not is_live and not self.switches.can_send_apns_alert(scope):
            return None

        token_rec = self._find_active_token(scope, ev.delivery_channel)
        if token_rec is None or token_rec.apns_token is None:
            assert_valid_transition(ev.state, 'DEAD_LETTER')
            ev.state = 'DEAD_LETTER'
            ev.reason = 'no_active_device_token'
            return None

        if is_live:
            event_kind = 'start' if ev.delivery_channel == 'apns_live_start' else (
                'update' if ev.delivery_channel == 'apns_live_update' else 'end'
            )
            stale_ts = ev.payload.get('stale_date')
            dismiss_ts = ev.payload.get('dismissal_date')
            envelope = build_live_activity_envelope(
                device_token=token_rec.apns_token,
                apns_env=token_rec.apns_env,
                event_kind=event_kind,
                activity_id=str(ev.payload.get('activity_id', 'la_hsr_default01')),
                dedupe_key=ev.dedupe_key,
                priority=ev.priority,
                timestamp=now_bj,
                expires_at=ev.expires_at,
                content_state=ev.payload['content_state'],
                stale_date=datetime.fromtimestamp(stale_ts, tz=now_bj.tzinfo) if stale_ts else None,
                dismissal_date=datetime.fromtimestamp(dismiss_ts, tz=now_bj.tzinfo) if dismiss_ts else None,
                alert_title_loc_key=f'PROACTIVE_{ev.scenario_id}_TITLE',
                alert_body_loc_key=f'PROACTIVE_{ev.scenario_id}_BODY',
            )
        else:
            interruption: Literal['passive', 'active', 'time-sensitive'] = (
                'time-sensitive' if ev.priority in ('P0', 'P1') else ('passive' if ev.priority == 'P3' else 'active')
            )
            envelope = build_alert_envelope(
                device_token=token_rec.apns_token,
                apns_env=token_rec.apns_env,
                scenario_id=ev.scenario_id,
                dedupe_key=ev.dedupe_key,
                priority=ev.priority,
                expires_at=ev.expires_at,
                title_loc_key=f'PROACTIVE_{ev.scenario_id}_TITLE',
                body_loc_key=f'PROACTIVE_{ev.scenario_id}_BODY',
                g2c_payload=ev.payload,
                interruption_level=interruption,
            )

        ev.attempt_count += 1
        result = self.dispatcher.send(envelope)

        if result.revoke_token:
            token_rec.revoked_at = now_bj
            assert_valid_transition(ev.state, 'DEAD_LETTER')
            ev.state = 'DEAD_LETTER'
            ev.reason = f'token_revoked:{result.reason}'
        elif result.status in ('dispatched', 'dry_run_valid'):
            assert_valid_transition(ev.state, 'DISPATCHED')
            ev.state = 'DISPATCHED'
            ev.dispatched_at = now_bj
            ev.apns_id = result.apns_id
            ev.reason = result.reason
        elif result.status == 'retryable_failure' and ev.attempt_count < MAX_RETRY_ATTEMPTS:
            assert_valid_transition(ev.state, 'FAILED_RETRYABLE')
            ev.state = 'FAILED_RETRYABLE'
            ev.scheduled_at = now_bj + timedelta(seconds=30 * (2 ** (ev.attempt_count - 1)))
            ev.reason = result.reason
        else:
            assert_valid_transition(ev.state, 'DEAD_LETTER')
            ev.state = 'DEAD_LETTER'
            ev.reason = result.reason

        return result
