"""Aliyun DirectMail (邮件推送, Singapore) mailer for formal sign-in email codes (#1883, ACCOUNT-SIGNIN@1).

One SingleSendMail call per code: HTTPS POST, form-encoded, to the Singapore public endpoint, RPC signature
HMAC-SHA1 version 1.0. Sources, read 2026-12-08:
  https://www.alibabacloud.com/help/en/direct-mail/api-dm-2015-11-23-singlesendmail (parameters)
  https://help.aliyun.com/en/direct-mail/api-endpoints (ap-southeast-1: dm.ap-southeast-1.aliyuncs.com, 2015-11-23)
  https://www.alibabacloud.com/help/en/direct-mail/signature (signing; `sign` reproduces its sample)
Only the recipient address, a fixed subject and a fixed text body with the code leave the worker: no click tracking,
no HTML, no tag. Nothing is retried and no redirect is followed; a failure raises a MailFailure subclass whose type
name is the only thing FormalSignin logs (never the address, the code, the key or the response body).
"""
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets

import httpx

HOST = 'dm.ap-southeast-1.aliyuncs.com'
URL = 'https://' + HOST + '/'
REGION = 'ap-southeast-1'
VERSION = '2015-11-23'
# The brand stays "Go2China" (JT, 2026-12-08). On Apple devices the "2" in it was offered as the one-time code when it
# came first (Codex real-device check, 2026-12-07), so the subject holds no digit and the six digits open the body,
# ahead of any brand text. The sender name still shows the "2"; JT's real-device check covers that the keyboard offers
# the six-digit code, not "2".
FROM_ALIAS = 'Go2China'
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
CODE = re.compile(r'[0-9]{6}')
# One message for every email code. ACCOUNT-SIGNIN@1.1: the same email challenge serves code sign-in and
# password-setup (register, reset), and the worker never knows which, so the wording names all of them. Link codes
# (a new Apple/Google sign-in for an account that holds this email) use the same text.
SUBJECTS = {'en': 'Your verification code', 'zh': '你的验证码'}
BODIES = {
    'en': 'Verification code: {code}\n'
          'Valid for 10 minutes. It can be used once.\n\n'
          'Enter this code in the Go2China app to continue: to sign in, create your account, reset your password '
          'or confirm a new sign-in method.\n\n'
          'Did not ask for this code? You can ignore this email. Never share the code with anyone.\n',
    'zh': '验证码：{code}\n'
          '10 分钟内有效，只能使用一次。\n\n'
          '请在 Go2China App 中输入此验证码继续：登录、创建账号、重设密码或确认新的登录方式。\n\n'
          '如果不是你本人操作，请忽略这封邮件，也不要把验证码告诉任何人。\n',
}
_ENCODE_SAFE = frozenset(b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~')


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

    def __init__(self, access_key_id, access_key_secret, account_name, *, transport=None):
        if type(access_key_id) is not str or KEY_ID.fullmatch(access_key_id) is None:
            raise ValueError('explicit DirectMail access key id required')
        if type(access_key_secret) is not str or KEY_SECRET.fullmatch(access_key_secret) is None:
            raise ValueError('explicit DirectMail access key secret required')
        if type(account_name) is not str or SENDER.fullmatch(account_name) is None:
            raise ValueError('explicit DirectMail sender address required')
        self.access_key_id, self.account_name, self._transport = access_key_id, account_name, transport
        self.__secret = access_key_secret

    def __repr__(self):
        return f'DirectMail(region={REGION!r}, sender={self.account_name!r})'

    def _client(self):
        return httpx.AsyncClient(transport=self._transport, timeout=TIMEOUT, follow_redirects=False, trust_env=False)

    async def _post(self, body):
        async with asyncio.timeout(TOTAL_SECONDS):
            async with self._client() as client:
                async with client.stream('POST', URL, content=body, headers={
                        'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json',
                        'Accept-Encoding': 'identity'}) as response:
                    raw = b''
                    if response.status_code == 200:  # a refusal's body is never read
                        async for chunk in response.aiter_bytes():
                            raw += chunk
                            if len(raw) > MAX_RESPONSE:
                                break
                    return response.status_code, raw

    def send_code(self, email, code, language):
        if (type(email) is not str or len(email) > 254 or RECIPIENT.fullmatch(email) is None
                or type(code) is not str or CODE.fullmatch(code) is None or language not in SUBJECTS):
            raise MailFailure('message refused before sending')
        params = {
            'Action': 'SingleSendMail', 'AccountName': self.account_name, 'AddressType': '1', 'ReplyToAddress': 'false',
            'ToAddress': email, 'FromAlias': FROM_ALIAS, 'Subject': SUBJECTS[language],
            'TextBody': BODIES[language].format(code=code),
            'Format': 'JSON', 'Version': VERSION, 'RegionId': REGION, 'AccessKeyId': self.access_key_id,
            'SignatureMethod': 'HMAC-SHA1', 'SignatureVersion': '1.0', 'SignatureNonce': secrets.token_hex(16),
            'Timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        }
        body = ('Signature=' + percent_encode(sign(params, self.__secret)) + '&' + _canonical(params)).encode('ascii')
        try:
            status, raw = _run(self._post(body))
        except (httpx.HTTPError, TimeoutError):
            raise MailTransportFailed('DirectMail unreachable') from None
        if status != 200:
            raise MailRejected('DirectMail refused the message') from None
        try:
            answer = json.loads(raw) if len(raw) <= MAX_RESPONSE else None
        except ValueError:
            answer = None
        if (type(answer) is not dict or type(answer.get('EnvId')) is not str
                or type(answer.get('RequestId')) is not str):
            raise MailBadResponse('DirectMail answer not understood') from None
