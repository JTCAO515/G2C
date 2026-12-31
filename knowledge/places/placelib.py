"""Shared field rules for the place library (#1985, F-3).

Two shapes live here:

* the **draft** shape: what Codex writes into `codex-inbox/C1|C7|C8|C10|C11/*.json`. A draft is
  never trusted: `check_draft` reports problems, and the importer (`import/`, #1986) only carries the
  clean entries into a candidate file.
* the **library** shape: `knowledge/places/<city>.v1.json`, every field present, written only after a
  recorded review. It is the draft shape minus `external_signals` (internal scores never leave the
  candidate files) plus `location` (GCJ-02 + amap_id from the importer), `rank` and `review`.

Nothing here reads a clock or the network: calendar-day expiry is `scripts/fact_expiry.py`'s job.
"""
from datetime import date
import json
import math
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PLACES_DIR = ROOT / 'knowledge/places'
VERSION = 'g2c-places.1'
APP_VERSION = 'g2c-places-app.1'

# Core 25 flagship cities bundled inside the App (`LioPlaces.v1.json`) to keep App bundle size flat.
APP_BUNDLED_CITIES = (
    'beijing', 'shanghai', 'guangzhou', 'shenzhen', 'chengdu', 'chongqing',
    'xian', 'hangzhou', 'suzhou', 'nanjing', 'xiamen', 'guilin', 'kunming', 'qingdao',
    'zhangjiajie', 'lijiang', 'dali', 'jiuzhaigou', 'wuhan',
    'harbin', 'sanya', 'dunhuang', 'huangshan', 'tianjin', 'foshan',
)

# City -> id abbreviation (all 125 server-side China cities). The GCJ-02 boxes below catch out-of-city namesakes.
# Existing boxes are unchanged; the expansion uses Amap's administrative outlines.
CITIES = {
    'beijing': 'bj', 'shanghai': 'sh', 'guangzhou': 'gz', 'shenzhen': 'sz', 'chengdu': 'cd', 'chongqing': 'cq',
    'xian': 'xa', 'hangzhou': 'hz', 'suzhou': 'su', 'nanjing': 'nj', 'xiamen': 'xm', 'guilin': 'gl',
    'kunming': 'km', 'qingdao': 'qd',
    'zhangjiajie': 'zjj', 'lijiang': 'lj', 'dali': 'dl', 'jiuzhaigou': 'jzg', 'wuhan': 'wh',
    'harbin': 'hrb', 'sanya': 'sy', 'dunhuang': 'dh', 'huangshan': 'hs', 'tianjin': 'tj', 'foshan': 'fs',
    # Batch 4 (75 server-side expansion cities -> 100 China cities total)
    'altay': 'alt', 'anshun': 'anshun', 'baishan': 'bs', 'beihai': 'bh', 'changchun': 'cc',
    'changsha': 'cs', 'changzhou': 'czh', 'chaozhou': 'cz', 'chengde': 'cde', 'chizhou': 'chz',
    'chongzuo': 'chongzuo', 'dalian': 'dlc', 'daocheng': 'dc', 'datong': 'dt', 'dujiangyan': 'djy',
    'fenghuang': 'fh', 'fuzhou': 'fz', 'ganzhou': 'ganzhou', 'guiyang': 'gy', 'haikou': 'hak',
    'hefei': 'hf', 'hohhot': 'hhht', 'hongkong': 'hk', 'hulunbuir': 'hlb', 'jiaxing': 'jx',
    'jiayuguan': 'jyg', 'jinan': 'jn', 'jingdezhen': 'jdz', 'kaifeng': 'kf', 'kashgar': 'khg',
    'langzhong': 'langzhong', 'lanzhou': 'lz', 'leshan': 'lsh', 'lhasa': 'ls', 'luoyang': 'ly',
    'macau': 'mo', 'nanchang': 'nc', 'nanning': 'nn', 'nantong': 'nantong', 'ningbo': 'nb',
    'pingyao': 'py', 'quanzhou': 'qz', 'qufu': 'qf', 'shangrila': 'xg', 'shantou': 'st',
    'shaoxing': 'sx', 'shenyang': 'she', 'shigatse': 'rkz', 'taian': 'ta', 'taiyuan': 'tyn',
    'tengchong': 'tc', 'turpan': 'tp', 'urumqi': 'urc', 'weifang': 'wf', 'weihai': 'weh',
    'weinan': 'wn', 'wenzhou': 'wz', 'wuxi': 'wx', 'wuyishan': 'wys', 'wuyuan': 'wy',
    'xining': 'xn', 'xishuangbanna': 'xsbn', 'xuzhou': 'xz', 'yangshuo': 'ys', 'yangzhou': 'yz',
    'yanji': 'yj', 'yantai': 'yt', 'yinchuan': 'yc', 'yining': 'yn', 'yiwu': 'yw',
    'zhangye': 'zhangye', 'zhengzhou': 'zz', 'zhenjiang': 'zhenjiang', 'zhuhai': 'zuh', 'zunyi': 'zunyi',
    # Batch 8 (25 server-side expansion cities: #KB45 120a + #KB46 120b + #KB63 130 5-city -> 125 China cities total)
    'baoding': 'baoding', 'dandong': 'dandong', 'dongguan': 'dongguan', 'enshi': 'enshi', 'handan': 'handan',
    'hezhou': 'hezhou', 'jiujiang': 'jiujiang', 'kaili': 'kaili', 'libo': 'libo', 'linfen': 'linfen',
    'mangshi': 'mangshi', 'moganshan': 'moganshan', 'mohe': 'mohe', 'nyingchi': 'nyingchi', 'puer': 'puer',
    'qinhuangdao': 'qinhuangdao', 'shennongjia': 'shennongjia', 'tongren': 'tongren', 'wudangshan': 'wudangshan',
    'yichang': 'yichang', 'zhanjiang': 'zhanjiang', 'zhongshan': 'zhongshan', 'zhongwei': 'zhongwei',
    'zhoushan': 'zhoushan', 'zibo': 'zibo',
}
NEW_CITY_ADCODES = {
    'xian': '610100', 'hangzhou': '330100', 'suzhou': '320500', 'nanjing': '320100', 'xiamen': '350200',
    'guilin': '450300', 'kunming': '530100', 'qingdao': '370200',
}
BATCH1_NEW_CITY_ADCODES = {
    'zhangjiajie': '430800', 'lijiang': '530700', 'dali': '532900', 'jiuzhaigou': '513200', 'wuhan': '420100',
    'harbin': '230100', 'sanya': '460200', 'dunhuang': '620900', 'huangshan': '341000', 'tianjin': '120000',
    'foshan': '440600',
}
CITY_BOXES = {  # south, north, west, east
    'beijing': (39.40, 41.10, 115.40, 117.60),
    'shanghai': (30.60, 31.90, 120.80, 122.20),
    'guangzhou': (22.40, 24.00, 112.90, 114.20),
    'shenzhen': (22.35, 22.95, 113.70, 114.70),
    'chengdu': (30.00, 31.50, 102.90, 104.95),
    'chongqing': (28.10, 32.25, 105.20, 110.25),
}
CITY_BOXES_PATH = PLACES_DIR / 'city-boxes.amap.json'

