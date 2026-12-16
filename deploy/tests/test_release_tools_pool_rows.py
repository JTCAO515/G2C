"""S24 12-16 (#3322): the step program reads the pool-account count three times in one apply, before anything
stops (the baseline), after the worker stops and after the upgrade; any read that differs from the baseline stops
the cutover there. Runs main() itself against a fake host and a fake docker; nothing real is touched."""
import hashlib
import json
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROGRAM_PATH = ROOT / 'deploy/release-tools/step-release-program.py'
SOURCE, OLD, OLD_OPERATOR = 'a' * 40, 'b' * 40, 'c' * 40
IMAGES = dict(image_id='sha256:' + '1' * 64, operator_image_id='sha256:' + '2' * 64,
              previous_image_id='sha256:' + '3' * 64, previous_operator_image_id='sha256:' + '4' * 64)
UPGRADE_MARKER = 'PASS exact additive 71 with original deletion fences and new signed local backup base\n'


def program():
    namespace = {'__name__': 'step_release_program', '__file__': str(PROGRAM_PATH)}
    exec(compile(PROGRAM_PATH.read_text(), str(PROGRAM_PATH), 'exec'), namespace)
    return namespace


def host(tmp_path, module):
    root = tmp_path / 'srv'
    for name in module['FILES']:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(name + '\n')
    (root / 'compose.env').write_text('CJ_BETA_IMAGE=g2c-beta:%s\nCJ_BETA_OPERATOR_IMAGE=g2c-beta-operator:%s\n'
                                      % (OLD, OLD_OPERATOR))
    (root / 'control/budget').mkdir(parents=True)
    (root / 'control/budget/adoption.json').write_text('{}')
    directory = root / 'probes/step71-release-20261216'
    directory.mkdir(parents=True)
    (root / 'probes/application-deploy.lock').write_text('')
    now = datetime.now(timezone.utc)
    stamp = lambda t: t.strftime('%Y-%m-%dT%H:%M:%S.%f+00:00')
    gate = dict(source=SOURCE, previous_source=OLD, previous_operator_source=OLD_OPERATOR,
                source_contains=module['SOURCE_CONTAINS'], independent_review_approved=True,
                script_sha256=hashlib.sha256(PROGRAM_PATH.read_bytes()).hexdigest(),
                starts_at=stamp(now - timedelta(minutes=1)), ends_at=stamp(now + timedelta(minutes=60)),
                configuration_sha256={n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in module['FILES']},
                selector_sha256=hashlib.sha256((root / 'compose.env').read_bytes()).hexdigest(),
                ledger=dict(count=1, sha256='0' * 64), **IMAGES)
    (directory / 'gate.json').write_text(json.dumps(gate))
    return root, directory / 'gate.json'


class Docker:
    """Answers each in-image program by identity; POOL_COUNT answers from `pools` in order."""

    def __init__(self, module, pools):
        self.m, self.pools, self.calls = module, list(pools), []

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
        if program == '/export.py':
            return json.dumps(dict(ledger=dict(count=1, sha256='0' * 64), global_pending=0, global_active=0,
                                   background_states={}, memory_states={})).encode()
        if program == m['POOL_COUNT']:
            return json.dumps(dict(pool_rows=self.pools.pop(0))).encode()
        if program == m['EXPECT']:
            return json.dumps(m['EXPECTED']).encode()
        if program == m['MEMORY_FROM']:
            return json.dumps(dict(kinds={'preference|active': 2}, origins=1, bad_subjects=0)).encode()
        if program == m['MEMORY_AT_TARGET']:
            return json.dumps(dict(provenance={'stated': 2}, origin_kind={'job': 1})).encode()
        if program == m['MIGRATION_PROGRAM']:
            return json.dumps(m['MIGRATION_SHA256']).encode()
        if program == m['CHAIN_PROGRAM']:
            return b'67\n'
        if program == m['QUALIFY_NAMES_PROGRAM']:
            return b'[]\n'
        if program == m['QUALIFY']:
            return b'SCHEMA71_QUALIFIED\n'
        if 'checkpoint.versions()' in program:
            return b'71\n'
        if 'staging.business_tables' in program or 'tables=[' in program:
            return json.dumps(dict(tables=['public.cj_message_scope'], data={}, sequences={})).encode()
        if 'checkpoint.export(' in program:
            return json.dumps(dict(schema=list(range(1, 68)), dump_sha256='0' * 64, lineage='x')).encode()
        if 'demo_schema.upgrade(' in program:
            return UPGRADE_MARKER.encode()
        raise AssertionError('unexpected in-image program')


