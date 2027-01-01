"""Unified zero-network local knowledge bridge for Text Harness (`lio_harness`) and Voice (`call_lio_tools`).

Centralizes read-only retrieval, turn-local geographic scoping, safety classification, and ADR-0018
official-only enforcement over:
  - 16-domain vertical China knowledge base (`domain_knowledge`, 4,676 entries) & `domain_kb_grounding`
  - 125-city / 3,438-place official catalog (`CanonicalGeoRegistry` & `cj_fact.places`)
  - 49 attraction booking rules / 30 ADR-0018 official-only venues (`cj_fact.attraction` & `match_official_only`)
  - 15-city / 39-route / 336-waypoint 8-language walking audio guides (`audio_guide` KB33 corpus)
  - 8-language city & venue synonym lexicon (`data/china_travel_8lang_synonyms.v1.json`)

Invariants:
  - 100% zero-network, zero-paid-API, read-only local data access.
  - Strict turn-local geo scoping (`resolve_turn_kb_cities`): historical `state.city` NEVER leaks across
    cities when the current turn names a city/corridor/attached entity or asks a city-agnostic question.
  - Strict evidence honesty: S1/S2 official facts vs S3 `<community_reference_data trust="S3_NON_OFFICIAL">`.
  - Strict ADR-0018 zero-commission boundary on all 30 official-only venues.
  - Zero user PII in traces or returned metadata.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from functools import lru_cache
import json
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any
import unicodedata
from zoneinfo import ZoneInfo

from cj_fact import attraction as cj_attraction
from cj_fact import places as cj_places
from cj_fact.policy import FactFailure

from . import _multilingual_lexicon as mlex
from . import audio_guide as ag_mod
from . import domain_kb_grounding as dk_grounding
from . import domain_knowledge as dk
from .commerce.affiliate.links import match_official_only
from .lio_v4_geo import CITY_META_BY_SLUG, DISTRICT_ADCODES, CanonicalGeoRegistry, OfficialExclusiveNeutralityGate
from .voice_lens_i18n import (
    ALLERGEN_CROSS_CONTAMINATION_I18N,
    OTC_NON_CLINICAL_WARNING_I18N,
    normalize_voice_lens_locale,
)

SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

# Grounding budgets & thresholds for Text Harness Section ⑥ pre-injection.
DEFAULT_TURN_KB_MAX_ENTRIES = 3
DEFAULT_TURN_KB_MAX_CHARS = 1800
MIN_GROUNDING_BM25_SCORE = 12.0

_SKIP_CHANNELS: frozenset[str] = frozenset(('program', 'fixed_only', 'legacy'))
_SKIP_INTENT_KEYS: frozenset[str] = frozenset(('trip_edit',))

_DATA_DIR = Path(__file__).resolve().parent / 'data'
_SYNONYMS_PATH = _DATA_DIR / 'china_travel_8lang_synonyms.v1.json'

# Reverse map from cj_fact.places city prefix (e.g. 'bj') -> places city slug ('beijing').
_PLACE_PREFIX_TO_CITY: Mapping[str, str] = MappingProxyType({
    prefix: city for city, prefix in cj_places.CITIES.items()
})

# Multi-city corridor / cluster expressions resolved directly in Priority ①.
# Ordered longest/most-specific first.
_MULTI_CITY_CLUSTERS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r'粤港澳大湾区|大湾区|\bgreater\s+bay\s+area\b|\bgba\b', re.IGNORECASE),
     ('guangzhou', 'shenzhen', 'zhuhai', 'foshan', 'hongkong', 'macau')),
    (re.compile(r'粤港澳', re.IGNORECASE),
     ('guangzhou', 'shenzhen', 'hongkong', 'macau')),
    (re.compile(r'长三角|江浙沪|\byangtze\s+(?:river\s+)?delta\b|\byrd\b', re.IGNORECASE),
     ('shanghai', 'hangzhou', 'suzhou', 'nanjing')),
    (re.compile(r'广佛(?:同城|线)?|\bguangfo\b|\bguangzhou[-/\s]+foshan\b', re.IGNORECASE),
     ('guangzhou', 'foshan')),
    (re.compile(r'苏杭|\bsuzhou[-/\s]+hangzhou\b', re.IGNORECASE),
     ('suzhou', 'hangzhou')),
    (re.compile(r'京津冀?', re.IGNORECASE),
     ('beijing', 'tianjin')),
    (re.compile(r'\bbeijing[-/\s]+tianjin\b', re.IGNORECASE),
     ('beijing', 'tianjin')),
    (re.compile(r'京沪|\bbeijing[-/\s]+shanghai\b', re.IGNORECASE),
     ('beijing', 'shanghai')),
    (re.compile(r'京广|\bbeijing[-/\s]+guangzhou\b', re.IGNORECASE),
     ('beijing', 'guangzhou')),
    (re.compile(r'成渝|川渝|\bchengdu[-/\s]+chongqing\b', re.IGNORECASE),
     ('chengdu', 'chongqing')),
    (re.compile(r'沪杭|\bshanghai[-/\s]+hangzhou\b', re.IGNORECASE),
     ('shanghai', 'hangzhou')),
    (re.compile(r'沪宁|\bshanghai[-/\s]+nanjing\b', re.IGNORECASE),
     ('shanghai', 'nanjing')),
    (re.compile(r'沪苏|\bshanghai[-/\s]+suzhou\b', re.IGNORECASE),
     ('shanghai', 'suzhou')),
    (re.compile(r'深港|\bshenzhen[-/\s]+hong\s*kong\b', re.IGNORECASE),
     ('shenzhen', 'hongkong')),
    (re.compile(r'港深|\bhong\s*kong[-/\s]+shenzhen\b', re.IGNORECASE),
     ('hongkong', 'shenzhen')),
    (re.compile(r'珠澳|\bzhuhai[-/\s]+macau\b', re.IGNORECASE),
     ('zhuhai', 'macau')),
    (re.compile(r'港澳|\bhong\s*kong[-/\s]+macau\b', re.IGNORECASE),
     ('hongkong', 'macau')),
    (re.compile(r'厦漳泉', re.IGNORECASE),
     ('xiamen', 'zhangzhou', 'quanzhou')),
)

# Case-sensitive IATA airport codes -> canonical domain-KB city slug.
_IATA_TO_CITY: Mapping[str, str] = MappingProxyType({
    'PEK': 'beijing',
    'PKX': 'beijing',
    'PVG': 'shanghai',
    'SHA': 'shanghai',
    'CAN': 'guangzhou',
    'SZX': 'shenzhen',
    'TFU': 'chengdu',
    'CTU': 'chengdu',
    'HKG': 'hongkong',
    'MFM': 'macau',
    'XMN': 'xiamen',
    'KMG': 'kunming',
    'XIY': 'xian',
    'HGH': 'hangzhou',
    'CKG': 'chongqing',
    'NKG': 'nanjing',
    'TAO': 'qingdao',
    'KWL': 'guilin',
    'HRB': 'harbin',
    'SYX': 'sanya',
    'HAK': 'haikou',
})
_IATA_RE = re.compile(r'(?<![A-Za-z0-9])(?:' + '|'.join(_IATA_TO_CITY) + r')(?![A-Za-z0-9])')

# Dish/street/dialect followers that prevent false city triggers (e.g. 南京路, 北京烤鸭, 青岛啤酒, 重庆火锅).
_ZH_NON_CITY_FOLLOWERS = (
    '路', '东路', '西路', '南路', '北路', '中路', '街', '大道', '大街', '河',
    '啤酒', '烤鸭', '米粉', '拉面', '小面', '火锅', '小吃', '菜', '话', '戏', '剧', '腔',
    '凉皮', '担担面', '热干面', '肉夹馍', '炸酱面', '盐水鸭', '炒饭', '牛肉面', '螺蛳粉',
    '小笼包', '烤冷面', '锅包肉', '肠粉', '早茶', '腊肉', '臭豆腐', '米线', '汤包', '生煎', '烤鱼',
)
_ZH_STILL_CITY_FOLLOWERS = ('街头', '街边', '门票', '菜市场')
_EN_NON_CITY_FOLLOWERS = (
    'road', 'street', 'avenue', 'river', 'duck', 'beer', 'cuisine', 'style',
    'opera', 'dialect', 'noodles', 'hotpot', 'hot pot',
)
_EN_STILL_CITY_FOLLOWERS = ('street food', 'street snack')

# Non-mainland Taipei Palace Museum spans masked in-place (equal length) so "台北故宫" NEVER matches Beijing,
# while genuine mainland queries like "从台湾去北京故宫怎么预约？" or "Visiting Beijing Palace Museum from Taiwan" still resolve!
_TAIPEI_PALACE_MASK_RE = re.compile(
    r'(?:台北|臺北|台湾|台灣)\s*(?:国立|國立)?\s*故[宫宮](?:博物院|博物馆|博物館)?|'
    r'(?:国立|國立)\s*故[宫宮]博物院\s*(?:台北|臺北)?(?:院区|院區)?|'
    r'\b(?:taipei\s+(?:national\s+)?palace\s+museum|national\s+palace\s+museum\s*(?:,?\s*(?:in\s+)?)?taipei)\b',
    re.IGNORECASE,
)

# Ambiguous short/common aliases skipped from free-text scanning unless matched via exact explicit form.
_FREE_TEXT_SKIP_ALIASES: frozenset[str] = frozenset((
    'nationwide', 'national', 'china', '全国', '中国', '中國',
    'mo', 'hk', 'can', 'alt', 'bar', 'art', 'mer', 'est', 'son', 'par', 'pas',
    'car', 'air', 'sin', 'con', 'por', 'sol', 'mar', 'pan', 'paz', 'luz', 'red', 'sur',
    'dos', 'mes', 'dia', 'una', 'las', 'los', 'del', 'ili', 'aba',
))

# Generic single-word / ambiguous venue tokens from `top60_venues` that MUST NEVER register as
# standalone venue triggers (prevents cross-city false positives & wrong AnswerBlock.v2 cards).
_GENERIC_VENUE_STOPWORDS: frozenset[str] = frozenset((
    'airport', 'station', 'terminal', 'railway', 'hsr', 'south', 'north', 'west', 'east',
    'lake', 'garden', 'tower', 'peak', 'tram', 'pearl', 'oriental', 'resort', 'studios',
    'universal', 'capital', 'disneyland', 'yu', 'hong', 'kong', 'victoria', 'colocation',
    'museum', 'park', 'palace', 'temple', 'square', 'bridge', 'island', 'ferry', 'gate',
    'hall', 'center', 'centre', 'city', 'river', 'mountain', 'hill', 'wall', 'cableway',
    'zoo', 'market', 'street', 'road', 'metro', 'subway', 'train', 'bus', 'port', 'pier',
    'wharf', 'cruise', 'walk', 'tour', 'show', 'cave', 'caves', 'ruins', 'mausoleum',
    'memorial', 'university', 'campus', 'canton', 'kowloon', 'tianfu', 'baiyun', 'baoan',
))

# Non-Hangzhou homonymous West Lakes that must NOT match Hangzhou's bare "西湖" / "West Lake".
_NON_HANGZHOU_WEST_LAKE_RE = re.compile(
    r'(?:惠州|福州|颍州|扬州|许昌|潮州|汝南|雷州|桂林|大理)西湖|瘦西湖|'
    r'\b(?:slender|huizhou|fuzhou|yangzhou|yingzhou)\s+west\s+lake\b',
    re.IGNORECASE,
)

# 8-language deictic / local-reference cues that allow Priority ③ fallback to `state.city`.
# Strictly excludes bare "there" ("Is there WiFi...") and bare "local" ("buy a local SIM") to prevent cross-city leaks.
_DEICTIC_LOCAL_RE = re.compile(
    r'(?:'
    r'这里|这边|这儿|那里|那边|那儿|当地|本地|附近|周边|周围|这附近|这个城市|这座城市|本市|城里|市区|'
    r'这家|这个(?:景点|博物馆|地方|展馆|公园|寺庙|景区)|那个(?:景点|博物馆|地方|展馆|公园)|'
    r'它(?:周一|周二|周三|周四|周五|周六|周日|今天|明天|几点|需要|要不|开不开|闭馆)|'
    r'\b(?:here|around here|near(?:by| me| here)|in town|this city|that city|'
    r'this place|that place|this museum|the museum|this venue|'
    r'(?:get|go|walk|ride|drive|travel)\s+there|(?:open|closed)\s+there|'
    r'is it (?:open|closed)|does it (?:open|close|require|need))\b|'
    r'\b(?:ici|là-bas|la-bas|sur place|dans cette ville|à proximité|a proximite|tout près|est-ce ouvert|est-ce fermé)\b|'
    r'\b(?:hier|dort|vor ort|in der nähe|in dieser stadt|montags geschlossen)\b|'
    r'ここ|そこ|現地|近く|周辺|この街|この都市|'
    r'여기|거기|현지|근처|주변|이\s*도시|'
    r'\b(?:здесь|тут|там|рядом|поблизости|в\s+этом\s+городе)\b|'
    r'\b(?:aquí|aqui|allí|alli|cerca|alrededor|en esta ciudad|está abierto|cierra los lunes)\b'
    r')',
    re.IGNORECASE,
)

# Linear-time, ReDoS-safe low-information greetings / bare acknowledgements (P0-1: zero nested/overlapping quantifiers).
_LOW_INFO_MAX_CHARS = 64
_LOW_INFO_SPLIT_RE = re.compile(r'[\s,，!！。.~～?？、…]+')
_LOW_INFO_SINGLE_RE = re.compile(
    r'^(?:'
    r'hi+|hey+|hello+|yo+|hola|bonjour|salut|hallo|servus|moin|privet|привет|здравствуйте|'
    r'こんにちは|こんばんは|おはよう|ありがとう(?:ございます)?|안녕하세요|감사합니다|고마워요|'
    r'你好|您好|哈喽|嗨|早安|早上好|晚上好|谢谢(?:你|啦|了)?|多谢|感谢|好的|好哒|好滴|行|嗯+|哦+|收到|明白|知道了|没事了|再见|拜拜|哈哈+|呵呵+|'
    r'ok(?:ay)?|k|thx|thanks?|thank|you|so|much|a|lot|got|it|understood|sounds|good|great|cool|nice|sure|yep|yeah|yes|no|nope|bye|goodbye|see|there|morning|afternoon|evening|'
    r'merci|beaucoup|danke|sch[öo]n|gracias|спасибо|понял\w*'
    r')$',
    re.IGNORECASE,
)
_LOW_INFO_PHRASES: frozenset[str] = frozenset((
    'hi there', 'hello there', 'good morning', 'good afternoon', 'good evening',
    'thank you', 'thank you so much', 'thank you very much', 'thanks a lot', 'thanks so much',
    'got it', 'ok got it', 'ok got it thanks', 'okay thanks', 'ok thanks', 'sounds good', 'see you',
    'merci beaucoup', 'danke schön', 'danke schon',
))
_ZH_ACK_PIECES: tuple[str, ...] = tuple(sorted(
    ('好的', '好哒', '好滴', '谢谢你', '谢谢啦', '谢谢了', '谢谢', '多谢', '感谢', '收到', '明白',
     '知道了', '你好', '您好', '哈喽', '早安', '早上好', '晚上好', '没事了', '再见', '拜拜',
     '哈哈', '呵呵', '嗯', '哦', '行', '嗨'),
    key=len,
    reverse=True,
))

# Priority city scan order for cross-city place searches when no city is specified.
_PRIORITY_PLACE_CITIES: tuple[str, ...] = (
    'beijing', 'shanghai', 'xian', 'chengdu', 'guangzhou', 'hangzhou', 'suzhou',
    'hongkong', 'macau', 'chongqing', 'guilin', 'nanjing', 'zhangjiajie', 'lijiang', 'harbin',
)

# County/sub-city -> prefecture place-pack mapping for shared-prefecture filtering (RT-23).
_SHARED_PREFECTURE_CITY_MAP: Mapping[str, str] = MappingProxyType({
    'dujiangyan': 'chengdu',
    'guanghan': 'chengdu',
    'deyang': 'chengdu',
    'yangshuo': 'guilin',
})

# Extra unambiguous official/disambiguation venue aliases so longest-span consuming resolution wins across all 8 languages.
_EXTRA_VENUE_ALIASES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    'beijing.prince-gong-mansion': ("Prince Kung's Palace Museum",),
    'lijiang.jade-dragon-snow-mountain-cableway': ('冰川公园大索道', 'Yulong Glacier Park Cableway'),
    'xiamen.gulangyu-ferry': ('厦门轮渡码头', 'Xiamen Ferry Terminal'),
    'hongkong.palace-museum': (
        '香港故宫文化博物馆', '香港故宫', '香港故宮文化博物館', '香港故宮博物館', '香港故宮博物院', '香港故宮',
        'Hong Kong Palace Museum', 'HKPM',
        '홍콩 고궁박물관', '홍콩고궁박물관', '홍콩 고궁문화박물관', '홍콩 고궁 문화 박물관', '홍콩 고궁박물원', '홍콩고궁박물원', '홍콩 고궁', '홍콩고궁',
        'Musée du Palais de Hong Kong', 'Musee du Palais de Hong Kong', 'Musée du Palais culturel de Hong Kong',
        'Museo del Palacio de Hong Kong', 'Museo del Palacio Cultural de Hong Kong',
        'Гонконгский музей Гугун', 'Гонконгского музея Гугун', 'Гонконгском музее Гугун',
        'Музей Гугун в Гонконге', 'Музея Гугун в Гонконге', 'Музее Гугун в Гонконге',
        'Гонконгский музей дворца Гугун', 'Гонконгский Гугун',
        'Hongkong-Palastmuseum', 'Hongkong Palastmuseum', 'Palastmuseum Hongkong',
        'Palastmuseum Hong Kong', 'Hong Kong Palastmuseum',
    ),
})


def get_audio_guide_cities(root: Path | None = None) -> tuple[str, ...]:
    """Dynamically derive covered audio-guide city slugs from the loaded KB33 corpus (RT-24)."""
    corpus = get_audio_guide_corpus() if root is None else ag_mod.load_kb33_audio_guide_corpus(root=root)
    return tuple(sorted(corpus.city_packs.keys()))


def __getattr__(name: str) -> Any:
    if name == 'AUDIO_GUIDE_CITIES':
        return get_audio_guide_cities()
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def _strip_controls(text: str) -> str:
    cleaned = ''.join(' ' if ch in '\r\n\t\v\f\u0085\u2028\u2029' else ch for ch in text)
    cleaned = ''.join(ch for ch in cleaned if unicodedata.category(ch) not in ('Cc', 'Cf'))
    return ' '.join(cleaned.split())


def _is_cjk_char(ch: str) -> bool:
    code = ord(ch)
    return (0x4E00 <= code <= 0x9FFF) or (0x3400 <= code <= 0x4DBF) or (0x3040 <= code <= 0x30FF) or (0xAC00 <= code <= 0xD7AF)


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == '_'


# ---------------------------------------------------------------------------
# Process-Level Cached Data Loaders (Zero Network, Read-Only)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def get_geo_registry() -> CanonicalGeoRegistry:
    """Return the cached 125-city / 3,438-place CanonicalGeoRegistry."""
    return CanonicalGeoRegistry.load_default()


@lru_cache(maxsize=128)
def get_places_city_doc(city_slug: str) -> dict[str, Any]:
    """Return the cached `cj_fact.places` document for a canonical places city slug."""
    return cj_places.load_city(city_slug)


@lru_cache(maxsize=1)
def get_booking_rules() -> dict[str, Any]:
    """Return the cached 49-venue `attraction_booking_rules.v1.json` document."""
    return cj_attraction.load_rules()


def load_booking_rules(booking_rules_path: Path | None = None) -> dict[str, Any]:
    """Load booking rules (process-cached for default path, fresh for custom test path)."""
    if booking_rules_path is not None:
        return cj_attraction.load_rules(booking_rules_path)
    return get_booking_rules()


@lru_cache(maxsize=1)
def get_official_exclusive_gate() -> OfficialExclusiveNeutralityGate:
    """Return the cached 42-venue ADR-0018 OfficialExclusiveNeutralityGate bound to CanonicalGeoRegistry."""
    return OfficialExclusiveNeutralityGate.load_default(registry=get_geo_registry())


@lru_cache(maxsize=1)
def get_audio_guide_corpus() -> ag_mod.KB33AudioGuideCorpus:
    """Return the cached 20-city / 44-route / 372-waypoint 8-lang KB33 audio guide corpus."""
    return ag_mod.load_kb33_audio_guide_corpus()


@dataclass(frozen=True)
class _GeoLexiconTables:
    # Exact alias (casefolded) -> canonical domain-KB city slug.
    alias_to_kb_slug: Mapping[str, str]
    # CJK / Kana / Hangul aliases sorted longest-first for free-text scanning.
    cjk_city_aliases: tuple[tuple[str, str], ...]
    # Latin / Cyrillic aliases sorted longest-first for word-boundary free-text scanning.
    latin_city_aliases: tuple[tuple[str, str], ...]
    # Venue alias (casefolded) -> (city_kb_slug, place_id, rule_id)
    venue_aliases: tuple[tuple[str, str, str | None, str | None], ...]
    # Adcode (6-digit) -> canonical domain-KB city slug.
    adcode_to_kb_slug: Mapping[str, str]


@lru_cache(maxsize=1)
def _load_geo_lexicon_tables() -> _GeoLexiconTables:
    alias_to_kb: dict[str, str] = {}
    blocked_all: set[str] = set(_FREE_TEXT_SKIP_ALIASES)
    for vals in mlex._BLOCKED_SURFACES.values():
        blocked_all.update(v.casefold() for v in vals)

    def _canonical_kb(slug: str) -> str:
        s = slug.strip().casefold().replace('-', '_').replace(' ', '_')
        if s in ('hong_kong', 'hongkong'):
            return 'hongkong'
        return dk._CITY_ALIASES.get(s, s)

    def _register_alias(alias: str, kb_slug: str) -> None:
        if not isinstance(alias, str):
            return
        cleaned = unicodedata.normalize('NFC', alias).strip()
        if not cleaned:
            return
        folded = cleaned.casefold()
        if folded in ('nationwide', 'national', 'china', '全国', '中国', '中國'):
            return
        alias_to_kb.setdefault(folded, kb_slug)
        compact = folded.replace("'", '').replace('’', '').replace('-', '').replace(' ', '')
        if len(compact) >= 3:
            alias_to_kb.setdefault(compact, kb_slug)

    # 1. Domain KB aliases (authoritative slugs across 16 vertical domains)
    for raw_alias, canonical in dk._CITY_ALIASES.items():
        if canonical == 'nationwide':
            continue
        _register_alias(raw_alias, canonical)

    # 2. CanonicalGeoRegistry 125-city metadata + adcode map (including 8-lang city names & district adcodes)
    adcode_to_kb: dict[str, str] = {}
    for slug, meta in CITY_META_BY_SLUG.items():
        kb_slug = _canonical_kb(meta.slug)
        if meta.city_adcode:
            adcode_to_kb[meta.city_adcode] = kb_slug
        for d_adcode in DISTRICT_ADCODES.get(slug, {}).values():
            if isinstance(d_adcode, str) and d_adcode:
                adcode_to_kb.setdefault(d_adcode, kb_slug)
        _register_alias(meta.slug, kb_slug)
        for localized_name in meta.names.values():
            _register_alias(localized_name, kb_slug)

    # Pre-index canonical place_id by official-exclusive rule_id so every official-exclusive venue resolves to a real place_id.
    rule_to_pid: dict[str, str] = {}
    try:
        gate = get_official_exclusive_gate()
        for v in gate.venues:
            if v.canonical_place_ids:
                rule_to_pid[v.rule_id] = v.canonical_place_ids[0]
    except Exception:
        pass

    def _register_venue_alias(nm: str, kb_slug: str, pid: str | None, rid: str | None) -> None:
        if not isinstance(nm, str) or len(nm.strip()) < 2:
            return
        nfc = unicodedata.normalize('NFC', nm.strip())
        t2s = mlex.fold_traditional_to_simplified(nfc)
        for variant in (nfc, t2s):
            nf = variant.casefold().replace('’', "'")
            if (
                len(nf) < 2
                or nf in blocked_all
                or nf in _GENERIC_VENUE_STOPWORDS
                or nf in alias_to_kb
                or (nf.isascii() and len(nf) <= 2)
            ):
                continue
            venue_map.setdefault(nf, (kb_slug, pid, rid))

    # 3. 8-language lexicon `china_travel_8lang_synonyms.v1.json` (`cities_100` + `top60_venues`)
    venue_map: dict[str, tuple[str, str | None, str | None]] = {}
    if _SYNONYMS_PATH.is_file():
        raw_doc = json.loads(_SYNONYMS_PATH.read_text(encoding='utf-8'))
        for item in raw_doc.get('cities_100') or ():
            kb_slug = _canonical_kb(str(item.get('domain_kb_slug') or item.get('slug') or ''))
            if not kb_slug:
                continue
            for field in ('slug', 'domain_kb_slug', 'name_en', 'name_zh'):
                val = item.get(field)
                if isinstance(val, str):
                    _register_alias(val, kb_slug)
            for list_field in ('aliases_en', 'aliases_zh', 'ko', 'ru', 'ja', 'de', 'fr', 'es'):
                for val in item.get(list_field) or ():
                    if isinstance(val, str):
                        _register_alias(val, kb_slug)
        for v in raw_doc.get('top60_venues') or ():
            kb_slug = _canonical_kb(str(v.get('domain_kb_city_slug') or v.get('city_slug') or ''))
            pid = str(v['place_id']) if isinstance(v.get('place_id'), str) and v['place_id'].strip() else None
            rid = str(v['rule_id']) if isinstance(v.get('rule_id'), str) and v['rule_id'].strip() else None
            if pid is None and rid is not None:
                pid = rule_to_pid.get(rid)
            names: list[str] = []
            for f in ('canonical_en', 'canonical_zh'):
                if isinstance(v.get(f), str) and v[f].strip():
                    names.append(v[f].strip())
            for lf in ('aliases_en', 'aliases_zh', 'ko', 'ru', 'ja', 'de', 'fr', 'es'):
                for val in v.get(lf) or ():
                    if isinstance(val, str) and val.strip():
                        names.append(val.strip())
            if rid is not None:
                names.extend(_EXTRA_VENUE_ALIASES.get(rid, ()))
            for nm in names:
                _register_venue_alias(nm, kb_slug, pid, rid)

    # 4. Also index all booking rules for venue -> (city, place_id, rule_id) lookup
    try:
        rules_doc = get_booking_rules()
        for rule in rules_doc.get('rules') or ():
            rid = str(rule['id'])
            city_raw = str(rule.get('city', {}).get('en') or rule.get('city', {}).get('zh') or '')
            raw_lookup = alias_to_kb.get(city_raw.casefold())
            if raw_lookup:
                kb_slug = _canonical_kb(raw_lookup)
            else:
                # Fall back to canonical city prefix of rule_id (e.g. 'deyang.sanxingdui-museum' -> 'deyang').
                kb_slug = _canonical_kb(rid.split('.', 1)[0])
            pid = rule_to_pid.get(rid)
            for nm in (
                rule['name'].get('zh', ''),
                rule['name'].get('en', ''),
                *(rule.get('aliases') or ()),
                *_EXTRA_VENUE_ALIASES.get(rid, ()),
            ):
                _register_venue_alias(nm, kb_slug, pid, rid)
    except Exception:
        pass

    # Partition aliases for fast, false-positive-free free-text scanning.
    cjk_list: list[tuple[str, str]] = []
    latin_list: list[tuple[str, str]] = []
    for alias, kb_slug in alias_to_kb.items():
        if alias in blocked_all:
            continue
        if any(_is_cjk_char(ch) for ch in alias):
            if len(alias) >= 2:
                cjk_list.append((alias, kb_slug))
        else:
            if len(alias) >= 3:
                latin_list.append((alias, kb_slug))

    cjk_list.sort(key=lambda item: (-len(item[0]), item[0]))
    latin_list.sort(key=lambda item: (-len(item[0]), item[0]))
    venue_list = tuple(sorted(
        ((k, v[0], v[1], v[2]) for k, v in venue_map.items()),
        key=lambda item: (-len(item[0]), item[0]),
    ))

    return _GeoLexiconTables(
        alias_to_kb_slug=MappingProxyType(alias_to_kb),
        cjk_city_aliases=tuple(cjk_list),
        latin_city_aliases=tuple(latin_list),
        venue_aliases=venue_list,
        adcode_to_kb_slug=MappingProxyType(adcode_to_kb),
    )


# ---------------------------------------------------------------------------
# City Normalization & Turn-Local Geographic Scoping
# ---------------------------------------------------------------------------


def normalize_kb_city_slug(raw_city: object | None) -> str | None:
    """Normalize a City dataclass, CityReference, adcode, or 8-lang city string to a domain-KB slug."""
    if raw_city is None:
        return None
    tables = _load_geo_lexicon_tables()

    # Handle City / CityReference / Mapping objects carrying adcode or name
    adcode = getattr(raw_city, 'adcode', None)
    if adcode is None and isinstance(raw_city, Mapping):
        adcode = raw_city.get('adcode')
    if isinstance(adcode, str) and adcode.strip() in tables.adcode_to_kb_slug:
        return tables.adcode_to_kb_slug[adcode.strip()]

    name_candidates: list[str] = []
    if isinstance(raw_city, str):
        name_candidates.append(raw_city)
    elif isinstance(raw_city, Mapping):
        for k in ('city', 'slug', 'name', 'name_en', 'name_zh'):
            if isinstance(raw_city.get(k), str):
                name_candidates.append(raw_city[k])
    else:
        for attr in ('city_slug', 'slug', 'name', 'name_en', 'name_zh'):
            val = getattr(raw_city, attr, None)
            if isinstance(val, str):
                name_candidates.append(val)

    for cand in name_candidates:
        cleaned = unicodedata.normalize('NFC', _strip_controls(cand))
        if not cleaned:
            continue
        if cleaned in tables.adcode_to_kb_slug:
            return tables.adcode_to_kb_slug[cleaned]
        folded = cleaned.casefold()
        if folded in tables.alias_to_kb_slug:
            return tables.alias_to_kb_slug[folded]
        # Strip trailing Chinese 市 / 地区 suffix
        if cleaned.endswith('市') and len(cleaned) >= 3:
            stripped = cleaned[:-1].casefold()
            if stripped in tables.alias_to_kb_slug:
                return tables.alias_to_kb_slug[stripped]
        compact = folded.replace("'", '').replace('’', '').replace('-', '').replace(' ', '')
        if compact in tables.alias_to_kb_slug:
            return tables.alias_to_kb_slug[compact]
    return None


def normalize_places_city_slug(raw_city: object | None) -> str | None:
    """Normalize any city input to a canonical `cj_fact.places` 125-city slug (or None)."""
    if raw_city is None:
        return None
    if isinstance(raw_city, str) and raw_city.strip():
        direct = raw_city.strip().lower().replace("'", '').replace('-', '').replace(' ', '')
        if direct in cj_places.CITIES:
            return direct
    kb_slug = normalize_kb_city_slug(raw_city)
    if kb_slug is None:
        return None
    if kb_slug == 'hong_kong':
        return 'hongkong'
    if kb_slug in cj_places.CITIES:
        return kb_slug
    compact = kb_slug.replace('_', '')
    if compact in cj_places.CITIES:
        return compact
    # Shared-prefecture fallback for county/satellite cities without a separate place pack (e.g. deyang/guanghan -> chengdu).
    mapped = _SHARED_PREFECTURE_CITY_MAP.get(kb_slug) or _SHARED_PREFECTURE_CITY_MAP.get(compact)
    if mapped and mapped in cj_places.CITIES:
        return mapped
    return None


def normalize_audio_guide_city_slug(raw_city: object | None, *, root: Path | None = None) -> str | None:
    """Normalize any city input to one of the dynamically loaded KB33 audio-guide city slugs (or None)."""
    places_slug = normalize_places_city_slug(raw_city)
    if places_slug is None:
        return None
    if places_slug in get_audio_guide_cities(root=root):
        return places_slug
    return None


def _is_cjk_non_city_occurrence(folded_t2s: str, start: int, end: int) -> bool:
    """Skip street/dish/botanical/opera occurrences on the SAME coordinate system as `start`/`end` (P1-3, P1-4)."""
    rest = folded_t2s[end:]
    if rest.startswith(_ZH_NON_CITY_FOLLOWERS) and not rest.startswith(_ZH_STILL_CITY_FOLLOWERS):
        return True
    # Guard botanical/dish compound "上海青" (bok choy) while keeping "上海青年..." intact.
    if folded_t2s[start:end] == '上海' and rest.startswith('青') and not rest.startswith('青年'):
        return True
    # Guard 台北故宫 / 台湾
    if start > 0 and folded_t2s[max(0, start - 2):start] in ('台北', '台湾'):
        return True
    return False


def _is_latin_non_city_occurrence(folded_text: str, start: int, end: int) -> bool:
    """Enforce word boundaries and skip English dish/street phrases like 'Beijing duck', 'Nanjing Road'."""
    if start > 0 and _is_word_char(folded_text[start - 1]):
        return True
    if end < len(folded_text) and _is_word_char(folded_text[end]):
        return True
    rest = folded_text[end:].lstrip()
    for follower in _EN_NON_CITY_FOLLOWERS:
        if rest.startswith(follower):
            after = rest[len(follower):]
            if not after or not _is_word_char(after[0]):
                if not any(rest.startswith(ok) for ok in _EN_STILL_CITY_FOLLOWERS):
                    return True
    return False


def _scan_known_venues_with_spans(
    text: str,
) -> tuple[list[tuple[int, int, str, str | None, str | None]], list[bool]]:
    """Longest-span consuming venue entity resolution on unified T2S+casefold coordinates (RT-03).

    Returns `(hits, consumed_mask)` where each hit is `(start, end, city_kb_slug, place_id, rule_id)`
    ordered left-to-right by `start`, and `consumed_mask` marks every character span already consumed
    by a matched concrete venue (e.g. `香港故宫文化博物馆` consumes `香港`+`故宫`, `中山陵` consumes `中山`).
    """
    cleaned = unicodedata.normalize('NFC', _strip_controls(text))[:dk.MAX_QUERY_CHARS]
    if not cleaned:
        return [], []
    t2s_cleaned = mlex.fold_traditional_to_simplified(cleaned)
    folded = t2s_cleaned.casefold().replace('’', "'")
    consumed = [False] * len(folded)

    # Mask non-mainland Taipei Palace Museum spans and non-Hangzhou homonymous West Lakes with equal-length spaces
    # so span indices remain exact while mainland venues mentioned alongside Taiwan (e.g. "从台湾去北京故宫") still resolve!
    masked_folded = _TAIPEI_PALACE_MASK_RE.sub(lambda m: ' ' * len(m.group(0)), folded)
    masked_folded = _NON_HANGZHOU_WEST_LAKE_RE.sub(lambda m: ' ' * len(m.group(0)), masked_folded)
    tables = _load_geo_lexicon_tables()
    raw_hits: list[tuple[int, int, str, str | None, str | None]] = []
    for alias, kb_slug, pid, rid in tables.venue_aliases:
        idx = masked_folded.find(alias)
        while idx >= 0:
            end = idx + len(alias)
            if not any(consumed[idx:end]):
                word_ok = True
                if not any(_is_cjk_char(ch) for ch in alias):
                    if (idx > 0 and _is_word_char(masked_folded[idx - 1])) or (
                        end < len(masked_folded) and _is_word_char(masked_folded[end])
                    ):
                        word_ok = False
                if word_ok:
                    for i in range(idx, end):
                        consumed[i] = True
                    raw_hits.append((idx, end, kb_slug, pid, rid))
            idx = masked_folded.find(alias, idx + 1)

    raw_hits.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    deduped: list[tuple[int, int, str, str | None, str | None]] = []
    seen_keys: set[tuple[str, str | None, str | None]] = set()
    for start, end, kb_slug, pid, rid in raw_hits:
        key = (kb_slug, pid, rid)
        if key not in seen_keys:
            seen_keys.add(key)
            deduped.append((start, end, kb_slug, pid, rid))
            if len(deduped) >= 6:
                break
    return deduped, consumed


def _scan_explicit_cities(
    text: str,
    *,
    pre_consumed: Sequence[bool] | None = None,
    venue_hits: Sequence[tuple[int, int, str, str | None, str | None]] = (),
) -> tuple[str, ...]:
    """Scan `text` for Priority ① explicit cities, 8-lang aliases, IATA codes, and multi-city clusters.

    When `pre_consumed` / `venue_hits` are supplied from longest-span consuming venue resolution,
    consumed character spans are skipped during city alias scanning so concrete venues like
    `中山陵` (`nanjing`) or `香港故宫文化博物馆` (`hongkong`) NEVER mis-trigger substring city hits.
    """
    cleaned = unicodedata.normalize('NFC', _strip_controls(text))[:dk.MAX_QUERY_CHARS]
    if not cleaned:
        return ()

    # P1-3 & P1-4: fold Traditional Chinese -> Simplified Chinese first, then casefold so all CJK/cluster
    # matching and follower checks operate on ONE exact coordinate system.
    t2s_cleaned = mlex.fold_traditional_to_simplified(cleaned)
    folded = t2s_cleaned.casefold().replace('’', "'")

    hits: list[tuple[int, str]] = []

    # 0. Cities inferred directly from longest-span consumed concrete venues (at their exact span start).
    for start, _end, v_city, _pid, _rid in venue_hits:
        if v_city:
            hits.append((start * 10, v_city))

    base_consumed = (
        list(pre_consumed)
        if pre_consumed is not None and len(pre_consumed) == len(folded)
        else [False] * len(folded)
    )

    # 1. Multi-city corridors / clusters (广佛/廣佛, 苏杭/蘇杭, 京津, 大湾区/大灣區, 长三角/長三角, ...)
    for pattern, cities in _MULTI_CITY_CLUSTERS:
        for match in pattern.finditer(folded):
            m_start, m_end = match.start(), match.end()
            if any(base_consumed[m_start:m_end]):
                continue
            for offset, c in enumerate(cities):
                hits.append((m_start * 10 + offset, c))

    # 2. Case-sensitive IATA airport codes (PEK, PKX, PVG, CAN, ...)
    for match in _IATA_RE.finditer(cleaned):
        slug = _IATA_TO_CITY.get(match.group(0))
        if slug:
            hits.append((match.start() * 10, slug))

    tables = _load_geo_lexicon_tables()

    # 3. CJK / Kana / Hangul city aliases (longest-first, respecting venue-consumed spans)
    cjk_consumed = list(base_consumed)
    for alias, kb_slug in tables.cjk_city_aliases:
        idx = folded.find(alias)
        while idx >= 0:
            end = idx + len(alias)
            if not any(cjk_consumed[idx:end]):
                if not _is_cjk_non_city_occurrence(folded, idx, end):
                    hits.append((idx * 10, kb_slug))
                for i in range(idx, end):
                    cjk_consumed[i] = True
            idx = folded.find(alias, end)

    # 4. Latin / Cyrillic city aliases (word-boundary checked, respecting venue-consumed spans)
    latin_consumed = list(base_consumed)
    for alias, kb_slug in tables.latin_city_aliases:
        idx = folded.find(alias)
        while idx >= 0:
            end = idx + len(alias)
            if not any(latin_consumed[idx:end]):
                if not _is_latin_non_city_occurrence(folded, idx, end):
                    hits.append((idx * 10, kb_slug))
                    for i in range(idx, end):
                        latin_consumed[i] = True
            idx = folded.find(alias, idx + 1)

    if not hits:
        return ()

    hits.sort(key=lambda item: item[0])
    ordered: list[str] = []
    seen: set[str] = set()
    for _, slug in hits:
        if slug not in seen:
            seen.add(slug)
            ordered.append(slug)
    return tuple(ordered)


def _scan_known_venues(text: str) -> list[tuple[str, str | None, str | None]]:
    """Return list of `(city_kb_slug, place_id, rule_id)` for known top venues named in `text`."""
    hits, _ = _scan_known_venues_with_spans(text)
    return [(kb_slug, pid, rid) for _s, _e, kb_slug, pid, rid in hits]


def resolve_turn_kb_cities(
    request_text: str,
    *,
    attached_entity: object | None = None,
    state_city: object | None = None,
    locale: str = 'en',
) -> tuple[str, ...]:
    """Resolve turn-local canonical KB city slugs with strict cross-city pollution isolation.

    Priority:
      1. Longest-span consuming venue entity resolution followed by explicit city / 8-lang alias /
         IATA code / multi-city cluster scanning on remaining unconsumed spans (RT-03).
      2. `attached_entity.city` (or `attached_entity` itself when `kind == 'city'`).
      3. `state_city` ONLY when `request_text` is a city-less deictic local question
         (e.g. "这里周一闭馆吗？", "Is it closed on Monday here?") and does not name a venue in
         a different city. City-agnostic nationwide questions return `()`.
    """
    del locale  # Multilingual lexicon covers all 8 languages deterministically regardless of UI locale.
    text = request_text if isinstance(request_text, str) else ''

    # Priority ①: Longest-span consuming concrete venues FIRST, then explicit cities / clusters on remaining text.
    venue_hits, venue_consumed = _scan_known_venues_with_spans(text)
    explicit = _scan_explicit_cities(text, pre_consumed=venue_consumed, venue_hits=venue_hits)
    if explicit:
        return explicit

    # Priority ②: Explicitly attached entity's city
    if attached_entity is not None:
        raw_attached_city = (
            attached_entity.get('city')
            if isinstance(attached_entity, Mapping)
            else getattr(attached_entity, 'city', None)
        )
        attached_slug = normalize_kb_city_slug(raw_attached_city)
        if attached_slug is None:
            kind = (
                attached_entity.get('kind')
                if isinstance(attached_entity, Mapping)
                else getattr(attached_entity, 'kind', None)
            )
            if kind == 'city':
                for field_name in ('label_zh', 'label_en', 'id'):
                    val = (
                        attached_entity.get(field_name)
                        if isinstance(attached_entity, Mapping)
                        else getattr(attached_entity, field_name, None)
                    )
                    attached_slug = normalize_kb_city_slug(val)
                    if attached_slug is not None:
                        break
        if attached_slug is not None:
            return (attached_slug,)

    # Priority ③: Deictic local-reference fallback to `state_city` ONLY
    state_slug = normalize_kb_city_slug(state_city)
    if state_slug is None:
        return ()

    cleaned = unicodedata.normalize('NFC', _strip_controls(text))[:dk.MAX_QUERY_CHARS]
    if not cleaned:
        return ()
    t2s_cleaned = mlex.fold_traditional_to_simplified(cleaned)
    if _DEICTIC_LOCAL_RE.search(t2s_cleaned):
        # Guard: if the traveler explicitly named a famous venue in ANOTHER city (e.g. 三星堆 while state.city=beijing),
        # do not pollute the query with historical state_city.
        venues = _scan_known_venues(t2s_cleaned)
        other_venue_cities = tuple(dict.fromkeys(v[0] for v in venues if v[0] and v[0] != state_slug))
        if other_venue_cities:
            return other_venue_cities
        return (state_slug,)

    return ()


# ---------------------------------------------------------------------------
# Unified Safety Classification & Official URL Extraction
# ---------------------------------------------------------------------------


def extract_official_urls(sources: Sequence[Any], *, max_urls: int = 3) -> list[str]:
    """Extract authoritative HTTPS URLs strictly from S1/S2 official sources (never S3)."""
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
    return urls[:max_urls]


def classify_safety_notices(
    query: str,
    *,
    grounding: dk_grounding.DomainGroundingBundle | None = None,
    locale: str = 'en',
) -> tuple[str, ...]:
    """Return localized mandatory allergen / non-clinical safety notices shared by Text and Voice."""
    loc = normalize_voice_lens_locale(locale)
    notices: list[str] = []
    q_low = (query or '').lower()

    needs_allergen = bool(
        (grounding is not None and grounding.requires_allergen_disclaimer)
        or any(tok in q_low for tok in ('allerg', 'peanut', 'gluten', 'shellfish', 'sesame', '过敏', '花生'))
        or (grounding is not None and ('cross-contamination' in grounding.prompt_text.lower() or '交叉污染' in grounding.prompt_text))
    )
    needs_nonclinical = bool(
        (grounding is not None and grounding.requires_nonclinical_disclaimer)
        or any(tok in q_low for tok in ('medicine', 'drug', 'dosage', 'pharmacy', 'diagnos', 'otc', '吃药', '剂量', '诊断', '药'))
    )

    if needs_allergen:
        notices.append(ALLERGEN_CROSS_CONTAMINATION_I18N[loc])
    if needs_nonclinical:
        notices.append(OTC_NON_CLINICAL_WARNING_I18N[loc])
    return tuple(dict.fromkeys(notices))


# ---------------------------------------------------------------------------
# Unified Local Tool Backends (Zero Network, Zero Paid API)
# ---------------------------------------------------------------------------


def _today_shanghai(as_of: str | date | datetime | None = None) -> date:
    if as_of is None:
        return datetime.now(SHANGHAI_TZ).date()
    return dk._parse_as_of(as_of)


def resolve_place_by_id(place_id: str) -> dict[str, Any] | None:
    """Resolve one curated official place by `pl_<city>_<slug>` across all 125 cities."""
    if type(place_id) is not str or not place_id.startswith('pl_'):
        return None
    parts = place_id.split('_')
    if len(parts) < 3:
        return None
    city = _PLACE_PREFIX_TO_CITY.get(parts[1])
    if city is None:
        return None
    try:
        doc = get_places_city_doc(city)
    except FactFailure:
        return None
    return cj_places.by_id(doc, place_id)


def search_places_in_city(
    doc: Mapping[str, Any],
    *,
    query: str | None = None,
    category: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Deterministic rank-preserving search within one city's official place pack (commission-invariant)."""
    places_list: list[dict[str, Any]] = list(doc['places'])
    if category is not None:
        if category not in cj_places.CATEGORIES:
            raise ValueError('invalid_place_category')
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


