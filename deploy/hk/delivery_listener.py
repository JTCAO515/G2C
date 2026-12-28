"""CJ_WORKER_DELIVERY_NOTIFY=1 (#2239, default off): wake the idle worker when a message delivery is enqueued.

With CJ_MESSAGE_DELIVERY_NOTIFY=1 the API runs `SELECT pg_notify('cj_message_delivery','')` right after its
INSERT into cj_message_delivery, in the same transaction (cj_message.postgres.Repository.enqueue), so PostgreSQL
delivers it only at COMMIT and never for a rolled-back message. No migration and no trigger. The payload is empty
and never read: a notification only ends the idle wait, and the next pass still scans every invited scope under
that scope's own RLS role. Without a notification (switch off on the API, a lost one, or deliveries written by
something else) the idle worker still passes every FALLBACK_SECONDS. The long fallback applies only while this
LISTEN session has heard a notification within its trust window (`trusted()` is True); otherwise (the API switch
still off, just reconnected, or quiet past the trust window) the previous paced wait is kept, so switching the
worker on before the API NEVER makes pick-up slower than today. Known limit: switching the API off while the
worker is still on can delay pick-up to the fallback scan for up to the trust window (the worker cannot tell
"no messages" from "no notifications"); switch the worker off first. While waiting it keeps its heartbeat fresh
(the API gate requires one younger than 15 s). A LISTEN connection that cannot be opened or that fails is retried
no sooner than RETRY_SECONDS later (or bounded exponential reconnect backoff when adaptive mode is enabled);
until then the previous paced sleep applies. Each outage prints one `ALERT delivery_listener_unavailable`, not
one per round; an outage ends only when a wait on the session succeeds, so a session that connects but keeps
dropping still alerts once. The matching positive line (#2438) is `LIO_DELIVERY_LISTENER state=listening` on
cj_usage.audit (so it also reaches the lio-log): once when a session first proves it works (its first wait that
does not fail), again after each outage, never once per round, and with no identifier. Unlike the scoped runtime
connections, this one runs no identity or environment check: it executes LISTEN only and never reads a payload
or a row.
"""
import logging
import os
import sys
import time

import psycopg

CHANNEL='cj_message_delivery'
FALLBACK_SECONDS=30
SLICE_SECONDS=3
RETRY_SECONDS=10
TRUSTED_SECONDS=120
# Build 110 (B110-1, #I06): bounded exponential fallback & PG17 reconnect backoff when
# CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF=1 (default off). Long backoff ONLY applies after
# this LISTEN session has heard a real NOTIFY within its trust window (`trusted()`),
# preserving the "start worker before API without slowing pick-up" invariant while
# cutting quiet-hour idle account-scan queries and log volume on scaled account rosters.
IDLE_FALLBACK_BASE_SECONDS=5
IDLE_FALLBACK_MAX_SECONDS=300
ADAPTIVE_TRUSTED_SECONDS=3600
RECONNECT_BACKOFF_BASE_SECONDS=1
RECONNECT_BACKOFF_MAX_SECONDS=30
IDLE_SUMMARY_INTERVAL_SECONDS=300


def enabled():
    value=os.environ.get('CJ_WORKER_DELIVERY_NOTIFY','0')
    if value not in ('0','1'):raise ValueError('explicit_worker_delivery_notify_0_or_1_required')
    return value=='1'


def adaptive_backoff_enabled():
    """CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF=1 (default off): enable exponential fallback & reconnect backoff
    on top of CJ_WORKER_DELIVERY_NOTIFY=1 once NOTIFY delivery is proven (`trusted()`)."""
    value=os.environ.get('CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF','0')
    if value not in ('0','1'):raise ValueError('explicit_worker_notify_adaptive_backoff_0_or_1_required')
    return value=='1'


def alert_unavailable():
    print('ALERT delivery_listener_unavailable',file=sys.stderr,flush=True)


def _listening():
    logging.getLogger('cj_usage.audit').info('LIO_DELIVERY_LISTENER state=listening')


