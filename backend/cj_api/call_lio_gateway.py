"""Full-duplex Call Lio control-plane gateway, ephemeral token minting, and billing state machine.

Plan C Wave 2 WP-13 + WP-14 (#3653) hardened control plane:
  - RT-08: Directly binds to `voice_wallet.py`'s single authoritative `VoiceWalletPort`
    (`PostgresVoiceWalletService` / `InMemoryVoiceWalletService`) with PG-generated `vs_*`
    session IDs, unified track & end_reason enums, and unified half-second integer rounding.
  - RT-09: Billing clock starts strictly upon trusted `media_ready` ACK (unconnected calls
    net 0s / $0). Independent `CallLioSessionSupervisor` proactively terminates expired or
    capped sessions and invokes upstream disconnect callbacks; catch-up billing is strictly
    hard-capped by `min(zombie_heartbeat_timeout_90s, session_cap_micro_usd, wallet_remaining)`.
  - RT-29: Dual-region realtime voice pricing table (`cn-beijing` default, `ap-southeast-1`
    650/325 micro-USD/s) selected via `CJ_DASHSCOPE_REGION`. Half-rate standby applies ONLY
    after upstream `session.paused` ACK (`upstream_session_paused`), NEVER on local silence alone.
  - RT-33: Durable single-active lease across ALL accounts (trial + paid) enforced at PG17
    unique-index level; session control-plane state persisted to `cj_voice_sessions` so any
    API worker or post-HUP process can hydrate and serve heartbeats/tools/end without 404.
    Refuses non-persistent wallet or daily-seconds stores when `CJ_API_PROCESSES > 1`.
  - RT-34: Single locked interval-settlement function `_settle_elapsed_until_locked()` settles
    the OLD state up to `now_mono` and advances `last_tick_mono` monotonically BEFORE every
    state transition — eliminating tool-pause / heartbeat interleaving double-billing.
"""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import ssl
import struct
import threading
import time
from typing import Any, Callable, Literal, Mapping, Protocol, Sequence
from urllib.parse import urlsplit

from .call_lio_audio_context import (
    CallLioAudioGuideContext,
    CompressedCallContext,
    RollingCallContextCompressor,
    build_audio_guide_session_context,
    build_call_summary_card,
    compose_voice_reply_with_reserved_safety,
    get_voice_medical_safety_declaration,
    resolve_voice_emergency_number,
)
from .call_lio_config import (
    CALL_LIO_AUTO_HANGUP_SECONDS,
    CALL_LIO_BCP47_BY_LOCALE,
    CALL_LIO_DEFAULT_DASHSCOPE_REGION,
    CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
    CALL_LIO_DEFAULT_REALTIME_MODEL,
    CALL_LIO_IN_FLIGHT_START_TIMEOUT_SECONDS,
    CALL_LIO_MAX_RETAINED_ENDED_SESSIONS,
    CALL_LIO_MAX_SINGLE_RECONNECT_PAUSE_SECONDS,
    CALL_LIO_MAX_SINGLE_TOOL_PAUSE_SECONDS,
    CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS,
    CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS,
    CALL_LIO_NOISE_HINT_DB_THRESHOLD,
    CALL_LIO_NOISE_HINT_DURATION_SECONDS,
    CALL_LIO_NOTICES_I18N,
    CALL_LIO_REALTIME_MODEL_REGISTRY,
    CALL_LIO_STANDBY_SILENCE_SECONDS,
    CALL_LIO_TRACK_LABELS_I18N,
    CALL_LIO_WS_LIVE_PATH,
    CALL_LIO_WS_SUBPROTOCOL,
    CALL_LIO_WS_TICKET_DEFAULT_TTL_SECONDS,
    CALL_LIO_WS_TICKET_PREFIX,
    CALL_LIO_ZOMBIE_HEARTBEAT_TIMEOUT_SECONDS,
    CallLioComplianceError,
    CallLioDashScopeRegion,
    CallLioRealtimeModelSpec,
    CallLioTrack,
    CallLioTransportMode,
    CallLioVadMode,
    InMemoryVoiceWalletService,
    SUPPORTED_CALL_LIO_TRANSPORTS,
    SUPPORTED_CALL_LIO_VAD_MODES,
    SWITCH_CALL_LIO_TICKET_SECRET_B64,
    VoiceDebitResult,
    VoiceSessionRecord,
    VoiceWalletPort,
    assert_no_forbidden_call_lio_copy,
    build_call_lio_upstream_realtime_url,
    build_static_sos_card,
    compute_billable_wallet_seconds,
    get_call_lio_realtime_model_spec,
    get_call_lio_regional_config,
    is_valid_ws_subprotocol_token,
    map_call_lio_end_reason_to_wallet,
    map_call_lio_track_to_wallet,
    normalize_call_lio_vad_mode,
    require_call_lio_enabled,
    resolve_call_lio_dashscope_region,
    resolve_call_lio_realtime_model,
    resolve_call_lio_session_cap_micro_usd,
    resolve_call_lio_token_ttl_seconds,
    sanitize_untrusted_transcript_text,
)
from .call_lio_tools import (
    CallLioToolBridge,
    CallLioToolResult,
    get_call_lio_tool_declarations,
    sanitize_spoken_summary,
)
from .commerce.registry import is_multi_worker_runtime
from .voice_lens_budget import (
    GEMINI_LIVE_CALL_ACTIVE_MICRO_USD_PER_SECOND,
    GEMINI_LIVE_CALL_STANDBY_MICRO_USD_PER_SECOND,
    UserTier,
    VoiceLensBudgetGuard,
    VoiceLensLatencyTracker,
    VoicePricingRegion,
    compute_gemini_live_call_micro_usd,
    compute_realtime_voice_micro_usd,
    get_realtime_voice_rate_card,
    resolve_voice_pricing_region,
)
from .voice_lens_config import (
    GEMINI_LIVE_API_VERSION,
    GEMINI_LIVE_BIDI_MODEL,
    GEMINI_LIVE_DEFAULT_VOICE,
    PROVIDER_DASHSCOPE_CN,
    PROVIDER_DASHSCOPE_SG,
    PROVIDER_GEMINI_LIVE,
    QWEN_AUDIO_4_LIVE_MODEL,
    QWEN_LIVE_WS_PATH,
    SWITCH_VOICE_TICKET_SECRET_B64,
    assert_provider_allowed,
    build_gemini_live_interaction_urls,
    build_voice_lens_aigc_provenance,
    is_allowed_provider_host,
)
from .voice_lens_gateway import Track2GeminiPolicy
from .voice_lens_i18n import normalize_voice_lens_locale
from .voice_lens_key_pool import (
    CrossRegionFallbackError,
    KeyLease,
    KeyPoolExhaustedError,
    PoolRegion,
    ProviderKeyPool,
)

_AUDIT = logging.getLogger('cj_usage.audit')

CallLioSessionState = Literal[
    'AWAITING_MEDIA',
    'ACTIVE',
    'STANDBY_HALF_PRICE',
    'PAUSED_TOOL_WAIT',
    'PAUSED_RECONNECTING',
    'ENDED',
]
CallLioHeartbeatEvent = Literal[
    'media_ready',
    'speech_active',
    'silence',
    'standby_tick',
    'reconnect_start',
    'reconnect_end',
    'upstream_session_paused',
    'upstream_session_resumed',
]
# tool_wait_start / tool_wait_end are strictly server-side inside execute_tool_call!
SUPPORTED_HEARTBEAT_EVENTS: frozenset[str] = frozenset((
    'media_ready',
    'speech_active',
    'silence',
    'standby_tick',
    'reconnect_start',
    'reconnect_end',
    'upstream_session_paused',
    'upstream_session_resumed',
))
ALLOWED_CLIENT_END_REASONS: frozenset[str] = frozenset((
    'user_hangup',
    'client_auto_hangup_60s',
    'silence_60s_auto_hangup',
    'balance_exhausted',
    'audio_guide_resume',
    'sos_switch',
    'network_lost',
    'network_dropped',
    'client_aborted',
    'error',
))
ALLOWED_SERVER_END_REASONS: frozenset[str] = ALLOWED_CLIENT_END_REASONS | frozenset((
    'inactivity_60s_auto_hangup',
    'silence_timeout_60s',
    'trial_cap_120s',
    'wallet_exhausted',
    'wallet_or_call_limit_reached',
    'budget_cap',
    'session_micro_usd_cap',
    'global_budget_tripped',
    'upstream_error',
    'network_disconnect',
    'server_shutdown',
    'zombie_heartbeat_timeout',
    'heartbeat_timeout',
    'wall_clock_limit_reached',
))

_STANDBY_DEC = Decimal(str(int(CALL_LIO_STANDBY_SILENCE_SECONDS)))
_HANGUP_DEC = Decimal(str(int(CALL_LIO_AUTO_HANGUP_SECONDS)))
_NOISE_DUR_DEC = Decimal(str(int(CALL_LIO_NOISE_HINT_DURATION_SECONDS)))
_MAX_SINGLE_RECONNECT_DEC = Decimal(str(int(CALL_LIO_MAX_SINGLE_RECONNECT_PAUSE_SECONDS)))
_MAX_TOTAL_RECONNECT_DEC = Decimal(str(int(CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS)))
_MAX_SINGLE_TOOL_DEC = Decimal(str(int(CALL_LIO_MAX_SINGLE_TOOL_PAUSE_SECONDS)))
_MAX_TOTAL_TOOL_DEC = Decimal(str(int(CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS)))
_MAX_CARDS_PER_SESSION = 32
_MAX_DRAFTS_PER_SESSION = 32
_MAX_CONFIRMED_PER_SESSION = 20
_MAX_TRANSCRIPT_TURNS_PER_SESSION = 64


class CallLioSessionNotFoundError(LookupError):
    """Raised when a session ID does not exist or does not belong to the authenticated account."""


class CallLioConcurrencyError(RuntimeError):
    """Raised when an account already has an active or in-flight Call Lio session."""


class CallLioPersistenceRequiredError(RuntimeError):
    """Raised fail-closed when CJ_API_PROCESSES > 1 is configured with non-persistent state stores."""


class CallLioStateError(ValueError):
    """Raised on invalid heartbeat events, forbidden client pause spoofing, or illegal transitions."""


