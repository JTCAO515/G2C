"""Three-Track Street Realtime Voice Gateway Scheduler for Voice Lens 2.0.

Build 114-C (#2969) core voice gateway components:
  1. ``VoiceRealtimeTicketService``:
     - Issues short-lived (45s), single-use HMAC-SHA256 WS tickets (``g2cvrt1.<b64>.<sig>``).
     - Authenticates WS via ``Sec-WebSocket-Protocol: g2c.voice.v1, g2c-ticket.<ticket>`` ONLY
       (strictly rejects tickets passed in URL query strings).
     - Enforces single-use ``jti`` replay protection (close 4001) and max 1 concurrent WS stream
       per account scope (close 4002).
  2. ``SlidingWindowRollover``:
     - Eliminates O(N^2) multi-turn audio context billing explosion on Qwen Omni Realtime by
       triggering a warm-standby upstream handoff at 8 turns / 180s / 2,800 context tokens.
     - Carries ONLY a PII-sanitized pure-text summary (<= 150 tokens, last 3 turns, ZERO
       historical audio tokens) to keep steady-state cost locked within $0.0038–$0.0056/min.
  3. ``Track2GeminiPolicy``:
     - Locks Track 2 strictly to ``v1beta`` ``BidiGenerateContent`` (``gemini-live-1`` with
       ``thinking_level='MINIMAL'`` for bidirectional mode; ``gemini-4-live-translate`` for
       continuous one-way translation).
     - Drops leading <= 4-byte all-zero 24kHz PCM prefixes, triggers graceful ``audio_stream_end``
       idle closure at 90s (before the 120s hard WS 1008 timeout), and handles ``go_away`` frames.
  4. ``ThreeTrackVoiceScheduler``:
     - Priority routing: Track 1 (Qwen Omni SG) -> instant <50ms arrears/429 key skip -> Track 2
       (Gemini Live v1beta, gated by 25% daily sublimit & 180s continuous cap) -> Track 3
       (``fallback.offline`` -> iOS 26 on-device $0).
     - 12s silence standby auto-pause, per-session $0.06 hard cap (4008), GB 45438-2025 &
       EU AI Act Art. 50(2) AIGC provenance on every session/audio response, zero disk I/O.
"""
from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Callable, Literal, Mapping, Sequence

from .commerce.orders.pii_guard import redact_for_log
from .public_launch_guard import hash_identifier
from .voice_lens_budget import (
    UserTier,
    VoiceLensBudgetGuard,
    VoiceLensLatencyTracker,
    compute_track1_qwen_micro_usd,
    compute_track2_gemini_micro_usd,
)
from .voice_lens_config import (
    AUDIO_UPLINK_BYTES_PER_SECOND,
    GEMINI_IDLE_CLOSE_SECONDS,
    GEMINI_LIVE_API_VERSION,
    GEMINI_LIVE_BIDI_MODEL,
    GEMINI_LIVE_CONTINUOUS_MODEL,
    GEMINI_LIVE_DEFAULT_VOICE,
    GEMINI_LIVE_INTERACTIONS_CREATE_URL,
    GEMINI_LIVE_INTERACTIONS_WS_URL,
    GEMINI_LIVE_WS_URL,
    GEMINI_MAX_CONTINUOUS_SECONDS,
    GEMINI_ZERO_PCM_PREFIX_MAX_BYTES,
    PROVIDER_DASHSCOPE_CN,
    PROVIDER_DASHSCOPE_SG,
    PROVIDER_GEMINI_LIVE,
    QWEN_AUDIO_4_LIVE_MODEL,
    QWEN_OMNI_REALTIME_MODEL,
    ROLLOVER_MAX_CONTEXT_TOKENS,
    ROLLOVER_MAX_SECONDS,
    ROLLOVER_MAX_TURNS,
    ROLLOVER_SEED_SUMMARY_MAX_TOKENS,
    SILENCE_STANDBY_SECONDS,
    SUPPORTED_SCENES,
    SUPPORTED_VAD_MODES,
    SWITCH_VOICE_TICKET_SECRET_B64,
    WS_CLOSE_BUDGET_FALLBACK_TRACK3,
    WS_CLOSE_CONCURRENCY_LIMIT,
    WS_CLOSE_UNAUTHORIZED,
    WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3,
    WS_SUBPROTOCOL,
    WS_TICKET_PREFIX,
    WS_TICKET_SUBPROTOCOL_PREFIX,
    WS_TICKET_TTL_SECONDS,
    assert_provider_allowed,
    build_interpreter_system_instruction,
    build_voice_lens_aigc_provenance,
    require_voice_realtime_enabled,
)
from .voice_lens_i18n import (
    FALLBACK_NOTICES_I18N,
    TRACK_LABELS_I18N,
    normalize_voice_lens_locale,
)
from .voice_lens_key_pool import (
    KeyLease,
    KeyPoolExhaustedError,
    PoolRegion,
    ProviderKeyPool,
)

AssignedTrack = Literal['track1_qwen', 'track2_gemini', 'track3_on_device']
MIN_TICKET_SECRET_BYTES = 32
MAX_TRACKED_JTIS = 20_000


class VoiceTicketError(ValueError):
    """Raised when a realtime WS ticket is missing, invalid, expired, tampered, or replayed."""


class VoiceTicketNotConfiguredError(RuntimeError):
    """Raised fail-closed when the WS ticket HMAC secret is missing or < 32 bytes."""


class VoiceConcurrencyError(RuntimeError):
    """Raised when a scope already has an active realtime WS stream (limit = 1)."""


_WEAK_SECRET_MARKERS = (
    b'changeme',
    b'placeholder',
    b'example',
    b'default',
    b'password',
    b'secret_key',
    b'test_secret',
)


def _assert_strong_ticket_secret(secret: bytes) -> bytes:
    if type(secret) is not bytes or len(secret) < MIN_TICKET_SECRET_BYTES:
        raise VoiceTicketNotConfiguredError('voice ticket secret_key must be >= 32 bytes')
    if len(set(secret)) < 8:
        raise VoiceTicketNotConfiguredError('voice ticket secret_key has insufficient entropy')
    lower = secret.lower()
    if any(marker in lower for marker in _WEAK_SECRET_MARKERS):
        raise VoiceTicketNotConfiguredError('voice ticket secret_key must not use placeholder text')
    return secret


