"""Read-only #3182 pilot. Run from a trusted checkout with local, complete Git objects:

    python3 -I -B .github/scripts/candidate_imports.py BASE_SHA HEAD_SHA

BASE is the intended integration commit, not necessarily the PR's original base.
0 = static observations only, 1 = missing static binding, 2 = incomplete/conflict. Never a
merge decision. Recompute if either commit moves. No checkout or execution of PR code.
Scans literal backend imports for the two memory modules only. Computed imports,
rebinding, indirect consumers and runtime behavior still need full validation.
"""
import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
import tempfile

# Deliberately bounded to the two sides of #3116 x #3147. The worker loads the
# command lazily; its list tests and signed PG entry point are not direct imports.
MODULES = {
    'cj_message.lio_plan_memory': 'backend/message/cj_message/lio_plan_memory.py',
    'cj_api.lio_memory_command_run': 'backend/cj_api/lio_memory_command_run.py',
}
MODULE_NAMES = {m.split('.')[1] for m in MODULES}
LIST_TEST = 'backend/agent/tests/test_worker_memory_list.py'
STATUS_TEST = 'backend/cj_api/tests/test_lio_memory_status.py'
PILOT = {*MODULES.values(), LIST_TEST, STATUS_TEST}
PG = {
    'lio_projection': 'backend/cj_api/tests/lio_memory_commands_pg.py',
    'lio_memory_consent': 'backend/cj_api/tests/lio_memory_consent_pg.py',
}


class Incomplete(Exception):
    pass


def definitions(source):
    """Only unconditional module bindings. Never infer a conditional export."""
    names = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(target.id for target in node.targets if isinstance(target, ast.Name))
        elif isinstance(node, ast.AnnAssign) and node.value and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif not isinstance(node, (ast.Import, ast.ImportFrom, ast.Expr)):
            raise Incomplete('unsupported provider binding')
    if '__getattr__' in names:
        raise Incomplete('dynamic exports')
    return names


def references(path, source):
    """Include function-local imports, aliases and same-package relative imports."""
    nodes = list(ast.walk(ast.parse(source)))
    aliases = {}
    for node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
            if (node.func.id if isinstance(node.func, ast.Name) else node.func.attr) in (
                    '__import__', 'import_module', 'exec', 'eval'):
                raise Incomplete(f'dynamic loading in {path}')
        if not isinstance(node, (ast.ImportFrom, ast.Import)):
            continue
        parent = ''
        if isinstance(node, ast.ImportFrom):
            parent = node.module or ''
            if node.level:
                if parent not in MODULE_NAMES and not any(a.name in MODULE_NAMES for a in node.names):
                    continue
                packages = [m.split('.')[0] for m, p in MODULES.items()
                            if Path(p).parent == Path(path).parent]
                if len(packages) != 1 or node.level != 1:
                    raise Incomplete(f'unresolved relative import in {path}')
                parent = '.'.join(filter(None, (packages[0], parent)))
        for item in node.names:
            if parent in MODULES:
                if item.name == '*':
                    raise Incomplete(f'wildcard import in {path}')
                yield parent, item.name, node.lineno
            target = '.'.join(filter(None, (parent, item.name)))
            if target in MODULES:
                alias = item.asname or item.name
                if alias in aliases and aliases[alias] != target:
                    raise Incomplete(f'ambiguous module alias in {path}')
                aliases[alias] = target
                yield target, None, node.lineno
    for node in nodes:
        if isinstance(node, ast.Attribute) and isinstance(node.value, (ast.Name, ast.Attribute)):
            name = ast.unparse(node.value)
            if name in aliases:
                yield aliases[name], node.attr, node.lineno
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.args:
            if node.func.id in ('getattr', 'setattr', 'delattr') and ast.unparse(node.args[0]) in aliases:
                raise Incomplete(f'dynamic module attribute in {path}')


