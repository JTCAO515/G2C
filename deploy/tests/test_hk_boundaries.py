import base64
from datetime import datetime,timezone
import json
import hashlib
import io
import gzip
import os
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from cj_usage.authorization_budget import AuthorizationBudget,BudgetUnknown,HK_PRODUCER
from cj_usage import authorization_budget as budget_module
from deploy.hk import configuration,checkpoint,oss_backup


@pytest.mark.parametrize('demo',[False,True])
def test_hk_app_epoch_display_uses_api_policy_without_worker_configuration(tmp_path,monkeypatch,demo):
    from contextlib import nullcontext
    from fastapi import FastAPI
    from cj_memory.typed_local import TypedConfiguration
    from cj_memory.epoch_projection import CurrentScopeEpochReader
    from cj_memory import typed_api
    from cj_trip import local_needs_app,local_manual_app,local_structured_read,local_reminder_read
    from deploy.hk import demo_login
    who='m4-synthetic-demo-0123456789ab';subjects=frozenset({who})if demo else frozenset()
    profile=dict(subjects=['self'],extents=['long_term'],context_ids=[],slots={
        'travel.pace':dict(kind='preference',collection_allowed=True,semantic_resolved=True)})
    typed=TypedConfiguration.from_bytes(json.dumps(dict(version='local-memory-typed.1',
        collection=dict(version='local-memory-policy.1',expires_at='2099-12-31T00:00:00Z',
            profiles={who:profile}),travel_contexts={who:[]})).encode())if demo else None
    connection=SimpleNamespace(execute=lambda *args:SimpleNamespace(fetchone=lambda:(True,)))
    database=SimpleNamespace(connect=lambda scope:nullcontext(connection),travel_profile=lambda scope:True)
    runtime=configuration.Runtime(tmp_path,object(),tmp_path/'unused-context',[],typed_memory=typed,
        subjects=subjects,typed_message_subjects=subjects,demo_subjects=subjects)
    assert runtime.memory_runtime is None  # This is the real API-only shape.
    monkeypatch.setattr(runtime,'database',lambda:database)
    monkeypatch.setattr(configuration,'decoded',lambda name,*,length:b'x'*length)
    monkeypatch.setenv('CJ_LOCAL_NEEDS_PROFILE','manual-v1')
    monkeypatch.setattr(configuration,'assembly_cleanup',lambda db:None)
    monkeypatch.setattr(configuration,'register_assembly_erasure',lambda *args:None)
    for module,name in ((typed_api,'register_typed_routes'),(local_needs_app,'register_local_needs_routes'),
            (local_manual_app,'register_local_manual_routes'),
            (local_structured_read,'register_local_structured_read_routes'),(demo_login,'register_demo_login'),
            (local_reminder_read,'register_local_reminder_routes')):
        monkeypatch.setattr(module,name,lambda *args,**kwargs:None)
    calls=[];factory=CurrentScopeEpochReader.for_api
    def for_api(db,policy):
        calls.append((db,policy));return factory(db,policy)
    monkeypatch.setattr(CurrentScopeEpochReader,'for_api',for_api)
    supplied={}
    def create(**kwargs):supplied.update(kwargs);return FastAPI()
    monkeypatch.setattr(configuration,'create_local_app',create)
    runtime.app()
    assert supplied['lio_exploration_subjects']==(subjects or None)
    assert supplied['lio_dialogue_subjects']==supplied['lio_calendar_subjects']==(subjects or None)
    if demo:
        assert calls==[(database,typed)]
        assert type(supplied['lio_profile_epoch_reader'])is CurrentScopeEpochReader
    else:
        assert not calls and supplied['lio_profile_epoch_reader']is None
from scripts.m4_budget_transfer import seal,adopt
from scripts import m4_budget_transfer as transfer


@pytest.mark.parametrize('schema',[53,54,55,59,60,61,63,67,71,72,76,80,81,84])
def test_schema53_readiness_requires_its_completed_signed_anchor_and_keeps_quota_gate(tmp_path,monkeypatch,schema):
    from deploy.hk import demo_quota,entrypoint
    from contextlib import nullcontext
    key=Ed25519PrivateKey.generate()
    monkeypatch.setenv('CJ_BETA_RECOVERY_PRIVATE_B64',base64.b64encode(
        key.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,
                          serialization.NoEncryption())).decode())
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64',base64.b64encode(
        key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode())
    raw=json.dumps({'current':{'meter':{'budget':800}}})
    policy=tmp_path/'context.json';policy.write_text(raw)
    runtime=SimpleNamespace(context_path=policy,context=SimpleNamespace(
        current=SimpleNamespace(meter=SimpleNamespace(budget=800))))
    database=SimpleNamespace(_open_runtime_connection=lambda:nullcontext(object()))
    monkeypatch.setattr(entrypoint,'authorization',lambda:None)
    monkeypatch.setattr(entrypoint,'local_database_target',lambda:True)
    monkeypatch.setattr(entrypoint,'control',lambda:tmp_path)
    monkeypatch.setattr(entrypoint.local_postgres,'require_serving',lambda control:None)
    monkeypatch.setattr(checkpoint,'require_release',lambda db,control:{'lineage':'original-lineage'})
    monkeypatch.setattr(checkpoint,'versions',lambda:list(range(1,schema+1)))
    checkpoint.atomic(tmp_path/'demo-schema52.json',dict(state='COMPLETE',lineage='original-lineage',
        quota_policy_sha256=demo_quota.policy_digest(raw,800)))
    for marker in ({'state':'INTENT','lineage':'original-lineage'},
                   {'state':'COMPLETE','lineage':'foreign-lineage'}):
        checkpoint.atomic(tmp_path/'demo-schema53.json',marker)
        with pytest.raises(ValueError,match='wire-origin cutover incomplete'):
            entrypoint._runtime_gate(database,runtime)
    checkpoint.atomic(tmp_path/'demo-schema53.json',dict(state='COMPLETE',lineage='original-lineage'))
    if schema>=54:
        for marker in ({'state':'INTENT','lineage':'original-lineage'},
                       {'state':'COMPLETE','lineage':'foreign-lineage'}):
            checkpoint.atomic(tmp_path/'demo-schema54.json',marker)
            with pytest.raises(ValueError,match='exploration-origin cutover incomplete'):
                entrypoint._runtime_gate(database,runtime)
        checkpoint.atomic(tmp_path/'demo-schema54.json',dict(state='COMPLETE',lineage='original-lineage'))
    if schema>=55:
        for marker in ({'state':'INTENT','lineage':'original-lineage'},
                       {'state':'COMPLETE','lineage':'foreign-lineage'}):
            checkpoint.atomic(tmp_path/'demo-schema55.json',marker)
            with pytest.raises(ValueError,match='native4 accounting cutover incomplete'):
                entrypoint._runtime_gate(database,runtime)
        checkpoint.atomic(tmp_path/'demo-schema55.json',dict(state='COMPLETE',lineage='original-lineage'))
    if schema>=59:
        for marker in ({'state':'INTENT','lineage':'original-lineage'},
                       {'state':'COMPLETE','lineage':'foreign-lineage'}):
            checkpoint.atomic(tmp_path/'demo-schema59.json',marker)
            with pytest.raises(ValueError,match='service and chip cutover incomplete'):
                entrypoint._runtime_gate(database,runtime)
        checkpoint.atomic(tmp_path/'demo-schema59.json',dict(state='COMPLETE',lineage='original-lineage',from_version=55))
    from deploy.hk.schema_chain import CHAIN_FROM, signed_anchors
    assert signed_anchors(schema)==[n for n in range(60,schema+1)
                                    if n not in (64,65,66,68,69,70,73,74,75,82,83)]
    for step in signed_anchors(schema):
        path=tmp_path/f'demo-schema{step}.json'
        complete=dict(state='COMPLETE',lineage='original-lineage')
        invalid=[None,dict(complete,from_version=step-1)]
        if step in CHAIN_FROM:
            invalid.append(complete)
            complete=dict(complete,from_version=CHAIN_FROM[step])
        invalid.extend((dict(complete,state='INTENT'),dict(complete,lineage='foreign-lineage')))
        for marker in invalid:
            if marker is None:path.unlink(missing_ok=True)
            else:checkpoint.atomic(path,marker)
            with pytest.raises((ValueError,OSError)):
                entrypoint._runtime_gate(database,runtime)
        checkpoint.atomic(path,complete)
    entrypoint._runtime_gate(database,runtime)
    runtime.context.current.meter.budget=80
    with pytest.raises(ValueError,match='quota cutover incomplete'):
        entrypoint._runtime_gate(database,runtime)


def test_typed_policy_encodings_preserve_bytes_and_reject_ambiguous_configuration(monkeypatch):
    raw=b'{"version":"local-memory-typed.1","same":"policy bytes"}'
    monkeypatch.delenv(configuration.TYPED_POLICY,raising=False)
    monkeypatch.delenv(configuration.TYPED_POLICY_GZIP,raising=False)
    monkeypatch.setenv(configuration.TYPED_POLICY,base64.b64encode(raw).decode())
    assert configuration.typed_policy_bytes()==raw
    monkeypatch.setenv(configuration.TYPED_POLICY_GZIP,base64.b64encode(gzip.compress(raw)).decode())
    with pytest.raises(ValueError,match='one_typed'):configuration.typed_policy_bytes()
    monkeypatch.delenv(configuration.TYPED_POLICY)
    assert configuration.typed_policy_bytes()==raw


@pytest.mark.parametrize('plain,field,decoder',[
    (configuration.TYPED_POLICY,configuration.TYPED_POLICY_GZIP,configuration.typed_policy_bytes),
    (configuration.MEMORY_RUN_POLICY,configuration.MEMORY_RUN_POLICY_GZIP,configuration.memory_run_policy_bytes)])
def test_compressed_typed_policy_retains_existing_decoded_bound_and_integrity(monkeypatch,plain,field,decoder):
    monkeypatch.delenv(plain,raising=False)
    exact=b'X'*262144;packed=gzip.compress(exact)
    monkeypatch.setenv(field,base64.b64encode(packed).decode())
    assert decoder()==exact
    bad=[gzip.compress(exact+b'X'),packed[:-4],packed+packed,packed+b'junk',b'not-gzip']
    corrupt=bytearray(packed);corrupt[-8]^=1;bad.append(bytes(corrupt))
    for value in bad:
        monkeypatch.setenv(field,base64.b64encode(value).decode())
        with pytest.raises(ValueError):decoder()


def test_worker_policy_encoding_is_explicit_and_stays_worker_only(tmp_path,monkeypatch):
    raw=b'{"same":"worker runtime policy"}'
    plain=base64.b64encode(raw).decode();packed=base64.b64encode(gzip.compress(raw)).decode()
    with patch.dict(os.environ,{configuration.MEMORY_RUN_POLICY:plain},clear=True):
        assert configuration.memory_run_policy_bytes()==raw
        monkeypatch.setenv(configuration.MEMORY_RUN_POLICY_GZIP,packed)
        with pytest.raises(ValueError,match='one_memory_run'):configuration.memory_run_policy_bytes()
    for role in ('worker','api'):
        text=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES[role][role]))
        path=tmp_path/(role+'.env');path.write_text(text+configuration.MEMORY_RUN_POLICY_GZIP+'='+packed+'\n');path.chmod(0o600)
        with patch.dict(os.environ,{},clear=True):
            if role=='api':
                with pytest.raises(ValueError):configuration.load_secret_environment(role,root=tmp_path)
            else:
                configuration.load_secret_environment(role,root=tmp_path)
                assert configuration.memory_run_policy_bytes()==raw


