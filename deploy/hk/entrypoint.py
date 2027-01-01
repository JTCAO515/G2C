"""Explicit Hong Kong synthetic test composition; no production defaults."""
import argparse
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
import threading
from contextlib import contextmanager, nullcontext

import psycopg
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

import migrate
import run_worker
from cj_api.composition import CompositionUnavailable
from cj_api.local_app import ISSUER,scope_for
from cj_api.real_services import RealServices,RealTools
from cj_trip.confirmation import ConfirmationSigner
from local_run_context import provision_budget_connection
from .configuration import (
    ASSEMBLY_PROBE_MESSAGE, MODEL_STREAM_SUBJECT, Runtime,
    authorization, decoded, load_secret_environment, local_database_target,
)
from . import checkpoint,demo_quota,hot_switches,local_postgres
from .schema_chain import CHAIN_FROM,signed_anchors


def control():return Path(os.environ['CJ_DEPLOY_CONTROL'])
def heartbeat():return Path(os.environ['CJ_DEPLOY_HEARTBEAT'])/'worker.json'


# #A05 SRE-07: mtime/inode/size/pubkey-validated verification cache for signed control files
# and quota policy digests (avoids per-request Ed25519 + SHA-256 + disk reads while failing
# closed immediately on any file replacement, mutation, or signing-key change).
_VERIFIED_FILE_CACHE_LOCK=threading.Lock()
_VERIFIED_FILE_CACHE={}
_POLICY_DIGEST_CACHE={}


def _reset_gate_caches():
    with _VERIFIED_FILE_CACHE_LOCK:
        _VERIFIED_FILE_CACHE.clear()
        _POLICY_DIGEST_CACHE.clear()
    with _READY_CACHE_LOCK:
        _READY_CACHE.clear()


def _verified_cached(path):
    target=Path(path)
    info=target.lstat()
    pubkey=os.environ.get('CJ_BETA_RECOVERY_PUBLIC_B64','')
    stat_key=(info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size,pubkey)
    cache_key=str(target)
    with _VERIFIED_FILE_CACHE_LOCK:
        hit=_VERIFIED_FILE_CACHE.get(cache_key)
        if hit is not None and hit[0]==stat_key:
            return hit[1]
    try:
        value=checkpoint.verified(target)
    except Exception:
        with _VERIFIED_FILE_CACHE_LOCK:
            _VERIFIED_FILE_CACHE.pop(cache_key,None)
        raise
    with _VERIFIED_FILE_CACHE_LOCK:
        if len(_VERIFIED_FILE_CACHE)>128:
            _VERIFIED_FILE_CACHE.clear()
        _VERIFIED_FILE_CACHE[cache_key]=(stat_key,value)
    return value


def _policy_digest_cached(context_path,budget):
    target=Path(context_path)
    info=target.lstat()
    stat_key=(info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size,budget)
    cache_key=str(target)
    with _VERIFIED_FILE_CACHE_LOCK:
        hit=_POLICY_DIGEST_CACHE.get(cache_key)
        if hit is not None and hit[0]==stat_key:
            return hit[1]
    digest=demo_quota.policy_digest(target.read_text(),budget)
    with _VERIFIED_FILE_CACHE_LOCK:
        if len(_POLICY_DIGEST_CACHE)>32:
            _POLICY_DIGEST_CACHE.clear()
        _POLICY_DIGEST_CACHE[cache_key]=(stat_key,digest)
    return digest


# #A01 P1-02: short-TTL single-flight cache for `/health/ready` & deployment_gate so concurrent
# readiness probe floods share one DB check and cannot exhaust the 8-connection API pool.
READY_CACHE_TTL_SECONDS=1.5
_READY_CACHE_LOCK=threading.Lock()
_READY_CACHE={}
_READY_INFLIGHT={}


def _runtime_gate(database, runtime):
    authorization()
    local_postgres.require_serving(control())
    with database._open_runtime_connection() as connection:
        if os.environ.get('CJ_BACKUP_ONLINE')=='1':
            # Read leniently here: a malformed value must not close the gate (the backup refuses it). CJ_BACKUP_ONLINE=1: the export rotates the instance and rewrites release.json while serving.
            # Read both behind the shared release barrier, as every runtime transaction does, so this gate
            # never compares a committed rotation with the previous release file.
            with connection.transaction():
                connection.execute('SELECT pg_advisory_xact_lock_shared(%s)',(checkpoint.RELEASE_LOCK,))
                release=checkpoint.require_release(connection,control())
        else:release=checkpoint.require_release(connection,control())
    if runtime is not None and local_database_target():
        marker=_verified_cached(control()/'demo-schema52.json')
        if (marker['state']!='COMPLETE' or marker['lineage']!=release['lineage']
                or runtime.context.current.meter.budget!=demo_quota.APPROVED_BUDGET
                or marker['quota_policy_sha256']!=_policy_digest_cached(runtime.context_path,
                    demo_quota.APPROVED_BUDGET)):
            raise ValueError('HK Demo quota cutover incomplete')
        if checkpoint.versions()[-1]>=53:
            marker=_verified_cached(control()/'demo-schema53.json')
            if marker['state']!='COMPLETE' or marker['lineage']!=release['lineage']:
                raise ValueError('HK wire-origin cutover incomplete')
        if checkpoint.versions()[-1]>=54:
            marker=_verified_cached(control()/'demo-schema54.json')
            if marker['state']!='COMPLETE' or marker['lineage']!=release['lineage']:
                raise ValueError('HK exploration-origin cutover incomplete')
        if checkpoint.versions()[-1]>=55:
            marker=_verified_cached(control()/'demo-schema55.json')
            if marker['state']!='COMPLETE'or marker['lineage']!=release['lineage']:
                raise ValueError('HK native4 accounting cutover incomplete')
        if checkpoint.versions()[-1]>=59:
            marker=_verified_cached(control()/'demo-schema59.json')
            if marker['state']!='COMPLETE'or marker['lineage']!=release['lineage']:
                raise ValueError('HK service and chip cutover incomplete')
        # Anchors after the 59 chain: one per single step, one per reviewed chain (deploy/hk/schema_chain.py; the 67
        # chain from 63 has none for 64..66, the 71 chain from 67 none for 68..70, the 76 chain from 72 none for 73..75,
        # the 84 chain from 81 none for 82..83). An image whose newest migration lies inside a chain refuses.
        for target in signed_anchors(checkpoint.versions()[-1]):
            marker=_verified_cached(control()/f'demo-schema{target}.json')
            if (marker['state']!='COMPLETE' or marker['lineage']!=release['lineage']
                    or marker.get('from_version')!=CHAIN_FROM.get(target)):
                raise ValueError(f'HK schema{target} cutover incomplete')