def match_booking_rule(
    target: str,
    *,
    booking_rules_path: Path | None = None,
) -> tuple[dict[str, Any] | None, Any | None]:
    """Match an attraction name, alias, or rule ID against the 49 rules + 30/30 official-only matcher."""
    cleaned = _strip_controls(target)[:160]
    if not cleaned:
        return None, None
    doc = load_booking_rules(booking_rules_path)

    matched_rule: dict[str, Any] | None = None
    norm_target = cj_attraction.normalized(cleaned)
    for rule in doc['rules']:
        if rule['id'].lower() == cleaned.lower():
            matched_rule = rule
            break
        names = {cj_attraction.normalized(n) for n in (rule['name']['zh'], rule['name']['en'], *rule['aliases'])}
        if norm_target in names:
            matched_rule = rule
            break

    official_match = match_official_only(venue_id=cleaned, venue_name=cleaned)
    if matched_rule is None and official_match is not None:
        for rule in doc['rules']:
            if rule['id'] == official_match.venue_id:
                matched_rule = rule
                break
    return matched_rule, official_match


BOOKING_RECHECK_NOTICE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '预约放票时间、开放日与限流规则可能已调整，出发前请以官方最新公告为准。',
    'en': 'Ticket release times, opening days, and quotas may have changed; please verify the latest official announcement before departure.',
    'fr': 'Les horaires de mise en vente, jours d’ouverture et quotas peuvent avoir changé ; veuillez vérifier la dernière annonce officielle avant le départ.',
    'de': 'Buchungszeiten, Öffnungstage und Kontingente können sich geändert haben; bitte prüfen Sie vor Abreise die neueste offizielle Mitteilung.',
    'ja': '予約開始時刻・開館日・入場制限は変更されている可能性があります。出発前に必ず最新の公式発表をご確認ください。',
    'ko': '예약 오픈 시각, 휴관일 및 인원 제한이 변경되었을 수 있으니 출발 전 반드시 최신 공식 공지를 확인해 주세요.',
    'ru': 'Время открытия бронирования, расписание и квоты могли измениться; перед поездкой обязательно проверьте актуальное официальное объявление.',
    'es': 'Los horarios de apertura de reservas, días de cierre y cupos pueden haber cambiado; verifica el anuncio oficial más reciente antes de viajar.',
})

