"""PostgreSQL DB-API repository source. No connection creation, driver or auth."""
from contextlib import contextmanager
import logging
import os
from .domain import Chat, CommitUnknown, Receipt, Stored, Unavailable, ChatSummary, Draft


def delivery_notify_enabled():
    """CJ_MESSAGE_DELIVERY_NOTIFY=1 (#2239, default off): enqueue() also sends an empty notification on channel
    cj_message_delivery in the same transaction, so an idle LISTENing worker wakes at COMMIT (never on rollback).
    Absent or '0' keeps enqueue() byte-for-byte as before; any other value is refused."""
    value = os.environ.get('CJ_MESSAGE_DELIVERY_NOTIFY', '0')
    if value not in ('0', '1'):
        raise ValueError('explicit_message_delivery_notify_0_or_1_required')
    return value == '1'


class Repository:
    def __init__(self, connect, scope, *, bind_needs=False, local_run_mode=None, registered_usage=False, travel_mode=False, travel_metadata=False, trip_mode=False, trip_metadata=False,edit_mode=False,edit_metadata=False,service_sessions=False):
        # Explicit local host opt-in; legacy callers remain unbound. Required mode
        # never falls back when selection/revision is missing or unreadable.
        # Internal partition key, NOT a principal schema or client-supplied owner.
        if not isinstance(scope, str) or not scope:
            raise ValueError('explicit internal scope required')
        if type(bind_needs) is not bool:
            raise ValueError('explicit NEEDS binding mode required')
        if local_run_mode is not None and type(local_run_mode) is not bool:
            raise ValueError('explicit local execution mode required')
        self.local_run_mode=local_run_mode
        self.registered_usage=registered_usage
        if type(travel_mode) is not bool:
            raise ValueError('explicit travel consumer configuration required')
        self.edit_mode=edit_mode
        self.edit_metadata=edit_metadata
        self.trip_metadata=trip_metadata
        self.trip_mode=trip_mode
        self.travel_mode=travel_mode
        if type(travel_metadata) is not bool:
            raise ValueError('explicit travel metadata capability required')
        if type(edit_mode) is not bool or type(edit_metadata) is not bool:
            raise ValueError('explicit edit capability and metadata required')
        if type(trip_mode) is not bool or type(trip_metadata) is not bool:
            raise ValueError('explicit formal Trip configuration required')
        self.travel_metadata=travel_metadata
        if type(service_sessions) is not bool:
            raise ValueError('explicit service session capability required')
        # #1770: only schemas with migration 0057 know conversation kinds.
        self.service_sessions=service_sessions
        self.connect, self.scope, self.bind_needs = connect, scope, bind_needs

    @contextmanager
    def transaction(self, *, borrowed_connection=None, validate_connection=None):
        # The trusted host can retain an idle connection for one execution.
        # The repository still owns each transaction and discards a failed lease.
        conn = self.connect() if borrowed_connection is None else borrowed_connection
        cur = None
        outcome = 'setup_failed'
        cleanup_failed = False

        def cleanup(action, stage):
            nonlocal cleanup_failed
            try:
                action()
            except BaseException:
                cleanup_failed = True
                # Fixed diagnostics only: never exception text, SQL, scope or credentials.
                # Even a failing logging handler cannot replace the primary outcome.
                try:
                    logging.getLogger(__name__).warning(
                        'message_repository_cleanup_failed stage=%s outcome=%s', stage, outcome)
                except BaseException:
                    pass

        try:
            if conn.autocommit:
                raise ValueError('autocommit forbidden')
            cur = conn.cursor()
            try:
                cur.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                bind_scope = getattr(conn, 'bind_scope', None)
                if bind_scope is not None:
                    bind_scope(cur)
                if validate_connection is not None:
                    validate_connection(cur)
                yield Transaction(cur, self.scope, bind_needs=self.bind_needs, local_run_mode=self.local_run_mode, registered_usage=self.registered_usage,travel_mode=self.travel_mode,travel_metadata=self.travel_metadata,trip_mode=self.trip_mode,trip_metadata=self.trip_metadata,edit_mode=self.edit_mode,edit_metadata=self.edit_metadata,service_sessions=self.service_sessions)
            except BaseException:
                outcome = 'body_failed'
                cleanup(conn.rollback, 'rollback')
                raise
            else:
                outcome = 'commit_unknown'
                try:
                    conn.commit()
                except Exception as exc:
                    # Do not retry commit or claim rollback after an uncertain commit ACK.
                    raise CommitUnknown() from exc
                outcome = 'committed'
        finally:
            if cur is not None:
                cleanup(cur.close, 'cursor_close')
            if borrowed_connection is None or outcome != 'committed' or cleanup_failed:
                cleanup(conn.close, 'connection_close')