def test_compressed_policy_enters_only_through_api_owned_secret_file(tmp_path):
    raw=b'{"same":"bounded policy"}'
    packed=base64.b64encode(gzip.compress(raw)).decode()
    def secret(role):
        names=configuration.SECRET_FILES[role][role]
        text=''.join(name+'=fixture-only\n'for name in sorted(names))
        path=tmp_path/(role+'.env')
        path.write_text(text+configuration.TYPED_POLICY_GZIP+'='+packed+'\n')
        path.chmod(0o600)
    secret('api')
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('api',root=tmp_path)
        assert configuration.typed_policy_bytes()==raw
    secret('worker')
    with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError):
        configuration.load_secret_environment('worker',root=tmp_path)


def test_lio_switches_are_optional_keys_of_both_api_and_worker_secret_files(tmp_path):
    """58.1 switches (coord/58.1-flags-on.md): each may be written to api.env or worker.env and enters the
    process; absent stays the default; an unregistered CJ_LIO_ name is still refused; and none may also arrive
    through the container environment."""
    assert configuration.LIO_SWITCHES>={'CJ_LIO_ANSWER_LAYOUT','CJ_LIO_ANSWER_LAYOUT_SUBJECTS_JSON',
        'CJ_LIO_PLAN_DEGRADED_SAVE','CJ_LIO_ANSWER_RICH','CJ_LIO_MEMORY_CONSENT_REQUIRED',
        'CJ_LIO_PROMPT_V2','CJ_LIO_TARGETED_MAX','CJ_LIO_FACT_BLOCKS','CJ_LIO_ARRIVAL_BUTTON','CJ_LIO_SAFETY_LINES',
        'CJ_LIO_NO_TRAILING_QUESTION','CJ_JOURNEY'}
    for role in ('api','worker'):
        base=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES[role][role]))
        path=tmp_path/(role+'.env')
        path.write_text(base+''.join(name+'=fixture-switch\n'for name in sorted(configuration.LIO_SWITCHES)));path.chmod(0o600)
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert all(os.environ[name]=='fixture-switch' for name in configuration.LIO_SWITCHES)
        path.write_text(base);path.chmod(0o600)
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert not any(name in os.environ for name in configuration.LIO_SWITCHES)
        path.write_text(base+'CJ_LIO_NOT_REGISTERED=on\n');path.chmod(0o600)
        with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError,match='explicit_secret_environment_fields'):
            configuration.load_secret_environment(role,root=tmp_path)
        path.write_text(base);path.chmod(0o600)
        with patch.dict(os.environ,{'CJ_LIO_ANSWER_LAYOUT':'one-screen'},clear=True),\
                pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
            configuration.load_secret_environment(role,root=tmp_path)


def test_the_setup_profile_keys_are_registered_and_the_minimum_age_is_a_number(tmp_path):
    """#1883: both keys enter through the owned secret file unchanged (the loader does not restrict values to 0/1), and
    with neither written the routes stay off and the minimum age is the policy's 18."""
    from cj_api import me_profile
    keys={'CJ_ME_PROFILE','CJ_ME_PROFILE_MIN_AGE'}
    assert configuration.LIO_SWITCHES>=keys
    path=tmp_path/'api.env'
    base=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES['api']['api']))
    path.write_text(base+'CJ_ME_PROFILE=on\nCJ_ME_PROFILE_MIN_AGE=16\n');path.chmod(0o600)
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('api',root=tmp_path)
        assert me_profile.profile_enabled() and me_profile.min_age()==16
    path.write_text(base);path.chmod(0o600)
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('api',root=tmp_path)
        assert not me_profile.profile_enabled() and me_profile.min_age()==18


def test_model_supplier_keys_are_optional_worker_only_secret_fields(tmp_path):
    """#2299 / #2969: model supplier & DashScope routing keys enter only through the worker's owned secret file
    (or switches.env for the non-secret DashScope routing subset); absent stays DashScope cn-beijing qwen3.8-flash;
    api.env refuses them; and none may arrive through the container environment."""
    assert configuration.DASHSCOPE_ROUTING_SWITCHES=={
        'CJ_DASHSCOPE_REGION','CJ_DASHSCOPE_MODEL','CJ_DASHSCOPE_ANSWER_MODEL',
    }
    assert configuration.MODEL_SUPPLIER_KEYS=={
        'CJ_MODEL_PROVIDER','CJ_DEEPSEEK_API_KEY',
        'CJ_DASHSCOPE_REGION','CJ_DASHSCOPE_MODEL','CJ_DASHSCOPE_ANSWER_MODEL',
    }
    for role in ('api','worker'):
        base=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES[role][role]))
        path=tmp_path/(role+'.env')
        def write(text):path.write_text(text);path.chmod(0o600)
        write(base+'CJ_MODEL_PROVIDER=dashscope\nCJ_DASHSCOPE_REGION=ap-southeast-1\n'
              'CJ_DASHSCOPE_MODEL=qwen3.8-flash\nCJ_DASHSCOPE_ANSWER_MODEL=qwen4-max\n'
              'CJ_DEEPSEEK_API_KEY=fixture-not-a-key\n')
        if role=='api':
            with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError,match='explicit_secret_environment_fields'):
                configuration.load_secret_environment(role,root=tmp_path)
            continue
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert os.environ['CJ_MODEL_PROVIDER']=='dashscope'
            assert os.environ['CJ_DASHSCOPE_REGION']=='ap-southeast-1'
            assert os.environ['CJ_DASHSCOPE_MODEL']=='qwen3.8-flash'
            assert os.environ['CJ_DASHSCOPE_ANSWER_MODEL']=='qwen4-max'
        write(base)
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert not any(name in os.environ for name in configuration.MODEL_SUPPLIER_KEYS)
        for name in sorted(configuration.MODEL_SUPPLIER_KEYS):
            with patch.dict(os.environ,{name:'from-container'},clear=True),\
                    pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
                configuration.load_secret_environment(role,root=tmp_path)


def test_no_common_env_name_is_refused_by_the_api_or_worker_loader(tmp_path):
    """#2466 follow-up: Hong Kong's common.env reaches both containers as an env_file, so a name it carries must never
    be in a set the loader refuses when it is already in the environment. #2466 registered the CJ_LIO_SKIP_INTAKE
    names in LIO_SWITCHES while common.env carried them, and the next image would not have started."""
    common=configuration.COMMON_ENV_NAMES
    assert {'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON','CJ_LIO_PERF_STREAM','CJ_HOT_SWITCHES',
            'CJ_BETA_DB_TARGET','CJ_LOCAL_NEEDS_PROFILE'}<=common
    refused_anywhere=(configuration.LIO_SWITCHES|configuration.MODEL_SUPPLIER_KEYS|configuration.FORMAL_SIGNIN_API
                      |configuration.FORMAL_SIGNIN_WORKER|configuration.SIGNIN_ADMIN_WORKER
                      |configuration.ASSEMBLY_CLEANUP|configuration.LIO_TRACE_SWITCHES)
    assert not common&refused_anywhere
    # Every role, not only api and worker: the operator containers (migrate, recovery, rehearsal, backup) also get
    # --env-file common.env.
    assert set(configuration.SECRET_FILES)=={'api','worker','migrate','recovery','rehearsal','backup'}
    for role,files in configuration.SECRET_FILES.items():
        root=tmp_path/role;root.mkdir()
        for file,names in files.items():
            assert not common&set(names)
            path=root/(file+'.env');path.write_text(''.join(name+'=fixture-only\n'for name in sorted(names)));path.chmod(0o600)
        # Every common.env name present at once, as the container sees it: start-up still works.
        with patch.dict(os.environ,{name:'from-common-env' for name in common},clear=True):
            configuration.load_secret_environment(role,root=root)
        # The check is real: one of the role's own secret names in the environment is still refused.
        with patch.dict(os.environ,{sorted(next(iter(files.values())))[0]:'leak'},clear=True),\
                pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
            configuration.load_secret_environment(role,root=root)
        if role in ('api','worker'):
            for name in ('CJ_LIO_FACT_BLOCKS','CJ_LIO_SAFETY_LINES'):
                with patch.dict(os.environ,{name:'1'},clear=True),\
                        pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
                    configuration.load_secret_environment(role,root=root)


