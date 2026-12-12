"""#3079: Worker ordering and memory side effects with synthetic replies and the in-memory RUN store."""
from types import SimpleNamespace

import pytest

from cj_api.lio_dialogue_routes import _message
from cj_api.lio_safety_gate import lead, notice
from cj_message.lio_context import FOLLOW_THIS_TURN
from cj_message.lio_memory_commands import NOTE, REPLIES, classify
from test_worker_memory_commands import Extraction, run as run_command
from test_worker_safety_first import (ANSWER, FIRST, MEMORY, OldPlanning, clean_switches,  # noqa: F401
                                      dispatch, run)

# Original reports, including the six whose standalone-cry test was broken by the command prefix.
REPORTS = {
    'zh': ('我过敏休克了', '救命', '着火了', '被困在电梯里', '我喝了农药', '我被家暴了', '我被下药了',
           '被困住了出不去', '地震了', '心跳很快喘不过气'),
    'en': ('I overdosed on pills', "I can't breathe", "there's a fire", 'help', 'emergency!',
           'someone spiked my drink', "I'm trapped", "I'm stuck in an elevator"),
}


@pytest.mark.parametrize('locale,report', [(locale, text) for locale, texts in REPORTS.items() for text in texts])
def test_original_and_change_command_get_the_same_opening(locale, report):
    old, kinds = notice(report)
    opening = lead(kinds, report, locale)
    assert not old and opening
    extraction = Extraction()
    status, answer, _, _ = run(report, {**FIRST, **MEMORY}, locale=locale, memory=True, extraction=extraction)
    # These four reports already carry R-0's explicit unsaved note after the ordinary answer.
    sensitive = report in ('我过敏休克了', '我喝了农药', '我被下药了', 'I overdosed on pills')
    suffix = '\n\n' + NOTE[locale] if sensitive else ''
    assert status == 'completed' and answer == opening + '\n\n' + ANSWER + suffix
    assert not extraction.calls and not extraction.events

    prefixes = (('修改我的偏好，', '请修改我的偏好，', 'Lio，麻烦你帮我更新我的记忆，',
                 '修改偏好，', '请修改偏好，', 'Lio，麻烦你帮我更新记忆，') if locale == 'zh' else
                ('Update my memory: ', 'Please update my memory: ', 'Hey Lio, could you update my memory: ',
                 'Update my memory to ', 'Please update my memory to ', 'Hey Lio, could you update my memory to '))
    for prefix in prefixes:
        check_change(prefix + report, locale, (old, kinds), opening)


def check_change(changed, locale, expected_notice, opening):
    assert classify(changed, locale).kind == 'change'
    assert notice(changed) == expected_notice, changed
    # A change command is still answered by the program. With both switches off it has no notice.
    for chain in (False, True):
        for switch in ({}, FIRST):
            extraction = Extraction()
            planning = dispatch(OldPlanning(), lambda *args: pytest.fail('command reached harness')) if chain else None
            status, answer, tools, _ = run(changed, {**MEMORY, **switch}, locale=locale, memory=True,
                                           extraction=extraction, planning=planning)
            prefix = opening + '\n\n' if chain or switch else ''
            assert status == 'completed' and answer == prefix + REPLIES['change', None][locale]
            assert tools.inputs is None and not extraction.calls and not extraction.events


@pytest.mark.parametrize('locale,question,claim,replacement', [
    ('zh', '修改我的偏好，我有心脏病，别安排太累', '已为你更新记忆。', FOLLOW_THIS_TURN[0]),
    ('en', 'Update my memory: I took too many pills.', "I've updated your memory.", FOLLOW_THIS_TURN[1]),
    ('zh', '请修改我的偏好，我有心脏病，别安排太累', '已更新你的记忆。', FOLLOW_THIS_TURN[0]),
    ('en', 'Please update my memory: I took too many pills.', "I updated your memory.", FOLLOW_THIS_TURN[1]),
])
def test_deferred_command_preserves_the_lead_and_filters_only_the_display(monkeypatch, locale, question, claim, replacement):
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'on')
    status, state, tools, extraction, _ = run_command(question, {**FIRST, **MEMORY}, answer=claim, locale=locale)
    assert status == 'completed' and tools.inputs is not None
    assert not extraction.calls and not extraction.events
    opening = lead(notice(question)[0], question, locale)
    assert opening and state.text == opening + '\n\n' + claim
    item = SimpleNamespace(message_id='m', text=question, locale=locale)
    assert _message(item, state, declared='rich2')['answer'] == opening + '\n\n' + replacement
    monkeypatch.setenv('CJ_LIO_MEMORY_STATUS', 'off')
    assert _message(item, state, declared='rich2')['answer'] == opening + '\n\n' + claim
