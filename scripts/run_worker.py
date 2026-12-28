"""Host worker for CJ_ENV=local: MESSAGE pending deliveries -> model -> RUN events (P2a).

  run_worker.py --conninfo-json conn.json [--once] [--real]

The formal worker requires explicit quota context. Only deterministic FakeProvider
is enabled; --real refuses before reading credentials. Interrupted work is queried
by its original identity and never automatically resent.
"""
import argparse
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager, nullcontext
import contextvars
from functools import cache
import json
import os
from pathlib import Path
import sys
import logging
import time
from uuid import uuid4

if os.environ.get('CJ_ENV') != 'local':
    raise SystemExit('CJ_ENV=local is required')

from cj_agent.draft import DraftPublisher
from cj_agent.provider import FakeProvider, ProviderFailed
from cj_agent.worker import RunWorker, original_context_valid
from cj_api.local_app import LocalDatabase, ISSUER, scope_for, travel_configuration, trip_configuration
from cj_api.composition import CompositionUnavailable
from cj_api.local_run_context import load_run_context
from cj_api.local_worker_context import LocalBudgetRouter, checker_for, checker_factory_for, needs_lease_for
from cj_auth.interfaces import AdmissionStatus
from cj_needs.revision_lease import LeaseUnavailable
from cj_memory.local_runtime import load_runtime_configuration
from cj_memory.runtime import RuntimeDenied, RuntimeUnknown
from cj_memory.typed_runtime import TypedRuntimeConfiguration
import dev_auth
import psycopg
from cj_message.domain import Service as MessageService, Unavailable as MessageUnavailable, read_active_message
from cj_message.edit_reference import profile as edit_profile
from cj_message.travel_reference import profile as travel_profile
from cj_message.trip_reference import profile as trip_profile
from cj_run.core import Service as RunService, Denied


HK_ASSEMBLY_PLAN_JSON = (
    '\nReturn one JSON object for TRIP-model-plan.1 with exactly version, title, items, proposed_subjects. '
    'The title is a nonempty plain-text JSON string of at most 120 characters, for example "已保存行程"; never an object or array. '
    'Set version to "TRIP-model-plan.1". Each item has id, text, verification, evidence, schedule, '
    'fixed, source_category, source_refs. schedule has start and end, each with date, time, timezone, '
    'utc_offset observations. Use {"state":"unknown"} for unknown observations and UTC offsets. '
    'For every original fixed_items entry keep its id (item_id), text (description), fixed (locked), '
    'date, time, timezone and order. Set verification to "pending", evidence and source_refs to [], '
    'source_category to "user_provided" for unchanged source text. New items have unknown fixed '
    'and source_category "unknown". Map exactly their IDs to explicit original participant IDs '
    'in proposed_subjects; use {} if no items are new. Do not invent source evidence or approval.'
)
HK_DEMO_CURRENT_TRIP_JSON = (
    '\nWhen current_trip is present, use its content as the existing plan. Copy every fixed item '
    'from that plan exactly, including its schedule, evidence and source fields. Keep the original '
    'item IDs and put only new item IDs in proposed_subjects.'
)


def provider(real):
    if real: raise ProviderFailed('no approved metered real provider adapter')
    return FakeProvider()


def invited_subjects(auth_dir):
    subjects = json.loads((Path(auth_dir) / 'invited.json').read_text())
    if type(subjects) is not list or any(type(s) is not str or not s.strip() for s in subjects):
        raise ValueError('explicit local invitation list required')
    return set(subjects)


def _all_subjects(auth_dir, roster_subjects=None):
    subjects = invited_subjects(auth_dir)
    if roster_subjects is not None:
        subjects = subjects | set(roster_subjects())
    return sorted(subjects)


def scopes(database, auth_dir, *, roster_subjects=None):
    # Enumerate only the operator-owned invitation source (and, when account_roster is enabled,
    # active cj_account subjects supplied by the worker's cj_signin_worker callback), never all
    # tenants via a superuser connection. Each query has its own scoped cj_m1_runtime role.
    result = []
    for subject in _all_subjects(auth_dir, roster_subjects):
        scope = scope_for(ISSUER, subject)
        with database.connect(scope) as conn:
            if conn.execute(PENDING_QUERY).fetchone():
                result.append(scope)
    return result


PENDING_QUERY = 'SELECT 1 FROM cj_message_delivery WHERE NOT acknowledged LIMIT 1'
SCAN_CONNECTIONS = 6
RECENT_SCOPES = 16
# S02 completion-driven refill bounds inside run_once() so freed worker slots immediately
# pick up newly arriving accounts without starving entrypoint's _runtime_gate or SIGHUP checks.
S02_REFILL_MIN_INTERVAL_SECONDS = 0.25
S02_MAX_REFILL_DISPATCHES = 32
S02_MAX_REFILL_SECONDS = 120.0


def _pending(database, scope):
    with database.connect(scope) as conn:
        return conn.execute(PENDING_QUERY).fetchone() is not None