def _ready_uncached(database, runtime=None):
    try:
        _runtime_gate(database,runtime)
        state=json.loads(heartbeat().read_bytes())
        if set(state)!={'at','component','status'} or not 0<=time.time()-state['at']<15:return 'worker_heartbeat_stale'
        return None if state['status']=='ready' else state['component']+'_unavailable'
    except psycopg.Error:return 'database_unavailable'
    except (OSError,ValueError,KeyError,TypeError,CompositionUnavailable):return 'deployment_gate_unavailable'


def ready(database, runtime=None, *, use_cache=False, ttl_seconds=READY_CACHE_TTL_SECONDS, wait_timeout_seconds=10.0):
    if not use_cache or ttl_seconds<=0:
        return _ready_uncached(database,runtime)
    cache_key=(
        id(database),
        id(runtime),
        os.environ.get('CJ_DEPLOY_CONTROL',''),
        os.environ.get('CJ_DEPLOY_HEARTBEAT',''),
        os.environ.get('CJ_BACKUP_ONLINE',''),
    )
    now=time.monotonic()
    with _READY_CACHE_LOCK:
        entry=_READY_CACHE.get(cache_key)
        if entry is not None and now<entry[0]:
            return entry[1]
        flight=_READY_INFLIGHT.get(cache_key)
        if flight is None:
            # P0-1 fail-closed: initialize result to 'deployment_gate_unavailable' (never None=ready).
            flight={'event':threading.Event(),'result':'deployment_gate_unavailable'}
            _READY_INFLIGHT[cache_key]=flight
            leader=True
        else:
            leader=False
    if not leader:
        if not flight['event'].wait(timeout=wait_timeout_seconds):
            return 'deployment_gate_unavailable'
        return flight['result']
    try:
        result=_ready_uncached(database,runtime)
        expires=time.monotonic()+(ttl_seconds if result is None else min(ttl_seconds,0.5))
        with _READY_CACHE_LOCK:
            flight['result']=result
            if len(_READY_CACHE)>32:
                _READY_CACHE.clear()
            _READY_CACHE[cache_key]=(expires,result)
            _READY_INFLIGHT.pop(cache_key,None)
            flight['event'].set()
        return result
    except BaseException:
        with _READY_CACHE_LOCK:
            flight['result']='deployment_gate_unavailable'
            _READY_INFLIGHT.pop(cache_key,None)
            flight['event'].set()
        raise


