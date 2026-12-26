"""Application-only cloud snapshots. Provider/Auth/vault objects are never copied.

The accepted local archive remains unchanged. This cloud data checkpoint loads
the exact committed schema first, then the current full canonical data/fences;
an older archive is an authenticated anchor, never released as current data.
"""
import base64
from collections import OrderedDict
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
import psycopg
from psycopg import sql

import migrate
from cj_api.supabase_test_database import decode_uri,decode_hk_socket_uri,pin_ca,prepare_hk_socket_session,prepare_owned_session
from cj_strict_json import reject_duplicates
from deploy import recovery as local
from .configuration import authorization,decoded,local_database_target
from . import staging


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def envelope(value):
    return dict(value=value,signature=Ed25519PrivateKey.from_private_bytes(decoded('CJ_BETA_RECOVERY_PRIVATE_B64',length=32)).sign(canonical(value)).hex())


VERIFIED_TTL_SECONDS=5.0
_VERIFIED_MAX=64
APPLIED_TTL_SECONDS=5.0
_APPLIED_MAX=32
_CACHE_LOCK=threading.Lock()
_VERIFIED_CACHE=OrderedDict()
_APPLIED_CACHE=OrderedDict()


def verified(path):
    path=Path(path)
    cache_key=str(path.resolve())
    try:
        pubkey=decoded('CJ_BETA_RECOVERY_PUBLIC_B64',length=32)
        with path.open('rb') as handle:
            meta=os.fstat(handle.fileno())
            if not stat.S_ISREG(meta.st_mode):raise ValueError('signed_checkpoint_required')
            raw=handle.read(1048577)
        if len(raw)>1048576:raise ValueError('bounded_checkpoint_manifest_required')
        fingerprint=(meta.st_dev,meta.st_ino,meta.st_mtime_ns,meta.st_size,hashlib.sha256(raw).digest(),pubkey)
        now=time.monotonic()
        with _CACHE_LOCK:
            cached=_VERIFIED_CACHE.get(cache_key)
            if cached is not None and cached[0]==fingerprint and 0<=now-cached[1]<VERIFIED_TTL_SECONDS:
                _VERIFIED_CACHE.move_to_end(cache_key)
                return json.loads(cached[2])
        value=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate_checkpoint_field'))
        if (type(value) is not dict or set(value)!={'value','signature'}
                or type(value['value']) is not dict or type(value['signature']) is not str):raise ValueError('signed_checkpoint_required')
        encoded=canonical(value['value'])
        try:Ed25519PublicKey.from_public_bytes(pubkey).verify(bytes.fromhex(value['signature']),encoded)
        except (InvalidSignature,ValueError):raise ValueError('checkpoint_signature_invalid') from None
        payload=encoded.decode()
        with _CACHE_LOCK:
            _VERIFIED_CACHE[cache_key]=(fingerprint,now,payload)
            _VERIFIED_CACHE.move_to_end(cache_key)
            while len(_VERIFIED_CACHE)>_VERIFIED_MAX:_VERIFIED_CACHE.popitem(last=False)
        return json.loads(payload)
    except BaseException:
        with _CACHE_LOCK:_VERIFIED_CACHE.pop(cache_key,None)
        raise


def atomic(path,value,*,public=False):
    path=Path(path);temporary=path.with_suffix('.tmp')
    with temporary.open('x') as output:
        os.chmod(temporary,0o644 if public else 0o600);json.dump(envelope(value),output);output.flush();os.fsync(output.fileno())
    temporary.replace(path);local.sync_directory(path.parent)


