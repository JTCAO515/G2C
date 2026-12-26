"""Aliyun DirectMail (邮件推送, Singapore) mailer for formal sign-in email codes (#1883, #3649, ACCOUNT-SIGNIN@1.1).

One SingleSendMail call per code: HTTPS POST, form-encoded, to the Singapore public endpoint, RPC signature
HMAC-SHA1 version 1.0. Sources, checked 2026-12-08 & 2026-12-26:
  https://www.alibabacloud.com/help/en/direct-mail/api-dm-2015-11-23-singlesendmail (parameters)
  https://help.aliyun.com/zh/direct-mail/api-dm-2015-11-23-singlesendmail (ZH parameters)
  https://api.aliyun.com/meta/v1/products/Dm/versions/2015-11-23/api-docs.json (OpenAPI schema & error catalog)
  https://help.aliyun.com/en/direct-mail/api-endpoints (ap-southeast-1: dm.ap-southeast-1.aliyuncs.com, 2015-11-23)
  https://www.alibabacloud.com/help/en/direct-mail/signature (signing; `sign` reproduces its sample)

Reply-To parameter safety (verified against Dm/2015-11-23 OpenAPI schema & 146-entry error catalog):
  - `ReplyToAddress` (required string 'true'/'false') controls whether to use the *console-configured* reply-to
    address on `AccountName` ("status must be verified"; setting 'true' without a verified console reply-to risks
    404 `InvalidMailAddressReplyName.Malformed` / 400 `InvalidMailAddress.Unverified`). We therefore keep
    `ReplyToAddress='false'`.
  - `ReplyAddress` and `ReplyAddressAlias` are optional per-request API parameters (also supported by BatchSendMail,
    which has no `ReplyToAddress` flag). The only documented validation errors are pure format/length checks:
    `400 InvalidReplyAddress.Malformed` (`[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+`) and `400 InvalidReplyAddressAlias.Malformed`
    (length <= 15 chars). Passing `ReplyAddress='admin@go2china.space'` and `ReplyAddressAlias='Go To China'` (11 chars)
    satisfies both rules with zero console pre-verification risk.

Templates and 7-language copy live in `cj_auth.verification_email_templates` (re-exported here for backwards
compatibility). Only the recipient address, a fixed digit-free subject, compact inline-CSS HtmlBody + matching
TextBody, and ReplyAddress/ReplyAddressAlias leave the worker: zero external images, zero links, zero JS,
ClickTrace='0', no TagName, no List-Unsubscribe. Nothing is retried and no redirect is followed; failures emit a
structured redacted warning (HTTP status, sanitized Aliyun Code / RequestId, error type — never email, code,
AccessKeyId, AccessKeySecret, signature or Message) and raise a fixed-message MailFailure subclass.
"""
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import re
import secrets

import httpx

from .verification_email_templates import (  # noqa: F401 - backwards-compatible re-exports
    BODIES,
    BRAND_DISPLAY_NAME,
    BRAND_NAME,
    CODE,
    EmailTemplate,
    FALLBACK_LANGUAGE,
    FROM_ALIAS,
    LEGAL_ENTITY_FOOTER,
    REPLY_TO_ALIAS,
    RenderedVerificationEmail,
    SUBJECTS,
    SUPPORT_EMAIL,
    SUPPORTED_LANGUAGES,
    TEMPLATES,
    build_verification_email,
    normalize_language,
    render_html_body,
    render_text_body,
)

