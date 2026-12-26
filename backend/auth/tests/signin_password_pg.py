"""#2540 migration 0065 and password sign-in (ADR-0013, ACCOUNT-SIGNIN@1.1) on a fresh restricted PG
(scripts/pg_suites.py signin_password).

Schema: the worker's two exceptions and nothing more (password table without DELETE; on cj_message_scope only the
session floor of a bound formal account, only upwards, no other column readable or writable, invitation and unbound
rows untouched), the password row rules, erasure, and the refusing down.
Worker: one answer and one scrypt for every failed sign-in (same statements), the cooldown ladder, reset clearing
the cooldown and raising the floor, rule order (length/common before the code, email after), admission, concurrent
registration, erasure racing a setup, bounded lock waits, link code without a mailer, and no password in any log.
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import migrate  # noqa: E402
from cj_auth import formal_signin as core  # noqa: E402
from cj_auth.formal_signin import (Configuration, Denied, FormalSignin, NotOpen, PasswordRejected,  # noqa: E402
                                   ProviderProfile, Unavailable)
from cj_auth.signin_cleanup import SigninIdentityHook  # noqa: E402
from cj_cleanup.coordinator import Coordinator  # noqa: E402
from cj_cleanup.core import digest, encode  # noqa: E402
from cj_cleanup.hooks_v1_1 import Selection  # noqa: E402
from cj_cleanup.registry import freeze  # noqa: E402
from cj_cleanup.store import Store  # noqa: E402
from formal_signin_pg import GOOGLE_AUD, KEY, Mail, token  # noqa: E402

PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
PASSWORD = 'correct horse battery'
TARGET = 'business/signin-identities'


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


def raises(kind, fn, *args):
    try:
        fn(*args)
    except kind as exc:
        return exc
    raise AssertionError(f'{fn.__name__} did not raise {kind.__name__}')


def erase(cleanup, scope, name):
    store = Store(cleanup, digest(name.encode()), lambda stage: None)
    frozen = freeze(encode(dict(version='signin-password-' + name, stores=[dict(id='business', objects=[
        dict(id='signin-identities', cleanup_protocol='CLEANUP@1.1')])])), (TARGET,), versions=('CLEANUP@1.1',))
    host = Coordinator(store, lambda: frozen, {TARGET: SigninIdentityHook(store, scope)})
    host.create(name, digest(name.encode() + b'-op'), 'account',
                {TARGET: {'domain_scope': scope, 'selection': {'kind': 'account'}}})
    return host, host.request(name, TARGET, scope, Selection('account'))


class Recording(psycopg.Cursor):
    """Records every statement text the worker sends (the same-statements property of ADR-0013 section 4)."""
    log = None

    def execute(self, query, *args, **kw):
        if Recording.log is not None:
            Recording.log.append(query)
        return super().execute(query, *args, **kw)


def main(config):
    owner = lambda: psycopg.connect(**config)
    runtime = lambda: psycopg.connect(**dict(config, user='cj_m1_runtime'))
    worker = lambda: psycopg.connect(**dict(config, user='cj_signin_worker'), cursor_factory=Recording)
    cleanup = lambda: psycopg.connect(**dict(config, user='cj_local_cleanup'))
    keys = lambda kid: KEY.public_key() if kid == 'k1' else None
    profiles = dict(google=ProviderProfile('google', GOOGLE_AUD, keys))
    mail, log = Mail(), []

    def service(admission='open', methods=('email', 'password'), *, lock=None, mailer=mail, allow=frozenset()):
        conf = Configuration(methods, admission, frozenset(allow), b'i' * 32, b'c' * 32, profiles)
        return FormalSignin(conf, worker, mailer, log=log.append, lock=lock or threading.Lock())

    def pool(*suffixes):
        with owner() as conn:
            for s in suffixes:
                conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_expires_at,demo_session_floor) "
                             "VALUES (%s,'2027-01-31T00:00:00+08:00',0)", (PREFIX + s,))
                conn.execute('INSERT INTO cj_signin_pool(scope) VALUES (%s)', (PREFIX + s,))

    def code_for(svc, email):
        before = len(mail.sent)
        ch = svc.email_challenge(email, 'en')
        return ch['challenge_id'], mail.wait(before + 1)[-1][1]

    def other(code):
        return '000000' if code != '000000' else '111111'

    def floor(scope):
        with owner() as conn:
            return conn.execute('SELECT demo_session_floor FROM cj_message_scope WHERE scope=%s', (scope,)).fetchone()[0]

    def password_row(scope):
        with owner() as conn:
            return conn.execute('SELECT failed_count,cooldown_until-clock_timestamp() FROM cj_signin_password '
                                'WHERE scope=%s', (scope,)).fetchone()

    pool(*(f'{n:012d}' for n in range(1, 13)))
    invited = PREFIX + 'abcdefabcdef'
    with owner() as conn:
        conn.execute("INSERT INTO cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) "
                     "VALUES (%s,%s,'2027-01-31T00:00:00+08:00',5)", (invited, h('invite')))

    # 1. Grants: worker SELECT/INSERT(2)/UPDATE(3) on the password table, two columns of cj_message_scope; nobody else.
    with owner() as conn:
        assert conn.execute("SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee='cj_signin_worker' "
                            "AND table_name='cj_signin_password' ORDER BY 1").fetchall() == [('SELECT',)]
        assert conn.execute("SELECT privilege_type,column_name FROM information_schema.column_privileges "
                            "WHERE grantee='cj_signin_worker' AND table_name='cj_signin_password' "
                            "AND privilege_type<>'SELECT' ORDER BY 1,2").fetchall() == [
            ('INSERT', 'password_hash'), ('INSERT', 'scope'),
            ('UPDATE', 'cooldown_until'), ('UPDATE', 'failed_count'), ('UPDATE', 'password_hash')]
        assert conn.execute("SELECT privilege_type,column_name FROM information_schema.column_privileges "
                            "WHERE grantee='cj_signin_worker' AND table_name='cj_message_scope' ORDER BY 1,2").fetchall() == [
            ('SELECT', 'demo_session_floor'), ('SELECT', 'scope'), ('UPDATE', 'demo_session_floor')]
        assert conn.execute("SELECT count(*) FROM information_schema.role_table_grants WHERE table_name='cj_message_scope' "
                            "AND grantee='cj_signin_worker'").fetchone() == (0,)
        assert conn.execute("SELECT grantee,privilege_type FROM information_schema.role_table_grants "
                            "WHERE table_name='cj_signin_password' AND grantee<>'cj_signin_worker' AND grantee<>"
                            "(SELECT pg_get_userbyid(relowner) FROM pg_class WHERE relname='cj_signin_password') "
                            "ORDER BY 1,2").fetchall() == [('cj_local_cleanup', 'DELETE'), ('cj_local_cleanup', 'SELECT')]
        assert conn.execute("SELECT count(*) FROM pg_proc WHERE proname IN ('cj_signin_password_guard',"
                            "'cj_demo_guard_invitation') AND NOT prosecdef").fetchone() == (2,)
        assert conn.execute("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class "
                            "WHERE relname='cj_signin_password'").fetchone() == (True,)
        assert conn.execute("SELECT rolinherit,rolbypassrls FROM pg_roles WHERE rolname='cj_signin_worker'").fetchone() == (False, False)
    assert refused(runtime, 'SELECT 1 FROM cj_signin_password')
    print('PASS 0065 grants: worker SELECT, INSERT(scope,password_hash), UPDATE(password_hash,failed_count,'
          'cooldown_until) on cj_signin_password, no DELETE; on cj_message_scope only SELECT(scope,demo_session_floor) '
          'and UPDATE(demo_session_floor); runtime nothing; cleanup SELECT/DELETE; no SECURITY DEFINER; RLS forced')

    # 2. Exception 2: only the floor of a bound formal account, only upwards; no other column, no other row.
    svc = service()
    challenge, code = code_for(svc, 'first@example.invalid')
    started = int(time.time())
    first, first_floor = svc.password_setup(challenge, code, PASSWORD)
    assert first.startswith(PREFIX) and first_floor >= started + 1
    unbound = PREFIX + '000000000012'
    for statement in ('SELECT demo_invite_digest FROM cj_message_scope', 'SELECT * FROM cj_message_scope',
                      'SELECT demo_invite_expires_at FROM cj_message_scope', 'SELECT 1 FROM cj_message_chat',
                      "UPDATE cj_message_scope SET demo_invite_expires_at=clock_timestamp() WHERE scope='%s'" % first,
                      "UPDATE cj_message_scope SET demo_revoked_at=clock_timestamp() WHERE scope='%s'" % first,
                      "UPDATE cj_message_scope SET scope=scope WHERE scope='%s'" % first,
                      "INSERT INTO cj_message_scope(scope) VALUES ('%s')" % (PREFIX + '999999999998'),
                      "DELETE FROM cj_message_scope WHERE scope='%s'" % first):
        assert refused(worker, statement), statement
    with worker() as conn:
        visible = {r[0] for r in conn.execute('SELECT scope FROM cj_message_scope').fetchall()}
        assert visible == {first}, visible  # not the unbound pool rows, not the invitation, not plain accounts
        for scope in (invited, unbound):
            assert conn.execute('UPDATE cj_message_scope SET demo_session_floor=demo_session_floor WHERE scope=%s',
                                (scope,)).rowcount == 0
    with owner() as conn:
        conn.execute('UPDATE cj_message_scope SET demo_session_floor=%s WHERE scope=%s', (int(time.time()) + 1000, first))
    high = floor(first)
    with worker() as conn:  # whatever is written, the trigger keeps greatest(old, clock+1): never lower
        assert conn.execute('UPDATE cj_message_scope SET demo_session_floor=0 WHERE scope=%s RETURNING demo_session_floor',
                            (first,)).fetchone() == (high,)
    with owner() as conn:
        conn.execute('UPDATE cj_message_scope SET demo_session_floor=0 WHERE scope=%s', (first,))
    before = int(time.time())
    with worker() as conn:
        raised = conn.execute('UPDATE cj_message_scope SET demo_session_floor=-5 WHERE scope=%s RETURNING demo_session_floor',
                              (first,)).fetchone()[0]
    assert before + 1 <= raised <= int(time.time()) + 1, (before, raised)
    assert floor(invited) == 5
    print('PASS floor exception: worker sees and raises only bound formal rows; the trigger stores greatest(old, '
          'clock+1) whatever is written; no other column readable or writable; invitation and unbound rows untouched')

    # 3. Password row rules.
    good = core.hash_password('another good one')
    for statement, args in (('INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s)', (unbound, good)),
                            ('INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s)', (invited, good)),
                            ('INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s)', (first, 'plain text')),
                            ('INSERT INTO cj_signin_password(scope,password_hash,failed_count) VALUES (%s,%s,3)', (unbound, good)),
                            ('UPDATE cj_signin_password SET failed_count=failed_count+2 WHERE scope=%s', (first,)),
                            ('UPDATE cj_signin_password SET failed_count=-1 WHERE scope=%s', (first,)),
                            ("UPDATE cj_signin_password SET cooldown_until=clock_timestamp()+interval '5 hours' WHERE scope=%s", (first,)),
                            ('UPDATE cj_signin_password SET password_hash=%s,failed_count=1 WHERE scope=%s', (good, first)),
                            ('UPDATE cj_signin_password SET updated_at=now() WHERE scope=%s', (first,)),
                            ('UPDATE cj_signin_password SET scope=%s WHERE scope=%s', (unbound, first)),
                            ('DELETE FROM cj_signin_password', ()),
                            ('TRUNCATE cj_signin_password', ())):
        assert refused(worker, statement, *args), statement
    assert refused(owner, 'TRUNCATE cj_signin_password CASCADE')
    with worker() as conn:
        conn.execute('UPDATE cj_signin_password SET failed_count=failed_count+1 WHERE scope=%s', (first,))
        conn.execute("UPDATE cj_signin_password SET cooldown_until=clock_timestamp()+interval '4 hours' WHERE scope=%s", (first,))
        conn.execute('UPDATE cj_signin_password SET password_hash=%s,failed_count=0,cooldown_until=NULL WHERE scope=%s',
                     (good, first))
    assert password_row(first) == (0, None)
    print('PASS password rows: only for a bound account, PHC scrypt shape, start clear; count only +1 or 0; cooldown '
          '<= 4 h; a new hash clears both; scope/updated_at immutable; no DELETE/TRUNCATE (owner included)')

    # 4. Sign-in: four failures (unknown, wrong, no password, cooldown) share one answer, one scrypt, same statements.
    svc = service()
    challenge, code = code_for(svc, 'traveller@example.invalid')
    scope, _ = svc.password_setup(challenge, code, PASSWORD)
    assert svc.sign_in_password('Traveller@Example.invalid ', PASSWORD) == scope
    challenge, code = code_for(svc, 'codeonly@example.invalid')
    code_only = svc.sign_in_code('email', challenge, code)  # an account with no password
    real = core.hashlib.scrypt
    sequences = {}

    def probe(name, email, password):
        """One sign-in: its first transaction's statements, and exactly one scrypt whatever the outcome."""
        calls = []

        def counting(*args, **kw):
            calls.append(1)
            return real(*args, **kw)
        core.hashlib.scrypt, Recording.log = counting, []
        try:
            try:
                outcome = svc.sign_in_password(email, password)
            except Denied:
                outcome = 'denied'
            sequences[name] = Recording.log[:2]
        finally:
            core.hashlib.scrypt, Recording.log = real, None
        assert len(calls) == 1, (name, len(calls))
        return outcome
    for name, email, password in (('unknown', 'nobody@example.invalid', PASSWORD),
                                  ('wrong', 'traveller@example.invalid', 'not the password'),
                                  ('no password', 'codeonly@example.invalid', PASSWORD),
                                  ('too short', 'traveller@example.invalid', 'short'),
                                  ('lone surrogate', 'traveller@example.invalid', '\ud800' + PASSWORD)):
        assert probe(name, email, password) == 'denied', name
    assert password_row(scope)[0] == 1  # only 'wrong' counted: unusable passwords count nothing (review P2-1)
    assert probe('right', 'traveller@example.invalid', PASSWORD) == scope
    assert len({tuple(v) for v in sequences.values()}) == 1, sequences  # the success adds a second transaction after
    assert password_row(scope)[0] == 0  # the success cleared the one failure
    assert code_only.startswith(PREFIX)
    print('PASS one answer: unknown email, wrong password, account without password, too short, a lone surrogate '
          '(no UTF-8 form) and the right password run the same two statements and exactly one scrypt each; failures '
          'all Denied (401); unusable passwords count nothing')

    # 5. Cooldown ladder: 5 failures -> 15 min; then 30 min, 1 h, 2 h, 4 h, 4 h; during it nothing counts.
    for _ in range(4):
        raises(Denied, svc.sign_in_password, 'traveller@example.invalid', 'wrong wrong')
    assert password_row(scope)[0] == 4 and password_row(scope)[1] is None
    raises(Denied, svc.sign_in_password, 'traveller@example.invalid', 'wrong wrong')
    ladder = []
    for _ in range(6):
        count, left = password_row(scope)
        ladder.append((count, round(left.total_seconds() / 60)))
        raises(Denied, svc.sign_in_password, 'traveller@example.invalid', PASSWORD)  # right password, cooling down
        assert password_row(scope)[0] == count  # not counted during the cooldown
        with owner() as conn:
            conn.execute("ALTER TABLE cj_signin_password DISABLE TRIGGER cj_signin_password_guard")
            conn.execute("UPDATE cj_signin_password SET cooldown_until=clock_timestamp()-interval '1 second' WHERE scope=%s", (scope,))
            conn.execute("ALTER TABLE cj_signin_password ENABLE TRIGGER cj_signin_password_guard")
        raises(Denied, svc.sign_in_password, 'traveller@example.invalid', 'wrong wrong')
    assert ladder == [(5, 15), (6, 30), (7, 60), (8, 120), (9, 240), (10, 240)], ladder
    count = password_row(scope)[0]
    assert probe('cooling down', 'traveller@example.invalid', PASSWORD) == 'denied'  # review P3-3
    assert sequences['cooling down'] == sequences['wrong'] and password_row(scope)[0] == count
    print(f'PASS cooldown ladder {ladder}: the right password is refused while cooling down, nothing is counted, and '
          'the cooldown path runs the same statements and one scrypt')

    # 6. Reset during a cooldown: the code can still be requested (limited only by the code quota); setup clears the
    #    cooldown, raises the floor past every older session, and the old password stops working.
    assert password_row(scope)[1] is not None
    old_floor = floor(scope)
    started = int(time.time())
    challenge, code = code_for(svc, 'traveller@example.invalid')
    scope_again, new_floor = svc.password_setup(challenge, code, 'a brand new secret')
    assert scope_again == scope and new_floor >= old_floor and new_floor > started and new_floor == floor(scope)
    assert password_row(scope) == (0, None)
    raises(Denied, svc.sign_in_password, 'traveller@example.invalid', PASSWORD)
    assert svc.sign_in_password('traveller@example.invalid', 'a brand new secret') == scope
    challenge, code = code_for(svc, 'traveller@example.invalid')  # same second or the next: never below the last
    _, newer = svc.password_setup(challenge, code, 'a brand new secret 2')
    assert newer >= new_floor and newer >= int(time.time())
    print('PASS reset: code still requestable while cooling down; setup clears count and cooldown, floor rises above '
          'the previous floor and the setup time (older sessions refused), old password refused, new one signs in')

    # 7. Rule order: length/common before the code (nothing counted), email only after a correct code.
    challenge, code = code_for(svc, 'rules@example.invalid')
    for password, rule in (('short', 'length'), ('x' * 129, 'length'), ('pass\x00word1', 'length'),
                           ('password1', 'common'), ('PASSWORD1', 'common'), ('１２３４５６７８', 'common'),
                           ('\ud800' + PASSWORD, 'length')):
        assert raises(PasswordRejected, svc.password_setup, challenge, other(code), password).rule == rule, password
    raises(Denied, svc.password_setup, challenge, other(code), 'Rules@Example.invalid')  # wrong code: plain 401
    assert raises(PasswordRejected, svc.password_setup, challenge, code, ' RULES@example.invalid ').rule == 'email'
    with owner() as conn:  # one wrong code counted; the email refusal rolled back and left the code usable
        assert conn.execute('SELECT attempts,consumed_at IS NULL FROM cj_signin_challenge WHERE challenge_id=%s',
                            (challenge,)).fetchone() == (1, True)
    rules_scope, _ = svc.password_setup(challenge, code, 'rules are rules')
    assert rules_scope.startswith(PREFIX)
    print('PASS rules: length (incl. control characters) and common (NFKC, any case) refused before the code with no '
          'try counted; the email rule only after a correct code, which stays usable')

    # 8. Admission: closed refuses a new address (403) but resets an existing account; allowlist admits listed ones.
    closed = service('closed')
    challenge, _ = closed.email_challenge('newcomer@example.invalid', 'en')
    time.sleep(0.3)
    raises(Denied, closed.password_setup, challenge, '123456', 'newcomer password')  # no code was sent or stored
    with owner() as conn:
        conn.execute("INSERT INTO cj_signin_challenge(challenge_id,kind,secret_digest,email_digest,expires_at) "
                     "VALUES ('closed-admission-proof-0001','email_code',%s,%s,clock_timestamp()+interval '5 minutes')",
                     (closed._secret('code', 'closed-admission-proof-0001', '123456'),
                      closed.email_digest('newcomer@example.invalid')))
    raises(NotOpen, closed.password_setup, 'closed-admission-proof-0001', '123456', 'newcomer password')
    challenge, code = code_for(closed, 'traveller@example.invalid')
    assert closed.password_setup(challenge, code, 'closed but mine')[0] == scope
    listed = service('allowlist', allow={closed.email_digest('listed@example.invalid')})
    challenge, code = code_for(listed, 'listed@example.invalid')
    assert listed.password_setup(challenge, code, 'listed password')[0].startswith(PREFIX)
    print('PASS admission: closed opens no account (403) yet resets an existing one; allowlist admits listed addresses')

    # 9. Concurrent registration of one address (two signer instances, no shared lock): one account, both answered.
    a, b = service(), service()
    ca, cb = code_for(a, 'twin@example.invalid'), code_for(b, 'twin@example.invalid')
    results, gate = {}, threading.Barrier(2)

    def run(name, svc_, ch):
        gate.wait()
        try:
            results[name] = svc_.password_setup(ch[0], ch[1], f'twin password {name}')[0]
        except Exception as exc:  # noqa: BLE001
            results[name] = type(exc).__name__
    threads = [threading.Thread(target=run, args=(n, s, c)) for n, s, c in (('a', a, ca), ('b', b, cb))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results['a'] == results['b'] and results['a'].startswith(PREFIX), results
    with owner() as conn:
        assert conn.execute("SELECT count(*) FROM cj_signin_identity WHERE provider='email' AND identity_digest=%s",
                            (a.email_digest('twin@example.invalid'),)).fetchone() == (1,)
        assert conn.execute('SELECT count(*) FROM cj_signin_password WHERE scope=%s', (results['a'],)).fetchone() == (1,)
    print('PASS concurrent registration: one identity, one account, one password row; both requests answered')

    # 10. Bounded waits: SIGNER_LOCK held -> Unavailable after ~2 s; a locked floor row -> Unavailable after 500 ms.
    started = time.monotonic()
    core.hash_password('timing reference')
    hashing = time.monotonic() - started  # each setup hashes before waiting: allow for it on a slow runner (P3-4)
    held = threading.Lock()
    held.acquire()
    busy = service(lock=held)
    challenge, code = code_for(busy, 'traveller@example.invalid')
    started = time.monotonic()
    raises(Unavailable, busy.password_setup, challenge, code, 'waiting for the lock')
    assert 1.8 <= time.monotonic() - started < 2 * hashing + 3.5
    held.release()
    blocker = owner()
    blocker.execute('SELECT 1 FROM cj_message_scope WHERE scope=%s FOR UPDATE', (scope,))
    started = time.monotonic()
    raises(Unavailable, busy.password_setup, challenge, code, 'waiting for the row')
    assert time.monotonic() - started < 2 * hashing + 1.5
    blocker.rollback()
    blocker.close()
    with owner() as conn:  # rolled back: the code is still unused and the password unchanged
        assert conn.execute('SELECT consumed_at IS NULL FROM cj_signin_challenge WHERE challenge_id=%s',
                            (challenge,)).fetchone() == (True,)
    assert busy.sign_in_password('traveller@example.invalid', 'closed but mine') == scope
    print('PASS bounded waits: signer lock busy -> 503 after 2 s; a locked session-floor row -> 503 within 500 ms '
          '(lock_timeout), everything rolled back')

    # 11. Erasure racing a setup paused after its password write: waited for, then the row is erased too.
    challenge, code = code_for(svc, 'erased@example.invalid')
    victim, _ = svc.password_setup(challenge, code, 'soon to be erased')
    challenge, code = code_for(svc, 'erased@example.invalid')
    paused, release = threading.Event(), threading.Event()

    class Pausing:
        def __init__(self):
            self.conn = worker()

        def __enter__(self):
            self.conn.__enter__()
            return self

        def __exit__(self, *exc):
            return self.conn.__exit__(*exc)

        def cursor(self):
            cur = self.conn.cursor()

            class Cursor:
                def execute(_, statement, *args, **kw):
                    if statement.startswith('UPDATE cj_message_scope') and not paused.is_set():
                        paused.set()
                        release.wait(30)
                    return cur.execute(statement, *args, **kw)
            return Cursor()
    racing = FormalSignin(svc.c, Pausing, mail, lock=threading.Lock())
    outcome, erased = {}, {}

    def setup():
        try:
            outcome['r'] = racing.password_setup(challenge, code, 'raced password')[0]
        except Exception as exc:  # noqa: BLE001
            outcome['r'] = type(exc).__name__
    setter = threading.Thread(target=setup)
    setter.start()
    assert paused.wait(10), outcome
    host, request = erase(cleanup, victim, 'erase-password-race')
    eraser = threading.Thread(target=lambda: erased.update(status=host.advance(request)['status']))
    eraser.start()
    time.sleep(1.0)
    release.set()
    setter.join(30)
    eraser.join(30)
    assert erased.get('status') == 'complete', (erased, outcome)
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_password WHERE scope=%s', (victim,)).fetchone() == (0,)
        assert conn.execute('SELECT count(*) FROM cj_signin_identity WHERE scope=%s', (victim,)).fetchone() == (0,)
        assert conn.execute('SELECT state FROM cj_signin_pool WHERE scope=%s', (victim,)).fetchone() == ('retired',)
    assert refused(worker, 'INSERT INTO cj_signin_password(scope,password_hash) VALUES (%s,%s)', victim, good)
    raises(Denied, svc.sign_in_password, 'erased@example.invalid', 'raced password')
    raises(Denied, svc.sign_in_password, 'erased@example.invalid', 'soon to be erased')
    print(f'PASS erasure racing a paused setup: no deadlock (setup outcome: {outcome["r"]}), password row, identities '
          'and pool account erased/retired; a retired account takes no password; old and new passwords refused')

    # 12. Plain erasure deletes the password row; the cleanup role sees nothing outside an account operation.
    host, request = erase(cleanup, rules_scope, 'erase-password-plain')
    assert host.advance(request)['status'] == 'complete'
    with owner() as conn:
        assert conn.execute('SELECT count(*) FROM cj_signin_password WHERE scope=%s', (rules_scope,)).fetchone() == (0,)
    with cleanup() as conn:
        conn.execute("SELECT set_config('cj.cleanup_scope',%s,false),set_config('cj.cleanup_purpose','account',false)",
                     (scope,))
        assert conn.execute('DELETE FROM cj_signin_password').rowcount == 0
    print('PASS account erasure deletes the password row (same original operation); none otherwise')

    # 13. Link code without a mailer (@1.1 Gate): 503 instead of a 409 whose code could never arrive.
    apple_less = service(methods=('google',), mailer=None)
    n = apple_less.issue_nonce('google')
    raises(Unavailable, apple_less.sign_in_token, 'google', n['nonce_id'], n['nonce'],
           token('google', 'g-link', n['nonce'], email='traveller@example.invalid', hd='example.invalid'))
    assert 'ACCOUNT_SIGNIN_LINK_NO_MAILER' in log
    print('PASS link code needed with no mailer: Unavailable (503), ACCOUNT_SIGNIN_LINK_NO_MAILER logged')

    # 14. No password anywhere in logs or exception text.
    secrets_seen = [PASSWORD, 'a brand new secret', 'closed but mine', 'rules are rules', 'raced password']
    assert not any(s in line for s in secrets_seen for line in log), log
    for fn, args in ((svc.sign_in_password, ('traveller@example.invalid', 'leaky secret 1')),
                     (svc.password_setup, ('x' * 22, '123456', 'leaky secret 2')),
                     (svc.password_setup, ('x' * 22, '123456', 'leaky'))):
        try:
            fn(*args)
        except Exception as exc:  # noqa: BLE001
            assert 'leaky' not in repr(exc) and 'leaky' not in str(exc.args)
    print('PASS no password in the worker log or in any exception')

    # 15. Down refuses while a hash (or 0081 dual-written cj_account row) exists; empty -> down to 64 and back up.
    with owner() as conn:
        if conn.execute("SELECT to_regclass('public.cj_account') IS NOT NULL").fetchone()[0]:
            try:
                with conn.transaction():
                    migrate.down(conn, migrate.load(), 64)
            except psycopg.Error as exc:
                assert 'cj_account_roster down refused' in str(exc), exc
            else:
                raise AssertionError('0081 down dropped cj_account rows')
            conn.execute('DELETE FROM cj_account')
    try:
        with psycopg.connect(**config, autocommit=True) as conn:
            migrate.down(conn, migrate.load(), 64)
    except psycopg.Error as exc:
        assert 'signin_password down refused' in str(exc), exc
    else:
        raise AssertionError('0065 down dropped password hashes')
    with owner() as conn:
        conn.execute('ALTER TABLE cj_signin_password DISABLE TRIGGER cj_signin_password_no_truncate')
        conn.execute('TRUNCATE cj_signin_password')
    with psycopg.connect(**config, autocommit=True) as conn:
        migrate.down(conn, migrate.load(), 64)
        assert conn.execute("SELECT to_regclass('public.cj_signin_password')").fetchone() == (None,)
        assert conn.execute("SELECT count(*) FROM information_schema.column_privileges WHERE grantee='cj_signin_worker' "
                            "AND table_name='cj_message_scope'").fetchone() == (0,)
    assert refused(worker, 'SELECT scope FROM cj_message_scope')
    with psycopg.connect(**config, autocommit=True) as conn:
        migrate.up(conn, migrate.load(), 65)
        assert conn.execute("SELECT to_regclass('public.cj_signin_password')").fetchone() == ('cj_signin_password',)
    print('PASS 0065 down refused while a password hash exists; empty down to 64 drops the table and both floor '
          'policies and grants; up again exact')


if __name__ == '__main__':
    main(json.loads(Path(os.environ['CJ_E2E_CONNINFO']).read_text()))