CNY_RECHECK_GUIDANCE_I18N: Mapping[str, str] = MappingProxyType({
    'zh': '2027 年春节期间的具体放票时刻、开放时段与限流安排尚未完成最终官方核实，暂不播报历史时刻或限流数字；出发前请务必通过下方官方渠道核对最新公告。',
    'en': 'Exact 2027 Spring Festival ticket release times, holiday opening hours, and crowd caps are pending final official confirmation and are intentionally withheld; verify live via the official channel before departure.',
    'fr': 'Les horaires précis de mise en vente, d’ouverture et les quotas du Nouvel An chinois 2027 attendent une confirmation officielle finale et ne sont pas diffusés ; vérifiez sur le canal officiel avant le départ.',
    'de': 'Genaue Freigabezeiten, Öffnungszeiten und Besucherkontingente zum Frühlingsfest 2027 stehen noch unter offizieller Prüfung und werden nicht ausgegeben; bitte vor Abreise offiziell prüfen.',
    'ja': '2027年春節の具体的な発売時刻・開館時間・入場制限は公式最終確認前のため表示していません。出発前に必ず公式チャネルで最新発表をご確認ください。',
    'ko': '2027년 춘절 기간의 구체적인 티켓 오픈 시각, 운영 시간 및 인원 제한은 공식 최종 확인 전이므로 안내하지 않습니다. 출발 전 반드시 공식 채널에서 최신 공지를 확인해 주세요.',
    'ru': 'Точное время открытия бронирования, часы работы и лимиты на Китайский Новый год 2027 ожидают официального подтверждения и не публикуются; перед поездкой проверьте официальный источник.',
    'es': 'Los horarios exactos de venta, apertura y aforos del Año Nuevo Chino 2027 están pendientes de confirmación oficial y se omiten por seguridad; verifica el canal oficial antes de viajar.',
})

