"""#2617: the two Build 52 translation scripts can no longer run (their roster check has no formal pool), while
the release smokes keep borrowing LOGIN, login() and SAMPLES from build52-quick-translation.py."""
from pathlib import Path
import os
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / 'deploy/release-tools'
SCRIPTS = ('build52-quick-translation.py', 'build52-quick-translation-worker.py')


@pytest.mark.parametrize('name', SCRIPTS)
def test_running_the_script_stops_at_once_with_the_notice(name, tmp_path):
    envelope = tmp_path / 'envelope.json'   # would be read by the old entry; must stay untouched
    env = dict(os.environ, G2C_RELEASE_STATE=str(tmp_path / 'state'))
    result = subprocess.run([sys.executable, str(TOOLS / name), str(envelope)], capture_output=True, text=True,
                            timeout=60, env=env, cwd=tmp_path)
    assert result.returncode == 1 and result.stdout == ''
    assert 'deprecated (#2617)' in result.stderr and 'translation_login.py' in result.stderr
    assert not envelope.exists() and not (tmp_path / 'state').exists()


@pytest.mark.parametrize('name', SCRIPTS)
def test_main_called_through_runpy_also_stops(name):
    module = runpy.run_path(str(TOOLS / name))
    with pytest.raises(SystemExit) as stopped:
        module['main']()
    assert 'deprecated (#2617)' in str(stopped.value.code)


def test_the_borrowed_login_pieces_are_unchanged():
    module = runpy.run_path(str(TOOLS / 'build52-quick-translation.py'))
    assert callable(module['login']) and module['LOGIN'].count('configured_plugin_subjects') == 2
    assert module['SAMPLES'].name == 'A1124-198-shortcode-samples-20261117'
