"""Hong Kong formal sign-in tools (runbook signin-hk-runbook-open v4): s-signin-hk.py, s-signin-smoke.py and the
database tool deploy/hk/signin_db_tool.py. The PostgreSQL side of the tool was run against a private local cluster
(PR description); here: the names the tools carry stay equal to the code they serve, and the guards hold."""
import ast
import json
from pathlib import Path
import runpy

import pytest

from deploy.hk import configuration, demo_schema
from deploy.hk import formal_signin
from deploy.hk import signin_db_tool as tool

ROOT = Path(__file__).resolve().parents[2]
HK = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-hk.py'), run_name='not_main')
SMOKE = runpy.run_path(str(ROOT / 'deploy/release-tools/s-signin-smoke.py'), run_name='not_main')


def test_roles_and_names_follow_the_code():
    assert HK['ROLES'] == tool.ROLES
    assert set(demo_schema.LOGIN_GATED_ROLES) <= set(tool.ROLES)
    assert tool.ROLES['cj_signin_worker'] in configuration.FORMAL_SIGNIN_WORKER
    # L3's 0066 connection and switch: listed ahead of its image; `open` refuses the name until it is registered.
    assert HK['NAMES'] == configuration.FORMAL_SIGNIN_WORKER | {'CJ_SIGNIN_ADMIN_URI', 'CJ_SIGNIN_ADMIN_ENABLED'}
    # `close` refuses while the switch under which the worker uses the role is set (v4 review P2-5).
    assert set(HK['GATES']) == set(HK['ROLES']) and HK['GATES']['cj_signin_worker'] == 'CJ_FORMAL_SIGNIN_METHODS'
    assert set(HK['GATES'].values()) <= HK['NAMES']
    source = HK['program']('close')
    assert "count(raw,GATES[role])==0" in source and 'METHODS' not in source.split('GATES=', 1)[0][-200:]
    assert configuration.FORMAL_SIGNIN_API <= HK['NAMES']


def test_host_program_is_one_python_program_carrying_the_reviewed_tool():
    source = HK['program']('readback')
    tree = ast.parse(source)  # compiles; the host runs it with python3 -
    first = tree.body[0]
    assert isinstance(first, ast.Assign) and first.targets[0].id == 'TOOL_SOURCE'
    assert ast.literal_eval(first.value) == (ROOT / 'deploy/hk/signin_db_tool.py').read_text()
    # Nothing in the program prints a line of worker.env or the password.
    assert 'print(password' not in source and 'print(line' not in source and 'print(raw' not in source
    assert "'%2Frun%2Fg2c-pg'" not in source and '%2Frun%2Fg2c-pg&port=5432&sslmode=disable' in source


def test_host_program_stays_python36_and_stdlib_only():
    """The Hong Kong host runs python3.6 (as deploy/hk/ops_alerts.py); the database tool runs in the PG container."""
    source = HK['program']('readback').split('\n', 1)[1]
    tree = ast.parse(source, feature_version=(3, 6))
    modules = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    modules |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert modules <= {'fcntl', 'hashlib', 'json', 'os', 're', 'secrets', 'signal', 'stat', 'subprocess', 'sys', 'time',
                       'datetime', 'pathlib'}
    assert 'fromisoformat' not in source and 'capture_output' not in source and 'text=True' not in source


def test_host_program_matches_the_existing_connection_format():
    from deploy.hk import local_postgres
    source = HK['program']('open')
    assert local_postgres.HK_SOCKET == '/run/g2c-pg'
    assert "@/postgres?host=%2Frun%2Fg2c-pg&port=5432&sslmode=disable" in source
    assert "'/srv/g2c-beta/local-pg-socket'" not in source and "R/'local-pg-socket'" in source


@pytest.mark.parametrize('argv', ([], ['open'], ['open', 'cj_ops_console'], ['readback', 'x'], ['hba-add'],
                                  ['close', 'cj_signin_worker', 'extra'], ['drop', 'cj_signin_worker']))
def test_wrapper_refuses_anything_but_its_modes(argv, monkeypatch):
    monkeypatch.setitem(HK['main'].__globals__, 'subprocess', None)  # would raise if it got that far
    assert HK['main'](argv) == 2


