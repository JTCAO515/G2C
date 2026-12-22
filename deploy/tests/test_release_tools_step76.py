"""S26 host and gate tests. No SSH, containers, real state, or release actions."""
import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy.tests import test_release_tools_step72 as s25


TOOLS = s25.ROOT / 'deploy/release-tools'
# S27 replaced the entry points. Run the unmodified S26 assertions on the
# exact, released 72 -> 76 implementation rather than teaching them a new target.
S26_SOURCE = '4b313afe6edf6641d4b04208b70b9e613057a077'


def at_s26(name):
    return subprocess.check_output(['git', 'show', S26_SOURCE + ':' + name], cwd=s25.ROOT, text=True)


def at_s26_bytes(name):
    return subprocess.check_output(['git', 'show', S26_SOURCE + ':' + name], cwd=s25.ROOT)


GATE = at_s26('deploy/release-tools/step-gate.sh')
PROGRAM = at_s26('deploy/release-tools/step-release-program.py')
DIRECTORY = 'probes/step76-release-20261221'
AUDIT = dict(reviews='synthetic', hk_verify='synthetic', range_check='synthetic',
             source_ci='s54-release-verify.py local release-20261119-aaaaaaaa-evidence.json sha256=' + '0' * 64)


def program():
    namespace = {'__name__': 'step_release_program', '__file__': str(s25.PROGRAM_PATH)}
    exec(compile(PROGRAM, str(s25.PROGRAM_PATH), 'exec'), namespace)
    return namespace


def test_all_original_readbacks_and_the_exact_three_changes():
    m = program()
    old = s25.program()['READBACK']
    assert len(old) == 37 and old == m['READBACK_72']
    current = m['READBACK']
    assert len(current) == 44 and current.keys() >= old.keys()
    assert {q for q in old if old[q] != current[q]} == {
        m['PROFILE_COLUMNS'], m['PROFILE_CHECKS'], m['ITEM_CHECKS']}
    assert current[m['PROFILE_CHECKS']] == [[7, True]]
    assert current[m['PROFILE_COLUMNS']] == [[role, privilege, 'avatar_id,' + columns]
                                           for role, privilege, columns in old[m['PROFILE_COLUMNS']]]
    assert current[m['ITEM_CHECKS']] == sorted(old[m['ITEM_CHECKS']] + [
        ['cj_memory_item', 'cj_memory_item_me_changed_at_check', True]])
    for name in ('checks', 'columns', 'grants', 'RLS', 'index', 'functions', 'triggers'):
        assert sum(f'/* S26 {name} */' in q for q in current) == 1
    assert sorted(m['SOURCE_CONTAINS'].values()) == sorted([
        *s25.program()['SOURCE_CONTAINS'].values(),
        '5c2a18cbfe9f81a61a6939591ccda2ede2494652', '52d696d20a01308add2bd64efab8087f5b81bb3c',
        '00ad16788b2d6b2fd1f7b96d0520f7b04f9a2a05', 'c6574b85c99957ce2f223cc8bf5243d5f289a8c4'])
    assert all(len(sha) == 40 for sha in m['SOURCE_CONTAINS'].values())


