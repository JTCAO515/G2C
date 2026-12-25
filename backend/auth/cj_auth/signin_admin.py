"""Staff read of formal sign-in accounts (#1883 user admin P1, coord/design-signin-A/USER-ADMIN-SCOPE.md).

Runs in the Demo signing worker over its own role cj_signin_admin (migrations 0066, 0067). Read calls:

* accounts(staff): every pool account with its state, the methods it holds and their times, and for a formal account
  the suspension time and the session floor (bound accounts only). A retired account shows only its number and
  retirement time. No email and no digest is answered: ADR-0011 keeps only keyed digests.
* lookup(staff, email): the one account whose verified email is this address, or None. The digest is computed here
  with the worker's identity key and matched by cj_signin_admin_find_email (the role reads no digest); the address
  is not stored, logged or audited.

Write calls (0067, user admin P3), each on one bound formal account, by account number:
* revoke_sessions(staff, account): raise the session floor; every session issued before now stops working.
* suspend(staff, account): set the suspension time (and raise the floor); issuance, renewal and business admission
  refuse the account until it is resumed.
* resume(staff, account): clear the suspension time and raise the floor, so no session from before comes back.
The values themselves are set by 0067's guard (the clock), whatever this code writes. Each answers True when applied
and raises Conflict when the account is not a bound formal account or is already in the asked state; then nothing,
not even the audit row, is written.

Each call writes one append-only staff audit row (who, what, which account) in the same transaction as its read; a
call that cannot be audited answers nothing. Account erasure later clears the account from those rows
(cj_auth.signin_cleanup).
"""
from datetime import datetime, timezone
import re

from .formal_signin import _mac, normalize_email

STAFF = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}')
PREFIX = 'local:https://local.g2c.invalid:m4-synthetic-demo-'
ACCOUNT = re.compile(r'[a-z0-9]{12}')
MAX_ACCOUNTS = 10000  # #2563 (ADR-0019): dynamic cj_account rosters exceed the legacy 256 pool bound
PROVIDERS = ('apple', 'google', 'email')  # identities; the password method (0065) is read from cj_signin_password
STATES = ('unbound', 'bound', 'retired')
# The role cannot read identity digests; 0066's definer function matches one verified email's digest.
MATCH = 'SELECT match FROM cj_signin_admin_find_email(%s) AS match'
# Bounded waits: staff reads never hold up sign-in for long.
TIMEOUTS = ("SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '5s'")


class Unavailable(Exception):
    """The database or the audit refused; nothing is answered."""


class Conflict(Exception):
    """Not a bound formal account, or already in the asked state; nothing was written."""


# Audit first, then the account row. The INSERT takes the audit table lock before its snapshot (read committed), so
# an account erasure holding SHARE ROW EXCLUSIVE on the audit table (cj_auth.signin_cleanup) either commits first,
# and the account is no longer bound here, or waits for this transaction; neither side then waits for the other.
AUDIT_WRITE = ('INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) SELECT %s,%s,p.scope FROM cj_signin_pool p '
               "WHERE p.scope=%s AND p.state='bound'")
WRITES = {
    'revoke_sessions': 'UPDATE cj_message_scope SET demo_session_floor=demo_session_floor+1 WHERE scope=%s',
    'suspend': ('UPDATE cj_message_scope SET demo_revoked_at=clock_timestamp(),demo_session_floor=demo_session_floor+1 '
                'WHERE scope=%s AND demo_revoked_at IS NULL'),
    'resume': 'UPDATE cj_message_scope SET demo_revoked_at=NULL WHERE scope=%s AND demo_revoked_at IS NOT NULL',
}


ACCOUNT_EXISTS = "SELECT to_regclass('public.cj_account') IS NOT NULL"
ACCOUNT_STATE = {
    'suspend': "UPDATE cj_account SET state='suspended' WHERE scope=%s AND state='active'",
    'resume': "UPDATE cj_account SET state='active' WHERE scope=%s AND state='suspended'",
}


def _scope(account):
    if type(account) is not str or not ACCOUNT.fullmatch(account):
        raise ValueError('account number required')
    return PREFIX + account


def _staff(value):
    if type(value) is not str or not STAFF.fullmatch(value):
        raise ValueError('staff reference required')
    return value


def _account(scope):
    if type(scope) is not str or not scope.startswith(PREFIX) or not ACCOUNT.fullmatch(scope[len(PREFIX):]):
        raise Unavailable('unexpected pool scope')
    return scope[len(PREFIX):]


