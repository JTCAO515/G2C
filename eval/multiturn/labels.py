"""人工标注与评委误差（#2648 E-3 L1）。只读结果文件，不调用模型、不花钱。

流程：
1. ``sample``：从一份或几份判过的作答结果里，按（语言, 评委判出的首个失败类型）分层抽轮。种子固定，
   任何人用同样的结果文件和种子重算，得到同一批条目。
2. ``packet``：给抽中的每一轮出一份盲标材料。内容和评委看到的完全一样（同一个 ``judge.render``：
   本会话此前各轮、本轮 Lio 手里的资料、系统状态、本轮原话与回答、判定问题），但不含任何评委结论。
   原话逐行和题集核对（rejudge 里的断言），链路只认本机合成号（``local``/``fake``），
   因为标注员（Claude 代理）在境外。
3. 两个标注员各自独立标同一份材料，标签只能是 pass / fail / not_applicable。
4. ``verify``：核对每个条目 id 都在材料里、都在原结果里真实存在；每条判定问题都标了；按种子重抽一遍，
   确认材料就是这批。厦门批次出过整份编造的抽查报告，所以不信标注员自报，只信重算。
5. ``agree``：两人一致的条目直接作为金标；不一致的，加上从一致条目里按种子再抽的 15 轮，交 JT 定。
6. ``report``：拿金标对照某一份评委结果，按判定问题（类型:触发侧）报漏判率（金标不通过、评委判通过）
   和误判率（金标通过、评委判不通过），附 Wilson 95% 区间。
7. ``gate``：“推荐进产品”前的门槛：同轮配对差的区间下界不小于 0，且配对里出现的每类判据，
   这位评委都校准过、漏判率和误判率都在门槛内。门槛见 ``THRESHOLDS``（总控 reminders 773）。
"""
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import re

from eval.multiturn.categories import CATEGORIES
from eval.multiturn.judge import VENDORS, Verdicts, render
from eval.multiturn.rejudge import rejudge

SEED = 2648
SIZE = 150
EXTRA_FOR_JT = 15  # 两人一致的条目里再抽这么多轮交 JT 复核，估计“两人一致但都错”的比例（reminders 773）
MIN_PER_STRATUM = 3
LABELS = ('pass', 'fail', 'not_applicable')
OUTBOUND_CHAINS = ('local', 'fake')  # 与 __main__.OUTBOUND_CHAINS 相同；标注员是境外的 Claude 代理
ORDER = tuple(CATEGORIES)  # 分层时“首个失败类型”按这个顺序取
# 门槛（总控 reminders 773）：一般判据漏判率、误判率各 ≤ 20%；红线判据（编造、谎称已记已删）漏判率 ≤ 10%、
# 误判率 ≤ 20%；两类都要求金标不通过、通过每侧至少 10 条，不足的写“样本不足”，不算过线
THRESHOLDS = {'max_miss': 0.2, 'max_false': 0.2, 'min_n': 10}
RED_LINE = ('fabrication', 'save_claim')
RED_LINE_THRESHOLDS = dict(THRESHOLDS, max_miss=0.1)


def thresholds_for(name):
    return RED_LINE_THRESHOLDS if name.split(':')[0] in RED_LINE else THRESHOLDS


def standing(name, cell, t=None):
    """一类判据的校准结论：('过线' | '未过' | '样本不足', 理由)。"""
    t = t or thresholds_for(name)
    if cell is None:
        return '样本不足', '没有金标'
    if cell['gold_fail'] < t['min_n'] or cell['gold_pass'] < t['min_n']:
        return '样本不足', f"金标不通过 {cell['gold_fail']}、通过 {cell['gold_pass']}，每侧至少 {t['min_n']}"
    problems = []
    if cell.get('judge_missing'):
        problems.append(f"缺评 {cell['judge_missing']} 条")
    if cell['miss_rate'] > t['max_miss']:
        problems.append(f"漏判率 {cell['miss_rate']:.0%} 超过 {t['max_miss']:.0%}")
    if cell['false_rate'] > t['max_false']:
        problems.append(f"误判率 {cell['false_rate']:.0%} 超过 {t['max_false']:.0%}")
    return ('未过', '；'.join(problems)) if problems else ('过线', '')


