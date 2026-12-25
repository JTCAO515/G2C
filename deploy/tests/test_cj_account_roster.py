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
