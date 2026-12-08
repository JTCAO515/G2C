"""Aliyun DirectMail mailer for formal sign-in email codes (#1883, ACCOUNT-SIGNIN@1).

No real credentials and no network: every request goes to an httpx.MockTransport. The key id and secret below are
fixture strings, not Aliyun keys.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qsl, quote

import httpx
import pytest

from cj_auth import directmail
from cj_auth.directmail import DirectMail, MailBadResponse, MailFailure, MailRejected, MailTransportFailed

KEY_ID = 'fixtureKeyId0001'
SECRET = 'fixtureSecretValue0000000000001'
SENDER = 'no-reply@mail.example.test'
EMAIL = 'traveller@example.com'
CODE = '048213'


def _encode(value):
    return quote(value, safe='-_.~')


def _expected_signature(params, secret):
    canonical = '&'.join(_encode(k) + '=' + _encode(v) for k, v in sorted(params.items()))
    string = 'POST&' + _encode('/') + '&' + _encode(canonical)
    return base64.b64encode(hmac.new((secret + '&').encode(), string.encode(), hashlib.sha1).digest()).decode()


class Recorder:
    def __init__(self, status=200, body=None, headers=None, error=None):
        self.requests = []
        self.status, self.error = status, error
        self.headers = headers or {'content-type': 'application/json'}
        self.body = body if body is not None else json.dumps({'EnvId': '1234', 'RequestId': 'req-1'}).encode()

    def __call__(self, request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status, content=self.body, headers=self.headers)

    def params(self, index=0):
        request = self.requests[index]
        pairs = parse_qsl(request.content.decode('ascii'), keep_blank_values=True, strict_parsing=True)
        assert len({k for k, _ in pairs}) == len(pairs)  # no field twice
        return dict(pairs)


def mailer(recorder):
    return DirectMail(KEY_ID, SECRET, SENDER, transport=httpx.MockTransport(recorder))


@pytest.mark.parametrize('language', ('en', 'zh'))
def test_the_code_is_the_first_number_a_reader_or_device_sees(language):
    # Apple's one-time-code detection took the "2" in the brand: the subject holds no digit and the body opens with the
    # code. The sender name is the brand itself (Go2China); its "2" is checked on a real device, not here.
    recorder = Recorder()
    mailer(recorder).send_code(EMAIL, CODE, language)
    params = recorder.params()
    body = params['TextBody']
    assert body.startswith(directmail.BODIES[language].split('{code}')[0] + CODE + '\n')
    assert params['FromAlias'] == 'Go2China' and re.search(r'\d', params['Subject']) is None
    assert re.findall(r'\d+', body)[0] == CODE and CODE not in params['Subject']


@pytest.mark.parametrize('language', ('en', 'zh'))
def test_one_wording_covers_sign_in_password_setup_and_link(language):
    # ACCOUNT-SIGNIN@1.1: one email challenge serves code sign-in and password-setup; the worker cannot tell which.
    body = directmail.BODIES[language]
    words = {'en': ('sign in', 'create your account', 'reset your password', 'new sign-in method'),
             'zh': ('登录', '创建账号', '重设密码', '新的登录方式')}[language]
    assert all(word in body for word in words)
    assert 'sign-in code' not in directmail.SUBJECTS[language] + body and '登录验证码' not in body


def test_signature_matches_the_official_sample():
    # https://www.alibabacloud.com/help/en/direct-mail/signature (checked 2026-12-08): AccessKeySecret testsecret.
    params = dict(AccessKeyId='testid', AccountName="<a%b'>", Action='SingleSendMail', AddressType='1', Format='XML',
                  HtmlBody='4', RegionId='cn-hangzhou', ReplyToAddress='true', SignatureMethod='HMAC-SHA1',
                  SignatureNonce='c1b2c332-4cfb-4a0f-b8cc-ebe622aa0a5c', SignatureVersion='1.0', Subject='3',
                  TagName='2', Timestamp='2016-10-20T06:27:56Z', ToAddress='1@test.com', Version='2015-11-23')
    assert directmail.sign(params, 'testsecret') == 'llJfXJjBW3OacrVgxxsITgYaYm0='


@pytest.mark.parametrize('language,subject,line', [
    ('en', 'Your verification code', 'Verification code: 048213\n'),
    ('zh', '你的验证码', '验证码：048213\n'),
])
def test_one_signed_single_send_mail_to_singapore(language, subject, line):
    recorder = Recorder()
    assert mailer(recorder).send_code(EMAIL, CODE, language) is None
    assert len(recorder.requests) == 1
    request = recorder.requests[0]
    assert request.method == 'POST' and str(request.url) == 'https://dm.ap-southeast-1.aliyuncs.com/'
    assert request.headers['content-type'] == 'application/x-www-form-urlencoded'
    assert 'authorization' not in request.headers and 'cookie' not in request.headers
    params = recorder.params()
    signature = params.pop('Signature')
    assert set(params) == {'Action', 'AccountName', 'AddressType', 'ReplyToAddress', 'ToAddress', 'FromAlias', 'Subject',
                           'TextBody', 'Format', 'Version', 'AccessKeyId', 'SignatureMethod', 'SignatureVersion',
                           'SignatureNonce', 'Timestamp', 'RegionId'}  # no ClickTrace, no HtmlBody, no tag
    assert params['Action'] == 'SingleSendMail' and params['Version'] == '2015-11-23'
    assert params['RegionId'] == 'ap-southeast-1' and params['Format'] == 'JSON'
    assert params['AccountName'] == SENDER and params['AddressType'] == '1' and params['ReplyToAddress'] == 'false'
    assert params['ToAddress'] == EMAIL and params['FromAlias'] == 'Go2China'
    assert params['Subject'] == subject and line in params['TextBody'] and CODE in params['TextBody']
    assert '10' in params['TextBody']  # the code's validity is stated
    assert params['AccessKeyId'] == KEY_ID and params['SignatureMethod'] == 'HMAC-SHA1'
    assert params['SignatureVersion'] == '1.0'
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', params['Timestamp'])
    assert signature == _expected_signature(params, SECRET)
    assert SECRET not in request.content.decode('ascii') and SECRET not in str(request.url)
    assert len(params['Subject']) <= 100 and len(params['FromAlias']) < 15


def test_every_send_uses_a_fresh_nonce():
    recorder = Recorder()
    sender = mailer(recorder)
    sender.send_code(EMAIL, CODE, 'en')
    sender.send_code(EMAIL, CODE, 'en')
    assert recorder.params(0)['SignatureNonce'] != recorder.params(1)['SignatureNonce']


@pytest.mark.parametrize('recorder,kind', [
    (Recorder(status=400, body=b'{"Code":"InvalidToAddress","Message":"traveller@example.com 048213"}'), MailRejected),
    (Recorder(status=403, body=b'{}'), MailRejected),
    (Recorder(status=503, body=b''), MailRejected),
    (Recorder(status=302, body=b'', headers={'location': 'https://elsewhere.example/'}), MailRejected),
    (Recorder(body=b'not json'), MailBadResponse),
    (Recorder(body=b'{"RequestId":"req-1"}'), MailBadResponse),
    (Recorder(body=b'{"EnvId":1,"RequestId":"req-1"}'), MailBadResponse),
    (Recorder(body=b'["EnvId"]'), MailBadResponse),
    (Recorder(body=b'{"EnvId":"1","RequestId":"r","pad":"' + b'x' * 20000 + b'"}'), MailBadResponse),
    (Recorder(error=httpx.ConnectError('traveller@example.com')), MailTransportFailed),
    (Recorder(error=httpx.ReadTimeout('slow')), MailTransportFailed),
])
def test_failures_raise_a_fixed_kind_without_the_address_code_or_key(recorder, kind):
    with pytest.raises(kind) as caught:
        mailer(recorder).send_code(EMAIL, CODE, 'en')
    assert isinstance(caught.value, MailFailure)
    assert len(recorder.requests) == 1  # no retry, no redirect followed
    text = str(caught.value) + repr(caught.value) + repr(caught.value.args)
    for secret in (EMAIL, CODE, SECRET, KEY_ID, 'InvalidToAddress'):
        assert secret not in text
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


@pytest.mark.parametrize('email,code,language', [
    ('a,b@example.com', CODE, 'en'), ('a;b@example.com', CODE, 'en'), ('a b@example.com', CODE, 'en'),
    ('<a@example.com>', CODE, 'en'), ('a"b@example.com', CODE, 'en'), ('旅客@example.com', CODE, 'en'),
    ('a@example.com\r\nBcc: x@example.com', CODE, 'en'), ('nobody', CODE, 'en'), ('a@b@example.com', CODE, 'en'),
    ('a' * 250 + '@example.com', CODE, 'en'), (None, CODE, 'en'),
    (EMAIL, '12345', 'en'), (EMAIL, '1234567', 'en'), (EMAIL, '12345a', 'en'), (EMAIL, 123456, 'en'),
    (EMAIL, CODE, 'fr'), (EMAIL, CODE, None),
])
def test_one_plain_recipient_and_a_six_digit_code_or_nothing_is_sent(email, code, language):
    recorder = Recorder()
    with pytest.raises(MailFailure):
        mailer(recorder).send_code(email, code, language)
    assert recorder.requests == []


@pytest.mark.parametrize('key_id,secret,sender', [
    ('', SECRET, SENDER), ('short', SECRET, SENDER), ('has space 000000', SECRET, SENDER), (None, SECRET, SENDER),
    (KEY_ID, '', SENDER), (KEY_ID, 'short', SENDER), (KEY_ID, 'secret with space 0000000', SENDER), (KEY_ID, None, SENDER),
    (KEY_ID, SECRET, ''), (KEY_ID, SECRET, 'no-reply'), (KEY_ID, SECRET, 'No-Reply@mail.example.test'),
    (KEY_ID, SECRET, 'a,b@mail.example.test'), (KEY_ID, SECRET, None),
])
def test_credentials_are_checked_without_echoing_them(key_id, secret, sender):
    with pytest.raises(ValueError) as caught:
        DirectMail(key_id, secret, sender, transport=httpx.MockTransport(Recorder()))
    for value in (key_id, secret, sender):
        if value:
            assert value not in str(caught.value)


def test_the_secret_never_shows_in_repr_and_the_client_keeps_its_defaults():
    sender = DirectMail(KEY_ID, SECRET, SENDER)
    assert SECRET not in repr(sender) and SECRET not in str(vars(sender).get('account_name', ''))
    client = sender._client()
    try:
        assert client.follow_redirects is False and client.trust_env is False
        assert client.timeout.connect <= 3 and client.timeout.read <= 5
    finally:
        asyncio.run(client.aclose())


def test_one_overall_deadline_covers_the_whole_send(monkeypatch):
    """Opus review P2: per-phase timeouts do not bound DNS or a slow trickle; the signer path needs one deadline."""
    monkeypatch.setattr(directmail, 'TOTAL_SECONDS', 0.2)
    calls = []

    async def slow(request):
        calls.append(request)
        await asyncio.sleep(5)
        return httpx.Response(200, json={'EnvId': '1', 'RequestId': 'r'})

    started = time.monotonic()
    with pytest.raises(MailTransportFailed) as caught:
        DirectMail(KEY_ID, SECRET, SENDER, transport=httpx.MockTransport(slow)).send_code(EMAIL, CODE, 'en')
    assert time.monotonic() - started < 2 and len(calls) == 1
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    monkeypatch.undo()
    assert 0 < directmail.TOTAL_SECONDS <= 8  # well inside the API's 15 s wait for the signer


def test_a_stuck_name_lookup_does_not_outlive_the_deadline(monkeypatch):
    """Incremental review P2: the lookup runs in a worker thread; the send must not wait for it after the deadline.
    No network: the lookup itself is replaced and never returns an address within the test."""
    import socket
    monkeypatch.setattr(directmail, 'TOTAL_SECONDS', 0.3)
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: time.sleep(3) or [])
    started = time.monotonic()
    with pytest.raises(MailTransportFailed):
        DirectMail(KEY_ID, SECRET, SENDER).send_code(EMAIL, CODE, 'en')
    assert time.monotonic() - started < 1.5