def test_wrapper_sends_the_program_on_stdin_and_only_plain_words_on_the_command_line(monkeypatch):
    seen = {}

    class Done:
        returncode = 0

    class Fake:
        @staticmethod
        def run(argv, input, timeout):
            seen.update(argv=argv, input=input)
            return Done()

    monkeypatch.setitem(HK['main'].__globals__, 'subprocess', Fake)
    assert HK['main'](['open', 'cj_signin_worker']) == 0
    # -E: no PYTHON* environment (PYTHONOPTIMIZE would drop every assert guard); the program also checks __debug__.
    assert seen['argv'][-5:] == ['python3', '-E', '-', 'open', 'cj_signin_worker']
    assert "if not __debug__:raise SystemExit" in seen['input'].decode()
    assert seen['input'].startswith(b'TOOL_SOURCE=')


@pytest.mark.parametrize('request_', (None, [], {}, {'action': 'drop'}, {'action': 'readback', 'role': 'x'},
                                      {'action': 'open', 'role': 'cj_signin_worker'},
                                      {'action': 'close', 'role': 'cj_signin_worker', 'password': 'x'}))
def test_tool_takes_exact_requests_only(request_):
    with pytest.raises(ValueError):
        tool.run(request_, connect=lambda: pytest.fail('no connection for a refused request'))


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class FakeDB:
    """Answers the few statements the guards read; records the rest."""

    def __init__(self, *, login=False, elevated=False, rules=None, errors=0):
        self.login, self.elevated, self.errors = login, elevated, errors
        self.rules = rules if rules is not None else [(2, 'local', ['postgres'], ['cj_signin_worker'], 'scram-sha-256')]
        self.statements = []

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else repr(query)
        self.statements.append(text)
        if 'current_database()' in text:
            return Rows([('postgres', 'on')])
        if 'FROM pg_roles' in text:
            return Rows([(self.login,) + (self.elevated,) * 5])
        if 'error IS NOT NULL' in text:
            return Rows([(self.errors,)])
        if 'min(rule_number)' in text:
            return Rows([(3,)])
        if '=ANY(user_name)' in text:
            return Rows(self.rules if params == ('cj_signin_worker',) else [])
        return Rows([])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


GOOD = 'A' * 43


@pytest.mark.parametrize('db,password,message', (
    (FakeDB(), 'short', 'generated password required'),
    (FakeDB(), 'A' * 42 + '!', 'generated password required'),
    (FakeDB(login=True), GOOD, 'already has LOGIN'),
    (FakeDB(elevated=True), GOOD, 'unexpected privileges'),
    (FakeDB(rules=[]), GOOD, 'exactly one local postgres'),
    (FakeDB(errors=1), GOOD, 'exactly one local postgres'),
    (FakeDB(rules=[(4, 'local', ['postgres'], ['cj_signin_worker'], 'scram-sha-256')]), GOOD, 'exactly one local'),
    (FakeDB(rules=[(2, 'local', ['all'], ['cj_signin_worker'], 'scram-sha-256')]), GOOD, 'exactly one local'),
    (FakeDB(rules=[(2, 'local', ['postgres'], ['cj_signin_worker'], 'trust')]), GOOD, 'exactly one local'),
))
def test_open_refuses_before_any_change(db, password, message):
    with pytest.raises((ValueError, RuntimeError), match=message):
        tool.run({'action': 'open', 'role': 'cj_signin_worker', 'password': password}, connect=lambda: db)
    assert not any('ALTER ROLE' in s for s in db.statements)
    assert password not in ''.join(db.statements)


def test_open_refuses_roles_outside_the_registry():
    with pytest.raises(ValueError, match='login-gated role required'):
        tool.run({'action': 'open', 'role': 'cj_ops_console', 'password': GOOD}, connect=FakeDB)


def test_tool_refusal_names_the_condition_and_never_the_request(capsys, monkeypatch):
    import io
    import sys
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({'action': 'open', 'role': 'x', 'password': GOOD})))
    monkeypatch.setattr(tool, 'operator', FakeDB)
    with pytest.raises(SystemExit):
        exec(compile((ROOT / 'deploy/hk/signin_db_tool.py').read_text(), 'signin_db_tool', 'exec'),
             {'__name__': '__main__'})
    out = capsys.readouterr()
    assert GOOD not in out.out + out.err


def test_smoke_constants_follow_the_routes():
    assert SMOKE['ORDER'] == formal_signin.ORDER
    assert (SMOKE['OPTIONS'], SMOKE['NONCE'], SMOKE['EMAIL'], SMOKE['SIGNIN']) == (
        formal_signin.OPTIONS_VERSION, formal_signin.NONCE_VERSION, formal_signin.EMAIL_VERSION,
        formal_signin.SIGNIN_VERSION)


