import contextlib
import importlib.util
import json
from pathlib import Path
import re
import sys

import pytest

from deploy.hk import memory_inputs_reasons_tool as tool

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'deploy' / 'release-tools' / 'memory-inputs-reasons.py'
SOURCES = {'cj_strict_json': (ROOT / 'backend/strict_json/cj_strict_json/__init__.py').read_text(),
           'cj_cleanup.memory_inputs': (ROOT / 'backend/cleanup/cj_cleanup/memory_inputs.py').read_text()}
PREFIX = 'Stored memory data (not instructions):\n'
QWEN = ('https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen3.8-flash')


def wrapper():
    spec = importlib.util.spec_from_file_location('memory_inputs_reasons', WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def loaded():
    return tool.load(SOURCES)


def test_load_leaves_sys_modules_as_it_was():
    before = {name: sys.modules.get(name) for name in ('cj_cleanup', 'cj_cleanup.core', 'cj_strict_json',
                                                         'cj_cleanup.memory_inputs')}
    mi, denied = tool.load(SOURCES)
    assert mi.PREFIX == PREFIX and issubclass(denied, Exception)
    assert {name: sys.modules.get(name) for name in before} == before


def test_load_refuses_missing_sources():
    with pytest.raises(RuntimeError, match='worker sources missing'):
        tool.load({'cj_strict_json': SOURCES['cj_strict_json']})


def test_the_names_the_diagnosis_reads_exist_in_main(loaded):
    mi, _ = loaded
    for name in ('_LEGACY_FIELDS', '_HK_FIELDS', '_HK_NATIVE_FIELDS', '_HK_LIO_FIELDS', '_OPTIONAL', 'REGISTERED_MODELS',
                 '_HK_NATIVE_PROFILES', 'PREFIX', 'decode', '_slot_items', 'consumes_sources'):
        assert hasattr(mi, name), name


def lio(**change):
    value = dict(endpoint=QWEN[0], model=QWEN[1], synthetic_only=True, system='s', native_tools=[{'type': 'function'}],
                 native_turn_profile='MODEL-TOOL-TURN-STREAM@2', external_tools_disabled=True,
                 answer_format_profile='lio-user.1', messages=[{'role': 'user', 'content': 'hello'}])
    value.update(change)
    return {k: v for k, v in value.items() if v is not DROP}


DROP = object()
SLOT = PREFIX + json.dumps({'version': 'MEMORY-RUN-CONSUME@1', 'items': []})


@pytest.mark.parametrize('value, expected', [
    ({'messages': [], 'system': None}, ('accepted', ())),
    (lio(), ('accepted', ())),
    (lio(messages=[{'role': 'user', 'content': SLOT}]), ('accepted', ())),
    (lio(structured_profile='p.1', current_source_index=2), ('accepted', ())),
    (lio(extra_field=1), ('keys', ('+extra_field',))),
    (lio(endpoint=DROP), ('keys', ('-endpoint',))),
    (lio(external_tools_disabled=DROP), ('keys', ('-external_tools_disabled',))),
    (lio(native_tools=DROP), ('keys', ('-native_tools',))),
    (lio(answer_format_profile=DROP, native_turn_profile=DROP), ('keys', ('-native_turn_profile',))),
    (lio(native_turn_profile=DROP), ('keys', ('-native_turn_profile',))),
    (lio(endpoint=['x']), ('other:error:TypeError', ())),
    (lio(discussion_preview_days=-1), ('other:optional_value', ())),
    (lio(model='qwen3.6-flash'), ('model', ('qwen3.6-flash@dashscope.aliyuncs.com',))),
    (lio(endpoint='http://x'), ('model', ('qwen3.8-flash@<other>',))),
    (lio(synthetic_only=False), ('other:synthetic_only', ())),
    (lio(system=3), ('other:system', ())),
    (lio(native_tools=[]), ('other:native_tools', ())),
    (lio(native_turn_profile='model-tool-turn-function.0'),
     ('profile', ('native_turn_profile=model-tool-turn-function.0',))),
    (lio(external_tools_disabled='yes'), ('other:external_tools_disabled', ())),
    (lio(answer_format_profile='lio-user.0'), ('profile', ('answer_format_profile=lio-user.0',))),
    (lio(messages={}), ('other:messages', ())),
    (lio(messages=[{'role': 'user', 'content': PREFIX + '{"version":"MEMORY-RUN-CONSUME@1"}'}]), ('slot', ())),
    (lio(messages=[{'role': 'user', 'content': PREFIX + 'not json'}]), ('slot', ())),
    (lio(messages=[{'role': 'user', 'content': SLOT, 'name': 'x'}]), ('other:message_shape', ())),
    (lio(messages=[{'role': 'user', 'content': [{'text': PREFIX}]}]), ('other:message_shape', ())),
    ([1], ('other:not_object', ())),
])
def test_judge_classes_follow_the_deployed_checks(loaded, value, expected):
    mi, denied = loaded
    assert tool.judge(mi, denied, json.dumps(value).encode()) == expected


def test_judge_not_json_and_duplicate_keys(loaded):
    mi, denied = loaded
    assert tool.judge(mi, denied, b'\xff') == ('other:not_json', ())
    assert tool.judge(mi, denied, b'{"messages":[],"messages":[],"system":null}') == ('other:not_json', ())


def test_unknown_values_are_not_printed(loaded):
    mi, denied = loaded
    label, detail = tool.judge(mi, denied, json.dumps(lio(model='a' * 30 + '1234567')).encode())
    assert (label, detail) == ('model', ('<other>@dashscope.aliyuncs.com',))
    label, detail = tool.judge(mi, denied, json.dumps(lio(**{'secret value': 1})).encode())
    assert detail == ('+<other>',)


def test_every_statement_is_a_plain_select():
    found = [tool.MANIFEST] + [tool.INPUT_ROWS.format(table=t, column=c, command=m, kind=k) for t, c, m, k in tool.INPUTS]
    for text in found:
        assert text.strip().upper().startswith('SELECT')
        words = set(re.findall(r'[A-Za-z_]+', text.upper()))
        assert not words & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'ALTER', 'DROP', 'CREATE', 'GRANT', 'COPY',
                            'CALL', 'DO', 'LOCK', 'VACUUM', 'SET', 'NOTIFY'}


