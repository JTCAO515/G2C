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

import array
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
import hashlib
import importlib.util
import math
from pathlib import Path
import re
import sys
import threading
import time
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping
import unicodedata
from zoneinfo import ZoneInfo

from . import _multilingual_lexicon as mlex

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOMAINS_ROOT = REPO_ROOT / 'knowledge' / 'domains'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')

VALID_EVIDENCE_LEVELS: frozenset[str] = frozenset(('official_fact', 'community_experience'))
MAX_QUERY_CHARS = 512
MAX_QUERY_TERMS = 64
MAX_LIMIT = 8000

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
    # R17 / PR #3779 newly covered cities & counties (43)
    'bozhou': 'bozhou', '亳州': 'bozhou',
    'changshu': 'changshu', '常熟': 'changshu',
    'chuxiong': 'chuxiong', '楚雄': 'chuxiong',
    'dandong': 'dandong', '丹东': 'dandong',
    'dezhou': 'dezhou', '德州': 'dezhou',
    'enshi': 'enshi', '恩施': 'enshi',
    'hetian': 'hetian', 'hotan': 'hetian', '和田': 'hetian',
    'hezhou': 'hezhou', '贺州': 'hezhou',
    'huaian': 'huaian', "huai'an": 'huaian', 'huai-an': 'huaian', '淮安': 'huaian',
    'huaihua': 'huaihua', '怀化': 'huaihua',
    'jianshui': 'jianshui', '建水': 'jianshui',
    'jiujiang': 'jiujiang', '九江': 'jiujiang',
    'jixi': 'jixi', '绩溪': 'jixi', '鸡西': 'jixi',
    'kunshan': 'kunshan', '昆山': 'kunshan',
    'kuqa': 'kuqa', 'kucha': 'kuqa', 'kuche': 'kuqa', '库车': 'kuqa',
    'libo': 'libo', '荔波': 'libo',
    'linyi': 'linyi', '临沂': 'linyi',
    'lvliang': 'lvliang', 'luliang': 'lvliang', 'lüliang': 'lvliang', '吕梁': 'lvliang',
    'mangshi': 'mangshi', '芒市': 'mangshi',
    'mengzi': 'mengzi', '蒙自': 'mengzi',
    'moganshan': 'moganshan', '莫干山': 'moganshan',
    'mohe': 'mohe', '漠河': 'mohe',
    'nanchong': 'nanchong', '南充': 'nanchong',
    'nyingchi': 'nyingchi', 'linzhi': 'nyingchi', '林芝': 'nyingchi',
    'puer': 'puer', "pu'er": 'puer', 'pu-er': 'puer', '普洱': 'puer',
    'putian': 'putian', '莆田': 'putian',
    'rizhao': 'rizhao', '日照': 'rizhao',
    'shaoshan': 'shaoshan', '韶山': 'shaoshan',
    'shaxi': 'shaxi', '沙溪': 'shaxi',
    'shennongjia': 'shennongjia', '神农架': 'shennongjia',
    'shunde': 'shunde', '顺德': 'shunde',
    'taizhou_js': 'taizhou_js', 'taizhou': 'taizhou_js', '泰州': 'taizhou_js',
    'tongren': 'tongren', '铜仁': 'tongren',
    'tunxi': 'tunxi', '屯溪': 'tunxi',
    'wudangshan': 'wudangshan', 'wudang': 'wudangshan', '武当山': 'wudangshan',
    'wuhu': 'wuhu', '芜湖': 'wuhu',
    'wutaishan': 'wutaishan', 'wutai': 'wutaishan', '五台山': 'wutaishan',
    'xidi': 'xidi', '西递': 'xidi',
    'xuchang': 'xuchang', '许昌': 'xuchang',
    'yichang': 'yichang', '宜昌': 'yichang',
    'yuxi': 'yuxi', '玉溪': 'yuxi',
    'zhongwei': 'zhongwei', '中卫': 'zhongwei',
    'zibo': 'zibo', '淄博': 'zibo',
    'hong_kong': 'hongkong', 'hongkong': 'hongkong', 'hong kong': 'hongkong',
    'hk': 'hongkong', '香港': 'hongkong',
    'macau': 'macau', 'macao': 'macau', 'mo': 'macau', '澳门': 'macau', '澳門': 'macau',
    'nationwide': _NATIONWIDE_CANONICAL, 'national': _NATIONWIDE_CANONICAL,
    'china': _NATIONWIDE_CANONICAL, '全国': _NATIONWIDE_CANONICAL, '中国': _NATIONWIDE_CANONICAL,
}

