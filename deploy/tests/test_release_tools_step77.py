"""S27 (schema 76 -> 77 single step: 0077_i18n_7lang, Refs #1702) host, migration, and gate tests.
No SSH, containers, real state, or release actions."""
import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from deploy.hk import demo_schema, schema_chain
from deploy.tests import test_release_tools_step72 as s25
from deploy.tests import test_release_tools_step76 as s26


TOOLS = s25.ROOT / 'deploy/release-tools'
GATE = (TOOLS / 'step-gate.sh').read_text()
PROGRAM = s25.PROGRAM_PATH.read_text()
DIRECTORY = 'probes/step77-release-20261223'
# Migration 0078_commerce_core (Wave C1, #3628) is appended after S27 while step-release-program.py
# remains pinned to the S27 (76 -> 77) release manifest. Mirror test_release_tools_step76.py:
# verify S27's manifest pin against the exact S27 commit and confirm working-tree entries 1..77 are unchanged.
S27_SOURCE = '380bb37cf59568c9df0143aa8b7abb631e597fb1'


def at_s27_bytes(name):
    return subprocess.check_output(['git', 'show', S27_SOURCE + ':' + name], cwd=s25.ROOT)
AUDIT = dict(reviews='synthetic', hk_verify='synthetic', range_check='synthetic',
             source_ci='s54-release-verify.py local release-20261119-aaaaaaaa-evidence.json sha256=' + '0' * 64)
S27_NEW_MERGES = [
    '827ec5dd000541941faaf00e2b8c4c83f13a6c2e',  # #3449 S26 72-76 chain
    'faaa144b698f352da8322313a7fa782478cf6634',  # #3486 i18n p1 backend base
    '4b05ae52971bc9b1c7709cb02d3d7a04cfdc335a',  # #3509 i18n p3 harness api
    'ad3ca0bbf3bad16356ee497a777f64bea99c96ce',  # #3523 i18n p4 ci snapshots
]


def program():
    namespace = {'__name__': 'step_release_program', '__file__': str(s25.PROGRAM_PATH)}
    exec(compile(PROGRAM, str(s25.PROGRAM_PATH), 'exec'), namespace)
    return namespace


def test_all_s26_readbacks_retained_and_exact_s27_changes():
    m = program()
    old = s26.program()['READBACK']
    assert len(old) == 44 and old == m['READBACK_76']
    assert m['READBACK_72'] == s25.program()['READBACK']
    current = m['READBACK']
    assert len(current) == 50 and current.keys() >= old.keys()
    assert {q for q in old if old[q] != current[q]} == {m['PROFILE_COLUMNS'], m['PROFILE_CHECKS']}
    assert current[m['PROFILE_CHECKS']] == [[8, True]]
    assert current[m['PROFILE_COLUMNS']] == [
        [role, privilege, columns.replace('needs_other,preferred_name', 'needs_other,preferred_language,preferred_name')]
        for role, privilege, columns in old[m['PROFILE_COLUMNS']]
    ]
    for marker in ('/* S27 origin */', '/* S27 checks */', '/* S27 columns */',
                   '/* S27 grants */', '/* S27 RLS */', '/* S27 triggers */'):
        assert sum(marker in q for q in current) == 1, marker
    # DIALOGUE_ORIGIN_CHECK verifies 2 locales at 76 (in EXPECT) and 7 locales at 77 (in READBACK).
    origin76 = m['DIALOGUE_ORIGIN_76'][3]
    origin77 = m['DIALOGUE_ORIGIN_77'][3]
    assert "ARRAY['zh'::text, 'en'::text]" in origin76
    assert "ARRAY['zh'::text, 'en'::text, 'fr'::text, 'ja'::text, 'ru'::text, 'es'::text, 'ko'::text]" in origin77
    assert current[m['DIALOGUE_ORIGIN_CHECK']] == [m['DIALOGUE_ORIGIN_77']]
    assert repr(m['DIALOGUE_ORIGIN_76']) in m['EXPECT']
    # Verify SOURCE_CONTAINS keeps all 8 S26 SHAs plus the 4 S27 SHAs, all ancestors of origin/main.
    assert sorted(m['SOURCE_CONTAINS'].values()) == sorted([
        *s26.program()['SOURCE_CONTAINS'].values(),
        *S27_NEW_MERGES,
    ])
    assert len(m['SOURCE_CONTAINS']) == 12
    for sha in m['SOURCE_CONTAINS'].values():
        assert re.fullmatch('[0-9a-f]{40}', sha)
        assert subprocess.run(['git', '-C', str(s25.ROOT), 'merge-base', '--is-ancestor', sha, s26.S26_SOURCE]).returncode == 0


