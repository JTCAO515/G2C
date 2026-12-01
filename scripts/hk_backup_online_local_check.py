"""Private Unix PG only: CJ_BACKUP_ONLINE=1 export while runtime-shaped transactions keep writing.

Each writer transaction does what a runtime transaction does first (shared release lock, then the
signed release check), then inserts one row and draws one sequence value, remembering which
database instance it saw. Proves, with real PG:
- no writer transaction fails while the export runs (no lock timeout, no unreleased window);
- the checkpoint holds exactly the rows and sequence values of the transactions that saw the
  archived instance, and none of those that saw the rotated one (snapshot taken at the barrier);
- the dump restores to the manifest's row state;
- a barrier that cannot be taken within its wait fails before any rotation or control-file change;
- the default (unset) path still exports the same way it did.
No Supabase/OSS/SSH or real model is contacted.
"""
import base64
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import psycopg
from psycopg import sql
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from deploy.hk import checkpoint,schema,configuration,staging
import migrate
import pg_suites

TABLE='public.cj_feedback_scope'


class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return datetime(2026,11,4,tzinfo=timezone.utc)


def writer(config,control,sequence,stop,seen,errors,counter):
    with psycopg.connect(**config) as connection:
        while not stop.is_set():
            try:
                with connection.transaction():
                    connection.execute("SET LOCAL lock_timeout='5s'")
                    connection.execute('SELECT pg_advisory_xact_lock_shared(%s)',(checkpoint.RELEASE_LOCK,))
                    checkpoint.require_release(connection,control)
                    instance=checkpoint.identity(connection)[0]
                    digest=hashlib.sha256(str(next(counter)).encode()).hexdigest()
                    connection.execute('INSERT INTO cj_feedback_scope(scope_digest) VALUES (%s)',(digest,))
                    value=connection.execute(sql.SQL('SELECT nextval({})').format(sql.Literal(sequence))).fetchone()[0]
                seen.append((instance,digest,value))
            except Exception as error:  # every failure is a finding
                errors.append(repr(error))
            time.sleep(0.003)


