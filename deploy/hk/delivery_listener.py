"""CJ_WORKER_DELIVERY_NOTIFY=1 (#2239, default off): wake the idle worker when a message delivery is enqueued.

With CJ_MESSAGE_DELIVERY_NOTIFY=1 the API runs `SELECT pg_notify('cj_message_delivery','')` right after its
INSERT into cj_message_delivery, in the same transaction (cj_message.postgres.Repository.enqueue), so PostgreSQL
delivers it only at COMMIT and never for a rolled-back message. No migration and no trigger. The payload is empty
and never read: a notification only ends the idle wait, and the next pass still scans every invited scope under
that scope's own RLS role. Without a notification (switch off on the API, a lost one, or deliveries written by
something else) the idle worker still passes every FALLBACK_SECONDS. The long fallback applies only while this
LISTEN session has heard a notification within TRUSTED_SECONDS; otherwise (the API switch still off, just
reconnected, or quiet for a long time) the previous paced wait is kept, so switching the worker on first never makes
pick-up slower than today. Known limit: switching the API off while the worker is still on can delay pick-up to the
30 s fallback for up to TRUSTED_SECONDS (the worker cannot tell "no messages" from "no notifications"); switch the
worker off first. While waiting it keeps its heartbeat fresh
(the API gate requires one younger than 15 s). A LISTEN connection that cannot be opened or that fails is retried
no sooner than RETRY_SECONDS later; until then the previous paced sleep applies. Each outage prints one
`ALERT delivery_listener_unavailable`, not one per round; an outage ends only when a wait on the session succeeds,
so a session that connects but keeps dropping still alerts once. The matching positive line (#2438) is
`LIO_DELIVERY_LISTENER state=listening` on cj_usage.audit (so it also reaches the lio-log): once when a session
first proves it works (its first wait that does not fail), again after each outage, never once per round, and
with no identifier. Unlike the scoped runtime connections, this one runs no identity or environment check: it
executes LISTEN only and never reads a payload or a row.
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


def enabled():
    value=os.environ.get('CJ_WORKER_DELIVERY_NOTIFY','0')
    if value not in ('0','1'):raise ValueError('explicit_worker_delivery_notify_0_or_1_required')
    return value=='1'


def alert_unavailable():
    print('ALERT delivery_listener_unavailable',file=sys.stderr,flush=True)


def _listening():
    logging.getLogger('cj_usage.audit').info('LIO_DELIVERY_LISTENER state=listening')


class DeliveryListener:
    """One dedicated LISTEN session with the worker's own runtime login (no pool slot, no scope, no query)."""

    def __init__(self,conninfo,*,connect=psycopg.connect,clock=time.monotonic,alert=alert_unavailable,listening=_listening):
        self.conninfo=dict(conninfo);self._connect=connect;self._clock=clock;self._alert=alert;self._listening=listening
        self.connection=None;self._retry_at=0.0;self._alerted=False;self._heard_at=None;self._announced=False

    def _down(self):
        self._retry_at=self._clock()+RETRY_SECONDS;self._announced=False
        if not self._alerted:
            self._alerted=True;self._alert()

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
        self.connection=connection;self._heard_at=None
        return 'fresh'

    def wait(self,seconds):
        """True when at least one notification arrived within ``seconds`` (all queued ones are drained),
        False on timeout, None when the session failed (it is closed and retried later)."""
        try:
            notified=any(True for _ in self.connection.notifies(timeout=seconds,stop_after=1))
            self._alerted=False  # the session works: a later failure is a new outage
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
        """True while this session heard a notification within TRUSTED_SECONDS: the API side is evidently sending."""
        return self._heard_at is not None and self._clock()-self._heard_at<TRUSTED_SECONDS

    def close(self):
        if self.connection is not None:
            try:self.connection.close()
            except (psycopg.Error,OSError):pass
        self.connection=None


def idle_wait(listener,pause,*,beat,stop,clock=time.monotonic,sleep=time.sleep):
    """Wait after a quiet, healthy pass. Returns what ended it: 'notified', 'fallback', 'fresh', 'failed',
    'stop' (``stop()`` became true, e.g. a hot-switch re-exec) or 'paced' (no listener: plain ``pause``).
    'fallback' also ends an untrusted wait after ``pause`` seconds."""
    state=listener.ensure()
    if state=='fresh':return 'fresh'
    if state=='down':
        sleep(pause);return 'paced'
    # Until the API side has proven it sends, wait no longer than the paced sleep (a notification still ends it early).
    deadline=clock()+(FALLBACK_SECONDS if listener.trusted() else pause)
    while True:
        if stop():return 'stop'
        remaining=deadline-clock()
        if remaining<=0:return 'fallback'
        got=listener.wait(min(SLICE_SECONDS,remaining))
        if got is None:return 'failed'
        if got:return 'notified'
        beat()
