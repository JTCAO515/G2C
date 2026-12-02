"""CJ_LIO_PLACE_CHECK (off by default): check the places of a v2/v3 saved itinerary against AMap when it is saved.

The v2 (`plan_and_save`) and v3 (`calendar.plan`) paths let the model write the place names of each day; nothing looks them up.
With the switch on and the account named in CJ_LIO_PLACE_CHECK_SUBJECTS_JSON, each distinct place name is searched once in the
destination city, in order, within one time budget (BUDGET_SECONDS, coordinator 2026-12-02: the answer text is already shown;
only `completed` waits). A name whose search returns a candidate with the same name becomes `matched` with the provider ID,
name, coordinate and address; anything else becomes `unverified`: no match, no time left, quota used up, AMap guard refusal,
any error. A check never changes the place name, never removes an activity and never stops the save.

The trip content is not touched (build 58/59 decode structured.3 items with an exact key set; coordinator 12-02, A2): the
results are one effect of the planning run, `lio_place_check.1:` + compact JSON {version, trip_id, trip_version, checks:
[{item_id, place_check}]}, committed after the trip commit and before `completed`, and read only by the 58.2 App through
GET /v4/lio/trip/place-checks (lio_place_check_route.py). The timeline ignores the prefix. The result shape
(coord/notes/dlg-58.2-place-check.md): unverified is exactly {state, provider, checked_at}; matched adds amap_id, name,
coordinate {raw, longitude, latitude, crs} (structured.4 Coordinate) and address. Contract:
contracts/message/LIO-PLACE-CHECK-V1.md.

The metered lookup itself (one registered AMap keyword search per name, ledger INTENT/RECEIVED, guard before the INTENT) is
`RealTools.place_check` (real_services.py), which uses the `timeout` it is given as the request timeout: the budget is
enforced by not starting a lookup without enough time left, not by interrupting one. This module only orders, times,
matches and degrades, and records each lookup's milliseconds so that a later decision on concurrent lookups has real numbers.

Which items are checked (`committed_items`): only the activities this run's model added, read back from the run's own
accepted trip proposal (action `lio-plan-<run_id>`). Their `Item.text` is the model's place name verbatim
(grouped_plan.expand puts the row's place_name in `text`; lio_plan._expand_compact copies the compact `text`). Items kept
from the previous version and the traveler's fixed items (source_category user_provided, the traveler's own words) are
never sent to AMap; they have no entry in `checks`. Nor have generic labels that are not places (`generic`: 午餐, Lunch,
free time, check-in, …): they are skipped, not "unverified", and counted as skipped_generic.

The list is required (not set, empty or unreadable: off for everybody), as for the other Lio account switches.
"""
from collections import Counter
from datetime import datetime, timezone
import json
import logging
import os
import re
import time
import unicodedata

from cj_usage.metered_exit import BudgetUnknown


def _never_swallowed():
    """The worker's own list of exceptions an optional effect must let through (stopped, denied, lease or budget unknown)."""
    from cj_agent.worker import _NEVER_SWALLOWED
    return _NEVER_SWALLOWED

SWITCH = 'CJ_LIO_PLACE_CHECK'
SUBJECTS = 'CJ_LIO_PLACE_CHECK_SUBJECTS_JSON'
VERSION = 'LIO-place-check.1'
EFFECT = 'lio_place_check.1:'
PROVIDER = 'amap'
BUDGET_SECONDS = 1.2            # total time limit of the check, each lookup's ledger work included; only the last lookup's
                                # ledger finish and the effect commit can run past it
# A lookup is not started with less time than this left, and every request started gets the remaining time (so at least
# this) as its timeout (Opus review of #2244, P1): a short timeout turns a slightly slow AMap answer into an UNKNOWN
# outcome whose INTENT keeps its ¥1 hold for good.
MIN_REQUEST_SECONDS = 0.8
CANDIDATES = 3                  # only the first few results are compared
MAX_ITEMS = 60                  # a structured trip has at most 60 items
_audit = logging.getLogger('cj_usage.audit')
_IDENTIFIER_128 = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')      # cj_trip.domain.identifier
_CHECKED_AT = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
_COORDINATE = re.compile(r'(-?[0-9]{1,3}(?:\.[0-9]{1,12})?),(-?[0-9]{1,2}(?:\.[0-9]{1,12})?)')
_IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,200}')
_BRANCH = re.compile(r'[(（]([^()（）]{1,40})[)）]$')
# A bracketed suffix naming a station, an entrance, a car park or a service point is a different place nearby, not a branch
# of the named one (Sonnet review of #2241: 「朝阳门(地铁站)」 is not 「朝阳门」).
_NOT_A_BRANCH = re.compile(r'站|地铁|公交|停车|车场|出入口|出口|入口|码头|售票|票务|服务中心|游客中心|厕所|卫生间|充电|加油'
                           r'|station|subway|metro|bus|parking|car park|exit|entrance|gate|pier|ticket|toilet', re.I)


