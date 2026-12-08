"""CJ_WORKER_DELIVERY_NOTIFY (#2239): LISTEN wake-up for the idle worker. Real-PG proof: scripts/hk_delivery_notify_local_check.py."""
from contextlib import contextmanager
from types import SimpleNamespace

import psycopg
import pytest

from deploy.hk import delivery_listener as dl
from deploy.hk import entrypoint


@pytest.mark.parametrize('value, expected', [(None, False), ('0', False), ('1', True)])
def test_switch_defaults_off(monkeypatch, value, expected):
    if value is None:monkeypatch.delenv('CJ_WORKER_DELIVERY_NOTIFY', raising=False)
    else:monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', value)
    assert dl.enabled() is expected


@pytest.mark.parametrize('value', ['', 'true', '2', ' 1'])
def test_switch_refuses_anything_else(monkeypatch, value):
    monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', value)
    with pytest.raises(ValueError, match='explicit_worker_delivery_notify_0_or_1_required'):dl.enabled()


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
    attempts = [];alerts = []

    def connect(**kwargs):
        attempts.append(kwargs)
        if len(attempts) <= fail_connect:raise psycopg.OperationalError('refused')
        return Session(script, clock)
    heard = []
    ln = dl.DeliveryListener({'host': '/run/g2c-pg'}, connect=connect, clock=clock, alert=lambda: alerts.append(clock.now),
                             listening=lambda: heard.append(clock.now))
    ln.listening_lines = heard   # test-only view of the LIO_DELIVERY_LISTENER lines
    return ln, attempts, alerts


def test_connects_once_with_autocommit_and_listens_on_the_channel_only():
    clock = Clock();ln, attempts, alerts = listener([], clock)
    assert ln.ensure() == 'fresh' and ln.ensure() == 'listening'
    assert attempts == [{'host': '/run/g2c-pg', 'autocommit': True}]
    assert ln.connection.executed == ['LISTEN cj_message_delivery'] and alerts == []


def test_a_fresh_listener_asks_for_a_pass_first():
    # Deliveries committed before LISTEN were never announced: the first wait after (re)connecting returns at once.
    clock = Clock();ln, _, _ = listener([], clock)
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fresh'
    assert clock.now == 0


def test_a_notification_ends_the_wait_at_once_and_queued_ones_are_drained():
    clock = Clock();ln, _, _ = listener(['timeout', 1, 3], clock);ln.ensure();trusted(ln, clock)
    beats = []
    assert dl.idle_wait(ln, 2, beat=lambda: beats.append(clock.now), stop=lambda: False, clock=clock) == 'notified'
    # One empty slice (3 s), then the notification; the drain uses timeout 0 and does not wait.
    assert beats == [3.0] and ln.connection.waits == [3, 3, 0] and clock.now == 3.0


def trusted(ln, clock):
    # The session has heard the API recently, as after one real notification.
    ln._heard_at = clock.now
    return ln


def test_without_notification_it_passes_after_the_fallback_and_beats_every_slice():
    clock = Clock();ln, _, _ = listener([], clock);ln.ensure();trusted(ln, clock)
    beats = []
    assert dl.idle_wait(ln, 2, beat=lambda: beats.append(clock.now), stop=lambda: False, clock=clock) == 'fallback'
    assert clock.now == dl.FALLBACK_SECONDS and len(beats) == dl.FALLBACK_SECONDS // dl.SLICE_SECONDS
    assert all(b - a <= dl.SLICE_SECONDS for a, b in zip([0.0] + beats, beats))
    # The heartbeat stays well inside the API gate's 15 s.
    assert dl.SLICE_SECONDS < 15


def test_a_failed_session_does_not_raise_falls_back_to_sleep_and_retries_after_the_backoff():
    clock = Clock();ln, attempts, alerts = listener(['error'], clock);ln.ensure()
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'failed'
    assert ln.connection is None and alerts == [0.0]
    slept = []
    for _ in range(3):
        assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
    assert slept == [2, 2, 2] and len(attempts) == 1          # no reconnect inside the backoff
    clock.now += dl.RETRY_SECONDS
    assert ln.ensure() == 'fresh' and len(attempts) == 2 and alerts == [0.0]


