"""National GB/T 2260 city-bound weather queries and public references (B110-1, #I05).

Preserves the additive `LIO-weather-query.1` wire codec while replacing the 7-city hardcoded
whitelist with the compiled 372-city, 8-language GB/T 2260 geo catalog (`gbt2260_catalog.v1.json`)
paired with verified WGS-84 administrative-seat coordinates (`gbt2260_city_centers.v1.json`).

Safety invariants (fail-closed):
- Every one of the 372 cities resolves to its own real administrative-seat WGS-84 `(lat, lng)`;
  provincial-capital spoofing fallback is strictly forbidden (fail closed `None` if a city lacks
  a verified city center).
- Respects `require_suffix` from the GB/T 2260 compiler: ambiguous bare names (e.g. `朝阳`, `吉林`,
  `中山`, `东方`, `阿里`, `海南`, `天门`, `和田`) NEVER resolve without their explicit suffix or
  6-digit adcode / `CN_XXXXXX` key.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Mapping

from cj_fact.model import DateRange
from cj_fact.policy import FactFailure
from cj_strict_json import reject_duplicates
from cj_usage.authorization_budget import canonical
from .lio_city import CityReference
from .lio_v4_geo_compiler import normalize_alias_key
from .lio_v4_geo_resolver import (
    catalog_localized_city_name,
    get_geo_catalog,
    is_known_admin_adcode,
)

VERSION = 'LIO-weather-query.1'
CITY_EFFECT = 'lio_weather_city.1:'
_CENTERS_PATH = Path(__file__).resolve().parent / 'geo_data' / 'gbt2260_city_centers.v1.json'

# Verified China Weather (weather.com.cn) station IDs for direct public reference links.
# Strictly verified entries only (fail-closed: unverified county/district codes return None).
PUBLIC_FORECASTS: dict[str, str] = {
    '110000': '101010100',  # Beijing
    '310000': '101020100',  # Shanghai
    '120000': '101030100',  # Tianjin
    '500000': '101040100',  # Chongqing
    '230100': '101050101',  # Harbin
    '220100': '101060101',  # Changchun
    '210100': '101070101',  # Shenyang
    '210200': '101070201',  # Dalian
    '150100': '101080101',  # Hohhot
    '130100': '101090101',  # Shijiazhuang
    '140100': '101100101',  # Taiyuan
    '610100': '101110101',  # Xi'an
    '370100': '101120101',  # Jinan
    '370200': '101120201',  # Qingdao
    '650100': '101130101',  # Urumqi
    '540100': '101140101',  # Lhasa
    '630100': '101150101',  # Xining
    '620100': '101160101',  # Lanzhou
    '640100': '101170101',  # Yinchuan
    '410100': '101180101',  # Zhengzhou
    '410300': '101180901',  # Luoyang
    '320100': '101190101',  # Nanjing
    '320500': '101190401',  # Suzhou
    '420100': '101200101',  # Wuhan
    '330100': '101210101',  # Hangzhou
    '330200': '101210401',  # Ningbo
    '340100': '101220101',  # Hefei
    '341000': '101221001',  # Huangshan
    '350100': '101230101',  # Fuzhou
    '350200': '101230201',  # Xiamen
    '350500': '101230501',  # Quanzhou
    '360100': '101240101',  # Nanchang
    '430100': '101250101',  # Changsha
    '430800': '101251101',  # Zhangjiajie
    '520100': '101260101',  # Guiyang
    '510100': '101270101',  # Chengdu
    '440100': '101280101',  # Guangzhou
    '440300': '101280601',  # Shenzhen
    '440400': '101280701',  # Zhuhai
    '440600': '101280800',  # Foshan
    '530100': '101290101',  # Kunming
    '532900': '101290201',  # Dali
    '530700': '101291401',  # Lijiang
    '450100': '101300101',  # Nanning
    '450300': '101300501',  # Guilin
    '460100': '101310101',  # Haikou
    '460200': '101310201',  # Sanya
    '810000': '101320101',  # Hong Kong
    '820000': '101330101',  # Macau
}

_ADCODE_RE = re.compile(r'^[0-9]{6}$', re.ASCII)
_CITY_KEY_RE = re.compile(r'^CN_([0-9]{6})$', re.ASCII | re.IGNORECASE)
_MUNICIPALITY_PREFIXES = frozenset({'11', '12', '31', '50', '81', '82'})


@dataclass(frozen=True)
class WeatherCity:
    """Resolved national GB/T 2260 city record for weather lookups (zero network)."""

    adcode: str
    city_key: str
    slug: str
    name_zh: str
    official_zh: str
    localized_name: str
    province_adcode: str
    lat: float
    lng: float
    coordinate_precision: str  # 'city_center'
    timezone: str = 'Asia/Shanghai'
    public_reference_url: str | None = None

    def formatted_coordinates(self) -> tuple[str, str]:
        return f'{self.lat:.2f}', f'{self.lng:.2f}'

    def to_city_reference(self) -> CityReference:
        cat = get_geo_catalog()
        prov = cat['provinces'].get(self.province_adcode, {})
        province_name = str(prov.get('official_zh') or self.official_zh)
        is_muni = self.adcode[:2] in _MUNICIPALITY_PREFIXES
        level = 'province' if is_muni else 'city'
        parent_city = None if is_muni else self.official_zh
        return CityReference(
            adcode=self.adcode,
            name=self.official_zh,
            province=province_name,
            parent_city=parent_city,
            level=level,
            timezone=self.timezone,
        )


@dataclass(frozen=True)
class WeatherQuery:
    city: CityReference
    dates: DateRange
    fact_key: str = 'weather'

    @property
    def region(self):
        return self.city.adcode

    @property
    def conditions(self):
        return {'calendar_timezone': self.city.timezone}


@lru_cache(maxsize=1)
def _load_city_centers() -> Mapping[str, tuple[float, float]]:
    if not _CENTERS_PATH.is_file():
        return {}
    doc = json.loads(_CENTERS_PATH.read_text(encoding='utf-8'))
    raw_centers = doc.get('centers') or {}
    out: dict[str, tuple[float, float]] = {}
    for city_key, coord in raw_centers.items():
        if isinstance(coord, list) and len(coord) == 2:
            out[str(city_key)] = (float(coord[0]), float(coord[1]))
    return out


@lru_cache(maxsize=1)
def _weather_city_index() -> tuple[
    Mapping[str, dict[str, Any]],
    Mapping[str, str],
    Mapping[str, tuple[float, float]],
]:
    """Compile read-only lookup maps from the authoritative 372-city GB/T 2260 catalog."""
    cat = get_geo_catalog()
    cities: dict[str, dict[str, Any]] = dict(cat['cities'])
    lookup: dict[str, str] = {}
    centers: dict[str, tuple[float, float]] = dict(_load_city_centers())

    # Prefer explicit catalog centers where provided; NEVER fall back to provincial capitals.
    for city_key, entry in sorted(cities.items()):
        center = entry.get('center')
        if isinstance(center, list) and len(center) == 2:
            centers[city_key] = (float(center[0]), float(center[1]))

    # 1. Direct catalog aliases (already honors require_suffix across all 8 languages + exonyms).
    for norm_key, entries in cat['alias_index'].items():
        if entries:
            lookup[norm_key] = entries[0]['city_key']

    # 2. Slugs, localized names, official/short names — strictly respecting require_suffix!
    for city_key, entry in cities.items():
        if entry.get('require_suffix'):
            # Ambiguous names (e.g. 朝阳/中山/阿里/吉林/东方/海南/天门/和田) only match
            # their explicit official_zh (or alias_index entries that include suffix).
            candidates: tuple[Any, ...] = (entry['official_zh'],)
        else:
            candidates = (
                entry['slug'],
                entry['slug'].replace('_', ' '),
                entry['official_zh'],
                entry['short_zh'],
                *(entry.get('names') or {}).values(),
            )
        for candidate in candidates:
            norm = normalize_alias_key(str(candidate))
            if norm and norm not in lookup:
                lookup[norm] = city_key

    # 3. Unambiguous sub-anchors (e.g. 阳朔 -> 桂林, 九寨沟 -> 阿坝, 敦煌 -> 酒泉, 鼓浪屿 -> 厦门).
    for anchor in cat.get('sub_anchors', ()):
        ck = anchor.get('city_key')
        if ck not in cities:
            continue
        for raw_alias in anchor.get('aliases', ()):
            norm = normalize_alias_key(str(raw_alias))
            if norm and norm not in lookup:
                lookup[norm] = ck

    return cities, lookup, centers


def supported_city_count() -> int:
    """Return total national GB/T 2260 cities supported with verified city-center coordinates (372)."""
    cities, _, centers = _weather_city_index()
    return sum(1 for ck in cities if ck in centers)


def _adcode_to_city_key(adcode: str, cities: Mapping[str, dict[str, Any]]) -> str | None:
    if not _ADCODE_RE.fullmatch(adcode) or not is_known_admin_adcode(adcode):
        return None
    exact = f'CN_{adcode}'
    if exact in cities:
        return exact
    prefix = adcode[:2]
    if prefix in _MUNICIPALITY_PREFIXES:
        muni = f'CN_{prefix}0000'
        if muni in cities:
            return muni
    pref = f'CN_{adcode[:4]}00'
    if pref in cities:
        return pref
    return None


def resolve_weather_city(query: str, *, locale: str = 'zh') -> WeatherCity | None:
    """Resolve any of the 372 GB/T 2260 cities (adcode, CN_XXXXXX, slug, or 8-language alias).

    Returns None fail-closed when the query does not match a known GB/T 2260 city, omits a
    mandatory suffix for an ambiguous city, or lacks a verified city-center coordinate.
    """
    if type(query) is not str:
        return None
    raw = query.strip()
    if not raw or len(raw) > 120:
        return None
    cities, lookup, centers = _weather_city_index()

    city_key: str | None = None
    ck_match = _CITY_KEY_RE.fullmatch(raw)
    if ck_match is not None:
        city_key = _adcode_to_city_key(ck_match.group(1), cities)
    elif _ADCODE_RE.fullmatch(raw):
        city_key = _adcode_to_city_key(raw, cities)
    else:
        norm = normalize_alias_key(raw)
        if norm:
            city_key = lookup.get(norm)
            if city_key is None and ' ' in norm:
                city_key = lookup.get(norm.replace(' ', ''))

    if city_key is None or city_key not in cities:
        return None

    coord = centers.get(city_key)
    if coord is None:
        # Fail closed: never spoof a distant provincial capital's coordinates/alerts for this city.
        return None
    lat, lng = coord

    entry = cities[city_key]
    adcode = str(entry['adcode'])
    return WeatherCity(
        adcode=adcode,
        city_key=city_key,
        slug=str(entry['slug']),
        name_zh=str(entry['short_zh']),
        official_zh=str(entry['official_zh']),
        localized_name=catalog_localized_city_name(city_key, locale),
        province_adcode=str(entry['province_adcode']),
        lat=lat,
        lng=lng,
        coordinate_precision='city_center',
        public_reference_url=reference(adcode),
    )


def city_coordinates(city_or_adcode: str) -> tuple[float, float] | None:
    """Resolve national GB/T 2260 city/adcode/alias to `(lat, lng)` coordinates (zero network)."""
    resolved = resolve_weather_city(city_or_adcode)
    return None if resolved is None else (resolved.lat, resolved.lng)


def degraded_weather_summary(
    query: str,
    *,
    locale: str = 'zh',
    reason: str = 'weather_provider_unconfigured',
) -> dict[str, Any]:
    """Zero-cost (`$0`) safe degraded weather payload when QWeather credentials are absent."""
    resolved = resolve_weather_city(query, locale=locale)
    return {
        'version': VERSION,
        'available': False,
        'degraded': True,
        'reason': reason,
        'external_calls': 0,
        'city': None if resolved is None else {
            'adcode': resolved.adcode,
            'city_key': resolved.city_key,
            'name': resolved.localized_name,
            'name_zh': resolved.official_zh,
            'coordinate_precision': resolved.coordinate_precision,
            'public_reference_url': resolved.public_reference_url,
        },
        'items': [],
    }


def encode_query(city, start, end):
    return canonical(dict(version=VERSION, city=asdict(city), dates=dict(start=start, end=end)))


def decode_query(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 8192:
        raise FactFailure('bounded_city_weather_query_required')
    try:
        value = json.loads(raw, object_pairs_hook=reject_duplicates(ValueError, 'duplicate city weather field'))
        if type(value) is not dict or value.keys() != {'version', 'city', 'dates'} or value['version'] != VERSION:
            raise ValueError('city weather version required')
        city = value['city']
        if type(city) is not dict or city.keys() != {'adcode', 'name', 'province', 'parent_city', 'level', 'timezone'}:
            raise ValueError('confirmed administrative city required')
        if type(city['adcode']) is not str or re.fullmatch('[0-9]{6}', city['adcode']) is None:
            raise ValueError('original administrative code required')
        for key in ('name', 'province', 'timezone'):
            if type(city[key]) is not str or not city[key] or len(city[key].encode()) > 256:
                raise ValueError('original city metadata required')
        if city['parent_city'] is not None and (
            type(city['parent_city']) is not str or not city['parent_city'] or len(city['parent_city'].encode()) > 256
        ):
            raise ValueError('bounded parent city required')
        from zoneinfo import ZoneInfo
        ZoneInfo(city['timezone'])
        if city['level'] not in ('province', 'city', 'district'):
            raise ValueError('administrative destination level required')
        dates = value['dates']
        if type(dates) is not dict or dates.keys() != {'start', 'end'}:
            raise ValueError('explicit forecast dates required')
        return WeatherQuery(
            CityReference(**city),
            DateRange(date.fromisoformat(dates['start']), date.fromisoformat(dates['end'])),
        )
    except (ValueError, TypeError, KeyError, UnicodeError) as error:
        raise FactFailure('invalid_city_weather_query') from error


def reference(adcode):
    """Return verified public forecast URL for a known GB/T 2260 adcode, or None fail-closed."""
    code = PUBLIC_FORECASTS.get(adcode)
    return None if code is None else 'https://www.weather.com.cn/weather/' + code + '.shtml'