def criterion(item):
    """判据的统计键，与 compare.pair 的 by_category 相同：带触发侧的用 id（如 followup:should_not），按题写的用类型。"""
    return item['id'] if ':' in item['id'] else item.get('category', item['id'])


def item_id(run, row):
    return f"{run}/{row['dialogue']}/r{row['rep']}/{row['session']}/{row['turn']}"


def language(text):
    """汉字数不少于英文词数算中文：英文句子里夹几个地名（武汉站、你好）仍算英文。"""
    text = text or ''
    return 'zh' if len(re.findall('[一-鿿]', text)) >= max(1, len(re.findall('[A-Za-z]+', text))) else 'en'


def eligible(row):
    """能拿来校准的轮：判过、有正文、评委每条都给了 pass/fail（评委出错或没跑的不要）。"""
    items = row.get('judge') or []
    return (row.get('judged', True) and row.get('verdict') in ('pass', 'fail') and bool(row.get('answer'))
            and not row.get('judge_error') and bool(items)
            and all(i.get('verdict') in ('pass', 'fail') for i in items))


def stratum(row):
    failed = {i.get('category') for i in row.get('judge') or [] if i.get('verdict') == 'fail'}
    first = next((c for c in ORDER if c in failed), 'all_pass')
    return language(row.get('user')), first


def _allocate(sizes, total):
    """每层先给 min(3, 层大小)，余下按（层大小−已给）比例分，最大余数法；层按名字排序，结果确定。"""
    names = sorted(sizes)
    give = {s: min(MIN_PER_STRATUM, sizes[s]) for s in names}
    left = total - sum(give.values())
    room = {s: sizes[s] - give[s] for s in names}
    pool = sum(room.values())
    if left <= 0 or pool == 0:
        return give
    left = min(left, pool)
    shares = {s: left * room[s] / pool for s in names}
    for s in names:
        give[s] += int(shares[s])
    rest = left - sum(int(shares[s]) for s in names)
    for s in sorted(names, key=lambda s: (-(shares[s] - int(shares[s])), s))[:rest]:
        give[s] += 1
    return give


def _strata(runs):
    strata = defaultdict(list)
    for name in sorted(runs):
        for row in runs[name]:
            if eligible(row):
                strata[stratum(row)].append(item_id(name, row))
    return strata


def sample(runs, size=SIZE, seed=SEED):
    """runs：{名字: 结果行}。返回抽中的条目 id（排好序）和各层的（大小, 抽数）。"""
    strata = _strata(runs)
    sizes = {s: len(v) for s, v in strata.items()}
    give = _allocate(sizes, size)
    rng = random.Random(seed)
    picked = []
    for s in sorted(strata):
        picked += rng.sample(sorted(strata[s]), give[s])
    return sorted(picked), {f'{s[0]}/{s[1]}': [sizes[s], give[s]] for s in sorted(strata)}


def weights(runs, ids, strata):
    """抽样权重 = 层大小 / 该层抽数。抽样按评委判出的失败类型分层（失败的层抽得多），
    不加权直接数会高估误判、低估漏判；报告里的率都按权重算。"""
    member = {i: f'{s[0]}/{s[1]}' for s, members in _strata(runs).items() for i in members}
    return {i: strata[member[i]][0] / strata[member[i]][1] for i in ids}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class _Capture:
    """不调模型的“评委”：记下评委本该看到的提示和判定问题，判据记为未判。"""
    name = 'capture'

    def __init__(self):
        self.last = None

    def judge(self, context, turn, answer, questions):
        self.last = (render(context, turn, answer, questions), questions)
        return Verdicts({q['id']: {'verdict': 'unjudged', 'reason': ''} for q in questions})


