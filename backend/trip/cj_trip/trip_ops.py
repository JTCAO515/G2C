"""Apply a list of structured edit operations to one Trip content (TRIP-ops.1 draft, #2644 P4-b).

Pure domain code: no database, HTTP, model, clock or environment. The caller holds the Trip head
(version, hash), the authority of the writer and the provenance of every new place. This module
only turns ``(document, ops)`` into a new document plus a structured diff, or refuses the whole
list. Every op is applied to the result of the previous one; nothing is partially applied.

Rules (b100-p4-trip-plan.md section 2.1):

- Untouched items, days, lodging and sources keep their exact bytes. An item is *touched* when it
  is added, replaced, moved, re-timed or reordered by an op; a day shift (``add_day`` /
  ``remove_day``) changes only ``schedule.*.day_index`` of the items after it.
- Explicit times never overlap another timed item of the same day, and never contradict the
  day's order; such an op is refused (``overlap`` / ``order``). An item whose end is unknown is a
  point: it overlaps an item whose span contains its start, or one starting at the same minute. A
  time an item merely *keeps* while it is moved, reordered or replaced is cleared to unknown when
  it would overlap or contradict the order, unless an earlier op of the same list set it
  explicitly (then the op is refused). Items no op touched are never compared with each other, so
  an older overlapping Trip can still be edited elsewhere.
- Fixed items (``fixed`` known true, or listed in ``protected_ids``) cannot be moved, re-timed,
  replaced or removed, and no ``add_day`` / ``remove_day`` may shift them to another day, nor
  ``set_dates`` give a dated Trip that holds them other dates (``fixed``). Undated to dated is
  allowed: it gives dates, it changes none. ``add_day`` cannot split an item that spans days.
- Legs are rebuilt from the new adjacency: a pair whose two endpoints are unchanged keeps its
  estimate (with the new day index), any other pair becomes an explicit ``unconfirmed`` leg.
- Date checks are kept only while the Trip's days, dates and items are unchanged (a rename keeps
  them); any added, removed, moved, re-timed or reordered item resets every check to the explicit
  not-yet-checked result (``unknown`` when dated, ``not_checked`` when undated).
- A new item's place that claims any provenance (``matched``, ``source`` or ``name_en_source``)
  must be accepted by the caller's ``verify_place``; without one only plain unconfirmed places are
  accepted. This module never establishes provider provenance.
- The result shares no object with the input document or the ops.
- The result passes the structured.3 / structured.4 grammar check, else the list is refused.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, time
from hashlib import sha256
import json

from .domain import packed
from .structured import FieldRejected, SourceRejected, _text
from . import structured_v3, structured_v4

MAX_OPS = 50
MAX_NEW_ITEMS = 30
MAX_NEW_DAYS = 7
NEW_DAY_TEXT = '待安排 / To be planned'
RESET_REASON = 'changed_after_check'

DOCUMENT_OPS = frozenset(('move_item', 'remove_item', 'add_item', 'replace_item', 'set_time',
                          'reorder_day', 'add_day', 'remove_day', 'set_dates', 'rename_trip'))
_ARGS = {
    'move_item': ({'op', 'item', 'to_day'}, {'after_item'}),
    'remove_item': ({'op', 'item'}, set()),
    'add_item': ({'op', 'day', 'text'}, {'after_item', 'kind', 'place', 'start', 'end', 'note'}),
    'replace_item': ({'op', 'item', 'text'}, {'kind', 'place', 'note'}),
    'set_time': ({'op', 'item', 'start'}, {'end'}),
    'reorder_day': ({'op', 'day', 'items'}, set()),
    'add_day': ({'op', 'after_day'}, {'theme', 'area'}),
    'remove_day': ({'op', 'day'}, set()),
    'set_dates': ({'op', 'start_date'}, set()),
    'rename_trip': ({'op', 'title'}, set()),
}
CODES = ('invalid', 'unsupported', 'unknown_item', 'unknown_day', 'fixed', 'overlap', 'order',
         'not_empty', 'empty_trip', 'too_large', 'place')


class OpRejected(Exception):
    """The whole op list is refused; ``index`` is the failing op (None for the list or result)."""

    def __init__(self, code, index=None, detail=''):
        if code not in CODES:
            raise ValueError('unknown op refusal')
        super().__init__(f'{code} at op {index}: {detail}' if detail else f'{code} at op {index}')
        self.code, self.index, self.detail = code, index, detail


@dataclass(frozen=True)
class Applied:
    document: dict
    diff: tuple
    touched: frozenset
    removed: frozenset
    added: frozenset


# ---------------------------------------------------------------- op list shape

def validate_ops(ops):
    """Strict shape check of a decoded op list (no document needed)."""
    if type(ops) is not list or not 1 <= len(ops) <= MAX_OPS:
        raise OpRejected('invalid', None, f'1..{MAX_OPS} ops required')
    for index, op in enumerate(ops):
        if type(op) is not dict or op.get('op') not in DOCUMENT_OPS:
            raise OpRejected('unsupported', index, 'unknown op')
        required, optional = _ARGS[op['op']]
        if not required <= set(op) <= required | optional:
            raise OpRejected('invalid', index, 'exact op fields required')
        for key in ('item', 'after_item'):
            if key in op and op[key] is not None and not _is_id(op[key]):
                raise OpRejected('invalid', index, key)
        if 'item' in op and op['item'] is None:
            raise OpRejected('invalid', index, 'item')
        for key in ('to_day', 'day', 'after_day'):
            if key in op and (type(op[key]) is not int or op[key] < (0 if key == 'after_day' else 1)):
                raise OpRejected('invalid', index, key)
        for key in ('text', 'title', 'theme', 'area', 'note'):
            if key in op and not (key == 'note' and op[key] is None):
                try:
                    _text(op[key], 500)
                except ValueError:
                    raise OpRejected('invalid', index, key) from None
        for key in ('start', 'end'):
            if key in op and op[key] is not None and not _is_time(op[key]):
                raise OpRejected('invalid', index, key)
        if op.get('end') is not None and op.get('start') is None:
            raise OpRejected('invalid', index, 'end needs start')
        if 'kind' in op and op['kind'] not in structured_v4.KINDS:
            raise OpRejected('invalid', index, 'kind')
        if op['op'] == 'reorder_day' and (type(op['items']) is not list or not op['items']
                                          or not all(_is_id(i) for i in op['items'])
                                          or len(set(op['items'])) != len(op['items'])):
            raise OpRejected('invalid', index, 'items')
        if op['op'] == 'set_dates' and not _is_date(op['start_date']):
            raise OpRejected('invalid', index, 'start_date')


def _is_id(value):
    return type(value) is str and 0 < len(value) <= 128 and value.isascii() and value.isprintable()


def _is_time(value):
    if type(value) is not str or len(value) != 5 or value[2] != ':':
        return False
    try:
        time.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_date(value):
    try:
        return type(value) is str and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


# ---------------------------------------------------------------- document helpers

def _version(document):
    version = document.get('content_version') if type(document) is dict else None
    if version not in (structured_v3.VERSION, structured_v4.VERSION):
        raise OpRejected('unsupported', None, 'structured.3 or structured.4 Trip required')
    return version


def _validate(document):
    try:
        if document['content_version'] == structured_v4.VERSION:
            structured_v4.validate_document(document)
        else:
            structured_v3.validate_document(document)
    except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError) as error:
        raise OpRejected('invalid', None, f'result rejected by Trip grammar: {error}') from None


def _day(item):
    return item['schedule']['start']['day_index']


def _clock(observation):
    if type(observation) is dict and observation.get('state') == 'known':
        parts = observation['value'].split(':')
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + (int(parts[2]) if len(parts) > 2 else 0)
    return None


def _span(item):
    """(start, end) seconds for a same-day item with known times; end None when unknown."""
    schedule = item['schedule']
    if schedule['start']['day_index'] != schedule['end']['day_index']:
        return None
    start = _clock(schedule['start']['time'])
    if start is None:
        return None
    return start, _clock(schedule['end']['time'])


def _span_on(item, day):
    """(start, end) seconds the item occupies on ``day``; a multi-day item covers the rest of its first
    day, whole middle days and its last day up to its end. None when the item has no known time there."""
    schedule = item['schedule']
    first, last = schedule['start']['day_index'], schedule['end']['day_index']
    if first == last:
        return _span(item) if day == first else None
    if not first <= day <= last:
        return None
    start = _clock(schedule['start']['time'])
    if start is None:
        return None
    end = _clock(schedule['end']['time'])
    if day == last and end is None:
        return None
    return (start if day == first else 0), (end if day == last else 24 * 3600)


def _overlaps(a, b):
    """Same-day spans intersect; an unknown end makes that item a point at its start."""
    if a is None or b is None:
        return False
    if a[0] == b[0]:
        return True
    return (a[1] is not None and a[0] < b[0] < a[1]) or (b[1] is not None and b[0] < a[0] < b[1])


def _known(value):
    return dict(state='known', value=value)


def _fixed(item, protected):
    return item['fixed'] == dict(state='known', value=True) or item['id'] in protected


def _name(item):
    place = item.get('place')
    if type(place) is dict:
        return place['name_zh'] + ' / ' + place['name_en']
    return item['text']


def _time_text(item):
    span = _span(item)
    if span is None:
        return None
    clock = item['schedule']
    return '-'.join(x['time']['value'][:5] for x in (clock['start'], clock['end'])
                    if x['time'].get('state') == 'known')


def _where(item):
    return dict(day=_day(item), time=_time_text(item), name=_name(item))


class _Trip:
    """Mutable working copy of one document while an op list is applied."""

    def __init__(self, document, protected, verify_place, seed):
        self.doc = deepcopy(document)
        self.v4 = document['content_version'] == structured_v4.VERSION
        self.protected = protected
        self.verify_place = verify_place
        self.seed = seed
        self.touched, self.removed, self.added = set(), set(), set()
        self.explicit = set()  # items whose time an earlier op of this list set explicitly
        self.diff = []
        self.new_days = 0
        self.days_changed = False
        self.counter = 0

    # --- lookup
    def items(self):
        return self.doc['items']

    def item(self, index, item_id):
        for item in self.items():
            if item['id'] == item_id:
                return item
        raise OpRejected('unknown_item', index, item_id)

    def day_count(self):
        return len(self.doc['days'])

    def need_day(self, index, day):
        if not 1 <= day <= self.day_count():
            raise OpRejected('unknown_day', index, str(day))

    def day_items(self, day):
        return [item for item in self.items() if _day(item) == day]

    def movable(self, index, item):
        if _fixed(item, self.protected):
            raise OpRejected('fixed', index, item['id'])

    # --- structure
    def new_id(self):
        while True:
            self.counter += 1
            digest = sha256(f'{self.seed}:{self.counter}'.encode()).hexdigest()[:12]
            candidate = 'op-' + digest
            if all(item['id'] != candidate for item in self.items()):
                return candidate

    def insert(self, index, item, day, after_item):
        """Place ``item`` (already removed from the list) into ``day`` after ``after_item``."""
        items = self.items()
        if after_item is not None:
            anchor = self.item(index, after_item)
            if _day(anchor) != day:
                raise OpRejected('unknown_item', index, 'after_item is not on that day')
            items.insert(items.index(anchor) + 1, item)
            return
        same = self.day_items(day)
        if same:
            items.insert(items.index(same[0]), item)
            return
        # Empty day: after the last item of an earlier day, else before the first later one.
        position = 0
        for k, other in enumerate(items):
            if _day(other) < day:
                position = k + 1
        items.insert(position, item)

    def set_day(self, item, day):
        delta = day - _day(item)
        for edge in ('start', 'end'):
            item['schedule'][edge]['day_index'] += delta

    def clear_time(self, item):
        for edge in ('start', 'end'):
            item['schedule'][edge]['time'] = dict(state='unknown')

    def put_time(self, item, start, end):
        item['schedule']['start']['time'] = _known(start) if start is not None else dict(state='unknown')
        item['schedule']['end']['time'] = _known(end) if end is not None else dict(state='unknown')

    def conflict(self, item):
        """('overlap', other id) when ``item``'s time meets another item on any day it covers (multi-day
        items included), ('order', id) when its start contradicts the order of its start day, else None."""
        first, last = _day(item), item['schedule']['end']['day_index']
        for day in range(first, last + 1):
            span = _span_on(item, day)
            if span is None:
                continue
            for other in self.items():
                if other is not item and _overlaps(span, _span_on(other, day)):
                    return 'overlap', other['id']
        span = _span_on(item, first)
        if span is None:
            return None
        same = self.day_items(first)
        position = next(k for k, other in enumerate(same) if other is item)
        for k, other in enumerate(same):
            other_span = _span_on(other, first)
            if other is item or other_span is None:
                continue
            if (k < position and other_span[0] > span[0]) or (k > position and other_span[0] < span[0]):
                return 'order', item['id']
        return None

    def settle(self, index, item, explicit):
        """Keep a valid time; clear a kept time that no longer fits; refuse an explicit one."""
        found = self.conflict(item)
        if found is None:
            return False
        if explicit:
            raise OpRejected(found[0], index, found[1])
        self.clear_time(item)
        return True

    def shiftable(self, index, from_day):
        """Refuse a day shift that would move a fixed item to another day."""
        for item in self.items():
            if _day(item) >= from_day and _fixed(item, self.protected):
                raise OpRejected('fixed', index, item['id'])

    def shift_days(self, from_day, delta):
        for item in self.items():
            if _day(item) >= from_day:
                self.set_day(item, _day(item) + delta)
        for k, day in enumerate(self.doc['days'], 1):
            day['day_index'] = k
        self.redate()
        self.days_changed = True

    def redate(self):
        calendar = self.doc['calendar']
        if calendar['state'] != 'dated':
            return
        dates = structured_v3.calendar_dates(date.fromisoformat(calendar['start_date']), self.day_count())
        for day, value in zip(self.doc['days'], dates):
            day['date'] = value

    def new_item(self, index, op, day):
        if self.v4:
            place = op.get('place')
            if place is None:
                place = dict(state='unconfirmed', amap_id=None, name_zh=op['text'], name_en=op['text'],
                             name_en_source=None, coordinate=None, coordinate_role=None, address=None,
                             source=None)
            else:
                try:
                    structured_v4._place(place)
                except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError):
                    raise OpRejected('place', index, 'exact rich place required') from None
                claims = (place['state'] == 'matched' or place.get('source') is not None
                          or place.get('name_en_source') is not None)
                if claims and (self.verify_place is None or not self.verify_place(deepcopy(place))):
                    raise OpRejected('place', index, 'place provenance needs verification')
                place = deepcopy(place)
        elif op.get('place') is not None or 'kind' in op:
            raise OpRejected('unsupported', index, 'structured.3 items carry no kind or place')
        event = dict(day_index=day, time=dict(state='unknown'), timezone=self.zone(day),
                     utc_offset=dict(state='unknown'))
        item = dict(id=self.new_id(), text=op['text'], verification='pending', evidence=[],
                    schedule=dict(start=deepcopy(event), end=deepcopy(event)),
                    fixed=dict(state='known', value=False), source_category='unknown', source_refs=[])
        if self.v4:
            item.update(kind=op.get('kind', 'sight'), place=place, note=op.get('note'), tip=None,
                        reason_refs=[])
        return item

    def zone(self, day):
        """Timezone of a new event: the zone already used on that day, else the Trip's only zone."""
        zones = [item['schedule']['start']['timezone'] for item in self.day_items(day)] or \
                [item['schedule']['start']['timezone'] for item in self.items()]
        known = {packed(z) for z in zones if z.get('state') == 'known'}
        if len(known) == 1:
            return json.loads(known.pop())
        return dict(state='unknown')

    # --- ops
    def apply(self, index, op):
        getattr(self, 'op_' + op['op'])(index, op)

    def op_move_item(self, index, op):
        item = self.item(index, op['item'])
        self.movable(index, item)
        self.need_day(index, op['to_day'])
        if op.get('after_item') == item['id']:
            raise OpRejected('invalid', index, 'item cannot follow itself')
        before = _where(item)
        self.items().remove(item)
        self.set_day(item, op['to_day'])
        if item['schedule']['end']['day_index'] > self.day_count():
            raise OpRejected('unknown_day', index, 'a multi-day item would end after the last day')
        self.insert(index, item, op['to_day'], op.get('after_item'))
        cleared = self.settle(index, item, explicit=item['id'] in self.explicit)
        self.touched.add(item['id'])
        self.diff.append(dict(op=index, kind='move_item', item=item['id'], before=before,
                              after=_where(item), time_cleared=cleared))

    def op_remove_item(self, index, op):
        item = self.item(index, op['item'])
        self.movable(index, item)
        self.items().remove(item)
        if not self.items():
            raise OpRejected('empty_trip', index, 'a Trip keeps at least one item')
        self.removed.add(item['id'])
        self.touched.discard(item['id'])
        self.added.discard(item['id'])
        self.diff.append(dict(op=index, kind='remove_item', item=item['id'], before=_where(item), after=None))

    def op_add_item(self, index, op):
        self.need_day(index, op['day'])
        item = self.new_item(index, op, op['day'])
        if op.get('start') is not None:
            self.put_time(item, op['start'], op.get('end'))
            if op.get('end') is not None and _clock(_known(op['end'])) <= _clock(_known(op['start'])):
                raise OpRejected('invalid', index, 'end must follow start')
        self.insert(index, item, op['day'], op.get('after_item'))
        self.settle(index, item, explicit=op.get('start') is not None)
        self.added.add(item['id'])
        self.touched.add(item['id'])
        self.diff.append(dict(op=index, kind='add_item', item=item['id'], before=None, after=_where(item)))

    def op_replace_item(self, index, op):
        old = self.item(index, op['item'])
        self.movable(index, old)
        fresh = self.new_item(index, dict(op, kind=op.get('kind', old.get('kind', 'sight'))) if self.v4 else op,
                              _day(old))
        fresh['schedule'] = deepcopy(old['schedule'])
        items = self.items()
        items[items.index(old)] = fresh
        self.settle(index, fresh, explicit=False)
        self.removed.add(old['id'])
        self.touched.discard(old['id'])
        self.added.discard(old['id'])
        self.added.add(fresh['id'])
        self.touched.add(fresh['id'])
        self.diff.append(dict(op=index, kind='replace_item', item=fresh['id'], replaced=old['id'],
                              before=_where(old), after=_where(fresh)))

    def op_set_time(self, index, op):
        item = self.item(index, op['item'])
        self.movable(index, item)
        if item['schedule']['start']['day_index'] != item['schedule']['end']['day_index']:
            raise OpRejected('unsupported', index, 'multi-day item time')
        start, end = op['start'], op.get('end')
        if end is not None and _clock(_known(end)) <= _clock(_known(start)):
            raise OpRejected('invalid', index, 'end must follow start')
        before = _where(item)
        self.put_time(item, start, end)
        self.settle(index, item, explicit=start is not None)
        self.touched.add(item['id'])
        self.explicit.add(item['id'])
        self.diff.append(dict(op=index, kind='set_time', item=item['id'], before=before, after=_where(item)))

    def op_reorder_day(self, index, op):
        self.need_day(index, op['day'])
        current = self.day_items(op['day'])
        if sorted(i['id'] for i in current) != sorted(op['items']):
            raise OpRejected('invalid', index, 'a permutation of the day\'s items required')
        wanted = [next(i for i in current if i['id'] == item_id) for item_id in op['items']]
        moved = [new for old, new in zip(current, wanted) if old is not new]
        for item in moved:
            self.movable(index, item)
        items = self.items()
        slots = [items.index(i) for i in current]
        for slot, item in zip(slots, wanted):
            items[slot] = item
        for item in moved:
            before = _where(item)
            cleared = self.settle(index, item, explicit=item['id'] in self.explicit)
            self.touched.add(item['id'])
            self.diff.append(dict(op=index, kind='reorder_day', item=item['id'], before=before,
                                  after=_where(item), time_cleared=cleared))

    def op_add_day(self, index, op):
        after = op['after_day']
        if not 0 <= after <= self.day_count():
            raise OpRejected('unknown_day', index, str(after))
        if any(_day(item) <= after < item['schedule']['end']['day_index'] for item in self.items()):
            raise OpRejected('not_empty', index, 'a multi-day item spans that point')
        self.shiftable(index, after + 1)
        self.new_days += 1
        self.shift_days(after + 1, 1)
        day = dict(day_index=after + 1)
        if self.v4:
            day.update(theme=op.get('theme', NEW_DAY_TEXT), area=op.get('area', NEW_DAY_TEXT))
        elif 'theme' in op or 'area' in op:
            raise OpRejected('unsupported', index, 'structured.3 days carry no theme or area')
        self.doc['days'].insert(after, day)
        for k, value in enumerate(self.doc['days'], 1):
            value['day_index'] = k
        self.redate()
        self.diff.append(dict(op=index, kind='add_day', day=after + 1, before=None, after=None))

    def op_remove_day(self, index, op):
        self.need_day(index, op['day'])
        if self.day_items(op['day']) or any(
                item['schedule']['end']['day_index'] >= op['day'] > _day(item) for item in self.items()):
            raise OpRejected('not_empty', index, str(op['day']))
        if self.day_count() == 1:
            raise OpRejected('empty_trip', index, 'a Trip keeps at least one day')
        self.shiftable(index, op['day'] + 1)
        del self.doc['days'][op['day'] - 1]
        self.shift_days(op['day'] + 1, -1)
        self.diff.append(dict(op=index, kind='remove_day', day=op['day'], before=None, after=None))

    def op_set_dates(self, index, op):
        calendar = self.doc['calendar']
        before = calendar.get('start_date')
        if before == op['start_date']:
            self.diff.append(dict(op=index, kind='set_dates', before=before, after=before))
            return
        if before is not None:
            self.shiftable(index, 1)
        self.doc['calendar'] = dict(state='dated', start_date=op['start_date'])
        self.redate()
        self.days_changed = True
        self.diff.append(dict(op=index, kind='set_dates', before=before, after=op['start_date']))

    def op_rename_trip(self, index, op):
        before = self.doc['title']
        self.doc['title'] = op['title']
        self.diff.append(dict(op=index, kind='rename_trip', before=before, after=op['title']))

    # --- finishing
    def finish(self, original):
        if len(self.added) > MAX_NEW_ITEMS or self.new_days > MAX_NEW_DAYS:
            raise OpRejected('too_large', None, 'too many new items or days in one change')
        self.drop_sources()
        self.rebuild_checks(original)
        if self.v4:
            self.rebuild_legs(original)

    def drop_sources(self):
        used = {ref for item in self.items() for ref in item['source_refs']}
        self.doc['sources'] = [s for s in self.doc['sources'] if s['id'] in used]

    def rebuild_checks(self, original):
        dated = self.doc['calendar']['state'] == 'dated'
        all_days = list(range(1, self.day_count() + 1))
        ids = {item['id'] for item in self.items()}
        stale = self.days_changed or bool(self.touched or self.removed)
        checks = []
        for check in self.doc['date_checks']:
            if stale:
                checks.append(dict(kind=check['kind'], state='unknown' if dated else 'not_checked',
                                   day_indices=all_days, item_ids=[],
                                   reason=RESET_REASON if dated else 'date_not_set', evidence_refs=[]))
            else:
                checks.append(dict(check, item_ids=[i for i in check['item_ids'] if i in ids]))
        self.doc['date_checks'] = checks

    def rebuild_legs(self, original):
        before_items = {item['id']: item for item in original['items']}
        after_items = {item['id']: item for item in self.items()}
        old = {(leg['from_item_id'], leg['to_item_id']): leg for leg in original['legs']}
        legs = []
        for day, a, b in structured_v4.adjacent_pairs(self.doc):
            leg = old.get((a, b))
            same_ends = (a in before_items and b in before_items
                         and all(packed(before_items[x]['place']) == packed(after_items[x]['place'])
                                 for x in (a, b)))
            if leg is not None and same_ends:
                leg = dict(deepcopy(leg), day_index=day)
            else:
                leg = dict(day_index=day, from_item_id=a, to_item_id=b, state='unconfirmed', mode=None,
                           duration_seconds=None, distance_m=None, source=None,
                           time_semantics='provider_estimate_at_query_time', future_guaranteed=False)
            legs.append(leg)
        self.doc['legs'] = legs


