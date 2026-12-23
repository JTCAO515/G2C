"""Exercise the S27.2 app-only stage route with local synthetic evidence and an in-memory operator."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


STAGE = Path(__file__).parents[1] / 'release-tools/s-build53-batch-stage.py'
S26 = '827ec5dd000541941faaf00e2b8c4c83f13a6c2e'
S26_IMAGE = 'sha256:f86534e119cc86183e872d55b2913297f3fe674f7ca1ab6a3f38dc1e18a9419f'
S27 = '3cfd83eea76c825b3e5323bffae64789d8aa4141'
S27_IMAGE = 'sha256:cb0cfe62a092e7630cda26de8309ccc8c4b9081163eafd35555cf39c777a6ab0'
P = '4091e65f7f131573dfca5e9edfe4c1dbd2b6d9a2'
S27_1_IMAGE = 'sha256:47bddb14a411b505114bc9bb7e03bb7b428f7a97ee20ebc38685c8b5c2fb76c1'
S = 'a696e232129c642af0d0f8a8ff35bf3d3978115e'
IMAGE = 'sha256:' + 'b' * 64
RUN = 'b-smoke-20261118-91'
REQUIRED = [
    'M\tbackend/cj_api/lio_harness/turn.py',
    'M\tdeploy/hk/hot_switches.py',
    'M\tdeploy/hk/backup.py',
    'M\tbackend/message/cj_message/lio_safety.py',
    'M\tbackend/runtime_adapter/c0.source.json',
]
OTHER_CHANGES = [
    'M\tbackend/auth/cj_auth/formal_signin.py',
    'M\tbackend/trace/cj_trace/redact.py',
    'M\tdeploy/hk/checkpoint.py',
    'M\tdeploy/hk/ops_alerts.py',
    'M\tREADME.md',
]


def write_evidence(tmp_path, revision, image, schema):
    prefix = 'release-20261119-' + revision[:8]
    proof = dict(schema=schema, c0='exact', uid=10001)
    local = dict(source=revision, image=image, primary=dict(source=revision, pr_number=3559), related=[], local=proof)
    remote = dict(source=revision, image=image, local_image=image, config_equal=True, layers_equal=True)
    for suffix, obj in (('evidence.json', local), ('hk-identity.json', remote), ('image-proof.stdout', proof)):
        (tmp_path / (prefix + '-' + suffix)).write_text(json.dumps(obj))


@pytest.fixture
def stage(tmp_path, monkeypatch):
    main = runpy.run_path(str(STAGE))['main']
    state = {'head': S, 'history': [S], 'changes': list(REQUIRED),
             'saved': {}, 'uploaded': {}, 'calls': []}

    def git(args, **kwargs):
        if args == ['git', 'rev-parse', 'HEAD']:
            return state['head']
        if args == ['git', 'rev-list', '--first-parent', P + '..origin/main']:
            return '\n'.join(state['history'])
        if args == ['git', 'diff', '--name-status', '--no-renames', P, S, '--', 'backend/migrations/']:
            return '\n'.join(line for line in state['changes'] if line.split('\t', 1)[1].startswith('backend/migrations/'))
        if args == ['git', 'diff', '--name-status', '--no-renames', P, S]:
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
    monkeypatch.setattr(sys, 'argv', ['stage', '--s27-2', 'write-gate', S, P, RUN])
    for revision, image, schema in (
        (P, S27_1_IMAGE, 77),
        (S, IMAGE, 77),
        (S27, S27_IMAGE, 77),
        (S26, S26_IMAGE, 76),
    ):
        write_evidence(tmp_path, revision, image, schema)
    return main, state


def empty(state):
    assert not state['saved'] and not state['uploaded'] and not state['calls']


def test_application_gate_binds_exact_images_and_authority(stage, tmp_path):
    main, state = stage
    state['changes'].extend(OTHER_CHANGES)
    assert main() == 0
    raw, = state['saved'].values()
    assert list(state['uploaded'].values()) == [raw]
    gate = json.loads(raw)
    assert (gate['source'], gate['previous_source']) == (S, P)
    assert (gate['image_id'], gate['previous_image_id']) == (IMAGE, S27_1_IMAGE)
    assert gate['authority'] == 'JT 2026-12-23 Build 105 + HK Beta S27.2 upgrade'
    assert gate['reason'] == (
        'HK Beta S27.2 application only, schema 77, HARNESS btree chunking (#3546), '
        'auth/checkpoint/redact (#3549), hot-switch validators & backup/alerts (#3548), '
        '7-lang e2e & fail-closed safety (#3558)'
    )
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
    assert state['binding'] == (P, S27_1_IMAGE, S, IMAGE)
    assert not state['saved'] and not state['uploaded']


@pytest.mark.parametrize('change', ['legacy', 'wrong_source', 's27_predecessor', 's26_predecessor', 'foreign',
                                    'unmerged', 'migration', 'migration_added', 'partial', 'removed', 'run',
                                    'early_run', 'authority', 'head', 'same_image', 'bad_image'])
def test_wrong_route_refused_before_operator(stage, tmp_path, change):
    main, state = stage
    if change == 'legacy':
        del sys.argv[1]
    elif change == 'wrong_source':
        other = 'a' * 40
        state['head'] = other
        sys.argv[3] = other
    elif change == 's27_predecessor':
        sys.argv[4] = S27
    elif change == 's26_predecessor':
        sys.argv[4] = S26
    elif change == 'foreign':
        sys.argv[4] = 'd' * 40
    elif change == 'unmerged':
        state['history'] = []
    elif change == 'migration':
        state['changes'].append('M\tbackend/migrations/manifest.json')
    elif change == 'migration_added':
        state['changes'].append('A\tbackend/migrations/0078_unexpected.sql')
    elif change == 'partial':
        state['changes'].pop()
    elif change == 'removed':
        state['changes'][0] = 'D\t' + REQUIRED[0].split('\t', 1)[1]
    elif change == 'run':
        sys.argv[5] = 'b-smoke-20261118-100'
    elif change == 'early_run':
        sys.argv[5] = 'b-smoke-20261118-29'
    elif change == 'authority':
        sys.argv.append('--authority=custom')
    elif change == 'head':
        state['head'] = P
    elif change in ('same_image', 'bad_image'):
        bad = S27_1_IMAGE if change == 'same_image' else 'sha256:not-a-digest'
        prefix = 'release-20261119-' + S[:8]
        for suffix in ('evidence.json', 'hk-identity.json'):
            path = tmp_path / (prefix + '-' + suffix)
            data = json.loads(path.read_bytes())
            data['image'] = bad
            if suffix == 'hk-identity.json':
                data['local_image'] = bad
            path.write_text(json.dumps(data))
    with pytest.raises((SystemExit, AssertionError, ValueError)):
        main()
    empty(state)


@pytest.mark.parametrize('revision', [P, S])
@pytest.mark.parametrize('change', ['schema_76', 'schema_78', 'c0', 'primary', 'config', 'layers', 'id'])
def test_rejects_mismatched_proof(stage, tmp_path, revision, change):
    main, state = stage
    prefix = 'release-20261119-' + revision[:8]
    local = tmp_path / (prefix + '-evidence.json')
    remote = tmp_path / (prefix + '-hk-identity.json')
    if change in ('schema_76', 'schema_78', 'c0', 'primary'):
        data = json.loads(local.read_bytes())
        if change == 'primary':
            data['primary']['source'] = 'e' * 40
        elif change == 'schema_76':
            data['local']['schema'] = 76
            (tmp_path / (prefix + '-image-proof.stdout')).write_text(json.dumps(data['local']))
        elif change == 'schema_78':
            data['local']['schema'] = 78
            (tmp_path / (prefix + '-image-proof.stdout')).write_text(json.dumps(data['local']))
        else:
            data['local']['c0'] = 'stale'
            (tmp_path / (prefix + '-image-proof.stdout')).write_text(json.dumps(data['local']))
        local.write_text(json.dumps(data))
    else:
        data = json.loads(remote.read_bytes())
        if change == 'id':
            data['image'] = IMAGE if revision == P else S27_1_IMAGE
        else:
            data[change + '_equal'] = False
        remote.write_text(json.dumps(data))
    with pytest.raises((SystemExit, AssertionError, ValueError)):
        main()
    empty(state)


@pytest.mark.parametrize('flag,prev,expected_msg', [
    ('--s27-1', P, 'S27.1 requires the reviewed S27 predecessor'),
    ('--s26-1', P, 'S26.1 requires the reviewed S26 predecessor'),
])
def test_prior_app_modes_reject_s271_predecessor(stage, flag, prev, expected_msg):
    main, state = stage
    sys.argv[:] = ['stage', flag, 'write-gate', S, prev, RUN]
    with pytest.raises(SystemExit, match=expected_msg):
        main()
    empty(state)
