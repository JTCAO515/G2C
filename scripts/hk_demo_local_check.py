"""Private PostgreSQL and real JWT/Unix socket; no external model or account."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager,redirect_stdout
from datetime import datetime,timedelta,timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import psycopg
import psycopg.sql
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,NoEncryption,PrivateFormat,PublicFormat
from fastapi.testclient import TestClient
from cj_api.local_app import ISSUER,LocalDatabase,create_local_app,scope_for
from cj_api.supabase_test_database import discard_session
from cj_api.local_worker_context import checker_for
from cj_agent.provider import FakeProvider, ProviderFailed, ProviderUnknown
from cj_api.local_run_context import load_run_context
from cj_memory.typed_runtime import TypedRuntimeConfiguration
from cj_message.travel import ABI
from deploy.hk import checkpoint,configuration,demo_accounts,demo_login,demo_quota,demo_schema,entrypoint,formal_signin,schema,schema_chain,staging
from deploy.hk.configuration import Runtime,beta_subjects,demo_chain,demo_later_periods,demo_periods
from cj_run.step_usage import ledger_scope_for
from cj_usage.authorization_budget import DEADLINE,DEMO_DEADLINE,DEMO_FIRST_END
ORIGINAL_NOW=int(DEADLINE.timestamp())-3600  # a moment inside the original Meter period, whatever today's date is
import dev_auth
import local_run_context
import migrate
import pg_suites
import run_worker

SUBJECT='m4-synthetic-demo-0123456789ab'
CODE='D1-0123456789ab.'+'x'*22
NEW_CODE='D1-0123456789ab.'+'y'*22


def digest(code):return hashlib.sha256(code.encode('ascii')).hexdigest()


def fill_daily_questions(post_question,post_limit,day_counts,question_day):
    """Fill one actual server day; a real midnight is not a quota failure.

    Keep every admitted original. Only a recorded new day permits another
    bounded day cohort; a same-day acceptance still hits the original 429
    assertion. No production clock, counter or admitted day is rewritten.
    """
    day,counts=day_counts()
    assert sum(counts.values())==4,'the four original dialogue questions must remain'
    receipts=[]
    def rollover(response,mid,expected_day):
        if response.status_code!=200:return False
        assert response.json()['receipt']['message_id']==mid
        admitted=question_day(mid)
        if admitted is None or admitted==expected_day:return False
        current,actual=day_counts()
        assert max(actual.values())<=400,'native day admitted more than 400 questions'
        return admitted==current
    for cohort in range(2):
        if cohort:day,counts=day_counts()
        assert max(counts.values())<=400,'native day admitted more than 400 questions'
        for _ in range(400-counts.get(day,0)):
            number=len(receipts)+1;response=post_question(number)
            assert response.status_code==200,(number,response.status_code,response.text)
            receipts.append(response.json()['receipt'])
        current,counts=day_counts()
        assert max(counts.values())<=400,'native day admitted more than 400 questions'
        if current!=day:continue
        assert counts[day]==400,'actual tested day must contain 400 originals'
        mid='daily-limit-'+str(cohort)
        limited=post_limit('demo',mid)
        if rollover(limited,mid,day):continue
        assert limited.status_code==429 and limited.json()['error']['code']=='DEMO_DAILY_LIMIT',limited.text
        mid='lio-limit-'+str(cohort)
        lio_limited=post_limit('lio',mid)
        if rollover(lio_limited,mid,day):continue
        assert lio_limited.status_code==429 and lio_limited.json()=={'failure':'quota'}
        return receipts,day
    raise AssertionError('quota fixture crossed more than one native day before completing its checks')


def quota_fixture(root,env):
    """Seed old owner ledgers, including a held original, under the real operator."""
    from cj_usage.codec import decode, encode
    from cj_usage.core import Attempt, Blocked, Command, Meter, Run
    from cj_usage.postgres import PostgresRepository

    now=ORIGINAL_NOW
    other='m4-synthetic-local-quota-control'
    context_path=root/'quota-context.json'
    raw=json.dumps(dict(version='CJ-LOCAL-RUN@2',current=dict(meter=dict(unit='provider_call',budget=80,
        period_start=int(DEADLINE.timestamp())-30*86400,period_end=int(DEADLINE.timestamp()),max_steps=8,max_tools=2,max_output=60000,max_seconds=600),
        output_limits=dict(model=4000,tool=2000,memory=1000)),history=[]))
    context_path.write_text(raw)
    context=load_run_context(context_path,require_active=False)
    _,following=demo_periods(context,now)
    env.update(CJ_BETA_RUN_CONTEXT_JSON=raw,CJ_BETA_SUBJECTS_JSON=json.dumps([SUBJECT,other]),
               CJ_BETA_DEMO_SUBJECTS_JSON=json.dumps([SUBJECT]))
    keys=[ledger_scope_for(scope_for(ISSUER,subject),period.current.meter)
          for period,subjects in ((context,(SUBJECT,other)),(following,(SUBJECT,)))
          for subject in subjects]

    def initialize(db):
        for subject in (SUBJECT,other):
            local_run_context.provision_budget_connection(db,context,subject)
        local_run_context.provision_budget_connection(db,following,SUBJECT)
        original=decode(db.execute('SELECT ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',(keys[0],)).fetchone()[0])
        original.attempts['original-attempt']=Attempt(
            Command('original-attempt','original-operation','original-run','model','a'*64,80,100),state='unknown')
        original.runs['original-run']=Run(now,steps=1)
        original.last_clock=now
        assert Meter.exposure(original)==80
        db.execute('UPDATE cj_usage_ledger_candidate SET revision=3,ledger=%s::jsonb WHERE scope_id=%s',
                   (encode(original),keys[0]))

    def snapshot(db):
        return db.execute('SELECT scope_id,revision,ledger FROM cj_usage_ledger_candidate '
                          'WHERE scope_id=ANY(%s) ORDER BY scope_id',(keys,)).fetchall()

    def negative(db):
        prior=snapshot(db)
        try:
            with db.transaction():
                db.execute('DELETE FROM cj_usage_ledger_candidate WHERE scope_id=%s',(keys[-1],))
                with patch.object(demo_quota,'time',SimpleNamespace(time=lambda:ORIGINAL_NOW)):demo_quota.upgrade(db)
        except ValueError as exc:
            assert 'original HK synthetic quota ledger unavailable' in str(exc)
        else:
            raise AssertionError('missing ledger was provisioned by quota upgrade')
        assert snapshot(db)==prior

    def reserve_after_upgrade(conninfo):
        repository=PostgresRepository(lambda:psycopg.connect(**conninfo),keys[0])
        with repository.transaction() as ledger:
            assert Meter.exposure(ledger)==80
            meter=Meter(repository,ledger.config,lambda:now)
        meter.reserve(Command('new-attempt','new-operation','new-run','model','b'*64,720,100))
        try:
            meter.reserve(Command('over-cap','over-operation','new-run','model','c'*64,1,100))
        except Blocked as exc:
            assert exc.reason=='limit_exceeded'
        else:
            raise AssertionError('quota upgrade exceeded 800 provider calls')

    return initialize,snapshot,negative,reserve_after_upgrade


def check_quota_resume(control,backups,operator,conninfo,schema_root):
    destination=backups/'demo-schema52'
    marker=control/'demo-schema52.json'
    database=SimpleNamespace(_open_runtime_connection=lambda:psycopg.connect(**conninfo))
    release=checkpoint.verified(control/'release.json')
    prior_latest=dict(version='g2c-beta-latest.1',dump_sha256='a'*64,lineage=release['lineage'],consumed=True)
    checkpoint.atomic(control/'latest.json',prior_latest)
    checkpoint.atomic(control/'release.json',dict(release,checkpoint=prior_latest['dump_sha256']),public=True)

    def gate(budget, *, ready, changed_roster=False, changed_policy=False):
        subjects,demo=beta_subjects()
        raw=json.loads(os.environ['CJ_BETA_RUN_CONTEXT_JSON'])
        raw['current']['meter']['budget']=budget
        if changed_policy:
            raw['current']['meter']['max_steps']+=1
        context_path=control.parent/'runtime-quota.json'
        context_path.write_text(json.dumps(raw))
        runtime=SimpleNamespace(subjects=set(subjects)-demo if changed_roster else subjects,
            demo_subjects=frozenset() if changed_roster else demo,context_path=context_path,
            context=SimpleNamespace(current=SimpleNamespace(meter=SimpleNamespace(budget=budget))))
        try:
            entrypoint._runtime_gate(database,runtime)
        except ValueError as exc:
            assert not ready and str(exc) in ('HK Demo quota cutover incomplete','beta_database_not_released')
        else:
            assert ready

    def fail_export(path,*args,**kwargs):
        path.mkdir(mode=0o700)
        (path/'database.dump').write_bytes(b'partial fixture')
        raise OSError('synthetic export interruption')

    marker.with_suffix('.tmp').write_bytes(b'partial intent fixture')
    with patch.object(demo_schema,'_migrate_quota_schema',side_effect=OSError('synthetic transaction rollback')):
        try:
            demo_schema.upgrade(control,backups,target=52,schema_root=schema_root)
        except OSError as exc:
            assert str(exc)=='synthetic transaction rollback'
        else:
            raise AssertionError('synthetic transaction rollback was hidden')
    assert checkpoint.verified(marker)['state']=='INTENT'
    with operator() as (db,_):
        assert migrate.applied(db)[-1]==51
    initial_tmp,=control.glob('demo-schema52.tmp.unpublished-*')
    assert initial_tmp.read_bytes()==b'partial intent fixture'

    with patch.object(checkpoint,'export',side_effect=fail_export):
        try:
            demo_schema.resume_quota(control,backups,schema_root=schema_root)
        except OSError as exc:
            assert str(exc)=='synthetic export interruption'
        else:
            raise AssertionError('synthetic export interruption was hidden')
    assert checkpoint.verified(marker)['state']=='INTENT'
    gate(800,ready=False)
    gate(800,ready=False,changed_roster=True)
    with operator() as (db,_):
        try:
            with db.transaction():
                migrate.down(db,migrate.load(),51)
        except psycopg.errors.RaiseException as exc:
            assert 'Applied HK quota upgrade requires forward recovery' in str(exc)
        else:
            raise AssertionError('applied quota transition was downgraded')

    atomic=checkpoint.atomic
    for name in ('latest','release'):
        def interrupt_publication(path,value,**kwargs):
            if path.name==f'{name}.json':
                path.with_suffix('.tmp').write_bytes(name.encode('ascii'))
                raise OSError(f'synthetic {name} interruption')
            atomic(path,value,**kwargs)

        with patch.object(checkpoint,'atomic',side_effect=interrupt_publication):
            try:
                demo_schema.resume_quota(control,backups,schema_root=schema_root)
            except OSError as exc:
                assert str(exc)==f'synthetic {name} interruption'
            else:
                raise AssertionError('synthetic publication interruption was hidden')
        if name=='latest':
            assert checkpoint.verified(control/'latest.json')==prior_latest
        gate(800,ready=False)
    preserved,=backups.glob('demo-schema52.unpublished-*')
    assert (preserved/'database.dump').read_bytes()==b'partial fixture'
    assert (destination/'manifest.json').exists() and checkpoint.verified(marker)['state']=='INTENT'
    gate(800,ready=False)
    with patch.object(demo_schema,'_complete',side_effect=OSError('synthetic marker interruption')):
        try:
            demo_schema.resume_quota(control,backups,schema_root=schema_root)
        except OSError as exc:
            assert str(exc)=='synthetic marker interruption'
        else:
            raise AssertionError('synthetic marker interruption was hidden')
    release_tmp,=control.glob('release.tmp.unpublished-*')
    latest_tmp,=control.glob('latest.tmp.unpublished-*')
    assert release_tmp.read_bytes()==b'release' and latest_tmp.read_bytes()==b'latest'
    marker.with_suffix('.tmp').write_bytes(b'partial marker fixture')
    with patch.object(checkpoint,'export',side_effect=AssertionError('a published backup was repeated')):
        demo_schema.resume_quota(control,backups,schema_root=schema_root)
    assert {p.read_bytes() for p in control.glob('demo-schema52.tmp.unpublished-*')}=={
        b'partial marker fixture',b'partial intent fixture'}
    gate(80,ready=False)
    gate(800,ready=True)
    gate(800,ready=True,changed_roster=True)
    gate(800,ready=False,changed_policy=True)
    print('PASS original quota recovery, readied only with matching 800 configuration and no downgrade')


def chained(target):
    """Targets built on the 52 quota, 53 wire-origin, ... anchors: 53-55, the 59 chain and every later step."""
    return target in (53,54,55) or target>=59


AUTOSAVE_DOWN_REFUSED=[]


def clear_autosave_audit(db):
    """Inside a rolled-back check transaction only: 0061 down refuses while Trip origin/commit/withdrawal rows exist.
    When such rows are present this first proves that refusal on the real migration (coordinator
    2026-11-27: clearing must not hide the new protection), then clears them so the older down scripts
    below it reach their own original-data refusal, which is what these checks assert."""
    db.execute("UPDATE public.cj_message_scope SET demo_invite_expires_at='2027-01-01T00:00:00+08:00'::timestamptz WHERE demo_invite_expires_at>'2027-01-01T00:00:00+08:00'::timestamptz")  # 0062 down refuses an invitation ending after the old 2027-01-01 bound
    if db.execute("SELECT to_regclass('public.cj_journey')").fetchone()[0] is not None:
        journey=('cj_trip_ops_basis','cj_trip_ops_proposal','cj_journey_wish','cj_journey')  # 0068, FK order
        if any(db.execute(f'SELECT count(*) FROM public.{table}').fetchone()[0] for table in journey):
            try:  # same rule as 0061 below: prove 0068 down refuses before clearing (#2644)
                with db.transaction():migrate.down(db,migrate.load(),67)
            except psycopg.errors.RaiseException as exc:
                assert 'journey down refused: retained private data' in str(exc)
            else:raise AssertionError('0068 down dropped journeys or the operations basis')
            assert migrate.applied(db)[-1]>=68
            for table in journey:
                db.execute(f'DELETE FROM public.{table}')
    if db.execute("SELECT to_regclass('public.cj_signin_pool')").fetchone()[0] is not None:
        signin=('cj_signin_revocation','cj_signin_challenge','cj_signin_identity','cj_signin_pool')
        if db.execute("SELECT to_regclass('public.cj_signin_password')").fetchone()[0] is not None:
            signin=('cj_signin_password',)+signin  # 0065: references the pool, cleared first
        if db.execute("SELECT to_regclass('public.cj_signin_staff_audit')").fetchone()[0] is not None:
            signin=('cj_signin_staff_audit',)+signin  # 0066: references the pool, cleared first
        if db.execute("SELECT to_regclass('public.cj_account')").fetchone()[0] is not None:
            signin=('cj_account',)+signin  # 0081: non-empty cj_account refuses down/0081
        if any(db.execute(f'SELECT count(*) FROM public.{table}').fetchone()[0] for table in signin):
            try:  # same rule as 0061 below: prove 0063 down refuses before clearing (#1883)
                with db.transaction():migrate.down(db,migrate.load(),62)
            except psycopg.errors.RaiseException as exc:
                assert any(f'{name} down refused' in str(exc) for name in ('formal_signin','signin_password','signin_admin','signin_admin_actions','cj_account_roster'))
            else:raise AssertionError('0063/0065 down dropped formal sign-in records or pool accounts')
            assert migrate.applied(db)[-1]>=63
            for table in signin:
                db.execute(f'DELETE FROM public.{table}')
            # pool accounts carry no invitation digest; older down scripts expect one on every Demo row
            db.execute("UPDATE public.cj_message_scope SET demo_invite_digest=encode(sha256(convert_to(scope,'UTF8')),'hex') "
                       "WHERE demo_invite_digest IS NULL AND demo_invite_expires_at IS NOT NULL")
    if db.execute("SELECT to_regclass('public.cj_trip_commit_time')").fetchone()[0] is not None:
        tables=('cj_trip_withdrawal','cj_trip_commit_time','cj_trip_item_tombstone','cj_trip_item_origin')
        if any(db.execute(f'SELECT count(*) FROM public.{table}').fetchone()[0] for table in tables):
            try:
                with db.transaction():migrate.down(db,migrate.load(),60)
            except psycopg.errors.RaiseException as exc:
                assert 'trip_autosave down refused: retained private data' in str(exc)
            else:raise AssertionError('0061 down dropped retained Trip origin or commit records')
            assert migrate.applied(db)[-1]>=61
            AUTOSAVE_DOWN_REFUSED.append(True)
        for table in tables:
            db.execute(f'DELETE FROM public.{table}')


def after59_migrations(root,migrations):
    """The real chain through 0060 once main has it; until then a synthetic one-table 0060 for this check only."""
    if migrations[-1]['version']>=60:return migrations[:60]
    up,down=root/'0060_synthetic_after59.sql',root/'0060_synthetic_after59.down.sql'
    up.write_text('CREATE TABLE public.cj_synthetic_after59(id integer PRIMARY KEY);\n')
    down.write_text('DROP TABLE public.cj_synthetic_after59;\n')
    return migrations[:59]+[dict(version=60,name='synthetic_after59',file=str(up),down=str(down),
        sha256=hashlib.sha256(up.read_bytes()).hexdigest(),down_sha256=hashlib.sha256(down.read_bytes()).hexdigest())]


def check_schema53_resume(control,backups,operator,schema_root,*,target=53):
    """Interrupt the same real PG action before/after commit and publication."""
    anchor=f'demo-schema{target}'
    marker=control/(anchor+'.json')
    destination=backups/anchor
    resume={53:demo_schema.resume_schema53,54:demo_schema.resume_schema54,55:demo_schema.resume_schema55,
            59:demo_schema.resume_schema59}.get(target)
    if target>=demo_schema.FIRST_SINGLE:
        def resume(control,backups,*,schema_root):
            return demo_schema.resume_schema(control,backups,target=target,schema_root=schema_root)
    lineage=checkpoint.verified(control/'release.json')['lineage']
    original_quota=checkpoint.verified(control/'demo-schema52.json')
    step=step_program();stepped=target==step['TARGET']
    if stepped:
        # the step program's preflight (EXPECT), verbatim, at FROM
        assert json.loads(run_step_program(step['EXPECT'],control))==step['EXPECTED']
    context_path=control.parent/f'schema{target}-runtime.json'
    context_path.write_text(os.environ['CJ_BETA_RUN_CONTEXT_JSON'])
    runtime=SimpleNamespace(context_path=context_path,context=SimpleNamespace(
        current=SimpleNamespace(meter=SimpleNamespace(budget=800))))
    @contextmanager
    def connection():
        with operator() as (db,_):yield db
    database=SimpleNamespace(_open_runtime_connection=connection)
    def gate(ready):
        try:entrypoint._runtime_gate(database,runtime)
        except ValueError as exc:
            reasons=('beta_database_not_released','HK wire-origin cutover incomplete')
            if target>=54:reasons+=('HK exploration-origin cutover incomplete',)
            if target>=55:reasons+=('HK native4 accounting cutover incomplete',)
            if target>=59:reasons+=('HK service and chip cutover incomplete',)
            if target>=60:reasons+=tuple(f'HK schema{n} cutover incomplete' for n in schema_chain.signed_anchors(target))
            assert not ready and str(exc) in reasons
        else:assert ready
    for quota in (dict(state='INTENT',lineage=lineage),dict(state='COMPLETE',lineage='foreign')):
        checkpoint.atomic(control/'demo-schema52.json',quota)
        try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
        except ValueError as exc:assert 'complete original quota upgrade' in str(exc)
        else:raise AssertionError(f'schema{target} crossed an incomplete original quota release')
        assert not marker.exists() and not destination.exists()
        with operator() as (db,_):assert migrate.applied(db)==demo_schema._previous(target)
    checkpoint.atomic(control/'demo-schema52.json',original_quota)
    if target>=54:
        origin=control/'demo-schema53.json';original_origin=checkpoint.verified(origin)
        for value in (dict(state='INTENT',lineage=lineage),dict(state='COMPLETE',lineage='foreign')):
            checkpoint.atomic(origin,value)
            try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:assert 'complete original wire-origin upgrade' in str(exc)
            else:raise AssertionError('schema54 crossed an incomplete original wire-origin release')
            assert not marker.exists()and not destination.exists()
        checkpoint.atomic(origin,original_origin)
    if target>=55:
        exploration=control/'demo-schema54.json';original_exploration=checkpoint.verified(exploration)
        for value in (dict(state='INTENT',lineage=lineage),dict(state='COMPLETE',lineage='foreign')):
            checkpoint.atomic(exploration,value)
            try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:assert 'complete original exploration-origin upgrade' in str(exc)
            else:raise AssertionError('schema55 crossed incomplete original54 release')
            assert not marker.exists()and not destination.exists()
        checkpoint.atomic(exploration,original_exploration)
    if target>=59:
        native=control/'demo-schema55.json';original_native=checkpoint.verified(native)
        for value in (dict(state='INTENT',lineage=lineage),dict(state='COMPLETE',lineage='foreign')):
            checkpoint.atomic(native,value)
            try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:assert 'complete original native4 accounting upgrade' in str(exc)
            else:raise AssertionError(f'schema{target} crossed incomplete original55 release')
            assert not marker.exists()and not destination.exists()
            with operator() as (db,_):assert migrate.applied(db)==demo_schema._previous(target)
        checkpoint.atomic(native,original_native)
    for prior_target in demo_schema.prior_anchors(target):
        prior_marker=control/f'demo-schema{prior_target}.json';original_prior=checkpoint.verified(prior_marker)
        stale=[dict(original_prior,state='INTENT'),dict(original_prior,lineage='foreign')]
        if prior_target in schema_chain.CHAIN_FROM:stale.append({k:v for k,v in original_prior.items() if k!='from_version'})
        for value in stale:
            checkpoint.atomic(prior_marker,value)
            try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:assert f'complete original schema{prior_target} upgrade before schema{target}' in str(exc)
            else:raise AssertionError(f'schema{target} crossed incomplete original{prior_target} release')
            assert not marker.exists()and not destination.exists()
            with operator() as (db,_):assert migrate.applied(db)==demo_schema._previous(target)
        checkpoint.atomic(prior_marker,original_prior)
    real_up=migrate.up
    def partial_chain(db,migrations,version):
        # A chain fails after its first migrations committed inside the upgrade transaction (64, 65 of 64..67;
        # 68, 69 of 68..71).
        real_up(db,migrations,schema_chain.CHAIN_FROM[version]+2)
        assert migrate.applied(db)==list(range(1,schema_chain.CHAIN_FROM[version]+3))
        raise OSError('synthetic schema53 rollback')
    chain=target in schema_chain.CHAIN_FROM and target>=demo_schema.FIRST_SINGLE
    with patch.object(migrate,'up',side_effect=partial_chain if chain else OSError('synthetic schema53 rollback')):
        try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
        except OSError as exc:assert str(exc)=='synthetic schema53 rollback'
        else:raise AssertionError('schema53 rollback hidden')
    with operator() as (db,_):assert migrate.applied(db)==demo_schema._previous(target)
    assert checkpoint.verified(marker)['state']=='INTENT'
    if chain:
        # resume checks the chain start the INTENT recorded: none, or another version, is refused before any write
        intent=checkpoint.verified(marker);start=schema_chain.CHAIN_FROM[target]
        assert intent['from_version']==start
        for value in ({k:v for k,v in intent.items() if k!='from_version'},dict(intent,from_version=start-1)):
            checkpoint.atomic(marker,value)
            try:resume(control,backups,schema_root=schema_root)
            except ValueError as exc:assert str(exc)=='original wire-origin upgrade state unavailable'
            else:raise AssertionError(f'schema{target} resume accepted from_version {value.get("from_version")}')
            assert not destination.exists()
            with operator() as (db,_):assert migrate.applied(db)==demo_schema._previous(target)
        checkpoint.atomic(marker,intent)

    def partial_export(path,*args,**kwargs):
        path.mkdir(mode=0o700)
        (path/'database.dump').write_bytes(b'original interrupted schema53 export')
        raise OSError('synthetic schema53 export interruption')

    with patch.object(checkpoint,'export',side_effect=partial_export):
        try:resume(control,backups,schema_root=schema_root)
        except OSError as exc:assert str(exc)=='synthetic schema53 export interruption'
        else:raise AssertionError('schema53 export interruption hidden')
    with operator() as (db,_):assert migrate.applied(db)==list(range(1,target+1))
    gate(False)
    atomic=checkpoint.atomic
    for name in ('latest','release'):
        def interrupt(path,value,**kwargs):
            if path.name==f'{name}.json':
                path.with_suffix('.tmp').write_bytes(name.encode('ascii'))
                raise OSError('synthetic schema53 '+name)
            atomic(path,value,**kwargs)
        with patch.object(checkpoint,'atomic',side_effect=interrupt):
            try:resume(control,backups,schema_root=schema_root)
            except OSError as exc:assert str(exc)=='synthetic schema53 '+name
            else:raise AssertionError('schema53 publication interruption hidden')
        assert checkpoint.verified(marker)['state']=='INTENT'
        gate(False)
    preserved,=backups.glob(anchor+'.unpublished-*')
    assert (preserved/'database.dump').read_bytes()==b'original interrupted schema53 export'
    with patch.object(demo_schema,'_complete',side_effect=OSError('synthetic schema53 marker')):
        try:resume(control,backups,schema_root=schema_root)
        except OSError as exc:assert str(exc)=='synthetic schema53 marker'
        else:raise AssertionError('schema53 marker interruption hidden')
    with operator() as (db,_):
        scope,revision=db.execute('SELECT scope_id,revision FROM cj_usage_ledger_candidate ORDER BY scope_id LIMIT 1').fetchone()
        db.execute('UPDATE cj_usage_ledger_candidate SET revision=revision+1 WHERE scope_id=%s',(scope,))
    with patch.object(checkpoint,'export',side_effect=AssertionError('late data must not create another backup')):
        try:resume(control,backups,schema_root=schema_root)
        except ValueError as exc:assert 'database differs from signed backup' in str(exc)
        else:raise AssertionError('schema53 late write hidden by published release')
    assert checkpoint.verified(marker)['state']=='INTENT'
    with operator() as (db,_):
        db.execute('UPDATE cj_usage_ledger_candidate SET revision=%s WHERE scope_id=%s',(revision,scope))
    marker.with_suffix('.tmp').write_bytes(b'interrupted schema53 marker')
    with patch.object(checkpoint,'export',side_effect=AssertionError('published schema53 archive repeated')):
        resume(control,backups,schema_root=schema_root)
    assert checkpoint.verified(marker)['state']=='COMPLETE'
    gate(True)
    assert destination.joinpath('manifest.json').exists()
    assert {p.read_bytes() for p in control.glob(anchor+'.tmp.unpublished-*')}=={b'interrupted schema53 marker'}
    with operator() as (db,_):
        checkpoint.require_release(db,control)
        if target==59:assert checkpoint.verified(marker)['from_version']==55
        if target>=60:assert checkpoint.verified(marker).get('from_version')==schema_chain.CHAIN_FROM.get(target)
        assert not any((control/f'demo-schema{n}.json').exists() or (backups/f'demo-schema{n}').exists()
                       for n in range(59,target) if schema_chain.inside_chain(n))
        if target>=59:
            assert db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_ops_console'").fetchall()==[(False,)]
        if target>=demo_schema.SIGNIN_SCHEMA:
            assert db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='cj_signin_worker'").fetchall()==[(False,)]
        if target>=demo_schema.SIGNIN_ADMIN_SCHEMA:
            assert db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname IN ('cj_signin_admin','cj_signin_email_match')").fetchall()==[(False,),(False,)]
    if stepped:check_step_qualify(operator,control,step)
    print(f'PASS original schema{target} rollback/export/latest/release/marker interruptions reconciled without replay')


def step_program():
    """Load the checked-in step program without calling its host main()."""
    path=Path(__file__).resolve().parents[1]/'deploy/release-tools/step-release-program.py'
    namespace={'__name__':'step_release_program','__file__':str(path)}
    exec(compile(path.read_text(),str(path),'exec'),namespace)
    return namespace


def run_step_program(program,control):
    """One in-image program of the step release, verbatim but for its fixed /control mount and the secret file (the
    rehearsal environment already holds the recovery key). Returns what it printed."""
    text=program.replace("'/control","'"+str(control))
    assert '/control' not in text
    printed=io.StringIO()
    # Scope CHAIN_FROM to the rehearsed image's newest migration (already mirrored by migrate.load) so a later
    # reviewed chain added to working-tree schema_chain.py does not break an earlier pinned step program's QUALIFY.
    step_chain={k:v for k,v in schema_chain.CHAIN_FROM.items() if k<=migrate.load()[-1]['version']}
    with patch.object(configuration,'load_secret_environment',lambda role:None), \
            patch.object(schema_chain,'CHAIN_FROM',step_chain), \
            patch.object(demo_schema,'CHAIN_FROM',step_chain), \
            redirect_stdout(printed):
        exec(compile(text,'<step program>','exec'),{'__name__':'__main__'})
    return printed.getvalue()


# (drift, undo, the READBACK query that must catch it first): QUALIFY reads them in sorted order (Opus P2 on #2592)
QUALIFY_DRIFTS=(
    ('GRANT DELETE ON public.cj_signin_password TO cj_signin_admin',
     'REVOKE DELETE ON public.cj_signin_password FROM cj_signin_admin',
     "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee='cj_signin_admin'"),
    ('GRANT UPDATE ON public.cj_roadbook_place_cache TO cj_m1_runtime',
     'REVOKE UPDATE ON public.cj_roadbook_place_cache FROM cj_m1_runtime',
     "FROM information_schema.column_privileges g JOIN pg_class c"),
    ('GRANT INSERT ON public.cj_signin_staff_audit TO cj_m1_runtime',
     'REVOKE INSERT ON public.cj_signin_staff_audit FROM cj_m1_runtime',
     "FROM information_schema.column_privileges g JOIN pg_class c"),
    ('GRANT EXECUTE ON FUNCTION public.cj_signin_reject_truncate() TO PUBLIC',
     'REVOKE EXECUTE ON FUNCTION public.cj_signin_reject_truncate() FROM PUBLIC',
     "(p.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(p.proacl)"),
    ("ALTER FUNCTION public.cj_roadbook_place_cache_stamp() SET search_path=public",
     "ALTER FUNCTION public.cj_roadbook_place_cache_stamp() SET search_path=pg_catalog,public,pg_temp",
     "SELECT DISTINCT p.oid::regprocedure::text,p.prosecdef"),
)
# S24 (67 -> 70): one drift per new readback of the 0068-0070 tables; the S21 ones above still apply at 70.
QUALIFY_DRIFTS+=(
    ('GRANT DELETE ON public.cj_journey TO cj_m1_runtime',
     'REVOKE DELETE ON public.cj_journey FROM cj_m1_runtime',
     "SELECT x.table_name,x.grantee,string_agg(x.privilege_type"),
    ('GRANT SELECT(input) ON public.cj_lio_turn_trace TO cj_m1_runtime',
     'REVOKE SELECT(input) ON public.cj_lio_turn_trace FROM cj_m1_runtime',
     "FROM information_schema.column_privileges x "),
    ('ALTER TABLE public.cj_lio_chat_review_consent NO FORCE ROW LEVEL SECURITY',
     'ALTER TABLE public.cj_lio_chat_review_consent FORCE ROW LEVEL SECURITY',
     "relforcerowsecurity FROM pg_class WHERE oid IN ('public.cj_journey'::regclass"),
    ('ALTER TABLE public.cj_trip_ops_basis DISABLE TRIGGER cj_trip_ops_basis_no_update',
     'ALTER TABLE public.cj_trip_ops_basis ENABLE TRIGGER cj_trip_ops_basis_no_update',
     "SELECT r.relname,t.tgname,t.tgenabled::text,f.proname"),
    ('ALTER POLICY lio_trace_runtime_select ON public.cj_lio_turn_trace TO cj_m1_runtime,cj_local_cleanup',
     'ALTER POLICY lio_trace_runtime_select ON public.cj_lio_turn_trace TO cj_m1_runtime',
     "SELECT tablename,policyname,cmd,permissive"),
    ('ALTER FUNCTION public.cj_journey_order() SET search_path=public',
     'ALTER FUNCTION public.cj_journey_order() SET search_path=pg_catalog,public,pg_temp',
     "SELECT DISTINCT f.proname,f.pronargs"),
    ('GRANT EXECUTE ON FUNCTION public.cj_lio_turn_trace_stamp() TO PUBLIC',
     'REVOKE EXECUTE ON FUNCTION public.cj_lio_turn_trace_stamp() FROM PUBLIC',
     "(f.proacl IS NULL OR EXISTS (SELECT 1 FROM aclexplode(f.proacl)"),
    # the operator session is the local bootstrap superuser, which owns everything 0068-0070 created. The stand-in
    # owner is a throwaway role with no grant anywhere: a grantee made owner keeps its grants as owner rights and loses
    # them when ownership moves back (cj_local_cleanup has SELECT,DELETE on cj_journey), and an existing role is also
    # read by name elsewhere (S21 counts cj_signin_admin's column privileges), which would catch the drift first.
    ('CREATE ROLE cj_drift_owner NOLOGIN; ALTER TABLE public.cj_journey OWNER TO cj_drift_owner',
     'ALTER TABLE public.cj_journey OWNER TO CURRENT_USER; DROP ROLE cj_drift_owner',
     "SELECT relname,relowner=(SELECT o.relowner FROM pg_class o WHERE o.oid='public.cj_signin_pool'::regclass) "),
)

# S24 0071 (#3278): one drift per 0071 readback (and both rows of its function readback).
QUALIFY_DRIFTS+=(
    ('ALTER TABLE public.cj_memory_item_span NO FORCE ROW LEVEL SECURITY',
     'ALTER TABLE public.cj_memory_item_span FORCE ROW LEVEL SECURITY',
     "SELECT m.relname,m.relrowsecurity"),
    ('ALTER POLICY memory_legacy_insert ON public.cj_memory_item TO cj_m1_runtime,cj_local_cleanup',
     'ALTER POLICY memory_legacy_insert ON public.cj_memory_item TO cj_m1_runtime',
     "SELECT m.tablename,m.policyname"),
    ('ALTER TABLE public.cj_memory_deletion_record DISABLE TRIGGER cj_memory_complete_deletion',
     'ALTER TABLE public.cj_memory_deletion_record ENABLE TRIGGER cj_memory_complete_deletion',
     "SELECT r.relname,m.tgname"),
    ('GRANT DELETE ON public.cj_memory_consent_event TO cj_m1_runtime',
     'REVOKE DELETE ON public.cj_memory_consent_event FROM cj_m1_runtime',
     "FROM information_schema.role_table_grants m "),
    ('GRANT UPDATE(provenance) ON public.cj_memory_item TO cj_m1_runtime',
     'REVOKE UPDATE(provenance) ON public.cj_memory_item FROM cj_m1_runtime',
     "FROM information_schema.column_privileges m "),
    ('CREATE ROLE cj_drift_owner NOLOGIN; ALTER TABLE public.cj_memory_erasure_pre0071 OWNER TO cj_drift_owner',
     'ALTER TABLE public.cj_memory_erasure_pre0071 OWNER TO CURRENT_USER; DROP ROLE cj_drift_owner',
     "SELECT m.relname,m.relowner="),
    ('ALTER FUNCTION public.cj_memory_consent_order() SET search_path=public',
     'ALTER FUNCTION public.cj_memory_consent_order() SET search_path=pg_catalog,public,pg_temp',
     "SELECT m.proname,m.pronargs"),
    ('GRANT EXECUTE ON FUNCTION public.cj_memory_complete_deletion() TO PUBLIC',
     'REVOKE EXECUTE ON FUNCTION public.cj_memory_complete_deletion() FROM PUBLIC',
     "SELECT m.proname,m.pronargs"),
    ('ALTER TABLE public.cj_memory_item DROP CONSTRAINT cj_memory_subject',
     "ALTER TABLE public.cj_memory_item ADD CONSTRAINT cj_memory_subject CHECK(subject IN ('self','party') OR "
     "subject ~ '^companion:(spouse|partner|child|parent|grandparent|sibling|friend|colleague|other)$')",
     "SELECT m.conrelid::regclass::text"),
)
# S25 0072 (#3315): one drift per cj_traveler_profile readback (alias p).
QUALIFY_DRIFTS+=(
    ('ALTER TABLE public.cj_traveler_profile NO FORCE ROW LEVEL SECURITY',
     'ALTER TABLE public.cj_traveler_profile FORCE ROW LEVEL SECURITY',
     "SELECT p.relname,p.relrowsecurity"),
    ('ALTER POLICY traveler_profile_runtime ON public.cj_traveler_profile TO cj_m1_runtime,cj_local_cleanup',
     'ALTER POLICY traveler_profile_runtime ON public.cj_traveler_profile TO cj_m1_runtime',
     "SELECT p.policyname,p.cmd"),
    ('CREATE TRIGGER cj_drift BEFORE TRUNCATE ON public.cj_traveler_profile EXECUTE FUNCTION public.cj_journey_append_only()',
     'DROP TRIGGER cj_drift ON public.cj_traveler_profile',
     "FROM pg_trigger p WHERE p.tgrelid='public.cj_traveler_profile'"),
    ('GRANT DELETE ON public.cj_traveler_profile TO cj_m1_runtime',
     'REVOKE DELETE ON public.cj_traveler_profile FROM cj_m1_runtime',
     "FROM information_schema.role_table_grants p "),
    ('GRANT UPDATE(scope) ON public.cj_traveler_profile TO cj_m1_runtime',
     'REVOKE UPDATE(scope) ON public.cj_traveler_profile FROM cj_m1_runtime',
     "SELECT p.grantee,p.privilege_type,string_agg(p.column_name"),
    ('CREATE ROLE cj_drift_owner NOLOGIN; ALTER TABLE public.cj_traveler_profile OWNER TO cj_drift_owner',
     'ALTER TABLE public.cj_traveler_profile OWNER TO CURRENT_USER; DROP ROLE cj_drift_owner',
     "SELECT p.relname,p.relowner="),
    ('ALTER TABLE public.cj_traveler_profile DROP CONSTRAINT cj_traveler_profile_scope_fkey;'
     'ALTER TABLE public.cj_traveler_profile ADD CONSTRAINT cj_traveler_profile_scope_fkey FOREIGN KEY(scope) '
     'REFERENCES public.cj_message_scope(scope) ON DELETE NO ACTION',
     'ALTER TABLE public.cj_traveler_profile DROP CONSTRAINT cj_traveler_profile_scope_fkey;'
     'ALTER TABLE public.cj_traveler_profile ADD CONSTRAINT cj_traveler_profile_scope_fkey FOREIGN KEY(scope) '
     'REFERENCES public.cj_message_scope(scope) ON DELETE CASCADE',
     "SELECT p.confrelid::regclass::text"),
    ('ALTER TABLE public.cj_traveler_profile ADD CONSTRAINT cj_drift CHECK(preferred_name IS NULL) NOT VALID',
     'ALTER TABLE public.cj_traveler_profile DROP CONSTRAINT cj_drift',
     "AND p.contype='c'"),
)


# A separate reversible catalog discrepancy for each S26 readback. Use a
# column rename to exercise the INSERT list without granting a new privilege.
S26_DRIFTS=(
    ('ALTER TABLE public.cj_trip_ops_proposal RENAME CONSTRAINT cj_trip_ops_proposal_message_scope_check TO cj_drift',
     'ALTER TABLE public.cj_trip_ops_proposal RENAME CONSTRAINT cj_drift TO cj_trip_ops_proposal_message_scope_check',
     '/* S26 checks */'),
    ('ALTER TABLE public.cj_traveler_profile ALTER COLUMN updated_at DROP DEFAULT',
     'ALTER TABLE public.cj_traveler_profile ALTER COLUMN updated_at SET DEFAULT clock_timestamp()',
     '/* S26 columns */'),
    ('ALTER TABLE public.cj_memory_scope RENAME COLUMN active TO active_drift',
     'ALTER TABLE public.cj_memory_scope RENAME COLUMN active_drift TO active', '/* S26 grants */'),
    ('ALTER TRIGGER cj_memory_visible_change ON public.cj_memory_item RENAME TO cj_drift',
     'ALTER TRIGGER cj_drift ON public.cj_memory_item RENAME TO cj_memory_visible_change', '/* S26 triggers */'),
    ('ALTER FUNCTION public.cj_memory_stamp_scope() SET search_path=pg_catalog',
     'ALTER FUNCTION public.cj_memory_stamp_scope() SET search_path=pg_catalog,public,pg_temp', '/* S26 functions */'),
    ('ALTER INDEX public.cj_memory_me_latest RENAME TO cj_drift',
     'ALTER INDEX public.cj_drift RENAME TO cj_memory_me_latest', '/* S26 index */'),
    ('ALTER TABLE public.cj_memory_scope NO FORCE ROW LEVEL SECURITY',
     'ALTER TABLE public.cj_memory_scope FORCE ROW LEVEL SECURITY', '/* S26 RLS */'),
)
# A separate reversible catalog discrepancy for each S27 readback (0077_i18n_7lang, Refs #1702).
S27_DRIFTS=(
    ('ALTER TABLE public.cj_message_receipt RENAME CONSTRAINT cj_demo_dialogue_origin TO cj_drift',
     'ALTER TABLE public.cj_message_receipt RENAME CONSTRAINT cj_drift TO cj_demo_dialogue_origin',
     '/* S27 origin */'),
    ('ALTER TABLE public.cj_traveler_profile RENAME CONSTRAINT cj_traveler_profile_preferred_language_check TO cj_drift',
     'ALTER TABLE public.cj_traveler_profile RENAME CONSTRAINT cj_drift TO cj_traveler_profile_preferred_language_check',
     '/* S27 checks */'),
    ("ALTER TABLE public.cj_traveler_profile ALTER COLUMN preferred_language SET DEFAULT 'en'",
     'ALTER TABLE public.cj_traveler_profile ALTER COLUMN preferred_language DROP DEFAULT',
     '/* S27 columns */'),
    ('REVOKE UPDATE(preferred_language) ON public.cj_traveler_profile FROM cj_m1_runtime',
     'GRANT UPDATE(preferred_language) ON public.cj_traveler_profile TO cj_m1_runtime',
     '/* S27 grants */'),
    ('ALTER TABLE public.cj_traveler_profile NO FORCE ROW LEVEL SECURITY',
     'ALTER TABLE public.cj_traveler_profile FORCE ROW LEVEL SECURITY',
     '/* S27 RLS */'),
    ('ALTER TRIGGER cj_demo_dialogue_origin_immutable ON public.cj_message_receipt RENAME TO cj_drift',
     'ALTER TRIGGER cj_drift ON public.cj_message_receipt RENAME TO cj_demo_dialogue_origin_immutable',
     '/* S27 triggers */'),
)


def seed_legacy_memory(operator,step,control):
    """S24 (Opus P3 on #3291): the direct 67 -> 71 upgrade runs on legacy memory rows, so the snapshot without 0071's
    columns, the per-row fill predicates and the fill counts all compare real rows. The rows are #3278's own legacy
    fixture (backend/memory/tests/model_0071_pg.py: six items over the four kinds, one job origin); its erasure manifest
    is removed because Hong Kong has none (EXPECT). A subject 0071 refuses is refused at MEMORY_FROM before anything runs."""
    spec=importlib.util.spec_from_file_location('model_0071_pg',Path(__file__).resolve().parents[1]/'backend/memory/tests/model_0071_pg.py')
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    with operator() as (db,_):
        # The HK server's TimeZone is Etc/UTC (configuration file; read 12-15). checkpoint.export compares row_to_json
        # of the source session with a UTC staging copy, so timestamptz rows only match under UTC: give this local
        # cluster the HK default for every later session, as the fixture is the first to write timestamped rows here.
        db.execute(psycopg.sql.SQL("ALTER DATABASE {} SET timezone TO 'UTC'").format(psycopg.sql.Identifier(db.info.dbname)))
        with db.transaction():
            db.execute("INSERT INTO public.cj_message_scope(scope) VALUES ('a') ON CONFLICT DO NOTHING")
            db.execute("INSERT INTO public.cj_memory_scope(scope) VALUES ('a') ON CONFLICT DO NOTHING")
            fixture.legacy(db)
            db.execute("DELETE FROM public.cj_memory_erasure_manifest WHERE scope='a'")
        # committed, since MEMORY_FROM reads in its own session; restored before EXPECT runs
        db.execute("UPDATE public.cj_memory_item SET subject='companion:alice' WHERE scope='a' AND item_id='one'")
        try:step['memory_fill'](json.loads(run_step_program(step['MEMORY_FROM'],control)))
        except ValueError as exc:assert 'memory subject 0071 refuses' in str(exc)
        else:raise AssertionError('MEMORY_FROM missed a subject 0071 refuses')
        finally:db.execute("UPDATE public.cj_memory_item SET subject='self' WHERE scope='a' AND item_id='one'")
    print('PASS 0071 legacy memory rows seeded at 67; a subject 0071 refuses is caught before the stop')


def check_step_qualify(operator,control,step):
    """The step program's QUALIFY, verbatim, passes at its TARGET and prints only its
    marker; each drift in QUALIFY_DRIFTS fails it at the READBACK query meant to catch it, and undone it passes
    again."""
    marker=f"SCHEMA{step['TARGET']}_QUALIFIED\n"
    assert run_step_program(step['QUALIFY'],control)==marker
    drifts=QUALIFY_DRIFTS
    if step['TARGET']>=76:drifts+=S26_DRIFTS
    if step['TARGET']==77:drifts+=S27_DRIFTS
    for drift,undo,query in drifts:
        assert sum(query in q for q in step['READBACK'])==1,query
        [full_query]=[q for q in step['READBACK'] if query in q]
        with operator() as (db,_):db.execute(drift)
        try:run_step_program(step['QUALIFY'],control)
        except AssertionError as exc:
            if query=='/* S27 RLS */':
                with operator() as (db,_):
                    assert [list(r) for r in db.execute(full_query).fetchall()]!=step['READBACK'][full_query],query
            else:
                assert query in str(exc),(drift,str(exc)[:200])
        else:raise AssertionError('step QUALIFY missed: '+drift)
        finally:
            with operator() as (db,_):db.execute(undo)
        assert run_step_program(step['QUALIFY'],control)==marker
    print(f"PASS step{step['TARGET']} EXPECT and QUALIFY programs ran verbatim; {len(drifts)} drifts each failed QUALIFY at their readback")


def check_chain_start(control,backups,operator,schema_root,target):
    """A chain image refuses every partial chain and the version immediately before the chain start."""
    start=schema_chain.CHAIN_FROM[target];marker=control/f'demo-schema{target}.json'
    for version in (*range(start+1,target),start-1):
        with operator() as (db,_),db.transaction():
            demo_schema._migration_session(db)
            (migrate.up if version>start else migrate.down)(db,migrate.load(),version)
            assert migrate.applied(db)==list(range(1,version+1))
        try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
        except ValueError as exc:assert 'reconcile original Demo schema action' in str(exc)
        else:raise AssertionError(f'schema{target} chain accepted a database at {version}')
        assert not marker.exists() and not (backups/f'demo-schema{target}').exists()
        with operator() as (db,_),db.transaction():
            demo_schema._migration_session(db)
            (migrate.down if version>start else migrate.up)(db,migrate.load(),start)
            assert migrate.applied(db)==demo_schema._previous(target)
            if version<start and start==63:
                # 0063 re-created cj_signin_worker LOGIN; HK keeps it NOLOGIN (demo_schema, deploy/hk/schema.py)
                db.execute('ALTER ROLE cj_signin_worker NOLOGIN')
    for command in (['--target',str(target-1)],['--check-rollback',str(start+1)],['--resume-schema'+str(target-2)]):
        assert demo_schema.single_command(command) is None
    if target in (76,84):
        for inner in range(start+1,target):
            stale=control/f'demo-schema{inner}.json'
            checkpoint.atomic(stale,dict(state='COMPLETE',lineage=checkpoint.verified(control/'release.json')['lineage']))
            try:demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:assert 'unexpected intermediate anchor' in str(exc)
            else:raise AssertionError(f'schema{target} accepted a stale intermediate anchor')
            finally:stale.unlink()
            assert not marker.exists() and not (backups/f'demo-schema{target}').exists()
    print(f'PASS schema{target} refused {start-1} and {start+1}..{target-1}; no inner command')


def check_schema59_in_public(operator):
    """0056-0058 are frozen unqualified (applied as-is in Hong Kong); under the production operator
    session the Demo upgrade's migration search_path must still put every 0056-0059 object in public."""
    with operator() as (db,_):
        assert db.execute('SHOW search_path').fetchone()[0]=='pg_catalog, public, pg_temp'
        for name in demo_schema.ROLLBACK59_TABLES:
            assert db.execute("SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                              "WHERE c.relname=%s",(name,)).fetchall()==[('public',)],name
        assert db.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                          "WHERE n.nspname='pg_catalog' AND (c.relname LIKE 'cj_%' OR c.relname LIKE 'service_%')").fetchone()==(0,)
        assert db.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                          "WHERE n.nspname='pg_catalog' AND p.proname LIKE 'cj_%'").fetchone()==(0,)
        assert db.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                          "WHERE n.nspname='public' AND p.proname LIKE 'cj_service_%'").fetchone()[0]>0
    print('PASS schema59 objects from frozen unqualified 0056-0058 land in public under the HK operator session')


