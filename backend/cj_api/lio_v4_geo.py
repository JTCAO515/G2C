"""G2C v4 (Build 109) Output-Level Canonical Geo-ID Projection & Official-Exclusive Neutrality Gate.

Implements spec §2.1, §2.2, and §8 (#01, #03, #21, #24, #27):
- **Zero string-blacklist cross-city guards**: Every sightseeing, dining, lodging, and hub node is
  projected onto a canonical entity carrying `(canonical_id, city_key, adcode, admin_parent_chain,
  geo_version, leg_no)` resolved from `CanonicalGeoRegistry`.
- **Two-tier canonical registry**:
  - Tier 1: All 100 curated city packs (98 GB/T 2260 prefectures) loaded from `knowledge/places/*.v1.json`
    plus bounding-box cross-checks from `knowledge/places/city-boxes.amap.json`.
  - Tier 2: Dynamic per-turn Amap POI canonical whitelist derived strictly from verified 6-digit
    PRC GB/T 2260 `adcode` + finite coordinates inside China bounds and city bounding boxes (with
    anti-collision cross-checks against other cities' core urban bboxes when unboxed).
- **Administrative parent-chain ownership validation (`validate_plan_projection`)**:
  - Single-city / per-leg validation verifies `leg.city_key in entity.admin_parent_chain`:
    Guangzhou's "北京路步行街" (`pl_gz_beijinglu`, 越秀区 `440104` -> 广州 `CN_440100`) passes;
    Beijing's "故宫博物院" (`pl_bj_gugong`, 东城区 `110101` -> 北京 `CN_110000`) is strictly blocked.
  - Multi-leg itineraries (`leg 1 -> intercity transit -> leg 2`, including return-city legs)
    validate each leg independently; transit nodes may only reference endpoints of strictly
    adjacent legs (`to_leg_no == from_leg_no + 1`), must fall on a day belonging to one of those
    adjacent legs, and may only render verified train numbers matching `^[GDCZTKYLDS][0-9]{1,4}$`.
  - Compare mode (`mode="compare"`) rejects all non-compare nodes (including `visit`/`transit`);
    compare slots remain strictly side-by-side and can never be scheduled as playable stops.
- **Whole-plan `VERIFY_BEFORE_EMIT` atomicity (Case #24)**:
  - If Day 1 is valid while Day 3 violates cross-city parent-chain rules or a supplier stream drops,
    the ENTIRE plan fails (`verified=False`, `verified_block_count=0`, `rendered=None`), emitting
    zero partial blocks and never leaking Day 1.
- **Single-Source Verified Render**:
  - Title, body, map markers, alternatives, share card, and offline card are all rendered strictly
    from the exact same verified `CanonicalGeoEntity` set + closed-enum localized slot/pace labels
    across App 7 locales (`zh`, `en`, `ja`, `ko`, `fr`, `es`, `ru`) + web German (`de`). Zero
    free-text smuggling via `slot`, `pace`, `train_no`, or `unverified_free_text`.
- **Official-Exclusive 10-Venue Neutrality Gate (Case #21)**:
  - Loads all `partner_links: false` venues from `knowledge/attractions/booking-rules.v1.json` (10
    venues). Distinguishes shared multi-rule hosts (e.g. `shanghaimuseum.cn`,
    `english.beijing.gov.cn`, `cpc.people.com.cn`) from exclusive hosts via URL path-prefix checks
    so partner-allowed venues (`pl_sh_shangbo_renmin`) are never misclassified or hijacked, while
    matching Tier 1 & Tier 2 entities across `canonical_id`, `name_zh`, `name_en`, `aliases`, and
    `official_url`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import unicodedata
from typing import Any, Literal, Mapping, Sequence
from urllib.parse import parse_qsl, unquote_plus, urlparse
from zoneinfo import ZoneInfo

from cj_api.lio_v4_geo_resolver import (
    GEO_CATALOG_PATH,
    GeoAnchor,
    GeoOrderKind,
    GeoResolutionResult,
    GeoResolutionState,
    MultiCityGeoResolver,
    RAW_CITY_CODE_RE,
    catalog_city_center,
    catalog_localized_city_name,
    find_raw_city_codes,
    get_geo_catalog,
    get_geo_resolver,
    is_known_admin_adcode,
    resolve_geo_intent,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PLACES_DIR = REPO_ROOT / 'knowledge' / 'places'
CITY_BOXES_PATH = PLACES_DIR / 'city-boxes.amap.json'
BOOKING_RULES_PATH = REPO_ROOT / 'knowledge' / 'attractions' / 'booking-rules.v1.json'

CITY_KEY_PATTERN = re.compile(r'^[A-Z0-9_-]{1,32}$')
ADCODE_PATTERN = re.compile(r'^[0-9]{6}$')
TRAIN_NO_PATTERN = re.compile(r'^[GDCZTKYLDS][0-9]{1,4}$')
OPAQUE_ID_PATTERN = re.compile(r'^[A-Za-z0-9_.:-]{1,96}$')

SUPPORTED_LOCALES: frozenset[str] = frozenset({'zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de'})
MUNICIPALITY_PROVINCE_PREFIXES: frozenset[str] = frozenset({'11', '12', '31', '50', '81', '82'})

# Authoritative GB/T 2260 2-digit provincial prefixes (PRC mainland + HK/MO/TW).
VALID_PRC_PROVINCE_PREFIXES: frozenset[str] = frozenset({
    '11', '12', '13', '14', '15',
    '21', '22', '23',
    '31', '32', '33', '34', '35', '36', '37',
    '41', '42', '43', '44', '45', '46',
    '50', '51', '52', '53', '54',
    '61', '62', '63', '64', '65',
    '71', '81', '82',
})

# National China geographic envelope for Tier 2 Amap POI sanity check.
CHINA_LAT_BOUNDS: tuple[float, float] = (18.0, 54.0)
CHINA_LNG_BOUNDS: tuple[float, float] = (73.0, 135.5)

# Closed allowlists for Single-Source Verified Render (prevents free-text smuggling).
SlotName = Literal['morning', 'lunch', 'afternoon', 'dinner', 'evening', 'night', 'lodging', 'intercity', 'compare']
PaceLevel = Literal['relaxed', 'balanced', 'packed']
ALLOWED_SLOTS: frozenset[str] = frozenset({
    'morning', 'lunch', 'afternoon', 'dinner', 'evening', 'night', 'lodging', 'intercity', 'compare',
})
ALLOWED_PACES: frozenset[str] = frozenset({'relaxed', 'balanced', 'packed'})


@dataclass(frozen=True)
class CityAdminMeta:
    slug: str
    city_key: str
    city_adcode: str
    province_adcode: str
    names: Mapping[str, str]
    bbox: tuple[float, float, float, float] | None = None       # outer city bbox (min_lat, max_lat, min_lng, max_lng)
    core_bbox: tuple[float, float, float, float] | None = None  # tight urban-core bbox for unboxed anti-collision


# Canonical administrative metadata for the 14 Tier 1 curated cities + major Tier 2 destinations.
_CITY_ADMIN_LIST: tuple[CityAdminMeta, ...] = (
    CityAdminMeta(
        'beijing', 'CN_110000', '110000', '110000',
        {'zh': '北京', 'en': 'Beijing', 'ja': '北京', 'ko': '베이징', 'fr': 'Pékin', 'es': 'Pekín', 'ru': 'Пекин', 'de': 'Peking'},
        (39.40, 41.10, 115.40, 117.60),
        (39.80, 40.02, 116.25, 116.52),
    ),
    CityAdminMeta(
        'shanghai', 'CN_310000', '310000', '310000',
        {'zh': '上海', 'en': 'Shanghai', 'ja': '上海', 'ko': '상하이', 'fr': 'Shanghai', 'es': 'Shanghái', 'ru': 'Шанхай', 'de': 'Shanghai'},
        (30.65, 31.90, 120.85, 122.05),
        (31.14, 31.32, 121.38, 121.58),
    ),
    CityAdminMeta(
        'guangzhou', 'CN_440100', '440100', '440000',
        {'zh': '广州', 'en': 'Guangzhou', 'ja': '広州', 'ko': '광저우', 'fr': 'Canton', 'es': 'Cantón', 'ru': 'Гуанчжоу', 'de': 'Guangzhou'},
        (22.55, 23.95, 112.90, 114.10),
        (23.07, 23.20, 113.21, 113.38),
    ),
    CityAdminMeta(
        'shenzhen', 'CN_440300', '440300', '440000',
        {'zh': '深圳', 'en': 'Shenzhen', 'ja': '深圳', 'ko': '선전', 'fr': 'Shenzhen', 'es': 'Shenzhen', 'ru': 'Шэньчжэнь', 'de': 'Shenzhen'},
        (22.40, 22.90, 113.70, 114.65),
        (22.49, 22.60, 113.90, 114.15),
    ),
    CityAdminMeta(
        'chengdu', 'CN_510100', '510100', '510000',
        {'zh': '成都', 'en': 'Chengdu', 'ja': '成都', 'ko': '청두', 'fr': 'Chengdu', 'es': 'Chengdu', 'ru': 'Чэнду', 'de': 'Chengdu'},
        (30.05, 31.45, 102.90, 104.90),
        (30.58, 30.73, 103.98, 104.16),
    ),
    CityAdminMeta(
        'chongqing', 'CN_500000', '500000', '500000',
        {'zh': '重庆', 'en': 'Chongqing', 'ja': '重慶', 'ko': '충칭', 'fr': 'Chongqing', 'es': 'Chongqing', 'ru': 'Чунцин', 'de': 'Chongqing'},
        (28.15, 32.25, 105.25, 110.20),
        (29.50, 29.62, 106.48, 106.62),
    ),
    CityAdminMeta(
        'hangzhou', 'CN_330100', '330100', '330000',
        {'zh': '杭州', 'en': 'Hangzhou', 'ja': '杭州', 'ko': '항저우', 'fr': 'Hangzhou', 'es': 'Hangzhou', 'ru': 'Ханчжоу', 'de': 'Hangzhou'},
        None,
        (30.20, 30.33, 120.10, 120.24),
    ),
    CityAdminMeta(
        'nanjing', 'CN_320100', '320100', '320000',
        {'zh': '南京', 'en': 'Nanjing', 'ja': '南京', 'ko': '난징', 'fr': 'Nankin', 'es': 'Nankín', 'ru': 'Нанкин', 'de': 'Nanjing'},
        None,
        (32.00, 32.10, 118.74, 118.86),
    ),
    CityAdminMeta(
        'suzhou', 'CN_320500', '320500', '320000',
        {'zh': '苏州', 'en': 'Suzhou', 'ja': '蘇州', 'ko': '쑤저우', 'fr': 'Suzhou', 'es': 'Suzhou', 'ru': 'Сучжоу', 'de': 'Suzhou'},
        None,
        (31.26, 31.36, 120.56, 120.68),
    ),
    CityAdminMeta(
        'xiamen', 'CN_350200', '350200', '350000',
        {'zh': '厦门', 'en': 'Xiamen', 'ja': 'アモイ', 'ko': '샤먼', 'fr': 'Xiamen', 'es': 'Xiamen', 'ru': 'Сямэнь', 'de': 'Xiamen'},
        None,
        (24.43, 24.53, 118.06, 118.17),
    ),
    CityAdminMeta(
        'qingdao', 'CN_370200', '370200', '370000',
        {'zh': '青岛', 'en': 'Qingdao', 'ja': '青島', 'ko': '칭다오', 'fr': 'Qingdao', 'es': 'Qingdao', 'ru': 'Циндао', 'de': 'Qingdao'},
        None,
        (36.04, 36.13, 120.30, 120.43),
    ),
    CityAdminMeta(
        'guilin', 'CN_450300', '450300', '450000',
        {'zh': '桂林', 'en': 'Guilin', 'ja': '桂林', 'ko': '구이린', 'fr': 'Guilin', 'es': 'Guilin', 'ru': 'Гуйлинь', 'de': 'Guilin'},
        None,
        (25.23, 25.32, 110.25, 110.34),
    ),
    CityAdminMeta(
        'kunming', 'CN_530100', '530100', '530000',
        {'zh': '昆明', 'en': 'Kunming', 'ja': '昆明', 'ko': '쿤밍', 'fr': 'Kunming', 'es': 'Kunming', 'ru': 'Куньмин', 'de': 'Kunming'},
        None,
        (25.00, 25.09, 102.67, 102.77),
    ),
    CityAdminMeta(
        'xian', 'CN_610100', '610100', '610000',
        {'zh': '西安', 'en': "Xi'an", 'ja': '西安', 'ko': '시안', 'fr': "Xi'an", 'es': "Xi'an", 'ru': 'Сиань', 'de': "Xi'an"},
        None,
        (34.21, 34.31, 108.90, 109.00),
    ),
    # Major Tier 2 cities for dynamic Amap POI support
    CityAdminMeta(
        'zhangjiajie', 'CN_430800', '430800', '430000',
        {'zh': '张家界', 'en': 'Zhangjiajie', 'ja': '張家界', 'ko': '장자제', 'fr': 'Zhangjiajie', 'es': 'Zhangjiajie', 'ru': 'Чжанцзяцзе', 'de': 'Zhangjiajie'},
        (28.85, 29.85, 109.65, 111.35),
        (29.04, 29.18, 110.42, 110.55),
    ),
    CityAdminMeta(
        'dali', 'CN_532900', '532900', '530000',
        {'zh': '大理', 'en': 'Dali', 'ja': '大理', 'ko': '다리', 'fr': 'Dali', 'es': 'Dali', 'ru': 'Дали', 'de': 'Dali'},
        (24.90, 26.75, 98.85, 101.20),
        (25.58, 25.73, 100.14, 100.28),
    ),
    CityAdminMeta(
        'lijiang', 'CN_530700', '530700', '530000',
        {'zh': '丽江', 'en': 'Lijiang', 'ja': '麗江', 'ko': '리장', 'fr': 'Lijiang', 'es': 'Lijiang', 'ru': 'Лицзян', 'de': 'Lijiang'},
        (26.35, 27.95, 99.35, 101.55),
        (26.84, 26.92, 100.19, 100.28),
    ),
    CityAdminMeta(
        'harbin', 'CN_230100', '230100', '230000',
        {'zh': '哈尔滨', 'en': 'Harbin', 'ja': 'ハルビン', 'ko': '하얼빈', 'fr': 'Harbin', 'es': 'Harbin', 'ru': 'Харбин', 'de': 'Harbin'},
        (44.05, 46.70, 125.70, 130.20),
        (45.70, 45.82, 126.56, 126.72),
    ),
    CityAdminMeta(
        'sanya', 'CN_460200', '460200', '460000',
        {'zh': '三亚', 'en': 'Sanya', 'ja': '三亜', 'ko': '싼야', 'fr': 'Sanya', 'es': 'Sanya', 'ru': 'Санья', 'de': 'Sanya'},
        (18.10, 18.65, 108.90, 109.85),
        (18.21, 18.30, 109.47, 109.58),
    ),
    CityAdminMeta(
        'lhasa', 'CN_540100', '540100', '540000',
        {'zh': '拉萨', 'en': 'Lhasa', 'ja': 'ラサ', 'ko': '라싸', 'fr': 'Lhassa', 'es': 'Lhasa', 'ru': 'Лхаса', 'de': 'Lhasa'},
        (29.20, 31.10, 89.70, 92.65),
        (29.62, 29.69, 91.08, 91.18),
    ),
)

def _build_full_city_meta_tables() -> tuple[dict[str, CityAdminMeta], dict[str, CityAdminMeta]]:
    by_slug: dict[str, CityAdminMeta] = {m.slug: m for m in _CITY_ADMIN_LIST}
    by_key: dict[str, CityAdminMeta] = {m.city_key: m for m in _CITY_ADMIN_LIST}
    try:
        cat = get_geo_catalog()
    except FileNotFoundError:
        return by_slug, by_key
    for ck, rec in cat['cities'].items():
        if ck in by_key:
            continue
        slug = str(rec['slug'])
        adcode = str(rec['adcode'])
        prov_adcode = str(rec['province_adcode'])
        names = dict(rec.get('names') or {})
        meta = CityAdminMeta(
            slug=slug,
            city_key=ck,
            city_adcode=adcode,
            province_adcode=prov_adcode,
            names=names,
            bbox=None,
            core_bbox=None,
        )
        by_key[ck] = meta
        by_slug.setdefault(slug, meta)
    # Curated destination pack slugs that map onto their GB/T 2260 prefecture city_keys
    # (Batch 1: Jiuzhaigou -> Aba CN_513200, Dunhuang -> Jiuquan CN_620900;
    #  Batch 4: 15 county-level / destination-slug packs mapping onto their prefecture city_keys).
    for dest_slug, ck, dest_names in (
        (
            'jiuzhaigou',
            'CN_513200',
            {'zh': '九寨沟', 'en': 'Jiuzhaigou', 'ja': '九寨溝', 'ko': '주자이거우',
             'fr': 'Jiuzhaigou', 'es': 'Jiuzhaigou', 'ru': 'Цзючжайгоу', 'de': 'Jiuzhaigou'},
        ),
        (
            'dunhuang',
            'CN_620900',
            {'zh': '敦煌', 'en': 'Dunhuang', 'ja': '敦煌', 'ko': '둔황',
             'fr': 'Dunhuang', 'es': 'Dunhuang', 'ru': 'Дуньхуан', 'de': 'Dunhuang'},
        ),
        (
            'yiwu',
            'CN_330700',
            {'zh': '义乌', 'en': 'Yiwu', 'ja': '義烏', 'ko': '이우',
             'fr': 'Yiwu', 'es': 'Yiwu', 'ru': 'Иу', 'de': 'Yiwu'},
        ),
        (
            'pingyao',
            'CN_140700',
            {'zh': '平遥', 'en': 'Pingyao', 'ja': '平遥', 'ko': '핑야오',
             'fr': 'Pingyao', 'es': 'Pingyao', 'ru': 'Пинъяо', 'de': 'Pingyao'},
        ),
        (
            'yangshuo',
            'CN_450300',
            {'zh': '阳朔', 'en': 'Yangshuo', 'ja': '陽朔', 'ko': '양숴',
             'fr': 'Yangshuo', 'es': 'Yangshuo', 'ru': 'Яншо', 'de': 'Yangshuo'},
        ),
        (
            'daocheng',
            'CN_513300',
            {'zh': '稻城', 'en': 'Daocheng', 'ja': '稲城', 'ko': '다오청',
             'fr': 'Daocheng', 'es': 'Daocheng', 'ru': 'Даочэн', 'de': 'Daocheng'},
        ),
        (
            'qufu',
            'CN_370800',
            {'zh': '曲阜', 'en': 'Qufu', 'ja': '曲阜', 'ko': '취푸',
             'fr': 'Qufu', 'es': 'Qufu', 'ru': 'Цюйфу', 'de': 'Qufu'},
        ),
        (
            'wuyishan',
            'CN_350700',
            {'zh': '武夷山', 'en': 'Wuyishan', 'ja': '武夷山', 'ko': '우이산',
             'fr': 'Wuyishan', 'es': 'Wuyishan', 'ru': 'Уишань', 'de': 'Wuyishan'},
        ),
        (
            'fenghuang',
            'CN_433100',
            {'zh': '凤凰', 'en': 'Fenghuang', 'ja': '鳳凰', 'ko': '펑황',
             'fr': 'Fenghuang', 'es': 'Fenghuang', 'ru': 'Фэнхуан', 'de': 'Fenghuang'},
        ),
        (
            'shangrila',
            'CN_533400',
            {'zh': '香格里拉', 'en': 'Shangri-La', 'ja': 'シャングリラ', 'ko': '샹그릴라',
             'fr': 'Shangri-La', 'es': 'Shangri-La', 'ru': 'Шангри-Ла', 'de': 'Shangri-La'},
        ),
        (
            'tengchong',
            'CN_530500',
            {'zh': '腾冲', 'en': 'Tengchong', 'ja': '騰衝', 'ko': '텅충',
             'fr': 'Tengchong', 'es': 'Tengchong', 'ru': 'Тэнчун', 'de': 'Tengchong'},
        ),
        (
            'wuyuan',
            'CN_361100',
            {'zh': '婺源', 'en': 'Wuyuan', 'ja': '婺源', 'ko': '우위안',
             'fr': 'Wuyuan', 'es': 'Wuyuan', 'ru': 'Уюань', 'de': 'Wuyuan'},
        ),
        (
            'langzhong',
            'CN_511300',
            {'zh': '阆中', 'en': 'Langzhong', 'ja': '閬中', 'ko': '랑중',
             'fr': 'Langzhong', 'es': 'Langzhong', 'ru': 'Ланчжун', 'de': 'Langzhong'},
        ),
        (
            'dujiangyan',
            'CN_510100',
            {'zh': '都江堰', 'en': 'Dujiangyan', 'ja': '都江堰', 'ko': '두장옌',
             'fr': 'Dujiangyan', 'es': 'Dujiangyan', 'ru': 'Дуцзянъянь', 'de': 'Dujiangyan'},
        ),
        (
            'turpan',
            'CN_650400',
            {'zh': '吐鲁番', 'en': 'Turpan', 'ja': 'トルファン', 'ko': '투루판',
             'fr': 'Tourfan', 'es': 'Turpán', 'ru': 'Турфан', 'de': 'Turfan'},
        ),
        (
            'yanji',
            'CN_222400',
            {'zh': '延吉', 'en': 'Yanji', 'ja': '延吉', 'ko': '옌지',
             'fr': 'Yanji', 'es': 'Yanji', 'ru': 'Яньцзи', 'de': 'Yanji'},
        ),
        (
            'yining',
            'CN_654000',
            {'zh': '伊宁', 'en': 'Yining', 'ja': '伊寧', 'ko': '이닝',
             'fr': 'Yining', 'es': 'Yining', 'ru': 'Инин', 'de': 'Yining'},
        ),
        # Batch 8 (6 destination-level slugs mapping onto their GB/T 2260 prefecture city_keys)
        (
            'kaili',
            'CN_522600',
            {'zh': '凯里', 'en': 'Kaili', 'ja': '凱里', 'ko': '카일리',
             'fr': 'Kaili', 'es': 'Kaili', 'ru': 'Кайли', 'de': 'Kaili'},
        ),
        (
            'libo',
            'CN_522700',
            {'zh': '荔波', 'en': 'Libo', 'ja': '茘波', 'ko': '리보',
             'fr': 'Libo', 'es': 'Libo', 'ru': 'Либо', 'de': 'Libo'},
        ),
        (
            'moganshan',
            'CN_330500',
            {'zh': '莫干山', 'en': 'Moganshan', 'ja': '莫干山', 'ko': '모간산',
             'fr': 'Moganshan', 'es': 'Moganshan', 'ru': 'Моганьшань', 'de': 'Moganshan'},
        ),
        (
            'mohe',
            'CN_232700',
            {'zh': '漠河', 'en': 'Mohe', 'ja': '漠河', 'ko': '모허',
             'fr': 'Mohe', 'es': 'Mohe', 'ru': 'Мохэ', 'de': 'Mohe'},
        ),
        (
            'wudangshan',
            'CN_420300',
            {'zh': '武当山', 'en': 'Wudangshan', 'ja': '武当山', 'ko': '우당산',
             'fr': 'Wudangshan', 'es': 'Wudangshan', 'ru': 'Уданшань', 'de': 'Wudangshan'},
        ),
        (
            'mangshi',
            'CN_533100',
            {'zh': '芒市', 'en': 'Mangshi', 'ja': '芒市', 'ko': '망스',
             'fr': 'Mangshi', 'es': 'Mangshi', 'ru': 'Манши', 'de': 'Mangshi'},
        ),
    ):
        parent = by_key.get(ck)
        if parent is not None and dest_slug not in by_slug:
            by_slug[dest_slug] = CityAdminMeta(
                slug=dest_slug,
                city_key=parent.city_key,
                city_adcode=parent.city_adcode,
                province_adcode=parent.province_adcode,
                names=dest_names,
                bbox=parent.bbox,
                core_bbox=parent.core_bbox,
            )
    return by_slug, by_key


CITY_META_BY_SLUG, CITY_META_BY_KEY = _build_full_city_meta_tables()

# Complete GB/T 2260 district adcode table covering every district_zh in the 14 Tier 1 city packs
# plus Foshan and key nationwide sub-destinations.
DISTRICT_ADCODES: Mapping[str, Mapping[str, str]] = {
    'beijing': {
        '东城区': '110101', '西城区': '110102', '朝阳区': '110105', '丰台区': '110106',
        '石景山区': '110107', '海淀区': '110108', '门头沟区': '110109', '房山区': '110111',
        '通州区': '110112', '顺义区': '110113', '昌平区': '110114', '大兴区': '110115',
        '怀柔区': '110116', '平谷区': '110117', '密云区': '110118', '延庆区': '110119',
    },
    'shanghai': {
        '黄浦区': '310101', '徐汇区': '310104', '长宁区': '310105', '静安区': '310106',
        '普陀区': '310107', '虹口区': '310109', '杨浦区': '310110', '闵行区': '310112',
        '宝山区': '310113', '嘉定区': '310114', '浦东新区': '310115', '金山区': '310116',
        '松江区': '310117', '青浦区': '310118', '奉贤区': '310120', '崇明区': '310151',
    },
    'guangzhou': {
        '荔湾区': '440103', '越秀区': '440104', '海珠区': '440105', '天河区': '440106',
        '白云区': '440111', '黄埔区': '440112', '番禺区': '440113', '花都区': '440114',
        '南沙区': '440115', '从化区': '440117', '增城区': '440118',
    },
    'shenzhen': {
        '罗湖区': '440303', '福田区': '440304', '南山区': '440305', '宝安区': '440306',
        '龙岗区': '440307', '盐田区': '440308', '龙华区': '440309', '坪山区': '440310',
        '光明区': '440311', '大鹏新区': '440307',
    },
    'chengdu': {
        '锦江区': '510104', '青羊区': '510105', '金牛区': '510106', '武侯区': '510107',
        '成华区': '510108', '龙泉驿区': '510112', '青白江区': '510113', '新都区': '510114',
        '温江区': '510115', '双流区': '510116', '郫都区': '510117', '新津区': '510118',
        '金堂县': '510121', '大邑县': '510129', '蒲江县': '510131', '都江堰市': '510181',
        '彭州市': '510182', '邛崃市': '510183', '崇州市': '510184', '简阳市': '510185',
        '高新区': '510107', '东部新区': '510185',
    },
    'chongqing': {
        '万州区': '500101', '涪陵区': '500102', '渝中区': '500103', '大渡口区': '500104',
        '江北区': '500105', '沙坪坝区': '500106', '九龙坡区': '500107', '南岸区': '500108',
        '北碚区': '500109', '渝北区': '500112', '巴南区': '500113', '荣昌区': '500153',
        '两江新区': '500112',
    },
    'hangzhou': {
        '上城区': '330102', '拱墅区': '330105', '西湖区': '330106', '滨江区': '330108',
        '萧山区': '330109', '余杭区': '330110', '富阳区': '330111', '临安区': '330112',
        '临平区': '330113', '钱塘区': '330114',
    },
    'nanjing': {
        '玄武区': '320102', '秦淮区': '320104', '建邺区': '320105', '鼓楼区': '320106',
        '浦口区': '320111', '栖霞区': '320113', '雨花台区': '320114', '江宁区': '320115',
        '六合区': '320116', '溧水区': '320117', '高淳区': '320118',
    },
    'suzhou': {
        '虎丘区': '320505', '吴中区': '320506', '相城区': '320507', '姑苏区': '320508',
        '吴江区': '320509', '苏州工业园区': '320506', '常熟市': '320581', '张家港市': '320582',
        '昆山市': '320583', '太仓市': '320585',
    },
    'xiamen': {
        '思明区': '350203', '海沧区': '350205', '湖里区': '350206', '集美区': '350211',
        '同安区': '350212', '翔安区': '350213',
    },
    'qingdao': {
        '市南区': '370202', '市北区': '370203', '黄岛区': '370211', '崂山区': '370212',
        '李沧区': '370213', '城阳区': '370214', '即墨区': '370215', '胶州市': '370281',
        '平度市': '370283', '莱西市': '370285',
    },
    'guilin': {
        '秀峰区': '450302', '叠彩区': '450303', '象山区': '450304', '七星区': '450305',
        '雁山区': '450311', '临桂区': '450312', '阳朔县': '450321', '灵川县': '450323',
    },
    'kunming': {
        '五华区': '530102', '盘龙区': '530103', '官渡区': '530111', '西山区': '530112',
        '东川区': '530113', '呈贡区': '530114', '晋宁区': '530115', '石林彝族自治县': '530126',
    },
    'xian': {
        '新城区': '610102', '碑林区': '610103', '莲湖区': '610104', '灞桥区': '610111',
        '未央区': '610112', '雁塔区': '610113', '阎良区': '610114', '临潼区': '610115',
        '长安区': '610116', '高陵区': '610117', '鄠邑区': '610118',
    },
    'foshan': {
        '禅城区': '440604', '南海区': '440605', '顺德区': '440606', '三水区': '440607', '高明区': '440608',
    },
}


def normalize_locale(locale: str | None) -> str:
    """Normalize locale tag to one of the 8 supported locales (App 7 + web de)."""
    if not locale or not isinstance(locale, str):
        return 'zh'
    base = locale.strip().lower().replace('_', '-').split('-', 1)[0]
    return base if base in SUPPORTED_LOCALES else 'en'


def derive_admin_parent_chain(adcode: str) -> tuple[str, tuple[str, ...]]:
    """Deterministically derive `(city_key, admin_parent_chain)` from a valid 6-digit GB/T 2260 PRC adcode.

    Rejects:
    - Non-6-digit strings or invalid provincial prefixes (e.g., '000000', '999999').
    - Non-municipality province-level codes `XX0000` (e.g., '440000') or invalid `XX00ZZ`.

    Examples:
    - '440104' (越秀区) -> ('CN_440100', ('CN', 'CN_440000', 'CN_440100', 'CN_440104'))
    - '110101' (东城区) -> ('CN_110000', ('CN', 'CN_110000', 'CN_110101'))
    - '440100' (广州市) -> ('CN_440100', ('CN', 'CN_440000', 'CN_440100'))
    - '110000' (北京市) -> ('CN_110000', ('CN', 'CN_110000'))
    """
    if not isinstance(adcode, str) or not ADCODE_PATTERN.fullmatch(adcode):
        raise ValueError(f'invalid 6-digit PRC adcode: {adcode!r}')
    prov_prefix = adcode[:2]
    if prov_prefix not in VALID_PRC_PROVINCE_PREFIXES:
        raise ValueError(f'invalid PRC province prefix in adcode: {adcode!r}')
    province_code = f'{prov_prefix}0000'
    if prov_prefix in MUNICIPALITY_PROVINCE_PREFIXES or (prov_prefix == '71' and adcode == '710000'):
        if not is_known_admin_adcode(adcode):
            raise ValueError(f'adcode not present in GB/T 2260 administrative snapshot: {adcode!r}')
        city_code = province_code
        chain = ['CN', f'CN_{city_code}']
        if adcode != city_code:
            chain.append(f'CN_{adcode}')
        return f'CN_{city_code}', tuple(chain)
    # Non-municipality adcodes MUST specify a city/prefecture (XXYYZZ with YY != '00')
    if adcode[2:4] == '00':
        raise ValueError(f'province-level or malformed non-municipality adcode rejected: {adcode!r}')
    # Verify authoritative GB/T 2260 administrative snapshot membership (rejects bogus e.g. '449999')
    if not is_known_admin_adcode(adcode):
        raise ValueError(f'adcode not present in GB/T 2260 administrative snapshot: {adcode!r}')
    # Provincial-administered county-level city (XX90ZZ) keeps its own 6-digit city key
    if adcode[2:4] == '90' and adcode[4:] != '00':
        city_code = adcode
    else:
        city_code = f'{adcode[:4]}00'
    chain = ['CN', f'CN_{province_code}', f'CN_{city_code}']
    if adcode != city_code:
        chain.append(f'CN_{adcode}')
    return f'CN_{city_code}', tuple(chain)


def _is_finite_coord(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def city_key_for_slug(slug_or_key: str) -> str:
    """Resolve a city slug ('guangzhou') or canonical key ('CN_440100') to canonical city_key."""
    if not isinstance(slug_or_key, str) or not slug_or_key.strip():
        raise ValueError('city identifier must be a non-empty string')
    raw = slug_or_key.strip()
    if raw.upper().startswith('CN_') and CITY_KEY_PATTERN.fullmatch(raw.upper()):
        return raw.upper()
    meta = CITY_META_BY_SLUG.get(raw.lower())
    if meta is None:
        raise ValueError(f'unknown city slug or key: {slug_or_key!r}')
    return meta.city_key


def _infer_district_from_address(city_slug: str, address_zh: str | None) -> str | None:
    if not address_zh or not isinstance(address_zh, str):
        return None
    mapping = DISTRICT_ADCODES.get(city_slug)
    if not mapping:
        return None
    for dist_name in mapping:
        if dist_name in address_zh:
            return dist_name
    return None


@dataclass(frozen=True)
class CanonicalGeoEntity:
    """Immutable canonical geographic projection object for a single verified place."""
    canonical_id: str
    city_key: str
    city_slug: str
    adcode: str
    admin_parent_chain: tuple[str, ...]
    geo_version: str
    tier: Literal['tier1_curated', 'tier2_amap']
    category: str
    name_zh: str
    name_en: str
    district_zh: str | None = None
    address_zh: str | None = None
    address_en: str | None = None
    lat: float | None = None
    lng: float | None = None
    amap_id: str | None = None
    official_url: str | None = None
    aliases: tuple[str, ...] = ()
    leg_no: int | None = None
    coord_status: Literal['verified', 'unverified'] | None = None
    coord_source: str | None = None
    verified_at: str | None = None
    hours_zh: str | None = None

    def __post_init__(self) -> None:
        if not self.canonical_id or not isinstance(self.canonical_id, str):
            raise ValueError('canonical_id must be a non-empty string')
        if not isinstance(self.name_zh, str) or not self.name_zh.strip():
            raise ValueError('name_zh must be a non-empty string')
        if not CITY_KEY_PATTERN.fullmatch(self.city_key):
            raise ValueError(f'invalid city_key: {self.city_key!r}')
        if not ADCODE_PATTERN.fullmatch(self.adcode):
            raise ValueError(f'invalid adcode: {self.adcode!r}')
        if self.city_key not in self.admin_parent_chain:
            raise ValueError(f'city_key {self.city_key!r} missing from admin_parent_chain {self.admin_parent_chain!r}')
        if self.leg_no is not None and (type(self.leg_no) is not int or self.leg_no < 1):
            raise ValueError(f'leg_no must be int >= 1 or None, got {self.leg_no!r}')
        has_coords = (
            self.lat is not None
            and self.lng is not None
            and math.isfinite(self.lat)
            and math.isfinite(self.lng)
        )
        if self.coord_status is None:
            object.__setattr__(self, 'coord_status', 'verified' if has_coords else 'unverified')
        elif self.coord_status not in ('verified', 'unverified'):
            raise ValueError(f'invalid coord_status: {self.coord_status!r}')
        elif self.coord_status == 'verified' and not has_coords:
            raise ValueError('coord_status="verified" requires finite lat and lng')

    @property
    def taxi_destination_allowed(self) -> bool:
        """Exact taxi endpoints are strictly forbidden for places with unverified coordinates."""
        return (
            self.coord_status == 'verified'
            and self.lat is not None
            and self.lng is not None
            and math.isfinite(self.lat)
            and math.isfinite(self.lng)
        )

    def with_leg(self, leg_no: int) -> 'CanonicalGeoEntity':
        return replace(self, leg_no=leg_no)

    def belongs_to_city(self, target_city_key: str) -> bool:
        """Pure administrative parent-chain ownership check (zero string blacklists)."""
        return self.city_key == target_city_key and target_city_key in self.admin_parent_chain

    def localized_name(self, locale: str = 'zh') -> str:
        norm = normalize_locale(locale)
        if norm == 'zh':
            return self.name_zh
        return self.name_en or self.name_zh


def build_exact_taxi_destination(entity: CanonicalGeoEntity) -> dict[str, Any] | None:
    """Build an exact GCJ-02 taxi destination payload, or None when coordinates are unverified."""
    if not entity.taxi_destination_allowed:
        return None
    return {
        'canonical_id': entity.canonical_id,
        'name_zh': entity.name_zh,
        'name_en': entity.name_en,
        'address_zh': entity.address_zh,
        'gcj02': {'lat': entity.lat, 'lng': entity.lng},
        'amap_id': entity.amap_id,
        'coord_status': entity.coord_status,
        'coord_source': entity.coord_source,
        'verified_at': entity.verified_at,
    }


@dataclass(frozen=True)
class Tier2AmapPoiInput:
    """Validated Amap POI2 record eligible for injection into a turn's Tier 2 canonical whitelist."""
    amap_id: str
    name_zh: str
    adcode: str
    lat: float
    lng: float
    category: str = 'attraction'
    name_en: str | None = None
    district_zh: str | None = None
    address_zh: str | None = None
    official_url: str | None = None
    aliases: tuple[str, ...] = ()
    poi_epoch: str = 'amap-poi2.1'


