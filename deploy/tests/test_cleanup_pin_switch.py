"""#3031: CJ_CLEANUP_PIN_DESCRIPTIVE_DRIFT is registered for the api only and is off unless it says 'on'."""
import base64
import os
from unittest.mock import patch

import pytest

from deploy.hk import configuration, hot_switches

NAME = 'CJ_CLEANUP_PIN_DESCRIPTIVE_DRIFT'


def assembled(value):
    environment = {
        'CJ_BETA_CLEANUP_B64': base64.b64encode(b'k' * 32).decode(),
        'CJ_SUPABASE_CLEANUP_URI': 'fixture-only',
        'CJ_SUPABASE_CA_FILE': '/fixture-only',
    }
    if value is not None:
        environment[NAME] = value
    with patch.dict(os.environ, environment, clear=True), \
         patch.object(configuration, 'local_database_target', return_value=False):
        return configuration.assembly_cleanup(object()).configuration


@pytest.mark.parametrize('value,expected', [(None, 'off'), ('off', 'off'), ('on', 'on')])
def test_assembly_passes_the_switch(value, expected):
    assert assembled(value).pin_descriptive_drift == expected


@pytest.mark.parametrize('value', ['', '1', 'true', 'ON', ' on'])
def test_other_values_refused(value):
    with pytest.raises(ValueError, match='explicit_cleanup_pin_descriptive_drift_on_or_off_required'):
        assembled(value)


def environment_file(tmp_path, role, extra):
    path = tmp_path / (role + '.env')
    path.write_text(''.join(n + '=fixture-only\n' for n in sorted(configuration.SECRET_FILES[role][role])) + extra)
    path.chmod(0o600)


def test_api_file_may_carry_it(tmp_path):
    environment_file(tmp_path, 'api', NAME + '=on\n')
    with patch.dict(os.environ, {}, clear=True):
        configuration.load_secret_environment('api', root=tmp_path)
        assert os.environ[NAME] == 'on'


def test_absent_stays_absent(tmp_path):
    environment_file(tmp_path, 'api', '')
    with patch.dict(os.environ, {}, clear=True):
        configuration.load_secret_environment('api', root=tmp_path)
        assert NAME not in os.environ


def test_container_environment_copy_refused(tmp_path):
    environment_file(tmp_path, 'api', '')
    with patch.dict(os.environ, {NAME: 'on'}, clear=True), \
         pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
        configuration.load_secret_environment('api', root=tmp_path)


def test_worker_file_refused(tmp_path):
    environment_file(tmp_path, 'worker', NAME + '=on\n')
    with patch.dict(os.environ, {}, clear=True), \
         pytest.raises(ValueError, match='explicit_secret_environment_fields_required'):
        configuration.load_secret_environment('worker', root=tmp_path)


def test_not_hot_not_shared():
    assert NAME not in hot_switches.KNOWN
    assert NAME not in configuration.COMMON_ENV_NAMES
    assert NAME not in configuration.LIO_SWITCHES | configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER
