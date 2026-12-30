"""The server copies of the place library are the sources, byte for byte, and read back strictly (#1985)."""
import importlib.util
import json
from pathlib import Path

import pytest

from cj_fact import places
from cj_fact.policy import FactFailure

ROOT = Path(__file__).resolve().parents[3]


def generator():
    spec = importlib.util.spec_from_file_location('places_generate', ROOT / 'knowledge/places/generate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_server_copy_is_byte_identical_to_its_source():
    module = generator()
    assert module.LAYOUT.server_dir == ROOT / 'backend/fact/cj_fact'
    for city in places.CITIES:
        source, copy = ROOT / f'knowledge/places/{city}.v1.json', places.path_for(city)
        assert source.is_file() == copy.is_file(), f'{city}: run python3 -B knowledge/places/validate.py --write'
        if source.is_file():
            assert copy.read_bytes() == source.read_bytes()
            assert places.load_city(city)['city'] == city


def test_city_tables_agree_with_the_generator():
    module = generator()
    assert module.placelib.CITIES == places.CITIES
    assert module.placelib.VERSION == places.VERSION
    assert set(module.placelib.CATEGORIES) == places.CATEGORIES


def _doc(**change):
    entry = {'id': 'pl_bj_a', 'city': 'beijing', 'category': 'attraction', 'rank': 2, 'name_zh': '甲', 'name_en': 'Alpha',
             'aliases_zh': ['甲地'], 'aliases_en': ['The Alpha']}
    return {'version': places.VERSION, 'city': 'beijing',
            'places': [entry, {**entry, 'id': 'pl_bj_b', 'rank': 1, 'name_zh': '乙', 'name_en': 'Beta', 'aliases_zh': [], 'aliases_en': []},
                       {**entry, 'id': 'pl_bj_c', 'rank': None, 'name_zh': '丙', 'name_en': 'Gamma', 'aliases_zh': [], 'aliases_en': [], 'category': 'food'}],
            **change}


def write(tmp_path, doc, name='places_beijing.v1.json'):
    path = tmp_path / name
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    return path


def test_selectors(tmp_path):
    doc = places.load_city('beijing', write(tmp_path, _doc()))
    assert places.by_id(doc, 'pl_bj_b')['name_en'] == 'Beta' and places.by_id(doc, 'pl_bj_x') is None
    assert [p['id'] for p in places.by_category(doc, 'attraction')] == ['pl_bj_b', 'pl_bj_a']
    assert places.match_name(doc, 'the alpha')['id'] == 'pl_bj_a'
    assert places.match_name(doc, '甲地')['id'] == 'pl_bj_a'
    assert places.match_name(doc, 'Alph') is None


@pytest.mark.parametrize('mutate', [
    lambda d: d.update(version='g2c-places.2'),
    lambda d: d.update(city='shanghai'),
    lambda d: d.update(extra=1),
    lambda d: d.update(places={}),
    lambda d: d['places'][0].update(id='pl_sh_a'),
    lambda d: d['places'][1].update(id='pl_bj_a'),   # duplicate id
    lambda d: d['places'][0].update(category='museum'),
    lambda d: d['places'][0].update(city='shanghai'),
])
def test_a_reshaped_copy_fails_closed(tmp_path, mutate):
    doc = _doc()
    mutate(doc)
    with pytest.raises(FactFailure):
        places.load_city('beijing', write(tmp_path, doc))


def test_missing_oversized_or_duplicate_key_copy_fails_closed(tmp_path):
    with pytest.raises(FactFailure):
        places.load_city('beijing', tmp_path / 'absent.json')
    with pytest.raises(FactFailure):
        places.load_city('atlantis')
    path = write(tmp_path, _doc())
    path.write_text(path.read_text(encoding='utf-8').replace('"version"', '"version": "x", "version"', 1), encoding='utf-8')
    with pytest.raises(FactFailure):
        places.load_city('beijing', path)


def test_new_city_copy_can_be_loaded_and_selects_new_categories(tmp_path):
    city = 'xian'
    experience = {
        'id': 'pl_xa_craft', 'city': city, 'category': 'experience', 'rank': 1,
        'name_zh': '工艺课', 'name_en': 'Craft Class', 'aliases_zh': [], 'aliases_en': [],
    }
    service = {**experience, 'id': 'pl_xa_locker', 'category': 'service',
               'name_zh': '寄存柜', 'name_en': 'Luggage Lockers'}
    path = write(tmp_path, _doc(city=city, places=[experience, service]), 'places_xian.v1.json')
    copy = places.load_city(city, path)
    assert places.by_category(copy, 'experience') == [experience]
    assert places.by_category(copy, 'service') == [service]


def test_exact_taxi_destination_blocks_unverified_coords_and_preserves_provenance():
    beijing = places.load_city('beijing')
    tiantan = places.by_id(beijing, 'pl_bj_tiantan')
    badachu = places.by_id(beijing, 'pl_bj_badachu')
    huanghuacheng = places.by_id(beijing, 'pl_bj_huanghuacheng')
    assert tiantan is not None and badachu is not None and huanghuacheng is not None

    assert places.coord_status(tiantan) == 'verified'
    taxi = places.exact_taxi_destination(tiantan)
    assert taxi is not None
    assert taxi['coord_status'] == 'verified'
    assert taxi['gcj02'] == tiantan['location']['gcj02']
    assert taxi['coord_source'] == tiantan['location']['coord_source']
    assert taxi['verified_at'] == '2026-12-28'

    shanghai = places.load_city('shanghai')
    chenshan = places.by_id(shanghai, 'pl_sh_chenshan')
    assert chenshan is not None

    for unverified in (badachu, huanghuacheng, chenshan):
        assert places.coord_status(unverified) == 'unverified'
        assert places.exact_taxi_destination(unverified) is None

    # Non-finite floats (NaN / Inf) fail closed as unverified and never build a taxi destination.
    for bad_lat, bad_lng in ((float('nan'), 116.4), (39.9, float('inf')), (float('-inf'), 116.4)):
        corrupt = {'id': 'pl_bj_corrupt', 'location': {'gcj02': {'lat': bad_lat, 'lng': bad_lng}}}
        assert places.coord_status(corrupt) == 'unverified'
        assert places.exact_taxi_destination(corrupt) is None

    # Wikidata CC0 WGS-84 entity reference points must NOT impersonate GCJ-02 or build an exact taxi destination.
    yufosi = places.by_id(shanghai, 'pl_sh_yufosi_temple')
    assert yufosi is not None
    assert yufosi['location']['coord_source'] == 'wikidata_cc0'
    assert yufosi['location']['license'] == 'CC0-1.0'
    assert 'wgs84' in yufosi['location'] and 'gcj02' not in yufosi['location']
    assert places.coord_status(yufosi) == 'unverified'
    assert places.exact_taxi_destination(yufosi) is None
