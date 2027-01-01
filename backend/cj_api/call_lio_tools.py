"""Client-mode Harness v4 deterministic tool callback bridge for Call Lio (Build 115-B, #2969).

Security, grounding & compliance invariants:
  - Closed 5-tool allowlist ONLY:
      1. ``search_kb_4676`` (local verified domain KB + grounding safety notices)
      2. ``lookup_place_125c`` (``cj_fact.places`` official place catalog across all loaded cities)
      3. ``lookup_booking_rule_49`` (``cj_fact.attraction`` 49 venues + ADR-0018 30 official-only guard)
      4. ``build_showcard`` (taxi/restaurant/allergy Chinese large-text ShowCard, zero medical redline)
      5. ``propose_trip_draft`` (STRICTLY draft-only with ``draft_id``; NEVER mutates trip storage!)
    Any tool outside this allowlist fails closed with ``CallLioToolNotAllowedError``.
  - Dual-channel response on EVERY tool call:
      * ``spoken_summary``: 1–2 concise natural spoken sentences in the traveler's 8-lang locale,
        strictly sanitized to contain ZERO internal audit tokens, ZERO internal IDs, and ZERO URLs.
      * ``visual_blocks``: structured State-2 half-screen drawer card payloads synced to the client.
  - Zero network calls, strict ADR-0020 vendor allowlist, zero medical diagnosis/dosage, zero PII.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import secrets
from types import MappingProxyType
from typing import Any, Literal, Mapping, Sequence
import unicodedata
from zoneinfo import ZoneInfo

from cj_fact import attraction as cj_attraction
from cj_fact import places as cj_places
from cj_fact.policy import FactFailure

from . import domain_knowledge as dk
from . import kb_harness_bridge as kb_bridge
from .call_lio_audio_context import (
    VOICE_ALLERGEN_SAFETY_DECLARATION_I18N,
    compose_voice_reply_with_reserved_safety,
    get_voice_medical_safety_declaration,
    resolve_voice_emergency_number,
)
from .call_lio_config import (
    CALL_LIO_ALLOWED_TOOLS,
    CALL_LIO_ALLOWED_TOOLS_SET,
    CallLioComplianceError,
    assert_no_call_lio_pii,
    assert_no_forbidden_call_lio_copy,
    redact_call_lio_pii,
)
from .commerce.affiliate.links import match_official_only
from .commerce.pharmacy.bilingual_meds import MedicalRedlineError, assert_no_medical_redline
from .lio_allergy_card import ALLERGENS as CLOSED_ALLERGENS, ZH as ALLERGY_CARD_ZH_TEMPLATE
from .lio_harness.trip_edit import REPLIES_BY_LOCALE as TRIP_EDIT_REPLIES_BY_LOCALE
from .voice_lens_i18n import (
    ALLERGEN_CROSS_CONTAMINATION_I18N,
    OTC_NON_CLINICAL_WARNING_I18N,
    normalize_voice_lens_locale,
)

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')
_SAFE_CALL_ID_RE = re.compile(r'^[A-Za-z0-9_.-]{1,96}\Z', re.ASCII)

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class CallLioToolError(ValueError):
    """Base error for Call Lio deterministic tool callback bridge."""


class CallLioToolNotAllowedError(PermissionError):
    """Raised fail-closed when a caller invokes any tool outside the 5-tool allowlist."""


class CallLioToolValidationError(CallLioToolError):
    """Raised fail-closed on malformed, oversized, or unsafe tool arguments."""


# ---------------------------------------------------------------------------
# Spoken Summary Sanitizer (0 Internal Audit Words / 0 IDs / 0 Raw URLs)
# ---------------------------------------------------------------------------

_RAW_URL_RE = re.compile(
    r'(?i)(?:'
    r'https?://\S+|www\.\S+|mailto:\S+|tel:\S+|'
    r'\b(?:[a-z0-9-]+\.)+(?:gov\.cn|org\.cn|com\.cn|edu\.cn|cn|com|org|net|space|io|app)(?:/\S*)?\b'
    r')'
)
_INTERNAL_ID_RE = re.compile(
    r'(?:'
    r'(?i:\b(?:pl|tour|wp|draft|vls|clio|med|kb\d+)_[a-z0-9_-]+\b)|'
    r'(?i:\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)|'
    r'\b[a-z0-9]+_[a-z0-9]+(?:_[a-z0-9]+)+\b|'
    r'\b[a-z][a-z0-9_-]{1,30}\.[a-z0-9_-]*(?:[_-][a-z0-9_-]+)+(?:\.[a-z0-9_-]+)*\b|'
    r'\b[a-z][a-z0-9_-]{1,30}\.[a-z][a-z0-9_-]{1,30}\.[a-z0-9_-]{1,40}\b'
    r')'
)
_INTERNAL_AUDIT_WORD_RE = re.compile(
    r'(?i)(?:'
    r'\bADR[-_ ]?00\d{2}\b|'
    r'\[(?:Official\s+Fact|Community\s+Experience|EXPIRED|Official-Only|REDACTED|FILTERED)[^\]]*\]|'
    r'\b(?:REDACTED|FILTERED)\b|'
    r'\b(?:S1|S2|S3)\b|'
    r'\bKB[-_ ]?\d+\b|'
    r'\bBM25F?\b|'
    r'\bRecall@\d+\b|'
    r'\b(?:official_fact|community_experience|official_only(?:_venue)?|partner_links|'
    r'source_tier|evidence_level|training_ineligible|micro_usd|persisted_to_trip|'
    r'track1_qwen\w*|track2_gemini\w*|track3_\w*|Harness\s*v?\d*|GB\s*45438(?:-2025)?|EU[- ]AI[- ]ACT[^\s]*)\b'
    r')'
)
_SENTENCE_SPLIT_RE = re.compile(
    r'(?<!\bSt\.)(?<!\bMt\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bNo\.)(?<!\bMrs\.)(?:(?<=[.!?])\s+|(?<=[。！？])\s*)'
)

_SPOKEN_FALLBACK_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '已为你整理好关键信息，请查看屏幕上的详情卡片。',
    'en': 'I pulled up the verified details on your screen card.',
    'fr': 'J’ai affiché les informations vérifiées sur la carte à l’écran.',
    'ja': '確認済みの詳細を画面カードに表示しました。',
    'ru': 'Проверенные сведения уже открыты на карточке на экране.',
    'es': 'He mostrado los detalles verificados en la tarjeta de tu pantalla.',
    'ko': '확인된 정보를 화면 카드에 정리해 띄워 드렸어요.',
    'de': 'Die geprüften Angaben sind jetzt auf der Karte auf Ihrem Bildschirm zu sehen.',
})

_SPOKEN_MEDICAL_CAUTION_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '健康或用药问题请直接咨询执业医师或药师，紧急情况请立即拨打 120。',
    'en': 'For health or medication questions, please consult a licensed doctor or pharmacist, and dial 120 in an emergency.',
    'fr': 'Pour toute question de santé ou de médicament, consultez un médecin ou un pharmacien agréé et appelez le 120 en cas d’urgence.',
    'ja': '健康やお薬のご相談は医師・薬剤師にご確認いただき、緊急時は120番へお電話ください。',
    'ru': 'По вопросам здоровья и лекарств обратитесь к врачу или фармацевту, а в экстренном случае звоните 120.',
    'es': 'Para consultas de salud o medicamentos acude a un médico o farmacéutico, y marca el 120 en emergencias.',
    'ko': '건강이나 복약 문의는 의사나 약사에게 직접 확인하시고, 응급 상황에는 즉시 120으로 전화하세요.',
    'de': 'Bitte wenden Sie sich bei Gesundheits- oder Arzneifragen an einen Arzt oder Apotheker und wählen Sie im Notfall 120.',
})


def _strip_controls(text: str) -> str:
    cleaned = ''.join(' ' if ch in '\r\n\t\v\f\u0085\u2028\u2029' else ch for ch in text)
    cleaned = ''.join(ch for ch in cleaned if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return ' '.join(cleaned.split())


def _clean_spoken_fragment(raw_text: str, *, preserve_french_spacing: bool = False) -> str:
    text = _strip_controls(redact_call_lio_pii(raw_text))
    text = _RAW_URL_RE.sub('', text)
    text = _INTERNAL_AUDIT_WORD_RE.sub('', text)
    text = _INTERNAL_ID_RE.sub('', text)
    text = re.sub(r'[<>[\]{}|`]+', ' ', text)
    text = re.sub(r'\(\s*\)', '', text)
    if not preserve_french_spacing:
        text = re.sub(r'\s+([,.;:!?])', r'\1', text)
    return ' '.join(text.split()).strip(' -·:;,')


def sanitize_spoken_summary(
    raw_text: str,
    *,
    locale: str = 'en',
    mandatory_safety_tail: str | None = None,
) -> str:
    """Enforce concise natural spoken summary with 0 URLs, 0 internal IDs, 0 audit terms,
    and 0% truncation of any ``mandatory_safety_tail`` (RT-05 reserved safety budget)."""
    loc = normalize_voice_lens_locale(locale)
    clean_tail = (
        _clean_spoken_fragment(mandatory_safety_tail, preserve_french_spacing=(loc == 'fr'))
        if isinstance(mandatory_safety_tail, str) and mandatory_safety_tail.strip()
        else ''
    )

    if type(raw_text) is not str or not raw_text.strip():
        base = _SPOKEN_FALLBACK_I18N[loc] if not clean_tail else ''
    else:
        base = _clean_spoken_fragment(raw_text)
        if not base and not clean_tail:
            base = _SPOKEN_FALLBACK_I18N[loc]

    max_len = 220 if loc in ('zh', 'ja', 'ko') else 320
    if clean_tail:
        # Reserve full safety budget FIRST so emergency numbers (120/999) and non-clinical boundaries are 0% clipped.
        body_sents = [s.strip() for s in _SENTENCE_SPLIT_RE.split(base) if s.strip()] if base else []
        if len(body_sents) > 1:
            base = body_sents[0]
        text = compose_voice_reply_with_reserved_safety(
            base,
            locale=loc,
            mandatory_safety_tail=clean_tail,
            max_chars=max(max_len, len(clean_tail) + 120),
        )
    else:
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(base) if s.strip()]
        if len(sentences) > 2:
            joiner = '' if loc in ('zh', 'ja') else ' '
            text = joiner.join(sentences[:2])
        else:
            text = base
        if len(text) > max_len:
            text = text[: max_len - 1].rstrip(' ,;:') + ('。' if loc in ('zh', 'ja') else '.')

    assert_no_forbidden_call_lio_copy(text, context='call_lio.spoken_summary')
    return text


# ---------------------------------------------------------------------------
# RT-07 / RT-26 / RT-05 Complete 8-Language Structured Tables
# ---------------------------------------------------------------------------

_SAFETY_NOTICE_TITLE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '重要安全提示',
    'en': 'Important Safety Notice',
    'fr': 'Avis de sécurité important',
    'ja': '重要な安全案内',
    'ru': 'Важное предупреждение',
    'es': 'Aviso importante de seguridad',
    'ko': '중요 안전 안내',
    'de': 'Wichtiger Sicherheitshinweis',
})

_WEEKDAYS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'monday': MappingProxyType({
        'zh': '周一', 'en': 'Monday', 'fr': 'lundi', 'ja': '月曜',
        'ru': 'понедельник', 'es': 'lunes', 'ko': '월요일', 'de': 'Montag',
    }),
    'tuesday': MappingProxyType({
        'zh': '周二', 'en': 'Tuesday', 'fr': 'mardi', 'ja': '火曜',
        'ru': 'вторник', 'es': 'martes', 'ko': '화요일', 'de': 'Dienstag',
    }),
    'wednesday': MappingProxyType({
        'zh': '周三', 'en': 'Wednesday', 'fr': 'mercredi', 'ja': '水曜',
        'ru': 'среду', 'es': 'miércoles', 'ko': '수요일', 'de': 'Mittwoch',
    }),
    'thursday': MappingProxyType({
        'zh': '周四', 'en': 'Thursday', 'fr': 'jeudi', 'ja': '木曜',
        'ru': 'четверг', 'es': 'jueves', 'ko': '목요일', 'de': 'Donnerstag',
    }),
    'friday': MappingProxyType({
        'zh': '周五', 'en': 'Friday', 'fr': 'vendredi', 'ja': '金曜',
        'ru': 'пятницу', 'es': 'viernes', 'ko': '금요일', 'de': 'Freitag',
    }),
    'saturday': MappingProxyType({
        'zh': '周六', 'en': 'Saturday', 'fr': 'samedi', 'ja': '土曜',
        'ru': 'субботу', 'es': 'sábado', 'ko': '토요일', 'de': 'Samstag',
    }),
    'sunday': MappingProxyType({
        'zh': '周日', 'en': 'Sunday', 'fr': 'dimanche', 'ja': '日曜',
        'ru': 'воскресенье', 'es': 'domingo', 'ko': '일요일', 'de': 'Sonntag',
    }),
})

_BOOKING_NOT_REQUIRED_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '{venue}常规入馆免预约，无需提前抢票',
    'en': '{venue} does not require advance booking for general entry',
    'fr': '{venue} ne nécessite aucune réservation préalable pour l’entrée générale',
    'ja': '{venue}の通常入場は事前予約不要です',
    'ru': 'Для обычного входа в {venue} предварительная бронь не требуется',
    'es': '{venue} no requiere reserva previa para la entrada general',
    'ko': '{venue} 일반 입장은 사전 예약이 필요 없습니다',
    'de': 'Für den regulären Eintritt in {venue} ist keine Vorabbuchung erforderlich',
})

_BOOKING_OR_ONSITE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '{venue}支持线上提前预约或现场购票入园',
    'en': '{venue} supports advance booking or on-site entry',
    'fr': '{venue} propose la réservation en ligne ou l’entrée sur place',
    'ja': '{venue}は事前予約または当日入場に対応しています',
    'ru': '{venue} допускает онлайн-бронирование или вход на месте',
    'es': '{venue} admite reserva anticipada o entrada presencial',
    'ko': '{venue}은(는) 사전 예약 또는 현장 입장이 모두 가능합니다',
    'de': '{venue} bietet Vorabbuchung oder Eintritt vor Ort',
})

_BOOKING_REQUIRED_GENERIC_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '{venue}需要提前实名预约',
    'en': '{venue} requires advance booking',
    'fr': '{venue} nécessite une réservation préalable',
    'ja': '{venue}は事前予約が必要です',
    'ru': 'Для посещения {venue} требуется предварительная бронь',
    'es': '{venue} requiere reserva anticipada',
    'ko': '{venue}은(는) 사전 예약이 필요합니다',
    'de': 'Für {venue} ist eine Vorabbuchung erforderlich',
})

_BOOKING_OPENS_AHEAD_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '提前 {days} 天放票',
    'en': 'opens {days} days ahead',
    'fr': 'ouvre {days} jours à l’avance',
    'ja': '{days}日前から予約受付開始',
    'ru': 'бронирование открывается за {days} дн.',
    'es': 'abre con {days} días de antelación',
    'ko': '{days}일 전부터 예매 오픈',
    'de': 'öffnet {days} Tage im Voraus',
})

_BOOKING_RELEASE_TIME_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '每日 {time} 放票',
    'en': 'at {time}',
    'fr': 'à {time}',
    'ja': '{time} 発売',
    'ru': 'в {time}',
    'es': 'a las {time}',
    'ko': '{time} 오픈',
    'de': 'um {time}',
})

_BOOKING_CLOSED_PREFIX_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '闭馆日：{days}',
    'en': 'closed on {days}',
    'fr': 'fermé le {days}',
    'ja': '休館日：{days}',
    'ru': 'выходной: {days}',
    'es': 'cerrado los {days}',
    'ko': '휴관일: {days}',
    'de': 'geschlossen am {days}',
})

_BOOKING_OPEN_HOLIDAYS_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '法定节假日照常开放',
    'en': 'open on public holidays',
    'fr': 'ouvert les jours fériés',
    'ja': '祝日は開館',
    'ru': 'открыто в государственные праздники',
    'es': 'abierto en festivos oficiales',
    'ko': '공휴일 정상 개관',
    'de': 'an Feiertagen geöffnet',
})

_BOOKING_SPECIAL_EXHIBITION_OFFICIAL_ONLY_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '特展项目仅支持官方渠道预约（零佣金），请勿通过加价代购渠道购票。',
    'en': 'Special exhibitions are booked via the official channel only with 0% commission.',
    'fr': 'Les expositions temporaires se réservent uniquement sur le canal officiel (0 % de commission).',
    'ja': '特別展は公式チャネル限定予約（手数料ゼロ）です。代理購入は不要です。',
    'ru': 'Спецвыставки бронируются только через официальный канал без комиссии (0%).',
    'es': 'Las exposiciones especiales se reservan solo por el canal oficial con 0 % de comisión.',
    'ko': '특별전은 공식 채널에서만 예약 가능하며 수수료는 0%입니다.',
    'de': 'Sonderausstellungen sind ausschließlich über den offiziellen Kanal mit 0 % Provision buchbar.',
})

_BOOKING_STALE_CHANNEL_LEAD_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '{venue}请通过官方渠道「{channel}」核实出发前最新放票与开放规则。',
    'en': 'For {venue}, check the official channel {channel} before departure for current hours and release rules.',
    'fr': 'Pour {venue}, vérifiez le canal officiel {channel} avant le départ pour les règles actuelles.',
    'ja': '{venue}の最新ルールは出発前に公式チャネル「{channel}」でご確認ください。',
    'ru': 'Для {venue} перед поездкой проверьте актуальные правила на официальном канале {channel}.',
    'es': 'Para {venue}, consulta el canal oficial {channel} antes de viajar para ver las normas vigentes.',
    'ko': '{venue}의 최신 운영 및 예매 규칙은 출발 전 공식 채널({channel})에서 확인해 주세요.',
    'de': 'Prüfen Sie für {venue} vor Abreise den offiziellen Kanal {channel} für aktuelle Regeln.',
})

_BOOKING_STALE_GENERIC_LEAD_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '{venue}的放票与开放规则需在出发前通过官方渠道核实。',
    'en': 'Check the official channel for {venue} before departure to confirm current rules.',
    'fr': 'Vérifiez le canal officiel de {venue} avant le départ pour les règles en vigueur.',
    'ja': '{venue}の最新ルールは出発前に公式チャネルでご確認ください。',
    'ru': 'Проверьте официальный канал {venue} перед поездкой для актуальных правил.',
    'es': 'Verifica el canal oficial de {venue} antes de salir para confirmar las normas actuales.',
    'ko': '{venue}의 최신 규칙은 출발 전 공식 채널에서 확인해 주세요.',
    'de': 'Prüfen Sie vor Abreise den offiziellen Kanal von {venue} für aktuelle Regeln.',
})

_PHARMACY_SAFE_FALLBACK_LEAD_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '在当地药店可直接出示外包装或向执业药师说明情况以核对适用药品。',
    'en': 'At a local pharmacy, show your symptom notes or box labels directly to a licensed pharmacist.',
    'fr': 'En pharmacie, présentez vos besoins directement à un pharmacien agréé.',
    'ja': '薬局では薬剤師に症状や外箱表示を直接見せて確認してください。',
    'ru': 'В аптеке покажите описание симптомов или упаковку напрямую лицензированному фармацевту.',
    'es': 'En la farmacia, consulta directamente con un farmacéutico colegiado mostrando tus notas.',
    'ko': '약국에서는 약사에게 증상이나 약품 포장을 직접 보여주고 확인하세요.',
    'de': 'Zeigen Sie in der Apotheke Ihre Angaben direkt einer Apothekerin oder einem Apotheker.',
})

_ALLERGEN_LABELS_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'allergy:peanut': MappingProxyType({'zh': '花生', 'en': 'Peanut', 'fr': 'Arachide', 'ja': 'ピーナッツ', 'ru': 'Арахис', 'es': 'Cacahuete', 'ko': '땅콩', 'de': 'Erdnuss'}),
    'allergy:tree_nut': MappingProxyType({'zh': '坚果', 'en': 'Tree nuts', 'fr': 'Fruits à coque', 'ja': 'ナッツ類', 'ru': 'Орехи', 'es': 'Frutos secos', 'ko': '견과류', 'de': 'Schalenfrüchte'}),
    'allergy:shellfish': MappingProxyType({'zh': '虾蟹贝类', 'en': 'Shellfish', 'fr': 'Crustacés et mollusques', 'ja': '甲殻類・貝類', 'ru': 'Моллюски и ракообразные', 'es': 'Mariscos', 'ko': '갑각류·조개류', 'de': 'Schalentiere'}),
    'allergy:fish': MappingProxyType({'zh': '鱼类', 'en': 'Fish', 'fr': 'Poisson', 'ja': '魚類', 'ru': 'Рыба', 'es': 'Pescado', 'ko': '생선', 'de': 'Fisch'}),
    'allergy:egg': MappingProxyType({'zh': '鸡蛋', 'en': 'Egg', 'fr': 'Œuf', 'ja': '卵', 'ru': 'Яйцо', 'es': 'Huevo', 'ko': '달걀', 'de': 'Ei'}),
    'allergy:dairy': MappingProxyType({'zh': '乳制品', 'en': 'Dairy', 'fr': 'Produits laitiers', 'ja': '乳製品', 'ru': 'Молочные продукты', 'es': 'Lácteos', 'ko': '유제품', 'de': 'Milchprodukte'}),
    'allergy:wheat': MappingProxyType({'zh': '小麦/麸质', 'en': 'Wheat / Gluten', 'fr': 'Blé / Gluten', 'ja': '小麦・グルテン', 'ru': 'Пшеница / Глютен', 'es': 'Trigo / Gluten', 'ko': '밀·글루텐', 'de': 'Weizen / Gluten'}),
    'allergy:soy': MappingProxyType({'zh': '大豆', 'en': 'Soy', 'fr': 'Soja', 'ja': '大豆', 'ru': 'Соя', 'es': 'Soja', 'ko': '대두', 'de': 'Soja'}),
    'allergy:sesame': MappingProxyType({'zh': '芝麻', 'en': 'Sesame', 'fr': 'Sésame', 'ja': 'ごま', 'ru': 'Кунжут', 'es': 'Sésamo', 'ko': '참깨', 'de': 'Sesam'}),
})

_SHOWCARD_MEANING_PREFIX_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'taxi_driver': MappingProxyType({
        'zh': '打车前往：{detail}', 'en': 'Taxi destination: {detail}', 'fr': 'Destination taxi : {detail}',
        'ja': 'タクシー目的地：{detail}', 'ru': 'Поездка на такси: {detail}', 'es': 'Destino en taxi: {detail}',
        'ko': '택시 목적지: {detail}', 'de': 'Taxiziel: {detail}',
    }),
    'allergy_safety': MappingProxyType({
        'zh': '过敏原提示：{detail}', 'en': 'Allergy alert: {detail}', 'fr': 'Alerte allergie : {detail}',
        'ja': 'アレルギー提示：{detail}', 'ru': 'Аллергия: {detail}', 'es': 'Alerta de alergia: {detail}',
        'ko': '알레르기 안내: {detail}', 'de': 'Allergiehinweis: {detail}',
    }),
    'restaurant_order': MappingProxyType({
        'zh': '餐厅点餐说明（给服务员看）', 'en': 'Restaurant dining note (show server)',
        'fr': 'Note de commande au restaurant (à montrer)', 'ja': 'レストラン注文メモ（店員に提示）',
        'ru': 'Заметка для ресторана (показать официанту)', 'es': 'Nota para el restaurante (mostrar)',
        'ko': '식당 주문 안내 (직원에게 제시)', 'de': 'Restaurant-Hinweis (Personal zeigen)',
    }),
    'custom_phrase': MappingProxyType({
        'zh': '中文大字出示卡（给当地工作人员看）', 'en': 'Chinese ShowCard (show local staff)',
        'fr': 'Carte chinoise à montrer au personnel', 'ja': '現地スタッフ向け中国語提示カード',
        'ru': 'Карточка на китайском для показа персоналу', 'es': 'Tarjeta en chino para mostrar al personal',
        'ko': '현지 직원 제시용 중국어 카드', 'de': 'Chinesische Vorzeigekarte für Personal',
    }),
})

_TRIP_DAY_PREFIX_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '第 {day} 天', 'en': 'Day {day}', 'fr': 'Jour {day}', 'ja': '{day}日目',
    'ru': 'День {day}', 'es': 'Día {day}', 'ko': '{day}일차', 'de': 'Tag {day}',
})

_TRIP_ACTION_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'add_stop': MappingProxyType({'zh': '新增行程点', 'en': 'Add stop', 'fr': 'Ajouter étape', 'ja': 'スポット追加', 'ru': 'Добавить место', 'es': 'Añadir parada', 'ko': '일정 추가', 'de': 'Stopp hinzufügen'}),
    'move_stop': MappingProxyType({'zh': '调整顺序', 'en': 'Move stop', 'fr': 'Déplacer étape', 'ja': '予定移動', 'ru': 'Перенести место', 'es': 'Mover parada', 'ko': '일정 이동', 'de': 'Stopp verschieben'}),
    'remove_stop': MappingProxyType({'zh': '移除行程点', 'en': 'Remove stop', 'fr': 'Retirer étape', 'ja': 'スポット削除', 'ru': 'Удалить место', 'es': 'Quitar parada', 'ko': '일정 삭제', 'de': 'Stopp entfernen'}),
    'swap_day': MappingProxyType({'zh': '对调日期', 'en': 'Swap day', 'fr': 'Échanger jour', 'ja': '日程入替', 'ru': 'Поменять день', 'es': 'Cambiar día', 'ko': '날짜 변경', 'de': 'Tag tauschen'}),
    'update_time': MappingProxyType({'zh': '调整时段', 'en': 'Update time', 'fr': 'Modifier horaire', 'ja': '時間帯変更', 'ru': 'Изменить время', 'es': 'Actualizar horario', 'ko': '시간 변경', 'de': 'Zeit anpassen'}),
})

_TRIP_SLOT_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'morning': MappingProxyType({'zh': '上午', 'en': 'Morning', 'fr': 'Matin', 'ja': '午前', 'ru': 'Утро', 'es': 'Mañana', 'ko': '오전', 'de': 'Vormittag'}),
    'afternoon': MappingProxyType({'zh': '下午', 'en': 'Afternoon', 'fr': 'Après-midi', 'ja': '午後', 'ru': 'День', 'es': 'Tarde', 'ko': '오후', 'de': 'Nachmittag'}),
    'evening': MappingProxyType({'zh': '傍晚/夜间', 'en': 'Evening', 'fr': 'Soir', 'ja': '夜', 'ru': 'Вечер', 'es': 'Noche', 'ko': '저녁', 'de': 'Abend'}),
    'flexible': MappingProxyType({'zh': '弹性时段', 'en': 'Flexible', 'fr': 'Flexible', 'ja': '調整可', 'ru': 'Гибко', 'es': 'Flexible', 'ko': '유연', 'de': 'Flexibel'}),
})

_MEDICAL_QUERY_8LANG_RE = re.compile(
    r'(?i)(?:'
    r'药店|药房|感冒药|退烧药|发烧|止痛药|布洛芬|阿莫西林|抗生素|医院|急诊|急救|肚子痛|腹泻|处方药|非处方|'
    r'\b(?:pharmacy|drugstore|medicine|medication|otc|cold\s+med\w*|fever|ibuprofen|paracetamol|acetaminophen|'
    r'aspirin|amoxicillin|antibiotic|hospital|clinic|emergency|ambulance|doctor|physician|prescription)\b|'
    r'\b(?:pharmacie|m[eé]dicament|rhume|fi[eè]vre|urgences|h[oô]pital|m[eé]decin)\b|'
    r'\b(?:apotheke|medikament|erk[aä]ltung|fieber|notfall|krankenhaus|arzt)\b|'
    r'\b(?:farmacia|medicamento|resfriado|fiebre|urgencias|hospital|m[eé]dico)\b|'
    r'薬局|風邪薬|解熱|発熱|病院|救急|処方薬|市販薬|'
    r'약국|감기약|해열제|병원|응급실|처방약|'
    r'аптек\w*|лекарств\w*|простуд\w*|температур\w*|больниц\w*|скорая|врач'
    r')'
)
_ALLERGY_QUERY_8LANG_RE = re.compile(
    r'(?i)(?:'
    r'过敏|花生|坚果|海鲜|虾蟹|麸质|乳糖|'
    r'\b(?:allerg\w*|peanut|tree\s*nut|shellfish|gluten|anaphylax\w*|epipen)\b|'
    r'アレルギー|알레르기|аллерги\w*'
    r')'
)
_HEALTH_RELEVANT_DOMAINS: frozenset[str] = frozenset((
    'care-and-wellness',
    'health-and-safety',
    'medical',
    'pharmacy',
    'emergency',
    'safety',
))
_STALE_TIME_WINDOW_RE = re.compile(
    r'(?i)(?:'
    r'\b\d{1,2}:\d{2}\b|'
    r'\b\d{1,2}\s*(?:a\.m\.|p\.m\.|am|pm)\b|'
    r'\b\d{1,3}\s+days?\s+(?:ahead|in\s+advance)\b|'
    r'提前\s*\d{1,3}\s*(?:天|日)|每日\s*\d{1,2}[:：点时]\d{0,2}'
    r')'
)


def _stable_card_hash(seed: str) -> str:
    return hashlib.sha256(seed.encode('utf-8')).hexdigest()[:12]


def build_safety_notice_card(
    notices: Sequence[str],
    *,
    locale: str = 'en',
    emergency_number: Literal['120', '999'] | None = None,
) -> dict[str, object]:
    """Build canonical RT-07 `safety_notice` visual card (aligned 1:1 with iOS LioCallLioTransport)."""
    loc = normalize_voice_lens_locale(locale)
    clean_notices = [
        _strip_controls(n)
        for n in notices
        if isinstance(n, str) and _strip_controls(n)
    ]
    if not clean_notices:
        clean_notices = [get_voice_medical_safety_declaration(loc, emergency_number=emergency_number or '120')]
    card_id = f'safety_notice_{_stable_card_hash("|".join(clean_notices))}'
    card: dict[str, object] = {
        'id': card_id,
        'block_kind': 'safety_notice',
        'kind': 'safety_notice',
        'title': _SAFETY_NOTICE_TITLE_I18N[loc],
        'summary': clean_notices[0],
        'notices': list(clean_notices),
        'locale': loc,
    }
    if emergency_number in ('120', '999'):
        card['emergency_number'] = emergency_number
    return card


def _format_weekday_localized(day: str, loc: str) -> str:
    key = day.strip().lower()
    table = _WEEKDAYS_I18N.get(key)
    if table is not None:
        return table.get(loc, table['en'])
    return day.strip()


def _format_booking_spoken_summary(
    *,
    venue_name: str,
    requirement: str,
    window_days: int | None,
    release_time: str | None,
    closed_days: Sequence[str],
    open_on_public_holidays: bool | None,
    official_only: bool,
    official_channel_name: str,
    is_stale: bool,
    loc: str,
) -> str:
    """RT-26 + RT-04: Structured 8-language booking spoken generator with zero stale time leaks."""
    clean_channel = _clean_spoken_fragment(official_channel_name)
    if is_stale:
        if clean_channel:
            lead = _BOOKING_STALE_CHANNEL_LEAD_I18N[loc].format(venue=venue_name, channel=clean_channel)
        else:
            lead = _BOOKING_STALE_GENERIC_LEAD_I18N[loc].format(venue=venue_name)
        tail = (
            _BOOKING_SPECIAL_EXHIBITION_OFFICIAL_ONLY_I18N[loc]
            if (official_only and requirement == 'not_required')
            else (_OFFICIAL_ONLY_SPOKEN_NOTE_I18N[loc] if official_only else _STALE_RECHECK_SPOKEN_I18N[loc])
        )
        return sanitize_spoken_summary(lead, locale=loc, mandatory_safety_tail=tail)

    req_norm = (requirement or 'required').strip().lower()
    if req_norm == 'not_required':
        s1_parts = [_BOOKING_NOT_REQUIRED_I18N[loc].format(venue=venue_name)]
    elif req_norm == 'booking_or_on_site':
        s1_parts = [_BOOKING_OR_ONSITE_I18N[loc].format(venue=venue_name)]
        if isinstance(window_days, int) and window_days > 0:
            s1_parts.append(_BOOKING_OPENS_AHEAD_I18N[loc].format(days=window_days))
        if isinstance(release_time, str) and release_time.strip():
            s1_parts.append(_BOOKING_RELEASE_TIME_I18N[loc].format(time=release_time.strip()))
    else:
        if isinstance(window_days, int) and window_days > 0:
            if loc == 'zh':
                s1_parts = [f'{venue_name}需提前 {window_days} 天实名预约']
            else:
                s1_parts = [
                    _BOOKING_REQUIRED_GENERIC_I18N[loc].format(venue=venue_name),
                    _BOOKING_OPENS_AHEAD_I18N[loc].format(days=window_days),
                ]
        else:
            s1_parts = [_BOOKING_REQUIRED_GENERIC_I18N[loc].format(venue=venue_name)]
        if isinstance(release_time, str) and release_time.strip():
            s1_parts.append(_BOOKING_RELEASE_TIME_I18N[loc].format(time=release_time.strip()))

    if closed_days:
        loc_days = ('、' if loc in ('zh', 'ja') else ', ').join(_format_weekday_localized(d, loc) for d in closed_days)
        closed_txt = _BOOKING_CLOSED_PREFIX_I18N[loc].format(days=loc_days)
        if open_on_public_holidays is True:
            holiday_txt = _BOOKING_OPEN_HOLIDAYS_I18N[loc]
            closed_txt = f'{closed_txt}（{holiday_txt}）' if loc in ('zh', 'ja') else f'{closed_txt} ({holiday_txt})'
        s1_parts.append(closed_txt)
    elif open_on_public_holidays is True:
        s1_parts.append(_BOOKING_OPEN_HOLIDAYS_I18N[loc])

    clause_sep = '，' if loc in ('zh', 'ja') else '; '
    end_punct = '。' if loc in ('zh', 'ja') else '.'
    sentence1 = clause_sep.join(s1_parts) + end_punct

    official_tail: str | None = None
    if official_only:
        official_tail = (
            _BOOKING_SPECIAL_EXHIBITION_OFFICIAL_ONLY_I18N[loc]
            if req_norm == 'not_required'
            else _OFFICIAL_ONLY_SPOKEN_NOTE_I18N[loc]
        )

    return sanitize_spoken_summary(sentence1, locale=loc, mandatory_safety_tail=official_tail)


# ---------------------------------------------------------------------------
# Localized UI Labels for Visual Drawer Cards (All 8 Locales!)
# ---------------------------------------------------------------------------

_OFFICIAL_ONLY_SPOKEN_NOTE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '该场馆仅支持官方渠道直接实名预约，请勿通过加价代购渠道购票。',
    'en': 'Book directly through the official venue channel only, with no third-party agency markup.',
    'fr': 'Réservez uniquement sur le canal officiel du site, sans intermédiaire.',
    'ja': '公式窓口からの直接予約のみ対応しており、代理購入は不要です。',
    'ru': 'Бронируйте билеты только напрямую через официальный канал площадки без посредников.',
    'es': 'Reserva únicamente en el canal oficial del recinto, sin intermediarios.',
    'ko': '이 장소는 공식 채널에서만 직접 예약할 수 있으며 대행 수수료가 없습니다.',
    'de': 'Bitte buchen Sie ausschließlich direkt über den offiziellen Kanal ohne Drittanbieter-Aufschlag.',
})

_STALE_RECHECK_SPOKEN_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '放票时间可能已更新，请点击屏幕上的官方卡片核对最新规则。',
    'en': 'Release times may have changed, so please verify the latest schedule on the official card on screen.',
    'fr': 'Les horaires de mise en vente ont pu changer ; vérifiez la carte officielle à l’écran.',
    'ja': '発売時刻が変更されている可能性があるため、画面の公式カードで最新情報をご確認ください。',
    'ru': 'Время открытия продаж могло измениться — проверьте актуальные правила на официальной карточке.',
    'es': 'Los horarios pueden haber cambiado; verifica las reglas vigentes en la tarjeta oficial.',
    'ko': '예매 오픈 시간이 변경되었을 수 있으니 화면의 공식 카드에서 최신 규칙을 확인해 주세요.',
    'de': 'Die Freigabezeiten können sich geändert haben; bitte prüfen Sie die offizielle Karte auf dem Bildschirm.',
})

_NOT_FOUND_SPOKEN_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'kb': MappingProxyType({
        'zh': '我暂时没查到完全匹配的核验条目，你可以换个关键词或城市再问我。',
        'en': 'I did not find a verified match for that yet. Try naming the city or specific venue and I will check again.',
        'fr': 'Je n’ai pas trouvé de fiche vérifiée correspondante. Précisez la ville ou le lieu pour relancer la recherche.',
        'ja': '一致する確認済み情報が見つかりませんでした。都市名や施設名を伝えていただければ再検索します。',
        'ru': 'Проверенной записи по этому запросу не нашлось. Уточните город или место, и я проверю снова.',
        'es': 'No encontré una ficha verificada exacta. Indícame la ciudad o el lugar para buscar de nuevo.',
        'ko': '정확히 일치하는 확인 정보를 찾지 못했어요. 도시나 장소 이름을 알려주시면 다시 찾아볼게요.',
        'de': 'Ich habe dazu keinen geprüften Eintrag gefunden. Nennen Sie mir gern die Stadt oder den genauen Ort.',
    }),
    'place': MappingProxyType({
        'zh': '地点库里暂时没找到这个名字，告诉我所在城市或中文名我再帮你核实。',
        'en': 'I could not find that exact place in the official catalog yet. Share the city or local name and I will check again.',
        'fr': 'Ce lieu ne figure pas encore sous ce nom dans le répertoire officiel. Indiquez la ville pour vérifier.',
        'ja': '公式スポット一覧で一致する場所が見つかりませんでした。都市名か中国語名を教えてください。',
        'ru': 'Это место пока не найдено в официальном каталоге. Уточните город, чтобы я проверил снова.',
        'es': 'No encontré ese lugar en el catálogo oficial. Dime la ciudad o el nombre local para revisar.',
        'ko': '공식 장소 목록에서 해당 이름을 찾지 못했어요. 도시나 현지 이름을 알려주시면 다시 확인할게요.',
        'de': 'Diesen Ort konnte ich im offiziellen Katalog noch nicht finden. Nennen Sie bitte die Stadt.',
    }),
    'booking': MappingProxyType({
        'zh': '这条景点的预约规则暂未收录在官方放票表里，请以景点官网公告为准。',
        'en': 'That venue is not in our verified booking-rule table yet, so please check its official announcement directly.',
        'fr': 'Ce site ne figure pas dans notre table vérifiée de réservation ; consultez directement son canal officiel.',
        'ja': 'この施設の予約ルールは確認済み一覧に未登録です。公式サイトの最新案内をご確認ください。',
        'ru': 'Этой площадки пока нет в проверенной таблице бронирования — сверьтесь с официальным каналом.',
        'es': 'Este recinto aún no está en nuestra tabla verificada; consulta su canal oficial directamente.',
        'ko': '이 명소는 아직 공식 예약 규칙표에 등록되어 있지 않아요. 공식 안내를 직접 확인해 주세요.',
        'de': 'Dieser Ort steht noch nicht in unserer geprüften Buchungstabelle; bitte prüfen Sie den offiziellen Kanal.',
    }),
})

_SHOWCARD_SPOKEN_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'taxi_driver': MappingProxyType({
        'zh': '中文大字打车卡已发到屏幕上，直接翻转给司机看或点击普通话朗读即可。',
        'en': 'Your large-text Chinese taxi card is on screen now. Flip it for the driver or tap Mandarin read-aloud.',
        'fr': 'Votre carte taxi en grands caractères chinois est affichée. Montrez-la au chauffeur ou lancez la lecture vocale.',
        'ja': '運転手向けの中国語大文字カードを画面に出しました。そのまま見せるか中国語読み上げを使えます。',
        'ru': 'Крупная карточка на китайском для водителя уже на экране. Покажите её или включите озвучку.',
        'es': 'Tu tarjeta en chino grande para el taxista ya está en pantalla. Muéstrala o usa lectura en mandarín.',
        'ko': '기사님께 보여줄 큰 글씨 중국어 택시 카드를 화면에 띄웠어요. 바로 보여주거나 음성으로 들려주세요.',
        'de': 'Ihre große chinesische Taxikarte ist jetzt auf dem Bildschirm. Zeigen Sie sie dem Fahrer oder nutzen Sie die Sprachausgabe.',
    }),
    'restaurant_order': MappingProxyType({
        'zh': '餐厅中文大字出示卡已生成，翻转屏幕给服务员看即可。',
        'en': 'Your Chinese restaurant card is ready on screen. Flip it to show the server directly.',
        'fr': 'Votre carte de commande en chinois est prête à l’écran. Montrez-la directement au serveur.',
        'ja': 'レストラン向けの中国語カードを画面に表示しました。店員にそのまま見せてください。',
        'ru': 'Карточка для ресторана на китайском готова на экране — просто покажите её официанту.',
        'es': 'Tu tarjeta en chino para el restaurante está lista en pantalla. Muéstrala al camarero.',
        'ko': '식당 직원에게 보여줄 중국어 카드를 화면에 준비했어요. 그대로 보여주시면 됩니다.',
        'de': 'Ihre chinesische Restaurantkarte ist auf dem Bildschirm bereit. Zeigen Sie sie einfach dem Personal.',
    }),
    'allergy_safety': MappingProxyType({
        'zh': '中文过敏提示大字卡已发到屏幕。请务必当面向店员确认锅具、用油和调料是否存在交叉污染。',
        'en': 'Your Chinese allergy card is on screen now. Always verify shared woks, oils, and sauces directly with restaurant staff.',
        'fr': 'Votre carte d’allergie en chinois est affichée. Vérifiez toujours les risques de contamination croisée avec le personnel.',
        'ja': '中国語のアレルギー提示カードを画面に出しました。共用鍋や油の交差接触について必ず店員に確認してください。',
        'ru': 'Карточка об аллергии на китайском уже на экране. Обязательно уточните у персонала риск перекрёстного попадания.',
        'es': 'Tu tarjeta de alergias en chino está en pantalla. Confirma siempre con el personal la posible contaminación cruzada.',
        'ko': '중국어 알레르기 안내 카드를 화면에 띄웠어요. 조리 도구와 양념의 교차 오염 여부를 반드시 직원에게 확인하세요.',
        'de': 'Ihre chinesische Allergiekarte ist jetzt auf dem Bildschirm. Klären Sie Kreuzkontamination immer direkt mit dem Personal.',
    }),
    'custom_phrase': MappingProxyType({
        'zh': '中文大字出示卡已发到屏幕上，直接翻转展示即可。',
        'en': 'Your large-text Chinese ShowCard is ready on screen to flip and show.',
        'fr': 'Votre carte en grands caractères chinois est prête à être montrée à l’écran.',
        'ja': '中国語の大文字カードを画面に表示しました。そのまま提示できます。',
        'ru': 'Карточка с крупным текстом на китайском готова на экране.',
        'es': 'Tu tarjeta en chino grande está lista en pantalla para mostrar.',
        'ko': '큰 글씨 중국어 제시 카드를 화면에 준비했어요.',
        'de': 'Ihre chinesische Vorzeigekarte ist jetzt auf dem Bildschirm bereit.',
    }),
})

_DRAFT_CONFIRM_CTA_I18N: Mapping[str, Mapping[str, str]] = MappingProxyType({
    'confirm': MappingProxyType({
        'zh': '确认写入行程', 'en': 'Confirm & Apply to Trip', 'fr': 'Confirmer et appliquer',
        'ja': '旅程に反映して確定', 'ru': 'Подтвердить и внести', 'es': 'Confirmar y aplicar',
        'ko': '일정에 반영 확정', 'de': 'Bestätigen & übernehmen',
    }),
    'dismiss': MappingProxyType({
        'zh': '暂不修改', 'en': 'Keep Current Trip', 'fr': 'Conserver l’itinéraire',
        'ja': '変更しない', 'ru': 'Оставить без изменений', 'es': 'Mantener sin cambios',
        'ko': '변경 취소', 'de': 'Reise unverändert lassen',
    }),
})

# Closed 9-allergen alias lookup aligned 1:1 with `lio_allergy_card.ALLERGENS`
_ALLERGEN_CODE_TO_INFO: Mapping[str, tuple[str, str]] = MappingProxyType({
    code: (zh_name, en_name)
    for code, zh_name, en_name in CLOSED_ALLERGENS
})
_ALLERGEN_ALIAS_TO_CODES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    'allergy:peanut': ('allergy:peanut',), 'peanut': ('allergy:peanut',), 'peanuts': ('allergy:peanut',), '花生': ('allergy:peanut',),
    'allergy:tree_nut': ('allergy:tree_nut',), 'tree_nut': ('allergy:tree_nut',), 'tree_nuts': ('allergy:tree_nut',),
    'tree nut': ('allergy:tree_nut',), 'tree nuts': ('allergy:tree_nut',), '坚果': ('allergy:peanut', 'allergy:tree_nut'),
    'nut': ('allergy:peanut', 'allergy:tree_nut'), 'nuts': ('allergy:peanut', 'allergy:tree_nut'),
    'walnut': ('allergy:tree_nut',), 'almond': ('allergy:tree_nut',), 'cashew': ('allergy:tree_nut',),
    'allergy:shellfish': ('allergy:shellfish',), 'shellfish': ('allergy:shellfish',), 'shrimp': ('allergy:shellfish',),
    'crab': ('allergy:shellfish',), 'prawn': ('allergy:shellfish',), '虾': ('allergy:shellfish',), '蟹': ('allergy:shellfish',),
    '虾蟹贝类': ('allergy:shellfish',), '贝类': ('allergy:shellfish',),
    'seafood': ('allergy:shellfish', 'allergy:fish'), '海鲜': ('allergy:shellfish', 'allergy:fish'),
    'allergy:fish': ('allergy:fish',), 'fish': ('allergy:fish',), '鱼': ('allergy:fish',),
    'allergy:egg': ('allergy:egg',), 'egg': ('allergy:egg',), 'eggs': ('allergy:egg',), '鸡蛋': ('allergy:egg',), '蛋': ('allergy:egg',),
    'allergy:dairy': ('allergy:dairy',), 'dairy': ('allergy:dairy',), 'milk': ('allergy:dairy',), '牛奶': ('allergy:dairy',), '乳制品': ('allergy:dairy',),
    'allergy:wheat': ('allergy:wheat',), 'wheat': ('allergy:wheat',), 'gluten': ('allergy:wheat',), '麸质': ('allergy:wheat',), '小麦': ('allergy:wheat',),
    'allergy:soy': ('allergy:soy',), 'soy': ('allergy:soy',), 'soya': ('allergy:soy',), '大豆': ('allergy:soy',),
    'allergy:sesame': ('allergy:sesame',), 'sesame': ('allergy:sesame',), '芝麻': ('allergy:sesame',),
})

_RESTAURANT_FLAG_PHRASES_ZH: Mapping[str, str] = MappingProxyType({
    'no_spicy': '请做免辣，不要放辣椒',
    'mild_spicy': '请做微辣就好',
    'no_coriander': '请不要放香菜',
    'vegetarian': '我吃素，请不要放肉类和动物油',
    'no_pork': '请不要放猪肉和猪油',
    'check_bill': '麻烦结账买单',
    'pack_takeaway': '麻烦帮我打包带走',
})

_TRIP_DRAFT_ACTIONS: frozenset[str] = frozenset(('add_stop', 'move_stop', 'remove_stop', 'swap_day', 'update_time'))
_TRIP_TIME_SLOTS: frozenset[str] = frozenset(('morning', 'afternoon', 'evening', 'flexible'))
_SHOWCARD_TYPES: frozenset[str] = frozenset(('taxi_driver', 'restaurant_order', 'allergy_safety', 'custom_phrase'))

# Reverse map from cj_fact.places city prefix (e.g. 'bj') -> city slug ('beijing')
_PLACE_PREFIX_TO_CITY: Mapping[str, str] = kb_bridge._PLACE_PREFIX_TO_CITY


def _load_places_city_cached(city: str) -> dict[str, Any]:
    return kb_bridge.get_places_city_doc(city)


def _load_booking_rules_cached() -> dict[str, Any]:
    return kb_bridge.get_booking_rules()


def _resolve_place_city_from_input(raw_city: str | None) -> str | None:
    if raw_city is None or type(raw_city) is not str or not raw_city.strip():
        return None
    return kb_bridge.normalize_places_city_slug(raw_city)


def _resolve_place_by_id(place_id: str) -> dict[str, Any] | None:
    return kb_bridge.resolve_place_by_id(place_id)


def _search_places_in_city(doc: dict[str, Any], *, query: str | None, category: str | None, limit: int) -> list[dict[str, Any]]:
    try:
        return kb_bridge.search_places_in_city(doc, query=query, category=category, limit=limit)
    except ValueError as exc:
        raise CallLioToolValidationError(str(exc)) from exc


def _extract_official_urls(sources: Sequence[Any]) -> list[str]:
    return kb_bridge.extract_official_urls(sources)


# ---------------------------------------------------------------------------
# Tool Result & Tool Declarations
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CallLioToolResult:
    call_id: str
    tool_name: str
    ok: bool
    spoken_summary: str
    visual_blocks: tuple[dict[str, object], ...]
    safety_notices: tuple[str, ...] = ()
    draft_record: dict[str, object] | None = None

    def to_public_dict(self) -> dict[str, object]:
        out: dict[str, object] = {
            'call_id': self.call_id,
            'tool_name': self.tool_name,
            'ok': self.ok,
            'spoken_summary': self.spoken_summary,
            'visual_blocks': [dict(b) for b in self.visual_blocks],
            'safety_notices': list(self.safety_notices),
        }
        if self.draft_record is not None:
            out['draft'] = dict(self.draft_record)
        return out


def get_call_lio_tool_declarations() -> list[dict[str, object]]:
    """Return strict function-calling declarations for the 5 allowlisted Call Lio tools."""
    return [
        {
            'type': 'function',
            'name': 'search_kb_4676',
            'description': (
                'Search Go2China verified travel knowledge base (visa, transport, payments, allergens, '
                'safety, museums, regional guides). Always use instead of guessing policies or facts.'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string', 'description': 'Search keywords in English or Chinese'},
                    'city': {'type': 'string', 'description': 'Optional city name or slug'},
                    'domain': {'type': 'string', 'description': 'Optional vertical domain filter'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 6},
                },
                'required': ['query'],
            },
        },
        {
            'type': 'function',
            'name': 'lookup_place_125c',
            'description': 'Look up verified official place facts, addresses, hours, and metro access across China cities.',
            'parameters': {
                'type': 'object',
                'properties': {
                    'place_id': {'type': 'string'},
                    'city': {'type': 'string'},
                    'query': {'type': 'string'},
                    'category': {'type': 'string'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 5},
                },
            },
        },
        {
            'type': 'function',
            'name': 'lookup_booking_rule_49',
            'description': (
                'Look up official reservation windows, release times, passport acceptance, and Monday closures '
                'for China attractions while preserving official-only zero-commission rules.'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'attraction': {'type': 'string', 'description': 'Attraction name, alias, or rule ID'},
                },
                'required': ['attraction'],
            },
        },
        {
            'type': 'function',
            'name': 'build_showcard',
            'description': (
                'Generate a large-text Simplified Chinese ShowCard for taxi drivers or restaurant staff, '
                'including safe closed-list allergen notices (zero medical advice).'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'card_type': {
                        'type': 'string',
                        'enum': ['taxi_driver', 'restaurant_order', 'allergy_safety', 'custom_phrase'],
                    },
                    'destination_zh': {'type': 'string'},
                    'address_zh': {'type': 'string'},
                    'place_id': {'type': 'string'},
                    'allergens': {'type': 'array', 'items': {'type': 'string'}},
                    'dietary_flags': {'type': 'array', 'items': {'type': 'string'}},
                    'chinese_text': {'type': 'string'},
                },
                'required': ['card_type'],
            },
        },
        {
            'type': 'function',
            'name': 'propose_trip_draft',
            'description': (
                'Create a pending trip modification draft (draft_id) awaiting explicit traveler tap confirmation. '
                'NEVER writes directly to the confirmed trip.'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'action': {
                        'type': 'string',
                        'enum': ['add_stop', 'move_stop', 'remove_stop', 'swap_day', 'update_time'],
                    },
                    'day_index': {'type': 'integer', 'minimum': 1, 'maximum': 30},
                    'title': {'type': 'string'},
                    'place_id': {'type': 'string'},
                    'time_slot': {'type': 'string', 'enum': ['morning', 'afternoon', 'evening', 'flexible']},
                    'notes': {'type': 'string'},
                    'replaces_confirmed_items': {'type': 'array', 'items': {'type': 'string'}},
                },
                'required': ['action', 'day_index', 'title'],
            },
        },
    ]


# ---------------------------------------------------------------------------
# Harness v4 Deterministic Tool Dispatcher
# ---------------------------------------------------------------------------


class CallLioToolBridge:
    """Safe allowlisted tool dispatcher returning dual-channel spoken_summary + visual_blocks."""

    def __init__(
        self,
        *,
        kb_root: Path | None = None,
        booking_rules_path: Path | None = None,
        today_fn: Any | None = None,
    ) -> None:
        self._kb_root = kb_root
        self._booking_rules_path = booking_rules_path
        self._today_fn = today_fn

    def _today(self, as_of: str | date | None = None) -> date:
        if isinstance(as_of, date) and not isinstance(as_of, datetime):
            return as_of
        if isinstance(as_of, str) and as_of.strip():
            try:
                return date.fromisoformat(as_of.strip())
            except ValueError as exc:
                raise CallLioToolValidationError('invalid_as_of_date') from exc
        if self._today_fn is not None:
            return self._today_fn()
        return datetime.now(SHANGHAI_TZ).date()

    def dispatch(
        self,
        *,
        tool_name: str,
        arguments: Mapping[str, Any] | None,
        locale: str = 'en',
        call_id: str | None = None,
    ) -> CallLioToolResult:
        """Validate tool allowlist & execute deterministic tool with dual-channel sanitization."""
        if type(tool_name) is not str or tool_name not in CALL_LIO_ALLOWED_TOOLS_SET:
            raise CallLioToolNotAllowedError(f'tool_not_in_call_lio_allowlist:{tool_name!r}')
        if arguments is None:
            args: Mapping[str, Any] = {}
        elif isinstance(arguments, Mapping):
            args = arguments
        else:
            raise CallLioToolValidationError('arguments_must_be_mapping')

        loc = normalize_voice_lens_locale(locale)
        cid = (call_id or '').strip() if type(call_id) is str else ''
        if not cid or not _SAFE_CALL_ID_RE.fullmatch(cid):
            cid = f'call_{secrets.token_hex(8)}'

        if tool_name == 'search_kb_4676':
            return self._run_search_kb(cid, args, loc)
        if tool_name == 'lookup_place_125c':
            return self._run_lookup_place(cid, args, loc)
        if tool_name == 'lookup_booking_rule_49':
            return self._run_lookup_booking_rule(cid, args, loc)
        if tool_name == 'build_showcard':
            return self._run_build_showcard(cid, args, loc)
        if tool_name == 'propose_trip_draft':
            return self._run_propose_trip_draft(cid, args, loc)
        raise CallLioToolNotAllowedError(f'tool_not_in_call_lio_allowlist:{tool_name!r}')

    # --- Tool 1: search_kb_4676 ---

    def _run_search_kb(self, call_id: str, args: Mapping[str, Any], loc: str) -> CallLioToolResult:
        raw_query = args.get('query')
        if type(raw_query) is not str or not raw_query.strip():
            raise CallLioToolValidationError('query_required')
        query = _strip_controls(raw_query)[: dk.MAX_QUERY_CHARS]
        city = args.get('city')
        if city is not None and (type(city) is not str or not city.strip()):
            raise CallLioToolValidationError('invalid_city')
        domain = args.get('domain')
        if domain is not None and (type(domain) is not str or not domain.strip()):
            raise CallLioToolValidationError('invalid_domain')
        evidence_level = args.get('evidence_level')
        raw_limit = args.get('limit', 3)
        if type(raw_limit) is bool or type(raw_limit) is not int or not (1 <= raw_limit <= 6):
            raise CallLioToolValidationError('limit_must_be_int_1_to_6')

        today = self._today(args.get('as_of'))
        try:
            kb_res = kb_bridge.search_domain_kb(
                query=query,
                domain=domain.strip() if isinstance(domain, str) else None,
                city=city.strip() if isinstance(city, str) else None,
                evidence_level=evidence_level,
                locale=loc,
                as_of=today,
                limit=raw_limit,
                include_expired=True,
                root=self._kb_root,
            )
        except (dk.DomainKnowledgeError, ValueError) as exc:
            raise CallLioToolValidationError(f'kb_search_error:{exc}') from exc

        entries = kb_res['entries']
        safety_notices = list(kb_res['safety_notices'])

        # RT-05: 8-language medical/allergy detection + regional emergency number (Mainland 120 / HK-Macau 999)
        emerg_number = resolve_voice_emergency_number(query, city=city if isinstance(city, str) else None)
        is_medical = (
            bool(kb_res.get('requires_nonclinical_disclaimer'))
            or (OTC_NON_CLINICAL_WARNING_I18N[loc] in safety_notices)
            or bool(_MEDICAL_QUERY_8LANG_RE.search(query))
        )
        is_allergen = (
            bool(kb_res.get('requires_allergen_disclaimer'))
            or (ALLERGEN_CROSS_CONTAMINATION_I18N[loc] in safety_notices)
            or bool(_ALLERGY_QUERY_8LANG_RE.search(query))
        )
        medical_tail = get_voice_medical_safety_declaration(loc, emergency_number=emerg_number) if is_medical else None
        allergen_tail = VOICE_ALLERGEN_SAFETY_DECLARATION_I18N[loc] if is_allergen else None

        if is_medical:
            if emerg_number == '999':
                # P2-3: Filter conflicting mainland `120` notices on Hong Kong / Macau queries for single-number clarity
                safety_notices = [
                    n for n in safety_notices
                    if not (isinstance(n, str) and '120' in n and '999' not in n)
                ]
            if medical_tail and medical_tail not in safety_notices:
                safety_notices.append(medical_tail)
            if emerg_number == '120' and OTC_NON_CLINICAL_WARNING_I18N[loc] not in safety_notices:
                safety_notices.append(OTC_NON_CLINICAL_WARNING_I18N[loc])
        if is_allergen and ALLERGEN_CROSS_CONTAMINATION_I18N[loc] not in safety_notices:
            safety_notices.append(ALLERGEN_CROSS_CONTAMINATION_I18N[loc])

        dedup_notices = tuple(dict.fromkeys(safety_notices))

        if not entries:
            mandatory_tail = medical_tail or allergen_tail
            body = _PHARMACY_SAFE_FALLBACK_LEAD_I18N[loc] if is_medical else _NOT_FOUND_SPOKEN_I18N['kb'][loc]
            spoken = sanitize_spoken_summary(body, locale=loc, mandatory_safety_tail=mandatory_tail)
            fallback_blocks: tuple[dict[str, object], ...] = (
                (build_safety_notice_card(dedup_notices, locale=loc, emergency_number=emerg_number if is_medical else None),)
                if dedup_notices
                else ()
            )
            return CallLioToolResult(
                call_id=call_id,
                tool_name='search_kb_4676',
                ok=True,
                spoken_summary=spoken,
                visual_blocks=fallback_blocks,
                safety_notices=dedup_notices,
            )

        is_zh = loc == 'zh'
        visual_blocks: list[dict[str, object]] = []
        for entry in entries:
            eid = str(entry['entry_id'])
            visual_blocks.append({
                'id': eid,
                'block_kind': 'kb_knowledge_card',
                'kind': 'kb_knowledge_card',
                'entry_id': eid,
                'domain': entry['domain'],
                'title': entry['title'],
                'summary': entry['summary'],
                'actionable_steps': list(entry['actionable_steps']),
                'source_label': entry['source_tier'],
                'evidence_level': entry['evidence_level'],
                'is_official': entry['is_official'],
                'source_tier': entry['source_tier'],
                'is_expired': entry['is_expired'],
                'checked_on': entry['checked_on'],
                'expires_on': entry['expires_on'],
                'official_urls': list(entry['official_urls']),
                'official_url': entry['official_url'],
            })

        top = visual_blocks[0]
        top_domain = str(top.get('domain') or '').strip().lower()
        top_title = str(top['title'])
        top_summary = str(top['summary'])
        top_expired = bool(top.get('is_expired'))

        # RT-05 root-cause guard: on medical/pharmacy queries, NEVER read an expired or off-domain top-1 hit!
        if is_medical:
            top_is_health_relevant = (
                not top_expired
                and (
                    top_domain in _HEALTH_RELEVANT_DOMAINS
                    or bool(_MEDICAL_QUERY_8LANG_RE.search(f'{top_title} {top_summary}'))
                )
            )
            safety_card = build_safety_notice_card(dedup_notices, locale=loc, emergency_number=emerg_number)
            if not top_is_health_relevant:
                lead = _PHARMACY_SAFE_FALLBACK_LEAD_I18N[loc]
                # Keep relevant non-expired health cards if any, prefixed by the mandatory safety_notice card
                relevant_cards = [
                    b for b in visual_blocks
                    if not b.get('is_expired')
                    and (
                        str(b.get('domain') or '').lower() in _HEALTH_RELEVANT_DOMAINS
                        or bool(_MEDICAL_QUERY_8LANG_RE.search(f'{b.get("title", "")} {b.get("summary", "")}'))
                    )
                ]
                visual_blocks = [safety_card, *relevant_cards]
            else:
                lead = f'{top_title}：{top_summary}' if is_zh else f'{top_title}: {top_summary}'
                visual_blocks.append(safety_card)
            try:
                spoken = sanitize_spoken_summary(lead, locale=loc, mandatory_safety_tail=medical_tail)
            except (MedicalRedlineError, CallLioComplianceError):
                spoken = sanitize_spoken_summary(
                    _PHARMACY_SAFE_FALLBACK_LEAD_I18N[loc],
                    locale=loc,
                    mandatory_safety_tail=medical_tail,
                )
        else:
            if top_expired and _STALE_TIME_WINDOW_RE.search(top_summary):
                lead = f'{top_title}。' if is_zh else f'{top_title}.'
                mandatory_tail = allergen_tail or _STALE_RECHECK_SPOKEN_I18N[loc]
            else:
                lead = f'{top_title}：{top_summary}' if is_zh else f'{top_title}: {top_summary}'
                mandatory_tail = allergen_tail
            if is_allergen:
                visual_blocks.append(build_safety_notice_card(dedup_notices, locale=loc))
            try:
                spoken = sanitize_spoken_summary(lead, locale=loc, mandatory_safety_tail=mandatory_tail)
            except (MedicalRedlineError, CallLioComplianceError):
                spoken = sanitize_spoken_summary(
                    _SPOKEN_FALLBACK_I18N[loc],
                    locale=loc,
                    mandatory_safety_tail=mandatory_tail,
                )

        return CallLioToolResult(
            call_id=call_id,
            tool_name='search_kb_4676',
            ok=True,
            spoken_summary=spoken,
            visual_blocks=tuple(visual_blocks),
            safety_notices=dedup_notices,
        )

    # --- Tool 2: lookup_place_125c ---

    def _run_lookup_place(self, call_id: str, args: Mapping[str, Any], loc: str) -> CallLioToolResult:
        raw_place_id = args.get('place_id')
        raw_city = args.get('city')
        raw_query = args.get('query') or args.get('name')
        raw_category = args.get('category')
        raw_limit = args.get('limit', 3)
        if type(raw_limit) is bool or type(raw_limit) is not int or not (1 <= raw_limit <= 5):
            raise CallLioToolValidationError('limit_must_be_int_1_to_5')
        if raw_query is not None and type(raw_query) is not str:
            raise CallLioToolValidationError('invalid_query')
        if raw_category is not None and (type(raw_category) is not str or raw_category not in cj_places.CATEGORIES):
            raise CallLioToolValidationError('invalid_place_category')

        if raw_place_id is not None and (type(raw_place_id) is not str or not raw_place_id.strip()):
            raise CallLioToolValidationError('invalid_place_id')
        if raw_city is not None and (type(raw_city) is not str or not raw_city.strip()):
            raise CallLioToolValidationError('unsupported_city')

        today = self._today(args.get('as_of'))
        try:
            place_res = kb_bridge.lookup_local_place(
                place_id=raw_place_id,
                query=raw_query,
                city=raw_city,
                category=raw_category,
                locale=loc,
                as_of=today,
                limit=raw_limit,
                booking_rules_path=self._booking_rules_path,
            )
        except ValueError as exc:
            raise CallLioToolValidationError(str(exc)) from exc

        matched_places = place_res['places']
        if not matched_places:
            return CallLioToolResult(
                call_id=call_id,
                tool_name='lookup_place_125c',
                ok=True,
                spoken_summary=sanitize_spoken_summary(_NOT_FOUND_SPOKEN_I18N['place'][loc], locale=loc),
                visual_blocks=(),
            )

        is_zh = loc == 'zh'
        visual_blocks: list[dict[str, object]] = []
        for p in matched_places[:raw_limit]:
            pid = str(p['place_id'])
            visual_blocks.append({
                'id': pid,
                'block_kind': 'place_info_card',
                'kind': 'place_info_card',
                'place_id': pid,
                'city': p['city'],
                'category': p['category'],
                'name_zh': p['name_zh'],
                'name_en': p['name_en'],
                'title': p['title'],
                'address_zh': p['address_zh'],
                'address_en': p['address_en'],
                'nearest_metro': p['nearest_metro'],
                'hours_zh': p['hours_zh'],
                'intro': p['intro'],
                'official_url': p['official_url'],
                'official_only': p['official_only'],
                'partner_links': p['partner_links'],
                'affiliate_allowed': p['affiliate_allowed'],
                'taxi_destination': p['taxi_destination'],
                'coord_status': p['coord_status'],
            })

        top = visual_blocks[0]
        top_name = str(top['title'])
        top_intro = str(top.get('intro') or '')
        if is_zh:
            summary_raw = f'{top_name}位于{top["city"]}，详情与中文地址卡已发到你的屏幕。'
            if top_intro:
                summary_raw = f'{top_name}：{top_intro} 详情与中文地址已显示在屏幕上。'
        else:
            summary_raw = f'{top_name}: {top_intro}' if top_intro else f'I pulled up {top_name} with its verified Chinese address on your screen.'
        if top.get('official_only'):
            summary_raw = f'{summary_raw} {_OFFICIAL_ONLY_SPOKEN_NOTE_I18N[loc]}'
        return CallLioToolResult(
            call_id=call_id,
            tool_name='lookup_place_125c',
            ok=True,
            spoken_summary=sanitize_spoken_summary(summary_raw, locale=loc),
            visual_blocks=tuple(visual_blocks),
        )

    # --- Tool 3: lookup_booking_rule_49 ---

    def _run_lookup_booking_rule(self, call_id: str, args: Mapping[str, Any], loc: str) -> CallLioToolResult:
        raw_target = args.get('attraction') or args.get('query') or args.get('name') or args.get('rule_id')
        if type(raw_target) is not str or not raw_target.strip():
            raise CallLioToolValidationError('attraction_required')
        target = _strip_controls(raw_target)[:160]
        today = self._today(args.get('as_of'))

        try:
            rule_res = kb_bridge.lookup_booking_rule(
                target,
                locale=loc,
                as_of=today,
                booking_rules_path=self._booking_rules_path,
            )
        except ValueError as exc:
            raise CallLioComplianceError(str(exc)) from exc

        if not rule_res['matched'] or rule_res['rule'] is None:
            return CallLioToolResult(
                call_id=call_id,
                tool_name='lookup_booking_rule_49',
                ok=True,
                spoken_summary=sanitize_spoken_summary(_NOT_FOUND_SPOKEN_I18N['booking'][loc], locale=loc),
                visual_blocks=(),
            )

        rule_rec = rule_res['rule']
        official_only = bool(rule_rec['official_only'])
        partner_links = bool(rule_rec['partner_links'])
        if official_only and partner_links:
            raise CallLioComplianceError('adr0018_official_only_must_forbid_partner_links')

        is_stale = bool(rule_rec['recheck_required'])
        venue_name = str(rule_rec['venue_name'])
        requirement = str(rule_rec.get('requirement') or 'required')
        rule_id = str(rule_rec['rule_id'])
        official_channel_name = str(rule_rec.get('official_channel_name') or '')

        # RT-04 + RT-26: When stale/recheck_required, NEVER leak old release_time, window_days,
        # closed_weekdays, open_on_public_holidays, limits, or notes!
        if is_stale:
            window_days = None
            release_time = None
            closed_days: list[str] = []
            open_on_public_holidays = None
            limits_out: list[str] = []
            notes_out: list[str] = []
        else:
            window_days = rule_rec['window_days']
            release_time = rule_rec['release_time']
            closed_days = list(rule_rec['closed_weekdays'])
            open_on_public_holidays = rule_rec['open_on_public_holidays']
            limits_out = list(rule_rec['limits'])
            notes_out = list(rule_rec['notes'])

        card: dict[str, object] = {
            'id': rule_id,
            'block_kind': 'booking_rule_card',
            'kind': 'booking_rule_card',
            'rule_id': rule_id,
            'venue_name': venue_name,
            'title': venue_name,
            'city': rule_rec['city'],
            'requirement': requirement,
            'window_days': window_days,
            'release_time': release_time,
            'passport': rule_rec['passport'],
            'closed_weekdays': closed_days,
            'open_on_public_holidays': open_on_public_holidays,
            'limits': limits_out,
            'notes': notes_out,
            'official_channel_name': official_channel_name,
            'official_url': rule_rec['official_url'],
            'official_only': official_only,
            'partner_links': partner_links,
            'affiliate_allowed': rule_rec['affiliate_allowed'],
            'commission_links': list(rule_rec['commission_links']),
            'recheck_required': is_stale,
            'checked_on': rule_rec['checked_on'],
        }

        spoken = _format_booking_spoken_summary(
            venue_name=venue_name,
            requirement=requirement,
            window_days=window_days if isinstance(window_days, int) else None,
            release_time=release_time if isinstance(release_time, str) else None,
            closed_days=closed_days,
            open_on_public_holidays=open_on_public_holidays if isinstance(open_on_public_holidays, bool) else None,
            official_only=official_only,
            official_channel_name=official_channel_name,
            is_stale=is_stale,
            loc=loc,
        )

        return CallLioToolResult(
            call_id=call_id,
            tool_name='lookup_booking_rule_49',
            ok=True,
            spoken_summary=spoken,
            visual_blocks=(card,),
        )

    # --- Tool 4: build_showcard ---

    def _run_build_showcard(self, call_id: str, args: Mapping[str, Any], loc: str) -> CallLioToolResult:
        card_type = args.get('card_type')
        if type(card_type) is not str or card_type not in _SHOWCARD_TYPES:
            raise CallLioToolValidationError('invalid_showcard_type')

        # Strict P1-3 type validation: reject non-string values (e.g. list/dict) for string fields
        for str_field in ('destination_zh', 'address_zh', 'place_id', 'chinese_text'):
            raw_val = args.get(str_field)
            if raw_val is not None and type(raw_val) is not str:
                raise CallLioToolValidationError(f'invalid_{str_field}_type')

        # Strict medical, compliance & PII check (including emails & phones!) on all raw arguments
        assert_no_call_lio_pii(args, context='call_lio.showcard_in')
        for k, v in args.items():
            if isinstance(v, str):
                assert_no_forbidden_call_lio_copy(v, context=f'call_lio.showcard_in.{k}')
            elif isinstance(v, Sequence) and not isinstance(v, (bytes, bytearray)):
                for item in v:
                    if isinstance(item, str):
                        assert_no_forbidden_call_lio_copy(item, context=f'call_lio.showcard_in.{k}')

        safety_notices: list[str] = []
        zh_large_text = ''
        allergen_codes: list[str] = []
        address_zh_out: str | None = None

        if card_type == 'taxi_driver':
            dest_zh = _strip_controls(args.get('destination_zh') or '')[:60]
            addr_zh = _strip_controls(args.get('address_zh') or '')[:100]
            raw_pid = args.get('place_id')
            if isinstance(raw_pid, str) and raw_pid.strip():
                found = _resolve_place_by_id(raw_pid.strip())
                if found is not None:
                    if not dest_zh:
                        dest_zh = _strip_controls(str(found.get('name_zh') or ''))[:60]
                    if not addr_zh:
                        addr_zh = _strip_controls(str(found.get('address_zh') or ''))[:100]
            if not dest_zh:
                raise CallLioToolValidationError('taxi_destination_zh_required')
            address_zh_out = addr_zh or None
            if addr_zh:
                zh_large_text = f'您好，请送我去「{dest_zh}」，地址：{addr_zh}。谢谢！'
            else:
                zh_large_text = f'您好，请送我去「{dest_zh}」。谢谢！'

        elif card_type in ('allergy_safety', 'restaurant_order'):
            raw_allergens = args.get('allergens')
            if raw_allergens is not None:
                if not isinstance(raw_allergens, Sequence) or isinstance(raw_allergens, (str, bytes)):
                    raise CallLioToolValidationError('allergens_must_be_list')
                resolved_codes: list[str] = []
                for raw_item in raw_allergens:
                    if type(raw_item) is not str or not raw_item.strip():
                        raise CallLioToolValidationError('invalid_allergen_item')
                    mapped = _ALLERGEN_ALIAS_TO_CODES.get(raw_item.strip().lower())
                    if mapped is None:
                        # Fail closed: never emit a partial allergy card omitting an unmapped allergen!
                        raise CallLioToolValidationError('unmapped_allergen_fail_closed')
                    for code in mapped:
                        if code not in resolved_codes:
                            resolved_codes.append(code)
                allergen_codes = [code for code, _, _ in CLOSED_ALLERGENS if code in resolved_codes]

            if card_type == 'allergy_safety':
                if not allergen_codes:
                    raise CallLioToolValidationError('allergy_card_requires_closed_allergens')
                zh_names = '、'.join(_ALLERGEN_CODE_TO_INFO[c][0] for c in allergen_codes)
                zh_large_text = ALLERGY_CARD_ZH_TEMPLATE.format(zh_names)
                safety_notices.append(ALLERGEN_CROSS_CONTAMINATION_I18N[loc])
            else:
                parts_zh: list[str] = []
                raw_flags = args.get('dietary_flags') or ()
                if not isinstance(raw_flags, Sequence) or isinstance(raw_flags, (str, bytes)):
                    raise CallLioToolValidationError('dietary_flags_must_be_list')
                for flag in raw_flags:
                    if type(flag) is not str or flag not in _RESTAURANT_FLAG_PHRASES_ZH:
                        raise CallLioToolValidationError('unsupported_dietary_flag')
                    parts_zh.append(_RESTAURANT_FLAG_PHRASES_ZH[flag])
                if allergen_codes:
                    zh_names = '、'.join(_ALLERGEN_CODE_TO_INFO[c][0] for c in allergen_codes)
                    parts_zh.append(ALLERGY_CARD_ZH_TEMPLATE.format(zh_names))
                    safety_notices.append(ALLERGEN_CROSS_CONTAMINATION_I18N[loc])
                req_zh = _strip_controls(args.get('chinese_text') or '')[:100]
                if req_zh:
                    parts_zh.append(req_zh.rstrip('谢谢！!。'))
                if not parts_zh:
                    raise CallLioToolValidationError('restaurant_order_requires_flags_allergens_or_text')
                body_zh = '；'.join(parts_zh)
                zh_large_text = f'您好，{body_zh}。谢谢！'

        else:  # custom_phrase
            phrase = _strip_controls(args.get('chinese_text') or '')[:140]
            if not phrase:
                raise CallLioToolValidationError('chinese_text_required')
            clean_phrase = phrase.replace('谢谢', '').strip(' ！!。')
            if not clean_phrase:
                raise CallLioToolValidationError('chinese_text_required')
            zh_large_text = f'{clean_phrase}。谢谢！'

        # Post-build medical/compliance/PII audit on generated ShowCard
        assert_no_forbidden_call_lio_copy(zh_large_text, context='call_lio.showcard_out')
        assert_no_call_lio_pii({'zh_large_text': zh_large_text}, context='call_lio.showcard_out')

        category_map = {
            'allergy_safety': 'allergy',
            'taxi_driver': 'taxi',
            'restaurant_order': 'dining',
            'custom_phrase': 'general',
        }
        category = category_map.get(card_type, 'general')
        if allergen_codes:
            localized_allergens = ('、' if loc in ('zh', 'ja') else ', ').join(
                _ALLERGEN_LABELS_I18N[c][loc] for c in allergen_codes if c in _ALLERGEN_LABELS_I18N
            )
            localized_meaning = _SHOWCARD_MEANING_PREFIX_I18N['allergy_safety'][loc].format(detail=localized_allergens)
        elif card_type == 'taxi_driver':
            dest_label = _strip_controls(args.get('destination_zh') or '') or address_zh_out or zh_large_text[:24]
            localized_meaning = _SHOWCARD_MEANING_PREFIX_I18N['taxi_driver'][loc].format(detail=dest_label)
        elif card_type == 'restaurant_order':
            localized_meaning = _SHOWCARD_MEANING_PREFIX_I18N['restaurant_order'][loc]
        else:
            localized_meaning = _SHOWCARD_MEANING_PREFIX_I18N['custom_phrase'][loc]

        pinyin_or_detail = address_zh_out or ''
        card_id = f'showcard_{category}_{_stable_card_hash(f"{zh_large_text}|{pinyin_or_detail}|{localized_meaning}")}'
        caution_note = ALLERGEN_CROSS_CONTAMINATION_I18N[loc] if allergen_codes else None

        card: dict[str, object] = {
            'id': card_id,
            'block_kind': 'showcard',
            'kind': 'showcard',
            'card_type': card_type,
            'category': category,
            'title': localized_meaning,
            'chinese_main': zh_large_text,
            'zh_large_text': zh_large_text,
            'pinyin_or_detail': pinyin_or_detail,
            'localized_meaning': localized_meaning,
            'caution_note': caution_note,
            'address_zh': address_zh_out,
            'allergen_codes': allergen_codes,
            'allergen_warning': caution_note,
            'mandarin_read_aloud_supported': True,
            'flip_for_staff_supported': True,
            'non_clinical_safe': True,
        }
        spoken_key = 'allergy_safety' if (card_type == 'allergy_safety' or allergen_codes) else card_type
        spoken = sanitize_spoken_summary(
            _SHOWCARD_SPOKEN_I18N[spoken_key][loc],
            locale=loc,
            mandatory_safety_tail=VOICE_ALLERGEN_SAFETY_DECLARATION_I18N[loc] if allergen_codes else None,
        )
        return CallLioToolResult(
            call_id=call_id,
            tool_name='build_showcard',
            ok=True,
            spoken_summary=spoken,
            visual_blocks=(card,),
            safety_notices=tuple(dict.fromkeys(safety_notices)),
        )

    # --- Tool 5: propose_trip_draft (STRICTLY DRAFT-ONLY, ZERO DB WRITES!) ---

    def _run_propose_trip_draft(self, call_id: str, args: Mapping[str, Any], loc: str) -> CallLioToolResult:
        action = args.get('action')
        if type(action) is not str or action not in _TRIP_DRAFT_ACTIONS:
            raise CallLioToolValidationError('invalid_trip_draft_action')
        day_index = args.get('day_index')
        if type(day_index) is bool or type(day_index) is not int or not (1 <= day_index <= 30):
            raise CallLioToolValidationError('day_index_must_be_int_1_to_30')
        raw_title = args.get('title')
        if type(raw_title) is not str or not raw_title.strip():
            raise CallLioToolValidationError('trip_draft_title_required')
        title = _strip_controls(raw_title)[:100]
        time_slot = str(args.get('time_slot') or 'flexible')
        if time_slot not in _TRIP_TIME_SLOTS:
            raise CallLioToolValidationError('invalid_time_slot')
        raw_notes = args.get('notes')
        notes = _strip_controls(raw_notes)[:200] if isinstance(raw_notes, str) and raw_notes.strip() else None
        raw_pid = args.get('place_id')
        place_id = _strip_controls(raw_pid)[:80] if isinstance(raw_pid, str) and raw_pid.strip() else None

        replaces_raw = args.get('replaces_confirmed_items') or ()
        if not isinstance(replaces_raw, Sequence) or isinstance(replaces_raw, (str, bytes)):
            raise CallLioToolValidationError('replaces_confirmed_items_must_be_list')
        replaces_items = [_strip_controls(str(x))[:80] for x in replaces_raw if isinstance(x, str) and x.strip()][:10]

        # Enforce zero PII (including email/phone) / zero medical / zero forbidden copy on draft fields
        if raw_notes is not None and type(raw_notes) is not str:
            raise CallLioToolValidationError('invalid_notes_type')
        if raw_pid is not None and type(raw_pid) is not str:
            raise CallLioToolValidationError('invalid_place_id_type')
        assert_no_call_lio_pii({'title': title, 'notes': notes or ''}, context='call_lio.trip_draft')
        assert_no_forbidden_call_lio_copy(title, context='call_lio.trip_draft_title')
        if notes:
            assert_no_forbidden_call_lio_copy(notes, context='call_lio.trip_draft_notes')

        draft_id = f'draft_{secrets.token_hex(12)}'
        day_lbl = _TRIP_DAY_PREFIX_I18N[loc].format(day=day_index)
        slot_lbl = _TRIP_SLOT_I18N[time_slot][loc]
        action_lbl = _TRIP_ACTION_I18N[action][loc]
        summary_str = f'{day_lbl} · {slot_lbl} · {title}'
        changes_list = [f'{action_lbl} · {day_lbl} · {slot_lbl} · {title}']
        if notes:
            changes_list.append(notes)

        draft_record: dict[str, object] = {
            'id': draft_id,
            'draft_id': draft_id,
            'status': 'pending_confirmation',
            'persisted_to_trip': False,
            'requires_user_confirmation': True,
            'direct_write_blocked': True,
            'action': action,
            'day_index': day_index,
            'title': title,
            'summary': summary_str,
            'changes': changes_list,
            'place_id': place_id,
            'time_slot': time_slot,
            'notes': notes,
            'replaces_confirmed_items': replaces_items,
        }
        visual_card: dict[str, object] = {
            'block_kind': 'trip_draft_card',
            'kind': 'trip_draft_card',
            **draft_record,
            'confirm_cta_label': _DRAFT_CONFIRM_CTA_I18N['confirm'][loc],
            'dismiss_cta_label': _DRAFT_CONFIRM_CTA_I18N['dismiss'][loc],
        }
        # Always use code-controlled Harness v4 phrasing — voice model NEVER claims trip was already edited!
        spoken = sanitize_spoken_summary(TRIP_EDIT_REPLIES_BY_LOCALE['proposed'][loc], locale=loc)
        return CallLioToolResult(
            call_id=call_id,
            tool_name='propose_trip_draft',
            ok=True,
            spoken_summary=spoken,
            visual_blocks=(visual_card,),
            draft_record=draft_record,
        )