def api(runtime,*,app_smoke_api_manifest=None,sock=None):
    app=runtime.app();database=runtime.database()
    from .translation_relay import register_translation_route
    register_translation_route(app)
    from .nearby_relay import register_nearby_routes
    register_nearby_routes(app)
    from .taxi_runtime import register_runtime_taxi
    register_runtime_taxi(app, runtime.auth, database)
    from .currency_runtime import register_runtime_currency
    register_runtime_currency(app, runtime.auth, database)
    from .travel_runtime import register_runtime_travel
    register_runtime_travel(app, runtime.auth, database)
    from cj_api.hotel_tools import register_hotel_route
    register_hotel_route(app)
    from .hotel_relay import register_hotel_routes
    register_hotel_routes(app)
    from .roadbook_relay import register_roadbook_routes
    register_roadbook_routes(app)
    from .reminder_advice_relay import register_reminder_advice
    register_reminder_advice(app)
    from .metro_relay import register_metro_routes
    register_metro_routes(app)
    from .menu_relay import register_menu_routes
    register_menu_routes(app)
    @app.middleware('http')
    async def deployment_gate(request,call_next):
        if request.url.path=='/health/live':return JSONResponse({'status':'alive'})
        # #A01 P1-02 / #A05 SRE-07: use short-TTL single-flight cache in HTTP middleware to prevent
        # /health/ready probe floods from exhausting the 8-connection PG pool.
        reason=await run_in_threadpool(lambda: ready(database,runtime,use_cache=True))
        if reason is not None:request.state.access_gate=reason
        if request.url.path=='/health/ready':
            return JSONResponse({'status':'ready' if reason is None else 'unavailable','component':reason},status_code=200 if reason is None else 503)
        if reason is not None:return JSONResponse({'error':'deployment_unavailable'},status_code=503)
        return await call_next(request)
    # Outermost: sees gate 503s too. Content-free; see deploy/hk/access_log.py (#1036).
    from .access_log import AccessLog,Sink
    outer=None
    if app_smoke_api_manifest is not None:
        from .app_smoke_outer import create_capture,OuterMiddleware
        outer=create_capture(runtime,database,app_smoke_api_manifest)
        app.add_middleware(OuterMiddleware,observer=outer)
    # #2196: optional admission limit (CJ_API_MAX_INFLIGHT), inside the access log so refusals are still logged.
    from .admission import install as install_admission
    install_admission(app)
    app.add_middleware(AccessLog,sink=Sink())
    import uvicorn
    # #2239: a malformed CJ_MESSAGE_DELIVERY_NOTIFY refuses start-up here instead of failing every accepted message.
    from cj_message.postgres import delivery_notify_enabled
    delivery_notify_enabled()
    notify_ready()
    try:
        if sock is None:uvicorn.run(app,host='0.0.0.0',port=8765,access_log=False)
        else:uvicorn.Server(uvicorn.Config(app,access_log=False)).run(sockets=[sock])
    finally:
        if outer is not None:outer.close()


# Exceeds the 600s legal single-RUN budget (meter.max_seconds=600) with headroom;
# run_once also reports progress after each completed scope.
WORKER_PULSE_MAX_STALE_SECONDS=720.0
WORKER_PULSE_INTERVAL_SECONDS=3.0
# RT-27: bounded worker KB pre-warmup timeout (stays well inside worker_pulse keepalive).
WORKER_KB_WARMUP_TIMEOUT_SECONDS=12.0
_WORKER_PROGRESS_LOCK=threading.Lock()
_WORKER_PROGRESS_AT=0.0


def _mark_worker_progress():
    global _WORKER_PROGRESS_AT
    with _WORKER_PROGRESS_LOCK:
        _WORKER_PROGRESS_AT=time.monotonic()


def _worker_progress_at():
    with _WORKER_PROGRESS_LOCK:
        return _WORKER_PROGRESS_AT


@contextmanager
def worker_pulse(last_progress=None,*,max_stale=WORKER_PULSE_MAX_STALE_SECONDS,interval=WORKER_PULSE_INTERVAL_SECONDS):
    """Refresh worker heartbeat only while the worker main loop has reported recent progress."""
    stop=threading.Event()
    if last_progress is None:
        _mark_worker_progress()
        last_progress=_worker_progress_at
    def pulse():
        stalled_logged=False
        while not stop.is_set():
            age=time.monotonic()-last_progress()
            if age<max_stale:
                status='ready';stalled_logged=False
            else:
                status='stalled'
                if not stalled_logged:
                    print('ALERT worker_pulse_stalled',file=sys.stderr,flush=True)
                    stalled_logged=True
            path=heartbeat();temporary=path.with_suffix('.tmp')
            temporary.write_text(json.dumps(dict(at=time.time(),component='worker',status=status)));temporary.replace(path)
            stop.wait(interval)
    thread=threading.Thread(target=pulse,name='g2c-worker-pulse',daemon=True);thread.start()
    try:yield
    finally:stop.set();thread.join()


def worker(runtime, *, tool_evidence=None,runtime_manifest=None,app_smoke_manifest=None,simulator_manifest=None,start_simulator=False):
    from .demo_login import signing_socket
    from .signin_admin import admin_socket  # #1883 user admin P1; off unless CJ_SIGNIN_ADMIN_ENABLED=1
    from .translation_relay import active_translation
    from .nearby_relay import active_nearby
    from .hotel_relay import active_hotel
    from .transit_relay import active_transit
    from .roadbook_relay import active_roadbook
    from .metro_relay import active_metro
    from .menu_relay import active_menu
    from .reminder_advice_relay import active_reminder_advice
    with signing_socket(runtime), admin_socket(), active_translation(runtime, authorization), active_nearby(runtime, authorization), \
            active_hotel(runtime, authorization), active_transit(runtime, authorization), \
            active_roadbook(runtime, authorization), active_metro(runtime, authorization), \
            active_menu(runtime, authorization), active_reminder_advice(authorization):
        _run_worker(runtime, tool_evidence=tool_evidence,runtime_manifest=runtime_manifest,app_smoke_manifest=app_smoke_manifest,
                    simulator_manifest=simulator_manifest,start_simulator=start_simulator)