CATEGORIES = ('attraction', 'food', 'shopping', 'hotel', 'hub', 'experience', 'service')
SUBCATEGORIES = {
    'attraction': frozenset({'history', 'museum', 'park', 'street', 'landmark', 'experience'}),
    'experience': frozenset({
        'architecture_tour', 'boat_tour', 'cooking_class', 'craft', 'cultural_walk', 'cycling', 'factory_tour',
        'food_tour', 'immersive_show', 'interactive', 'market', 'martial_arts', 'night_tour', 'seasonal',
        'show', 'tea', 'workshop',
    }),
    'service': frozenset({'bank_atm', 'exchange', 'luggage', 'sim', 'tax_refund', 'visitor_center'}),
}
HUB_TYPES = frozenset({'airport', 'rail'})
PRICE_BANDS = frozenset({'<500', '500-1000', '1000-2000', '>2000'})
HOTEL_CLASSES = frozenset({'economy', 'midscale', 'upscale', 'luxury'})  # the brand tier Codex files a hotel under (C8)
CONFIDENCE = frozenset({'high', 'medium', 'low'})
TIERS = frozenset({'main', 'backup'})
BOOKING = frozenset({'required', 'recommended', 'none'})
LOCATION_METHODS = frozenset({'amap-poi-search', 'amap-geocode', 'manual'})
REVIEW_STATUS = frozenset({'approved', 'retired'})

# Length limits are in characters and come from C1.
LIMITS = {'intro_short_zh': 40, 'intro_short_en': 90, 'intro_long_zh': 200, 'intro_long_en': 450}

# Travel, review and aggregator sites: a lead for a researcher, never an official source (C1 rule:
# "开放时间、门票、预约规则，只认官方来源"). The reviewer still confirms that what is left is official.
THIRD_PARTY_HOSTS = (
    'tripadvisor.', 'trip.com', 'ctrip.com', 'mafengwo.', 'dianping.com', 'meituan.com', 'xiaohongshu.com',
    'zhihu.com', 'wikipedia.org', 'wikivoyage.org', 'wikimedia.org', 'baike.baidu.com', 'baike.com', 'google.', 'booking.com', 'agoda.com',
    'expedia.', 'klook.com', 'getyourguide.', 'viator.com', 'lonelyplanet.com', 'fliggy.com', 'qunar.com',
    'qyer.com', 'douban.com', 'yelp.com', 'facebook.com', 'instagram.com', 'youtube.com', 'reddit.com',
    'tiktok.com', 'douyin.com', 'xhslink.com', 'sohu.com', 'sina.com', 'toutiao.com', 'amap.com',
    # Booking channels: a price read there is never data (C8 rule, JT 2026-11-27), so none of them is a source at all.
    'hotels.com', 'elong.com', 'tuniu.com', 'ly.com', 'airbnb.', 'kayak.', 'trivago.', 'hotelscombined.', 'makemytrip.com',
)

