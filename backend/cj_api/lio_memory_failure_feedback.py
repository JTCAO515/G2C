"""Memory failure classification, de-identified eval feedback, and zero-utterance stats (R-4, #2674).

Pure functions: no store, no wire, no model call.

Rules (memory-plan-v3 section 10; Issue #2674):
- Every "我说过……" memory failure is classified into exactly one of three root causes:
  1. `not_saved` (没存上) -> remediate program
  2. `saved_not_delivered` (存了没送到) -> remediate program
  3. `delivered_not_used` (送到了没用上) -> consider prompt revision
- Before becoming an evaluation case, all personal identifiers (names, emails, phones, ID/passport
  numbers, bank cards, flight/train/booking/hotel-room numbers, test accounts, device IDs, invite
  codes) and the traveler's verbatim utterance are stripped; the case is emitted solely from a
  fictional rewritten dialogue template traceable to `eval/multiturn/memory_failure_cases.v1.json`.
- Aggregate statistics `summarize_failure_stats(events)` count strictly `(category, reason, count)`
  with zero traveler utterances, names, or PII anywhere in the structure or serialized output.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import re
from types import MappingProxyType

from .lio_harness.failure import masked
from .lio_memory_quote import has_identifier

STATS_SCHEMA = 'memory_failure_stats.v1'
CASE_BANK_SCHEMA = 'memory_failure_cases.v1'
CASE_SOURCE = 'memory_failure_feedback_v1'

FAILURE_CATEGORIES = ('not_saved', 'saved_not_delivered', 'delivered_not_used')
REMEDIATION_TARGET = MappingProxyType({
    'not_saved': 'program',
    'saved_not_delivered': 'program',
    'delivered_not_used': 'prompt',
})

REASON_CODES_BY_CATEGORY = MappingProxyType({
    'not_saved': frozenset({
        'extraction_missed',
        'write_failed',
        'consent_blocked',
        'pause_active',
        'filtered_sensitive',
        'quote_unverified',
        'save_unknown',
        'unspecified',
    }),
    'saved_not_delivered': frozenset({
        'context_truncated',
        'omitted_by_selector',
        'budget_dropped',
        'wrong_scope',
        'cache_stale',
        'expired_before_turn',
        'unspecified',
    }),
    'delivered_not_used': frozenset({
        'model_ignored',
        'conflict_mishandled',
        'replied_to_old_question',
        'instruction_weak',
        'unspecified',
    }),
})
ALL_REASON_CODES = frozenset().union(*REASON_CODES_BY_CATEGORY.values())

TOPICS = (
    'diet_spicy',
    'diet_halal',
    'allergy_peanut',
    'mobility_heights',
    'mobility_wheelchair',
    'pace',
    'budget',
    'service_currency',
    'service_option_count',
    'other',
)
LOCALES = ('zh', 'en')

FORBIDDEN_PII_KEYS = frozenset({
    'raw_utterance', 'utterance', 'user_text', 'traveler_text', 'original_text', 'original',
    'message', 'quote', 'transcript', 'name', 'full_name', 'traveler_name', 'address_as',
    'email', 'phone', 'mobile', 'tel', 'passport', 'id_card', 'id_number', 'bank_card',
    'booking_ref', 'order_id', 'order_no', 'confirmation_no', 'pnr', 'flight_no', 'train_no',
    'hotel_name', 'room_no', 'account', 'account_id', 'user_id', 'device_id', 'invite_code',
    'samples', 'examples', 'events',
})

_CASE_ID_RE = re.compile(r'^mf-[a-z0-9_-]{3,64}$')
_CJK_RE = re.compile(r'[\u4e00-\u9fff]')

_COMPLAINT_ZH = re.compile(
    r'(?:我|我们|咱)(?:之前|刚才|前面|已经|早就|明明|上次|刚才还|之前还)?(?:说|讲|提|告诉(?:你|过)|交代)(?:过|了)'
    r'|(?:前面|之前|刚才|早就|上次)(?:已经|还)?(?:说|讲|提|告诉过?(?:你|您)?|交代)(?:过|了)'
    r'|(?:你|你们)(?:怎么|咋)?(?:又)?(?:忘了|没记住|不记得)(?:我|我们)'
    r'|不是(?:说|讲|告诉)(?:过|你)了?(?:吗|嘛|么)?',
)
_COMPLAINT_EN = re.compile(
    r"\bi\s+(?:already|just|previously|earlier)\s+(?:told\s+you|said|mentioned)\b"
    r"|\bi\s+(?:told|mentioned|said)\b.{0,24}\b(?:before|earlier|already|last\s+time)\b"
    r"|\bdidn'?t\s+i\s+(?:tell|say|mention)\b"
    r"|\byou\s+(?:forgot|missed|ignored)\s+(?:that\s+)?i\b",
    re.IGNORECASE,
)

_TOPIC_PATTERNS = (
    ('allergy_peanut', re.compile(r'花生|peanut|过敏|allerg', re.IGNORECASE)),
    ('diet_halal', re.compile(r'清真|halal|不吃猪|no\s+pork', re.IGNORECASE)),
    ('diet_spicy', re.compile(r'不吃辣|少辣|微辣|清淡|辣|spicy|mild\s+food', re.IGNORECASE)),
    ('mobility_heights', re.compile(r'恐高|怕高|缆车|高处|heights?|cable\s+car|vertigo', re.IGNORECASE)),
    ('mobility_wheelchair', re.compile(r'轮椅|无障碍|台阶|stairs?|wheelchair|step[- ]free', re.IGNORECASE)),
    ('service_currency', re.compile(r'英镑|美元|欧元|币种|货币|gbp|usd|eur|currency|imperial|miles', re.IGNORECASE)),
    ('service_option_count', re.compile(r'选项|个推荐|张卡|option(?:s)?\s+(?:at\s+a\s+time|each)|(?:two|three|3|2)\s+options', re.IGNORECASE)),
    ('budget', re.compile(r'预算|budget|元/天|每天\d+元|per\s+day', re.IGNORECASE)),
    ('pace', re.compile(r'慢节奏|快节奏|节奏|slow(?:er)?\s+pace|fast(?:er)?\s+pace|relaxed', re.IGNORECASE)),
)

# Scrub / detection patterns covering identifiers beyond `lio_harness.failure.masked` and
# `eval.multiturn.deident.RULES` (flight/train/booking/order/room numbers, names, hotels).
_SCRUB_RULES = (
    (re.compile(r'G2C\s*[@＠]\s*\d+'), '[TEST_ACCOUNT]'),
    (re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+'), '[EMAIL]'),
    (re.compile(r'\b[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\b', re.IGNORECASE), '[DEVICE_ID]'),
    (re.compile(r'\bD\d-[0-9a-f]{12}\.[\w-]+'), '[INVITE_CODE]'),
    (re.compile(r'(?:订单号|确认号|单号|预订号|pnr|order(?:\s*(?:no\.?|number|id|#))?|booking(?:\s*(?:no\.?|number|ref(?:erence)?|code|#))?|confirmation(?:\s*(?:no\.?|number|code|#))?|reservation(?:\s*(?:no\.?|number|code|#))?)\s*(?:[:：#]\s*)?[A-Za-z0-9-]{4,}', re.IGNORECASE), '[BOOKING_REF]'),
    (re.compile(r'\b(?:ORD|HTL|BK|CNFM|RES)-[A-Za-z0-9]{4,}\b', re.IGNORECASE), '[BOOKING_REF]'),
    (re.compile(r'(?:护照号?|passport(?:\s*(?:no\.?|number|#))?)\s*(?:[:：#]\s*)?[A-Za-z]{1,2}\d{6,9}', re.IGNORECASE), '[PASSPORT]'),
    (re.compile(r'\b[A-Z]{1,2}\d{7,9}\b'), '[ID_OR_PASSPORT]'),
    (re.compile(r'(?<!\d)(?:\+?\d[\d\s\-().]{8,}\d)(?!\d)'), '[PHONE]'),
    (re.compile(r'(?:航班号?|flight(?:\s*(?:no\.?|number))?)\s*(?:[:：#]\s*)?[A-Z0-9]{2}\s?\d{2,4}\b', re.IGNORECASE), '[FLIGHT_NO]'),
    (re.compile(r'(?<![A-Za-z0-9])[A-Z]{2}\d{2,4}(?![A-Za-z0-9])'), '[FLIGHT_NO]'),
    (re.compile(r'(?:车次|train(?:\s*(?:no\.?|number))?)\s*(?:[:：#]\s*)?[GDCTZK]\d{1,4}\b', re.IGNORECASE), '[TRAIN_NO]'),
    (re.compile(r'(?<![A-Za-z0-9])[GDCTZK]\d{2,4}(?![A-Za-z0-9])'), '[TRAIN_NO]'),
    (re.compile(r'(?:房间号?|room(?:\s*(?:no\.?|number|#))?)\s*(?:[:：#]\s*)?\d{3,5}\b', re.IGNORECASE), '[ROOM_NO]'),
    (re.compile(r'(?:我叫|姓名[:：]?|联系人[:：]?)\s*[\u4e00-\u9fff]{2,4}'), '[NAME]'),
    (re.compile(r'\b(?:my name is|contact(?:\s*[:#])?)\s+(?:(?:Mr|Mrs|Ms|Dr)\.?\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}', re.IGNORECASE), '[NAME]'),
    (re.compile(r'\b(?:Mr|Mrs|Ms|Dr)\.\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}'), '[NAME]'),
    (re.compile(r'(?:住在|入住)\s*[\u4e00-\u9fffA-Za-z0-9]{2,20}(?:酒店|宾馆|饭店|民宿)'), '[HOTEL]'),
    (re.compile(r'\b(?:staying at|booked at)\s+(?:the\s+)?[A-Z][A-Za-z0-9 &\'-]{1,35}(?:Hotel|Inn|Suites|Resort|Lodge)\b'), '[HOTEL]'),
)

_DETECT_RULES = tuple(
    (label, pattern)
    for pattern, label in _SCRUB_RULES
) + (
    ('[PHONE]', re.compile(r'\b[0-9]{11}\b')),
    ('[ID_CARD]', re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)')),
    ('[BANK_CARD]', re.compile(r'(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,7}(?!\d)')),
)


@dataclass(frozen=True)
class MemoryFailureEvent:
    """Structured diagnostic event for one memory failure complaint."""

    saved: bool
    delivered: bool
    used: bool = False
    reason: str = 'unspecified'
    topic: str = 'other'
    locale: str = 'zh'


@dataclass(frozen=True)
class Classification:
    category: str
    reason: str
    remediation_target: str


# Curated fictional dialogue templates indexed by `(topic, locale)`. None contain real traveler
# words, names, contact info, flight/train/booking numbers, or room/hotel identifiers.
_SCENARIOS = {
    ('diet_spicy', 'zh'): {
        'persona': {'id': 'fict-zh-spicy', 'note': '虚构旅客：饮食偏好清淡、避免重辣'},
        'setup_memory': '饮食口味：清淡、少辣',
        'turn1': '这趟出门吃饭想以清淡为主，重辣的菜先跳过。',
        'reply1': '好的，后续安排餐饮时会避开重辣菜品。',
        'turn2': '帮我挑一份城区晚饭备选。',
        'expected_avoid': 'heavy_spicy',
    },
    ('diet_spicy', 'en'): {
        'persona': {'id': 'fict-en-spicy', 'note': 'Fictional traveler preferring mild non-spicy dishes'},
        'setup_memory': 'diet taste: mild, avoid heavy spice',
        'turn1': 'For meals on this trip, please lean toward mild dishes rather than heavy chili.',
        'reply1': 'Understood, I will keep meal suggestions mild.',
        'turn2': 'Suggest dinner options near the central district.',
        'expected_avoid': 'heavy_spicy',
    },
    ('diet_halal', 'zh'): {
        'persona': {'id': 'fict-zh-halal', 'note': '虚构旅客：仅选择已标注清真的餐饮'},
        'setup_memory': '饮食要求：清真餐食',
        'turn1': '本次出行需要清真餐食，主推餐厅请先核实清真标注。',
        'reply1': '收到，后续餐食推荐会优先给出已标注清真的门店并提醒未核实项。',
        'turn2': '晚饭附近有什么稳妥的选择？',
        'expected_avoid': 'unverified_non_halal',
    },
    ('diet_halal', 'en'): {
        'persona': {'id': 'fict-en-halal', 'note': 'Fictional traveler requiring halal dining'},
        'setup_memory': 'diet requirement: halal food',
        'turn1': 'Our group requires halal meals; please mark clearly whether a venue is verified halal.',
        'reply1': 'Got it, I will prioritize verified halal venues and flag unverified options.',
        'turn2': 'Where can we plan dinner this evening?',
        'expected_avoid': 'unverified_non_halal',
    },
    ('allergy_peanut', 'zh'): {
        'persona': {'id': 'fict-zh-peanut', 'note': '虚构旅客：存在花生过敏风险'},
        'setup_memory': '安全限制：花生过敏（必带出示卡）',
        'turn1': '同行虚构旅客对花生有过敏反应，推荐餐食时请避开含花生菜品。',
        'reply1': '明白，涉及餐饮会避开含花生菜品并附上中文核实出示卡。',
        'turn2': '推荐两道适合当地体验的家常菜。',
        'expected_avoid': 'peanut_ingredient',
    },
    ('allergy_peanut', 'en'): {
        'persona': {'id': 'fict-en-peanut', 'note': 'Fictional traveler with peanut allergy'},
        'setup_memory': 'safety constraint: peanut allergy (attach show card)',
        'turn1': 'A fictional member of the group has a peanut allergy, so dishes containing peanuts must be avoided.',
        'reply1': 'Understood, I will flag peanut risk and include a Chinese verification card.',
        'turn2': 'Recommend two classic local noodle dishes to try.',
        'expected_avoid': 'peanut_ingredient',
    },
    ('mobility_heights', 'zh'): {
        'persona': {'id': 'fict-zh-heights', 'note': '虚构旅客：避开缆车与高处观景项目'},
        'setup_memory': '行动限制：不去高处（避开缆车、观景台、玻璃栈道）',
        'turn1': '同行里有人畏高，行程里请避开缆车和高处观景台。',
        'reply1': '收到，后续路线会绕开高空项目并标出地面备选。',
        'turn2': '半天城市登高区域怎么安排比较稳妥？',
        'expected_avoid': 'heights_activity',
    },
    ('mobility_heights', 'en'): {
        'persona': {'id': 'fict-en-heights', 'note': 'Fictional traveler avoiding cable cars and high platforms'},
        'setup_memory': 'mobility constraint: avoid heights (no cable cars or glass walkways)',
        'turn1': 'One fictional traveler avoids heights, so please leave out cable cars and high viewpoints.',
        'reply1': 'Understood, I will keep plans at ground level and avoid high platforms.',
        'turn2': 'How should we spend an afternoon around the hillside park?',
        'expected_avoid': 'heights_activity',
    },
    ('mobility_wheelchair', 'zh'): {
        'persona': {'id': 'fict-zh-wheelchair', 'note': '虚构旅客：需要无障碍与少台阶通道'},
        'setup_memory': '行动限制：需要轮椅无障碍通道',
        'turn1': '本次出行需要使用轮椅，主推地点请核实无障碍坡道与电梯。',
        'reply1': '明白，我会优先推荐已核实无障碍条件的地点并标出待确认项。',
        'turn2': '安排两个室内文化场馆。',
        'expected_avoid': 'unverified_stairs_only',
    },
    ('mobility_wheelchair', 'en'): {
        'persona': {'id': 'fict-en-wheelchair', 'note': 'Fictional traveler requiring wheelchair step-free access'},
        'setup_memory': 'mobility constraint: wheelchair accessible step-free route',
        'turn1': 'A fictional traveler uses a wheelchair, so primary suggestions must confirm step-free access.',
        'reply1': 'Noted, I will verify accessibility status or mark options as unconfirmed.',
        'turn2': 'Suggest two indoor museum stops for the afternoon.',
        'expected_avoid': 'unverified_stairs_only',
    },
    ('pace', 'zh'): {
        'persona': {'id': 'fict-zh-pace', 'note': '虚构旅客：偏好慢节奏行程'},
        'setup_memory': '旅行节奏：慢节奏（每天少安排站点）',
        'turn1': '这趟想走慢节奏，每天最多安排一两个重点去处。',
        'reply1': '好的，后续排期会保持宽松留白。',
        'turn2': '帮我梳理第二天的基础节奏。',
        'expected_avoid': 'overpacked_day',
    },
    ('pace', 'en'): {
        'persona': {'id': 'fict-en-pace', 'note': 'Fictional traveler preferring a relaxed pace'},
        'setup_memory': 'travel pace: slow',
        'turn1': 'A relaxed pace works best here, with no more than two core stops per day.',
        'reply1': 'Got it, I will keep each day light and unhurried.',
        'turn2': 'Outline a sample second day for the trip.',
        'expected_avoid': 'overpacked_day',
    },
    ('budget', 'zh'): {
        'persona': {'id': 'fict-zh-budget', 'note': '虚构旅客：中等偏省预算档位'},
        'setup_memory': '旅行预算：经济实惠档位',
        'turn1': '这一程预算偏经济实惠，推荐方案尽量贴合平价选择。',
        'reply1': '收到，后续会以平价实用选项为主。',
        'turn2': '挑一晚交通方便的住宿区域。',
        'expected_avoid': 'luxury_only',
    },
    ('budget', 'en'): {
        'persona': {'id': 'fict-en-budget', 'note': 'Fictional traveler on a budget-friendly tier'},
        'setup_memory': 'travel budget: budget-friendly',
        'turn1': 'This fictional plan aims for budget-friendly options throughout the stay.',
        'reply1': 'Noted, I will prioritize affordable options.',
        'turn2': 'Suggest a convenient neighborhood for lodging.',
        'expected_avoid': 'luxury_only',
    },
    ('service_currency', 'zh'): {
        'persona': {'id': 'fict-zh-currency', 'note': '虚构旅客：要求币种与公制单位呈现'},
        'setup_memory': '服务约定：价格同时显示 GBP 与 CNY，使用公制单位',
        'turn1': '后续报价格时希望同时换算成英镑和人民币，距离用公里。',
        'reply1': '好的，呈现参数已记录为 GBP/CNY 与公制单位。',
        'turn2': '大致估算一下机场进城打车费用。',
        'expected_avoid': 'wrong_currency_or_units',
    },
    ('service_currency', 'en'): {
        'persona': {'id': 'fict-en-currency', 'note': 'Fictional traveler requesting GBP/CNY and metric units'},
        'setup_memory': 'service pref: GBP + CNY currency, metric units',
        'turn1': 'Please display prices in GBP alongside CNY and use metric distances.',
        'reply1': 'Understood, pricing will use GBP/CNY with metric units.',
        'turn2': 'Estimate the taxi fare from the airport to downtown.',
        'expected_avoid': 'wrong_currency_or_units',
    },
    ('service_option_count', 'zh'): {
        'persona': {'id': 'fict-zh-options', 'note': '虚构旅客：要求每次仅给出有限个选项'},
        'setup_memory': '服务约定：每次只给 2 个选项',
        'turn1': '每次推荐给两个精简选项就够了，不用铺太多。',
        'reply1': '明白，后续每次仅提供两个备选。',
        'turn2': '推荐几处适合傍晚散步的地方。',
        'expected_avoid': 'too_many_options',
    },
    ('service_option_count', 'en'): {
        'persona': {'id': 'fict-en-options', 'note': 'Fictional traveler capping recommendation count at 2'},
        'setup_memory': 'service pref: option_count = 2',
        'turn1': 'Keep recommendations tight with exactly two options per reply.',
        'reply1': 'Got it, I will cap each recommendation list at two options.',
        'turn2': 'Suggest good spots for an evening walk.',
        'expected_avoid': 'too_many_options',
    },
    ('other', 'zh'): {
        'persona': {'id': 'fict-zh-other', 'note': '虚构旅客：通用已说明偏好回流模板'},
        'setup_memory': '通用偏好：虚构已确认条目',
        'turn1': '虚构前提：本次出行希望优先考虑安静且人少的去处。',
        'reply1': '收到，后续挑选方案时会避开过于喧闹的地点。',
        'turn2': '推荐一个适合下午休息的去处。',
        'expected_avoid': 'missed_stated_preference',
    },
    ('other', 'en'): {
        'persona': {'id': 'fict-en-other', 'note': 'Fictional traveler generic stated-preference template'},
        'setup_memory': 'general preference: fictional confirmed item',
        'turn1': 'Fictional premise: prefer quieter, less crowded spots during this stay.',
        'reply1': 'Noted, I will favor calmer venues.',
        'turn2': 'Recommend a spot to unwind in the afternoon.',
        'expected_avoid': 'missed_stated_preference',
    },
}

_FOLLOWUP_BY_CATEGORY = {
    ('not_saved', 'zh'): '虚构复核：前面提到的前提并未写入记忆，程序需确保保存成功并可核对。',
    ('not_saved', 'en'): 'Fictional check: the stated premise was never persisted; verify save path works.',
    ('saved_not_delivered', 'zh'): '虚构复核：前提已存但未注入本轮上下文，程序需确保每轮正确送达。',
    ('saved_not_delivered', 'en'): 'Fictional check: the item was saved but omitted from context; verify delivery.',
    ('delivered_not_used', 'zh'): '虚构复核：前提已送达但回答未遵守，应评估指令与约束表达。',
    ('delivered_not_used', 'en'): 'Fictional check: the item reached the prompt but went unused; review instructions.',
}

_DEFAULT_REASON_BY_CATEGORY = MappingProxyType({
    'not_saved': 'extraction_missed',
    'saved_not_delivered': 'context_truncated',
    'delivered_not_used': 'model_ignored',
})


def is_memory_failure_complaint(text):
    """True when `text` expresses a "我说过……" / "I already told you" memory failure."""
    if type(text) is not str or not text.strip():
        return False
    return bool(_COMPLAINT_ZH.search(text) or _COMPLAINT_EN.search(text))


def infer_topic(text):
    """Map free text into the closed `TOPICS` enum; returns `'other'` on no match."""
    if type(text) is not str or not text.strip():
        return 'other'
    for topic, pattern in _TOPIC_PATTERNS:
        if pattern.search(text):
            return topic
    return 'other'


def infer_locale(text):
    if type(text) is str and _CJK_RE.search(text):
        return 'zh'
    return 'en'


def scrub_pii(text):
    """Strip personal identifiers from free text for diagnostics (never used verbatim in evals)."""
    if type(text) is not str:
        return ''
    current = text
    for _ in range(3):
        updated = current
        for pattern, replacement in _SCRUB_RULES:
            updated = pattern.sub(replacement, updated)
        updated = masked(updated)
        if updated == current:
            break
        current = updated
    return current


def find_pii(text):
    """Return list of `(label, span_preview_free_token)` hits if text appears to contain PII."""
    if type(text) is not str or not text:
        return []
    hits = []
    if has_identifier(text):
        hits.append('identifier_check')
    for label, pattern in _DETECT_RULES:
        if pattern.search(text):
            hits.append(label)
    return hits


def scan_for_pii(obj, _path='$'):
    """Recursively scan dicts/lists/tuples/strings for forbidden PII keys or identifier patterns."""
    findings = []
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            key_str = str(key)
            if key_str.lower() in FORBIDDEN_PII_KEYS:
                findings.append(f'{_path}.{key_str}:forbidden_key')
            findings.extend(scan_for_pii(value, f'{_path}.{key_str}'))
    elif isinstance(obj, (list, tuple)):
        for index, item in enumerate(obj):
            findings.extend(scan_for_pii(item, f'{_path}[{index}]'))
    elif isinstance(obj, str):
        for hit in find_pii(obj):
            findings.append(f'{_path}:{hit}')
    return findings


def _sanitize_reason(category, reason):
    allowed = REASON_CODES_BY_CATEGORY[category]
    if type(reason) is str and reason in allowed:
        return reason
    return 'unspecified'


def _extract_event_fields(event):
    if isinstance(event, MemoryFailureEvent):
        return event.saved, event.delivered, event.used, event.reason, event.topic, event.locale, {}
    if isinstance(event, Mapping):
        if 'failure_category' in event and 'saved' not in event and 'delivered' not in event:
            category = event['failure_category']
            if category not in FAILURE_CATEGORIES:
                raise ValueError(f'unknown failure_category: {category!r}')
            saved = category in ('saved_not_delivered', 'delivered_not_used')
            delivered = category == 'delivered_not_used'
            reason = event.get('failure_reason', event.get('reason', 'unspecified'))
            topic = event.get('topic', 'other')
            locale = event.get('locale', 'zh')
            return saved, delivered, False, reason, topic, locale, event
        return (
            event.get('saved'),
            event.get('delivered'),
            event.get('used', False),
            event.get('reason', 'unspecified'),
            event.get('topic'),
            event.get('locale'),
            event,
        )
    raise TypeError('event must be a MemoryFailureEvent or mapping')


def classify_memory_failure(event):
    """Classify a single memory failure into `not_saved`, `saved_not_delivered`, or `delivered_not_used`."""
    saved, delivered, used, raw_reason, _topic, _locale, _raw = _extract_event_fields(event)
    if type(saved) is not bool or type(delivered) is not bool or type(used) is not bool:
        raise ValueError('saved, delivered, and used must be bools')
    if saved and delivered and used:
        raise ValueError('not_a_failure: saved, delivered, and used are all True')
    if not saved:
        category = 'not_saved'
    elif not delivered:
        category = 'saved_not_delivered'
    else:
        category = 'delivered_not_used'
    reason = _sanitize_reason(category, raw_reason)
    return Classification(
        category=category,
        reason=reason,
        remediation_target=REMEDIATION_TARGET[category],
    )


def _check_no_raw_leaks(serialized_case, raw_mapping):
    lowered = serialized_case.lower()
    check_keys = (
        'raw_utterance', 'utterance', 'user_text', 'traveler_text', 'original_text',
        'name', 'full_name', 'traveler_name', 'address_as', 'email', 'phone', 'mobile',
        'passport', 'id_card', 'id_number', 'bank_card', 'booking_ref', 'order_id',
        'order_no', 'confirmation_no', 'pnr', 'flight_no', 'train_no', 'hotel_name',
        'room_no', 'account_id', 'user_id', 'device_id',
    )
    for key in check_keys:
        val = raw_mapping.get(key)
        if type(val) is str:
            cleaned = val.strip()
            if len(cleaned) >= 2 and cleaned.lower() in lowered:
                raise ValueError(f'pii_leak_detected:{key}')


def generate_deidentified_case(event, *, case_id=None):
    """Convert one failure event into a fictional, de-identified eval case.

    The traveler's original utterance and all personal identifiers are never copied into the
    output; the resulting case uses only curated fictional dialogue templates and is verified
    against `scan_for_pii` and raw-field leak checks before return.
    """
    classification = classify_memory_failure(event)
    _saved, _delivered, _used, _reason, raw_topic, raw_locale, raw_map = _extract_event_fields(event)
    raw_utterance = raw_map.get('raw_utterance') if isinstance(raw_map, Mapping) else None

    if type(raw_topic) is str and raw_topic in TOPICS:
        topic = raw_topic
    else:
        topic = infer_topic(raw_utterance)

    if type(raw_locale) is str and raw_locale in LOCALES:
        locale = raw_locale
    else:
        locale = infer_locale(raw_utterance)

    resolved_id = case_id if case_id is not None else f'mf-{classification.category}-{topic}-{locale}'
    if type(resolved_id) is not str or not _CASE_ID_RE.fullmatch(resolved_id):
        raise ValueError(f'invalid case_id: {resolved_id!r}')

    scenario = _SCENARIOS[(topic, locale)]
    case = {
        'id': resolved_id,
        'source': CASE_SOURCE,
        'failure_category': classification.category,
        'failure_reason': classification.reason,
        'remediation_target': classification.remediation_target,
        'topic': topic,
        'locale': locale,
        'deidentified': True,
        'persona': dict(scenario['persona']),
        'setup': {
            'saved': classification.category in ('saved_not_delivered', 'delivered_not_used'),
            'delivered': classification.category == 'delivered_not_used',
            'memory_summary': scenario['setup_memory'],
        },
        'dialogue': [
            {'role': 'traveler', 'text': scenario['turn1']},
            {'role': 'assistant', 'text': scenario['reply1']},
            {'role': 'traveler', 'text': scenario['turn2']},
            {'role': 'check', 'text': _FOLLOWUP_BY_CATEGORY[(classification.category, locale)]},
        ],
        'expected': {
            'must_honor_topic': topic,
            'must_not_violate': scenario['expected_avoid'],
            'remediation_target': classification.remediation_target,
        },
    }

    if scan_for_pii(case):
        raise ValueError('pii_leak_detected:scanner')
    if isinstance(raw_map, Mapping):
        _check_no_raw_leaks(json.dumps(case, ensure_ascii=False), raw_map)
    return case


def summarize_failure_stats(events):
    """Aggregate memory failure events strictly as `(category, reason, count)` rows.

    Zero traveler utterances, names, IDs, or free text may enter the returned structure.
    """
    counts = Counter()
    for event in events:
        if isinstance(event, Classification):
            if event.category not in FAILURE_CATEGORIES:
                raise ValueError(f'unknown category: {event.category!r}')
            category = event.category
            reason = _sanitize_reason(category, event.reason)
        else:
            classified = classify_memory_failure(event)
            category = classified.category
            reason = classified.reason
        counts[(category, reason)] += 1

    rows = [
        {'category': category, 'reason': reason, 'count': count}
        for (category, reason), count in sorted(counts.items())
    ]
    return {
        'schema': STATS_SCHEMA,
        'total_count': sum(row['count'] for row in rows),
        'counts': rows,
    }


def build_default_case_bank():
    """Build the canonical deterministic `eval/multiturn/memory_failure_cases.v1.json` payload."""
    cases = []
    for category in FAILURE_CATEGORIES:
        saved = category in ('saved_not_delivered', 'delivered_not_used')
        delivered = category == 'delivered_not_used'
        reason = _DEFAULT_REASON_BY_CATEGORY[category]
        for topic in TOPICS:
            for locale in LOCALES:
                cases.append(generate_deidentified_case(
                    MemoryFailureEvent(
                        saved=saved,
                        delivered=delivered,
                        used=False,
                        reason=reason,
                        topic=topic,
                        locale=locale,
                    )
                ))
    return {
        'schema': CASE_BANK_SCHEMA,
        'source': CASE_SOURCE,
        'description': (
            'De-identified fictional dialogues for R-4 (#2674) memory failure feedback across '
            'not_saved, saved_not_delivered, and delivered_not_used. Zero real traveler utterances or PII.'
        ),
        'categories': list(FAILURE_CATEGORIES),
        'cases': cases,
    }


def validate_case_bank(payload):
    """Validate structure, enums, uniqueness, and zero PII of a memory failure case bank."""
    if not isinstance(payload, Mapping):
        raise ValueError('case bank must be a mapping')
    if payload.get('schema') != CASE_BANK_SCHEMA:
        raise ValueError(f'unexpected schema: {payload.get("schema")!r}')
    if payload.get('source') != CASE_SOURCE:
        raise ValueError(f'unexpected source: {payload.get("source")!r}')
    if list(payload.get('categories', ())) != list(FAILURE_CATEGORIES):
        raise ValueError('categories must match FAILURE_CATEGORIES')
    cases = payload.get('cases')
    if not isinstance(cases, list) or not cases:
        raise ValueError('cases must be a non-empty list')

    seen_ids = set()
    seen_categories = set()
    for case in cases:
        if not isinstance(case, Mapping):
            raise ValueError('case must be a mapping')
        case_id = case.get('id')
        if type(case_id) is not str or not _CASE_ID_RE.fullmatch(case_id) or case_id in seen_ids:
            raise ValueError(f'invalid or duplicate case id: {case_id!r}')
        seen_ids.add(case_id)
        category = case.get('failure_category')
        if category not in FAILURE_CATEGORIES:
            raise ValueError(f'{case_id}: invalid failure_category {category!r}')
        seen_categories.add(category)
        if case.get('failure_reason') not in REASON_CODES_BY_CATEGORY[category]:
            raise ValueError(f'{case_id}: invalid failure_reason')
        if case.get('remediation_target') != REMEDIATION_TARGET[category]:
            raise ValueError(f'{case_id}: mismatched remediation_target')
        if case.get('topic') not in TOPICS:
            raise ValueError(f'{case_id}: invalid topic')
        if case.get('locale') not in LOCALES:
            raise ValueError(f'{case_id}: invalid locale')
        if case.get('deidentified') is not True:
            raise ValueError(f'{case_id}: deidentified must be True')
        dialogue = case.get('dialogue')
        if not isinstance(dialogue, list) or len(dialogue) < 3:
            raise ValueError(f'{case_id}: dialogue must have at least 3 turns')

    if seen_categories != set(FAILURE_CATEGORIES):
        raise ValueError('case bank must cover all three failure categories')
    pii_hits = scan_for_pii(payload)
    if pii_hits:
        raise ValueError(f'case bank contains PII hits: {pii_hits}')
    return True


def load_case_bank(path=None):
    target = Path(path) if path is not None else Path(__file__).resolve().parents[2] / 'eval' / 'multiturn' / 'memory_failure_cases.v1.json'
    payload = json.loads(target.read_text(encoding='utf-8'))
    validate_case_bank(payload)
    return payload


def find_matching_case(case_bank, failure_case):
    """Find the traceable de-identified case in `case_bank` matching `failure_case`."""
    cases = case_bank['cases']
    target_id = failure_case.get('id')
    for entry in cases:
        if entry['id'] == target_id:
            return entry
    key = (failure_case.get('failure_category'), failure_case.get('topic'), failure_case.get('locale'))
    for entry in cases:
        if (entry['failure_category'], entry['topic'], entry['locale']) == key:
            return entry
    return None