def _roster_callbacks():
    """Worker-only callbacks reading public.cj_account via cj_signin_worker (no message/memory access)."""
    from .configuration import account_roster_enabled
    from .formal_signin import DATABASE_ENV
    if not account_roster_enabled():
        return False, None, None
    uri = os.environ.get(DATABASE_ENV)
    if not uri:
        raise ValueError('explicit signin worker database required for account roster')

    def _connect():
        return psycopg.connect(uri, autocommit=True, connect_timeout=3,
                               options='-c lock_timeout=3000 -c statement_timeout=5000')

    def roster_subjects():
        with _connect() as conn:
            rows = conn.execute(
                "SELECT subject FROM public.cj_account WHERE state='active' "
                "AND (expires_at IS NULL OR expires_at>clock_timestamp()) ORDER BY subject"
            ).fetchall()
        return [row[0] for row in rows]

    def roster_active(subject):
        if type(subject) is not str or not re.fullmatch(r'm4-synthetic-demo-[a-z0-9]{12}', subject):
            return False
        scope = scope_for(ISSUER, subject)
        with _connect() as conn:
            return conn.execute(
                "SELECT 1 FROM public.cj_account WHERE scope=%s AND state='active' "
                "AND (expires_at IS NULL OR expires_at>clock_timestamp())",
                (scope,),
            ).fetchone() is not None

    return True, roster_subjects, roster_active


def _run_worker(runtime, *, tool_evidence=None,runtime_manifest=None,app_smoke_manifest=None,simulator_manifest=None,start_simulator=False):
    # Missing transferred journal is a configuration failure, never a new quota.
    if not (Path.home()/'.local/share/g2c/m4-real-services/m4-outflows.sqlite').is_file():
        raise ValueError('original_shared_authorization_journal_required')
    roster_on, roster_subjects, roster_active = _roster_callbacks()
    services=RealServices.from_environment(runtime.auth,authorization_guard=authorization,demo_subjects=runtime.demo_subjects,national_subjects=runtime.demo_subjects,
                                           account_roster=roster_on,roster_check=roster_active)
    with services.model.authorization.connect() as journal:services.model.authorization.require_producer(journal)
    probe=os.environ.get(ASSEMBLY_PROBE_MESSAGE)
    binding=None
    if probe is not None:
        if (not local_database_target() or not runtime.assembly_subjects
                or runtime.assembly_run_credential_subjects!=runtime.assembly_subjects
                or re.fullmatch(r'hk-674-jt-20261109-[a-f0-9]{8}',probe) is None):
            raise ValueError('explicit authorized HK assembly probe required')
        subject=next(s for s in runtime.assembly_subjects if s.endswith('-zh'))
        binding=(scope_for(ISSUER,subject),probe)
    tools=RealTools(services,streaming_subject=os.environ.get(MODEL_STREAM_SUBJECT),
        assembly_streaming_subjects=runtime.assembly_model_stream_subjects,
        buffered_streaming_subjects=(runtime.assembly_model_stream_subjects|runtime.demo_subjects
                                     if runtime.demo_subjects else frozenset()),controlled_probe=binding,
        tool_evidence=tool_evidence)
    database=runtime.database()
    install_lio_trace(database,runtime,roster_subjects=roster_subjects)
    from cj_api.public_launch_runtime import DEFAULT_COST_LEDGER_PATH,PublicLaunchGuardRuntime
    public_guard=PublicLaunchGuardRuntime(cost_ledger_path=DEFAULT_COST_LEDGER_PATH)
    public_guard.install_worker_hooks()
    try:
        lio_confirmation = None
        if (runtime.demo_subjects or roster_on) and 'CJ_BETA_CONFIRMATION_B64' in os.environ:
            lio_confirmation = ConfirmationSigner(decoded('CJ_BETA_CONFIRMATION_B64', length=32))
        if simulator_manifest is not None:
            from cj_api.runtime_simulator_host import NativeSimulatorHost
            simulator=NativeSimulatorHost(simulator_manifest,runtime,services,tools)
            if start_simulator:simulator.begin()
            return _worker_loop(runtime,services,tools,database,lio_confirmation,simulator,simulator=simulator,
                                account_roster=roster_on,roster_subjects=roster_subjects,roster_active=roster_active)
        if app_smoke_manifest is not None:
            from cj_api.app_smoke_capture import AppSmokeCapture
            smoke=AppSmokeCapture(app_smoke_manifest,runtime.demo_subjects,tools.registrations,database,services.model.authorization)
            tools.tool_evidence=smoke.evidence
            return _worker_loop(runtime,services,tools,database,lio_confirmation,smoke,smoke_capture=smoke,
                                account_roster=roster_on,roster_subjects=roster_subjects,roster_active=roster_active)
        if runtime_manifest is None:
            return _worker_loop(runtime,services,tools,database,lio_confirmation,
                                account_roster=roster_on,roster_subjects=roster_subjects,roster_active=roster_active)
        from cj_api.runtime_worker_bindings import RuntimeWorkerBindings
        from cj_api.runtime_rpc import runtime_socket
        from cj_api.tool_evidence import ToolEvidence
        bindings=RuntimeWorkerBindings(runtime_manifest,runtime,services,tools,confirmation_signer=lio_confirmation)
        evidence=ToolEvidence.load(bindings.evidence_manifest,runtime.demo_subjects,runtime_selection=bindings.selects)
        bindings.attach_evidence(evidence)
        if tool_evidence is not None:
            from cj_api.runtime_evidence_windows import EvidenceWindows
            tools.tool_evidence=EvidenceWindows(evidence,tool_evidence)
        with runtime_socket(bindings,Path('/run/g2c-demo/runtime.sock')):
            return _worker_loop(runtime,services,tools,database,lio_confirmation,bindings,
                                account_roster=roster_on,roster_subjects=roster_subjects,roster_active=roster_active)
    finally:
        public_guard.uninstall_worker_hooks()


