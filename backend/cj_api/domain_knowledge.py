"""Zero-network, fail-closed read-only loader and bilingual search over `knowledge/domains/`.

Provides local cached access to the verified China vertical domain knowledge packs without
touching any external network or paid API:
  - `load_domain_kb(root=None)`
  - `list_domains()`
  - `get_entry_by_id(entry_id)`
  - `search_domain_entries(query=None, domain=None, city=None, tags=None, evidence_level=None,
                           include_expired=True, as_of=None, limit=20)`

Key guarantees:
  - Deeply frozen process-level cache (`MappingProxyType` + `tuple` recursively) preventing any
    caller from mutating cached KB structures; all public APIs return thawed independent copies.
  - Single-pass verified read via `domainlib.check_and_load_corpus()` eliminating TOCTOU/double-read.
  - Fail-closed on missing/tampered/corrupted `index.v1.json` or `.v1.json` packs, duplicate JSON
    keys, duplicate entry IDs, S3 escalation into `official_fact`, unknown domain, naive datetime,
    invalid evidence_level/tags/limits, or oversized queries.
  - Strict evidence honesty: `community_experience` is NEVER disguised as `official_fact`; every
    returned record explicitly exposes `evidence_level`, `is_official`, `source_tier`, `is_expired`
    (relative to `as_of` in `Asia/Shanghai`), and `needs_recheck_fields`.
  - Authority-aware bilingual ranking with stop-word filtering, ASCII word-boundary matching, exact
    normalized tag matching, and bounded query complexity (anti-CPU-DoS).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import hashlib
import importlib.util
from pathlib import Path
import re
import sys
from types import MappingProxyType
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

VALID_EVIDENCE_LEVELS: frozenset[str] = frozenset(('official_fact', 'community_experience'))
MAX_QUERY_CHARS = 512
MAX_QUERY_TERMS = 64
MAX_LIMIT = 5000

_TIER_RANK: dict[str, int] = {'S1': 3, 'S2': 2, 'S3': 1}
_CONFIDENCE_RANK: dict[str, int] = {'high': 3, 'medium': 2, 'low': 1}
_NATIONWIDE_CANONICAL = 'nationwide'

_STOP_TAGS: frozenset[str] = frozenset((
    'and', 'or', 'the', 'of', 'for', 'in', 'to', 'vs', 'with', 'on', 'at', 'by', 'v1', 'general',
))
_ENGLISH_STOP_WORDS: frozenset[str] = frozenset((
    'a', 'an', 'the', 'and', 'or', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from',
    'as', 'is', 'are', 'was', 'were', 'be', 'been', 'it', 'its', 'this', 'that', 'these', 'those',
    'can', 'do', 'does', 'if', 'no', 'not', 'vs', 'how', 'what', 'when', 'where', 'who', 'why',
))

# Bidirectional city/region aliases covering all ingested city slugs across 16 vertical domains.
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
    'tibet': 'tibet', '西藏': 'tibet', 'xizang': 'tibet',
    'urumqi': 'urumqi', '乌鲁木齐': 'urumqi',
    'lijiang': 'lijiang', '丽江': 'lijiang',
    'dali': 'dali', '大理': 'dali',
    'shangrila': 'shangrila', 'shangri-la': 'shangrila', '香格里拉': 'shangrila',
    'diqing': 'diqing', '迪庆': 'diqing',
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
    'aba': 'aba', '阿坝': 'aba',
    'alashankou': 'alashankou', '阿拉山口': 'alashankou',
    'altay': 'altay', '阿勒泰': 'altay',
    'anshun': 'anshun', '安顺': 'anshun',
    'baoding': 'baoding', '保定': 'baoding',
    'baoshan': 'baoshan', '保山': 'baoshan',
    'baishan': 'baishan', '白山': 'baishan',
    'burqin': 'burqin', '布尔津': 'burqin',
    'cangzhou': 'cangzhou', '沧州': 'cangzhou',
    'chaka': 'chaka', '茶卡': 'chaka', '茶卡盐湖': 'chaka',
    'changbaishan': 'changbaishan', '长白山': 'changbaishan',
    'chengde': 'chengde', '承德': 'chengde',
    'chongzuo': 'chongzuo', '崇左': 'chongzuo',
    'datong': 'datong', '大同': 'datong',
    'dazu': 'dazu', '大足': 'dazu',
    'dengfeng': 'dengfeng', '登封': 'dengfeng',
    'deyang': 'deyang', '德阳': 'deyang',
    'dongxing': 'dongxing', '东兴': 'dongxing',
    'dujiangyan': 'dujiangyan', '都江堰': 'dujiangyan',
    'emeishan': 'emeishan', '峨眉山': 'emeishan',
    'erenhot': 'erenhot', '二连浩特': 'erenhot',
    'fukang': 'fukang', '阜康': 'fukang',
    'ganzi': 'ganzi', 'garze': 'ganzi', '甘孜': 'ganzi',
    'guanghan': 'guanghan', '广汉': 'guanghan',
    'guazhou': 'guazhou', '瓜州': 'guazhou',
    'haixi': 'haixi', '海西': 'haixi', '海西州': 'haixi',
    'handan': 'handan', '邯郸': 'handan',
    'hekou': 'hekou', '河口': 'hekou',
    'hohhot': 'hohhot', 'huhehaote': 'hohhot', '呼和浩特': 'hohhot',
    'horgos': 'horgos', '霍尔果斯': 'horgos',
    'hubei': 'hubei', '湖北': 'hubei',
    'jiaxing': 'jiaxing', '嘉兴': 'jiaxing',
    'jilin': 'jilin', '吉林': 'jilin',
    'jingdezhen': 'jingdezhen', '景德镇': 'jingdezhen',
    'jining': 'jining', '济宁': 'jining',
    'jinzhong': 'jinzhong', '晋中': 'jinzhong',
    'jiuquan': 'jiuquan', '酒泉': 'jiuquan',
    'kaifeng': 'kaifeng', '开封': 'kaifeng',
    'linfen': 'linfen', '临汾': 'linfen',
    'luoyang': 'luoyang', '洛阳': 'luoyang',
    'manzhouli': 'manzhouli', '满洲里': 'manzhouli',
    'mohan': 'mohan', '磨憨': 'mohan',
    'mudanjiang': 'mudanjiang', '牡丹江': 'mudanjiang',
    'nanan': 'nanan', "nan'an": 'nanan', '南安': 'nanan',
    'nanchang': 'nanchang', '南昌': 'nanchang',
    'nanning': 'nanning', '南宁': 'nanning',
    'nanping': 'nanping', '南平': 'nanping',
    'ningbo': 'ningbo', '宁波': 'ningbo',
    'pingtan': 'pingtan', '平潭': 'pingtan',
    'pingxiang': 'pingxiang', '凭祥': 'pingxiang',
    'pingyao': 'pingyao', '平遥': 'pingyao',
    'qinhuangdao': 'qinhuangdao', '秦皇岛': 'qinhuangdao',
    'qufu': 'qufu', '曲阜': 'qufu',
    'shaoxing': 'shaoxing', '绍兴': 'shaoxing',
    'shijiazhuang': 'shijiazhuang', '石家庄': 'shijiazhuang',
    'songpan': 'songpan', '松潘': 'songpan',
    'taian': 'taian', '泰安': 'taian',
    'taiyuan': 'taiyuan', '太原': 'taiyuan',
    'tianshui': 'tianshui', '天水': 'tianshui',
    'tongxiang': 'tongxiang', '桐乡': 'tongxiang',
    'turpan': 'turpan', '吐鲁番': 'turpan',
    'weinan': 'weinan', '渭南': 'weinan',
    'wuxi': 'wuxi', '无锡': 'wuxi',
    'wuyishan': 'wuyishan', '武夷山': 'wuyishan',
    'wuzhen': 'wuzhen', '乌镇': 'wuzhen',
    'xianyang': 'xianyang', '咸阳': 'xianyang',
    'yanan': 'yanan', '延安': 'yanan',
    'yanbian': 'yanbian', '延边': 'yanbian',
    'yangzhou': 'yangzhou', '扬州': 'yangzhou',
    'yili': 'yili', 'ili': 'yili', '伊犁': 'yili',
    'yining': 'yining', '伊宁': 'yining',
    'yixian': 'yixian', '黟县': 'yixian',
    'zhangjiakou': 'zhangjiakou', '张家口': 'zhangjiakou',
    'zhangzhou': 'zhangzhou', '漳州': 'zhangzhou',
    'zhanjiang': 'zhanjiang', '湛江': 'zhanjiang',
    'zhengzhou': 'zhengzhou', '郑州': 'zhengzhou',
    'zhenjiang': 'zhenjiang', '镇江': 'zhenjiang',
    'changzhou': 'changzhou', '常州': 'changzhou',
    'nantong': 'nantong', '南通': 'nantong',
    # Wave-3 / Codex R7 & KB40 newly covered cities (23)
    'chizhou': 'chizhou', '池州': 'chizhou',
    'ezhou': 'ezhou', '鄂州': 'ezhou',
    'fenghuang': 'fenghuang', '凤凰': 'fenghuang',
    'ganzhou': 'ganzhou', '赣州': 'ganzhou',
    'hejing': 'hejing', '和静': 'hejing',
    'hulunbuir': 'hulunbuir', '呼伦贝尔': 'hulunbuir',
    'huzhou': 'huzhou', '湖州': 'huzhou',
    'jieyang': 'jieyang', '揭阳': 'jieyang',
    'jinhua': 'jinhua', '金华': 'jinhua',
    'langzhong': 'langzhong', '阆中': 'langzhong',
    'medog': 'medog', 'motuo': 'medog', '墨脱': 'medog',
    'nagqu': 'nagqu', 'naqu': 'nagqu', '那曲': 'nagqu',
    'shaoguan': 'shaoguan', '韶关': 'shaoguan',
    'shigatse': 'shigatse', 'rikaze': 'shigatse', 'xigaze': 'shigatse', '日喀则': 'shigatse',
    'tengchong': 'tengchong', '腾冲': 'tengchong',
    'weifang': 'weifang', '潍坊': 'weifang',
    'wuqia': 'wuqia', 'ulugqat': 'wuqia', '乌恰': 'wuqia',
    'wuyuan': 'wuyuan', '婺源': 'wuyuan',
    'xuzhou': 'xuzhou', '徐州': 'xuzhou',
    'yangjiang': 'yangjiang', '阳江': 'yangjiang',
    'yanji': 'yanji', '延吉': 'yanji',
    'zayu': 'zayu', 'chayu': 'zayu', '察隅': 'zayu',
    'zunyi': 'zunyi', '遵义': 'zunyi',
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
    'hubei': frozenset(('hubei', 'wuhan', 'ezhou')),
    '湖北': frozenset(('hubei', 'wuhan', 'ezhou')),
    'yangtze_delta': frozenset((
        'shanghai', 'hangzhou', 'suzhou', 'nanjing', 'wenzhou', 'zhoushan',
        'hefei', 'jiaxing', 'ningbo', 'shaoxing', 'tongxiang', 'wuzhen',
        'wuxi', 'yangzhou', 'zhenjiang', 'changzhou', 'nantong',
        'chizhou', 'huzhou', 'jinhua', 'xuzhou',
    )),
    '长三角': frozenset((
        'shanghai', 'hangzhou', 'suzhou', 'nanjing', 'wenzhou', 'zhoushan',
        'hefei', 'jiaxing', 'ningbo', 'shaoxing', 'tongxiang', 'wuzhen',
        'wuxi', 'yangzhou', 'zhenjiang', 'changzhou', 'nantong',
        'chizhou', 'huzhou', 'jinhua', 'xuzhou',
    )),
    'xinjiang': frozenset((
        'urumqi', 'kashgar', 'altay', 'burqin', 'fukang',
        'horgos', 'alashankou', 'yili', 'yining', 'turpan',
        'hejing', 'wuqia',
    )),
    '新疆': frozenset((
        'urumqi', 'kashgar', 'altay', 'burqin', 'fukang',
        'horgos', 'alashankou', 'yili', 'yining', 'turpan',
        'hejing', 'wuqia',
    )),
    'tibet': frozenset(('tibet', 'lhasa', 'shigatse', 'medog', 'nagqu', 'zayu')),
    '西藏': frozenset(('tibet', 'lhasa', 'shigatse', 'medog', 'nagqu', 'zayu')),
    'qinghai': frozenset(('xining', 'haixi', 'chaka')),
    '青海': frozenset(('xining', 'haixi', 'chaka')),
    'gansu': frozenset((
        'lanzhou', 'dunhuang', 'jiayuguan', 'zhangye', 'guazhou', 'tianshui', 'jiuquan',
    )),
    '甘肃': frozenset((
        'lanzhou', 'dunhuang', 'jiayuguan', 'zhangye', 'guazhou', 'tianshui', 'jiuquan',
    )),
}

_APOSTROPHE_IN_WORD_RE = re.compile(r"(?<=[a-z0-9])['’](?=[a-z0-9])")
_SPLIT_TOKEN_RE = re.compile(r'[\s,，、;；/|·]+')
_ASCII_TOKEN_RE = re.compile(r'[a-z0-9]+')
_CJK_RUN_RE = re.compile(r'[\u4e00-\u9fff]+')
_TAG_SPLIT_RE = re.compile(r'[._\-\s/]+')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class DomainKnowledgeError(ValueError):
    """Fail-closed error raised on invalid KB data, tampered index, or illegal query arguments."""


def _deep_freeze(value: Any) -> Any:
    """Recursively freeze dicts/lists so cached KB structures cannot be mutated in-process."""
    if isinstance(value, Mapping):
        return MappingProxyType({k: _deep_freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(_deep_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_deep_freeze(item) for item in value)
    return value


def _deep_thaw(value: Any) -> Any:
    """Recursively convert frozen structures into fresh JSON-serializable native dict/list copies."""
    if isinstance(value, Mapping):
        return {k: _deep_thaw(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_deep_thaw(item) for item in value]
    return value


@lru_cache(maxsize=1)
def _load_domainlib():
    lib_path = DEFAULT_DOMAINS_ROOT / 'domainlib.py'
    if not lib_path.is_file():
        raise DomainKnowledgeError(f'missing_domainlib:{lib_path}')
    spec = importlib.util.spec_from_file_location('g2c_knowledge_domainlib', lib_path)
    if spec is None or spec.loader is None:
        raise DomainKnowledgeError(f'unusable_domainlib:{lib_path}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _normalize_ascii_text(text: str) -> str:
    return _APOSTROPHE_IN_WORD_RE.sub('', text.casefold())


def _extract_ascii_tokens(text: str) -> frozenset[str]:
    return frozenset(_ASCII_TOKEN_RE.findall(_normalize_ascii_text(text)))


def _ascii_token_variants(token: str) -> tuple[str, ...]:
    """Return exact token plus safe singular/plural variants for length >= 4 English words."""
    variants = [token]
    if len(token) >= 4 and token.isalpha():
        if token.endswith('ies') and len(token) >= 5:
            variants.append(token[:-3] + 'y')
        elif token.endswith('y') and token[-2] not in 'aeiou':
            variants.append(token[:-1] + 'ies')
        if token.endswith('es') and len(token) >= 5:
            variants.append(token[:-2])
        if token.endswith('s') and not token.endswith('ss'):
            variants.append(token[:-1])
        else:
            variants.append(token + 's')
    return tuple(dict.fromkeys(variants))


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
    title_tokens: frozenset[str]
    summary_tokens: frozenset[str]
    meta_tokens: frozenset[str]
    body_tokens: frozenset[str]
    raw_entry: Mapping[str, Any]

    def to_public_dict(
        self,
        *,
        as_of: date,
        relevance_score: float | None = None,
    ) -> dict[str, Any]:
        payload = _deep_thaw(self.raw_entry)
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
    """Resolve `as_of` to an `Asia/Shanghai` calendar date; naive datetimes fail closed."""
    if as_of is None:
        return datetime.now(SHANGHAI_TZ).date()
    if isinstance(as_of, bool):
        raise DomainKnowledgeError('invalid_as_of:bool')
    if isinstance(as_of, datetime):
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise DomainKnowledgeError('invalid_as_of:timezone_aware_datetime_required')
        return as_of.astimezone(SHANGHAI_TZ).date()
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
        # Single-pass load & index verification eliminates double-read and TOCTOU window.
        index_doc, loaded_packs = domainlib.check_and_load_corpus(root_path, require_index=verify_index)
    except domainlib.DomainKnowledgeInvalid as exc:
        raise DomainKnowledgeError(str(exc)) from exc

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
            title_blob = _normalize_ascii_text(f"{entry['title_zh']} {entry['title_en']}")
            summary_blob = _normalize_ascii_text(f"{entry['summary_zh']} {entry['summary_en']}")
            meta_blob = _normalize_ascii_text(' '.join((
                eid,
                pack.domain_dir,
                pack.domain,
                entry['domain'],
                entry['subtopic'],
                *entry['cities'],
                *tags,
            )))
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
            body_blob = _normalize_ascii_text(' '.join(body_parts))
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
                title_tokens=_extract_ascii_tokens(title_blob),
                summary_tokens=_extract_ascii_tokens(summary_blob),
                meta_tokens=_extract_ascii_tokens(meta_blob),
                body_tokens=_extract_ascii_tokens(body_blob),
                raw_entry=_deep_freeze(entry),
            )
            indexed_entries.append(rec)
            entries_by_id[eid] = rec

    hasher = hashlib.sha256()
    for path_key in sorted(indexed_files):
        hasher.update(f'{path_key}:{indexed_files[path_key]}\n'.encode('utf-8'))
    if hasher.hexdigest() != index_doc['corpus_sha256']:
        raise DomainKnowledgeError('index_corpus_sha256_mismatch')

    frozen_index = _deep_freeze(index_doc)
    frozen_domains = frozen_index['domains']
    return DomainKnowledgeBase(
        root=root_path,
        corpus_sha256=index_doc['corpus_sha256'],
        index=frozen_index,
        domains=frozen_domains,
        entries=tuple(indexed_entries),
        entries_by_id=MappingProxyType(entries_by_id),
    )


def clear_domain_kb_cache() -> None:
    """Clear the read-only domain KB cache (useful in isolated tests)."""
    _load_domain_kb_cached.cache_clear()


def load_domain_kb(root: str | Path | None = None, *, verify_index: bool = True) -> DomainKnowledgeBase:
    """Load and cache the deeply frozen read-only domain knowledge base."""
    if not isinstance(verify_index, bool):
        raise DomainKnowledgeError('invalid_verify_index:bool_required')
    resolved = _resolve_root(root)
    return _load_domain_kb_cached(str(resolved), verify_index)


def list_domains(*, root: str | Path | None = None) -> list[dict[str, Any]]:
    """Return independent read-only metadata summaries for all ingested vertical domains."""
    kb = load_domain_kb(root=root)
    return [_deep_thaw(domain_info) for domain_info in kb.domains]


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


def _normalize_and_validate_domain(domain_filter: str, domainlib: Any) -> tuple[str, str]:
    clean = domain_filter.strip().casefold()
    as_dir = clean.replace('_', '-')
    as_code = domainlib.DOMAIN_DIR_TO_CODE.get(as_dir, clean.replace('-', '_'))
    if as_dir not in domainlib.DOMAIN_DIR_TO_CODE and as_code not in domainlib.ALLOWED_ENTRY_DOMAINS:
        raise DomainKnowledgeError(f'unknown_domain:{domain_filter!r}')
    return as_dir, as_code


def _match_domain(rec: IndexedEntry, as_dir: str, as_code: str) -> bool:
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


def _compile_query(query: str) -> tuple[str, re.Pattern[str] | None, tuple[str, ...], tuple[str, ...]]:
    """Compile bounded bilingual query terms (ASCII exact-word tokens + CJK runs/bigrams)."""
    normalized = re.sub(r'\s+', ' ', _normalize_ascii_text(query.strip()))
    if not normalized:
        return '', None, (), ()

    has_cjk = _CJK_RUN_RE.search(normalized) is not None
    phrase_pattern: re.Pattern[str] | None = None
    if not has_cjk and (' ' in normalized or '-' in normalized):
        phrase_pattern = re.compile(r'(?<![a-z0-9])' + re.escape(normalized) + r'(?![a-z0-9])')

    ascii_terms: list[str] = []
    seen_ascii: set[str] = set()
    cjk_terms: list[str] = []
    seen_cjk: set[str] = set()

    def _total_terms() -> int:
        return len(ascii_terms) + len(cjk_terms)

    segments = [seg for seg in _SPLIT_TOKEN_RE.split(normalized) if seg]
    for seg in segments:
        if _total_terms() >= MAX_QUERY_TERMS:
            break
        for tok in _ASCII_TOKEN_RE.findall(seg):
            if _total_terms() >= MAX_QUERY_TERMS:
                break
            if tok in _ENGLISH_STOP_WORDS:
                continue
            if len(tok) < 2 and not tok.isdigit():
                continue
            if tok not in seen_ascii:
                seen_ascii.add(tok)
                ascii_terms.append(tok)
        for cjk_run in _CJK_RUN_RE.findall(seg):
            if _total_terms() >= MAX_QUERY_TERMS:
                break
            if len(cjk_run) >= 2:
                if cjk_run not in seen_cjk:
                    seen_cjk.add(cjk_run)
                    cjk_terms.append(cjk_run)
                if len(cjk_run) > 2:
                    for i in range(len(cjk_run) - 1):
                        if _total_terms() >= MAX_QUERY_TERMS:
                            break
                        bigram = cjk_run[i : i + 2]
                        if bigram not in seen_cjk:
                            seen_cjk.add(bigram)
                            cjk_terms.append(bigram)
            elif len(segments) == 1 and cjk_run not in seen_cjk:
                seen_cjk.add(cjk_run)
                cjk_terms.append(cjk_run)

    return normalized, phrase_pattern, tuple(ascii_terms), tuple(cjk_terms)


def _score_query(
    rec: IndexedEntry,
    normalized_query: str,
    phrase_pattern: re.Pattern[str] | None,
    ascii_terms: tuple[str, ...],
    cjk_terms: tuple[str, ...],
) -> float:
    if not normalized_query or (not ascii_terms and not cjk_terms):
        return 0.0

    score = 0.0
    # Full phrase exact match (word-bounded for pure ASCII multi-word queries; direct for CJK).
    if phrase_pattern is not None:
        if phrase_pattern.search(rec.title_blob):
            score += 30.0
        if phrase_pattern.search(rec.meta_blob):
            score += 18.0
        if phrase_pattern.search(rec.summary_blob):
            score += 16.0
        if phrase_pattern.search(rec.body_blob):
            score += 8.0
    elif cjk_terms:
        if normalized_query in rec.title_blob:
            score += 30.0
        if normalized_query in rec.meta_blob:
            score += 18.0
        if normalized_query in rec.summary_blob:
            score += 16.0
        if normalized_query in rec.body_blob:
            score += 8.0

    matched_terms = 0
    total_terms = len(ascii_terms) + len(cjk_terms)

    for term in ascii_terms:
        variants = _ascii_token_variants(term)
        weight = 1.5 if len(term) >= 3 else 1.0
        hit = False
        if any(v in rec.title_tokens for v in variants):
            score += 7.0 * weight
            hit = True
        if any(v in rec.meta_tokens for v in variants):
            score += 4.5 * weight
            hit = True
        if any(v in rec.summary_tokens for v in variants):
            score += 4.0 * weight
            hit = True
        if any(v in rec.body_tokens for v in variants):
            score += 2.0 * weight
            hit = True
        if hit:
            matched_terms += 1

    for term in cjk_terms:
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

    if matched_terms == 0:
        return score
    coverage = matched_terms / total_terms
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
      - query: optional Chinese or English keywords (max 512 chars).
      - domain: optional validated domain directory slug (e.g. 'policies-and-safety') or domain
                code (e.g. 'policies_safety', 'events_cruise_gba', 'booking_rules'). Unknown
                domains fail closed with DomainKnowledgeError.
      - city: optional English slug, Chinese city name, or region alias (e.g. 'shanghai', '上海',
              'hong_kong', '香港', 'gba', 'nationwide').
      - tags: optional tag string or non-empty iterable of tag strings (exact normalized token AND
              match; Mapping/bytes/empty collections fail closed with DomainKnowledgeError).
      - evidence_level: optional strict filter ('official_fact' or 'community_experience').
                        Unknown or illegal values raise DomainKnowledgeError (fail-closed).
      - include_expired: when False, excludes entries with `as_of >= expires_on`.
      - as_of: optional reference date (`date`, timezone-aware `datetime`, or `YYYY-MM-DD`);
               defaults to Asia/Shanghai today. Naive `datetime` raises DomainKnowledgeError.
      - limit: maximum results to return (integer 1..3000, default 20).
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
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > MAX_LIMIT:
        raise DomainKnowledgeError(f'invalid_limit:{limit!r}; integer in 1..{MAX_LIMIT} required')
    if query is not None:
        if not isinstance(query, str):
            raise DomainKnowledgeError(f'invalid_query_type:{type(query).__name__}')
        if len(query) > MAX_QUERY_CHARS:
            raise DomainKnowledgeError(f'invalid_query:exceeds_max_length:{MAX_QUERY_CHARS}')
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
        elif isinstance(tags, (Mapping, bytes, bytearray, memoryview)):
            raise DomainKnowledgeError(f'invalid_tags_type:{type(tags).__name__}')
        elif isinstance(tags, Iterable):
            for item in tags:
                if not isinstance(item, str) or not item.strip():
                    raise DomainKnowledgeError(f'invalid_tag_item:{item!r}')
                norm = _normalize_tag(item)
                if not norm:
                    raise DomainKnowledgeError(f'invalid_tag_item:{item!r}')
                required_tags.append(norm)
            if not required_tags:
                raise DomainKnowledgeError('invalid_tags:non_empty_tags_required')
        else:
            raise DomainKnowledgeError(f'invalid_tags_type:{type(tags).__name__}')

    effective_as_of = _parse_as_of(as_of)
    domainlib = _load_domainlib()
    domain_pair: tuple[str, str] | None = None
    if domain is not None:
        domain_pair = _normalize_and_validate_domain(domain, domainlib)

    kb = load_domain_kb(root=root)

    query_clean = query.strip() if query is not None else ''
    compiled_query = _compile_query(query_clean) if query_clean else None
    scored: list[tuple[tuple[Any, ...], float, IndexedEntry]] = []

    for rec in kb.entries:
        if evidence_level is not None and rec.evidence_level != evidence_level:
            continue
        is_expired = effective_as_of >= rec.expires_on
        if not include_expired and is_expired:
            continue
        if domain_pair is not None and not _match_domain(rec, domain_pair[0], domain_pair[1]):
            continue
        city_bonus = 0.0
        if city is not None:
            matched_city, city_bonus = _match_city(rec, city, include_nationwide=include_nationwide)
            if not matched_city:
                continue
        if required_tags and not all(tag in rec.tags_set for tag in required_tags):
            continue

        is_official = rec.evidence_level == 'official_fact'
        tier_rank = _TIER_RANK.get(rec.source_tier, 0)
        conf_rank = _CONFIDENCE_RANK.get(rec.confidence, 0)

        if compiled_query is not None:
            rel_score = _score_query(rec, *compiled_query)
            if rel_score <= 0.0:
                continue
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
