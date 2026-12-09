"""#2626 (CJ_LIO_MEMORY_STATUS): the worker's answer, and only it, reads the memory status; off, nothing is set."""
import os
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.lio_context import LioOriginal
from cj_run.core import Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages, TICKETS
from test_worker_memory_guard import Consent, Memory, Recording, Run


class Seeing(Recording):
    def answer(self, worker, binding, inputs, **kwargs):
        self.status = worker.lio_memory_status
        self.asked_layout = kwargs.get('lio_layout')
        yield from super().answer(worker, binding, inputs, **kwargs)


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        for name in ('CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_CONSENT_REQUIRED', 'CJ_LIO_MEMORY_USED'):
            os.environ.pop(name, None)
        yield


def seen(env, lio_memory=None, run=None, stale=None):
    tools = Seeing()
    worker = RunWorker(scope='scope', messages=Messages('推荐酒店', TICKETS), runs=Service(MemoryRepository(), lambda _: True),
                       provider=None, tools=tools, drafts=Drafts(), memory=Memory(run or Run()), lio_memory=lio_memory,
                       lio_original=lambda binding: LioOriginal('zh', None))
    worker.lio_memory_status = stale
    os.environ.update(env)
    outcome, = worker.process()
    assert outcome.status == 'completed' and tools.asked_layout is True
    return tools.status


def test_off_the_answer_sees_no_status():
    assert seen({}) is None
    assert seen({'CJ_LIO_MEMORY_GUARD': 'on'}, stale='saved') is None


def test_on_the_answer_path_reads_the_status():
    on = {'CJ_LIO_MEMORY_STATUS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on'}
    assert seen(on) == 'saved'
    assert seen(on, run=Run(('我对花生过敏',))) == 'empty'
    consent = dict(on, CJ_LIO_MEMORY_CONSENT_REQUIRED='1')
    assert seen(consent, Consent(False)) == 'not_granted'
    assert seen(consent, Consent(True)) == 'saved'
    assert seen(consent, Consent(None)) is None
    assert seen({'CJ_LIO_MEMORY_STATUS': 'on'}) is None     # no guard: no status
