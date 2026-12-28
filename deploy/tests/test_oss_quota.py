"""Signed local allowance + locked SDK over fake HTTP; no cloud or real keys."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from datetime import datetime,timezone
from contextlib import contextmanager

import alibabacloud_oss_v2 as oss
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from deploy.hk import checkpoint,oss_backup
from deploy.hk.oss_quota import Client,GIB
from deploy.hk import oss_quota
from test_hk_boundaries import activate,Objects
from test_oss_sdk_contract import Session,service

READ_AUTHORITY=oss_quota.read_authority


def allowance(root,monkeypatch,*,mode='paid_capped',requests=0,size=0,expires_at='2026-11-30T16:00:00+00:00',request_limit=300,hold=1000):
    activate(monkeypatch);key=Ed25519PrivateKey.generate();root.mkdir(mode=0o700)
    monkeypatch.setenv('CJ_BETA_RECOVERY_PRIVATE_B64',base64.b64encode(key.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())).decode())
    monkeypatch.setenv('CJ_BETA_RECOVERY_PUBLIC_B64',base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode())
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return datetime(2026,11,4,tzinfo=timezone.utc)
    monkeypatch.setattr(oss_quota,'datetime',Clock)
    policy=dict(version='g2c-beta-oss-authorization.1',mode=mode,source='synthetic offline fixture; not JT approval',request_limit=request_limit,byte_limit=2*GIB,
        hold_limit_fen=hold if mode=='paid_capped' else 0,expires_at=expires_at)
    # Substitute only this test's root-policy reader boundary; no real root
    # authority or cloud identity is created by an offline test.
    monkeypatch.setattr(oss_quota,'read_authority',lambda:policy)
    identity=hashlib.sha256(checkpoint.canonical(policy)).hexdigest();history=root/'intents';history.mkdir(mode=0o700)
    requests=max(requests,(size+67108863)//67108864);remaining=size;tip='0'*64
    for i in range(1,requests+1):
        chunk=min(remaining,67108864);remaining-=chunk
        value=dict(version='g2c-beta-oss-intent.1',authorization_sha256=identity,sequence=i,previous=tip,
            kind='get' if chunk else 'head',object_sha256='a'*64,bytes=chunk)
        path=history/f'{i:06d}.json';path.write_text(json.dumps(checkpoint.envelope(value)));path.chmod(0o400)
        tip=hashlib.sha256(checkpoint.canonical(value)).hexdigest()
    checkpoint.atomic(root/'usage.json',dict(version='g2c-beta-oss-usage.1',authorization_sha256=identity,requests=requests,reserved_bytes=size,tip=tip))
    return policy


def test_actual_sdk_counts_every_request_before_send_and_readonly_get_is_free_of_new_dispatch(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    source=tmp_path/'database.dump';source.write_bytes(b'synthetic quota checkpoint');sha=hashlib.sha256(source.read_bytes()).hexdigest()
    key='backups/20261104T000000Z-'+sha+'/database.dump'
    assert oss_backup.upload_file(client,source,key,tmp_path/'put.json')=='HEAD_CONFIRMED'
    assert oss_backup.download_file(client,key,tmp_path/'download.dump',sha,limit=1024)=='GET_VERIFIED'
    state=checkpoint.verified(root/'usage.json');assert state['requests']==len(session.calls)==7
    assert state['reserved_bytes']==2*source.stat().st_size
    assert oss_backup.download_file(client,key,tmp_path/'download.dump',sha,limit=1024)=='READ_ONLY_ORIGINAL'
    assert checkpoint.verified(root/'usage.json')==state and len(session.calls)==7


def test_missing_or_lost_counter_and_wrong_bucket_cannot_dispatch(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    key='backups/20261104T000000Z-'+'a'*64+'/database.dump'
    with pytest.raises(ValueError):client.head_object(oss.HeadObjectRequest(bucket='other-bucket',key=key))
    (root/'usage.json').unlink()  # this test's disposable lost-counter fault
    for _ in range(2):
        with pytest.raises(FileNotFoundError):client.head_object(oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key=key))
    assert session.calls==[] and not (root/'usage.json').exists()


def test_quota_cannot_follow_a_replaced_record_symlink(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    original=root/'usage.json';saved=root/'original-usage.json';original.rename(saved);original.symlink_to(saved)
    with pytest.raises(ValueError,match='private_original'):
        client.head_object(oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump'))
    assert session.calls==[] and checkpoint.verified(saved)['requests']==0


def test_last_request_is_exclusive_and_unknown_calls_are_not_refunded(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch,requests=299);session=Session();client=Client(service(session),root=root)
    request=oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump')
    def send(_):
        try:client.head_object(request)
        except ValueError:return 'QUOTA_HOLD'
        except oss.exceptions.OperationError:return 'ONE_ORIGINAL_HTTP_404'
        raise AssertionError('synthetic empty object unexpectedly found')
    with ThreadPoolExecutor(max_workers=2) as workers:results=list(workers.map(send,range(2)))
    assert sorted(results)==['ONE_ORIGINAL_HTTP_404','QUOTA_HOLD']
    assert len(session.calls)==1 and checkpoint.verified(root/'usage.json')['requests']==300


def test_byte_cap_stops_get_and_lost_put_only_reconciles_original_head(tmp_path,monkeypatch):
    root=tmp_path/'full';allowance(root,monkeypatch,size=2*GIB);session=Session();client=Client(service(session),root=root)
    key='backups/20261104T000000Z-'+'a'*64+'/database.dump'
    with pytest.raises(ValueError,match='exhausted'):client.get_object(oss.GetObjectRequest(bucket=oss_backup.BUCKET,key=key))
    assert session.calls==[]
    root=tmp_path/'unknown';allowance(root,monkeypatch);objects=Objects(lose_ack=True);client=Client(objects,root=root)
    source=tmp_path/'original.dump';source.write_bytes(b'synthetic original PUT')
    with pytest.raises(TimeoutError):oss_backup.upload_file(client,source,key,tmp_path/'original.json')
    assert checkpoint.verified(root/'usage.json')['requests']==2
    assert oss_backup.upload_file(client,source,key,tmp_path/'original.json')=='HEAD_CONFIRMED'
    assert objects.puts==1 and checkpoint.verified(root/'usage.json')['requests']==4


def test_valid_old_usage_snapshot_cannot_roll_back_consumed_last_request(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch,requests=299);session=Session();client=Client(service(session),root=root)
    request=oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump')
    old=(root/'usage.json').read_bytes()
    with pytest.raises(oss.exceptions.OperationError):client.head_object(request)
    (root/'usage.json').write_bytes(old)
    with pytest.raises(ValueError,match='HOLD_original_OSS_intents_differ'):client.head_object(request)
    assert len(session.calls)==1 and (root/'intents/000300.json').exists()


def test_expiry_after_waiting_or_after_consumption_never_reaches_sdk(tmp_path,monkeypatch):
    request=oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump')
    root=tmp_path/'waiting';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    lock=checkpoint.lock
    @contextmanager
    def expired_lock(path):
        with lock(path):
            monkeypatch.setenv('CJ_TRIAL_VALID_UNTIL','2026-11-03T00:00:00+00:00');yield
    with monkeypatch.context() as patch:
        patch.setattr(checkpoint,'lock',expired_lock)
        with pytest.raises(ValueError):client.head_object(request)
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==0
    root=tmp_path/'consumed';allowance(root,monkeypatch);client=Client(service(session),root=root);atomic=checkpoint.atomic
    def expires_after_write(path,value,**kwargs):
        atomic(path,value,**kwargs)
        if path.name=='usage.json':monkeypatch.setenv('CJ_TRIAL_VALID_UNTIL','2026-11-03T00:00:00+00:00')
    monkeypatch.setattr(checkpoint,'atomic',expires_after_write)
    with pytest.raises(ValueError):client.head_object(request)
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==1
    assert (root/'intents/000001.json').exists()


def test_runtime_recovery_signature_cannot_replace_root_policy_reader(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    checkpoint.atomic(root/'authorization.json',dict(mode='free_confirmed',source='not JT approval'))
    original=checkpoint.verified(root/'usage.json')['authorization_sha256']
    with pytest.raises(oss.exceptions.OperationError):client.head_object(oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump'))
    assert checkpoint.verified(root/'usage.json')['authorization_sha256']==original


def test_recovery_signed_document_is_not_platform_root_authority(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch)
    runtime_file=root/'runtime-signed-policy.json'
    checkpoint.atomic(runtime_file,dict(mode='free_confirmed',source='not JT approval'))
    monkeypatch.setattr(oss_quota,'AUTHORITY',runtime_file)
    # Restore the actual filesystem reader at this boundary; runtime owns neither
    # a UID0/0644 authority file nor a root read-only authority mount.
    monkeypatch.setattr(oss_quota,'read_authority',READ_AUTHORITY)
    with pytest.raises(ValueError):oss_quota.policy()


RENEWED='2026-12-31T16:00:00+00:00'
EXTENDED='2027-01-31T16:00:00+00:00'
EXTENDED_MAY='2027-04-30T16:00:00+00:00'
HEAD=oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/database.dump')


def renew(monkeypatch,policy,**changes):
    renewed={**policy,'expires_at':RENEWED,**changes};monkeypatch.setattr(oss_quota,'read_authority',lambda:renewed)
    return hashlib.sha256(checkpoint.canonical(renewed)).hexdigest()


def clock(monkeypatch,when):
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return when
    monkeypatch.setattr(oss_quota,'datetime',Clock)


def test_approved_expiries_come_from_the_reviewed_deadline_config():
    assert oss_quota.APPROVED_EXPIRIES==('2026-11-30T16:00:00+00:00',RENEWED,EXTENDED,EXTENDED_MAY)
    assert oss_quota.TERMS==(('2026-11-30T16:00:00+00:00',300,1000),(RENEWED,300,1000),(RENEWED,600,1300),(EXTENDED,600,1300),(EXTENDED_MAY,600,1300))


def test_600_request_term_keeps_the_original_counter_and_stops_at_600(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=599,expires_at=RENEWED)
    original=checkpoint.verified(root/'usage.json')['authorization_sha256']
    raised=renew(monkeypatch,policy,request_limit=600,hold_limit_fen=1300);clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    session=Session();client=Client(service(session),root=root)
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    state=checkpoint.verified(root/'usage.json')
    assert state['requests']==600 and state['authorization_sha256']==raised!=original
    with pytest.raises(ValueError,match='OSS_allowance_exhausted'):client.head_object(HEAD)
    assert len(session.calls)==1


def test_hold_cap_of_13_yuan_still_binds_before_600_requests(tmp_path,monkeypatch):
    # 2 fen per request plus 2 yuan per GiB: with 2 GiB reserved the CNY13 cap binds at 450 requests.
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=449,size=2*GIB,expires_at=RENEWED)
    renew(monkeypatch,policy,request_limit=600,hold_limit_fen=1300);session=Session();client=Client(service(session),root=root)
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    with pytest.raises(ValueError,match='OSS_allowance_exhausted'):client.head_object(HEAD)
    assert len(session.calls)==1


@pytest.mark.parametrize('changes',[dict(request_limit=600),dict(request_limit=600,hold_limit_fen=1000),
    dict(request_limit=601,hold_limit_fen=1300),dict(request_limit=600,hold_limit_fen=1400)])
def test_unapproved_limits_are_not_an_allowance(tmp_path,monkeypatch,changes):
    root=tmp_path/'control';policy=allowance(root,monkeypatch)
    renew(monkeypatch,policy,**changes)
    with pytest.raises(ValueError,match='explicit_JT_OSS_allowance_required'):oss_quota.policy()


def test_terms_may_only_grow(tmp_path):
    import json as _json
    base=_json.loads(oss_quota.TERMS_PATH.read_text())
    for mutate in (lambda d:d['terms'].reverse(),lambda d:d['terms'][-1].update(request_limit=200),
                   lambda d:d['terms'][-1].update(expires_at='2027-02-28T16:00:00+00:00'),lambda d:d['terms'].clear()):
        data=_json.loads(_json.dumps(base));mutate(data);path=tmp_path/'terms.json';path.write_text(_json.dumps(data))
        with pytest.raises(ValueError):oss_quota.load_terms(path)


def test_renewal_changing_only_expiry_keeps_the_original_counter(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5,size=1000)
    original=checkpoint.verified(root/'usage.json')['authorization_sha256']
    renewed=renew(monkeypatch,policy);clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    session=Session();client=Client(service(session),root=root)
    for expected in (6,7):
        with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
        state=checkpoint.verified(root/'usage.json')
        assert state['requests']==expected and state['reserved_bytes']==1000 and state['authorization_sha256']==renewed!=original
    assert checkpoint.verified(root/'intents/000005.json')['authorization_sha256']==original
    assert checkpoint.verified(root/'intents/000007.json')['authorization_sha256']==renewed and len(session.calls)==2


def test_renewal_does_not_reopen_an_exhausted_allowance(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=300)
    renew(monkeypatch,policy);session=Session();client=Client(service(session),root=root)
    with pytest.raises(ValueError,match='OSS_allowance_exhausted'):client.head_object(HEAD)
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==300


@pytest.mark.parametrize('changes',[dict(source='a different approval text'),dict(mode='free_confirmed',hold_limit_fen=0)])
def test_renewal_that_changes_anything_but_expiry_holds(tmp_path,monkeypatch,changes):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5)
    renew(monkeypatch,policy,**changes);session=Session();client=Client(service(session),root=root)
    with pytest.raises(ValueError,match='original_OSS_usage_required'):client.head_object(HEAD)
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==5


def test_unapproved_expiry_is_not_an_allowance(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch)
    renew(monkeypatch,policy,expires_at='2027-01-31T16:00:00+00:00')
    with pytest.raises(ValueError,match='explicit_JT_OSS_allowance_required'):oss_quota.policy()


def test_reverting_to_the_older_authority_after_renewed_use_holds(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5)
    renew(monkeypatch,policy);session=Session();client=Client(service(session),root=root)
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    monkeypatch.setattr(oss_quota,'read_authority',lambda:policy)
    with pytest.raises(ValueError,match='original_OSS_usage_required'):client.head_object(HEAD)
    assert len(session.calls)==1 and checkpoint.verified(root/'usage.json')['requests']==6


def test_old_expiry_still_closes_at_its_own_end_until_root_renews(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5)
    clock(monkeypatch,datetime(2026,11,30,16,tzinfo=timezone.utc))
    with pytest.raises(ValueError,match='OSS_allowance_expired'):oss_quota.policy()
    renew(monkeypatch,policy);assert oss_quota.policy()[0]['expires_at']==RENEWED
    clock(monkeypatch,datetime(2026,12,31,16,tzinfo=timezone.utc))
    with pytest.raises(ValueError,match='OSS_allowance_expired'):oss_quota.policy()


def test_extended_term_keeps_the_same_limits_and_closes_at_its_own_end(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5)
    renew(monkeypatch,policy,expires_at=EXTENDED,request_limit=600,hold_limit_fen=1300)
    clock(monkeypatch,datetime(2027,1,31,15,59,59,tzinfo=timezone.utc))
    assert oss_quota.policy()[0]['expires_at']==EXTENDED
    clock(monkeypatch,datetime(2027,1,31,16,tzinfo=timezone.utc))
    with pytest.raises(ValueError,match='OSS_allowance_expired'):oss_quota.policy()
    renew(monkeypatch,policy,expires_at=EXTENDED_MAY,request_limit=600,hold_limit_fen=1300)
    clock(monkeypatch,datetime(2027,4,30,15,59,59,tzinfo=timezone.utc))
    assert oss_quota.policy()[0]['expires_at']==EXTENDED_MAY
    clock(monkeypatch,datetime(2027,4,30,16,tzinfo=timezone.utc))
    with pytest.raises(ValueError,match='OSS_allowance_expired'):oss_quota.policy()


@pytest.mark.parametrize('changes',[dict(request_limit=600.0,hold_limit_fen=1300),dict(request_limit=600,hold_limit_fen=1300.0),
    dict(request_limit=600,hold_limit_fen=True),dict(byte_limit=float(2*GIB),request_limit=600,hold_limit_fen=1300)])
def test_limits_must_be_exact_integers(tmp_path,monkeypatch,changes):
    root=tmp_path/'control';policy=allowance(root,monkeypatch)
    renew(monkeypatch,policy,**changes)
    with pytest.raises(ValueError,match='explicit_JT_OSS_allowance_required'):oss_quota.policy()


def test_reverting_from_600_to_300_after_use_holds(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,requests=5,expires_at=RENEWED)
    renew(monkeypatch,policy,request_limit=600,hold_limit_fen=1300);clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    session=Session();client=Client(service(session),root=root)
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    monkeypatch.setattr(oss_quota,'read_authority',lambda:policy)
    with pytest.raises(ValueError,match='original_OSS_usage_required'):client.head_object(HEAD)
    assert len(session.calls)==1 and checkpoint.verified(root/'usage.json')['requests']==6


def test_free_mode_600_term_and_multi_step_renewal_keep_counting(tmp_path,monkeypatch):
    root=tmp_path/'control';policy=allowance(root,monkeypatch,mode='free_confirmed',requests=3)
    session=Session();client=Client(service(session),root=root)
    clock(monkeypatch,datetime(2026,11,20,tzinfo=timezone.utc))
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    step=renew(monkeypatch,policy)
    clock(monkeypatch,datetime(2026,12,10,tzinfo=timezone.utc))
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    final=renew(monkeypatch,policy,request_limit=600)
    with pytest.raises(oss.exceptions.OperationError):client.head_object(HEAD)
    state=checkpoint.verified(root/'usage.json')
    assert state['requests']==6 and state['authorization_sha256']==final!=step and len(session.calls)==3


# #659: GetBucketVersioning is counted in the same signed ledger as a bucket-level kind.
def test_bucket_versioning_is_one_counted_bucket_level_request_and_object_requests_continue(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch,requests=2);session=Session();client=Client(service(session),root=root)
    result=client.get_bucket_versioning(oss.GetBucketVersioningRequest(bucket=oss_backup.BUCKET))
    assert result.version_status=='Enabled' and session.calls==['GET']
    state=checkpoint.verified(root/'usage.json');assert state['requests']==3 and state['reserved_bytes']==0
    intent=checkpoint.verified(root/'intents/000003.json')
    assert intent['kind']=='versioning' and intent['bytes']==0 and intent['sequence']==3
    assert intent['object_sha256']==hashlib.sha256(checkpoint.canonical(dict(bucket=oss_backup.BUCKET))).hexdigest()
    # The ledger with a bucket-level record still validates for the next object request.
    with pytest.raises(oss.exceptions.OperationError):
        client.head_object(oss.HeadObjectRequest(bucket=oss_backup.BUCKET,key='backups/20261104T000000Z-'+'a'*64+'/manifest.json'))
    assert session.calls==['GET','HEAD'] and checkpoint.verified(root/'usage.json')['requests']==4


def test_bucket_versioning_refuses_other_bucket_object_key_bytes_and_exhausted_allowance(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch);session=Session();client=Client(service(session),root=root)
    with pytest.raises(ValueError,match='fixed_backup_bucket'):client.get_bucket_versioning(oss.GetBucketVersioningRequest(bucket='other-bucket'))
    class WithKey:bucket=oss_backup.BUCKET;key='backups/20261104T000000Z-'+'a'*64+'/manifest.json'
    with pytest.raises(ValueError,match='bucket_level_request_has_no_object'):client.reserve(WithKey(),'versioning')
    with pytest.raises(ValueError,match='bounded_original_object'):
        client.reserve(oss.GetBucketVersioningRequest(bucket=oss_backup.BUCKET),'versioning',byte_count=1)
    with pytest.raises(ValueError,match='known_OSS_request_kind'):
        client.reserve(oss.GetBucketVersioningRequest(bucket=oss_backup.BUCKET),'list')
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==0
    root=tmp_path/'full';allowance(root,monkeypatch,requests=300);client=Client(service(session),root=root)
    with pytest.raises(ValueError,match='exhausted'):client.get_bucket_versioning(oss.GetBucketVersioningRequest(bucket=oss_backup.BUCKET))
    assert session.calls==[] and checkpoint.verified(root/'usage.json')['requests']==300


def test_a_ledger_record_of_an_unknown_kind_holds_every_request(tmp_path,monkeypatch):
    root=tmp_path/'control';allowance(root,monkeypatch,requests=1);session=Session();client=Client(service(session),root=root)
    path=root/'intents/000001.json';value=checkpoint.verified(path);value['kind']='list'
    path.chmod(0o600);path.write_text(json.dumps(checkpoint.envelope(value)));path.chmod(0o400)
    tip=hashlib.sha256(checkpoint.canonical(value)).hexdigest();state=checkpoint.verified(root/'usage.json');state['tip']=tip
    checkpoint.atomic(root/'usage.json',state)
    with pytest.raises(ValueError,match='HOLD_original_OSS_intent_invalid'):
        client.get_bucket_versioning(oss.GetBucketVersioningRequest(bucket=oss_backup.BUCKET))
    assert session.calls==[]


def test_codex_t02_recovery_headroom_status_is_readonly_and_alerts_before_exhaustion(tmp_path,monkeypatch):
    """Codex T02 + P0-2: read-only dual-package recovery headroom check (12 req + >=130 MiB margin) never mutates counters."""
    root=tmp_path/'ok';allowance(root,monkeypatch,requests=100,size=500*1024*1024,request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    before=(root/'usage.json').read_bytes()
    st_ok=oss_quota.recovery_headroom_status(root)
    assert st_ok['recovery_headroom_ok'] is True and st_ok['reasons']==()
    assert (root/'usage.json').read_bytes()==before  # strictly read-only, never resets/mutates counters!

    # 1. Request margin breached (589/600 -> only 11 left < 12 reserved)
    root_req=tmp_path/'low_req';allowance(root_req,monkeypatch,requests=589,size=0,request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    st_req=oss_quota.recovery_headroom_status(root_req)
    assert st_req['recovery_headroom_ok'] is False and 'requests' in st_req['reasons']

    # 2. Byte margin breached (2 GiB - 100 MiB used -> only 100 MiB left < 130 MiB reserved)
    root_bytes=tmp_path/'low_bytes'
    allowance(root_bytes,monkeypatch,requests=100,size=2*GIB-100*1024*1024,request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    st_bytes=oss_quota.recovery_headroom_status(root_bytes)
    assert st_bytes['recovery_headroom_ok'] is False and 'bytes' in st_bytes['reasons']

    # 3. Paid hold_fen margin breached before request_limit/byte_limit (445 req + 1.85 GiB -> projected > 1300 fen)
    root_hold=tmp_path/'low_hold'
    allowance(root_hold,monkeypatch,requests=445,size=int(1.85*GIB),request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    st_hold=oss_quota.recovery_headroom_status(root_hold)
    assert st_hold['recovery_headroom_ok'] is False and 'hold_fen' in st_hold['reasons']


def test_p0_02_dual_package_download_succeeds_at_130mib_headroom_and_scales_for_large_dumps(tmp_path,monkeypatch):
    """P0-2: when recovery_headroom_status is green with 130 MiB free (even < 512 MiB DUMP_OBJECT_LIMIT),
    downloading 2 full packages (2 dumps + 2 manifests) uses HEAD-verified byte reservation and succeeds cleanly."""
    # Seed 2 backup packages (4 objects) into fake OSS session first.
    seed_root=tmp_path/'seed';allowance(seed_root,monkeypatch,request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    session=Session();seed_client=Client(service(session),root=seed_root)
    files=[]
    for idx in (1,2):
        dump_src=tmp_path/f'pkg{idx}.dump';dump_bytes=(f'dump-{idx}-'.encode()*16384)
        dump_src.write_bytes(dump_bytes);dump_sha=hashlib.sha256(dump_bytes).hexdigest()
        dump_key=f'backups/20261215T00000{idx}Z-{dump_sha}/database.dump'
        assert oss_backup.upload_file(seed_client,dump_src,dump_key,tmp_path/f'put-d{idx}.json')=='HEAD_CONFIRMED'
        man_src=tmp_path/f'pkg{idx}.json';man_bytes=json.dumps({'pkg':idx}).encode()
        man_src.write_bytes(man_bytes);man_sha=hashlib.sha256(man_bytes).hexdigest()
        man_key=f'backups/20261215T00000{idx}Z-{dump_sha}/manifest.json'
        assert oss_backup.upload_file(seed_client,man_src,man_key,tmp_path/f'put-m{idx}.json')=='HEAD_CONFIRMED'
        files.extend([(dump_key,dump_sha,len(dump_bytes)),(man_key,man_sha,len(man_bytes))])

    # Now create recovery quota state with ONLY 130 MiB free (far below 512 MiB DUMP_OBJECT_LIMIT!)
    # and 100 requests used (within hold_limit_fen=1300).
    rec_root=tmp_path/'recover'
    allowance(rec_root,monkeypatch,requests=100,size=2*GIB-oss_quota.DUAL_RECOVERY_RESERVED_BYTES,
              request_limit=600,hold=1300,expires_at=RENEWED)
    renew(monkeypatch,oss_quota.read_authority(),request_limit=600,hold_limit_fen=1300)
    clock(monkeypatch,datetime(2026,12,15,tzinfo=timezone.utc))
    status=oss_quota.recovery_headroom_status(rec_root)
    assert status['recovery_headroom_ok'] is True
    # Larger actual dump (200 MiB) scales required bytes to 2 * (200 + 1) MiB -> alerts properly!
    large_status=oss_quota.recovery_headroom_status(rec_root,expected_dump_bytes=200*1024*1024)
    assert large_status['recovery_headroom_ok'] is False and 'bytes' in large_status['reasons']

    rec_client=Client(service(session),root=rec_root)
    calls_before=len(session.calls)
    for idx,(key,sha,_) in enumerate(files):
        dest=tmp_path/f'restored-{idx}.bin'
        assert oss_backup.download_file(rec_client,key,dest,sha,limit=oss_backup.object_limit(key))=='GET_VERIFIED'
    after=checkpoint.verified(rec_root/'usage.json')
    # Exactly 12 requests (4 files * [ACL + HEAD + GET]) and exact actual bytes reserved!
    assert after['requests']==100+oss_quota.DUAL_RECOVERY_RESERVED_REQUESTS==112
    assert len(session.calls)-calls_before==oss_quota.DUAL_RECOVERY_RESERVED_REQUESTS==12
    assert after['reserved_bytes']==(2*GIB-oss_quota.DUAL_RECOVERY_RESERVED_BYTES)+sum(sz for _,_,sz in files)


def test_sre06_dump_limit_lifted_above_64mib_and_bounded_stale_intent_recovery(tmp_path,monkeypatch):
    """#A05 SRE-06: >64 MiB dump object limit accepted up to 512 MiB; stale INTENT (>300s) recovers up to MAX_UPLOAD_ATTEMPTS."""
    activate(monkeypatch)
    key='backups/20261104T000000Z-'+'b'*64+'/database.dump'
    assert oss_backup.object_limit(key)==512*1024*1024
    # Simulate a crashed PUT that left INTENT journal with NO object on OSS
    source=tmp_path/'database.dump';source.write_bytes(b'stale intent dump')
    journal=tmp_path/'intent.json'
    objects=Objects()
    class FailOnceObjects(Objects):
        def __init__(self):
            super().__init__()
            self.fail_first=True
        def put_object(self,request):
            if self.fail_first:
                self.fail_first=False
                raise OSError('network_cut_before_oss')
            return super().put_object(request)
    flaky=FailOnceObjects()
    with pytest.raises(OSError,match='network_cut_before_oss'):
        oss_backup.upload_file(flaky,source,key,journal,now=1000.0)
    assert json.loads(journal.read_bytes())['state']=='INTENT'
    # Fresh retry (<300s) MUST still refuse (concurrent contention safety preserved!)
    with pytest.raises(ValueError,match='original_upload_unknown_no_resend'):
        oss_backup.upload_file(flaky,source,key,journal,now=1050.0)
    # Stale INTENT (>=300s) recovers cleanly via bounded retry!
    assert oss_backup.upload_file(flaky,source,key,journal,now=1305.0)=='HEAD_CONFIRMED'
    assert flaky.puts==1 and json.loads(journal.read_bytes())['state']=='RECEIVED'
    # Deleted object after RECEIVED still refuses (zero silent overwrite!)
    flaky.objects.clear()
    with pytest.raises(ValueError,match='original_upload_unknown_no_resend'):
        oss_backup.upload_file(flaky,source,key,journal,now=2000.0)
