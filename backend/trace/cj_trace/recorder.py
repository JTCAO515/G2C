"""Per-RUN trace recorder (#2646): switch, call capture, and the background writer.

Nothing here may change what a traveler gets. Every entry point is best effort: a tracing failure is counted and
logged as a content-free LIO_TRACE_* line on cj_usage.audit, never raised into the RUN. The request path only
copies references (input bytes, output chunks) and puts one dict on a bounded queue; de-identification
(cj_trace.redact) and the database write happen on the writer thread.

Switch (worker only). It is read from the process environment on every call, so tests and an in-process change
take effect at once; in Hong Kong a new value in worker.env takes effect when the worker restarts.
  CJ_LIO_TRACE                '1' traces the accounts below; absent or '0' traces nothing; anything else is off
                              and logs LIO_TRACE_SWITCH_INVALID.
  CJ_LIO_TRACE_SUBJECTS_JSON  a JSON list of invited subjects, or exactly `all`. Absent or empty traces nobody.
"""
from dataclasses import dataclass, field
import hashlib
import json
import logging
import os
import queue
import threading
import time

from . import redact

SWITCH = 'CJ_LIO_TRACE'
SUBJECTS = 'CJ_LIO_TRACE_SUBJECTS_JSON'
EVERYONE = 'all'
KINDS = ('model', 'tool', 'memory', 'check', 'note')
# Names from the build-100 chain start with one of these: registration ids '<kind>.harness.*', and 'harness.*' for
# record() names (checks, notes). cj_trace.declare_new_chain adds more.
_NEW_CHAIN_PREFIXES = ['harness.', 'model.harness.', 'tool.harness.', 'memory.harness.']
STORED_LIMIT = 1_500_000
PURGE_INTERVAL_SECONDS = 3600
QUEUE_BYTES = 64 * 1024 * 1024       # a full queue drops rows; so does one holding more than this

_audit = logging.getLogger('cj_usage.audit')
_lock = threading.Lock()
_installed = None          # (sink, scope_of)
_subjects_cache = (None, frozenset())
_warned = set()


def _warn_once(code, **fields):
    key = (code, tuple(sorted(fields.items())))
    if key in _warned:
        return
    _warned.add(key)
    _audit.warning(code + ''.join(f' {k}={v}' for k, v in sorted(fields.items())))


def install(sink, scope_of):
    """Called once by the worker host. `scope_of(subject)` maps an invited subject to its message scope."""
    global _installed
    with _lock:
        _installed = (sink, scope_of)


def uninstall():
    global _installed, _subjects_cache
    with _lock:
        _installed, _subjects_cache = None, (None, frozenset())
        _warned.clear()


_FLOORS = {}      # run_id -> the newest erasure action epoch seen when the RUN began (#2731), bounded
_FLOOR_SCOPES = {}  # run_id -> the account that floor belongs to (a run id is only unique within an account)
_FLOORS_MAX = 4096


def run_floor(binding, epoch):
    """The worker, before it reads any context for a RUN, says how new the account's newest erased memory action was. The
    writer of the RUN's rows (PgSink._insert) drops rows of a RUN older than an erasure that happened since. Returns True
    when the floor is kept, False for an unusable epoch (the caller must then `block_run`). A RUN seen again keeps the
    larger floor (epochs only grow; a later read is the newer attempt's, a smaller one is a stale read and is ignored).
    Rows carry the floor noted when they were recorded, so older rows are not affected."""
    if type(epoch) is not int or epoch < 0:
        return False
    with _lock:
        earlier = _FLOORS.pop(binding.run_id, None)
        if _FLOOR_SCOPES.get(binding.run_id) != binding.scope:
            earlier = None      # a run id of another account is not this run
        _FLOORS[binding.run_id] = epoch if earlier is None else max(earlier, epoch)
        _FLOOR_SCOPES[binding.run_id] = binding.scope
        while len(_FLOORS) > _FLOORS_MAX:
            _FLOOR_SCOPES.pop(next(iter(_FLOORS)), None)
            _FLOORS.pop(next(iter(_FLOORS)))
    return True


_BLOCKED = {}     # (account, run_id) -> reason code: the RUN writes no trace rows at all (#2731, fail closed), bounded


