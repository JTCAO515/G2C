"""The pre-cutover probe runs inside the old image, so it must carry the old source's modules (S21, 12-08)."""
import ast
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / 'release-tools' / 's-build52-pre-cutover-preflight.py'


def _calls(name):
    tree = ast.parse(TOOL.read_text())
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name]


def test_probe_modules_and_smoke_come_from_the_previous_source():
    calls = _calls('reviewed_source')
    assert len(calls) == 2
    assert all(isinstance(call.args[0], ast.Name) and call.args[0].id == 'old' for call in calls)


def test_previous_source_and_image_are_the_ones_the_probe_runs_in():
    source = TOOL.read_text()
    assert "old,image=gate['previous_source'],gate['previous_image_id']" in source
    assert "probe['ROLES'],old,image,program]" in source