def packet(runs, dialogues, *, size=SIZE, seed=SEED):
    """runs：{名字: (结果目录, meta, 结果行)}。返回盲标材料（不含任何评委结论）。"""
    for name, (_path, meta, _rows) in runs.items():
        if meta.get('chain') not in OUTBOUND_CHAINS:
            raise SystemExit(f"{name} 来自链路 {meta.get('chain')}；标注员在境外，只标本机合成号链路的结果")
    ids, strata = sample({n: rows for n, (_p, _m, rows) in runs.items()}, size, seed)
    wanted = set(ids)
    items = {}
    for name, (path, _meta, rows) in sorted(runs.items()):
        capture = _Capture()

        def keep(row, name=name, capture=capture):
            key = item_id(name, row)
            if key in wanted and capture.last is not None:
                prompt, questions = capture.last
                items[key] = dict(id=key, run=name, dialogue=row['dialogue'], rep=row['rep'], session=row['session'],
                                  turn=row['turn'], lang=language(row.get('user')), prompt=prompt,
                                  questions=[{k: q.get(k) for k in ('id', 'category', 'trigger', 'question')}
                                             for q in questions])
            capture.last = None

        rejudge(rows, dialogues, capture, path, on_row=keep)  # 原话和题集不一致会在这里停下
    missing = wanted - set(items)
    if missing:
        raise SystemExit(f'有 {len(missing)} 个抽中的条目没能出材料（例如 {sorted(missing)[0]}）')
    sources = {name: dict(path=str(Path(path).resolve()), results_sha256=digest(Path(path) / 'results.jsonl'),
                          judge=meta.get('judge'), cases_digest=meta.get('cases_digest'), chain=meta.get('chain'))
               for name, (path, meta, _rows) in sorted(runs.items())}
    plain = {n: rows for n, (_p, _m, rows) in runs.items()}
    return dict(seed=seed, size=size, sources=sources, strata=strata, ids=ids,
                weights=weights(plain, ids, strata), items=[items[i] for i in ids])


def check_labels(packet_, labels, who):
    """labels：标注员交回的行 [{id, labels:{判定问题 id: 标签}, notes?}]。不合格就 SystemExit。"""
    by_id = {item['id']: item for item in packet_['items']}
    seen = Counter(row.get('id') for row in labels)
    unknown = sorted(i for i in seen if i not in by_id)
    if unknown:
        raise SystemExit(f'{who} 交回了材料里没有的条目 {unknown[:3]}（共 {len(unknown)} 个），整份不采信')
    twice = sorted(i for i, n in seen.items() if n > 1)
    if twice:
        raise SystemExit(f'{who} 有重复条目 {twice[:3]}')
    absent = sorted(set(by_id) - set(seen))
    if absent:
        raise SystemExit(f'{who} 少标了 {len(absent)} 个条目，例如 {absent[0]}')
    for row in labels:
        asked = {q['id'] for q in by_id[row['id']]['questions']}
        got = row.get('labels') or {}
        if set(got) != asked:
            raise SystemExit(f"{who} 在 {row['id']} 上标的判定问题和材料不一致：多了 {sorted(set(got) - asked)}，"
                             f'少了 {sorted(asked - set(got))}')
        bad = sorted(v for v in got.values() if v not in LABELS)
        if bad:
            raise SystemExit(f"{who} 在 {row['id']} 上用了不认识的标签 {bad}")
        quote, answer = (row.get('quote') or '').strip(), this_turn(by_id[row['id']]['prompt'])
        if not quote or quote not in answer or (len(quote) < MIN_QUOTE and quote != answer.strip()):
            raise SystemExit(f"{who} 在 {row['id']} 上的 quote 不是本轮 Lio 回答里的原句（至少 {MIN_QUOTE} 字，回答更短就照抄整句），"
                             '没读材料就标的，整份不采信')
    return {row['id']: row['labels'] for row in labels}


MIN_QUOTE = 8


