"""#3019 (coordinator 993): `s-signin-hk.py pool-memory [--single SUBJECT]`, the read-only count of the formal pool
accounts' Memory rows for C9's S23 read-back. Counts only (no text, item id, subject or scope), every statement a SELECT
in one READ ONLY transaction, `--single` refused unless on the roster and never printed. The scope the tool computes is
the application's (drift test); the PostgreSQL side runs in scripts/pg_suites.py memory_sensitive_count.
"""
import io
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

import pytest

from cj_api.local_app import ISSUER, scope_for
from deploy.hk import plugin_roster
from deploy.hk import signin_db_tool as tool

ROOT = Path(__file__).resolve().parents[2]
HK = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-hk.py'), run_name='not_main')
POOL = ['m4-synthetic-demo-' + 'pool%08d' % n for n in range(3)]
JT, OTHERS = POOL[0], POOL[1:]


def test_the_copied_scope_and_pattern_follow_the_application():
    assert tool.ISSUER == ISSUER
    for subject in POOL + ['m4-synthetic-demo-abcdefghijkl', 'x']:
        assert tool.scope_for(subject) == scope_for(ISSUER, subject)
    assert tool.POOL_SUBJECT.pattern == plugin_roster.POOL_SUBJECT.pattern == HK['POOL_SUBJECT'].pattern
    assert "POOL_RE=re.compile(r'" + plugin_roster.POOL_SUBJECT.pattern + "')" in HK['program']('pool-memory')
    assert tool.MAX_POOL_SUBJECTS == plugin_roster.MAX_POOL_SUBJECTS


def test_the_counted_values_follow_the_schema():
    schema = (ROOT / 'backend/memory/schema.sql').read_text()
    assert "status text NOT NULL CHECK(status IN ('active','candidate','disabled','withdrawn'))" in schema
    assert tool.ITEM_STATUSES == ('active', 'candidate', 'disabled', 'withdrawn')
    jobs = (ROOT / 'backend/migrations/0034_memory_history.sql').read_text()
    assert "state text NOT NULL CHECK(state IN ('pending','inflight','unknown','completed','cancelled','failed'))" in jobs
    decisions = (ROOT / 'backend/migrations/0037_memory_publication.sql').read_text()
    assert "operation text NOT NULL CHECK(operation IN ('confirm','reject'))" in decisions


def test_every_statement_is_a_select():
    for name, statement in tool.POOL_MEMORY_SQL.items():
        assert statement.startswith('SELECT ') and ';' not in statement, name
        assert not re.search(r'\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|CREATE|DROP|GRANT|COPY|CALL|DO)\b', statement,
                             re.I), name


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class FakeDB:
    """The operator connection: answers by statement; scopes counted from a fixture {scope: (items, jobs, decisions)}."""

    def __init__(self, data, *, sees_all=True):
        self.data, self.sees_all, self.statements, self.params = data, sees_all, [], []

    def execute(self, query, params=None):
        self.statements.append(query)
        self.params.append(params)
        if 'current_database()' in query:
            return Rows([('postgres', 'on')])
        if query == tool.POOL_MEMORY_SQL['sees_every_scope']:
            return Rows([(self.sees_all,)])
        scopes = params[0] if params else []
        held = {s: self.data.get(s, ([], [], [])) for s in scopes}
        if query == tool.POOL_MEMORY_SQL['with_items']:
            return Rows([(sum(1 for v in held.values() if v[0]),)])
        if query == tool.POOL_MEMORY_SQL['with_any']:
            return Rows([(sum(1 for v in held.values() if any(v)),)])
        for n, name in enumerate(('items', 'jobs', 'decisions')):
            if query == tool.POOL_MEMORY_SQL[name]:
                counts = {}
                for v in held.values():
                    for value in v[n]:
                        counts[value] = counts.get(value, 0) + 1
                return Rows(sorted(counts.items()))
        return Rows([(None,)])

    def transaction(self):
        db = self

        class Tx:
            def __enter__(self):
                db.statements.append('BEGIN')

            def __exit__(self, *exc):
                db.statements.append('END')
                return False
        return Tx()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


DATA = {tool.scope_for(JT): (['active', 'candidate'], ['completed'], ['confirm']),
        tool.scope_for(OTHERS[0]): (['candidate'], ['completed', 'failed'], []),
        tool.scope_for('m4-synthetic-demo-invite000001'): (['active'] * 5, ['completed'], ['confirm'])}   # not pool


