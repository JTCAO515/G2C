"""Configuration, fail-closed switches, strict ADR-0020 allowlist, and contracts for Voice Lens 2.0.

Build 114-C (#2969): Street 3-Track Realtime Interpreter 2.0 + 30fps Visual Live Lens backend.

Security & compliance invariants:
  - Master switch ``CJ_VOICE_LENS_2_ENABLED`` defaults strictly to ``'0'`` (fail-closed).
    Only explicit ``'1'`` or ``'on'`` enables the feature; unset, ``'0'``, ``'off'``, or any
    invalid value remains closed with a sanitized audit warning (never echoing raw values).
  - Strict ADR-0020 provider allowlist: ONLY Alibaba Cloud DashScope (Singapore overseas track
    and physically isolated Beijing compliance track), Google Gemini Live (``v1beta``), and
    Apple on-device OS frameworks (Track 3 ``$0``). Any non-allowlisted vendor/model/host is
    rejected fail-closed with ``VoiceLensComplianceError``.
  - Zero disk persistence of audio PCM or raw camera images (``training_ineligible: true``).
  - Every synthesized speech session/frame carries GB 45438-2025 & EU AI Act Art. 50(2) metadata.
"""
from __future__ import annotations

import logging
import os
import re
from types import MappingProxyType
from typing import Mapping
from uuid import uuid4

from .i18n_locales import SUPPORTED_LOCALES

# ---------------------------------------------------------------------------
# Fail-Closed Feature Switches (default strictly closed: '0' / 'off')
# ---------------------------------------------------------------------------

SWITCH_VOICE_LENS_2_ENABLED = 'CJ_VOICE_LENS_2_ENABLED'
SWITCH_VOICE_REALTIME_ENABLED = 'CJ_VOICE_REALTIME_ENABLED'
SWITCH_LIVE_LENS_ENHANCE_ENABLED = 'CJ_LIVE_LENS_ENHANCE_ENABLED'
SWITCH_VOICE_DAILY_BUDGET_USD = 'CJ_VOICE_DAILY_BUDGET_USD'
SWITCH_LENS_DAILY_BUDGET_USD = 'CJ_LENS_DAILY_BUDGET_USD'
SWITCH_GEMINI_LIVE_DAILY_SUBLIMIT_USD = 'CJ_GEMINI_LIVE_DAILY_SUBLIMIT_USD'
SWITCH_VOICE_TICKET_SECRET_B64 = 'CJ_VOICE_TICKET_SECRET_B64'
SWITCH_DASHSCOPE_REALTIME_KEYS_JSON = 'CJ_DASHSCOPE_REALTIME_KEYS_JSON'
SWITCH_DASHSCOPE_CN_REALTIME_KEYS_JSON = 'CJ_DASHSCOPE_CN_REALTIME_KEYS_JSON'
SWITCH_GEMINI_LIVE_KEYS_JSON = 'CJ_GEMINI_LIVE_KEYS_JSON'

_ENABLED_VALUES = frozenset(('1', 'on'))
_DISABLED_VALUES = frozenset(('0', 'off'))
_AUDIT = logging.getLogger('cj_usage.audit')

# ---------------------------------------------------------------------------
# Strict ADR-0020 Provider, Host, and Model Allowlist (Fail-Closed)
# ---------------------------------------------------------------------------

PROVIDER_DASHSCOPE_SG = 'dashscope_sg'
PROVIDER_DASHSCOPE_CN = 'dashscope_cn'
PROVIDER_GEMINI_LIVE = 'gemini_live'
PROVIDER_IOS_ON_DEVICE = 'ios_on_device'

ALLOWED_PROVIDERS: frozenset[str] = frozenset((
    PROVIDER_DASHSCOPE_SG,
    PROVIDER_DASHSCOPE_CN,
    PROVIDER_GEMINI_LIVE,
    PROVIDER_IOS_ON_DEVICE,
))