# Where the street door number of `address_zh` comes from (JT 2026-12-03): `official` = an entry source states it;
# `map` = secondary, only an AMap record states it. Official always wins.
ADDRESS_SOURCES = frozenset({'official', 'map'})
# A number followed by 号, in digits or Chinese numerals, is a street door number, except when the word after it names a
# line, a building, a gate or another numbered thing (whole words: 7号航天科技大厦 is a door, 2号航站楼 is not), or when
# the number follows a Latin letter (SS02号 is a unit code).
_NOT_A_DOOR = ('线', '線', '楼', '樓', '门(?!诊)', '門(?!診)', '口', '厅', '廳', '馆', '館', '座', '铺', '鋪', '站台', '站厅', '站廳', '航站',
               '登机', '登機', '登船', '码头', '碼頭', '展厅', '展廳', '展馆', '展館', '展位', '出口', '出入口', '卫生间', '衛生間',
               '柜台', '櫃台')
DOOR_NUMBER = re.compile(r'(?<![A-Za-z0-9])(?:[0-9]+|[一二三四五六七八九十百]+)\s*[号號](?!' + '|'.join(_NOT_A_DOOR) + ')')


def has_door_number(address_zh):
    return address_zh is not None and DOOR_NUMBER.search(unicodedata.normalize('NFKC', address_zh)) is not None


# Fields common to every category (draft shape). `external_signals` is draft-only.
BASE = (
    'id', 'city', 'category', 'tier', 'name_zh', 'name_en', 'aliases_zh', 'aliases_en', 'address_zh',
    'address_en', 'address_source', 'district_zh', 'nearest_metro', 'foreigner_signals', 'external_signals', 'official_url',
    'sources', 'checked_on', 'confidence', 'notes',
)
INTRO = ('intro_short_zh', 'intro_short_en', 'intro_long_zh', 'intro_long_en')
CATEGORY_FIELDS = {
    'attraction': ('subcategory', 'hours_zh', 'hours_source', 'ticket', *INTRO, 'visit_minutes', 'best_time_zh'),
    'food': ('subcategory', 'hours_zh', 'hours_source', *INTRO, 'cuisine_zh', 'price_per_person_cny',
             'english_menu', 'halal', 'vegetarian_friendly', 'reservation_needed'),
    'shopping': ('subcategory', 'hours_zh', 'hours_source', *INTRO),
    'hotel': ('subcategory', *INTRO, 'star', 'price_band', 'hotel_class', 'accepts_foreigners', 'foreign_service'),
    'hub': ('hub_type', 'code', 'terminals', 'to_city_zh', 'to_city_en', 'foreigner_tips_zh', 'foreigner_tips_en'),
    'experience': ('subcategory', 'hours_zh', 'hours_source', *INTRO, 'booking', 'booking_channel_zh',
                   'duration_minutes', 'language_support', 'price_cny'),
    'service': ('subcategory', 'hours_zh', 'hours_source', *INTRO, 'services_zh', 'needs_passport', 'english_support'),
}
# A draft must carry at least these (the rest default to null); the library carries everything.
DRAFT_REQUIRED = frozenset({'id', 'city', 'category', 'name_zh', 'name_en', 'sources', 'checked_on', 'confidence'})
LIBRARY_ONLY = ('location', 'rank', 'review')
OFFLINE_ADMISSION_CATEGORIES = frozenset({'attraction', 'food', 'shopping', 'hotel', 'hub'})
LIBRARY_NONNULL = {
    'attraction': ('subcategory', 'address_zh', *INTRO),
    'food': ('subcategory', 'address_zh', *INTRO),
    'shopping': ('subcategory', 'address_zh', *INTRO),
    'hotel': ('subcategory', 'address_zh', 'accepts_foreigners', *INTRO),
    'hub': ('hub_type',),
    'experience': ('subcategory', 'address_zh', *INTRO),
    'service': ('subcategory', 'address_zh', 'services_zh', 'intro_short_zh', 'intro_short_en'),
}


class Invalid(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise Invalid(message)


def read_amap_boxes(path):
    boxes = json.loads(path.read_text(encoding='utf-8'))
    _require(type(boxes) is dict and set(boxes) == set(NEW_CITY_ADCODES), 'Amap boxes must cover exactly the eight new cities')
    for city, box in boxes.items():
        _require(type(box) is list and len(box) == 4 and all(type(v) in (int, float) for v in box),
                 f'{city}: expected [south, north, west, east]')
        south, north, west, east = box
        _require(-90 <= south < north <= 90 and -180 <= west < east <= 180, f'{city}: invalid Amap city box')
    return boxes


if CITY_BOXES_PATH.is_file():
    CITY_BOXES.update(read_amap_boxes(CITY_BOXES_PATH))


def fields_for(category, library):
    """The ordered key list of one entry in the draft or library shape."""
    base = [key for key in BASE if not (library and key == 'external_signals')]
    keys = base + list(CATEGORY_FIELDS[category])
    if category == 'hub':
        keys = [k for k in keys if k != 'subcategory']
    return keys + (list(LIBRARY_ONLY) if library else [])


# ---------------------------------------------------------------- scalar rules

def text(value, where, limit=None, nullable=False):
    if value is None and nullable:
        return None
    _require(type(value) is str and value != '' and value.strip() == value
             and not any(ord(c) < 32 or ord(c) == 127 for c in value), f'{where}: one trimmed, non-empty line of text')
    _require(limit is None or len(value) <= limit, f'{where}: longer than {limit} characters')
    return value


def day(value, where, nullable=False):
    if value is None and nullable:
        return None
    _require(type(value) is str and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) is not None, f'{where}: YYYY-MM-DD')
    try:
        date.fromisoformat(value)
    except ValueError:
        raise Invalid(f'{where}: not a calendar day') from None
    return value


