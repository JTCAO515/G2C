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
  - Anti-burn-seconds & micro-USD circuit breakers:
      * 30s continuous silence -> ``STANDBY_HALF_PRICE`` (exact 50% micro-USD & wallet rate)
      * 60s continuous inactivity -> server + client dual-insurance auto-hangup
      * Tool wait / network reconnect -> billing clock & silence timer strictly paused (0 burn)
      * Single-session micro-USD hard cap + global daily budget breaker + VoiceWalletPort check
        STRICTLY BEFORE any paid upstream token minting!
      * SOS static emergency card NEVER blocked by zero balance, zero budget, or disabled gate.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import logging
import math
import secrets
import threading
import time
from typing import Any, Callable, Literal, Mapping, Protocol, Sequence

from .call_lio_audio_context import (
    CallLioAudioGuideContext,
    build_audio_guide_session_context,
    build_call_summary_card,
)
from .call_lio_config import (
    CALL_LIO_AUTO_HANGUP_SECONDS,
    CALL_LIO_BCP47_BY_LOCALE,
    CALL_LIO_DEFAULT_MAX_SESSION_SECONDS,
    CALL_LIO_MAX_CONCURRENT_PER_ACCOUNT,
    CALL_LIO_NOISE_HINT_DB_THRESHOLD,
    CALL_LIO_NOISE_HINT_DURATION_SECONDS,
    CALL_LIO_NOTICES_I18N,
    CALL_LIO_STANDBY_SILENCE_SECONDS,
    CALL_LIO_TRACK_LABELS_I18N,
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
    redact_call_lio_pii,
    require_call_lio_enabled,
    resolve_call_lio_session_cap_micro_usd,
    resolve_call_lio_token_ttl_seconds,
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
    assert_provider_allowed,
    build_gemini_live_interaction_urls,
    build_voice_lens_aigc_provenance,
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
    'tool_wait_start',
    'tool_wait_end',
    'reconnect_start',
    'reconnect_end',
]
SUPPORTED_HEARTBEAT_EVENTS: frozenset[str] = frozenset((
    'speech_active',
    'silence',
    'tool_wait_start',
    'tool_wait_end',
    'reconnect_start',
    'reconnect_end',
))

_STANDBY_DEC = Decimal(str(int(CALL_LIO_STANDBY_SILENCE_SECONDS)))
_HANGUP_DEC = Decimal(str(int(CALL_LIO_AUTO_HANGUP_SECONDS)))
_NOISE_DUR_DEC = Decimal(str(int(CALL_LIO_NOISE_HINT_DURATION_SECONDS)))
_MAX_HEARTBEAT_DELTA_SECONDS = Decimal('120')


class CallLioSessionNotFoundError(LookupError):
    """Raised when a session ID does not exist or does not belong to the authenticated account."""


class CallLioConcurrencyError(RuntimeError):
    """Raised when an account already has an active Call Lio session."""


