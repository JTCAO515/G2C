"""A-5 (#2849): the visa-free stay countdown on the server side, against the vectors shared with the App
(contracts/reminders/visa-stay-vectors.v1.json) and the bundled rules."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from cj_fact import arrival
from cj_feasibility import visa_stay as vs

VECTORS = Path(__file__).resolve().parents[3] / 'contracts' / 'reminders' / 'visa-stay-vectors.v1.json'


def _vectors():
    return json.loads(VECTORS.read_text('utf-8'))


def _now(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


@pytest.mark.parametrize('case', _vectors()['cases'], ids=lambda c: c['name'])
def test_shared_vectors(case):
    rules = _vectors()['rules']
    trip, expect, now = case['trip'], case['expect'], _now(case['now'])
    arrival_day = date.fromisoformat(trip['arrival'])
    outcome, reason, policy, limit = vs.evaluate(rules, trip['country'], arrival_day, trip['stay_days'],
                                                 trip['onward'], now.astimezone(vs.BEIJING).date())
    assert (outcome if reason is None else f'{outcome}:{reason}') == expect['outcome']
    assert (policy or limit or {}).get('id') == expect['policy']
    last = date.fromisoformat(trip['trip_last_day']) if trip['trip_last_day'] else None
    assert vs.triggers(rules, trip['country'], arrival_day, trip['stay_days'], trip['onward'], now, last) \
        == expect['triggers']


def test_vector_rules_pass_the_servers_own_rules_check(tmp_path):
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(_vectors()['rules'], ensure_ascii=False), 'utf-8')
    rules = arrival.load_rules(path)
    assert vs.review_due(rules) == date(2027, 3, 8) == arrival.review_due(rules)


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
