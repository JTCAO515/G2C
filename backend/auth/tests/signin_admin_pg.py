"""#1883 user admin P1: migration 0066 and the staff read on a fresh restricted PG (scripts/pg_suites.py signin_admin).
Schema: cj_signin_admin reads only the listed columns, sees formal pool rows of cj_message_scope and nothing of an
invitation account or a business table, never updates or deletes, and only inserts its own audit; nobody else touches
the audit; retention after 12 months; account erasure clears the account from the audit (both hooks, either order,
and against a racing lookup); the refusing down.
Read: the account list (states, methods, times, suspension, session floor; nothing of a retired account but its
times), the email lookup (verified email only, digest never answered), one audit row per call in the same
transaction, and no answer when the audit cannot be written.
Synthetic values only; the cluster owner is used only for setup and inspection.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
from cj_auth.formal_signin import _mac  # noqa: E402
from cj_auth.signin_admin import SigninAdmin, Unavailable  # noqa: E402
from cj_auth.signin_cleanup import SigninIdentityHook, SigninStaffAuditHook, purge_expired  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402
from deploy.hk import schema as hk_schema  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
KEY = b'i' * 32
COLUMNS = {('cj_signin_pool', c, 'SELECT') for c in ('scope', 'state', 'bound_at', 'retired_at')} | {
    ('cj_signin_identity', c, 'SELECT') for c in ('provider', 'scope', 'created_at', 'last_signin_at')} | {
    ('cj_message_scope', c, 'SELECT') for c in ('scope', 'demo_revoked_at', 'demo_session_floor')} | {
    ('cj_signin_staff_audit', c, 'INSERT') for c in ('staff_ref', 'action', 'scope')} | {
    # 0067 (user admin P3): the staff writes and the password method; signin_admin_actions_pg.py tests them.
    ('cj_message_scope', c, 'UPDATE') for c in ('demo_revoked_at', 'demo_session_floor')} | {
    ('cj_signin_password', c, 'SELECT') for c in ('scope', 'updated_at')} | {
    # 0081 (#2563, ADR-0019): staff read of the account roster and active<->suspended updates only.
    ('cj_account', c, 'SELECT') for c in ('scope', 'subject', 'source', 'state', 'created_at', 'updated_at',
                                          'suspended_at', 'erased_at', 'expires_at')} | {
    ('cj_account', 'state', 'UPDATE')}


def h(label):
    return hashlib.sha256(label.encode()).hexdigest()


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
    owner = lambda: psycopg.connect(**config)  # noqa: E731
    admin_db = lambda: psycopg.connect(**dict(config, user='cj_signin_admin'))  # noqa: E731
    worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'))  # noqa: E731
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))  # noqa: E731
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))  # noqa: E731
    bound, fresh, retired = (PREFIX + f'{n:012d}' for n in range(1, 4))
    invited = PREFIX + 'abcdefabcdef'
    admin = SigninAdmin(KEY, admin_db)

    with owner() as conn:
        for scope in (bound, fresh, retired):
            conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                         "VALUES (%s,'2027-01-31T00:00:00+08:00',1765000000)", (scope,))
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
        conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) "
                     "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',5)", (invited, h('invite')))
        conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope IN (%s,%s)", (bound, retired))
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                     ('apple', h('apple-sub'), bound))
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                     ('google', h('google-sub'), bound))
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                     ('email', _mac(KEY, 'email', 'held@example.com'), bound))
        conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                     ('google', h('gone-sub'), retired))
        # Erasure of `retired`: identities deleted, pool row retired, Demo row revoked (as the cleanup does).
        conn.execute('DELETE FROM cj_signin_identity WHERE scope=%s', (retired,))
        conn.execute("UPDATE cj_signin_pool SET state='retired' WHERE scope=%s", (retired,))
        conn.execute('UPDATE cj_message_scope SET demo_revoked_at=clock_timestamp() WHERE scope=%s', (bound,))

    # 1. Role: logs in locally, no superuser, bypass, inheritance, role or database creation.
    with owner() as conn:
        assert conn.execute("SELECT rolcanlogin,rolsuper,rolbypassrls,rolinherit,rolcreaterole,rolcreatedb "
                            "FROM pg_roles WHERE rolname='cj_signin_admin'").fetchone() == (
                                True, False, False, False, False, False)
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants "
                            "WHERE grantee='cj_signin_admin'").fetchone() == (0,)  # column grants only
        granted = set(conn.execute("SELECT table_name,column_name,privilege_type FROM information_schema.column_privileges "
                                   "WHERE grantee='cj_signin_admin'").fetchall())
        assert granted == COLUMNS, granted ^ COLUMNS
        # The one SECURITY DEFINER function: the email match, owned by a NOLOGIN non-superuser role that reads
        # verified-email digests only; fixed search_path; EXECUTE for cj_signin_admin alone.
        # 0066 email match and 0081 dynamic account provisioners are the only SECURITY DEFINER functions in public.
        assert conn.execute("SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                            "WHERE n.nspname='public' AND p.prosecdef ORDER BY 1").fetchall() == [
            ('cj_account_provision_dynamic(text,timestamp with time zone)',),
            ('cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)',),
            ('cj_signin_admin_find_email(text)',)]
        assert conn.execute("SELECT r.rolname,r.rolsuper,r.rolcanlogin,r.rolbypassrls,r.rolinherit,p.proconfig "
                            "FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner "
                            "WHERE p.oid='cj_signin_admin_find_email(text)'::regprocedure").fetchone() == (
                                'cj_signin_email_match', False, False, False, False,
                                ['search_path=pg_catalog, public, pg_temp'])
        assert conn.execute("SELECT array_agg(a.grantee::regrole::text) FROM pg_proc p, aclexplode(p.proacl) a "
                            "WHERE p.oid='cj_signin_admin_find_email(text)'::regprocedure").fetchone() == (
                                ['cj_signin_admin'],)  # no PUBLIC entry, nobody else
        for role, allowed in (('public', False), ('cj_signin_admin', True), ('cj_signin_worker', False),
                              ('cj_m1_runtime', False), ('cj_local_cleanup', False)):
            assert conn.execute("SELECT has_function_privilege(%s,'cj_signin_admin_find_email(text)','EXECUTE')",
                                (role,)).fetchone() == (allowed,), role
        match = set(conn.execute("SELECT table_name,column_name,privilege_type FROM information_schema.column_privileges "
                                 "WHERE grantee='cj_signin_email_match'").fetchall())
        assert match == {('cj_signin_identity', c, 'SELECT') for c in ('provider', 'identity_digest', 'scope')}, match
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants "
                            "WHERE grantee='cj_signin_email_match'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM pg_auth_members WHERE roleid='cj_signin_email_match'::regrole "
                            "OR member='cj_signin_email_match'::regrole").fetchone() == (0,)  # nobody acts as the owner
        # A Hong Kong restore replays a --no-owner dump: the function ends up owned by the restoring superuser.
        # The restore's reset (deploy/hk/schema.py) puts owner and ACL back, and the readback proves them.
        hk_schema.require_definer_functions(conn, {66})
        conn.execute('ALTER FUNCTION cj_signin_admin_find_email(text) OWNER TO current_user')
        try:
            hk_schema.require_definer_functions(conn, {66})
        except ValueError:
            pass
        else:
            raise AssertionError('superuser-owned definer function accepted')
        for statement in hk_schema.definer_statements({66}):
            conn.execute(statement)
        hk_schema.require_definer_functions(conn, {66})
        # The audit table: only the admin inserts; only cleanup reads, deletes and clears the account column.
        others = conn.execute("SELECT grantee,privilege_type FROM information_schema.role_table_grants "
                              "WHERE table_name='cj_signin_staff_audit' AND grantee NOT IN (current_user) "
                              "ORDER BY 1,2").fetchall()
        assert others == [('cj_local_cleanup', 'DELETE'), ('cj_local_cleanup', 'SELECT')], others
        columns = set(conn.execute("SELECT grantee,column_name,privilege_type FROM information_schema.column_privileges "
                                   "WHERE table_name='cj_signin_staff_audit' AND grantee NOT IN (current_user) "
                                   "AND privilege_type IN ('UPDATE','INSERT')").fetchall())
        assert columns == {('cj_local_cleanup', 'scope', 'UPDATE')} | {
            ('cj_signin_admin', c, 'INSERT') for c in ('staff_ref', 'action', 'scope')}, columns
    print('PASS 0066 roles: admin LOGIN locally, NOINHERIT/NOBYPASSRLS, column grants only; the one SECURITY DEFINER '
          'function is owned by NOLOGIN cj_signin_email_match, fixed search_path, EXECUTE for the admin only')

    # 2. What the admin role cannot do.
    for statement in ('SELECT identity_digest FROM cj_signin_identity', 'SELECT * FROM cj_signin_identity',
                      'SELECT created_at FROM cj_signin_pool', 'SELECT * FROM cj_signin_pool',
                      'SELECT demo_invite_digest FROM cj_message_scope', 'SELECT * FROM cj_message_scope',
                      'SELECT 1 FROM cj_message_chat', 'SELECT 1 FROM cj_signin_challenge',
                      'SELECT password_hash FROM cj_signin_password', 'SELECT failed_count FROM cj_signin_password',
                      'SELECT 1 FROM cj_signin_staff_audit',
                      "UPDATE cj_signin_pool SET state='retired' WHERE scope='%s'" % bound,
                      # 0067 allows these two columns of a bound formal row through the guard only (its own suite)
                      "UPDATE cj_message_scope SET demo_invite_expires_at=now() WHERE scope='%s'" % bound,
                      "UPDATE cj_message_scope SET scope=scope WHERE scope='%s'" % bound,
                      "DELETE FROM cj_signin_identity WHERE scope='%s'" % bound,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,at) VALUES ('jt','list','2020-01-01')",
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','list','%s')" % bound,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('JT Admin','list')",
                      # a lookup row names a bound account only: never an unbound or a retired (erased) one
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','lookup','%s')" % fresh,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','lookup','%s')" % retired):
        assert refused(admin_db, statement), statement
    with admin_db() as conn:
        visible = {r[0] for r in conn.execute('SELECT scope FROM cj_message_scope').fetchall()}
        assert visible == {bound}, visible  # bound pool accounts only, never the invitation account
    with owner() as conn:
        conn.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('probe','list')")
    for statement in ("UPDATE cj_signin_staff_audit SET staff_ref='other'", "UPDATE cj_signin_staff_audit SET action='lookup'",
                      "UPDATE cj_signin_staff_audit SET at=now()", "UPDATE cj_signin_staff_audit SET scope='%s'" % bound,
                      'TRUNCATE cj_signin_staff_audit'):
        assert refused(owner, statement), statement  # append-only even for the owner
    with owner() as conn:
        conn.execute("DELETE FROM cj_signin_staff_audit WHERE staff_ref='probe'")
    for connect in (worker, runtime, cleanup):
        assert refused(connect, 'SELECT * FROM cj_signin_admin_find_email(%s)', _mac(KEY, 'email', 'held@example.com'))
    for connect in (worker, runtime):
        assert refused(connect, "INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('jt','list')")
        assert refused(connect, 'SELECT 1 FROM cj_signin_staff_audit')
    try:  # the function's owner never logs in
        psycopg.connect(**dict(config, user='cj_signin_email_match')).close()
    except psycopg.OperationalError:
        pass
    else:
        raise AssertionError('cj_signin_email_match logged in')
    with admin_db() as conn:  # only a verified email's digest matches; an Apple or Google digest finds nothing
        find = 'SELECT * FROM cj_signin_admin_find_email(%s)'
        assert conn.execute(find, (_mac(KEY, 'email', 'held@example.com'),)).fetchall() == [(bound,)]
        assert conn.execute(find, (h('apple-sub'),)).fetchall() == []
        assert conn.execute(find, (h('google-sub'),)).fetchall() == []  # a live Google identity of `bound`
        assert conn.execute(find, (None,)).fetchall() == []
    # The owner's own RLS is the second layer: even without the function body's filter it sees verified emails only.
    with owner() as conn:
        conn.execute('SET ROLE cj_signin_email_match')
        assert conn.execute("SELECT count(*) FROM cj_signin_identity WHERE provider<>'email'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM cj_signin_identity").fetchone() == (1,)
        conn.execute('RESET ROLE')
    print('PASS 0066 boundary: no digest column, no other column, no invitation row, no business table, no write but '
          'its own audit; the match function finds only verified-email digests and nobody else may call it')

    # 3. The account list.
    accounts = {a['account']: a for a in admin.accounts('jt')}
    assert set(accounts) == {s[len(PREFIX):] for s in (bound, fresh, retired)}
    b, f, r = (accounts[s[len(PREFIX):]] for s in (bound, fresh, retired))
    assert b['state'] == 'bound' and b['bound_at'] and b['retired_at'] is None and b['suspended_at']
    assert b['sessions_since'] == '2025-12-06T05:46:40Z'
    assert [m['provider'] for m in b['methods']] == ['apple', 'email', 'google']
    assert all(m['since'] and m['last_signin_at'] for m in b['methods'])
    assert f == dict(account=fresh[len(PREFIX):], state='unbound', bound_at=None, retired_at=None, suspended_at=None,
                     sessions_since=None, methods=[])
    assert r == dict(account=retired[len(PREFIX):], state='retired', bound_at=None, retired_at=r['retired_at'],
                     suspended_at=None, sessions_since=None, methods=[]) and r['retired_at']
    text = repr(accounts)
    assert h('apple-sub') not in text and _mac(KEY, 'email', 'held@example.com') not in text
    print('PASS list: states, methods and times; no digest answered; a retired account shows only its times')

    # 4. Email lookup: verified email only; the address is normalized; nothing for an unknown address.
    assert admin.lookup('jt', '  Held@Example.com ') == bound[len(PREFIX):]
    assert admin.lookup('jt', 'nobody@example.com') is None
    try:
        admin.lookup('jt', 'not an address')
    except ValueError:
        pass
    else:
        raise AssertionError('malformed address accepted')
    with owner() as conn:
        rows = conn.execute('SELECT staff_ref,action,scope FROM cj_signin_staff_audit ORDER BY audit_id').fetchall()
    assert rows == [('jt', 'list', None), ('jt', 'lookup', bound), ('jt', 'lookup', None)], rows
    print('PASS lookup: matched account only; one audit row per call; a malformed address writes nothing')

    # 5. No answer without its audit row; a bad staff reference reaches nothing.
    with owner() as conn:
        conn.execute('REVOKE INSERT(staff_ref,action,scope) ON cj_signin_staff_audit FROM cj_signin_admin')
    for call in (lambda: admin.accounts('jt'), lambda: admin.lookup('jt', 'held@example.com')):
        try:
            call()
        except Unavailable:
            pass
        else:
            raise AssertionError('answered without an audit row')
    with owner() as conn:
        conn.execute('GRANT INSERT(staff_ref,action,scope) ON cj_signin_staff_audit TO cj_signin_admin')
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit').fetchone() == (3,)
    for staff in ('', 'JT', 'a b', 'x' * 65, None):
        try:
            admin.accounts(staff)
        except ValueError:
            pass
        else:
            raise AssertionError(f'staff {staff!r} accepted')
    print('PASS audit: a refused audit insert means no answer; an invalid staff reference is refused first')

    # 6. Retention: only rows older than 12 months go, and only by cleanup.
    with owner() as conn:
        conn.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action,at) VALUES ('jt','list',"
                     "clock_timestamp()-interval '13 months')")
    assert refused(admin_db, 'DELETE FROM cj_signin_staff_audit')
    assert purge_expired(cleanup) == (0, 0, 1)
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit').fetchone() == (3,)
    print('PASS retention: 12 months, cleanup only')

    # 7. Account erasure clears the account from the staff audit; staff, time and action stay.
    racer, lagger = PREFIX + '777777777777', PREFIX + '888888888888'
    with owner() as conn:
        for scope, address in ((racer, 'racer@example.com'), (lagger, 'lagger@example.com')):
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
            conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (scope,))
            conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                         ('email', _mac(KEY, 'email', address), scope))
        before = conn.execute('SELECT audit_id,staff_ref,at,action FROM cj_signin_staff_audit WHERE scope=%s',
                              (bound,)).fetchall()
    assert len(before) == 1

    def erase(hook_class, scope, name):
        target = 'business/signin-identities' if hook_class is SigninIdentityHook else 'business/signin-staff-audit'
        store = Store(cleanup, digest(name.encode()), lambda stage: None)
        frozen = freeze(encode(dict(version='signin-admin-erasure', stores=[dict(id='business', objects=[
            dict(id=target.split('/')[1], cleanup_protocol='CLEANUP@1.1')])])), (target,), versions=('CLEANUP@1.1',))
        host = Coordinator(store, lambda: frozen, {target: hook_class(store, scope)})
        host.create(name, digest(name.encode()), 'account', {target: {'domain_scope': scope, 'selection': {'kind': 'account'}}})
        request = host.request(name, target, scope, Selection('account'))
        status = host.advance(request)['status']
        assert host.reconcile(request)['status'] == status
        return status

    assert erase(SigninStaffAuditHook, bound, 'erase-audit') == 'complete'
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit WHERE scope=%s', (bound,)).fetchone() == (0,)
        after = conn.execute('SELECT audit_id,staff_ref,at,action FROM cj_signin_staff_audit WHERE audit_id=%s',
                             (before[0][0],)).fetchall()
        assert after == before and conn.execute('SELECT count(*) FROM cj_signin_staff_audit').fetchone() == (3,)
    with cleanup() as conn:  # outside an account operation the cleanup role changes nothing
        conn.execute("SELECT set_config('cj.cleanup_scope',%s,false),set_config('cj.cleanup_purpose','account',false)",
                     (racer,))
        assert conn.execute('UPDATE cj_signin_staff_audit SET scope=NULL').rowcount == 0

    # A lookup that wrote its row first: the identity hook waits for it, then clears the account from it.
    inflight = admin_db()
    inflight.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','lookup',%s)", (racer,))
    outcome = {}
    thread = threading.Thread(target=lambda: outcome.update(status=erase(SigninIdentityHook, racer, 'erase-racer')))
    thread.start()
    time.sleep(1.0)
    assert thread.is_alive()  # waiting on the audit table
    inflight.commit()
    inflight.close()
    thread.join(30)
    assert outcome.get('status') == 'complete', outcome
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit WHERE scope=%s', (racer,)).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM cj_signin_staff_audit WHERE action='lookup' AND scope IS NULL "
                            "AND staff_ref='jt'").fetchone() == (3,)
        assert conn.execute('SELECT state FROM cj_signin_pool WHERE scope=%s', (racer,)).fetchone() == ('retired',)
    assert admin.lookup('jt', 'racer@example.com') is None

    # The real hook holds the audit lock (paused on the pool row) while the real lookup reads the match: the lookup
    # waits for the erasure, sees the match gone and answers nothing (no row, no account).
    pause = owner()
    pause.execute('SELECT 1 FROM cj_signin_pool WHERE scope=%s FOR UPDATE', (lagger,))
    erased, answer = {}, {}

    def late():
        try:
            answer['account'] = admin.lookup('jt', 'lagger@example.com')
        except Unavailable:
            answer['account'] = 'unavailable'
    hook = threading.Thread(target=lambda: erased.update(status=erase(SigninIdentityHook, lagger, 'erase-lagger')))
    hook.start()
    time.sleep(0.5)
    lookup = threading.Thread(target=late)
    lookup.start()
    time.sleep(0.5)
    assert hook.is_alive() and lookup.is_alive()  # erasure on the pool row, lookup on the audit lock
    pause.commit()
    pause.close()
    hook.join(30)
    lookup.join(30)
    assert erased == {'status': 'complete'} and answer == {'account': 'unavailable'}, (erased, answer)
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit').fetchone() == (5,)
    print('PASS erasure: the account is cleared from the audit by either hook; a racing lookup (real hook, real lookup) '
          'is cleared or answers nothing')

    # 8. No deadlock: erasure against the retention purge, and two erasures against each other.
    third, fourth, fifth = (PREFIX + f'{n}' * 12 for n in (4, 5, 6))
    with owner() as conn:
        for scope in (third, fourth, fifth):
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
            conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope=%s", (scope,))
            conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                         ('apple', h('apple|' + scope), scope))

    def run_all(*jobs):
        results = {}
        threads = [threading.Thread(target=lambda n=n, j=j: results.update({n: j()})) for n, j in enumerate(jobs)]
        for thread in threads:
            thread.start()
        return threads, results

    # The purge holds the audit and challenge tables (paused on revocation) when an erasure starts.
    holder = owner()
    holder.execute('LOCK TABLE cj_signin_revocation IN ACCESS EXCLUSIVE MODE')
    threads, results = run_all(lambda: purge_expired(cleanup))
    time.sleep(0.5)
    more, more_results = run_all(lambda: erase(SigninIdentityHook, third, 'erase-third'))
    time.sleep(0.5)
    assert all(t.is_alive() for t in threads + more)
    holder.commit()
    holder.close()
    for thread in threads + more:
        thread.join(30)
    assert results == {0: (0, 0, 0)} and more_results == {0: 'complete'}, (results, more_results)

    # Two erasures paused on the identity table after taking the audit lock: they queue, neither deadlocks.
    holder = owner()
    holder.execute('LOCK TABLE cj_signin_identity IN ACCESS EXCLUSIVE MODE')
    threads, results = run_all(lambda: erase(SigninIdentityHook, fourth, 'erase-fourth'),
                               lambda: erase(SigninIdentityHook, fifth, 'erase-fifth'))
    time.sleep(1.0)
    assert all(t.is_alive() for t in threads)
    holder.commit()
    holder.close()
    for thread in threads:
        thread.join(30)
    assert results == {0: 'complete', 1: 'complete'}, results
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope IN (%s,%s,%s)',
                            (third, fourth, fifth)).fetchone() == (0,)
    print('PASS no deadlock: erasure waits for the retention purge; concurrent erasures queue on the audit lock')

    # 9. Down refuses while audit rows exist; once empty it removes the role and the table.
    with psycopg.connect(**config, autocommit=True) as conn:
        try:
            migrate.down(conn, migrate.load(), 65)
        except psycopg.errors.RaiseException as exc:
            assert 'signin_admin down refused' in str(exc)
        else:
            raise AssertionError('0066 down dropped staff audit rows')
        assert migrate.applied(conn)[-1] == 66
        conn.execute('DELETE FROM cj_signin_staff_audit')
        migrate.down(conn, migrate.load(), 65)
        assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname='cj_signin_admin'").fetchone() == (0,)
        assert conn.execute("SELECT to_regclass('public.cj_signin_staff_audit')").fetchone() == (None,)
        migrate.up(conn, migrate.load(), 66)
        assert conn.execute("SELECT count(*) FROM pg_roles WHERE rolname='cj_signin_admin'").fetchone() == (1,)
    print('PASS 0066 down: refused with audit rows; clean down and re-up')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text()))