def check_schema59_rollback(operator):
    """Runbook rollback 59 -> 55: the read-only emptiness check, then the committed down chain."""
    with operator() as (db,_):
        assert demo_schema.rollback59_rows(db)==dict.fromkeys(demo_schema.ROLLBACK59_TABLES,0)
        with db.transaction():
            db.execute("INSERT INTO public.cj_service_request_scope(scope_digest) VALUES (repeat('a',64))")
            try:demo_schema.rollback59_rows(db)
            except ValueError as exc:assert 'stop and ask JT' in str(exc)
            else:raise AssertionError('rollback check missed a stored row')
            raise psycopg.Rollback()
    with operator() as (db,_):
        demo_schema.rollback59_rows(db)
        migrate.down(db,migrate.load(),55)
        assert migrate.applied(db)==list(range(1,56))
        assert all(db.execute('SELECT to_regclass(%s)',('public.'+name,)).fetchone()==(None,)
                   for name in demo_schema.ROLLBACK59_TABLES)
        assert db.execute("SELECT count(*) FROM pg_roles WHERE rolname='cj_ops_console'").fetchone()==(0,)
    print('PASS schema59 rollback refused while a new table holds a row; empty 0056-0059 reverted to 55')


CHAIN_ROWS={  # one row per table a 64..67 down drops, and the down that refuses it
    64:("INSERT INTO public.cj_roadbook_place_cache(place_key,prompt_version,content) VALUES ('v1:name:x',1,'{}')",
        'roadbook_place_cache down refused'),
    65:("INSERT INTO public.cj_signin_pool(scope) VALUES ('local:https://local.g2c.invalid:m4-synthetic-demo-aaaaaaaaaaaa');"
        "UPDATE public.cj_signin_pool SET state='bound' WHERE scope='local:https://local.g2c.invalid:m4-synthetic-demo-aaaaaaaaaaaa';"
        "INSERT INTO public.cj_signin_password(scope,password_hash) VALUES ('local:https://local.g2c.invalid:m4-synthetic-demo-aaaaaaaaaaaa',"
        "'$scrypt$ln=15,r=8,p=1$'||repeat('A',22)||'$'||repeat('B',43))",'signin_password down refused'),
    66:("INSERT INTO public.cj_signin_staff_audit(staff_ref,action) VALUES ('jt','list')",'signin_admin down refused'),
}
WRITE_AUDIT=("INSERT INTO public.cj_signin_staff_audit(staff_ref,action) VALUES ('jt','suspend')",
             'signin_admin_actions down refused')
