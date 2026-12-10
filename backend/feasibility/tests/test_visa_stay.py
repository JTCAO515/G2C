"""A-5 (#2849): the visa-free stay countdown on the server side, against the vectors shared with the App
(contracts/reminders/visa-stay-vectors.v1.json, and visa-stay-boundary-vectors.v1.json added after it) and the
bundled rules."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from cj_fact import arrival
from cj_feasibility import visa_stay as vs

VECTORS = Path(__file__).resolve().parents[3] / 'contracts' / 'reminders' / 'visa-stay-vectors.v1.json'
BOUNDARY = VECTORS.with_name('visa-stay-boundary-vectors.v1.json')


def _vectors(path=VECTORS):
    return json.loads(path.read_text('utf-8'))


def _cases():
    return [(path, case) for path in (VECTORS, BOUNDARY) for case in _vectors(path)['cases']]


def _now(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


@pytest.mark.parametrize('path,case', _cases(), ids=[c['name'] for _, c in _cases()])
def test_shared_vectors(path, case):
    rules = _vectors(path)['rules']
    trip, expect, now = case['trip'], case['expect'], _now(case['now'])
    arrival_day = date.fromisoformat(trip['arrival'])
    outcome, reason, policy, limit = vs.evaluate(rules, trip['country'], arrival_day, trip['stay_days'],
                                                 trip['onward'], now.astimezone(vs.BEIJING).date())
    assert (outcome if reason is None else f'{outcome}:{reason}') == expect['outcome']
    assert (policy or limit or {}).get('id') == expect['policy']
    last = date.fromisoformat(trip['trip_last_day']) if trip['trip_last_day'] else None
    assert vs.triggers(rules, trip['country'], arrival_day, trip['stay_days'], trip['onward'], now, last) \
        == expect['triggers']


@pytest.mark.parametrize('vectors', (VECTORS, BOUNDARY), ids=lambda p: p.name)
def test_vector_rules_pass_the_servers_own_rules_check(tmp_path, vectors):
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(_vectors(vectors)['rules'], ensure_ascii=False), 'utf-8')
    rules = arrival.load_rules(path)
    assert vs.review_due(rules) == date(2027, 3, 8) == arrival.review_due(rules)


def test_boundary_vectors_only_add_to_v1():
    """The boundary file keeps v1 frozen: its rules are v1's plus one test policy and one test country, which never
    reach the bundled rules; its cases are new names, each of a boundary v1 does not pin."""
    v1, extra = _vectors(), _vectors(BOUNDARY)
    assert extra['version'] == 'visa-stay-boundary-vectors.1'
    assert extra['rules']['policies'][:len(v1['rules']['policies'])] == v1['rules']['policies']
    assert extra['rules']['countries'][:len(v1['rules']['countries'])] == v1['rules']['countries']
    assert {k: v for k, v in extra['rules'].items() if k not in ('policies', 'countries')} == \
        {k: v for k, v in v1['rules'].items() if k not in ('policies', 'countries')}
    added = extra['rules']['policies'][len(v1['rules']['policies']):]
    assert [p['id'] for p in added] == ['p-free-20-open'] and added[0]['valid_until'] is None
    assert [c['code'] for c in extra['rules']['countries'][len(v1['rules']['countries']):]] == ['XA']
    bundled = arrival.load_rules()
    assert 'p-free-20-open' not in {p['id'] for p in bundled['policies']}
    assert 'XA' not in {c['code'] for c in bundled['countries']}
    assert not {c['name'] for c in extra['cases']} & {c['name'] for c in v1['cases']}
    # Each boundary has its positive case and the negative one on the next day (ADR-0007 §3: positive and negative).
    by_day = {(c['trip']['country'], c['trip']['arrival'], c['trip']['stay_days']): c['expect']['outcome']
              for c in extra['cases']}
    assert by_day[('DD', '2027-03-01', 10)] == 'visa_free' and by_day[('DD', '2027-02-28', 10)] == 'check_official:not_verified'
    assert by_day[('AA', '2028-12-31', 1)] == 'visa_free' and by_day[('AA', '2029-01-01', 1)] == 'check_official:policy_ended'
    assert by_day[('AA', '2028-12-31', 2)] == 'check_official:policy_may_end_during_trip'
    # The countdown with no end date really schedules: both reminders, at 09:00.
    open_ended = [c for c in extra['cases'] if c['trip']['country'] == 'XA']
    assert [t['fire_at'] for c in open_ended for t in c['expect']['triggers']] == \
        ['2026-12-26T09:00:00+08:00', '2026-12-28T09:00:00+08:00']


def test_vectors_cover_every_boundary():
    cases = _vectors()['cases']
    outcomes = {c['expect']['outcome'] for c in cases}
    assert outcomes == {'visa_free', 'transit', 'visa_required', 'check_official:not_covered',
                        'check_official:not_verified', 'check_official:policy_ended',
                        'check_official:policy_may_end_during_trip', 'check_official:overdue_for_review',
                        'check_official:stay_at_limit'}
    variants = {t['dedupe_key'].rsplit(':', 1)[1] for c in cases for t in c['expect']['triggers']}
    assert variants == {'3', '1', 'limit', 'mismatch'}
    records = [t for c in cases for t in c['expect']['triggers']]
    # Transit never schedules; limit and mismatch never schedule; mismatch can only be dismissed.
    assert all(t['fire_at'] is None for t in records if t['facts'].get('kind') == 'transit')
    assert all(t['fire_at'] is None and t['level'] == 'ask' for t in records
               if t['dedupe_key'].endswith((':limit', ':mismatch')))
    assert all(t['proposal'] == ['dismiss'] for t in records if t['dedupe_key'].endswith(':mismatch'))
    assert all(t['sources'] and all(s['url'].startswith('https://') for s in t['sources']) for t in records)
    assert len({c['name'] for c in cases}) == len(cases)


def test_bundled_rules_count_from_the_arrival_day():
    """The real file: Germany is in the 2028 extension; arrival day 1, so 30 days end on arrival + 29."""
    rules = arrival.load_rules()
    today = date.fromisoformat(rules['checked_at'])
    outcome, _, policy, _ = vs.evaluate(rules, 'DE', today, 30, False, today)
    assert outcome == vs.VISA_FREE and policy['max_stay_days'] == 30 and policy['valid_until'] == '2028-12-31'
    found = vs.triggers(rules, 'DE', today, 30, False, datetime.combine(today, datetime.min.time(), vs.BEIJING))
    lasts = {t['facts']['last_allowed_day'] for t in found}
    assert lasts <= {date.fromordinal(today.toordinal() + 29).isoformat()}
    assert all(t['sources'] and t['sources'][0]['url'].startswith('https://') for t in found)


def test_now_must_carry_a_zone():
    rules = _vectors()['rules']
    with pytest.raises(TypeError):
        vs.triggers(rules, 'AA', date(2026, 12, 10), 30, False, datetime(2026, 12, 10, 8))
    assert vs.triggers(rules, 'AA', date(2026, 12, 10), 30, False, datetime(2026, 12, 10, 0, tzinfo=timezone.utc))
