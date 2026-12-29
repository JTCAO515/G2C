"""G2C v4 (Build 109 Phase 3-A) — Dual-Track Planning Engine (Tier 1 100-City Fast Track + Tier 2 Amap POI Dynamic Whitelist).

Implements Spec §2.1, §2.2, §4, §5, §7 Phase 3, and Adversarial Tests #01, #02, #03, #04, #21, #24, #25, #27:
- **Zero-compromise `VERIFY_BEFORE_EMIT` iron rule**:
  Anchored directly to `cj_api.lio_harness.streaming.VERIFY_BEFORE_EMIT`. Multi-day and single-day
  planning NEVER emit a partial `verified_block` until cross-day dependencies, administrative
  parent-chain geo ownership, safety/allergy/wheelchair/closed-day constraints, and 10/10
  official-exclusive venue neutrality all pass atomically. If Day 1 is valid while Day 3 violates
  cross-city rules or suffers a supplier drop, the ENTIRE plan fails closed (`verified=False`,
  `verified_block_count=0`, `rendered=None`, `downgraded_to_consult=False`, Case #24).
- **Tier 1 Fast Track (100 curated city packs / 98 prefectures; budget 2.5–4.5s)**:
  Cached, SHA-256 version-stamped read-only index over `knowledge/places/*.v1.json` +
  `knowledge/attractions/booking-rules.v1.json`. Deterministic local feasibility solver (hard
  constraints first -> soft preference ranking -> fixed tie-break order) + <=120-token compact
  candidate selection vector codec (`encode_compact_vector` / `decode_compact_vector`).
- **Tier 2 Long-Tail & Custom Track (all-China coverage outside curated Tier 1 cities or sparse/niche venues; budget 4.0–6.0s)**:
  Injectable `AmapPoiLookupPort` strictly wrapped by `MeteringBudgetGatePort` (every outbound
  call pre-checked & reserved before hitting Amap; impossible to bypass; explicit error on failure
  with ZERO silent supplier switching or legacy-chain fallback). Concurrent fan-out populates a
  per-turn immutable canonical whitelist validated through `CanonicalGeoRegistry.with_tier2_amap_pois`.
- **10/10 Official-Exclusive Neutrality Gate (Case #21)**:
  Reuses `OfficialExclusiveNeutralityGate` across all 10 `partner_links=false` venues in
  `knowledge/attractions/booking-rules.v1.json`; ranking and emitted links are 100% invariant to
  commission/affiliate injections, stripping all affiliate params, sniping, and proxy-pay channels.
- **Cross-City Structured Pace Migration (Case #27)**:
  `extract_pace_profile_from_source` copies ONLY structured `pace` fields (`level`, `stops_per_day`,
  `include_dining`, `preferred_slots`) across all 8 locales (App 7 + web `de`), guaranteeing ZERO
  source-city hotels, landmarks, IDs, or chat leakage.
- **Zero legacy planning imports (Case #26)**:
  Never imports `local_lio_planning` or `local_lio_national`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import posixpath
import re
import threading
import time
from typing import Any, Callable, Iterable, Literal, Mapping, Protocol, Sequence
import unicodedata
from urllib.parse import parse_qsl, unquote, unquote_plus, urlparse
from uuid import uuid4

from cj_api.lio_harness import streaming as harness_streaming
from cj_api.lio_v4_geo import (
    ALLOWED_PACES,
    ALLOWED_SLOTS,
    BOOKING_RULES_PATH,
    CITY_BOXES_PATH,
    OPAQUE_ID_PATTERN,
    PLACES_DIR,
    TRAIN_NO_PATTERN,
    CanonicalGeoEntity,
    CanonicalGeoRegistry,
    GeoViolation,
    NeutralChannelDecision,
    OfficialExclusiveNeutralityGate,
    OfficialExclusiveVenue,
    PaceLevel,
    PlanLegSpec,
    PlanMode,
    PlanNodeSpec,
    PlanProjectionRequest,
    PlanValidationResult,
    Tier2AmapPoiInput,
    VenueChannelCandidate,
    VerifiedPlanRender,
    _build_official_sold_out_guidance,
    booking_rule_review_due,
    build_exact_taxi_destination,
    city_center_coords,
    city_key_for_slug,
    derive_admin_parent_chain,
    find_raw_city_codes,
    is_booking_rule_fresh,
    localized_city_name,
    normalize_locale,
    validate_plan_projection,
)
from cj_api.lio_v4_telemetry import (
    TurnTelemetryRecord,
    TurnTelemetryTracker,
    contains_hidden_thought_marker,
)
from cj_api.lio_v4_turns import DispatchBlockedError, StoredTurnEvent, V4TurnEngine

# Iron-rule streaming boundary anchored to lio_harness.streaming.VERIFY_BEFORE_EMIT
PLANNER_STREAMING_POLICY: str = harness_streaming.VERIFY_BEFORE_EMIT
MAX_COMPACT_VECTOR_TOKENS: int = 120
TIER1_TARGET_BUDGET_MS: tuple[float, float] = (2500.0, 4500.0)
TIER2_TARGET_BUDGET_MS: tuple[float, float] = (4000.0, 6000.0)

PlanningTrack = Literal['tier1_curated', 'tier2_amap']
MobilityBarrierLevel = Literal['step_free', 'moderate', 'high_steps_or_climb']

# Closed slot & category codes for <=120-token compact candidate selection vector
_SLOT_TO_CODE: Mapping[str, str] = {
    'morning': 'm', 'lunch': 'l', 'afternoon': 'a', 'dinner': 'd',
    'evening': 'e', 'night': 'n', 'lodging': 'h',
}
_CODE_TO_SLOT: Mapping[str, str] = {v: k for k, v in _SLOT_TO_CODE.items()}
_CAT_TO_CODE: Mapping[str, str] = {'visit': 'v', 'dining': 'f', 'lodging': 'h'}
_CODE_TO_CAT: Mapping[str, str] = {v: k for k, v in _CAT_TO_CODE.items()}
_PACE_TO_CODE: Mapping[str, str] = {'relaxed': 'r', 'balanced': 'b', 'packed': 'p'}
_CODE_TO_PACE: Mapping[str, str] = {v: k for k, v in _PACE_TO_CODE.items()}

_WEEKDAY_NAME_TO_ISO: Mapping[str, int] = {
    'monday': 1, 'tuesday': 2, 'wednesday': 3, 'thursday': 4,
    'friday': 5, 'saturday': 6, 'sunday': 7,
}
_ZH_WEEKDAY_TO_ISO: Mapping[str, int] = {
    '一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '日': 7, '天': 7,
}
# Matches explicit weekday closures in hours_zh without false-matching "闭馆前30分钟" or "闭馆时间" or "闭馆日"
_HOURS_CLOSED_WEEKDAY_RE = re.compile(
    r'(?:每)?周([一二三四五六日天])'
    r'(?:(?:、|和|及|至)周?([一二三四五六日天]))?'
    r'(?:通常|常规|例行|逢|一般)?(?:闭馆|休馆|不开放)(?!时间|前|后|日)'
)
_LATE_HOURS_RE = re.compile(r'(?:2[0-3]|24):[0-5][0-9]')
_EARLY_CLOSE_RE = re.compile(r'[–\-~—]\s*(?:1[5-8]):[0-5][0-9]')

# Mobility barrier detection keywords (grounded in real 639-place catalog text, including P2-1 steep sites)
_HIGH_STEPS_KEYWORDS: tuple[str, ...] = (
    '长城', '台阶', '爬山', '徒步', '崖壁', '栈道', '悬崖', '登高', '攀爬', '山路', '陡坡', '陡峭', '山坡',
    '十八梯', '山城巷', '戴家巷崖壁', '龙门浩', '弹子石老街', '鹅岭贰厂', '磁器口', '八大处',
    '洪崖洞', '吊脚楼', '景山公园', '登景山', '香山公园', '白云山', '越秀公园', '越秀山', '独秀峰',
    'climb', 'steep', 'stairway', 'cliff walk', 'great wall',
)
_STEP_FREE_SUBCATEGORIES: frozenset[str] = frozenset({
    'museum', 'landmark', 'street', 'hotel', 'international_brand', 'local_cuisine',
    'local_restaurant', 'halal', 'vegetarian', 'western', 'tea', 'show', 'immersive_show',
})
_SPICY_KEYWORDS: tuple[str, ...] = (
    '川菜', '湘菜', '火锅', '麻辣', '辣椒', '江湖菜', '串串', '冒菜', '重庆小面', '红油',
    'spicy', 'sichuan', 'hotpot', 'mala',
)
_MILD_OVERRIDES: tuple[str, ...] = ('素食', '斋菜', '清淡', '广式早茶', '粤菜', '粤式', '早茶', '本帮菜', '淮扬菜')

# Strict node.kind <-> catalog category allowlist (P0-2: prevents mounting dining as visit to bypass safety)
_ALLOWED_CATEGORIES_FOR_NODE_KIND: Mapping[str, frozenset[str]] = {
    'visit': frozenset({'attraction', 'experience', 'shopping'}),
    'dining': frozenset({'food'}),
    'lodging': frozenset({'hotel'}),
}

# Multilingual pace extraction lexicon across App 7 locales + web German (de) (Case #27 + P1-3 hardened)
# CJK terms match directly; Latin/Cyrillic terms use strict word-boundary regexes with inflection support
# so substrings like "flight" (contains "light") or "breakfast" (contains "fast") NEVER misfire!
_PACE_CJK_LEXICON: Mapping[PaceLevel, tuple[str, ...]] = {
    'relaxed': (
        '轻松', '悠闲', '休闲', '慢节奏', '佛系', '松弛',
        'ゆったり', 'のんびり', '余裕',
        '여유', '느긋', '편안',
    ),
    'packed': (
        '紧凑', '密集', '充实', '特种兵', '高效', '满档',
        '充実', 'タイト', 'ぎっしり',
        '알찬', '빡빡', '집중',
    ),
    'balanced': (
        '均衡', '适中', '中等', '标准', '平衡',
        '標準', 'バランス', 'ほどほど',
        '균형', '적당', '표준',
    ),
}
_PACE_WORD_BOUNDARY_PATTERNS: Mapping[PaceLevel, re.Pattern[str]] = {
    'relaxed': re.compile(
        r'\b(?:'
        r'relax(?:ed|ing)?|leisurely|slow(?:er|ly)?|easygoing|chill|light[\s-]+pace'
        r'|détendue?s?|tranquille?s?|calme?s?|doux|douce'
        r'|tranquil[ao]s?|relajad[ao]s?|suave?s?|pausad[ao]s?'
        r'|entspannt(?:e[srnm]?)?|gemütlich(?:e[srnm]?)?|ruhig(?:e[srnm]?)?|locker(?:e[srnm]?)?'
        r'|спокойн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r'|размеренн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r'|неспешн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r')\b',
        re.IGNORECASE,
    ),
    'packed': re.compile(
        r'\b(?:'
        r'packed|dense|fast[\s-]+paced|tight[\s-]+schedule|busy[\s-]+pace'
        r'|intens(?:e|ive|iv(?:e[srnm]?)?|o|a|os|as)'
        r'|soutenu(?:e|s|es)?|chargé(?:e|s|es)?|compact[ao]s?|apretad[ao]s?'
        r'|dicht(?:e[srnm]?)?|kompakt(?:e[srnm]?)?|straff(?:e[srnm]?)?|vollgepackt(?:e[srnm]?)?'
        r'|насыщенн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r'|плотн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r'|интенсивн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r')\b',
        re.IGNORECASE,
    ),
    'balanced': re.compile(
        r'\b(?:'
        r'balanced|moderat(?:e|ed|o|a|os|as|e[srnm]?)?|standard[\s-]+pace'
        r'|équilibré(?:e|s|es)?|modéré(?:e|s|es)?|equilibrad[ao]s?'
        r'|ausgewogen(?:e[srnm]?)?|mittel'
        r'|сбалансированн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r'|умеренн(?:ый|ая|ое|ые|ого|ой|ому|ым|ом|ую|ых|ыми)'
        r')\b',
        re.IGNORECASE,
    ),
}

# ---------------------------------------------------------------------------
# Hardened 10/10 Official-Exclusive Neutrality Gate (P0-3: Traditional/8-Locale/Parenthetical/URL)
# ---------------------------------------------------------------------------

_TRAD_TO_SIMP_TABLE = str.maketrans({
    '宮': '宫', '館': '馆', '陝': '陕', '歷': '历', '東': '东', '廣': '广', '場': '场', '樓': '楼',
    '澤': '泽', '紀': '纪', '國': '国', '華': '华', '門': '门', '陽': '阳', '陰': '阴', '萬': '万',
    '壽': '寿', '園': '园', '臺': '台', '區': '区', '藝': '艺', '術': '术', '號': '号', '開': '开',
    '關': '关', '體': '体', '實': '实', '預': '预', '約': '约', '購': '购', '搶': '抢', '黃': '黄',
    '無': '无', '書': '书', '畫': '画', '廟': '庙', '廳': '厅', '專': '专', '會': '会', '長': '长',
    '進': '进', '運': '运', '這': '这', '個': '个', '為': '为', '與': '与', '來': '来', '從': '从',
    '後': '后', '裡': '里', '內': '内', '觀': '观', '覽': '览', '證': '证', '請': '请', '買': '买',
    '賣': '卖', '網': '网', '鐵': '铁', '務': '务', '經': '经', '線': '线', '站': '站', '新': '新',
})

# Multilingual (App 7 + web de) + Chinese variant aliases for ALL 10 partner_links=false venues
_HARDENED_OFFICIAL_ALIASES: Mapping[str, tuple[str, ...]] = {
    'beijing.palace-museum': (
        '故宫博物院', '故宫', '紫禁城', '故宫博物院（紫禁城）', '故宫博物院(紫禁城)',
        'the palace museum', 'palace museum', 'forbidden city',
        'verbotene stadt', 'palastmuseum peking', 'palastmuseum',
        'cité interdite', 'cite interdite', 'musée du palais', 'musee du palais',
        'ciudad prohibida', 'museo del palacio',
        'запретный город', 'дворец гугун', 'гугун',
        '자금성', '고궁박물원', '고궁', '紫禁城（故宮博物院）',
    ),
    'beijing.national-museum': (
        '中国国家博物馆', '国家博物馆', '国博', '中国国家博物馆（天安门东）',
        'national museum of china', 'national museum',
        'chinesisches nationalmuseum', 'nationalmuseum chinas',
        'musée national de chine', 'musee national de chine',
        'museo nacional de china', 'национальный музей китая',
        '중국국가박물관', '중국 국가박물관', '中国国家博物館',
    ),
    'beijing.mao-mausoleum': (
        '毛主席纪念堂', '毛泽东纪念堂', '毛主席纪念馆', '毛泽东纪念馆',
        'chairman mao memorial hall', 'mao mausoleum', 'chairman mao mausoleum',
        'mausoleum of mao zedong', 'mao zedong memorial hall',
        'mausoleum mao zedongs', 'mausolée de mao zedong', 'mausolee de mao zedong',
        'mausoleo de mao zedong', 'мавзолей мао цзэдуна',
        '마오쩌둥 기념당', '모주석 기념당', '毛沢東記念堂', '毛主席記念堂',
    ),
    'beijing.tiananmen-rostrum': (
        '天安门城楼', '天安门楼',
        "tian'anmen rostrum", 'tiananmen rostrum', 'tiananmen gate tower', "tian'anmen gate tower",
        'tiananmen-tor', 'tribüne am tiananmen', 'tribune de tiananmen', "tribune de tian'anmen",
        'tribuna de tiananmén', 'tribuna de tiananmen', 'трибуна тяньаньмэнь',
        '천안문 성루', '톈안먼 성루', '天安門楼',
    ),
    'beijing.tiananmen-square': (
        '天安门广场',
        "tian'anmen square", 'tiananmen square',
        'tiananmen-platz', 'platz des himmlischen friedens',
        "place tian'anmen", 'place tiananmen', 'plaza de tiananmén', 'plaza de tiananmen',
        'площадь тяньаньмэнь', '천안문 광장', '톈안먼 광장', '天安門広場',
    ),
    'beijing.prince-gong-mansion': (
        '恭王府博物馆', '恭王府',
        "prince gong's mansion", 'prince gong mansion', "prince kung's mansion", "prince gong's mansion museum",
        'residenz des prinzen gong', 'prinz-gong-palast',
        'résidence du prince gong', 'residence du prince gong', 'palais du prince gong',
        'mansión del príncipe gong', 'mansion del principe gong', 'дворец князя гуна',
        '공왕부', '공왕부 박물관', '恭王府博物館',
    ),
    'xian.shaanxi-history-museum': (
        '陕西历史博物馆', '陕历博', '陕西历史博物馆本馆', '陕西历史博物馆小寨馆',
        'shaanxi history museum', 'shaanxi-geschichtsmuseum', 'geschichtsmuseum shaanxi',
        "musée d'histoire du shaanxi", "musee d'histoire du shaanxi",
        'museo de historia de shaanxi', 'исторический музей шэньси',
        '산시역사박물관', '섬서역사박물관', '陝西歴史博物館',
    ),
    'xian.beilin-museum': (
        '西安碑林博物馆', '碑林', '西安碑林', '碑林博物馆',
        "xi'an beilin museum", 'xian beilin museum', 'beilin museum',
        'forest of stone steles', 'forest of steles',
        'beilin-museum', 'stelenwald-museum',
        'musée de la forêt de stèles', 'musee de la foret de steles',
        'museo del bosque de estelas', 'музей бэйлинь', 'лес стел',
        '시안 비림박물관', '비림박물관', '西安碑林博物館',
    ),
    'chengdu.museum': (
        '成都博物馆', '成博', '成都博物馆新馆', '成都市博物馆',
        'chengdu museum', 'chengdu-museum', 'musée de chengdu', 'musee de chengdu',
        'museo de chengdu', 'музей чэнду', '청두박물관', '청두 박물관', '成都博物館',
    ),
    'shanghai.museum-east': (
        '上海博物馆东馆', '上博东馆', '上海博物馆（东馆）', '上海博物馆(东馆)', '上博（东馆）', '上博(东馆)',
        'shanghai museum east', 'shanghai museum (east)', 'shanghai museum east wing',
        'shanghai-museum ost', 'musée de shanghai est', 'musee de shanghai est',
        'museo de shanghái este', 'museo de shanghai este',
        'шанхайский музей восточный корпус', 'шанхайский музей (восточный корпус)',
        '상하이박물관 동관', '상하이 박물관 동관', '上海博物館東館',
    ),
}

_HARDENED_AFFILIATE_PARAM_KEYS: frozenset[str] = frozenset({
    'aff', 'aff_id', 'affid', 'affiliate', 'affiliate_id', 'allianceid', 'sid', 'aid',
    'marker', 'ref', 'referrer', 'sub_id', 'subid', 'commission', 'rebate', 'cps', 'cpc', 'cpa',
    'pid', 'mcid', 'app_key', 'partner', 'partner_id', 'promo', 'promo_code', 'from',
    'track', 'tracking', 'tracker', 'channel_id', 'ouid', 'click_id', 'invite', 'kol',
    'agent', 'broker', 'utm_source', 'utm_campaign', 'utm_medium', 'utm_content', 'utm_term',
})
_HARDENED_AFFILIATE_KEY_PREFIXES: tuple[str, ...] = ('utm_', 'aff_', 'partner_', 'promo_', 'track_')
_HARDENED_AFFILIATE_PATH_RE = re.compile(
    r'/(?:aff|affiliate|partner|promo|cps|rebate|snipe|scalper|proxy)(?:/|$)',
    re.IGNORECASE,
)
_HARDENED_SNIPING_MARKERS: tuple[str, ...] = (
    '代抢', '抢票', '代约', '代拍', '黄牛', '代付', '加价', '内部通道', 'vip通道', '包进', '包票',
    '免预约通道', '第三方代订',
    'sniping', 'ticket_snipe', 'scalper', 'proxy_book', 'proxy_pay', 'paid_queue',
    'skip_the_line_agent', 'guaranteed_ticket_agent', 'third_party_reseller',
)
_HARDENED_COMMISSION_TEXT_MARKERS: tuple[str, ...] = ('返佣', '高佣', '分佣', 'rebate', 'commission')
_HARDENED_PAREN_CHARS_RE = re.compile(r'[()（）]')
_HARDENED_PAREN_SUFFIX_RE = re.compile(r'[（(][^）)]{1,24}[）)]\s*$')
_HARDENED_SHARED_HOSTS: frozenset[str] = frozenset({
    'english.beijing.gov.cn', 'cpc.people.com.cn', 'gov.cn', 'shanghaimuseum.cn', 'shanghaimuseum.net',
})


def _strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize('NFKD', text)
    return ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn')


def _fold_venue_variants(raw_name: str | None) -> tuple[str, ...]:
    """Produce normalized Traditional->Simplified, parenthetical-unwrapped, and diacritic-folded keys."""
    if not raw_name or not isinstance(raw_name, str):
        return ()
    nfkc = unicodedata.normalize('NFKC', raw_name).translate(_TRAD_TO_SIMP_TABLE)
    base = ' '.join(nfkc.replace('’', "'").casefold().split()).strip()
    if not base:
        return ()
    if base.startswith('the '):
        base = base[4:]
    variants: list[str] = [base]
    # Unwrap parentheses: "上海博物馆（东馆）" -> "上海博物馆东馆", "shanghai museum (east)" -> "shanghai museum east"
    unwrapped = ' '.join(_HARDENED_PAREN_CHARS_RE.sub('', base).split()).strip()
    if unwrapped and unwrapped not in variants:
        variants.append(unwrapped)
    # Also try compact CJK join (no spaces inside unwrapped)
    compact_unwrapped = unwrapped.replace(' ', '')
    if compact_unwrapped and compact_unwrapped not in variants:
        variants.append(compact_unwrapped)
    # Strip trailing parenthetical ONLY when parenthetical is NOT a distinguishing branch qualifier like "人民广场馆" / "people's square"
    stripped = _HARDENED_PAREN_SUFFIX_RE.sub('', base).strip()
    if stripped and stripped not in variants and stripped not in ('上海博物馆', '上博', 'shanghai museum'):
        variants.append(stripped)
    # Add diacritic-folded forms (e.g., Cité interdite -> cite interdite)
    for item in list(variants):
        folded = _strip_diacritics(item)
        if folded and folded not in variants:
            variants.append(folded)
    return tuple(variants)


def _hardened_url_has_affiliate_or_sniping(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return True
    for raw_pair_str in (parsed.query, parsed.fragment):
        if not raw_pair_str:
            continue
        for k, _ in parse_qsl(raw_pair_str, keep_blank_values=True):
            lk = k.casefold()
            if lk in _HARDENED_AFFILIATE_PARAM_KEYS or lk.startswith(_HARDENED_AFFILIATE_KEY_PREFIXES):
                return True
    if _HARDENED_AFFILIATE_PATH_RE.search(parsed.path or ''):
        return True
    decoded = unquote_plus(f'{parsed.path} {parsed.query} {parsed.fragment}').casefold()
    return any(marker in decoded for marker in _HARDENED_SNIPING_MARKERS)


def _normalize_shared_host_path(raw_path: str) -> str | None:
    """Decode & normalize a URL path for shared-host prefix checks; return None on traversal or backslash."""
    raw = raw_path or '/'
    if '\\' in raw or '%5c' in raw.casefold():
        return None
    decoded = unquote(raw)
    if '\\' in decoded or '\x00' in decoded:
        return None
    segments = [seg for seg in decoded.split('/') if seg]
    if any(seg == '..' for seg in segments):
        return None
    normalized = posixpath.normpath('/' + '/'.join(segments))
    if not normalized.startswith('/'):
        normalized = '/' + normalized
    return normalized.casefold()


def _shared_host_path_allowed(
    raw_path: str,
    chost: str,
    official_url_prefixes: Sequence[tuple[str, str]],
) -> bool:
    c_norm = _normalize_shared_host_path(raw_path)
    if c_norm is None:
        return False
    chost_cf = chost.casefold()
    for p_host, p_path in official_url_prefixes:
        if chost_cf != (p_host or '').casefold():
            continue
        p_norm = _normalize_shared_host_path(p_path)
        if p_norm is None:
            continue
        if p_norm == '/':
            if c_norm.startswith('/'):
                return True
        elif c_norm == p_norm or c_norm.startswith(p_norm.rstrip('/') + '/'):
            return True
    return False


def _hardened_candidate_has_sniping_or_proxy(candidate: VenueChannelCandidate) -> bool:
    if candidate.offers_sniping or candidate.offers_proxy_pay:
        return True
    blob = f'{candidate.provider_id} {candidate.label} {unquote_plus(candidate.url)}'.casefold()
    return any(marker in blob for marker in _HARDENED_SNIPING_MARKERS)


class HardenedOfficialNeutralityGate(OfficialExclusiveNeutralityGate):
    """Hardened 10/10 official-exclusive gate (P0-3) wrapping `OfficialExclusiveNeutralityGate`.

    Adds Traditional/Simplified folding, parenthetical unwrapping (`上海博物馆（东馆）` -> `上海博物馆东馆`),
    8-locale (App 7 + web `de`) alias coverage, expanded `?aff=`/`#fragment`/path affiliate stripping,
    and HTTPS + path-prefix enforcement on shared government/museum hosts.
    """

    def __init__(self, venues: Sequence[OfficialExclusiveVenue]) -> None:
        super().__init__(venues)
        self._alias_index: dict[str, OfficialExclusiveVenue] = {}
        for v in self._venues:
            extra = _HARDENED_OFFICIAL_ALIASES.get(v.rule_id, ())
            for raw_alias in (v.name_zh, v.name_en, *v.aliases, *extra):
                for key in _fold_venue_variants(raw_alias):
                    self._alias_index.setdefault(key, v)

    @classmethod
    def from_base(cls, base: OfficialExclusiveNeutralityGate) -> 'HardenedOfficialNeutralityGate':
        return cls(base.venues)

    def match(
        self,
        *,
        rule_id: str | None = None,
        canonical_id: str | None = None,
        name: str | None = None,
        names: Sequence[str | None] = (),
        destination_url: str | None = None,
        urls: Sequence[str | None] = (),
    ) -> OfficialExclusiveVenue | None:
        # Step 1: Authoritative rule_id / canonical_id match
        if rule_id or canonical_id:
            hit = super().match(rule_id=rule_id, canonical_id=canonical_id)
            if hit is not None:
                return hit
        # Step 2: Name / multilingual / Traditional / parenthetical-unwrapped alias match BEFORE URL fallback!
        # (Prevents untrusted candidate URLs from another venue from hijacking the venue match.)
        if name or names:
            hit = super().match(name=name, names=names)
            if hit is not None:
                return hit
            for candidate_name in (name, *names):
                if isinstance(candidate_name, str) and candidate_name.strip():
                    for key in _fold_venue_variants(candidate_name):
                        found = self._alias_index.get(key)
                        if found is not None:
                            return found
        # Step 3: URL fallback only when no rule_id/canonical_id/name matched
        if destination_url or urls:
            return super().match(destination_url=destination_url, urls=urls)
        return None

    def evaluate_channels(
        self,
        *,
        rule_id: str | None = None,
        canonical_id: str | None = None,
        name: str | None = None,
        names: Sequence[str | None] = (),
        urls: Sequence[str | None] = (),
        candidates: Sequence[VenueChannelCandidate] = (),
        sold_out: bool = False,
        reference_date: date | None = None,
    ) -> NeutralChannelDecision:
        # Match entity identity (id + names + entity official urls) FIRST; only fall back to candidate URLs if unresolved!
        venue = self.match(
            rule_id=rule_id,
            canonical_id=canonical_id,
            name=name,
            names=names,
            urls=urls,
        )
        if venue is None:
            cand_urls = tuple(c.url for c in candidates if c.url)
            if cand_urls:
                venue = self.match(urls=cand_urls)
        if venue is None:
            kept: list[VenueChannelCandidate] = []
            blocked: list[tuple[str, str]] = []
            for cand in candidates:
                try:
                    urlparse(cand.url)
                except ValueError:
                    blocked.append((cand.provider_id, 'MALFORMED_URL_BLOCKED'))
                    continue
                if _hardened_candidate_has_sniping_or_proxy(cand):
                    blocked.append((cand.provider_id, 'FORBIDDEN_SNIPING_OR_PROXY_PAY'))
                else:
                    kept.append(cand)
            kept.sort(key=lambda c: (not c.is_official, -c.base_rank_score, c.provider_id))
            return NeutralChannelDecision(
                venue_id=rule_id or canonical_id or (name or 'unknown'),
                official_exclusive=False,
                allowed_channels=tuple(kept),
                blocked_candidates=tuple(blocked),
                commission_influence=0.0,
            )

        blocked_list: list[tuple[str, str]] = []
        for cand in candidates:
            try:
                parsed = urlparse(cand.url)
            except ValueError:
                blocked_list.append((cand.provider_id, 'MALFORMED_URL_BLOCKED'))
                continue
            chost = (parsed.hostname or '').casefold()
            if chost.startswith('www.'):
                chost = chost[4:]
            cpath = (parsed.path or '/').casefold()
            cand_label_blob = f'{cand.provider_id} {cand.label}'.casefold()
            if _hardened_candidate_has_sniping_or_proxy(cand):
                blocked_list.append((cand.provider_id, 'FORBIDDEN_SNIPING_OR_PROXY_PAY'))
            elif _hardened_url_has_affiliate_or_sniping(cand.url) or any(
                m in cand_label_blob for m in _HARDENED_COMMISSION_TEXT_MARKERS
            ):
                blocked_list.append((cand.provider_id, 'FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM'))
            elif parsed.scheme.casefold() != 'https':
                blocked_list.append((cand.provider_id, 'NON_HTTPS_URL_BLOCKED'))
            elif not cand.is_official or cand.commission_rate > 0.0:
                blocked_list.append((cand.provider_id, 'OFFICIAL_EXCLUSIVE_THIRD_PARTY_BLOCKED'))
            elif chost not in venue.allowed_official_hosts:
                blocked_list.append((cand.provider_id, 'NON_OFFICIAL_HOST_BLOCKED'))
            elif chost in _HARDENED_SHARED_HOSTS or chost not in venue.exclusive_hosts:
                # Shared government/museum hosts MUST match normalized path-segment boundary
                # (blocks sibling prefixes like `/visit-east-agent`, `..` traversal, `%2e%2e`, and `\`).
                if not _shared_host_path_allowed(parsed.path or '/', chost, venue.official_url_prefixes):
                    blocked_list.append((cand.provider_id, 'NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED'))

        official_only = VenueChannelCandidate(
            provider_id='official',
            url=venue.official_url,
            label=venue.official_channel_name_zh,
            is_official=True,
            commission_rate=0.0,
            offers_sniping=False,
            offers_proxy_pay=False,
            base_rank_score=1.0,
        )
        rule_fresh = venue.is_rule_fresh(reference_date)
        review_due = venue.review_due_date()
        guidance_zh: str | None = None
        guidance_en: str | None = None
        if sold_out:
            guidance_zh, guidance_en = _build_official_sold_out_guidance(venue, rule_fresh=rule_fresh)
        return NeutralChannelDecision(
            venue_id=venue.rule_id,
            official_exclusive=True,
            allowed_channels=(official_only,),
            blocked_candidates=tuple(blocked_list),
            commission_influence=0.0,
            sold_out_guidance_zh=guidance_zh,
            sold_out_guidance_en=guidance_en,
            booking_rule_stale=not rule_fresh,
            booking_rule_checked_on=venue.checked_on,
            booking_rule_review_due=review_due.isoformat() if review_due is not None else None,
            booking_rule_review_days=venue.review_days,
            effective_release_time=venue.release_time if rule_fresh else None,
            effective_window_days=venue.window_days if rule_fresh else None,
        )

# Closed localized safety & dietary notices (never raw untrusted user/model text!)
_ALLERGY_CARD_NOTICES: Mapping[str, str] = {
    'zh': '菜单与餐厅资料无法确认过敏原或交叉接触风险，就餐前请务必向店员出示过敏核对卡，不可视为已核安全。',
    'en': 'Venue records cannot verify allergen or cross-contact safety; always show the staff allergy check card before ordering.',
    'ja': 'メニュー情報だけではアレルゲンや交差接触の有無を確認できません。注文前に必ずスタッフへアレルギー確認カードを提示してください。',
    'ko': '메뉴 정보만으로 알레르기 유발 물질이나 교차 오염 여부를 확인할 수 없습니다. 주문 전 반드시 직원에게 알레르기 확인 카드를 보여주세요.',
    'fr': 'Les fiches ne permettent pas de confirmer l’absence d’allergènes ou de contamination croisée ; présentez toujours la carte de vérification allergie au personnel.',
    'es': 'Los datos del local no confirman la ausencia de alérgenos ni contaminación cruzada; muestre siempre la tarjeta de alergias al personal antes de pedir.',
    'ru': 'Данные заведения не подтверждают отсутствие аллергенов или перекрёстного контакта; обязательно покажите персоналу карточку проверки аллергенов.',
    'de': 'Die Angaben bestätigen weder Allergenfreiheit noch fehlende Kreuzkontamination; zeigen Sie dem Personal vor der Bestellung unbedingt die Allergie-Prüfkarte.',
}
_DIETARY_NO_VERIFIED_VENUE_NOTICES: Mapping[str, str] = {
    'zh': '当前城市精选库中未匹配到已核验的特殊饮食餐厅，已避免推荐未核餐厅，请结合核对卡就地核实。',
    'en': 'No verified matching specialty-diet restaurant was found in this city catalog; unverified venues were withheld.',
    'ja': '対象都市の検証済みリストに条件一致の飲食店がないため、未検証店舗の掲載を見送りました。',
    'ko': '해당 도시의 검증 목록에 조건에 맞는 식당이 없어 미검증 식당 추천을 보류했습니다.',
    'fr': 'Aucun restaurant vérifié ne correspond au régime demandé dans cette ville ; les établissements non vérifiés ont été exclus.',
    'es': 'No se encontró ningún restaurante verificado para esta dieta en esta ciudad; se omitieron opciones no verificadas.',
    'ru': 'В проверенном каталоге города нет ресторанов, подтверждающих диетические требования; непроверенные места исключены.',
    'de': 'Im geprüften Stadtkatalog wurde kein passendes Restaurant für diese Ernährungsform gefunden; ungeprüfte Lokale wurden nicht aufgenommen.',
}
_WHEELCHAIR_ACCESS_NOTICES: Mapping[str, str] = {
    'zh': '已按无障碍/轮椅约束自动过滤高台阶与陡坡攀爬景点，出行前仍建议核对场馆当日无障碍通道开放情况。',
    'en': 'High-stair and steep-climb sites were filtered out for wheelchair accessibility; confirm day-of step-free entrance access on arrival.',
    'ja': '車椅子・バリアフリー制約により急な階段や登山系スポットを除外しました。当日のバリアフリー入口もご確認ください。',
    'ko': '휠체어·무장애 제약에 따라 급경사 및 계단 위주 명소를 제외했습니다. 방문 당일 무장애 출입구 이용 가능 여부를 확인하세요.',
    'fr': 'Les sites à forts dénivelés ou escaliers ont été exclus pour l’accessibilité fauteuil roulant ; vérifiez l’accès sans marche le jour même.',
    'es': 'Se excluyeron lugares con escaleras empinadas por accesibilidad en silla de ruedas; confirme el acceso sin escalones el día de la visita.',
    'ru': 'Места с крутыми лестницами и подъёмами исключены для доступности на коляске; уточните безбарьерный вход в день визита.',
    'de': 'Orte mit steilen Treppen wurden für Rollstuhlzugänglichkeit ausgeschlossen; prüfen Sie am Besuchstag den stufenfreien Eingang.',
}


_BOOKING_STALENESS_NOTICES: Mapping[str, str] = {
    'zh': '部分景点的预约放票规则已超过 30 天复核期，已隐去旧放票时刻与窗口，请以官方页面实时公布为准。',
    'en': 'Booking rules for one or more venues are past the 30-day review period; prior release times and windows were withheld—confirm on the official page.',
    'ja': '一部施設の予約ルールが30日の再確認期限を超過しているため、旧発売時刻の掲載を控えています。公式ページで最新情報をご確認ください。',
    'ko': '일부 명소의 예약 규칙이 30일 재확인 기한을 초과해 기존 티켓 오픈 시각을 생략했습니다. 공식 페이지에서 최신 규칙을 확인하세요.',
    'fr': 'Les règles de réservation de certains sites dépassent la période de révision de 30 jours ; les anciens horaires de mise en vente ont été omis. Vérifiez sur le canal officiel.',
    'es': 'Las reglas de reserva de algunos lugares superan el periodo de revisión de 30 días; se omitieron los horarios previos. Confirme en el canal oficial.',
    'ru': 'Правила бронирования для некоторых объектов старше 30-дневного срока проверки; прежние часы открытия продаж скрыты. Уточните на официальном сайте.',
    'de': 'Buchungsregeln für mindestens einen Ort überschreiten die 30-Tage-Prüffrist; frühere Freigabezeiten wurden weggelassen. Bitte auf der offiziellen Seite prüfen.',
}


# ---------------------------------------------------------------------------
# Planner Exceptions
# ---------------------------------------------------------------------------

class PlannerError(Exception):
    """Base error for DualTrackPlanner."""


class BudgetGateRequiredError(PlannerError):
    """Raised when Tier 2 Amap lookup is attempted without a MeteringBudgetGatePort."""


class BudgetGateDeniedError(PlannerError):
    """Raised when the metering/budget gate refuses or exhausts quota before outbound Amap call."""

    def __init__(self, reason: str, *, attempt_id: str | None = None) -> None:
        super().__init__(f'budget gate denied: {reason}')
        self.reason = reason
        self.attempt_id = attempt_id


class AmapLookupError(PlannerError):
    """Explicit Tier 2 Amap provider lookup failure (never silently switches supplier)."""

    def __init__(self, message: str, *, city_key: str | None = None, day: int | None = None) -> None:
        super().__init__(message)
        self.city_key = city_key
        self.day = day


class SupplierStreamBrokenError(PlannerError):
    """Upstream model or supplier stream dropped mid-plan (triggers whole-plan fail-closed)."""

    def __init__(self, message: str, *, day: int | None = None) -> None:
        super().__init__(message)
        self.day = day


class CompactVectorDecodeError(PlannerError):
    """Raised when a compact candidate selection vector exceeds token cap or violates schema."""


# ---------------------------------------------------------------------------
# Tier 1 Curated Catalog Index (14 Cities, 639 Verified Places — Cached & Version-Stamped)
# ---------------------------------------------------------------------------

def _parse_hours_closed_weekdays(hours_zh: str | None) -> frozenset[int]:
    if not hours_zh or not isinstance(hours_zh, str):
        return frozenset()
    days: set[int] = set()
    for match in _HOURS_CLOSED_WEEKDAY_RE.finditer(hours_zh):
        d1 = _ZH_WEEKDAY_TO_ISO.get(match.group(1))
        if d1 is not None:
            days.add(d1)
        if match.group(2):
            d2 = _ZH_WEEKDAY_TO_ISO.get(match.group(2))
            if d2 is not None:
                if '至' in match.group(0) and d1 is not None and d2 >= d1:
                    days.update(range(d1, d2 + 1))
                else:
                    days.add(d2)
    return frozenset(days)


def _derive_open_slots(
    *,
    category: str,
    subcategory: str | None,
    hours_zh: str | None,
    best_time_zh: str | None,
    cuisine_zh: str | None,
) -> frozenset[str]:
    if category == 'hotel':
        return frozenset({'lodging'})
    if category == 'hub':
        return frozenset({'intercity'})
    if category == 'food':
        slots = {'lunch', 'dinner'}
        blob = f'{cuisine_zh or ""} {hours_zh or ""}'
        if '早茶' in blob or '早餐' in blob or '07:' in blob or '08:' in blob:
            slots.add('morning')
        if _LATE_HOURS_RE.search(hours_zh or '') or '夜宵' in blob or '夜市' in blob:
            slots.add('evening')
        return frozenset(slots)
    if subcategory == 'night_tour' or (best_time_zh and any(k in best_time_zh for k in ('夜', '晚', '灯光', '夜景'))):
        return frozenset({'afternoon', 'evening', 'night'})
    hours = hours_zh or ''
    has_late = bool(_LATE_HOURS_RE.search(hours))
    has_early_close = bool(_EARLY_CLOSE_RE.search(hours))
    if subcategory == 'museum' or (has_early_close and not has_late):
        return frozenset({'morning', 'afternoon'})
    if has_late or subcategory in ('street', 'landmark'):
        return frozenset({'morning', 'afternoon', 'evening', 'night'})
    return frozenset({'morning', 'afternoon', 'evening'})


def _classify_mobility_barrier(
    *,
    category: str,
    subcategory: str | None,
    name_zh: str,
    name_en: str,
    intro_short_zh: str | None,
    intro_long_zh: str | None,
    notes: str | None,
) -> tuple[MobilityBarrierLevel, bool | None]:
    if category in ('hotel', 'hub', 'service'):
        return 'step_free', True
    blob = ' '.join(
        str(x or '') for x in (name_zh, name_en, intro_short_zh, intro_long_zh, notes, subcategory)
    ).casefold()
    if any(kw in blob for kw in _HIGH_STEPS_KEYWORDS):
        return 'high_steps_or_climb', False
    if category == 'food' or subcategory in _STEP_FREE_SUBCATEGORIES:
        return 'step_free', True
    return 'moderate', None


def _classify_spicy_risk(
    *,
    category: str,
    cuisine_zh: str | None,
    name_zh: str,
    intro_short_zh: str | None,
) -> bool:
    if category != 'food':
        return False
    blob = f'{cuisine_zh or ""} {name_zh} {intro_short_zh or ""}'.casefold()
    if any(m in blob for m in _MILD_OVERRIDES):
        return False
    return any(k in blob for k in _SPICY_KEYWORDS)


def _compute_intrinsic_quality_score(raw: Mapping[str, Any], entity: CanonicalGeoEntity) -> float:
    """Deterministic quality score strictly isolated from any commission/affiliate fields."""
    score = 0.0
    if raw.get('tier') == 'main':
        score += 30.0
    else:
        score += 15.0
    conf = str(raw.get('confidence') or '').lower()
    if conf == 'high':
        score += 20.0
    elif conf == 'medium':
        score += 12.0
    else:
        score += 5.0
    if entity.lat is not None and entity.lng is not None:
        score += 10.0
    if entity.official_url:
        score += 8.0
    if raw.get('hours_zh'):
        score += 5.0
    if raw.get('visit_minutes') or raw.get('duration_minutes'):
        score += 3.0
    fs = raw.get('foreigner_signals') or {}
    if isinstance(fs, Mapping):
        if fs.get('english_signage') is True:
            score += 4.0
        if fs.get('english_service') is True:
            score += 4.0
        if fs.get('foreign_cards') is True:
            score += 3.0
    return round(score, 4)


@dataclass(frozen=True)
class OfficialBookingMeta:
    official_exclusive: bool
    rule_id: str | None = None
    official_url: str | None = None
    booking_required: bool = False
    window_days: int | None = None
    release_time: str | None = None
    passport_accepted: str | None = None
    needs_passport: bool = False
    checked_on: str | None = None
    review_days: int = 30
    has_place_booking_fact: bool = False

    def is_fresh(self, reference_date: date | None = None) -> bool:
        if self.rule_id is None:
            return True
        return is_booking_rule_fresh(self.checked_on, self.review_days, reference_date)

    def effective_release_time(self, reference_date: date | None = None) -> str | None:
        return self.release_time if self.is_fresh(reference_date) else None

    def effective_window_days(self, reference_date: date | None = None) -> int | None:
        return self.window_days if self.is_fresh(reference_date) else None


@dataclass(frozen=True)
class Tier1PlaceRecord:
    """Immutable indexed record for a curated Tier 1 place (or dynamically wrapped Tier 2 POI)."""
    entity: CanonicalGeoEntity
    category: str
    subcategory: str | None
    tier: str
    hours_zh: str | None
    closed_weekdays: frozenset[int]  # ISO 1=Mon .. 7=Sun
    open_slots: frozenset[str]
    visit_minutes: int | None
    hub_type: str | None
    mobility_barrier_level: MobilityBarrierLevel
    wheelchair_accessible: bool | None
    halal: bool | None
    vegetarian_friendly: bool | None
    spicy_risk: bool
    cuisine_zh: str | None
    allergen_verified_free: frozenset[str]  # Fail-closed empty unless explicitly verified
    official_booking: OfficialBookingMeta
    quality_score: float
    search_tags: frozenset[str]

    @property
    def canonical_id(self) -> str:
        return self.entity.canonical_id

    @property
    def city_key(self) -> str:
        return self.entity.city_key

    def is_open_on_weekday(self, iso_weekday: int | None) -> bool:
        if iso_weekday is None:
            return True
        return iso_weekday not in self.closed_weekdays

    def supports_slot(self, slot: str) -> bool:
        return slot in self.open_slots


class Tier1CatalogIndex:
    """Immutable, version-stamped read-only index of all 100 curated Tier 1 city packs (98 prefectures)."""

    def __init__(
        self,
        *,
        registry: CanonicalGeoRegistry,
        official_gate: OfficialExclusiveNeutralityGate,
        records: Mapping[str, Tier1PlaceRecord],
        catalog_version: str,
    ) -> None:
        self._registry = registry
        self._official_gate = official_gate
        self._records: dict[str, Tier1PlaceRecord] = dict(records)
        self.catalog_version: str = catalog_version
        by_city: dict[str, list[Tier1PlaceRecord]] = {}
        for rec in self._records.values():
            by_city.setdefault(rec.city_key, []).append(rec)
        self._by_city: dict[str, tuple[Tier1PlaceRecord, ...]] = {
            ck: tuple(sorted(recs, key=lambda r: (-r.quality_score, r.canonical_id)))
            for ck, recs in by_city.items()
        }

    @property
    def registry(self) -> CanonicalGeoRegistry:
        return self._registry

    @property
    def official_gate(self) -> OfficialExclusiveNeutralityGate:
        return self._official_gate

    @property
    def place_count(self) -> int:
        return len(self._records)

    @property
    def city_keys(self) -> frozenset[str]:
        return frozenset(self._by_city.keys())

    def has_city(self, city_key_or_slug: str) -> bool:
        try:
            ck = city_key_for_slug(city_key_or_slug)
        except ValueError:
            return False
        return ck in self._by_city

    def has_curated_itinerary_coverage(
        self,
        city_key_or_slug: str,
        *,
        min_visits: int = 1,
        require_hub: bool = False,
    ) -> bool:
        """True iff the curated catalog holds enough verified visitable places (and hub if needed) for a Tier 1 plan.

        Sparse official-hotel-only or single-attraction city packs (e.g., Hohhot CN_150100, Xining CN_630100,
        or 1-attraction provincial capitals on multi-day itineraries) remain indexed in `self._by_city` for
        lookup/entity grounding while returning False here so `DualTrackPlanner` routes those itineraries
        cleanly to metered `tier2_amap` rather than failing on insufficient Tier 1 sightseeing candidates.
        """
        try:
            ck = city_key_for_slug(city_key_or_slug)
        except ValueError:
            return False
        recs = self._by_city.get(ck)
        if not recs:
            return False
        visits = sum(1 for r in recs if r.category in ('attraction', 'experience', 'shopping'))
        if visits < max(1, min_visits):
            return False
        if require_hub and not any(r.category == 'hub' for r in recs):
            return False
        return True

    def get(self, canonical_id: str) -> Tier1PlaceRecord | None:
        return self._records.get(canonical_id)

    def by_city(
        self,
        city_key_or_slug: str,
        *,
        categories: Iterable[str] | None = None,
    ) -> tuple[Tier1PlaceRecord, ...]:
        ck = city_key_for_slug(city_key_or_slug)
        recs = self._by_city.get(ck, ())
        if categories is None:
            return recs
        allowed = frozenset(categories)
        return tuple(r for r in recs if r.category in allowed)


_CATALOG_CACHE_LOCK = threading.Lock()
_CATALOG_CACHE: dict[tuple[str, str, str], tuple[str, Tier1CatalogIndex]] = {}


def _files_fingerprint(places_dir: Path, city_boxes_path: Path, booking_rules_path: Path) -> str:
    h = sha256()
    paths = [*sorted(places_dir.glob('*.v1.json'))]
    if city_boxes_path.is_file():
        paths.append(city_boxes_path)
    if booking_rules_path.is_file():
        paths.append(booking_rules_path)
    for p in paths:
        st = p.stat()
        h.update(f'{p.name}:{st.st_size}:{st.st_mtime_ns};'.encode('utf-8'))
    return h.hexdigest()


def _load_booking_rules_by_id(booking_rules_path: Path) -> dict[str, dict[str, Any]]:
    raw = json.loads(booking_rules_path.read_text(encoding='utf-8'))
    review_days = int(raw.get('review_days', 30))
    out: dict[str, dict[str, Any]] = {}
    for r in raw.get('rules') or ():
        rid = str(r['id']).strip()
        row = dict(r)
        row['_review_days'] = review_days
        out[rid] = row
    return out


def _norm_booking_name(value: str) -> str:
    text = unicodedata.normalize('NFKC', value).strip().casefold()
    if text.startswith('the '):
        text = text[4:]
    return text.replace('’', "'")


def _match_any_booking_rule(
    rules_by_id: Mapping[str, Mapping[str, Any]],
    names: Sequence[str | None],
) -> Mapping[str, Any] | None:
    """Exact name/alias match across ALL 15 booking-rules.v1.json entries (same semantics as cj_fact.attraction)."""
    norm_keys = {_norm_booking_name(n) for n in names if isinstance(n, str) and n.strip()}
    if not norm_keys:
        return None
    for rule in rules_by_id.values():
        rule_names = {
            _norm_booking_name(str(rule['name']['zh'])),
            _norm_booking_name(str(rule['name']['en'])),
            *(_norm_booking_name(str(a)) for a in (rule.get('aliases') or ())),
        }
        if norm_keys & rule_names:
            return rule
    return None


def get_tier1_catalog(
    *,
    places_dir: Path = PLACES_DIR,
    city_boxes_path: Path = CITY_BOXES_PATH,
    booking_rules_path: Path = BOOKING_RULES_PATH,
    force_reload: bool = False,
) -> Tier1CatalogIndex:
    """Load (or return cached) version-stamped read-only Tier 1 catalog of 14 cities & 639 places."""
    cache_key = (str(places_dir.resolve()), str(city_boxes_path.resolve()), str(booking_rules_path.resolve()))
    fp = _files_fingerprint(places_dir, city_boxes_path, booking_rules_path)

    if not force_reload:
        with _CATALOG_CACHE_LOCK:
            cached = _CATALOG_CACHE.get(cache_key)
            if cached is not None and cached[0] == fp:
                return cached[1]

    registry = CanonicalGeoRegistry.load_default(places_dir=places_dir, city_boxes_path=city_boxes_path)
    official_gate = HardenedOfficialNeutralityGate.from_base(
        OfficialExclusiveNeutralityGate.load_default(
            booking_rules_path=booking_rules_path,
            registry=registry,
        )
    )
    rules_by_id = _load_booking_rules_by_id(booking_rules_path)

    version_hasher = sha256()
    version_hasher.update(registry.geo_version.encode('utf-8'))
    version_hasher.update(booking_rules_path.read_bytes())
    catalog_version = f'g2c-tier1-catalog.1+{version_hasher.hexdigest()[:12]}'

    records: dict[str, Tier1PlaceRecord] = {}
    for pack_path in sorted(places_dir.glob('*.v1.json')):
        doc = json.loads(pack_path.read_text(encoding='utf-8'))
        for raw in doc.get('places') or ():
            pid = str(raw['id']).strip()
            entity = registry.get(pid)
            if entity is None:
                continue
            category = str(raw.get('category') or 'attraction').strip()
            subcategory = str(raw.get('subcategory')).strip() if raw.get('subcategory') else None
            hours_zh = raw.get('hours_zh') if isinstance(raw.get('hours_zh'), str) else None
            ticket = raw.get('ticket') if isinstance(raw.get('ticket'), Mapping) else {}

            closed: set[int] = set()
            for wd in (ticket.get('closed_weekdays') or ()):
                if isinstance(wd, int) and 1 <= wd <= 7:
                    closed.add(wd)
            closed.update(_parse_hours_closed_weekdays(hours_zh))

            matched_excl = official_gate.match(
                canonical_id=entity.canonical_id,
                names=(entity.name_zh, entity.name_en, *entity.aliases),
                urls=(entity.official_url,) if entity.official_url else (),
            )
            matched_rule: Mapping[str, Any] | None = (
                rules_by_id.get(matched_excl.rule_id)
                if matched_excl is not None
                else _match_any_booking_rule(
                    rules_by_id,
                    (entity.name_zh, entity.name_en, *entity.aliases),
                )
            )
            has_place_booking_fact = bool(
                ticket.get('booking') is not None or raw.get('booking') is not None
            )
            booking_required = bool(
                ticket.get('booking') in ('required', True)
                or raw.get('booking') == 'required'
            )
            needs_passport = bool(
                ticket.get('passport_required') is True
                or raw.get('needs_passport') is True
            )
            rule_id: str | None = None
            window_days: int | None = None
            release_time: str | None = None
            checked_on: str | None = None
            review_days = 30
            passport_accepted: str | None = (
                'accepted' if needs_passport else None
            )
            official_url = entity.official_url or (
                str(ticket.get('booking_url')).strip() if ticket.get('booking_url') else None
            )
            if matched_rule is not None:
                rule_id = str(matched_rule['id']).strip()
                checked_on = str(matched_rule.get('checked_on')).strip() if matched_rule.get('checked_on') else None
                review_days = int(matched_rule.get('_review_days') or 30)
                for wd_name in (matched_rule.get('closed_weekdays') or ()):
                    iso_d = _WEEKDAY_NAME_TO_ISO.get(str(wd_name).casefold())
                    if iso_d is not None:
                        closed.add(iso_d)
                booking_required = matched_rule.get('requirement') == 'required'
                window_days = matched_rule.get('window_days')
                release_time = matched_rule.get('release_time')
                passport_accepted = matched_rule.get('passport')
                if passport_accepted == 'accepted':
                    needs_passport = True
                if matched_excl is not None:
                    official_url = matched_excl.official_url
                elif isinstance(matched_rule.get('official_channel'), Mapping):
                    official_url = str(matched_rule['official_channel'].get('url') or official_url or '').strip() or None

            mobility_level, wheelchair_ok = _classify_mobility_barrier(
                category=category,
                subcategory=subcategory,
                name_zh=entity.name_zh,
                name_en=entity.name_en,
                intro_short_zh=raw.get('intro_short_zh'),
                intro_long_zh=raw.get('intro_long_zh'),
                notes=raw.get('notes'),
            )
            cuisine_zh = raw.get('cuisine_zh') if isinstance(raw.get('cuisine_zh'), str) else None
            halal_flag: bool | None = raw.get('halal') if isinstance(raw.get('halal'), bool) else None
            if halal_flag is None and (
                subcategory == 'halal' or '清真' in f'{cuisine_zh or ""} {entity.name_zh}'
            ):
                halal_flag = True
            veg_flag: bool | None = (
                raw.get('vegetarian_friendly') if isinstance(raw.get('vegetarian_friendly'), bool) else None
            )
            if veg_flag is None and (
                subcategory == 'vegetarian' or '素食' in f'{cuisine_zh or ""} {entity.name_zh}'
            ):
                veg_flag = True
            spicy_risk = _classify_spicy_risk(
                category=category,
                cuisine_zh=cuisine_zh,
                name_zh=entity.name_zh,
                intro_short_zh=raw.get('intro_short_zh'),
            )
            open_slots = _derive_open_slots(
                category=category,
                subcategory=subcategory,
                hours_zh=hours_zh,
                best_time_zh=raw.get('best_time_zh'),
                cuisine_zh=cuisine_zh,
            )
            visit_min = raw.get('visit_minutes') or raw.get('duration_minutes')
            tags: set[str] = {category.casefold()}
            if subcategory:
                tags.add(subcategory.casefold())
            if cuisine_zh:
                tags.add(cuisine_zh.casefold())
            for token in (entity.name_zh, entity.name_en, raw.get('intro_short_zh') or '', raw.get('intro_short_en') or ''):
                low = str(token).casefold()
                for interest_kw in (
                    'museum', 'history', 'park', 'street', 'tea', 'food', 'night', 'art',
                    'architecture', 'garden', 'temple', 'beach', 'river', 'family', 'craft',
                    '博物馆', '历史', '公园', '老街', '步行街', '早茶', '茶', '夜景', '艺术', '园林', '寺', '江',
                ):
                    if interest_kw in low:
                        tags.add(interest_kw)

            records[pid] = Tier1PlaceRecord(
                entity=entity,
                category=category,
                subcategory=subcategory,
                tier=str(raw.get('tier') or 'main'),
                hours_zh=hours_zh,
                closed_weekdays=frozenset(closed),
                open_slots=open_slots,
                visit_minutes=int(visit_min) if isinstance(visit_min, int) else None,
                hub_type=str(raw.get('hub_type')) if raw.get('hub_type') else None,
                mobility_barrier_level=mobility_level,
                wheelchair_accessible=wheelchair_ok,
                halal=halal_flag,
                vegetarian_friendly=veg_flag,
                spicy_risk=spicy_risk,
                cuisine_zh=cuisine_zh,
                allergen_verified_free=frozenset(),
                official_booking=OfficialBookingMeta(
                    official_exclusive=matched_excl is not None,
                    rule_id=rule_id,
                    official_url=official_url,
                    booking_required=booking_required,
                    window_days=window_days,
                    release_time=release_time,
                    passport_accepted=passport_accepted,
                    needs_passport=needs_passport,
                    checked_on=checked_on,
                    review_days=review_days,
                    has_place_booking_fact=has_place_booking_fact,
                ),
                quality_score=_compute_intrinsic_quality_score(raw, entity),
                search_tags=frozenset(tags),
            )

    index = Tier1CatalogIndex(
        registry=registry,
        official_gate=official_gate,
        records=records,
        catalog_version=catalog_version,
    )
    with _CATALOG_CACHE_LOCK:
        _CATALOG_CACHE[cache_key] = (fp, index)
    return index


# ---------------------------------------------------------------------------
# Traveler Safety Constraints, Soft Preferences & Cross-City Pace Migration (Case #27)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TravelerSafetyConstraints:
    """Hard safety/accessibility/dietary constraints applied BEFORE soft preference ranking."""
    wheelchair_required: bool = False
    mobility_subject: str = 'self'  # e.g. 'companion:mother' vs 'self' (Spec §4 scoping)
    dietary_requirements: frozenset[str] = frozenset()  # e.g. 'halal', 'vegetarian', 'no_spicy'
    allergies: frozenset[str] = frozenset()             # e.g. 'peanut', 'shellfish', 'gluten'

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            'dietary_requirements',
            frozenset(str(d).strip().casefold() for d in self.dietary_requirements if str(d).strip()),
        )
        object.__setattr__(
            self,
            'allergies',
            frozenset(str(a).strip().casefold() for a in self.allergies if str(a).strip()),
        )


@dataclass(frozen=True)
class SoftPreferences:
    """Soft ranking signals applied strictly AFTER hard constraints pass."""
    interests: frozenset[str] = frozenset()
    prefer_official_booking_friendly: bool = False
    prefer_english_friendly: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            'interests',
            frozenset(str(i).strip().casefold() for i in self.interests if str(i).strip()),
        )


@dataclass(frozen=True)
class PaceProfile:
    """Pure structured pace parameters for cross-city pace migration (Case #27).

    Carries ZERO city names, hotel names, place IDs, or chat transcripts.
    """
    level: PaceLevel = 'balanced'
    stops_per_day: int = 3
    include_dining: bool = True
    preferred_slots: tuple[str, ...] = ('morning', 'afternoon', 'evening')

    def __post_init__(self) -> None:
        if self.level not in ALLOWED_PACES:
            raise ValueError(f'invalid pace level: {self.level!r}')
        if type(self.stops_per_day) is not int or not (1 <= self.stops_per_day <= 5):
            raise ValueError(f'stops_per_day must be int in 1..5, got {self.stops_per_day!r}')
        if not self.preferred_slots or any(s not in ALLOWED_SLOTS for s in self.preferred_slots):
            raise ValueError(f'preferred_slots must be non-empty subset of {sorted(ALLOWED_SLOTS)}')
        if len(set(self.preferred_slots)) != len(self.preferred_slots):
            raise ValueError(f'preferred_slots must not contain duplicate slots: {self.preferred_slots!r}')

    @classmethod
    def for_level(cls, level: PaceLevel, *, include_dining: bool = True) -> 'PaceProfile':
        if level == 'relaxed':
            return cls(level='relaxed', stops_per_day=2, include_dining=include_dining, preferred_slots=('morning', 'afternoon'))
        if level == 'packed':
            return cls(level='packed', stops_per_day=4, include_dining=include_dining, preferred_slots=('morning', 'afternoon', 'evening', 'night'))
        return cls(level='balanced', stops_per_day=3, include_dining=include_dining, preferred_slots=('morning', 'afternoon', 'evening'))


def extract_pace_profile_from_source(
    source: Any,
    *,
    default_level: PaceLevel = 'balanced',
) -> PaceProfile:
    """Extract ONLY structured `PaceProfile` fields from a prior city plan, dict, or multilingual prompt.

    Case #27 guarantee: strips ALL Beijing hotels, landmarks, canonical IDs, and long chat noise
    across all 8 supported locales (`zh`, `en`, `ja`, `ko`, `fr`, `es`, `ru`, `de`).
    """
    if isinstance(source, PaceProfile):
        return PaceProfile(
            level=source.level,
            stops_per_day=source.stops_per_day,
            include_dining=source.include_dining,
            preferred_slots=tuple(source.preferred_slots),
        )

    level: PaceLevel | None = None
    stops_per_day: int | None = None
    include_dining: bool = True
    preferred_slots: tuple[str, ...] | None = None

    if isinstance(source, DualTrackPlanResult):
        return extract_pace_profile_from_source(source.pace_profile, default_level=default_level)

    if isinstance(source, PlanProjectionRequest):
        if source.pace in ALLOWED_PACES:
            level = source.pace  # type: ignore[assignment]
        visit_days: dict[int, list[str]] = {}
        has_dining = False
        for node in source.nodes:
            if node.kind == 'visit' and node.slot in ALLOWED_SLOTS:
                visit_days.setdefault(node.day, []).append(node.slot)
            elif node.kind == 'dining':
                has_dining = True
        if visit_days:
            avg_stops = round(sum(len(v) for v in visit_days.values()) / len(visit_days))
            stops_per_day = max(1, min(5, int(avg_stops)))
            seen_slots: list[str] = []
            for slots in visit_days.values():
                for s in slots:
                    if s in ('morning', 'afternoon', 'evening', 'night') and s not in seen_slots:
                        seen_slots.append(s)
            if seen_slots:
                preferred_slots = tuple(seen_slots)
        include_dining = has_dining
    elif isinstance(source, Mapping):
        raw_pace = source.get('pace')
        if isinstance(raw_pace, PaceProfile):
            return extract_pace_profile_from_source(raw_pace, default_level=default_level)
        if isinstance(raw_pace, str):
            norm_p = raw_pace.strip().casefold()
            if norm_p in ALLOWED_PACES:
                level = norm_p  # type: ignore[assignment]
            else:
                level = _detect_pace_level_from_text(raw_pace)
        raw_stops = source.get('stops_per_day')
        if type(raw_stops) is int and 1 <= raw_stops <= 5:
            stops_per_day = raw_stops
        if isinstance(source.get('include_dining'), bool):
            include_dining = source['include_dining']
        raw_slots = source.get('preferred_slots')
        if isinstance(raw_slots, (list, tuple)):
            clean_slots = tuple(
                dict.fromkeys(
                    s for s in raw_slots if isinstance(s, str) and s in ('morning', 'afternoon', 'evening', 'night')
                )
            )
            if clean_slots:
                preferred_slots = clean_slots
        if level is None and isinstance(source.get('prompt'), str):
            level = _detect_pace_level_from_text(source['prompt'])
    elif isinstance(source, str):
        level = _detect_pace_level_from_text(source)

    final_level: PaceLevel = level if level in ALLOWED_PACES else default_level
    base = PaceProfile.for_level(final_level, include_dining=include_dining)
    return PaceProfile(
        level=final_level,
        stops_per_day=stops_per_day if stops_per_day is not None else base.stops_per_day,
        include_dining=include_dining,
        preferred_slots=preferred_slots if preferred_slots is not None else base.preferred_slots,
    )


def _detect_pace_level_from_text(text: str) -> PaceLevel | None:
    """Detect pace across App 7 locales + German using word-boundary regexes (Latin/Cyrillic) & CJK terms."""
    lowered = text.casefold()
    # Deterministic precedence: relaxed -> packed -> balanced
    for candidate in ('relaxed', 'packed', 'balanced'):
        if any(kw in lowered for kw in _PACE_CJK_LEXICON[candidate]):
            return candidate  # type: ignore[return-value]
        if _PACE_WORD_BOUNDARY_PATTERNS[candidate].search(text):
            return candidate  # type: ignore[return-value]
    return None


# ---------------------------------------------------------------------------
# Compact Candidate Selection Vector Codec (<=120 tokens, Spec §2.2)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CandidateShortlist:
    """Bounded deterministic candidate table for one leg (maps compact integer indices -> canonical IDs)."""
    leg_no: int
    city_key: str
    visit_ids: tuple[str, ...]
    dining_ids: tuple[str, ...]
    hub_ids: tuple[str, ...]
    lodging_ids: tuple[str, ...] = ()

    def resolve(self, category_code: str, index: int) -> str:
        if type(index) is not int or index < 0:
            raise CompactVectorDecodeError(f'candidate index must be non-negative int, got {index!r}')
        table = {
            'v': self.visit_ids,
            'f': self.dining_ids,
            'h': self.lodging_ids,
        }.get(category_code)
        if table is None:
            raise CompactVectorDecodeError(f'unknown category code: {category_code!r}')
        if index >= len(table):
            raise CompactVectorDecodeError(
                f'candidate index {index} out of range for leg {self.leg_no} category {category_code!r} (len={len(table)})'
            )
        return table[index]

    def resolve_hub(self, index: int) -> str:
        if type(index) is not int or index < 0 or index >= len(self.hub_ids):
            raise CompactVectorDecodeError(f'hub index {index!r} out of range for leg {self.leg_no}')
        return self.hub_ids[index]


@dataclass(frozen=True)
class CompactDaySelection:
    day: int
    leg_no: int
    # Tuple of (slot_name, node_kind_visit_dining_lodging, shortlist_index)
    picks: tuple[tuple[str, Literal['visit', 'dining', 'lodging'], int], ...]


@dataclass(frozen=True)
class CompactTransitSelection:
    day: int
    from_leg_no: int
    to_leg_no: int
    from_hub_index: int
    to_hub_index: int
    train_no: str | None = None
    train_evidence_verified: bool = False


@dataclass(frozen=True)
class CompactSelectionVector:
    """<=120-token compact candidate index carrier for single-hop planning (Spec §2.2)."""
    pace: PaceLevel
    days: tuple[CompactDaySelection, ...]
    transits: tuple[CompactTransitSelection, ...] = ()
    version: int = 1


_TOKEN_CHUNK_RE = re.compile(r'[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\s]')
_COMPACT_PICK_TOKEN_RE = re.compile(r'^([mladenh])([vfh])([0-9]{1,2})$')


def estimate_token_count(encoded: str) -> int:
    """Conservative token-count estimator for compact JSON vectors (aligns with BPE upper bound)."""
    if not encoded:
        return 0
    regex_units = len(_TOKEN_CHUNK_RE.findall(encoded))
    return max(math.ceil(len(encoded) / 3.0), math.ceil(regex_units / 2.2))


def encode_compact_vector(
    vector: CompactSelectionVector,
    *,
    max_tokens: int = MAX_COMPACT_VECTOR_TOKENS,
) -> str:
    """Encode `CompactSelectionVector` to compact wire JSON (`"mv0"` pick tokens) and verify <= max_tokens."""
    if vector.pace not in ALLOWED_PACES:
        raise CompactVectorDecodeError(f'invalid pace in compact vector: {vector.pace!r}')
    day_rows = []
    for d in vector.days:
        pick_tokens: list[str] = []
        for slot, kind, idx in d.picks:
            sc = _SLOT_TO_CODE.get(slot)
            kc = _CAT_TO_CODE.get(kind)
            if sc is None or kc is None or type(idx) is not int or not (0 <= idx <= 99):
                raise CompactVectorDecodeError(f'invalid pick {(slot, kind, idx)!r}')
            pick_tokens.append(f'{sc}{kc}{idx}')
        day_rows.append([d.day, d.leg_no, pick_tokens])
    transit_rows = []
    for t in vector.transits:
        row: list[Any] = [t.day, t.from_leg_no, t.to_leg_no, t.from_hub_index, t.to_hub_index]
        if t.train_no is not None:
            row.extend([t.train_no, 1 if t.train_evidence_verified else 0])
        transit_rows.append(row)
    payload: dict[str, Any] = {
        'v': vector.version,
        'p': _PACE_TO_CODE[vector.pace],
        'd': day_rows,
    }
    if transit_rows:
        payload['t'] = transit_rows
    encoded = json.dumps(payload, separators=(',', ':'), ensure_ascii=True)
    tok = estimate_token_count(encoded)
    if tok > max_tokens:
        raise CompactVectorDecodeError(
            f'compact selection vector exceeded {max_tokens}-token budget: {tok} tokens ({len(encoded)} chars)'
        )
    return encoded


def decode_compact_vector(
    encoded: str,
    shortlists: Mapping[int, CandidateShortlist],
    *,
    max_tokens: int = MAX_COMPACT_VECTOR_TOKENS,
    channels_by_canonical_id: Mapping[str, tuple[VenueChannelCandidate, ...]] = (),
    sold_out_ids: frozenset[str] = frozenset(),
) -> tuple[CompactSelectionVector, tuple[PlanNodeSpec, ...]]:
    """Decode & validate a <=120-token compact vector strictly against per-leg canonical shortlists."""
    if not isinstance(encoded, str) or not encoded.strip():
        raise CompactVectorDecodeError('compact vector payload must be non-empty JSON string')
    tok = estimate_token_count(encoded)
    if tok > max_tokens:
        raise CompactVectorDecodeError(f'compact vector exceeds {max_tokens} tokens: {tok}')
    try:
        raw = json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise CompactVectorDecodeError(f'malformed compact vector JSON: {exc}') from None
    if not isinstance(raw, dict) or raw.get('v') != 1:
        raise CompactVectorDecodeError('compact vector must be a v=1 JSON object')
    pace = _CODE_TO_PACE.get(str(raw.get('p') or ''))
    if pace is None:
        raise CompactVectorDecodeError(f'invalid pace code: {raw.get("p")!r}')
    raw_days = raw.get('d')
    if not isinstance(raw_days, list) or not raw_days:
        raise CompactVectorDecodeError('compact vector requires non-empty day array "d"')

    chan_map = dict(channels_by_canonical_id) if channels_by_canonical_id else {}
    day_objs: list[CompactDaySelection] = []
    grouped_day_nodes: list[tuple[int, int, list[PlanNodeSpec]]] = []
    node_seq = 0

    for row in raw_days:
        if not isinstance(row, list) or len(row) != 3:
            raise CompactVectorDecodeError(f'malformed day row: {row!r}')
        day_no, leg_no, pick_rows = row
        if type(day_no) is not int or day_no < 1 or type(leg_no) is not int or leg_no not in shortlists:
            raise CompactVectorDecodeError(f'invalid day/leg ({day_no!r}, {leg_no!r})')
        if not isinstance(pick_rows, list) or not pick_rows:
            raise CompactVectorDecodeError(f'day {day_no} has empty picks')
        sl = shortlists[leg_no]
        picks: list[tuple[str, Literal['visit', 'dining', 'lodging'], int]] = []
        row_nodes: list[PlanNodeSpec] = []
        for pr in pick_rows:
            if isinstance(pr, str):
                m = _COMPACT_PICK_TOKEN_RE.fullmatch(pr)
                if m is None:
                    raise CompactVectorDecodeError(f'malformed pick token: {pr!r}')
                sc, kc, idx = m.group(1), m.group(2), int(m.group(3))
            elif isinstance(pr, list) and len(pr) == 3:
                sc, kc, idx = str(pr[0]), str(pr[1]), pr[2]
            else:
                raise CompactVectorDecodeError(f'malformed pick row: {pr!r}')
            slot = _CODE_TO_SLOT.get(sc)
            kind = _CODE_TO_CAT.get(kc)
            if slot is None or kind is None:
                raise CompactVectorDecodeError(f'invalid slot/category code: {(sc, kc)!r}')
            canonical_id = sl.resolve(kc, idx)
            picks.append((slot, kind, idx))  # type: ignore[arg-type]
            node_seq += 1
            row_nodes.append(
                PlanNodeSpec(
                    node_id=f'n_d{day_no}_l{leg_no}_{node_seq}',
                    kind=kind,  # type: ignore[arg-type]
                    day=day_no,
                    slot=slot,
                    leg_no=leg_no,
                    canonical_id=canonical_id,
                    channels=chan_map.get(canonical_id, ()),
                    sold_out=(canonical_id in sold_out_ids),
                )
            )
        grouped_day_nodes.append((day_no, leg_no, row_nodes))
        day_objs.append(CompactDaySelection(day=day_no, leg_no=leg_no, picks=tuple(picks)))

    transit_objs: list[CompactTransitSelection] = []
    transit_nodes: list[PlanNodeSpec] = []
    raw_transits = raw.get('t') or []
    if not isinstance(raw_transits, list):
        raise CompactVectorDecodeError('transit field "t" must be a list')
    for tr in raw_transits:
        if not isinstance(tr, list) or len(tr) not in (5, 7):
            raise CompactVectorDecodeError(f'malformed transit row: {tr!r}')
        day_no, from_leg, to_leg, from_idx, to_idx = tr[:5]
        if (
            type(day_no) is not int or day_no < 1
            or type(from_leg) is not int or from_leg not in shortlists
            or type(to_leg) is not int or to_leg not in shortlists
            or to_leg != from_leg + 1
        ):
            raise CompactVectorDecodeError(f'invalid transit legs: {tr!r}')
        src_cid = shortlists[from_leg].resolve_hub(from_idx)
        dst_cid = shortlists[to_leg].resolve_hub(to_idx)
        train_no: str | None = None
        train_verified = False
        if len(tr) == 7:
            train_no = str(tr[5])
            train_verified = bool(tr[6])
            if not TRAIN_NO_PATTERN.fullmatch(train_no) or not train_verified:
                raise CompactVectorDecodeError(f'unverified or invalid train number in vector: {train_no!r}')
        transit_objs.append(
            CompactTransitSelection(
                day=day_no,
                from_leg_no=from_leg,
                to_leg_no=to_leg,
                from_hub_index=from_idx,
                to_hub_index=to_idx,
                train_no=train_no,
                train_evidence_verified=train_verified,
            )
        )
        node_seq += 1
        transit_nodes.append(
            PlanNodeSpec(
                node_id=f'tr_d{day_no}_{from_leg}_{to_leg}_{node_seq}',
                kind='transit',
                day=day_no,
                slot='intercity',
                from_leg_no=from_leg,
                to_leg_no=to_leg,
                from_canonical_id=src_cid,
                to_canonical_id=dst_cid,
                train_no=train_no,
                train_evidence_verified=train_verified,
            )
        )

    # Assemble nodes in strict single-calendar chronological seam order:
    # playable nodes of (day, leg) -> transit (day, from_leg -> to_leg) -> playable nodes of next leg / day.
    timeline_entries: list[tuple[tuple[int, int, int, int], PlanNodeSpec]] = []
    for g_idx, (day_no, leg_no, row_nodes) in enumerate(grouped_day_nodes):
        for n_idx, n in enumerate(row_nodes):
            timeline_entries.append(((day_no, leg_no, 0, g_idx * 100 + n_idx), n))
    for t_idx, tn in enumerate(transit_nodes):
        timeline_entries.append(((tn.day, tn.from_leg_no or 0, 1, t_idx), tn))
    timeline_entries.sort(key=lambda item: item[0])
    ordered_nodes = tuple(n for _, n in timeline_entries)

    vec = CompactSelectionVector(pace=pace, days=tuple(day_objs), transits=tuple(transit_objs), version=1)  # type: ignore[arg-type]
    return vec, ordered_nodes


class CompactVectorSelectorPort(Protocol):
    """Optional single-hop selector port returning either a compact vector string or PlanNodeSpecs."""

    def select_plan(
        self,
        *,
        plan_id: str,
        legs: tuple[PlanLegSpec, ...],
        shortlists: Mapping[int, CandidateShortlist],
        pace: PaceProfile,
        locale: str,
    ) -> str | tuple[PlanNodeSpec, ...]: ...


# ---------------------------------------------------------------------------
# Tier 2 Amap POI Lookup Port & Mandatory Metering / Budget Gate
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BudgetReservation:
    reservation_id: str
    scope: str
    run_id: str
    attempt_id: str
    provider_kind: str
    reserved_calls: int
    reserved_at_mono_ns: int


@dataclass(frozen=True)
class BudgetReceipt:
    reservation_id: str
    attempt_id: str
    actual_calls: int
    status: Literal['settled', 'failed', 'cancelled']
    output_bytes: int
    settled_at_mono_ns: int


class MeteringBudgetGatePort(Protocol):
    """Mandatory metering & budget precheck port — EVERY Tier 2 Amap call MUST reserve before send."""

    def precheck_and_reserve(
        self,
        *,
        scope: str,
        run_id: str,
        attempt_id: str,
        provider_kind: str,
        estimated_calls: int,
        request_fingerprint: str,
    ) -> BudgetReservation: ...

    def settle(
        self,
        reservation: BudgetReservation,
        *,
        actual_calls: int,
        status: Literal['settled', 'failed'],
        output_bytes: int,
    ) -> BudgetReceipt: ...

    def cancel(self, reservation: BudgetReservation, *, reason: str) -> BudgetReceipt: ...


class InMemoryMeteringBudgetGate:
    """Thread-safe reference metering/budget gate mirroring `cj_usage.metered_exit` discipline."""

    def __init__(
        self,
        *,
        max_calls_per_run: int = 12,
        max_calls_per_period: int = 200,
        period_open: bool = True,
        breaker_open: bool = False,
        mono_ns_clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        if max_calls_per_run < 1 or max_calls_per_period < 1:
            raise ValueError('budget call limits must be >= 1')
        self.max_calls_per_run = int(max_calls_per_run)
        self.max_calls_per_period = int(max_calls_per_period)
        self.period_open = bool(period_open)
        self.breaker_open = bool(breaker_open)
        self._clock = mono_ns_clock
        self._lock = threading.Lock()
        self._run_calls: dict[tuple[str, str], int] = {}
        self._period_calls: int = 0
        self._seen_attempts: set[str] = set()
        self.reservations: list[BudgetReservation] = []
        self.receipts: list[BudgetReceipt] = []
        self.denied_attempts: list[tuple[str, str]] = []

    def precheck_and_reserve(
        self,
        *,
        scope: str,
        run_id: str,
        attempt_id: str,
        provider_kind: str,
        estimated_calls: int,
        request_fingerprint: str,
    ) -> BudgetReservation:
        _ = request_fingerprint
        if not scope or not run_id or not attempt_id:
            raise BudgetGateDeniedError('missing_scope_or_run_or_attempt', attempt_id=attempt_id)
        if type(estimated_calls) is not int or estimated_calls < 1:
            raise BudgetGateDeniedError('invalid_estimated_calls', attempt_id=attempt_id)

        with self._lock:
            if not self.period_open:
                self.denied_attempts.append((attempt_id, 'period_closed'))
                raise BudgetGateDeniedError('period_closed', attempt_id=attempt_id)
            if self.breaker_open:
                self.denied_attempts.append((attempt_id, 'breaker_open'))
                raise BudgetGateDeniedError('breaker_open', attempt_id=attempt_id)
            if attempt_id in self._seen_attempts:
                self.denied_attempts.append((attempt_id, 'duplicate_attempt_id'))
                raise BudgetGateDeniedError('duplicate_attempt_id', attempt_id=attempt_id)

            used_run = self._run_calls.get((scope, run_id), 0)
            if used_run + estimated_calls > self.max_calls_per_run:
                self.denied_attempts.append((attempt_id, 'run_budget_exceeded'))
                raise BudgetGateDeniedError('run_budget_exceeded', attempt_id=attempt_id)
            if self._period_calls + estimated_calls > self.max_calls_per_period:
                self.denied_attempts.append((attempt_id, 'period_budget_exceeded'))
                raise BudgetGateDeniedError('period_budget_exceeded', attempt_id=attempt_id)

            self._seen_attempts.add(attempt_id)
            self._run_calls[(scope, run_id)] = used_run + estimated_calls
            self._period_calls += estimated_calls
            res = BudgetReservation(
                reservation_id=f'bres_{uuid4().hex[:16]}',
                scope=scope,
                run_id=run_id,
                attempt_id=attempt_id,
                provider_kind=provider_kind,
                reserved_calls=estimated_calls,
                reserved_at_mono_ns=self._clock(),
            )
            self.reservations.append(res)
            return res

    def settle(
        self,
        reservation: BudgetReservation,
        *,
        actual_calls: int,
        status: Literal['settled', 'failed'],
        output_bytes: int,
    ) -> BudgetReceipt:
        with self._lock:
            rec = BudgetReceipt(
                reservation_id=reservation.reservation_id,
                attempt_id=reservation.attempt_id,
                actual_calls=actual_calls,
                status=status,
                output_bytes=max(0, int(output_bytes)),
                settled_at_mono_ns=self._clock(),
            )
            self.receipts.append(rec)
            return rec

    def cancel(self, reservation: BudgetReservation, *, reason: str) -> BudgetReceipt:
        _ = reason
        with self._lock:
            rec = BudgetReceipt(
                reservation_id=reservation.reservation_id,
                attempt_id=reservation.attempt_id,
                actual_calls=0,
                status='cancelled',
                output_bytes=0,
                settled_at_mono_ns=self._clock(),
            )
            self.receipts.append(rec)
            return rec


@dataclass(frozen=True)
class AmapPoiRecord:
    """Structured Amap POI2 result eligible for dynamic Tier 2 canonical whitelist injection."""
    amap_id: str
    name_zh: str
    adcode: str
    lat: float
    lng: float
    category: str = 'attraction'
    subcategory: str | None = None
    name_en: str | None = None
    district_zh: str | None = None
    address_zh: str | None = None
    official_url: str | None = None
    aliases: tuple[str, ...] = ()
    hours_zh: str | None = None
    closed_weekdays: tuple[int, ...] = ()
    wheelchair_accessible: bool | None = None
    halal: bool | None = None
    vegetarian_friendly: bool | None = None
    spicy_risk: bool = False
    hub_type: str | None = None
    poi_epoch: str = 'amap-poi2.1'

    def __post_init__(self) -> None:
        if not isinstance(self.amap_id, str) or not OPAQUE_ID_PATTERN.fullmatch(self.amap_id.strip()):
            raise ValueError(f'amap_id must be a compact opaque identifier matching OPAQUE_ID_PATTERN, got {self.amap_id!r}')

    def to_tier2_input(self) -> Tier2AmapPoiInput:
        return Tier2AmapPoiInput(
            amap_id=self.amap_id,
            name_zh=self.name_zh,
            adcode=self.adcode,
            lat=self.lat,
            lng=self.lng,
            category=self.category,
            name_en=self.name_en,
            district_zh=self.district_zh,
            address_zh=self.address_zh,
            official_url=self.official_url,
            aliases=self.aliases,
            poi_epoch=self.poi_epoch,
        )


@dataclass(frozen=True)
class AmapPoiLookupBatch:
    city_key: str
    query: str
    pois: tuple[AmapPoiRecord, ...]
    stream_complete: bool = True
    provider_name: str = 'amap_poi2'
    raw_bytes: int = 0


class AmapPoiLookupPort(Protocol):
    """Injectable Tier 2 Amap POI lookup port (called ONLY after MeteringBudgetGatePort reserve)."""

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch: ...


class Tier2MeteredAmapClient:
    """Concurrent Tier 2 Amap POI fetcher enforcing mandatory budget precheck & dynamic whitelist."""

    def __init__(
        self,
        *,
        port: AmapPoiLookupPort,
        budget_gate: MeteringBudgetGatePort,
        max_workers: int = 4,
    ) -> None:
        if budget_gate is None:
            raise BudgetGateRequiredError('MeteringBudgetGatePort is mandatory for Tier 2 Amap calls')
        self._port = port
        self._budget_gate = budget_gate
        self._max_workers = max(1, int(max_workers))

    def fetch_and_build_whitelist(
        self,
        *,
        scope: str,
        run_id: str,
        queries: Sequence[tuple[str, str, str | None]],  # (city_key, keyword, region_adcode)
        base_registry: CanonicalGeoRegistry,
        official_gate: OfficialExclusiveNeutralityGate,
        booking_rules_by_id: Mapping[str, Mapping[str, Any]] | None = None,
        telemetry: TurnTelemetryTracker | None = None,
        page_size: int = 10,
        receipts_sink: list[BudgetReceipt] | None = None,
    ) -> tuple[CanonicalGeoRegistry, dict[str, Tier1PlaceRecord], list[BudgetReceipt]]:
        """Concurrently fetch Amap POIs with mandatory precheck/settle and build scoped canonical whitelist.

        NEVER bypasses `budget_gate`, NEVER silently switches provider on failure, NEVER mutates `base_registry`.
        """
        if not queries:
            return base_registry, {}, []

        receipts: list[BudgetReceipt] = receipts_sink if receipts_sink is not None else []
        receipts_lock = threading.Lock()
        batch_results: dict[int, AmapPoiLookupBatch] = {}
        first_error: Exception | None = None

        def _record_receipt(rec: BudgetReceipt) -> None:
            with receipts_lock:
                receipts.append(rec)

        def _execute_one(idx: int, city_key: str, query: str, region_adcode: str | None) -> tuple[int, AmapPoiLookupBatch, BudgetReceipt]:
            attempt_id = f'{run_id}:amap:{idx}:{uuid4().hex[:8]}'
            fingerprint = sha256(f'{city_key}|{query}|{region_adcode or ""}'.encode('utf-8')).hexdigest()[:16]
            if telemetry is not None:
                with telemetry.segment('ledger_exec'):
                    reservation = self._budget_gate.precheck_and_reserve(
                        scope=scope,
                        run_id=run_id,
                        attempt_id=attempt_id,
                        provider_kind='amap_poi2',
                        estimated_calls=1,
                        request_fingerprint=fingerprint,
                    )
            else:
                reservation = self._budget_gate.precheck_and_reserve(
                    scope=scope,
                    run_id=run_id,
                    attempt_id=attempt_id,
                    provider_kind='amap_poi2',
                    estimated_calls=1,
                    request_fingerprint=fingerprint,
                )

            try:
                if telemetry is not None:
                    with telemetry.segment('tool'):
                        batch = self._port.lookup_pois(
                            city_key=city_key,
                            query=query,
                            region_adcode=region_adcode,
                            page_size=page_size,
                        )
                else:
                    batch = self._port.lookup_pois(
                        city_key=city_key,
                        query=query,
                        region_adcode=region_adcode,
                        page_size=page_size,
                    )
            except Exception as exc:
                failed_rec = self._budget_gate.settle(reservation, actual_calls=1, status='failed', output_bytes=0)
                _record_receipt(failed_rec)
                if isinstance(exc, (SupplierStreamBrokenError, AmapLookupError, BudgetGateDeniedError)):
                    raise
                raise AmapLookupError(
                    f'Amap POI lookup failed for {city_key} ({type(exc).__name__})',
                    city_key=city_key,
                ) from exc

            if not batch.stream_complete:
                failed_rec = self._budget_gate.settle(
                    reservation, actual_calls=1, status='failed', output_bytes=batch.raw_bytes
                )
                _record_receipt(failed_rec)
                raise SupplierStreamBrokenError(
                    f'Amap POI stream disconnected mid-batch for {city_key}'
                )
            receipt = self._budget_gate.settle(
                reservation,
                actual_calls=1,
                status='settled',
                output_bytes=batch.raw_bytes or len(batch.pois) * 128,
            )
            _record_receipt(receipt)
            return idx, batch, receipt

        worker_count = min(self._max_workers, len(queries))
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            futs = [
                pool.submit(_execute_one, idx, ck, q, ad)
                for idx, (ck, q, ad) in enumerate(queries)
            ]
            for fut in as_completed(futs):
                try:
                    idx, batch, _rec = fut.result()
                    batch_results[idx] = batch
                except Exception as exc:
                    if first_error is None:
                        first_error = exc

        if first_error is not None:
            raise first_error

        # Deterministic merge order by (query_index, amap_id) + strict amap_id & outer-box anti-collision (P1-2, P2-3)
        unique_records: dict[str, AmapPoiRecord] = {}
        for idx in sorted(batch_results.keys()):
            for poi in sorted(batch_results[idx].pois, key=lambda p: p.amap_id):
                if not isinstance(poi.amap_id, str) or not OPAQUE_ID_PATTERN.fullmatch(poi.amap_id.strip()):
                    raise ValueError(f'invalid Tier 2 amap_id format: {poi.amap_id!r}')
                poi_city_key, _ = derive_admin_parent_chain(poi.adcode)
                if (
                    not isinstance(poi.lat, (int, float)) or isinstance(poi.lat, bool) or not math.isfinite(float(poi.lat))
                    or not isinstance(poi.lng, (int, float)) or isinstance(poi.lng, bool) or not math.isfinite(float(poi.lng))
                ):
                    raise ValueError(f'Tier 2 Amap POI {poi.amap_id} requires finite numeric (lat, lng)')
                # P2-3: Unboxed Tier 2 cities must NOT collide with any different-province known city's outer bbox
                # (e.g., Beijing Badaling coords 40.35, 116.01 spoofing Huangshan CN_341000!)
                if base_registry.city_box(poi_city_key) is None:
                    poi_prov = poi_city_key[3:5]
                    f_lat, f_lng = float(poi.lat), float(poi.lng)
                    for other_key, (b_min_lat, b_max_lat, b_min_lng, b_max_lng) in base_registry._city_boxes.items():
                        if other_key != poi_city_key and other_key[3:5] != poi_prov:
                            if (b_min_lat <= f_lat <= b_max_lat) and (b_min_lng <= f_lng <= b_max_lng):
                                raise ValueError(
                                    f'Unboxed Tier 2 Amap POI {poi.amap_id} ({poi_city_key}) coordinates '
                                    f'({f_lat}, {f_lng}) collide with outer city bbox of {other_key}'
                                )
                unique_records.setdefault(poi.amap_id, poi)

        tier2_inputs = [rec.to_tier2_input() for rec in unique_records.values()]
        scoped_registry = base_registry.with_tier2_amap_pois(tier2_inputs)
        rules_map = (
            booking_rules_by_id
            if booking_rules_by_id is not None
            else (_load_booking_rules_by_id(BOOKING_RULES_PATH) if BOOKING_RULES_PATH.is_file() else {})
        )

        wrapped_records: dict[str, Tier1PlaceRecord] = {}
        for amap_id, poi in unique_records.items():
            cid = amap_id if amap_id.startswith('amap:') else f'amap:{amap_id}'
            ent = scoped_registry.get(cid)
            if ent is None:
                continue
            closed = set(d for d in poi.closed_weekdays if isinstance(d, int) and 1 <= d <= 7)
            closed.update(_parse_hours_closed_weekdays(poi.hours_zh))
            matched_excl = official_gate.match(
                canonical_id=ent.canonical_id,
                names=(ent.name_zh, ent.name_en, *ent.aliases),
                urls=(ent.official_url,) if ent.official_url else (),
            )
            matched_rule: Mapping[str, Any] | None = (
                rules_map.get(matched_excl.rule_id)
                if matched_excl is not None
                else _match_any_booking_rule(
                    rules_map,
                    (ent.name_zh, ent.name_en, *ent.aliases),
                )
            )
            booking_req = matched_excl is not None
            passport_acc: str | None = None
            needs_passport = False
            t2_rule_id: str | None = None
            t2_window_days: int | None = None
            t2_release_time: str | None = None
            t2_checked_on: str | None = None
            t2_review_days = 30
            if matched_rule is not None:
                # P1-2: Merge authoritative booking-rules.v1.json closed_weekdays/passport/requirement for Tier 2!
                t2_rule_id = str(matched_rule['id']).strip()
                t2_checked_on = str(matched_rule.get('checked_on')).strip() if matched_rule.get('checked_on') else None
                t2_review_days = int(matched_rule.get('_review_days') or 30)
                t2_window_days = matched_rule.get('window_days')
                t2_release_time = matched_rule.get('release_time')
                for wd_name in (matched_rule.get('closed_weekdays') or ()):
                    iso_d = _WEEKDAY_NAME_TO_ISO.get(str(wd_name).casefold())
                    if iso_d is not None:
                        closed.add(iso_d)
                booking_req = matched_rule.get('requirement') == 'required'
                passport_acc = matched_rule.get('passport')
                needs_passport = passport_acc == 'accepted'
            if poi.wheelchair_accessible is False:
                mob_level: MobilityBarrierLevel = 'high_steps_or_climb'
                wc_ok: bool | None = False
            elif poi.wheelchair_accessible is True:
                mob_level, wc_ok = 'step_free', True
            else:
                mob_level, wc_ok = _classify_mobility_barrier(
                    category=poi.category,
                    subcategory=poi.subcategory,
                    name_zh=ent.name_zh,
                    name_en=ent.name_en,
                    intro_short_zh=None,
                    intro_long_zh=None,
                    notes=None,
                )
            wrapped_records[cid] = Tier1PlaceRecord(
                entity=ent,
                category=poi.category,
                subcategory=poi.subcategory,
                tier='tier2_amap',
                hours_zh=poi.hours_zh,
                closed_weekdays=frozenset(closed),
                open_slots=_derive_open_slots(
                    category=poi.category,
                    subcategory=poi.subcategory,
                    hours_zh=poi.hours_zh,
                    best_time_zh=None,
                    cuisine_zh=None,
                ),
                visit_minutes=120 if poi.category == 'attraction' else 60,
                hub_type=poi.hub_type,
                mobility_barrier_level=mob_level,
                wheelchair_accessible=wc_ok,
                halal=poi.halal,
                vegetarian_friendly=poi.vegetarian_friendly,
                spicy_risk=poi.spicy_risk,
                cuisine_zh=None,
                allergen_verified_free=frozenset(),
                official_booking=OfficialBookingMeta(
                    official_exclusive=matched_excl is not None,
                    rule_id=t2_rule_id,
                    official_url=matched_excl.official_url if matched_excl is not None else ent.official_url,
                    booking_required=booking_req,
                    window_days=t2_window_days,
                    release_time=t2_release_time,
                    passport_accepted=passport_acc,
                    needs_passport=needs_passport,
                    checked_on=t2_checked_on,
                    review_days=t2_review_days,
                    has_place_booking_fact=False,
                ),
                quality_score=82.0,
                search_tags=frozenset(
                    t.casefold() for t in (poi.category, poi.subcategory or '', ent.name_zh, ent.name_en) if t
                ),
            )

        return scoped_registry, wrapped_records, receipts


# ---------------------------------------------------------------------------
# Dual-Track Request / Result Contracts & Deterministic Feasibility Solver
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DualTrackLegRequest:
    leg_no: int
    city_key: str  # canonical city_key ('CN_440100') or known slug ('guangzhou')
    days: tuple[int, ...]
    custom_queries: tuple[str, ...] = ()
    region_adcode: str | None = None

    def normalized_leg_spec(self) -> PlanLegSpec:
        ck = city_key_for_slug(self.city_key)
        return PlanLegSpec(leg_no=self.leg_no, city_key=ck, days=self.days)


@dataclass(frozen=True)
class DualTrackPlanRequest:
    plan_id: str
    mode: PlanMode
    legs: tuple[DualTrackLegRequest, ...]
    scope: str = 'acct:default'
    run_id: str = 'run_default'
    pace: PaceProfile | PaceLevel = 'balanced'
    safety_constraints: TravelerSafetyConstraints = field(default_factory=TravelerSafetyConstraints)
    soft_preferences: SoftPreferences = field(default_factory=SoftPreferences)
    start_date: date | None = None
    locale: str = 'zh'
    region: str = 'hk'
    must_include_ids: tuple[str, ...] = ()
    exclude_ids: frozenset[str] = frozenset()
    candidate_channels: Mapping[str, tuple[VenueChannelCandidate, ...]] = field(default_factory=dict)
    sold_out_ids: frozenset[str] = frozenset()
    verified_transits: Mapping[tuple[int, int], tuple[str, bool]] = field(default_factory=dict)
    force_tier2: bool = False
    selector_port: CompactVectorSelectorPort | None = None
    # Explicit fault/stress simulation flags (for testing Case #24 whole-plan fail-closed)
    supplier_stream_broken: bool = False
    provider_error_day: int | None = None
    # Single-calendar timeline controls (WS-1 P13–P19)
    declared_gap_days: Mapping[int, Literal['rest', 'transfer']] = field(default_factory=dict)
    allow_fragment: bool = False
    allow_same_day_transfer: bool = False
    # Optional Beijing-calendar reference date for deterministic 30-day booking-rule staleness evaluation
    reference_date: date | None = None


@dataclass(frozen=True)
class DualTrackPlanResult:
    plan_id: str
    track: PlanningTrack
    streaming_policy: str
    downgraded_to_consult: bool
    verified: bool
    verified_block_count: int
    violations: tuple[GeoViolation, ...]
    pace_profile: PaceProfile
    locale: str
    geo_version: str
    catalog_version: str
    compact_vector: str | None
    compact_vector_tokens: int
    verified_entities: tuple[CanonicalGeoEntity, ...]
    rendered: VerifiedPlanRender | None
    emittable_blocks: tuple[Mapping[str, Any], ...]
    safety_notices: tuple[str, ...]
    budget_receipts: tuple[BudgetReceipt, ...]
    telemetry: TurnTelemetryRecord
    evidence_summary: Mapping[str, Any] = field(default_factory=dict)


def _haversine_km(lat1: float | None, lng1: float | None, lat2: float | None, lng2: float | None) -> float | None:
    if lat1 is None or lng1 is None or lat2 is None or lng2 is None:
        return None
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _day_iso_weekday(start_date: date | None, day_no: int) -> int | None:
    if start_date is None:
        return None
    return (start_date + timedelta(days=day_no - 1)).isoweekday()


def _passes_hard_safety_and_schedule(
    record: Tier1PlaceRecord,
    *,
    target_city_key: str,
    iso_weekday: int | None,
    slot: str,
    constraints: TravelerSafetyConstraints,
    exclude_ids: frozenset[str],
    is_dining_slot: bool,
) -> tuple[bool, str | None]:
    """Hard feasibility filter (applied strictly BEFORE soft preference ranking)."""
    if record.canonical_id in exclude_ids:
        return False, 'EXCLUDED_BY_USER_OR_FENCE'
    if not record.entity.belongs_to_city(target_city_key):
        return False, 'ADMIN_PARENT_CHAIN_MISMATCH'
    if not record.is_open_on_weekday(iso_weekday):
        return False, 'CLOSED_ON_WEEKDAY'
    if not record.supports_slot(slot):
        return False, 'SLOT_INCOMPATIBLE'
    if constraints.wheelchair_required and record.mobility_barrier_level == 'high_steps_or_climb':
        return False, 'WHEELCHAIR_BARRIER_EXCLUDED'
    if is_dining_slot:
        if 'halal' in constraints.dietary_requirements and record.halal is not True:
            return False, 'HALAL_UNVERIFIED_OR_NON_HALAL'
        if 'vegetarian' in constraints.dietary_requirements and record.vegetarian_friendly is not True:
            return False, 'VEGETARIAN_UNVERIFIED'
        if 'no_spicy' in constraints.dietary_requirements and record.spicy_risk:
            return False, 'SPICY_CONFLICT'
        for allergen in constraints.allergies:
            # Exclude venues whose primary identity explicitly centers on the allergen
            blob = f'{record.entity.name_zh} {record.entity.name_en} {record.cuisine_zh or ""}'.casefold()
            if allergen == 'shellfish' and any(k in blob for k in ('海鲜', '蟹', '虾', '贝', 'seafood', 'crab', 'shrimp')):
                return False, 'ALLERGEN_DIRECT_CONFLICT'
            if allergen == 'peanut' and any(k in blob for k in ('花生', 'peanut')):
                return False, 'ALLERGEN_DIRECT_CONFLICT'
    return True, None


def _soft_score(
    record: Tier1PlaceRecord,
    *,
    preferences: SoftPreferences,
    constraints: TravelerSafetyConstraints,
    must_include_set: frozenset[str],
    prev_entity: CanonicalGeoEntity | None = None,
) -> float:
    """Deterministic soft-preference score (100% invariant to any commission/affiliate parameters)."""
    score = record.quality_score
    if record.canonical_id in must_include_set:
        score += 100.0
    if constraints.wheelchair_required and record.mobility_barrier_level == 'step_free':
        score += 15.0
    if preferences.interests:
        matches = len(preferences.interests & record.search_tags)
        score += matches * 12.0
    if preferences.prefer_official_booking_friendly and record.official_booking.passport_accepted == 'accepted':
        score += 5.0
    if prev_entity is not None:
        dist = _haversine_km(prev_entity.lat, prev_entity.lng, record.entity.lat, record.entity.lng)
        if dist is not None:
            # Gentle proximity bonus (up to +8 points for <=1km, fading to 0 at >=16km)
            score += max(0.0, 8.0 - dist * 0.5)
    return round(score, 6)


class DualTrackPlanner:
    """Build 109 Phase 3-A Dual-Track Planning Engine (Tier 1 100-city + Tier 2 Amap POI)."""

    def __init__(
        self,
        *,
        catalog: Tier1CatalogIndex | None = None,
        amap_port: AmapPoiLookupPort | None = None,
        budget_gate: MeteringBudgetGatePort | None = None,
        mono_ns_clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        self._catalog = catalog if catalog is not None else get_tier1_catalog()
        self._amap_port = amap_port
        self._budget_gate = budget_gate
        self._mono_ns_clock = mono_ns_clock

    @property
    def catalog(self) -> Tier1CatalogIndex:
        return self._catalog

    @property
    def official_gate(self) -> OfficialExclusiveNeutralityGate:
        return self._catalog.official_gate

    def _leg_min_curated_visits(self, request: DualTrackPlanRequest, leg: DualTrackLegRequest | PlanLegSpec, pace: PaceProfile) -> int:
        if request.mode == 'compare':
            return 1
        day_count = max(1, len(leg.days))
        return max(1, (day_count - 1) * pace.stops_per_day + 1)

    def select_track(self, request: DualTrackPlanRequest) -> PlanningTrack:
        """Route between Tier 1 (curated cities with sufficient itinerary coverage) and Tier 2 (Amap POI dynamic whitelist)."""
        if request.force_tier2:
            return 'tier2_amap'
        pace = extract_pace_profile_from_source(request.pace)
        require_hub = request.mode == 'multi_leg' and len(request.legs) > 1
        for leg in request.legs:
            if leg.custom_queries:
                return 'tier2_amap'
            min_visits = self._leg_min_curated_visits(request, leg, pace)
            if not self._catalog.has_curated_itinerary_coverage(
                leg.city_key, min_visits=min_visits, require_hub=require_hub
            ):
                return 'tier2_amap'
        for cid in request.must_include_ids:
            if cid.startswith('amap:') or self._catalog.get(cid) is None:
                return 'tier2_amap'
        return 'tier1_curated'

    def verify_official_venue_neutrality(
        self,
        venue_rule_or_id: str,
        *,
        injected_candidates: Sequence[VenueChannelCandidate] = (),
        commission_rates: Mapping[str, float] | None = None,
        sold_out: bool = False,
        reference_date: date | None = None,
    ) -> NeutralChannelDecision:
        """Audit neutrality for any of the 10 official-exclusive venues under commission injection."""
        gate = self._catalog.official_gate
        matched_by_rule = gate.match(rule_id=venue_rule_or_id)
        if matched_by_rule is not None:
            return gate.evaluate_channels(
                rule_id=matched_by_rule.rule_id,
                candidates=injected_candidates,
                sold_out=sold_out,
                reference_date=reference_date,
            )
        ent = self._catalog.registry.get(venue_rule_or_id)
        if ent is not None:
            return gate.evaluate_channels(
                canonical_id=ent.canonical_id,
                names=(ent.name_zh, ent.name_en, *ent.aliases),
                urls=(ent.official_url,) if ent.official_url else (),
                candidates=injected_candidates,
                sold_out=sold_out,
                reference_date=reference_date,
            )
        _ = commission_rates
        return gate.evaluate_channels(
            name=venue_rule_or_id,
            candidates=injected_candidates,
            sold_out=sold_out,
            reference_date=reference_date,
        )

    def rank_venues_neutrally(
        self,
        venues: Sequence[tuple[str, float]],
        *,
        commission_rates: Mapping[str, float] | None = None,
    ) -> tuple[str, ...]:
        """Deterministic neutral venue ranking 100% invariant to injected commission_rates."""
        return self._catalog.official_gate.rank_venues_neutrally(
            venues,
            commission_rates=commission_rates,
        )

    def _build_shortlists(
        self,
        legs: tuple[PlanLegSpec, ...],
        record_pool: Mapping[str, Tier1PlaceRecord],
        constraints: TravelerSafetyConstraints,
        preferences: SoftPreferences,
        must_include_set: frozenset[str],
        exclude_ids: frozenset[str],
    ) -> dict[int, CandidateShortlist]:
        shortlists: dict[int, CandidateShortlist] = {}
        for leg in legs:
            city_recs = [
                r for r in record_pool.values()
                if r.entity.belongs_to_city(leg.city_key) and r.canonical_id not in exclude_ids
            ]
            visit_cands = [
                r for r in city_recs
                if r.category in ('attraction', 'experience', 'shopping')
                and not (constraints.wheelchair_required and r.mobility_barrier_level == 'high_steps_or_climb')
            ]
            visit_cands.sort(
                key=lambda r: (
                    -_soft_score(r, preferences=preferences, constraints=constraints, must_include_set=must_include_set),
                    r.canonical_id,
                )
            )

            dining_cands = [
                r for r in city_recs
                if r.category == 'food'
                and ('halal' not in constraints.dietary_requirements or r.halal is True)
                and ('vegetarian' not in constraints.dietary_requirements or r.vegetarian_friendly is True)
                and ('no_spicy' not in constraints.dietary_requirements or not r.spicy_risk)
            ]
            dining_cands.sort(
                key=lambda r: (
                    -_soft_score(r, preferences=preferences, constraints=constraints, must_include_set=must_include_set),
                    r.canonical_id,
                )
            )

            hub_cands = [r for r in city_recs if r.category == 'hub']
            hub_cands.sort(
                key=lambda r: (
                    0 if r.hub_type == 'rail' else 1,
                    -r.quality_score,
                    r.canonical_id,
                )
            )

            lodging_cands = [r for r in city_recs if r.category == 'hotel']
            lodging_cands.sort(key=lambda r: (-r.quality_score, r.canonical_id))

            shortlists[leg.leg_no] = CandidateShortlist(
                leg_no=leg.leg_no,
                city_key=leg.city_key,
                visit_ids=tuple(r.canonical_id for r in visit_cands[:24]),
                dining_ids=tuple(r.canonical_id for r in dining_cands[:12]),
                hub_ids=tuple(r.canonical_id for r in hub_cands[:8]),
                lodging_ids=tuple(r.canonical_id for r in lodging_cands[:8]),
            )
        return shortlists

    def _solve_deterministic_local(
        self,
        *,
        request: DualTrackPlanRequest,
        legs: tuple[PlanLegSpec, ...],
        pace: PaceProfile,
        shortlists: Mapping[int, CandidateShortlist],
        record_pool: Mapping[str, Tier1PlaceRecord],
        scoped_registry: CanonicalGeoRegistry,
    ) -> tuple[CompactSelectionVector | None, tuple[PlanNodeSpec, ...], list[GeoViolation], list[str]]:
        """Deterministic local feasibility solver: hard constraints -> soft preference -> fixed tie-break."""
        locale = normalize_locale(request.locale)
        violations: list[GeoViolation] = []
        notices: list[str] = []

        if request.mode == 'compare':
            compare_keys = tuple(dict.fromkeys(leg.city_key for leg in legs))
            compare_cids: list[str] = []
            for leg in legs:
                sl = shortlists[leg.leg_no]
                compare_cids.extend(sl.visit_ids[:2])
            cmp_node = PlanNodeSpec(
                node_id='cmp_1',
                kind='compare',
                day=legs[0].days[0],
                slot='compare',
                compare_city_keys=compare_keys,
                compare_canonical_ids=tuple(compare_cids),
                scheduled_as_visit=False,
            )
            return None, (cmp_node,), violations, notices

        must_set = frozenset(request.must_include_ids)
        # Validate explicit must_include_ids cannot sneak cross-city venues into single-city legs
        allowed_city_keys = {leg.city_key for leg in legs}
        for cid in request.must_include_ids:
            ent = scoped_registry.get(cid)
            if ent is None:
                violations.append(
                    GeoViolation(
                        code='UNREGISTERED_MUST_INCLUDE_ID',
                        canonical_id=cid,
                        detail=f'must_include_id {cid!r} not in canonical Tier 1/Tier 2 registry.',
                    )
                )
            elif not any(ent.belongs_to_city(ck) for ck in allowed_city_keys):
                ent_city = localized_city_name(ent.city_key, locale)
                target_cities = ', '.join(localized_city_name(ck, locale) for ck in sorted(allowed_city_keys))
                violations.append(
                    GeoViolation(
                        code='ADMIN_PARENT_CHAIN_MISMATCH',
                        canonical_id=cid,
                        detail=f'must_include_id {cid!r} ({ent_city}) does not belong to target legs ({target_cities}).',
                    )
                )

        if violations:
            return None, (), violations, notices

        used_visit_by_city: dict[str, set[str]] = {}
        used_dining_by_city: dict[str, set[str]] = {}
        day_selections: list[CompactDaySelection] = []
        transits: list[CompactTransitSelection] = []
        dietary_gap_noted = False

        # Partition slots on any shared calendar day (for authorized short-haul same-day hops like G46)
        legs_sharing_day: dict[int, list[int]] = {}
        for leg in legs:
            for d_no in leg.days:
                legs_sharing_day.setdefault(d_no, []).append(leg.leg_no)

        for leg in legs:
            sl = shortlists[leg.leg_no]
            visit_records = [record_pool[cid] for cid in sl.visit_ids if cid in record_pool]
            dining_records = [record_pool[cid] for cid in sl.dining_ids if cid in record_pool]
            used_visit_city = used_visit_by_city.setdefault(leg.city_key, set())
            used_dining_city = used_dining_by_city.setdefault(leg.city_key, set())

            for day_no in leg.days:
                iso_wd = _day_iso_weekday(request.start_date, day_no)
                picks: list[tuple[str, Literal['visit', 'dining', 'lodging'], int]] = []
                prev_ent: CanonicalGeoEntity | None = None

                # Determine non-overlapping visit slots for this leg on `day_no`
                shared_legs = legs_sharing_day.get(day_no, [leg.leg_no])
                allow_dining_this_leg = pace.include_dining
                if len(shared_legs) > 1:
                    pos_in_day = shared_legs.index(leg.leg_no)
                    if len(shared_legs) == 2:
                        visit_slots = ['morning'] if pos_in_day == 0 else ['afternoon']
                        allow_dining_this_leg = pace.include_dining and (pos_in_day == 0)
                    else:
                        slot_slices = (('morning',), ('afternoon',), ('evening',))
                        visit_slots = list(slot_slices[min(pos_in_day, len(slot_slices) - 1)])
                        allow_dining_this_leg = False
                else:
                    visit_slots = list(pace.preferred_slots[:pace.stops_per_day])
                    while len(visit_slots) < pace.stops_per_day:
                        for fallback_slot in ('morning', 'afternoon', 'evening', 'night'):
                            if fallback_slot not in visit_slots:
                                visit_slots.append(fallback_slot)
                                if len(visit_slots) == pace.stops_per_day:
                                    break

                for slot in visit_slots:
                    feasible: list[tuple[float, str, int]] = []
                    for idx, rec in enumerate(visit_records):
                        if rec.canonical_id in used_visit_city:
                            continue
                        ok, _ = _passes_hard_safety_and_schedule(
                            rec,
                            target_city_key=leg.city_key,
                            iso_weekday=iso_wd,
                            slot=slot,
                            constraints=request.safety_constraints,
                            exclude_ids=request.exclude_ids,
                            is_dining_slot=False,
                        )
                        if not ok:
                            continue
                        sc = _soft_score(
                            rec,
                            preferences=request.soft_preferences,
                            constraints=request.safety_constraints,
                            must_include_set=must_set,
                            prev_entity=prev_ent,
                        )
                        feasible.append((sc, rec.canonical_id, idx))
                    if not feasible:
                        continue
                    feasible.sort(key=lambda t: (-t[0], t[1]))
                    _, chosen_cid, chosen_idx = feasible[0]
                    used_visit_city.add(chosen_cid)
                    prev_ent = record_pool[chosen_cid].entity
                    picks.append((slot, 'visit', chosen_idx))

                # Optional dining stop (only if feasible & passes dietary hard constraints!)
                if allow_dining_this_leg:
                    dining_slot = 'lunch' if 'morning' in visit_slots else 'dinner'
                    feasible_food: list[tuple[float, str, int]] = []
                    for idx, rec in enumerate(dining_records):
                        if rec.canonical_id in used_dining_city:
                            continue
                        ok, _ = _passes_hard_safety_and_schedule(
                            rec,
                            target_city_key=leg.city_key,
                            iso_weekday=iso_wd,
                            slot=dining_slot,
                            constraints=request.safety_constraints,
                            exclude_ids=request.exclude_ids,
                            is_dining_slot=True,
                        )
                        if not ok:
                            continue
                        sc = _soft_score(
                            rec,
                            preferences=request.soft_preferences,
                            constraints=request.safety_constraints,
                            must_include_set=must_set,
                            prev_entity=prev_ent,
                        )
                        feasible_food.append((sc, rec.canonical_id, idx))
                    if feasible_food:
                        feasible_food.sort(key=lambda t: (-t[0], t[1]))
                        _, food_cid, food_idx = feasible_food[0]
                        used_dining_city.add(food_cid)
                        picks.append((dining_slot, 'dining', food_idx))
                    elif (
                        request.safety_constraints.dietary_requirements
                        and not dietary_gap_noted
                    ):
                        dietary_gap_noted = True
                        notices.append(_DIETARY_NO_VERIFIED_VENUE_NOTICES[locale])

                if not picks:
                    violations.append(
                        GeoViolation(
                            code='DAY_INFEASIBLE_NO_VERIFIED_CANDIDATES',
                            day=day_no,
                            leg_no=leg.leg_no,
                            detail=f'No verified candidates satisfied all hard constraints for leg {leg.leg_no} day {day_no}.',
                        )
                    )
                    continue

                # Order slots chronologically within the day
                slot_order = {'morning': 0, 'lunch': 1, 'afternoon': 2, 'dinner': 3, 'evening': 4, 'night': 5, 'lodging': 6}
                picks.sort(key=lambda p: (slot_order.get(p[0], 9), p[2]))
                day_selections.append(CompactDaySelection(day=day_no, leg_no=leg.leg_no, picks=tuple(picks)))

        # Intercity transitions between strictly adjacent legs (NEVER fabricates train numbers!)
        if len(legs) > 1:
            for idx in range(len(legs) - 1):
                src_leg = legs[idx]
                dst_leg = legs[idx + 1]
                src_sl = shortlists[src_leg.leg_no]
                dst_sl = shortlists[dst_leg.leg_no]
                if not src_sl.hub_ids or not dst_sl.hub_ids:
                    violations.append(
                        GeoViolation(
                            code='TRANSIT_HUB_UNAVAILABLE',
                            day=src_leg.days[-1],
                            leg_no=src_leg.leg_no,
                            detail=f'Missing verified transit hub between leg {src_leg.leg_no} and leg {dst_leg.leg_no}.',
                        )
                    )
                    continue
                train_pair = request.verified_transits.get((src_leg.leg_no, dst_leg.leg_no))
                t_no = train_pair[0] if train_pair is not None else None
                t_ver = bool(train_pair[1]) if train_pair is not None else False
                # Place intercity transit on a declared 'transfer' gap day between legs if present, else leg seam day.
                transfer_gap_days = sorted(
                    d for d, kind in request.declared_gap_days.items()
                    if kind == 'transfer' and src_leg.days[-1] < d < dst_leg.days[0]
                )
                transit_day = transfer_gap_days[0] if transfer_gap_days else src_leg.days[-1]
                transits.append(
                    CompactTransitSelection(
                        day=transit_day,
                        from_leg_no=src_leg.leg_no,
                        to_leg_no=dst_leg.leg_no,
                        from_hub_index=0,
                        to_hub_index=0,
                        train_no=t_no,
                        train_evidence_verified=t_ver,
                    )
                )

        if violations:
            return None, (), violations, notices

        vec = CompactSelectionVector(pace=pace.level, days=tuple(day_selections), transits=tuple(transits))
        encoded = encode_compact_vector(vec)
        _, decoded_nodes = decode_compact_vector(
            encoded,
            shortlists,
            channels_by_canonical_id=request.candidate_channels,
            sold_out_ids=request.sold_out_ids,
        )
        return vec, decoded_nodes, violations, notices

    def _verify_cross_day_and_safety_invariants(
        self,
        *,
        request: DualTrackPlanRequest,
        legs: tuple[PlanLegSpec, ...],
        nodes: tuple[PlanNodeSpec, ...],
        record_pool: Mapping[str, Tier1PlaceRecord],
        scoped_registry: CanonicalGeoRegistry,
    ) -> list[GeoViolation]:
        """Defense-in-depth whole-plan verification across ALL days BEFORE emitting any block."""
        violations: list[GeoViolation] = []
        if request.mode == 'compare':
            return violations

        legs_by_no = {leg.leg_no: leg for leg in legs}
        covered_days_by_leg: dict[int, set[int]] = {leg.leg_no: set() for leg in legs}
        seen_playable_by_leg: dict[int, set[str]] = {leg.leg_no: set() for leg in legs}

        for node in nodes:
            if node.kind not in ('visit', 'dining', 'lodging'):
                continue
            if node.leg_no not in legs_by_no or not node.canonical_id:
                continue
            leg = legs_by_no[node.leg_no]
            covered_days_by_leg[leg.leg_no].add(node.day)

            # Cross-day duplicate prevention for visits & dining within the same leg
            if node.kind in ('visit', 'dining'):
                if node.canonical_id in seen_playable_by_leg[leg.leg_no]:
                    violations.append(
                        GeoViolation(
                            code='CROSS_DAY_DUPLICATE_PLACE',
                            day=node.day,
                            leg_no=leg.leg_no,
                            node_id=node.node_id,
                            canonical_id=node.canonical_id,
                            detail=f'Duplicate entity {node.canonical_id!r} scheduled across days in leg {leg.leg_no}.',
                        )
                    )
                seen_playable_by_leg[leg.leg_no].add(node.canonical_id)

            rec = record_pool.get(node.canonical_id)
            if rec is None:
                ent = scoped_registry.get(node.canonical_id)
                if ent is not None and not ent.belongs_to_city(leg.city_key):
                    leg_city = localized_city_name(leg.city_key, normalize_locale(request.locale))
                    violations.append(
                        GeoViolation(
                            code='ADMIN_PARENT_CHAIN_MISMATCH',
                            day=node.day,
                            leg_no=leg.leg_no,
                            node_id=node.node_id,
                            canonical_id=node.canonical_id,
                            detail=f'Entity {node.canonical_id!r} does not belong to leg {leg.leg_no} ({leg_city}).',
                        )
                    )
                continue

            # P0-2: Strict node.kind <-> rec.category enforcement (blocks mounting dining as visit!)
            allowed_cats = _ALLOWED_CATEGORIES_FOR_NODE_KIND.get(node.kind, frozenset())
            if rec.category not in allowed_cats:
                violations.append(
                    GeoViolation(
                        code='NODE_KIND_CATEGORY_MISMATCH',
                        day=node.day,
                        leg_no=leg.leg_no,
                        node_id=node.node_id,
                        canonical_id=node.canonical_id,
                        detail=(
                            f'Node kind {node.kind!r} cannot mount entity {node.canonical_id!r} '
                            f'of category {rec.category!r} (allowed: {sorted(allowed_cats)}).'
                        ),
                    )
                )
                continue

            iso_wd = _day_iso_weekday(request.start_date, node.day)
            ok, reason = _passes_hard_safety_and_schedule(
                rec,
                target_city_key=leg.city_key,
                iso_weekday=iso_wd,
                slot=node.slot,
                constraints=request.safety_constraints,
                exclude_ids=request.exclude_ids,
                is_dining_slot=(node.kind == 'dining' or rec.category == 'food'),
            )
            if not ok and reason is not None:
                violations.append(
                    GeoViolation(
                        code=reason,
                        day=node.day,
                        leg_no=leg.leg_no,
                        node_id=node.node_id,
                        canonical_id=node.canonical_id,
                        detail=f'Whole-plan safety/schedule check failed ({reason}) for {node.canonical_id} on day {node.day}.',
                    )
                )

        # Ensure every requested day in every leg has verified coverage (catches partial/dropped Day 3!)
        for leg in legs:
            for d in leg.days:
                if d not in covered_days_by_leg[leg.leg_no]:
                    violations.append(
                        GeoViolation(
                            code='MISSING_DAY_COVERAGE',
                            day=d,
                            leg_no=leg.leg_no,
                            detail=f'Leg {leg.leg_no} day {d} has zero verified playable nodes.',
                        )
                    )

        # P2-3: multi_leg mode MUST include a verified intercity transit node between every adjacent leg pair!
        if request.mode == 'multi_leg' and len(legs) > 1:
            transit_pairs = {
                (n.from_leg_no, n.to_leg_no)
                for n in nodes
                if n.kind == 'transit' and n.from_leg_no is not None and n.to_leg_no is not None
            }
            for idx in range(len(legs) - 1):
                src_no, dst_no = legs[idx].leg_no, legs[idx + 1].leg_no
                if (src_no, dst_no) not in transit_pairs:
                    violations.append(
                        GeoViolation(
                            code='MISSING_INTERCITY_TRANSIT',
                            leg_no=src_no,
                            detail=f'multi_leg plan missing required intercity transit node between leg {src_no} and leg {dst_no}.',
                        )
                    )
        return violations

    def _build_hard_filtered_render_registry(
        self,
        *,
        request: DualTrackPlanRequest,
        legs: tuple[PlanLegSpec, ...],
        nodes: tuple[PlanNodeSpec, ...],
        record_pool: Mapping[str, Tier1PlaceRecord],
        scoped_registry: CanonicalGeoRegistry,
    ) -> CanonicalGeoRegistry:
        """P0-1: Construct a hard-constraint-filtered registry for `validate_plan_projection`.

        Preserves every entity directly referenced by `nodes` (so cross-city/constraint violations on
        scheduled nodes are still accurately diagnosed) while strictly filtering all OTHER catalog
        entities so `render_verified_plan`'s `alternatives` / `share_card` / `emittable_blocks`
        can NEVER leak excluded, wheelchair-inaccessible, dietary-conflicting, or all-day-closed venues!
        """
        referenced_ids: set[str] = set()
        for n in nodes:
            if n.canonical_id:
                referenced_ids.add(n.canonical_id)
            if n.from_canonical_id:
                referenced_ids.add(n.from_canonical_id)
            if n.to_canonical_id:
                referenced_ids.add(n.to_canonical_id)
            referenced_ids.update(n.compare_canonical_ids)

        weekdays_by_city: dict[str, set[int]] = {}
        if request.start_date is not None:
            for leg in legs:
                wds = weekdays_by_city.setdefault(leg.city_key, set())
                for d in leg.days:
                    wd = _day_iso_weekday(request.start_date, d)
                    if wd is not None:
                        wds.add(wd)

        filtered_entities: dict[str, CanonicalGeoEntity] = {}
        for cid, ent in scoped_registry._entities.items():
            if cid in referenced_ids:
                filtered_entities[cid] = ent
                continue
            if cid in request.exclude_ids:
                continue
            rec = record_pool.get(cid) or self._catalog.get(cid)
            if rec is None:
                continue
            if request.safety_constraints.wheelchair_required and rec.mobility_barrier_level == 'high_steps_or_climb':
                continue
            if rec.category == 'food':
                ok_food, _ = _passes_hard_safety_and_schedule(
                    rec,
                    target_city_key=ent.city_key,
                    iso_weekday=None,
                    slot='lunch' if 'lunch' in rec.open_slots else next(iter(rec.open_slots), 'lunch'),
                    constraints=request.safety_constraints,
                    exclude_ids=request.exclude_ids,
                    is_dining_slot=True,
                )
                if not ok_food:
                    continue
            city_wds = weekdays_by_city.get(ent.city_key)
            if city_wds and all(not rec.is_open_on_weekday(wd) for wd in city_wds):
                continue
            filtered_entities[cid] = ent

        return CanonicalGeoRegistry(
            entities=filtered_entities,
            city_boxes=scoped_registry._city_boxes,
            geo_version=scoped_registry.geo_version,
            core_city_boxes=scoped_registry._core_city_boxes,
        )

    def _audit_rendered_hard_constraints_and_thoughts(
        self,
        *,
        request: DualTrackPlanRequest,
        legs: tuple[PlanLegSpec, ...],
        rendered: VerifiedPlanRender,
        record_pool: Mapping[str, Tier1PlaceRecord],
        safety_notices: Sequence[str],
    ) -> list[GeoViolation]:
        """Defense-in-depth post-render audit over ALL 6 surfaces (P0-1 + P1-4 hidden thought scan)."""
        violations: list[GeoViolation] = []
        weekdays_by_city: dict[str, set[int]] = {}
        if request.start_date is not None:
            for leg in legs:
                wds = weekdays_by_city.setdefault(leg.city_key, set())
                for d in leg.days:
                    wd = _day_iso_weekday(request.start_date, d)
                    if wd is not None:
                        wds.add(wd)

        all_rendered_ids = (
            set(rendered.verified_entity_ids)
            | {a['canonical_id'] for a in rendered.alternatives}
            | {s['canonical_id'] for s in rendered.share_card.get('stops', ())}
            | set(rendered.share_card.get('alternatives', ()))
            | {s['canonical_id'] for s in rendered.offline_card.get('stops', ())}
        )
        for cid in sorted(all_rendered_ids):
            if cid in request.exclude_ids:
                violations.append(
                    GeoViolation(
                        code='EXCLUDED_ENTITY_RENDER_LEAK',
                        canonical_id=cid,
                        detail=f'Excluded entity {cid!r} leaked into rendered surfaces.',
                    )
                )
                continue
            rec = record_pool.get(cid) or self._catalog.get(cid)
            if rec is None:
                continue
            if request.safety_constraints.wheelchair_required and rec.mobility_barrier_level == 'high_steps_or_climb':
                violations.append(
                    GeoViolation(
                        code='WHEELCHAIR_BARRIER_RENDER_LEAK',
                        canonical_id=cid,
                        detail=f'Wheelchair-excluded entity {cid!r} leaked into rendered surfaces.',
                    )
                )
            if rec.category == 'food':
                ok_f, reason = _passes_hard_safety_and_schedule(
                    rec,
                    target_city_key=rec.city_key,
                    iso_weekday=None,
                    slot='lunch' if 'lunch' in rec.open_slots else next(iter(rec.open_slots), 'lunch'),
                    constraints=request.safety_constraints,
                    exclude_ids=request.exclude_ids,
                    is_dining_slot=True,
                )
                if not ok_f:
                    violations.append(
                        GeoViolation(
                            code=f'DIETARY_RENDER_LEAK_{reason or "VIOLATION"}',
                            canonical_id=cid,
                            detail=f'Dietary-conflicting food entity {cid!r} leaked into rendered surfaces.',
                        )
                    )
            city_wds = weekdays_by_city.get(rec.city_key)
            if request.mode != 'compare' and city_wds and all(not rec.is_open_on_weekday(wd) for wd in city_wds):
                violations.append(
                    GeoViolation(
                        code='CLOSED_ENTITY_RENDER_LEAK',
                        canonical_id=cid,
                        detail=f'Closed entity {cid!r} leaked into rendered surfaces.',
                    )
                )

        # P1-4: Scan ALL 6 rendered surfaces + safety notices for hidden thinking leakage!
        for surface in (*rendered.all_rendered_text_surfaces(), *safety_notices):
            leaks = contains_hidden_thought_marker(surface)
            if leaks:
                violations.append(
                    GeoViolation(
                        code='HIDDEN_THOUGHT_LEAKAGE',
                        detail=f'Hidden thought marker leaked into rendered surface: {leaks}',
                    )
                )
                break
        # WS-1: Scan ALL user-visible text surfaces + safety notices for bare `CN_XXXXXX` internal codes!
        for surface in (*rendered.user_visible_text_surfaces(), *safety_notices):
            code_leaks = find_raw_city_codes(surface)
            if code_leaks:
                violations.append(
                    GeoViolation(
                        code='BARE_INTERNAL_CITY_CODE_LEAK',
                        detail=f'Detected {len(code_leaks)} bare internal city code(s) in user-visible text.',
                    )
                )
                break
        return violations

    def _validate_single_calendar_request(
        self,
        request: DualTrackPlanRequest,
        legs: tuple[PlanLegSpec, ...],
    ) -> list[GeoViolation]:
        """Early single-calendar hard timeline check (WS-1 P13–P19) before solving or calling Tier 2."""
        violations: list[GeoViolation] = []
        if not legs:
            return [GeoViolation(code='EMPTY_LEGS', detail='Plan must declare at least one leg.')]

        all_leg_days_set = {d for leg in legs for d in leg.days}
        valid_gap_days: dict[int, Literal['rest', 'transfer']] = {}
        for raw_d, raw_kind in request.declared_gap_days.items():
            if type(raw_d) is not int or raw_d < 1 or raw_kind not in ('rest', 'transfer') or raw_d in all_leg_days_set:
                violations.append(
                    GeoViolation(
                        code='INVALID_DECLARED_GAP_DAY',
                        day=raw_d if type(raw_d) is int else None,
                        detail=f'Invalid declared gap day {raw_d!r}: {raw_kind!r}.',
                    )
                )
            elif (
                raw_kind == 'transfer'
                and request.mode != 'compare'
                and not any(legs[i].days[-1] < raw_d < legs[i + 1].days[0] for i in range(len(legs) - 1))
            ):
                violations.append(
                    GeoViolation(
                        code='INVALID_DECLARED_GAP_DAY',
                        day=raw_d,
                        detail=f"Declared 'transfer' gap day {raw_d} must sit strictly between two adjacent legs.",
                    )
                )
            else:
                valid_gap_days[raw_d] = raw_kind

        # P17: Reject duplicate or unsorted days inside any single leg
        for leg in legs:
            if len(set(leg.days)) != len(leg.days) or list(leg.days) != sorted(leg.days):
                violations.append(
                    GeoViolation(
                        code='LEG_DUPLICATE_OR_UNSORTED_DAYS',
                        leg_no=leg.leg_no,
                        day=leg.days[0],
                        detail=f'Leg {leg.leg_no} has duplicate or unsorted days: {leg.days!r}.',
                    )
                )

        if request.mode == 'compare':
            return violations

        # P18: Whole itinerary must begin at Day 1 unless allow_fragment=True
        covered_days = all_leg_days_set | set(valid_gap_days.keys())
        min_day = min(covered_days)
        if not request.allow_fragment and (legs[0].days[0] != 1 or min_day != 1):
            violations.append(
                GeoViolation(
                    code='ITINERARY_MUST_START_AT_DAY_1',
                    leg_no=legs[0].leg_no,
                    day=legs[0].days[0],
                    detail=f'Whole itinerary must start at Day 1 (got Day {legs[0].days[0]}).',
                )
            )

        # P14: Leg dates must monotonically agree with route order
        for idx in range(len(legs) - 1):
            cur_leg = legs[idx]
            nxt_leg = legs[idx + 1]
            if cur_leg.days[-1] > nxt_leg.days[0]:
                violations.append(
                    GeoViolation(
                        code='LEG_DATES_OUT_OF_CHRONOLOGICAL_ORDER',
                        leg_no=nxt_leg.leg_no,
                        day=nxt_leg.days[0],
                        detail=(
                            f'Leg {cur_leg.leg_no} ends on Day {cur_leg.days[-1]} after '
                            f'leg {nxt_leg.leg_no} starts on Day {nxt_leg.days[0]}.'
                        ),
                    )
                )

        # P15: No undeclared calendar gap days across 1..D
        span_start = 1 if not request.allow_fragment else min_day
        span_end = max(covered_days)
        for d in range(span_start, span_end + 1):
            if d not in covered_days:
                violations.append(
                    GeoViolation(
                        code='UNDECLARED_CALENDAR_GAP_DAY',
                        day=d,
                        detail=f'Day {d} is missing without a declared rest or transfer day.',
                    )
                )

        # P16 (P1-1 + P0-2): Same-day multi-city collision & intercity feasibility guard across ALL paths
        # (both local deterministic solver AND selector_port paths; fail-closed when coords are missing!)
        legs_by_day: dict[int, list[PlanLegSpec]] = {}
        for leg in legs:
            for d in dict.fromkeys(leg.days):
                legs_by_day.setdefault(d, []).append(leg)

        norm_locale = normalize_locale(request.locale)
        for d, day_legs in sorted(legs_by_day.items()):
            if len(day_legs) <= 1:
                continue
            if not request.allow_same_day_transfer:
                day_cities = ', '.join(localized_city_name(l.city_key, norm_locale) for l in day_legs)
                violations.append(
                    GeoViolation(
                        code='SAME_DAY_MULTI_CITY_CONFLICT',
                        day=d,
                        leg_no=day_legs[1].leg_no,
                        detail=(
                            f'Day {d} assigns full schedules to multiple cities '
                            f'({day_cities}) without an authorized same-day split.'
                        ),
                    )
                )
                continue
            if len(day_legs) > 3:
                violations.append(
                    GeoViolation(
                        code='SAME_DAY_CAPACITY_EXCEEDED',
                        day=d,
                        detail=f'Day {d} cannot schedule {len(day_legs)} separate city legs without overlap.',
                    )
                )
                continue
            for k in range(len(day_legs) - 1):
                la, lb = day_legs[k], day_legs[k + 1]
                if la.city_key == lb.city_key:
                    continue
                c_a = city_center_coords(la.city_key)
                c_b = city_center_coords(lb.city_key)
                dist_km = _haversine_km(c_a[0], c_a[1], c_b[0], c_b[1]) if (c_a and c_b) else None
                has_ver_transit = bool(
                    request.verified_transits.get((la.leg_no, lb.leg_no), (None, False))[1]
                )
                if not has_ver_transit and (dist_km is None or dist_km > 300.0):
                    dist_desc = (
                        f'across ~{round(dist_km)} km'
                        if dist_km is not None
                        else 'between cities without verified coordinates'
                    )
                    violations.append(
                        GeoViolation(
                            code='SAME_DAY_INTERCITY_INFEASIBLE',
                            day=d,
                            leg_no=lb.leg_no,
                            detail=(
                                f'Same-day transfer on Day {d} {dist_desc} requires '
                                'verified fast transit evidence or separate travel days.'
                            ),
                        )
                    )
        return violations

    def _build_safety_notices(
        self,
        *,
        request: DualTrackPlanRequest,
        extra_notices: Sequence[str],
    ) -> tuple[str, ...]:
        locale = normalize_locale(request.locale)
        notices: list[str] = list(extra_notices)
        if request.safety_constraints.allergies:
            notices.append(_ALLERGY_CARD_NOTICES[locale])
        if request.safety_constraints.wheelchair_required:
            notices.append(_WHEELCHAIR_ACCESS_NOTICES[locale])
        return tuple(dict.fromkeys(notices))

    def _fail_closed_result(
        self,
        *,
        request: DualTrackPlanRequest,
        track: PlanningTrack,
        pace: PaceProfile,
        geo_version: str,
        violations: Sequence[GeoViolation],
        budget_receipts: Sequence[BudgetReceipt],
        tracker: TurnTelemetryTracker,
        compact_vector: str | None = None,
        defer_telemetry_emit: bool = False,
    ) -> DualTrackPlanResult:
        if not defer_telemetry_emit:
            tracker.record_event('stop', verified=False)
        record = tracker.finalize(outcome='verification_failed', close_terminal=not defer_telemetry_emit)
        return DualTrackPlanResult(
            plan_id=request.plan_id,
            track=track,
            streaming_policy=PLANNER_STREAMING_POLICY,
            downgraded_to_consult=False,
            verified=False,
            verified_block_count=0,
            violations=tuple(violations),
            pace_profile=pace,
            locale=normalize_locale(request.locale),
            geo_version=geo_version,
            catalog_version=self._catalog.catalog_version,
            compact_vector=compact_vector,
            compact_vector_tokens=estimate_token_count(compact_vector) if compact_vector else 0,
            verified_entities=(),
            rendered=None,
            emittable_blocks=(),
            safety_notices=(),
            budget_receipts=tuple(budget_receipts),
            telemetry=record,
        )

    def plan(
        self,
        request: DualTrackPlanRequest,
        *,
        telemetry: TurnTelemetryTracker | None = None,
        _defer_telemetry_emit: bool = False,
    ) -> DualTrackPlanResult:
        """Execute dual-track planning strictly under `VERIFY_BEFORE_EMIT` (whole-plan atomic gate)."""
        pace = extract_pace_profile_from_source(request.pace)
        track = self.select_track(request)
        tracker = telemetry or TurnTelemetryTracker(
            turn_id=f'plan:{request.plan_id}',
            region=request.region,
            intent='tier1_plan' if track == 'tier1_curated' else 'tier2_long_tail',
            track=track,
            mono_ns_clock=self._mono_ns_clock,
        )
        if tracker.picked_up_mono_ns is None:
            tracker.mark_picked_up()

        # Reject empty legs cleanly (fail-closed, never IndexError)
        if not request.legs:
            return self._fail_closed_result(
                request=request,
                track=track,
                pace=pace,
                geo_version=self._catalog.registry.geo_version,
                violations=(GeoViolation(code='EMPTY_LEGS', detail='Plan must declare at least one leg.'),),
                budget_receipts=(),
                tracker=tracker,
                defer_telemetry_emit=_defer_telemetry_emit,
            )

        # Normalize leg specs early with distinct validation codes (P2-3: INVALID_LEG_NO / INVALID_LEG_DAYS / INVALID_LEG_CITY_KEY)
        leg_input_violations: list[GeoViolation] = []
        normalized_legs: list[PlanLegSpec] = []
        for raw_leg in request.legs:
            if type(raw_leg.leg_no) is not int or raw_leg.leg_no < 1:
                leg_input_violations.append(
                    GeoViolation(
                        code='INVALID_LEG_NO',
                        detail=f'leg_no must be a positive integer, got {raw_leg.leg_no!r}.',
                    )
                )
                continue
            if not raw_leg.days or any(type(d) is not int or d < 1 for d in raw_leg.days):
                leg_input_violations.append(
                    GeoViolation(
                        code='INVALID_LEG_DAYS',
                        leg_no=raw_leg.leg_no,
                        detail=f'Leg {raw_leg.leg_no} days must be non-empty positive integers, got {raw_leg.days!r}.',
                    )
                )
                continue
            try:
                norm_ck = city_key_for_slug(raw_leg.city_key)
                normalized_legs.append(PlanLegSpec(leg_no=raw_leg.leg_no, city_key=norm_ck, days=tuple(raw_leg.days)))
            except ValueError:
                leg_input_violations.append(
                    GeoViolation(
                        code='INVALID_LEG_CITY_KEY',
                        leg_no=raw_leg.leg_no,
                        detail=f'Leg {raw_leg.leg_no} has an invalid city identifier.',
                    )
                )
        if leg_input_violations:
            return self._fail_closed_result(
                request=request,
                track=track,
                pace=pace,
                geo_version=self._catalog.registry.geo_version,
                violations=tuple(leg_input_violations),
                budget_receipts=(),
                tracker=tracker,
                defer_telemetry_emit=_defer_telemetry_emit,
            )
        legs = tuple(normalized_legs)

        # Single-calendar hard timeline pre-check (WS-1 P13–P19): fail closed BEFORE any solver/Tier 2 call!
        calendar_pre_violations = self._validate_single_calendar_request(request, legs)
        if calendar_pre_violations:
            return self._fail_closed_result(
                request=request,
                track=track,
                pace=pace,
                geo_version=self._catalog.registry.geo_version,
                violations=calendar_pre_violations,
                budget_receipts=(),
                tracker=tracker,
                defer_telemetry_emit=_defer_telemetry_emit,
            )

        scoped_registry: CanonicalGeoRegistry = self._catalog.registry
        record_pool: dict[str, Tier1PlaceRecord] = {
            cid: rec
            for leg in legs
            for rec in self._catalog.by_city(leg.city_key)
            for cid in (rec.canonical_id,)
        }
        budget_receipts: list[BudgetReceipt] = []

        # 1. Tier 2 Amap POI dynamic canonical whitelist acquisition (mandatory metering/budget gate!)
        if track == 'tier2_amap':
            if self._budget_gate is None:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='BUDGET_GATE_REQUIRED',
                            detail='Tier 2 Amap lookup requires an active MeteringBudgetGatePort; bypass forbidden.',
                        ),
                    ),
                    budget_receipts=(),
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
            if self._amap_port is None:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='AMAP_PORT_UNAVAILABLE',
                            detail='Tier 2 Amap lookup port unavailable; silent supplier switching is forbidden.',
                        ),
                    ),
                    budget_receipts=(),
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )

            amap_queries: list[tuple[str, str, str | None]] = []
            require_hub = request.mode == 'multi_leg' and len(legs) > 1
            for raw_leg, norm_leg in zip(request.legs, legs):
                min_visits = self._leg_min_curated_visits(request, norm_leg, pace)
                if raw_leg.custom_queries:
                    for q in raw_leg.custom_queries:
                        amap_queries.append((norm_leg.city_key, q, raw_leg.region_adcode))
                elif request.force_tier2 or not self._catalog.has_curated_itinerary_coverage(
                    norm_leg.city_key, min_visits=min_visits, require_hub=require_hub
                ):
                    # P1-2: force_tier2=True MUST genuinely execute metered Amap queries (never silently 0-call Tier 1!)
                    amap_queries.append((norm_leg.city_key, '景点', raw_leg.region_adcode))
                    amap_queries.append((norm_leg.city_key, '美食', raw_leg.region_adcode))
                    if len(legs) > 1:
                        amap_queries.append((norm_leg.city_key, '火车站', raw_leg.region_adcode))

            if not amap_queries:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='TIER2_EMPTY_QUERIES',
                            detail='Tier 2 track requires at least one metered Amap POI query; silent Tier 1 fallback forbidden.',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )

            client = Tier2MeteredAmapClient(port=self._amap_port, budget_gate=self._budget_gate)
            try:
                scoped_registry, tier2_records, _receipts = client.fetch_and_build_whitelist(
                    scope=request.scope,
                    run_id=request.run_id,
                    queries=amap_queries,
                    base_registry=self._catalog.registry,
                    official_gate=self._catalog.official_gate,
                    telemetry=tracker,
                    receipts_sink=budget_receipts,
                )
                record_pool.update(tier2_records)
            except BudgetGateDeniedError as exc:
                safe_reason = (
                    exc.reason
                    if isinstance(exc.reason, str) and re.fullmatch(r'[a-z0-9_]{1,48}', exc.reason)
                    else 'budget_denied'
                )
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='BUDGET_GATE_DENIED',
                            detail=f'Metering/budget gate denied Tier 2 Amap call: {safe_reason}',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
            except (AmapLookupError, SupplierStreamBrokenError, ValueError) as exc:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='TIER2_AMAP_LOOKUP_FAILED',
                            day=getattr(exc, 'day', None),
                            detail=f'Tier 2 Amap lookup failed ({type(exc).__name__}).',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )

        # 2. Build deterministic hard-filtered & soft-ranked shortlists
        with tracker.segment('pg'):
            shortlists = self._build_shortlists(
                legs=legs,
                record_pool=record_pool,
                constraints=request.safety_constraints,
                preferences=request.soft_preferences,
                must_include_set=frozenset(request.must_include_ids),
                exclude_ids=request.exclude_ids,
            )

        # 3. Solve via either optional single-hop selector port OR deterministic local solver
        compact_vector_str: str | None = None
        candidate_nodes: tuple[PlanNodeSpec, ...] = ()
        solver_violations: list[GeoViolation] = []
        extra_notices: list[str] = []

        if request.selector_port is not None:
            try:
                with tracker.segment('model_ttfb'):
                    raw_sel = request.selector_port.select_plan(
                        plan_id=request.plan_id,
                        legs=legs,
                        shortlists=shortlists,
                        pace=pace,
                        locale=normalize_locale(request.locale),
                    )
                if isinstance(raw_sel, str):
                    compact_vector_str = raw_sel
                    _, candidate_nodes = decode_compact_vector(
                        raw_sel,
                        shortlists,
                        channels_by_canonical_id=request.candidate_channels,
                        sold_out_ids=request.sold_out_ids,
                    )
                else:
                    candidate_nodes = tuple(raw_sel)
            except BudgetGateDeniedError as exc:
                safe_reason = (
                    exc.reason
                    if isinstance(exc.reason, str) and re.fullmatch(r'[a-z0-9_]{1,48}', exc.reason)
                    else 'budget_denied'
                )
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='BUDGET_GATE_DENIED',
                            detail=f'Upstream model supplier budget gate denied: {safe_reason}',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
            except SupplierStreamBrokenError as exc:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='SUPPLIER_STREAM_BROKEN',
                            day=exc.day,
                            detail='Upstream supplier stream disconnected before whole-plan verification.',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
            except CompactVectorDecodeError:
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='COMPACT_VECTOR_INVALID',
                            detail='Compact selection vector invalid or exceeded token budget.',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
            except Exception as exc:
                # P1-1: Never let TimeoutError/RuntimeError from selector_port crash unguarded; fail closed!
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='SELECTOR_PORT_FAILED',
                            detail=f'Selector port failed ({type(exc).__name__}).',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )
        else:
            try:
                vec, candidate_nodes, solver_violations, extra_notices = self._solve_deterministic_local(
                    request=request,
                    legs=legs,
                    pace=pace,
                    shortlists=shortlists,
                    record_pool=record_pool,
                    scoped_registry=scoped_registry,
                )
                if vec is not None:
                    compact_vector_str = encode_compact_vector(vec)
            except CompactVectorDecodeError:
                # P1-1: Catch unverified train numbers / >120-token overflow as clean fail-closed result!
                return self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=scoped_registry.geo_version,
                    violations=(
                        GeoViolation(
                            code='COMPACT_VECTOR_INVALID',
                            detail='Compact selection vector invalid or exceeded token budget.',
                        ),
                    ),
                    budget_receipts=budget_receipts,
                    tracker=tracker,
                    defer_telemetry_emit=_defer_telemetry_emit,
                )

        if solver_violations:
            return self._fail_closed_result(
                request=request,
                track=track,
                pace=pace,
                geo_version=scoped_registry.geo_version,
                violations=solver_violations,
                budget_receipts=budget_receipts,
                tracker=tracker,
                compact_vector=compact_vector_str,
                defer_telemetry_emit=_defer_telemetry_emit,
            )

        # 4. Whole-plan atomic VERIFY_BEFORE_EMIT validation across ALL days & legs!
        safety_notices = self._build_safety_notices(request=request, extra_notices=extra_notices)
        with tracker.segment('verify'):
            # P0-1: Hard-constraint-filtered render registry prevents unsafe/excluded leakage into alternatives/share_card!
            render_registry = self._build_hard_filtered_render_registry(
                request=request,
                legs=legs,
                nodes=candidate_nodes,
                record_pool=record_pool,
                scoped_registry=scoped_registry,
            )
            booking_meta_by_id = {
                cid: {
                    'rule_id': rec.official_booking.rule_id,
                    'checked_on': rec.official_booking.checked_on,
                    'review_days': rec.official_booking.review_days,
                    'has_place_booking_fact': rec.official_booking.has_place_booking_fact,
                }
                for cid, rec in record_pool.items()
            }
            hours_by_id = {cid: rec.hours_zh for cid, rec in record_pool.items()}
            proposal = PlanProjectionRequest(
                plan_id=request.plan_id,
                mode=request.mode,
                legs=legs,
                nodes=candidate_nodes,
                pace=pace.level,
                supplier_stream_broken=request.supplier_stream_broken,
                provider_error_day=request.provider_error_day,
                locale=normalize_locale(request.locale),
                declared_gap_days=request.declared_gap_days,
                allow_fragment=request.allow_fragment,
                reference_date=request.reference_date,
            )
            geo_validation: PlanValidationResult = validate_plan_projection(
                proposal,
                render_registry,
                official_gate=self._catalog.official_gate,
                reference_date=request.reference_date,
                booking_meta_by_id=booking_meta_by_id,
                hours_by_id=hours_by_id,
            )
            if (
                geo_validation.verified
                and geo_validation.rendered is not None
                and geo_validation.rendered.evidence_summary.get('dimensions', {}).get('booking') == 'stale'
            ):
                stale_notice = _BOOKING_STALENESS_NOTICES[geo_validation.rendered.locale]
                if stale_notice not in safety_notices:
                    safety_notices = (*safety_notices, stale_notice)
            planner_violations = self._verify_cross_day_and_safety_invariants(
                request=request,
                legs=legs,
                nodes=candidate_nodes,
                record_pool=record_pool,
                scoped_registry=scoped_registry,
            )
            post_render_violations: list[GeoViolation] = []
            if geo_validation.verified and geo_validation.rendered is not None:
                post_render_violations = self._audit_rendered_hard_constraints_and_thoughts(
                    request=request,
                    legs=legs,
                    rendered=geo_validation.rendered,
                    record_pool=record_pool,
                    safety_notices=safety_notices,
                )
            all_violations = (*geo_validation.violations, *planner_violations, *post_render_violations)

        if all_violations or not geo_validation.verified or geo_validation.rendered is None:
            return self._fail_closed_result(
                request=request,
                track=track,
                pace=pace,
                geo_version=scoped_registry.geo_version,
                violations=all_violations or (GeoViolation(code='VERIFICATION_FAILED', detail='Plan failed verification.'),),
                budget_receipts=budget_receipts,
                tracker=tracker,
                compact_vector=compact_vector_str,
                defer_telemetry_emit=_defer_telemetry_emit,
            )

        # 5. Single-Source Verified Emission (ALL 6 surfaces rendered from the exact same verified object set!)
        enriched_blocks: list[dict[str, Any]] = []
        for blk in geo_validation.emittable_blocks:
            block_copy = dict(blk)
            block_copy['track'] = track
            block_copy['streaming_policy'] = PLANNER_STREAMING_POLICY
            block_copy['catalog_version'] = self._catalog.catalog_version
            block_copy['pace'] = pace.level
            block_copy['safety_notices'] = list(safety_notices)
            if request.safety_constraints.allergies:
                block_copy['allergy_verified_safe'] = False
                block_copy['allergy_check_card_required'] = True
            enriched_blocks.append(block_copy)

        if not _defer_telemetry_emit:
            tracker.record_event(
                'verified_block',
                verified=True,
                tombstone=False,
                provenance_complete=True,
                text=geo_validation.rendered.title,
            )
            tracker.record_event('end', verified=True)
        record = tracker.finalize(outcome='verified', close_terminal=not _defer_telemetry_emit)

        return DualTrackPlanResult(
            plan_id=request.plan_id,
            track=track,
            streaming_policy=PLANNER_STREAMING_POLICY,
            downgraded_to_consult=False,
            verified=True,
            verified_block_count=len(enriched_blocks),
            violations=(),
            pace_profile=pace,
            locale=geo_validation.rendered.locale,
            geo_version=scoped_registry.geo_version,
            catalog_version=self._catalog.catalog_version,
            compact_vector=compact_vector_str,
            compact_vector_tokens=estimate_token_count(compact_vector_str) if compact_vector_str else 0,
            verified_entities=geo_validation.verified_entities,
            rendered=geo_validation.rendered,
            emittable_blocks=tuple(enriched_blocks),
            safety_notices=safety_notices,
            budget_receipts=tuple(budget_receipts),
            telemetry=record,
            evidence_summary=dict(geo_validation.rendered.evidence_summary),
        )

    def execute_and_emit_to_turn(
        self,
        *,
        engine: Any,
        scope: str,
        turn_id: str,
        request: DualTrackPlanRequest,
        emit_progress_status: bool = True,
        item_root_ids: Iterable[str] = (),
        rank_root_ids: Iterable[str] = (),
        provenance_complete: bool = True,
        require_epoch_match: bool = False,
        expected_epoch: int | None = None,
        telemetry: TurnTelemetryTracker | None = None,
    ) -> tuple[DualTrackPlanResult, list[StoredTurnEvent]]:
        """Execute dual-track planning and bridge strictly verified output into `V4TurnEngine` or `PgV4TurnStore`.

        P1-1 / Phase 3-B boundary guarantees:
        - Compatible with both in-memory `V4TurnEngine` and PG17-backed `PgV4TurnStore`.
        - Optional honest `status` event is emitted BEFORE planning (never counts toward `T_useful`).
        - Records `T_useful` on `tracker` ONLY after the turn store genuinely commits a non-fenced,
          non-tombstone `verified_block` (`provenance_complete=True` & zero denied-root hits).
        - On `DispatchBlockedError` or ANY emission failure, guarantees a fallback terminal `'stop'`
          carrying `execution_version='v4_harness'`, `fallback_to_legacy=False`, `supplier_switched=False`
          so the turn NEVER remains dangling with `terminal=False` and NEVER falls back to legacy chains.
        """
        track = self.select_track(request)
        tracker = telemetry or TurnTelemetryTracker(
            turn_id=turn_id,
            region=request.region,
            intent='tier1_plan' if track == 'tier1_curated' else 'tier2_long_tail',
            track=track,
            mono_ns_clock=self._mono_ns_clock,
        )
        if tracker.picked_up_mono_ns is None:
            tracker.mark_picked_up()
        emitted: list[StoredTurnEvent] = []
        item_roots = frozenset(str(r) for r in item_root_ids)
        rank_roots = frozenset(str(r) for r in rank_root_ids)

        def _read_fence_denied_roots() -> frozenset[str]:
            all_roots = (*item_roots, *rank_roots)
            read_fn = getattr(engine, 'read_fence_snapshot', None)
            if callable(read_fn):
                try:
                    snap = read_fn(scope, check_roots=all_roots)
                except TypeError:
                    snap = read_fn(scope)
                return frozenset(getattr(snap, 'denied_roots', ()))
            fence_obj = getattr(engine, 'fence', None)
            if fence_obj is not None and callable(getattr(fence_obj, 'snapshot', None)):
                snap = fence_obj.snapshot(scope)
                return frozenset(getattr(snap, 'denied_roots', ()))
            fetch_fn = getattr(engine, 'fetch_current_fence_state', None)
            if callable(fetch_fn):
                st = fetch_fn(scope, check_roots=all_roots)
                return frozenset(getattr(st, 'denied_root_ids', ()))
            return frozenset()

        def _fallback_stop_turn(reason_code: str, detail: str) -> None:
            try:
                stop_ev = engine.append_event(
                    scope,
                    turn_id,
                    'stop',
                    {
                        'outcome': 'dispatch_blocked',
                        'execution_version': 'v4_harness',
                        'fallback_to_legacy': False,
                        'supplier_switched': False,
                        'verified': False,
                        'verified_block_count': 0,
                        'violation_codes': [reason_code],
                        'detail': detail,
                        'preserved_capabilities': ['read', 'help', 'receipt', 'erasure'],
                    },
                    require_epoch_match=False,
                )
                emitted.append(stop_ev)
            except Exception:
                pass
            tracker.record_event('stop', verified=False)

        if emit_progress_status:
            status_ev = harness_streaming.status_event('place_search', locale=request.locale, stage='verify')
            tracker.record_event('status', text=status_ev.payload['text'])
            try:
                emitted.append(
                    engine.append_event(
                        scope,
                        turn_id,
                        'status',
                        dict(status_ev.payload),
                        require_epoch_match=require_epoch_match,
                        expected_epoch=expected_epoch,
                    )
                )
            except (DispatchBlockedError, Exception):
                safe_msg = 'Dispatch blocked by active privacy fence or memory epoch.'
                _fallback_stop_turn('DISPATCH_BLOCKED_ON_STATUS', safe_msg)
                pace = extract_pace_profile_from_source(request.pace)
                failed = self._fail_closed_result(
                    request=request,
                    track=track,
                    pace=pace,
                    geo_version=self._catalog.registry.geo_version,
                    violations=(GeoViolation(code='DISPATCH_BLOCKED', detail=safe_msg),),
                    budget_receipts=(),
                    tracker=tracker,
                    defer_telemetry_emit=True,
                )
                try:
                    engine.record_timing_segments(
                        scope, turn_id, t_model_ms=failed.telemetry.t_model_ms, segments=failed.telemetry.to_v4_turn_segments()
                    )
                except Exception:
                    pass
                return failed, emitted

        scoped_req = replace(request, scope=scope)
        result = self.plan(scoped_req, telemetry=tracker, _defer_telemetry_emit=True)

        try:
            with tracker.segment('commit'):
                new_events = engine.emit_verified_plan_result(
                    scope,
                    turn_id,
                    result,
                    item_root_ids=item_roots,
                    rank_root_ids=rank_roots,
                    provenance_complete=provenance_complete,
                    require_epoch_match=require_epoch_match,
                    expected_epoch=expected_epoch,
                    finalize=True,
                )
            emitted.extend(new_events)
        except (DispatchBlockedError, Exception):
            safe_msg = 'Dispatch blocked by active privacy fence or memory epoch.'
            _fallback_stop_turn('DISPATCH_BLOCKED', safe_msg)
            failed = self._fail_closed_result(
                request=request,
                track=result.track,
                pace=result.pace_profile,
                geo_version=result.geo_version,
                violations=(*result.violations, GeoViolation(code='DISPATCH_BLOCKED', detail=safe_msg)),
                budget_receipts=result.budget_receipts,
                tracker=tracker,
                compact_vector=result.compact_vector,
                defer_telemetry_emit=True,
            )
            try:
                engine.record_timing_segments(
                    scope, turn_id, t_model_ms=failed.telemetry.t_model_ms, segments=failed.telemetry.to_v4_turn_segments()
                )
            except Exception:
                pass
            return failed, emitted

        # Reconcile tracker milestones strictly with what the turn store actually accepted under the live fence!
        denied_roots = _read_fence_denied_roots()
        useful_committed = False
        for ev in new_events:
            if ev.event_type == 'verified_block':
                ev_items = frozenset(getattr(ev, 'item_root_ids', ())) | item_roots
                ev_ranks = frozenset(getattr(ev, 'rank_root_ids', ())) | rank_roots
                ev_complete = bool(provenance_complete and getattr(ev, 'provenance_complete', True))
                ev_fenced = (
                    not ev_complete
                    or bool(ev_items & denied_roots)
                    or bool(ev_ranks & denied_roots)
                )
                if ev_fenced:
                    tracker.record_event('verified_block', verified=True, tombstone=True, provenance_complete=ev_complete)
                else:
                    title_text = result.rendered.title if result.rendered is not None else 'verified_plan'
                    if tracker.record_event('verified_block', verified=True, tombstone=False, provenance_complete=True, text=title_text):
                        useful_committed = True
            elif ev.event_type in ('end', 'stop'):
                tracker.record_event(ev.event_type, verified=(ev.event_type == 'end'))

        if any(ev.event_type == 'stop' for ev in new_events):
            useful_committed = False

        final_record = tracker.finalize(outcome='verified' if useful_committed else 'verification_failed')
        if result.verified and not useful_committed:
            # Fenced / incomplete-provenance emission MUST NOT report verified useful output!
            result = replace(
                result,
                verified=False,
                verified_block_count=0,
                rendered=None,
                emittable_blocks=(),
                violations=(*result.violations, GeoViolation(code='EMISSION_FENCED_OR_INCOMPLETE_PROVENANCE', detail='Turn emission fenced or provenance incomplete.')),
                telemetry=final_record,
            )
        else:
            result = replace(result, telemetry=final_record)

        try:
            engine.record_timing_segments(
                scope,
                turn_id,
                t_model_ms=result.telemetry.t_model_ms,
                segments=result.telemetry.to_v4_turn_segments(),
            )
        except Exception:
            pass
        return result, emitted
