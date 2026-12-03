"""Latency switch CJ_LIO_PERF_STREAM (default off): fewer RUN reads and writes while streaming, same committed bytes."""
import os
from unittest.mock import patch

import pytest

from cj_agent import worker as worker_module
from cj_agent.worker import RunWorker, perf_stream_enabled
from cj_message.lio_context import LioOriginal
from cj_run.core import Binding, Service
from cj_run.fixture import MemoryRepository
from test_worker_cancel import Drafts
from test_worker_safety_lines import Messages

CHUNKS = ['一二三四五六七八九十'] * 30  # 300 characters, 30 provider chunks


class Tools:
    commits_layout = False

    def answer(self, worker, binding, inputs, **kwargs):
        yield from CHUNKS


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        self.value += 0.01  # every provider chunk is 10 ms after the previous one
        return self.value


def run(switch):
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('成都有什么好吃的'), runs=runs, provider=None, tools=Tools(),
                       drafts=Drafts(), lio_original=lambda binding: LioOriginal('zh', None))
    reads = []
    original = runs.snapshot
    runs.snapshot = lambda binding: (reads.append(1), original(binding))[1]
    env = {} if switch is None else {'CJ_LIO_PERF_STREAM': switch}
    with patch.dict(os.environ, env), patch.object(worker_module.time, 'monotonic', Clock()):
        outcome, = worker.process()
    state = original(Binding('scope', 'chat', 'g', 'm', 'r', 1))
    return outcome.status, state, len(reads)


def deltas(state):
    return [event for event in state.events if event.kind == 'text_delta'] if hasattr(state, 'events') else None


def test_switch_is_off_unless_exactly_one():
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop('CJ_LIO_PERF_STREAM', None)
        assert perf_stream_enabled() is False
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': '1'}):
        assert perf_stream_enabled() is True
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': 'yes'}), pytest.raises(ValueError):
        perf_stream_enabled()


def test_the_subject_list_narrows_the_switch_to_named_accounts():
    from cj_api.local_app import ISSUER, scope_for
    named, other = scope_for(ISSUER, 'named-account'), scope_for(ISSUER, 'other-account')
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': '1'}):
        os.environ.pop('CJ_LIO_PERF_STREAM_SUBJECTS_JSON', None)
        assert perf_stream_enabled(other) is True and perf_stream_enabled() is True  # no list: everybody
        with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM_SUBJECTS_JSON': '["named-account"]'}):
            assert perf_stream_enabled(named) is True
            assert perf_stream_enabled(other) is False and perf_stream_enabled() is False
        with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM_SUBJECTS_JSON': '[]'}):
            assert perf_stream_enabled(named) is False  # an empty list names nobody
        for bad in ('not json', '{"a":1}', '[1]', '[""]', '"named-account"', 'null', '[' * 100000, '["x",' * 50000):
            with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM_SUBJECTS_JSON': bad}):
                assert perf_stream_enabled(named) is False, bad
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': '0', 'CJ_LIO_PERF_STREAM_SUBJECTS_JSON': '["named-account"]'}):
        assert perf_stream_enabled(named) is False  # the list never turns the switch on


def test_the_worker_honours_the_list_per_run():
    # Stream relay reads the RUN at most every 0.25 s only for a named account.
    binding_scope = 'scope'
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': '1', 'CJ_LIO_PERF_STREAM_SUBJECTS_JSON': '["someone-else"]'}):
        assert stream_reads_with_env() >= 60  # `scope` is not named: the old per-chunk reads
    with patch.dict(os.environ, {'CJ_LIO_PERF_STREAM': '1'}):
        assert stream_reads_with_env() < 20


def test_same_committed_text_with_the_switch_on_and_off():
    status_off, off, reads_off = run(None)
    status_on, on, reads_on = run('1')
    assert status_off == status_on == 'completed'
    assert on.text == off.text == ''.join(CHUNKS)


def test_switch_cuts_text_writes():
    _, off, _ = run(None)
    _, on, _ = run('1')
    assert on.sequence < off.sequence  # fewer committed events for the same text


def stream_reads(switch):
    """RUN reads made while the worker relays 30 provider chunks (a running RUN, no budget exit)."""
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('x'), runs=runs, provider=None, drafts=Drafts())
    binding = Binding('scope', 'chat', 'g', 'm', 'r', 1)
    reads = []
    worker.runs.snapshot = lambda b: (reads.append(1), type('S', (), {'status': 'running'})())[1]
    worker._step = lambda b, invoke, **kw: (None, invoke())
    env = {} if switch is None else {'CJ_LIO_PERF_STREAM': switch}
    with patch.dict(os.environ, env), patch.object(worker_module.time, 'monotonic', Clock()):
        got = list(worker._stream_source(binding, lambda: (c for c in CHUNKS), draft=False))
    assert got == CHUNKS
    return len(reads)


def stream_reads_with_env():
    runs = Service(MemoryRepository(), lambda _: True)
    worker = RunWorker(scope='scope', messages=Messages('x'), runs=runs, provider=None, drafts=Drafts())
    binding = Binding('scope', 'chat', 'g', 'm', 'r', 1)
    reads = []
    worker.runs.snapshot = lambda b: (reads.append(1), type('S', (), {'status': 'running'})())[1]
    worker._step = lambda b, invoke, **kw: (None, invoke())
    with patch.object(worker_module.time, 'monotonic', Clock()):
        list(worker._stream_source(binding, lambda: (c for c in CHUNKS), draft=False))
    return len(reads)


def test_switch_cuts_run_reads():
    off, on = stream_reads(None), stream_reads('1')
    assert off >= 60  # two reads around each of the 30 chunks
    assert on < off / 3