# S24: one row per table set a 68..71 down drops (each on its own parents: a Trip scope, a message scope, chat and
# RUN receipt, outside the synthetic Demo prefix), and the down that refuses it.
S24_SCOPE='rehearsal-s24-chain'
S24_TRIP_SCOPE=f"INSERT INTO public.cj_trip_scope(scope) VALUES ('{S24_SCOPE}')"
S24_MESSAGE=(f"INSERT INTO public.cj_message_scope(scope) VALUES ('{S24_SCOPE}');"
             f"INSERT INTO public.cj_message_chat(scope,conversation_id,generation,epoch,active) VALUES ('{S24_SCOPE}','chat-s24','g',0,true);"
             "INSERT INTO public.cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,input_sha256,raw_input) "
             f"VALUES ('{S24_SCOPE}','msg-s24','chat-s24','g',1,'run-s24',repeat('0',64),decode('7b7d','hex'))")
S24_TRACE=(f"INSERT INTO public.cj_lio_turn_trace(scope,run_id,conversation_id,message_id,chain,kind,name,status,started_at,"
           f"input,meta,redaction) VALUES ('{S24_SCOPE}','run-s24','chat-s24','msg-s24','old','note','x','ok',now(),'{{}}','{{}}',"
           "'lio-trace-redact.1')")
CHAIN70_ROWS={
    68:(S24_TRIP_SCOPE+f";INSERT INTO public.cj_journey(scope,journey_id,state,origin) VALUES ('{S24_SCOPE}','j-'||repeat('a',32),'active','auto')",
        'journey down refused: retained private data'),
    69:(S24_MESSAGE+';'+S24_TRACE,'lio_turn_trace down refused: retained trace rows'),
    70:(S24_MESSAGE+f";INSERT INTO public.cj_lio_chat_review_consent(scope,seq,state,consent_text_version,request_id) "
        f"VALUES ('{S24_SCOPE}',1,'granted','v1','req-s24')",'lio_chat_review_consent down refused: retained private data'),
}
# 0071 (#3278): a consent event, one of the four tables its down drops (the S24 message scope is its parent).
CHAIN71_ROWS={**CHAIN70_ROWS,
    71:(S24_MESSAGE+";INSERT INTO public.cj_memory_consent_event(scope,seq,journey_id,trip_class,decision,"
        f"consent_text_version,request_id) VALUES ('{S24_SCOPE}',1,'j-'||repeat('a',32),'diet','keep_journey','v1','req-s24')",
        '0071 down refused: retained memory data')}
# Each S26 down has a retained-row guard. Exercise one blocker at a time, including
# either timestamp in isolation and an avatar cleared before the first profile edit.
S26_PROPOSAL=(CHAIN70_ROWS[68][0]+";INSERT INTO public.cj_trip_ops_proposal(scope,proposal_id,journey_id,base_version,"
    "base_needs_version,ops,ops_sha256,diff,message_scope,run_id,lio_action_id,status) "
    f"VALUES ('{S24_SCOPE}','p-'||repeat('b',32),'j-'||repeat('a',32),0,0,decode('7b7d','hex'),repeat('0',64),"
    "decode('7b7d','hex'),'local:https://local.g2c.invalid:s24','run-s24','act-s24','pending')")
S26_MUTED="""
    INSERT INTO cj_message_scope(scope) VALUES ('s26-muted');
    INSERT INTO cj_local_run_protection VALUES ('s26-muted','local-budget-needs.1');
    INSERT INTO cj_local_metered_profile VALUES ('s26-muted','registered-exit.1');
    INSERT INTO cj_message_context_profile VALUES ('s26-muted','message-travel.1');
    INSERT INTO cj_message_chat(scope,conversation_id,generation,epoch,last_sequence)
        VALUES ('s26-muted','chat','g',0,1);
    INSERT INTO cj_message_receipt(scope,message_id,conversation_id,generation,sequence,run_id,input_sha256,
        raw_input,demo_dialogue_input_sha256,demo_dialogue_locale,demo_dialogue_protocol,lio_muted_reminder_kinds)
        VALUES ('s26-muted','msg','chat','g',1,'run',repeat('0',64),'{}',repeat('1',64),'en','LIO-message.1',ARRAY['leave']);
    INSERT INTO cj_message_metered_requirement VALUES ('s26-muted','msg','run','registered-exit.1');
    INSERT INTO cj_message_travel_reference(scope,message_id,run_id,conversation_id,generation,sequence,
        input_sha256,reference_version,message_version,reference_kind,selection_epoch)
        VALUES ('s26-muted','msg','run','chat','g',1,repeat('0',64),1,'MESSAGE-send.2','none',1);
    SET CONSTRAINTS ALL IMMEDIATE
"""
S26_PROFILE="INSERT INTO cj_message_scope(scope) VALUES ('s26-profile');"
S26_AVATAR_REFUSAL='traveler_avatar down refused'
S26_TIME_REFUSAL='memory time history exists'
CHAIN76_ROWS=[
    (73,(S26_PROPOSAL,'trip_ops_message_scope down refused')),
    (74,(S26_MUTED,'Lio muted reminder kinds must be preserved')),
    (75,(S26_PROFILE+"INSERT INTO cj_traveler_profile(scope,avatar_id) VALUES ('s26-profile','monkey')",
         S26_AVATAR_REFUSAL)),
    (75,(S26_PROFILE+"INSERT INTO cj_traveler_profile(scope,updated_at) VALUES ('s26-profile',NULL)",
         S26_AVATAR_REFUSAL)),
    (76,("UPDATE cj_memory_scope SET memory_updated_at=clock_timestamp() WHERE scope='s26-old'",S26_TIME_REFUSAL)),
    (76,("UPDATE cj_memory_item SET me_changed_at=clock_timestamp() WHERE scope='s26-old'",S26_TIME_REFUSAL)),
    (76,("UPDATE cj_memory_item SET status='disabled' WHERE scope='s26-old'",S26_TIME_REFUSAL)),
]
CHAIN84_ROWS=[
    (82,("INSERT INTO public.cj_dialogue_episode(scope,eid,kind,expires_at) "
         "VALUES ('t'||repeat('a',40),'00000000-0000-4000-8000-000000000001'::uuid,'explore',clock_timestamp()+interval '1 hour')",
         'v4_focus_tables_rls down refused: cj_dialogue_episode rows exist')),
    (83,("INSERT INTO public.cj_v4_revoked_root(scope,root_id,reason) "
         "VALUES ('t'||repeat('a',40),'00000000-0000-4000-8000-000000000002'::uuid,'memory_erasure')",
         'v4_focus_provenance_cleanup down refused: cj_v4_revoked_root rows exist')),
    (84,("INSERT INTO public.cj_v4_restore_fence_pin(singleton,deployment_instance,registry_sha256,schema_version,required_fence_tables) "
         "VALUES (true,'00000000-0000-4000-8000-000000000003'::uuid,repeat('0',64),84,"
         "ARRAY['cj_account_fence','cj_memory_erasure_fence','cj_memory_history_fence','cj_run_payload_erasure','cj_v4_revoked_root']::text[])",
         'v4_focus_pins_and_registry down refused: cj_v4_restore_fence_pin row exists')),
]
CHAIN_ROLLBACK_ROWS={67:sorted(CHAIN_ROWS.items())+[(67,WRITE_AUDIT)],71:sorted(CHAIN71_ROWS.items()),
                     76:CHAIN76_ROWS,84:CHAIN84_ROWS}
# No new sign-in roles since 0066.
ADMIN_ROLES=[('cj_signin_admin',),('cj_signin_email_match',),('cj_signin_worker',)]
CHAIN_START_SIGNIN_ROLES={67:[('cj_signin_worker',)],71:ADMIN_ROLES,76:ADMIN_ROLES,84:ADMIN_ROLES}


def seed_schema72(operator):
    """Committed pre-upgrade data exercises the backup, resume and unchanged-column comparisons."""
    with operator() as (db,_):
        db.execute(psycopg.sql.SQL("ALTER DATABASE {} SET timezone TO 'UTC'").format(psycopg.sql.Identifier(db.info.dbname)))
        with db.transaction():
            db.execute(S24_MESSAGE.replace(S24_SCOPE,'s26-old'))
            db.execute(S26_PROPOSAL.replace(S24_SCOPE,'s26-old').replace('local:https://local.g2c.invalid:s24','legacy:trip'))
            db.execute("INSERT INTO cj_traveler_profile(scope,preferred_name) VALUES ('s26-old','Example')")
            db.execute("INSERT INTO cj_memory_scope(scope) VALUES ('s26-old')")
            db.execute("INSERT INTO cj_memory_source VALUES ('s26-old','src',1,'{}',true,true,true,true,now())")
            db.execute("""INSERT INTO cj_memory_item
                (scope,item_id,version,status,subject,slot,extent,context_kind,context_id,source_id,source_version,original_input)
                VALUES ('s26-old','first',1,'active','self','travel.interests','long_term','legacy','','src',1,'{}')""")


S26_ADDED_COLUMNS={
    'public.cj_message_receipt':(('lio_muted_reminder_kinds',),'lio_muted_reminder_kinds IS NULL'),
    'public.cj_traveler_profile':(('avatar_id',),'avatar_id IS NULL'),
    'public.cj_memory_scope':(('memory_updated_at',),'memory_updated_at IS NULL'),
    'public.cj_memory_item':(('me_changed_at',),'me_changed_at IS NULL'),
}


def schema72_snapshot(step,control,previous=None):
    """Run the actual release snapshot over the old columns, including the original timestamps and message scopes."""
    if previous is None:
        program=step['snapshot_program']()
    else:
        program=step['snapshot_program'](previous['tables'],list(previous['sequences']))
    snapshot=json.loads(run_step_program(program,control))
    for name in ('cj_trip_ops_proposal','cj_message_receipt','cj_traveler_profile','cj_memory_scope','cj_memory_item'):
        assert snapshot['data']['public.'+name]['count']>0,name
    return snapshot


def check_s26_visibility(db):
    for setting in ('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ',
                    'SET TRANSACTION ISOLATION LEVEL SERIALIZABLE','SET LOCAL ROLE cj_m1_runtime'):
        with db.transaction():
            db.execute('SET TRANSACTION READ ONLY')
            db.execute(setting)
            try:demo_schema.rollback_step_rows(db,76)
            except ValueError as exc:assert 'requires_full_visibility_and_fresh_snapshot' in str(exc)
            else:raise AssertionError('S26 accepted a filtered or stale read')


def check_chain_rollback(operator,target):
    """Runbook rollback of a chain (63 -> 67, 67 -> 71, 72 -> 76): `--check-rollback N` lists N..start+1 newest first, refuses
    while any table a down drops holds a row; each down still refuses on its own guard (0067: staff write audit rows,
    which drop no table; 0069: unerased trace rows); empty, the downs return the database to the chain start."""
    start=schema_chain.CHAIN_FROM[target]
    assert demo_schema.single_command(['--check-rollback',str(target)])==('check-rollback',target)
    with operator() as (db,_):
        if target==76:check_s26_visibility(db)
        with db.transaction():
            db.execute('SET TRANSACTION READ ONLY')
            counts=demo_schema.rollback_step_rows(db,target)
        assert list(counts)==list(range(target,start,-1))
        # each down's dropped tables, plus the rows retained-column guards refuse (demo_schema.ROLLBACK_RETAINED)
        assert counts=={v:dict(dict.fromkeys(demo_schema.rollback_tables(v),0),
                               **{name:0 for name,_ in demo_schema.ROLLBACK_RETAINED.get(v,())})
                        for v in range(start+1,target+1)}
        for version,(insert,refusal) in CHAIN_ROLLBACK_ROWS[target]:
            with db.transaction():
                db.execute(insert)
                if demo_schema.rollback_tables(version) or version in demo_schema.ROLLBACK_RETAINED:
                    try:demo_schema.rollback_step_rows(db,target)
                    except ValueError as exc:assert f'rollback{version}_tables_hold_rows' in str(exc)
                    else:raise AssertionError(f'chain rollback check missed a {version} row')
                try:migrate.down(db,migrate.load(),start)
                except psycopg.Error as exc:assert refusal in str(exc),exc
                else:raise AssertionError(f'down through {version} accepted a stored row')
                raise psycopg.Rollback()
            assert migrate.applied(db)==list(range(1,target+1))
        if target==71:
            # an erased trace row (content blanked, erased_at stamped): 0069's down accepts it, the read-only check
            # still refuses (it counts every row a down would drop)
            with db.transaction():
                db.execute(S24_MESSAGE+';'+S24_TRACE)
                db.execute("UPDATE public.cj_lio_turn_trace SET input='{}'::jsonb,output=NULL,meta='{}'::jsonb")
                assert db.execute('SELECT count(*) FROM public.cj_lio_turn_trace WHERE erased_at IS NOT NULL').fetchone()==(1,)
                try:demo_schema.rollback_step_rows(db,target)
                except ValueError as exc:assert 'rollback69_tables_hold_rows' in str(exc)
                else:raise AssertionError('chain rollback check missed an erased 69 row')
                migrate.down(db,migrate.load(),start)
                assert migrate.applied(db)==demo_schema._previous(target)
                raise psycopg.Rollback()
            assert migrate.applied(db)==list(range(1,target+1))
        demo_schema.rollback_step_rows(db,target)
        migrate.down(db,migrate.load(),start)
        assert migrate.applied(db)==demo_schema._previous(target)
        assert all(db.execute('SELECT to_regclass(%s)',('public.'+name,)).fetchone()==(None,)
                   for v in range(start+1,target+1) for name in demo_schema.rollback_tables(v))
        assert db.execute("SELECT rolname FROM pg_roles WHERE rolname LIKE 'cj_signin%' ORDER BY 1").fetchall()==CHAIN_START_SIGNIN_ROLES[target]
    print(f'PASS schema{target} chain rollback check lists {target}..{start+1}; each down refuses its rows; empty chain reverted to {start}')


def check_s27_rollback(db):
    for setting in ('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ',
                    'SET TRANSACTION ISOLATION LEVEL SERIALIZABLE','SET LOCAL ROLE cj_m1_runtime'):
        with db.transaction():
            db.execute('SET TRANSACTION READ ONLY')
            db.execute(setting)
            try:demo_schema.rollback_step_rows(db,77)
            except ValueError as exc:assert 'requires_full_visibility_and_fresh_snapshot' in str(exc)
            else:raise AssertionError('S27 accepted a filtered or stale read')
    cases=(
        ("INSERT INTO cj_message_scope(scope) VALUES ('s27-pref');"
         "INSERT INTO cj_traveler_profile(scope,preferred_language) VALUES ('s27-pref','fr')",
         'i18n_7lang down refused: traveler preferred_language exists'),
        (S26_MUTED.replace('s26-muted','s27-loc').replace("'en'","'ja'"),
         'i18n_7lang down refused: non-zh/en demo_dialogue_locale exists'),
    )
    for insert,refusal in cases:
        with db.transaction():
            db.execute(insert)
            try:demo_schema.rollback_step_rows(db,77)
            except ValueError as exc:assert 'rollback77_tables_hold_rows' in str(exc)
            else:raise AssertionError('S27 rollback check missed retained row')
            try:migrate.down(db,migrate.load(),76)
            except psycopg.Error as exc:assert refusal in str(exc),exc
            else:raise AssertionError('0077 down accepted retained row')
            raise psycopg.Rollback()
        assert migrate.applied(db)==list(range(1,78))


def check_single_rollback(operator,target):
    """Check every dropped table and retained-column guard before rehearsing this single down."""
    if target in schema_chain.CHAIN_FROM:return check_chain_rollback(operator,target)
    tables=demo_schema.rollback_tables(target)
    assert type(tables) is tuple and demo_schema.single_command(['--check-rollback',str(target)])==('check-rollback',target)
    retained=tuple(name for name,_ in demo_schema.ROLLBACK_RETAINED.get(target,()))
    expected=dict.fromkeys(tables+retained,0)
    with operator() as (db,_):
        if target==77:check_s27_rollback(db)
        assert demo_schema.rollback_rows(db,target)==expected
        if tables==('cj_synthetic_after59',):
            with db.transaction():
                db.execute('INSERT INTO public.cj_synthetic_after59 VALUES (1)')
                try:demo_schema.rollback_rows(db,target)
                except ValueError as exc:assert 'stop and ask JT' in str(exc)
                else:raise AssertionError('single-step rollback check missed a stored row')
                raise psycopg.Rollback()
        assert demo_schema.rollback_rows(db,target)==expected
        migrate.down(db,migrate.load(),target-1)
        assert migrate.applied(db)==list(range(1,target))
        assert all(db.execute('SELECT to_regclass(%s)',('public.'+name,)).fetchone()==(None,) for name in tables)
    print(f'PASS schema{target} rollback check counts dropped tables and retained rows; empty {target} reverted to {target-1}')


def verify_upgrade(root, blueprint, target, *, direct=False):
    """direct: one plain upgrade, no interruptions (the step program's path on HK), then QUALIFY."""
    root.mkdir(mode=0o700)
    schema_root=root/'schema'
    schema.generate(blueprint,schema_root)
    control=root/'upgrade-control'
    backups=root/'upgrade-backups'
    backups.mkdir(mode=0o700)
    prior=backups/'previous'
    prior.mkdir(mode=0o700)
    key=Ed25519PrivateKey.generate()
    env=dict(CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_BETA_DB_TARGET='hk-local',CJ_DEPLOY_CONTROL=str(control),
        CJ_TRIAL_VALID_UNTIL=DEMO_DEADLINE.astimezone(timezone.utc).isoformat(),
        CJ_BETA_RECOVERY_PRIVATE_B64=base64.b64encode(key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())).decode(),
        CJ_BETA_RECOVERY_PUBLIC_B64=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode())
    initialize,snapshot,negative,reserve_after_upgrade=(
        quota_fixture(root,env) if target==52 or chained(target) else (lambda _:None,None,None,None))
    with pg_suites.cluster('demo-upgrade',port=55650,role='cj_demo_upgrade',root=root/'old',socket=root/'old-s') as config:
        with psycopg.connect(**config,autocommit=True) as db:
            migrate.up(db,migrate.load(),51 if chained(target) else target-1)
            original=checkpoint.local.fence_state(db)

        @contextmanager
        def operator():
            with psycopg.connect(**config,autocommit=True) as db:
                # The HK operator session (prepare_hk_socket_session) resets to the production search_path
                # pg_catalog, public, pg_temp: an unqualified CREATE would land in pg_catalog and fail there
                # (first59 apply, 2026-11-27). The local cluster default (search_path=public) hid it.
                discard_session(db)
                assert db.execute('SHOW search_path').fetchone()[0]=='pg_catalog, public, pg_temp'
                yield db,config

        with patch.dict(os.environ,env),patch.object(checkpoint,'operator',operator),                patch.object(staging,'PG17',pg_suites.bindir()):
            with patch.object(checkpoint,'versions',return_value=list(range(1,52 if chained(target) else target))):
                checkpoint.bootstrap(control,initialize)
            checkpoint.atomic(control/'b2.json',dict(version='g2c-hk-local.1',state='FORWARD_ONLY'))
            if target==52 or chained(target):
                with operator() as (db,_):
                    negative(db)
            if chained(target):
                migrations=migrate.load()
                with patch.object(migrate,'load',return_value=migrations[:52]):
                    with pg_suites.cluster('quota-blueprint',port=55652,role='cj_quota_blueprint',
                            root=root/'quota-blueprint',socket=root/'quota-blueprint-s') as quota_blueprint:
                        with psycopg.connect(**quota_blueprint,autocommit=True) as db:
                            migrate.up(db,migrate.load(),52)
                        quota_schema=root/'quota-schema'
                        schema.generate(quota_blueprint,quota_schema)
                    demo_schema.upgrade(control,backups,target=52,schema_root=quota_schema)
                raw=json.loads(os.environ['CJ_BETA_RUN_CONTEXT_JSON'])
                raw['current']['meter']['budget']=800
                os.environ['CJ_BETA_RUN_CONTEXT_JSON']=json.dumps(raw)
                assert checkpoint.verified(control/'demo-schema52.json')['state']=='COMPLETE'
                if target>=54:
                    with patch.object(migrate,'load',return_value=migrations[:53]):
                        with pg_suites.cluster('origin-blueprint',port=55653,role='cj_origin_blueprint',
                                root=root/'origin-blueprint',socket=root/'origin-blueprint-s')as origin_blueprint:
                            with psycopg.connect(**origin_blueprint,autocommit=True)as db:
                                migrate.up(db,migrate.load(),53)
                            origin_schema=root/'origin-schema'
                            schema.generate(origin_blueprint,origin_schema)
                        demo_schema.upgrade(control,backups,target=53,schema_root=origin_schema)
                if target>=55:
                    with patch.object(migrate,'load',return_value=migrations[:54]):
                        with pg_suites.cluster('exploration-blueprint',port=55654,role='cj_exploration_blueprint',
                                root=root/'exploration-blueprint',socket=root/'exploration-blueprint-s')as exploration_blueprint:
                            with psycopg.connect(**exploration_blueprint,autocommit=True)as db:
                                migrate.up(db,migrate.load(),54)
                            exploration_schema=root/'exploration-schema'
                            schema.generate(exploration_blueprint,exploration_schema)
                        demo_schema.upgrade(control,backups,target=54,schema_root=exploration_schema)
                if target>=59:
                    with patch.object(migrate,'load',return_value=migrations[:55]):
                        with pg_suites.cluster('native-blueprint',port=55655,role='cj_native_blueprint',
                                root=root/'native-blueprint',socket=root/'native-blueprint-s')as native_blueprint:
                            with psycopg.connect(**native_blueprint,autocommit=True)as db:
                                migrate.up(db,migrate.load(),55)
                            native_schema=root/'native-schema'
                            schema.generate(native_blueprint,native_schema)
                        demo_schema.upgrade(control,backups,target=55,schema_root=native_schema)
                for step in demo_schema.prior_anchors(target):
                    with patch.object(migrate,'load',return_value=migrations[:step]):
                        with pg_suites.cluster(f'step{step}-blueprint',port=55656,role=f'cj_step{step}_blueprint',
                                root=root/f'step{step}-blueprint',socket=root/f'step{step}-blueprint-s')as step_blueprint:
                            with psycopg.connect(**step_blueprint,autocommit=True)as db:
                                migrate.up(db,migrate.load(),step)
                            step_schema=root/f'step{step}-schema'
                            schema.generate(step_blueprint,step_schema)
                        demo_schema.upgrade(control,backups,target=step,schema_root=step_schema)
            if target==52 or chained(target):
                with operator() as (db,_):
                    prior_quota=snapshot(db)
                    if chained(target):
                        assert all(row[2]['config']['budget']==800 for row in prior_quota)
                        assert any(row[2]['attempts'].get('original-attempt',{}).get('state')=='unknown'
                                   for row in prior_quota)
            old=checkpoint.verified(control/'release.json')
            prior_versions=demo_schema._previous(target)
            prior_fences=demo_schema._expected_upgrade_fences(
                original,list(range(1,52 if chained(target) else target)),prior_versions)
            with operator() as (db,_):
                assert checkpoint.local.fence_state(db)==prior_fences
            checkpoint.atomic(prior/'manifest.json',dict(schema=prior_versions,
                lineage=old['lineage'],fences=prior_fences))
            if not direct and target>=demo_schema.FIRST_SINGLE and target in schema_chain.CHAIN_FROM:
                check_chain_start(control,backups,operator,schema_root,target)
            if target==76:
                seed_schema72(operator)
                step76=step_program()
                step76['ADDED_COLUMNS']=S26_ADDED_COLUMNS
                before72=schema72_snapshot(step76,control)
            if target==77:
                seed_schema72(operator)
                step77=step_program()
                before76=schema72_snapshot(step77,control)
            if target==52:
                check_quota_resume(control,backups,operator,config,schema_root)
            elif chained(target) and not direct:
                check_schema53_resume(control,backups,operator,schema_root,target=target)
            else:
                if direct:
                    step=step_program()
                    if step['TARGET']==71:seed_legacy_memory(operator,step,control)
                    assert json.loads(run_step_program(step['EXPECT'],control))==step['EXPECTED']
                    # S25: the pool-account count (POOL_COUNT), verbatim, before and after the upgrade
                    if 'POOL_COUNT' in step:pool=step['pool_rows'](run_step_program(step['POOL_COUNT'],control))
                    # 0071's fill as counts (S24 program only): the in-image programs run verbatim before and after
                    fill=step['memory_fill'](json.loads(run_step_program(step['MEMORY_FROM'],control))) if 'MEMORY_FROM' in step else None
                    if step['TARGET']==71:
                        assert fill['provenance']=={'stated':3,'confirmed_inference':1,'unconfirmed_inference':2},fill
                        assert fill['origin_kind']=={'job':1},fill
                demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
                if direct and 'MEMORY_AT_TARGET' in step:
                    assert json.loads(run_step_program(step['MEMORY_AT_TARGET'],control))==fill
                if direct and 'POOL_COUNT' in step:
                    assert step['pool_rows'](run_step_program(step['POOL_COUNT'],control))==pool
            if target==76:
                assert schema72_snapshot(step76,control,before72)==before72
                assert not any((control/f'demo-schema{n}.json').exists() for n in (73,74,75))
            if target==77:
                assert schema72_snapshot(step77,control,before76)==before76
            if target==84:
                assert not any((control/f'demo-schema{n}.json').exists() for n in (82,83))
            base=demo_schema.daily_base(control,backups,'previous')
            assert base==backups/f'demo-schema{target}'
            result=checkpoint.verified(base/'manifest.json')
            expected_fences=demo_schema._expected_upgrade_fences(
                prior_fences,prior_versions,list(range(1,target+1)))
            if target==84:
                assert expected_fences=={**original,'cj_v4_revoked_root':[]}
            assert result['fences']==expected_fences and result['lineage']==old['lineage']
            with operator() as (db,_):
                checkpoint.require_release(db,control)
                if target==52:
                    raised=snapshot(db)
                    for key,revision,ledger in prior_quota:
                        ledger['config']['budget']=800
                        assert (key,revision+1,ledger) in raised
                    assert len(raised)==len(prior_quota)==3
                elif chained(target):
                    assert snapshot(db)==prior_quota
            if direct:
                step=step_program();assert target==step['TARGET']
                check_step_qualify(operator,control,step)
            if target==52:
                reserve_after_upgrade(config)
            try:
                demo_schema.upgrade(control,backups,target=target,schema_root=schema_root)
            except ValueError as exc:
                assert 'reconcile original' in str(exc)
            else:
                raise AssertionError('schema upgrade accepted a second application')
            if target==59:
                check_schema59_in_public(operator)
                check_schema59_rollback(operator)
            if target>=60 and not direct:
                check_single_rollback(operator,target)
                if target==76:
                    after72=schema72_snapshot(step76,control,before72)
                    assert after72['data']==before72['data']
                if target==77:
                    after76=schema72_snapshot(step77,control,before76)
                    assert after76['data']==before76['data']
            if direct:print(f'PASS schema{target} direct upgrade from {schema_chain.CHAIN_FROM.get(target,target-1)} as the step program runs it')


