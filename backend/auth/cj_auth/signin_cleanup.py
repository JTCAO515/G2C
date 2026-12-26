"""Formal sign-in erasure and retention (#1883, ADR-0011 sections 3 and 7; migration 0063).

SigninIdentityHook is the CLEANUP@1.1 hook for business/signin-identities. Under the original account
operation it deletes the account's identity bindings, password hash (0065, ADR-0013) and link codes, and
retires its pool row so the account is never handed to anyone again. Invitation accounts have no pool row and no identities; the hook
confirms that too. Once the staff audit exists (0066) it also clears the account from that audit in the same transaction.
SigninStaffAuditHook is the hook for business/signin-staff-audit: it clears the account from the staff audit (staff, time
and action stay) and deletes nothing; either hook may run first. purge_expired uses cj_local_cleanup to remove challenges 24 hours after expiry
and completed or expired revocation rows.
"""

ERASE = ('DELETE FROM cj_signin_identity WHERE scope=%s',
         'DELETE FROM cj_signin_password WHERE scope=%s',
         'DELETE FROM cj_signin_challenge WHERE link_scope=%s')
RETIRE = "UPDATE cj_signin_pool SET state='retired' WHERE scope=%s AND state<>'retired'"
REMAINING = ('SELECT 1 FROM cj_signin_identity WHERE scope=%s LIMIT 1',
             'SELECT 1 FROM cj_signin_password WHERE scope=%s LIMIT 1',
             'SELECT 1 FROM cj_signin_challenge WHERE link_scope=%s LIMIT 1')
POOL_STATE = 'SELECT state FROM cj_signin_pool WHERE scope=%s'
# Account roster (0081, ADR-0019): mark the account irreversibly erased on account cleanup (skipped before 0081).
ACCOUNT_EXISTS = "SELECT to_regclass('public.cj_account') IS NOT NULL"
ACCOUNT_ERASE = "UPDATE cj_account SET state='erased' WHERE scope=%s AND state<>'erased'"
ACCOUNT_STATE = 'SELECT state FROM cj_account WHERE scope=%s'
# Same order as the worker's password-setup (identity, password, challenge): ADR-0013 section 10.
LOCK = 'LOCK TABLE cj_signin_identity, cj_signin_password, cj_signin_challenge IN SHARE MODE'
# Staff audit (0066), taken first: a staff lookup that already wrote its row commits before the erasure reads it,
# and one that has not waits and then finds the account gone (cj_auth.signin_admin). SHARE ROW EXCLUSIVE, not SHARE:
# it conflicts with itself, so two erasures queue here instead of both holding SHARE and deadlocking on the UPDATE.
# purge_expired touches this table before the challenges, in the same order as the erasure.
AUDIT_EXISTS = "SELECT to_regclass('public.cj_signin_staff_audit') IS NOT NULL"
AUDIT_LOCK = 'LOCK TABLE cj_signin_staff_audit IN SHARE ROW EXCLUSIVE MODE'
AUDIT_DELINK = 'UPDATE cj_signin_staff_audit SET scope=NULL WHERE scope=%s'
AUDIT_LINKED = 'SELECT 1 FROM cj_signin_staff_audit WHERE scope=%s LIMIT 1'


def _delink_staff_audit(cur, scope, locked=False):
    """True when no staff audit row names the scope afterwards (or the table does not exist yet)."""
    if not cur.execute(AUDIT_EXISTS).fetchone()[0]:
        return True
    if not locked:
        cur.execute(AUDIT_LOCK)
    cur.execute(AUDIT_DELINK, (scope,))
    return cur.execute(AUDIT_LINKED, (scope,)).fetchone() is None


