"""Configuration, fail-closed switches, compliance guards, 8-lang copy, and VoiceWalletPort for Call Lio.

Build 115-B (#2969): Full-duplex ``Call Lio`` control plane over ``qwen-audio-4-live`` (Track 1),
``gemini-live-1`` Live Interactions ``v1beta`` WebRTC (Track 2), and iOS 26 on-device fallback (Track 3).

Non-negotiable invariants:
  - Feature gate ``CJ_CALL_LIO_ENABLED`` defaults strictly to ``'off'`` (fail-closed).
  - Strict ADR-0020 provider allowlist only (DashScope SG/CN isolated, Gemini Live v1beta, Apple OS).
  - Static SOS emergency card (110/120/119/122/12308/12367 + consular guidance) is ALWAYS free and
    NEVER blocked by zero wallet balance, tripped budget breaker, or feature gate state.
  - Zero medical diagnosis/dosage claims, zero emotional companionship / call-prolongation nudges,
    zero misleading unlimited-minute claims, zero raw audio disk persistence, zero PII in logs.
  - Clean ``VoiceWalletPort`` protocol decoupled from ``backend/cj_api/voice_wallet.py`` (Track A 0088)
    for zero-conflict parallel delivery and seamless Postgres adapter drop-in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import os
import re
import threading
from types import MappingProxyType
from typing import Literal, Mapping, Protocol, runtime_checkable

from .commerce.orders.pii_guard import SensitiveDataError, assert_no_sensitive_data, redact_for_log
from .commerce.pharmacy.bilingual_meds import MedicalRedlineError, assert_no_medical_redline
from .i18n_locales import SUPPORTED_LOCALES
from .public_launch_guard import usd_to_micro_usd
from .voice_lens_budget import CALL_LIO_PER_SESSION_CAP_MICRO_USD
from .voice_lens_config import (
    AIGC_CONTENT_PRODUCER,
    AIGC_EU_AI_ACT_CODE,
    AIGC_STANDARD_LABEL,
    GEMINI_LIVE_API_VERSION,
    GEMINI_LIVE_BIDI_MODEL,
    QWEN_AUDIO_4_LIVE_MODEL,
    QWEN_LIVE_WS_PATH,
    QWEN_WEBRTC_TOKEN_PATH,
)
from .voice_lens_i18n import normalize_voice_lens_locale

# ---------------------------------------------------------------------------
# Fail-Closed Feature Switches (default strictly closed: 'off')
# ---------------------------------------------------------------------------

SWITCH_CALL_LIO_ENABLED = 'CJ_CALL_LIO_ENABLED'
SWITCH_CALL_LIO_SESSION_CAP_USD = 'CJ_CALL_LIO_SESSION_CAP_USD'
SWITCH_CALL_LIO_WEBRTC_TOKEN_TTL_SECONDS = 'CJ_CALL_LIO_WEBRTC_TOKEN_TTL_SECONDS'

_ENABLED_VALUES = frozenset(('1', 'on'))
_DISABLED_VALUES = frozenset(('0', 'off'))
_AUDIT = logging.getLogger('cj_usage.audit')

# ---------------------------------------------------------------------------
# Session, Anti-Burn-Seconds, and Protocol Constants
# ---------------------------------------------------------------------------

CALL_LIO_LOCALES: tuple[str, ...] = SUPPORTED_LOCALES
CALL_LIO_STANDBY_SILENCE_SECONDS: float = 30.0
CALL_LIO_AUTO_HANGUP_SECONDS: float = 60.0
CALL_LIO_NOISE_HINT_DB_THRESHOLD: float = 70.0
CALL_LIO_NOISE_HINT_DURATION_SECONDS: float = 3.0
CALL_LIO_FREE_TRIAL_SINGLE_CALL_MAX_SECONDS: int = 120
CALL_LIO_DEFAULT_MAX_SESSION_SECONDS: int = 1_800
CALL_LIO_DEFAULT_TOKEN_TTL_SECONDS: int = 300
CALL_LIO_MIN_TOKEN_TTL_SECONDS: int = 60
CALL_LIO_MAX_TOKEN_TTL_SECONDS: int = 600
CALL_LIO_MAX_CONCURRENT_PER_ACCOUNT: int = 1
CALL_LIO_MAX_BODY_BYTES: int = 65_536
CALL_LIO_MAX_SINGLE_RECONNECT_PAUSE_SECONDS: float = 30.0
CALL_LIO_MAX_TOTAL_RECONNECT_PAUSE_SECONDS: float = 60.0
CALL_LIO_MAX_SINGLE_TOOL_PAUSE_SECONDS: float = 20.0
CALL_LIO_MAX_TOTAL_TOOL_PAUSE_SECONDS: float = 60.0
CALL_LIO_ZOMBIE_HEARTBEAT_TIMEOUT_SECONDS: float = 90.0
CALL_LIO_IN_FLIGHT_START_TIMEOUT_SECONDS: float = 30.0
CALL_LIO_MAX_RETAINED_ENDED_SESSIONS: int = 2_048

CallLioTrack = Literal['track1_qwen_audio_4_live', 'track2_gemini_live_1', 'track3_offline_ios26']
CallLioTransportMode = Literal['webrtc', 'ws_live']
CallLioVadMode = Literal['semantic_vad', 'push_to_talk']

SUPPORTED_CALL_LIO_TRANSPORTS: frozenset[str] = frozenset(('webrtc', 'ws_live'))
SUPPORTED_CALL_LIO_VAD_MODES: frozenset[str] = frozenset(('semantic_vad', 'push_to_talk'))

CALL_LIO_ALLOWED_TOOLS: tuple[str, ...] = (
    'search_kb_4676',
    'lookup_place_125c',
    'lookup_booking_rule_49',
    'build_showcard',
    'propose_trip_draft',
)
CALL_LIO_ALLOWED_TOOLS_SET: frozenset[str] = frozenset(CALL_LIO_ALLOWED_TOOLS)

CALL_LIO_BCP47_BY_LOCALE: Mapping[str, str] = MappingProxyType({
    'zh': 'zh-CN',
    'en': 'en-US',
    'fr': 'fr-FR',
    'ja': 'ja-JP',
    'ru': 'ru-RU',
    'es': 'es-ES',
    'ko': 'ko-KR',
    'de': 'de-DE',
})


class CallLioDisabledError(RuntimeError):
    """Raised fail-closed when ``CJ_CALL_LIO_ENABLED`` is not explicitly enabled."""


class CallLioComplianceError(ValueError):
    """Raised fail-closed when a Call Lio safety, ADR-0018/0020, or copy redline is violated."""


def is_call_lio_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Fail-closed master switch ``CJ_CALL_LIO_ENABLED`` (strictly defaults to False / 'off')."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_CALL_LIO_ENABLED)
    if raw is None:
        return False
    if type(raw) is not str:
        _AUDIT.warning('CALL_LIO_SWITCH_INVALID name=%s value_length=0 mode=fail_closed', SWITCH_CALL_LIO_ENABLED)
        return False
    norm = raw.strip().lower()
    if norm in _ENABLED_VALUES:
        return True
    if norm in _DISABLED_VALUES or norm == '':
        return False
    _AUDIT.warning(
        'CALL_LIO_SWITCH_INVALID name=%s value_length=%d mode=fail_closed',
        SWITCH_CALL_LIO_ENABLED,
        len(raw),
    )
    return False


def require_call_lio_enabled(env: Mapping[str, str] | None = None) -> None:
    if not is_call_lio_enabled(env):
        raise CallLioDisabledError('call_lio_disabled_fail_closed')


def resolve_call_lio_session_cap_micro_usd(env: Mapping[str, str] | None = None) -> int:
    """Resolve single-call micro-USD hard cap (invalid/zero explicit override fails closed to 0)."""
    source = os.environ if env is None else env
    if SWITCH_CALL_LIO_SESSION_CAP_USD not in source:
        return CALL_LIO_PER_SESSION_CAP_MICRO_USD
    raw = source.get(SWITCH_CALL_LIO_SESSION_CAP_USD)
    if raw is None or type(raw) is not str or not raw.strip():
        return 0
    try:
        parsed = usd_to_micro_usd(raw)
    except ValueError:
        return 0
    return parsed if parsed > 0 else 0


def resolve_call_lio_token_ttl_seconds(env: Mapping[str, str] | None = None) -> int:
    """Resolve short-lived WebRTC/WS ephemeral token TTL in [60, 600] seconds."""
    source = os.environ if env is None else env
    raw = source.get(SWITCH_CALL_LIO_WEBRTC_TOKEN_TTL_SECONDS)
    if raw is None or not str(raw).strip():
        return CALL_LIO_DEFAULT_TOKEN_TTL_SECONDS
    try:
        val = int(str(raw).strip())
    except ValueError:
        return CALL_LIO_DEFAULT_TOKEN_TTL_SECONDS
    return max(CALL_LIO_MIN_TOKEN_TTL_SECONDS, min(CALL_LIO_MAX_TOKEN_TTL_SECONDS, val))


# ---------------------------------------------------------------------------
# Compliance Redline Validators (Zero Medical / Zero Companionship / Zero Unlimited)
# ---------------------------------------------------------------------------

_FORBIDDEN_UNLIMITED_RE = re.compile(
    r'(?i)(?:'
    r'\bunlimited\b|'
    r'无限时长|无限通话|无限分钟|不限时长|不限分钟|畅打无限|'
    r'\billimit[eé]e?s?\b|\bilimitad[oa]s?\b|\bunbegrenzt\w*\b|'
    r'無制限|무제한|безлимит\w*'
    r')'
)

_FORBIDDEN_COMPANION_PROLONG_RE = re.compile(
    r'(?i)(?:'
    r'\bstay\s+on\s+the\s+(?:line|call|phone)\s+with\s+me\b|'
    r"\bdon['’]?t\s+hang\s+up\b|"
    r'\bkeep\s+talking\s+to\s+me\b|'
    r'\bkeep\s+me\s+company\b|'
    r'\b(?:be|act\s+as)\s+your\s+(?:girlfriend|boyfriend|lover|romantic\s+partner|emotional\s+companion)\b|'
    r'\bi\s+miss\s+you\s+so\s+much\b|'
    r'别挂电话|不要挂断|再陪我聊|多聊一会儿|做你的(?:情感伴侣|男朋|女朋|恋人)|陪聊解闷'
    r')'
)


_EMAIL_PII_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
_DATE_LIKE_RE = re.compile(r'^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$')
_PHONE_PII_RE = re.compile(r'(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{4}(?!\d)')

# Additive medical prescription / dosage frequency redlines (defense-in-depth over bilingual_meds)
_CALL_LIO_MEDICAL_EXTRA_RE = re.compile(
    r'(?i)(?:'
    r'\bprescribe(?:\s+(?:me|us|him|her|some|a|an))?\b|'
    r'\b(?:twice|three\s+times|four\s+times|\d+\s+times)\s+(?:a\s+day|daily|per\s+day)\b|'
    r'\bevery\s+\d+\s+hours?\b.*\b(?:mg|mcg|ml|tablet|tablets|pill|pills|capsule|capsules|ibuprofen|amoxicillin|antibiotic|paracetamol|acetaminophen|aspirin)\b|'
    r'\b(?:ibuprofen|amoxicillin|antibiotic|antibiotics|paracetamol|acetaminophen|aspirin|cephalosporin|azithromycin)\b.*\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g)\b|'
    r'\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml)\b.*\b(?:twice|once|three\s+times|daily|a\s+day|tablet|pill|capsule|take|ibuprofen|amoxicillin)\b|'
    r'(?:给我|帮我|请)?(?:开|买|拿|配)(?:一?些|点|盒|瓶|张)?(?:处方药?|药方|抗生素|消炎药|阿莫西林|头孢|布洛芬)|'
    r'(?:处方药)(?:阿莫西林|头孢|布洛芬|抗生素)?|'
    r'(?:每天|每日|一天|每\d+小时)(?:吃|服|服用|口服|喝|用)?(?:\d+|[一二三四五六七八九十两半]+)次|'
    r'(?:每次|一次)(?:吃|服|服用|口服|喝|用)?(?:\d+|[一二三四五六七八九十两半]+)(?:片|粒|颗|丸|袋|包|毫升|毫克|克|ml|mg|g)'
    r')'
)


def _contains_personal_phone(text: str) -> bool:
    for match in _PHONE_PII_RE.finditer(text):
        raw = match.group(0).strip()
        if _DATE_LIKE_RE.fullmatch(raw):
            continue
        digits = ''.join(ch for ch in raw if ch.isdigit())
        if len(digits) >= 8:
            return True
    return False


def assert_no_call_lio_pii(value: object, *, context: str = 'call_lio') -> None:
    """Recursively reject passports, CN IDs, Luhn cards, emails, and personal phone numbers."""
    assert_no_sensitive_data(value, context=context)

    def _walk(obj: object) -> None:
        if isinstance(obj, str):
            if _EMAIL_PII_RE.search(obj):
                raise SensitiveDataError(f'{context}: email_pii_detected')
            if _contains_personal_phone(obj):
                raise SensitiveDataError(f'{context}: phone_pii_detected')
        elif isinstance(obj, Mapping):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, (list, tuple, set, frozenset)):
            for item in obj:
                _walk(item)

    _walk(value)


def redact_call_lio_pii(text: str) -> str:
    """Scrub passports, CN IDs, Luhn cards, emails, and personal phones while preserving public hotlines."""
    if type(text) is not str:
        return ''
    out = str(redact_for_log(text))
    out = _EMAIL_PII_RE.sub('[REDACTED]', out)

    def _mask_phone(match: re.Match[str]) -> str:
        raw = match.group(0).strip()
        if _DATE_LIKE_RE.fullmatch(raw):
            return raw
        digits = ''.join(ch for ch in raw if ch.isdigit())
        if len(digits) < 8:
            return raw
        return '[REDACTED]'

    return _PHONE_PII_RE.sub(_mask_phone, out)


def sanitize_untrusted_transcript_text(text: str, *, max_chars: int = 180) -> str:
    """Safely redact PII & scrub forbidden phrases from user transcripts WITHOUT throwing on teardown."""
    if type(text) is not str or not text.strip():
        return ''
    bounded = text[:500]
    cleaned = redact_call_lio_pii(bounded)
    cleaned = _FORBIDDEN_UNLIMITED_RE.sub('[FILTERED]', cleaned)
    cleaned = _FORBIDDEN_COMPANION_PROLONG_RE.sub('[FILTERED]', cleaned)
    cleaned = _CALL_LIO_MEDICAL_EXTRA_RE.sub('[FILTERED]', cleaned)
    try:
        assert_no_medical_redline(cleaned, context='call_lio.transcript')
    except MedicalRedlineError:
        return ''
    cleaned = ' '.join(cleaned.split())
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + '…'
    return cleaned


def assert_no_forbidden_call_lio_copy(text: str, *, context: str = 'call_lio') -> None:
    """Enforce zero medical diagnosis/dosage, zero unlimited claims, and zero companionship nudges."""
    if type(text) is not str:
        raise CallLioComplianceError(f'{context}: text must be a string')
    if _FORBIDDEN_UNLIMITED_RE.search(text):
        raise CallLioComplianceError(f'{context}: forbidden unlimited-duration claim detected')
    if _FORBIDDEN_COMPANION_PROLONG_RE.search(text):
        raise CallLioComplianceError(f'{context}: forbidden emotional-companionship or call-prolongation copy')
    if _CALL_LIO_MEDICAL_EXTRA_RE.search(text):
        raise MedicalRedlineError(f'{context}: forbidden prescription or dosage guidance detected')
    assert_no_medical_redline(text, context=context)


# ---------------------------------------------------------------------------
# 8-Language Localized Copy Tables (zh / en / fr / ja / ru / es / ko / de)
# ---------------------------------------------------------------------------

CALL_LIO_TRACK_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'track1_qwen_audio_4_live': MappingProxyType({
        'zh': 'Call Lio · 全双工直连',
        'en': 'Call Lio · Direct Live',
        'fr': 'Call Lio · Direct vocal',
        'ja': 'Call Lio · ダイレクト通話',
        'ru': 'Call Lio · Прямая связь',
        'es': 'Call Lio · Voz directa',
        'ko': 'Call Lio · 실시간 직통',
        'de': 'Call Lio · Direktverbindung',
    }),
    'track2_gemini_live_1': MappingProxyType({
        'zh': 'Call Lio · 全球备轨',
        'en': 'Call Lio · Global Backup',
        'fr': 'Call Lio · Secours mondial',
        'ja': 'Call Lio · グローバル予備',
        'ru': 'Call Lio · Глобальный резерв',
        'es': 'Call Lio · Respaldo global',
        'ko': 'Call Lio · 글로벌 예비',
        'de': 'Call Lio · Global-Backup',
    }),
    'track3_offline_ios26': MappingProxyType({
        'zh': '离线端侧保底 · 免费急救卡可用',
        'en': 'On-Device Offline · Free SOS Available',
        'fr': 'Hors ligne sur appareil · SOS gratuit disponible',
        'ja': '端末オフライン保護・無料SOS利用可',
        'ru': 'Офлайн на устройстве · Бесплатный SOS доступен',
        'es': 'Sin conexión en dispositivo · SOS gratuito disponible',
        'ko': '기기 오프라인 모드 · 무료 SOS 이용 가능',
        'de': 'Offline auf dem Gerät · Kostenloses SOS verfügbar',
    }),
})

CALL_LIO_NOTICES_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'standby_30s_half_price': MappingProxyType({
        'zh': '已连续 30 秒无有效人声，已自动切入半价待机；继续说话立即恢复，满 60 秒将自动挂断省时长。',
        'en': '30 seconds of silence — switched to half-rate standby. Speak anytime to resume; auto-hangup at 60 seconds saves your minutes.',
        'fr': '30 s de silence — passage en veille demi-tarif. Parlez pour reprendre ; raccrochage auto à 60 s pour préserver vos minutes.',
        'ja': '30秒間音声がないため半額待機に切替えました。話しかけると再開し、60秒で自動終了します。',
        'ru': '30 секунд тишины — включён режим ожидания за полцены. Заговорите для продолжения; через 60 с вызов завершится автоматически.',
        'es': '30 s de silencio: modo espera a mitad de tarifa. Habla para reanudar; cuelgue automático a los 60 s para ahorrar minutos.',
        'ko': '30초간 음성이 없어 반값 대기 모드로 전환했어요. 말씀하시면 바로 재개되며 60초에 자동 종료됩니다.',
        'de': '30 Sekunden Stille – auf Halbtarif-Standby gewechselt. Sprechen Sie zum Fortsetzen; nach 60 s wird automatisch aufgelegt.',
    }),
    'auto_hangup_60s': MappingProxyType({
        'zh': '已连续 60 秒无操作，为避免浪费通话时长已自动挂断并释放会话。',
        'en': '60 seconds of inactivity — call ended automatically to protect your remaining voice minutes.',
        'fr': '60 secondes d’inactivité — appel terminé automatiquement pour protéger vos minutes restantes.',
        'ja': '60秒間操作がなかったため、残り通話時間を守るため自動的に終了しました。',
        'ru': '60 секунд бездействия — звонок завершён автоматически, чтобы сохранить оставшиеся минуты.',
        'es': '60 segundos sin actividad: llamada finalizada automáticamente para proteger tus minutos.',
        'ko': '60초간 입력이 없어 남은 통화 시간을 보호하기 위해 자동으로 종료했습니다.',
        'de': '60 Sekunden Inaktivität – Anruf automatisch beendet, um Ihre verbleibenden Minuten zu schonen.',
    }),
    'noise_suggest_push_to_talk': MappingProxyType({
        'zh': '环境较吵（>70 dB），一键切“按住说”更准更省时长。',
        'en': 'Noisy surroundings (>70 dB) — switch to Push-to-Talk for higher accuracy and lower minute usage.',
        'fr': 'Environnement bruyant (>70 dB) — passez en Appuyer pour parler pour plus de précision et économiser des minutes.',
        'ja': '周囲が騒がしいため（70 dB超）、長押し通話に切替えると正確で時間を節約できます。',
        'ru': 'Шумная обстановка (>70 дБ) — переключитесь на «Удерживать и говорить» для точности и экономии минут.',
        'es': 'Entorno ruidoso (>70 dB): cambia a Pulsar para hablar para mayor precisión y ahorrar minutos.',
        'ko': '주변 소음이 커요(>70 dB). 누르고 말하기로 전환하면 더 정확하고 시간을 아낄 수 있어요.',
        'de': 'Laute Umgebung (>70 dB) – wechseln Sie auf Drücken zum Sprechen für mehr Genauigkeit und weniger Verbrauch.',
    }),
    'wallet_insufficient_balance': MappingProxyType({
        'zh': '语音通话时长余额不足；110/120/使领馆急救求助与文字卡片永久免费，随时可用。',
        'en': 'No voice minutes remaining. Static 110/120/consulate SOS cards remain permanently free at all times.',
        'fr': 'Plus de minutes vocales disponibles. Les cartes SOS 110/120/consulat restent gratuites en permanence.',
        'ja': '通話残高が不足しています。110/120/領事館の緊急SOSカードは常に無料で利用できます。',
        'ru': 'Минуты для звонков закончились. Экстренные карточки SOS 110/120 и консульств всегда бесплатны.',
        'es': 'Sin minutos de voz disponibles. Las tarjetas SOS 110/120 y consulados siguen siendo siempre gratuitas.',
        'ko': '음성 통화 잔여 시간이 부족해요. 110/120/영사관 긴급 SOS 카드는 항상 무료로 이용할 수 있어요.',
        'de': 'Keine Sprachminuten mehr verfügbar. Statische 110/120/Konsulats-SOS-Karten bleiben dauerhaft kostenlos.',
    }),
    'budget_breaker_fallback': MappingProxyType({
        'zh': '当前云端语音通道触发安全预算保护，已切至端侧离线保底与免费急救卡。',
        'en': 'Cloud voice channel reached its safety budget limit — switched to on-device offline mode and free SOS cards.',
        'fr': 'Le canal vocal cloud a atteint sa limite de budget — passage en mode hors ligne et cartes SOS gratuites.',
        'ja': 'クラウド音声が安全予算上限に達したため、端末オフライン保護と無料SOSカードに切替えました。',
        'ru': 'Облачный голосовой канал достиг лимита безопасности — включён офлайн-режим и бесплатные карточки SOS.',
        'es': 'El canal de voz alcanzó el límite de presupuesto: cambio a modo sin conexión y tarjetas SOS gratuitas.',
        'ko': '클라우드 음성 예산 보호 한도에 도달해 기기 오프라인 모드와 무료 SOS 카드로 전환했습니다.',
        'de': 'Cloud-Sprachkanal hat das Sicherheitsbudget erreicht – Wechsel zu Offline-Modus und kostenlosen SOS-Karten.',
    }),
    'cloud_unavailable_fallback': MappingProxyType({
        'zh': '云端实时语音线路暂不可用，已切换端侧离线语音与静态急救卡保底。',
        'en': 'Cloud live voice routes are temporarily unavailable — switched to on-device offline fallback and static SOS cards.',
        'fr': 'Les voies vocales cloud sont temporairement indisponibles — bascule vers le mode hors ligne et les cartes SOS.',
        'ja': 'クラウド音声回線が一時利用できないため、端末オフラインと静的SOSカードに切替えました。',
        'ru': 'Облачные голосовые каналы временно недоступны — включён офлайн-режим и статические карточки SOS.',
        'es': 'Las rutas de voz en la nube no están disponibles temporalmente: cambio a modo sin conexión y tarjetas SOS.',
        'ko': '클라우드 실시간 음성 경로를 일시적으로 사용할 수 없어 기기 오프라인 및 정적 SOS 카드로 전환했습니다.',
        'de': 'Cloud-Sprachrouten vorübergehend nicht erreichbar – Wechsel zu Offline-Fallback und statischen SOS-Karten.',
    }),
    'session_cap_reached': MappingProxyType({
        'zh': '本次通话已达单次安全费用上限，已自动结束并生成通话纪要；急救卡片仍永久免费可用。',
        'en': 'Single-call safety cost limit reached — session ended cleanly with a summary card. Free SOS remains available.',
        'fr': 'Limite de coût par appel atteinte — session clôturée avec résumé. Les cartes SOS gratuites restent disponibles.',
        'ja': '1回あたりの安全上限に達したため通話を終了し要約を保存しました。無料SOSは引き続き利用できます。',
        'ru': 'Достигнут лимит стоимости одного звонка — сеанс завершён со сводкой. Бесплатный SOS остаётся доступен.',
        'es': 'Se alcanzó el límite de coste por llamada: sesión cerrada con resumen. El SOS gratuito sigue disponible.',
        'ko': '단일 통화 안전 비용 한도에 도달해 요약을 저장하고 종료했습니다. 무료 SOS는 계속 이용 가능합니다.',
        'de': 'Kostenlimit für einen Einzelanruf erreicht – Sitzung mit Zusammenfassung beendet. Kostenloses SOS bleibt verfügbar.',
    }),
})

SOS_TITLE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '中国紧急求助卡（永久免费）',
    'en': 'China Emergency SOS Card (Always Free)',
    'fr': 'Carte d’urgence SOS Chine (toujours gratuite)',
    'ja': '中国緊急SOSカード（永久無料）',
    'ru': 'Экстренная карточка SOS в Китае (всегда бесплатно)',
    'es': 'Tarjeta de emergencia SOS China (siempre gratis)',
    'ko': '중국 긴급 SOS 카드 (영구 무료)',
    'de': 'China-Notfallkarte SOS (dauerhaft kostenlos)',
})

SOS_GUIDANCE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '遇紧急情况请直接拨打 110（报警）、120（医疗急救）、119（火警）、122（交通事故），领事保护拨打 12308 或联系本国驻华使领馆。此求助卡永久免费，不受余额限制。',
    'en': 'For emergencies in China dial 110 (Police), 120 (Ambulance), 119 (Fire), or 122 (Traffic). For consular help contact your embassy/consulate in China or 12308 (MFA) / 12367 (Immigration). Always free regardless of voice balance.',
    'fr': 'En cas d’urgence en Chine, appelez le 110 (police), 120 (ambulance), 119 (pompiers) ou 122 (route). Contactez votre ambassade/consulat ou le 12308 / 12367. Toujours gratuit, même avec un solde nul.',
    'ja': '中国での緊急時は110（警察）、120（救急）、119（消防）、122（交通）へ直接発信してください。領事支援は在華大使館・領事館または12308／12367へ。残高ゼロでも常に無料です。',
    'ru': 'При экстренной ситуации в Китае звоните 110 (полиция), 120 (скорая), 119 (пожарные), 122 (ДТП). Для консульской помощи обратитесь в посольство/консульство или 12308 / 12367. Всегда бесплатно при любом балансе.',
    'es': 'En emergencias en China llama al 110 (policía), 120 (ambulancia), 119 (bomberos) o 122 (tráfico). Para ayuda consular contacta con tu embajada/consulado o 12308 / 12367. Siempre gratis sin saldo.',
    'ko': '중국 긴급 상황 시 110(경찰), 120(응급의료), 119(화재), 122(교통사고)로 바로 전화하세요. 영사 지원은 주중 대사관·영사관 또는 12308 / 12367로 연락하세요. 잔액이 0이어도 항상 무료입니다.',
    'de': 'Wählen Sie in China im Notfall 110 (Polizei), 120 (Rettungsdienst), 119 (Feuerwehr) oder 122 (Verkehr). Für konsularische Hilfe kontaktieren Sie Ihre Botschaft/Ihr Konsulat oder 12308 / 12367. Auch bei Nullguthaben dauerhaft kostenlos.',
})

SOS_SHOWCARD_ZH = '您好，我是外国旅客，遇到紧急情况，请帮我拨打 120 急救或 110 报警并告知当前地址。谢谢！'

_SOS_HOTLINES: tuple[Mapping[str, object], ...] = (
    MappingProxyType({
        'number': '110',
        'category': 'police',
        'label': MappingProxyType({
            'zh': '报警求助（公安）', 'en': 'Police Emergency', 'fr': 'Police', 'ja': '警察（110）',
            'ru': 'Полиция', 'es': 'Policía', 'ko': '경찰 신고', 'de': 'Polizei',
        }),
    }),
    MappingProxyType({
        'number': '120',
        'category': 'medical_ambulance',
        'label': MappingProxyType({
            'zh': '医疗急救（救护车）', 'en': 'Medical Ambulance', 'fr': 'Ambulance / SAMU', 'ja': '救急車（120）',
            'ru': 'Скорая медицинская помощь', 'es': 'Ambulancia médica', 'ko': '응급 구급차', 'de': 'Rettungsdienst',
        }),
    }),
    MappingProxyType({
        'number': '119',
        'category': 'fire',
        'label': MappingProxyType({
            'zh': '火警救援', 'en': 'Fire Emergency', 'fr': 'Pompiers', 'ja': '消防（119）',
            'ru': 'Пожарная служба', 'es': 'Bomberos', 'ko': '화재 신고', 'de': 'Feuerwehr',
        }),
    }),
    MappingProxyType({
        'number': '122',
        'category': 'traffic',
        'label': MappingProxyType({
            'zh': '交通事故报警', 'en': 'Traffic Accident', 'fr': 'Urgence routière', 'ja': '交通事故（122）',
            'ru': 'Дорожная полиция', 'es': 'Accidente de tráfico', 'ko': '교통사고 신고', 'de': 'Verkehrsunfall',
        }),
    }),
    MappingProxyType({
        'number': '12308',
        'category': 'consular',
        'label': MappingProxyType({
            'zh': '外交部领事保护热线 / 驻华使领馆', 'en': 'Consular Protection (MFA 12308 / Embassy)',
            'fr': 'Protection consulaire (12308 / Ambassade)', 'ja': '領事保護・大使館案内（12308）',
            'ru': 'Консульская помощь (12308 / Посольство)', 'es': 'Protección consular (12308 / Embajada)',
            'ko': '영사 보호 / 대사관 안내 (12308)', 'de': 'Konsularhilfe (12308 / Botschaft)',
        }),
    }),
    MappingProxyType({
        'number': '12367',
        'category': 'immigration',
        'label': MappingProxyType({
            'zh': '国家移民管理局出入境服务热线', 'en': 'China Immigration Hotline (NIA 12367)',
            'fr': 'Service immigration Chine (NIA 12367)', 'ja': '中国出入国管理ホットライン（12367）',
            'ru': 'Горячая линия миграции КНР (12367)', 'es': 'Línea de inmigración China (12367)',
            'ko': '중국 출입국 관리 핫라인 (12367)', 'de': 'Einwanderungs-Hotline China (12367)',
        }),
    }),
)


def build_static_sos_card(locale: str = 'en') -> dict[str, object]:
    """Return the permanently free, offline-safe China SOS emergency card (never gated by wallet/budget)."""
    loc = normalize_voice_lens_locale(locale)
    card: dict[str, object] = {
        'schema': 'g2c.call_lio_sos_card.v1',
        'always_free': True,
        'bypasses_wallet_zero': True,
        'bypasses_budget_breaker': True,
        'requires_cloud_call': False,
        'training_ineligible': True,
        'locale': loc,
        'title': SOS_TITLE_I18N[loc],
        'guidance': SOS_GUIDANCE_I18N[loc],
        'showcard_zh': SOS_SHOWCARD_ZH,
        'hotlines': [
            {
                'number': str(item['number']),
                'category': str(item['category']),
                'label': str(item['label'][loc]),  # type: ignore[index]
            }
            for item in _SOS_HOTLINES
        ],
    }
    assert_no_forbidden_call_lio_copy(str(card['guidance']), context='call_lio.sos_guidance')
    assert_no_forbidden_call_lio_copy(SOS_SHOWCARD_ZH, context='call_lio.sos_showcard')
    return card


# ---------------------------------------------------------------------------
# VoiceWalletPort Protocol & Reference In-Memory Adapter (Zero Conflict w/ Track A)
# ---------------------------------------------------------------------------

def compute_billable_wallet_seconds(*, active_seconds: int, standby_seconds: int) -> int:
    """Compute exact integer wallet seconds (active = 1x, half-price standby = ceil(standby / 2))."""
    if type(active_seconds) is not int or active_seconds < 0:
        raise ValueError('active_seconds must be a non-negative integer')
    if type(standby_seconds) is not int or standby_seconds < 0:
        raise ValueError('standby_seconds must be a non-negative integer')
    return active_seconds + ((standby_seconds + 1) // 2)


def _ensure_utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('datetime must be timezone-aware')
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class VoiceWalletBalance:
    """Account voice-minute bucket snapshot aligned with Migration 0088 ``cj_voice_wallets``."""

    account_id: str
    free_seconds_remaining: int = 0
    pass_seconds_remaining: int = 0
    pass_expires_at: datetime | None = None
    topup_seconds_remaining: int = 0
    topup_expires_at: datetime | None = None

    def __post_init__(self) -> None:
        if type(self.account_id) is not str or not self.account_id.strip():
            raise ValueError('account_id must be non-empty')
        for field_name, val in (
            ('free_seconds_remaining', self.free_seconds_remaining),
            ('pass_seconds_remaining', self.pass_seconds_remaining),
            ('topup_seconds_remaining', self.topup_seconds_remaining),
        ):
            if type(val) is not int or val < 0:
                raise ValueError(f'{field_name} must be a non-negative integer')
        if self.pass_expires_at is not None:
            _ensure_utc(self.pass_expires_at)
        if self.topup_expires_at is not None:
            _ensure_utc(self.topup_expires_at)

    def effective_pass_seconds(self, now: datetime | None = None) -> int:
        if self.pass_seconds_remaining <= 0:
            return 0
        if self.pass_expires_at is not None and _ensure_utc(now) >= _ensure_utc(self.pass_expires_at):
            return 0
        return self.pass_seconds_remaining

    def effective_topup_seconds(self, now: datetime | None = None) -> int:
        if self.topup_seconds_remaining <= 0:
            return 0
        if self.topup_expires_at is not None and _ensure_utc(now) >= _ensure_utc(self.topup_expires_at):
            return 0
        return self.topup_seconds_remaining

    def total_remaining_seconds(self, now: datetime | None = None) -> int:
        ref = _ensure_utc(now)
        return self.free_seconds_remaining + self.effective_pass_seconds(ref) + self.effective_topup_seconds(ref)

    def single_call_cap_seconds(self, now: datetime | None = None) -> int:
        """Enforce spec free_trial 2-minute single-call cap when no active pass/topup exists."""
        ref = _ensure_utc(now)
        paid = self.effective_pass_seconds(ref) + self.effective_topup_seconds(ref)
        total = self.free_seconds_remaining + paid
        if total <= 0:
            return 0
        if paid == 0:
            return min(self.free_seconds_remaining, CALL_LIO_FREE_TRIAL_SINGLE_CALL_MAX_SECONDS)
        return min(total, CALL_LIO_DEFAULT_MAX_SESSION_SECONDS)


@dataclass(frozen=True)
class VoiceSessionSettlement:
    """Zero-audio, zero-PII call session billing settlement aligned with ``cj_voice_sessions``."""

    call_session_id: str
    account_id: str
    active_seconds: int
    standby_seconds: int
    billable_wallet_seconds: int
    track: CallLioTrack
    micro_usd_cost: int
    end_reason: str
    settled_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if type(self.call_session_id) is not str or not self.call_session_id.strip():
            raise ValueError('call_session_id must be non-empty')
        if type(self.account_id) is not str or not self.account_id.strip():
            raise ValueError('account_id must be non-empty')
        for name, val in (
            ('active_seconds', self.active_seconds),
            ('standby_seconds', self.standby_seconds),
            ('billable_wallet_seconds', self.billable_wallet_seconds),
            ('micro_usd_cost', self.micro_usd_cost),
        ):
            if type(val) is not int or val < 0:
                raise ValueError(f'{name} must be a non-negative integer')
        if type(self.end_reason) is not str or not self.end_reason.strip() or len(self.end_reason) > 64:
            raise ValueError('end_reason must be a short non-empty string')
        assert_no_sensitive_data({'end_reason': self.end_reason}, context='call_lio.settlement')
        _ensure_utc(self.settled_at)


@dataclass(frozen=True)
class VoiceWalletDebitResult:
    debited_seconds: int
    from_free_seconds: int
    from_pass_seconds: int
    from_topup_seconds: int
    remaining_total_seconds: int
    idempotent_replay: bool = False


@runtime_checkable
class VoiceWalletPort(Protocol):
    """Port protocol decoupling Call Lio backend from Track A's Postgres ``voice_wallet.py``."""

    def get_balance(self, account_id: str, *, now: datetime | None = None) -> VoiceWalletBalance:
        ...

    def settle_call_session(self, settlement: VoiceSessionSettlement) -> VoiceWalletDebitResult:
        ...


