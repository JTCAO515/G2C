"""G2C Build 109 (WS-2) — Full GB/T 2260 + 8-Language Multi-City Geo State Machine.

Deterministic, zero-network (`$0`), read-only (`formal_writes=0`) destination & multi-leg
resolution engine backed by the compiled GB/T 2260 catalog (`geo_data/gbt2260_catalog.v1.json`).

Pipeline:
  0. Authoritative evidence / admin-snapshot fixture gate (`G56`/`G57`/`G58`/`G41`).
  1. Unicode NFKC + casefold + diacritic-folded normalization (preserving original offsets).
  2. Duration & per-city day contradiction detection (`G47` -> `clarify_duration`).
  3. Longest-match span protection (transit lines `广佛线`, hotel brands `Shangri-La Hotel`,
     homonymous streets `北京路步行街`/`南京路`, named transport hubs `上海虹桥`/`北京南站`).
  4. Clause role segmentation (negation `不去`/`别去`, transfer-only `只在X转机`, compare `或`/`还是`,
     explicit sequence `先...后...`/`先去`/`到...再回`/`→`/`to`/`then`).
  5. Multilingual entity recall across all 8 locales (`zh`, `en`, `ja`, `ko`, `fr`, `es`, `ru`, `de`),
     traditional Chinese, historical exonyms (`Canton`/`Peking`/`Amoy`/`Tsingtao`/`Sian`/`Nanking`),
     Korean/Japanese particles, compound route abbreviations (`广佛`/`苏杭`/`成渝`/`大丽香`/etc.),
     sub-destination anchors (`顺德`/`阳朔`/`乌镇`/`西塘`/`鼓浪屿`/`九寨沟`/etc.), homonyms
     (`西湖区`/`西湖`/`长安区`/`长安`), macro-regions (`广东`/`大湾区`/`江浙沪`/`川渝`/`潮汕`/`中国西部`),
     and unconsumed coordinated destinations (`G45` -> `partial`).
  6. Closed-state decision & zero-bare-code localized presentation (`r"CN_\\d{6}"` strictly forbidden
     in all user-visible text).
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Literal, Mapping, Sequence
import unicodedata

from cj_api.lio_v4_geo_compiler import (
    DEFAULT_OUTPUT_PATH as DEFAULT_GEO_CATALOG_PATH,
    SUPPORTED_LOCALES as _CATALOG_LOCALES_TUPLE,
    normalize_alias_key,
)

GEO_CATALOG_PATH: Path = DEFAULT_GEO_CATALOG_PATH
RAW_CITY_CODE_RE = re.compile(r'\bCN_\d{6}\b')

GeoResolutionState = Literal[
    'resolved_single',
    'resolved_multi_leg',
    'compare',
    'disambiguate_homonym',
    'narrow_region',
    'confirm_single_translation',
    'unresolved',
    'route_only',
    'place_context',
    'partial',
    'clarify_duration',
    'evidence_conflict',
]

GeoOrderKind = Literal['explicit', 'suggested', 'unspecified']

_FALLBACK_DEST_LABELS: Mapping[str, str] = {
    'zh': '目的地',
    'en': 'Destination',
    'ja': '目的地',
    'ko': '목적지',
    'fr': 'Destination',
    'es': 'Destino',
    'ru': 'Направление',
    'de': 'Reiseziel',
}

_RAW_CODE_PLACEHOLDER_LABELS: Mapping[str, str] = {
    'zh': '未识别编码',
    'en': 'unrecognized destination code',
    'ja': '未確認コード',
    'ko': '미확인 코드',
    'fr': 'code de destination non reconnu',
    'es': 'código de destino no reconocido',
    'ru': 'нераспознанный код направления',
    'de': 'unbekannter Zielcode',
}


def _sanitize_raw_city_codes(text: str, locale: str = 'zh') -> str:
    """Replace any internal `CN_XXXXXX` token in user-visible strings with a localized placeholder."""
    if not text or not RAW_CITY_CODE_RE.search(text):
        return text
    placeholder = _RAW_CODE_PLACEHOLDER_LABELS[_norm_locale(locale)]
    return RAW_CITY_CODE_RE.sub(placeholder, text)


_SUPPORTED_LOCALE_SET: frozenset[str] = frozenset(_CATALOG_LOCALES_TUPLE)


def _norm_locale(locale: str | None) -> str:
    if not locale or not isinstance(locale, str):
        return 'zh'
    base = locale.strip().lower().replace('_', '-').split('-', 1)[0]
    return base if base in _SUPPORTED_LOCALE_SET else 'en'


def find_raw_city_codes(text: str | None) -> tuple[str, ...]:
    """Return any raw internal `CN_XXXXXX` codes leaked into a user-visible text string."""
    if not text or not isinstance(text, str):
        return ()
    return tuple(RAW_CITY_CODE_RE.findall(text))


@lru_cache(maxsize=4)
def get_geo_catalog(catalog_path: str | None = None) -> Mapping[str, Any]:
    """Load and cache the versioned GB/T 2260 + 8-language compiled geo catalog."""
    path = Path(catalog_path) if catalog_path else GEO_CATALOG_PATH
    if not path.is_file():
        raise FileNotFoundError(f'Compiled GB/T 2260 geo catalog missing at {path}')
    return json.loads(path.read_text(encoding='utf-8'))


def catalog_localized_city_name(city_key: str, locale: str = 'zh', *, catalog: Mapping[str, Any] | None = None) -> str:
    """Resolve canonical city_key to a human-readable localized display name; NEVER leaks raw `CN_XXXXXX`."""
    cat = catalog if catalog is not None else get_geo_catalog()
    norm = _norm_locale(locale)
    entry = cat['cities'].get(city_key)
    if entry is not None:
        names = entry.get('names') or {}
        val = names.get(norm) or names.get('en') or names.get('zh')
        if isinstance(val, str) and val.strip() and not RAW_CITY_CODE_RE.search(val):
            return val.strip()
    return _FALLBACK_DEST_LABELS[norm]


def catalog_city_center(city_key: str, *, catalog: Mapping[str, Any] | None = None) -> tuple[float, float] | None:
    """Return approximate `(lat, lng)` city center for intercity feasibility checks."""
    cat = catalog if catalog is not None else get_geo_catalog()
    entry = cat['cities'].get(city_key)
    if entry is None:
        return None
    center = entry.get('center')
    if isinstance(center, list) and len(center) == 2:
        return float(center[0]), float(center[1])
    return None


def is_known_admin_adcode(adcode: str, *, catalog: Mapping[str, Any] | None = None) -> bool:
    """Verify whether a 6-digit PRC adcode belongs to an authoritative GB/T 2260 administrative unit."""
    if not isinstance(adcode, str) or not re.fullmatch(r'[0-9]{6}', adcode):
        return False
    cat = catalog if catalog is not None else get_geo_catalog()
    cities = cat['cities']
    provinces = cat['provinces']
    prov_prefix = adcode[:2]
    prov_code = f'{prov_prefix}0000'
    if prov_code not in provinces:
        return False
    # Exact province or municipality / SAR match
    if adcode == prov_code:
        return bool(provinces[prov_code].get('is_municipality_or_sar')) or adcode == '710000'
    # Municipality / SAR district codes (1101xx, 1201xx, 3101xx, 5001xx/5002xx, 81xxxx, 82xxxx)
    if prov_prefix in ('11', '12', '31', '50', '81', '82'):
        if prov_prefix in ('11', '12', '31') and adcode[2:4] not in ('01', '02'):
            return False
        if prov_prefix == '50' and adcode[2:4] not in ('01', '02'):
            return False
        return True
    # Reject non-municipality XX00ZZ
    if adcode[2:4] == '00':
        return False
    # Provincially-administered county-level unit (XX90ZZ)
    if adcode[2:4] == '90' and adcode[4:] != '00':
        return f'CN_{adcode}' in cities
    # Regular prefecture / district / county under an authoritative GB/T 2260 prefecture
    pref_key = f'CN_{adcode[:4]}00'
    return pref_key in cities


def _boundary_zone(city_key: str) -> str:
    if city_key == 'CN_810000':
        return 'hk'
    if city_key == 'CN_820000':
        return 'mo'
    if city_key == 'CN_710000':
        return 'tw'
    return 'mainland'


def _strip_diacritics(text: str) -> str:
    """Strip combining diacritics (Mn) while keeping Korean Hangul syllables and Japanese Kana intact."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if (0xAC00 <= code <= 0xD7A3) or (0x3040 <= code <= 0x30FF):
            out.append(ch)
        else:
            decomposed = unicodedata.normalize('NFKD', ch)
            out.extend(c for c in decomposed if unicodedata.category(c) != 'Mn')
    return ''.join(out)


def _is_hangul_syllable(ch: str) -> bool:
    return '\uac00' <= ch <= '\ud7a3'


_KO_PARTICLE_TAIL_RE = re.compile(
    r'^(?:에서부터|에서도|에서는|으로는|으로도|까지는|까지도|부터는|부터도|이랑은|이랑도|이랑|랑은|랑도|랑|'
    r'하고|에서|으로|까지|부터|에도|에는|에만|과는|와는|로도|로는|과|와|로|에|은|는|이|가|을|를|도|의|만|'
    r'시(?:에서|으로|까지|부터|의|에|은|는|이|가|을|를|도)?)(?![\uac00-\ud7a3])'
)


def _has_korean_boundary(text: str, start: int, end: int) -> tuple[bool, int]:
    """Validate left/right Hangul boundaries for Korean aliases and return `(valid, particle_end_offset)`.

    - Left boundary: must NOT be immediately preceded by another Hangul syllable (blocks mid-word hijacks).
    - Right boundary: must be end-of-string, non-Hangul character, or a valid standalone Korean particle/시 suffix.
    """
    if start > 0 and _is_hangul_syllable(text[start - 1]):
        return False, end
    if end >= len(text) or not _is_hangul_syllable(text[end]):
        return True, end
    tail_m = _KO_PARTICLE_TAIL_RE.match(text[end:])
    if tail_m is not None:
        return True, end + tail_m.end()
    return False, end


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == '_'


