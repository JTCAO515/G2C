"""CJ_WORKER_DELIVERY_NOTIFY=1 (#2239, default off): wake the idle worker when a message delivery is inserted.

Migration 0063 sends an empty `NOTIFY cj_message_delivery` at the commit of every INSERT into
cj_message_delivery. The payload carries nothing and is never read: a notification only ends the idle
wait, and the next pass still scans every invited scope under that scope's own RLS role. Without a
notification the idle worker still passes every FALLBACK_SECONDS. While waiting it keeps its heartbeat
fresh (the API gate requires one younger than 15 s). A LISTEN connection that cannot be opened or that
fails is retried no sooner than RETRY_SECONDS later; until then the previous fixed idle pacing applies.
"""
import os
import time

import psycopg

CHANNEL='cj_message_delivery'
FALLBACK_SECONDS=30
SLICE_SECONDS=3
RETRY_SECONDS=10


def enabled():
    value=os.environ.get('CJ_WORKER_DELIVERY_NOTIFY','0')
    if value not in ('0','1'):raise ValueError('explicit_worker_delivery_notify_0_or_1_required')
    return value=='1'


class DeliveryListener:
    """One dedicated LISTEN session with the worker's own runtime login (no pool slot, no scope, no query)."""

    def __init__(self,conninfo,*,connect=psycopg.connect,clock=time.monotonic):
        self.conninfo=dict(conninfo);self._connect=connect;self._clock=clock
        self.connection=None;self._retry_at=0.0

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
            self._retry_at=self._clock()+RETRY_SECONDS
            return 'down'
        self.connection=connection
        return 'fresh'

    def wait(self,seconds):
        """True when at least one notification arrived within ``seconds`` (all queued ones are drained),
        False on timeout, None when the session failed (it is closed and retried later)."""
        try:
            notified=any(True for _ in self.connection.notifies(timeout=seconds,stop_after=1))
            if notified:
                for _ in self.connection.notifies(timeout=0):pass
            return notified
        except (psycopg.Error,OSError):
            self.close();self._retry_at=self._clock()+RETRY_SECONDS
            return None

    def close(self):
        if self.connection is not None:
            try:self.connection.close()
            except (psycopg.Error,OSError):pass
        self.connection=None


def idle_wait(listener,pause,*,beat,stop,clock=time.monotonic,sleep=time.sleep):
    """Wait after a quiet, healthy pass. Returns what ended it: 'notified', 'fallback', 'fresh', 'failed',
    'stop' (``stop()`` became true, e.g. a hot-switch re-exec) or 'paced' (no listener: plain ``pause``)."""
    state=listener.ensure()
    if state=='fresh':return 'fresh'
    if state=='down':
        sleep(pause);return 'paced'
    deadline=clock()+FALLBACK_SECONDS
    while True:
        if stop():return 'stop'
        remaining=deadline-clock()
        if remaining<=0:return 'fallback'
        got=listener.wait(min(SLICE_SECONDS,remaining))
        if got is None:return 'failed'
        if got:return 'notified'
        beat()
