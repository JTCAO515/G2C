"""#2665 local migration checks. Run with uv run --locked python -B backend/memory/tests/model_0071_pg.py.

Synthetic fixtures only. The owner seeds legacy rows and otherwise disabled private
formats. No API, switch, external connection, or actual cleanup driver is invoked.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import unittest

import psycopg
from psycopg import errors

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import migrate
import pg_suites

sys.path.extend(pg_suites.pythonpath().split(os.pathsep))
from cj_memory.typed import STORED_VERSION, packed, parse_stored
from deploy.hk.demo_schema import rollback_tables

JOURNEY = 'j-' + '4' * 32
TARGET = 'business/memory-authoritative'
QUOTE = '花生让我呼吸非常困难'
MESSAGE = '请提醒餐厅，' + QUOTE + '。'
NEED = 'diet.allergy'
NEW = ['duration', 'command_schema', 'tier', 'trip_class', 'provenance', 'superseded_by_sha256',
       'reviewed_at', 'state_changed_at', 'expires_at']


def digest(raw):
    return sha256(raw).hexdigest()


def decoded(value):
    # History batches embed original_utf8 as another JSON document inside JSON.
    if isinstance(value, bytes):
        value = value.decode()
    if isinstance(value, str) and value.lstrip().startswith(('{', '[')):
        return decoded(json.loads(value))
    if isinstance(value, list):
        return [decoded(entry) for entry in value]
    if isinstance(value, dict):
        return {key: decoded(entry) for key, entry in value.items()}
    return value


def snapshot(db):
    tables = ('item', 'source', 'operation', 'management_action', 'history_origin', 'erasure_manifest')
    added = {'item': NEW, 'history_origin': ['origin_kind']}
    return {table: db.execute(f'SELECT to_jsonb(t)-%s::text[] FROM cj_memory_{table} t ORDER BY 1',
                              (added.get(table, []),)).fetchall() for table in tables}


def legacy(db):
    travel = '1' * 32
    db.execute("""INSERT INTO cj_travel_context_action
        VALUES('a','first','create',%s,NULL,1,true,'{}','{}',now())""", (travel,))
    db.execute("INSERT INTO cj_travel_context VALUES('a',%s,1,true,'first',now())", (travel,))
    for item, status, kind, subject, context in (
        ('one', 'active', 'preference', 'self', None),
        ('two', 'disabled', 'inference', 'party', None),
        ('three', 'candidate', 'inference', 'companion:child', 'conversation'),
        ('four', 'withdrawn', 'experience', 'self', travel),
        ('five', 'active', 'inference', 'self', None),
        ('six', 'withdrawn', 'fact', 'self', None),
    ):
        slot = 'travel.' + item
        command = dict(operation_id='op-' + item, item_id=item, subject=subject, slot=slot, kind=kind,
                       text='安静的房间', extent='current' if context else 'long_term', context_id=context,
                       source_id='src-' + item, source_version=1, occurred_at='synthetic')
        if context == travel:
            command.update(version=STORED_VERSION, context_kind='travel', context_version=1)
        raw = packed(command)
        parsed = parse_stored(raw)
        db.execute("INSERT INTO cj_memory_source VALUES('a',%s,1,%s,true,true,true,true,now())",
                   (parsed.source_id, raw))
        db.execute("""INSERT INTO cj_memory_item
            (scope,item_id,version,status,subject,slot,extent,context_kind,context_id,source_id,source_version,original_input)
            VALUES('a',%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s)""",
                   (item, 2 if status == 'disabled' else 1, status, subject, slot, parsed.extent,
                    parsed.context_kind, context or '', parsed.source_id, raw))
        db.execute("INSERT INTO cj_memory_operation VALUES('a',%s,%s,%s,1,%s)",
                   (parsed.operation_id, packed({k: v for k, v in command.items() if k != 'source_id'}), item, status))
    db.execute("""INSERT INTO cj_memory_management_action(scope,action_id,operation,original_input,item_id,version,status)
                VALUES('a','pause','pause','{"operation":"pause"}','two',2,'disabled')""")
    db.execute("""INSERT INTO cj_memory_history_origin(scope,source_id,item_id,job_id,attempt_id,origin_refs)
                VALUES('a','src-three','three','job','attempt','[]')""")
    manifest(db, 'four', 'old')


def manifest(db, item, op, version=1):
    db.execute("""INSERT INTO cj_memory_erasure_manifest
        VALUES('a',%s,%s,'{}',%s,'{}',%s,'{}',%s,%s,%s,1)""", (op, op, *([digest(b'{}')] * 3), item, version))


@contextmanager
def role(db, name, scope='a', op=None):
    # SET LOCAL restricts this synthetic owner's transaction to the real role's ACLs and FORCE RLS.
    with db.transaction():
        db.execute('SET LOCAL ROLE ' + name)
        if op is None:
            db.execute("SELECT set_config('cj.message_scope',%s,true)", (scope,))
        else:
            db.execute("""SELECT set_config('cj.cleanup_scope',%s,true),set_config('cj.cleanup_purpose','memory',true),
                       set_config('cj.cleanup_operation',%s,true),set_config('cj.cleanup_subject',%s,true)""",
                       (scope, op, digest(b'a')))
        yield
        db.execute('RESET ROLE')


def consent(db, seq, scope='a'):
    db.execute("""INSERT INTO cj_memory_consent_event(scope,seq,journey_id,trip_class,decision,consent_text_version,request_id)
                VALUES(%s,%s,%s,'diet','today_only','v1',%s)""", (scope, seq, JOURNEY, 'request-' + str(seq)))


def span(db, item, scope='a'):
    db.execute("""INSERT INTO cj_memory_item_span VALUES(%s,%s,0,'chat','gen',1,'msg',%s,7,17)""",
               (scope, item, digest(packed(dict(text=MESSAGE)))))


def record(db, item, op):
    db.execute("""INSERT INTO cj_memory_deletion_record(scope,item_sha256,operation_id,tier,trip_class,consented_at,reason)
               VALUES('a',%s,%s,'trip_info','diet',now(),'day_ended')""", (digest(item.encode()), op))


def step(db, item, op, version=1):
    payload = packed(dict(domain_scope='a', selection=dict(kind='memory', item_id=item, item_version=version, scope_epoch=1)))
    plan = packed({TARGET: json.loads(payload)})
    db.execute("""INSERT INTO cj_cleanup_operation
       VALUES(%s,%s,%s,'memory',%s,%s,'{}','[]','[]','[]',false)""",
               (digest(b'a'), op, digest(b'confirm'), digest(plan), plan))
    db.execute("""INSERT INTO cj_cleanup_step VALUES(%s,%s,%s,'i',%s,%s,'in_progress',NULL)""",
               (digest(b'a'), op, TARGET, digest(payload), payload))


class Model(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = cls.enterClassContext(TemporaryDirectory(prefix='cj71-', dir='/tmp'))
        cfg = cls.enterClassContext(pg_suites.cluster('model71', port=55971, role='cj_migrate',
                                                      root=Path(root) / 'pg'))
        cls.db = cls.enterClassContext(psycopg.connect(**cfg, autocommit=True))
        cls.chain = migrate.load()
        migrate.up(cls.db, cls.chain, 70)

    def setUp(self):
        self.enterContext(self.db.transaction(force_rollback=True))
        self.db.execute("INSERT INTO cj_message_scope(scope) VALUES('a'),('b')")
        self.db.execute("INSERT INTO cj_memory_scope(scope) VALUES('a'),('b')")

    def up(self):
        migrate.up(self.db, self.chain, 71)

    def refused(self):
        with self.assertRaisesRegex(errors.RaiseException, '0071 down refused'):
            migrate.down(self.db, self.chain, 70)
        self.assertEqual(migrate.applied(self.db)[-1], 71)

    def test_local_rollback_inventory_and_rls(self):
        self.up()
        tables = rollback_tables(71)  # Only parses the local SQL and manifest.
        expected = ('cj_memory_item_span', 'cj_memory_consent_event',
                    'cj_memory_deletion_record', 'cj_memory_erasure_pre0071')
        self.assertCountEqual(tables, expected)
        with role(self.db, 'cj_m1_runtime'):
            for table in tables:
                self.assertEqual(self.db.execute('SELECT row_security_active(%s::regclass)', (table,)).fetchone(),
                                 (True,))
                for permission in ('DELETE', 'TRUNCATE', 'UPDATE'):
                    self.assertEqual(self.db.execute('SELECT has_table_privilege(%s,%s)', (table, permission)).fetchone(),
                                     (False,))

    def test_roundtrip(self):
        db = self.db
        legacy(db)
        before = snapshot(db)
        self.assertEqual([len(rows) for rows in before.values()], [6, 6, 6, 1, 1, 1])
        self.up()
        self.assertEqual(before, snapshot(db))
        self.assertEqual(db.execute("""SELECT item_id,provenance,duration FROM cj_memory_item
            WHERE tier='general' AND command_schema IS NULL AND reviewed_at IS NULL AND state_changed_at IS NULL
            ORDER BY item_id""").fetchall(), [
                ('five', 'confirmed_inference', 'long_term'), ('four', 'stated', 'legacy_current'),
                ('one', 'stated', 'long_term'), ('six', 'stated', 'long_term'),
                ('three', 'unconfirmed_inference', 'legacy_current'), ('two', 'unconfirmed_inference', 'long_term')])
        self.assertEqual(db.execute('SELECT * FROM cj_memory_erasure_pre0071').fetchall(), [('a', 'old')])
        migrate.down(db, self.chain, 70)
        self.assertEqual(before, snapshot(db))
        self.assertEqual(migrate.applied(db)[-1], 70)
        self.up()
        self.assertEqual(before, snapshot(db))

    def test_invalid_legacy_rolls_back(self):
        db = self.db
        legacy(db)
        for change, err in (("subject='companion:name'", errors.CheckViolation),
                            ("subject='companion:one'", errors.CheckViolation),
                            ("original_input='{}'", errors.RaiseException),
                            ("original_input='invalid'", errors.InvalidTextRepresentation)):
            with self.subTest(change=change), db.transaction(force_rollback=True):
                db.execute(f"UPDATE cj_memory_item SET {change} WHERE item_id='one'")
                before = snapshot(db)
                with self.assertRaises(err):
                    self.up()
                self.assertEqual(migrate.applied(db)[-1], 70)
                self.assertEqual(before, snapshot(db))

    def test_down_stops_on_each_new_format(self):
        db = self.db
        legacy(db)
        self.up()
        for change in ("reviewed_at=now()", "state_changed_at=now()", "status='expired'",
                       "status='superseded',superseded_by_sha256=repeat('a',64)",
                       f"command_schema=2,extent='current',context_kind='journey',context_id='{JOURNEY}'"):
            with self.subTest(change=change), db.transaction(force_rollback=True):
                db.execute(f"UPDATE cj_memory_item SET {change} WHERE item_id='one'")
                self.refused()
        with db.transaction(force_rollback=True):
            db.execute("DELETE FROM cj_memory_erasure_manifest WHERE operation_id='old'")
            self.refused()
        with db.transaction(force_rollback=True):
            span(db, 'one')
            self.refused()
        with db.transaction(force_rollback=True):
            consent(db, 1)
            self.refused()
        with db.transaction(force_rollback=True):
            db.execute("""INSERT INTO cj_memory_deletion_record(scope,item_sha256,operation_id,tier,reason)
                       VALUES('a',repeat('a',64),'op','general','traveler')""")
            self.refused()
        with db.transaction(force_rollback=True):
            db.execute("""INSERT INTO cj_memory_history_origin(scope,source_id,item_id,origin_kind,origin_refs)
                       VALUES('a','src-one','one','card','[{}]')""")
            self.refused()

    def test_shape_and_runtime(self):
        db = self.db
        legacy(db)
        self.up()
        for change in ("command_schema=2", "tier='trip_info',trip_class='diet'", "status='archived'",
                       "status='superseded'", "expires_at=now()", "subject='companion:unknown'",
                       f"command_schema=2,extent='current',context_kind='day',context_id='{JOURNEY}/2026-02-29',expires_at=now()",
                       f"command_schema=2,extent='current',context_kind='day',context_id='{JOURNEY}/2026-02-28'"):
            with self.subTest(change=change), self.assertRaises(errors.CheckViolation), db.transaction():
                db.execute(f"UPDATE cj_memory_item SET {change} WHERE item_id='one'")
        with self.assertRaises(errors.CheckViolation), db.transaction():
            db.execute("UPDATE cj_memory_history_origin SET attempt_id=NULL")
        with role(db, 'cj_m1_runtime'):
            consent(db, 1)
            consent(db, 2)
            span(db, 'one')
            for sql in ("UPDATE cj_memory_item SET tier='general'", "UPDATE cj_memory_item SET provenance='stated'",
                        "DELETE FROM cj_memory_consent_event", "UPDATE cj_memory_consent_event SET seq=4",
                        "TRUNCATE cj_memory_consent_event", "DELETE FROM cj_memory_item_span",
                        "SELECT * FROM cj_memory_erasure_pre0071", "UPDATE cj_memory_deletion_record SET completed_at=NULL"):
                with self.subTest(sql=sql), self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                    db.execute(sql)
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                consent(db, 4)
        with role(db, 'cj_m1_runtime', 'b'):
            for table in ('item', 'item_span', 'consent_event'):
                self.assertEqual(db.execute(f'SELECT count(*) FROM cj_memory_{table}').fetchone(), (0,))
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                span(db, 'two')
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                consent(db, 3)
            self.assertEqual(db.execute("UPDATE cj_memory_item SET reviewed_at=now()").rowcount, 0)

    def scan(self):
        tables = self.db.execute("""SELECT tablename FROM pg_tables WHERE schemaname='public'
            AND (tablename ~ '^cj_memory_' OR tablename IN ('cj_cleanup_operation','cj_cleanup_step'))""").fetchall()
        self.assertIn(('cj_memory_history_job',), tables)
        self.assertIn(('cj_memory_erasure_fence',), tables)
        forbidden = [MESSAGE[i:i+4] for i in range(len(MESSAGE)-3)] + [digest(s.encode()) for s in (QUOTE, MESSAGE)]
        for table, in tables:
            for row in self.db.execute(f'SELECT * FROM {table}'):
                for value in row:
                    visible = json.dumps(decoded(value), ensure_ascii=False, default=str)
                    self.assertFalse(any(word in visible for word in forbidden), table)
                    self.assertNotIn('"text":', visible, table)
                    if table in ('cj_cleanup_operation', 'cj_cleanup_step', 'cj_memory_erasure_fence',
                                 'cj_memory_deletion_record'):
                        for code in (NEED, NEED + ':peanut'):
                            self.assertNotIn(code, visible, table)
                            self.assertNotIn(digest(code.encode()), visible, table)

    def test_scan_detects_encoded_leaks(self):
        self.up()
        for leak in (dict(value=QUOTE[1:5]), dict(text='x'), dict(value=digest(MESSAGE.encode())),
                     dict(value=digest(QUOTE.encode()))):
            with self.subTest(keys=list(leak)), self.db.transaction(force_rollback=True):
                self.db.execute("""INSERT INTO cj_memory_source VALUES('a','id',1,%s,true,true,true,true,now())""",
                                (json.dumps(leak, ensure_ascii=True).encode(),))
                with self.assertRaisesRegex(AssertionError, 'cj_memory_source'):
                    self.scan()
        with self.db.transaction(force_rollback=True):
            batch = json.dumps(dict(messages=[dict(original_utf8=json.dumps(dict(text=MESSAGE)))])).encode()
            self.db.execute("""INSERT INTO cj_memory_history_job
                (scope,job_id,attempt_id,source_key,stream_key,original_input,batch,memory_epoch,state,processed)
                VALUES('a','job','try',repeat('a',64),repeat('b',64),'{}',%s,1,'pending',0)""", (batch,))
            with self.assertRaisesRegex(AssertionError, 'cj_memory_history_job'):
                self.scan()
        for item in (NEED, digest(NEED.encode())):
            with self.db.transaction(force_rollback=True):
                step(self.db, item, 'op')
                with self.assertRaisesRegex(AssertionError, 'cj_cleanup_'):
                    self.scan()

    def test_private_storage_and_restricted_cleanup(self):
        db = self.db
        self.up()
        item, source, edit, op, erasure = [secrets.token_hex(16) for _ in range(5)]
        slot = NEED + ':peanut'
        command = dict(need=NEED, qualifier='peanut', item_id=item, source_id=source, operation_id=op)
        raw = packed(command)
        db.execute("INSERT INTO cj_memory_source VALUES('a',%s,1,%s,true,true,true,true,now())", (source, raw))
        insert = """INSERT INTO cj_memory_item(scope,item_id,version,status,subject,slot,extent,context_id,context_kind,
          source_id,source_version,original_input,command_schema,provenance,tier,trip_class,expires_at)
          VALUES('a',%s,1,'active','self',%s,'current',%s,'day',%s,1,%s,3,'stated','trip_info','diet',now())"""
        fields = (item, slot, JOURNEY + '/2026-12-12', source)
        with role(db, 'cj_m1_runtime'):
            consent(db, 1)
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute(insert, (*fields, raw))
        for bad in (dict(text=QUOTE), dict(meta=dict(reason=MESSAGE)), dict(need='mobility.fewer_steps')):
            with self.assertRaises(errors.CheckViolation), db.transaction():
                db.execute(insert, (*fields, json.dumps(command | bad).encode()))
        # Direct owner fixture, not a live write path. No conversation or journey is opened.
        db.execute(insert, (*fields, raw))
        self.refused()
        db.execute("INSERT INTO cj_memory_operation VALUES('a',%s,%s,%s,1,'active')", (op, raw, item))
        with role(db, 'cj_m1_runtime'):
            span(db, item)
        db.execute("INSERT INTO cj_memory_history_fence VALUES(%s,false)", (digest(b'a'),))
        db.execute("""INSERT INTO cj_memory_history_origin(scope,source_id,item_id,origin_kind,origin_refs)
            SELECT scope,%s,item_id,'card',jsonb_build_array(to_jsonb(s)-ARRAY['scope','item_id','ordinal','start','end'])
            FROM cj_memory_item_span s""", (source,))
        self.scan()
        edited = packed(command | dict(source_id=edit, operation_id=secrets.token_hex(16)))
        db.execute("INSERT INTO cj_memory_source VALUES('a',%s,1,%s,true,true,true,true,now())", (edit, edited))
        db.execute("""INSERT INTO cj_memory_management_action
            (scope,action_id,operation,original_input,item_id,version,status,previous_source_id,new_source_id)
            VALUES('a',%s,'edit',%s,%s,2,'active',%s,%s)""", (secrets.token_hex(16), edited, item, source, edit))
        db.execute("""INSERT INTO cj_memory_history_origin(scope,source_id,item_id,origin_kind,origin_refs)
                      SELECT scope,%s,item_id,origin_kind,origin_refs FROM cj_memory_history_origin
                      WHERE source_id=%s""", (edit, source))
        db.execute("UPDATE cj_memory_item SET version=2,source_id=%s,original_input=%s", (edit, edited))
        self.scan()
        db.execute("UPDATE cj_memory_item SET status='withdrawn',version=3")
        manifest(db, item, erasure, 3)
        with role(db, 'cj_m1_runtime', 'b'), self.assertRaises(errors.InsufficientPrivilege), db.transaction():
            record(db, item, erasure)
        with role(db, 'cj_m1_runtime'):
            record(db, item, erasure)
            db.execute("""INSERT INTO cj_memory_erasure_fence(scope_digest,kind,reference_sha256)
                VALUES(%s,'item',%s)""", (digest(b'a'), digest(item.encode())))
        complete = 'UPDATE cj_memory_deletion_record SET completed_at=NULL'
        for selected, version in (('wrong', 3), (item, 2)):
            with db.transaction(force_rollback=True):
                step(db, selected, erasure, version)
                with role(db, 'cj_local_cleanup', op=erasure):
                    self.assertEqual(db.execute(complete).rowcount, 0)
                    self.assertEqual(db.execute('DELETE FROM cj_memory_item_span').rowcount, 0)
        step(db, item, erasure, 3)
        for scope, selected in (('b', erasure), ('a', 'other')):
            with role(db, 'cj_local_cleanup', scope, selected):
                self.assertEqual(db.execute(complete).rowcount, 0)
                self.assertEqual(db.execute('DELETE FROM cj_memory_item_span').rowcount, 0)
        with role(db, 'cj_local_cleanup', op=erasure):
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute("UPDATE cj_memory_deletion_record SET reason='retention'")
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute('UPDATE cj_memory_deletion_record SET completed_at=now()')
            self.assertEqual(db.execute(complete).rowcount, 1)
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute(complete)
            self.assertEqual(db.execute('DELETE FROM cj_memory_item_span').rowcount, 1)
            for table in ('history_origin', 'management_action', 'operation', 'item', 'source', 'erasure_manifest'):
                self.assertEqual(db.execute(f'DELETE FROM cj_memory_{table}').rowcount, 2 if table in ('source', 'history_origin') else 1)
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute("DELETE FROM cj_memory_scope WHERE scope='a'")
        self.assertEqual(db.execute("""SELECT reason,slot,completed_at>=requested_at
                                    FROM cj_memory_deletion_record""").fetchall(), [('day_ended', None, True)])
        for table in ('item', 'source', 'operation', 'management_action', 'history_origin', 'item_span', 'erasure_manifest'):
            self.assertEqual(db.execute(f'SELECT count(*) FROM cj_memory_{table}').fetchone(), (0,))
        self.scan()
        self.refused()

    def test_retired_and_preexisting(self):
        db = self.db
        legacy(db)
        self.up()
        step(db, 'four', 'old')
        with role(db, 'cj_local_cleanup', op='old'):
            self.assertEqual(db.execute('SELECT * FROM cj_memory_erasure_pre0071').fetchall(), [('a', 'old')])
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                db.execute('DELETE FROM cj_memory_erasure_pre0071')
        with role(db, 'cj_m1_runtime'):
            consent(db, 1)
            span(db, 'one')
        db.execute("""INSERT INTO cj_cleanup_request(subject_digest,operation_id,action_id,input_digest,registry_bytes,
            inventory,plan_digest,binding_id,phase) VALUES(repeat('a',64),'retire','x','x','{}','[]','x','b','confirmed')""")
        db.execute("INSERT INTO cj_account_fence VALUES(repeat('a',64),%s,'retire','[]',now())", (digest(b'a'),))
        with role(db, 'cj_m1_runtime'):
            self.assertEqual(db.execute("SELECT count(*) FROM cj_memory_item_span").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT count(*) FROM cj_memory_consent_event").fetchone(), (0,))
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                span(db, 'two')
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                consent(db, 2)

    def test_account_cleanup_removes_every_new_table(self):
        # The five Hong Kong deletions made before 0071 sit in pre0071: an account closing later must still take them
        # (and the consent events, deletion records and spans) away with its scopes.
        db = self.db
        self.up()
        db.execute("INSERT INTO cj_memory_erasure_pre0071 VALUES('b','x')")
        consent(db, 1, 'b')
        db.execute("""INSERT INTO cj_memory_deletion_record(scope,item_sha256,operation_id,tier,reason)
                   VALUES('b',repeat('a',64),'op','general','traveler')""")
        db.execute("""INSERT INTO cj_cleanup_operation VALUES(%s,'acct',%s,'account',%s,%s,'{}','[]','[]','[]',false)""",
                   (digest(b'b'), digest(b'confirm'), digest(b'{}'), b'{}'))

        db.execute("""INSERT INTO cj_cleanup_operation VALUES(%s,'item',%s,'memory',%s,%s,'{}','[]','[]','[]',false)""",
                   (digest(b'b'), digest(b'confirm'), digest(b'{}'), b'{}'))

        def as_cleanup(purpose):
            db.execute('SET LOCAL ROLE cj_local_cleanup')
            db.execute("""SELECT set_config('cj.cleanup_scope','b',true),set_config('cj.cleanup_purpose',%s,true),
                       set_config('cj.cleanup_operation',%s,true),set_config('cj.cleanup_subject',%s,true)""",
                       (purpose, 'acct' if purpose == 'account' else 'item', digest(b'b')))

        with self.assertRaises((errors.InsufficientPrivilege, errors.RaiseException)), db.transaction():
            as_cleanup('memory')        # a single-item operation must never take the account-level records
            db.execute("DELETE FROM cj_memory_scope WHERE scope='b'")
        for table in ('erasure_pre0071', 'deletion_record', 'consent_event'):
            self.assertEqual(db.execute(f'SELECT count(*) FROM cj_memory_{table} WHERE scope=%s', ('b',)).fetchone(), (1,))
        with db.transaction():
            as_cleanup('account')
            self.assertEqual(db.execute("DELETE FROM cj_memory_scope WHERE scope='b'").rowcount, 1)
            self.assertEqual(db.execute("DELETE FROM cj_message_scope WHERE scope='b'").rowcount, 1)
            db.execute('RESET ROLE')
        for table in ('erasure_pre0071', 'deletion_record', 'consent_event', 'item_span'):
            self.assertEqual(db.execute(f'SELECT count(*) FROM cj_memory_{table} WHERE scope=%s', ('b',)).fetchone(), (0,), table)

    def test_deletion_record_is_bound_to_the_frozen_item(self):
        db = self.db
        legacy(db)
        self.up()
        insert = """INSERT INTO cj_memory_deletion_record(scope,item_sha256,operation_id,tier,reason)
                    VALUES('a',%s,%s,'general','traveler')"""
        with role(db, 'cj_m1_runtime'):
            for item, op in (('four', 'nope'), ('one', 'old'), ('five', 'old'), ('x', 'old')):
                with self.subTest(item=item, op=op), self.assertRaises(errors.InsufficientPrivilege), db.transaction():
                    db.execute(insert, (digest(item.encode()), op))
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():     # the frozen item, wrong tier
                db.execute("""INSERT INTO cj_memory_deletion_record(scope,item_sha256,operation_id,tier,trip_class,consented_at,reason)
                           VALUES('a',%s,'old','trip_info','diet',now(),'traveler')""", (digest(b'four'),))
            db.execute(insert, (digest(b'four'), 'old'))             # the one frozen item, in the right shape

    def test_runtime_cannot_rewrite_the_new_format_and_consent_is_ordered(self):
        db = self.db
        legacy(db)
        self.up()
        with role(db, 'cj_m1_runtime'):
            for column in ('command_schema=2', "context_kind='journey'", "trip_class='diet'", 'duration=NULL'):
                with self.subTest(column=column), self.assertRaises((errors.InsufficientPrivilege, errors.GeneratedAlways)), db.transaction():
                    db.execute(f"UPDATE cj_memory_item SET {column} WHERE item_id='one'")
            consent(db, 1)
            with self.assertRaises(errors.InsufficientPrivilege), db.transaction():     # the same seq twice
                consent(db, 1)
            with self.assertRaises(errors.UniqueViolation), db.transaction():           # next seq, repeated request id
                db.execute("""INSERT INTO cj_memory_consent_event(scope,seq,journey_id,trip_class,decision,consent_text_version,request_id)
                           VALUES('a',2,%s,'diet','none','v1','request-1')""", (JOURNEY,))

    def test_item_deletion_code_writes_and_closes_the_record(self):
        # The real freeze and authority-step helpers, under the real runtime and cleanup roles.
        from cj_memory_withdrawal.erasure_store import record_deletion
        from cj_memory_withdrawal.item_cleanup import finish_deletion
        db = self.db
        legacy(db)
        self.up()
        with role(db, 'cj_m1_runtime'):
            span(db, 'one')
            span(db, 'five')
        db.execute("UPDATE cj_memory_item SET status='withdrawn',version=2 WHERE item_id='one'")
        manifest(db, 'one', 'new', 2)
        with role(db, 'cj_m1_runtime'):
            record_deletion(db.cursor(), 'a', 'one', 'new')
        rows = 'SELECT item_sha256,operation_id,tier,slot,reason,completed_at IS NOT NULL FROM cj_memory_deletion_record'
        self.assertEqual(db.execute(rows).fetchall(),
                         [(digest(b'one'), 'new', 'general', 'travel.one', 'traveler', False)])
        step(db, 'one', 'new', 2)
        with role(db, 'cj_local_cleanup', op='new'):
            finish_deletion(db.cursor(), 'a', 'one', 'new')
        self.assertEqual(db.execute(rows).fetchall(),
                         [(digest(b'one'), 'new', 'general', 'travel.one', 'traveler', True)])
        self.assertEqual(db.execute('SELECT item_id FROM cj_memory_item_span').fetchall(), [('five',)])
        # The migration captured this scope and operation before deletion records existed.
        step(db, 'four', 'old')
        with role(db, 'cj_local_cleanup', op='old'):
            finish_deletion(db.cursor(), 'a', 'four', 'old')
        self.assertEqual(db.execute('SELECT count(*) FROM cj_memory_deletion_record').fetchone(), (1,))

    def test_missing_record_after_0071_rolls_back_even_with_foreign_exemption(self):
        from cj_cleanup.core import Denied
        from cj_memory_withdrawal.item_cleanup import finish_deletion
        db = self.db
        legacy(db)
        self.up()
        manifest(db, 'six', 'new')
        step(db, 'six', 'new')
        span(db, 'six')
        for foreign in (False, True):
            with self.subTest(foreign=foreign), db.transaction(force_rollback=True):
                if foreign:
                    db.execute("INSERT INTO cj_memory_erasure_pre0071 VALUES('b','new')")
                with self.assertRaisesRegex(Denied, 'original deletion record unavailable'), role(db, 'cj_local_cleanup', op='new'):
                    finish_deletion(db.cursor(), 'a', 'six', 'new')
                self.assertEqual(db.execute("SELECT scope,item_id FROM cj_memory_item_span").fetchall(), [('a', 'six')])
                self.assertEqual(db.execute("SELECT item_id FROM cj_memory_erasure_manifest WHERE scope='a' AND operation_id='new'").fetchone(), ('six',))
                self.assertEqual(db.execute("SELECT state FROM cj_cleanup_step WHERE operation_id='new'").fetchone(), ('in_progress',))

    def test_item_deletion_code_is_inert_before_0071(self):
        from cj_memory_withdrawal.erasure_store import record_deletion
        from cj_memory_withdrawal.item_cleanup import finish_deletion
        record_deletion(self.db.cursor(), 'a', 'one', 'op')
        finish_deletion(self.db.cursor(), 'a', 'one', 'op')

    def test_deletion_record_refuses_an_item_that_is_not_frozen(self):
        from cj_memory.domain import Unavailable
        from cj_memory_withdrawal.erasure_store import record_deletion
        db = self.db
        legacy(db)
        self.up()
        for item in ('one', 'missing'):
            with self.subTest(item=item), self.assertRaises(Unavailable), role(db, 'cj_m1_runtime'):
                record_deletion(db.cursor(), 'a', item, 'none')

    def test_old_interfaces_do_not_see_new_formats_or_states(self):
        from cj_memory.postgres import Transaction
        db = self.db
        legacy(db)
        db.execute("UPDATE cj_memory_source SET expires_at=now()+interval '1 day'")  # effective() reads live sources

        def seen():
            tx = Transaction(db.cursor(), 'a', typed_context=True)
            return ([i.command.item_id for i in tx.legacy_list_items(None, 100)],
                    sum(row[2] for row in tx.legacy_groups()),
                    tx.legacy_detail('one') is not None,
                    [i.command.item_id for i in tx.effective('self', None)])

        before = seen()
        self.assertEqual(before, (['five', 'four', 'one', 'six', 'three', 'two'], 6, True, ['five', 'one']))
        self.up()
        self.assertEqual(seen(), before)
        for change in ("status='expired'", "status='superseded',superseded_by_sha256=repeat('a',64)"):
            with self.subTest(change=change), db.transaction(force_rollback=True):
                db.execute(f"UPDATE cj_memory_item SET {change} WHERE item_id='one'")
                self.assertEqual(seen(), (['five', 'four', 'six', 'three', 'two'], 5, False, ['five']))
                tx = Transaction(db.cursor(), 'a', typed_context=True)
                self.assertEqual([i.command.item_id for i in tx.list_items(None, 100)], before[0])
                self.assertEqual(sum(row[2] for row in tx.groups()), 6)
                self.assertEqual([i.command.item_id for i in tx.legacy_list_items('four', 1)], ['six'])
        with db.transaction(force_rollback=True):
            db.execute(f"""UPDATE cj_memory_item SET command_schema=2,extent='current',context_kind='journey',
                       context_id='{JOURNEY}' WHERE item_id='one'""")
            self.assertEqual(seen(), (['five', 'four', 'six', 'three', 'two'], 5, False, ['five']))
            tx = Transaction(db.cursor(), 'a')
            self.assertNotIn('one', [i.command.item_id for i in tx.effective('self', JOURNEY)])


if __name__ == '__main__':
    unittest.main()
