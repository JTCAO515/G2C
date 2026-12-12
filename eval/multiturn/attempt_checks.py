"""Offline counts for the text-free attempts.checks projection of harness.turn (#2656).

Use an independent plan and draft judgements. Never emit turn keys, codes or per-row data.
"""
from collections import Counter, defaultdict
import json

from cj_strict_json import reject_duplicates

# Only these keys can be scored individually in this version of the redacted projection.
ENFORCE = frozenset(('not_empty', 'write_claims', 'no_internal_ids', 'share_safe'))
OBSERVE = frozenset(('sourced', 'no_absolutes', 'invented_party', 'contract', 'contract_labels', 'lost_passport_steps'))
PUBLIC = ENFORCE | OBSERVE
_PROTECTED = frozenset(('halal', 'diet_allergy', 'mobility', '[health]'))


def read_projection(path):
    """Reject duplicate JSON fields before a dictionary can silently discard them."""
    notes = json.loads(path.read_bytes(), object_pairs_hook=reject_duplicates(ValueError, 'duplicate projection field'))
    if not isinstance(notes, list):
        raise ValueError('expected a list of projected turns')
    return notes


def _rate(n, d):
    return {'n': n, 'd': d, 'rate': round(n / d, 6) if d else None}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate turn, check or judgement')
        result[key] = value
    return result


def _plan(keys):
    names = list(keys)
    if len(names) != len(set(names)) or not PUBLIC.issuperset(names):
        raise ValueError('expected distinct public checks')
    return frozenset(names)


def _read_checks(attempt, expected):
    if not isinstance(attempt, dict) or set(attempt) != {'checks'} or not isinstance(attempt['checks'], list):
        raise ValueError('expected projected checks')
    found = {}
    protected = 0
    visible_protected = set()
    for entry in attempt['checks']:
        if not isinstance(entry, dict) or entry.keys() - {'key', 'passed', 'codes', 'mode'}:
            raise ValueError('unprojected check')
        key = entry.get('key')
        if not isinstance(key, str):
            raise ValueError('invalid check key')
        passed, codes = entry.get('passed'), entry.get('codes')
        if (type(passed) is not bool or not isinstance(codes, list)
                or any(not isinstance(code, str) or not code for code in codes) or passed == bool(codes)):
            raise ValueError('inconsistent check result')
        if key in _PROTECTED:
            # The redactor replaces both findings and errors with the same opaque
            # entry, without a mode. Only still-visible keys must be unique.
            masked = key == '[health]'
            valid_mode = entry.get('mode') == 'observe' or (masked and 'mode' not in entry)
            valid_result = passed or (masked and codes == ['[health]'])
            if not valid_mode or not valid_result or key in visible_protected:
                raise ValueError('invalid protected entry')
            if not masked:
                visible_protected.add(key)
            protected += 1
            if protected > 3:
                raise ValueError('too many protected entries')
            continue
        if key not in expected or key in found:
            raise ValueError('unexpected or duplicate check')
        mode = 'enforce' if key in ENFORCE else 'observe'
        if entry.get('mode', 'enforce') != mode:
            raise ValueError('inconsistent check mode')
        found[key] = 'error' if 'check_error' in codes else 'pass' if passed else 'fail'
    return found, protected


def _compare(counts, actual, label):
    counts['expected'] += 1
    if actual in ('missing', 'error'):
        counts[actual] += 1
        return
    counts['executed'] += 1
    counts['hit'] += actual == 'fail'
    if label in ('pass', 'fail'):
        counts[label] += 1
        counts['false_alarm'] += label == 'pass' and actual == 'fail'
        counts['miss'] += label == 'fail' and actual == 'pass'
    else:
        counts[label] += 1


def _metrics(c, *, draft=False):
    return {
        'expected': c['expected'], 'missing': c['missing'], 'error': c['error'],
        'unlabeled': c['unlabeled'], 'not_applicable': c['not_applicable'],
        'blocked' if draft else 'triggered': _rate(c['hit'], c['executed']),
        'false_block' if draft else 'false_alarm': _rate(c['false_alarm'], c['pass']),
        'false_pass' if draft else 'miss': _rate(c['miss'], c['fail']),
    }