def block_run(binding, code):
    """The floor of this RUN could not be read. Without it an old trace row could outlive an erasure, so this RUN records
    nothing: `begin` and `record` return as if the account were not traced. Only the reason code is logged, never content."""
    with _lock:
        _BLOCKED.pop((binding.scope, binding.run_id), None)
        _BLOCKED[(binding.scope, binding.run_id)] = code
        while len(_BLOCKED) > _FLOORS_MAX:
            _BLOCKED.pop(next(iter(_BLOCKED)))
    _audit.warning('LIO_TRACE_RUN_BLOCKED run_id=%s code=%s', binding.run_id, code)


def run_blocked(run_id, scope):
    return (scope, run_id) in _BLOCKED


def floor_of(run_id, scope=None):
    """The floor noted for this RUN; with `scope`, only if it was noted for that account."""
    if scope is not None and _FLOOR_SCOPES.get(run_id) != scope:
        return None
    return _FLOORS.get(run_id)


def installed_sink():
    current = _installed
    return None if current is None else current[0]


def declare_new_chain(prefix):
    """Registration ids starting with `prefix` are recorded as chain 'new' (M line, build 100)."""
    if type(prefix) is not str or not prefix.endswith('.') or prefix in _NEW_CHAIN_PREFIXES:
        return
    _NEW_CHAIN_PREFIXES.append(prefix)


def chain_of(name):
    return 'new' if any(name.startswith(p) for p in _NEW_CHAIN_PREFIXES) else 'old'


def traced_scope(scope):
    """True only while the switch is '1' and the subject list names this account (or is `all`)."""
    global _subjects_cache
    current = _installed
    if current is None or type(scope) is not str:
        return False
    value = os.environ.get(SWITCH, '0')
    if value not in ('0', '1'):
        _warn_once('LIO_TRACE_SWITCH_INVALID', value_length=len(value))
        return False
    if value == '0':
        return False
    raw = os.environ.get(SUBJECTS)
    if raw is None or not raw.strip():
        return False
    if raw == EVERYONE:
        return True
    cached_raw, scopes = _subjects_cache
    if raw != cached_raw:
        try:
            subjects = json.loads(raw)
            if (type(subjects) is not list or len(set(subjects)) != len(subjects)
                    or any(type(s) is not str or not s for s in subjects)):
                raise ValueError
            scopes = frozenset(current[1](s) for s in subjects)
        except Exception:
            _warn_once('LIO_TRACE_SUBJECTS_UNREADABLE')
            scopes = frozenset()
        _subjects_cache = (raw, scopes)
    return scope in scopes


@dataclass(eq=False)
class Call:
    scope: str
    run_id: str
    conversation_id: str
    message_id: str
    kind: str
    name: str
    attempt_id: str | None
    raw: bytes = field(repr=False)            # not de-identified yet: never in a repr or a log line
    started_at: float = field(default_factory=time.time)
    started: float = field(default_factory=time.monotonic)
    chunks: list = field(default_factory=list, repr=False)
    first_chunk_ms: int | None = None
    usage: dict = field(default_factory=dict)


def begin(binding, *, kind, name, raw, step=None, attempt_id=None):
    """A Call for this registered exit, or None when this account is not traced. Never raises.

    `step` (the Meter operation) is read only for a traced account: its command's attempt id links the row to
    the usage journal.
    """
    try:
        if _installed is None or kind not in KINDS or not traced_scope(binding.scope) or run_blocked(binding.run_id, binding.scope):
            return None
        if attempt_id is None and step is not None:
            attempt_id = step.command.attempt_id
        return Call(binding.scope, binding.run_id, binding.conversation_id, binding.message_id, kind, name,
                    attempt_id, bytes(raw))
    except Exception as error:
        _warn_once('LIO_TRACE_BEGIN_FAILED', reason=type(error).__name__)
        return None