def boolean(value, where, nullable=True):
    _require(type(value) is bool or (nullable and value is None), f'{where}: true, false or null')


def integer(value, where, low=0, high=None, nullable=True):
    if value is None and nullable:
        return
    _require(type(value) is int and value >= low and (high is None or value <= high), f'{where}: integer {low}..{high}')


def url(value, where, nullable=False, official=True, allow_http=False):
    """A plain https page (http too when `allow_http`: reference-only links nobody opens, such as an older
    government site that has no https). `official` also refuses the travel, review and aggregator hosts."""
    if value is None and nullable:
        return None
    text(value, where)
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise Invalid(f'{where}: not a URL') from None
    _require(parts.scheme in (('https', 'http') if allow_http else ('https',)) and bool(parts.hostname) and port is None and not parts.username
             and not parts.password and not parts.fragment and ' ' not in value, f'{where}: a plain {"http(s)" if allow_http else "https"} URL')
    if official:
        host = '.' + parts.hostname.lower().rstrip('.')  # a trailing dot is the same host
        for bad in THIRD_PARTY_HOSTS:
            hit = ('.' + bad) in host if bad.endswith('.') else host.endswith('.' + bad)
            _require(not hit, f'{where}: {parts.hostname} is a third-party site, not an official source')
    return value


def text_list(value, where, nullable=False, unique=True):
    if value is None and nullable:
        return
    _require(type(value) is list, f'{where}: a list')
    items = [text(item, f'{where}[{i}]') for i, item in enumerate(value)]
    _require(not unique or len({i.casefold() for i in items}) == len(items), f'{where}: duplicates')


def url_list(value, where, nullable=False, minimum=0, allow_http=False):
    if value is None and nullable:
        return
    _require(type(value) is list and len(value) >= minimum, f'{where}: a list of at least {minimum}')
    for i, item in enumerate(value):
        url(item, f'{where}[{i}]', allow_http=allow_http)
    _require(len(set(value)) == len(value), f'{where}: duplicates')


# ---------------------------------------------------------------- nested blocks

def _object(value, keys, where, nullable=False):
    if value is None and nullable:
        return False
    _require(type(value) is dict, f'{where}: an object')
    extra, missing = set(value) - set(keys), set(keys) - set(value)
    _require(not extra and not missing, f'{where}: keys must be exactly {sorted(keys)} (extra {sorted(extra)}, missing {sorted(missing)})')
    return True


def metro(value, where):
    if _object(value, ('station_zh', 'station_en', 'line', 'exit'), where, nullable=True):
        for key in ('station_zh', 'station_en', 'line', 'exit'):
            text(value[key], f'{where}.{key}', nullable=True)
        _require(value['station_zh'] is not None, f'{where}.station_zh: required when nearest_metro is given')


def foreigner_signals(value, where):
    if _object(value, ('english_signage', 'foreign_cards', 'english_service', 'evidence'), where, nullable=True):
        for key in ('english_signage', 'foreign_cards', 'english_service'):
            boolean(value[key], f'{where}.{key}')
        url_list(value['evidence'], f'{where}.evidence', nullable=True, allow_http=True)
        known = any(value[k] is not None for k in ('english_signage', 'foreign_cards', 'english_service'))
        _require(not known or value['evidence'], f'{where}: a stated signal needs an evidence URL')


def ticket(value, where):
    if _object(value, ('booking', 'passport_required', 'price_cny', 'closed_weekdays', 'booking_channel_zh', 'booking_url'),
               where, nullable=True):
        _require(value['booking'] is None or value['booking'] in BOOKING, f'{where}.booking')
        boolean(value['passport_required'], f'{where}.passport_required')
        integer(value['price_cny'], f'{where}.price_cny', 0, 100000)
        days = value['closed_weekdays']
        _require(days is None or (type(days) is list and len(set(days)) == len(days) and all(type(d) is int and 1 <= d <= 7 for d in days)),
                 f'{where}.closed_weekdays: ISO weekday numbers 1 (Monday) to 7 (Sunday) or null')
        text(value['booking_channel_zh'], f'{where}.booking_channel_zh', nullable=True)
        url(value['booking_url'], f'{where}.booking_url', nullable=True)


def foreign_service(value, where):
    """Hotel: what makes it ready for foreign guests (C8's `foreign_service`, as Codex delivers it)."""
    keys = ('english_front_desk', 'foreign_guest_share', 'foreign_guest_experience', 'international_brand', 'evidence_zh', 'evidence')
    if _object(value, keys, where, nullable=True):
        boolean(value['english_front_desk'], f'{where}.english_front_desk')
        for key in ('foreign_guest_share', 'foreign_guest_experience', 'international_brand', 'evidence_zh'):
            text(value[key], f'{where}.{key}', nullable=True)
        url_list(value['evidence'], f'{where}.evidence', nullable=True, allow_http=True)


