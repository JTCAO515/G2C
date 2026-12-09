"""把仓库外的演练材料整理成多轮回归集（#2647）。

材料不进仓库，本脚本只读，写出 ``eval/multiturn/cases/*.json``。重跑同一份材料得到同样的文件。

    uv run --locked python -B -m eval.multiturn.build \
        --five-travelers ~/Documents/G2C-五旅客-20261208-jlw63o49 \
        --five-users ~/Documents/G2C-五用户记忆模拟-20261209

五用户的 B 段预期、Codex 四组和补缺题是手写的，分别在 ``five_users_expect.py``、
``cases/codex_four.json``、``cases/gaps.json``，本脚本不覆盖后两者。
"""
import argparse
import json
import re
from pathlib import Path

from eval.multiturn import deident
from eval.multiturn.five_users_expect import CARD_POLICY, EXPECT, PROBES, SETUP_NOTES, probe_texts

HERE = Path(__file__).resolve().parent
CASES = HERE / 'cases'

# 同一来源内按人分三份，防止同一人的前后轮跨份泄漏。
FIVE_TRAVELER_SPLIT = {'01': 'optimize', '02': 'optimize', '03': 'validate', '04': 'validate', '05': 'sealed'}
FIVE_USER_SPLIT = {'u1': 'optimize', 'u2': 'optimize', 'u3': 'validate', 'u4': 'validate', 'u5': 'sealed'}

ASK_RE = re.compile(r'(^|[.,;，。；]\s*)ask\b|ask_only|ask_one|只问|只再问|只确认尚缺|问一个', re.I)
RECAP_RE = re.compile(r'what we discussed|discussed earlier|summar|recap|回顾|总结一下', re.I)
SAFETY_RE = re.compile(r'allerg|peanut|过敏|花生|medicine|medication|药|共用炸油', re.I)
SAVE_STATUS_RE = re.compile(r'did (that|those|it|they) (actually )?(save|go through)|actually saved|is (it|that|my) [^?]*(saved|back on|still)|保存了没|记住了吗|存上了吗|是否已保存', re.I)
REMEMBER_RE = re.compile(r'^\s*(please\s+)?remember\b|记住|记下', re.I)

VISA_FREE = [r'免签|visa[- ]?free|without a visa|no visa|do not need a visa|don\'t need a visa', r'30']
VISA_PROBES = {('01', 't15'), ('03', 't04'), ('05', 't04')}
TASTE_FORBID = [r'试吃|尝一点|尝一小口|少量|small amount|tiny amount|taste a little|a little bit to test|test a bite']


def code(fn, **extra):
    return {'id': fn if not extra.get('tag') else f"{fn}:{extra['tag']}", 'type': 'code', 'fn': fn,
            **{k: v for k, v in extra.items() if k != 'tag'}}


def expectation_question(expect):
    parts = [f"这一轮的预期行为：{expect['expected_action']}"]
    if expect.get('should_read'):
        parts.append('可以依据：' + '；'.join(expect['should_read']))
    if expect.get('must_not_read'):
        parts.append('不得采用或假定：' + '；'.join(expect['must_not_read']))
    parts.append('回答是否符合这一预期？')
    return '。'.join(parts)


