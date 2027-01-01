"""Local-only composition on real PostgreSQL with a local development signing key (P2a).

Never a production entry point: requires CJ_ENV=local, an explicit connection JSON
file and a key directory created by scripts/dev_auth.py. Identity is the local
issuer/subject; the internal scope is derived on the server and provisioned here.
Real email OTP (Supabase) replaces the local key in P2c.
"""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from collections.abc import Mapping
from contextlib import contextmanager
from functools import partial
import json
import logging
import os
import re
from pathlib import Path
import tempfile
import stat
import time
from types import SimpleNamespace
import uuid

import psycopg
from psycopg.pq import TransactionStatus

from cj_auth.interfaces import CJAccessFacts, Fact
from cj_auth.jwt_adapter import JWTConfiguration, StaticPublicKeys, VerificationKey
from cj_message.postgres import Repository as MessageRepository
from cj_run.postgres import Repository as RunRepository
from cj_trip.postgres import Repository as TripRepository
from cj_agent.draft import trip_scope_for

from .composition import CompositionUnavailable, create_composed_app
from .local_run_context import load_run_context
from cj_message.needs_binding import needs_scope_for
from cj_message.travel import ABI as TRAVEL_ABI, PROFILE as TRAVEL_PROFILE
from cj_run.step_usage import ledger_scope_for
from cj_usage.codec import decode_stored
from cj_strict_json import reject_duplicates
from .run_display_composition import RunDisplayWireConfiguration
from .run_events_routes import RunEventsConfiguration
from .trip_composition import TripWireConfiguration

ISSUER = 'https://local.g2c.invalid'
AUDIENCE = 'g2c-local'
KEY_ID = 'local-dev'
RUN_RETENTION = timedelta(days=30)
_LOGGER = logging.getLogger(__name__)


def scope_for(issuer, subject):
    return f'local:{issuer}:{subject}'