def start(tmp_path, pools, apply):
    m = program()
    root, gate = host(tmp_path, m)
    docker = Docker(m, pools)
    m['ROOT'] = root
    m['command'] = docker
    m['subprocess'] = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout='inactive\n'),
                                            PIPE=None, check_output=None)
    arguments = [str(gate)] + (['--apply'] if apply else [])
    return m, root, docker, arguments


def ran(docker, needle):
    return [c for c in docker.calls if c[:2] == ['docker', 'run'] and needle in c[-1]]


def test_preflight_takes_the_live_pool_count_as_the_baseline(tmp_path, capsys):
    m, _, docker, arguments = start(tmp_path, [20], apply=False)
    m['main'](arguments)
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out['stage'] == 'STEP71_PREFLIGHT_PASS' and out['pool_rows'] == 20
    assert not any(c[:2] == ['docker', 'compose'] for c in docker.calls)


@pytest.mark.parametrize('bad', [-1, '20', True, 2.5])
def test_an_unreadable_pool_count_refuses_the_preflight_before_anything_stops(tmp_path, bad):
    m, _, docker, arguments = start(tmp_path, [bad], apply=True)
    with pytest.raises(ValueError, match='pool-account count required'):
        m['main'](arguments)
    assert not any(c[:2] == ['docker', 'compose'] for c in docker.calls)


def test_a_changed_count_before_the_upgrade_stops_at_67(tmp_path):
    m, root, docker, arguments = start(tmp_path, [20, 21], apply=True)
    with pytest.raises(ValueError, match='pool accounts changed before the upgrade'):
        m['main'](arguments)
    assert not ran(docker, 'demo_schema.upgrade(')  # the database stays at 67
    assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']  # left stopped for reconciliation
    assert 'g2c-beta:' + OLD in (root / 'compose.env').read_text()


def test_a_changed_count_after_the_upgrade_stops_before_the_selectors(tmp_path):
    m, root, docker, arguments = start(tmp_path, [20, 20, 19], apply=True)
    with pytest.raises(ValueError, match='pool accounts changed during additive71'):
        m['main'](arguments)
    assert len(ran(docker, 'demo_schema.upgrade(')) == 1
    assert not ran(docker, m['QUALIFY'])
    assert not any(c[:3] == ['docker', 'compose', '--env-file'] and 'up' in c for c in docker.calls)
    assert docker.calls[-1][-5:] == ['stop', '-t', '20', 'api', 'worker']
    assert 'g2c-beta:' + OLD in (root / 'compose.env').read_text()
    assert not (root / 'backup.image').exists()


def test_the_same_count_three_times_reaches_the_selectors(tmp_path):
    m, root, docker, arguments = start(tmp_path, [20, 20, 20], apply=True)
    # past the three reads the fake host has no real chown or daily_backup_image.py; reaching the selector switch is
    # enough here (the backup pin and start are covered by test_release_tools_backup_pin.py)
    with pytest.raises(BaseException):
        m['main'](arguments)
    assert len(ran(docker, m['POOL_COUNT'])) == 3 and len(ran(docker, 'demo_schema.upgrade(')) == 1
    assert len(ran(docker, m['QUALIFY'])) == 1
    assert (root / 'probes/step71-release-20261216/selector.before.json').exists()
