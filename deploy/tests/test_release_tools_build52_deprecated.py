"""#2617: the two Build 52 translation scripts can no longer run (their roster check has no formal pool), while
the release smokes keep borrowing LOGIN, login() and SAMPLES from build52-quick-translation.py."""
from hashlib import sha256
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
    envelope = tmp_path / 'envelope.json'   # a readable private envelope: the old entry would read it and go on
    envelope.write_bytes(b'{}')
    envelope.chmod(0o600)
    env = dict(os.environ, G2C_RELEASE_STATE=str(tmp_path / 'state'))
    result = subprocess.run([sys.executable, str(TOOLS / name), str(envelope)], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert result.returncode == 1 and result.stdout == ''   # no UNKNOWN line: the old handler never ran
    assert 'deprecated (#2617)' in result.stderr and 'translation_login.py' in result.stderr
    assert envelope.read_bytes() == b'{}' and not (tmp_path / 'state').exists()


@pytest.mark.parametrize('name', SCRIPTS)
def test_main_called_through_runpy_also_stops(name):
    module = runpy.run_path(str(TOOLS / name))
    with pytest.raises(SystemExit) as stopped:
        module['main']()
    assert 'deprecated (#2617)' in str(stopped.value.code)


LOGIN_SHA256 = 'c12aeb3ade77bfd9f89c29bd283d4b29688686b82264eb17f46692bc23d1820d'   # LOGIN as of 1ac4639a: the smokes and the cut-over probe rewrite exactly this text


def test_the_borrowed_login_pieces_are_unchanged():
    module = runpy.run_path(str(TOOLS / 'build52-quick-translation.py'))
    assert callable(module['login']) and sha256(module['LOGIN'].encode()).hexdigest() == LOGIN_SHA256
    assert module['LOGIN'].count('configured_plugin_subjects') == 2 and module['LOGIN'].count("invite_code=packet['code']))") == 1
    assert module['SAMPLES'].name == 'A1124-198-shortcode-samples-20261117'