class CallLioStateError(ValueError):
    """Raised on invalid heartbeat events or operations against an ended session."""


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
    started_at_mono: float
    last_tick_mono: float
    started_at_utc: datetime
    state: CallLioSessionState = 'ACTIVE'
    audio_guide_context: CallLioAudioGuideContext | None = None
    active_seconds_dec: Decimal = Decimal('0')
    standby_seconds_dec: Decimal = Decimal('0')
    paused_seconds_dec: Decimal = Decimal('0')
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
    transcript_turns: list[str] = field(default_factory=list)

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
    def billable_wallet_seconds(self) -> int:
        return compute_billable_wallet_seconds(
            active_seconds=self.active_seconds_int,
            standby_seconds=self.standby_seconds_int,
        )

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
    """Thread-safe full-duplex Call Lio control-plane gateway & anti-burn-seconds state machine."""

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
        self._lock = threading.Lock()
        self._sessions: dict[str, CallLioSession] = {}
        self._active_by_account: dict[str, str] = {}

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
    def _assert_no_raw_key_leak(ticket: MintedDirectMediaTicket, lease: KeyLease) -> None:
        tok = (ticket.ephemeral_token or '').strip()
        if not tok:
            raise CallLioComplianceError('empty_ephemeral_token_rejected')
        if lease.api_key in tok or tok == lease.api_key:
            raise CallLioComplianceError('raw_api_key_leak_blocked')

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
    ) -> dict[str, object]:
        loc = normalize_voice_lens_locale(locale)
        notice_key = code if code in CALL_LIO_NOTICES_I18N else 'cloud_unavailable_fallback'
        return {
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
        # Strict regional isolation sanity check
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
                self._assert_no_raw_key_leak(ticket, lease)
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
        # ADR-0020 strict isolation: cn_mainland NEVER falls back to overseas Gemini Live!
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
                self._assert_no_raw_key_leak(ticket, lease)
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
        """Validate gate -> budget -> wallet -> concurrency BEFORE minting any paid upstream token."""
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

        # Gate 1: Micro-USD budget circuit breaker MUST pass BEFORE any paid upstream token minting!
        session_cap = (
            self._explicit_session_cap
            if self._explicit_session_cap is not None
            else resolve_call_lio_session_cap_micro_usd(env_src)
        )
        scope_hash = self.budget.scope_hash(clean_account)
        budget_gate = self.budget.check_voice_session_allowed(
            scope=scope_hash,
            tier=tier,
            scope_is_hashed=True,
        )
        if not budget_gate.allowed or session_cap <= 0:
            return self._build_track3_fallback_response(
                locale=loc,
                code='budget_breaker_fallback',
                status_code=budget_gate.status_code if not budget_gate.allowed else 503,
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

        # Gate 3: Concurrency check (max 1 active Call Lio session per account)
        with self._lock:
            existing_id = self._active_by_account.get(clean_account)
            if existing_id is not None:
                existing = self._sessions.get(existing_id)
                if existing is not None and existing.state != 'ENDED':
                    raise CallLioConcurrencyError('active_call_lio_session_exists')
                self._active_by_account.pop(clean_account, None)
            # Reserve concurrency slot before minting to prevent parallel mint race
            placeholder_id = f'clio_{secrets.token_hex(10)}'
            self._active_by_account[clean_account] = placeholder_id

        ttl_seconds = resolve_call_lio_token_ttl_seconds(env_src)
        system_instruction = build_call_lio_system_instruction(locale=loc, audio_guide_context=audio_ctx)
        tool_decls = get_call_lio_tool_declarations()

        lease: KeyLease | None = None
        ticket: MintedDirectMediaTicket | None = None
        track: CallLioTrack = 'track3_offline_ios26'
        model = 'apple-speech-analyzer-ios26'
        gemini_create_payload: dict[str, object] | None = None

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
                    ttl_seconds=ttl_seconds,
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
                    ttl_seconds=ttl_seconds,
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
                    ttl_seconds=ttl_seconds,
                    system_instruction=system_instruction,
                    tools=tool_decls,
                    now_utc=now_utc,
                )
                if minted2 is not None:
                    lease, ticket, gemini_create_payload = minted2
                    track = 'track2_gemini_live_1'
                    model = GEMINI_LIVE_BIDI_MODEL
        except Exception:
            with self._lock:
                if self._active_by_account.get(clean_account) == placeholder_id:
                    self._active_by_account.pop(clean_account, None)
            self._release_lease(lease)
            raise

        if ticket is None or lease is None:
            with self._lock:
                if self._active_by_account.get(clean_account) == placeholder_id:
                    self._active_by_account.pop(clean_account, None)
            return self._build_track3_fallback_response(
                locale=loc,
                code='cloud_unavailable_fallback',
                status_code=503,
                remaining_wallet_seconds=remaining_wallet_sec,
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
            started_at_mono=now_mono,
            last_tick_mono=now_mono,
            started_at_utc=now_utc,
            state='ACTIVE',
            audio_guide_context=audio_ctx,
        )
        with self._lock:
            self._sessions[session.session_id] = session

        _AUDIT.info(
            'CALL_LIO_SESSION_STARTED session_id=%s track=%s region=%s transport=%s locale=%s key_alias=%s key_fp=%s',
            session.session_id,
            track,
            pool_region,
            transport_mode,
            loc,
            lease.alias,
            lease.fingerprint,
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

    def _charge_incremental_budget_locked(self, session: CallLioSession) -> Mapping[str, object]:
        new_total = self._compute_session_micro_usd(session)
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
        )

    def _finalize_session_locked(
        self,
        session: CallLioSession,
        *,
        end_reason: str,
        confirmed_changes: Sequence[Mapping[str, Any]] = (),
        extra_transcript_turns: Sequence[str] = (),
    ) -> tuple[VoiceWalletDebitResult, dict[str, object]]:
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

        # Validate summary card (PII redaction + compliance copy check) BEFORE mutating state or settling wallet!
        candidate_confirmed = list(session.confirmed_changes)
        for item in confirmed_changes:
            if isinstance(item, Mapping):
                candidate_confirmed.append(dict(item))
        candidate_turns = list(session.transcript_turns)
        for turn in extra_transcript_turns:
            if isinstance(turn, str) and turn.strip():
                candidate_turns.append(redact_call_lio_pii(turn))

        preview_summary = build_call_summary_card(
            session_id=session.session_id,
            locale=session.locale,
            duration_seconds=session.total_duration_seconds,
            active_seconds=session.active_seconds_int,
            standby_seconds=session.standby_seconds_int,
            paused_seconds=session.paused_seconds_int,
            track_used=session.track,
            end_reason=end_reason,
            model=session.model,
            confirmed_changes=candidate_confirmed,
            pending_trip_drafts=session.pending_trip_drafts,
            linked_official_cards=session.linked_official_cards,
            transcript_turns=candidate_turns,
            audio_guide_context=session.audio_guide_context,
        )

        session.confirmed_changes = candidate_confirmed
        session.transcript_turns = candidate_turns

        # Ensure final micro-USD charge is synchronized
        self._charge_incremental_budget_locked(session)

        session.state = 'ENDED'
        session.end_reason = end_reason
        if self._active_by_account.get(session.account_id) == session.session_id:
            self._active_by_account.pop(session.account_id, None)
        lease = session.key_lease
        session.key_lease = None
        self._release_lease(lease)

        capped_wallet_sec = min(session.billable_wallet_seconds, session.max_session_seconds)
        settlement = VoiceSessionSettlement(
            call_session_id=session.session_id,
            account_id=session.account_id,
            active_seconds=session.active_seconds_int,
            standby_seconds=session.standby_seconds_int,
            billable_wallet_seconds=capped_wallet_sec,
            track=session.track,
            micro_usd_cost=session.micro_usd_cost,
            end_reason=end_reason,
            settled_at=self._utc(),
        )
        debit_res = self.wallet.settle_call_session(settlement)
        session.settlement_result = debit_res
        session.summary_card = preview_summary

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
            end_reason,
        )
        return debit_res, dict(preview_summary)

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
        delta_seconds: float | int | Decimal | None = None,
        noise_db: float | int | None = None,
        transcript_snippet: str | None = None,
    ) -> dict[str, object]:
        """Advance billing & silence state machine: 30s half-price standby, 60s auto-hangup, tool/reconnect pause."""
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

            now_mono = float(self._mono())
            if delta_seconds is not None:
                elapsed = _to_nonneg_decimal(delta_seconds, name='delta_seconds')
                if elapsed > _MAX_HEARTBEAT_DELTA_SECONDS:
                    raise CallLioStateError('delta_seconds_exceeds_heartbeat_bound')
            else:
                raw_dt = max(0.0, now_mono - session.last_tick_mono)
                elapsed = _to_nonneg_decimal(round(raw_dt, 3), name='elapsed')
            session.last_tick_mono = now_mono

            if isinstance(transcript_snippet, str) and transcript_snippet.strip():
                session.transcript_turns.append(redact_call_lio_pii(transcript_snippet.strip()))

            notices: list[dict[str, object]] = []
            standby_entered = False
            auto_hangup_reason: str | None = None
            loc = session.locale

            # 1. Handle currently paused states (tool wait / network reconnect): ZERO billing, ZERO silence burn!
            if session.state in ('PAUSED_TOOL_WAIT', 'PAUSED_RECONNECTING'):
                session.paused_seconds_dec += elapsed
                if event in ('tool_wait_end', 'reconnect_end', 'speech_active'):
                    session.state = 'ACTIVE'
                    session.continuous_silence_dec = Decimal('0')
                elif event == 'tool_wait_start':
                    session.state = 'PAUSED_TOOL_WAIT'
                elif event == 'reconnect_start':
                    session.state = 'PAUSED_RECONNECTING'
            else:
                # Currently in ACTIVE or STANDBY_HALF_PRICE
                if event == 'tool_wait_start':
                    if session.state == 'STANDBY_HALF_PRICE':
                        session.standby_seconds_dec += elapsed
                    else:
                        session.active_seconds_dec += elapsed
                    session.state = 'PAUSED_TOOL_WAIT'
                elif event == 'reconnect_start':
                    if session.state == 'STANDBY_HALF_PRICE':
                        session.standby_seconds_dec += elapsed
                    else:
                        session.active_seconds_dec += elapsed
                    session.state = 'PAUSED_RECONNECTING'
                elif event in ('tool_wait_end', 'reconnect_end'):
                    # Idempotent resume when already active/standby
                    session.state = 'ACTIVE'
                    session.continuous_silence_dec = Decimal('0')
                elif event == 'speech_active':
                    session.active_seconds_dec += elapsed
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
                    prev_s = session.continuous_silence_dec
                    target_s = prev_s + elapsed
                    # Exact boundary split across 30s standby & 60s hangup (zero over-billing past 60s!)
                    effective_end = min(target_s, _HANGUP_DEC)
                    if prev_s < _STANDBY_DEC:
                        active_part = max(Decimal('0'), min(effective_end, _STANDBY_DEC) - prev_s)
                        session.active_seconds_dec += active_part
                    if effective_end > _STANDBY_DEC:
                        standby_start = max(prev_s, _STANDBY_DEC)
                        standby_part = max(Decimal('0'), effective_end - standby_start)
                        session.standby_seconds_dec += standby_part

                    session.continuous_silence_dec = effective_end
                    if prev_s < _STANDBY_DEC <= effective_end and effective_end < _HANGUP_DEC:
                        session.state = 'STANDBY_HALF_PRICE'
                        standby_entered = True
                        notices.append({
                            'code': 'standby_30s_half_price',
                            'billing_rate_multiplier': 0.5,
                            'message': CALL_LIO_NOTICES_I18N['standby_30s_half_price'][loc],
                        })
                    elif effective_end >= _HANGUP_DEC:
                        auto_hangup_reason = 'inactivity_60s_auto_hangup'
                        notices.append({
                            'code': 'auto_hangup_60s',
                            'message': CALL_LIO_NOTICES_I18N['auto_hangup_60s'][loc],
                        })

            # 2. Sync integer micro-USD budget & enforce hard circuit breakers
            charge_state = self._charge_incremental_budget_locked(session)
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
                elif session.billable_wallet_seconds >= session.max_session_seconds:
                    auto_hangup_reason = 'wallet_or_call_limit_reached'
                    notices.append({
                        'code': 'wallet_insufficient_balance',
                        'message': CALL_LIO_NOTICES_I18N['wallet_insufficient_balance'][loc],
                    })

            summary_card: dict[str, object] | None = None
            debit_res: VoiceWalletDebitResult | None = None
            if auto_hangup_reason is not None:
                debit_res, summary_card = self._finalize_session_locked(
                    session,
                    end_reason=auto_hangup_reason,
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
        """Execute an allowlisted Harness v4 tool while pausing billing clock during tool execution."""
        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            if session.state == 'ENDED':
                raise CallLioStateError('cannot_invoke_tool_on_ended_session')
            prior_state = session.state
            tool_start = float(self._mono())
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
                    tool_elapsed = max(0.0, float(self._mono()) - tool_start)
                    session.paused_seconds_dec += _to_nonneg_decimal(round(tool_elapsed, 3), name='tool_elapsed')
                    session.last_tick_mono += tool_elapsed
                    session.state = 'ACTIVE' if prior_state != 'ENDED' else 'ENDED'
                    session.continuous_silence_dec = Decimal('0')

        with self._lock:
            session = self._get_owned_session_locked(session_id, account_id)
            for block in result.visual_blocks:
                session.linked_official_cards.append(dict(block))
            if result.draft_record is not None:
                session.pending_trip_drafts.append(dict(result.draft_record))
            if result.spoken_summary:
                session.transcript_turns.append(result.spoken_summary)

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
        """Idempotently terminate a session, settle wallet seconds, and return collapsible Summary Card."""
        clean_reason = (end_reason or 'user_hangup').strip()[:64] or 'user_hangup'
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
