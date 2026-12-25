"""#2563 (ADR-0019, migration 0081): public.cj_account roster on a fresh private PG17 cluster.

Verifies:
1. Smooth idempotent backfill from v80 (bound/suspended/retired pool rows, invite rows; unbound skipped).
2. Role attributes, FORCE RLS, minimal column-level grants, zero DELETE/TRUNCATE, and cj_account_provision_dynamic
   owner/search_path/ACL (cj_account_provisioner NOLOGIN, zero members, EXECUTE for cj_signin_worker alone).
3. Unbound pool slot drained first as pool_backfill, then >256 (265) dynamic accounts registered and signed in with
   zero static pool rows and zero 256 cap (plus password-setup on a brand-new dynamic account).
4. Strict per-account RLS isolation for cj_m1_runtime (zero cross-account reads, zero enumeration, zero writes).
5. Env-var canary + DB roster admission compatibility (InvitedSubjects with roster_database).
6. Suspend -> blocked at sign-in/renewal/runtime -> resume -> allowed -> erase (SigninIdentityHook) -> irreversible
   erased state + pool retired + identities/password removed.
7. Negative security tests across all roles and refusing down/0081 while cj_account holds rows.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import psycopg

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import migrate  # noqa: E402
import pg_suites  # noqa: E402
from cj_api.local_app import ISSUER, InvitedSubjects, scope_for  # noqa: E402
from cj_auth.formal_signin import (  # noqa: E402
    Configuration,
    Denied,
    FormalSignin,
    ProviderProfile,
    Unavailable,
    nonce_hash,
)
from cj_auth.interfaces import Fact, TrustedPrincipal  # noqa: E402
from cj_auth.signin_admin import SigninAdmin  # noqa: E402
from cj_auth.signin_cleanup import SigninIdentityHook  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
APPLE_AUD = 'space.go2china.app'
GOOGLE_AUD = 'synthetic-ios-client.apps.googleusercontent.com'
EXPIRES = datetime(2027, 1, 31, 0, 0, tzinfo=timezone(timedelta(hours=8)))
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PASSWORD = 'Strong!RosterPassword99'


class CapturingMail:
    def __init__(self):
        self.sent = []
        self.changed = threading.Condition()

    def send_code(self, email, code, language):
        with self.changed:
            self.sent.append((email, code, language))
            self.changed.notify_all()

    def wait(self, count, timeout=5):
        with self.changed:
            assert self.changed.wait_for(lambda: len(self.sent) >= count, timeout), (count, self.sent)
        return self.sent[-1]


def _token(provider, sub, nonce, *, email=None):
    now = int(time.time())
    claims = dict(
        iss='https://appleid.apple.com' if provider == 'apple' else 'https://accounts.google.com',
        aud=APPLE_AUD if provider == 'apple' else GOOGLE_AUD,
        sub=sub,
        iat=now - 5,
        exp=now + 600,
        nonce=nonce_hash(nonce),
    )
    if email is not None:
        claims.update(email=email, email_verified='true' if provider == 'apple' else True)
    return jwt.encode(claims, KEY, algorithm='RS256', headers={'kid': 'k1'})


def _refused(connect, sql, *args):
    with connect() as conn:
        try:
            conn.execute(sql, args)
        except psycopg.Error:
            return True
        conn.rollback()
    return False


def _h(label):
    return hashlib.sha256(label.encode()).hexdigest()


def _main():
    pg_bin = Path(os.environ.get('CJ_PG17_BINDIR') or '/opt/homebrew/opt/postgresql@17/bin')
    if not (pg_bin / 'initdb').is_file():
        pg_bin = pg_suites.bindir()
    with pg_suites.cluster('cj_account_roster', port=55925, role='cj2563_owner',
                           socket=f'/tmp/cj2563-{os.getpid()}', pg=pg_bin) as config:
        migrations = migrate.load()
        owner = lambda: psycopg.connect(**config)
        runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
        worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'))
        admin = lambda: psycopg.connect(**dict(config, user='cj_signin_admin'))
        cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))

        # 1. Apply 1..80, seed legacy accounts, then upgrade to 81 to prove smooth idempotent backfill.
        with owner() as conn:
            conn.autocommit = True
            migrate.up(conn, migrations, 80)

        bound_legacy = PREFIX + 'boundlegacy1'
        susp_legacy = PREFIX + 'susplegacy01'
        retired_legacy = PREFIX + 'retlegacy001'
        unbound_legacy = PREFIX + 'unbndlegacy1'
        invite_legacy = PREFIX + 'invlegacy001'
        invite_susp = PREFIX + 'invsusp00001'
        with owner() as conn:
            for sc in (bound_legacy, susp_legacy, retired_legacy, unbound_legacy):
                conn.execute(
                    "INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                    "VALUES (%s,'2027-01-31T00:00:00+08:00',0)", (sc,))
                conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (sc,))
            conn.execute("UPDATE cj_signin_pool SET state='bound' WHERE scope IN (%s,%s,%s)",
                         (bound_legacy, susp_legacy, retired_legacy))
            conn.execute("UPDATE cj_message_scope SET demo_revoked_at=clock_timestamp() WHERE scope=%s", (susp_legacy,))
            conn.execute("UPDATE cj_signin_pool SET state='retired' WHERE scope=%s", (retired_legacy,))
            conn.execute(
                "INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) "
                "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',0)", (invite_legacy, _h('inv-1')))
            conn.execute(
                "INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor,demo_revoked_at) "
                "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',0,clock_timestamp())", (invite_susp, _h('inv-2')))

        with owner() as conn:
            conn.autocommit = True
            migrate.up(conn, migrations, 81)

        with owner() as conn:
            rows = dict(conn.execute('SELECT scope, (source, state) FROM cj_account').fetchall())
            assert rows == {
                bound_legacy: ('pool_backfill', 'active'),
                susp_legacy: ('pool_backfill', 'suspended'),
                retired_legacy: ('pool_backfill', 'erased'),
                invite_legacy: ('invite_backfill', 'active'),
                invite_susp: ('invite_backfill', 'suspended'),
            }, rows
            assert unbound_legacy not in rows
        print('PASS 0081 backfill: bound/suspended/retired pool rows and invite rows backfilled; unbound skipped')

        # 2. Roles, FORCE RLS, minimal column-level grants, zero DELETE/TRUNCATE, SECURITY DEFINER owner/ACL.
        with owner() as conn:
            assert conn.execute(
                "SELECT rolcanlogin,rolsuper,rolbypassrls,rolinherit,rolcreaterole,rolcreatedb "
                "FROM pg_roles WHERE rolname='cj_account_provisioner'"
            ).fetchone() == (False, False, False, False, False, False)
            assert conn.execute(
                "SELECT count(*) FROM pg_auth_members "
                "WHERE roleid='cj_account_provisioner'::regrole OR member='cj_account_provisioner'::regrole"
            ).fetchone() == (0,)
            fn_row = conn.execute(
                "SELECT r.rolname,r.rolsuper,p.prosecdef,p.proconfig,"
                "(SELECT array_agg(CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END ORDER BY a.grantee) "
                " FROM aclexplode(p.proacl) a WHERE a.privilege_type='EXECUTE') "
                "FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner "
                "WHERE p.oid='public.cj_account_provision_dynamic(text,timestamptz)'::regprocedure"
            ).fetchone()
            assert fn_row == (
                'cj_account_provisioner', False, True,
                ['search_path=pg_catalog, public, pg_temp'], ['cj_signin_worker']
            ), fn_row
            ledger_fn_row = conn.execute(
                "SELECT r.rolname,r.rolsuper,p.prosecdef,p.proconfig,"
                "(SELECT array_agg(a.grantee::regrole::text ORDER BY a.grantee)"
                " FROM aclexplode(p.proacl) a WHERE a.privilege_type='EXECUTE') "
                "FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner "
                "WHERE p.oid='public.cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)'::regprocedure"
            ).fetchone()
            assert ledger_fn_row == (
                'cj_account_provisioner', False, True,
                ['search_path=pg_catalog, public, pg_temp'], ['cj_m1_runtime']
            ), ledger_fn_row
            assert conn.execute(
                "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname='cj_account'"
            ).fetchone() == (True,)
            assert conn.execute(
                "SELECT count(*) FROM information_schema.role_table_grants "
                "WHERE table_name='cj_account' AND grantee IN "
                "('cj_m1_runtime','cj_signin_worker','cj_local_cleanup','cj_signin_admin','PUBLIC')"
            ).fetchone() == (0,)
            assert conn.execute(
                "SELECT count(*) FROM information_schema.column_privileges "
                "WHERE table_name='cj_account' AND grantee IN "
                "('cj_m1_runtime','cj_signin_worker','cj_local_cleanup','cj_signin_admin','PUBLIC') "
                "AND privilege_type NOT IN ('SELECT','INSERT','UPDATE')"
            ).fetchone() == (0,)
            # Worker gained zero new column privileges on cj_message_scope.
            assert conn.execute(
                "SELECT privilege_type,column_name FROM information_schema.column_privileges "
                "WHERE grantee='cj_signin_worker' AND table_name='cj_message_scope' ORDER BY 1,2"
            ).fetchall() == [('SELECT', 'demo_session_floor'), ('SELECT', 'scope'), ('UPDATE', 'demo_session_floor')]
        print('PASS 0081 schema boundary: FORCE RLS, column-only grants, zero DELETE/TRUNCATE, provisioner NOLOGIN & exact ACL')

        # 2b. P0-2 regression: claim an unbound pool row while dynamic_accounts=False (off window after 0081),
        # confirm cj_account is written as pool_backfill immediately, then hot-flip dynamic_accounts=True with zero lockout.
        mail = CapturingMail()
        keys = lambda kid: KEY.public_key() if kid == 'k1' else None
        profiles = dict(apple=ProviderProfile('apple', APPLE_AUD, keys), google=ProviderProfile('google', GOOGLE_AUD, keys))
        off_claimed_slot = PREFIX + 'offclaim0001'
        with owner() as conn:
            conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (off_claimed_slot,))
        conf_off = Configuration(('apple', 'google', 'email', 'password'), 'open', frozenset(),
                                 b'i' * 32, b'c' * 32, profiles,
                                 daily_accounts=500, daily_mails=1000,
                                 dynamic_accounts=False, account_expires_at=None)
        svc_off = FormalSignin(conf_off, worker, mail)
        n_off = svc_off.issue_nonce('apple')
        claimed_off = svc_off.sign_in_token('apple', n_off['nonce_id'], n_off['nonce'],
                                            _token('apple', 'off-claim-0', n_off['nonce']))
        assert claimed_off in (unbound_legacy, off_claimed_slot)
        with owner() as conn:
            assert conn.execute('SELECT source, state FROM cj_account WHERE scope=%s', (claimed_off,)).fetchone() == (
                'pool_backfill', 'active')
        remaining_unbound = off_claimed_slot if claimed_off == unbound_legacy else unbound_legacy

        # 3. Remaining legacy unbound pool slot drained first, then 265 dynamic accounts (>256!) created with NO static pool.
        conf = Configuration(('apple', 'google', 'email', 'password'), 'open', frozenset(),
                             b'i' * 32, b'c' * 32, profiles,
                             daily_accounts=500, daily_mails=1000,
                             dynamic_accounts=True, account_expires_at=EXPIRES)
        svc = FormalSignin(conf, worker, mail)
        # Hot-flipped account claimed during off window stays active and signs in seamlessly.
        assert svc.account_active(claimed_off) is True

        def apple(sub, **kw):
            n = svc.issue_nonce('apple')
            return svc.sign_in_token('apple', n['nonce_id'], n['nonce'], _token('apple', sub, n['nonce'], **kw))

        assert apple('off-claim-0') == claimed_off
        drained = apple('drain-unbound-0')
        assert drained == remaining_unbound, (drained, remaining_unbound)
        with owner() as conn:
            assert conn.execute('SELECT source, state FROM cj_account WHERE scope=%s', (drained,)).fetchone() == (
                'pool_backfill', 'active')
            assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='unbound'").fetchone() == (0,)

        # Create 265 brand-new dynamic accounts (well beyond legacy 256 cap!).
        dynamic_scopes = []
        for idx in range(265):
            sc = apple(f'dyn-{idx:04d}')
            assert sc.startswith(PREFIX)
            dynamic_scopes.append(sc)
        assert len(set(dynamic_scopes)) == 265
        # Re-signing in returns the exact same scope without minting a second account.
        assert apple('dyn-0000') == dynamic_scopes[0]
        with owner() as conn:
            assert conn.execute("SELECT count(*) FROM cj_account WHERE source='dynamic' AND state='active'").fetchone() == (265,)
            assert conn.execute(
                "SELECT count(*) FROM cj_message_scope m JOIN cj_account a USING (scope) "
                "WHERE a.source='dynamic' AND m.demo_invite_digest IS NULL AND m.demo_session_floor=0"
            ).fetchone() == (265,)
            assert conn.execute(
                "SELECT count(*) FROM cj_message_context_profile p JOIN cj_account a USING (scope) "
                "WHERE a.source='dynamic' AND p.version='message-travel.1'"
            ).fetchone() == (265,)
            assert conn.execute("SELECT count(*) FROM cj_signin_pool WHERE state='bound'").fetchone() == (269,)
        print('PASS off-claim->on hot-flip & >256 dynamic accounts provisioned with scope & profile')

        # 4. Password setup on a brand-new dynamic account (no pre-built pool or scope row!).
        ch = svc.email_challenge('dyn-pass@example.invalid', 'en')
        _, code, _ = mail.wait(1)
        pw_scope, pw_floor = svc.password_setup(ch['challenge_id'], code, PASSWORD)
        assert pw_scope.startswith(PREFIX) and pw_floor > 0
        assert svc.sign_in_password('dyn-pass@example.invalid', PASSWORD) == pw_scope
        try:
            svc.sign_in_password('dyn-pass@example.invalid', 'WrongPass!999')
        except Denied:
            pass
        else:
            raise AssertionError('wrong password accepted')
        with owner() as conn:
            assert conn.execute('SELECT source, state FROM cj_account WHERE scope=%s', (pw_scope,)).fetchone() == (
                'dynamic', 'active')
        print('PASS dynamic password-setup: registers cj_account, initializes scope/profile, bumps floor, verifies sign-in')

        # 5. Strict cross-account RLS isolation for cj_m1_runtime.
        acct_a, acct_b = dynamic_scopes[0], dynamic_scopes[1]
        with runtime() as conn:
            assert conn.execute('SELECT scope FROM cj_account').fetchall() == []
            conn.execute("SELECT set_config('cj.message_scope',%s,true)", (acct_a,))
            assert conn.execute('SELECT scope, state FROM cj_account').fetchall() == [(acct_a, 'active')]
            assert conn.execute('SELECT scope FROM cj_account WHERE scope=%s', (acct_b,)).fetchall() == []
        assert _refused(runtime, "INSERT INTO cj_account(scope,subject,source) VALUES (%s,%s,'dynamic')",
                        PREFIX + 'bad000000001', 'm4-synthetic-demo-bad000000001')
        assert _refused(runtime, "UPDATE cj_account SET state='suspended' WHERE scope=%s", acct_a)
        assert _refused(runtime, 'DELETE FROM cj_account WHERE scope=%s', acct_a)
        print('PASS cj_m1_runtime RLS isolation: unset sees 0, bound sees own row only, cross-account and writes refused')

        # 6. Env-var canary + DB roster compatibility (InvitedSubjects).
        with tempfile.TemporaryDirectory() as tmp:
            invited_file = Path(tmp) / 'invited.json'
            canary_sub = 'm4-synthetic-canary-01'
            invited_file.write_text(json.dumps([canary_sub]))

            class _DB:
                def connect(self, sc):
                    class _Ctx:
                        def __enter__(self_inner):
                            self_inner.c = runtime()
                            self_inner.c.execute("SELECT set_config('cj.message_scope',%s,true)", (sc,))
                            return self_inner.c
                        def __exit__(self_inner, *exc):
                            self_inner.c.close()
                    return _Ctx()

            checker = InvitedSubjects(invited_file, roster_database=_DB())
            now = int(time.time())
            mk = lambda sub: TrustedPrincipal(ISSUER, sub, 'local', now, now + 60, now)
            assert checker.evaluate(mk(canary_sub)).invited is Fact.YES
            assert checker.evaluate(mk(acct_a.rpartition(':')[2])).invited is Fact.YES
            assert checker.evaluate(mk(susp_legacy.rpartition(':')[2])).invited is Fact.NO
            assert checker.evaluate(mk(retired_legacy.rpartition(':')[2])).invited is Fact.NO
            assert checker.evaluate(mk('m4-synthetic-demo-doesnotexist')).invited is Fact.NO
        print('PASS InvitedSubjects compatibility: env canary + active cj_account admitted; suspended/erased/unknown denied')

        # 7. Suspend -> blocked -> resume -> allowed -> erase (SigninIdentityHook) -> irreversible erased.
        admin_svc = SigninAdmin(b'i' * 32, admin)
        acct_a_id = acct_a.rpartition(':')[2].removeprefix('m4-synthetic-demo-')
        assert admin_svc.suspend('ops1', acct_a_id) is True
        with owner() as conn:
            assert conn.execute('SELECT state, suspended_at IS NOT NULL FROM cj_account WHERE scope=%s', (acct_a,)).fetchone() == (
                'suspended', True)
        assert not svc.account_active(acct_a)
        try:
            apple('dyn-0000')
        except Denied:
            pass
        else:
            raise AssertionError('suspended account signed in')
        assert admin_svc.resume('ops1', acct_a_id) is True
        with owner() as conn:
            assert conn.execute('SELECT state, suspended_at IS NULL FROM cj_account WHERE scope=%s', (acct_a,)).fetchone() == (
                'active', True)
        assert svc.account_active(acct_a)
        assert apple('dyn-0000') == acct_a

        # Erasure via CLEANUP@1.1 SigninIdentityHook.
        target = 'business/signin-identities'
        store = Store(cleanup, digest(b'erase-dynamic-a'), lambda stage: None)
        frozen = freeze(encode(dict(version='roster-erase', stores=[dict(id='business', objects=[
            dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])])), (target,), versions=('CLEANUP@1.1',))
        host = Coordinator(store, lambda: frozen, {target: SigninIdentityHook(store, acct_a)})
        host.create('op-erase-a', digest(b'erase-a'), 'account',
                    {target: {'domain_scope': acct_a, 'selection': {'kind': 'account'}}})
        req = host.request('op-erase-a', target, acct_a, Selection('account'))
        assert host.advance(req)['status'] == 'complete'
        with owner() as conn:
            assert conn.execute('SELECT state, erased_at IS NOT NULL FROM cj_account WHERE scope=%s', (acct_a,)).fetchone() == (
                'erased', True)
            assert conn.execute('SELECT state FROM cj_signin_pool WHERE scope=%s', (acct_a,)).fetchone() == ('retired',)
            assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (acct_a,)).fetchone() == (0,)
        assert not svc.account_active(acct_a)
        assert _refused(owner, "UPDATE cj_account SET state='active' WHERE scope=%s", acct_a)
        assert _refused(owner, "UPDATE cj_account SET state='suspended' WHERE scope=%s", acct_a)
        print('PASS lifecycle: suspend -> denied -> resume -> allowed -> CLEANUP@1.1 erase -> irreversible erased')

        # 8. Negative security tests across roles & provisioner function.
        assert _refused(worker, "UPDATE cj_account SET state='suspended' WHERE scope=%s", acct_b)
        assert _refused(worker, 'DELETE FROM cj_account WHERE scope=%s', acct_b)
        assert _refused(worker, 'TRUNCATE cj_account')
        assert _refused(worker, "INSERT INTO cj_signin_pool(scope) VALUES (%s)", PREFIX + 'unreg0000001')
        assert _refused(worker, "INSERT INTO cj_account(scope,subject,source) VALUES (%s,%s,'pool_backfill')",
                        PREFIX + 'nopool000001', 'm4-synthetic-demo-nopool000001')
        assert _refused(worker, 'SELECT public.cj_account_provision_dynamic(%s,%s)', invite_legacy, EXPIRES)
        assert _refused(worker, 'SELECT public.cj_account_provision_dynamic(%s,%s)', bound_legacy, EXPIRES)
        assert _refused(worker, 'SELECT public.cj_account_provision_dynamic(%s,%s)', acct_a, EXPIRES)
        assert _refused(worker, 'SELECT public.cj_account_provision_dynamic(%s,%s)',
                        acct_b, datetime(2027, 2, 2, 0, 0, tzinfo=timezone(timedelta(hours=8))))
        assert _refused(worker, 'SELECT public.cj_account_provision_dynamic(%s,%s)',
                        acct_b, datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc))
        for bad_connect in (runtime, admin, cleanup):
            assert _refused(bad_connect, 'SELECT public.cj_account_provision_dynamic(%s,%s)', acct_b, EXPIRES)
        # Negative tests for cj_account_provision_ledger: role restrictions, scope binding, hash check, bounds, non-dynamic.
        from cj_run.step_usage import ledger_scope_for
        from cj_usage.core import Config
        test_now = int(time.time())
        test_meter = Config('provider_call', 800, test_now - 60, test_now + 3600, 8, 2, 10000, 600)
        acct_b_ledger = ledger_scope_for(acct_b, test_meter)
        for bad_connect in (worker, admin, cleanup):
            assert _refused(bad_connect,
                            'SELECT public.cj_account_provision_ledger(%s,%s,%s,%s,800,8,2,10000,600,true)',
                            acct_b, acct_b_ledger, test_meter.period_start, test_meter.period_end)
        with runtime() as conn:
            conn.execute("SELECT set_config('cj.message_scope',%s,true)", (acct_b,))
            conn.execute("SELECT set_config('cj.usage_scope',%s,true)", (acct_b_ledger,))
            for args in (
                (acct_a, acct_b_ledger, test_meter.period_start, test_meter.period_end, 800, 8, 2, 10000, 600, True),
                (acct_b, 'u' + '0' * 64, test_meter.period_start, test_meter.period_end, 800, 8, 2, 10000, 600, True),
                (acct_b, acct_b_ledger, test_meter.period_start, test_meter.period_end, 801, 8, 2, 10000, 600, True),
            ):
                try:
                    with conn.transaction():
                        conn.execute('SELECT public.cj_account_provision_ledger(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', args)
                except psycopg.Error:
                    pass
                else:
                    raise AssertionError('ledger provision accepted invalid args')
        # Non-dynamic pool_backfill account refused by cj_account_provision_ledger.
        legacy_ledger = ledger_scope_for(bound_legacy, test_meter)
        with runtime() as conn:
            conn.execute("SELECT set_config('cj.message_scope',%s,true)", (bound_legacy,))
            conn.execute("SELECT set_config('cj.usage_scope',%s,true)", (legacy_ledger,))
            try:
                with conn.transaction():
                    conn.execute('SELECT public.cj_account_provision_ledger(%s,%s,%s,%s,800,8,2,10000,600,true)',
                                 (bound_legacy, legacy_ledger, test_meter.period_start, test_meter.period_end))
            except psycopg.Error:
                pass
            else:
                raise AssertionError('non-dynamic account provisioned ledger')
        # --no-owner replay rehearsal for both 0081 SECURITY DEFINER functions.
        from deploy.hk import schema as hk_schema
        with owner() as conn:
            with conn.transaction():
                hk_schema.require_definer_functions(conn, (81,))
                conn.execute('ALTER FUNCTION public.cj_account_provision_dynamic(text,timestamptz) OWNER TO current_user')
                try:
                    hk_schema.require_definer_functions(conn, (81,))
                except ValueError:
                    pass
                else:
                    raise AssertionError('require_definer_functions missed superuser owner on provision_dynamic')
                for stmt in hk_schema.definer_statements((81,)):
                    conn.execute(stmt)
                hk_schema.require_definer_functions(conn, (81,))
                conn.execute('ALTER FUNCTION public.cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean) OWNER TO current_user')
                try:
                    hk_schema.require_definer_functions(conn, (81,))
                except ValueError:
                    pass
                else:
                    raise AssertionError('require_definer_functions missed superuser owner on provision_ledger')
                for stmt in hk_schema.definer_statements((81,)):
                    conn.execute(stmt)
                hk_schema.require_definer_functions(conn, (81,))
        assert _refused(admin, "UPDATE cj_account SET state='erased' WHERE scope=%s", acct_b)
        assert _refused(admin, "INSERT INTO cj_account(scope,subject,source) VALUES (%s,%s,'dynamic')",
                        PREFIX + 'adm000000001', 'm4-synthetic-demo-adm000000001')
        assert _refused(admin, 'DELETE FROM cj_account WHERE scope=%s', acct_b)
        with cleanup() as conn:
            assert conn.execute("UPDATE cj_account SET state='erased' WHERE scope=%s", (acct_b,)).rowcount == 0
        with owner() as conn:
            assert conn.execute('SELECT state FROM cj_account WHERE scope=%s', (acct_b,)).fetchone() == ('active',)
        print('PASS negative security checks & --no-owner definer replay rehearsal for both 0081 functions')

        # 8b. P0-1 end-to-end dynamic account flow: empty invited.json, API send -> auto ledger (format-2 + native4) ->
        # worker pickup (via cj_signin_worker roster callback) -> FakeProvider reply -> budget deducted (revision > 0).
        from cryptography.hazmat.primitives import serialization
        from fastapi.testclient import TestClient
        import run_worker
        from cj_agent.provider import FakeProvider
        from cj_api.local_app import LocalDatabase, create_local_app
        from cj_api.local_run_context import LocalRunContext, RunProfile
        from cj_api.local_account_admission_v2 import ACCOUNT_ROSTER_ENABLED
        from types import MappingProxyType
        prev_env = (os.environ.get('CJ_ENV'), os.environ.get(ACCOUNT_ROSTER_ENABLED))
        os.environ['CJ_ENV'] = 'local'
        os.environ[ACCOUNT_ROSTER_ENABLED] = 'on'
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                auth_dir = tmp_path / 'auth'
                auth_dir.mkdir()
                (auth_dir / 'invited.json').write_text('[]')
                (auth_dir / 'public.pem').write_bytes(KEY.public_key().public_bytes(
                    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
                conn_file = tmp_path / 'conn.json'
                conn_file.write_text(json.dumps({k: v for k, v in config.items() if k != 'password'}))
                run_ctx = LocalRunContext(
                    RunProfile(test_meter, MappingProxyType({'model': 2000, 'tool': 2000, 'memory': 1000})),
                    (),
                    'CJ-LOCAL-RUN@2',
                )
                db = LocalDatabase(conn_file, run_context=run_ctx, travel_context=True, account_roster=True)
                app = create_local_app(conninfo_path=None, database=db, auth_dir=auth_dir,
                                       run_context=run_ctx, account_admission=True, account_roster=True)
                dyn_subject = acct_b.rpartition(':')[2]
                iat = int(time.time())
                jwt_tok = jwt.encode(
                    dict(iss=ISSUER, aud='g2c-local', sub=dyn_subject, iat=iat, nbf=iat, exp=iat + 600, jti='e2e-dyn-1'),
                    KEY, algorithm='RS256', headers={'kid': 'local-dev'},
                )
                headers = {'Authorization': 'Bearer ' + jwt_tok}
                with TestClient(app) as client:
                    body = json.dumps(dict(
                        version='LIO-message.1', message_id='dyn-msg-1',
                        text='Hello from dynamic cj_account!', locale='en',
                    )).encode()
                    sent = client.post('/v1/lio/messages', content=body,
                                       headers={**headers, 'Content-Type': 'application/octet-stream'})
                    assert sent.status_code == 200, sent.text
                    # Also verify legacy /v1/conversations accepts the dynamic account with zero static invite.
                    chat = client.put('/v1/conversations', params={'conversation_id': 'dyn-chat'}, headers=headers)
                    assert chat.status_code == 200, chat.text
                # Worker picks up dynamic account via cj_signin_worker callback (invited.json stays []),
                # auto-provisions the immutable format-2 budget ledger + native4 profile, replies, and deducts budget.
                def roster_subjects():
                    with worker() as wconn:
                        return [r[0] for r in wconn.execute(
                            "SELECT subject FROM public.cj_account WHERE state='active' "
                            "AND (expires_at IS NULL OR expires_at>clock_timestamp()) ORDER BY subject"
                        ).fetchall()]
                def roster_active(sub):
                    with worker() as wconn:
                        return wconn.execute(
                            "SELECT 1 FROM public.cj_account WHERE scope=%s AND state='active' "
                            "AND (expires_at IS NULL OR expires_at>clock_timestamp())",
                            (scope_for(ISSUER, sub),),
                        ).fetchone() is not None
                (auth_dir / 'private.pem').write_bytes(KEY.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
                outcomes = run_worker.run_once(
                    db, FakeProvider(), auth_dir, account_admission=True,
                    account_roster=True, roster_subjects=roster_subjects, roster_active=roster_active,
                )
                assert any(o.status == 'completed' for o in outcomes), outcomes
                with owner() as conn:
                    ledger_row = conn.execute(
                        'SELECT revision, format_version, ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                        (acct_b_ledger,),
                    ).fetchone()
                    assert ledger_row is not None and ledger_row[0] > 0 and ledger_row[1] == 2, ledger_row
                    assert ledger_row[2]['config']['budget'] == 800
                    assert conn.execute(
                        'SELECT policy FROM cj_native4_usage_profile WHERE scope=%s AND ledger_scope=%s',
                        (acct_b, acct_b_ledger),
                    ).fetchone() == ('lio-native4.1',)
                    rev_after = ledger_row[0]
                # Repeat call must NOT overwrite, refill, or reset ledger.
                with runtime() as conn:
                    conn.execute("SELECT set_config('cj.message_scope',%s,true)", (acct_b,))
                    conn.execute("SELECT set_config('cj.usage_scope',%s,true)", (acct_b_ledger,))
                    conn.execute('SELECT public.cj_account_provision_ledger(%s,%s,%s,%s,50,8,2,10000,600,true)',
                                 (acct_b, acct_b_ledger, test_meter.period_start, test_meter.period_end))
                with owner() as conn:
                    assert conn.execute(
                        "SELECT revision, (ledger->'config'->>'budget')::int FROM cj_usage_ledger_candidate WHERE scope_id=%s",
                        (acct_b_ledger,),
                    ).fetchone() == (rev_after, 800)
        finally:
            for key, val in (('CJ_ENV', prev_env[0]), (ACCOUNT_ROSTER_ENABLED, prev_env[1])):
                if val is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = val
        print('PASS E2E dynamic account (invited.json=[]): message -> auto ledger -> worker pickup -> reply & budget deduction')

        # 9. Down migration refuses while cj_account holds rows AND under non-read-committed isolation.
        down_sql = (ROOT / 'backend/migrations/down/0081_cj_account_roster.down.sql').read_text()
        assert _refused(owner, down_sql)
        with owner() as conn:
            try:
                with conn.transaction():
                    conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                    conn.execute(down_sql)
            except psycopg.Error as exc:
                assert 'complete visibility and a fresh snapshot' in str(exc), exc
            else:
                raise AssertionError('down/0081 accepted REPEATABLE READ snapshot')
        print('PASS down/0081 refuses while cj_account holds rows and under REPEATABLE READ snapshot')


if __name__ == '__main__':
    _main()
