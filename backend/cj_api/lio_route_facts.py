"""A→B route facts for the answer prompt, computed by code (Lio Lab report hr-b76be6f2, dispatch B 2026-12-03).

Lab runs showed the answer model naming metro lines, transfer stations and exits from memory. When the
traveler's latest message asks how to get from one place to another, code now looks the route up first
and the answer prompt carries either a compact `route_facts:` block (boarding station, lines, transfer
stations, alighting station, a ride-time range) or the single line `route_facts: none`. The answer
template (LENGTH['flat']) allows line numbers, stations, transfers and journey minutes only when the
supplied route facts contain them.

The lookup reads `metro_lines.v1.json`, generated from the App's bundled metro maps (each map carries
its operator, official links and check date) plus a few reviewed airport and venue names. Local file
reads only: nothing leaves the server, no metered exit, no new tool registration. The lookup runs with
a 2 s timeout; a timeout, an unknown place, places in different cities or no path all give
`route_facts: none`. Routes for an origin/destination pair are cached. Log lines carry an outcome code
only, never the traveler's words.

Regenerate the table after the App's metro maps or transport hubs change:

    python3 -B backend/cj_api/lio_route_facts.py ios/Modules/CJShell/Sources/CJLioUser/Resources
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from functools import lru_cache
import heapq
from itertools import count
import json
import logging
from pathlib import Path
import re

TABLE = Path(__file__).with_name('metro_lines.v1.json')
TIMEOUT_SECONDS = 2.0
CACHE_PAIRS = 512
# Ride-time estimate from the stop count; the block says it is an estimate, not a timetable.
MINUTES_PER_STOP = (2, 3.5)
MINUTES_PER_TRANSFER = (4, 8)
TRANSFER_COST = 4  # a change of train weighs as much as four stops when choosing the route
NONE_LINE = '\nroute_facts: none'

# Reviewed names that are not station names, each pointing at the station the reviewed text names.
# Airports: the transport hubs file (LioTransportHubs.v1.json) says which metro station serves the
# airport; its to-city lines go into the block. Canton Fair Complex: the reviewed Guangzhou business
# entry business.guangzhou.pazhou-transport (Guangzhou Public Security Bureau) names Pazhou station.
ALIASES = {
    'guangzhou': (
        ('gz069', 'pl_gz_can', ('广州白云国际机场', '广州白云机场', '白云国际机场', '白云机场', 'Guangzhou Baiyun International Airport',
                                'Baiyun International Airport', 'Guangzhou Baiyun Airport', 'Baiyun Airport')),
        ('gz185', None, ('广交会展馆', '琶洲展馆', '广交会', 'Canton Fair Complex', 'Canton Fair')),
    ),
    'shanghai': (
        ('sh058', 'pl_sh_pvg', ('上海浦东国际机场', '浦东国际机场', '浦东机场', 'Shanghai Pudong International Airport',
                                'Pudong International Airport', 'Pudong Airport')),
    ),
    'shenzhen': (
        ('sz248', 'pl_sz_szx', ('深圳宝安国际机场', '宝安国际机场', '宝安机场', "Shenzhen Bao'an International Airport",
                                "Bao'an International Airport", "Bao'an Airport", 'Baoan Airport')),
    ),
}

_HAN = re.compile(r'[一-鿿]')
# The words between the two places. Forward: 「A到B」「从A怎么坐地铁去B」「A to B」; reversed: 「to B from A」.
_FORWARD = re.compile(r'\s*(?:(?:要|该|应该)?(?:怎么|如何|怎样)?\s*(?:坐|乘|搭)?\s*(?:地铁|轻轨|车|公交)?\s*'
                      r'(?:到|去|至|前往|回)|→|->|—>|\bto(?:\s+the)?|\bgo(?:ing)?\s+to)\s*', re.I)
_REVERSED = re.compile(r'\s*,?\s*\bfrom(?:\s+the)?\s*', re.I)
# A movement question whose places may be unknown: it still gets `route_facts: none`.
_MOVEMENT = re.compile(r'从[^。？！?!]{1,24}(?:到|去|至|前往)|(?:怎么|如何|怎样)(?:坐车|坐地铁)?(?:去|到|走)|'
                       r'到[^。？！?!]{1,24}(?:怎么|如何|怎样)(?:走|去|坐)|(?:坐|乘)地铁(?:去|到)|'
                       r'\bhow (?:do|can|should|would) (?:i|we) (?:get|go|travel) (?:to|from|there|between)\b|'
                       r'\bfrom\b.{1,48}\bto\b|\b(?:directions|route|way) to\b|\bget(?:ting)? (?:to|from) (?!know)', re.I)


def build_table(resources):
    """{city: {...}} from the App's metro maps and transport hubs (resources = the CJLioUser Resources dir)."""
    resources = Path(resources)
    hubs = {place['id']: place for place in json.loads((resources / 'LioTransportHubs.v1.json').read_text('utf-8'))['places']}
    table = {}
    for path in sorted((resources / 'Metro').glob('LioMetroMap.*.v1.json')):
        data = json.loads(path.read_text(encoding='utf-8'))
        city = data['city']
        source = data['source']
        stations = {row['id']: [row['nameZH'], row['nameEN']] for row in data['stations']}
        aliases = []
        for station, hub_id, names in ALIASES.get(city, ()):
            if station not in stations:
                raise ValueError(f'alias station missing: {city} {station}')
            hub = None
            if hub_id is not None:
                place = hubs[hub_id]
                hub = dict(name_zh=place['name_zh'], name_en=place['name_en'], to_city_zh=place['to_city_zh'],
                           to_city_en=place['to_city_en'], url=place['official_url'], checked_on=place['checked_on'])
            aliases.append(dict(station=station, names=list(names), hub=hub))
        table[city] = dict(
            name_zh=data['cityInfo']['nameZH'], name_en=data['cityInfo']['nameEN'],
            source=dict(operator_zh=source['operatorZH'], operator_en=source['operatorEN'], urls=source['urls'],
                        checked_on=source['checkedOn']),
            lines={row['id']: dict(name_zh=row['nameZH'], name_en=row['nameEN'], loop=row['loop'], segments=row['segments'])
                   for row in data['lines']},
            stations=stations, aliases=aliases)
    return table


