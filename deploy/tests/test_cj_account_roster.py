"""Unit tests for #2563 (ADR-0019, migration 0081): CJ_ACCOUNT_ROSTER_ENABLED switch, 256 cap lift, and compatibility."""
from datetime import datetime, timedelta, timezone
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from cj_api.local_app import InvitedSubjects
from cj_api.supabase_test_database import hk_demo_enabled
from cj_auth.formal_signin import Configuration
from cj_auth.interfaces import Fact, TrustedPrincipal
from deploy.hk import configuration, hot_switches


def _principal(subject):
    return TrustedPrincipal('https://local.g2c.invalid', subject, 'local', 1, 100, 1)


def test_account_roster_switch_registration_and_hot_switch(tmp_path):
    assert configuration.ACCOUNT_ROSTER_SWITCHES == {'CJ_ACCOUNT_ROSTER_ENABLED'}
    assert 'CJ_ACCOUNT_ROSTER_ENABLED' in hot_switches.HOT['api']
    assert 'CJ_ACCOUNT_ROSTER_ENABLED' in hot_switches.HOT['worker']
    assert 'CJ_ACCOUNT_ROSTER_ENABLED' in hot_switches.VALUE_VALIDATORS
    assert hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'off')
    assert hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    assert not hot_switches.valid_value('CJ_ACCOUNT_ROSTER_ENABLED', 'true')
    assert 'CJ_ACCOUNT_ROSTER_ENABLED' not in configuration.COMMON_ENV_NAMES
    for role in ('api', 'worker'):
        base = ''.join(name + '=fixture-only\n' for name in sorted(configuration.SECRET_FILES[role][role]))
        path = tmp_path / f'{role}.env'
        path.write_text(base + 'CJ_ACCOUNT_ROSTER_ENABLED=on\n')
        path.chmod(0o600)
        with patch.dict(os.environ, {}, clear=True):
            configuration.load_secret_environment(role, root=tmp_path)
            assert configuration.account_roster_enabled() is True
        with patch.dict(os.environ, {'CJ_ACCOUNT_ROSTER_ENABLED': 'on'}, clear=True), \
                pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
            configuration.load_secret_environment(role, root=tmp_path)


def test_account_roster_enabled_values():
    assert configuration.account_roster_enabled({}) is False
    assert configuration.account_roster_enabled({'CJ_ACCOUNT_ROSTER_ENABLED': 'off'}) is False
    assert configuration.account_roster_enabled({'CJ_ACCOUNT_ROSTER_ENABLED': 'on'}) is True
    for bad in ('', '1', 'true', 'yes', 'ON'):
        with pytest.raises(ValueError, match='explicit_account_roster_enabled_on_or_off_required'):
            configuration.account_roster_enabled({'CJ_ACCOUNT_ROSTER_ENABLED': bad})


def test_beta_subjects_lifts_256_cap_and_allows_empty_only_when_roster_enabled(monkeypatch):
    monkeypatch.setattr(configuration, 'local_database_target', lambda: True)
    over = [f'm4-synthetic-demo-{i:012x}' for i in range(300)]

    # Default (off): 256 cap remains strictly enforced, empty list refused.
    monkeypatch.delenv('CJ_ACCOUNT_ROSTER_ENABLED', raising=False)
    monkeypatch.setenv('CJ_BETA_SUBJECTS_JSON', json.dumps(over))
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', json.dumps(over))
    with pytest.raises(ValueError, match='explicit HK local demo invitation subjects required'):
        configuration.beta_subjects()

    monkeypatch.setenv('CJ_BETA_SUBJECTS_JSON', '[]')
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', '[]')
    with pytest.raises(ValueError, match='explicit_unique_beta_synthetic_subjects_required'):
        configuration.beta_subjects()

    # On: >256 canary subjects and empty env lists are both accepted on hk-local.
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    monkeypatch.setenv('CJ_BETA_SUBJECTS_JSON', json.dumps(over))
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', json.dumps(over))
    subjects, demo = configuration.beta_subjects()
    assert len(subjects) == 300 and len(demo) == 300

    monkeypatch.setenv('CJ_BETA_SUBJECTS_JSON', '[]')
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', '[]')
    assert configuration.beta_subjects() == ([], frozenset())

    # On still requires hk-local database target.
    monkeypatch.setattr(configuration, 'local_database_target', lambda: False)
    with pytest.raises(ValueError, match='explicit HK local demo invitation subjects required'):
        configuration.beta_subjects()


def test_hk_demo_enabled_recognizes_account_roster(monkeypatch):
    monkeypatch.setenv('CJ_BETA_DB_TARGET', 'hk-local')
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', '[]')
    monkeypatch.delenv('CJ_ACCOUNT_ROSTER_ENABLED', raising=False)
    assert hk_demo_enabled() is False
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    assert hk_demo_enabled() is True
    monkeypatch.setenv('CJ_BETA_DB_TARGET', 'supabase')
    assert hk_demo_enabled() is False