class LookupSkipped(Exception):
    """Raised by the caller's lookup when no request was made: `reason` is 'quota' or 'guard' (counted as such) or anything
    else (counted as an error)."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class PlaceOutcomeUnknown(BudgetUnknown):
    """The AMap request of one lookup was started (its INTENT is written) and its outcome is not known: no complete response
    within its timeout, a transport failure. The INTENT stays, the call is never retried; the check counts it as `unknown`,
    starts no further lookup, and the save goes on. Every other BudgetUnknown is not swallowed (worker._NEVER_SWALLOWED)."""


def place_check_enabled(scope):
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _audit.warning('LIO_PLACE_CHECK_INVALID value_length=%d', len(value))
        return False
    if value == '0' or scope is None:
        return False
    raw = os.environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    try:
        subjects = json.loads(raw)
        if type(subjects) is not list or len(set(subjects)) != len(subjects) or any(type(s) is not str or not s for s in subjects):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        _audit.warning('LIO_PLACE_CHECK_SUBJECTS_UNREADABLE')
        return False
    from .local_app import ISSUER, scope_for
    return scope in {scope_for(ISSUER, subject) for subject in subjects}


def normalize(name):
    """Width, case, spaces, punctuation and control characters do not distinguish two names. Symbols such as + stay:
    「1+1」 is not 「11」."""
    text = unicodedata.normalize('NFKC', str(name)).casefold()
    return ''.join(c for c in text if not unicodedata.category(c).startswith(('P', 'Z', 'C')))


def same_place(name, candidate):
    """The candidate is the named place: the same name, or the same name with one trailing branch in brackets
    (「颐和园(东宫门)」 for 「颐和园」) that is not a station, entrance, car park or service point. A longer or different name
    (「故宫博物院」 for 「故宫」) is not assumed to be it."""
    if type(candidate) is not str or not candidate.strip():
        return False
    wanted = normalize(name)
    if not wanted:
        return False
    if normalize(candidate) == wanted:
        return True
    branch = _BRANCH.search(candidate.strip())
    return (branch is not None and _NOT_A_BRANCH.search(branch[1]) is None
            and normalize(candidate.strip()[:branch.start()]) == wanted)


def checked_at(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def unverified(at):
    return dict(state='unverified', provider=PROVIDER, checked_at=at)


def matched(candidate, at):
    """A `matched` result from one provider candidate {id, name, location 'lng,lat', address}; None when it is incomplete."""
    location = candidate.get('location')
    found = _COORDINATE.fullmatch(location) if type(location) is str else None
    provider_id, name = candidate.get('id'), candidate.get('name')
    if (found is None or abs(float(found[1])) > 180 or abs(float(found[2])) > 90
            or type(provider_id) is not str or _IDENTIFIER.fullmatch(provider_id) is None
            or type(name) is not str or not name.strip()):
        return None
    address = candidate.get('address')
    address = address.strip()[:500] if type(address) is str and address.strip() else None
    return dict(state='matched', provider=PROVIDER, checked_at=at, amap_id=provider_id, name=name.strip()[:500],
                coordinate=dict(raw=found[0], longitude=found[1], latitude=found[2], crs='GCJ-02'), address=address)


def _pick(name, candidates, at):
    for candidate in list(candidates or ())[:CANDIDATES]:
        if type(candidate) is dict and same_place(name, candidate.get('name')):
            place = matched(candidate, at)
            if place is not None:
                return place
    return None


def check(names, lookup, *, budget=BUDGET_SECONDS, clock=time.monotonic, now=None):
    """({name: result} for every distinct non-blank name, counts). `lookup(name, timeout)` returns the provider candidates of
    one metered keyword search in the destination city (using `timeout` as its request timeout), or raises LookupSkipped,
    PlaceOutcomeUnknown or anything else. Names are looked up in order while at least MIN_REQUEST_SECONDS of the budget is
    left; each lookup gets all the time left (so at least MIN_REQUEST_SECONDS) as its timeout. `counts['call_ms']` lists each
    lookup's milliseconds.

    Every name ends unverified unless matched: no time left (`timeout`), a refusal before any request (`quota`, `guard`), an
    outcome that is not known (`unknown`: that lookup and every name after it, none of which is looked up), any other
    failure (`error`). What is never swallowed is raised: any other BudgetUnknown, a stopped run, a denial or an unavailable
    lease (worker._NEVER_SWALLOWED) go on to the run's own handlers."""
    never = _never_swallowed()
    at = checked_at(now)
    started = clock()
    results, counts, call_ms = {}, Counter(), []
    stopped = False
    for name in dict.fromkeys(n for n in names if type(n) is str and n.strip()):
        if stopped:
            results[name] = unverified(at)
            counts['unknown'] += 1
            continue
        left = budget - (clock() - started)
        if left < MIN_REQUEST_SECONDS:
            results[name] = unverified(at)
            counts['timeout'] += 1
            continue
        begun = clock()
        try:
            candidates = lookup(name, left)
            place = _pick(name, candidates, at)
        except LookupSkipped as skipped:
            results[name] = unverified(at)
            counts[skipped.reason if skipped.reason in ('quota', 'guard') else 'error'] += 1
            continue
        except PlaceOutcomeUnknown:     # INTENT written, outcome unknown: never retried, nothing more is started
            call_ms.append(int((clock() - begun) * 1000))
            results[name] = unverified(at)
            counts['unknown'] += 1
            stopped = True
            continue
        except never:
            raise
        except Exception:      # a failed check never stops the save; the place stays as the model wrote it
            call_ms.append(int((clock() - begun) * 1000))
            results[name] = unverified(at)
            counts['error'] += 1
            continue
        call_ms.append(int((clock() - begun) * 1000))
        results[name] = place or unverified(at)
        counts['matched' if place else 'unverified'] += 1
    counts['elapsed_ms'] = int((clock() - started) * 1000)
    counts['call_ms'] = call_ms
    return results, counts