_CNY_UNVERIFIED_TITLE_STRIP_RE = re.compile(
    r'(?:'
    r'\b\d{1,2}:\d{2}\b'
    r'|\b\d{1,3}[- ]?(?:days?|d)\s*(?:pre-?sale|booking|ahead|advance)\b'
    r'|(?:提前\s*)?\d{1,3}\s*(?:天|日)\s*(?:预售|抢票|预约|放票|开票)?'
    r'|（\s*(?:1/15[–-]2/21[^）]*|¥\d+[^）]*|除夕\s*2\s*月[^）]*)\s*）'
    r'|\(\s*(?:Jan\s+\d+[^)]*|Feb\s+\d+[^)]*|CNY\s*\d+[^)]*)\s*\)'
    r')',
    re.IGNORECASE,
)


def _parse_optional_date(raw: Any) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return dk._parse_as_of(raw.strip())
        except Exception:
            return None
    return None


def _booking_rule_is_stale(rule: Mapping[str, Any], doc: Mapping[str, Any], today: date) -> bool:
    """Return True if a booking rule is past its review/valid_until/stale_after date or flagged for recheck (RT-04)."""
    if bool(rule.get('recheck_required')) or bool(rule.get('is_expired')):
        return True
    try:
        if today >= cj_attraction.review_due(doc, rule):
            return True
    except Exception:
        return True
    valid_until = _parse_optional_date(rule.get('valid_until'))
    if valid_until is not None and today > valid_until:
        return True
    expires_on = _parse_optional_date(rule.get('expires_on'))
    if expires_on is not None and today > expires_on:
        return True
    stale_after = _parse_optional_date(rule.get('stale_after'))
    if stale_after is not None and today >= stale_after:
        return True
    return False


def _is_unverified_cny_recheck_entry(
    entry_id: str,
    needs_recheck_fields: Sequence[Any] | None,
    *,
    subtopic: str = '',
    tags: Sequence[Any] = (),
) -> bool:
    """Return True for 2027 CNY entries carrying non-empty `needs_recheck_fields` (RT-04)."""
    has_recheck = bool(needs_recheck_fields and any(str(f).strip() for f in needs_recheck_fields))
    if not has_recheck:
        return False
    eid_low = (entry_id or '').strip().casefold()
    sub_low = (subtopic or '').strip().casefold()
    tag_set = {str(t).strip().casefold() for t in (tags or ()) if t}
    return eid_low.startswith('cny2027.') or sub_low.startswith('cny_2027') or 'cny2027' in tag_set


def _sanitize_cny_recheck_title(raw_title: str, locale: str) -> str:
    cleaned = _CNY_UNVERIFIED_TITLE_STRIP_RE.sub('', str(raw_title or ''))
    cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip(' ,，、:：-–—')
    loc = normalize_voice_lens_locale(locale)
    suffix = '（待官方最新公告核实）' if loc == 'zh' else ' (Official Recheck Required)'
    if not cleaned:
        return '2027 春节官方核实指引' if loc == 'zh' else '2027 CNY Official Verification Notice'
    if suffix.strip() not in cleaned:
        cleaned = f'{cleaned}{suffix}'
    return cleaned


_RELEASE_WINDOW_RECHECK_TOKENS: tuple[str, ...] = (
    'release_time',
    'release_window',
    'booking_window',
    'window_days',
    'advance_days',
    'ticket_release',
    'presale',
)
_UNVERIFIED_RELEASE_TIME_STRIP_RE = re.compile(
    r'(?:'
    r'\b\d{1,2}:\d{2}\b'
    r'|\b\d{1,3}[- ]?(?:days?|d)\s*(?:pre-?sale|booking|ahead(?:\s+of\s+time)?|in\s+advance|advance)\b'
    r'|(?:提前\s*)?\d{1,3}\s*(?:天|日)\s*(?:前|预售|抢票|预约|放票|开票|开售)?'
    r')',
    re.IGNORECASE,
)


def _has_release_window_recheck_fields(needs_recheck_fields: Sequence[Any] | None) -> bool:
    """Return True when `needs_recheck_fields` flags unverified release times or advance booking windows (P2-2)."""
    if not needs_recheck_fields:
        return False
    for raw in needs_recheck_fields:
        low = str(raw or '').strip().casefold()
        if low and any(tok in low for tok in _RELEASE_WINDOW_RECHECK_TOKENS):
            return True
    return False


def _strip_unverified_release_times_text(text: str, locale: str) -> str:
    cleaned = _UNVERIFIED_RELEASE_TIME_STRIP_RE.sub(
        '（以官方公告为准）' if locale == 'zh' else '(check official notice)',
        str(text or ''),
    )
    cleaned = re.sub(r'(?:（以官方公告为准）\s*){2,}', '（以官方公告为准）', cleaned)
    cleaned = re.sub(r'(?:\(check official notice\)\s*){2,}', '(check official notice) ', cleaned)
    return re.sub(r'\s{2,}', ' ', cleaned).strip()


def _apply_cny_recheck_suppression_to_block(
    blk: dk_grounding.DomainGroundingBlock,
    locale: str,
) -> dk_grounding.DomainGroundingBlock:
    """Strip unverified release times/crowd caps from 2027 CNY & release-time-recheck blocks (RT-04 / P2-2)."""
    loc = normalize_voice_lens_locale(locale)
    is_zh = loc == 'zh'
    if _is_unverified_cny_recheck_entry(blk.entry_id, blk.needs_recheck_fields, subtopic=blk.subtopic):
        safe_title = _sanitize_cny_recheck_title(blk.title, loc)
        safe_guidance = CNY_RECHECK_GUIDANCE_I18N.get(loc, CNY_RECHECK_GUIDANCE_I18N['en'])
        date_part = (
            f'核对:{blk.checked_on} 待官宣核实' if is_zh
            else f'checked:{blk.checked_on} RECHECK_REQUIRED'
        )
        tags = [blk.evidence_badge]
        if blk.is_expired:
            tags.append(dk_grounding.EXPIRED_BADGE)
        if blk.official_only:
            tags.append(dk_grounding.OFFICIAL_ONLY_BADGE)
        parts = [
            f"- {' '.join(tags)} {safe_title} ({date_part})",
            f'  {safe_guidance}',
        ]
        if blk.is_official and blk.source_urls:
            src_label = '来源' if is_zh else 'Sources'
            parts.append(f"  {src_label}: {' ; '.join(blk.source_urls[:2])}")
        return replace(
            blk,
            title=safe_title,
            summary=safe_guidance,
            actionable_steps=(safe_guidance,),
            warnings=(),
            rendered_text='\n'.join(parts),
        )
    if _has_release_window_recheck_fields(blk.needs_recheck_fields):
        safe_title = _sanitize_cny_recheck_title(blk.title, loc)
        safe_summary = _strip_unverified_release_times_text(blk.summary, loc)
        notice = BOOKING_RECHECK_NOTICE_I18N.get(loc, BOOKING_RECHECK_NOTICE_I18N['en'])
        if notice not in safe_summary:
            safe_summary = f'{safe_summary} {notice}'.strip()
        safe_steps = tuple(_strip_unverified_release_times_text(s, loc) for s in blk.actionable_steps)
        safe_warnings = tuple(_strip_unverified_release_times_text(w, loc) for w in blk.warnings)
        safe_rendered = _strip_unverified_release_times_text(blk.rendered_text, loc)
        if len(safe_rendered) > max(len(blk.rendered_text), 360):
            safe_rendered = safe_rendered[:max(len(blk.rendered_text), 360)].rstrip()
        return replace(
            blk,
            title=safe_title,
            summary=safe_summary,
            actionable_steps=safe_steps,
            warnings=safe_warnings,
            rendered_text=safe_rendered,
        )
    return blk


def _format_booking_rule_record(
    rule: Mapping[str, Any],
    *,
    doc: Mapping[str, Any],
    official_match: Any | None,
    locale: str,
    today: date,
) -> dict[str, Any]:
    official_only = bool(rule['official_only']) or (official_match is not None)
    partner_links = False if official_only else bool(rule['partner_links'])
    is_stale = _booking_rule_is_stale(rule, doc, today)
    loc = normalize_voice_lens_locale(locale)
    is_zh = loc == 'zh'
    channel_url = str(rule['official_channel']['url'])
    if not channel_url.startswith('https://'):
        raise ValueError('booking_rule_official_url_must_be_https')

    # RT-04: When a booking rule is stale/expired relative to `today`, strictly strip volatile
    # schedule/window/quota fields (`window_days`, `release_time`, `closed_weekdays`,
    # `open_on_public_holidays`, `limits`, `notes`) so zero stale release times leak.
    return {
        'rule_id': str(rule['id']),
        'venue_name': str(rule['name']['zh' if is_zh else 'en']),
        'venue_name_zh': str(rule['name']['zh']),
        'venue_name_en': str(rule['name']['en']),
        'city': str(rule['city']['zh' if is_zh else 'en']),
        'requirement': str(rule['requirement']),
        'window_days': None if is_stale else rule.get('window_days'),
        'release_time': None if is_stale else rule.get('release_time'),
        'passport': str(rule.get('passport') or ''),
        'closed_weekdays': [] if is_stale else list(rule.get('closed_weekdays') or ()),
        'open_on_public_holidays': None if is_stale else rule.get('open_on_public_holidays'),
        'limits': [] if is_stale else list(rule['limits']['zh' if is_zh else 'en']),
        'notes': [] if is_stale else list(rule['notes']['zh' if is_zh else 'en']),
        'official_channel_name': str(rule['official_channel']['name']['zh' if is_zh else 'en']),
        'official_url': channel_url,
        'official_only': official_only,
        'partner_links': partner_links,
        'affiliate_allowed': not official_only,
        'commission_links': [],
        'dual_verified': bool(rule.get('dual_verified', False)),
        'recheck_required': is_stale,
        'recheck_notice': BOOKING_RECHECK_NOTICE_I18N.get(loc, BOOKING_RECHECK_NOTICE_I18N['en']) if is_stale else None,
        'checked_on': str(rule['checked_on']),
    }


def lookup_booking_rule(
    attraction: str,
    *,
    locale: str = 'en',
    as_of: str | date | datetime | None = None,
    booking_rules_path: Path | None = None,
) -> dict[str, Any]:
    """Look up one of the 49 attraction booking rules with strict ADR-0018 30/30 official-only guard."""
    loc = normalize_voice_lens_locale(locale)
    today = _today_shanghai(as_of)
    doc = load_booking_rules(booking_rules_path)
    matched_rule, official_match = match_booking_rule(attraction, booking_rules_path=booking_rules_path)
    if matched_rule is None:
        return {'matched': False, 'rule': None}
    formatted = _format_booking_rule_record(
        matched_rule,
        doc=doc,
        official_match=official_match,
        locale=loc,
        today=today,
    )
    return {'matched': True, 'rule': formatted}


