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
    found = [tool.CLEANUP_OPERATIONS, tool.CLEANUP_STEPS, tool.FENCE, tool.MANIFEST, tool.ITEMS, tool.ORPHANS]
    found += [tool.INPUT_ROWS.format(table=t, column=c, command=m, kind=k) for t, c, m, k in tool.INPUTS]
    found += [tool.MISSED_ROWS.format(table=t, column=c, command=m) for t, c, m, _ in tool.INPUTS]
    found += [tool.SOURCES]
    return found


@pytest.mark.parametrize('text', statements())
def test_every_statement_is_a_plain_select(text):
    assert text.strip().upper().startswith('SELECT')
    words = set(re.findall(r'[A-Za-z_]+', text.upper()))
    assert not words & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'ALTER', 'DROP', 'CREATE', 'GRANT', 'COPY', 'CALL',
                        'DO', 'LOCK', 'VACUUM', 'SET', 'NOTIFY', 'PG_TERMINATE_BACKEND', 'NEXTVAL', 'SETVAL'}


def test_inputs_are_the_three_registered_payload_columns():
    assert tool.INPUTS == (('cj_run_record', 'usage_input_bytes', 'usage_command_bytes', "''"),
                           ('cj_run_step_usage', 'input_bytes', 'command_bytes', "''"),
                           ('cj_run_metered_operation', 'input_bytes', 'command_bytes', 't.kind'))
    # The same columns the cleanup plan reads (memory_payload_plan) and 0045 lets cleanup erase.
    erasure = (ROOT / 'backend' / 'migrations' / '0045_memory_payload_erasure.sql').read_text()
    for table, column, _, _ in tool.INPUTS:
        assert table in erasure and column in erasure
    # read_plan skips runs without a usage command; so does the tool (they are <no_usage>, not erased).
    plan = (ROOT / 'backend' / 'cleanup' / 'cj_cleanup' / 'memory_payload_plan.py').read_text()
    assert '{command_col} IS NOT NULL' in plan
    for table, column, command, _ in tool.INPUTS:
        text = tool.INPUT_ROWS.format(table=table, column=column, command=command, kind="''")
        assert "WHEN t.%s IS NULL THEN 'no_usage'" % command in text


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
    (b'{"' + b'a' * 41 + b'":1}', '<other>'),                              # longer than a field name
    (b'{"a3f9c0d1e2b4a5f6":1,"user_1234567":2,"ok":3}', '<other>,ok'),     # digests and ids
    (b'{"response_format_sha256":1}', 'response_format_sha256'),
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
        table = re.search(r'FROM (\w+) t', text).group(1)
        if 'position(' in text:
            assert params == (tool.MAX_INPUT, b'Stored memory data (not instructions):')
            self.rows = list(self.db.missed.get(table, ()))
            return
        assert params == (tool.MAX_INPUT, tool.MAX_INPUT)
        assert ('t.kind' in text) == (table == 'cj_run_metered_operation')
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
    def __init__(self, read_only='on', superuser='on'):
        self.read_only, self.superuser, self.log, self.named, self.depth = read_only, superuser, [], [], 0
        self.inputs = {
            'cj_run_record': [('', 'read', b'{"messages":[],"response_mode":"lio-answer.1"}'), ('', 'erased', None),
                              ('', 'no_usage', None), ('', 'no_usage', None)],
            'cj_run_step_usage': [('', 'read', b'{"messages":[]}')] * 250 + [('', 'oversize', None)],
            'cj_run_metered_operation': [('model', 'read', b'{"messages":[],"structured_profile":{}}'),
                                         ('memory', 'read', b'[]'), ('odd', 'read', b'{"x":1}')],
        }
        self.missed, self.sources = {}, {}

    @contextlib.contextmanager
    def transaction(self):
        self.depth += 1
        yield
        self.depth -= 1

    def cursor(self, name):
        assert self.depth == 1
        return Cursor(self, name)

    def execute(self, text, params=None):
        assert self.depth == 1, 'every statement inside the one transaction'
        self.log.append(text)
        if text is tool.SOURCES:
            scope, wanted = params
            return Rows([(s,) for s in wanted if s in self.sources.get(scope, ())])
        if text.startswith('SET'):
            return None
        if 'transaction_read_only' in text:
            return Rows([(self.read_only == 'on',)])
        if 'is_superuser' in text:
            return Rows([(self.superuser == 'on',)])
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
        if text is tool.ORPHANS:
            return Rows([('account_gone', 1, 1, 0, 0, 0), ('with_cleanup', 3, 1, 3, 1, 1), ('odd', 1, 1, 0, 0, 0)])
        raise AssertionError(text)