def audit(run_id, counts):
    """One line of counts and per-call milliseconds, no place name."""
    _audit.info('LIO_PLACE_CHECK run_id=%s matched=%s unverified=%s quota=%s guard=%s timeout=%s error=%s unknown=%s '
                'elapsed_ms=%s call_ms=%s skipped_generic=%s',
                run_id, *(counts.get(key, 0) for key in ('matched', 'unverified', 'quota', 'guard', 'timeout', 'error', 'unknown',
                                                         'elapsed_ms')),
                ','.join(str(ms) for ms in counts.get('call_ms', ())) or '-', counts.get('skipped_generic', 0))


# Coordinator 12-02: activity labels that are not places. They are never sent to AMap and get no row in `checks` (they are
# not "unverified" places). Compared after normalize(), so width, case, spaces and punctuation do not matter ("午餐：",
# "Lunch ", "check-in" and "Check in" are all generic).
GENERIC = frozenset(normalize(term) for term in (
    '早餐', '午餐', '晚餐', '早饭', '午饭', '晚饭', '用餐', '自由活动', '休息', '返回酒店', '回酒店', '酒店休息', '入住', '退房',
    '出发', '抵达', '到达',
    'breakfast', 'lunch', 'dinner', 'meal', 'free time', 'rest', 'back to hotel', 'hotel', 'check in', 'check-in',
    'check out', 'check-out', 'departure', 'arrival'))
_BRACKETS = re.compile(r'[(（)）]')


def generic(name):
    """The label is a generic term, alone or followed by a colon or spaces with nothing after it ("午餐：", "Lunch "), or a
    generic term with its translation in brackets ("Lunch（午餐）"): every bracketed part is itself generic."""
    if type(name) is not str:
        return False
    parts = [normalize(part) for part in _BRACKETS.split(name)]
    parts = [part for part in parts if part]
    return bool(parts) and all(part in GENERIC for part in parts)


def effect(trip_id, trip_version, checks):
    """The run effect: the prefix and compact JSON with a fixed key order (the read route matches the trip by prefix)."""
    return EFFECT + json.dumps(dict(version=VERSION, trip_id=trip_id, trip_version=trip_version, checks=checks),
                               ensure_ascii=False, separators=(',', ':'))


def _valid(place):
    if (type(place) is not dict or place.get('provider') != PROVIDER or type(place.get('checked_at')) is not str
            or _CHECKED_AT.fullmatch(place['checked_at']) is None):
        return False
    if place.get('state') == 'unverified':
        return list(place) == ['state', 'provider', 'checked_at']
    if place.get('state') != 'matched' or list(place) != ['state', 'provider', 'checked_at', 'amap_id', 'name', 'coordinate', 'address']:
        return False
    coordinate = place['coordinate']
    if type(coordinate) is not dict or type(place['name']) is not str or place['name'] != place['name'].strip():
        return False
    rebuilt = matched(dict(id=place['amap_id'], name=place['name'], address=place['address'], location=coordinate.get('raw')),
                      place['checked_at'])
    return rebuilt == place