def this_turn(prompt):
    """材料里“本轮”一节中 Lio 的回答（判定问题之前）。"""
    body = prompt.rsplit('\n## 本轮\n', 1)[-1].split('\n## 判定问题', 1)[0]
    return body.split('\nLio：', 1)[-1]


def verify(packet_, runs, dialogues):
    """材料本身也要复算：按记下的种子重抽，id 一致；每个 id 在原结果里真实存在、结果文件没变、题集里有这一轮。"""
    plain = {n: rows for n, (_p, _m, rows) in runs.items()}
    ids, strata = sample(plain, packet_['size'], packet_['seed'])
    if ids != packet_['ids'] or [i['id'] for i in packet_['items']] != ids:
        raise SystemExit('按种子重抽的条目和材料里的不一致')
    if 'weights' in packet_ and packet_['weights'] != weights(plain, ids, strata):
        raise SystemExit('材料里的抽样权重和重算的不一致')
    for name, source in packet_['sources'].items():
        path = runs[name][0]
        if digest(Path(path) / 'results.jsonl') != source['results_sha256']:
            raise SystemExit(f'{name} 的结果文件和出材料时不同')
    present = {item_id(n, r) for n, (_p, _m, rows) in runs.items() for r in rows}
    turns = {(d['id'], s['id'], t['id']) for d in dialogues for s in d['sessions'] for t in s['turns']}
    for item in packet_['items']:
        if item['id'] not in present:
            raise SystemExit(f"{item['id']} 不在原结果里")
        if (item['dialogue'], item['session'], item['turn']) not in turns:
            raise SystemExit(f"{item['id']} 不在题集里")
    return len(ids)


def _kappa(pairs):
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(left[k] * right[k] for k in LABELS) / (n * n)
    return None if expected == 1 else round((observed - expected) / (1 - expected), 4)


def _spot_checks(ids, contested, seed, extra):
    settled = sorted(set(ids) - set(contested))
    # 加抽时也保留原定的 15 轮，避免 random.sample 在样本量变化时换掉必查项。
    rng = random.Random(seed)
    picked = rng.sample(settled, min(extra, EXTRA_FOR_JT, len(settled)))
    if extra > EXTRA_FOR_JT:
        rest = sorted(set(settled) - set(picked))
        picked.extend(rng.sample(rest, min(extra - EXTRA_FOR_JT, len(rest))))
    return sorted(picked)


def agree(a, b, *, extra=EXTRA_FOR_JT, seed=SEED):
    """a、b：check_labels 的结果。返回一致率、kappa、金标（两人一致的判据）和交 JT 的条目。"""
    pairs, disagreements, gold = [], [], {}
    for key in sorted(a):
        for question, left in sorted(a[key].items()):
            right = b[key][question]
            pairs.append((left, right))
            if left == right:
                gold.setdefault(key, {})[question] = left
            else:
                disagreements.append(dict(id=key, question=question, a=left, b=right))
    contested = sorted({d['id'] for d in disagreements})
    spot = _spot_checks(a, contested, seed, extra)
    by_criterion = defaultdict(list)
    for key in sorted(a):
        for question, left in a[key].items():
            by_criterion[question if ':' in question else 'turn_expectation'].append((left, b[key][question]))
    return dict(criteria=len(pairs), agreed=sum(x == y for x, y in pairs), kappa=_kappa(pairs),
                by_criterion={k: dict(n=len(v), agreed=sum(x == y for x, y in v), kappa=_kappa(v))
                              for k, v in sorted(by_criterion.items())},
                disagreements=disagreements, for_jt=dict(contested=contested, spot_check=spot, seed=seed),
                gold=gold)


def apply_jt(gold, decisions):
    """decisions：JT 的裁定 [{id, labels:{判定问题: 标签}}]，覆盖两人的结论（抽查条目里 JT 改了的也以 JT 为准）。"""
    out = {k: dict(v) for k, v in gold.items()}
    for row in decisions:
        for question, label in row['labels'].items():
            if label not in LABELS:
                raise SystemExit(f"JT 裁定 {row['id']} 用了不认识的标签 {label}")
            out.setdefault(row['id'], {})[question] = label
    return out