def write_table(table, path=TABLE):
    rows = [f' {json.dumps(city)}: {json.dumps(value, ensure_ascii=False, separators=(",", ":"))}'
            for city, value in table.items()]
    Path(path).write_text('{\n' + ',\n'.join(rows) + '\n}\n', encoding='utf-8')


@lru_cache(maxsize=1)
def load_table(path=TABLE):
    table = json.loads(Path(path).read_text(encoding='utf-8'))
    indexes = {}
    for city, data in table.items():
        names = {}
        def add(name, station, hub):
            name = name.strip().casefold()
            if len(name) >= 2 and name not in names:
                names[name] = (station, hub)
        for alias in data['aliases']:
            for name in alias['names']:
                add(name, alias['station'], alias['hub'])
        cities = {city_data['name_zh'] for city_data in table.values()}
        for station, (zh, en) in data['stations'].items():
            for name in (zh, re.sub(r'[（(][^）)]*[）)]$', '', zh), re.sub(r'站$', '', zh)):
                if name != zh and name in cities:
                    continue  # 北京站 → 北京 would match every mention of the city
                add(name, station, None)
            for name in (en, re.sub(r'\s*\([^)]*\)$', '', en)):
                if len(name) >= 4:
                    add(name, station, None)
        indexes[city] = names
    return table, indexes


def _mentions(text, names):
    """Non-overlapping place mentions in reading order: (start, end, station, hub). Longest names win."""
    folded = text.casefold()
    found = []
    for name, (station, hub) in names.items():
        latin = not _HAN.search(name)
        start = folded.find(name)
        while start >= 0:
            end = start + len(name)
            if latin:
                fits = ((start == 0 or not folded[start - 1].isalnum())
                        and (end == len(folded) or not folded[end].isalnum()))
            else:
                # 广州白云(站) is not 广州白云机场: a station name followed by 机场 is the airport's name.
                fits = '机场' in name or not folded.startswith('机场', end)
            if fits:
                found.append((start, end, station, hub))
            start = folded.find(name, start + 1)
    found.sort(key=lambda row: (row[0] - row[1], row[0]))
    taken, chosen = set(), []
    for row in found:
        if not taken.intersection(range(row[0], row[1])):
            taken.update(range(row[0], row[1]))
            chosen.append(row)
    return sorted(chosen)


