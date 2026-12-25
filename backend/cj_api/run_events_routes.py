"""GET /v1/run-events: server-sent events over the protected RUN display snapshot (P2a).

Every poll goes through the same DisplaySnapshotReader (MESSAGE owner guard + RUN
recovery read) as /v1/run-display, so this route adds no authority of its own.
Event ids default to cumulative UTF-8 byte offsets of the answer text; a client
resumes with Last-Event-ID and never receives a byte twice. Typed sequence cursors
(`Last-Event-ID: seq:<N>`) are also supported additively for structured clients.

v3 cross-review hardening: `RunEventsBatchPoller` coalesces concurrent subscribers
per active event loop — merging N concurrent SSE streams into 1 batched snapshot
read per interval (when the reader exposes `read_batch`) and deduplicating shared
`(token, message_id)` streams with strict per-token tenant isolation.
"""
import asyncio
from collections.abc import Mapping
import contextvars
from dataclasses import dataclass
import hashlib
import inspect
import json
import logging
import time
import weakref

from fastapi import Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from cj_run.display_snapshot import RunSnapshotAdvanced
from cj_run.postgres import RunScopeBusy

from .history_routes import _query
from .local_account_admission_v2 import (_retirement_lease, _retirement_permission,
                                         retirement_read_operation)
from .message_routes import _error, _token

TERMINAL = frozenset({'completed', 'failed', 'cancelled', 'context_invalid', 'unknown'})
_timing_log = logging.getLogger('cj_usage.audit')


@dataclass(frozen=True)
class RunEventsConfiguration:
    poll_interval_seconds: float
    max_stream_seconds: float
    enable_batch_poller: bool = True

    def __post_init__(self):
        if not 0 < self.poll_interval_seconds <= 5 or not 0 < self.max_stream_seconds <= 600:
            raise ValueError('explicit bounded poll interval and stream duration required')


def parse_event_cursor(raw_header: str) -> tuple[str, int]:
    """Parse `Last-Event-ID` into `('bytes', offset)` or `('seq', sequence)`."""
    if not isinstance(raw_header, str):
        raise ValueError('invalid Last-Event-ID')
    value = raw_header.strip()
    if value.startswith('seq:'):
        digits = value[4:]
        if not digits or not (digits.isascii() and digits.isdigit()) or len(digits) > 12:
            raise ValueError('invalid Last-Event-ID')
        return 'seq', int(digits)
    if not value or not (value.isascii() and value.isdigit()) or len(value) > 12:
        raise ValueError('invalid Last-Event-ID')
    return 'bytes', int(value)


