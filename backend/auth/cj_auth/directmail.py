"""Aliyun DirectMail (邮件推送, Singapore) mailer for formal sign-in email codes (#1883, ACCOUNT-SIGNIN@1.1).

One SingleSendMail call per code: HTTPS POST, form-encoded, to the Singapore public endpoint, RPC signature
HMAC-SHA1 version 1.0. Sources, read 2026-12-08:
  https://www.alibabacloud.com/help/en/direct-mail/api-dm-2015-11-23-singlesendmail (parameters)
  https://help.aliyun.com/en/direct-mail/api-endpoints (ap-southeast-1: dm.ap-southeast-1.aliyuncs.com, 2015-11-23)
  https://www.alibabacloud.com/help/en/direct-mail/signature (signing; `sign` reproduces its sample)
Only the recipient address, a fixed digit-free subject and fixed dual-channel HtmlBody + TextBody templates with the
six-digit code leave the worker: 100% inline CSS, zero external images, zero links, zero JS, ClickTrace='0', no tag.
Nothing is retried and no redirect is followed; failures emit a structured redacted warning (HTTP status, sanitized
Aliyun Code / RequestId, error type — never email, code, AccessKeyId, AccessKeySecret, signature or Message) and
raise a fixed-message MailFailure subclass.
"""
import asyncio
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import html
import json
import logging
import re
import secrets

import httpx

