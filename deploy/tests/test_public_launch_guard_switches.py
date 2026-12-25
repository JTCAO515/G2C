"""Registration and hot-switch validation tests for #3648 public-launch guard switches."""
import os
from unittest.mock import patch

import pytest

from cj_api.public_launch_guard import (
    ALL_RUNTIME_SWITCHES,
    SWITCH_BLOCKED_SUBJECTS_JSON,
    SWITCH_FREE_DAILY_TURNS_LIMIT,
    SWITCH_FREE_RPM_LIMIT,
    SWITCH_GUARD_ENABLED,
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN,
    SWITCH_LLM_DAILY_BUDGET_USD,
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO,
    SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS,
    SWITCH_SIGNUP_EMAIL_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_DAILY_LIMIT,
    SWITCH_SIGNUP_IP_HOURLY_LIMIT,
)
from deploy.hk import configuration, hot_switches

SHARED_VALUES = {
    SWITCH_GUARD_ENABLED: 'on',
    SWITCH_LLM_DAILY_BUDGET_USD: '20',
    SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '0.8',
    SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'off',
}
API_VALUES = {
    **SHARED_VALUES,
    SWITCH_SIGNUP_IP_HOURLY_LIMIT: '10',
    SWITCH_SIGNUP_IP_DAILY_LIMIT: '30',
    SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS: '60',
    SWITCH_SIGNUP_EMAIL_DAILY_LIMIT: '10',
    SWITCH_FREE_DAILY_TURNS_LIMIT: '30',
    SWITCH_FREE_RPM_LIMIT: '10',
    SWITCH_BLOCKED_SUBJECTS_JSON: '["banned-subject-1"]',
}


@pytest.fixture(autouse=True)
def clean():
    hot_switches._APPLIED.clear()
    saved = {name: os.environ.pop(name, None) for name in ALL_RUNTIME_SWITCHES}
    yield
    hot_switches._APPLIED.clear()
    for name in ALL_RUNTIME_SWITCHES:
        os.environ.pop(name, None)
        if saved[name] is not None:
            os.environ[name] = saved[name]


def _write_switches(tmp_path, values):
    path = tmp_path / 'switches.env'
    path.write_text(''.join(f'{name}={value}\n' for name, value in values.items()))
    path.chmod(0o644)
    return path


def _load_role(tmp_path, role, extra='', environ=None):
    path = tmp_path / f'{role}.env'
    base = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][role]))
    path.write_text(base + extra)
    path.chmod(0o600)
    with patch.dict(os.environ, environ or {}, clear=True):
        configuration.load_secret_environment(role, root=tmp_path)
        return {name: os.environ[name] for name in ALL_RUNTIME_SWITCHES if name in os.environ}


def test_switches_registered_strictly_by_role_and_never_in_common_or_lio():
    assert set(ALL_RUNTIME_SWITCHES) == set(API_VALUES)
    assert configuration.PUBLIC_LAUNCH_GUARD_API == set(API_VALUES)
    assert configuration.PUBLIC_LAUNCH_GUARD_WORKER == set(SHARED_VALUES)
    assert configuration.PUBLIC_LAUNCH_GUARD_API <= hot_switches.HOT['api']
    assert configuration.PUBLIC_LAUNCH_GUARD_WORKER <= hot_switches.HOT['worker']
    assert not ((configuration.PUBLIC_LAUNCH_GUARD_API - configuration.PUBLIC_LAUNCH_GUARD_WORKER) & hot_switches.HOT['worker'])
    for name in ALL_RUNTIME_SWITCHES:
        assert name in hot_switches.KNOWN
        assert name in hot_switches.VALUE_VALIDATORS
        assert name not in hot_switches.STRUCTURAL
        assert name not in configuration.COMMON_ENV_NAMES
        assert name not in configuration.LIO_SWITCHES


def test_secret_env_loader_accepts_role_switches_and_refuses_container_env(tmp_path):
    assert _load_role(tmp_path, 'api') == {}
    assert _load_role(tmp_path, 'worker') == {}
    api_extra = ''.join(f'{k}={v}\n' for k, v in API_VALUES.items())
    worker_extra = ''.join(f'{k}={v}\n' for k, v in SHARED_VALUES.items())
    assert _load_role(tmp_path, 'api', api_extra) == API_VALUES
    assert _load_role(tmp_path, 'worker', worker_extra) == SHARED_VALUES

    # API-only signup/quota/blocklist switches are refused in worker.env.
    with pytest.raises(ValueError, match='explicit_secret_environment_fields_required'):
        _load_role(tmp_path, 'worker', f'{SWITCH_FREE_RPM_LIMIT}=5\n')

    # None may arrive via container env (common.env).
    for name in ALL_RUNTIME_SWITCHES:
        with pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
            _load_role(tmp_path, 'api', environ={name: 'on'})


