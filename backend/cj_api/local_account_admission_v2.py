"""ACCOUNT-ADMISSION@2: fresh local retirement read through cj_m1_runtime."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict
from threading import get_ident

from psycopg.pq import TransactionStatus

from cj_auth.interfaces import Fact
from cj_cleanup.core import Scope,digest,encode
from .composition import CompositionUnavailable


_retirement_permission = ContextVar('retirement_read_permission', default=None)
_retirement_lease = ContextVar('retirement_read_lease', default=None)


class _RetirementReadLease:
    def __init__(self, database, require_current, purpose):
        self.database = database
        self.require_current = require_current
        self.purpose = purpose
        self.thread = get_ident()
        self.owner = None
        self.connection = None

    def read(self, owner,issued_at):
        if get_ident() != self.thread or self.owner not in (None, owner):
            raise CompositionUnavailable('retirement read scope changed')
        self.require_current()
        if self.connection is None:
            self.connection = self.database.connect(owner)
            self.owner = owner
        # Keep each release lock and each snapshot within a single admission.
        # A concurrent retirement must be visible to the next SELECT.
        with self.connection.transaction(), self.connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ ONLY')
            self.connection.bind_scope(cursor)
            return _current_account(cursor,owner,issued_at)

    def borrow(self, database, owner):
        connection = self.connection
        if (database is not self.database or get_ident() != self.thread or owner != self.owner
                or connection is None or connection.closed
                or connection.info.transaction_status != TransactionStatus.IDLE):
            raise CompositionUnavailable('idle original request connection required')
        self.require_current()
        return connection


@contextmanager
def permit_retirement_read_lease(database, require_current):
    """Let an explicit host route opt its synchronous read operation in."""
    token = _retirement_permission.set((database, require_current))
    try:
        yield
    finally:
        _retirement_permission.reset(token)


@contextmanager
def retirement_read_operation(*, purpose=None):
    """Acquire and close the leased connection in the guarded worker thread."""
    permission = _retirement_permission.get()
    if permission is None:
        yield
        return
    lease = _RetirementReadLease(*permission, purpose)
    token = _retirement_lease.set(lease)
    try:
        yield
    finally:
        _retirement_lease.reset(token)
        if lease.connection is not None:
            lease.connection.close()


def request_scope_connection(database, scope, *, purpose):
    """Borrow the already authenticated scope in the current synchronous operation."""
    lease = _retirement_lease.get()
    if lease is None or lease.purpose != purpose:
        return None
    return lease.borrow(database, scope)


def subject_digest(principal):
    return digest(encode(asdict(Scope.from_principal('local',principal))))


def retired_for(database):
    """Canonical owner-scoped runtime SELECT only, with no cleanup credential.

    Missing schema/role/read certainty raises; the canonical AdmissionChecker
    converts the unavailable lookup to UNKNOWN, never presumed membership.
    """
    def retired(principal):
        from .local_app import scope_for
        owner=scope_for(principal.issuer,principal.subject)
        lease = _retirement_lease.get()
        # A lease belongs to the thread that opened it. A context copied into
        # another thread falls back to its own fresh read (the unleased path).
        if lease is not None and lease.database is database and lease.thread == get_ident():
            return lease.read(owner,principal.issued_at)
        with database.connect(owner) as conn:
            return _current_account(conn,owner,principal.issued_at)
    return retired


def _retirement_fact(row):
    if row not in ((True,), (False,)):
        raise CompositionUnavailable('account retirement state unavailable')
    return Fact.NO if row[0] else Fact.YES


ACCOUNT_ROSTER_ENABLED = 'CJ_ACCOUNT_ROSTER_ENABLED'


def account_roster_enabled(environ=None):
    """True for 'on', False for absent/'off'; any other value raises ValueError (fail closed)."""
    import os
    env = os.environ if environ is None else environ
    value = env.get(ACCOUNT_ROSTER_ENABLED, 'off')
    if value not in ('off', 'on'):
        raise ValueError('explicit_account_roster_enabled_on_or_off_required')
    return value == 'on'


def _account_roster_enabled():
    return account_roster_enabled()


def _current_account(connection,scope,issued_at):
    if scope.startswith('local:https://local.g2c.invalid:m4-synthetic-demo-'):
        if _account_roster_enabled():
            row=connection.execute("""SELECT public.cj_account_scope_current(%s) AND EXISTS (
                SELECT 1 FROM public.cj_message_scope WHERE scope=%s
                AND demo_invite_expires_at>clock_timestamp() AND demo_revoked_at IS NULL
                AND demo_session_floor<=%s) AND EXISTS (
                SELECT 1 FROM public.cj_account a WHERE a.scope=%s AND a.state='active'
                AND (a.expires_at IS NULL OR a.expires_at>clock_timestamp()))""",
                (scope,scope,issued_at,scope)).fetchone()
        else:
            row=connection.execute("""SELECT public.cj_account_scope_current(%s) AND EXISTS (
                SELECT 1 FROM public.cj_message_scope WHERE scope=%s
                AND demo_invite_expires_at>clock_timestamp() AND demo_revoked_at IS NULL
                AND demo_session_floor<=%s)""",(scope,scope,issued_at)).fetchone()
    else:
        from .supabase_test_database import current_authorization,hk_demo_enabled
        if hk_demo_enabled():
            try:current_authorization()
            except CompositionUnavailable:return Fact.YES
        row=connection.execute('SELECT public.cj_account_scope_current(%s)',(scope,)).fetchone()
    return _retirement_fact(row)


def retired_in_transaction(cursor, scope):
    """Check fresh retirement state on the same locked, bound MESSAGE transaction."""
    from .local_app import scope_for

    def retired(principal):
        if scope_for(principal.issuer, principal.subject) != scope:
            raise CompositionUnavailable('account retirement scope changed')
        return _current_account(cursor,scope,principal.issued_at)

    return retired


def account_checker_for(auth_dir,database,*,selected_subjects=None,roster_fallback=False):
    from .local_worker_context import checker_for
    roster_db = database if _account_roster_enabled() else None
    if roster_fallback:
        return checker_for(auth_dir,account_retired=retired_for(database),selected_subjects=selected_subjects,
                           roster_database=roster_db,roster_fallback=True)
    return checker_for(auth_dir,account_retired=retired_for(database),selected_subjects=selected_subjects,
                       roster_database=roster_db)