def search_domain_kb(
    query: str,
    *,
    domain: str | None = None,
    city: str | None = None,
    cities: Sequence[str] = (),
    evidence_level: str | None = None,
    locale: str = 'en',
    as_of: str | date | datetime | None = None,
    limit: int = 3,
    include_expired: bool = True,
    root: Path | None = None,
) -> dict[str, Any]:
    """Zero-network local search over the 4,676-entry 16-domain KB with unified safety classification."""
    if type(query) is not str or not query.strip():
        raise ValueError('query_required')
    if type(limit) is bool or type(limit) is not int or not (1 <= limit <= 6):
        raise ValueError('limit_must_be_int_1_to_6')
    loc = normalize_voice_lens_locale(locale)
    today = _today_shanghai(as_of)
    clean_query = _strip_controls(query)[:dk.MAX_QUERY_CHARS]

    city_filter: str | None = None
    if cities:
        normed = [c for c in (normalize_kb_city_slug(x) for x in cities) if c]
        if normed:
            city_filter = ','.join(dict.fromkeys(normed))
    elif isinstance(city, str) and city.strip():
        city_filter = city.strip()

    clean_domain = domain.strip() if isinstance(domain, str) and domain.strip() else None
    entries = dk.search_domain_entries(
        query=clean_query,
        domain=clean_domain,
        city=city_filter,
        evidence_level=evidence_level,
        include_expired=include_expired,
        as_of=today,
        limit=limit,
        include_nationwide=True,
        root=root,
    )

    grounding: dk_grounding.DomainGroundingBundle | None = None
    try:
        grounding = dk_grounding.build_lio_domain_grounding(
            clean_query,
            locale=loc,
            city_hint=city_filter,
            domains=(clean_domain,) if clean_domain is not None else None,
            as_of=today,
            max_entries=limit,
            enforce_switch=False,
            include_expired=include_expired,
            root=root,
        )
    except Exception:
        grounding = None

    safety_notices = classify_safety_notices(clean_query, grounding=grounding, locale=loc)

    is_zh = loc == 'zh'
    kb = dk.load_domain_kb(root=root)
    projected: list[dict[str, Any]] = []
    for entry in entries:
        eid = str(entry.get('id') or '')
        rec = kb.entries_by_id.get(eid)
        dual_verified = bool(rec.raw_entry.get('dual_verified', False)) if rec is not None else False
        raw_recheck_fields = list(
            entry.get('needs_recheck_fields')
            or (rec.raw_entry.get('needs_recheck_fields') if rec is not None else ())
            or ()
        )
        raw_tags = entry.get('tags') or (rec.raw_entry.get('tags') if rec is not None else ()) or ()
        raw_subtopic = str(entry.get('subtopic') or (rec.raw_entry.get('subtopic') if rec is not None else '') or '')
        # P2-1: sanitize rendered fields against Markdown exfiltration & 8-lang prompt injection payloads
        title = dk_grounding._sanitize_rendered_text(
            entry.get('title_zh' if is_zh else 'title_en') or entry.get('title_en') or ''
        )
        cny_recheck = _is_unverified_cny_recheck_entry(
            eid, raw_recheck_fields, subtopic=raw_subtopic, tags=raw_tags,
        )
        release_recheck = (not cny_recheck) and _has_release_window_recheck_fields(raw_recheck_fields)
        if cny_recheck:
            # RT-04: Suppress unverified 2027 CNY release times, advance windows, and crowd caps.
            title = _sanitize_cny_recheck_title(title, loc)
            summary = CNY_RECHECK_GUIDANCE_I18N.get(loc, CNY_RECHECK_GUIDANCE_I18N['en'])
            steps = [summary]
        elif release_recheck:
            # P2-2: Suppress unverified release times / advance-day windows on non-CNY entries flagging them.
            title = _sanitize_cny_recheck_title(title, loc)
            raw_summary = dk_grounding._sanitize_rendered_text(
                entry.get('summary_zh' if is_zh else 'summary_en') or entry.get('summary_en') or ''
            )
            notice = BOOKING_RECHECK_NOTICE_I18N.get(loc, BOOKING_RECHECK_NOTICE_I18N['en'])
            summary = f'{_strip_unverified_release_times_text(raw_summary, loc)} {notice}'.strip()
            steps_raw = entry.get('actionable_steps_zh' if is_zh else 'actionable_steps_en') or entry.get('actionable_steps_en') or ()
            steps = [
                _strip_unverified_release_times_text(cleaned_step, loc)
                for s in steps_raw
                if isinstance(s, str) and (cleaned_step := dk_grounding._sanitize_rendered_text(s))
            ][:4]
        else:
            summary = dk_grounding._sanitize_rendered_text(
                entry.get('summary_zh' if is_zh else 'summary_en') or entry.get('summary_en') or ''
            )
            steps_raw = entry.get('actionable_steps_zh' if is_zh else 'actionable_steps_en') or entry.get('actionable_steps_en') or ()
            steps = [
                cleaned_step
                for s in steps_raw
                if isinstance(s, str) and (cleaned_step := dk_grounding._sanitize_rendered_text(s))
            ][:4]
        is_official = bool(entry.get('is_official'))
        official_urls = extract_official_urls(entry.get('sources') or ()) if is_official else []
        projected.append({
            'entry_id': eid,
            'domain': str(entry.get('domain') or ''),
            'title': title,
            'summary': summary[:420],
            'actionable_steps': steps,
            'evidence_level': str(entry.get('evidence_level') or 'community_experience'),
            'is_official': is_official,
            'source_tier': str(entry.get('source_tier') or 'S3'),
            'dual_verified': dual_verified,
            'is_expired': bool(entry.get('is_expired')),
            'recheck_required': bool(entry.get('is_expired')) or cny_recheck or release_recheck,
            'needs_recheck_fields': raw_recheck_fields,
            'checked_on': str(entry.get('checked_on') or ''),
            'expires_on': str(entry.get('expires_on') or ''),
            'official_urls': official_urls,
            'official_url': official_urls[0] if official_urls else None,
        })

    return {
        'status': 'found' if projected else 'no_match',
        'data_origin': 'local_domain_kb',
        'as_of': today.isoformat(),
        'locale': loc,
        'entries': projected,
        'safety_notices': list(safety_notices),
        'requires_allergen_disclaimer': bool(grounding and grounding.requires_allergen_disclaimer),
        'requires_nonclinical_disclaimer': bool(grounding and grounding.requires_nonclinical_disclaimer),
        'has_expired': any(e['is_expired'] for e in projected),
    }


def _match_place_booking_rule(
    place: Mapping[str, Any],
    *,
    doc: Mapping[str, Any],
    locale: str,
    today: date,
    booking_rules_path: Path | None = None,
) -> dict[str, Any] | None:
    """Attach matching official booking rule (from 49 rules) to a curated place when available."""
    for candidate in (place.get('name_zh'), place.get('name_en'), *(place.get('aliases_zh') or ()), *(place.get('aliases_en') or ())):
        if not isinstance(candidate, str) or not candidate.strip():
            continue
        rule, official_match = match_booking_rule(candidate, booking_rules_path=booking_rules_path)
        if rule is not None:
            return _format_booking_rule_record(
                rule,
                doc=doc,
                official_match=official_match,
                locale=locale,
                today=today,
            )
    return None


def _place_matches_target_cities(
    place: Mapping[str, Any],
    venue_city_kb: str | None,
    target_cities: Sequence[str],
) -> bool:
    """True iff `place` belongs to `target_cities`, honoring shared-prefecture county mappings (RT-23)."""
    if not target_cities:
        return True
    target_set = set(target_cities)
    place_city = str(place.get('city') or '').strip().lower()
    if place_city in target_set:
        return True
    if venue_city_kb:
        norm_v = normalize_places_city_slug(venue_city_kb)
        if norm_v and norm_v in target_set:
            return True
    # County-level district inside a prefecture pack (e.g. pl_cd_dujiangyan has city='chengdu', district_zh='都江堰市').
    dist_zh = place.get('district_zh')
    if isinstance(dist_zh, str) and dist_zh.strip():
        dist_slug = normalize_places_city_slug(dist_zh)
        if dist_slug and dist_slug in target_set:
            return True
    # County-level pack queried under its prefecture (e.g. dujiangyan -> chengdu, yangshuo -> guilin).
    parent_pref = _SHARED_PREFECTURE_CITY_MAP.get(place_city)
    if parent_pref and parent_pref in target_set:
        return True
    return False


def lookup_local_place(
    *,
    place_id: str | None = None,
    query: str | None = None,
    city: str | None = None,
    cities: Sequence[str] = (),
    category: str | None = None,
    locale: str = 'en',
    as_of: str | date | datetime | None = None,
    limit: int = 3,
    booking_rules_path: Path | None = None,
) -> dict[str, Any]:
    """Zero-network lookup over 125-city curated place catalog + unified ADR-0018 OfficialExclusiveNeutralityGate."""
    if type(limit) is bool or type(limit) is not int or not (1 <= limit <= 6):
        raise ValueError('limit_must_be_int_1_to_6')
    if query is not None and type(query) is not str:
        raise ValueError('invalid_query')
    if category is not None and (type(category) is not str or category not in cj_places.CATEGORIES):
        raise ValueError('invalid_place_category')

    loc = normalize_voice_lens_locale(locale)
    today = _today_shanghai(as_of)
    rules_doc = load_booking_rules(booking_rules_path)
    rules_by_id = {str(r['id']): r for r in (rules_doc.get('rules') or ())}
    registry = get_geo_registry()
    official_gate = (
        OfficialExclusiveNeutralityGate.load_default(booking_rules_path=booking_rules_path, registry=registry)
        if (booking_rules_path is not None and Path(booking_rules_path).is_file())
        else get_official_exclusive_gate()
    )

    matched: list[dict[str, Any]] = []
    if place_id is not None:
        if type(place_id) is not str or not place_id.strip():
            raise ValueError('invalid_place_id')
        found = resolve_place_by_id(place_id.strip())
        if found is not None:
            matched = [found]
    else:
        target_cities: list[str] = []
        if cities:
            for c in cities:
                ps = normalize_places_city_slug(c)
                if ps and ps not in target_cities:
                    target_cities.append(ps)
        elif city is not None:
            ps = normalize_places_city_slug(city)
            if ps is None:
                raise ValueError('unsupported_city')
            target_cities.append(ps)

        q_str = _strip_controls(query)[:120] if isinstance(query, str) and query.strip() else None

        if not target_cities and q_str is None:
            raise ValueError('place_id_city_or_query_required')

        seen_ids: set[str] = set()

        # RT-23: ALWAYS run 8-language synonym / venue lexicon FIRST when `query` is provided,
        # THEN filter by canonical `target_cities` (never skip 8-lang aliases when `city` is specified!).
        if q_str is not None:
            venue_hits = _scan_known_venues(q_str)
            for v_city, pid, rid in venue_hits:
                cand_pids: list[str] = []
                if pid:
                    cand_pids.append(pid)
                elif rid:
                    g_venue = official_gate.match(rule_id=rid)
                    if g_venue is not None:
                        cand_pids.extend(g_venue.canonical_place_ids)
                for cand_pid in cand_pids:
                    if cand_pid in seen_ids:
                        continue
                    found = resolve_place_by_id(cand_pid)
                    if found is None:
                        continue
                    if category is not None and found.get('category') != category:
                        continue
                    if target_cities and not _place_matches_target_cities(found, v_city, target_cities):
                        continue
                    matched.append(found)
                    seen_ids.add(cand_pid)
                    if len(matched) >= limit:
                        break
                if len(matched) >= limit:
                    break

        if target_cities and len(matched) < limit:
            for cslug in target_cities:
                try:
                    doc = get_places_city_doc(cslug)
                except FactFailure as exc:
                    if len(target_cities) == 1 and not matched:
                        raise ValueError(f'places_city_unavailable:{exc}') from exc
                    continue
                for p in search_places_in_city(doc, query=q_str, category=category, limit=limit):
                    if p['id'] not in seen_ids:
                        matched.append(p)
                        seen_ids.add(p['id'])
                        if len(matched) >= limit:
                            break
                if len(matched) >= limit:
                    break
        elif not target_cities and q_str is not None and len(matched) < limit:
            ordered_cities = list(_PRIORITY_PLACE_CITIES) + [
                c for c in sorted(cj_places.CITIES) if c not in _PRIORITY_PLACE_CITIES
            ]
            for c in ordered_cities:
                try:
                    doc = get_places_city_doc(c)
                except FactFailure:
                    continue
                exact = cj_places.match_name(doc, q_str)
                if exact is not None and exact['id'] not in seen_ids and (category is None or exact.get('category') == category):
                    matched.append(exact)
                    seen_ids.add(exact['id'])
                    if len(matched) >= limit:
                        break
            if not matched:
                for c in _PRIORITY_PLACE_CITIES:
                    try:
                        doc = get_places_city_doc(c)
                    except FactFailure:
                        continue
                    for p in search_places_in_city(doc, query=q_str, category=category, limit=limit):
                        if p['id'] not in seen_ids:
                            matched.append(p)
                            seen_ids.add(p['id'])
                    if len(matched) >= limit:
                        matched = matched[:limit]
                        break

    is_zh = loc == 'zh'
    projected: list[dict[str, Any]] = []
    for p in matched[:limit]:
        pid = str(p['id'])
        reg_entity = registry.get(pid)
        # RT-14 SSOT: Evaluate unified OfficialExclusiveNeutralityGate(place_id) FIRST so text, voice,
        # tools, and AnswerBlock.v2 commerce guard return 100% identical official-exclusive permissions.
        place_names = [
            str(p.get('name_zh') or ''),
            str(p.get('name_en') or ''),
            *(str(a) for a in (p.get('aliases_zh') or ())),
            *(str(a) for a in (p.get('aliases_en') or ())),
        ]
        gate_venue = official_gate.match(
            canonical_id=pid,
            names=place_names,
            urls=[p.get('official_url')] if isinstance(p.get('official_url'), str) else (),
        )
        booking_rule: dict[str, Any] | None = None
        if gate_venue is not None:
            matched_rule, official_match = match_booking_rule(
                gate_venue.rule_id, booking_rules_path=booking_rules_path,
            )
            if matched_rule is not None:
                booking_rule = _format_booking_rule_record(
                    matched_rule,
                    doc=rules_doc,
                    official_match=official_match or match_official_only(venue_id=gate_venue.rule_id),
                    locale=loc,
                    today=today,
                )
        else:
            booking_rule = _match_place_booking_rule(
                p, doc=rules_doc, locale=loc, today=today, booking_rules_path=booking_rules_path,
            )
        is_official_only = (gate_venue is not None) or bool(booking_rule and booking_rule.get('official_only'))
        official_url = (
            booking_rule['official_url']
            if booking_rule and isinstance(booking_rule.get('official_url'), str)
            else (gate_venue.official_url if gate_venue is not None else p.get('official_url'))
        )
        if not (isinstance(official_url, str) and official_url.startswith('https://')):
            official_url = None
        taxi_dest = cj_places.exact_taxi_destination(p)
        row: dict[str, Any] = {
            'place_id': pid,
            'city': str(p['city']),
            'adcode': reg_entity.adcode if reg_entity is not None else None,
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
        }
        if booking_rule is not None:
            row['booking_rule'] = booking_rule
        projected.append(row)

    return {
        'status': 'found' if projected else 'no_match',
        'data_origin': 'local_places_125c',
        'as_of': today.isoformat(),
        'locale': loc,
        'places': projected,
    }


def lookup_audio_guide(
    city: str,
    *,
    query: str | None = None,
    locale: str = 'en',
    limit: int = 5,
    root: Path | None = None,
) -> dict[str, Any]:
    """Zero-network lookup over the dynamically loaded KB33 20-city 8-language audio guide corpus (RT-24)."""
    if type(city) is not str or not city.strip():
        raise ValueError('city_required')
    if query is not None and type(query) is not str:
        raise ValueError('invalid_query')
    if type(limit) is bool or type(limit) is not int or not (1 <= limit <= 10):
        raise ValueError('limit_must_be_int_1_to_10')

    loc = normalize_voice_lens_locale(locale)
    supported_cities = get_audio_guide_cities(root=root)
    city_slug = normalize_audio_guide_city_slug(city, root=root)
    if city_slug is None:
        return {
            'status': 'city_not_covered',
            'data_origin': 'local_audio_guide_kb33',
            'city': _strip_controls(city)[:64],
            'locale': loc,
            'supported_cities': list(supported_cities),
            'tours': [],
        }

    raw_tours = ag_mod.list_kb33_audio_tours(
        city=city_slug,
        locale=loc,
        is_unlocked=False,
        include_waypoints=True,
        enforce_switch=False,
        root=root,
    )
    q_clean = _strip_controls(query)[:120].casefold() if isinstance(query, str) and query.strip() else ''
    q_tokens = [tok for tok in re.split(r'[\s,，、/]+', q_clean) if len(tok) >= 2] if q_clean else []

    scored: list[tuple[tuple[int, str], dict[str, Any]]] = []
    for tour in raw_tours:
        waypoints = tour.get('waypoints') or []
        matching_wps: list[dict[str, Any]] = []
        score = 0
        if q_clean:
            tour_blob = ' '.join(
                str(tour.get(f) or '')
                for f in ('title', 'title_zh', 'title_en', 'subtitle', 'summary', 'theme', 'tour_id')
            ).casefold()
            if q_clean in tour_blob:
                score += 10
            for tok in q_tokens:
                if tok in tour_blob:
                    score += 3
            for wp in waypoints:
                wp_blob = ' '.join(
                    str(wp.get(f) or '')
                    for f in ('title', 'title_zh', 'title_en', 'summary', 'teaser')
                ).casefold()
                if q_clean in wp_blob or any(tok in wp_blob for tok in q_tokens):
                    score += 2
                    matching_wps.append(wp)
        else:
            score = 1
            matching_wps = list(waypoints[:5])

        if q_clean and score == 0:
            continue

        shown_wps = matching_wps[:5] if matching_wps else list(waypoints[:4])
        projected_tour = {
            'tour_id': str(tour.get('tour_id') or ''),
            'city': city_slug,
            'title': str(tour.get('title') or ''),
            'title_zh': str(tour.get('title_zh') or ''),
            'title_en': str(tour.get('title_en') or ''),
            'summary': str(tour.get('summary') or '')[:320],
            'duration_minutes': tour.get('duration_minutes'),
            'distance_km': tour.get('distance_km'),
            'waypoint_count': len(waypoints),
            'locale_served': str(tour.get('locale') or loc),
            'waypoints': [
                {
                    'waypoint_id': str(wp.get('waypoint_id') or ''),
                    'title': str(wp.get('title') or ''),
                    'title_zh': str(wp.get('title_zh') or ''),
                    'summary': str(wp.get('summary') or wp.get('teaser') or '')[:160],
                }
                for wp in shown_wps
            ],
        }
        scored.append(((-score, projected_tour['tour_id']), projected_tour))

    # If a specific query didn't match any tour in a covered city, still return city's tours as overview?
    # No: return no_match with city's available tour titles so the model knows what exists without hallucinating.
    scored.sort(key=lambda item: item[0])
    tours_out = [item[1] for item in scored[:limit]]

    return {
        'status': 'found' if tours_out else 'no_match',
        'data_origin': 'local_audio_guide_kb33',
        'city': city_slug,
        'locale': loc,
        'tours': tours_out,
        'available_tour_titles': [str(t.get('title') or '') for t in raw_tours] if not tours_out else [],
    }


