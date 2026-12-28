"""Aliyun DirectMail mailer and decoupled 7-language templates (#1883, #3649, ACCOUNT-SIGNIN@1.1).

No real credentials and no network: every request goes to an httpx.MockTransport. The key id and secret below are
fixture strings, not Aliyun keys.
"""
import ast
import asyncio
import base64
from dataclasses import FrozenInstanceError, fields
import hashlib
import hmac
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, quote

import httpx
import pytest

from cj_auth import directmail, verification_email_templates
from cj_auth.directmail import DirectMail, MailBadResponse, MailFailure, MailRejected, MailTransportFailed
from cj_auth.verification_email_templates import (
    LEGAL_ENTITY_FOOTER,
    REPLY_TO_ALIAS,
    RenderedVerificationEmail,
    build_verification_email,
)

KEY_ID = 'fixtureKeyId0001'
SECRET = 'fixtureSecretValue0000000000001'
SENDER = 'no-reply@mail.example.test'
EMAIL = 'traveller@example.com'
CODE = '048213'
ALL_LANGUAGES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
EXPECTED_SUBJECTS = {
    'en': 'Go To China — Your verification code',
    'zh': 'Go To China 验证码',
    'fr': 'Go To China — Votre code de vérification',
    'ja': 'Go To China 認証コードのお知らせ',
    'ru': 'Go To China — Ваш код подтверждения',
    'es': 'Go To China — Tu código de verificación',
    'ko': 'Go To China 인증 코드 안내',
    'de': 'Go To China — Ihr Bestätigungscode',
}
ALIYUN_REPLY_ADDRESS_RE = re.compile(r'^[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+$')


def _encode(value):
    return quote(value, safe='-_.~')


def _expected_signature(params, secret):
    canonical = '&'.join(_encode(k) + '=' + _encode(v) for k, v in sorted(params.items()))
    string = 'POST&' + _encode('/') + '&' + _encode(canonical)
    return base64.b64encode(hmac.new((secret + '&').encode(), string.encode(), hashlib.sha1).digest()).decode()


def _visible_text(html_doc):
    """Extract all text nodes from an HTML document (including <title> and <body>), preserving DOM order."""
    chunks = []

    class Extractor(HTMLParser):
        def handle_data(self, data):
            chunks.append(data)

    parser = Extractor(convert_charrefs=True)
    parser.feed(html_doc)
    parser.close()
    return ''.join(chunks)


def _html_title(html_doc):
    match = re.search(r'<title>(.*?)</title>', html_doc, flags=re.S)
    assert match is not None
    return match.group(1)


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


def mailer(recorder, *, log=None):
    return DirectMail(KEY_ID, SECRET, SENDER, transport=httpx.MockTransport(recorder), log=log)


@pytest.mark.parametrize('language', ALL_LANGUAGES)
def test_exact_digit_free_branded_subjects_for_all_seven_languages(language):
    expected = EXPECTED_SUBJECTS[language]
    assert verification_email_templates.SUBJECTS[language] == expected
    assert directmail.SUBJECTS[language] == expected
    assert re.search(r'\d', expected) is None
    assert len(expected) <= 100
    rendered = build_verification_email(CODE, language)
    assert rendered.subject == expected
    assert _html_title(rendered.html_body) == expected
    assert re.search(r'\d', _html_title(rendered.html_body)) is None


