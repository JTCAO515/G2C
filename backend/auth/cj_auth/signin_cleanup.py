"""Formal sign-in erasure and retention (#1883, ADR-0011 sections 3 and 7; migration 0063).

SigninIdentityHook is the CLEANUP@1.1 hook for business/signin-identities. Under the original account
operation it deletes the account's identity bindings, password hash (0065, ADR-0013) and link codes, and
retires its pool row so the account is never handed to anyone again. Invitation accounts have no pool row and no identities; the hook
confirms that too. purge_expired uses cj_local_cleanup to remove challenges 24 hours after expiry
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
# Same order as the worker's password-setup (identity, password, challenge): ADR-0013 section 10.
LOCK = 'LOCK TABLE cj_signin_identity, cj_signin_password, cj_signin_challenge IN SHARE MODE'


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
            # Retire first: the row lock waits for a sign-in that is binding this account right now.
            cur.execute(RETIRE, (self.scope,))
            # A binding or link code inserted concurrently saw the account still bound (its foreign key takes
            # only KEY SHARE, which the retirement does not conflict with). SHARE waits for those inserters to
            # commit, so the deletes below see their rows, and blocks new ones until this transaction ends,
            # after which the insert triggers see the account retired and refuse.
            cur.execute(LOCK)
            for statement in ERASE:
                cur.execute(statement, (self.scope,))
            if any(cur.execute(query, (self.scope,)).fetchone() is not None for query in REMAINING):
                raise Denied('formal sign-in cleanup unconfirmed')
            if cur.execute(POOL_STATE, (self.scope,)).fetchone() not in (None, ('retired',)):
                raise Denied('formal sign-in pool retirement unconfirmed')
            return record_result(cur, request, 'confirmed')

    def reconcile(self, request):
        from cj_cleanup.store import original_result, receipt_for
        with self.store.transaction(request.operation_id, writing=False) as cur:
            value = original_result(cur, request)
        return value if value is not None else receipt_for(request, 'unknown')


def purge_expired(connect, *, before_transaction=lambda cursor: None):
    """Delete challenges 24 hours after expiry and revocation rows once done or expired.

    `connect` opens a cj_local_cleanup connection. Returns (challenges, revocations) deleted. The
    policies, not this code, bound what can be deleted: nothing younger is visible to the DELETE.
    """
    with connect() as connection, connection.transaction(), connection.cursor() as cursor:
        before_transaction(cursor)
        cursor.execute("SELECT set_config('cj.cleanup_purpose','signin_challenge_retention',true)")
        challenges = cursor.execute(
            "DELETE FROM cj_signin_challenge WHERE expires_at < clock_timestamp() - interval '24 hours'").rowcount
        cursor.execute("SELECT set_config('cj.cleanup_purpose','signin_revocation_retention',true)")
        revocations = cursor.execute(
            'DELETE FROM cj_signin_revocation WHERE done_at IS NOT NULL OR expires_at < clock_timestamp()').rowcount
    return challenges, revocations
