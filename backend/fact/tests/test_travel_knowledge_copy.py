"""The server copy of the national travel cards is the catalogue, byte for byte (Lab ①, #2435)."""
from datetime import date, timedelta
import importlib.util
from pathlib import Path
import re

import pytest

from cj_fact.policy import FactFailure
from cj_fact.travel import CATALOGUE_PATH, TOPICS, by_topic, load_catalogue

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'knowledge/travel/national.v1.json'


def validator():
    spec = importlib.util.spec_from_file_location('travel_knowledge', ROOT / 'knowledge/travel/validate.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def checked_day(doc):
    # Observe on the latest check day, not the wall clock, so CI never turns red on a calendar day.
    return max(date.fromisoformat(entry['checked_on']) for entry in doc['entries'])


def test_server_copy_is_byte_identical_to_the_catalogue():
    assert CATALOGUE_PATH.read_bytes() == SOURCE.read_bytes(), 'run python3 -B knowledge/travel/validate.py --write'
    module = validator()
    assert (module.CATALOGUE, module.SERVER_COPY) == (SOURCE, CATALOGUE_PATH)
    assert module.main([]) == 0


def test_validator_fails_on_a_stale_copy_and_write_repairs_it(tmp_path, capsys):
    module = validator()
    copy = tmp_path / 'copy.json'
    copy.write_bytes(SOURCE.read_bytes() + b' ')
    assert module.main([], server_copy=copy) == 1
    assert 'out of date' in capsys.readouterr().err
    assert module.main(['--write'], server_copy=copy) == 0
    assert copy.read_bytes() == SOURCE.read_bytes()
    assert module.main(['--wirte'], server_copy=copy) == 2


def test_write_does_not_touch_the_copy_when_the_source_is_invalid(tmp_path):
    module = validator()
    source, copy = tmp_path / 'source.json', tmp_path / 'copy.json'
    source.write_bytes(SOURCE.read_bytes().replace(b'"checked_on": "', b'"checked_on": "x', 1))
    copy.write_bytes(b'previous')
    with pytest.raises(module.Invalid):
        module.main(['--write'], catalogue=source, server_copy=copy)
    assert copy.read_bytes() == b'previous'


def test_the_server_reads_what_the_validator_accepts_and_topics_match():
    assert load_catalogue() == validator().load(SOURCE)
    assert TOPICS == validator().TOPICS


def test_each_topic_has_one_card_with_official_https_sources():
    doc = load_catalogue()
    today = checked_day(doc)
    for topic in sorted(TOPICS):
        entry, = by_topic(doc, topic, today=today)
        assert entry['source_urls'] and all(url.startswith('https://') for url in entry['source_urls'])


def test_a_card_on_or_after_its_review_deadline_is_not_returned():
    doc = load_catalogue()
    for entry in doc['entries']:
        deadline = date.fromisoformat(entry['expires_on'])
        assert entry in by_topic(doc, entry['topic'], today=deadline - timedelta(days=1))
        assert entry not in by_topic(doc, entry['topic'], today=deadline)


@pytest.mark.parametrize('call', [
    lambda doc: by_topic(doc, 'visa_policy', today=date(2026, 12, 8)),
    lambda doc: by_topic(doc, None, today=date(2026, 12, 8)),
    lambda doc: by_topic(doc, 'rail_luggage', today='2026-12-08'),
    lambda doc: by_topic(doc, 'rail_luggage', today=None),
])
def test_bad_arguments_fail_closed(call):
    with pytest.raises(FactFailure):
        call(load_catalogue())


@pytest.mark.parametrize('mutate', [
    lambda raw: raw.replace(b'"g2c-travel-knowledge.1"', b'"g2c-travel-knowledge.2"', 1),
    lambda raw: raw.replace(b'{', b'{"version": "g2c-travel-knowledge.1", ', 1),  # duplicate key
    lambda raw: raw.replace(b'"checked_on": "', b'"checked_on": "x', 1),
    lambda raw: re.sub(rb'"expires_on": "\d{4}-\d{2}-\d{2}"', b'"expires_on": "2026-12-01"', raw, count=1),
    lambda raw: re.sub(rb'"expires_on": "\d{4}-\d{2}-\d{2}"', b'"expires_on": "2027-06-01"', raw, count=1),
    lambda raw: raw.replace(b'"topic": "', b'"topic": "x', 1),
    lambda raw: raw.replace(b'"source_urls": [', b'"source_urls": ["http://www.gov.cn/a", ', 1),
    lambda raw: raw.replace(b'"source_urls": [', b'"source_urls": ["https://www.gov.cn/", ', 1),
    lambda raw: raw.replace(b'"text_en": "', b'"text_en": " ', 1),
    lambda raw: raw.replace(b'"text_en": "', b'"text_en": "line\\n', 1),
    lambda raw: raw.replace(b'"title"', b'"extra": 1, "title"', 1),
    lambda raw: raw.replace(b'"travel.', b'"travel.Bad_', 1),
    lambda raw: raw[:-40],
    lambda raw: b'',
    lambda raw: b'NaN',
])
def test_broken_copy_fails_closed(tmp_path, mutate):
    path = tmp_path / 'travel.json'
    broken = mutate(CATALOGUE_PATH.read_bytes())
    assert broken != CATALOGUE_PATH.read_bytes(), 'mutation did not apply'
    path.write_bytes(broken)
    with pytest.raises(FactFailure):
        load_catalogue(path)


def test_missing_copy_fails_closed(tmp_path):
    with pytest.raises(FactFailure):
        load_catalogue(tmp_path / 'absent.json')
