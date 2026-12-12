"""Gaode place provenance for the journey (#2644 P4-f): only this run's observed places pass; ids become places."""
from hashlib import sha256

import pytest

from cj_trip.domain import packed
from cj_trip.journey_places import observed_place_verifier, place_from_record, resolve_places
from cj_trip.structured_v4 import _place


def record(amap_id='B000A8UIN8', name='故宫博物院', raw='116.397029,39.917839', role='poi_center', ref='op-1'):
    lon, lat = raw.split(',')
    payload = dict(amap_id=amap_id, name_zh=name, coordinate=dict(raw=raw, longitude=lon, latitude=lat, crs='GCJ-02'),
                   coordinate_role=role, address='景山前街4号')
    return dict(provider='amap', kind='place', reference=f'{ref}:poi:{amap_id}',
                sha256=sha256(packed(payload)).hexdigest(), payload=payload)


GUGONG = record()
ROUTE = dict(provider='amap', kind='route', reference='op-2:route:1', sha256=sha256(packed({'x': 1})).hexdigest(),
             payload={'x': 1})


def test_the_place_built_from_a_record_is_a_valid_matched_place_with_a_pinyin_name():
    place = place_from_record(GUGONG)
    _place(place)
    assert place['state'] == 'matched' and place['name_en'] == 'gu gong bo wu yuan' and place['name_en_source'] is None
    assert place['source'] == {k: GUGONG[k] for k in ('provider', 'kind', 'reference', 'sha256')}


def test_only_an_observed_place_with_the_observed_fields_passes():
    verify = observed_place_verifier([GUGONG, ROUTE])
    place = place_from_record(GUGONG)
    assert verify(place) is True
    assert verify(dict(place, name_en='Temple of Heaven')) is False     # no sourced English name: pinyin only
    for changed in (dict(place, address='别处'), dict(place, coordinate_role='entrance'), dict(place, amap_id='B0X'),
                    dict(place, name_zh='故宫'), dict(place, source=dict(place['source'], reference='op-9:poi:B0')),
                    dict(place, source=dict(place['source'], sha256='0' * 64)),
                    dict(place, name_en_source=dict(place['source'], kind='name')),
                    dict(place, state='unconfirmed'), dict(place, extra=1), 'B000A8UIN8', None,
                    dict(place, source=dict(place['source'], reference=['x'])),
                    dict(place, source=dict(place['source'], sha256={'a': 1}))):
        assert verify(changed) is False, changed
    assert observed_place_verifier([])(place) is False


def test_records_must_be_exact_observations():
    for bad in ([dict(GUGONG, sha256='0' * 64)], [dict(GUGONG, extra=1)], [dict(GUGONG, provider='google')], 'x',
                [dict(GUGONG, reference='op-1:poi:B0OTHER')],
                [dict(GUGONG, payload=dict(GUGONG['payload'], extra=1),
                      sha256=sha256(packed(dict(GUGONG['payload'], extra=1))).hexdigest())]):
        with pytest.raises(ValueError):
            observed_place_verifier(bad)


def test_a_provider_id_becomes_the_observed_place_only_when_it_is_unambiguous():
    hotel = record('B0HOTEL1', '北京饭店', '116.410000,39.910000', ref='op-3')
    entrance = record(raw='116.397100,39.917900', role='entrance', ref='op-4')
    ops = [dict(op='add_item', day=1, text='故宫', place='B000A8UIN8'), dict(op='wish_add', text='饭店', place='B0HOTEL1'),
           dict(op='replace_item', item='d1.1', text='x', place='B0NOTSEEN'), dict(op='rename_trip', title='t'),
           dict(op='create_trip', title='t', days=[], items=[dict(day=1, text='故宫', place='B000A8UIN8')],
                lodging=dict(area='东城', recommendations=[dict(place='B0HOTEL1')]))]
    out = resolve_places(ops, [GUGONG, hotel, ROUTE])
    assert out[0]['place'] == place_from_record(GUGONG) and out[1]['place'] == place_from_record(hotel)
    assert out[2] == ops[2] and out[3] == ops[3] and ops[0]['place'] == 'B000A8UIN8'      # input not changed
    assert out[4]['items'][0]['place'] == place_from_record(GUGONG)
    assert out[4]['lodging']['recommendations'][0]['place'] == place_from_record(hotel)
    again = resolve_places(ops, [GUGONG, GUGONG])                                          # same place twice: fine
    assert again[0]['place'] == place_from_record(GUGONG)
    two = resolve_places(ops, [GUGONG, entrance])                                          # two observed points
    assert two[0]['place'] == 'B000A8UIN8'
    odd = [dict(op=['add_item'], place='B000A8UIN8'), dict(op={'x': 1}), 'add_item', 7]
    assert resolve_places(odd, [GUGONG]) == odd                                           # left for the engine
    verify = observed_place_verifier([GUGONG, hotel])
    assert verify(out[0]['place']) and verify(out[4]['lodging']['recommendations'][0]['place'])
