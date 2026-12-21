"""S25 (coordinator 12-16, stop 6 approval A): the release program and gate, replaced in place by the 71 -> 72 single
step (deploy/release-tools/step-release-program.py, step-gate.sh). The released step-24 versions (67 -> 71) are read
from git at the live source 59fef782; rolling back to S24 uses the tools of that checkout. The pool-account count
(test_release_tools_pool_rows.py), the backup pin (test_release_tools_backup_pin.py) and the gate's source checks
(test_hk_schema_chain.py) keep their own tests. main() runs here against a fake host and a fake docker; the real PostgreSQL rehearsal (EXPECT, the direct upgrade, QUALIFY and one drift per
0072 readback) is scripts/hk_demo_local_check.py. Nothing here reaches Hong Kong."""
import ast
import hashlib
import json
import re
import subprocess
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from deploy.hk import demo_schema, schema_chain

ROOT = Path(__file__).resolve().parents[2]
PROGRAM_PATH = ROOT / 'deploy/release-tools/step-release-program.py'
# S26 replaced the entry points. Run the unmodified S25 assertions on the
# exact, released 71 -> 72 implementation rather than teaching them a new target.
S25_SOURCE = '9401dbb74d9da97b340c000a3f8b04d43176c64c'


def at_s25(name):
    return subprocess.check_output(['git', 'show', S25_SOURCE + ':' + name], cwd=ROOT, text=True)


PROGRAM = at_s25('deploy/release-tools/step-release-program.py')
GATE = at_s25('deploy/release-tools/step-gate.sh')
S24_SOURCE = '59fef7826ece17bc5c2b2e063de4152eeb3e7414'


def at_s24(name):
    return subprocess.run(['git', '-C', str(ROOT), 'show', S24_SOURCE + ':' + name], capture_output=True, text=True,
                          check=True).stdout


S24_PROGRAM = at_s24('deploy/release-tools/step-release-program.py')
S24_GATE = at_s24('deploy/release-tools/step-gate.sh')
SOURCE, OLD, OLD_OPERATOR = 'a' * 40, 'b' * 40, 'c' * 40
IMAGES = dict(image_id='sha256:' + '1' * 64, operator_image_id='sha256:' + '2' * 64,
              previous_image_id='sha256:' + '3' * 64, previous_operator_image_id='sha256:' + '4' * 64)
UPGRADE_MARKER = 'PASS exact additive 72 with original deletion fences and new signed local backup base\n'
DIRECTORY = 'probes/step72-release-20261216'


def program():
    namespace = {'__name__': 'step_release_program', '__file__': str(PROGRAM_PATH)}
    exec(compile(PROGRAM, str(PROGRAM_PATH), 'exec'), namespace)
    return namespace


def s24_program():
    namespace = {'__name__': 'step_release_program', '__file__': 'step-release-program.py'}
    exec(compile(S24_PROGRAM, 'step-release-program.py@59fef782', 'exec'), namespace)
    return namespace


def host(tmp_path, module, directory=DIRECTORY, **change):
    root = tmp_path / 'srv'
    for name in module['FILES']:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name + '\n')
    (root / 'compose.env').write_text('CJ_BETA_IMAGE=g2c-beta:%s\nCJ_BETA_OPERATOR_IMAGE=g2c-beta-operator:%s\n'
                                      % (OLD, OLD_OPERATOR))
    (root / 'control/budget').mkdir(parents=True)
    (root / 'control/budget/adoption.json').write_text('{}')
    (root / directory).mkdir(parents=True)
    (root / 'probes').mkdir(exist_ok=True)
    (root / 'probes/application-deploy.lock').write_text('')
    now = datetime.now(timezone.utc)
    stamp = lambda t: t.strftime('%Y-%m-%dT%H:%M:%S.%f+00:00')
    gate = dict(source=SOURCE, previous_source=OLD, previous_operator_source=OLD_OPERATOR,
                source_contains=module['SOURCE_CONTAINS'], independent_review_approved=True,
                script_sha256=hashlib.sha256(Path(module['__file__']).read_bytes()).hexdigest(),
                starts_at=stamp(now - timedelta(minutes=1)), ends_at=stamp(now + timedelta(minutes=60)),
                configuration_sha256={n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in module['FILES']},
                selector_sha256=hashlib.sha256((root / 'compose.env').read_bytes()).hexdigest(),
                ledger=dict(count=1, sha256='0' * 64), **IMAGES)
    gate.update(change)
    (root / directory / 'gate.json').write_text(json.dumps(gate))
    return root, root / directory / 'gate.json'


