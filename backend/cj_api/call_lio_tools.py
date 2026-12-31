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
from pathlib import Path
import re
import secrets
from types import MappingProxyType
from typing import Any, Mapping, Sequence
import unicodedata
from zoneinfo import ZoneInfo

from cj_fact import attraction as cj_attraction
from cj_fact import places as cj_places
from cj_fact.policy import FactFailure

from . import domain_kb_grounding as dk_grounding
from . import domain_knowledge as dk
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


def sanitize_spoken_summary(raw_text: str, *, locale: str = 'en') -> str:
    """Enforce 1–2 concise natural spoken sentences with 0 URLs, 0 internal IDs, and 0 audit terms."""
    loc = normalize_voice_lens_locale(locale)
    if type(raw_text) is not str or not raw_text.strip():
        return _SPOKEN_FALLBACK_I18N[loc]
    text = _strip_controls(redact_call_lio_pii(raw_text))
    text = _RAW_URL_RE.sub('', text)
    text = _INTERNAL_AUDIT_WORD_RE.sub('', text)
    text = _INTERNAL_ID_RE.sub('', text)
    text = re.sub(r'[<>[\]{}|`]+', ' ', text)
    text = re.sub(r'\(\s*\)', '', text)
    text = re.sub(r'\s+([,.;:!?])', r'\1', text)
    text = ' '.join(text.split()).strip(' -·:;,')
    if not text:
        return _SPOKEN_FALLBACK_I18N[loc]

    # Keep at most 2 natural sentences (preserve tight CJK spacing when joining CJK sentences)
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if len(sentences) > 2:
        joiner = '' if loc in ('zh', 'ja') else ' '
        text = joiner.join(sentences[:2])

    max_len = 220 if loc in ('zh', 'ja', 'ko') else 320
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip(' ,;:') + ('。' if loc in ('zh', 'ja') else '.')

    assert_no_forbidden_call_lio_copy(text, context='call_lio.spoken_summary')
    return text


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
_PLACE_PREFIX_TO_CITY: Mapping[str, str] = MappingProxyType({
    prefix: city for city, prefix in cj_places.CITIES.items()
})


@lru_cache(maxsize=128)
def _load_places_city_cached(city: str) -> dict[str, Any]:
    return cj_places.load_city(city)


@lru_cache(maxsize=1)
def _load_booking_rules_cached() -> dict[str, Any]:
    return cj_attraction.load_rules()


def _resolve_place_city_from_input(raw_city: str | None) -> str | None:
    if raw_city is None or type(raw_city) is not str or not raw_city.strip():
        return None
    norm = raw_city.strip().lower().replace("'", '').replace('-', '').replace(' ', '')
    if norm in cj_places.CITIES:
        return norm
    # Try domain_knowledge alias table (handles Chinese names like 北京/西安/成都)
    alias_hit = dk._CITY_ALIASES.get(raw_city.strip().lower()) or dk._CITY_ALIASES.get(raw_city.strip())
    if alias_hit and alias_hit in cj_places.CITIES:
        return alias_hit
    return None


def _resolve_place_by_id(place_id: str) -> dict[str, Any] | None:
    if type(place_id) is not str or not place_id.startswith('pl_'):
        return None
    parts = place_id.split('_')
    if len(parts) < 3:
        return None
    city = _PLACE_PREFIX_TO_CITY.get(parts[1])
    if city is None:
        return None
    try:
        doc = _load_places_city_cached(city)
    except FactFailure:
        return None
    return cj_places.by_id(doc, place_id)