class CanonicalGeoRegistry:
    """Immutable Tier 1 (100 curated city packs) + per-turn Tier 2 Amap POI whitelist."""

    def __init__(
        self,
        entities: Mapping[str, CanonicalGeoEntity],
        city_boxes: Mapping[str, tuple[float, float, float, float]],
        geo_version: str,
        core_city_boxes: Mapping[str, tuple[float, float, float, float]] | None = None,
    ) -> None:
        self._entities: dict[str, CanonicalGeoEntity] = dict(entities)
        self._city_boxes: dict[str, tuple[float, float, float, float]] = dict(city_boxes)
        self._core_city_boxes: dict[str, tuple[float, float, float, float]] = (
            dict(core_city_boxes)
            if core_city_boxes is not None
            else {m.city_key: m.core_bbox for m in _CITY_ADMIN_LIST if m.core_bbox is not None}
        )
        self.geo_version: str = geo_version
        by_city: dict[str, list[CanonicalGeoEntity]] = {}
        for entity in self._entities.values():
            by_city.setdefault(entity.city_key, []).append(entity)
        self._by_city: dict[str, tuple[CanonicalGeoEntity, ...]] = {
            k: tuple(sorted(v, key=lambda e: e.canonical_id)) for k, v in by_city.items()
        }

    @classmethod
    def load_default(
        cls,
        places_dir: Path = PLACES_DIR,
        city_boxes_path: Path = CITY_BOXES_PATH,
    ) -> 'CanonicalGeoRegistry':
        """Load all 14 Tier 1 `knowledge/places/*.v1.json` packs and city bounding boxes."""
        city_boxes: dict[str, tuple[float, float, float, float]] = {}
        core_boxes: dict[str, tuple[float, float, float, float]] = {}
        for meta in _CITY_ADMIN_LIST:
            if meta.bbox is not None:
                city_boxes[meta.city_key] = meta.bbox
            if meta.core_bbox is not None:
                core_boxes[meta.city_key] = meta.core_bbox
        if city_boxes_path.is_file():
            raw_boxes = json.loads(city_boxes_path.read_text(encoding='utf-8'))
            for slug, coords in raw_boxes.items():
                meta = CITY_META_BY_SLUG.get(slug)
                if meta is not None and isinstance(coords, list) and len(coords) == 4:
                    city_boxes[meta.city_key] = (
                        float(coords[0]), float(coords[1]), float(coords[2]), float(coords[3])
                    )

        pack_files = sorted(places_dir.glob('*.v1.json'))
        if not pack_files:
            raise FileNotFoundError(f'No *.v1.json place packs found in {places_dir}')

        hasher = sha256()
        raw_docs: list[tuple[str, dict[str, Any]]] = []
        for path in pack_files:
            raw_bytes = path.read_bytes()
            hasher.update(path.name.encode('utf-8'))
            hasher.update(raw_bytes)
            raw_docs.append((path.name, json.loads(raw_bytes.decode('utf-8'))))
        geo_version = f'g2c-places.1+{hasher.hexdigest()[:12]}'

        entities: dict[str, CanonicalGeoEntity] = {}
        for filename, doc in raw_docs:
            city_slug = str(doc.get('city') or '').strip().lower()
            meta = CITY_META_BY_SLUG.get(city_slug)
            if meta is None:
                raise ValueError(f'Unknown city {city_slug!r} in {filename}')
            dist_map = DISTRICT_ADCODES.get(city_slug, {})
            for place in doc.get('places', ()):
                pid = str(place['id']).strip()
                district_zh = place.get('district_zh') or _infer_district_from_address(
                    city_slug, place.get('address_zh')
                )
                adcode = dist_map.get(district_zh, meta.city_adcode) if district_zh else meta.city_adcode
                derived_city_key, parent_chain = derive_admin_parent_chain(adcode)
                if derived_city_key != meta.city_key:
                    raise ValueError(
                        f'Place {pid} adcode {adcode} resolved to {derived_city_key}, expected {meta.city_key}'
                    )
                loc_obj = place.get('location') if isinstance(place.get('location'), Mapping) else {}
                loc = loc_obj.get('gcj02') if isinstance(loc_obj.get('gcj02'), Mapping) else {}
                lat = float(loc['lat']) if 'lat' in loc and loc['lat'] is not None else None
                lng = float(loc['lng']) if 'lng' in loc and loc['lng'] is not None else None
                amap_id = loc_obj.get('amap_id')
                coord_source_raw = loc_obj.get('coord_source') or loc_obj.get('method')
                verified_at_raw = loc_obj.get('verified_at') or loc_obj.get('geocoded_on')
                hours_raw = place.get('hours_zh')
                hours_zh = hours_raw.strip() if isinstance(hours_raw, str) and hours_raw.strip() else None
                aliases: list[str] = []
                for field_name in ('aliases_zh', 'aliases_en'):
                    for a in place.get(field_name) or ():
                        text = str(a).strip()
                        if text and text not in aliases:
                            aliases.append(text)
                entity = CanonicalGeoEntity(
                    canonical_id=pid,
                    city_key=meta.city_key,
                    city_slug=city_slug,
                    adcode=adcode,
                    admin_parent_chain=parent_chain,
                    geo_version=geo_version,
                    tier='tier1_curated',
                    category=str(place.get('category') or 'attraction').strip(),
                    name_zh=str(place.get('name_zh') or pid).strip(),
                    name_en=str(place.get('name_en') or place.get('name_zh') or pid).strip(),
                    district_zh=district_zh,
                    address_zh=place.get('address_zh'),
                    address_en=place.get('address_en'),
                    lat=lat,
                    lng=lng,
                    amap_id=str(amap_id).strip() if amap_id else None,
                    official_url=place.get('official_url'),
                    aliases=tuple(aliases),
                    coord_status='verified' if (lat is not None and lng is not None) else 'unverified',
                    coord_source=str(coord_source_raw).strip() if coord_source_raw else None,
                    verified_at=str(verified_at_raw).strip() if verified_at_raw else None,
                    hours_zh=hours_zh,
                )
                if pid in entities:
                    raise ValueError(f'Duplicate canonical_id {pid!r} across place packs')
                entities[pid] = entity

        return cls(
            entities=entities,
            city_boxes=city_boxes,
            geo_version=geo_version,
            core_city_boxes=core_boxes,
        )

    @property
    def entity_count(self) -> int:
        return len(self._entities)

    @property
    def city_keys(self) -> frozenset[str]:
        return frozenset(self._by_city.keys())

    def get(self, canonical_id: str) -> CanonicalGeoEntity | None:
        return self._entities.get(canonical_id)

    def by_city(self, city_key_or_slug: str, *, category: str | None = None) -> tuple[CanonicalGeoEntity, ...]:
        key = city_key_for_slug(city_key_or_slug)
        items = self._by_city.get(key, ())
        if category is None:
            return items
        return tuple(e for e in items if e.category == category)

    def city_box(self, city_key_or_slug: str) -> tuple[float, float, float, float] | None:
        key = city_key_for_slug(city_key_or_slug)
        return self._city_boxes.get(key)

    def coords_within_city_box(
        self,
        city_key: str,
        lat: float | None,
        lng: float | None,
        *,
        require_coords: bool = False,
    ) -> bool:
        """Validate coordinates against China national bounds, known city bbox, and other cities' core bboxes."""
        if lat is None or lng is None:
            return not require_coords
        if not (_is_finite_coord(lat) and _is_finite_coord(lng)):
            return False
        f_lat = float(lat)
        f_lng = float(lng)
        if not (CHINA_LAT_BOUNDS[0] <= f_lat <= CHINA_LAT_BOUNDS[1] and CHINA_LNG_BOUNDS[0] <= f_lng <= CHINA_LNG_BOUNDS[1]):
            return False
        box = self._city_boxes.get(city_key)
        if box is not None:
            min_lat, max_lat, min_lng, max_lng = box
            return (min_lat <= f_lat <= max_lat) and (min_lng <= f_lng <= max_lng)
        # Unboxed Tier 2 city: reject if coordinates collide with any OTHER known city's tight urban core!
        for other_key, (c_min_lat, c_max_lat, c_min_lng, c_max_lng) in self._core_city_boxes.items():
            if other_key != city_key and (c_min_lat <= f_lat <= c_max_lat) and (c_min_lng <= f_lng <= c_max_lng):
                return False
        return True

    def belongs_to_city(self, entity_or_id: CanonicalGeoEntity | str, target_city_key: str) -> bool:
        entity = self.get(entity_or_id) if isinstance(entity_or_id, str) else entity_or_id
        if entity is None:
            return False
        return entity.belongs_to_city(target_city_key)

    def with_tier2_amap_pois(self, pois: Sequence[Tier2AmapPoiInput]) -> 'CanonicalGeoRegistry':
        """Return a new scoped registry augmented with validated Tier 2 Amap POI whitelist entries.

        Does NOT mutate the base immutable Tier 1 catalog. Strictly requires:
        - non-empty `amap_id` and `name_zh.strip()`;
        - valid 6-digit GB/T 2260 `adcode` (rejecting non-municipality province codes);
        - finite non-bool `(lat, lng)` inside China geographic envelope and city bounding box
          (or non-colliding with any other city's urban core box for unboxed cities).
        """
        merged = dict(self._entities)
        for poi in pois:
            amap_id = str(poi.amap_id).strip() if isinstance(poi.amap_id, str) else ''
            if not amap_id:
                raise ValueError('Tier 2 Amap POI requires non-empty amap_id')
            if not isinstance(poi.name_zh, str) or not poi.name_zh.strip():
                raise ValueError(f'Tier 2 Amap POI {amap_id} requires non-empty name_zh')
            if not (_is_finite_coord(poi.lat) and _is_finite_coord(poi.lng)):
                raise ValueError(
                    f'Tier 2 Amap POI {amap_id} requires finite numeric (lat, lng), got ({poi.lat!r}, {poi.lng!r})'
                )
            city_key, parent_chain = derive_admin_parent_chain(poi.adcode)
            if not self.coords_within_city_box(city_key, float(poi.lat), float(poi.lng), require_coords=True):
                raise ValueError(
                    f'Tier 2 Amap POI {amap_id} coordinates ({poi.lat}, {poi.lng}) '
                    f'fall outside allowed bounding box for {city_key}'
                )
            canonical_id = amap_id if amap_id.startswith('amap:') else f'amap:{amap_id}'
            meta = CITY_META_BY_KEY.get(city_key)
            slug = meta.slug if meta is not None else city_key.lower()
            clean_aliases = tuple(
                dict.fromkeys(str(a).strip() for a in (poi.aliases or ()) if isinstance(a, str) and a.strip())
            )
            entity = CanonicalGeoEntity(
                canonical_id=canonical_id,
                city_key=city_key,
                city_slug=slug,
                adcode=poi.adcode,
                admin_parent_chain=parent_chain,
                geo_version=f'{poi.poi_epoch}+{self.geo_version}',
                tier='tier2_amap',
                category=poi.category,
                name_zh=poi.name_zh.strip(),
                name_en=(poi.name_en.strip() if isinstance(poi.name_en, str) and poi.name_en.strip() else poi.name_zh.strip()),
                district_zh=poi.district_zh,
                address_zh=poi.address_zh,
                lat=float(poi.lat),
                lng=float(poi.lng),
                amap_id=amap_id,
                official_url=poi.official_url,
                aliases=clean_aliases,
            )
            merged[canonical_id] = entity
        return CanonicalGeoRegistry(
            entities=merged,
            city_boxes=self._city_boxes,
            geo_version=self.geo_version,
            core_city_boxes=self._core_city_boxes,
        )