def main():
    key=Ed25519PrivateKey.generate()
    env=dict(CJ_ENV='local',CJ_DEPLOY_TARGET='hk-beta',CJ_M4_SYNTHETIC_ONLY='1',CJ_TRIAL_VALID_UNTIL='2026-11-30T16:00:00+00:00',
        CJ_BETA_RECOVERY_PRIVATE_B64=base64.b64encode(key.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())).decode(),
        CJ_BETA_RECOVERY_PUBLIC_B64=base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode())
    with patch.dict(os.environ,env),patch.object(configuration,'datetime',Clock),tempfile.TemporaryDirectory(prefix='g2c-hk-online-') as directory:
        root=Path(directory);control=root/'control'
        with pg_suites.cluster('hk-backup-online',port=55887,role='cj_hk_fixture_operator',root=root/'pg',socket=root/'s') as config:
            with psycopg.connect(**config,autocommit=True) as connection:migrate.up(connection,migrate.load(),checkpoint.versions()[-1])
            @contextmanager
            def private_operator():
                with psycopg.connect(**config,autocommit=True) as connection:
                    connection.execute("SET TIME ZONE 'UTC'")
                    yield connection,config
            with patch.object(checkpoint,'operator',private_operator),patch.object(staging,'PG17',pg_suites.bindir()):
                schema_root=root/'schema';schema.generate(config,schema_root)
                checkpoint.bootstrap(control,lambda connection:None)
                with psycopg.connect(**config) as connection:sequence=staging.sequence_names(connection)[0]

                # Default path unchanged: an offline export with nobody writing.
                os.environ.pop('CJ_BACKUP_ONLINE',None)
                offline=checkpoint.export(root/'offline',control,schema_root=schema_root)

                # Online export under continuous runtime-shaped writes.
                os.environ['CJ_BACKUP_ONLINE']='1'
                stop=threading.Event();seen=[];errors=[];counter=iter(range(10**9))
                threads=[threading.Thread(target=writer,args=(config,control,sequence,stop,seen,errors,counter)) for _ in range(4)]
                for thread in threads:thread.start()
                time.sleep(1.0)
                before=len(seen)
                with psycopg.connect(**config) as connection:archived=checkpoint.identity(connection)[0]
                value=checkpoint.export(root/'online',control,base=root/'offline',schema_root=schema_root)
                time.sleep(1.0)
                stop.set()
                for thread in threads:thread.join()
                assert not errors,errors[:5]
                old=[row for row in seen if row[0]==archived];new=[row for row in seen if row[0]!=archived]
                assert before>20 and len(new)>20,(before,len(new))
                assert value['archived_instance']==archived and value['base']==offline['dump_sha256']
                with psycopg.connect(**config) as connection:
                    current=checkpoint.identity(connection)[0]
                    assert {row[0] for row in new}=={current}
                    assert checkpoint.require_release(connection,control)['checkpoint']==value['dump_sha256']
                    expected=staging.state(connection,[TABLE])
                assert value['row_state'][TABLE]['count']==len(old),(value['row_state'][TABLE],len(old))
                assert value['sequences'][sequence]==[max(row[2] for row in old),True]
                assert min(row[2] for row in new)>max(row[2] for row in old)
                assert expected[TABLE]['count']==len(old)+len(new)
                latest=checkpoint.verified(control/'latest.json')
                assert latest['dump_sha256']==value['dump_sha256'] and checkpoint.verified(root/'online'/'manifest.json')==value

                # The dump restores to exactly the manifest's rows.
                with staging.cluster(root=root/'restore-pg') as target:
                    staging.prepare(target,schema_root)
                    subprocess.run([str(staging.PG17/'pg_restore'),'--data-only','--no-owner','--no-acl','--dbname=postgres',str(root/'online'/'database.dump')],
                        env=staging.environment(target),check=True,capture_output=True,timeout=120)
                    staging.apply_files(target,schema_root,'post-data.sql')
                    with psycopg.connect(**target) as restored:
                        restored.execute("SET TIME ZONE 'UTC'")
                        assert staging.state(restored,value['tables'])==value['row_state']

                # A barrier that cannot be taken in time changes nothing.
                release=(control/'release.json').read_bytes();latest_bytes=(control/'latest.json').read_bytes()
                with psycopg.connect(**config) as holder,patch.object(checkpoint,'ONLINE_BARRIER_WAIT_SECONDS',0.5):
                    holder.execute('SELECT pg_advisory_xact_lock_shared(%s)',(checkpoint.RELEASE_LOCK,))
                    try:checkpoint.export(root/'blocked',control,base=root/'online',schema_root=schema_root)
                    except ValueError as error:assert str(error)=='online_backup_release_barrier_unavailable',error
                    else:raise AssertionError('barrier_timeout_expected')
                assert (control/'release.json').read_bytes()==release and (control/'latest.json').read_bytes()==latest_bytes
                assert not (root/'blocked'/'manifest.json').exists()
                # A run in flight (here: the busy probe forced true) keeps the export from rotating at all.
                with patch.object(checkpoint,'ONLINE_BUSY_SQL','SELECT true'),patch.object(checkpoint,'ONLINE_BARRIER_WAIT_SECONDS',0.5),\
                        patch.object(checkpoint,'ONLINE_QUIET_RETRY_SECONDS',0.1):
                    try:checkpoint.export(root/'busy',control,base=root/'online',schema_root=schema_root)
                    except ValueError as error:assert str(error)=='online_backup_never_quiet',error
                    else:raise AssertionError('never_quiet_expected')
                assert (control/'release.json').read_bytes()==release and (control/'latest.json').read_bytes()==latest_bytes
                assert not (root/'busy'/'manifest.json').exists()
                with psycopg.connect(**config) as connection:assert checkpoint.identity(connection)[0]==current
                print(json.dumps(dict(status='PASS',writes_before=len(old),writes_after=len(new))))


if __name__=='__main__':
    main()