ALLOWED_MODELS_BY_PROVIDER: Mapping[str, frozenset[str]] = MappingProxyType({
    PROVIDER_DASHSCOPE_SG: frozenset((
        'qwen4-35b-a3b',
        'qwen-audio-3.1-realtime-flash',
        'qwen-audio-3.1-realtime-plus',
        'qwen-audio-4-live',
        'qwen3.8-omni-flash-realtime',
        'qwen3-omni-flash-realtime',
        'qwen-vl-ocr',
        'qwen3.8-flash',
    )),
    PROVIDER_DASHSCOPE_CN: frozenset((
        'qwen4-35b-a3b',
        'qwen-audio-3.1-realtime-flash',
        'qwen-audio-3.1-realtime-plus',
        'qwen-audio-4-live',
        'qwen3.8-omni-flash-realtime',
        'qwen3-omni-flash-realtime',
        'qwen-vl-ocr',
        'qwen3.8-flash',
    )),
    PROVIDER_GEMINI_LIVE: frozenset((
        'gemini-live-1',
        'gemini-4-live-translate',
    )),
    PROVIDER_IOS_ON_DEVICE: frozenset((
        'apple-speech-analyzer-ios26',
        'apple-translation-session-ios26',
        'apple-vision-ocr',
    )),
})

_WORKSPACE_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$', re.ASCII)
_INTERACTION_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,128}$', re.ASCII)
_SG_MAAS_HOST_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}\.ap-southeast-1\.maas\.aliyuncs\.com$', re.ASCII)
_CN_MAAS_HOST_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}\.cn-beijing\.maas\.aliyuncs\.com$', re.ASCII)

DASHSCOPE_DEFAULT_REGION = 'cn-beijing'
DASHSCOPE_SUPPORTED_REGIONS: frozenset[str] = frozenset(('cn-beijing', 'ap-southeast-1'))
DASHSCOPE_SG_LIVE_HOST = 'dashscope-intl.aliyuncs.com'
DASHSCOPE_CN_LIVE_HOST = 'dashscope.aliyuncs.com'
DASHSCOPE_COMPATIBLE_CHAT_PATH = '/compatible-mode/v1/chat/completions'
DASHSCOPE_CN_COMPATIBLE_CHAT_URL = f'https://{DASHSCOPE_CN_LIVE_HOST}{DASHSCOPE_COMPATIBLE_CHAT_PATH}'
DASHSCOPE_SG_COMPATIBLE_CHAT_URL = f'https://{DASHSCOPE_SG_LIVE_HOST}{DASHSCOPE_COMPATIBLE_CHAT_PATH}'
QWEN_LIVE_WS_PATH = '/api-ws/v1/live'
QWEN_REALTIME_WS_PATH = '/api-ws/v1/realtime'
QWEN_WEBRTC_TOKEN_PATH = '/api/v1/live/webrtc/token'

ALLOWED_EXACT_HOSTS_BY_PROVIDER: Mapping[str, frozenset[str]] = MappingProxyType({
    PROVIDER_DASHSCOPE_SG: frozenset((
        'ap-southeast-1.maas.aliyuncs.com',
        'dashscope-intl.aliyuncs.com',
    )),
    PROVIDER_DASHSCOPE_CN: frozenset((
        'cn-beijing.maas.aliyuncs.com',
        'dashscope.aliyuncs.com',
    )),
    PROVIDER_GEMINI_LIVE: frozenset((
        'generativelanguage.googleapis.com',
    )),
    PROVIDER_IOS_ON_DEVICE: frozenset(),
})