class InMemoryVoiceWalletAdapter:
    """Thread-safe reference ``VoiceWalletPort`` implementing exact 0088 deduction priority & idempotency."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wallets: dict[str, VoiceWalletBalance] = {}
        self._settled_results: dict[str, VoiceWalletDebitResult] = {}
        self._session_audit_log: list[VoiceSessionSettlement] = []

    def set_balance(self, balance: VoiceWalletBalance) -> None:
        with self._lock:
            self._wallets[balance.account_id] = balance

    def get_balance(self, account_id: str, *, now: datetime | None = None) -> VoiceWalletBalance:
        _ensure_utc(now)
        with self._lock:
            existing = self._wallets.get(account_id)
            if existing is None:
                return VoiceWalletBalance(account_id=account_id)
            return existing

    def settle_call_session(self, settlement: VoiceSessionSettlement) -> VoiceWalletDebitResult:
        with self._lock:
            prior = self._settled_results.get(settlement.call_session_id)
            if prior is not None:
                return VoiceWalletDebitResult(
                    debited_seconds=prior.debited_seconds,
                    from_free_seconds=prior.from_free_seconds,
                    from_pass_seconds=prior.from_pass_seconds,
                    from_topup_seconds=prior.from_topup_seconds,
                    remaining_total_seconds=prior.remaining_total_seconds,
                    idempotent_replay=True,
                )

            cur = self._wallets.get(settlement.account_id, VoiceWalletBalance(account_id=settlement.account_id))
            ref = _ensure_utc(settlement.settled_at)
            need = settlement.billable_wallet_seconds

            # Deduction priority (Spec §2.3): free_trial -> trip_pass_grant -> iap_topup
            from_free = min(cur.free_seconds_remaining, need)
            need -= from_free
            new_free = cur.free_seconds_remaining - from_free

            avail_pass = cur.effective_pass_seconds(ref)
            from_pass = min(avail_pass, need)
            need -= from_pass
            new_pass = max(0, avail_pass - from_pass)

            avail_topup = cur.effective_topup_seconds(ref)
            from_topup = min(avail_topup, need)
            need -= from_topup
            new_topup = max(0, avail_topup - from_topup)

            updated = VoiceWalletBalance(
                account_id=cur.account_id,
                free_seconds_remaining=new_free,
                pass_seconds_remaining=new_pass,
                pass_expires_at=cur.pass_expires_at,
                topup_seconds_remaining=new_topup,
                topup_expires_at=cur.topup_expires_at,
            )
            self._wallets[cur.account_id] = updated

            result = VoiceWalletDebitResult(
                debited_seconds=from_free + from_pass + from_topup,
                from_free_seconds=from_free,
                from_pass_seconds=from_pass,
                from_topup_seconds=from_topup,
                remaining_total_seconds=updated.total_remaining_seconds(ref),
                idempotent_replay=False,
            )
            self._settled_results[settlement.call_session_id] = result
            self._session_audit_log.append(settlement)
            return result

    def audit_sessions(self) -> tuple[VoiceSessionSettlement, ...]:
        with self._lock:
            return tuple(self._session_audit_log)


# ---------------------------------------------------------------------------
# Frozen Machine-Readable Contract for Call Lio Control Plane
# ---------------------------------------------------------------------------

CALL_LIO_PROTOCOL_V1: Mapping[str, object] = MappingProxyType({
    'schema': 'g2c.call_lio_protocol.v1',
    'checked_on': '2026-12-31',
    'audio_media_proxied': False,
    'raw_audio_stored': False,
    'tracks': MappingProxyType({
        'track1_qwen_audio_4_live': MappingProxyType({
            'model': QWEN_AUDIO_4_LIVE_MODEL,
            'ws_live_path': QWEN_LIVE_WS_PATH,
            'webrtc_token_path': QWEN_WEBRTC_TOKEN_PATH,
            'overseas_region': 'ap-southeast-1',
            'cn_compliance_region': 'cn-beijing',
            'standby_after_seconds': int(CALL_LIO_STANDBY_SILENCE_SECONDS),
            'standby_rate_multiplier': 0.5,
            'auto_hangup_after_seconds': int(CALL_LIO_AUTO_HANGUP_SECONDS),
        }),
        'track2_gemini_live_1': MappingProxyType({
            'model': GEMINI_LIVE_BIDI_MODEL,
            'api_version': GEMINI_LIVE_API_VERSION,
            'store': False,
            'overseas_only': True,
        }),
        'track3_offline_ios26': MappingProxyType({
            'engine': 'apple-speech-analyzer-ios26',
            'min_ios_version': '26.0',
            'static_sos_always_free': True,
        }),
    }),
    'allowed_tools': CALL_LIO_ALLOWED_TOOLS,
    'aigc_provenance_defaults': MappingProxyType({
        'Label': AIGC_STANDARD_LABEL,
        'ContentProducer': AIGC_CONTENT_PRODUCER,
        'ReservedCode1': AIGC_EU_AI_ACT_CODE,
        'training_ineligible': True,
    }),
})