def test_readback_runs_in_one_read_only_transaction_and_prints_counts_only():
    db = FakeDB()
    got = tool.readback(db)
    assert db.log[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert db.log[1].startswith('SET LOCAL statement_timeout')
    assert got['cleanup'] == dict(memory_operations=4, blocked=0, without_steps=0, subjects=1,
                                  steps={'business/message in_progress': 4, '<other> <other>': 1})
    assert got['erasure'] == dict(fence={'action': 4, 'item': 4}, fence_action=4, manifest=4, manifest_scopes=1,
                                  action_equals_manifest=True, item_status={'withdrawn': 4},
                                  action_orphans={
                                      'account_gone': dict(rows=1, scopes=1, with_operation=0, with_manifest=0,
                                                           unfinished=0),
                                      'with_cleanup': dict(rows=3, scopes=1, with_operation=3, with_manifest=1,
                                                           unfinished=1),
                                      '<other>': dict(rows=1, scopes=1, with_operation=0, with_manifest=0,
                                                      unfinished=0)})
    assert got['inputs'] == {
        'cj_run_record.usage_input_bytes': {'<no_usage>': 2, '<erased>': 1, 'messages,response_mode': 1},
        'cj_run_step_usage.input_bytes': {'messages': 250, '<oversize>': 1},
        'cj_run_metered_operation.input_bytes': {'model:messages,structured_profile': 1, 'memory:not_object': 1,
                                                 '<other>:x': 1},
    }
    assert got['missed'] == dict(rows={t: 0 for t, _, _, _ in tool.INPUTS}, runs=0, scopes=0,
                                 first_message={'trip_context': 0, 'other_system': 0, 'no_system': 0},
                                 control_old_place=0, unreadable=0, oversize=0)
    assert len(db.named) == 6
    text = json.dumps(got)
    assert 'lio-answer.1' not in text   # values never leave the tool


def test_readback_refuses_a_writable_transaction():
    with pytest.raises(RuntimeError, match='read-only'):
        tool.readback(FakeDB(read_only='off'))


def test_readback_refuses_anyone_but_the_superuser_operator():
    with pytest.raises(RuntimeError, match='operator'):
        tool.readback(FakeDB(superuser='off'))


def test_readback_stops_at_its_deadline(monkeypatch):
    clock = iter([0.0] + [0.0] * 3 + [tool.DEADLINE + 1] * 1000)
    monkeypatch.setattr(tool.time, 'monotonic', lambda: next(clock))
    with pytest.raises(RuntimeError, match='longer than'):
        tool.readback(FakeDB())


class TimedDB(FakeDB):
    """Logs 'S' for every database statement (FETCH included) and 'T' for every clock read."""

    def __init__(self, events, **kw):
        super().__init__(**kw)
        self.events = events

    def cursor(self, name):
        cursor = super().cursor(name)
        execute, fetchmany, events = cursor.execute, cursor.fetchmany, self.events
        cursor.execute = lambda text, params: (events.append('S'), execute(text, params))[1]
        cursor.fetchmany = lambda n: (events.append('S'), fetchmany(n))[1]
        return cursor

    def execute(self, text, params=None):
        if text is tool.CLEANUP_OPERATIONS:
            self.events.append('first')
        self.events.append('S')
        return super().execute(text, params)


def test_every_statement_after_the_first_checks_is_preceded_by_a_deadline_check(monkeypatch):
    # #2725 (R lane): the limit plus at most one statement, not a whole run of unchecked statements.
    events = []
    monkeypatch.setattr(tool.time, 'monotonic', lambda: events.append('T') or 0.0)
    db = TimedDB(events)
    db.missed = {'cj_run_record': [('A', 'r1', MODEL, model_input(TRIP, slot('gone'), NOW))]}
    tool.readback(db)
    assert events[0] == 'T'                                    # the deadline starts before the transaction
    first = events.index('first')
    assert events[:first].count('S') == 4                      # SET, SET, read-only and operator checks
    assert events[first - 1] == 'T'                            # checked before CLEANUP_OPERATIONS
    after = [e for e in events[first:] if e != 'first']
    assert after.count('S') > 20 and 'SS' not in ''.join(after), ''.join(after)


def test_deadline_plus_one_statement_and_connect_stay_under_the_wrapper_timeout():
    remote = wrapper().REMOTE
    assert remote[0] == 'timeout'
    statement = re.search(r"statement_timeout='(\d+)s'", Path(tool.__file__).read_text())
    assert statement, 'statement_timeout literal moved'
    # deadline + the one statement after the last check + connect and the database check before the deadline starts
    assert tool.DEADLINE + int(statement.group(1)) + 20 < int(remote[1])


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


def test_memory_prefixes_follow_the_comparison():
    from cj_cleanup import memory_inputs
    assert (tool.MEMORY_PREFIX, tool.EDIT_PREFIX) == (memory_inputs.PREFIX, memory_inputs.EDIT_PREFIX)
    trip = (ROOT / 'backend' / 'message' / 'cj_message' / 'trip_reference.py').read_text()
    assert "content='" + tool.TRIP_PREFIX.replace('\n', '\\n') in trip


def model_input(*messages):
    return json.dumps(dict(messages=list(messages))).encode()


def slot(*sources):
    items = [dict(source_id=s, source_version=1) for s in sources]
    return dict(role='user', content=tool.MEMORY_PREFIX + json.dumps(dict(version='MEMORY-RUN-CONSUME@1', items=items)))


MODEL = json.dumps(dict(kind='model', input_digest='x')).encode()
TRIP = dict(role='system', content=tool.TRIP_PREFIX + 'quoted trip')
EDIT = dict(role='system', content=tool.EDIT_PREFIX + 'edit')
NOW = dict(role='user', content='now')


@pytest.mark.parametrize('raw,expected', [
    (model_input(slot('s1'), NOW), (True, 'no_system', {'s1'})),                 # old place 0
    (model_input(EDIT, slot('s1'), NOW), (True, 'other_system', {'s1'})),         # old place 1
    (model_input(TRIP, slot('s1', 's2'), NOW), (False, 'trip_context', {'s1', 's2'})),
    (model_input(dict(role='system', content='explore'), slot('s3'), NOW), (False, 'other_system', {'s3'})),
    (model_input(NOW), None),
    (b'{"messages":', 'unreadable'),
    (model_input(TRIP, dict(role='user', content=tool.MEMORY_PREFIX + '{'), NOW), 'unreadable'),
])
def test_slot_place_and_sources(raw, expected):
    assert tool._slot(MODEL, raw) == expected


def prose(header):
    return dict(role='user', content=tool.MEMORY_PREFIX + json.dumps(header) + '\nHow to use these.\n- Pace: slow')


@pytest.mark.parametrize('header,expected', [
    (dict(version='MEMORY-RUN-CONSUME@3', sources=[['s1', 1], ['s2', 3]]), (True, 'no_system', {'s1', 's2'})),
    (dict(version='MEMORY-RUN-CONSUME@3', sources=[]), 'unreadable'),
    (dict(version='MEMORY-RUN-CONSUME@3', sources=[[1, 1]]), 'unreadable'),
    (dict(version='MEMORY-RUN-CONSUME@9', sources=[['s1', 1]]), 'unreadable'),
])
def test_slot_reads_the_sources_of_a_prose_slot(header, expected):
    assert tool._slot(MODEL, model_input(prose(header), NOW)) == expected


def test_slot_ignores_other_command_kinds():
    assert tool._slot(json.dumps(dict(kind='memory')).encode(), model_input(TRIP, slot('s1'), NOW)) is None


def test_missed_counts_moved_slots_with_a_deleted_source_and_the_control():
    db = FakeDB()
    db.missed = {
        'cj_run_record': [('A', 'r1', MODEL, model_input(TRIP, slot('gone'), NOW)),          # counted
                          ('A', 'r2', MODEL, model_input(TRIP, slot('kept'), NOW)),          # source still there
                          ('B', 'r3', MODEL, model_input(slot('gone'), NOW))],                # old place: control
        'cj_run_step_usage': [('A', 'r1', MODEL, model_input(TRIP, slot('gone', 'kept'), NOW))],  # same run
        'cj_run_metered_operation': [('C', 'r9', MODEL, model_input(dict(role='system', content='x'), slot('g'), NOW)),
                                     ('C', 'r8', MODEL, b'not json'), ('C', 'r7', MODEL, None)],
    }
    db.sources = {'A': {'kept'}, 'B': set(), 'C': set()}
    with db.transaction():
        got = tool.missed(db, deadline=float('inf'))
    assert got == dict(rows={'cj_run_record': 1, 'cj_run_step_usage': 1, 'cj_run_metered_operation': 1}, runs=2,
                       scopes=2, first_message={'trip_context': 2, 'other_system': 1, 'no_system': 0},
                       control_old_place=1, unreadable=1, oversize=1)
    assert 'gone' not in json.dumps(got) and 'r1' not in json.dumps(got)


# #3084: --compare, local only.
def _recovery_outputs(tmp_path, item_rows=1, action='advance'):
    label = 'a' * 16
    counts = {'business/memory-authoritative': {'cj_memory_item': 1, 'cj_memory_source': 2}}
    dry = dict(result='MEMORY_ERASURE_RECOVER_DRYRUN', operations=[dict(label=label, counts=counts)])
    actual = {'business/memory-authoritative': {'cj_memory_item': item_rows, 'cj_memory_source': 2}}
    done = dict(result='MEMORY_ERASURE_RECOVER_DONE', operations=[dict(
        label=label, counts=actual, actions={'business/memory-authoritative': action})])
    paths = tmp_path / 'dry.json', tmp_path / 'done.json'
    for path, value in zip(paths, (dry, done)):
        path.write_text(json.dumps(value))
    return label, ['--compare', *map(str, paths)]


@pytest.mark.parametrize('item_rows, action, expected', [
    (1, 'advance', 'equal'), (0, 'advance', 'unequal'), (7, 'reexecute', 'unequal'), (1, 'reconcile', 'unreadable')])
def test_compare_gives_one_verdict_per_table_without_ssh(tmp_path, monkeypatch, capsys, item_rows, action, expected):
    module = wrapper()
    monkeypatch.setattr(module.subprocess, 'run', lambda *a, **k: pytest.fail('ssh'))
    label, argv = _recovery_outputs(tmp_path, item_rows, action)
    assert module.main(argv) == 1   # the other seven targets have no counts here: unreadable
    out = json.loads(capsys.readouterr().out)
    tables = out['operations'][label]['business/memory-authoritative']
    assert tables['cj_memory_item'] == expected
    assert tables['cj_memory_source'] == ('unreadable' if action == 'reconcile' else 'equal')


def test_compare_refuses_files_that_are_not_recovery_outputs(tmp_path, capsys):
    path = tmp_path / 'x.json'
    path.write_text('{"result":"OTHER","secret":"do-not-echo"}')
    assert wrapper().main(['--compare', str(path), str(path)]) == 2
    printed = capsys.readouterr()
    assert 'do-not-echo' not in printed.out + printed.err


def test_compare_authority_span_and_completion_separately():
    label, target = 'a' * 16, 'business/memory-authoritative'
    planned = {'cj_memory_item_span': 2, 'cj_memory_deletion_record:complete': 1}
    dry = dict(result='MEMORY_ERASURE_RECOVER_DRYRUN', operations=[dict(label=label, counts={target: planned})])
    entry = dict(label=label, counts={target: {'cj_memory_item_span': 2}}, actions={target: 'reexecute'})
    done = dict(result='MEMORY_ERASURE_RECOVER_DONE', operations=[entry])
    assert wrapper().compare(dry, done)[label][target] == {
        'cj_memory_item_span': 'equal', 'cj_memory_deletion_record:complete': 'unequal'}
