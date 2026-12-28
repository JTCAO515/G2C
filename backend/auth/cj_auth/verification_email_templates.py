"""Provider-agnostic 7-language verification email templates (#1883, #3649, ACCOUNT-SIGNIN@1.1).

Pure data and rendering only (stdlib-only, zero network/transport imports) so both Aliyun DirectMail (Plan A)
and future providers such as Resend (Plan B) share the exact same verified copy, HTML/Text structure, and
iOS AutoFill 0-digit invariants.
"""
from dataclasses import dataclass
import html
import re

# The app brand stays "Go2China" (JT, 2026-12-08). On Apple devices the "2" in it was offered as the one-time code
# when it came first (Codex real-device check, 2026-12-07), so subjects, HTML <title>, and the top brand hint use the
# digit-free display name "Go To China", while the 6-digit code strictly precedes "Go2China", "10" (expiry minutes),
# "go2china.space", and SUPPORT_EMAIL in both plain-text and visible HTML bodies.
BRAND_DISPLAY_NAME = 'Go To China'
BRAND_NAME = 'Go2China'
FROM_ALIAS = 'Go2China'
SUPPORT_EMAIL = 'admin@go2china.space'
# Aliyun DirectMail InvalidReplyAddressAlias.Malformed caps ReplyAddressAlias at 15 chars; 'Go To China' is 11 chars,
# ASCII-only, and digit-free.
REPLY_TO_ALIAS = BRAND_DISPLAY_NAME
LEGAL_ENTITY_FOOTER = 'Guangzhou Chuangjing Technology Co., Ltd. · go2china.space'
SUPPORTED_LANGUAGES = ('en', 'zh', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
FALLBACK_LANGUAGE = 'en'
CODE = re.compile(r'[0-9]{6}')
_ZH_SIMPLIFIED_SUBTAGS = frozenset(('hans', 'cn', 'sg'))
_SAFE_LANGUAGE_INPUT = re.compile(r'^[A-Za-z0-9_-]{1,35}$')
_LOCALE_TAG = re.compile(r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$')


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


@dataclass(frozen=True)
class RenderedVerificationEmail:
    """Immutable, provider-agnostic verification email ready for any mail transport."""
    subject: str
    text_body: str
    html_body: str
    support_email: str
    reply_to_alias: str


# One message per language for every email code. ACCOUNT-SIGNIN@1.1: the same email challenge serves code sign-in and
# password-setup (register, reset), and the worker never knows which, so neither the subject nor the body narrows it
# to sign-in only and the wording names all of them. Link codes (a new Apple/Google sign-in for an account that holds
# this email) use the same template.
TEMPLATES = {
    'en': EmailTemplate(
        bcp47='en',
        subject='Go To China — Your verification code',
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
        subject='Go To China 验证码',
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
        subject='Go To China — Votre code de vérification',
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
        subject='Go To China 認証コードのお知らせ',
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
        subject='Go To China — Ваш код подтверждения',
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
        subject='Go To China — Tu código de verificación',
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
        subject='Go To China 인증 코드 안내',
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
    'de': EmailTemplate(
        bcp47='de-DE',
        subject='Go To China — Ihr Bestätigungscode',
        heading='Bestätigungscode',
        code_prefix='Bestätigungscode: ',
        validity_badge='Gültig für 10 Minuten · Einmalige Nutzung',
        validity_line='Gültig für 10 Minuten. Kann nur einmal verwendet werden.',
        instruction=(
            'Geben Sie diesen Code in der Go2China-App ein, um fortzufahren: um sich anzumelden, '
            'ein Konto zu erstellen, Ihr Passwort zurückzusetzen oder eine neue Anmeldemethode zu bestätigen.'
        ),
        safety_note=(
            'Sie haben diesen Code nicht angefordert? Dann können Sie diese E-Mail ignorieren. '
            'Geben Sie den Code niemals an andere weiter.'
        ),
        support_label='Support: ',
    ),
}
SUBJECTS = {lang: tpl.subject for lang, tpl in TEMPLATES.items()}
BODIES = {
    lang: (
        f'{BRAND_DISPLAY_NAME}\n\n'
        f'{tpl.code_prefix}{{code}}\n'
        f'{tpl.validity_line}\n\n'
        f'{tpl.instruction}\n\n'
        f'{tpl.safety_note}\n\n'
        f'{BRAND_NAME} · {tpl.support_label}{SUPPORT_EMAIL}\n'
        f'{LEGAL_ENTITY_FOOTER}\n'
    )
    for lang, tpl in TEMPLATES.items()
}


def _validate_code(code):
    if type(code) is not str or CODE.fullmatch(code) is None:
        raise ValueError('six-digit code required')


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
    _validate_code(code)
    return BODIES[normalize_language(language)].format(code=code)


def render_html_body(code, language):
    """Render the compact inline-CSS, zero-external-image, zero-link Go2China HTML email.

    Palette mirrors Go2China LioTheme: paper #FAF6EF, surface #FFFFFF, hairline #E4DACB, ink #1F1A15,
    inkSecondary #564E47, vermilion #C0352B. iOS AutoFill invariant: no digit appears in <title> or visible
    text before `code`, and `code` strictly precedes "Go2China", "10", "go2china.space", and
    `admin@go2china.space`.
    """
    _validate_code(code)
    tpl = TEMPLATES[normalize_language(language)]

    def esc(text):
        return html.escape(text, quote=False)

    return (
        '<!DOCTYPE html>\n'
        f'<html lang="{tpl.bcp47}">\n'
        '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(tpl.subject)}</title></head>\n'
        '<body style="margin:0;padding:24px 12px;background:#FAF6EF;color:#1F1A15;'
        'font-family:system-ui,-apple-system,Segoe UI,Arial,sans-serif;">\n'
        '<div style="max-width:460px;margin:0 auto;background:#FFFFFF;border:1px solid #E4DACB;'
        'border-top:4px solid #C0352B;border-radius:12px;overflow:hidden;">\n'
        '<div style="padding:24px;">\n'
        '<p style="margin:0 0 4px;font-size:12px;font-weight:600;letter-spacing:.08em;'
        f'color:#C0352B;text-align:center;">{esc(BRAND_DISPLAY_NAME)}</p>\n'
        f'<p style="margin:0 0 16px;font-size:15px;font-weight:600;color:#564E47;text-align:center;">'
        f'{esc(tpl.heading)}</p>\n'
        '<div style="background:#FAF6EF;border:1px solid #E4DACB;border-radius:10px;padding:16px 12px;'
        'text-align:center;font-family:ui-monospace,Menlo,Consolas,monospace;'
        f'font-size:34px;font-weight:700;letter-spacing:.22em;text-indent:.22em;">{code}</div>\n'
        f'<p style="margin:14px 0 16px;font-size:13px;font-weight:600;color:#9E2A22;text-align:center;">'
        f'{esc(tpl.validity_badge)}</p>\n'
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;">{esc(tpl.instruction)}</p>\n'
        '<p style="margin:0;padding-top:12px;border-top:1px solid #E4DACB;'
        f'font-size:13px;line-height:1.5;color:#564E47;">{esc(tpl.safety_note)}</p>\n'
        '</div>\n'
        '<div style="background:#FAF6EF;border-top:1px solid #E4DACB;padding:12px 24px;'
        'font-size:12px;line-height:1.6;color:#564E47;text-align:center;">\n'
        f'<p style="margin:0;">{esc(BRAND_NAME)} · {esc(tpl.support_label)}'
        f'<strong style="color:#1F1A15;">{esc(SUPPORT_EMAIL)}</strong></p>\n'
        f'<p style="margin:4px 0 0;">{esc(LEGAL_ENTITY_FOOTER)}</p>\n'
        '</div>\n'
        '</div>\n'
        '</body>\n'
        '</html>\n'
    )


def build_verification_email(code, language):
    """Render a complete, provider-agnostic verification email for `language` (unknown falls back to 'en')."""
    _validate_code(code)
    resolved = normalize_language(language)
    return RenderedVerificationEmail(
        subject=SUBJECTS[resolved],
        text_body=BODIES[resolved].format(code=code),
        html_body=render_html_body(code, resolved),
        support_email=SUPPORT_EMAIL,
        reply_to_alias=REPLY_TO_ALIAS,
    )
