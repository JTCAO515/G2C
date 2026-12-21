from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
from threading import Barrier

import pytest

from cj_api.local_app import ISSUER,scope_for
from cj_usage.authorization_budget import AuthorizationBudget,journal_state
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.sublimits import activate,scope_hash
from deploy.hk.manual_test_allocations import allocate_manual_tests
from deploy.hk import manual_test_allocations
from scripts.hk_sublimits import grants
from scripts import m4_budget_transfer as transfer
from cj_usage import authorization_budget as parent
from cj_usage.sublimits import snapshot,operation_id

OLD='m4-synthetic-demo-'+'a'*12
NEW='m4-synthetic-demo-'+'b'*12
EXPERIMENT='m4-synthetic-demo-'+'e'*12


def prepared(tmp_path):
    budget=AuthorizationBudget(tmp_path/'original',clock=lambda:datetime(2026,11,13,tzinfo=timezone.utc))
    budget.begin('retained-original','model',b'original unknown hold')
    activate(budget,grants(),{scope_hash(scope_for(ISSUER,OLD)):'A',scope_hash(scope_for(ISSUER,EXPERIMENT)):'E'})
    return budget


def state(budget):
    with budget.connect()as db:
        return (journal_state(db),db.execute('SELECT * FROM sublimit ORDER BY line').fetchall(),
            db.execute('SELECT * FROM scope_sublimit ORDER BY scope_hash').fetchall())


def test_append_uses_existing_parent_and_preserves_all_limits_and_holds(tmp_path):
    budget=prepared(tmp_path);before=state(budget);invited={OLD,NEW,EXPERIMENT}
    preview=allocate_manual_tests(budget,[OLD,NEW],invited)
    assert preview['unbound_before']==1 and not preview['applied'] and state(budget)==before
    result=allocate_manual_tests(budget,[OLD,NEW],invited,apply=True)
    after=state(budget)
    assert result['added']==1 and after[:2]==before[:2]
    assert (scope_hash(scope_for(ISSUER,NEW)),'A')in after[2]
    assert allocate_manual_tests(budget,[OLD,NEW],invited,apply=True)['added']==0
    assert state(budget)==after


def test_cannot_move_experiment_scope_or_partially_append_a_mixed_batch(tmp_path):
    budget=prepared(tmp_path);before=state(budget)
    with pytest.raises(BudgetUnknown,match='cannot_be_reassigned'):
        allocate_manual_tests(budget,[NEW,EXPERIMENT],{OLD,NEW,EXPERIMENT},apply=True)
    assert state(budget)==before


@pytest.mark.parametrize('subjects,invited',[([],set()),([NEW,NEW],{NEW}),([NEW],set()),
    (['untrusted-owner'],{'untrusted-owner'}),([NEW]*199,{NEW})])
def test_unqualified_or_duplicate_batch_is_rejected_before_any_allocation(tmp_path,subjects,invited):
    budget=prepared(tmp_path);before=state(budget)
    with pytest.raises(ValueError):allocate_manual_tests(budget,subjects,invited,apply=True)
    assert state(budget)==before


def adopted_budget(tmp_path,monkeypatch):
    monkeypatch.delenv('CJ_M4_BUDGET_PRODUCER',raising=False)
    clock=lambda:datetime(2026,11,13,tzinfo=timezone.utc)
    original=AuthorizationBudget(tmp_path/'mac',clock=clock)
    original.begin('retained-original','model',b'original held operation')
    monkeypatch.setattr(transfer,'MAC_ROOT',original.root)
    monkeypatch.setattr(transfer,'HK_ROOT',tmp_path/'hk')
    monkeypatch.setattr(parent,'HK_JOURNAL_ROOT',tmp_path/'hk')
    monkeypatch.setattr(parent,'HK_ANCHOR',tmp_path/'control/adoption.json')
    package=tmp_path/'package.sqlite';digest=transfer.seal(original.path,package)
    monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER',parent.HK_PRODUCER)
    monkeypatch.setenv('CJ_DEPLOY_TARGET','hk-beta')
    transfer.adopt(package,digest)
    budget=AuthorizationBudget(tmp_path/'hk',clock=clock,authorization_guard=lambda:None,demo=True)
    activate(budget,grants(),{scope_hash(scope_for(ISSUER,OLD)):'A'})
    return budget,original