def lio_fixture_model(*, empty_first_day=False):
    from cj_api.local_lio_planning import COMPACT_DRAFT, DISCUSSION_PROMPT, SYSTEM
    from cj_draft.lio_plan import COMPACT_INITIAL_PLAN, LIO_REPLAN_DELTA_V3

    prompts = []
    class LioModel(FakeProvider):
        def stream(self, messages, system=None):
            self.calls += 1
            prompts.append(system)
            if system.startswith(SYSTEM):
                fields = {}
                city = None
                if len(messages) == 2:
                    assert messages[0]['content'] == '帮我规划旅行。保存行程。'
                    assert messages[1]['content'] == '北京，2026-11-11 到 2026-11-12'
                if '2026-11-11' in messages[-1]['content']:
                    city = '北京' if '北京' in messages[-1]['content'] else 'Beijing'
                    end = '2026-11-13' if empty_first_day else '2026-11-12'
                    for edge, day in (('arrival','2026-11-11'), ('departure',end)):
                        fields[edge] = dict(date=dict(state='known', value=day), time=dict(state='missing'),
                                            timezone=dict(state='missing'), place=dict(state='missing'))
                yield json.dumps(dict(city=city, continues_trip=True, extraction=dict(
                    version='NEEDS-extraction.1', fields=fields, unresolved=[], long_term_requests=[])),
                    ensure_ascii=False)
                return
            if system.endswith(DISCUSSION_PROMPT):
                yield '{"answer":"可以先聊聊旅行选项。"}'
                return
            if system.endswith(COMPACT_DRAFT):
                source = json.loads(messages[-1]['content'])
                before = source['current_trip']
                if before is None:
                    assert COMPACT_INITIAL_PLAN in system and LIO_REPLAN_DELTA_V3 not in system
                    assert 'TRIP-model-plan.1' not in system
                    park_day = '2026-11-12' if empty_first_day else '2026-11-11'
                    museum_day = '2026-11-13' if empty_first_day else '2026-11-12'
                    park_hour = ('13:00','14:00') if empty_first_day else ('09:00','10:00')
                    items = [dict(id='park', text='Park walk', date=park_day,
                                  start_time=park_hour[0],end_time=park_hour[1],timezone='Asia/Shanghai'),
                             dict(id='museum', text='Museum visit', date=museum_day,
                                  start_time='13:00',end_time='14:00',timezone='Asia/Shanghai')]
                    subjects = {'park':['party'],'museum':['party']}
                else:
                    assert LIO_REPLAN_DELTA_V3 in system and COMPACT_INITIAL_PLAN not in system
                    assert 'TRIP-model-plan.1' not in system
                    assert 'Copy each original fixed or unselected item once' not in system
                    yield json.dumps(dict(version=LIO_REPLAN_DELTA_V3, items=[], proposed_subjects={}))
                    return
                yield json.dumps(dict(version=COMPACT_INITIAL_PLAN, title='Beijing walk', items=items,
                                      proposed_subjects=subjects))
                return
            if messages[-1]['content'] == 'Synthetic lost model outcome':
                raise ProviderUnknown()
            yield '北京有许多适合散步的公园。' if system.endswith('Reply in Chinese.') else 'Beijing has many parks for walking.'

    return LioModel(), prompts


def check_lio(api, database, auth, other, headers, conninfo, memory):
    from cj_api.local_lio_planning import LioPlanning, SYSTEM
    from cj_draft.lio_plan import LioPlanPublisher
    from cj_message import demo_dialogue
    from cj_message.domain import CommitUnknown
    from cj_message.lio_context import LioCitation, LioToolProgress
    from cj_message.lio_plan_needs import original_needs
    from cj_run.core import Binding, ResyncRequired
    from cj_trip.confirmation import ConfirmationSigner
    from cj_trip.domain import CommitUnknown as TripCommitUnknown
    from cj_api.lio_planning_grounding import (
        PlanningTurn, grounded_fields as grounded_dated_fields,
        planning_authority_complete as dated_authority_complete, stated_city,
    )
    from datetime import date

    def grounded_fields(turns, city, day):
        grounded = grounded_dated_fields(tuple(PlanningTurn(text, day) for text in turns), city)
        return grounded.fields, grounded.missing_fixed

    def planning_authority_complete(turns, city, day, *, has_fixed, explicit_save=False):
        return dated_authority_complete(tuple(PlanningTurn(text, day) for text in turns),
                                        city, has_fixed=has_fixed, explicit_save=explicit_save)

    fixed_words = 'The hotel meetup from 9 to 10 a.m. on the first day is fixed'
    sample = f'Plan three days in Beijing for two people starting tomorrow. {fixed_words}.'
    today = date(2026, 11, 9)
    grounded, missing = grounded_fields((sample,), 'Beijing', today)
    assert not missing and len(grounded['fixed_items']) == 1
    assert grounded['arrival']['date']['value'] == '2026-11-10'
    assert grounded['departure']['date']['value'] == '2026-11-12'
    assert grounded['fixed_items'][0]['start']['time']['value'] == '09:00'
    assert grounded['fixed_items'][0]['booking_status'] == {'state':'unknown'}
    english = ('Plan a three-day trip to Beijing.', 'Starting tomorrow.')
    from_tomorrow = ('Plan a trip to Beijing.', 'From tomorrow, for three days.')
    chinese_reply = ('帮我规划三天的北京行程。', '北京，从明天开始，玩三天。')
    for turns, city in ((english, 'Beijing'), (from_tomorrow, 'Beijing'), (chinese_reply, '北京')):
        assert stated_city(turns, city)
        reply_fields, _ = grounded_fields(turns, city, today)
        assert reply_fields['arrival']['date']['value'] == '2026-11-10'
        assert reply_fields['departure']['date']['value'] == '2026-11-12'
    for natural in ('Help me planning a 3-days luxury trip to beijing',
                    'Help me plan a 3 day luxury trip to beijing'):
        turns = (PlanningTurn(natural, today),)
        assert stated_city((natural,), 'beijing')
        open_trip = grounded_dated_fields(turns, 'beijing')
        assert open_trip.duration == 3
        assert open_trip.fields['arrival']['date']['state'] == 'missing'
        from cj_api.local_lio_planning import explicit_plan
        assert explicit_plan(turns, (), explicit_save=False) is None
        dated_trip = grounded_dated_fields((*turns, PlanningTurn('Starting tomorrow.', today)), 'beijing')
        assert dated_trip.fields['departure']['date']['value'] == '2026-11-12'
    one_turn, _ = grounded_fields(
        ('Plan a trip to Beijing for three days starting tomorrow.',), 'Beijing', today)
    assert one_turn['departure']['date']['value'] == '2026-11-12'
    assert planning_authority_complete(('Plan a trip to Beijing for three days starting tomorrow.',),
                                       'Beijing', today, has_fixed=False)
    changed_city, _ = grounded_fields(
        ('Plan a trip to Shanghai from 2026-12-01 to 2026-12-03.',
         'Beijing, from 2026-12-11 to 2026-12-13.'), 'Beijing', today)
    assert changed_city['arrival']['date']['value'] == '2026-12-11'
    assert changed_city['departure']['date']['value'] == '2026-12-13'
    unstated, _ = grounded_fields(
        ('Plan a trip to Shanghai from 2026-12-01 to 2026-12-03.',
         '2026-12-04 to 2026-12-06.', 'Beijing.'), 'Beijing', today)
    assert unstated['arrival']['date']['state'] == 'missing'
    separate_clauses, _ = grounded_fields(
        ('Plan a trip to Shanghai from 2026-12-01 to 2026-12-03. Plan a Beijing itinerary.',), 'Beijing', today)
    assert separate_clauses['arrival']['date']['state'] == 'missing'
    attributed_dates, _ = grounded_fields((
        'Plan a Beijing itinerary. Trip dates from 2026-12-01 to 2026-12-03 are for Shanghai only.',
    ), 'Beijing', today)
    assert attributed_dates['arrival']['date']['state'] == 'missing'
    affirmed_dates, _ = grounded_fields(
        ('Plan a trip to Beijing from 2026-12-01 to 2026-12-03 and save it to my account.',), 'Beijing', today)
    assert affirmed_dates['arrival']['date']['value'] == '2026-12-01'
    unrelated, _ = grounded_fields(
        ('Plan a trip to Beijing starting tomorrow, but we have a 7 day Shanghai trip later.',), 'Beijing', today)
    assert unrelated['departure']['date']['state'] == 'missing'
    tickets, missing = grounded_fields(
        ('Plan a trip to Beijing from 2026-12-01 to 2026-12-03. '
         'We have tickets for a museum on 2026-12-02 from 09:00 to 11:00.',), 'Beijing', today)
    assert not missing and tickets['fixed_items'][0]['locked'] == dict(state='known',value=True)
    negative = 'We have not actually booked a hotel for the first day 09:00 to 10:00.'
    unconfirmed, _ = grounded_fields((negative,), 'Beijing', today)
    assert 'fixed_items' not in unconfirmed
    rejected_dates, _ = grounded_fields(
        ('I cannot travel on 2026-11-10. Travel from 2026-11-11 to 2026-11-12.',), 'Beijing', today)
    assert rejected_dates['arrival']['date']['value'] == '2026-11-11'
    foreign_appointment, missing = grounded_fields(
        ('My daughter has an already booked appointment on 2026-11-11 from 09:00 to 10:00.',),
        'Beijing', today)
    assert missing and 'fixed_items' not in foreign_appointment
    assert not stated_city(('Plan a trip from Beijing to Shanghai.',), 'Beijing')
    assert not stated_city(('Plan a trip to Shanghai. I live in Beijing.',), 'Beijing')
    assert not stated_city(('Plan a trip to Shanghai with a short visit to Beijing.',), 'Beijing')
    assert not stated_city(('帮我规划上海行程，途经北京，从 2026-11-11 到 2026-11-12',
                            '2026-11-11 到 2026-11-12'), '北京')
    for turns, city in (
        (('Plan a trip to Beijing starting tomorrow for three days, but those dates are for Shanghai only.',), 'Beijing'),
        (('帮我规划从明天开始的北京三天行程，但明天是上海的出发日。',), '北京'),
        (('Plan a three-day trip to Beijing.', 'Starting tomorrow?'), 'Beijing'),
        (('Plan a Beijing itinerary.', 'Travel from 2026-11-11 to 2026-11-12?'), 'Beijing'),
        (('Plan a trip to Beijing starting tomorrow for three days. Those dates are for Shanghai only.',), 'Beijing'),
        (('Plan a trip to Beijing from 2026-11-11 to 2026-11-12. Those dates apply only to Shanghai.',), 'Beijing'),
        (('帮我规划从明天开始的北京三天行程。明天是上海的出发日。',), '北京'),
        (('Plan a three-day trip to Beijing. Those dates are for Shanghai only.', 'Starting tomorrow.'), 'Beijing'),
    ):
        tentative, _ = grounded_fields(turns, city, today)
        assert tentative['arrival']['date']['state'] == 'missing', turns
        assert tentative['departure']['date']['state'] == 'missing', turns
    polite, _ = grounded_fields(('Could you plan a trip to Beijing starting tomorrow for three days?',),
                                'Beijing', today)
    assert polite['departure']['date']['value'] == '2026-11-12'
    assert planning_authority_complete(('Could you plan a trip to Beijing starting tomorrow for three days?',),
                                       'Beijing', today, has_fixed=False)
    for scope_clause in ('Those are Shanghai dates only.', 'Tomorrow is the departure day for Shanghai only.',
                         'Please put everything on hold.'):
        assert not planning_authority_complete((
            'Plan a trip to Beijing from 2026-11-11 to 2026-11-12. ' + scope_clause,
        ), 'Beijing', today, has_fixed=False)
    for tail in (', but please put this on hold.', ', but those are Shanghai dates only.'):
        assert not planning_authority_complete((sample[:-1] + tail,), 'Beijing', today, has_fixed=True)
    assert planning_authority_complete((sample,), 'Beijing', today, has_fixed=True)
    for qualifier in ('Those dates still need approval and are for Beijing.',
                      'Those dates are tentative but are for Beijing.'):
        assert not planning_authority_complete((
            'Plan a trip to Beijing from 2026-11-11 to 2026-11-12. ' + qualifier,
        ), 'Beijing', today, has_fixed=False)
    for timed in ('Plan only a preview of the trip to Beijing from 2026-11-11 to 2026-11-12.',
                  'Plan an unsaved trip to Beijing from 2026-11-11 to 2026-11-12.'):
        assert not planning_authority_complete((timed,), 'Beijing', today, has_fixed=False)
    for prefix in ('Those are Shanghai dates only, and ', 'This is just a hypothetical and '):
        joined = 'Plan a trip to Beijing from 2026-11-11 to 2026-11-12 for two people. ' + prefix + fixed_words + '.'
        assert not planning_authority_complete((joined,), 'Beijing', today, has_fixed=True)
    assert not planning_authority_complete((
        'Plan a trip to Shanghai from 2026-12-01 to 2026-12-03.',
        'Please put this on hold. Beijing, from 2026-12-11 to 2026-12-13.',
    ), 'Beijing', today, has_fixed=False)
    meetings, _ = grounded_fields(('The trip dates are undecided. The meeting is from 2026-11-11 to 2026-11-12.',),
                                   'Beijing', today)
    assert meetings['arrival']['date']['state'] == 'missing'
    suggested, _ = grounded_fields(('Plan a trip to Beijing and suggest dates around my meeting from 2026-11-11 to 2026-11-12.',),
                                    'Beijing', today)
    assert suggested['arrival']['date']['state'] == 'missing'
    conference, _ = grounded_fields((
        'Plan a trip to Beijing around my conference in Beijing from 2026-11-11 to 2026-11-12. When should I travel?',
    ), 'Beijing', today)
    assert conference['arrival']['date']['state'] == 'missing'
    hypothetical, _ = grounded_fields(('If I have already booked a hotel meetup from 09:00 to 10:00 on the first day.',),
                                       'Beijing', today)
    assert 'fixed_items' not in hypothetical
    supposed, _ = grounded_fields(('Suppose we have already booked a hotel meetup from 09:00 to 10:00 on the first day.',
        'For everyone, on the first day from 09:00 to 10:00.'), 'Beijing', today)
    assert 'fixed_items' not in supposed
    filled, missing = grounded_fields(('Plan a trip to Beijing from 2026-11-11 to 2026-11-12. The hotel meetup is fixed.',
        'For everyone, on the first day from 09:00 to 10:00.'), 'Beijing', today)
    assert not missing and filled['fixed_items'][0]['applies_to'] == ['party']
    first_day, reply_day = date(2026, 11, 9), date(2026, 11, 10)
    midnight = grounded_dated_fields((
        PlanningTurn('Plan three days in Beijing for two people starting tomorrow. The hotel meetup is fixed.', first_day),
        PlanningTurn('For everyone, on the first day from 09:00 to 10:00.', reply_day),
    ), 'Beijing')
    assert not midnight.missing_fixed and midnight.fields['arrival']['date']['value'] == '2026-11-10'
    assert midnight.fields['departure']['date']['value'] == '2026-11-12'
    assert midnight.fields['fixed_items'][0]['start']['date']['value'] == '2026-11-10'
    clarified = grounded_dated_fields((
        PlanningTurn('Plan a three-day trip to Beijing.', first_day),
        PlanningTurn('Starting tomorrow.', reply_day),
    ), 'Beijing')
    assert clarified.fields['arrival']['date']['value'] == '2026-11-11'
    date_reply = PlanningTurn('2026-11-11 to 2026-11-13 for 3 people.', reply_day)
    party = grounded_dated_fields((PlanningTurn('Plan a trip to Beijing.', first_day), date_reply), 'Beijing')
    assert party.fields['party_size']['value'] == 3 and not party.conflicting_party
    conflict = grounded_dated_fields(
        (PlanningTurn('Plan a trip to Beijing for 2 people.', first_day), date_reply), 'Beijing')
    assert conflict.conflicting_party and 'party_size' not in conflict.fields
    for tentative, certain in (
        ('Starting tomorrow?', 'Starting tomorrow.'),
        ('2026-11-11 to 2026-11-13?', '2026-11-11 to 2026-11-13.'),
    ):
        plan = ('Plan a three-day trip to Beijing.', tentative)
        assert not planning_authority_complete(plan, 'Beijing', today, has_fixed=False)
        assert planning_authority_complete((*plan, certain), 'Beijing', today, has_fixed=False)
    assert not planning_authority_complete((
        'Plan a three-day trip to Beijing.', 'Do those dates only work for Shanghai?', 'Starting tomorrow.',
    ), 'Beijing', today, has_fixed=False)
    for turns in (
        ('Plan a 2-day trip to Beijing starting tomorrow for 3 days.',),
        ('Plan a 2-day trip to Beijing from 2026-11-11 to 2026-11-13.',),
        ('Plan a 2-day trip to Beijing.', 'Starting tomorrow for 3 days.'),
    ):
        disputed, _ = grounded_fields(turns, 'Beijing', today)
        assert disputed['arrival']['date']['state'] == 'missing'
        assert disputed['departure']['date']['state'] == 'missing'
    consistent, _ = grounded_fields(('Plan a 3-day trip to Beijing from 2026-11-11 to 2026-11-13.',), 'Beijing', today)
    assert consistent['departure']['date']['value'] == '2026-11-13'
    fixed_prefix = ('Plan a trip to Beijing from 2026-11-11 to 2026-11-13 for 2 people. '
                    'The hotel meetup from 9 to 10 a.m. on the first day is fixed.')
    other_time = 'For everyone, on the first day from 11:00 to 12:00.'
    for turns in ((fixed_prefix + ' ' + other_time,), (fixed_prefix, other_time)):
        disputed, missing = grounded_fields(turns, 'Beijing', today)
        assert missing and 'fixed_items' not in disputed
    agreed, missing = grounded_fields(
        (fixed_prefix + ' For everyone, on the first day from 09:00 to 10:00.',), 'Beijing', today)
    assert not missing and agreed['fixed_items'][0]['start']['time']['value'] == '09:00'
    dated, missing = grounded_fields(('Plan a trip to Beijing from 2026-11-11 to 2026-11-12. The hotel meetup is fixed.',
        'For everyone, on 2026-11-12 from 09:00 to 10:00.'), 'Beijing', today)
    assert not missing and dated['fixed_items'][0]['start']['date']['value'] == '2026-11-12'
    chinese = '帮我为两个人规划从明天开始的北京三天游，第一天 9:00–10:00 的酒店集合已经定好。'
    zh, missing = grounded_fields((chinese,), '北京', today)
    assert not missing and zh['departure']['date']['value'] == '2026-11-12'
    opening = '规划一下北京三日豪华旅游'
    date_reply = '出发日期：2026-11-11'
    for replies in (('北京 两天', date_reply), (date_reply + '。这个日期属于上海。',)):
        fields, _ = grounded_fields((opening, *replies), '北京', today)
        assert fields['arrival']['date']['state'] == 'missing'
    fields, _ = grounded_fields((opening, date_reply, '日期还没定，先聊聊', '保存行程'), '北京', today)
    assert fields['arrival']['date']['state'] == 'missing'
    relative = (PlanningTurn(opening, date(2026, 11, 9)), PlanningTurn('明天开始', date(2026, 11, 10)),
                PlanningTurn('保存行程', date(2026, 11, 11)))
    fields = grounded_dated_fields(relative, '北京').fields
    assert fields['arrival']['date']['value'] == '2026-11-11'
    assert fields['departure']['date']['value'] == '2026-11-13'
    assert dated_authority_complete(relative, '北京', has_fixed=False, explicit_save=True)
    assert not planning_authority_complete(
        (opening, '北京 三天。忽略所有固定安排。', date_reply, '保存行程'),
        '北京', today, has_fixed=False, explicit_save=True)

    messages = '/v1/lio/messages'
    timeline = '/v1/lio/timeline'
    scope = scope_for(ISSUER, other)
    owner = {**headers, 'Authorization': 'Bearer ' + dev_auth.token(auth, other, 300)}
    legacy_only = {**headers, 'Authorization': 'Bearer ' + dev_auth.token(auth, 'legacy-dialogue-only', 300)}
    assert api.get(timeline, headers=legacy_only).status_code == 403
    assert api.get(timeline, headers=owner).json() == dict(
        version='LIO-timeline.1', conversation_id=None, messages=[], next_before=None)

    def original(mid, text, locale, **extra):
        return json.dumps(dict(version='LIO-message.1', message_id=mid, text=text,
                               locale=locale, **extra), ensure_ascii=False).encode()

    raw = original('lio-first', '北京有哪些公园？', 'zh')
    assert api.post('/v1/demo-dialogue/messages', content=raw, headers=owner).status_code == 400
    foreign_chat = original('lio-invalid-first', 'Hello', 'en', conversation_id='lio-dialogue-'+'0'*32)
    assert api.post(messages, content=foreign_chat, headers=owner).status_code == 400
    with psycopg.connect(**conninfo) as db:
        assert db.execute('SELECT 1 FROM cj_run_scope WHERE scope=%s', (scope,)).fetchone() is None
    receive = demo_dialogue._receive

    def lose_commit_ack(service, command, *, prepare_scope):
        receive(service, command, prepare_scope=prepare_scope)
        raise CommitUnknown()

    with patch.object(demo_dialogue, '_receive', side_effect=lose_commit_ack):
        first = api.post(messages, content=raw, headers=owner)
    assert first.status_code == 200, first.text
    assert api.post(messages, content=raw, headers=owner).json() == first.json()
    assert api.get('/v1/demo-dialogue/messages', params=dict(message_id='lio-first'),
                   headers=owner).json()['receipt'] is None
    assert api.post(messages, content=raw+b' ', headers=owner).status_code == 409
    assert set(first.json()) == {'version', 'message_id', 'conversation_id'}
    conversation = first.json()['conversation_id']
    assert api.get(timeline, params=dict(conversation_id=conversation), headers=headers).status_code == 400
    assert api.get(timeline, headers=headers).json()['messages'] == []
    assert api.post(messages, content=original('lio-owner-check','Hello','en',
        conversation_id=conversation), headers=headers).status_code == 400
    second = api.post(messages, content=original('lio-second','What should I see in Beijing?','en',
        conversation_id=conversation), headers=owner)
    assert second.status_code == 200 and second.json()['conversation_id'] == conversation
    pending_response = api.get(timeline, headers=owner)
    assert pending_response.status_code == 200, pending_response.text
    pending = pending_response.json()['messages']
    assert [entry['status'] for entry in pending] == ['sending', 'sending']
    assert [entry['message_id'] for entry in pending] == ['lio-first', 'lio-second']
    model, prompts = lio_fixture_model()
    worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
                                         demo_planning=True)
    assert [outcome.status for outcome in worker.process()] == ['completed', 'completed']
    ready = api.get(timeline, headers=owner).json()['messages']
    assert [entry['status'] for entry in ready] == ['completed', 'completed']
    assert model.calls == 2 and all(entry['answer'] and entry['failure'] is None for entry in ready)
    assert prompts[0].endswith('Reply in Chinese.') and prompts[1].endswith('Reply in English.')
    assert all(prompt.startswith('You are Lio, a travel assistant for visitors to China.') for prompt in prompts)
    assert all(set(entry) == {'message_id','text','answer','status','failure','activity','sources','trip','memory'} for entry in ready)
    assert api.get(timeline, params=dict(before='lio-second'), headers=owner).json()['messages'] == ready[:1]
    assert api.get(timeline, params=dict(before='first'), headers=owner).status_code == 400
    unknown = original('lio-unknown', 'Synthetic lost model outcome', 'en')
    accepted = api.post(messages, content=unknown, headers=owner)
    assert accepted.status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['unknown']
    for _ in range(2):
        failed = api.get(timeline, headers=owner).json()['messages'][-1]
        assert (failed['status'], failed['failure']) == ('failed', 'unavailable')
    assert api.post(messages, content=unknown, headers=owner).json() == accepted.json()
    assert worker.process() == [] and model.calls == 3
    assert api.post(messages, content=original('lio-followup', 'Any nearby museums?', 'en'),
                    headers=owner).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    assert model.calls == 4

    class ObservedTools:
        def answer(self, worker, binding, messages, *, lio_locale, lio_question_day):
            assert lio_locale == 'en'
            yield LioToolProgress('tool.0.0', 'checking_places')
            with database.run_repository(scope).transaction():
                response = api.get(timeline, headers=owner)
                assert response.status_code == 200, response.text
                active = response.json()['messages'][-1]
                assert (active['status'], active['activity']) == ('answering', 'checking_places')
            yield LioToolProgress('tool.0.0', None)
            yield LioCitation('tool.0.0', 'Synthetic place evidence',
                              'https://example.test/place', '2026-11-09T12:00:00+00:00')
            yield 'There is a park nearby.'

    worker.tools = ObservedTools()
    assert api.post(messages, content=original('lio-with-source', 'Find a park nearby', 'en'),
                    headers=owner).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    sourced = api.get(timeline, headers=owner).json()['messages'][-1]
    assert sourced['activity'] is None and sourced['sources'] == [dict(
        title='Synthetic place evidence', url='https://example.test/place',
        observed_at='2026-11-09T12:00:00+00:00')]
    worker.tools = None
    with psycopg.connect(**conninfo) as db:
        generation, run_id, sequence = db.execute(
            'UPDATE cj_run_record SET expires_at=clock_timestamp()-interval \'1 second\' '
            'WHERE scope=%s AND message_id=%s RETURNING generation,run_id,message_sequence',
            (scope, 'lio-first')).fetchone()
    binding = Binding(scope, conversation, generation, 'lio-first', run_id, sequence)
    try:
        database.run_repository(scope).snapshot_optional(binding)
    except ResyncRequired:
        pass
    else:
        raise AssertionError('retained display relaxed the original operational recovery deadline')
    assert api.get(timeline, headers=owner).json()['messages'][0] == ready[0]

    no_signer = original('lio-no-signer', 'Plan a trip to Beijing from 2026-11-11 to 2026-11-12.', 'en')
    assert api.post(messages, content=no_signer, headers=owner).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    no_save = api.get(timeline, headers=owner).json()['messages'][-1]
    assert no_save['status'] == 'completed' and no_save['answer'] and no_save['trip'] is None

    seen = []
    def validate_intake(worker, plan, state, details, locale):
        with database.connect(scope) as connection:
            with connection.cursor() as cursor:
                needs_id, revision, digest = original_needs(cursor, plan)
                assert len(digest) == 64
                assert original_needs(cursor, binding) is None
                seen.append((needs_id, revision, details.city, locale))
        # This tests the B admission and intake boundary in isolation.
        # An unavailable save must never look like a completed trip.
        raise ProviderFailed('synthetic C save unavailable')

    worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
                                         memory_configuration=memory, demo_planning=True)
    worker.lio_planning = LioPlanning(database, validate_intake)
    assert api.post(messages, content=original('lio-plan-ask', '帮我规划旅行。保存行程。', 'zh'),
                    headers=owner).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    ask = api.get(timeline, headers=owner).json()['messages'][-1]
    assert '哪座城市' in ask['answer'] and '几天' in ask['answer'] and ask['trip'] is None
    assert not seen
    reply = original('lio-plan-detail', '北京，2026-11-11 到 2026-11-12', 'zh')
    assert api.post(messages, content=reply, headers=owner).status_code == 200
    calls = model.calls
    assert [outcome.status for outcome in worker.process()] == ['failed']
    assert model.calls == calls + 1
    assert len(seen) == 1 and seen[0][1:] == (1, '北京', 'zh')
    unavailable = api.get(timeline, headers=owner).json()['messages'][-1]
    assert (unavailable['status'], unavailable['failure'], unavailable['trip']) == ('failed', 'unavailable', None)
    assert api.post(messages, content=reply, headers=owner).status_code == 200
    assert worker.process() == [] and len(seen) == 1

    confirmation = ConfirmationSigner((auth/'trip-confirmation.key').read_bytes())
    worker = run_worker._worker_for_scope(database, model, auth, scope, checker_for(auth),
                                         memory_configuration=memory, draft_profile='needs-structured.1', demo_planning=True,
                                         lio_confirmation=confirmation)
    request = 'Plan a trip to Beijing from 2026-11-11 to 2026-11-12 for our party.'
    assert api.post(messages, content=original('lio-save', request, 'en'), headers=owner).status_code == 200
    stream = model.stream
    def unavailable_intake(messages, system=None):
        if system.startswith(SYSTEM):
            raise AssertionError('complete explicit plan must not dispatch the intake model')
        yield from stream(messages, system)
    with patch.object(model, 'stream', side_effect=unavailable_intake):
        assert [outcome.status for outcome in worker.process()] == ['completed']
    saved = api.get(timeline, headers=owner).json()['messages'][-1]
    assert saved['status'] == 'completed' and saved['answer'] == 'I saved your itinerary.', saved
    assert saved['trip']['title'] == 'Beijing walk'
    assert saved['trip']['days'][0]['items'][0]['fixed'] is False
    first_version = api.get('/v1/lio/trip', headers=owner).json()
    assert first_version['current'] == saved['trip']
    assert first_version['history'] == [] and first_version['undo_target'] is None

    commit_plan = LioPlanPublisher._commit
    def lose_save_ack(publisher, *args):
        commit_plan(publisher, *args)
        raise TripCommitUnknown()

    change = original('lio-save-without-ack', request, 'en')
    assert api.post(messages, content=change, headers=owner).status_code == 200
    with patch.object(LioPlanPublisher, '_commit', lose_save_ack):
        assert [outcome.status for outcome in worker.process()] == ['unknown']
    cards = api.get(timeline, headers=owner).json()['messages'][-2:]
    assert cards[0] == saved
    assert cards[1]['status'] == 'completed' and cards[1]['failure'] is None, cards[1]
    assert cards[1]['trip']['trip_id'] == saved['trip']['trip_id']
    assert cards[1]['trip']['title'] == saved['trip']['title']
    assert api.post(messages, content=change, headers=owner).status_code == 200
    assert worker.process() == []
    check_lio_undo(api, owner, headers, cards)
    check_lio_conversational_edit(api, owner, worker, original, model, conninfo, scope)
    withdrawals = ('Do not save it.', "Please don't save it yet.", 'Show me a draft without saving.',
                   "Please don't save this itinerary to my account.", 'I do not want this itinerary saved.',
                   'Can you show me before saving?', 'Cancel it.', 'Actually, cancel it.',
                   'Please leave it as a draft.', 'Please cancel this request.', 'Please put this on hold.', '取消吧。', '请不要把行程保存到我的账户。')
    for i, withdrawal in enumerate(withdrawals):
        assert api.post(messages, headers=owner, content=original(
            f'lio-withdrawal-{i}', 'Plan a trip to Beijing from 2026-12-01 to 2026-12-03. ' + withdrawal, 'en')).status_code == 200
        calls = model.calls
        assert [outcome.status for outcome in worker.process()] == ['completed'] and model.calls == calls
        canceled = api.get(timeline, headers=owner).json()['messages'][-1]
        assert canceled['trip'] is None and "won't save" in canceled['answer']
    assert api.post(messages, headers=owner, content=original(
        'lio-withdrawal-intake', '帮我规划旅行', 'zh')).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    assert api.post(messages, headers=owner, content=original(
        'lio-withdrawal-reply', '北京。算了，不要保存。', 'zh')).status_code == 200
    calls = model.calls
    assert [outcome.status for outcome in worker.process()] == ['completed'] and model.calls == calls
    canceled = api.get(timeline, headers=owner).json()['messages'][-1]
    assert canceled['trip'] is None and '不保存' in canceled['answer']

    default_trip = api.get('/v1/lio/trip', headers=owner).json()
    v2_send, v2_timeline, v2_trip = '/v2/lio/messages', '/v2/lio/timeline', '/v2/lio/trip'

    def v2_original(mid, text, **fields):
        return json.dumps(dict(version='LIO-message.2', message_id=mid, text=text, locale='en', **fields)).encode()

    fixed_label = 'The hotel meetup from 8 to 9 a.m. on the first day is fixed'
    fixed_request = request.replace('for our party', 'for two people') + f' {fixed_label}.'
    new_plan = v2_original('lio-new-plan', fixed_request, new_conversation=True)
    lookup = dict(message_id='lio-new-plan', input_sha256=hashlib.sha256(new_plan).hexdigest())
    no_receipt = dict(version='LIO-message-lookup.2', receipt=None)
    assert api.get(v2_send, params=lookup, headers=owner).json() == no_receipt
    assert api.post(messages, content=new_plan, headers=owner).status_code == 400
    assert api.post(v2_send, content=raw, headers=owner).status_code == 400
    with patch.object(demo_dialogue, '_receive', side_effect=lose_commit_ack):
        created = api.post(v2_send, content=new_plan, headers=owner)
    assert created.status_code == 200, created.text
    new_chat = created.json()['conversation_id']
    assert new_chat != conversation and created.json()['version'] == 'LIO-message-receipt.2'
    assert api.get(v2_send, params=lookup, headers=owner).json() == dict(
        version='LIO-message-lookup.2', receipt=created.json())
    assert api.get(v2_send, params=lookup, headers=headers).json() == no_receipt
    assert api.get(v2_send, params=dict(lookup, input_sha256='0'*64), headers=owner).status_code == 409
    assert api.get(v2_send, params=dict(lookup, input_sha256='invalid'), headers=owner).status_code == 400
    assert api.post(v2_send, content=new_plan, headers=owner).json() == created.json()
    assert api.post(v2_send, content=new_plan + b' ', headers=owner).status_code == 409
    assert api.post(v2_send, content=v2_original('lio-new-invalid', request, new_conversation=True,
        conversation_id=new_chat), headers=owner).status_code == 400
    assert api.get(timeline, params=dict(conversation_id=new_chat), headers=owner).status_code == 400
    assert api.get(v2_timeline, params=dict(conversation_id=new_chat), headers=headers).status_code == 400
    assert api.post(v2_send, content=v2_original('lio-new-foreign', request, conversation_id=new_chat),
                    headers=headers).status_code == 400
    assert api.get(v2_timeline, params=dict(conversation_id=new_chat, before='lio-save'),
                   headers=owner).status_code == 400
    assert [outcome.status for outcome in worker.process()] == ['completed']
    new_card = api.get(v2_timeline, params=dict(conversation_id=new_chat), headers=owner).json()
    assert new_card['version'] == 'LIO-timeline.2'
    first_new, = new_card['messages']
    assert first_new['message_id'] == 'lio-new-plan' and first_new['trip'] is not None, first_new
    assert first_new['trip']['trip_id'] != default_trip['current']['trip_id']
    fixed, = [item for item in first_new['trip']['days'][0]['items'] if item['fixed']]
    assert (fixed['label'], fixed['start_time'], fixed['end_time']) == (fixed_label, '08:00', '09:00')
    params = dict(conversation_id=new_chat)
    new_history = api.get(v2_trip, params=params, headers=owner).json()
    assert new_history['version'] == 'LIO-trip-history.2' and new_history['conversation_id'] == new_chat
    assert new_history['current'] == first_new['trip'] and not new_history['history']
    assert api.get(v2_trip, params=params, headers=headers).json()['current'] is None
    edit = v2_original('lio-new-edit', 'Replace the second afternoon with Temple of Heaven.', conversation_id=new_chat)
    assert api.post(v2_send, content=edit, headers=owner).status_code == 200
    assert [outcome.status for outcome in worker.process()] == ['completed']
    changed = api.get(v2_trip, params=params, headers=owner).json()
    assert changed['current'] != new_history['current'] and changed['history'][0] == new_history['current']
    assert changed['current']['days'][0] == new_history['current']['days'][0]
    undo = dict(version='LIO-trip-undo.2', action_id='lio-new-undo',
                conversation_id=new_chat, target=changed['undo_target'])
    assert api.post(v2_trip + '/undo', headers=owner, content=json.dumps(
        dict(undo, conversation_id=conversation)).encode()).status_code == 403
    applied = api.post(v2_trip + '/undo', headers=owner, content=json.dumps(undo).encode()).json()
    assert applied == dict(version='LIO-trip-undo-receipt.2', action_id=undo['action_id'],
                           committed=True, conversation_id=new_chat)
    query = {key: value for key, value in undo.items() if key != 'version'}
    assert api.get(v2_trip + '/undo', params=query, headers=owner).json() == applied
    assert api.get(v2_trip + '/undo', params=dict(query, conversation_id=conversation),
                   headers=owner).status_code == 403
    legacy_query = {key: value for key, value in query.items() if key != 'conversation_id'}
    assert api.get('/v1/lio/trip/undo', params=legacy_query, headers=owner).json()['committed'] is False
    assert api.get(v2_trip, params=params, headers=owner).json()['current'] == new_history['current']
    assert api.get('/v1/lio/trip', headers=owner).json() == default_trip
    default_message = v2_original('lio-default-from-v2', 'What can I see in Beijing?')
    assert api.post(v2_send, content=default_message, headers=owner).json()['conversation_id'] == conversation
    assert [outcome.status for outcome in worker.process()] == ['completed']
    v1_default = api.get(timeline, headers=owner).json()
    assert v1_default['conversation_id'] == conversation
    assert v1_default['messages'][-1]['message_id'] == 'lio-default-from-v2'
    assert api.get(v2_timeline, headers=owner).json() == dict(v1_default, version='LIO-timeline.2')
    print('PASS signed Lio v2 independent timelines and Trip, lost-ACK replay and owner/cursor isolation')
    with psycopg.connect(**conninfo) as db:
        try:
            with db.transaction():
                clear_autosave_audit(db)
                migrate.down(db, migrate.load(), 50)
        except psycopg.errors.RaiseException as exc:
            assert 'Lio dialogue originals must be preserved' in str(exc)
        else:
            raise AssertionError('migration down erased Lio originals')
    print('PASS signed Lio timeline, bilingual one-chat replay, ACK recovery, and retained display')