GEMINI_LIVE_API_VERSION = 'v1beta'
GEMINI_LIVE_WS_URL = (
    'wss://generativelanguage.googleapis.com/ws/'
    'google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent'
)
GEMINI_LIVE_INTERACTIONS_API_BASE = 'https://generativelanguage.googleapis.com/v1beta'
GEMINI_LIVE_INTERACTIONS_CREATE_URL = 'https://generativelanguage.googleapis.com/v1beta/interactions'
GEMINI_LIVE_INTERACTIONS_WS_URL = 'wss://generativelanguage.googleapis.com/v1beta/interactions/live'
GEMINI_LIVE_DEFAULT_VOICE = 'Fola'
GEMINI_LIVE_BIDI_MODEL = 'gemini-live-1'
GEMINI_LIVE_CONTINUOUS_MODEL = 'gemini-4-live-translate'
QWEN4_VISUAL_MODEL = 'qwen4-35b-a3b'
QWEN_AUDIO_31_REALTIME_FLASH_MODEL = 'qwen-audio-3.1-realtime-flash'
QWEN_AUDIO_31_REALTIME_PLUS_MODEL = 'qwen-audio-3.1-realtime-plus'
QWEN_AUDIO_4_LIVE_MODEL = 'qwen-audio-4-live'
QWEN_OMNI_REALTIME_MODEL = 'qwen3.8-omni-flash-realtime'
QWEN_VL_OCR_MODEL = 'qwen-vl-ocr'
QWEN_FLASH_MODEL = 'qwen3.8-flash'

DASHSCOPE_CN_REALTIME_MODELS: frozenset[str] = frozenset((
    QWEN_AUDIO_31_REALTIME_FLASH_MODEL,
    QWEN_AUDIO_31_REALTIME_PLUS_MODEL,
    QWEN_OMNI_REALTIME_MODEL,
    'qwen3-omni-flash-realtime',
))

# ---------------------------------------------------------------------------
# AIGC Provenance Metadata (GB 45438-2025 & EU AI Act Art. 50(2))
# ---------------------------------------------------------------------------

AIGC_STANDARD_LABEL = '1'
AIGC_CONTENT_PRODUCER = 'Go2China'
AIGC_EU_AI_ACT_CODE = 'EU-AI-ACT-ART50-2'

# ---------------------------------------------------------------------------
# Audio Wire, Rollover, Stability & Budget Constants
# ---------------------------------------------------------------------------

SUPPORTED_SCENES: tuple[str, ...] = ('restaurant', 'hotel', 'transport', 'street')
SUPPORTED_VAD_MODES: tuple[str, ...] = ('semantic_vad', 'tap_to_lock')
SUPPORTED_LENS_SCENES: tuple[str, ...] = (
    'menu',
    'ingredient_label',
    'otc_medicine',
    'sign_metro',
    'shop_qr',
)

AUDIO_UPLINK_SAMPLE_RATE_HZ = 16_000
AUDIO_UPLINK_CHANNELS = 1
AUDIO_UPLINK_BYTES_PER_SECOND = 32_000  # 16kHz * 16-bit mono
AUDIO_UPLINK_CHUNK_MS = 100
AUDIO_UPLINK_CHUNK_BYTES = 3_200
AUDIO_DOWNLINK_SAMPLE_RATE_HZ = 24_000
AUDIO_DOWNLINK_CHANNELS = 1
SILENCE_STANDBY_SECONDS = 12.0

ROLLOVER_MAX_TURNS = 8
ROLLOVER_MAX_SECONDS = 180.0
ROLLOVER_MAX_CONTEXT_TOKENS = 2_800
ROLLOVER_SEED_SUMMARY_MAX_TOKENS = 150

GEMINI_MAX_CONTINUOUS_SECONDS = 180.0
GEMINI_IDLE_CLOSE_SECONDS = 90.0
GEMINI_ZERO_PCM_PREFIX_MAX_BYTES = 4

LIVE_LENS_MAX_BODY_BYTES = 1_048_576  # 1 MiB
OCR_FIRST_CONFIDENCE_THRESHOLD = 0.82
FACE_AREA_BLOCK_THRESHOLD = 0.35
CAPTIVE_PORTAL_TAKEOVER_MS = 1_800