def test_source_single_step_and_operator_pins():
    m = program()
    assert (m['FROM'], m['TARGET']) == (76, 77)
    assert 77 not in schema_chain.CHAIN_FROM and schema_chain.chain_versions(77) == [77]
    assert demo_schema._supported(77) and demo_schema._previous(77) == list(range(1, 77))
    assert demo_schema.single_command(['--target', '77']) == ('target', 77)
    assert demo_schema.single_command(['--check-rollback', '77']) == ('check-rollback', 77)
    assert demo_schema.single_command(['--resume-schema77']) == ('resume-schema', 77)
    assert m['CHAIN_EXPECTED'] == [None, [77]]
    assert 'schema_chain.chain_versions(77)' in m['CHAIN_PROGRAM']

    manifest = at_s27_bytes('backend/migrations/manifest.json')
    assert hashlib.sha256(manifest).hexdigest() == m['MANIFEST_SHA256']
    migrations = json.loads(manifest)['migrations']
    assert [entry['version'] for entry in migrations] == list(range(1, 78))
    # Working-tree entries 1..77 remain byte-identical to S27.
    current_migrations = json.loads((s25.ROOT / 'backend/migrations/manifest.json').read_bytes())['migrations']
    assert current_migrations[:77] == migrations
    # Entries 1..76 remain byte-identical to S26.
    s26_migrations = json.loads(s26.at_s26_bytes('backend/migrations/manifest.json'))['migrations']
    assert migrations[:76] == s26_migrations
    entry77 = migrations[-1]
    assert entry77['version'] == 77 and entry77['name'] == 'i18n_7lang'
    pins = {entry77['file']: entry77['sha256'], entry77['down']: entry77['down_sha256']}
    assert m['MIGRATION_SHA256'] == pins
    for name, digest in pins.items():
        assert hashlib.sha256((s25.ROOT / name).read_bytes()).hexdigest() == digest
    assert m['MANIFEST_SHA256'] in m['MIGRATION_PROGRAM'] and 'migrate.load()' in m['MIGRATION_PROGRAM']

    assert 'schema_chain.signed_anchors(77)==[60,61,62,63,67,71,72,76,77]' in m['QUALIFY']
    assert 'schema_chain.CHAIN_FROM=={59:55,67:63,71:67,76:72}' in m['QUALIFY']
    assert 'range(77,77)' in m['QUALIFY'] and 'range(1,78)' in m['QUALIFY'] and 'range(1,77)' in m['EXPECT']
    assert "demo-schema77.json" in m['EXPECT']
    assert "marker['lineage']==prior['lineage']" in m['QUALIFY']
    for key in ('EXPECT', 'QUALIFY'):
        assert 'READ COMMITTED READ ONLY' in m[key]
        assert repr(m['CLEANUP_IDLE']) in m[key]
        compile(m[key], key, 'exec')
    for key in ('MIGRATION_PROGRAM', 'QUALIFY_NAMES_PROGRAM', 'CHAIN_PROGRAM', 'POOL_COUNT'):
        compile(m[key], key, 'exec')

    assert m['NEW_TABLES'] == ()
    assert m['ADDED_COLUMNS'] == {'public.cj_traveler_profile': (('preferred_language',), 'preferred_language IS NULL')}
    assert 'FROM public.cj_traveler_profile WHERE (preferred_language IS NULL) IS NOT TRUE' in m['QUALIFY']
    assert m['EXPECTED']['preferred_language_col'] == 0
    snapshot = m['snapshot_program']()
    assert 'REPEATABLE READ READ ONLY' in snapshot and 'set(added)<=set(tables)' in snapshot
    assert "'public.cj_traveler_profile': ['preferred_language']" in snapshot


