"""只评判：拿一次已经跑完的作答结果，换评委重新判（#2648 E-3）。

产品链路作答一次（``run --judge none``），之后可以用不同评委、不同口径反复判同一批回答：
多家评委比对、人工标注校准评委的漏判和误判，都不必再花作答的钱，也保证几家评委判的是同一份回答。

每行按题集里的那一轮重算代码判据和评委判据；评委看到的上下文和作答时一样：本会话此前各轮的原话与回答、
执行器记录的系统状态和本轮操作、本轮模型手里的资料（行里的 ``evidence``，旧结果没有就从 ``model-inputs/`` 现抽）。
"""
from decimal import Decimal
from pathlib import Path

from eval.multiturn.evidence import from_files
from eval.multiturn.runner import judge_turn, ops_known_at_answer

MISSING = 'inputs_missing'  # 行里有 model_inputs 但一个文件也找不到：资料是空的，不是“本轮没有”


def _turns(dialogue):
    """(session_id, turn_id) -> (历史键, turn)。"""
    out = {}
    for session in dialogue['sessions']:
        key = session.get('resume') or session['id']
        for turn in session['turns']:
            out[(session['id'], turn['id'])] = (key, turn)
    return out


def _answer_time(row, previous, dialogue):
    """(评委该看的状态, 评委该看的本轮操作)。带操作的轮要看作答当时的状态，操作是作答之后才执行的。

    新结果行里有 state_at_answer。旧行没有：用同一段、同一次里**紧挨着的上一轮**执行后的状态代替（不含作答期间产品
    自己写的记忆）；本轮是整段第一轮且题里没有预置记忆时就是空。推不出来（包括结果里缺了上一轮）就拒判，
    不拿执行后的状态或更早一轮的状态顶替。previous：(上一行的 (会话, 轮), 那一行执行后的状态)，没有则为 None。"""
    state = dict(row.get('state') or {})
    ops = row.get('ops') or []
    if not ops:
        return state, ops
    known = ops_known_at_answer(ops)
    if 'state_at_answer' in row:
        return dict(row['state_at_answer']), known
    order = list(_turns(dialogue))
    index = order.index((row['session'], row['turn']))
    if index and previous is not None and previous[0] == order[index - 1]:
        return dict(previous[1]), known
    if not index and not dialogue['setup'].get('memory'):
        return ({**state, 'memory': []} if 'memory' in state else {}), known
    raise SystemExit(f"{row['dialogue']}/{row['session']}/{row['turn']} 带操作，但结果里没有作答当时的记忆状态，也推不出来，拒绝评判")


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
            state, ops = _answer_time(row, previous, dialogue)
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