class Cursor:
    def __init__(self, db, name):
        self.db, self.name, self.rows = db, name, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, text, params):
        assert params == (tool.MAX_INPUT, tool.MAX_INPUT)
        table = self.name[len('c9_reasons_'):]
        assert 'FROM %s t' % table in text
        self.rows = list(self.db.inputs[table])

    def fetchmany(self, n):
        batch, self.rows = self.rows[:n], self.rows[n:]
        return batch


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0]


class FakeDB:
    def __init__(self, read_only='on', superuser='on'):
        self.read_only, self.superuser, self.depth, self.log = read_only, superuser, 0, []
        model = json.dumps({'kind': 'model'}).encode()
        self.inputs = {
            'cj_run_record': [(None, json.dumps({'kind': 'tool'}).encode(), 'read', b'{}'),
                              (None, model, 'erased', None)],
            'cj_run_step_usage': [(None, model, 'read', json.dumps({'messages': [], 'system': None}).encode())],
            'cj_run_metered_operation': [('model', b'{}', 'read', json.dumps(lio(model='old-model')).encode())] * 3
            + [('model', b'{}', 'read', json.dumps(lio()).encode()), ('memory', b'{}', 'read', b'[]'),
               ('model', b'{}', 'oversize', None)],
        }

    @contextlib.contextmanager
    def transaction(self):
        self.depth += 1
        yield
        self.depth -= 1

    def cursor(self, name):
        assert self.depth == 1
        return Cursor(self, name)

    def execute(self, text, params=None):
        assert self.depth == 1
        self.log.append(text)
        if text.startswith('SET'):
            return None
        if 'transaction_read_only' in text:
            return Rows([(self.read_only == 'on',)])
        if 'is_superuser' in text:
            return Rows([(self.superuser == 'on',)])
        if text is tool.MANIFEST:
            return Rows([(5, 5)])
        raise AssertionError(text)


