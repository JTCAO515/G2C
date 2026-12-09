"""Journey prompt rendering and the confirmation adapter (#2644 P4-c); database rules are in journey_pg.py."""
import json
from pathlib import Path

from cj_trip.domain import Action, Proposal, Trip, packed
from cj_trip.journey import (ADOPT_BASIS, Journey, JourneyConfirm, PendingProposal, Snapshot, Wish, handles,
                             packed_snapshot_key, render_for_prompt)

ROOT = Path(__file__).resolve().parents[3]
DOC = json.loads((ROOT / 'contracts/trip/structured-examples.4.json').read_bytes())['cases']['matched']['content']


def journey():
    return Journey('j-' + '1' * 32, 'active', 'auto', 'trip-j-' + '1' * 32, None, None, 't0', 't1',
                   None, None, None, None, None)


def snapshot(**kwargs):
    trip = Trip('trip-j-' + '1' * 32, 3, packed(DOC))
    values = dict(journey=journey(), trip=trip, document=DOC, origins={i['id']: 'lio' for i in DOC['items']},
                  wishes=(Wish('w-' + 'a' * 32, '颐和园', None, None, 'user', 't'),), proposals=())
    values.update(kwargs)
    return Snapshot(**values)


def test_handles_cover_items_and_wishes_per_day():
    names = handles(snapshot())
    assert set(names.values()) == {i['id'] for i in DOC['items']} | {'w-' + 'a' * 32}
    first_day = [i['id'] for i in DOC['items'] if i['schedule']['start']['day_index'] == 1]
    assert [names[f'd1.{k}'] for k in range(1, len(first_day) + 1)] == first_day
    assert names['w1'] == 'w-' + 'a' * 32


def test_prompt_text_is_stable_and_has_no_internal_ids():
    text = render_for_prompt(snapshot(), ('人数：未知',))
    assert text == render_for_prompt(snapshot(), ('人数：未知',))
    assert text.startswith('【本次行程】\n') and '第 3 版' in text and '人数：未知' in text and 'w1 颐和园' in text
    assert not any(i['id'] in text for i in DOC['items']) and 'j-' + '1' * 32 not in text
    user = render_for_prompt(snapshot(origins={i['id']: 'user' for i in DOC['items']}))
    assert '旅客定的' in user and '旅客定的' not in text


def test_prompt_text_without_trip_or_journey_and_with_pending_proposals():
    empty = render_for_prompt(snapshot(trip=None, document=None, origins={}, wishes=()))
    assert '行程：还没有。' in empty
    assert '还没有进行中的出行' in render_for_prompt(None)
    pending = render_for_prompt(snapshot(proposals=(PendingProposal('p-' + 'b' * 32, 3, [], [], 't'),)))
    assert '确认前行程没有变' in pending
    assert packed_snapshot_key(snapshot()) != packed_snapshot_key(snapshot(wishes=()))


def test_confirm_adapter_accepts_only_a_registered_copy_and_delegates_the_rest():
    calls = []
    confirm = JourneyConfirm(lambda scope, action, proposal: calls.append(proposal.basis_version) or True)
    content = packed(DOC)
    copy = Proposal('adopt-x', 'trip-j-x', 0, ADOPT_BASIS, 10 ** 10, content)
    accept = Action('adopt-x', 'accept', 'adopt-x', '0' * 64, 'journey-adopt')
    assert confirm('t-scope', accept, copy) is False
    confirm.expect_copy('t-scope', 'adopt-x', content)
    assert confirm('other-scope', accept, copy) is False
    assert confirm('t-scope', Action('adopt-x', 'reject', 'adopt-x', '0' * 64, 'r'), copy) is False
    assert confirm('t-scope', accept, copy) is True
    confirm.forget('t-scope', 'adopt-x')
    assert confirm('t-scope', accept, copy) is False
    for basis in ('trip-ops-user.1', 'trip-ops-confirmed.1'):
        assert confirm('t-scope', accept, Proposal('p', 't', 0, basis, 10 ** 10, content)) is False
    assert confirm('t-scope', accept, Proposal('p', 't', 0, 'needs-manual.2', 10 ** 10, content)) is True
    assert calls == ['needs-manual.2']
    assert JourneyConfirm()('t-scope', accept, Proposal('p', 't', 0, 'needs-manual.2', 10 ** 10, content)) is False
