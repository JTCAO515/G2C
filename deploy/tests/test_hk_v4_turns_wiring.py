"""P0-FIX-3 HK production assembly tests (Refs #35, #3653):
Verifies that `deploy/hk/configuration.py` safely gates `PgV4TurnStore` + `V4ExecutionBridge`
behind `CJ_V4_TURNS_ENABLED` (`off` by default so existing HK environments boot cleanly with
zero extra secrets/config, `on` mounts `PgV4TurnStore` + `V4ExecutionBridge(region='hk')`
with a deterministic 32-byte domain-separated HMAC key derived from `CJ_BETA_HISTORY_B64`).
"""
from contextlib import nullcontext
import hashlib
import hmac
import os
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
import pytest

from cj_api.lio_v4.execution_bridge import V4ExecutionBridge
from deploy.hk import configuration


@pytest.mark.parametrize('value,expected', [(None, False), ('off', False), ('on', True)])
def test_v4_turns_enabled_values(value, expected):
    env = {} if value is None else {'CJ_V4_TURNS_ENABLED': value}
    assert configuration.v4_turns_enabled(env) is expected


@pytest.mark.parametrize('bad', ['', '1', '0', 'true', 'ON'])
def test_v4_turns_enabled_rejects_invalid_values(bad):
    with pytest.raises(ValueError, match='explicit_v4_turns_enabled_off_or_on_required'):
        configuration.v4_turns_enabled({'CJ_V4_TURNS_ENABLED': bad})


def test_p0_fix_3_switches_registered_in_lio_switches_and_secret_loader(tmp_path):
    assert 'CJ_V4_TURNS_ENABLED' in configuration.LIO_SWITCHES
    assert 'CJ_LIO_ANSWER_BLOCK_V2' in configuration.LIO_SWITCHES

    for role, filename, extras in (
        ('api', 'api.env', 'CJ_V4_TURNS_ENABLED=on\n'),
        ('worker', 'worker.env', 'CJ_LIO_ANSWER_BLOCK_V2=1\n'),
    ):
        path = tmp_path / filename
        base = ''.join(f'{name}=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][role]))
        path.write_text(base + extras, encoding='utf-8')
        path.chmod(0o600)
        with patch.dict(os.environ, {}, clear=True):
            configuration.load_secret_environment(role, root=tmp_path)
            if role == 'api':
                assert os.environ['CJ_V4_TURNS_ENABLED'] == 'on'
            else:
                assert os.environ['CJ_LIO_ANSWER_BLOCK_V2'] == '1'


@pytest.mark.parametrize('switch_value', [None, 'off', 'on'])
def test_hk_runtime_app_wires_v4_turns_under_controlled_switch(tmp_path, monkeypatch, switch_value):
    connection = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: None))
    database = SimpleNamespace(
        connect=lambda scope: nullcontext(connection),
        travel_profile=lambda scope: True,
        _open_runtime_connection=lambda: None,
    )
    runtime = configuration.Runtime(
        tmp_path,
        object(),
        tmp_path / 'unused-context',
        [],
        typed_memory=None,
        subjects=frozenset(),
        typed_message_subjects=frozenset(),
        demo_subjects=frozenset(),
    )
    monkeypatch.setattr(runtime, 'database', lambda: database)
    history_secret = b'h' * 32
    monkeypatch.setattr(
        configuration,
        'decoded',
        lambda name, *, length: history_secret if name == 'CJ_BETA_HISTORY_B64' else b'c' * length,
    )
    monkeypatch.delenv('CJ_V4_TURNS_ENABLED', raising=False)
    if switch_value is not None:
        monkeypatch.setenv('CJ_V4_TURNS_ENABLED', switch_value)

    supplied = {}

    def fake_create_local_app(**kwargs):
        supplied.update(kwargs)
        return FastAPI()

    monkeypatch.setattr(configuration, 'create_local_app', fake_create_local_app)
    runtime.app()

    if switch_value == 'on':
        expected_mac_key = hmac.new(history_secret, b'g2c:v4-turns-request-mac:v1', hashlib.sha256).digest()
        assert supplied['v4_turns_mac_key'] == expected_mac_key
        assert isinstance(supplied['v4_turns_execution_bridge'], V4ExecutionBridge)
        assert supplied['v4_turns_execution_bridge']._region == 'hk'
        assert callable(supplied['v4_turns_plan_request_factory'])
        assert supplied['v4_turns_require_restore_pin'] is True
    else:
        assert supplied['v4_turns_mac_key'] is None
        assert supplied['v4_turns_execution_bridge'] is None
        assert supplied['v4_turns_plan_request_factory'] is None
        assert supplied['v4_turns_require_restore_pin'] is True
