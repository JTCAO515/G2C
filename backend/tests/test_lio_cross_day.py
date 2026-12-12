"""#2645: measure input visibility, never grade a canned reply as recall.

Reuse only optimize/validate scripts. The gaps probe moves gp-02's recap to a later
day and pads day one with neutral turns. The traveler probes keep their original
session dates and wording. A quote is not evidence of a saved preference.
"""
from datetime import datetime, timedelta

import pytest

from cj_api.lio_harness import TurnRequest, handle_turn
from cj_api.lio_harness.history import CHINA
from cj_api.lio_harness.testing import ports
from cj_api.lio_state import HarnessState
from cj_api.tests.test_lio_state import FakeDatabase, Row
from eval.multiturn.cases import load, select


def dialogue(source, name):
    case, = select(load([source]), splits=['optimize', 'validate'], ids=[name])
    return case


def replay(case, previous, question, day, *, fenced=()):
    start = datetime.fromisoformat(case['simulated_start']).replace(hour=10, tzinfo=CHINA)
    rows = [Row(f'm{i}', start + timedelta(minutes=i), text) for i, text in enumerate(previous)]
    now = start + timedelta(days=day, minutes=len(rows))
    mid = f'm{len(rows)}'
    rows.append(Row(mid, now, question['user'], status='running', reply=None))
    request = TurnRequest('run-' + mid, 'scope-a', mid, question['user'], question['locale'], now.date())
    snapshot = HarnessState(FakeDatabase(rows, fenced=fenced)).load(request)
    host = ports(['Let me check.'], state=snapshot)
    result = handle_turn(request, host)
    return result, host.model.requests, snapshot


def test_same_stretch_recap_keeps_the_whole_original():
    case = dialogue('gaps', 'gp-02')
    first, recap = case['sessions'][0]['turns']
    _, calls, _ = replay(case, [first['user']], recap, 0)
    call, = calls
    assert call.messages[0] == {'role': 'user', 'content': first['user']}


@pytest.mark.parametrize('length,day,partial', [
    (1, 3, True), (5, 3, True), (6, 3, False), (40, 3, False), (41, 3, False),
    (1, 13, True), (1, 14, False),
])
def test_day_one_recap_at_the_model_port(length, day, partial):
    case = dialogue('gaps', 'gp-02')
    first, recap = case['sessions'][0]['turns']
    previous = [first['user']] + [f'Neutral turn {i}.' for i in range(1, length)]
    result, calls, _ = replay(case, previous, recap, day)
    call, = calls
    assert result.trace['stretch']['turns'] == 0
    assert call.messages[-2] == {'role': 'user', 'content': recap['user']}
    assert 'Earlier conversations, by day' in call.messages[0]['content']
    # Even one day-one turn can lose the arrival weekday at the 80-character
    # quote limit. Check the facts separately so a partial quote is not a pass.
    text = '\n'.join(message['content'] for message in call.messages)
    assert 'Friday' in first['user']
    assert first['user'] not in text
    assert 'Friday' not in text
    for fact in ('sister', 'vegetarian', 'Chengdu'):
        assert (fact in text) is partial
    if length > 1:
        assert previous[-1] in call.messages[0]['content']


@pytest.mark.parametrize('name,phrase', [
    ('ft-01', 'morning trains'), ('ft-02', 'slow travel pace'), ('ft-03', '喜欢艺术'),
])
def test_first_followup_in_the_original_traveler_script(name, phrase):
    case = dialogue('five_travelers', name)
    first, second = case['sessions'][:2]
    previous = [turn['user'] for turn in first['turns']]
    question = second['turns'][0]
    result, calls, snapshot = replay(case, previous, question, second['simulated_day'])
    assert case['simulated_start'] in snapshot.earlier
    assert phrase in snapshot.earlier
    assert result.trace['stretch']['turns'] == 0
    # Also check the actual input when the new chain takes the turn. Legacy
    # routing is reported separately and is not evidence of delivery.
    if name == 'ft-01':
        assert result.handled
    if result.handled:
        call, = calls
        assert case['simulated_start'] in call.messages[0]['content']
        assert phrase in call.messages[0]['content']
    else:
        assert result.reason == 'legacy_intent'
        assert not calls
    print(name, len(previous), second['simulated_day'], result.trace['outcome'], len(calls))


def test_fenced_first_day_does_not_reach_the_recap():
    case = dialogue('gaps', 'gp-02')
    first, recap = case['sessions'][0]['turns']
    _, calls, _ = replay(case, [first['user'], 'Unrelated text.'], recap, 3, fenced=('m0',))
    call, = calls
    text = '\n'.join(message['content'] for message in call.messages)
    assert 'vegetarian' not in text and 'Chengdu' not in text
    assert 'Unrelated text.' in text