def counts_only(value):
    """Every leaf is an int (or the fixed version string); no subject or scope anywhere in the output."""
    text = json.dumps(value)
    assert 'm4-synthetic' not in text and 'local:' not in text and ISSUER not in text
    def leaves(v):
        if isinstance(v, dict):
            for key, item in v.items():
                assert re.fullmatch(r'[a-z_]+', key) or key == 'version', key
                yield from leaves(item)
        else:
            yield v
    for leaf in leaves(value):
        assert type(leaf) is int or leaf == 'G2C-signin-pool-memory-count.1', leaf


def test_the_whole_pool_counts_only():
    db = FakeDB(DATA)
    value = tool.run(dict(action='pool_memory', subjects=POOL, single=None), connect=lambda: db)
    counts_only(value)
    assert value['roster_accounts'] == 3 and set(value['groups']) == {'pool'}
    pool = value['groups']['pool']
    assert pool == dict(accounts=3, accounts_with_items=2, accounts_with_any_memory_row=2,
                        items=dict(active=1, candidate=2, disabled=0, withdrawn=0),
                        extraction_jobs=dict(pending=0, inflight=0, unknown=0, completed=2, cancelled=0, failed=1),
                        decisions=dict(confirm=1, reject=0))
    # One READ ONLY transaction holds every count; only SELECTs inside it.
    begin = db.statements.index('BEGIN')
    assert db.statements[begin + 1] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'
    inside = db.statements[begin + 1:db.statements.index('END')]
    assert all(s.startswith('SELECT ') for s in inside if not s.startswith('SET '))
    assert db.statements[-1] == 'END'
    # The invitation account is never asked about.
    asked = {scope for params in db.params if params for scope in params[0]}
    assert asked == {tool.scope_for(s) for s in POOL}


def test_single_is_counted_apart_and_never_shown():
    value = tool.run(dict(action='pool_memory', subjects=POOL, single=JT), connect=lambda: FakeDB(DATA))
    counts_only(value)
    single, others = value['groups']['single'], value['groups']['others']
    assert (single['accounts'], single['accounts_with_items'], single['items']['active'], single['decisions']['confirm']) \
        == (1, 1, 1, 1)
    assert (others['accounts'], others['accounts_with_items'], others['items']['candidate'], others['items']['active']) \
        == (2, 1, 1, 0)


@pytest.mark.parametrize('subjects,single', (
    (POOL, 'm4-synthetic-demo-invite000001'),     # not on the roster
    (POOL, JT.upper()), (POOL, 7), (POOL[1:], JT),
    (POOL + POOL[:1], None), (['G2C@01'], None), ('[]', None), (POOL + [1], None),
    (['m4-synthetic-demo-%012d' % n for n in range(257)], None)))
def test_a_single_off_the_roster_or_a_bad_roster_is_refused_before_any_connection(subjects, single):
    with pytest.raises(ValueError):
        tool.run(dict(action='pool_memory', subjects=subjects, single=single),
                 connect=lambda: pytest.fail('connected for a refused request'))


def test_a_role_that_rls_hides_rows_from_is_refused():
    with pytest.raises(RuntimeError, match='does not see every scope'):
        tool.run(dict(action='pool_memory', subjects=POOL, single=None), connect=lambda: FakeDB(DATA, sees_all=False))


def test_an_empty_or_absent_roster_counts_nothing():
    value = tool.run(dict(action='pool_memory', subjects=[], single=None), connect=lambda: FakeDB(DATA))
    assert value['groups']['pool']['accounts'] == 0 and value['groups']['pool']['accounts_with_items'] == 0


@pytest.mark.parametrize('request_', ({'action': 'pool_memory', 'subjects': POOL},
                                      {'action': 'pool_memory', 'subjects': POOL, 'single': None, 'x': 1}))
def test_exact_requests_only(request_):
    with pytest.raises(ValueError):
        tool.run(request_, connect=lambda: pytest.fail('no connection'))


# --- the host program (Python 3.6 on Hong Kong) and the wrapper ---------------------------------------------------

