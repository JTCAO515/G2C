"""Zero-network, fail-closed read-only loader and bilingual search over `knowledge/domains/`.

Provides local cached access to the verified China vertical domain knowledge packs without
touching any external network or paid API:
  - `load_domain_kb(root=None)`
  - `list_domains()`
  - `get_entry_by_id(entry_id)`
  - `search_domain_entries(query=None, domain=None, city=None, tags=None, evidence_level=None,
                           include_expired=True, as_of=None, limit=20)`

Key guarantees:
  - Fail-closed on missing/tampered/corrupted `index.v1.json` or `.v1.json` packs, duplicate JSON
    keys, duplicate entry IDs, S3 escalation into `official_fact`, or invalid query filters.
  - Strict evidence honesty: `community_experience` is NEVER disguised as `official_fact`; every
    returned record explicitly exposes `evidence_level`, `is_official`, `source_tier`, `is_expired`
    (relative to `as_of`), and `needs_recheck_fields`.
  - Authority-aware bilingual ranking: matches Chinese and English keywords, domain slugs/codes,
    city/region aliases, and normalized tags; ranks `official_fact` ahead of `community_experience`
    on comparable relevance.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import hashlib
import importlib.util
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

VALID_EVIDENCE_LEVELS: frozenset[str] = frozenset(('official_fact', 'community_experience'))
_TIER_RANK: dict[str, int] = {'S1': 3, 'S2': 2, 'S3': 1}
_CONFIDENCE_RANK: dict[str, int] = {'high': 3, 'medium': 2, 'low': 1}
_NATIONWIDE_CANONICAL = 'nationwide'

_STOP_TAGS: frozenset[str] = frozenset((
    'and', 'or', 'the', 'of', 'for', 'in', 'to', 'vs', 'with', 'on', 'at', 'by', 'v1', 'general',
))

# Bidirectional city/region aliases covering all 75 ingested city slugs plus common bilingual names.
_CITY_ALIASES: dict[str, str] = {
    'beijing': 'beijing', '北京': 'beijing', 'peking': 'beijing',
    'shanghai': 'shanghai', '上海': 'shanghai',
    'guangzhou': 'guangzhou', '广州': 'guangzhou', 'canton': 'guangzhou',
    'shenzhen': 'shenzhen', '深圳': 'shenzhen',
    'chengdu': 'chengdu', '成都': 'chengdu',
    'chongqing': 'chongqing', '重庆': 'chongqing',
    'xian': 'xian', "xi'an": 'xian', 'xi-an': 'xian', '西安': 'xian',
    'hangzhou': 'hangzhou', '杭州': 'hangzhou',
    'suzhou': 'suzhou', '苏州': 'suzhou',
    'nanjing': 'nanjing', '南京': 'nanjing',
    'xiamen': 'xiamen', '厦门': 'xiamen',
    'guilin': 'guilin', '桂林': 'guilin',
    'kunming': 'kunming', '昆明': 'kunming',
    'qingdao': 'qingdao', '青岛': 'qingdao',
    'tianjin': 'tianjin', '天津': 'tianjin',
    'sanya': 'sanya', '三亚': 'sanya',
    'haikou': 'haikou', '海口': 'haikou',
    'hainan': 'hainan', '海南': 'hainan',
    'zhuhai': 'zhuhai', '珠海': 'zhuhai',
    'foshan': 'foshan', '佛山': 'foshan',
    'harbin': 'harbin', '哈尔滨': 'harbin',
    'wuhan': 'wuhan', '武汉': 'wuhan',
    'dalian': 'dalian', '大连': 'dalian',
    'shenyang': 'shenyang', '沈阳': 'shenyang',
    'changsha': 'changsha', '长沙': 'changsha',
    'lanzhou': 'lanzhou', '兰州': 'lanzhou',
    'lhasa': 'lhasa', '拉萨': 'lhasa',
    'urumqi': 'urumqi', '乌鲁木齐': 'urumqi',
    'lijiang': 'lijiang', '丽江': 'lijiang',
    'dali': 'dali', '大理': 'dali',
    'shangrila': 'shangrila', 'shangri-la': 'shangrila', '香格里拉': 'shangrila',
    'zhangjiajie': 'zhangjiajie', '张家界': 'zhangjiajie',
    'jiuzhaigou': 'jiuzhaigou', '九寨沟': 'jiuzhaigou',
    'huangshan': 'huangshan', '黄山': 'huangshan',
    'dunhuang': 'dunhuang', '敦煌': 'dunhuang',
    'yiwu': 'yiwu', '义乌': 'yiwu',
    'beihai': 'beihai', '北海': 'beihai',
    'wenzhou': 'wenzhou', '温州': 'wenzhou',
    'zhoushan': 'zhoushan', '舟山': 'zhoushan',
    'lianyungang': 'lianyungang', '连云港': 'lianyungang',
    'dongguan': 'dongguan', '东莞': 'dongguan',
    'zhongshan': 'zhongshan', '中山': 'zhongshan',
    'zhaoqing': 'zhaoqing', '肇庆': 'zhaoqing',
    'huizhou': 'huizhou', '惠州': 'huizhou',
    'jiangmen': 'jiangmen', '江门': 'jiangmen',
    'chaozhou': 'chaozhou', '潮州': 'chaozhou',
    'shantou': 'shantou', '汕头': 'shantou',
    'fuzhou': 'fuzhou', '福州': 'fuzhou',
    'quanzhou': 'quanzhou', '泉州': 'quanzhou',
    'guiyang': 'guiyang', '贵阳': 'guiyang',
    'hefei': 'hefei', '合肥': 'hefei',
    'jinan': 'jinan', '济南': 'jinan',
    'yantai': 'yantai', '烟台': 'yantai',
    'weihai': 'weihai', '威海': 'weihai',
    'changchun': 'changchun', '长春': 'changchun',
    'xining': 'xining', '西宁': 'xining',
    'yinchuan': 'yinchuan', '银川': 'yinchuan',
    'kashgar': 'kashgar', '喀什': 'kashgar',
    'xishuangbanna': 'xishuangbanna', '西双版纳': 'xishuangbanna',
    'yangshuo': 'yangshuo', '阳朔': 'yangshuo',
    'leshan': 'leshan', '乐山': 'leshan',
    'daocheng': 'daocheng', '稻城': 'daocheng',
    'boao': 'boao', '博鳌': 'boao',
    'qionghai': 'qionghai', '琼海': 'qionghai',
    'zhangye': 'zhangye', '张掖': 'zhangye',
    'jiayuguan': 'jiayuguan', '嘉峪关': 'jiayuguan',
    'hongcun': 'hongcun', '宏村': 'hongcun',
    'kaili': 'kaili', '凯里': 'kaili',
    'jianyang': 'jianyang', '简阳': 'jianyang',
    'hong_kong': 'hong_kong', 'hongkong': 'hong_kong', 'hong kong': 'hong_kong',
    'hk': 'hong_kong', '香港': 'hong_kong',
    'macau': 'macau', 'macao': 'macau', 'mo': 'macau', '澳门': 'macau', '澳門': 'macau',
    'nationwide': _NATIONWIDE_CANONICAL, 'national': _NATIONWIDE_CANONICAL,
    'china': _NATIONWIDE_CANONICAL, '全国': _NATIONWIDE_CANONICAL, '中国': _NATIONWIDE_CANONICAL,
}

_REGION_CITY_SETS: dict[str, frozenset[str]] = {
    'gba': frozenset((
        'hong_kong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    'greater_bay_area': frozenset((
        'hong_kong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    '大湾区': frozenset((
        'hong_kong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    '粤港澳大湾区': frozenset((
        'hong_kong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    'yangtze_delta': frozenset(('shanghai', 'hangzhou', 'suzhou', 'nanjing', 'wenzhou', 'zhoushan')),
    '长三角': frozenset(('shanghai', 'hangzhou', 'suzhou', 'nanjing', 'wenzhou', 'zhoushan')),
}

_SPLIT_TOKEN_RE = re.compile(r'[\s,，、;；/|·]+')
_ASCII_TOKEN_RE = re.compile(r'[a-z0-9]+')
_CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]+')
_TAG_SPLIT_RE = re.compile(r'[._\-\s/]+')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class DomainKnowledgeError(ValueError):
    """Fail-closed error raised on invalid KB data, tampered index, or illegal query arguments."""


@lru_cache(maxsize=1)
def _load_domainlib():
    lib_path = DEFAULT_DOMAINS_ROOT / 'domainlib.py'
    if not lib_path.is_file():
        raise DomainKnowledgeError(f'missing_domainlib:{lib_path}')
    spec = importlib.util.spec_from_file_location('g2c_knowledge_domainlib', lib_path)
    if spec is None or spec.loader is None:
        raise DomainKnowledgeError(f'unusable_domainlib:{lib_path}')
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _normalize_city_key(value: str) -> str:
    cleaned = re.sub(r'\s+', ' ', value.strip()).casefold()
    if cleaned in _CITY_ALIASES:
        return _CITY_ALIASES[cleaned]
    underscored = cleaned.replace('-', '_').replace(' ', '_')
    if underscored in _CITY_ALIASES:
        return _CITY_ALIASES[underscored]
    return underscored


def _normalize_tag(value: str) -> str:
    return re.sub(r'[\s\-]+', '_', value.strip().casefold()).strip('_')


def _derive_entry_tags(entry: Mapping[str, Any], *, domain_dir: str, pack_domain: str, pack_id: str) -> tuple[str, ...]:
    tags: set[str] = set()
    for raw in (domain_dir, pack_domain, entry.get('domain', ''), entry.get('subtopic', '')):
        if isinstance(raw, str) and raw.strip():
            norm = _normalize_tag(raw)
            if norm:
                tags.add(norm)
            for part in _TAG_SPLIT_RE.split(raw.casefold()):
                part = part.strip()
                if len(part) >= 2 and part not in _STOP_TAGS:
                    tags.add(part)
    eid = entry.get('id', '')
    if isinstance(eid, str):
        for part in _TAG_SPLIT_RE.split(eid.casefold()):
            part = part.strip()
            if len(part) >= 2 and part not in _STOP_TAGS:
                tags.add(part)
    if isinstance(pack_id, str):
        for part in _TAG_SPLIT_RE.split(pack_id.casefold()):
            part = part.strip()
            if len(part) >= 2 and part not in _STOP_TAGS and not re.fullmatch(r'kb\d+', part):
                tags.add(part)
    for city in entry.get('cities', ()):
        if isinstance(city, str) and city.strip():
            tags.add(_normalize_city_key(city))
    for explicit in entry.get('tags', ()):
        if isinstance(explicit, str) and explicit.strip():
            norm = _normalize_tag(explicit)
            if norm:
                tags.add(norm)
    sf = entry.get('structured_facts')
    if isinstance(sf, Mapping):
        for key in sf.keys():
            if isinstance(key, str):
                norm = _normalize_tag(key)
                if norm:
                    tags.add(norm)
    return tuple(sorted(tags))


def _flatten_json_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        out: list[str] = []
        for k, v in value.items():
            out.append(str(k))
            out.extend(_flatten_json_strings(v))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_flatten_json_strings(item))
        return out
    return []


@dataclass(frozen=True)
class IndexedEntry:
    entry_id: str
    domain_dir: str
    pack_domain: str
    entry_domain: str
    pack_id: str
    source_file: str
    evidence_level: str
    source_tier: str
    confidence: str
    checked_on: date
    expires_on: date
    cities_canonical: frozenset[str]
    tags: tuple[str, ...]
    tags_set: frozenset[str]
    title_blob: str
    summary_blob: str
    meta_blob: str
    body_blob: str
    raw_entry: Mapping[str, Any]

    def to_public_dict(
        self,
        *,
        as_of: date,
        relevance_score: float | None = None,
    ) -> dict[str, Any]:
        payload = copy.deepcopy(dict(self.raw_entry))
        is_expired = as_of >= self.expires_on
        # Explicit honesty & retrieval metadata: community_experience is NEVER disguised as official_fact.
        payload['evidence_level'] = self.evidence_level
        payload['is_official'] = self.evidence_level == 'official_fact'
        payload['is_expired'] = is_expired
        payload['as_of'] = as_of.isoformat()
        payload['needs_recheck_fields'] = list(self.raw_entry.get('needs_recheck_fields', ()))
        payload['domain_dir'] = self.domain_dir
        payload['pack_domain'] = self.pack_domain
        payload['pack_id'] = self.pack_id
        payload['source_file'] = self.source_file
        payload['tags'] = list(self.tags)
        if relevance_score is not None:
            payload['relevance_score'] = round(float(relevance_score), 4)
        return payload


@dataclass(frozen=True)
class DomainKnowledgeBase:
    root: Path
    corpus_sha256: str
    index: Mapping[str, Any]
    domains: tuple[Mapping[str, Any], ...]
    entries: tuple[IndexedEntry, ...]
    entries_by_id: Mapping[str, IndexedEntry]


def _resolve_root(root: str | Path | None) -> Path:
    if root is None:
        return DEFAULT_DOMAINS_ROOT.resolve()
    if not isinstance(root, (str, Path)):
        raise DomainKnowledgeError(f'invalid_root_type:{type(root).__name__}')
    return Path(root).resolve()


def _parse_as_of(as_of: date | datetime | str | None) -> date:
    if as_of is None:
        return datetime.now(SHANGHAI_TZ).date()
    if isinstance(as_of, bool):
        raise DomainKnowledgeError('invalid_as_of:bool')
    if isinstance(as_of, datetime):
        return as_of.date()
    if isinstance(as_of, date):
        return as_of
    if isinstance(as_of, str):
        clean = as_of.strip()
        if _ISO_DATE_RE.fullmatch(clean) is None:
            raise DomainKnowledgeError(f'invalid_as_of:{as_of!r}')
        try:
            return date.fromisoformat(clean)
        except ValueError as exc:
            raise DomainKnowledgeError(f'invalid_as_of:{as_of!r}') from exc
    raise DomainKnowledgeError(f'invalid_as_of_type:{type(as_of).__name__}')


@lru_cache(maxsize=8)
def _load_domain_kb_cached(resolved_root: str, verify_index: bool) -> DomainKnowledgeBase:
    root_path = Path(resolved_root)
    if not root_path.is_dir():
        raise DomainKnowledgeError(f'domains_root_unavailable:{root_path}')

    domainlib = _load_domainlib()
    try:
        index_doc = domainlib.check_corpus(root_path, require_index=verify_index)
        loaded_packs = domainlib.load_corpus(root_path)
    except domainlib.DomainKnowledgeInvalid as exc:
        raise DomainKnowledgeError(str(exc)) from exc

    # Double-check SHA-256 integrity of every indexed file against loaded bytes.
    indexed_files = {
        f['path']: f['sha256']
        for d in index_doc['domains']
        for f in d['files']
    }
    indexed_entries: list[IndexedEntry] = []
    entries_by_id: dict[str, IndexedEntry] = {}

    for pack in loaded_packs:
        expected_sha = indexed_files.get(pack.rel_path)
        if expected_sha != pack.sha256:
            raise DomainKnowledgeError(f'index_sha256_mismatch:{pack.rel_path}')
        for entry in pack.doc['entries']:
            eid = entry['id']
            if eid in entries_by_id:
                raise DomainKnowledgeError(f'duplicate_entry_id:{eid}')
            evidence_level = entry['evidence_type']
            if evidence_level not in VALID_EVIDENCE_LEVELS:
                raise DomainKnowledgeError(f'invalid_evidence_level:{evidence_level!r}')
            cities_canon = frozenset(_normalize_city_key(c) for c in entry['cities'])
            tags = _derive_entry_tags(
                entry,
                domain_dir=pack.domain_dir,
                pack_domain=pack.domain,
                pack_id=pack.pack_id,
            )
            title_blob = f"{entry['title_zh']} {entry['title_en']}".casefold()
            summary_blob = f"{entry['summary_zh']} {entry['summary_en']}".casefold()
            meta_blob = ' '.join((
                eid,
                pack.domain_dir,
                pack.domain,
                entry['domain'],
                entry['subtopic'],
                *entry['cities'],
                *tags,
            )).casefold()
            body_parts: list[str] = [
                *entry['actionable_steps_zh'],
                *entry['actionable_steps_en'],
                *entry['pitfalls_or_warnings'],
                entry['applicability']['who'],
                entry['applicability']['when'],
                *entry['applicability']['conditions'],
                *entry['applicability']['limitations'],
                *_flatten_json_strings(entry['structured_facts']),
            ]
            body_blob = ' '.join(body_parts).casefold()
            rec = IndexedEntry(
                entry_id=eid,
                domain_dir=pack.domain_dir,
                pack_domain=pack.domain,
                entry_domain=entry['domain'],
                pack_id=pack.pack_id,
                source_file=pack.rel_path,
                evidence_level=evidence_level,
                source_tier=entry['source_tier'],
                confidence=entry['confidence'],
                checked_on=date.fromisoformat(entry['checked_on']),
                expires_on=date.fromisoformat(entry['expires_on']),
                cities_canonical=cities_canon,
                tags=tags,
                tags_set=frozenset(tags),
                title_blob=title_blob,
                summary_blob=summary_blob,
                meta_blob=meta_blob,
                body_blob=body_blob,
                raw_entry=MappingProxyType(copy.deepcopy(entry)),
            )
            indexed_entries.append(rec)
            entries_by_id[eid] = rec

    # Verify corpus digest integrity against index.
    hasher = hashlib.sha256()
    for path_key in sorted(indexed_files):
        hasher.update(f'{path_key}:{indexed_files[path_key]}\n'.encode('utf-8'))
    if hasher.hexdigest() != index_doc['corpus_sha256']:
        raise DomainKnowledgeError('index_corpus_sha256_mismatch')

    frozen_domains = tuple(MappingProxyType(copy.deepcopy(d)) for d in index_doc['domains'])
    return DomainKnowledgeBase(
        root=root_path,
        corpus_sha256=index_doc['corpus_sha256'],
        index=MappingProxyType(copy.deepcopy(index_doc)),
        domains=frozen_domains,
        entries=tuple(indexed_entries),
        entries_by_id=MappingProxyType(entries_by_id),
    )


def clear_domain_kb_cache() -> None:
    """Clear the read-only domain KB cache (useful in isolated tests)."""
    _load_domain_kb_cached.cache_clear()


def load_domain_kb(root: str | Path | None = None, *, verify_index: bool = True) -> DomainKnowledgeBase:
    """Load and cache the verified read-only domain knowledge base."""
    if not isinstance(verify_index, bool):
        raise DomainKnowledgeError('invalid_verify_index:bool_required')
    resolved = _resolve_root(root)
    return _load_domain_kb_cached(str(resolved), verify_index)


def list_domains(*, root: str | Path | None = None) -> list[dict[str, Any]]:
    """Return read-only metadata summaries for all ingested vertical domains."""
    kb = load_domain_kb(root=root)
    return [copy.deepcopy(dict(domain_info)) for domain_info in kb.domains]


def get_entry_by_id(
    entry_id: str,
    *,
    as_of: date | datetime | str | None = None,
    root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single domain knowledge entry by its globally unique dotted ID."""
    if not isinstance(entry_id, str) or not entry_id.strip():
        raise DomainKnowledgeError('invalid_entry_id:non_empty_string_required')
    effective_as_of = _parse_as_of(as_of)
    kb = load_domain_kb(root=root)
    rec = kb.entries_by_id.get(entry_id.strip())
    if rec is None:
        return None
    return rec.to_public_dict(as_of=effective_as_of)


