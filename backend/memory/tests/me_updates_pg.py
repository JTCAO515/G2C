"""ME-MEMORY-UPDATES.1 in the existing memory_typed private PG suite."""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg

from cj_api.local_app import ISSUER, scope_for
from cj_memory.typed_api import CompositionUnavailable, create_local_typed_app
from cj_memory.typed_local import TypedConfiguration
from e2e_local import CONNINFO, dev_auth
from test_me_memory_updates import VALIDATOR

MIGRATIONS = Path(__file__).resolve().parents[2] / 'migrations'
PATH = '/v4/me/memory-updates'
FLAG = 'CJ_ME_MEMORY_UPDATES'


class MeUpdatesPG:
    @contextmanager
    def _me_clients(self):
        # Other typed tests share alice and bob. Use fresh signed subjects for a truly empty set.
        owner, other = 'me-' + self.tag, 'other-' + self.tag
        auth = Path(self.tmp.name) / owner
        dev_auth('init', str(auth), '--invite', owner, '--invite', other)
        _, doc = self.runtime_configuration()
        config = doc['collection']
        profiles = config['collection']['profiles']
        config['collection']['profiles'] = {owner: profiles['alice'], other: profiles['bob']}
        config['travel_contexts'] = {owner: [], other: []}
        self.me_scope = scope_for(ISSUER, owner)
        self.other_scope = scope_for(ISSUER, other)
        self.me_headers, self.other_headers = [
            {'Authorization': 'Bearer ' + dev_auth('token', str(auth), '--subject', subject)} for subject in (owner, other)]
        with patch.dict(os.environ, {FLAG: 'on'}), TestClient(create_local_typed_app(
                conninfo_path=CONNINFO, auth_dir=auth,
                configuration=TypedConfiguration.from_bytes(json.dumps(config).encode()))) as client:
            yield client

    def _me_time(self, client, *, other=False):
        response = client.get(PATH, headers=self.other_headers if other else self.me_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        value = response.json()
        VALIDATOR.validate(value)
        self.assertEqual(value['request_id'], response.headers['x-request-id'])
        stamp = value['memory_updated_at']
        return None if stamp is None else datetime.fromisoformat(stamp)

    def _me_post(self, client, path, body, expected=200):
        response = client.post('/v2/' + path, content=json.dumps(body).encode(),
                               headers={**self.me_headers, 'Content-Type': 'application/octet-stream'})
        self.assertEqual(response.status_code, expected)
        if expected == 200:
            return response.json()['receipt']

    def _me_item(self, client, key, version=3):
        response = client.get(f'/v{version}/memory-items', params={'item_id': key}, headers=self.me_headers)
        self.assertEqual(response.status_code, 200)
        return response.json()['item']

    def _me_action(self, item, op, text=None):
        command = item['command']
        action = dict(version='MEMORY-management.2', operation=op, action_id=uuid4().hex,
                      item_id=command['item_id'], expected_version=item['version'],
                      expected_source_version=command['source_version'])
        if op == 'edit':
            action.update(context=None, text=text)
        if op == 'withdraw':
            action.update(version='MEMORY-STOP-USE@2', source_id=command['source_id'])
        return action

    def _me_db_now(self):
        with self.database.connect(self.me_scope) as db:
            return db.execute('SELECT clock_timestamp()').fetchone()[0]

    def test_me_updates_access_and_missing_scope(self):
        with patch.dict(os.environ):
            os.environ.pop(FLAG, None)
            with TestClient(self.typed_app()) as client:
                self.assertEqual(client.get(PATH, headers=self.headers('alice')).status_code, 404)
            os.environ[FLAG] = 'invalid'
            with self.assertRaises(CompositionUnavailable):
                self.typed_app()
        with self._me_clients() as client:
            self.assertEqual(client.get(PATH).status_code, 401)
            self.assertEqual(client.get(PATH, headers=self.me_headers, params={'scope':'other'}).status_code, 400)
            self.assertEqual(client.post(PATH, headers=self.me_headers).status_code, 405)
            self.assertIsNone(self._me_time(client))
            with self.database.connect(self.me_scope) as db:
                self.assertIsNone(db.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s',
                                             (self.me_scope,)).fetchone())

    def test_me_updates_follow_visible_changes_and_retain_the_last_exit(self):
        with self._me_clients() as client:
            data = json.loads(self.raw(text='I like museums.'))
            key = data['item_id']
            start = self._me_db_now()
            receipt = self._me_post(client, 'memories', data)
            stamp = self._me_time(client)
            self.assertLessEqual(start, stamp)
            self.assertLessEqual(stamp, self._me_db_now())
            self.assertEqual(self._me_post(client, 'memories', data), receipt)
            self.assertEqual(self._me_time(client), stamp)
            original = self._me_item(client, key)
            self.assertNotIn('updated_at', original)
            self.assertNotIn('me_changed_at', original)
            self.assertEqual(self._me_item(client, key, 2), {k:v for k,v in original.items() if k != 'title'})
            item = original
            for op, text, state in [('edit', 'I like gardens.', 'active'), ('pause', None, 'disabled'),
                                    ('edit', 'I like parks.', 'disabled'), ('resume', None, 'active'),
                                    ('withdraw', None, 'withdrawn')]:
                with self.subTest(op=op, state=state):
                    url = 'memory-withdrawal-actions' if op == 'withdraw' else 'memory-management-actions'
                    action = self._me_action(item, op, text)
                    start = self._me_db_now()
                    receipt = self._me_post(client, url, action)
                    current = self._me_time(client)
                    self.assertGreater(current, stamp)
                    self.assertLessEqual(start, current)
                    self.assertLessEqual(current, self._me_db_now())
                    self.assertEqual(self._me_post(client, url, action), receipt)
                    if op == 'edit':
                        self._me_post(client, url, dict(action, action_id=uuid4().hex), 409)
                    self.assertEqual(self._me_time(client), current)
                    item = self._me_item(client, key)
                    self.assertEqual((item['status'], item['recorded_at']), (state, original['recorded_at']))
                    stamp = current
            response = client.get('/v3/memories?limit=100', headers=self.me_headers)
            self.assertEqual([i['status'] for i in response.json()['items']], ['withdrawn'])
            self.assertEqual(self._me_time(client), stamp)
            self.assertIsNone(self._me_time(client, other=True))

    def test_me_updates_candidate_and_rollback_are_not_visible_changes(self):
        with self._me_clients() as client:
            candidate = dict(json.loads(self.raw(text='I like gardens.')), kind='inference')
            self.assertEqual(self._me_post(client, 'memories', candidate)['status'], 'candidate')
            self.assertIsNone(self._me_time(client))
            data = json.loads(self.raw(text='I prefer quiet hotels.'))
            self._me_post(client, 'memories', data)
            stamp = self._me_time(client)
            self.assertIsNotNone(stamp)
            with self.database.connect(self.me_scope) as db:
                changed = db.execute("UPDATE cj_memory_item SET status='disabled',version=version+1 "
                                     "WHERE scope=%s AND item_id=%s", (self.me_scope, data['item_id']))
                self.assertEqual(changed.rowcount, 1)
                inside = db.execute('SELECT memory_updated_at FROM cj_memory_scope WHERE scope=%s',
                                    (self.me_scope,)).fetchone()[0]
                self.assertGreater(inside, stamp)
                db.rollback()
            self.assertEqual(self._me_time(client), stamp)
            self.assertEqual(self._me_item(client, data['item_id'])['status'], 'active')

    def test_me_updates_unversioned_storage_fault_and_repair_are_not_edits(self):
        with self._me_clients() as client:
            data = json.loads(self.raw(text='I like gardens.'))
            self._me_post(client, 'memories', data)
            key = (self.me_scope, data['item_id'])
            stamp = self._me_time(client)
            self.assertIsNotNone(stamp)
            with self.database.connect(self.me_scope) as db:
                original = db.execute('SELECT original_input FROM cj_memory_item WHERE scope=%s AND item_id=%s',
                                      key).fetchone()[0]
                for raw in (b'not json', original):
                    row = db.execute('UPDATE cj_memory_item SET original_input=%s WHERE scope=%s AND item_id=%s '
                                     'RETURNING me_changed_at', (raw, *key)).fetchone()
                    self.assertEqual(row, (stamp,))
            self.assertEqual(self._me_time(client), stamp)
            self.assertEqual(self._me_item(client, key[1])['command']['text'], data['text'])

    def test_me_updates_legacy_text_and_noop_edits(self):
        with self._me_clients() as client:
            old = 'Parks\x00'
            data = json.loads(self.raw(text=old))
            self._me_post(client, 'memories', data)
            key = data['item_id']
            first = self._me_item(client, key)
            stamp = self._me_time(client)
            for text in (old, 'Parks', old, 'Parks\x01A', old, r'Parks\u0000', r'Parks\u0000', 'Gardens'):
                with self.subTest(text=text):
                    item = self._me_item(client, key)
                    self.assertEqual(item['command']['text'], old)
                    self._me_post(client, 'memory-management-actions', self._me_action(item, 'edit', text))
                    current = self._me_time(client)
                    if text == old:
                        self.assertEqual(current, stamp)
                    else:
                        self.assertGreater(current, stamp)
                    changed = self._me_item(client, key)
                    self.assertEqual(changed['command']['text'], text)
                    self.assertEqual(changed['recorded_at'], first['recorded_at'])
                    old, stamp = text, current

    def test_me_updates_unrelated_callback_cannot_stamp_the_scope(self):
        # Exercise an unrelated nested epoch touch on the same synthetic account.
        def check(stamp):
            with self.database.connect(self.me_scope) as db:
                db.execute('CREATE TEMP TABLE unrelated(scope text) ON COMMIT DROP')
                db.execute("""CREATE FUNCTION pg_temp.touch_scope() RETURNS trigger LANGUAGE plpgsql
                            SECURITY INVOKER AS $$
                            BEGIN
                              UPDATE public.cj_memory_scope SET epoch=epoch WHERE scope=NEW.scope;
                              IF NOT FOUND THEN RAISE EXCEPTION 'expected own scope'; END IF;
                              RETURN NEW;
                            END $$""")
                db.execute("""CREATE TRIGGER unrelated_touch AFTER INSERT ON unrelated
                            FOR EACH ROW EXECUTE FUNCTION pg_temp.touch_scope()""")
                sql = 'SELECT epoch,memory_updated_at FROM cj_memory_scope WHERE scope=%s'
                before = db.execute(sql, (self.me_scope,)).fetchone()
                self.assertEqual(before[1], stamp)
                db.execute('INSERT INTO unrelated VALUES (%s)', (self.me_scope,))
                self.assertEqual(db.execute(sql, (self.me_scope,)).fetchone(), before)
                db.rollback()

        with self._me_clients() as client:
            with self.database.connect(self.me_scope) as db:
                db.execute('INSERT INTO cj_memory_scope(scope) VALUES(%s)', (self.me_scope,))
            check(None)
            data = json.loads(self.raw(text='I like gardens.'))
            self._me_post(client, 'memories', data)
            stamp = self._me_time(client)
            self.assertIsNotNone(stamp)
            check(stamp)
            item = self._me_item(client, data['item_id'])
            self._me_post(client, 'memory-withdrawal-actions', self._me_action(item, 'withdraw'))
            last = self._me_time(client)
            self.assertGreater(last, stamp)
            check(last)

    def test_me_updates_time_is_database_owned(self):
        with self._me_clients() as client:
            scope = self.me_scope
            def denied(sql):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with self.database.connect(scope) as db:
                        db.execute(sql, (scope,))
            for value in ('NULL', "'2030-01-01Z'"):
                denied(f'INSERT INTO cj_memory_scope(scope,memory_updated_at) VALUES(%s,{value})')
                denied(f'INSERT INTO cj_memory_item(scope,me_changed_at) VALUES(%s,{value})')
            self.assertIsNone(self._me_time(client))
            self._me_post(client, 'memories', json.loads(self.raw(text='I prefer quiet hotels.')))
            stamp = self._me_time(client)
            self.assertIsNotNone(stamp)
            for value in ('NULL', "'2030-01-01Z'"):
                denied(f'UPDATE cj_memory_scope SET memory_updated_at={value} WHERE scope=%s')
                denied(f'UPDATE cj_memory_item SET me_changed_at={value} WHERE scope=%s')
            denied('INSERT INTO cj_memory_scope(scope) VALUES(%s) ON CONFLICT(scope) DO UPDATE SET memory_updated_at=NULL')
            with self.database.connect(scope) as db:
                returned = db.execute('UPDATE cj_memory_scope SET epoch=epoch WHERE scope=%s RETURNING memory_updated_at',
                                      (scope,)).fetchone()
                self.assertEqual(returned, (stamp,))
            with self.database.connect(self.other_scope) as db:
                self.assertIsNone(db.execute('SELECT memory_updated_at FROM cj_memory_scope WHERE scope=%s',
                                             (scope,)).fetchone())
                self.assertEqual(db.execute('UPDATE cj_memory_scope SET epoch=epoch WHERE scope=%s', (scope,)).rowcount, 0)
            self.assertEqual(self._me_time(client), stamp)
            self.assertIsNone(self._me_time(client, other=True))

    def test_me_updates_down_restores_the_original_insert_grants(self):
        # 0076 narrows the runtime role's table INSERT on both tables to the columns they had before it, and its down
        # puts the table INSERT back. Checked inside one transaction that is rolled back: the shared database keeps 76.
        tables = ('cj_memory_item', 'cj_memory_scope')
        up = (MIGRATIONS / '0076_me_memory_updates.sql').read_text()
        down = (MIGRATIONS / 'down/0076_me_memory_updates.down.sql').read_text()

        def acl(db):
            return db.execute("""SELECT c.relname, c.relacl::text, coalesce((SELECT json_agg(json_build_array(
                       a.attname, a.attacl::text) ORDER BY a.attname) FROM pg_attribute a
                     WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped AND a.attacl IS NOT NULL), '[]')::text
                FROM pg_class c WHERE c.oid IN ('public.cj_memory_item'::regclass, 'public.cj_memory_scope'::regclass)
                ORDER BY 1""").fetchall()

        def columns(db, table):
            return {r[0] for r in db.execute("""SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass
                AND attnum>0 AND NOT attisdropped""", ('public.' + table,))}

        def inserts(db, table):
            return {c for c in columns(db, table) if db.execute(
                "SELECT has_column_privilege('cj_m1_runtime', %s, %s, 'INSERT')", ('public.' + table, c)).fetchone()[0]}

        def table_insert(db, table):
            return db.execute("SELECT has_table_privilege('cj_m1_runtime', %s, 'INSERT')",
                              ('public.' + table,)).fetchone()[0]

        config = json.loads(Path(CONNINFO).read_text())
        with psycopg.connect(**config) as db:
            at76 = acl(db)
            protected = {'cj_memory_item': 'me_changed_at', 'cj_memory_scope': 'memory_updated_at'}
            for table in tables:
                self.assertFalse(table_insert(db, table))
                self.assertNotIn(protected[table], inserts(db, table))
            narrowed = {table: inserts(db, table) for table in tables}
            # Other tests leave time history behind; clear it only inside this transaction so down can run.
            db.execute("SET LOCAL session_replication_role = replica")
            db.execute('UPDATE public.cj_memory_item SET me_changed_at=NULL WHERE me_changed_at IS NOT NULL')
            db.execute('UPDATE public.cj_memory_scope SET memory_updated_at=NULL WHERE memory_updated_at IS NOT NULL')
            # A time on either table alone still refuses down, and the refusal changes nothing.
            for table, column in (('cj_memory_scope', 'memory_updated_at'), ('cj_memory_item', 'me_changed_at')):
                stamped = db.execute(f'UPDATE public.{table} SET {column}=clock_timestamp() WHERE ctid=(SELECT ctid '
                                     f'FROM public.{table} LIMIT 1)').rowcount
                self.assertEqual(stamped, 1)
                with self.assertRaisesRegex(psycopg.errors.RaiseException, 'memory time history exists'):
                    with db.transaction():
                        db.execute(down)
                self.assertEqual(acl(db), at76)
                db.execute(f'UPDATE public.{table} SET {column}=NULL')
            db.execute("SET LOCAL session_replication_role = origin")
            db.execute(down)
            at75 = acl(db)
            for table in tables:
                self.assertNotIn(protected[table], columns(db, table))
                self.assertTrue(table_insert(db, table))
                # Every column the table had before 0076 is exactly the narrowed INSERT list: none lost, none added.
                self.assertEqual(narrowed[table], columns(db, table))
            self.assertNotEqual(at75, at76)
            db.execute(up)
            self.assertEqual(acl(db), at76)
            db.execute(down)
            self.assertEqual(acl(db), at75)
            db.rollback()
            self.assertEqual(acl(db), at76)