# ---------------------------------------------------------------------------
# Turn-Level Grounding Assembly (Section ⑥ Pre-Injection + Structured Metadata)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PreferenceSignals:
    """Authorized, zero-PII preference & safety tags for deterministic KB reranking.

    Privacy invariant: when `state.memory in ('not_granted', 'withheld')`, `memory_blocked` is True
    and ALL tag tuples are strictly empty (`()`).
    """
    dietary_tags: tuple[str, ...] = ()
    accessibility_tags: tuple[str, ...] = ()
    hub_codes: tuple[str, ...] = ()
    permission_state: str = 'none'
    memory_blocked: bool = False

    @property
    def all_tags(self) -> tuple[str, ...]:
        if self.memory_blocked:
            return ()
        return (*self.dietary_tags, *self.accessibility_tags, *self.hub_codes)


_MEMORY_BLOCKED_STATES: frozenset[str] = frozenset(('not_granted', 'withheld'))
_PREF_DIET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('allergen', re.compile(r'allerg|peanut|tree\s*nut|nut_allerg|sesame|shellfish|anaphylax|过敏|花生|坚果|芝麻|海鲜过敏', re.IGNORECASE)),
    ('halal', re.compile(r'\bhalal\b|\bmuslim\b|清真|穆斯林', re.IGNORECASE)),
    ('no_pork', re.compile(r'no[_\s-]?pork|pork[- ]?free|不吃猪|无猪|不含猪', re.IGNORECASE)),
    ('vegan', re.compile(r'\bvegan\b|纯素', re.IGNORECASE)),
    ('vegetarian', re.compile(r'\bvegetarian\b|\bveggie\b|素食|吃素', re.IGNORECASE)),
    ('gluten_free', re.compile(r'gluten|celiac|coeliac|麸质|无麸质', re.IGNORECASE)),
)
_PREF_ACCESS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('wheelchair', re.compile(r'wheelchair|step[- ]?free|barrier[- ]?free|轮椅|无障碍', re.IGNORECASE)),
    ('mobility', re.compile(r'mobility|limited\s+walking|cane|crutch|行动不便|腿脚不便|拄拐', re.IGNORECASE)),
    ('senior', re.compile(r'\bsenior\b|\belderly\b|\bolder\s+adult|老人|长辈|父母|年长', re.IGNORECASE)),
    ('stroller', re.compile(r'stroller|pram|buggy|婴儿车|推车', re.IGNORECASE)),
    ('family_kids', re.compile(r'\bfamily\b|\bkids?\b|\bchild(?:ren)?\b|\btoddler\b|亲子|带娃|孩子|儿童|小孩', re.IGNORECASE)),
)

# Closed 22-tool domain mapping (Stage 2 spec §2 PR 2; validated against REGISTERED_TOOLS_22).
_KB_DOMAIN_TOOL_MAP: Mapping[str, tuple[str, ...]] = MappingProxyType({
    'payments-tax-refund-and-shopping': ('payment-guide', 'currency'),
    'food-and-allergens': ('menu-order', 'show-cards'),
    'living-and-expat-ops': ('return-hotel', 'show-cards'),
    'transport': ('metro-guide', 'transport'),
    'transit-hubs-and-ports-240h': ('arrival', 'transport'),
    'attractions-booking-master': ('attraction-booking',),
    'care-and-wellness': ('local-support',),
    'policies-and-safety': ('local-support',),
    'accessibility-senior-and-solo-travel': ('local-support', 'show-cards'),
    'experiences-nightlife-family': ('picks', 'eat-play'),
    'corridors-and-decisions': ('roadbook', 'transport'),
    'events-cruise-gba': ('picks', 'transport'),
    'winter-ski-and-outdoor': ('picks', 'local-support'),
    'services-and-channels': ('show-cards',),
    'sourcing-and-trade-fairs': ('translation', 'payment-guide'),
})
_HOTEL_SUBTOPIC_RE = re.compile(r'hotel|check[-_ ]?in|lodging|accommodat|酒店|入住|回酒店', re.IGNORECASE)


def _scan_pref_blob(blob: str, diet_out: list[str], access_out: list[str], hub_out: list[str]) -> None:
    if not blob:
        return
    for tag, pat in _PREF_DIET_PATTERNS:
        if tag not in diet_out and pat.search(blob):
            diet_out.append(tag)
    for tag, pat in _PREF_ACCESS_PATTERNS:
        if tag not in access_out and pat.search(blob):
            access_out.append(tag)
    for m in _IATA_RE.finditer(blob):
        code = m.group(0)
        if code not in hub_out:
            hub_out.append(code)


def extract_preference_signals(state: Any) -> PreferenceSignals:
    """Extract authorized zero-PII preference tags from `TurnState` for deterministic KB reranking.

    STRICT ALLOWLIST PRIVACY BOUNDARY (fail-closed):
    - ONLY `state.memory == 'given'` may read traveler/safety_profile/memory/trip fields.
    - `state.memory == 'empty'` may ONLY read current-turn explicit `safety_profile` constraints
      with `source == 'turn'` (never `file` / `history` / `message`, and never `traveler` or `trip`);
      when none exist, returns `memory_blocked=True`.
    - `state.memory is None`, `''`, `'not_granted'`, `'withheld'`, `'revoked'`, `'denied'`,
      or ANY other value fails closed immediately with `memory_blocked=True` and ZERO reads.
    """
    if state is None:
        return PreferenceSignals(permission_state='none', memory_blocked=True)
    raw_mem = getattr(state, 'memory', None)
    if not isinstance(raw_mem, str):
        return PreferenceSignals(permission_state='none', memory_blocked=True)
    mem_state = raw_mem.strip().lower()
    if mem_state not in ('given', 'empty'):
        return PreferenceSignals(permission_state=mem_state or 'none', memory_blocked=True)

    diet_tags: list[str] = []
    access_tags: list[str] = []
    hub_codes: list[str] = []

    if mem_state == 'empty':
        # Only current-turn explicit `source == 'turn'` constraints may be consumed; zero file/history/trip reads.
        prof = getattr(state, 'safety_profile', None)
        if prof is not None:
            for stated in getattr(prof, 'constraints', ()) or ():
                if getattr(stated, 'source', '') != 'turn':
                    continue
                key = str(getattr(stated, 'key', '') or '')
                if key:
                    _scan_pref_blob(key, diet_tags, access_tags, hub_codes)
        if not (diet_tags or access_tags or hub_codes):
            return PreferenceSignals(permission_state='empty', memory_blocked=True)
        return PreferenceSignals(
            dietary_tags=tuple(diet_tags),
            accessibility_tags=tuple(access_tags),
            hub_codes=tuple(hub_codes),
            permission_state='empty',
            memory_blocked=False,
        )

    # mem_state == 'given' (explicitly authorized)
    memory_filtered = bool(getattr(state, 'memory_filtered', False))

    # 1. `state.safety_profile`
    prof = getattr(state, 'safety_profile', None)
    if prof is not None:
        for stated in getattr(prof, 'constraints', ()) or ():
            key = str(getattr(stated, 'key', '') or '')
            if key:
                _scan_pref_blob(key, diet_tags, access_tags, hub_codes)

    # 2. Authorized `state.traveler.entries`
    if not memory_filtered:
        traveler = getattr(state, 'traveler', None)
        for entry in getattr(traveler, 'entries', ()) or ():
            blob = f"{getattr(entry, 'key', '')} {getattr(entry, 'text', '')}"
            _scan_pref_blob(blob, diet_tags, access_tags, hub_codes)

    # 3. Authorized `memory_items` / `service_prefs` / `planning_slots`
    if not memory_filtered:
        for item in getattr(state, 'memory_items', ()) or ():
            if isinstance(item, Mapping):
                blob = f"{item.get('key', '')} {item.get('category', '')} {item.get('value', '')} {item.get('text', '')}"
            else:
                blob = f"{getattr(item, 'key', '')} {getattr(item, 'category', '')} {getattr(item, 'text', '')} {getattr(item, 'value', '')}"
            _scan_pref_blob(blob, diet_tags, access_tags, hub_codes)
        for obj_name in ('service_prefs', 'planning_slots'):
            obj = getattr(state, obj_name, None)
            if obj is not None:
                if isinstance(obj, Mapping):
                    blob = ' '.join(f'{k} {v}' for k, v in obj.items() if v)
                else:
                    blob = ' '.join(
                        f'{k} {v}' for k, v in vars(obj).items()
                        if not k.startswith('_') and v
                    ) if hasattr(obj, '__dict__') else ''
                _scan_pref_blob(blob, diet_tags, access_tags, hub_codes)

    # 4. Authorized `state.trip` arrival hub codes (saved / preview lines)
    trip = getattr(state, 'trip', None)
    if trip is not None:
        for line in (*(getattr(trip, 'saved', ()) or ()), *(getattr(trip, 'preview', ()) or ())):
            if isinstance(line, str) and line:
                for m in _IATA_RE.finditer(line):
                    code = m.group(0)
                    if code not in hub_codes:
                        hub_codes.append(code)

    return PreferenceSignals(
        dietary_tags=tuple(diet_tags),
        accessibility_tags=tuple(access_tags),
        hub_codes=tuple(hub_codes),
        permission_state='given',
        memory_blocked=False,
    )


def map_grounding_tools(
    grounding: TurnGroundingResult | None,
    *,
    max_tools: int = 3,
) -> tuple[str, ...]:
    """Deterministically map a TurnGroundingResult onto closed 22-tool chips (<= 3, priority-ordered)."""
    if grounding is None or not grounding.enabled:
        return ()
    tools: list[str] = []

    def _add(t: str) -> None:
        if t not in tools:
            tools.append(t)

    # Priority 1: Life-safety & mandatory disclaimers
    if grounding.requires_nonclinical_disclaimer:
        _add('local-support')
    if grounding.requires_allergen_disclaimer:
        _add('menu-order')
        _add('show-cards')
    # Priority 2: Official-only attraction booking & audio guides
    if grounding.has_official_only or grounding.rule_ids:
        _add('attraction-booking')
    if grounding.audio_route_ids:
        _add('roadbook')
        _add('picks')
    # Priority 3: Matched KB blocks' domains & hotel subtopics
    for blk in grounding.blocks:
        if _HOTEL_SUBTOPIC_RE.search(f'{blk.entry_id} {blk.subtopic} {blk.title}'):
            _add('return-hotel')
            _add('show-cards')
        for tool_id in _KB_DOMAIN_TOOL_MAP.get(blk.domain, ()):
            _add(tool_id)
    # Priority 4: Matched domain list fallback
    for dom in grounding.matched_domains:
        for tool_id in _KB_DOMAIN_TOOL_MAP.get(dom, ()):
            _add(tool_id)

    return tuple(tools[:max(1, min(3, max_tools))])


def kb_card_projection_hint(
    grounding: TurnGroundingResult | None,
    *,
    locale: str = 'en',
) -> str | None:
    """Cache-safe Section ⑦ text-card separation hint (zero PII, never enters prefix_key())."""
    if grounding is None or not grounding.enabled:
        return None
    has_official_sources = any(
        blk.is_official and blk.source_tier in ('S1', 'S2') and blk.evidence_level != 'community_experience' and blk.source_urls
        for blk in grounding.blocks
    )
    has_rich_cards = bool(
        grounding.place_ids
        or grounding.rule_ids
        or grounding.has_official_only
        or grounding.audio_route_ids
        or has_official_sources
        or map_grounding_tools(grounding)
    )
    if not has_rich_cards:
        return None
    if str(locale or '').lower().startswith('zh'):
        return (
            '卡片分工提示：本轮回复下方会自动附上核验地点卡、官方渠道来源卡或快捷工具条；'
            '正文请聚焦 2–4 句核心决策结论与避坑顺序（控制在一屏内），不要重复抄写长网址或整张清单。'
        )
    return (
        'Card separation note: verified place cards, official source link cards, and/or quick tool chips are '
        'attached automatically below this reply. Keep prose concise (2–4 key decision sentences and pitfall order '
        'within one screen) without copying long URLs or full lists verbatim.'
    )