def test_an_unreachable_database_keeps_the_previous_pacing_and_alerts_once_per_outage():
    clock = Clock();ln, attempts, alerts = listener([], clock, fail_connect=3)
    slept = []
    for _ in range(4):
        assert dl.idle_wait(ln, 1, beat=lambda: None, stop=lambda: False, clock=clock, sleep=slept.append) == 'paced'
    assert slept == [1, 1, 1, 1] and len(attempts) == 1 and alerts == [0.0]
    for _ in range(2):                                         # two more refused attempts, one per backoff
        clock.now += dl.RETRY_SECONDS
        assert ln.ensure() == 'down'
    assert len(attempts) == 3 and alerts == [0.0]              # still the same outage: no new alert
    clock.now += dl.RETRY_SECONDS
    assert ln.ensure() == 'fresh' and len(attempts) == 4
    ln.connection.script = ['timeout', 'error']
    assert ln.wait(3) is False and len(alerts) == 1            # a working wait ends the outage
    assert ln.wait(3) is None and len(alerts) == 2             # a new outage after recovery alerts again


def test_a_session_that_connects_but_keeps_dropping_alerts_once():
    clock = Clock();ln, attempts, alerts = listener([], clock)
    for _ in range(4):
        assert ln.ensure() == 'fresh'
        ln.connection.script = ['error']
        assert ln.wait(3) is None
        clock.now += dl.RETRY_SECONDS
    assert len(attempts) == 4 and alerts == [0.0]


# #2438: one positive line per working session, so operators can see the listener is up without pg_stat_activity.
def test_a_working_session_says_listening_once_not_once_per_round():
    clock = Clock();ln, _, alerts = listener([], clock)
    assert ln.ensure() == 'fresh' and ln.listening_lines == []    # LISTEN sent; not proven until a wait succeeds
    for _ in range(3):
        assert ln.wait(3) is False
    assert ln.listening_lines == [3.0] and alerts == []           # after the first (empty) 3 s wait


def test_a_reconnected_session_says_listening_again_after_its_alert():
    clock = Clock();ln, attempts, alerts = listener([], clock);ln.ensure()
    ln.connection.script = [1, 'timeout', 'error']                 # a notification (and its drain), then a drop
    assert ln.wait(3) is True and ln.wait(3) is None
    assert ln.listening_lines == [0.0] and alerts == [0.0]
    clock.now += dl.RETRY_SECONDS
    assert ln.ensure() == 'fresh' and len(attempts) == 2
    assert ln.wait(3) is False and ln.wait(3) is False
    assert ln.listening_lines == [0.0, dl.RETRY_SECONDS + 3] and alerts == [0.0]


def test_a_session_that_never_works_never_says_listening():
    clock = Clock();ln, _, alerts = listener([], clock, fail_connect=2)
    assert ln.ensure() == 'down';clock.now += dl.RETRY_SECONDS
    assert ln.ensure() == 'down';clock.now += dl.RETRY_SECONDS
    for _ in range(3):                                         # connects, then drops at once
        assert ln.ensure() == 'fresh'
        ln.connection.script = ['error']
        assert ln.wait(3) is None
        clock.now += dl.RETRY_SECONDS
    assert ln.listening_lines == [] and alerts == [0.0]


def test_the_default_lines_go_to_the_audit_log_and_stderr_without_identifiers(caplog, capsys):
    with caplog.at_level('INFO', logger='cj_usage.audit'):
        dl._listening()
    assert [(r.name, r.getMessage()) for r in caplog.records] == [('cj_usage.audit', 'LIO_DELIVERY_LISTENER state=listening')]
    dl.alert_unavailable()
    assert capsys.readouterr().err == 'ALERT delivery_listener_unavailable\n'
    # The lio-log keeps only k=v tokens: the state survives its sanitiser, so C9 can read it back after a cutover.
    from deploy.hk import lio_log
    assert lio_log.sanitize('LIO_DELIVERY_LISTENER state=listening') == 'LIO_DELIVERY_LISTENER state=listening'


