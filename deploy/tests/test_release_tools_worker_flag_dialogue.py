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


def test_host_program_order_and_checks():
    text = SCRIPT.read_text()
    # the switch needs its list; a listed subject must be invited; neither name may stand in api.env or common.env
    assert "if mode=='set' and key==DIALOG:\n" in text and "assert count(raw,ROSTER)==1" in text
    assert "if mode=='set' and key==ROSTER and VALUE!=EVERYONE:" in text and "CJ_BETA_SUBJECTS_JSON" in text
    assert "if mode=='set' and key in WORKER_ONLY:" in text
    assert "'common.env':{k:count(common,k) for k in WORKER_ONLY}" in text
    # unset is never restricted for these two (every state can be undone)
    unset_part = text.split("\nelse:\n    if count(raw,key)==0:", 1)[1].split('assert len(new)<=LIMIT', 1)[0]
    assert 'DIALOG' not in unset_part and 'ROSTER' not in unset_part
    # the written line carries the list's value, and the read-back expects its masked form
    assert "(VALUE if mode=='set' else ON.get(key,''))" in text and "{key:shown(key,VALUE) if mode=='set' else None}" in text