def build_kb_evidence_records(
    grounding: TurnGroundingResult | None,
    *,
    locale: str = 'en',
    as_of: date | datetime | str | None = None,
) -> dict[str, Any]:
    """Build structured zero-network KB evidence payload for `EvidenceStore` ingestion in Step 6."""
    if grounding is None:
        return {'blocks': (), 'places': (), 'booking_rules': (), 'official_sources': (), 'turn_cities': ()}

    loc = normalize_voice_lens_locale(locale)
    today = _today_shanghai(as_of)

    block_records: list[dict[str, Any]] = []
    official_sources: list[tuple[str, str, str]] = []
    seen_urls: set[str] = set()
    for blk in grounding.blocks:
        blk = _apply_cny_recheck_suppression_to_block(blk, loc)
        is_s1_s2 = bool(
            blk.is_official
            and blk.source_tier in ('S1', 'S2')
            and blk.evidence_level != 'community_experience'
        )
        urls = tuple(u for u in blk.source_urls if isinstance(u, str) and u.startswith('https://')) if is_s1_s2 else ()
        block_records.append({
            'entry_id': blk.entry_id,
            'domain': blk.domain,
            'subtopic': blk.subtopic,
            'title': blk.title,
            'summary': blk.summary,
            'actionable_steps': list(blk.actionable_steps),
            'warnings': list(blk.warnings),
            'evidence_level': blk.evidence_level,
            'source_tier': blk.source_tier,
            'is_official': is_s1_s2,
            'dual_verified': bool(getattr(blk, 'dual_verified', False)),
            'checked_on': blk.checked_on,
            'expires_on': blk.expires_on,
            'is_expired': blk.is_expired,
            'official_only': blk.official_only,
            'requires_allergen_disclaimer': blk.requires_allergen_disclaimer,
            'requires_nonclinical_disclaimer': blk.requires_nonclinical_disclaimer,
            'source_urls': list(urls),
        })
        if is_s1_s2:
            for u in urls:
                if u not in seen_urls:
                    seen_urls.add(u)
                    official_sources.append((blk.entry_id, blk.title, u))

    place_records: list[dict[str, Any]] = []
    seen_pids: set[str] = set()
    for pid in grounding.place_ids:
        if pid in seen_pids:
            continue
        seen_pids.add(pid)
        raw_place = resolve_place_by_id(pid)
        if raw_place is None:
            continue
        place_records.append({
            'place_id': pid,
            'city': str(raw_place.get('city') or ''),
            'name_zh': str(raw_place.get('name_zh') or ''),
            'name_en': str(raw_place.get('name_en') or ''),
            'address_zh': str(raw_place.get('address_zh') or ''),
            'hours_zh': raw_place.get('hours_zh'),
            'official_url': raw_place.get('official_url'),
        })

    rule_records: list[dict[str, Any]] = []
    seen_rids: set[str] = set()
    try:
        rules_doc = get_booking_rules()
        rules_by_id = {str(r['id']): r for r in rules_doc.get('rules') or ()}
        for rid in grounding.rule_ids:
            if rid in seen_rids or rid not in rules_by_id:
                continue
            seen_rids.add(rid)
            rule = rules_by_id[rid]
            official_match = match_official_only(venue_id=rid)
            rule_records.append(
                _format_booking_rule_record(
                    rule, doc=rules_doc, official_match=official_match, locale=loc, today=today,
                )
            )
    except Exception:
        pass

    return {
        'blocks': tuple(block_records),
        'places': tuple(place_records),
        'booking_rules': tuple(rule_records),
        'official_sources': tuple(official_sources),
        'turn_cities': tuple(grounding.turn_cities),
    }


@dataclass(frozen=True)
class TurnGroundingResult:
    """Structured per-turn KB grounding result attached to `TurnResult.grounding_bundle` and `trace['domain_kb']`.

    Strictly never written into `prefix_key()` and contains zero user PII.
    """
    bundle: dk_grounding.DomainGroundingBundle
    turn_cities: tuple[str, ...] = ()
    place_ids: tuple[str, ...] = ()
    rule_ids: tuple[str, ...] = ()
    audio_route_ids: tuple[str, ...] = ()
    deduped_entry_ids: tuple[str, ...] = ()
    superseded_f1_keys: tuple[str, ...] = ()
    below_threshold_count: int = 0
    skipped_reason: str | None = None
    preference_rerank_applied: bool = False
    preference_memory_blocked: bool = False

    @property
    def enabled(self) -> bool:
        return self.bundle.enabled

    @property
    def blocks(self) -> tuple[dk_grounding.DomainGroundingBlock, ...]:
        return self.bundle.blocks

    @property
    def prompt_text(self) -> str:
        return self.bundle.prompt_text

    @property
    def source_urls(self) -> tuple[str, ...]:
        return self.bundle.source_urls

    @property
    def has_expired(self) -> bool:
        return self.bundle.has_expired

    @property
    def requires_allergen_disclaimer(self) -> bool:
        return self.bundle.requires_allergen_disclaimer

    @property
    def requires_nonclinical_disclaimer(self) -> bool:
        return self.bundle.requires_nonclinical_disclaimer

    @property
    def has_official_only(self) -> bool:
        return self.bundle.has_official_only

    @property
    def matched_domains(self) -> tuple[str, ...]:
        return self.bundle.matched_domains

    def to_trace(self) -> dict[str, Any]:
        """Zero-PII structured metadata dictionary for `TurnResult.trace['domain_kb']`."""
        return {
            'enabled': self.bundle.enabled,
            'locale': self.bundle.locale,
            'as_of': self.bundle.as_of,
            'turn_cities': list(self.turn_cities),
            'matched_domains': list(self.bundle.matched_domains),
            'entry_ids': [b.entry_id for b in self.bundle.blocks],
            'evidence_levels': {b.entry_id: b.evidence_level for b in self.bundle.blocks},
            'source_tiers': {b.entry_id: b.source_tier for b in self.bundle.blocks},
            'place_ids': list(self.place_ids),
            'rule_ids': list(self.rule_ids),
            'audio_route_ids': list(self.audio_route_ids),
            'deduped_entry_ids': list(self.deduped_entry_ids),
            'superseded_f1_keys': list(self.superseded_f1_keys),
            'below_threshold_count': self.below_threshold_count,
            'char_count': self.bundle.char_count,
            'has_expired': self.bundle.has_expired,
            'requires_allergen_disclaimer': self.bundle.requires_allergen_disclaimer,
            'requires_nonclinical_disclaimer': self.bundle.requires_nonclinical_disclaimer,
            'has_official_only': self.bundle.has_official_only,
            'truncated': self.bundle.truncated,
            'skipped_reason': self.skipped_reason,
            'preference_rerank_applied': self.preference_rerank_applied,
            'preference_memory_blocked': self.preference_memory_blocked,
        }


def _is_zh_ack_concat(text: str) -> bool:
    """O(n) greedy peel verifying whether a short CJK string is 1..3 pure acknowledgement tokens (e.g. '好的谢谢')."""
    rem = text
    for _ in range(3):
        if not rem:
            return True
        matched = False
        for piece in _ZH_ACK_PIECES:
            if rem.startswith(piece):
                rem = rem[len(piece):]
                matched = True
                break
        if not matched:
            return False
    return not rem


def _is_low_info_or_greeting(text: str) -> bool:
    """Linear-time check for pure greetings, bare acknowledgements, or ultra-short non-informational utterances."""
    if type(text) is not str:
        return True
    # P0-1: hard length pre-check guarantees O(1) fast-reject for any long/adversarial input before regex work.
    if len(text) > _LOW_INFO_MAX_CHARS * 2:
        return False
    cleaned = unicodedata.normalize('NFC', _strip_controls(text))
    if not cleaned:
        return True
    if len(cleaned) > _LOW_INFO_MAX_CHARS:
        return False
    stripped_punct = _LOW_INFO_SPLIT_RE.sub('', cleaned)
    if len(stripped_punct) <= 1:
        return True
    if stripped_punct.isascii() and len(stripped_punct) <= 2 and not stripped_punct.isdigit():
        return True
    norm_phrase = ' '.join(p for p in _LOW_INFO_SPLIT_RE.split(cleaned.casefold()) if p)
    if norm_phrase in _LOW_INFO_PHRASES:
        return True
    parts = [p for p in _LOW_INFO_SPLIT_RE.split(cleaned) if p]
    if 1 <= len(parts) <= 4 and all(_LOW_INFO_SINGLE_RE.fullmatch(p) for p in parts):
        return True
    if len(stripped_punct) <= 12 and _is_zh_ack_concat(stripped_punct):
        return True
    return False


# Generic domain/category prefixes that MUST NEVER act as entity-dedupe keys (P1-1).
_GENERIC_DEDUPE_TOKENS: frozenset[str] = frozenset((
    'transport', 'payment', 'payments', 'booking', 'attraction', 'attractions',
    'emergency', 'business', 'access', 'accessibility', 'venue', 'venues', 'food',
    'medical', 'safety', 'policy', 'policies', 'entry', 'travel', 'guide', 'guides',
    'rules', 'ticket', 'tickets', 'china', 'official', 'card', 'fact', 'general',
    'community', 'pitfalls', 'services', 'channels', 'experiences', 'culture',
    'museum', 'palace', 'park', 'airport', 'metro', 'station', 'rail', 'hsr',
    'train', 'hotel', 'city', 'cities', 'nationwide', 'landmark', 'tips', 'info',
    'venue-transport', 'passport-booking', 'booking-rules', 'booking-s1',
))

# Distinct specialized subtopics that MUST NOT collide with general booking/info cards of the same venue (P1-1).
_SUBTOPIC_QUALIFIERS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    'accessibility': ('accessibility', 'wheelchair', 'barrier-free', 'step-free', '无障碍', '轮椅', '婴儿车'),
    'passport_change': ('passport-change', 'passport_change', 'new-passport', 'old-passport', '换护照', '新护照', '旧护照'),
    'refund_change': ('refund', 'cancel', 'reschedule', '退票', '改签', '退款'),
    'bag_storage': ('bag-storage', 'bag-transfer', 'luggage', 'locker', '寄存', '存包'),
    'boat_cruise': ('boat', 'cruise', 'ferry', '游船', '画舫', '渡轮'),
    'photo_route': ('photo', 'moat-route', 'route', '拍照', '机位', '游览路线'),
    'food_dining': ('coffee', 'cafe', 'restaurant', 'dining', '咖啡', '餐厅', '美食'),
})


def _extract_subtopics(text: str) -> frozenset[str]:
    folded = unicodedata.normalize('NFC', text).casefold()
    found: set[str] = set()
    for tag, markers in _SUBTOPIC_QUALIFIERS.items():
        if any(m in folded for m in markers):
            found.add(tag)
    return frozenset(found)


def _extract_leaf_entity_slug(identifier: str) -> tuple[str, str]:
    """Return `(raw_leaf, city_stripped_leaf)` from the final dotted/colon segment only (P1-1)."""
    norm = identifier.strip().casefold().replace('_', '-')
    if not norm:
        return '', ''
    # Take only the final segment after '.' or ':'
    leaf = re.split(r'[.:]+', norm)[-1]
    if not leaf or leaf in _GENERIC_DEDUPE_TOKENS:
        return '', ''
    tables = _load_geo_lexicon_tables()
    if leaf in tables.alias_to_kb_slug:
        return '', ''
    # Strip leading city prefix (e.g. 'beijing-palace-museum' -> 'palace-museum') for cross-schema matching
    stripped = leaf
    parts = leaf.split('-')
    if len(parts) >= 2:
        if parts[0] in tables.alias_to_kb_slug:
            cand = '-'.join(parts[1:])
            if cand and cand not in _GENERIC_DEDUPE_TOKENS:
                stripped = cand
        elif len(parts) >= 3 and f'{parts[0]}_{parts[1]}' in tables.alias_to_kb_slug:
            cand = '-'.join(parts[2:])
            if cand and cand not in _GENERIC_DEDUPE_TOKENS:
                stripped = cand
    return leaf, stripped


def _extract_explicit_city_set(text: str, *, canonical_cities: Sequence[str] = ()) -> frozenset[str]:
    cities: set[str] = set()
    for c in canonical_cities:
        if isinstance(c, str) and c and c != 'nationwide':
            cities.add(c.casefold())
    if text:
        tables = _load_geo_lexicon_tables()
        for seg in re.split(r'[^a-zA-Z0-9_\u4e00-\u9fff]+', text.casefold()):
            if seg and len(seg) >= 2 and seg not in _FREE_TEXT_SKIP_ALIASES:
                hit = tables.alias_to_kb_slug.get(seg)
                if hit and hit != 'nationwide':
                    cities.add(hit)
        for c in _scan_explicit_cities(text):
            if c != 'nationwide':
                cities.add(c)
    return frozenset(cities)


def _extract_venue_ids(text: str) -> frozenset[str]:
    ids: set[str] = set()
    for _, pid, rid in _scan_known_venues(text):
        if rid:
            ids.add(f'rule:{rid}')
        if pid:
            ids.add(f'place:{pid}')
    return frozenset(ids)


def _f1_card_signals(card: Any, f1_meta: Mapping[str, Mapping[str, Any]] | None) -> dict[str, Any]:
    """Extract comparable id, leaf entity slug, cities, subtopics, checked_on, expiry, and dual_verified."""
    key = str(getattr(card, 'key', '') or '')
    meta = (f1_meta or {}).get(key) or {}
    checked_on = str(meta.get('verified_on') or '')
    if not checked_on:
        m = re.search(r'(\d{4}-\d{2}-\d{2})', str(getattr(card, 'text', '') or ''))
        if m:
            checked_on = m.group(1)
    dual_verified = bool(meta.get('dual_verified', False))
    is_expired = bool(meta.get('is_expired', False))
    source_id = str(meta.get('source_id') or '')

    leaves: set[str] = set()
    for raw_id in (key, source_id):
        raw_leaf, stripped_leaf = _extract_leaf_entity_slug(raw_id)
        if raw_leaf:
            leaves.add(raw_leaf)
        if stripped_leaf:
            leaves.add(stripped_leaf)

    title_line = str(getattr(card, 'text', '') or '').split('\n', 1)[0][:120]
    sig_text = f'{key} {source_id} {title_line}'
    return {
        'key': key,
        'source_id': source_id,
        'checked_on': checked_on,
        'dual_verified': dual_verified,
        'is_expired': is_expired,
        'leaves': frozenset(leaves),
        'cities': _extract_explicit_city_set(sig_text),
        'subtopics': _extract_subtopics(sig_text),
        'venues': _extract_venue_ids(sig_text),
    }


def _block_overlaps_f1(
    block: dk_grounding.DomainGroundingBlock,
    f1_sig: Mapping[str, Any],
    *,
    block_cities: frozenset[str] = frozenset(),
) -> bool:
    """Precision F-1 vs Domain KB dedupe: same entity & subtopic only; never cross-city or subtopic-colliding (P1-1)."""
    eid_norm = block.entry_id.casefold().replace('_', '-')
    key_norm = str(f1_sig['key']).casefold().replace('_', '-')
    src_norm = str(f1_sig['source_id']).casefold().replace('_', '-')
    if eid_norm == key_norm or (src_norm and eid_norm == src_norm):
        return True

    # 1. Cross-city guard: cards about disjoint cities NEVER duplicate or supersede each other
    f1_cities = f1_sig['cities']
    eff_block_cities = block_cities or _extract_explicit_city_set(f'{block.entry_id} {block.title}')
    if eff_block_cities and f1_cities and not (eff_block_cities & f1_cities):
        return False

    # 2. Subtopic guard: distinct specialized subtopics (e.g. accessibility/wheelchair, boat, passport-change, refund)
    #    on the same venue MUST NOT collide with general booking cards
    block_subtopics = _extract_subtopics(f'{block.entry_id} {block.subtopic} {block.title}')
    f1_subtopics = f1_sig['subtopics']
    if block_subtopics != f1_subtopics:
        return False

    # 3. Specific leaf-slug match (excluding generic domain/category tokens and city names)
    raw_leaf, stripped_leaf = _extract_leaf_entity_slug(block.entry_id)
    block_leaves = {s for s in (raw_leaf, stripped_leaf) if s and len(s) >= 6}
    if block_leaves & f1_sig['leaves']:
        return True

    # 4. Canonical venue match (same place_id or rule_id, already verified same city & same subtopic)
    if f1_sig['venues']:
        block_venues = _extract_venue_ids(f'{block.entry_id} {block.title}')
        if block_venues & f1_sig['venues']:
            return True

    return False


def _block_beats_f1(
    block: dk_grounding.DomainGroundingBlock,
    block_dual_verified: bool,
    f1_sig: Mapping[str, Any],
) -> bool:
    """Prefer fresh over expired, then `dual_verified=True`, then strictly newer `checked_on` (P1-2)."""
    f1_expired = bool(f1_sig.get('is_expired', False))
    # P1-2: an expired KB block MUST NEVER supersede a non-expired F-1 card
    if block.is_expired and not f1_expired:
        return False
    if f1_expired and not block.is_expired:
        return True
    f1_dv = bool(f1_sig['dual_verified'])
    if block_dual_verified != f1_dv:
        return block_dual_verified
    b_date = block.checked_on or ''
    f_date = str(f1_sig['checked_on'] or '')
    return bool(b_date and f_date and b_date > f_date)