class DeliveryScan:
    """Find the scopes with pending deliveries faster, for a worker woken by delivery notifications (#2486).

    `scopes` checks every invited account one after another; with a couple of hundred accounts that alone is about
    0.5 s before the first pick-up, which is most of the delay #2239's notification was meant to remove. This is
    used only with CJ_WORKER_DELIVERY_NOTIFY=1 (the entrypoint makes one only when it has a listener); without it
    the worker keeps `scopes` exactly as before.

    - Accounts are checked on up to SCAN_CONNECTIONS connections at once, taken from the worker's own bounded pool,
      so the process never holds more physical connections than its pool already allows. Without a pool (local
      runs) the check stays one account at a time.
    - After `quiet()` (the idle wait ended without a notification: the paced or 30 s fallback, a reconnect, a failed
      or stopped wait) the next pass checks one account at a time, as `scopes` does (#2239). That pass is only the
      safety net for a lost notification; on Hong Kong, quiet for more than TRUSTED_SECONDS, it runs every 2 s, and
      a new thread pool with six connections for each of them doubled the idle worker's CPU on the rig (14.19 % ->
      30.76 %; one at a time 14.27 %) without making a pick-up faster. Passes after a notification, after work or
      after a recent-accounts-first pass keep the parallel check.
    - After `woken()` (the idle wait ended on a notification), the next pass first checks only the accounts that had
      pending deliveries recently in this process. If any of them has one, that pass picks those up without checking
      everybody else, and the pass after it is a full check: a recent account whose delivery is never picked up
      (filtered out, failing, inactive conversation) must not keep everybody else waiting. While `full_next` is
      true the entrypoint does not wait for a notification (the one that woke it is used up), so that full check
      comes after the paced sleep, not after the fallback. Otherwise it falls through to the full check.
    - The first failed check cancels the ones not started yet and is raised, as the one-at-a-time loop stopped at
      the first failure; a database outage is not reported only after every account timed out.
    - What counts as recent lives only in this object (worker memory): it is not sent in any notification and not
      stored anywhere. The notification itself still carries nothing.
    The result is in the same order as `scopes` (sorted by subject)."""

    def __init__(self, width=SCAN_CONNECTIONS, keep=RECENT_SCOPES):
        self.width, self.keep = width, keep
        self._recent, self._woken, self._full_next, self._quiet = [], False, False, False

    def woken(self):
        self._woken, self._quiet = True, False

    def quiet(self):
        self._woken, self._quiet = False, True

    @property
    def full_next(self):
        return self._full_next

    def pending(self, database, auth_dir, *, roster_subjects=None):
        invited = [scope_for(ISSUER, subject) for subject in _all_subjects(auth_dir, roster_subjects)]
        pool = getattr(database, 'pool_max_size', None)
        width = 1 if pool is None or self._quiet else max(1, min(self.width, pool))
        recent_first = self._woken and not self._full_next
        self._woken = self._full_next = self._quiet = False
        if recent_first:
            recent = set(self._recent)
            found = self._check(database, [scope for scope in invited if scope in recent], width)
            if found:
                self._full_next = True
                return self._remember(found)
        return self._remember(self._check(database, invited, width))

    def _check(self, database, candidates, width):
        if width == 1 or len(candidates) < 2:
            return [scope for scope in candidates if _pending(database, scope)]
        pool = ThreadPoolExecutor(max_workers=min(width, len(candidates)), thread_name_prefix='cj-scan')
        try:
            # Each check runs in a copy of the caller's context, as worker_concurrency.run_scopes does.
            futures = [pool.submit(contextvars.copy_context().run, _pending, database, scope) for scope in candidates]
            done, _ = wait(futures, return_when=FIRST_EXCEPTION)
            for future in futures:
                if future in done and future.exception() is not None:
                    raise future.exception()
            return [scope for scope, future in zip(candidates, futures) if future.result()]
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _remember(self, found):
        self._recent = (found + [scope for scope in self._recent if scope not in found])[:self.keep]
        return found


class InvitedProvider:
    def __init__(self, model, auth_dir, subject, *, roster_active=None):
        self.model, self.auth_dir, self.subject, self.roster_active = model, auth_dir, subject, roster_active

    def stream(self, *args, **kwargs):
        # Repeat at each model outflow, including structured-draft generation.
        # A failed/unknown invitation read raises before calling the provider.
        admitted = self.subject in invited_subjects(self.auth_dir)
        if not admitted and self.roster_active is not None:
            admitted = bool(self.roster_active(self.subject))
        if not admitted:
            raise ProviderFailed('local invitation denied before dispatch')
        yield from self.model.stream(*args, **kwargs)


def require_memory_configuration(database, scope, configuration):
    with database.connect(scope) as conn:
        with conn.cursor() as cursor:
            _require_memory_configuration(cursor, scope, configuration, travel_profile(cursor, scope))


def _require_memory_configuration(cursor, scope, configuration, travel):
    if travel and configuration is not None and type(configuration) is not TypedRuntimeConfiguration:
        raise RuntimeDenied('travel execution requires explicit typed memory configuration')
    cursor.execute('SELECT 1 FROM cj_memory_scope WHERE scope=%s', (scope,))
    exists = cursor.fetchone() is not None
    if trip_profile(cursor, scope) and (exists or configuration is not None):
        raise RuntimeDenied('formal Trip MEMORY adapter is not installed')
    if exists and configuration is None:
        raise RuntimeDenied('existing memory requires explicit runtime configuration')


def erasure_floor_of(database, binding):
    """#2731: the newest `scope_epoch` of this account's memory erasure actions (0 when none), read before the RUN reads
    any context. Read only; `cj_trace` uses it to drop trace rows of a RUN that began before an erasure."""
    from hashlib import sha256
    with database.execution_transaction(binding.scope, binding) as tx:
        tx.cur.execute("SELECT COALESCE(MAX(scope_epoch),0) FROM cj_memory_erasure_fence WHERE scope_digest=%s AND kind='action'",
                       (sha256(binding.scope.encode()).hexdigest(),))
        return int(tx.cur.fetchone()[0])


def _lio_generation():
    from cj_api.local_lio_pipeline_generation import PipelineGeneration
    return PipelineGeneration()


