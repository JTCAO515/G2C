"""同轮配对与多评委合议（#2648 E-3）。

- ``pair(a, b)``：两份判过的结果（同一套题，例如开关关 / 开、现役 / 候选提示词），按同一轮
  （对话, 第几次, 会话, 轮）配对，报通过率差和按对话整段重抽样的 95% 区间。区间按对话抽，因为同一段对话
  里各轮不独立；种子固定，任何人重算得到同样的数。
- ``panel(results)``：同一份回答被几家评委各判一遍（``judge`` 子命令的输出），逐条判据取多数，
  并报每两家评委在每类判据上的一致率；三家各执一词或票数相同记为“分歧”，不算通过也不算不通过。
  没有正文的轮不调评委（各家都记不通过），不计入一致率；某家评委少判的轮（例如重判到上限停下）不合议，
  按评委报出条数。

只读结果文件，不调用模型、不花钱。
"""
from collections import Counter, defaultdict
import random

from eval.multiturn import cases
from eval.multiturn.judge import questions_for
from eval.multiturn.runner import _turn_verdict

SEED = 2648
RESAMPLES = 2000


def _key(row):
    return row['dialogue'], row['rep'], row['session'], row['turn']


def _planned(meta):
    """用运行前选中的对话还原分母，包括两侧都没写出结果的轮。旧报告只作描述性比较。"""
    ids = meta.get('planned_dialogues')
    if not ids or meta.get('cases_digest') != cases.digest():
        return None
    dialogues = cases.select(cases.load(), ids=ids)
    if len(dialogues) != len(ids):
        raise ValueError('计划对话重复或不在题集中')
    return {(d['id'], rep, session['id'], turn['id']): turn
            for d in dialogues for rep in range(1, meta['reps'] + 1)
            for session, turn in cases.judged_turns(d)}


def _excluded(row, turn, profile):
    if row.get('verdict') == 'not_applicable':
        return 'not_applicable'
    if turn is not None:
        if row.get('user') != turn['user']:
            raise ValueError(f'题目原话不一致：{_key(row)}')
        if Counter(i['id'] for i in row.get('judge') or []) != Counter(q['id'] for q in questions_for(turn)):
            return 'missing_judge'
        if Counter(i['id'] for i in row.get('code') or []) != Counter(
                c['id'] for c in turn['checks'] if c['type'] == 'code'):
            return 'missing_check'
        if any(type(c.get('passed')) is not bool for c in row['code']):
            return 'missing_check'
    if (row.get('verdict') not in ('pass', 'fail') or row.get('judge_error')
            or any(i.get('verdict') not in ('pass', 'fail') for i in row.get('judge') or [])):
        return 'missing_judge'
    if turn is not None and row['verdict'] != _turn_verdict(row['code'], row['judge']):
        raise ValueError(f'总判定与逐项结果不一致：{_key(row)}')
    if row.get('degraded') or (row.get('evidence') or {}).get('inputs_missing'):
        return 'degraded'
    if row.get('status', 'completed') != 'completed' and row.get('verdict') == 'pass':
        return 'execution_error'
    if profile == 'new-chain':
        outcomes = [line.partition(' outcome=')[2].split(' ')[0] for line in row.get('audit', [])
                    if line.startswith('LIO_HARNESS_TURN ')]
        if len(outcomes) != 1 or not outcomes[0]:
            return 'unknown_route'
        if outcomes[0].startswith('declined:'):
            return 'fallback'
        if outcomes[0] not in ('answered', 'answered_after_retry', 'conservative', 'program', 'fixed'):
            return 'unknown_route'
    elif profile == 'hk-live' and any(line.startswith('LIO_HARNESS_TURN ') for line in row.get('audit', [])):
        return 'unknown_route'
    return None


def _judged(rows, meta, planned, keys):
    indexed = {}
    for row in rows:
        if not row.get('judged', True):
            continue
        key = _key(row)
        if key in indexed or (planned is not None and key not in planned):
            raise ValueError(f'判定轮重复或不在计划中：{key}')
        indexed[key] = row
    pending = {tuple(k) for k in meta.get('pending_judgments', [])}
    groups, valid = defaultdict(list), {}
    for key in sorted(keys):
        if key not in indexed:
            groups['missing_judge' if key in pending else 'not_run'].append(key)
            continue
        row = indexed[key]
        reason = _excluded(row, planned[key] if planned is not None else None, meta.get('profile'))
        groups[reason or row['verdict']].append(key)
        if not reason:
            valid[key] = row
    return valid, dict(groups)


def _interval(clusters, seed=SEED, resamples=RESAMPLES):
    """clusters：[(a 通过数, b 通过数, 轮数)]，每段对话一项。返回 b−a 通过率差的 2.5% 与 97.5% 分位。"""
    if not clusters:
        return None, None
    rng = random.Random(seed)
    diffs = []
    for _ in range(resamples):
        picks = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        n = sum(c[2] for c in picks)
        diffs.append((sum(c[1] for c in picks) - sum(c[0] for c in picks)) / n)
    diffs.sort()
    return round(diffs[int(0.025 * resamples)], 4), round(diffs[int(0.975 * resamples) - 1], 4)


