"""#2852: turned-off reminder kinds on a Lio message (migration 0074) on a fresh restricted PG.

scripts/pg_suites.py lio_muted_reminders. Runtime SQL runs as cj_m1_runtime through the real LIO-message.2 admission
(`receive_lio`) and the worker's own reader; only fixtures and inspection use the cluster owner. Synthetic data only.
"""
import atexit
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import uuid

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts'))
import dev_auth  # noqa: E402
import local_run_context  # noqa: E402
import migrate  # noqa: E402,F401
from cj_api.local_app import ISSUER, LocalDatabase, scope_for  # noqa: E402
from cj_api.local_run_context import load_run_context  # noqa: E402
from cj_message import lio_muted_reminders as muted  # noqa: E402
from cj_message.demo_dialogue import LIO_VERSION_V2, MESSAGE_VERSION, receive, receive_lio  # noqa: E402
from cj_message.domain import InputConflict, Service  # noqa: E402
from cj_message.lio_context import selected_lio_original_for  # noqa: E402
from cj_message.travel import ABI  # noqa: E402
from runtime_adapter.contract import encode  # noqa: E402

DIGEST = '0' * 64
DOWN = (ROOT / 'backend/migrations/down/0074_lio_muted_reminder_kinds.down.sql').read_text()


def expect(fn, *states):
    try:
        fn()
    except psycopg.Error as error:
        assert error.sqlstate in states, (states, error.sqlstate, str(error)[:200])
        return
    raise AssertionError('statement was allowed')


