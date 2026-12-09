"""#2657 batch 1 (coordinator reminders 592): no release tool can turn CJ_LIO_TRIP_AUTOSAVE back on.

JT chose no automatic save (privacy policy 1.4), so the switch is retired: the image no longer registers it (a worker.env
or api.env line of it would stop the container from starting), no script under deploy/release-tools/ can set or restore
it, and s-worker-flag.sh refuses every write while worker.env still holds a line of it or of its _SUBJECTS_JSON list. Nothing here reaches Hong Kong:
the wrapper stops at a fake `timeout`, and the host program runs against a fake host."""
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from deploy.tests.test_release_tools_worker_flag_dialogue import host
from deploy.tests.test_release_tools_worker_flag_safety import run
from deploy.tests.worker_flag_fake_host import FakeHost

NAME = 'CJ_LIO_TRIP_AUTOSAVE'
ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / 'deploy/release-tools'
NAMES = (NAME, NAME + '_SUBJECTS_JSON')
RETIRED_LINE = "RETIRED=('CJ_LIO_TRIP_AUTOSAVE','CJ_LIO_TRIP_AUTOSAVE_SUBJECTS_JSON')"


def test_the_image_registers_neither_name_and_the_loader_refuses_them(tmp_path):
    for role in ('api', 'worker'):  # the fixture itself loads, so a refusal below is the name's doing
        base = ''.join(n + '=fixture-only\n' for n in sorted(configuration.SECRET_FILES[role][role]))
        (tmp_path / (role + '.env')).write_text(base)
        (tmp_path / (role + '.env')).chmod(0o600)
        with patch.dict(os.environ, {}, clear=True):
            configuration.load_secret_environment(role, root=tmp_path)
    for name in NAMES:
        assert name not in configuration.LIO_SWITCHES
        for role in ('api', 'worker'):
            base = ''.join(n + '=fixture-only\n' for n in sorted(configuration.SECRET_FILES[role][role]))
            path = tmp_path / (role + '.env')
            path.write_text(base + name + '=on\n')
            path.chmod(0o600)
            with patch.dict(os.environ, {}, clear=True), pytest.raises(ValueError):
                configuration.load_secret_environment(role, root=tmp_path)


def test_no_release_tool_names_it_outside_comments_and_the_refusal():
    """The name may appear only in comments and in s-worker-flag.sh's one RETIRED constant, which only refuses."""
    seen = []
    for path in sorted(p for p in TOOLS.rglob('*') if p.is_file()):
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            if NAME not in line:
                continue
            stripped = line.strip()
            if stripped.startswith('#'):
                continue
            seen.append((path.relative_to(ROOT).as_posix(), number, stripped.split('#', 1)[0].strip()))
    assert [(path, code) for path, _, code in seen] == [('deploy/release-tools/s-worker-flag.sh', RETIRED_LINE)], seen
    text = (TOOLS / 's-worker-flag.sh').read_text()
    program = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    uses = [line.strip() for line in program.splitlines() if 'RETIRED' in line and not line.strip().startswith('#')]
    # Defined once, reported by `show`, refused before every write: never part of a written line.
    assert len(uses) == 3 and uses[0].startswith(RETIRED_LINE)
    assert 'retired=sum(count(raw,k) for k in RETIRED)' in uses[1]
    assert uses[2].startswith('assert not any(count(raw,k) for k in RETIRED),')
    c = host()
    assert tuple(c['RETIRED']) == NAMES
    assert not {name for name in NAMES if name in c['KEYS'] or name in c['SHOWN'] or name in c['ON']}


@pytest.mark.parametrize('args', [
    ('set', NAME + '=on'), ('set', NAME + '=off'), ('set', NAME + '=1'), ('set', NAME + '_SUBJECTS_JSON=[]'),
    ('unset', NAME, 'unchecked'), ('unset', NAME, 'a' * 64),
    ('set', 'CJ_LIO_PLAN_MEMORY=on', '--unset', NAME),
    ('unset', 'CJ_LIO_PLAN_MEMORY', 'a' * 64, '--restore', NAME),
    ('unset', 'CJ_LIO_PLAN_MEMORY', 'a' * 64, '--restore', 'CJ_LIO_PLAN_MEMORY'),
])
def test_the_wrapper_refuses_it_before_ssh(args, tmp_path):
    code, reached = run(*args, tmp_path=tmp_path)
    assert code == 1 and reached is None, args


def fake_host(tmp_path, extra=''):
    secrets = ''.join(n + '=fixture-only\n' for n in sorted(configuration.SECRET_FILES['worker']['worker']))
    return FakeHost(tmp_path, worker=secrets + extra, common='CJ_BETA_SUBJECTS_JSON=[]\n')


@pytest.mark.parametrize('line', [NAME + '=on', NAME + '=off', NAME + '_SUBJECTS_JSON=["a"]'])
@pytest.mark.parametrize('args', [('set', 'CJ_LIO_FACT_BLOCKS=1'), ('unset', 'CJ_LIO_FACT_BLOCKS', 'unchecked'),
                                  ('lab-off',)])
def test_the_host_program_writes_nothing_while_worker_env_holds_it(tmp_path, args, line):
    fake = fake_host(tmp_path, line + '\n')
    before = fake.read('worker.env')
    code, report, err = fake.run(*args, constants=host())
    assert code != 0 and 'is retired' in err and fake.read('worker.env') == before and fake.recreates() == 0


def test_without_it_the_same_write_goes_through_and_show_reports_it(tmp_path):
    fake = fake_host(tmp_path)
    code, report, err = fake.run('set', 'CJ_LIO_FACT_BLOCKS=1', constants=host())
    assert code == 0 and report['ok'] is True and fake.recreates() == 1, err
    code, report, err = fake.run('show', constants=host())
    assert code == 0 and report['retired'] == 0 and NAME not in report['present'], err
    held = fake_host(tmp_path / 'held', NAME + '=off\n' + NAME + '_SUBJECTS_JSON=[]\n')
    code, report, err = held.run('show', constants=host())
    assert code == 0 and report['retired'] == 2, err


@pytest.mark.parametrize('args', [('set', NAME + '=on'), ('unset', NAME, 'unchecked'), ('set', NAME + '_SUBJECTS_JSON=[]'),
                                  ('set', 'CJ_LIO_PLAN_MEMORY=on', '--unset', NAME)])
def test_the_host_program_itself_refuses_it_as_an_argument(tmp_path, args):
    fake = fake_host(tmp_path)
    before = fake.read('worker.env')
    code, report, err = fake.run(*args, constants=host())
    assert code != 0 and 'bad argument' in err and fake.read('worker.env') == before and fake.recreates() == 0