def test_source_and_operator_are_pinned_before_any_stop():
    m = program()
    manifest = at_s26_bytes('backend/migrations/manifest.json')
    assert hashlib.sha256(manifest).hexdigest() == m['MANIFEST_SHA256']
    migrations = json.loads(manifest)['migrations']
    assert [entry['version'] for entry in migrations] == list(range(1, 77))
    pins = {row[k]: row[digest] for row in migrations[-4:]
            for k, digest in [('file', 'sha256'), ('down', 'down_sha256')]}
    assert len(pins) == 8 and m['MIGRATION_SHA256'] == pins
    for name, digest in pins.items():
        assert hashlib.sha256(at_s26_bytes(name)).hexdigest() == digest
    assert m['MANIFEST_SHA256'] in m['MIGRATION_PROGRAM'] and 'migrate.load()' in m['MIGRATION_PROGRAM']
    assert m['CHAIN_EXPECTED'] == [72, [73, 74, 75, 76]]
    assert 'schema_chain.signed_anchors(76)==[60,61,62,63,67,71,72,76]' in m['QUALIFY']
    assert 'schema_chain.CHAIN_FROM=={59:55,67:63,71:67,76:72}' in m['QUALIFY']
    assert 'range(73,76)' in m['QUALIFY'] and 'range(73,77)' in m['EXPECT']
    assert "marker['lineage']==prior['lineage']" in m['QUALIFY']
    for key in ('EXPECT', 'QUALIFY'):
        assert 'READ COMMITTED READ ONLY' in m[key]
        assert repr(m['CLEANUP_IDLE']) in m[key]
        compile(m[key], key, 'exec')
    for key in ('MIGRATION_PROGRAM', 'QUALIFY_NAMES_PROGRAM', 'CHAIN_PROGRAM', 'POOL_COUNT'):
        compile(m[key], key, 'exec')
    assert [len(counts) for counts in m['EMPTY_ROLLBACK'].values()] == [2, 2, 1, 1]
    assert 'demo_schema.rollback_step_rows(db,76)==' + repr(m['EMPTY_ROLLBACK']) in m['QUALIFY']
    assert m['NEW_TABLES'] == ()
    added = {'public.cj_message_receipt': 'lio_muted_reminder_kinds', 'public.cj_traveler_profile': 'avatar_id',
             'public.cj_memory_item': 'me_changed_at', 'public.cj_memory_scope': 'memory_updated_at'}
    assert m['ADDED_COLUMNS'] == {t: ((c,), f'{c} IS NULL') for t, c in added.items()}
    for table, column in added.items():
        assert f'FROM {table} WHERE ({column} IS NULL) IS NOT TRUE' in m['QUALIFY']
    snapshot = m['snapshot_program']()
    assert 'REPEATABLE READ READ ONLY' in snapshot and 'set(added)<=set(tables)' in snapshot
    assert 'updated_at' not in snapshot.replace('memory_updated_at', '') and 'message_scope' not in snapshot


def test_gate_checks_source_ci_and_recovery_before_contact():
    for name in ('step-gate.sh', 'step-ledger.sh'):
        subprocess.run(['bash' if name == 'step-gate.sh' else 'sh', '-n', str(TOOLS / name)], check=True)
    first_contact = GATE.index('timeout 30 "${SSH[@]}"')
    for guard in ('step76-release-2026MMDD', 'S26 list must have 8 merges', '[[ $FIRST == 1 ]]',
                  'AUDIT_SOURCE_CI=$(', 'CHAIN_BLOB=', '"$FIXED_BY" "$SOURCE"', '"$OLD" "$SOURCE"',
                  '"$SOURCE:deploy/release-tools/step-release-program.py"', 'check-erasure-recover-pins.py" --commit'):
        assert GATE.index(guard) < first_contact
    assert 'SOURCE=FILL_40_HEX OLD=FILL_40_HEX OLD_OPERATOR=FILL_40_HEX' in GATE
    assert 'switches/switches.env' in program()['FILES'] and 'switches/switches.env' in GATE
    assert 'if closed:command(base+' in PROGRAM
    assert "if after!=original:raise" in PROGRAM


@pytest.mark.parametrize('result', [0, 7])
def test_ledger_preserves_the_export_exit_status_even_with_complete_json(result):
    proof = dict(global_pending=0, global_active=0, ledger=dict(count=0, sha256='1' * 64),
                 background_states={}, memory_states={})
    # No executable named docker is looked up. Keep the private output out of the report on failure.
    shell = 'docker() { echo \'' + json.dumps(proof) + '\'; return ' + str(result) + '; }\n. "$0"'
    done = subprocess.run(['/bin/sh', '-c', shell, str(TOOLS / 'step-ledger.sh'), 'sha256:' + 'a'*64],
                          capture_output=True, text=True)
    assert done.returncode == result
    if result:
        assert not done.stdout
    else:
        assert json.loads(done.stdout) == proof


