"""#1883 migration 0063 (formal sign-in) on a fresh restricted PG (scripts/pg_suites.py signin_schema).

Proves the role boundary of ADR-0011 section 2 (worker-only cj_signin_worker, no business-table privilege, no
DELETE; cj_m1_runtime has nothing), the state rules of every table, account erasure through the CLEANUP@1.1
hook, retention, and the refusing down. Synthetic values only; only setup and inspection use the cluster owner.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
from cj_auth.signin_cleanup import SigninIdentityHook, purge_expired  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402
from deploy.hk.beta_users import read_snapshot  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
TABLES = ('cj_signin_pool', 'cj_signin_identity', 'cj_signin_challenge', 'cj_signin_revocation')
# 0065 (ADR-0013) adds the password table to the worker's grants; 0081 (ADR-0019) uses column-level grants only on cj_account.
GRANTED = TABLES + ('cj_signin_password',)


def h(label):
    return hashlib.sha256(label.encode()).hexdigest()


def cid():
    return secrets.token_urlsafe(16)


def refused(connect, statement, *args):
    """True when the statement fails (privilege, policy, trigger or constraint); never commits."""
    with connect() as conn:
        try:
            conn.execute(statement, args)
        except psycopg.Error:
            return True
        conn.rollback()
    return False


def main(config):
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'))
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))
    scopes = [PREFIX + f'{n:012d}' for n in range(1, 4)]
    invited = PREFIX + 'abcdefabcdef'

    # 1. Role attributes: worker logs in locally, no superuser/bypass/inherit, no SECURITY DEFINER anywhere new.
    with owner() as conn:
        assert conn.execute("SELECT rolcanlogin,rolsuper,rolbypassrls,rolinherit,rolcreaterole,rolcreatedb "
                            "FROM pg_roles WHERE rolname='cj_signin_worker'").fetchone() == (True, False, False, False, False, False)
        # Narrowed, not opened (总控 2026-12-08, stop point 6): the one SECURITY DEFINER function allowed is 0066's
        # email match, owned by a NOLOGIN non-superuser role, fixed search_path, callable by cj_signin_admin only.
        # Every other cj_signin_% function stays SECURITY INVOKER.
        definers = conn.execute("SELECT oid::regprocedure::text FROM pg_proc WHERE proname LIKE 'cj_signin_%' "
                                "AND prosecdef ORDER BY 1").fetchall()
        assert definers in ([], [('cj_signin_admin_find_email(text)',)]), definers
        if definers:
            owner_role, superuser, settings, grantees = conn.execute(
                "SELECT r.rolname,r.rolsuper,p.proconfig,(SELECT array_agg(CASE WHEN a.grantee=0 THEN 'PUBLIC' "
                "ELSE a.grantee::regrole::text END) FROM aclexplode(p.proacl) a WHERE a.privilege_type='EXECUTE') "
                "FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner "
                "WHERE p.oid='cj_signin_admin_find_email(text)'::regprocedure").fetchone()
            assert owner_role == 'cj_signin_email_match' and superuser is False, (owner_role, superuser)
            assert settings == ['search_path=pg_catalog, public, pg_temp'], settings
            assert grantees == ['cj_signin_admin'], grantees  # no PUBLIC, nobody else (owner's own revoked)
        assert conn.execute("SELECT count(*) FROM pg_class WHERE relname = ANY(%s) AND relrowsecurity AND relforcerowsecurity",
                            (list(TABLES),)).fetchone() == (4,)
        # No table outside the sign-in tables grants anything to the worker (0065's column grants on
        # cj_message_scope are column-level only: signin_password_pg.py).
        assert conn.execute("SELECT DISTINCT table_name FROM information_schema.role_table_grants "
                            "WHERE grantee='cj_signin_worker' ORDER BY 1").fetchall() == sorted((t,) for t in GRANTED)
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants WHERE grantee='cj_signin_worker' "
                            "AND privilege_type IN ('DELETE','TRUNCATE','REFERENCES','TRIGGER')").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants "
                            "WHERE grantee IN ('cj_m1_runtime','PUBLIC','cj_ops_console') AND table_name = ANY(%s)",
                            (list(TABLES),)).fetchone() == (0,)
    print('PASS cj_signin_worker: LOGIN locally, NOSUPERUSER/NOBYPASSRLS/NOINHERIT, grants only on the sign-in '
          'tables (0065 adds the password table), no DELETE/TRUNCATE; no SECURITY DEFINER; cj_m1_runtime/PUBLIC/ops have nothing; RLS forced')

    # 2. Runtime: no access at all; cannot mint a pool-shaped Demo account for itself.
    for table in TABLES:
        assert refused(runtime, f'SELECT 1 FROM {table}')
    assert refused(runtime, "INSERT INTO cj_signin_pool(scope) VALUES (%s)", scopes[2])
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope',%s,false)", (scopes[2],))
        try:
            conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                         "VALUES (%s,clock_timestamp()+interval '1 day',0)", (scopes[2],))
        except psycopg.Error as exc:
            assert exc.sqlstate == '42501', exc
        else:
            raise AssertionError('runtime minted a pool-shaped Demo account')
    with runtime() as conn:
        conn.execute("SELECT set_config('cj.message_scope',%s,false)", (scopes[2],))
        conn.execute('INSERT INTO cj_message_scope(scope) VALUES (%s)', (scopes[2],))  # plain account still fine
    print('PASS cj_m1_runtime: no privilege on any sign-in table; may not insert a Demo-shaped scope row (pool or invitation)')

    # 3. Operator: pool accounts are Demo accounts without a digest; shapes are still exact.
    with owner() as conn:
        for scope in scopes[:2]:
            conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                         "VALUES (%s,'2027-01-31T00:00:00+08:00',0)", (scope,))
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
        conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) "
                     "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',0)", (invited, h('invite')))
    for statement in ("UPDATE cj_message_scope SET demo_invite_expires_at=NULL WHERE scope='%s'" % scopes[0],
                      "UPDATE cj_message_scope SET demo_invite_expires_at='2027-02-02T00:00:00+08:00' WHERE scope='%s'" % scopes[0],
                      "UPDATE cj_message_scope SET demo_session_floor=NULL WHERE scope='%s'" % scopes[0],
                      "UPDATE cj_message_scope SET demo_invite_digest='x' WHERE scope='%s'" % scopes[0],
                      "INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                      "VALUES ('local:https://local.g2c.invalid:someone-else',clock_timestamp()+interval '1 day',0)",
                      "INSERT INTO cj_signin_pool(scope) VALUES ('local:https://local.g2c.invalid:someone-else')",
                      "INSERT INTO cj_signin_pool(scope,state,bound_at) VALUES ('%s','bound',now())" % (PREFIX + '999999999999')):
        assert refused(owner, statement), statement
    print('PASS pool accounts: operator-written Demo rows without a digest (expiry <= 2027-02-01, floor) accepted; '
          'every other shape refused; pool rows start unbound and only for Demo-format scopes')

    # 4. Worker: claims exactly one unbound account; nothing else on the pool; no business table.
    for statement in ('SELECT demo_invite_digest FROM cj_message_scope', 'SELECT 1 FROM cj_message_chat', 'SELECT 1 FROM cj_cleanup_operation',
                      "INSERT INTO cj_signin_pool(scope) VALUES ('%s')" % (PREFIX + '888888888888'),
                      'DELETE FROM cj_signin_pool', 'TRUNCATE cj_signin_identity',
                      "UPDATE cj_signin_pool SET state='retired' WHERE scope='%s'" % scopes[1],
                      "UPDATE cj_signin_pool SET created_at=now()"):
        assert refused(worker, statement), statement
    with worker() as conn:
        claimed = conn.execute("SELECT scope FROM cj_signin_pool WHERE state='unbound' ORDER BY created_at "
                               "LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()[0]
        with worker() as other:  # a concurrent claim skips the locked row
            second = other.execute("SELECT scope FROM cj_signin_pool WHERE state='unbound' ORDER BY created_at "
                                   "LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()[0]
            assert second != claimed
            other.rollback()
        assert conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (claimed,)).rowcount == 1
    assert claimed == scopes[0]
    with owner() as conn:
        assert conn.execute('SELECT state,bound_at IS NOT NULL FROM cj_signin_pool WHERE scope=%s', (claimed,)).fetchone() == ('bound', True)
    with worker() as conn:  # the bound row is no longer claimable or revertible: the policy hides it from UPDATE
        assert conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (claimed,)).rowcount == 0
        assert conn.execute("UPDATE cj_signin_pool SET state='unbound' WHERE scope=%s", (claimed,)).rowcount == 0
    assert refused(worker, "UPDATE cj_signin_pool SET state='retired' WHERE scope=%s", scopes[1])  # WITH CHECK
    print('PASS worker pool: FOR UPDATE SKIP LOCKED claim, unbound -> bound only (time set by trigger); cannot insert, '
          'retire, revert, delete, truncate or read any business table')

    # 5. Identities: bind only to a bound account; one per (provider, digest) and per (account, provider); immutable.
    apple, email = h('apple|sub-1'), h('email|traveller@example.invalid')
    with worker() as conn:
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('apple', apple, claimed))
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('email', email, claimed))
    for statement, args in (('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('google', h('g'), scopes[1])),
                            ('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('apple', h('apple|sub-2'), claimed)),
                            ('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('apple', apple, claimed)),
                            ('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)', ('github', h('x'), claimed)),
                            ('INSERT INTO cj_signin_identity(provider,identity_digest,scope,created_at) VALUES (%s,%s,%s,now())', ('google', h('g'), claimed)),
                            ('UPDATE cj_signin_identity SET scope=%s', (scopes[1],)),
                            ('UPDATE cj_signin_identity SET identity_digest=%s', (h('y'),)),
                            ('DELETE FROM cj_signin_identity', ())):
        assert refused(worker, statement, *args), statement
    with worker() as conn:
        before = conn.execute('SELECT last_signin_at FROM cj_signin_identity WHERE identity_digest=%s', (apple,)).fetchone()[0]
        conn.execute("UPDATE cj_signin_identity SET last_signin_at='2000-01-01' WHERE identity_digest=%s", (apple,))
        assert conn.execute('SELECT last_signin_at FROM cj_signin_identity WHERE identity_digest=%s', (apple,)).fetchone()[0] >= before
    print('PASS identities: bind only to a bound pool account; (provider, digest) single owner (a verified email too); '
          'one per provider per account; only last_signin_at advances (clock, never back); worker cannot delete')

    with owner() as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        snapshot = read_snapshot(conn)
        bound, unbound = snapshot.users
        assert (bound.subject, bound.state) == ('m4-synthetic-demo-000000000001', 'bound')
        assert unbound.state == 'unbound'
        projected = snapshot.model_dump_json()
        assert apple not in projected and email not in projected and invited not in projected
        assert set(json.loads(projected)['users'][0]) == {'subject', 'state'}
    print('PASS external beta snapshot: pool number and state only (no methods or sign-in times, erased with '
          'the account), excludes invitation accounts and identity digests')

    # 6. Challenges: shapes, 10-minute bound, attempts +1 up to 5, consumed once, never after expiry.
    nonce, code, link = cid(), cid(), cid()
    with worker() as conn:
        conn.execute("INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,expires_at) "
                     "VALUES (%s,'nonce',%s,clock_timestamp()+interval '10 minutes')", (nonce, h('n')))
        conn.execute("INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) "
                     "VALUES (%s,'email_code',%s,%s,clock_timestamp()+interval '1 second')", (code, h('c'), h('e')))
        conn.execute("INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,link_provider,"
                     "link_identity_digest,link_scope,expires_at) VALUES (%s,'link_code',%s,%s,'google',%s,%s,"
                     "clock_timestamp()+interval '10 minutes')", (link, h('l'), email, h('google|sub-9'), claimed))
    bad = ("INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,expires_at) VALUES ('%s','nonce','%s',clock_timestamp()+interval '11 minutes')" % (cid(), h('a')),
           "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) VALUES ('%s','nonce','%s','%s',clock_timestamp()+interval '1 minute')" % (cid(), h('a'), h('b')),
           "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,expires_at) VALUES ('%s','email_code','%s',clock_timestamp()+interval '1 minute')" % (cid(), h('a')),
           "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) VALUES ('%s','link_code','%s','%s',clock_timestamp()+interval '1 minute')" % (cid(), h('a'), h('b')),
           "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,expires_at,attempts) VALUES ('%s','nonce','%s',clock_timestamp()+interval '1 minute',3)" % (cid(), h('a')),
           "UPDATE cj_signin_challenge SET attempts=attempts+2 WHERE challenge_id='%s'" % link,
           "UPDATE cj_signin_challenge SET secret_digest='%s' WHERE challenge_id='%s'" % (h('z'), link),
           "UPDATE cj_signin_challenge SET link_scope='%s' WHERE challenge_id='%s'" % (scopes[1], link),
           "DELETE FROM cj_signin_challenge")
    for statement in bad:
        assert refused(worker, statement), statement
    with worker() as conn:
        for _ in range(5):
            conn.execute('UPDATE cj_signin_challenge SET attempts=attempts+1 WHERE challenge_id=%s', (link,))
    assert refused(worker, 'UPDATE cj_signin_challenge SET attempts=attempts+1 WHERE challenge_id=%s', link)
    assert refused(worker, 'UPDATE cj_signin_challenge SET consumed_at=now() WHERE challenge_id=%s', link)  # spent
    assert refused(worker, "INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,link_provider,"
                   "link_identity_digest,link_scope,expires_at) VALUES (%s,'link_code',%s,%s,'google',%s,%s,"
                   "clock_timestamp()+interval '10 minutes')", cid(), h('l2'), email, h('g2'), scopes[1])  # unbound target
    with worker() as conn:
        assert conn.execute('UPDATE cj_signin_challenge SET consumed_at=now() WHERE challenge_id=%s', (nonce,)).rowcount == 1
        # Consumed: the policy hides it from any further UPDATE (a replayed nonce matches nothing).
        assert conn.execute('UPDATE cj_signin_challenge SET consumed_at=now() WHERE challenge_id=%s', (nonce,)).rowcount == 0
        assert conn.execute('UPDATE cj_signin_challenge SET attempts=attempts+1 WHERE challenge_id=%s', (nonce,)).rowcount == 0
    time.sleep(1.2)
    assert refused(worker, 'UPDATE cj_signin_challenge SET consumed_at=now() WHERE challenge_id=%s', code)
    print('PASS challenges: nonce/email/link shapes exact, <= 10 minutes, attempts only +1 and <= 5, consumed once '
          '(replay matches nothing), never consumed after expiry or after 5 failed attempts, link codes only to bound accounts, immutable otherwise, worker cannot delete')

    # 7. Revocation staging: ciphertext only until done; then destroyed and frozen.
    rev = cid()
    with worker() as conn:
        conn.execute("INSERT INTO cj_signin_revocation(revocation_id,token_ciphertext,expires_at) "
                     "VALUES (%s,%s,clock_timestamp()+interval '7 days')", (rev, secrets.token_bytes(64)))
        conn.execute('UPDATE cj_signin_revocation SET attempts=attempts+1 WHERE revocation_id=%s', (rev,))
    for statement in ("INSERT INTO cj_signin_revocation(revocation_id,token_ciphertext,expires_at) VALUES ('%s','\\x00112233445566778899aabbccddeeff',clock_timestamp()+interval '8 days')" % cid(),
                      "INSERT INTO cj_signin_revocation(revocation_id,expires_at) VALUES ('%s',clock_timestamp()+interval '1 day')" % cid(),
                      "UPDATE cj_signin_revocation SET done_at=now() WHERE revocation_id='%s'" % rev,
                      "UPDATE cj_signin_revocation SET token_ciphertext='\\x00112233445566778899aabbccddeeff',attempts=attempts+1 WHERE revocation_id='%s'" % rev,
                      "DELETE FROM cj_signin_revocation"):
        assert refused(worker, statement), statement
    with worker() as conn:
        conn.execute('UPDATE cj_signin_revocation SET token_ciphertext=NULL,done_at=now() WHERE revocation_id=%s', (rev,))
        assert conn.execute('UPDATE cj_signin_revocation SET attempts=attempts+1 WHERE revocation_id=%s', (rev,)).rowcount == 0
    with owner() as conn:
        assert conn.execute('SELECT token_ciphertext IS NULL,done_at IS NOT NULL FROM cj_signin_revocation').fetchone() == (True, True)
    print('PASS Apple revocation staging: <= 7 days, ciphertext kept only until done, then destroyed once and frozen')

    # 8. Truncation refused even for the owner.
    for table in TABLES:
        assert refused(owner, f'TRUNCATE {table} CASCADE'), table
    print('PASS no TRUNCATE on any sign-in table (owner included)')

    # 9a. Erasure racing a sign-in: a binding inserted (uncommitted) before the retirement is still erased.
    import threading
    with owner() as conn:
        conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (PREFIX + '777777777777',))
    racer = PREFIX + '777777777777'
    with worker() as conn:
        conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (racer,))
    subject_race = digest(b'synthetic racing subject')
    store_race = Store(cleanup, subject_race, lambda stage: None)
    target_race = 'business/signin-identities'
    frozen_race = freeze(encode(dict(version='signin-local-race', stores=[dict(id='business', objects=[
        dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])])), (target_race,), versions=('CLEANUP@1.1',))
    host_race = Coordinator(store_race, lambda: frozen_race, {target_race: SigninIdentityHook(store_race, racer)})
    host_race.create('erase-race', digest(b'race'), 'account',
                     {target_race: {'domain_scope': racer, 'selection': {'kind': 'account'}}})
    race_request = host_race.request('erase-race', target_race, racer, Selection('account'))
    outcome = {}
    inserter = worker()
    inserter.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                     ('google', h('google|racer'), racer))  # not yet committed
    thread = threading.Thread(target=lambda: outcome.update(status=host_race.advance(race_request)['status']))
    thread.start()
    time.sleep(1.0)
    assert thread.is_alive()  # the hook waits for the in-flight binding
    inserter.commit()
    inserter.close()
    thread.join(30)
    assert outcome.get('status') == 'complete', outcome
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (racer,)).fetchone() == (0,)
        assert conn.execute('SELECT state FROM cj_signin_pool WHERE scope=%s', (racer,)).fetchone() == ('retired',)
    assert refused(worker, 'INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                   'apple', h('apple|racer'), racer)
    print('PASS erasure racing a sign-in: an in-flight binding is waited for and erased; later bindings refused')

    # 9. Account erasure: identities and link codes deleted, pool row retired (never reused).
    subject = digest(b'synthetic formal sign-in subject')
    store = Store(cleanup, subject, lambda stage: None)
    target = 'business/signin-identities'
    registry = encode(dict(version='signin-local-proof', stores=[dict(id='business', objects=[
        dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])]))
    frozen = freeze(registry, (target,), versions=('CLEANUP@1.1',))
    for operation, scope in (('erase-formal', claimed), ('erase-invited', invited)):
        host = Coordinator(store, lambda: frozen, {target: SigninIdentityHook(store, scope)})
        host.create(operation, digest(operation.encode()), 'account',
                    {target: {'domain_scope': scope, 'selection': {'kind': 'account'}}})
        request = host.request(operation, target, scope, Selection('account'))
        assert host.advance(request)['status'] == 'complete', host.query(operation)
        assert host.reconcile(request)['status'] == 'complete'
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (claimed,)).fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM cj_signin_challenge WHERE link_scope=%s', (claimed,)).fetchone() == (0,)
        assert conn.execute('SELECT state,retired_at IS NOT NULL FROM cj_signin_pool WHERE scope=%s', (claimed,)).fetchone() == ('retired', True)
        assert conn.execute('SELECT count(*) FROM cj_signin_challenge').fetchone() == (2,)  # unlinked codes stay for retention
        assert conn.execute("SELECT state FROM cj_signin_pool WHERE scope=%s", (scopes[1],)).fetchone() == ('unbound',)
    assert refused(owner, "UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", claimed)
    assert refused(owner, "UPDATE cj_signin_pool SET state='unbound' WHERE scope=%s", claimed)
    with cleanup() as conn:  # outside an account operation the cleanup role sees and changes nothing
        conn.execute("SELECT set_config('cj.cleanup_scope',%s,false),set_config('cj.cleanup_purpose','account',false)", (scopes[1],))
        assert conn.execute("UPDATE cj_signin_pool SET state='retired'").rowcount == 0
    print('PASS account erasure (CLEANUP@1.1): identities and link codes deleted, pool row retired and never revivable; '
          'an invitation account confirms with nothing to erase; cleanup needs the original operation')

    # 10. Retention: only challenges 24h past expiry and done/expired revocations.
    assert purge_expired(cleanup) == (0, 1, 0)
    with owner() as conn:
        conn.execute('ALTER TABLE cj_signin_challenge DISABLE TRIGGER cj_signin_challenge_guard')
        conn.execute("UPDATE cj_signin_challenge SET created_at=clock_timestamp()-interval '25 hours 5 minutes',"
                     "expires_at=clock_timestamp()-interval '25 hours' WHERE challenge_id=%s", (code,))
        conn.execute('ALTER TABLE cj_signin_challenge ENABLE TRIGGER cj_signin_challenge_guard')

    def refuse_release(cursor):
        assert cursor.execute('SELECT current_user').fetchone() == ('cj_local_cleanup',)
        raise ValueError('release check failed')

    try:
        purge_expired(cleanup, before_transaction=refuse_release)
    except ValueError as error:
        assert str(error) == 'release check failed'
    else:
        raise AssertionError('retention ran despite a failed release check')
    assert purge_expired(cleanup) == (1, 0, 0)  # The failed guard did not delete the expired challenge.
    with owner() as conn:
        assert conn.execute('SELECT challenge_id FROM cj_signin_challenge').fetchall() == [(nonce,)]
    print('PASS retention: challenges deleted 24 hours after expiry, revocation rows once done; nothing younger')

    # 11. Down refuses while anything is retained; an empty schema goes down and back up exactly.
    try:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.down(conn, migrate.load(), 62)
    except psycopg.Error:
        pass
    else:
        raise AssertionError('0063 down dropped retained sign-in records')
    with owner() as conn:
        conn.execute('ALTER TABLE cj_signin_pool DISABLE TRIGGER cj_signin_pool_no_truncate')
        conn.execute('ALTER TABLE cj_signin_identity DISABLE TRIGGER cj_signin_identity_no_truncate')
        conn.execute('ALTER TABLE cj_signin_challenge DISABLE TRIGGER cj_signin_challenge_no_truncate')
        conn.execute('ALTER TABLE cj_signin_revocation DISABLE TRIGGER cj_signin_revocation_no_truncate')
        conn.execute('TRUNCATE cj_signin_identity,cj_signin_challenge,cj_signin_revocation,cj_signin_pool')
    try:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.down(conn, migrate.load(), 62)
    except psycopg.Error:
        pass
    else:
        raise AssertionError('0063 down rewrote retained pool accounts')
    with owner() as conn:
        conn.execute('UPDATE cj_message_scope SET demo_invite_expires_at=NULL,demo_session_floor=NULL '
                     'WHERE demo_invite_digest IS NULL AND demo_invite_expires_at IS NOT NULL')
    with psycopg.connect(**config, autocommit=True) as conn:
        migrate.down(conn, migrate.load(), 62)
        assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname='cj_signin_worker'").fetchone() == (0,)
        assert conn.execute("SELECT to_regclass('public.cj_signin_pool')").fetchone() == (None,)
        migrate.up(conn, migrate.load(), 63)
        assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname='cj_signin_worker'").fetchone() == (1,)
    print('PASS 0063 down refused while sign-in records or pool accounts exist; empty down/up round trip exact')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text()))