def inspect(git, base, head, report):
    for sha in (base, head):
        if not re.fullmatch('[0-9a-f]{40}', sha) or git('cat-file', '-t', sha) != b'commit\n':
            raise Incomplete('expected two full local commit IDs')
    ancestors = git('merge-base', '--all', base, head).splitlines()
    if len(ancestors) != 1:
        raise Incomplete('ambiguous merge base')
    ancestor = report['merge_base'] = ancestors[0].decode()
    tree = report['tree'] = git('merge-tree', '--write-tree', base, head).strip().decode()
    changed = git('diff-tree', '-r', '--no-renames', '--name-only', '-z', base, tree)
    paths = report['changed'] = sorted(p.decode() for p in changed.split(b'\0') if p)
    unknown = report['unknown'] = []
    if not paths or set(paths) - PILOT:
        unknown.append('empty or outside memory pilot')
    files = {}
    for entry in git('ls-tree', '-rz', tree, '--', 'backend').split(b'\0'):
        if entry:
            meta, path = entry.decode().split('\t', 1)
            if not meta.startswith(('100644 ', '100755 ')):
                raise Incomplete('non-regular backend entry')
            files[path] = meta.split()[2]
    for module, path in MODULES.items():
        suffix = module.replace('.', '/')
        matches = [p for p in files if p.endswith((f'/{suffix}.py', f'/{suffix}/__init__.py'))]
        if matches != [path]:
            raise Incomplete(f'missing or ambiguous provider {module}')

    exports = {m: definitions(git('cat-file', 'blob', files[p]).decode('utf-8-sig'))
               for m, p in MODULES.items()}
    report['removed'] = {
        m: sorted(definitions(git('cat-file', 'blob', f'{ancestor}:{p}').decode('utf-8-sig')) - exports[m])
        for m, p in MODULES.items()}
    tests = {STATUS_TEST, 'backend/agent/tests/test_worker_memory_commands.py'}
    # The list suite first appears in #3116. Its absence on #3147 alone is historical.
    if LIST_TEST in files or LIST_TEST in paths or git('ls-tree', ancestor, '--', LIST_TEST):
        tests.add(LIST_TEST)
    consumers = report['consumers'] = {m: [] for m in MODULES}
    missing = report['missing'] = []
    # Read raw blobs, not working files. Restrict parsing to potential direct consumers.
    patterns = [arg for name in sorted(MODULE_NAMES) for arg in ('-e', name)]
    hits = git('grep', '--no-textconv', '-a', '-l', '-z', '-F', *patterns, tree, '--', 'backend/*.py')
    candidates = {hit.decode().split(':', 1)[1] for hit in hits.split(b'\0') if hit}
    candidates.update(PILOT & files.keys())
    for path in sorted(candidates):
        source = git('cat-file', 'blob', files[path]).decode('utf-8-sig')
        try:
            for module, symbol, line in references(path, source):
                if path not in consumers[module]:
                    consumers[module].append(path)
                if '/tests/' in path:
                    tests.add(path)
                if symbol and symbol not in exports[module]:
                    missing.append(dict(path=path, line=line, module=module, symbol=symbol))
        except Incomplete as exc:
            unknown.append(str(exc))
    report['tests'] = sorted(tests)
    report['pg_groups'] = PG
    if (tests | set(PG.values())) - files.keys():
        unknown.append('required test files missing')
    if (MODULES['cj_api.lio_memory_command_run'] not in consumers['cj_message.lio_plan_memory']
            or not consumers['cj_api.lio_memory_command_run']):
        unknown.append('unresolved consumer scope')
    return 1 if missing else 2 if unknown else 0


def replay(base, head):
    report = dict(base=base, head=head, validation='FULL_REQUIRED', merge_allowed=False)
    with tempfile.TemporaryDirectory() as tmp:
        # A disposable bare repo has no checkout, hooks, credential helpers or custom
        # merge/filter drivers from the source repository. All new objects die with it.
        env = dict(PATH='/usr/bin:/bin', HOME=tmp, GIT_CONFIG_NOSYSTEM='1',
                   GIT_ATTR_NOSYSTEM='1', GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1')

        def git(*args, cwd=tmp):
            return subprocess.run(['git', *args], cwd=cwd, env=env, check=True,
                                  capture_output=True, timeout=60).stdout

        try:
            objects = git('rev-parse', '--path-format=absolute', '--git-path', 'objects', cwd='.').decode().rstrip('\n')
            git('init', '--bare', '--template=', '.')
            (Path(tmp) / 'objects/info/alternates').write_text(objects + '\n')
            code = inspect(git, base, head, report)
        except subprocess.CalledProcessError as exc:
            if exc.cmd[1] == 'merge-tree' and exc.returncode == 1:
                report['error'] = 'merge conflict'
            else:
                report['error'] = f'git {exc.cmd[1]} failed ({exc.returncode})'
            code = 2
        except Incomplete as exc:
            report['error'] = str(exc)
            code = 2
        except (SyntaxError, UnicodeError, RecursionError, OSError, subprocess.TimeoutExpired) as exc:
            report['error'] = type(exc).__name__
            code = 2
    report['status'] = ('STATIC_ONLY', 'BROKEN_IMPORT', 'INCOMPLETE')[code]
    return report, code


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base')
    parser.add_argument('head')
    args = parser.parse_args()
    result, exit_code = replay(args.base, args.head)
    print(json.dumps(result, indent=2))
    raise SystemExit(exit_code)
