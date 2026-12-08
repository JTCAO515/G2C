"""P0-A (#2577/#2580): s-worker-flag.sh writes CJ_LIO_DIALOGUE_HISTORY (`1` only) and its subject list (`all` or
invited subjects, as a compact JSON array) to worker.env only, the list first; read-backs show the list only as a
count; rollback-check counts both. Nothing here reaches Hong Kong: ssh is never started."""
import ast
import json
import os
from pathlib import Path
import re
from unittest.mock import patch

import pytest

from deploy.hk import configuration
from deploy.tests.test_release_tools_worker_flag_safety import run
from cj_api import lio_dialogue_history

SWITCH, ROSTER = lio_dialogue_history.SWITCH, lio_dialogue_history.SUBJECTS
ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'deploy/release-tools/s-worker-flag.sh'
A, B = 'm4-synthetic-demo-aaaaaaaaaaaa', 'm4-synthetic-cohort-01'


def host():
    """The host program's constants and its two pure helpers (roster_value, shown), run without the host."""
    program = SCRIPT.read_text().split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    head = program.split('\nmode=sys.argv[1]', 1)[0]
    tree = ast.parse(head)
    body = [n for n in tree.body if isinstance(n, ast.Assign)
            or (isinstance(n, ast.FunctionDef) and n.name in ('roster_value', 'shown'))]
    names = {'Path': Path, 'json': json, 're': re}   # one namespace: the helpers read the constants as globals
    exec(compile(ast.Module(body=body, type_ignores=[]), 'host', 'exec'), names)
    return names


def test_names_are_the_readers_and_registered_for_the_worker_only():
    c = host()
    assert (c['DIALOG'], c['ROSTER'], c['EVERYONE']) == (SWITCH, ROSTER, lio_dialogue_history.EVERYONE)
    for name in (SWITCH, ROSTER):
        assert name in configuration.LIO_SWITCHES and name not in configuration.COMMON_ENV_NAMES
        assert name in c['KEYS'] and name in c['NEWER'] and name in c['WORKER_ONLY'] and name not in c['LABOFF']
    assert c['ON'][SWITCH] == '1' and ROSTER not in c['ON']


def test_roster_value_is_the_readers_format():
    c = host()
    assert c['roster_value']('all') == 'all'
    assert c['roster_value'](A) == '["%s"]' % A and c['roster_value'](A + ',' + B) == json.dumps([A, B], separators=(',', ':'))
    for bad in ('', 'ALL', A + ',' + A, A + ',', 'G2C@01', 'm4-synthetic-', A.upper(), ','.join('m4-synthetic-%03d' % i for i in range(257))):
        with pytest.raises(AssertionError):
            c['roster_value'](bad)
    # what the script writes is what the reader turns on for exactly those subjects (and `all` for everybody)
    from cj_api.local_app import ISSUER, scope_for
    binding = type('Binding', (), {'scope': scope_for(ISSUER, A)})()
    other = type('Binding', (), {'scope': scope_for(ISSUER, 'm4-synthetic-demo-bbbbbbbbbbbb')})()
    for value, a, b in ((c['roster_value'](A + ',' + B), True, False), (c['roster_value']('all'), True, True)):
        with patch.dict(os.environ, {SWITCH: '1', ROSTER: value}, clear=True):
            assert lio_dialogue_history.dialogue_history_enabled(binding) is a
            assert lio_dialogue_history.dialogue_history_enabled(other) is b


def test_read_backs_never_show_a_subject():
    c = host()
    shown = c['shown']
    assert shown(ROSTER, None) is None and shown(ROSTER, 'all') == 'all'
    assert shown(ROSTER, json.dumps([A, B])) == 'n=2' and shown(ROSTER, 'not json') == 'unexpected'
    assert shown(ROSTER, '{"a":1}') == 'unexpected'
    # the reader's own rules (#2584 review P3-3): duplicates, an empty list, empty or non-string items read as off
    for unreadable in ('[]', json.dumps([A, A]), json.dumps([A, '']), json.dumps([A, 1]), json.dumps([[A]]), '[{}]'):
        assert shown(ROSTER, unreadable) == 'unexpected', unreadable
    assert shown(SWITCH, '1') == '1' and shown(SWITCH, A) == 'unexpected'


