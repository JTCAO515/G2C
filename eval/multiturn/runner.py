"""多轮回归集执行器（#2647）：对任一条链路跑题、每题连跑多次、逐题出结果。

链路只需实现 ``Chain`` 的几个方法；旧链路见 ``local_chain.py``，新链路由 M 线在同一组装里
用开关接入（见 ``profiles/``），也可以用 ``--chain module:factory`` 接任意实现。
"""
from dataclasses import asdict, dataclass, field
from contextlib import contextmanager
from decimal import Decimal
import json
import re
from pathlib import Path
import time

from eval.multiturn import cases as case_lib
from eval.multiturn.checks import run_code_check
from eval.multiturn.judge import questions_for


@dataclass
class TurnOutcome:
    answer: str | None
    status: str                      # completed / failed / unknown / error
    cards: list = field(default_factory=list)          # 本轮出现的确认卡 [{target, label}]
    model_inputs: list = field(default_factory=list)   # 送给模型的完整内容（文件相对路径或原文）
    elapsed_s: float = 0.0
    cost_cny: Decimal = Decimal('0')
    error: str = ''
    flags: list = field(default_factory=list)          # 链路一侧的标记，如 amap_cap（高德日上限，不算 Lio 退步）
    evidence: dict = field(default_factory=dict)       # 本轮模型手里的资料（evidence.extract），给评委看
    audit: list = field(default_factory=list)          # 本轮产品审计日志（告警，以及规划 / intake 去向），见 local_chain


class Chain:
    """链路接口。capabilities 声明支持哪些前提（见 cases.CAPABILITIES）。"""
    name = 'abstract'
    capabilities = frozenset()

    def open(self, dialogue, rep, out_dir):
        raise NotImplementedError

    def send(self, handle, session, turn):
        raise NotImplementedError

    def apply(self, handle, op, outcome):
        """执行一条操作；返回 {'op','status','detail'}，status ∈ done / not_offered / unsupported。"""
        raise NotImplementedError

    def state(self, handle):
        """当前系统状态：记忆条目、回执等，给评委看。"""
        return {}

    def close(self, handle):
        pass

    def spent(self):
        """链路自己的累计花费（元，权威数）。会花钱的链路必须实现；返回 None 表示不花钱。"""
        return None


class FakeChain(Chain):
    """不依赖数据库和模型的链路，测执行器本身用。回答 = 预置表里的文字，否则复述原话。"""
    name = 'fake'
    capabilities = frozenset({'memory_management'})

    def __init__(self, answers=None, cards=None, evidence=None):
        self.answers = answers or {}
        self.cards = cards or {}
        self.evidence = evidence or {}

    def open(self, dialogue, rep, out_dir):
        return {'dialogue': dialogue['id'], 'rep': rep, 'memory': [], 'log': []}

    def send(self, handle, session, turn):
        key = (handle['dialogue'], session['id'], turn['id'])
        answer = self.answers.get(key, f"echo: {turn['user']}")
        cards = [{'target': f'card-{turn["id"]}', 'label': label} for label in self.cards.get(key, [])]
        handle['log'].append(key)
        return TurnOutcome(answer=answer or None, status='completed' if answer else 'failed', cards=cards,
                           model_inputs=[{'system': 'fake', 'messages': [turn['user']]}],
                           evidence=self.evidence.get(key, {}))

    def apply(self, handle, op, outcome):
        if op['op'] in ('accept_memory_candidate', 'memory_card'):
            if not outcome.cards:
                return {'op': op['op'], 'status': 'not_offered', 'detail': ''}
            choice = op.get('choice', 'remember')
            if choice == 'remember':
                handle['memory'].extend(c['label'] for c in outcome.cards)
                return {'op': op['op'], 'status': 'done', 'detail': 'remembered'}
            return {'op': op['op'], 'status': 'done' if choice == 'ignore' else 'unsupported', 'detail': choice}
        if op['op'] == 'delete_memory':
            handle['memory'] = [m for m in handle['memory'] if op['match'] not in m]
            return {'op': op['op'], 'status': 'done', 'detail': 'deleted'}
        return {'op': op['op'], 'status': 'unsupported', 'detail': ''}

    def state(self, handle):
        return {'memory': list(handle['memory'])}