def test_formal_signin_configuration_dynamic_account_validation():
    exp = datetime(2027, 1, 31, tzinfo=timezone(timedelta(hours=8)))
    conf = Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {},
                         dynamic_accounts=True, account_expires_at=exp)
    assert conf.dynamic_accounts is True and conf.account_expires_at == exp
    with pytest.raises(ValueError):
        Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {}, dynamic_accounts=True)
    with pytest.raises(ValueError):
        Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {},
                      dynamic_accounts=True, account_expires_at=datetime(2027, 1, 31))
    with pytest.raises(ValueError):
        Configuration(('email',), 'open', frozenset(), b'i' * 32, b'c' * 32, {},
                      dynamic_accounts=False, account_expires_at=exp)


def test_invited_subjects_env_canary_and_roster_fallback(tmp_path):
    invited_file = tmp_path / 'invited.json'
    invited_file.write_text(json.dumps(['m4-synthetic-demo-canary000001']))

    class FakeConn:
        def __init__(self, row):
            self._row = row

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, args):
            assert 'FROM public.cj_account' in sql
            return SimpleNamespace(fetchone=lambda: self._row)

    class FakeDB:
        def __init__(self, rows):
            self.rows = rows

        def connect(self, scope):
            if scope == 'boom':
                raise RuntimeError('db down')
            return FakeConn(self.rows.get(scope))

    db = FakeDB({
        'local:https://local.g2c.invalid:m4-synthetic-demo-dynamic00001': (1,),
        'local:https://local.g2c.invalid:m4-synthetic-demo-suspend00001': None,
    })
    legacy = InvitedSubjects(invited_file)
    assert legacy.evaluate(_principal('m4-synthetic-demo-canary000001')).invited is Fact.YES
    assert legacy.evaluate(_principal('m4-synthetic-demo-dynamic00001')).invited is Fact.NO

    roster = InvitedSubjects(invited_file, roster_database=db)
    assert roster.evaluate(_principal('m4-synthetic-demo-canary000001')).invited is Fact.YES
    assert roster.evaluate(_principal('m4-synthetic-demo-dynamic00001')).invited is Fact.YES
    assert roster.evaluate(_principal('m4-synthetic-demo-suspend00001')).invited is Fact.NO
    assert roster.evaluate(_principal('m4-synthetic-demo-missing00001')).invited is Fact.NO

    failing = InvitedSubjects(invited_file, roster_database=SimpleNamespace(connect=lambda s: (_ for _ in ()).throw(RuntimeError('down'))))
    assert failing.evaluate(_principal('m4-synthetic-demo-dynamic00001')).invited is Fact.UNKNOWN

    # P1-3: selected_subjects is always a strict ceiling, never bypassed by active cj_account rows.
    scoped = InvitedSubjects(invited_file, selected_subjects=frozenset({'m4-synthetic-demo-canary000001'}),
                             roster_database=db)
    assert scoped.evaluate(_principal('m4-synthetic-demo-canary000001')).invited is Fact.YES
    assert scoped.evaluate(_principal('m4-synthetic-demo-dynamic00001')).invited is Fact.NO


def test_fail_closed_switch_parsing_across_runtime_helpers(monkeypatch):
    from cj_api.local_account_admission_v2 import account_roster_enabled as api_enabled
    monkeypatch.setenv('CJ_BETA_DB_TARGET', 'hk-local')
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', '[]')
    for bad in ('', '1', 'true', 'yes', 'ON'):
        with pytest.raises(ValueError, match='explicit_account_roster_enabled_on_or_off_required'):
            api_enabled({'CJ_ACCOUNT_ROSTER_ENABLED': bad})
        monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', bad)
        with pytest.raises(ValueError, match='explicit_account_roster_enabled_on_or_off_required'):
            hk_demo_enabled()


