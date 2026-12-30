"""Automated compliance gate blocking any re-introduction of Anthropic/Claude dependencies or SDK usage.

Enforces Audit #9 / §4.3 pre-launch redline (fail-closed, zero network):
  1. `pyproject.toml` MUST NOT declare `anthropic` in `[project].dependencies`,
     `[project].optional-dependencies`, `[dependency-groups]`, or `[build-system].requires`.
  2. `uv.lock` MUST NOT resolve or pin any `anthropic` package.
  3. Active Python modules under `backend/` (non-test) and `eval/multiturn/judge.py`,
     `eval/multiturn/__main__.py`, `eval/lio_entry_judge.py` MUST NOT import the `anthropic` SDK
     or expose active Claude/Anthropic judge paths or `g2c-anthropic-eval` keychain entries.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT_PATH = ROOT / 'pyproject.toml'
UV_LOCK_PATH = ROOT / 'uv.lock'

_FORBIDDEN_PKG_RE = re.compile(r'^\s*anthropic(?:$|[\s<>=!~;\[])', re.IGNORECASE)
_LOCK_ANTHROPIC_RE = re.compile(r'(?m)^\s*name\s*=\s*["\']anthropic["\']\s*$')

_EVAL_JUDGE_FILES: tuple[str, ...] = (
    'eval/multiturn/judge.py',
    'eval/multiturn/__main__.py',
    'eval/lio_entry_judge.py',
)


def _iter_declared_requirements(pyproject_data: dict) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    project = pyproject_data.get('project') or {}
    for dep in project.get('dependencies') or ():
        found.append(('project.dependencies', str(dep)))
    for group_name, deps in (project.get('optional-dependencies') or {}).items():
        for dep in deps or ():
            found.append((f'project.optional-dependencies.{group_name}', str(dep)))
    for group_name, deps in (pyproject_data.get('dependency-groups') or {}).items():
        for dep in deps or ():
            if isinstance(dep, str):
                found.append((f'dependency-groups.{group_name}', dep))
    for req in (pyproject_data.get('build-system') or {}).get('requires') or ():
        found.append(('build-system.requires', str(req)))
    return found


def _is_anthropic_module_name(name: str) -> bool:
    clean = name.strip().lower()
    return clean == 'anthropic' or clean.startswith('anthropic.')


def _has_anthropic_import(source: str, filename: str) -> list[str]:
    tree = ast.parse(source, filename=filename)
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_anthropic_module_name(alias.name):
                    hits.append(f'{filename}:{node.lineno}: import {alias.name}')
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            if _is_anthropic_module_name(mod):
                hits.append(f'{filename}:{node.lineno}: from {mod} import ...')
        elif isinstance(node, ast.Call):
            fn = node.func
            is_dyn_import = (
                (isinstance(fn, ast.Name) and fn.id in ('__import__', 'import_module'))
                or (isinstance(fn, ast.Attribute) and fn.attr == 'import_module')
            )
            if is_dyn_import:
                first_arg = node.args[0] if node.args else next(
                    (kw.value for kw in node.keywords if kw.arg == 'name'),
                    None,
                )
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    if _is_anthropic_module_name(first_arg.value):
                        hits.append(f'{filename}:{node.lineno}: dynamic import {first_arg.value!r}')
    return hits


def test_pyproject_forbids_anthropic_dependency():
    data = tomllib.loads(PYPROJECT_PATH.read_text(encoding='utf-8'))
    violations = [
        f'{section}: {req}'
        for section, req in _iter_declared_requirements(data)
        if _FORBIDDEN_PKG_RE.match(req) or 'anthropic' in req.lower()
    ]
    assert violations == [], f'Forbidden anthropic dependency declared in pyproject.toml: {violations}'


def test_uv_lock_contains_zero_anthropic_package():
    lock_text = UV_LOCK_PATH.read_text(encoding='utf-8')
    assert _LOCK_ANTHROPIC_RE.search(lock_text) is None, 'uv.lock must not contain an anthropic package entry'
    assert '"anthropic"' not in lock_text, 'uv.lock must not reference anthropic'


def test_eval_judges_have_zero_anthropic_sdk_or_keychain_residue():
    import_hits: list[str] = []
    residue_hits: list[str] = []
    forbidden_tokens = ('g2c-anthropic-eval', 'api.anthropic.com', 'ClaudeJudge', 'anthropic_client')
    for rel in _EVAL_JUDGE_FILES:
        path = ROOT / rel
        src = path.read_text(encoding='utf-8')
        import_hits.extend(_has_anthropic_import(src, rel))
        for tok in forbidden_tokens:
            if tok in src:
                residue_hits.append(f'{rel}: forbidden token {tok!r}')
    assert import_hits == [], f'Forbidden anthropic SDK imports in eval judges: {import_hits}'
    assert residue_hits == [], f'Forbidden anthropic/claude residue in eval judges: {residue_hits}'

    from eval.lio_entry_judge import JUDGES as ENTRY_JUDGES
    from eval.multiturn import judge as mt_judge

    assert 'claude' not in mt_judge.VENDORS
    assert 'g2c-anthropic-eval' not in mt_judge.EVAL_FINGERPRINTS
    assert 'claude' not in ENTRY_JUDGES


def test_backend_and_eval_non_test_code_never_imports_anthropic_sdk():
    hits: list[str] = []
    for top in ('backend', 'eval'):
        top_dir = ROOT / top
        for py_file in sorted(top_dir.rglob('*.py')):
            rel = py_file.relative_to(ROOT).as_posix()
            parts = py_file.relative_to(ROOT).parts
            if 'tests' in parts or py_file.name.startswith('test_') or '.venv' in parts:
                continue
            hits.extend(_has_anthropic_import(py_file.read_text(encoding='utf-8'), rel))
    assert hits == [], f'Forbidden anthropic SDK imports in backend/ or eval/: {hits}'


def test_dynamic_import_detector_catches_importlib_and_dunder_import():
    sample = (
        "import importlib\n"
        "a = importlib.import_module('anthropic')\n"
        "b = __import__('anthropic.types')\n"
        "c = importlib.import_module(name='anthropic')\n"
    )
    hits = _has_anthropic_import(sample, 'synthetic.py')
    assert len(hits) == 3, hits