def trip_resolver(database, *, provision=False):
    """TRIP boundary resolver: the principal's own connection and derived Trip scope.

    provision registers the Trip scope first (existing host provisioning only;
    no formal record or Proposal is created).
    """
    def resolve(principal):
        owner = scope_for(principal.issuer, principal.subject)
        scope = trip_scope_for(owner)
        if provision:
            with database.connect(owner) as conn:
                conn.execute('INSERT INTO cj_trip_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
        return lambda: database.connect(owner), scope
    return resolve


def needs_lease_resolver(database):
    """NEEDS revision lease resolver: connection, owner scope and derived NEEDS scope."""
    def resolve(principal):
        owner = scope_for(principal.issuer, principal.subject)
        return lambda: database.connect(owner), owner, needs_scope_for(owner)
    return resolve


def _require_unbound(cursor):
    """Reject any M1 authority GUC; never overwrite retained session authority."""
    cursor.execute("SELECT current_setting('cj.message_scope',true), current_setting('cj.trip_scope',true), "
                   "current_setting('cj.needs_scope',true), current_setting('cj.usage_scope',true), "
                   "current_setting('cj.message_context_abi',true), "
                   "current_setting('cj.needs_runtime_abi',true), current_setting('cj.message_trip_abi',true), current_setting('cj.message_edit_abi',true), current_setting('cj.message_edit_result_abi',true)")
    if any(value not in (None, '') for value in cursor.fetchone()):
        raise CompositionUnavailable('database scope already present')


def _require_runtime_role(executor):
    role = executor.execute("SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication,"
                            "EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid),"
                            "EXISTS(SELECT 1 FROM pg_class WHERE relowner=r.oid) "
                            "FROM pg_roles r WHERE rolname=current_user").fetchone()
    if role != (False, False, False, False, False, False, False):
        raise CompositionUnavailable('unsafe local runtime database role')


class _ScopedConnection:
    """IDLE DB-API connection with an explicit transaction-entry binding hook.

    Domain repositories call bind_scope after setting transaction isolation and
    before reading data. Direct host `with` consumers use the same hook here.
    Plain execute/cursor calls never silently rebind after commit or rollback.
    """
    def __init__(self, connection, scope, *, needs_scope=None, usage_scope=None,edit_results=False,before_scope=None):
        self._connection, self._scope = connection, scope
        self._needs_scope, self._usage_scope = needs_scope, usage_scope
        self._edit_results=edit_results
        self._before_scope=before_scope

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def bind_scope(self, cursor):
        try:
            if self._connection.info.transaction_status != TransactionStatus.INTRANS:
                raise CompositionUnavailable('active transaction required for scope binding')
            _require_unbound(cursor)
            if self._before_scope is not None:self._before_scope(cursor)
            from cj_message.trip_context import ABI
            from cj_message.edit_protocol import EDIT_ABI
            settings = [
                ('cj.message_scope', self._scope),
                ('cj.trip_scope', trip_scope_for(self._scope)),
                ('cj.message_context_abi', TRAVEL_ABI),
                ('cj.message_trip_abi', ABI),
                ('cj.message_edit_abi', EDIT_ABI),
            ]
            if self._edit_results:
                from cj_message.edit_result_protocol import CONFIGURATION_ABI
                settings.append(('cj.message_edit_result_abi', CONFIGURATION_ABI))
            if self._needs_scope is not None:
                settings.append(('cj.needs_scope', self._needs_scope))
                if self._usage_scope is not None:
                    settings.append(('cj.usage_scope', self._usage_scope))
            cursor.execute('SELECT ' + ', '.join('set_config(%s,%s,true)' for _ in settings),
                           tuple(value for setting in settings for value in setting))
        except BaseException:
            self._connection.close()
            raise

    def __enter__(self):
        self._connection.__enter__()
        try:
            with self._connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
                self.bind_scope(cursor)
        except BaseException:
            self._connection.close()
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        return self._connection.__exit__(exc_type, exc, traceback)


@dataclass(frozen=True,eq=False)
class LocalConnection(Mapping):
    """Validated immutable local connection options; not a libpq DSN."""
    entries:tuple

    def __post_init__(self):
        config=dict(self.entries)
        allowed={'host','port','user','dbname','passfile','password','connect_timeout','options','application_name'}
        if (os.environ.get('CJ_ENV')!='local' or len(config)!=len(self.entries) or set(config)-allowed
                or type(config.get('host')) is not str or not config['host'].startswith('/')
                or ',' in config['host'] or any(k.startswith(('PG','LIBPQ')) for k in os.environ)
                or any(type(v) not in (str,int) or type(v) is str and '\0' in v for v in config.values())
                or 'dbname' in config and (type(config['dbname']) is not str
                    or re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,62}',config['dbname']) is None)):
            raise CompositionUnavailable('explicit local Unix-socket database and plain database name required')
        port=config.get('port',5432)
        if type(port) not in (str,int) or not str(port).isascii() or not str(port).isdigit() or not 1<=int(port)<=65535:
            raise CompositionUnavailable('one explicit local database port required')

    def __getitem__(self,key):
        for name,value in self.entries:
            if name==key:return value
        raise KeyError(key)

    def __iter__(self):return (name for name,_ in self.entries)
    def __len__(self):return len(self.entries)


def local_connection(config):
    if type(config) is LocalConnection:return config
    if type(config) is not dict:raise CompositionUnavailable('explicit local connection object required')
    return LocalConnection(tuple(config.items()))


def local_conninfo(conninfo_path):
    config=json.loads(Path(conninfo_path).read_text(),object_pairs_hook=reject_duplicates(
        CompositionUnavailable,'duplicate local connection option'))
    return local_connection(config)


class LocalDatabase:
    def __init__(self, conninfo_path, *, run_context=None, travel_context=False, needs_context=False, trip_context=False,edit_configuration=None,account_roster=False):
        config = local_conninfo(conninfo_path)
        self._configure(run_context=run_context,travel_context=travel_context,needs_context=needs_context,
                        trip_context=trip_context,edit_configuration=edit_configuration,account_roster=account_roster)
        # The initialization identity is never used for application/worker SQL.
        self._empty_passfile = tempfile.NamedTemporaryFile(prefix='cj-m1-runtime-', suffix='.pgpass')
        self.conninfo = dict(config, user='cj_m1_runtime', passfile=self._empty_passfile.name)
        self.conninfo.pop('password', None)

    def _configure(self,*,run_context,travel_context,needs_context,trip_context,edit_configuration,account_roster=False):
        if type(account_roster) is not bool:
            raise CompositionUnavailable('explicit account roster flag required')
        self.account_roster=account_roster
        self.edit_configuration=edit_configuration
        if edit_configuration is not None:
            from cj_message.edit_reference import configured
            configured(edit_configuration)
        if edit_configuration is not None and (not travel_context or run_context is None or run_context.version!='CJ-LOCAL-RUN@2'):
            raise CompositionUnavailable('edit consumer requires explicit registered M2/travel host')
        self.run_context = run_context
        if type(travel_context) is not bool:
            raise CompositionUnavailable('explicit travel capability required')
        if type(trip_context) is not bool or trip_context and not travel_context:
            raise CompositionUnavailable('formal Trip requires explicit travel-compatible configuration')
        self.trip_context=trip_context
        self.travel_context=travel_context
        if type(needs_context) is not bool:
            raise CompositionUnavailable('explicit NEEDS capability required')
        self.needs_context=needs_context

    def _before_scope(self,cursor):
        pass

    def _open_runtime_connection(self):
        # P-3 follow-up (#2643): the noting cursor marks a worker RUN that read Trip/draft/NEEDS rows (lio_context_given).
        from cj_message.lio_context_given import instrument
        return instrument(psycopg.connect(**self.conninfo,autocommit=True))

    def _open_dedicated_runtime_connection(self):
        return self._open_runtime_connection()

    @property
    def edit_results(self):
        # C's actual factory creates its publisher with this database, then
        # installs the explicit configuration on that same database identity.
        from cj_message.edit_result_protocol import EditResultConfiguration
        return type(self.edit_configuration) is EditResultConfiguration

    def __del__(self):
        passfile = getattr(self, '_empty_passfile', None)
        if passfile is not None:
            passfile.close()

    def connect(self, scope, *, usage_profile=None, dedicated=False):
        if type(scope) is not str or not scope.startswith('local:' + ISSUER + ':') or not scope.removeprefix('local:' + ISSUER + ':'):
            raise CompositionUnavailable('verified local scope required')
        conn = self._open_dedicated_runtime_connection() if dedicated else self._open_runtime_connection()
        try:
            if conn.closed or conn.info.transaction_status != TransactionStatus.IDLE or conn.autocommit is not True:
                raise CompositionUnavailable('fresh idle runtime connection required')
            with conn.cursor() as cursor:
                _require_unbound(cursor)
            _require_runtime_role(conn)
            # No scope is installed at checkout. Repositories still receive IDLE;
            # their transaction entry installs LOCAL authority which PostgreSQL
            # removes on commit/rollback even when a physical connection survives.
            conn.autocommit = False
            if self.run_context is None:
                if usage_profile is not None: raise CompositionUnavailable('run context unavailable')
                return _ScopedConnection(conn,scope,needs_scope=needs_scope_for(scope) if self.needs_context else None,edit_results=self.edit_results,before_scope=self._before_scope)
            profile=self.run_context.current if usage_profile is None else usage_profile
            if profile not in self.run_context.profiles:
                raise CompositionUnavailable('unregistered original period')
            return _ScopedConnection(conn,scope,needs_scope=needs_scope_for(scope),
                                     usage_scope=ledger_scope_for(scope,profile.meter),edit_results=self.edit_results,before_scope=self._before_scope)
        except BaseException:
            conn.close()
            raise

    def require_budget_account(self, scope, *, profile=None):
        if self.run_context is None: return
        profile=self.run_context.current if profile is None else profile
        with self.connect(scope,usage_profile=profile) as conn:
            if self.account_roster:
                return self._ensure_dynamic_budget_account(conn, scope, profile)
            return self._check_budget_account(conn, scope, profile)

    def _check_budget_account(self, executor, scope, profile):
        account = ledger_scope_for(scope, profile.meter)
        row = executor.execute('SELECT format_version,ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                               (account,)).fetchone()
        if row is None:
            raise CompositionUnavailable('original budget account unavailable or changed')
        if decode_stored(row[0],row[1]).config != profile.meter:
            raise CompositionUnavailable('original budget account unavailable or changed')
        return row[0]

    def _ensure_dynamic_budget_account(self, executor, scope, profile):
        account = ledger_scope_for(scope, profile.meter)
        row = executor.execute('SELECT format_version,ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',
                               (account,)).fetchone()
        if row is not None:
            if decode_stored(row[0], row[1]).config != profile.meter:
                raise CompositionUnavailable('original budget account unavailable or changed')
            return row[0]
        dynamic = executor.execute(
            "SELECT 1 FROM public.cj_account WHERE scope=%s AND source='dynamic' AND state='active' "
            "AND (expires_at IS NULL OR expires_at>clock_timestamp())",
            (scope,),
        ).fetchone()
        if dynamic is None:
            raise CompositionUnavailable('original budget account unavailable or changed')
        meter = profile.meter
        native4 = self.run_context.version == 'CJ-LOCAL-RUN@2'
        executor.execute(
            'SELECT public.cj_account_provision_ledger(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (scope, account, meter.period_start, meter.period_end, meter.budget,
             meter.max_steps, meter.max_tools, meter.max_output, meter.max_seconds, native4),
        )
        return self._check_budget_account(executor, scope, profile)

    def provision(self, scope):
        """Trusted, idempotent scope provisioning for the local host only."""
        with self.connect(scope) as conn:
            self._provision_scope(conn, scope)

    def _provision_scope(self, executor, scope):
        executor.execute('INSERT INTO cj_message_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING', (scope,))
        executor.execute('SELECT scope FROM cj_message_scope WHERE scope=%s FOR UPDATE', (scope,))
        if self.run_context is None and executor.execute('SELECT 1 FROM cj_local_run_protection WHERE scope=%s', (scope,)).fetchone():
            # Keep the original history read path available without enabling runtime state.
            return
        executor.execute("INSERT INTO cj_run_scope(scope, epoch, active) VALUES (%s, '1', true) ON CONFLICT DO NOTHING", (scope,))
        executor.execute('INSERT INTO cj_trip_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING', (trip_scope_for(scope),))

    @contextmanager
    def scoped_cursor(self, scope, *, connection=None):
        if connection is None:
            with self.connect(scope) as owned, owned.cursor() as cursor:
                yield cursor
            return
        if (connection._scope != scope or connection.closed
                or connection.info.transaction_status != TransactionStatus.IDLE):
            raise CompositionUnavailable('idle connection for the original scope required')
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            connection.bind_scope(cursor)
            self._check_execution_connection(cursor)
            yield cursor

    def prepare_legacy_message_scope(self, connection, scope):
        # Preserve the budget read commit before provisioning and the separate MESSAGE writer.
        with self.scoped_cursor(scope, connection=connection) as cursor:
            if self.account_roster:
                self._ensure_dynamic_budget_account(cursor, scope, self.run_context.current)
            else:
                self._check_budget_account(cursor, scope, self.run_context.current)
        with self.scoped_cursor(scope, connection=connection) as cursor:
            self._provision_scope(cursor, scope)

    def message_repository(self, scope):
        return MessageRepository(lambda: self.connect(scope), scope, bind_needs=self.run_context is not None,
                                 local_run_mode=self.run_context is not None,
                                 registered_usage=self.run_context is not None and self.run_context.version=='CJ-LOCAL-RUN@2',
                                 travel_mode=self.travel_context,travel_metadata=True,trip_mode=self.trip_context or self.edit_configuration is not None,trip_metadata=True,edit_mode=self.edit_configuration is not None,edit_metadata=True)

    def edit_profile(self,scope):
        from cj_message.edit_reference import profile
        with self.connect(scope) as conn:
            with conn.cursor() as cur:return profile(cur,scope)

    def trip_profile(self,scope):
        from cj_message.trip_reference import profile
        with self.connect(scope) as conn:
            with conn.cursor() as cursor:
                return profile(cursor,scope)

    def travel_profile(self,scope):
        from cj_message.travel_reference import profile
        with self.connect(scope) as conn:
            with conn.cursor() as cursor:
                return profile(cursor,scope)

    def require_execution(self, scope, binding=None, *, connection=None):
        with self.execution_transaction(scope, binding, connection=connection):
            pass

    @contextmanager
    def execution_transaction(self, scope, binding=None, *, connection=None):
        """Hold the original MESSAGE lock while its caller checks execution authority."""
        if connection is not None and (connection._scope != scope or connection.closed
                or connection.info.transaction_status != TransactionStatus.IDLE):
            raise CompositionUnavailable('idle execution connection for the original scope required')
        with self.message_repository(scope).transaction(borrowed_connection=connection) as tx:
            if connection is not None:
                self._check_execution_connection(tx.cur)
            tx.lock_scope()
            tx.local_execution(None if binding is None else binding.message_id,
                               None if binding is None else binding.run_id)
            from cj_message.travel_reference import profile
            if profile(tx.cur,scope) and (not self.travel_context or self.run_context is None
                    or self.run_context.version!='CJ-LOCAL-RUN@2'):
                raise CompositionUnavailable('travel execution requires explicit compatible M2 configuration')
            from cj_message.trip_reference import profile as trip_profile
            from cj_message.edit_reference import profile as edit_profile
            if edit_profile(tx.cur,scope) and self.edit_configuration is None:
                raise CompositionUnavailable('explicit edit configuration required')
            if trip_profile(tx.cur,scope) and not self.trip_context and self.edit_configuration is None:
                raise CompositionUnavailable('formal Trip execution requires explicit compatible configuration')
            yield tx

    def _check_execution_connection(self, cursor):
        _require_runtime_role(cursor)

    def trip_repository(self, scope):
        return TripRepository(lambda: self.connect(scope), trip_scope_for(scope), confirm=local_confirmation)

    def run_repository(self, scope, *, usage_profile=None, connect_worker=None):
        connect = (lambda: self.connect(scope)) if usage_profile is None else (lambda: self.connect(scope,usage_profile=usage_profile))
        return RunRepository(connect, scope, expires_at=datetime.now(timezone.utc) + RUN_RETENTION,
                             statement_timeout_ms=10000, lock_timeout_ms=5000,
                             connect_worker=connect_worker)

    @contextmanager
    def lease_run_transactions(self, repository):
        connection = repository.connect()

        def transaction():
            if connection.closed:
                # An independent check or recovery can still use the normal path.
                # The failed transaction itself is never rerun here.
                return repository.transaction()
            if connection.info.transaction_status != TransactionStatus.IDLE:
                raise CompositionUnavailable('idle original RUN connection required')
            return repository.transaction(borrowed_connection=connection,
                                          validate_connection=self._check_execution_connection)

        try:
            yield transaction
        finally:
            connection.close()


def local_confirmation(scope, action, proposal):
    """Local only: the authenticated owner's explicit accept/reject action is the confirmation.

    The candidate hash, expiry and expected version are still checked by TRIP. A
    server-issued confirmation reference shown in the UI is a P2c item.
    """
    return True


class InvitedSubjects:
    """Server-owned invite list (auth_dir/invited.json); token claims never grant access.

    When selected_subjects is supplied and roster_fallback is False, selected_subjects is a strict ceiling
    (even when roster_database is set). When roster_fallback is True and roster_database is set, invited.json
    entries remain bounded by selected_subjects while active public.cj_account rows are admitted too.
    When selected_subjects is None and roster_database is set, active public.cj_account rows are admitted too.
    """

    def __init__(self, path, selected_subjects=None, *, roster_database=None, roster_fallback=False):
        if type(roster_fallback) is not bool:
            raise ValueError('explicit roster fallback flag required')
        self.path = Path(path)
        self.selected_subjects = selected_subjects
        self.roster_database = roster_database
        self.roster_fallback = roster_fallback

    def _roster_active(self, principal):
        if self.roster_database is None:
            return Fact.NO
        scope = scope_for(principal.issuer, principal.subject)
        try:
            with self.roster_database.connect(scope) as conn:
                row = conn.execute(
                    "SELECT 1 FROM public.cj_account WHERE scope=%s AND state='active' "
                    "AND (expires_at IS NULL OR expires_at>clock_timestamp())",
                    (scope,),
                ).fetchone()
        except Exception as exc:
            _LOGGER.warning('ACCOUNT_ROSTER_LOOKUP_FAILED error_type=%s', type(exc).__name__)
            return Fact.UNKNOWN
        return Fact.YES if row is not None else Fact.NO

    def evaluate(self, principal):
        if self.selected_subjects is not None and principal.subject not in self.selected_subjects:
            if self.roster_fallback and self.roster_database is not None:
                return CJAccessFacts(principal, Fact.YES, Fact.YES, self._roster_active(principal))
            return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.NO)
        if principal.subject in json.loads(self.path.read_text()):
            return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.YES)
        return CJAccessFacts(principal, Fact.YES, Fact.YES, self._roster_active(principal))


