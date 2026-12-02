"""CJ_WORKER_DELIVERY_NOTIFY (#2239): LISTEN wake-up for the idle worker. Real-PG proof: scripts/hk_delivery_notify_local_check.py."""
import psycopg
import pytest

from deploy.hk import delivery_listener as dl


@pytest.mark.parametrize('value,expected', [(None, False), ('0', False), ('1', True)])
def test_switch_defaults_off(monkeypatch, value, expected):
    if value is None:monkeypatch.delenv('CJ_WORKER_DELIVERY_NOTIFY', raising=False)
    else:monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', value)
    assert dl.enabled() is expected


@pytest.mark.parametrize('value', ['', 'true', '2'])
def test_switch_refuses_anything_else(monkeypatch, value):
    monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', value)
    with pytest.raises(ValueError):dl.enabled()


class Clock:
    def __init__(self):self.now = 0.0

    def __call__(self):return self.now


class Session:
    """Scripted notifies(): each call pops one outcome: int n (n notifications), 'timeout' or 'error'."""

    def __init__(self, script, clock):
        self.script = list(script);self.clock = clock;self.closed = False;self.executed = [];self.waits = []

    def execute(self, statement):self.executed.append(statement)

    def close(self):self.closed = True

    def notifies(self, timeout, stop_after=None):
        self.waits.append(timeout)
        step = self.script.pop(0) if self.script else 'timeout'
        if step == 'error':raise psycopg.OperationalError('gone')
        if step == 'timeout':
            self.clock.now += timeout;return iter(())
        return iter([object()] * step)


def listener(script, clock, fail_connect=0):
    attempts = []

    def connect(**kwargs):
        attempts.append(kwargs)
        if len(attempts) <= fail_connect:raise psycopg.OperationalError('refused')
        return Session(script, clock)
    return dl.DeliveryListener({'host': '/run/g2c-pg'}, connect=connect, clock=clock), attempts


def test_connects_once_with_autocommit_and_listens_on_the_channel_only():
    clock = Clock();ln, attempts = listener([], clock)
    assert ln.ensure() == 'fresh' and ln.ensure() == 'listening'
    assert attempts == [{'host': '/run/g2c-pg', 'autocommit': True}]
    assert ln.connection.executed == ['LISTEN cj_message_delivery']


def test_a_fresh_listener_asks_for_a_pass_first():
    clock = Clock();ln, _ = listener([], clock)
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fresh'


def test_a_notification_ends_the_wait_and_queued_ones_are_drained():
    clock = Clock();ln, _ = listener(['timeout', 1, 3], clock);ln.ensure()
    beats = []
    assert dl.idle_wait(ln, 2, beat=lambda: beats.append(clock.now), stop=lambda: False, clock=clock) == 'notified'
    assert beats == [3.0] and ln.connection.waits == [3, 3, 0]


def test_without_notification_it_passes_after_the_fallback_and_beats_every_slice():
    clock = Clock();ln, _ = listener([], clock);ln.ensure()
    beats = []
    assert dl.idle_wait(ln, 2, beat=lambda: beats.append(clock.now), stop=lambda: False, clock=clock) == 'fallback'
    assert clock.now == dl.FALLBACK_SECONDS and len(beats) == dl.FALLBACK_SECONDS // dl.SLICE_SECONDS
    assert all(b - a <= dl.SLICE_SECONDS for a, b in zip([0.0] + beats, beats))


def test_a_failed_session_ends_the_wait_then_paces_until_retry():
    clock = Clock();ln, attempts = listener(['error'], clock);ln.ensure()
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'failed'
    assert ln.connection is None
    slept = []
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
    assert slept == [2] and len(attempts) == 1
    clock.now += dl.RETRY_SECONDS
    assert ln.ensure() == 'fresh' and len(attempts) == 2


def test_an_unreachable_database_keeps_the_previous_pacing():
    clock = Clock();ln, attempts = listener([], clock, fail_connect=10)
    slept = []
    assert dl.idle_wait(ln, 1, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
    assert dl.idle_wait(ln, 1, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
    assert slept == [1, 1] and len(attempts) == 1


def test_a_stop_request_ends_the_wait_between_slices():
    clock = Clock();ln, _ = listener([], clock);ln.ensure()
    calls = []
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: (calls.append(1), len(calls) > 2)[1], clock=clock) == 'stop'
    assert clock.now == 2 * dl.SLICE_SECONDS