class _IdleReleasingBudgetExit:
    """Wrap LocalBudgetRouter so idle turn DB slots are released before slow LLM/HTTP streams."""

    def __init__(self, inner, release_idle):
        self._inner = inner
        self._release_idle = release_idle

    def for_run(self, binding, state):
        return _IdleReleasingBudgetExit(self._inner.for_run(binding, state), self._release_idle)

    def stream(self, prepared):
        self._release_idle()
        gen = self._inner.stream(prepared)
        try:
            while True:
                self._release_idle()
                try:
                    chunk = next(gen)
                except StopIteration:
                    return
                yield chunk
        finally:
            gen.close()

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _worker_for_scope(database,model,auth_dir,scope,checker, *, memory_configuration=None,tools_configuration=None,draft_profile=None,place_draft_configuration=None,formal_memory_configuration=None,account_checker_builder=None,run_credential=False,assembly_planning=False,demo_planning=False,lio_confirmation=None,lio_memory_enabled=False,national_planning=False,runtime_registrations_for_run=None,runtime_reflection=None,runtime_exit_observer_for_run=None,lio_generation_factory=_lio_generation,session_reuse=None,on_progress=None):
    from cj_api.db_session_reuse import DEFAULT_MAX_TURN_CONNECTIONS, TurnDatabaseLease, session_reuse_enabled
    use_session_reuse = session_reuse_enabled() if session_reuse is None else bool(session_reuse)
    turn_lease = TurnDatabaseLease(database, scope, max_connections=DEFAULT_MAX_TURN_CONNECTIONS) if use_session_reuse else None
    if turn_lease is not None:
        database = turn_lease
    try:
        return _build_worker_for_scope(
            database, model, auth_dir, scope, checker,
            turn_lease=turn_lease,
            memory_configuration=memory_configuration,
            tools_configuration=tools_configuration,
            draft_profile=draft_profile,
            place_draft_configuration=place_draft_configuration,
            formal_memory_configuration=formal_memory_configuration,
            account_checker_builder=account_checker_builder,
            run_credential=run_credential,
            assembly_planning=assembly_planning,
            demo_planning=demo_planning,
            lio_confirmation=lio_confirmation,
            lio_memory_enabled=lio_memory_enabled,
            national_planning=national_planning,
            runtime_registrations_for_run=runtime_registrations_for_run,
            runtime_reflection=runtime_reflection,
            runtime_exit_observer_for_run=runtime_exit_observer_for_run,
            lio_generation_factory=lio_generation_factory,
            on_progress=on_progress,
        )
    except BaseException:
        if turn_lease is not None:
            turn_lease.close()
        raise


