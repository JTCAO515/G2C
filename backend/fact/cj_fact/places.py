"""Server copy of the place library, for Lio's entity linking and place facts (#1985, F-3).

`places_<city>.v1.json` beside this module is byte-identical to knowledge/places/<city>.v1.json; it is
written by `knowledge/places/validate.py --write` and checked in CI. This module only reads, shape-checks
and selects: no network, no inference. The field rules (official hosts, GCJ-02 box, unique names) are
checked once, on the source, before the byte-identical copy is written; here a copy that does not have
the expected shape fails closed.
"""
import json
import math
from pathlib import Path
import re

from cj_strict_json import reject_duplicates
from .policy import FactFailure

VERSION = 'g2c-places.1'
CITIES = {
    'beijing': 'bj', 'shanghai': 'sh', 'guangzhou': 'gz', 'shenzhen': 'sz', 'chengdu': 'cd', 'chongqing': 'cq',
    'xian': 'xa', 'hangzhou': 'hz', 'suzhou': 'su', 'nanjing': 'nj', 'xiamen': 'xm', 'guilin': 'gl',
    'kunming': 'km', 'qingdao': 'qd',
    'zhangjiajie': 'zjj', 'lijiang': 'lj', 'dali': 'dl', 'jiuzhaigou': 'jzg', 'wuhan': 'wh',
    'harbin': 'hrb', 'sanya': 'sy', 'dunhuang': 'dh', 'huangshan': 'hs', 'tianjin': 'tj', 'foshan': 'fs',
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
    'baoding': 'baoding', 'dandong': 'dandong', 'dongguan': 'dongguan', 'enshi': 'enshi', 'handan': 'handan',
    'hezhou': 'hezhou', 'jiujiang': 'jiujiang', 'kaili': 'kaili', 'libo': 'libo', 'linfen': 'linfen',
    'mangshi': 'mangshi', 'moganshan': 'moganshan', 'mohe': 'mohe', 'nyingchi': 'nyingchi', 'puer': 'puer',
    'qinhuangdao': 'qinhuangdao', 'shennongjia': 'shennongjia', 'tongren': 'tongren', 'wudangshan': 'wudangshan',
    'yichang': 'yichang', 'zhanjiang': 'zhanjiang', 'zhongshan': 'zhongshan', 'zhongwei': 'zhongwei',
    'zhoushan': 'zhoushan', 'zibo': 'zibo',
}
CATEGORIES = frozenset({'attraction', 'food', 'shopping', 'hotel', 'hub', 'experience', 'service'})
MAX_BYTES = 8 * 1024 * 1024


def path_for(city):
    return Path(__file__).with_name(f'places_{city}.v1.json')


def load_city(city, path=None):
    """The city document, or raise FactFailure. A city without a copy is `FactFailure('places_missing')`."""
    if city not in CITIES:
        raise FactFailure('invalid_places_city')
    path = path or path_for(city)
    try:
        raw = path.read_bytes()
    except OSError:
        raise FactFailure('places_missing') from None
    if len(raw) > MAX_BYTES:
        raise FactFailure('places_too_large')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicates(FactFailure, 'duplicate_places_key'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise FactFailure('invalid_places_json') from None
    if type(doc) is not dict or set(doc) != {'version', 'city', 'places'} or doc['version'] != VERSION \
            or doc['city'] != city or type(doc['places']) is not list:
        raise FactFailure('invalid_places_shape')
    pattern = re.compile(rf'pl_{CITIES[city]}_[a-z0-9]+(_[a-z0-9]+)*')
    seen = set()
    for place in doc['places']:
        if type(place) is not dict or type(place.get('id')) is not str or pattern.fullmatch(place['id']) is None \
                or place['id'] in seen or place.get('city') != city or place.get('category') not in CATEGORIES:
            raise FactFailure('invalid_places_entry')
        seen.add(place['id'])
    return doc


def by_id(doc, place_id):
    """One place by id, or None."""
    return next((place for place in doc['places'] if place['id'] == place_id), None)


def by_category(doc, category):
    """Places of a category, best rank first (unranked last, then by id)."""
    found = [place for place in doc['places'] if place['category'] == category]
    return sorted(found, key=lambda p: (p.get('rank') is None, p.get('rank') or 0, p['id']))


def match_name(doc, name):
    """The place whose name or alias equals `name` exactly (casefolded), or None. Names are unique per city."""
    key = name.casefold()
    for place in doc['places']:
        names = [place['name_zh'], place['name_en'], *place['aliases_zh'], *place['aliases_en']]
        if any(n.casefold() == key for n in names):
            return place
    return None


def coord_status(place):
    """Return 'verified' iff the place carries a finite numeric GCJ-02 point, else 'unverified'."""
    loc = place.get('location') if isinstance(place, dict) else None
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


def exact_taxi_destination(place):
    """Return an exact GCJ-02 taxi destination payload, or None when coordinates are unverified."""
    if coord_status(place) != 'verified':
        return None
    loc = place['location']
    point = loc['gcj02']
    return {
        'place_id': place['id'],
        'name_zh': place.get('name_zh'),
        'name_en': place.get('name_en'),
        'address_zh': place.get('address_zh'),
        'gcj02': {'lat': point['lat'], 'lng': point['lng']},
        'amap_id': loc.get('amap_id'),
        'coord_status': 'verified',
        'coord_source': loc.get('coord_source') or loc.get('method'),
        'verified_at': loc.get('verified_at') or loc.get('geocoded_on'),
    }
