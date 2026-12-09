"""#2806 ops-only chat-review withdrawal: fixed statements, digest-only input, no identifiers out."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess

import pytest

from deploy.hk import chat_review_withdraw_tool as tool

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / 'deploy' / 'release-tools' / 'chat-review-withdraw.py'
D = 'a' * 64


def wrapper():
    spec = importlib.util.spec_from_file_location('chat_review_withdraw', WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_only_write_is_one_withdrawn_row():
    reads = [tool.TABLE, tool.SEES_EVERY_SCOPE, tool.CAN_INSERT, tool.KNOWN, tool.SCOPES, tool.LOCK, tool.LAST]
    assert tool.READ_ONLY == 'SHOW transaction_read_only'
    for text in reads:
        assert text.strip().upper().startswith('SELECT')
        text = text.replace(' FOR UPDATE', '')   # the scope row lock the order trigger also takes
        text = text.replace(",'INSERT')", ')')     # has_table_privilege asks about INSERT; it writes nothing
        assert not set(re.findall(r'[A-Z_]+', text.upper())) & {'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'CREATE',
                                                                 'DROP', 'ALTER', 'GRANT'}
    assert tool.APPEND.startswith('INSERT INTO cj_lio_chat_review_consent(') and "'withdrawn'" in tool.APPEND
    source = Path(tool.__file__).read_text()
    body = source.split('"""', 2)[2].replace(' FOR UPDATE', '')
    assert not re.search(r'\b(UPDATE|DELETE FROM|TRUNCATE|CREATE TABLE|DROP)\b', body)


@pytest.mark.parametrize('argv,expected', [([D], (D, False)), ([D, '--apply'], (D, True))])
def test_tool_takes_one_digest_and_optionally_apply(argv, expected):
    assert tool.parse(argv) == expected


@pytest.mark.parametrize('argv', [[], ['A' * 64], ['a' * 63], [D, '--force'], [D, '--apply', '--apply'],
                                  ['local:x:y'], ['G2C@01']])
def test_tool_refuses_anything_else(argv):
    with pytest.raises(tool.Refused):
        tool.parse(argv)


def test_tool_refusals_print_a_fixed_line(capsys):
    assert tool.main(['G2C@01']) == 2
    assert capsys.readouterr().out == 'REFUSED digest_invalid\n'


def test_wrapper_turns_a_code_into_the_scope_digest_locally():
    from cj_api.local_app import ISSUER, scope_for
    from deploy.hk.demo_login import invitation_subject
    w = wrapper()
    expected = hashlib.sha256(scope_for(ISSUER, invitation_subject('G2C@01')).encode()).hexdigest()
    assert w.digest_for('G2C@01\n', False) == expected
    assert w.digest_for(D + '\n', True) == D
    for line, by_digest, reason in [('someone@example.com', False, 'unsupported_account_kind'),
                                    ('', False, 'empty_input'), ('\n', True, 'empty_input'),
                                    ('G2C@01', True, 'digest_invalid'), ('A' * 64, True, 'digest_invalid')]:
        with pytest.raises(w.Refused) as refused:
            w.digest_for(line, by_digest)
        assert refused.value.args[0] == reason


def test_a_local_timeout_prints_no_digest(capsys):
    w = wrapper()

    def slow(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 120)
    assert w.main(['--apply'], stdin=io.StringIO('G2C@01\n'), run=slow) == 1
    err = capsys.readouterr().err
    assert w.digest_for('G2C@01', False) not in err and 'G2C@01' not in err and 'dry-run again' in err


class Ran:
    def __init__(self, stdout=b'', code=0):
        self.stdout, self.code, self.calls = stdout, code, []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, self.code, self.stdout, b'')


def answer(**extra):
    return json.dumps(dict(dict(result='CHAT_REVIEW_WITHDRAW', outcome='would_withdraw', applied=False,
                                readback_ok=True), **extra)).encode()


def test_wrapper_sends_only_the_digest_and_the_tool_on_stdin(capsys):
    w = wrapper()
    ran = Ran(answer())
    assert w.main([], stdin=io.StringIO('G2C@01\n'), run=ran) == 0
    (args, kwargs), = ran.calls
    digest = w.digest_for('G2C@01', False)
    assert args == w.SSH + w.REMOTE + [digest]
    assert 'G2C@01' not in ' '.join(args) and kwargs['input'] == Path(tool.__file__).read_bytes()
    assert json.loads(capsys.readouterr().out)['outcome'] == 'would_withdraw'
    ran = Ran(answer(outcome='withdrawn', applied=True))
    assert w.main(['--apply'], stdin=io.StringIO('G2C@01\n'), run=ran) == 0
    assert ran.calls[0][0][-2:] == [digest, '--apply']


@pytest.mark.parametrize('stdout,code', [(b'REFUSED chat_review_table_missing', 2), (answer(readback_ok=False), 0),
                                         (b'', 0), (b'not json', 0), (answer(result='OTHER'), 0)])
def test_wrapper_fails_unless_the_tool_says_it_read_back(stdout, code, capsys):
    w = wrapper()
    assert w.main([], stdin=io.StringIO('G2C@01\n'), run=Ran(stdout, code)) == 1
    err = capsys.readouterr().err
    assert 'G2C@01' not in err and w.digest_for('G2C@01', False) not in err


def test_wrapper_refuses_without_contacting_the_host():
    ran = Ran(answer())
    w = wrapper()
    assert w.main([], stdin=io.StringIO('someone@example.com\n'), run=ran) == 2
    assert w.main(['--yes'], stdin=io.StringIO('G2C@01\n'), run=ran) == 2
    assert ran.calls == []