class Docker(s25.Docker):
    def __call__(self, arguments):
        if arguments[:2] == ['docker', 'run']:
            text = arguments[-1]
            if 'checkpoint.export(' in text:
                self.calls.append(arguments)
                return json.dumps(dict(schema=list(range(1, 73)), dump_sha256='0' * 64, lineage='x')).encode()
            if 'demo_schema.upgrade(' in text:
                self.calls.append(arguments)
                return b'PASS exact additive 76 with original deletion fences and new signed local backup base\n'
        return super().__call__(arguments)


def start(tmp_path, *, answers=None, apply=True, **fields):
    m = program()
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / 'step-release-program.py'
    path.write_text(PROGRAM)
    m['__file__'] = str(path)
    root, gate = s25.host(tmp_path, m, DIRECTORY, **dict({'audit': AUDIT}, **fields))
    default = dict(CHAIN_PROGRAM=b'[72,[73,74,75,76]]', versions=b'76', QUALIFY=b'SCHEMA76_QUALIFIED\n')
    docker = Docker(m, (20, 20, 20), {**default, **(answers or {})})
    m['ROOT'] = root
    m['command'] = docker
    m['subprocess'] = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(stdout='inactive\n'), PIPE=None)
    return m, docker, [str(gate)] + (['--apply'] if apply else [])


def test_preflight_on_72_is_read_only(tmp_path, capsys):
    m, docker, args = start(tmp_path, apply=False)
    m['main'](args)
    assert json.loads(capsys.readouterr().out)['stage'] == 'STEP76_PREFLIGHT_PASS'
    assert not s25.stopped(docker)
    assert not (Path(args[0]).parent / 'intent.json').exists()


@pytest.mark.parametrize('wrong', [
    {'source_contains': s25.program()['SOURCE_CONTAINS']}, {'source_contains': {}},
    {'independent_review_approved': 'yes'}, {'audit': {}}, {'audit': dict(AUDIT, reviews='FILL')},
    {'audit': dict(AUDIT, source_ci=AUDIT['source_ci'].replace('aaaaaaaa', 'bbbbbbbb'))},
    {'ledger': dict(count=True, sha256='0'*64)}, {'ledger': dict(count=1, sha256='invalid')},
    {'image_id': 'sha256:FILL'}, {'source': 'FILL_40_HEX'}, {'previous_source': s25.SOURCE},
])
def test_unbound_or_stale_gate_is_rejected(tmp_path, wrong):
    m, docker, args = start(tmp_path, **wrong)
    with pytest.raises(ValueError):
        m['main'](args)
    assert docker.calls == []


@pytest.mark.parametrize('wrong', [
    {'versions': b'72'}, {'versions': b'77'}, {'CHAIN_PROGRAM': b'[null,[76]]'},
    {'CHAIN_PROGRAM': b'[71,[72,73,74,75,76]]'}, {'CHAIN_PROGRAM': b'[72,[73,75,76]]'},
    {'MIGRATION_PROGRAM': b'{}'}, {'QUALIFY_NAMES_PROGRAM': b'["rollback_step_rows"]'},
    {'EXPECT': b'{}'},
])
def test_preflight_rejects_wrong_operator_or_catalog(tmp_path, wrong):
    m, docker, args = start(tmp_path, answers=wrong)
    with pytest.raises(ValueError):
        m['main'](args)
    assert docker.calls and not s25.stopped(docker)


def test_no_previous_qualification_can_start_a_new_image(tmp_path):
    m, docker, args = start(tmp_path, answers={'QUALIFY': b'SCHEMA72_QUALIFIED\n'})
    with pytest.raises(ValueError, match='schema76 qualification required'):
        m['main'](args)
    assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']
    assert not (Path(args[0]).parent / 'selector.before.json').exists()
    assert not (Path(args[0]).parent / 'result.json').exists()