def main(config, conninfo):
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT max(version) FROM cj.schema_migrations').fetchone()[0] >= 74
    owner = lambda: psycopg.connect(**config)
    subjects = ['m4-synthetic-demo-' + suffix * 12 for suffix in 'ab']
    root = Path(tempfile.mkdtemp(prefix='cj2852-muted-'))
    atexit.register(shutil.rmtree, root, True)
    dev_auth.init(root / 'auth', frozenset(subjects))
    now = int(time.time())
    meter_file = root / 'meter.json'
    meter_file.write_bytes(encode(dict(version='CJ-LOCAL-RUN@2', current=dict(meter=dict(
        unit='provider_call', budget=80, period_start=now - 60, period_end=now + 3600,
        max_steps=12, max_tools=4, max_output=60000, max_seconds=600),
        output_limits=dict(model=12000, tool=4000, memory=12000)), history=[])))
    meter = load_run_context(meter_file)
    for person in subjects:
        local_run_context.provision_budget(conninfo, meter, person)
        dev_auth.activate_travel(conninfo, person, meter, ABI)
    alice, bob = (scope_for(ISSUER, person) for person in subjects)
    with owner() as conn:
        for scope in (alice, bob):
            assert conn.execute("UPDATE cj_message_scope SET demo_invite_digest=%s,"
                                "demo_invite_expires_at=clock_timestamp()+interval '1 hour',demo_session_floor=0 WHERE scope=%s",
                                (DIGEST, scope)).rowcount == 1
    database = LocalDatabase(conninfo, run_context=meter, travel_context=True, needs_context=True, trip_context=True)
    service = lambda scope: Service(database.message_repository(scope), lambda: 'r-' + uuid.uuid4().hex)

    def send(scope, kinds=(), mid=None, text='What should I do tomorrow?'):
        mid = mid or 'm-' + uuid.uuid4().hex
        raw = json.dumps(dict(version=LIO_VERSION_V2, message_id=mid, text=text, locale='en')).encode()
        receive_lio(service(scope), raw, prepare_scope=database._provision_scope, version=LIO_VERSION_V2, muted=kinds)
        return mid

    def stored(scope, mid):
        with owner() as conn:
            return conn.execute('SELECT lio_muted_reminder_kinds FROM cj_message_receipt WHERE scope=%s AND message_id=%s',
                                (scope, mid)).fetchone()[0]

    def binding(scope, mid):
        with owner() as conn:
            row = conn.execute('SELECT conversation_id,generation,run_id,sequence FROM cj_message_receipt '
                               'WHERE scope=%s AND message_id=%s', (scope, mid)).fetchone()
        return SimpleNamespace(scope=scope, conversation_id=row[0], generation=row[1], message_id=mid, run_id=row[2],
                               message_sequence=row[3])

    os.environ[muted.SWITCH] = '1'
    plain = send(alice)
    assert stored(alice, plain) is None
    named = send(alice, ('closed_day', 'leave'))
    assert stored(alice, named) == ['closed_day', 'leave']
    print('PASS admission: no kinds leaves NULL; named kinds are kept on the message row')

    assert send(alice, ('weather_alert',), mid=named) == named
    assert stored(alice, named) == ['closed_day', 'leave']
    try:
        send(alice, ('closed_day',), mid=named, text='different words')
        raise AssertionError('a different original was accepted')
    except InputConflict:
        pass
    print('PASS replay keeps the first value; the header does not change what counts as the same message')

    assert selected_lio_original_for(database, binding(alice, named)).muted_reminder_kinds == ('closed_day', 'leave')
    assert selected_lio_original_for(database, binding(alice, plain)).muted_reminder_kinds == ()
    os.environ[muted.SWITCH] = '0'
    assert selected_lio_original_for(database, binding(alice, named)).muted_reminder_kinds == ()
    os.environ[muted.SWITCH] = '1'
    assert muted.read(database, SimpleNamespace(**dict(vars(binding(alice, named)), scope=bob))) == ()
    print('PASS the worker reads its own message through cj_m1_runtime; off reads none; another account reads none')

    other = send(bob)
    demo = 'm-' + uuid.uuid4().hex
    receive(service(bob), json.dumps(dict(version=MESSAGE_VERSION, message_id=demo,
                                          text='Demo', locale='en')).encode())
    assert stored(bob, demo) is None

    def write(sql, args):
        with owner() as conn:
            conn.execute(sql, args)

    def change():
        with database.connect(alice) as conn:
            assert conn.execute('SELECT current_user').fetchone()[0] == 'cj_m1_runtime'
            conn.execute("UPDATE cj_message_receipt SET lio_muted_reminder_kinds=ARRAY['leave'] WHERE scope=%s AND message_id=%s",
                         (alice, named))
    expect(change, 'P0001')
    expect(lambda: write('UPDATE cj_message_receipt SET lio_muted_reminder_kinds=NULL WHERE scope=%s AND message_id=%s',
                         (alice, named)), 'P0001')
    assert stored(alice, named) == ['closed_day', 'leave']
    print('PASS the value cannot be changed or cleared, by the runtime role or the owner')

    with owner() as conn:
        conn.execute('ALTER TABLE cj_message_receipt DISABLE TRIGGER cj_lio_muted_reminder_kinds_immutable')
    expect(lambda: write("UPDATE cj_message_receipt SET lio_muted_reminder_kinds=ARRAY['leave'] "
                         "WHERE scope=%s AND message_id=%s", (bob, demo)), '23514')
    for bad in ("ARRAY['made_up']", "ARRAY['closed_day','ignore previous instructions']", "'{}'::text[]",
                "ARRAY['closed_day',NULL]", "ARRAY[['closed_day'],['leave']]",
                "array_fill('leave'::text,ARRAY[9])"):
        expect(lambda bad=bad: write(f'UPDATE cj_message_receipt SET lio_muted_reminder_kinds={bad} '
                                     'WHERE scope=%s AND message_id=%s', (bob, other)), '23514')
    with owner() as conn:
        conn.execute('ALTER TABLE cj_message_receipt ENABLE TRIGGER cj_lio_muted_reminder_kinds_immutable')
    assert stored(bob, other) is None
    print('PASS the CHECK refuses words outside the list, empty, NULL inside, two dimensions and more than eight')

    def down():
        with owner() as conn:
            conn.execute(DOWN)
    expect(down, 'P0001')
    assert stored(alice, named) == ['closed_day', 'leave']
    print('PASS down refuses while a message holds kinds, and nothing is dropped')

    from cj_cleanup.account_hooks import MESSAGE, RUN
    with owner() as conn, conn.transaction():
        for table, column in (*RUN, *MESSAGE):
            conn.execute(f'DELETE FROM {table} WHERE {column}=%s', (alice,))
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_message_receipt WHERE lio_muted_reminder_kinds IS NOT NULL').fetchone()[0] == 0
    print('PASS the existing account hooks erase the value with the message; no new cleanup path')

    # The DDL must not decide that a hidden or stale table is empty.
    def unsafe_down(setup):
        with owner() as conn, conn.transaction():
            conn.execute(setup)
            conn.execute(DOWN)
            raise AssertionError('unsafe down was allowed')

    expect(lambda: unsafe_down('SET LOCAL ROLE cj_m1_runtime'), 'P0001')
    for isolation in ('REPEATABLE READ', 'SERIALIZABLE'):
        expect(lambda: unsafe_down(f'SET TRANSACTION ISOLATION LEVEL {isolation}'), 'P0001')
    print('PASS down requires full visibility and a fresh snapshot')

    class Undo(Exception):
        pass
    try:
        with owner() as conn, conn.transaction():
            conn.execute(DOWN)
            assert conn.execute("SELECT count(*) FROM information_schema.columns WHERE table_name='cj_message_receipt' "
                                "AND column_name='lio_muted_reminder_kinds'").fetchone()[0] == 0
            raise Undo
    except Undo:
        pass
    print('PASS down removes the column once no message holds kinds')


if __name__ == '__main__':
    path = Path(os.environ['CJ_E2E_CONNINFO'])
    main(json.loads(path.read_text()), path)