def test_hk_nonrestored_anchor_tracks_append_without_resetting_original_journal(tmp_path,monkeypatch):
    budget,original=adopted_budget(tmp_path,monkeypatch)
    before=state(budget)
    allocate_manual_tests(budget,[NEW],{OLD,NEW},apply=True)
    assert state(budget)[:2]==before[:2] and budget.ledger_id==original.ledger_id
    with budget.connect()as db:
        anchor=budget.require_producer(db)
        assert anchor['state']=='ADOPTED_SUBLIMITS_1' and anchor['sublimits_sha256']==snapshot(db)
    # A subsequent synthetic financial admission uses the same original A
    # attribution. No provider or supplier request is made by this test.
    attempt=operation_id(scope_for(ISSUER,NEW));budget.begin(attempt,'model',b'new synthetic native admission')
    with budget.connect()as db:
        assert db.execute('SELECT line FROM attempt_sublimit WHERE attempt_id=?',(attempt,)).fetchone()==('A',)


@pytest.mark.parametrize('kind',['mode','symlink','fifo','oversize','duplicate','extra-field'])
def test_unsafe_operator_manifest_stops_before_secret_or_budget_access(tmp_path,monkeypatch,kind):
    path=tmp_path/'manifest.json'
    value=json.dumps(dict(version='G2C-manual-test-allocation.1',subjects=[NEW]))
    if kind=='fifo':os.mkfifo(path,0o600)
    else:
        path.write_text(value);path.chmod(0o600)
        if kind=='mode':path.chmod(0o644)
        elif kind=='symlink':
            alias=tmp_path/'alias.json';alias.symlink_to(path);path=alias
        elif kind=='oversize':path.write_bytes(b'X'*65537)
        elif kind=='duplicate':path.write_text(value[:-1]+',"subjects":[]}')
        elif kind=='extra-field':path.write_text(value[:-1]+',"line":"E"}')
    def forbidden(*args,**kwargs):raise AssertionError('unsafe manifest reached secret loader')
    monkeypatch.setattr(manual_test_allocations,'load_secret_environment',forbidden)
    monkeypatch.setattr('sys.argv',['operator',str(path)])
    with pytest.raises((ValueError,OSError)):manual_test_allocations.main()


POOL = [f'm4-synthetic-demo-formal{n:06d}' for n in range(20)]


@pytest.fixture
def pool_cli(tmp_path, monkeypatch):
    budget, original = adopted_budget(tmp_path, monkeypatch)
    monkeypatch.setattr(manual_test_allocations, 'load_secret_environment', lambda role: None)
    monkeypatch.setattr(manual_test_allocations, 'authorization', lambda: None)
    monkeypatch.setattr(manual_test_allocations, 'HK_JOURNAL_ROOT', budget.root)
    monkeypatch.setattr(parent, 'DEMO_DEADLINE', datetime.max.replace(tzinfo=timezone.utc))
    monkeypatch.setenv('CJ_M4_BUDGET_PRODUCER', parent.HK_PRODUCER)
    monkeypatch.setenv('CJ_BETA_DB_TARGET', 'hk-local')
    for key in ('CJ_BETA_SUBJECTS_JSON', 'CJ_BETA_DEMO_SUBJECTS_JSON'):
        monkeypatch.setenv(key, json.dumps([OLD, NEW, EXPERIMENT, *POOL]))
    monkeypatch.setenv('CJ_SIGNIN_POOL_SUBJECTS_JSON', json.dumps(POOL))
    manifest = tmp_path / 'pool.json'
    version = 'G2C-signin-pool-allocation.1'
    manifest.write_text(json.dumps(dict(version=version, subjects=POOL[::-1])))
    manifest.chmod(0o600)
    monkeypatch.setattr('sys.argv', ['operator', str(manifest)])
    return budget, original, manifest


@pytest.mark.parametrize('mode', [0o600, 0o640])
def test_cli_preview_never_opens_for_write_or_changes_permissions(pool_cli, monkeypatch, capsys, mode):
    budget, _, manifest = pool_cli
    budget.path.chmod(mode)
    files = [budget.path, parent.HK_ANCHOR, manifest]
    before = [(p.read_bytes(), p.stat().st_ctime_ns) for p in files]
    opened, changed = [], []
    connect, chmod = sqlite3.connect, os.chmod

    def record_open(database, **kwargs):
        opened.append(database.split('?')[-1])
        return connect(database, **kwargs)

    def record_chmod(path, *args, **kwargs):
        changed.append(Path(path).name)
        return chmod(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, 'connect', record_open)
    monkeypatch.setattr(os, 'chmod', record_chmod)
    if mode == 0o600:
        manual_test_allocations.main()
        assert json.loads(capsys.readouterr().out)['unbound_before'] == 20
    else:
        with pytest.raises(BudgetUnknown):
            manual_test_allocations.main()
    assert (opened, changed) == ((['mode=ro'] if mode == 0o600 else []), [])
    assert stat.S_IMODE(budget.path.stat().st_mode) == mode
    assert [(p.read_bytes(), p.stat().st_ctime_ns) for p in files] == before