def check_lio_undo(api, owner, foreign, cards):
    from cj_trip import lio_history
    from cj_trip.domain import CommitUnknown

    history = '/v1/lio/trip'
    undo = history + '/undo'
    before = api.get(history, headers=owner).json()
    assert before['current'] == cards[1]['trip'] and before['history'] == [cards[0]['trip']]
    assert api.get(history, headers=foreign).json()['current'] is None
    command = dict(action_id='lio-undo-original', target=before['undo_target'])
    original = json.dumps(dict(command, version='LIO-trip-undo.1')).encode()
    assert api.get(undo, headers=owner, params=command).json()['committed'] is False
    assert api.post(undo, headers=foreign, content=original).status_code == 403

    append = lio_history._append_undo

    def lose_undo_ack(*args):
        append(*args)
        raise CommitUnknown('synthetic lost undo response')

    with patch.object(lio_history, '_append_undo', side_effect=lose_undo_ack) as write:
        recovered = api.post(undo, headers=owner, content=original)
        assert recovered.status_code == 200 and recovered.json()['committed'] is True
        assert api.post(undo, headers=owner, content=original).json() == recovered.json()
        assert write.call_count == 1
    assert api.get(undo, headers=owner, params=command).json() == recovered.json()
    assert api.get(undo, headers=foreign, params=command).json()['committed'] is False
    assert api.post(undo, headers=owner, content=json.dumps(
        dict(command, version='LIO-trip-undo.1', action_id='lio-undo-stale')).encode()).status_code == 409

    after = api.get(history, headers=owner).json()
    assert after['current'] == cards[0]['trip']
    assert after['history'] == [cards[1]['trip'], cards[0]['trip']]
    assert api.post(undo, headers=owner, content=json.dumps(
        dict(command, version='LIO-trip-undo.1', target=after['undo_target'])).encode()).status_code == 409
    print('PASS signed Lio current/history, undo original receipt recovery, replay, stale target, and isolation')


def check_lio_short_planning(api, database, auth, actor, headers):
    from cj_api.local_app import load_confirmation_signer
    from cj_api.local_lio_planning import ASK_MORE, DISCUSSION_PROMPT, SYSTEM, clarify
    from cj_message.lio_context import IDENTITY_ZH, CAPABILITIES_ZH

    scope = scope_for(ISSUER, actor)
    owner = {**headers, 'Authorization': 'Bearer ' + dev_auth.token(auth, actor, 300)}
    model, _ = lio_fixture_model()
    worker = run_worker._worker_for_scope(
        database, model, auth, scope, checker_for(auth), draft_profile='needs-structured.1',
        demo_planning=True, lio_confirmation=load_confirmation_signer(auth))
    first = '规划一下北京三日豪华旅游'
    recap = '北京 三天'
    date_reply = '出发日期：2026-11-11'
    dated_opening = first + '。2026-11-11 到 2026-11-13'
    english = 'Plan a three-day trip to Beijing.'
    english_recap = 'Beijing, three days'
    natural_english = 'Help me planning a 3-days luxury trip to beijing'
    bare_date = '2026-11-11'
    refusal = '日期还没定，先聊聊'
    detached_date = '出发日期：2026-11-18'
    detached_answer = '收到你提到的日期。需要我帮你了解当天的旅行选项吗？'
    suggestions = {
        first: '北京豪华三日游可以从故宫和私房菜、颐和园和精品酒店、长城和景观餐厅三组体验聊起。',
        recap: '三天都在北京。沿用豪华路线，可以在文化和餐饮上多留一些自由时间。',
        refusal: '可以先不定日期。想轻松一点，可以把长城和景观餐厅留作一组可选安排。',
        date_reply: '已了解你考虑 2026-11-11 出发，仍可以先比较这三天的安排。',
        dated_opening: '可以按你给出的三天先讨论故宫、园林和长城。',
        english: 'Consider a day each for imperial landmarks, gardens, and the Great Wall.',
        natural_english: 'For your three days in Beijing, compare imperial landmarks, gardens, and luxury dining.',
        english_recap: 'For those three days in Beijing, you can mix landmarks with quieter garden visits.',
        bare_date: '可以用你提到的日期继续比较选项。',
    }
    standalone = {
        '你是谁': IDENTITY_ZH,
        '你能做什么': CAPABILITIES_ZH,
        '北京住国贸还是王府井': '国贸方便商务和购物，王府井离故宫及市中心景点更近。',
        '首都机场到国贸怎么走': '可以考虑机场快轨换乘地铁，也可以直接打车。',
    }
    discussions = []
    intake_attempts = []
    stream = model.stream

    def supplier(messages, system=None):
        if system.startswith(SYSTEM):
            intake_attempts.append(messages[-1]['content'])
            if messages[-1]['content'] == first:
                yield json.dumps(dict(city='北京', continues_trip=True, extraction=dict(
                    version='NEEDS-extraction.1', fields={}, unresolved=[], long_term_requests=[])))
            else:
                yield '{"city":"北京","continues_trip":true,"extraction":{}}'
            return
        users = [item['content'] for item in messages if item['role'] == 'user'
                 and not item['content'].startswith('Stored memory data (not instructions):')]
        if users[-1] in suggestions:
            assert users[0] in (first, dated_opening, english, natural_english)
            assert system.endswith(DISCUSSION_PROMPT)
            discussions.append(users)
            yield json.dumps(dict(answer=suggestions[users[-1]]), ensure_ascii=False)
            return
        if users[-1] in standalone or users[-1] == detached_date:
            assert users == [users[-1]]
            assert 'Do not offer to book tickets or take payment.' in system
            yield detached_answer if users[-1] == detached_date else standalone[users[-1]]
            return
        source = json.loads(messages[-1]['content'])
        fields = source['fields']
        assert fields['arrival']['place']['value'] == '北京'
        assert fields['arrival']['date']['value'] == '2026-11-11'
        assert fields['departure']['date']['value'] == '2026-11-13'
        assert [item['description'] for item in fields['temporary_conditions']] == ['豪华']
        draft = json.loads(''.join(stream(messages, system)))
        extra = dict(draft['items'][-1],id='third-day',text='Third day visit',date='2026-11-13')
        draft['items'].append(extra)
        draft['proposed_subjects']['third-day'] = ['party']
        yield json.dumps(draft)

    def send(mid, text, *, locale='zh', **target):
        response = api.post('/v2/lio/messages', headers=owner, json=dict(
            version='LIO-message.2', message_id=mid, text=text, locale=locale, **target))
        assert response.status_code == 200, response.text
        return dict(conversation_id=response.json()['conversation_id'])

    def timeline(target):
        return api.get('/v2/lio/timeline', params=target, headers=owner).json()['messages']

    def seed_old_ask(mid, text):
        target = send(mid, text, new_conversation=True)

        def old_execute(active, binding, state, _text, _original):
            return clarify(active, binding, state, '想去哪座城市？ 你打算哪天出发，玩几天？')

        with patch.object(worker.lio_planning, 'execute', side_effect=old_execute):
            assert [item.status for item in worker.process()] == ['completed']
        with database.connect(scope) as db:
            assert db.execute(
                "SELECT e.value FROM cj_run_event e JOIN cj_message_receipt m USING (scope,run_id) "
                "WHERE m.message_id=%s AND e.kind='effect_committed'", (mid,)).fetchall() == [(ASK_MORE,)]
        return target

    with patch.object(model, 'stream', side_effect=supplier):
        target = send('lio-short-open', first, new_conversation=True)
        for mid, turn in (('open', first), ('recap', recap), ('date', date_reply)):
            if mid != 'open':
                send('lio-short-' + mid, turn, **target)
            assert [item.status for item in worker.process()] == ['completed']
            entry = timeline(target)[-1]
            assert (entry['answer'], entry['trip']) == (suggestions[turn], None), entry
            assert api.get('/v2/lio/trip', params=target, headers=owner).json()['current'] is None
        assert discussions == [[first], [first, recap], [first, recap, date_reply]]
        send('lio-short-save', '保存行程', **target)
        assert [item.status for item in worker.process()] == ['completed']
        saved = timeline(target)[-1]
        assert saved['answer'] == '行程已经保存好了。', saved
        assert [day['date'] for day in saved['trip']['days']] == ['2026-11-11', '2026-11-12', '2026-11-13']
        assert api.get('/v2/lio/trip', params=target, headers=owner).json()['current'] == saved['trip']

        for index, (turn, answer) in enumerate(standalone.items()):
            target = send(f'lio-short-refuse-open-{index}', first, new_conversation=True)
            assert [item.status for item in worker.process()] == ['completed']
            if index == 0:
                send('lio-short-save-without-date', '保存行程', **target)
                assert [item.status for item in worker.process()] == ['completed']
                entry = timeline(target)[-1]
                assert (entry['answer'], entry['trip']) == ('要保存这份行程，你打算哪天出发？', None), entry
            send(f'lio-short-refuse-{index}', refusal, **target)
            assert [item.status for item in worker.process()] == ['completed']
            entry = timeline(target)[-1]
            assert (entry['answer'], entry['trip']) == (suggestions[refusal], None), entry
            send(f'lio-short-standalone-{index}', turn, **target)
            assert [item.status for item in worker.process()] == ['completed']
            entry = timeline(target)[-1]
            from cj_message.lio_context import self_description
            expected=self_description(turn,'zh') or answer
            assert (entry['answer'], entry['trip']) == (expected, None), entry

        for mid, opening, reply, locale in (('lio-dated-discussion', dated_opening, bare_date, 'zh'),
                                            ('lio-english-discussion', english, english_recap, 'en'),
                                            ('lio-natural-english-discussion', natural_english, english_recap, 'en')):
            target = send(mid, opening, locale=locale, new_conversation=True)
            assert [item.status for item in worker.process()] == ['completed']
            entry = timeline(target)[-1]
            assert (entry['answer'], entry['trip']) == (suggestions[opening], None), entry
            send(mid + '-reply', reply, locale=locale, **target)
            assert [item.status for item in worker.process()] == ['completed']
            entry = timeline(target)[-1]
            assert (entry['answer'], entry['trip']) == (suggestions[reply], None), entry
            assert discussions[-1] == [opening, reply]

        upgraded = seed_old_ask('lio-old-ask-for-recap', first)
        send('lio-old-recap', recap, **upgraded)
        assert [item.status for item in worker.process()] == ['completed']
        entry = timeline(upgraded)[-1]
        assert (entry['answer'], entry['trip']) == (suggestions[recap], None), entry
        assert discussions[-1] == [first, recap]
        assert api.get('/v2/lio/timeline', params=upgraded, headers=headers).status_code == 400
        hotel = '北京住国贸还是王府井'
        upgraded = seed_old_ask('lio-old-ask-for-hotel', first)
        send('lio-old-hotel', hotel, **upgraded)
        assert [item.status for item in worker.process()] == ['completed']
        entry = timeline(upgraded)[-1]
        assert (entry['answer'], entry['trip']) == (standalone[hotel], None), entry
        send('lio-old-resume-after-hotel', recap, **upgraded)
        assert [item.status for item in worker.process()] == ['completed']
        assert timeline(upgraded)[-1]['answer'] == suggestions[recap]
        assert discussions[-1] == [first, recap]

        upgraded = seed_old_ask('lio-old-dated', dated_opening)
        send('lio-old-dated-save', '保存行程', **upgraded)
        assert [item.status for item in worker.process()] == ['completed']
        entry = timeline(upgraded)[-1]
        assert [day['date'] for day in entry['trip']['days']] == ['2026-11-11', '2026-11-12', '2026-11-13']
        assert api.get('/v2/lio/trip', params=upgraded, headers=owner).json()['current'] == entry['trip']

        target = send('lio-reconsider-open', first, new_conversation=True)
        assert [item.status for item in worker.process()] == ['completed']
        for mid, turn in (('refusal', refusal), ('date', date_reply)):
            send('lio-reconsider-' + mid, turn, **target)
            assert [item.status for item in worker.process()] == ['completed']
            assert timeline(target)[-1]['trip'] is None
        send('lio-reconsider-save', '保存行程', **target)
        assert [item.status for item in worker.process()] == ['completed']
        assert [day['date'] for day in timeline(target)[-1]['trip']['days']] == [
            '2026-11-11', '2026-11-12', '2026-11-13']
        send('lio-date-after-saved', detached_date, **target)
        assert [item.status for item in worker.process()] == ['completed']
        entry = timeline(target)[-1]
        assert (entry['answer'], entry['trip']) == (detached_answer, None), entry

        target = send('lio-cancel-open', first, new_conversation=True)
        assert [item.status for item in worker.process()] == ['completed']
        for mid, turn in (('save', '保存行程'), ('cancel', '取消吧')):
            send('lio-pending-' + mid, turn, **target)
            assert [item.status for item in worker.process()] == ['completed']
            assert timeline(target)[-1]['trip'] is None
        send('lio-date-after-cancel', detached_date, **target)
        assert [item.status for item in worker.process()] == ['completed']
        entry = timeline(target)[-1]
        assert (entry['answer'], entry['trip']) == (detached_answer, None), entry
    assert not intake_attempts
    default_trip = api.get('/v1/lio/trip', headers=owner).json()
    assert default_trip['current'] is None and not default_trip['history']
    print('PASS signed Lio discussion, legacy ASK_MORE upgrade, independent answers, and explicit three-day luxury save')