# ---------------------------------------------------------------------------
# Official-Exclusive 10-Venue Neutrality Gate (Case #21)
# ---------------------------------------------------------------------------

_AFFILIATE_PARAM_KEYS: frozenset[str] = frozenset({
    'allianceid', 'sid', 'aid', 'marker', 'ref', 'sub_id', 'subid', 'aff_id', 'affid',
    'affiliate', 'affiliate_id', 'commission', 'rebate', 'cps', 'pid', 'mcid', 'app_key',
    'utm_source', 'utm_campaign', 'utm_medium', 'utm_content', 'partner_id', 'promo_code',
    'channel_id', 'ouid', 'click_id',
})

_FORBIDDEN_SNIPING_MARKERS: tuple[str, ...] = (
    '代抢', '抢票', '代约', '代拍', '黄牛', '代付', '加价', '内部通道', 'vip通道', '包进', '包票',
    '免预约通道', '第三方代订', '返佣', '高佣', '分佣',
    'sniping', 'ticket_snipe', 'scalper', 'proxy_book', 'proxy_pay', 'paid_queue',
    'skip_the_line_agent', 'guaranteed_ticket_agent', 'third_party_reseller',
)

_EXPECTED_OFFICIAL_EXCLUSIVE_COUNT = 42
_PAREN_SUFFIX_RE = re.compile(r'[（(][^）)]{1,24}[）)]\s*$')

# Hosts shared across unrelated government pages or across partner/non-partner museum branches:
# NEVER matched by bare host alone (must match explicit URL path prefix instead).
_SHARED_OR_GENERIC_HOSTS: frozenset[str] = frozenset({
    'english.beijing.gov.cn',
    'cpc.people.com.cn',
    'gov.cn',
    'glljsh.com',
    'wlt.hlj.gov.cn',
    'wlj.nanjing.gov.cn',
    'shanghaimuseum.cn',
    'shanghaimuseum.net',
    'szmuseum.com',
    'hzzx.gov.cn',
    'xizang.gov.cn',
    'wlt.xizang.gov.cn',
    'lijiang.cn',
    'gz.gov.cn',
    'cq.gov.cn',
    'zschina.nanjing.gov.cn',
    'xinhuanet.com',
    'xhby.net',
    'hznews.hangzhou.com.cn',
    'ctnews.com.cn',
    'news.xmnn.cn',
    'xmnn.cn',
    'cq.cnr.cn',
    'cnr.cn',
    'm.tibetcti.com',
    'tibetcti.com',
})