def _iso(value):
    if value is None:
        return None
    if type(value) is int:
        value = datetime.fromtimestamp(value, timezone.utc)
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class SigninAdmin:
    def __init__(self, identity_key, connect):
        if type(identity_key) is not bytes or len(identity_key) < 32:
            raise ValueError('explicit identity key required')
        self._key, self._connect = identity_key, connect

    def _call(self, staff, isolation, body):
        staff = _staff(staff)
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(f'SET TRANSACTION ISOLATION LEVEL {isolation}')
                for statement in TIMEOUTS:
                    cur.execute(statement)
                result = body(cur, staff)
                conn.commit()
                return result
        except (Unavailable, Conflict):  # the connection's context rolls the transaction back
            raise
        except Exception as exc:  # any database or driver failure: no answer without its audit row
            raise Unavailable(type(exc).__name__) from None

    def accounts(self, staff):
        def read(cur, staff):
            rows = cur.execute(
                'SELECT p.scope,p.state,p.bound_at,p.retired_at,m.demo_revoked_at,m.demo_session_floor '
                'FROM cj_signin_pool p LEFT JOIN cj_message_scope m ON m.scope=p.scope '
                'ORDER BY p.scope LIMIT %s', (MAX_ACCOUNTS + 1,)).fetchall()
            if len(rows) > MAX_ACCOUNTS:
                raise Unavailable('pool larger than expected')
            methods = {}
            for scope, provider, since, last in cur.execute(
                    'SELECT scope,provider,created_at,last_signin_at FROM cj_signin_identity '
                    'ORDER BY scope,provider').fetchall():
                if provider not in PROVIDERS:
                    raise Unavailable('unexpected provider')
                methods.setdefault(scope, []).append(dict(provider=provider, since=_iso(since), last_signin_at=_iso(last)))
            # 0067: bound accounts' password rows (scope and time only); last sign-in is not kept for passwords.
            for scope, since in cur.execute('SELECT scope,updated_at FROM cj_signin_password ORDER BY scope').fetchall():
                methods.setdefault(scope, []).append(dict(provider='password', since=_iso(since), last_signin_at=None))
            out = []
            for scope, state, bound_at, retired_at, revoked_at, floor in rows:
                if state not in STATES:
                    raise Unavailable('unexpected pool state')
                retired = state == 'retired'
                out.append(dict(account=_account(scope), state=state, bound_at=None if retired else _iso(bound_at),
                                retired_at=_iso(retired_at),
                                suspended_at=None if retired else _iso(revoked_at),
                                sessions_since=None if retired or floor is None else _iso(int(floor)),
                                methods=[] if retired else methods.get(scope, [])))
            cur.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action) VALUES (%s,'list')", (staff,))
            return out
        # One snapshot for both reads; the list names no account in the audit, so erasure has nothing to wait for.
        return self._call(staff, 'REPEATABLE READ', read)

    def lookup(self, staff, email):
        digest = _mac(self._key, 'email', normalize_email(email))  # ValueError for a malformed address

        def read(cur, staff):
            row = cur.execute(MATCH, (digest,)).fetchone()
            scope = None if row is None else row[0]
            # The audit row is written only if the match still holds when this statement holds the audit table:
            # an account erasure (SigninIdentityHook, SHARE ROW EXCLUSIVE on the audit table) either commits first, and the match
            # is gone, or waits for this transaction and then clears the account from the row.
            if cur.execute("INSERT INTO cj_signin_staff_audit(staff_ref,action,scope) SELECT %s,'lookup',%s "
                           f'WHERE %s::text IS NOT DISTINCT FROM ({MATCH})',
                           (staff, scope, scope, digest)).rowcount != 1:
                raise Unavailable('lookup changed while auditing')
            return None if scope is None else _account(scope)
        # Read committed: the INSERT reads the match afresh after its table lock is granted.
        return self._call(staff, 'READ COMMITTED', read)

    def _write(self, action, staff, account):
        scope = _scope(account)

        def write(cur, staff):
            if cur.execute(AUDIT_WRITE, (staff, action, scope)).rowcount != 1:
                raise Conflict('not a bound account')
            if cur.execute(WRITES[action], (scope,)).rowcount != 1:
                raise Conflict('not a formal account in that state')
            if action in ACCOUNT_STATE and cur.execute(ACCOUNT_EXISTS).fetchone()[0]:
                if cur.execute(ACCOUNT_STATE[action], (scope,)).rowcount != 1:
                    raise Conflict('account roster out of sync')
            return True
        return self._call(staff, 'READ COMMITTED', write)

    def revoke_sessions(self, staff, account):
        return self._write('revoke_sessions', staff, account)

    def suspend(self, staff, account):
        return self._write('suspend', staff, account)

    def resume(self, staff, account):
        return self._write('resume', staff, account)