def test_a_stop_request_ends_the_wait_between_slices():
    clock = Clock();ln, _, _ = listener([], clock);ln.ensure();trusted(ln, clock)
    calls = []
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: (calls.append(1), len(calls) > 2)[1], clock=clock) == 'stop'
    assert clock.now == 2 * dl.SLICE_SECONDS


class EndLoop(Exception):pass


def run_loop(monkeypatch, tmp_path, *, switch, outcomes, conninfo=True, waited=None, scans=None, recent_first=False):
    """One _worker_loop pass with fakes; returns how it waited afterwards.

    With ``waited``, the idle wait ends that way and the loop stops at the next pass; ``scans`` collects the
    delivery_scan each run_once got."""
    from cj_api import rejected_intake_capture
    events = []

    class Sink:
        def __init__(self, *a):pass

        def prune(self):pass

    @contextmanager
    def context(*a):yield

    class FakeListener:
        def __init__(self, conninfo):events.append(('listener', conninfo))

    def idle_wait(listener, pause, *, beat, stop):
        events.append(('idle_wait', pause, beat is entrypoint._beat_ready, stop()))
        if waited is None:raise EndLoop()
        return waited

    def run_once(*a, **kw):
        if recent_first:kw['delivery_scan']._full_next = True   # this pass took the recent-accounts-first path
        if scans is not None:
            scans.append(kw['delivery_scan'])
            if len(scans) > 1:raise EndLoop()
        return outcomes

    if switch is None:monkeypatch.delenv('CJ_WORKER_DELIVERY_NOTIFY', raising=False)
    else:monkeypatch.setenv('CJ_WORKER_DELIVERY_NOTIFY', switch)
    monkeypatch.delenv('CJ_WORKER_IDLE_BACKOFF_SECONDS', raising=False)
    monkeypatch.setattr(rejected_intake_capture, 'RejectedIntakeSink', Sink)
    monkeypatch.setattr(rejected_intake_capture, 'use_rejected_intake_sink', context)
    monkeypatch.setattr(entrypoint, 'worker_pulse', context)
    monkeypatch.setattr(entrypoint, '_runtime_gate', lambda *a: None)
    monkeypatch.setattr(entrypoint, 'heartbeat', lambda: tmp_path / 'worker.json')
    monkeypatch.setattr(entrypoint.time, 'sleep', lambda seconds: (events.append(('sleep', seconds)), (_ for _ in ()).throw(EndLoop()))[1])
    monkeypatch.setattr(dl, 'DeliveryListener', FakeListener)
    monkeypatch.setattr(dl, 'idle_wait', idle_wait)
    monkeypatch.setattr(entrypoint.run_worker, 'run_once', run_once)
    runtime = SimpleNamespace(auth='auth', assembly_subjects=frozenset(), demo_subjects=frozenset(),
                              assembly_run_credential_subjects=frozenset(), memory_runtime=None)
    database = (SimpleNamespace(conninfo={'host': '/run/g2c-pg', 'user': 'cj_m1_runtime'}) if conninfo else
                SimpleNamespace())
    with pytest.raises(EndLoop):
        entrypoint._worker_loop(runtime, SimpleNamespace(model='model'), 'tools', database, None)
    return events


@pytest.mark.parametrize('switch', [None, '0'])
def test_worker_loop_off_keeps_the_paced_sleep_and_opens_no_listener(monkeypatch, tmp_path, switch):
    assert run_loop(monkeypatch, tmp_path, switch=switch, outcomes=[]) == [('sleep', 1)]


def test_worker_loop_on_waits_for_a_notification_after_a_quiet_pass(monkeypatch, tmp_path):
    assert run_loop(monkeypatch, tmp_path, switch='1', outcomes=[]) == [
        ('listener', {'host': '/run/g2c-pg', 'user': 'cj_m1_runtime'}), ('idle_wait', 1, True, False)]