def pair(rows_a, rows_b, *, seed=SEED, meta_a=None, meta_b=None):
    """返回 {n, a_pass, b_pass, diff, interval, a_only, b_only, by_category}；只算两边都判过（pass/fail）的轮。"""
    meta_a, meta_b = meta_a or {}, meta_b or {}
    plan_a, plan_b = _planned(meta_a), _planned(meta_b)
    expected = set(plan_a or {}) | set(plan_b or {})
    expected.update(_key(r) for rows in (rows_a, rows_b) for r in rows if r.get('judged', True))
    a, groups_a = _judged(rows_a, meta_a, plan_a, expected)
    b, groups_b = _judged(rows_b, meta_b, plan_b, expected)
    failures = {side: sum(r.get('judged', True) and r.get('verdict') == 'fail' for r in rows)
                for side, rows in (('a', rows_a), ('b', rows_b))}
    coverage = dict(expected=len(expected) if plan_a is not None and plan_b is not None else None,
                    a={k: len(v) for k, v in groups_a.items()}, b={k: len(v) for k, v in groups_b.items()})
    keys = sorted(set(a) & set(b))
    per_dialogue = defaultdict(lambda: [0, 0, 0])
    a_only = b_only = 0
    for key in keys:
        pa, pb = a[key]['verdict'] == 'pass', b[key]['verdict'] == 'pass'
        cell = per_dialogue[key[0]]
        cell[0] += pa
        cell[1] += pb
        cell[2] += 1
        a_only += pa and not pb
        b_only += pb and not pa
    n = len(keys)
    a_pass, b_pass = sum(c[0] for c in per_dialogue.values()), sum(c[1] for c in per_dialogue.values())
    low, high = _interval([tuple(c) for _, c in sorted(per_dialogue.items())], seed)
    by_category = {}
    for key in keys:
        for side, rows in (('a', a), ('b', b)):
            for item in rows[key].get('judge') or []:
                if item.get('verdict') not in ('pass', 'fail'):
                    continue
                name = item['id'] if ':' in item['id'] else item.get('category', item['id'])
                cell = by_category.setdefault(name, {'n_a': 0, 'fail_a': 0, 'n_b': 0, 'fail_b': 0})
                cell[f'n_{side}'] += 1
                cell[f'fail_{side}'] += item['verdict'] == 'fail'
    return dict(n=n, coverage=coverage, raw_failures=failures, turns={'a': groups_a, 'b': groups_b, 'paired': keys},
                a_pass=a_pass, b_pass=b_pass, diff=round((b_pass - a_pass) / n, 4) if n else None,
                interval=[low, high], a_only=a_only, b_only=b_only, dialogues=len(per_dialogue),
                only_in_a=len(set(a) - set(b)), only_in_b=len(set(b) - set(a)), seed=seed, by_category=by_category)


def _majority(votes):
    counted = Counter(v for v in votes if v in ('pass', 'fail'))
    if not counted:
        return 'judge_error'
    (top, count), *rest = counted.most_common()
    if rest and rest[0][1] == count:
        return 'split'
    return top


def panel(results, reference=frozenset()):
    """results：{评委名: 行列表}，同一份回答（行按 _key 对齐）。返回 (合议后的行, 一致率表, 各评委少判的条数)。

    reference：和作答模型同厂商的评委（不评同厂商，#2648）。它们的判定照样记在 votes 里、照样算一致率（标出），
    但不进多数票；例如通义作答的轮只看 Claude 的结论，千问那份仅供参考。"""
    names = sorted(results)
    voters = [name for name in names if name not in reference]
    if not voters:
        raise ValueError('除了同厂商对照，没有能投票的评委')
    indexed = {name: {_key(r): r for r in rows} for name, rows in results.items()}
    keys = sorted(set.intersection(*(set(i) for i in indexed.values()))) if indexed else []
    every = set().union(*(set(i) for i in indexed.values())) if indexed else set()
    missing = {name: len(every - set(indexed[name])) for name in names}
    for name in names:
        answers = {k: indexed[name][k].get('answer') for k in keys}
        if answers != {k: indexed[names[0]][k].get('answer') for k in keys}:
            raise ValueError(f'评委 {name} 判的不是同一份回答')
    agree = defaultdict(lambda: [0, 0])
    merged = []
    for key in keys:
        base = dict(indexed[names[0]][key])
        base['judge_same_vendor'] = False  # 合议结论只来自非同厂商的评委
        if not base.get('judged', True) or base.get('verdict') == 'not_applicable':
            merged.append(base)
            continue
        by_id = defaultdict(dict)
        for name in names:
            for item in indexed[name][key].get('judge') or []:
                by_id[item['id']][name] = item
        judged = []
        for qid, votes in by_id.items():
            verdicts = {name: votes[name].get('verdict') for name in names if name in votes}
            first = next(iter(votes.values()))
            judged.append({'id': qid, 'category': first.get('category'), 'trigger': first.get('trigger'),
                           'verdict': _majority(v for n, v in verdicts.items() if n not in reference),
                           'votes': verdicts, 'reference_only': sorted(n for n in verdicts if n in reference)})
            if not base.get('answer'):
                continue  # 没有正文：各家都没调评委，算“一致”会抬高一致率
            for i, x in enumerate(names):
                for y in names[i + 1:]:
                    vx, vy = verdicts.get(x), verdicts.get(y)
                    if vx in ('pass', 'fail') and vy in ('pass', 'fail'):
                        cell = agree[(x, y, qid if ':' in qid else first.get('category', qid))]
                        cell[0] += vx == vy
                        cell[1] += 1
        code_ok = all(c['passed'] for c in base.get('code') or [])
        verdicts = [j['verdict'] for j in judged]
        verdict = ('fail' if not code_ok or 'fail' in verdicts else 'split' if 'split' in verdicts
                   else 'judge_error' if 'judge_error' in verdicts else 'pass')
        base.update(judge=judged, verdict=verdict, panel=names)
        merged.append(base)
    table = [{'a': x, 'b': y, 'category': c, 'agree': n, 'n': total, 'rate': round(n / total, 4),
              'reference': x in reference or y in reference}
             for (x, y, c), (n, total) in sorted(agree.items())]
    return merged, table, missing