class Docker:
    """Answers each in-image program by identity. `answers` overrides one program's answer (by constant name);
    POOL_COUNT answers from `pools` in order."""

    def __init__(self, module, pools, answers):
        self.m, self.pools, self.answers, self.calls = module, list(pools), answers, []

    def image(self, name):
        tag, _, revision = name.partition(':')
        key = {('g2c-beta', SOURCE): 'image_id', ('g2c-beta-operator', SOURCE): 'operator_image_id',
               ('g2c-beta', OLD): 'previous_image_id', ('g2c-beta-operator', OLD_OPERATOR): 'previous_operator_image_id'}
        return dict(Id=IMAGES[key[(tag, revision)]], Architecture='amd64',
                    Config=dict(Labels={'org.opencontainers.image.revision': revision}))

    def __call__(self, arguments):
        self.calls.append(arguments)
        m = self.m
        if arguments[:2] == ['docker', 'inspect']:
            name = arguments[2]
            if name in ('g2c-beta-api-1', 'g2c-beta-worker-1'):
                role = name.split('-')[2]
                item = dict(Image=IMAGES['previous_image_id'], State=dict(Running=True),
                            Config=dict(Labels={'org.opencontainers.image.revision': OLD}, Cmd=[role]))
            else:
                item = self.image(name)
            return json.dumps([item]).encode()
        if arguments[:2] == ['docker', 'compose']:
            return b''
        assert arguments[:2] == ['docker', 'run'], arguments
        program = arguments[-1]
        for name, answer in self.answers.items():
            if name in m and program == m[name]:
                return answer
        if program == '/export.py':
            return json.dumps(dict(ledger=dict(count=1, sha256='0' * 64), global_pending=0, global_active=0,
                                   background_states={}, memory_states={})).encode()
        if program == m['POOL_COUNT']:
            return json.dumps(dict(pool_rows=self.pools.pop(0))).encode()
        if program == m['EXPECT']:
            return json.dumps(m['EXPECTED']).encode()
        if program == m['MIGRATION_PROGRAM']:
            return json.dumps(m['MIGRATION_SHA256']).encode()
        if program == m['CHAIN_PROGRAM']:
            return b'[null, [72]]\n'
        if program == m['QUALIFY_NAMES_PROGRAM']:
            return b'[]\n'
        if program == m['QUALIFY']:
            return b'SCHEMA72_QUALIFIED\n'
        if 'checkpoint.versions()' in program:
            return self.answers.get('versions', b'72\n')
        if 'staging.business_tables' in program or 'tables=[' in program:
            return json.dumps(dict(tables=['public.cj_message_scope'], data={}, sequences={})).encode()
        if 'checkpoint.export(' in program:
            return json.dumps(dict(schema=list(range(1, 72)), dump_sha256='0' * 64, lineage='x')).encode()
        if 'demo_schema.upgrade(' in program:
            return UPGRADE_MARKER.encode()
        raise AssertionError('unexpected in-image program')


def start(tmp_path, pools=(20, 20, 20), apply=False, answers=None, directory=DIRECTORY, **change):
    m = program()
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / 'step-release-program.py'
    path.write_text(PROGRAM)
    m['__file__'] = str(path)
    root, gate = host(tmp_path, m, directory, **change)
    docker = Docker(m, pools, answers or {})
    m['ROOT'] = root
    m['command'] = docker
    m['subprocess'] = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout='inactive\n'),
                                            PIPE=None, check_output=None)
    arguments = [str(gate)] + (['--apply'] if apply else [])
    return m, root, docker, arguments


def ran(docker, needle):
    return [c for c in docker.calls if c[:2] == ['docker', 'run'] and needle in c[-1]]


def stopped(docker):
    return any(c[:2] == ['docker', 'compose'] for c in docker.calls)


# --- the program: 71 -> 72, one single step ------------------------------------------------------------------------

