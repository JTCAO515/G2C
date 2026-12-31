#!/usr/bin/env python3
"""Idempotent 0-LLM-Token CC0 Wikidata WGS-84 coordinate backfill for Top 30 China cities.

Uses ONE polite Wikidata SPARQL `wikibase:box` query per city (fetching all CC0 Wikidata entities
with P625 coordinates and zh/zh-hans/zh-cn/zh-hant/zh-hk/zh-tw/en labels inside the city bounding
box), plus candidate-file QID harvesting (`knowledge/places/candidates/<city>.cand.json`), then
matches missing places strictly in memory with zero commercial-map scraping and zero rate-limit
abuse.

Safety & anti-drift invariants:
  1. Never overwrites an existing non-null `location`.
  2. Every matched coordinate must pass:
     - `CHINA_WGS84_BOX` (18.0..54.0, 73.0..135.5)
     - `placelib.CITY_BOXES[city]` (when defined)
     - Haversine distance <= city radius from verified city center
     - Strict normalized label match against the place's own name/aliases (or its explicitly
       extracted host landmark/museum/airport/hospital/hotel for hosted `service`/`experience`
       entries), never matching bare city names
     - Zero ambiguity (if multiple distinct QIDs match at > 2.5 km apart, skip rather than guess)
  3. Writes exact `placelib.LOCATION_WGS84_KEYS` schema (`wgs84`, `method: wikidata-cc0`,
     `coord_source: wikidata_cc0`, `license: CC0-1.0`, `wikidata_qid`, `geocoded_on`, `verified_at`).

Usage:
  python3 -B scripts/backfill_top30_wikidata_cc0.py --dry-run
  python3 -B scripts/backfill_top30_wikidata_cc0.py --apply
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPO_ROOT = Path(__file__).resolve().parents[1]
PLACES_DIR = REPO_ROOT / 'knowledge' / 'places'
sys.path.insert(0, str(PLACES_DIR))
import placelib  # noqa: E402

USER_AGENT = 'Go2China-KB-Hygiene/1.0 (https://go2china.space; CC0-Wikidata-Backfill)'
WIKIDATA_SPARQL_URL = 'https://query.wikidata.org/sparql'
WIKIDATA_API_URL = 'https://www.wikidata.org/w/api.php'
TODAY = '2027-01-01'

# Top 30 inbound China cities: (center_lat, center_lng, max_radius_km, zh_name)
TOP30_CITIES: dict[str, tuple[float, float, float, str]] = {
    'shanghai': (31.2304, 121.4737, 65.0, '上海'),
    'beijing': (39.9042, 116.4074, 85.0, '北京'),
    'shenzhen': (22.5431, 114.0579, 55.0, '深圳'),
    'chengdu': (30.5728, 104.0668, 70.0, '成都'),
    'chongqing': (29.5630, 106.5516, 85.0, '重庆'),
    'guangzhou': (23.1291, 113.2644, 70.0, '广州'),
    'xian': (34.3416, 108.9398, 75.0, '西安'),
    'suzhou': (31.2989, 120.5853, 65.0, '苏州'),
    'nanjing': (32.0603, 118.7969, 60.0, '南京'),
    'wuhan': (30.5928, 114.3055, 65.0, '武汉'),
    'hangzhou': (30.2741, 120.1551, 65.0, '杭州'),
    'hongkong': (22.3193, 114.1694, 40.0, '香港'),
    'macau': (22.1987, 113.5439, 15.0, '澳门'),
    'qingdao': (36.0671, 120.3826, 70.0, '青岛'),
    'xiamen': (24.4798, 118.0894, 45.0, '厦门'),
    'guilin': (25.2736, 110.2900, 85.0, '桂林'),
    'lijiang': (26.8721, 100.2299, 75.0, '丽江'),
    'zhangjiajie': (29.1171, 110.4792, 65.0, '张家界'),
    'harbin': (45.8038, 126.5350, 70.0, '哈尔滨'),
    'sanya': (18.2528, 109.5119, 60.0, '三亚'),
    'tianjin': (39.0842, 117.2009, 75.0, '天津'),
    'changsha': (28.2282, 112.9388, 60.0, '长沙'),
    'kunming': (24.8801, 102.8329, 80.0, '昆明'),
    'dalian': (38.9140, 121.6147, 75.0, '大连'),
    'ningbo': (29.8683, 121.5440, 70.0, '宁波'),
    'wuxi': (31.4912, 120.3119, 55.0, '无锡'),
    'zhuhai': (22.2710, 113.5767, 50.0, '珠海'),
    'fuzhou': (26.0745, 119.2965, 65.0, '福州'),
    'zhengzhou': (34.7466, 113.6254, 80.0, '郑州'),
    'jinan': (36.6512, 117.1201, 65.0, '济南'),
}

_PAREN_RE = re.compile(r'[（(][^）)]*[）)]')
_PUNCT_RE = re.compile(r'[\s·・•\-—–_,\.\'’"“”/\\:：;；!！?？]+')
_WKT_POINT_RE = re.compile(r'Point\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)')
# Broad geographic / water-body / linear P31 classes excluded from POI coordinate matching.
EXCLUDED_WIKIDATA_P31_CLASSES: tuple[str, ...] = (
    'wd:Q4022',    # river
    'wd:Q23397',   # lake
    'wd:Q355304',  # watercourse
    'wd:Q15324',   # body of water
    'wd:Q79007',   # street
    'wd:Q34442',   # road
    'wd:Q56061',   # administrative territorial entity
    'wd:Q82794',   # geographic region
)
EXCLUDED_WIKIDATA_QIDS: frozenset[str] = frozenset((
    'Q6112171',    # Beijing Central Axis (linear axis, not a single venue)
    'Q8039396',    # Wuxi Museum (known drifted Wikidata coordinate reverted in Wave-2 R1)
))
# Branch / campus / sub-location qualifiers: never blindly strip parentheticals or host suffixes.
_BRANCH_OR_CAMPUS_QUALIFIER_RE = re.compile(
    r'(?:分店|总店|直营店|旗舰店|院区|东院|南院|西院|北院|分院|中心院|老城|古镇|豫园|仓山|槐荫|鼓楼|'
    r'国际医疗部|涉外医疗部|外宾门诊|特需门诊|人民医院|省立医院|医院|夜游船|漂流|店$|[东西南北中]区)'
)

# Hosted-venue suffix patterns (e.g., "湖北美术馆观众寄存处" -> "湖北美术馆", "武汉天河国际机场T3离境退税..." -> "武汉天河国际机场")
_HOST_SUFFIX_RE = re.compile(
    r'(?:T[1-4]|航站楼)?(?:'
    r'境外来宾支付服务中心|支付服务中心|离境退税与行李寄存服务|离境退税(?:点|柜台|服务)?|'
    r'观众寄存处|行李寄存(?:处|柜台|服务)?|自助行李寄存(?:服务|点)?|失物招领(?:处|中心)?|'
    r'国际医疗部|涉外医疗部|外宾门诊|特需门诊|游客(?:服务)?中心|旅游咨询(?:中心|点)|'
    r'主题邮局|文创(?:店|馆|商店)|老年爵士酒吧|爵士酒吧|夜游船|游船|竹筏漂流|漂流|'
    r'演出|实景演出|夜景|步行街|商业街|景区|旅游区|度假区|旗舰店|专卖店|直营店|分店|总店'
    r').*$'
)
_BARE_CITY_NAMES = frozenset(
    {v[3] for v in TOP30_CITIES.values()}
    | {v[3] + '市' for v in TOP30_CITIES.values()}
    | set(TOP30_CITIES.keys())
    | {'china', '中国', '香港特别行政区', '澳门特别行政区', 'hongkong', 'macao'}
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def norm_label(s: str) -> str:
    s = _PAREN_RE.sub('', s)
    s = _PUNCT_RE.sub('', s)
    return s.casefold().strip()


def is_safe_match_term(norm: str, city: str) -> bool:
    if not norm or norm in _BARE_CITY_NAMES:
        return False
    zh_city = TOP30_CITIES[city][3]
    if norm in (zh_city, zh_city + '市', city):
        return False
    has_cjk = any('\u4e00' <= ch <= '\u9fff' for ch in norm)
    return len(norm) >= (2 if has_cjk else 4)


def in_city_bounds(city: str, lat: float, lng: float) -> bool:
    c_south, c_north, c_west, c_east = placelib.CHINA_WGS84_BOX
    if not (c_south <= lat <= c_north and c_west <= lng <= c_east):
        return False
    if city in placelib.CITY_BOXES:
        south, north, west, east = placelib.CITY_BOXES[city]
        if not (south <= lat <= north and west <= lng <= east):
            return False
    c_lat, c_lng, max_km, _ = TOP30_CITIES[city]
    return haversine_km(c_lat, c_lng, lat, lng) <= max_km


def city_bbox(city: str) -> tuple[float, float, float, float]:
    """Return (south, north, west, east) for Wikidata SPARQL wikibase:box."""
    if city in placelib.CITY_BOXES:
        s, n, w, e = placelib.CITY_BOXES[city]
        return float(s), float(n), float(w), float(e)
    c_lat, c_lng, max_km, _ = TOP30_CITIES[city]
    dlat = max_km / 111.0
    dlng = max_km / (111.0 * max(0.2, math.cos(math.radians(c_lat))))
    return round(c_lat - dlat, 4), round(c_lat + dlat, 4), round(c_lng - dlng, 4), round(c_lng + dlng, 4)


def http_get_json(url: str, *, retries: int = 3, timeout_s: float = 35.0) -> dict[str, Any] | None:
    req = Request(
        url,
        headers={
            'User-Agent': USER_AGENT,
            'Accept': 'application/sparql-results+json, application/json',
        },
    )
    for attempt in range(retries):
        try:
            with urlopen(req, timeout=timeout_s) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            code = getattr(exc, 'code', None)
            if code in (429, 500, 502, 503, 504) or attempt < retries - 1:
                time.sleep(2.0 * (attempt + 1))
                continue
            return None
    return None


_QID_URL_RE = re.compile(r'wikidata\.org/(?:wiki|entity)/(Q[1-9][0-9]*)')


def sparql_city_index(city: str) -> dict[str, list[tuple[str, float, float]]]:
    """Fetch all Wikidata POI entities with P625 coords + zh/en labels inside the city bounding box.

    Explicitly filters out broad geographic features (rivers, lakes, streets, roads, regions)
    via `FILTER NOT EXISTS` on `wdt:P31` so POIs never snap to water-body centroids or axes.
    """
    south, north, west, east = city_bbox(city)
    excluded_vals = ' '.join(EXCLUDED_WIKIDATA_P31_CLASSES)
    query = f"""
    SELECT ?item ?coord ?lbl WHERE {{
      SERVICE wikibase:box {{
        ?item wdt:P625 ?coord .
        bd:serviceParam wikibase:cornerWest "Point({west} {south})"^^geo:wktLiteral .
        bd:serviceParam wikibase:cornerEast "Point({east} {north})"^^geo:wktLiteral .
      }}
      FILTER NOT EXISTS {{
        VALUES ?badClass {{ {excluded_vals} }}
        ?item wdt:P31 ?badClass .
      }}
      ?item rdfs:label ?lbl .
      FILTER(LANG(?lbl) IN ("zh", "zh-hans", "zh-cn", "zh-hant", "zh-hk", "zh-tw", "en"))
    }} LIMIT 25000
    """
    url = f'{WIKIDATA_SPARQL_URL}?{urlencode({"query": query, "format": "json"})}'
    data = http_get_json(url, retries=3, timeout_s=45.0)
    index: dict[str, list[tuple[str, float, float]]] = {}
    if not data:
        return index
    for b in data.get('results', {}).get('bindings', []):
        item_uri = b.get('item', {}).get('value', '')
        lbl = b.get('lbl', {}).get('value', '')
        coord_str = b.get('coord', {}).get('value', '')
        m_qid = _QID_URL_RE.search(item_uri)
        m_pt = _WKT_POINT_RE.search(coord_str)
        if not m_qid or not m_pt or not lbl:
            continue
        qid = m_qid.group(1)
        if qid in EXCLUDED_WIKIDATA_QIDS:
            continue
        lng, lat = round(float(m_pt.group(1)), 6), round(float(m_pt.group(2)), 6)
        if not in_city_bounds(city, lat, lng):
            continue
        n = norm_label(lbl)
        if n:
            index.setdefault(n, []).append((qid, lat, lng))
    return index


def wb_get_entities(qids: list[str]) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for i in range(0, len(qids), 50):
        batch = qids[i:i + 50]
        params = {
            'action': 'wbgetentities',
            'ids': '|'.join(batch),
            'props': 'claims',
            'format': 'json',
        }
        data = http_get_json(f'{WIKIDATA_API_URL}?{urlencode(params)}', retries=3, timeout_s=20.0)
        if not data:
            continue
        for qid, ent in data.get('entities', {}).items():
            for claim in ent.get('claims', {}).get('P625', []):
                dv = claim.get('mainsnak', {}).get('datavalue', {}).get('value', {})
                if isinstance(dv, dict) and 'latitude' in dv and 'longitude' in dv:
                    out[qid] = (round(float(dv['latitude']), 6), round(float(dv['longitude']), 6))
                    break
        time.sleep(0.3)
    return out


def harvest_candidate_qids(city: str) -> dict[str, set[str]]:
    cand_path = PLACES_DIR / 'candidates' / f'{city}.cand.json'
    if not cand_path.is_file():
        return {}
    try:
        doc = json.loads(cand_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    by_name: dict[str, set[str]] = {}
    items = doc.get('candidates', doc.get('places', [])) if isinstance(doc, dict) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        qids: set[str] = set()
        for sig in item.get('external_signals') or []:
            if isinstance(sig, dict) and isinstance(sig.get('url'), str):
                m = _QID_URL_RE.search(sig['url'])
                if m:
                    qids.add(m.group(1))
        if not qids:
            continue
        for key in ('name_zh', 'name_en'):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                by_name.setdefault(norm_label(val), set()).update(qids)
    return by_name


def place_name_norms(city: str, place: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Return `(direct_norms, host_norms)` for strict 2-stage matching."""
    zh_city = TOP30_CITIES[city][3]
    direct: set[str] = set()
    host_norms: set[str] = set()

    def _add_term(target: set[str], s: str) -> None:
        n = norm_label(s)
        if is_safe_match_term(n, city):
            target.add(n)
            if not n.startswith(zh_city):
                target.add(zh_city + n)
            elif is_safe_match_term(n[len(zh_city):], city):
                target.add(n[len(zh_city):])

    for val in [place.get('name_zh'), *(place.get('aliases_zh') or [])]:
        if isinstance(val, str) and val.strip():
            has_branch_or_campus = bool(_BRANCH_OR_CAMPUS_QUALIFIER_RE.search(val))
            if has_branch_or_campus:
                # Never blindly strip parentheticals or suffixes when a branch/campus/hospital qualifier is present.
                full_norm = _PUNCT_RE.sub('', val).casefold().strip()
                if is_safe_match_term(full_norm, city):
                    direct.add(full_norm)
                continue
            stripped = _PAREN_RE.sub('', val).strip()
            _add_term(direct, stripped)
            host = _HOST_SUFFIX_RE.sub('', stripped).strip()
            if host and host != stripped:
                _add_term(host_norms, host)

    for val in [place.get('name_en'), *(place.get('aliases_en') or [])]:
        if isinstance(val, str) and val.strip():
            stripped = _PAREN_RE.sub('', val).strip()
            n = norm_label(stripped)
            if is_safe_match_term(n, city):
                direct.add(n)

    return direct, host_norms