@pytest.mark.parametrize('language', ALL_LANGUAGES)
def test_the_code_is_the_first_number_a_reader_or_device_sees(language):
    # iOS AutoFill hard lock: Subject and <title> have zero digits, and in BOTH TextBody and HtmlBody (visible text
    # and raw HTML ordering against brand/domain/support), the 6-digit code strictly precedes "Go2China", "10",
    # "go2china.space", and SUPPORT_EMAIL, with zero digits ahead of the code.
    recorder = Recorder()
    mailer(recorder).send_code(EMAIL, CODE, language)
    params = recorder.params()
    subject = params['Subject']
    text_body = params['TextBody']
    html_body = params['HtmlBody']
    visible_html = _visible_text(html_body)

    assert params['FromAlias'] == 'Go2China'
    assert re.search(r'\d', subject) is None and CODE not in subject
    assert re.search(r'\d', _html_title(html_body)) is None

    assert text_body.startswith(directmail.BODIES[language].split('{code}')[0] + CODE + '\n')
    assert text_body.startswith('Go To China\n\n')
    for marker in ('Go2China', '10', 'go2china.space', directmail.SUPPORT_EMAIL, LEGAL_ENTITY_FOOTER):
        assert marker in text_body
        assert text_body.index(CODE) < text_body.index(marker)
    assert re.search(r'\d', text_body[:text_body.index(CODE)]) is None
    assert re.findall(r'\d+', text_body)[0] == CODE

    assert 'Go To China' in visible_html[:visible_html.index(CODE)]
    for marker in ('Go2China', '10', 'go2china.space', directmail.SUPPORT_EMAIL, LEGAL_ENTITY_FOOTER):
        assert marker in visible_html
        assert visible_html.index(CODE) < visible_html.index(marker)
    assert re.search(r'\d', visible_html[:visible_html.index(CODE)]) is None
    assert re.findall(r'\d+', visible_html)[0] == CODE
    assert re.findall(r'\d+', re.sub(r'\s+', '', visible_html))[0] == CODE
    for marker in ('Go2China', 'go2china.space', directmail.SUPPORT_EMAIL, LEGAL_ENTITY_FOOTER):
        assert html_body.index(CODE) < html_body.index(marker)


@pytest.mark.parametrize('language', ALL_LANGUAGES)
def test_html_and_text_dual_channel_compact_strict_inline_zero_external_compliance(language):
    recorder = Recorder()
    mailer(recorder).send_code(EMAIL, CODE, language)
    params = recorder.params()
    html_body = params['HtmlBody']
    text_body = params['TextBody']
    lower_html = html_body.lower()

    # 100% inline CSS only; zero external images/resources; zero links; zero JS; ClickTrace off; no List-Unsubscribe.
    assert 'style="' in html_body
    assert '<style' not in lower_html and '<link' not in lower_html
    assert '<table' not in lower_html
    assert '<img' not in lower_html and '<svg' not in lower_html
    assert re.search(r'<a\b', lower_html) is None and 'href=' not in lower_html
    assert '<script' not in lower_html and 'javascript:' not in lower_html
    assert re.search(r'\bon[a-z]+\s*=', lower_html) is None
    for forbidden in ('http://', 'https://', 'url(', 'list-unsubscribe'):
        assert forbidden not in lower_html and forbidden not in text_body.lower()
    assert params['ClickTrace'] == '0'
    for forbidden_param in ('TagName', 'UnSubscribeLinkType', 'UnSubscribeFilterLevel', 'Headers'):
        assert forbidden_param not in params

    # Go2China warm cream/ivory card palette + monospace code box + 10-minute label + official support & entity footer.
    for token in ('#FAF6EF', '#FFFFFF', '#E4DACB', '#C0352B', '#1F1A15', 'monospace', 'font-weight:700'):
        assert token in html_body
    assert '10' in html_body and '10' in text_body
    assert 'admin@go2china.space' in html_body and 'admin@go2china.space' in text_body
    assert LEGAL_ENTITY_FOOTER in html_body and LEGAL_ENTITY_FOOTER in text_body

    # Compact HTML footprint & healthy HTML-to-Text byte ratio (baseline was 3010-3290 B / 5.3x-9.5x).
    html_bytes = len(html_body.encode('utf-8'))
    text_bytes = len(text_body.encode('utf-8'))
    assert html_bytes < 2200
    assert html_bytes / text_bytes < 5.0


