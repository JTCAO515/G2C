"""Wave 4 Hong Kong host wiring regression tests for Call Lio & Voice Wallet (Refs #3651, #3653; RT-02, RT-06, RT-33).

Covers all 3 HK host-wiring requirements strictly fail-closed:
  1. Injection of real ``PostgresVoiceWalletService`` and ``PostgresVoiceDailySecondsStore``
     (plus PG17 Trip Pass / Coupon stores) through ``Runtime.app()`` -> ``create_local_app()``
     -> ``create_composed_app()`` -> ``create_app()`` using the scoped ``cj_m1_runtime``
     ``database.connect`` pool, passing RT-33 multi-worker (``CJ_API_PROCESSES=2``) guards
     across ``/v1/voice/call-lio/ticket``, ``/api-ws/v1/live``, ``/v1/voice/wallet/*``, and
     ``/v1/commerce/*`` with zero DryRun fallback.
  2. ``deploy/hk/configuration.py:load_secret_environment('api')`` allowlisting of optional
     ``CJ_DASHSCOPE_CN_API_KEY`` / ``CJ_DASHSCOPE_API_KEY`` and ``CJ_CALL_LIO_TICKET_SECRET_B64``
     while strictly forbidding secrets in ``common.env`` and ``worker.env``, plus fail-closed
     validation requiring >=32-byte Base64 ``CJ_CALL_LIO_TICKET_SECRET_B64`` when
     ``CJ_CALL_LIO_ENABLED=on`` and ``CJ_API_PROCESSES > 1``.
  3. ``deploy/hk/hot_switches.py`` (and ``hot_switch_agent.py``) registration and strict value
     validation for ``CJ_CALL_LIO_ENABLED``, ``CJ_VOICE_WALLET_ENABLED``,
     ``CJ_VOICE_DAILY_BUDGET_USD`` (0-500), and ``CJ_CALL_LIO_REALTIME_MODEL`` (3 allowlisted
     realtime models), verified under both ``hot_switches.check('api')`` and
     ``hot_switches.check('worker')`` with invalid values preserving prior live switches.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
import jwt
import pytest

from cj_api.call_lio_config import CALL_LIO_REALTIME_MODEL_REGISTRY
from cj_api.call_lio_gateway import CallLioGateway
from cj_api.call_lio_routes import CallLioRuntimeService
from cj_api.commerce.api import CommerceServices
from cj_api.commerce.coupons import PostgresMemberCouponEngine
from cj_api.commerce.trip_pass import PostgresTripPassStore
from cj_api.local_app import AUDIENCE, ISSUER, KEY_ID, LocalDatabase, scope_for
from cj_api.voice_lens_budget import PostgresVoiceDailySecondsStore
from cj_api.voice_wallet import PostgresVoiceWalletService, VoiceWalletHttpServices
from deploy.hk import configuration, hot_switch_agent, hot_switches

ALL_CALL_LIO_SWITCHES = (
    'CJ_CALL_LIO_ENABLED',
    'CJ_VOICE_WALLET_ENABLED',
    'CJ_VOICE_DAILY_BUDGET_USD',
    'CJ_CALL_LIO_REALTIME_MODEL',
)
ALL_CALL_LIO_SECRETS = (
    'CJ_DASHSCOPE_CN_API_KEY',
    'CJ_DASHSCOPE_API_KEY',
    'CJ_CALL_LIO_TICKET_SECRET_B64',
)
VALID_TICKET_SECRET_B64 = base64.b64encode(b'S' * 32).decode('ascii')


@pytest.fixture(autouse=True)
def _clean_call_lio_env(monkeypatch):
    hot_switches._APPLIED.clear()
    for name in (
        *ALL_CALL_LIO_SWITCHES,
        *ALL_CALL_LIO_SECRETS,
        'CJ_API_PROCESSES',
        'CJ_DASHSCOPE_REGION',
        'CJ_COMMERCE_ENABLED',
        'CJ_COMMERCE_TRIP_PASS_ENABLED',
    ):
        monkeypatch.delenv(name, raising=False)
    yield
    hot_switches._APPLIED.clear()


def _write_switches(tmp_path: Path, lines: list[str], mode: int = 0o644) -> Path:
    path = tmp_path / 'switches.env'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    path.chmod(mode)
    return path


def _load_secret_role(tmp_path: Path, role: str, extra: str = '', environ: dict[str, str] | None = None):
    path = tmp_path / f'{role}.env'
    base = ''.join(f'{name}=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][role]))
    path.write_text(base + extra, encoding='utf-8')
    path.chmod(0o600)
    with patch.dict(os.environ, environ or {}, clear=True):
        configuration.load_secret_environment(role, root=tmp_path)
        return dict(os.environ)


# ---------------------------------------------------------------------------
# 1. Hot-switch registration, dual-role check, and invalid-value preservation
# ---------------------------------------------------------------------------

def test_call_lio_hot_switches_registered_fail_closed_and_aligned_with_model_registry():
    assert configuration.CALL_LIO_SWITCHES == set(ALL_CALL_LIO_SWITCHES)
    assert configuration.CALL_LIO_API_SECRETS == set(ALL_CALL_LIO_SECRETS)
    assert hot_switches._CALL_LIO_REALTIME_MODELS == frozenset(CALL_LIO_REALTIME_MODEL_REGISTRY)
    assert hot_switches._CALL_LIO_REALTIME_MODELS == frozenset({
        'qwen-audio-3.1-realtime-flash',
        'qwen3.8-omni-flash-realtime',
        'qwen-audio-4-live',
    })

    for key in ALL_CALL_LIO_SWITCHES:
        assert key in hot_switches.HOT['api']
        assert key not in hot_switches.HOT['worker']
        assert key in hot_switches.KNOWN
        assert key in hot_switches.VALUE_VALIDATORS
        assert key not in hot_switches.STRUCTURAL
        assert key not in configuration.COMMON_ENV_NAMES
        assert key not in configuration.LIO_SWITCHES

    for secret in ALL_CALL_LIO_SECRETS:
        assert secret not in hot_switches.KNOWN
        assert secret not in configuration.COMMON_ENV_NAMES

    # Kill-switch allowlist includes both feature toggles and never touches safety guards.
    for key in ('CJ_CALL_LIO_ENABLED', 'CJ_VOICE_WALLET_ENABLED'):
        assert key in hot_switch_agent.DEFAULT_KILLABLE_SWITCHES
        assert key not in hot_switch_agent.SAFETY_PROTECTED_SWITCHES
        assert hot_switch_agent.safe_kill_value(key) == 'off'


def test_hot_switches_dual_role_check_accepts_valid_call_lio_values(tmp_path):
    for model in sorted(hot_switches._CALL_LIO_REALTIME_MODELS):
        for budget in ('0', '0.5', '25', '25.125', '500', '500.000000'):
            path = _write_switches(tmp_path, [
                'CJ_CALL_LIO_ENABLED=on',
                'CJ_VOICE_WALLET_ENABLED=on',
                f'CJ_VOICE_DAILY_BUDGET_USD={budget}',
                f'CJ_CALL_LIO_REALTIME_MODEL={model}',
            ])
            api_vals = hot_switches.check('api', path, {})
            worker_vals = hot_switches.check('worker', path, {})
            assert api_vals == {
                'CJ_CALL_LIO_ENABLED': 'on',
                'CJ_VOICE_WALLET_ENABLED': 'on',
                'CJ_VOICE_DAILY_BUDGET_USD': budget,
                'CJ_CALL_LIO_REALTIME_MODEL': model,
            }
            assert worker_vals == {}


@pytest.mark.parametrize('name,bad_value', [
    ('CJ_CALL_LIO_ENABLED', '1'),
    ('CJ_CALL_LIO_ENABLED', '0'),
    ('CJ_CALL_LIO_ENABLED', 'true'),
    ('CJ_CALL_LIO_ENABLED', 'ON'),
    ('CJ_VOICE_WALLET_ENABLED', '1'),
    ('CJ_VOICE_WALLET_ENABLED', 'yes'),
    ('CJ_VOICE_WALLET_ENABLED', 'false'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '-1'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '-0.01'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '500.01'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '999'),
    ('CJ_VOICE_DAILY_BUDGET_USD', 'NaN'),
    ('CJ_VOICE_DAILY_BUDGET_USD', 'inf'),
    ('CJ_VOICE_DAILY_BUDGET_USD', 'abc'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '1e2'),
    ('CJ_VOICE_DAILY_BUDGET_USD', '10.1234567'),
    ('CJ_CALL_LIO_REALTIME_MODEL', 'deepseek-chat'),
    ('CJ_CALL_LIO_REALTIME_MODEL', 'gpt-4o-realtime'),
    ('CJ_CALL_LIO_REALTIME_MODEL', 'qwen3.8-flash'),
    ('CJ_CALL_LIO_REALTIME_MODEL', 'gemini-live-1'),
])
def test_hot_switches_rejects_invalid_call_lio_values_and_preserves_live_config(tmp_path, name, bad_value):
    good_path = _write_switches(tmp_path, [
        'CJ_CALL_LIO_ENABLED=off',
        'CJ_VOICE_WALLET_ENABLED=off',
        'CJ_VOICE_DAILY_BUDGET_USD=15',
        'CJ_CALL_LIO_REALTIME_MODEL=qwen-audio-3.1-realtime-flash',
    ])
    live_env: dict[str, str] = {}
    applied = hot_switches.apply('api', good_path, live_env)
    assert applied['CJ_VOICE_DAILY_BUDGET_USD'] == '15'

    bad_path = _write_switches(tmp_path, [f'{name}={bad_value}'])
    for role in ('api', 'worker'):
        with pytest.raises(ValueError, match=f'^invalid_hot_switch_value:{name}$'):
            hot_switches.check(role, bad_path, live_env if role == 'api' else {})
    with pytest.raises(ValueError, match=f'^invalid_hot_switch_value:{name}$'):
        hot_switches.apply('api', bad_path, live_env)

    # Prior live configuration MUST remain untouched (preserve-old invariant).
    assert live_env == applied
    assert hot_switches._APPLIED == applied


def test_hot_switch_agent_can_kill_call_lio_and_voice_wallet_to_off(tmp_path):
    sw_path = _write_switches(tmp_path, [
        'CJ_CALL_LIO_ENABLED=on',
        'CJ_VOICE_WALLET_ENABLED=on',
        'CJ_VOICE_DAILY_BUDGET_USD=50',
        'CJ_CALL_LIO_REALTIME_MODEL=qwen-audio-3.1-realtime-flash',
    ])
    agent = hot_switch_agent.HotSwitchAgent(sw_path, audit_log=tmp_path / 'audit.jsonl')
    for key in ('CJ_CALL_LIO_ENABLED', 'CJ_VOICE_WALLET_ENABLED'):
        res = agent.kill_switch(staff='ops', key=key, reason='call lio emergency stop', send_sighup=False)
        assert res['verified'] is True
        assert res['value'] == 'off'
    after = hot_switches.check('api', sw_path, {})
    assert after['CJ_CALL_LIO_ENABLED'] == 'off'
    assert after['CJ_VOICE_WALLET_ENABLED'] == 'off'
    assert hot_switches.check('worker', sw_path, {}) == {}


# ---------------------------------------------------------------------------
# 2. Secret allowlist (api.env only, common.env / worker.env forbidden) &
#    multi-worker CJ_CALL_LIO_TICKET_SECRET_B64 fail-closed check
# ---------------------------------------------------------------------------

def test_api_secret_loader_accepts_call_lio_secrets_and_blocks_common_and_worker(tmp_path):
    # Optional: absent succeeds cleanly.
    loaded_empty = _load_secret_role(tmp_path, 'api')
    for name in (*ALL_CALL_LIO_SECRETS, *ALL_CALL_LIO_SWITCHES):
        assert name not in loaded_empty

    # Present in 0600 api.env succeeds cleanly.
    extra = (
        'CJ_DASHSCOPE_CN_API_KEY=sk-fixture-beijing\n'
        'CJ_DASHSCOPE_API_KEY=sk-fixture-compat\n'
        f'CJ_CALL_LIO_TICKET_SECRET_B64={VALID_TICKET_SECRET_B64}\n'
        'CJ_CALL_LIO_ENABLED=on\n'
        'CJ_VOICE_WALLET_ENABLED=on\n'
        'CJ_VOICE_DAILY_BUDGET_USD=25\n'
        'CJ_CALL_LIO_REALTIME_MODEL=qwen-audio-3.1-realtime-flash\n'
    )
    loaded_api = _load_secret_role(tmp_path, 'api', extra=extra)
    assert loaded_api['CJ_DASHSCOPE_CN_API_KEY'] == 'sk-fixture-beijing'
    assert loaded_api['CJ_DASHSCOPE_API_KEY'] == 'sk-fixture-compat'
    assert loaded_api['CJ_CALL_LIO_TICKET_SECRET_B64'] == VALID_TICKET_SECRET_B64
    assert loaded_api['CJ_CALL_LIO_ENABLED'] == 'on'

    # Strictly refused in worker.env (no Call Lio secrets or API-only switches exposed to worker).
    for key, val in (
        ('CJ_CALL_LIO_TICKET_SECRET_B64', VALID_TICKET_SECRET_B64),
        ('CJ_DASHSCOPE_CN_API_KEY', 'sk-fixture-beijing'),
        ('CJ_DASHSCOPE_API_KEY', 'sk-fixture-compat'),
        ('CJ_CALL_LIO_ENABLED', 'on'),
        ('CJ_VOICE_WALLET_ENABLED', 'on'),
    ):
        with pytest.raises(ValueError, match='explicit_secret_environment_fields_required'):
            _load_secret_role(tmp_path, 'worker', extra=f'{key}={val}\n')

    # Strictly refused when leaked via container environment (common.env).
    for name in (*ALL_CALL_LIO_SECRETS, *ALL_CALL_LIO_SWITCHES):
        with pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
            _load_secret_role(tmp_path, 'api', environ={name: 'leaked-from-common-env'})


def test_validate_call_lio_ticket_secret_fail_closed_in_multi_worker():
    # Default OFF: missing secret allowed even under CJ_API_PROCESSES=2.
    assert configuration.validate_call_lio_ticket_secret({'CJ_API_PROCESSES': '2'}) is None
    assert configuration.validate_call_lio_ticket_secret({
        'CJ_CALL_LIO_ENABLED': 'off',
        'CJ_API_PROCESSES': '2',
    }) is None

    # Enabled + CJ_API_PROCESSES=2 + missing secret -> fail-closed ValueError.
    with pytest.raises(ValueError, match='call_lio_ticket_secret_required_for_multi_worker'):
        configuration.validate_call_lio_ticket_secret({
            'CJ_CALL_LIO_ENABLED': 'on',
            'CJ_API_PROCESSES': '2',
        })

    # Enabled + invalid Base64 or <32 decoded bytes -> fail-closed ValueError.
    short_31 = base64.b64encode(b'x' * 31).decode('ascii')
    for bad in ('not-valid-base64!!!', short_31, base64.b64encode(b'short').decode('ascii')):
        with pytest.raises(ValueError, match='invalid_call_lio_ticket_secret_b64_min_32_bytes_required'):
            configuration.validate_call_lio_ticket_secret({
                'CJ_CALL_LIO_ENABLED': 'on',
                'CJ_API_PROCESSES': '2',
                'CJ_CALL_LIO_TICKET_SECRET_B64': bad,
            })

    # Enabled + invalid switch literal -> fail-closed ValueError.
    with pytest.raises(ValueError, match='explicit_call_lio_enabled_off_or_on_required'):
        configuration.validate_call_lio_ticket_secret({
            'CJ_CALL_LIO_ENABLED': 'true',
            'CJ_API_PROCESSES': '2',
            'CJ_CALL_LIO_TICKET_SECRET_B64': VALID_TICKET_SECRET_B64,
        })

    # Valid >=32-byte Base64 succeeds and returns exact decoded bytes.
    decoded_secret = configuration.validate_call_lio_ticket_secret({
        'CJ_CALL_LIO_ENABLED': 'on',
        'CJ_API_PROCESSES': '2',
        'CJ_CALL_LIO_TICKET_SECRET_B64': VALID_TICKET_SECRET_B64,
    })
    assert decoded_secret == b'S' * 32


# ---------------------------------------------------------------------------
# 3. Runtime.app() -> create_local_app() -> create_composed_app() -> create_app()
#    PG17 injection & CJ_API_PROCESSES=2 end-to-end verification
# ---------------------------------------------------------------------------

def test_hk_runtime_app_injects_pg17_voice_wallet_and_daily_seconds_under_multi_worker(tmp_path, monkeypatch):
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
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'h' * length)
    monkeypatch.setenv('CJ_API_PROCESSES', '2')
    monkeypatch.setenv('CJ_CALL_LIO_ENABLED', 'on')
    monkeypatch.setenv('CJ_VOICE_WALLET_ENABLED', 'on')
    monkeypatch.setenv('CJ_VOICE_DAILY_BUDGET_USD', '25.5')
    monkeypatch.setenv('CJ_CALL_LIO_REALTIME_MODEL', 'qwen3.8-omni-flash-realtime')
    monkeypatch.setenv('CJ_DASHSCOPE_CN_API_KEY', 'sk-hk-beijing-live')
    monkeypatch.setenv('CJ_CALL_LIO_TICKET_SECRET_B64', VALID_TICKET_SECRET_B64)

    supplied = {}

    def fake_create_local_app(**kwargs):
        supplied.update(kwargs)
        return FastAPI()

    monkeypatch.setattr(configuration, 'create_local_app', fake_create_local_app)
    runtime.app()

    wallet_services = supplied['voice_wallet_services']
    call_lio_service = supplied['call_lio_service']
    commerce_services = supplied['commerce_services']

    assert isinstance(wallet_services, VoiceWalletHttpServices)
    assert isinstance(wallet_services.wallet, PostgresVoiceWalletService)
    assert wallet_services.wallet.is_persistent is True
    assert wallet_services.wallet._connect_scoped == database.connect

    assert isinstance(call_lio_service, CallLioRuntimeService)
    gw = call_lio_service.gateway
    assert isinstance(gw, CallLioGateway)
    assert gw.production_mode is True
    assert gw.wallet is wallet_services.wallet
    assert isinstance(gw.budget._voice_seconds_store, PostgresVoiceDailySecondsStore)
    assert gw.budget.is_voice_seconds_persistent is True
    assert gw.budget._voice_seconds_store._connect_scoped == database.connect
    assert gw.budget.config.voice_daily_budget_micro_usd == 25_500_000
    assert gw.ws_tickets.has_shared_secret is True
    # Multi-worker RT-33 guard passes cleanly with PG17 wallet, PG17 daily seconds, and shared WS secret.
    gw._require_persistent_if_multi_worker(os.environ, require_ws_ticket_secret=True)
    # Beijing DashScope API key resolves from env with zero DryRun fallback.
    resolved_key, lease = gw.resolve_dashscope_api_key(region='cn-beijing')
    assert resolved_key == 'sk-hk-beijing-live' and lease is None

    assert isinstance(commerce_services, CommerceServices)
    assert isinstance(commerce_services.trip_pass_store, PostgresTripPassStore)
    assert isinstance(commerce_services.coupon_engine, PostgresMemberCouponEngine)
    assert commerce_services.voice_wallet_service is wallet_services.wallet
    assert commerce_services.trip_pass_store._connect_scoped == database.connect
    assert commerce_services.coupon_engine._connect_scoped == database.connect


def test_hk_runtime_app_refuses_multi_worker_call_lio_on_without_ticket_secret(tmp_path, monkeypatch):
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
    )
    monkeypatch.setattr(runtime, 'database', lambda: database)
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'h' * length)
    monkeypatch.setenv('CJ_API_PROCESSES', '2')
    monkeypatch.setenv('CJ_CALL_LIO_ENABLED', 'on')

    with pytest.raises(ValueError, match='call_lio_ticket_secret_required_for_multi_worker'):
        runtime.app()


class _FakeScopedPG17Cursor:
    """Minimal PG17 cursor double verifying scoped RLS SQL for wallet, daily usage, and trip pass."""

    def __init__(self, state: dict, scope: str):
        self._state = state
        self._scope = scope
        self._rows: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=()):
        q = ' '.join(sql.split())
        self._state['queries'].append((self._scope, q))
        self._rows = []
        now = datetime.now(timezone.utc)
        if 'FROM public.cj_voice_wallets' in q:
            if self._state.get('wallet_seconds', 0) > 0:
                self._rows = [(
                    self._scope,
                    self._state['wallet_seconds'],
                    now,
                    0,
                    None,
                    0,
                    None,
                    now,
                    None,
                )]
        elif 'FROM public.cj_voice_lots' in q:
            self._rows = []
        elif 'FROM public.cj_voice_daily_usage' in q:
            self._rows = [(self._state.get('daily_seconds', 0),)]
        elif 'FROM public.cj_voice_sessions' in q and "status = 'active'" in q:
            self._rows = []
        elif 'INSERT INTO public.cj_voice_sessions' in q:
            sid = params[0]
            self._state['sessions'][sid] = {
                'account_id': self._scope,
                'status': 'active',
                'started_at': now,
            }
            self._rows = [(
                sid,
                self._scope,
                0,
                0,
                0,
                'track1_qwen',
                0,
                'active',
                120,
                None,
                now,
                None,
                now,
                True,
                1,
                180_000,
                None,
                None,
                False,
                'cn-beijing',
                '{}',
            )]
        elif 'UPDATE public.cj_voice_wallets' in q:
            self._rows = [(
                self._scope,
                self._state['wallet_seconds'],
                now,
                0,
                None,
                0,
                None,
                now,
                None,
            )]
        elif 'FROM public.cj_commerce_entitlements' in q:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeScopedPG17Conn:
    def __init__(self, state: dict, scope: str):
        self._state = state
        self._scope = scope

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=()):
        q = ' '.join(sql.split())
        self._state['queries'].append((self._scope, q))
        if 'cj_account_scope_current' in q:
            return SimpleNamespace(fetchone=lambda: (True,))
        if 'cj_account_retired' in q or 'cj_cleanup_operation' in q:
            return SimpleNamespace(fetchone=lambda: None)
        return SimpleNamespace(fetchone=lambda: None)

    def cursor(self):
        return _FakeScopedPG17Cursor(self._state, self._scope)


def _make_fake_local_pg17_database(state: dict, monkeypatch) -> LocalDatabase:
    """Real LocalDatabase instance with scoped PG17 fake connect() for offline end-to-end host wiring tests."""
    db = object.__new__(LocalDatabase)
    db.run_context = None
    db.travel_context = False
    db.needs_context = False
    db.trip_context = False
    db.edit_configuration = None
    db.account_roster = False
    db._empty_passfile = None

    def _connect(scope, *, usage_profile=None, dedicated=False):
        assert scope.startswith(f'local:{ISSUER}:'), f'unexpected scope: {scope}'
        state['connected_scopes'].append(scope)
        return _FakeScopedPG17Conn(state, scope)

    monkeypatch.setattr(db, 'connect', _connect)
    monkeypatch.setattr(db, 'travel_profile', lambda scope: True)
    monkeypatch.setattr(db, 'require_budget_account', lambda scope, *, profile=None: None)
    monkeypatch.setattr(db, 'provision', lambda scope: None)
    monkeypatch.setattr(db, 'message_repository', lambda scope: SimpleNamespace(scope=scope))
    return db


def _make_auth_fixture(tmp_path: Path, subject: str) -> tuple[Path, str]:
    auth_dir = tmp_path / 'auth'
    auth_dir.mkdir(parents=True, exist_ok=True)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    (auth_dir / 'public.pem').write_bytes(public_pem)
    (auth_dir / 'invited.json').write_text(json.dumps([subject]), encoding='utf-8')
    now = datetime.now(timezone.utc)
    ts = int(now.timestamp())
    token = jwt.encode(
        {
            'iss': ISSUER,
            'aud': AUDIENCE,
            'sub': subject,
            'iat': ts,
            'nbf': ts,
            'exp': int((now + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm='RS256',
        headers={'kid': KEY_ID},
    )
    return auth_dir, token


def test_full_host_chain_create_local_app_passes_rt33_multi_worker_for_wallet_ticket_ws_and_commerce(
    tmp_path, monkeypatch
):
    subject = 'm4-synthetic-demo-0123456789ab'
    expected_scope = scope_for(ISSUER, subject)
    auth_dir, bearer = _make_auth_fixture(tmp_path, subject)
    state = {'connected_scopes': [], 'queries': [], 'sessions': {}, 'wallet_seconds': 300, 'daily_seconds': 0}
    database = _make_fake_local_pg17_database(state, monkeypatch)

    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_API_PROCESSES', '2')
    monkeypatch.setenv('CJ_DASHSCOPE_CN_API_KEY', 'sk-hk-beijing-test')
    monkeypatch.setenv('CJ_CALL_LIO_TICKET_SECRET_B64', VALID_TICKET_SECRET_B64)
    monkeypatch.setenv('CJ_VOICE_DAILY_BUDGET_USD', '25')
    monkeypatch.setenv('CJ_CALL_LIO_REALTIME_MODEL', 'qwen-audio-3.1-realtime-flash')

    runtime = configuration.Runtime(
        tmp_path,
        None,
        tmp_path / 'unused-context',
        [],
        typed_memory=None,
        subjects=frozenset(),
        typed_message_subjects=frozenset(),
        demo_subjects=frozenset(),
    )
    runtime.auth = auth_dir
    monkeypatch.setattr(runtime, 'database', lambda: database)
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'k' * length)
    # Return canonical Fact.NO for account retirement check on our lightweight PG17 fake.
    from cj_auth.interfaces import Fact
    monkeypatch.setattr('cj_api.local_account_admission_v2.retired_for', lambda _db: (lambda _principal: Fact.NO))

    # 1. Default fail-closed OFF: wallet & ticket endpoints return 503 while SOS remains 200.
    app = runtime.app()
    headers = {'Authorization': f'Bearer {bearer}'}
    with TestClient(app) as client:
        assert client.get('/v1/call-lio/sos').status_code == 200
        assert client.get('/v1/voice/wallet/balance', headers=headers).status_code == 503
        assert client.post('/v1/voice/call-lio/ticket', headers=headers, json={'locale': 'en'}).status_code == 503

        # 2. Turn switches ON under CJ_API_PROCESSES=2: zero RT-33 503 refusals!
        monkeypatch.setenv('CJ_VOICE_WALLET_ENABLED', 'on')
        monkeypatch.setenv('CJ_CALL_LIO_ENABLED', 'on')
        monkeypatch.setenv('CJ_COMMERCE_ENABLED', 'on')
        monkeypatch.setenv('CJ_COMMERCE_TRIP_PASS_ENABLED', 'on')

        bal_res = client.get('/v1/voice/wallet/balance', headers=headers)
        assert bal_res.status_code == 200, bal_res.text
        assert bal_res.json()['wallet']['free_seconds_remaining'] == 300
        assert expected_scope in state['connected_scopes']

        ticket_res = client.post(
            '/v1/voice/call-lio/ticket',
            headers=headers,
            json={'locale': 'en', 'vad_mode': 'semantic_vad'},
        )
        assert ticket_res.status_code == 200, ticket_res.text
        body = ticket_res.json()
        assert body['ok'] is True
        assert body['ws_url'].endswith('/api-ws/v1/live')
        assert body['ticket'].startswith('clt2.')
        assert body['model'] == 'qwen-audio-3.1-realtime-flash'
        assert body['rate_card']['region'] == 'cn-beijing'
        assert body['ws_subprotocol'] == 'g2c.voice.v2'

        # Verify PG17 daily usage and voice session tables were actually queried under scoped RLS.
        assert any('public.cj_voice_daily_usage' in q for _, q in state['queries'])
        assert any('public.cj_voice_wallets' in q for _, q in state['queries'])
        assert any('public.cj_voice_sessions' in q for _, q in state['queries'])

        # Verify /api-ws/v1/live enforces subprotocol auth (rejects query-string token cleanly with 4001).
        from starlette.websockets import WebSocketDisconnect
        with pytest.raises(WebSocketDisconnect) as ws_exc:
            with client.websocket_connect('/api-ws/v1/live?ticket=forbidden'):
                pass
        assert ws_exc.value.code == 4001

        # Verify /v1/commerce/trip-pass/entitlement passes RT-33 multi-worker PG17 guard (never 503).
        ent_res = client.get('/v1/commerce/trip-pass/entitlement', headers=headers)
        assert ent_res.status_code == 200, ent_res.text
        assert any('public.cj_commerce_entitlements' in q for _, q in state['queries'])


@pytest.mark.parametrize('active_mode', ['false', 'raises'])
def test_composition_auth_enforces_account_active_checker_fail_closed_across_all_three_surfaces(
    tmp_path, monkeypatch, active_mode
):
    """P1-1: When access_provider.account_active(scope) returns False or raises, all 3 surfaces return 401."""
    from cj_auth.interfaces import CJAccessFacts, Fact
    from cj_auth.jwt_adapter import JWTConfiguration, StaticPublicKeys, VerificationKey
    from cj_api.composition import create_composed_app
    from cj_api.voice_lens_budget import VoiceLensBudgetConfig, VoiceLensBudgetGuard

    subject = 'm4-synthetic-demo-0123456789ab'
    auth_dir, bearer = _make_auth_fixture(tmp_path, subject)
    state = {'connected_scopes': [], 'queries': [], 'sessions': {}, 'wallet_seconds': 300, 'daily_seconds': 0}
    database = _make_fake_local_pg17_database(state, monkeypatch)

    active_flag = {'value': True}
    checked_scopes: list[str] = []

    class _AccessWithActiveHook:
        def evaluate(self, principal):
            return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.YES)

        def account_active(self, scope: str) -> bool:
            checked_scopes.append(scope)
            if not active_flag['value']:
                if active_mode == 'raises':
                    raise RuntimeError('db_lookup_unavailable')
                return False
            return True

    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_API_PROCESSES', '2')
    monkeypatch.setenv('CJ_DASHSCOPE_CN_API_KEY', 'sk-hk-beijing-test')
    monkeypatch.setenv('CJ_CALL_LIO_TICKET_SECRET_B64', VALID_TICKET_SECRET_B64)
    monkeypatch.setenv('CJ_VOICE_DAILY_BUDGET_USD', '25')
    monkeypatch.setenv('CJ_CALL_LIO_ENABLED', 'on')
    monkeypatch.setenv('CJ_VOICE_WALLET_ENABLED', 'on')
    monkeypatch.setenv('CJ_COMMERCE_ENABLED', 'on')
    monkeypatch.setenv('CJ_COMMERCE_TRIP_PASS_ENABLED', 'on')

    voice_wallet = PostgresVoiceWalletService(connect_scoped=database.connect)
    daily_store = PostgresVoiceDailySecondsStore(connect_scoped=database.connect)
    budget_guard = VoiceLensBudgetGuard(
        config=VoiceLensBudgetConfig.from_env(os.environ),
        voice_seconds_store=daily_store,
    )
    call_lio_svc = CallLioRuntimeService(
        gateway=CallLioGateway(
            budget_guard=budget_guard,
            wallet_port=voice_wallet,
            env=None,
            production_mode=True,
            ws_ticket_secret=b'S' * 32,
        ),
        env=None,
    )
    wallet_services = VoiceWalletHttpServices(wallet=voice_wallet, env_provider=lambda: os.environ)
    commerce_services = CommerceServices(
        trip_pass_store=PostgresTripPassStore(connect_scoped=database.connect),
        coupon_engine=PostgresMemberCouponEngine(connect_scoped=database.connect),
        voice_wallet_service=voice_wallet,
        env_provider=lambda: os.environ,
    )

    keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth_dir / 'public.pem').read_bytes())})
    config = JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0)
    app = create_composed_app(
        environment='local',
        jwt_configuration=config,
        verification_keys=keys,
        access_provider=_AccessWithActiveHook(),
        resolve_repository=lambda _p: SimpleNamespace(scope='s'),
        new_run_id=lambda: 'run-1',
        max_body_bytes=16384,
        voice_wallet_services=wallet_services,
        call_lio_service=call_lio_svc,
        commerce_services=commerce_services,
    )
    headers = {'Authorization': f'Bearer {bearer}'}
    with TestClient(app) as client:
        # Active account succeeds first.
        assert client.get('/v1/voice/wallet/balance', headers=headers).status_code == 200
        assert client.get('/v1/commerce/trip-pass/entitlement', headers=headers).status_code == 200

        # Once account_active returns False or raises, ALL 3 surfaces fail closed with 401.
        active_flag['value'] = False
        assert client.get('/v1/voice/wallet/balance', headers=headers).status_code == 401
        assert client.post('/v1/voice/call-lio/ticket', headers=headers, json={'locale': 'en'}).status_code == 401
        assert client.get('/v1/commerce/trip-pass/entitlement', headers=headers).status_code == 401
        assert scope_for(ISSUER, subject) in checked_scopes


def test_composition_auth_rejects_non_allowed_status_even_if_allowed_attr_true(tmp_path, monkeypatch):
    """P1-2: Strict AdmissionStatus.ALLOWED check — .allowed=True on non-ALLOWED decision MUST be rejected (401)."""
    from cj_auth.admission import AdmissionChecker
    from cj_auth.interfaces import AdmissionStatus, CJAccessFacts, Fact, TrustedPrincipal
    from cj_auth.jwt_adapter import JWTConfiguration, StaticPublicKeys, VerificationKey
    from cj_api.composition import create_composed_app
    from cj_api.voice_lens_budget import VoiceLensBudgetConfig, VoiceLensBudgetGuard

    subject = 'm4-synthetic-demo-0123456789ab'
    auth_dir, bearer = _make_auth_fixture(tmp_path, subject)
    state = {'connected_scopes': [], 'queries': [], 'sessions': {}, 'wallet_seconds': 300, 'daily_seconds': 0}
    database = _make_fake_local_pg17_database(state, monkeypatch)

    class _AllowAccess:
        def evaluate(self, principal):
            return CJAccessFacts(principal, Fact.YES, Fact.YES, Fact.YES)

    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_API_PROCESSES', '2')
    monkeypatch.setenv('CJ_DASHSCOPE_CN_API_KEY', 'sk-hk-beijing-test')
    monkeypatch.setenv('CJ_CALL_LIO_TICKET_SECRET_B64', VALID_TICKET_SECRET_B64)
    monkeypatch.setenv('CJ_VOICE_DAILY_BUDGET_USD', '25')
    monkeypatch.setenv('CJ_CALL_LIO_ENABLED', 'on')
    monkeypatch.setenv('CJ_VOICE_WALLET_ENABLED', 'on')
    monkeypatch.setenv('CJ_COMMERCE_ENABLED', 'on')
    monkeypatch.setenv('CJ_COMMERCE_TRIP_PASS_ENABLED', 'on')

    fake_principal = TrustedPrincipal(ISSUER, subject, AUDIENCE, 1, 1, 9_999_999_999)
    spoofed_decision = SimpleNamespace(status=AdmissionStatus.DENIED, allowed=True, principal=fake_principal)
    monkeypatch.setattr(AdmissionChecker, 'check', lambda self, _tok: spoofed_decision)

    voice_wallet = PostgresVoiceWalletService(connect_scoped=database.connect)
    daily_store = PostgresVoiceDailySecondsStore(connect_scoped=database.connect)
    budget_guard = VoiceLensBudgetGuard(
        config=VoiceLensBudgetConfig.from_env(os.environ),
        voice_seconds_store=daily_store,
    )
    call_lio_svc = CallLioRuntimeService(
        gateway=CallLioGateway(
            budget_guard=budget_guard,
            wallet_port=voice_wallet,
            env=None,
            production_mode=True,
            ws_ticket_secret=b'S' * 32,
        ),
        env=None,
    )
    wallet_services = VoiceWalletHttpServices(wallet=voice_wallet, env_provider=lambda: os.environ)
    commerce_services = CommerceServices(
        trip_pass_store=PostgresTripPassStore(connect_scoped=database.connect),
        coupon_engine=PostgresMemberCouponEngine(connect_scoped=database.connect),
        voice_wallet_service=voice_wallet,
        env_provider=lambda: os.environ,
    )

    keys = StaticPublicKeys({KEY_ID: VerificationKey('RS256', (auth_dir / 'public.pem').read_bytes())})
    config = JWTConfiguration(ISSUER, AUDIENCE, 'RS256', 0)
    app = create_composed_app(
        environment='local',
        jwt_configuration=config,
        verification_keys=keys,
        access_provider=_AllowAccess(),
        resolve_repository=lambda _p: SimpleNamespace(scope='s'),
        new_run_id=lambda: 'run-1',
        max_body_bytes=16384,
        voice_wallet_services=wallet_services,
        call_lio_service=call_lio_svc,
        commerce_services=commerce_services,
    )
    headers = {'Authorization': f'Bearer {bearer}'}
    with TestClient(app) as client:
        assert client.get('/v1/voice/wallet/balance', headers=headers).status_code == 401
        assert client.post('/v1/voice/call-lio/ticket', headers=headers, json={'locale': 'en'}).status_code == 401
        assert client.get('/v1/commerce/trip-pass/entitlement', headers=headers).status_code == 401
