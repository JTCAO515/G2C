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
        self.sent, self.done = [], threading.Event()

    def send_code(self, email, code, language):
        self.sent.append(email)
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
    svc.email_challenge('stranger@example.invalid', 'en')
    assert log == [] and db.inserted == [] and not any('link_code' in s for s in db.statements)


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
