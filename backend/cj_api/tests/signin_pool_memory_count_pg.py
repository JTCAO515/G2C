"""#3019 (coordinator 993): the pool Memory count of deploy/hk/signin_db_tool.py (`s-signin-hk.py pool-memory`) on PG.

Run by scripts/pg_suites.py memory_sensitive_count (memory_sensitive_count_pg.py calls `main` after its own checks), or
alone with CJ_E2E_CONNINFO. The cluster owner plays the HK operator role (both are the initdb superuser) and writes the
fixture: two pool accounts and one invitation account, each with items (active and candidate), extraction jobs and a
suggestion decision. Checks: the counts per group, the invitation account never counted, `single` apart from the
others, nothing written, a write refused inside the same READ ONLY transaction, and the RLS-hidden runtime role
refused instead of reporting zero. Synthetic data only.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from cj_api.local_app import ISSUER, scope_for  # noqa: E402
from cj_memory.typed import packed  # noqa: E402
from deploy.hk import signin_db_tool as tool  # noqa: E402

POOL_A, POOL_B = 'm4-synthetic-demo-' + 'poolcount001', 'm4-synthetic-demo-' + 'poolcount002'
INVITE = 'm4-synthetic-demo-' + 'invitecount1'
# account: (item statuses, job states, decision operations)
FIXTURE = {POOL_A: (['active', 'candidate'], ['completed'], ['confirm']),
           POOL_B: (['candidate', 'candidate', 'withdrawn'], ['completed', 'failed'], ['reject']),
           INVITE: (['active', 'active', 'candidate'], ['completed', 'completed'], ['confirm', 'reject'])}
HEX = '0' * 64


def raw(item):
    return packed(dict(operation_id='op-' + item, item_id=item, subject='self', slot=item, kind='preference',
                       text='Synthetic fixture preference', extent='long_term', context_id=None, source_id='src-' + item,
                       source_version=1, occurred_at='fixture; date unknown'))


def seed(conn):
    with conn.transaction():
        for account, (statuses, states, operations) in FIXTURE.items():
            scope = scope_for(ISSUER, account)
            conn.execute('INSERT INTO cj_memory_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING', (scope,))
            for n, status in enumerate(statuses):
                item = '%s-item-%d' % (account[-3:], n)
                body = raw(item)
                conn.execute('INSERT INTO cj_memory_source VALUES (%s,%s,1,%s,true,true,true,true,now()+%s::interval)',
                             (scope, 'src-' + item, body, '1 hour'))
                conn.execute('INSERT INTO cj_memory_item(scope,item_id,version,status,subject,slot,extent,context_id,'
                             "source_id,source_version,original_input) VALUES (%s,%s,1,%s,'self',%s,"
                             "'long_term','',%s,1,%s)", (scope, item, status, item, 'src-' + item, body))
            for n, state in enumerate(states):
                key = sha256(('%s-%d' % (account, n)).encode()).hexdigest()
                conn.execute('INSERT INTO cj_memory_history_job(scope,job_id,attempt_id,source_key,stream_key,'
                             'original_input,batch,memory_epoch,state,processed,candidate) '
                             'VALUES (%s,%s,%s,%s,%s,%s,%s,1,%s,0,%s)',
                             (scope, 'job-%d' % n, 'attempt-%d' % n, key, HEX[:-1] + str(n), b'{}', b'{}', state,
                              b'{}' if state == 'completed' else None))
            for n, operation in enumerate(operations):
                conn.execute('INSERT INTO cj_memory_history_candidate_action(scope,action_id,candidate_id,job_id,'
                             'attempt_id,operation,original_input,receipt,previous_source_id) '
                             "VALUES (%s,%s,%s,'job-0','attempt-0',%s,%s,%s,'src-x')",
                             (scope, 'action-%d' % n, 'candidate-%d' % n, operation, b'{}', b'{}'))


def snapshot(conn):
    return tuple(conn.execute('SELECT count(*), md5(coalesce(string_agg(scope || %s, \',\' ORDER BY scope), \'\')) FROM '
                              + table, ('-',)).fetchone() for table in
                 ('cj_memory_item', 'cj_memory_history_job', 'cj_memory_history_candidate_action'))


def main(config):
    with psycopg.connect(**config, autocommit=True) as conn:
        assert conn.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone() == (True,)
        seed(conn)
        before = snapshot(conn)
        whole = tool.pool_memory(conn, [POOL_A, POOL_B], None)
        assert whole == dict(version='G2C-signin-pool-memory-count.1', roster_accounts=2, groups=dict(pool=dict(
            accounts=2, accounts_with_items=2, accounts_with_any_memory_row=2,
            items=dict(active=1, candidate=3, disabled=0, withdrawn=1),
            extraction_jobs=dict(pending=0, inflight=0, unknown=0, completed=2, cancelled=0, failed=1),
            decisions=dict(confirm=1, reject=1)))), whole
        text = json.dumps(whole)
        assert 'm4-synthetic' not in text and ISSUER not in text and 'item' not in text.replace('items', '')
        print('PASS pool counts: items by status (suggestions are candidate items), jobs by state, decisions; the '
              'invitation account is not counted; counts only')

        split = tool.pool_memory(conn, [POOL_A, POOL_B], POOL_A)
        assert split['groups'] == dict(
            single=dict(accounts=1, accounts_with_items=1, accounts_with_any_memory_row=1,
                        items=dict(active=1, candidate=1, disabled=0, withdrawn=0),
                        extraction_jobs=dict(pending=0, inflight=0, unknown=0, completed=1, cancelled=0, failed=0),
                        decisions=dict(confirm=1, reject=0)),
            others=dict(accounts=1, accounts_with_items=1, accounts_with_any_memory_row=1,
                        items=dict(active=0, candidate=2, disabled=0, withdrawn=1),
                        extraction_jobs=dict(pending=0, inflight=0, unknown=0, completed=1, cancelled=0, failed=1),
                        decisions=dict(confirm=0, reject=1))), split
        assert POOL_A not in json.dumps(split)
        empty = tool.pool_memory(conn, [], None)['groups']['pool']
        assert (empty['accounts'], empty['accounts_with_items'], empty['items']['candidate']) == (0, 0, 0)
        only = tool.pool_memory(conn, [POOL_A], POOL_A)['groups']['others']
        assert only['accounts'] == only['accounts_with_any_memory_row'] == 0
        assert snapshot(conn) == before and conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        print('PASS single apart from the others, never shown; empty groups count 0; nothing written')

        try:
            with conn.transaction():
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                conn.execute("UPDATE cj_memory_item SET status='disabled' WHERE scope=%s", (scope_for(ISSUER, POOL_A),))
        except psycopg.Error as error:
            assert error.sqlstate == '25006', error.sqlstate
        else:
            raise AssertionError('READ ONLY transaction allowed a write')
        assert snapshot(conn) == before
        print('PASS the same READ ONLY transaction refuses a write (25006)')

    with psycopg.connect(**dict(config, user='cj_m1_runtime'), autocommit=True) as runtime:
        assert runtime.execute('SELECT count(*) FROM cj_memory_item').fetchone() == (0,)   # FORCE RLS hides every row
        try:
            tool.pool_memory(runtime, [POOL_A, POOL_B], None)
        except RuntimeError as error:
            assert str(error) == 'role does not see every scope'
        else:
            raise AssertionError('counted with a role that RLS hides rows from')
    print('PASS a role without superuser/BYPASSRLS is refused instead of reporting zero')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_bytes()))