def test_the_program_is_the_71_to_72_single_step():
    m = program()
    assert (m['FROM'], m['TARGET']) == (71, 72)
    assert 72 not in schema_chain.CHAIN_FROM and schema_chain.chain_versions(72) == [72]
    assert demo_schema._supported(72) and demo_schema.single_command(['--target', '72']) == ('target', 72)
    assert m['CHAIN_EXPECTED'] == [None, [72]] and 'schema_chain.chain_versions(72)' in m['CHAIN_PROGRAM']
    assert m['ADDED_COLUMNS'] == {} and m['NEW_TABLES'] == ('cj_traveler_profile',)
    assert demo_schema.rollback_tables(72) == ('cj_traveler_profile',)
    assert m['EXPECTED'] == dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[], scope_current=1,
                                 default_acl=0)
    assert repr(('cj_traveler_profile',)) in m['EXPECT'] and 'range(1,72)' in m['EXPECT']
    # nothing of the 0071 fill is left in this program
    for name in ('MEMORY_FROM', 'MEMORY_AT_TARGET', 'memory_fill', 'MEMORY_SUBJECT', 'UNMAPPED_KINDS'):
        assert name not in m, name
    qualify = m['QUALIFY']
    assert 'demo_schema.rollback_step_rows(db,72)' in qualify and 'schema_chain.signed_anchors(72)' in qualify
    assert 'range(72,72)' in qualify and 'range(1,73)' in qualify and 'IS NOT TRUE' not in qualify
    assert "QUALIFY).decode().splitlines()!=['SCHEMA%d_QUALIFIED'%TARGET]" in PROGRAM
    assert 're.fullmatch(r\'step\'+str(TARGET)+r\'-release-20261[12][0-9]{2}\'' in PROGRAM
    assert 'cj_traveler_profile empty' in PROGRAM and 'content_b' not in PROGRAM


def test_migration_hashes_are_the_0072_files():
    m = program()
    assert sorted(m['MIGRATION_SHA256']) == ['backend/migrations/0072_traveler_profile.sql',
                                             'backend/migrations/down/0072_traveler_profile.down.sql']
    for name, value in m['MIGRATION_SHA256'].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == value, name
    manifest = json.loads((ROOT / 'backend/migrations/manifest.json').read_text())
    text = json.dumps(manifest)
    assert all(value in text for value in m['MIGRATION_SHA256'].values())


def test_0072_only_creates_one_table_and_writes_nothing():
    text = re.sub(r'--[^\n]*', '', (ROOT / 'backend/migrations/0072_traveler_profile.sql').read_text())
    assert re.findall(r'CREATE TABLE public\.(\w+)', text) == ['cj_traveler_profile']
    assert set(re.findall(r'ALTER TABLE public\.(\w+)', text)) == {'cj_traveler_profile'}
    for word in ('INSERT INTO', 'UPDATE public', 'DELETE FROM', 'CREATE FUNCTION', 'CREATE ROLE', 'SECURITY DEFINER',
                 'CREATE TRIGGER'):
        assert word not in text, word


def test_readback_keeps_every_s24_query_and_adds_the_0072_ones():
    m, s24 = program(), s24_program()
    readback, before = m['READBACK'], s24['READBACK']
    assert all(readback[q] == want for q, want in before.items())
    new = [q for q in readback if q not in before]
    assert len(new) == 8 and all('cj_traveler_profile' in q for q in new)
    assert len(readback) == len(before) + 8 and len(set(readback)) == len(readback)
    rows = {q.split(' FROM ')[0][:40]: readback[q] for q in new}
    flat = [r for q in new for r in readback[q]]
    assert ['cj_traveler_profile', True, True] in flat
    assert ['account_retired', 'ALL', 'RESTRICTIVE', 'cj_m1_runtime'] in flat
    assert ['traveler_profile_runtime', 'ALL', 'PERMISSIVE', 'cj_m1_runtime'] in flat
    assert ['cj_m1_runtime', 'INSERT,SELECT'] in flat  # no DELETE, no PUBLIC
    assert ['cj_message_scope', 'c', True] in flat  # erased with the account (ON DELETE CASCADE)
    assert rows


