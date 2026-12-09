"""The pre-cutover probe runs inside the old image, so it must carry the old source's modules (S21, 12-08).

S21 failed because the probe took plugin_roster from the new source: since #2565 it imports SIGNIN_POOL_SUBJECTS
from deploy.hk.configuration, which the old image's configuration (d3258b21) lacks."""
import ast
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'deploy' / 'release-tools' / 's-build52-pre-cutover-preflight.py'


def _calls(name):
    tree = ast.parse(TOOL.read_text())
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name]


def test_a_newer_module_fails_against_an_old_configuration(monkeypatch):
    """The failure the fix avoids: this source's plugin_roster, loaded the way the probe loads modules, into an image
    whose configuration predates SIGNIN_POOL_SUBJECTS."""
    old_configuration = types.ModuleType('deploy.hk.configuration')
    for name in ('ECB_INTERNAL_SUBJECTS', 'HOTEL_INTERNAL_SUBJECTS', 'MENU_INTERNAL_SUBJECTS',
                 'METRO_NEARBY_INTERNAL_SUBJECTS', 'NEARBY_INTERNAL_SUBJECTS', 'ROADBOOK_INTERNAL_SUBJECTS',
                 'TAXI_INTERNAL_SUBJECTS', 'TRANSIT_INTERNAL_SUBJECTS', 'TRANSLATION_INTERNAL_SUBJECTS'):
        setattr(old_configuration, name, name)
    monkeypatch.setitem(sys.modules, 'deploy.hk.configuration', old_configuration)
    module = types.ModuleType('deploy.hk.plugin_roster')
    monkeypatch.setitem(sys.modules, 'deploy.hk.plugin_roster', module)
    source = (ROOT / 'deploy' / 'hk' / 'plugin_roster.py').read_text()
    with pytest.raises(ImportError, match='SIGNIN_POOL_SUBJECTS'):
        exec(compile(source, 'deploy.hk.plugin_roster', 'exec'), module.__dict__)


def test_probe_modules_and_smoke_come_from_the_previous_source():
    calls = _calls('reviewed_source')
    assert len(calls) == 2
    assert all(isinstance(call.args[0], ast.Name) and call.args[0].id == 'old' for call in calls)


def test_previous_source_is_pinned_to_the_gate_and_read_from_git_not_the_worktree():
    source = TOOL.read_text()
    assert "old,image=gate['previous_source'],gate['previous_image_id']" in source
    assert "probe['ROLES'],old,image,program]" in source
    assert "subprocess.check_output(['git','show',source+':deploy/hk/'+name+'.py'],timeout=20)" in source
