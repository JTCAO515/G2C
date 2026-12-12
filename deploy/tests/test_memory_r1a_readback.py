"""R-1a (#2665) read-only counts before migration 0071: fixed statements, one READ ONLY transaction, counts only."""
import contextlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess

import pytest

from deploy.hk import memory_r1a_readback_tool as tool

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'deploy' / 'release-tools' / 'memory-r1a-readback.py'


def wrapper():
    spec = importlib.util.spec_from_file_location('memory_r1a_readback', WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STATEMENTS = [tool.SCOPES, tool.WITHDRAWN, tool.ITEM_ROWS, tool.PG_KIND, tool.JOB_ROWS]


@pytest.mark.parametrize('text', STATEMENTS)
def test_every_statement_is_a_plain_select(text):
    assert text.strip().upper().startswith('SELECT')
    words = set(re.findall(r'[A-Za-z_]+', text.upper()))
    assert not words & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'ALTER', 'DROP', 'CREATE', 'GRANT', 'COPY', 'CALL',
                        'DO', 'LOCK', 'VACUUM', 'SET', 'NOTIFY', 'PG_TERMINATE_BACKEND', 'NEXTVAL', 'SETVAL', 'FOR'}
    assert '{' not in text   # nothing is formatted into a statement


def test_tool_takes_no_input():
    source = Path(tool.__file__).read_text()
    assert 'sys.stdin' not in source and 'sys.argv' not in source and 'input(' not in source
    assert '.format(' not in source and not re.search(r'\bf[\'"]', source)


def test_sensitive_is_the_application_pattern():
    from cj_api import lio_memory_preferences
    assert tool.SENSITIVE.pattern == lio_memory_preferences._SENSITIVE.pattern
    assert tool.SENSITIVE.flags == lio_memory_preferences._SENSITIVE.flags
    for text in ('我对花生过敏', 'I eat halal food', 'we like a slow pace', '', None):
        assert tool.sensitive(text) == lio_memory_preferences.sensitive(text)


def test_columns_the_groups_read_exist():
    # schema.sql + 0021 are the only definitions of cj_memory_item's status/extent/subject/context_kind; kind is not
    # a column, so it comes from original_input. The allowed values are the CHECK constraints'.
    schema = (ROOT / 'backend' / 'memory' / 'schema.sql').read_text()
    typed = (ROOT / 'backend' / 'migrations' / '0021_memory_typed_context.sql').read_text()
    assert "status IN ('active','candidate','disabled','withdrawn')" in schema
    assert "extent IN ('long_term','current')" in schema
    assert 'subject text NOT NULL' in schema and 'original_input bytea NOT NULL' in schema
    assert ' kind ' not in schema.split('CREATE TABLE cj_memory_item(')[1].split(';')[0]
    assert "context_kind IN ('legacy','travel')" in typed
    assert tool.STATUSES == ('active', 'candidate', 'disabled', 'withdrawn')
    altered = [p.name for p in (ROOT / 'backend' / 'migrations').glob('*.sql')
               if re.search(r'ALTER TABLE cj_memory_item\b(?! (ENABLE|FORCE) ROW LEVEL SECURITY)', p.read_text())]
    assert altered == ['0021_memory_typed_context.sql']
    # The manifest the withdrawn split joins on is keyed (scope, item_id).
    erasure = (ROOT / 'backend' / 'migrations' / '0044_memory_item_erasure.sql').read_text()
    assert 'UNIQUE(scope,item_id)' in erasure


def test_subjects_are_decision_2():
    adr = (ROOT / 'docs' / 'adr' / '0015-memory-data-model.md').read_text()
    row = next(line for line in adr.splitlines() if line.startswith('| 谁的 |'))
    relations = re.findall(r'`([a-z]+)`', row.split('关系词表以本 ADR 为准：', 1)[1].split('。', 1)[0])
    assert tuple(relations) == tool.RELATIONS
    assert tool.SUBJECTS == {'self', 'party'} | {'companion:' + r for r in relations}


def test_stop_wording_is_the_adr():
    adr = (ROOT / 'docs' / 'adr' / '0015-memory-data-model.md').read_text()
    for text in (tool.STOP_PARSE, tool.STOP_SUBJECT) + tool.NOT_READ_HERE:
        assert '  - ' + text + '；' in adr or '  - ' + text + '。' in adr


# --- the kind the tool reads equals what the application's parser reads --------------------------------------------

