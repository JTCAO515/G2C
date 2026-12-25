"""#1883 user admin P3: migration 0067 and the staff writes on a fresh restricted PG
(scripts/pg_suites.py signin_admin_actions).
Guard: one trigger function (0065's cj_demo_guard_invitation) holds every role's rule; each role changes only its own
columns: cj_m1_runtime none of the Demo columns, cj_signin_worker only the session floor (upwards, to the clock),
cj_signin_admin only the suspension time (NULL <-> the clock) and the floor (upwards, to the clock), and only on a
bound formal account. Values written are ignored.
Calls: end sessions, suspend and resume through cj_auth.signin_admin; audit row first, nothing written on conflict
or when the audit is refused; business admission (cj_api.local_account_admission_v2) refuses a suspended account
and every session from before a resume. The password method in the list. Erasure racing a write: no deadlock, no
write to an erased account, the account cleared from the audit. The refusing down and re-up.
Synthetic values only; the cluster owner is used only for setup and inspection.
"""
from datetime import datetime, timezone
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
from cj_api.local_account_admission_v2 import _current_account  # noqa: E402
from cj_auth.interfaces import Fact  # noqa: E402
from cj_auth.signin_admin import Conflict, SigninAdmin, Unavailable  # noqa: E402
from cj_auth.signin_cleanup import SigninIdentityHook  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
KEY = b'i' * 32
OLD_FLOOR = 1765000000  # 2025-12-06
FAR = 9999999999
HASH = '$scrypt$ln=15,r=8,p=1$' + 'A' * 22 + '$' + 'B' * 43


def h(label):
    return hashlib.sha256(label.encode()).hexdigest()


def number(scope):
    return scope[len(PREFIX):]


def now():
    return int(time.time())


def refused(connect, statement, *args):
    """True when the statement fails (privilege, policy, trigger or constraint); never commits."""
    with connect() as conn:
        try:
            conn.execute(statement, args)
        except psycopg.Error:
            return True
        conn.rollback()
    return False


def expect(exception, call):
    try:
        call()
    except exception:
        return
    raise AssertionError(f'{exception.__name__} expected')


