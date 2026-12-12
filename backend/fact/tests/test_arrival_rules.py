"""The server copy of the arrival rules is the App's file, generated from one source (#1730)."""
from datetime import timedelta
import importlib.util
import json
from pathlib import Path

import pytest

from cj_fact import arrival, attraction
from cj_fact.arrival import RULES_PATH, load_rules, review_due
from cj_fact.policy import FactFailure

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'knowledge/arrival/arrival-rules.v1.json'
APP_COPY = ROOT / 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioArrivalRules.v1.json'


def test_server_and_app_copies_are_byte_identical_to_the_source():
    raw = SOURCE.read_bytes()
    assert RULES_PATH.read_bytes() == raw, 'server copy differs; run knowledge/arrival/sync_copies.py'
    assert APP_COPY.read_bytes() == raw, 'App copy differs; run knowledge/arrival/sync_copies.py'


def test_sync_script_check_mode_agrees():
    spec = importlib.util.spec_from_file_location('arrival_sync', ROOT / 'knowledge/arrival/sync_copies.py')
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    assert sync.stale() == []
    assert sync.main(['--check']) == 0


def test_server_copy_loads_with_the_app_shape():
    rules = load_rules()
    assert rules['data_version'] == 1
    assert {country['code'] for country in rules['countries']} >= {'US', 'GB'}
    assert all(policy['id'] and policy['checked_at'] for policy in rules['policies'])
    assert review_due(rules) - timedelta(days=rules['review_every_days']) == \
        __import__('datetime').date.fromisoformat(rules['checked_at'])


@pytest.mark.parametrize('mutate', [
    lambda raw: raw.replace(b'"data_version": 1', b'"data_version": 2', 1),
    lambda raw: raw.replace(b'{', b'{"data_version": 1, ', 1),  # duplicate key
    lambda raw: raw[:-20],
    lambda raw: b'',
])
def test_reshaped_or_broken_copy_fails_closed(tmp_path, mutate):
    path = tmp_path / 'arrival_rules.v1.json'
    path.write_bytes(mutate(RULES_PATH.read_bytes()))
    with pytest.raises(FactFailure):
        load_rules(path)


def test_missing_copy_fails_closed(tmp_path):
    with pytest.raises(FactFailure):
        load_rules(tmp_path / 'absent.json')


def test_source_is_valid_json_object():
    assert type(json.loads(SOURCE.read_text(encoding='utf-8'))) is dict


def _with_extra(tmp_path, raw_value):
    # Inject literal JSON tokens before decoding: a float fixture would already be infinity.
    document = json.loads(RULES_PATH.read_bytes())
    document['arrival_card']['extra'] = 'RAW_VALUE'
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(document).replace('"RAW_VALUE"', raw_value), encoding='utf-8')
    return path


@pytest.mark.parametrize('token', ['1e999', '-1e999', '[{"nested": -1E+999}]', 'NaN', 'Infinity', '-Infinity'])
def test_nonfinite_numbers_fail_when_reading_the_rules(tmp_path, token):
    path = _with_extra(tmp_path, token)
    with pytest.raises(FactFailure, match='^nonfinite_arrival_json$'):
        load_rules(path)


def test_finite_decimals_and_exponents_keep_their_values(tmp_path):
    path = _with_extra(tmp_path, '[1.25, -2.5e-3, 1e308, "1e999"]')
    assert load_rules(path)['arrival_card']['extra'] == [1.25, -0.0025, 1e308, '1e999']


@pytest.mark.parametrize('module, code', [
    (arrival, 'invalid_arrival_date'),
    (attraction, 'invalid_attraction_date'),
])
@pytest.mark.parametrize('bad', ['2026-W50-1', '20261207', '2026-02-29', None])
def test_rule_copies_only_accept_real_calendar_dates(tmp_path, module, code, bad):
    document = json.loads(module.RULES_PATH.read_bytes())
    if module is arrival:
        document['checked_at'] = bad
    else:
        document['rules'][0]['checked_on'] = bad
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
    with pytest.raises(FactFailure, match=code):
        module.load_rules(path)


@pytest.mark.parametrize('field', ['url', 'en', 'zh'])
@pytest.mark.parametrize('bad', [42, ['not a string'], None, '', '  '])
def test_policy_citation_text_is_checked_at_load(tmp_path, field, bad):
    document = json.loads(RULES_PATH.read_bytes())
    source = document['policies'][0]['sources'][0]
    target = source if field == 'url' else source['publisher']
    target[field] = bad
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    with pytest.raises(FactFailure, match='invalid_arrival_source'):
        load_rules(path)


@pytest.mark.parametrize('mutate', [
    lambda doc: doc['policies'][0].pop('sources'),
    lambda doc: doc['policies'][0]['sources'].clear(),
    lambda doc: doc['policies'][0]['sources'][0].pop('url'),
    lambda doc: doc['policies'][0]['sources'][0]['publisher'].pop('en'),
    lambda doc: doc['arrival_card']['sources'][0].pop('publisher'),
    lambda doc: doc['arrival_card']['sources'][0].update(publisher=['bad']),
    lambda doc: doc['official_fallback'][0]['publisher'].pop('zh'),
    lambda doc: doc['official_fallback'].append(None),
])
def test_incomplete_source_groups_fail_closed(tmp_path, mutate):
    document = json.loads(RULES_PATH.read_bytes())
    mutate(document)
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    with pytest.raises(FactFailure, match='invalid_arrival_source'):
        load_rules(path)
