"""Journey prompt rendering and the confirmation adapter (#2644 P4-c); database rules are in journey_pg.py."""
import json
from pathlib import Path

from cj_trip.domain import Action, Proposal, Trip, packed
from cj_trip.journey import (ADOPT_BASIS, Journey, JourneyConfirm, PendingProposal, Snapshot, Wish, handles,
                             packed_snapshot_key, prompt_lines)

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


def test_prompt_lines_are_stable_and_have_no_internal_ids():
    saved, preview = prompt_lines(snapshot(), ('人数：未知',))
    assert (saved, preview) == prompt_lines(snapshot(), ('人数：未知',)) and preview == ()
    text = '\n'.join(saved)
    assert '第 3 版' in text and '人数：未知' in text and 'w1 颐和园' in text
    assert not any(i['id'] in text for i in DOC['items']) and 'j-' + '1' * 32 not in text
    assert not any('已保存' in line or '本次行程' in line for line in saved)   # titles are the caller's
    user = '\n'.join(prompt_lines(snapshot(origins={i['id']: 'user' for i in DOC['items']}))[0])
    assert '旅客定的' in user and '旅客定的' not in text


def test_prompt_lines_without_trip_or_journey_and_with_pending_proposals():
    saved, _ = prompt_lines(snapshot(trip=None, document=None, origins={}, wishes=()))
    assert saved == ('行程：还没有。',)
    assert prompt_lines(None) == (('还没有进行中的出行。',), ())
    diff = [dict(op=0, kind='move_item', item='x', before=dict(day=1, time='09:00-13:00', name='慕田峪长城'),
                 after=dict(day=3, time=None, name='慕田峪长城'), time_cleared=True),
            dict(op=1, kind='add_day', day=4, before=None, after=None)]
    saved2, preview = prompt_lines(snapshot(proposals=(PendingProposal('p-' + 'b' * 32, 3, [], diff, 't'),)))
    assert saved2 == prompt_lines(snapshot())[0]
    assert preview == ('修改建议 1（基于第 3 版，等旅客确认）：',
                       '- 第 1 天「慕田峪长城」（09:00-13:00） → 第 3 天「慕田峪长城」（时间待定）',
                       '- 加一天：第 4 天')
    assert 'x' not in ''.join(preview)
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


def test_confirm_adapter_forwards_the_final_recheck_for_other_bases():
    seen = []

    class Signer:
        def __call__(self, scope, action, proposal):
            return True

        def check_before_commit(self, scope, action, proposal, now):
            seen.append(proposal.basis_version)

    confirm = JourneyConfirm(Signer())
    accept = Action('a', 'accept', 'p', '0' * 64, 'r')
    confirm.check_before_commit('t-scope', accept, Proposal('p', 't', 0, 'needs-manual.2', 10 ** 10, packed(DOC)), 1)
    confirm.check_before_commit('t-scope', accept, Proposal('p', 't', 0, ADOPT_BASIS, 10 ** 10, packed(DOC)), 1)
    JourneyConfirm().check_before_commit('t-scope', accept, Proposal('p', 't', 0, 'needs-manual.2', 10 ** 10, packed(DOC)), 1)
    assert seen == ['needs-manual.2']
