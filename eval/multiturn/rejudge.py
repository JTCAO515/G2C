"""只评判：拿一次已经跑完的作答结果，换评委重新判（#2648 E-3）。

产品链路作答一次（``run --judge none``），之后可以用不同评委、不同口径反复判同一批回答：
多家评委比对、人工标注校准评委的漏判和误判，都不必再花作答的钱，也保证几家评委判的是同一份回答。

每行按题集里的那一轮重算代码判据和评委判据；评委看到的上下文和作答时一样：本会话此前各轮的原话与回答、
执行器记录的系统状态和本轮操作、本轮模型手里的资料（行里的 ``evidence``，旧结果没有就从 ``model-inputs/`` 现抽）。
"""
from decimal import Decimal
from pathlib import Path

from eval.multiturn.evidence import from_files
from eval.multiturn.runner import FakeChain, TurnOutcome, judge_turn, ops_known_at_answer

MISSING = 'inputs_missing'  # 行里有 model_inputs 但一个文件也找不到：资料是空的，不是“本轮没有”


def _turns(dialogue):
    """(session_id, turn_id) -> (历史键, turn)。"""
    out = {}
    for session in dialogue['sessions']:
        key = session.get('resume') or session['id']
        for turn in session['turns']:
            out[(session['id'], turn['id'])] = (key, turn)
    return out


def _answer_time(row, previous, dialogue, turn):
    """(评委该看的状态, 评委该看的本轮操作)。带操作的轮要看作答当时的状态，操作是作答之后才执行的。

    旧行若操作没有写入，执行后的状态仍包含作答期间产品自己写的记忆。
    previous 是紧邻上一行的 (会话和轮次, 操作后的状态)，按对话和重复次数隔离。"""
    where = f"{row['dialogue']}/{row['session']}/{row['turn']}"
    planned = turn.get('ops', [])
    ops = row.get('ops', [])
    if (not isinstance(ops, list) or len(ops) != len(planned)
            or any(not isinstance(result, dict) or result.get('op') != op['op']
                   or result.get('status') not in ('done', 'not_offered', 'unsupported', 'error')
                   for op, result in zip(planned, ops))):
        raise SystemExit(f"{where} 的操作记录与题集不一致，拒绝评判")
    if not ops:
        return dict(row.get('state') or {}), ops
    known = ops_known_at_answer(ops)
    if 'state_at_answer' in row:
        snapshot = row['state_at_answer']
        if not isinstance(snapshot, dict) or 'memory' not in snapshot:
            raise SystemExit(f"{where} 作答时的记忆快照无效，拒绝评判")
        return dict(snapshot), known
    state = row.get('state')
    if not isinstance(state, dict) or 'memory' not in state or any(r['status'] == 'error' for r in ops):
        raise SystemExit(f"{where} 作答当时的记忆状态推不出来，拒绝评判")
    if all(result['status'] in ('not_offered', 'unsupported') or op.get('choice') == 'ignore'
           for op, result in zip(planned, ops)):
        return dict(state), known
    order = list(_turns(dialogue))
    index = order.index((row['session'], row['turn']))
    if index and previous is not None and previous[0] == order[index - 1]:
        before = previous[1]
    elif not index and not dialogue['setup'].get('memory'):
        before = {**state, 'memory': []}
    else:
        raise SystemExit(f"{where} 作答当时的记忆状态推不出来，拒绝评判")
    # 旧版合成结果只存文本，可按原操作核对。产品结果含槽位和版本，不能从操作后快照推断作答时的写入。
    if not _explained_change(before, state, planned, ops, row.get('cards')):
        raise SystemExit(f"{where} 作答当时的记忆状态推不出来，拒绝评判")
    return dict(before), known


def _explained_change(before, after, planned, ops, cards):
    memory = before.get('memory') if isinstance(before, dict) else None
    if not isinstance(memory, list) or not all(isinstance(m, str) for m in memory):
        return False
    if cards is not None and (not isinstance(cards, list) or any(
            not isinstance(c, dict) or not isinstance(c.get('label'), str) for c in cards)):
        return False
    chain = FakeChain()
    handle = {'memory': list(memory)}
    outcome = TurnOutcome(None, 'completed', cards=cards or [])
    for op, result in zip(planned, ops):
        if chain.apply(handle, op, outcome) != result:
            return False
    return handle['memory'] == after['memory']


def _evidence(row, answers_dir):
    if row.get('evidence'):
        return row['evidence']
    names = [n for n in row.get('model_inputs') or [] if isinstance(n, str)]
    for base in (answers_dir, answers_dir.parent):  # merge 后路径写成「分片目录名/原路径」，相对上一级
        if any((base / n).exists() for n in names):
            return from_files(base, names)
    return {MISSING: True} if names else {}


def rejudge(rows, dialogues, judge, answers_dir, *, max_cny=None, on_row=None):
    """rows：作答结果（results.jsonl 的行，按原顺序）。返回 (新行, 停下原因或 None)。

    上限和 run 一样留余量：已花的钱加上目前最贵的一次评委调用够到上限，就停在下一轮之前。"""
    answers_dir = Path(answers_dir)
    by_id = {d['id']: d for d in dialogues}
    histories, out, spent, dearest = {}, [], Decimal('0'), Decimal('0')
    after = {}  # (对话, 第几次) -> 上一轮执行完操作后的状态
    for row in rows:
        previous = after.get((row['dialogue'], row.get('rep')))
        if 'state' in row:
            after[(row['dialogue'], row['rep'])] = ((row['session'], row['turn']), row['state'])
        dialogue = by_id.get(row['dialogue'])
        if dialogue is None:
            raise SystemExit(f"结果里的对话 {row['dialogue']} 不在题集里（题集变了？）")
        if row.get('verdict') == 'not_applicable' and 'amap_cap' not in row.get('flags', ()):
            out.append(dict(row))
            continue
        key, turn = _turns(dialogue)[(row['session'], row['turn'])]
        if row.get('user') not in (None, turn['user']):  # 旅客原话必须是题集里的合成原话，不能换成别的文本再送评委
            raise SystemExit(f"{row['dialogue']}/{row['session']}/{row['turn']} 的原话和题集不一致，拒绝评判")
        history = histories.setdefault((row['dialogue'], row['rep'], key), [])
        if row.get('verdict') == 'not_applicable':
            # 高德到日上限的一轮（#2897）：照常作答过但不判；后面各轮的历史要带上它
            out.append(dict(row))
            history.append({'user': row.get('user', turn['user']), 'answer': row.get('answer')})
            continue
        new = dict(row)
        new.pop('judge_served_model', None)  # 换评委重判，上一个评委的实际型号不能带过来
        # 作答的钱在原结果里已经记过；这里只记评委的钱，原数留档
        new['answer_cost_cny'], new['answer_cost_cny_source'] = '0', row.get('answer_cost_cny', '0')
        if turn.get('judged', True):
            if max_cny is not None and spent + dearest >= max_cny:
                return out, f'评委费用到上限：已花 ¥{spent}，单次最多 ¥{dearest}，上限 ¥{max_cny}'
            evidence = _evidence(row, answers_dir)
            state, ops = _answer_time(row, previous, dialogue, turn)
            new.update(judge_turn(judge, turn, row.get('answer'), history, state, ops,
                                  row.get('cards') or [], evidence))
            new['evidence'] = evidence
            cost = Decimal(new['judge_cost_cny'])
            spent, dearest = spent + cost, max(dearest, cost)
        history.append({'user': row.get('user', turn['user']), 'answer': row.get('answer')})
        out.append(new)
        if on_row is not None:
            on_row(new)
    return out, None