def _run_once_isolating(run_once,*args,**kwargs):
    """CJ_WORKER_ISOLATE_SCOPE_FAILURES: one account's failed run keeps the worker (and every other account) available."""
    from cj_api.worker_concurrency import ScopeFailure
    try:return run_once(*args,**kwargs)
    except ScopeFailure as failure:
        print('ALERT scope_failure error_type='+str(failure),file=sys.stderr,flush=True)
        return failure.results


def idle_backoff_cap():
    """CJ_WORKER_IDLE_BACKOFF_SECONDS: longest idle wait between worker rounds, integer 1-5 (default 1 = a fixed 1s as before)."""
    value=os.environ.get('CJ_WORKER_IDLE_BACKOFF_SECONDS','1')
    if re.fullmatch('[1-5]',value) is None:raise ValueError('explicit idle backoff seconds 1-5 required')
    return int(value)


def idle_sleep(previous,had_work,cap):
    """Next wait: 1s after any round with work; otherwise double the previous wait up to ``cap`` (cap 1 is always 1s)."""
    if had_work or cap<=1:return 1
    return min(cap,max(1,previous)*2)


def install_lio_trace(database,runtime,*,roster_subjects=None):
    """#2646: the RUN trace writer on the worker's runtime database. It records nothing until CJ_LIO_TRACE=1 names an
    account; its thread deletes rows past their 30 days once an hour either way, through one invited account's
    runtime connection (the delete policy lets any account remove expired rows), off the worker loop."""
    import cj_trace
    subjects=getattr(runtime,'subjects',None)
    purge_scope=scope_for(ISSUER,sorted(subjects)[0]) if subjects else None
    if purge_scope is None and roster_subjects is not None:
        listed=roster_subjects()
        purge_scope=scope_for(ISSUER,listed[0]) if listed else None
    sink=cj_trace.PgSink(database,purge_scope=purge_scope)
    cj_trace.install(sink,lambda subject:scope_for(ISSUER,subject))
    sink.start()


def _worker_kb_warmup_needed(environ=None):
    """True when any worker KB switch is active so cold-start pre-warming prevents multi-thread RSS spikes (RT-27)."""
    env=os.environ if environ is None else environ
    return (
        env.get('CJ_LIO_DOMAIN_KB_ENABLED')=='on'
        or env.get('CJ_LIO_HARNESS_KB_TOOLS')=='1'
        or env.get('CJ_LIO_HARNESS_KB_VERIFY')=='1'
    )


def _warmup_worker_domain_kb(*,timeout_seconds=WORKER_KB_WARMUP_TIMEOUT_SECONDS,warmup_fn=None):
    """Pre-warm the single-flight domain KB before run_once accepts traffic, with a safety timeout (RT-27).

    Runs inside `worker_pulse()` so the worker heartbeat stays fresh (< 15s API gate) during cold disk I/O.
    If the bounded wait expires, the single-flight daemon thread keeps running so arriving worker threads
    join that single in-flight build instead of triggering duplicate corpus loads. Never crashes the worker.
    """
    if not _worker_kb_warmup_needed():
        return 'skipped'
    if warmup_fn is None:
        from cj_api.domain_knowledge import warmup_domain_kb
        warmup_fn=warmup_domain_kb
    done=threading.Event()
    outcome={'info':None,'error':None}

    def _run_warmup():
        try:
            outcome['info']=warmup_fn()
        except Exception as exc:
            outcome['error']=exc
        finally:
            done.set()

    _mark_worker_progress()
    thread=threading.Thread(target=_run_warmup,name='g2c-worker-kb-warmup',daemon=True)
    thread.start()
    finished=done.wait(timeout=max(0.0,float(timeout_seconds)))
    _mark_worker_progress()
    if not finished:
        print(f'ALERT worker_kb_warmup_timeout timeout_s={float(timeout_seconds):.1f}',file=sys.stderr,flush=True)
        return 'timeout'
    if outcome['error'] is not None:
        print(f'ALERT worker_kb_warmup_failed error_type={type(outcome["error"]).__name__}',file=sys.stderr,flush=True)
        return 'failed'
    info=outcome['info'] or {}
    print(
        'WORKER_KB_WARMUP status=ok'
        f' entries={info.get("entries",0)}'
        f' domains={info.get("domains",0)}'
        f' corpus_sha16={info.get("corpus_sha16","-")}'
        f' elapsed_ms={info.get("elapsed_ms",0)}',
        file=sys.stderr,flush=True,
    )
    return 'ok'