def test_rollback_77_checks_both_retained_predicates_in_one_snapshot():
    m = program()
    assert demo_schema.rollback_tables(77) == ()
    retained = dict(demo_schema.ROLLBACK_RETAINED[77])
    assert list(retained) == [
        'cj_traveler_profile[preferred_language]',
        'cj_message_receipt[demo_dialogue_locale non-zh/en]',
    ]
    assert m['EMPTY_ROLLBACK'] == {77: dict.fromkeys(retained, 0)}
    assert 'demo_schema.rollback_step_rows(db,77)==' + repr(m['EMPTY_ROLLBACK']) in m['QUALIFY']
    down = (s25.ROOT / 'backend/migrations/down/0077_i18n_7lang.down.sql').read_text()
    assert 'WHERE preferred_language IS NOT NULL' in down
    assert "WHERE demo_dialogue_locale IS NOT NULL AND demo_dialogue_locale NOT IN ('zh','en')" in down
    assert "row_security_active('public.cj_traveler_profile')" in retained['cj_traveler_profile[preferred_language]']
    assert "row_security_active('public.cj_message_receipt')" in retained['cj_message_receipt[demo_dialogue_locale non-zh/en]']
    for query in retained.values():
        assert "current_setting('transaction_isolation') IN ('read committed','read uncommitted')" in query

    db = Mock()
    db.execute.return_value.fetchone.return_value = (0, 0)
    assert demo_schema.rollback_step_rows(db, 77) == {77: dict.fromkeys(retained, 0)}
    db.execute.assert_called_once()
    for values in ((1, 0), (0, 1)):
        db.reset_mock()
        db.execute.return_value.fetchone.return_value = values
        with pytest.raises(ValueError, match='rollback77_tables_hold_rows'):
            demo_schema.rollback_step_rows(db, 77)
        db.execute.assert_called_once()
    for values in ((None, 0), (0, None), None):
        db.reset_mock()
        db.execute.return_value.fetchone.return_value = values
        with pytest.raises(ValueError, match='requires_full_visibility_and_fresh_snapshot'):
            demo_schema.rollback_step_rows(db, 77)
        db.execute.assert_called_once()


def test_profile_columns_match_0072_0075_0077_migrations():
    m = program()
    up72 = (s25.ROOT / 'backend/migrations/0072_traveler_profile.sql').read_text()
    up75 = (s25.ROOT / 'backend/migrations/0075_traveler_avatar.sql').read_text()
    up77 = (s25.ROOT / 'backend/migrations/0077_i18n_7lang.sql').read_text()
    body = re.search(r'CREATE TABLE public\.cj_traveler_profile \((.*?)\n\);', up72, re.S)[1]
    base_cols = [line.split()[0] for line in body.splitlines() if line.strip() and not line.strip().startswith(
        ('--', 'AND', 'jsonb_typeof', 'PRIMARY', 'CHECK'))]
    cols = sorted(base_cols + ['avatar_id', 'preferred_language'])
    updates = sorted(
        re.search(r'GRANT UPDATE\(([^)]*)\) ON public\.cj_traveler_profile', up72)[1].split(',')
        + re.search(r'GRANT UPDATE\(([^)]*)\) ON public\.cj_traveler_profile', up75)[1].split(',')
        + re.search(r'GRANT UPDATE\(([^)]*)\) ON public\.cj_traveler_profile', up77)[1].split(',')
    )
    assert 'scope' not in updates
    assert m['READBACK'][m['PROFILE_COLUMNS']] == [
        ['cj_m1_runtime', 'INSERT', ','.join(cols)],
        ['cj_m1_runtime', 'SELECT', ','.join(cols)],
        ['cj_m1_runtime', 'UPDATE', ','.join(updates)],
    ]


def test_gate_checks_single_step_77_before_ssh():
    subprocess.run(['bash', '-n', str(TOOLS / 'step-gate.sh')], check=True)
    subprocess.run(['sh', '-n', str(TOOLS / 'step-ledger.sh')], check=True)
    first_contact = GATE.index('timeout 30 "${SSH[@]}"')
    for guard in ('step77-release-2026MMDD', 'step77-release-20261[12][0-9]{2}$',
                  'S27 list must have 12 merges', '[[ $FIRST == 1 ]]',
                  'AUDIT_SOURCE_CI=$(', 'CHAIN_BLOB=b3fe42e9c70f38b9114c9ee620ec7ee6ac4418dc',
                  'CHAIN_FROM={59:55,67:63,71:67,76:72}', '"$FIXED_BY" "$SOURCE"', '"$OLD" "$SOURCE"',
                  '"$SOURCE:deploy/release-tools/step-release-program.py"', 'check-erasure-recover-pins.py" --commit'):
        assert GATE.index(guard) < first_contact, guard
    assert 'SOURCE=FILL_40_HEX OLD=FILL_40_HEX OLD_OPERATOR=FILL_40_HEX' in GATE
    assert 'switches/switches.env' in program()['FILES'] and 'switches/switches.env' in GATE
    assert '@@' not in PROGRAM and '@@' not in GATE
    assert ast.parse(PROGRAM)
    assert 'if closed:command(base+' in PROGRAM
    assert 'if after!=original:raise' in PROGRAM
    assert 'unset any 7-locale switches first' in PROGRAM


class Docker(s25.Docker):
    def __call__(self, arguments):
        if arguments[:2] == ['docker', 'run']:
            text = arguments[-1]
            if 'checkpoint.export(' in text:
                self.calls.append(arguments)
                return json.dumps(dict(schema=list(range(1, 77)), dump_sha256='0' * 64, lineage='x')).encode()
            if 'demo_schema.upgrade(' in text:
                self.calls.append(arguments)
                return b'PASS exact additive 77 with original deletion fences and new signed local backup base\n'
        return super().__call__(arguments)