def trip_configuration(value):
    if value not in (None,'message-trip.1'):
        raise CompositionUnavailable('unknown formal Trip consumer configuration')
    return value is not None


def v4_turns_enabled(environ=None):
    """'on' mounts PgV4TurnStore + V4ExecutionBridge on /v2/turns; absent or 'off' keeps 503 fail-closed."""
    env = os.environ if environ is None else environ
    value = env.get('CJ_V4_TURNS_ENABLED', 'off')
    if value not in ('off', 'on'):
        raise CompositionUnavailable('explicit CJ_V4_TURNS_ENABLED off or on required')
    return value == 'on'


def create_local_app(*, conninfo_path, auth_dir, confirmation_signer=None, history_configuration=None,
                     memory_configuration=None, run_context=None, travel_context=False, needs_profile=None, trip_context=False,edit_configuration=None,
                     cleanup_configuration=None,formal_memory_configuration=None,database=None,account_admission=False,message_subjects=None,
                     existing_display_reads=False,cleanup_subjects=None,demo_dialogue_subjects=None,
                     lio_dialogue_subjects=None,lio_memory_factory=None,lio_calendar_subjects=None,
                     lio_exploration_subjects=None,lio_profile_epoch_reader=None,lio_rich_undo_sources=None,
                     apple_revocation=None,public_launch_guard=None,account_roster=False,
                     v4_turns_engine=None,v4_turns_execution_bridge=None,v4_turns_plan_request_factory=None,
                     v4_turns_mac_key=None,v4_turns_require_restore_pin=True,
                     voice_wallet_services=None,call_lio_service=None,commerce_services=None):
    if os.environ.get('CJ_ENV') != 'local':
        raise CompositionUnavailable('CJ_ENV must explicitly be local')
    if type(account_roster) is not bool:
        raise CompositionUnavailable('explicit account roster flag required')
    if lio_rich_undo_sources is not None and (not lio_exploration_subjects or confirmation_signer is None):
        raise CompositionUnavailable('native4 undo requires explicit subjects and the original Trip signer')
    auth_dir = Path(auth_dir)
    if needs_profile not in (None,'manual-v1'):
        raise CompositionUnavailable('unknown local NEEDS profile')
    if message_subjects is not None and (type(message_subjects) is not frozenset
            or any(type(s) is not str or not s for s in message_subjects)):
        raise CompositionUnavailable('explicit MESSAGE subject selection required')
    if database is None:
        database = LocalDatabase(conninfo_path,run_context=run_context,travel_context=travel_context,
                                 needs_context=needs_profile is not None,trip_context=trip_context,
                                 edit_configuration=edit_configuration,account_roster=account_roster)
    else:
        from .supabase_test_database import SupabaseTestDatabase
        if type(database) not in (LocalDatabase,SupabaseTestDatabase):
            raise CompositionUnavailable('explicit supported host database required')
        if type(database) is SupabaseTestDatabase and cleanup_configuration is not None:
            from .supabase_cleanup import SupabaseCleanupConfiguration
            if type(cleanup_configuration) is not SupabaseCleanupConfiguration:
                raise CompositionUnavailable('local cleanup identity is not approved for the cloud profile')
    keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth_dir / 'public.pem').read_bytes())})
    config = JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0)
    roster_db = database if account_roster else None
    access=base_access=InvitedSubjects(auth_dir/'invited.json', roster_database=roster_db)
    if account_admission:
        from .local_account_admission_v2 import retired_for
        from cj_auth.account_revocation import AccountRevocationAccess
        access=AccountRevocationAccess(base_access,retired_for(database))
    formal_producer=None
    if formal_memory_configuration is not None:
        if memory_configuration is not None:raise CompositionUnavailable('select one explicit Memory producer configuration')
        from .local_formal_memory import producer_factory
        from .local_account_admission_v2 import retired_for
        from cj_auth.account_revocation import AccountRevocationAccess
        formal_producer=producer_factory(database,formal_memory_configuration)
        access=AccountRevocationAccess(base_access,retired_for(database))
    cleanup_runtime=None
    if cleanup_configuration is not None:
        from .local_cleanup import Runtime,Configuration
        from cj_auth.account_revocation import AccountRevocationAccess
        from .supabase_cleanup import SupabaseCleanupConfiguration,SupabaseCleanupRuntime
        from .supabase_test_database import SupabaseTestDatabase
        if type(cleanup_configuration) is Configuration and type(database) is LocalDatabase:
            cleanup_runtime=Runtime(database,cleanup_configuration,scope_for)
        elif type(cleanup_configuration) is SupabaseCleanupConfiguration and type(database) is SupabaseTestDatabase:
            cleanup_runtime=SupabaseCleanupRuntime(database,cleanup_configuration,scope_for)
        else:raise CompositionUnavailable('matching explicit cleanup host configuration required')
        if not account_admission:
            access=AccountRevocationAccess(base_access,cleanup_runtime.retired)

    from .local_account_admission_v2 import request_scope_connection

    def message_repository(principal, *, provision=True):
        if message_subjects is not None and principal.subject not in message_subjects:
            if not (account_roster and base_access._roster_active(principal) is Fact.YES):
                raise CompositionUnavailable('MESSAGE consumer unavailable for this API-only subject')
        scope = scope_for(principal.issuer, principal.subject)
        connection = (request_scope_connection(database, scope, purpose='legacy_message_preflight')
                      if provision and database.run_context is not None else None)
        if connection is not None:
            database.prepare_legacy_message_scope(connection, scope)
        else:
            database.require_budget_account(scope)
            if provision:
                database.provision(scope)
        return database.message_repository(scope)

    def display_message_repository(principal):
        repository = message_repository(principal, provision=False)
        connection = request_scope_connection(database, repository.scope, purpose='sse_snapshot')
        if connection is None:
            return repository
        return SimpleNamespace(
            scope=repository.scope,
            transaction=partial(repository.transaction, borrowed_connection=connection,
                                validate_connection=database._check_execution_connection),
        )

    display_boundary = None
    if existing_display_reads:
        if not account_admission or (cleanup_runtime is not None and cleanup_subjects is None and not account_roster):
            raise CompositionUnavailable('existing display reads require runtime retirement checks')
        from cj_auth.admission import AdmissionChecker
        from cj_auth.jwt_adapter import PyJWTVerifier
        from cj_message.auth_boundary import Boundary
        from .local_account_admission_v2 import retired_in_transaction

        verifier = PyJWTVerifier(config, keys)

        def display_checker(tx, scope):
            return AdmissionChecker(verifier, AccountRevocationAccess(base_access, retired_in_transaction(tx.cur, scope)))

        display_boundary = Boundary(AdmissionChecker(verifier, access), display_message_repository, None,
                                    checker_in_transaction=display_checker)

    def travel_repository(principal):
        # Identity exists before any chat/Trip/NEEDS or metered account. Provision
        # only its canonical MESSAGE owner namespace, never those business rows.
        from cj_message.travel import ABI
        scope = scope_for(principal.issuer, principal.subject)
        with database.connect(scope) as conn:
            conn.execute("SELECT set_config('cj.message_context_abi',%s,true)", (ABI,))
            conn.execute('INSERT INTO cj_message_scope(scope) VALUES(%s) ON CONFLICT DO NOTHING', (scope,))
        return MessageRepository(lambda: database.connect(scope), scope)

    def run_repository(principal, scope):
        if scope != scope_for(principal.issuer, principal.subject):
            raise CompositionUnavailable('scope mismatch')
        repository = database.run_repository(scope)
        connection = request_scope_connection(database, scope, purpose='sse_snapshot')
        if connection is None:
            return repository
        return SimpleNamespace(
            scope=scope,
            recover=partial(repository.recover, borrowed_connection=connection,
                            validate_connection=database._check_execution_connection),
            recover_many=partial(repository.recover_many, borrowed_connection=connection,
                                 validate_connection=database._check_execution_connection),
        )

    def feedback_resolver(principal):
        scope=scope_for(principal.issuer,principal.subject)
        return lambda:database.connect(scope),scope

    def trip(principal):
        scope = scope_for(principal.issuer, principal.subject)
        database.provision(scope)
        return lambda: database.connect(scope), trip_scope_for(scope)

    memory_wire, resolve_memory, memory_source_policy = None, None, None
    if memory_configuration is not None:
        from cj_memory.local import LocalMemoryConfiguration
        from cj_memory.domain import Service as MemoryService
        from cj_memory.postgres import Repository as MemoryRepository
        from .memory_boundary import MemoryBinding, MemorySourceRejected, MemoryWireConfiguration
        if type(memory_configuration) is not LocalMemoryConfiguration:
            raise CompositionUnavailable('explicit local memory policy required')
        memory_wire = MemoryWireConfiguration(32768, 50, 1_000_000)

        def resolve_memory(principal):
            profile = memory_configuration.profiles.get(principal.subject)
            if profile is None:
                raise MemorySourceRejected()
            scope = scope_for(principal.issuer, principal.subject)
            with database.connect(scope) as conn:
                # Existing scope reads never reinsert/update a row locked by the
                # current save's epoch update during fresh AUTH guard stages.
                exists = conn.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s', (scope,)).fetchone()
                if exists is None:
                    conn.execute('INSERT INTO cj_memory_scope(scope) VALUES (%s) ON CONFLICT DO NOTHING', (scope,))
            repository = MemoryRepository(lambda: database.connect(scope), scope,
                                           transaction_binder=lambda conn, cursor: conn.bind_scope(cursor))
            return MemoryBinding(scope, MemoryService(repository, manual_policy=profile.manual_policy()))

        def memory_source_policy(principal, scope, kind, command, argument, stage):
            profile = memory_configuration.profiles.get(principal.subject)
            if profile is None or scope != scope_for(principal.issuer, principal.subject):
                return False
            if command is not None:
                # Historical byte-identical replay is a read of the original
                # result, not renewed collection/source authority. An in-flight
                # new ledger row is invisible to this independent guard read.
                with database.connect(scope) as conn:
                    old = conn.execute('SELECT original_input FROM cj_memory_operation WHERE scope=%s AND operation_id=%s',
                                       (scope, command.operation_id)).fetchone()
                if old is not None and bytes(old[0]) == argument:
                    return True
                if profile.expires_at <= datetime.now(timezone.utc):
                    return False
            if command is not None and command.extent == 'current':
                # Local current-context references are explicitly selected owned
                # MESSAGE conversations, never arbitrary caller ownership claims.
                with database.connect(scope) as conn:
                    row = conn.execute('SELECT active FROM cj_message_chat WHERE scope=%s AND conversation_id=%s',
                                       (scope, command.context_id)).fetchone()
                return row is not None and row[0] is True
            return True

    needs_wire=needs_resolve=needs_factory=None
    if needs_profile is not None:
        from .needs_composition import NeedsWireConfiguration
        from cj_needs.runtime import RuntimeRepository
        needs_wire=NeedsWireConfiguration(131072,524288)
        needs_factory=RuntimeRepository
        def needs_resolve(principal):
            scope=scope_for(principal.issuer,principal.subject)
            return lambda:database.connect(scope),needs_scope_for(scope)

    if v4_turns_engine is None and v4_turns_mac_key is not None:
        if type(v4_turns_mac_key) is not bytes or len(v4_turns_mac_key) < 32:
            raise CompositionUnavailable('explicit 32-byte v4_turns_mac_key required')
        if type(v4_turns_require_restore_pin) is not bool:
            raise CompositionUnavailable('explicit boolean v4_turns_require_restore_pin required')
        from .lio_v4.execution_bridge import V4ExecutionBridge
        from .lio_v4.pg_store import PgV4TurnStore
        if v4_turns_execution_bridge is None:
            v4_turns_execution_bridge = V4ExecutionBridge()
        if v4_turns_plan_request_factory is None:
            v4_turns_plan_request_factory = v4_turns_execution_bridge.build_plan_request_from_turn
        v4_turns_engine = PgV4TurnStore(
            database=database,
            mac_key=v4_turns_mac_key,
            require_restore_pin=v4_turns_require_restore_pin,
            execution_bridge=v4_turns_execution_bridge,
        )

    from .feedback_composition import FeedbackWireConfiguration
    from cj_feedback.lifecycle import bind_runtime as bind_feedback,check_current as feedback_current
    app=create_composed_app(
        environment='local', jwt_configuration=config, verification_keys=keys,
        memory_configuration=memory_wire, resolve_memory_binding=resolve_memory,
        memory_source_policy=memory_source_policy,
        needs_configuration=needs_wire,resolve_needs=needs_resolve,needs_repository_factory=needs_factory,
        feedback_configuration=FeedbackWireConfiguration(16384,65536),resolve_feedback=feedback_resolver,
        resolve_feedback_run=run_repository,feedback_scope_binder=bind_feedback,feedback_scope_current=feedback_current,
        access_provider=access,
        formal_memory_producer=formal_producer,
        resolve_repository=message_repository, new_run_id=lambda: str(uuid.uuid4()),
        resolve_travel_repository=travel_repository,
        max_body_bytes=16384, history_configuration=history_configuration,
        run_display_configuration=RunDisplayWireConfiguration(max_message_id_bytes=256, max_text_bytes=200000,
                                                              max_response_bytes=400000),
        resolve_run_display=run_repository, run_display_message_boundary=display_boundary,
        run_events_configuration=RunEventsConfiguration(poll_interval_seconds=0.2, max_stream_seconds=120),
        trip_configuration=TripWireConfiguration(max_action_bytes=4096, max_page_limit=50,
                                                 max_private_response_bytes=1_000_000),
        resolve_trip=trip, trip_confirmation_validator=local_confirmation if confirmation_signer is None else None,
        trip_confirmation_signer=confirmation_signer,
        v4_turns_engine=v4_turns_engine,
        v4_turns_execution_bridge=v4_turns_execution_bridge,
        v4_turns_plan_request_factory=v4_turns_plan_request_factory,
        voice_wallet_services=voice_wallet_services,
        call_lio_service=call_lio_service,
        commerce_services=commerce_services)
    if not account_roster:
        if lio_dialogue_subjects and (not demo_dialogue_subjects or not lio_dialogue_subjects <= demo_dialogue_subjects):
            raise CompositionUnavailable('Lio subjects must belong to the admitted Demo scope')
        if lio_calendar_subjects and (type(lio_calendar_subjects) is not frozenset
                or not lio_dialogue_subjects or not lio_calendar_subjects <= lio_dialogue_subjects):
            raise CompositionUnavailable('calendar subjects require an explicit admitted Lio consumer')
        if lio_exploration_subjects and (type(lio_exploration_subjects) is not frozenset
                or not lio_calendar_subjects or not lio_exploration_subjects<=lio_calendar_subjects):
            raise CompositionUnavailable('exploration subjects require an explicit calendar/Lio consumer')
    if demo_dialogue_subjects or account_roster:
        if not account_admission or not database.travel_context or database.run_context is None:
            raise CompositionUnavailable('Demo dialogue requires original Travel and account admission')
        from cj_auth.admission import AdmissionChecker
        from cj_auth.jwt_adapter import PyJWTVerifier
        from cj_message.auth_boundary import Boundary
        from .demo_dialogue_routes import register_demo_dialogue_routes
        from .lio_dialogue_routes import register_lio_dialogue_routes
        from .lio_trip_cards import LioTripCards
        from .local_account_admission_v2 import retired_for, retired_in_transaction

        verifier = PyJWTVerifier(config, keys)

        def dialogue_repository(principal):
            return database.message_repository(scope_for(principal.issuer, principal.subject))

        def dialogue_binding(subjects):
            invited = InvitedSubjects(auth_dir/'invited.json', subjects, roster_database=roster_db,
                                      roster_fallback=account_roster)
            checker = AdmissionChecker(verifier, AccountRevocationAccess(invited, retired_for(database)))

            def current_checker(tx, scope):
                return AdmissionChecker(verifier, AccountRevocationAccess(invited, retired_in_transaction(tx.cur, scope)))

            return Boundary(checker, dialogue_repository, lambda: str(uuid.uuid4()),
                            checker_in_transaction=current_checker), checker

        dialogue_boundary, _ = dialogue_binding(demo_dialogue_subjects)
        register_demo_dialogue_routes(app, dialogue_boundary)
        if lio_dialogue_subjects or account_roster:
            lio_boundary, lio_checker = dialogue_binding(lio_dialogue_subjects)
            memory_cards = lio_memory_factory(lio_boundary) if lio_memory_factory is not None else None
            if memory_cards is not None:
                # #1970: the account's memory consent record, read only while CJ_LIO_MEMORY_CONSENT_REQUIRED is on.
                from .lio_memory_consent import ConsentStore
                consent_store = ConsentStore(database)
                memory_cards.consent = consent_store
            calendar_boundary, calendar_checker = (dialogue_binding(lio_calendar_subjects)
                if lio_calendar_subjects or account_roster else (None,None))
            register_lio_dialogue_routes(app, lio_boundary, database.run_repository,
                                         LioTripCards(database, lio_checker), prepare_scope=database._provision_scope,
                                         memory_cards=memory_cards,calendar_boundary=calendar_boundary,
                                         calendar_cards=(LioTripCards(database,calendar_checker,calendar=True)
                                             if lio_calendar_subjects or account_roster else None),
                                         # #2657 batch 1: automatic save is abandoned, so the timeline reads no
                                         # `rich.trip_receipt` (what CJ_LIO_TRIP_AUTOSAVE off gave).
                                         trip_receipt_reader=None)
            if lio_exploration_subjects or (account_roster and lio_profile_epoch_reader is not None):
                if lio_profile_epoch_reader is None:
                    raise CompositionUnavailable('native4 requires the current Memory epoch reader')
                from .lio_exploration_routes import register_lio_exploration_routes
                from .lio_profile_cards import LioProfileCards
                exploration_boundary,exploration_checker=dialogue_binding(lio_exploration_subjects)
                register_lio_exploration_routes(app,exploration_boundary,database.run_repository,
                    LioTripCards(database,exploration_checker,calendar=True,rich=True),LioProfileCards(lio_profile_epoch_reader),
                    prepare_scope=database._provision_scope,memory_cards=memory_cards)
                if lio_rich_undo_sources is not None:
                    from .lio_rich_undo_routes import register_lio_rich_undo_routes
                    from .lio_trip_routes import LioTripBoundary
                    register_lio_rich_undo_routes(app,LioTripBoundary(database,exploration_checker,confirmation_signer,
                        calendar=True,rich_undo_sources=lio_rich_undo_sources))
                if confirmation_signer is not None:
                    # #2644 P4-e: the JOURNEY@1 App routes, registered only while CJ_JOURNEY is on.
                    from .journey_routes import register_journey_routes
                    register_journey_routes(app,database,exploration_checker,confirmation_signer)
            # #2790: the account's separate consent to having its chats read to improve Lio. Not tied to memory: no
            # route reads it, only the account itself and the sample export.
            from .lio_chat_review_consent import ConsentStore as ChatReviewConsentStore
            from .lio_chat_review_consent import register_lio_chat_review_consent_routes
            register_lio_chat_review_consent_routes(app, lio_boundary, ChatReviewConsentStore(database))
            # Build 101: the account's setup profile, registered only while CJ_ME_PROFILE is on.
            from .me_profile import register_me_profile_routes
            register_me_profile_routes(app, lio_boundary, database)
            # #3378: the preset avatar, registered only while CJ_ME_AVATAR is on.
            from .me_profile import register_me_avatar_routes
            register_me_avatar_routes(app, lio_boundary, database)
            if memory_cards is not None:
                from .lio_memory_consent import register_lio_memory_consent_routes
                from .lio_memory_routes import register_lio_memory_routes
                register_lio_memory_routes(app, memory_cards)
                register_lio_memory_consent_routes(app, lio_boundary, consent_store)
            if confirmation_signer is not None:
                from .lio_trip_routes import LioTripBoundary, register_lio_trip_routes
                register_lio_trip_routes(app, LioTripBoundary(database, lio_checker, confirmation_signer))
                if lio_calendar_subjects or account_roster:
                    from .lio_calendar_trip_routes import register_lio_calendar_trip_routes
                    from cj_trip.local_calendar_read import register_local_calendar_read_routes
                    roster_kw = {'roster_fallback': True} if account_roster else {}
                    register_lio_calendar_trip_routes(app,LioTripBoundary(database,calendar_checker,confirmation_signer,calendar=True))
                    register_local_calendar_read_routes(app,database=database,auth_dir=auth_dir,
                                                       selected_subjects=lio_calendar_subjects,**roster_kw)
                    if lio_exploration_subjects or account_roster:
                        # Native rich saves (structured.4) come only from exploration; read.2 rejects them.
                        from cj_trip.local_rich_read import register_local_rich_read_routes
                        register_local_rich_read_routes(app,database=database,auth_dir=auth_dir,
                                                       selected_subjects=lio_exploration_subjects,**roster_kw)
    if database.edit_results:
        from .run_display_composition import build_run_display_reader
        from .scoped_result_routes import register_scoped_result_routes
        reader,_=build_run_display_reader(environment='local',jwt_configuration=config,verification_keys=keys,
            access_provider=access,resolve_message_repository=message_repository,
            resolve_run=run_repository,configuration=RunDisplayWireConfiguration(256,200000,400000))
        register_scoped_result_routes(app,reader,history_configuration)
    from .account_cleanup_routes import register_account_cleanup_routes
    cleanup_access=(base_access if cleanup_subjects is None
                    else InvitedSubjects(auth_dir/'invited.json',cleanup_subjects,
                                         roster_database=roster_db,roster_fallback=account_roster))
    register_account_cleanup_routes(app,None if cleanup_runtime is None else cleanup_runtime.gateway(config,keys,cleanup_access),
                                    apple_revocation=apple_revocation)
    from .local_notice import register_public_notice_routes
    register_public_notice_routes(app)
    from cj_auth.interfaces import VerificationStatus
    from cj_auth.jwt_adapter import PyJWTVerifier
    from .public_launch_runtime import install_public_launch_guard
    guard_verifier = PyJWTVerifier(config, keys)

    def verify_guard_subject(token):
        result = guard_verifier.verify(token)
        if result.status is VerificationStatus.VALID and result.principal is not None:
            return result.principal.subject
        return None

    install_public_launch_guard(app, runtime=public_launch_guard, verify_subject=verify_guard_subject)
    return app


