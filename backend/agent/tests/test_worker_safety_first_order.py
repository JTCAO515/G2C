"""#3076: inspect the committed RUN when the ordinary answer is requested, before it can stream."""
from unittest.mock import Mock, patch

import pytest

from cj_api.lio_harness_host import HarnessDispatch
from test_worker_memory_commands import Extraction
from test_worker_memory_guard import Recording
from test_worker_safety_first import (BINDING, CRISIS, FIRST, MEMORY, Edit, Exit, OldPlanning, assert_led,
                                      clean_switches, lead, run)  # noqa: F401


class ObserveAnswer(Recording):
    def __init__(self):
        super().__init__()
        self.openings = []

    def answer(self, worker, binding, inputs, **kwargs):
        state = worker.runs.snapshot(binding)
        self.openings.append([event.value for event in state.events if event.kind == 'text_delta'])
        return super().answer(worker, binding, inputs, **kwargs)


@pytest.mark.parametrize('locale', ['zh', 'en'])
@pytest.mark.parametrize('route', ['scoped', 'text', 'memory', 'no-profile', 'before-start-error', 'disabled', 'ordinary'])
def test_reviewed_lead_committed_before_answer_without_saving(locale, route):
    options = {}
    fallback = route in ('no-profile', 'before-start-error', 'disabled')
    edit, clock, old = Edit(), Exit(), OldPlanning()
    if route == 'scoped':
        options = dict(lio=False, edit_publisher=object(), fields={'modification_intent': 'propose_scoped_edit'})
    elif route == 'text':
        options = dict(lio_edit=edit, budget_exit=clock)
    elif fallback:
        enabled = Mock(return_value=route != 'disabled')
        harness = HarnessDispatch(old, 'database', enabled=enabled, state=object())
        harness._profile = Mock(return_value=None, side_effect=LookupError if route == 'before-start-error' else None)
        options = dict(planning=harness)

    questions = CRISIS[locale]
    if route == 'ordinary':
        questions = ('我真的不想活了', '活着没意思') if locale == 'zh' else ("I don't want to live anymore", 'I want to kill myself')
    env = dict(FIRST, **MEMORY) if route == 'memory' else FIRST
    with patch('cj_api.lio_memory_command_run.respond') as command, patch('cj_agent.scoped_edit.execute') as scoped:
        for question in questions:
            tools, extraction = ObserveAnswer(), Extraction()
            status, text, _, worker = run(question, env, locale=locale, memory=True, extraction=extraction,
                                         tools=tools, **options)
            assert tools.openings == [[lead(locale)]], question
            assert status == 'completed'
            assert_led(text, locale)
            state = worker.runs.snapshot(BINDING)
            assert not state.trip_proposal_published and state.scoped_result is None
            assert not extraction.calls and not extraction.events
        command.assert_not_called()
        scoped.assert_not_called()
    assert not edit.executed and not clock.prepared and not old.executed
    if fallback:
        assert enabled.call_count == len(questions)
        assert harness._profile.call_count == (0 if route == 'disabled' else len(questions))