def _worker_loop(runtime,services,tools,database,lio_confirmation,bindings=None,*,smoke_capture=None,simulator=None,account_roster=False,roster_subjects=None,roster_active=None):
    from cj_api.rejected_intake_capture import RejectedIntakeSink,use_rejected_intake_sink
    rejected=RejectedIntakeSink('/rejected-intakes')
    rejected.prune()
    idle_cap=idle_backoff_cap();pause=1
    kb_warmed=False
    # #2239 CJ_WORKER_DELIVERY_NOTIFY=1: a quiet, healthy pass waits for a delivery notification (or the
    # 30 s fallback scan) on its own LISTEN connection instead of the paced sleep; absent or 0 keeps the paced
    # sleep exactly as before.
    # #2438: switched on but no connection details (not a Postgres runtime) is reported once, not silent; the worker
    # keeps the paced sleep, as with a listener that cannot connect, rather than refusing to start.
    from . import delivery_listener
    # #2486: with a listener, the pass also checks accounts on several pooled connections at once and, right after a
    # notification, the recently active accounts first (run_worker.DeliveryScan); without one, run_once's scan is unchanged.
    listener=None;scan=None;fallback_schedule=None;idle_metrics=None
    adaptive_notify=delivery_listener.adaptive_backoff_enabled()
    if delivery_listener.enabled():
        if getattr(database,'conninfo',None) is None:delivery_listener.alert_unavailable()
        else:
            listener=(delivery_listener.DeliveryListener(
                          database.conninfo,
                          reconnect_backoff=True,
                          trusted_seconds=delivery_listener.ADAPTIVE_TRUSTED_SECONDS,
                      )
                      if adaptive_notify else delivery_listener.DeliveryListener(database.conninfo))
            scan=run_worker.DeliveryScan()
            if adaptive_notify:
                fallback_schedule=delivery_listener.ExponentialBackoff()
                idle_metrics=delivery_listener.IdleScanMetrics()
    while True:
        component='deployment_gate';status='unavailable';outcomes=[]
        try:
            _runtime_gate(database,runtime)
            rejected.prune()
            _mark_worker_progress()
            with use_rejected_intake_sink(rejected),worker_pulse(), \
                    (nullcontext() if simulator is None else simulator.execution_lock):
                if not kb_warmed:
                    _warmup_worker_domain_kb()
                    kb_warmed=True
                outcomes=_run_once_isolating(run_worker.run_once,database,services.model,runtime.auth,tools_configuration=tools,real_services=services,account_admission=True,
                    hk_beta_b_run_credential=True,
                    hk_assembly_scopes=frozenset(scope_for(ISSUER,subject) for subject in runtime.assembly_subjects),
                    hk_demo_scopes=frozenset(scope_for(ISSUER,subject) for subject in runtime.demo_subjects),
                    lio_confirmation=lio_confirmation,
                    hk_assembly_run_credential_scopes=frozenset(
                        scope_for(ISSUER,subject) for subject in runtime.assembly_run_credential_subjects),
                    memory_configuration_for_scope=None if runtime.memory_runtime is None else runtime.memory_configuration_for_scope,
                    runtime_registrations_for_run=None if bindings is None else bindings.registrations,
                    runtime_reflection=None if bindings is None else bindings.reflection,
                    runtime_exit_observer_for_run=None if bindings is None else bindings.exit_observer,
                    delivery_scan=scan,
                    on_progress=_mark_worker_progress,
                    account_roster=account_roster,
                    roster_subjects=roster_subjects,
                    roster_active=roster_active)
                _mark_worker_progress()
                if simulator is not None:simulator.completed(outcomes)
            if smoke_capture is not None:
                from cj_usage.metered_exit import BudgetUnknown
                try:smoke_capture.completed(outcomes)
                except (OSError,ValueError,BudgetUnknown):
                    # A missing witness blocks the smoke verdict. It must not
                    # rewrite a terminal RUN or disrupt unrelated App users.
                    print('ALERT app_smoke_producer_witness_unavailable',file=sys.stderr,flush=True)
            for outcome in outcomes:
                if outcome.status in ('unknown','failed'):
                    print('ALERT run_'+outcome.status+' run_id='+outcome.run_id,file=sys.stderr,flush=True)
            component='worker';status='ready'
        except psycopg.Error:
            component='database'
            if simulator is not None:simulator.worker_unavailable()
        except (OSError,ValueError,CompositionUnavailable):
            if simulator is not None:simulator.worker_unavailable()
        if status!='ready':print('ALERT '+component+'_unavailable',file=sys.stderr,flush=True)
        path=heartbeat();temporary=path.with_suffix('.tmp')
        temporary.write_text(json.dumps(dict(at=time.time(),component=component,status=status)));temporary.replace(path)
        pause=idle_sleep(pause,bool(outcomes),idle_cap) if status=='ready' else 1
        if fallback_schedule is not None and (outcomes or status!='ready'):
            fallback_schedule.reset()
        if _WORKER_REEXEC.is_set():_worker_reexec_if_valid()
        # #2486: after a recent-accounts-first pass the next one must check everybody; do not wait for a notification.
        if listener is not None and status=='ready' and not outcomes and not scan.full_next:
            # #2239: a wait that ended without a notification makes the next pass a one-at-a-time safety-net check.
            wait_kwargs=dict(beat=_beat_ready,stop=_WORKER_REEXEC.is_set)
            if fallback_schedule is not None:
                wait_kwargs['fallback_schedule']=fallback_schedule
                wait_kwargs['metrics']=idle_metrics
            if delivery_listener.idle_wait(listener,pause,**wait_kwargs)=='notified':
                scan.woken()
            else:scan.quiet()
        else:time.sleep(pause)


def require_frozen_supabase_schema(connection,migrations):
    """HK moved to its own PG and froze the Supabase source (local_postgres.freeze_supabase).

    No later image may migrate it: a migration the source does not already have fails closed
    here instead of running there (e.g. 0058 would create a login role that the freeze never
    covered). With nothing pending, startup continues unchanged.
    """
    done=set(migrate.applied(connection))
    if any(item['version'] not in done for item in migrations):
        raise ValueError('supabase_source_frozen_pending_migrations')


