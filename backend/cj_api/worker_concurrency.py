"""Run several accounts' pending messages at once (W4-6, #1750).

`run_once` used to process every scope (account) one after another, so one
traveler's long plan made every other traveler wait. With
CJ_WORKER_SCOPE_CONCURRENCY=N (N > 1) different scopes run on up to N threads.
Each scope is still handled by exactly one thread per pass, so messages of one
account, and therefore of one conversation, keep their original order; the
per-scope worker, leases and checks are unchanged.

Pool guard: one plan save can hold about PEAK_CONNECTIONS database connections
at once (Hong Kong run -46 exhausted a pool of 6). The number of scopes that
run at the same time is capped at pool_size // PEAK_CONNECTIONS (at least one),
so turning the switch on with the current pool of 8 keeps one scope at a time
instead of starving each other; a pool of 16 allows two. Without a bounded pool
scopes also stay one at a time.

The default is 1, which is the old sequential loop byte for byte.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import contextvars
import logging
import os
import re

PEAK_CONNECTIONS = 7
REUSED_PEAK_CONNECTIONS = 2
MAX_CONCURRENCY = 4
_LOGGED = set()


def session_reuse_enabled():
    """CJ_WORKER_DB_SESSION_REUSE=1 (default off): single-turn DB session reuse caps peak connections at 2."""
    from .db_session_reuse import session_reuse_enabled as _enabled
    return _enabled()


def effective_peak_connections():
    """Return per-turn peak connection budget (2 when session reuse is enabled, 7 otherwise)."""
    return REUSED_PEAK_CONNECTIONS if session_reuse_enabled() else PEAK_CONNECTIONS


class ScopeFailure(Exception):
    """One account's run failed (not the database, not the composition); the other accounts' outcomes are kept."""

    def __init__(self, cause, results):
        super().__init__(type(cause).__name__)
        self.results = results


def isolate_scope_failures():
    """CJ_WORKER_ISOLATE_SCOPE_FAILURES=1: a failed scope no longer marks the whole worker (and so every API request) unavailable.

    Default off keeps the old behaviour: run_once raises the first scope failure after every scope ran, and the
    entrypoint then reports the worker unavailable, which makes the API answer 503 to everybody until a pass succeeds.
    """
    value = os.environ.get('CJ_WORKER_ISOLATE_SCOPE_FAILURES', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit worker scope failure isolation 0 or 1 required')
    return value == '1'


LARGE_MAX_CONCURRENCY = 20


def max_concurrency():
    """4 (the original bound) unless CJ_WORKER_CONCURRENCY_LARGE=1, which allows up to 20.

    Lio runs mostly wait for the model, so more scopes at once raise throughput; the pool guard below still caps the
    effective number at pool_size // PEAK_CONNECTIONS, so this alone never lets runs starve each other of connections.
    """
    value = os.environ.get('CJ_WORKER_CONCURRENCY_LARGE', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit worker concurrency bound 0 or 1 required')
    return LARGE_MAX_CONCURRENCY if value == '1' else MAX_CONCURRENCY


def configured_concurrency():
    """The server switch: 1 (default, sequential) to max_concurrency()."""
    value = os.environ.get('CJ_WORKER_SCOPE_CONCURRENCY', '1')
    limit = max_concurrency()
    if re.fullmatch(r'[1-9][0-9]?', value) is None or int(value) > limit:
        raise ValueError(f'explicit worker scope concurrency 1-{limit} required')
    return int(value)


def effective_concurrency(configured, pool_size, *, peak_connections=None):
    """Cap by the connection pool: each running scope may need a full plan-save peak.

    Without a bounded pool there is nothing to guard direct connections with, so
    scopes stay one at a time (review of #1873). When CJ_WORKER_DB_SESSION_REUSE=1
    (or an explicit peak_connections is passed), peak_connections drops from 7 to 2.
    """
    if configured == 1 or pool_size is None:
        return 1
    peak = effective_peak_connections() if peak_connections is None else peak_connections
    if type(peak) is not int or peak < 1:
        raise ValueError('explicit positive peak_connections required')
    return max(1, min(configured, pool_size // peak))


def _log_once(configured, effective, pool_size):
    key = (configured, effective, pool_size)
    if key in _LOGGED:
        return
    _LOGGED.add(key)
    logging.getLogger('cj_usage.audit').info('LIO_WORKER_CONCURRENCY configured=%d effective=%d pool=%s',
                                             configured, effective, '-' if pool_size is None else pool_size)


def run_scopes(scopes, run_scope, *, pool_size, on_progress=None):
    """Return (results in scope order, first failure in scope order or None).

    run_scope(scope) returns that scope's outcomes or raises. As before, one
    scope's failure never stops the other scopes; the caller raises it after all
    of them ran. ``on_progress``, when provided, is called after each scope finishes.
    """
    configured = configured_concurrency()
    workers = effective_concurrency(configured, pool_size)
    if configured != 1:
        _log_once(configured, workers, pool_size)
    results, failure = [], None
    if workers == 1 or len(scopes) < 2:
        for scope in scopes:
            try:
                results += run_scope(scope)
            except Exception as error:
                if failure is None:
                    failure = error
            finally:
                if on_progress is not None:
                    on_progress()
        return results, failure
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='cj-scope') as pool:
        # Each scope runs in a copy of the caller's context (for example the
        # rejected-intake capture set by the entrypoint), as the sequential loop did.
        futures = [pool.submit(contextvars.copy_context().run, run_scope, scope) for scope in scopes]
        if on_progress is not None:
            for _ in as_completed(futures):
                on_progress()
        for future in futures:
            try:
                results += future.result()
            except Exception as error:
                if failure is None:
                    failure = error
    return results, failure
