"""Me Memory update time belongs only to the typed API process."""
import os
from unittest.mock import patch

import pytest
from deploy.hk import configuration as cfg

KEY = 'CJ_ME_MEMORY_UPDATES'


def test_me_memory_updates_registration(tmp_path):
    assert KEY not in cfg.LIO_SWITCHES | cfg.COMMON_ENV_NAMES
    for role, files in cfg.SECRET_FILES.items():
        for file, keys in files.items():
            assert KEY not in keys
            path = tmp_path / (file + '.env')
            path.write_text(''.join(name + '=fixture-only\n' for name in sorted(keys)))
            path.chmod(0o600)
        with patch.dict(os.environ, {}, clear=True):
            cfg.load_secret_environment(role, root=tmp_path)
            assert KEY not in os.environ
        for file in files:
            path = tmp_path / (file + '.env')
            base = path.read_text()
            path.write_text(base + KEY + '=on\n')
            with patch.dict(os.environ, {}, clear=True):
                if role == 'api' and file == 'api':
                    cfg.load_secret_environment(role, root=tmp_path)
                    assert os.environ[KEY] == 'on'
                else:
                    with pytest.raises(ValueError, match='explicit_secret_environment_fields'):
                        cfg.load_secret_environment(role, root=tmp_path)
            path.write_text(base)


def test_me_memory_updates_no_duplicate_or_container_override(tmp_path):
    path = tmp_path / 'api.env'
    base = ''.join(name + '=fixture-only\n' for name in sorted(cfg.SECRET_FILES['api']['api']))
    path.write_text(base + KEY + '=off\n')
    path.chmod(0o600)
    with patch.dict(os.environ, {}, clear=True):
        cfg.load_secret_environment('api', root=tmp_path)
        assert os.environ[KEY] == 'off'
    with patch.dict(os.environ, {KEY:'on'}, clear=True), pytest.raises(ValueError, match='persistent_container'):
        cfg.load_secret_environment('api', root=tmp_path)
    path.write_text(base + KEY + '=on\n' + KEY + '=off\n')
    with patch.dict(os.environ, {}, clear=True), pytest.raises(ValueError, match='explicit_secret_environment_fields'):
        cfg.load_secret_environment('api', root=tmp_path)