@contextmanager
def lock(control):
    control=Path(control);control.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (control/'operator.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);yield


@contextmanager
def operator():
    authorization()
    if local_database_target():
        config=decode_hk_socket_uri(os.environ['CJ_SUPABASE_OPERATOR_URI'],'cj')
        with psycopg.connect(**config,autocommit=True,prepare_threshold=None) as connection:
            prepare_hk_socket_session(connection,'cj')
            connection.execute("SET TIME ZONE 'UTC'")
            yield connection,config
        return
    with pin_ca(os.environ['CJ_SUPABASE_CA_FILE']) as ca:
        config=dict(decode_uri(os.environ['CJ_SUPABASE_OPERATOR_URI'],operator=True),sslrootcert=ca.name)
        with psycopg.connect(**config,autocommit=True,prepare_threshold=None) as connection:
            prepare_owned_session(connection,'postgres')
            connection.execute("SET TIME ZONE 'UTC'")
            yield connection,config


_VERSIONS={}


def versions():
    """Registered migration versions.

    CJ_CACHE_MIGRATION_VERSIONS=1 (default off): ``migrate.load`` re-reads and re-hashes every migration file, and the
    release gate asks for the versions about 13 times per API request and 6 times per worker pass. The files of one
    image never change, so the first (fully verified) answer is kept while the manifest file is unchanged.
    """
    if os.environ.get('CJ_CACHE_MIGRATION_VERSIONS')!='1':return [item['version'] for item in migrate.load()]
    stat=migrate.MANIFEST.stat();key=(migrate.load,stat.st_mtime_ns,stat.st_size)
    if _VERSIONS.get('key')!=key:
        _VERSIONS.clear();_VERSIONS.update(key=key,value=tuple(item['version'] for item in migrate.load()))
    return list(_VERSIONS['value'])


def identity(connection):
    row=connection.execute('SELECT instance::text,lineage::text FROM cj.deployment_identity WHERE singleton').fetchone()
    if row is None:raise ValueError('checkpoint_identity_missing')
    return row


def rotate(connection):
    return connection.execute('UPDATE cj.deployment_identity SET instance=gen_random_uuid() WHERE singleton RETURNING instance::text').fetchone()[0]


RELEASE_LOCK=0x4732434D34424B


def runtime_transaction(cursor,control):
    cursor.execute('SELECT pg_advisory_xact_lock_shared(%s)',(RELEASE_LOCK,))
    require_release(cursor.connection,control)


def _db_key(connection):
    info=getattr(connection,'info',None)
    if info is None:return None
    try:key=(info.host,info.port,info.dbname)
    except Exception:return None
    if not all(isinstance(part,(str,int,type(None))) for part in key):return None
    return key


def _applied_matches(connection,control,current,expected,*,fresh=False):
    expected_key=tuple(expected)
    db_key=_db_key(connection)
    cache_key=(migrate.applied,db_key,str(Path(control).resolve()),current[0],current[1],expected_key)
    now=time.monotonic()
    if db_key is not None and not fresh:
        with _CACHE_LOCK:
            verified_at=_APPLIED_CACHE.get(cache_key)
            if verified_at is not None and 0<=now-verified_at<APPLIED_TTL_SECONDS:
                _APPLIED_CACHE.move_to_end(cache_key)
                return True
    try:ok=migrate.applied(connection)==list(expected_key)
    except BaseException:
        if db_key is not None:
            with _CACHE_LOCK:_APPLIED_CACHE.pop(cache_key,None)
        raise
    if db_key is not None:
        with _CACHE_LOCK:
            if ok:
                _APPLIED_CACHE[cache_key]=now
                _APPLIED_CACHE.move_to_end(cache_key)
                while len(_APPLIED_CACHE)>_APPLIED_MAX:_APPLIED_CACHE.popitem(last=False)
            else:
                _APPLIED_CACHE.pop(cache_key,None)
    return ok


def require_release(connection,control,*,fresh=False):
    authorization();release=verified(Path(control)/'release.json')
    current=identity(connection)
    if (release.get('version')!='g2c-beta-release.1' or release.get('instance')!=current[0]
            or release.get('lineage')!=current[1]
            or not _applied_matches(connection,control,current,versions(),fresh=fresh)):
        raise ValueError('beta_database_not_released')
    return release


def bootstrap(control,initialize):
    with lock(control),operator() as (connection,_):
        release=Path(control)/'release.json'
        if release.exists():require_release(connection,control,fresh=True);return
        if (Path(control)/'latest.json').exists():raise ValueError('existing_control_not_resettable')
        if migrate.applied(connection)!=versions():raise ValueError('exact_schema_required')
        for table in migrate.inventory(connection):
            if table in ('cj.schema_migrations','cj.deployment_identity'):continue
            if connection.execute(sql.SQL('SELECT 1 FROM {} LIMIT 1').format(sql.Identifier(*table.split('.')))).fetchone():
                raise ValueError('fresh_empty_business_state_required')
        initialize(connection)
        instance,family=identity(connection)
        atomic(release,dict(version='g2c-beta-release.1',instance=instance,lineage=family,checkpoint='fresh'),public=True)



def backup_online():
    """CJ_BACKUP_ONLINE=1 (default off): the daily export runs while api/worker keep serving."""
    value=os.environ.get('CJ_BACKUP_ONLINE','0')
    if value not in ('0','1'):raise ValueError('explicit_backup_online_0_or_1_required')
    return value=='1'


# Bounded well inside the backup unit's TimeoutStartSec=900 together with the export and the OSS upload.
ONLINE_BARRIER_WAIT_SECONDS=300
ONLINE_BARRIER_POLL_SECONDS=0.05
ONLINE_QUIET_RETRY_SECONDS=2
# A run in flight across the rotation would see a new instance (runtime_release_witness), and on a busy
# 2-vCPU host even a 0.3 s barrier can start a lock-wait cascade (rig: 50 users, 22 row-lock timeouts).
ONLINE_GAVE_UP=frozenset({'online_backup_release_barrier_unavailable','online_backup_never_quiet'})
ONLINE_BUSY_SQL="SELECT EXISTS (SELECT 1 FROM cj_run_record WHERE status='running')"


@contextmanager
def online_release_barrier(connection):
    """Session-level exclusive release lock, taken by polling, only while no run is in flight, held past the commit.

    Polling never queues this request ahead of runtime transactions (a blocking exclusive request
    would make every new shared request wait behind it). While it is held no runtime transaction can
    start, so a quiet check made under it stays true until release; when runs are in flight it is
    released at once and retried later. Taking it outside the export transaction means the
    repeatable-read snapshot starts only after every runtime transaction has ended, and keeping it
    until release.json names the rotated instance means no runtime transaction ever sees the new
    database identity with the old release file. Gives up (nothing changed) after the wait bound.
    """
    started=time.monotonic();deadline=started+ONLINE_BARRIER_WAIT_SECONDS;busy=0
    while True:
        if connection.execute('SELECT pg_try_advisory_lock(%s)',(RELEASE_LOCK,)).fetchone()[0]:
            try:quiet=not connection.execute(ONLINE_BUSY_SQL).fetchone()[0]
            except BaseException:
                connection.execute('SELECT pg_advisory_unlock(%s)',(RELEASE_LOCK,));raise
            if quiet:break
            connection.execute('SELECT pg_advisory_unlock(%s)',(RELEASE_LOCK,));busy+=1
            pause=ONLINE_QUIET_RETRY_SECONDS
        else:pause=ONLINE_BARRIER_POLL_SECONDS
        if time.monotonic()>=deadline:
            raise ValueError('online_backup_release_barrier_unavailable' if busy==0 else 'online_backup_never_quiet')
        time.sleep(pause)
    acquired=time.monotonic()
    try:yield
    finally:
        held=time.monotonic()-acquired
        try:connection.execute('SELECT pg_advisory_unlock(%s)',(RELEASE_LOCK,))
        except psycopg.Error:pass  # a lost session has already released it
        print(json.dumps(dict(event='online_backup_release_barrier',waited=round(acquired-started,3),busy_retries=busy,held=round(held,3))),
            file=sys.stderr,flush=True)


def export(destination,control,*,base=None,schema_root=None):
    if backup_online():return export_online(destination,control,base=base,schema_root=schema_root)
    destination=Path(destination);control=Path(control)
    schema_root=Path(schema_root) if schema_root is not None else Path(__file__).parent/'schema'
    with lock(control),operator() as (connection,_):
        require_release(connection,control,fresh=True);destination.mkdir(mode=0o700)
        prior=verified(Path(base)/'manifest.json') if base is not None else None
        with connection.transaction():
            connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            connection.execute('SELECT pg_advisory_xact_lock(%s)',(RELEASE_LOCK,))
            instance,family=identity(connection)
            tables=migrate.inventory(connection)
            if any(not name.startswith(('public.cj_','cj.')) for name in tables):raise ValueError('unexpected_application_inventory')
            for table in tables:
                connection.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(*table.split('.'))))
            fences=local.fence_state(connection)
            if prior is not None:
                local.verify_irreversible_fences(connection,prior['fences'],fences)
            dump=destination/'database.dump'
            row_state,sequences=staging.dump(connection,tables,dump,schema_root)
            authorization()
            value=dict(version='g2c-beta-data-checkpoint.1',schema=versions(),lineage=family,archived_instance=instance,
                dump_sha256=local.checksum(dump),at=time.time(),tables=tables,fences=fences,row_state=row_state,sequences=sequences,
                base=None if prior is None else prior['dump_sha256'])
            if prior is not None and (prior['lineage']!=family or prior['schema']!=value['schema']):raise ValueError('checkpoint_anchor_mismatch')
            atomic(destination/'manifest.json',value)
            active=rotate(connection)
        atomic(control/'latest.json',dict(version='g2c-beta-latest.1',dump_sha256=value['dump_sha256'],lineage=family,consumed=False))
        atomic(control/'release.json',dict(version='g2c-beta-release.1',instance=active,lineage=family,checkpoint=value['dump_sha256']),public=True)
    return value


