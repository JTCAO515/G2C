"""CJ_LIO_PLACE_CHECK (off by default): check the places of a v2/v3 saved itinerary against AMap before it is committed.

The v2 (`plan_and_save`) and v3 (`calendar.plan`) paths let the model write the place names of each day; nothing looks them up.
With the switch on and the account named in CJ_LIO_PLACE_CHECK_SUBJECTS_JSON, each distinct place name is searched once in the
destination city, in order, within one time budget (BUDGET_SECONDS, coordinator 2026-12-02: the answer text is already shown;
only `completed` waits). A name whose search returns a candidate with the same name becomes `matched` with the provider ID,
name, coordinate and address; anything else becomes `unconfirmed`: no match, no time left, quota used up, AMap guard refusal,
any error. A check never changes the place name, never removes an activity and never stops the save.

The result has the structured.3 `Item.place` shape agreed with the trip lane (coord/notes/dlg-58.2-place-check.md), the same
field names as structured.4 `Place`. The metered lookup itself (one registered AMap keyword search per name, ledger
INTENT/RECEIVED, guard before the INTENT) is wired by the caller; this module only orders, times, matches and degrades.

The list is required (not set, empty or unreadable: off for everybody), as for the other Lio account switches.
"""
from collections import Counter
import json
import logging
import os
import re
import time
import unicodedata

SWITCH = 'CJ_LIO_PLACE_CHECK'
SUBJECTS = 'CJ_LIO_PLACE_CHECK_SUBJECTS_JSON'
BUDGET_SECONDS = 1.2
MIN_CALL_SECONDS = 0.2          # a lookup is not started with less time than this left
CANDIDATES = 3                  # only the first few results are compared
_audit = logging.getLogger('cj_usage.audit')
_COORDINATE = re.compile(r'(-?[0-9]{1,3}(?:\.[0-9]{1,12})?),(-?[0-9]{1,2}(?:\.[0-9]{1,12})?)')
_BRANCH = re.compile(r'[(（][^()（）]{1,40}[)）]$')


class LookupSkipped(Exception):
    """Raised by the caller's lookup when no request was made: `reason` is 'quota' or 'guard'."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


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
    """Width, case, spaces and punctuation do not distinguish two names; nothing else is dropped."""
    text = unicodedata.normalize('NFKC', str(name)).casefold()
    return ''.join(c for c in text if not unicodedata.category(c).startswith(('P', 'Z', 'S', 'C')))


def same_place(name, candidate):
    """The candidate is the named place: the same name, or the same name with one trailing branch in brackets
    (「颐和园(东宫门)」 for 「颐和园」). A longer or different name (「故宫博物院」 for 「故宫」) is not assumed to be it."""
    if type(candidate) is not str or not candidate.strip():
        return False
    wanted = normalize(name)
    if not wanted:
        return False
    return normalize(candidate) == wanted or normalize(_BRANCH.sub('', candidate.strip())) == wanted


def unconfirmed():
    return dict(state='unconfirmed', amap_id=None, name_zh=None, coordinate=None, address=None)


def matched(candidate):
    """A `matched` place from one provider candidate {id, name, location 'lng,lat', address}; None when it is incomplete."""
    location = candidate.get('location')
    found = _COORDINATE.fullmatch(location) if type(location) is str else None
    provider_id, name = candidate.get('id'), candidate.get('name')
    if found is None or type(provider_id) is not str or not provider_id.strip() or type(name) is not str:
        return None
    address = candidate.get('address')
    address = address.strip()[:500] if type(address) is str and address.strip() else None
    return dict(state='matched', amap_id=provider_id.strip(), name_zh=name.strip()[:500],
                coordinate=dict(raw=found[0], longitude=found[1], latitude=found[2], crs='GCJ-02'), address=address)


def check(names, lookup, *, budget=BUDGET_SECONDS, clock=time.monotonic):
    """{name: place} for every distinct name, plus counts for the audit line. `lookup(name, timeout)` returns the provider
    candidates of one metered keyword search in the destination city, or raises LookupSkipped / anything else. Names are
    looked up in order while at least MIN_CALL_SECONDS of the budget is left; each call is given the time that remains."""
    started = clock()
    results, counts = {}, Counter()
    for name in dict.fromkeys(n for n in names if type(n) is str and n.strip()):
        left = budget - (clock() - started)
        if left < MIN_CALL_SECONDS:
            results[name] = unconfirmed()
            counts['timeout'] += 1
            continue
        try:
            candidates = lookup(name, left)
        except LookupSkipped as skipped:
            results[name] = unconfirmed()
            counts[skipped.reason if skipped.reason in ('quota', 'guard') else 'error'] += 1
            continue
        except Exception:      # a failed check never stops the save; the place stays as the model wrote it
            results[name] = unconfirmed()
            counts['error'] += 1
            continue
        place = None
        for candidate in list(candidates or ())[:CANDIDATES]:
            if type(candidate) is dict and same_place(name, candidate.get('name')):
                place = matched(candidate)
                if place is not None:
                    break
        results[name] = place or unconfirmed()
        counts['matched' if place else 'unconfirmed'] += 1
    counts['elapsed_ms'] = int((clock() - started) * 1000)
    return results, counts


def audit(run_id, counts):
    """One line of counts, no place name."""
    _audit.info('LIO_PLACE_CHECK run_id=%s matched=%s unconfirmed=%s quota=%s guard=%s timeout=%s error=%s elapsed_ms=%s',
                run_id, *(counts.get(key, 0) for key in ('matched', 'unconfirmed', 'quota', 'guard', 'timeout', 'error', 'elapsed_ms')))
