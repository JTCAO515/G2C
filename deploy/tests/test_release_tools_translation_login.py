"""#2612: every release smoke that signs in through the translation roster uses the one shared LOGIN rewrite,
which passes the formal pool (behaviour is tested in test_release_tools_s55_quota.py)."""
import ast
from pathlib import Path
import runpy

import pytest


TOOLS = Path(__file__).resolve().parents[2] / 'deploy/release-tools'
SHARED = runpy.run_path(str(TOOLS / 'translation_login.py'))['login_code']
USERS = ('s-build52-quick.py', 's55-smoke.py', 's60-lio-smoke.py', 's63-tripfacts-smoke.py', 's65-content-smoke.py',
         's-build53-batch-smoke.py', 's-build53-batch-smoke-late.py')


@pytest.mark.parametrize('name', USERS)
def test_tool_rewrites_login_only_through_the_shared_code(name):
    text = (TOOLS / name).read_text()
    ast.parse(text)
    assert "'translation_login.py'" in text and "['login_code']" in text
    assert ".replace('configured_plugin_subjects'" not in text and "consent=True" not in text


def test_no_other_tool_still_rewrites_login_by_hand():
    by_hand = sorted(path.name for path in TOOLS.glob('*.py') if path.name != 'translation_login.py'
                     and ".replace('configured_plugin_subjects','configured_translation_subjects')" in path.read_text())
    assert by_hand == []


def test_s55_uses_the_shared_function():
    assert runpy.run_path(str(TOOLS / 's55-smoke.py'))['login_code'].__code__.co_filename.endswith('translation_login.py')
    assert SHARED.__code__.co_filename.endswith('translation_login.py')