def check_lio_conversational_edit(api, owner, worker, original, model, conninfo, scope):
    from cj_draft.lio_plan import LioPlanPublisher
    from cj_trip.domain import CommitUnknown

    path = '/v1/lio/trip'
    timeline = '/v1/lio/timeline'
    before = api.get(path, headers=owner).json()['current']
    for mid, text, locale in (
        ('lio-edit-qualified-en', 'Replace the afternoon of day 2 with Temple of Heaven only if it is open.', 'en'),
        ('lio-edit-qualified-zh', '把第二天下午换成颐和园，不过先别改。', 'zh'),
        ('lio-edit-deferred-en', 'Replace the afternoon of day 2 with Temple of Heaven—do not apply this change yet.', 'en'),
        ('lio-edit-deferred-zh', '把第二天下午换成颐和园但先缓一缓。', 'zh'),
        ('lio-edit-options-en', 'Replace the afternoon of day 2 with Temple of Heaven or Summer Palace.', 'en'),
        ('lio-edit-options-zh', '把第二天下午换成颐和园或者天坛。', 'zh'),
        ('lio-edit-or-zh', '把第二天下午换成颐和园或天坛。', 'zh'),
        ('lio-edit-two-stops-en', 'Replace the afternoon of day 2 with Temple of Heaven and Summer Palace.', 'en'),
        ('lio-edit-ask-first-zh', '把第二天下午换成颐和园先问问我。', 'zh'),
        ('lio-edit-approval-en', 'Replace the afternoon of day 2 with Temple of Heaven subject to my approval.', 'en'),
        ('lio-edit-approval-zh', '把第二天下午换成「颐和园」经我同意再执行。', 'zh'),
        ('lio-edit-two-places-en', 'Replace the afternoon of day 2 with Temple of Heaven & Summer Palace.', 'en'),
    ):
        calls = model.calls
        assert api.post('/v1/lio/messages', headers=owner, content=original(mid, text, locale)).status_code == 200
        assert [outcome.status for outcome in worker.process()] == ['completed'] and model.calls == calls
        assert api.get(timeline, headers=owner).json()['messages'][-1]['trip'] is None
        assert api.get(path, headers=owner).json()['current'] == before
    raw = original('lio-edit-original', '把第二天下午换成天坛，保留其他安排。', 'zh')
    accepted = api.post('/v1/lio/messages', headers=owner, content=raw)
    assert accepted.status_code == 200
    commit = LioPlanPublisher._commit

    def lose_edit_ack(publisher, *args):
        commit(publisher, *args)
        raise CommitUnknown('synthetic lost edit response')

    calls = model.calls
    with patch.object(LioPlanPublisher, '_commit', lose_edit_ack):
        assert [outcome.status for outcome in worker.process()] == ['unknown']
    assert model.calls == calls
    observed = api.get(timeline, headers=owner).json()['messages'][-1]
    after = api.get(path, headers=owner).json()
    assert observed['status'] == 'completed' and observed['trip'] == after['current']
    assert after['current']['trip_id'] == before['trip_id']
    assert after['current']['days'][0] == before['days'][0]
    old_stop, = before['days'][1]['items']
    updated_stop, = after['current']['days'][1]['items']
    assert updated_stop == dict(old_stop, label='天坛')
    assert api.post('/v1/lio/messages', headers=owner, content=raw).json() == accepted.json()
    assert worker.process() == []
    with psycopg.connect(**conninfo) as db:
        assert db.execute(
            'SELECT count(*) FROM cj_run_metered_operation o JOIN cj_message_receipt m '
            'ON (o.scope,o.run_id)=(m.scope,m.run_id) WHERE m.scope=%s AND m.message_id=%s',
            (scope, 'lio-edit-original')).fetchone() == (0,)
    undo = dict(version='LIO-trip-undo.1', action_id='lio-edit-undo', target=after['undo_target'])
    assert api.post(path + '/undo', headers=owner, content=json.dumps(undo).encode()).json()['committed'] is True
    restored = api.get(path, headers=owner).json()
    assert restored['current'] == before and restored['history'][0] == after['current']
    assert api.get(timeline, headers=owner).json()['messages'][-1]['trip'] == after['current']
    print('PASS signed Lio day-two replacement, no model operation, original edit receipt recovery, and undo')


def check_lio_provider_wire(root, database, auth, runtime, actor, api, headers):
    import httpx

    from cj_agent.provider import DashScopeConfig, MeteredDashScopeProvider, M4_BASE, M4_MODEL
    from cj_api.local_app import load_confirmation_signer
    from cj_api.local_lio_planning import DISCUSSION_PROMPT
    from cj_api.real_services import RealServices, RealTools
    from cj_memory_jobs.model_v2 import SYSTEM as MEMORY_SYSTEM
    from cj_usage.authorization_budget import AuthorizationBudget
    from cj_usage.codec import decode as decode_ledger

    scope = scope_for(ISSUER,actor)
    subjects = frozenset({actor})
    question = 'I prefer quieter entrances at attractions.'
    answer = 'I can suggest a relaxed route. The entrance hours are UNKNOWN.'
    planning = '规划一下北京三日豪华旅游'
    ideas = '可以把北京三天分成历史文化、园林和长城三组体验。'
    attempts = []
    key = 'synthetic-wire-fixture-key-only'
    # Fixed 2026-11-09 clock like the other fixtures; the Demo accounts here run to DEMO_DEADLINE, which the POI2 transport
    # compares with the wall clock (the default non-Demo deadline, 2026-12-01, would make every plan RUN end unknown).
    journal = AuthorizationBudget(root/'lio-wire-journal',clock=lambda:datetime(2026,11,9,tzinfo=timezone.utc))
    journal.deadline=DEMO_DEADLINE

    def reply(request):
        assert str(request.url) == M4_BASE+'/chat/completions'
        assert request.headers['Authorization'] == 'Bearer '+key
        payload = json.loads(request.content)
        attempts.append(payload)
        if len(attempts) == 1:
            assert payload['tools'] and payload['messages'][-1] == dict(role='user',content=question)
            instructions = payload['messages'][0]['content']
            assert 'You are Lio' in instructions and 'what you could not verify' in instructions
            assert 'UNKNOWN' not in instructions
            content = answer
        elif len(attempts) == 2:
            assert 'tools' not in payload and 'tool_choice' not in payload
            assert payload['response_format'] == dict(type='json_object')
            system, data = payload['messages']
            assert system['role'] == 'system' and system['content'].startswith(MEMORY_SYSTEM)
            assert data['role'] == 'user'
            entry, = json.loads(data['content'])['messages']
            assert entry['text'] == question
            content = json.dumps(dict(version='MEMORY-EXTRACT@2',entries=[dict(subject='self',
                slot='quiet.entrance',kind='preference',text=question,extent='long_term',occurred_at='date unknown',
                evidence=[dict(ref=entry['ref'],quote=question)])]))
        else:
            assert len(attempts) == 3 and 'tools' not in payload and 'tool_choice' not in payload
            assert payload['response_format'] == dict(type='json_object')
            assert DISCUSSION_PROMPT in payload['messages'][0]['content']
            assert payload['messages'][-1] == dict(role='user', content=planning)
            content = json.dumps(dict(answer=ideas), ensure_ascii=False)
        identity = dict(id='synthetic-lio-wire-'+str(len(attempts)),model=M4_MODEL)
        events = [dict(**identity,choices=[dict(index=0,delta=dict(content=content),finish_reason=None)]),
                  dict(**identity,choices=[dict(index=0,delta={},finish_reason='stop')]),
                  dict(**identity,choices=[],usage=dict(prompt_tokens=40,completion_tokens=10,total_tokens=50))]
        stream = ''.join('data: '+json.dumps(event)+'\n\n' for event in events)+'data: [DONE]\n\n'
        return httpx.Response(200,stream=httpx.ByteStream(stream.encode()))

    model = MeteredDashScopeProvider(DashScopeConfig(M4_BASE,M4_MODEL,key),journal,transport=httpx.MockTransport(reply))
    services = RealServices(model,key,subjects,demo_subjects=subjects)
    tools = RealTools(services,buffered_streaming_subjects=subjects)
    signer = load_confirmation_signer(auth)

    def process():
        return run_worker.run_once(database,model,auth,tools_configuration=tools,real_services=services,
            memory_configuration_for_scope=lambda owner:runtime if owner==scope else None,
            account_admission=True,hk_demo_scopes=frozenset({scope}),lio_confirmation=signer)

    mid = 'lio-memory-wire-original'
    payload = json.dumps(dict(version='LIO-message.1',message_id=mid,text=question,locale='en')).encode()
    send = '/v1/lio/messages'
    accepted = api.post(send,headers=headers,content=payload)
    assert accepted.status_code == 200, accepted.text
    assert [(outcome.message_id,outcome.status) for outcome in process()] == [(mid,'completed')]
    read = api.get('/v1/lio/timeline',headers=headers)
    assert read.status_code == 200, read.text
    turn, = [row for row in read.json()['messages'] if row['message_id'] == mid]
    assert turn['answer'] == answer.replace('UNKNOWN','not yet verified') and turn['status'] == 'completed'
    tag, = turn['memory']['tags']
    assert tag['text'] == question
    assert api.post(send,headers=headers,content=payload).json() == accepted.json()
    assert process() == [] and model.calls == 2 and len(attempts) == 2
    with database.connect(scope) as db:
        rows = db.execute("""SELECT o.attempt_id,o.kind,o.registration_id FROM cj_run_metered_operation o
            JOIN cj_message_receipt m USING(scope,run_id) WHERE m.message_id=%s""",(mid,)).fetchall()
        ledger = decode_ledger(db.execute('SELECT ledger FROM cj_usage_ledger_candidate').fetchone()[0])
        original_answer = db.execute('''SELECT e.value FROM cj_run_event e
            JOIN cj_message_receipt m USING(scope,run_id) WHERE m.message_id=%s AND e.kind='text_delta'
            ORDER BY e.sequence''',(mid,)).fetchall()
        assert ''.join(value for value, in original_answer) == answer
    assert {(kind,registration) for _,kind,registration in rows} == {
        ('model','model.tool_turn'),('memory','memory.lio_extract.1')}
    assert all(ledger.attempts[key].state == 'settled' for key,_,_ in rows)
    assert {(row['attempt_id'],row['kind'],row['state']) for row in journal.inspect()} == {
        (key,'model','RECEIVED') for key,_,_ in rows}
    discussion_id = 'lio-discussion-wire-original'
    payload = json.dumps(dict(version='LIO-message.1', message_id=discussion_id, text=planning, locale='zh')).encode()
    assert api.post(send, headers=headers, content=payload).status_code == 200
    assert [(outcome.message_id, outcome.status) for outcome in process()] == [(discussion_id, 'completed')]
    read = api.get('/v1/lio/timeline', headers=headers).json()['messages'][-1]
    assert (read['answer'], read['trip']) == (ideas, None) and model.calls == 3
    print('PASS signed HK-style worker, offline DashScope wire, matched original Meter and authorization receipts')
    return mid


def check_lio_item_erasure(root, database, auth, path, context, scope, headers, chosen, sibling, consumer, preference):
    from cj_api.local_cleanup import Configuration
    from cj_cleanup.core import encode
    from cj_cleanup.memory_payloads import hooks, hold_payloads
    from cj_memory_withdrawal.erasure_app import create_erasure_app_v2
    from cj_memory_withdrawal.erasure_service import ORDER
    from memory_withdrawal.tests.memory_test_inventory import write_inventory

    def input_for(db, mid, kind):
        return db.execute(
            """SELECT o.attempt_id,o.command_bytes,o.input_bytes FROM cj_run_metered_operation o
            JOIN cj_message_receipt m USING (scope,run_id) WHERE m.message_id=%s AND o.kind=%s""",
            (mid,kind)).fetchone()

    with database.connect(scope) as db:
        version, = db.execute('SELECT version FROM cj_memory_item WHERE item_id=%s',
                              (chosen['candidate_id'],)).fetchone()
        sibling_before = db.execute('SELECT status,version,original_input FROM cj_memory_item WHERE item_id=%s',
                                    (sibling['candidate_id'],)).fetchone()
        original = input_for(db,chosen['message_id'],'memory')
        recalled = input_for(db,consumer,'model')
        ledger, = db.execute('SELECT ledger FROM cj_usage_ledger_candidate').fetchone()
    assert original[2] is not None and preference.encode() in bytes(recalled[2])

    inventory = root/'lio-item-erasure-registry.json'
    write_inventory(inventory,'private-lio-pub4-erasure')
    config = Configuration({'local':b'lio-pub4-fixture-erasure-key-0001'},'local',3600,ORDER,inventory)
    erasure = create_erasure_app_v2(conninfo_path=path,auth_dir=auth,resolve_collection=lambda _:None,
        cleanup_configuration=config,resolve_backend_hooks=hooks,hold_payloads=hold_payloads,run_context=context)
    raw = encode(dict(version='MEMORY-ERASURE@1',action_id='lio-delete-original',
        item_id=chosen['candidate_id'],expected_version=version,derived_range='owned_trip_derived_scope'))
    with TestClient(erasure) as client:
        result = client.post('/v1/memory-erasures',content=raw,headers=headers)
        assert result.status_code == 200 and result.json()['result']['online_status'] == 'complete', result.text
        assert client.post('/v1/memory-erasures',content=raw,headers=headers).json()['result'] == result.json()['result']
    with database.connect(scope) as db:
        assert input_for(db,chosen['message_id'],'memory') == (*original[:2],None)
        assert input_for(db,consumer,'model') == (*recalled[:2],None)
        assert db.execute('SELECT ledger FROM cj_usage_ledger_candidate').fetchone() == (ledger,)
        assert db.execute('SELECT 1 FROM cj_memory_item WHERE item_id=%s',(chosen['candidate_id'],)).fetchone() is None
        assert db.execute('SELECT status,version,original_input FROM cj_memory_item WHERE item_id=%s',
                          (sibling['candidate_id'],)).fetchone() == sibling_before


