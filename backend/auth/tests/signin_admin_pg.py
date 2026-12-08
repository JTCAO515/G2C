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

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
KEY = b'i' * 32
COLUMNS = {('cj_signin_pool', c, 'SELECT') for c in ('scope', 'state', 'bound_at', 'retired_at')} | {
    ('cj_signin_identity', c, 'SELECT') for c in ('provider', 'identity_digest', 'scope', 'created_at',
                                                  'last_signin_at')} | {
    ('cj_message_scope', c, 'SELECT') for c in ('scope', 'demo_revoked_at', 'demo_session_floor')} | {
    ('cj_signin_staff_audit', c, 'INSERT') for c in ('staff_ref', 'action', 'scope')}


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
        assert conn.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                            "WHERE n.nspname='public' AND p.prosecdef").fetchone() == (0,)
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
    print('PASS 0066 role: LOGIN locally, NOINHERIT/NOBYPASSRLS, column grants only, no SECURITY DEFINER')

    # 2. What the admin role cannot do.
    for statement in ('SELECT created_at FROM cj_signin_pool', 'SELECT * FROM cj_signin_pool',
                      'SELECT demo_invite_digest FROM cj_message_scope', 'SELECT * FROM cj_message_scope',
                      'SELECT 1 FROM cj_message_chat', 'SELECT 1 FROM cj_signin_challenge',
                      'SELECT 1 FROM cj_signin_password', 'SELECT 1 FROM cj_signin_staff_audit',
                      "UPDATE cj_signin_pool SET state='retired' WHERE scope='%s'" % bound,
                      "UPDATE cj_message_scope SET demo_revoked_at=NULL WHERE scope='%s'" % bound,
                      "UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope='%s'" % bound,
                      "DELETE FROM cj_signin_identity WHERE scope='%s'" % bound,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,at) VALUES ('jt','list','2020-01-01')",
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','list','%s')" % bound,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('JT Admin','list')"):
        assert refused(admin_db, statement), statement
    with admin_db() as conn:
        visible = {r[0] for r in conn.execute('SELECT scope FROM cj_message_scope').fetchall()}
        assert visible == {bound, fresh, retired}, visible  # never the invitation account
    for connect in (worker, runtime):
        assert refused(connect, "INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('jt','list')")
        assert refused(connect, 'SELECT 1 FROM cj_signin_staff_audit')
    print('PASS 0066 boundary: no other column, no invitation row, no business table, no write but its own audit')

    # 3. The account list.
    accounts = {a['account']: a for a in admin.accounts('jt')}
    assert set(accounts) == {s[len(PREFIX):] for s in (bound, fresh, retired)}
    b, f, r = (accounts[s[len(PREFIX):]] for s in (bound, fresh, retired))
    assert b['state'] == 'bound' and b['bound_at'] and b['retired_at'] is None and b['suspended_at']
    assert b['sessions_since'] == '2025-12-06T05:46:40Z'
    assert [m['provider'] for m in b['methods']] == ['apple', 'email']
    assert all(m['since'] and m['last_signin_at'] for m in b['methods'])
    assert f == dict(account=fresh[len(PREFIX):], state='unbound', bound_at=None, retired_at=None, suspended_at=None,
                     sessions_since='2025-12-06T05:46:40Z', methods=[])
    assert r['state'] == 'retired' and r['retired_at'] and r['methods'] == [] and r['suspended_at'] is None
    assert r['sessions_since'] is None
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

    # A lookup that read the match while an erasure held the audit table: it waits, sees the match gone, and
    # answers nothing (no row, no account).
    eraser = owner()
    eraser.execute('LOCK TABLE cj_signin_staff_audit IN SHARE MODE')
    eraser.execute('DELETE FROM cj_signin_identity WHERE scope=%s', (lagger,))
    answer = {}

    def late():
        try:
            answer['account'] = admin.lookup('jt', 'lagger@example.com')
        except Unavailable:
            answer['account'] = 'unavailable'
    thread = threading.Thread(target=late)
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive()
    eraser.commit()
    eraser.close()
    thread.join(30)
    assert answer == {'account': 'unavailable'}, answer
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit').fetchone() == (5,)
    print('PASS erasure: the account is cleared from the audit by either hook; a racing lookup is cleared or answers nothing')

    # 8. Down refuses while audit rows exist; once empty it removes the role and the table.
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