def _idle_summary(notified,fallback,reconnects,current_fallback):
    logging.getLogger('cj_usage.audit').info(
        'LIO_DELIVERY_IDLE_SUMMARY notified=%d fallback=%d reconnects=%d fallback_s=%d',
        notified,fallback,reconnects,current_fallback,
    )


class ExponentialBackoff:
    """Bounded deterministic exponential backoff (base * 2**step, capped at maximum)."""

    def __init__(self,*,base=IDLE_FALLBACK_BASE_SECONDS,maximum=IDLE_FALLBACK_MAX_SECONDS):
        if type(base) is not int or type(maximum) is not int or base<1 or maximum<base:
            raise ValueError('explicit positive bounded backoff range required')
        self.base=base
        self.maximum=maximum
        self._current=base
        self._steps=0

    @property
    def current(self):
        return self._current

    @property
    def steps(self):
        return self._steps

    def advance(self):
        """Return current wait and step exponentially for the next consecutive quiet/failed attempt."""
        wait=self._current
        self._steps+=1
        self._current=min(self.maximum,self._current*2)
        return wait

    def reset(self):
        self._current=self.base
        self._steps=0


class IdleScanMetrics:
    """Rate-limited non-PII summary counters to suppress per-round idle scan log storms."""

    def __init__(self,*,clock=time.monotonic,interval=IDLE_SUMMARY_INTERVAL_SECONDS,emit=_idle_summary):
        self._clock=clock;self._interval=interval;self._emit=emit
        self.notified=0;self.fallback=0;self.reconnects=0;self.emitted=0
        self._last_emit=clock()

    def record(self,outcome,*,current_fallback=FALLBACK_SECONDS):
        if outcome=='notified':self.notified+=1
        elif outcome=='fallback':self.fallback+=1
        elif outcome in ('failed','fresh'):self.reconnects+=1
        now=self._clock()
        if now-self._last_emit>=self._interval:
            self._last_emit=now
            self.emitted+=1
            self._emit(self.notified,self.fallback,self.reconnects,int(current_fallback))


class DeliveryListener:
    """One dedicated LISTEN session with the worker's own runtime login (no pool slot, no scope, no query)."""

    def __init__(self,conninfo,*,connect=psycopg.connect,clock=time.monotonic,alert=alert_unavailable,listening=_listening,
                 reconnect_backoff=False,reconnect_base=RECONNECT_BACKOFF_BASE_SECONDS,
                 reconnect_max=RECONNECT_BACKOFF_MAX_SECONDS,trusted_seconds=TRUSTED_SECONDS):
        if type(trusted_seconds) not in (int,float) or trusted_seconds<=0:
            raise ValueError('explicit positive trusted_seconds required')
        self.conninfo=dict(conninfo);self._connect=connect;self._clock=clock;self._alert=alert;self._listening=listening
        self._trusted_seconds=trusted_seconds
        self.connection=None;self._retry_at=0.0;self._alerted=False;self._heard_at=None;self._announced=False
        self._proven=False
        self._reconnect_backoff=(ExponentialBackoff(base=reconnect_base,maximum=reconnect_max)
                                 if reconnect_backoff else None)
        self.outage_count=0
        self.reconnect_count=0

    def _down(self):
        delay=RETRY_SECONDS if self._reconnect_backoff is None else self._reconnect_backoff.advance()
        self._retry_at=self._clock()+delay;self._announced=False;self._proven=False;self._heard_at=None
        if not self._alerted:
            self._alerted=True;self.outage_count+=1;self._alert()

    def ensure(self):
        """'listening', 'fresh' (just (re)connected: work committed before LISTEN was not announced) or 'down'."""
        if self.connection is not None and not self.connection.closed:return 'listening'
        if self._clock()<self._retry_at:return 'down'
        try:
            connection=self._connect(**self.conninfo,autocommit=True)
            try:connection.execute('LISTEN '+CHANNEL)
            except BaseException:
                connection.close();raise
        except (psycopg.Error,OSError):
            self._down()
            return 'down'
        self.connection=connection;self._heard_at=None;self._proven=False;self.reconnect_count+=1
        return 'fresh'

    def wait(self,seconds):
        """True when at least one notification arrived within ``seconds`` (all queued ones are drained),
        False on timeout, None when the session failed (it is closed and retried later)."""
        if self.connection is None or self.connection.closed:
            self.close();self._down()
            return None
        try:
            notified=any(True for _ in self.connection.notifies(timeout=seconds,stop_after=1))
            self._alerted=False  # the session works: a later failure is a new outage
            self._proven=True
            if self._reconnect_backoff is not None:
                self._reconnect_backoff.reset()
            if not self._announced:
                self._announced=True;self._listening()
            if notified:
                self._heard_at=self._clock()
                for _ in self.connection.notifies(timeout=0):pass
            return notified
        except (psycopg.Error,OSError):
            self.close();self._down()
            return None

    def trusted(self):
        """True while this session heard a notification within its trust window: the API side is evidently sending."""
        return self._heard_at is not None and self._clock()-self._heard_at<self._trusted_seconds

    def healthy_listening(self):
        """True when this LISTEN session is open and has completed at least one healthy wait without error."""
        return self.connection is not None and not self.connection.closed and self._proven

    def close(self):
        if self.connection is not None:
            try:self.connection.close()
            except (psycopg.Error,OSError):pass
        self.connection=None;self._proven=False;self._heard_at=None