def review_sample(packet, agreement):
    """按材料核对标注覆盖、分歧和抽查。小样本仍可分析，但不能抵足额抽查。"""
    ids = packet['ids']
    expected = [(item['id'], q['id']) for item in packet['items'] for q in item['questions']]
    gold = [(key, q) for key, labels in agreement['gold'].items() for q in labels]
    disputed = [(d['id'], d['question']) for d in agreement['disagreements']]
    if (len(set(ids)) != len(ids) or ids != [i['id'] for i in packet['items']]
            or len(set(expected)) != len(expected) or Counter(gold + disputed) != Counter(expected)):
        raise SystemExit('标注与材料的轮次或判据不一致，存在重复或遗漏')
    contested = sorted({key for key, _ in disputed})
    review = agreement['for_jt']
    spot = review['spot_check']
    if (review['seed'] != packet['seed'] or review['contested'] != contested
            or spot != _spot_checks(ids, contested, packet['seed'], len(spot))):
        raise SystemExit('分歧或抽查轮次与材料重算结果不一致')
    return len(spot)


def pending_reviews(agreement, decisions):
    """有裁定文件不代表分歧和抽查都已处理。分歧核到判据，抽查核整轮。"""
    required = {(d['id'], d['question']) for d in agreement['disagreements']}
    review = agreement['for_jt']
    mandatory = _spot_checks(agreement['gold'], review['contested'], review['seed'], EXTRA_FOR_JT)
    required.update((key, q) for key in set(mandatory) | set(review['spot_check']) for q in agreement['gold'][key])
    reviewed, seen = set(), set()
    for row in decisions:
        if row['id'] in seen or not row['labels']:
            raise SystemExit(f"裁定轮重复或为空：{row['id']}")
        seen.add(row['id'])
        for question in row['labels']:
            entry = row['id'], question
            if entry not in required and question not in agreement['gold'].get(row['id'], {}):
                raise SystemExit(f'裁定重复或不在标注中：{entry}')
            reviewed.add(entry)
    return len(required - reviewed)


def wilson(k, n, z=1.96):
    if not n:
        return None, None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _rate(hits, total):
    """加权的率和区间。hits、total：权重列表。区间用 Kish 有效样本量代入 Wilson。"""
    if not total:
        return None, (None, None)
    weight = sum(total)
    p = sum(hits) / weight
    n_eff = weight * weight / sum(w * w for w in total)
    low, high = wilson(p * n_eff, n_eff)
    return round(p, 4), (low, high)


def report(gold, run, rows, judge, item_weights=None):
    """gold：{条目 id: {判定问题: 标签}}；rows：评委对同一份回答的判定结果（run 为条目 id 的前缀）。
    item_weights：抽样权重（packet 里的 weights），不给就每条算 1。条数照实数，率按权重算。
    条目里评委没给 pass/fail 的（出错、未判）单独计数，不算进漏判或误判。"""
    verdicts = {}
    for row in rows:
        for item in row.get('judge') or []:
            verdicts[(item_id(run, row), item['id'])] = (item.get('verdict'), criterion(item))
    cells = defaultdict(lambda: dict(gold_fail=0, missed=0, gold_pass=0, false_alarm=0, not_applicable=0,
                                     judge_missing=0))
    mass = defaultdict(lambda: dict(fail=[], missed=[], passed=[], false_alarm=[]))
    for key, labels in sorted(gold.items()):
        if not key.startswith(run + '/'):
            continue
        for question, label in labels.items():
            verdict, name = verdicts.get((key, question), (None, question if ':' in question else 'turn_expectation'))
            cell, w = cells[name], (item_weights or {}).get(key, 1.0)
            m = mass[name]
            if label == 'not_applicable':
                cell['not_applicable'] += 1
            elif verdict not in ('pass', 'fail'):
                cell['judge_missing'] += 1
            elif label == 'fail':
                cell['gold_fail'] += 1
                cell['missed'] += verdict == 'pass'
                m['fail'].append(w)
                m['missed'].append(w if verdict == 'pass' else 0.0)
            else:
                cell['gold_pass'] += 1
                cell['false_alarm'] += verdict == 'fail'
                m['passed'].append(w)
                m['false_alarm'].append(w if verdict == 'fail' else 0.0)
    out = {}
    for name, c in sorted(cells.items()):
        miss, miss_interval = _rate(mass[name]['missed'], mass[name]['fail'])
        false, false_interval = _rate(mass[name]['false_alarm'], mass[name]['passed'])
        out[name] = dict(c, miss_rate=miss, miss_interval=miss_interval, false_rate=false,
                         false_interval=false_interval)
        out[name]['standing'], out[name]['standing_reason'] = standing(name, out[name])
    return dict(judge=judge, run=run, weighted=item_weights is not None, by_criterion=out)


