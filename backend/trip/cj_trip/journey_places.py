"""Gaode place provenance for the journey (#2644 P4-f; replaces the after-save CJ_LIO_PLACE_CHECK for the new chain).

A Trip item or wish place that claims to be ``matched`` must be one Gaode (AMap) actually returned in this run. The
run's provider lookups are sealed as observation records by the host (``local_lio_provider_sources``: ``{provider,
kind, reference, sha256, payload}``, the payload a ``POI.place_projection``); this module never calls AMap itself, so
no provider request is made inside the journey's database transaction and none is repeated.

* :func:`observed_place_verifier` is the ``verify_place`` of a Lio :class:`JourneyOps`: a matched place passes only
  when its ``source`` names one of the run's place records and its provider fields equal that record's payload (the
  same rule as ``structured_v4.validate_candidate``). Reviewed English names (``name_en_source``) are not observed
  here and do not pass.
* :func:`place_from_record` builds the full structured.4 place from a record, the English name in pinyin (a model's
  English name never becomes an official translation, as in the rich pipeline).
* :func:`resolve_places` lets the model name a place by the provider id it saw in ``place_search`` (``"place":
  "<id>"``): code fills in the observed place. An id the run did not observe, or observed with different fields, is
  left as written and the engine refuses it (``not_saved/place``).

Places already held by the journey (a wish's place, a Trip item's place) and the places of a stored proposal being
confirmed or accepted pass without a record, byte for byte (``JourneyOps._place_verifier``).
"""
from copy import deepcopy
from hashlib import sha256

from pypinyin import lazy_pinyin

from .domain import packed
from .rich_source import source_ref
from .structured import FieldRejected, SourceRejected

PLACE_FIELDS = ('amap_id', 'name_zh', 'coordinate', 'coordinate_role', 'address')
_REF = ('provider', 'kind', 'reference', 'sha256')
# Ops (and create_trip items and hotels) whose ``place`` may be given as a provider id.
_PLACE_OPS = frozenset(('add_item', 'replace_item', 'wish_add'))


def _observed(records):
    """``{source ref tuple: payload}`` of the run's place records; ValueError on a record that is not one."""
    if type(records) not in (list, tuple):
        raise ValueError('provider observation records required')
    out = {}
    for record in records:
        if type(record) is not dict or set(record) != set(_REF) | {'payload'}:
            raise ValueError('provider observation record required')
        try:
            source_ref({k: record[k] for k in _REF})
        except (FieldRejected, SourceRejected, ValueError, TypeError) as error:
            raise ValueError('provider observation record required') from error
        if sha256(packed(record['payload'])).hexdigest() != record['sha256']:
            raise ValueError('observation projection digest mismatch')
        if record['provider'] == 'amap' and record['kind'] == 'place':
            if type(record['payload']) is not dict or set(record['payload']) != set(PLACE_FIELDS):
                raise ValueError('place projection required')
            if not record['reference'].endswith(f":poi:{record['payload']['amap_id']}"):
                raise ValueError('place record reference must name its POI')
            out[tuple(record[k] for k in _REF)] = record
    return out


def observed_place_verifier(records):
    """``verify_place`` accepting exactly the matched places of this run's Gaode place records: the whole place,
    byte for byte, as :func:`place_from_record` builds it (so the English name is the pinyin one, never a model's)."""
    observed = _observed(records)

    def verify(place):
        if type(place) is not dict or place.get('state') != 'matched':
            return False
        source = place.get('source')
        if type(source) is not dict or set(source) != set(_REF) or any(type(source[k]) is not str for k in _REF):
            return False
        record = observed.get(tuple(source[k] for k in _REF))
        expected = place_from_record(record) if record is not None else None
        return expected is not None and packed(place) == packed(expected)
    return verify


def place_from_record(record):
    """The structured.4 matched place of one place record; None when a field would be over the grammar's bounds."""
    payload = record['payload']
    english = ' '.join(lazy_pinyin(payload['name_zh']))
    if len(english) > 500 or payload['address'] is not None and len(payload['address']) > 500:
        return None
    return dict(deepcopy(payload), state='matched', name_en=english, name_en_source=None,
                source={k: record[k] for k in _REF})


def resolve_places(ops, records):
    """A copy of ``ops`` with each ``"place": "<provider id>"`` replaced by the observed place of that id. Only an id
    with exactly one distinct observed place is replaced; anything else stays as written (the engine refuses it)."""
    _observed(records)
    by_id = {}
    for record in records:
        if record['provider'] == 'amap' and record['kind'] == 'place':
            place = place_from_record(record)
            if place is not None:
                by_id.setdefault(record['payload']['amap_id'], {})[packed({k: place[k] for k in PLACE_FIELDS})] = place

    def fill(value):
        if type(value) is dict and type(value.get('place')) is str:
            found = by_id.get(value['place'], {})
            if len(found) == 1:
                return dict(value, place=deepcopy(next(iter(found.values()))))
        return value
    out = []
    for op in deepcopy(ops) if type(ops) is list else ops:
        if type(op) is dict and type(op.get('op')) is str and op['op'] in _PLACE_OPS:
            op = fill(op)
        elif type(op) is dict and op.get('op') == 'create_trip':
            if type(op.get('items')) is list:
                op = dict(op, items=[fill(item) for item in op['items']])
            lodging = op.get('lodging')
            if type(lodging) is dict and type(lodging.get('recommendations')) is list:
                op = dict(op, lodging=dict(lodging, recommendations=[fill(h) for h in lodging['recommendations']]))
        out.append(op)
    return out if type(ops) is list else ops