def export_online(destination,control,*,base=None,schema_root=None):
    """The same checkpoint, manifest, rotation and control files as export(), taken while serving.

    Differences, all about time behind the release barrier: the private staging cluster is created
    and given its empty schema before the barrier; the barrier is the session-level poll above, so
    the snapshot and table locks start after it; it is held until both control files are written.
    """
    destination=Path(destination);control=Path(control)
    schema_root=Path(schema_root) if schema_root is not None else Path(__file__).parent/'schema'
    with lock(control),operator() as (connection,_):
        require_release(connection,control,fresh=True)
        prior=verified(Path(base)/'manifest.json') if base is not None else None
        with staging.cluster() as stage:
            staging.prepare(stage,schema_root)
            with online_release_barrier(connection):
                # Only now: a barrier given up (never quiet) leaves no package for the daily runner to distrust.
                destination.mkdir(mode=0o700)
                tables=migrate.inventory(connection)
                if any(not name.startswith(('public.cj_','cj.')) for name in tables):raise ValueError('unexpected_application_inventory')
                with connection.transaction():
                    connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                    # LOCK TABLE does not start the repeatable-read snapshot; the first query after it does.
                    for table in tables:
                        connection.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(*table.split('.'))))
                    if migrate.inventory(connection)!=tables:raise ValueError('application_inventory_changed')
                    instance,family=identity(connection)
                    fences=local.fence_state(connection)
                    if prior is not None:
                        local.verify_irreversible_fences(connection,prior['fences'],fences)
                    dump=destination/'database.dump'
                    row_state,sequences=staging.dump(connection,tables,dump,schema_root,prepared=stage)
                    authorization()
                    value=dict(version='g2c-beta-data-checkpoint.1',schema=versions(),lineage=family,archived_instance=instance,
                        dump_sha256=local.checksum(dump),at=time.time(),tables=tables,fences=fences,row_state=row_state,sequences=sequences,
                        base=None if prior is None else prior['dump_sha256'])
                    if prior is not None and (prior['lineage']!=family or prior['schema']!=value['schema']):raise ValueError('checkpoint_anchor_mismatch')
                    atomic(destination/'manifest.json',value)
                    active=rotate(connection)
                atomic(control/'latest.json',dict(version='g2c-beta-latest.1',dump_sha256=value['dump_sha256'],lineage=family,consumed=False))
                atomic(control/'release.json',dict(version='g2c-beta-release.1',instance=active,lineage=family,checkpoint=value['dump_sha256']),public=True)
    return value