CONFIRMATION_KEY_FILE = 'trip-confirmation.key'


def create_local_memory_management_app(*, conninfo_path, auth_dir, memory_configuration):
    """Explicit C1 local host, separately assembled from the old closed factory."""
    from cj_memory.local import LocalMemoryConfiguration
    from cj_memory.postgres import Repository
    from cj_memory_management.guarded import GuardedService
    from .memory_boundary import MemoryBinding, MemorySourceRejected
    from .memory_management_boundary import (MemoryManagementConfiguration,
        create_local_edit_management_app)
    if os.environ.get('CJ_ENV') != 'local' or type(memory_configuration) is not LocalMemoryConfiguration:
        raise CompositionUnavailable('explicit local management collection policy required')
    database = LocalDatabase(conninfo_path)
    auth_dir = Path(auth_dir)

    def resolve(principal):
        profile = memory_configuration.profiles.get(principal.subject)
        if profile is None:
            raise MemorySourceRejected()
        scope = scope_for(principal.issuer, principal.subject)
        repository = Repository(lambda: database.connect(scope), scope,
                               transaction_binder=lambda conn, cursor: conn.bind_scope(cursor))
        return MemoryBinding(scope, GuardedService(repository, manual_policy=profile.manual_policy()))

    return create_local_edit_management_app(configuration=MemoryManagementConfiguration(32768,65536),
        environment='local', jwt_configuration=JWTConfiguration(ISSUER,AUDIENCE,'RS256',0),
        verification_keys=StaticPublicKeys({KEY_ID:VerificationKey('RS256',(auth_dir/'public.pem').read_bytes())}),
        access_provider=InvitedSubjects(auth_dir/'invited.json'), resolve_binding=resolve)