def _has_latin_boundary(text: str, start: int, end: int) -> bool:
    if start > 0 and _is_word_char(text[start - 1]) and text[start - 1].isascii():
        return False
    if end < len(text) and _is_word_char(text[end]) and text[end].isascii():
        return False
    return True


# ---------------------------------------------------------------------------
# Multilingual Duration Extraction & Contradiction Analysis
# ---------------------------------------------------------------------------
_ZH_NUM_MAP: Mapping[str, int] = {
    '一': 1, '两': 2, '兩': 2, '二': 2, '三': 3, '四': 4, '五': 5,
    '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
}


def _parse_zh_or_digit_int(raw: str) -> int | None:
    s = raw.strip()
    if not s:
        return None
    if s.isdigit():
        val = int(s)
        return val if 1 <= val <= 60 else None
    if s in _ZH_NUM_MAP:
        return _ZH_NUM_MAP[s]
    if s.startswith('十') and len(s) == 2 and s[1] in _ZH_NUM_MAP:
        return 10 + _ZH_NUM_MAP[s[1]]
    if len(s) == 2 and s[0] in _ZH_NUM_MAP and s[1] == '十':
        return _ZH_NUM_MAP[s[0]] * 10
    if len(s) == 3 and s[0] in _ZH_NUM_MAP and s[1] == '十' and s[2] in _ZH_NUM_MAP:
        return _ZH_NUM_MAP[s[0]] * 10 + _ZH_NUM_MAP[s[2]]
    return None


_TOTAL_DURATION_RE = re.compile(
    r'(?:总共|一共|共计|共|total\s+of|total)\s*([0-9]{1,2}|[一两兩二三四五六七八九十]{1,3})\s*(?:天|日|days?|jours?|d[ií]as?|tagen?|日間|일|дн(?:я|ей))',
    re.IGNORECASE,
)
_NO_SAME_DAY_SWITCH_RE = re.compile(
    r'(?:不能同日换城|不同日换城|不要同日换城|不接受同日换城|no\s+same[- ]day\s+(?:city\s+)?(?:switch|transfer))',
    re.IGNORECASE,
)
_SAME_DAY_ROUNDTRIP_RE = re.compile(
    r'(?:当日往返|当天往返|一日往返|same[- ]day\s+round\s*trip|(?<!\d-)(?<!\d\s)\bday\s+trip\b)',
    re.IGNORECASE,
)
_DURATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Japanese / Korean nights+days: 2泊3日 / 3박4일 -> days
    re.compile(r'[0-9]{1,2}\s*(?:泊|박)\s*([0-9]{1,2})\s*(?:日間?|일)'),
    # Chinese: 三日游, 3日游, 三日, 3天, 5 天, 两天
    re.compile(r'([0-9]{1,2}|[一两兩二三四五六七八九十]{1,3})\s*(?:日游|日遊|天游|天遊|日間|日間|日|天)'),
    # Korean: 4일
    re.compile(r'([0-9]{1,2})\s*일(?:\s*일정)?'),
    # English: 5 days, 3-day
    re.compile(r'\b([0-9]{1,2})\s*[-]?\s*days?\b', re.IGNORECASE),
    # French: 5 jours / 1 jour
    re.compile(r'\b([0-9]{1,2})\s*jours?\b', re.IGNORECASE),
    # Spanish: 5 días / 5 dias / 1 día
    re.compile(r'\b([0-9]{1,2})\s*d[ií]as?\b', re.IGNORECASE),
    # German: 5 Tagen / 5 Tage / 1 Tag
    re.compile(r'\b([0-9]{1,2})\s*tag(?:en?)?\b', re.IGNORECASE),
    # Russian: 5 дней / 3 дня / 1 день
    re.compile(r'\b([0-9]{1,2})\s*д(?:ень|ня|ней)\b', re.IGNORECASE),
)


def _extract_durations(text: str) -> tuple[int | None, list[tuple[int, int, int]], int | None, bool]:
    """Return `(overall_duration, [(start, end, days), ...], explicit_total_days, no_same_day_switch)`."""
    explicit_total: int | None = None
    explicit_total_span: tuple[int, int] | None = None
    tm = _TOTAL_DURATION_RE.search(text)
    if tm is not None:
        explicit_total = _parse_zh_or_digit_int(tm.group(1))
        explicit_total_span = (tm.start(), tm.end())

    no_same_day = bool(_NO_SAME_DAY_SWITCH_RE.search(text))
    found: list[tuple[int, int, int]] = []
    occupied: list[tuple[int, int]] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= os or s >= oe) for os, oe in occupied)

    for pat in _DURATION_PATTERNS:
        for m in pat.finditer(text):
            s, e = m.start(), m.end()
            if _overlaps(s, e):
                continue
            val = _parse_zh_or_digit_int(m.group(1))
            if val is not None:
                found.append((s, e, val))
                occupied.append((s, e))

    if not found and _SAME_DAY_ROUNDTRIP_RE.search(text):
        m_rt = _SAME_DAY_ROUNDTRIP_RE.search(text)
        assert m_rt is not None
        found.append((m_rt.start(), m_rt.end(), 1))

    found.sort(key=lambda item: item[0])
    overall: int | None = None
    if explicit_total is not None:
        overall = explicit_total
    elif len(found) == 1:
        overall = found[0][2]
    elif len(found) > 1:
        # Filter out explicit_total span if present; otherwise sum distinct per-leg durations
        non_total = [
            f for f in found
            if explicit_total_span is None or not (f[0] >= explicit_total_span[0] and f[1] <= explicit_total_span[1])
        ]
        overall = sum(f[2] for f in non_total) if non_total else found[-1][2]
    return overall, found, explicit_total, no_same_day


# ---------------------------------------------------------------------------
# Clause Role Patterns (Negation, Transfer-Only, Compare, Explicit Order)
# ---------------------------------------------------------------------------
_NEGATION_PREFIX_RE = re.compile(
    r'(?:不去|别去|別去|不要去|不打算去|不含|排除|跳过|skip\s+|without\s+|exclude\s+|not\s+visiting\s+)',
    re.IGNORECASE,
)
_TRANSFER_ONLY_CLAUSE_RE = re.compile(
    r'(?:(?:只在|仅在|僅在|只是在|仅仅在)\s*[^，。,;；\n]{1,20}?(?:转机|轉機|中转|中轉|换乘|換乘)|'
    r'(?:only\s+)?(?:transiting|layover|connecting)\s+(?:in|at)\s+[A-Za-z\'\- ]{2,24})',
    re.IGNORECASE,
)
_COMPARE_CONNECTOR_RE = re.compile(
    r'(?:或(?:者)?|还是|還是|\bvs\.?\b|\bor\b|\bou\b|\boder\b|\bили\b)',
    re.IGNORECASE,
)
_EXPLICIT_ORDER_RE = re.compile(
    r'(?:先[^，。,;；]{1,12}?后|先去|先到|再到|再回|再去|→|->|=>|从.{1,10}?到|'
    r'\bthen\b|\bto\b|\bpu[ií]s\b|\bdann\b|\bпотом\b|\bзатем\b)',
    re.IGNORECASE,
)
_EXPLICIT_FIRST_RE = re.compile(r'(?:先去|先到|首先去|先玩|先逛|先)\s*')
_PLACE_CONTEXT_HINT_RE = re.compile(
    r'(?:附近|周边|周围|吃什么|有什么好吃|餐厅|美食|怎么走|地铁站|nearby|around|where\s+to\s+eat)',
    re.IGNORECASE,
)

# Korean particle suffixes attached to city nouns (`베이징이랑` -> `베이징`)
_KO_PARTICLE_RE = re.compile(
    r'(이랑|랑|하고|에서|으로|까지|부터|과|와|로|에|은|는|이|가|을|를|도)$'
)
# Clause boundary & peer-destination conjunction splitters (used for `G45` partial missing-destination check)
_CLAUSE_SPLIT_RE = re.compile(
    r'[。;；!?！？\n]|[,，](?!\s*(?:and|et|und|y|и|和|与|與|跟)\b)',
    re.IGNORECASE,
)
_PEER_COORD_RE = re.compile(
    r'(?:\s*(?:、|&|\+)\s*|\s*(?:和|与|與|跟)\s*|(?:\s*,\s*|\s+)(?:and|et|und|y|и)\s+)',
    re.IGNORECASE,
)
_PER_CITY_DURATION_GAP_RE = re.compile(
    r'^(?:\s*(?:for|in|pour|en|für|fur|на|待|玩|住|约|約|大约|大概|：|:|,|，)\s*)*$',
    re.IGNORECASE,
)
_CJK_ACTIVITY_PREFIX_RE = re.compile(r'^(?:想去|想要去|顺便去|順便去|顺路去|順路去|准备去|打算去|去|游|遊|玩|逛|爬|看|吃|住)')
_CJK_PLACE_SUFFIX_RE = re.compile(r'(?:市|区|區|县|縣|镇|鎮|州|盟|村|岛|島)$')
_LATIN_PLACE_SUFFIX_RE = re.compile(r'(?:ville|burg|town|city|polis|land)$', re.IGNORECASE)
_NON_PLACE_LATIN_STARTERS: frozenset[str] = frozenset({
    'back', 'eat', 'see', 'enjoy', 'relax', 'shop', 'drive', 'fly', 'take', 'stay',
    'go', 'visit', 'explore', 'want', 'like', 'would', 'let', "let's", 'also', 'maybe',
    'just', 'some', 'more', 'good', 'great', 'nice', 'best', 'fun', 'food', 'shopping',
    'bonjour', 'salut', 'hola', 'hallo', 'hello', 'hi', 'hey', 'please', 'thanks',
})