def _match_domain(rec: IndexedEntry, domain_filter: str, domainlib: Any) -> bool:
    clean = domain_filter.strip().casefold()
    as_dir = clean.replace('_', '-')
    as_code = domainlib.DOMAIN_DIR_TO_CODE.get(as_dir, clean.replace('-', '_'))
    return (
        rec.domain_dir == as_dir
        or rec.pack_domain == as_code
        or rec.entry_domain == as_code
    )


def _match_city(
    rec: IndexedEntry,
    city_filter: str,
    *,
    include_nationwide: bool,
) -> tuple[bool, float]:
    raw = re.sub(r'\s+', ' ', city_filter.strip()).casefold()
    region_key = raw.replace('-', '_').replace(' ', '_')
    if raw in _REGION_CITY_SETS:
        target_cities = _REGION_CITY_SETS[raw]
    elif region_key in _REGION_CITY_SETS:
        target_cities = _REGION_CITY_SETS[region_key]
    else:
        target_cities = frozenset((_normalize_city_key(raw),))

    if rec.cities_canonical & target_cities:
        return True, 2.0
    if include_nationwide and _NATIONWIDE_CANONICAL in rec.cities_canonical:
        return True, 0.5
    return False, 0.0


def _score_query(rec: IndexedEntry, query: str) -> float:
    q = re.sub(r'\s+', ' ', query.strip()).casefold()
    if not q:
        return 0.0

    score = 0.0
    # Full phrase exact match receives strong priority.
    if q in rec.title_blob:
        score += 30.0
    if q in rec.meta_blob:
        score += 18.0
    if q in rec.summary_blob:
        score += 16.0
    if q in rec.body_blob:
        score += 8.0

    # Tokenize bilingual segments (ASCII words/numbers + CJK runs + CJK bigrams for long CJK runs).
    segments = [seg for seg in _SPLIT_TOKEN_RE.split(q) if seg]
    terms: list[str] = []
    seen_terms: set[str] = set()

    def _add_term(term: str) -> None:
        if term and term not in seen_terms:
            seen_terms.add(term)
            terms.append(term)

    for seg in segments:
        if len(seg) >= 2:
            _add_term(seg)
        for ascii_tok in _ASCII_TOKEN_RE.findall(seg):
            if len(ascii_tok) >= 2 or ascii_tok.isdigit():
                _add_term(ascii_tok)
        for cjk_run in _CJK_RUN_RE.findall(seg):
            if len(cjk_run) >= 2:
                _add_term(cjk_run)
                if len(cjk_run) > 2:
                    for i in range(len(cjk_run) - 1):
                        _add_term(cjk_run[i : i + 2])
            elif len(segments) == 1:
                _add_term(cjk_run)

    if not terms:
        return score

    matched_terms = 0
    for term in terms:
        weight = 1.5 if len(term) >= 3 else 1.0
        hit = False
        if term in rec.title_blob:
            score += 7.0 * weight
            hit = True
        if term in rec.meta_blob:
            score += 4.5 * weight
            hit = True
        if term in rec.summary_blob:
            score += 4.0 * weight
            hit = True
        if term in rec.body_blob:
            score += 2.0 * weight
            hit = True
        if hit:
            matched_terms += 1

    # Require full phrase match OR at least one meaningful term hit (and for multi-term queries,
    # reward high coverage while preventing single-bigram noise from outranking true matches).
    if matched_terms == 0:
        return score
    coverage = matched_terms / len(terms)
    score += coverage * 10.0
    return score