def initialize(runtime):
    with checkpoint.operator() as (connection,_):
        if local_database_target():
            checkpoint.require_release(connection,control())
            return
        if (control()/'release.json').exists():checkpoint.require_release(connection,control())
        migrations=migrate.load()
        require_frozen_supabase_schema(connection,migrations)
        migrate.up(connection,migrations,checkpoint.versions()[-1])
    def seed(connection):
        with connection.transaction():
            for subject in run_worker.invited_subjects(runtime.auth):provision_budget_connection(connection,runtime.context,subject)
    checkpoint.bootstrap(control(),seed)


def api_processes():
    """CJ_API_PROCESSES: API processes sharing one listening socket (default 1 = the single process as before)."""
    value=os.environ.get('CJ_API_PROCESSES','1')
    if re.fullmatch('[1-4]',value) is None:raise ValueError('explicit API process count 1-4 required')
    return int(value)


def prefork(count,child,*,terminate_after=10,reload=None,ready_timeout=120,drain_timeout=30):
    """Run ``child(index)`` in ``count`` forked processes and supervise them: when any exits, stop the rest.

    The container restart policy then restarts the whole API, as it does for the single process. SIGTERM/SIGINT
    reach the children, so ``docker stop`` drains them. Returns the exit status for the parent.

    ``reload`` (CJ_HOT_SWITCHES=1 only): on SIGHUP the parent calls it (it updates os.environ), then replaces the
    children one at a time. Each replacement signals over a pipe once it is about to serve; only then is one old
    child asked to stop (SIGTERM, uvicorn drains it). A replacement that does not get there in ``ready_timeout``
    is stopped and the remaining old children keep serving. Without ``reload`` nothing here changed.
    """
    import signal
    children={}
    def spawn(index,ready=None):
        pid=os.fork()
        if pid==0:
            global _READY_FD
            signal.signal(signal.SIGTERM,signal.SIG_DFL);signal.signal(signal.SIGINT,signal.SIG_DFL)
            if reload is not None:signal.signal(signal.SIGHUP,signal.SIG_IGN)
            if ready is not None:os.close(ready[0]);_READY_FD=ready[1]
            try:child(index);os._exit(0)
            except SystemExit as exit_request:os._exit(exit_request.code if isinstance(exit_request.code,int) else 1)
            except BaseException:os._exit(1)
        return pid
    for index in range(count):
        children[spawn(index)]=index
    stopping=[]
    def forward(signum,frame):
        stopping.append(signum)
        for pid in children:
            try:os.kill(pid,signal.SIGTERM)
            except ProcessLookupError:pass
    signal.signal(signal.SIGTERM,forward);signal.signal(signal.SIGINT,forward)
    status=0
    if reload is None:
        while children:
            try:pid,raw=os.wait()
            except InterruptedError:continue
            except ChildProcessError:break
            children.pop(pid,None)
            code=os.waitstatus_to_exitcode(raw)
            if not stopping:
                status=code or 1   # an unrequested exit is a failure even when the child said 0
                forward(signal.SIGTERM,None)
        return 0 if stopping and status==0 else status
    import select
    requested=[]
    signal.signal(signal.SIGHUP,lambda signum,frame:requested.append(signum))
    def stop(pid,timeout):
        try:os.kill(pid,signal.SIGTERM)
        except ProcessLookupError:pass
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if os.waitpid(pid,os.WNOHANG)[0]==pid:return
            time.sleep(0.05)
        try:os.kill(pid,signal.SIGKILL)
        except ProcessLookupError:pass
        os.waitpid(pid,0)
    def roll(generation):
        try:values=reload()
        except (OSError,ValueError):
            print('ALERT beta_api_hot_switches_refused',file=sys.stderr,flush=True);return
        for old,index in list(children.items()):
            if stopping:return
            read_end,write_end=os.pipe()
            new=spawn(f'{index}g{generation}',(read_end,write_end));os.close(write_end)
            ready=False;deadline=time.monotonic()+ready_timeout
            while not stopping and time.monotonic()<deadline and not ready:
                if os.waitpid(new,os.WNOHANG)[0]==new:new=None;break
                ready=bool(select.select([read_end],[],[],0.2)[0]) and os.read(read_end,1)==b'1'
            os.close(read_end)
            if not ready:
                if new is not None:stop(new,terminate_after)
                print('ALERT beta_api_hot_switches_child_unready',file=sys.stderr,flush=True);return
            children[new]=children.pop(old);stop(old,drain_timeout)
        print('API_HOT_SWITCHES '+values,file=sys.stderr,flush=True)
    generation=0
    while children:
        if requested and not stopping:
            requested.clear();generation+=1;roll(generation);continue
        try:pid,raw=os.waitpid(-1,os.WNOHANG)
        except ChildProcessError:break
        if pid==0:time.sleep(0.2);continue
        if pid not in children:continue
        children.pop(pid,None)
        code=os.waitstatus_to_exitcode(raw)
        if not stopping:
            status=code or 1
            forward(signal.SIGTERM,None)
    return 0 if stopping and status==0 else status


_READY_FD=None