def start(tmp_path, *, answers=None, apply=True, **fields):
    m = program()
    root, gate = s25.host(tmp_path, m, DIRECTORY, **dict({'audit': AUDIT}, **fields))
    default = dict(CHAIN_PROGRAM=b'[null,[77]]', versions=b'77', QUALIFY=b'SCHEMA77_QUALIFIED\n')
    docker = Docker(m, (20, 20, 20), {**default, **(answers or {})})
    m['ROOT'] = root
    m['command'] = docker
    m['subprocess'] = SimpleNamespace(run=lambda *a, **k: SimpleNamespace(stdout='inactive\n'), PIPE=None)
    return m, docker, [str(gate)] + (['--apply'] if apply else [])


def test_preflight_on_76_is_read_only(tmp_path, capsys):
    m, docker, args = start(tmp_path, apply=False)
    m['main'](args)
    assert json.loads(capsys.readouterr().out)['stage'] == 'STEP77_PREFLIGHT_PASS'
    assert not s25.stopped(docker)
    assert not (Path(args[0]).parent / 'intent.json').exists()


@pytest.mark.parametrize('wrong', [
    {'source_contains': s26.program()['SOURCE_CONTAINS']},
    {'source_contains': s25.program()['SOURCE_CONTAINS']},
    {'source_contains': {}},
    {'independent_review_approved': 'yes'},
    {'audit': {}},
    {'audit': dict(AUDIT, reviews='FILL')},
    {'audit': dict(AUDIT, source_ci=AUDIT['source_ci'].replace('aaaaaaaa', 'bbbbbbbb'))},
    {'ledger': dict(count=True, sha256='0' * 64)},
    {'ledger': dict(count=1, sha256='invalid')},
    {'image_id': 'sha256:FILL'},
    {'source': 'FILL_40_HEX'},
    {'previous_source': s25.SOURCE},
])
def test_unbound_or_stale_gate_is_rejected(tmp_path, wrong):
    m, docker, args = start(tmp_path, **wrong)
    with pytest.raises(ValueError):
        m['main'](args)
    assert docker.calls == []


@pytest.mark.parametrize('wrong', [
    {'versions': b'76'},
    {'versions': b'78'},
    {'CHAIN_PROGRAM': b'[76,[77]]'},
    {'CHAIN_PROGRAM': b'[72,[73,74,75,76,77]]'},
    {'CHAIN_PROGRAM': b'[null,[76,77]]'},
    {'MIGRATION_PROGRAM': b'{}'},
    {'QUALIFY_NAMES_PROGRAM': b'["rollback_step_rows"]'},
    {'EXPECT': b'{}'},
    {'EXPECT': json.dumps(dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[],
                               preferred_language_col=1, scope_current=1, default_acl=0)).encode()},
])
def test_preflight_rejects_wrong_operator_or_catalog(tmp_path, wrong):
    m, docker, args = start(tmp_path, answers=wrong)
    with pytest.raises(ValueError):
        m['main'](args)
    assert docker.calls and not s25.stopped(docker)


def test_no_previous_qualification_can_start_a_new_image(tmp_path):
    m, docker, args = start(tmp_path, answers={'QUALIFY': b'SCHEMA76_QUALIFIED\n'})
    with pytest.raises(ValueError, match='schema77 qualification required'):
        m['main'](args)
    assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']
    assert not (Path(args[0]).parent / 'selector.before.json').exists()
    assert not (Path(args[0]).parent / 'result.json').exists()


@pytest.mark.parametrize('worker_health', ['healthy', 'starting'])
def test_both_processes_and_backup_pin_must_be_ready(tmp_path, monkeypatch, worker_health):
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
        result = json.loads((directory / 'result.json').read_text())
        assert result['stage'] == 'STEP77_CUTOVER_PASS' and result['schema'] == 77
    else:
        with pytest.raises(ValueError, match='readiness unknown'):
            m['main'](args)
        assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']
        assert not (directory / 'result.json').exists()
    assert switched == [True]
    assert (directory / 'backup.image.before').read_text() == previous
    assert s25.OLD in (directory / 'compose.before.env').read_text()
    assert s25.SOURCE in (root / 'compose.env').read_text()


def test_rehearsal_covers_every_s27_readback():
    rehearsal = (s25.ROOT / 'scripts/hk_demo_local_check.py').read_text()
    m = program()
    for marker in ('/* S27 origin */', '/* S27 checks */', '/* S27 columns */',
                   '/* S27 grants */', '/* S27 RLS */', '/* S27 triggers */'):
        assert sum(marker in q for q in m['READBACK']) == 1, marker
        assert marker in rehearsal, marker