def _build_worker_for_scope(database,model,auth_dir,scope,checker, *, turn_lease=None,memory_configuration=None,tools_configuration=None,draft_profile=None,place_draft_configuration=None,formal_memory_configuration=None,account_checker_builder=None,run_credential=False,assembly_planning=False,demo_planning=False,lio_confirmation=None,lio_memory_enabled=False,national_planning=False,runtime_registrations_for_run=None,runtime_reflection=None,runtime_exit_observer_for_run=None,lio_generation_factory=_lio_generation,on_progress=None):
    if turn_lease is not None and account_checker_builder is not None:
        # Route per-boundary retirement checks through turn_lease so every fresh READ COMMITTED
        # check reuses an idle physical slot with DISCARD ALL instead of opening a new socket per check.
        from cj_api.local_account_admission_v2 import retired_for
        checker = account_checker_builder(retired_for(turn_lease))
    if draft_profile not in (None,'needs-structured.1','needs-current-trip.1'):
        raise CompositionUnavailable('unknown explicit draft profile')
    if place_draft_configuration is not None:
        from cj_place.draft_source import PlaceDraftConfiguration,ABI,PUBLISHER_ABI
        from cj_api.local_place_draft import LocalPlaceDraftTools
        if (type(place_draft_configuration) is not PlaceDraftConfiguration or place_draft_configuration.abi!=ABI
                or place_draft_configuration.publisher is None or place_draft_configuration.publisher.abi!=PUBLISHER_ABI
                or type(tools_configuration) is not LocalPlaceDraftTools or draft_profile is not None):
            raise CompositionUnavailable('explicit compatible PLACE-source tools and C producer required')
    reuse_preflight = (account_checker_builder is not None and memory_configuration is None
                       and formal_memory_configuration is None)
    with (closing(database.connect(scope)) if reuse_preflight else nullcontext()) as preflight_connection:
        database.require_execution(scope, connection=preflight_connection)
        edit_config = None
        with database.scoped_cursor(scope, connection=preflight_connection) as cursor:
            editing = edit_profile(cursor, scope)
            if editing:
                from cj_message.edit_reference import configured
                from cj_api.edit_result_profile import profile as result_profile
                edit_config = configured(database.edit_configuration)
                if result_profile(cursor, scope) != database.edit_results:
                    raise CompositionUnavailable('explicit activated publisher2 profile/configuration required')
                if memory_configuration is not None or tools_configuration is not None:
                    raise CompositionUnavailable('edit profile requires its negotiated memory/publisher only')
            elif formal_memory_configuration is not None:
                if (memory_configuration is not None or not database.trip_context or not database.travel_context
                        or not trip_profile(cursor, scope)):
                    raise CompositionUnavailable('explicit existing formal profile and sole C formal Memory configuration required')
            else:
                _require_memory_configuration(cursor, scope, memory_configuration, travel_profile(cursor, scope))
        if editing and formal_memory_configuration is not None:
            raise CompositionUnavailable('formal discussion and scoped edit have separate C configurations')
        if tools_configuration is not None and (database.run_context is None or database.run_context.version!='CJ-LOCAL-RUN@2'):
            raise CompositionUnavailable('tools require the registered M2 exit')
        messages = MessageService(database.message_repository(scope), new_run_id=lambda: None)
        subject = scope.removeprefix('local:' + ISSUER + ':')
        def token(subject=subject): return dev_auth.token(Path(auth_dir),subject,5)
        bootstrap_credential = token() if memory_configuration is not None or editing or formal_memory_configuration is not None else None
        # Use a new transaction for the final live Travel profile check.
        with database.scoped_cursor(scope, connection=preflight_connection) as cursor:
            travel_enabled = travel_profile(cursor, scope)

    issue_run_credential = None

    @contextmanager
    def lease_run_credential():
        nonlocal issue_run_credential
        from cj_api.local_account_admission_v2 import permit_retirement_read_lease,retirement_read_operation

        @cache
        def issue():
            return dev_auth.token(Path(auth_dir), subject, 11, jti=str(uuid4()))

        issue_run_credential = issue
        try:
            if turn_lease is not None:
                # TurnDatabaseLease already reuses physical connections sequentially with DISCARD ALL;
                # avoid pinning a separate long-lived retirement connection alongside worker_lease.
                yield
            else:
                # Reuse only the physical connection: every retirement check still
                # gets a fresh read-only transaction with the current scope/release.
                with permit_retirement_read_lease(database,lambda:tools_configuration.services.require_scope(scope)), \
                        retirement_read_operation(purpose='hk_worker_retirement'):
                    yield
        finally:
            issue_run_credential = None
            issue.cache_clear()

    @contextmanager
    def lease_retirement_reads():
        # #1447: account-admission RUNs without a run credential (real tester
        # scopes) used to check out one runtime connection per retirement check,
        # hundreds per RUN. Reuse only the physical connection exactly like
        # lease_run_credential: each check is still a fresh read-only transaction
        # with the current scope/release, so a retirement stays visible at once.
        from cj_api.local_account_admission_v2 import permit_retirement_read_lease,retirement_read_operation
        with permit_retirement_read_lease(database,lambda:tools_configuration.services.require_scope(scope)), \
                retirement_read_operation(purpose='hk_worker_retirement'):
            yield

    def memory_credential():
        return bootstrap_credential if issue_run_credential is None else issue_run_credential()

    def memory_admit():
        decision = checker.check(memory_credential())
        if decision.status is AdmissionStatus.UNKNOWN:
            raise RuntimeUnknown('memory admission unknown')
        if decision.status is not AdmissionStatus.ALLOWED or scope_for(
                decision.principal.issuer, decision.principal.subject) != scope:
            raise RuntimeDenied('memory admission denied')
        return decision.principal
    message_context=None
    if travel_enabled or type(memory_configuration) is TypedRuntimeConfiguration:
        from cj_message.travel_reference import MessageContextAuthority
        uses_memory_credential = type(memory_configuration) is TypedRuntimeConfiguration or formal_memory_configuration is not None
        travel_credential = None if uses_memory_credential else token()
        def travel_admit():
            decision=checker.check(memory_credential() if uses_memory_credential else travel_credential)
            if decision.status is AdmissionStatus.UNKNOWN:
                raise LeaseUnavailable('travel admission unknown')
            if (decision.status is not AdmissionStatus.ALLOWED
                    or scope_for(decision.principal.issuer,decision.principal.subject)!=scope):
                raise Denied('travel admission denied')
            return decision.principal
        if editing:
            from cj_message.edit_reference import EditAuthority
            message_context=EditAuthority(database.message_repository(scope),travel_admit,database.run_repository(scope),result_mode=database.edit_results)
        else:message_context=MessageContextAuthority(database.message_repository(scope),travel_admit)
    if editing:
        memory=edit_config.memory.bind(database,scope,subject,memory_admit,message_context=message_context)
        if memory is None:raise RuntimeDenied('C memory adapter did not bind')
    elif formal_memory_configuration is not None:
        memory=formal_memory_configuration.bind(database,scope,subject,memory_admit,message_context=message_context)
    elif type(memory_configuration) is TypedRuntimeConfiguration:
        memory=memory_configuration.bind(database,scope,subject,memory_admit,message_context=message_context)
    else:
        memory=(memory_configuration.bind(database,scope,subject,memory_admit)
                if memory_configuration is not None else None)
    def check_admitted_original(binding, active_checker, read_original):
        credential=token()
        first=active_checker.check(credential)
        if first.status is AdmissionStatus.UNKNOWN: raise LeaseUnavailable('worker admission unknown')
        if first.status is not AdmissionStatus.ALLOWED: return False
        if scope_for(first.principal.issuer,first.principal.subject)!=binding.scope: return False
        original=read_original()
        last=active_checker.check(credential)
        if last.status is AdmissionStatus.UNKNOWN: raise LeaseUnavailable('worker admission unknown')
        return original is True and last.status is AdmissionStatus.ALLOWED and last.principal==first.principal

    execution_connection = None

    @contextmanager
    def lease_execution():
        nonlocal execution_connection
        connection = database.connect(scope)
        execution_connection = connection
        try:
            yield
        finally:
            execution_connection = None
            connection.close()

    def _same_original_on_tx(tx, binding):
        try:
            stored = read_active_message(tx, binding.message_id)
        except MessageUnavailable:
            return False
        if stored is None:
            return False
        receipt = stored.receipt
        return (receipt.message_id, receipt.conversation_id, receipt.generation, receipt.run_id, receipt.sequence) == (
            binding.message_id, binding.conversation_id, binding.generation, binding.run_id, binding.message_sequence)

    def _validate_on_active_run_cursor(cur, binding):
        # Execute the exact execution_transaction + active-original checks on the already-bound
        # READ COMMITTED RUN transaction cursor so validation inside `advance()` stays <= 2 slots.
        from cj_message.postgres import Transaction as MessageTransaction
        database.check_execution_connection(cur)
        msg_repo = messages.repository
        tx = MessageTransaction(
            cur,
            scope,
            bind_needs=msg_repo.bind_needs,
            local_run_mode=msg_repo.local_run_mode,
            registered_usage=msg_repo.registered_usage,
            travel_mode=msg_repo.travel_mode,
            travel_metadata=msg_repo.travel_metadata,
            trip_mode=msg_repo.trip_mode,
            trip_metadata=msg_repo.trip_metadata,
            edit_mode=msg_repo.edit_mode,
            edit_metadata=msg_repo.edit_metadata,
            service_sessions=msg_repo.service_sessions,
        )
        tx.lock_scope()
        tx.local_execution(binding.message_id, binding.run_id)
        if travel_profile(tx.cur, scope) and (
            not database.travel_context or database.run_context is None
            or database.run_context.version != 'CJ-LOCAL-RUN@2'
        ):
            raise CompositionUnavailable('travel execution requires explicit compatible M2 configuration')
        if edit_profile(tx.cur, scope) and database.edit_configuration is None:
            raise CompositionUnavailable('explicit edit configuration required')
        if trip_profile(tx.cur, scope) and not database.trip_context and database.edit_configuration is None:
            raise CompositionUnavailable('formal Trip execution requires explicit compatible configuration')
        if account_checker_builder is None:
            return check_admitted_original(binding, checker, lambda: _same_original_on_tx(tx, binding))
        from cj_api.local_account_admission_v2 import retired_in_transaction
        scoped_checker = account_checker_builder(retired_in_transaction(tx.cur, scope))
        return check_admitted_original(binding, scoped_checker, lambda: _same_original_on_tx(tx, binding))

    def valid(binding):
        if message_context is not None:
            return message_context.valid(binding)
        if turn_lease is not None and binding.scope == scope:
            active_cur = turn_lease.active_run_transaction_cursor(scope)
            if active_cur is not None:
                return _validate_on_active_run_cursor(active_cur, binding)
        if account_checker_builder is None:
            database.require_execution(binding.scope, binding)
            return check_admitted_original(binding, checker, lambda: original_context_valid(binding, messages, lambda: True))
        if binding.scope != scope:
            return False
        from cj_api.local_account_admission_v2 import retired_in_transaction
        with database.execution_transaction(scope, binding, connection=execution_connection) as tx:
            scoped_checker = account_checker_builder(retired_in_transaction(tx.cur, scope))
            return check_admitted_original(binding, scoped_checker, lambda: _same_original_on_tx(tx, binding))

    runs = RunService(database.run_repository(scope),valid=valid)
    reuse_connections = (turn_lease is None) and (account_checker_builder is not None and message_context is None)
    place_sources=None
    if place_draft_configuration is not None:
        if editing or database.run_context is None or database.run_context.version!='CJ-LOCAL-RUN@2' or message_context is None:
            raise CompositionUnavailable('PLACE-source producer requires registered M2/travel creation host')
        place_sources=tools_configuration.source_for(scope)
        drafts=place_draft_configuration.publisher.bind(database,checker,message_context,token,scope,place_sources=place_sources)
        if drafts.content_version not in ('structured.1','structured.2'):
            raise CompositionUnavailable('new PLACE producer must explicitly support structured.1 or structured.2')
    elif draft_profile is None:
        drafts=DraftPublisher(database.trip_repository(scope))
    else:
        if (editing or tools_configuration is not None and not assembly_planning
                or database.run_context is None or database.run_context.version!='CJ-LOCAL-RUN@2' or message_context is None):
            raise CompositionUnavailable('NEEDS draft profile requires registered M2/travel creation host')
        if draft_profile=='needs-structured.1':
            if demo_planning:
                from cj_draft.needs_context import publisher
            else:
                from cj_draft.needs_local import publisher
            drafts=publisher(database,checker,message_context,token,scope)
            if assembly_planning:
                drafts.system+=HK_ASSEMBLY_PLAN_JSON
            if demo_planning:
                drafts.system+=HK_DEMO_CURRENT_TRIP_JSON
        else:
            from cj_api.local_current_plan import publisher
            drafts=publisher(database,checker,message_context,token,scope)
    history=None
    if editing:
        from cj_memory.edit_runtime import EditRuntimeConfiguration
        from cj_memory.scoped_capture import ScopedMemoryConfiguration
        # Only the provided canonical C factories opt into the new history ABI.
        # Existing test-only/custom EDIT-MEMORY@1 adapters retain their original
        # capture contract; they are not an accepted #26 history implementation.
        history_supported=type(edit_config.memory) in (EditRuntimeConfiguration,ScopedMemoryConfiguration)
    else:history_supported=True
    if memory is not None and history_supported:
        from cj_api.local_memory_history import HistoryMemory,OriginalHistory,OriginalDecisions
        decisions=OriginalDecisions(database,Path(auth_dir),memory_credential,memory_admit,message_context)
        history=HistoryMemory(memory,OriginalHistory(messages,decisions))
    lio_original = None
    lio_planning = None
    lio_edit = None
    lio_memory = None
    if lio_memory_enabled:
        from cj_api.local_lio_memory import LioMemoryExtraction, lio_candidates
        from cj_message.auth_boundary import Boundary
        if not demo_planning or type(memory_configuration) is not TypedRuntimeConfiguration:
            raise CompositionUnavailable('Lio collection requires the admitted typed Demo worker')

        def resolve_memory_owner(principal):
            return database.message_repository(scope_for(principal.issuer, principal.subject))

        boundary = Boundary(checker, resolve_memory_owner, lambda: None)
        candidates = lio_candidates(database, boundary, frozenset({subject}), memory_configuration.collection,
                                    template_subject=getattr(memory_configuration, 'template_subject', None))
        lio_memory = LioMemoryExtraction(database, candidates, memory_credential)
    if demo_planning:
        from functools import partial
        from cj_message.lio_context import original_for, selected_lio_original_for
        lio_original = partial(selected_lio_original_for if national_planning else original_for, database)
        if lio_confirmation is not None:
            # ADR-0012 automatic save is abandoned (#2657 batch 1, JT): `drafts.lio_autosave` is never set, so every Lio
            # write publisher derived from `drafts` keeps the confirm-before-save behaviour.
            from cj_api.local_lio_edit import LioEdit
            from cj_api.local_lio_planning import LioPlanning, LioPlanSave
            if national_planning:
                from cj_api.local_lio_national import NationalLioPlanning
                from cj_api.local_lio_calendar import LioCalendar
                calendar=LioCalendar(database,drafts,lio_confirmation)
                lio_planning=NationalLioPlanning(database,LioPlanSave(database,drafts,lio_confirmation,
                    source_window=True,grouped=True,calendar_reads=True),calendar=calendar,message_context=message_context)
            else:
                lio_planning = LioPlanning(database, LioPlanSave(database, drafts, lio_confirmation))
            lio_edit = LioEdit(drafts, lio_confirmation,source_window=national_planning)
            if national_planning:
                from cj_api.local_lio_calendar_edit import LioCalendarEdit
                lio_edit=LioCalendarEdit(calendar,lio_edit)
                from cj_api.local_lio_exploration import (ExplorationPlanning,ExplorationDispatch,
                    ExplorationEditDispatch,exploration_enabled)
                enabled=exploration_enabled()
                exploration=ExplorationPlanning(database,lio_planning,enabled=enabled,
                    generation=lio_generation_factory()if enabled else None)
                lio_planning=ExplorationDispatch(lio_planning,exploration)
                # #2687 (build 100) + P07: Harness intent routing sits in front of both legacy planning and
                # legacy edit replacement matching (`worker._execute` runs `lio_planning.try_harness` before
                # `lio_edit`, and `lio_edit` itself rejects non-itinerary FX swaps like "把美元换成人民币").
                from cj_api.lio_harness_host import HarnessDispatch, memory_intent
                from cj_api.lio_harness.switch import pii_mask_enabled
                from cj_api.real_services import mask_model_text
                id_mask=mask_model_text if pii_mask_enabled() else None
                lio_planning=HarnessDispatch(lio_planning,database,mask=id_mask,memory_intent=memory_intent)
                lio_edit=ExplorationEditDispatch(database,lio_edit,exploration)
    base_execution_lease = (lease_run_credential if run_credential
                            else lease_execution if reuse_connections
                            else lease_retirement_reads if (turn_lease is None
                                and account_checker_builder is not None
                                and getattr(tools_configuration,'services',None) is not None)
                            else nullcontext)
    if turn_lease is not None or on_progress is not None:
        @contextmanager
        def _composed_execution_lease():
            try:
                with base_execution_lease():
                    yield
            finally:
                if turn_lease is not None:
                    turn_lease.release_idle()
                if on_progress is not None:
                    on_progress()
        effective_execution_lease = _composed_execution_lease
    else:
        effective_execution_lease = base_execution_lease
    raw_budget_exit = (
        LocalBudgetRouter(database, exit_observer_for_run=runtime_exit_observer_for_run)
        if tools_configuration is None
        else LocalBudgetRouter(
            database,
            registrations=tools_configuration.registrations,
            registrations_for_run=runtime_registrations_for_run,
            exit_observer_for_run=runtime_exit_observer_for_run,
        )
    )
    effective_budget_exit = (
        _IdleReleasingBudgetExit(raw_budget_exit, turn_lease.release_idle)
        if turn_lease is not None
        else raw_budget_exit
    )
    worker_instance = RunWorker(scope=scope, messages=messages, runs=runs, provider=model, drafts=drafts,
        memory=memory,edit_publisher=None if edit_config is None else edit_config.publisher,edit_results=database.edit_results,
        memory_history=history is not None,history_adapter=history,
        message_context=message_context,
        execution_lease=effective_execution_lease,
        owned_transaction_lease=(lambda: database.lease_run_transactions(runs.repository)) if reuse_connections else None,
        tools=tools_configuration,place_sources=place_sources,lio_original=lio_original,
        lio_planning=lio_planning,
        lio_edit=lio_edit,
        lio_memory=lio_memory,
        runtime_reflection=runtime_reflection,
        execution_guard=lambda binding: database.require_execution(binding.scope, binding, connection=execution_connection),
        erasure_floor=lambda binding: erasure_floor_of(database, binding),
        needs_lease=needs_lease_for(database,checker,memory_credential if run_credential else token),
        budget_exit=effective_budget_exit)
    if turn_lease is not None:
        worker_instance._turn_db_lease = turn_lease
        original_process = worker_instance.process
        def _bounded_process(limit=20):
            try:
                return original_process(limit=limit)
            finally:
                turn_lease.close()
        worker_instance.process = _bounded_process
    return worker_instance