@pytest.mark.parametrize('language', ALL_LANGUAGES)
def test_one_wording_covers_sign_in_password_setup_and_link(language):
    # ACCOUNT-SIGNIN@1.1: one email challenge serves code sign-in and password-setup; the worker cannot tell which.
    text_body = directmail.render_text_body(CODE, language)
    html_text = _visible_text(directmail.render_html_body(CODE, language))
    words = {
        'en': ('sign in', 'create your account', 'reset your password', 'new sign-in method', 'ignore'),
        'zh': ('登录', '创建账号', '重设密码', '新的登录方式', '忽略'),
        'fr': ('vous connecter', 'créer votre compte', 'réinitialiser votre mot de passe',
               'nouvelle méthode de connexion', 'ignorer'),
        'ja': ('ログイン', 'アカウント作成', 'パスワードの再設定', '新しいログイン方法の確認', '心当たりがない'),
        'ru': ('войти в аккаунт', 'создать его', 'сбросить пароль', 'новый способ входа', 'проигнорируйте'),
        'es': ('iniciar sesión', 'crear tu cuenta', 'restablecer tu contraseña',
               'nuevo método de acceso', 'ignorar'),
        'ko': ('로그인', '계정 생성', '비밀번호 재설정', '새 로그인 방법 확인', '무시'),
        'de': ('anzumelden', 'Konto zu erstellen', 'Passwort zurückzusetzen', 'neue Anmeldemethode', 'ignorieren'),
    }[language]
    for surface in (text_body, html_text):
        assert all(word in surface for word in words)
    for surface in (directmail.SUBJECTS[language], text_body, html_text):
        assert 'sign-in code' not in surface.lower() and '登录验证码' not in surface


def test_verification_email_templates_are_pure_immutable_and_decoupled_from_transport():
    # Pure module check: zero httpx / DirectMail / network transport imports so Plan B (Resend) can reuse cleanly.
    source_path = Path(verification_email_templates.__file__)
    tree = ast.parse(source_path.read_text(encoding='utf-8'))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split('.')[0])
    assert imported <= {'dataclasses', 'html', 're'}

    rendered = build_verification_email(CODE, 'zh-CN')
    assert type(rendered) is RenderedVerificationEmail
    assert tuple(f.name for f in fields(RenderedVerificationEmail)) == (
        'subject', 'text_body', 'html_body', 'support_email', 'reply_to_alias',
    )
    assert rendered.subject == EXPECTED_SUBJECTS['zh']
    assert rendered.text_body == verification_email_templates.render_text_body(CODE, 'zh')
    assert rendered.html_body == verification_email_templates.render_html_body(CODE, 'zh')
    assert rendered.support_email == 'admin@go2china.space'
    assert rendered.reply_to_alias == 'Go To China'
    assert ALIYUN_REPLY_ADDRESS_RE.fullmatch(rendered.support_email) is not None
    assert len(rendered.reply_to_alias) < 15 and re.search(r'\d', rendered.reply_to_alias) is None
    with pytest.raises(FrozenInstanceError):
        rendered.subject = 'mutated'

    # Backwards-compatible re-exports on cj_auth.directmail stay wired to the exact same objects.
    assert directmail.TEMPLATES is verification_email_templates.TEMPLATES
    assert directmail.SUBJECTS is verification_email_templates.SUBJECTS
    assert directmail.BODIES is verification_email_templates.BODIES
    assert directmail.build_verification_email is verification_email_templates.build_verification_email
    assert directmail.normalize_language is verification_email_templates.normalize_language
    assert directmail.render_text_body is verification_email_templates.render_text_body
    assert directmail.render_html_body is verification_email_templates.render_html_body


@pytest.mark.parametrize('raw_language,expected', [
    ('en', 'en'), ('EN', 'en'), ('en-US', 'en'), ('en_GB', 'en'),
    ('zh', 'zh'), ('zh-Hans', 'zh'), ('zh-CN', 'zh'), ('zh_CN', 'zh'), ('zh-SG', 'zh'),
    ('fr', 'fr'), ('fr-FR', 'fr'), ('fr-CA', 'fr'),
    ('ja', 'ja'), ('ja-JP', 'ja'),
    ('ru', 'ru'), ('ru-RU', 'ru'),
    ('es', 'es'), ('es-ES', 'es'), ('es-MX', 'es'),
    ('ko', 'ko'), ('ko-KR', 'ko'),
    ('de', 'de'), ('de-DE', 'de'), ('de-AT', 'de'),
    ('pt', 'en'), ('pt-BR', 'en'), ('it', 'en'),
    ('ar', 'en'), ('zh-Hant', 'en'), ('zh-TW', 'en'), ('unknown', 'en'),
])
def test_language_normalization_and_unknown_fallback_to_en(raw_language, expected):
    assert directmail.normalize_language(raw_language) == expected
    rendered = build_verification_email(CODE, raw_language)
    recorder = Recorder()
    mailer(recorder).send_code(EMAIL, CODE, raw_language)
    params = recorder.params()
    assert params['Subject'] == directmail.SUBJECTS[expected] == rendered.subject
    assert params['TextBody'] == directmail.render_text_body(CODE, expected) == rendered.text_body
    assert params['HtmlBody'] == directmail.render_html_body(CODE, expected) == rendered.html_body


