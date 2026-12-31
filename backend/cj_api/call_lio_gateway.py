"""Full-duplex Call Lio control-plane gateway, ephemeral token minting, and billing state machine.

Build 115-B (#2969):
  - Track 1 (Primary): ``qwen-audio-4-live`` with ``/api-ws/v1/live`` and ephemeral short-lived
    WebRTC direct-media token minting (client connects directly to DashScope media plane; audio
    streams NEVER proxy through the HK server). Strictly isolates ``cn-beijing``
    (``dashscope.aliyuncs.com``) vs ``ap-southeast-1`` (``dashscope-intl.aliyuncs.com``) pools.
  - Track 2 (Overseas minor-language / failover backup): ``gemini-live-1`` Live Interactions
    ``v1beta`` WebRTC ``auth_tokens`` direct-media minting (strictly overseas-only, ``store=False``,
    lowercase ``thinking_level``, array ``speech_config``).
  - Track 3 (Offline $0 guarantee): iOS 26 ``SpeechAnalyzer`` degradation signaling + permanently
    free static SOS emergency card (110/120/119/122/12308/12367/consulates).
  - Anti-burn-seconds, server-clock billing & micro-USD circuit breakers:
      * Strictly server-owned monotonic clock (NEVER trusts client-supplied delta_seconds!).
      * 30s continuous silence -> ``STANDBY_HALF_PRICE`` (exact 50% micro-USD & wallet rate).
      * 60s continuous inactivity -> server + client dual-insurance auto-hangup.
      * Tool wait managed strictly server-side (<=20s single / <=60s cumulative); reconnect pause
        capped at <=30s single / <=60s cumulative with automatic overflow billing + wall-clock cap.
      * Pre-flight order: switch -> RPM + micro-USD budget breaker -> VoiceWalletPort -> atomic
        in-flight concurrency lock -> clamped-TTL direct-media token mint with secondary URL check.
      * Ironclad ``try/finally`` session teardown guaranteeing lease release, concurrency cleanup,
        and wallet settlement even on hostile user transcripts.
      * SOS static emergency card NEVER blocked by zero balance, zero budget, or disabled gate.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import logging
import math
import secrets
import threading
import time
from typing import Any, Callable, Literal, Mapping, Protocol, Sequence
from urllib.parse import urlsplit

from .call_lio_audio_context import (
    CallLioAudioGuideContext,
    build_audio_guide_session_context,
    build_call_summary_card,
)
from .call_lio_config import (
    CALL_LIO_AUTO_HANGUP_SECONDS,
    CALL_LIO_BCP47_BY_LOCALE,
    CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
    CALL_LIO_IN_FLIGHT_START_TIMEOUT_SECONDS,
    CALL_LIO_MAX_RETAINED_ENDED_SESSIONS,
    CALL_LIO_MAX_SINGLE_RECONNECT_PAUSE_SECONDS,
    CALL_LIO_MAX_SINGLE_TOOL_PAUSE_SECONDS,
    CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS,
    CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS,
    CALL_LIO_NOISE_HINT_DB_THRESHOLD,
    CALL_LIO_NOISE_HINT_DURATION_SECONDS,
    CALL_LIO_NOTICES_I18N,
    CALL_LIO_STANDBY_SILENCE_SECONDS,
    CALL_LIO_TRACK_LABELS_I18N,
    CALL_LIO_ZOMBIE_HEARTBEAT_TIMEOUT_SECONDS,
    CallLioComplianceError,
    CallLioTrack,
    CallLioTransportMode,
    CallLioVadMode,
    InMemoryVoiceWalletAdapter,
    SUPPORTED_CALL_LIO_TRANSPORTS,
    SUPPORTED_CALL_LIO_VAD_MODES,
    VoiceSessionSettlement,
    VoiceWalletDebitResult,
    VoiceWalletPort,
    assert_no_forbidden_call_lio_copy,
    build_static_sos_card,
    compute_billable_wallet_seconds,
    require_call_lio_enabled,
    resolve_call_lio_session_cap_micro_usd,
    resolve_call_lio_token_ttl_seconds,
    sanitize_untrusted_transcript_text,
)
from .call_lio_tools import (
    CallLioToolBridge,
    CallLioToolResult,
    get_call_lio_tool_declarations,
)
from .voice_lens_budget import (
    UserTier,
    VoiceLensBudgetGuard,
    VoiceLensLatencyTracker,
    compute_gemini_live_call_micro_usd,
    compute_qwen_audio_4_live_micro_usd,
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
    'ACTIVE',
    'STANDBY_HALF_PRICE',
    'PAUSED_TOOL_WAIT',
    'PAUSED_RECONNECTING',
    'ENDED',
]
CallLioHeartbeatEvent = Literal[
    'speech_active',
    'silence',
    'reconnect_start',
    'reconnect_end',
]
# P0-3: tool_wait_start / tool_wait_end are managed strictly server-side inside execute_tool_call!
SUPPORTED_HEARTBEAT_EVENTS: frozenset[str] = frozenset((
    'speech_active',
    'silence',
    'reconnect_start',
    'reconnect_end',
))
ALLOWED_CLIENT_END_REASONS: frozenset[str] = frozenset((
    'user_hangup',
    'client_auto_hangup_60s',
    'audio_guide_resume',
    'sos_switch',
    'network_lost',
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


class CallLioStateError(ValueError):
    """Raised on invalid heartbeat events, forbidden client pause spoofing, or illegal transitions."""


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
# Active Call Lio Session State
# ---------------------------------------------------------------------------


@dataclass
class CallLioSession:
    session_id: str
    account_id: str
    scope_hash: str
    tier: UserTier
    locale: str
    pool_region: PoolRegion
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
    state: CallLioSessionState = 'ACTIVE'
    audio_guide_context: CallLioAudioGuideContext | None = None
    active_seconds_dec: Decimal = Decimal('0')
    standby_seconds_dec: Decimal = Decimal('0')
    paused_seconds_dec: Decimal = Decimal('0')
    current_reconnect_paused_dec: Decimal = Decimal('0')
    total_reconnect_paused_dec: Decimal = Decimal('0')
    total_tool_paused_dec: Decimal = Decimal('0')
    continuous_silence_dec: Decimal = Decimal('0')
    high_noise_dec: Decimal = Decimal('0')
    push_to_talk_hint_emitted: bool = False
    micro_usd_cost: int = 0
    wallet_seconds_charged_to_budget: int = 0
    end_reason: str | None = None
    settlement_result: VoiceWalletDebitResult | None = None
    summary_card: dict[str, object] | None = None
    confirmed_changes: list[dict[str, object]] = field(default_factory=list)
    pending_trip_drafts: list[dict[str, object]] = field(default_factory=list)
    linked_official_cards: list[dict[str, object]] = field(default_factory=list)
    transcript_turns: deque[str] = field(default_factory=lambda: deque(maxlen=_MAX_TRANSCRIPT_TURNS_PER_SESSION))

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
        """P2-4 unified clamped billable seconds across response, budget guard, and wallet settlement."""
        return min(self.raw_billable_wallet_seconds, self.max_session_seconds)

    @property
    def total_duration_seconds(self) -> int:
        return self.active_seconds_int + self.standby_seconds_int + self.paused_seconds_int


# ---------------------------------------------------------------------------
# Call Lio Control-Plane Gateway
# ---------------------------------------------------------------------------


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
    ) -> None:
        self._track1_overseas = track1_overseas_pool
        self._track1_cn = track1_cn_pool
        self._track2_gemini = track2_gemini_pool
        self.budget = budget_guard if budget_guard is not None else VoiceLensBudgetGuard()
        self.wallet: VoiceWalletPort = wallet_port if wallet_port is not None else InMemoryVoiceWalletAdapter()
        self.tools = tool_bridge if tool_bridge is not None else CallLioToolBridge()
        self.latency = latency_tracker if latency_tracker is not None else VoiceLensLatencyTracker()
        dry_run = DryRunEphemeralTokenMinter()
        self._qwen_minter: QwenTokenMinter = qwen_token_minter if qwen_token_minter is not None else dry_run.mint_qwen
        self._gemini_minter: GeminiTokenMinter = (
            gemini_token_minter if gemini_token_minter is not None else dry_run.mint_gemini
        )
        self._mono = mono_clock
        self._utc = utc_clock
        self._env = env
        self._explicit_session_cap = session_cap_micro_usd
        self._audio_corpus_root = audio_corpus_root
        self._zombie_timeout_seconds = max(30.0, float(zombie_heartbeat_timeout_seconds))
        self._max_retained_ended = max(1, int(max_retained_ended_sessions))
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, CallLioSession] = OrderedDict()
        self._active_by_account: dict[str, str] = {}
        # P1-1: dedicated in-flight start map (account_id -> (session_id, started_mono)) preventing TOCTOU races
        self._in_flight_starts: dict[str, tuple[str, float]] = {}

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

    @staticmethod
    def _assert_minted_ticket_safe(ticket: MintedDirectMediaTicket, lease: KeyLease) -> None:
        """P2-3 & secret check: block raw API key leaks and non-allowlisted host/scheme redirects."""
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
        """P1-2: keep ended sessions bounded by LRU cap without evicting any active session."""
        ended_ids = [sid for sid, s in self._sessions.items() if s.state == 'ENDED']
        overflow = len(ended_ids) - self._max_retained_ended
        if overflow > 0:
            for sid in ended_ids[:overflow]:
                self._sessions.pop(sid, None)

    def _reap_zombies_locked(self, now_mono: float) -> list[str]:
        """P1-2: automatically settle & release zombie or wall-clock-expired sessions."""
        # Prune stale abandoned in-flight start locks (>30s)
        for acct, (_, started) in list(self._in_flight_starts.items()):
            if (now_mono - started) >= CALL_LIO_IN_FLIGHT_START_TIMEOUT_SECONDS:
                self._in_flight_starts.pop(acct, None)

        reaped: list[str] = []
        for sid, session in list(self._sessions.items()):
            if session.state == 'ENDED':
                continue
            wall_elapsed = max(0.0, now_mono - session.started_at_mono)
            since_tick = max(0.0, now_mono - session.last_tick_mono)
            standby_expired = (
                session.state == 'STANDBY_HALF_PRICE'
                and (session.continuous_silence_dec + _to_nonneg_decimal(round(since_tick, 3), name='dt')) >= _HANGUP_DEC
            )
            if wall_elapsed >= session.max_wall_clock_seconds:
                self._finalize_session_locked(session, end_reason='wall_clock_limit_reached', now_mono=now_mono)
                reaped.append(sid)
            elif standby_expired:
                self._finalize_session_locked(session, end_reason='inactivity_60s_auto_hangup', now_mono=now_mono)
                reaped.append(sid)
            elif since_tick >= self._zombie_timeout_seconds:
                self._finalize_session_locked(session, end_reason='zombie_heartbeat_timeout', now_mono=now_mono)
                reaped.append(sid)
        return reaped

    def reap_zombie_sessions(self) -> list[str]:
        """Public trigger to reap zombie/expired sessions and release leases & concurrency slots."""
        with self._lock:
            return self._reap_zombies_locked(float(self._mono()))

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
        """Validate gate -> RPM & budget -> wallet -> atomic in-flight concurrency BEFORE minting."""
        env_src = env_override if env_override is not None else self._env
        require_call_lio_enabled(env_src)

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

        # Optional 15-city GPS audio-guide context injection (strict anti-traversal validation BEFORE paid calls)
        audio_ctx: CallLioAudioGuideContext | None = None
        if any(x is not None and str(x).strip() != '' for x in (tour_id, waypoint_id, place_id)):
            audio_ctx = build_audio_guide_session_context(
                tour_id=tour_id,
                waypoint_id=waypoint_id,
                place_id=place_id,
                locale=loc,
                corpus_root=self._audio_corpus_root,
            )

        # Reap any zombie/expired sessions first so stale calls release slots & settle promptly
        with self._lock:
            self._reap_zombies_locked(now_mono)

        # Gate 1 (P1-2): RPM + Micro-USD budget circuit breaker MUST pass BEFORE any paid upstream minting!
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
        )
        if not budget_gate.allowed or session_cap <= 0:
            code = budget_gate.code if not budget_gate.allowed else 'budget_breaker_fallback'
            return self._build_track3_fallback_response(
                locale=loc,
                code=code if code == 'voice_ticket_rpm_exceeded' else 'budget_breaker_fallback',
                status_code=budget_gate.status_code if not budget_gate.allowed else 503,
                retry_after_seconds=budget_gate.retry_after_seconds,
            )

        # Gate 2: VoiceWalletPort balance check MUST pass BEFORE any paid upstream token minting!
        balance = self.wallet.get_balance(clean_account, now=now_utc)
        remaining_wallet_sec = balance.total_remaining_seconds(now_utc)
        if remaining_wallet_sec <= 0:
            return self._build_track3_fallback_response(
                locale=loc,
                code='wallet_insufficient_balance',
                status_code=402,
                remaining_wallet_seconds=0,
            )
        max_session_seconds = min(
            balance.single_call_cap_seconds(now_utc),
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

        # Gate 3 (P1-1): Atomic in-flight start lock + active session concurrency check (zero TOCTOU!)
        placeholder_id = f'clio_{secrets.token_hex(10)}'
        with self._lock:
            self._reap_zombies_locked(now_mono)
            if clean_account in self._in_flight_starts:
                raise CallLioConcurrencyError('call_lio_start_in_flight')
            existing_id = self._active_by_account.get(clean_account)
            if existing_id is not None:
                existing = self._sessions.get(existing_id)
                if existing is not None and existing.state != 'ENDED':
                    raise CallLioConcurrencyError('active_call_lio_session_exists')
                self._active_by_account.pop(clean_account, None)
            self._in_flight_starts[clean_account] = (placeholder_id, now_mono)

        # P1-2: Clamp direct-media ephemeral token TTL strictly to <= max_session_seconds!
        configured_ttl = resolve_call_lio_token_ttl_seconds(env_src)
        effective_ttl_seconds = max(1, min(configured_ttl, max_session_seconds))
        system_instruction = build_call_lio_system_instruction(locale=loc, audio_guide_context=audio_ctx)
        tool_decls = get_call_lio_tool_declarations()

        lease: KeyLease | None = None
        ticket: MintedDirectMediaTicket | None = None
        track: CallLioTrack = 'track3_offline_ios26'
        model = 'apple-speech-analyzer-ios26'
        gemini_create_payload: dict[str, object] | None = None
        committed = False

        try:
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
                session_id=placeholder_id,
                account_id=clean_account,
                scope_hash=scope_hash,
                tier=tier,
                locale=loc,
                pool_region=pool_region,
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
                state='ACTIVE',
                audio_guide_context=audio_ctx,
            )
            with self._lock:
                self._sessions[session.session_id] = session
                self._active_by_account[clean_account] = session.session_id
                in_flight = self._in_flight_starts.get(clean_account)
                if in_flight is not None and in_flight[0] == placeholder_id:
                    self._in_flight_starts.pop(clean_account, None)
                committed = True
        finally:
            if not committed:
                with self._lock:
                    in_flight = self._in_flight_starts.get(clean_account)
                    if in_flight is not None and in_flight[0] == placeholder_id:
                        self._in_flight_starts.pop(clean_account, None)
                self._release_lease(lease)

        _AUDIT.info(
            'CALL_LIO_SESSION_STARTED session_id=%s track=%s region=%s transport=%s locale=%s key_alias=%s key_fp=%s ttl_s=%d',
            session.session_id,
            track,
            pool_region,
            transport_mode,
            loc,
            lease.alias,
            lease.fingerprint,
            effective_ttl_seconds,
        )

        data: dict[str, object] = {
            'session_id': session.session_id,
            'state': session.state,
            'track': track,
            'track_label': CALL_LIO_TRACK_LABELS_I18N[track][loc],
            'pool_region': pool_region,
            'model': model,
            'key_alias': lease.alias,
            'key_fingerprint': lease.fingerprint,
            'media_plane': 'client_direct',
            'audio_media_proxied': False,
            'direct_media_ticket': ticket.to_public_dict(),
            'guardrails': {
                'standby_after_seconds': int(CALL_LIO_STANDBY_SILENCE_SECONDS),
                'standby_rate_multiplier': 0.5,
                'server_auto_hangup_seconds': int(CALL_LIO_AUTO_HANGUP_SECONDS),
                'client_auto_hangup_seconds': int(CALL_LIO_AUTO_HANGUP_SECONDS),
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

    def _compute_session_micro_usd(self, session: CallLioSession) -> int:
        if session.track == 'track1_qwen_audio_4_live':
            return compute_qwen_audio_4_live_micro_usd(
                active_seconds=session.active_seconds_dec,
                standby_seconds=session.standby_seconds_dec,
            )
        if session.track == 'track2_gemini_live_1':
            return compute_gemini_live_call_micro_usd(
                active_seconds=session.active_seconds_dec,
                standby_seconds=session.standby_seconds_dec,
            )
        return 0

    def _accrue_active_clamped_locked(self, session: CallLioSession, elapsed: Decimal) -> None:
        """Accrue active seconds without wildly overshooting max_session_seconds."""
        if elapsed <= 0:
            return
        remaining_wallet_room = Decimal(max(0, session.max_session_seconds - session.raw_billable_wallet_seconds))
        if remaining_wallet_room <= 0:
            return
        session.active_seconds_dec += min(elapsed, remaining_wallet_room)

    def _accrue_silence_locked(self, session: CallLioSession, elapsed: Decimal) -> tuple[bool, bool]:
        """Split silence across 30s standby & 60s hangup boundaries; return (standby_entered, hangup_hit)."""
        if elapsed <= 0:
            return False, session.continuous_silence_dec >= _HANGUP_DEC
        prev_s = session.continuous_silence_dec
        target_s = prev_s + elapsed
        effective_end = min(target_s, _HANGUP_DEC)
        if prev_s < _STANDBY_DEC:
            active_part = max(Decimal('0'), min(effective_end, _STANDBY_DEC) - prev_s)
            self._accrue_active_clamped_locked(session, active_part)
        if effective_end > _STANDBY_DEC:
            standby_start = max(prev_s, _STANDBY_DEC)
            standby_part = max(Decimal('0'), effective_end - standby_start)
            remaining_room = max(0, session.max_session_seconds - session.raw_billable_wallet_seconds)
            if remaining_room > 0:
                session.standby_seconds_dec += min(standby_part, Decimal(remaining_room * 2))
        session.continuous_silence_dec = effective_end
        if prev_s < _STANDBY_DEC <= effective_end and effective_end < _HANGUP_DEC:
            session.state = 'STANDBY_HALF_PRICE'
            return True, False
        return False, effective_end >= _HANGUP_DEC

    def _accrue_reconnect_pause_locked(self, session: CallLioSession, elapsed: Decimal) -> Decimal:
        """P0-3: accrue bounded reconnect pause (<=30s single, <=60s cumulative) and return billable overflow."""
        if elapsed <= 0:
            return Decimal('0')
        single_rem = max(Decimal('0'), _MAX_SINGLE_RECONNECT_DEC - session.current_reconnect_paused_dec)
        total_rem = max(Decimal('0'), _MAX_TOTAL_RECONNECT_DEC - session.total_reconnect_paused_dec)
        allowed = min(elapsed, single_rem, total_rem)
        session.paused_seconds_dec += allowed
        session.current_reconnect_paused_dec += allowed
        session.total_reconnect_paused_dec += allowed
        overflow = elapsed - allowed
        if (
            overflow > 0
            or session.current_reconnect_paused_dec >= _MAX_SINGLE_RECONNECT_DEC
            or session.total_reconnect_paused_dec >= _MAX_TOTAL_RECONNECT_DEC
        ):
            session.state = 'ACTIVE'
            session.current_reconnect_paused_dec = Decimal('0')
            if overflow > 0:
                self._accrue_active_clamped_locked(session, overflow)
        return overflow

    def _accrue_unreported_elapsed_locked(self, session: CallLioSession, now_mono: float) -> str | None:
        """P0-1: catch up un-reported wall-clock time on /end or zombie reap so zero seconds are freeloaded."""
        raw_dt = max(0.0, now_mono - session.last_tick_mono)
        session.last_tick_mono = now_mono
        if raw_dt <= 0.0:
            return None
        elapsed = _to_nonneg_decimal(round(raw_dt, 3), name='elapsed')
        if session.state == 'PAUSED_RECONNECTING':
            self._accrue_reconnect_pause_locked(session, elapsed)
        elif session.state == 'PAUSED_TOOL_WAIT':
            allowed = min(elapsed, _MAX_SINGLE_TOOL_DEC, max(Decimal('0'), _MAX_TOTAL_TOOL_DEC - session.total_tool_paused_dec))
            session.paused_seconds_dec += allowed
            session.total_tool_paused_dec += allowed
            overflow = elapsed - allowed
            if overflow > 0:
                session.state = 'ACTIVE'
                self._accrue_active_clamped_locked(session, overflow)
        elif session.state == 'STANDBY_HALF_PRICE':
            _, hit_hangup = self._accrue_silence_locked(session, elapsed)
            if hit_hangup:
                return 'inactivity_60s_auto_hangup'
        else:
            # ACTIVE without heartbeats: bill real wall-clock elapsed (clamped to max_session_seconds)
            self._accrue_active_clamped_locked(session, elapsed)

        if session.raw_billable_wallet_seconds >= session.max_session_seconds:
            return 'wallet_or_call_limit_reached'
        return None

    def _charge_incremental_budget_locked(self, session: CallLioSession) -> Mapping[str, object]:
        new_total = self._compute_session_micro_usd(session)
        delta_micro = max(0, new_total - session.micro_usd_cost)
        # P2-4: unified clamped billable_wallet_seconds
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
    ) -> tuple[VoiceWalletDebitResult, dict[str, object]]:
        """P0-1 & P0-4: catch up un-reported wall clock, settle wallet, release lease/slot via try/finally."""
        if session.state == 'ENDED' and session.settlement_result is not None and session.summary_card is not None:
            replay = VoiceWalletDebitResult(
                debited_seconds=session.settlement_result.debited_seconds,
                from_free_seconds=session.settlement_result.from_free_seconds,
                from_pass_seconds=session.settlement_result.from_pass_seconds,
                from_topup_seconds=session.settlement_result.from_topup_seconds,
                remaining_total_seconds=session.settlement_result.remaining_total_seconds,
                idempotent_replay=True,
            )
            return replay, dict(session.summary_card)

        effective_now = float(self._mono()) if now_mono is None else now_mono
        effective_reason = end_reason
        if catch_up_clock:
            inferred_reason = self._accrue_unreported_elapsed_locked(session, effective_now)
            if inferred_reason is not None and effective_reason == 'user_hangup':
                effective_reason = inferred_reason

        # Bounded, safely sanitized copy of optional end-of-call annotations (P0-4 & P1-4: never throws!)
        for item in list(confirmed_changes)[:_MAX_CONFIRMED_PER_SESSION]:
            if isinstance(item, Mapping) and len(session.confirmed_changes) < _MAX_CONFIRMED_PER_SESSION:
                session.confirmed_changes.append(dict(item))
        for turn in list(extra_transcript_turns)[:_MAX_TRANSCRIPT_TURNS_PER_SESSION]:
            if isinstance(turn, str):
                cleaned_turn = sanitize_untrusted_transcript_text(turn)
                if cleaned_turn:
                    session.transcript_turns.append(cleaned_turn)

        lease = session.key_lease
        debit_res: VoiceWalletDebitResult | None = None
        summary: dict[str, object] | None = None

        try:
            self._charge_incremental_budget_locked(session)
            session.state = 'ENDED'
            session.end_reason = effective_reason

            billable_sec = session.billable_wallet_seconds
            settlement = VoiceSessionSettlement(
                call_session_id=session.session_id,
                account_id=session.account_id,
                active_seconds=session.active_seconds_int,
                standby_seconds=session.standby_seconds_int,
                billable_wallet_seconds=billable_sec,
                track=session.track,
                micro_usd_cost=session.micro_usd_cost,
                end_reason=effective_reason,
                settled_at=self._utc(),
            )
            debit_res = self.wallet.settle_call_session(settlement)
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
            # P0-4 ironclad teardown: ALWAYS mark ENDED, release lease, free account slot, prune LRU!
            session.state = 'ENDED'
            session.key_lease = None
            if self._active_by_account.get(session.account_id) == session.session_id:
                self._active_by_account.pop(session.account_id, None)
            self._release_lease(lease)
            self._prune_ended_sessions_locked()

        assert debit_res is not None and summary is not None
        _AUDIT.info(
            'CALL_LIO_SESSION_ENDED session_id=%s track=%s active_s=%d standby_s=%d paused_s=%d '
            'wallet_s=%d micro_usd=%d end_reason=%s',
            session.session_id,
            session.track,
            session.active_seconds_int,
            session.standby_seconds_int,
            session.paused_seconds_int,
            session.billable_wallet_seconds,
            session.micro_usd_cost,
            effective_reason,
        )
        return debit_res, dict(summary)

    def _get_owned_session_locked(self, session_id: str, account_id: str) -> CallLioSession:
        session = self._sessions.get(session_id)
        if session is None or session.account_id != account_id:
            raise CallLioSessionNotFoundError('call_lio_session_not_found')
        return session

    def process_heartbeat(
        self,
        *,
        session_id: str,
        account_id: str,
        event: CallLioHeartbeatEvent,
        noise_db: float | int | None = None,
        transcript_snippet: str | None = None,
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
                    'auto_hangup': True,
                    'end_reason': session.end_reason,
                    'active_seconds': session.active_seconds_int,
                    'standby_seconds': session.standby_seconds_int,
                    'paused_seconds': session.paused_seconds_int,
                    'billable_wallet_seconds': session.billable_wallet_seconds,
                    'micro_usd_cost': session.micro_usd_cost,
                    'summary_card': dict(session.summary_card) if session.summary_card else None,
                }

            # P0-2 & P0-3: validate illegal state transitions BEFORE mutating last_tick_mono or silence!
            if session.state == 'PAUSED_TOOL_WAIT' and event in ('reconnect_start', 'reconnect_end'):
                raise CallLioStateError('tool_call_in_progress')
            if event == 'reconnect_end' and session.state != 'PAUSED_RECONNECTING':
                raise CallLioStateError('invalid_state_transition_not_reconnecting')
            if event == 'reconnect_start':
                if session.state == 'PAUSED_RECONNECTING':
                    raise CallLioStateError('already_reconnecting')
                if session.total_reconnect_paused_dec >= _MAX_TOTAL_RECONNECT_DEC:
                    raise CallLioStateError('reconnect_pause_quota_exhausted')

            # P0-1: compute elapsed strictly from trusted server monotonic clock!
            now_mono = float(self._mono())
            raw_dt = max(0.0, now_mono - session.last_tick_mono)
            elapsed = _to_nonneg_decimal(round(raw_dt, 3), name='elapsed')
            session.last_tick_mono = now_mono

            # P0-4 & P1-4: safely sanitize & append untrusted transcript snippet (bounded deque, never throws!)
            if isinstance(transcript_snippet, str):
                cleaned_snip = sanitize_untrusted_transcript_text(transcript_snippet)
                if cleaned_snip:
                    session.transcript_turns.append(cleaned_snip)

            notices: list[dict[str, object]] = []
            standby_entered = False
            auto_hangup_reason: str | None = None
            loc = session.locale

            if session.state == 'PAUSED_RECONNECTING':
                overflow = self._accrue_reconnect_pause_locked(session, elapsed)
                if event in ('reconnect_end', 'speech_active'):
                    session.state = 'ACTIVE'
                    session.current_reconnect_paused_dec = Decimal('0')
                    session.continuous_silence_dec = Decimal('0')
                elif overflow > 0:
                    # Exceeded 30s single or 60s cumulative reconnect cap -> forced billing resume!
                    notices.append({
                        'code': 'reconnect_pause_cap_resumed_billing',
                        'overflow_seconds': float(overflow),
                    })
            elif session.state == 'PAUSED_TOOL_WAIT':
                allowed = min(
                    elapsed,
                    _MAX_SINGLE_TOOL_DEC,
                    max(Decimal('0'), _MAX_TOTAL_TOOL_DEC - session.total_tool_paused_dec),
                )
                session.paused_seconds_dec += allowed
                session.total_tool_paused_dec += allowed
                overflow = elapsed - allowed
                if overflow > 0:
                    session.state = 'ACTIVE'
                    self._accrue_active_clamped_locked(session, overflow)
            else:
                # Currently in ACTIVE or STANDBY_HALF_PRICE
                if event == 'reconnect_start':
                    if session.state == 'STANDBY_HALF_PRICE':
                        _, hit_hangup = self._accrue_silence_locked(session, elapsed)
                        if hit_hangup:
                            auto_hangup_reason = 'inactivity_60s_auto_hangup'
                    else:
                        self._accrue_active_clamped_locked(session, elapsed)
                    if auto_hangup_reason is None:
                        session.state = 'PAUSED_RECONNECTING'
                        session.current_reconnect_paused_dec = Decimal('0')
                elif event == 'speech_active':
                    self._accrue_active_clamped_locked(session, elapsed)
                    session.state = 'ACTIVE'
                    session.continuous_silence_dec = Decimal('0')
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
                    standby_entered, hit_hangup = self._accrue_silence_locked(session, elapsed)
                    if standby_entered:
                        notices.append({
                            'code': 'standby_30s_half_price',
                            'billing_rate_multiplier': 0.5,
                            'message': CALL_LIO_NOTICES_I18N['standby_30s_half_price'][loc],
                        })
                    elif hit_hangup:
                        auto_hangup_reason = 'inactivity_60s_auto_hangup'
                        notices.append({
                            'code': 'auto_hangup_60s',
                            'message': CALL_LIO_NOTICES_I18N['auto_hangup_60s'][loc],
                        })

            # Sync integer micro-USD budget & enforce hard caps + wall-clock cap
            charge_state = self._charge_incremental_budget_locked(session)
            wall_elapsed = max(0.0, now_mono - session.started_at_mono)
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
            debit_res: VoiceWalletDebitResult | None = None
            if auto_hangup_reason is not None:
                debit_res, summary_card = self._finalize_session_locked(
                    session,
                    end_reason=auto_hangup_reason,
                    now_mono=now_mono,
                    catch_up_clock=False,
                )

            return {
                'ok': True,
                'session_id': session.session_id,
                'state': session.state,
                'billing_paused': session.state in ('PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING'),
                'billing_rate_multiplier': (
                    0.0
                    if session.state in ('PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING', 'ENDED')
                    else (0.5 if session.state == 'STANDBY_HALF_PRICE' else 1.0)
                ),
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
                'micro_usd_cost': session.micro_usd_cost,
                'session_cap_micro_usd': session.session_cap_micro_usd,
                'notices': notices,
                'wallet_settlement': (
                    {
                        'debited_seconds': debit_res.debited_seconds,
                        'from_free_seconds': debit_res.from_free_seconds,
                        'from_pass_seconds': debit_res.from_pass_seconds,
                        'from_topup_seconds': debit_res.from_topup_seconds,
                        'remaining_total_seconds': debit_res.remaining_total_seconds,
                        'idempotent_replay': debit_res.idempotent_replay,
                    }
                    if debit_res is not None
                    else None
                ),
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
        """Execute an allowlisted Harness v4 tool while pausing billing server-side (bounded <=20s/60s)."""
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            now_mono = float(self._mono())
            if session.state == 'ENDED':
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')
            if (now_mono - session.started_at_mono) >= session.max_wall_clock_seconds:
                self._finalize_session_locked(session, end_reason='wall_clock_limit_reached', now_mono=now_mono)
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')
            prior_state = session.state
            tool_start = now_mono
            session.state = 'PAUSED_TOOL_WAIT'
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
                if session is not None and session.state == 'PAUSED_TOOL_WAIT':
                    tool_elapsed_f = max(0.0, float(self._mono()) - tool_start)
                    tool_elapsed = _to_nonneg_decimal(round(tool_elapsed_f, 3), name='tool_elapsed')
                    allowed_pause = min(
                        tool_elapsed,
                        _MAX_SINGLE_TOOL_DEC,
                        max(Decimal('0'), _MAX_TOTAL_TOOL_DEC - session.total_tool_paused_dec),
                    )
                    session.paused_seconds_dec += allowed_pause
                    session.total_tool_paused_dec += allowed_pause
                    # Exclude ONLY the allowed pause window from future billable wall clock
                    session.last_tick_mono += float(allowed_pause)
                    session.state = 'ACTIVE' if prior_state != 'ENDED' else 'ENDED'
                    session.continuous_silence_dec = Decimal('0')

        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            for block in result.visual_blocks:
                if len(session.linked_official_cards) < _MAX_CARDS_PER_SESSION:
                    session.linked_official_cards.append(dict(block))
            if result.draft_record is not None and len(session.pending_trip_drafts) < _MAX_DRAFTS_PER_SESSION:
                session.pending_trip_drafts.append(dict(result.draft_record))
            if result.spoken_summary:
                cleaned = sanitize_untrusted_transcript_text(result.spoken_summary)
                if cleaned:
                    session.transcript_turns.append(cleaned)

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
    ) -> dict[str, object]:
        """Idempotently catch up un-reported wall-clock time, settle wallet, and return Summary Card."""
        raw_reason = end_reason.strip() if type(end_reason) is str else ''
        clean_reason = raw_reason if raw_reason in ALLOWED_CLIENT_END_REASONS else 'user_hangup'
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
                'wallet_settlement': {
                    'debited_seconds': debit_res.debited_seconds,
                    'from_free_seconds': debit_res.from_free_seconds,
                    'from_pass_seconds': debit_res.from_pass_seconds,
                    'from_topup_seconds': debit_res.from_topup_seconds,
                    'remaining_total_seconds': debit_res.remaining_total_seconds,
                    'idempotent_replay': debit_res.idempotent_replay,
                },
                'summary_card': summary_card,
                'raw_audio_stored': False,
            }