def test_hot_switches_apply_filters_by_role_and_hides_blocklist_in_summary(tmp_path):
    path = _write_switches(tmp_path, API_VALUES)
    assert hot_switches.read('api', path) == API_VALUES
    assert hot_switches.read('worker', path) == SHARED_VALUES

    applied_api = hot_switches.apply('api', path)
    assert applied_api == API_VALUES
    summary = hot_switches.summary(applied_api)
    assert 'banned-subject-1' not in summary
    assert f'{SWITCH_BLOCKED_SUBJECTS_JSON}=<set>' in summary
    assert f'{SWITCH_GUARD_ENABLED}=on' in summary
    assert f'{SWITCH_LLM_DAILY_BUDGET_USD}=20' in summary

    # Clearing switches.env removes previously applied keys.
    _write_switches(tmp_path, {})
    assert hot_switches.apply('api', path) == {}
    for name in API_VALUES:
        assert name not in os.environ


@pytest.mark.parametrize('name,bad_value', [
    (SWITCH_GUARD_ENABLED, '1'),
    (SWITCH_GUARD_ENABLED, 'true'),
    (SWITCH_LLM_COST_BREAKER_FORCE_OPEN, 'yes'),
    (SWITCH_LLM_DAILY_BUDGET_USD, '-1'),
    (SWITCH_LLM_DAILY_BUDGET_USD, '20.1234567'),
    (SWITCH_LLM_DAILY_BUDGET_USD, '100000.01'),
    (SWITCH_LLM_DAILY_BUDGET_USD, 'NaN'),
    (SWITCH_LLM_DAILY_BUDGET_WARN_RATIO, '0'),
    (SWITCH_LLM_DAILY_BUDGET_WARN_RATIO, '1.1'),
    (SWITCH_SIGNUP_IP_HOURLY_LIMIT, '1001'),
    (SWITCH_SIGNUP_IP_DAILY_LIMIT, '10001'),
    (SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS, '86401'),
    (SWITCH_SIGNUP_EMAIL_DAILY_LIMIT, '1001'),
    (SWITCH_FREE_DAILY_TURNS_LIMIT, '-5'),
    (SWITCH_FREE_RPM_LIMIT, '10001'),
    (SWITCH_BLOCKED_SUBJECTS_JSON, '{"a":1}'),
    (SWITCH_BLOCKED_SUBJECTS_JSON, '["dup","dup"]'),
    (SWITCH_BLOCKED_SUBJECTS_JSON, '["  "]'),
    (SWITCH_BLOCKED_SUBJECTS_JSON, '["bad\nctrl"]'),
])
def test_invalid_values_rejected_by_hot_switches_without_echoing_value(tmp_path, name, bad_value):
    path = _write_switches(tmp_path, {name: bad_value})
    role = 'worker' if name in hot_switches.HOT['worker'] else 'api'
    with pytest.raises(ValueError) as exc:
        hot_switches.read(role, path)
    assert str(exc.value) == f'invalid_hot_switch_value:{name}'
    if bad_value not in name:
        assert bad_value not in str(exc.value)


def test_hot_switches_accepts_edge_valid_values(tmp_path):
    valid = {
        SWITCH_GUARD_ENABLED: 'off',
        SWITCH_LLM_DAILY_BUDGET_USD: '0.000001',
        SWITCH_LLM_DAILY_BUDGET_WARN_RATIO: '1',
        SWITCH_LLM_COST_BREAKER_FORCE_OPEN: 'on',
        SWITCH_SIGNUP_IP_HOURLY_LIMIT: '0',
        SWITCH_SIGNUP_IP_DAILY_LIMIT: '10000',
        SWITCH_SIGNUP_EMAIL_COOLDOWN_SECONDS: '86400',
        SWITCH_SIGNUP_EMAIL_DAILY_LIMIT: '1000',
        SWITCH_FREE_DAILY_TURNS_LIMIT: '100000',
        SWITCH_FREE_RPM_LIMIT: '0',
        SWITCH_BLOCKED_SUBJECTS_JSON: '[]',
    }
    path = _write_switches(tmp_path, valid)
    assert hot_switches.read('api', path) == valid