def _draft(enforced, found, gold):
    # A false alarm by one check is not a false block if another correctly stopped the draft.
    if any(key not in found for key in enforced):
        return 'missing', None
    if any(found[key] == 'error' for key in enforced):
        return 'error', None
    actual = 'fail' if any(found[key] == 'fail' for key in enforced) else 'pass'
    if any(key not in gold for key in enforced):
        return actual, 'unlabeled'
    if 'not_applicable' in gold.values():
        return actual, 'not_applicable'
    return actual, 'fail' if 'fail' in gold.values() else 'pass'


def _read_turn(note, count):
    if not isinstance(note, dict) or note.keys() - {'attempts', 'outcome'}:
        raise ValueError('unprojected or truncated note')
    outcome = note.get('outcome')
    attempts = note.get('attempts', [])
    if not isinstance(attempts, list) or len(attempts) != count:
        raise ValueError('attempt order cannot be aligned')
    if not count:
        allowed = ('program', 'fixed', 'declined')
    else:
        allowed = ('answered' if count == 1 else 'answered_after_retry',)
    if outcome != 'conservative' and outcome not in allowed:
        raise ValueError('invalid outcome for attempts')
    return attempts, outcome


def summarize(turns, *, expected, labels=()):
    """Join (turn, projected note) to (turn, ordered public key sets) and optional
    (turn, 1-based attempt, key, pass/fail/not_applicable) rows. A pass label means
    the independent reviewer would allow this draft for this criterion.
    """
    plan = _unique((turn, [_plan(keys) for keys in attempts]) for turn, attempts in expected)
    notes = _unique(turns)
    if notes.keys() - plan.keys():
        raise ValueError('unplanned turn')
    gold = _unique(((turn, number, key), label) for turn, number, key, label in labels)
    for (turn, number, key), label in gold.items():
        if (turn not in plan or type(number) is not int or not 1 <= number <= len(plan[turn])
                or key not in plan[turn][number - 1] or label not in ('pass', 'fail', 'not_applicable')):
            raise ValueError('invalid or unplanned judgement')

    phases = {name: defaultdict(Counter) for name in ('first', 'retry', 'all')}
    protected = bypass = turns_blocked = 0
    for turn, planned in plan.items():
        if turn in notes:
            attempts, outcome = _read_turn(notes[turn], len(planned))
            bypass += not planned
        else:
            attempts, outcome = None, None
        blocked = False
        for number, keys in enumerate(planned, 1):
            found, masked = ({}, 0) if attempts is None else _read_checks(attempts[number - 1], keys)
            protected += masked
            enforced = keys & ENFORCE
            if enforced:
                marked = {k: gold[turn, number, k] for k in enforced if (turn, number, k) in gold}
                actual, label = _draft(enforced, found, marked)
                if actual in ('pass', 'fail'):
                    if (actual == 'fail') != (number < len(planned) or outcome == 'conservative'):
                        raise ValueError('inconsistent enforcement outcome')
                    blocked |= actual == 'fail'
            for phase in (phases['first' if number == 1 else 'retry'], phases['all']):
                for key in keys:
                    _compare(phase[key], found.get(key, 'missing'), gold.get((turn, number, key), 'unlabeled'))
                if enforced:
                    _compare(phase['drafts'], actual, label)
        turns_blocked += blocked

    report = dict(planned_turns=len(plan), missing_turns=len(plan) - len(notes), bypass_turns=bypass,
                  turns_with_confirmed_block=turns_blocked, protected_entries=protected)
    for name, phase in phases.items():
        report[name] = {
            'drafts': _metrics(phase['drafts'], draft=True),
            'enforce': _metrics(sum((phase[k] for k in phase.keys() & ENFORCE), Counter())),
            'observe': _metrics(sum((phase[k] for k in phase.keys() & OBSERVE), Counter())),
            'checks': {k: dict(mode='enforce' if k in ENFORCE else 'observe', **_metrics(phase[k]))
                       for k in sorted(phase.keys() & PUBLIC)},
        }
    return report