def _split_with_spans(text: str, start_offset: int, pattern: re.Pattern[str]) -> list[tuple[int, int, str]]:
    """Split `text` by `pattern`, returning exact `(orig_start, orig_end, stripped_segment)` spans."""
    parts: list[tuple[int, int, str]] = []
    cursor = 0
    for m in pattern.finditer(text):
        raw_s, raw_e = cursor, m.start()
        seg = text[raw_s:raw_e]
        ltrim = len(seg) - len(seg.lstrip())
        rtrim = len(seg) - len(seg.rstrip())
        if raw_s + ltrim < raw_e - rtrim:
            parts.append((start_offset + raw_s + ltrim, start_offset + raw_e - rtrim, seg.strip()))
        cursor = m.end()
    raw_s, raw_e = cursor, len(text)
    seg = text[raw_s:raw_e]
    ltrim = len(seg) - len(seg.lstrip())
    rtrim = len(seg) - len(seg.rstrip())
    if raw_s + ltrim < raw_e - rtrim:
        parts.append((start_offset + raw_s + ltrim, start_offset + raw_e - rtrim, seg.strip()))
    return parts

_STOPWORD_PHRASES: frozenset[str] = frozenset({
    # Chinese planning & filler words
    '规划', '计划', '計劃', '安排', '帮我', '幫我', '想', '想去', '要去', '去', '玩', '游', '遊', '旅游', '旅遊',
    '旅行', '行程', '路线', '路線', '攻略', '自由行', '顺便', '順便', '顺路', '順路', '的', '了', '吧', '呢',
    '吗', '嗎', '啊', '先', '后', '後', '再', '回', '从', '從', '到', '在', '只', '仅', '僅', '是', '目的地',
    '明天', '今天', '后天', '次日', '当日', '当天', '往返', '不要', '排', '先不要排行程', '不要排行程',
    '不能', '同日', '换城', '換城', '总共', '一共', '共', '坐地铁', '坐地鐵', '地铁', '地鐵', '附近', '吃什么',
    '中国', '中國', '区', '區', '市', '省', '县', '縣', '镇', '鎮',
    # Multilingual stopwords & country names
    'china', 'chine', 'kitai', 'китай', 'китае', '中国旅行',
    'plan', 'trip', 'travel', 'itinerary', 'visit', 'tour', 'hotel', 'hotels', 'resort',
    'in', 'on', 'at', 'to', 'from', 'for', 'of', 'the', 'a', 'an', 'with', 'then', 'only',
    'en', 'de', 'du', 'des', 'pour', 'avec', 'dans', 'par', 'et', 'ou', 'a', 'y', 'con', 'para', 'el', 'la',
    'und', 'oder', 'mit', 'nach', 'von', 'fur', 'für', 'im', 'am', 'zu',
    'и', 'в', 'на', 'из', 'до', 'по', 'с', 'или', 'для', 'потом', 'затем',
    'で', 'と', 'から', 'まで', 'へ', 'に', 'の', 'を', 'や', '旅行', '観光',
    '에서', '으로', '로', '에', '이랑', '랑', '하고', '과', '와', '여행', '일정',
})


@dataclass(frozen=True)
class GeoAnchor:
    label: str
    city_key: str
    adcode: str | None = None
    kind: str = 'place'
    tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class GeoResolutionResult:
    """Output of the GB/T 2260 + 8-language multi-city geo resolution state machine.

    Anchor contract:
    - `anchors` contains user-visible anchor labels extracted from the query. For multi-word Latin
      protected hotel-brand anchors attached to a city (e.g. `G48` `"Shangri-La Hotel Guangzhou"`),
      `anchors` exposes the punctuation-trimmed brand+city tokens (`('Shangri-La', 'Hotel', 'Guangzhou')`),
      while `anchor_records` retains the full phrase in `GeoAnchor.label` alongside `kind='hotel_brand'`
      and `tokens`.
    """
    state: GeoResolutionState
    locale: str
    ordered_parent_keys: tuple[str, ...] = ()
    anchors: tuple[str, ...] = ()
    anchor_records: tuple[GeoAnchor, ...] = ()
    duration_days: int | None = None
    choices: tuple[str, ...] = ()
    formal_writes: int = 0
    order: GeoOrderKind = 'unspecified'
    required_adcodes: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    excluded_places: tuple[str, ...] = ()
    transfer_only: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()
    recognized: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    separate_visits: bool = False
    cross_boundary_review: bool = False
    advisory: str | None = None
    clarification_prompt: str | None = None
    display_summary: str = ''
    catalog_version: str = ''

    def user_visible_texts(self) -> tuple[str, ...]:
        """Return every user-visible string for zero-bare-code (`CN_XXXXXX`) auditing."""
        items: list[str] = [self.display_summary]
        if self.clarification_prompt:
            items.append(self.clarification_prompt)
        items.extend(self.choices)
        items.extend(self.anchors)
        items.extend(self.protected)
        items.extend(self.excluded_places)
        items.extend(self.missing)
        return tuple(s for s in items if s)


@dataclass(frozen=True)
class _SpanHit:
    start: int
    end: int
    kind: Literal['city', 'route', 'sub_anchor', 'hub', 'protected_street', 'hotel_brand', 'homonym', 'macro_region', 'province']
    surface: str
    city_keys: tuple[str, ...] = ()
    anchors: tuple[GeoAnchor, ...] = ()
    adcodes: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()
    forbid_city_keys: tuple[str, ...] = ()
    role: Literal['positive', 'excluded', 'transfer_only'] = 'positive'
    explicit_first: bool = False


