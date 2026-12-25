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