# ---------------------------------------------------------------- entry point

def apply_ops(document, ops, *, protected_ids=frozenset(), verify_place=None, seed=None):
    """Return :class:`Applied` for ``ops`` on ``document`` (a parsed structured.3/.4 dict).

    ``document`` and ``ops`` are not modified and share no object with the result. ``protected_ids``
    (any iterable of item id strings) are items the caller treats as fixed, for example NEEDS fixed
    items. ``verify_place(place) -> bool`` is called with a copy of every new place that claims
    provenance (matched, ``source`` or ``name_en_source``). Raises :class:`OpRejected` and applies
    nothing; an error raised while an op is applied becomes ``OpRejected('invalid', index)``.
    """
    _version(document)
    _validate(document)
    validate_ops(ops)
    if isinstance(protected_ids, (str, bytes)):
        raise TypeError('protected_ids must be a collection of item ids')
    protected = frozenset(protected_ids)   # once: an iterator is read a single time
    if not all(isinstance(x, str) for x in protected):
        raise TypeError('protected_ids must be a collection of item ids')
    # New item ids: from the caller's seed (an action id) and the ops, so the same ops give the same ids on
    # another version of the Trip; without one, from the document and the ops as before.
    if seed is not None and (type(seed) is not str or not seed):
        raise TypeError('seed must be a non-empty string')
    seed = sha256((packed(seed) if seed is not None else packed(document)) + packed(ops)).hexdigest()
    trip = _Trip(document, protected, verify_place, seed)
    for index, op in enumerate(ops):
        try:
            trip.apply(index, op)
        except OpRejected:
            raise
        except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError, OverflowError) as error:
            raise OpRejected('invalid', index, f'op cannot be applied: {error}') from None
    trip.finish(document)
    _validate(trip.doc)
    return Applied(document=trip.doc, diff=tuple(trip.diff), touched=frozenset(trip.touched),
                   removed=frozenset(trip.removed), added=frozenset(trip.added))