HOST = 'dm.ap-southeast-1.aliyuncs.com'
URL = 'https://' + HOST + '/'
REGION = 'ap-southeast-1'
VERSION = '2015-11-23'
# The brand stays "Go2China" (JT, 2026-12-08). On Apple devices the "2" in it was offered as the one-time code when it
# came first (Codex real-device check, 2026-12-07), so the subject holds no digit and the six digits open both the
# plain-text body and the visible HTML body, strictly ahead of "Go2China" and any other digit.
FROM_ALIAS = 'Go2China'
SUPPORT_EMAIL = 'admin@go2china.space'
SUPPORTED_LANGUAGES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko')
FALLBACK_LANGUAGE = 'en'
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
_ZH_SIMPLIFIED_SUBTAGS = frozenset(('hans', 'cn', 'sg'))
_SAFE_LANGUAGE_INPUT = re.compile(r'^[A-Za-z0-9_-]{1,35}$')
_LOCALE_TAG = re.compile(r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$')
_SAFE_ALIYUN_CODE = re.compile(r'^[A-Za-z][A-Za-z0-9._-]{0,63}$')
_SAFE_REQUEST_ID = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
_SAFE_CAUSE_TYPE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$')
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailTemplate:
    bcp47: str
    subject: str
    heading: str
    code_prefix: str
    validity_badge: str
    validity_line: str
    instruction: str
    safety_note: str
    support_label: str


# One message per language for every email code. ACCOUNT-SIGNIN@1.1: the same email challenge serves code sign-in and
# password-setup (register, reset), and the worker never knows which, so the wording names all of them. Link codes
# (a new Apple/Google sign-in for an account that holds this email) use the same template.
TEMPLATES = {
    'en': EmailTemplate(
        bcp47='en',
        subject='Your verification code',
        heading='Verification code',
        code_prefix='Verification code: ',
        validity_badge='Valid for 10 minutes · Single use',
        validity_line='Valid for 10 minutes. It can be used once.',
        instruction=(
            'Enter this code in the Go2China app to continue: to sign in, create your account, '
            'reset your password, or confirm a new sign-in method.'
        ),
        safety_note='Did not ask for this code? You can safely ignore this email. Never share the code with anyone.',
        support_label='Support: ',
    ),
    'zh': EmailTemplate(
        bcp47='zh-Hans',
        subject='你的验证码',
        heading='验证码',
        code_prefix='验证码：',
        validity_badge='有效期 10 分钟 · 仅可使用一次',
        validity_line='10 分钟内有效，只能使用一次。',
        instruction='请在 Go2China App 中输入此验证码继续：登录、创建账号、重设密码或确认新的登录方式。',
        safety_note='如果不是你本人操作，可忽略此邮件，请勿将验证码告诉任何人。',
        support_label='官方支持：',
    ),
    'fr': EmailTemplate(
        bcp47='fr-FR',
        subject='Votre code de vérification',
        heading='Code de vérification',
        code_prefix='Code de vérification : ',
        validity_badge='Valable 10 minutes · Usage unique',
        validity_line='Valable 10 minutes. Utilisable une seule fois.',
        instruction=(
            "Saisissez ce code dans l'application Go2China pour continuer : vous connecter, créer votre compte, "
            'réinitialiser votre mot de passe ou confirmer une nouvelle méthode de connexion.'
        ),
        safety_note=(
            "Vous n'êtes pas à l'origine de cette demande ? Vous pouvez ignorer cet e-mail. "
            'Ne partagez jamais ce code avec qui que ce soit.'
        ),
        support_label='Assistance : ',
    ),
    'ja': EmailTemplate(
        bcp47='ja-JP',
        subject='認証コードのお知らせ',
        heading='認証コード',
        code_prefix='認証コード：',
        validity_badge='有効期限 10分間 · 1回限り',
        validity_line='10分間有効で、1回のみ使用できます。',
        instruction=(
            'Go2China アプリでこのコードを入力して手続きを進めてください'
            '（ログイン、アカウント作成、パスワードの再設定、新しいログイン方法の確認）。'
        ),
        safety_note='このメールに心当たりがない場合は、このまま破棄してください。認証コードは決して他人に教えないでください。',
        support_label='サポート：',
    ),
    'ru': EmailTemplate(
        bcp47='ru-RU',
        subject='Ваш код подтверждения',
        heading='Код подтверждения',
        code_prefix='Код подтверждения: ',
        validity_badge='Действует 10 минут · Одноразовый',
        validity_line='Действует 10 минут. Код можно использовать только один раз.',
        instruction=(
            'Введите этот код в приложении Go2China, чтобы продолжить: войти в аккаунт, создать его, '
            'сбросить пароль или подтвердить новый способ входа.'
        ),
        safety_note='Если вы не запрашивали этот код, просто проигнорируйте письмо. Никому не сообщайте этот код.',
        support_label='Поддержка: ',
    ),
    'es': EmailTemplate(
        bcp47='es',
        subject='Tu código de verificación',
        heading='Código de verificación',
        code_prefix='Código de verificación: ',
        validity_badge='Válido durante 10 minutos · Un solo uso',
        validity_line='Válido durante 10 minutos. Solo se puede usar una vez.',
        instruction=(
            'Introduce este código en la app Go2China para continuar: iniciar sesión, crear tu cuenta, '
            'restablecer tu contraseña o confirmar un nuevo método de acceso.'
        ),
        safety_note=(
            '¿No solicitaste este código? Puedes ignorar este correo. '
            'No compartas nunca este código con nadie.'
        ),
        support_label='Soporte: ',
    ),
    'ko': EmailTemplate(
        bcp47='ko-KR',
        subject='인증 코드 안내',
        heading='인증 코드',
        code_prefix='인증 코드: ',
        validity_badge='유효 시간 10분 · 1회 사용',
        validity_line='10분간 유효하며 1회만 사용할 수 있습니다.',
        instruction=(
            'Go2China 앱에서 이 코드를 입력해 계속 진행하세요. '
            '로그인, 계정 생성, 비밀번호 재설정 또는 새 로그인 방법 확인에 사용됩니다.'
        ),
        safety_note='본인이 요청하지 않은 경우 이 이메일을 무시하셔도 됩니다. 인증 코드는 누구와도 공유하지 마세요.',
        support_label='고객 지원: ',
    ),
}
SUBJECTS = {lang: tpl.subject for lang, tpl in TEMPLATES.items()}
BODIES = {
    lang: (
        f'{tpl.code_prefix}{{code}}\n'
        f'{tpl.validity_line}\n\n'
        f'{tpl.instruction}\n\n'
        f'{tpl.safety_note}\n\n'
        f'Go2China · {tpl.support_label}{SUPPORT_EMAIL}\n'
    )
    for lang, tpl in TEMPLATES.items()
}
_ENCODE_SAFE = frozenset(b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~')


def normalize_language(value):
    """Map a valid language string to SUPPORTED_LANGUAGES, falling back safely to 'en' for unknown languages.

    Raises ValueError for non-string, empty, whitespace/control-char, oversized, or non-ASCII values.
    """
    if type(value) is not str or _SAFE_LANGUAGE_INPUT.fullmatch(value) is None:
        raise ValueError('language required')
    cleaned = value.replace('_', '-').lower()
    if _LOCALE_TAG.fullmatch(cleaned) is None:
        return FALLBACK_LANGUAGE
    subtags = cleaned.split('-')
    primary = subtags[0]
    if primary == 'zh':
        if len(subtags) == 1 or subtags[1] in _ZH_SIMPLIFIED_SUBTAGS:
            return 'zh'
        return FALLBACK_LANGUAGE
    return primary if primary in SUPPORTED_LANGUAGES else FALLBACK_LANGUAGE


def render_text_body(code, language):
    """Render the plain-text verification email for `language` (unknown language falls back to 'en')."""
    if type(code) is not str or CODE.fullmatch(code) is None:
        raise ValueError('six-digit code required')
    return BODIES[normalize_language(language)].format(code=code)


def render_html_body(code, language):
    """Render the inline-CSS, zero-external-image, zero-link Go2China HTML email.

    Palette mirrors Go2China LioTheme: paper #FAF6EF, surface #FFFFFF, hairline #E4DACB, ink #1F1A15,
    inkSecondary #564E47, vermilion #C0352B. iOS AutoFill invariant: no digit appears in <title> or visible
    text before `code`, and `code` strictly precedes "Go2China" and `admin@go2china.space`.
    """
    if type(code) is not str or CODE.fullmatch(code) is None:
        raise ValueError('six-digit code required')
    tpl = TEMPLATES[normalize_language(language)]

    def esc(text):
        return html.escape(text, quote=False)

    return (
        '<!DOCTYPE html>\n'
        f'<html lang="{tpl.bcp47}">\n'
        '<head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(tpl.subject)}</title>'
        '</head>\n'
        '<body style="margin:0;padding:0;background-color:#FAF6EF;'
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,"
        "'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Hiragino Sans','Apple SD Gothic Neo',sans-serif;"
        'color:#1F1A15;-webkit-font-smoothing:antialiased;">\n'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;border-collapse:collapse;background-color:#FAF6EF;">\n'
        '<tr><td align="center" style="padding:36px 16px;">\n'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="max-width:480px;width:100%;border-collapse:separate;border-spacing:0;'
        'background-color:#FFFFFF;border:1px solid #E4DACB;border-radius:20px;'
        'box-shadow:0 8px 28px rgba(31,26,21,0.06);overflow:hidden;">\n'
        '<tr><td style="border-top:4px solid #C0352B;padding:32px 28px 28px 28px;">\n'
        '<p style="margin:0 0 18px 0;font-size:15px;line-height:22px;font-weight:600;'
        f'color:#564E47;text-align:center;letter-spacing:0.02em;">{esc(tpl.heading)}</p>\n'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;border-collapse:separate;border-spacing:0;background-color:#FAF6EF;'
        'border:1px solid #E4DACB;border-radius:14px;">\n'
        '<tr><td align="center" style="padding:22px 16px;">'
        "<span style=\"display:inline-block;font-family:'SF Mono',SFMono-Regular,Menlo,Monaco,Consolas,"
        "'Liberation Mono','Courier New',monospace;font-size:36px;line-height:42px;font-weight:700;"
        f'letter-spacing:0.24em;padding-left:0.24em;color:#1F1A15;">{code}</span>'
        '</td></tr>\n'
        '</table>\n'
        '<p style="margin:18px 0 24px 0;text-align:center;">'
        '<span style="display:inline-block;background-color:#F8EAE8;color:#9E2A22;'
        'border:1px solid #EED4D0;border-radius:999px;padding:6px 14px;font-size:13px;'
        f'line-height:18px;font-weight:600;">{esc(tpl.validity_badge)}</span>'
        '</p>\n'
        '<p style="margin:0 0 20px 0;font-size:15px;line-height:24px;color:#1F1A15;text-align:left;">'
        f'{esc(tpl.instruction)}'
        '</p>\n'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="width:100%;border-collapse:collapse;margin:0 0 18px 0;">\n'
        '<tr><td style="border-top:1px solid #E4DACB;height:1px;line-height:1px;font-size:0;"></td></tr>\n'
        '</table>\n'
        '<p style="margin:0;font-size:13px;line-height:20px;color:#564E47;text-align:left;">'
        f'{esc(tpl.safety_note)}'
        '</p>\n'
        '</td></tr>\n'
        '<tr><td align="center" style="background-color:#FAF6EF;border-top:1px solid #E4DACB;padding:16px 28px;">\n'
        '<p style="margin:0;font-size:12px;line-height:19px;color:#564E47;text-align:center;">'
        f'Go2China · {esc(tpl.support_label)}'
        f'<span style="color:#1F1A15;font-weight:600;">{SUPPORT_EMAIL}</span>'
        '</p>\n'
        '</td></tr>\n'
        '</table>\n'
        '</td></tr>\n'
        '</table>\n'
        '</body>\n'
        '</html>\n'
    )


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
            resolved_language = normalize_language(language)
        except ValueError:
            resolved_language = None
        if (type(email) is not str or len(email) > 254 or RECIPIENT.fullmatch(email) is None
                or type(code) is not str or CODE.fullmatch(code) is None or resolved_language is None):
            self._emit_failure('MailFailure')
            raise MailFailure('message refused before sending')
        params = {
            'Action': 'SingleSendMail', 'AccountName': self.account_name, 'AddressType': '1', 'ReplyToAddress': 'false',
            'ClickTrace': '0',
            'ToAddress': email, 'FromAlias': FROM_ALIAS, 'Subject': SUBJECTS[resolved_language],
            'HtmlBody': render_html_body(code, resolved_language),
            'TextBody': render_text_body(code, resolved_language),
            'Format': 'JSON', 'Version': VERSION, 'RegionId': REGION, 'AccessKeyId': self.access_key_id,
            'SignatureMethod': 'HMAC-SHA1', 'SignatureVersion': '1.0', 'SignatureNonce': secrets.token_hex(16),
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
