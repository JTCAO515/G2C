"""Injected DB-API repository. No DSN, connection creation, auth or dispatch."""
from cj_strict_json import compact
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import hashlib
import logging
from psycopg.errors import LockNotAvailable
from .core import Binding, State, Event, Cursor, Conflict, Denied, ResyncRequired, WorkerOwnershipLost, advance, page
from .usage_binding import UsageBinding


class RecoveryReadUnavailable(Exception):
    """Strict read cleanup failed; no recovered value may be published."""


class RunScopeBusy(LockNotAvailable):
    """The RUN scope lock statement timed out before any RUN state was read."""


class CommitUnknown(Exception):
    """Commit may have happened. Query original binding; never blind retry."""


@dataclass(frozen=True)
class Recovery:
    state: State
    cursor: Cursor
    action: str


@dataclass(frozen=True)
class JobCursor:
    """B job SQL only; no legacy MESSAGE-run accept/get/put methods."""
    cur: object
    scope: str
    epoch: str


class Repository:
    def __init__(self, connect, scope, *, expires_at, statement_timeout_ms, lock_timeout_ms, connect_worker=None):
        if connect is None or type(scope) is not str or not scope.strip():
            raise ValueError('trusted scope and connection factory required')
        if not isinstance(expires_at, datetime) or expires_at.tzinfo is None or expires_at.utcoffset() is None:
            raise ValueError('explicit timezone-aware expiry required')
        for n in (statement_timeout_ms, lock_timeout_ms):
            if type(n) is not int or not 1 <= n <= 2147483647:
                raise ValueError('explicit positive timeout required')
        self.connect, self.scope, self.expires_at = connect, scope, expires_at
        self.connect_worker = connect_worker
        self.statement_timeout_ms, self.lock_timeout_ms = statement_timeout_ms, lock_timeout_ms

    def snapshot_optional(self,binding):
        """Original history may precede RUN acceptance; failure is never absence."""
        with self.transaction(require_clean_close=True) as tx:
            return None if tx._record(binding) is None else tx.get(binding)

    def lio_timeline(self, bindings):
        """Display retained Lio originals already resolved by the MESSAGE boundary."""
        with self._transaction(require_clean_close=True, scope_lock=False, display_snapshot=True) as tx:
            snapshots = []
            for binding in bindings:
                row = tx._record(binding, lock=False)
                if row is None:
                    snapshots.append((None, False))
                    continue
                state = tx._read_state(binding, row, retained=True)
                expired = row[6] is not True and state.status in ('queued', 'running')
                snapshots.append((state, expired))
            return snapshots

    @contextmanager
    def worker_lease(self, binding):
        """One physical-session owner per chat; no row lock is held across the run.

        This connection is dedicated until close. Transaction poolers cannot supply
        this contract. LOCAL scope bindings end after setup, while the advisory
        lock remains until explicit release or process/session death.
        """
        if binding.scope != self.scope: raise Denied('scope unavailable')
        raw = b'CJ-RUN-WORKER-LEASE@1\x00' + compact(binding.chat, allow_nan=True)
        unsigned = int.from_bytes(hashlib.sha256(raw).digest()[:8], 'big')
        key = unsigned if unsigned < 1 << 63 else unsigned - (1 << 64)
        high, low = unsigned >> 32, unsigned & 0xffffffff
        connect = self.connect if self.connect_worker is None else self.connect_worker
        conn = connect()
        cur = None; acquired = False; active = False; failed = False
        def budget():
            cur.execute("SELECT set_config('statement_timeout',%s,true), set_config('lock_timeout',%s,true)",
                        (str(self.statement_timeout_ms), str(self.lock_timeout_ms)))
        try:
            try:
                if conn.autocommit: raise WorkerOwnershipLost('autocommit lease unavailable')
                cur = conn.cursor()
                cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                # Audit the initial physical session before the trusted scope
                # binder installs its transaction-scoped release barrier.
                cur.execute("SELECT count(*) FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory' AND granted")
                if cur.fetchone()[0] != 0: raise WorkerOwnershipLost('dirty worker session')
                bind_scope = getattr(conn, 'bind_scope', None)  # existing scoped DB-API extension
                if bind_scope is not None: bind_scope(cur)
                budget()
                cur.execute('SELECT active FROM cj_run_scope WHERE scope=%s', (self.scope,))
                row = cur.fetchone()
                if row is None or row[0] is not True: raise Denied('scope unavailable')
                cur.execute('SELECT pg_backend_pid(), pg_try_advisory_lock(%s)', (key,))
                pid, acquired = cur.fetchone()
                conn.commit()
                active = acquired
            except (Denied, WorkerOwnershipLost): raise
            except Exception: raise WorkerOwnershipLost('worker ownership unavailable') from None

            def check():
                if not active: raise WorkerOwnershipLost('worker ownership ended')
                try:
                    budget()
                    cur.execute("""SELECT pg_backend_pid(), EXISTS (
                        SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
                        AND granted AND mode='ExclusiveLock' AND objsubid=1
                        AND classid::bigint=%s AND objid::bigint=%s)""", (high, low))
                    owned = cur.fetchone()
                    conn.commit()
                    if owned != (pid, True): raise WorkerOwnershipLost('worker session changed')
                except WorkerOwnershipLost: raise
                except Exception: raise WorkerOwnershipLost('worker ownership unavailable') from None
            if acquired: check()
            yield check if acquired else None
        except BaseException:
            failed = True
            raise
        finally:
            active = False
            cleanup_error = None
            try:
                conn.rollback()
                if acquired and cur is not None:
                    budget()
                    cur.execute('SELECT pg_advisory_unlock(%s)', (key,))
                    released = cur.fetchone()[0]
                    conn.commit()
                    if released is not True: raise WorkerOwnershipLost('worker release unavailable')
            except BaseException as exc: cleanup_error = exc
            for close in ([cur.close] if cur is not None else []) + [conn.close]:
                try: close()
                except BaseException as exc:
                    if cleanup_error is None: cleanup_error = exc
            if cleanup_error is not None:
                if not failed: raise WorkerOwnershipLost('worker release unavailable') from None
                try: logging.getLogger(__name__).warning('run_worker_lease_cleanup_failed')
                except BaseException: pass

    def transaction(self, *, require_clean_close=False, borrowed_connection=None, validate_connection=None):
        return self._transaction(require_clean_close=require_clean_close,scope_lock=True,
                                 borrowed_connection=borrowed_connection,validate_connection=validate_connection)

    def job_transaction(self, *, require_clean_close=False,background_protocol=None):
        # Job rows have their own locks/physical lease. Taking the shared RUN
        # scope before MESSAGE/MEMORY would invert the protected source order.
        return self._transaction(require_clean_close=require_clean_close,scope_lock=False,background_protocol=background_protocol)

    @contextmanager
    def _transaction(self, *, require_clean_close,scope_lock,background_protocol=None,
                     borrowed_connection=None,validate_connection=None,display_snapshot=False):
        conn = self.connect() if borrowed_connection is None else borrowed_connection
        cur = None
        outcome = 'setup_failed'
        cleanup_error = None

        def cleanup(action, stage):
            nonlocal cleanup_error
            try:
                action()
            except BaseException as exc:
                if cleanup_error is None:
                    cleanup_error = exc
                try:
                    logging.getLogger(__name__).warning('run_cleanup_failed stage=%s outcome=%s', stage, outcome)
                except BaseException:
                    pass

        try:
            if conn.autocommit:
                raise ValueError('autocommit forbidden')
            cur = conn.cursor()
            try:
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
                            if display_snapshot else 'SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                bind_scope = getattr(conn, 'bind_scope', None)
                if bind_scope is not None:
                    bind_scope(cur)
                if validate_connection is not None:
                    validate_connection(cur)
                if background_protocol is not None:
                    cur.execute("SELECT set_config('cj.background_protocol',%s,true)",(background_protocol,))
                cur.execute("SELECT set_config('statement_timeout',%s,true), set_config('lock_timeout',%s,true)",
                            (str(self.statement_timeout_ms), str(self.lock_timeout_ms)))
                try:
                    cur.execute('SELECT epoch,active FROM cj_run_scope WHERE scope=%s'+(' FOR UPDATE' if scope_lock else ''), (self.scope,))
                except LockNotAvailable as error:
                    if scope_lock:
                        raise RunScopeBusy(*error.args) from error
                    raise
                row = cur.fetchone()
                if row is None or row[1] is not True:
                    raise Denied('scope unavailable')
                if scope_lock or display_snapshot:
                    yield Transaction(cur, self.scope, row[0], self.expires_at)
                else:
                    yield JobCursor(cur, self.scope, row[0])
            except BaseException:
                outcome = 'body_failed'
                cleanup(conn.rollback, 'rollback')
                raise
            else:
                outcome = 'commit_unknown'
                try:
                    conn.commit()
                except Exception as exc:
                    raise CommitUnknown() from exc
                outcome = 'committed'
        finally:
            if cur is not None:
                cleanup(cur.close, 'cursor_close')
            if borrowed_connection is None or outcome != 'committed' or cleanup_error is not None:
                cleanup(conn.close, 'connection_close')
        if require_clean_close and cleanup_error is not None:
            if not isinstance(cleanup_error, Exception):
                raise cleanup_error
            raise RecoveryReadUnavailable('RUN read cleanup failed') from None

    def recover(self, binding, *, require_clean_close=False, borrowed_connection=None, validate_connection=None):
        """Deterministic original-run read, never a worker execution authorization."""
        if borrowed_connection is not None:
            transaction = self.transaction(require_clean_close=require_clean_close, borrowed_connection=borrowed_connection,
                                           validate_connection=validate_connection)
        else:
            transaction = self.transaction(require_clean_close=True) if require_clean_close else self.transaction()
        with transaction as tx:
            state = tx.get(binding)
            result = Recovery(state, Cursor(binding, tx.epoch, state.sequence, 0),
                              'query_only' if state.status in {'running', 'unknown'} else
                              'queued_no_dispatch' if state.status == 'queued' else 'terminal')
        return result

    def recover_many(self, bindings, *, require_clean_close=False, borrowed_connection=None, validate_connection=None):
        """Recover multiple bindings belonging to this repository's scope inside a single transaction.

        Uses per-binding SQL SAVEPOINTs on PostgreSQL cursors so a single binding's SQL or domain error
        cannot poison the transaction for sibling bindings. Returns `{binding: Recovery | Exception}`.
        """
        items = list(dict.fromkeys(bindings))
        if not items:
            return {}
        if any(binding.scope != self.scope for binding in items):
            raise Denied('scope unavailable')
        if borrowed_connection is not None:
            transaction = self.transaction(require_clean_close=require_clean_close,
                                           borrowed_connection=borrowed_connection,
                                           validate_connection=validate_connection)
        else:
            transaction = self.transaction(require_clean_close=True) if require_clean_close else self.transaction()
        results = {}
        with transaction as tx:
            cur = getattr(tx, 'cur', None)
            use_savepoint = cur is not None and callable(getattr(cur, 'execute', None))
            for idx, binding in enumerate(items):
                sp = f'cj_recover_many_{idx}'
                if use_savepoint:
                    cur.execute(f'SAVEPOINT {sp}')
                try:
                    state = tx.get(binding)
                    results[binding] = Recovery(
                        state,
                        Cursor(binding, tx.epoch, state.sequence, 0),
                        'query_only' if state.status in {'running', 'unknown'} else
                        'queued_no_dispatch' if state.status == 'queued' else 'terminal',
                    )
                except Exception as error:
                    if use_savepoint:
                        cur.execute(f'ROLLBACK TO SAVEPOINT {sp}')
                        cur.execute(f'RELEASE SAVEPOINT {sp}')
                    results[binding] = error
                else:
                    if use_savepoint:
                        cur.execute(f'RELEASE SAVEPOINT {sp}')
        return results

    def events(self, cursor, *, limit):
        if type(cursor) is not Cursor:
            raise ResyncRequired('internal cursor required')
        with self.transaction() as tx:
            state = tx.get(cursor.binding)
            result = page(state, tx.epoch, cursor, limit)
        return result


