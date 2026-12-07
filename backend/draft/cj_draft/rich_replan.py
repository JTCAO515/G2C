"""Plan-now on a saved Trip through the selected rich pipeline (#2422).

A second plan-now regenerates the plan. Only the traveler's own items are kept:
items the traveler supplied (source_category user_provided) or that are known
fixed. Every other current item (suggested sights/meals/free time, the code's
lodging anchors and transfers) is replaced by the new skeleton. Server-side,
nothing else marks an item as the traveler's (#2426), so an item changed by a
chat adjustment is replaced as well; undo restores the previous version.

Only a kept item's own observations from the current Trip may rejoin the new
validation source. Observations of replaced items, routes and lodging
recommendations must come from the current RUN.
"""
from copy import deepcopy
import json

from cj_agent.draft import DraftRejected
from cj_trip.domain import packed
from cj_trip.place_selection import PLAN_SOURCE, validate_basis
from cj_trip.structured_v4 import parse

from .rich_adjustment import _held_original, _item_refs, _key, _references

_FIXED = dict(state='known', value=True)


def kept(item):
    """The traveler's own item: supplied in their words or known fixed."""
    return item['source_category'] == 'user_provided' or item['fixed'] == _FIXED


def replan_view(document):
    """The current Trip data a plan-now keeps: the same document with only kept items.

    Calendar, title, days, sources and date checks are unchanged; legs are rebuilt
    by the new plan. This is data for the planner and the protected base, not a
    Trip revision.
    """
    view = deepcopy(document)
    view['items'] = [item for item in view['items'] if kept(item)]
    return view


def replan_evidence(context, document, current_records, message):
    """Rejoin only kept items' own current-Trip observations under the MESSAGE holder.

    Returns (records joined to the validation source, the current Trip's referenced
    records kept in the new basis, their originals to recheck before publication).
    """
    # A structured.3 current Trip carries no provider references: nothing of it can rejoin,
    # and every reference in the new plan must come from the current RUN.
    before = None
    if json.loads(context.trip.content)['content_version'] == 'structured.4':
        before = parse(context.trip.content)
    current_keys = {_key(record) for record in current_records}
    own = {} if before is None else {
        item['id']: {_key(ref) for ref in _item_refs(item) if ref is not None}
        for item in before['items'] if kept(item)}
    needed = []
    for item in document['items']:
        for ref in _item_refs(item):
            if ref is None or _key(ref) in current_keys:
                continue
            if _key(ref) not in own.get(item['id'], ()):
                raise DraftRejected('replanned item needs current original evidence')
            needed.append(ref)
    routes = [leg['source'] for leg in document['legs']]
    lodging = [ref for hotel in document['lodging']['recommendations'] for ref in (
        hotel['place'].get('source'), hotel['place']['name_en_source'])]
    if any(ref is not None and _key(ref) not in current_keys for ref in (*routes, *lodging)):
        raise DraftRejected('replanned route or lodging needs current original evidence')

    if before is None:
        return [], [], ()
    basis = json.loads(context.needs_source)
    if basis['version'] != PLAN_SOURCE:
        if needed:
            raise DraftRejected('retained item evidence needs an accepted Source4 selection basis')
        return [], [], ()
    validate_basis(basis)
    root = basis['calendar_basis']['fixed_bindings']['reference']
    available = {_key(record): dict(record=record, original=root)
                 for record in basis['rich_source']['records']}
    for entry in basis.get('prior_trip_evidence', ()):
        available[_key(entry['record'])] = entry
    prior = {}
    for ref in _references(before):
        if ref is not None and _key(ref) in available:
            prior[_key(ref)] = available[_key(ref)]

    joined = {}
    originals = {}
    for ref in needed:
        entry = prior.get(_key(ref))
        if entry is None:
            raise DraftRejected('retained provider observation differs from current Trip')
        joined[_key(ref)] = entry['record']
        originals[packed(entry['original'])] = entry['original']
    for reference in originals.values():
        _held_original(message, reference)
    return list(joined.values()), list(prior.values()), tuple(originals.values())
