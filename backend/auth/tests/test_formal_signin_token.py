"""Unit tests for FormalSignin.sign_in_token consumed-nonce guard and off-lock link mail (SEC-P1-01, SEC-P1-02)."""
from contextlib import contextmanager
from datetime import datetime, timezone
import threading
import time
from types import SimpleNamespace

import pytest

from cj_auth import formal_signin as core

NONCE_ID = 'n' * 22
NONCE = 'x' * 43
SCOPE = 'local:https://local.g2c.invalid:m4-synthetic-demo-0000000000aa'
EXPIRES = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


class FakeCursor:
    def __init__(self, handler, statements):
        self._handler = handler
        self._statements = statements
        self._row = None
        self.rowcount = 0

    def execute(self, sql, params=()):
        self._statements.append((sql, params))
        result = self._handler(sql, params)
        if isinstance(result, tuple) and len(result) == 2 and result[0] == 'rowcount':
            self._row = None
            self.rowcount = result[1]
        else:
            self._row = result
            self.rowcount = 1
        return self

    def fetchone(self):
        return self._row


class FakeMailer:
    def __init__(self, *, gate=None, started=None, on_send=None):
        self.gate = gate
        self.started = started
        self.on_send = on_send
        self.sent = []
        self.lock = threading.Lock()

    def send_code(self, email, code, language):
        if self.on_send is not None:
            self.on_send()
        if self.started is not None:
            self.started.set()
        if self.gate is not None:
            self.gate.wait(5)
        with self.lock:
            self.sent.append((email, code, language))


def _make_service(handler, mailer, *, log=None, lock=None):
    claims = core.Claims('apple', 'sub-1', 'holder@example.invalid', True)
    profile = SimpleNamespace(verify=lambda token, nonce: claims)
    config = core.Configuration(
        methods=('apple', 'email'),
        admission='open',
        allowlist=frozenset(),
        identity_key=b'i' * 32,
        code_key=b'c' * 32,
        profiles={'apple': profile},
    )
    events = []
    statements = []

    @contextmanager
    def connect():
        events.append('tx_begin')
        committed = False

        class Conn:
            def __enter__(self_conn):
                return self_conn

            def __exit__(self_conn, exc_type, exc, tb):
                nonlocal committed
                if exc_type is None:
                    committed = True
                    events.append('tx_commit')
                else:
                    events.append('tx_rollback')
                return False

            def cursor(self_conn):
                return FakeCursor(handler, statements)

        yield Conn()

    # Override _tx so events record commit/rollback around the FakeCursor cleanly.
    svc = core.FormalSignin(config, connect, mailer, log=log or (lambda line: None), lock=lock or threading.Lock())

    @contextmanager
    def fake_tx():
        events.append('tx_begin')
        try:
            yield FakeCursor(handler, statements)
        except BaseException:
            events.append('tx_rollback')
            raise
        else:
            events.append('tx_commit')

    svc._tx = fake_tx  # type: ignore[method-assign]
    svc._profile_verify_claims = claims
    return svc, events, statements


def _nonce_secret(svc, nonce_id=NONCE_ID, nonce=NONCE):
    return svc._secret('nonce', nonce_id, nonce)


def test_sign_in_token_queries_and_updates_only_unconsumed_nonces():
    svc = None

    def handler(sql, params):
        if 'FROM cj_signin_challenge' in sql and 'FOR UPDATE' in sql:
            assert 'AND consumed_at IS NULL' in sql
            return None  # already consumed (or missing)
        raise AssertionError(f'unexpected statement after consumed nonce: {sql}')

    svc, events, statements = _make_service(handler, FakeMailer())
    with pytest.raises(core.Denied):
        svc.sign_in_token('apple', NONCE_ID, NONCE, 'fake.jwt.token')
    assert len(statements) == 1
    assert 'AND consumed_at IS NULL' in statements[0][0]
    assert events == ['tx_begin', 'tx_rollback']


def test_sign_in_token_update_requires_consumed_at_null_and_rowcount_one():
    svc_holder = {}

    def handler(sql, params):
        if "kind='nonce'" in sql:
            return (_nonce_secret(svc_holder['svc']), True)
        if 'FROM cj_signin_identity i JOIN cj_signin_pool p' in sql:
            return (SCOPE, 'bound')
        if 'UPDATE cj_signin_identity SET last_signin_at' in sql:
            return ('rowcount', 1)
        if 'UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at' in sql:
            assert 'AND consumed_at IS NULL AND expires_at>clock_timestamp()' in sql
            return ('rowcount', 0)  # simulated concurrent consumption
        raise AssertionError(f'unexpected SQL: {sql}')

    svc, events, statements = _make_service(handler, FakeMailer())
    svc_holder['svc'] = svc
    with pytest.raises(core.Denied):
        svc.sign_in_token('apple', NONCE_ID, NONCE, 'fake.jwt.token')
    assert events == ['tx_begin', 'tx_rollback']
    assert any('AND consumed_at IS NULL AND expires_at>clock_timestamp()' in sql
               for sql, _ in statements if sql.startswith('UPDATE cj_signin_challenge'))