def scripted(answers, log):
    def call(route, body=None):
        log.append((route, body))
        return answers[(route, (body or {}).get('method'))]
    return call


DENIED = {'error': {'code': 'ACCOUNT_SIGNIN_DENIED'}}


def test_smoke_on_email_password_checks_every_refusal(capsys):
    log = []
    answers = {
        ('/v2/account-signin-options', None): (200, {'version': SMOKE['OPTIONS'], 'methods': ['email', 'password']}),
        ('/v2/account-email-challenges', None): (202, {'version': SMOKE['EMAIL'], 'challenge_id': 'c' * 22,
                                                       'expires_at': 'x'}),
        ('/v2/account-sessions', 'email'): (401, DENIED),
        ('/v2/account-sessions', 'password'): (401, DENIED),
    }
    assert SMOKE['main'](['on', 'password,email', 'allowlist'], call=scripted(answers, log)) == 0
    bodies = [b for _, b in log if b]
    assert all(b['email'].endswith('@example.invalid') for b in bodies if 'email' in b)
    assert len({b['email'] for b in bodies if 'email' in b}) == 2  # a fresh address each time
    assert capsys.readouterr().out.strip().splitlines()[-1] == '{"result": "PASS"}'


@pytest.mark.parametrize('answer', ((200, {'error': {'code': 'x'}}), (503, None), (429, None), ('transport X', None)))
def test_smoke_fails_on_anything_but_a_denial(answer):
    answers = {
        ('/v2/account-signin-options', None): (200, {'version': SMOKE['OPTIONS'], 'methods': ['password']}),
        ('/v2/account-email-challenges', None): (202, {'version': SMOKE['EMAIL'], 'challenge_id': 'c', 'expires_at': 'x'}),
        ('/v2/account-sessions', 'password'): answer,
    }
    assert SMOKE['main'](['on', 'password', 'allowlist'], call=scripted(answers, [])) == 1


def test_smoke_off_wants_404_everywhere():
    assert SMOKE['main'](['off'], call=lambda route, body=None: (404, None)) == 0
    assert SMOKE['main'](['off'], call=lambda route, body=None: (200, {})) == 1


@pytest.mark.parametrize('argv', ([], ['on'], ['on', 'email'], ['on', 'email,email', 'allowlist'], ['on', 'sms', 'open'],
                                  ['on', '', 'open'], ['on', 'email', 'closed'], ['off', 'x']))
def test_smoke_takes_only_known_methods(argv):
    with pytest.raises(SystemExit):
        SMOKE['parse'](argv)


