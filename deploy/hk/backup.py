"""Daily checkpoint + original OSS object reconciliation, with durable phases."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import sys
import time

import psycopg

from .configuration import authorization,load_secret_environment
from . import checkpoint,oss_backup
from .demo_schema import daily_base

STALE_DAY_EXIT=76


def _quarantine_partial(root,package,day):
    """Move an uncommitted EXPORT_INTENT directory (no manifest.json) aside without deleting evidence."""
    stamp=f'{day}.partial-{int(time.time())}-{os.getpid()}'
    target=root/stamp
    suffix=0
    while target.exists() or target.is_symlink():
        suffix+=1
        target=root/f'{stamp}-{suffix}'
    package.rename(target)
    checkpoint.local.sync_directory(root)
    print('ALERT beta_backup_partial_export_quarantined',file=sys.stderr)


def _emit_completion(state,day,*,objects=None,read_only=False):
    stale=state['day']!=day
    status='COMPLETE_STALE_DAY' if stale else ('READ_ONLY_COMPLETE' if read_only else 'COMPLETE')
    if stale:
        print('ALERT beta_backup_completed_stale_day',file=sys.stderr)
    payload=dict(status=status,day=state['day'],actual_cost='UNKNOWN')
    if objects is not None:
        payload['objects']=objects
    if stale:
        payload['expected_day']=day
    print(json.dumps(payload))
    return status


def check_release():
    control = Path(os.environ['CJ_DEPLOY_CONTROL'])
    with checkpoint.operator() as (connection, _), connection.transaction():
        connection.execute('SET TRANSACTION READ ONLY')
        with connection.cursor() as cursor:
            checkpoint.runtime_transaction(cursor, control)


def run():
    authorization();control=Path(os.environ['CJ_DEPLOY_CONTROL']);root=Path(os.environ['CJ_BETA_BACKUP_ROOT'])
    if root.is_symlink():
        raise ValueError('original_checkpoint_unknown')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=control/'daily.json';day=datetime.now(timezone.utc).strftime('%Y%m%d')
    # Outer operator lock is distinct from checkpoint's lock, so the daily
    # controller cannot race another timer while export takes its own DB lock.
    with checkpoint.lock(root):
        state=checkpoint.verified(path) if path.exists() else None
        if state is None or state['state']=='COMPLETE' and state['day']!=day:
            previous=None if state is None else state['day']
            state=dict(version='g2c-beta-daily.1',day=day,previous=previous,state='EXPORT_INTENT')
            checkpoint.atomic(path,state)
        package=root/state['day']
        if state['state']=='EXPORT_INTENT':
            if package.exists() or package.is_symlink():
                if package.is_symlink() or not package.is_dir():
                    raise ValueError('original_checkpoint_unknown')
                if os.path.lexists(package/'manifest.json'):
                    # Export may have committed. Verify the original artifact and
                    # current control/DB identity; never export it a second time.
                    manifest=checkpoint.verified(package/'manifest.json')
                    latest=checkpoint.verified(control/'latest.json')
                    if manifest['dump_sha256']!=latest['dump_sha256'] or checkpoint.local.checksum(package/'database.dump')!=manifest['dump_sha256']:
                        raise ValueError('original_checkpoint_unknown')
                    with checkpoint.operator() as (connection,_):checkpoint.require_release(connection,control)
                else:
                    # checkpoint.export writes manifest.json before rotating the DB instance;
                    # missing manifest.json means this partial directory never committed.
                    _quarantine_partial(root,package,state['day'])
                    if state['day']!=day:
                        today_package=root/day
                        if today_package.exists() or today_package.is_symlink():
                            raise ValueError('original_checkpoint_unknown')
                        state=dict(version='g2c-beta-daily.1',day=day,previous=state['previous'],state='EXPORT_INTENT')
                        checkpoint.atomic(path,state)
                        package=today_package
                    checkpoint.export(package,control,base=daily_base(control,root,state['previous']))
            else:
                if state['day']!=day:
                    today_package=root/day
                    if today_package.exists() or today_package.is_symlink():
                        raise ValueError('original_checkpoint_unknown')
                    state=dict(version='g2c-beta-daily.1',day=day,previous=state['previous'],state='EXPORT_INTENT')
                    checkpoint.atomic(path,state)
                    package=today_package
                checkpoint.export(package,control,base=daily_base(control,root,state['previous']))
            state['state']='EXPORTED';checkpoint.atomic(path,state)
        if state['state']!='EXPORTED':
            return _emit_completion(state,day,read_only=True)
    # Object-local journal claims prevent a second PUT while OSS is in flight.
    result=oss_backup.upload_package(package,root/'upload-journal')
    complete={**state,'state':'COMPLETE'}
    with checkpoint.lock(root):
        current=checkpoint.verified(path)
        if current==complete:
            return _emit_completion(state,day,read_only=True)
        if current!=state:raise ValueError('original_daily_backup_state_changed')
        checkpoint.atomic(path,complete)
    return _emit_completion(state,day,objects=result)


def main(arguments):
    try:
        if arguments == ['--check-release']:
            load_secret_environment('recovery')
            check_release()
        elif not arguments:
            load_secret_environment('backup')
            if run() == 'COMPLETE_STALE_DAY':
                # Reconciled a prior day's EXPORTED snapshot; exit non-zero so ExecStartPost
                # does not refresh today's heartbeat before today's export runs.
                raise SystemExit(STALE_DAY_EXIT)
        else:
            raise ValueError('explicit backup operation required')
    except ValueError as error:
        if not arguments and str(error) in checkpoint.ONLINE_GAVE_UP:
            # CJ_BACKUP_ONLINE=1 only: no barrier/quiet moment within the bound and nothing was changed.
            # daily-backup.sh answers 75 by falling back to the stopping export.
            print('ALERT beta_backup_online_timeout',file=sys.stderr)
            raise SystemExit(75) from None
        alert = ('beta_backup_source_release_unavailable' if arguments == ['--check-release']
                 else 'beta_backup_unavailable_original_journal_retained')
        print('ALERT '+alert,file=sys.stderr)
        raise SystemExit(1) from None
    except (oss_backup.oss.exceptions.BaseError,OSError,KeyError,psycopg.Error):
        alert = ('beta_backup_source_release_unavailable' if arguments == ['--check-release']
                 else 'beta_backup_unavailable_original_journal_retained')
        print('ALERT '+alert,file=sys.stderr)
        raise SystemExit(1) from None


if __name__=='__main__':
    main(sys.argv[1:])