def test_sign_in_token_sends_link_mail_after_commit_without_holding_signer_lock():
    started = threading.Event()
    gate = threading.Event()
    lock = threading.Lock()
    svc_holder = {}
    events = []

    def handler(sql, params):
        if "kind='nonce'" in sql:
            return (_nonce_secret(svc_holder['svc']), True)
        if 'WHERE i.provider=%s AND i.identity_digest=%s' in sql:
            return None
        if "WHERE i.provider='email' AND i.identity_digest=%s" in sql:
            return (SCOPE, 'bound')
        if 'pg_advisory_xact_lock' in sql:
            return None
        if 'FILTER (WHERE created_at' in sql:
            return (0, 0)
        if "kind IN ('email_code','link_code')" in sql:
            return (0,)
        if "VALUES (%s,'link_code'" in sql:
            return (EXPIRES,)
        if 'UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at' in sql:
            return ('rowcount', 1)
        raise AssertionError(f'unexpected SQL: {sql}')

    def on_send():
        events.append('send_started')
        assert tx_events == ['tx_begin', 'tx_commit'], 'DB transaction must commit before sending link mail'

    mailer = FakeMailer(gate=gate, started=started, on_send=on_send)
    svc, tx_events, _ = _make_service(handler, mailer, lock=lock)
    svc_holder['svc'] = svc

    try:
        t0 = time.monotonic()
        with lock:
            with pytest.raises(core.LinkRequired) as caught:
                svc.sign_in_token('apple', NONCE_ID, NONCE, 'fake.jwt.token')
        elapsed = time.monotonic() - t0
        assert elapsed < 1.0
        assert tx_events == ['tx_begin', 'tx_commit']
        assert caught.value.challenge_id
        assert started.wait(2.0)
        assert events == ['send_started']
        assert not mailer.sent  # still blocked on gate while caller already returned and released lock
    finally:
        gate.set()
    deadline = time.monotonic() + 2.0
    while not mailer.sent and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(mailer.sent) == 1
    assert mailer.sent[0][0] == 'holder@example.invalid'
    assert len(mailer.sent[0][1]) == 6 and mailer.sent[0][1].isdigit()
    assert mailer.sent[0][2] == 'en'


def test_sign_in_token_link_mail_busy_when_slots_exhausted_does_not_block():
    svc_holder = {}
    logs = []
    acquired = 0
    try:
        while core.MAIL_SLOTS.acquire(blocking=False):
            acquired += 1

        def handler(sql, params):
            if "kind='nonce'" in sql:
                return (_nonce_secret(svc_holder['svc']), True)
            if 'WHERE i.provider=%s AND i.identity_digest=%s' in sql:
                return None
            if "WHERE i.provider='email' AND i.identity_digest=%s" in sql:
                return (SCOPE, 'bound')
            if 'pg_advisory_xact_lock' in sql:
                return None
            if 'FILTER (WHERE created_at' in sql:
                return (0, 0)
            if "kind IN ('email_code','link_code')" in sql:
                return (0,)
            if "VALUES (%s,'link_code'" in sql:
                return (EXPIRES,)
            if 'UPDATE cj_signin_challenge SET attempts=attempts+1,consumed_at' in sql:
                return ('rowcount', 1)
            raise AssertionError(f'unexpected SQL: {sql}')

        mailer = FakeMailer()
        svc, tx_events, _ = _make_service(handler, mailer, log=logs.append)
        svc_holder['svc'] = svc
        with pytest.raises(core.LinkRequired):
            svc.sign_in_token('apple', NONCE_ID, NONCE, 'fake.jwt.token')
        assert tx_events == ['tx_begin', 'tx_commit']
        assert logs == ['ACCOUNT_SIGNIN_MAIL_BUSY']
        assert mailer.sent == []
    finally:
        for _ in range(acquired):
            core.MAIL_SLOTS.release()


def test_queue_send_releases_slot_if_thread_start_fails(monkeypatch):
    logs = []
    svc, _, _ = _make_service(lambda sql, params: None, FakeMailer(), log=logs.append)

    class BrokenThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            raise RuntimeError('cannot start thread')

    monkeypatch.setattr(core.threading, 'Thread', BrokenThread)
    before = core.MAIL_SLOTS._value
    svc._queue_send('holder@example.invalid', '123456', 'en')
    assert core.MAIL_SLOTS._value == before
    assert logs == ['ACCOUNT_SIGNIN_MAIL_BUSY']
