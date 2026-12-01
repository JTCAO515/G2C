"""Explicit day-ordinal calendars; no date, source or publishing inference."""
from copy import deepcopy
from datetime import date, datetime, timedelta
import re

from cj_place.models import Coordinate, identifier as provider_id

from .structured import FieldRejected, SourceRejected, _check, _date, _fields, _text
from .structured_v2 import validate_document as validate_legacy_fields

VERSION = 'structured.3'
ITEM_FIELDS = frozenset({'id', 'text', 'verification', 'evidence', 'schedule', 'fixed', 'source_category', 'source_refs'})
PLACE_FIELDS = {'unverified': frozenset({'state', 'provider', 'checked_at'}),
                'matched': frozenset({'state', 'provider', 'checked_at', 'amap_id', 'name', 'coordinate', 'address'})}
_CHECKED_AT = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')


def _checked_at(value, path):
    """UTC seconds `YYYY-MM-DDTHH:MM:SSZ`: when the check ran. Format only; it is no evidence about the place."""
    if type(value) is not str or _CHECKED_AT.fullmatch(value) is None:
        raise FieldRejected(path, 'UTC second timestamp required')
    try:
        datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
    except ValueError:
        raise FieldRejected(path, 'valid UTC second timestamp required') from None


def _place_coordinate(value, path):
    _fields(value, {'raw', 'longitude', 'latitude', 'crs'}, path, 'lossless provider coordinate required')
    try:
        coordinate = Coordinate(value['raw'])
    except (ValueError, TypeError):
        raise FieldRejected(path, 'lossless GCJ-02 coordinate required') from None
    if value != dict(raw=coordinate.raw, longitude=str(coordinate.longitude),
                     latitude=str(coordinate.latitude), crs='GCJ-02'):
        raise SourceRejected(path, 'raw GCJ-02 only; no conversion or rounding')


def validate_place(place, path='place'):
    """The optional item `place` (the result of checking the item's place name on Amap), shape only.

    `unverified` says the check ran and found no strictly matching place (or could not run): provider and time
    only. `matched` carries the provider's own id, name, original GCJ-02 coordinate and address (or null). It
    never renames the item, adds no source and attests nothing about opening, booking or feasibility.
    """
    if type(place) is not dict or place.get('state') not in PLACE_FIELDS:
        raise FieldRejected(path, 'unverified or matched place check required')
    _fields(place, PLACE_FIELDS[place['state']], path, 'exact place check fields required')
    if place['provider'] != 'amap':
        raise FieldRejected(path + '.provider', 'amap required')
    _checked_at(place['checked_at'], path + '.checked_at')
    if place['state'] == 'matched':
        try:
            provider_id(place['amap_id'])
        except (ValueError, TypeError):
            raise FieldRejected(path + '.amap_id', 'provider identifier required') from None
        _check(path + '.name', 'bounded explicit place name', _text, place['name'], 500)
        _place_coordinate(place['coordinate'], path + '.coordinate')
        if place['address'] is not None:
            _check(path + '.address', 'bounded explicit address or null', _text, place['address'], 500)


def place_unverified(checked_at):
    result = dict(state='unverified', provider='amap', checked_at=checked_at)
    validate_place(result)
    return result


def place_matched(checked_at, amap_id, name, raw, address=None):
    """`raw` is the provider's original `longitude,latitude` text; longitude/latitude are derived from it."""
    coordinate = Coordinate(raw)
    result = dict(state='matched', provider='amap', checked_at=checked_at, amap_id=amap_id, name=name,
                  coordinate=dict(raw=coordinate.raw, longitude=str(coordinate.longitude),
                                  latitude=str(coordinate.latitude), crs='GCJ-02'), address=address)
    validate_place(result)
    return result


def calendar_dates(start, count):
    """Internal arithmetic over an already parsed date and explicit day count."""
    try:
        return tuple((start + timedelta(days=i)).isoformat() for i in range(count))
    except OverflowError:
        raise FieldRejected('calendar.start_date', 'calendar range exceeds representable dates') from None


def legacy_validation_view(document):
    """Validation-only copy. Never stored or returned under a different version."""
    result = dict(content_version='structured.2', title=document['title'],
                  sources=document['sources'], items=deepcopy(document['items']))
    dated = document['calendar']['state'] == 'dated'
    for item in result['items']:
        item.pop('place', None)      # the optional place check is not part of the legacy grammar
        for edge in ('start', 'end'):
            event = item['schedule'][edge]
            index = event.pop('day_index')
            event['date'] = (dict(state='known', value=document['days'][index-1]['date'])
                             if dated else dict(state='unknown'))
    return result


