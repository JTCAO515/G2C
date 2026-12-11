"""#2067: deploy.hk.memory_sensitive_count on a fresh restricted PG.

scripts/pg_suites.py memory_sensitive_count. The cluster owner plays the HK operator role cj (both are the initdb
superuser); it writes the synthetic fixture rows, then the command reads them. Checks: only active items count, the
test/other split, nothing is written, the READ ONLY transaction refuses a write, and a role that FORCE RLS hides rows
from (cj_m1_runtime) is refused instead of reporting zero. Synthetic data only.
"""
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from cj_memory.typed import STORED_VERSION, packed  # noqa: E402
from deploy.hk import memory_sensitive_count as count  # noqa: E402

TEST, DEMO, OTHER = 'm4-synthetic-l-0001', 'm4-synthetic-demo-aaaaaaaaaaaa', 'formal-0123'


def raw(item, text, typed):
    value = dict(operation_id='op-' + item, item_id=item, subject='self', slot=item, kind='preference', text=text,
                 extent='long_term', context_id=None, source_id='src-' + item, source_version=1,
                 occurred_at='fixture; date unknown')
    if typed:
        value.update(version=STORED_VERSION, context_kind='legacy', context_version=None)
    return packed(value)


ITEMS = [  # (account, item, status, text, typed)
    (TEST, 'a', 'active', 'I am allergic to peanuts', False),
    (TEST, 'b', 'active', '靠窗的座位', True),
    (TEST, 'c', 'disabled', 'I have diabetes', True),          # not active: not counted
    (DEMO, 'd', 'active', '我是穆斯林，只吃清真', True),
    (DEMO, 'e', 'withdrawn', 'no pork please', False),          # not active: not counted
    (OTHER, 'f', 'active', 'I have asthma', True),
    (OTHER, 'g', 'active', 'quiet room please', False),
]


def snapshot(conn):
    return conn.execute("SELECT count(*), md5(coalesce(string_agg(scope||item_id||status||md5(original_input), ',' "
                        "ORDER BY scope, item_id), '')) FROM cj_memory_item").fetchone()


def main(config):
    owner = lambda: psycopg.connect(**config, autocommit=True)
    scopes = {name: scope_for(ISSUER, name) for name in (TEST, DEMO, OTHER)}
    with owner() as conn:
        assert conn.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone() == (True,)
        with conn.transaction():
            for scope in scopes.values():
                conn.execute('INSERT INTO cj_memory_scope(scope) VALUES (%s)', (scope,))
            for name, item, status, text, typed in ITEMS:
                body = raw(item, text, typed)
                conn.execute('INSERT INTO cj_memory_source VALUES (%s,%s,1,%s,true,true,true,true,now()+%s::interval)',
                             (scopes[name], 'src-' + item, body, '1 hour'))
                conn.execute('INSERT INTO cj_memory_item(scope,item_id,version,status,subject,slot,extent,context_id,'
                             "source_id,source_version,original_input) VALUES (%s,%s,1,%s,'self',%s,'long_term','',%s,1,%s)",
                             (scopes[name], item, status, item, 'src-' + item, body))
        before = snapshot(conn)
        groups = count.roster([TEST, DEMO], [DEMO], [])
        value = count.read(conn, groups)
        assert value == dict(version=count.VERSION, active=5, sensitive=3, sensitive_internal_test=1,
                             sensitive_demo_invitation=1, sensitive_outside_roster=1, unreadable=0), value
        assert snapshot(conn) == before and conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        print('PASS counts: active only; health/religion via sensitive(); split internal test / Demo invitation / outside roster; nothing written')

        try:
            with conn.transaction():
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                conn.execute("UPDATE cj_memory_item SET status='disabled' WHERE item_id='a'")
        except psycopg.Error as error:
            assert error.sqlstate == '25006', error.sqlstate
        else:
            raise AssertionError('READ ONLY transaction allowed a write')
        assert snapshot(conn) == before
        print('PASS the same READ ONLY transaction refuses a write (25006)')

    with psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True) as runtime:
        assert runtime.execute('SELECT count(*) FROM cj_memory_item').fetchone() == (0,)   # FORCE RLS hides every row
        try:
            count.read(runtime, groups)
        except RuntimeError as error:
            assert str(error) == 'memory_count_role_does_not_see_every_scope'
        else:
            raise AssertionError('counted with a role that RLS hides rows from')
    print('PASS a role without superuser/BYPASSRLS is refused instead of reporting zero')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_bytes()))
    # #3019: the pool Memory count (s-signin-hk.py pool-memory) on the same fresh cluster, with its own fixture.
    from signin_pool_memory_count_pg import main as pool_memory_count
    pool_memory_count(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_bytes()))
