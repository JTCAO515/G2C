"""#2650: docs/quality/lio-callsites.md lists every model call point the code has, and nothing it no longer has.

Scanned (non-test code under backend/, deploy/, eval/): every string constant shaped like an exit id or step name
('model.*', 'memory.*', 'lio.*'), and every module that names a model host or an OpenAI client next to an HTTP
client. Not caught, so reviewed by hand: a step name built with an f-string under an existing exit, and a call
that names no host. Constants that only look like ids are listed as `ignore` lines with a reason.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / 'docs/quality/lio-callsites.md'
CALL_ID = re.compile(r'^(?:model|memory|lio)\.[A-Za-z0-9_.-]*[A-Za-z0-9_]$')
MODEL_HOST = re.compile(r'dashscope(?:-intl)?\.aliyuncs\.com|api\.deepseek\.com|/chat/completions|\bopenai\b|AsyncOpenAI|OpenAI\(')
HTTP_CLIENT = re.compile(r'urlopen|httpx|requests\.|http\.client|HTTPSConnection|urllib\.request|aiohttp|\bopenai\b')
SCANNED = ('backend', 'deploy', 'eval')


def _sources():
    for top in SCANNED:
        for path in sorted((ROOT / top).rglob('*.py')):
            parts = path.relative_to(ROOT).parts
            if 'tests' in parts or path.name.startswith('test_') or '.venv' in parts:
                continue
            yield path


def _call_ids(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and CALL_ID.match(node.value):
            yield node.value


def in_code():
    exits, direct = set(), set()
    for path in _sources():
        text = path.read_text(encoding='utf-8')
        try:
            exits.update(_call_ids(ast.parse(text)))
        except SyntaxError:
            continue
        if MODEL_HOST.search(text) and HTTP_CLIENT.search(text):
            direct.add(path.relative_to(ROOT).as_posix())
    return exits, direct


def in_document():
    block = re.search(r'```callsites\n(.*?)```', DOC.read_text(encoding='utf-8'), re.S)
    assert block, 'lio-callsites.md has no callsites block'
    exits, direct, ignored = set(), set(), set()
    for line in block.group(1).splitlines():
        kind, _, value = line.strip().partition(' ')
        assert kind in {'id', 'direct', 'ignore'} and value, line
        if kind == 'ignore':
            name, _, reason = value.partition(' ')
            assert reason.strip(), f'say why {name} is not a call point'
            ignored.add(name)
        else:
            (exits if kind == 'id' else direct).add(value)
    return exits, direct, ignored


def test_every_call_point_in_code_is_in_the_document_and_back():
    code_exits, code_direct = in_code()
    doc_exits, doc_direct, ignored = in_document()
    assert doc_exits & ignored == set()
    code_exits -= ignored
    assert ignored <= in_code()[0], 'an ignore line names a constant the code no longer has'
    assert code_exits - doc_exits == set(), 'add these exits or steps to docs/quality/lio-callsites.md'
    assert code_direct - doc_direct == set(), 'add these direct model callers to docs/quality/lio-callsites.md'
    assert doc_exits - code_exits == set(), 'these exits are gone from the code; update the document'
    assert doc_direct - code_direct == set(), 'these direct callers are gone from the code; update the document'


def test_every_listed_exit_has_a_row():
    table = DOC.read_text(encoding='utf-8').split('## 清单')[0]
    for exit_id in in_document()[0]:
        assert f'`{exit_id}`' in table, exit_id