def observe(call, stream):
    """Pass every chunk of `stream` through unchanged, keeping a copy of the text, then hand the Call over."""
    status = 'incomplete'
    stream = iter(stream)
    try:
        for chunk in stream:
            if type(chunk) is str and chunk:
                if call.first_chunk_ms is None:
                    call.first_chunk_ms = int((time.monotonic() - call.started) * 1000)
                call.chunks.append(chunk)
            yield chunk
        status = 'ok'
    except GeneratorExit:
        status = 'closed'
        raise
    except BaseException as error:
        status = 'error:' + type(error).__name__
        raise
    finally:
        try:
            close = getattr(stream, 'close', None)
            if close is not None:
                close()
        finally:
            _finish(call, status)


USAGE_KEYS = ('input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens')


def attach_usage(call, **usage):
    """Token counts for a traced call, as the supplier reported them: input_tokens, output_tokens, cached_tokens
    (cache hits within the input), reasoning_tokens (thinking within the output). `call` is the Call that
    begin() returned (or None: nothing happens); call it before the stream ends. Never raises."""
    try:
        if call is not None:
            call.usage.update({k: v for k, v in usage.items() if k in USAGE_KEYS})
    except Exception as error:
        _warn_once('LIO_TRACE_USAGE_FAILED', reason=type(error).__name__)


def _tokens(usage, key):
    value = (usage or {}).get(key)
    return value if type(value) is int and 0 <= value <= 100_000_000 else None


def _finish(call, status):
    try:
        current = _installed
        if current is None:
            return
        output = ''.join(call.chunks)
        current[0].submit(dict(
            scope=call.scope, run_id=call.run_id, conversation_id=call.conversation_id, message_id=call.message_id,
            chain=chain_of(call.name), kind=call.kind, name=call.name, attempt_id=call.attempt_id, status=status,
            started_at=call.started_at, duration_ms=min(int((time.monotonic() - call.started) * 1000), 3600000),
            floor=floor_of(call.run_id, call.scope),
            input=call.raw, output=output if output else None, usage=dict(call.usage),
            meta=dict(input_bytes=len(call.raw), input_sha256=hashlib.sha256(call.raw).hexdigest(),
                      output_chars=len(output), chunks=len(call.chunks), first_chunk_ms=call.first_chunk_ms)))
    except Exception as error:
        _warn_once('LIO_TRACE_FINISH_FAILED', reason=type(error).__name__)


def record(binding, kind, name, *, input=None, output=None, status='ok', meta=None, usage=None):
    """One line for anything that is not a registered exit: a check result, a context note, a decision.

    `input`/`output` are JSON-able values (de-identified before storage). `status` e.g. 'ok', 'pass', 'fail'.
    Example (M line, after a validator):  cj_trace.record(binding, 'check', 'harness.facts', input=claims,
    output=verdict, status='pass' if verdict.ok else 'fail')
    `usage` takes the same token keys as attach_usage (for a model call recorded this way).
    """
    try:
        current = _installed
        if current is None or kind not in KINDS or not traced_scope(binding.scope) or run_blocked(binding.run_id, binding.scope):
            return
        current[0].submit(dict(
            scope=binding.scope, run_id=binding.run_id, conversation_id=binding.conversation_id,
            message_id=binding.message_id, chain=chain_of(name), kind=kind, name=name, attempt_id=None,
            status=status, started_at=time.time(), duration_ms=None, input=input, output=output,
            floor=floor_of(binding.run_id, binding.scope),
            meta=dict(meta or {}), usage=dict(usage or {})))
    except Exception as error:
        _warn_once('LIO_TRACE_RECORD_FAILED', reason=type(error).__name__)