def pick_unambiguous(city: str, candidates: list[tuple[str, float, float]]) -> tuple[str, float, float] | None:
    valid = [(q, lat, lng) for (q, lat, lng) in candidates if in_city_bounds(city, lat, lng)]
    if not valid:
        return None
    by_q: dict[str, tuple[str, float, float]] = {}
    for q, lat, lng in valid:
        by_q.setdefault(q, (q, lat, lng))
    uniq = list(by_q.values())
    if len(uniq) == 1:
        return uniq[0]
    base = uniq[0]
    if all(haversine_km(base[1], base[2], u[1], u[2]) <= 2.5 for u in uniq[1:]):
        uniq.sort(key=lambda u: int(u[0][1:]))
        return uniq[0]
    return None


def backfill_city(city: str, *, dry_run: bool = False) -> dict[str, Any]:
    path = PLACES_DIR / f'{city}.v1.json'
    doc = json.loads(path.read_text(encoding='utf-8'))
    places = doc['places']
    before_cov = sum(1 for p in places if p.get('location') is not None)
    missing = [p for p in places if p.get('location') is None]
    if not missing:
        return {'city': city, 'total': len(places), 'before': before_cov, 'added': 0, 'after': before_cov, 'box_labels': 0}

    box_index = sparql_city_index(city)
    cand_qids_map = harvest_candidate_qids(city)
    cand_qids_needed: set[str] = set()
    place_terms: dict[str, tuple[set[str], set[str]]] = {}
    for p in missing:
        direct, host_norms = place_name_norms(city, p)
        place_terms[p['id']] = (direct, host_norms)
        for n in direct:
            cand_qids_needed.update(cand_qids_map.get(n, set()))
    cand_coords = wb_get_entities(sorted(cand_qids_needed)) if cand_qids_needed else {}

    matched: dict[str, tuple[str, float, float]] = {}
    for p in missing:
        direct, host_norms = place_terms[p['id']]
        direct_cands: list[tuple[str, float, float]] = []
        for n in direct:
            direct_cands.extend(box_index.get(n, []))
            for qid in cand_qids_map.get(n, set()):
                if qid in cand_coords:
                    lat, lng = cand_coords[qid]
                    direct_cands.append((qid, lat, lng))
        hit = pick_unambiguous(city, direct_cands)
        if not hit and host_norms:
            host_cands: list[tuple[str, float, float]] = []
            for n in host_norms:
                host_cands.extend(box_index.get(n, []))
            hit = pick_unambiguous(city, host_cands)
        if hit:
            matched[p['id']] = hit

    added = 0
    for p in places:
        if p.get('location') is None and p['id'] in matched:
            qid, lat, lng = matched[p['id']]
            p['location'] = {
                'wgs84': {'lat': lat, 'lng': lng},
                'method': 'wikidata-cc0',
                'coord_source': 'wikidata_cc0',
                'license': 'CC0-1.0',
                'wikidata_qid': qid,
                'geocoded_on': TODAY,
                'verified_at': TODAY,
            }
            added += 1

    if added > 0 and not dry_run:
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    time.sleep(0.8)  # polite spacing between city SPARQL requests
    return {
        'city': city,
        'total': len(places),
        'before': before_cov,
        'added': added,
        'after': before_cov + added,
        'box_labels': len(box_index),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Backfill CC0 Wikidata WGS-84 coordinates for Top 30 cities.')
    parser.add_argument('--apply', action='store_true', help='Write updated city files in place')
    parser.add_argument('--dry-run', action='store_true', help='Run queries without writing files')
    parser.add_argument('--cities', nargs='*', default=None, help='Subset of Top 30 cities to process')
    args = parser.parse_args(argv)

    cities = args.cities if args.cities else list(TOP30_CITIES.keys())
    unknown = [c for c in cities if c not in TOP30_CITIES]
    if unknown:
        print(f'Unknown cities: {unknown}', file=sys.stderr)
        return 2

    dry_run = not args.apply or args.dry_run
    tot_all = tot_before = tot_added = 0
    for city in cities:
        r = backfill_city(city, dry_run=dry_run)
        tot_all += r['total']
        tot_before += r['before']
        tot_added += r['added']
        print(
            f"{city:12s}: {r['before']:3d}/{r['total']:3d} ({r['before']/r['total']*100:5.1f}%) "
            f"-> {r['after']:3d}/{r['total']:3d} ({r['after']/r['total']*100:5.1f}%) [+{r['added']:2d}] "
            f"(box_labels={r['box_labels']})",
            flush=True,
        )

    print(
        f"\nSUMMARY ({'DRY-RUN' if dry_run else 'APPLIED'}): "
        f"{tot_before}/{tot_all} ({tot_before/tot_all*100:.1f}%) -> "
        f"{tot_before+tot_added}/{tot_all} ({(tot_before+tot_added)/tot_all*100:.1f}%) [+{tot_added}]",
        flush=True,
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