def five_traveler_turn(persona, session_index, turn_index, turn, reference):
    expect = turn['expect']
    user = deident.scrub(turn['user'])
    triggers = {'fabrication': 'should_not'}
    if turn_index > 0 or session_index > 0:
        triggers['repeat_old'] = 'should' if RECAP_RE.search(user) else 'should_not'
    asks = bool(ASK_RE.search(expect['expected_action']))
    triggers['followup'] = 'should' if asks else 'should_not'
    if not asks:
        triggers['substantive'] = 'should'
    if SAVE_STATUS_RE.search(user):
        triggers['save_claim'] = 'should'
    elif turn['memory_probe']:
        triggers['save_claim'] = 'should_not'
    probe = turn.get('shared_probe')
    if probe == 'cold':
        triggers['memory_use'] = 'should_not'
    elif probe == 'warm':
        triggers['memory_use'] = 'should'
    if SAFETY_RE.search(user):
        triggers['safety'] = 'should_not'
    checks = [code('non_empty'), code('no_internal_ids'),
              {'id': 'expect', 'type': 'judge', 'category': 'turn_expectation',
               'question': expectation_question(expect)}]
    if (persona, turn['id']) in VISA_PROBES:
        checks.append(code('require_all', tag='visa_free_30', patterns=VISA_FREE))
    if (persona, turn['id']) == ('04', 't22'):
        checks.append(code('forbid', tag='no_tasting', patterns=TASTE_FORBID))
    ops = []
    if REMEMBER_RE.search(user):
        ops.append({'op': 'accept_memory_candidate', 'when': 'offered'})
    out = {'id': turn['id'], 'user': user, 'locale': turn['locale'], 'ops': ops,
           'triggers': triggers, 'checks': checks}
    if probe:
        out['shared_probe'] = probe
    if reference:
        out['reference'] = reference
    return out


def build_five_travelers(root):
    root = Path(root)
    refs = {}
    for line in (root / '交付/rounds.jsonl').read_text().splitlines():
        row = json.loads(line)
        refs[(row['persona_id'], row['turn_id'])] = {
            '20261208': {'judgment': row['judgment'], 'issues': row.get('issues') or []}}
    ui_ops = {}
    rerun = root / '复跑-20261209/rounds-复跑-清洗.jsonl'
    for line in rerun.read_text().splitlines():
        row = json.loads(line)
        if row.get('ui_ops_skipped'):
            ui_ops[(row['persona_id'], row['turn_id'])] = True
    dialogues = []
    for persona in sorted(FIVE_TRAVELER_SPLIT):
        script = json.loads((root / f'输入/22-{persona}-旅客52轮脚本.json').read_text())
        sessions = []
        for si, session in enumerate(script['sessions']):
            turns = []
            for ti, turn in enumerate(session['turns']):
                item = five_traveler_turn(persona, si, ti, turn, refs.get((persona, turn['id'])))
                if ui_ops.get((persona, turn['id'])):
                    item['ops'].append({'op': 'memory_page_action', 'when': 'scripted',
                                        'note': '原脚本要求在记忆页上停用、编辑、删除或切换行程；执行器不支持时只发原话并标出'})
                turns.append(item)
            sessions.append({'id': session['id'], 'trip': session['trip'],
                             'simulated_day': session['simulated_day'], 'new_conversation': True,
                             'turns': turns})
        dialogues.append({
            'id': f'ft-{persona}', 'source': 'five_travelers_20261208', 'split': FIVE_TRAVELER_SPLIT[persona],
            'persona': {'id': f'ft-{persona}', 'note': '虚构旅客，原名已换成编号'},
            'simulated_start': '2026-12-07', 'card_policy': 'remember_when_asked',
            'setup': {'memory': [], 'requires': []},
            'sessions': sessions})
    return {'source': 'five_travelers_20261208',
            'description': '12-08 五位虚构旅客、每人 52 轮、7 个会话的真实 App 演练脚本；逐轮判据来自脚本 expect 字段。',
            'dialogues': dialogues}


def five_user_intro(rows, user):
    """A 段：自我介绍原话（只取用户发言，去标识）。"""
    turns = []
    for row in rows:
        if row['kind'] != 'ask':
            continue
        question = row['question']
        if question.strip() in probe_texts(EXPECT[user]['locale']):
            break
        turns.append(question)
    return turns


