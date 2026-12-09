"""#2650: docs/quality/lio-callsites.md lists every model call point the code has, and nothing it no longer has.

A call point is either a registered model/memory exit (a 'model.*' or 'memory.*' registration id used as a
registration key or REGISTRATION constant) or a module under backend/, deploy/ or eval/ that sends HTTP to a model
host directly. Adding one without a row in the document fails here.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / 'docs/quality/lio-callsites.md'
REGISTRATION_ID = re.compile(r'^(?:model|memory)\.[a-z0-9_]+(?:\.\d+)?$')
MODEL_HOST = re.compile(r'dashscope(?:-intl)?\.aliyuncs\.com|api\.deepseek\.com|/chat/completions')
HTTP_CLIENT = re.compile(r'urlopen|httpx|requests\.|http\.client|HTTPSConnection|urllib\.request')
SCANNED = ('backend', 'deploy', 'eval')


def _sources():
    for top in SCANNED:
        for path in sorted((ROOT / top).rglob('*.py')):
            parts = path.relative_to(ROOT).parts
            if 'tests' in parts or path.name.startswith('test_') or '.venv' in parts:
                continue
            yield path


def _registration_ids(tree):
    for node in ast.walk(tree):
        keys = []
        if isinstance(node, ast.Dict):
            keys = [key for key in node.keys if key is not None]
        elif isinstance(node, ast.Assign):
            keys = [target.slice for target in node.targets if isinstance(target, ast.Subscript)]
            if any(isinstance(target, ast.Name) and target.id.endswith('REGISTRATION') for target in node.targets):
                keys.append(node.value)
        for key in keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and REGISTRATION_ID.match(key.value):
                yield key.value


def in_code():
    exits, direct = set(), set()
    for path in _sources():
        text = path.read_text(encoding='utf-8')
        try:
            exits.update(_registration_ids(ast.parse(text)))
        except SyntaxError:
            continue
        if MODEL_HOST.search(text) and HTTP_CLIENT.search(text):
            direct.add(path.relative_to(ROOT).as_posix())
    return exits, direct


def in_document():
    block = re.search(r'```callsites\n(.*?)```', DOC.read_text(encoding='utf-8'), re.S)
    assert block, 'lio-callsites.md has no callsites block'
    exits, direct = set(), set()
    for line in block.group(1).splitlines():
        kind, _, value = line.strip().partition(' ')
        assert kind in {'exit', 'direct'} and value, line
        (exits if kind == 'exit' else direct).add(value)
    return exits, direct


def test_every_call_point_in_code_is_in_the_document_and_back():
    code_exits, code_direct = in_code()
    doc_exits, doc_direct = in_document()
    assert code_exits - doc_exits == set(), 'add these registered exits to docs/quality/lio-callsites.md'
    assert code_direct - doc_direct == set(), 'add these direct model callers to docs/quality/lio-callsites.md'
    assert doc_exits - code_exits == set(), 'these exits are gone from the code; update the document'
    assert doc_direct - code_direct == set(), 'these direct callers are gone from the code; update the document'


def test_every_listed_exit_has_a_row():
    table = DOC.read_text(encoding='utf-8').split('## 清单')[0]
    for exit_id in in_document()[0]:
        assert f'`{exit_id}`' in table, exit_id