def validate_document(document):
    _fields(document, {'content_version', 'title', 'calendar', 'days', 'items', 'sources', 'date_checks'},
            'document', 'exact structured.3 document required')
    if document['content_version'] != VERSION:
        raise FieldRejected('content_version', 'structured.3 required')
    calendar = document['calendar']
    if type(calendar) is not dict or calendar.get('state') not in ('undated', 'dated'):
        raise FieldRejected('calendar', 'explicit undated/dated calendar required')
    dated = calendar['state'] == 'dated'
    _fields(calendar, {'state', 'start_date'} if dated else {'state'}, 'calendar', 'exact calendar fields required')
    days = document['days']
    if type(days) is not list or not days:
        raise FieldRejected('days', 'explicit nonempty days required')
    if dated:
        _date(calendar['start_date'])
        expected = calendar_dates(date.fromisoformat(calendar['start_date']), len(days))
    for index, day in enumerate(days, 1):
        _fields(day, {'day_index', 'date'} if dated else {'day_index'}, f'days[{index-1}]', 'exact calendar day required')
        if type(day['day_index']) is not int or day['day_index'] != index:
            raise FieldRejected(f'days[{index-1}].day_index', 'contiguous positive integer day indices required')
        if dated and day['date'] != expected[index-1]:
            raise FieldRejected(f'days[{index-1}].date', 'date must equal start plus ordinal minus one')
    if type(document['items']) is not list or not 1 <= len(document['items']) <= 60:
        raise FieldRejected('items', 'bounded structured items required')
    for index, item in enumerate(document['items']):
        has_place = type(item) is dict and 'place' in item
        _fields(item, ITEM_FIELDS | {'place'} if has_place else ITEM_FIELDS, f'items[{index}]', 'exact structured item required')
        if has_place:
            validate_place(item['place'], f'items[{index}].place')
        _fields(item['schedule'], {'start', 'end'}, f'items[{index}].schedule', 'exact schedule required')
        for edge in ('start', 'end'):
            event = item['schedule'][edge]
            path = f'items[{index}].schedule.{edge}'
            _fields(event, {'day_index', 'time', 'timezone', 'utc_offset'}, path, 'exact ordinal event required')
            if type(event['day_index']) is not int or not 1 <= event['day_index'] <= len(days):
                raise FieldRejected(path + '.day_index', 'event day outside explicit calendar')
            if not dated and type(event['utc_offset']) is dict and event['utc_offset'].get('state') == 'known':
                raise FieldRejected(path + '.utc_offset', 'undated event has no resolved instant offset')
    # Reuse unchanged field, Observation, fixed, source-record and evidence rules.
    validate_legacy_fields(legacy_validation_view(document))
    checks = document['date_checks']
    if type(checks) is not list or len(checks) != 2:
        raise FieldRejected('date_checks', 'both date-dependent check results required')
    kinds = set()
    item_ids = {i['id'] for i in document['items']}
    for index, check in enumerate(checks):
        path = f'date_checks[{index}]'
        _fields(check, {'kind', 'state', 'day_indices', 'item_ids', 'reason', 'evidence_refs'}, path,
                'exact date-check result required')
        if check['kind'] not in ('weather', 'day_opening') or check['kind'] in kinds:
            raise FieldRejected(path + '.kind', 'distinct date-check kinds required')
        kinds.add(check['kind'])
        if check['state'] not in ('not_checked', 'unknown', 'clear', 'conflict'):
            raise FieldRejected(path + '.state', 'explicit date-check state required')
        indices, ids, refs = check['day_indices'], check['item_ids'], check['evidence_refs']
        if (type(indices) is not list or not indices or any(type(i) is not int or not 1 <= i <= len(days) for i in indices)
                or len(indices) != len(set(indices))):
            raise FieldRejected(path + '.day_indices', 'distinct in-range day indices required')
        if type(ids) is not list or any(type(i) is not str or i not in item_ids for i in ids) or len(ids) != len(set(ids)):
            raise FieldRejected(path + '.item_ids', 'distinct original item references required')
        _text(check['reason'], 500)
        if type(refs) is not list or len(refs) > 40:
            raise FieldRejected(path + '.evidence_refs', 'bounded evidence references required')
        for reference in refs:
            _text(reference, 4096)
        if not dated and (check['state'] != 'not_checked' or check['reason'] != 'date_not_set' or refs):
            raise FieldRejected(path, 'undated check cannot claim date-dependent evidence')
        if dated and (check['state'] == 'not_checked' or check['state'] in ('clear', 'conflict') and not refs):
            raise FieldRejected(path, 'dated check requires explicit result/unknown and evidence for a claim')