WS_SUBPROTOCOL = 'g2c.voice.v1'
WS_TICKET_SUBPROTOCOL_PREFIX = 'g2c-ticket.'
WS_TICKET_PREFIX = 'g2cvrt1.'
WS_TICKET_TTL_SECONDS = 45
WS_CLOSE_NORMAL = 1000
WS_CLOSE_UNAUTHORIZED = 4001
WS_CLOSE_CONCURRENCY_LIMIT = 4002
WS_CLOSE_BUDGET_FALLBACK_TRACK3 = 4008
WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3 = 4013


class VoiceLensDisabledError(RuntimeError):
    """Raised fail-closed when Voice Lens 2.0 feature switches are off."""


class VoiceLensComplianceError(ValueError):
    """Raised fail-closed when an ADR-0020 provider/region/safety compliance invariant is violated."""


def _parse_bool_switch(
    env: Mapping[str, str],
    name: str,
    *,
    default: bool = False,
) -> bool:
    raw = env.get(name)
    if raw is None:
        return default
    if type(raw) is not str:
        _AUDIT.warning('VOICE_LENS_SWITCH_INVALID name=%s value_length=0 mode=fail_closed', name)
        return False
    norm = raw.strip().lower()
    if norm in _ENABLED_VALUES:
        return True
    if norm in _DISABLED_VALUES or norm == '':
        return False
    _AUDIT.warning('VOICE_LENS_SWITCH_INVALID name=%s value_length=%d mode=fail_closed', name, len(raw))
    return False


def is_voice_lens_2_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Master fail-closed gate ``CJ_VOICE_LENS_2_ENABLED`` (default ``'0'``)."""
    source = os.environ if env is None else env
    return _parse_bool_switch(source, SWITCH_VOICE_LENS_2_ENABLED, default=False)


def is_voice_realtime_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed gate for 3-track street voice realtime gateway."""
    source = os.environ if env is None else env
    if not is_voice_lens_2_enabled(source):
        return False
    if SWITCH_VOICE_REALTIME_ENABLED in source:
        return _parse_bool_switch(source, SWITCH_VOICE_REALTIME_ENABLED, default=False)
    return True