def _search_places_in_city(doc: dict[str, Any], *, query: str | None, category: str | None, limit: int) -> list[dict[str, Any]]:
    places_list: list[dict[str, Any]] = doc['places']
    if category is not None:
        if category not in cj_places.CATEGORIES:
            raise CallLioToolValidationError('invalid_place_category')
        places_list = [p for p in places_list if p.get('category') == category]

    if not query:
        return sorted(places_list, key=lambda p: (p.get('rank') is None, p.get('rank') or 0, p['id']))[:limit]

    exact = cj_places.match_name(doc, query)
    if exact is not None and (category is None or exact.get('category') == category):
        return [exact]

    q_fold = query.strip().casefold()
    scored: list[tuple[tuple[int, int, str], dict[str, Any]]] = []
    for p in places_list:
        names = [
            str(p.get('name_zh') or ''),
            str(p.get('name_en') or ''),
            *[str(a) for a in (p.get('aliases_zh') or ())],
            *[str(a) for a in (p.get('aliases_en') or ())],
        ]
        hit_rank: int | None = None
        for idx, n in enumerate(names):
            nf = n.casefold()
            if nf == q_fold:
                hit_rank = 0
                break
            if q_fold in nf or (len(nf) >= 2 and nf in q_fold):
                hit_rank = 1 if idx < 2 else 2
                break
        if hit_rank is not None:
            rank_val = p.get('rank') if isinstance(p.get('rank'), int) else 9999
            scored.append(((hit_rank, rank_val, str(p['id'])), p))
    scored.sort(key=lambda item: item[0])
    return [item[1] for item in scored[:limit]]