def terminals(value, where):
    if value is None:
        return
    _require(type(value) is list, f'{where}: a list')
    for i, item in enumerate(value):
        # `note_en` is optional (C7 drafts have only the Chinese note; the App reads it when it is there)
        _object(item, ('name', 'note_zh', 'note_en') if type(item) is dict and 'note_en' in item else ('name', 'note_zh'), f'{where}[{i}]')
        text(item['name'], f'{where}[{i}].name')
        text(item['note_zh'], f'{where}[{i}].note_zh', nullable=True)
        if 'note_en' in item:
            text(item['note_en'], f'{where}[{i}].note_en', nullable=True)


LOCATION_BASE_KEYS = ('gcj02', 'amap_id', 'amap_name', 'method', 'geocoded_on')
LOCATION_PROVENANCE_KEYS = ('coord_source', 'verified_at')
LOCATION_WGS84_KEYS = ('wgs84', 'method', 'coord_source', 'license', 'wikidata_qid', 'geocoded_on', 'verified_at')
CHINA_WGS84_BOX = (18.0, 54.0, 73.0, 135.5)  # south, north, west, east
WIKIDATA_QID_RE = re.compile(r'Q[1-9][0-9]*')
# ODbL / OSM provenance is strictly barred from new manual coordinates (legacy 2026-12-28 D02 entries are frozen).
FORBIDDEN_MANUAL_ODBL_TOKENS = ('odbl', 'openstreetmap', 'nominatim', 'overpass')
LEGACY_MANUAL_OSM_CUTOFF = '2026-12-28'


def location(value, where, city):
    if type(value) is dict and 'wgs84' in value:
        _object(value, LOCATION_WGS84_KEYS, where)
        point = value['wgs84']
        _object(point, ('lat', 'lng'), f'{where}.wgs84')
        for key in ('lat', 'lng'):
            _require(
                type(point[key]) in (int, float)
                and not isinstance(point[key], bool)
                and math.isfinite(point[key]),
                f'{where}.wgs84.{key}: a finite number',
            )
        c_south, c_north, c_west, c_east = CHINA_WGS84_BOX
        _require(
            c_south <= point['lat'] <= c_north and c_west <= point['lng'] <= c_east,
            f'{where}.wgs84: ({point["lat"]}, {point["lng"]}) is outside China bounds',
        )
        if city in CITY_BOXES:
            south, north, west, east = CITY_BOXES[city]
            _require(
                south <= point['lat'] <= north and west <= point['lng'] <= east,
                f'{where}.wgs84: ({point["lat"]}, {point["lng"]}) is outside the {city} box',
            )
        _require(
            round(point['lat'], 6) == point['lat'] and round(point['lng'], 6) == point['lng'],
            f'{where}.wgs84: at most 6 decimals',
        )
        _require(value['method'] == 'wikidata-cc0', f'{where}.method: wgs84 reference points must use wikidata-cc0')
        _require(value['coord_source'] == 'wikidata_cc0', f'{where}.coord_source: must be wikidata_cc0')
        _require(value['license'] == 'CC0-1.0', f'{where}.license: must be CC0-1.0')
        _require(
            type(value['wikidata_qid']) is str and WIKIDATA_QID_RE.fullmatch(value['wikidata_qid']) is not None,
            f'{where}.wikidata_qid: valid Wikidata QID required',
        )
        day(value['geocoded_on'], f'{where}.geocoded_on')
        day(value['verified_at'], f'{where}.verified_at')
        return
    has_provenance = type(value) is dict and any(k in value for k in LOCATION_PROVENANCE_KEYS)
    keys = (*LOCATION_BASE_KEYS, *LOCATION_PROVENANCE_KEYS) if has_provenance else LOCATION_BASE_KEYS
    _object(value, keys, where)
    point = value['gcj02']
    _object(point, ('lat', 'lng'), f'{where}.gcj02')
    for key in ('lat', 'lng'):
        _require(type(point[key]) in (int, float) and not isinstance(point[key], bool), f'{where}.gcj02.{key}: a number')
    _require(city in CITY_BOXES, f'{where}: Amap administrative box for {city} has not been generated')
    south, north, west, east = CITY_BOXES[city]
    _require(south <= point['lat'] <= north and west <= point['lng'] <= east,
             f'{where}.gcj02: ({point["lat"]}, {point["lng"]}) is outside the {city} box; the geocoder probably matched another place')
    _require(round(point['lat'], 6) == point['lat'] and round(point['lng'], 6) == point['lng'], f'{where}.gcj02: at most 6 decimals')
    _require(value['method'] in LOCATION_METHODS, f'{where}.method')
    if value['method'] == 'amap-poi-search':
        _require(type(value['amap_id']) is str and re.fullmatch(r'[0-9A-Za-z]{6,32}', value['amap_id']) is not None, f'{where}.amap_id: Amap id required for a POI match')
        text(value['amap_name'], f'{where}.amap_name')
    elif value['method'] == 'amap-geocode':
        _require(value['amap_id'] is None, f'{where}.amap_id: a geocode result has no POI id')
        text(value['amap_name'], f'{where}.amap_name', nullable=True)
    else:
        _require(value['amap_id'] is None or type(value['amap_id']) is str, f'{where}.amap_id')
        text(value['amap_name'], f'{where}.amap_name', nullable=True)
    day(value['geocoded_on'], f'{where}.geocoded_on')
    if has_provenance:
        coord_src = text(value['coord_source'], f'{where}.coord_source')
        verified = day(value['verified_at'], f'{where}.verified_at')
        if value['method'] == 'manual':
            low_src = coord_src.casefold()
            for token in FORBIDDEN_MANUAL_ODBL_TOKENS:
                _require(token not in low_src, f'{where}.coord_source: forbidden ODbL/OSM token {token!r}')
            if verified > LEGACY_MANUAL_OSM_CUTOFF or value['geocoded_on'] > LEGACY_MANUAL_OSM_CUTOFF:
                _require('osm' not in low_src, f'{where}.coord_source: OSM provenance is forbidden after {LEGACY_MANUAL_OSM_CUTOFF}')