def notify_ready():
    """Tell a reloading parent that this API child is about to serve (no-op outside a hot-switch reload)."""
    global _READY_FD
    if _READY_FD is not None:
        try:os.write(_READY_FD,b'1')
        finally:os.close(_READY_FD);_READY_FD=None


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['migrate','api','worker'])
    parser.add_argument('--tool-evidence-manifest',type=Path)
    parser.add_argument('--runtime-manifest',type=Path)
    parser.add_argument('--app-smoke-manifest',type=Path)
    parser.add_argument('--app-smoke-api-manifest',type=Path)
    parser.add_argument('--simulator-manifest',type=Path)
    parser.add_argument('--start-simulator',action='store_true')
    args=parser.parse_args();runtime=None
    if args.simulator_manifest is not None and (args.command!='worker' or args.runtime_manifest is not None
            or args.app_smoke_manifest is not None or args.tool_evidence_manifest is not None
            or args.app_smoke_api_manifest is not None):
        parser.error('native simulator is an exclusive worker composition')
    if args.start_simulator and args.simulator_manifest is None:
        parser.error('starting the simulator requires its owned manifest')
    if args.tool_evidence_manifest is not None and args.command!='worker':
        parser.error('tool evidence is available only on the existing synthetic worker')
    if args.runtime_manifest is not None and args.command!='worker':
        parser.error('runtime composition is available only on the existing synthetic worker')
    if args.app_smoke_manifest is not None and (args.command!='worker' or args.runtime_manifest is not None
                                               or args.tool_evidence_manifest is not None):
        parser.error('App smoke capture is an exclusive worker composition')
    if args.app_smoke_api_manifest is not None and args.command!='api':
        parser.error('App HTTP capture is available only on the API')
    boot=dict(os.environ)
    try:
        load_secret_environment(args.command)
        hot=args.command in ('api','worker') and hot_switches.enabled()
        if hot:
            print(args.command.upper()+'_HOT_SWITCHES '+hot_switches.summary(hot_switches.apply(args.command)),file=sys.stderr,flush=True)
        if args.command=='api' and api_processes()>1:
            import socket
            sock=socket.create_server(('0.0.0.0',8765),backlog=2048);sock.set_inheritable(True)
            def child(index):
                global _API_SOCKET
                _API_SOCKET=sock;_run(args,slot=index)
            reload=(lambda:hot_switches.summary(hot_switches.apply('api'))) if hot else None
            raise SystemExit(prefork(api_processes(),child,reload=reload))
        if hot:
            import signal
            if args.command=='worker':signal.signal(signal.SIGHUP,lambda signum,frame:_WORKER_REEXEC.set())
            else:signal.signal(signal.SIGHUP,lambda signum,frame:print('ALERT beta_api_hot_switches_need_two_processes',file=sys.stderr,flush=True))
        _run(args)
    except WorkerReexec:
        os.execve(sys.executable,[sys.executable,'-B','-m','deploy.hk.entrypoint',*sys.argv[1:]],boot)
    except (OSError,ValueError,KeyError,CompositionUnavailable,psycopg.Error):
        print('ALERT beta_startup_configuration_or_database_unavailable',file=sys.stderr)
        raise SystemExit(1) from None


def _beat_ready():
    """Keep the ready heartbeat fresh during a long notification wait (the API gate wants one < 15 s old)."""
    _mark_worker_progress()
    path=heartbeat();temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(dict(at=time.time(),component='worker',status='ready')));temporary.replace(path)


class WorkerReexec(Exception):
    """Raised between worker passes after SIGHUP: unwinds every worker context, then main() re-executes."""


_WORKER_REEXEC=threading.Event()


def _worker_reexec_if_valid():
    """Re-execute only when the new process would start: a refused file keeps this worker as it is."""
    _WORKER_REEXEC.clear()
    try:hot_switches.check('worker')
    except (OSError,ValueError):
        print('ALERT beta_worker_hot_switches_refused',file=sys.stderr,flush=True);return
    raise WorkerReexec


_API_SOCKET=None


def _run(args,*,slot=None):
    runtime=None
    try:
        audit=logging.getLogger('cj_usage.audit');audit.setLevel(logging.INFO)
        audit.addHandler(logging.StreamHandler(sys.stderr));audit.propagate=False
        if args.command in ('api','worker'):
            # LIO_ lines also go to the host-mounted /lio-log store, kept across cutovers (#1828).
            from .lio_log import install as install_lio_log
            install_lio_log(args.command)
        runtime=Runtime.load('/tmp/g2c-beta' if slot is None else f'/tmp/g2c-beta-{slot}',worker=args.command=='worker')
        if args.command=='worker':
            from cj_api.tool_evidence import ToolEvidence
            evidence=(None if args.tool_evidence_manifest is None else
                      ToolEvidence.load(args.tool_evidence_manifest,runtime.demo_subjects))
            worker(runtime,tool_evidence=evidence,runtime_manifest=args.runtime_manifest,app_smoke_manifest=args.app_smoke_manifest,
                   simulator_manifest=args.simulator_manifest,start_simulator=args.start_simulator)
        elif args.command=='api':api(runtime,app_smoke_api_manifest=args.app_smoke_api_manifest,sock=_API_SOCKET)
        else:initialize(runtime)
    except (OSError,ValueError,KeyError,CompositionUnavailable,psycopg.Error):
        print('ALERT beta_startup_configuration_or_database_unavailable',file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        if runtime is not None:runtime.close()


if __name__=='__main__':main()
