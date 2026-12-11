"""#2846 (A-2): CJ_LIO_TRIP_REMINDERS is registered only (absent = off), read by the api, and the reminder read is
mounted for the demo roster only. Nothing here reaches Hong Kong."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

from deploy.hk import configuration, hot_switches
from cj_trip import local_reminder_read

NAME = 'CJ_LIO_TRIP_REMINDERS'


@pytest.mark.parametrize('name,switch', [(NAME, 'SWITCH'), ('CJ_LIO_TRIP_WEATHER_ALERTS', 'WEATHER_SWITCH'),
                                         ('CJ_LIO_TRIP_LAST_SERVICE', 'LAST_SERVICE_SWITCH'),
                                         ('CJ_LIO_TRIP_REMINDER_TEXT', 'TEXT_SWITCH')])
def test_registered_hot_for_the_api_and_not_set_in_common_env(name, switch):
    assert name == getattr(local_reminder_read, switch)
    assert name in configuration.LIO_SWITCHES and name not in configuration.COMMON_ENV_NAMES
    assert name not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER
    assert name in hot_switches.HOT['api'] and name not in hot_switches.STRUCTURAL


@pytest.mark.parametrize('demo', [True, False])
def test_mounted_for_the_demo_roster_only(tmp_path, monkeypatch, demo):
    from cj_memory.epoch_projection import CurrentScopeEpochReader
    from cj_memory import typed_api
    from cj_api import local_lio_memory
    from cj_trip import local_needs_app, local_manual_app, local_structured_read
    from deploy.hk import demo_login
    who = 'm4-synthetic-demo-0123456789ab'
    subjects = frozenset({who}) if demo else frozenset()
    connection = SimpleNamespace(execute=lambda *args: SimpleNamespace(fetchone=lambda: None))
    database = SimpleNamespace(connect=lambda scope: nullcontext(connection), travel_profile=lambda scope: True)
    runtime = configuration.Runtime(tmp_path, object(), tmp_path / 'unused-context', [], typed_memory=None,
        subjects=subjects, typed_message_subjects=subjects, demo_subjects=subjects)
    monkeypatch.setattr(runtime, 'database', lambda: database)
    monkeypatch.setattr(configuration, 'decoded', lambda name, *, length: b'x' * length)
    monkeypatch.setenv('CJ_LOCAL_NEEDS_PROFILE', 'manual-v1')
    monkeypatch.setattr(configuration, 'assembly_cleanup', lambda db: None)
    monkeypatch.setattr(configuration, 'register_assembly_erasure', lambda *args: None)
    for module, name in ((typed_api, 'register_typed_routes'), (local_needs_app, 'register_local_needs_routes'),
                         (local_manual_app, 'register_local_manual_routes'),
                         (local_structured_read, 'register_local_structured_read_routes'),
                         (demo_login, 'register_demo_login')):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(CurrentScopeEpochReader, 'for_api', lambda db, policy: None)
    monkeypatch.setattr(local_lio_memory, 'lio_candidates', lambda *args, **kwargs: None)
    mounted = []
    monkeypatch.setattr(local_reminder_read, 'register_local_reminder_routes',
                        lambda app, **kwargs: mounted.append(kwargs))
    monkeypatch.setattr(configuration, 'create_local_app', lambda **kwargs: FastAPI())
    runtime.app()
    if demo:
        (kwargs,) = mounted
        assert kwargs['selected_subjects'] == subjects and kwargs['database'] is database
        assert kwargs['auth_dir'] == runtime.auth
    else:
        assert mounted == []
