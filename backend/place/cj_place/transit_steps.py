"""The rides of one city transit route: line, boarding stop, alighting stop, exit (#2836 box 4).

Only these four names are read out of the provider's answer; the answer itself is not kept. A route whose rides cannot
all be named is no route here: the caller shows no card and the answer stays text.
"""
from dataclasses import dataclass

from .rich_routes import _decode, _transit_estimate

MAX_RIDES = 5
MAX_NAME = 60
# A leg of any other kind (a taxi ride, say) would be left out of the steps, so it makes the option no route.
SEGMENT_KEYS = frozenset({'walking', 'bus', 'entrance', 'exit'})


@dataclass(frozen=True)
class Ride:
    line: str
    board: str
    alight: str
    exit: str | None


def _name(value):
    if type(value) is not str or not value.strip() or len(value) > MAX_NAME or not value.isprintable():
        raise ValueError('transit_name')
    return value.strip()


def _exit(segment):
    value = segment.get('exit')
    if not isinstance(value, dict):
        return None
    try:
        return _name(value.get('name'))
    except ValueError:
        return None


def _rides(option):
    rides = []
    for segment in option['segments']:
        if any(value not in (None, {}, [], '') for key, value in segment.items() if key not in SEGMENT_KEYS):
            raise ValueError('transit_leg')
        bus = segment.get('bus')
        if bus in (None, {}, []):
            continue
        line, = bus['buslines']
        rides.append(Ride(_name(line['name']), _name(line['departure_stop']['name']), _name(line['arrival_stop']['name']),
                          _exit(segment)))
    if not 1 <= len(rides) <= MAX_RIDES:
        raise ValueError('transit_rides')
    return tuple(rides)


def rides(request, body):
    """The first option whose geometry joins the asked endpoints and whose rides are all named, or None.

    Raises ValueError when the body is not a successful answer at all. `request` is rich_routes.prepare's request for a
    CityRoute in transit mode."""
    value = _decode(body)
    if value.get('status') != '1' or value.get('infocode') != '10000':
        raise ValueError('transit_response')
    route = value.get('route')
    options = route.get('transits') if isinstance(route, dict) else None
    if not isinstance(options, list) or len(options) > 32:
        raise ValueError('bounded_transit_options_required')
    for option in options:
        try:
            _transit_estimate(request.query, option)
            return _rides(option)
        except (KeyError, TypeError, ValueError):
            continue
    return None
