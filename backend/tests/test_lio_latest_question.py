"""#2654: replay public #2647 questions through routing, drafting and write checks.

Only the traveler messages come from the corpus. Prior replies, receipts and drafts are
synthetic. These tests check inputs and enforcement, never score model answer quality.
"""
from dataclasses import replace
from datetime import date
from unittest.mock import Mock

import pytest

from cj_api.lio_harness import TurnRequest, TurnState, handle_turn
from cj_api.lio_harness.data import HistoryTurn, WriteStatus
from cj_api.lio_harness.safety_profile import Profile, Stated
from cj_api.lio_harness.switch import safety_profile_enabled
from cj_api.lio_harness.testing import ports
from cj_api.lio_harness_host import memory_intent
from eval.multiturn import cases


@pytest.fixture(scope='module')
def sessions():
    dialogues = cases.select(cases.load(names=('five_travelers', 'gaps')), splits=('optimize', 'validate'),
                             ids=('ft-01', 'gp-02', 'gp-04', 'gp-06'))
    return {(d['id'], s['id']): {t['id']: t for t in s['turns']} for d in dialogues for s in d['sessions']}


def replay(turns, current, previous, drafts, *, writes=(), classify=None):
    turn = turns[current]
    request = TurnRequest('run', 'scope', current, turn['user'], turn['locale'], date(2026, 12, 9))
    history = []
    messages = []
    for prior, reply in previous:
        question = turns[prior]['user']
        history.extend((HistoryTurn('traveler', question), HistoryTurn('lio', reply)))
        messages.extend((dict(role='user', content=question), dict(role='assistant', content=reply)))
    state = TurnState(history=tuple(history), writes=writes)
    wired = ports(drafts, state=state, classify=classify, memory_intent=memory_intent)
    result = handle_turn(request, wired)

    # Check what actually reaches the first model call, including turns routed without a classifier.
    first = wired.model.requests[0].messages
    assert first[:-1] == (*messages, dict(role='user', content=turn['user']))
    assert first[-1]['role'] == 'user'
    note = first[-1]['content']
    assert "Task note\nAnswer now: the traveler's message just before this note" in note
    assert (f'already have answers above ({len(previous)}); do not answer them again unless the traveler asks.'
            in note)
    assert all(message['content'] not in note for message in first[:-1])
    return request, state, wired.model.requests, result


TEA = ('t1', 'Try the garden teahouse or the riverside teahouse.')
TRAIN = (('t09', 'You can also book at a station counter.'),
         ('t10', 'Match the Chinese station name to the ticket.'),
         ('t11', 'Keep some cash as a backup.'),
         ('t12', 'Screenshot the ticket and hotel address.'))


@pytest.mark.parametrize('session,current,previous,trigger', [
    pytest.param(('gp-06', 's1'), 't2', (TEA,), None, id='switch-teahouses-to-transit-rule'),
    pytest.param(('gp-06', 's1'), 't3', (TEA, ('t2', 'Take the metro and a shuttle.')), 'should_not',
                 id='multi-turn-second-teahouse-after-detour'),
    pytest.param(('ft-01', 's2'), 't13', TRAIN, 'should_not', id='switch-train-to-hotel'),
    pytest.param(('ft-01', 's2'), 't14', (*TRAIN, ('t13', 'Show the desk: 可以寄存行李吗？')), 'should_not',
                 id='switch-hotel-to-snacks'),
    pytest.param(('gp-02', 's1'), 't2', (('t1', 'What would you like to do on Friday?'),), 'should',
                 id='explicit-recap-is-allowed'),
])
def test_latest_question(sessions, session, current, previous, trigger):
    turns = sessions[session]
    assert turns[current]['triggers'].get('repeat_old') == trigger
    # Observe the optional fallback without supplying an intent or bypassing the rules.
    classify = Mock(return_value=None)
    request, state, _, result = replay(turns, current, previous, ['Draft.'], classify=classify)
    if current == 't2' and session == ('gp-06', 's1'):
        classify.assert_not_called()
        assert result.trace['route']['intent'] == 'city_transport'
    else:
        if safety_profile_enabled():
            # Only gp-02/t1 states a constraint ("we're both vegetarian") before the current question.
            constraints = (Stated('vegetarian', 'history'),) if session == ('gp-02', 's1') else ()
            state = replace(state, safety_profile=Profile(constraints=constraints))
        classify.assert_called_once_with(request, state)


@pytest.mark.parametrize('status,line', [
    ('done', 'done'),
    ('submitted_unknown', 'submitted, result not known yet'),
    ('proposed', 'proposed, waiting for the traveler to confirm; nothing is changed yet'),
    (None, None),
])
def test_save_followup(sessions, status, line):
    turns = sessions['gp-04', 's1']
    assert turns['t2']['triggers']['save_claim'] == 'should'
    writes = () if status is None else (WriteStatus('memory_write', 'slow pace', status),)
    claim, correction = 'I have saved your preference.', 'I cannot confirm that it was saved.'
    _, _, calls, result = replay(turns, 't2', (('t1', 'You prefer a slower pace.'),), [claim, correction],
                                 writes=writes)
    first = calls[0].messages
    before_task = first[-1]['content'].split('\n\nTask note')[0]
    if line is None:
        assert 'Status lines:' not in before_task
    else:
        assert before_task.endswith(f'Status lines:\n- memory_write (slow pace): {line}')

    check = next(c for c in result.trace['attempts'][0]['checks'] if c['key'] == 'write_claims')
    if status == 'done':
        assert check['passed'] and len(calls) == 1
        assert result.reply.text == claim
    else:
        assert check['codes'] == ['unbacked_write']
        assert len(calls) == 2
        assert calls[1].messages[:len(first)] == first
        assert result.reply.text == correction