def resolve_voice_ticket_secret(
    secret_key: bytes | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> bytes:
    if secret_key is not None:
        return _assert_strong_ticket_secret(secret_key)
    source = os.environ if env is None else env
    raw_b64 = (source.get(SWITCH_VOICE_TICKET_SECRET_B64) or '').strip()
    if not raw_b64:
        raise VoiceTicketNotConfiguredError(f'missing {SWITCH_VOICE_TICKET_SECRET_B64}')
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except ValueError as exc:
        raise VoiceTicketNotConfiguredError('invalid base64 ticket secret') from exc
    return _assert_strong_ticket_secret(decoded)


def extract_ticket_from_subprotocols(subprotocols: Sequence[str]) -> tuple[str | None, str | None]:
    """Extract ``(selected_subprotocol, ticket)`` strictly from ``Sec-WebSocket-Protocol`` tokens."""
    selected: str | None = None
    ticket: str | None = None
    for raw in subprotocols:
        tok = (raw or '').strip()
        if tok == WS_SUBPROTOCOL:
            selected = WS_SUBPROTOCOL
        elif tok.startswith(WS_TICKET_SUBPROTOCOL_PREFIX):
            candidate = tok[len(WS_TICKET_SUBPROTOCOL_PREFIX):].strip()
            if candidate:
                ticket = candidate
    return selected, ticket


@dataclass(frozen=True)
class IssuedVoiceTicket:
    ticket: str
    ws_url: str
    ttl_seconds: int
    expires_at: datetime
    jti: str
    assigned_track: AssignedTrack
    remaining_daily_seconds: int
    session_cap_micro_usd: int
    text_only_economy_mode: bool

    def to_public_dict(self) -> dict[str, object]:
        return {
            'ws_url': self.ws_url,
            'ticket': self.ticket,
            'ttl_seconds': self.ttl_seconds,
            'expires_at': self.expires_at.isoformat(),
            'single_use': True,
            'assigned_track': self.assigned_track,
            'remaining_daily_seconds': self.remaining_daily_seconds,
            'session_cap_micro_usd': self.session_cap_micro_usd,
            'text_only_economy_mode': self.text_only_economy_mode,
            'fallback_policy': 'track3_on_device',
            'websocket_subprotocol': WS_SUBPROTOCOL,
        }


@dataclass(frozen=True)
class VerifiedVoiceTicketClaims:
    scope_hash: str
    jti: str
    exp: int
    me_lang: str
    other_lang: str
    scene: str
    vad_mode: str
    assigned_track: AssignedTrack
    tier: UserTier
    pool_region: PoolRegion = 'overseas'


class VoiceRealtimeTicketService:
    """Single-use 45s HMAC-SHA256 WS ticket issuer & verifier with per-scope concurrency guard."""

    def __init__(
        self,
        *,
        secret_key: bytes | None = None,
        env: Mapping[str, str] | None = None,
        ws_url: str = 'wss://api.go2china.space/v1/voice/realtime',
        max_concurrent_per_scope: int = 1,
        max_tracked_jtis: int = MAX_TRACKED_JTIS,
        clock: Callable[[], float] = time.time,
        hash_salt: str = 'voice-lens-2',
    ) -> None:
        self._explicit_secret = secret_key
        self._env = env
        self._ws_url = ws_url
        self._max_concurrent = max(1, int(max_concurrent_per_scope))
        self._max_tracked_jtis = max(1, int(max_tracked_jtis))
        self._clock = clock
        self._hash_salt = hash_salt
        self._lock = threading.Lock()
        self._consumed_jtis: dict[str, int] = {}
        self._active_streams: dict[str, int] = {}

    def _secret(self) -> bytes:
        return resolve_voice_ticket_secret(self._explicit_secret, env=self._env)

    def _prune_expired_jtis_locked(self, now_int: int) -> None:
        if len(self._consumed_jtis) < self._max_tracked_jtis:
            return
        for jti in [k for k, exp in self._consumed_jtis.items() if exp <= now_int]:
            self._consumed_jtis.pop(jti, None)

    def issue(
        self,
        *,
        scope: str,
        me_lang: str,
        other_lang: str,
        scene: str,
        vad_mode: str,
        assigned_track: AssignedTrack,
        tier: UserTier,
        remaining_daily_seconds: int,
        session_cap_micro_usd: int,
        text_only_economy_mode: bool = False,
        ttl_seconds: int = WS_TICKET_TTL_SECONDS,
        pool_region: PoolRegion = 'overseas',
        scope_is_hashed: bool = False,
    ) -> IssuedVoiceTicket:
        secret = self._secret()
        if scene not in SUPPORTED_SCENES:
            raise ValueError('unsupported scene')
        if vad_mode not in SUPPORTED_VAD_MODES:
            raise ValueError('unsupported vad_mode')
        if pool_region not in ('overseas', 'cn_mainland'):
            raise ValueError('unsupported pool_region')
        if not (15 <= ttl_seconds <= 60):
            raise ValueError('ttl_seconds must be in [15, 60]')

        norm_me = normalize_voice_lens_locale(me_lang)
        norm_other = normalize_voice_lens_locale(other_lang)
        scope_hash = scope.strip() if scope_is_hashed else hash_identifier(scope, salt=self._hash_salt)
        now_ts = int(self._clock())
        exp = now_ts + ttl_seconds
        jti = secrets.token_hex(12)
        claims = {
            'p': 'voice_realtime_v1',
            'sh': scope_hash,
            'j': jti,
            'i': now_ts,
            'e': exp,
            'ml': norm_me,
            'ol': norm_other,
            'sc': scene,
            'vm': vad_mode,
            'tr': assigned_track,
            'ti': tier,
            'pr': pool_region,
        }
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(claims, separators=(',', ':'), sort_keys=True).encode('utf-8')
        ).decode('ascii').rstrip('=')
        sig = hmac.new(secret, payload_b64.encode('ascii'), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode('ascii').rstrip('=')
        ticket = f'{WS_TICKET_PREFIX}{payload_b64}.{sig_b64}'
        return IssuedVoiceTicket(
            ticket=ticket,
            ws_url=self._ws_url,
            ttl_seconds=ttl_seconds,
            expires_at=datetime.fromtimestamp(exp, tz=timezone.utc),
            jti=jti,
            assigned_track=assigned_track,
            remaining_daily_seconds=remaining_daily_seconds,
            session_cap_micro_usd=session_cap_micro_usd,
            text_only_economy_mode=text_only_economy_mode,
        )

    def verify_and_consume(self, ticket: str) -> VerifiedVoiceTicketClaims:
        secret = self._secret()
        clean = (ticket or '').strip()
        if not clean.startswith(WS_TICKET_PREFIX):
            raise VoiceTicketError('invalid ticket prefix')
        rest = clean[len(WS_TICKET_PREFIX):]
        if rest.count('.') != 1:
            raise VoiceTicketError('malformed ticket')
        payload_b64, sig_b64 = rest.split('.', 1)
        try:
            payload_ascii = payload_b64.encode('ascii')
            sig_b64.encode('ascii')
        except UnicodeEncodeError as exc:
            raise VoiceTicketError('non-ascii ticket rejected') from exc
        expected = hmac.new(secret, payload_ascii, hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected).decode('ascii').rstrip('=')
        if not hmac.compare_digest(expected_b64, sig_b64):
            raise VoiceTicketError('ticket signature mismatch')
        padded = payload_b64 + '=' * (-len(payload_b64) % 4)
        try:
            claims = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        except (ValueError, UnicodeDecodeError, UnicodeEncodeError) as exc:
            raise VoiceTicketError('ticket payload unreadable') from exc
        if type(claims) is not dict or claims.get('p') != 'voice_realtime_v1':
            raise VoiceTicketError('ticket purpose mismatch')

        now_int = int(self._clock())
        exp = claims.get('e')
        jti = str(claims.get('j') or '')
        scope_hash = str(claims.get('sh') or '')
        pool_region = claims.get('pr')
        if not jti or not scope_hash or type(exp) is not int or pool_region not in ('overseas', 'cn_mainland'):
            raise VoiceTicketError('ticket claims incomplete')
        if now_int >= exp:
            raise VoiceTicketError('ticket expired')

        with self._lock:
            self._prune_expired_jtis_locked(now_int)
            if jti in self._consumed_jtis:
                raise VoiceTicketError('ticket jti replayed')
            # Fail-closed: never evict unexpired JTIs when replay store is saturated
            if len(self._consumed_jtis) >= self._max_tracked_jtis:
                raise VoiceTicketError('ticket replay store capacity reached')
            self._consumed_jtis[jti] = exp

        return VerifiedVoiceTicketClaims(
            scope_hash=scope_hash,
            jti=jti,
            exp=exp,
            me_lang=str(claims['ml']),
            other_lang=str(claims['ol']),
            scene=str(claims['sc']),
            vad_mode=str(claims['vm']),
            assigned_track=claims['tr'],
            tier='paid' if claims.get('ti') == 'paid' else 'free',
            pool_region=pool_region,
        )

    def acquire_stream_slot(self, scope_hash: str) -> None:
        with self._lock:
            current = self._active_streams.get(scope_hash, 0)
            if current >= self._max_concurrent:
                raise VoiceConcurrencyError('concurrent voice stream limit exceeded')
            self._active_streams[scope_hash] = current + 1

    def release_stream_slot(self, scope_hash: str) -> None:
        with self._lock:
            current = self._active_streams.get(scope_hash, 0)
            if current <= 1:
                self._active_streams.pop(scope_hash, None)
            else:
                self._active_streams[scope_hash] = current - 1


# ---------------------------------------------------------------------------
# SlidingWindowRollover (O(N^2) -> O(N) Cost Lock on Track 1 Qwen Omni)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TurnSummaryEntry:
    source_text: str
    translated_text: str


@dataclass
class SlidingWindowRollover:
    """Tracks turns, elapsed seconds, and context tokens to trigger warm-standby rollover."""

    max_turns: int = ROLLOVER_MAX_TURNS
    max_seconds: float = ROLLOVER_MAX_SECONDS
    max_context_tokens: int = ROLLOVER_MAX_CONTEXT_TOKENS
    max_summary_tokens: int = ROLLOVER_SEED_SUMMARY_MAX_TOKENS
    window_started_at: float = 0.0
    turns_in_window: int = 0
    context_tokens_in_window: int = 0
    rollover_count: int = 0
    _recent_turns: deque[TurnSummaryEntry] = field(default_factory=lambda: deque(maxlen=3))

    def record_turn(
        self,
        *,
        source_text: str,
        translated_text: str,
        context_tokens_delta: int,
        now: float,
    ) -> bool:
        """Record a completed turn; return True if warm rollover should execute on this idle boundary."""
        if self.window_started_at <= 0.0:
            self.window_started_at = now
        self.turns_in_window += 1
        self.context_tokens_in_window += max(0, int(context_tokens_delta))
        clean_src = str(redact_for_log(source_text)).strip()[:160]
        clean_dst = str(redact_for_log(translated_text)).strip()[:160]
        self._recent_turns.append(TurnSummaryEntry(source_text=clean_src, translated_text=clean_dst))
        return self.should_rollover(now=now)

    def should_rollover(self, *, now: float) -> bool:
        elapsed = (now - self.window_started_at) if self.window_started_at > 0 else 0.0
        return (
            self.turns_in_window >= self.max_turns
            or elapsed >= self.max_seconds
            or self.context_tokens_in_window >= self.max_context_tokens
        )

    def build_seed_summary(self) -> str:
        """Build a <=150-token PII-redacted pure-text handoff summary (zero historical audio)."""
        lines = [f'{t.source_text} => {t.translated_text}' for t in self._recent_turns]
        joined = ' | '.join(lines)
        # Conservative 1 token ~ 3 chars bound so summary strictly stays <= 150 tokens
        char_cap = self.max_summary_tokens * 3
        if len(joined) > char_cap:
            joined = joined[-char_cap:]
        return joined

    def commit_rollover(self, *, now: float) -> str:
        summary = self.build_seed_summary()
        self.rollover_count += 1
        self.turns_in_window = 0
        self.context_tokens_in_window = 0
        self.window_started_at = now
        return summary


# ---------------------------------------------------------------------------
# Track 2 Gemini Live v1beta Strict Protocol Policy
# ---------------------------------------------------------------------------

_LIVE_INTERACTIONS_THINKING_LEVELS: frozenset[str] = frozenset(('minimal', 'low', 'medium', 'high'))
_BCP47_BY_LOCALE: Mapping[str, str] = {
    'zh': 'zh-CN',
    'en': 'en-US',
    'fr': 'fr-FR',
    'ja': 'ja-JP',
    'ru': 'ru-RU',
    'es': 'es-ES',
    'ko': 'ko-KR',
    'de': 'de-DE',
}


class Track2GeminiPolicy:
    """Enforces Gemini Live v1beta wire safety (BidiGenerateContent & Live Interactions WebRTC)."""

    @staticmethod
    def build_live_interactions_create_payload(
        *,
        locale: str,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]] = (),
        thinking_level: str = 'low',
        voice: str = GEMINI_LIVE_DEFAULT_VOICE,
    ) -> dict[str, object]:
        """Build ``POST /v1beta/interactions`` payload for ``gemini-live-1`` direct WebRTC."""
        assert_provider_allowed(
            PROVIDER_GEMINI_LIVE,
            model=GEMINI_LIVE_BIDI_MODEL,
            host='generativelanguage.googleapis.com',
        )
        if type(thinking_level) is not str or thinking_level not in _LIVE_INTERACTIONS_THINKING_LEVELS:
            raise ValueError('Live Interactions thinking_level must be lowercase minimal|low|medium|high')
        if type(voice) is not str or not voice.strip() or len(voice.strip()) > 64:
            raise ValueError('invalid voice name')
        norm_loc = normalize_voice_lens_locale(locale)
        bcp47 = _BCP47_BY_LOCALE[norm_loc]
        return {
            'api_version': GEMINI_LIVE_API_VERSION,
            'endpoint': GEMINI_LIVE_INTERACTIONS_CREATE_URL,
            'ws_url': GEMINI_LIVE_INTERACTIONS_WS_URL,
            'model': GEMINI_LIVE_BIDI_MODEL,
            'store': False,
            'system_instruction': system_instruction,
            'tools': [dict(tool) for tool in tools],
            'generation_config': {
                'thinking_level': thinking_level,
                # Live Interactions requires speech_config as an array (never a flat object)
                'speech_config': [{'voice': voice.strip(), 'language': bcp47}],
            },
        }

    @staticmethod
    def build_auth_token_request_payload(
        *,
        ttl_seconds: int = 300,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Build ``POST /v1beta/interactions/{id}/auth_tokens`` payload with short ephemeral TTL."""
        if type(ttl_seconds) is not int or not (60 <= ttl_seconds <= 1_800):
            raise ValueError('auth_token ttl_seconds must be an int in [60, 1800]')
        base_now = datetime.now(timezone.utc) if now is None else now.astimezone(timezone.utc)
        expire_at = base_now + timedelta(seconds=ttl_seconds)
        return {
            'api_version': GEMINI_LIVE_API_VERSION,
            'expire_time': expire_at.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ttl_seconds': ttl_seconds,
        }

    @staticmethod
    def build_setup_payload(
        *,
        me_lang: str,
        other_lang: str,
        scene: str,
        continuous_one_way: bool = False,
        target_bcp47: str | None = None,
        rollover_summary: str | None = None,
    ) -> dict[str, object]:
        model = GEMINI_LIVE_CONTINUOUS_MODEL if continuous_one_way else GEMINI_LIVE_BIDI_MODEL
        assert_provider_allowed(PROVIDER_GEMINI_LIVE, model=model, host='generativelanguage.googleapis.com')
        config: dict[str, object] = {
            'response_modalities': ['AUDIO'],
            'input_audio_transcription': {},
            'output_audio_transcription': {},
        }
        if continuous_one_way:
            config['translation_config'] = {
                'target_language_code': target_bcp47 or other_lang,
                'echo_target_language': False,
            }
        else:
            config['thinking_config'] = {'thinking_level': 'MINIMAL'}
            config['system_instruction'] = build_interpreter_system_instruction(
                me_lang=me_lang,
                other_lang=other_lang,
                scene=scene,
                rollover_summary=rollover_summary,
            )
        return {
            'api_version': GEMINI_LIVE_API_VERSION,
            'ws_url': GEMINI_LIVE_WS_URL,
            'model': f'models/{model}',
            'generation_config': config,
        }

    @staticmethod
    def filter_leading_pcm_chunk(pcm_bytes: bytes, *, is_first_chunk: bool) -> bytes:
        """Drop leading <=4-byte all-zero 24kHz PCM prefixes to prevent pop artifacts & TTFA skew."""
        if (
            is_first_chunk
            and 0 < len(pcm_bytes) <= GEMINI_ZERO_PCM_PREFIX_MAX_BYTES
            and all(b == 0 for b in pcm_bytes)
        ):
            return b''
        return pcm_bytes

    @staticmethod
    def should_close_idle(idle_seconds: float) -> bool:
        return idle_seconds >= GEMINI_IDLE_CLOSE_SECONDS

    @staticmethod
    def should_probe_track1_recovery(continuous_track2_seconds: float) -> bool:
        return continuous_track2_seconds >= GEMINI_MAX_CONTINUOUS_SECONDS


# ---------------------------------------------------------------------------
# Three-Track Realtime Voice Session & Scheduler
# ---------------------------------------------------------------------------

@dataclass
class ActiveVoiceSession:
    session_id: str
    scope: str
    scope_hash: str
    tier: UserTier
    me_lang: str
    other_lang: str
    scene: str
    vad_mode: str
    pool_region: PoolRegion
    active_track: AssignedTrack
    key_lease: KeyLease | None
    text_only_economy_mode: bool
    started_at: float
    last_audio_at: float
    track2_started_at: float | None = None
    in_standby: bool = False
    session_spent_micro_usd: int = 0
    total_uplink_bytes: int = 0
    unbilled_speech_bytes: int = 0
    closed: bool = False
    close_code: int | None = None
    rollover: SlidingWindowRollover = field(default_factory=SlidingWindowRollover)

    def current_model(self) -> str:
        if self.active_track == 'track1_qwen':
            return QWEN_OMNI_REALTIME_MODEL
        if self.active_track == 'track2_gemini':
            return GEMINI_LIVE_BIDI_MODEL
        return 'apple-speech-analyzer-ios26'

    def build_qwen_live_session_update(
        self,
        *,
        system_instruction: str,
        tools: Sequence[Mapping[str, object]] = (),
        standby_after_seconds: int = 30,
        auto_hangup_seconds: int = 60,
    ) -> dict[str, object]:
        """Build DashScope ``qwen-audio-4-live`` (``/api-ws/v1/live``) session configuration frame."""
        assert_provider_allowed(
            PROVIDER_DASHSCOPE_CN if self.pool_region == 'cn_mainland' else PROVIDER_DASHSCOPE_SG,
            model=QWEN_AUDIO_4_LIVE_MODEL,
        )
        turn_detection = (
            {'type': 'semantic_vad', 'eagerness': 'medium', 'interrupt_response': True}
            if self.vad_mode == 'semantic_vad'
            else None
        )
        return {
            'type': 'session.update',
            'session': {
                'model': QWEN_AUDIO_4_LIVE_MODEL,
                'modalities': ['text', 'audio'],
                'input_audio_format': 'pcm16',
                'output_audio_format': 'pcm24',
                'turn_detection': turn_detection,
                'standby_mode': {
                    'enabled': True,
                    'silence_threshold_seconds': int(standby_after_seconds),
                    'billing_rate_multiplier': 0.5,
                },
                'auto_hangup_seconds': int(auto_hangup_seconds),
                'instructions': system_instruction,
                'tools': [dict(t) for t in tools],
            },
        }

    def build_qwen_session_update(self, *, rollover_summary: str | None = None) -> dict[str, object]:
        modalities = ['text'] if self.text_only_economy_mode else ['text', 'audio']
        turn_detection = (
            {'type': 'semantic_vad', 'eagerness': 'medium', 'interrupt_response': True}
            if self.vad_mode == 'semantic_vad'
            else None
        )
        return {
            'type': 'session.update',
            'session': {
                'model': QWEN_OMNI_REALTIME_MODEL,
                'modalities': modalities,
                'input_audio_format': 'pcm16',
                'output_audio_format': 'pcm24',
                'turn_detection': turn_detection,
                'instructions': build_interpreter_system_instruction(
                    me_lang=self.me_lang,
                    other_lang=self.other_lang,
                    scene=self.scene,
                    rollover_summary=rollover_summary,
                ),
            },
        }


class ThreeTrackVoiceScheduler:
    """Orchestrates Track 1 (Qwen) -> instant key skip -> Track 2 (Gemini) -> Track 3 (iOS $0)."""

    def __init__(
        self,
        *,
        track1_overseas_pool: ProviderKeyPool | None = None,
        track1_cn_pool: ProviderKeyPool | None = None,
        track2_gemini_pool: ProviderKeyPool | None = None,
        budget_guard: VoiceLensBudgetGuard | None = None,
        ticket_service: VoiceRealtimeTicketService | None = None,
        latency_tracker: VoiceLensLatencyTracker | None = None,
        clock: Callable[[], float] = time.monotonic,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._track1_overseas = track1_overseas_pool
        self._track1_cn = track1_cn_pool
        self._track2_gemini = track2_gemini_pool
        self.budget = budget_guard if budget_guard is not None else VoiceLensBudgetGuard()
        self.tickets = ticket_service
        self.latency = latency_tracker if latency_tracker is not None else VoiceLensLatencyTracker()
        self._clock = clock
        self._env = env

    def _pool_for_track1(self, pool_region: PoolRegion) -> ProviderKeyPool | None:
        return self._track1_cn if pool_region == 'cn_mainland' else self._track1_overseas

    def select_initial_track(
        self,
        *,
        pool_region: PoolRegion = 'overseas',
        client_track_hint: str = 'auto',
        track2_allowed: bool = True,
    ) -> AssignedTrack:
        """Select Track 1 -> Track 2 (overseas only!) -> Track 3 ($0 on-device) deterministically."""
        t1_pool = self._pool_for_track1(pool_region)
        if pool_region == 'cn_mainland':
            # ADR-0020 §1: Mainland compliance track NEVER crosses over to overseas Track 2!
            if t1_pool is not None and t1_pool.has_available_slot():
                return 'track1_qwen'
            return 'track3_on_device'

        if client_track_hint == 'track2_gemini':
            if track2_allowed and self._track2_gemini is not None and self._track2_gemini.has_available_slot():
                return 'track2_gemini'

        if t1_pool is not None and t1_pool.has_available_slot():
            return 'track1_qwen'

        if track2_allowed and self._track2_gemini is not None and self._track2_gemini.has_available_slot():
            return 'track2_gemini'

        return 'track3_on_device'

    def issue_ticket_or_fallback(
        self,
        *,
        scope: str,
        me_lang: str,
        other_lang: str,
        scene: str = 'street',
        vad_mode: str = 'semantic_vad',
        client_track_hint: str = 'auto',
        tier: UserTier = 'free',
        pool_region: PoolRegion = 'overseas',
        env_override: Mapping[str, str] | None = None,
    ) -> dict[str, object]:
        """Issue a single-use 45s ticket or return an explicit Track 3 ($0) fallback payload."""
        env_src = env_override if env_override is not None else self._env
        require_voice_realtime_enabled(env_src)
        loc = normalize_voice_lens_locale(me_lang)

        gate = self.budget.check_voice_ticket_allowed(scope=scope, tier=tier)
        if not gate.allowed:
            notice_key = gate.code if gate.code in FALLBACK_NOTICES_I18N else 'service_budget_paused'
            return {
                'ok': False,
                'status_code': gate.status_code,
                'code': gate.code,
                'fallback': 'track3_on_device',
                'notice': FALLBACK_NOTICES_I18N[notice_key][loc],
                'retry_after_seconds': gate.retry_after_seconds,
            }

        assigned = self.select_initial_track(
            pool_region=pool_region,
            client_track_hint=client_track_hint,
            track2_allowed=gate.track2_allowed,
        )
        if assigned == 'track3_on_device':
            return {
                'ok': False,
                'status_code': 503,
                'code': 'cloud_capacity',
                'fallback': 'track3_on_device',
                'notice': FALLBACK_NOTICES_I18N['cloud_capacity'][loc],
                'retry_after_seconds': 15,
            }

        if self.tickets is None:
            raise VoiceTicketNotConfiguredError('ticket_service is required to issue WS tickets')

        canonical_scope_hash = self.budget.scope_hash(scope)
        issued = self.tickets.issue(
            scope=canonical_scope_hash,
            me_lang=me_lang,
            other_lang=other_lang,
            scene=scene,
            vad_mode=vad_mode,
            assigned_track=assigned,
            tier=tier,
            remaining_daily_seconds=gate.remaining_daily_seconds,
            session_cap_micro_usd=self.budget.config.per_session_cap_micro_usd,
            text_only_economy_mode=gate.text_only_economy_mode,
            pool_region=pool_region,
            scope_is_hashed=True,
        )
        payload = issued.to_public_dict()
        payload['track_label'] = TRACK_LABELS_I18N[assigned][loc]
        payload['aigc_provenance'] = build_voice_lens_aigc_provenance(
            content_id=issued.jti,
            model=QWEN_OMNI_REALTIME_MODEL if assigned == 'track1_qwen' else GEMINI_LIVE_BIDI_MODEL,
        )
        return {'ok': True, 'status_code': 200, 'data': payload}

    def _acquire_for_track(
        self,
        track: AssignedTrack,
        *,
        pool_region: PoolRegion,
        exclude_aliases: frozenset[str] = frozenset(),
    ) -> KeyLease:
        if track == 'track1_qwen':
            pool = self._pool_for_track1(pool_region)
        elif track == 'track2_gemini':
            if pool_region == 'cn_mainland':
                raise KeyPoolExhaustedError('cn_mainland_cannot_use_track2')
            pool = self._track2_gemini
        else:
            raise KeyPoolExhaustedError('track3_has_no_cloud_key')
        if pool is None:
            raise KeyPoolExhaustedError(f'pool_unconfigured:{track}')
        return pool.acquire(exclude_aliases=exclude_aliases)

    def _release_lease(self, lease: KeyLease | None) -> None:
        if lease is None:
            return
        if lease.provider == PROVIDER_DASHSCOPE_SG and self._track1_overseas is not None:
            self._track1_overseas.release(lease.alias)
        elif lease.provider == PROVIDER_DASHSCOPE_CN and self._track1_cn is not None:
            self._track1_cn.release(lease.alias)
        elif lease.provider == PROVIDER_GEMINI_LIVE and self._track2_gemini is not None:
            self._track2_gemini.release(lease.alias)

    def open_session(
        self,
        *,
        scope: str,
        claims: VerifiedVoiceTicketClaims,
        pool_region: PoolRegion | None = None,
        scope_is_hashed: bool = False,
    ) -> tuple[ActiveVoiceSession, dict[str, object]]:
        """Open a live gateway session, honoring signed pool_region & unified scope_hash without double RPM."""
        now = float(self._clock())
        effective_region: PoolRegion = claims.pool_region if pool_region is None else pool_region
        if effective_region != claims.pool_region:
            raise ValueError('session pool_region mismatch with signed ticket claims')
        resolved_scope_hash = (
            claims.scope_hash
            if scope_is_hashed or scope == claims.scope_hash
            else self.budget.scope_hash(scope)
        )
        if resolved_scope_hash != claims.scope_hash:
            raise ValueError('session scope mismatch with signed ticket claims')
        gate = self.budget.check_voice_session_allowed(
            scope=resolved_scope_hash,
            tier=claims.tier,
            scope_is_hashed=True,
        )
        track = claims.assigned_track
        if effective_region == 'cn_mainland' and track == 'track2_gemini':
            track = 'track3_on_device'
        lease: KeyLease | None = None

        if gate.allowed:
            try:
                lease = self._acquire_for_track(track, pool_region=effective_region)
            except KeyPoolExhaustedError:
                if track == 'track1_qwen' and effective_region == 'overseas' and gate.track2_allowed:
                    try:
                        lease = self._acquire_for_track('track2_gemini', pool_region='overseas')
                        track = 'track2_gemini'
                    except KeyPoolExhaustedError:
                        track = 'track3_on_device'
                else:
                    track = 'track3_on_device'
        else:
            track = 'track3_on_device'

        session = ActiveVoiceSession(
            session_id=f'vls_{secrets.token_hex(8)}',
            scope=resolved_scope_hash,
            scope_hash=resolved_scope_hash,
            tier=claims.tier,
            me_lang=claims.me_lang,
            other_lang=claims.other_lang,
            scene=claims.scene,
            vad_mode=claims.vad_mode,
            pool_region=effective_region,
            active_track=track,
            key_lease=lease,
            text_only_economy_mode=gate.text_only_economy_mode,
            started_at=now,
            last_audio_at=now,
            track2_started_at=now if track == 'track2_gemini' else None,
            rollover=SlidingWindowRollover(window_started_at=now),
        )
        loc = normalize_voice_lens_locale(claims.me_lang)
        if track == 'track3_on_device':
            session.closed = True
            session.close_code = (
                WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3
                if gate.allowed
                else WS_CLOSE_BUDGET_FALLBACK_TRACK3
            )
            notice_key = 'cloud_capacity' if gate.allowed else (
                gate.code if gate.code in FALLBACK_NOTICES_I18N else 'service_budget_paused'
            )
            event: dict[str, object] = {
                'type': 'fallback.offline',
                'reason': 'cloud_capacity' if gate.allowed else gate.code,
                'fallback': 'track3_on_device',
                'close_code': session.close_code,
                'notice': FALLBACK_NOTICES_I18N[notice_key][loc],
            }
            return session, event

        ready_event: dict[str, object] = {
            'type': 'session.ready',
            'session_id': session.session_id,
            'track': track,
            'pool_region': effective_region,
            'track_label': TRACK_LABELS_I18N[track][loc],
            'key_alias': lease.alias if lease else None,
            'key_fingerprint': lease.fingerprint if lease else None,
            'model': session.current_model(),
            'text_only_economy_mode': session.text_only_economy_mode,
            'aigc_provenance': build_voice_lens_aigc_provenance(
                content_id=session.session_id,
                model=session.current_model(),
            ),
        }
        return session, ready_event

    def handle_upstream_failure(
        self,
        session: ActiveVoiceSession,
        *,
        http_status: int | None = None,
        ws_close_code: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        handshake_ms: float | None = None,
    ) -> dict[str, object]:
        """Instant <50ms arrears/429 key skip -> next key -> Track 2 -> Track 3 fallback."""
        t0 = time.perf_counter()
        failed_lease = session.key_lease
        excluded: set[str] = set()

        if failed_lease is not None:
            excluded.add(failed_lease.alias)
            pool = (
                self._track1_overseas if failed_lease.provider == PROVIDER_DASHSCOPE_SG
                else self._track1_cn if failed_lease.provider == PROVIDER_DASHSCOPE_CN
                else self._track2_gemini
            )
            if pool is not None:
                pool.report_failure(
                    failed_lease.alias,
                    http_status=http_status,
                    ws_close_code=ws_close_code,
                    error_code=error_code,
                    error_message=error_message,
                    handshake_ms=handshake_ms,
                )
            self._release_lease(failed_lease)
            session.key_lease = None

        loc = normalize_voice_lens_locale(session.me_lang)
        summary = session.rollover.build_seed_summary()

        # Step 1: Try another healthy key in the SAME track first (<50ms skip!)
        try:
            next_lease = self._acquire_for_track(
                session.active_track,
                pool_region=session.pool_region,
                exclude_aliases=frozenset(excluded),
            )
            session.key_lease = next_lease
            skip_ms = (time.perf_counter() - t0) * 1000.0
            self.latency.record('key_skip_ms', skip_ms)
            return {
                'type': 'track.switched',
                'track': session.active_track,
                'key_alias': next_lease.alias,
                'key_fingerprint': next_lease.fingerprint,
                'skip_ms': round(skip_ms, 3),
                'continuity_summary': summary,
                'reason': 'same_track_key_skip',
            }
        except KeyPoolExhaustedError:
            pass

        # Step 2: Failover Track 1 (overseas only!) -> Track 2 (Gemini Live v1beta) if sublimit permits
        if (
            session.active_track == 'track1_qwen'
            and session.pool_region == 'overseas'
            and self.budget.is_track2_budget_available()
        ):
            try:
                t2_lease = self._acquire_for_track('track2_gemini', pool_region='overseas')
                session.active_track = 'track2_gemini'
                session.key_lease = t2_lease
                session.track2_started_at = float(self._clock())
                skip_ms = (time.perf_counter() - t0) * 1000.0
                self.latency.record('key_skip_ms', skip_ms)
                return {
                    'type': 'track.switched',
                    'track': 'track2_gemini',
                    'track_label': TRACK_LABELS_I18N['track2_gemini'][loc],
                    'key_alias': t2_lease.alias,
                    'key_fingerprint': t2_lease.fingerprint,
                    'skip_ms': round(skip_ms, 3),
                    'continuity_summary': summary,
                    'reason': 'track1_exhausted_failover_track2',
                    'gemini_setup': Track2GeminiPolicy.build_setup_payload(
                        me_lang=session.me_lang,
                        other_lang=session.other_lang,
                        scene=session.scene,
                        rollover_summary=summary,
                    ),
                }
            except KeyPoolExhaustedError:
                pass

        # Step 3: All cloud tracks exhausted -> seamless Track 3 ($0 on-device) takeover
        session.active_track = 'track3_on_device'
        self.close_session(session, close_code=WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3)
        return {
            'type': 'fallback.offline',
            'reason': 'cloud_capacity',
            'fallback': 'track3_on_device',
            'close_code': WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3,
            'continuity_summary': summary,
            'notice': FALLBACK_NOTICES_I18N['cloud_capacity'][loc],
        }

    def _demote_track2_due_to_budget(
        self,
        session: ActiveVoiceSession,
        *,
        reason: str,
    ) -> dict[str, object]:
        """Leave Track 2 cleanly on sublimit/80%-warn WITHOUT falsely failing healthy Gemini keys."""
        loc = normalize_voice_lens_locale(session.me_lang)
        summary = session.rollover.build_seed_summary()
        self._release_lease(session.key_lease)
        session.key_lease = None
        session.track2_started_at = None

        t1_pool = self._pool_for_track1(session.pool_region)
        if t1_pool is not None and t1_pool.has_available_slot():
            try:
                t1_lease = t1_pool.acquire()
                session.active_track = 'track1_qwen'
                session.key_lease = t1_lease
                return {
                    'type': 'track.switched',
                    'track': 'track1_qwen',
                    'track_label': TRACK_LABELS_I18N['track1_qwen'][loc],
                    'key_alias': t1_lease.alias,
                    'key_fingerprint': t1_lease.fingerprint,
                    'text_only_economy_mode': session.text_only_economy_mode,
                    'continuity_summary': summary,
                    'reason': reason,
                }
            except KeyPoolExhaustedError:
                pass

        session.active_track = 'track3_on_device'
        self.close_session(session, close_code=WS_CLOSE_BUDGET_FALLBACK_TRACK3)
        return {
            'type': 'fallback.offline',
            'reason': reason,
            'fallback': 'track3_on_device',
            'close_code': WS_CLOSE_BUDGET_FALLBACK_TRACK3,
            'continuity_summary': summary,
            'notice': FALLBACK_NOTICES_I18N['service_budget_paused'][loc],
        }

    def _apply_budget_post_charge(
        self,
        session: ActiveVoiceSession,
        charge_state: Mapping[str, object],
        events: list[dict[str, object]],
    ) -> None:
        loc = normalize_voice_lens_locale(session.me_lang)
        warn_active = bool(charge_state.get('warn_active'))
        tripped = bool(charge_state.get('tripped'))
        gemini_tripped = bool(charge_state.get('gemini_sublimit_tripped'))

        # 80% global budget warning -> switch Track 1 to text-only AND immediately demote Track 2!
        if warn_active and not session.text_only_economy_mode:
            session.text_only_economy_mode = True
            events.append({
                'type': 'budget.notice',
                'level': 'warning_80pct',
                'text_only_economy_mode': True,
                'notice': FALLBACK_NOTICES_I18N['budget_warn_text_only'][loc],
            })

        # Hard trip: global 100%, per-session $0.06 cap, or per-user daily seconds quota exhausted
        session_cap = self.budget.config.per_session_cap_micro_usd
        used_sec = self.budget.get_voice_seconds_used(session.scope_hash, scope_is_hashed=True)
        sec_limit = (
            self.budget.config.paid_voice_daily_seconds
            if session.tier == 'paid'
            else self.budget.config.free_voice_daily_seconds
        )
        quota_exhausted = used_sec >= sec_limit

        if tripped or session.session_spent_micro_usd >= session_cap or quota_exhausted:
            if tripped:
                reason = 'service_budget_paused'
            elif quota_exhausted:
                reason = 'user_daily_voice_quota_exceeded'
            else:
                reason = 'session_budget_cap'
            self.close_session(session, close_code=WS_CLOSE_BUDGET_FALLBACK_TRACK3)
            events.append({
                'type': 'fallback.offline',
                'reason': reason,
                'fallback': 'track3_on_device',
                'close_code': WS_CLOSE_BUDGET_FALLBACK_TRACK3,
                'notice': FALLBACK_NOTICES_I18N[reason][loc],
            })
            return

        if session.active_track == 'track2_gemini' and (gemini_tripped or warn_active):
            demote_reason = (
                'track2_sublimit_return_to_track1'
                if gemini_tripped
                else 'budget_warn_demote_track2'
            )
            events.append(self._demote_track2_due_to_budget(session, reason=demote_reason))

    def ingest_audio_chunk(
        self,
        session: ActiveVoiceSession,
        *,
        pcm_bytes: bytes,
        is_speech: bool,
    ) -> list[dict[str, object]]:
        """Meter uplink PCM bytes & seconds, enforce 12s silence standby and per-session/global budget."""
        if session.closed:
            return []
        now = float(self._clock())
        events: list[dict[str, object]] = []

        if not is_speech:
            idle = now - session.last_audio_at
            if not session.in_standby and idle >= SILENCE_STANDBY_SECONDS:
                session.in_standby = True
                events.append({
                    'type': 'session.standby',
                    'reason': 'silence_12s_zero_billing',
                    'idle_seconds': round(idle, 2),
                })
            if session.active_track == 'track2_gemini' and Track2GeminiPolicy.should_close_idle(idle):
                self.close_session(session, close_code=1000)
                events.append({
                    'type': 'session.closed',
                    'reason': 'gemini_idle_90s_graceful_close',
                    'audio_stream_end': True,
                })
            return events

        session.in_standby = False
        session.last_audio_at = now
        session.total_uplink_bytes += len(pcm_bytes)
        session.unbilled_speech_bytes += len(pcm_bytes)
        whole_seconds = session.unbilled_speech_bytes // AUDIO_UPLINK_BYTES_PER_SECOND
        session.unbilled_speech_bytes %= AUDIO_UPLINK_BYTES_PER_SECOND
        chunk_seconds = len(pcm_bytes) / float(AUDIO_UPLINK_BYTES_PER_SECOND)

        if session.active_track == 'track1_qwen':
            delta_micro = compute_track1_qwen_micro_usd(
                fallback_seconds=chunk_seconds,
                text_only_mode=session.text_only_economy_mode,
            )
            charge_state = self.budget.charge_voice_micro_usd(
                scope=session.scope_hash,
                track='track1_qwen',
                delta_micro_usd=delta_micro,
                billed_seconds=whole_seconds,
                scope_is_hashed=True,
            )
        elif session.active_track == 'track2_gemini':
            delta_micro = compute_track2_gemini_micro_usd(seconds=chunk_seconds)
            charge_state = self.budget.charge_voice_micro_usd(
                scope=session.scope_hash,
                track='track2_gemini',
                delta_micro_usd=delta_micro,
                billed_seconds=whole_seconds,
                scope_is_hashed=True,
            )
        else:
            return events

        session.session_spent_micro_usd += delta_micro

        # Check Track 2 continuous 180s recovery probe back to Track 1
        if (
            session.active_track == 'track2_gemini'
            and session.track2_started_at is not None
            and Track2GeminiPolicy.should_probe_track1_recovery(now - session.track2_started_at)
        ):
            t1_pool = self._pool_for_track1(session.pool_region)
            if t1_pool is not None and t1_pool.has_available_slot():
                try:
                    t1_lease = t1_pool.acquire()
                    self._release_lease(session.key_lease)
                    session.key_lease = t1_lease
                    session.active_track = 'track1_qwen'
                    session.track2_started_at = None
                    events.append({
                        'type': 'track.switched',
                        'track': 'track1_qwen',
                        'key_alias': t1_lease.alias,
                        'reason': 'track2_180s_probe_back_to_track1',
                    })
                except KeyPoolExhaustedError:
                    pass

        self._apply_budget_post_charge(session, charge_state, events)
        return events

    def complete_turn(
        self,
        session: ActiveVoiceSession,
        *,
        source_text: str,
        translated_text: str,
        audio_input_tokens: int = 0,
        text_input_tokens: int = 0,
        audio_output_tokens: int = 0,
        text_output_tokens: int = 0,
        ttft_ms: float | None = None,
        ttfa_ms: float | None = None,
        billed_seconds: int = 0,
    ) -> list[dict[str, object]]:
        """Finalize one interpreted turn, meter exact tokens, enforce caps/warn/trip, and rollover."""
        if session.closed:
            return []
        now = float(self._clock())
        events: list[dict[str, object]] = []
        charge_state: Mapping[str, object] | None = None

        if session.active_track == 'track1_qwen':
            if ttft_ms is not None:
                self.latency.record('track1_ttft_ms', ttft_ms)
            if ttfa_ms is not None:
                self.latency.record('track1_ttfa_ms', ttfa_ms)
            delta = compute_track1_qwen_micro_usd(
                audio_input_tokens=audio_input_tokens,
                text_input_tokens=text_input_tokens,
                audio_output_tokens=audio_output_tokens,
                text_output_tokens=text_output_tokens,
            )
            if delta > 0 or billed_seconds > 0:
                charge_state = self.budget.charge_voice_micro_usd(
                    scope=session.scope_hash,
                    track='track1_qwen',
                    delta_micro_usd=delta,
                    billed_seconds=billed_seconds,
                    scope_is_hashed=True,
                )
                session.session_spent_micro_usd += delta
        elif session.active_track == 'track2_gemini':
            if ttfa_ms is not None:
                self.latency.record('track2_ttfa_ms', ttfa_ms)
            delta = compute_track2_gemini_micro_usd(seconds=float(billed_seconds)) if billed_seconds > 0 else 0
            if delta > 0 or billed_seconds > 0:
                charge_state = self.budget.charge_voice_micro_usd(
                    scope=session.scope_hash,
                    track='track2_gemini',
                    delta_micro_usd=delta,
                    billed_seconds=billed_seconds,
                    scope_is_hashed=True,
                )
                session.session_spent_micro_usd += delta

        if session.key_lease is not None:
            pool = (
                self._track1_overseas if session.key_lease.provider == PROVIDER_DASHSCOPE_SG
                else self._track1_cn if session.key_lease.provider == PROVIDER_DASHSCOPE_CN
                else self._track2_gemini
            )
            if pool is not None:
                pool.report_success(session.key_lease.alias)

        events.append({
            'type': 'caption.final',
            'source_text': str(redact_for_log(source_text)),
            'translated_text': str(redact_for_log(translated_text)),
            'track': session.active_track,
            'aigc_provenance': build_voice_lens_aigc_provenance(
                content_id=session.session_id,
                model=session.current_model(),
            ),
        })

        if charge_state is not None:
            self._apply_budget_post_charge(session, charge_state, events)
            if session.closed:
                return events

        # Execute 8-turn / 180s / 2800-token seamless rollover on Track 1 to eliminate O(N^2) cost
        ctx_delta = audio_input_tokens + text_input_tokens + audio_output_tokens + text_output_tokens
        if session.active_track == 'track1_qwen' and session.rollover.record_turn(
            source_text=source_text,
            translated_text=translated_text,
            context_tokens_delta=ctx_delta,
            now=now,
        ):
            summary = session.rollover.commit_rollover(now=now)
            events.append({
                'type': 'session.rollover',
                'rollover_count': session.rollover.rollover_count,
                'seed_summary': summary,
                'session_update': session.build_qwen_session_update(rollover_summary=summary),
            })

        return events

    def record_barge_in(self, *, clear_queue_ms: float) -> dict[str, object]:
        self.latency.record('barge_in_ms', clear_queue_ms)
        return {'type': 'output.interrupted', 'clear_queue_ms': round(clear_queue_ms, 2)}

    def close_session(self, session: ActiveVoiceSession, *, close_code: int = 1000) -> None:
        if session.closed:
            return
        if session.unbilled_speech_bytes > 0:
            self.budget.record_voice_seconds(session.scope_hash, 1, scope_is_hashed=True)
            session.unbilled_speech_bytes = 0
        session.closed = True
        session.close_code = close_code
        self._release_lease(session.key_lease)
        session.key_lease = None