def _extract_official_urls(sources: Sequence[Any]) -> list[str]:
    urls: list[str] = []
    for src in sources:
        if isinstance(src, Mapping):
            tier = str(src.get('tier') or src.get('source_tier') or '').upper()
            url = str(src.get('url') or '').strip()
            if url.startswith('https://') and tier in ('S1', 'S2', ''):
                if url not in urls:
                    urls.append(url)
        elif isinstance(src, str) and src.startswith('https://'):
            if src not in urls:
                urls.append(src)
    return urls[:3]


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
            entries = dk.search_domain_entries(
                query=query,
                domain=domain.strip() if isinstance(domain, str) else None,
                city=city.strip() if isinstance(city, str) else None,
                evidence_level=evidence_level,
                include_expired=True,
                as_of=today,
                limit=raw_limit,
                include_nationwide=True,
                root=self._kb_root,
            )
        except dk.DomainKnowledgeError as exc:
            raise CallLioToolValidationError(f'kb_search_error:{exc}') from exc

        # Run domain_kb_grounding safety classifier (enforce_switch=False inside gated Call Lio bridge)
        safety_notices: list[str] = []
        try:
            grounding = dk_grounding.build_lio_domain_grounding(
                query,
                locale=loc,
                city_hint=city.strip() if isinstance(city, str) else None,
                as_of=today,
                max_entries=raw_limit,
                enforce_switch=False,
                root=self._kb_root,
            )
            matched_safety = {getattr(b, 'safety_kind', None) for b in grounding.blocks}
            prompt_lower = grounding.prompt_text.lower()
            if (
                'allergen_safety' in matched_safety
                or any(tok in query.lower() for tok in ('allerg', 'peanut', 'gluten', 'shellfish', 'sesame', '过敏', '花生'))
                or 'cross-contamination' in prompt_lower
                or '交叉污染' in grounding.prompt_text
            ):
                safety_notices.append(ALLERGEN_CROSS_CONTAMINATION_I18N[loc])
            if (
                'medical_nonclinical' in matched_safety
                or any(tok in query.lower() for tok in ('medicine', 'drug', 'dosage', 'pharmacy', 'diagnos', 'otc', '吃药', '剂量', '诊断', '药'))
            ):
                safety_notices.append(OTC_NON_CLINICAL_WARNING_I18N[loc])
        except Exception:
            # Grounding is additive safety enrichment; never crash verified KB search
            pass

        if not entries:
            spoken = sanitize_spoken_summary(_NOT_FOUND_SPOKEN_I18N['kb'][loc], locale=loc)
            return CallLioToolResult(
                call_id=call_id,
                tool_name='search_kb_4676',
                ok=True,
                spoken_summary=spoken,
                visual_blocks=(),
                safety_notices=tuple(dict.fromkeys(safety_notices)),
            )

        is_zh = loc == 'zh'
        visual_blocks: list[dict[str, object]] = []
        for entry in entries:
            title = _strip_controls(str(entry.get('title_zh' if is_zh else 'title_en') or entry.get('title_en') or ''))
            summary = _strip_controls(str(entry.get('summary_zh' if is_zh else 'summary_en') or entry.get('summary_en') or ''))
            steps_raw = entry.get('actionable_steps_zh' if is_zh else 'actionable_steps_en') or entry.get('actionable_steps_en') or ()
            steps = [_strip_controls(str(s)) for s in steps_raw if isinstance(s, str) and s.strip()][:4]
            is_official = bool(entry.get('is_official'))
            official_urls = _extract_official_urls(entry.get('sources') or ()) if is_official else []
            visual_blocks.append({
                'block_kind': 'kb_knowledge_card',
                'entry_id': str(entry.get('id') or ''),
                'domain': str(entry.get('domain') or ''),
                'title': title,
                'summary': summary[:420],
                'actionable_steps': steps,
                'evidence_level': str(entry.get('evidence_level') or 'community_experience'),
                'is_official': is_official,
                'source_tier': str(entry.get('source_tier') or 'S3'),
                'is_expired': bool(entry.get('is_expired')),
                'checked_on': str(entry.get('checked_on') or ''),
                'expires_on': str(entry.get('expires_on') or ''),
                'official_urls': official_urls,
                'official_url': official_urls[0] if official_urls else None,
            })

        top = visual_blocks[0]
        top_title = str(top['title'])
        top_summary = str(top['summary'])
        lead = f'{top_title}：{top_summary}' if is_zh else f'{top_title}: {top_summary}'
        has_medical_notice = OTC_NON_CLINICAL_WARNING_I18N[loc] in safety_notices
        has_allergen_notice = ALLERGEN_CROSS_CONTAMINATION_I18N[loc] in safety_notices
        if has_medical_notice:
            lead = f'{lead} {_SPOKEN_MEDICAL_CAUTION_I18N[loc]}'
        elif has_allergen_notice:
            lead = f'{lead} {ALLERGEN_CROSS_CONTAMINATION_I18N[loc]}'
        try:
            spoken = sanitize_spoken_summary(lead, locale=loc)
        except (MedicalRedlineError, CallLioComplianceError):
            fallback_msg = (
                _SPOKEN_MEDICAL_CAUTION_I18N[loc]
                if has_medical_notice
                else _SPOKEN_FALLBACK_I18N[loc]
            )
            spoken = sanitize_spoken_summary(fallback_msg, locale=loc)
        return CallLioToolResult(
            call_id=call_id,
            tool_name='search_kb_4676',
            ok=True,
            spoken_summary=spoken,
            visual_blocks=tuple(visual_blocks),
            safety_notices=tuple(dict.fromkeys(safety_notices)),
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

        matched: list[dict[str, Any]] = []
        if raw_place_id is not None:
            if type(raw_place_id) is not str or not raw_place_id.strip():
                raise CallLioToolValidationError('invalid_place_id')
            found = _resolve_place_by_id(raw_place_id.strip())
            if found is not None:
                matched = [found]
        else:
            city_slug = _resolve_place_city_from_input(raw_city) if raw_city is not None else None
            if raw_city is not None and city_slug is None:
                raise CallLioToolValidationError('unsupported_city')
            q_str = _strip_controls(raw_query)[:120] if isinstance(raw_query, str) and raw_query.strip() else None
            if city_slug is not None:
                try:
                    doc = _load_places_city_cached(city_slug)
                except FactFailure as exc:
                    raise CallLioToolValidationError(f'places_city_unavailable:{exc}') from exc
                matched = _search_places_in_city(doc, query=q_str, category=raw_category, limit=raw_limit)
            elif q_str is not None:
                # Search across loaded cities (exact name match first, then substring bounded)
                priority_cities = (
                    'beijing', 'shanghai', 'xian', 'chengdu', 'guangzhou', 'hangzhou', 'suzhou',
                    'hongkong', 'macau', 'chongqing', 'guilin', 'nanjing', 'zhangjiajie', 'lijiang', 'harbin',
                )
                ordered_cities = list(priority_cities) + [c for c in sorted(cj_places.CITIES) if c not in priority_cities]
                for c in ordered_cities:
                    try:
                        doc = _load_places_city_cached(c)
                    except FactFailure:
                        continue
                    exact = cj_places.match_name(doc, q_str)
                    if exact is not None and (raw_category is None or exact.get('category') == raw_category):
                        matched.append(exact)
                        if len(matched) >= raw_limit:
                            break
                if not matched:
                    for c in priority_cities:
                        try:
                            doc = _load_places_city_cached(c)
                        except FactFailure:
                            continue
                        matched.extend(_search_places_in_city(doc, query=q_str, category=raw_category, limit=raw_limit))
                        if len(matched) >= raw_limit:
                            matched = matched[:raw_limit]
                            break
            else:
                raise CallLioToolValidationError('place_id_city_or_query_required')

        if not matched:
            return CallLioToolResult(
                call_id=call_id,
                tool_name='lookup_place_125c',
                ok=True,
                spoken_summary=sanitize_spoken_summary(_NOT_FOUND_SPOKEN_I18N['place'][loc], locale=loc),
                visual_blocks=(),
            )

        is_zh = loc == 'zh'
        visual_blocks: list[dict[str, object]] = []
        for p in matched[:raw_limit]:
            official_rule = (
                match_official_only(
                    venue_name=str(p.get('name_zh') or ''),
                    destination_url=p.get('official_url') if isinstance(p.get('official_url'), str) else None,
                )
                or match_official_only(venue_name=str(p.get('name_en') or ''))
            )
            is_official_only = official_rule is not None
            official_url = official_rule.official_url if official_rule is not None else p.get('official_url')
            if not (isinstance(official_url, str) and official_url.startswith('https://')):
                official_url = None
            taxi_dest = cj_places.exact_taxi_destination(p)
            visual_blocks.append({
                'block_kind': 'place_info_card',
                'place_id': str(p['id']),
                'city': str(p['city']),
                'category': str(p['category']),
                'name_zh': str(p.get('name_zh') or ''),
                'name_en': str(p.get('name_en') or ''),
                'title': str(p.get('name_zh') if is_zh else (p.get('name_en') or p.get('name_zh') or '')),
                'address_zh': str(p.get('address_zh') or ''),
                'address_en': str(p.get('address_en') or ''),
                'nearest_metro': p.get('nearest_metro'),
                'hours_zh': p.get('hours_zh'),
                'intro': str(p.get('intro_short_zh') if is_zh else (p.get('intro_short_en') or p.get('intro_short_zh') or '')),
                'official_url': official_url,
                'official_only': is_official_only,
                'partner_links': False if is_official_only else True,
                'affiliate_allowed': not is_official_only,
                'taxi_destination': taxi_dest,
                'coord_status': cj_places.coord_status(p),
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

        doc = (
            cj_attraction.load_rules(self._booking_rules_path)
            if self._booking_rules_path is not None
            else _load_booking_rules_cached()
        )

        # 1. Exact ID match or cj_fact.attraction normalized name/alias match
        matched_rule: dict[str, Any] | None = None
        norm_target = cj_attraction.normalized(target)
        for rule in doc['rules']:
            if rule['id'].lower() == target.lower():
                matched_rule = rule
                break
            names = {cj_attraction.normalized(n) for n in (rule['name']['zh'], rule['name']['en'], *rule['aliases'])}
            if norm_target in names:
                matched_rule = rule
                break

        # 2. Cross-check 30/30 official-only 8-language matcher (e.g. DE "Verbotene Stadt", KO "자금성", RU "Запретный город")
        official_match = match_official_only(venue_id=target, venue_name=target)
        if matched_rule is None and official_match is not None:
            for rule in doc['rules']:
                if rule['id'] == official_match.venue_id:
                    matched_rule = rule
                    break

        if matched_rule is None:
            return CallLioToolResult(
                call_id=call_id,
                tool_name='lookup_booking_rule_49',
                ok=True,
                spoken_summary=sanitize_spoken_summary(_NOT_FOUND_SPOKEN_I18N['booking'][loc], locale=loc),
                visual_blocks=(),
            )

        # Strict ADR-0018 30/30 official_only zero-commission enforcement
        official_only = bool(matched_rule['official_only']) or (official_match is not None)
        partner_links = False if official_only else bool(matched_rule['partner_links'])
        if official_only and partner_links:
            raise CallLioComplianceError('adr0018_official_only_must_forbid_partner_links')

        is_stale = today >= cj_attraction.review_due(doc, matched_rule)
        is_zh = loc == 'zh'
        venue_name = str(matched_rule['name']['zh' if is_zh else 'en'])
        city_name = str(matched_rule['city']['zh' if is_zh else 'en'])
        channel_name = str(matched_rule['official_channel']['name']['zh' if is_zh else 'en'])
        channel_url = str(matched_rule['official_channel']['url'])
        if not channel_url.startswith('https://'):
            raise CallLioComplianceError('booking_rule_official_url_must_be_https')

        closed_days = list(matched_rule.get('closed_weekdays') or ())
        window_days = matched_rule.get('window_days')
        release_time = matched_rule.get('release_time')
        passport_policy = str(matched_rule.get('passport') or '')

        card: dict[str, object] = {
            'block_kind': 'booking_rule_card',
            'rule_id': str(matched_rule['id']),
            'venue_name': venue_name,
            'title': venue_name,
            'city': city_name,
            'requirement': str(matched_rule['requirement']),
            'window_days': None if is_stale else window_days,
            'release_time': None if is_stale else release_time,
            'passport': passport_policy,
            'closed_weekdays': closed_days,
            'open_on_public_holidays': matched_rule.get('open_on_public_holidays'),
            'limits': list(matched_rule['limits']['zh' if is_zh else 'en']),
            'notes': list(matched_rule['notes']['zh' if is_zh else 'en']),
            'official_channel_name': channel_name,
            'official_url': channel_url,
            'official_only': official_only,
            'partner_links': partner_links,
            'affiliate_allowed': not official_only,
            'commission_links': [],
            'recheck_required': is_stale,
            'checked_on': str(matched_rule['checked_on']),
        }

        if is_stale:
            lead = (
                f'{venue_name}需要关注官方预约规则。{_STALE_RECHECK_SPOKEN_I18N[loc]}'
                if is_zh
                else f'Check the official booking card for {venue_name}. {_STALE_RECHECK_SPOKEN_I18N[loc]}'
            )
        else:
            if is_zh:
                parts = [f'{venue_name}需提前 {window_days} 天预约' if window_days else f'{venue_name}预约规则已查到']
                if release_time:
                    parts.append(f'每日 {release_time} 放票')
                if closed_days:
                    parts.append('逢周一闭馆' if 'monday' in closed_days else f'闭馆日：{", ".join(closed_days)}')
                lead = '，'.join(parts) + '。'
            else:
                win_txt = f'opens {window_days} days ahead' if window_days else 'requires advance booking'
                rel_txt = f' at {release_time}' if release_time else ''
                close_txt = f' Closed on {", ".join(closed_days)}.' if closed_days else ''
                lead = f'{venue_name} {win_txt}{rel_txt}.{close_txt}'
        if official_only:
            lead = f'{lead} {_OFFICIAL_ONLY_SPOKEN_NOTE_I18N[loc]}'

        return CallLioToolResult(
            call_id=call_id,
            tool_name='lookup_booking_rule_49',
            ok=True,
            spoken_summary=sanitize_spoken_summary(lead, locale=loc),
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

        card: dict[str, object] = {
            'block_kind': 'showcard',
            'card_type': card_type,
            'title': zh_large_text[:40],
            'zh_large_text': zh_large_text,
            'address_zh': address_zh_out,
            'allergen_codes': allergen_codes,
            'allergen_warning': ALLERGEN_CROSS_CONTAMINATION_I18N[loc] if allergen_codes else None,
            'mandarin_read_aloud_supported': True,
            'flip_for_staff_supported': True,
            'non_clinical_safe': True,
        }
        spoken_key = 'allergy_safety' if (card_type == 'allergy_safety' or allergen_codes) else card_type
        spoken = sanitize_spoken_summary(_SHOWCARD_SPOKEN_I18N[spoken_key][loc], locale=loc)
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
        draft_record: dict[str, object] = {
            'draft_id': draft_id,
            'status': 'pending_confirmation',
            'persisted_to_trip': False,
            'requires_user_confirmation': True,
            'direct_write_blocked': True,
            'action': action,
            'day_index': day_index,
            'title': title,
            'place_id': place_id,
            'time_slot': time_slot,
            'notes': notes,
            'replaces_confirmed_items': replaces_items,
        }
        visual_card: dict[str, object] = {
            'block_kind': 'trip_draft_card',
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