def test_perf_switches_are_registered_per_reading_role_without_breaking_common_env(tmp_path):
    """#2210: performance switch names are optional keys of the role that reads them; absent stays the default;
    a name registered for the other role or not registered at all is still refused; and a leftover common.env
    copy (already in the container environment) does not stop startup, with the file value winning."""
    api,worker=configuration.PERF_SWITCHES_API,configuration.PERF_SWITCHES_WORKER
    assert api=={'CJ_LIO_TIMELINE_STATUS','CJ_CACHE_MIGRATION_VERSIONS','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE','CJ_API_PROCESSES',
                 'CJ_LIO_READ_LEASE','CJ_LIO_MEMORY_PREFILTER','CJ_BETA_DB_POOL_XLARGE','CJ_LIO_USER_MAX_PENDING',
                 'CJ_API_MAX_INFLIGHT','CJ_API_ADMIT_WAIT_MS','CJ_API_BUSY_RETRY_AFTER','CJ_MESSAGE_DELIVERY_NOTIFY',
                 'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON','CJ_LIO_SKIP_INTAKE_LATER'}
    assert worker=={'CJ_LIO_PERF_STREAM','CJ_LIO_PERF_STREAM_SUBJECTS_JSON','CJ_WORKER_ISOLATE_SCOPE_FAILURES','CJ_WORKER_SCOPE_CONCURRENCY',
                    'CJ_CACHE_MIGRATION_VERSIONS','CJ_BETA_DB_POOL_SIZE','CJ_BETA_DB_POOL_LARGE',
                    'CJ_WORKER_IDLE_BACKOFF_SECONDS','CJ_WORKER_CONCURRENCY_LARGE','CJ_BETA_DB_POOL_SIZE_WORKER','CJ_BETA_DB_POOL_XLARGE',
                    'CJ_EXTERNAL_GUARD','CJ_EXTERNAL_CACHE','CJ_GUARD_AMAP_RATE','CJ_GUARD_AMAP_BURST','CJ_GUARD_AMAP_FAILURES',
                    'CJ_GUARD_AMAP_OPEN_SECONDS','CJ_GUARD_MODEL_RATE','CJ_GUARD_MODEL_BURST','CJ_GUARD_MODEL_FAILURES',
                    'CJ_GUARD_MODEL_OPEN_SECONDS','CJ_WORKER_DELIVERY_NOTIFY',
                    'CJ_WORKER_NOTIFY_ADAPTIVE_BACKOFF','CJ_WORKER_DB_SESSION_REUSE',
                    'CJ_LIO_SKIP_INTAKE','CJ_LIO_SKIP_INTAKE_SUBJECTS_JSON','CJ_LIO_SKIP_INTAKE_LATER'}
    for role,mine,other in (('api',api,worker-api),('worker',worker,api-worker)):
        base=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES[role][role]))
        path=tmp_path/(role+'.env')
        def write(text):path.write_text(text);path.chmod(0o600)
        write(base+''.join(name+'=file-value\n'for name in sorted(mine)))
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert all(os.environ[name]=='file-value' for name in mine)
        write(base)
        with patch.dict(os.environ,{},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert not any(name in os.environ for name in mine)
        for name in sorted(other):
            write(base+name+'=on\n')
            with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError,match='explicit_secret_environment_fields'):
                configuration.load_secret_environment(role,root=tmp_path)
        write(base+'CJ_PERF_NOT_REGISTERED=on\n')
        with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError,match='explicit_secret_environment_fields'):
            configuration.load_secret_environment(role,root=tmp_path)
        # common.env still carries every switch today: startup must keep working, and the file value wins once moved.
        write(base)
        with patch.dict(os.environ,{name:'common-value' for name in mine},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert all(os.environ[name]=='common-value' for name in mine)
        write(base+''.join(name+'=file-value\n'for name in sorted(mine)))
        with patch.dict(os.environ,{name:'common-value' for name in mine},clear=True):
            configuration.load_secret_environment(role,root=tmp_path)
            assert all(os.environ[name]=='file-value' for name in mine)
        # the refusal for real secrets and LIO switches is unchanged.
        write(base)
        with patch.dict(os.environ,{'CJ_LIO_ANSWER_LAYOUT':'one-screen'},clear=True),\
                pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
            configuration.load_secret_environment(role,root=tmp_path)
        with patch.dict(os.environ,{sorted(configuration.SECRET_FILES[role][role])[0]:'leak'},clear=True),\
                pytest.raises(ValueError,match='persistent_container_secret_environment_refused'):
            configuration.load_secret_environment(role,root=tmp_path)


@pytest.mark.parametrize('count',[205,206,256])
def test_full_profile_policy_fits_secret_bound_without_changing_permissions(tmp_path,count):
    from cj_memory.typed_local import TypedConfiguration
    profile=dict(subjects=['self'],extents=['long_term','current'],context_ids=[],slots={
        name:dict(kind='preference',collection_allowed=True,semantic_resolved=True)
        for name in ('travel.pace','travel.budget','lodging.style','travel.interests','diet.taste')})
    subjects=['m4-synthetic-demo-'+format(i,'012x')for i in range(count)]
    value=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',
        expires_at='2026-12-31T00:00:00+00:00',profiles={s:profile for s in subjects}),
        travel_contexts={s:[]for s in subjects})
    raw=json.dumps(value,separators=(',',':')).encode()
    assert len(base64.b64encode(raw))>65536
    original=TypedConfiguration.from_bytes(raw)
    text=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES['api']['api']))
    text+=configuration.TYPED_POLICY_GZIP+'='+base64.b64encode(gzip.compress(raw)).decode()+'\n'
    assert len(text.encode())<=65536
    path=tmp_path/'api.env';path.write_text(text);path.chmod(0o600)
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('api',root=tmp_path)
        decoded=TypedConfiguration.from_bytes(configuration.typed_policy_bytes())
    assert decoded==original and len(decoded.collection.profiles)==count
    from cj_memory.typed_runtime import TypedRuntimeConfiguration
    runtime=dict(version='local-memory-run.2',collection=value,selections={
        s:dict(subject='self',slots=list(profile['slots']),max_bytes=1000)for s in subjects})
    runtime_raw=json.dumps(runtime,separators=(',',':')).encode()
    assert len(base64.b64encode(runtime_raw))>65536
    text=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    text+=configuration.MEMORY_RUN_POLICY_GZIP+'='+base64.b64encode(gzip.compress(runtime_raw)).decode()+'\n'
    assert len(text.encode())<=65536
    path=tmp_path/'worker.env';path.write_text(text);path.chmod(0o600)
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('worker',root=tmp_path)
        decoded_runtime=TypedRuntimeConfiguration.from_bytes(configuration.memory_run_policy_bytes())
    assert decoded_runtime==TypedRuntimeConfiguration.from_bytes(runtime_raw)


class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return datetime(2026,11,4,tzinfo=timezone.utc)


def activate(monkeypatch):
    monkeypatch.setattr(configuration,'datetime',Clock)
    for k,v in dict(CJ_ENV='local',CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_TRIAL_VALID_UNTIL='2026-11-20T00:00:00+00:00').items():monkeypatch.setenv(k,v)


def test_trial_and_explicit_environment_fail_closed(monkeypatch):
    activate(monkeypatch);configuration.authorization()
    monkeypatch.setenv('CJ_TRIAL_VALID_UNTIL','2026-11-03T00:00:00+00:00')
    with pytest.raises(ValueError):configuration.authorization()
    monkeypatch.setenv('CJ_TRIAL_VALID_UNTIL','2026-11-20T00:00:00+00:00');monkeypatch.setenv('CJ_ENV','production')
    with pytest.raises(ValueError):configuration.authorization()


def test_hk_pg_business_gate_requires_signed_forward_only_backup(tmp_path,monkeypatch):
    from deploy.hk import local_postgres
    key=Ed25519PrivateKey.generate()
    private=key.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())
    public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
    monkeypatch.setenv('CJ_BETA_RECOVERY_PRIVATE_B64',base64.b64encode(private).decode())
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64',base64.b64encode(public).decode())
    monkeypatch.delenv('CJ_BETA_DB_TARGET',raising=False)
    local_postgres.require_serving(tmp_path)
    monkeypatch.setenv('CJ_BETA_DB_TARGET','hk-local')
    with pytest.raises(FileNotFoundError):local_postgres.require_serving(tmp_path)
    marker=tmp_path/local_postgres.STATE
    checkpoint.atomic(marker,dict(version='g2c-hk-local.1',state='BACKUP_REQUIRED'))
    with pytest.raises(ValueError,match='manual backup gate'):local_postgres.require_serving(tmp_path)
    checkpoint.atomic(marker,dict(version='g2c-hk-local.1',state='FORWARD_ONLY'))
    local_postgres.require_serving(tmp_path)
    value=json.loads(marker.read_bytes());value['value']['state']='BACKUP_REQUIRED';marker.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='signature'):local_postgres.require_serving(tmp_path)


def test_shared_budget_transfer_keeps_unknown_and_fences_stale_instances(tmp_path,monkeypatch):
    monkeypatch.setattr(transfer,'MAC_ROOT',tmp_path/'mac')
    monkeypatch.setattr(transfer,'HK_ROOT',tmp_path/'hk')
    monkeypatch.setattr(budget_module,'HK_JOURNAL_ROOT',tmp_path/'hk')
    monkeypatch.setattr(budget_module,'HK_ANCHOR',tmp_path/'control/budget/adoption.json')
    clock=lambda:Clock.now(timezone.utc)
    original=AuthorizationBudget(tmp_path/'mac',clock=clock)
    stale=AuthorizationBudget(tmp_path/'mac',clock=clock)
    original.begin('unknown-original','model',b'synthetic')
    original.begin('weather-original','weather',b'synthetic');original.finish('weather-original',{'status':'RECEIVED'})
    before=original.inspect();destination=tmp_path/'transferred.sqlite'
    sha=seal(original.path,destination)
    for budget in (original,stale,AuthorizationBudget(tmp_path/'mac',clock=clock)):
        with pytest.raises(BudgetUnknown):budget.begin('new-mac','model',b'synthetic')
        with pytest.raises(BudgetUnknown):budget.finish('unknown-original',{'status':'RECEIVED'})
        assert budget.inspect()==before
    activate(monkeypatch);monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER',HK_PRODUCER)
    with pytest.raises(ValueError):adopt(destination,'0'*64)
    adopt(destination,sha)
    root=tmp_path/'hk'
    moved=AuthorizationBudget(root,clock=clock);assert moved.inspect()==before
    with pytest.raises(BudgetUnknown):moved.begin('unknown-original','model',b'synthetic')
    original_live=(root/'m4-outflows.sqlite').read_bytes()
    moved.begin('new-hk','model',b'synthetic')
    assert len(moved.inspect())==3 and original.inspect()==before
    with pytest.raises(ValueError,match='no_replay'):adopt(destination,sha)
    with pytest.raises(ValueError,match='no_second_export'):seal(original.path,tmp_path/'second.sqlite')
    live=root/'m4-outflows.sqlite';saved=root/'live.saved';live.rename(saved)
    with pytest.raises(BudgetUnknown):AuthorizationBudget(root,clock=clock)
    with pytest.raises(ValueError,match='no_replay'):adopt(destination,sha)
    saved.rename(live)
    current=live.read_bytes();live.write_bytes(original_live)
    with pytest.raises(BudgetUnknown):AuthorizationBudget(root,clock=clock)
    live.write_bytes(current)
    updates=[0];write=budget_module.save_anchor
    def interrupted(value):
        updates[0]+=1
        if updates[0]==2:raise OSError('synthetic anchor completion ACK lost')
        return write(value)
    with patch.object(budget_module,'save_anchor',interrupted),pytest.raises(OSError):moved.begin('unknown-cross-store','model',b'synthetic')
    assert json.loads(budget_module.HK_ANCHOR.read_bytes())['state']=='WRITE_INTENT'
    with pytest.raises(BudgetUnknown):AuthorizationBudget(root,clock=clock)
    with pytest.raises(BudgetUnknown):moved.begin('unknown-cross-store','model',b'synthetic')


def test_budget_transfer_refuses_empty_and_wrong_original_paths(tmp_path,monkeypatch):
    root=tmp_path/'original';root.mkdir();source=root/'m4-outflows.sqlite';source.touch()
    monkeypatch.setattr(transfer,'MAC_ROOT',root)
    with pytest.raises(ValueError,match='schema_required'):seal(source,tmp_path/'export.sqlite')
    assert not (root/'transfer.json').exists() and not (tmp_path/'export.sqlite').exists()
    with pytest.raises(ValueError,match='fixed_original_source'):seal(tmp_path/'other.sqlite',tmp_path/'export.sqlite')


class Objects:
    def __init__(self,*,lose_ack=False):self.objects={};self.puts=0;self.lose_ack=lose_ack
    def head_object(self,request):
        if request.key not in self.objects:
            error=oss_backup.oss.exceptions.ServiceError(status_code=404,code='NoSuchKey',request_id='synthetic',message='missing',ec='',timestamp='',request_target='synthetic')
            raise oss_backup.oss.exceptions.OperationError(name='HeadObject',error=error)
        return self.objects[request.key]
    def get_object_acl(self,request):return SimpleNamespace(acl='private')
    def put_object(self,request):
        self.puts+=1
        assert request.bucket==oss_backup.BUCKET and request.acl=='private' and request.forbid_overwrite
        assert request.server_side_encryption=='AES256'
        data=request.body.read();assert len(data)==request.content_length
        self.objects[request.key]=SimpleNamespace(content_length=len(data),metadata=request.metadata,server_side_encryption='AES256')
        if self.lose_ack:raise TimeoutError('synthetic response lost after write')


def test_unknown_put_checks_original_head_and_never_reissues(tmp_path,monkeypatch):
    activate(monkeypatch);path=tmp_path/'database.dump';path.write_bytes(b'synthetic checkpoint')
    key='backups/20261104T000000Z-'+'a'*64+'/database.dump';journal=tmp_path/'intent.json';objects=Objects(lose_ack=True)
    with pytest.raises(TimeoutError):oss_backup.upload_file(objects,path,key,journal)
    assert json.loads(journal.read_bytes())['state']=='INTENT'
    assert oss_backup.upload_file(objects,path,key,journal)=='HEAD_CONFIRMED' and objects.puts==1
    objects.objects.clear()
    with pytest.raises(ValueError,match='unknown_no_resend'):oss_backup.upload_file(objects,path,key,journal)
    assert objects.puts==1