class MultiCityGeoResolver:
    """Deterministic GB/T 2260 + 8-language multi-city & anchor resolution state machine."""

    def __init__(self, catalog: Mapping[str, Any] | None = None) -> None:
        self._catalog: Mapping[str, Any] = catalog if catalog is not None else get_geo_catalog()
        self._catalog_version: str = str(self._catalog.get('catalog_version') or 'gbt2260.v1')
        self._build_match_tables()

    @property
    def catalog(self) -> Mapping[str, Any]:
        return self._catalog

    @property
    def catalog_version(self) -> str:
        return self._catalog_version

    def _build_match_tables(self) -> None:
        # 1. Protected transit routes (sorted longest-first)
        self._transit_routes: tuple[str, ...] = tuple(
            sorted(self._catalog['protected_transit_routes'], key=lambda s: (-len(s), s))
        )
        # 2. Protected hotel brands (sorted longest-first)
        self._hotel_brands: tuple[dict[str, Any], ...] = tuple(
            sorted(self._catalog['protected_hotel_brands'], key=lambda d: (-len(d['brand']), d['brand']))
        )
        # 3. Protected streets (sorted longest-first)
        self._protected_streets: tuple[dict[str, Any], ...] = tuple(
            sorted(self._catalog['protected_streets'], key=lambda d: (-len(d['span']), d['span']))
        )
        # 3d. Protected food/dish names containing city names (sorted longest-first)
        self._protected_food_dishes: tuple[dict[str, Any], ...] = tuple(
            sorted(self._catalog.get('protected_food_dishes') or (), key=lambda d: (-len(d['dish']), d['dish']))
        )
        # Precompute non-Yunnan CJK short city names for `<city>香格里拉` hotel disambiguation
        self._non_yunnan_zh_cities: tuple[str, ...] = tuple(
            sorted(
                {
                    str(c['short_zh'])
                    for c in self._catalog['cities'].values()
                    if c.get('province_adcode') != '530000' and len(str(c.get('short_zh') or '')) >= 2
                },
                key=lambda s: (-len(s), s),
            )
        )
        # Precompute non-Yunnan ASCII city aliases for `Beijing Shangri-La` / `Shangri-La Beijing` hotel disambiguation
        self._non_yunnan_ascii_cities: tuple[str, ...] = tuple(
            sorted(
                {
                    norm_key
                    for norm_key, entries in self._catalog['alias_index'].items()
                    if norm_key.isascii()
                    and len(norm_key) >= 4
                    and self._catalog['cities'].get(entries[0]['city_key'], {}).get('province_adcode') != '530000'
                },
                key=lambda s: (-len(s), s),
            )
        )
        # Precompute street-suffix protection stems (Chinese short city names & ALL ASCII city aliases len >= 4)
        self._zh_street_city_stems: tuple[str, ...] = tuple(
            sorted(
                {
                    str(c['short_zh'])
                    for c in self._catalog['cities'].values()
                    if len(str(c.get('short_zh') or '')) >= 2 and not c.get('require_suffix')
                },
                key=lambda s: (-len(s), s),
            )
        )
        self._ascii_street_city_stems: tuple[str, ...] = tuple(
            sorted(
                {
                    norm_key
                    for norm_key in self._catalog['alias_index'].keys()
                    if norm_key.isascii() and len(norm_key) >= 4
                },
                key=lambda s: (-len(s), s),
            )
        )
        # 4. Compound route aliases (sorted longest-first)
        self._route_aliases: tuple[dict[str, Any], ...] = tuple(
            sorted(self._catalog['route_aliases'], key=lambda d: (-len(d['alias']), d['alias']))
        )
        # 5. Sub-anchors (expanded alias -> record, sorted longest-first)
        sub_pairs: list[tuple[str, str, dict[str, Any]]] = []
        for rec in self._catalog['sub_anchors']:
            for raw_alias in rec['aliases']:
                folded = normalize_alias_key(raw_alias)
                if folded:
                    sub_pairs.append((raw_alias, folded, rec))
        sub_pairs.sort(key=lambda t: (-len(t[1]), -len(t[0]), t[0]))
        self._sub_anchor_patterns: tuple[tuple[str, str, dict[str, Any]], ...] = tuple(sub_pairs)

        # 6. Homonyms (expanded alias -> record, sorted longest-first)
        hom_pairs: list[tuple[str, dict[str, Any]]] = []
        for rec in self._catalog['homonyms']:
            for raw_alias in rec['aliases']:
                hom_pairs.append((raw_alias, rec))
        hom_pairs.sort(key=lambda t: (-len(t[0]), t[0]))
        self._homonym_patterns: tuple[tuple[str, dict[str, Any]], ...] = tuple(hom_pairs)

        # 7. City aliases (sorted longest-first by folded key length)
        city_pairs: list[tuple[str, str, int, bool]] = []
        for norm_key, entries in self._catalog['alias_index'].items():
            best = entries[0]
            city_pairs.append((norm_key, best['city_key'], int(best['priority']), bool(best['require_word_boundary'])))
        city_pairs.sort(key=lambda t: (-len(t[0]), t[2], t[1]))
        self._city_aliases: tuple[tuple[str, str, int, bool], ...] = tuple(city_pairs)
        self._city_alias_exact: dict[str, str] = {k: ck for k, ck, _, _ in city_pairs}

        # Precompute ASCII city names for conservative fuzzy translation confirmation (`G41`)
        ascii_targets: list[tuple[str, str]] = []
        for norm_key, entries in self._catalog['alias_index'].items():
            if norm_key.isascii() and len(norm_key) >= 4:
                best = entries[0]
                if int(best['priority']) <= 10:
                    ascii_targets.append((norm_key, best['city_key']))
        self._ascii_fuzzy_targets: tuple[tuple[str, str], ...] = tuple(ascii_targets)

        # 8. Macro-regions + non-municipality provinces (sorted longest-first)
        region_pairs: list[tuple[str, str, tuple[str, ...]]] = []
        for rec in self._catalog['macro_regions']:
            choices = tuple(rec['choices_zh'])
            for raw_alias in rec['aliases']:
                folded = normalize_alias_key(raw_alias)
                if folded:
                    region_pairs.append((raw_alias, folded, choices))
        for prov in self._catalog['provinces'].values():
            if prov.get('is_municipality_or_sar'):
                continue
            choices = tuple(prov.get('narrow_choices_zh') or ())
            if not choices:
                continue
            for raw_alias in (prov['official_zh'], prov['short_zh'], prov['en']):
                folded = normalize_alias_key(raw_alias)
                if folded:
                    region_pairs.append((raw_alias, folded, choices))
        region_pairs.sort(key=lambda t: (-len(t[1]), -len(t[0]), t[0]))
        self._region_patterns: tuple[tuple[str, str, tuple[str, ...]], ...] = tuple(region_pairs)

    @staticmethod
    def _phonetic_fold_ascii(token: str) -> str:
        s = token.lower()
        s = s.replace('kw', 'gu').replace('gw', 'gu').replace('zh', 'j').replace('ch', 'q').replace('ts', 'c')
        return s

    def _fuzzy_match_single_city(self, token: str) -> str | None:
        key = normalize_alias_key(token)
        if len(key) < 4 or not key.isascii():
            return None
        key_ph = self._phonetic_fold_ascii(key)
        scores_by_city: dict[str, float] = {}
        for target_key, city_key in self._ascii_fuzzy_targets:
            raw_ratio = SequenceMatcher(None, key, target_key).ratio()
            ph_ratio = SequenceMatcher(None, key_ph, self._phonetic_fold_ascii(target_key)).ratio()
            score = max(raw_ratio, 0.5 * raw_ratio + 0.5 * ph_ratio)
            prev = scores_by_city.get(city_key, 0.0)
            if score > prev:
                scores_by_city[city_key] = score
        if not scores_by_city:
            return None
        ranked = sorted(scores_by_city.items(), key=lambda kv: (-kv[1], kv[0]))
        best_ck, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if best_score >= 0.75 and (best_score - second_score) >= 0.08:
            return best_ck
        return None

    def _localize_city(self, city_key: str, locale: str) -> str:
        return catalog_localized_city_name(city_key, locale, catalog=self._catalog)

    def _build_clarification(self, state: GeoResolutionState, locale: str, choices: Sequence[str], recognized: Sequence[str], missing: Sequence[str]) -> str:
        norm = _norm_locale(locale)
        if state == 'disambiguate_homonym':
            opts = ' / '.join(choices)
            return f'有多个同名地点，请问您想去哪一个：{opts}？' if norm == 'zh' else f'Multiple matching places exist. Which one do you mean: {opts}?'
        if state == 'narrow_region':
            opts = ' / '.join(choices)
            return f'该区域范围较大，建议先选择具体城市组合：{opts}，或直接告诉我您想去的城市。' if norm == 'zh' else f'This region covers multiple cities. Choose a city pair such as {opts}, or name your preferred cities.'
        if state == 'compare':
            opts = ' / '.join(choices)
            return f'当前为并列对比模式（{opts}），暂未生成行程；确认目标城市后再为您规划。' if norm == 'zh' else f'Comparing {opts} side by side without scheduling yet.'
        if state == 'confirm_single_translation':
            target = choices[0] if choices else _FALLBACK_DEST_LABELS[norm]
            return f'您指的是「{target}」吗？请确认后再开始规划。' if norm == 'zh' else f'Did you mean {target}? Please confirm before planning.'
        if state == 'partial':
            rec_names = ', '.join(self._localize_city(ck, norm) for ck in recognized)
            miss_str = ', '.join(_sanitize_raw_city_codes(m, norm) for m in missing)
            return f'已识别目的地：{rec_names}；尚未确认：{miss_str}，请核对或补充该地名。' if norm == 'zh' else f'Recognized: {rec_names}. Could not verify: {miss_str}. Please confirm the unrecognized destination.'
        if state == 'clarify_duration':
            rec_names = '、'.join(self._localize_city(ck, norm) for ck in recognized)
            return f'{rec_names}的各城天数与总天数/不跨城切换约束存在冲突，请确认您希望如何调整天数。' if norm == 'zh' else f'The requested per-city days conflict with total duration constraints for {rec_names}. Please clarify the day split.'
        if state == 'evidence_conflict':
            return '该地点的行政归属与独立位置证据存在冲突，需人工核实后再规划。' if norm == 'zh' else 'Conflicting administrative and location evidence detected; verification required.'
        if state == 'route_only':
            return '当前仅识别到交通线路查询，未指定行程目的地城市。' if norm == 'zh' else 'Detected a transit route query without a trip destination city.'
        if state == 'place_context':
            return '检测到同名街区/地点上下文，请补充所在城市后再规划。' if norm == 'zh' else 'Please specify which city this street or place is in.'
        return '尚未能确认您想去的中国城市，请补充具体城市名。' if norm == 'zh' else 'Could not confirm the destination city. Please specify the city name.'

    @staticmethod
    def _finalize(result: GeoResolutionResult) -> GeoResolutionResult:
        """Defense-in-depth exit gate across ALL 12 geo states: zero bare `CN_XXXXXX` leaks."""
        for surface in result.user_visible_texts():
            leaked = find_raw_city_codes(surface)
            if leaked:
                raise AssertionError(f'Bare internal city code leaked into GeoResolutionResult surface: {leaked}')
        return result

    def resolve(
        self,
        text: str,
        *,
        locale: str = 'zh',
        evidence_fixture: Mapping[str, Any] | None = None,
    ) -> GeoResolutionResult:
        """Resolve free-form 8-locale traveler destination text into a closed geo state."""
        return self._finalize(self._resolve_inner(text, locale=locale, evidence_fixture=evidence_fixture))

    def _resolve_inner(
        self,
        text: str,
        *,
        locale: str = 'zh',
        evidence_fixture: Mapping[str, Any] | None = None,
    ) -> GeoResolutionResult:
        norm_loc = _norm_locale(locale)
        raw_text = str(text or '')
        nfkc = unicodedata.normalize('NFKC', raw_text).strip()

        # ------------------------------------------------------------------
        # Stage 0: Authoritative Evidence / Admin-Snapshot Fixture Gate
        # ------------------------------------------------------------------
        fixture_verified_parent: str | None = None
        fixture_advisory: str | None = None
        if evidence_fixture:
            # G58: explicit invalid / non-existent adcode in GB/T 2260 snapshot
            if evidence_fixture.get('exists_in_admin_snapshot') is False:
                return GeoResolutionResult(
                    state='unresolved',
                    locale=norm_loc,
                    formal_writes=0,
                    clarification_prompt=self._build_clarification('unresolved', norm_loc, (), (), ()),
                    catalog_version=self._catalog_version,
                )
            fx_adcode = evidence_fixture.get('adcode')
            if isinstance(fx_adcode, str) and fx_adcode:
                if not is_known_admin_adcode(fx_adcode, catalog=self._catalog):
                    return GeoResolutionResult(
                        state='unresolved',
                        locale=norm_loc,
                        formal_writes=0,
                        clarification_prompt=self._build_clarification('unresolved', norm_loc, (), (), ()),
                        catalog_version=self._catalog_version,
                    )
                # G57: strong independent evidence contradiction under matching CRS
                indep_city = evidence_fixture.get('independent_verified_city')
                if isinstance(indep_city, str) and evidence_fixture.get('matching_crs', True):
                    derived_ck = (
                        f'CN_{fx_adcode[:2]}0000'
                        if fx_adcode[:2] in ('11', '12', '31', '50', '81', '82')
                        else (f'CN_{fx_adcode}' if fx_adcode[2:4] == '90' and fx_adcode[4:] != '00' else f'CN_{fx_adcode[:4]}00')
                    )
                    if derived_ck != indep_city:
                        return GeoResolutionResult(
                            state='evidence_conflict',
                            locale=norm_loc,
                            formal_writes=0,
                            clarification_prompt=self._build_clarification('evidence_conflict', norm_loc, (), (), ()),
                            catalog_version=self._catalog_version,
                        )
            # G41: unverified single translation candidate
            if evidence_fixture.get('verified_alias') is False:
                trans_cands = evidence_fixture.get('translation_candidates') or ()
                if isinstance(trans_cands, Sequence) and len(trans_cands) == 1:
                    cand_ck = str(trans_cands[0])
                    cand_label = self._localize_city(cand_ck, norm_loc)
                    return GeoResolutionResult(
                        state='confirm_single_translation',
                        locale=norm_loc,
                        choices=(cand_label,),
                        formal_writes=0,
                        clarification_prompt=self._build_clarification(
                            'confirm_single_translation', norm_loc, (cand_label,), (), ()
                        ),
                        catalog_version=self._catalog_version,
                    )
            # G56: verified administrative parent overrides coarse other_core_box warning
            vp = evidence_fixture.get('verified_parent')
            if isinstance(vp, str) and vp in self._catalog['cities'] and evidence_fixture.get('matching_crs', True):
                fixture_verified_parent = vp
                if evidence_fixture.get('other_core_box'):
                    fixture_advisory = 'other_core_box_overridden_by_verified_admin_parent'

        if not nfkc:
            return GeoResolutionResult(
                state='unresolved',
                locale=norm_loc,
                formal_writes=0,
                clarification_prompt=self._build_clarification('unresolved', norm_loc, (), (), ()),
                catalog_version=self._catalog_version,
            )

        # Build parallel diacritic-folded lower string with exact mapping back to `nfkc` offsets.
        # - Strips inter-letter apostrophes (`Xi'an` -> `xian`, `Lu'an` -> `luan`)
        # - Normalizes inter-letter hyphens (`Shangri-La` -> `shangri la`)
        folded_chars: list[str] = []
        orig_index_map: list[int] = []
        n_len = len(nfkc)
        for idx, ch in enumerate(nfkc):
            if ch in ("'", '’', '`') and idx > 0 and idx + 1 < n_len and nfkc[idx - 1].isalpha() and nfkc[idx + 1].isalpha():
                continue
            if ch in ('-', '_') and idx > 0 and idx + 1 < n_len and nfkc[idx - 1].isalnum() and nfkc[idx + 1].isalnum():
                folded_chars.append(' ')
                orig_index_map.append(idx)
                continue
            stripped = _strip_diacritics(ch).casefold()
            if not stripped:
                continue
            for sc in stripped:
                folded_chars.append(sc)
                orig_index_map.append(idx)
        folded = ''.join(folded_chars)

        def _orig_span(f_start: int, f_end: int) -> tuple[int, int]:
            if f_start >= len(orig_index_map) or f_end <= 0:
                return f_start, f_end
            o_start = orig_index_map[f_start]
            o_end = orig_index_map[min(f_end - 1, len(orig_index_map) - 1)] + 1
            return o_start, o_end

        # ------------------------------------------------------------------
        # Stage 2: Duration extraction & clause role detection
        # ------------------------------------------------------------------
        duration_days, duration_spans, explicit_total_days, no_same_day_switch = _extract_durations(nfkc)

        # Compute transfer-only spans (`只在广州转机`)
        transfer_spans: list[tuple[int, int]] = [
            (m.start(), m.end()) for m in _TRANSFER_ONLY_CLAUSE_RE.finditer(nfkc)
        ]

        # Compute negation spans (`不去佛山`, `别去南京路`)
        negation_spans: list[tuple[int, int]] = []
        for nm in _NEGATION_PREFIX_RE.finditer(nfkc):
            seg_start = nm.start()
            # Negation runs until next clause punctuation or end of text
            tail_m = re.search(r'[，。,;；!\n]', nfkc[nm.end():])
            seg_end = nm.end() + tail_m.start() if tail_m else len(nfkc)
            negation_spans.append((seg_start, seg_end))

        def _role_for_span(o_start: int, o_end: int) -> Literal['positive', 'excluded', 'transfer_only']:
            for s, e in negation_spans:
                if o_start >= s and o_end <= e:
                    return 'excluded'
            for s, e in transfer_spans:
                if o_start >= s and o_end <= e:
                    return 'transfer_only'
            return 'positive'

        def _has_explicit_first_prefix(o_start: int) -> bool:
            prefix = nfkc[max(0, o_start - 4):o_start]
            return bool(re.search(r'(?:先去|先到|首先去|先玩|先逛)$', prefix))

        # Occupancy mask over `folded` indices so longest protected spans prevent substring pollution
        masked = [False] * len(folded)

        def _is_masked(s: int, e: int) -> bool:
            return any(masked[i] for i in range(max(0, s), min(len(masked), e)))

        def _mark_masked(s: int, e: int) -> None:
            for i in range(max(0, s), min(len(masked), e)):
                masked[i] = True

        hits: list[_SpanHit] = []
        protected_transit_hits: list[tuple[int, int, str]] = []
        protected_street_hits: list[
            tuple[int, int, str, Literal['positive', 'excluded', 'transfer_only'], tuple[str, ...]]
        ] = []
        hotel_brand_hits: list[tuple[int, int, str, tuple[str, ...]]] = []
        protected_food_hits: list[tuple[int, int, str]] = []

        # ------------------------------------------------------------------
        # Stage 3: Longest-Match Protected Spans
        # ------------------------------------------------------------------
        # 3a. Protected transit routes (`广佛线`)
        for route_name in self._transit_routes:
            rn_fold = _strip_diacritics(route_name).casefold()
            pos = 0
            while True:
                idx = folded.find(rn_fold, pos)
                if idx < 0:
                    break
                end = idx + len(rn_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                protected_transit_hits.append((o_s, o_e, nfkc[o_s:o_e]))

        # 3b. Protected hotel brands (`Shangri-La Hotel`, `シャングリラホテル`, `샹그릴라 호텔` -> forbid Diqing `CN_533400`)
        for hb in self._hotel_brands:
            brand = str(hb['brand'])
            b_fold = normalize_alias_key(brand)
            forbid = tuple(hb.get('forbid_city_keys') or ())
            pos = 0
            while True:
                idx = folded.find(b_fold, pos)
                if idx < 0:
                    break
                end = idx + len(b_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if b_fold.isascii() and not _has_latin_boundary(folded, idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                hotel_brand_hits.append((o_s, o_e, nfkc[o_s:o_e], forbid))

        # 3b-bis. `<non-Yunnan city>香格里拉` & `<non-Yunnan city> Shangri-La` / `Shangri-La <non-Yunnan city>`
        # are the Shangri-La hotel brand, NOT Yunnan Diqing (`CN_533400`)!
        pos = 0
        while True:
            idx = folded.find('香格里拉', pos)
            if idx < 0:
                break
            end = idx + 4
            pos = idx + 1
            if _is_masked(idx, end):
                continue
            prefix_win = folded[max(0, idx - 6):idx]
            if any(prefix_win.endswith(c) or (c in prefix_win and len(prefix_win) - prefix_win.rfind(c) <= len(c) + 2)
                   for c in self._non_yunnan_zh_cities):
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                hotel_brand_hits.append((o_s, o_e, nfkc[o_s:o_e], ('CN_533400',)))

        pos = 0
        while True:
            idx = folded.find('shangri la', pos)
            if idx < 0:
                break
            end = idx + 10
            pos = idx + 1
            if _is_masked(idx, end) or not _has_latin_boundary(folded, idx, end):
                continue
            pre = folded[max(0, idx - 28):idx].rstrip(' ,')
            pre_no_dist = re.sub(r'(?:\s+(?:pudong|west|east|south|north|central|downtown|airport|new|old))+$', '', pre)
            post = folded[end:min(len(folded), end + 28)].lstrip(' ,')
            post_no_prep = re.sub(r'^(?:in|at)\s+', '', post)
            adj_non_yunnan = False
            for stem in self._non_yunnan_ascii_cities:
                if (pre.endswith(stem) and (len(pre) == len(stem) or not _is_word_char(pre[-len(stem) - 1]))) or (
                    pre_no_dist.endswith(stem)
                    and (len(pre_no_dist) == len(stem) or not _is_word_char(pre_no_dist[-len(stem) - 1]))
                ):
                    adj_non_yunnan = True
                    break
                if (post.startswith(stem) and (len(post) == len(stem) or not _is_word_char(post[len(stem)]))) or (
                    post_no_prep.startswith(stem)
                    and (len(post_no_prep) == len(stem) or not _is_word_char(post_no_prep[len(stem)]))
                ):
                    adj_non_yunnan = True
                    break
            if adj_non_yunnan:
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                hotel_brand_hits.append((o_s, o_e, nfkc[o_s:o_e], ('CN_533400',)))

        # 3c. Protected streets (`北京路步行街`, `Nanjing Road`, `香港中路`, etc.)
        for ps in self._protected_streets:
            sp = str(ps['span'])
            likely_cks = tuple(str(ck) for ck in (ps.get('likely_city_keys') or ()))
            sp_fold = normalize_alias_key(sp)
            if not sp_fold:
                continue
            pos = 0
            while True:
                idx = folded.find(sp_fold, pos)
                if idx < 0:
                    break
                end = idx + len(sp_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if sp_fold.isascii() and not _has_latin_boundary(folded, idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                protected_street_hits.append((o_s, o_e, nfkc[o_s:o_e], role, likely_cks))

        # 3c-bis. Generalized city-named road protection (e.g. `<city>[东西南北中]?(路|大道|步行街)` & English `<City> Road`)
        _zh_road_tail = re.compile(r'^(?:[东西南北中]?(?:路步行街|步行街|大道|路))')
        for stem in self._zh_street_city_stems:
            pos = 0
            while True:
                idx = folded.find(stem, pos)
                if idx < 0:
                    break
                stem_end = idx + len(stem)
                pos = idx + 1
                if _is_masked(idx, stem_end):
                    continue
                tm = _zh_road_tail.match(folded[stem_end:])
                if tm is None:
                    continue
                end = stem_end + tm.end()
                if _is_masked(idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                protected_street_hits.append((o_s, o_e, nfkc[o_s:o_e], role, ()))

        _en_road_tail = re.compile(
            r'^(?:\s+(?:east|west|south|north|middle))?\s+(?:road|rd|street|st|avenue|ave|boulevard|blvd)(?:\s+pedestrian\s+street)?(?![a-z0-9_])'
        )
        for stem in self._ascii_street_city_stems:
            pos = 0
            while True:
                idx = folded.find(stem, pos)
                if idx < 0:
                    break
                stem_end = idx + len(stem)
                pos = idx + 1
                if _is_masked(idx, stem_end) or not _has_latin_boundary(folded, idx, stem_end):
                    continue
                tm = _en_road_tail.match(folded[stem_end:])
                if tm is None:
                    continue
                end = stem_end + tm.end()
                if _is_masked(idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                protected_street_hits.append((o_s, o_e, nfkc[o_s:o_e], role, ()))

        # 3d. Protected dish/food names containing city/region names (`北京烤鸭`, `桂林米粉`, `Peking duck`, `兰州拉面`, `重庆火锅`)
        for fd in self._protected_food_dishes:
            dish = str(fd['dish'])
            d_fold = normalize_alias_key(dish)
            if not d_fold:
                continue
            pos = 0
            while True:
                idx = folded.find(d_fold, pos)
                if idx < 0:
                    break
                end = idx + len(d_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if d_fold.isascii() and not _has_latin_boundary(folded, idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                protected_food_hits.append((o_s, o_e, nfkc[o_s:o_e]))

        # ------------------------------------------------------------------
        # Stage 4: Compound Route Abbreviations (`广佛`, `大丽香`, `苏杭`, `成渝`, ...)
        # ------------------------------------------------------------------
        used_route_alias = False
        for ra in self._route_aliases:
            alias_str = str(ra['alias'])
            ra_fold = _strip_diacritics(alias_str).casefold()
            pos = 0
            while True:
                idx = folded.find(ra_fold, pos)
                if idx < 0:
                    break
                end = idx + len(ra_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                route_cks = tuple(ra['city_keys'])
                route_anchors = tuple(
                    GeoAnchor(label=a, city_key=route_cks[-1], kind='route_anchor')
                    for a in (ra.get('anchors') or ())
                )
                hits.append(
                    _SpanHit(
                        start=o_s,
                        end=o_e,
                        kind='route',
                        surface=nfkc[o_s:o_e],
                        city_keys=route_cks,
                        anchors=route_anchors,
                        role=role,
                    )
                )
                if role == 'positive':
                    used_route_alias = True

        # ------------------------------------------------------------------
        # Stage 5: Sub-Anchors & Districts (longest match before bare cities!)
        # ------------------------------------------------------------------
        for raw_alias, a_fold, rec in self._sub_anchor_patterns:
            pos = 0
            while True:
                idx = folded.find(a_fold, pos)
                if idx < 0:
                    break
                end = idx + len(a_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if a_fold.isascii() and not _has_latin_boundary(folded, idx, end):
                    continue
                if not a_fold.isascii() and any('\u0400' <= c <= '\u04ff' for c in a_fold):
                    if (idx > 0 and '\u0400' <= folded[idx - 1] <= '\u04ff') or (
                        end < len(folded) and '\u0400' <= folded[end] <= '\u04ff'
                    ):
                        continue
                ko_mask_end = end
                if any(_is_hangul_syllable(c) for c in a_fold):
                    ko_ok, ko_mask_end = _has_korean_boundary(folded, idx, end)
                    if not ko_ok:
                        continue
                _mark_masked(idx, ko_mask_end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                ck = str(rec['city_key'])
                adcode = str(rec['adcode']) if rec.get('adcode') else None
                anchor_label = str(rec['anchor'])
                hits.append(
                    _SpanHit(
                        start=o_s,
                        end=o_e,
                        kind='hub' if rec.get('kind') == 'hub' else 'sub_anchor',
                        surface=nfkc[o_s:o_e],
                        city_keys=(ck,),
                        anchors=(GeoAnchor(label=anchor_label, city_key=ck, adcode=adcode, kind=str(rec.get('kind') or 'sub_anchor')),),
                        adcodes=(adcode,) if adcode and rec.get('kind') in ('district', 'county', 'sub_district') else (),
                        role=role,
                        explicit_first=_has_explicit_first_prefix(o_s),
                    )
                )

        # ------------------------------------------------------------------
        # Stage 6: Homonymous Districts/Landmarks (`西湖区`/`西湖`, `长安区`/`长安`)
        # ------------------------------------------------------------------
        homonym_hits: list[tuple[int, int, str, dict[str, Any]]] = []
        for raw_h, rec in self._homonym_patterns:
            h_fold = _strip_diacritics(raw_h).casefold()
            pos = 0
            while True:
                idx = folded.find(h_fold, pos)
                if idx < 0:
                    break
                end = idx + len(h_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                homonym_hits.append((o_s, o_e, nfkc[o_s:o_e], rec))

        # ------------------------------------------------------------------
        # Stage 7: 8-Locale City Aliases (including Korean particle stripping)
        # ------------------------------------------------------------------
        # 7a. Direct scan over folded text (longest alias first)
        for alias_key, ck, _prio, req_wb in self._city_aliases:
            pos = 0
            while True:
                idx = folded.find(alias_key, pos)
                if idx < 0:
                    break
                end = idx + len(alias_key)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if req_wb and not _has_latin_boundary(folded, idx, end):
                    continue
                # For Cyrillic, ensure left/right boundaries are not mid-word
                if not alias_key.isascii() and any('\u0400' <= c <= '\u04ff' for c in alias_key):
                    if (idx > 0 and '\u0400' <= folded[idx - 1] <= '\u04ff') or (
                        end < len(folded) and '\u0400' <= folded[end] <= '\u04ff'
                    ):
                        continue
                # For Korean Hangul aliases, enforce strict left/right syllable boundary (or valid standalone particle)
                ko_mask_end = end
                if any(_is_hangul_syllable(c) for c in alias_key):
                    ko_ok, ko_mask_end = _has_korean_boundary(folded, idx, end)
                    if not ko_ok:
                        continue
                _mark_masked(idx, ko_mask_end)
                o_s, o_e = _orig_span(idx, end)
                role = _role_for_span(o_s, o_e)
                hits.append(
                    _SpanHit(
                        start=o_s,
                        end=o_e,
                        kind='city',
                        surface=nfkc[o_s:o_e],
                        city_keys=(ck,),
                        role=role,
                        explicit_first=_has_explicit_first_prefix(o_s),
                    )
                )

        # ------------------------------------------------------------------
        # Stage 8: Macro-Regions & Provinces (only matched on unmasked spans)
        # ------------------------------------------------------------------
        region_hits: list[tuple[int, int, str, tuple[str, ...]]] = []
        for raw_r, r_fold, choices_zh in self._region_patterns:
            pos = 0
            while True:
                idx = folded.find(r_fold, pos)
                if idx < 0:
                    break
                end = idx + len(r_fold)
                pos = idx + 1
                if _is_masked(idx, end):
                    continue
                if r_fold.isascii() and not _has_latin_boundary(folded, idx, end):
                    continue
                _mark_masked(idx, end)
                o_s, o_e = _orig_span(idx, end)
                region_hits.append((o_s, o_e, nfkc[o_s:o_e], choices_zh))

        # Sort hits left-to-right
        hits.sort(key=lambda h: (h.start, h.end))

        # ------------------------------------------------------------------
        # Stage 9: Resolve Homonyms if Parent City Already Present
        # ------------------------------------------------------------------
        positive_city_set = {
            ck for h in hits if h.role == 'positive' for ck in h.city_keys
        }
        unresolved_homonyms: list[tuple[str, tuple[str, ...]]] = []
        for o_s, o_e, surf, hrec in homonym_hits:
            role = _role_for_span(o_s, o_e)
            matched_parent = [
                cand for cand in hrec['candidates'] if cand['city_key'] in positive_city_set
            ]
            if len(matched_parent) == 1:
                c = matched_parent[0]
                hits.append(
                    _SpanHit(
                        start=o_s,
                        end=o_e,
                        kind='sub_anchor',
                        surface=surf,
                        city_keys=(c['city_key'],),
                        anchors=(GeoAnchor(label=surf, city_key=c['city_key'], adcode=c['adcode'], kind='district'),),
                        adcodes=(c['adcode'],),
                        role=role,
                    )
                )
            elif role == 'positive':
                c_labels = tuple(
                    (c['label_zh'] if norm_loc == 'zh' else c.get('label_en', c['label_zh']))
                    for c in hrec['candidates']
                )
                unresolved_homonyms.append((surf, c_labels))
        hits.sort(key=lambda h: (h.start, h.end))

        # ------------------------------------------------------------------
        # Stage 10: Assemble Ordered Legs, Anchors, Exclusions & Transfer-Only
        # ------------------------------------------------------------------
        excluded_cities: list[str] = []
        transfer_only_cities: list[str] = []
        excluded_places: list[str] = []
        positive_hits: list[_SpanHit] = []

        for h in hits:
            if h.role == 'excluded':
                for ck in h.city_keys:
                    if ck not in excluded_cities:
                        excluded_cities.append(ck)
            elif h.role == 'transfer_only':
                for ck in h.city_keys:
                    if ck not in transfer_only_cities:
                        transfer_only_cities.append(ck)
            else:
                positive_hits.append(h)

        # Demote `<city>(大酒店|大饭店|饭店|酒店|宾馆|酒家)` and `<City> Hotel/Inn/Resort/...` when another distinct city
        # is present and that city ONLY appears as a hotel-name prefix (e.g. "在上海住北京饭店" / "Shanghai Beijing Hotel").
        _hotel_suffix_re = re.compile(
            r'^(?:大酒店|大饭店|饭店|酒店|宾馆|酒家|\s+(?:grand\s+)?(?:hotel|inn|resort|hostel|mansion|suites?)(?![a-z0-9_]))',
            re.IGNORECASE,
        )
        non_hotel_city_keys = {
            ck
            for h in positive_hits
            if h.kind != 'city' or not _hotel_suffix_re.match(nfkc[h.end:])
            for ck in h.city_keys
        }
        demoted_hotel_spans: list[tuple[int, int, str]] = []
        if non_hotel_city_keys:
            filtered_pos: list[_SpanHit] = []
            for h in positive_hits:
                hm = _hotel_suffix_re.match(nfkc[h.end:]) if h.kind == 'city' else None
                if hm is not None and h.city_keys and all(ck not in non_hotel_city_keys for ck in h.city_keys):
                    demoted_hotel_spans.append((h.start, h.end + hm.end(), nfkc[h.start:h.end + hm.end()]))
                    continue
                filtered_pos.append(h)
            positive_hits = filtered_pos

        # Attach protected streets (positive -> anchor if cities exist; excluded -> excluded_places)
        positive_protected_streets: list[tuple[int, int, str, tuple[str, ...]]] = []
        seen_pos_streets: set[str] = set()
        for ps_s, ps_e, street_surf, role, likely_cks in protected_street_hits:
            if role == 'excluded':
                if street_surf not in excluded_places:
                    excluded_places.append(street_surf)
            elif role == 'positive':
                if street_surf not in seen_pos_streets:
                    seen_pos_streets.add(street_surf)
                    positive_protected_streets.append((ps_s, ps_e, street_surf, likely_cks))

        # Build ordered parent key sequence (collapse ONLY immediately adjacent duplicates,
        # preserving return visits like Beijing -> Xi'an -> Beijing!).
        ordered_keys: list[str] = []
        anchors: list[str] = []
        anchor_records: list[GeoAnchor] = []
        required_adcodes: list[str] = []
        explicit_first_city: str | None = None
        distinct_scenic_sub_anchors_by_city: dict[str, set[str]] = {}

        def _append_key(ck: str) -> None:
            if not ordered_keys or ordered_keys[-1] != ck:
                ordered_keys.append(ck)

        positive_city_order: list[str] = []
        for h in positive_hits:
            for ck in h.city_keys:
                if ck not in positive_city_order:
                    positive_city_order.append(ck)

        # P2-1: Attach protected streets using likely_city_keys ∩ recognized cities first,
        # falling back to nearest preceding recognized city (handles reversed multi-city orders!).
        for ps_s, _ps_e, street_surf, likely_cks in positive_protected_streets:
            if positive_hits:
                if street_surf not in anchors:
                    matched_likely = [ck for ck in positive_city_order if ck in likely_cks]
                    if matched_likely:
                        target_ck = matched_likely[0]
                    else:
                        preceding = [h for h in positive_hits if h.end <= ps_s and h.city_keys]
                        target_ck = preceding[-1].city_keys[-1] if preceding else positive_hits[0].city_keys[0]
                    anchors.append(street_surf)
                    anchor_records.append(GeoAnchor(label=street_surf, city_key=target_ck, kind='street'))

        # P2-2: Attach protected hotel brands (`G48`: "Shangri-La Hotel Guangzhou", "Shangri-La Hotel, Beijing")
        # Only merge adjacent city into `hotel_phrase` when separated by pure whitespace/punctuation
        # (never swallow English prepositions like "in" from "Shangri-La Hotel in Beijing"!).
        _punct_gap_re = re.compile(r'^[\s,，·\-]*$')
        for hb_s, hb_e, hb_surf, _forbid in hotel_brand_hits:
            adj_city: _SpanHit | None = None
            direct_adjacent = False
            for h in positive_hits:
                if h.kind != 'city':
                    continue
                if 0 <= h.start - hb_e <= 6:
                    gap = nfkc[hb_e:h.start]
                    if _punct_gap_re.fullmatch(gap):
                        adj_city = h
                        direct_adjacent = True
                        break
                    if adj_city is None:
                        adj_city = h
                elif 0 <= hb_s - h.end <= 6:
                    gap = nfkc[h.end:hb_s]
                    if _punct_gap_re.fullmatch(gap):
                        adj_city = h
                        direct_adjacent = True
                        break
                    if adj_city is None:
                        adj_city = h
            if adj_city is None and positive_hits:
                preceding = [h for h in positive_hits if h.end <= hb_s and h.city_keys]
                adj_city = preceding[-1] if preceding else positive_hits[0]
            if adj_city is not None:
                if direct_adjacent:
                    full_start = min(hb_s, adj_city.start)
                    full_end = max(hb_e, adj_city.end)
                    hotel_phrase = nfkc[full_start:full_end].strip()
                    tokens = tuple(tok.strip(',，;；') for tok in hotel_phrase.split() if tok.strip(',，;；'))
                    anchor_entries = tokens if (hotel_phrase.isascii() and len(tokens) > 1) else (hotel_phrase,)
                else:
                    hotel_phrase = hb_surf.strip()
                    tokens = tuple(tok.strip(',，;；') for tok in hotel_phrase.split() if tok.strip(',，;；'))
                    anchor_entries = (hotel_phrase,)
                for entry in anchor_entries:
                    if entry not in anchors:
                        anchors.append(entry)
                if not any(rec.label == hotel_phrase and rec.kind == 'hotel_brand' for rec in anchor_records):
                    anchor_records.append(
                        GeoAnchor(
                            label=hotel_phrase,
                            city_key=adj_city.city_keys[0],
                            kind='hotel_brand',
                            tokens=tokens,
                        )
                    )

        for dh_s, _dh_e, dh_surf in demoted_hotel_spans:
            if positive_hits and dh_surf not in anchors:
                preceding = [h for h in positive_hits if h.end <= dh_s and h.city_keys]
                target_ck = preceding[-1].city_keys[-1] if preceding else positive_hits[0].city_keys[0]
                anchors.append(dh_surf)
                anchor_records.append(GeoAnchor(label=dh_surf, city_key=target_ck, kind='hotel_brand'))

        for h in positive_hits:
            if h.explicit_first and h.city_keys:
                explicit_first_city = h.city_keys[0]
            for ck in h.city_keys:
                _append_key(ck)
            for a in h.anchors:
                if a.label not in anchors:
                    anchors.append(a.label)
                    anchor_records.append(a)
                if a.kind in ('scenic_town', 'scenic_spot', 'county', 'sub_district'):
                    distinct_scenic_sub_anchors_by_city.setdefault(a.city_key, set()).add(a.label)
            for ad in h.adcodes:
                if ad not in required_adcodes:
                    required_adcodes.append(ad)

        # G56: if evidence_fixture supplied verified_parent and matched anchor belongs to it, ensure included
        if fixture_verified_parent is not None and not ordered_keys:
            ordered_keys.append(fixture_verified_parent)

        # G50: explicit-first reordering (`计划广佛三日，先去顺德` -> `[CN_440600, CN_440100]`)
        order_kind: GeoOrderKind = 'unspecified'
        if used_route_alias and explicit_first_city is not None and explicit_first_city in ordered_keys:
            # Move explicit_first_city to front and drop trailing duplicate caused by `先去顺德` after `广佛`
            reordered = [explicit_first_city] + [ck for ck in ordered_keys if ck != explicit_first_city]
            ordered_keys = reordered
            order_kind = 'explicit'
        elif used_route_alias and len(ordered_keys) >= 2:
            order_kind = 'suggested'
        elif len(ordered_keys) >= 2 and _EXPLICIT_ORDER_RE.search(nfkc):
            order_kind = 'explicit'

        # ------------------------------------------------------------------
        # Stage 11: Per-City Duration Contradiction Check (`G47`, P2-4)
        # ------------------------------------------------------------------
        if len(ordered_keys) >= 2 and explicit_total_days is not None and len(duration_spans) >= 3:
            # Map each positive city hit to its immediate following duration span (if before total duration)
            total_m = _TOTAL_DURATION_RE.search(nfkc)
            total_start = total_m.start() if total_m is not None else len(nfkc)
            per_city_days: list[int] = []
            for h in positive_hits:
                if h.kind != 'city' or h.start >= total_start:
                    continue
                for ds, de, dval in duration_spans:
                    if 0 <= ds - h.end <= 10 and de <= total_start:
                        if _PER_CITY_DURATION_GAP_RE.fullmatch(nfkc[h.end:ds]):
                            per_city_days.append(dval)
                            break
            if len(per_city_days) >= 2:
                sum_leg_days = sum(per_city_days)
                min_needed = sum_leg_days if no_same_day_switch else max(1, sum_leg_days - (len(per_city_days) - 1))
                if min_needed > explicit_total_days:
                    rec_keys = tuple(dict.fromkeys(ordered_keys))
                    return GeoResolutionResult(
                        state='clarify_duration',
                        locale=norm_loc,
                        ordered_parent_keys=(),
                        anchors=(),
                        duration_days=None,
                        choices=(),
                        formal_writes=0,
                        recognized=rec_keys,
                        clarification_prompt=self._build_clarification('clarify_duration', norm_loc, (), rec_keys, ()),
                        catalog_version=self._catalog_version,
                    )

        # ------------------------------------------------------------------
        # Stage 11b (P1-2): Unresolved Homonyms (`G33`, `G34`, `G52`, `G53` & mixed city+homonym)
        # Must precede Stage 12 (`partial`) and Stage 18 (`resolved_*`) so mixed queries like
        # "去北京顺便去西湖区" or "广州和西湖区" never swallow the homonym or misclassify as partial!
        # ------------------------------------------------------------------
        if unresolved_homonyms:
            _surf, hom_choices = unresolved_homonyms[0]
            rec_keys = tuple(dict.fromkeys(ordered_keys))
            return GeoResolutionResult(
                state='disambiguate_homonym',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=hom_choices,
                formal_writes=0,
                recognized=rec_keys,
                clarification_prompt=self._build_clarification(
                    'disambiguate_homonym', norm_loc, hom_choices, rec_keys, ()
                ),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 12 (P0-1): Unconsumed / Missing Coordinated Destination Detection (`G45`)
        # ------------------------------------------------------------------
        # Build unmasked positive residual text (also used by Stage 17 fuzzy fallback)
        residual_chars = []
        for idx, ch in enumerate(nfkc):
            if _role_for_span(idx, idx + 1) != 'positive':
                residual_chars.append(' ')
                continue
            f_positions = [fi for fi, oi in enumerate(orig_index_map) if oi == idx]
            if f_positions and all(masked[fi] for fi in f_positions):
                residual_chars.append(' ')
            else:
                residual_chars.append(ch)
        residual_text = ''.join(residual_chars)

        # Always strip `_DURATION_PATTERNS` BEFORE `_SAME_DAY_ROUNDTRIP_RE` so "3-day trip" never shreds!
        duration_strip_order = (*_DURATION_PATTERNS, _TOTAL_DURATION_RE, _NO_SAME_DAY_SWITCH_RE, _SAME_DAY_ROUNDTRIP_RE)
        for pat in duration_strip_order:
            residual_text = pat.sub(' ', residual_text)

        def _seg_has_any_hit(seg_start: int, seg_end: int) -> bool:
            return (
                any(not (h.end <= seg_start or h.start >= seg_end) for h in positive_hits)
                or any(not (ps_e <= seg_start or ps_s >= seg_end) for ps_s, ps_e, _, _, _ in protected_street_hits)
                or any(not (hb_e <= seg_start or hb_s >= seg_end) for hb_s, hb_e, _, _ in hotel_brand_hits)
                or any(not (pt_e <= seg_start or pt_s >= seg_end) for pt_s, pt_e, _ in protected_transit_hits)
                or any(not (pf_e <= seg_start or pf_s >= seg_end) for pf_s, pf_e, _ in protected_food_hits)
                or any(not (dh_e <= seg_start or dh_s >= seg_end) for dh_s, dh_e, _ in demoted_hotel_spans)
                or any(not (hm_e <= seg_start or hm_s >= seg_end) for hm_s, hm_e, _, _ in homonym_hits)
            )

        missing_tokens: list[str] = []
        if ordered_keys:
            # Inspect ONLY clauses containing >= 2 peer-conjoined destination slots (and/et/und/y/и/和/与/跟/、)
            # where at least one peer slot resolved to a recognized entity. Never split on `to`/greetings/commas!
            for clause_start, _clause_end, clause_text in _split_with_spans(nfkc, 0, _CLAUSE_SPLIT_RE):
                peer_segs = _split_with_spans(clause_text, clause_start, _PEER_COORD_RE)
                if len(peer_segs) < 2:
                    continue
                if not any(_seg_has_any_hit(s, e) for s, e, _ in peer_segs):
                    continue
                for seg_start, seg_end, seg_clean in peer_segs:
                    if _role_for_span(seg_start, seg_end) != 'positive':
                        continue
                    if _seg_has_any_hit(seg_start, seg_end):
                        continue
                    cleaned = seg_clean
                    for pat in duration_strip_order:
                        cleaned = pat.sub(' ', cleaned)
                    cleaned = re.sub(r'[，。,;；!?！？()（）\[\]"·•]', ' ', cleaned).strip()
                    if not cleaned:
                        continue
                    words = [
                        w.strip("'")
                        for w in cleaned.split()
                        if w.strip("'") and normalize_alias_key(w.strip("'")) not in _STOPWORD_PHRASES
                    ]
                    if not words:
                        continue
                    candidate_missing = ' '.join(words)
                    if candidate_missing.isascii():
                        if len(words) > 3:
                            continue
                        if words[0].casefold() in _NON_PLACE_LATIN_STARTERS:
                            continue
                        looks_like_place = (
                            any(w[0].isupper() for w in words)
                            or bool(_LATIN_PLACE_SUFFIX_RE.search(candidate_missing))
                        )
                        if looks_like_place and candidate_missing not in missing_tokens:
                            missing_tokens.append(candidate_missing)
                    else:
                        if (
                            2 <= len(candidate_missing) <= 8
                            and not _CJK_ACTIVITY_PREFIX_RE.search(candidate_missing)
                            and bool(_CJK_PLACE_SUFFIX_RE.search(candidate_missing))
                            and candidate_missing not in missing_tokens
                        ):
                            missing_tokens.append(candidate_missing)

        if ordered_keys and missing_tokens:
            rec_keys = tuple(dict.fromkeys(ordered_keys))
            sanitized_missing = tuple(
                dict.fromkeys(_sanitize_raw_city_codes(tok, norm_loc) for tok in missing_tokens)
            )
            return GeoResolutionResult(
                state='partial',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=(),
                formal_writes=0,
                recognized=rec_keys,
                missing=sanitized_missing,
                clarification_prompt=self._build_clarification(
                    'partial', norm_loc, (), rec_keys, sanitized_missing
                ),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 13: Compare Mode (`G30`, `G55`)
        # ------------------------------------------------------------------
        if len(ordered_keys) >= 2 and _COMPARE_CONNECTOR_RE.search(nfkc):
            unique_compare = tuple(dict.fromkeys(ordered_keys))
            choice_labels = tuple(self._localize_city(ck, norm_loc) for ck in unique_compare)
            return GeoResolutionResult(
                state='compare',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=choice_labels,
                formal_writes=0,
                clarification_prompt=self._build_clarification('compare', norm_loc, choice_labels, (), ()),
                display_summary=' vs '.join(choice_labels),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 15: Protected Route Only (`G43`) & Protected Place Context (`G44`)
        # ------------------------------------------------------------------
        if not ordered_keys and protected_transit_hits:
            prot = tuple(dict.fromkeys(surf for _, _, surf in protected_transit_hits))
            return GeoResolutionResult(
                state='route_only',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=(),
                formal_writes=0,
                protected=prot,
                clarification_prompt=self._build_clarification('route_only', norm_loc, (), (), ()),
                catalog_version=self._catalog_version,
            )

        if not ordered_keys and positive_protected_streets:
            prot = tuple(dict.fromkeys(surf for _, _, surf, _ in positive_protected_streets))
            return GeoResolutionResult(
                state='place_context',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=(),
                formal_writes=0,
                protected=prot,
                clarification_prompt=self._build_clarification('place_context', norm_loc, (), (), ()),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 16: Macro-Regions & Provinces (`G35`–`G40`)
        # ------------------------------------------------------------------
        if not ordered_keys and region_hits:
            _s, _e, _surf, reg_choices = region_hits[0]
            return GeoResolutionResult(
                state='narrow_region',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=reg_choices,
                formal_writes=0,
                clarification_prompt=self._build_clarification('narrow_region', norm_loc, reg_choices, (), ()),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 17: Single Unverified Translation Fuzzy Match (`G41`) or Unresolved (`G42`)
        # ------------------------------------------------------------------
        if not ordered_keys:
            # Conservative Latin fuzzy fallback on single unconsumed token
            clean_res = re.sub(r'[，。,;；!?！？()（）\[\]"\'·•]', ' ', residual_text).strip()
            rem_tokens = [w for w in clean_res.split() if w and normalize_alias_key(w) not in _STOPWORD_PHRASES]
            if len(rem_tokens) == 1 and rem_tokens[0].isascii():
                fuzzy_ck = self._fuzzy_match_single_city(rem_tokens[0])
                if fuzzy_ck is not None:
                    label = self._localize_city(fuzzy_ck, norm_loc)
                    return GeoResolutionResult(
                        state='confirm_single_translation',
                        locale=norm_loc,
                        ordered_parent_keys=(),
                        anchors=(),
                        duration_days=duration_days,
                        choices=(label,),
                        formal_writes=0,
                        clarification_prompt=self._build_clarification(
                            'confirm_single_translation', norm_loc, (label,), (), ()
                        ),
                        catalog_version=self._catalog_version,
                    )
            return GeoResolutionResult(
                state='unresolved',
                locale=norm_loc,
                ordered_parent_keys=(),
                anchors=(),
                duration_days=duration_days,
                choices=(),
                formal_writes=0,
                clarification_prompt=self._build_clarification('unresolved', norm_loc, (), (), ()),
                catalog_version=self._catalog_version,
            )

        # ------------------------------------------------------------------
        # Stage 18: Resolved Single or Resolved Multi-Leg
        # ------------------------------------------------------------------
        final_keys = tuple(ordered_keys)
        cross_boundary = len({_boundary_zone(ck) for ck in final_keys}) > 1
        separate_visits = (
            len(final_keys) == 1
            and len(distinct_scenic_sub_anchors_by_city.get(final_keys[0], set())) >= 2
        )
        state: GeoResolutionState = 'resolved_multi_leg' if len(final_keys) >= 2 else 'resolved_single'
        summary = ' → '.join(self._localize_city(ck, norm_loc) for ck in final_keys)

        result = GeoResolutionResult(
            state=state,
            locale=norm_loc,
            ordered_parent_keys=final_keys,
            anchors=tuple(_sanitize_raw_city_codes(a, norm_loc) for a in anchors),
            anchor_records=tuple(anchor_records),
            duration_days=duration_days,
            choices=(),
            formal_writes=0,
            order=order_kind,
            required_adcodes=tuple(required_adcodes),
            excluded=tuple(excluded_cities),
            excluded_places=tuple(_sanitize_raw_city_codes(p, norm_loc) for p in excluded_places),
            transfer_only=tuple(transfer_only_cities),
            protected=tuple(dict.fromkeys(_sanitize_raw_city_codes(surf, norm_loc) for _, _, surf in protected_transit_hits)),
            separate_visits=separate_visits,
            cross_boundary_review=cross_boundary,
            advisory=fixture_advisory,
            display_summary=summary,
            catalog_version=self._catalog_version,
        )
        return result


_DEFAULT_RESOLVER: MultiCityGeoResolver | None = None


def get_geo_resolver() -> MultiCityGeoResolver:
    global _DEFAULT_RESOLVER
    if _DEFAULT_RESOLVER is None:
        _DEFAULT_RESOLVER = MultiCityGeoResolver()
    return _DEFAULT_RESOLVER


def resolve_geo_intent(
    text: str,
    *,
    locale: str = 'zh',
    evidence_fixture: Mapping[str, Any] | None = None,
) -> GeoResolutionResult:
    """Resolve an 8-locale traveler destination query via the singleton GB/T 2260 state machine."""
    return get_geo_resolver().resolve(text, locale=locale, evidence_fixture=evidence_fixture)
