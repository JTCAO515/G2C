"""ADR-0017 site-wide daily caps without a database: new accounts (pool claims) and code mails.

A scripted cursor answers each statement FormalSignin sends; formal_signin_pg runs the same caps against
PostgreSQL under cj_signin_worker's grants.
"""
from datetime import datetime, timezone
import threading

import pytest

from cj_auth import formal_signin as core
from cj_auth.formal_signin import CHALLENGE_ID, Configuration, FormalSignin, LinkRequired, Unavailable

EXPIRES = datetime(2026, 12, 10, 12, 10, tzinfo=timezone.utc)


class Cursor:
    def __init__(self, db):
        self.db, self.row = db, None

    def execute(self, sql, params=()):
        db = self.db
        db.statements.append(sql)
        if 'pg_advisory_xact_lock' in sql:
            self.row = (None,)
        elif sql.startswith('SELECT 1 FROM cj_signin_identity'):
            self.row = (1,) if db.held else None
        elif 'count(*) FILTER' in sql:
            self.row = (db.per_email_hour, db.per_email_day)
        elif "kind IN ('email_code','link_code')" in sql:
            self.row = (db.mails_today,)
        elif 'bound_at >' in sql:
            self.row = (db.opened_today,)
        elif "state='unbound'" in sql:
            self.row = ('scope-1',) if db.unbound else None
        elif sql.startswith('INSERT INTO cj_signin_challenge'):
            db.inserted.append(params)
            self.row = (EXPIRES,)
        elif sql.startswith('SELECT clock_timestamp()+'):
            self.row = (EXPIRES,)
        elif sql.startswith('UPDATE cj_signin_pool'):
            db.claimed.append(params)
            self.row = None
        elif "to_regclass('public.cj_account')" in sql:
            self.row = (False,)
        else:
            raise AssertionError('unexpected statement: ' + sql)
        return self

    def fetchone(self):
        return self.row


class Database:
    def __init__(self, *, held=False, mails_today=0, opened_today=0, unbound=True):
        self.held, self.mails_today, self.opened_today, self.unbound = held, mails_today, opened_today, unbound
        self.per_email_hour = self.per_email_day = 0
        self.statements, self.inserted, self.claimed = [], [], []

    def connect(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return Cursor(self)


class Mail:
    def __init__(self):
        self.sent, self.calls, self.done = [], [], threading.Event()

    def send_code(self, email, code, language):
        self.sent.append(email)
        self.calls.append((email, code, language))
        self.done.set()


def service(db, *, admission='open', allowlist=frozenset(), **caps):
    log = []
    conf = Configuration(('email',), admission, allowlist, b'i' * 32, b'c' * 32, {}, **caps)
    mail = Mail()
    return FormalSignin(conf, db.connect, mail, log=log.append), mail, log


def test_defaults_are_twenty_accounts_and_three_hundred_mails():
    conf = Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {})
    assert (conf.daily_accounts, conf.daily_mails) == (20, 300) == (core.DAILY_ACCOUNTS, core.DAILY_MAILS)


@pytest.mark.parametrize('field,value', [
    ('daily_accounts', 0), ('daily_accounts', 1001), ('daily_accounts', True), ('daily_accounts', '20'),
    ('daily_mails', 0), ('daily_mails', 10001), ('daily_mails', 300.0), ('daily_mails', None)])
def test_caps_must_be_ints_within_bounds(field, value):
    with pytest.raises(ValueError):
        Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {}, **{field: value})


def test_mail_cap_answers_like_an_unsent_code_and_alerts():
    below, mail, log = service(Database(mails_today=299))
    sent = below.email_challenge('someone@example.invalid', 'en')
    assert mail.done.wait(5) and mail.sent == ['someone@example.invalid'] and log == []

    db = Database(mails_today=300)
    capped, mail, log = service(db)
    held = service(Database(mails_today=300, held=True))
    answers = [capped.email_challenge('someone@example.invalid', 'en'),
               held[0].email_challenge('holder@example.invalid', 'zh')]
    for answer in answers:
        assert answer.keys() == sent.keys() and CHALLENGE_ID.fullmatch(answer['challenge_id'])
    assert db.inserted == [] and mail.sent == [] and held[1].sent == []
    assert log == ['ACCOUNT_SIGNIN_MAIL_DAILY_CAP'] and held[2] == ['ACCOUNT_SIGNIN_MAIL_DAILY_CAP']


def test_mail_cap_is_not_counted_or_logged_for_an_address_that_gets_no_code_anyway():
    db = Database(mails_today=300)
    svc, mail, log = service(db, admission='allowlist')
    answer = svc.email_challenge('stranger@example.invalid', 'en')
    assert CHALLENGE_ID.fullmatch(answer['challenge_id'])
    assert log == ['ACCOUNT_SIGNIN_MAIL_SKIPPED admission_allowlist']
    assert 'ACCOUNT_SIGNIN_MAIL_DAILY_CAP' not in log
    assert 'stranger@example.invalid' not in ' '.join(log)
    assert db.inserted == [] and mail.sent == [] and not any('link_code' in s for s in db.statements)