def test_readback_column_privileges_match_the_migration_text():
    """INSERT and SELECT expand once per column; UPDATE is the migration's own column list (never scope)."""
    text = (ROOT / 'backend/migrations/0072_traveler_profile.sql').read_text()
    body = re.search(r'CREATE TABLE public\.cj_traveler_profile \((.*?)\n\);', text, re.S)[1]
    columns = sorted(line.split()[0] for line in body.splitlines() if line.strip() and not line.strip().startswith(
        ('--', 'AND', 'jsonb_typeof', 'PRIMARY', 'CHECK')))
    assert columns == ['birth_year_month', 'help_with', 'needs', 'needs_other', 'preferred_name', 'scope', 'updated_at']
    update = sorted(re.search(r'GRANT UPDATE\(([^)]*)\) ON public\.cj_traveler_profile', text)[1].split(','))
    [query] = [q for q in program()['READBACK'] if 'information_schema.column_privileges p' in q]
    assert program()['READBACK'][query] == [['cj_m1_runtime', 'INSERT', ','.join(columns)],
                                            ['cj_m1_runtime', 'SELECT', ','.join(columns)],
                                            ['cj_m1_runtime', 'UPDATE', ','.join(update)]]
    assert 'scope' not in update


def test_gate_differs_from_the_s24_gate_only_where_the_step_does():
    """Every check of the released S24 gate stays; only the directory, the list and the chain lines move."""
    def lines(text):
        return [l for l in text.splitlines() if l.strip() and not l.startswith('#')]
    changed = [l for l in lines(S24_GATE) if l not in lines(GATE)]
    assert all(any(word in l for word in ('step71-release', 'S24 list', '71:67', 'T1')) for l in changed), changed
    assert len(lines(GATE)) == len(lines(S24_GATE))
    first_ssh = GATE.index('timeout 30 "${SSH[@]}"')
    for needle in ('[[ $FIRST == 1 ]]', 'AUDIT_SOURCE_CI=$(', 'CHAIN_BLOB=', '"$FIXED_BY" "$SOURCE"'):
        assert GATE.index(needle) < first_ssh, needle


def test_the_program_keeps_every_step_24_check_but_the_0071_fill():
    """Stop 6 approval A, condition 1: apart from the 0071 fill (MEMORY_FROM, memory_fill, MEMORY_AT_TARGET), every line
    of main() in the released step-24 program is still in this one, word for word, or changed only by the error text
    naming 0071/0072. That covers the release lock, the announced window, the env and selector sha baseline, the
    image checks, the backup idle check and pin move, the three pool counts and the stop-and-leave-stopped path."""
    def body(text):
        return [l.strip() for l in text[text.index('def main('):].splitlines() if l.strip()]
    now = body(PROGRAM)
    allowed = ('MEMORY', 'memory', '0068-0071', '0071', 'CHAIN_PROGRAM', 'as one chain from', 'exact S24 source list', 'rollback=')
    missing = [l for l in body(S24_PROGRAM) if l not in now and not any(word in l for word in allowed)]
    assert missing == [], missing
    for needle in ("fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)", "if static!=gate['configuration_sha256']",
                   "backup_idle()", "pending.replace(backup_pin)", "save('backup-image.json'",
                   "if closed:command(base+['stop','-t','20','api','worker'])", "window()"):
        assert needle in PROGRAM, needle


# --- main() on a fake host: from and target must be exactly 71 and 72 ---------------------------------------------

def test_preflight_passes_on_a_host_at_71(tmp_path, capsys):
    m, _, docker, arguments = start(tmp_path)
    m['main'](arguments)
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out['stage'] == 'STEP72_PREFLIGHT_PASS' and out['pool_rows'] == 20 and out['schema'] == m['EXPECTED']
    assert set(out) == {'stage', 'ledger', 'source', 'previous_source', 'previous_operator_source', 'schema', 'pool_rows'}
    assert not stopped(docker)


@pytest.mark.parametrize('answer,why', [
    (b'71\n', 'must know exactly schema 72'),   # an S24 operator (target 71)
    (b'73\n', 'must know exactly schema 72'),   # an operator past 72
])
def test_a_new_operator_with_another_target_is_refused_before_anything_stops(tmp_path, answer, why):
    m, _, docker, arguments = start(tmp_path, answers={'versions': answer}, apply=True)
    with pytest.raises(ValueError, match=why):
        m['main'](arguments)
    assert not stopped(docker)