HOST = 'dm.ap-southeast-1.aliyuncs.com'
URL = 'https://' + HOST + '/'
REGION = 'ap-southeast-1'
VERSION = '2015-11-23'
MAX_RESPONSE = 16 * 1024
# A link code is mailed on the signer request path (the API waits at most 15 s for the single-threaded signer), so
# every phase is short and one overall deadline covers the whole send, DNS included (review P2).
TIMEOUT = httpx.Timeout(connect=2.0, read=4.0, write=2.0, pool=2.0)
TOTAL_SECONDS = 6.0
KEY_ID = re.compile(r'[A-Za-z0-9]{8,64}')
KEY_SECRET = re.compile(r'[A-Za-z0-9]{16,128}')
SENDER = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}@[a-z0-9-]+(?:[.][a-z0-9-]+)+')
# One plain ASCII recipient: no list separators, quotes, brackets, spaces or line breaks can reach ToAddress.
RECIPIENT = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+")
# Matches Aliyun DirectMail `InvalidReplyAddress.Malformed` character set strictly.
REPLY_ADDRESS = re.compile(r'[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+')
_SAFE_ALIYUN_CODE = re.compile(r'^[A-Za-z][A-Za-z0-9._-]{0,63}$')
_SAFE_REQUEST_ID = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
_SAFE_CAUSE_TYPE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')
_ENCODE_SAFE = frozenset(b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~')
_LOGGER = logging.getLogger(__name__)


class MailFailure(Exception):
    """The code was not handed to DirectMail. Fixed text only."""


class MailRejected(MailFailure):
    """DirectMail answered with a non-200 status (including any redirect)."""


class MailBadResponse(MailFailure):
    """A 200 whose body is not the documented JSON {EnvId, RequestId}, or is too large."""


class MailTransportFailed(MailFailure):
    """Connection, TLS or timeout failure (including the overall deadline) before an answer."""


def percent_encode(value):
    """RFC 3986 unreserved characters kept; everything else %XX over UTF-8 (space is %20, '*' is %2A)."""
    return ''.join(chr(b) if b in _ENCODE_SAFE else '%%%02X' % b for b in value.encode('utf-8'))


def _canonical(params):
    return '&'.join(percent_encode(k) + '=' + percent_encode(v) for k, v in sorted(params.items()))


def sign(params, secret):
    """Signature of a POST RPC request: Base64(HMAC-SHA1(secret + '&', 'POST&%2F&' + encode(canonical)))."""
    string = 'POST&' + percent_encode('/') + '&' + percent_encode(_canonical(params))
    return base64.b64encode(hmac.new((secret + '&').encode('utf-8'), string.encode('utf-8'), hashlib.sha1).digest()).decode()


def _sanitize_token(value, pattern, blocked):
    if type(value) is not str or pattern.fullmatch(value) is None:
        return None
    if CODE.fullmatch(value) is not None:
        return None
    if any(secret and secret in value for secret in blocked):
        return None
    return value


def _extract_aliyun_meta(raw, blocked):
    """Extract only sanitized Aliyun `Code` and `RequestId` from a bounded JSON response; never `Message` or raw body."""
    if not raw or len(raw) > MAX_RESPONSE:
        return None, None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None, None
    if type(parsed) is not dict:
        return None, None
    return (
        _sanitize_token(parsed.get('Code'), _SAFE_ALIYUN_CODE, blocked),
        _sanitize_token(parsed.get('RequestId'), _SAFE_REQUEST_ID, blocked),
    )


def _run(coroutine):
    """Like asyncio.run, but never waits for the default executor on the way out: a name lookup stuck in the
    system resolver keeps its own thread until the resolver gives up, while the send returns at the deadline.
    Callers are worker threads (background mail, the signer's request thread), which have no running loop."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coroutine)
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            loop.close()  # shuts the default executor down with wait=False


class DirectMail:
    """FormalSignin mailer. `transport` is for tests only (an httpx transport); production uses httpx defaults with TLS
    verification on, no proxy from the environment and no redirects."""

    def __init__(self, access_key_id, access_key_secret, account_name, *, transport=None, log=None):
        if type(access_key_id) is not str or KEY_ID.fullmatch(access_key_id) is None:
            raise ValueError('explicit DirectMail access key id required')
        if type(access_key_secret) is not str or KEY_SECRET.fullmatch(access_key_secret) is None:
            raise ValueError('explicit DirectMail access key secret required')
        if type(account_name) is not str or SENDER.fullmatch(account_name) is None:
            raise ValueError('explicit DirectMail sender address required')
        self.access_key_id, self.account_name, self._transport = access_key_id, account_name, transport
        self.__secret = access_key_secret
        self._log = log

    def __repr__(self):
        return f'DirectMail(region={REGION!r}, sender={self.account_name!r})'

    def _emit_failure(self, error_type, *, http_status=None, aliyun_code=None, request_id=None, cause_type=None):
        safe_cause = (cause_type if type(cause_type) is str and _SAFE_CAUSE_TYPE.fullmatch(cause_type) is not None
                      else None)
        event = {
            'aliyun_code': aliyun_code,
            'cause_type': safe_cause,
            'error_type': error_type,
            'http_status': http_status if type(http_status) is int else None,
            'request_id': request_id,
        }
        line = 'DIRECTMAIL_SEND_FAILED ' + json.dumps(event, separators=(',', ':'), sort_keys=True)
        if self._log is not None:
            self._log(line)
        else:
            _LOGGER.warning('%s', line)

    def _client(self):
        return httpx.AsyncClient(transport=self._transport, timeout=TIMEOUT, follow_redirects=False, trust_env=False)

    async def _post(self, body):
        async with asyncio.timeout(TOTAL_SECONDS):
            async with self._client() as client:
                async with client.stream('POST', URL, content=body, headers={
                        'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json',
                        'Accept-Encoding': 'identity'}) as response:
                    raw = b''
                    # Read bounded JSON on 200 and 4xx/5xx so Aliyun Code/RequestId can be logged safely; skip 3xx.
                    if response.status_code == 200 or 400 <= response.status_code < 600:
                        async for chunk in response.aiter_bytes():
                            raw += chunk
                            if len(raw) > MAX_RESPONSE:
                                break
                    return response.status_code, raw

    def send_code(self, email, code, language):
        try:
            rendered = build_verification_email(code, language)
        except ValueError:
            rendered = None
        if (type(email) is not str or len(email) > 254 or RECIPIENT.fullmatch(email) is None
                or rendered is None
                or REPLY_ADDRESS.fullmatch(rendered.support_email) is None
                or not (1 <= len(rendered.reply_to_alias) < 15)):
            self._emit_failure('MailFailure')
            raise MailFailure('message refused before sending')
        params = {
            'Action': 'SingleSendMail',
            'AccountName': self.account_name,
            'AddressType': '1',
            'ReplyToAddress': 'false',
            'ReplyAddress': rendered.support_email,
            'ReplyAddressAlias': rendered.reply_to_alias,
            'ClickTrace': '0',
            'ToAddress': email,
            'FromAlias': FROM_ALIAS,
            'Subject': rendered.subject,
            'HtmlBody': rendered.html_body,
            'TextBody': rendered.text_body,
            'Format': 'JSON',
            'Version': VERSION,
            'RegionId': REGION,
            'AccessKeyId': self.access_key_id,
            'SignatureMethod': 'HMAC-SHA1',
            'SignatureVersion': '1.0',
            'SignatureNonce': secrets.token_hex(16),
            'Timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        }
        signature = sign(params, self.__secret)
        blocked = (email, code, self.access_key_id, self.__secret, signature)
        body = ('Signature=' + percent_encode(signature) + '&' + _canonical(params)).encode('ascii')
        try:
            status, raw = _run(self._post(body))
        except (httpx.HTTPError, TimeoutError) as exc:
            self._emit_failure('MailTransportFailed', cause_type=type(exc).__name__)
            raise MailTransportFailed('DirectMail unreachable') from None
        except Exception as exc:  # noqa: BLE001 - never leak secrets/email in unexpected transport errors
            self._emit_failure('MailFailure', cause_type=type(exc).__name__)
            raise MailFailure('DirectMail send failed') from None
        if status != 200:
            aliyun_code, request_id = _extract_aliyun_meta(raw, blocked)
            self._emit_failure('MailRejected', http_status=status, aliyun_code=aliyun_code, request_id=request_id)
            raise MailRejected('DirectMail refused the message') from None
        try:
            answer = json.loads(raw) if len(raw) <= MAX_RESPONSE else None
        except ValueError:
            answer = None
        if (type(answer) is not dict or type(answer.get('EnvId')) is not str
                or type(answer.get('RequestId')) is not str):
            aliyun_code, request_id = _extract_aliyun_meta(raw, blocked)
            self._emit_failure('MailBadResponse', http_status=status, aliyun_code=aliyun_code, request_id=request_id)
            raise MailBadResponse('DirectMail answer not understood') from None