def test_competing_backup_attempts_claim_only_one_original_put(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier,Event,current_thread

    activate(monkeypatch)
    path=tmp_path/'database.dump';path.write_bytes(b'synthetic checkpoint')
    key='backups/20261104T000000Z-'+'a'*64+'/database.dump'
    journal=tmp_path/'intent.json'
    missing=Barrier(2);put_started=Event();release=Event();first_head=set()

    class DelayedObjects(Objects):
        def head_object(self,request):
            worker=current_thread().name
            if worker not in first_head:
                first_head.add(worker)
                try:return super().head_object(request)
                except oss_backup.oss.exceptions.OperationError:
                    missing.wait(5)
                    if worker.startswith('contender'):assert put_started.wait(5)
                    raise
            return super().head_object(request)

        def put_object(self,request):
            if current_thread().name.startswith('original'):
                put_started.set()
                assert release.wait(5)
            return super().put_object(request)

    objects=DelayedObjects()
    with (ThreadPoolExecutor(max_workers=1,thread_name_prefix='original') as owner,
          ThreadPoolExecutor(max_workers=1,thread_name_prefix='contender') as other):
        first=owner.submit(oss_backup.upload_file,objects,path,key,journal)
        second=other.submit(oss_backup.upload_file,objects,path,key,journal)
        try:
            with pytest.raises(ValueError,match='original_upload_unknown_no_resend'):
                second.result(5)
            assert json.loads(journal.read_bytes())['state']=='INTENT'
        finally:release.set()
        assert first.result(5)=='HEAD_CONFIRMED'
    assert objects.puts==1 and json.loads(journal.read_bytes())['state']=='RECEIVED'


def test_daily_backup_releases_local_fence_for_original_upload(tmp_path,monkeypatch,capsys):
    from contextlib import contextmanager
    from deploy.hk import backup

    control=tmp_path/'control';control.mkdir();root=tmp_path/'backups';root.mkdir()
    monkeypatch.setenv('CJ_DEPLOY_CONTROL',str(control))
    monkeypatch.setenv('CJ_BETA_BACKUP_ROOT',str(root))
    monkeypatch.setattr(backup,'authorization',lambda:None)
    state=dict(version='g2c-beta-daily.1',day=datetime.now(timezone.utc).strftime('%Y%m%d'),
               previous=None,state='EXPORTED')
    saved=dict(state)
    held=False

    @contextmanager
    def lock(path):
        nonlocal held
        assert path==root and not held
        held=True
        try:yield
        finally:held=False

    def store(path,value):
        assert path==control/'daily.json' and held
        saved.update(value)

    def upload(package,journal):
        assert not held
        assert package==root/state['day'] and journal==root/'upload-journal'
        assert saved==state
        return {'database.dump':'HEAD_CONFIRMED','manifest.json':'HEAD_CONFIRMED'}

    (control/'daily.json').touch()
    monkeypatch.setattr(checkpoint,'lock',lock)
    monkeypatch.setattr(checkpoint,'verified',lambda _:dict(saved))
    monkeypatch.setattr(checkpoint,'atomic',store)
    monkeypatch.setattr(oss_backup,'upload_package',upload)
    backup.run()
    assert saved['state']=='COMPLETE'
    assert json.loads(capsys.readouterr().out)['status']=='COMPLETE'


def test_backup_existing_object_mismatch_or_prefix_is_rejected(tmp_path,monkeypatch):
    activate(monkeypatch);path=tmp_path/'manifest.json';path.write_bytes(b'synthetic')
    objects=Objects();key='backups/20261104T000000Z-'+'a'*64+'/manifest.json'
    objects.objects[key]=SimpleNamespace(content_length=9,metadata={'sha256':'wrong'},server_side_encryption='AES256')
    with pytest.raises(ValueError):oss_backup.upload_file(objects,path,key,tmp_path/'journal.json')
    with pytest.raises(ValueError):oss_backup.upload_file(objects,path,'other-prefix/file',tmp_path/'journal.json')
    assert objects.puts==0


def test_checkpoint_signature_tamper_wrong_key_and_public_release(tmp_path,monkeypatch):
    activate(monkeypatch);key=Ed25519PrivateKey.generate()
    private=key.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())
    public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
    monkeypatch.setenv('CJ_BETA_RECOVERY_PRIVATE_B64',base64.b64encode(private).decode())
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64',base64.b64encode(public).decode())
    path=tmp_path/'release.json';checkpoint.atomic(path,{'version':'synthetic'},public=True)
    assert path.stat().st_mode&0o777==0o644 and checkpoint.verified(path)=={'version':'synthetic'}
    value=json.loads(path.read_bytes());value['value']['version']='tampered';path.write_text(json.dumps(value))
    with pytest.raises(ValueError):checkpoint.verified(path)
    checkpoint.atomic(path,{'version':'synthetic'})
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64',base64.b64encode(bytes(32)).decode())
    with pytest.raises(ValueError):checkpoint.verified(path)


def test_backup_download_validates_bytes_and_never_reissues_partial(tmp_path,monkeypatch):
    activate(monkeypatch);data=b'synthetic archive';sha=hashlib.sha256(data).hexdigest()
    key='backups/20261104T000000Z-'+sha+'/database.dump'
    class Download:
        calls=0
        def get_object_acl(self,request):return SimpleNamespace(acl='private')
        def get_object(self,request):
            self.calls+=1
            class Body(io.BytesIO):
                def iter_bytes(self,*,block_size):
                    while chunk:=self.read(block_size):yield chunk
            return SimpleNamespace(content_length=len(data),metadata={'sha256':sha},server_side_encryption='AES256',body=Body(data))
    service=Download();path=tmp_path/'database.dump'
    assert oss_backup.download_file(service,key,path,sha,limit=1024)=='GET_VERIFIED'
    assert oss_backup.download_file(service,key,path,sha,limit=1024)=='READ_ONLY_ORIGINAL' and service.calls==1
    path.write_bytes(b'partial')
    with pytest.raises(ValueError,match='unknown_no_resend'):oss_backup.download_file(service,key,path,sha,limit=1024)
    assert service.calls==1


def test_secret_environment_only_enters_process_after_owned_file_validation(tmp_path,monkeypatch):
    values={'CJ_SUPABASE_RUNTIME_URI':'synthetic-uri','CJ_BETA_CONFIRMATION_B64':'synthetic-confirm','CJ_BETA_HISTORY_B64':'synthetic-history'}
    path=tmp_path/'api.env';path.write_text('\n'.join(k+'='+v for k,v in values.items())+'\n');path.chmod(0o644)
    with patch.dict(os.environ):
        with pytest.raises(ValueError,match='0600'):configuration.load_secret_environment('api',root=tmp_path)
        assert all(name not in os.environ for name in values)
        path.chmod(0o600);configuration.load_secret_environment('api',root=tmp_path)
        for name,value in values.items():assert os.environ[name]==value
        with pytest.raises(ValueError,match='persistent_container_secret'):configuration.load_secret_environment('api',root=tmp_path)


def test_typed_policy_is_optional_and_api_file_only(tmp_path):
    name='CJ_BETA_TYPED_MEMORY_POLICY_B64'
    required={'CJ_SUPABASE_RUNTIME_URI':'synthetic-uri','CJ_BETA_CONFIRMATION_B64':'synthetic-confirm','CJ_BETA_HISTORY_B64':'synthetic-history'}
    values={**required,name:'synthetic-private-policy'}
    path=tmp_path/'api.env';path.write_text('\n'.join(k+'='+v for k,v in values.items())+'\n');path.chmod(0o600)
    with patch.dict(os.environ):
        for key in values:os.environ.pop(key,None)
        configuration.load_secret_environment('api',root=tmp_path)
        assert os.environ[name]==values[name]
        with pytest.raises(ValueError,match='persistent_container_secret'):
            configuration.load_secret_environment('api',root=tmp_path)
    # The existing mandatory credentials and rejection of unknown fields stay
    # binding; the policy is configuration, never a new worker credential.
    for change in ({name:'policy'}, {**required,'UNKNOWN_POLICY_FIELD':'policy'}):
        path.write_text('\n'.join(k+'='+v for k,v in change.items())+'\n')
        with patch.dict(os.environ):
            for key in values:os.environ.pop(key,None)
            with pytest.raises(ValueError):configuration.load_secret_environment('api',root=tmp_path)
    worker={k:'synthetic-value' for k in configuration.SECRET_FILES['worker']['worker']}
    path=tmp_path/'worker.env';path.write_text('\n'.join(k+'='+v for k,v in {**worker,name:'policy'}.items())+'\n');path.chmod(0o600)
    with patch.dict(os.environ):
        for key in {*worker,name}:os.environ.pop(key,None)
        with pytest.raises(ValueError):configuration.load_secret_environment('worker',root=tmp_path)


def test_typed_run_policy_requires_original_worker_file_and_mandatory_keys(tmp_path):
    name=configuration.MEMORY_RUN_POLICY
    credential=configuration.ASSEMBLY_RUN_CREDENTIAL_SUBJECTS
    streaming=configuration.ASSEMBLY_MODEL_STREAM_SUBJECTS
    required={k:'synthetic-value' for k in configuration.SECRET_FILES['worker']['worker']}
    path=tmp_path/'worker.env'
    for values,accepted in ((required,True),({**required,name:'synthetic-policy',credential:'[]',streaming:'[]'},True),
                            ({name:'synthetic-policy'},False),({**required,configuration.TYPED_POLICY:'wrong-role'},False)):
        path.write_text('\n'.join(k+'='+v for k,v in values.items())+'\n');path.chmod(0o600)
        with patch.dict(os.environ):
            for key in {*required,name,credential,streaming,configuration.TYPED_POLICY}:os.environ.pop(key,None)
            if accepted:
                configuration.load_secret_environment('worker',root=tmp_path)
                assert all(os.environ[k]==v for k,v in values.items())
                with pytest.raises(ValueError,match='persistent_container_secret'):
                    configuration.load_secret_environment('worker',root=tmp_path)
            else:
                with pytest.raises(ValueError):configuration.load_secret_environment('worker',root=tmp_path)
                assert all(key not in os.environ for key in values)
    api={k:'synthetic-value' for k in configuration.SECRET_FILES['api']['api']}
    for worker_only in (name,credential,streaming):
        (tmp_path/'api.env').write_text('\n'.join(k+'='+v for k,v in {**api,worker_only:'wrong-role'}.items())+'\n')
        (tmp_path/'api.env').chmod(0o600)
        with patch.dict(os.environ):
            for key in {*api,worker_only}:os.environ.pop(key,None)
            with pytest.raises(ValueError):configuration.load_secret_environment('api',root=tmp_path)