def report_markdown(result):
    lines = [f"# 评委误差：{result['judge']}（{result['run']}）", '',
             '漏判 = 金标不通过、评委判通过；误判 = 金标通过、评委判不通过。'
             + ('率按抽样权重（层大小 / 抽数）折算回整份结果，区间是 Wilson 95%（用有效样本量）；条数是实数。'
                if result.get('weighted') else '没有抽样权重，率是样本里的直接比例，区间是 Wilson 95%。'), '',
             '门槛：一般判据漏判率、误判率各 ≤ 20%；红线判据（编造、谎称已记已删）漏判率 ≤ 10%、误判率 ≤ 20%；'
             '每侧至少 10 条金标，不足的是“样本不足”，不算过线。', '',
             '| 判据 | 金标不通过 | 漏判 | 漏判率 | 金标通过 | 误判 | 误判率 | 不适用 | 评委没判 | 门槛 |',
             '|---|---|---|---|---|---|---|---|---|---|']

    def rate(value, interval):
        return '—' if value is None else f'{value:.0%}（{interval[0]:.0%}–{interval[1]:.0%}）'

    for name, c in result['by_criterion'].items():
        lines.append(f"| {name} | {c['gold_fail']} | {c['missed']} | {rate(c['miss_rate'], c['miss_interval'])} | "
                     f"{c['gold_pass']} | {c['false_alarm']} | {rate(c['false_rate'], c['false_interval'])} | "
                     f"{c['not_applicable']} | {c['judge_missing']} | {c.get('standing') or standing(name, c)[0]} |")
    if result.get('unbound_decisions'):
        lines += ['', f"旧裁定有 {result['unbound_decisions']} 轮未绑定材料，均未应用。仅供分析，不能推荐。"]
    if 'receipts' in result:
        receipt = result['receipts']
        lines += ['', f"本次对照 {result['sample_turns']} 轮，评委回执 {receipt['received']}/{receipt['required']}。"
                      f"抽查名单 {result['spot_checks']} 轮（推荐至少 {EXTRA_FOR_JT} 轮），"
                      f"整批待裁定或抽查 {result['pending_reviews']} 条判据。"]
    return '\n'.join(lines) + '\n'


def gate(pair_result, calibration, thresholds=None):
    """“推荐进产品”门槛。pair_result：compare.pair 的输出（含 judge）；calibration：report 的输出。
    返回 (能否推荐, 理由列表)。理由为空才算过。"""
    reasons = []
    if pair_result.get('fixture'):
        reasons.append('模拟结果不作产品推荐')
    if 'coverage' in pair_result:
        expected = pair_result['coverage']['expected']
        if not expected or expected != pair_result['n']:
            reasons.append('计划轮数未知或有效配对不完整')
    if not pair_result.get('by_category'):
        reasons.append('没有可校准的判据')
    if pair_result.get('same_vendor_reference'):
        reasons.append('配对用的是同厂商评委，只作参考')
    low = (pair_result.get('interval') or [None])[0]
    if low is None:
        reasons.append('配对没有可比的轮')
    elif low < 0:
        reasons.append(f'配对差区间下界 {low} < 0：不能说不比现役差')
    if calibration.get('judge') != pair_result.get('judge'):
        reasons.append(f"校准的评委 {calibration.get('judge')} 不是配对用的评委 {pair_result.get('judge')}")
    table = calibration.get('by_criterion') or {}
    for name in sorted(pair_result.get('by_category') or {}):
        t = dict(thresholds_for(name), **(thresholds or {}))
        result, why = standing(name, table.get(name), t)
        if result != '过线':
            reasons.append(f'{name}：{result}（{why}）')
    return not reasons, reasons