@pytest.mark.parametrize('chain', [b'[71, [72]]\n', b'[67, [68, 69, 70, 71, 72]]\n', b'[null, [71, 72]]\n', b'67\n'])
def test_a_new_operator_that_would_chain_72_is_refused(tmp_path, chain):
    m, _, docker, arguments = start(tmp_path, answers={'CHAIN_PROGRAM': chain}, apply=True)
    with pytest.raises((ValueError, json.JSONDecodeError)):
        m['main'](arguments)
    assert not stopped(docker) and not ran(docker, 'demo_schema.upgrade(')


@pytest.mark.parametrize('expected', [
    dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=['cj_traveler_profile'], scope_current=1,
         default_acl=0),                         # a host already at 72 (or 0072 applied by hand)
    dict(signin_role=1, admin_role=0, email_match_role=0, new_tables=[], scope_current=1, default_acl=0),  # before 66
    dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[], scope_current=0, default_acl=0),
    dict(signin_role=1, admin_role=1, email_match_role=1, new_tables=[], scope_current=1, default_acl=1),
])
def test_a_host_not_exactly_at_71_is_refused_before_anything_stops(tmp_path, expected):
    m, _, docker, arguments = start(tmp_path, answers={'EXPECT': json.dumps(expected).encode()}, apply=True)
    with pytest.raises(ValueError, match='schema71 with nothing of 0072 required'):
        m['main'](arguments)
    assert not stopped(docker)


def test_the_s24_program_s_expectation_is_not_this_one():
    """A gate meant for the S24 program (EXPECT at 67, memory counts) can never pass this program's EXPECT."""
    assert s24_program()['EXPECTED'] != program()['EXPECTED']
    assert (s24_program()['FROM'], s24_program()['TARGET']) == (67, 71)


@pytest.mark.parametrize('directory', ['probes/step71-release-20261216', 'probes/step73-release-20261216',
                                       'probes/step72-release-2026121', 'step72-release-20261216'])
def test_any_other_release_directory_is_refused(tmp_path, directory):
    m, _, docker, arguments = start(tmp_path, directory=directory)
    with pytest.raises(ValueError, match='fixed private release directory'):
        m['main'](arguments)
    assert docker.calls == []


def test_a_gate_without_exactly_the_s25_list_is_refused(tmp_path):
    m = program()
    contains = dict(m['SOURCE_CONTAINS'])
    for n, wrong in enumerate((dict(contains, extra='d' * 40), {k: v for k, v in list(contains.items())[1:]},
                               dict(contains, **{'#3315 0072_traveler_profile': 'e' * 40}),
                               s24_program()['SOURCE_CONTAINS'], None)):
        m2, _, docker, arguments = start(tmp_path / str(n), source_contains=wrong)
        with pytest.raises(ValueError, match='exact S25 source list'):
            m2['main'](arguments)
        assert docker.calls == []


def test_a_new_operator_without_the_reviewed_0072_is_refused(tmp_path):
    m = program()
    wrong = dict(m['MIGRATION_SHA256'], **{'backend/migrations/0072_traveler_profile.sql': '0' * 64})
    m, _, docker, arguments = start(tmp_path, answers={'MIGRATION_PROGRAM': json.dumps(wrong).encode()}, apply=True)
    with pytest.raises(ValueError, match='reviewed 0072 migration'):
        m['main'](arguments)
    assert not stopped(docker)


def test_rollback_text_names_the_switches_to_unset_first():
    assert 'unset CJ_ME_PROFILE and CJ_LIO_INTAKE_DEDUPE first' in PROGRAM


def test_rehearsal_runs_this_program():
    rehearsal = at_s25('scripts/hk_demo_local_check.py')
    assert "'deploy/release-tools/step-release-program.py'" in rehearsal
    drifts = rehearsal.split('# S25 0072 (#3315)', 1)[1].split('\n)\n', 1)[0]
    readback = [q for q in program()['READBACK'] if 'cj_traveler_profile' in q]
    # one drift per 0072 readback, each matching exactly one query
    needles = re.findall(r'\n     "([^"]+)"\),', drifts)
    assert len(needles) == len(readback) == 8
    for needle in needles:
        assert sum(needle in q for q in program()['READBACK']) == 1, needle
    assert {next(q for q in readback if n in q) for n in needles} == set(readback)


def test_the_new_list_fills_no_placeholder():
    assert '@@' not in PROGRAM and '@@' not in GATE
    assert ast.parse(PROGRAM)