def run_once(database, model, auth_dir, *, memory_configuration=None,memory_configuration_for_scope=None,tools_configuration=None,draft_profile=None,place_draft_configuration=None,background_jobs=None,formal_memory_configuration=None,real_services=None,account_admission=False,hk_beta_b_run_credential=False,hk_assembly_scopes=frozenset(),hk_assembly_run_credential_scopes=frozenset(),hk_demo_scopes=frozenset(),lio_confirmation=None,runtime_registrations_for_run=None,runtime_reflection=None,runtime_exit_observer_for_run=None,lio_generation_factory=_lio_generation,delivery_scan=None,on_progress=None,account_roster=False,roster_subjects=None,roster_active=None):
    if memory_configuration_for_scope is not None and (memory_configuration is not None or formal_memory_configuration is not None):
        raise ValueError('select one explicit Memory configuration source')
    if runtime_registrations_for_run is not None and (tools_configuration is None or real_services is None):
        raise CompositionUnavailable('runtime candidates require the original real registered composition')
    if runtime_reflection is not None and runtime_registrations_for_run is None:
        raise CompositionUnavailable('reflection requires the per-RUN registered runtime')
    planning_scopes=hk_assembly_scopes|hk_demo_scopes
    if planning_scopes and (real_services is None or not account_admission or draft_profile is not None
            or place_draft_configuration is not None or memory_configuration_for_scope is None
            or not database.travel_context or not database.needs_context):
        raise CompositionUnavailable('explicit Hong Kong Typed planning composition required')
    if hk_assembly_run_credential_scopes and (
            hk_assembly_run_credential_scopes!=hk_assembly_scopes or database.run_context is None
            or database.run_context.current.meter.max_seconds!=600):
        raise CompositionUnavailable('explicit Hong Kong assembly credential pair and 600-second Meter required')
    if formal_memory_configuration is not None:
        from cj_api.local_formal_memory import configuration
        formal_memory_configuration=configuration(formal_memory_configuration)
        if not database.travel_context or not database.trip_context or database.edit_configuration is not None:
            raise CompositionUnavailable('explicit formal/travel worker required, separate from scoped edit')
    active_roster_subjects = roster_subjects if account_roster else None
    if delivery_scan is None:
        pending_scopes = (scopes(database,auth_dir) if active_roster_subjects is None
                          else scopes(database,auth_dir,roster_subjects=active_roster_subjects))
    else:
        pending_scopes = (delivery_scan.pending(database,auth_dir) if active_roster_subjects is None
                          else delivery_scan.pending(database,auth_dir,roster_subjects=active_roster_subjects))
    if not pending_scopes and background_jobs is None: return []
    if database.run_context is None:
        raise CompositionUnavailable('explicit run context required before execution')
    if real_services is None:
        if not isinstance(model,FakeProvider):raise ProviderFailed('configured local context permits only FakeProvider')
    else:
        from cj_api.real_services import RealServices,RealTools
        if (type(real_services) is not RealServices or model is not real_services.model
                or type(tools_configuration) is not RealTools or tools_configuration.services is not real_services
                or database.run_context.version!='CJ-LOCAL-RUN@2' or background_jobs is not None):
            raise ProviderFailed('explicit registered M4 real composition required')
        pending_scopes=real_services.dispatch_scopes(pending_scopes)
        for scope in pending_scopes:real_services.require_scope(scope)
    roster_db = database if account_roster else None
    account_checker_builder = None
    if formal_memory_configuration is None and not account_admission:
        checker = (checker_for(Path(auth_dir)) if roster_db is None
                   else checker_for(Path(auth_dir), roster_database=roster_db))
    elif real_services is not None and account_admission:
        from cj_api.local_account_admission_v2 import retired_for
        account_checker_builder = (checker_factory_for(Path(auth_dir)) if roster_db is None
                                   else checker_factory_for(Path(auth_dir), roster_database=roster_db))
        checker = account_checker_builder(retired_for(database))
    else:
        from cj_api.local_account_admission_v2 import account_checker_for
        checker=account_checker_for(Path(auth_dir),database)
    results = []
    failure = None
    run_credential_scopes=hk_assembly_run_credential_scopes
    if hk_beta_b_run_credential:
        run_credential_scopes=run_credential_scopes|{scope_for(ISSUER,'m4-synthetic-beta-b')}
    def _is_dynamic_demo(scope):
        if not account_roster:
            return False
        subject = scope.removeprefix('local:' + ISSUER + ':')
        return subject.startswith('m4-synthetic-demo-') and (
            roster_active is None or bool(roster_active(subject))
        )
    def run_scope(scope):
        selected_memory=(memory_configuration if memory_configuration_for_scope is None
                         else memory_configuration_for_scope(scope))
        dynamic_demo = _is_dynamic_demo(scope)
        is_demo = scope in hk_demo_scopes or (
            dynamic_demo and type(selected_memory) is TypedRuntimeConfiguration and real_services is not None
        )
        assembly_planning = scope in planning_scopes or is_demo
        if assembly_planning and type(selected_memory) is not TypedRuntimeConfiguration:
            raise CompositionUnavailable('assembly planning requires original Typed runtime')
        run_credential = (scope in run_credential_scopes and account_checker_builder is not None
            and type(selected_memory) is TypedRuntimeConfiguration
            and database.run_context.current.meter.max_seconds == 600)
        national_plan = real_services is not None and (
            real_services.is_national_scope(scope)
            if hasattr(real_services, 'is_national_scope')
            else scope in {scope_for(ISSUER, s) for s in real_services.national_subjects}
        )
        return _worker_for_scope(database,model,auth_dir,scope,checker,
                                 memory_configuration=selected_memory,tools_configuration=tools_configuration,
                                 draft_profile='needs-structured.1' if assembly_planning else draft_profile,
                                 place_draft_configuration=place_draft_configuration,formal_memory_configuration=formal_memory_configuration,
                                 account_checker_builder=account_checker_builder,run_credential=run_credential,
                                 assembly_planning=assembly_planning,demo_planning=is_demo,
                                 lio_confirmation=lio_confirmation,
                                 lio_generation_factory=lio_generation_factory,
                                 runtime_registrations_for_run=runtime_registrations_for_run,
                                 runtime_reflection=runtime_reflection,
                                 runtime_exit_observer_for_run=runtime_exit_observer_for_run,
                                 lio_memory_enabled=is_demo,
                                 national_planning=national_plan,
                                 on_progress=on_progress).process()
    # One scope's unreconciled run (for example an unresolved original quota
    # period) must not starve every later scope; it is still raised below.
    # W4-6 (#1750) + S02 (B110-1): CJ_WORKER_SCOPE_CONCURRENCY>1 runs different
    # scopes at once, one thread per scope, capped by the connection pool; when
    # multiple slots are active, freed slots immediately refill newly arriving
    # pending scopes (bounded by throttle, max refill dispatches, and wall-clock
    # budget so entrypoint's _runtime_gate and SIGHUP re-exec are never starved).
    from cj_api.worker_concurrency import configured_concurrency, effective_concurrency, run_scopes

    pool_size = getattr(database, 'pool_max_size', None)
    workers = effective_concurrency(configured_concurrency(), pool_size)
    next_scopes_cb = None
    if workers > 1:
        dispatched_scopes = set(pending_scopes)
        refill_started = time.monotonic()
        last_refill_scan = refill_started
        refill_dispatches = 0

        def _scan_new_pending_scopes(active_scopes):
            nonlocal last_refill_scan, refill_dispatches
            if not active_scopes or refill_dispatches >= S02_MAX_REFILL_DISPATCHES:
                return []
            now = time.monotonic()
            if now - refill_started >= S02_MAX_REFILL_SECONDS:
                return []
            if now - last_refill_scan < S02_REFILL_MIN_INTERVAL_SECONDS:
                return []
            last_refill_scan = now
            if delivery_scan is None:
                found = (
                    scopes(database, auth_dir)
                    if active_roster_subjects is None
                    else scopes(database, auth_dir, roster_subjects=active_roster_subjects)
                )
            else:
                found = (
                    delivery_scan.pending(database, auth_dir)
                    if active_roster_subjects is None
                    else delivery_scan.pending(database, auth_dir, roster_subjects=active_roster_subjects)
                )
            if real_services is not None:
                found = real_services.dispatch_scopes(found)
                for candidate in found:
                    real_services.require_scope(candidate)
            remaining = S02_MAX_REFILL_DISPATCHES - refill_dispatches
            fresh = [
                candidate for candidate in found
                if candidate not in active_scopes and candidate not in dispatched_scopes
            ][:remaining]
            if fresh:
                dispatched_scopes.update(fresh)
                refill_dispatches += len(fresh)
            return fresh

        next_scopes_cb = _scan_new_pending_scopes

    run_scopes_kwargs = dict(pool_size=pool_size, on_progress=on_progress)
    if next_scopes_cb is not None:
        run_scopes_kwargs['next_scopes'] = next_scopes_cb
    scope_results,failure=run_scopes(list(pending_scopes),run_scope,**run_scopes_kwargs)
    results+=scope_results
    if background_jobs is not None:results+=background_jobs.run_once(model)
    if failure is not None:
        from cj_api.worker_concurrency import ScopeFailure, isolate_scope_failures
        # A database error still means the deployment is unavailable; any other failure belongs to one account's run.
        if isolate_scope_failures() and not isinstance(failure, psycopg.Error):
            raise ScopeFailure(failure, results) from failure
        raise failure
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--conninfo-json', type=Path, required=True)
    parser.add_argument('--auth-dir', type=Path, default=os.environ.get('CJ_LOCAL_AUTH_DIR'))
    parser.add_argument('--run-context', type=Path, default=os.environ.get('CJ_LOCAL_RUN_CONTEXT'))
    parser.add_argument('--memory-run-policy', type=Path, default=os.environ.get('CJ_LOCAL_MEMORY_RUN_POLICY'))
    parser.add_argument('--formal-memory-run-policy',type=Path,default=os.environ.get('CJ_LOCAL_FORMAL_MEMORY_RUN_POLICY'))
    parser.add_argument('--travel-context',choices=['message-travel.1'],default=os.environ.get('CJ_LOCAL_TRAVEL_CONTEXT'))
    parser.add_argument('--trip-context',choices=['message-trip.1'],default=os.environ.get('CJ_LOCAL_TRIP_CONTEXT'))
    parser.add_argument('--tools-profile',choices=['synthetic-v1','synthetic-fact-v1','synthetic-needs-v1','real-m4'],default=os.environ.get('CJ_LOCAL_TOOLS_PROFILE'))
    parser.add_argument('--draft-profile',choices=['needs-structured.1','needs-current-trip.1'])
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--real', action='store_true')
    parser.add_argument('--interval', type=float, default=0.5)
    args = parser.parse_args()
    if args.auth_dir is None:
        parser.error('--auth-dir or CJ_LOCAL_AUTH_DIR is required for local invitations')
    if args.real != (args.tools_profile=='real-m4'):
        parser.error('--real and --tools-profile real-m4 must be explicitly paired')
    if args.run_context is None: parser.error('--run-context or CJ_LOCAL_RUN_CONTEXT is required')
    context=load_run_context(args.run_context)
    audit=logging.getLogger('cj_usage.audit')
    audit.setLevel(logging.INFO)
    audit.addHandler(logging.StreamHandler(sys.stderr))
    audit.propagate=False
    memory = load_runtime_configuration(args.memory_run_policy) if args.memory_run_policy is not None else None
    formal_memory=None
    if args.formal_memory_run_policy is not None:
        from cj_memory.formal_runtime import load_formal_runtime_configuration
        if memory is not None:parser.error('select one explicit Memory configuration')
        formal_memory=load_formal_runtime_configuration(args.formal_memory_run_policy)
    database=LocalDatabase(args.conninfo_json,run_context=context,travel_context=travel_configuration(args.travel_context),trip_context=trip_configuration(args.trip_context))
    if formal_memory is not None and (not database.travel_context or not database.trip_context):
        parser.error('formal Memory requires an explicit formal/travel host')
    # Protection metadata is checked before even loading real-provider credentials.
    # run_once repeats the check before accepting every original pending run.
    for scope in scopes(database,args.auth_dir):
        database.require_execution(scope)
        if formal_memory is None:require_memory_configuration(database, scope, memory)
        elif not database.trip_context or not database.trip_profile(scope):
            parser.error('formal Memory requires an activated formal Trip host')
    if args.draft_profile is not None and args.tools_profile is not None:
        parser.error('explicit NEEDS draft and tool profiles cannot be combined')
    tools=None;real_services=None
    if args.tools_profile=='real-m4':
        from cj_api.real_services import RealServices,RealTools
        real_services=RealServices.from_environment(args.auth_dir)
        tools=RealTools(real_services);model=real_services.model
    elif args.tools_profile=='synthetic-v1':
        from cj_api.local_tools import LocalTools,SyntheticToolModel
        tools=LocalTools();model=SyntheticToolModel()
    elif args.tools_profile=='synthetic-fact-v1':
        from cj_api.local_fact_tools import LocalFactTools,SyntheticFactModel
        tools=LocalFactTools();model=SyntheticFactModel()
    elif args.tools_profile=='synthetic-needs-v1':
        from cj_api.local_needs_preview import LocalNeedsPreview,SyntheticNeedsModel
        tools=LocalNeedsPreview();model=SyntheticNeedsModel()
    elif args.tools_profile is None:
        if args.draft_profile=='needs-structured.1':
            from cj_api.local_plan_model import NeedsPlanFakeProvider
            model=NeedsPlanFakeProvider()
        elif args.draft_profile=='needs-current-trip.1':
            from cj_api.local_plan_model import CurrentTripPlanFakeProvider
            model=CurrentTripPlanFakeProvider()
        else:model=provider(args.real)
    else:raise CompositionUnavailable('unknown tools profile')
    while True:
        for outcome in run_once(database, model, args.auth_dir, memory_configuration=memory,tools_configuration=tools,draft_profile=args.draft_profile,formal_memory_configuration=formal_memory,real_services=real_services):
            print(f'{outcome.status} run={outcome.run_id}'
                  + (f' proposal={outcome.proposal_id}' if outcome.proposal_id else ''), flush=True)
        if args.once:
            if context is not None: print(f'local_provider_calls={model.calls}',flush=True)
            return
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