def test_worker_loop_on_still_sleeps_after_a_pass_with_work(monkeypatch, tmp_path):
    outcome = SimpleNamespace(status='succeeded', run_id='r1')
    assert run_loop(monkeypatch, tmp_path, switch='1', outcomes=[outcome]) == [
        ('listener', {'host': '/run/g2c-pg', 'user': 'cj_m1_runtime'}), ('sleep', 1)]


def test_worker_loop_refuses_a_malformed_switch_at_start(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match='explicit_worker_delivery_notify_0_or_1_required'):
        run_loop(monkeypatch, tmp_path, switch='yes', outcomes=[])


def test_until_a_notification_is_heard_the_wait_is_no_longer_than_the_paced_sleep():
    # Worker switch on, API switch still off: pick-up must not get slower than the paced sleep (2 s on HK).
    clock = Clock();ln, _, _ = listener([], clock);ln.ensure()
    assert not ln.trusted()
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fallback'
    assert clock.now == 2


def test_a_heard_notification_earns_the_long_fallback_and_it_expires():
    clock = Clock();ln, _, _ = listener([1], clock);ln.ensure()
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'notified'
    assert ln.trusted()
    start = clock.now
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fallback'
    assert clock.now - start == dl.FALLBACK_SECONDS
    clock.now = start + dl.TRUSTED_SECONDS
    assert not ln.trusted()  # quiet for TRUSTED_SECONDS (or the API switched off): back to the paced wait
    start = clock.now
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fallback'
    assert clock.now - start == 2


def test_a_reconnected_session_must_hear_again_before_waiting_long():
    clock = Clock();ln, _, _ = listener([1, 0, 'error'], clock);ln.ensure()
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'notified'
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'failed'
    clock.now += dl.RETRY_SECONDS
    assert dl.idle_wait(ln, 2, beat=lambda: None, stop=lambda: False, clock=clock) == 'fresh'
    assert not ln.trusted()


@pytest.mark.parametrize('switch, alerted', [('1', True), ('0', False), (None, False)])
def test_worker_loop_without_connection_details_alerts_once_instead_of_staying_silent(monkeypatch, tmp_path, capsys,
                                                                                      switch, alerted):
    # #2438: switched on but no conninfo used to leave the listener off with no trace. It still keeps the paced
    # sleep (no refusal to start), but says so once.
    assert run_loop(monkeypatch, tmp_path, switch=switch, outcomes=[], conninfo=False) == [('sleep', 1)]
    assert capsys.readouterr().err.count('ALERT delivery_listener_unavailable') == (1 if alerted else 0)


@pytest.mark.parametrize('switch', [None, '0'])
def test_worker_loop_off_keeps_the_old_scan(monkeypatch, tmp_path, switch):
    # #2486: without the switch run_once gets no delivery scan, so it checks accounts exactly as before.
    scans = []
    run_loop(monkeypatch, tmp_path, switch=switch, outcomes=[], scans=scans)
    assert scans == [None]


@pytest.mark.parametrize('waited, woken', [('notified', True), ('fallback', False), ('failed', False),
                                           ('fresh', False), ('paced', False), ('stop', False)])
def test_worker_loop_on_checks_recent_accounts_first_only_after_a_notification(monkeypatch, tmp_path, waited, woken):
    scans = []
    events = run_loop(monkeypatch, tmp_path, switch='1', outcomes=[], waited=waited, scans=scans)
    assert [name for name, *_ in events] == ['listener', 'idle_wait']
    scan, again = scans
    assert type(scan) is entrypoint.run_worker.DeliveryScan and again is scan   # one scan for the worker's life
    assert scan._woken is woken
    assert scan._quiet is (not woken)   # #2239: every other end of the wait makes the next pass one at a time


def test_worker_loop_after_a_recent_first_pass_without_outcomes_sleeps_instead_of_waiting(monkeypatch, tmp_path):
    # The recent account's delivery was not picked up and the notification that woke the worker is used up: waiting
    # for another one could hold every other account back until the fallback, so the full check follows the paced sleep.
    assert run_loop(monkeypatch, tmp_path, switch='1', outcomes=[], recent_first=True) == [
        ('listener', {'host': '/run/g2c-pg', 'user': 'cj_m1_runtime'}), ('sleep', 1)]