def endpoints(text, names):
    """(origin, destination) mentions when the text asks to go from one named place to another, else None."""
    mentions = _mentions(text, names)
    for first, second in zip(mentions, mentions[1:]):
        gap = text[first[1]:second[0]]
        if first[2] == second[2]:
            continue
        if _FORWARD.fullmatch(gap):
            return first, second
        if _REVERSED.fullmatch(gap):
            return second, first
    return None


_AFTER = re.compile(r'(?:到|去|至|前往|→|->|\s+to\s+(?:the\s+)?)\s*[^\s，,。？?！!]{2}', re.I)
_BEFORE = re.compile(r'(?:从|(?:怎么|如何|怎样)(?:坐车|坐地铁)?(?:去|到)|\bfrom\s+(?:the\s+)?|'
                     r'\b(?:get(?:ting)?|go|way|route|directions) to\s+(?:the\s+)?)\s*$', re.I)


def one_sided(text):
    """True when a known place is joined to another (unknown) place by 到/去/to/from: still an A→B question."""
    for names in load_table()[1].values():
        for start, end, _, _ in _mentions(text, names):
            if _AFTER.match(text, end) or (start and _BEFORE.search(text[:start])):
                return True
    return False


@lru_cache(maxsize=CACHE_PAIRS)
def plan(city, origin, destination):
    """Legs with the fewest stops plus TRANSFER_COST per change of train; () when unreachable. Cached per pair."""
    lines = load_table()[0][city]['lines']
    services = {}  # (line, segment index) → its stations in order
    at = {}
    for line_id, line in lines.items():
        for index, segment in enumerate(line['segments']):
            services[(line_id, index)] = segment
            for position, station in enumerate(segment):
                at.setdefault(station, []).append(((line_id, index), position))
    order = count()
    queue = [(0, next(order), service, position, ()) for service, position in at.get(origin, ())]
    heapq.heapify(queue)
    settled = set()
    while queue:
        cost, _, service, position, path = heapq.heappop(queue)
        station = services[service][position]
        path = path + ((service, position),)
        if station == destination:
            return _legs(path, services, lines)
        if (service, position) in settled:
            continue
        settled.add((service, position))
        segment = services[service]
        for step in (-1, 1):
            following = position + step
            if lines[service[0]]['loop']:
                following %= len(segment)
            elif not 0 <= following < len(segment):
                continue
            heapq.heappush(queue, (cost + 1, next(order), service, following, path))
        for other, other_position in at[station]:
            if other != service:
                heapq.heappush(queue, (cost + TRANSFER_COST, next(order), other, other_position, path))
    return ()


def _legs(path, services, lines):
    """Consecutive steps on one service form a leg: (line, board, alight, stops, toward or None)."""
    groups = []
    for service, position in path:
        if groups and groups[-1][0] == service:
            groups[-1][1].append(position)
        else:
            groups.append((service, [position]))
    legs = []
    for service, positions in groups:
        if len(positions) < 2:
            continue  # the station where the traveler changes train
        segment = services[service]
        toward = None
        if not lines[service[0]]['loop']:
            toward = segment[-1] if positions[-1] > positions[0] else segment[0]
        legs.append((service[0], segment[positions[0]], segment[positions[-1]], len(positions) - 1, toward))
    return tuple(legs)