class Transaction:
    def __init__(self, cur, scope, epoch, expires_at):
        self.cur, self.scope, self.epoch, self.expires_at = cur, scope, epoch, expires_at

    def _scope(self, binding):
        if type(binding) is not Binding or binding.scope != self.scope:
            raise Denied('scope unavailable')

    def _record(self, binding, *, lock=True):
        self._scope(binding)
        self.cur.execute('SELECT conversation_id,generation,message_id,message_sequence,status,event_sequence,expires_at>clock_timestamp(),usage_command_bytes,usage_input_bytes FROM cj_run_record WHERE scope=%s AND run_id=%s' + (' FOR UPDATE' if lock else ''),
                         (self.scope, binding.run_id))
        return self.cur.fetchone()

    def accept(self, binding, usage=None, require_new=False):
        if usage is not None:
            if type(usage) is not UsageBinding:
                raise ValueError('usage binding required')
            usage.check_run(binding.run_id)
        row = self._record(binding)
        if row is not None:
            old = self.get(binding)
            if require_new or (usage is not None and old.usage != usage):
                raise Conflict('original usage binding absent or changed')
            return old
        self.cur.execute('SELECT 1 FROM cj_run_record WHERE scope=%s AND (message_id=%s OR (conversation_id=%s AND generation=%s AND message_sequence=%s))',
                         (self.scope, binding.message_id, binding.conversation_id, binding.generation, binding.message_sequence))
        if self.cur.fetchone() is not None:
            raise Conflict('binding reused')
        self.cur.execute('SELECT %s::timestamptz>clock_timestamp()', (self.expires_at,))
        if self.cur.fetchone()[0] is not True:
            raise ResyncRequired('expired acceptance window')
        self.cur.execute("INSERT INTO cj_run_record(scope,run_id,conversation_id,generation,message_id,message_sequence,status,event_sequence,expires_at,usage_command_bytes,usage_input_bytes) VALUES (%s,%s,%s,%s,%s,%s,'queued',0,%s,%s,%s)",
                         (self.scope, binding.run_id, binding.conversation_id, binding.generation,
                          binding.message_id, binding.message_sequence, self.expires_at,
                          usage.command_bytes if usage else None, usage.input_bytes if usage else None))
        return State(binding, usage=usage)

    def get(self, binding):
        row = self._record(binding)
        if row is None:
            raise Conflict('unavailable')
        return self._read_state(binding, row)

    def _read_state(self, binding, row, *, retained=False):
        if row[:4] != (binding.conversation_id, binding.generation, binding.message_id, binding.message_sequence):
            raise Conflict('binding changed')
        if not retained and row[6] is not True:
            raise ResyncRequired('run recovery expired; not absent')
        self.cur.execute('SELECT sequence,event_id,kind,value FROM cj_run_event WHERE scope=%s AND run_id=%s ORDER BY sequence',
                         (self.scope, binding.run_id))
        events=self.cur.fetchall()
        usage = None
        if row[7] is not None or row[8] is not None:
            try:
                if row[8] is None:
                    from .payload_evidence import erased_original
                    usage=erased_original(self.cur,self.scope,'cj_run_record',binding.run_id,'original',bytes(row[7]))
                else:usage = UsageBinding(bytes(row[7]), bytes(row[8]))
                usage.check_run(binding.run_id)
            except (ValueError, TypeError) as exc:
                raise ResyncRequired('invalid stored usage binding') from exc
        state = State(binding, usage=usage)
        for sequence, identity, kind, value in events:
            # Reconstruct already committed facts; no output or execution occurs here.
            state = advance(state, Event(binding, sequence, identity, kind, value), lambda _: True)
        if (state.status, state.sequence) != (row[4], row[5]):
            raise ResyncRequired('stored event gap or projection mismatch')
        return state

    def put(self, state):
        old = self.get(state.binding)
        if state == old:
            return
        if state.events[:-1] != old.events or len(state.events) != len(old.events) + 1:
            raise Conflict('append only')
        event = state.events[-1]
        # Validate exact projection, even if a caller bypasses Service.
        if advance(old, event, lambda _: True) != state:
            raise Conflict('projection mismatch')
        b = state.binding
        self.cur.execute('INSERT INTO cj_run_event(scope,run_id,sequence,event_id,kind,value) VALUES (%s,%s,%s,%s,%s,%s)',
                         (self.scope,b.run_id,event.sequence,event.event_id,event.kind,event.value))
        self.cur.execute('UPDATE cj_run_record SET status=%s,event_sequence=%s WHERE scope=%s AND run_id=%s AND event_sequence=%s AND status=%s',
                         (state.status,state.sequence,self.scope,b.run_id,old.sequence,old.status))
        if self.cur.rowcount != 1:
            raise Conflict('concurrent append')

    def previous_terminal(self, binding):
        self._scope(binding)
        self.cur.execute("SELECT count(*),count(*) FILTER (WHERE status IN ('completed','failed','cancelled','context_invalid')) FROM cj_run_record WHERE scope=%s AND conversation_id=%s AND generation=%s AND message_sequence<%s",
                         (self.scope,binding.conversation_id,binding.generation,binding.message_sequence))
        count, terminal = self.cur.fetchone()
        return count == terminal == binding.message_sequence - 1
