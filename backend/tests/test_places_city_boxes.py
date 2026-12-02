"""The Amap administrative export uses its whole outline and writes all eight boxes together."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'knowledge/places/import'))
import fetch_city_boxes as exporter  # noqa: E402

amap, placelib = exporter.amap, exporter.placelib
OUTLINE = '120.1,30.2;120.7,30.2;120.7,30.5;120.1,30.2|119.6,30.4;119.8,30.4;119.8,30.9;119.6,30.4'


def _reply(code, outline=OUTLINE, level='city'):
    return {'status': '1', 'districts': [{'adcode': code, 'level': level, 'polyline': outline}]}


def test_box_uses_disconnected_admin_areas_and_validates_the_requested_city(tmp_path, monkeypatch):
    out = tmp_path / 'city-boxes.amap.json'
    monkeypatch.setenv('CJ_AMAP_WEB_KEY', 'fixture-key')
    monkeypatch.setattr(placelib, 'CITY_BOXES_PATH', out)
    calls = []

    def fetch(path, params):
        assert path == '/v3/config/district'
        assert params == {'keywords': params['keywords'], 'subdistrict': '0', 'extensions': 'all'}
        calls.append(params['keywords'])
        return _reply(params['keywords'])

    monkeypatch.setattr(amap, 'make_fetch', lambda key: fetch)
    assert exporter.main() == 0
    assert calls == list(placelib.NEW_CITY_ADCODES.values())
    assert placelib.read_amap_boxes(out) == dict.fromkeys(placelib.NEW_CITY_ADCODES, [30.2, 30.9, 119.6, 120.7])
    assert 'fixture-key' not in out.read_text()

    monkeypatch.setattr(amap, 'make_fetch', lambda key: lambda path, params: _reply('000000'))
    before = out.read_bytes()
    assert exporter.main() == 1
    assert out.read_bytes() == before


@pytest.mark.parametrize('outline', ['', '120,30;xxx', '120,30;121,91', '120,30;120,30'])
def test_bad_outline_cannot_be_used_as_a_coordinate_box(outline):
    with pytest.raises(amap.AmapError):
        exporter.city_box(lambda path, params: _reply('610100', outline), '610100')


def test_missing_key_leaves_the_result_alone(tmp_path, monkeypatch):
    out = tmp_path / 'city-boxes.amap.json'
    monkeypatch.delenv('CJ_AMAP_WEB_KEY', raising=False)
    monkeypatch.setattr(placelib, 'CITY_BOXES_PATH', out)
    assert exporter.main() == 2 and not out.exists()


def test_partial_generated_city_set_is_refused(tmp_path):
    out = tmp_path / 'city-boxes.amap.json'
    out.write_text(json.dumps({'xian': [30, 31, 100, 101]}))
    with pytest.raises(placelib.Invalid, match='eight new cities'):
        placelib.read_amap_boxes(out)