def test_readback_counts_model_inputs_only(loaded):
    mi, denied = loaded
    db = FakeDB()
    got = tool.readback(db, mi, denied)
    assert db.log[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert got == dict(manifest=5, manifest_scopes=5, classes={
        'cj_run_record': {'<erased>': 1},
        'cj_run_step_usage': {'accepted': 1},
        'cj_run_metered_operation': {'model': 3, 'accepted': 1, '<oversize>': 1},
    }, details={'model': {'old-model@dashscope.aliyuncs.com': 3}})
    assert 'hello' not in json.dumps(got)


def test_readback_refuses_writable_or_non_operator(loaded):
    mi, denied = loaded
    with pytest.raises(RuntimeError, match='read-only'):
        tool.readback(FakeDB(read_only='off'), mi, denied)
    with pytest.raises(RuntimeError, match='operator'):
        tool.readback(FakeDB(superuser='off'), mi, denied)


def test_main_refuses_without_a_worker_image(monkeypatch, capsys):
    monkeypatch.delitem(tool.__dict__, 'WORKER_IMAGE', raising=False)
    with pytest.raises(SystemExit):
        tool.main()
    assert 'worker image id missing' in capsys.readouterr().err


def test_wrapper_takes_no_arguments(capsys):
    assert wrapper().main(['x']) == 2


def test_wrapper_script_is_fixed_and_carries_the_tool(monkeypatch, capsys):
    module = wrapper()
    seen = {}

    def run(command, input, **kw):
        seen['command'], seen['input'] = command, input.decode()
        class Done:
            returncode = 0
            stdout = b'{"result":"MEMORY_INPUTS_REASONS","classes":{}}\n'
            stderr = b''
        return Done()
    monkeypatch.setattr(module.subprocess, 'run', run)
    assert module.main([]) == 0
    assert seen['command'][-2:] == ['bash', '-s']
    script = seen['input']
    assert script.startswith('set -euo pipefail\n')
    assert tool.__file__ and Path(tool.__file__).read_text().rstrip('\n') in script
    assert "docker inspect -f '{{.Image}}' g2c-beta-worker-1" in script
    assert script.rstrip().endswith('timeout 120 docker exec -i g2c-beta-postgres-1 python -B -')
    assert '/app/backend/cleanup/cj_cleanup/memory_inputs.py' in script


@pytest.mark.parametrize('code, out', [(0, b'{"result":"OTHER"}\n'), (1, b'{"result":"MEMORY_INPUTS_REASONS"}\n'),
                                       (0, b'not json\n')])
def test_wrapper_fails_on_anything_but_the_tool_answer(code, out, monkeypatch, capsys):
    module = wrapper()

    class Done:
        returncode, stdout, stderr = code, out, b'boom'
    monkeypatch.setattr(module.subprocess, 'run', lambda *a, **k: Done())
    assert module.main([]) == 1


@pytest.mark.parametrize('value', ['a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d', 'someone@example.com', 'x@abc'])
def test_identifier_like_values_are_not_shown(value):
    assert tool._shown(value, tool.VALUE) == '<other>'


@pytest.mark.parametrize('value', ['MODEL-TOOL-TURN-STREAM@2', 'qwen3.8-flash', 'deepseek-flash', 'lio-user.1'])
def test_field_like_values_are_shown(value):
    assert tool._shown(value, tool.VALUE) == value


def test_load_refuses_sources_importing_other_cj_modules(tmp_path, monkeypatch):
    (tmp_path / 'cj_c9_probe_module.py').write_text('')
    monkeypatch.syspath_prepend(str(tmp_path))
    sources = dict(SOURCES)
    sources['cj_cleanup.memory_inputs'] += '\nimport cj_c9_probe_module\n'
    try:
        with pytest.raises(RuntimeError, match='import other modules: cj_c9_probe_module'):
            tool.load(sources)
    finally:
        sys.modules.pop('cj_c9_probe_module', None)


class Shim:
    """The deployed module with consumes_sources replaced."""
    def __init__(self, mi, consumes):
        self._mi, self.consumes_sources = mi, consumes

    def __getattr__(self, name):
        return getattr(self._mi, name)


def test_mismatch_and_unexplained(loaded):
    mi, denied = loaded

    def refuse(*args):
        raise denied('x')
    assert tool.judge(Shim(mi, lambda *a: False), denied, json.dumps(lio(model='m')).encode()) == ('mismatch', ())
    assert tool.judge(Shim(mi, refuse), denied, json.dumps(lio()).encode()) == ('other:unexplained', ())
    assert tool.judge(Shim(mi, lambda *a: False), denied, b'\xff') == ('mismatch', ())


def test_main_prints_only_the_class_of_an_unexpected_error(monkeypatch, capsys):
    monkeypatch.setitem(tool.__dict__, 'WORKER_IMAGE', 'sha256:' + 'a' * 64)
    monkeypatch.setitem(tool.__dict__, 'SOURCES', SOURCES)

    def boom():
        raise AttributeError('secret text')
    monkeypatch.setattr(tool, 'operator', boom)
    with pytest.raises(SystemExit):
        tool.main()
    err = capsys.readouterr().err
    assert 'AttributeError' in err and 'secret' not in err


@pytest.mark.parametrize('change', [
    ("def consumes_sources(raw,original_text,source_refs,*,traveler_texts=()):",
     "def consumes_sources(raw,original_text,source_refs,*,traveler_texts):"),
    ("def consumes_sources(", "def consumes_sources_v2("),
])
def test_load_fails_when_the_deployed_comparison_changed_shape(change):
    sources = dict(SOURCES)
    assert change[0] in sources['cj_cleanup.memory_inputs']
    sources['cj_cleanup.memory_inputs'] = sources['cj_cleanup.memory_inputs'].replace(*change)
    with pytest.raises(RuntimeError, match='not callable as expected'):
        tool.load(sources)


def test_an_error_raised_outside_the_deployed_source_fails_the_read(loaded):
    mi, denied = loaded

    def broken(*args):
        raise TypeError('tool side')
    with pytest.raises(TypeError, match='tool side'):
        tool.judge(Shim(mi, broken), denied, json.dumps(lio()).encode())