def packed(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def command(**changes):
    value = dict(operation_id='lio-memory-op-v1:' + 'a' * 64, item_id='lio-memory-item-v1:' + 'b' * 64,
                 subject='self', slot='travel.pace', kind='preference', text='我们喜欢慢一点的节奏',
                 extent='long_term', context_id=None, source_id='lio-memory-source-v1:' + 'c' * 64,
                 source_version=1, occurred_at='2026-12-01')
    value.update(changes)
    return value


def typed(**changes):
    value = command(source_id='manual-v2:' + 'd' * 64)
    value.update(version='MEMORY-command.2', context_kind='legacy', context_version=None)
    value.update(changes)
    return value


TRAVEL = dict(extent='current', context_id='travel-ctx-1', context_kind='travel', context_version=3)

SAMPLES = [
    packed(command()),
    packed(command(kind='inference', text='可能喜欢安静的酒店')),
    packed(command(kind='fact', subject='party', slot='diet.spicy', text='We avoid very spicy food')),
    packed(command(extent='current', context_id='chat-1', kind='experience', text='昨天去了外滩')),
    json.dumps(command(text='我对花生过敏'), ensure_ascii=True).encode(),           # Lio's escaped bytes
    packed(typed()),
    packed(typed(**TRAVEL)),
    packed(typed(subject='companion:child', text='孩子喜欢动物园')),
    # refused by the application
    b'{"kind":"fact",' + packed(command())[1:],                                     # duplicate key: jsonb keeps last
    packed(dict(command(), extra=1)),
    packed(command(kind='opinion')),
    packed(command(kind=1)),
    packed(command(text='   ')),
    packed(command(text='x' * 4097)),
    packed(command(context_id='chat-1')),                                            # long_term with a context
    packed(command(extent='current')),
    packed(command(source_version=0)),
    packed(command(source_version=True)),
    packed(command(source_version=1.0)),
    packed(typed(version='MEMORY-command.3')),
    packed(typed(context_kind='travel')),
    packed(typed(**dict(TRAVEL, context_version=0))),
    packed(typed(**dict(TRAVEL, context_id='t' * 4097))),
    json.dumps(typed(text='\ud800')).encode(),                                       # lone surrogate: repack fails
    json.dumps(command(text='\ud800')).encode(),                                     # ...but schema 1 keeps it
    json.dumps(command(text='a\u0000b')).encode(),                                   # jsonb refuses; Python keeps
    packed(command()).replace(b'"source_version":1', b'"source_version":NaN'),
    packed(command()) + b' ' * (tool.LIMIT - len(packed(command())) + 1),           # one byte over the limit
    packed(command()) + b' ' * (tool.LIMIT - len(packed(command()))),               # exactly the limit
    b'\xff\xfe' + packed(command()),
    b'[1,2]',
    b'"text"',
    b'{"kind":',
    b'',
]


def application(raw):
    from cj_memory.domain import InvalidInput
    from cj_memory.typed import parse_stored
    try:
        parsed = parse_stored(raw)
    except InvalidInput:
        return None
    return parsed.schema_version, parsed.kind, parsed.text


@pytest.mark.parametrize('raw', SAMPLES)
def test_kind_is_the_application_parse(raw):
    assert tool.parse_stored(raw) == application(raw)


@pytest.mark.parametrize('raw', [s for s in SAMPLES if application(s) is None or application(s)[0] == 1])
def test_schema_1_kind_is_command_parse(raw):
    from cj_memory.domain import Command, InvalidInput
    try:
        expected = Command.parse(raw).kind
    except InvalidInput:
        expected = None
    found = tool.parse_stored(raw)
    assert (None if found is None or found[0] != 1 else found[1]) == expected


def test_samples_cover_both_schemas_and_refusals():
    found = [tool.parse_stored(raw) for raw in SAMPLES]
    assert {f[0] for f in found if f} == {1, 2}
    assert sum(f is None for f in found) >= 20


def test_too_deep_json_is_refused_not_raised():
    assert tool.parse_stored(b'[' * 5000 + b']' * 5000) is None


@pytest.mark.parametrize('raw,expected', [
    (b'{"kind":"fact"}', True), (b'\xff', False), (b'{"text":"a\x00"}', False), (b'\xed\xa0\x80', False),
    ('ok 中文'.encode(), True),
])
def test_utf8_is_what_convert_from_accepts(raw, expected):
    assert tool._utf8(raw) is expected


# --- history job batches -------------------------------------------------------------------------------------------

def message(text):
    original = dict(version='MESSAGE-send.2', conversation_id='c1', message_id='m1', text=text, trip_id=None,
                    creation_intent=None)
    return dict(receipt=dict(message_id='m1', sequence=1), original_utf8=json.dumps(original, ensure_ascii=False))


def batch(version, *texts, document=None):
    value = dict(version=version, source={}, mode='incremental', messages=[message(t) for t in texts])
    if document is not None:
        value['decision'] = dict(content_utf8=json.dumps(document, ensure_ascii=True))
    return json.dumps(value, ensure_ascii=True, sort_keys=True).encode('ascii')


@pytest.mark.parametrize('raw,expected', [
    (batch('CJ020-lio.1', '我是穆斯林，只吃清真'), ('CJ020-lio.1', True)),            # escaped as \uXXXX in the bytes
    (batch('CJ020-lio.1', '我们想慢慢逛'), ('CJ020-lio.1', False)),
    (batch('CJ020-internal.2', 'hello', 'my knee isn’t great, bad knees'), ('CJ020-internal.2', True)),
    (batch('CJ020-internal.1', 'hello'), ('CJ020-internal.1', False)),
    (batch('CJ020-decision.1', 'ok', document=dict(days=[dict(note='晚饭去清真餐厅')])), ('CJ020-decision.1', True)),
    (batch('CJ020-decision.1', 'ok', document=dict(days=[dict(note='晚饭')])), ('CJ020-decision.1', False)),
    (batch('CJ020-future.9', 'hello'), ('<other>', False)),
    (b'not json', None),
    (json.dumps(dict(version='CJ020-lio.1', messages=[dict(original_utf8='{')])).encode(), None),
    (json.dumps(dict(version='CJ020-lio.1', messages=[dict(original_utf8='{"text":1}')])).encode(), None),
    (json.dumps(dict(version='CJ020-lio.1')).encode(), None),
    (batch('CJ020-decision.1', 'ok'), None),                                         # decision without a document
])
def test_batch_class(raw, expected):
    assert tool.batch_class(raw) == expected


def test_batch_matches_the_codec_shape():
    # messages[].original_utf8 is the committed MESSAGE command; its `text` is the traveler's original (codec.py).
    codec = (ROOT / 'backend' / 'memory_jobs' / 'cj_memory_jobs' / 'codec.py').read_text()
    assert "messages.append({'receipt': asdict(r), 'original_utf8': row.original_utf8.decode('utf-8')})" in codec
    assert "json.loads(original)['text']" in codec
    decision = (ROOT / 'backend' / 'memory_jobs' / 'cj_memory_jobs' / 'decision_batch.py').read_text()
    assert "content_utf8=decision.content.decode('utf-8')" in decision
    versions = set()
    for name in ('codec.py', 'lio_batch.py', 'decision_batch.py'):
        text = (ROOT / 'backend' / 'memory_jobs' / 'cj_memory_jobs' / name).read_text()
        versions |= set(re.findall(r"'(CJ020-[a-z]+\.\d)'", text))
    assert versions == set(tool.BATCH_VERSIONS)


# --- the read against a fake connection ----------------------------------------------------------------------------

class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class Cursor:
    def __init__(self, db, name):
        self.db, self.rows = db, []
        db.named.append(name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, text, params):
        assert params == (tool.MAX_INPUT,)
        self.db.log.append(text)
        if text is tool.ITEM_ROWS:
            self.rows = [r[:4] + (None if r[4] is None else memoryview(r[4]),) for r in self.db.items]
        elif text is tool.JOB_ROWS:
            self.rows = [(None if raw is None else memoryview(raw),) for raw in self.db.jobs]
        else:
            raise AssertionError(text)

    def fetchmany(self, n):
        assert 1 <= n <= tool.BATCH
        batch, self.rows = self.rows[:n], self.rows[n:]
        return batch


def pg_kind(raw):
    """What PostgreSQL 17 answers for convert_from(raw,'UTF8')::jsonb->>'kind', for the bytes the tests use."""
    text = raw.decode('utf-8')
    if '\\u0000' in text or '\\ud800' in text or 'NaN' in text:
        return False, None
    try:
        value = json.loads(text)   # jsonb keeps the last of duplicate keys, as json.loads does
    except ValueError:
        return False, None
    kind = value.get('kind') if type(value) is dict else None
    return True, None if kind is None else (kind if type(kind) is str else json.dumps(kind))


class FakeDB:
    def __init__(self, items=(), jobs=(), read_only='on', superuser='on'):
        self.items, self.jobs = list(items), list(jobs)
        self.read_only, self.superuser, self.log, self.named, self.depth = read_only, superuser, [], [], 0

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
        if text.startswith('SET'):
            return None
        if 'transaction_read_only' in text:
            return Rows([(self.read_only == 'on',)])
        if 'is_superuser' in text:
            return Rows([(self.superuser == 'on',)])
        if text is tool.SCOPES:
            return Rows([(len(self.items), len({r[5] for r in self.items}))])
        if text is tool.WITHDRAWN:
            withdrawn = [r for r in self.items if r[0] == 'withdrawn']
            return Rows([(sum(r[6] for r in withdrawn), sum(not r[6] for r in withdrawn))])
        if text is tool.PG_KIND:
            held, ok = params
            assert len(held) == len(ok) <= tool.BATCH and all(type(b) is bytes for b in held)
            return Rows([(n, *(pg_kind(b) if good else (False, None))) for n, (b, good) in enumerate(zip(held, ok), 1)])
        raise AssertionError(text)


def item(raw, status='active', extent='long_term', context_kind='legacy', subject='self', scope='scope-A',
         manifest=False):
    return (status, extent, context_kind, subject, raw, scope, manifest)


SECRET = '我对花生过敏'


def clean_items():
    return [item(packed(command())),
            item(packed(command(kind='inference', text='可能喜欢安静')), status='candidate', scope='scope-B'),
            item(packed(command(text=SECRET)), status='withdrawn', manifest=True),
            item(packed(command(text='礼拜天想去教堂')), status='withdrawn', scope='scope-B'),
            item(packed(typed(**TRAVEL)), extent='current', context_kind='travel', subject='self')] * 6


def clean_jobs():
    return [batch('CJ020-lio.1', '我是穆斯林'), batch('CJ020-lio.1', '慢慢逛'), b'junk', None] * 7


def test_readback_runs_in_one_read_only_transaction_and_prints_counts_only():
    db = FakeDB(clean_items(), clean_jobs())
    got = tool.readback(db)
    assert db.log[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    assert db.log[1].startswith('SET LOCAL statement_timeout')
    assert db.named == ['c9_r1a_items', 'c9_r1a_jobs']
    assert got == dict(
        items=dict(rows=30, scopes=2, groups={
            'active long_term legacy self preference': 6, 'active current travel self preference': 6,
            'candidate long_term legacy self inference': 6, 'withdrawn long_term legacy self preference': 12}),
        withdrawn=dict(with_manifest=6, without_manifest=6),
        parse=dict(cast_failed=0, kind_mismatch=0, python_rejected=0, oversize=0, schema={'1': 24, '2': 6}),
        sensitive=dict(items=12, history_jobs=7),
        jobs=dict(jobs=28, unreadable=7, oversize=7, by_version={'CJ020-lio.1': 14}),
        stop=[], not_read_here=list(tool.NOT_READ_HERE))
    assert list(got['items']['groups'].values()) == sorted(got['items']['groups'].values(), reverse=True)


def test_output_holds_no_input_text():
    items = clean_items() + [item(packed(command(subject='companion:Alice Wang', text='Alice 的护照号 E12345678')),
                                  subject='companion:Alice Wang', scope='scope-secret-123'),
                             item(packed(command(kind='opinion', text='private-opinion-text')), subject='张三'),
                             item(b'{"kind":"fact",' + packed(command(text='dup-key-text'))[1:])]
    got = tool.readback(FakeDB(items, clean_jobs()))
    text = json.dumps(got, ensure_ascii=False)
    for needle in (SECRET, '穆斯林', '慢慢逛', 'Alice', 'E12345678', '张三', 'scope-', 'private-opinion', 'dup-key',
                   'lio-memory', 'manual-v2', 'travel-ctx', 'travel.pace', '2026-12-01', 'aaaa', 'bbbb'):
        assert needle not in text
    assert set(re.findall(r'"([^"]*)"', text)) <= (
        {'items', 'rows', 'scopes', 'groups', 'withdrawn', 'with_manifest', 'without_manifest', 'parse', 'cast_failed',
         'kind_mismatch', 'python_rejected', 'oversize', 'schema', '1', '2', 'sensitive', 'history_jobs', 'jobs',
         'unreadable', 'by_version', 'stop', 'not_read_here'}
        | set(tool.BATCH_VERSIONS) | {tool.STOP_PARSE, tool.STOP_SUBJECT} | set(tool.NOT_READ_HERE)
        | {' '.join(k) for k in __import__('itertools').product(
            tool.STATUSES + ('<other>',), tool.EXTENTS + ('<other>',), tool.CONTEXT_KINDS + ('<other>',),
            sorted(tool.SUBJECTS) + ['<other>'], tool.KINDS + ('<unparsed>',))})


@pytest.mark.parametrize('extra,parse,stop', [
    ([], dict(cast_failed=0, kind_mismatch=0, python_rejected=0, oversize=0), []),
    ([item(json.dumps(command(text='a\u0000b')).encode())],                       # jsonb refuses \u0000
     dict(cast_failed=1, kind_mismatch=0, python_rejected=0, oversize=0), [tool.STOP_PARSE]),
    ([item(b'\xff\xfe{}')], dict(cast_failed=1, kind_mismatch=0, python_rejected=1, oversize=0), [tool.STOP_PARSE]),
    ([item(b'{"kind":"fact",' + packed(command())[1:])],                          # duplicate key: PG reads one, Python none
     dict(cast_failed=0, kind_mismatch=1, python_rejected=1, oversize=0), [tool.STOP_PARSE]),
    ([item(b'[1]')], dict(cast_failed=0, kind_mismatch=1, python_rejected=1, oversize=0), [tool.STOP_PARSE]),
    ([item(None)], dict(cast_failed=0, kind_mismatch=0, python_rejected=0, oversize=1), [tool.STOP_PARSE]),
    ([item(packed(command(subject='companion:aunt')), subject='companion:aunt')],
     dict(cast_failed=0, kind_mismatch=0, python_rejected=0, oversize=0), [tool.STOP_SUBJECT]),
    ([item(packed(command(subject='companion:child', kind='opinion')), subject='companion:child'),
      item(packed(command()), subject='Self')],
     dict(cast_failed=0, kind_mismatch=1, python_rejected=1, oversize=0), [tool.STOP_PARSE, tool.STOP_SUBJECT]),
])
def test_stop_points(extra, parse, stop):
    got = tool.readback(FakeDB(clean_items() + extra))
    assert {k: v for k, v in got['parse'].items() if k != 'schema'} == parse
    assert got['stop'] == stop


def test_subject_outside_decision_2_is_counted_not_printed():
    got = tool.readback(FakeDB([item(packed(command(subject='companion:Bob')), subject='companion:Bob'),
                                item(packed(command(subject='companion:spouse')), subject='companion:spouse')]))
    assert got['items']['groups'] == {'active long_term legacy <other> preference': 1,
                                      'active long_term legacy companion:spouse preference': 1}


def test_readback_refuses_a_writable_transaction():
    with pytest.raises(RuntimeError, match='read-only'):
        tool.readback(FakeDB(read_only='off'))


def test_readback_refuses_anyone_but_the_superuser_operator():
    with pytest.raises(RuntimeError, match='operator'):
        tool.readback(FakeDB(superuser='off'))


def test_readback_stops_at_its_deadline(monkeypatch):
    clock = iter([0.0] + [0.0] * 2 + [tool.DEADLINE + 1] * 1000)
    monkeypatch.setattr(tool.time, 'monotonic', lambda: next(clock))
    with pytest.raises(RuntimeError, match='longer than'):
        tool.readback(FakeDB(clean_items(), clean_jobs()))


def test_readback_checks_its_deadline_before_pg_kind(monkeypatch):
    clock = iter([0.0, 0.0] + [tool.DEADLINE + 1] * 1000)   # start, first batch fetched in time, then over
    monkeypatch.setattr(tool.time, 'monotonic', lambda: next(clock))
    db = FakeDB(clean_items(), clean_jobs())
    with pytest.raises(RuntimeError, match='longer than'):
        tool.readback(db)
    assert tool.PG_KIND not in db.log


class ShortKind(FakeDB):
    def __init__(self, *args, answer, **kwargs):
        super().__init__(*args, **kwargs)
        self.answer = answer

    def execute(self, text, params=None):
        rows = super().execute(text, params)
        return Rows(self.answer(rows.fetchall())) if text is tool.PG_KIND else rows


@pytest.mark.parametrize('answer', [lambda rows: rows[:-1], lambda rows: rows + rows[-1:],
                                    lambda rows: rows[1:] + rows[:1], lambda rows: []])
def test_readback_refuses_pg_kind_rows_that_do_not_match_its_inputs(answer):
    with pytest.raises(RuntimeError, match='PG_KIND answered'):
        tool.readback(ShortKind(clean_items(), clean_jobs(), answer=answer))


def test_the_deadline_leaves_room_for_one_fetch_and_one_pg_kind_under_the_remote_timeout():
    remote = wrapper().REMOTE
    assert remote[0] == 'timeout'
    assert tool.DEADLINE + 20 + 20 < int(remote[1])          # statement_timeout is 20 s


# --- the release-tools wrapper -------------------------------------------------------------------------------------

@pytest.mark.parametrize('argv', [['anything'], ['--sql', 'SELECT 1'], [''], ['-h']])
def test_wrapper_takes_no_arguments(argv, monkeypatch):
    module = wrapper()
    monkeypatch.setattr(module.subprocess, 'run', lambda *a, **k: pytest.fail('no ssh with arguments'))
    assert module.main(argv) == 2


def test_wrapper_sends_the_tool_on_stdin_and_fixed_words_only(monkeypatch, capsys):
    module = wrapper()
    seen = {}

    def run(argv, input, **kwargs):
        seen.update(argv=argv, input=input)
        return subprocess.CompletedProcess(argv, 0, b'noise\n{"result":"MEMORY_R1A_READBACK","stop":[]}\n', b'')

    monkeypatch.setattr(module.subprocess, 'run', run)
    assert module.main([]) == 0
    assert seen['input'] == Path(tool.__file__).read_bytes()
    assert seen['argv'][-9:] == ['timeout', '120', 'docker', 'exec', '-i', 'g2c-beta-postgres-1', 'python', '-B', '-']
    assert all(re.fullmatch(r'[A-Za-z0-9_./@=:-]+', word) for word in seen['argv'][1:])
    assert json.loads(capsys.readouterr().out)['result'] == 'MEMORY_R1A_READBACK'


@pytest.mark.parametrize('code,out', [(0, b'{"result":"OTHER"}\n'), (0, b'not json\n'), (2, b''), (0, b''),
                                      (0, b'{"result":"MEMORY_ERASURE_READBACK"}\n')])
def test_wrapper_fails_on_anything_but_the_tool_answer(code, out, monkeypatch):
    module = wrapper()
    monkeypatch.setattr(module.subprocess, 'run',
                        lambda argv, input, **kw: subprocess.CompletedProcess(argv, code, out, b'{"detail":"x"}'))
    assert module.main([]) == 1


def test_wrapper_names_the_configuration_keys_it_does_not_read():
    doc = wrapper().__doc__
    for key in ('CJ_LIO_PLAN_MEMORY', 'CJ_LIO_MEMORY_GUARD', 'CJ_BETA_TYPED_MEMORY_POLICY_B64',
                'CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64', 'CJ_BETA_MEMORY_RUN_POLICY_B64',
                'CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64', '/internal/v1/memory-history/jobs',
                '/internal/v1/memory-decision/jobs'):
        assert key in doc
    configuration = (ROOT / 'deploy' / 'hk' / 'configuration.py').read_text()
    for key in ('CJ_BETA_TYPED_MEMORY_POLICY_B64', 'CJ_BETA_TYPED_MEMORY_POLICY_GZIP_B64',
                'CJ_BETA_MEMORY_RUN_POLICY_B64', 'CJ_BETA_MEMORY_RUN_POLICY_GZIP_B64',
                "'CJ_LIO_PLAN_MEMORY','CJ_LIO_MEMORY_GUARD'"):
        assert key in configuration
    plan = (ROOT / 'backend' / 'message' / 'cj_message' / 'lio_plan_memory.py').read_text()
    assert "os.environ.get('CJ_LIO_PLAN_MEMORY', 'off')" in plan
    assert "os.environ.get('CJ_LIO_MEMORY_GUARD', 'off')" in plan
    jobs = (ROOT / 'backend' / 'memory_jobs' / 'cj_memory_jobs')
    assert "@app.post('/internal/v1/memory-history/jobs')" in (jobs / 'api.py').read_text()
    assert "@app.post('/internal/v1/memory-decision/jobs')" in (jobs / 'decision_api.py').read_text()
    # Neither Hong Kong process wires an extraction host or an automatic producer.
    worker = (ROOT / 'scripts' / 'run_worker.py').read_text()
    for name in ('collection_app', 'cj_memory_jobs.local_app', 'erasure_app', 'ConversationProducer', 'decision_api'):
        assert name not in configuration and name not in worker