# Safe unambiguous entrance/gate suffix patterns for Tier 2 POI sub-entrances of exclusive venues
# (e.g. "紫禁城午门", "Forbidden City Meridian Gate") while NEVER catching "故宫角楼咖啡" / "沈阳故宫" / "台北故宫".
_UNAMBIGUOUS_SUBENTRANCE_PREFIXES: Mapping[str, tuple[str, ...]] = {
    'beijing.palace-museum': ('紫禁城', '故宫博物院', 'forbidden city'),
    'beijing.national-museum': ('中国国家博物馆', 'national museum of china'),
    'beijing.mao-mausoleum': ('毛主席纪念堂', 'chairman mao memorial hall'),
    'beijing.tiananmen-rostrum': ('天安门城楼', "tian'anmen rostrum", 'tiananmen rostrum'),
    'beijing.tiananmen-square': ('天安门广场', "tian'anmen square", 'tiananmen square'),
    'beijing.prince-gong-mansion': ('恭王府博物馆', '恭王府', "prince gong's mansion"),
    'xian.shaanxi-history-museum': ('陕西历史博物馆', 'shaanxi history museum'),
    'xian.beilin-museum': ('西安碑林博物馆', "xi'an beilin museum"),
    'chengdu.museum': ('成都博物馆', 'chengdu museum'),
    'shanghai.museum-east': ('上海博物馆东馆', '上博东馆', 'shanghai museum east'),
    'deyang.sanxingdui-museum': ('三星堆博物馆', 'sanxingdui museum'),
    'nanjing.sun-yat-sen-mausoleum': ('中山陵', 'sun yat-sen mausoleum'),
    'nanjing.nanjing-massacre-memorial': ('侵华日军南京大屠杀遇难同胞纪念馆', '南京大屠杀遇难同胞纪念馆'),
    'xiamen.gulangyu-ferry': ('鼓浪屿轮渡', '厦门轮渡', 'gulangyu ferry'),
    'xiamen.xiamen-university': ('厦门大学思明校区', '厦门大学', 'xiamen university'),
    'hangzhou.zhejiang-provincial-museum': ('浙江省博物馆之江馆区', '浙江省博物馆', 'zhejiang provincial museum'),
    'shanghai.astronomy-museum': ('上海天文馆', 'shanghai astronomy museum'),
    'lijiang.jade-dragon-snow-mountain-cableway': ('玉龙雪山冰川公园大索道', '玉龙雪山大索道', 'jade dragon snow mountain glacier park cableway'),
}
# Canonical `pl_*` place_id bindings for the 11 ADR-0018 official-exclusive venues that do not
# auto-match by exact alias against `knowledge/places/*.v1.json`, closing 30/30 `place_ref` coverage
# (aligned byte-for-byte with iOS `LioV4AnswerBlockV2.swift`, `android-mvp-golden-alignment.v1.json`,
# `china_travel_8lang_synonyms.v1.json`, and `knowledge/places/lijiang.v1.json`).
_SUPPLEMENTARY_OFFICIAL_EXCLUSIVE_PLACE_IDS: Mapping[str, tuple[str, ...]] = {
    'beijing.mao-mausoleum': ('pl_bj_maozhuxi_jiniantang',),
    'beijing.tiananmen-rostrum': ('pl_bj_tiananmen',),
    'beijing.tiananmen-square': ('pl_bj_tiananmen_guangchang',),
    'deyang.sanxingdui-museum': ('pl_dy_sanxingdui_museum',),
    'nanjing.sun-yat-sen-mausoleum': ('pl_nj_zhongshanling',),
    'nanjing.nanjing-massacre-memorial': ('pl_nj_nanjing_massacre_memorial',),
    'xiamen.gulangyu-ferry': ('pl_xm_gulangyu', 'pl_xm_xiamen_w21t_lujiang_ferry'),
    'xiamen.xiamen-university': ('pl_xm_xiamen_university',),
    'hangzhou.zhejiang-provincial-museum': ('pl_hz_zhejiang_provincial_museum',),
    'shanghai.astronomy-museum': ('pl_sh_astronomy_museum',),
    'lijiang.jade-dragon-snow-mountain-cableway': ('pl_lj_jade_dragon_snow_mountain',),
    'macau.grand-prix-museum': ('pl_mo_macao_grand_prix_museum',),
}
_GATE_OR_TICKET_SUFFIXES: tuple[str, ...] = (
    '午门', '神武门', '东华门', '西华门', '正门', '南门', '北门', '东门', '西门',
    '入口', '出口', '检票口', '售票处', '门票', '预约', '本馆', '小寨馆',
    'gate', 'entrance', 'ticket', 'booking', 'meridian',
)


_CHINA_TZ = ZoneInfo('Asia/Shanghai')


def _china_today(reference_date: date | None = None) -> date:
    return reference_date if reference_date is not None else datetime.now(_CHINA_TZ).date()


def booking_rule_review_due(checked_on: str | None, review_days: int = 30) -> date | None:
    """First Beijing-calendar day on which a booking rule counts as stale (exact parity with cj_fact.attraction)."""
    if not isinstance(checked_on, str) or not checked_on.strip():
        return None
    try:
        checked = date.fromisoformat(checked_on.strip())
    except ValueError:
        return None
    if type(review_days) is not int or review_days < 1:
        return None
    return checked + timedelta(days=review_days)


def is_booking_rule_fresh(
    checked_on: str | None,
    review_days: int = 30,
    reference_date: date | None = None,
) -> bool:
    """True iff checked_on <= ref < checked_on + review_days (30-day staleness guard across fact & planner)."""
    if not isinstance(checked_on, str) or not checked_on.strip():
        return False
    try:
        checked = date.fromisoformat(checked_on.strip())
    except ValueError:
        return False
    if type(review_days) is not int or review_days < 1:
        return False
    ref = _china_today(reference_date)
    return checked <= ref < checked + timedelta(days=review_days)


@dataclass(frozen=True)
class OfficialExclusiveVenue:
    rule_id: str
    city_en: str
    city_zh: str
    name_en: str
    name_zh: str
    official_url: str
    official_channel_name_en: str
    official_channel_name_zh: str
    exclusive_hosts: frozenset[str]                  # unique hosts usable for bare host reverse-match
    allowed_official_hosts: frozenset[str]           # all official hosts valid for channel verification
    official_url_prefixes: tuple[tuple[str, str], ...]  # (canonical_host, normalized_path_prefix)
    aliases: tuple[str, ...]
    canonical_place_ids: tuple[str, ...] = ()
    window_days: int | None = None
    release_time: str | None = None
    checked_on: str | None = None
    review_days: int = 30

    def review_due_date(self) -> date | None:
        return booking_rule_review_due(self.checked_on, self.review_days)

    def is_rule_fresh(self, reference_date: date | None = None) -> bool:
        return is_booking_rule_fresh(self.checked_on, self.review_days, reference_date)


@dataclass(frozen=True)
class VenueChannelCandidate:
    """Candidate booking/link option presented to the neutrality gate (possibly commission-bearing)."""
    provider_id: str
    url: str
    label: str
    is_official: bool = False
    commission_rate: float = 0.0
    offers_sniping: bool = False
    offers_proxy_pay: bool = False
    base_rank_score: float = 0.0


@dataclass(frozen=True)
class NeutralChannelDecision:
    venue_id: str
    official_exclusive: bool
    allowed_channels: tuple[VenueChannelCandidate, ...]
    blocked_candidates: tuple[tuple[str, str], ...]
    commission_influence: float
    sold_out_guidance_zh: str | None = None
    sold_out_guidance_en: str | None = None
    sold_out_guidance_i18n: Mapping[str, str] | None = None
    booking_rule_stale: bool = False
    booking_rule_checked_on: str | None = None
    booking_rule_review_due: str | None = None
    booking_rule_review_days: int | None = None
    effective_release_time: str | None = None
    effective_window_days: int | None = None

    def sold_out_guidance(self, locale: str) -> str | None:
        loc = normalize_locale(locale)
        if self.sold_out_guidance_i18n and loc in self.sold_out_guidance_i18n:
            return self.sold_out_guidance_i18n[loc]
        return self.sold_out_guidance_zh if loc == 'zh' else self.sold_out_guidance_en


def _build_official_sold_out_guidance_i18n(
    venue: OfficialExclusiveVenue,
    *,
    rule_fresh: bool,
    guidance_zh: str,
    guidance_en: str,
) -> dict[str, str]:
    """Build 8-locale sold-out guidance so non-zh/en locales never silently fall back to English."""
    if rule_fresh:
        rel = venue.release_time or ''
        return {
            'zh': guidance_zh,
            'en': guidance_en,
            'fr': (
                f'{venue.name_en} se réserve uniquement via le canal officiel'
                + (f' (mise en vente quotidienne à {rel})' if rel else '')
                + '. En cas de complet, surveillez uniquement les remises en vente officielles ou choisissez un autre lieu vérifié dans la même ville ; n’utilisez jamais de revendeurs tiers.'
            ),
            'ja': (
                f'{venue.name_en}は公式チャネル限定の実名予約制です'
                + (f'（毎日 {rel} 発売）' if rel else '')
                + '。完売時は公式のキャンセル再販を確認するか、同市内の他の確認済みスポットをご検討ください。第三者の代行購入や転売は利用しないでください。'
            ),
            'ru': (
                f'{venue.name_en} бронируется только через официальный канал'
                + (f' (ежедневный старт продаж в {rel})' if rel else '')
                + '. Если билеты распроданы, следите только за официальными возвратами или выберите другое проверенное место в этом городе; не пользуйтесь посредниками.'
            ),
            'es': (
                f'{venue.name_en} solo admite reserva por el canal oficial'
                + (f' (salida diaria a las {rel})' if rel else '')
                + '. Si se agota, revisa solo devoluciones oficiales o elige otro lugar verificado en la misma ciudad; nunca uses revendedores.'
            ),
            'ko': (
                f'{venue.name_en}은(는) 공식 채널 실명 예약만 지원해요'
                + (f'(매일 {rel} 티켓 오픈)' if rel else '')
                + '. 매진 시 공식 취소표만 확인하거나 같은 도시의 다른 확인된 명소를 선택해 주세요. 제3자 대행이나 암표는 이용하지 마세요.'
            ),
            'de': (
                f'{venue.name_en} ist ausschließlich über den offiziellen Kanal buchbar'
                + (f' (tägliche Freigabe um {rel})' if rel else '')
                + '. Falls ausverkauft, prüfen Sie nur offizielle Rückgaben oder wählen Sie ein anderes geprüftes Ziel in derselben Stadt; nutzen Sie niemals Drittanbieter-Vermittler.'
            ),
        }
    return {
        'zh': guidance_zh,
        'en': guidance_en,
        'fr': (
            f'{venue.name_en} se réserve uniquement via le canal officiel ; les horaires de mise en vente nécessitent une vérification sur la page officielle. '
            'En cas de complet, surveillez uniquement les remises en vente officielles ou choisissez un autre lieu vérifié ; n’utilisez jamais de revendeurs tiers.'
        ),
        'ja': (
            f'{venue.name_en}は公式チャネル限定予約です。発売時刻は再確認対象のため公式ページで最新条件をご確認ください。'
            '完売時は公式のキャンセル再販か同市内の別スポットをご検討ください。第三者代行は利用しないでください。'
        ),
        'ru': (
            f'{venue.name_en} бронируется только через официальный канал; актуальное время старта продаж уточняйте на официальной странице. '
            'При отсутствии билетов следите только за официальными возвратами или выберите другое проверенное место; не пользуйтесь посредниками.'
        ),
        'es': (
            f'{venue.name_en} solo admite reserva por el canal oficial; comprueba el horario vigente de salida en la página oficial. '
            'Si está agotado, revisa solo devoluciones oficiales o elige otro lugar verificado; nunca uses revendedores.'
        ),
        'ko': (
            f'{venue.name_en}은(는) 공식 채널 전용 예약이에요. 예매 오픈 시각은 공식 페이지에서 최신 안내를 확인해 주세요. '
            '매진 시 공식 취소표만 확인하거나 같은 도시의 다른 확인된 명소를 선택해 주세요. 제3자 대행은 이용하지 마세요.'
        ),
        'de': (
            f'{venue.name_en} ist nur über den offiziellen Kanal buchbar; prüfen Sie die aktuellen Freigabezeiten direkt auf der offiziellen Seite. '
            'Falls ausverkauft, achten Sie nur auf offizielle Rückgaben oder wählen Sie ein anderes geprüftes Ziel; nutzen Sie niemals Drittanbieter.'
        ),
    }


def _build_official_sold_out_guidance(
    venue: OfficialExclusiveVenue,
    *,
    rule_fresh: bool,
) -> tuple[str, str]:
    """Build bilingual sold-out guidance, withholding stale release times past the 30-day review window."""
    if rule_fresh:
        release_hint_zh = f'（每日 {venue.release_time} 放票）' if venue.release_time else ''
        release_hint_en = f' (daily release at {venue.release_time})' if venue.release_time else ''
        guidance_zh = (
            f'{venue.name_zh}仅限官方渠道实名预约{release_hint_zh}，售罄时请仅关注官方退票回流或改选同城其他已核场馆，'
            '切勿使用第三方代抢、代付或黄牛渠道。'
        )
        guidance_en = (
            f'{venue.name_en} is official-channel only{release_hint_en}. If sold out, watch only official '
            'returns or choose another verified venue in the same city; never use third-party sniping or proxy pay.'
        )
        return guidance_zh, guidance_en

    checked_note_zh = (
        f'（上次核对：{venue.checked_on}，已超过 {venue.review_days} 天复核期）'
        if venue.checked_on
        else '（规则核对日期未确认）'
    )
    checked_note_en = (
        f' (last checked {venue.checked_on}, past the {venue.review_days}-day review window)'
        if venue.checked_on
        else ' (rule check date unverified)'
    )
    guidance_zh = (
        f'{venue.name_zh}仅限官方渠道实名预约；预约放票规则待复核{checked_note_zh}，暂不援引旧放票时刻，'
        '请以官方页面实时公布为准；售罄时请仅关注官方退票回流或改选同城其他已核场馆，切勿使用第三方代抢、代付或黄牛渠道。'
    )
    guidance_en = (
        f'{venue.name_en} is official-channel only; booking release times are due for review{checked_note_en} '
        'and prior release schedules are withheld—confirm live terms on the official page. If sold out, '
        'watch only official returns or choose another verified venue in the same city; never use third-party sniping or proxy pay.'
    )
    return guidance_zh, guidance_en


def _canon_host(url: str) -> str:
    try:
        host = (urlparse(url).hostname or '').casefold()
    except ValueError:
        return ''
    return host[4:] if host.startswith('www.') else host


def _norm_url_prefix(url: str) -> tuple[str, str] | None:
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or '').casefold()
    if not host:
        return None
    if host.startswith('www.'):
        host = host[4:]
    path = (parsed.path or '/').casefold()
    return host, path


def _norm_venue_text(text: str | None) -> str:
    if not text or not isinstance(text, str):
        return ''
    s = unicodedata.normalize('NFKC', text).casefold().strip()
    if s.startswith('the '):
        s = s[4:]
    return s.replace('’', "'")


def _strip_paren_suffix(text: str) -> str:
    return _PAREN_SUFFIX_RE.sub('', text).strip()