def main(config):
    owner = lambda: psycopg.connect(**config)  # noqa: E731
    admin_db = lambda: psycopg.connect(**dict(config, user='cj_signin_admin'))  # noqa: E731
    worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'))  # noqa: E731
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))  # noqa: E731
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))  # noqa: E731
    admin = SigninAdmin(KEY, admin_db)
    bound, other, fresh, retired, racer, lagger = (PREFIX + f'{n}' * 12 for n in range(1, 7))
    invited = PREFIX + 'abcdefabcdef'

    def row(scope):
        with owner() as conn:
            return conn.execute('SELECT demo_revoked_at,demo_session_floor,demo_invite_digest,demo_invite_expires_at '
                                'FROM cj_message_scope WHERE scope=%s', (scope,)).fetchone()

    def audit():
        with owner() as conn:
            return conn.execute('SELECT staff_ref,action,scope FROM cj_signin_staff_audit ORDER BY audit_id').fetchall()

    with owner() as conn:
        for scope in (bound, other, fresh, retired, racer, lagger):
            conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                         "VALUES (%s,'2027-01-31T00:00:00+08:00',%s)", (scope, OLD_FLOOR))
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (scope,))
        conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope<>%s", (fresh,))
        conn.execute("UPDATE cj_signin_pool SET state='retired' WHERE scope=%s", (retired,))
        if conn.execute("SELECT to_regclass('public.cj_account') IS NOT NULL").fetchone()[0]:
            for scope in (bound, other, racer, lagger, retired):
                conn.execute("INSERT INTO cj_account(scope,subject,source,expires_at) "
                             "VALUES (%s,%s,'pool_backfill','2027-01-31T00:00:00+08:00')",
                             (scope, scope.rpartition(':')[2]))
            conn.execute("UPDATE cj_account SET state='erased' WHERE scope=%s", (retired,))
        conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) "
                     "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',5)", (invited, h('invite')))
        for scope in (bound, racer, lagger):
            conn.execute('INSERT INTO cj_signin_identity(provider,identity_digest,scope) VALUES (%s,%s,%s)',
                         ('apple', h('apple|' + scope), scope))

    # 1. Grants and the one guard.
    with owner() as conn:
        granted = set(conn.execute("SELECT table_name,column_name,privilege_type FROM information_schema.column_privileges "
                                   "WHERE grantee='cj_signin_admin' AND privilege_type<>'INSERT' "
                                   "AND table_name IN ('cj_message_scope','cj_signin_password')").fetchall())
        assert granted == {('cj_message_scope', c, 'SELECT') for c in ('scope', 'demo_revoked_at', 'demo_session_floor')} | {
            ('cj_message_scope', c, 'UPDATE') for c in ('demo_revoked_at', 'demo_session_floor')} | {
            ('cj_signin_password', c, 'SELECT') for c in ('scope', 'updated_at')}, granted
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants "
                            "WHERE grantee='cj_signin_admin'").fetchone() == (0,)  # column grants only, no DELETE
        triggers = conn.execute("SELECT t.tgname,p.proname FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid "
                                "WHERE t.tgrelid='public.cj_message_scope'::regclass AND NOT t.tgisinternal").fetchall()
        assert ('cj_demo_guard_invitation', 'cj_demo_guard_invitation') in triggers, triggers
        # No parallel guard on cj_message_scope; 0081's cj_account_transition also names cj_signin_admin solely to
        # forbid changing account expiry.
        named = conn.execute("SELECT p.proname,p.prosecdef FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                             "WHERE n.nspname='public' AND p.prosrc LIKE '%cj_signin_admin%' ORDER BY 1").fetchall()
        assert named == [('cj_account_transition', False), ('cj_demo_guard_invitation', False)], named
        policies = set(conn.execute("SELECT tablename,policyname,cmd FROM pg_policies "
                                    "WHERE 'cj_signin_admin'=ANY(roles)").fetchall())
        assert policies == {('cj_signin_pool', 'signin_admin_read', 'SELECT'),
                            ('cj_signin_identity', 'signin_admin_read', 'SELECT'),
                            ('cj_message_scope', 'signin_admin_read', 'SELECT'),
                            ('cj_message_scope', 'signin_admin_act', 'UPDATE'),
                            ('cj_signin_staff_audit', 'signin_admin_audit', 'INSERT'),
                            ('cj_signin_password', 'signin_admin_read', 'SELECT'),
                            ('cj_account', 'account_admin_read', 'SELECT'),
                            ('cj_account', 'account_admin_state', 'UPDATE')}, policies
    print('PASS 0067 grants: UPDATE(demo_revoked_at, demo_session_floor) and SELECT(scope, updated_at) of passwords, '
          'column grants only; one guard function, no parallel trigger')

    # 2. Each role changes only its own columns, through the one guard.
    # 2a. The admin role.
    for statement in ("UPDATE cj_message_scope SET demo_invite_expires_at=now() WHERE scope='%s'" % bound,
                      "UPDATE cj_message_scope SET demo_invite_digest=NULL WHERE scope='%s'" % bound,
                      "UPDATE cj_message_scope SET scope=scope WHERE scope='%s'" % bound,
                      "DELETE FROM cj_message_scope WHERE scope='%s'" % bound,
                      "INSERT INTO cj_message_scope(scope,demo_session_floor) VALUES ('%s',1)" % (PREFIX + 'zzzzzzzzzzzz'),
                      "UPDATE cj_signin_password SET failed_count=0",
                      "UPDATE cj_signin_pool SET state='retired' WHERE scope='%s'" % bound):
        assert refused(admin_db, statement), statement
    with admin_db() as conn:  # rows other than bound formal accounts are not there to update
        for scope in (fresh, retired, invited):
            assert conn.execute('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope=%s',
                                (scope,)).rowcount == 0, scope
            assert conn.execute('UPDATE cj_message_scope SET demo_revoked_at=now() WHERE scope=%s',
                                (scope,)).rowcount == 0, scope
    assert row(fresh)[:2] == (None, OLD_FLOOR) and row(retired)[:2] == (None, OLD_FLOOR) and row(invited)[1] == 5
    with admin_db() as conn:  # a floor written far ahead or behind is ignored: the clock, never lower
        before = now()
        conn.execute('UPDATE cj_message_scope SET demo_session_floor=%s WHERE scope=%s', (FAR, other))
        conn.commit()
        assert before < row(other)[1] <= now() + 1, row(other)
        raised = row(other)[1]
        conn.execute('UPDATE cj_message_scope SET demo_session_floor=1 WHERE scope=%s', (other,))
        conn.commit()
        assert row(other)[1] >= raised
        # A suspension time written is ignored (the clock); a second, different time is refused; resume raises.
        conn.execute("UPDATE cj_message_scope SET demo_revoked_at='2000-01-01' WHERE scope=%s", (other,))
        conn.commit()
        suspended = row(other)[0]
        assert abs((datetime.now(timezone.utc) - suspended).total_seconds()) < 60, suspended
    assert refused(admin_db, "UPDATE cj_message_scope SET demo_revoked_at='2030-01-01' WHERE scope=%s", other)
    assert row(other)[0] == suspended
    with admin_db() as conn:
        floor = row(other)[1]
        time.sleep(1.1)
        conn.execute('UPDATE cj_message_scope SET demo_revoked_at=NULL WHERE scope=%s', (other,))
        conn.commit()
        assert row(other)[0] is None and row(other)[1] > floor
    # The guard itself, without the policy and the column grants: the admin branch refuses any other column and an
    # invitation account (owner opens both doors for one rolled-back transaction).
    with owner() as conn:
        conn.execute('GRANT UPDATE(demo_invite_expires_at,demo_invite_digest) ON cj_message_scope TO cj_signin_admin')
        conn.execute('CREATE POLICY probe ON cj_message_scope FOR UPDATE TO cj_signin_admin USING (true) WITH CHECK (true)')
        conn.execute('CREATE POLICY probe_read ON cj_message_scope FOR SELECT TO cj_signin_admin USING (true)')
        conn.execute('SET ROLE cj_signin_admin')
        for statement, scope in (('UPDATE cj_message_scope SET demo_invite_expires_at=now() WHERE scope=%s', bound),
                                 ('UPDATE cj_message_scope SET demo_invite_digest=NULL WHERE scope=%s', invited),
                                 ('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope=%s',
                                  invited)):
            conn.execute('SAVEPOINT s')
            try:
                conn.execute(statement, (scope,))
            except psycopg.errors.InsufficientPrivilege as exc:
                assert 'staff action on a formal account only' in str(exc), exc
                conn.execute('ROLLBACK TO SAVEPOINT s')
            else:
                raise AssertionError(f'guard let through: {statement} {scope}')
        conn.rollback()
    # 2b. The worker: the floor only (0065, unchanged), never the suspension time, not even with a grant.
    assert refused(worker, 'UPDATE cj_message_scope SET demo_revoked_at=NULL WHERE scope=%s', bound)
    with owner() as conn:
        conn.execute('GRANT UPDATE(demo_revoked_at) ON cj_message_scope TO cj_signin_worker')
        conn.execute('SET ROLE cj_signin_worker')
        try:
            conn.execute('UPDATE cj_message_scope SET demo_revoked_at=now() WHERE scope=%s', (other,))
        except psycopg.errors.InsufficientPrivilege as exc:
            assert 'session floor of a formal account only' in str(exc), exc
        else:
            raise AssertionError('worker changed the suspension time')
        conn.rollback()
    with worker() as conn:
        floor = row(other)[1]
        time.sleep(1.1)
        assert conn.execute('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor WHERE scope=%s '
                            'RETURNING demo_session_floor', (other,)).fetchone()[0] > floor
    # 2c. The runtime: none of the Demo columns, even on the one row its own policy shows it (cj.message_scope).
    kept = row(other)
    for statement in ('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope=%s',
                      'UPDATE cj_message_scope SET demo_revoked_at=now() WHERE scope=%s'):
        with runtime() as conn:
            conn.execute("SELECT set_config('cj.message_scope',%s,false)", (other,))
            assert conn.execute('SELECT count(*) FROM cj_message_scope WHERE scope=%s', (other,)).fetchone() == (1,)
            try:
                conn.execute(statement, (other,))
            except psycopg.errors.InsufficientPrivilege as exc:
                assert 'operator invitation required' in str(exc), exc
            else:
                raise AssertionError(f'runtime changed a Demo column: {statement}')
    assert row(other) == kept
    with owner() as conn:  # the guard ran for every refused statement above: nothing was left behind
        assert conn.execute("SELECT count(*) FROM pg_policies WHERE policyname LIKE 'probe%'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM information_schema.column_privileges WHERE table_name='cj_message_scope' "
                            "AND grantee='cj_signin_worker' AND column_name='demo_revoked_at'").fetchone() == (0,)
    print('PASS one guard, three roles: admin only suspension time and floor of a bound formal account (values '
          'ignored, never lower, no second suspension time), worker only the floor, runtime nothing')

    # 3. The calls, with business admission.
    def admitted(scope, issued_at):
        with owner() as conn:
            return _current_account(conn, scope, issued_at) is Fact.NO

    with owner() as conn:
        conn.execute('DELETE FROM cj_signin_staff_audit')
    session = now() - 5
    assert admitted(bound, session)
    before = now()
    assert admin.revoke_sessions('jt', number(bound)) is True
    floor = row(bound)[1]
    assert floor > before and not admitted(bound, session) and admitted(bound, floor)
    time.sleep(1.1)
    assert admin.suspend('jt', number(bound)) is True
    suspended, raised = row(bound)[:2]
    assert suspended is not None and raised > floor and not admitted(bound, raised)
    expect(Conflict, lambda: admin.suspend('jt', number(bound)))  # already suspended: no row, no audit
    assert row(bound)[:2] == (suspended, raised)
    time.sleep(1.1)
    assert admin.resume('jt', number(bound)) is True
    resumed = row(bound)[1]
    assert row(bound)[0] is None and resumed > raised
    assert not admitted(bound, raised) and admitted(bound, resumed)  # no session from before the resume comes back
    expect(Conflict, lambda: admin.resume('jt', number(bound)))
    for scope in (fresh, retired, invited, PREFIX + '999999999999'):
        for call in (admin.revoke_sessions, admin.suspend, admin.resume):
            expect(Conflict, lambda: call('jt', number(scope)))
    assert row(fresh)[:2] == (None, OLD_FLOOR) and row(retired)[:2] == (None, OLD_FLOOR)
    for account in ('', 'ABCDEFABCDEF', 'a' * 11, None, 7):
        expect(ValueError, lambda: admin.suspend('jt', account))
    expect(ValueError, lambda: admin.suspend('JT Admin', number(bound)))
    assert audit() == [('jt', 'revoke_sessions', bound), ('jt', 'suspend', bound), ('jt', 'resume', bound)], audit()
    # A write row always names a bound account; a list row never names one.
    for statement in ("INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES ('jt','suspend')",
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','resume','%s')" % fresh,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','list','%s')" % bound,
                      "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','delete','%s')" % bound):
        assert refused(admin_db, statement), statement
    # No write without its audit row.
    with owner() as conn:
        conn.execute('REVOKE INSERT(staff_ref,action,scope) ON cj_signin_staff_audit FROM cj_signin_admin')
    expect(Unavailable, lambda: admin.suspend('jt', number(bound)))
    with owner() as conn:
        conn.execute('GRANT INSERT(staff_ref,action,scope) ON cj_signin_staff_audit TO cj_signin_admin')
    assert row(bound)[:2] == (None, resumed) and len(audit()) == 3
    print('PASS calls: end sessions, suspend and resume change only what they name; admission refuses a suspended '
          'account and every session from before; conflicts and refused audits write nothing')

    # 4. The list shows the password method (scope and time only).
    with owner() as conn:
        conn.execute('INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s)', (bound, HASH))
    listed = {a['account']: a for a in admin.accounts('jt')}
    methods = listed[number(bound)]['methods']
    assert [m['provider'] for m in methods] == ['apple', 'password'], methods
    assert methods[1]['since'] and methods[1]['last_signin_at'] is None
    assert HASH not in repr(listed)
    print('PASS list: password method with its time; never the hash')

    # 5. Erasure racing a write: no deadlock; no write to an erased account; the account cleared from the audit.
    def erase(scope, name):
        target = 'business/signin-identities'
        store = Store(cleanup, digest(name.encode()), lambda stage: None)
        frozen = freeze(encode(dict(version='signin-admin-erasure', stores=[dict(id='business', objects=[
            dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])])), (target,), versions=('CLEANUP@1.1',))
        host = Coordinator(store, lambda: frozen, {target: SigninIdentityHook(store, scope)})
        host.create(name, digest(name.encode()), 'account', {target: {'domain_scope': scope, 'selection': {'kind': 'account'}}})
        request = host.request(name, target, scope, Selection('account'))
        return host.advance(request)['status']

    # 5a. The write holds the audit table (row written, account row updated, not committed): erasure waits for it,
    # then clears the account from the row.
    inflight = admin_db()
    inflight.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','suspend',%s)", (racer,))
    inflight.execute('UPDATE cj_message_scope SET demo_revoked_at=now() WHERE scope=%s', (racer,))
    outcome = {}
    thread = threading.Thread(target=lambda: outcome.update(status=erase(racer, 'erase-racer')))
    thread.start()
    time.sleep(1.0)
    assert thread.is_alive()
    inflight.commit()
    inflight.close()
    thread.join(30)
    assert outcome == {'status': 'complete'}, outcome
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit WHERE scope=%s', (racer,)).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM cj_signin_staff_audit WHERE action='suspend' AND scope IS NULL"
                            ).fetchone() == (1,)
    # 5b. Erasure holds the audit lock (paused on the pool row) when the real suspend starts: the suspend waits,
    # finds the account retired and writes nothing.
    pause = owner()
    pause.execute('SELECT 1 FROM cj_signin_pool WHERE scope=%s FOR UPDATE', (lagger,))
    erased, answer = {}, {}

    def late():
        try:
            answer['result'] = admin.suspend('jt', number(lagger))
        except Conflict:
            answer['result'] = 'conflict'
        except Unavailable:
            answer['result'] = 'unavailable'
    hook = threading.Thread(target=lambda: erased.update(status=erase(lagger, 'erase-lagger')))
    hook.start()
    time.sleep(0.5)
    write = threading.Thread(target=late)
    write.start()
    time.sleep(0.5)
    assert hook.is_alive() and write.is_alive()
    pause.commit()
    pause.close()
    hook.join(30)
    write.join(30)
    assert erased == {'status': 'complete'} and answer == {'result': 'conflict'}, (erased, answer)
    assert row(lagger)[:2] == (None, OLD_FLOOR)
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_staff_audit WHERE scope=%s', (lagger,)).fetchone() == (0,)
    print('PASS erasure race: a write in flight is waited for and cleared from the audit; a write after the erasure '
          'finds no bound account and writes nothing; no deadlock')

    # 6. Down refuses while write rows exist; once only list/lookup rows remain it restores 0066 (0065's guard).
    with psycopg.connect(**config, autocommit=True) as conn:
        if conn.execute("SELECT to_regclass('public.cj_account') IS NOT NULL").fetchone()[0]:
            try:
                with conn.transaction():
                    migrate.down(conn, migrate.load(), 66)
            except psycopg.errors.RaiseException as exc:
                assert 'cj_account_roster down refused' in str(exc)
            else:
                raise AssertionError('0081 down dropped cj_account rows')
            conn.execute('DELETE FROM cj_account')
        try:
            migrate.down(conn, migrate.load(), 66)
        except psycopg.errors.RaiseException as exc:
            assert 'signin_admin_actions down refused' in str(exc)
        else:
            raise AssertionError('0067 down dropped staff write rows')
        assert migrate.applied(conn)[-1] == 67
        conn.execute("DELETE FROM cj_signin_staff_audit WHERE action NOT IN ('list','lookup')")
        migrate.down(conn, migrate.load(), 66)
        assert conn.execute("SELECT count(*) FROM information_schema.column_privileges WHERE grantee='cj_signin_admin' "
                            "AND privilege_type='UPDATE'").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM information_schema.column_privileges WHERE grantee='cj_signin_admin' "
                            "AND table_name='cj_signin_password'").fetchone() == (0,)
        source = conn.execute("SELECT prosrc FROM pg_proc WHERE proname='cj_demo_guard_invitation'").fetchone()[0]
        assert 'cj_signin_admin' not in source and 'cj_signin_worker' in source
    assert refused(admin_db, 'UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope=%s', bound)
    assert refused(admin_db, "INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) VALUES ('jt','suspend',%s)", bound)
    with worker() as conn:  # 0065's worker rule still holds after the down
        assert conn.execute('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor WHERE scope=%s '
                            'RETURNING demo_session_floor', (bound,)).fetchone()[0] >= resumed
    with psycopg.connect(**config, autocommit=True) as conn:
        migrate.up(conn, migrate.load(), 67)
        assert migrate.applied(conn)[-1] == 67
    assert admin.revoke_sessions('jt', number(bound)) is True
    print('PASS 0067 down: refused with write rows; clean down restores 0066 and the 0065 guard; up again')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text()))
