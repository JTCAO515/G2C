"""#2614: a RUN ending as context_invalid leaves one LIO_CONTEXT_INVALID line with class names and code-literal
digests only; the outcome itself is unchanged."""
import logging

import pytest

from cj_agent.worker import RunWorker
from cj_agent.run_unknown import site_of
from cj_memory.domain import InvalidInput
from cj_memory.runtime import RuntimeDenied
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages, TICKETS
from test_worker_memory_guard import Recording

SECRET = '我喜欢的私人偏好原文'


class FailingMemory:
    def __init__(self, error):
        self.error = error

    def capture(self, binding):
        raise self.error


def denied_by(inner):
    try:
        try:
            raise inner
        except InvalidInput as error:
            raise RuntimeDenied('memory capture unavailable') from error
    except RuntimeDenied as error:
        return error


class DeniedAnswer(Recording):
    def answer(self, worker, binding, inputs, **kwargs):
        raise RuntimeDenied('memory context changed')
        yield


def run(memory, caplog, tools=None):
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('Hello?', TICKETS), runs=runs, provider=None,
                       tools=Recording() if tools is None else tools,
                       drafts=Drafts(), memory=memory, lio_original=lambda binding: LioOriginal('en', None))
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        outcome, = worker.process()
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_CONTEXT_INVALID ')]
    return outcome, state, lines


def test_memory_capture_denial_is_logged_with_classes_and_digests_only(caplog):
    error = denied_by(InvalidInput('consumer must return bounded materialized bytes ' + SECRET))
    outcome, state, lines = run(FailingMemory(error), caplog)
    assert outcome.status == 'context_invalid' and state.status == 'context_invalid'
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith('LIO_CONTEXT_INVALID run_id=r error=RuntimeDenied ')
    assert f' site={site_of("memory capture unavailable")} ' in line
    assert ' cause=InvalidInput ' in line
    assert f' cause_site={site_of("consumer must return bounded materialized bytes " + SECRET)} ' in line
    assert ' phase=- ' in line                      # before the first phase of _execute: Memory capture
    assert line.rsplit(' line=', 1)[1].isdigit()
    assert SECRET not in '\n'.join(caplog.messages) and 'bounded' not in line


def test_a_denial_without_cause_logs_dashes(caplog):
    outcome, state, lines = run(FailingMemory(RuntimeDenied('memory identity changed')), caplog)
    assert outcome.status == 'context_invalid'
    assert len(lines) == 1 and ' cause=- cause_site=- ' in lines[0]


def test_a_logging_failure_never_changes_the_outcome(caplog, monkeypatch):
    import cj_agent.run_unknown as unknown
    monkeypatch.setattr(unknown, 'site_of', lambda message: (_ for _ in ()).throw(RuntimeError('boom')))
    outcome, state, lines = run(FailingMemory(RuntimeDenied('memory identity changed')), caplog)
    assert outcome.status == 'context_invalid' and lines == []


def test_a_cause_from_outside_cj_gets_no_site(caplog):
    try:
        try:
            int(SECRET)
        except ValueError as inner:
            raise RuntimeDenied('memory capture unavailable') from inner
    except RuntimeDenied as error:
        denied = error
    outcome, state, lines = run(FailingMemory(denied), caplog)
    assert outcome.status == 'context_invalid'
    assert len(lines) == 1 and ' cause=ValueError cause_site=- ' in lines[0]
    assert SECRET not in '\n'.join(caplog.messages)


def test_a_denial_inside_execute_logs_its_phase(caplog):
    outcome, state, lines = run(None, caplog, DeniedAnswer())
    assert outcome.status == 'context_invalid'
    assert len(lines) == 1, lines
    assert f' site={site_of("memory context changed")} cause=- cause_site=- phase=answer_stream line=' in lines[0]