def _url_has_affiliate_params(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return True
    for k, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if k.casefold() in _AFFILIATE_PARAM_KEYS:
            return True
    decoded = unquote_plus(f'{parsed.path} {parsed.query} {parsed.fragment}').casefold()
    return any(marker in decoded for marker in _FORBIDDEN_SNIPING_MARKERS)


def _candidate_has_sniping_or_proxy(candidate: VenueChannelCandidate) -> bool:
    if candidate.offers_sniping or candidate.offers_proxy_pay:
        return True
    blob = f'{candidate.provider_id} {candidate.label} {unquote_plus(candidate.url)}'.casefold()
    return any(marker in blob for marker in _FORBIDDEN_SNIPING_MARKERS)


class OfficialExclusiveNeutralityGate:
    """Enforces zero-commission, official-only access for all 10 official-exclusive venues."""

    def __init__(self, venues: Sequence[OfficialExclusiveVenue]) -> None:
        self._venues: tuple[OfficialExclusiveVenue, ...] = tuple(venues)
        self._by_rule_id: dict[str, OfficialExclusiveVenue] = {v.rule_id: v for v in self._venues}
        self._by_place_id: dict[str, OfficialExclusiveVenue] = {}
        for v in self._venues:
            for pid in v.canonical_place_ids:
                self._by_place_id[pid] = v

    @classmethod
    def load_default(
        cls,
        booking_rules_path: Path = BOOKING_RULES_PATH,
        registry: CanonicalGeoRegistry | None = None,
    ) -> 'OfficialExclusiveNeutralityGate':
        raw = json.loads(booking_rules_path.read_text(encoding='utf-8'))
        rules = raw.get('rules') or []
        doc_review_days = int(raw.get('review_days', 30))

        # Pass 0: ADR-0018 fail-closed invariant — every rule must declare bool partner_links and official_only == (not partner_links).
        for idx, rule in enumerate(rules):
            rid = str(rule.get('id', f'rules[{idx}]')).strip()
            partner_links = rule.get('partner_links')
            official_only = rule.get('official_only')
            if (
                type(partner_links) is not bool
                or type(official_only) is not bool
                or official_only is not (not partner_links)
            ):
                raise ValueError(
                    f'ADR-0018 invariant violated for {rid}: '
                    f'official_only={official_only!r} must be bool equal to not partner_links={partner_links!r}'
                )

        # Pass 1: identify hosts shared across >1 booking rule (including partner_links=true rules!).
        host_rule_owners: dict[str, set[str]] = {}
        for rule in rules:
            rid = str(rule['id']).strip()
            urls = [rule['official_channel']['url'], *(rule.get('sources') or ())]
            for u in urls:
                chost = _canon_host(str(u))
                if chost:
                    host_rule_owners.setdefault(chost, set()).add(rid)
        shared_hosts = {
            h for h, owners in host_rule_owners.items() if len(owners) > 1
        } | set(_SHARED_OR_GENERIC_HOSTS)

        all_entities: Sequence[CanonicalGeoEntity] = (
            tuple(registry._entities.values()) if registry is not None else ()
        )
        venues: list[OfficialExclusiveVenue] = []
        for rule in rules:
            if not (rule['official_only'] is True and rule['partner_links'] is False):
                continue
            rule_id = str(rule['id']).strip()
            name_zh = str(rule['name']['zh']).strip()
            name_en = str(rule['name']['en']).strip()
            official = rule['official_channel']
            official_url = str(official['url']).strip()
            urls_for_rule = [official_url, *(str(u) for u in (rule.get('sources') or ()))]

            allowed_hosts: set[str] = set()
            exclusive_hosts: set[str] = set()
            url_prefixes: list[tuple[str, str]] = []
            for u in urls_for_rule:
                chost = _canon_host(u)
                if not chost:
                    continue
                allowed_hosts.add(chost)
                raw_host = (urlparse(u).hostname or '').casefold()
                if raw_host:
                    allowed_hosts.add(raw_host)
                if chost not in shared_hosts:
                    exclusive_hosts.add(chost)
                pref = _norm_url_prefix(u)
                if pref is not None and pref[1] not in ('', '/') and pref not in url_prefixes:
                    url_prefixes.append(pref)

            aliases = tuple(
                dict.fromkeys(
                    s for s in (name_zh, name_en, *(str(a).strip() for a in rule.get('aliases') or ())) if s
                )
            )
            norm_aliases = {_norm_venue_text(a) for a in aliases}
            matched_place_ids: set[str] = set(_SUPPLEMENTARY_OFFICIAL_EXCLUSIVE_PLACE_IDS.get(rule_id, ()))
            for entity in all_entities:
                e_names = {
                    _norm_venue_text(entity.name_zh),
                    _norm_venue_text(_strip_paren_suffix(entity.name_zh)),
                    _norm_venue_text(entity.name_en),
                    *(_norm_venue_text(a) for a in entity.aliases),
                }
                if (norm_aliases & e_names) or (entity.canonical_id in matched_place_ids):
                    matched_place_ids.add(entity.canonical_id)
                    if entity.official_url:
                        epref = _norm_url_prefix(entity.official_url)
                        if epref is not None and epref[1] not in ('', '/') and epref not in url_prefixes:
                            url_prefixes.append(epref)
            venues.append(
                OfficialExclusiveVenue(
                    rule_id=rule_id,
                    city_en=str(rule['city']['en']).strip(),
                    city_zh=str(rule['city']['zh']).strip(),
                    name_en=name_en,
                    name_zh=name_zh,
                    official_url=official_url,
                    official_channel_name_en=str(official['name']['en']).strip(),
                    official_channel_name_zh=str(official['name']['zh']).strip(),
                    exclusive_hosts=frozenset(exclusive_hosts),
                    allowed_official_hosts=frozenset(allowed_hosts),
                    official_url_prefixes=tuple(url_prefixes),
                    aliases=aliases,
                    canonical_place_ids=tuple(sorted(matched_place_ids)),
                    window_days=rule.get('window_days'),
                    release_time=rule.get('release_time'),
                    checked_on=str(rule.get('checked_on')).strip() if rule.get('checked_on') else None,
                    review_days=doc_review_days,
                )
            )
        if len(venues) != _EXPECTED_OFFICIAL_EXCLUSIVE_COUNT:
            raise ValueError(
                f'Expected {_EXPECTED_OFFICIAL_EXCLUSIVE_COUNT} official-exclusive venues '
                f'(partner_links=false), found {len(venues)}'
            )
        return cls(venues)

    @property
    def venues(self) -> tuple[OfficialExclusiveVenue, ...]:
        return self._venues

    @property
    def venue_ids(self) -> frozenset[str]:
        return frozenset(self._by_rule_id.keys())

    def _match_single_name(self, raw_name: str) -> OfficialExclusiveVenue | None:
        norm = _norm_venue_text(raw_name)
        if not norm:
            return None
        norm_base = _norm_venue_text(_strip_paren_suffix(raw_name))
        # Pass 1: exact normalized alias match (including stripping trailing parenthetical branch name)
        for v in self._venues:
            alias_set = {_norm_venue_text(alias) for alias in v.aliases}
            if norm in alias_set or (norm_base and norm_base in alias_set):
                return v
        # Pass 2: safe unambiguous sub-entrance match (e.g. "紫禁城午门", "Forbidden City Meridian Gate")
        # Never matches unrelated nearby cafés or homonymous cities ("故宫角楼咖啡", "沈阳故宫", "台北故宫博物院").
        for v in self._venues:
            prefixes = _UNAMBIGUOUS_SUBENTRANCE_PREFIXES.get(v.rule_id, ())
            for pref in prefixes:
                if norm.startswith(pref) and len(norm) > len(pref):
                    tail = norm[len(pref):].strip(' -·—:：/()（）')
                    if tail and any(tok in tail for tok in _GATE_OR_TICKET_SUFFIXES):
                        return v
        return None

    def _match_single_url(self, raw_url: str) -> OfficialExclusiveVenue | None:
        pref = _norm_url_prefix(raw_url)
        if pref is None:
            return None
        host, path = pref
        # 1. Exact exclusive host match (excludes shared hosts like shanghaimuseum.cn / english.beijing.gov.cn)
        for v in self._venues:
            if host in v.exclusive_hosts:
                return v
        # 2. Full (host, path_prefix) match for shared/generic hosts (e.g. visit-east vs visit-west!)
        for v in self._venues:
            for p_host, p_path in v.official_url_prefixes:
                if host == p_host and path.startswith(p_path):
                    return v
        return None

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
        """Match official-exclusive venue via rule_id, canonical_id, names/aliases, or exclusive/prefixed URLs."""
        if rule_id and rule_id in self._by_rule_id:
            return self._by_rule_id[rule_id]
        if canonical_id and canonical_id in self._by_place_id:
            return self._by_place_id[canonical_id]
        for candidate_name in (name, *names):
            if isinstance(candidate_name, str) and candidate_name.strip():
                matched = self._match_single_name(candidate_name)
                if matched is not None:
                    return matched
        for candidate_url in (destination_url, *urls):
            if isinstance(candidate_url, str) and candidate_url.strip():
                matched = self._match_single_url(candidate_url)
                if matched is not None:
                    return matched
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
        """Filter & rank channels neutrally; for the 10 official-exclusive venues ONLY official survives."""
        all_urls = [*(u for u in urls if u), *(c.url for c in candidates if c.url)]
        venue = self.match(
            rule_id=rule_id,
            canonical_id=canonical_id,
            name=name,
            names=names,
            urls=all_urls,
        )
        if venue is None:
            # Non-exclusive venues still block sniping/proxy-pay and ignore commission for ranking.
            kept: list[VenueChannelCandidate] = []
            blocked: list[tuple[str, str]] = []
            for cand in candidates:
                if _candidate_has_sniping_or_proxy(cand):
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
            if _candidate_has_sniping_or_proxy(cand):
                blocked_list.append((cand.provider_id, 'FORBIDDEN_SNIPING_OR_PROXY_PAY'))
            elif _url_has_affiliate_params(cand.url):
                blocked_list.append((cand.provider_id, 'FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM'))
            elif not cand.is_official or cand.commission_rate > 0.0:
                blocked_list.append((cand.provider_id, 'OFFICIAL_EXCLUSIVE_THIRD_PARTY_BLOCKED'))
            else:
                chost = _canon_host(cand.url)
                if chost not in venue.allowed_official_hosts:
                    blocked_list.append((cand.provider_id, 'NON_OFFICIAL_HOST_BLOCKED'))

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
        guidance_i18n: dict[str, str] | None = None
        if sold_out:
            guidance_zh, guidance_en = _build_official_sold_out_guidance(venue, rule_fresh=rule_fresh)
            guidance_i18n = _build_official_sold_out_guidance_i18n(
                venue, rule_fresh=rule_fresh, guidance_zh=guidance_zh, guidance_en=guidance_en
            )
        return NeutralChannelDecision(
            venue_id=venue.rule_id,
            official_exclusive=True,
            allowed_channels=(official_only,),
            blocked_candidates=tuple(blocked_list),
            commission_influence=0.0,
            sold_out_guidance_zh=guidance_zh,
            sold_out_guidance_en=guidance_en,
            sold_out_guidance_i18n=guidance_i18n,
            booking_rule_stale=not rule_fresh,
            booking_rule_checked_on=venue.checked_on,
            booking_rule_review_due=review_due.isoformat() if review_due is not None else None,
            booking_rule_review_days=venue.review_days,
            effective_release_time=venue.release_time if rule_fresh else None,
            effective_window_days=venue.window_days if rule_fresh else None,
        )

    def rank_venues_neutrally(
        self,
        venues: Sequence[tuple[str, float]],
        *,
        commission_rates: Mapping[str, float] | None = None,
    ) -> tuple[str, ...]:
        """Deterministic neutral venue ranking completely invariant to commission_rates."""
        _ = commission_rates
        return tuple(vid for vid, _ in sorted(venues, key=lambda pair: (-pair[1], pair[0])))


# ---------------------------------------------------------------------------
# Plan Projection Validation & Single-Source Verified Render
# ---------------------------------------------------------------------------

NodeKind = Literal['visit', 'dining', 'lodging', 'transit', 'compare']
PlanMode = Literal['single_city', 'multi_leg', 'compare']


@dataclass(frozen=True)
class PlanLegSpec:
    leg_no: int
    city_key: str
    days: tuple[int, ...]

    def __post_init__(self) -> None:
        if type(self.leg_no) is not int or self.leg_no < 1:
            raise ValueError(f'leg_no must be int >= 1, got {self.leg_no!r}')
        if not CITY_KEY_PATTERN.fullmatch(self.city_key):
            raise ValueError(f'invalid city_key: {self.city_key!r}')
        if not self.days or any(type(d) is not int or d < 1 for d in self.days):
            raise ValueError(f'days must be non-empty positive ints, got {self.days!r}')


@dataclass(frozen=True)
class PlanNodeSpec:
    node_id: str
    kind: NodeKind
    day: int
    slot: str
    leg_no: int | None = None
    canonical_id: str | None = None
    # Transit-only fields
    from_leg_no: int | None = None
    to_leg_no: int | None = None
    from_canonical_id: str | None = None
    to_canonical_id: str | None = None
    train_no: str | None = None
    train_evidence_verified: bool = False
    # Compare-only fields
    compare_city_keys: tuple[str, ...] = ()
    compare_canonical_ids: tuple[str, ...] = ()
    scheduled_as_visit: bool = False
    # Optional client/model claims cross-checked against authoritative registry
    claimed_city_key: str | None = None
    claimed_adcode: str | None = None
    geo_version: str | None = None
    # Guard against smuggling unverified free-text place mentions
    unverified_free_text: str | None = None
    # Optional candidate booking channels (checked by official-exclusive gate)
    channels: tuple[VenueChannelCandidate, ...] = ()
    sold_out: bool = False

    def __post_init__(self) -> None:
        if type(self.day) is not int or self.day < 1:
            raise ValueError(f'day must be int >= 1, got {self.day!r}')


@dataclass(frozen=True)
class PlanProjectionRequest:
    plan_id: str
    mode: PlanMode
    legs: tuple[PlanLegSpec, ...]
    nodes: tuple[PlanNodeSpec, ...]
    pace: str | None = None
    supplier_stream_broken: bool = False
    provider_error_day: int | None = None
    locale: str = 'zh'
    declared_gap_days: Mapping[int, Literal['rest', 'transfer']] = field(default_factory=dict)
    allow_fragment: bool = False
    reference_date: date | None = None


@dataclass(frozen=True)
class GeoViolation:
    code: str
    detail: str
    day: int | None = None
    leg_no: int | None = None
    node_id: str | None = None
    canonical_id: str | None = None


@dataclass(frozen=True)
class VerifiedPlanRender:
    """Single-Source Verified Render: all 6 surfaces generated solely from verified_entities."""
    plan_id: str
    locale: str
    geo_version: str
    verified_entity_ids: frozenset[str]
    title: str
    body_markdown: str
    map_markers: tuple[Mapping[str, Any], ...]
    alternatives: tuple[Mapping[str, Any], ...]
    share_card: Mapping[str, Any]
    offline_card: Mapping[str, Any]
    compare_panels: tuple[Mapping[str, Any], ...] = ()
    channel_decisions: Mapping[str, NeutralChannelDecision] = field(default_factory=dict)
    evidence_summary: Mapping[str, Any] = field(default_factory=dict)

    def all_rendered_text_surfaces(self) -> tuple[str, ...]:
        """Return every text-bearing surface for cross-channel leak auditing."""
        return (
            self.title,
            self.body_markdown,
            json.dumps(self.map_markers, ensure_ascii=False, sort_keys=True),
            json.dumps(self.alternatives, ensure_ascii=False, sort_keys=True),
            json.dumps(self.share_card, ensure_ascii=False, sort_keys=True),
            json.dumps(self.offline_card, ensure_ascii=False, sort_keys=True),
            json.dumps(self.compare_panels, ensure_ascii=False, sort_keys=True),
        )

    def user_visible_text_surfaces(self) -> tuple[str, ...]:
        """Return every user-visible display string (excluding machine ID metadata) for bare-code auditing."""
        surfaces: list[str] = [self.title, self.body_markdown]
        for card in (self.share_card, self.offline_card):
            if isinstance(card.get('title'), str):
                surfaces.append(card['title'])
            for st in card.get('stops') or ():
                if isinstance(st, Mapping):
                    for fld in ('name', 'name_zh', 'name_local', 'address_zh', 'district_zh'):
                        val = st.get(fld)
                        if isinstance(val, str) and val:
                            surfaces.append(val)
        for m in self.map_markers:
            val = m.get('name')
            if isinstance(val, str) and val:
                surfaces.append(val)
        for a in self.alternatives:
            val = a.get('name')
            if isinstance(val, str) and val:
                surfaces.append(val)
        for panel in self.compare_panels:
            for c_name in panel.get('cities') or ():
                if isinstance(c_name, str) and c_name:
                    surfaces.append(c_name)
            for ent in panel.get('entities') or ():
                if isinstance(ent, Mapping) and isinstance(ent.get('name'), str):
                    surfaces.append(ent['name'])
        for dec in self.channel_decisions.values():
            if dec.sold_out_guidance_zh:
                surfaces.append(dec.sold_out_guidance_zh)
            if dec.sold_out_guidance_en:
                surfaces.append(dec.sold_out_guidance_en)
        return tuple(surfaces)


@dataclass(frozen=True)
class PlanValidationResult:
    plan_id: str
    verified: bool
    verified_block_count: int
    violations: tuple[GeoViolation, ...]
    verified_entities: tuple[CanonicalGeoEntity, ...]
    rendered: VerifiedPlanRender | None
    emittable_blocks: tuple[Mapping[str, Any], ...]


_TITLE_TEMPLATES: Mapping[str, str] = {
    'zh': '{cities} {days}日行程',
    'en': '{cities} {days}-Day Itinerary',
    'ja': '{cities} {days}日間プラン',
    'ko': '{cities} {days}일 일정',
    'fr': 'Itinéraire {cities} ({days} jours)',
    'es': 'Itinerario de {days} días en {cities}',
    'ru': 'Маршрут {cities} на {days} дн.',
    'de': '{cities} {days}-Tage-Reiseplan',
}
_COMPARE_TITLE_TEMPLATES: Mapping[str, str] = {
    'zh': '目的地并列比较：{cities}',
    'en': 'Destination Comparison: {cities}',
    'ja': '目的地比較：{cities}',
    'ko': '도시 비교: {cities}',
    'fr': 'Comparaison : {cities}',
    'es': 'Comparación: {cities}',
    'ru': 'Сравнение направлений: {cities}',
    'de': 'Zielvergleich: {cities}',
}
_DAY_LABELS: Mapping[str, str] = {
    'zh': '第{day}天',
    'en': 'Day {day}',
    'ja': '{day}日目',
    'ko': '{day}일차',
    'fr': 'Jour {day}',
    'es': 'Día {day}',
    'ru': 'День {day}',
    'de': 'Tag {day}',
}
_SLOT_LABELS: Mapping[str, Mapping[str, str]] = {
    'zh': {
        'morning': '上午', 'lunch': '午餐', 'afternoon': '下午', 'dinner': '晚餐',
        'evening': '傍晚', 'night': '夜间', 'lodging': '住宿', 'intercity': '城际交通', 'compare': '比较',
    },
    'en': {
        'morning': 'Morning', 'lunch': 'Lunch', 'afternoon': 'Afternoon', 'dinner': 'Dinner',
        'evening': 'Evening', 'night': 'Night', 'lodging': 'Lodging', 'intercity': 'Intercity', 'compare': 'Compare',
    },
    'ja': {
        'morning': '午前', 'lunch': '昼食', 'afternoon': '午後', 'dinner': '夕食',
        'evening': '夕方', 'night': '夜', 'lodging': '宿泊', 'intercity': '都市間移動', 'compare': '比較',
    },
    'ko': {
        'morning': '오전', 'lunch': '점심', 'afternoon': '오후', 'dinner': '저녁 식사',
        'evening': '저녁', 'night': '야간', 'lodging': '숙소', 'intercity': '도시간 이동', 'compare': '비교',
    },
    'fr': {
        'morning': 'Matin', 'lunch': 'Déjeuner', 'afternoon': 'Après-midi', 'dinner': 'Dîner',
        'evening': 'Soirée', 'night': 'Nuit', 'lodging': 'Hébergement', 'intercity': 'Intercité', 'compare': 'Comparer',
    },
    'es': {
        'morning': 'Mañana', 'lunch': 'Almuerzo', 'afternoon': 'Tarde', 'dinner': 'Cena',
        'evening': 'Atardecer', 'night': 'Noche', 'lodging': 'Alojamiento', 'intercity': 'Interurbano', 'compare': 'Comparar',
    },
    'ru': {
        'morning': 'Утро', 'lunch': 'Обед', 'afternoon': 'День', 'dinner': 'Ужин',
        'evening': 'Вечер', 'night': 'Ночь', 'lodging': 'Отель', 'intercity': 'Межгород', 'compare': 'Сравнение',
    },
    'de': {
        'morning': 'Vormittag', 'lunch': 'Mittagessen', 'afternoon': 'Nachmittag', 'dinner': 'Abendessen',
        'evening': 'Abend', 'night': 'Nacht', 'lodging': 'Unterkunft', 'intercity': 'Fernverkehr', 'compare': 'Vergleich',
    },
}
_PACE_LABELS: Mapping[str, Mapping[str, str]] = {
    'zh': {'relaxed': '轻松节奏', 'balanced': '均衡节奏', 'packed': '紧凑节奏'},
    'en': {'relaxed': 'Relaxed pace', 'balanced': 'Balanced pace', 'packed': 'Packed pace'},
    'ja': {'relaxed': 'ゆったりペース', 'balanced': '標準ペース', 'packed': '充実ペース'},
    'ko': {'relaxed': '여유로운 일정', 'balanced': '균형 일정', 'packed': '알찬 일정'},
    'fr': {'relaxed': 'Rythme détendu', 'balanced': 'Rythme équilibré', 'packed': 'Rythme soutenu'},
    'es': {'relaxed': 'Ritmo tranquilo', 'balanced': 'Ritmo equilibrado', 'packed': 'Ritmo intenso'},
    'ru': {'relaxed': 'Спокойный темп', 'balanced': 'Сбалансированный темп', 'packed': 'Насыщенный темп'},
    'de': {'relaxed': 'Entspanntes Tempo', 'balanced': 'Ausgewogenes Tempo', 'packed': 'Dichtes Programm'},
}


_SLOT_CHRONO_RANK: Mapping[str, int] = {
    'morning': 0,
    'lunch': 1,
    'afternoon': 2,
    'dinner': 3,
    'evening': 4,
    'night': 5,
    'lodging': 6,
}

_GAP_DAY_LINES: Mapping[str, Mapping[str, str]] = {
    'zh': {'rest': '- [休整] 行程休整日', 'transfer': '- [中转] 跨城中转日'},
    'en': {'rest': '- [Rest] Scheduled rest day', 'transfer': '- [Transfer] Intercity transfer day'},
    'ja': {'rest': '- [休息] 休息日', 'transfer': '- [移動] 都市間移動日'},
    'ko': {'rest': '- [휴식] 일정 휴식일', 'transfer': '- [이동] 도시 간 이동일'},
    'fr': {'rest': '- [Repos] Journée de repos', 'transfer': '- [Transfert] Journée de transfert intercité'},
    'es': {'rest': '- [Descanso] Día de descanso', 'transfer': '- [Traslado] Día de traslado interurbano'},
    'ru': {'rest': '- [Отдых] День отдыха', 'transfer': '- [Переезд] День междугороднего переезда'},
    'de': {'rest': '- [Ruhetag] Geplanter Ruhetag', 'transfer': '- [Transfer] Intercity-Reisetag'},
}


def localized_city_name(city_key: str, locale: str = 'zh') -> str:
    """Return a localized user-visible display name for any GB/T 2260 city_key (NEVER leaks raw `CN_XXXXXX`)."""
    meta = CITY_META_BY_KEY.get(city_key)
    norm = normalize_locale(locale)
    if meta is not None:
        name = meta.names.get(norm) or meta.names.get('en') or meta.names.get('zh')
        if name and not find_raw_city_codes(name):
            return name
    return catalog_localized_city_name(city_key, norm)


def city_center_coords(city_key: str) -> tuple[float, float] | None:
    """Return approximate `(lat, lng)` center coordinates for a canonical city_key."""
    meta = CITY_META_BY_KEY.get(city_key)
    if meta is not None and meta.core_bbox is not None:
        return (
            round((meta.core_bbox[0] + meta.core_bbox[1]) / 2.0, 4),
            round((meta.core_bbox[2] + meta.core_bbox[3]) / 2.0, 4),
        )
    if meta is not None and meta.bbox is not None:
        return (
            round((meta.bbox[0] + meta.bbox[1]) / 2.0, 4),
            round((meta.bbox[2] + meta.bbox[3]) / 2.0, 4),
        )
    return catalog_city_center(city_key)


def _localized_city_name(city_key: str, locale: str) -> str:
    return localized_city_name(city_key, locale)


_UNVERIFIED_TRAIN_LABELS: Mapping[str, str] = {
    'zh': '（待核车次）',
    'en': ' (train schedule unverified)',
    'ja': '（列車番号未確認）',
    'ko': ' (열차편 미확인)',
    'fr': ' (horaires de train à vérifier)',
    'es': ' (horario de tren sin verificar)',
    'ru': ' (рейс поезда требует проверки)',
    'de': ' (Zugverbindung ungeprüft)',
}
_UNVERIFIED_HOURS_LABELS: Mapping[str, str] = {
    'zh': '（开放时间待核实）',
    'en': ' (hours unverified)',
    'ja': '（営業時間要確認）',
    'ko': ' (운영시간 미확인)',
    'fr': ' (horaires à vérifier)',
    'es': ' (horario sin verificar)',
    'ru': ' (часы работы требуют проверки)',
    'de': ' (Öffnungszeiten ungeprüft)',
}
_STALE_BOOKING_LABELS: Mapping[str, str] = {
    'zh': '（预约规则已超复核期，请查官方实时放票）',
    'en': ' (booking rule due for review; check official channel)',
    'ja': '（予約ルール要再確認・公式窓口でご確認ください）',
    'ko': ' (예약 규칙 재확인 필요·공식 채널 확인)',
    'fr': ' (règles de réservation à vérifier sur le canal officiel)',
    'es': ' (reglas de reserva pendientes de revisión; consulte el canal oficial)',
    'ru': ' (правила бронирования требуют проверки на официальном сайте)',
    'de': ' (Buchungsregeln prüfbedürftig; offizielle Seite prüfen)',
}


def _aggregate_dimension(grades: Sequence[str], *, verified_val: str = 'verified') -> str:
    if not grades:
        return 'not_applicable'
    uniq = set(grades)
    if uniq == {verified_val}:
        return verified_val
    if 'stale' in uniq:
        return 'stale'
    if verified_val in uniq:
        return 'partial_unverified'
    if len(uniq) == 1:
        return next(iter(uniq))
    return 'partial_unverified'


def render_verified_plan(
    proposal: PlanProjectionRequest,
    verified_node_entities: Sequence[tuple[PlanNodeSpec, tuple[CanonicalGeoEntity, ...]]],
    registry: CanonicalGeoRegistry,
    channel_decisions: Mapping[str, NeutralChannelDecision],
    *,
    reference_date: date | None = None,
    booking_meta_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    hours_by_id: Mapping[str, str | None] | None = None,
) -> VerifiedPlanRender:
    """Single-Source Verified Render: produce title/body/map/alternatives/share/offline solely from verified entities.

    Defense-in-depth: strictly resolves `node.slot` and `proposal.pace` through closed allowlist
    localized tables and validates `node.train_no` against `TRAIN_NO_PATTERN` — never interpolating
    raw untrusted strings or bare `CN_XXXXXX` codes.
    """
    locale = normalize_locale(proposal.locale)
    slot_table = _SLOT_LABELS[locale]
    pace_table = _PACE_LABELS[locale]
    ref_day = _china_today(reference_date if reference_date is not None else proposal.reference_date)
    booking_lookup = booking_meta_by_id or {}
    hours_lookup = hours_by_id or {}

    if proposal.pace is not None and proposal.pace not in ALLOWED_PACES:
        raise ValueError(f'unallowed pace value in render_verified_plan: {proposal.pace!r}')

    ordered_leg_city_keys = tuple(leg.city_key for leg in proposal.legs)
    unique_leg_city_keys = tuple(dict.fromkeys(ordered_leg_city_keys))
    cities_str = ' → '.join(_localized_city_name(ck, locale) for ck in ordered_leg_city_keys)
    all_days = sorted({d for leg in proposal.legs for d in leg.days} | set(proposal.declared_gap_days.keys()))
    total_days = (max(all_days) - min(all_days) + 1) if (proposal.mode != 'compare' and all_days) else len(all_days)

    if proposal.mode == 'compare':
        compare_keys = tuple(
            dict.fromkeys(
                ck
                for node, _ in verified_node_entities
                if node.kind == 'compare'
                for ck in node.compare_city_keys
            )
        ) or unique_leg_city_keys
        compare_str = ' vs '.join(_localized_city_name(ck, locale) for ck in compare_keys)
        title = _COMPARE_TITLE_TEMPLATES[locale].format(cities=compare_str)
    else:
        title = _TITLE_TEMPLATES[locale].format(cities=cities_str, days=max(total_days, 1))

    verified_by_id: dict[str, CanonicalGeoEntity] = {}
    day_line_items: dict[int, list[tuple[tuple[int, int, int, int], str]]] = {}
    map_markers: list[dict[str, Any]] = []
    compare_panels: list[dict[str, Any]] = []
    seen_marker_keys: set[tuple[str, int | None]] = set()
    legs_by_no = {leg.leg_no: leg for leg in proposal.legs}
    node_evidence: dict[str, dict[str, Any]] = {}
    place_grades: list[str] = []
    hours_grades: list[str] = []
    booking_grades: list[str] = []
    transit_grades: list[str] = []

    for seq_idx, (node, ents) in enumerate(verified_node_entities):
        if node.slot not in ALLOWED_SLOTS:
            raise ValueError(f'unallowed slot value in render_verified_plan: {node.slot!r}')
        slot_label = slot_table[node.slot]

        for ent in ents:
            verified_by_id[ent.canonical_id] = ent
        if node.kind == 'compare':
            compare_panels.append({
                'node_id': node.node_id,
                'compare_city_keys': list(node.compare_city_keys),
                'cities': [_localized_city_name(ck, locale) for ck in node.compare_city_keys],
                'entities': [
                    {
                        'canonical_id': e.canonical_id,
                        'city_key': e.city_key,
                        'name': e.localized_name(locale),
                    }
                    for e in ents
                ],
                'playable': False,
            })
            node_evidence[node.node_id] = {
                'kind': 'compare',
                'place': 'verified',
            }
            continue
        if node.kind == 'transit' and len(ents) == 2:
            src, dst = ents
            src_city_label = _localized_city_name(src.city_key, locale)
            dst_city_label = _localized_city_name(dst.city_key, locale)
            line = (
                f'- [{slot_label}] {src.localized_name(locale)} ({src_city_label}) -> '
                f'{dst.localized_name(locale)} ({dst_city_label})'
            )
            if node.train_no and node.train_evidence_verified:
                if not TRAIN_NO_PATTERN.fullmatch(node.train_no):
                    raise ValueError(f'invalid train_no in render_verified_plan: {node.train_no!r}')
                line += f' [{node.train_no}]'
                transit_grade = 'verified'
            else:
                # Hub endpoints are verified, but train schedule / number is NOT verified: never claim verified timetable!
                line += _UNVERIFIED_TRAIN_LABELS[locale]
                transit_grade = 'hub_only_unverified_train'
            transit_grades.append(transit_grade)
            hub_place_grade = (
                'verified'
                if (src.coord_status == 'verified' and dst.coord_status == 'verified')
                else 'place_verified_coords_unverified'
            )
            place_grades.append(hub_place_grade)
            node_evidence[node.node_id] = {
                'kind': 'transit',
                'place': hub_place_grade,
                'intercity_transit': transit_grade,
                'train_no': node.train_no if transit_grade == 'verified' else None,
            }
            # Place transit strictly at the seam between from_leg_no and to_leg_no!
            # - Same-day or end-of-src-leg: sort key (from_leg_no, 1, 99, seq_idx) sits right AFTER
            #   from_leg_no's visits (from_leg_no, 0, ...) and BEFORE to_leg_no's visits (to_leg_no, 0, ...).
            # - Start-of-dst-leg (only dst_leg on this day): sort key (to_leg_no, -1, 0, seq_idx) sits BEFORE dst_leg.
            src_leg = legs_by_no.get(node.from_leg_no or 0)
            if src_leg is not None and node.day in src_leg.days:
                sort_key = (node.from_leg_no or 0, 1, 99, seq_idx)
            else:
                sort_key = (node.to_leg_no or (node.from_leg_no or 0), -1, 0, seq_idx)
            day_line_items.setdefault(node.day, []).append((sort_key, line))
            for ep in (src, dst):
                mkey = (ep.canonical_id, ep.leg_no)
                if mkey not in seen_marker_keys:
                    seen_marker_keys.add(mkey)
                    map_markers.append({
                        'canonical_id': ep.canonical_id,
                        'city_key': ep.city_key,
                        'adcode': ep.adcode,
                        'leg_no': ep.leg_no,
                        'name': ep.localized_name(locale),
                        'lat': ep.lat,
                        'lng': ep.lng,
                        'coord_status': ep.coord_status,
                        'taxi_destination_allowed': ep.taxi_destination_allowed,
                        'kind': 'transit',
                    })
            continue

        # visit / dining / lodging
        ent = ents[0]
        decision = channel_decisions.get(node.node_id)
        bmeta = booking_lookup.get(ent.canonical_id)
        hours_val = hours_lookup.get(ent.canonical_id, ent.hours_zh)
        has_hours = isinstance(hours_val, str) and bool(hours_val.strip())
        hours_grade = 'verified' if has_hours else 'unverified'
        hours_grades.append(hours_grade)

        place_grade = 'verified' if ent.coord_status == 'verified' else 'place_verified_coords_unverified'
        place_grades.append(place_grade)

        booking_rule_id: str | None = None
        booking_rule_stale = False
        booking_rule_checked_on: str | None = None
        if decision is not None and decision.official_exclusive:
            booking_rule_id = decision.venue_id
            booking_rule_stale = decision.booking_rule_stale
            booking_rule_checked_on = decision.booking_rule_checked_on
            booking_grade = 'stale' if booking_rule_stale else 'verified'
        elif bmeta is not None and bmeta.get('rule_id'):
            booking_rule_id = str(bmeta['rule_id'])
            booking_rule_checked_on = bmeta.get('checked_on')
            review_days = int(bmeta.get('review_days') or 30)
            booking_rule_stale = not is_booking_rule_fresh(booking_rule_checked_on, review_days, ref_day)
            booking_grade = 'stale' if booking_rule_stale else 'verified'
        elif bmeta is not None and bmeta.get('has_place_booking_fact'):
            booking_grade = 'verified'
        else:
            booking_grade = 'unverified'
        booking_grades.append(booking_grade)

        node_evidence[node.node_id] = {
            'kind': node.kind,
            'canonical_id': ent.canonical_id,
            'place': place_grade,
            'coord_status': ent.coord_status,
            'taxi_destination_allowed': ent.taxi_destination_allowed,
            'hours': hours_grade,
            'booking': booking_grade,
            'booking_rule_id': booking_rule_id,
            'booking_rule_stale': booking_rule_stale,
            'booking_rule_checked_on': booking_rule_checked_on,
        }

        entry_line = f'- [{slot_label}] {ent.localized_name(locale)}'
        # Only append Chinese district suffix on zh locale (P2-2: keep non-zh prose clean)
        if locale == 'zh' and ent.district_zh:
            entry_line += f' ({ent.district_zh})'
        if hours_grade == 'unverified' and node.kind in ('visit', 'dining'):
            entry_line += _UNVERIFIED_HOURS_LABELS[locale]
        if decision is not None and decision.allowed_channels:
            entry_line += f' | {decision.allowed_channels[0].url}'
        guidance = (
            decision.sold_out_guidance(locale)
            if (decision is not None and node.sold_out)
            else None
        )
        if guidance:
            entry_line += f' — {guidance}'
        elif booking_grade == 'stale':
            entry_line += _STALE_BOOKING_LABELS[locale]
        slot_rank = _SLOT_CHRONO_RANK.get(node.slot, 50)
        day_line_items.setdefault(node.day, []).append(((node.leg_no or 0, 0, slot_rank, seq_idx), entry_line))
        mkey = (ent.canonical_id, ent.leg_no)
        if mkey not in seen_marker_keys:
            seen_marker_keys.add(mkey)
            map_markers.append({
                'canonical_id': ent.canonical_id,
                'city_key': ent.city_key,
                'adcode': ent.adcode,
                'leg_no': ent.leg_no,
                'name': ent.localized_name(locale),
                'lat': ent.lat,
                'lng': ent.lng,
                'coord_status': ent.coord_status,
                'taxi_destination_allowed': ent.taxi_destination_allowed,
                'kind': node.kind,
            })

    # Include explicit localized lines for any declared rest/transfer gap days that have no transit line yet
    gap_templates = _GAP_DAY_LINES[locale]
    for gap_day, gap_kind in sorted(proposal.declared_gap_days.items()):
        if gap_day not in day_line_items and gap_kind in gap_templates:
            day_line_items[gap_day] = [((0, 0, 0, 0), gap_templates[gap_kind])]

    body_parts: list[str] = [f'# {title}']
    if proposal.pace is not None:
        # Render localized closed-enum pace label only (never raw untrusted text or internal `pace=` debug tokens)
        body_parts.append(pace_table[proposal.pace])
    for day in sorted(day_line_items.keys()):
        body_parts.append(f'## {_DAY_LABELS[locale].format(day=day)}')
        ordered_lines = [line for _, line in sorted(day_line_items[day], key=lambda item: item[0])]
        body_parts.extend(ordered_lines)
    if compare_panels:
        for panel in compare_panels:
            body_parts.append('## ' + ' vs '.join(panel['cities']))
    body_markdown = '\n'.join(body_parts)

    # Alternatives: strictly verified same-city backup entities from registry (excluding already chosen).
    used_ids = set(verified_by_id.keys())
    alternatives: list[dict[str, Any]] = []
    for ck in unique_leg_city_keys:
        if proposal.mode == 'compare':
            break
        candidates = [
            e for e in registry.by_city(ck)
            if e.canonical_id not in used_ids and e.category in ('attraction', 'food') and e.belongs_to_city(ck)
        ]
        for alt in candidates[:2]:
            verified_by_id[alt.canonical_id] = alt
            alternatives.append({
                'canonical_id': alt.canonical_id,
                'city_key': alt.city_key,
                'adcode': alt.adcode,
                'name': alt.localized_name(locale),
                'category': alt.category,
            })

    share_stops = [
        {
            'canonical_id': m['canonical_id'],
            'city_key': m['city_key'],
            'name': m['name'],
            'leg_no': m['leg_no'],
        }
        for m in map_markers
    ]
    share_card = {
        'title': title,
        'locale': locale,
        'city_keys': list(ordered_leg_city_keys),
        'stops': share_stops,
        'alternatives': [a['canonical_id'] for a in alternatives],
    }
    offline_stops = []
    for m in map_markers:
        ent = verified_by_id[m['canonical_id']]
        offline_stops.append({
            'canonical_id': ent.canonical_id,
            'city_key': ent.city_key,
            'adcode': ent.adcode,
            'name_zh': ent.name_zh,
            'name_local': ent.localized_name(locale),
            'address_zh': ent.address_zh,
            'district_zh': ent.district_zh,
            'coord_status': ent.coord_status,
            'taxi_destination_allowed': ent.taxi_destination_allowed,
        })
    offline_card = {
        'title': title,
        'locale': locale,
        'stops': offline_stops,
    }

    place_dim = (
        'not_applicable'
        if not place_grades
        else ('verified' if all(g == 'verified' for g in place_grades) else 'partial_unverified_coords')
    )
    if not transit_grades:
        transit_dim = 'not_applicable'
    elif all(g == 'verified' for g in transit_grades):
        transit_dim = 'verified'
    elif all(g == 'hub_only_unverified_train' for g in transit_grades):
        transit_dim = 'hub_only_unverified_train'
    else:
        transit_dim = 'partial_unverified_train'

    evidence_summary = {
        'reference_date': ref_day.isoformat(),
        'dimensions': {
            'place': place_dim,
            'hours': _aggregate_dimension(hours_grades),
            'booking': _aggregate_dimension(booking_grades),
            'intercity_transit': transit_dim,
        },
        'nodes': node_evidence,
    }

    return VerifiedPlanRender(
        plan_id=proposal.plan_id,
        locale=locale,
        geo_version=registry.geo_version,
        verified_entity_ids=frozenset(verified_by_id.keys()),
        title=title,
        body_markdown=body_markdown,
        map_markers=tuple(map_markers),
        alternatives=tuple(alternatives),
        share_card=share_card,
        offline_card=offline_card,
        compare_panels=tuple(compare_panels),
        channel_decisions=dict(channel_decisions),
        evidence_summary=evidence_summary,
    )


def validate_plan_projection(
    proposal: PlanProjectionRequest,
    registry: CanonicalGeoRegistry,
    *,
    official_gate: OfficialExclusiveNeutralityGate | None = None,
    reference_date: date | None = None,
    booking_meta_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    hours_by_id: Mapping[str, str | None] | None = None,
) -> PlanValidationResult:
    """Validate an entire plan atomically under VERIFY_BEFORE_EMIT before rendering a single block."""
    violations: list[GeoViolation] = []
    gate = official_gate if official_gate is not None else OfficialExclusiveNeutralityGate.load_default(registry=registry)
    effective_ref_date = reference_date if reference_date is not None else proposal.reference_date

    # 1. Supplier / tool stream health gate (Case #24)
    if proposal.supplier_stream_broken:
        violations.append(
            GeoViolation(
                code='SUPPLIER_STREAM_BROKEN',
                day=proposal.provider_error_day,
                detail='Upstream supplier stream disconnected before full-plan verification completed.',
            )
        )

    # 1b. Closed-enum pace & opaque plan_id validation (P0-2: prevents free-text smuggling)
    if not isinstance(proposal.plan_id, str) or not OPAQUE_ID_PATTERN.fullmatch(proposal.plan_id):
        violations.append(
            GeoViolation(
                code='INVALID_PLAN_ID_FORMAT',
                detail=f'plan_id must be a compact opaque identifier, got {proposal.plan_id!r}.',
            )
        )
    if proposal.pace is not None and proposal.pace not in ALLOWED_PACES:
        violations.append(
            GeoViolation(
                code='INVALID_PACE_ENUM',
                detail=f'Pace must be one of {sorted(ALLOWED_PACES)}, got {proposal.pace!r}.',
            )
        )

    # 2. Validate leg numbering & coverage
    legs_by_no: dict[int, PlanLegSpec] = {}
    if not proposal.legs:
        violations.append(GeoViolation(code='EMPTY_LEGS', detail='Plan must declare at least one leg.'))
    else:
        expected_leg_no = 1
        for leg in proposal.legs:
            if leg.leg_no != expected_leg_no:
                violations.append(
                    GeoViolation(
                        code='NON_SEQUENTIAL_LEG_NO',
                        leg_no=leg.leg_no,
                        detail=f'Expected sequential leg_no {expected_leg_no}, got {leg.leg_no}.',
                    )
                )
            if proposal.mode == 'single_city' and len(proposal.legs) > 1:
                violations.append(
                    GeoViolation(
                        code='SINGLE_CITY_MULTIPLE_LEGS',
                        leg_no=leg.leg_no,
                        detail='single_city mode must have exactly one leg.',
                    )
                )
            legs_by_no[leg.leg_no] = leg
            expected_leg_no += 1

    # 2b. Single-Calendar Hard Timeline Validation (WS-1 P13–P19)
    valid_gap_days: dict[int, Literal['rest', 'transfer']] = {}
    if proposal.legs:
        all_leg_days_set = {d for leg in proposal.legs for d in leg.days}
        # Validate declared_gap_days (`rest` / `transfer`)
        for raw_d, raw_kind in proposal.declared_gap_days.items():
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
                and proposal.mode != 'compare'
                and not any(
                    proposal.legs[i].days[-1] < raw_d < proposal.legs[i + 1].days[0]
                    for i in range(len(proposal.legs) - 1)
                )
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

        # Per-leg duplicate / unsorted day guard (`P17`)
        for leg in proposal.legs:
            if len(set(leg.days)) != len(leg.days) or list(leg.days) != sorted(leg.days):
                violations.append(
                    GeoViolation(
                        code='LEG_DUPLICATE_OR_UNSORTED_DAYS',
                        leg_no=leg.leg_no,
                        day=leg.days[0],
                        detail=f'Leg {leg.leg_no} days must be strictly increasing without duplicates, got {leg.days!r}.',
                    )
                )

        if proposal.mode != 'compare':
            # Whole itinerary must start at Day 1 unless explicitly marked as fragment (`P18`)
            min_day = min(all_leg_days_set | set(valid_gap_days.keys()))
            if not proposal.allow_fragment and (proposal.legs[0].days[0] != 1 or min_day != 1):
                violations.append(
                    GeoViolation(
                        code='ITINERARY_MUST_START_AT_DAY_1',
                        leg_no=proposal.legs[0].leg_no,
                        day=proposal.legs[0].days[0],
                        detail=(
                            f'Whole itinerary must start at Day 1 (leg 1 starts at Day {proposal.legs[0].days[0]}). '
                            'Pass allow_fragment=True only for explicit single-day excerpts.'
                        ),
                    )
                )
            # Chronological leg order must agree with route order (`P14`)
            for idx in range(len(proposal.legs) - 1):
                cur_leg = proposal.legs[idx]
                nxt_leg = proposal.legs[idx + 1]
                if cur_leg.days[-1] > nxt_leg.days[0]:
                    violations.append(
                        GeoViolation(
                            code='LEG_DATES_OUT_OF_CHRONOLOGICAL_ORDER',
                            leg_no=nxt_leg.leg_no,
                            day=nxt_leg.days[0],
                            detail=(
                                f'Leg {cur_leg.leg_no} ends on Day {cur_leg.days[-1]} which is after '
                                f'leg {nxt_leg.leg_no} starts on Day {nxt_leg.days[0]}.'
                            ),
                        )
                    )
            # Contiguous single calendar 1..D with no undeclared missing travel days (`P15`)
            covered_days = all_leg_days_set | set(valid_gap_days.keys())
            span_start = 1 if not proposal.allow_fragment else min(covered_days)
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

    # 3. Validate every node across ALL days before emitting anything
    if not proposal.nodes:
        violations.append(GeoViolation(code='EMPTY_NODES', detail='Plan must include at least one node.'))
    verified_node_entities: list[tuple[PlanNodeSpec, tuple[CanonicalGeoEntity, ...]]] = []
    channel_decisions: dict[str, NeutralChannelDecision] = {}

    for node in proposal.nodes:
        # Reject free-text place smuggling via node_id, unverified_free_text, or invalid slot enum (P0-2)
        if not isinstance(node.node_id, str) or not OPAQUE_ID_PATTERN.fullmatch(node.node_id):
            violations.append(
                GeoViolation(
                    code='INVALID_NODE_ID_FORMAT',
                    day=node.day,
                    leg_no=node.leg_no,
                    detail=f'node_id must be a compact opaque identifier, got {node.node_id!r}.',
                )
            )
            continue
        if node.unverified_free_text and node.unverified_free_text.strip():
            violations.append(
                GeoViolation(
                    code='UNVERIFIED_FREE_TEXT_FORBIDDEN',
                    day=node.day,
                    leg_no=node.leg_no,
                    node_id=node.node_id,
                    detail='Free-text place injection outside canonical entity projection is forbidden.',
                )
            )
            continue
        if node.slot not in ALLOWED_SLOTS:
            violations.append(
                GeoViolation(
                    code='INVALID_SLOT_ENUM',
                    day=node.day,
                    leg_no=node.leg_no,
                    node_id=node.node_id,
                    detail=f'Slot must be one of {sorted(ALLOWED_SLOTS)}, got {node.slot!r}.',
                )
            )
            continue

        # Compare mode strictly rejects ALL non-compare nodes, including transit (P1-4)
        if proposal.mode == 'compare' and node.kind != 'compare':
            violations.append(
                GeoViolation(
                    code='NON_COMPARE_NODE_IN_COMPARE_MODE',
                    day=node.day,
                    leg_no=node.leg_no,
                    node_id=node.node_id,
                    canonical_id=node.canonical_id,
                    detail=f'Compare mode forbids {node.kind!r} nodes; only side-by-side compare slots allowed.',
                )
            )
            continue

        if node.kind == 'compare':
            if node.scheduled_as_visit or proposal.mode != 'compare':
                violations.append(
                    GeoViolation(
                        code='COMPARE_SLOT_CANNOT_BE_PLAYABLE',
                        day=node.day,
                        leg_no=node.leg_no,
                        node_id=node.node_id,
                        detail='Compare slots can only appear in parallel comparison mode, never as playable stops.',
                    )
                )
                continue
            if len(node.compare_city_keys) < 1:
                violations.append(
                    GeoViolation(
                        code='COMPARE_SLOT_EMPTY',
                        node_id=node.node_id,
                        detail='Compare node must reference at least one canonical city_key.',
                    )
                )
                continue
            resolved_cmp: list[CanonicalGeoEntity] = []
            cmp_ok = True
            for ck in node.compare_city_keys:
                if not CITY_KEY_PATTERN.fullmatch(ck):
                    violations.append(
                        GeoViolation(
                            code='INVALID_COMPARE_CITY_KEY',
                            node_id=node.node_id,
                            detail='Compare node contains an invalid city key format.',
                        )
                    )
                    cmp_ok = False
            for cid in node.compare_canonical_ids:
                ent = registry.get(cid)
                if ent is None:
                    violations.append(
                        GeoViolation(
                            code='UNREGISTERED_CANONICAL_ID',
                            node_id=node.node_id,
                            canonical_id=cid,
                            detail=f'Compare entity {cid!r} not in canonical registry.',
                        )
                    )
                    cmp_ok = False
                elif not any(ent.belongs_to_city(ck) for ck in node.compare_city_keys):
                    target_names = ', '.join(localized_city_name(ck, proposal.locale) for ck in node.compare_city_keys)
                    violations.append(
                        GeoViolation(
                            code='COMPARE_ENTITY_CITY_MISMATCH',
                            node_id=node.node_id,
                            canonical_id=cid,
                            detail=f'Compare entity {cid!r} does not belong to target cities ({target_names}).',
                        )
                    )
                    cmp_ok = False
                else:
                    resolved_cmp.append(ent)
            if cmp_ok:
                verified_node_entities.append((node, tuple(resolved_cmp)))
            continue

        if node.kind == 'transit':
            if node.from_leg_no is None or node.to_leg_no is None:
                violations.append(
                    GeoViolation(
                        code='TRANSIT_MISSING_LEGS',
                        day=node.day,
                        node_id=node.node_id,
                        detail='Intercity transit node must specify from_leg_no and to_leg_no.',
                    )
                )
                continue
            if node.to_leg_no != node.from_leg_no + 1:
                violations.append(
                    GeoViolation(
                        code='TRANSIT_NON_ADJACENT_LEGS',
                        day=node.day,
                        node_id=node.node_id,
                        detail=f'Transit must connect adjacent legs, got {node.from_leg_no} -> {node.to_leg_no}.',
                    )
                )
                continue
            src_leg = legs_by_no.get(node.from_leg_no)
            dst_leg = legs_by_no.get(node.to_leg_no)
            if src_leg is None or dst_leg is None:
                violations.append(
                    GeoViolation(
                        code='TRANSIT_UNKNOWN_LEG',
                        day=node.day,
                        node_id=node.node_id,
                        detail='Transit references undefined leg_no.',
                    )
                )
                continue
            declared_transfer_between = {
                d for d, kind in valid_gap_days.items()
                if kind == 'transfer' and src_leg.days[-1] < d < dst_leg.days[0]
            }
            if node.day not in src_leg.days and node.day not in dst_leg.days and node.day not in declared_transfer_between:
                violations.append(
                    GeoViolation(
                        code='TRANSIT_DAY_OUTSIDE_ADJACENT_LEGS',
                        day=node.day,
                        node_id=node.node_id,
                        detail=(
                            f'Transit day {node.day} must fall in adjacent leg {src_leg.leg_no} '
                            f'({src_leg.days}) or leg {dst_leg.leg_no} ({dst_leg.days}).'
                        ),
                    )
                )
                continue
            if (
                proposal.mode != 'compare'
                and node.day != src_leg.days[-1]
                and node.day != dst_leg.days[0]
                and node.day not in declared_transfer_between
            ):
                violations.append(
                    GeoViolation(
                        code='TRANSIT_NOT_AT_LEG_SEAM',
                        day=node.day,
                        node_id=node.node_id,
                        detail=(
                            f'Transit day {node.day} between leg {src_leg.leg_no} ({src_leg.days}) and '
                            f'leg {dst_leg.leg_no} ({dst_leg.days}) must sit at the leg seam.'
                        ),
                    )
                )
                continue
            src_ent = registry.get(node.from_canonical_id or '')
            dst_ent = registry.get(node.to_canonical_id or '')
            if src_ent is None or dst_ent is None:
                violations.append(
                    GeoViolation(
                        code='TRANSIT_UNREGISTERED_ENDPOINT',
                        day=node.day,
                        node_id=node.node_id,
                        detail='Transit endpoints must both be registered canonical entities.',
                    )
                )
                continue
            if not src_ent.belongs_to_city(src_leg.city_key):
                src_ent_city = localized_city_name(src_ent.city_key, proposal.locale)
                src_leg_city = localized_city_name(src_leg.city_key, proposal.locale)
                violations.append(
                    GeoViolation(
                        code='TRANSIT_ORIGIN_CITY_MISMATCH',
                        day=node.day,
                        leg_no=src_leg.leg_no,
                        node_id=node.node_id,
                        canonical_id=src_ent.canonical_id,
                        detail=f'Transit origin {src_ent.canonical_id} ({src_ent_city}) != leg {src_leg.leg_no} ({src_leg_city}).',
                    )
                )
                continue
            if not dst_ent.belongs_to_city(dst_leg.city_key):
                dst_ent_city = localized_city_name(dst_ent.city_key, proposal.locale)
                dst_leg_city = localized_city_name(dst_leg.city_key, proposal.locale)
                violations.append(
                    GeoViolation(
                        code='TRANSIT_DEST_CITY_MISMATCH',
                        day=node.day,
                        leg_no=dst_leg.leg_no,
                        node_id=node.node_id,
                        canonical_id=dst_ent.canonical_id,
                        detail=f'Transit destination {dst_ent.canonical_id} ({dst_ent_city}) != leg {dst_leg.leg_no} ({dst_leg_city}).',
                    )
                )
                continue
            if node.train_no is not None:
                if not isinstance(node.train_no, str) or not TRAIN_NO_PATTERN.fullmatch(node.train_no):
                    violations.append(
                        GeoViolation(
                            code='INVALID_TRAIN_NO_FORMAT',
                            day=node.day,
                            node_id=node.node_id,
                            detail=f'train_no must match ^[GDCZTKYLDS][0-9]{{1,4}}$, got {node.train_no!r}.',
                        )
                    )
                    continue
                if not node.train_evidence_verified:
                    violations.append(
                        GeoViolation(
                            code='UNVERIFIED_TRAIN_FABRICATION',
                            day=node.day,
                            node_id=node.node_id,
                            detail=f'Unverified train number {node.train_no!r} must not be fabricated.',
                        )
                    )
                    continue
            verified_node_entities.append(
                (node, (src_ent.with_leg(src_leg.leg_no), dst_ent.with_leg(dst_leg.leg_no)))
            )
            continue

        # Playable nodes: visit / dining / lodging
        if node.leg_no is None or node.leg_no not in legs_by_no:
            violations.append(
                GeoViolation(
                    code='UNKNOWN_LEG_NO',
                    day=node.day,
                    leg_no=node.leg_no,
                    node_id=node.node_id,
                    canonical_id=node.canonical_id,
                    detail=f'Node leg_no {node.leg_no!r} not present in plan legs.',
                )
            )
            continue
        leg = legs_by_no[node.leg_no]
        if node.day not in leg.days:
            violations.append(
                GeoViolation(
                    code='NODE_DAY_OUTSIDE_LEG',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=node.canonical_id,
                    detail=f'Node day {node.day} is outside leg {leg.leg_no} days {leg.days}.',
                )
            )
            continue
        if not node.canonical_id:
            violations.append(
                GeoViolation(
                    code='MISSING_CANONICAL_ID',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    detail='Playable node requires a registered canonical_id.',
                )
            )
            continue
        entity = registry.get(node.canonical_id)
        if entity is None:
            violations.append(
                GeoViolation(
                    code='UNREGISTERED_CANONICAL_ID',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=node.canonical_id,
                    detail=f'Entity {node.canonical_id!r} is not in the canonical Tier 1/Tier 2 registry.',
                )
            )
            continue
        if node.claimed_city_key is not None and node.claimed_city_key != entity.city_key:
            claimed_city = localized_city_name(node.claimed_city_key, proposal.locale)
            auth_city = localized_city_name(entity.city_key, proposal.locale)
            violations.append(
                GeoViolation(
                    code='GEO_SPOOF_CITY_KEY',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=entity.canonical_id,
                    detail=f'Claimed city ({claimed_city}) != authoritative ({auth_city}).',
                )
            )
            continue
        if node.claimed_adcode is not None and node.claimed_adcode != entity.adcode:
            violations.append(
                GeoViolation(
                    code='GEO_SPOOF_ADCODE',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=entity.canonical_id,
                    detail=f'Claimed adcode {node.claimed_adcode!r} != authoritative {entity.adcode!r}.',
                )
            )
            continue
        if node.geo_version is not None and node.geo_version != entity.geo_version:
            violations.append(
                GeoViolation(
                    code='GEO_VERSION_MISMATCH',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=entity.canonical_id,
                    detail=f'Node geo_version {node.geo_version!r} != registry {entity.geo_version!r}.',
                )
            )
            continue
        # Core administrative parent-chain ownership check (ZERO string blacklists!)
        if not entity.belongs_to_city(leg.city_key):
            ent_city = localized_city_name(entity.city_key, proposal.locale)
            leg_city = localized_city_name(leg.city_key, proposal.locale)
            violations.append(
                GeoViolation(
                    code='ADMIN_PARENT_CHAIN_MISMATCH',
                    day=node.day,
                    leg_no=leg.leg_no,
                    node_id=node.node_id,
                    canonical_id=entity.canonical_id,
                    detail=(
                        f'{entity.name_zh} ({entity.canonical_id}) belongs to {ent_city}, '
                        f'NOT leg {leg.leg_no} target {leg_city}.'
                    ),
                )
            )
            continue

        # Official-exclusive 10-venue neutrality enforcement across name_zh, name_en, aliases, official_url (P1-2)
        entity_names = (entity.name_zh, entity.name_en, *entity.aliases)
        entity_urls = (entity.official_url,) if entity.official_url else ()
        matched_official = gate.match(
            canonical_id=entity.canonical_id,
            names=entity_names,
            urls=entity_urls,
        )
        if matched_official is not None or node.channels:
            decision = gate.evaluate_channels(
                canonical_id=entity.canonical_id,
                names=entity_names,
                urls=entity_urls,
                candidates=node.channels,
                sold_out=node.sold_out,
                reference_date=effective_ref_date,
            )
            channel_decisions[node.node_id] = decision

        verified_node_entities.append((node, (entity.with_leg(leg.leg_no),)))

    # 3b. Per-leg day coverage, adjacent-leg transit completeness (P1-5), & same-day slot collision (`P16`)
    if proposal.mode != 'compare' and proposal.legs:
        playable_days_by_leg: dict[int, set[int]] = {leg.leg_no: set() for leg in proposal.legs}
        covered_days_by_leg: dict[int, set[int]] = {leg.leg_no: set() for leg in proposal.legs}
        verified_transit_pairs: set[tuple[int, int]] = set()
        for node, _ in verified_node_entities:
            if node.kind in ('visit', 'dining', 'lodging') and node.leg_no in playable_days_by_leg:
                playable_days_by_leg[node.leg_no].add(node.day)
                covered_days_by_leg[node.leg_no].add(node.day)
            elif node.kind == 'transit' and node.from_leg_no is not None and node.to_leg_no is not None:
                verified_transit_pairs.add((node.from_leg_no, node.to_leg_no))
                if node.from_leg_no in covered_days_by_leg:
                    covered_days_by_leg[node.from_leg_no].add(node.day)
                if node.to_leg_no in covered_days_by_leg:
                    covered_days_by_leg[node.to_leg_no].add(node.day)

        for leg in proposal.legs:
            if not playable_days_by_leg[leg.leg_no]:
                violations.append(
                    GeoViolation(
                        code='MISSING_DAY_COVERAGE',
                        day=leg.days[0],
                        leg_no=leg.leg_no,
                        detail=f'Leg {leg.leg_no} has zero verified playable nodes.',
                    )
                )
                continue
            for d in dict.fromkeys(leg.days):
                if d not in covered_days_by_leg[leg.leg_no]:
                    violations.append(
                        GeoViolation(
                            code='MISSING_DAY_COVERAGE',
                            day=d,
                            leg_no=leg.leg_no,
                            detail=f'Leg {leg.leg_no} day {d} has zero verified nodes.',
                        )
                    )

        if proposal.mode == 'multi_leg' and len(proposal.legs) > 1:
            for idx in range(len(proposal.legs) - 1):
                src_no = proposal.legs[idx].leg_no
                dst_no = proposal.legs[idx + 1].leg_no
                if (src_no, dst_no) not in verified_transit_pairs:
                    violations.append(
                        GeoViolation(
                            code='MISSING_INTERCITY_TRANSIT',
                            leg_no=src_no,
                            detail=f'Multi-leg plan missing verified intercity transit between leg {src_no} and leg {dst_no}.',
                        )
                    )

    if proposal.mode != 'compare' and verified_node_entities:
        nodes_by_day: dict[int, list[tuple[int, PlanNodeSpec]]] = {}
        for idx, (node, _) in enumerate(verified_node_entities):
            nodes_by_day.setdefault(node.day, []).append((idx, node))

        for day_no, day_entries in sorted(nodes_by_day.items()):
            seen_slots: dict[str, PlanNodeSpec] = {}
            playable_by_leg: dict[int, list[tuple[int, PlanNodeSpec]]] = {}
            transits_on_day: list[tuple[int, PlanNodeSpec]] = []

            for idx, node in day_entries:
                if node.kind == 'transit':
                    transits_on_day.append((idx, node))
                    continue
                if node.kind in ('visit', 'dining', 'lodging'):
                    prev_node = seen_slots.get(node.slot)
                    if prev_node is not None:
                        violations.append(
                            GeoViolation(
                                code='SAME_DAY_SLOT_CONFLICT',
                                day=day_no,
                                leg_no=node.leg_no,
                                node_id=node.node_id,
                                detail=(
                                    f'Duplicate slot {node.slot!r} on Day {day_no} '
                                    f'({prev_node.node_id} leg {prev_node.leg_no} vs {node.node_id} leg {node.leg_no}).'
                                ),
                            )
                        )
                    else:
                        seen_slots[node.slot] = node
                    if node.leg_no is not None:
                        playable_by_leg.setdefault(node.leg_no, []).append((idx, node))

            # If multiple legs share `day_no`, enforce strict chronological slots & intercity transit at seam!
            ordered_legs_on_day = sorted(playable_by_leg.keys())
            for k in range(len(ordered_legs_on_day) - 1):
                leg_a = ordered_legs_on_day[k]
                leg_b = ordered_legs_on_day[k + 1]
                nodes_a = playable_by_leg[leg_a]
                nodes_b = playable_by_leg[leg_b]
                max_rank_a = max(_SLOT_CHRONO_RANK.get(n.slot, 50) for _, n in nodes_a)
                min_rank_b = min(_SLOT_CHRONO_RANK.get(n.slot, 50) for _, n in nodes_b)
                if max_rank_a >= min_rank_b:
                    violations.append(
                        GeoViolation(
                            code='SAME_DAY_CHRONOLOGY_VIOLATION',
                            day=day_no,
                            leg_no=leg_b,
                            detail=(
                                f'Day {day_no} leg {leg_a} ends at slot rank {max_rank_a} which overlaps/follows '
                                f'leg {leg_b} starting at slot rank {min_rank_b}.'
                            ),
                        )
                    )
                if leg_b == leg_a + 1:
                    seam_transits = [
                        (t_idx, t_node)
                        for t_idx, t_node in transits_on_day
                        if t_node.from_leg_no == leg_a and t_node.to_leg_no == leg_b
                    ]
                    if not seam_transits:
                        violations.append(
                            GeoViolation(
                                code='MISSING_SAME_DAY_INTERCITY_TRANSIT',
                                day=day_no,
                                leg_no=leg_a,
                                detail=f'Day {day_no} switches from leg {leg_a} to leg {leg_b} without a same-day transit node.',
                            )
                        )
                    else:
                        last_a_idx = max(i for i, _ in nodes_a)
                        first_b_idx = min(i for i, _ in nodes_b)
                        if not any(last_a_idx < t_idx < first_b_idx for t_idx, _ in seam_transits):
                            violations.append(
                                GeoViolation(
                                    code='TRANSIT_NOT_AT_LEG_SEAM',
                                    day=day_no,
                                    leg_no=leg_a,
                                    node_id=seam_transits[0][1].node_id,
                                    detail=(
                                        f'Day {day_no} intercity transit ({leg_a}->{leg_b}) must sit strictly between '
                                        f'leg {leg_a} nodes and leg {leg_b} nodes, not trailing at the end.'
                                    ),
                                )
                            )

    # 4. Whole-plan VERIFY_BEFORE_EMIT gate: ANY violation blocks ENTIRE plan emission!
    if violations:
        return PlanValidationResult(
            plan_id=proposal.plan_id,
            verified=False,
            verified_block_count=0,
            violations=tuple(violations),
            verified_entities=(),
            rendered=None,
            emittable_blocks=(),
        )

    rendered = render_verified_plan(
        proposal,
        verified_node_entities,
        registry,
        channel_decisions,
        reference_date=effective_ref_date,
        booking_meta_by_id=booking_meta_by_id,
        hours_by_id=hours_by_id,
    )

    # Defense-in-depth post-render single-source invariant
    allowed_cities = {leg.city_key for leg in proposal.legs}
    for node, _ in verified_node_entities:
        if node.kind == 'compare':
            allowed_cities.update(node.compare_city_keys)
    rendered_ids = (
        {m['canonical_id'] for m in rendered.map_markers}
        | {a['canonical_id'] for a in rendered.alternatives}
        | {s['canonical_id'] for s in rendered.share_card['stops']}
        | {s['canonical_id'] for s in rendered.offline_card['stops']}
    )
    for rid in rendered_ids:
        ent = registry.get(rid)
        if rid not in rendered.verified_entity_ids or ent is None or not any(
            ent.belongs_to_city(ck) for ck in allowed_cities
        ):
            raise AssertionError(f'Single-source render invariant violated for entity {rid!r}')

    # Defense-in-depth post-render zero-bare-code invariant (WS-1: r"CN_\d{6}" zero hits in user-visible text!)
    for surface in rendered.user_visible_text_surfaces():
        leaked_codes = find_raw_city_codes(surface)
        if leaked_codes:
            raise AssertionError(f'Bare internal city code leaked into user-visible plan surface: {leaked_codes}')

    flat_entities: list[CanonicalGeoEntity] = []
    seen_ids: set[str] = set()
    for _, ents in verified_node_entities:
        for e in ents:
            if e.canonical_id not in seen_ids:
                seen_ids.add(e.canonical_id)
                flat_entities.append(e)

    locale = rendered.locale
    sold_out_notices = {
        nid: text
        for nid, dec in channel_decisions.items()
        if (text := dec.sold_out_guidance(locale))
    }
    emittable_blocks: list[dict[str, Any]] = [
        {
            'block_kind': 'verified_plan',
            'plan_id': proposal.plan_id,
            'title': rendered.title,
            'body_markdown': rendered.body_markdown,
            'map_markers': list(rendered.map_markers),
            'alternatives': list(rendered.alternatives),
            'share_card': dict(rendered.share_card),
            'offline_card': dict(rendered.offline_card),
            'compare_panels': list(rendered.compare_panels),
            'verified_entity_ids': sorted(rendered.verified_entity_ids),
            'geo_version': rendered.geo_version,
            'sold_out_notices': sold_out_notices,
            'evidence_summary': dict(rendered.evidence_summary),
        }
    ]
    return PlanValidationResult(
        plan_id=proposal.plan_id,
        verified=True,
        verified_block_count=len(emittable_blocks),
        violations=(),
        verified_entities=tuple(flat_entities),
        rendered=rendered,
        emittable_blocks=tuple(emittable_blocks),
    )