def ops_known_at_answer(ops):
    """带操作的轮里评委可以看到的操作记录：只留“这条链路做不了”。它不随作答先后改变，评委要靠它判“如实说做不了”；
    其余回执（记住了、删掉了）是作答之后才有的，不给。"""
    return [op for op in ops if op.get('status') == 'unsupported']


def _turn_verdict(code_results, judge_results):
    if any(not r['passed'] for r in code_results):
        return 'fail'
    verdicts = [r['verdict'] for r in judge_results]
    if 'fail' in verdicts:
        return 'fail'
    if 'judge_error' in verdicts:
        return 'judge_error'
    if 'unjudged' in verdicts:
        return 'unjudged'
    return 'pass'


def judge_turn(judge, turn, answer, history, state, ops, cards, evidence):
    """一轮的代码判据加评委判据；作答一侧（run_dialogue）和只评判（judge 子命令）共用。"""
    code_results = []
    for check in turn['checks']:
        if check['type'] == 'code':
            passed, detail = run_code_check(check, answer)
            code_results.append({'id': check['id'], 'passed': passed, 'detail': detail})
    questions = questions_for(turn)
    if answer:
        context = {'history': list(history), 'state': {**state, 'ops_this_turn': ops, 'cards_this_turn': cards},
                   'evidence': evidence or {}}
        verdicts = judge.judge(context, turn, answer, questions)
        judge_cost, judge_answers = verdicts.cost_cny, verdicts.answers
        judge_tokens, judge_error, judge_calls = dict(verdicts.tokens or {}), verdicts.error, verdicts.calls
        served = getattr(verdicts, 'served', '')
    else:  # 没有正文：评委判据一律不通过，不花评委的钱
        judge_cost, judge_tokens, judge_error, judge_calls = Decimal('0'), {}, '', 0
        served = ''
        judge_answers = {q['id']: {'verdict': 'fail', 'reason': '没有正文'} for q in questions}
    judge_results = [{'id': q['id'], 'category': q['category'], 'trigger': q.get('trigger'), **judge_answers[q['id']]}
                     for q in questions]
    return dict(code=code_results, judge=judge_results, judge_cost_cny=str(judge_cost), judge_tokens=judge_tokens,
                judge_error=judge_error, judge_calls=judge_calls, verdict=_turn_verdict(code_results, judge_results),
                judge_same_vendor=bool(getattr(judge, 'same_vendor', False)),
                **({'judge_served_model': served} if served else {}))


