"""B-only append of explicitly approved manual-test or formal-pool scopes to the original A allocation."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from cj_api.local_app import ISSUER,scope_for
from cj_strict_json import reject_duplicates
from cj_usage import authorization_budget
from cj_usage.authorization_budget import AuthorizationBudget,HK_JOURNAL_ROOT,HK_PRODUCER
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.sublimits import scope_hash,snapshot
from .configuration import authorization,beta_subjects,load_secret_environment

MANUAL = 'G2C-manual-test-allocation.1'
POOL = 'G2C-signin-pool-allocation.1'


class _PreviewBudget(AuthorizationBudget):
    """Use the original HK checks without the writer's mkdir, read/write connection or chmod."""

    def __init__(self):
        self.root = HK_JOURNAL_ROOT
        self.path = self.root / 'm4-outflows.sqlite'
        self.producer = HK_PRODUCER
        self.clock = lambda: datetime.now(timezone.utc)
        self.deadline = authorization_budget.DEMO_DEADLINE
        self.authorization_guard = authorization

    @contextmanager
    def connect(self):
        # SQLite header bytes 18/19 are the write/read versions. Even mode=ro can create
        # -wal and -shm for version 2. Never use immutable=1 to ignore a live writer.
        with self.path.open('rb') as source:
            source.seek(18)
            if source.read(2) != b'\x01\x01':
                raise BudgetUnknown('existing_rollback_journal_required_for_preview')
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
            db.execute('PRAGMA query_only=ON')
            yield db

    def require_producer(self, db):
        # _append_a already began the snapshot. Check the identity against its original adoption anchor.
        row = db.execute('SELECT ledger_id FROM producer WHERE singleton=1').fetchone()
        if row is None:
            raise BudgetUnknown('original HK producer missing')
        self.ledger_id = row[0]
        return super().require_producer(db)


def _check_original_files():
    if HK_JOURNAL_ROOT != authorization_budget.HK_JOURNAL_ROOT:
        raise BudgetUnknown('existing_unique_HK_journal_and_control_required')
    for path in (HK_JOURNAL_ROOT / 'm4-outflows.sqlite', authorization_budget.HK_ANCHOR):
        try:
            meta = path.lstat()
        except FileNotFoundError:
            raise BudgetUnknown('existing_unique_HK_journal_and_control_required') from None
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or stat.S_IMODE(meta.st_mode) != 0o600:
            raise BudgetUnknown('owned_0600_journal_and_control_required')


def allocate_manual_tests(budget,subjects,invited,*,apply=False):
    if (type(subjects) is not list or not 1<=len(subjects)<=198
            or any(type(s) is not str or re.fullmatch(r'm4-synthetic-demo-[a-f0-9]{12}',s) is None
                   or s not in invited for s in subjects) or len(set(subjects))!=len(subjects)):
        raise ValueError('explicit_admitted_unique_manual_test_subjects_required')
    return _append_a(budget,subjects,MANUAL,apply)


def allocate_signin_pool(budget, subjects, invited, *, apply=False):
    """An explicit subset of the configured formal pool, independently of the manual-test manifest."""
    from .plugin_roster import formal_pool
    pool = formal_pool()
    if (not pool or not pool <= invited or type(subjects) is not list or not 1 <= len(subjects) <= 50
            or any(type(s) is not str or s not in pool for s in subjects) or len(set(subjects)) != len(subjects)):
        raise ValueError('explicit_admitted_unique_signin_pool_subjects_required')
    return _append_a(budget, subjects, POOL, apply)


def _append_a(budget,subjects,version,apply):
    keys=sorted(scope_hash(scope_for(ISSUER,s))for s in subjects)
    budget.check_date()
    with (budget.mutation() if apply else budget.connect()) as db:
        if not apply:
            db.execute('BEGIN');budget.require_producer(db)
        if snapshot(db) is None or db.execute("SELECT 1 FROM sublimit WHERE line='A'").fetchone()!=(1,):
            raise BudgetUnknown('existing_manual_allocation_required')
        missing=[]
        for key in keys:
            row=db.execute('SELECT line FROM scope_sublimit WHERE scope_hash=?',(key,)).fetchone()
            if row is None:missing.append(key)
            elif row!=('A',):raise BudgetUnknown('existing_scope_allocation_cannot_be_reassigned')
        if apply:
            db.executemany("INSERT INTO scope_sublimit(scope_hash,line) VALUES(?,'A')",[(key,)for key in missing])
    return dict(version=version,line='A',requested=len(keys),
        existing_before=len(keys)-len(missing),unbound_before=len(missing),
        added=len(missing)if apply else 0,applied=apply)


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('manifest',type=Path);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    fd=os.open(args.manifest,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb')as source:
        meta=os.fstat(source.fileno())
        if not stat.S_ISREG(meta.st_mode)or meta.st_uid!=os.getuid()or stat.S_IMODE(meta.st_mode)!=0o600:
            raise ValueError('owned_0600_allocation_manifest_required')
        raw=source.read(65537)
    if len(raw)>65536:raise ValueError('bounded_allocation_manifest_required')
    value=json.loads(raw,object_pairs_hook=reject_duplicates(ValueError,'duplicate allocation field'))
    if type(value) is not dict or set(value)!={'version','subjects'}or value['version'] not in (MANUAL,POOL):
        raise ValueError('explicit_manual_test_allocation_manifest_required')
    load_secret_environment('worker');authorization()
    if os.environ.get('CJ_M4_BUDGET_PRODUCER')!=HK_PRODUCER:raise ValueError('original_hk_producer_required')
    _,invited=beta_subjects()
    _check_original_files()
    budget = (AuthorizationBudget(HK_JOURNAL_ROOT, authorization_guard=authorization, demo=True)
              if args.apply else _PreviewBudget())
    allocate=allocate_signin_pool if value['version']==POOL else allocate_manual_tests
    print(json.dumps(allocate(budget,value['subjects'],invited,apply=args.apply),sort_keys=True))


if __name__=='__main__':main()
