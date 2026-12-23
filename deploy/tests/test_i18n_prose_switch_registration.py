"""Registration and hot-switch checks for 7-locale i18n (#1702) and memory prose (#2668) switches."""
import os
from unittest.mock import patch

import pytest

from cj_api import i18n_locales, lio_memory_prose
from deploy.hk import configuration, hot_switches

ALL_LOCALES = 'zh,en,fr,ja,ru,es,ko'
SWITCH_VALUES = {
    i18n_locales.SWITCH_7LANG: 'on',
    i18n_locales.SWITCH_ENABLED_LOCALES: ALL_LOCALES,
    i18n_locales.SWITCH_PIVOT_SAFETY: 'on',
    lio_memory_prose.SWITCH: 'on',
}
SWITCH_NAMES = tuple(SWITCH_VALUES)


@pytest.fixture(autouse=True)
def clean():
    hot_switches._APPLIED.clear()
    saved = {name: os.environ.pop(name, None) for name in SWITCH_NAMES}
    yield
    hot_switches._APPLIED.clear()
    for name in SWITCH_NAMES:
        os.environ.pop(name, None)
        if saved[name] is not None:
            os.environ[name] = saved[name]


def _write_switches(tmp_path, values):
    path = tmp_path / 'switches.env'
    path.write_text(''.join(f'{name}={value}\n' for name, value in values.items()))
    path.chmod(0o644)
    return path


def _load_role(tmp_path, role, extra='', environ=None):
    file_name = role
    path = tmp_path / f'{file_name}.env'
    base = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][file_name]))
    path.write_text(base + extra)
    path.chmod(0o600)
    with patch.dict(os.environ, environ or {}, clear=True):
        configuration.load_secret_environment(role, root=tmp_path)
        return {name: os.environ[name] for name in SWITCH_NAMES if name in os.environ}


def test_switches_registered_in_lio_and_hot_switches_only():
    assert set(SWITCH_NAMES) <= configuration.LIO_SWITCHES
    for role in ('api', 'worker'):
        assert set(SWITCH_NAMES) <= hot_switches.HOT[role]
    assert set(SWITCH_NAMES) <= hot_switches.KNOWN
    for name in SWITCH_NAMES:
        assert name not in configuration.COMMON_ENV_NAMES
        assert name not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER
        assert name not in hot_switches.STRUCTURAL


def test_defaults_fail_closed():
    assert i18n_locales.i18n_7lang_enabled() is False
    assert i18n_locales.enabled_locales() == ('zh', 'en')
    assert i18n_locales.pivot_safety_mode() == 'off'
    assert lio_memory_prose.prose_enabled() is False


@pytest.mark.parametrize('role', ('api', 'worker'))
def test_secret_env_loader_accepts_registered_switches_and_refuses_container_env(tmp_path, role):
    assert _load_role(tmp_path, role) == {}
    extra = ''.join(f'{name}={value}\n' for name, value in SWITCH_VALUES.items())
    assert _load_role(tmp_path, role, extra) == SWITCH_VALUES
    for name in SWITCH_NAMES:
        with pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
            _load_role(tmp_path, role, environ={name: 'on'})


@pytest.mark.parametrize('role', ('api', 'worker'))
def test_hot_switches_apply_enables_all_four_and_clearing_reverts_closed(tmp_path, role):
    path = _write_switches(tmp_path, SWITCH_VALUES)
    assert hot_switches.read(role, path) == SWITCH_VALUES
    assert hot_switches.apply(role, path) == SWITCH_VALUES
    assert i18n_locales.i18n_7lang_enabled() is True
    assert i18n_locales.enabled_locales() == ('zh', 'en', 'fr', 'ja', 'ru', 'es', 'ko')
    assert i18n_locales.pivot_safety_mode() == 'on'
    assert lio_memory_prose.prose_enabled() is True

    _write_switches(tmp_path, {})
    assert hot_switches.apply(role, path) == {}
    assert i18n_locales.i18n_7lang_enabled() is False
    assert i18n_locales.enabled_locales() == ('zh', 'en')
    assert i18n_locales.pivot_safety_mode() == 'off'
    assert lio_memory_prose.prose_enabled() is False


def test_hot_switches_summary_handles_comma_separated_locale_list():
    assert hot_switches.summary(SWITCH_VALUES) == (
        'CJ_I18N_7LANG=on '
        'CJ_I18N_ENABLED_LOCALES=<set> '
        'CJ_I18N_PIVOT_SAFETY=on '
        'CJ_LIO_MEMORY_PROSE=on'
    )