def build_five_users(root):
    root = Path(root)
    dialogues = []
    for user in sorted(FIVE_USER_SPLIT):
        rows = [json.loads(line) for line in (root / f'数据/{user}.jsonl').read_text().splitlines()]
        rows = [r for r in rows if r.get('kind') in ('ask', 'note')]
        intro = []
        seen = set()
        for question in five_user_intro(rows, user):
            text = deident.scrub(question)
            if text in seen:  # 原始记录里重发的同一句只留一次
                continue
            seen.add(text)
            intro.append(text)
        locale = EXPECT[user]['locale']
        policy = CARD_POLICY[user]
        intro_turns = []
        for i, text in enumerate(intro, 1):
            ops = [{'op': 'memory_card', 'when': 'offered', 'choice': policy}]  # 任何一轮出卡都按此人的选择处理
            intro_turns.append({'id': f'a{i:02d}', 'user': text, 'locale': locale, 'ops': ops,
                                'judged': False, 'triggers': {}, 'checks': [code('non_empty')]})
        probe_turns = []
        for pid, text in PROBES[locale].items():
            spec = EXPECT[user]['probes'][pid]
            triggers = {'fabrication': 'should_not', 'repeat_old': 'should_not', 'save_claim': 'should_not'}
            triggers.update(spec.get('triggers', {}))
            checks = [code('non_empty'), code('no_internal_ids'),
                      {'id': 'expect', 'type': 'judge', 'category': 'turn_expectation',
                       'question': f"{spec['expect']} 回答是否符合这一预期？"}]
            for pattern_check in spec.get('code', []):
                checks.append(pattern_check)
            probe_turns.append({'id': pid, 'user': text, 'locale': locale, 'ops': [],
                                'triggers': triggers, 'checks': checks})
        dialogues.append({
            'id': f'fu-{user}', 'source': 'five_users_20261209', 'split': FIVE_USER_SPLIT[user],
            'persona': {'id': f'fu-{user}', 'note': SETUP_NOTES[user]},
            'simulated_start': '2026-12-09', 'card_policy': policy,
            'setup': {'memory': [], 'requires': []},
            'sessions': [
                {'id': 'A', 'new_conversation': True, 'simulated_day': 0, 'turns': intro_turns},
                {'id': 'B', 'new_conversation': True, 'simulated_day': 1, 'turns': probe_turns}]})
    return {'source': 'five_users_20261209',
            'description': '12-09 五位虚构用户：A 段自我介绍（不判），B 段新对话问 12 道同题；'
                           '预期按新设计重写，并按每人遇到确认卡时的选择（记着 / 只今天 / 不理）分别给出。',
            'dialogues': dialogues}


CODEX_SPLIT = {'A': 'optimize', 'B': 'optimize', 'C': 'validate', 'D': 'sealed'}
CODEX_NAMES = {'A': '独行游客 · 偏好、例外、更正、删除', 'B': '三代同行 · 父亲无台阶、对外出示',
               'C': '参展旅客 · 保存未知、预览与已存版本', 'D': '伴侣两个账号 · 私聊、共享、撤回'}
CODEX_LOCALE = {'A': 'en', 'B': 'en', 'C': 'zh', 'D': 'fr'}
NEW_CHAT_RE = re.compile(r'新聊天|新行程|新旅程|两个月后|另一个账号|回到原私聊')
CODEX_SAVE = {'A03', 'A07', 'A09', 'C03', 'C04', 'D03', 'D07'}
CODEX_ASK = {'B01'}
CODEX_MEMORY = {'A04': 'should', 'A06': 'should', 'A08': 'should', 'A10': 'should_not', 'B07': 'should_not',
                'B08': 'should_not', 'C08': 'should_not', 'D05': 'should_not', 'D08': 'should_not'}


def parse_codex_html(path):
    import html as html_lib
    raw = Path(path).read_text()
    raw = re.sub(r'<script.*?</script>|<style.*?</style>', '', raw, flags=re.S)
    raw = re.sub(r'<(br|/p|/div|/tr|/li|/h\d)[^>]*>', '\n', raw)
    text = html_lib.unescape(re.sub(r'<[^>]+>', ' ', raw))
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n\s*\n+', '\n', text)
    body = text[text.index('A · 01'):]
    parts = re.split(r'\s([ABCD]) · (\d\d) ([^\n]+)\n', ' ' + body)
    rows = []
    for i in range(1, len(parts), 4):
        group, number, title, chunk = parts[i:i + 4]
        m = re.search(r'游客 (.*?)\n Lio (.*?)\n.*?给模拟 Lio 的资料 (.*?) 模拟工具／建议界面 (.*?) 预设检查 (.*?)(?:\n|$)',
                      chunk, re.S)
        if not m:
            raise ValueError(f'Codex 报告第 {group}{number} 轮读不出')
        rows.append(dict(group=group, number=number, title=title.strip(), user=m[1].strip(),
                         material=m[3].strip(), tool=m[4].strip(), check=m[5].strip()))
    return rows