def test_signature_matches_the_official_sample():
    # https://www.alibabacloud.com/help/en/direct-mail/signature (checked 2026-12-08): AccessKeySecret testsecret.
    params = dict(AccessKeyId='testid', AccountName="<a%b'>", Action='SingleSendMail', AddressType='1', Format='XML',
                  HtmlBody='4', RegionId='cn-hangzhou', ReplyToAddress='true', SignatureMethod='HMAC-SHA1',
                  SignatureNonce='c1b2c332-4cfb-4a0f-b8cc-ebe622aa0a5c', SignatureVersion='1.0', Subject='3',
                  TagName='2', Timestamp='2016-10-20T06:27:56Z', ToAddress='1@test.com', Version='2015-11-23')
    assert directmail.sign(params, 'testsecret') == 'llJfXJjBW3OacrVgxxsITgYaYm0='


@pytest.mark.parametrize('language', ALL_LANGUAGES)
def test_one_signed_single_send_mail_to_singapore(language):
    recorder = Recorder()
    logs = []
    assert mailer(recorder, log=logs.append).send_code(EMAIL, CODE, language) is None
    assert logs == []
    assert len(recorder.requests) == 1
    request = recorder.requests[0]
    assert request.method == 'POST' and str(request.url) == 'https://dm.ap-southeast-1.aliyuncs.com/'
    assert request.headers['content-type'] == 'application/x-www-form-urlencoded'
    assert 'authorization' not in request.headers and 'cookie' not in request.headers
    params = recorder.params()
    signature = params.pop('Signature')
    assert set(params) == {
        'Action', 'AccountName', 'AddressType', 'ReplyToAddress', 'ReplyAddress', 'ReplyAddressAlias',
        'ClickTrace', 'ToAddress', 'FromAlias', 'Subject', 'HtmlBody', 'TextBody', 'Format', 'Version',
        'AccessKeyId', 'SignatureMethod', 'SignatureVersion', 'SignatureNonce', 'Timestamp', 'RegionId',
    }
    assert params['Action'] == 'SingleSendMail' and params['Version'] == '2015-11-23'
    assert params['RegionId'] == 'ap-southeast-1' and params['Format'] == 'JSON'
    assert params['AccountName'] == SENDER and params['AddressType'] == '1'
    # Official DirectMail SingleSendMail safety: ReplyToAddress='false' avoids requiring a console-verified reply-to
    # on AccountName (404 InvalidMailAddressReplyName.Malformed), while ReplyAddress + ReplyAddressAlias supply the
    # per-request Reply-To header within Aliyun's documented format/length rules.
    assert params['ReplyToAddress'] == 'false'
    assert params['ReplyAddress'] == directmail.SUPPORT_EMAIL
    assert ALIYUN_REPLY_ADDRESS_RE.fullmatch(params['ReplyAddress']) is not None
    assert params['ReplyAddressAlias'] == REPLY_TO_ALIAS == 'Go To China'
    assert len(params['ReplyAddressAlias']) < 15 and re.search(r'\d', params['ReplyAddressAlias']) is None
    assert params['ClickTrace'] == '0'
    assert params['ToAddress'] == EMAIL and params['FromAlias'] == 'Go2China'
    assert params['Subject'] == directmail.SUBJECTS[language]
    assert CODE in params['TextBody'] and CODE in params['HtmlBody']
    assert '10' in params['TextBody'] and '10' in params['HtmlBody']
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