class SigninIdentityHook:
    def __init__(self, store, scope):
        self.store, self.scope = store, scope

    def execute(self, request):
        from cj_cleanup.core import Denied
        from cj_cleanup.store import original_result, record_result, require_intent
        if (request.subject_digest != self.store.subject_digest or request.domain_scope != self.scope
                or request.selection.kind != 'account'):
            raise Denied('formal sign-in cleanup unavailable')
        with self.store.transaction(request.operation_id) as cur:
            old = original_result(cur, request)
            if old is not None:
                return old
            require_intent(cur, request)
            cur.execute("SELECT set_config('cj.cleanup_scope',%s,true),set_config('cj.cleanup_purpose','account',true)",
                        (self.scope,))
            audit = cur.execute(AUDIT_EXISTS).fetchone()[0]
            if audit:
                cur.execute(AUDIT_LOCK)
            # Retire first: the row lock waits for a sign-in that is binding this account right now.
            cur.execute(RETIRE, (self.scope,))
            account_table = cur.execute(ACCOUNT_EXISTS).fetchone()[0]
            if account_table:
                cur.execute(ACCOUNT_ERASE, (self.scope,))
            # A binding or link code inserted concurrently saw the account still bound (its foreign key takes
            # only KEY SHARE, which the retirement does not conflict with). SHARE waits for those inserters to
            # commit, so the deletes below see their rows, and blocks new ones until this transaction ends,
            # after which the insert triggers see the account retired and refuse.
            cur.execute(LOCK)
            for statement in ERASE:
                cur.execute(statement, (self.scope,))
            if any(cur.execute(query, (self.scope,)).fetchone() is not None for query in REMAINING):
                raise Denied('formal sign-in cleanup unconfirmed')
            if audit and not _delink_staff_audit(cur, self.scope, locked=True):
                raise Denied('formal sign-in staff audit cleanup unconfirmed')
            if cur.execute(POOL_STATE, (self.scope,)).fetchone() not in (None, ('retired',)):
                raise Denied('formal sign-in pool retirement unconfirmed')
            if account_table and cur.execute(ACCOUNT_STATE, (self.scope,)).fetchone() not in (None, ('erased',)):
                raise Denied('formal account roster erasure unconfirmed')
            return record_result(cur, request, 'confirmed')

    def reconcile(self, request):
        from cj_cleanup.store import original_result, receipt_for
        with self.store.transaction(request.operation_id, writing=False) as cur:
            value = original_result(cur, request)
        return value if value is not None else receipt_for(request, 'unknown')


class SigninStaffAuditHook:
    """CLEANUP@1.1 hook for business/signin-staff-audit (0066): clears the erased account from the staff audit,
    keeps staff, time and action, deletes nothing. Idempotent with SigninIdentityHook, which does the same."""

    def __init__(self, store, scope):
        self.store, self.scope = store, scope

    def execute(self, request):
        from cj_cleanup.core import Denied
        from cj_cleanup.store import original_result, record_result, require_intent
        if (request.subject_digest != self.store.subject_digest or request.domain_scope != self.scope
                or request.selection.kind != 'account'):
            raise Denied('formal sign-in staff audit cleanup unavailable')
        with self.store.transaction(request.operation_id) as cur:
            old = original_result(cur, request)
            if old is not None:
                return old
            require_intent(cur, request)
            cur.execute("SELECT set_config('cj.cleanup_scope',%s,true),set_config('cj.cleanup_purpose','account',true)",
                        (self.scope,))
            if not _delink_staff_audit(cur, self.scope):
                raise Denied('formal sign-in staff audit cleanup unconfirmed')
            return record_result(cur, request, 'confirmed')

    def reconcile(self, request):
        from cj_cleanup.store import original_result, receipt_for
        with self.store.transaction(request.operation_id, writing=False) as cur:
            value = original_result(cur, request)
        return value if value is not None else receipt_for(request, 'unknown')


def purge_expired(connect, *, before_transaction=lambda cursor: None):
    """Delete challenges 24 hours after expiry, revocation rows once done or expired, and staff audit rows
    after 12 months (0066; skipped while that table does not exist yet).

    `connect` opens a cj_local_cleanup connection. Returns (challenges, revocations, staff audit rows) deleted.
    The policies, not this code, bound what can be deleted: nothing younger is visible to the DELETE.
    """
    with connect() as connection, connection.transaction(), connection.cursor() as cursor:
        before_transaction(cursor)
        audit = 0
        # Staff audit first: account erasure locks it before the challenges, so the same order cannot deadlock.
        if cursor.execute(AUDIT_EXISTS).fetchone()[0]:
            cursor.execute("SELECT set_config('cj.cleanup_purpose','signin_staff_audit_retention',true)")
            audit = cursor.execute(
                "DELETE FROM cj_signin_staff_audit WHERE at < clock_timestamp() - interval '12 months'").rowcount
        cursor.execute("SELECT set_config('cj.cleanup_purpose','signin_challenge_retention',true)")
        challenges = cursor.execute(
            "DELETE FROM cj_signin_challenge WHERE expires_at < clock_timestamp() - interval '24 hours'").rowcount
        cursor.execute("SELECT set_config('cj.cleanup_purpose','signin_revocation_retention',true)")
        revocations = cursor.execute(
            'DELETE FROM cj_signin_revocation WHERE done_at IS NOT NULL OR expires_at < clock_timestamp()').rowcount
    return challenges, revocations, audit