def test_manual_preview_needs_no_write_access(pool_cli, monkeypatch, capsys):
    budget, _, manifest = pool_cli
    manifest.write_text(json.dumps(dict(version='G2C-manual-test-allocation.1', subjects=[OLD, NEW])))
    before = state(budget)

    def deny_write(*args, **kwargs):
        pytest.fail('preview tried to change the filesystem')

    with monkeypatch.context() as guard:
        guard.setattr(os, 'chmod', deny_write)
        guard.setattr(os, 'mkdir', deny_write)
        manual_test_allocations.main()
    assert json.loads(capsys.readouterr().out) == dict(
        version='G2C-manual-test-allocation.1', line='A', requested=2, existing_before=1,
        unbound_before=1, applied=False, added=0)
    assert state(budget) == before


@pytest.mark.parametrize('missing', ['directory', 'journal', 'anchor'])
def test_preview_does_not_create_missing_files(pool_cli, missing):
    budget, _, _ = pool_cli
    path = {'directory': budget.root, 'journal': budget.path, 'anchor': parent.HK_ANCHOR}[missing]
    path.rename(path.with_suffix('.absent'))
    with pytest.raises(BudgetUnknown, match='existing_unique_HK_journal_and_control_required'):
        manual_test_allocations.main()
    assert not path.exists()


def test_preview_cannot_create_sqlite_sidecars(pool_cli):
    budget, _, _ = pool_cli
    with budget.connect() as db:
        assert db.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
    before = set(budget.root.iterdir())
    with pytest.raises(BudgetUnknown, match='rollback_journal'):
        manual_test_allocations.main()
    assert set(budget.root.iterdir()) == before


@pytest.mark.parametrize('field', ['ledger_id', 'attempts_sha256', 'sublimits_sha256', 'state'])
def test_preview_refuses_anchor_drift(pool_cli, field):
    budget, _, _ = pool_cli
    anchor = json.loads(parent.HK_ANCHOR.read_bytes())
    anchor[field] = 'stale'
    parent.HK_ANCHOR.write_text(json.dumps(anchor))
    before = budget.path.read_bytes(), parent.HK_ANCHOR.read_bytes()
    with pytest.raises(BudgetUnknown, match='non-restored'):
        manual_test_allocations.main()
    assert (budget.path.read_bytes(), parent.HK_ANCHOR.read_bytes()) == before


def test_preview_refuses_expired_demo_and_wrong_producer(pool_cli, monkeypatch):
    budget, _, _ = pool_cli
    with monkeypatch.context() as clock:
        clock.setattr(parent, 'DEMO_DEADLINE', datetime(2000, 1, 1, tzinfo=timezone.utc))
        with pytest.raises(BudgetUnknown, match='authorization expired'):
            manual_test_allocations.main()
    with budget.connect() as db:
        db.execute('UPDATE producer SET identity=?', (parent.MAC_PRODUCER,))
    with pytest.raises(BudgetUnknown, match='original producer is read only'):
        manual_test_allocations.main()