def test_worker_typed_runtime_invites_role_and_database_capability(tmp_path,monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cj_api.local_app import scope_for,ISSUER
    activate(monkeypatch)
    who='m4-synthetic-worker-policy'
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    private=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    public=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    context=dict(version='CJ-LOCAL-RUN@2',history=[],current=dict(meter=dict(unit='provider_call',budget=20,
        period_start=1,period_end=2000000000,max_steps=8,max_tools=1,max_output=5000,max_seconds=120),
        output_limits=dict(model=2000,tool=2000,memory=1000)))
    for k,v in dict(CJ_BETA_SUBJECTS_JSON=json.dumps([who]),CJ_BETA_RUN_CONTEXT_JSON=json.dumps(context),
        CJ_BETA_SIGNING_PRIVATE_B64=base64.b64encode(private).decode(),CJ_BETA_SIGNING_PUBLIC_B64=base64.b64encode(public).decode(),
        CJ_SUPABASE_RUNTIME_URI='synthetic-not-connected',CJ_SUPABASE_CA_FILE='synthetic-not-opened').items():monkeypatch.setenv(k,v)
    monkeypatch.delenv(configuration.TYPED_POLICY,raising=False)
    profile=dict(subjects=['self'],slots={'preference':dict(kind='preference',collection_allowed=True,semantic_resolved=True)},
                 extents=['long_term','current'],context_ids=[])
    collection=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',
        expires_at='2099-11-30T23:59:59+08:00',profiles={who:profile}),travel_contexts={who:[]})
    policy=dict(version='local-memory-run.2',collection=collection,selections={who:dict(subject='self',slots=['preference'],max_bytes=1000)})
    def choose(value):monkeypatch.setenv(configuration.MEMORY_RUN_POLICY,base64.b64encode(json.dumps(value).encode()).decode())
    # A private, immediately unlinked descriptor keeps this test portable to Mac.
    # The Linux runtime_check separately verifies native memfd -> signing token.
    def descriptor(*args):
        p=tmp_path/'unlinked-signing';fd=os.open(p,os.O_RDWR|os.O_CREAT|os.O_EXCL,0o600);p.unlink();return fd
    monkeypatch.setattr(configuration.os,'memfd_create',descriptor,raising=False)
    choose(policy)
    with pytest.raises(ValueError,match='worker_only'):configuration.Runtime.load(tmp_path/'wrong-api')
    runtime=configuration.Runtime.load(tmp_path/'valid',worker=True)
    try:
        assert runtime.typed_memory is None
        assert runtime.memory_configuration_for_scope(scope_for(ISSUER,who)) is runtime.memory_runtime
        assert runtime.memory_configuration_for_scope(scope_for(ISSUER,'m4-synthetic-other')) is None
        with patch.object(configuration,'SupabaseTestDatabase') as database:
            runtime.database();assert database.call_args.kwargs['travel_context'] is True
    finally:runtime.close()
    bad=json.loads(json.dumps(policy));bad['collection']['collection']['profiles']['m4-synthetic-unselected']=profile
    bad['collection']['travel_contexts']['m4-synthetic-unselected']=[];choose(bad)
    with pytest.raises(ValueError,match='explicit_memory_run_selection'):configuration.Runtime.load(tmp_path/'unselected',worker=True)
    bad=json.loads(json.dumps(policy));bad['selections']['m4-synthetic-foreign']=bad['selections'].pop(who)
    bad['collection']['collection']['profiles']={'m4-synthetic-foreign':profile};bad['collection']['travel_contexts']={'m4-synthetic-foreign':[]};choose(bad)
    with pytest.raises(ValueError,match='explicit_memory_run_selection'):configuration.Runtime.load(tmp_path/'foreign',worker=True)
    choose(dict(policy,version='UNKNOWN'))
    with pytest.raises(ValueError):configuration.Runtime.load(tmp_path/'unknown',worker=True)
    choose(policy);monkeypatch.setenv(configuration.TYPED_POLICY,base64.b64encode(json.dumps(collection).encode()).decode())
    with pytest.raises(ValueError,match='API_only'):configuration.Runtime.load(tmp_path/'mixed',worker=True)
    monkeypatch.delenv(configuration.MEMORY_RUN_POLICY);monkeypatch.delenv(configuration.TYPED_POLICY)
    runtime=configuration.Runtime.load(tmp_path/'default',worker=True)
    try:
        assert runtime.memory_runtime is None and runtime.memory_configuration_for_scope(scope_for(ISSUER,who)) is None
        with patch.object(configuration,'SupabaseTestDatabase') as database:
            runtime.database();assert database.call_args.kwargs['travel_context'] is False
    finally:runtime.close()

    pair=['m4-synthetic-660-0123456789ab-'+language for language in ('zh','en')]
    monkeypatch.setenv('CJ_BETA_SUBJECTS_JSON',json.dumps([who,*pair]))
    monkeypatch.setenv(configuration.ASSEMBLY_SUBJECTS,json.dumps(pair))
    for subject in pair:
        collection['collection']['profiles'][subject]=profile
        collection['travel_contexts'][subject]=[]
        policy['selections'][subject]=policy['selections'][who]
    choose(policy)
    runtime=configuration.Runtime.load(tmp_path/'assembly-default',worker=True)
    try:assert runtime.assembly_run_credential_subjects==runtime.assembly_model_stream_subjects==frozenset()
    finally:runtime.close()
    name=configuration.ASSEMBLY_RUN_CREDENTIAL_SUBJECTS
    for invalid in ([],pair[:1],[pair[0],pair[0]],[who,pair[1]],[*pair,who]):
        monkeypatch.setenv(name,json.dumps(invalid))
        with pytest.raises(ValueError,match='assembly_run_credential_pair'):
            configuration.Runtime.load(tmp_path/'invalid-credential-pair',worker=True)
    monkeypatch.setenv(name,json.dumps(pair[::-1]))
    with pytest.raises(ValueError,match='assembly_run_credential_pair'):
        configuration.Runtime.load(tmp_path/'wrong-credential-role')
    runtime=configuration.Runtime.load(tmp_path/'approved-credential-pair',worker=True)
    try:assert runtime.assembly_run_credential_subjects==frozenset(pair)
    finally:runtime.close()
    name=configuration.ASSEMBLY_MODEL_STREAM_SUBJECTS
    for invalid in ([],pair[:1],[pair[0],pair[0]],[who,pair[1]],[*pair,who]):
        monkeypatch.setenv(name,json.dumps(invalid))
        with pytest.raises(ValueError,match='assembly_model_stream_pair'):
            configuration.Runtime.load(tmp_path/'invalid-stream-pair',worker=True)
    monkeypatch.setenv(name,json.dumps(pair))
    runtime=configuration.Runtime.load(tmp_path/'approved-stream-pair',worker=True)
    try:assert runtime.assembly_model_stream_subjects==frozenset(pair)
    finally:runtime.close()
    monkeypatch.delenv(configuration.ASSEMBLY_RUN_CREDENTIAL_SUBJECTS)
    with pytest.raises(ValueError,match='assembly_model_stream_pair'):
        configuration.Runtime.load(tmp_path/'wrong-stream-role')