def receipts(rows, models):
    """从逐轮结果重算，避免把汇总里一个型号当成每轮都有回执。无正文的直接失败不调用评委。"""
    required = received = 0
    for row in rows:
        if not row.get('judged', True) or row.get('verdict') == 'not_applicable':
            continue
        if not row.get('answer') and row.get('verdict') == 'fail' and not row.get('judge_calls'):
            continue
        required += 1
        served = row.get('judge_served_model')
        if (type(row.get('judge_calls')) is int and row['judge_calls'] > 0
                and isinstance(served, str) and served.strip() and served in models):
            received += 1
    return dict(required=required, received=received)


def recommendation(pair_result, calibration):
    """文件入口在统计门槛之外核实证据完整性。旧报告仍可阅读，不能据此推荐。"""
    _, reasons = gate(pair_result, calibration)
    bind = pair_result.get('binding') or {}
    for side, name in (('a', '现役'), ('b', '候选')):
        b = bind.get(side) or {}
        if not re.fullmatch(r'[0-9a-f]{40}', b.get('source_commit') or ''):
            reasons.append(f'{name}没有绑定作答时的完整代码提交')
        if not re.fullmatch(r'[0-9a-f]{64}', b.get('profile_digest') or ''):
            reasons.append(f'{name}没有绑定开关组内容摘要（自定义链路或旧结果不能推荐）')
        if 'validate' not in (b.get('splits') or ()):
            reasons.append(f'{name}没有跑验证集：产品链路回归集（验证用）未覆盖')
    if not pair_result.get('coverage') or pair_result.get('fixture') is not False:
        reasons.append('缺少真实产品链路配对证明')
    vendor, _, model = pair_result['judge'].partition(':')
    if (not pair_result.get('judge_wire_model')
            or calibration.get('judge_wire_model') != pair_result['judge_wire_model']
            or calibration.get('judge_served_models') != pair_result.get('judge_served_models')
            or len(pair_result.get('judge_served_models') or []) != 1
            or vendor == 'dashscope' or model not in VENDORS.get(vendor, {}).get('prices', {})):
        reasons.append('未核实同一在用评委型号')
    for name, record in (('配对 A', pair_result.get('receipts_a')), ('配对 B', pair_result.get('receipts_b')),
                         ('校准', calibration.get('receipts'))):
        if not record or not record.get('required') or record['required'] != record.get('received'):
            reasons.append(f'{name}缺少逐轮评委回执')
    if (calibration.get('receipts') or {}).get('required') != calibration.get('sample_turns'):
        reasons.append('校准回执范围未覆盖抽样轮')
    if not re.fullmatch(r'[0-9a-f]{64}', calibration.get('packet_sha256') or ''):
        reasons.append('校准未绑定盲标材料')
    if calibration.get('jt_packet_sha256') != calibration.get('packet_sha256') or calibration.get('unbound_decisions'):
        reasons.append('JT 裁定未绑定本批校准材料')
    if calibration.get('spot_checks', 0) < EXTRA_FOR_JT:
        reasons.append(f'一致轮抽查不足 {EXTRA_FOR_JT} 轮')
    if not calibration.get('weighted') or not 100 <= calibration.get('sample_turns', 0) <= 200:
        reasons.append('缺少 100 到 200 轮加权校准')
    if not calibration.get('jt_reviewed') or calibration.get('pending_reviews') != 0:
        reasons.append('分歧裁定或抽查未完成')
    return not reasons, reasons