def test_real_services_and_tools_accept_empty_roster_with_account_roster(monkeypatch):
    from cj_api.real_services import MeteredDashScopeProvider, RealServices, RealTools
    fake_model = object.__new__(MeteredDashScopeProvider)
    fake_model.authorization = SimpleNamespace(check_date=lambda: None, clock=lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    key = 'A' * 32
    dyn_scope = 'local:https://local.g2c.invalid:m4-synthetic-demo-dyn000000001'
    sus_scope = 'local:https://local.g2c.invalid:m4-synthetic-demo-sus000000001'
    # Legacy (account_roster=False) still rejects empty subjects.
    with pytest.raises(ValueError):
        RealServices(fake_model, key, frozenset())
    # Dynamic roster accepts empty static subjects and checks roster_check fail-closed.
    services = RealServices(
        fake_model, key, frozenset(), account_roster=True,
        roster_check=lambda sub: sub == 'm4-synthetic-demo-dyn000000001',
    )
    services.require_scope(dyn_scope)
    assert services.is_national_scope(dyn_scope) is True
    assert services.is_national_scope(sus_scope) is False
    with pytest.raises(Exception):
        services.require_scope(sus_scope)
    tools = RealTools(services)
    assert tools.is_buffered_streaming(dyn_scope) is True
    assert tools.is_buffered_streaming(sus_scope) is False

    # R2-P1-2: national checks, city_input bind, place_check, tool limit reservation, and answer_layout for dynamic account.
    from cj_usage.metered_exit import BudgetUnknown
    tools._require_national(dyn_scope)
    with pytest.raises(BudgetUnknown):
        tools._require_national(sus_scope)

    city_input = tools._city_input({'query': '上海', 'normalized_name': '上海市', 'province': '上海市'})
    city_input.bind_operation(SimpleNamespace(binding=SimpleNamespace(scope=dyn_scope)), lambda: None)
    with pytest.raises(BudgetUnknown):
        city_input.bind_operation(SimpleNamespace(binding=SimpleNamespace(scope=sus_scope)), lambda: None)

    from cj_api import lio_place_check
    monkeypatch.setattr(lio_place_check, 'place_check_enabled', lambda scope: True)
    seen_streams = []
    fake_worker = SimpleNamespace(
        budget_exit=SimpleNamespace(output_limits={'tool': 4096}),
        _registered_stream=lambda b, *a: seen_streams.append(b.scope) or iter(('[]',)),
    )
    tools.place_check(fake_worker, SimpleNamespace(scope=dyn_scope), ['外滩'], '310000')
    assert seen_streams == [dyn_scope]
    tools.place_check(fake_worker, SimpleNamespace(scope=sus_scope), ['外滩'], '310000')
    assert seen_streams == [dyn_scope]

    # Dynamic subject flows into answer_layout and gets national=True (tool_limit reduced by 1 when city is present).
    from cj_api import lio_answer_layout
    seen_layout = []
    seen_prompts = []
    seen_inputs = []
    monkeypatch.setattr(lio_answer_layout, 'answer_layout',
                        lambda subject, question: seen_layout.append(subject) or None)
    fake_model.stream = lambda *a, **kw: iter(())
    fake_worker.lio_planning = None
    fake_worker.provider = fake_model
    fake_worker._model_history = lambda b, msgs, sys_text, **kw: seen_prompts.append(sys_text)
    fake_worker._registered_stream = lambda b, step, prof, arg: seen_inputs.append(arg) or (x for x in ())
    list(tools.answer(
        fake_worker,
        SimpleNamespace(scope=dyn_scope, run_id='r1'),
        [{'role': 'user', 'content': '上海天气'}],
        lio_locale='zh',
        lio_city=SimpleNamespace(name='上海市', adcode='310000'),
        lio_layout=True,
    ))
    assert seen_layout == ['m4-synthetic-demo-dyn000000001']
    assert seen_inputs[0].national is True
    # Confirm national=True selects the national no-destination prompt branch when city is None.
    list(tools.answer(
        fake_worker,
        SimpleNamespace(scope=dyn_scope, run_id='r2'),
        [{'role': 'user', 'content': '你好'}],
        lio_locale='zh',
        lio_city=None,
        lio_layout=False,
    ))
    assert seen_inputs[-1].national is True
    assert 'No destination is confirmed' in seen_prompts[-1]


def test_epoch_projection_project_supports_dynamic_template_subject(monkeypatch):
    from contextlib import nullcontext
    from cj_memory import epoch_projection
    from cj_memory.epoch_projection import CurrentScopeEpochReader
    from cj_memory.runtime import RuntimeDenied
    from cj_memory.typed_local import TypedConfiguration
    from cj_message.auth_boundary import HistoryReadContext

    tpl = 'm4-synthetic-demo-template0001'
    dyn = 'm4-synthetic-demo-dynamic00001'
    dyn_scope = f'local:https://local.g2c.invalid:{dyn}'
    profile = dict(subjects=['self'], extents=['long_term'], context_ids=[], slots={
        'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True)})
    typed = TypedConfiguration.from_bytes(json.dumps(dict(
        version='local-memory-typed.1',
        collection=dict(version='local-memory-policy.1', expires_at='2099-12-31T00:00:00Z',
                        profiles={tpl: profile}),
        travel_contexts={tpl: []},
    )).encode())

    class FakeRepo:
        def __init__(self, *a, **kw):
            pass

        def transaction(self):
            return nullcontext(SimpleNamespace(lock_scope=lambda: 7))

    monkeypatch.setattr(epoch_projection, 'Repository', FakeRepo)
    import threading
    from cj_message import auth_boundary
    ctx = auth_boundary.HistoryReadContext(
        _principal(dyn), dyn_scope, None,
        _guard=lambda: None, _factory=auth_boundary._HISTORY_CONTEXT_FACTORY,
    )
    ctx.require_lio_projection = lambda: None
    receipt = SimpleNamespace(conversation_id='c1', generation='g1', message_id='m1', run_id='r1', sequence=1)
    ctx.query_lio_message = lambda mid: SimpleNamespace(receipt=receipt)
    binding = SimpleNamespace(scope=dyn_scope, conversation_id='c1', generation='g1',
                              message_id='m1', run_id='r1', message_sequence=1)
    tok = auth_boundary._ACTIVE_HISTORY_CONTEXT.set(ctx)
    try:
        reader = CurrentScopeEpochReader.for_api(SimpleNamespace(connect=lambda s: nullcontext(None)),
                                                 typed, template_subject=tpl)
        assert reader.project(ctx, binding, lambda epoch: f'epoch:{epoch}'.encode(), max_result_bytes=64) == b'epoch:7'

        no_template = CurrentScopeEpochReader.for_api(SimpleNamespace(connect=lambda s: nullcontext(None)), typed)
        with pytest.raises(RuntimeDenied):
            no_template.project(ctx, binding, lambda epoch: b'x', max_result_bytes=64)
    finally:
        auth_boundary._ACTIVE_HISTORY_CONTEXT.reset(tok)


def test_application_release_host_lifts_256_cap_when_roster_enabled():
    from pathlib import Path
    text = Path(__file__).resolve().parents[2].joinpath('deploy/hk/application_release_host.py').read_text()
    assert 'not reply["account_roster"] and not 1 <= reply["demo_subjects"] <= 256' in text
    assert 'reply["account_roster"] and reply["demo_subjects"] < 0' in text


def _make_auth_dir(tmp_path, invited):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    auth_dir = tmp_path / 'auth'
    auth_dir.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (auth_dir / 'private.pem').write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    (auth_dir / 'public.pem').write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    (auth_dir / 'invited.json').write_text(json.dumps(list(invited)))
    return auth_dir


def _sign_token(auth_dir, subject):
    import time
    import jwt

    now = int(time.time())
    return jwt.encode(
        {
            'iss': 'https://local.g2c.invalid',
            'aud': 'g2c-local',
            'sub': subject,
            'iat': now - 5,
            'nbf': now - 5,
            'exp': now + 600,
        },
        (auth_dir / 'private.pem').read_bytes(),
        algorithm='RS256',
        headers={'kid': 'local-dev'},
    )


def _sample_run_context():
    from cj_api.local_run_context import LocalRunContext, RunProfile
    from cj_usage.core import Config

    meter = Config(unit='provider_call', period_start=0, period_end=4102444800, budget=800,
                   max_steps=16, max_tools=16, max_output=65536, max_seconds=600)
    profile = RunProfile(meter=meter, output_limits={'model': 4096, 'tool': 4096, 'memory': 4096})
    return LocalRunContext(version='CJ-LOCAL-RUN@2', current=profile, history=())


def _sample_typed_config(subjects):
    from cj_memory.typed_local import TypedConfiguration

    profile = dict(
        subjects=['self'],
        extents=['long_term'],
        context_ids=[],
        slots={'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True)},
    )
    return TypedConfiguration.from_bytes(json.dumps(dict(
        version='local-memory-typed.1',
        collection=dict(
            version='local-memory-policy.1',
            expires_at='2099-12-31T00:00:00Z',
            profiles={who: profile for who in subjects},
        ),
        travel_contexts={who: [] for who in subjects},
    )).encode())


def _fake_roster_db(active_scopes, *, supabase=False, account_roster=True):
    import psycopg
    from psycopg.pq import TransactionStatus
    from cj_api.local_app import LocalDatabase
    from cj_api.supabase_test_database import SupabaseTestDatabase

    active = frozenset(active_scopes)
    reached_business = []
    booting = [True]

    class _Cursor:
        def __init__(self, scope):
            self._scope = scope
            self._row = None

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, args=()):
            if 'cj_account_scope_current' in sql:
                if self._scope.startswith('local:https://local.g2c.invalid:m4-synthetic-demo-'):
                    self._row = (self._scope in active,)
                else:
                    self._row = (True,)
            elif 'FROM public.cj_account' in sql:
                self._row = (1,) if self._scope in active else None
            elif 'FROM cj_memory_scope' in sql:
                if not booting[0]:
                    reached_business.append(self._scope)
                self._row = None
            elif sql.startswith(('SET ', 'INSERT INTO cj_memory_scope')):
                self._row = None
            else:
                reached_business.append(self._scope)
                raise psycopg.OperationalError('stub_db_boundary_reached')
            return self

        def fetchone(self):
            return self._row

    class _Conn:
        def __init__(self, scope):
            self._scope = scope
            self.closed = False
            self.autocommit = False
            self.info = SimpleNamespace(transaction_status=TransactionStatus.IDLE)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def close(self):
            self.closed = True

        def bind_scope(self, cursor):
            pass

        def cursor(self):
            return _Cursor(self._scope)

        def execute(self, sql, args=()):
            return _Cursor(self._scope).execute(sql, args)

        def transaction(self):
            return self

    cls = SupabaseTestDatabase if supabase else LocalDatabase
    db = object.__new__(cls)
    db._empty_passfile = None
    db._ca = None
    db._pool = None
    db._transaction_guard = None
    db._local_socket = True
    db.conninfo = {'host': '/run/g2c-pg', 'port': '5432', 'user': 'cj_m1_runtime',
                   'password': 'A' * 43, 'dbname': 'postgres', 'sslmode': 'disable'}
    db._configure(run_context=_sample_run_context(), travel_context=True, needs_context=True,
                  trip_context=False, edit_configuration=None, account_roster=account_roster)
    db.connect = lambda scope, **kw: _Conn(scope)
    db.travel_profile = lambda scope: True
    db.reached_business = reached_business
    db.booting = booting
    return db


def test_invited_subjects_roster_fallback_bounds_invited_json_without_widening(tmp_path):
    invited_file = tmp_path / 'invited.json'
    beta_b = 'm4-synthetic-beta-b'
    asm = 'm4-synthetic-660-0123456789ab-zh'
    canary = 'm4-synthetic-demo-canary000001'
    dyn = 'm4-synthetic-demo-dynamic00001'
    sus = 'm4-synthetic-demo-suspend00001'
    invited_file.write_text(json.dumps([beta_b, asm, canary]))
    db = _fake_roster_db({
        f'local:https://local.g2c.invalid:{canary}',
        f'local:https://local.g2c.invalid:{dyn}',
    })

    # roster_fallback=True: invited.json stays bounded by selected_subjects while active cj_account rows are admitted.
    planning = InvitedSubjects(invited_file, frozenset({asm, canary}), roster_database=db, roster_fallback=True)
    assert planning.evaluate(_principal(beta_b)).invited is Fact.NO
    assert planning.evaluate(_principal(asm)).invited is Fact.YES
    assert planning.evaluate(_principal(canary)).invited is Fact.YES
    assert planning.evaluate(_principal(dyn)).invited is Fact.YES
    assert planning.evaluate(_principal(sus)).invited is Fact.NO

    # Demo-only route: assembly subject in invited.json is denied; dynamic active cj_account is admitted.
    demo_only = InvitedSubjects(invited_file, frozenset({canary}), roster_database=db, roster_fallback=True)
    assert demo_only.evaluate(_principal(beta_b)).invited is Fact.NO
    assert demo_only.evaluate(_principal(asm)).invited is Fact.NO
    assert demo_only.evaluate(_principal(canary)).invited is Fact.YES
    assert demo_only.evaluate(_principal(dyn)).invited is Fact.YES

    # Empty selected_subjects with roster_fallback=True still admits active cj_account and denies invited.json entries.
    empty_selected = InvitedSubjects(invited_file, frozenset(), roster_database=db, roster_fallback=True)
    assert empty_selected.evaluate(_principal(beta_b)).invited is Fact.NO
    assert empty_selected.evaluate(_principal(dyn)).invited is Fact.YES

    # Off (roster_database=None): roster_fallback=True never admits dynamic subjects.
    off = InvitedSubjects(invited_file, frozenset({canary}), roster_database=None, roster_fallback=True)
    assert off.evaluate(_principal(dyn)).invited is Fact.NO
    assert off.evaluate(_principal(canary)).invited is Fact.YES

    with pytest.raises(ValueError, match='explicit roster fallback flag required'):
        InvitedSubjects(invited_file, frozenset({canary}), roster_database=db, roster_fallback='yes')


def test_create_local_app_existing_display_reads_with_account_roster_and_fail_closed_legacy(tmp_path, monkeypatch):
    from pathlib import Path
    from cj_api.composition import CompositionUnavailable
    from cj_api.local_app import create_local_app
    from cj_api.local_cleanup import Configuration as CleanupConfiguration
    from cj_trip.confirmation import ConfirmationSigner

    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    auth_dir = _make_auth_dir(tmp_path, ['m4-synthetic-demo-canary000001'])
    db = _fake_roster_db({'local:https://local.g2c.invalid:m4-synthetic-demo-canary000001'}, supabase=False)
    registry_path = Path(__file__).resolve().parents[2] / 'backend/storage-registry.json'
    cleanup_cfg = CleanupConfiguration({'k1': b'c' * 32}, 'k1', 3600, ('business/message',), registry_path)
    signer = ConfirmationSigner(b's' * 32)

    # Legacy (account_roster=False) with cleanup_subjects=None MUST still fail closed.
    with pytest.raises(CompositionUnavailable, match='existing display reads require runtime retirement checks'):
        create_local_app(
            conninfo_path=None, auth_dir=auth_dir, database=db, run_context=db.run_context,
            confirmation_signer=signer, account_admission=True, existing_display_reads=True,
            cleanup_configuration=cleanup_cfg, cleanup_subjects=None, account_roster=False,
        )

    # account_admission=False MUST still fail closed even when account_roster=True.
    with pytest.raises(CompositionUnavailable, match='existing display reads require runtime retirement checks'):
        create_local_app(
            conninfo_path=None, auth_dir=auth_dir, database=db, run_context=db.run_context,
            confirmation_signer=signer, account_admission=False, existing_display_reads=True,
            cleanup_configuration=cleanup_cfg, cleanup_subjects=None, account_roster=True,
        )

    # Non-bool account_roster fails closed.
    with pytest.raises(CompositionUnavailable, match='explicit account roster flag required'):
        create_local_app(
            conninfo_path=None, auth_dir=auth_dir, database=db, run_context=db.run_context,
            confirmation_signer=signer, account_admission=True, existing_display_reads=True,
            cleanup_configuration=cleanup_cfg, cleanup_subjects=None, account_roster='on',
        )

    # account_roster=True with account_admission=True & cleanup_subjects=None boots cleanly.
    app = create_local_app(
        conninfo_path=None, auth_dir=auth_dir, database=db, run_context=db.run_context,
        confirmation_signer=signer, account_admission=True, existing_display_reads=True,
        cleanup_configuration=cleanup_cfg, cleanup_subjects=None, account_roster=True,
    )
    paths = {route.path for route in app.routes}
    assert {'/v1/run-display', '/v1/run-events', '/v1/account-cleanup-operations',
            '/v1/lio/timeline', '/v2/lio/timeline', '/v3/lio/timeline',
            '/v2/trip-structured-list', '/v3/trip-structured-list'} <= paths


def test_lio_candidates_and_demo_candidates_support_empty_subjects_and_dynamic_roster_check():
    from cj_api.local_lio_memory import lio_candidates, pilot_write_configuration
    from cj_memory_jobs.codec import Unavailable
    from cj_memory_jobs.demo_candidates import DemoCandidates

    tpl = 'm4-synthetic-demo-template0001'
    dyn = 'm4-synthetic-demo-dynamic00001'
    sus = 'm4-synthetic-demo-suspend00001'
    typed = pilot_write_configuration(_sample_typed_config((tpl,)))
    db = _fake_roster_db({f'local:https://local.g2c.invalid:{dyn}'})

    # Legacy without roster_check still rejects empty frozenset.
    with pytest.raises(ValueError, match='explicit internal Demo subjects required'):
        DemoCandidates(SimpleNamespace(), frozenset())
    with pytest.raises(ValueError, match='explicit internal Demo subjects required'):
        DemoCandidates(SimpleNamespace(), frozenset(), roster_check='not-callable')

    # With roster_check: empty static subjects is allowed and dynamic active account passes _admitted_subject.
    candidates = lio_candidates(
        db, SimpleNamespace(), frozenset(), typed, scopes=frozenset(),
        roster_check=lambda s: s == dyn, template_subject=tpl,
    )
    assert candidates._admitted_subject(dyn) is True
    assert candidates._admitted_subject(sus) is False

    # Suspended/unknown subjects are rejected fail-closed in both _lookup and messages_with_candidates.
    sus_ctx = SimpleNamespace(principal=_principal(sus))
    with pytest.raises(Unavailable, match='Demo candidate scope unavailable'):
        candidates._lookup(sus_ctx, 'm1', 'r1')
    with pytest.raises(Unavailable, match='Demo candidate scope unavailable'):
        candidates.messages_with_candidates(sus_ctx, 'tok')


@pytest.mark.parametrize('empty_env_roster', [False, True])
def test_hk_runtime_app_full_composition_with_account_roster_on(tmp_path, monkeypatch, empty_env_roster):
    """End-to-end Runtime.app() assembly under CJ_ACCOUNT_ROSTER_ENABLED=on with zero mocked route registrars."""
    from fastapi.testclient import TestClient

    beta_a = 'm4-synthetic-beta-a'
    beta_b = 'm4-synthetic-beta-b'
    asm_zh = 'm4-synthetic-660-0123456789ab-zh'
    asm_en = 'm4-synthetic-660-0123456789ab-en'
    canary = 'm4-synthetic-demo-0123456789ab'
    dyn = 'm4-synthetic-demo-dynamic00001'
    sus = 'm4-synthetic-demo-suspend00001'

    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_BETA_DB_TARGET', 'hk-local')
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    monkeypatch.setenv('CJ_LOCAL_NEEDS_PROFILE', 'manual-v1')
    monkeypatch.setenv('CJ_BETA_CLEANUP_B64', 'A' * 44)
    monkeypatch.setenv(
        'CJ_SUPABASE_CLEANUP_URI',
        'postgresql://cj_local_cleanup:' + ('B' * 43) + '@/postgres?host=/run/g2c-pg&port=5432&sslmode=disable',
    )
    monkeypatch.setenv('CJ_ME_MEMORY_UPDATES', 'on')
    monkeypatch.setenv('CJ_LIO_TRIP_REMINDERS', '1')
    monkeypatch.setenv('CJ_BETA_DEMO_SUBJECTS_JSON', '[]' if empty_env_roster else json.dumps([canary]))
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length=None: b'k' * (length or 32))

    if empty_env_roster:
        invited = []
        subjects = frozenset()
        assembly = frozenset()
        demo = frozenset()
        typed_msg = frozenset()
        typed = _sample_typed_config((canary,))
    else:
        invited = [beta_a, beta_b, asm_zh, asm_en, canary]
        subjects = frozenset(invited)
        assembly = frozenset({asm_zh, asm_en})
        demo = frozenset({canary})
        typed_msg = frozenset({asm_zh, asm_en, canary})
        typed = _sample_typed_config((beta_a, asm_zh, asm_en, canary))

    auth_dir = _make_auth_dir(tmp_path, invited)
    active_scopes = {
        f'local:https://local.g2c.invalid:{canary}',
        f'local:https://local.g2c.invalid:{dyn}',
    }
    db = _fake_roster_db(active_scopes, supabase=True, account_roster=True)
    runtime = configuration.Runtime(
        auth_dir, db.run_context, tmp_path / 'run.json', [],
        typed_memory=typed, subjects=subjects, typed_message_subjects=typed_msg,
        assembly_subjects=assembly, demo_subjects=demo,
    )
    monkeypatch.setattr(runtime, 'database', lambda: db)

    # Real end-to-end assembly: create_local_app, lio_memory_factory, register_typed_routes,
    # register_local_needs_routes, register_local_manual_routes, register_local_structured_read_routes,
    # register_assembly_erasure, register_local_reminder_routes, register_demo_login all execute for real!
    app = runtime.app()
    db.booting[0] = False
    paths = {route.path for route in app.routes}
    expected_paths = {
        '/v1/messages', '/v1/run-display', '/v1/run-events',
        '/v1/demo-dialogue/messages',
        '/v1/lio/timeline', '/v2/lio/timeline', '/v3/lio/timeline', '/v4/lio/timeline',
        '/v1/lio/memory/actions', '/v1/lio/memory/consent', '/v1/lio/chat-review/consent',
        '/v2/memories', '/v3/memories', '/v4/me/memory-updates',
        '/v1/trip-needs-actions', '/v1/trip-manual-preparations', '/v1/trip-structured-list',
        '/v2/trip-structured-list', '/v3/trip-structured-list',
        '/v1/memory-erasures', '/v1/memory-erasure-progress',
        '/v1/account-cleanup-operations', '/v1/account-cleanup-preparations',
        '/v1/trip-reminders', '/v2/demo-session-renewals',
    }
    assert expected_paths <= paths

    # Verify admission boundaries on the live assembled routes via TestClient.
    client = TestClient(app)

    def _auth_headers(subject):
        return {'Authorization': 'Bearer ' + _sign_token(auth_dir, subject)}

    # Suspended/unregistered dynamic account is strictly denied (403) across scoped routes.
    sus_scope = f'local:https://local.g2c.invalid:{sus}'
    dyn_scope = f'local:https://local.g2c.invalid:{dyn}'
    beta_b_scope = f'local:https://local.g2c.invalid:{beta_b}'
    asm_zh_scope = f'local:https://local.g2c.invalid:{asm_zh}'

    db.reached_business.clear()
    assert client.get('/v1/lio/timeline', headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v4/lio/timeline', headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v2/memories', params={'limit': '10'}, headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v4/me/memory-updates', headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v1/memory-erasure-progress', params={'action_id': 'act-1'}, headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v1/account-cleanup-preparations', params={'action_id': 'act-1'}, headers=_auth_headers(sus)).status_code == 403
    assert client.get('/v1/trip-structured-list', headers=_auth_headers(sus)).status_code == 503
    assert client.get('/v2/trip-structured-list', headers=_auth_headers(sus)).status_code == 503
    assert client.get('/v3/trip-structured-list', headers=_auth_headers(sus)).status_code == 503
    assert client.get('/v1/trip-reminders', params={'trip_id': 't1', 'kinds': 'booking_release'}, headers=_auth_headers(sus)).status_code == 503
    assert sus_scope not in db.reached_business

    # Dynamic active cj_account passes admission (reaches stub DB -> 503, never 403 ACCESS_DENIED) on ALL routes,
    # including typed memory (/v2/memories, /v4/me/memory-updates), trip structured/calendar/rich/reminders,
    # erasure, account cleanup, and Lio timelines.
    db.reached_business.clear()
    assert client.get('/v1/lio/timeline', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v4/lio/timeline', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v2/memories', params={'limit': '10'}, headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v4/me/memory-updates', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v1/memory-erasure-progress', params={'action_id': 'act-1'}, headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v1/account-cleanup-preparations', params={'action_id': 'act-1'}, headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v1/trip-structured-list', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v2/trip-structured-list', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v3/trip-structured-list', headers=_auth_headers(dyn)).status_code == 503
    assert client.get('/v1/trip-reminders', params={'trip_id': 't1', 'kinds': 'booking_release'}, headers=_auth_headers(dyn)).status_code == 503
    assert db.reached_business.count(dyn_scope) >= 9

    if not empty_env_roster:
        # Zero permission widening: non-planning beta_b in invited.json stays DENIED on scoped routes
        # and typed memory (MemorySourceRejected before DB query, never inherits template_subject).
        db.reached_business.clear()
        assert client.get('/v1/lio/timeline', headers=_auth_headers(beta_b)).status_code == 403
        assert client.get('/v4/lio/timeline', headers=_auth_headers(beta_b)).status_code == 403
        assert client.get('/v2/memories', params={'limit': '10'}, headers=_auth_headers(beta_b)).status_code == 503
        assert client.get('/v4/me/memory-updates', headers=_auth_headers(beta_b)).status_code == 503
        assert client.get('/v1/memory-erasure-progress', params={'action_id': 'act-1'}, headers=_auth_headers(beta_b)).status_code == 403
        assert client.get('/v1/account-cleanup-preparations', params={'action_id': 'act-1'}, headers=_auth_headers(beta_b)).status_code == 403
        assert client.get('/v1/trip-structured-list', headers=_auth_headers(beta_b)).status_code == 503
        assert client.get('/v2/trip-structured-list', headers=_auth_headers(beta_b)).status_code == 503
        assert client.get('/v3/trip-structured-list', headers=_auth_headers(beta_b)).status_code == 503
        assert client.get('/v1/trip-reminders', params={'trip_id': 't1', 'kinds': 'booking_release'}, headers=_auth_headers(beta_b)).status_code == 503
        assert beta_b_scope not in db.reached_business

        # Assembly subject stays DENIED on demo-only Lio/calendar/rich/reminder routes, while admitted on planning/erasure routes.
        db.reached_business.clear()
        assert client.get('/v1/lio/timeline', headers=_auth_headers(asm_zh)).status_code == 403
        assert client.get('/v4/lio/timeline', headers=_auth_headers(asm_zh)).status_code == 403
        assert client.get('/v2/trip-structured-list', headers=_auth_headers(asm_zh)).status_code == 503
        assert client.get('/v3/trip-structured-list', headers=_auth_headers(asm_zh)).status_code == 503
        assert client.get('/v1/trip-reminders', params={'trip_id': 't1', 'kinds': 'booking_release'}, headers=_auth_headers(asm_zh)).status_code == 503
        assert asm_zh_scope not in db.reached_business
        assert client.get('/v1/trip-structured-list', headers=_auth_headers(asm_zh)).status_code == 503
        assert client.get('/v1/memory-erasure-progress', params={'action_id': 'act-1'}, headers=_auth_headers(asm_zh)).status_code == 503
        assert client.get('/v1/account-cleanup-preparations', params={'action_id': 'act-1'}, headers=_auth_headers(asm_zh)).status_code == 503
        assert db.reached_business.count(asm_zh_scope) >= 2


def test_demo_login_renew_admits_dynamic_account_only_when_roster_enabled(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import time
    from deploy.hk import demo_login, formal_signin

    canary = 'm4-synthetic-demo-0123456789ab'
    dyn = 'm4-synthetic-demo-dynamic00001'
    sus = 'm4-synthetic-demo-suspend00001'
    auth_dir = _make_auth_dir(tmp_path, [canary])
    active_scopes = {f'local:https://local.g2c.invalid:{dyn}'}
    future_exp = int(time.time()) + 86400 * 30

    class _RenewConn:
        def __init__(self, scope):
            self._scope = scope

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, args=()):
            if 'FROM public.cj_account' in sql:
                return SimpleNamespace(fetchone=lambda: (1,) if self._scope in active_scopes else None)
            if 'demo_invite_digest' in sql:
                return SimpleNamespace(fetchone=lambda: (None, future_exp, 0) if self._scope in active_scopes else None)
            raise AssertionError(f'unexpected sql: {sql}')

    @contextmanager
    def _connect(scope):
        yield _RenewConn(scope)

    runtime = SimpleNamespace(
        auth=auth_dir,
        demo_subjects=frozenset({canary}),
        database=lambda: SimpleNamespace(connect=_connect),
    )
    formal = SimpleNamespace(account_active=lambda scope: scope in active_scopes)
    dyn_token = _sign_token(auth_dir, dyn)
    sus_token = _sign_token(auth_dir, sus)

    # Off: dynamic account not in invited.json is refused.
    monkeypatch.setenv('CJ_ENV', 'local')
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'off')
    assert demo_login.renew(runtime, dyn_token, formal=formal) is None

    # On: dynamic active account renews cleanly; suspended account is refused.
    monkeypatch.setenv('CJ_ACCOUNT_ROSTER_ENABLED', 'on')
    renewed = demo_login.renew(runtime, dyn_token, formal=formal)
    assert renewed is not None
    assert renewed['version'] == formal_signin.SESSION_VERSION
    assert renewed['subject'] == dyn
    assert demo_login.renew(runtime, sus_token, formal=formal) is None
