"""CJ_LIO_FIXED_PARTIAL_SAVE accounts: a new ordinal (v3) plan's repeated stop ID is repaired, not refused.

Hong Kong v3 plan3 2026-12-02: formal_needs_draft_rejected stage=schema field=items.id rule=duplicate new stop ID. The
dated first-draft repair of the copied `self` placeholder (#1327, #1383) excluded ordinal plans without a stated reason.
"""
import json

import pytest

from cj_draft.grouped_plan import expand
from cj_trip.domain import packed
from cj_trip.structured import FieldRejected
from grouped_draft_fixtures import reply
from test_grouped_plan import publisher


def build(value, *, repair, ordinal=True):
    host, capture = publisher(4, 'zh', ordinal=ordinal)
    host.repair_duplicate_ids = repair
    content, _, _ = host.build_plan(packed(value), capture)
    return json.loads(content)['items']


def test_off_an_ordinal_plan_with_a_repeated_stop_id_is_refused_as_before():
    value = reply(4, 'zh', ordinal=True)
    value['days'][1][1][0][0] = value['days'][0][1][0][0]
    with pytest.raises(FieldRejected, match='duplicate new stop ID'):
        build(value, repair=False)


def test_on_a_repeated_self_placeholder_in_an_ordinal_plan_is_repaired_like_the_dated_one():
    value = reply(4, 'zh', ordinal=True)
    for _, rows in value['days']:
        for row in rows:
            row[0] = 'self'
    items = build(value, repair=True)
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids)) == 9
    assert [item['text'] for item in items[1:]] == [row[1] for _, rows in value['days'] for row in rows]


def test_on_a_repeated_ordinary_stop_id_gets_a_deterministic_new_id():
    value = reply(4, 'zh', ordinal=True)
    original = value['days'][0][1][0][0]
    value['days'][1][1][0][0] = original
    value['days'][2][1][0][0] = original
    items = build(value, repair=True)
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids)) == 9
    assert original in ids and original + '-2' in ids and original + '-3' in ids
    assert [item['text'] for item in items[1:]] == [row[1] for _, rows in value['days'] for row in rows]   # nothing lost
    again = build(json.loads(json.dumps(value)), repair=True)
    assert [item['id'] for item in again] == ids                                                          # deterministic


def test_on_an_identical_repeated_row_is_the_same_stop_and_kept_once():
    value = reply(4, 'zh', ordinal=True)
    value['days'][0][1].append(list(value['days'][0][1][0]))       # the same id, name, clocks, day and party
    items = build(value, repair=True)
    assert len(items) == 9
    assert [item['id'] for item in items].count(value['days'][0][1][0][0]) == 1


def test_on_a_renamed_id_never_takes_an_id_the_model_used_later():
    value = reply(4, 'zh', ordinal=True)
    original = value['days'][0][1][0][0]
    value['days'][1][1][0][0] = original
    value['days'][2][1][0][0] = original + '-2'                      # the model itself uses the would-be new id later
    items = build(value, repair=True)
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids)) == 9


def test_on_a_retained_plan_or_a_participant_id_still_refuses():
    _, capture = publisher(4, 'zh', ordinal=True)
    delta = reply(4, 'zh', ordinal=True, delta=True)
    delta['days'][1][1][0][0] = delta['days'][0][1][0][0]
    with pytest.raises(FieldRejected, match='duplicate new stop ID'):
        expand(packed(delta), capture, retained=True, ordinal=True, repair_duplicates=True)
    value = reply(4, 'zh', ordinal=True, party=3)                   # rows apply to ['party']
    value['days'][0][1][0][0] = value['days'][0][1][1][0] = 'party'
    _, capture = publisher(4, 'zh', ordinal=True, party=3)
    with pytest.raises(FieldRejected, match='duplicate new stop ID'):
        expand(packed(value), capture, retained=False, ordinal=True, repair_duplicates=True)


def test_dated_plans_are_unchanged():
    value = reply(4, 'zh')
    value['days'][1][1][0][0] = value['days'][0][1][0][0]
    with pytest.raises(FieldRejected, match='duplicate new stop ID'):
        build(value, repair=False, ordinal=False)


def test_on_a_renamed_id_never_takes_a_participant_id_and_every_stop_has_one_subjects_entry():
    value = reply(4, 'zh', ordinal=True, party=3)                   # rows apply to ['party']
    value['days'][0][1][0][0] = 'party-1'
    value['days'][1][1][0][0] = 'party-1'
    host, capture = publisher(4, 'zh', ordinal=True, party=3)
    _, items, subjects = expand(packed(value), capture, retained=False, ordinal=True, repair_duplicates=True)
    ids = [item['id'] for item in items]
    assert len(ids) == len(set(ids)) == 8 and 'party-1-2' in ids
    assert set(subjects) == set(ids)                                # exactly one subjects entry per new stop
    value['days'][1][1][0][0] = 'party'                              # a stop named after a participant: refused
    value['days'][0][1][0][0] = 'party'
    with pytest.raises(FieldRejected, match='duplicate new stop ID'):
        expand(packed(value), capture, retained=False, ordinal=True, repair_duplicates=True)


def test_on_rows_with_the_same_id_and_text_but_another_time_are_both_kept():
    value = reply(4, 'zh', ordinal=True)
    row = list(value['days'][0][1][0])
    row[2], row[3] = '19:00', '20:00'                               # same id and name, another slot the same day
    value['days'][0][1].append(row)
    items = build(value, repair=True)
    assert len(items) == 10 and [item['text'] for item in items].count(row[1]) == 2


def test_on_a_copy_of_an_already_renamed_stop_is_kept_once():
    # Opus review of #2250 (P3-4): the third row copies the renamed second one exactly.
    value = reply(4, 'zh', ordinal=True)
    original = value['days'][0][1][0][0]
    second = list(value['days'][1][1][0])
    second[0] = original
    value['days'][1][1][0] = second
    value['days'][1][1].append(list(second))
    items = build(value, repair=True)
    assert len(items) == 9 and original + '-3' not in [item['id'] for item in items]


def test_on_a_dated_expand_with_the_repair_does_not_break_on_its_window():
    # Opus review of #2250 (P3-1): no name shadows the dated source window.
    value = reply(4, 'zh')
    value['days'][1][1][0][0] = value['days'][0][1][0][0]
    _, capture = publisher(4, 'zh')
    _, items, _ = expand(packed(value), capture, retained=False, ordinal=False, repair_duplicates=True)
    assert len({item['id'] for item in items}) == len(items) == 8
