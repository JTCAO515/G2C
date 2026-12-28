"""Fixed private Hong Kong bucket, one original PUT, HEAD reconciliation only."""
import json
import os
from pathlib import Path
import re
import time

import alibabacloud_oss_v2 as oss

from .configuration import authorization
from deploy.recovery import checksum,sync_directory

BUCKET='g2c-beta-backup'
# #A05 SRE-06: lift 64 MiB hard dead wall to 512 MiB and bound stale INTENT recovery.
DUMP_OBJECT_LIMIT=512*1024*1024
MANIFEST_OBJECT_LIMIT=1024*1024
STALE_INTENT_SECONDS=300.0
MAX_UPLOAD_ATTEMPTS=3


def client():
    authorization()
    from .oss_quota import Client,require_persistent_control
    require_persistent_control()
    return Client(oss.Client(oss.Config(region='cn-hongkong',endpoint='https://oss-cn-hongkong-internal.aliyuncs.com',
        signature_version='v4',credentials_provider=oss.credentials.EnvironmentVariableCredentialsProvider(),
        retry_max_attempts=1,connect_timeout=10,readwrite_timeout=30,enabled_redirect=False)))


def object_limit(key):
    if not re.fullmatch(r'backups/[0-9]{8}T[0-9]{6}Z-[0-9a-f]{64}/(database.dump|manifest.json)',key):
        raise ValueError('fixed_backup_prefix_and_file_required')
    return DUMP_OBJECT_LIMIT if key.endswith('/database.dump') else MANIFEST_OBJECT_LIMIT


def save(path,value):
    temporary=path.with_suffix('.tmp')
    with temporary.open('x') as output:
        json.dump(value,output);output.flush()
        import os
        os.fsync(output.fileno())
    temporary.replace(path);sync_directory(path.parent)


def _original_upload(journal,expected):
    previous=json.loads(journal.read_bytes()) if journal.exists() else None
    if previous is not None and previous.get('object')!=expected:raise ValueError('original_upload_binding_changed')
    return previous


def upload_file(client,path,key,journal,*,now=None):
    from .checkpoint import lock
    authorization();path=Path(path);journal=Path(journal)
    limit=object_limit(key)
    if path.stat().st_size>limit:raise ValueError('recoverable_backup_size_limit_required')
    expected=dict(bucket=BUCKET,key=key,size=path.stat().st_size,sha256=checksum(path))
    with lock(journal.parent):previous=_original_upload(journal,expected)
    try:head=client.head_object(oss.HeadObjectRequest(bucket=BUCKET,key=key))
    except oss.exceptions.OperationError as error:
        detail=error.unwrap()
        if not isinstance(detail,oss.exceptions.ServiceError) or not (detail.code=='NoSuchKey' or detail.status_code==404 and detail.code=='BadErrorResponse'):raise
        head=None
    if head is not None:
        if previous is None:raise ValueError('unregistered_existing_backup_object_refused')
        if head.content_length!=expected['size'] or (head.metadata or {}).get('sha256')!=expected['sha256'] or head.server_side_encryption!='AES256':
            raise ValueError('original_backup_object_differs')
        authorization()
        if client.get_object_acl(oss.GetObjectAclRequest(bucket=BUCKET,key=key)).acl!='private':
            raise ValueError('original_backup_object_not_private')
        with lock(journal.parent):
            if _original_upload(journal,expected) is None:raise ValueError('original_upload_journal_missing')
            save(journal,dict(object=expected,state='RECEIVED'))
        return 'HEAD_CONFIRMED'
    now_ts=time.time() if now is None else float(now)
    with lock(journal.parent):
        current=_original_upload(journal,expected)
        if previous is None and current is None:
            attempt=1
        elif (
            current is not None
            and previous is not None
            and current.get('state')=='INTENT'
            and previous.get('state')=='INTENT'
            and isinstance(current.get('intent_at'),(int,float))
            and not isinstance(current.get('intent_at'),bool)
            and now_ts-float(current['intent_at'])>=STALE_INTENT_SECONDS
            and type(current.get('attempt',1)) is int
            and 1<=current.get('attempt',1)<MAX_UPLOAD_ATTEMPTS
        ):
            # #A05 SRE-06: bounded stale-INTENT recovery after STALE_INTENT_SECONDS (HEAD confirmed
            # object does not exist on OSS and PUT keeps forbid_overwrite=True); fresh concurrent
            # INTENT and deleted-after-RECEIVED still fail closed with original_upload_unknown_no_resend.
            attempt=current.get('attempt',1)+1
        else:
            raise ValueError('original_upload_unknown_no_resend')
        save(journal,dict(object=expected,state='INTENT',intent_at=now_ts,attempt=attempt))
    authorization()
    with path.open('rb') as body:
        client.put_object(oss.PutObjectRequest(bucket=BUCKET,key=key,body=body,content_length=expected['size'],
            metadata={'sha256':expected['sha256']},server_side_encryption='AES256',acl='private',forbid_overwrite=True))
    # Verify actual object metadata after the original write; no automatic PUT retry.
    return upload_file(client,path,key,journal,now=now)


