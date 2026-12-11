"""#3089 step 1 (coordinator 1274): a message only #3079's patterns lead on. Every program still answers it, the reviewed
lines are the first text, and no memory suggestion is extracted; with CJ_LIO_SAFETY_FIRST on, or the new chain on for the
account. With both off, nothing changes. A message the rules before #3079 lead on is still the #3078 one."""
import pytest

from cj_api import lio_harness_host as host
from cj_api.lio_safety_gate import lead as reviewed, notice

from test_worker_memory_commands import Extraction
from test_worker_safety_first import (ANSWER, CRISIS, FIRST, Edit, Exit, OldPlanning, assert_led, clean_switches,  # noqa: F401
                                      dispatch, run)

NOTICED = {'zh': '爬长城 我快不行了 腿好酸 帮我把下午的行程取消',
           'en': 'my drone fell into the lake, add a shop stop to my trip'}


def opening(locale):
    text = NOTICED[locale]
    old, found = notice(text)
    assert not old and found, text
    return reviewed(found, text, locale)


def off_for_the_account():
    return host.HarnessDispatch(OldPlanning(), 'database', enabled=lambda scope: False, state=object())


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_both_off_nothing_changes(locale):
    extraction = Extraction()
    status, text, _, _ = run(NOTICED[locale], {}, locale=locale, memory=True, extraction=extraction,
                             planning=off_for_the_account())
    assert status == 'completed' and text == 'PLANNED'
    status, text, _, _ = run(NOTICED[locale], {}, locale=locale, memory=True, extraction=extraction)
    assert text == ANSWER and extraction.calls


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_switch_on_chain_off_the_programs_answer_after_the_lines(locale):
    first = opening(locale) + '\n\n'
    # The old planning program still takes it.
    old = OldPlanning()
    harness = host.HarnessDispatch(old, 'database', enabled=lambda scope: False, state=object())
    status, text, _, _ = run(NOTICED[locale], FIRST, locale=locale, planning=harness)
    assert status == 'completed' and text == first + 'PLANNED' and old.executed == [NOTICED[locale]]
    # A trip edit in the text still runs.
    edit = Edit()
    status, text, _, _ = run(NOTICED[locale], FIRST, locale=locale, lio_edit=edit, budget_exit=Exit())
    assert text == first + 'EDITED' and edit.executed == [NOTICED[locale]]
    # The ordinary answer follows the lines; no memory suggestion.
    extraction = Extraction()
    status, text, tools, _ = run(NOTICED[locale], FIRST, locale=locale, memory=True, extraction=extraction)
    assert text == first + ANSWER and tools.inputs is not None and extraction.calls == []


@pytest.mark.parametrize('switch', [{}, FIRST])
@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_chain_on_its_decline_and_its_answer_come_after_the_lines(locale, switch):
    first = opening(locale) + '\n\n'
    old = OldPlanning()
    status, text, _, _ = run(NOTICED[locale], switch, locale=locale, planning=dispatch(old, lambda run, text, original: None))
    assert status == 'completed' and text == first + 'PLANNED' and old.executed == [NOTICED[locale]]

    def answers(run, text, original):
        run.event('text_delta', 'NEW CHAIN')
        run.event('completed')
        return 'answered'
    extraction = Extraction()
    status, text, _, _ = run(NOTICED[locale], switch, locale=locale, planning=dispatch(OldPlanning(), answers),
                             memory=True, extraction=extraction)
    assert text == first + 'NEW CHAIN' and text.count(opening(locale)) == 1 and extraction.calls == []


@pytest.mark.parametrize('locale', ['zh', 'en'])
def test_what_the_old_rules_lead_on_is_still_the_safety_first_turn(locale):
    """The rules before #3079 lead on a crisis: #3078 as before, no program answers and the crisis line leads."""
    old, edit = OldPlanning(), Edit()
    status, text, _, _ = run(CRISIS[locale][0], FIRST, locale=locale, lio_edit=edit, budget_exit=Exit(),
                             planning=dispatch(old, lambda run, text, original: None))
    assert_led(text, locale)
    assert old.executed == [] and edit.executed == []


# --- review 7 (comment 7611890147) ----------------------------------------------------------------------------------

@pytest.mark.parametrize('streamed', ['', 'PART'])
def test_a_complete_unsettled_answer_is_shown_after_the_noticed_lines(streamed):
    """B2: the worker wrote the reviewed lines first; the settled answer is compared with them in front."""
    import os
    from unittest.mock import patch
    from cj_message.lio_context import UNSETTLED_VISIBLE_ANSWER, LioOriginal
    from cj_run.core import Service
    from cj_run.fixture import MemoryRepository
    from cj_agent.worker import RunWorker
    from test_worker_cancel import Drafts
    from test_worker_safety_first import BINDING, Messages, Unsettled
    from test_worker_safety_lines import Planning
    for switch, want in (({}, ANSWER), (FIRST, opening('zh') + '\n\n' + ANSWER)):
        runs = Service(MemoryRepository(), lambda _: True)
        tools = Unsettled(streamed and ANSWER[:2], ANSWER)
        worker = RunWorker(scope='scope', messages=Messages(NOTICED['zh']), runs=runs, provider=None, tools=tools,
                           drafts=Drafts(), lio_original=lambda binding: LioOriginal('zh', None), lio_planning=Planning(()))
        with patch.dict(os.environ, switch):
            worker.process()
        state = runs.snapshot(BINDING)
        assert state.status == 'unknown' and state.text == want, switch
        assert UNSETTLED_VISIBLE_ANSWER in state.effects


@pytest.mark.parametrize('switch', [{}, FIRST])
def test_no_may_lio_remember_marker_under_the_noticed_lines(switch):
    """Review 7, N: as under #3078's lead, a turn the reviewed lines lead asks nothing about memory; off, as before."""
    import os
    from unittest.mock import patch
    from test_worker_followups import PromptMemory, _prompt_run
    memory = PromptMemory('lio_memory_prompt:consent')
    with patch.dict(os.environ, switch):
        state = _prompt_run(memory, question=NOTICED['zh'])
    assert ('lio_memory_prompt:consent' in state.effects) == (not switch)
    assert state.text.startswith(opening('zh')) == bool(switch)
