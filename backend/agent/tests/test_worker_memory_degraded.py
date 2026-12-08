"""#2614: unreadable stored Memory (RuntimeUnusable) lets the RUN answer without Memory; plain denials do not."""
import logging

from cj_agent.worker import RunWorker
from cj_memory.domain import InvalidInput
from cj_memory.runtime import RuntimeDenied, RuntimeUnusable
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages, TICKETS
from test_worker_memory_guard import Recording


class FailingMemory:
    def __init__(self, error):
        self.error, self.calls = error, 0

    def capture(self, binding):
        self.calls += 1
        raise self.error


def unusable():
    try:
        try:
            raise InvalidInput('invalid JSON')
        except InvalidInput as error:
            raise RuntimeUnusable('memory capture unusable') from error
    except RuntimeUnusable as error:
        return error


def run(memory, caplog):
    runs = Service(MemoryRepository(), lambda _: True)
    tools = Recording()
    worker = RunWorker(scope='scope', messages=Messages('Hello?', TICKETS), runs=runs, provider=None, tools=tools,
                       drafts=Drafts(), memory=memory, lio_original=lambda binding: LioOriginal('en', None))
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        outcome, = worker.process()
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    return outcome, state, worker, tools, caplog.messages


def test_unusable_memory_answers_without_memory(caplog):
    memory = FailingMemory(unusable())
    outcome, state, worker, tools, messages = run(memory, caplog)
    assert memory.calls == 1
    assert outcome.status == 'completed' and state.status == 'completed' and state.text
    assert worker.memory_run is None and worker.memory_given is None
    assert 'Memory' not in str(tools.inputs)
    assert [m for m in messages if m.startswith('LIO_MEMORY_DEGRADED ')] == [
        'LIO_MEMORY_DEGRADED run_id=r reason=unusable cause=InvalidInput']
    assert not [m for m in messages if m.startswith('LIO_CONTEXT_INVALID ')]


def test_a_plain_denial_still_ends_as_context_invalid(caplog):
    outcome, state, worker, tools, messages = run(FailingMemory(RuntimeDenied('memory identity changed')), caplog)
    assert outcome.status == 'context_invalid' and state.status == 'context_invalid'
    assert not [m for m in messages if m.startswith('LIO_MEMORY_DEGRADED ')]
