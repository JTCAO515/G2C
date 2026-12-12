"""#2930: one reason after a successful stop, no speculative failure or answer fingerprint."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from cj_agent.provider import CompleteUnsettledAnswer, ProviderFailed, ProviderUnknown
from cj_agent.run_unknown import site_of
from cj_agent.worker import RunWorker
from cj_message.edit_protocol import PreparedEdit
from cj_message.lio_context import LioOriginal, UNSETTLED_VISIBLE_ANSWER
from cj_needs.revision_lease import LeaseUnavailable
from cj_run.core import Service
from cj_run.fixture import MemoryRepository
from cj_usage.metered_exit import BudgetExceeded, BudgetUnknown, ExitAdmissionDenied
from test_worker_cancel import Messages
from test_worker_run_stopped_log import Raising

PRIVATE = 'synthetic-only-回答甲\nLIO_RUN_STOPPED status=failed'


def setup_worker():
    messages = Messages()
    worker = RunWorker(scope='scope', messages=messages, runs=Service(MemoryRepository(), lambda _: True),
                       provider=Mock())
    return worker, messages.receipt, worker._binding(messages.receipt)


def reasons(caplog):
    return [x for x in caplog.messages if x.startswith(('LIO_RUN_STOPPED ', 'LIO_RUN_UNKNOWN '))]


@pytest.mark.parametrize('mode', ['restart', 'denied_running', 'denied_queued', 'terminal'])
def test_recovery_does_not_resend_or_relabel(caplog, mode):
    worker, receipt, binding = setup_worker()
    if mode == 'terminal':
        worker.runs.cancel(binding)
    elif mode != 'denied_queued':
        worker._event(binding, worker.runs.accept(binding), 'started')
    cleanup = Mock()
    if mode != 'restart':
        worker.budget_exit = Mock()
        worker.budget_exit.for_run.side_effect = ExitAdmissionDenied(cleanup)
    outcome, = worker.process()
    expected = {'denied_queued': 'context_invalid', 'terminal': 'cancelled'}.get(mode, 'unknown')
    assert outcome.status == expected == worker.runs.snapshot(binding).status
    worker.provider.stream.assert_not_called()
    if mode != 'restart':
        cleanup.stop.assert_called_once_with(binding)
    assert worker.messages.acknowledged == [receipt]
    if expected == 'unknown':
        line, = reasons(caplog)
        reason = '_InterruptedRun' if mode == 'restart' else 'ExitAdmissionDenied'
        assert f' status=unknown error={reason} ' in line
    else:
        assert not reasons(caplog)


@pytest.mark.parametrize('reflection', [False, True])
@pytest.mark.parametrize('answer', [PRIVATE, 'synthetic-only-回答乙'])
def test_complete_answer_never_supplies_site(caplog, monkeypatch, reflection, answer):
    worker, _, binding = setup_worker()
    error = CompleteUnsettledAnswer(answer)
    error.__cause__ = ValueError(answer)
    if reflection:
        worker.runtime_reflection = lambda _: 'synthetic'
        monkeypatch.setattr(RunWorker, '_registered_stream', Mock(side_effect=error))
    else:
        worker.tools = Raising(error)
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        outcome, = worker.process()
    state = worker.runs.snapshot(binding)
    assert state.status == outcome.status == 'unknown'
    assert state.text == ('' if reflection else answer)
    assert state.effects == (() if reflection else (UNSETTLED_VISIBLE_ANSWER,))
    line, = reasons(caplog)
    literal = site_of('complete M4 answer with unknown settlement')
    assert f' error=CompleteUnsettledAnswer site={literal} cause=ValueError cause_site=- ' in line
    assert answer not in caplog.text and site_of(answer) not in caplog.text


@pytest.mark.parametrize('localized', [True, False])
def test_provider_unknown_exactly_once(caplog, localized):
    worker, _, binding = setup_worker()
    if localized:
        worker.lio_original = lambda _: LioOriginal('en', None)
    worker.tools = Raising(ProviderUnknown('transport error'))
    assert worker.process()[0].status == worker.runs.snapshot(binding).status == 'unknown'
    line, = reasons(caplog)
    assert line.startswith('LIO_RUN_UNKNOWN ' if localized else 'LIO_RUN_STOPPED ')
    assert ' site=' + site_of('transport error') + ' ' in line


@pytest.mark.parametrize('negotiated', [False, True])
def test_scoped_edit_unknown_no_proposal(caplog, negotiated):
    from cj_agent import scoped_edit
    from cj_run import scoped_edit_result
    worker, receipt, binding = setup_worker()
    state = worker._event(binding, worker.runs.accept(binding), 'started')
    worker.message_context = SimpleNamespace(capture=lambda _: object())
    worker.edit_publisher = Mock()
    worker.edit_publisher.prepare.return_value = PreparedEdit('synthetic', None)
    worker._stream = Mock(side_effect=ProviderUnknown('transport error'))
    if negotiated:
        result = scoped_edit_result.execute(worker, receipt, binding, state, [], deadline=None)
    else:
        result = scoped_edit.execute(worker, receipt, binding, state, [])
    assert result.status == worker.runs.snapshot(binding).status == 'unknown'
    worker._stream.assert_called_once()
    worker.edit_publisher.publish_in_transaction.assert_not_called()
    line, = reasons(caplog)
    assert ' status=unknown error=ProviderUnknown ' in line


@pytest.mark.parametrize('error', [BudgetExceeded('answer'), ProviderFailed('failed'), ProviderUnknown('transport error')])
@pytest.mark.parametrize('reflection', [False, True])
def test_cancel_before_terminal_write_wins(caplog, monkeypatch, error, reflection):
    worker, _, binding = setup_worker()
    def stop(*args, **kwargs):
        worker.runs.cancel(binding)
        raise error
    if reflection:
        worker.runtime_reflection = lambda _: 'synthetic'
        monkeypatch.setattr(RunWorker, '_registered_stream', stop)
    else:
        worker.lio_original = lambda _: LioOriginal('en', None)
        worker.tools = SimpleNamespace(answer=stop)
    assert worker.process()[0].status == worker.runs.snapshot(binding).status == 'cancelled'
    assert not reasons(caplog)


def test_rejection_loses_lease_only_committed_unknown_is_logged(caplog, monkeypatch):
    worker, _, binding = setup_worker()
    worker.tools = Raising(BudgetExceeded('answer'))
    monkeypatch.setattr(RunWorker, '_budget_rejection', Mock(side_effect=LeaseUnavailable('lease lost')))
    assert worker.process()[0].status == worker.runs.snapshot(binding).status == 'unknown'
    line, = reasons(caplog)
    assert ' status=unknown error=LeaseUnavailable ' in line


def test_unknown_write_error_does_not_log_successful_stop(caplog, monkeypatch):
    worker, _, binding = setup_worker()
    worker.tools = Raising(BudgetUnknown('original live PLACE outcome unknown'))
    apply = Service.apply
    def fail_unknown(self, event):
        if event.kind == 'unknown':
            raise OSError('synthetic write failure')
        return apply(self, event)
    monkeypatch.setattr(Service, 'apply', fail_unknown)
    with pytest.raises(OSError):
        worker.process()
    assert worker.runs.snapshot(binding).status == 'running'
    assert not worker.messages.acknowledged and not reasons(caplog)


@pytest.mark.parametrize('localized', [False, True])
def test_cause_cannot_inject_a_second_record(caplog, localized):
    worker, _, binding = setup_worker()
    if localized:
        worker.lio_original = lambda _: LioOriginal('en', None)
    error = ProviderUnknown('transport error')
    error.__cause__ = type(PRIVATE, (Exception,), {})(PRIVATE)
    worker.tools = Raising(error)
    assert worker.process()[0].status == worker.runs.snapshot(binding).status == 'unknown'
    line, = reasons(caplog)
    assert ' cause=other' in line and '\n' not in line and 'synthetic-only' not in caplog.text
    assert site_of(PRIVATE) not in line


@pytest.mark.parametrize('localized', [False, True])
def test_audit_failure_never_retries_the_original(monkeypatch, localized):
    worker, receipt, binding = setup_worker()
    if localized:
        worker.lio_original = lambda _: LioOriginal('en', None)
    worker.tools = Raising(ProviderUnknown('transport error'))
    broken = Mock(side_effect=OSError('synthetic audit failure'))
    monkeypatch.setattr(logging.getLogger('cj_usage.audit'), 'warning', broken)
    assert worker.process()[0].status == worker.runs.snapshot(binding).status == 'unknown'
    assert worker.messages.acknowledged == [receipt] and not worker.process()
    broken.assert_called_once()
