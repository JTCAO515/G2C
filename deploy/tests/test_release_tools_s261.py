"""Exercise both stage profiles with local synthetic evidence and an in-memory operator."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
from datetime import datetime

import pytest


STAGE = Path(__file__).parents[1] / 'release-tools/s-build53-batch-stage.py'
S25_1 = '88ee21d496e924646c2bf73fdfa00e37ed7d6b7f'
P = '827ec5dd000541941faaf00e2b8c4c83f13a6c2e'
S26_IMAGE = 'sha256:f86534e119cc86183e872d55b2913297f3fe674f7ca1ab6a3f38dc1e18a9419f'
S = 'a' * 40
IMAGE = 'sha256:' + 'b' * 64
RUN = 'b-smoke-20261118-90'
BASE = '06160be583e8922613934a6a927a312932270d38'
OFFER = 'backend/cj_api/lio_allergy_offer.py'
BUDGET = 'deploy/hk/manual_test_allocations.py'


@pytest.fixture
def stage(tmp_path, monkeypatch):
    main = runpy.run_path(str(STAGE))['main']
    state = {'head': S, 'history': [S], 'changes': ['M\t' + OFFER, 'M\t' + BUDGET],
             'saved': {}, 'uploaded': {}, 'calls': []}

    def git(args, **kwargs):
        if args == ['git', 'rev-parse', 'HEAD']:
            return state['head']
        if args == ['git', 'rev-list', '--first-parent', BASE + '..origin/main']:
            return '\n'.join(state['history'])
        if args == ['git', 'diff', '--name-status', '--no-renames', BASE, S]:
            return '\n'.join(state['changes'])
        raise AssertionError(args)

    def driver():
        state['calls'].append(sys.argv[1:])
        state['binding'] = tuple(driver.__globals__[key] for key in ('OLD', 'OLD_IMAGE', 'NEW', 'NEW_IMAGE'))
        return 0

    # Restore the operator bindings after exercising the real stage entry point.
    for name in ('OLD', 'OLD_IMAGE', 'NEW', 'NEW_IMAGE', 'WORKTREE', 'GATE_WORKTREE'):
        monkeypatch.setitem(driver.__globals__, name, None)
    ops = dict(ROOT='/synthetic', main=driver, save=state['saved'].__setitem__,
               safe_upload=state['uploaded'].__setitem__)
    monkeypatch.setattr(runpy, 'run_path', lambda _: ops)
    monkeypatch.setattr(subprocess, 'check_output', git)
    monkeypatch.setitem(main.__globals__, 'STATE', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['stage', '--s26-1', 'write-gate', S, P, RUN])
    for revision, image in ((P, S26_IMAGE), (S, IMAGE), (S25_1, 'sha256:' + 'c' * 64)):
        prefix = 'release-20261119-' + revision[:8]
        proof = dict(schema=72 if revision == S25_1 else 76, c0='exact', uid=10001)
        local = dict(source=revision, image=image, primary=dict(source=revision, pr_number=1), related=[], local=proof)
        remote = dict(source=revision, image=image, local_image=image, config_equal=True, layers_equal=True)
        for suffix, obj in (('evidence.json', local), ('hk-identity.json', remote), ('image-proof.stdout', proof)):
            (tmp_path / (prefix + '-' + suffix)).write_text(json.dumps(obj))
    return main, state


def empty(state):
    assert not state['saved'] and not state['uploaded'] and not state['calls']


@pytest.mark.parametrize('phase', ['stage-permanent', 'write-gate', 'readback'])
def test_old_predecessor_cannot_authorize_an_application_source(stage, phase):
    main, state = stage
    sys.argv[:] = ['stage', phase, S, S25_1, RUN]
    with pytest.raises(SystemExit, match='S26 target'):
        main()
    empty(state)


def test_old_gate_rejects_substituted_primary_source(stage, tmp_path):
    main, state = stage
    state['head'] = P
    sys.argv[:] = ['stage', 'write-gate', P, S25_1, RUN]
    path = tmp_path / ('release-20261119-' + P[:8] + '-evidence.json')
    local = json.loads(path.read_bytes())
    local['primary']['source'] = S
    path.write_text(json.dumps(local))
    with pytest.raises(SystemExit, match='primary'):
        main()
    empty(state)


def test_application_gate_binds_exact_images_and_authority(stage, tmp_path):
    main, state = stage
    state['changes'].append('M\tdeploy/tests/test_release_tools_step76.py')
    assert main() == 0
    raw, = state['saved'].values()
    assert list(state['uploaded'].values()) == [raw]
    gate = json.loads(raw)
    assert (gate['source'], gate['previous_source']) == (S, P)
    assert (gate['image_id'], gate['previous_image_id']) == (IMAGE, S26_IMAGE)
    assert gate['authority'] == 'JT 2026-12-21 Build 102 HK Beta S26.1, #3451 and #3436'
    assert 'application only' in gate['reason'] and 'schema 76' in gate['reason']
    assert gate['source_bytes_equal'] and gate['imported_source_bytes_equal']
    assert gate['hk_image_proof_sha256'] == hashlib.sha256(
        (tmp_path / ('release-20261119-' + S[:8] + '-image-proof.stdout')).read_bytes()).hexdigest()
    assert (datetime.fromisoformat(gate['ends_at']) - datetime.fromisoformat(gate['starts_at'])).total_seconds() == 1740


@pytest.mark.parametrize('phase', ['stage-permanent', 'readback'])
def test_application_driver(stage, phase):
    main, state = stage
    sys.argv[2] = phase
    assert main() == 0
    assert state['calls'] == [[RUN, phase] + (['--release-head', S] if phase == 'stage-permanent' else [])]
    assert state['binding'] == (P, S26_IMAGE, S, IMAGE)
    assert not state['saved'] and not state['uploaded']


@pytest.mark.parametrize('change', ['legacy', 'predecessor', 'foreign', 'unmerged', 'migration',
                                    'partial', 'removed', 'run', 'early_run', 'authority', 'head'])
def test_wrong_route_refused_before_operator(stage, change):
    main, state = stage
    if change == 'legacy':
        del sys.argv[1]
    elif change == 'predecessor':
        sys.argv[4] = '88ee21d496e924646c2bf73fdfa00e37ed7d6b7f'
    elif change == 'foreign':
        sys.argv[4] = 'd' * 40
    elif change == 'unmerged':
        state['history'] = []
    elif change == 'migration':
        state['changes'].append('M\tbackend/migrations/manifest.json')
    elif change == 'partial':
        state['changes'].pop()
    elif change == 'removed':
        state['changes'][0] = 'D\t' + OFFER
    elif change == 'run':
        sys.argv[5] = 'b-smoke-20261118-100'
    elif change == 'early_run':
        sys.argv[5] = 'b-smoke-20261118-29'
    elif change == 'authority':
        sys.argv.append('--authority=custom')
    elif change == 'head':
        state['head'] = P
    with pytest.raises((SystemExit, AssertionError, ValueError)):
        main()
    empty(state)


@pytest.mark.parametrize('revision', [P, S])
@pytest.mark.parametrize('change', ['schema', 'c0', 'primary', 'config', 'layers', 'id'])
def test_rejects_mismatched_proof(stage, tmp_path, revision, change):
    main, state = stage
    prefix = 'release-20261119-' + revision[:8]
    local = tmp_path / (prefix + '-evidence.json')
    remote = tmp_path / (prefix + '-hk-identity.json')
    if change in ('schema', 'c0', 'primary'):
        data = json.loads(local.read_bytes())
        if change == 'primary':
            data['primary']['source'] = 'e' * 40
        else:
            data['local'][change] = 75 if change == 'schema' else 'stale'
            (tmp_path / (prefix + '-image-proof.stdout')).write_text(json.dumps(data['local']))
        local.write_text(json.dumps(data))
    else:
        data = json.loads(remote.read_bytes())
        if change == 'id':
            data['image'] = IMAGE if revision == P else S26_IMAGE
        else:
            data[change + '_equal'] = False
        remote.write_text(json.dumps(data))
    with pytest.raises((SystemExit, AssertionError, ValueError)):
        main()
    empty(state)