def restore(target,base,safety,source_control,target_control,*,schema_root=None):
    """New isolated Unix DB only; current full state replays canonical deletion."""
    from cj_api.local_app import local_connection
    target=local_connection(target)
    if 'dbname' not in target:raise ValueError('explicit_isolated_database_required')
    from . import schema
    schema_root=Path(schema_root) if schema_root is not None else Path(__file__).parent/'schema'
    profile=schema.load(schema_root)
    source_control=Path(source_control);target_control=Path(target_control)
    target_control.mkdir(mode=0o700,parents=True,exist_ok=True)
    if target_control.resolve()==source_control.resolve():raise ValueError('distinct_isolated_control_required')
    with lock(source_control),lock(target_control),operator() as (source,_),source.transaction():
        if (target_control/'release.json').exists():raise ValueError('original_isolated_release_must_be_preserved')
        source.execute('SELECT pg_advisory_xact_lock(%s)',(RELEASE_LOCK,))
        old=verified(Path(base)/'manifest.json');latest=verified(Path(safety)/'manifest.json');authority=verified(source_control/'latest.json')
        if (old['version']!='g2c-beta-data-checkpoint.1' or latest['version']!=old['version']
                or latest['base']!=old['dump_sha256'] or latest['lineage']!=old['lineage']
                or latest['schema']!=versions() or old['schema']!=latest['schema'] or latest['at']<old['at']
                or latest['tables']!=profile['tables']
                or authority['dump_sha256']!=latest['dump_sha256'] or authority['lineage']!=latest['lineage']
                or authority['consumed'] or local.checksum(Path(base)/'database.dump')!=old['dump_sha256']
                or local.checksum(Path(safety)/'database.dump')!=latest['dump_sha256']):
            raise ValueError('fresh_complete_cloud_checkpoint_required')
        with psycopg.connect(**target,autocommit=True) as connection:
            staging.require_isolated(connection,target)
            if migrate.inventory(connection):raise ValueError('new_empty_isolation_database_required')
            if connection.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname IN ('cj_m1_runtime','cj_local_cleanup','cj_ops_console','cj_signin_worker','cj_signin_admin','cj_signin_email_match','cj_ops_metrics_ro','cj_ops_feedback_ro','cj_account_provisioner') LIMIT 1").fetchone():
                raise ValueError('new_isolated_cluster_without_application_roles_required')
        # The source remains behind the exclusive release barrier until the
        # isolated target is released. A later deletion/write invalidates this
        # safety archive rather than resurrecting its older content.
        require_release(source,source_control,fresh=True)
        source.execute("SET TIME ZONE 'UTC'")
        for table in latest['tables']:
            source.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(*table.split('.'))))
        if (staging.state(source,latest['tables'])!=latest['row_state'] or local.fence_state(source)!=latest['fences']
                or staging.sequence_state(source,list(latest['sequences']))!=latest['sequences']):
            raise ValueError('current_source_state_differs_from_safety_checkpoint')
        if (source_control/'suspended.json').exists():
            previous=verified(source_control/'suspended.json')
            if previous.get('state')!='COMPLETE':raise ValueError('original_rehearsal_requires_reconciliation')
            history=source_control/'rehearsals';history.mkdir(mode=0o700,exist_ok=True)
            os.link(source_control/'suspended.json',history/(previous['checkpoint']+'.json'))
            (source_control/'suspended.json').unlink();local.sync_directory(history);local.sync_directory(source_control)
        local.invalidate_release(source_control)
        source_instance=rotate(source)
        authority['consumed']=True;atomic(source_control/'latest.json',authority)
        listing=subprocess.check_output(['pg_restore','--list',str(Path(safety)/'database.dump')],text=True)
        lines=listing.splitlines()
        expected_fences=tuple(table for table in local.FENCES if table in latest['fences'])
        if not set(local.BASE_FENCES)<=set(expected_fences) or (83 in latest['schema'] and 'cj_v4_revoked_root' not in expected_fences):
            raise ValueError('complete_fence_archive_required')
        proofs=[line for line in lines if ' TABLE DATA public ' in line and line.split(' TABLE DATA public ',1)[1].split()[0] in expected_fences]
        if len(proofs)!=len(expected_fences):
            raise ValueError('complete_fence_archive_required')
        lines=proofs+[line for line in lines if line not in proofs]
        with tempfile_order(target_control,lines) as order:
            schema.apply_data(target,Path(safety)/'database.dump',order,schema_root)
        with psycopg.connect(**target) as connection:
            connection.execute("SET TIME ZONE 'UTC'")
            if (local.fence_state(connection)!=latest['fences'] or migrate.applied(connection)!=latest['schema']
                    or staging.state(connection,latest['tables'])!=latest['row_state']
                    or staging.sequence_state(connection,list(latest['sequences']))!=latest['sequences']):
                raise ValueError('restored_fence_or_schema_mismatch')
            schema.require_definer_functions(connection,set(latest['schema']))
            connection.execute('UPDATE cj.deployment_identity SET lineage=%s WHERE singleton',(latest['lineage'],))
            active=rotate(connection)
        atomic(source_control/'suspended.json',dict(version='g2c-beta-rehearsal.1',state='ISOLATED_RELEASED',
            source_instance=source_instance,target_instance=active,target=local.fingerprint(target),
            checkpoint=latest['dump_sha256'],lineage=latest['lineage'],row_state=latest['row_state'],sequences=latest['sequences']))
        atomic(target_control/'release.json',dict(version='g2c-beta-release.1',instance=active,lineage=latest['lineage'],checkpoint=latest['dump_sha256']),public=True)