def test_script_arguments(tmp_path):
    for args in (('set', SWITCH + '=1'), ('set', ROSTER + '=all'), ('set', ROSTER + '=' + A), ('set', ROSTER + '=' + A + ',' + B),
                 ('unset', SWITCH, 'unchecked'), ('unset', ROSTER, 'a' * 64)):
        code, reached = run(*args, tmp_path=tmp_path)
        assert code == 0 and reached is not None and ' '.join(args) in reached, args
    many = ','.join('m4-synthetic-%03d' % i for i in range(256))
    code, reached = run('set', ROSTER + '=' + many, tmp_path=tmp_path)
    assert code == 0 and reached is not None
    for bad in (SWITCH + '=on', SWITCH + '=0', SWITCH + '=2', ROSTER + '=', ROSTER + '=ALL', ROSTER + '=["%s"]' % A,
                ROSTER + '=' + A + ' ' + B, ROSTER + '=' + A + ',', ROSTER + '=G2C@01', ROSTER + '=' + many + ',m4-synthetic-x',
                ROSTER + '=' + A + ';id'):
        code, reached = run('set', bad, tmp_path=tmp_path)
        assert code == 1 and reached is None, bad


def fake_host(tmp_path, worker='', invited=(A, B)):
    from deploy.tests.worker_flag_fake_host import FakeHost
    secrets = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    return FakeHost(tmp_path, worker=secrets + worker,
                    common='CJ_BETA_SUBJECTS_JSON=' + json.dumps(list(invited), separators=(',', ':')) + '\n')


def test_the_switch_needs_its_list_and_a_listed_subject_must_be_invited(tmp_path):
    c = host()
    fake = fake_host(tmp_path)
    before = fake.read('worker.env')
    # the switch without its list is refused (it would be off for everybody)
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code != 0 and ROSTER + ' must be in worker.env first' in err and fake.read('worker.env') == before
    # a subject that is not invited is refused, and its name is not printed
    stranger = 'm4-synthetic-demo-cccccccccccc'
    code, report, err = fake.run('set', ROSTER + '=' + A + ',' + stranger, constants=c)
    assert code != 0 and 'not in CJ_BETA_SUBJECTS_JSON' in err and stranger not in err and fake.read('worker.env') == before
    assert fake.recreates() == 0
    # the list, as a compact JSON array, read back only as a count; then the switch
    code, report, err = fake.run('set', ROSTER + '=' + A + ',' + B, constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][ROSTER] == 'n=2', (err, report)
    assert A not in json.dumps(report) and B not in json.dumps(report)
    assert fake.read('worker.env') == before + (ROSTER + '=' + json.dumps([A, B], separators=(',', ':')) + '\n').encode()
    code, report, err = fake.run('set', SWITCH + '=1', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][SWITCH] == '1' and fake.recreates() == 2
    # `all` needs no invitation check; unsetting the list is never restricted, even with the switch on
    code, report, err = fake.run('unset', ROSTER, 'unchecked', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][ROSTER] is None
    code, report, err = fake.run('set', ROSTER + '=all', constants=c)
    assert code == 0 and report['ok'] is True and report['seen'][ROSTER] == 'all'
    # rollback-check counts both until both are unset
    code, report, err = fake.run('rollback-check', constants=c)
    assert code != 0 and report['present']['worker.env'][SWITCH] == 1 and report['present']['worker.env'][ROSTER] == 1
    for name in (SWITCH, ROSTER):
        code, report, err = fake.run('unset', name, 'unchecked', constants=c)
        assert code == 0 and report['ok'] is True
    assert fake.read('worker.env') == before
    code, report, err = fake.run('rollback-check', constants=c)
    assert code == 0


@pytest.mark.parametrize('line', ['not json', '{"a":1}', '[1,2]', '\udcff'])
def test_an_unreadable_invited_list_is_refused_plainly(tmp_path, line):
    c = host()
    fake = fake_host(tmp_path)
    fake.write('common.env', ('CJ_BETA_SUBJECTS_JSON=' + line + '\n').encode('utf-8', 'surrogateescape'))
    before = fake.read('worker.env')
    code, report, err = fake.run('set', ROSTER + '=' + A, constants=c)
    assert code != 0 and 'is not a JSON list of subjects' in err and fake.read('worker.env') == before


@pytest.mark.parametrize('where', ['api.env', 'common.env'])
def test_set_refuses_while_another_file_holds_a_name(tmp_path, where):
    c = host()
    fake = fake_host(tmp_path)
    fake.write(where, (fake.read(where).decode() + ROSTER + '=all\n'))
    before = fake.read('worker.env')
    code, report, err = fake.run('set', ROSTER + '=all', constants=c)
    assert code != 0 and where in err and fake.read('worker.env') == before and fake.recreates() == 0