def run_host(monkeypatch, capsys, common, argv):
    """Runs the host program for `pool-memory` with common.env = `common` and the database tool in-process over FakeDB."""
    real_read = Path.read_bytes
    monkeypatch.setattr(Path, 'read_bytes', lambda self: common if str(self) == '/srv/g2c-beta/common.env' else real_read(self))
    requests = []

    class Done:
        def __init__(self, out):
            self.returncode, self.stdout, self.stderr = 0, out, b''

    def run(argv_, cwd=None, input=None, stdout=None, stderr=None, timeout=None):
        assert argv_[:4] == ['docker', 'exec', '-i', 'g2c-beta-postgres-1']
        request = json.loads(input)
        requests.append(request)
        return Done(json.dumps(tool.run(request, connect=lambda: FakeDB(DATA))).encode())
    monkeypatch.setattr(subprocess, 'run', run)
    monkeypatch.setattr(sys, 'argv', ['-', *argv])
    with pytest.raises(SystemExit) as done:
        exec(compile(HK['program'](argv[0]), 'host', 'exec'), {'__name__': '__main__'})
    return done.value.code, capsys.readouterr(), requests


def common_with(pool):
    lines = [b'CJ_ENV=local', b'CJ_BETA_SUBJECTS_JSON=[]']
    if pool is not None:
        lines.append(b'CJ_SIGNIN_POOL_SUBJECTS_JSON=' + (pool if isinstance(pool, bytes) else json.dumps(pool).encode()))
    return b'\n'.join(lines + [b''])


def test_host_reads_the_roster_from_common_env_and_prints_counts_only(monkeypatch, capsys):
    code, out, requests = run_host(monkeypatch, capsys, common_with(POOL), ['pool-memory'])
    assert code == 0 and requests == [dict(action='pool_memory', subjects=POOL, single=None)]
    printed = json.loads(out.out.strip().splitlines()[-1])
    assert printed['roster_present'] is True
    counts_only({k: v for k, v in printed.items() if k != 'roster_present'})
    assert 'm4-synthetic' not in out.out + out.err


def test_host_single_is_sent_to_the_tool_but_never_printed(monkeypatch, capsys):
    code, out, requests = run_host(monkeypatch, capsys, common_with(POOL), ['pool-memory', JT])
    assert code == 0 and requests[0]['single'] == JT
    assert set(json.loads(out.out.strip().splitlines()[-1])['groups']) == {'single', 'others'}
    assert JT not in out.out + out.err


@pytest.mark.parametrize('pool,single', ((POOL, 'm4-synthetic-demo-invite000001'), (None, JT)))
def test_host_refuses_a_single_off_the_roster(monkeypatch, capsys, pool, single):
    with pytest.raises(AssertionError, match='not in the pool roster') as refused:
        run_host(monkeypatch, capsys, common_with(pool), ['pool-memory', single])
    assert single not in str(refused.value)


@pytest.mark.parametrize('raw', (b'{', b'[1]', json.dumps(POOL + POOL[:1]).encode()))
def test_host_refuses_a_malformed_roster_without_showing_it(monkeypatch, capsys, raw):
    with pytest.raises(AssertionError, match='pool roster in common.env') as refused:
        run_host(monkeypatch, capsys, common_with(raw), ['pool-memory'])
    assert 'm4-synthetic' not in str(refused.value)


def test_host_without_a_roster_counts_nothing(monkeypatch, capsys):
    code, out, requests = run_host(monkeypatch, capsys, common_with(None), ['pool-memory'])
    printed = json.loads(out.out.strip().splitlines()[-1])
    assert code == 0 and printed['roster_present'] is False and printed['groups']['pool']['accounts'] == 0


@pytest.mark.parametrize('argv', (['pool-memory', JT], ['pool-memory', '--single'], ['pool-memory', '--single', 'x'],
                                  ['pool-memory', '--single', JT, 'extra'], ['pool-memory', '--all'],
                                  ['pool-memory', '--single', JT.upper()]))
def test_wrapper_refuses_anything_else(argv, monkeypatch):
    monkeypatch.setitem(HK['main'].__globals__, 'subprocess', None)
    assert HK['main'](argv) == 2


@pytest.mark.parametrize('argv,remote', ((['pool-memory'], ['pool-memory']),
                                         (['pool-memory', '--single', JT], ['pool-memory', JT])))
def test_wrapper_sends_the_program_on_stdin(argv, remote, monkeypatch):
    seen = {}

    class Fake:
        @staticmethod
        def run(argv_, input, timeout):
            seen.update(argv=argv_, input=input)
            return type('Done', (), {'returncode': 0})()
    monkeypatch.setitem(HK['main'].__globals__, 'subprocess', Fake)
    assert HK['main'](argv) == 0
    assert seen['argv'][-(3 + len(remote)):] == ['python3', '-E', '-', *remote]
    assert seen['input'].startswith(b'TOOL_SOURCE=')