def _prepare(item):
    """Writer thread: one queued dict -> the row values, de-identified and bounded."""
    counts = redact.Counts()
    raw = item['input']
    if isinstance(raw, (bytes, bytearray)):
        value = redact.redact_bytes(raw, counts)
    else:
        value = redact.redact_value({} if raw is None else raw, counts)
    output = item['output']
    if isinstance(output, str):
        output = redact.redact_bytes(output, counts)
    elif output is not None:
        output = redact.redact_value(output, counts)
    meta = dict(item['meta'], redacted=dict(counts))

    def bounded(v):
        text = json.dumps(v, ensure_ascii=False)     # redact already dropped NUL characters
        if len(text.encode('utf-8')) > STORED_LIMIT:
            meta['truncated'] = True
            text = json.dumps(dict(truncated=True, head=text[:STORED_LIMIT // 4]), ensure_ascii=False)
        return text
    return (item['scope'], item['run_id'], item['conversation_id'], item['message_id'], item['chain'], item['kind'],
            item['name'], item['attempt_id'], item['status'], item['started_at'], item['duration_ms'],
            *(_tokens(item.get('usage'), key) for key in USAGE_KEYS), bounded(value), None if output is None else bounded(output), json.dumps(meta), redact.VERSION)


INSERT = ('INSERT INTO cj_lio_turn_trace(scope,run_id,conversation_id,message_id,chain,kind,name,attempt_id,status,'
          'started_at,duration_ms,input_tokens,output_tokens,cached_tokens,reasoning_tokens,input,output,meta,redaction) '
          'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)')
LOCK_WAIT = "SET LOCAL lock_timeout='5s'"
LOCK_MEMORY_SCOPE = 'SELECT 1 FROM cj_memory_scope WHERE scope=%s FOR SHARE'
NEWEST_ERASURE = "SELECT COALESCE(MAX(scope_epoch),0) FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='action'"
# The runtime role holds no DELETE: purge and erasure blank the content; the database stamps erased_at.
BLANK = "UPDATE cj_lio_turn_trace SET input='{}',output=NULL,meta='{}' WHERE erased_at IS NULL AND "
PURGE = (BLANK + 'id IN (SELECT id FROM cj_lio_turn_trace WHERE erased_at IS NULL AND expires_at<clock_timestamp() '
         'ORDER BY expires_at LIMIT 1000)')
ERASE = BLANK + "scope=nullif(current_setting('cj.message_scope',true),'')"


class PgSink:
    """Bounded queue + one daemon writer thread over the worker's runtime database (cj_m1_runtime).

    Each row is written in a transaction bound to its own account (database.connect(scope)), so the table's
    RLS insert policy holds. A full queue (`capacity` rows or QUEUE_BYTES) drops the row (LIO_TRACE_DROPPED); a
    failed write is retried row by row and a row that still fails is dropped (LIO_TRACE_WRITE_FAILED
    reason=<exception class>). Neither ever reaches the RUN. With `purge_scope`, the same thread also deletes
    expired rows once an hour (through that account's connection), so the worker loop never waits on it.
    """
    def __init__(self, database, *, capacity=1024, batch=32, clock=time.monotonic, purge_scope=None,
                 max_bytes=QUEUE_BYTES):
        self.database, self.batch, self.clock = database, batch, clock
        self.purge_scope, self.max_bytes = purge_scope, max_bytes
        self.queue = queue.Queue(maxsize=capacity)
        self.dropped = self.written = self.failed = self.stale = 0
        self.queued_bytes = 0
        self._bytes_lock = threading.Lock()
        self._thread = None
        self._start_lock = threading.Lock()
        self._next_purge = 0.0

    @staticmethod
    def _size(item):
        size = 0
        for key in ('input', 'output'):
            value = item.get(key)
            if isinstance(value, (bytes, bytearray, str)):
                size += len(value)
            elif value is not None:
                size += 1024                  # record() values are small JSON; counted roughly
        return size

    def submit(self, item):
        self._ensure_thread()
        size = self._size(item)
        with self._bytes_lock:
            full = self.queued_bytes + size > self.max_bytes
            if not full:
                self.queued_bytes += size
        if not full:
            try:
                self.queue.put_nowait(item)
                return
            except queue.Full:
                with self._bytes_lock:
                    self.queued_bytes -= size
        self.dropped += 1
        if self.dropped in (1, 10, 100) or self.dropped % 1000 == 0:
            _audit.warning('LIO_TRACE_DROPPED count=%d', self.dropped)

    def start(self):
        """Start the writer now (the worker host calls this so the hourly purge runs before any row is traced)."""
        self._ensure_thread()

    def _ensure_thread(self):
        if self._thread is not None:
            return
        with self._start_lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='g2c-lio-trace', daemon=True)
                self._thread.start()

    def _take(self, timeout):
        item = self.queue.get(timeout=timeout)
        with self._bytes_lock:
            self.queued_bytes -= self._size(item)
        return item

    def _run(self):
        while True:
            self.step(timeout=60)

    def step(self, timeout=None):
        """One writer-thread step: purge when due, then write what is queued (waiting up to `timeout`)."""
        if self.purge_scope is not None:
            self.maintain(self.purge_scope)
        try:
            items = [self._take(timeout)] if timeout is not None else []
        except queue.Empty:
            return
        while len(items) < self.batch:
            try:
                items.append(self._take_nowait())
            except queue.Empty:
                break
        if items:
            self.write(items)

    def _take_nowait(self):
        item = self.queue.get_nowait()
        with self._bytes_lock:
            self.queued_bytes -= self._size(item)
        return item

    def write(self, items):
        """Write queued items now (the thread's step; tests call it directly)."""
        by_scope = {}
        for item in items:
            by_scope.setdefault(item['scope'], []).append(item)
        for scope, group in by_scope.items():
            rows, floors = [], []
            for item in group:
                try:
                    rows.append(_prepare(item))
                    floors.append(item.get('floor'))
                except Exception as error:
                    self._failed(error, 1)
            if not self._insert(scope, rows, floors) and len(rows) > 1:
                for row, floor in zip(rows, floors):    # one bad row must not take the rest of the batch with it
                    self._insert(scope, [row], [floor])

    def _insert(self, scope, rows, floors=None):
        """Write rows of one account. A row whose RUN began (floor) before a memory erasure action of this account
        is dropped (#2731): its content may carry the erased item. The check takes the memory-scope row FOR SHARE
        first, so an erasure either committed before it (seen, row dropped) or waits for this write (and the row
        then goes through the erasure's own blanking). A row without a floor is written as before."""
        if not rows:
            return True
        floors = floors if floors is not None else [None] * len(rows)
        try:
            with self.database.connect(scope) as connection, connection.cursor() as cursor:
                keep = rows
                if any(floor is not None for floor in floors):
                    cursor.execute(LOCK_WAIT)        # a stuck erasure fails this write (closed), not the queue forever
                    cursor.execute(LOCK_MEMORY_SCOPE, (scope,))
                    cursor.fetchone()                # no scope row: nothing was ever erased; the read below still runs
                    cursor.execute(NEWEST_ERASURE, (hashlib.sha256(scope.encode()).hexdigest(),))
                    newest = cursor.fetchone()[0]
                    keep = [row for row, floor in zip(rows, floors) if floor is None or floor >= newest]
                if keep:
                    cursor.executemany(INSERT, keep)
        except Exception as error:
            if len(rows) == 1:
                self._failed(error, 1)
            return False
        self.written += len(keep)
        if len(keep) != len(rows):
            self.stale += len(rows) - len(keep)
            _audit.warning('LIO_TRACE_STALE_DROPPED rows=%d', len(rows) - len(keep))
        return True

    def _failed(self, error, count):
        self.failed += count
        _audit.warning('LIO_TRACE_WRITE_FAILED reason=%s rows=%d', type(error).__name__, count)

    def purge(self, scope):
        """Blank expired rows of every account through one runtime connection; returns how many."""
        total = 0
        with self.database.connect(scope) as connection:
            for _ in range(100):
                deleted = connection.execute(PURGE).rowcount
                total += deleted
                if deleted < 1000:
                    break
        return total

    def maintain(self, scope):
        """Hourly purge (runs whether or not the switch is on). Never raises."""
        now = self.clock()
        if now < self._next_purge:
            return None
        self._next_purge = now + PURGE_INTERVAL_SECONDS
        try:
            deleted = self.purge(scope)
        except Exception as error:
            _audit.warning('LIO_TRACE_PURGE_FAILED reason=%s', type(error).__name__)
            return None
        if deleted:
            _audit.info('LIO_TRACE_PURGED rows=%d', deleted)
        return deleted


def erase_scope(cursor):
    """Blank every trace row of the account bound to `cursor` (cj.message_scope), inside the caller's transaction.

    For erasure paths that must also clear de-identified copies (e.g. a traveler deleting a memory item):
    one line in that transaction. Returns the number of rows blanked.
    """
    cursor.execute(ERASE)
    return cursor.rowcount
