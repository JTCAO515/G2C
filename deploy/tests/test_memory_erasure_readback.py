"""R lane P0 read-only memory-erasure counts: fixed statements, one READ ONLY transaction, no identifiers out."""
import contextlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest

from deploy.hk import memory_erasure_readback_tool as tool

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'deploy' / 'release-tools' / 'memory-erasure-readback.py'


def wrapper():
    spec = importlib.util.spec_from_file_location('memory_erasure_readback', WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def statements():
    found = [tool.CLEANUP_OPERATIONS, tool.CLEANUP_STEPS, tool.FENCE, tool.MANIFEST, tool.ITEMS]
    found += [tool.INPUT_ROWS.format(table=t, column=c) for t, c in tool.INPUTS]
    return found


@pytest.mark.parametrize('text', statements())
def test_every_statement_is_a_plain_select(text):
    assert text.strip().upper().startswith('SELECT')
    words = set(re.findall(r'[A-Za-z_]+', text.upper()))
    assert not words & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'ALTER', 'DROP', 'CREATE', 'GRANT', 'COPY', 'CALL',
                        'DO', 'LOCK', 'VACUUM', 'SET', 'NOTIFY', 'PG_TERMINATE_BACKEND', 'NEXTVAL', 'SETVAL'}


def test_inputs_are_the_three_registered_payload_columns():
    assert tool.INPUTS == (('cj_run_record', 'usage_input_bytes'), ('cj_run_step_usage', 'input_bytes'),
                           ('cj_run_metered_operation', 'input_bytes'))
    # The same columns the cleanup plan reads (memory_payload_plan) and 0045 lets cleanup erase.
    erasure = (ROOT / 'backend' / 'migrations' / '0045_memory_payload_erasure.sql').read_text()
    for table, column in tool.INPUTS:
        assert table in erasure and column in erasure


def test_tool_takes_no_input():
    source = Path(tool.__file__).read_text()
    assert 'sys.stdin' not in source and 'sys.argv' not in source and 'input(' not in source


@pytest.mark.parametrize('raw,expected', [
    (b'{"messages":[],"response_mode":"x","model":"m"}', 'messages,model,response_mode'),
    (b'{"messages":[],"\\u4f60\\u597d":1}', '<other>,messages'),          # a key that is not a field name is hidden
    (b'{"a b":1}', '<other>'),
    (b'[1,2]', 'not_object'),
    (b'"text"', 'not_object'),
    (b'\xff\xfe', 'not_json'),
    (b'{"messages":', 'not_json'),
    (memoryview(b'{"x":1}'), 'x'),
])
def test_input_class_is_its_key_names_only(raw, expected):
    assert tool._keys(raw) == expected


class Cursor:
    def __init__(self, db, name):
        self.db, self.rows = db, []
        db.named.append(name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, text, params):
        self.db.log.append(text)
        assert params == (tool.MAX_INPUT, tool.MAX_INPUT)
        table = re.search(r'FROM (\w+) t', text).group(1)
        self.rows = list(self.db.inputs[table])

    def fetchmany(self, n):
        batch, self.rows = self.rows[:n], self.rows[n:]
        return batch


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class FakeDB:
    def __init__(self, read_only='on'):
        self.read_only, self.log, self.named, self.depth = read_only, [], [], 0
        self.inputs = {
            'cj_run_record': [('read', b'{"messages":[],"response_mode":"lio-answer.1"}'), ('erased', None)],
            'cj_run_step_usage': [('read', b'{"messages":[]}')] * 250 + [('oversize', None)],
            'cj_run_metered_operation': [('read', b'{"messages":[],"structured_profile":{}}'), ('read', b'[]')],
        }

    @contextlib.contextmanager
    def transaction(self):
        self.depth += 1
        yield
        self.depth -= 1

    def cursor(self, name):
        assert self.depth == 1
        return Cursor(self, name)

    def execute(self, text):
        assert self.depth == 1, 'every statement inside the one transaction'
        self.log.append(text)
        if text.startswith('SET'):
            return None
        if 'transaction_read_only' in text:
            return Rows([(self.read_only == 'on',)])
        if text is tool.CLEANUP_OPERATIONS:
            return Rows([(4, 0, 0, 1)])
        if text is tool.CLEANUP_STEPS:
            return Rows([('business/message', 'in_progress', 4), ('Some Value', 'odd', 1)])
        if text is tool.FENCE:
            return Rows([('action', 4), ('item', 4)])
        if text is tool.MANIFEST:
            return Rows([(4, 1)])
        if text is tool.ITEMS:
            return Rows([('withdrawn', 4)])
        raise AssertionError(text)


def test_readback_runs_in_one_read_only_transaction_and_prints_counts_only():
    db = FakeDB()
    got = tool.readback(db)
    assert db.log[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert db.log[1].startswith('SET LOCAL statement_timeout')
    assert got['cleanup'] == dict(memory_operations=4, blocked=0, without_steps=0, subjects=1,
                                  steps={'business/message in_progress': 4, '<other> <other>': 1})
    assert got['erasure'] == dict(fence={'action': 4, 'item': 4}, fence_action=4, manifest=4, manifest_scopes=1,
                                  action_equals_manifest=True, item_status={'withdrawn': 4})
    assert got['inputs'] == {
        'cj_run_record.usage_input_bytes': {'<erased>': 1, 'messages,response_mode': 1},
        'cj_run_step_usage.input_bytes': {'messages': 250, '<oversize>': 1},
        'cj_run_metered_operation.input_bytes': {'messages,structured_profile': 1, 'not_object': 1},
    }
    assert len(db.named) == 3
    text = json.dumps(got)
    assert 'lio-answer.1' not in text   # values never leave the tool


def test_readback_refuses_a_writable_transaction():
    with pytest.raises(RuntimeError, match='read-only'):
        tool.readback(FakeDB(read_only='off'))


def test_wrapper_takes_no_arguments(capsys):
    assert wrapper().main(['anything']) == 2


def test_wrapper_sends_the_tool_on_stdin_and_fixed_words_only(monkeypatch, capsys):
    module = wrapper()
    seen = {}

    def run(argv, input, **kwargs):
        seen.update(argv=argv, input=input)
        return subprocess.CompletedProcess(argv, 0, b'noise\n{"result":"MEMORY_ERASURE_READBACK","cleanup":{}}\n', b'')

    monkeypatch.setattr(module.subprocess, 'run', run)
    assert module.main([]) == 0
    assert seen['input'] == Path(tool.__file__).read_bytes()
    assert seen['argv'][-9:] == ['timeout', '120', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']
    assert all(re.fullmatch(r'[A-Za-z0-9_./@=:-]+', word) for word in seen['argv'][1:])
    assert json.loads(capsys.readouterr().out)['result'] == 'MEMORY_ERASURE_READBACK'


@pytest.mark.parametrize('code,out', [(0, b'{"result":"OTHER"}\n'), (0, b'not json\n'), (2, b''), (0, b'')])
def test_wrapper_fails_on_anything_but_the_tool_answer(code, out, monkeypatch):
    module = wrapper()
    monkeypatch.setattr(module.subprocess, 'run',
                        lambda argv, input, **kw: subprocess.CompletedProcess(argv, code, out, b'{"detail":"x"}'))
    assert module.main([]) == 1
