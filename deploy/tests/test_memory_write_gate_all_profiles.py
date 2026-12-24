"""#2401: HK API wraps every typed memory profile with the sensitive/form write gate and fails closed."""
from contextlib import nullcontext
import json
import logging
from types import SimpleNamespace

from fastapi import FastAPI
import pytest

from cj_api import local_lio_memory
from cj_api.local_lio_memory import require_pilot_write_configuration, unwrapped_memory_profiles
from cj_memory import typed_api
from cj_memory.domain import Unavailable
from cj_memory.epoch_projection import CurrentScopeEpochReader
from cj_memory.typed_local import TypedConfiguration
from cj_memory_management.edit import approve_edit
from cj_trip import local_manual_app, local_needs_app, local_reminder_read, local_structured_read
from deploy.hk import configuration, demo_login


DEMO = 'm4-synthetic-demo-0123456789ab'
INTERNAL = 'm4-synthetic-660-0123456789ab-zh'
FORMAL = 'm4-synthetic-beta-formal000001'


def _typed_config(subjects):
    profile = dict(
        subjects=['self'],
        extents=['long_term'],
        context_ids=[],
        slots={
            'travel.pace': dict(kind='preference', collection_allowed=True, semantic_resolved=True),
            'diet.spicy': dict(kind='preference', collection_allowed=True, semantic_resolved=True),
        },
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


def _build_runtime(tmp_path, monkeypatch, *, demo, typed_profiles, register_routes):
    typed = _typed_config(typed_profiles)
    connection = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: None))
    database = SimpleNamespace(connect=lambda scope: nullcontext(connection), travel_profile=lambda scope: True)
    demo_set = frozenset(demo)
    runtime = configuration.Runtime(
        tmp_path,
        object(),
        tmp_path / 'unused-context',
        [],
        typed_memory=typed,
        subjects=demo_set | frozenset(typed_profiles),
        typed_message_subjects=demo_set,
        demo_subjects=demo_set,
    )
    monkeypatch.setattr(runtime, 'database', lambda: database)
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'x' * length)
    monkeypatch.setenv('CJ_LOCAL_NEEDS_PROFILE', 'manual-v1')
    monkeypatch.setattr(configuration, 'assembly_cleanup', lambda db: None)
    monkeypatch.setattr(configuration, 'register_assembly_erasure', lambda *args: None)
    monkeypatch.setattr(typed_api, 'register_typed_routes', register_routes)
    for module, name in (
        (local_needs_app, 'register_local_needs_routes'),
        (local_manual_app, 'register_local_manual_routes'),
        (local_structured_read, 'register_local_structured_read_routes'),
        (demo_login, 'register_demo_login'),
        (local_reminder_read, 'register_local_reminder_routes'),
    ):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(CurrentScopeEpochReader, 'for_api', lambda db, policy: None)
    monkeypatch.setattr(configuration, 'create_local_app', lambda **kwargs: FastAPI())
    return runtime


@pytest.mark.parametrize('demo,typed_profiles', [
    (set(), (INTERNAL, FORMAL)),
    ({DEMO}, (DEMO, INTERNAL, FORMAL)),
])
def test_runtime_app_wraps_every_typed_profile_and_rejects_sensitive_writes(
    tmp_path, monkeypatch, caplog, demo, typed_profiles
):
    registered = []
    runtime = _build_runtime(
        tmp_path,
        monkeypatch,
        demo=demo,
        typed_profiles=typed_profiles,
        register_routes=lambda app, **kwargs: registered.append(kwargs['configuration']),
    )
    with caplog.at_level(logging.INFO, logger='cj_usage.audit'):
        runtime.app()
    (cfg,) = registered
    assert unwrapped_memory_profiles(cfg) == frozenset()
    assert require_pilot_write_configuration(cfg) is cfg

    for subject in typed_profiles:
        policy = cfg.policy(subject)
        assert policy.evaluate(
            SimpleNamespace(slot='travel.pace', text='I prefer a slow pace.', kind='preference',
                            subject='self', extent='long_term'),
            b'',
        ) is True
        for slot, text in (
            ('travel.pace', '我有哮喘，喜欢慢节奏旅行'),
            ('travel.pace', 'I prefer a slow pace because I have asthma.'),
            ('travel.pace', '我是穆斯林，喜欢慢节奏旅行'),
            ('diet.spicy', 'I am Muslim and only eat halal food'),
            ('diet.spicy', 'I am Catholic and fast during Ramadan'),
        ):
            command = SimpleNamespace(slot=slot, text=text, kind='preference', subject='self', extent='long_term')
            with pytest.raises(Unavailable):
                policy.evaluate(command, b'')
            with pytest.raises(Unavailable):
                approve_edit(policy, command, b'edit-raw')

    audit_lines = [record.getMessage() for record in caplog.records
                   if record.name == 'cj_usage.audit' and 'TYPED_MEMORY_WRITE_GATE_ENFORCED' in record.getMessage()]
    assert audit_lines == [f'TYPED_MEMORY_WRITE_GATE_ENFORCED profiles={len(typed_profiles)} unwrapped=0']
    for subject in typed_profiles:
        assert subject not in audit_lines[0]


@pytest.mark.parametrize('demo,typed_profiles,partial_subjects,expected_unwrapped', [
    (set(), (INTERNAL, FORMAL), (), 2),
    ({DEMO}, (DEMO, INTERNAL, FORMAL), (), 3),
    ({DEMO}, (DEMO, INTERNAL, FORMAL), (DEMO,), 2),
])
def test_runtime_app_fails_closed_when_any_typed_profile_is_unwrapped(
    tmp_path, monkeypatch, demo, typed_profiles, partial_subjects, expected_unwrapped
):
    from dataclasses import replace
    from types import MappingProxyType
    from cj_api.local_lio_memory import _PilotMemoryProfile

    registered = []
    runtime = _build_runtime(
        tmp_path,
        monkeypatch,
        demo=demo,
        typed_profiles=typed_profiles,
        register_routes=lambda app, **kwargs: registered.append(kwargs['configuration']),
    )

    def buggy_partial_wrap(cfg, subjects=None):
        profiles = dict(cfg.collection.profiles)
        for subject in partial_subjects:
            p = profiles[subject]
            profiles[subject] = _PilotMemoryProfile(p.subjects, p.slots, p.extents, p.context_ids, p.expires_at)
        return replace(cfg, collection=replace(cfg.collection, profiles=MappingProxyType(profiles)))

    # Simulate a regression leaving all or only non-demo profiles unwrapped.
    monkeypatch.setattr(local_lio_memory, 'pilot_write_configuration', buggy_partial_wrap)
    with pytest.raises(ValueError, match=r'^unwrapped_typed_memory_profiles:' + str(expected_unwrapped) + r'$') as exc:
        runtime.app()
    assert not registered
    for subject in typed_profiles:
        assert subject not in str(exc.value)
