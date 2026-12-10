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

SEED = 2648
RESAMPLES = 2000


def _key(row):
    return row['dialogue'], row['rep'], row['session'], row['turn']


def _judged(rows):
    return {_key(r): r for r in rows if r.get('judged', True) and r.get('verdict') in ('pass', 'fail')}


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


def pair(rows_a, rows_b, *, seed=SEED):
    """返回 {n, a_pass, b_pass, diff, interval, a_only, b_only, by_category}；只算两边都判过（pass/fail）的轮。"""
    a, b = _judged(rows_a), _judged(rows_b)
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
    return dict(n=n, a_pass=a_pass, b_pass=b_pass, diff=round((b_pass - a_pass) / n, 4) if n else None,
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
    lines += [
             f"- 两边都判过的轮：{result['n']}（{result['dialogues']} 段对话）；只在一边出现：{result['only_in_a']} / {result['only_in_b']}",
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
