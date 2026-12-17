"""#2850: recorded getFlightStatus replies replayed offline through the FLIGHTS.1 projection.

`raw.json` holds four supplier replies recorded on 2026-12-16 (UTC), with `linkUrl` removed. `flights1.json` is what
the relay forwards for them; the App's replay tests (`LioFlightRecordedReplayTests`) read the same file.
"""
import json
from pathlib import Path

import pytest

from cj_api.variflight_tools import _project


FIXTURES = Path(__file__).parent / 'fixtures' / 'variflight-2850'
RECORDS = {r['flight']: r for r in json.loads((FIXTURES / 'raw.json').read_text('utf8'))['records']}
FORWARDED = json.loads((FIXTURES / 'flights1.json').read_text('utf8'))


def test_every_recorded_flight_has_its_forwarded_reply():
    assert set(RECORDS) == set(FORWARDED) == {'CA1501', 'MU5103', 'CA1831', 'CA9998'}


@pytest.mark.parametrize('flight', sorted(RECORDS))
def test_recorded_reply_projects_to_the_forwarded_reply(flight):
    record = RECORDS[flight]
    assert _project(record['result'], record['date'], 'offline-provider-key') == FORWARDED[flight]


@pytest.mark.parametrize('flight,status', [('CA1501', '到达'), ('MU5103', '到达'), ('CA1831', '提前取消')])
def test_the_supplier_status_words_are_forwarded_as_written(flight, status):
    item, = FORWARDED[flight]['items']
    assert (item['flight_number'], item['status']) == (flight, status)


def test_a_flight_the_supplier_does_not_know_is_an_empty_reply():
    assert FORWARDED['CA9998']['items'] == []


def test_no_supplier_link_or_link_token_is_stored_or_forwarded():
    text = json.dumps([RECORDS, FORWARDED], ensure_ascii=False)
    for marker in ('linkUrl', 'token=', 'acToken', 'http'):
        assert marker not in text