def test_skip_and_directmail_failure_logs_are_redacted_and_preserve_anti_enumeration():
    import json
    import httpx
    from cj_auth.directmail import DirectMail

    # closed admission skip
    db_closed = Database()
    svc_closed, mail_closed, log_closed = service(db_closed, admission='closed')
    ans_closed = svc_closed.email_challenge('newcomer@example.invalid', 'fr')
    assert CHALLENGE_ID.fullmatch(ans_closed['challenge_id']) and db_closed.inserted == [] and mail_closed.sent == []
    assert log_closed == ['ACCOUNT_SIGNIN_MAIL_SKIPPED admission_closed']
    assert 'newcomer@example.invalid' not in ' '.join(log_closed)

    # per-email rate limit skip (email_challenge + _link_code)
    db_rate = Database()
    db_rate.per_email_hour = core.EMAIL_PER_HOUR
    svc_rate, mail_rate, log_rate = service(db_rate, admission='open')
    ans_rate = svc_rate.email_challenge('busy@example.invalid', 'ja')
    assert CHALLENGE_ID.fullmatch(ans_rate['challenge_id']) and db_rate.inserted == [] and mail_rate.sent == []
    assert log_rate == ['ACCOUNT_SIGNIN_MAIL_SKIPPED email_rate_limit']
    outcome, link_code = svc_rate._link_code(db_rate.cursor(), 'apple', 'd' * 64, 'e' * 64, 'scope-1')
    assert isinstance(outcome, LinkRequired) and link_code is None
    assert log_rate[-1] == 'ACCOUNT_SIGNIN_MAIL_SKIPPED link_email_rate_limit'
    assert 'busy@example.invalid' not in ' '.join(log_rate)

    # DirectMail rejection logs both redacted structured DIRECTMAIL_SEND_FAILED and ACCOUNT_SIGNIN_MAIL_FAILED
    done = threading.Event()
    logs = []

    def record(line):
        logs.append(line)
        if line.startswith('ACCOUNT_SIGNIN_MAIL_FAILED '):
            done.set()

    def reject(request):
        return httpx.Response(
            400,
            content=b'{"Code":"InvalidToAddress","RequestId":"req-err-1","Message":"victim@example.invalid"}',
            headers={'content-type': 'application/json'},
        )

    dm = DirectMail('fixtureKeyId0001', 'fixtureSecretValue0000000000001', 'no-reply@mail.example.test',
                    transport=httpx.MockTransport(reject), log=record)
    conf = Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {})
    svc_fail = FormalSignin(conf, Database().connect, dm, log=record)
    ans = svc_fail.email_challenge('victim@example.invalid', 'ko')
    assert CHALLENGE_ID.fullmatch(ans['challenge_id'])
    assert done.wait(5)
    assert len(logs) == 2
    assert logs[0].startswith('DIRECTMAIL_SEND_FAILED ')
    assert json.loads(logs[0].split(' ', 1)[1]) == dict(
        error_type='MailRejected', http_status=400, aliyun_code='InvalidToAddress',
        request_id='req-err-1', cause_type=None)
    assert logs[1] == 'ACCOUNT_SIGNIN_MAIL_FAILED MailRejected'
    combined = '\n'.join(logs)
    for secret in ('victim@example.invalid', 'fixtureKeyId0001', 'fixtureSecretValue0000000000001'):
        assert secret not in combined


@pytest.mark.parametrize('raw_language,expected', [
    ('en', 'en'), ('zh', 'zh'), ('fr', 'fr'), ('ja', 'ja'), ('ru', 'ru'), ('es', 'es'), ('ko', 'ko'), ('de', 'de'),
    ('zh-Hans', 'zh'), ('fr-FR', 'fr'), ('ko-KR', 'ko'), ('de-DE', 'de'),
    ('pt-BR', 'en'), ('zh-Hant', 'en'), ('unknown', 'en'),
])
def test_email_challenge_supports_7_languages_and_falls_back_unknown_to_en(raw_language, expected):
    svc, mail, log = service(Database(), admission='open')
    answer = svc.email_challenge('traveller@example.invalid', raw_language)
    assert CHALLENGE_ID.fullmatch(answer['challenge_id'])
    assert mail.done.wait(5)
    assert mail.calls[-1][0] == 'traveller@example.invalid'
    assert mail.calls[-1][2] == expected
    assert log == []


@pytest.mark.parametrize('bad_language', (None, 123, '', '   ', 'en\r\n', 'a' * 40))
def test_email_challenge_rejects_malformed_language_values(bad_language):
    svc, _, _ = service(Database(), admission='open')
    with pytest.raises(ValueError):
        svc.email_challenge('traveller@example.invalid', bad_language)


def test_link_code_at_the_mail_cap_is_409_without_a_code():
    db = Database(mails_today=300)
    svc, _, log = service(db)
    outcome, code = svc._link_code(db.cursor(), 'apple', 'd' * 64, 'e' * 64, 'scope-1')
    assert isinstance(outcome, LinkRequired) and code is None and db.inserted == []
    assert log == ['ACCOUNT_SIGNIN_MAIL_DAILY_CAP']


def test_account_cap_answers_like_an_exhausted_pool_and_alerts():
    db = Database(opened_today=19)
    svc, _, log = service(db)
    assert svc._claim(db.cursor()) == 'scope-1' and db.claimed == [('scope-1',)] and log == []

    db = Database(opened_today=20)
    svc, _, log = service(db, daily_accounts=20)
    with pytest.raises(Unavailable):
        svc._claim(db.cursor())
    assert db.claimed == [] and not any("state='unbound'" in s for s in db.statements)
    assert log == ['ACCOUNT_POOL_DAILY_CAP']


def test_a_configured_cap_replaces_the_default():
    db = Database(opened_today=20)
    svc, _, log = service(db, daily_accounts=21)
    assert svc._claim(db.cursor()) == 'scope-1'
    db = Database(mails_today=5)
    svc, mail, log = service(db, daily_mails=5)
    svc.email_challenge('someone@example.invalid', 'en')
    assert db.inserted == [] and log == ['ACCOUNT_SIGNIN_MAIL_DAILY_CAP']
