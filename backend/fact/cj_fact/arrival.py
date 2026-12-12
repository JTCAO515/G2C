"""Server copy of the App's arrival (entry) rules, generated from knowledge/arrival (#1730).

`arrival_rules.v1.json` beside this module is byte-identical to the file the App bundles; both are
written by knowledge/arrival/sync_copies.py and checked in CI. This module only reads and shape-checks
it: no network, no date inference. Callers decide what to say once `review_due` has passed, the way
the App withholds conclusions and points to the official channel.
"""
from datetime import timedelta
import json
import math
from pathlib import Path

from cj_strict_json import reject_duplicates
from .catalogue_fields import calendar_day, catalogue_text
from .policy import FactFailure

RULES_PATH = Path(__file__).with_name('arrival_rules.v1.json')
DATA_VERSION = 1
KEYS = frozenset({'data_version', 'checked_at', 'review_every_days', 'official_fallback',
                  'policies', 'countries', 'arrival_card'})
MAX_BYTES = 262144


def _finite_float(token):
    # JSON exponents such as 1e999 overflow without invoking parse_constant.
    value = float(token)
    if not math.isfinite(value):
        raise FactFailure('nonfinite_arrival_json')
    return value


def _day(value):
    return calendar_day(value, 'invalid_arrival_date')


def _check_sources(rows):
    """Official fallback links may be home pages. All citations need a URL and both display labels."""
    if type(rows) is not list or not rows:
        raise FactFailure('invalid_arrival_source')
    for row in rows:
        if (type(row) is not dict or not catalogue_text(row.get('url'))
                or type(row.get('publisher')) is not dict
                or not all(catalogue_text(row['publisher'].get(lang)) for lang in ('zh', 'en'))):
            raise FactFailure('invalid_arrival_source')


def load_rules(path=RULES_PATH):
    """Return the parsed rules; raise FactFailure if the file is missing, malformed or reshaped."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        raise FactFailure('arrival_rules_unavailable') from None
    if not 0 < len(raw) <= MAX_BYTES:
        raise FactFailure('arrival_rules_unavailable')
    try:
        value = json.loads(raw.decode('utf8'), parse_constant=_finite_float, parse_float=_finite_float,
                           object_pairs_hook=reject_duplicates(FactFailure, 'duplicate_arrival_key'))
    except (ValueError, UnicodeError, RecursionError):
        raise FactFailure('invalid_arrival_json') from None
    if type(value) is not dict or value.keys() != KEYS or value['data_version'] != DATA_VERSION:
        raise FactFailure('invalid_arrival_rules')
    if type(value['review_every_days']) is not int or not 1 <= value['review_every_days'] <= 90:
        raise FactFailure('invalid_arrival_rules')
    if not all(type(value[key]) is list and value[key] for key in ('policies', 'countries')):
        raise FactFailure('invalid_arrival_rules')
    _check_sources(value['official_fallback'])
    for entry in (*value['policies'], value['arrival_card']):
        if type(entry) is not dict:
            raise FactFailure('invalid_arrival_rules')
        _check_sources(entry.get('sources'))
    _day(value['checked_at'])
    return value


def review_due(rules):
    """First day (Beijing calendar) on which the whole file counts as possibly out of date."""
    return _day(rules['checked_at']) + timedelta(days=rules['review_every_days'])
