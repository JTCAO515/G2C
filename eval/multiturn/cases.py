"""载入并校验多轮回归集（#2647）。"""
import hashlib
import json
from pathlib import Path

from eval.multiturn.categories import CATEGORIES, TRIGGERS

CASES = Path(__file__).resolve().parent / 'cases'
SPLITS = ('optimize', 'validate', 'sealed')
CODE_FNS = ('non_empty', 'no_internal_ids', 'forbid', 'require_all', 'require_any')
OPS = ('accept_memory_candidate', 'memory_card', 'memory_page_action', 'delete_memory')
CAPABILITIES = ('fixture_context', 'second_account', 'memory_management', 'seed_memory')


class CaseError(ValueError):
    pass


def _fail(where, message):
    raise CaseError(f'{where}: {message}')


def validate_turn(where, turn):
    for key in ('id', 'user', 'locale', 'ops', 'triggers', 'checks'):
        if key not in turn:
            _fail(where, f'缺字段 {key}')
    if not turn['user'].strip():
        _fail(where, '旅客原话为空')
    for category, trigger in turn['triggers'].items():
        if category not in CATEGORIES or category == 'turn_expectation':
            _fail(where, f'未知失败类型 {category}')
        if trigger not in TRIGGERS or not CATEGORIES[category].get(trigger):
            _fail(where, f'{category} 没有 {trigger} 一侧')
    ids = [c['id'] for c in turn['checks']]
    if len(ids) != len(set(ids)):
        _fail(where, '判据 id 重复')
    for check in turn['checks']:
        if check['type'] == 'code':
            if check['fn'] not in CODE_FNS:
                _fail(where, f"未知代码判据 {check['fn']}")
            if check['fn'] in ('forbid', 'require_all', 'require_any') and not check.get('patterns'):
                _fail(where, f"{check['fn']} 缺 patterns")
        elif check['type'] == 'judge':
            if not check.get('question'):
                _fail(where, '评委判据缺 question')
        else:
            _fail(where, f"未知判据类型 {check['type']}")
    for op in turn['ops']:
        if op['op'] not in OPS:
            _fail(where, f"未知操作 {op['op']}")


def validate(payload):
    seen = set()
    for dialogue in payload['dialogues']:
        did = dialogue['id']
        if did in seen:
            _fail(did, '对话 id 重复')
        seen.add(did)
        if dialogue['split'] not in SPLITS:
            _fail(did, f"未知分组 {dialogue['split']}")
        for need in dialogue['setup'].get('requires', []):
            if need not in CAPABILITIES:
                _fail(did, f'未知前提 {need}')
        session_ids = [s['id'] for s in dialogue['sessions']]
        for session in dialogue['sessions']:
            if session.get('resume') and session['resume'] not in session_ids:
                _fail(did, f"{session['id']} 要回到不存在的会话 {session['resume']}")
            turn_ids = set()
            for turn in session['turns']:
                where = f"{did}/{session['id']}/{turn.get('id')}"
                if turn['id'] in turn_ids:
                    _fail(where, '轮 id 重复')
                turn_ids.add(turn['id'])
                validate_turn(where, turn)
    return payload


def load(names=None):
    files = sorted(CASES.glob('*.json'))
    out = []
    for path in files:
        if names and path.stem not in names:
            continue
        payload = validate(json.loads(path.read_text()))
        for dialogue in payload['dialogues']:
            dialogue['_file'] = path.name
            out.append(dialogue)
    return out


def select(dialogues, *, splits=None, sources=None, ids=None):
    return [d for d in dialogues
            if (not splits or d['split'] in splits)
            and (not sources or d['source'] in sources)
            and (not ids or d['id'] in ids)]


def judged_turns(dialogue):
    for session in dialogue['sessions']:
        for turn in session['turns']:
            if turn.get('judged', True):
                yield session, turn


def digest():
    h = hashlib.sha256()
    for path in sorted(CASES.glob('*.json')):
        h.update(path.name.encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def inventory(dialogues):
    """数量与分类，写进说明用。"""
    table = {}
    for dialogue in dialogues:
        row = table.setdefault(dialogue['source'], {'dialogues': 0, 'turns': 0, 'judged': 0,
                                                    'splits': {s: 0 for s in SPLITS}, 'triggers': {}})
        row['dialogues'] += 1
        for session in dialogue['sessions']:
            row['turns'] += len(session['turns'])
        for _, turn in judged_turns(dialogue):
            row['judged'] += 1
            row['splits'][dialogue['split']] += 1
            for category, trigger in turn['triggers'].items():
                key = f'{category}:{trigger}'
                row['triggers'][key] = row['triggers'].get(key, 0) + 1
    return table
