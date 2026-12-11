"""#2644 P4-d: pure parts of the journey operation writes (no database)."""
from cj_trip.journey import JourneyConfirm, diff_line
from cj_trip.journey_ops import depends_on
from cj_trip.domain import Action, Proposal, packed
import json
from pathlib import Path

DOC = json.loads((Path(__file__).resolve().parents[3] / 'contracts/trip/structured-examples.4.json').read_bytes())[
    'cases']['matched']['content']


def test_depends_on_names_items_and_wishes_created_earlier():
    ops = [dict(op='add_item', day=1, text='a'), dict(op='set_time', item='new-1', start='10:00'),
           dict(op='wish_add', text='w'), dict(op='wish_to_day', wish='w-1', day=1), dict(op='remove_item', item='old')]
    diff = [dict(op=0, kind='add_item', item='new-1'), dict(op=1, kind='set_time', item='new-1'),
            dict(op=2, kind='wish_add', item='w-1'), dict(op=3, kind='wish_to_day', item='w-1'),
            dict(op=4, kind='remove_item', item='old')]
    assert depends_on(ops, diff) == [set(), {0}, set(), {2}, set()]


def test_diff_line_shows_marks():
    entry = dict(op=0, kind='remove_item', item='i', before=dict(day=1, name='故宫', time='09:00-12:00'), after=None,
                 marks=['user'])
    assert diff_line(entry) == '- 删除 第 1 天「故宫」（09:00-12:00）［旅客定的］'
    wish = dict(op=1, kind='wish_add', item='w-1', before=None, after=dict(wish='w-1', text='景山', day=None),
                marks=['tombstone'])
    assert diff_line(wish) == '- 想去：加「景山」［之前删掉过］'


def test_confirm_accepts_only_the_registered_basis_and_bytes():
    confirm = JourneyConfirm()
    content = packed(DOC)
    proposal = Proposal('jop-1', 'trip-j-x', 1, 'trip-ops-user.1', 2_000_000_000, content)
    action = Action('app-1', 'accept', 'jop-1', proposal.digest('s'), 'journey-ops')
    assert confirm('s', action, proposal) is False
    confirm.expect('s', 'jop-1', 'trip-ops-confirmed.1', content)
    assert confirm('s', action, proposal) is False                      # registered under another basis
    confirm.expect('s', 'jop-1', 'trip-ops-user.1', content)
    assert confirm('s', action, proposal) is True
    assert confirm('other', action, proposal) is False
    confirm.forget('s', 'jop-1')
    assert confirm('s', action, proposal) is False