def read_effect(value):
    """The payload of one stored effect, checked against the contract shape; ValueError otherwise."""
    if type(value) is not str or not value.startswith(EFFECT):
        raise ValueError('place check effect required')
    raw = value.removeprefix(EFFECT)
    payload = json.loads(raw)
    if (type(payload) is not dict or json.dumps(payload, ensure_ascii=False, separators=(',', ':')) != raw
            or list(payload) != ['version', 'trip_id', 'trip_version', 'checks']
            or payload['version'] != VERSION or type(payload['trip_id']) is not str
            or _IDENTIFIER_128.fullmatch(payload['trip_id']) is None
            or type(payload['trip_version']) is not int or payload['trip_version'] < 1
            or type(payload['checks']) is not list or len(payload['checks']) > MAX_ITEMS):
        raise ValueError('place check effect shape')
    seen = set()
    for row in payload['checks']:
        if (type(row) is not dict or list(row) != ['item_id', 'place_check'] or type(row['item_id']) is not str
                or _IDENTIFIER_128.fullmatch(row['item_id']) is None or row['item_id'] in seen or not _valid(row['place_check'])):
            raise ValueError('place check row shape')
        seen.add(row['item_id'])
    return payload


def committed_items(publisher, binding):
    """(trip_id, trip_version, [(item_id, place name)]) of this run's committed plan.

    Read back from the run's own accepted proposal (`lio-plan-<run_id>`), so the ids and version are exactly what this run
    saved. Only the activities this run's model added: not in the version the plan was built on, a model suggestion
    (source_category unknown, fixed known false). Their text is the model's place name (module docstring)."""
    from cj_agent.draft import proposal_id_for
    from cj_trip.lio_history import plan_action_id
    repository = publisher.repository
    receipt = repository.query_action(plan_action_id(binding.run_id))
    if (receipt is None or receipt.kind != 'accept' or receipt.proposal_id != proposal_id_for(binding.run_id)
            or type(receipt.committed_version) is not int or receipt.committed_version < 1):
        raise ValueError('this run has no accepted plan receipt')
    detail = repository.proposal_detail(receipt.proposal_id)
    if (detail.status != 'accepted' or detail.candidate_hash != receipt.candidate_hash
            or detail.proposal.trip_id != receipt.trip_id or detail.proposal.expected_version + 1 != receipt.committed_version):
        raise ValueError('accepted plan proposal differs from its receipt')
    context = publisher.source.contexts.get(binding)
    kept = set() if context is None else {item['id'] for item in json.loads(context.trip.content)['items']}
    items = [(item['id'], item['text']) for item in json.loads(detail.proposal.content)['items']
             if item['id'] not in kept and item.get('source_category') == 'unknown'
             and item.get('fixed') == {'state': 'known', 'value': False}]
    return receipt.trip_id, receipt.committed_version, items


def after_save(worker, binding, state, publisher):
    """CJ_LIO_PLACE_CHECK: after this run's plan was committed and its answer text written, before `completed`, check the new
    activities and commit one `lio_place_check.1` effect; returns the state to complete from. Off (the default, or an account
    not on the list): returns `state` at once, nothing read or written. Anything that goes wrong: one audit line, nothing
    committed, `state` returned unchanged, so the run completes exactly as with the switch off; except what the worker
    never lets an optional effect swallow (worker._NEVER_SWALLOWED: stopped, denied, lease or budget unknown), which is
    raised as it is."""
    if not place_check_enabled(getattr(binding, 'scope', None)):
        return state
    try:
        tools = getattr(worker, 'tools', None)
        adcode = getattr(getattr(worker, 'lio_city_context', None), 'adcode', None)
        if type(adcode) is not str or getattr(tools, 'place_check', None) is None:
            _audit.info('LIO_PLACE_CHECK_SKIPPED run_id=%s reason=%s', binding.run_id,
                        'no_city' if type(adcode) is not str else 'no_lookup')
            return state
        trip_id, version, items = committed_items(publisher, binding)
        places = [(item_id, name) for item_id, name in items if not generic(name)]
        if not places:
            _audit.info('LIO_PLACE_CHECK_SKIPPED run_id=%s reason=no_new_places skipped_generic=%s',
                        binding.run_id, len(items))
            return state
        skipped = len(items) - len(places)
        items = places[:MAX_ITEMS]
        results, counts = tools.place_check(worker, binding, [name for _, name in items], adcode)
        counts['skipped_generic'] = skipped
        audit(binding.run_id, counts)
        value = effect(trip_id, version, [dict(item_id=item_id, place_check=results[name])
                                          for item_id, name in items if name in results])
        read_effect(value)
        return worker._event(binding, state, 'effect_committed', value)
    except Exception as error:      # an optional effect failing never stops the save or `completed` ...
        if isinstance(error, _never_swallowed()):
            # ... but a stopped run, a denial, an unavailable lease or an unknown budget is not an optional effect failing
            # (worker._NEVER_SWALLOWED): the trip is already committed and the run ends by the worker's own rules.
            _audit.info('LIO_PLACE_CHECK_STOPPED run_id=%s error=%s', binding.run_id, type(error).__name__)
            raise
        _audit.info('LIO_PLACE_CHECK_SKIPPED run_id=%s reason=error error=%s', binding.run_id, type(error).__name__)
        return state
