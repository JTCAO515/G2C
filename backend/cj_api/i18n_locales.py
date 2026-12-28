"""Single source of truth for the 8-locale i18n rollout and its switches.

Target locales (I18N-01..05, B110-7): zh (zh-Hans), en, fr (fr-FR), ja (ja-JP), ru (ru-RU), es, ko (ko-KR), de (de-DE).
No zh-Hant UI locale and no ar RTL locale are supported here. Unknown or disabled locales always
fall back safely to 'en'. Show-card primary faces remain locked to 'zh'.
"""
import logging
import os
import re

SUPPORTED_LOCALES = ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko', 'de')
DEFAULT_LOCALES = ('zh', 'en')
FALLBACK_LOCALE = 'en'
SHOW_CARD_LOCALE = 'zh'

BCP47_TAGS = {
    'zh': 'zh-Hans',
    'en': 'en',
    'fr': 'fr-FR',
    'ja': 'ja-JP',
    'ru': 'ru-RU',
    'es': 'es',
    'ko': 'ko-KR',
    'de': 'de-DE',
}
LANGUAGE_NAMES = {
    'zh': 'Simplified Chinese',
    'en': 'English',
    'fr': 'French',
    'ja': 'Japanese',
    'ru': 'Russian',
    'es': 'Spanish',
    'ko': 'Korean',
    'de': 'German',
}

SWITCH_7LANG = 'CJ_I18N_7LANG'
SWITCH_ENABLED_LOCALES = 'CJ_I18N_ENABLED_LOCALES'
SWITCH_PIVOT_SAFETY = 'CJ_I18N_PIVOT_SAFETY'

MODES = ('off', 'on')
PIVOT_SAFETY_MODES = ('off', 'observe', 'on')

_ZH_SIMPLIFIED_SUBTAGS = frozenset(('hans', 'cn', 'sg'))
_LOCALE_TAG = re.compile(r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$')
_audit = logging.getLogger('cj_usage.audit')


def i18n_7lang_enabled() -> bool:
    """Master switch CJ_I18N_7LANG ('off'|'on', default 'off'; invalid fails closed to False)."""
    value = os.environ.get(SWITCH_7LANG, 'off')
    if value not in MODES:
        _audit.warning('I18N_7LANG_SWITCH_INVALID value_length=%d mode=off', len(value))
        return False
    return value == 'on'


def enabled_locales() -> tuple[str, ...]:
    """Active canonical locales in SUPPORTED_LOCALES order.

    Always returns DEFAULT_LOCALES ('zh', 'en') when CJ_I18N_7LANG is off or invalid, or when
    CJ_I18N_ENABLED_LOCALES is unset or invalid (fail-closed with an audit warning). Default
    locales ('zh', 'en') stay active even if omitted from a valid subset string.
    """
    if not i18n_7lang_enabled():
        return DEFAULT_LOCALES
    raw = os.environ.get(SWITCH_ENABLED_LOCALES)
    if raw is None:
        return DEFAULT_LOCALES
    stripped = raw.strip()
    if not stripped:
        _audit.warning('I18N_ENABLED_LOCALES_INVALID value_length=%d mode=default', len(raw))
        return DEFAULT_LOCALES
    tokens = [part.strip() for part in stripped.split(',')]
    if any(not token or token not in SUPPORTED_LOCALES for token in tokens):
        _audit.warning('I18N_ENABLED_LOCALES_INVALID value_length=%d count=%d mode=default',
                       len(raw), len(tokens))
        return DEFAULT_LOCALES
    selected = set(tokens) | set(DEFAULT_LOCALES)
    return tuple(locale for locale in SUPPORTED_LOCALES if locale in selected)


def pivot_safety_mode() -> str:
    """Switch CJ_I18N_PIVOT_SAFETY ('off'|'observe'|'on', default 'off'; invalid fails closed to 'off')."""
    value = os.environ.get(SWITCH_PIVOT_SAFETY, 'off')
    if value not in PIVOT_SAFETY_MODES:
        _audit.warning('I18N_PIVOT_SAFETY_SWITCH_INVALID value_length=%d mode=off', len(value))
        return 'off'
    return value


def _candidate_locale(value) -> str | None:
    if type(value) is not str:
        return None
    normalized = value.strip().replace('_', '-').lower()
    if not _LOCALE_TAG.fullmatch(normalized):
        return None
    subtags = normalized.split('-')
    primary = subtags[0]
    if primary == 'zh':
        if len(subtags) == 1 or subtags[1] in _ZH_SIMPLIFIED_SUBTAGS:
            return 'zh'
        return None
    return primary if primary in SUPPORTED_LOCALES else None


def normalize_locale(value, *, enabled=None) -> str:
    """Map an arbitrary locale tag to an enabled canonical short code, else FALLBACK_LOCALE ('en')."""
    candidate = _candidate_locale(value)
    if candidate is None:
        return FALLBACK_LOCALE
    if enabled is None:
        allowed = set(enabled_locales())
    else:
        allowed = {item for item in enabled if item in SUPPORTED_LOCALES}
    return candidate if candidate in allowed else FALLBACK_LOCALE