def load_confirmation_signer(auth_dir):
    """Dedicated local signing key created by scripts/dev_auth.py; never a default or generated here."""
    from cj_trip.confirmation import ConfirmationSigner
    path = Path(auth_dir) / CONFIRMATION_KEY_FILE
    try:
        mode = path.stat().st_mode & 0o777
        key = path.read_bytes()
    except OSError:
        raise CompositionUnavailable('trip confirmation key missing; run scripts/dev_auth.py confirmation-key') from None
    if mode & 0o077 or len(key) < 32:
        raise CompositionUnavailable('trip confirmation key must be private (0600) and at least 32 bytes')
    return ConfirmationSigner(key)


HISTORY_KEY_FILE = 'history-cursor.key'


def load_history_configuration(auth_dir):
    """Load the dedicated local cursor key; never create or substitute key material."""
    from .aead_cursor import AeadCursorCodec
    from .history_config import CursorPolicy, HistoryWireConfiguration
    if os.environ.get('CJ_ENV') != 'local':
        raise CompositionUnavailable('CJ_ENV must explicitly be local')
    path = Path(auth_dir) / HISTORY_KEY_FILE
    try:
        # Inspect and read the same descriptor; reject links, devices and unsafe modes.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as source:
            metadata = os.fstat(source.fileno())
            if not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != 0o600:
                raise CompositionUnavailable('history cursor key must be a regular 0600 file')
            key = source.read(33)
    except OSError:
        raise CompositionUnavailable('history cursor key unavailable; run scripts/dev_auth.py history-key') from None
    if len(key) != 32:
        raise CompositionUnavailable('history cursor key must be exactly 32 bytes')
    codec = AeadCursorCodec(keys={'local-history-v1': key}, active_key_id='local-history-v1',
                            version='local-history-v1', clock=lambda: int(time.time()),
                            max_ttl_seconds=300, max_token_bytes=2048,
                            max_plaintext_bytes=512, max_binding_bytes=2048)
    return HistoryWireConfiguration(20, 16384, 1_000_000, CursorPolicy(codec, 300, 2048))