def is_live_lens_enhance_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed gate for Live Lens enhancement pipeline."""
    source = os.environ if env is None else env
    if not is_voice_lens_2_enabled(source):
        return False
    if SWITCH_LIVE_LENS_ENHANCE_ENABLED in source:
        return _parse_bool_switch(source, SWITCH_LIVE_LENS_ENHANCE_ENABLED, default=False)
    return True


def require_voice_lens_2_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_voice_lens_2_enabled(env):
        raise VoiceLensDisabledError('voice_lens_2_disabled_fail_closed')


def require_voice_realtime_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_voice_realtime_enabled(env):
        raise VoiceLensDisabledError('voice_realtime_disabled_fail_closed')


def require_live_lens_enhance_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_live_lens_enhance_enabled(env):
        raise VoiceLensDisabledError('live_lens_enhance_disabled_fail_closed')


def is_allowed_provider_host(provider: str, host: str) -> bool:
    if provider not in ALLOWED_PROVIDERS or type(host) is not str:
        return False
    clean = host.strip().lower()
    if not clean or '/' in clean or ':' in clean or '@' in clean:
        return False
    if clean in ALLOWED_EXACT_HOSTS_BY_PROVIDER[provider]:
        return True
    if provider == PROVIDER_DASHSCOPE_SG:
        return bool(_SG_MAAS_HOST_RE.fullmatch(clean))
    if provider == PROVIDER_DASHSCOPE_CN:
        return bool(_CN_MAAS_HOST_RE.fullmatch(clean))
    return False


def assert_provider_allowed(
    provider: str,
    *,
    model: str | None = None,
    host: str | None = None,
) -> None:
    """Enforce strict ADR-0020 provider/model/host allowlist (fail-closed)."""
    if type(provider) is not str or provider not in ALLOWED_PROVIDERS:
        raise VoiceLensComplianceError('provider_not_in_adr0020_allowlist')
    if model is not None:
        if type(model) is not str or model not in ALLOWED_MODELS_BY_PROVIDER[provider]:
            raise VoiceLensComplianceError('model_not_in_adr0020_allowlist')
    if host is not None and not is_allowed_provider_host(provider, host):
        raise VoiceLensComplianceError('host_not_in_adr0020_allowlist')


def validate_dashscope_region(region: str) -> tuple[str, str]:
    """Validate DashScope region fail-closed (default ``cn-beijing``; also supports ``ap-southeast-1``).

    Returns ``(provider, canonical_host)``.
    """
    if type(region) is not str:
        raise VoiceLensComplianceError('unsupported_dashscope_region')
    clean = region.strip()
    if clean == 'cn-beijing':
        provider, host = PROVIDER_DASHSCOPE_CN, DASHSCOPE_CN_LIVE_HOST
    elif clean == 'ap-southeast-1':
        provider, host = PROVIDER_DASHSCOPE_SG, DASHSCOPE_SG_LIVE_HOST
    else:
        raise VoiceLensComplianceError('unsupported_dashscope_region')
    assert_provider_allowed(provider, host=host)
    return provider, host


def build_qwen_compatible_chat_url(
    *,
    region: str = DASHSCOPE_DEFAULT_REGION,
    model: str = QWEN4_VISUAL_MODEL,
) -> str:
    """Build strictly validated DashScope OpenAI-compatible multimodal chat URL (default Beijing ``cn-beijing``)."""
    provider, host = validate_dashscope_region(region)
    assert_provider_allowed(provider, model=model, host=host)
    return f'https://{host}{DASHSCOPE_COMPATIBLE_CHAT_PATH}'


def build_qwen_dashscope_realtime_ws_url(
    *,
    region: str = DASHSCOPE_DEFAULT_REGION,
    model: str = QWEN_AUDIO_31_REALTIME_FLASH_MODEL,
    workspace: str | None = None,
) -> str:
    """Build strictly allowlisted DashScope ``/api-ws/v1/realtime`` URL supporting Beijing ``dashscope.aliyuncs.com``
    (default) and Singapore ``dashscope-intl.aliyuncs.com`` as well as optional workspace MaaS hosts."""
    provider, host = _resolve_dashscope_live_host(region=region, workspace=workspace)
    assert_provider_allowed(provider, model=model, host=host)
    return f'wss://{host}{QWEN_REALTIME_WS_PATH}?model={model}'


def build_qwen_realtime_ws_url(*, region: str, workspace: str | None, model: str = QWEN_OMNI_REALTIME_MODEL) -> str:
    """Build a strictly allowlisted DashScope realtime WS URL for Singapore or isolated Beijing."""
    if region == 'ap-southeast-1':
        provider = PROVIDER_DASHSCOPE_SG
        suffix = 'ap-southeast-1.maas.aliyuncs.com'
    elif region == 'cn-beijing':
        provider = PROVIDER_DASHSCOPE_CN
        suffix = 'cn-beijing.maas.aliyuncs.com'
    else:
        raise VoiceLensComplianceError('unsupported_dashscope_region')
    assert_provider_allowed(provider, model=model)
    if workspace is not None and workspace.strip():
        ws_id = workspace.strip()
        if not _WORKSPACE_ID_RE.fullmatch(ws_id):
            raise VoiceLensComplianceError('invalid_dashscope_workspace_id')
        host = f'{ws_id}.{suffix}'
    else:
        host = suffix
    assert_provider_allowed(provider, model=model, host=host)
    return f'wss://{host}/api-ws/v1/realtime?model={model}'


def _resolve_dashscope_live_host(*, region: str, workspace: str | None = None) -> tuple[str, str]:
    """Resolve strictly region-isolated DashScope live host (Singapore vs Beijing)."""
    if region == 'ap-southeast-1':
        provider = PROVIDER_DASHSCOPE_SG
        default_host = DASHSCOPE_SG_LIVE_HOST
        ws_suffix = 'ap-southeast-1.maas.aliyuncs.com'
    elif region == 'cn-beijing':
        provider = PROVIDER_DASHSCOPE_CN
        default_host = DASHSCOPE_CN_LIVE_HOST
        ws_suffix = 'cn-beijing.maas.aliyuncs.com'
    else:
        raise VoiceLensComplianceError('unsupported_dashscope_region')
    if workspace is not None and workspace.strip():
        ws_id = workspace.strip()
        if not _WORKSPACE_ID_RE.fullmatch(ws_id):
            raise VoiceLensComplianceError('invalid_dashscope_workspace_id')
        host = f'{ws_id}.{ws_suffix}'
    else:
        host = default_host
    assert_provider_allowed(provider, host=host)
    return provider, host


def build_qwen_live_ws_url(
    *,
    region: str,
    workspace: str | None = None,
    model: str = QWEN_AUDIO_4_LIVE_MODEL,
) -> str:
    """Build strictly region-isolated DashScope ``/api-ws/v1/live`` URL for ``qwen-audio-4-live``."""
    provider, host = _resolve_dashscope_live_host(region=region, workspace=workspace)
    assert_provider_allowed(provider, model=model, host=host)
    return f'wss://{host}{QWEN_LIVE_WS_PATH}?model={model}'


def build_qwen_webrtc_token_url(*, region: str, workspace: str | None = None) -> str:
    """Build strictly region-isolated DashScope ephemeral WebRTC direct-media token mint URL."""
    provider, host = _resolve_dashscope_live_host(region=region, workspace=workspace)
    assert_provider_allowed(provider, model=QWEN_AUDIO_4_LIVE_MODEL, host=host)
    return f'https://{host}{QWEN_WEBRTC_TOKEN_PATH}'


def build_gemini_live_interaction_urls(interaction_id: str) -> dict[str, str]:
    """Build strictly validated Gemini Live Interactions ``v1beta`` direct-WebRTC & auth-token URLs."""
    if type(interaction_id) is not str or not _INTERACTION_ID_RE.fullmatch(interaction_id.strip()):
        raise VoiceLensComplianceError('invalid_gemini_interaction_id')
    clean_id = interaction_id.strip()
    assert_provider_allowed(
        PROVIDER_GEMINI_LIVE,
        model=GEMINI_LIVE_BIDI_MODEL,
        host='generativelanguage.googleapis.com',
    )
    return {
        'interactions_url': GEMINI_LIVE_INTERACTIONS_CREATE_URL,
        'auth_tokens_url': f'{GEMINI_LIVE_INTERACTIONS_API_BASE}/interactions/{clean_id}/auth_tokens',
        'webrtc_url': f'{GEMINI_LIVE_INTERACTIONS_API_BASE}/interactions/{clean_id}:webrtc',
        'ws_url': GEMINI_LIVE_INTERACTIONS_WS_URL,
    }


def build_voice_lens_aigc_provenance(
    *,
    content_id: str | None = None,
    model: str = QWEN_OMNI_REALTIME_MODEL,
) -> dict[str, object]:
    """Return GB 45438-2025 & EU AI Act Art. 50(2) machine-readable provenance frame."""
    produce_id = (content_id or '').strip() or f'g2c-vl2-{uuid4().hex[:16]}'
    return {
        'Label': AIGC_STANDARD_LABEL,
        'ContentProducer': AIGC_CONTENT_PRODUCER,
        'ProduceID': produce_id,
        'ReservedCode1': AIGC_EU_AI_ACT_CODE,
        'ContentPropagator': AIGC_CONTENT_PRODUCER,
        'PropagateID': produce_id,
        'ai_generated': True,
        'model': model,
        'training_ineligible': True,
    }


# ---------------------------------------------------------------------------
# Four-Scene Street Glossaries (<= 120 tokens/scene, M3 zero-training paradigm)
# ---------------------------------------------------------------------------

STREET_SCENE_GLOSSARIES: Mapping[str, str] = MappingProxyType({
    'restaurant': (
        'Scene vocabulary (Chinese dining): 锅底(hotpot broth), 微辣(mildly spicy), 免辣(no chili), '
        '麻(Sichuan pepper numbing), 忌口(dietary restriction), 打包(takeaway), 买单(check/bill), '
        '茶位费(tea/cover fee), 小料(dipping sauce bar), 扫码点单(QR table ordering), 发票(fapiao receipt).'
    ),
    'hotel': (
        'Scene vocabulary (Chinese hotel): 护照入住(passport check-in), 押金(deposit), 免押(deposit-free), '
        '含早(breakfast included), 延迟退房(late checkout), 寄存行李(luggage storage), 叫车(call taxi), '
        '门禁卡(keycard). NEVER repeat or read aloud passport numbers or ID numbers.'
    ),
    'transport': (
        'Scene vocabulary (China transport): 人工护照通道(manual passport lane), 检票口(ticket gate), '
        '改签(rebook ticket), 候补(waitlist), 无座(standing ticket), 托运(checked baggage), '
        '3C 充电宝(3C-certified power bank), 出发层(departures), 打表(use taxi meter).'
    ),
    'street': (
        'Scene vocabulary (China street): 地铁出口(metro exit A/B/C/D), 换乘(transfer line), '
        '洗手间(restroom), 共享充电宝(shared power bank), 微信或支付宝扫码(WeChat/Alipay QR), 找零(change).'
    ),
})


def build_interpreter_system_instruction(
    *,
    me_lang: str,
    other_lang: str,
    scene: str,
    rollover_summary: str | None = None,
) -> str:
    """Build strict street-interpreter system prompt preventing chatbot drift & safety guarantees."""
    if me_lang not in SUPPORTED_LOCALES or other_lang not in SUPPORTED_LOCALES:
        raise ValueError('unsupported interpreter locale')
    if scene not in STREET_SCENE_GLOSSARIES:
        raise ValueError('unsupported interpreter scene')
    parts = [
        f'You are a strict bidirectional street interpreter between {me_lang} and {other_lang}.',
        'Translate ONLY what the speaker said faithfully and concisely into the opposite language.',
        'NEVER answer questions yourself, NEVER add commentary, NEVER promise allergen/halal/medical safety, '
        'and NEVER invent numbers, prices, dosages, or addresses.',
        'Preserve spoken Chinese dialect meaning (Sichuanese, Cantonese-accented Mandarin, Dongbei, Shanghainese) '
        f'into clear standard Mandarin or natural {me_lang}.',
        STREET_SCENE_GLOSSARIES[scene],
    ]
    if rollover_summary and rollover_summary.strip():
        parts.append('Recent text-only context (for continuity only, do not repeat): ' + rollover_summary.strip())
    return ' '.join(parts)


# ---------------------------------------------------------------------------
# Frozen Machine-Readable Contracts (Spec §4.4)
# ---------------------------------------------------------------------------

VOICE_REALTIME_PROTOCOL_V1: Mapping[str, object] = MappingProxyType({
    'schema': 'g2c.voice_realtime_protocol.v1',
    'checked_on': '2026-12-30',
    'ticket_endpoint': {
        'method': 'POST',
        'path': '/v1/voice/realtime/ticket',
        'auth': 'Authorization: Bearer <app_session_token>',
        'ttl_seconds': WS_TICKET_TTL_SECONDS,
        'single_use': True,
    },
    'websocket_subprotocol': WS_SUBPROTOCOL,
    'websocket_auth_header': 'Sec-WebSocket-Protocol: g2c.voice.v1, g2c-ticket.<ticket>',
    'audio_wire_spec': {
        'uplink_format': 'pcm_s16le',
        'uplink_sample_rate_hz': AUDIO_UPLINK_SAMPLE_RATE_HZ,
        'uplink_channels': AUDIO_UPLINK_CHANNELS,
        'uplink_chunk_ms': AUDIO_UPLINK_CHUNK_MS,
        'uplink_chunk_bytes': AUDIO_UPLINK_CHUNK_BYTES,
        'downlink_format': 'pcm_s16le',
        'downlink_sample_rate_hz': AUDIO_DOWNLINK_SAMPLE_RATE_HZ,
        'downlink_channels': AUDIO_DOWNLINK_CHANNELS,
        'silence_standby_seconds': int(SILENCE_STANDBY_SECONDS),
    },
    'aigc_provenance_frame': {
        'Label': AIGC_STANDARD_LABEL,
        'ContentProducer': AIGC_CONTENT_PRODUCER,
        'ReservedCode1': AIGC_EU_AI_ACT_CODE,
        'ai_generated': True,
    },
    'close_codes': {
        str(WS_CLOSE_NORMAL): 'normal_closure',
        str(WS_CLOSE_UNAUTHORIZED): 'unauthorized_or_ticket_replayed',
        str(WS_CLOSE_CONCURRENCY_LIMIT): 'concurrent_stream_limit_exceeded',
        str(WS_CLOSE_BUDGET_FALLBACK_TRACK3): 'budget_or_daily_quota_exceeded_fallback_track3',
        str(WS_CLOSE_UPSTREAM_UNAVAILABLE_FALLBACK_TRACK3): 'upstream_all_tracks_unavailable_fallback_track3',
    },
})

MULTIMODAL_BUDGET_POLICY_V1: Mapping[str, object] = MappingProxyType({
    'schema': 'g2c.multimodal_budget_policy.v1',
    'checked_on': '2026-12-30',
    'compliance': {
        'strict_adr0020_allowlist_only': True,
        'amap_training_allowed': False,
        'audio_disk_persistence': False,
        'raw_photo_disk_persistence': False,
        'on_device_llm_weights': False,
        'overseas_and_cn_mainland_isolated': True,
    },
    'tracks': {
        'track1_qwen_omni': {
            'model_id': QWEN_OMNI_REALTIME_MODEL,
            'overseas_region': 'ap-southeast-1',
            'cn_compliance_region': 'cn-beijing',
            'target_usd_per_min_min': 0.0038,
            'target_usd_per_min_max': 0.0056,
            'rollover_max_turns': ROLLOVER_MAX_TURNS,
            'rollover_max_seconds': int(ROLLOVER_MAX_SECONDS),
            'rollover_max_context_tokens': ROLLOVER_MAX_CONTEXT_TOKENS,
            'rollover_seed_summary_max_tokens': ROLLOVER_SEED_SUMMARY_MAX_TOKENS,
        },
        'track2_gemini_live': {
            'bidirectional_model_id': GEMINI_LIVE_BIDI_MODEL,
            'continuous_translate_model_id': GEMINI_LIVE_CONTINUOUS_MODEL,
            'api_version': GEMINI_LIVE_API_VERSION,
            'thinking_level_bidi': 'MINIMAL',
            'max_share_of_daily_voice_budget_ratio': 0.25,
            'max_continuous_seconds_before_probe_track1': int(GEMINI_MAX_CONTINUOUS_SECONDS),
            'idle_close_seconds': int(GEMINI_IDLE_CLOSE_SECONDS),
        },
        'track3_ios_on_device': {
            'min_os_version_speech_analyzer': '26.0',
            'captive_portal_takeover_ms': CAPTIVE_PORTAL_TAKEOVER_MS,
            'usd_per_min': 0.0,
        },
    },
})

LIVE_LENS_ENHANCE_V1: Mapping[str, object] = MappingProxyType({
    'schema': 'g2c.live_lens_enhance.v1',
    'checked_on': '2026-12-30',
    'endpoint': {
        'method': 'POST',
        'path': '/v1/tools/lens/enhance',
        'max_body_bytes': LIVE_LENS_MAX_BODY_BYTES,
        'cache_control': 'no-store',
    },
    'supported_scenes': list(SUPPORTED_LENS_SCENES),
    'otc_medicine_redlines': {
        'pharmacist_gate_module': 'backend/cj_api/commerce/pharmacy/bilingual_meds.py',
        'fail_closed_when_unverified': True,
        'mandatory_disclaimer_version': 'med-bilingual-v1',
        'emergency_number_cn': '120',
    },
})
