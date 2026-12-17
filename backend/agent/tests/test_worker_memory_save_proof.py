"""#2626 Part 2: the worker commits the verdict for the items this RUN was given; off, nothing is committed."""
import os
from unittest.mock import patch

import pytest

from cj_agent.worker import RunWorker
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_followups import Messages, TICKETS, Tools
from test_worker_memory_guard import Memory, Run


@pytest.fixture(autouse=True)
def clean_switches():
    with patch.dict(os.environ):
        for name in ('CJ_LIO_MEMORY_STATUS', 'CJ_LIO_MEMORY_GUARD', 'CJ_LIO_MEMORY_CONSENT_REQUIRED', 'CJ_LIO_MEMORY_USED',
                     'CJ_LIO_MEMORY_SAVE_PROOF'):
            os.environ.pop(name, None)
        yield


def effects(env, texts):
    repository = MemoryRepository()
    runs = Service(repository, lambda _: True)
    seen = []
    original = RunWorker._event
    def spy(self, binding, state, kind, *args, **kwargs):
        if kind == 'effect_committed':
            seen.append(args[0])
        return original(self, binding, state, kind, *args, **kwargs)
    worker = RunWorker(scope='scope', messages=Messages('我的博物馆偏好存了吗', TICKETS), runs=runs, provider=None,
                       tools=Tools('split', '好的。\n\n博物馆偏好现在已保存。'), drafts=Drafts(), memory=Memory(Run(texts)),
                       lio_original=lambda binding: LioOriginal('zh', None))
    os.environ.update(env)
    with patch.object(RunWorker, '_event', spy):
        outcome, = worker.process()
    assert outcome.status == 'completed'
    return [e for e in seen if type(e) is str and e.startswith('lio_memory_save_unproved.1:')]


ON = {'CJ_LIO_MEMORY_STATUS': 'on', 'CJ_LIO_MEMORY_GUARD': 'on', 'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}


def test_a_claim_no_given_item_supports_is_recorded():
    assert len(effects(ON, ('我喜欢精品酒店',))) == 1


def test_a_claim_a_given_item_supports_is_not_recorded():
    assert effects(ON, ('我喜欢精品酒店', '我喜欢博物馆')) == []


def test_off_nothing_is_recorded():
    assert effects(dict(ON, CJ_LIO_MEMORY_SAVE_PROOF='off'), ('我喜欢精品酒店',)) == []


def test_without_a_status_nothing_is_recorded():
    assert effects({'CJ_LIO_MEMORY_SAVE_PROOF': 'on'}, ('我喜欢精品酒店',)) == []


@pytest.mark.parametrize('consent', [False, None])
def test_denied_or_unreadable_consent_never_opens_the_evidence(consent):
    with patch('cj_message.lio_plan_memory._consent_state', return_value=consent), \
         patch('cj_message.lio_memory_save_proof.saved_texts', side_effect=AssertionError('denied')) as read:
        assert len(effects(ON, ('我喜欢博物馆',))) == 1
        read.assert_not_called()


def test_no_proof_from_a_payload_removed_before_the_answer():
    class WithoutMemory:
        def execute(self, *args):
            return None

        def readonly_answer_context(self, binding, inputs):
            return inputs[-1:], ()

    runs = Service(MemoryRepository(), lambda _: True)
    os.environ.update(ON)
    worker = RunWorker(scope='scope', messages=Messages('我保存过什么？'), runs=runs, provider=None,
                       tools=Tools('split', '博物馆偏好已记录。'), drafts=Drafts(), memory=Memory(Run(('我喜欢博物馆',))),
                       lio_planning=WithoutMemory(), lio_original=lambda binding: LioOriginal('zh', None))
    outcome, = worker.process()
    assert outcome.status == 'completed'
    state = runs.snapshot(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    assert 'lio_memory_save_unproved.1:0' in state.effects
