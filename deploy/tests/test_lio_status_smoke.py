"""deploy/hk/lio_status_smoke.py: passes against a server that keeps LIO-timeline-status.1, fails on each broken behaviour,
and never prints the token, an identifier or a response value."""
import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'hk'))
import lio_status_smoke as smoke  # noqa: E402

TOKEN = 'secret-token-value'
OWN = 'lio-dialogue-' + 'a' * 32
FOREIGN = 'lio-dialogue-' + 'b' * 32
MESSAGE = 'private-message-id'


class Server:
    """The contract, with switches to break one behaviour at a time."""

    def __init__(self, **broken):
        self.broken = broken
        self.tokens = 12.0

    def __call__(self, query, token):
        if token is None:
            return (200 if self.broken.get('open') else 401), b'{"failure":"unauthenticated"}', {}
        if query == '?conversation_id=' + FOREIGN:
            if self.broken.get('foreign_visible'):
                return 200, json.dumps(self.value()).encode(), {'cache-control': 'no-store'}
            return 400, b'{"failure":"invalid"}', {}
        if query not in ('', '?conversation_id=' + OWN):
            return 400, b'{"failure":"invalid"}', {}
        if self.tokens < 1 and not self.broken.get('no_limit'):
            return 429, (b'{"failure":"busy"}' if self.broken.get('quota_body') else b'{"failure":"quota"}'), {}
        self.tokens -= 1
        value = self.value()
        return 200, json.dumps(value).encode(), {'cache-control': 'public' if self.broken.get('cache') else 'no-store'}

    def value(self):
        latest = dict(message_id=MESSAGE, position=2, revision=7, settled=False)
        if self.broken.get('text'):
            latest['text'] = 'hello'
        if self.broken.get('revision'):
            latest['revision'] = '7'
        return dict(version='LIO-timeline-status.1', conversation_id=OWN, latest=latest)


def run(server):
    lines = []
    ok = smoke.run(server, TOKEN, FOREIGN, pause=lambda seconds: setattr(server, 'tokens', 12.0), out=lines.append)
    return ok, lines


def test_a_server_keeping_the_contract_passes_and_nothing_private_is_printed():
    ok, lines = run(Server())
    assert ok, lines
    assert [line.split()[:2] for line in lines] == [['PASS', name] for name in
                                                    ('no_token', 'own_default', 'own_explicit', 'foreign', 'burst')]
    printed = '\n'.join(lines)
    for private in (TOKEN, OWN, FOREIGN, MESSAGE, '"7"', 'aaaa', 'bbbb'):
        assert private not in printed
    assert 'counts={"200":12,"429":68}' in printed


@pytest.mark.parametrize('broken,failed', [
    ('open', 'no_token'), ('cache', 'own_default'), ('text', 'own_default'), ('revision', 'own_default'),
    ('foreign_visible', 'foreign'), ('no_limit', 'burst'), ('quota_body', 'burst')])
def test_each_broken_behaviour_fails_its_check(broken, failed):
    ok, lines = run(Server(**{broken: True}))
    assert not ok
    assert 'FAIL ' + failed in '\n'.join(lines), lines


def test_the_foreign_identifier_must_be_well_formed_and_not_the_accounts_own():
    lines = []
    assert not smoke.run(Server(), TOKEN, 'not-an-id', pause=lambda s: None, out=lines.append)
    assert any(line.startswith('FAIL foreign') for line in lines)
    lines = []
    assert not smoke.run(Server(), TOKEN, OWN, pause=lambda s: None, out=lines.append)
    assert any(line.startswith('FAIL foreign') for line in lines)


def test_the_token_file_must_be_private_and_hold_one_token():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'token'
        path.write_text(TOKEN + '\n')
        os.chmod(path, 0o600)
        assert smoke.read_token(path) == TOKEN
        os.chmod(path, 0o644)
        with pytest.raises(SystemExit):
            smoke.read_token(path)
        os.chmod(path, 0o600)
        path.write_text('two tokens\n')
        with pytest.raises(SystemExit):
            smoke.read_token(path)
    for base in ('http://plain', 'https://host/path', 'https://host?x=1'):
        with pytest.raises(SystemExit):
            smoke.main(['--base', base, '--token-file', '/nonexistent', '--foreign-conversation-id', FOREIGN])


def test_a_malformed_own_identifier_is_never_sent_and_a_network_error_prints_its_type_only(capsys, monkeypatch):
    class Odd(Server):
        def value(self):
            return dict(super().value(), conversation_id='lio-dialogue-x /secret')
    lines = []
    assert not smoke.run(Odd(), TOKEN, FOREIGN, pause=lambda s: None, out=lines.append)
    assert any(line.startswith('FAIL own_explicit') for line in lines) and 'secret' not in '\n'.join(lines)

    def broken(query, token):
        raise ConnectionRefusedError('connect to https://host' + smoke.PATH + query + ' refused')
    monkeypatch.setattr(smoke, 'http_get', lambda base: broken)
    monkeypatch.setattr(smoke, 'read_token', lambda path: TOKEN)
    assert smoke.main(['--base', 'https://host', '--token-file', 'x', '--foreign-conversation-id', FOREIGN]) == 1
    printed = capsys.readouterr().out
    assert printed.strip() == 'FAIL error type=ConnectionRefusedError'


def test_a_slow_client_that_never_reaches_the_limit_says_so():
    ticks = iter((0.0, 60.0))   # 80 requests in a minute: the bucket refills faster than they come
    server = Server(no_limit=True)
    lines = []
    assert not smoke.run(server, TOKEN, FOREIGN, pause=lambda s: None, out=lines.append, clock=lambda: next(ticks))
    burst = next(line for line in lines if ' burst ' in ' ' + line)
    assert burst.startswith('FAIL burst') and 'too slow' in burst