def has_wgs84_reference_coords(entry):
    """True iff the entry carries a finite CC0 Wikidata WGS-84 entity reference point."""
    loc = entry.get('location') if isinstance(entry, dict) else None
    point = loc.get('wgs84') if isinstance(loc, dict) else None
    qid = loc.get('wikidata_qid') if isinstance(loc, dict) else None
    return (
        isinstance(loc, dict)
        and 'gcj02' not in loc
        and isinstance(point, dict)
        and type(point.get('lat')) in (int, float)
        and not isinstance(point.get('lat'), bool)
        and math.isfinite(point['lat'])
        and type(point.get('lng')) in (int, float)
        and not isinstance(point.get('lng'), bool)
        and math.isfinite(point['lng'])
        and loc.get('method') == 'wikidata-cc0'
        and loc.get('coord_source') == 'wikidata_cc0'
        and loc.get('license') == 'CC0-1.0'
        and type(qid) is str
        and WIKIDATA_QID_RE.fullmatch(qid) is not None
    )


def coord_status(entry):
    """Explicit coordinate verification status ('verified' or 'unverified')."""
    loc = entry.get('location') if isinstance(entry, dict) else None
    point = loc.get('gcj02') if isinstance(loc, dict) else None
    if (
        isinstance(point, dict)
        and type(point.get('lat')) in (int, float)
        and not isinstance(point.get('lat'), bool)
        and math.isfinite(point['lat'])
        and type(point.get('lng')) in (int, float)
        and not isinstance(point.get('lng'), bool)
        and math.isfinite(point['lng'])
    ):
        return 'verified'
    return 'unverified'


def can_generate_exact_taxi_destination(entry):
    """Only verified coordinates may produce an exact taxi destination endpoint."""
    return coord_status(entry) == 'verified'


def review(value, where):
    _object(value, ('status', 'reviewer', 'reviewed_on', 'note'), where)
    _require(value['status'] in REVIEW_STATUS, f'{where}.status')
    text(value['reviewer'], f'{where}.reviewer')
    day(value['reviewed_on'], f'{where}.reviewed_on')
    text(value['note'], f'{where}.note', nullable=True)


def external_signals(value, where):
    """Draft-only scores: kept in candidate files, never in the library."""
    if value is None:
        return
    _require(type(value) is list, f'{where}: a list')
    for i, item in enumerate(value):
        _object(item, ('source', 'metric', 'value', 'as_of', 'url'), f'{where}[{i}]')
        text(item['source'], f'{where}[{i}].source')
        text(item['metric'], f'{where}[{i}].metric')
        _require(type(item['value']) in (int, float) and not isinstance(item['value'], bool), f'{where}[{i}].value: a number')
        day(item['as_of'], f'{where}[{i}].as_of')
        url(item['url'], f'{where}[{i}].url', official=False)


# ---------------------------------------------------------------- one entry