def upload_package(package,journal_root):
    from datetime import datetime,timezone
    from .checkpoint import verified
    package=Path(package);root=Path(journal_root);root.mkdir(mode=0o700,parents=True,exist_ok=True)
    manifest=verified(package/'manifest.json')
    if manifest['version']!='g2c-beta-data-checkpoint.1' or manifest['dump_sha256']!=checksum(package/'database.dump'):
        raise ValueError('verified_application_checkpoint_required')
    prefix='backups/'+datetime.fromtimestamp(manifest['at'],timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+manifest['dump_sha256']
    service=client()
    return {name:upload_file(service,package/name,prefix+'/'+name,root/(manifest['dump_sha256']+'-'+name+'.json'))
        for name in ('database.dump','manifest.json')}


def download_file(client,key,path,expected_sha256,*,limit,expected_size=None):
    authorization();path=Path(path);journal=path.with_suffix(path.suffix+'.get.json')
    maximum=object_limit(key)
    if not re.fullmatch('[0-9a-f]{64}',expected_sha256) or type(limit) is not int or not 1<=limit<=maximum:
        raise ValueError('explicit_original_backup_object_required')
    if expected_size is not None and (type(expected_size) is not int or not 0<=expected_size<=limit):
        raise ValueError('explicit_original_backup_object_required')
    original=dict(bucket=BUCKET,key=key,sha256=expected_sha256)
    if journal.exists() and json.loads(journal.read_bytes()).get('object')!=original:raise ValueError('original_download_binding_changed')
    if path.exists():
        if path.stat().st_size>limit or checksum(path)!=expected_sha256:raise ValueError('partial_original_download_unknown_no_resend')
        save(journal,dict(object=original,state='RECEIVED'));return 'READ_ONLY_ORIGINAL'
    if journal.exists():raise ValueError('original_download_unknown_no_resend')
    save(journal,dict(object=original,state='INTENT'))
    authorization()
    if client.get_object_acl(oss.GetObjectAclRequest(bucket=BUCKET,key=key)).acl!='private':
        raise ValueError('original_backup_object_not_private')
    bounded_bytes=expected_size
    if bounded_bytes is None and (hasattr(client,'reserve') or hasattr(client,'head_object')):
        # P0-2: verify exact content_length via HEAD (0 egress bytes) before GET so quota reserves
        # the actual verified object size (<= limit) rather than blindly reserving DUMP_OBJECT_LIMIT (512 MiB).
        authorization()
        head=client.head_object(oss.HeadObjectRequest(bucket=BUCKET,key=key))
        if (type(head.content_length) is not int or not 0<=head.content_length<=limit
                or (head.metadata or {}).get('sha256')!=expected_sha256 or head.server_side_encryption!='AES256'):
            raise ValueError('original_download_headers_rejected')
        bounded_bytes=head.content_length
    authorization()
    request=oss.GetObjectRequest(bucket=BUCKET,key=key)
    if hasattr(client,'reserve'):
        result=client.get_object(request,expected_bytes=bounded_bytes)
    else:
        result=client.get_object(request)
    size=0
    max_bytes=limit if bounded_bytes is None else bounded_bytes
    with result.body as body:
        length_ok=(type(result.content_length) is int
                   and (result.content_length==bounded_bytes if bounded_bytes is not None else 0<=result.content_length<=limit))
        if (not length_ok
                or (result.metadata or {}).get('sha256')!=expected_sha256 or result.server_side_encryption!='AES256'):
            raise ValueError('original_download_headers_rejected')
        with path.open('xb') as output:
            os.chmod(path,0o600)
            for chunk in body.iter_bytes(block_size=65536):
                size+=len(chunk)
                if size>max_bytes:raise ValueError('bounded_backup_download_required')
                output.write(chunk)
            output.flush();os.fsync(output.fileno())
    if size!=result.content_length or checksum(path)!=expected_sha256:raise ValueError('download_integrity_unknown')
    save(journal,dict(object=original,state='RECEIVED'));return 'GET_VERIFIED'


def download_package(original_package,destination):
    from datetime import datetime,timezone
    from .checkpoint import verified
    original_package=Path(original_package);destination=Path(destination);destination.mkdir(mode=0o700,parents=True,exist_ok=True)
    manifest=verified(original_package/'manifest.json')
    if manifest['version']!='g2c-beta-data-checkpoint.1':raise ValueError('application_checkpoint_required')
    prefix='backups/'+datetime.fromtimestamp(manifest['at'],timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+manifest['dump_sha256']
    service=client()
    return {name:download_file(service,prefix+'/'+name,destination/name,
        manifest['dump_sha256'] if name=='database.dump' else checksum(original_package/name),
        limit=DUMP_OBJECT_LIMIT if name=='database.dump' else MANIFEST_OBJECT_LIMIT)
        for name in ('database.dump','manifest.json')}