CREATE_FIELDS = ({'op', 'title', 'days', 'items', 'lodging'}, {'start_date'})
_CREATE_ITEM = ({'day', 'text'}, {'kind', 'place', 'start', 'end', 'note'})


def _rich_place(place, verify_place, index, path):
    try:
        structured_v4._place(place)
    except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError):
        raise OpRejected('place', index, f'{path}: exact rich place required') from None
    claims = (place['state'] == 'matched' or place.get('source') is not None
              or place.get('name_en_source') is not None)
    if claims and (verify_place is None or not verify_place(deepcopy(place))):
        raise OpRejected('place', index, f'{path}: place provenance needs verification')
    return deepcopy(place)


def create_document(op, *, verify_place=None):
    """Build a new structured.4 Trip from one ``create_trip`` op (JOURNEY@1 section 3).

    Items go to their day in list order; a given time is explicit (an overlap or an order contradiction
    refuses the op); date checks start not checked; legs are unconfirmed. Only the structured.4 limits
    apply, not the 30 new items / 7 new days of an edit. Returns :class:`Applied` with one ``add_item``
    diff entry per item (``op`` 0).
    """
    index = 0
    if type(op) is not dict or op.get('op') != 'create_trip':
        raise OpRejected('unsupported', index, 'create_trip required')
    required, optional = CREATE_FIELDS
    if not required <= set(op) <= required | optional:
        raise OpRejected('invalid', index, 'exact create_trip fields required')
    try:
        _text(op['title'], 500)
    except ValueError:
        raise OpRejected('invalid', index, 'title') from None
    days, specs, lodging = op['days'], op['items'], op['lodging']
    if type(days) is not list or not 1 <= len(days) <= 60:
        raise OpRejected('invalid', index, 'days')
    if type(specs) is not list or not 1 <= len(specs) <= 60:
        raise OpRejected('invalid', index, 'items')
    for day in days:
        if type(day) is not dict or set(day) != {'theme', 'area'}:
            raise OpRejected('invalid', index, 'days: theme and area required')
        try:
            _text(day['theme'], 500), _text(day['area'], 500)
        except ValueError:
            raise OpRejected('invalid', index, 'days') from None
    if (type(lodging) is not dict or set(lodging) != {'area', 'recommendations'}
            or type(lodging['recommendations']) is not list or not 2 <= len(lodging['recommendations']) <= 3):
        raise OpRejected('invalid', index, 'lodging: area and two or three recommendations required')
    try:
        _text(lodging['area'], 500)
    except ValueError:
        raise OpRejected('invalid', index, 'lodging.area') from None
    hotels = []
    for hotel in lodging['recommendations']:
        if type(hotel) is not dict or not {'place'} <= set(hotel) <= {'place', 'note'}:
            raise OpRejected('invalid', index, 'lodging.recommendations')
        note = hotel.get('note')
        if note is not None:
            try:
                _text(note, 500)
            except ValueError:
                raise OpRejected('invalid', index, 'lodging.note') from None
        hotels.append(dict(place=_rich_place(hotel['place'], verify_place, index, 'lodging'), note=note, reason_refs=[]))
    start_date = op.get('start_date')
    if start_date is not None and not _is_date(start_date):
        raise OpRejected('invalid', index, 'start_date')
    for spec in specs:
        need, extra = _CREATE_ITEM
        if type(spec) is not dict or not need <= set(spec) <= need | extra:
            raise OpRejected('invalid', index, 'items: exact item fields required')
        probe = dict(spec, op='add_item')
        validate_ops([probe])
        if spec['day'] > len(days):
            raise OpRejected('unknown_day', index, str(spec['day']))
    document = dict(content_version=structured_v4.VERSION, title=op['title'],
                    calendar=dict(state='dated', start_date=start_date) if start_date else dict(state='undated'),
                    days=[dict(day_index=k, theme=d['theme'], area=d['area']) for k, d in enumerate(days, 1)],
                    items=[], sources=[],
                    date_checks=[dict(kind=kind, state='unknown' if start_date else 'not_checked',
                                      day_indices=list(range(1, len(days) + 1)), item_ids=[],
                                      reason=RESET_REASON if start_date else 'date_not_set', evidence_refs=[])
                                 for kind in ('weather', 'day_opening')],
                    legs=[], lodging=dict(area=lodging['area'], recommendations=hotels))
    trip = _Trip(document, frozenset(), verify_place, sha256(packed(op)).hexdigest())
    trip.redate()
    try:
        for spec in specs:
            item = trip.new_item(index, spec, spec['day'])
            if spec.get('start') is not None:
                trip.put_time(item, spec['start'], spec.get('end'))
                if spec.get('end') is not None and _clock(_known(spec['end'])) <= _clock(_known(spec['start'])):
                    raise OpRejected('invalid', index, 'end must follow start')
            same = trip.day_items(spec['day'])
            trip.insert(index, item, spec['day'], same[-1]['id'] if same else None)
            trip.settle(index, item, explicit=spec.get('start') is not None)
            trip.added.add(item['id'])
            trip.diff.append(dict(op=index, kind='add_item', item=item['id'], before=None, after=_where(item)))
        trip.rebuild_legs(dict(items=[], legs=[]))
        _validate(trip.doc)
    except OpRejected:
        raise
    except (FieldRejected, SourceRejected, ValueError, KeyError, TypeError, OverflowError) as error:
        raise OpRejected('invalid', index, f'create_trip cannot be applied: {error}') from None
    return Applied(document=trip.doc, diff=tuple(trip.diff), touched=frozenset(trip.added),
                   removed=frozenset(), added=frozenset(trip.added))


def unchanged_outside(before, after, applied):
    """Audit helper for the protection rule.

    Every item of ``before`` is still in ``after`` unless an op removed it; every item no op
    touched keeps its bytes apart from a day shift; untouched items keep their relative order; the
    lodging keeps its bytes.
    """
    after_ids = {item['id'] for item in after['items']}
    if any(item['id'] not in after_ids and item['id'] not in applied.removed for item in before['items']):
        return False
    old_by_id = {item['id']: item for item in before['items']}
    for item in after['items']:
        if item['id'] in applied.touched:
            continue
        old = old_by_id.get(item['id'])
        if old is None:
            return False
        clean = deepcopy(item)
        for edge in ('start', 'end'):
            clean['schedule'][edge]['day_index'] = old['schedule'][edge]['day_index']
        if packed(clean) != packed(old):
            return False
    untouched = [i['id'] for i in after['items'] if i['id'] not in applied.touched]
    if untouched != [i['id'] for i in before['items'] if i['id'] in set(untouched)]:
        return False
    if 'lodging' in before and packed(before['lodging']) != packed(after.get('lodging')):
        return False
    return True