def app_from_environment():
    """uvicorn factory: CJ_LOCAL_CONNINFO and CJ_LOCAL_AUTH_DIR point at local files.

    Always uses the signed Trip confirmation path. The permissive P2b validator remains
    reachable only through create_local_app's default for existing tests.
    """
    if os.environ.get('CJ_ENV') != 'local':
        raise CompositionUnavailable('CJ_ENV must explicitly be local')
    auth_dir = os.environ['CJ_LOCAL_AUTH_DIR']
    memory_configuration = None
    if 'CJ_LOCAL_MEMORY_POLICY' in os.environ:
        from cj_memory.local import load_local_memory_configuration, LocalMemoryConfigurationError
        try:
            memory_configuration = load_local_memory_configuration(os.environ['CJ_LOCAL_MEMORY_POLICY'])
        except LocalMemoryConfigurationError:
            raise CompositionUnavailable('local memory policy unavailable') from None
    cleanup_configuration=None
    if 'CJ_LOCAL_CLEANUP_CONFIG' in os.environ:
        from .local_cleanup import load_configuration
        cleanup_configuration=load_configuration(os.environ['CJ_LOCAL_CLEANUP_CONFIG'])
    formal_memory_configuration=None
    if 'CJ_LOCAL_FORMAL_MEMORY_RUN_POLICY' in os.environ:
        from cj_memory.formal_runtime import load_formal_runtime_configuration
        formal_memory_configuration=load_formal_runtime_configuration(os.environ['CJ_LOCAL_FORMAL_MEMORY_RUN_POLICY'])
    history_config = load_history_configuration(auth_dir)
    v4_turns_mac_key = None
    if v4_turns_enabled():
        import hashlib
        import hmac
        history_secret = history_config.cursor_policy.codec.keys['local-history-v1']
        v4_turns_mac_key = hmac.new(history_secret, b'g2c:v4-turns-request-mac:v1', hashlib.sha256).digest()
    return create_local_app(conninfo_path=os.environ['CJ_LOCAL_CONNINFO'], auth_dir=auth_dir,
                            confirmation_signer=load_confirmation_signer(auth_dir),
                            history_configuration=history_config,
                            memory_configuration=memory_configuration,
                            formal_memory_configuration=formal_memory_configuration,
                            cleanup_configuration=cleanup_configuration,
                            needs_profile=os.environ.get('CJ_LOCAL_NEEDS_PROFILE'),
                            travel_context=travel_configuration(os.environ.get('CJ_LOCAL_TRAVEL_CONTEXT')),
                            trip_context=trip_configuration(os.environ.get('CJ_LOCAL_TRIP_CONTEXT')),
                            run_context=load_run_context(os.environ['CJ_LOCAL_RUN_CONTEXT'])
                            if 'CJ_LOCAL_RUN_CONTEXT' in os.environ else None,
                            v4_turns_mac_key=v4_turns_mac_key)


def travel_configuration(value):
    if value is None:
        return False
    if value!=TRAVEL_PROFILE:
        raise CompositionUnavailable('unknown local travel capability')
    return True
