"""LIO-timeline-status.1: a cheap probe that says whether the full Lio timeline is worth reading (switch CJ_LIO_TIMELINE_STATUS).

No message text and no user content: the newest message id, its position, a revision counter of its answer and whether the answer
is final. Same bearer identity and conversation checks as the timeline; per-account rate limit. Contract:
contracts/message/LIO-TIMELINE-STATUS-V1.md.
"""
import hashlib
import os
import threading
import time

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from cj_message.demo_dialogue import LIO_CHAT_PATTERN
from cj_message.domain import InvalidInput
from cj_run.core import Binding

from .lio_dialogue_routes import _failure, _json, _query
from .message_routes import _token, message_failure

VERSION = 'LIO-timeline-status.1'
BURST = 12
PER_SECOND = 6.0
MAX_ACCOUNTS = 20000
SETTLED = frozenset(('completed', 'failed', 'cancelled', 'context_invalid', 'unknown'))


def status_enabled():
    value = os.environ.get('CJ_LIO_TIMELINE_STATUS', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit timeline status switch value required')
    return value == '1'


class RateLimited(Exception):
    pass


class AccountLimiter:
    """Token bucket per account (keyed by a digest of the scope), in this process. Bounded memory."""

    def __init__(self, *, burst=BURST, per_second=PER_SECOND, clock=time.monotonic, capacity=MAX_ACCOUNTS):
        self.burst, self.per_second, self.clock, self.capacity = burst, per_second, clock, capacity
        self._buckets = {}
        self._lock = threading.Lock()

    def take(self, scope):
        key = hashlib.sha256(scope.encode()).digest()[:16]
        now = self.clock()
        with self._lock:
            tokens, at = self._buckets.get(key, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - at) * self.per_second)
            if tokens < 1.0:
                self._buckets[key] = (tokens, now)
                raise RateLimited()
            self._buckets[key] = (tokens - 1.0, now)
            if len(self._buckets) > self.capacity:
                # Drop buckets that have fully refilled: they are indistinguishable from absent ones.
                full = [k for k, (t, a) in self._buckets.items() if t + (now - a) * self.per_second >= self.burst]
                for k in full:
                    del self._buckets[k]
                if len(self._buckets) > self.capacity:
                    self._buckets.clear()  # an attack on the table itself: forget, never grow


def message_status(state, expired):
    """(revision, settled) of one message's answer from its run snapshot."""
    return (0 if state is None else state.sequence), bool(expired or (state is not None and state.status in SETTLED))


def pick(messages, statuses):
    """The answer in progress, else the newest: the oldest unsettled of the given newest-first messages."""
    open_ones = [(m, s) for m, s in zip(messages, statuses) if not s[1]]
    return min(open_ones, key=lambda pair: pair[0].sequence) if open_ones else (messages[0], statuses[0])


def status_value(boundary, resolve_runs, limiter, token, cid):
    def read(context):
        limiter.take(context.scope)
        messages = context.lio_exploration_latest(cid)
        if not messages:
            return dict(version=VERSION, conversation_id=None, latest=None)
        bindings = [Binding(context.scope, m.conversation_id, m.generation, m.message_id, m.run_id, m.sequence) for m in messages]
        snapshots = resolve_runs(context.scope).lio_timeline(bindings)
        message, (revision, settled) = pick(messages, [message_status(state, expired) for state, expired in snapshots])
        return dict(version=VERSION, conversation_id=message.conversation_id,
                    latest=dict(message_id=message.message_id, position=message.sequence, revision=revision, settled=settled))
    return boundary.with_history_context(token, read)


def register_timeline_status(app, boundary, resolve_runs, *, limiter=None):
    limiter = AccountLimiter() if limiter is None else limiter

    @app.get('/v4/lio/timeline/status')
    async def timeline_status(request: Request):
        try:
            enabled = status_enabled()
        except ValueError:
            enabled = False  # an invalid switch value never turns a new path on
        if not enabled:
            return _failure(404)
        token = _token(request)
        if token is None:
            return _failure(401)
        try:
            params = _query(request, (), ('conversation_id',))
            cid = params.get('conversation_id')
            if cid is not None and LIO_CHAT_PATTERN.fullmatch(cid) is None:
                raise InvalidInput('invalid Lio conversation identifier')
        except (ValueError, UnicodeError):
            return _failure(400)
        try:
            return _json(await run_in_threadpool(status_value, boundary, resolve_runs, limiter, token, cid))
        except RateLimited:
            return _failure(429)
        except Exception as exc:
            return _failure(message_failure(request, exc, False).status_code)