def test_pool_manifest_adds_only_the_twenty_approved_scopes(pool_cli, monkeypatch, capsys):
    from cj_agent.run_unknown import site_of

    budget, original, manifest = pool_cli
    version = 'G2C-signin-pool-allocation.1'
    before = state(budget)
    anchor_before = parent.HK_ANCHOR.read_bytes()
    scope = scope_for(ISSUER, POOL[0])
    with pytest.raises(BudgetUnknown) as failure:
        budget.begin(operation_id(scope), 'model', b'blocked synthetic request')
    assert site_of(failure.value.args[0]) == '83c781087eb7'
    assert state(budget) == before

    for extra, missing, added in (([], 20, 0), (['--apply'], 20, 20), ([], 0, 0), (['--apply'], 0, 0)):
        monkeypatch.setattr('sys.argv', ['operator', str(manifest), *extra])
        manual_test_allocations.main()
        assert json.loads(capsys.readouterr().out) == dict(
            version=version, line='A', requested=20, existing_before=20-missing,
            unbound_before=missing, added=added, applied=bool(extra))
        if missing and not added:
            assert state(budget) == before
            assert parent.HK_ANCHOR.read_bytes() == anchor_before
        assert state(budget)[:2] == before[:2]
        with budget.connect() as db:
            anchor = budget.require_producer(db)
            assert anchor['ledger_id'] == original.ledger_id
            assert anchor['sublimits_sha256'] == snapshot(db)
    assert set(state(budget)[2]) == set(before[2]) | {(scope_hash(scope_for(ISSUER, s)), 'A') for s in POOL}
    with pytest.raises(BudgetUnknown, match='no line allocation'):
        budget.begin(operation_id(scope_for(ISSUER, NEW)), 'model', b'unrelated owner')
    attempt = operation_id(scope)
    budget.begin(attempt, 'model', b'new synthetic request')
    with budget.connect() as db:
        assert db.execute('SELECT line FROM attempt_sublimit WHERE attempt_id=?', (attempt,)).fetchone() == ('A',)
        assert db.execute('SELECT state FROM attempt WHERE id=?', ('retained-original',)).fetchone() == ('INTENT',)


@pytest.mark.parametrize('scenario', [
    'absent', 'malformed', 'outside-demo', 'outside-pool', 'duplicate', 'wrong-line', 'too-many', 'short-code',
])
def test_pool_rejects_the_whole_batch(tmp_path, monkeypatch, scenario):
    from deploy.hk import plugin_roster

    budget = prepared(tmp_path)
    before = state(budget)
    roster = POOL.copy()
    subjects = POOL.copy()
    if scenario == 'absent':
        roster = []
    elif scenario == 'malformed':
        roster.append('invalid')
    elif scenario == 'outside-pool':
        subjects.append(NEW)
    elif scenario == 'duplicate':
        subjects.append(POOL[0])
    elif scenario == 'wrong-line':
        roster.append(EXPERIMENT)
        subjects.append(EXPERIMENT)
    elif scenario == 'too-many':
        subjects = roster = [f'm4-synthetic-demo-formal{n:06d}' for n in range(51)]
    elif scenario == 'short-code':
        monkeypatch.setattr(plugin_roster, 'SHORT_CODE_SUBJECTS', {POOL[-1]})
    invited = set(roster) | set(subjects)
    if scenario == 'outside-demo':
        invited.remove(POOL[-1])
    monkeypatch.setenv('CJ_SIGNIN_POOL_SUBJECTS_JSON', json.dumps(roster))
    with pytest.raises(BudgetUnknown if scenario == 'wrong-line' else ValueError):
        manual_test_allocations.allocate_signin_pool(budget, subjects, invited, apply=True)
    assert state(budget) == before


def test_manual_manifest_still_rejects_nonhex_pool_names(tmp_path, monkeypatch):
    budget = prepared(tmp_path)
    before = state(budget)
    monkeypatch.setenv('CJ_SIGNIN_POOL_SUBJECTS_JSON', json.dumps(POOL))
    with pytest.raises(ValueError, match='explicit_admitted_unique_manual_test_subjects_required'):
        allocate_manual_tests(budget, POOL, set(POOL), apply=True)
    assert state(budget) == before


def test_concurrent_pool_appends_preserve_one_original_anchor(tmp_path, monkeypatch):
    budget, _ = adopted_budget(tmp_path, monkeypatch)
    before = state(budget)
    monkeypatch.setenv('CJ_SIGNIN_POOL_SUBJECTS_JSON', json.dumps(POOL))
    barrier = Barrier(2)

    def append():
        barrier.wait(timeout=10)
        return manual_test_allocations.allocate_signin_pool(budget, POOL, set(POOL), apply=True)['added']

    with ThreadPoolExecutor(max_workers=2) as executor:
        pending = [executor.submit(append) for _ in range(2)]
        assert sorted(f.result() for f in pending) == [0, 20]
    assert state(budget)[:2] == before[:2]
    with budget.connect() as db:
        assert budget.require_producer(db)['sublimits_sha256'] == snapshot(db)


def test_apply_must_be_explicit(monkeypatch):
    monkeypatch.setattr('sys.argv', ['operator', 'unused', '--a'])
    with pytest.raises(SystemExit) as exit_info:
        manual_test_allocations.main()
    assert exit_info.value.code == 2