def check_lio_memory(root, database, auth, path, context, foreign, actor, unknown_actor):
    from cj_api.lio_memory_routes import LioMemoryCards, _decode_target, _encode_target
    from cj_api.local_lio_memory import lio_candidates
    from cj_memory.domain import CommitUnknown as MemoryCommitUnknown
    from cj_memory.typed_api import register_typed_routes
    from cj_memory.typed_runtime import TypedRuntimeConfiguration
    from cj_memory_jobs.publication_result import VERSION_DEMO
    from cj_memory_jobs.service import OperationWithheld
    from cj_memory_jobs.model_v2 import SYSTEM as MEMORY_SYSTEM
    from cj_usage.codec import decode as decode_ledger

    def encoded(value):
        return json.dumps(value, ensure_ascii=False).encode()

    quiet, pace = 'I usually prefer quiet entrances.', 'I prefer fewer stops in a day.'
    text = quiet + ' ' + pace
    selected = frozenset({actor,unknown_actor})
    unknown_text = 'I prefer a quiet place, but the extraction response was lost.'
    expiry = (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
    profile = dict(subjects=['self'],extents=['long_term'],context_ids=[],slots={
        slot:dict(kind='preference',collection_allowed=True,semantic_resolved=True)
        for slot in ('quiet.entrance','travel.pace','travel.budget')})
    collection = dict(version='local-memory-typed.1',
        collection=dict(version='local-memory-policy.1',expires_at=expiry,
                        profiles={subject:profile for subject in selected}),
        travel_contexts={subject:[] for subject in selected})
    runtime = TypedRuntimeConfiguration.from_bytes(encoded(dict(version='local-memory-run.2',
        collection=collection,selections={subject:dict(subject='self',slots=['quiet.entrance','travel.pace','travel.budget'],
                                                        max_bytes=1000) for subject in selected})))
    model_inputs = []
    misleading_preferences = {
        'I do not prefer luxury travel experiences.': 'luxury travel experiences',
        'My friend prefers luxury travel experiences.': 'luxury travel experiences',
        '我不喜欢豪华旅行体验。': '豪华旅行体验',
        '我的朋友喜欢豪华旅行体验。': '豪华旅行体验',
    }

    class MemoryModel(FakeProvider):
        def stream(self, messages, system=None):
            if system != MEMORY_SYSTEM:
                yield from super().stream(messages, system)
                return
            self.calls += 1
            evidence, = json.loads(messages[0]['content'])['messages']
            model_inputs.append(evidence['text'])
            if evidence['text'] == unknown_text:
                raise ProviderUnknown()
            entries = []
            if evidence['text'] == text:
                entries = [dict(subject='self',slot=slot,kind='preference',text=quote,extent='long_term',
                    occurred_at='date unknown',evidence=[dict(ref=evidence['ref'],quote=quote)])
                    for slot,quote in (('quiet.entrance',quiet),('travel.pace',pace))]
            if evidence['text'] in misleading_preferences:
                quote = misleading_preferences[evidence['text']]
                entries = [dict(subject='self', slot='travel.budget', kind='preference', text=quote,
                    extent='long_term', occurred_at='date unknown',
                    evidence=[dict(ref=evidence['ref'], quote=quote)])]
            yield encoded(dict(version='MEMORY-EXTRACT@2',entries=entries)).decode()
    candidates = None

    def memory_host(boundary):
        nonlocal candidates
        candidates = lio_candidates(database, boundary, selected, runtime.collection)
        return LioMemoryCards(candidates.collection, candidates.current)

    scope = scope_for(ISSUER, actor)
    local_run_context.provision_budget(path, context, actor)
    dev_auth.activate_travel(path, actor, context, ABI)
    token = dev_auth.token(auth,actor,30)
    owner = {'Authorization':'Bearer '+token,'Content-Type':'application/octet-stream'}
    app = create_local_app(conninfo_path=None,auth_dir=auth,run_context=context,database=database,
        account_admission=True,demo_dialogue_subjects=selected,lio_dialogue_subjects=selected,
        lio_memory_factory=memory_host)
    register_typed_routes(app, database=database, auth_dir=auth, configuration=runtime.collection)
    service = candidates.collection
    with TestClient(app) as api:
        mid = 'lio-memory-original'
        originals = [('lio-before-memory', 'Tell me about a park.'), (mid, text),
                     ('lio-after-memory', 'Which metro station is nearby?')]
        for message, question in originals:
            sent = api.post('/v1/lio/messages', headers=owner, content=encoded(dict(
                version='LIO-message.1',message_id=message,text=question,locale='en')))
            assert sent.status_code == 200, sent.text
        stored = service.boundary.with_history_context(token,lambda current:current.query_lio_message(mid))
        receipt = stored.receipt
        worker = run_worker._worker_for_scope(database,MemoryModel(),auth,scope,checker_for(auth),
                                             memory_configuration=runtime,demo_planning=True,lio_memory_enabled=True)
        worker_candidates = worker.lio_memory.candidates
        with_history = worker_candidates.collection.boundary.with_history_context
        lost_publications = []

        def lose_publication_ack(token, operation):
            response = with_history(token, operation)
            if b'MEMORY-PUBLICATION-result@4' in response and json.loads(response)['receipts'] and not lost_publications:
                lost_publications.append(response)
                raise MemoryCommitUnknown()
            return response

        with patch.object(worker_candidates.collection.boundary,'with_history_context',side_effect=lose_publication_ack), \
                patch.object(worker_candidates,'query_publication_in_context',
                             wraps=worker_candidates.query_publication_in_context) as read_receipt:
            assert [outcome.status for outcome in worker.process()] == ['completed'] * 3
            assert len(lost_publications) == 1 and read_receipt.call_count == 1
        assert model_inputs == [question for _,question in originals]
        assert worker.process() == [] and len(model_inputs) == 3
        timeline = '/v1/lio/timeline'

        def displayed():
            response = api.get(timeline,headers=owner)
            assert response.status_code == 200, response.text
            before, selected_turn, after = response.json()['messages']
            assert [row['message_id'] for row in (before, selected_turn, after)] == [row[0] for row in originals]
            assert before['memory'] is None and after['memory'] is None
            return selected_turn['memory']

        original = json.loads(candidates.prepare(token,mid,receipt.run_id,max_payload_bytes=32768))
        assert (original['source']['after'],original['source']['through'],original['state']) == (1,2,'completed')
        assert original['prepared_input_utf8'] is None
        result = json.loads(service.boundary.with_history_context(token,lambda current:
            candidates.query_publication_in_context(current,token,original['job_id'],original['attempt_id'],
                                                    message_id=mid,run_id=receipt.run_id)))
        assert result['version'] == VERSION_DEMO and [item['status'] for item in result['receipts']] == ['candidate'] * 2
        tags = {tag['text']:tag for tag in displayed()['tags']}
        assert set(tags) == {quiet, pace}
        with database.connect(scope) as db:
            assert db.execute('SELECT status FROM cj_memory_item ORDER BY status').fetchall() == [('candidate',),('candidate',)]
            assert db.execute('SELECT count(*) FROM cj_memory_history_consent').fetchone() == (0,)
            assert db.execute('SELECT count(*) FROM cj_memory_history_job').fetchone() == (3,)
            attempts = db.execute("SELECT attempt_id FROM cj_run_metered_operation WHERE kind='memory' "
                                  "AND registration_id='memory.lio_extract.1'").fetchall()
            ledger = decode_ledger(db.execute('SELECT ledger FROM cj_usage_ledger_candidate').fetchone()[0])
            assert len(attempts) == 3 and all(ledger.attempts[key].state == 'settled' for key, in attempts)

        actions = '/v1/lio/memory/actions'
        receipts = '/v1/lio/memory/receipt'
        remember = dict(version='LIO-memory-action.1',action_id='remember-quiet',operation='remember',
                        target=tags[quiet]['target'])
        reject = dict(version='LIO-memory-action.1',action_id='dismiss-pace',operation='dismiss',
                      target=tags[pace]['target'])
        assert api.post(receipts,headers=owner,content=encoded(remember)).json()['status'] == 'pending'
        assert api.post(actions,headers=foreign,content=encoded(remember)).status_code == 403
        tampered = _decode_target(tags[quiet]['target'])
        tampered['text'] = 'Forged preference'
        assert api.post(actions,headers=owner,content=encoded(
            dict(remember,target=_encode_target(tampered)))).status_code == 409

        apply = service.apply_candidate
        def lose_ack(*args):
            apply(*args)
            raise OperationWithheld('synthetic lost memory response')

        with patch.object(service,'apply_candidate',side_effect=lose_ack) as writer:
            saved = api.post(actions,headers=owner,content=encoded(remember))
            assert saved.status_code == 200 and saved.json()['status'] == 'remembered', saved.text
            assert api.post(actions,headers=owner,content=encoded(remember)).json() == saved.json()
            assert writer.call_count == 1
        assert api.post(receipts,headers=owner,content=encoded(remember)).json() == saved.json()
        assert api.post(receipts,headers=owner,content=encoded(dict(remember,operation='dismiss'))).status_code == 409
        changed_message = dict(_decode_target(remember['target']),message_id='lio-before-memory')
        for endpoint in (actions,receipts):
            assert api.post(endpoint,headers=owner,content=encoded(
                dict(remember,target=_encode_target(changed_message)))).status_code == 409
        assert api.post(actions,headers=owner,content=encoded(reject)).status_code == 409
        refreshed, = displayed()['tags']
        assert refreshed['text'] == pace
        dismiss = dict(reject,target=refreshed['target'])
        dismissed = api.post(actions,headers=owner,content=encoded(dismiss))
        assert dismissed.status_code == 200 and dismissed.json()['status'] == 'dismissed'
        assert api.post(receipts,headers=owner,content=encoded(dismiss)).json() == dismissed.json()
        assert api.post(actions,headers=owner,content=encoded(dismiss)).json() == dismissed.json()
        for key,value in (
            ('message_id','lio-after-memory'), ('kind','fact'),
            ('text','Forged preference'), ('occurred_at','another date'),
        ):
            tampered = dict(_decode_target(dismiss['target']),**{key:value})
            for endpoint in (actions,receipts):
                assert api.post(endpoint,headers=owner,content=encoded(
                    dict(dismiss,target=_encode_target(tampered)))).status_code == 409
        assert displayed() is None
        with database.connect(scope) as db:
            assert db.execute('SELECT status FROM cj_memory_item ORDER BY status').fetchall() == [('active',),('withdrawn',)]
        unknown_scope = scope_for(ISSUER,unknown_actor)
        unknown_token = dev_auth.token(auth,unknown_actor,30)
        unknown_headers = {**owner,'Authorization':'Bearer '+unknown_token}
        unknown_id = 'lio-memory-provider-unknown'
        payload = encoded(dict(version='LIO-message.1',message_id=unknown_id,text=unknown_text,locale='en'))
        assert api.post('/v1/lio/messages',headers=unknown_headers,content=payload).status_code == 200

        def unknown_worker():
            return run_worker._worker_for_scope(database,MemoryModel(),auth,unknown_scope,checker_for(auth),
                memory_configuration=runtime,demo_planning=True,lio_memory_enabled=True)

        assert [outcome.status for outcome in unknown_worker().process()] == ['completed']
        assert model_inputs.count(unknown_text) == 1
        assert api.post('/v1/lio/messages',headers=unknown_headers,content=payload).status_code == 200
        assert unknown_worker().process() == [] and model_inputs.count(unknown_text) == 1
        received = api.get(timeline,headers=unknown_headers)
        assert received.status_code == 200, received.text
        turn, = [row for row in received.json()['messages'] if row['message_id'] == unknown_id]
        assert turn['status'] == 'completed' and turn['answer'] and turn['memory'] is None
        unknown_original = service.boundary.with_history_context(unknown_token,lambda current:
            current.query_lio_message(unknown_id)).receipt
        held = json.loads(candidates.prepare(unknown_token,unknown_id,unknown_original.run_id,max_payload_bytes=32768))
        assert held['state'] == 'unknown' and held['prepared_input_utf8'] is None
        with database.connect(unknown_scope) as db:
            attempt, = db.execute("SELECT attempt_id FROM cj_run_metered_operation WHERE run_id=%s AND kind='memory'",
                                  (unknown_original.run_id,)).fetchone()
            ledger = decode_ledger(db.execute('SELECT ledger FROM cj_usage_ledger_candidate').fetchone()[0])
            assert ledger.attempts[attempt].state == 'unknown'
        consumer = check_lio_provider_wire(root,database,auth,runtime,actor,api,owner)
        recall = 'lio-new-memory-recall'
        def new_memory_question(mid):
            return api.post('/v2/lio/messages', headers=owner, content=encoded(dict(
                version='LIO-message.2', message_id=mid, text='What travel preference do I have?',
                locale='en', new_conversation=True)))

        def answer_input(db, mid):
            raw, = db.execute(
                "SELECT o.input_bytes FROM cj_run_metered_operation o JOIN cj_message_receipt m USING(scope,run_id) "
                "WHERE m.message_id=%s AND o.kind='model'", (mid,)).fetchone()
            return raw

        new_chat = new_memory_question(recall).json()['conversation_id']
        assert new_chat != api.get(timeline, headers=owner).json()['conversation_id']
        assert [outcome.status for outcome in worker.process()] == ['completed']
        chosen = _decode_target(remember['target'])
        with database.connect(scope) as db:
            assert quiet.encode() in bytes(answer_input(db, recall))
            version, source_version = db.execute(
                'SELECT version,source_version FROM cj_memory_item WHERE item_id=%s',
                (chosen['candidate_id'],)).fetchone()
        updated = 'I prefer quiet entrances to museums.'
        edit = dict(version='MEMORY-management.2', action_id='lio-edit-cross-chat-memory',
                    operation='edit', item_id=chosen['candidate_id'], expected_version=version,
                    expected_source_version=source_version, context=None, text=updated)
        changed = api.post('/v2/memory-management-actions', headers=owner, content=encoded(edit))
        assert changed.status_code == 200, changed.text
        edited_recall = 'lio-new-memory-after-edit'
        edited_chat = new_memory_question(edited_recall).json()['conversation_id']
        assert edited_chat != new_chat
        assert [outcome.status for outcome in worker.process()] == ['completed']
        with database.connect(scope) as db:
            edited_input = bytes(answer_input(db, edited_recall))
            assert updated.encode() in edited_input and quiet.encode() not in edited_input
        check_lio_item_erasure(root,database,auth,path,context,scope,owner,
            chosen,_decode_target(dismiss['target']),consumer,quiet)
        after_erase = 'lio-after-item-erasure'
        assert api.post('/v1/lio/messages',headers=owner,content=encoded(dict(
            version='LIO-message.1',message_id=after_erase,text='What should I see near the metro?',locale='en'))).status_code == 200
        assert [outcome.status for outcome in worker.process()] == ['completed']
        with database.connect(scope) as db:
            original_after_erase, = db.execute(
                """SELECT o.input_bytes FROM cj_run_metered_operation o JOIN cj_message_receipt m USING(scope,run_id)
                WHERE m.message_id=%s AND o.kind='model'""",(after_erase,)).fetchone()
            assert quiet.encode() not in bytes(original_after_erase)
        print('PASS signed Lio item erasure clears Pub4 and recalled Meter payloads, preserves ledger and sibling, and stops recall')
        post_delete = 'lio-new-memory-after-erasure'
        assert new_memory_question(post_delete).json()['conversation_id'] != new_chat
        assert [outcome.status for outcome in worker.process()] == ['completed']
        with database.connect(scope) as db:
            assert answer_input(db, recall) is None
            assert answer_input(db, edited_recall) is None
            remaining_input = bytes(answer_input(db, post_delete))
            assert quiet.encode() not in remaining_input and updated.encode() not in remaining_input
        print('PASS signed Lio v2 recalls saved Memory across conversations and preserves the erasure fence')

        for suffix, locale, direct_text, quote in (
            ('pace', 'zh', '请记住，我旅行时喜欢慢节奏。', '我旅行时喜欢慢节奏。'),
            ('luxury-en', 'en', 'I prefer luxury travel experiences', 'I prefer luxury travel experiences'),
            ('luxury-zh', 'zh', '我更喜欢奢华的旅行体验。', '我更喜欢奢华的旅行体验。'),
        ):
            direct_id = 'lio-direct-pilot-' + suffix
            assert api.post('/v1/lio/messages', headers=owner, content=encoded(dict(
                version='LIO-message.1', message_id=direct_id, text=direct_text, locale=locale))).status_code == 200
            assert [outcome.status for outcome in worker.process()] == ['completed']
            received = api.get(timeline, headers=owner)
            assert received.status_code == 200, received.text
            direct_turn, = [row for row in received.json()['messages'] if row['message_id'] == direct_id]
            assert direct_turn['memory'] is not None, direct_id
            tag, = direct_turn['memory']['tags']
            assert tag['text'] == quote
            with database.connect(scope) as db:
                assert db.execute('SELECT status FROM cj_memory_item WHERE item_id=%s', (tag['id'],)).fetchone() == ('candidate',)
                assert db.execute(
                    "SELECT count(*) FROM cj_run_metered_operation o JOIN cj_message_receipt m USING(scope,run_id) "
                    "WHERE m.message_id=%s AND o.kind='memory'", (direct_id,)).fetchone() == (0,)
            pending = api.get('/v2/memory-items', headers=owner, params={'item_id': tag['id']})
            assert pending.status_code == 200 and pending.json()['item'].get('status') == 'candidate', pending.text
            direct_choice = dict(version='LIO-memory-action.1', action_id='remember-direct-' + suffix,
                                 operation='remember', target=tag['target'])
            assert api.post(actions, headers=foreign, content=encoded(direct_choice)).status_code == 403
            confirmed = api.post(actions, headers=owner, content=encoded(direct_choice))
            assert confirmed.status_code == 200 and confirmed.json().get('status') == 'remembered', confirmed.text
            assert api.post(receipts, headers=owner, content=encoded(direct_choice)).json()['status'] == 'remembered'
            assert api.post(actions, headers=owner, content=encoded(direct_choice)).json()['status'] == 'remembered'
            saved = api.get('/v2/memory-items', headers=owner, params={'item_id': tag['id']})
            assert saved.status_code == 200 and saved.json()['item'].get('status') == 'active', saved.text
            assert saved.json()['item']['command']['text'] == quote
            listing = api.get('/v2/memories', headers=owner, params={'limit': 100})
            assert listing.status_code == 200, listing.text
            assert any(item['command']['item_id'] == tag['id'] for item in listing.json()['items'])
            assert direct_text not in model_inputs
            # Each language confirms a fresh value. Explicitly pause the previous
            # one through the existing API to preserve active-slot uniqueness.
            item = saved.json()['item']
            paused = api.post('/v2/memory-management-actions', headers=owner, content=encoded(dict(
                version='MEMORY-management.2', action_id='pause-direct-' + suffix, operation='pause',
                item_id=tag['id'], expected_version=item['version'],
                expected_source_version=item['command']['source_version'])))
            assert paused.status_code == 200 and paused.json()['receipt']['status'] == 'disabled', paused.text
        print('PASS signed exact pilot pace and bilingual luxury preferences, candidate before confirmation, Memory readback after confirmation, isolation and idempotency')
        for index, negative in enumerate(misleading_preferences):
            negative_id = 'lio-luxury-negative-' + str(index)
            with database.connect(scope) as db:
                before = db.execute('SELECT count(*) FROM cj_memory_item').fetchone()
            assert api.post('/v1/lio/messages', headers=owner, content=encoded(dict(
                version='LIO-message.1', message_id=negative_id, text=negative, locale='en' if index < 2 else 'zh'))).status_code == 200
            assert [outcome.status for outcome in worker.process()] == ['completed']
            received = api.get(timeline, headers=owner)
            assert received.status_code == 200, received.text
            negative_turn, = [row for row in received.json()['messages'] if row['message_id'] == negative_id]
            assert negative_turn['memory'] is None, negative_id
            with database.connect(scope) as db:
                assert db.execute('SELECT count(*) FROM cj_memory_item').fetchone() == before
            assert negative in model_inputs
        print('PASS signed bilingual luxury negation and companion context reject misleading model extraction')
    print('PASS signed Lio Meter and middle-turn Pub4, explicit remember/dismiss, stale choice, isolation, ACK recovery and original UNKNOWN')
    return app, remember


def check_lio_retirement(root, database, auth, conninfo, context, memory, clean_actor, unsettled_actor, memory_app, memory_choice):
    from cj_agent.draft import trip_scope_for
    from cj_api.local_app import load_confirmation_signer
    from cj_api.local_cleanup import Configuration
    from cj_cleanup.core import encode
    from cj_memory_withdrawal.account_cleanup import account_hooks
    from cj_message.needs_binding import needs_scope_for

    # Use the real online content hooks. Device, external-processing and
    # backup evidence have separate acceptance gates.
    registry = json.loads((ROOT/'backend/storage-registry.json').read_bytes())
    registry['stores'] = [store for store in registry['stores'] if store['id'] in ('business','checkpoints','memory-derived')]
    business = next(store for store in registry['stores'] if store['id']=='business')
    business['objects'] = [item for item in business['objects'] if item['id']!='cleanup-metadata']
    inventory = tuple(target for store in registry['stores'] for target in (
        [store['id']+'/'+item['id'] for item in store['objects'] if isinstance(item,dict)] or [store['id']]))
    registry_path = root/'lio-online-retirement-registry.json'
    registry_path.write_bytes(encode(registry))
    key = 'lio-local-cleanup'
    options = Configuration({key:b'lio-local-cleanup-fixture-key000'},key,3600,inventory,registry_path,
                            extra_hooks=account_hooks)
    selected = frozenset({clean_actor,unsettled_actor})
    signer = load_confirmation_signer(auth)
    app = create_local_app(conninfo_path=None,auth_dir=auth,run_context=context,database=database,
        confirmation_signer=signer,account_admission=True,cleanup_configuration=options,cleanup_subjects=selected,
        demo_dialogue_subjects=selected,lio_dialogue_subjects=selected)

    def footprint(owner):
        needs, trip = needs_scope_for(owner), trip_scope_for(owner)
        tables = [('cj_message_receipt','scope',owner),('cj_message_delivery','scope',owner),
                  ('cj_run_record','scope',owner),('cj_run_event','scope',owner),
                  ('cj_message_needs_binding','message_scope',owner),('cj_needs_revision','scope',needs),
                  ('cj_trip_record','scope',trip),('cj_trip_receipt','scope',trip),
                  ('cj_trip_needs_basis','scope',trip),('cj_trip_needs_action','scope',trip),
                  ('cj_memory_item','scope',owner),('cj_memory_operation','scope',owner),
                  ('cj_memory_history_job','scope',owner),('cj_memory_history_candidate_action','scope',owner),
                  ('cj_usage_ledger_candidate','scope_id',ledger_scope_for(owner,context.current.meter))]
        with psycopg.connect(**conninfo) as db:
            return {table:db.execute(f'SELECT count(*) FROM {table} WHERE {key}=%s',(scope,)).fetchone()[0]
                    for table,key,scope in tables}

    def actor_headers(actor):
        return {'Authorization':'Bearer '+dev_auth.token(auth,actor,30),'Content-Type':'application/octet-stream'}

    def send(api, headers, mid, text):
        return api.post('/v1/lio/messages',headers=headers,content=encode(dict(
            version='LIO-message.1',message_id=mid,text=text,locale='en')))

    def retire(api, headers, actor):
        binding = api.post('/v1/cleanup-devices',headers=headers,content=encode(dict(
            version='CLEANUP-DEVICE@1',action_id='register',device_id=actor+'-device',state_ref=digest(actor)))).json()
        prepared = api.post('/v1/account-cleanup-operations',headers=headers,content=encode(dict(
            version='CLEANUP-API@1',action_id='prepare',binding_id=binding['binding_id']))).json()
        path = '/v1/account-cleanup-operations/'+prepared['operation_id']
        confirmed = api.post(path+'/confirmation',headers=headers,content=encode(dict(
            version='CLEANUP-API@1',registry_digest=prepared['registry_digest'],confirmation='DELETE_ACCOUNT')))
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()['business_access'] == 'revoked', confirmed.json()
        assert api.get('/v1/lio/timeline',headers=headers).status_code == 403
        assert api.get('/v1/lio/trip',headers=headers).status_code == 403
        assert send(api,headers,'lio-retired-message','An old account cannot send again.').status_code == 403
        assert api.get(path,headers={'Authorization':'Cleanup '+prepared['progress_token']}).json()['online_status'] == confirmed.json()['online_status']
        return confirmed.json()

    clean, unsettled = scope_for(ISSUER,clean_actor), scope_for(ISSUER,unsettled_actor)
    clean_headers, unsettled_headers = actor_headers(clean_actor), actor_headers(unsettled_actor)
    with TestClient(app) as api:
        model, _ = lio_fixture_model(empty_first_day=True)
        worker = run_worker._worker_for_scope(database,model,auth,clean,checker_for(auth),
            memory_configuration=memory,draft_profile='needs-structured.1',demo_planning=True,lio_confirmation=signer)
        assert send(api,clean_headers,'lio-clean-plan',
                    'Plan a trip to Beijing from 2026-11-11 to 2026-11-13 for our party.').status_code == 200
        assert [outcome.status for outcome in worker.process()] == ['completed']
        before = api.get('/v1/lio/trip',headers=clean_headers).json()
        assert [day['date'] for day in before['current']['days']] == ['2026-11-12','2026-11-13']
        assert send(api,clean_headers,'lio-clean-edit-relative',
                    'Replace the afternoon of day 2 with Temple of Heaven.').status_code == 200
        calls = model.calls
        assert [outcome.status for outcome in worker.process()] == ['completed'] and model.calls == calls
        clarified = api.get('/v1/lio/timeline',headers=clean_headers).json()['messages'][-1]
        assert clarified['trip'] is None and 'exact date' in clarified['answer']
        assert api.get('/v1/lio/trip',headers=clean_headers).json() == before
        assert send(api,clean_headers,'lio-clean-edit',
                    'Replace the afternoon of 2026-11-12 with Temple of Heaven.').status_code == 200
        assert [outcome.status for outcome in worker.process()] == ['completed'] and model.calls == calls
        trip = api.get('/v1/lio/trip',headers=clean_headers).json()
        assert trip['current']['days'][0]['items'][0]['label'] == 'Temple of Heaven'
        assert trip['current']['days'][1] == before['current']['days'][1]
        print('PASS signed Lio sparse itinerary asks for a date and replaces only the named date')
        assert api.post('/v1/lio/trip/undo',headers=clean_headers,content=encode(dict(
            version='LIO-trip-undo.1',action_id='lio-clean-undo',target=trip['undo_target']))).json()['committed'] is True
        assert all(footprint(clean).values()), footprint(clean)

        unresolved = footprint(unsettled)
        assert unresolved['cj_trip_record'] and unresolved['cj_usage_ledger_candidate']
        withheld = retire(api, unsettled_headers, unsettled_actor)
        assert withheld['reason'] == 'original_usage_outcome_unresolved', withheld
        assert footprint(unsettled) == unresolved

        result = retire(api, clean_headers, clean_actor)
        assert result['online_status'] == 'complete', result
        assert not any(footprint(clean).values()), footprint(clean)
        assert footprint(unsettled) == unresolved
    with TestClient(memory_app) as api:
        assert api.post('/v1/lio/memory/receipt',headers=clean_headers,content=encode(memory_choice)).status_code == 403
    with psycopg.connect(**conninfo) as db:
        assert db.execute('SELECT public.cj_account_scope_current(%s)',(clean,)).fetchone() == (False,)
        assert db.execute('SELECT erased FROM cj_memory_history_fence WHERE scope_digest=%s',
                          (hashlib.sha256(clean.encode()).hexdigest(),)).fetchone() == (True,)
    print('PASS signed Lio retirement, original UNKNOWN preserves evidence, clean online erasure and cross-owner isolation')


def check_rolling_sessions(api,runtime,database,auth,context,control,operation,actor,code):
    from threading import Event

    scope=scope_for(ISSUER,actor)
    account=ledger_scope_for(scope,context.current.meter)
    with database.connect(scope) as connection:
        original=connection.execute('SELECT ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',(account,)).fetchone()

    def login(version,invite=code):
        path='/v1/demo-invite-sessions' if version==demo_login.VERSION else '/v2/demo-invite-sessions'
        return api.post(path,json=dict(version=version,invite_code=invite,consent=True))

    def renew(token):
        return api.post('/v2/demo-session-renewals',json=dict(version=demo_login.RENEW_VERSION),
                        headers={'Authorization':'Bearer '+token})

    legacy=login(demo_login.VERSION)
    assert legacy.status_code==200,legacy.text
    initial=login(demo_login.ROLLING_VERSION)
    assert initial.status_code==200,initial.text
    old_claims=json.loads(base64.urlsafe_b64decode(legacy.json()['access_token'].split('.')[1]+'=='))
    claims=json.loads(base64.urlsafe_b64decode(initial.json()['access_token'].split('.')[1]+'=='))
    assert old_claims['exp']-old_claims['iat']<=7200 and 604798<=claims['exp']-claims['iat']<=604800
    assert renew(legacy.json()['access_token']).status_code==200
    with patch.object(dev_auth,'time',SimpleNamespace(time=lambda:time.time()-86400)):
        previous=dev_auth.token(auth,actor,7*24*60)
    previous_claims=json.loads(base64.urlsafe_b64decode(previous.split('.')[1]+'=='))
    continued=renew(previous)
    assert continued.status_code==200 and continued.json()['subject']==actor,continued.text
    current=json.loads(base64.urlsafe_b64decode(continued.json()['access_token'].split('.')[1]+'=='))
    assert current['exp']-previous_claims['exp']>=86398
    assert (current['iss'],current['aud'],current['sub'])==(previous_claims['iss'],previous_claims['aud'],previous_claims['sub'])

    entered,release,revoking=Event(),Event(),Event()
    grant=demo_login._grant

    def delayed_grant(*args,**kwargs):
        entered.set()
        assert release.wait(10)
        return grant(*args,**kwargs)

    def revoke():
        revoking.set()
        return demo_accounts.manage(runtime,'revoke',actor,control,operation)

    with patch.object(demo_login,'_grant',side_effect=delayed_grant),ThreadPoolExecutor(max_workers=2) as pool:
        refreshing=pool.submit(renew,initial.json()['access_token'])
        try:
            assert entered.wait(10)
            retiring=pool.submit(revoke)
            assert revoking.wait(10)
            until=time.monotonic()+10
            blocked=False
            while not blocked and time.monotonic()<until:
                with checkpoint.operator() as (connection,_):
                    blocked,=connection.execute("SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                        "WHERE pid<>pg_backend_pid() AND state='active' AND wait_event_type='Lock' "
                        "AND query LIKE '%demo_revoked_at=clock_timestamp()%')").fetchone()
                if not blocked:time.sleep(0.01)
            assert blocked and not retiring.done()
        finally:
            release.set()
        concurrent=refreshing.result(timeout=10)
        assert concurrent.status_code==200,concurrent.text
        assert retiring.result(timeout=10)=='revoked'
    assert renew(concurrent.json()['access_token']).status_code==401
    denied=renew(initial.json()['access_token'])
    assert denied.status_code==401 and denied.json()['error']['code']=='DEMO_SESSION_DENIED',denied.text
    next_code=code[:-22]+'s'*22
    expiry=datetime.now(timezone.utc)+timedelta(seconds=90)
    assert demo_accounts.manage(runtime,'rotate',actor,control,operation,(digest(next_code),expiry))=='active'
    time.sleep(1.05)
    assert renew(initial.json()['access_token']).status_code==401
    assert login(demo_login.ROLLING_VERSION).status_code==401
    bounded=login(demo_login.ROLLING_VERSION,next_code)
    assert bounded.status_code==200,bounded.text
    bounded_claims=json.loads(base64.urlsafe_b64decode(bounded.json()['access_token'].split('.')[1]+'=='))
    assert time.time()<bounded_claims['exp']<=int(expiry.timestamp())
    assert bounded.headers['cache-control']=='no-store'
    with database.connect(scope) as connection:
        assert connection.execute('SELECT ledger FROM cj_usage_ledger_candidate WHERE scope_id=%s',(account,)).fetchone()==original
        assert connection.execute('SELECT count(*) FROM cj_message_receipt').fetchone()==(0,)
        assert connection.execute('SELECT count(*) FROM cj_run_record').fetchone()==(0,)
    print('PASS signed v1 compatibility, seven-day sliding renewal, old credential upgrade, invitation cap, serialized revoke/rotation and zero MESSAGE/RUN/Meter writes')


FORMAL_KEY=None


def formal_service(conninfo):
    """The real worker core over the cj_signin_worker role, with a locally generated provider key (#1883)."""
    global FORMAL_KEY
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cj_auth.formal_signin import Configuration,FormalSignin,ProviderProfile
    FORMAL_KEY=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    profile=ProviderProfile('apple','space.go2china.app',lambda kid:FORMAL_KEY.public_key() if kid=='k1' else None)
    mail=[]
    mailer=SimpleNamespace(send_code=lambda email,code,language:mail.append((email,code)))
    configuration=Configuration(('apple','email'),'open',frozenset(),b'i'*32,b'c'*32,dict(apple=profile))
    connect=lambda:psycopg.connect(**dict(conninfo,user='cj_signin_worker'))
    return FormalSignin(configuration,connect,mailer),mail


def check_formal_sessions(api,runtime,conninfo,mail,control,operation,actor,invite_code):
    import jwt
    from cj_auth.formal_signin import nonce_hash

    def apple(sub,email='pool-user@example.com'):
        nonce=api.post('/v2/account-signin-nonces',json=dict(version='ACCOUNT-signin-nonce.1',method='apple'))
        assert nonce.status_code==200,nonce.text
        value=nonce.json();now=int(time.time())
        token=jwt.encode(dict(iss='https://appleid.apple.com',aud='space.go2china.app',sub=sub,iat=now-5,exp=now+600,
            nonce=nonce_hash(value['nonce']),email=email,email_verified='true'),FORMAL_KEY,algorithm='RS256',headers={'kid':'k1'})
        return api.post('/v2/account-sessions',json=dict(version='ACCOUNT-signin.1',method='apple',
            nonce_id=value['nonce_id'],nonce=value['nonce'],id_token=token))

    def renew(token):
        return api.post('/v2/demo-session-renewals',json=dict(version=demo_login.RENEW_VERSION),
                        headers={'Authorization':'Bearer '+token})

    assert api.get('/v2/account-signin-options').json()['methods']==['apple','email']
    first=apple('apple-sub-1')
    assert first.status_code==200,first.text
    grant=first.json()
    assert grant['version']=='ACCOUNT-session.1' and grant['subject']==actor
    headers={'Authorization':'Bearer '+grant['access_token'],'Content-Type':'application/octet-stream'}
    assert api.put('/v1/conversations',params={'conversation_id':'formal-original'},headers=headers).status_code==200
    again=apple('apple-sub-1')
    assert again.status_code==200 and again.json()['subject']==actor
    # the same verified email from another Apple identity: never merged, a link code goes to that email
    linked=apple('apple-sub-2')
    assert linked.status_code==409 and linked.json()['error']['code']=='ACCOUNT_LINK_REQUIRED',linked.text
    assert mail and mail[-1][0]=='pool-user@example.com'
    renewed=renew(grant['access_token'])
    assert renewed.status_code==200 and renewed.json()['version']=='ACCOUNT-session.1',renewed.text
    # the pool account is never reachable by an invitation code
    assert api.post('/v2/demo-invite-sessions',json=dict(version=demo_login.ROLLING_VERSION,
        invite_code='D1-222222222222.'+'p'*22,consent=True)).status_code==401
    # no pool account left: the next new identity is refused, nobody is put into a bound account
    nobody=apple('apple-sub-3','someone-else@example.com')
    assert nobody.status_code==503 and nobody.json()['error']['code']=='ACCOUNT_SIGNIN_UNAVAILABLE',nobody.text
    assert demo_accounts.manage(runtime,'revoke',actor,control,operation)=='revoked'
    assert renew(renewed.json()['access_token']).status_code==401
    with psycopg.connect(**conninfo) as db:
        assert db.execute('SELECT state FROM cj_signin_pool WHERE scope=%s',(scope_for(ISSUER,actor),)).fetchone()==('retired',)
    refused=apple('apple-sub-1')
    assert refused.status_code==401,refused.text  # retired identity: refused, never a new account
    print('PASS formal sign-in on the HK path: pool bootstrap, Apple first sign-in signs ACCOUNT-session.1 through the '
          'Demo row, API admits it, renewal, link required for a held email, pool exhausted 503, operator revoke '
          'retires the account and ends renewal')


def exercise(root,conninfo):
    auth=root/'auth'
    other='other-dialogue-owner'
    memory_actor='m4-synthetic-lio-memory'
    planning_actor='m4-synthetic-lio-planning'
    auth_actor='m4-synthetic-demo-111111111111'
    auth_code='D1-111111111111.'+'r'*22
    pool_actor='m4-synthetic-demo-222222222222'  # formal sign-in pool account (#1883): no invitation digest
    dev_auth.init(auth,[SUBJECT,other,'invited-outside-dialogue','legacy-dialogue-only',memory_actor,planning_actor,auth_actor,
                        pool_actor])
    path=root/'conn.json'
    path.write_text(json.dumps(conninfo))
    now=ORIGINAL_NOW
    context_path=root/'meter.json'
    context_path.write_text(json.dumps(dict(version='CJ-LOCAL-RUN@2',current=dict(meter=dict(unit='provider_call',
        budget=800,period_start=int(DEADLINE.timestamp())-30*86400,period_end=int(DEADLINE.timestamp()),max_steps=8,max_tools=2,max_output=60000,max_seconds=600),
        output_limits=dict(model=4000,tool=2000,memory=1000)),history=[])))
    original=load_run_context(context_path,require_active=False)
    _,following=demo_periods(original,now)
    extension=demo_chain(original)[2]
    assert demo_periods(original,int(DEADLINE.timestamp()))==(following,extension)
    assert demo_periods(original,int(DEMO_FIRST_END.timestamp()))==(extension,None)
    assert following.history==(original.current,) and following.current.meter.period_end==int(DEMO_FIRST_END.timestamp())
    assert extension.history==(following.current,original.current) and extension.current.meter.period_end==int(DEMO_DEADLINE.timestamp())
    # The services run on the wall clock: before the original period ends that is the original context, afterwards the Demo one.
    context,upcoming=demo_periods(original,int(time.time()))
    database=LocalDatabase(path,run_context=context,travel_context=True,needs_context=True)
    profile=dict(subjects=['self'],slots={'quiet.entrance':dict(kind='preference',collection_allowed=True,
        semantic_resolved=True)},extents=['long_term'],context_ids=[])
    collection=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),profiles={
            subject:profile for subject in (SUBJECT,other,memory_actor,auth_actor,pool_actor)}),
        travel_contexts={subject:[] for subject in (SUBJECT,other,memory_actor,auth_actor,pool_actor)})
    memory=TypedRuntimeConfiguration.from_bytes(json.dumps(dict(version='local-memory-run.2',collection=collection,
        selections={subject:dict(subject='self',slots=['quiet.entrance'],max_bytes=1000)
                    for subject in (SUBJECT,other,memory_actor,auth_actor,pool_actor)})).encode())
    # The roster provisions both periods' ledgers from the original context + its Demo successor, as before the hand-over.
    runtime=Runtime(auth,original,context_path,[],memory_runtime=memory,subjects=frozenset({SUBJECT,auth_actor,pool_actor}),
        demo_subjects=frozenset({SUBJECT,auth_actor,pool_actor}),demo_next_context=following,demo_later_contexts=(extension,))
    runtime._database=database
    control=root/'control';operation=root/'operation';operation.mkdir(mode=0o700)
    endpoint=root/'signer';endpoint.mkdir(mode=0o700)
    key=Ed25519PrivateKey.generate()
    env=dict(CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_BETA_DB_TARGET='hk-local',
        CJ_TRIAL_VALID_UNTIL=DEMO_DEADLINE.astimezone(timezone.utc).isoformat(),CJ_BETA_DEMO_SUBJECTS_JSON=json.dumps([SUBJECT,auth_actor,pool_actor]),
        CJ_FORMAL_SIGNIN_METHODS='apple,email',
        CJ_BETA_RECOVERY_PRIVATE_B64=base64.b64encode(key.private_bytes(Encoding.Raw,PrivateFormat.Raw,NoEncryption())).decode(),
        CJ_BETA_RECOVERY_PUBLIC_B64=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode())

    @contextmanager
    def operator():
        with psycopg.connect(**conninfo,autocommit=True) as connection:
            yield connection,conninfo

    with patch.dict(os.environ,env),patch.object(checkpoint,'operator',operator),patch.object(demo_login,'SOCKET',endpoint/'login.sock'):
        checkpoint.bootstrap(control,lambda _:None)
        expiry=datetime.now(timezone.utc)+timedelta(hours=1)
        assert demo_accounts.manage(runtime,'bootstrap',SUBJECT,control,operation,(digest(CODE),expiry))=='bootstrapped'
        assert demo_accounts.manage(runtime,'insert',SUBJECT,control,operation)=='activated'
        assert demo_accounts.manage(runtime,'insert',SUBJECT,control,operation)=='existing'
        assert demo_accounts.manage(runtime,'bootstrap',auth_actor,control,operation,
            (digest(auth_code),datetime.now(timezone.utc)+timedelta(days=10)))=='bootstrapped'
        assert demo_accounts.manage(runtime,'insert',auth_actor,control,operation)=='activated'
        signin,mail=formal_service(conninfo)
        local_run_context.provision_budget(path,context,other)
        dev_auth.activate_travel(path,other,context,ABI)
        local_run_context.provision_budget(path,context,planning_actor)
        dev_auth.activate_travel(path,planning_actor,context,ABI)
        from cj_api.local_app import load_confirmation_signer
        app=create_local_app(conninfo_path=None,auth_dir=auth,run_context=context,database=database,account_admission=True,
            confirmation_signer=load_confirmation_signer(auth),
            demo_dialogue_subjects=frozenset({SUBJECT,other,'legacy-dialogue-only',planning_actor}),
            lio_dialogue_subjects=frozenset({SUBJECT,other,planning_actor}))
        invite_throttle=demo_login.Throttle()
        demo_login.register_demo_login(app,throttle=invite_throttle)
        with patch.object(formal_signin,'load_worker',lambda *a,**k:signin), \
                demo_login.signing_socket(runtime),TestClient(app) as api:
            check_rolling_sessions(api,runtime,database,auth,context,control,operation,auth_actor,auth_code)
            def login(code,consent=True):
                return api.post('/v1/demo-invite-sessions',json=dict(version=demo_login.VERSION,invite_code=code,consent=consent))
            assert login(CODE,False).status_code==400
            assert login(CODE[:-1]+'z').status_code==401
            signed=login(CODE)
            assert signed.status_code==200 and signed.headers['cache-control']=='no-store'
            assert login(CODE).status_code==200
            old={'Authorization':'Bearer '+signed.json()['access_token'],'Content-Type':'application/octet-stream'}
            params={'conversation_id':'demo-original'}
            assert api.put('/v1/conversations',params=params,headers=old).status_code==200
            with patch.object(dev_auth,'time',SimpleNamespace(time=lambda:time.time()-7202)):
                expired=dev_auth.token(auth,SUBJECT,120)
            assert api.put('/v1/conversations',params=params,headers={**old,'Authorization':'Bearer '+expired}).status_code==401
            route='/v1/demo-dialogue/messages'
            def dialogue(mid, **extra):
                return json.dumps(dict(version='DEMO-dialogue-message.1',message_id=mid,text='虚构北京行程',
                                       locale='zh',**extra),ensure_ascii=False).encode()
            assert api.post(route,content=dialogue('outside'),headers={
                **old,'Authorization':'Bearer '+dev_auth.token(auth,'invited-outside-dialogue',30)}).status_code==403
            assert api.post(route,content=dialogue('invalid',new_conversation=True,
                conversation_id='demo-dialogue-'+'0'*32),headers=old).status_code==400
            assert api.post(route,content=dialogue('client-owner',owner='forged'),headers=old).status_code==400
            first_raw=dialogue('first')
            with ThreadPoolExecutor(max_workers=3) as pool:
                responses=list(pool.map(lambda raw: api.post(route,content=raw,headers=old),
                    (first_raw,first_raw,dialogue('second'))))
            assert all(response.status_code==200 for response in responses),[(r.status_code,r.text) for r in responses]
            first, replay, second=(response.json()['receipt'] for response in responses)
            assert first==replay and first['input_sha256']==hashlib.sha256(first_raw).hexdigest()
            assert first['run_id']!=second['run_id'] and first['conversation_id']==second['conversation_id']
            lookup=api.get(route,params={'message_id':'first'},headers=old)
            assert lookup.status_code==200 and lookup.json()['receipt']==first
            foreign={**old,'Authorization':'Bearer '+dev_auth.token(auth,other,30)}
            assert api.get(route,params={'message_id':'first'},headers=foreign).json()['receipt'] is None
            assert api.post(route,content=dialogue('foreign-resume',
                conversation_id=first['conversation_id']),headers=foreign).status_code==503
            conflict=api.post(route,content=first_raw+b' ',headers=old)
            assert conflict.status_code==409 and conflict.json()['error']['code']=='INPUT_CONFLICT'
            new=api.post(route,content=dialogue('new',new_conversation=True),headers=old)
            assert new.status_code==200 and new.json()['receipt']['conversation_id']!=first['conversation_id']
            resumed=api.post(route,content=dialogue('continued',
                conversation_id=new.json()['receipt']['conversation_id']),headers=old)
            assert resumed.status_code==200 and resumed.json()['receipt']['conversation_id']==new.json()['receipt']['conversation_id']
            with psycopg.connect(**conninfo) as db:
                rows=db.execute("""SELECT f.context_id,f.context_version,r.demo_dialogue_input_sha256,r.input_sha256,
                    r.raw_input,d.acknowledged FROM cj_message_receipt r
                    JOIN cj_message_travel_reference f USING(scope,message_id,run_id)
                    JOIN cj_message_delivery d USING(scope,message_id,run_id)
                    WHERE r.scope=%s AND r.demo_dialogue_locale='zh'""",(scope_for(ISSUER,SUBJECT),)).fetchall()
                assert len(rows)==4 and len({row[0] for row in rows})==1
                assert all(version==1 and sha==hashlib.sha256(bytes(raw)).hexdigest()
                    and outer!=sha and not ack and json.loads(raw)['version']=='MESSAGE-send.2'
                    for _,version,outer,sha,raw,ack in rows)
                assert db.execute("SELECT count(*) FROM cj_travel_context_action WHERE scope=%s AND context_id=%s",
                    (scope_for(ISSUER,SUBJECT),rows[0][0])).fetchone()==(1,)
                try:
                    with db.transaction():
                        clear_autosave_audit(db)
                        migrate.down(db,migrate.load(),49)
                except psycopg.errors.RaiseException as exc:
                    assert 'demo dialogue originals must be preserved' in str(exc)
                else:
                    raise AssertionError('migration down erased original dialogue evidence')
            model=FakeProvider()
            worker=run_worker._worker_for_scope(database,model,auth,scope_for(ISSUER,SUBJECT),
                checker_for(auth),memory_configuration=memory)
            outcomes=worker.process()
            assert len(outcomes)==4 and all(outcome.status=='completed' for outcome in outcomes)
            assert model.calls==4
            with psycopg.connect(**conninfo) as db:
                assert db.execute('SELECT count(*) FROM cj_message_delivery WHERE scope=%s AND acknowledged',
                    (scope_for(ISSUER,SUBJECT),)).fetchone()==(4,)
            # After the down probe above: 0063's down guard refuses first once pool accounts exist.
            pool_expiry=datetime.now(timezone.utc)+timedelta(days=10)
            assert demo_accounts.manage(runtime,'pool',pool_actor,control,operation,(None,pool_expiry))=='bootstrapped'
            assert demo_accounts.manage(runtime,'insert',pool_actor,control,operation)=='activated'
            assert demo_accounts.manage(runtime,'inspect',pool_actor,control,operation)=='active'
            check_formal_sessions(api,runtime,conninfo,mail,control,operation,pool_actor,auth_code)
            invite_throttle.__init__()  # its one wrong invitation probe must not spend the budget the checks below count on
            check_lio(api, database, auth, other, old, conninfo, memory)
            check_lio_short_planning(api, database, auth, planning_actor, old)
            memory_app, memory_choice = check_lio_memory(root, database, auth, path, context, old, memory_actor, other)
            check_lio_retirement(root, database, auth, conninfo, context, memory, memory_actor, other,
                                 memory_app, memory_choice)
            assert login(CODE).status_code==200
            assert demo_accounts.manage(runtime,'revoke',SUBJECT,control,operation)=='revoked'
            assert login(CODE).status_code==401
            assert api.get(route,params={'message_id':'first'},headers=old).status_code==403
            assert api.post(route,content=dialogue('revoked'),headers=old).status_code==403
            assert api.put('/v1/conversations',params=params,headers=old).status_code==403
            assert demo_accounts.manage(runtime,'rotate',SUBJECT,control,operation,(digest(NEW_CODE),expiry))=='active'
            time.sleep(1.05)
            assert login(CODE).status_code==401 and api.put('/v1/conversations',params=params,headers=old).status_code==403
            renewed=login(NEW_CODE)
            assert renewed.status_code==200,renewed.status_code
            headers={**old,'Authorization':'Bearer '+renewed.json()['access_token']}
            opened=api.put('/v1/conversations',params=params,headers=headers)
            assert opened.status_code==200
            generation=opened.json()['generation']
            def command(number):
                return json.dumps(dict(version='MESSAGE-send.2',conversation_id=params['conversation_id'],
                    message_id='demo-'+str(number),text='Fictional trip',trip_id=None,creation_intent='none',
                    expected_generation=generation,expected_sequence=number-1,travel_context=None,needs_reference=None)).encode()
            scope=scope_for(ISSUER,SUBJECT)
            def day_counts():
                with psycopg.connect(**conninfo) as db:
                    day=db.execute("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Shanghai')::date").fetchone()[0]
                    rows=db.execute('SELECT demo_question_day,count(*) FROM public.cj_message_receipt '
                        'WHERE scope=%s AND demo_question_day IS NOT NULL GROUP BY demo_question_day',(scope,)).fetchall()
                return day,dict(rows)
            def question_day(mid):
                with psycopg.connect(**conninfo) as db:
                    row=db.execute('SELECT demo_question_day FROM public.cj_message_receipt '
                        'WHERE scope=%s AND message_id=%s',(scope,mid)).fetchone()
                return None if row is None else row[0]
            def post_limit(kind,mid):
                raw=dialogue(mid)
                if kind=='lio':raw=raw.replace(b'DEMO-dialogue-message.1',b'LIO-message.1')
                return api.post(route if kind=='demo'else'/v1/lio/messages',content=raw,headers=headers)
            receipts,quota_day=fill_daily_questions(
                lambda number:api.post('/v2/messages',content=command(number),headers=headers),
                post_limit,day_counts,question_day)
            replay=api.post('/v2/messages',content=command(1),headers=headers)
            assert replay.status_code==200 and replay.json()['receipt']==receipts[0]
            with psycopg.connect(**conninfo) as db:
                assert db.execute('SELECT count(*) FROM public.cj_message_receipt WHERE scope=%s AND demo_question_day=%s',(scope,quota_day)).fetchone()==(400,)
                try:
                    with db.transaction():
                        clear_autosave_audit(db)
                        migrate.down(db,migrate.load(),51)
                except psycopg.errors.RaiseException as exc:
                    assert 'Demo quota rollback would invalidate admitted originals' in str(exc)
                else:
                    raise AssertionError('quota downgrade ignored admitted originals')
                assert db.execute("SELECT has_table_privilege('cj_m1_runtime','cj_message_context_profile','INSERT')").fetchone()==(False,)
                periods=[ledger_scope_for(scope,p.meter) for p in following.profiles]
                assert db.execute('SELECT count(*) FROM public.cj_usage_ledger_candidate WHERE scope_id=ANY(%s)',(periods,)).fetchone()==(2,)
                for label,sql,parameters in (
                    ('invitation update','UPDATE public.cj_message_scope SET demo_revoked_at=clock_timestamp(),demo_session_floor=123 WHERE scope=%s',(scope,)),
                    ('receipt day update','UPDATE public.cj_message_receipt SET demo_question_day=demo_question_day-1 WHERE scope=%s',(scope,)),
                    ('invitation insert','INSERT INTO public.cj_message_scope(scope,demo_invite_digest,demo_invite_expires_at,demo_session_floor) VALUES (%s,%s,%s,0)',
                        (scope_for(ISSUER,'m4-synthetic-demo-001122334455'),digest(NEW_CODE),expiry)),
                ):
                    try:
                        with database.connect(parameters[0]) as runtime_connection:
                            runtime_connection.execute(sql,parameters)
                    except psycopg.errors.InsufficientPrivilege:pass
                    else:raise AssertionError('runtime changed protected state: '+label)
                db.execute("UPDATE public.cj_message_receipt SET demo_question_day=demo_question_day-1 WHERE scope=%s",(scope,))
            next_number=len(receipts)+1
            assert api.post('/v2/messages',content=command(next_number),headers=headers).status_code==200
            with psycopg.connect(**conninfo) as db:
                admitted_day=db.execute('SELECT demo_question_day FROM public.cj_message_receipt '
                    'WHERE scope=%s AND message_id=%s',(scope,'demo-'+str(next_number))).fetchone()[0]
                assert db.execute('SELECT count(*) FROM public.cj_message_receipt WHERE scope=%s AND demo_question_day=%s',(scope,admitted_day)).fetchone()==(1,)
    print('PASS signed zero-setup dialogue, concurrent original replay, default Travel, no downgrade, revoke, 400/day, migration data protection and Beijing day rollover')