class CallLioUpstreamUnavailableError(RuntimeError):
    """Raised fail-closed when real upstream credentials are missing or upstream handshake fails."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code


class CallLioWSTicketError(ValueError):
    """Raised fail-closed on missing, malformed, expired, or replayed RFC 6455 WS tickets."""


class EphemeralTokenMintError(RuntimeError):
    """Raised by an upstream ephemeral direct-media token minter (triggers <50ms key skip)."""

    def __init__(
        self,
        message: str,
        *,
        http_status: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.error_code = error_code
        self.error_message = error_message or message


# ---------------------------------------------------------------------------
# Injectable Upstream Direct-Media Token Minters ($0 Dry-Run Default)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MintedDirectMediaTicket:
    """Short-lived client direct-media credentials (ZERO raw upstream API keys!)."""

    provider: str
    model: str
    region: str
    transport: CallLioTransportMode
    ephemeral_token: str
    expires_at: datetime
    ttl_seconds: int
    ws_live_url: str
    webrtc_url: str
    api_version: str | None = None
    interaction_id: str | None = None
    store: bool = False

    def to_public_dict(self) -> dict[str, object]:
        out: dict[str, object] = {
            'provider': self.provider,
            'model': self.model,
            'region': self.region,
            'transport': self.transport,
            'media_plane': 'client_direct',
            'audio_media_proxied': False,
            'ephemeral_token': self.ephemeral_token,
            'expires_at': self.expires_at.isoformat(),
            'ttl_seconds': self.ttl_seconds,
            'ws_live_url': self.ws_live_url,
            'webrtc_url': self.webrtc_url,
            'store': self.store,
        }
        if self.api_version is not None:
            out['api_version'] = self.api_version
        if self.interaction_id is not None:
            out['interaction_id'] = self.interaction_id
        return out


class QwenTokenMinter(Protocol):
    def __call__(
        self,
        *,
        lease: KeyLease,
        transport: CallLioTransportMode,
        ttl_seconds: int,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]],
        now: datetime,
    ) -> MintedDirectMediaTicket: ...


class GeminiTokenMinter(Protocol):
    def __call__(
        self,
        *,
        lease: KeyLease,
        create_payload: Mapping[str, object],
        auth_token_request: Mapping[str, object],
        transport: CallLioTransportMode,
        now: datetime,
    ) -> MintedDirectMediaTicket: ...


class DryRunEphemeralTokenMinter:
    """Zero-network ($0) contract minter validating regional isolation & v1beta wire invariants."""

    def mint_qwen(
        self,
        *,
        lease: KeyLease,
        transport: CallLioTransportMode,
        ttl_seconds: int,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]],
        now: datetime,
    ) -> MintedDirectMediaTicket:
        if lease.provider not in (PROVIDER_DASHSCOPE_SG, PROVIDER_DASHSCOPE_CN):
            raise CallLioComplianceError('qwen_minter_requires_dashscope_lease')
        assert_provider_allowed(lease.provider, model=QWEN_AUDIO_4_LIVE_MODEL)
        ws_url = lease.live_endpoint_url(model=QWEN_AUDIO_4_LIVE_MODEL)
        webrtc_url = lease.webrtc_token_url()
        token = f'qwen_live_eph_{lease.region}_{secrets.token_hex(16)}'
        return MintedDirectMediaTicket(
            provider=lease.provider,
            model=QWEN_AUDIO_4_LIVE_MODEL,
            region=lease.region,
            transport=transport,
            ephemeral_token=token,
            expires_at=now + timedelta(seconds=ttl_seconds),
            ttl_seconds=ttl_seconds,
            ws_live_url=ws_url,
            webrtc_url=webrtc_url,
            store=False,
        )

    def mint_gemini(
        self,
        *,
        lease: KeyLease,
        create_payload: Mapping[str, object],
        auth_token_request: Mapping[str, object],
        transport: CallLioTransportMode,
        now: datetime,
    ) -> MintedDirectMediaTicket:
        if lease.provider != PROVIDER_GEMINI_LIVE or lease.pool_region != 'overseas':
            raise CrossRegionFallbackError('gemini_live_strictly_overseas_only')
        if create_payload.get('store') is not False or create_payload.get('api_version') != GEMINI_LIVE_API_VERSION:
            raise CallLioComplianceError('gemini_live_interactions_requires_v1beta_and_store_false')
        assert_provider_allowed(
            PROVIDER_GEMINI_LIVE,
            model=GEMINI_LIVE_BIDI_MODEL,
            host='generativelanguage.googleapis.com',
        )
        interaction_id = f'int_{secrets.token_hex(12)}'
        urls = build_gemini_live_interaction_urls(interaction_id)
        ttl = int(auth_token_request.get('ttl_seconds') or 300)
        token = f'auth_tokens/{secrets.token_hex(18)}'
        return MintedDirectMediaTicket(
            provider=PROVIDER_GEMINI_LIVE,
            model=GEMINI_LIVE_BIDI_MODEL,
            region='global_overseas',
            transport=transport,
            ephemeral_token=token,
            expires_at=now + timedelta(seconds=ttl),
            ttl_seconds=ttl,
            ws_live_url=urls['ws_url'],
            webrtc_url=urls['webrtc_url'],
            api_version=GEMINI_LIVE_API_VERSION,
            interaction_id=interaction_id,
            store=False,
        )


def build_call_lio_system_instruction(
    *,
    locale: str,
    audio_guide_context: CallLioAudioGuideContext | None = None,
) -> str:
    """Build strict grounded Call Lio system instruction (zero fabrication, zero companionship)."""
    loc = normalize_voice_lens_locale(locale)
    bcp47 = CALL_LIO_BCP47_BY_LOCALE[loc]
    parts = [
        f'You are Lio, Go2China’s concise real-time travel voice assistant speaking in {bcp47}.',
        'ALWAYS call registered deterministic tools (search_kb_4676, lookup_place_125c, lookup_booking_rule_49, '
        'build_showcard, propose_trip_draft) before stating ticket release times, visa policies, allergen guidance, '
        'place addresses, or trip edits. NEVER fabricate facts from memory.',
        'propose_trip_draft creates a pending draft ONLY — NEVER claim a trip edit has already been saved until '
        'the traveler taps Confirm on screen.',
        'NEVER give medical diagnosis, prescriptions, or medication dosages; direct emergencies to China 120/110 '
        'and medication questions to a licensed pharmacist or doctor.',
        'NEVER provide emotional companionship or encourage prolonging the call. Keep spoken replies brief '
        '(1 to 2 natural sentences) with zero raw URLs, zero internal IDs, and zero internal audit codes.',
    ]
    if audio_guide_context is not None:
        parts.append(audio_guide_context.system_context_text)
    instruction = '\n'.join(parts)
    assert_no_forbidden_call_lio_copy(instruction, context='call_lio.system_instruction')
    return instruction


# ---------------------------------------------------------------------------
# Active Call Lio Session State (Serializable across Processes / HUP)
# ---------------------------------------------------------------------------


@dataclass
class CallLioSession:
    session_id: str
    account_id: str
    scope_hash: str
    tier: UserTier
    locale: str
    pool_region: PoolRegion
    pricing_region: VoicePricingRegion
    transport: CallLioTransportMode
    vad_mode: CallLioVadMode
    track: CallLioTrack
    model: str
    key_lease: KeyLease | None
    session_cap_micro_usd: int
    max_session_seconds: int
    max_wall_clock_seconds: int
    started_at_mono: float
    last_tick_mono: float
    started_at_utc: datetime
    state: CallLioSessionState = 'AWAITING_MEDIA'
    media_ready_at_mono: float | None = None
    media_ready_at_utc: datetime | None = None
    last_heartbeat_utc: datetime | None = None
    upstream_paused_acked: bool = False
    active_tool_calls: int = 0
    pre_tool_state: CallLioSessionState | None = None
    lease_epoch: int = 1
    audio_guide_context: CallLioAudioGuideContext | None = None
    active_seconds_dec: Decimal = Decimal('0')
    standby_seconds_dec: Decimal = Decimal('0')
    paused_seconds_dec: Decimal = Decimal('0')
    current_reconnect_paused_dec: Decimal = Decimal('0')
    total_reconnect_paused_dec: Decimal = Decimal('0')
    current_tool_paused_dec: Decimal = Decimal('0')
    total_tool_paused_dec: Decimal = Decimal('0')
    continuous_silence_dec: Decimal = Decimal('0')
    high_noise_dec: Decimal = Decimal('0')
    push_to_talk_hint_emitted: bool = False
    micro_usd_cost: int = 0
    wallet_seconds_charged_to_budget: int = 0
    wallet_initial_remaining_seconds: int | None = None
    awaiting_media_timeout_seconds: float | None = None
    ws_ticket_jti: str | None = None
    ws_ticket_consumed: bool = False
    unbilled_overrun_seconds: int = 0
    platform_reconciliation_micro_usd: int = 0
    end_reason: str | None = None
    settlement_result: VoiceDebitResult | None = None
    summary_card: dict[str, object] | None = None
    confirmed_changes: list[dict[str, object]] = field(default_factory=list)
    pending_trip_drafts: list[dict[str, object]] = field(default_factory=list)
    linked_official_cards: list[dict[str, object]] = field(default_factory=list)
    transcript_turns: deque[str] = field(default_factory=lambda: deque(maxlen=_MAX_TRANSCRIPT_TURNS_PER_SESSION))
    context_compressor: RollingCallContextCompressor | None = None

    def __post_init__(self) -> None:
        if self.context_compressor is None:
            self.context_compressor = RollingCallContextCompressor(locale=self.locale)
        if self.audio_guide_context is not None:
            self.context_compressor.pin_audio_guide(self.audio_guide_context)

    @property
    def active_seconds_int(self) -> int:
        if self.active_seconds_dec <= 0:
            return 0
        return int(self.active_seconds_dec.to_integral_value(rounding=ROUND_CEILING))

    @property
    def standby_seconds_int(self) -> int:
        if self.standby_seconds_dec <= 0:
            return 0
        return int(self.standby_seconds_dec.to_integral_value(rounding=ROUND_CEILING))

    @property
    def paused_seconds_int(self) -> int:
        if self.paused_seconds_dec <= 0:
            return 0
        return int(self.paused_seconds_dec.to_integral_value(rounding=ROUND_CEILING))

    @property
    def raw_billable_wallet_seconds(self) -> int:
        return compute_billable_wallet_seconds(
            active_seconds=self.active_seconds_int,
            standby_seconds=self.standby_seconds_int,
        )

    @property
    def billable_wallet_seconds(self) -> int:
        """Unified clamped billable seconds matching voice_wallet.compute_billable_seconds."""
        return min(self.raw_billable_wallet_seconds, self.max_session_seconds)

    @property
    def total_duration_seconds(self) -> int:
        return self.active_seconds_int + self.standby_seconds_int + self.paused_seconds_int

    def to_durable_gateway_state(self) -> dict[str, Any]:
        """Serialize zero-PII control-plane billing/state cursors for cross-process / HUP hydration.

        P1-2: Never serialize process-local `time.monotonic()` values! Cross-process hydration
        re-anchors monotonic clocks strictly from durable UTC timestamps (`started_at`,
        `media_ready_at`, `last_heartbeat_at`, `last_tick_at_utc`).
        """
        last_tick_utc = self.last_heartbeat_utc or self.media_ready_at_utc or self.started_at_utc
        return {
            'state': self.state,
            'scope_hash': self.scope_hash,
            'tier': self.tier,
            'locale': self.locale,
            'pool_region': self.pool_region,
            'pricing_region': self.pricing_region,
            'transport': self.transport,
            'vad_mode': self.vad_mode,
            'track': self.track,
            'model': self.model,
            'session_cap_micro_usd': self.session_cap_micro_usd,
            'max_session_seconds': self.max_session_seconds,
            'max_wall_clock_seconds': self.max_wall_clock_seconds,
            'last_tick_at_utc': last_tick_utc.isoformat(),
            'upstream_paused_acked': self.upstream_paused_acked,
            'active_seconds_dec': str(self.active_seconds_dec),
            'standby_seconds_dec': str(self.standby_seconds_dec),
            'paused_seconds_dec': str(self.paused_seconds_dec),
            'current_reconnect_paused_dec': str(self.current_reconnect_paused_dec),
            'total_reconnect_paused_dec': str(self.total_reconnect_paused_dec),
            'current_tool_paused_dec': str(self.current_tool_paused_dec),
            'total_tool_paused_dec': str(self.total_tool_paused_dec),
            'continuous_silence_dec': str(self.continuous_silence_dec),
            'high_noise_dec': str(self.high_noise_dec),
            'push_to_talk_hint_emitted': self.push_to_talk_hint_emitted,
            'micro_usd_cost': self.micro_usd_cost,
            'wallet_seconds_charged_to_budget': self.wallet_seconds_charged_to_budget,
            'wallet_initial_remaining_seconds': (
                self.wallet_initial_remaining_seconds
                if self.wallet_initial_remaining_seconds is not None
                else self.max_session_seconds
            ),
            'awaiting_media_timeout_seconds': self.awaiting_media_timeout_seconds,
            'ws_ticket_jti': self.ws_ticket_jti,
            'ws_ticket_consumed': self.ws_ticket_consumed,
            'audio_guide_ids': (
                {
                    'tour_id': self.audio_guide_context.tour_id,
                    'waypoint_id': self.audio_guide_context.waypoint_id,
                    'place_id': self.audio_guide_context.place_id,
                }
                if self.audio_guide_context is not None
                else None
            ),
            'unbilled_overrun_seconds': self.unbilled_overrun_seconds,
            'platform_reconciliation_micro_usd': self.platform_reconciliation_micro_usd,
        }


def _to_nonneg_decimal(value: float | int | Decimal, *, name: str) -> Decimal:
    if type(value) is bool:
        raise CallLioStateError(f'{name} must not be boolean')
    if isinstance(value, Decimal):
        if not value.is_finite() or value < 0:
            raise CallLioStateError(f'{name} must be finite and non-negative')
        return value
    if isinstance(value, int):
        if value < 0:
            raise CallLioStateError(f'{name} must be non-negative')
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0:
            raise CallLioStateError(f'{name} must be finite and non-negative')
        return Decimal(str(value))
    raise CallLioStateError(f'{name} must be numeric')


def _format_wallet_settlement_dict(debit_res: VoiceDebitResult | None) -> dict[str, object] | None:
    if debit_res is None:
        return None
    return {
        'debited_seconds': debit_res.debited_seconds,
        'from_free_seconds': debit_res.free_debited,
        'from_pass_seconds': debit_res.pass_debited,
        'from_topup_seconds': debit_res.topup_debited,
        'remaining_total_seconds': debit_res.wallet.total_seconds_remaining,
        'idempotent_replay': not debit_res.created,
        'ledger_id': debit_res.ledger_entry.ledger_id,
    }


# ---------------------------------------------------------------------------
# Independent Background Timeout / Cap Supervisor (RT-09)
# ---------------------------------------------------------------------------


class CallLioSessionSupervisor:
    """Independent background watchdog enforcing 90s heartbeat, cap, and balance deadlines."""

    def __init__(
        self,
        gateway: 'CallLioGateway',
        *,
        poll_interval_seconds: float = 1.0,
    ) -> None:
        self._gateway = gateway
        self._poll_interval = max(0.05, float(poll_interval_seconds))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name='call-lio-timeout-supervisor',
                daemon=True,
            )
            self._thread.start()

    def stop(self, *, timeout: float = 2.0) -> None:
        self._stop_event.set()
        with self._lock:
            t = self._thread
            self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=timeout)

    def sweep_once(self) -> list[str]:
        return self._gateway.reap_zombie_sessions()

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self._poll_interval):
            try:
                self._gateway.reap_zombie_sessions()
            except Exception:
                _AUDIT.warning('CALL_LIO_SUPERVISOR_SWEEP_ERROR')


# ---------------------------------------------------------------------------
# RFC 6455 Subprotocol Single-Use WS Ticket Service (RT-06)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CallLioWSTicketClaims:
    jti: str
    session_id: str
    account_id: str
    locale: str
    vad_mode: CallLioVadMode
    region: CallLioDashScopeRegion
    provider_region: str
    model: str
    remaining_seconds: int
    issued_at_utc: datetime
    expires_at_utc: datetime
    system_instruction: str


def extract_call_lio_ws_ticket(subprotocols: Sequence[str]) -> tuple[str | None, str | None]:
    """Parse ``Sec-WebSocket-Protocol: g2c.voice.v2, ticket.<token>`` fail-closed (RFC 6455/9110)."""
    selected_proto: str | None = None
    ticket_val: str | None = None
    for raw in subprotocols:
        item = raw.strip() if isinstance(raw, str) else ''
        if not item or not is_valid_ws_subprotocol_token(item):
            continue
        if item == CALL_LIO_WS_SUBPROTOCOL:
            selected_proto = item
        elif item.startswith(CALL_LIO_WS_TICKET_PREFIX):
            candidate = item[len(CALL_LIO_WS_TICKET_PREFIX):]
            if is_valid_ws_subprotocol_token(candidate):
                ticket_val = candidate
    return selected_proto, ticket_val


class CallLioWSTicketService:
    """Stateless HMAC-SHA256 signed WS ticket issuer strictly satisfying RFC 6455 HTTP ``token`` charset (P1-3).

    Wire format: ``clt2.<base64url_no_pad_json>.<hmac_sha256_hex32>`` (strictly ``[A-Za-z0-9._-]``).
    Cross-worker single-use replay protection is enforced atomically in durable session storage via
    ``CallLioGateway.verify_and_consume_ws_ticket``; local ``verify_and_consume`` also enforces
    in-process single-use replay prevention for standalone unit tests.
    """

    _PREFIX = 'clt2.'

    def __init__(
        self,
        *,
        secret: bytes | None = None,
        utc_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._has_shared_secret = secret is not None and len(secret) >= 16
        self._secret = secret if self._has_shared_secret else secrets.token_bytes(32)
        self._utc = utc_clock
        self._lock = threading.Lock()
        self._pending: dict[str, CallLioWSTicketClaims] = {}
        self._consumed: set[str] = set()

    @property
    def has_shared_secret(self) -> bool:
        return self._has_shared_secret

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        utc_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> 'CallLioWSTicketService':
        source = os.environ if env is None else env
        raw_b64 = (
            source.get(SWITCH_CALL_LIO_TICKET_SECRET_B64)
            or source.get(SWITCH_VOICE_TICKET_SECRET_B64)
            or ''
        ).strip()
        secret_bytes: bytes | None = None
        if raw_b64:
            try:
                decoded = base64.b64decode(raw_b64, validate=True)
                if len(decoded) >= 16:
                    secret_bytes = decoded
            except ValueError:
                secret_bytes = None
        return cls(secret=secret_bytes, utc_clock=utc_clock)

    def _sign_payload(self, payload_b64: str) -> str:
        return hmac.new(self._secret, payload_b64.encode('ascii'), hashlib.sha256).hexdigest()[:32]

    def _prune_expired_locked(self, now_utc: datetime) -> None:
        expired = [k for k, v in self._pending.items() if now_utc >= v.expires_at_utc]
        for k in expired:
            self._pending.pop(k, None)
        if len(self._consumed) > 8_192:
            self._consumed.clear()

    def issue(
        self,
        *,
        session_id: str,
        account_id: str,
        locale: str,
        vad_mode: CallLioVadMode,
        region: CallLioDashScopeRegion,
        provider_region: str,
        model: str,
        remaining_seconds: int,
        system_instruction: str,
        ttl_seconds: int = CALL_LIO_WS_TICKET_DEFAULT_TTL_SECONDS,
    ) -> tuple[str, CallLioWSTicketClaims]:
        now_utc = self._utc()
        effective_ttl = max(5, min(int(ttl_seconds), max(5, int(remaining_seconds))))
        expires_at = now_utc + timedelta(seconds=effective_ttl)
        jti = secrets.token_hex(12)
        exp_epoch = int(expires_at.timestamp())
        iat_epoch = int(now_utc.timestamp())
        payload_obj = {
            'jti': jti,
            'sid': session_id,
            'aid': account_id,
            'loc': locale,
            'vad': vad_mode,
            'reg': region,
            'preg': provider_region,
            'mod': model,
            'rem': max(0, int(remaining_seconds)),
            'iat': iat_epoch,
            'exp': exp_epoch,
        }
        payload_raw = json.dumps(payload_obj, separators=(',', ':'), sort_keys=True).encode('utf-8')
        payload_b64 = base64.urlsafe_b64encode(payload_raw).rstrip(b'=').decode('ascii')
        sig = self._sign_payload(payload_b64)
        ticket = f'{self._PREFIX}{payload_b64}.{sig}'
        if not is_valid_ws_subprotocol_token(ticket):
            raise CallLioComplianceError('minted_ws_ticket_violates_rfc6455_token')
        claims = CallLioWSTicketClaims(
            jti=jti,
            session_id=session_id,
            account_id=account_id,
            locale=locale,
            vad_mode=vad_mode,
            region=region,
            provider_region=provider_region,
            model=model,
            remaining_seconds=max(0, int(remaining_seconds)),
            issued_at_utc=now_utc,
            expires_at_utc=expires_at,
            system_instruction=system_instruction,
        )
        with self._lock:
            self._prune_expired_locked(now_utc)
            self._pending[jti] = claims
        return ticket, claims

    def verify_stateless(self, ticket: str) -> CallLioWSTicketClaims:
        """Verify HMAC signature and expiry WITHOUT requiring process-local pending state (cross-worker safe)."""
        if type(ticket) is not str or not ticket.startswith(self._PREFIX) or not is_valid_ws_subprotocol_token(ticket):
            raise CallLioWSTicketError('invalid_ws_ticket_format')
        body = ticket[len(self._PREFIX):]
        parts = body.split('.')
        if len(parts) != 2:
            raise CallLioWSTicketError('invalid_ws_ticket_parts')
        payload_b64, sig = parts
        expected_sig = self._sign_payload(payload_b64)
        if not hmac.compare_digest(sig, expected_sig):
            raise CallLioWSTicketError('ws_ticket_bad_signature')
        pad = '=' * ((4 - (len(payload_b64) % 4)) % 4)
        try:
            decoded = base64.urlsafe_b64decode(payload_b64 + pad)
            obj = json.loads(decoded.decode('utf-8'))
        except Exception as exc:
            raise CallLioWSTicketError('invalid_ws_ticket_payload') from exc
        if not isinstance(obj, dict):
            raise CallLioWSTicketError('invalid_ws_ticket_payload')
        try:
            jti = str(obj['jti'])
            session_id = str(obj['sid'])
            account_id = str(obj['aid'])
            locale = normalize_voice_lens_locale(str(obj['loc']))
            vad_mode = normalize_call_lio_vad_mode(str(obj['vad']))
            region = resolve_call_lio_dashscope_region(explicit_region=str(obj['reg']))
            provider_region = str(obj['preg'])
            model = resolve_call_lio_realtime_model(explicit_model=str(obj['mod']))
            rem_sec = max(0, int(obj['rem']))
            iat_epoch = int(obj['iat'])
            exp_epoch = int(obj['exp'])
        except Exception as exc:
            raise CallLioWSTicketError('invalid_ws_ticket_claims') from exc
        now_utc = self._utc()
        expires_at = datetime.fromtimestamp(exp_epoch, tz=timezone.utc)
        issued_at = datetime.fromtimestamp(iat_epoch, tz=timezone.utc)
        if now_utc >= expires_at or int(now_utc.timestamp()) >= exp_epoch:
            raise CallLioWSTicketError('ws_ticket_expired')
        with self._lock:
            cached = self._pending.get(jti)
        sys_inst = cached.system_instruction if cached is not None else build_call_lio_system_instruction(locale=locale)
        return CallLioWSTicketClaims(
            jti=jti,
            session_id=session_id,
            account_id=account_id,
            locale=locale,
            vad_mode=vad_mode,
            region=region,
            provider_region=provider_region,
            model=model,
            remaining_seconds=rem_sec,
            issued_at_utc=issued_at,
            expires_at_utc=expires_at,
            system_instruction=sys_inst,
        )

    def mark_consumed_local(self, jti: str) -> None:
        with self._lock:
            self._pending.pop(jti, None)
            self._consumed.add(jti)

    def verify_and_consume(self, ticket: str) -> CallLioWSTicketClaims:
        claims = self.verify_stateless(ticket)
        now_utc = self._utc()
        with self._lock:
            self._prune_expired_locked(now_utc)
            if claims.jti in self._consumed:
                raise CallLioWSTicketError('ws_ticket_replayed')
            self._pending.pop(claims.jti, None)
            self._consumed.add(claims.jti)
            return claims


# ---------------------------------------------------------------------------
# Qwen4 Slot 8 Pluggable Realtime Upstream Adapter (Beijing Default + SG)
# ---------------------------------------------------------------------------


class RealtimeUpstreamAdapter(Protocol):
    """Pluggable async upstream realtime voice connection (DashScope Beijing / SG / future Qwen4)."""

    @property
    def model_id(self) -> str: ...

    @property
    def region(self) -> CallLioDashScopeRegion: ...

    @property
    def upstream_url(self) -> str: ...

    async def connect(self) -> dict[str, object]: ...

    async def send_audio_pcm16(self, pcm16_b64: str) -> None: ...

    async def commit_audio(self) -> None: ...

    async def interrupt(self) -> None: ...

    async def send_camera_frame(self, image_b64: str, mime_type: str = 'image/jpeg') -> None: ...

    async def update_context(self, instructions: str) -> None: ...

    async def update_vad_mode(self, vad_mode: CallLioVadMode) -> None: ...

    async def send_tool_output(self, call_id: str, output_json: str) -> None: ...

    async def request_pause(self) -> None: ...

    async def request_resume(self) -> None: ...

    async def receive_event(self) -> dict[str, object] | None: ...

    async def close(self, reason: str = 'normal') -> None: ...


class DashScopeRealtimeWSAdapter:
    """Zero-dependency RFC 6455 TLS WebSocket adapter for DashScope Beijing (default) & Singapore.

    Supports all 3 registered Slot 8 models:
      - ``qwen-audio-3.1-realtime-flash`` (default pure-voice flagship, smart_turn + audio/text dual-out)
      - ``qwen3.8-omni-flash-realtime`` (voice + camera frames multimodal candidate)
      - ``qwen-audio-4-live`` (reserved hot-swap config slot)

    Strictly fail-closed: missing API key or failed TLS/WS handshake raises
    ``CallLioUpstreamUnavailableError`` and NEVER falls back to DryRun or emits fake ``media.ready``.
    """

    _WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
    MAX_WS_MESSAGE_BYTES: int = 4 * 1024 * 1024  # 4 MiB hard anti-OOM frame & assembled message ceiling

    def __init__(
        self,
        *,
        api_key: str,
        region: CallLioDashScopeRegion = CALL_LIO_DEFAULT_DASHSCOPE_REGION,
        model: str = CALL_LIO_DEFAULT_REALTIME_MODEL,
        vad_mode: CallLioVadMode = 'semantic_vad',
        system_instruction: str = '',
        tools: Sequence[Mapping[str, object]] = (),
        connect_timeout_seconds: float = 8.0,
        max_message_bytes: int = MAX_WS_MESSAGE_BYTES,
    ) -> None:
        clean_key = api_key.strip() if isinstance(api_key, str) else ''
        if not clean_key:
            raise CallLioUpstreamUnavailableError('missing_dashscope_api_key', 'DashScope API key is required')
        self._api_key = clean_key
        self._region: CallLioDashScopeRegion = resolve_call_lio_dashscope_region(explicit_region=region)
        self._model_spec: CallLioRealtimeModelSpec = get_call_lio_realtime_model_spec(
            resolve_call_lio_realtime_model(explicit_model=model)
        )
        self._upstream_url = build_call_lio_upstream_realtime_url(
            region=self._region,
            model=self._model_spec.model_id,
        )
        self._vad_mode = normalize_call_lio_vad_mode(vad_mode)
        self._system_instruction = system_instruction
        self._tools = list(tools)
        self._connect_timeout = max(1.0, float(connect_timeout_seconds))
        self._max_message_bytes = max(1024, int(max_message_bytes))
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._write_lock = asyncio.Lock()
        self._has_sent_audio = False
        self._connected = False
        self._closed = False

    @property
    def model_id(self) -> str:
        return self._model_spec.model_id

    @property
    def region(self) -> CallLioDashScopeRegion:
        return self._region

    @property
    def upstream_url(self) -> str:
        return self._upstream_url

    def build_session_update_payload(self, *, instructions: str | None = None) -> dict[str, object]:
        turn_detection: dict[str, object] | None
        if self._vad_mode == 'semantic_vad':
            turn_detection = {
                'type': 'server_vad',
                'threshold': 0.5,
                'silence_duration_ms': 600,
                'create_response': True,
            }
            if self._model_spec.supports_smart_turn:
                turn_detection['smart_turn'] = True
        else:
            turn_detection = None

        return {
            'type': 'session.update',
            'session': {
                'modalities': ['text', 'audio'],
                'instructions': instructions if instructions is not None else self._system_instruction,
                'input_audio_format': 'pcm16',
                'output_audio_format': 'pcm16',
                'turn_detection': turn_detection,
                'tools': self._tools,
            },
        }

    async def _send_ws_frame(self, opcode: int, payload: bytes) -> None:
        # P0-2: Serialize concurrent StreamWriter write() + drain() under asyncio.Lock
        async with self._write_lock:
            if self._writer is None or self._closed:
                raise CallLioUpstreamUnavailableError('upstream_socket_closed')
            mask = secrets.token_bytes(4)
            length = len(payload)
            header = bytearray([0x80 | (opcode & 0x0F)])
            if length < 126:
                header.append(0x80 | length)
            elif length < 65_536:
                header.append(0x80 | 126)
                header.extend(struct.pack('!H', length))
            else:
                header.append(0x80 | 127)
                header.extend(struct.pack('!Q', length))
            header.extend(mask)
            masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            self._writer.write(bytes(header) + masked)
            await self._writer.drain()

    async def _send_json(self, obj: Mapping[str, object]) -> None:
        raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        await self._send_ws_frame(0x1, raw)

    async def _recv_ws_frame(self) -> tuple[bool, int, bytes] | None:
        if self._reader is None or self._closed:
            return None
        try:
            hdr = await self._reader.readexactly(2)
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            return None
        b0, b1 = hdr[0], hdr[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        is_masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        try:
            if length == 126:
                length = struct.unpack('!H', await self._reader.readexactly(2))[0]
            elif length == 127:
                length = struct.unpack('!Q', await self._reader.readexactly(8))[0]
            # P0-2: Enforce hard max frame size BEFORE reading payload bytes (anti-OOM!)
            if length > self._max_message_bytes:
                await self.close('frame_too_large')
                raise CallLioUpstreamUnavailableError('upstream_frame_too_large', f'WS frame exceeded {self._max_message_bytes} bytes')
            if opcode >= 0x8 and (not fin or length > 125):
                await self.close('protocol_error')
                raise CallLioUpstreamUnavailableError('upstream_protocol_error', 'Invalid RFC 6455 control frame')
            mask = await self._reader.readexactly(4) if is_masked else b''
            data = await self._reader.readexactly(length)
        except CallLioUpstreamUnavailableError:
            raise
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            return None
        if is_masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return fin, opcode, data

    async def connect(self) -> dict[str, object]:
        parsed = urlsplit(self._upstream_url)
        host = parsed.hostname or ''
        port = parsed.port or 443
        path_and_query = parsed.path + (f'?{parsed.query}' if parsed.query else '')
        ssl_ctx = ssl.create_default_context()
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host=host, port=port, ssl=ssl_ctx, server_hostname=host),
                timeout=self._connect_timeout,
            )
        except Exception as exc:
            raise CallLioUpstreamUnavailableError('upstream_connect_failed', f'TLS connect failed: {type(exc).__name__}') from exc

        self._reader = reader
        self._writer = writer
        ws_key = base64.b64encode(secrets.token_bytes(16)).decode('ascii')
        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + self._WS_GUID).encode('ascii')).digest()
        ).decode('ascii')

        req_lines = [
            f'GET {path_and_query} HTTP/1.1',
            f'Host: {host}',
            'Upgrade: websocket',
            'Connection: Upgrade',
            f'Sec-WebSocket-Key: {ws_key}',
            'Sec-WebSocket-Version: 13',
            f'Authorization: Bearer {self._api_key}',
            'User-Agent: Go2China-CallLio/1.0',
            '',
            '',
        ]
        try:
            writer.write('\r\n'.join(req_lines).encode('ascii'))
            await asyncio.wait_for(writer.drain(), timeout=self._connect_timeout)
            raw_hdr = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), timeout=self._connect_timeout)
        except Exception as exc:
            await self.close('handshake_io_error')
            raise CallLioUpstreamUnavailableError('upstream_handshake_failed', f'WS handshake I/O failed: {type(exc).__name__}') from exc

        lines = raw_hdr.decode('latin-1', errors='replace').split('\r\n')
        status_line = lines[0] if lines else ''
        if ' 101 ' not in status_line:
            await self.close('handshake_rejected')
            raise CallLioUpstreamUnavailableError('upstream_handshake_rejected', status_line[:80])

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ':' in line:
                k, v = line.split(':', 1)
                headers[k.strip().lower()] = v.strip()
        if headers.get('sec-websocket-accept') != expected_accept:
            await self.close('invalid_ws_accept')
            raise CallLioUpstreamUnavailableError('upstream_invalid_accept')

        # P2-4: Send session.update and loop up to deadline awaiting EXPLICIT session.ready(media_ready=True)!
        await self._send_json(self.build_session_update_payload())
        deadline = time.monotonic() + self._connect_timeout
        ack: dict[str, object] | None = None
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                await self.close('upstream_session_init_timeout')
                raise CallLioUpstreamUnavailableError('upstream_session_init_timeout')
            try:
                ev = await asyncio.wait_for(self.receive_event(), timeout=rem)
            except asyncio.TimeoutError as exc:
                await self.close('upstream_session_init_timeout')
                raise CallLioUpstreamUnavailableError('upstream_session_init_timeout') from exc
            if ev is None:
                await self.close('upstream_session_init_failed')
                raise CallLioUpstreamUnavailableError('upstream_session_init_failed')
            if ev.get('type') == 'session.error':
                await self.close('upstream_session_init_failed')
                raise CallLioUpstreamUnavailableError(str(ev.get('code') or 'upstream_session_init_failed'))
            if ev.get('type') == 'session.ready' and ev.get('media_ready') is True:
                ack = ev
                break
        self._connected = True
        return {
            'media_ready': True,
            'model': self._model_spec.model_id,
            'region': self._region,
            'upstream_ack': ack,
        }

    async def send_audio_pcm16(self, pcm16_b64: str) -> None:
        await self._send_json({'type': 'input_audio_buffer.append', 'audio': pcm16_b64})
        self._has_sent_audio = True

    async def commit_audio(self) -> None:
        await self._send_json({'type': 'input_audio_buffer.commit'})

    async def interrupt(self) -> None:
        await self._send_json({'type': 'response.cancel'})

    async def send_camera_frame(self, image_b64: str, mime_type: str = 'image/jpeg') -> None:
        del mime_type  # DashScope Qwen-Omni-Realtime uses raw base64 JPEG/PNG in `image` (<= 256 KiB)
        if not self._model_spec.supports_camera_frames or not image_b64 or len(image_b64) > 262_144:
            return
        # DashScope rejects `input_image_buffer.append` if sent before any `input_audio_buffer.append`
        if not self._has_sent_audio:
            await self.send_audio_pcm16(base64.b64encode(b'\x00' * 640).decode('ascii'))
        await self._send_json({
            'type': 'input_image_buffer.append',
            'image': image_b64,
        })

    async def update_context(self, instructions: str) -> None:
        self._system_instruction = instructions
        await self._send_json(self.build_session_update_payload(instructions=instructions))

    async def update_vad_mode(self, vad_mode: CallLioVadMode) -> None:
        self._vad_mode = normalize_call_lio_vad_mode(vad_mode)
        await self._send_json(self.build_session_update_payload())

    async def send_tool_output(self, call_id: str, output_json: str) -> None:
        await self._send_json({
            'type': 'conversation.item.create',
            'item': {
                'type': 'function_call_output',
                'call_id': call_id,
                'output': output_json,
            },
        })
        await self._send_json({'type': 'response.create'})

    async def request_pause(self) -> None:
        # Verified live on Beijing DashScope (EG-09): `/api-ws/v1/realtime` rejects `session.pause`
        # with `invalid_value` (which would terminate an active call). Only `/api-ws/v1/live`
        # (`dashscope_live_ws`, e.g. `qwen-audio-4-live`) speaks wire `session.pause`/`session.resume`.
        # Never synthesize a fake `session.paused` ACK (RT-29 iron law preserved).
        if self._model_spec.adapter_kind != 'dashscope_live_ws':
            return
        await self._send_json({'type': 'session.pause'})

    async def request_resume(self) -> None:
        if self._model_spec.adapter_kind != 'dashscope_live_ws':
            return
        await self._send_json({'type': 'session.resume'})

    @staticmethod
    def normalize_upstream_event(raw: Mapping[str, Any]) -> dict[str, object]:
        ev_type = str(raw.get('type') or '')
        if ev_type == 'session.created':
            # Do NOT emit `session.ready` on `session.created`: wait for `session.updated` ACK
            # so `connect()` verifies instructions, tools, PCM16, and VAD were accepted by DashScope.
            return {'type': 'session.created'}
        if ev_type == 'session.updated':
            return {'type': 'session.ready', 'media_ready': True}
        if ev_type in ('response.audio.delta', 'audio.delta'):
            return {
                'type': 'audio.delta',
                'pcm16_b64': str(raw.get('delta') or raw.get('pcm16_b64') or ''),
                'sample_rate': int(raw.get('sample_rate') or 24_000),
                'response_id': raw.get('response_id'),
            }
        if ev_type in ('input_audio_buffer.speech_started', 'audio.clear', 'response.cancelled'):
            return {'type': 'audio.clear', 'response_id': raw.get('response_id')}
        if ev_type == 'response.done':
            resp = raw.get('response')
            if isinstance(resp, Mapping) and resp.get('status') == 'cancelled':
                return {'type': 'audio.clear', 'response_id': resp.get('id') or raw.get('response_id')}
            return {'type': 'response.done'}
        if ev_type in ('response.audio_transcript.delta', 'response.text.delta'):
            return {'type': 'caption', 'speaker': 'assistant', 'text': str(raw.get('delta') or ''), 'is_final': False}
        if ev_type in ('response.audio_transcript.done', 'response.text.done'):
            return {'type': 'caption', 'speaker': 'assistant', 'text': str(raw.get('transcript') or raw.get('text') or ''), 'is_final': True}
        if ev_type == 'conversation.item.input_audio_transcription.completed':
            return {'type': 'caption', 'speaker': 'user', 'text': str(raw.get('transcript') or ''), 'is_final': True}
        if ev_type == 'session.paused':
            return {'type': 'session.paused', 'half_rate': True, 'upstream_acked': True}
        if ev_type == 'session.resumed':
            return {'type': 'session.resumed', 'upstream_acked': True}
        if ev_type == 'response.function_call_arguments.done':
            return {
                'type': 'tool.call',
                'call_id': str(raw.get('call_id') or ''),
                'tool_name': str(raw.get('name') or ''),
                'arguments_raw': str(raw.get('arguments') or '{}'),
            }
        if ev_type == 'error' or (not ev_type and raw.get('code') and raw.get('message')):
            err = raw.get('error') if isinstance(raw.get('error'), Mapping) else {}
            return {
                'type': 'session.error',
                'code': str(err.get('code') or raw.get('code') or 'upstream_error'),
                'message': str(err.get('message') or raw.get('message') or 'Upstream realtime error'),
            }
        return {'type': ev_type or 'noop'}

    async def receive_event(self) -> dict[str, object] | None:
        # P0-2: Complete RFC 6455 FIN + continuation(0x0) reassembly with interleaved control frames & 4 MiB ceiling
        frag_opcode: int | None = None
        frag_chunks: list[bytes] = []
        frag_total = 0

        while not self._closed:
            frame = await self._recv_ws_frame()
            if frame is None:
                return None
            fin, opcode, data = frame
            # RFC 6455 §5.4: Control frames may be injected in the middle of a fragmented message
            if opcode == 0x8:  # Close
                await self.close('upstream_closed')
                return None
            if opcode == 0x9:  # Ping -> Pong
                await self._send_ws_frame(0xA, data)
                continue
            if opcode == 0xA:  # Pong
                continue

            if opcode in (0x1, 0x2):  # Text or Binary start frame
                if frag_opcode is not None:
                    await self.close('protocol_error')
                    raise CallLioUpstreamUnavailableError('upstream_protocol_error', 'Unexpected data frame during fragmentation')
                if fin:
                    assembled_opcode = opcode
                    assembled = data
                else:
                    frag_opcode = opcode
                    frag_chunks = [data]
                    frag_total = len(data)
                    continue
            elif opcode == 0x0:  # Continuation frame
                if frag_opcode is None:
                    await self.close('protocol_error')
                    raise CallLioUpstreamUnavailableError('upstream_protocol_error', 'Unexpected continuation frame')
                frag_total += len(data)
                if frag_total > self._max_message_bytes:
                    await self.close('message_too_large')
                    raise CallLioUpstreamUnavailableError(
                        'upstream_message_too_large',
                        f'Reassembled WS message exceeded {self._max_message_bytes} bytes',
                    )
                frag_chunks.append(data)
                if not fin:
                    continue
                assembled_opcode = frag_opcode
                assembled = b''.join(frag_chunks)
                frag_opcode = None
                frag_chunks = []
                frag_total = 0
            else:
                continue

            if assembled_opcode == 0x1:  # Text JSON
                try:
                    parsed = json.loads(assembled.decode('utf-8'))
                except (ValueError, UnicodeDecodeError):
                    continue
                if isinstance(parsed, Mapping):
                    return self.normalize_upstream_event(parsed)
        return None

    async def close(self, reason: str = 'normal') -> None:
        if self._closed:
            return
        self._closed = True
        writer = self._writer
        self._writer = None
        self._reader = None
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


class RealtimeAdapterRegistry:
    """Registry mapping Slot 8 realtime models to pluggable adapters (zero DeepSeek)."""

    def __init__(self) -> None:
        self._specs = dict(CALL_LIO_REALTIME_MODEL_REGISTRY)

    def list_models(self) -> tuple[str, ...]:
        return tuple(self._specs.keys())

    def get_spec(self, model_id: str) -> CallLioRealtimeModelSpec:
        return get_call_lio_realtime_model_spec(model_id)

    def create_adapter(
        self,
        *,
        model_id: str,
        region: CallLioDashScopeRegion,
        api_key: str,
        vad_mode: CallLioVadMode = 'semantic_vad',
        system_instruction: str = '',
        tools: Sequence[Mapping[str, object]] = (),
        connect_timeout_seconds: float = 8.0,
    ) -> DashScopeRealtimeWSAdapter:
        spec = self.get_spec(model_id)
        return DashScopeRealtimeWSAdapter(
            api_key=api_key,
            region=region,
            model=spec.model_id,
            vad_mode=vad_mode,
            system_instruction=system_instruction,
            tools=tools,
            connect_timeout_seconds=connect_timeout_seconds,
        )


# ---------------------------------------------------------------------------
# Call Lio Control-Plane Gateway
# ---------------------------------------------------------------------------


def _fail_closed_qwen_minter(**_kwargs: Any) -> MintedDirectMediaTicket:
    raise CallLioUpstreamUnavailableError(
        'realtime_minter_not_configured',
        'Production Call Lio forbids silent DryRun token minting',
    )


def _fail_closed_gemini_minter(**_kwargs: Any) -> MintedDirectMediaTicket:
    raise CallLioUpstreamUnavailableError(
        'realtime_minter_not_configured',
        'Production Call Lio forbids silent DryRun token minting',
    )


class CallLioGateway:
    """Thread-safe full-duplex Call Lio control-plane gateway & server-clock anti-burn state machine."""

    def __init__(
        self,
        *,
        track1_overseas_pool: ProviderKeyPool | None = None,
        track1_cn_pool: ProviderKeyPool | None = None,
        track2_gemini_pool: ProviderKeyPool | None = None,
        budget_guard: VoiceLensBudgetGuard | None = None,
        wallet_port: VoiceWalletPort | None = None,
        tool_bridge: CallLioToolBridge | None = None,
        latency_tracker: VoiceLensLatencyTracker | None = None,
        qwen_token_minter: QwenTokenMinter | None = None,
        gemini_token_minter: GeminiTokenMinter | None = None,
        mono_clock: Callable[[], float] = time.monotonic,
        utc_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        env: Mapping[str, str] | None = None,
        session_cap_micro_usd: int | None = None,
        audio_corpus_root: Any | None = None,
        zombie_heartbeat_timeout_seconds: float = CALL_LIO_ZOMBIE_HEARTBEAT_TIMEOUT_SECONDS,
        max_retained_ended_sessions: int = CALL_LIO_MAX_RETAINED_ENDED_SESSIONS,
        on_upstream_disconnect: Callable[[str, str], None] | None = None,
        auto_grant_free_trial: bool = False,
        supervisor_poll_interval_seconds: float = 1.0,
        production_mode: bool = False,
        realtime_adapter_factory: Callable[..., RealtimeUpstreamAdapter] | None = None,
        ws_ticket_secret: bytes | None = None,
    ) -> None:
        self._track1_overseas = track1_overseas_pool
        self._track1_cn = track1_cn_pool
        self._track2_gemini = track2_gemini_pool
        self.budget = budget_guard if budget_guard is not None else VoiceLensBudgetGuard()
        self.wallet: VoiceWalletPort = wallet_port if wallet_port is not None else InMemoryVoiceWalletService()
        self.tools = tool_bridge if tool_bridge is not None else CallLioToolBridge()
        self.latency = latency_tracker if latency_tracker is not None else VoiceLensLatencyTracker()
        self.production_mode = bool(production_mode)
        self.adapter_registry = RealtimeAdapterRegistry()
        self._realtime_adapter_factory = realtime_adapter_factory
        if self.production_mode:
            # Strict fail-closed: production NEVER silently falls back to DryRun fake ticket minting!
            self._qwen_minter: QwenTokenMinter = (
                qwen_token_minter if qwen_token_minter is not None else _fail_closed_qwen_minter
            )
            self._gemini_minter: GeminiTokenMinter = (
                gemini_token_minter if gemini_token_minter is not None else _fail_closed_gemini_minter
            )
        else:
            dry_run = DryRunEphemeralTokenMinter()
            self._qwen_minter = qwen_token_minter if qwen_token_minter is not None else dry_run.mint_qwen
            self._gemini_minter = gemini_token_minter if gemini_token_minter is not None else dry_run.mint_gemini
        self._mono = mono_clock
        self._utc = utc_clock
        self._env = env
        self.ws_tickets = (
            CallLioWSTicketService(secret=ws_ticket_secret, utc_clock=utc_clock)
            if ws_ticket_secret is not None
            else CallLioWSTicketService.from_env(env, utc_clock=utc_clock)
        )
        self._explicit_session_cap = session_cap_micro_usd
        self._audio_corpus_root = audio_corpus_root
        self._zombie_timeout_seconds = max(30.0, float(zombie_heartbeat_timeout_seconds))
        self._max_retained_ended = max(1, int(max_retained_ended_sessions))
        self._on_upstream_disconnect = on_upstream_disconnect
        self._auto_grant_free_trial = bool(auto_grant_free_trial)
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, CallLioSession] = OrderedDict()
        self._active_by_account: dict[str, str] = {}
        self._in_flight_starts: dict[str, tuple[str, float]] = {}
        self.supervisor = CallLioSessionSupervisor(
            self,
            poll_interval_seconds=supervisor_poll_interval_seconds,
        )

    def start_supervisor(self) -> None:
        self.supervisor.start()

    def stop_supervisor(self, *, timeout: float = 2.0) -> None:
        self.supervisor.stop(timeout=timeout)

    def _require_persistent_if_multi_worker(
        self,
        env_src: Mapping[str, str] | None,
        *,
        require_ws_ticket_secret: bool = False,
    ) -> None:
        """RT-33 + P1-3 fail-closed guard: refuse in-memory wallet/daily stores or unshared WS secret when CJ_API_PROCESSES > 1."""
        if is_multi_worker_runtime(env_src):
            if not bool(getattr(self.wallet, 'is_persistent', False)):
                raise CallLioPersistenceRequiredError('persistent_wallet_required_for_multi_worker')
            if not self.budget.is_voice_seconds_persistent:
                raise CallLioPersistenceRequiredError('persistent_voice_daily_usage_required_for_multi_worker')
            if require_ws_ticket_secret and not self.ws_tickets.has_shared_secret:
                raise CallLioPersistenceRequiredError('shared_ws_ticket_secret_required_for_multi_worker')

    def _pool_for_track1(self, pool_region: PoolRegion) -> ProviderKeyPool | None:
        if pool_region == 'cn_mainland':
            return self._track1_cn
        if pool_region == 'overseas':
            return self._track1_overseas
        raise CrossRegionFallbackError('unsupported_pool_region')

    def _release_lease(self, lease: KeyLease | None) -> None:
        if lease is None:
            return
        if lease.provider == PROVIDER_DASHSCOPE_SG and self._track1_overseas is not None:
            self._track1_overseas.release(lease.alias)
        elif lease.provider == PROVIDER_DASHSCOPE_CN and self._track1_cn is not None:
            self._track1_cn.release(lease.alias)
        elif lease.provider == PROVIDER_GEMINI_LIVE and self._track2_gemini is not None:
            self._track2_gemini.release(lease.alias)

    def _notify_upstream_disconnect(self, session_id: str, reason: str) -> None:
        cb = self._on_upstream_disconnect
        if cb is not None:
            try:
                cb(session_id, reason)
            except Exception:
                _AUDIT.warning('CALL_LIO_UPSTREAM_DISCONNECT_CB_ERROR session_id=%s', session_id)

    @staticmethod
    def _assert_minted_ticket_safe(ticket: MintedDirectMediaTicket, lease: KeyLease) -> None:
        """Block raw API key leaks and non-allowlisted host/scheme redirects."""
        tok = (ticket.ephemeral_token or '').strip()
        if not tok:
            raise CallLioComplianceError('empty_ephemeral_token_rejected')
        if lease.api_key in tok or tok == lease.api_key:
            raise CallLioComplianceError('raw_api_key_leak_blocked')
        if ticket.provider != lease.provider:
            raise CallLioComplianceError('minted_ticket_provider_mismatch')

        ws_parsed = urlsplit(ticket.ws_live_url or '')
        if (
            ws_parsed.scheme != 'wss'
            or not ws_parsed.hostname
            or ws_parsed.username is not None
            or ws_parsed.password is not None
            or ws_parsed.fragment
            or not is_allowed_provider_host(lease.provider, ws_parsed.hostname)
        ):
            raise CallLioComplianceError('minted_ws_url_not_allowlisted')
        if lease.provider in (PROVIDER_DASHSCOPE_SG, PROVIDER_DASHSCOPE_CN) and ws_parsed.path != QWEN_LIVE_WS_PATH:
            raise CallLioComplianceError('minted_qwen_ws_path_invalid')

        rtc_parsed = urlsplit(ticket.webrtc_url or '')
        if (
            rtc_parsed.scheme != 'https'
            or not rtc_parsed.hostname
            or rtc_parsed.username is not None
            or rtc_parsed.password is not None
            or rtc_parsed.fragment
            or not is_allowed_provider_host(lease.provider, rtc_parsed.hostname)
        ):
            raise CallLioComplianceError('minted_webrtc_url_not_allowlisted')

    def get_sos_card(self, *, locale: str = 'en') -> dict[str, object]:
        """Always-free static SOS response — NEVER blocked by wallet=0, budget=0, or switch=off."""
        return build_static_sos_card(locale)

    def _build_track3_fallback_response(
        self,
        *,
        locale: str,
        code: str,
        status_code: int,
        remaining_wallet_seconds: int = 0,
        retry_after_seconds: int = 0,
    ) -> dict[str, object]:
        loc = normalize_voice_lens_locale(locale)
        notice_key = code if code in CALL_LIO_NOTICES_I18N else 'cloud_unavailable_fallback'
        out: dict[str, object] = {
            'ok': False,
            'status_code': status_code,
            'code': code,
            'track': 'track3_offline_ios26',
            'track_label': CALL_LIO_TRACK_LABELS_I18N['track3_offline_ios26'][loc],
            'media_plane': 'on_device_offline',
            'audio_media_proxied': False,
            'fallback': {
                'track': 'track3_offline_ios26',
                'engine': 'apple-speech-analyzer-ios26',
                'min_ios_version': '26.0',
                'micro_usd_cost': 0,
            },
            'notice': CALL_LIO_NOTICES_I18N[notice_key][loc],
            'remaining_wallet_seconds': max(0, remaining_wallet_seconds),
            'sos_card': build_static_sos_card(loc),
        }
        if retry_after_seconds > 0:
            out['retry_after_seconds'] = int(retry_after_seconds)
        return out

    def _prune_ended_sessions_locked(self) -> None:
        ended_ids = [sid for sid, s in self._sessions.items() if s.state == 'ENDED']
        overflow = len(ended_ids) - self._max_retained_ended
        if overflow > 0:
            for sid in ended_ids[:overflow]:
                self._sessions.pop(sid, None)

    def _hydrate_from_wallet_record(
        self,
        rec: VoiceSessionRecord,
        *,
        now_mono: float,
        now_utc: datetime,
    ) -> CallLioSession:
        """Hydrate a CallLioSession from durable PG17 / shared VoiceWalletPort storage (RT-33)."""
        gw = dict(rec.gateway_state or {})
        track_val: CallLioTrack = gw.get('track') or (
            'track2_gemini_live_1'
            if rec.track == 'track2_gemini'
            else ('track3_offline_ios26' if rec.track == 'track3_on_device' else 'track1_qwen_audio_4_live')
        )
        pool_reg: PoolRegion = gw.get('pool_region') or ('cn_mainland' if rec.pricing_region == 'cn-beijing' else 'overseas')
        pricing_reg: VoicePricingRegion = (
            rec.pricing_region if rec.pricing_region in ('cn-beijing', 'ap-southeast-1') else 'cn-beijing'
        )
        # P1-2: Strictly anchor monotonic clocks from durable UTC timestamps relative to THIS process's
        # (now_mono, now_utc) — NEVER reuse another process's raw `time.monotonic()` value!
        elapsed_since_start = max(0.0, (now_utc - rec.started_at).total_seconds())
        started_mono = now_mono - elapsed_since_start

        media_ready_mono: float | None = None
        if rec.media_ready_at is not None:
            media_ready_mono = now_mono - max(0.0, (now_utc - rec.media_ready_at).total_seconds())

        last_tick_utc: datetime | None = rec.last_heartbeat_at
        raw_tick_iso = gw.get('last_tick_at_utc')
        if isinstance(raw_tick_iso, str) and raw_tick_iso.strip():
            try:
                parsed_tick = datetime.fromisoformat(raw_tick_iso.strip())
                if parsed_tick.tzinfo is not None:
                    parsed_tick = parsed_tick.astimezone(timezone.utc)
                    if last_tick_utc is None or parsed_tick > last_tick_utc:
                        last_tick_utc = parsed_tick
            except ValueError:
                pass
        if last_tick_utc is None:
            last_tick_utc = rec.media_ready_at or rec.started_at
        last_tick_mono = now_mono - max(0.0, (now_utc - last_tick_utc).total_seconds())

        raw_state = gw.get('state')
        if rec.status != 'active':
            state_val: CallLioSessionState = 'ENDED'
        elif raw_state in ('AWAITING_MEDIA', 'ACTIVE', 'STANDBY_HALF_PRICE', 'PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING'):
            state_val = raw_state  # type: ignore[assignment]
        else:
            state_val = 'ACTIVE' if rec.media_ready_at is not None else 'AWAITING_MEDIA'

        max_wall = int(gw.get('max_wall_clock_seconds') or (
            rec.max_session_seconds
            + int(CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS)
            + int(CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS)
        ))
        return CallLioSession(
            session_id=rec.session_id,
            account_id=rec.account_id,
            scope_hash=str(gw.get('scope_hash') or self.budget.scope_hash(rec.account_id)),
            tier=gw.get('tier') if gw.get('tier') in ('free', 'paid') else 'paid',
            locale=str(gw.get('locale') or 'en'),
            pool_region=pool_reg,
            pricing_region=pricing_reg,
            transport=gw.get('transport') if gw.get('transport') in SUPPORTED_CALL_LIO_TRANSPORTS else 'webrtc',
            vad_mode=gw.get('vad_mode') if gw.get('vad_mode') in SUPPORTED_CALL_LIO_VAD_MODES else 'semantic_vad',
            track=track_val,
            model=str(gw.get('model') or QWEN_AUDIO_4_LIVE_MODEL),
            key_lease=None,
            session_cap_micro_usd=int(gw.get('session_cap_micro_usd', rec.session_cap_micro_usd)),
            max_session_seconds=rec.max_session_seconds,
            max_wall_clock_seconds=max_wall,
            started_at_mono=started_mono,
            last_tick_mono=last_tick_mono,
            started_at_utc=rec.started_at,
            state=state_val,
            media_ready_at_mono=media_ready_mono,
            media_ready_at_utc=rec.media_ready_at,
            last_heartbeat_utc=rec.last_heartbeat_at,
            upstream_paused_acked=bool(gw.get('upstream_paused_acked', rec.upstream_paused)),
            lease_epoch=rec.lease_epoch,
            active_seconds_dec=Decimal(str(gw.get('active_seconds_dec', rec.active_seconds))),
            standby_seconds_dec=Decimal(str(gw.get('standby_seconds_dec', rec.standby_seconds))),
            paused_seconds_dec=Decimal(str(gw.get('paused_seconds_dec', '0'))),
            current_reconnect_paused_dec=Decimal(str(gw.get('current_reconnect_paused_dec', '0'))),
            total_reconnect_paused_dec=Decimal(str(gw.get('total_reconnect_paused_dec', '0'))),
            current_tool_paused_dec=Decimal(str(gw.get('current_tool_paused_dec', '0'))),
            total_tool_paused_dec=Decimal(str(gw.get('total_tool_paused_dec', '0'))),
            continuous_silence_dec=Decimal(str(gw.get('continuous_silence_dec', '0'))),
            high_noise_dec=Decimal(str(gw.get('high_noise_dec', '0'))),
            push_to_talk_hint_emitted=bool(gw.get('push_to_talk_hint_emitted', False)),
            micro_usd_cost=max(int(gw.get('micro_usd_cost', 0)), rec.micro_usd_cost),
            wallet_seconds_charged_to_budget=int(gw.get('wallet_seconds_charged_to_budget', 0)),
            wallet_initial_remaining_seconds=(
                int(gw['wallet_initial_remaining_seconds'])
                if isinstance(gw.get('wallet_initial_remaining_seconds'), int)
                else None
            ),
            awaiting_media_timeout_seconds=(
                float(gw['awaiting_media_timeout_seconds'])
                if isinstance(gw.get('awaiting_media_timeout_seconds'), (int, float))
                else None
            ),
            ws_ticket_jti=str(gw['ws_ticket_jti']) if isinstance(gw.get('ws_ticket_jti'), str) else None,
            ws_ticket_consumed=bool(gw.get('ws_ticket_consumed', False)),
            unbilled_overrun_seconds=int(gw.get('unbilled_overrun_seconds', 0)),
            platform_reconciliation_micro_usd=int(gw.get('platform_reconciliation_micro_usd', 0)),
            end_reason=rec.end_reason,
        )

    def _persist_session_state_locked(self, session: CallLioSession, *, now_utc: datetime) -> None:
        if session.state == 'ENDED':
            return
        try:
            updated = self.wallet.save_session_gateway_state(
                account_id=session.account_id,
                session_id=session.session_id,
                expected_lease_epoch=session.lease_epoch,
                active_seconds=session.active_seconds_int,
                standby_seconds=session.standby_seconds_int,
                micro_usd_cost=session.micro_usd_cost,
                media_ready_at=session.media_ready_at_utc,
                last_heartbeat_at=session.last_heartbeat_utc or now_utc,
                upstream_paused=session.upstream_paused_acked,
                gateway_state=session.to_durable_gateway_state(),
                now=now_utc,
            )
            session.lease_epoch = updated.lease_epoch
        except Exception:
            # Refresh epoch if another worker updated concurrently; caller remains safe under wallet transaction
            rec = self.wallet.get_session(session.account_id, session.session_id)
            if rec is not None and rec.status == 'active':
                session.lease_epoch = rec.lease_epoch

    def _get_owned_session_locked(self, session_id: str, account_id: str) -> CallLioSession:
        """Look up session locally or transparently hydrate from durable VoiceWalletPort (RT-33)."""
        session = self._sessions.get(session_id)
        if session is not None:
            if session.account_id != account_id:
                raise CallLioSessionNotFoundError('call_lio_session_not_found')
            # Sync if another process advanced or settled this session
            rec = self.wallet.get_session(account_id, session_id)
            if rec is not None and (rec.status != 'active' or rec.lease_epoch > session.lease_epoch):
                hydrated = self._hydrate_from_wallet_record(
                    rec,
                    now_mono=float(self._mono()),
                    now_utc=self._utc(),
                )
                hydrated.key_lease = session.key_lease
                hydrated.audio_guide_context = session.audio_guide_context
                hydrated.confirmed_changes = session.confirmed_changes
                hydrated.pending_trip_drafts = session.pending_trip_drafts
                hydrated.linked_official_cards = session.linked_official_cards
                hydrated.transcript_turns = session.transcript_turns
                hydrated.settlement_result = session.settlement_result
                hydrated.summary_card = session.summary_card
                self._sessions[session_id] = hydrated
                return hydrated
            return session

        rec = self.wallet.get_session(account_id, session_id)
        if rec is None:
            raise CallLioSessionNotFoundError('call_lio_session_not_found')
        hydrated = self._hydrate_from_wallet_record(
            rec,
            now_mono=float(self._mono()),
            now_utc=self._utc(),
        )
        self._sessions[session_id] = hydrated
        if hydrated.state != 'ENDED':
            self._active_by_account[account_id] = session_id
        return hydrated

    def _active_rate_micro_usd(self, session: CallLioSession) -> int:
        if session.track == 'track2_gemini_live_1':
            return GEMINI_LIVE_CALL_ACTIVE_MICRO_USD_PER_SECOND
        if session.track == 'track3_offline_ios26':
            return 0
        return get_realtime_voice_rate_card(region=session.pricing_region).active_micro_usd_per_second

    def _standby_rate_micro_usd(self, session: CallLioSession) -> int:
        if session.track == 'track2_gemini_live_1':
            return GEMINI_LIVE_CALL_STANDBY_MICRO_USD_PER_SECOND
        if session.track == 'track3_offline_ios26':
            return 0
        return get_realtime_voice_rate_card(region=session.pricing_region).standby_micro_usd_per_second

    def _compute_session_micro_usd(self, session: CallLioSession) -> int:
        if session.track == 'track1_qwen_audio_4_live':
            return compute_realtime_voice_micro_usd(
                active_seconds=session.active_seconds_dec,
                standby_seconds=session.standby_seconds_dec,
                region=session.pricing_region,
                upstream_paused_acked=True,  # standby_seconds_dec ONLY accrues when upstream_paused_acked is True
            )
        if session.track == 'track2_gemini_live_1':
            return compute_gemini_live_call_micro_usd(
                active_seconds=session.active_seconds_dec,
                standby_seconds=session.standby_seconds_dec,
                upstream_paused_acked=True,
            )
        return 0

    def _remaining_cap_seconds_for_rate(self, session: CallLioSession, rate_micro_per_sec: int) -> Decimal:
        """Return exact integer seconds remaining before breaching `session.session_cap_micro_usd`."""
        if rate_micro_per_sec <= 0:
            return Decimal(session.max_session_seconds)
        current_cost = self._compute_session_micro_usd(session)
        rem_micro = max(0, session.session_cap_micro_usd - current_cost)
        return Decimal(rem_micro // rate_micro_per_sec)

    def _accrue_active_capped_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[Decimal, bool, bool]:
        """Accrue active seconds strictly bounded by BOTH wallet remaining and session_cap_micro_usd.

        Returns (accrued_seconds, hit_cap, hit_wallet_limit).
        """
        if elapsed <= 0:
            return Decimal('0'), False, False
        wallet_room = Decimal(max(0, session.max_session_seconds - session.raw_billable_wallet_seconds))
        active_rate = self._active_rate_micro_usd(session)
        cap_room = self._remaining_cap_seconds_for_rate(session, active_rate)
        allowed = min(elapsed, wallet_room, cap_room)
        if allowed > 0:
            session.active_seconds_dec += allowed
        overrun = elapsed - allowed
        if overrun > 0:
            overrun_int = int(overrun.to_integral_value(rounding=ROUND_CEILING))
            session.unbilled_overrun_seconds += overrun_int
            session.platform_reconciliation_micro_usd += overrun_int * active_rate
        hit_cap = cap_room <= wallet_room and (elapsed >= cap_room or self._compute_session_micro_usd(session) >= session.session_cap_micro_usd)
        hit_wallet = (not hit_cap) and (session.raw_billable_wallet_seconds >= session.max_session_seconds)
        return allowed, hit_cap, hit_wallet

    def _accrue_standby_capped_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[Decimal, bool, bool]:
        """Accrue half-price standby seconds ONLY when `session.upstream_paused_acked` is True (RT-29)."""
        if elapsed <= 0:
            return Decimal('0'), False, False
        if not session.upstream_paused_acked:
            # RT-29 hard rule: local standby without upstream `session.paused` ACK bills at full active rate!
            return self._accrue_active_capped_locked(session, elapsed)
        wallet_room_half_units = max(0, session.max_session_seconds - session.raw_billable_wallet_seconds) * 2
        wallet_room = Decimal(wallet_room_half_units)
        standby_rate = self._standby_rate_micro_usd(session)
        cap_room = self._remaining_cap_seconds_for_rate(session, standby_rate)
        allowed = min(elapsed, wallet_room, cap_room)
        if allowed > 0:
            session.standby_seconds_dec += allowed
        overrun = elapsed - allowed
        if overrun > 0:
            overrun_int = int(overrun.to_integral_value(rounding=ROUND_CEILING))
            session.unbilled_overrun_seconds += overrun_int
            session.platform_reconciliation_micro_usd += overrun_int * standby_rate
        hit_cap = cap_room <= wallet_room and (elapsed >= cap_room or self._compute_session_micro_usd(session) >= session.session_cap_micro_usd)
        hit_wallet = (not hit_cap) and (session.raw_billable_wallet_seconds >= session.max_session_seconds)
        return allowed, hit_cap, hit_wallet

    def _accrue_silence_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[bool, bool, bool, bool]:
        """Split silence across 30s standby & 60s hangup boundaries.

        Returns (standby_entered, hangup_hit, hit_cap, hit_wallet).
        RT-29: Half-rate standby applies ONLY when `session.upstream_paused_acked` is True!
        """
        if elapsed <= 0:
            return False, session.continuous_silence_dec >= _HANGUP_DEC, False, False
        prev_s = session.continuous_silence_dec
        target_s = prev_s + elapsed
        effective_end = min(target_s, _HANGUP_DEC)
        hit_cap = False
        hit_wallet = False
        if prev_s < _STANDBY_DEC:
            active_part = max(Decimal('0'), min(effective_end, _STANDBY_DEC) - prev_s)
            _, c1, w1 = self._accrue_active_capped_locked(session, active_part)
            hit_cap = hit_cap or c1
            hit_wallet = hit_wallet or w1
        if effective_end > _STANDBY_DEC and not hit_cap and not hit_wallet:
            standby_start = max(prev_s, _STANDBY_DEC)
            standby_part = max(Decimal('0'), effective_end - standby_start)
            _, c2, w2 = self._accrue_standby_capped_locked(session, standby_part)
            hit_cap = hit_cap or c2
            hit_wallet = hit_wallet or w2
        session.continuous_silence_dec = effective_end
        if prev_s < _STANDBY_DEC <= effective_end and effective_end < _HANGUP_DEC:
            session.state = 'STANDBY_HALF_PRICE'
            return True, False, hit_cap, hit_wallet
        return False, effective_end >= _HANGUP_DEC, hit_cap, hit_wallet

    def _accrue_reconnect_pause_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[Decimal, bool, bool]:
        """Accrue bounded reconnect pause (<=30s single, <=60s cumulative); bill overflow with hard cap."""
        if elapsed <= 0:
            return Decimal('0'), False, False
        single_rem = max(Decimal('0'), _MAX_SINGLE_RECONNECT_DEC - session.current_reconnect_paused_dec)
        total_rem = max(Decimal('0'), _MAX_TOTAL_RECONNECT_DEC - session.total_reconnect_paused_dec)
        allowed = min(elapsed, single_rem, total_rem)
        session.paused_seconds_dec += allowed
        session.current_reconnect_paused_dec += allowed
        session.total_reconnect_paused_dec += allowed
        overflow = elapsed - allowed
        hit_cap = False
        hit_wallet = False
        if (
            overflow > 0
            or session.current_reconnect_paused_dec >= _MAX_SINGLE_RECONNECT_DEC
            or session.total_reconnect_paused_dec >= _MAX_TOTAL_RECONNECT_DEC
        ):
            session.state = 'ACTIVE'
            session.current_reconnect_paused_dec = Decimal('0')
            if overflow > 0:
                _, hit_cap, hit_wallet = self._accrue_active_capped_locked(session, overflow)
        return overflow, hit_cap, hit_wallet

    def _accrue_tool_pause_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[Decimal, bool, bool]:
        """Accrue bounded tool-wait pause (<=20s single, <=60s cumulative); bill overflow with hard cap."""
        if elapsed <= 0:
            return Decimal('0'), False, False
        single_rem = max(Decimal('0'), _MAX_SINGLE_TOOL_DEC - session.current_tool_paused_dec)
        total_rem = max(Decimal('0'), _MAX_TOTAL_TOOL_DEC - session.total_tool_paused_dec)
        allowed = min(elapsed, single_rem, total_rem)
        session.paused_seconds_dec += allowed
        session.current_tool_paused_dec += allowed
        session.total_tool_paused_dec += allowed
        overflow = elapsed - allowed
        hit_cap = False
        hit_wallet = False
        if overflow > 0:
            _, hit_cap, hit_wallet = self._accrue_active_capped_locked(session, overflow)
        return overflow, hit_cap, hit_wallet

    def _settle_elapsed_until_locked(
        self,
        session: CallLioSession,
        now_mono: float,
        *,
        treat_active_as_silence: bool = False,
        enforce_heartbeat_timeout: bool = True,
    ) -> tuple[str | None, bool, Decimal, Decimal]:
        """RT-34 + RT-09 SINGLE locked interval-settlement function!

        Settles `[session.last_tick_mono, now_mono]` strictly according to the OLD `session.state`,
        advances `session.last_tick_mono` monotonically ONCE, and enforces the hard 90s heartbeat
        timeout, `$0.18` (session_cap_micro_usd) ceiling, and wallet remaining limit.

        Returns `(forced_end_reason, standby_entered, elapsed_dec, reconnect_overflow_dec)`.
        """
        if session.state == 'ENDED':
            return None, False, Decimal('0'), Decimal('0')

        effective_now = max(float(now_mono), session.last_tick_mono)

        # RT-09 + P2-4: Before trusted `media_ready` ACK, billing clock has NOT started (0s / $0)!
        if session.state == 'AWAITING_MEDIA' or session.media_ready_at_mono is None:
            session.last_tick_mono = effective_now
            awaiting_timeout = (
                session.awaiting_media_timeout_seconds
                if session.awaiting_media_timeout_seconds is not None
                else self._zombie_timeout_seconds
            )
            if enforce_heartbeat_timeout and (effective_now - session.started_at_mono) >= awaiting_timeout:
                return 'zombie_heartbeat_timeout', False, Decimal('0'), Decimal('0')
            return None, False, Decimal('0'), Decimal('0')

        raw_dt = max(0.0, effective_now - session.last_tick_mono)
        session.last_tick_mono = effective_now
        if raw_dt <= 0.0:
            return None, False, Decimal('0'), Decimal('0')

        zombie_hit = False
        billable_dt = raw_dt
        if (
            enforce_heartbeat_timeout
            and session.state in ('ACTIVE', 'STANDBY_HALF_PRICE', 'PAUSED_RECONNECTING', 'PAUSED_TOOL_WAIT')
            and raw_dt >= self._zombie_timeout_seconds
        ):
            # P0-3 + RT-09 HARD CAP: ALL post-media_ready states (including PAUSED_RECONNECTING /
            # PAUSED_TOOL_WAIT) are strictly capped at zombie_heartbeat_timeout_seconds (90s) on
            # missing heartbeat! Overrun is recorded for platform reconciliation, NEVER billed to user.
            zombie_hit = True
            billable_dt = self._zombie_timeout_seconds
            overrun_sec = int(math.ceil(max(0.0, raw_dt - billable_dt)))
            if overrun_sec > 0:
                session.unbilled_overrun_seconds += overrun_sec
                session.platform_reconciliation_micro_usd += overrun_sec * self._active_rate_micro_usd(session)

        elapsed = _to_nonneg_decimal(round(billable_dt, 3), name='elapsed')
        forced_end_reason: str | None = None
        standby_entered = False
        reconnect_overflow = Decimal('0')
        hit_cap = False
        hit_wallet = False

        if session.state == 'PAUSED_TOOL_WAIT':
            _, hit_cap, hit_wallet = self._accrue_tool_pause_locked(session, elapsed)
        elif session.state == 'PAUSED_RECONNECTING':
            reconnect_overflow, hit_cap, hit_wallet = self._accrue_reconnect_pause_locked(session, elapsed)
        elif session.state == 'STANDBY_HALF_PRICE' and session.upstream_paused_acked:
            # P1-1 / RT-29: Upstream `session.paused` ACK confirmed -> accrue strictly at 0.5x standby rate!
            if treat_active_as_silence:
                prev_s = session.continuous_silence_dec
                target_s = min(_HANGUP_DEC, prev_s + elapsed)
                eff_elapsed = max(Decimal('0'), target_s - prev_s)
                _, hit_cap, hit_wallet = self._accrue_standby_capped_locked(session, eff_elapsed)
                session.continuous_silence_dec = target_s
                if target_s >= _HANGUP_DEC:
                    forced_end_reason = 'inactivity_60s_auto_hangup'
            else:
                _, hit_cap, hit_wallet = self._accrue_standby_capped_locked(session, elapsed)
        elif session.state == 'STANDBY_HALF_PRICE' or (session.state == 'ACTIVE' and treat_active_as_silence):
            standby_entered, hit_hangup, hit_cap, hit_wallet = self._accrue_silence_locked(session, elapsed)
            if hit_hangup:
                forced_end_reason = 'inactivity_60s_auto_hangup'
        else:
            # ACTIVE
            _, hit_cap, hit_wallet = self._accrue_active_capped_locked(session, elapsed)

        if forced_end_reason is None:
            if hit_cap or self._compute_session_micro_usd(session) >= session.session_cap_micro_usd:
                forced_end_reason = 'session_micro_usd_cap'
            elif hit_wallet or session.raw_billable_wallet_seconds >= session.max_session_seconds:
                forced_end_reason = 'wallet_or_call_limit_reached'
            elif zombie_hit:
                forced_end_reason = 'zombie_heartbeat_timeout'
            elif (effective_now - session.started_at_mono) >= session.max_wall_clock_seconds:
                forced_end_reason = 'wall_clock_limit_reached'

        return forced_end_reason, standby_entered, elapsed, reconnect_overflow

    def _reap_zombies_locked(
        self,
        now_mono: float,
        *,
        account_id: str | None = None,
    ) -> list[str]:
        """Settle & release expired, zombie, or cap-breached sessions across local & shared store (RT-09 & P1-3)."""
        now_utc = self._utc()
        for acct, (_, started) in list(self._in_flight_starts.items()):
            if (now_mono - started) >= CALL_LIO_IN_FLIGHT_START_TIMEOUT_SECONDS:
                self._in_flight_starts.pop(acct, None)

        # Hydrate active sessions from shared store: when `account_id` is given, this runs under
        # `connect_scoped(account_id)` so PG17 FORCE RLS returns the caller's orphaned zombie session!
        for rec in self.wallet.list_active_sessions(account_id=account_id):
            if rec.session_id not in self._sessions:
                self._sessions[rec.session_id] = self._hydrate_from_wallet_record(
                    rec,
                    now_mono=now_mono,
                    now_utc=now_utc,
                )

        reaped: list[str] = []
        for sid, session in list(self._sessions.items()):
            if session.state == 'ENDED':
                continue
            if account_id is not None and session.account_id != account_id:
                continue
            wall_elapsed = max(0.0, now_mono - session.started_at_mono)
            since_tick = max(0.0, now_mono - session.last_tick_mono)

            if session.state == 'AWAITING_MEDIA' or session.media_ready_at_mono is None:
                awaiting_timeout = (
                    session.awaiting_media_timeout_seconds
                    if session.awaiting_media_timeout_seconds is not None
                    else self._zombie_timeout_seconds
                )
                if wall_elapsed >= awaiting_timeout:
                    self._notify_upstream_disconnect(sid, 'zombie_heartbeat_timeout')
                    self._finalize_session_locked(session, end_reason='zombie_heartbeat_timeout', now_mono=now_mono)
                    reaped.append(sid)
                continue

            standby_expired = (
                session.state == 'STANDBY_HALF_PRICE'
                and (session.continuous_silence_dec + _to_nonneg_decimal(round(since_tick, 3), name='dt')) >= _HANGUP_DEC
            )
            active_rate = self._active_rate_micro_usd(session)
            cap_sec_rem = (
                max(0, session.session_cap_micro_usd - session.micro_usd_cost) // active_rate
                if active_rate > 0
                else session.max_session_seconds
            )
            wallet_sec_rem = max(0, session.max_session_seconds - session.raw_billable_wallet_seconds)
            deadline_sec = min(self._zombie_timeout_seconds, float(cap_sec_rem), float(wallet_sec_rem))

            reason: str | None = None
            if standby_expired:
                reason = 'inactivity_60s_auto_hangup'
            elif since_tick >= self._zombie_timeout_seconds:
                reason = 'zombie_heartbeat_timeout'
            elif wall_elapsed >= session.max_wall_clock_seconds:
                reason = 'wall_clock_limit_reached'
            elif session.state == 'ACTIVE' and since_tick >= deadline_sec and deadline_sec >= 0:
                reason = 'session_micro_usd_cap' if cap_sec_rem <= wallet_sec_rem else 'wallet_or_call_limit_reached'

            if reason is not None:
                self._notify_upstream_disconnect(sid, reason)
                self._finalize_session_locked(session, end_reason=reason, now_mono=now_mono)
                reaped.append(sid)
        return reaped

    def reap_zombie_sessions(self, *, account_id: str | None = None) -> list[str]:
        """Public trigger to reap zombie/expired/capped sessions and disconnect upstream."""
        with self._lock:
            return self._reap_zombies_locked(float(self._mono()), account_id=account_id)

    def _mint_track1_with_skip(
        self,
        *,
        pool_region: PoolRegion,
        transport: CallLioTransportMode,
        ttl_seconds: int,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]],
        now_utc: datetime,
    ) -> tuple[KeyLease, MintedDirectMediaTicket] | None:
        pool = self._pool_for_track1(pool_region)
        if pool is None:
            return None
        expected_provider = PROVIDER_DASHSCOPE_CN if pool_region == 'cn_mainland' else PROVIDER_DASHSCOPE_SG
        if pool.provider != expected_provider or pool.pool_region != pool_region:
            raise CrossRegionFallbackError('track1_pool_region_mismatch')

        excluded: set[str] = set()
        while True:
            t0 = time.perf_counter()
            try:
                lease = pool.acquire(exclude_aliases=frozenset(excluded))
            except KeyPoolExhaustedError:
                return None
            if lease.pool_region != pool_region or lease.provider != expected_provider:
                pool.release(lease.alias)
                raise CrossRegionFallbackError('track1_lease_region_violation')
            try:
                ticket = self._qwen_minter(
                    lease=lease,
                    transport=transport,
                    ttl_seconds=ttl_seconds,
                    system_instruction=system_instruction,
                    tools=tools,
                    now=now_utc,
                )
                self._assert_minted_ticket_safe(ticket, lease)
                pool.report_success(lease.alias)
                return lease, ticket
            except EphemeralTokenMintError as exc:
                pool.report_failure(
                    lease.alias,
                    http_status=exc.http_status,
                    error_code=exc.error_code,
                    error_message=exc.error_message,
                )
                pool.release(lease.alias)
                excluded.add(lease.alias)
                self.latency.record('key_skip_ms', (time.perf_counter() - t0) * 1000.0)
            except Exception:
                pool.release(lease.alias)
                raise

    def _mint_track2_gemini_with_skip(
        self,
        *,
        pool_region: PoolRegion,
        locale: str,
        transport: CallLioTransportMode,
        ttl_seconds: int,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]],
        now_utc: datetime,
    ) -> tuple[KeyLease, MintedDirectMediaTicket, dict[str, object]] | None:
        if pool_region == 'cn_mainland':
            return None
        pool = self._track2_gemini
        if pool is None or not self.budget.is_track2_budget_available():
            return None
        if pool.provider != PROVIDER_GEMINI_LIVE or pool.pool_region != 'overseas':
            raise CrossRegionFallbackError('track2_gemini_pool_must_be_overseas')

        create_payload = Track2GeminiPolicy.build_live_interactions_create_payload(
            locale=locale,
            system_instruction=system_instruction,
            tools=tools,
            thinking_level='low',
            voice=GEMINI_LIVE_DEFAULT_VOICE,
        )
        auth_req = Track2GeminiPolicy.build_auth_token_request_payload(ttl_seconds=ttl_seconds, now=now_utc)
        excluded: set[str] = set()
        while True:
            t0 = time.perf_counter()
            try:
                lease = pool.acquire(exclude_aliases=frozenset(excluded))
            except KeyPoolExhaustedError:
                return None
            try:
                ticket = self._gemini_minter(
                    lease=lease,
                    create_payload=create_payload,
                    auth_token_request=auth_req,
                    transport=transport,
                    now=now_utc,
                )
                self._assert_minted_ticket_safe(ticket, lease)
                pool.report_success(lease.alias)
                return lease, ticket, create_payload
            except EphemeralTokenMintError as exc:
                pool.report_failure(
                    lease.alias,
                    http_status=exc.http_status,
                    error_code=exc.error_code,
                    error_message=exc.error_message,
                )
                pool.release(lease.alias)
                excluded.add(lease.alias)
                self.latency.record('key_skip_ms', (time.perf_counter() - t0) * 1000.0)
            except Exception:
                pool.release(lease.alias)
                raise

    def start_session(
        self,
        *,
        account_id: str,
        locale: str = 'en',
        tier: UserTier = 'free',
        pool_region: PoolRegion = 'overseas',
        transport_mode: CallLioTransportMode = 'webrtc',
        vad_mode: CallLioVadMode = 'semantic_vad',
        client_track_hint: str = 'auto',
        tour_id: str | None = None,
        waypoint_id: str | None = None,
        place_id: str | None = None,
        env_override: Mapping[str, str] | None = None,
    ) -> dict[str, object]:
        """Validate gate -> persistence -> RPM & budget -> PG17 single-active wallet lease BEFORE minting."""
        env_src = env_override if env_override is not None else self._env
        require_call_lio_enabled(env_src)
        self._require_persistent_if_multi_worker(env_src)

        if type(account_id) is not str or not account_id.strip():
            raise ValueError('account_id required')
        clean_account = account_id.strip()
        if pool_region not in ('overseas', 'cn_mainland'):
            raise CrossRegionFallbackError('unsupported_pool_region')
        if transport_mode not in SUPPORTED_CALL_LIO_TRANSPORTS:
            raise ValueError('unsupported transport_mode')
        if vad_mode not in SUPPORTED_CALL_LIO_VAD_MODES:
            raise ValueError('unsupported vad_mode')

        loc = normalize_voice_lens_locale(locale)
        now_utc = self._utc()
        now_mono = float(self._mono())
        pricing_region = resolve_voice_pricing_region(env_src, pool_region=pool_region)

        audio_ctx: CallLioAudioGuideContext | None = None
        if any(x is not None and str(x).strip() != '' for x in (tour_id, waypoint_id, place_id)):
            audio_ctx = build_audio_guide_session_context(
                tour_id=tour_id,
                waypoint_id=waypoint_id,
                place_id=place_id,
                locale=loc,
                corpus_root=self._audio_corpus_root,
            )

        with self._lock:
            self._reap_zombies_locked(now_mono)

        # Gate 1: RPM + Micro-USD budget circuit breaker MUST pass BEFORE any paid upstream minting!
        session_cap = (
            self._explicit_session_cap
            if self._explicit_session_cap is not None
            else resolve_call_lio_session_cap_micro_usd(env_src)
        )
        scope_hash = self.budget.scope_hash(clean_account)
        budget_gate = self.budget.check_voice_ticket_allowed(
            scope=scope_hash,
            tier=tier,
            scope_is_hashed=True,
            account_id=clean_account,
        )
        if not budget_gate.allowed or session_cap <= 0:
            code = budget_gate.code if not budget_gate.allowed else 'budget_breaker_fallback'
            return self._build_track3_fallback_response(
                locale=loc,
                code=code if code == 'voice_ticket_rpm_exceeded' else 'budget_breaker_fallback',
                status_code=budget_gate.status_code if not budget_gate.allowed else 503,
                retry_after_seconds=budget_gate.retry_after_seconds,
            )

        # Gate 2: Local in-flight guard + PG17/VoiceWalletPort authoritative single-active session lease (RT-08 & RT-33)!
        in_flight_token = f'inflight_{secrets.token_hex(8)}'
        with self._lock:
            self._reap_zombies_locked(now_mono, account_id=clean_account)
            if clean_account in self._in_flight_starts:
                raise CallLioConcurrencyError('call_lio_start_in_flight')
            existing_id = self._active_by_account.get(clean_account)
            if existing_id is not None:
                existing = self._sessions.get(existing_id)
                if existing is not None and existing.state != 'ENDED':
                    # RT-33 multi-worker sync: another worker may have already settled/ended this session in PG17!
                    remote_rec = self.wallet.get_session(clean_account, existing_id)
                    if remote_rec is not None and remote_rec.status != 'active':
                        existing.state = 'ENDED'
                        existing.end_reason = remote_rec.end_reason
                        stale_lease = existing.key_lease
                        existing.key_lease = None
                        self._release_lease(stale_lease)
                        self._active_by_account.pop(clean_account, None)
                    else:
                        raise CallLioConcurrencyError('active_call_lio_session_exists')
                else:
                    self._active_by_account.pop(clean_account, None)
            self._in_flight_starts[clean_account] = (in_flight_token, now_mono)

        auth_session_id: str | None = None
        lease: KeyLease | None = None
        ticket: MintedDirectMediaTicket | None = None
        track: CallLioTrack = 'track3_offline_ios26'
        model = 'apple-speech-analyzer-ios26'
        gemini_create_payload: dict[str, object] | None = None
        committed = False

        try:
            initial_wallet_track = (
                'track2_gemini'
                if (client_track_hint == 'track2_gemini_live_1' and pool_region == 'overseas' and budget_gate.track2_allowed)
                else 'track1_qwen'
            )
            auth = self.wallet.authorize_call_session(
                clean_account,
                track=initial_wallet_track,
                auto_grant_free_trial=self._auto_grant_free_trial,
                session_cap_micro_usd=session_cap,
                pricing_region=pricing_region,
                max_session_seconds_override=min(budget_gate.remaining_daily_seconds, CALL_LIO_DEFAULT_MAX_SESSION_SECONDS),
                now=now_utc,
            )
            if not auth.allowed and auth.reason in ('concurrent_session_active', 'trial_concurrent_session_active'):
                # P1-3: Under PG17 FORCE RLS (`connect_scoped`), run an explicit scoped per-account zombie
                # sweep ONCE before rejecting 409 so a crashed worker's orphaned session never permanently
                # locks out the traveler!
                with self._lock:
                    reaped_for_acct = self._reap_zombies_locked(float(self._mono()), account_id=clean_account)
                if reaped_for_acct:
                    auth = self.wallet.authorize_call_session(
                        clean_account,
                        track=initial_wallet_track,
                        auto_grant_free_trial=self._auto_grant_free_trial,
                        session_cap_micro_usd=session_cap,
                        pricing_region=pricing_region,
                        max_session_seconds_override=min(
                            budget_gate.remaining_daily_seconds,
                            CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
                        ),
                        now=self._utc(),
                    )
            if not auth.allowed:
                if auth.reason in ('concurrent_session_active', 'trial_concurrent_session_active'):
                    raise CallLioConcurrencyError('active_call_lio_session_exists')
                return self._build_track3_fallback_response(
                    locale=loc,
                    code='wallet_insufficient_balance',
                    status_code=402,
                    remaining_wallet_seconds=auth.wallet.total_seconds_remaining,
                )

            assert auth.session_id is not None
            auth_session_id = auth.session_id
            remaining_wallet_sec = auth.wallet.total_seconds_remaining
            max_session_seconds = min(
                auth.max_session_seconds,
                budget_gate.remaining_daily_seconds,
                CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
            )
            if max_session_seconds <= 0:
                return self._build_track3_fallback_response(
                    locale=loc,
                    code='budget_breaker_fallback',
                    status_code=429,
                    remaining_wallet_seconds=remaining_wallet_sec,
                )

            configured_ttl = resolve_call_lio_token_ttl_seconds(env_src)
            effective_ttl_seconds = max(1, min(configured_ttl, max_session_seconds))
            system_instruction = build_call_lio_system_instruction(locale=loc, audio_guide_context=audio_ctx)
            tool_decls = get_call_lio_tool_declarations()

            prefer_track2 = (
                client_track_hint == 'track2_gemini_live_1'
                and pool_region == 'overseas'
                and budget_gate.track2_allowed
            )

            if prefer_track2:
                minted2 = self._mint_track2_gemini_with_skip(
                    pool_region=pool_region,
                    locale=loc,
                    transport=transport_mode,
                    ttl_seconds=effective_ttl_seconds,
                    system_instruction=system_instruction,
                    tools=tool_decls,
                    now_utc=now_utc,
                )
                if minted2 is not None:
                    lease, ticket, gemini_create_payload = minted2
                    track = 'track2_gemini_live_1'
                    model = GEMINI_LIVE_BIDI_MODEL

            if ticket is None:
                minted1 = self._mint_track1_with_skip(
                    pool_region=pool_region,
                    transport=transport_mode,
                    ttl_seconds=effective_ttl_seconds,
                    system_instruction=system_instruction,
                    tools=tool_decls,
                    now_utc=now_utc,
                )
                if minted1 is not None:
                    lease, ticket = minted1
                    track = 'track1_qwen_audio_4_live'
                    model = QWEN_AUDIO_4_LIVE_MODEL

            if ticket is None and pool_region == 'overseas' and budget_gate.track2_allowed and not prefer_track2:
                minted2 = self._mint_track2_gemini_with_skip(
                    pool_region=pool_region,
                    locale=loc,
                    transport=transport_mode,
                    ttl_seconds=effective_ttl_seconds,
                    system_instruction=system_instruction,
                    tools=tool_decls,
                    now_utc=now_utc,
                )
                if minted2 is not None:
                    lease, ticket, gemini_create_payload = minted2
                    track = 'track2_gemini_live_1'
                    model = GEMINI_LIVE_BIDI_MODEL

            if ticket is None or lease is None:
                return self._build_track3_fallback_response(
                    locale=loc,
                    code='cloud_unavailable_fallback',
                    status_code=503,
                    remaining_wallet_seconds=remaining_wallet_sec,
                )

            max_wall_clock = max_session_seconds + int(CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS) + int(
                CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS
            )
            session = CallLioSession(
                session_id=auth_session_id,
                account_id=clean_account,
                scope_hash=scope_hash,
                tier=tier,
                locale=loc,
                pool_region=pool_region,
                pricing_region=pricing_region,
                transport=transport_mode,
                vad_mode=vad_mode,
                track=track,
                model=model,
                key_lease=lease,
                session_cap_micro_usd=session_cap,
                max_session_seconds=max_session_seconds,
                max_wall_clock_seconds=max_wall_clock,
                started_at_mono=now_mono,
                last_tick_mono=now_mono,
                started_at_utc=now_utc,
                last_heartbeat_utc=now_utc,
                state='AWAITING_MEDIA',
                media_ready_at_mono=None,
                media_ready_at_utc=None,
                upstream_paused_acked=False,
                lease_epoch=1,
                audio_guide_context=audio_ctx,
                wallet_initial_remaining_seconds=remaining_wallet_sec,
            )
            with self._lock:
                self._persist_session_state_locked(session, now_utc=now_utc)
                self._sessions[session.session_id] = session
                self._active_by_account[clean_account] = session.session_id
                in_flight = self._in_flight_starts.get(clean_account)
                if in_flight is not None and in_flight[0] == in_flight_token:
                    self._in_flight_starts.pop(clean_account, None)
                committed = True
        finally:
            if not committed:
                with self._lock:
                    in_flight = self._in_flight_starts.get(clean_account)
                    if in_flight is not None and in_flight[0] == in_flight_token:
                        self._in_flight_starts.pop(clean_account, None)
                self._release_lease(lease)
                if auth_session_id is not None:
                    # Release PG17/wallet active session lease cleanly on failed mint (0s debited!)
                    try:
                        self.wallet.debit_call_usage(
                            account_id=clean_account,
                            session_id=auth_session_id,
                            idempotency_key=f'call_abort:{auth_session_id}',
                            active_seconds=0,
                            standby_seconds=0,
                            micro_usd_cost=0,
                            end_reason='upstream_error',
                            finalize_session=True,
                            allow_partial_floor=True,
                            now=now_utc,
                        )
                    except Exception:
                        _AUDIT.warning('CALL_LIO_ABORT_LEASE_CLEANUP_FAILED session_id=%s', auth_session_id)

        _AUDIT.info(
            'CALL_LIO_SESSION_STARTED session_id=%s track=%s region=%s pricing_region=%s transport=%s locale=%s '
            'key_alias=%s key_fp=%s ttl_s=%d',
            session.session_id,
            track,
            pool_region,
            pricing_region,
            transport_mode,
            loc,
            lease.alias,
            lease.fingerprint,
            effective_ttl_seconds,
        )

        rate_card = get_realtime_voice_rate_card(region=pricing_region)
        data: dict[str, object] = {
            'session_id': session.session_id,
            'state': session.state,
            'media_ready': False,
            'track': track,
            'wallet_track': map_call_lio_track_to_wallet(track),
            'track_label': CALL_LIO_TRACK_LABELS_I18N[track][loc],
            'pool_region': pool_region,
            'pricing_region': pricing_region,
            'rate_card': {
                'region': rate_card.region,
                'active_micro_usd_per_second': rate_card.active_micro_usd_per_second,
                'standby_micro_usd_per_second': rate_card.standby_micro_usd_per_second,
                'active_micro_cny_per_second': rate_card.active_micro_cny_per_second,
                'standby_micro_cny_per_second': rate_card.standby_micro_cny_per_second,
                'half_rate_requires_upstream_paused_ack': True,
            },
            'model': model,
            'key_alias': lease.alias,
            'key_fingerprint': lease.fingerprint,
            'media_plane': 'client_direct',
            'audio_media_proxied': False,
            'direct_media_ticket': ticket.to_public_dict(),
            'guardrails': {
                'standby_after_seconds': int(CALL_LIO_STANDBY_SILENCE_SECONDS),
                'standby_rate_multiplier': 0.5,
                'half_rate_requires_upstream_paused_ack': True,
                'billing_starts_on_media_ready_ack': True,
                'server_auto_hangup_seconds': int(CALL_LIO_AUTO_HANGUP_SECONDS),
                'client_auto_hangup_seconds': int(CALL_LIO_AUTO_HANGUP_SECONDS),
                'zombie_heartbeat_timeout_seconds': int(self._zombie_timeout_seconds),
                'pause_billing_on_tool_wait': True,
                'pause_billing_on_reconnect': True,
                'max_single_reconnect_pause_seconds': int(CALL_LIO_MAX_SINGLE_RECONNECT_PAUSE_SECONDS),
                'max_total_reconnect_pause_seconds': int(CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS),
                'max_wall_clock_seconds': max_wall_clock,
                'noise_ptt_hint_db_threshold': CALL_LIO_NOISE_HINT_DB_THRESHOLD,
                'noise_ptt_hint_duration_seconds': CALL_LIO_NOISE_HINT_DURATION_SECONDS,
                'session_cap_micro_usd': session_cap,
                'max_session_seconds': max_session_seconds,
                'remaining_wallet_seconds': remaining_wallet_sec,
            },
            'vad_mode': vad_mode,
            'tool_declarations': tool_decls,
            'client_tool_callback_mode': True,
            'audio_guide_context': audio_ctx.to_public_dict() if audio_ctx is not None else None,
            'system_instruction': system_instruction,
            'raw_audio_stored': False,
            'aigc_provenance': build_voice_lens_aigc_provenance(
                content_id=session.session_id,
                model=model,
            ),
            'sos_card': build_static_sos_card(loc),
        }
        if gemini_create_payload is not None:
            data['gemini_live_interactions_config'] = gemini_create_payload
        return {'ok': True, 'status_code': 200, 'data': data}

    def confirm_media_ready(
        self,
        *,
        session_id: str,
        account_id: str,
    ) -> dict[str, object]:
        """RT-09: Start the billing clock strictly upon the first trusted media-ready ACK."""
        return self.process_heartbeat(
            session_id=session_id,
            account_id=account_id,
            event='media_ready',
        )

    def _charge_incremental_budget_locked(self, session: CallLioSession) -> Mapping[str, object]:
        new_total = min(self._compute_session_micro_usd(session), session.session_cap_micro_usd)
        delta_micro = max(0, new_total - session.micro_usd_cost)
        new_wallet_sec = session.billable_wallet_seconds
        delta_wallet_sec = max(0, new_wallet_sec - session.wallet_seconds_charged_to_budget)
        if delta_micro == 0 and delta_wallet_sec == 0:
            return {'tripped': False, 'warn_active': False}
        session.micro_usd_cost = new_total
        session.wallet_seconds_charged_to_budget = new_wallet_sec
        budget_track: Literal['track1_qwen', 'track2_gemini'] = (
            'track2_gemini' if session.track == 'track2_gemini_live_1' else 'track1_qwen'
        )
        return self.budget.charge_voice_micro_usd(
            scope=session.scope_hash,
            track=budget_track,
            delta_micro_usd=delta_micro,
            billed_seconds=delta_wallet_sec,
            scope_is_hashed=True,
            account_id=session.account_id,
        )

    def _finalize_session_locked(
        self,
        session: CallLioSession,
        *,
        end_reason: str,
        confirmed_changes: Sequence[Mapping[str, Any]] = (),
        extra_transcript_turns: Sequence[str] = (),
        now_mono: float | None = None,
        catch_up_clock: bool = True,
    ) -> tuple[VoiceDebitResult, dict[str, object]]:
        """Catch up capped elapsed time, settle PG17 wallet, release lease/slot via ironclad try/finally."""
        if session.state == 'ENDED' and session.settlement_result is not None and session.summary_card is not None:
            replay = VoiceDebitResult(
                wallet=session.settlement_result.wallet,
                ledger_entry=session.settlement_result.ledger_entry,
                created=False,
                debited_seconds=session.settlement_result.debited_seconds,
                free_debited=session.settlement_result.free_debited,
                pass_debited=session.settlement_result.pass_debited,
                topup_debited=session.settlement_result.topup_debited,
                wallet_exhausted=session.settlement_result.wallet_exhausted,
                session=session.settlement_result.session,
            )
            return replay, dict(session.summary_card)

        effective_now = float(self._mono()) if now_mono is None else now_mono
        effective_reason = end_reason
        if catch_up_clock:
            inferred_reason, _, _, _ = self._settle_elapsed_until_locked(
                session,
                effective_now,
                enforce_heartbeat_timeout=True,
            )
            if inferred_reason is not None and effective_reason == 'user_hangup':
                effective_reason = inferred_reason

        for item in list(confirmed_changes)[:_MAX_CONFIRMED_PER_SESSION]:
            if isinstance(item, Mapping) and len(session.confirmed_changes) < _MAX_CONFIRMED_PER_SESSION:
                session.confirmed_changes.append(dict(item))
        for turn in list(extra_transcript_turns)[:_MAX_TRANSCRIPT_TURNS_PER_SESSION]:
            if isinstance(turn, str):
                cleaned_turn = sanitize_untrusted_transcript_text(turn)
                if cleaned_turn:
                    session.transcript_turns.append(cleaned_turn)

        lease = session.key_lease
        debit_res: VoiceDebitResult | None = None
        summary: dict[str, object] | None = None

        try:
            self._charge_incremental_budget_locked(session)
            session.state = 'ENDED'
            session.end_reason = effective_reason

            wallet_track = map_call_lio_track_to_wallet(session.track)
            wallet_end_reason = map_call_lio_end_reason_to_wallet(effective_reason)
            debit_res = self.wallet.debit_call_usage(
                account_id=session.account_id,
                session_id=session.session_id,
                idempotency_key=f'call_end:{session.session_id}',
                active_seconds=session.active_seconds_int,
                standby_seconds=session.standby_seconds_int,
                micro_usd_cost=session.micro_usd_cost,
                track=wallet_track,
                end_reason=wallet_end_reason,
                finalize_session=True,
                allow_partial_floor=True,
                now=self._utc(),
            )
            session.settlement_result = debit_res

            try:
                summary = build_call_summary_card(
                    session_id=session.session_id,
                    locale=session.locale,
                    duration_seconds=session.total_duration_seconds,
                    active_seconds=session.active_seconds_int,
                    standby_seconds=session.standby_seconds_int,
                    paused_seconds=session.paused_seconds_int,
                    track_used=session.track,
                    end_reason=effective_reason,
                    model=session.model,
                    confirmed_changes=session.confirmed_changes,
                    pending_trip_drafts=session.pending_trip_drafts,
                    linked_official_cards=session.linked_official_cards,
                    transcript_turns=tuple(session.transcript_turns),
                    audio_guide_context=session.audio_guide_context,
                )
            except Exception:
                _AUDIT.warning('CALL_LIO_SUMMARY_FALLBACK session_id=%s', session.session_id)
                summary = build_call_summary_card(
                    session_id=session.session_id,
                    locale=session.locale,
                    duration_seconds=session.total_duration_seconds,
                    active_seconds=session.active_seconds_int,
                    standby_seconds=session.standby_seconds_int,
                    paused_seconds=session.paused_seconds_int,
                    track_used=session.track,
                    end_reason=effective_reason,
                    model=session.model,
                    audio_guide_context=session.audio_guide_context,
                )
            session.summary_card = summary
        finally:
            session.state = 'ENDED'
            session.key_lease = None
            if self._active_by_account.get(session.account_id) == session.session_id:
                self._active_by_account.pop(session.account_id, None)
            self._release_lease(lease)
            self._prune_ended_sessions_locked()

        assert debit_res is not None and summary is not None
        _AUDIT.info(
            'CALL_LIO_SESSION_ENDED session_id=%s track=%s pricing_region=%s active_s=%d standby_s=%d '
            'paused_s=%d wallet_s=%d micro_usd=%d unbilled_overrun_s=%d end_reason=%s',
            session.session_id,
            session.track,
            session.pricing_region,
            session.active_seconds_int,
            session.standby_seconds_int,
            session.paused_seconds_int,
            session.billable_wallet_seconds,
            session.micro_usd_cost,
            session.unbilled_overrun_seconds,
            effective_reason,
        )
        return debit_res, dict(summary)

    def process_heartbeat(
        self,
        *,
        session_id: str,
        account_id: str,
        event: CallLioHeartbeatEvent,
        noise_db: float | int | None = None,
        transcript_snippet: str | None = None,
        upstream_paused_ack: bool | None = None,
    ) -> dict[str, object]:
        """Advance server-clock billing & silence state machine (ZERO client delta_seconds trust)."""
        if event in ('tool_wait_start', 'tool_wait_end'):
            raise CallLioStateError('tool_wait_managed_server_side_only')
        if event not in SUPPORTED_HEARTBEAT_EVENTS:
            raise CallLioStateError(f'unsupported_heartbeat_event:{event!r}')
        if noise_db is not None:
            if type(noise_db) is bool or not isinstance(noise_db, (int, float)) or not math.isfinite(float(noise_db)):
                raise CallLioStateError('invalid_noise_db')

        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            if session.state == 'ENDED':
                return {
                    'ok': True,
                    'session_id': session.session_id,
                    'state': 'ENDED',
                    'media_ready': session.media_ready_at_mono is not None,
                    'upstream_paused_acked': session.upstream_paused_acked,
                    'auto_hangup': True,
                    'end_reason': session.end_reason,
                    'active_seconds': session.active_seconds_int,
                    'standby_seconds': session.standby_seconds_int,
                    'paused_seconds': session.paused_seconds_int,
                    'billable_wallet_seconds': session.billable_wallet_seconds,
                    'micro_usd_cost': session.micro_usd_cost,
                    'unbilled_overrun_seconds': session.unbilled_overrun_seconds,
                    'summary_card': dict(session.summary_card) if session.summary_card else None,
                }

            now_mono = float(self._mono())
            now_utc = self._utc()

            # RT-09: Handle trusted media_ready ACK first to start the billing clock!
            if event == 'media_ready':
                if session.media_ready_at_mono is None:
                    session.media_ready_at_mono = now_mono
                    session.media_ready_at_utc = now_utc
                    session.last_tick_mono = now_mono
                    session.last_heartbeat_utc = now_utc
                    if session.state == 'AWAITING_MEDIA':
                        session.state = 'ACTIVE'
                    self._persist_session_state_locked(session, now_utc=now_utc)
                return {
                    'ok': True,
                    'session_id': session.session_id,
                    'state': session.state,
                    'media_ready': True,
                    'upstream_paused_acked': session.upstream_paused_acked,
                    'billing_paused': False,
                    'billing_rate_multiplier': 1.0,
                    'standby_entered': False,
                    'auto_hangup': False,
                    'client_auto_hangup_directive': False,
                    'end_reason': None,
                    'active_seconds': session.active_seconds_int,
                    'standby_seconds': session.standby_seconds_int,
                    'paused_seconds': session.paused_seconds_int,
                    'continuous_silence_seconds': float(session.continuous_silence_dec),
                    'billable_wallet_seconds': session.billable_wallet_seconds,
                    'remaining_session_seconds': max(0, session.max_session_seconds - session.billable_wallet_seconds),
                    'wallet_total_remaining_seconds': max(
                        0,
                        (
                            session.wallet_initial_remaining_seconds
                            if session.wallet_initial_remaining_seconds is not None
                            else session.max_session_seconds
                        )
                        - session.billable_wallet_seconds,
                    ),
                    'micro_usd_cost': session.micro_usd_cost,
                    'session_cap_micro_usd': session.session_cap_micro_usd,
                    'unbilled_overrun_seconds': session.unbilled_overrun_seconds,
                    'notices': [],
                    'wallet_settlement': None,
                    'summary_card': None,
                }

            # Validate illegal state transitions BEFORE mutating last_tick_mono or silence!
            if session.state == 'AWAITING_MEDIA' or session.media_ready_at_mono is None:
                raise CallLioStateError('media_not_ready')
            if session.state == 'PAUSED_TOOL_WAIT' and event in ('reconnect_start', 'reconnect_end'):
                raise CallLioStateError('tool_call_in_progress')
            if event == 'reconnect_end' and session.state != 'PAUSED_RECONNECTING':
                raise CallLioStateError('invalid_state_transition_not_reconnecting')
            if event == 'reconnect_start':
                if session.state == 'PAUSED_RECONNECTING':
                    raise CallLioStateError('already_reconnecting')
                if session.total_reconnect_paused_dec >= _MAX_TOTAL_RECONNECT_DEC:
                    raise CallLioStateError('reconnect_pause_quota_exhausted')

            if isinstance(transcript_snippet, str):
                cleaned_snip = sanitize_untrusted_transcript_text(transcript_snippet)
                if cleaned_snip:
                    session.transcript_turns.append(cleaned_snip)

            notices: list[dict[str, object]] = []
            loc = session.locale
            old_state = session.state

            # RT-34 + RT-09: Settle elapsed interval strictly under OLD state BEFORE mutating state!
            forced_end_reason, standby_entered, elapsed, reconnect_overflow = self._settle_elapsed_until_locked(
                session,
                now_mono,
                treat_active_as_silence=(event == 'silence'),
                enforce_heartbeat_timeout=True,
            )
            session.last_heartbeat_utc = now_utc

            if forced_end_reason is None:
                if old_state == 'PAUSED_RECONNECTING':
                    if event in ('reconnect_end', 'speech_active'):
                        session.state = 'ACTIVE'
                        session.current_reconnect_paused_dec = Decimal('0')
                        session.continuous_silence_dec = Decimal('0')
                        session.upstream_paused_acked = False
                    elif reconnect_overflow > 0:
                        notices.append({
                            'code': 'reconnect_pause_cap_resumed_billing',
                            'overflow_seconds': float(reconnect_overflow),
                        })
                elif old_state == 'PAUSED_TOOL_WAIT':
                    # Tool wait is strictly owned by execute_tool_call; heartbeat settled [last_tick, now] cleanly!
                    pass
                else:
                    if event == 'upstream_session_paused':
                        # P1-1 / RT-29: Upstream `session.paused` ACK immediately enters half-rate standby!
                        session.upstream_paused_acked = True
                        session.state = 'STANDBY_HALF_PRICE'
                    elif event == 'upstream_session_resumed':
                        session.upstream_paused_acked = False
                        if session.state == 'STANDBY_HALF_PRICE':
                            session.state = 'ACTIVE'
                    elif event == 'standby_tick':
                        # P1-1: Watchdog tick while paused — strictly preserves STANDBY_HALF_PRICE & upstream_paused_acked!
                        pass
                    elif event == 'reconnect_start':
                        session.state = 'PAUSED_RECONNECTING'
                        session.current_reconnect_paused_dec = Decimal('0')
                    elif event == 'speech_active':
                        session.state = 'ACTIVE'
                        session.continuous_silence_dec = Decimal('0')
                        session.upstream_paused_acked = False
                        if noise_db is not None and float(noise_db) > CALL_LIO_NOISE_HINT_DB_THRESHOLD:
                            session.high_noise_dec += elapsed
                            if not session.push_to_talk_hint_emitted and session.high_noise_dec >= _NOISE_DUR_DEC:
                                session.push_to_talk_hint_emitted = True
                                notices.append({
                                    'code': 'noise_suggest_push_to_talk',
                                    'noise_db': float(noise_db),
                                    'message': CALL_LIO_NOTICES_I18N['noise_suggest_push_to_talk'][loc],
                                })
                        else:
                            session.high_noise_dec = Decimal('0')
                    elif event == 'silence':
                        if upstream_paused_ack is not None:
                            session.upstream_paused_acked = bool(upstream_paused_ack)
                        if standby_entered:
                            notices.append({
                                'code': 'standby_30s_half_price',
                                'billing_rate_multiplier': 0.5 if session.upstream_paused_acked else 1.0,
                                'upstream_paused_acked': session.upstream_paused_acked,
                                'message': CALL_LIO_NOTICES_I18N['standby_30s_half_price'][loc],
                            })

            # Sync integer micro-USD budget & enforce hard caps + wall-clock cap
            charge_state = self._charge_incremental_budget_locked(session)
            wall_elapsed = max(0.0, now_mono - session.started_at_mono)
            auto_hangup_reason = forced_end_reason
            if auto_hangup_reason == 'inactivity_60s_auto_hangup':
                notices.append({
                    'code': 'auto_hangup_60s',
                    'message': CALL_LIO_NOTICES_I18N['auto_hangup_60s'][loc],
                })
            elif auto_hangup_reason == 'session_micro_usd_cap':
                notices.append({
                    'code': 'session_cap_reached',
                    'message': CALL_LIO_NOTICES_I18N['session_cap_reached'][loc],
                })
            elif auto_hangup_reason == 'wallet_or_call_limit_reached':
                notices.append({
                    'code': 'wallet_insufficient_balance',
                    'message': CALL_LIO_NOTICES_I18N['wallet_insufficient_balance'][loc],
                })
            elif auto_hangup_reason in ('wall_clock_limit_reached', 'zombie_heartbeat_timeout'):
                notices.append({
                    'code': 'session_cap_reached',
                    'message': CALL_LIO_NOTICES_I18N['session_cap_reached'][loc],
                })

            if auto_hangup_reason is None:
                if bool(charge_state.get('tripped')):
                    auto_hangup_reason = 'global_budget_tripped'
                    notices.append({
                        'code': 'budget_breaker_fallback',
                        'message': CALL_LIO_NOTICES_I18N['budget_breaker_fallback'][loc],
                    })
                elif session.micro_usd_cost >= session.session_cap_micro_usd:
                    auto_hangup_reason = 'session_micro_usd_cap'
                    notices.append({
                        'code': 'session_cap_reached',
                        'message': CALL_LIO_NOTICES_I18N['session_cap_reached'][loc],
                    })
                elif session.raw_billable_wallet_seconds >= session.max_session_seconds:
                    auto_hangup_reason = 'wallet_or_call_limit_reached'
                    notices.append({
                        'code': 'wallet_insufficient_balance',
                        'message': CALL_LIO_NOTICES_I18N['wallet_insufficient_balance'][loc],
                    })
                elif wall_elapsed >= session.max_wall_clock_seconds:
                    auto_hangup_reason = 'wall_clock_limit_reached'
                    notices.append({
                        'code': 'session_cap_reached',
                        'message': CALL_LIO_NOTICES_I18N['session_cap_reached'][loc],
                    })

            summary_card: dict[str, object] | None = None
            debit_res: VoiceDebitResult | None = None
            if auto_hangup_reason is not None:
                self._notify_upstream_disconnect(session.session_id, auto_hangup_reason)
                debit_res, summary_card = self._finalize_session_locked(
                    session,
                    end_reason=auto_hangup_reason,
                    now_mono=now_mono,
                    catch_up_clock=False,
                )
            else:
                self._persist_session_state_locked(session, now_utc=now_utc)

            # RT-29: billing_rate_multiplier is 0.5 ONLY when upstream_paused_acked is True!
            effective_multiplier = (
                0.0
                if session.state in ('AWAITING_MEDIA', 'PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING', 'ENDED')
                else (0.5 if (session.state == 'STANDBY_HALF_PRICE' and session.upstream_paused_acked) else 1.0)
            )

            return {
                'ok': True,
                'session_id': session.session_id,
                'state': session.state,
                'media_ready': session.media_ready_at_mono is not None,
                'upstream_paused_acked': session.upstream_paused_acked,
                'billing_paused': session.state in ('AWAITING_MEDIA', 'PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING'),
                'billing_rate_multiplier': effective_multiplier,
                'standby_entered': standby_entered,
                'auto_hangup': auto_hangup_reason is not None,
                'client_auto_hangup_directive': auto_hangup_reason is not None,
                'end_reason': session.end_reason,
                'active_seconds': session.active_seconds_int,
                'standby_seconds': session.standby_seconds_int,
                'paused_seconds': session.paused_seconds_int,
                'continuous_silence_seconds': float(session.continuous_silence_dec),
                'billable_wallet_seconds': session.billable_wallet_seconds,
                'remaining_session_seconds': max(0, session.max_session_seconds - session.billable_wallet_seconds),
                'wallet_total_remaining_seconds': max(
                    0,
                    (
                        session.wallet_initial_remaining_seconds
                        if session.wallet_initial_remaining_seconds is not None
                        else session.max_session_seconds
                    )
                    - session.billable_wallet_seconds,
                ),
                'micro_usd_cost': session.micro_usd_cost,
                'session_cap_micro_usd': session.session_cap_micro_usd,
                'unbilled_overrun_seconds': session.unbilled_overrun_seconds,
                'notices': notices,
                'wallet_settlement': _format_wallet_settlement_dict(debit_res),
                'summary_card': summary_card,
            }

    def execute_tool_call(
        self,
        *,
        session_id: str,
        account_id: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        call_id: str | None = None,
    ) -> dict[str, object]:
        """Execute an allowlisted Harness v4 tool while settling prior state & pausing cleanly (RT-34)."""
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            now_mono = float(self._mono())
            now_utc = self._utc()
            if session.state == 'ENDED':
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')
            if (now_mono - session.started_at_mono) >= session.max_wall_clock_seconds:
                self._finalize_session_locked(session, end_reason='wall_clock_limit_reached', now_mono=now_mono)
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')

            # RT-34 + P2-4: Settle OLD state up to tool_start BEFORE entering PAUSED_TOOL_WAIT,
            # and track concurrent tool-call refcount so overlapping tools never exit pause prematurely!
            forced_reason, _, _, _ = self._settle_elapsed_until_locked(
                session,
                now_mono,
                enforce_heartbeat_timeout=True,
            )
            session.last_heartbeat_utc = now_utc
            if forced_reason is not None:
                self._notify_upstream_disconnect(session.session_id, forced_reason)
                self._finalize_session_locked(
                    session,
                    end_reason=forced_reason,
                    now_mono=now_mono,
                    catch_up_clock=False,
                )
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')

            if session.active_tool_calls == 0:
                session.pre_tool_state = session.state
                session.current_tool_paused_dec = Decimal('0')
                session.state = 'PAUSED_TOOL_WAIT'
            session.active_tool_calls += 1
            self._persist_session_state_locked(session, now_utc=now_utc)
            loc = session.locale

        try:
            result: CallLioToolResult = self.tools.dispatch(
                tool_name=tool_name,
                arguments=arguments,
                locale=loc,
                call_id=call_id,
            )
        finally:
            with self._lock:
                session = self._sessions.get(session_id)
                if session is not None:
                    session.active_tool_calls = max(0, session.active_tool_calls - 1)
                    if session.state == 'PAUSED_TOOL_WAIT' and session.active_tool_calls == 0:
                        tool_end_mono = float(self._mono())
                        tool_end_utc = self._utc()
                        # RT-34: Settle ONLY the unsettled remainder [last_tick_mono, tool_end_mono]
                        # under PAUSED_TOOL_WAIT — NEVER shift last_tick_mono into the future!
                        self._settle_elapsed_until_locked(
                            session,
                            tool_end_mono,
                            enforce_heartbeat_timeout=False,
                        )
                        session.last_heartbeat_utc = tool_end_utc
                        session.current_tool_paused_dec = Decimal('0')
                        prior_state = session.pre_tool_state
                        session.pre_tool_state = None
                        if prior_state == 'AWAITING_MEDIA' or session.media_ready_at_mono is None:
                            session.state = 'AWAITING_MEDIA'
                        else:
                            session.state = 'ACTIVE'
                        # P2-4: Reset upstream_paused_acked when returning to ACTIVE!
                        session.upstream_paused_acked = False
                        session.continuous_silence_dec = Decimal('0')
                        self._persist_session_state_locked(session, now_utc=tool_end_utc)

        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            for block in result.visual_blocks:
                if len(session.linked_official_cards) < _MAX_CARDS_PER_SESSION:
                    session.linked_official_cards.append(dict(block))
                if session.context_compressor is not None:
                    bkind = str(block.get('block_kind') or block.get('kind') or '')
                    if bkind == 'place_info_card':
                        if block.get('city'):
                            session.context_compressor.pin_destination(str(block['city']))
                        if block.get('title'):
                            session.context_compressor.pin_itinerary_entity(str(block['title']))
                    elif bkind == 'booking_rule_card':
                        if block.get('city'):
                            session.context_compressor.pin_destination(str(block['city']))
                        if block.get('venue_name'):
                            session.context_compressor.pin_itinerary_entity(str(block['venue_name']))
                    elif bkind == 'showcard':
                        for ac in block.get('allergen_codes') or ():
                            session.context_compressor.pin_allergen(str(ac))
                    elif bkind == 'safety_notice':
                        emerg = block.get('emergency_number')
                        session.context_compressor.pin_medical_safety(
                            str(block.get('summary') or 'non_clinical_safety'),
                            emergency_number=emerg if emerg in ('120', '999') else None,
                        )
            if result.draft_record is not None and len(session.pending_trip_drafts) < _MAX_DRAFTS_PER_SESSION:
                session.pending_trip_drafts.append(dict(result.draft_record))
                if session.context_compressor is not None and result.draft_record.get('title'):
                    session.context_compressor.pin_itinerary_entity(str(result.draft_record['title']))
            if result.spoken_summary:
                cleaned = sanitize_untrusted_transcript_text(result.spoken_summary)
                if cleaned:
                    session.transcript_turns.append(cleaned)
                    if session.context_compressor is not None:
                        session.context_compressor.append_turn('tool', cleaned)

        payload = result.to_public_dict()
        payload['session_id'] = session_id
        payload['billing_paused_during_tool'] = True
        return payload

    def end_session(
        self,
        *,
        session_id: str,
        account_id: str,
        end_reason: str = 'user_hangup',
        confirmed_changes: Sequence[Mapping[str, Any]] = (),
        transcript_turns: Sequence[str] = (),
        allow_server_end_reason: bool = False,
    ) -> dict[str, object]:
        """Idempotently catch up hard-capped elapsed time, settle PG17 wallet, and return Summary Card."""
        raw_reason = end_reason.strip() if type(end_reason) is str else ''
        allowed_reasons = ALLOWED_SERVER_END_REASONS if allow_server_end_reason else ALLOWED_CLIENT_END_REASONS
        clean_reason = raw_reason if raw_reason in allowed_reasons else 'user_hangup'
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            debit_res, summary_card = self._finalize_session_locked(
                session,
                end_reason=clean_reason,
                confirmed_changes=confirmed_changes,
                extra_transcript_turns=transcript_turns,
            )
            return {
                'ok': True,
                'session_id': session.session_id,
                'state': 'ENDED',
                'end_reason': session.end_reason,
                'active_seconds': session.active_seconds_int,
                'standby_seconds': session.standby_seconds_int,
                'paused_seconds': session.paused_seconds_int,
                'billable_wallet_seconds': session.billable_wallet_seconds,
                'micro_usd_cost': session.micro_usd_cost,
                'unbilled_overrun_seconds': session.unbilled_overrun_seconds,
                'wallet_settlement': _format_wallet_settlement_dict(debit_res),
                'summary_card': summary_card,
                'raw_audio_stored': False,
            }

    # -----------------------------------------------------------------------
    # WP-12a Single-Contract Live WS Ticket, Pluggable Realtime & Compression
    # -----------------------------------------------------------------------

    def resolve_dashscope_api_key(
        self,
        *,
        region: CallLioDashScopeRegion,
        env_override: Mapping[str, str] | None = None,
    ) -> tuple[str | None, KeyLease | None]:
        """Resolve a real DashScope API key for the requested region (fail-closed -> None, zero DryRun)."""
        pool = self._track1_cn if region == 'cn-beijing' else self._track1_overseas
        if pool is not None:
            try:
                lease = pool.acquire()
                if lease.api_key and lease.api_key.strip():
                    return lease.api_key.strip(), lease
                pool.release(lease.alias)
            except KeyPoolExhaustedError:
                pass
        source = env_override if env_override is not None else (self._env if self._env is not None else os.environ)
        env_candidates = (
            ('CJ_DASHSCOPE_INTL_API_KEY', 'DASHSCOPE_INTL_API_KEY', 'CJ_DASHSCOPE_API_KEY', 'DASHSCOPE_API_KEY')
            if region == 'ap-southeast-1'
            else ('CJ_DASHSCOPE_CN_API_KEY', 'CJ_DASHSCOPE_API_KEY', 'DASHSCOPE_API_KEY', 'CJ_MODEL_API_KEY')
        )
        for key_name in env_candidates:
            raw = source.get(key_name)
            if isinstance(raw, str) and raw.strip():
                return raw.strip(), None
        return None, None

    def issue_live_ws_ticket(
        self,
        *,
        account_id: str,
        locale: str = 'en',
        tier: UserTier = 'free',
        vad_mode: str = 'semantic_vad',
        ws_url: str,
        region: str | None = None,
        model: str | None = None,
        tour_id: str | None = None,
        waypoint_id: str | None = None,
        place_id: str | None = None,
        env_override: Mapping[str, str] | None = None,
    ) -> dict[str, object]:
        """WP-12a single-contract ticket issuer for ``POST /v1/voice/call-lio/ticket`` (aligned 1:1 with iOS WP-12b).

        Strictly fail-closed:
          - Refuses issuing tickets when feature gate is off (503).
          - Reads real remaining_seconds from ``VoiceWalletPort`` (402 on insufficient balance).
          - Refuses issuing tickets when neither real DashScope API key nor explicit test adapter factory
            is configured (503 — NEVER silently falls back to DryRun!).
          - Billing clock stays STOPPED in ``AWAITING_MEDIA`` until real upstream handshake succeeds!
        """
        env_src = env_override if env_override is not None else self._env
        require_call_lio_enabled(env_src)
        self._require_persistent_if_multi_worker(env_src, require_ws_ticket_secret=True)

        if type(account_id) is not str or not account_id.strip():
            raise ValueError('account_id required')
        clean_account = account_id.strip()
        loc = normalize_voice_lens_locale(locale)
        norm_vad = normalize_call_lio_vad_mode(vad_mode)
        resolved_region = resolve_call_lio_dashscope_region(env_src, explicit_region=region)
        resolved_model = resolve_call_lio_realtime_model(env_src, explicit_model=model)
        regional_cfg = get_call_lio_regional_config(resolved_region)
        # Validate ADR-0020 allowlist & upstream URL shape up-front
        build_call_lio_upstream_realtime_url(region=resolved_region, model=resolved_model)

        audio_ctx: CallLioAudioGuideContext | None = None
        if any(x is not None and str(x).strip() != '' for x in (tour_id, waypoint_id, place_id)):
            audio_ctx = build_audio_guide_session_context(
                tour_id=tour_id,
                waypoint_id=waypoint_id,
                place_id=place_id,
                locale=loc,
                corpus_root=self._audio_corpus_root,
            )

        now_utc = self._utc()
        now_mono = float(self._mono())
        with self._lock:
            self._reap_zombies_locked(now_mono, account_id=clean_account)

        # Gate 1: Real wallet balance check (reads real remaining_seconds from PostgresVoiceWalletService / VoiceWalletPort)
        wallet_snap = self.wallet.get_wallet(clean_account, now=now_utc)
        if wallet_snap.total_seconds_remaining <= 0 and not self._auto_grant_free_trial:
            return {
                'ok': False,
                'status_code': 402,
                'code': 'insufficient_balance',
                'remaining_seconds': 0,
                'sos_card': build_static_sos_card(loc),
            }

        # Gate 2: Fail-closed upstream readiness (NO silent DryRun fallback!)
        probe_key: str | None = None
        probe_lease: KeyLease | None = None
        if self._realtime_adapter_factory is None:
            probe_key, probe_lease = self.resolve_dashscope_api_key(region=resolved_region, env_override=env_src)
            if probe_lease is not None:
                self._release_lease(probe_lease)
            if not probe_key:
                return {
                    'ok': False,
                    'status_code': 503,
                    'code': 'service_unavailable',
                    'detail': 'dashscope_realtime_credentials_unconfigured',
                    'remaining_seconds': wallet_snap.total_seconds_remaining,
                    'sos_card': build_static_sos_card(loc),
                }

        # Gate 3: RPM + micro-USD daily budget guard
        session_cap = (
            self._explicit_session_cap
            if self._explicit_session_cap is not None
            else resolve_call_lio_session_cap_micro_usd(env_src)
        )
        scope_hash = self.budget.scope_hash(clean_account)
        budget_gate = self.budget.check_voice_ticket_allowed(
            scope=scope_hash,
            tier=tier,
            scope_is_hashed=True,
            account_id=clean_account,
        )
        if not budget_gate.allowed or session_cap <= 0:
            return {
                'ok': False,
                'status_code': budget_gate.status_code if not budget_gate.allowed else 503,
                'code': budget_gate.code if not budget_gate.allowed else 'budget_breaker_fallback',
                'remaining_seconds': wallet_snap.total_seconds_remaining,
                'retry_after_seconds': budget_gate.retry_after_seconds,
                'sos_card': build_static_sos_card(loc),
            }

        # Gate 4: Single-active session lease in PG17 / VoiceWalletPort
        in_flight_token = f'inflight_{secrets.token_hex(8)}'
        with self._lock:
            if clean_account in self._in_flight_starts:
                raise CallLioConcurrencyError('call_lio_start_in_flight')
            existing_id = self._active_by_account.get(clean_account)
            if existing_id is not None:
                existing = self._sessions.get(existing_id)
                if existing is not None and existing.state != 'ENDED':
                    remote_rec = self.wallet.get_session(clean_account, existing_id)
                    if remote_rec is not None and remote_rec.status != 'active':
                        existing.state = 'ENDED'
                        self._active_by_account.pop(clean_account, None)
                    else:
                        raise CallLioConcurrencyError('active_call_lio_session_exists')
                else:
                    self._active_by_account.pop(clean_account, None)
            self._in_flight_starts[clean_account] = (in_flight_token, now_mono)

        auth_session_id: str | None = None
        committed = False
        try:
            auth = self.wallet.authorize_call_session(
                clean_account,
                track='track1_qwen',
                auto_grant_free_trial=self._auto_grant_free_trial,
                session_cap_micro_usd=session_cap,
                pricing_region=resolved_region,
                max_session_seconds_override=min(budget_gate.remaining_daily_seconds, CALL_LIO_DEFAULT_MAX_SESSION_SECONDS),
                now=now_utc,
            )
            if not auth.allowed:
                if auth.reason in ('concurrent_session_active', 'trial_concurrent_session_active'):
                    raise CallLioConcurrencyError('active_call_lio_session_exists')
                return {
                    'ok': False,
                    'status_code': 402,
                    'code': 'insufficient_balance',
                    'remaining_seconds': auth.wallet.total_seconds_remaining,
                    'sos_card': build_static_sos_card(loc),
                }

            assert auth.session_id is not None
            auth_session_id = auth.session_id
            remaining_wallet_sec = auth.wallet.total_seconds_remaining
            max_session_seconds = min(
                auth.max_session_seconds,
                budget_gate.remaining_daily_seconds,
                CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
            )
            if max_session_seconds <= 0:
                return {
                    'ok': False,
                    'status_code': 402,
                    'code': 'insufficient_balance',
                    'remaining_seconds': remaining_wallet_sec,
                    'sos_card': build_static_sos_card(loc),
                }

            system_instruction = build_call_lio_system_instruction(locale=loc, audio_guide_context=audio_ctx)
            ticket_ttl = min(CALL_LIO_WS_TICKET_DEFAULT_TTL_SECONDS, max_session_seconds)
            ticket_str, claims = self.ws_tickets.issue(
                session_id=auth_session_id,
                account_id=clean_account,
                locale=loc,
                vad_mode=norm_vad,
                region=resolved_region,
                provider_region=regional_cfg.provider_id,
                model=resolved_model,
                remaining_seconds=remaining_wallet_sec,
                system_instruction=system_instruction,
                ttl_seconds=ticket_ttl,
            )
            max_wall_clock = (
                max_session_seconds
                + int(CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS)
                + int(CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS)
            )
            session = CallLioSession(
                session_id=auth_session_id,
                account_id=clean_account,
                scope_hash=scope_hash,
                tier=tier,
                locale=loc,
                pool_region=regional_cfg.pool_region,
                pricing_region=resolved_region,
                transport='ws_live',
                vad_mode=norm_vad,
                track='track1_qwen_audio_4_live',
                model=resolved_model,
                key_lease=None,
                session_cap_micro_usd=session_cap,
                max_session_seconds=max_session_seconds,
                max_wall_clock_seconds=max_wall_clock,
                started_at_mono=now_mono,
                last_tick_mono=now_mono,
                started_at_utc=now_utc,
                last_heartbeat_utc=now_utc,
                state='AWAITING_MEDIA',
                media_ready_at_mono=None,
                media_ready_at_utc=None,
                upstream_paused_acked=False,
                lease_epoch=1,
                audio_guide_context=audio_ctx,
                wallet_initial_remaining_seconds=remaining_wallet_sec,
                awaiting_media_timeout_seconds=float(ticket_ttl),
                ws_ticket_jti=claims.jti,
                ws_ticket_consumed=False,
            )
            with self._lock:
                self._persist_session_state_locked(session, now_utc=now_utc)
                self._sessions[session.session_id] = session
                self._active_by_account[clean_account] = session.session_id
                in_flight = self._in_flight_starts.get(clean_account)
                if in_flight is not None and in_flight[0] == in_flight_token:
                    self._in_flight_starts.pop(clean_account, None)
                committed = True
        finally:
            if not committed:
                with self._lock:
                    in_flight = self._in_flight_starts.get(clean_account)
                    if in_flight is not None and in_flight[0] == in_flight_token:
                        self._in_flight_starts.pop(clean_account, None)
                if auth_session_id is not None:
                    try:
                        self.wallet.debit_call_usage(
                            account_id=clean_account,
                            session_id=auth_session_id,
                            idempotency_key=f'call_abort:{auth_session_id}',
                            active_seconds=0,
                            standby_seconds=0,
                            micro_usd_cost=0,
                            end_reason='upstream_error',
                            finalize_session=True,
                            allow_partial_floor=True,
                            now=now_utc,
                        )
                    except Exception:
                        _AUDIT.warning('CALL_LIO_TICKET_ABORT_CLEANUP_FAILED session_id=%s', auth_session_id)

        return {
            'ok': True,
            'status_code': 200,
            'session_id': auth_session_id,
            'track': resolved_model,
            'model': resolved_model,
            'provider_region': regional_cfg.provider_id,
            'dashscope_region': resolved_region,
            'ws_url': ws_url,
            'ws_subprotocol': CALL_LIO_WS_SUBPROTOCOL,
            'webrtc_url': None,
            'ticket': ticket_str,
            'remaining_seconds': remaining_wallet_sec,
            'ttl_seconds': ticket_ttl,
            'expires_at': claims.expires_at_utc.isoformat(),
            'vad_mode': norm_vad,
            'rate_card': regional_cfg.to_public_rate_dict(),
            'aigc_provenance': build_voice_lens_aigc_provenance(
                content_id=auth_session_id,
                model=resolved_model,
            ),
            'sos_card': build_static_sos_card(loc),
        }

    def create_realtime_adapter_for_ticket(
        self,
        claims: CallLioWSTicketClaims,
        *,
        env_override: Mapping[str, str] | None = None,
    ) -> tuple[RealtimeUpstreamAdapter, KeyLease | None]:
        """Instantiate pluggable Slot 8 realtime adapter (fail-closed if key missing; never DryRun)."""
        tool_decls = get_call_lio_tool_declarations()
        if self._realtime_adapter_factory is not None:
            adapter = self._realtime_adapter_factory(
                claims=claims,
                model=claims.model,
                region=claims.region,
                vad_mode=claims.vad_mode,
                system_instruction=claims.system_instruction,
                tools=tool_decls,
            )
            return adapter, None

        api_key, lease = self.resolve_dashscope_api_key(region=claims.region, env_override=env_override)
        if not api_key:
            raise CallLioUpstreamUnavailableError('missing_dashscope_api_key', 'Real DashScope API key required')
        try:
            adapter = self.adapter_registry.create_adapter(
                model_id=claims.model,
                region=claims.region,
                api_key=api_key,
                vad_mode=claims.vad_mode,
                system_instruction=claims.system_instruction,
                tools=tool_decls,
            )
        except Exception:
            self._release_lease(lease)
            raise
        return adapter, lease

    def release_adapter_lease(self, lease: KeyLease | None) -> None:
        self._release_lease(lease)

    def abort_unconnected_session(
        self,
        *,
        session_id: str,
        account_id: str,
        reason: str = 'upstream_error',
    ) -> dict[str, object]:
        """Abort an unconnected session with 0s billed / $0 and release its single-active wallet lease."""
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            debit_res, summary_card = self._finalize_session_locked(
                session,
                end_reason=reason,
                catch_up_clock=False,
            )
            return {
                'ok': True,
                'session_id': session.session_id,
                'state': 'ENDED',
                'end_reason': session.end_reason,
                'billed_seconds': debit_res.debited_seconds,
                'remaining_seconds': debit_res.wallet.total_seconds_remaining,
                'summary_card': summary_card,
            }

    def record_dialogue_turn(
        self,
        *,
        session_id: str,
        account_id: str,
        speaker: Literal['user', 'assistant', 'tool'],
        text: str,
    ) -> CompressedCallContext:
        """Append a dialogue turn to the session's rolling long-call compressor and return bounded context."""
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            if session.context_compressor is None:
                session.context_compressor = RollingCallContextCompressor(locale=session.locale)
            session.context_compressor.append_turn(speaker, text)
            cleaned = sanitize_untrusted_transcript_text(text)
            if cleaned:
                session.transcript_turns.append(cleaned)
            return session.context_compressor.render_context()

    def get_compressed_context(self, *, session_id: str, account_id: str) -> CompressedCallContext:
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            if session.context_compressor is None:
                session.context_compressor = RollingCallContextCompressor(locale=session.locale)
            return session.context_compressor.render_context()

    def verify_and_consume_ws_ticket(self, ticket: str) -> CallLioWSTicketClaims:
        """P1-3: Cross-worker stateless HMAC verification + durable optimistic-locked single-use consumption."""
        claims = self.ws_tickets.verify_stateless(ticket)
        now_utc = self._utc()
        rec = self.wallet.get_session(claims.account_id, claims.session_id)
        if rec is None or rec.status != 'active':
            raise CallLioWSTicketError('ws_ticket_session_inactive')

        gw_state = dict(rec.gateway_state or {})
        expected_jti = gw_state.get('ws_ticket_jti')
        if expected_jti != claims.jti:
            raise CallLioWSTicketError('ws_ticket_jti_mismatch')
        if bool(gw_state.get('ws_ticket_consumed', False)):
            raise CallLioWSTicketError('ws_ticket_replayed')

        gw_state['ws_ticket_consumed'] = True
        try:
            updated = self.wallet.save_session_gateway_state(
                account_id=claims.account_id,
                session_id=claims.session_id,
                expected_lease_epoch=rec.lease_epoch,
                gateway_state=gw_state,
                now=now_utc,
            )
        except Exception as exc:
            raise CallLioWSTicketError('ws_ticket_replayed') from exc

        self.ws_tickets.mark_consumed_local(claims.jti)

        # Reconstruct full audio-guide system instruction on cross-worker hydration if needed
        resolved_instruction = claims.system_instruction
        audio_ids = gw_state.get('audio_guide_ids')
        audio_ctx: CallLioAudioGuideContext | None = None
        if isinstance(audio_ids, Mapping) and any(audio_ids.get(k) for k in ('tour_id', 'waypoint_id', 'place_id')):
            try:
                audio_ctx = build_audio_guide_session_context(
                    tour_id=audio_ids.get('tour_id'),
                    waypoint_id=audio_ids.get('waypoint_id'),
                    place_id=audio_ids.get('place_id'),
                    locale=claims.locale,
                    corpus_root=self._audio_corpus_root,
                )
                resolved_instruction = build_call_lio_system_instruction(
                    locale=claims.locale,
                    audio_guide_context=audio_ctx,
                )
            except Exception:
                audio_ctx = None

        with self._lock:
            local_sess = self._sessions.get(claims.session_id)
            if local_sess is not None:
                local_sess.ws_ticket_consumed = True
                local_sess.lease_epoch = updated.lease_epoch
            else:
                hydrated = self._hydrate_from_wallet_record(
                    updated,
                    now_mono=float(self._mono()),
                    now_utc=now_utc,
                )
                if audio_ctx is not None:
                    hydrated.audio_guide_context = audio_ctx
                    if hydrated.context_compressor is not None:
                        hydrated.context_compressor.pin_audio_guide(audio_ctx)
                self._sessions[claims.session_id] = hydrated
                self._active_by_account[claims.account_id] = claims.session_id

        if resolved_instruction != claims.system_instruction:
            return CallLioWSTicketClaims(
                jti=claims.jti,
                session_id=claims.session_id,
                account_id=claims.account_id,
                locale=claims.locale,
                vad_mode=claims.vad_mode,
                region=claims.region,
                provider_region=claims.provider_region,
                model=claims.model,
                remaining_seconds=claims.remaining_seconds,
                issued_at_utc=claims.issued_at_utc,
                expires_at_utc=claims.expires_at_utc,
                system_instruction=resolved_instruction,
            )
        return claims

    def update_session_vad_mode(
        self,
        *,
        session_id: str,
        account_id: str,
        vad_mode: str,
    ) -> CallLioVadMode:
        """P1-2: Persist live WS ``session.config`` VAD mode switch (``semantic_vad`` / ``push_to_talk``)."""
        norm_vad = normalize_call_lio_vad_mode(vad_mode)
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            session.vad_mode = norm_vad
            self._persist_session_state_locked(session, now_utc=self._utc())
            return norm_vad

    def record_confirmed_trip_draft(
        self,
        *,
        session_id: str,
        account_id: str,
        draft_id: str,
    ) -> dict[str, object] | None:
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            matched = next(
                (d for d in session.pending_trip_drafts if str(d.get('draft_id')) == draft_id),
                None,
            )
            if matched is None:
                return None
            confirmed = dict(matched)
            confirmed['status'] = 'confirmed'
            if len(session.confirmed_changes) < _MAX_CONFIRMED_PER_SESSION:
                session.confirmed_changes.append(confirmed)
            return confirmed

    def discard_trip_draft(
        self,
        *,
        session_id: str,
        account_id: str,
        draft_id: str,
    ) -> bool:
        """P1-2: Handle iOS ``trip_draft.discard`` by removing the draft from pending & confirmed summary lists."""
        clean_id = draft_id.strip() if isinstance(draft_id, str) else ''
        if not clean_id:
            return False
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            before_pending = len(session.pending_trip_drafts)
            before_confirmed = len(session.confirmed_changes)
            session.pending_trip_drafts = [
                d for d in session.pending_trip_drafts if str(d.get('draft_id') or '') != clean_id
            ]
            session.confirmed_changes = [
                c for c in session.confirmed_changes if str(c.get('draft_id') or '') != clean_id
            ]
            return (
                len(session.pending_trip_drafts) < before_pending
                or len(session.confirmed_changes) < before_confirmed
            )

    @staticmethod
    def build_tool_result_ws_event(tool_payload: Mapping[str, Any]) -> dict[str, object]:
        """Wrap deterministic tool output into the exact iOS ``tool.result`` WS frame (RT-07)."""
        return {
            'type': 'tool.result',
            'call_id': str(tool_payload.get('call_id') or ''),
            'tool': str(tool_payload.get('tool_name') or ''),
            'spoken_summary': str(tool_payload.get('spoken_summary') or ''),
            'visual_blocks': list(tool_payload.get('visual_blocks') or ()),
            'safety_notices': list(tool_payload.get('safety_notices') or ()),
        }

    @staticmethod
    def apply_safety_reservation_to_spoken(
        text: str,
        *,
        locale: str = 'en',
        is_medical: bool = False,
        city: str | None = None,
        extra_safety_tail: str | None = None,
    ) -> tuple[str, list[str]]:
        """Protect RT-05 regional emergency number (120/999) + 8-language non-clinical declaration from clipping."""
        notices: list[str] = []
        mandatory_tail = extra_safety_tail
        if is_medical:
            emerg = resolve_voice_emergency_number(text, city=city)
            med_decl = get_voice_medical_safety_declaration(locale, emergency_number=emerg)
            notices.append(med_decl)
            mandatory_tail = med_decl if not mandatory_tail else f'{mandatory_tail} {med_decl}'
        spoken = sanitize_spoken_summary(text, locale=locale, mandatory_safety_tail=mandatory_tail)
        return spoken, notices
