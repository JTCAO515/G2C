"""#2807: a RUN that ends failed or unknown on a path that wrote no other line leaves one LIO_RUN_STOPPED line with
class names and code-literal digests only; the outcome itself is unchanged. Not behind a switch."""
import logging

import pytest

from cj_agent.provider import ProviderFailed
from cj_agent.run_unknown import site_of
from cj_agent.worker import RunWorker
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from cj_usage.metered_exit import BudgetExceeded, BudgetUnknown
from test_worker_cancel import Drafts
from test_worker_followups import Messages, TICKETS
from test_worker_memory_guard import Recording

SECRET = '熊猫基地离市区多远'


class Raising(Recording):
    def __init__(self, error):
        super().__init__()
        self.error = error

    def answer(self, worker, binding, inputs, **kwargs):
        raise self.error
        yield


def run(error, caplog):
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('Hello?', TICKETS), runs=runs, provider=None,
                       tools=Raising(error), drafts=Drafts(), memory=None,
                       lio_original=lambda binding: LioOriginal('en', None))
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        outcome, = worker.process()
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith('LIO_RUN_STOPPED ')]
    return outcome, state, lines


@pytest.mark.parametrize('error, status', [
    # the #2807 case: an AMap request stopped unsent (credentials_expired) is reported as an unknown PLACE outcome
    (BudgetUnknown('original live PLACE outcome unknown'), 'unknown'),
    (ProviderFailed('AMap guard refused before any request'), 'failed'),
    (BudgetExceeded('tool.place.0'), 'failed'),
])
def test_a_stopped_run_says_why_with_classes_and_digests_only(caplog, error, status):
    outcome, state, lines = run(error, caplog)
    assert outcome.status == status and state.status == status
    assert len(lines) == 1, lines
    line = lines[0]
    assert line.startswith(f'LIO_RUN_STOPPED run_id=r status={status} error={type(error).__name__} ')
    assert f' site={site_of(error.args[0])} cause=- cause_site=- phase=answer_stream line=' in line
    assert line.rsplit(' line=', 1)[1].isdigit()
    assert error.args[0] not in line


def test_a_cause_from_outside_cj_gets_no_site_and_no_text(caplog):
    try:
        try:
            int(SECRET)
        except ValueError as inner:
            raise BudgetUnknown('original live PLACE outcome unknown') from inner
    except BudgetUnknown as error:
        chained = error
    outcome, state, lines = run(chained, caplog)
    assert outcome.status == 'unknown'
    assert len(lines) == 1 and ' cause=ValueError cause_site=- ' in lines[0]
    assert SECRET not in '\n'.join(caplog.messages)


def test_a_logging_failure_never_changes_the_outcome(caplog, monkeypatch):
    import cj_agent.run_unknown as unknown
    monkeypatch.setattr(unknown, 'site_of', lambda message: (_ for _ in ()).throw(RuntimeError('boom')))
    outcome, state, lines = run(ProviderFailed('AMap guard refused before any request'), caplog)
    assert outcome.status == 'failed' and lines == []