def container_program(name, **values):
    """An embedded container program of the host script, as the host would send it."""
    tree = ast.parse(HK['program']('keycheck'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == name:
            return eval(compile(ast.Expression(node.value), name, 'eval'), dict(values))
    raise AssertionError(name)


KEY_A, KEY_B = 'A' * 43 + '=', 'B' * 43 + '='
GOOD_ENV = {'CJ_FORMAL_SIGNIN_IDENTITY_KEY_B64': KEY_A, 'CJ_FORMAL_SIGNIN_CODE_KEY_B64': KEY_B,
            'CJ_SIGNIN_WORKER_URI': 'postgresql://cj_signin_worker:x@/postgres?host=%2Frun%2Fg2c-pg',
            'CJ_DIRECTMAIL_ACCESS_KEY_ID': 'LTAIfixture01', 'CJ_DIRECTMAIL_ACCESS_KEY_SECRET': 'fixtureSecret0123456789',
            'CJ_DIRECTMAIL_ACCOUNT_NAME': 'noreply@mail.example.com', 'CJ_DEPLOY_TARGET': 'hk-beta'}


@pytest.mark.parametrize('change,expect', (
    ({}, dict(ok=True, methods=['email'], assumed=['CJ_FORMAL_SIGNIN_METHODS', 'CJ_FORMAL_SIGNIN_MAILER'])),
    ({'CJ_FORMAL_SIGNIN_CODE_KEY_B64': KEY_A}, dict(ok=False, error='explicit formal sign-in configuration required')),
    ({'CJ_FORMAL_SIGNIN_CODE_KEY_B64': 'not-base64_url-safe!'}, dict(ok=False, error='explicit formal sign-in key required')),
    ({'CJ_DIRECTMAIL_ACCOUNT_NAME': 'NoReply@Mail.example.com'},
     dict(ok=False, error='explicit DirectMail sender address required')),
    ({'CJ_DIRECTMAIL_ACCESS_KEY_SECRET': None}, dict(ok=False, error='explicit DirectMail credentials required')),
    ({'CJ_SIGNIN_WORKER_URI': None}, dict(ok=False, error='explicit signin worker database required')),
))
def test_keycheck_builds_the_worker_and_prints_only_fixed_words(change, expect, monkeypatch, capsys):
    """keycheck (runbook v4 step 1): what the loader put in the environment, with METHODS=email and MAILER=directmail
    assumed while they are absent; a refusal prints the fixed error text, never a value."""
    env = {k: v for k, v in dict(GOOD_ENV, **change).items() if v is not None}
    monkeypatch.setattr(configuration, 'load_secret_environment', lambda role: None)
    for name in list(HK['NAMES']) + ['CJ_DEPLOY_TARGET']:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    exec(compile(container_program('KEYCHECK'), 'keycheck', 'exec'), {'__name__': '__main__'})
    out = capsys.readouterr().out
    assert json.loads(out.strip().splitlines()[-1]) == expect
    for value in env.values():
        assert value in ('hk-beta',) or value not in out


@pytest.mark.parametrize('message', ('bad key ' + 'Q' * 16, 'sender noreply@mail.example.com', 'id LTAIfixture01',
                                     'Expecting value: line 1 column 1 (char 0)'))
def test_keycheck_reduces_any_other_message_to_its_class(message, monkeypatch, capsys):
    from deploy.hk import formal_signin as f

    def refuse(environ):
        raise ValueError(message)
    monkeypatch.setattr(configuration, 'load_secret_environment', lambda role: None)
    monkeypatch.setattr(f, 'load_worker', refuse)
    exec(compile(container_program('KEYCHECK'), 'keycheck', 'exec'), {'__name__': '__main__'})
    assert json.loads(capsys.readouterr().out) == dict(ok=False, error='ValueError')


def test_smoke_on_open_admission_never_asks_for_a_code():
    """With ADMISSION=open the worker would really mail the reserved address (v4 review P2-3)."""
    log = []
    answers = {
        ('/v2/account-signin-options', None): (200, {'version': SMOKE['OPTIONS'], 'methods': ['google', 'email', 'password']}),
        ('/v2/account-sessions', 'password'): (401, DENIED),
        ('/v2/account-signin-nonces', 'google'): (200, {'version': SMOKE['NONCE'], 'nonce_id': 'n', 'nonce': 'x'}),
    }
    assert SMOKE['main'](['on', 'email,password,google', 'open'], call=scripted(answers, log)) == 0
    assert not any(route == '/v2/account-email-challenges' for route, _ in log)


def test_smoke_tells_the_throttle_apart(capsys):
    """The sign-in throttle answers 503 with Retry-After (formal_signin.unavailable(retry=True)): THROTTLED, exit 3."""
    answers = {
        ('/v2/account-signin-options', None): (200, {'version': SMOKE['OPTIONS'], 'methods': ['password']}),
        ('/v2/account-sessions', 'password'): (SMOKE['THROTTLED'], None),
    }
    assert SMOKE['main'](['on', 'password', 'open'], call=scripted(answers, [])) == 3
    assert capsys.readouterr().out.strip().splitlines()[-1] == '{"result": "THROTTLED"}'
    answers[('/v2/account-signin-options', None)] = (200, {'version': SMOKE['OPTIONS'], 'methods': ['email']})
    assert SMOKE['main'](['on', 'password', 'open'], call=scripted(answers, [])) == 1  # a real failure still wins


def test_smoke_call_marks_only_a_503_with_retry_after_as_throttled():
    from email.message import Message
    from urllib.error import HTTPError
    import io

    def opener_for(status, retry):
        headers = Message()
        if retry:
            headers['Retry-After'] = '900'

        class Opener:
            def open(self, request, timeout):
                raise HTTPError(request.full_url, status, 'x', headers, io.BytesIO(b'{}'))
        return Opener()
    assert SMOKE['call']('/v2/account-sessions', {}, opener=opener_for(503, True))[0] == SMOKE['THROTTLED']
    assert SMOKE['call']('/v2/account-sessions', {}, opener=opener_for(503, False))[0] == 503
    assert SMOKE['call']('/v2/account-sessions', {}, opener=opener_for(401, True))[0] == 401


def test_readback_reports_in_flight_work_for_pool_building():
    """assembly_profiles.inspect() refuses while either count is non-zero (v4 review P2-4): readback shows both."""
    from deploy.hk import assembly_profiles
    source = (ROOT / 'deploy/hk/signin_db_tool.py').read_text()
    for query in ('FROM public.cj_message_delivery WHERE NOT acknowledged',
                  "FROM public.cj_run_record WHERE status IN ('queued','running')"):
        assert query in source and query in Path(assembly_profiles.__file__).read_text()


def test_the_worker_log_counts_every_apple_revocation_outcome():
    """#2408: readback counts each fixed word the revocation service logs, once (no keyword is inside another)."""
    import re
    source = (ROOT / 'backend/auth/cj_auth/apple_revocation.py').read_text()
    words = set(re.findall(r"log\(f?'(APPLE_REVOCATION_[A-Z_]+)", source))
    tool = (ROOT / 'deploy/release-tools/s-signin-hk.py').read_text()
    keywords = ast.literal_eval(re.search(r"^KEYWORDS=(\(.*?'\))$", tool, re.M | re.S).group(1))
    apple = [word for word in keywords if word.startswith('APPLE_REVOCATION_')]
    assert words and words == {word.split(' ')[0] for word in apple}
    # counted as substrings of the log, so no keyword may sit anywhere inside another
    assert not any(a != b and a in b for a in apple for b in keywords) and not any(a != b and b in a for a in apple for b in keywords)


class OpenDB:
    """Enough of a psycopg connection for open_login's own path (#2554 review P3-1)."""

    def __init__(self):
        self.statements = []
        outer = self

        class Conn:
            @staticmethod
            def encrypt_password(password, role, method):
                assert method == b'scram-sha-256'
                return b'SCRAM-SHA-256$4096:verifier'

        class Tx:
            def __enter__(self):
                outer.statements.append('BEGIN')

            def __exit__(self, *exc):
                outer.statements.append('COMMIT' if exc[0] is None else 'ROLLBACK')
                return False
        self.pgconn = Conn()
        self.transaction = Tx

    def execute(self, query, params=None):
        self.statements.append(query if isinstance(query, str) else repr(query))
        return Rows([])


@pytest.mark.parametrize('wrong_logs_in', (False, True))
def test_open_logs_in_with_the_password_and_never_with_a_wrong_one(wrong_logs_in, monkeypatch):
    import psycopg
    db, closed, logins = OpenDB(), [], []
    state = {'login': False}
    monkeypatch.setattr(tool, '_gated', lambda db_, role: state['login'])
    monkeypatch.setattr(tool, 'hba', lambda db_: dict(errors=0, local_reject_rule=9, rules={'cj_signin_worker': [
        dict(type='local', database=['postgres'], users=['cj_signin_worker'], method='scram-sha-256', before_reject=True)]}))

    def login(db_, role, password):
        logins.append(password == GOOD)
        if password != GOOD and not wrong_logs_in:
            raise psycopg.OperationalError('password authentication failed')
        return (role, role)
    monkeypatch.setattr(tool, '_login_as', login)
    monkeypatch.setattr(tool, 'close_login', lambda db_, role: closed.append(role))
    original = db.execute

    def execute(query, params=None):
        if 'ALTER ROLE' in repr(query):
            state['login'] = True
        return original(query, params)
    db.execute = execute
    if wrong_logs_in:
        with pytest.raises(RuntimeError, match='NOLOGIN again'):
            tool.open_login(db, 'cj_signin_worker', GOOD)
        assert closed == ['cj_signin_worker']
    else:
        assert tool.open_login(db, 'cj_signin_worker', GOOD) == dict(role='cj_signin_worker', login=True, login_checked=True)
        assert closed == []
    assert logins == [True, False]  # the real password first, then a fresh wrong one
    sets = [s for s in db.statements if s.startswith('SET LOCAL')]
    assert len(sets) == 5 and db.statements.index('BEGIN') < db.statements.index(sets[0])
    assert GOOD not in ''.join(db.statements)


def test_close_removes_a_line_written_with_spaces_and_reports_a_failure():
    source = HK['program']('close')
    close = source.split("if mode=='close':", 1)[1].split('# open', 1)[0]
    assert "l.split(b'=',1)[0].strip()!=name.encode()" in close
    assert 'except BaseException as error:' in close and 'finish(1)' in close
    readback = HK['program']('readback')
    assert ("leftover=sorted(p.name for g in ('.worker.env.signin*','.common.env.roster*','.api.env.roster*',"
            "'.worker.env.roster*') for p in R.glob(g)))") in readback  # also s-signin-pool-roster's candidates
