"""Production grammar/capability checks against the frozen #860 examples."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from cj_trip.domain import packed
from cj_trip.structured_v3 import (FieldRejected, legacy_validation_view, place_matched, place_unverified,
                                   validate_document, validate_place)
from cj_trip.structured import validate_document as old_v1
from cj_trip.structured_v2 import validate_document as old_v2

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = json.loads((ROOT / 'contracts/trip/structured-examples.3.json').read_bytes())


def materialize(case):
    value = deepcopy(FIXTURES['dated' if case.get('dated') else 'base'])
    for change in case['changes']:
        parent = value
        for part in change['path'][:-1]:
            parent = parent[part]
        if change.get('delete'):
            del parent[change['path'][-1]]
        else:
            parent[change['path'][-1]] = deepcopy(change['value'])
    return value


@pytest.mark.parametrize('name', ['base', 'dated'])
def test_frozen_calendar_examples_and_legacy_mutual_exclusion(name):
    value = deepcopy(FIXTURES[name])
    before = deepcopy(value)
    validate_document(value)
    assert value == before
    for legacy in (old_v1, old_v2):
        with pytest.raises(ValueError):
            legacy(value)


@pytest.mark.parametrize('case', FIXTURES['schema_accept'], ids=lambda c: c['name'])
def test_calendar_boundaries_and_reported_conflicts(case):
    value = materialize(case)
    before = deepcopy(value)
    validate_document(value)
    assert value == before


@pytest.mark.parametrize('case', FIXTURES['schema_reject'] + FIXTURES['semantic_reject'], ids=lambda c: c['name'])
def test_shape_and_calendar_semantic_rejections(case):
    with pytest.raises(ValueError):
        validate_document(materialize(case))


# ---- the optional item `place` (Amap check result)

CHECKED = '2026-12-02T08:15:30Z'


def with_place(place, name='base'):
    value = deepcopy(FIXTURES[name])
    value['items'][0]['place'] = place
    return value


def test_the_builders_make_exactly_the_documented_shapes():
    matched = place_matched(CHECKED, 'B000A8UIN8', '故宫博物院', '116.397029,39.917839', '景山前街4号')
    assert matched == dict(state='matched', provider='amap', checked_at=CHECKED, amap_id='B000A8UIN8', name='故宫博物院',
                           coordinate=dict(raw='116.397029,39.917839', longitude='116.397029', latitude='39.917839', crs='GCJ-02'),
                           address='景山前街4号')
    assert place_matched(CHECKED, 'B1', 'x', '116.4,39.9')['address'] is None
    assert place_unverified(CHECKED) == dict(state='unverified', provider='amap', checked_at=CHECKED)
    for name in ('base', 'dated'):
        validate_document(with_place(matched, name))
        validate_document(with_place(place_unverified(CHECKED), name))


@pytest.mark.parametrize('bad', [
    lambda p: p.update(checked_at='2026-13-45T25:61:61Z'),
    lambda p: p.update(checked_at='2026-12-02T08:15:30+08:00'),
    lambda p: p.update(provider='google'),
    lambda p: p.update(state='partial'),
    lambda p: p.update(rating=5),
    lambda p: p.update(amap_id='B000 A8'),
    lambda p: p.update(name=' '),
    lambda p: p.update(address=''),
    lambda p: p['coordinate'].update(latitude='39.91784'),
    lambda p: p['coordinate'].update(crs='WGS-84'),
    lambda p: p['coordinate'].update(raw='200.000000,39.917839', longitude='200.000000'),
    lambda p: p.pop('coordinate'),
    lambda p: p.pop('address'),
])
def test_a_malformed_matched_place_is_refused_and_names_its_field(bad):
    place = place_matched(CHECKED, 'B000A8UIN8', '故宫博物院', '116.397029,39.917839', '景山前街4号')
    bad(place)
    with pytest.raises(FieldRejected) as caught:
        validate_document(with_place(place))
    assert caught.value.field.startswith('items[0].place')


def test_an_unverified_place_carries_nothing_a_match_would():
    for extra in ('amap_id', 'name', 'coordinate', 'address'):
        place = dict(place_unverified(CHECKED), **{extra: 'x'})
        with pytest.raises(FieldRejected):
            validate_place(place)
    for value in (None, [], 'matched', 5):
        with pytest.raises(FieldRejected):
            validate_place(value)


def test_content_without_place_is_byte_identical_and_the_legacy_view_never_sees_one():
    plain = deepcopy(FIXTURES['base'])
    packed_before = packed(plain)
    validate_document(plain)
    assert packed(plain) == packed_before and 'place' not in packed_before.decode()
    placed = with_place(place_unverified(CHECKED))
    view = legacy_validation_view(placed)
    assert all('place' not in item for item in view['items'])
    assert 'place' in placed['items'][0]                       # the stored document is untouched
    old_v2(view)                                               # and the legacy grammar still accepts the view


def test_an_old_checker_would_refuse_a_place_so_the_switch_must_stay_off_until_consumers_accept_it():
    # The frozen legacy grammars know nothing of `place`: this is why CJ_LIO_PLACE_CHECK defaults off.
    placed = with_place(place_unverified(CHECKED))
    for legacy in (old_v1, old_v2):
        with pytest.raises(ValueError):
            legacy(placed)
