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


def login_assignments(tree):
    """Every `<x>.__globals__['LOGIN'] = <value>` in the tool, as (value source)."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                    and target.slice.value == 'LOGIN' and isinstance(target.value, ast.Attribute)
                    and target.value.attr == '__globals__'):
                found.append(ast.unparse(node.value))
    return found


@pytest.mark.parametrize('name', USERS)
def test_tool_rewrites_login_only_through_the_shared_code(name):
    text = (TOOLS / name).read_text()
    tree = ast.parse(text)
    (value,) = login_assignments(tree)
    assert "translation_login.py'))['login_code'](" in value or value.startswith('login_code(')
    if value.startswith('login_code('):   # s55 binds the shared function at module level
        assert "login_code = runpy.run_path(str(CODE / 'translation_login.py'))['login_code']" in text
    assert "__globals__['LOGIN']" in value


# The original LOGIN itself, and the cut-over probe that deletes its roster check outright, are the only other
# files that may carry the sign-in body; a tool that rewrites it by hand (with any spelling) carries one of these.
BODY_MARKS = ("invite_code=packet['code']))", 'consent=True')
MAY_CARRY = {'translation_login.py', 'build52-quick-translation.py', 's-build52-pre-cutover-preflight.py'}


def test_no_other_tool_still_rewrites_login_by_hand():
    by_hand = sorted(path.name for path in TOOLS.glob('*.py') if path.name not in MAY_CARRY
                     and any(mark in path.read_text() for mark in BODY_MARKS))
    assert by_hand == []


def test_s55_uses_the_shared_function():
    assert runpy.run_path(str(TOOLS / 's55-smoke.py'))['login_code'].__code__.co_filename.endswith('translation_login.py')
    assert SHARED.__code__.co_filename.endswith('translation_login.py')