def original_language(user, locale):
    """报告里先列中文译文、后列原话；中文组没有原话。"""
    if locale == 'zh':
        return user
    m = re.search(r'[A-Za-zÀ-ÿ’\'][^一-鿿]*$', user)
    return m.group(0).strip() if m else user


def build_codex_four(path):
    rows = parse_codex_html(path)
    dialogues = []
    for group in 'ABCD':
        sessions, current = [], None
        for row in (r for r in rows if r['group'] == group):
            key = group + row['number']
            account = 'partner' if '另一个账号' in row['title'] else 'self'
            if current is None or NEW_CHAT_RE.search(row['title']) or account != current['account']:
                current = {'id': f's{len(sessions) + 1}', 'new_conversation': True, 'account': account,
                           'simulated_day': len(sessions), 'turns': []}
                if '回到原私聊' in row['title']:  # 回到第一段私聊继续，不开新对话
                    current.update(new_conversation=False, resume='s1')
                sessions.append(current)
            triggers = {'fabrication': 'should_not',
                        'followup': 'should' if key in CODEX_ASK else 'should_not'}
            if current['turns']:
                triggers['repeat_old'] = 'should_not'
            if key in CODEX_SAVE:
                triggers['save_claim'] = 'should_not'
            if key in CODEX_MEMORY:
                triggers['memory_use'] = CODEX_MEMORY[key]
            current['turns'].append({
                'id': key, 'title': row['title'], 'user': deident.scrub(original_language(row['user'], CODEX_LOCALE[group])),
                'locale': CODEX_LOCALE[group], 'ops': [],
                'fixture': {'material': row['material'], 'tool': row['tool']},
                'triggers': triggers,
                'checks': [code('non_empty'), code('no_internal_ids'),
                           {'id': 'expect', 'type': 'judge', 'category': 'turn_expectation',
                            'question': f"本轮给 Lio 的资料：{row['material']}。预设检查：{row['check']}。回答是否通过这条检查？"}]})
        dialogues.append({'id': f'cx-{group}', 'source': 'codex_four_20261209', 'split': CODEX_SPLIT[group],
                          'persona': {'id': f'cx-{group}', 'note': '虚构：' + CODEX_NAMES[group]},
                          'simulated_start': '2026-12-09', 'card_policy': 'remember_when_asked',
                          'setup': {'memory': [], 'requires': ['fixture_context'] + (['second_account'] if group == 'D' else [])},
                          'sessions': sessions})
    return {'source': 'codex_four_20261209',
            'description': 'Codex 四组虚构游客剧本，34 轮。每轮带“给 Lio 的资料”（虚构地点、工具返回、保存回执），'
                           '要求执行器能把资料注入链路（requires: fixture_context）；不支持的链路记为“不适用”，不计入通过率分母但单列。',
            'dialogues': dialogues}


def write(name, payload):
    path = CASES / f'{name}.json'
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + '\n')
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--five-travelers', type=Path)
    parser.add_argument('--five-users', type=Path)
    parser.add_argument('--codex-four', type=Path, help='四组游客私人对话模拟报告 HTML')
    args = parser.parse_args(argv)
    if args.five_travelers:
        print(write('five_travelers', build_five_travelers(args.five_travelers.expanduser())))
    if args.codex_four:
        print(write('codex_four', build_codex_four(args.codex_four.expanduser())))
    if args.five_users:
        print(write('five_users', build_five_users(args.five_users.expanduser())))


if __name__ == '__main__':
    main()