def _kb_block_excluded_by_without_domains(
    block: dk_grounding.DomainGroundingBlock,
    without_domains: Sequence[str],
) -> bool:
    if not without_domains:
        return False
    excluded = {d.casefold() for d in without_domains}
    if 'entry' in excluded:
        if block.domain == 'transit-hubs-and-ports-240h':
            return True
        lowered = f'{block.entry_id} {block.entry_domain} {block.subtopic}'.casefold()
        if any(tok in lowered for tok in ('visa-free', 'visa_free', 'transit-240h', '240h', 'unilateral-visa', 'mutual-visa')):
            return True
    if block.domain.casefold() in excluded or block.entry_domain.casefold() in excluded:
        return True
    return False


def _rebuild_filtered_bundle(
    bundle: dk_grounding.DomainGroundingBundle,
    kept_blocks: Sequence[dk_grounding.DomainGroundingBlock],
    *,
    max_chars: int,
) -> dk_grounding.DomainGroundingBundle:
    """Reassemble a DomainGroundingBundle after threshold/dedupe filtering, preserving intact safety notices."""
    if not kept_blocks:
        return dk_grounding._empty_bundle(
            enabled=bundle.enabled,
            locale=bundle.locale,
            as_of=bundle.as_of,
            matched_domains=bundle.matched_domains,
            truncated=bundle.truncated,
        )

    loc = bundle.locale
    full_header = dk_grounding._prompt_header(loc, compact=False)
    compact_header = dk_grounding._prompt_header(loc, compact=True)

    final_blocks: list[dk_grounding.DomainGroundingBlock] = []
    truncated = bundle.truncated
    chosen_header = full_header

    for blk in kept_blocks:
        tentative = [*final_blocks, blk]
        notices = dk_grounding._mandatory_notices(
            loc,
            has_expired=any(b.is_expired for b in tentative),
            requires_allergen=any(b.requires_allergen_disclaimer for b in tentative),
            requires_nonclinical=any(b.requires_nonclinical_disclaimer for b in tentative),
            has_official_only=any(b.official_only for b in tentative),
        )
        assembled = dk_grounding._assemble_prompt(full_header, [b.rendered_text for b in tentative], notices)
        if len(assembled) <= max_chars:
            final_blocks.append(blk)
            chosen_header = full_header
            continue
        assembled_compact = dk_grounding._assemble_prompt(compact_header, [b.rendered_text for b in tentative], notices)
        if len(assembled_compact) <= max_chars:
            final_blocks.append(blk)
            chosen_header = compact_header
            truncated = True
            continue
        truncated = True
        break

    if not final_blocks:
        return dk_grounding._empty_bundle(
            enabled=bundle.enabled,
            locale=loc,
            as_of=bundle.as_of,
            matched_domains=bundle.matched_domains,
            truncated=True,
        )

    has_expired = any(b.is_expired for b in final_blocks)
    requires_allergen = any(b.requires_allergen_disclaimer for b in final_blocks)
    requires_nonclinical = any(b.requires_nonclinical_disclaimer for b in final_blocks)
    has_official_only = any(b.official_only for b in final_blocks)
    notices = dk_grounding._mandatory_notices(
        loc,
        has_expired=has_expired,
        requires_allergen=requires_allergen,
        requires_nonclinical=requires_nonclinical,
        has_official_only=has_official_only,
    )
    prompt_text = dk_grounding._assemble_prompt(chosen_header, [b.rendered_text for b in final_blocks], notices)
    if len(prompt_text) > max_chars:
        return dk_grounding._empty_bundle(
            enabled=bundle.enabled,
            locale=loc,
            as_of=bundle.as_of,
            matched_domains=bundle.matched_domains,
            truncated=True,
        )

    all_urls: list[str] = []
    seen_urls: set[str] = set()
    domains_out: list[str] = []
    for b in final_blocks:
        if b.domain and b.domain not in domains_out:
            domains_out.append(b.domain)
        for url in b.source_urls:
            if url not in seen_urls:
                seen_urls.add(url)
                all_urls.append(url)

    return dk_grounding.DomainGroundingBundle(
        enabled=True,
        locale=loc,
        as_of=bundle.as_of,
        matched_domains=tuple(domains_out) or bundle.matched_domains,
        blocks=tuple(final_blocks),
        prompt_text=prompt_text,
        source_urls=tuple(all_urls),
        has_expired=has_expired,
        requires_allergen_disclaimer=requires_allergen,
        requires_nonclinical_disclaimer=requires_nonclinical,
        has_official_only=has_official_only,
        truncated=truncated,
        char_count=len(prompt_text),
    )


_AUDIO_GUIDE_INTENT_RE = re.compile(
    r'导览|语音导览|讲解|漫步|步行路线|逛一天|city\s*walk|audio\s*guide|walking\s*tour|'
    r'audioguide|visite\s+guidée|stadtrundgang|音声ガイド|오디오\s*가이드|аудиогид|guía\s+de\s+audio',
    re.IGNORECASE,
)


def _collect_hit_ids(
    request_text: str,
    turn_cities: tuple[str, ...],
    blocks: Sequence[dk_grounding.DomainGroundingBlock],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Collect structured `(place_ids, rule_ids, audio_route_ids)` from turn-resolved entities only (RT-03).

    NEVER synthesizes unrelated venues or official booking rules from retrieved KB article titles.
    When `turn_cities` is non-empty, strictly filters out any out-of-city `place_id` / `rule_id`
    (honoring shared-prefecture mappings such as `deyang` <-> `chengdu` and `dujiangyan` <-> `chengdu`).
    """
    del blocks  # RT-03: retrieved KB titles must never independently inject new venues/rules.
    place_ids: list[str] = []
    rule_ids: list[str] = []
    audio_route_ids: list[str] = []
    allowed_cities: frozenset[str] = frozenset(turn_cities)

    def _city_allowed(v_city: str, pid: str | None) -> bool:
        if not allowed_cities:
            return True
        if v_city:
            if v_city in allowed_cities:
                return True
            parent = _SHARED_PREFECTURE_CITY_MAP.get(v_city)
            if parent and parent in allowed_cities:
                return True
            return False
        if pid:
            raw_place = resolve_place_by_id(pid)
            if raw_place is not None:
                p_city = normalize_kb_city_slug(raw_place.get('city'))
                if p_city and p_city not in allowed_cities:
                    dist_slug = normalize_kb_city_slug(raw_place.get('district_zh'))
                    if not (dist_slug and dist_slug in allowed_cities):
                        return False
        return True

    # 1. Venues directly named in request_text via longest-span consuming resolution
    for v_city, pid, rid in _scan_known_venues(request_text):
        if not _city_allowed(v_city, pid):
            continue
        if pid and pid not in place_ids:
            place_ids.append(pid)
        if rid and rid not in rule_ids:
            rule_ids.append(rid)

    # 2. Audio guide routes when turn asks about walking/audio guides in a covered city
    if turn_cities and _AUDIO_GUIDE_INTENT_RE.search(request_text):
        try:
            corpus = get_audio_guide_corpus()
            for kb_city in turn_cities[:2]:
                ag_city = normalize_audio_guide_city_slug(kb_city)
                if ag_city and ag_city in corpus.city_packs:
                    for tour in corpus.city_packs[ag_city].tours[:3]:
                        if tour.tour_id not in audio_route_ids:
                            audio_route_ids.append(tour.tour_id)
        except Exception:
            pass

    return tuple(place_ids[:6]), tuple(rule_ids[:6]), tuple(audio_route_ids[:6])


def build_turn_grounding(
    request_text: str,
    *,
    locale: str = 'en',
    as_of: date | datetime | str | None = None,
    intent_channel: str = 'model',
    intent_key: str = 'general',
    attached_entity: object | None = None,
    state_city: object | None = None,
    existing_f1_cards: Sequence[Any] = (),
    existing_f1_meta: Mapping[str, Mapping[str, Any]] | None = None,
    intent_named_card_keys: frozenset[str] | set[str] = frozenset(),
    without_domains: Sequence[str] = (),
    max_entries: int = DEFAULT_TURN_KB_MAX_ENTRIES,
    max_chars: int = DEFAULT_TURN_KB_MAX_CHARS,
    min_score: float = MIN_GROUNDING_BM25_SCORE,
    preference_signals: PreferenceSignals | None = None,
    enforce_switch: bool = True,
    env: Mapping[str, str] | None = None,
    root: Path | None = None,
) -> TurnGroundingResult:
    """Build turn-local Section ⑥ Domain KB grounding with intent gating, confidence threshold, and F-1 dedupe."""
    norm_loc = dk_grounding._normalize_locale(locale)

    if enforce_switch and not dk_grounding.is_domain_kb_grounding_enabled(env):
        return TurnGroundingResult(
            bundle=dk_grounding._empty_bundle(enabled=False, locale=norm_loc, as_of=None),
            skipped_reason='switch_off',
        )

    as_of_date = _today_shanghai(as_of)
    as_of_iso = as_of_date.isoformat()

    # Intent gate: skip program, fixed_only, legacy, trip_edit
    if intent_channel in _SKIP_CHANNELS or intent_key in _SKIP_INTENT_KEYS:
        return TurnGroundingResult(
            bundle=dk_grounding._empty_bundle(enabled=True, locale=norm_loc, as_of=as_of_iso),
            skipped_reason=f'intent_skipped:{intent_key if intent_key in _SKIP_INTENT_KEYS else intent_channel}',
        )

    # Low-info short utterance / pure greeting gate
    if _is_low_info_or_greeting(request_text):
        return TurnGroundingResult(
            bundle=dk_grounding._empty_bundle(enabled=True, locale=norm_loc, as_of=as_of_iso),
            skipped_reason='low_info_or_greeting',
        )

    effective_max_chars = min(max_chars, DEFAULT_TURN_KB_MAX_CHARS)
    if effective_max_chars < 160:
        return TurnGroundingResult(
            bundle=dk_grounding._empty_bundle(enabled=True, locale=norm_loc, as_of=as_of_iso, truncated=True),
            skipped_reason='budget_exhausted',
        )

    # Turn-local geo scoping (Priority ① text > ② attached_entity.city > ③ deictic state_city)
    turn_cities = resolve_turn_kb_cities(
        request_text,
        attached_entity=attached_entity,
        state_city=state_city,
        locale=norm_loc,
    )
    city_hint: str | None = None
    if turn_cities:
        joined = ','.join(turn_cities)
        if len(joined) <= dk_grounding.MAX_CITY_HINT_CHARS:
            city_hint = joined
        else:
            # Cap safely within MAX_CITY_HINT_CHARS while preserving priority order
            kept_c: list[str] = []
            for c in turn_cities:
                cand = ','.join((*kept_c, c))
                if len(cand) <= dk_grounding.MAX_CITY_HINT_CHARS:
                    kept_c.append(c)
            city_hint = ','.join(kept_c) if kept_c else turn_cities[0][:dk_grounding.MAX_CITY_HINT_CHARS]

    pref_memory_blocked = bool(preference_signals is not None and preference_signals.memory_blocked)
    pref_boost_tags = () if (preference_signals is None or pref_memory_blocked) else preference_signals.all_tags

    # Fast path: only over-fetch extra candidates when F-1 dedupe or without_domains exclusion may drop hits.
    need_overfetch = bool(existing_f1_cards or without_domains)
    fetch_entries = min(max_entries + 2, dk_grounding.MAX_ENTRIES_CAP) if need_overfetch else max_entries
    fetch_chars = max(effective_max_chars, dk_grounding.DEFAULT_MAX_CHARS) if need_overfetch else effective_max_chars
    raw_bundle = dk_grounding.build_lio_domain_grounding(
        request_text,
        locale=norm_loc,
        city_hint=city_hint,
        as_of=as_of_date,
        max_entries=fetch_entries,
        max_chars=fetch_chars,
        enforce_switch=False,
        include_expired=True,
        preference_boost_tags=pref_boost_tags,
        root=root,
    )

    if not raw_bundle.blocks:
        place_ids, rule_ids, audio_route_ids = _collect_hit_ids(request_text, turn_cities, ())
        return TurnGroundingResult(
            bundle=raw_bundle,
            turn_cities=turn_cities,
            place_ids=place_ids,
            rule_ids=rule_ids,
            audio_route_ids=audio_route_ids,
            preference_rerank_applied=False,
            preference_memory_blocked=pref_memory_blocked,
        )

    kb = dk.load_domain_kb(root=root) if existing_f1_cards else None
    f1_sigs = [_f1_card_signals(c, existing_f1_meta) for c in existing_f1_cards] if existing_f1_cards else []
    protected_f1_keys = (set(intent_named_card_keys) | {'entry-rules'}) if existing_f1_cards else set()

    kept_blocks: list[dk_grounding.DomainGroundingBlock] = []
    deduped_entry_ids: list[str] = []
    # P1-2: map f1_key -> replacing_entry_id; ONLY emit superseded_f1_keys whose replacement survived budget pruning!
    pending_supersede: dict[str, str] = {}
    below_threshold_count = 0

    for blk in raw_bundle.blocks:
        if without_domains and _kb_block_excluded_by_without_domains(blk, without_domains):
            deduped_entry_ids.append(blk.entry_id)
            continue

        # Minimum BM25F confidence threshold (safety-critical allergen/nonclinical blocks use a slightly lower floor)
        effective_min = (min_score * 0.75) if (blk.requires_allergen_disclaimer or blk.requires_nonclinical_disclaimer) else min_score
        if blk.relevance_score < effective_min:
            below_threshold_count += 1
            continue

        if f1_sigs:
            rec = kb.entries_by_id.get(blk.entry_id) if kb is not None else None
            block_dv = bool(rec.raw_entry.get('dual_verified', False)) if rec is not None else False
            block_cities = _extract_explicit_city_set(
                f'{blk.entry_id} {blk.title}',
                canonical_cities=rec.cities_canonical if rec is not None else (),
            )
            # Deduplicate against existing 147 F-1 cards by exact id / entity leaf / venue (same city & subtopic only)
            overlap_f1 = next((sig for sig in f1_sigs if _block_overlaps_f1(blk, sig, block_cities=block_cities)), None)
            if overlap_f1 is not None:
                f1_key = str(overlap_f1['key'])
                if f1_key in protected_f1_keys or not _block_beats_f1(blk, block_dv, overlap_f1):
                    deduped_entry_ids.append(blk.entry_id)
                    continue
                pending_supersede.setdefault(f1_key, blk.entry_id)

        sanitized_blk = _apply_cny_recheck_suppression_to_block(blk, norm_loc)
        kept_blocks.append(sanitized_blk)
        if len(kept_blocks) >= max_entries:
            break

    # Fast path: reuse raw_bundle directly ONLY when every block survived unmodified and budget already holds.
    any_modified = any(a is not b for a, b in zip(kept_blocks, raw_bundle.blocks)) if len(kept_blocks) == len(raw_bundle.blocks) else True
    if not any_modified and raw_bundle.char_count <= effective_max_chars:
        final_bundle = raw_bundle
    else:
        final_bundle = _rebuild_filtered_bundle(raw_bundle, kept_blocks, max_chars=effective_max_chars)
    retained_entry_ids = {b.entry_id for b in final_bundle.blocks}
    superseded_f1_keys = tuple(
        f1_key for f1_key, repl_id in pending_supersede.items() if repl_id in retained_entry_ids
    )
    place_ids, rule_ids, audio_route_ids = _collect_hit_ids(request_text, turn_cities, final_bundle.blocks)

    return TurnGroundingResult(
        bundle=final_bundle,
        turn_cities=turn_cities,
        place_ids=place_ids,
        rule_ids=rule_ids,
        audio_route_ids=audio_route_ids,
        deduped_entry_ids=tuple(deduped_entry_ids),
        superseded_f1_keys=superseded_f1_keys,
        below_threshold_count=below_threshold_count,
        preference_rerank_applied=bool(pref_boost_tags and final_bundle.blocks),
        preference_memory_blocked=pref_memory_blocked,
    )