class Transaction:
    def __init__(self, cursor, scope, *, bind_needs=False, local_run_mode=None, registered_usage=False, travel_mode=False, travel_metadata=False, trip_mode=False, trip_metadata=False,edit_mode=False,edit_metadata=False,service_sessions=False):
        self.cur, self.scope, self.bind_needs = cursor, scope, bind_needs
        self.local_run_mode=local_run_mode
        self.registered_usage=registered_usage
        self.edit_mode=edit_mode
        self.edit_metadata=edit_metadata
        self.trip_metadata=trip_metadata
        self.trip_mode=trip_mode
        self.travel_mode=travel_mode
        self.travel_metadata=travel_metadata
        self.service_sessions=service_sessions
        self._service_chats=set()

    def pending_and_known(self, message_id):
        """(this scope's unacknowledged deliveries, whether ``message_id`` was already accepted). Read only."""
        self.cur.execute('SELECT count(*) FILTER (WHERE NOT acknowledged), coalesce(bool_or(message_id = %s), false) '
                         'FROM cj_message_delivery WHERE scope = %s', (message_id, self.scope))
        pending, known = self.cur.fetchone()
        return int(pending), bool(known)

    def local_execution(self, message_id=None, run_id=None):
        # None is the domain repository seam, never installed by LocalDatabase.
        if self.local_run_mode is None: return False
        from .local_protection import check, require_original
        if message_id is not None:
            require_original(self.cur,self.scope,self.local_run_mode,message_id,run_id,self.registered_usage)
            return self.local_run_mode
        return check(self.cur,self.scope,self.local_run_mode,self.registered_usage)

    def lock_scope(self):
        self.cur.execute('SELECT scope FROM cj_message_scope WHERE scope = %s FOR UPDATE', (self.scope,))
        if self.cur.fetchone() is None:
            raise Unavailable()

    def chat(self, cid, generation=None):
        chat = self.active_head(cid)
        if chat is None or (generation is not None and chat.generation != generation):
            raise Unavailable()
        return chat

    def active_head(self, cid):
        self.cur.execute('SELECT generation, epoch, last_sequence FROM cj_message_chat WHERE scope = %s AND conversation_id = %s AND active FOR UPDATE', (self.scope, cid))
        row = self.cur.fetchone()
        if row is None:
            return None
        if (len(row) != 3 or type(row[0]) is not str or not row[0].strip()
                or type(row[1]) is not int or row[1] < 0
                or type(row[2]) is not int or row[2] < 0):
            raise Unavailable()
        return Chat(*row)

    def conversation_kind(self, cid):
        # #1770: read after the caller locked the active head; unknown kinds fail closed.
        # Without the capability every chat is a trip chat; 0057 triggers still refuse a
        # delivery/reference/NEEDS row for a service chat.
        if not self.service_sessions:
            return 'trip'
        self.cur.execute('SELECT conversation_kind FROM cj_message_chat WHERE scope = %s AND conversation_id = %s AND active', (self.scope, cid))
        row = self.cur.fetchone()
        if row is None or row[0] not in ('trip', 'service'):
            raise Unavailable()
        if row[0] == 'service':
            self._service_chats.add(cid)
        return row[0]

    def open_chat(self, cid, generation):
        self.local_execution()
        self.cur.execute('INSERT INTO cj_message_chat (scope, conversation_id, generation, epoch) VALUES (%s,%s,%s,0) ON CONFLICT DO NOTHING RETURNING generation, epoch, last_sequence', (self.scope, cid, generation))
        row = self.cur.fetchone()
        return Chat(*row) if row else None

    def find(self, mid):
        marker=(',travel_reference_version' if self.travel_metadata else '') + (',trip_reference_version' if self.trip_metadata else '') + (',edit_reference_version' if self.edit_metadata else '')
        self.cur.execute('SELECT raw_input, message_id, conversation_id, generation, sequence, run_id, input_sha256'+marker+' FROM cj_message_receipt WHERE scope = %s AND message_id = %s', (self.scope, mid))
        row = self.cur.fetchone()
        return Stored(bytes(row[0]), Receipt(*row[1:7]),row[7] if self.travel_metadata else None,row[8 if self.travel_metadata else 7] if self.trip_metadata else None,row[-1] if self.edit_metadata else None) if row else None

    def insert(self, stored, *, command=None, dialogue=None):
        protected = self.local_execution()
        r = stored.receipt
        columns = 'scope, message_id, conversation_id, generation, sequence, run_id, input_sha256, raw_input'
        values = (self.scope, r.message_id, r.conversation_id, r.generation, r.sequence,
                  r.run_id, r.input_sha256, stored.raw)
        if dialogue is not None:
            columns += ', demo_dialogue_input_sha256, demo_dialogue_locale'
            values += (dialogue.input_sha256, dialogue.locale)
            from .demo_dialogue import LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, LIO_VERSION_V4
            if dialogue.protocol in (LIO_VERSION, LIO_VERSION_V2, LIO_VERSION_V3, LIO_VERSION_V4):
                columns += ', demo_dialogue_protocol'
                # Both HTTP versions use the same persisted Lio execution
                # protocol. The input digest still covers the exact wire version.
                values += (LIO_VERSION,)
            if dialogue.protocol in (LIO_VERSION_V3,LIO_VERSION_V4):
                columns += ', lio_wire_protocol, lio_wire_input'
                values += (dialogue.protocol, dialogue.wire_input)
            if dialogue.muted_reminder_kinds:  # only with CJ_LIO_MUTED_REMINDERS on (migration 0074)
                columns += ', lio_muted_reminder_kinds'
                values += (list(dialogue.muted_reminder_kinds),)
        placeholders = ','.join(['%s'] * len(values))
        self.cur.execute(f'INSERT INTO cj_message_receipt ({columns}) VALUES ({placeholders})', values)
        if protected:
            from .local_protection import capture as capture_requirement
            capture_requirement(self.cur,self.scope,stored,self.registered_usage)
        if self.bind_needs and r.conversation_id not in self._service_chats:
            from .needs_binding import capture
            capture(self.cur, self.scope, stored, command=command)
        self.cur.execute('UPDATE cj_message_chat SET last_sequence = %s WHERE scope = %s AND conversation_id = %s AND generation = %s AND active', (r.sequence, self.scope, r.conversation_id, r.generation))
        if self.cur.rowcount != 1:
            raise Unavailable()

    def enqueue(self, receipt):
        notify = delivery_notify_enabled()
        self.cur.execute('INSERT INTO cj_message_delivery (scope, message_id, run_id) VALUES (%s,%s,%s)', (self.scope, receipt.message_id, receipt.run_id))
        if notify:
            # Empty payload: no scope, message, run or user content leaves the transaction.
            self.cur.execute("SELECT pg_notify('cj_message_delivery', '')")

    def page(self, cid, generation, after, through, limit):
        self.cur.execute('SELECT message_id, conversation_id, generation, sequence, run_id, input_sha256 FROM cj_message_receipt WHERE scope = %s AND conversation_id = %s AND generation = %s AND sequence > %s AND sequence <= %s ORDER BY sequence LIMIT %s', (self.scope, cid, generation, after, through, limit))
        return [Receipt(*row) for row in self.cur.fetchall()]

    def pending(self, limit):
        self.local_execution()
        # Round-robin by position within each conversation: one blocked
        # conversation's backlog cannot fill the limit and starve the others,
        # while each conversation keeps its own sequence order.
        self.cur.execute('SELECT message_id, conversation_id, generation, sequence, run_id, input_sha256 FROM (SELECT r.message_id, r.conversation_id, r.generation, r.sequence, r.run_id, r.input_sha256, row_number() OVER (PARTITION BY r.conversation_id ORDER BY r.sequence) AS position FROM cj_message_delivery d JOIN cj_message_receipt r ON (r.scope, r.message_id, r.run_id) = (d.scope, d.message_id, d.run_id) JOIN cj_message_chat c ON (c.scope, c.conversation_id, c.generation) = (r.scope, r.conversation_id, r.generation) WHERE d.scope = %s AND c.active AND NOT d.acknowledged) pending ORDER BY position, conversation_id, sequence LIMIT %s', (self.scope, limit))
        return [Receipt(*row) for row in self.cur.fetchall()]

    def acknowledge(self, message_id, run_id):
        self.cur.execute('UPDATE cj_message_delivery SET acknowledged = true WHERE scope = %s AND message_id = %s AND run_id = %s', (self.scope, message_id, run_id))

    def list_boundary(self):
        self.cur.execute('SELECT history_generation::text, history_epoch, (SELECT COALESCE(MAX(list_sequence),0) FROM cj_message_chat WHERE scope=%s AND active) FROM cj_message_scope WHERE scope=%s', (self.scope, self.scope))
        row = self.cur.fetchone()
        if row is None:
            raise Unavailable()
        return row

    def conversations(self, after, through, limit):
        self.cur.execute('SELECT conversation_id,generation,epoch,list_sequence FROM cj_message_chat WHERE scope=%s AND active AND list_sequence>%s AND list_sequence<=%s ORDER BY list_sequence LIMIT %s', (self.scope,after,through,limit))
        return [ChatSummary(*row) for row in self.cur.fetchall()]

    def history(self, cid, generation, after, through, limit):
        marker=(',travel_reference_version' if self.travel_metadata else '') + (',trip_reference_version' if self.trip_metadata else '') + (',edit_reference_version' if self.edit_metadata else '')
        self.cur.execute('SELECT raw_input,message_id,conversation_id,generation,sequence,run_id,input_sha256'+marker+' FROM cj_message_receipt WHERE scope=%s AND conversation_id=%s AND generation=%s AND sequence>%s AND sequence<=%s ORDER BY sequence LIMIT %s', (self.scope,cid,generation,after,through,limit))
        return [Stored(bytes(row[0]), Receipt(*row[1:7]),row[7] if self.travel_metadata else None,row[8 if self.travel_metadata else 7] if self.trip_metadata else None,row[-1] if self.edit_metadata else None) for row in self.cur.fetchall()]

    def draft(self, cid, generation):
        self.cur.execute('SELECT conversation_id,generation,revision,original_utf8 FROM cj_message_draft WHERE scope=%s AND conversation_id=%s AND generation=%s', (self.scope,cid,generation))
        row = self.cur.fetchone()
        return Draft(row[0],row[1],row[2],bytes(row[3])) if row else None

    def save_draft(self, draft):
        self.local_execution()
        self.cur.execute('INSERT INTO cj_message_draft(scope,conversation_id,generation,revision,original_utf8) VALUES (%s,%s,%s,%s,%s) ON CONFLICT(scope,conversation_id,generation) DO UPDATE SET revision=EXCLUDED.revision, original_utf8=EXCLUDED.original_utf8', (self.scope,draft.conversation_id,draft.generation,draft.revision,draft.original_utf8))