@contextmanager
def tempfile_order(root,lines):
    path=Path(root)/'restore.order'
    with path.open('x') as output:output.write('\n'.join(lines)+'\n')
    try:yield path
    finally:path.unlink()


def finish_rehearsal(target,source_control,target_control):
    """Revoke the isolated target before resuming the unchanged primary source.

    No row is deleted, no request retried, no archive promoted. Any uncertain
    intermediate state keeps both gates closed for original-state inspection.
    """
    from cj_api.local_app import local_connection
    target=local_connection(target);source_control=Path(source_control);target_control=Path(target_control)
    with lock(source_control),lock(target_control),operator() as (source,_),source.transaction():
        source.execute('SELECT pg_advisory_xact_lock(%s)',(RELEASE_LOCK,))
        record=verified(source_control/'suspended.json')
        if (record.get('version')!='g2c-beta-rehearsal.1' or record.get('state')!='ISOLATED_RELEASED'
                or record['target']!=local.fingerprint(target) or (source_control/'release.json').exists()
                or identity(source)!=(record['source_instance'],record['lineage'])):
            raise ValueError('original_isolated_rehearsal_required')
        source.execute("SET TIME ZONE 'UTC'")
        if (staging.state(source,migrate.inventory(source))!=record['row_state']
                or staging.sequence_state(source,list(record['sequences']))!=record['sequences']):
            raise ValueError('suspended_source_state_changed')
        with psycopg.connect(**target) as isolated:
            staging.require_isolated(isolated,target)
            isolated.execute('SELECT pg_advisory_xact_lock(%s)',(RELEASE_LOCK,))
            require_release(isolated,target_control,fresh=True)
            if identity(isolated)!=(record['target_instance'],record['lineage']):
                raise ValueError('original_isolation_target_required')
            isolated.execute("SET TIME ZONE 'UTC'")
            for table in migrate.inventory(isolated):
                isolated.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(*table.split('.'))))
            if (staging.state(isolated,migrate.inventory(isolated))!=record['row_state']
                    or staging.sequence_state(isolated,list(record['sequences']))!=record['sequences']):
                raise ValueError('isolated_target_state_changed_keep_source_closed')
            local.invalidate_release(target_control);rotate(isolated)
        record['state']='ISOLATION_REVOKED';atomic(source_control/'suspended.json',record)
        atomic(source_control/'release.json',dict(version='g2c-beta-release.1',instance=record['source_instance'],
            lineage=record['lineage'],checkpoint=record['checkpoint']),public=True)
        record['state']='COMPLETE';atomic(source_control/'suspended.json',record)
    return 'SOURCE_RESUMED_ISOLATION_REVOKED'