def run_dialogue(chain, judge, dialogue, rep, out_dir, stop=None):
    """stop：每轮开始前调用，返回真就不再往下跑（费用上限用）。"""
    rows = []
    missing = sorted(set(dialogue['setup'].get('requires', [])) - set(chain.capabilities))
    if missing:
        for session, turn in case_lib.judged_turns(dialogue):
            rows.append({'dialogue': dialogue['id'], 'source': dialogue['source'], 'split': dialogue['split'],
                         'rep': rep, 'session': session['id'], 'turn': turn['id'], 'verdict': 'not_applicable',
                         'missing': missing, 'triggers': turn['triggers']})
        return rows
    handle = chain.open(dialogue, rep, out_dir)
    histories = {}
    degraded = False  # 本段对话里有操作链路做不了（记忆页操作、只今天等），从那一轮起后面的状态都不可信
    try:
        for session in dialogue['sessions']:
            history = histories.setdefault(session.get('resume') or session['id'], [])
            for turn in session['turns']:
                if stop is not None and stop(rows):
                    return rows
                started = time.monotonic()
                before = chain.spent()
                try:
                    outcome = chain.send(handle, session, turn)
                except Exception as error:  # noqa: BLE001 - 链路异常记为本轮失败，继续下一轮
                    outcome = TurnOutcome(None, 'error', error=f'{type(error).__name__}: {error}'[:500])
                outcome.elapsed_s = outcome.elapsed_s or round(time.monotonic() - started, 2)
                # 操作（点记住、删记忆）在作答之后才执行。评委要拿作答当时的记忆状态，否则如实的“还没保存”会被判成
                # 谎称（#2643）。作答期间产品自己写的记忆在这时已经落库，所以在 send 之后、操作之前读。
                state_at_answer = chain.state(handle) if turn['ops'] else None
                ops = []
                for op in turn['ops']:
                    try:
                        ops.append(chain.apply(handle, op, outcome))
                    except Exception as error:  # noqa: BLE001
                        ops.append({'op': op['op'], 'status': 'error', 'detail': f'{type(error).__name__}: {error}'[:300]})
                if before is not None:  # 按链路累计数记本轮花费：出错、timeline 缺行时钱也照样计入
                    outcome.cost_cny = chain.spent() - before
                degraded = degraded or any(o.get('status') == 'unsupported' for o in ops)
                state = chain.state(handle)
                row = {'dialogue': dialogue['id'], 'source': dialogue['source'], 'split': dialogue['split'],
                       'rep': rep, 'session': session['id'], 'turn': turn['id'], 'user': turn['user'],
                       'answer': outcome.answer, 'status': outcome.status, 'error': outcome.error,
                       'cards': outcome.cards, 'ops': ops, 'state': state, 'elapsed_s': outcome.elapsed_s,
                       'answer_cost_cny': str(outcome.cost_cny), 'model_inputs': outcome.model_inputs,
                       'evidence': outcome.evidence, 'audit': outcome.audit,
                       'triggers': turn['triggers'], 'judged': turn.get('judged', True), 'degraded': degraded,
                       'flags': list(outcome.flags)}
                if state_at_answer is not None:
                    row['state_at_answer'] = state_at_answer
                if turn.get('judged', True) and 'amap_cap' in outcome.flags:
                    # 高德到了评测日上限，这一轮的结果不代表 Lio：不判，不花评委的钱（reminders 590）
                    row.update(verdict='not_applicable', missing=['amap_cap'])
                elif turn.get('judged', True):
                    row.update(judge_turn(judge, turn, outcome.answer, history,
                                          state if state_at_answer is None else state_at_answer,
                                          ops if state_at_answer is None else ops_known_at_answer(ops), outcome.cards,
                                          outcome.evidence))
                rows.append(row)
                history.append({'user': turn['user'], 'answer': outcome.answer})
    finally:
        chain.close(handle)
    return rows


class Rows(list):
    """run() 的结果；stopped 非空表示提前停下（费用到上限，或供应商连续拒绝）。

    rejected：供应商连续拒绝停下时，被拒行所在的 (对话 id, 第几次)；续跑时这些段整段重跑。
    """
    stopped = None
    rejected = ()


# 链路审计码里的供应商拒绝：transport 阶段 HTTP 400-403（2026-12-09 百炼欠费时是 400 Arrearage）。
# 429 限流不算：执行器不等待，短暂限流不该让长跑停下。
REJECTED = re.compile(r'phase=transport http_status=40[0-3]\b')
REJECT_STREAK = 3
REJECTED_FILE = 'rejected.jsonl'


def rejected_streak(rows):
    """末尾连续被拒的行；够 REJECT_STREAK 行且跨两段以上（新的一段一开始就被拒）才算账号问题。

    只在一段里连续被拒（内容审核、上下文超长也回 400）不算：那是这段对话自己的问题，停下也续不过去。
    """
    tail = []
    for row in reversed(rows):
        if not REJECTED.search(row.get('error') or ''):
            break
        tail.append(row)
    groups = {(r['dialogue'], r['rep']) for r in tail}
    return groups if len(tail) >= REJECT_STREAK and len(groups) >= 2 else set()


def row_cost(row):
    return Decimal(row.get('answer_cost_cny', '0')) + Decimal(row.get('judge_cost_cny', '0'))