def idle_wait(listener,pause,*,beat,stop,clock=time.monotonic,sleep=time.sleep,
              fallback_schedule=None,metrics=None):
    """Wait after a quiet, healthy pass. Returns what ended it: 'notified', 'fallback', 'fresh', 'failed',
    'stop' (``stop()`` became true, e.g. a hot-switch re-exec) or 'paced' (no listener: plain ``pause``).
    'fallback' also ends an untrusted wait after ``pause`` seconds.

    When ``fallback_schedule`` (an ExponentialBackoff) is provided, the long exponential fallback curve
    (e.g. 5s -> 10s -> 20s -> ... -> 300s) is gated STRICTLY on ``listener.trusted()`` (the LISTEN session
    has actually received a real NOTIFY within its trust window). When untrusted (e.g. worker started before
    API, or freshly reconnected), the short paced ``pause`` wait is kept and the backoff does NOT escalate."""
    state=listener.ensure()
    if state=='fresh':
        if fallback_schedule is not None:fallback_schedule.reset()
        if metrics is not None:metrics.record('fresh',current_fallback=pause)
        return 'fresh'
    if state=='down':
        if fallback_schedule is not None:fallback_schedule.reset()
        sleep(pause)
        if metrics is not None:metrics.record('paced',current_fallback=pause)
        return 'paced'
    is_trusted=listener.trusted()
    use_adaptive=(fallback_schedule is not None and is_trusted)
    if use_adaptive:
        budget=fallback_schedule.current
    elif is_trusted:
        budget=FALLBACK_SECONDS
    else:
        # Until the API side has proven it sends on this session, NEVER escalate beyond paced sleep.
        if fallback_schedule is not None:
            fallback_schedule.reset()
        budget=pause
    deadline=clock()+budget
    while True:
        if stop():return 'stop'
        remaining=deadline-clock()
        if remaining<=0:
            if use_adaptive:
                fallback_schedule.advance()
            if metrics is not None:
                metrics.record('fallback',current_fallback=budget)
            return 'fallback'
        got=listener.wait(min(SLICE_SECONDS,remaining))
        if got is None:
            if fallback_schedule is not None:fallback_schedule.reset()
            if metrics is not None:metrics.record('failed',current_fallback=pause)
            return 'failed'
        if got:
            if fallback_schedule is not None:fallback_schedule.reset()
            if metrics is not None:metrics.record('notified',current_fallback=budget)
            return 'notified'
        beat()