def _check_fields(entry, category, where):
    """Type-check every field that is present (null is allowed unless a rule below says otherwise)."""
    names = ('name_zh', 'name_en', 'address_zh', 'address_en', 'district_zh', 'hours_zh', 'best_time_zh',
             'cuisine_zh', 'notes', 'subcategory', 'code')
    for key in names:
        if key in entry:
            name_required = key == 'name_zh' or (key == 'name_en' and category != 'service')
            text(entry[key], f'{where}.{key}', nullable=not name_required)
    for key, limit in LIMITS.items():
        if key in entry:
            text(entry[key], f'{where}.{key}', limit=limit, nullable=True)
    for key in ('booking_channel_zh', 'services_zh'):
        if key in entry:
            text(entry[key], f'{where}.{key}', limit=80, nullable=True)
    for key in ('aliases_zh', 'aliases_en'):
        if key in entry:
            text_list(entry[key], f'{where}.{key}', nullable=True)
    if 'official_url' in entry:
        url(entry['official_url'], f'{where}.official_url', nullable=True)
    if 'hours_source' in entry:
        url(entry['hours_source'], f'{where}.hours_source', nullable=True)
    if 'nearest_metro' in entry:
        metro(entry['nearest_metro'], f'{where}.nearest_metro')
    if 'foreigner_signals' in entry:
        foreigner_signals(entry['foreigner_signals'], f'{where}.foreigner_signals')
    if 'ticket' in entry:
        ticket(entry['ticket'], f'{where}.ticket')
    if 'external_signals' in entry:
        external_signals(entry['external_signals'], f'{where}.external_signals')
    if 'foreign_service' in entry:
        foreign_service(entry['foreign_service'], f'{where}.foreign_service')
    if 'terminals' in entry:
        terminals(entry['terminals'], f'{where}.terminals')
    for key in ('to_city_zh', 'to_city_en', 'foreigner_tips_zh', 'foreigner_tips_en'):
        if key in entry:
            text_list(entry[key], f'{where}.{key}', nullable=True)
    for key in ('visit_minutes', 'duration_minutes'):
        if key in entry:
            integer(entry[key], f'{where}.{key}', 1, 1440)
    for key in ('price_per_person_cny', 'price_cny'):
        if key in entry:
            integer(entry[key], f'{where}.{key}', 0, 100000)
    if 'booking' in entry:
        _require(entry['booking'] is None or entry['booking'] in BOOKING, f'{where}.booking: one of {sorted(BOOKING)}')
    if 'star' in entry:
        integer(entry['star'], f'{where}.star', 1, 5)
    for key in ('english_menu', 'halal', 'vegetarian_friendly', 'reservation_needed', 'accepts_foreigners',
                'language_support', 'needs_passport', 'english_support'):
        if key in entry:
            boolean(entry[key], f'{where}.{key}')
    if 'price_band' in entry:
        _require(entry['price_band'] is None or entry['price_band'] in PRICE_BANDS, f'{where}.price_band')
    if 'hotel_class' in entry:
        _require(entry['hotel_class'] is None or entry['hotel_class'] in HOTEL_CLASSES, f'{where}.hotel_class: one of {sorted(HOTEL_CLASSES)}')
    if 'hub_type' in entry:
        _require(entry['hub_type'] is None or entry['hub_type'] in HUB_TYPES, f'{where}.hub_type')
    if category in SUBCATEGORIES and entry.get('subcategory') is not None:
        allowed = SUBCATEGORIES[category]
        _require(entry['subcategory'] in allowed, f'{where}.subcategory: one of {sorted(allowed)}')
    if 'subcategory' in entry and category in ('food', 'shopping', 'hotel') and entry['subcategory'] is not None:
        _require(re.fullmatch(r'[a-z][a-z0-9_]{1,31}', entry['subcategory']) is not None, f'{where}.subcategory: a lowercase slug')
    if 'tier' in entry:
        _require(entry['tier'] in TIERS, f'{where}.tier: main or backup')
    if 'confidence' in entry:
        _require(entry['confidence'] in CONFIDENCE, f'{where}.confidence')
    if 'address_source' in entry:
        _require(entry['address_source'] is None or entry['address_source'] in ADDRESS_SOURCES,
                 f'{where}.address_source: one of {sorted(ADDRESS_SOURCES)} or null')
    if 'checked_on' in entry:
        day(entry['checked_on'], f'{where}.checked_on')
    if 'sources' in entry:
        url_list(entry['sources'], f'{where}.sources', minimum=1, allow_http=True)


def _check_identity(entry, where):
    city, category = entry['city'], entry['category']
    _require(city in CITIES, f'{where}.city: one of {sorted(CITIES)}')
    _require(category in CATEGORIES, f'{where}.category: one of {list(CATEGORIES)}')
    _require(type(entry['id']) is str and re.fullmatch(rf'pl_{CITIES[city]}_[a-z0-9]+(_[a-z0-9]+)*', entry['id']) is not None,
             f'{where}.id: pl_{CITIES[city]}_<short_name> in lowercase and underscores')


def check_draft(entry, where='entry'):
    """Problems of one draft entry: (errors, warnings). An entry with errors is not imported."""
    errors, warnings = [], []
    try:
        _require(type(entry) is dict, f'{where}: an object')
        where = entry['id'] if type(entry.get('id')) is str else where
        required = DRAFT_REQUIRED
        if entry.get('category') == 'service':
            required = (required - {'name_en'}) | {'address_zh', 'services_zh'}
        missing = sorted(required - set(entry))
        _require(not missing, f'{where}: missing {missing}')
        _check_identity(entry, where)
        category = entry['category']
        allowed = set(fields_for(category, library=False))
        for key in sorted(set(entry) - allowed):
            if entry[key] is None:  # Codex repeats C1's whole field list for every category; a null extra says nothing
                continue
            warnings.append(f'{where}: unknown field {key!r} is dropped on import')
        for key in ('lat', 'lng', 'latitude', 'longitude', 'location', 'gcj02', 'wgs84', 'coordinates'):
            _require(key not in entry, f'{where}: a draft must not carry coordinates ({key}); the importer adds them from Amap')
        _check_fields({k: v for k, v in entry.items() if k in allowed}, category, where)
        if category == 'hub':
            _require(entry.get('hub_type') in HUB_TYPES, f'{where}: hub_type is required')
            _require(entry.get('hub_type') == 'rail' or entry.get('code'), f'{where}: an airport needs its code')
        else:
            _require(entry.get('subcategory'), f'{where}: subcategory is required')
        if category == 'service':
            for key in ('address_zh', 'services_zh'):
                _require(entry[key] is not None, f'{where}.{key}: required in the draft')
        if category == 'hotel':
            _require(entry.get('accepts_foreigners') is True, f'{where}: a hotel must accept foreign guests (accepts_foreigners: true)')
            signals = entry.get('foreigner_signals') or {}
            _require(signals.get('evidence'), f'{where}: a hotel needs foreigner_signals.evidence for accepts_foreigners')
    except Invalid as error:
        errors.append(str(error))
    except (KeyError, TypeError) as error:  # a shape so wrong a field read failed
        errors.append(f'{where}: malformed ({error!r})')
    return errors, warnings