def test_api_typed_message_subjects_require_private_policy_and_role(tmp_path,monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa
    activate(monkeypatch)
    a,b='m4-synthetic-gate-a','m4-synthetic-gate-b'
    public=rsa.generate_private_key(public_exponent=65537,key_size=2048).public_key().public_bytes(
        serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    context=dict(version='CJ-LOCAL-RUN@2',history=[],current=dict(meter=dict(unit='provider_call',budget=20,
        period_start=1,period_end=2000000000,max_steps=8,max_tools=1,max_output=5000,max_seconds=120),
        output_limits=dict(model=2000,tool=2000,memory=1000)))
    profile=dict(subjects=['self'],slots={'preference':dict(kind='preference',collection_allowed=True,semantic_resolved=True)},
        extents=['long_term','current'],context_ids=[])
    policy=dict(version='local-memory-typed.1',collection=dict(version='local-memory-policy.1',
        expires_at='2099-11-30T23:59:59+08:00',profiles={b:profile}),travel_contexts={b:[]})
    for k,v in dict(CJ_BETA_SUBJECTS_JSON=json.dumps([a,b]),CJ_BETA_RUN_CONTEXT_JSON=json.dumps(context),
        CJ_BETA_SIGNING_PUBLIC_B64=base64.b64encode(public).decode()).items():monkeypatch.setenv(k,v)
    monkeypatch.delenv(configuration.MEMORY_RUN_POLICY,raising=False)
    monkeypatch.setenv(configuration.TYPED_POLICY,base64.b64encode(json.dumps(policy).encode()).decode())
    for selected in ({},None,[],[b,b],[a],['m4-synthetic-uninvited'],b):
        monkeypatch.setenv(configuration.TYPED_MESSAGE_SUBJECTS,json.dumps(selected))
        with pytest.raises(ValueError,match='explicit_typed_message_policy'):
            configuration.Runtime.load(tmp_path/'invalid')
    monkeypatch.setenv(configuration.TYPED_MESSAGE_SUBJECTS,json.dumps([b]))
    runtime=configuration.Runtime.load(tmp_path/'valid')
    try:assert runtime.typed_message_subjects==frozenset((b,))
    finally:runtime.close()
    # The same opt-in cannot enter Config.Env or the worker's private file.
    required={k:'synthetic-value' for k in configuration.SECRET_FILES['api']['api']}
    values={**required,configuration.TYPED_MESSAGE_SUBJECTS:json.dumps([b])}
    (tmp_path/'api.env').write_text('\n'.join(k+'='+v for k,v in values.items())+'\n');(tmp_path/'api.env').chmod(0o600)
    with patch.dict(os.environ):
        for key in {*values,configuration.TYPED_POLICY}:os.environ.pop(key,None)
        configuration.load_secret_environment('api',root=tmp_path)
        assert os.environ[configuration.TYPED_MESSAGE_SUBJECTS]==json.dumps([b])
    monkeypatch.delenv(configuration.TYPED_POLICY)
    with pytest.raises(ValueError,match='explicit_typed_message_policy'):configuration.Runtime.load(tmp_path/'missing-policy')
    with pytest.raises(ValueError,match='API_only'):configuration.Runtime.load(tmp_path/'worker',worker=True)
    worker={k:'synthetic-value' for k in configuration.SECRET_FILES['worker']['worker']}
    (tmp_path/'worker.env').write_text('\n'.join(k+'='+v for k,v in {**worker,configuration.TYPED_MESSAGE_SUBJECTS:'[]'}.items())+'\n')
    (tmp_path/'worker.env').chmod(0o600)
    with patch.dict(os.environ):
        for key in {*worker,configuration.TYPED_MESSAGE_SUBJECTS}:os.environ.pop(key,None)
        with pytest.raises(ValueError):configuration.load_secret_environment('worker',root=tmp_path)


def test_trial_expiry_at_final_model_and_fact_guard_sends_nothing(tmp_path,monkeypatch):
    import asyncio
    import httpx
    from unittest.mock import AsyncMock
    from cj_agent.provider import DashScopeConfig,MeteredDashScopeProvider,M4_BASE,M4_MODEL,ProviderUnknown
    from cj_api.real_services import RealServices,RealTools,ModelInput,TOOL_SYSTEM
    activate(monkeypatch)
    now=[datetime(2026,11,4,tzinfo=timezone.utc)]
    class MovingClock(datetime):
        @classmethod
        def now(cls,tz=None):return now[0]
    monkeypatch.setattr(configuration,'datetime',MovingClock)
    monkeypatch.setenv('CJ_TRIAL_VALID_UNTIL','2026-11-04T00:00:01+00:00')
    from zoneinfo import ZoneInfo
    # The budget's own clock is the test's moving clock too (Asia/Shanghai, as the real default). Without it the budget read the real
    # date and, after 2026-12-01 00:00+08 (m4_original_period_end), failed with 'M4 authorization expired' whatever the test did.
    budget=AuthorizationBudget(tmp_path,authorization_guard=configuration.authorization,
                               clock=lambda:now[0].astimezone(ZoneInfo('Asia/Shanghai')))
    sent=[]
    def forbidden(request):sent.append(request);raise AssertionError('expired send')
    provider=MeteredDashScopeProvider(DashScopeConfig(M4_BASE,M4_MODEL,'synthetic-model-key-000000'),budget,
        transport=httpx.MockTransport(forbidden))
    services=RealServices(provider,'synthetic-amap-key-000000',frozenset({'m4-synthetic-trial'}))
    tools=RealTools(services)
    operation=SimpleNamespace(binding=SimpleNamespace(scope='local:https://local.g2c.invalid:m4-synthetic-trial'),
        command=SimpleNamespace(attempt_id='trial-model'))
    prepared=tools._model_input(ModelInput([dict(role='user',content='Synthetic trial boundary')],TOOL_SYSTEM,provider,{}))
    def expired_guard():now[0]=datetime(2026,11,4,0,0,2,tzinfo=timezone.utc);return True
    with pytest.raises(ProviderUnknown):list(prepared.bind_operation(operation,expired_guard)())
    assert sent==[] and [(r['kind'],r['state']) for r in budget.inspect()]==[('model','INTENT')]
    now[0]=datetime(2026,11,4,tzinfo=timezone.utc)
    raw=json.dumps(dict(version='FACT-query.1',fact_key='entry_notice',region='China',dates=dict(start='2026-11-04',end='2026-11-04'),conditions={})).encode()
    prepared=tools._tool_input('fact',(raw,'synthetic-trial-ref'))
    operation.command.attempt_id='trial-fact'
    async def dns(*args,**kwargs):return [(2,1,6,'',('93.184.216.34',443))]
    with patch('asyncio.BaseEventLoop.getaddrinfo',dns),patch('cj_fact.live_source.PinnedHTTPSTransport.__call__',new_callable=AsyncMock) as send:
        with pytest.raises(BudgetUnknown):list(prepared.bind_operation(operation,expired_guard)())
        send.assert_not_called()
    assert [(r['kind'],r['state']) for r in budget.inspect()]==[('model','INTENT'),('fact','INTENT')]


def test_worker_pulse_keeps_queries_and_stop_gate_available_during_dispatch(tmp_path,monkeypatch):
    import time
    from deploy.hk import entrypoint
    activate(monkeypatch);monkeypatch.setenv('CJ_DEPLOY_HEARTBEAT',str(tmp_path))
    monkeypatch.setenv('CJ_DEPLOY_CONTROL',str(tmp_path/'control'))
    now=[100.0];monkeypatch.setattr(entrypoint.time,'time',lambda:now[0])
    database=SimpleNamespace(_open_runtime_connection=lambda:nullcontext(None))
    from contextlib import nullcontext
    with patch.object(entrypoint.checkpoint,'require_release',return_value=None),entrypoint.worker_pulse():
        deadline=time.monotonic()+6
        while not (tmp_path/'worker.json').exists() and time.monotonic()<deadline:time.sleep(.01)
        assert entrypoint.ready(database) is None
        now[0]=120.0
        # This is the same worker pulse while its dispatch body is still blocked.
        assert entrypoint.ready(database)=='worker_heartbeat_stale'
        while json.loads((tmp_path/'worker.json').read_bytes())['at']<120 and time.monotonic()<deadline:time.sleep(.01)
        assert entrypoint.ready(database) is None


def test_recovery_preserves_existing_target_gate_before_any_source_failure(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from deploy.hk import schema,staging
    source=tmp_path/'source';target=tmp_path/'target';source.mkdir();target.mkdir()
    release=target/'release.json';release.write_bytes(b'original untouched release')
    @contextmanager
    def failed_operator():
        raise ValueError('synthetic source unavailable')
        yield
    monkeypatch.setattr(checkpoint,'operator',failed_operator)
    monkeypatch.setattr(schema,'load',lambda root:{})
    config=dict(host='/tmp/synthetic-unconnected-only',dbname='postgres',user='synthetic')
    with pytest.raises(ValueError,match='source unavailable'):
        checkpoint.restore(config,tmp_path/'base',tmp_path/'safety',source,target,schema_root=tmp_path)
    assert release.read_bytes()==b'original untouched release'
    with pytest.raises(ValueError,match='distinct_isolated_control'):
        checkpoint.restore(config,tmp_path/'base',tmp_path/'safety',target,target,schema_root=tmp_path)
    assert release.read_bytes()==b'original untouched release'
    from unittest.mock import MagicMock
    connection=MagicMock()
    with pytest.raises(ValueError,match='owned_fresh_PG17_cluster'):
        staging.require_isolated(connection,config)
    connection.execute.assert_not_called()


def test_resume_wrong_data_system_id_never_starts_or_stops_postgres(tmp_path,monkeypatch):
    from deploy.hk import staging
    root=tmp_path/'original';root.mkdir(mode=0o700);data=root/'data';data.mkdir(mode=0o700);(data/'PG_VERSION').write_text('17')
    import pwd
    role=pwd.getpwuid(os.getuid()).pw_name
    birth=dict(version='g2c-beta-isolated-cluster.1',data=str(data.resolve()),socket='/private/tmp/g2c-socket-synthetic' if Path('/tmp').resolve()==Path('/private/tmp') else '/tmp/g2c-socket-synthetic',role=role,uid=os.getuid(),system_identifier='111')
    # A real private socket directory, but a readonly control-file mismatch.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='g2c-socket-',dir='/tmp') as socket:
        birth['socket']=str(Path(socket).resolve())
        monkeypatch.setattr(checkpoint,'verified',lambda path:birth)
        calls=[]
        def process(argv,**kwargs):
            calls.append(argv)
            assert Path(argv[0]).name=='pg_controldata'
            return SimpleNamespace(stdout=b'Database system identifier: 222\n',returncode=0)
        monkeypatch.setattr(staging.subprocess,'run',process)
        with pytest.raises(ValueError,match='identity_changed_before_start'):
            with staging.cluster(root=root,resume=True):raise AssertionError('wrong PG admitted')
        assert len(calls)==1 and (data/'PG_VERSION').read_text()=='17'


def test_hk_cli_requires_explicit_persistent_mount_and_fixed_identity(tmp_path,monkeypatch):
    from deploy.hk import recovery
    base=tmp_path/'rehearsals';base.mkdir(mode=0o700)
    monkeypatch.setattr(recovery,'REHEARSALS',base)
    original=Path.read_text
    mount=[f'1 2 0:3 / {base} rw - tmpfs tmpfs rw\n']
    def read(path,*args,**kwargs):
        if path==Path('/proc/self/mountinfo'):return mount[0]
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'read_text',read)
    identity='a'*32
    with pytest.raises(ValueError,match='persistent_rehearsal_bind_mount'):recovery.persistent_target(identity)
    mount[0]=f'1 2 8:1 /srv/g2c-beta/rehearsals {base} rw - ext4 /dev/vda1 rw\n'
    assert recovery.persistent_target(identity)==base/identity
    with pytest.raises(ValueError):recovery.persistent_target('../outside')
    (base/identity).symlink_to(tmp_path/'other')
    with pytest.raises(ValueError):recovery.persistent_target(identity)


@pytest.mark.parametrize('version',[1,2])
@pytest.mark.parametrize('approved_budget',[80,800])
def test_existing_quota_inspection_accepts_both_formats_without_reset(monkeypatch,version,approved_budget):
    from dataclasses import asdict,replace
    from cj_api.local_run_context import LocalRunContext,RunProfile,load_run_context
    from cj_usage.core import Config,Ledger,LedgerV2
    from deploy.hk import demo_quota
    cfg=Config('provider_call',80,100,200,24,12,65536,600)
    current=LocalRunContext(RunProfile(cfg,dict(model=12000,tool=48000,memory=1000)),(),'CJ-LOCAL-RUN@2')
    following=LocalRunContext(RunProfile(replace(cfg,period_start=200,period_end=300),current.current.output_limits),(),current.version)
    document=dict(version=current.version,current=dict(meter=asdict(cfg),output_limits=current.current.output_limits),history=[])
    monkeypatch.setenv('CJ_BETA_RUN_CONTEXT_JSON',json.dumps(document))
    monkeypatch.setattr(demo_quota,'authorization',lambda:None)
    monkeypatch.setattr(demo_quota,'beta_subjects',lambda:({'synthetic-one'},{'synthetic-one'}))
    monkeypatch.setattr(demo_quota,'demo_periods',lambda original,now:(current,following))
    seen=[]
    class Database:
        def execute(self,sql,args):
            assert sql.startswith('SELECT format_version,ledger')
            seen.append(args[0]);profile=current if len(seen)==1 else following
            ledger=(Ledger if version==1 else LedgerV2)(config=replace(profile.current.meter,budget=approved_budget))
            return SimpleNamespace(fetchone=lambda:(version,asdict(ledger)))
    keys,count,next_count=demo_quota._existing_ledgers(Database(),approved_budget,resume=True)
    assert keys==seen and len(set(keys))==2 and(count,next_count)==(1,1)


def test_hk_roles_create_ops_console_without_login():
    # #1771: Hong Kong creates cj_ops_console only for the committed grants, never as a login.
    from deploy.hk import schema
    roles=schema.application_roles()
    migrate=schema.migrate
    sources=[line for m in migrate.load()
             for line in (migrate.ROOT/m['file']).read_text().splitlines() if line.startswith('CREATE ROLE ')]
    assert [r.split()[2] for r in roles]==['cj_m1_runtime','cj_local_cleanup','cj_ops_console','cj_signin_worker',
                                         'cj_signin_admin','cj_signin_email_match','cj_ops_metrics_ro',
                                         'cj_ops_feedback_ro','cj_account_provisioner']
    assert roles[:2]==sources[:2]  # the two existing roles stay exactly as committed
    ops=roles[2]
    assert ' NOLOGIN ' in ops and ' LOGIN ' not in ops and 'NOBYPASSRLS' in ops
    assert ops==sources[2].replace(' LOGIN ',' NOLOGIN ')  # every other attribute unchanged


def test_hk_roles_create_signin_worker_without_login(monkeypatch):
    # #1883: Hong Kong creates cj_signin_worker only for the committed grants; login and credential are JT's step.
    from deploy.hk import schema
    roles=schema.application_roles()
    migrate=schema.migrate
    sources=[line for m in migrate.load()
             for line in (migrate.ROOT/m['file']).read_text().splitlines() if line.startswith('CREATE ROLE ')]
    worker=roles[3]
    assert worker.split()[2]=='cj_signin_worker' and sources[3].split()[2]=='cj_signin_worker'
    assert ' NOLOGIN ' in worker and ' LOGIN ' not in worker and 'NOBYPASSRLS' in worker and 'NOINHERIT' in worker
    assert worker==sources[3].replace(' LOGIN ',' NOLOGIN ')  # every other attribute unchanged
    full=migrate.load()
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']<=62])  # chains cut before 0063
    assert [r.split()[2] for r in schema.application_roles()]==['cj_m1_runtime','cj_local_cleanup','cj_ops_console']
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']!=11])  # a committed role missing
    with pytest.raises(ValueError,match='exact_committed_application_roles_required'):schema.application_roles()


def test_hk_roles_create_signin_admin_without_login(monkeypatch):
    # #1883 user admin P1 (0066): Hong Kong creates cj_signin_admin only for the committed grants; login and
    # credential are JT's step.
    from deploy.hk import schema
    roles=schema.application_roles()
    migrate=schema.migrate
    sources=[line for m in migrate.load()
             for line in (migrate.ROOT/m['file']).read_text().splitlines() if line.startswith('CREATE ROLE ')]
    admin=roles[4]
    assert admin.split()[2]=='cj_signin_admin' and sources[4].split()[2]=='cj_signin_admin'
    assert ' NOLOGIN ' in admin and ' LOGIN ' not in admin and 'NOBYPASSRLS' in admin and 'NOINHERIT' in admin
    assert admin==sources[4].replace(' LOGIN ',' NOLOGIN ')  # every other attribute unchanged
    match=roles[5]  # owner of the email match function: NOLOGIN as committed, never rewritten
    assert match==sources[5] and match.split()[2]=='cj_signin_email_match' and ' NOLOGIN ' in match
    assert 'NOSUPERUSER' in match and 'NOBYPASSRLS' in match
    full=migrate.load()
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']<=65])  # chains cut before 0066
    assert [r.split()[2] for r in schema.application_roles()]==['cj_m1_runtime','cj_local_cleanup','cj_ops_console',
                                                                 'cj_signin_worker']


def test_hk_roles_create_workbench_ro_without_login(monkeypatch):
    # #3650 F1-3 (0080): Hong Kong creates cj_ops_metrics_ro and cj_ops_feedback_ro NOLOGIN until provisioned.
    from deploy.hk import demo_schema, schema
    roles=schema.application_roles()
    migrate=schema.migrate
    sources=[line for m in migrate.load()
             for line in (migrate.ROOT/m['file']).read_text().splitlines() if line.startswith('CREATE ROLE ')]
    assert [r.split()[2] for r in roles[6:8]]==['cj_ops_metrics_ro','cj_ops_feedback_ro']
    for role,src in zip(roles[6:8],sources[6:8],strict=True):
        assert ' NOLOGIN ' in role and ' LOGIN ' not in role
        assert 'NOSUPERUSER' in role and 'NOINHERIT' in role and 'NOBYPASSRLS' in role
        assert role==src.replace(' LOGIN ',' NOLOGIN ')
    assert roles[8].split()[2]=='cj_account_provisioner'
    assert ' NOLOGIN ' in roles[8] and ' LOGIN ' not in roles[8]
    assert 'NOSUPERUSER' in roles[8] and 'NOINHERIT' in roles[8] and 'NOBYPASSRLS' in roles[8]
    assert set(demo_schema.WORKBENCH_RO_ROLES)<=set(schema.HK_NOLOGIN_ROLES)
    assert set(demo_schema.WORKBENCH_RO_ROLES).isdisjoint(demo_schema.LOGIN_GATED_ROLES)
    full=migrate.load()
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']<=79])  # chains cut before 0080
    assert [r.split()[2] for r in schema.application_roles()]==['cj_m1_runtime','cj_local_cleanup','cj_ops_console',
                                                                 'cj_signin_worker','cj_signin_admin',
                                                                 'cj_signin_email_match']
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']<=80])  # chains cut before 0081
    assert [r.split()[2] for r in schema.application_roles()]==['cj_m1_runtime','cj_local_cleanup','cj_ops_console',
                                                                 'cj_signin_worker','cj_signin_admin',
                                                                 'cj_signin_email_match','cj_ops_metrics_ro',
                                                                 'cj_ops_feedback_ro']


def test_demo_schema_requires_account_provisioner_nologin():
    from deploy.hk import checkpoint, demo_schema, schema
    class Db:
        def __init__(self,login=False,members=0):self.login,self.members=login,members
        def execute(self,statement,*args):
            if 'pg_auth_members' in statement:rows=[(self.members,)]
            elif 'aclexplode' in statement:
                caller='cj_m1_runtime' if args and args[0] and 'provision_ledger' in args[0][0] else 'cj_signin_worker'
                rows=[('cj_account_provisioner',False,True,['search_path=pg_catalog, public, pg_temp'],[caller])]
            else:rows=[(self.login,)]
            return SimpleNamespace(fetchall=lambda:rows)
    demo_schema.require_account_provisioner(Db(False,0))
    with pytest.raises(ValueError,match='account provisioner role must stay NOLOGIN'):
        demo_schema.require_account_provisioner(Db(True,0))
    with pytest.raises(ValueError,match='account provisioner role must have no members'):
        demo_schema.require_account_provisioner(Db(False,1))
    assert schema.DEFINER_FUNCTIONS[81]==(
        ('public.cj_account_provision_dynamic(text,timestamptz)','cj_account_provisioner','cj_signin_worker'),
        ('public.cj_account_provision_ledger(text,text,bigint,bigint,integer,integer,integer,integer,integer,boolean)',
         'cj_account_provisioner','cj_m1_runtime'),
    )
    assert "'cj_account_provisioner'" in Path(checkpoint.__file__).read_text()
    source=Path(demo_schema.__file__).read_text()
    assert source.count('if target>=ACCOUNT_ROSTER_SCHEMA:require_account_provisioner(db)')==3


def test_demo_schema_keeps_workbench_ro_roles_nologin_unless_marked(tmp_path,monkeypatch):
    import re
    from deploy.hk import checkpoint, demo_schema
    class Db:
        def __init__(self,login):self.login,self.statements=login,[]
        def execute(self,statement,*args):
            self.statements.append(statement)
            if statement.startswith('ALTER ROLE'):self.login=False
            return SimpleNamespace(fetchall=lambda:[(self.login,)],fetchone=lambda:(1,))
    markers={}
    monkeypatch.setattr(demo_schema.checkpoint,'verified',lambda path:markers[Path(path).name])
    db=Db(True)
    demo_schema._workbench_ro_roles_nologin(db,80,applying=True,control=tmp_path,lineage='L1')
    assert db.statements[0]=='ALTER ROLE cj_ops_feedback_ro NOLOGIN'
    assert 'ALTER ROLE cj_ops_metrics_ro NOLOGIN' in db.statements and db.login is False
    with pytest.raises(ValueError,match='must stay NOLOGIN'):
        demo_schema._workbench_ro_roles_nologin(Db(True),80,applying=False,control=tmp_path,lineage='L1')
    for role in sorted(demo_schema.WORKBENCH_RO_ROLES):
        marker=demo_schema.role_login_marker(tmp_path,role)
        markers[marker.name]=dict(version=demo_schema.ROLE_LOGIN_VERSION,role=role,lineage='L1',
                                  opened_at='2026-12-26T00:00:00Z')
        marker.write_text('{}')
    demo_schema._workbench_ro_roles_nologin(Db(True),80,applying=False,control=tmp_path,lineage='L1')
    demo_schema.require_workbench_ro_roles(Db(True),tmp_path,'L1')
    with pytest.raises(ValueError,match='must stay NOLOGIN'):
        demo_schema.require_workbench_ro_roles(Db(True),tmp_path,'L2')
    # Clean-cluster restore check includes both 0080 roles.
    listed=re.search(r"rolname IN \(([^)]*)\)",Path(checkpoint.__file__).read_text()).group(1)
    assert {f"'{r}'" for r in demo_schema.WORKBENCH_RO_ROLES}<={x.strip() for x in listed.split(',')}


def test_demo_schema_keeps_signin_admin_nologin():
    from deploy.hk import demo_schema
    class Db:
        def __init__(self,login,match=False):self.login,self.match,self.statements=login,match,[]
        def execute(self,statement,*args):
            self.statements.append(statement)
            if statement.startswith('ALTER ROLE'):self.login=False
            if 'pg_auth_members' in statement:rows=[(0,)]
            elif 'aclexplode' in statement:rows=[('cj_signin_email_match',False,True,['search_path=pg_catalog, public, pg_temp'],
                                                  ['cj_signin_admin'])]
            else:rows=[(self.match if 'cj_signin_email_match' in statement else self.login,)]
            return SimpleNamespace(fetchall=lambda:rows)
    # The gated loop (_login_gated_roles_nologin) keeps cj_signin_admin NOLOGIN; the guard after it adds the 0066 checks.
    db=Db(True);demo_schema._gated_role_nologin(db,'cj_signin_admin',apply=True);demo_schema.require_signin_email_match(db)
    assert db.statements[0]=='ALTER ROLE cj_signin_admin NOLOGIN' and db.login is False
    assert any('aclexplode' in statement for statement in db.statements)
    with pytest.raises(ValueError,match='must stay NOLOGIN'):demo_schema._gated_role_nologin(Db(True),'cj_signin_admin',apply=False)
    with pytest.raises(ValueError,match='email match role must stay NOLOGIN'):demo_schema.require_signin_email_match(Db(False,True))
    source=Path(demo_schema.__file__).read_text()
    assert source.count("lineage=release['lineage'])\n            if target>=SIGNIN_ADMIN_SCHEMA:require_signin_email_match(db)\n")==3
    assert demo_schema.SIGNIN_ADMIN_SCHEMA==66 and demo_schema.LOGIN_GATED_ROLES['cj_signin_admin']==66
    assert 'cj_signin_email_match' not in demo_schema.LOGIN_GATED_ROLES  # never opened: NOLOGIN everywhere


def test_restore_resets_and_proves_the_email_match_function_owner(tmp_path,monkeypatch):
    # The image schema is a --no-owner dump: a restore would leave cj_signin_admin_find_email owned by the restoring
    # superuser (ADR-0011 section 2 forbids that). apply_data resets owner and ACL after post-data, in the same
    # psql --single-transaction, and require_definer_functions proves them.
    from deploy.hk import schema
    assert schema.definer_statements({65})==[]
    assert schema.definer_statements({65,66})==[
        'ALTER FUNCTION public.cj_signin_admin_find_email(text) OWNER TO cj_signin_email_match',
        'REVOKE ALL ON FUNCTION public.cj_signin_admin_find_email(text) FROM cj_signin_email_match']
    calls=[]
    monkeypatch.setattr(schema,'load',lambda root:None)
    monkeypatch.setattr(schema,'pg_environment',lambda target:{})
    monkeypatch.setattr(schema.subprocess,'run',lambda command,**kw:calls.append(command))
    schema.apply_data(dict(dbname='x'),tmp_path/'dump',tmp_path/'order',tmp_path)
    psql=calls[-1]
    assert psql[:3]==['psql','--no-psqlrc','--single-transaction']
    post=psql.index('--file='+str(tmp_path/'post-data.sql'))
    alter=psql.index('--command=ALTER FUNCTION public.cj_signin_admin_find_email(text) OWNER TO cj_signin_email_match')
    revoke=psql.index('--command=REVOKE ALL ON FUNCTION public.cj_signin_admin_find_email(text) FROM cj_signin_email_match')
    assert post<alter<revoke
    good=('cj_signin_email_match',False,True,['search_path=pg_catalog, public, pg_temp'],['cj_signin_admin'])
    class Db:
        def __init__(self,row):self.row=row
        def execute(self,statement,*args):return SimpleNamespace(fetchall=lambda:[self.row])
    schema.require_definer_functions(Db(good),{66})
    schema.require_definer_functions(Db(None),{65})  # before 0066 nothing is checked
    for bad in (('postgres',True,True,good[3],['postgres','cj_signin_admin']),  # a --no-owner restore
                (good[0],False,True,good[3],['cj_signin_email_match','cj_signin_admin']),
                (good[0],False,True,good[3],['PUBLIC','cj_signin_admin']),
                (good[0],False,True,None,good[4]),(good[0],False,False,good[3],good[4])):
        with pytest.raises(ValueError,match='definer_function_owner_required'):schema.require_definer_functions(Db(bad),{66})
    checkpoint_text=(Path(__file__).resolve().parents[1]/'hk/checkpoint.py').read_text()
    assert "schema.require_definer_functions(connection,set(latest['schema']))" in checkpoint_text


def test_demo_schema_keeps_signin_worker_nologin():
    from deploy.hk import demo_schema
    class Db:
        def __init__(self,login):self.login,self.statements=login,[]
        def execute(self,statement,*args):
            self.statements.append(statement)
            if statement.startswith('ALTER ROLE'):self.login=False
            return SimpleNamespace(fetchall=lambda:[(self.login,)])
    db=Db(True);demo_schema._signin_worker_nologin(db,apply=True)
    assert db.statements[0]=='ALTER ROLE cj_signin_worker NOLOGIN' and db.login is False
    with pytest.raises(ValueError,match='must stay NOLOGIN'):demo_schema._signin_worker_nologin(Db(True),apply=False)
    assert demo_schema.SIGNIN_SCHEMA==63


def test_gated_role_login_is_accepted_only_with_a_signed_marker_for_this_role_and_lineage(tmp_path,monkeypatch):
    """After JT's login step (runbook signin-hk-runbook-open, step 1) later upgrades accept LOGIN; nothing else does.
    The marker is per role (cj_signin_worker now; later login-gated roles such as cj_signin_admin reuse it)."""
    from deploy.hk import demo_schema
    class Db:
        def __init__(self,login):self.login,self.statements=login,[]
        def execute(self,statement,*args):
            self.statements.append(statement)
            if statement.startswith('ALTER ROLE'):self.login=False
            return SimpleNamespace(fetchall=lambda:[(self.login,)],fetchone=lambda:(1,))
    markers={}
    monkeypatch.setattr(demo_schema.checkpoint,'verified',lambda path:markers[Path(path).name])
    role='cj_signin_worker'
    marker=demo_schema.role_login_marker(tmp_path,role)
    assert marker.name=='role-login-cj_signin_worker.json' and demo_schema.LOGIN_GATED_ROLES[role]==63
    def write(**value):
        markers[marker.name]=dict(dict(version=demo_schema.ROLE_LOGIN_VERSION,role=role,lineage='L1',
                                       opened_at='2026-12-09T00:00:00Z'),**value);marker.write_text('{}')
    check=lambda db,**kw:demo_schema._signin_worker_nologin(db,control=tmp_path,lineage='L1',**kw)
    check(Db(False),apply=False)  # NOLOGIN is always fine
    with pytest.raises(ValueError,match='must stay NOLOGIN'):check(Db(True),apply=False)  # no marker
    write(lineage='L0')
    with pytest.raises(ValueError,match='must stay NOLOGIN'):check(Db(True),apply=False)  # another lineage
    write()
    check(Db(True),apply=False)
    check(Db(False),apply=False)  # rolled back to NOLOGIN: still fine
    with pytest.raises(ValueError,match='cj_signin_admin must stay NOLOGIN'):  # every gated role needs its own marker
        demo_schema.require_login_gated_roles(Db(True),tmp_path,'L1')
    admin=demo_schema.role_login_marker(tmp_path,'cj_signin_admin')
    markers[admin.name]=dict(version=demo_schema.ROLE_LOGIN_VERSION,role='cj_signin_admin',lineage='L1',
                             opened_at='2026-12-09T00:00:00Z');admin.write_text('{}')
    demo_schema.require_login_gated_roles(Db(True),tmp_path,'L1')  # the release-program check agrees
    with pytest.raises(ValueError,match='must stay NOLOGIN'):demo_schema.require_login_gated_roles(Db(True),tmp_path,'L2')
    db=Db(True);check(db,apply=True)  # applying 0063 forces NOLOGIN whatever the marker says
    assert db.statements[0]=='ALTER ROLE cj_signin_worker NOLOGIN' and db.login is False
    for bad in (dict(version='other'),dict(role='cj_signin_admin')):
        write(**bad)
        with pytest.raises(ValueError,match='signed role login marker'):check(Db(True),apply=False)
    with pytest.raises(ValueError,match='must stay NOLOGIN'):  # callers without the control directory stay strict
        demo_schema._signin_worker_nologin(Db(True),apply=False)
    with pytest.raises(ValueError,match='login-gated role'):
        demo_schema._gated_role_nologin(Db(True),'cj_m1_runtime',apply=False,control=tmp_path,lineage='L1')
    with pytest.raises(ValueError,match='login-gated role'):demo_schema.mark_role_login(tmp_path,'cj_m1_runtime')


def test_restore_and_release_program_follow_the_login_gated_roles():
    import re
    from deploy.hk import demo_schema,schema
    assert set(demo_schema.LOGIN_GATED_ROLES)<=set(schema.HK_NOLOGIN_ROLES)
    program=(Path(__file__).resolve().parents[2]/'deploy/release-tools/step-release-program.py').read_text()
    assert "demo_schema.require_login_gated_roles(db,Path('/control'),checkpoint.identity(db)[1])" in program
    assert re.search(r"cj_signin_worker'[^\n]*fetchall\(\)==\[\(False,\)\]",program) is None  # no fixed NOLOGIN


def test_upgrade_and_resume_check_every_login_gated_role_from_the_registry(monkeypatch):
    """#2549 review P2-2: the three upgrade/resume call sites loop over LOGIN_GATED_ROLES, so a new gated role
    (L3's 0066) needs only its registry entry; the creating migration forces NOLOGIN, later targets only check."""
    import re
    from deploy.hk import demo_schema,checkpoint
    registered=set(demo_schema.LOGIN_GATED_ROLES);seen=[]
    monkeypatch.setattr(demo_schema,'_gated_role_nologin',lambda db,role,**kw:seen.append((role,kw['apply'])))
    monkeypatch.setattr(demo_schema,'LOGIN_GATED_ROLES',{'cj_signin_worker':63,'cj_signin_admin':66})
    for target,applying,want in ((62,True,[]),(63,True,[('cj_signin_worker',True)]),
                                 (65,True,[('cj_signin_worker',False)]),
                                 (66,True,[('cj_signin_admin',True),('cj_signin_worker',False)]),
                                 (66,False,[('cj_signin_admin',False),('cj_signin_worker',False)])):
        seen.clear();demo_schema._login_gated_roles_nologin(None,target,applying=applying,control=None,lineage='L')
        assert seen==want,(target,applying)
    source=Path(demo_schema.__file__).read_text()
    assert source.count("_login_gated_roles_nologin(db,target,applying=True,control=control,lineage=release['lineage'])")==2
    assert source.count("_login_gated_roles_nologin(db,target,applying=False,control=control,lineage=release['lineage'])")==1
    assert re.search(r'\n\s+if target>=SIGNIN_SCHEMA:_signin_worker_nologin',source) is None
    # The restore precondition (fresh cluster without application roles) names every gated role too.
    listed=re.search(r"rolname IN \(([^)]*)\)",Path(checkpoint.__file__).read_text()).group(1)
    assert {f"'{r}'" for r in registered}<={x.strip() for x in listed.split(',')}


def test_formal_signin_worker_names_are_refused_in_api_env(tmp_path):
    """The API reads only the method list; every other formal sign-in or DirectMail name is worker-only (C8 review)."""
    assert configuration.FORMAL_SIGNIN_API=={'CJ_FORMAL_SIGNIN_METHODS'}
    worker_only=sorted((configuration.FORMAL_SIGNIN_WORKER|configuration.SIGNIN_ADMIN_WORKER)-configuration.FORMAL_SIGNIN_API)
    assert 'CJ_SIGNIN_WORKER_URI' in worker_only and 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET' in worker_only
    assert 'CJ_SIGNIN_ADMIN_URI' in worker_only
    base=''.join(name+'=fixture-only\n'for name in sorted(configuration.SECRET_FILES['api']['api']))
    path=tmp_path/'api.env'
    path.write_text(base+'CJ_FORMAL_SIGNIN_METHODS=email\n');path.chmod(0o600)
    with patch.dict(os.environ,{},clear=True):
        configuration.load_secret_environment('api',root=tmp_path)
        assert os.environ['CJ_FORMAL_SIGNIN_METHODS']=='email'
    for name in worker_only:
        path.write_text(base+name+'=fixture-only\n');path.chmod(0o600)
        with patch.dict(os.environ,{},clear=True),pytest.raises(ValueError,match='explicit_secret_environment_fields'):
            configuration.load_secret_environment('api',root=tmp_path)


def test_hk_roles_before_0058_keep_exactly_two(monkeypatch):
    # Chains cut before 0058 (hk_demo_local_check stops at 0050..0055) generate the two original roles.
    from deploy.hk import schema
    migrate=schema.migrate
    full=migrate.load()
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']<=55])
    roles=schema.application_roles()
    assert [r.split()[2] for r in roles]==['cj_m1_runtime','cj_local_cleanup']
    assert all(' LOGIN ' in r for r in roles)
    monkeypatch.setattr(migrate,'load',lambda:[m for m in full if m['version']!=11])  # a committed role missing
    with pytest.raises(ValueError,match='exact_committed_application_roles_required'):schema.application_roles()


def test_demo_schema_single_step_commands_after_59():
    from deploy.hk import demo_schema
    assert demo_schema.FIRST_SINGLE==60
    assert demo_schema.single_command(['--target','60'])==('target',60)
    assert demo_schema.single_command(['--resume-schema61'])==('resume-schema',61)
    assert demo_schema.single_command(['--check-rollback','60'])==('check-rollback',60)
    for arguments in (['--target','59'],['--target','060'],['--target','60','x'],['--resume-schema','60'],
                      ['--resume-schema59'],['--check-rollback','59'],['--check-rollback=60'],['--target=60'],[]):
        assert demo_schema.single_command(arguments) is None
    assert all(demo_schema._supported(t) for t in (49,55,59,60,61)) and not any(
        demo_schema._supported(t) for t in (48,56,57,58))
    assert demo_schema._previous(59)==list(range(1,56)) and demo_schema._previous(61)==list(range(1,61))
    with pytest.raises(ValueError):demo_schema.rollback_tables(59)


@pytest.mark.parametrize('down,expected',[
    ('DROP TABLE public.a;\nDROP FUNCTION f();\n',('a',)),
    ('-- refuse to drop retained rows\nDROP TABLE a;\nDROP TABLE public.b;\n',('a','b')),
    ('DROP\nTABLE a;\n',None),('DROP  TABLE a;\n',None),('drop table a;\n',None),
    ('ALTER TABLE x DROP COLUMN y; DROP TABLE a;\n',None),('DO $$ BEGIN DROP TABLE a; END $$;\n',None),
    ('DROP TABLE IF EXISTS a;\n',None),('DROP TABLE a, b;\n',None),('DROP TABLE a CASCADE;\n',None),
    ('DROP TABLE a;\nTRUNCATE b;\n',None),('DELETE FROM b;\n',None),('DROP SCHEMA s CASCADE;\n',None),
    ('DROP OWNED BY r;\n',None),('-- drop table a\nDROP TABLE a;\n',None)])
def test_single_step_rollback_tables_fail_closed_on_unrecognised_deletes(tmp_path,monkeypatch,down,expected):
    from deploy.hk import demo_schema
    import migrate
    path=tmp_path/'0060.down.sql';path.write_text(down)
    monkeypatch.setattr(migrate,'load',lambda:[dict(version=60,down=str(path))])
    if expected is None:
        with pytest.raises(ValueError,match='check by hand'):demo_schema.rollback_tables(60)
    else:
        assert demo_schema.rollback_tables(60)==expected