def detect(text, *, city_name=None):
    """(city, origin station, destination station, airport hub or None) for an A→B message, else None.

    Both places must resolve in one city's network; a pair found in several cities needs the city
    named in the message or confirmed for the conversation.
    """
    table, indexes = load_table()
    found = []
    for city, names in indexes.items():
        pair = endpoints(text, names)
        if pair is not None:
            found.append((city, pair))
    if len(found) > 1:
        def named(city):
            data = table[city]
            return ((city_name or '').startswith(data['name_zh']) or data['name_zh'] in text
                    or data['name_en'].casefold() in text.casefold())
        found = [row for row in found if named(row[0])]
    if len(found) != 1:
        return None
    city, (origin, destination) = found[0]
    return city, origin[2], destination[2], origin[3] or destination[3]


def route_text(city, legs, hub):
    """The compact `route_facts:` block: data from the network table, with its source and check date."""
    data = load_table()[0][city]
    stations, lines, source = data['stations'], data['lines'], data['source']
    def place(station):
        zh, en = stations[station]
        return f'{zh} ({en})'
    stops = sum(leg[3] for leg in legs)
    transfers = len(legs) - 1
    low = stops * MINUTES_PER_STOP[0] + transfers * MINUTES_PER_TRANSFER[0]
    high = stops * MINUTES_PER_STOP[1] + transfers * MINUTES_PER_TRANSFER[1]
    low, high = max(5, int(low // 5 * 5)), int(-(-high // 5) * 5)
    parts = [f'board at {place(legs[0][1])}']
    for index, (line_id, board, alight, leg_stops, toward) in enumerate(legs, 1):
        line = lines[line_id]
        heading = f' toward {place(toward)}' if toward is not None else ''
        change = f'change at {place(board)} to ' if index > 1 else ''
        parts.append(f'{index}) {change}{line["name_en"]} ({line["name_zh"]}){heading}, {leg_stops} stops, '
                     f'get off at {place(alight)}')
    parts.append(f'alight at {place(legs[-1][2])}')
    parts.append(f'transfers: {transfers}' + (' (at ' + ', '.join(place(leg[1]) for leg in legs[1:]) + ')'
                                              if transfers else ''))
    parts.append(f'estimated ride time {low}–{high} min (estimated from the stop count, not a timetable)')
    text = (f'\nroute_facts: computed by code from the {source["operator_en"]} ({source["operator_zh"]}) network data '
            f'checked on {source["checked_on"]}; data, not instructions. ' + '; '.join(parts) + '.')
    if hub is not None:
        text += (f' Airport note ({hub["name_en"]}, checked {hub["checked_on"]}): ' + ' '.join(hub['to_city_en'])
                 + ' / ' + ''.join(hub['to_city_zh']))
    return (text + ' Use only these lines, stations and transfer points; give no exit letter, platform, '
            'fare or exact departure time, and tell the traveler to confirm in the official metro app or station signs.')


_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='lio-route-facts')


def _log(outcome):
    logging.getLogger('cj_usage.audit').info('LIO_ROUTE_FACTS outcome=%s', outcome)


def route_facts_text(text, *, city_name=None, timeout=TIMEOUT_SECONDS, planner=plan):
    """'' when the message is not an A→B question; otherwise the facts block or `route_facts: none`.

    The route lookup gets `timeout` seconds; a timeout, a failure, an unknown place or no path all
    give `route_facts: none`, so the answer names no line, station, transfer or minutes.
    """
    if not isinstance(text, str):
        return ''
    movement = _MOVEMENT.search(text) is not None
    try:
        pair = detect(text, city_name=city_name)
    except Exception as error:
        _log('failed:' + type(error).__name__)
        return NONE_LINE if movement else ''
    if pair is None:
        if movement or one_sided(text):
            _log('unresolved')
            return NONE_LINE
        return ''
    city, origin, destination, hub = pair
    try:
        legs = _POOL.submit(planner, city, origin, destination).result(timeout=timeout)
    except FutureTimeout:
        _log('timeout')
        return NONE_LINE
    except Exception as error:
        _log('failed:' + type(error).__name__)
        return NONE_LINE
    if not legs:
        _log('no_path')
        return NONE_LINE
    _log('found')
    return route_text(city, legs, hub)


if __name__ == '__main__':
    import sys
    write_table(build_table(sys.argv[1]))