def _sse(event, data, event_id=None):
    lines = [f'event: {event}']
    if event_id is not None:
        lines.append(f'id: {event_id}')
    lines.append('data: ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    return ('\n'.join(lines) + '\n\n').encode('utf-8')


def _parse_snapshot_payload(raw_json: str):
    payload = json.loads(raw_json)
    return payload['status'], payload['text'].encode('utf-8'), payload.get('events')


class _SubscriberState:
    __slots__ = ('token', 'mid', 'count', 'event', 'version', 'status', 'text', 'events', 'error')

    def __init__(self, token: str, mid: str):
        self.token = token
        self.mid = mid
        self.count = 0
        self.event = asyncio.Event()
        self.version = 0
        self.status = None
        self.text = None
        self.events = None
        self.error = None


class RunEventsBatchPoller:
    """In-process coalesced batch poller bound to one asyncio event loop and one reader.

    - Keyed by `(sha256(token), message_id)` so distinct bearer tokens NEVER share state.
    - When `batch_read` is provided, polls all active `(token, mid)` keys in a SINGLE
      threadpool batch call per `poll_interval_seconds` tick (30 concurrent streams -> 1 batch query/tick).
    - Without `batch_read`, deduplicates concurrent subscribers watching the same `(token, mid)`.
    - Automatically stops its background task as soon as active subscriber count reaches 0.
    """

    def __init__(self, poll_interval_seconds: float, read, *, batch_read=None, on_idle=None):
        self.poll_interval_seconds = poll_interval_seconds
        self._read = read
        self._batch_read = batch_read
        self._batch_accepts_scope_lease = False
        if callable(batch_read):
            try:
                sig = inspect.signature(batch_read)
                self._batch_accepts_scope_lease = (
                    'scope_lease' in sig.parameters
                    or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
                )
            except (TypeError, ValueError):
                self._batch_accepts_scope_lease = False
        self._on_idle = on_idle
        self._entries: dict[tuple[str, str], _SubscriberState] = {}
        self._task: asyncio.Task | None = None
        self.poll_cycles = 0
        self.batch_calls = 0
        self.single_calls = 0

    @staticmethod
    def _key(token: str, mid: str) -> tuple[str, str]:
        return hashlib.sha256(token.encode('utf-8')).hexdigest(), mid

    def subscribe(self, token: str, mid: str) -> tuple[tuple[str, str], _SubscriberState]:
        key = self._key(token, mid)
        entry = self._entries.get(key)
        if entry is None:
            entry = _SubscriberState(token, mid)
            self._entries[key] = entry
        entry.count += 1
        if self._task is None or self._task.done():
            # Inherit only the app-scoped retirement permission (if active) while clearing any
            # transient per-request lease so the poller task never captures a dying lease.
            ctx = contextvars.copy_context()
            ctx.run(_retirement_lease.set, None)
            self._task = asyncio.create_task(self._loop(), context=ctx)
        return key, entry

    def unsubscribe(self, key: tuple[str, str]) -> None:
        entry = self._entries.get(key)
        if entry is None:
            return
        entry.count -= 1
        if entry.count <= 0:
            self._entries.pop(key, None)
        if not self._entries:
            if self._task is not None and not self._task.done():
                self._task.cancel()
            self._task = None
            if callable(self._on_idle):
                self._on_idle()

    def _poll_batch_sync(self, items: list[tuple[tuple[str, str], str, str]]):
        results = {}
        if self._batch_read is not None:
            lease_permitted = _retirement_permission.get() is not None
            if self._batch_accepts_scope_lease:
                # Single batch call where the reader opens & closes an isolated per-token
                # `retirement_read_operation(purpose='sse_snapshot')` for each tenant.
                self.batch_calls += 1
                req_pairs = [(token, mid) for _, token, mid in items]
                batch_out = None
                batch_error = None
                try:
                    candidate = self._batch_read(
                        req_pairs,
                        scope_lease=lambda: retirement_read_operation(purpose='sse_snapshot'),
                    )
                    if not isinstance(candidate, Mapping):
                        raise TypeError('batch_read must return a mapping')
                    batch_out = candidate
                except Exception as error:
                    batch_error = error
                    _timing_log.warning(
                        'RUN_EVENTS_BATCH_READ_FALLBACK items=%d error=%s',
                        len(items),
                        type(error).__name__,
                    )
                if batch_out is not None:
                    for key, token, mid in items:
                        raw = batch_out.get((token, mid))
                        if raw is None:
                            results[key] = KeyError('missing batch snapshot')
                        elif isinstance(raw, BaseException):
                            results[key] = raw
                        else:
                            try:
                                results[key] = _parse_snapshot_payload(raw)
                            except Exception as error:
                                results[key] = error
                    return results
                if self._read is None:
                    return {key: batch_error for key, _, _ in items}
            elif lease_permitted:
                # Custom batch_read without per-token scope_lease hook while a single-tenant
                # retirement lease is active: partition by token so each tenant gets its own
                # `retirement_read_operation(purpose='sse_snapshot')` and never collides on owner.
                by_token: dict[str, list[tuple[tuple[str, str], str, str]]] = {}
                for item in items:
                    by_token.setdefault(item[1], []).append(item)
                fallback_items = []
                for token, token_items in by_token.items():
                    self.batch_calls += 1
                    req_pairs = [(t, m) for _, t, m in token_items]
                    batch_out = None
                    batch_error = None
                    try:
                        with retirement_read_operation(purpose='sse_snapshot'):
                            candidate = self._batch_read(req_pairs)
                        if not isinstance(candidate, Mapping):
                            raise TypeError('batch_read must return a mapping')
                        batch_out = candidate
                    except Exception as error:
                        batch_error = error
                        _timing_log.warning(
                            'RUN_EVENTS_BATCH_READ_FALLBACK items=%d error=%s',
                            len(token_items),
                            type(error).__name__,
                        )
                    if batch_out is not None:
                        for key, t, m in token_items:
                            raw = batch_out.get((t, m))
                            if raw is None:
                                results[key] = KeyError('missing batch snapshot')
                            elif isinstance(raw, BaseException):
                                results[key] = raw
                            else:
                                try:
                                    results[key] = _parse_snapshot_payload(raw)
                                except Exception as error:
                                    results[key] = error
                    elif self._read is None:
                        for key, _, _ in token_items:
                            results[key] = batch_error
                    else:
                        fallback_items.extend(token_items)
                if not fallback_items:
                    return results
                items = fallback_items
            else:
                self.batch_calls += 1
                req_pairs = [(token, mid) for _, token, mid in items]
                batch_out = None
                batch_error = None
                try:
                    candidate = self._batch_read(req_pairs)
                    if not isinstance(candidate, Mapping):
                        raise TypeError('batch_read must return a mapping')
                    batch_out = candidate
                except Exception as error:
                    batch_error = error
                    _timing_log.warning(
                        'RUN_EVENTS_BATCH_READ_FALLBACK items=%d error=%s',
                        len(items),
                        type(error).__name__,
                    )
                if batch_out is not None:
                    for key, token, mid in items:
                        raw = batch_out.get((token, mid))
                        if raw is None:
                            results[key] = KeyError('missing batch snapshot')
                        elif isinstance(raw, BaseException):
                            results[key] = raw
                        else:
                            try:
                                results[key] = _parse_snapshot_payload(raw)
                            except Exception as error:
                                results[key] = error
                    return results
                if self._read is None:
                    return {key: batch_error for key, _, _ in items}
        for key, token, mid in items:
            self.single_calls += 1
            try:
                with retirement_read_operation(purpose='sse_snapshot'):
                    results[key] = _parse_snapshot_payload(self._read(token, mid))
            except Exception as error:
                results[key] = error
        return results

    async def _loop(self):
        try:
            while self._entries:
                await asyncio.sleep(self.poll_interval_seconds)
                if not self._entries:
                    return
                snapshot_items = [
                    (key, entry, entry.token, entry.mid)
                    for key, entry in list(self._entries.items())
                ]
                self.poll_cycles += 1
                try:
                    outcomes = await run_in_threadpool(
                        self._poll_batch_sync,
                        [(key, token, mid) for key, _, token, mid in snapshot_items],
                    )
                except Exception as fatal_error:
                    outcomes = {key: fatal_error for key, _, _, _ in snapshot_items}
                for key, expected_entry, _, _ in snapshot_items:
                    outcome = outcomes.get(key)
                    if outcome is None:
                        continue
                    entry = self._entries.get(key)
                    # Guard against unsubscribe + immediate re-subscribe while poll ran in threadpool.
                    if entry is None or entry is not expected_entry:
                        continue
                    if isinstance(outcome, BaseException):
                        entry.error = outcome
                    else:
                        entry.status, entry.text, entry.events = outcome
                        entry.error = None
                    entry.version += 1
                    ev = entry.event
                    entry.event = asyncio.Event()
                    ev.set()
        except asyncio.CancelledError:
            return

    async def wait_next(self, entry: _SubscriberState, last_version: int, *, timeout: float):
        if entry.version > last_version:
            return entry.version
        waiter = entry.event
        await asyncio.wait_for(waiter.wait(), timeout=max(timeout, 0.001))
        return entry.version


def register_run_events_route(app, reader=None, display_configuration=None, configuration=None, *,
                              travel_reader=None, legacy_reader=None):
    if configuration is not None and type(configuration) is not RunEventsConfiguration:
        raise ValueError('explicit RUN events configuration required')
    from .run_cancel_routes import register_run_cancel_route
    register_run_cancel_route(app, reader, display_configuration, configuration)

    loop_pollers: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

    def get_poller(read, source_obj, *, batch_attr='read_batch'):
        if configuration is None or not configuration.enable_batch_poller:
            return None
        batch_read = getattr(source_obj, batch_attr, None) if source_obj is not None else None
        if not callable(batch_read) and batch_attr != 'read_batch':
            # Only fall back to generic `read_batch` on custom stubs that do not distinguish travel vs legacy;
            # never call non-travel `DisplaySnapshotReader.read_batch` on /v2/run-events.
            from cj_run.display_snapshot import DisplaySnapshotReader
            if not isinstance(source_obj, DisplaySnapshotReader):
                batch_read = getattr(source_obj, 'read_batch', None) if source_obj is not None else None
        if not callable(batch_read):
            batch_read = getattr(read, batch_attr, None) or getattr(read, 'read_batch', None)
        if not callable(batch_read):
            return None
        loop = asyncio.get_running_loop()
        by_read = loop_pollers.setdefault(loop, {})
        # Key by stable (source_obj identity, underlying function, batch_attr) — never transient bound-method id(read)!
        owner = source_obj if source_obj is not None else getattr(read, '__self__', None)
        func = getattr(read, '__func__', read)
        poller_key = (id(owner) if owner is not None else None, id(func), batch_attr)
        poller = by_read.get(poller_key)
        if poller is None:
            def _drop_idle(table=by_read, pkey=poller_key):
                current = table.get(pkey)
                if current is not None and not current._entries:
                    table.pop(pkey, None)

            poller = RunEventsBatchPoller(
                configuration.poll_interval_seconds,
                read,
                batch_read=batch_read,
                on_idle=_drop_idle,
            )
            by_read[poller_key] = poller
        return poller

    def unavailable(request):
        return _error(request, 503, 'RUN_EVENTS_UNAVAILABLE', 'dependency', 'unknown', 'retry_safe_read')

    async def stream(request: Request, read, *, timing=False, source_obj=None, batch_attr='read_batch'):
        if read is None or configuration is None:
            return unavailable(request)
        token = _token(request)
        if token is None:
            return _error(request, 401, 'ACCESS_DENIED', 'access', 'failed', 'do_not_retry')
        try:
            mid = _query(request, ('message_id',))['message_id']
            if not mid.strip() or '\x00' in mid or len(mid.encode()) > display_configuration.max_message_id_bytes:
                raise ValueError('invalid message id')
            raw_offset = request.headers.get('last-event-id', '0')
            cursor_mode, offset = parse_event_cursor(raw_offset)
        except (ValueError, UnicodeError):
            return _error(request, 400, 'INVALID_INPUT', 'input', 'failed', 'do_not_retry')

        def snapshot():
            with retirement_read_operation(purpose='sse_snapshot'):
                return _parse_snapshot_payload(read(token, mid))

        try:
            initial_read = time.monotonic()
            status, text, seq_events = await run_in_threadpool(snapshot)
        except Exception as error:
            if timing:
                _timing_log.info('M4_SSE_INITIAL_TIMING request_id=%s elapsed_ms=%.3f outcome=%s',
                                 request.state.request_id, (time.monotonic() - initial_read) * 1000, type(error).__name__)
            # Same withholding as /v1/run-display: absent, foreign and unavailable look alike.
            return unavailable(request)
        if timing:
            _timing_log.info('M4_SSE_INITIAL_TIMING request_id=%s elapsed_ms=%.3f outcome=read',
                             request.state.request_id, (time.monotonic() - initial_read) * 1000)

        def _valid_seq_events(raw_events):
            if not isinstance(raw_events, list):
                return []
            parsed = []
            for ev in raw_events:
                if not isinstance(ev, dict) or 'seq' not in ev:
                    continue
                raw_seq = ev['seq']
                if isinstance(raw_seq, bool):
                    continue
                try:
                    ev_seq = int(raw_seq)
                except (TypeError, ValueError):
                    continue
                if ev_seq >= 1:
                    parsed.append((ev_seq, ev))
            parsed.sort(key=lambda pair: pair[0])
            return parsed

        if cursor_mode == 'bytes':
            if offset > len(text):
                return _error(request, 409, 'RESYNC_REQUIRED', 'input', 'failed', 'retry_safe_read')
            try:
                text[offset:].decode('utf-8')
            except UnicodeDecodeError:
                return _error(request, 400, 'INVALID_INPUT', 'input', 'failed', 'do_not_retry')
        else:
            if seq_events is None:
                # Legacy byte-only snapshots carry no sequence index; resume > 0 must resync cleanly (409).
                if offset > 0:
                    return _error(request, 409, 'RESYNC_REQUIRED', 'input', 'failed', 'retry_safe_read')
            else:
                sorted_initial = _valid_seq_events(seq_events)
                max_seq = sorted_initial[-1][0] if sorted_initial else 0
                if offset > max_seq:
                    return _error(request, 409, 'RESYNC_REQUIRED', 'input', 'failed', 'retry_safe_read')

        poller = get_poller(read, source_obj, batch_attr=batch_attr)

        async def events():
            nonlocal status, text, seq_events
            sent, last_status = (offset if cursor_mode == 'bytes' else 0), None
            last_seq = offset if cursor_mode == 'seq' else 0
            missed_poll = False
            deadline = time.monotonic() + configuration.max_stream_seconds
            sub_key = None
            sub_entry = None
            seen_version = 0
            if poller is not None and status not in TERMINAL:
                sub_key, sub_entry = poller.subscribe(token, mid)
                seen_version = sub_entry.version
            try:
                while True:
                    if cursor_mode == 'seq' and isinstance(seq_events, list):
                        batch_max_seq = last_seq
                        emitted_matching_status = False
                        for ev_seq, item in _valid_seq_events(seq_events):
                            if ev_seq > last_seq:
                                ev_name = item.get('event', 'delta')
                                ev_data = item.get('data', {})
                                yield _sse(ev_name, ev_data, f'seq:{ev_seq}')
                                if ev_seq > batch_max_seq:
                                    batch_max_seq = ev_seq
                                if ev_name == 'status' and isinstance(ev_data, dict) and ev_data.get('status') == status:
                                    emitted_matching_status = True
                        last_seq = batch_max_seq
                        if status != last_status:
                            if not emitted_matching_status:
                                yield _sse('status', {'status': status}, f'seq:{last_seq}')
                            last_status = status
                    else:
                        if len(text) > sent:
                            ev_id = len(text) if cursor_mode == 'bytes' else f'seq:{last_seq + 1}'
                            if cursor_mode == 'seq':
                                last_seq += 1
                            yield _sse('delta', {'text': text[sent:].decode('utf-8')}, ev_id)
                            sent = len(text)
                        if status != last_status:
                            ev_id = sent if cursor_mode == 'bytes' else f'seq:{last_seq}'
                            yield _sse('status', {'status': status}, ev_id)
                            last_status = status
                    if status in TERMINAL or time.monotonic() >= deadline or await request.is_disconnected():
                        return
                    poll_started = time.monotonic()
                    try:
                        if poller is not None and sub_entry is not None:
                            remaining = max(deadline - time.monotonic(), 0.001)
                            try:
                                seen_version = await poller.wait_next(sub_entry, seen_version, timeout=remaining)
                            except asyncio.TimeoutError:
                                return
                            if sub_entry.error is not None:
                                raise sub_entry.error
                            status, text, seq_events = sub_entry.status, sub_entry.text, sub_entry.events
                        else:
                            await asyncio.sleep(configuration.poll_interval_seconds)
                            status, text, seq_events = await run_in_threadpool(snapshot)
                        missed_poll = False
                    except Exception as error:
                        if timing:
                            _timing_log.info('M4_SSE_POLL_TIMING request_id=%s elapsed_ms=%.3f outcome=%s',
                                             request.state.request_id, (time.monotonic() - poll_started) * 1000, type(error).__name__)
                        if isinstance(error, (RunSnapshotAdvanced, RunScopeBusy)) and not missed_poll:
                            # The failed projection returned no bytes. The next normal
                            # poll checks the same bearer, owner and original again.
                            missed_poll = True
                            continue
                        err_id = sent if cursor_mode == 'bytes' else f'seq:{last_seq}'
                        yield _sse('status', {'status': 'unavailable'}, err_id)
                        return
            finally:
                if poller is not None and sub_key is not None:
                    poller.unsubscribe(sub_key)

        return StreamingResponse(events(), media_type='text/event-stream',
                                 headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    @app.get('/v1/run-events')
    async def legacy_events(request: Request):
        source = legacy_reader if legacy_reader is not None else reader
        return await stream(request, source.read if source is not None else None,
                            timing=legacy_reader is not None, source_obj=source)

    @app.get('/v2/run-events')
    async def travel_events(request: Request):
        return await stream(request, travel_reader.read_travel_events if travel_reader is not None else None,
                            timing=True, source_obj=travel_reader, batch_attr='read_travel_events_batch')
