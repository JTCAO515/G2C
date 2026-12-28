"""Run several accounts' pending messages at once (W4-6, #1750; S02 refill scheduling, B110-1).

`run_once` used to process every scope (account) one after another, so one
traveler's long plan made every other traveler wait. With
CJ_WORKER_SCOPE_CONCURRENCY=N (N > 1) different scopes run on up to N threads.
Each scope is still handled by exactly one thread at any instant, so messages
of one account, and therefore of one conversation, keep their original order;
the per-scope worker, leases and checks are unchanged.

Completion-driven refill (S02): instead of waiting for an entire batch to drain
when one slow account occupies a slot, freed worker slots immediately pick up
the next pending scope (including newly arriving scopes supplied by the optional
`next_scopes(active_scopes)` callback) while keeping strict single-thread-per-scope
serialization.

Pool guard: one plan save can hold about PEAK_CONNECTIONS database connections
at once (Hong Kong run -46 exhausted a pool of 6). The number of scopes that
run at the same time is capped at pool_size // effective_peak_connections() (at
least one), so turning the switch on with a small pool never starves runs; with
CJ_WORKER_DB_SESSION_REUSE=1, effective_peak_connections uses the empirically
verified HK Typed/Travel/Memory/Draft ceiling REUSED_PEAK_CONNECTIONS (6).

The default is 1, which is the old sequential loop byte for byte.
"""
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import contextvars
import logging
import os
import re

PEAK_CONNECTIONS = 7
REUSED_PEAK_CONNECTIONS = 6
MAX_CONCURRENCY = 4
_LOGGED = set()


def session_reuse_enabled():
    """CJ_WORKER_DB_SESSION_REUSE=1 (default off): single-turn DB session reuse & pre-LLM idle release."""
    from .db_session_reuse import session_reuse_enabled as _enabled
    return _enabled()


def effective_peak_connections():
    """Return empirically verified per-turn pooled connection budget (6 with session reuse, 7 without)."""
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
    effective number at pool_size // effective_peak_connections(), so this alone never lets runs starve each other.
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
    (or an explicit peak_connections is passed), peak_connections uses REUSED_PEAK_CONNECTIONS (6).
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


def run_scopes(scopes, run_scope, *, pool_size, on_progress=None, next_scopes=None):
    """Return (results in scope order, first failure in scope order or None).

    run_scope(scope) returns that scope's outcomes or raises. As before, one
    scope's failure never stops the other scopes; the caller raises it after all
    of them ran. ``on_progress``, when provided, is called after each scope finishes.

    S02 completion-driven refill: when ``workers > 1`` (or when ``next_scopes`` is
    supplied), completing any scope immediately frees its slot for the next queued
    or newly discovered scope without waiting for slower in-flight scopes, while
    strictly maintaining at most one active thread per scope.
    """
    configured = configured_concurrency()
    workers = effective_concurrency(configured, pool_size)
    if configured != 1:
        _log_once(configured, workers, pool_size)

    if (workers == 1 or len(scopes) < 2) and next_scopes is None:
        results, failure = [], None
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

    queue = deque()
    queued_set = set()
    for scope in scopes:
        if scope not in queued_set:
            queue.append(scope)
            queued_set.add(scope)

    outcomes_by_order = {}
    errors_by_order = {}
    active_scopes = set()
    in_flight = {}
    next_order = 0

    def _refill_from_callback():
        if next_scopes is None:
            return
        try:
            discovered = next_scopes(frozenset(active_scopes))
        except Exception as error:
            nonlocal next_order
            errors_by_order[next_order] = error
            next_order += 1
            return
        if not discovered:
            return
        for candidate in discovered:
            if candidate not in active_scopes and candidate not in queued_set:
                queue.append(candidate)
                queued_set.add(candidate)

    with ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix='cj-scope') as pool:
        def _submit_available():
            nonlocal next_order
            while len(in_flight) < max(1, workers) and queue:
                scope = queue.popleft()
                queued_set.discard(scope)
                if scope in active_scopes:
                    continue
                active_scopes.add(scope)
                order_idx = next_order
                next_order += 1
                # Each scope runs in a copy of the caller's context, as the sequential loop did.
                future = pool.submit(contextvars.copy_context().run, run_scope, scope)
                in_flight[future] = (order_idx, scope)

        _submit_available()
        while in_flight:
            done, _ = wait(in_flight.keys(), return_when=FIRST_COMPLETED)
            for future in done:
                order_idx, scope = in_flight.pop(future)
                active_scopes.discard(scope)
                try:
                    outcomes_by_order[order_idx] = list(future.result())
                except Exception as error:
                    errors_by_order[order_idx] = error
                finally:
                    if on_progress is not None:
                        on_progress()
            _refill_from_callback()
            _submit_available()

    results = []
    failure = None
    for idx in range(next_order):
        if idx in outcomes_by_order:
            results.extend(outcomes_by_order[idx])
        elif idx in errors_by_order and failure is None:
            failure = errors_by_order[idx]
    return results, failure