def search_domain_entries(
    query: str | None = None,
    domain: str | None = None,
    city: str | None = None,
    tags: Iterable[str] | str | None = None,
    evidence_level: str | None = None,
    include_expired: bool = True,
    as_of: date | datetime | str | None = None,
    limit: int = 20,
    *,
    include_nationwide: bool = False,
    root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Search verified vertical domain knowledge entries locally (zero network / fail-closed).

    Parameters:
      - query: optional Chinese or English keywords.
      - domain: optional domain directory slug (e.g. 'policies-and-safety') or domain code
                (e.g. 'policies_safety', 'events_cruise_gba', 'booking_rules').
      - city: optional English slug, Chinese city name, or region alias (e.g. 'shanghai', '上海',
              'hong_kong', '香港', 'gba', 'nationwide').
      - tags: optional tag string or iterable of tag strings (AND match across normalized tags).
      - evidence_level: optional strict filter ('official_fact' or 'community_experience').
                        Unknown or illegal values raise DomainKnowledgeError (fail-closed).
      - include_expired: when False, excludes entries with `as_of >= expires_on`.
      - as_of: optional reference date (`date` or `YYYY-MM-DD`); defaults to Asia/Shanghai today.
      - limit: maximum results to return (positive integer, default 20).
    """
    if evidence_level is not None:
        if not isinstance(evidence_level, str) or evidence_level not in VALID_EVIDENCE_LEVELS:
            raise DomainKnowledgeError(
                f'invalid_evidence_level:{evidence_level!r}; expected one of {sorted(VALID_EVIDENCE_LEVELS)}'
            )
    if not isinstance(include_expired, bool):
        raise DomainKnowledgeError('invalid_include_expired:bool_required')
    if not isinstance(include_nationwide, bool):
        raise DomainKnowledgeError('invalid_include_nationwide:bool_required')
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise DomainKnowledgeError(f'invalid_limit:{limit!r}; positive integer required')
    if query is not None and not isinstance(query, str):
        raise DomainKnowledgeError(f'invalid_query_type:{type(query).__name__}')
    if domain is not None and (not isinstance(domain, str) or not domain.strip()):
        raise DomainKnowledgeError(f'invalid_domain:{domain!r}')
    if city is not None and (not isinstance(city, str) or not city.strip()):
        raise DomainKnowledgeError(f'invalid_city:{city!r}')

    required_tags: list[str] = []
    if tags is not None:
        if isinstance(tags, str):
            norm = _normalize_tag(tags)
            if not norm:
                raise DomainKnowledgeError('invalid_tags:blank_tag')
            required_tags.append(norm)
        elif isinstance(tags, Iterable):
            for item in tags:
                if not isinstance(item, str) or not item.strip():
                    raise DomainKnowledgeError(f'invalid_tag_item:{item!r}')
                norm = _normalize_tag(item)
                if not norm:
                    raise DomainKnowledgeError(f'invalid_tag_item:{item!r}')
                required_tags.append(norm)
        else:
            raise DomainKnowledgeError(f'invalid_tags_type:{type(tags).__name__}')

    effective_as_of = _parse_as_of(as_of)
    kb = load_domain_kb(root=root)
    domainlib = _load_domainlib()

    query_clean = query.strip() if query is not None else ''
    scored: list[tuple[tuple[Any, ...], float, IndexedEntry]] = []

    for rec in kb.entries:
        if evidence_level is not None and rec.evidence_level != evidence_level:
            continue
        is_expired = effective_as_of >= rec.expires_on
        if not include_expired and is_expired:
            continue
        if domain is not None and not _match_domain(rec, domain, domainlib):
            continue
        city_bonus = 0.0
        if city is not None:
            matched_city, city_bonus = _match_city(rec, city, include_nationwide=include_nationwide)
            if not matched_city:
                continue
        if required_tags:
            if not all(
                tag in rec.tags_set or any(tag in candidate for candidate in rec.tags)
                for tag in required_tags
            ):
                continue

        is_official = rec.evidence_level == 'official_fact'
        tier_rank = _TIER_RANK.get(rec.source_tier, 0)
        conf_rank = _CONFIDENCE_RANK.get(rec.confidence, 0)

        if query_clean:
            rel_score = _score_query(rec, query_clean)
            if rel_score <= 0.0:
                continue
            # Relevance dominates, while official_fact gets a clean authority boost so official
            # policy/facts rank ahead of community anecdotes on comparable relevance.
            authority_bonus = (6.0 if is_official else 0.0) + (tier_rank * 0.5)
            total_score = rel_score + authority_bonus + city_bonus
            sort_key = (
                -round(total_score, 4),
                0 if is_official else 1,
                -tier_rank,
                0 if not is_expired else 1,
                -conf_rank,
                rec.entry_id,
            )
            scored.append((sort_key, total_score, rec))
        else:
            # Filter-only listing: authoritative official_fact first (S1 > S2 > S3), then non-expired,
            # higher city specificity, higher confidence, deterministic ID.
            total_score = (10.0 if is_official else 0.0) + tier_rank + city_bonus
            sort_key = (
                0 if is_official else 1,
                -tier_rank,
                0 if not is_expired else 1,
                -city_bonus,
                -conf_rank,
                rec.entry_id,
            )
            scored.append((sort_key, total_score, rec))

    scored.sort(key=lambda item: item[0])
    return [
        rec.to_public_dict(as_of=effective_as_of, relevance_score=score)
        for _, score, rec in scored[:limit]
    ]
