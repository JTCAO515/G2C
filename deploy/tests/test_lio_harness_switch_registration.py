"""#2687 box 4: every switch name of the new Lio chain, through the real env loader.

The names are read from cj_api.lio_harness.switch, so a switch added there without its registration fails here. The
worker is the only reader: worker.env is where a value goes (s-worker-flag.sh writes it), no name may be a common.env
name, and a value that arrives through the container environment (which is what common.env becomes) stops the process.
LIO_SWITCHES itself is accepted in api.env as well, by design (test_hk_boundaries); this file does not change that.
"""
import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from cj_api.lio_harness import switch
from deploy.hk import configuration

PREFIX = 'CJ_LIO_HARNESS'
NAMES = sorted(value for key, value in vars(switch).items()
               if key.isupper() and type(value) is str and value.startswith(PREFIX))


def _load(tmp_path, extra='', environ=None):
    path = tmp_path/'worker.env'
    base = ''.join(name+'=fixture-only\n' for name in sorted(configuration.SECRET_FILES['worker']['worker']))
    path.write_text(base+extra)
    path.chmod(0o600)
    with patch.dict(os.environ, environ or {}, clear=True):
        configuration.load_secret_environment('worker', root=tmp_path)
        return {name: value for name, value in os.environ.items() if name.startswith(PREFIX)}


def test_the_switch_module_and_the_registration_name_the_same_keys():
    assert {switch.SWITCH, switch.SUBJECTS} <= set(NAMES)
    assert set(NAMES) == {name for name in configuration.LIO_SWITCHES if name.startswith(PREFIX)}


@pytest.mark.parametrize('name', NAMES)
def test_not_a_common_env_name(name):
    assert name not in configuration.COMMON_ENV_NAMES
    assert name not in configuration.PERF_SWITCHES_API | configuration.PERF_SWITCHES_WORKER


@pytest.mark.parametrize('name', NAMES)
def test_worker_env_carries_it_into_the_worker(tmp_path, name):
    assert _load(tmp_path, name+'=1\n') == {name: '1'}


def test_absent_from_worker_env_stays_absent(tmp_path):
    assert _load(tmp_path) == {}


@pytest.mark.parametrize('name', NAMES)
def test_a_value_from_the_container_environment_is_refused(tmp_path, name):
    with pytest.raises(ValueError, match='persistent_container_secret_environment_refused'):
        _load(tmp_path, environ={name: '1'})


def test_an_unregistered_name_of_the_chain_is_refused(tmp_path):
    with pytest.raises(ValueError, match='explicit_secret_environment_fields_required'):
        _load(tmp_path, PREFIX+'_NOT_REGISTERED=1\n')


def test_the_chain_reads_no_switch_outside_the_switch_module():
    root = Path(switch.__file__).resolve().parents[1]
    files = [*root.joinpath('lio_harness').glob('*.py'), *root.glob('lio_harness_*.py')]
    named = set()
    for file in files:
        named |= set(re.findall(r"""['"](CJ_LIO_HARNESS[A-Z0-9_]*)['"]""", file.read_text()))
    assert named == set(NAMES)