@pytest.mark.parametrize('recorder,kind,expected_log', [
    (Recorder(status=400, body=b'{"Code":"InvalidToAddress","RequestId":"req-400","Message":"traveller@example.com 048213"}'),
     MailRejected, dict(error_type='MailRejected', http_status=400, aliyun_code='InvalidToAddress', request_id='req-400', cause_type=None)),
    (Recorder(status=403, body=b'{}'),
     MailRejected, dict(error_type='MailRejected', http_status=403, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(status=503, body=b''),
     MailRejected, dict(error_type='MailRejected', http_status=503, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(status=302, body=b'{"Code":"ShouldNotRead","RequestId":"req-302"}',
              headers={'location': 'https://elsewhere.example/'}),
     MailRejected, dict(error_type='MailRejected', http_status=302, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(body=b'not json'),
     MailBadResponse, dict(error_type='MailBadResponse', http_status=200, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(body=b'{"RequestId":"req-1"}'),
     MailBadResponse, dict(error_type='MailBadResponse', http_status=200, aliyun_code=None, request_id='req-1', cause_type=None)),
    (Recorder(body=b'{"EnvId":1,"RequestId":"req-1"}'),
     MailBadResponse, dict(error_type='MailBadResponse', http_status=200, aliyun_code=None, request_id='req-1', cause_type=None)),
    (Recorder(body=b'["EnvId"]'),
     MailBadResponse, dict(error_type='MailBadResponse', http_status=200, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(body=b'{"EnvId":"1","RequestId":"r","pad":"' + b'x' * 20000 + b'"}'),
     MailBadResponse, dict(error_type='MailBadResponse', http_status=200, aliyun_code=None, request_id=None, cause_type=None)),
    (Recorder(error=httpx.ConnectError('traveller@example.com')),
     MailTransportFailed, dict(error_type='MailTransportFailed', http_status=None, aliyun_code=None, request_id=None, cause_type='ConnectError')),
    (Recorder(error=httpx.ReadTimeout('slow')),
     MailTransportFailed, dict(error_type='MailTransportFailed', http_status=None, aliyun_code=None, request_id=None, cause_type='ReadTimeout')),
])
def test_failures_raise_a_fixed_kind_and_emit_redacted_structured_log(recorder, kind, expected_log):
    logs = []
    with pytest.raises(kind) as caught:
        mailer(recorder, log=logs.append).send_code(EMAIL, CODE, 'en')
    assert isinstance(caught.value, MailFailure)
    assert len(recorder.requests) == 1  # no retry, no redirect followed
    text = str(caught.value) + repr(caught.value) + repr(caught.value.args)
    for secret in (EMAIL, CODE, SECRET, KEY_ID, 'InvalidToAddress'):
        assert secret not in text
    assert caught.value.__cause__ is None and caught.value.__suppress_context__

    assert len(logs) == 1
    assert logs[0].startswith('DIRECTMAIL_SEND_FAILED ')
    parsed = json.loads(logs[0].split(' ', 1)[1])
    assert parsed == expected_log
    sent_signature = recorder.params()['Signature']
    for secret in (EMAIL, CODE, SECRET, KEY_ID, sent_signature, 'Message'):
        assert secret not in logs[0]


def test_hostile_error_response_cannot_echo_secrets_into_redacted_log():
    def hostile(request):
        pairs = dict(parse_qsl(request.content.decode('ascii'), keep_blank_values=True))
        payload = json.dumps({
            'Code': KEY_ID,
            'RequestId': CODE,
            'Message': f'{EMAIL} {CODE} {SECRET} {pairs["Signature"]}',
        }).encode()
        return httpx.Response(400, content=payload, headers={'content-type': 'application/json'})

    logs = []
    with pytest.raises(MailRejected):
        DirectMail(KEY_ID, SECRET, SENDER, transport=httpx.MockTransport(hostile), log=logs.append).send_code(EMAIL, CODE, 'en')
    assert len(logs) == 1
    parsed = json.loads(logs[0].split(' ', 1)[1])
    assert parsed == dict(error_type='MailRejected', http_status=400, aliyun_code=None, request_id=None, cause_type=None)
    for secret in (EMAIL, CODE, SECRET, KEY_ID):
        assert secret not in logs[0]


def test_default_logger_emits_redacted_warning_without_log_callback(caplog):
    recorder = Recorder(
        status=403,
        body=b'{"Code":"SignatureDoesNotMatch","RequestId":"req-403","Message":"bad key fixtureKeyId0001 traveller@example.com 048213"}',
    )
    with caplog.at_level(logging.WARNING, logger='cj_auth.directmail'):
        with pytest.raises(MailRejected):
            mailer(recorder).send_code(EMAIL, CODE, 'en')
    warnings = [r.getMessage() for r in caplog.records if r.name == 'cj_auth.directmail']
    assert len(warnings) == 1
    assert warnings[0].startswith('DIRECTMAIL_SEND_FAILED ')
    parsed = json.loads(warnings[0].split(' ', 1)[1])
    assert parsed == dict(error_type='MailRejected', http_status=403, aliyun_code='SignatureDoesNotMatch',
                          request_id='req-403', cause_type=None)
    sent_signature = recorder.params()['Signature']
    for secret in (EMAIL, CODE, SECRET, KEY_ID, sent_signature):
        assert secret not in warnings[0]


@pytest.mark.parametrize('email,code,language', [
    ('a,b@example.com', CODE, 'en'), ('a;b@example.com', CODE, 'en'), ('a b@example.com', CODE, 'en'),
    ('<a@example.com>', CODE, 'en'), ('a"b@example.com', CODE, 'en'), ('旅客@example.com', CODE, 'en'),
    ('a@example.com\r\nBcc: x@example.com', CODE, 'en'), ('nobody', CODE, 'en'), ('a@b@example.com', CODE, 'en'),
    ('a' * 250 + '@example.com', CODE, 'en'), (None, CODE, 'en'),
    (EMAIL, '12345', 'en'), (EMAIL, '1234567', 'en'), (EMAIL, '12345a', 'en'), (EMAIL, 123456, 'en'),
    (EMAIL, CODE, ''), (EMAIL, CODE, '   '), (EMAIL, CODE, 'en\r\n'), (EMAIL, CODE, 'a' * 40),
    (EMAIL, CODE, None), (EMAIL, CODE, 123),
])
def test_one_plain_recipient_and_a_six_digit_code_or_nothing_is_sent(email, code, language):
    recorder = Recorder()
    logs = []
    with pytest.raises(MailFailure):
        mailer(recorder, log=logs.append).send_code(email, code, language)
    assert recorder.requests == []
    assert len(logs) == 1
    assert json.loads(logs[0].split(' ', 1)[1]) == dict(
        error_type='MailFailure', http_status=None, aliyun_code=None, request_id=None, cause_type=None)
    for bad in (email, code, language):
        if type(bad) is str and len(bad) >= 4:
            assert bad not in logs[0]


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
    calls, logs = [], []

    async def slow(request):
        calls.append(request)
        await asyncio.sleep(5)
        return httpx.Response(200, json={'EnvId': '1', 'RequestId': 'r'})

    started = time.monotonic()
    with pytest.raises(MailTransportFailed) as caught:
        DirectMail(KEY_ID, SECRET, SENDER, transport=httpx.MockTransport(slow), log=logs.append).send_code(EMAIL, CODE, 'en')
    assert time.monotonic() - started < 2 and len(calls) == 1
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert len(logs) == 1 and json.loads(logs[0].split(' ', 1)[1])['error_type'] == 'MailTransportFailed'
    monkeypatch.undo()
    assert 0 < directmail.TOTAL_SECONDS <= 8  # well inside the API's 15 s wait for the signer


def test_a_stuck_name_lookup_does_not_outlive_the_deadline(monkeypatch):
    """Incremental review P2: the lookup runs in a worker thread; the send must not wait for it after the deadline.
    No network: the lookup itself is replaced and never returns an address within the test."""
    import socket
    monkeypatch.setattr(directmail, 'TOTAL_SECONDS', 0.3)
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: time.sleep(3) or [])
    started = time.monotonic()
    logs = []
    with pytest.raises(MailTransportFailed):
        DirectMail(KEY_ID, SECRET, SENDER, log=logs.append).send_code(EMAIL, CODE, 'en')
    assert time.monotonic() - started < 1.5
    assert len(logs) == 1 and json.loads(logs[0].split(' ', 1)[1])['error_type'] == 'MailTransportFailed'