_REGION_CITY_SETS: dict[str, frozenset[str]] = {
    'gba': frozenset((
        'hongkong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    'greater_bay_area': frozenset((
        'hongkong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    '大湾区': frozenset((
        'hongkong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
        'foshan', 'dongguan', 'zhongshan', 'huizhou', 'jiangmen', 'zhaoqing',
    )),
    '粤港澳大湾区': frozenset((
        'hongkong', 'macau', 'guangzhou', 'shenzhen', 'zhuhai',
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


_DOMAIN_KB_CACHE_MAX = 8
_DOMAIN_KB_CACHE_LOCK = threading.Lock()
_DOMAIN_KB_CACHE: OrderedDict[tuple[str, bool], DomainKnowledgeBase] = OrderedDict()
_DOMAIN_KB_INFLIGHT: dict[tuple[str, bool], '_InflightDomainKB'] = {}
_DOMAIN_KB_CACHE_GEN = 0


class _InflightDomainKB:
    """Single-flight coordination state for concurrent cold-start domain KB loads (RT-27)."""

    __slots__ = ('event', 'value', 'error')

    def __init__(self) -> None:
        self.event = threading.Event()
        self.value: DomainKnowledgeBase | None = None
        self.error: BaseException | None = None


def _build_domain_kb(resolved_root: str, verify_index: bool) -> DomainKnowledgeBase:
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
    lex = mlex.load_multilingual_lexicon()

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
            title_blob = mlex.fold_traditional_to_simplified(
                _normalize_ascii_text(f"{entry['title_zh']} {entry['title_en']}"),
                lex,
            )
            summary_blob = mlex.fold_traditional_to_simplified(
                _normalize_ascii_text(f"{entry['summary_zh']} {entry['summary_en']}"),
                lex,
            )
            meta_blob = mlex.fold_traditional_to_simplified(
                _normalize_ascii_text(' '.join((
                    eid,
                    pack.domain_dir,
                    pack.domain,
                    entry['domain'],
                    entry['subtopic'],
                    *entry['cities'],
                    *tags,
                ))),
                lex,
            )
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
            body_blob = mlex.fold_traditional_to_simplified(
                _normalize_ascii_text(' '.join(body_parts)),
                lex,
            )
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


def _load_domain_kb_cached(resolved_root: str, verify_index: bool) -> DomainKnowledgeBase:
    """Process-level single-flight cached loader (RT-27).

    Unlike functools.lru_cache (which releases its lock during body execution and lets N
    concurrent worker threads build N duplicate copies of the 4,698-entry corpus), this uses
    double-checked locking + per-key single-flight coordination so the corpus is built exactly
    once across concurrent cold-start threads. Exceptions wake all waiters and are never cached.
    """
    cache_key = (resolved_root, verify_index)
    with _DOMAIN_KB_CACHE_LOCK:
        cached = _DOMAIN_KB_CACHE.get(cache_key)
        if cached is not None:
            _DOMAIN_KB_CACHE.move_to_end(cache_key)
            return cached
        flight = _DOMAIN_KB_INFLIGHT.get(cache_key)
        if flight is None:
            flight = _InflightDomainKB()
            _DOMAIN_KB_INFLIGHT[cache_key] = flight
            gen = _DOMAIN_KB_CACHE_GEN
            leader = True
        else:
            leader = False

    if not leader:
        flight.event.wait()
        if flight.error is not None:
            raise flight.error
        assert flight.value is not None
        return flight.value

    try:
        built = _build_domain_kb(resolved_root, verify_index)
    except BaseException as exc:
        with _DOMAIN_KB_CACHE_LOCK:
            flight.error = exc
            if _DOMAIN_KB_INFLIGHT.get(cache_key) is flight:
                _DOMAIN_KB_INFLIGHT.pop(cache_key, None)
            flight.event.set()
        raise

    with _DOMAIN_KB_CACHE_LOCK:
        flight.value = built
        if _DOMAIN_KB_CACHE_GEN == gen:
            _DOMAIN_KB_CACHE[cache_key] = built
            _DOMAIN_KB_CACHE.move_to_end(cache_key)
            while len(_DOMAIN_KB_CACHE) > _DOMAIN_KB_CACHE_MAX:
                _DOMAIN_KB_CACHE.popitem(last=False)
        if _DOMAIN_KB_INFLIGHT.get(cache_key) is flight:
            _DOMAIN_KB_INFLIGHT.pop(cache_key, None)
        flight.event.set()
    return built


@dataclass(frozen=True)
class _CompactSearchIndex:
    """Memory-compact, immutable BM25F inverted index + CJK char bitmasks (< 10 MiB extra RSS)."""

    corpus_sha256: str
    num_entries: int
    all_mask: int
    official_mask: int
    ascii_pool: array.array
    ascii_spans: Mapping[str, int]
    stem_pool: array.array
    stem_spans: Mapping[str, int]
    title_len: array.array
    meta_len: array.array
    summary_len: array.array
    body_len: array.array
    avg_title_len: float
    avg_meta_len: float
    avg_summary_len: float
    avg_body_len: float
    cjk_char_masks: Mapping[str, int]
    cjk_tms_masks: Mapping[str, int]
    by_domain_mask: Mapping[str, int]
    by_city_mask: Mapping[str, int]
    title_meta_vocab: frozenset[str]
    city_keys: frozenset[str]
    pinyin_ko_rev: Mapping[str, tuple[str, ...]]
    pinyin_ru_rev: Mapping[str, tuple[str, ...]]
    entry_is_official: tuple[bool, ...]
    entry_tier_rank: tuple[int, ...]
    entry_conf_rank: tuple[int, ...]


_SEARCH_INDEX_CACHE_MAX = 8
_SEARCH_INDEX_LOCK = threading.Lock()
_SEARCH_INDEX_CACHE: dict[tuple[str, str], _CompactSearchIndex] = {}
_CACHE_CLEAR_HOOKS: list[Callable[[], None]] = []
_SPAN_LEN_BITS = 20
_SPAN_LEN_MASK = (1 << _SPAN_LEN_BITS) - 1


def _register_cache_clear_hook(hook: Callable[[], None]) -> None:
    """Register a downstream cache clear callback invoked by `clear_domain_kb_cache()`."""
    with _SEARCH_INDEX_LOCK:
        if hook not in _CACHE_CLEAR_HOOKS:
            _CACHE_CLEAR_HOOKS.append(hook)


def _iter_set_bits(mask: int) -> Iterable[int]:
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def _build_compact_search_index(kb: DomainKnowledgeBase) -> _CompactSearchIndex:
    n = len(kb.entries)
    n_bytes = (n + 7) // 8 if n else 1

    # Phase 1a: Exact DF counting using pre-computed `IndexedEntry` token sets (zero temp posting buffers).
    tok_counts: dict[str, int] = {}
    stem_counts: dict[str, int] = {}
    title_meta_vocab: set[str] = set()
    by_domain_ba: dict[str, bytearray] = {}
    by_city_ba: dict[str, bytearray] = {}
    official_ba = bytearray(n_bytes)
    is_official_list: list[bool] = []
    tier_rank_list: list[int] = []
    conf_rank_list: list[int] = []

    for idx, rec in enumerate(kb.entries):
        byte_idx = idx >> 3
        byte_bit = 1 << (idx & 7)
        is_off = rec.evidence_level == 'official_fact'
        if is_off:
            official_ba[byte_idx] |= byte_bit
        is_official_list.append(is_off)
        tier_rank_list.append(_TIER_RANK.get(rec.source_tier, 0))
        conf_rank_list.append(_CONFIDENCE_RANK.get(rec.confidence, 0))

        for dom_key in {rec.domain_dir, rec.pack_domain, rec.entry_domain}:
            if dom_key:
                ba = by_domain_ba.get(dom_key)
                if ba is None:
                    ba = bytearray(n_bytes)
                    by_domain_ba[dom_key] = ba
                ba[byte_idx] |= byte_bit
        for city_key in rec.cities_canonical:
            ba = by_city_ba.get(city_key)
            if ba is None:
                ba = bytearray(n_bytes)
                by_city_ba[city_key] = ba
            ba[byte_idx] |= byte_bit

        for tok in rec.title_tokens:
            if len(tok) >= 4 and tok.isalpha():
                title_meta_vocab.add(sys.intern(tok))
        for tok in rec.meta_tokens:
            if len(tok) >= 4 and tok.isalpha():
                title_meta_vocab.add(sys.intern(tok))
        for tok in rec.summary_tokens:
            if len(tok) >= 4 and tok.isalpha():
                title_meta_vocab.add(sys.intern(tok))

        all_toks = rec.title_tokens | rec.meta_tokens | rec.summary_tokens | rec.body_tokens
        doc_stems: set[str] = set()
        for tok in all_toks:
            itok = sys.intern(tok)
            tok_counts[itok] = tok_counts.get(itok, 0) + 1
            st = mlex.stem_english_token(itok)
            if st != itok:
                doc_stems.add(sys.intern(st))
        for st in doc_stems:
            stem_counts[st] = stem_counts.get(st, 0) + 1

    by_domain_mask = {k: int.from_bytes(by_domain_ba.pop(k), 'little') for k in list(by_domain_ba.keys())}
    by_city_mask = {k: int.from_bytes(by_city_ba.pop(k), 'little') for k in list(by_city_ba.keys())}
    official_mask = int.from_bytes(official_ba, 'little')
    del by_domain_ba, by_city_ba, official_ba

    # Allocate exact-sized contiguous posting pools ONCE with zero geometric over-allocation.
    ascii_spans: dict[str, int] = {}
    tok_write: dict[str, int] = {}
    offset = 0
    for tok, cnt in tok_counts.items():
        tok_write[tok] = offset
        ascii_spans[tok] = (offset << _SPAN_LEN_BITS) | cnt
        offset += cnt
    ascii_pool = array.array('I', [0]) * offset
    del tok_counts

    stem_spans: dict[str, int] = {}
    stem_write: dict[str, int] = {}
    soffset = 0
    for st, cnt in stem_counts.items():
        stem_write[st] = soffset
        stem_spans[st] = (soffset << _SPAN_LEN_BITS) | cnt
        soffset += cnt
    stem_pool = array.array('I', [0]) * soffset
    del stem_counts

    # Phase 1b: Direct in-place scatter into `ascii_pool` and `stem_pool`.
    title_len = array.array('H', [0] * n)
    meta_len = array.array('H', [0] * n)
    summary_len = array.array('H', [0] * n)
    body_len = array.array('H', [0] * n)

    for idx, rec in enumerate(kb.entries):
        t_toks = _ASCII_TOKEN_RE.findall(rec.title_blob)
        m_toks = _ASCII_TOKEN_RE.findall(rec.meta_blob)
        s_toks = _ASCII_TOKEN_RE.findall(rec.summary_blob)
        b_toks = _ASCII_TOKEN_RE.findall(rec.body_blob)
        title_len[idx] = min(65535, len(t_toks))
        meta_len[idx] = min(65535, len(m_toks))
        summary_len[idx] = min(65535, len(s_toks))
        body_len[idx] = min(65535, len(b_toks))

        tf_t = Counter(t_toks)
        tf_m = Counter(m_toks)
        tf_s = Counter(s_toks)
        tf_b = Counter(b_toks)

        all_toks = rec.title_tokens | rec.meta_tokens | rec.summary_tokens | rec.body_tokens
        stem_best: dict[str, list[int]] = {}
        doc_shift = idx << 8
        for tok in all_toks:
            tt = min(3, tf_t.get(tok, 0))
            tm = min(3, tf_m.get(tok, 0))
            ts = min(3, tf_s.get(tok, 0))
            tb = min(3, tf_b.get(tok, 0))
            pos = tok_write[tok]
            ascii_pool[pos] = doc_shift | (tt << 6) | (tm << 4) | (ts << 2) | tb
            tok_write[tok] = pos + 1

            st = mlex.stem_english_token(tok)
            if st != tok:
                cur = stem_best.get(st)
                if cur is None:
                    stem_best[st] = [tt, tm, ts, tb]
                else:
                    if tt > cur[0]:
                        cur[0] = tt
                    if tm > cur[1]:
                        cur[1] = tm
                    if ts > cur[2]:
                        cur[2] = ts
                    if tb > cur[3]:
                        cur[3] = tb

        for st, (tt, tm, ts, tb) in stem_best.items():
            spos = stem_write[st]
            stem_pool[spos] = doc_shift | (tt << 6) | (tm << 4) | (ts << 2) | tb
            stem_write[st] = spos + 1
    del tok_write, stem_write

    # Phase 2: CJK character bitmasks (built after Phase 1 temporaries are released).
    # Only high-frequency CJK chars (bit_count > 450) allocate a title/meta/summary bitmask.
    cjk_char_ba: dict[str, bytearray] = {}
    for idx, rec in enumerate(kb.entries):
        byte_idx = idx >> 3
        byte_bit = 1 << (idx & 7)
        all_chars: set[str] = set()
        for blob in (rec.title_blob, rec.meta_blob, rec.summary_blob, rec.body_blob):
            for run in _CJK_RUN_RE.findall(blob):
                all_chars.update(run)
        for ch in all_chars:
            ba = cjk_char_ba.get(ch)
            if ba is None:
                ba = bytearray(n_bytes)
                cjk_char_ba[ch] = ba
            ba[byte_idx] |= byte_bit

    cjk_char_masks: dict[str, int] = {}
    high_freq_cjk: set[str] = set()
    for ch in list(cjk_char_ba.keys()):
        m = int.from_bytes(cjk_char_ba.pop(ch), 'little')
        cjk_char_masks[ch] = m
        if m.bit_count() > 450:
            high_freq_cjk.add(ch)
    del cjk_char_ba

    cjk_tms_ba: dict[str, bytearray] = {ch: bytearray(n_bytes) for ch in high_freq_cjk}
    if high_freq_cjk:
        for idx, rec in enumerate(kb.entries):
            byte_idx = idx >> 3
            byte_bit = 1 << (idx & 7)
            seen_hf: set[str] = set()
            for blob in (rec.title_blob, rec.meta_blob, rec.summary_blob):
                for run in _CJK_RUN_RE.findall(blob):
                    for ch in run:
                        if ch in high_freq_cjk and ch not in seen_hf:
                            seen_hf.add(ch)
                            cjk_tms_ba[ch][byte_idx] |= byte_bit
    cjk_tms_masks = {ch: int.from_bytes(cjk_tms_ba.pop(ch), 'little') for ch in list(cjk_tms_ba.keys())}
    del cjk_tms_ba, high_freq_cjk

    avg_t = (sum(title_len) / n) if n else 1.0
    avg_m = (sum(meta_len) / n) if n else 1.0
    avg_s = (sum(summary_len) / n) if n else 1.0
    avg_b = (sum(body_len) / n) if n else 1.0
    frozen_tm_vocab = frozenset(title_meta_vocab)
    del title_meta_vocab
    pinyin_ko_rev, pinyin_ru_rev = mlex.build_corpus_phonetic_tables(frozen_tm_vocab)

    return _CompactSearchIndex(
        corpus_sha256=kb.corpus_sha256,
        num_entries=n,
        all_mask=(1 << n) - 1,
        official_mask=official_mask,
        ascii_pool=ascii_pool,
        ascii_spans=MappingProxyType(ascii_spans),
        stem_pool=stem_pool,
        stem_spans=MappingProxyType(stem_spans),
        title_len=title_len,
        meta_len=meta_len,
        summary_len=summary_len,
        body_len=body_len,
        avg_title_len=avg_t or 1.0,
        avg_meta_len=avg_m or 1.0,
        avg_summary_len=avg_s or 1.0,
        avg_body_len=avg_b or 1.0,
        cjk_char_masks=MappingProxyType(cjk_char_masks),
        cjk_tms_masks=MappingProxyType(cjk_tms_masks),
        by_domain_mask=MappingProxyType(by_domain_mask),
        by_city_mask=MappingProxyType(by_city_mask),
        title_meta_vocab=frozen_tm_vocab,
        city_keys=frozenset(by_city_mask.keys()),
        pinyin_ko_rev=pinyin_ko_rev,
        pinyin_ru_rev=pinyin_ru_rev,
        entry_is_official=tuple(is_official_list),
        entry_tier_rank=tuple(tier_rank_list),
        entry_conf_rank=tuple(conf_rank_list),
    )


def _get_search_index(kb: DomainKnowledgeBase) -> _CompactSearchIndex:
    cache_key = (str(kb.root), kb.corpus_sha256)
    cached = _SEARCH_INDEX_CACHE.get(cache_key)
    if cached is not None:
        return cached
    with _SEARCH_INDEX_LOCK:
        cached = _SEARCH_INDEX_CACHE.get(cache_key)
        if cached is not None:
            return cached
        built = _build_compact_search_index(kb)
        if len(_SEARCH_INDEX_CACHE) >= _SEARCH_INDEX_CACHE_MAX:
            oldest = next(iter(_SEARCH_INDEX_CACHE))
            _SEARCH_INDEX_CACHE.pop(oldest, None)
        _SEARCH_INDEX_CACHE[cache_key] = built
        return built


def clear_domain_kb_cache() -> None:
    """Clear the read-only domain KB, search index, and registered downstream caches."""
    global _DOMAIN_KB_CACHE_GEN
    with _DOMAIN_KB_CACHE_LOCK:
        _DOMAIN_KB_CACHE_GEN += 1
        _DOMAIN_KB_CACHE.clear()
    with _SEARCH_INDEX_LOCK:
        _SEARCH_INDEX_CACHE.clear()
        hooks = tuple(_CACHE_CLEAR_HOOKS)
    for hook in hooks:
        hook()


def load_domain_kb(root: str | Path | None = None, *, verify_index: bool = True) -> DomainKnowledgeBase:
    """Load and cache the deeply frozen read-only domain knowledge base."""
    if not isinstance(verify_index, bool):
        raise DomainKnowledgeError('invalid_verify_index:bool_required')
    resolved = _resolve_root(root)
    return _load_domain_kb_cached(str(resolved), verify_index)


def warmup_domain_kb(
    root: str | Path | None = None,
    *,
    verify_index: bool = True,
    build_search_index: bool = True,
) -> dict[str, Any]:
    """Pre-warm the single-flight domain KB and compact search index before worker traffic arrives (RT-27).

    Returns lightweight non-PII observability metrics (entry count, domain count, corpus digest prefix,
    and elapsed milliseconds).
    """
    started = time.monotonic()
    kb = load_domain_kb(root=root, verify_index=verify_index)
    if build_search_index:
        _get_search_index(kb)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return {
        'entries': len(kb.entries),
        'domains': len(kb.domains),
        'corpus_sha16': kb.corpus_sha256[:16],
        'elapsed_ms': elapsed_ms,
    }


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


def _expand_city_filter(city_filter: str) -> frozenset[str]:
    """Expand a single city, region key, or comma-separated multi-city filter to canonical city slugs."""
    raw = re.sub(r'\s+', ' ', city_filter.strip()).casefold()
    if ',' in raw:
        expanded: set[str] = set()
        for part in raw.split(','):
            token = part.strip()
            if not token:
                continue
            token_region = token.replace('-', '_').replace(' ', '_')
            if token in _REGION_CITY_SETS:
                expanded.update(_REGION_CITY_SETS[token])
            elif token_region in _REGION_CITY_SETS:
                expanded.update(_REGION_CITY_SETS[token_region])
            else:
                expanded.add(_normalize_city_key(token))
        return frozenset(expanded)
    region_key = raw.replace('-', '_').replace(' ', '_')
    if raw in _REGION_CITY_SETS:
        return _REGION_CITY_SETS[raw]
    if region_key in _REGION_CITY_SETS:
        return _REGION_CITY_SETS[region_key]
    return frozenset((_normalize_city_key(raw),))


def _match_city(
    rec: IndexedEntry,
    city_filter: str,
    *,
    include_nationwide: bool,
) -> tuple[bool, float]:
    target_cities = _expand_city_filter(city_filter)
    if rec.cities_canonical & target_cities:
        return True, 2.0
    if include_nationwide and _NATIONWIDE_CANONICAL in rec.cities_canonical:
        return True, 0.5
    return False, 0.0


def _resolve_city_masks(
    sidx: _CompactSearchIndex,
    city_filter: str,
) -> tuple[int, int]:
    target_cities = _expand_city_filter(city_filter)
    exact_mask = 0
    for c in target_cities:
        exact_mask |= sidx.by_city_mask.get(c, 0)
    nw_mask = sidx.by_city_mask.get(_NATIONWIDE_CANONICAL, 0)
    return exact_mask, nw_mask


def _prepare_bm25_query(
    query: str,
    sidx: _CompactSearchIndex,
) -> tuple[
    str,
    tuple[tuple[str, float], ...],
    tuple[tuple[str, float], ...],
    tuple[str, ...],
    re.Pattern[str] | None,
    str | None,
]:
    """Classify language and prepare weighted BM25F English/CJK terms + soft city signals."""
    query = unicodedata.normalize('NFC', query)
    lex = mlex.load_multilingual_lexicon()
    lang = mlex.detect_query_language(query, lex)
    ascii_spans = sidx.ascii_spans

    def _df(tok: str) -> int:
        span = ascii_spans.get(tok)
        return (span & _SPAN_LEN_MASK) if span is not None else 0

    # Short foreign Latin phrases without stopwords (e.g. "Cité interdite", "Ciudad Prohibida")
    # fall back cleanly to de/fr/es dictionary lookup ONLY when raw tokens mostly miss KB vocab.
    if lang == 'en':
        q_low = mlex.norm_surface(query)
        latin_words = [
            w for w in mlex._LATIN_WORD_RE.findall(q_low)
            if w not in _ENGLISH_STOP_WORDS and len(w) >= 2
        ]
        norm_ascii = re.sub(r'\s+', ' ', _normalize_ascii_text(query.strip()))
        raw_all = _ASCII_TOKEN_RE.findall(norm_ascii)
        non_core_stop = [
            t for t in raw_all
            if t not in _ENGLISH_STOP_WORDS and (len(t) >= 2 or t.isdigit())
        ]
        if not non_core_stop and not latin_words:
            return 'en', (), (), (), None, None

        probe_words = latin_words if latin_words else non_core_stop
        known_hits = sum(
            1 for w in probe_words
            if w.isascii() and (_df(w) > 0 or _df(mlex.stem_english_token(w)) > 0)
        )
        if known_hits == 0 or (len(probe_words) >= 2 and known_hits * 2 < len(probe_words)):
            q_toks = mlex._normalize_phrase_tokens(q_low)
            q_spaced = ' ' + ' '.join(q_toks) + ' ' if q_toks else ''
            q_spaced_folded = mlex.fold_latin_accents(q_spaced)
            probe_toks = [t for t in q_toks if len(t) >= 3]
            best_lg = 'en'
            best_score = 0
            for cand_lg in ('fr', 'de', 'es'):
                ex_m = lex.exact_map[cand_lg]
                ph_m = lex.phrase_by_first[cand_lg]
                hits_lg = 0
                for pt in probe_toks:
                    if pt in ex_m or (cand_lg in ('fr', 'es') and mlex.fold_latin_accents(pt) in ex_m):
                        hits_lg += 1
                    elif pt in ph_m and any(
                        f' {phr}' in q_spaced or (cand_lg in ('fr', 'es') and f' {phr}' in q_spaced_folded)
                        for phr, _ in ph_m[pt]
                    ):
                        hits_lg += 2
                if hits_lg > best_score:
                    best_score = hits_lg
                    best_lg = cand_lg
            if best_score >= 1:
                lang = best_lg

    if lang == 'en':
        norm = re.sub(r'\s+', ' ', _normalize_ascii_text(query.strip()))
        raw_toks = list(dict.fromkeys(
            t for t in _ASCII_TOKEN_RE.findall(norm)
            if t not in lex.stop_en and (len(t) >= 2 or t.isdigit())
        ))
        if not raw_toks:
            # Fall back to the tighter core stopword list so explicit searches for words like "next" still work,
            # while pure stopword queries ('an', 'the of and in') strictly return [].
            raw_toks = list(dict.fromkeys(
                t for t in _ASCII_TOKEN_RE.findall(norm)
                if t not in _ENGLISH_STOP_WORDS and (len(t) >= 2 or t.isdigit())
            ))
        if not raw_toks:
            return 'en', (), (), (), None, None
        toks = raw_toks[:MAX_QUERY_TERMS]
        en_terms = tuple(
            (t, 0.25 if t in mlex._CALENDAR_YEAR_TOKENS else 1.0)
            for t in toks
        )
        phrase_pat: re.Pattern[str] | None = None
        if 2 <= len(toks) <= 6 and (' ' in norm or '-' in norm):
            phrase_pat = re.compile(r'(?<![a-z0-9])' + re.escape(norm) + r'(?![a-z0-9])')
        return 'en', en_terms, (), (), phrase_pat, None

    if lang in ('zh', 'zh-Hant'):
        q_work = query
        if lang == 'zh-Hant':
            q_work = mlex.fold_traditional_to_simplified(query, lex)
            regional_extras: list[str] = []
            for src, dst in lex.zh_hant_regional:
                if src in query or src in q_work:
                    regional_extras.append(dst)
            if regional_extras:
                q_work = q_work + ' ' + ' '.join(regional_extras)

        norm = re.sub(r'\s+', ' ', _normalize_ascii_text(q_work.strip()))
        en_raw = list(dict.fromkeys(
            t for t in _ASCII_TOKEN_RE.findall(norm)
            if t not in lex.stop_en and (len(t) >= 2 or t.isdigit())
        ))[:24]
        en_terms = tuple(
            (
                t,
                0.20 if t in mlex._CALENDAR_YEAR_TOKENS
                else (0.35 if t.isdigit() and len(t) <= 2 and t not in mlex._DOMAIN_NUMERIC_CODES else 1.0),
            )
            for t in en_raw
        )

        cjk_masks = sidx.cjk_char_masks
        cands_z: list[tuple[int, str]] = []
        fallback_z: list[tuple[int, str]] = []
        seen_z: set[str] = set()
        for run in _CJK_RUN_RE.findall(norm):
            if len(run) >= 2:
                if run not in seen_z:
                    seen_z.add(run)
                    m = -1
                    for ch in run:
                        m = cjk_masks.get(ch, 0) if m == -1 else (m & cjk_masks.get(ch, 0))
                        if not m:
                            break
                    if m:
                        target_lst = fallback_z if run in mlex.ZH_STOP_BIGRAMS else cands_z
                        target_lst.append((m.bit_count(), run))
                if len(run) > 2:
                    for i in range(len(run) - 1):
                        bg = run[i : i + 2]
                        if bg not in seen_z:
                            seen_z.add(bg)
                            m = cjk_masks.get(bg[0], 0) & cjk_masks.get(bg[1], 0)
                            if m:
                                target_lst = fallback_z if bg in mlex.ZH_STOP_BIGRAMS else cands_z
                                target_lst.append((m.bit_count(), bg))
            elif len(norm) == 1 and run not in seen_z:
                seen_z.add(run)
                m = cjk_masks.get(run, 0)
                if m:
                    cands_z.append((m.bit_count(), run))

        chosen_z = cands_z if cands_z else fallback_z
        chosen_z.sort(key=lambda item: (item[0], -len(item[1])))
        zh_terms = tuple((term, 1.0) for _, term in chosen_z[:MAX_QUERY_TERMS])
        zh_phrase = norm if (zh_terms and len(norm) <= 24) else None
        return lang, en_terms, zh_terms, (), None, zh_phrase

    # Foreign languages: ko, ru, ja, de, fr, es
    exp = mlex.expand_foreign_query(
        query,
        lang,
        kb_df_fn=_df,
        kb_title_meta_vocab=sidx.title_meta_vocab,
        city_keys=sidx.city_keys,
        pinyin_ko_rev=sidx.pinyin_ko_rev,
        pinyin_ru_rev=sidx.pinyin_ru_rev,
        normalize_ascii_fn=_normalize_ascii_text,
        lex=lex,
    )
    return lang, exp.en_terms, exp.zh_terms, exp.detected_cities, None, None


def _score_bm25f_query(
    kb: DomainKnowledgeBase,
    sidx: _CompactSearchIndex,
    *,
    en_terms: tuple[tuple[str, float], ...],
    zh_terms: tuple[tuple[str, float], ...],
    scope_mask: int,
    phrase_pattern: re.Pattern[str] | None = None,
    zh_phrase: str | None = None,
    soft_city_slugs: tuple[str, ...] = (),
    as_of: date | None = None,
    include_expired: bool = True,
    k1: float = 1.2,
) -> dict[int, float]:
    """Compute BM25F relevance scores over the compact inverted index restricted to `scope_mask`."""
    if scope_mask == 0 or (not en_terms and not zh_terms):
        return {}

    n = sidx.num_entries
    ascii_pool = sidx.ascii_pool
    ascii_spans = sidx.ascii_spans
    stem_pool = sidx.stem_pool
    stem_spans = sidx.stem_spans
    ascii_mv = memoryview(ascii_pool)
    stem_mv = memoryview(stem_pool)
    title_len = sidx.title_len
    meta_len = sidx.meta_len
    sum_len = sidx.summary_len
    body_len = sidx.body_len
    avg_t = sidx.avg_title_len
    avg_m = sidx.avg_meta_len
    avg_s = sidx.avg_summary_len
    avg_b = sidx.avg_body_len
    entries = kb.entries
    is_full_scope = scope_mask == sidx.all_mask

    scores: dict[int, float] = {}
    matched_counts: dict[int, int] = {}
    total_terms = len(en_terms) + len(zh_terms)

    for term, qw in en_terms:
        variants = _ascii_token_variants(term)
        merged_docs: dict[int, tuple[int, int, int, int, float]] = {}
        exact_df_docs: set[int] = set()

        for v in variants:
            span = ascii_spans.get(v)
            if span is None:
                continue
            off = span >> _SPAN_LEN_BITS
            end = off + (span & _SPAN_LEN_MASK)
            for packed in ascii_mv[off:end]:
                doc = packed >> 8
                exact_df_docs.add(doc)
                if not is_full_scope and not ((scope_mask >> doc) & 1):
                    continue
                tt = (packed >> 6) & 3
                tm = (packed >> 4) & 3
                ts = (packed >> 2) & 3
                tb = packed & 3
                prev = merged_docs.get(doc)
                if prev is None:
                    merged_docs[doc] = (tt, tm, ts, tb, 1.0)
                else:
                    merged_docs[doc] = (
                        tt if tt > prev[0] else prev[0],
                        tm if tm > prev[1] else prev[1],
                        ts if ts > prev[2] else prev[2],
                        tb if tb > prev[3] else prev[3],
                        1.0,
                    )

        # Conservative inflectional stem fallback ONLY for length >= 5 alpha tokens
        # (short tokens like 'bus' never stem-match 'business').
        if len(term) >= 5 and term.isalpha():
            st = mlex.stem_english_token(term)
            for mv_src, span in ((stem_mv, stem_spans.get(st)), (ascii_mv, ascii_spans.get(st))):
                if span is None:
                    continue
                off = span >> _SPAN_LEN_BITS
                end = off + (span & _SPAN_LEN_MASK)
                for packed in mv_src[off:end]:
                    doc = packed >> 8
                    exact_df_docs.add(doc)
                    if doc in merged_docs:
                        continue
                    if not is_full_scope and not ((scope_mask >> doc) & 1):
                        continue
                    tt = (packed >> 6) & 3
                    tm = (packed >> 4) & 3
                    ts = (packed >> 2) & 3
                    tb = packed & 3
                    merged_docs[doc] = (tt, tm, ts, tb, 0.78)

        df = len(exact_df_docs)
        if df == 0 or not merged_docs:
            continue
        idf = math.log((n - df + 0.5) / (df + 0.5) + 1.0) * qw
        for doc, (tt, tm, ts, tb, mult) in merged_docs.items():
            pseudo_tf = (
                (4.0 * tt / (0.5 + 0.5 * title_len[doc] / avg_t) if tt else 0.0)
                + (2.5 * tm / (0.6 + 0.4 * meta_len[doc] / avg_m) if tm else 0.0)
                + (2.0 * ts / (0.4 + 0.6 * sum_len[doc] / avg_s) if ts else 0.0)
                + (1.0 * tb / (0.25 + 0.75 * body_len[doc] / avg_b) if tb else 0.0)
            )
            if pseudo_tf > 0.0:
                scores[doc] = scores.get(doc, 0.0) + idf * mult * (pseudo_tf * (k1 + 1.0)) / (pseudo_tf + k1)
                if phrase_pattern is not None or zh_phrase is not None:
                    matched_counts[doc] = matched_counts.get(doc, 0) + 1

    cjk_masks = sidx.cjk_char_masks
    cjk_tms_masks = sidx.cjk_tms_masks
    for term, qw in zh_terms:
        mask = -1
        for ch in term:
            m = cjk_masks.get(ch, 0)
            mask = m if mask == -1 else (mask & m)
            if not mask:
                break
        if not mask:
            continue
        raw_bc = mask.bit_count()
        scoped_mask = mask if is_full_scope else (mask & scope_mask)
        if not scoped_mask:
            continue
        use_tms_only = scoped_mask.bit_count() > 450
        if use_tms_only:
            tm_mask = -1
            for ch in term:
                m = cjk_tms_masks.get(ch, 0)
                tm_mask = m if tm_mask == -1 else (tm_mask & m)
                if not tm_mask:
                    break
            scan_mask = tm_mask if is_full_scope else (tm_mask & scope_mask)
        else:
            scan_mask = scoped_mask
        if not scan_mask:
            continue

        hits: list[tuple[int, float]] = []
        tlen_w = 1.4 if len(term) >= 3 else 1.0
        for doc in _iter_set_bits(scan_mask):
            rec = entries[doc]
            tf = 0.0
            if term in rec.title_blob:
                tf += 4.0
            if term in rec.meta_blob:
                tf += 2.5
            if term in rec.summary_blob:
                tf += 2.0
            if not use_tms_only and term in rec.body_blob:
                tf += 1.0
            if tf > 0.0:
                hits.append((doc, tf))

        df = len(hits)
        if df == 0:
            continue
        eff_df = max(df, raw_bc // 2) if use_tms_only else (df if is_full_scope else max(df, min(raw_bc, n)))
        idf = math.log((n - eff_df + 0.5) / (eff_df + 0.5) + 1.0) * tlen_w * qw
        for doc, tf in hits:
            scores[doc] = scores.get(doc, 0.0) + idf * (tf * (k1 + 1.0)) / (tf + k1)
            if phrase_pattern is not None or zh_phrase is not None:
                matched_counts[doc] = matched_counts.get(doc, 0) + 1

    if not scores:
        return {}

    # Filter expired (when requested) and apply exact phrase bonus on top matches.
    if not include_expired and as_of is not None:
        scores = {doc: sc for doc, sc in scores.items() if as_of < entries[doc].expires_on}
        if not scores:
            return {}

    if phrase_pattern is not None:
        for doc in list(scores.keys()):
            if matched_counts.get(doc, 0) == total_terms:
                rec = entries[doc]
                bonus = 0.0
                if phrase_pattern.search(rec.title_blob):
                    bonus += 4.5
                if phrase_pattern.search(rec.meta_blob):
                    bonus += 2.5
                if phrase_pattern.search(rec.summary_blob):
                    bonus += 2.0
                if phrase_pattern.search(rec.body_blob):
                    bonus += 1.0
                if bonus > 0.0:
                    scores[doc] += bonus
    elif zh_phrase is not None:
        for doc in list(scores.keys()):
            if matched_counts.get(doc, 0) >= max(1, total_terms // 2):
                rec = entries[doc]
                bonus = 0.0
                if zh_phrase in rec.title_blob:
                    bonus += 4.5
                if zh_phrase in rec.meta_blob:
                    bonus += 2.5
                if zh_phrase in rec.summary_blob:
                    bonus += 2.0
                if zh_phrase in rec.body_blob:
                    bonus += 1.0
                if bonus > 0.0:
                    scores[doc] += bonus

    # Gentle single-city soft boost for multilingual queries (never excludes nationwide entries).
    if len(soft_city_slugs) == 1:
        cm = sidx.by_city_mask.get(soft_city_slugs[0], 0)
        if cm:
            for doc in list(scores.keys()):
                if (cm >> doc) & 1:
                    scores[doc] *= 1.08

    return scores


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
      - query: optional multilingual keywords across zh, zh-Hant, en, ko, ru, ja, de, fr, es
               (max 512 chars).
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
      - limit: maximum results to return (integer 1..8000, default 20).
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
    sidx = _get_search_index(kb)

    scope_mask = sidx.all_mask
    if evidence_level == 'official_fact':
        scope_mask &= sidx.official_mask
    elif evidence_level == 'community_experience':
        scope_mask &= (sidx.all_mask ^ sidx.official_mask)

    if domain_pair is not None:
        dom_mask = (
            sidx.by_domain_mask.get(domain_pair[0], 0)
            | sidx.by_domain_mask.get(domain_pair[1], 0)
        )
        scope_mask &= dom_mask

    city_exact_mask = 0
    city_nw_mask = 0
    if city is not None:
        city_exact_mask, city_nw_mask = _resolve_city_masks(sidx, city)
        city_allowed = (city_exact_mask | city_nw_mask) if include_nationwide else city_exact_mask
        scope_mask &= city_allowed

    entries = kb.entries
    if required_tags and scope_mask:
        req_set = frozenset(required_tags)
        filtered_mask = 0
        for doc in _iter_set_bits(scope_mask):
            if req_set.issubset(entries[doc].tags_set):
                filtered_mask |= (1 << doc)
        scope_mask = filtered_mask

    if scope_mask == 0:
        return []

    query_clean = query.strip() if query is not None else ''
    scored: list[tuple[tuple[Any, ...], float, IndexedEntry]] = []

    if query_clean:
        _, en_terms, zh_terms, soft_cities, phrase_pat, zh_phrase = _prepare_bm25_query(query_clean, sidx)
        rel_scores = _score_bm25f_query(
            kb,
            sidx,
            en_terms=en_terms,
            zh_terms=zh_terms,
            scope_mask=scope_mask,
            phrase_pattern=phrase_pat,
            zh_phrase=zh_phrase,
            soft_city_slugs=() if city is not None else soft_cities,
            as_of=effective_as_of,
            include_expired=include_expired,
        )
        for doc, rel_score in rel_scores.items():
            rec = entries[doc]
            is_official = sidx.entry_is_official[doc]
            tier_rank = sidx.entry_tier_rank[doc]
            conf_rank = sidx.entry_conf_rank[doc]
            is_expired = effective_as_of >= rec.expires_on
            city_bonus = 0.0
            if city is not None:
                city_bonus = 2.0 if ((city_exact_mask >> doc) & 1) else 0.5
            authority_bonus = (0.6 if is_official else 0.0) + (tier_rank * 0.1)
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
        for doc in _iter_set_bits(scope_mask):
            rec = entries[doc]
            is_expired = effective_as_of >= rec.expires_on
            if not include_expired and is_expired:
                continue
            is_official = sidx.entry_is_official[doc]
            tier_rank = sidx.entry_tier_rank[doc]
            conf_rank = sidx.entry_conf_rank[doc]
            city_bonus = 0.0
            if city is not None:
                city_bonus = 2.0 if ((city_exact_mask >> doc) & 1) else 0.5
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