def check_library_entry(entry, city, where='entry'):
    """Raise Invalid on the first problem of one reviewed library entry."""
    _require(type(entry) is dict, f'{where}: an object')
    where = entry['id'] if type(entry.get('id')) is str else where
    category = entry.get('category')
    _require(category in CATEGORIES, f'{where}.category')
    keys = fields_for(category, library=True)
    extra, missing = set(entry) - set(keys), set(keys) - set(entry)
    _require(not extra and not missing, f'{where}: keys must be exactly the {category} fields (extra {sorted(extra)}, missing {sorted(missing)})')
    _check_identity(entry, where)
    _require(entry['city'] == city, f'{where}.city: {entry["city"]} in the {city} file')
    _check_fields(entry, category, where)
    if category == 'hub':
        _require(entry['hub_type'] == 'rail' or entry['code'] is not None, f'{where}: an airport needs its code')
    for key in ('name_en', *LIBRARY_NONNULL[category]):
        _require(entry[key] is not None, f'{where}.{key}: required in the library')
    _require(entry['aliases_zh'] is not None and entry['aliases_en'] is not None, f'{where}: aliases_* must be lists (empty when none)')
    if entry['location'] is not None:
        location(entry['location'], f'{where}.location', city)
    review(entry['review'], f'{where}.review')
    integer(entry['rank'], f'{where}.rank', 1, 100000)
    if has_door_number(entry['address_zh']):
        _require(entry['address_source'] is not None,
                 f'{where}.address_source: address_zh has a door number, say whether it is official or map')
        _require(entry['address_source'] != 'map' or (entry['location'] or {}).get('amap_id'),
                 f'{where}.address_source: a map door number needs the matched amap_id')
    else:
        _require(entry['address_source'] is None, f'{where}.address_source: null when address_zh has no door number')
    if category == 'hotel':
        _require(entry['accepts_foreigners'] is True and (entry['foreigner_signals'] or {}).get('evidence'),
                 f'{where}: a hotel needs accepts_foreigners true with evidence')
    return entry


# ---------------------------------------------------------------- a whole city file

def _pairs(object_pairs):
    keys = [key for key, _ in object_pairs]
    if len(keys) != len(set(keys)):
        raise Invalid('duplicate JSON key')
    return dict(object_pairs)


def load_city(path, raw=None):
    """Return the validated city document (from `raw` bytes when given); raise Invalid on the first problem."""
    text_ = (Path(path).read_bytes() if raw is None else raw).decode('utf-8')
    doc = json.loads(text_, object_pairs_hook=_pairs)
    _require(type(doc) is dict and set(doc) == {'version', 'city', 'places'}, 'document keys: version, city, places')
    _require(doc['version'] == VERSION, 'version')
    city = doc['city']
    _require(city in CITIES, 'city')
    _require(Path(path).name == f'{city}.v1.json', f'file name must be {city}.v1.json')
    _require(type(doc['places']) is list and doc['places'], 'places: non-empty list')
    seen_ids, seen_names, seen_ranks = set(), {}, set()
    for index, entry in enumerate(doc['places']):
        check_library_entry(entry, city, f'places[{index}]')
        where = entry['id']
        _require(where not in seen_ids, f'{where}: duplicate id')
        seen_ids.add(where)
        names = [entry['name_zh'], entry['name_en'], *entry['aliases_zh'], *entry['aliases_en']]
        for name in names:
            owner = seen_names.setdefault(name.casefold(), where)
            _require(owner == where, f'{where}: name {name!r} also belongs to {owner}; entity linking needs unique names per city')
        if entry['rank'] is not None:
            key = (entry['category'], entry['rank'])
            _require(key not in seen_ranks, f'{where}: rank {entry["rank"]} already used in {entry["category"]}')
            seen_ranks.add(key)
    ordered = [place['id'] for place in doc['places']]
    _require(ordered == sorted(ordered), 'places must be sorted by id (stable diffs)')
    return doc


def dumps(doc):
    """The one canonical serialisation of a city file: stable diffs, byte-identical copies."""
    return json.dumps(doc, ensure_ascii=False, indent=2) + '\n'


def city_files(places_dir=PLACES_DIR):
    return [places_dir / f'{city}.v1.json' for city in CITIES if (places_dir / f'{city}.v1.json').is_file()]