@pytest.mark.parametrize('worker_health', ['healthy', 'starting'])
def test_both_processes_and_backup_pin_must_be_ready(tmp_path, monkeypatch, worker_health):
    """A fake filesystem and fake subprocesses only. Never run compose or change file ownership."""
    m, docker, args = start(tmp_path)
    root = m['ROOT']
    previous = 'g2c-beta-operator:' + s25.OLD_OPERATOR + ' ' + s25.IMAGES['previous_operator_image_id'] + '\n'
    current = 'g2c-beta-operator:' + s25.SOURCE + ' ' + s25.IMAGES['operator_image_id'] + '\n'
    (root / 'backup.image').write_text(previous)
    monkeypatch.setattr(m['os'], 'chown', lambda *a: None)

    def read_pin(command, *, cwd, **kwargs):
        assert command == ['python3', '-B', str(root / 'deploy/hk/daily_backup_image.py')]
        assert Path(cwd) == root and (root / 'backup.image').read_text() == current
        return current.encode()

    def command(argv):
        if argv[:2] == ['docker', 'inspect'] and argv[2] in ('g2c-beta-api-1', 'g2c-beta-worker-1') and switched:
            status = 'healthy' if argv[2] == 'g2c-beta-api-1' else worker_health
            return json.dumps([dict(Image=s25.IMAGES['image_id'],
                                    State=dict(Running=True, Health=dict(Status=status)))]).encode()
        if argv[-4:] == ['-d', '--no-deps', 'api', 'worker']:
            assert (root / 'backup.image').read_text() == current
            switched.append(True)
        return docker(argv)

    switched = []
    m['command'] = command
    m['subprocess'].check_output = read_pin
    ticks = iter((0, 181))
    m['time'] = SimpleNamespace(monotonic=lambda: next(ticks))
    directory = Path(args[0]).parent
    if worker_health == 'healthy':
        m['main'](args)
        assert json.loads((directory / 'result.json').read_text())['stage'] == 'STEP76_CUTOVER_PASS'
    else:
        with pytest.raises(ValueError, match='readiness unknown'):
            m['main'](args)
        assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']
        assert not (directory / 'result.json').exists()
    assert switched == [True]
    assert (directory / 'backup.image.before').read_text() == previous
    assert s25.OLD in (directory / 'compose.before.env').read_text()
    assert s25.SOURCE in (root / 'compose.env').read_text()


def test_changed_hot_switch_file_refuses_before_any_stop(tmp_path):
    m, docker, args = start(tmp_path)
    (m['ROOT'] / 'switches/switches.env').write_text('synthetic drift')
    with pytest.raises(ValueError, match='original configuration changed'):
        m['main'](args)
    assert not docker.calls


def test_s26_forward_gate_binds_jt_authority_to_this_upgrade(tmp_path, monkeypatch):
    import runpy
    source, previous = "827ec5dd000541941faaf00e2b8c4c83f13a6c2e", "88ee21d496e924646c2bf73fdfa00e37ed7d6b7f"
    stage = runpy.run_path(str(TOOLS / 's-build53-batch-stage.py'))['main']
    saved, uploaded = {}, {}
    ops = dict(ROOT='/synthetic', save=saved.__setitem__, safe_upload=uploaded.__setitem__)
    monkeypatch.setattr(runpy, 'run_path', lambda _: ops)
    monkeypatch.setattr(stage.__globals__['subprocess'], 'check_output', lambda *a, **k: source)
    monkeypatch.setitem(stage.__globals__, 'STATE', tmp_path)
    monkeypatch.setitem(stage.__globals__, 'evidence', lambda sha: (
        dict(primary=dict(source=sha), related=[]), 'image-' + sha, 'f' * 64))
    monkeypatch.setattr(stage.__globals__['sys'], 'argv', ['stage', 'write-gate', source, previous, 'b-smoke-20261118-92'])
    argv = stage.__globals__['sys'].argv
    argv[3] = "b" * 40
    with pytest.raises(SystemExit, match='S25.1 predecessor'):
        stage()
    assert not saved and not uploaded
    argv[3] = previous
    assert stage() == 0
    raw, = saved.values()
    assert list(uploaded.values()) == [raw]
    gate = json.loads(raw)
    assert gate['previous_source'] == previous and gate['source'] == source
    assert gate['authority'] == 'JT 2026-12-21 Build 102 HK Beta S26, #3436/7902955122'
    assert '72 to 76' in gate['reason'] and 'smoke' in gate['reason']
    assert gate['source_bytes_equal'] and gate['imported_source_bytes_equal']
    parsed = stage.__globals__['datetime'].fromisoformat
    assert (parsed(gate['ends_at']) - parsed(gate['starts_at'])).total_seconds() == 29 * 60