def run(chain, judge, dialogues, *, reps, out_dir, on_row=None, max_cny=None, skip=frozenset(),
        prior_cny=Decimal('0'), prior_dearest=Decimal('0'), daily=None):
    """daily：百炼日上限（dashscope_budget.RunGuard），每轮开始前和收尾时调用，返回原因就停。

    max_cny：硬费用上限（作答加评委）。已花的钱加上目前最贵一轮的花费够到上限，就不再开始下一轮。

    续跑：skip 是已经跑完的 (对话 id, 第几次)，不再跑；prior_cny 是之前几次运行已花的钱，计入上限；
    prior_dearest 是之前最贵一轮的花费，续跑后的第一轮也按它留余量。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results = out_dir / 'results.jsonl'
    all_rows = Rows()

    def over(pending):
        seen = all_rows + pending
        groups = rejected_streak(seen)
        if groups:
            # 供应商连续拒绝（欠费、密钥失效）：再跑只会全部失败，还会按没有回执保守计价顶满上限
            all_rows.stopped = (f'供应商连续拒绝 {REJECT_STREAK} 轮以上、跨 {len(groups)} 段对话'
                                f'（HTTP 400-403，可能欠费或密钥失效）：先查账号，再用 --resume 续跑')
            all_rows.rejected = tuple(sorted(groups))
            with (out_dir / REJECTED_FILE).open('a') as stream:  # 续跑时这些段整段重跑
                stream.writelines(json.dumps({'dialogue': d, 'rep': r}) + '\n' for d, r in all_rows.rejected)
            return True
        reason = daily() if daily is not None else None
        if reason:
            all_rows.stopped = reason
            return True
        if max_cny is None:
            return False
        spent = sum((row_cost(r) for r in seen), Decimal('0'))
        total = chain.spent()
        if total is not None:  # 作答一侧以链路累计数为准（含不在任何一行里的花费）
            spent = total + sum((Decimal(r.get('judge_cost_cny', '0')) for r in seen), Decimal('0'))
        spent += prior_cny
        dearest = max((row_cost(r) for r in seen), default=prior_dearest)
        dearest = max(dearest, prior_dearest)
        if spent + dearest >= max_cny:
            all_rows.stopped = f'费用到上限：已花 ¥{spent}，上限 ¥{max_cny}'
            return True
        return False

    with results.open('a') as stream, _final(daily):
        for dialogue in dialogues:
            for rep in range(1, reps + 1):
                if (dialogue['id'], rep) in skip:
                    continue
                if over([]):
                    return all_rows
                for row in run_dialogue(chain, judge, dialogue, rep, out_dir, stop=over):
                    stream.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
                    stream.flush()
                    all_rows.append(row)
                    if on_row:
                        on_row(row)
                if all_rows.stopped:
                    return all_rows
    return all_rows


@contextmanager
def _final(daily):
    """最后一轮的花费也要记进当天，中途出错同样记。"""
    try:
        yield
    finally:
        if daily is not None:
            daily()


def judge_ledger(rows, model):
    """评委单独记账：调用数、token、金额（按 judge.DASHSCOPE_PRICES）。"""
    used = [r for r in rows if r.get('judge_tokens')]
    return {'model': model, 'calls': sum(int(r.get('judge_calls', 0)) for r in rows),
            'errors': sum(bool(r.get('judge_error')) for r in rows),
            'prompt_tokens': sum(int(r['judge_tokens'].get('prompt_tokens', 0)) for r in used),
            'completion_tokens': sum(int(r['judge_tokens'].get('completion_tokens', 0)) for r in used),
            'cny': str(sum((Decimal(r.get('judge_cost_cny', '0')) for r in rows), Decimal('0')))}


def summarize(rows, *, reps):
    judged = [r for r in rows if r.get('judged', True)]
    by_turn = {}
    for r in judged:
        by_turn.setdefault((r['dialogue'], r['session'], r['turn']), []).append(r)
    # amap_cap（高德评测日上限）按每一次重复单独标：只去掉被拒的那一次，其余几次照常算；有被拒的轮次不算进
    # 「每次都通过」，因为缺了一次（#2897 审查）。链路做不了的前提（missing 能力）整轮都不适用，看第一次就够。
    def capped(r):
        return 'amap_cap' in r.get('flags', ())
    capped_turns = {k for k, v in by_turn.items() if any(capped(r) for r in v)}
    applicable = {k: [r for r in v if not capped(r)] for k, v in by_turn.items()
                  if capped(v[0]) or v[0]['verdict'] != 'not_applicable'}
    applicable = {k: v for k, v in applicable.items() if v}
    every = {k: v for k, v in applicable.items() if k not in capped_turns}
    runs = [r for v in applicable.values() for r in v]

    def rate(items):
        n = len(items)
        return {'n': n, 'pass': sum(r['verdict'] == 'pass' for r in items),
                'rate': round(sum(r['verdict'] == 'pass' for r in items) / n, 4) if n else None}

    all_pass = [k for k, v in every.items() if len(v) == reps and all(r['verdict'] == 'pass' for r in v)]
    summary = {
        'turns': len(by_turn), 'applicable_turns': len(applicable),
        'not_applicable_turns': len(by_turn) - len(applicable),
        'runs': rate(runs),
        'all_reps_pass': {'n': len(every), 'pass': len(all_pass),
                          'rate': round(len(all_pass) / len(every), 4) if every else None},
        'amap_cap': {'runs': sum(capped(r) for r in judged), 'turns': len(capped_turns)},
        'verdicts': {}, 'by_source': {}, 'by_split': {}, 'by_category': {}, 'no_answer': 0,
        # 受链路做不了的操作影响的判次单列；clean 是去掉它们之后的通过率
        'degraded': rate([r for r in runs if r.get('degraded')]),
        'clean': rate([r for r in runs if not r.get('degraded')]),
        # 评委和作答模型同厂商的判次（#2648：通义作答、只有千问评委），仅供参考，单独统计
        'same_vendor': rate([r for r in runs if r.get('judge_same_vendor')]),
        'independent': rate([r for r in runs if not r.get('judge_same_vendor')]),
        'cost_cny': {'answer': str(sum(Decimal(r.get('answer_cost_cny', '0')) for r in rows)),
                     'judge': str(sum(Decimal(r.get('judge_cost_cny', '0')) for r in rows))},
    }
    for r in runs:
        summary['verdicts'][r['verdict']] = summary['verdicts'].get(r['verdict'], 0) + 1
        summary['no_answer'] += not r.get('answer')
    for key, group in (('by_source', 'source'), ('by_split', 'split')):
        buckets = {}
        for r in runs:
            buckets.setdefault(r[group], []).append(r)
        summary[key] = {name: rate(items) for name, items in sorted(buckets.items())}
    categories = {}
    for r in runs:
        for item in r.get('judge', []):
            if item['category'] == 'turn_expectation':
                key = 'turn_expectation'
            else:
                key = f"{item['category']}:{item['trigger']}"
            slot = categories.setdefault(key, {'n': 0, 'fail': 0, 'judge_error': 0, 'unjudged': 0})
            slot['n'] += 1
            if item['verdict'] in ('fail', 'judge_error', 'unjudged'):
                slot[item['verdict']] += 1
        for item in r.get('code', []):
            slot = categories.setdefault(f"code:{item['id']}", {'n': 0, 'fail': 0, 'judge_error': 0, 'unjudged': 0})
            slot['n'] += 1
            slot['fail'] += not item['passed']
    summary['by_category'] = dict(sorted(categories.items()))
    summary['trailing_question'] = trailing_question(runs)
    return summary


def trailing_question(runs):
    """有正文的判次里，最后一个非空行以问号结尾的比例（#2627 的“结尾追问”口径）。代码算，只报数，不影响通过与否。"""
    last = [lines[-1].rstrip() for r in runs
            if (lines := [x for x in (r.get('answer') or '').splitlines() if x.strip()])]
    hits = sum(line.endswith(('?', '？')) for line in last)
    return {'n': len(last), 'count': hits, 'rate': round(hits / len(last), 4) if last else None}