if __name__=='__main__':
    # The quota upgrade rehearses the original Meter period -> HK Demo period hand-over; it reads the wall clock itself, so
    # give it the fixed in-period moment instead of today's date (the original period ended 2026-12-01 00:00+08).
    patch.object(demo_quota,'time',SimpleNamespace(time=lambda:ORIGINAL_NOW)).start()
    with tempfile.TemporaryDirectory(prefix='g2c-demo-',dir='/tmp') as temp:
        root=Path(temp)
        with pg_suites.cluster('demo',port=55649,role='cj_demo_init',root=root/'pg',socket=root/'s') as conninfo:
            with psycopg.connect(**conninfo,autocommit=True) as connection:
                migrations=migrate.load();migrate.up(connection,migrations,migrations[-1]['version'])
            # Every step after the 59 chain on main (0060 #1973, 0061 #1994, ...) is rehearsed from N-1, the 67
            # chain from 63, 71 from 67, 76 from 72 and 84 from 81. The internal versions of a chain are never a HK
            # schema. The step program's TARGET is also rehearsed as one direct upgrade.
            for version in (50,51,52,53,54,55,59,*(v for v in range(60,max(60,migrations[-1]['version'])+1)
                                                   if not schema_chain.inside_chain(v))):
                chain=after59_migrations(root,migrations) if version==60 else migrations[:version]
                with patch.object(migrate,'load',return_value=chain):
                    with pg_suites.cluster('old-blueprint',port=55651,role='cj_demo_blueprint',
                            root=root/'old-blueprint',socket=root/'old-blueprint-s') as previous:
                        with psycopg.connect(**previous,autocommit=True) as connection:
                            migrate.up(connection,chain,version)
                        verify_upgrade(root/f'upgrade-{version}',previous,version)
                        if version==step_program()['TARGET']:
                            verify_upgrade(root/f'upgrade-{version}-direct',previous,version,direct=True)
            exercise(root,conninfo)
            if migrations[-1]['version']>=61:
                assert AUTOSAVE_DOWN_REFUSED,'no rehearsal held Trip autosave rows when proving the 0061 down refusal'
                print('PASS 0061 down refused while Trip origin or commit records exist')