def pair_markdown(result, label_a, label_b):
    lines = [f'# 同轮配对：{label_a} 对 {label_b}', '']
    if result.get('same_vendor_reference'):
        lines += ['**同厂商评判，仅供参考**：两份结果的评委都和作答模型同厂商，这份对比不作正式结论。', '']
    coverage = result['coverage']
    total = coverage['expected'] if coverage['expected'] is not None else '未知（旧结果缺计划或题集已变）'
    lines += [f"- 计划判定轮并集 {total}，有效配对 {result['n']}", '']
    if result.get('fixture'):
        lines += ['**模拟结果，仅验证链路，不能用于推荐或切换。**', '']
    raw = result['raw_failures']
    lines += [f"筛选前失败轮（含不参与配对的失败）为 {label_a} {raw['a']}、{label_b} {raw['b']}。", '']
    fields = ('pass', 'fail', 'not_run', 'missing_judge', 'missing_check', 'not_applicable', 'degraded',
              'fallback', 'unknown_route', 'execution_error')
    lines += ['| 链路 | 通过 | 失败 | 未跑 | 缺评 | 缺代码检查 | 不适用 | 降级或缺资料 | 退回旧链 | 去向未知 | 状态异常 |',
              '|---|' + '---|' * len(fields)]
    for side, label in (('a', label_a), ('b', label_b)):
        lines.append(f'| {label} | ' + ' | '.join(str(coverage[side].get(k, 0)) for k in fields) + ' |')
    lines += ['',
             f"- 两边都判过的轮：{result['n']}（{result['dialogues']} 段对话）；仅一边有效：{result['only_in_a']} / {result['only_in_b']}",
             f"- 通过：{label_a} {result['a_pass']}，{label_b} {result['b_pass']}；"
             f"只 {label_a} 过 {result['a_only']} 轮，只 {label_b} 过 {result['b_only']} 轮",
             f"- 通过率差（{label_b} − {label_a}）：{result['diff']}，95% 区间 {result['interval']}"
             f"（按对话整段重抽样 {RESAMPLES} 次，种子 {result['seed']}）", '',
             '| 判据 | ' + label_a + ' 不通过 | ' + label_b + ' 不通过 |', '|---|---|---|']
    for name, cell in sorted(result['by_category'].items()):
        lines.append(f"| {name} | {cell['fail_a']}/{cell['n_a']} | {cell['fail_b']}/{cell['n_b']} |")
    return '\n'.join(lines) + '\n'


def panel_markdown(table, names, missing=None, reference=()):
    lines = [f"# 评委合议：{'、'.join(names)}", '', '多数票为准；票数相同记“分歧”，不算通过也不算不通过。'
             '没有正文的轮不计入一致率。', '']
    if reference:
        lines += ['**同厂商、仅供参考**：' + '、'.join(sorted(reference)) + ' 和作答模型同厂商（不评同厂商），'
                  '判定只列出、不进多数票；结论只看其余评委。下表里含它们的一致率也只供参考。', '']
    short = {k: v for k, v in (missing or {}).items() if v}
    if short:
        lines += ['**少判的轮不合议**：' + '；'.join(f'{k} 少 {v} 轮' for k, v in sorted(short.items())), '']
    lines += ['| 评委甲 | 评委乙 | 判据 | 一致 |', '|---|---|---|---|']
    for row in table:
        lines.append(f"| {row['a']} | {row['b']} | {row['category']} | {row['rate']:.1%}（{row['agree']}/{row['n']}） |")
    return '\n'.join(lines) + '\n'
