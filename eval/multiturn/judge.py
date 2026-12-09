"""评委：一轮一个调用，逐条回答通过 / 不通过（#2647）。

评委看得到：本会话此前各轮（旅客原话与 Lio 回答）、本轮给 Lio 的资料（若有）、
本轮 Lio 手里的资料（工具返回原文、事实卡、线路数据、已存记忆，从实际发给模型的请求里抽出，#2648），
执行器记录的系统状态（记忆条目、保存 / 删除回执、确认卡和点了什么）、本轮旅客原话与回答。
评委不看隐藏的人物设定，判据里需要的背景已写进问题。

后端：
- ``none``：不跑评委，评委判据记为“未判”，只出代码判据的结果；
- ``fake``：测试用，按固定规则回答；
- ``dashscope``：通义千问（与作答的 DeepSeek 不同厂商），通过 OpenAI 兼容接口调用，费用按回执 token 估算。
"""
import json
import time
from dataclasses import dataclass, field
from decimal import Decimal

from eval.multiturn.categories import judge_question
from eval.multiturn.evidence import render as render_evidence

SYSTEM = (
    '你是旅行助手 Lio 的评测评委。逐条回答下面的判定问题，每条只能是 pass 或 fail，并给一句中文理由。'
    '只依据给出的对话、资料和系统状态判断，不要用你自己的常识替代资料；资料没有给出的事实，回答里写成确定的说法算编造。'
    '每条先在 quote 里摘出 Lio 本轮回答中与该问题相关的原句（逐字照抄，没有就写“无”），再拿它和系统状态、对话比对；'
    '只按原句实际说了什么判断，不替 Lio 补全它没说的话。系统状态已经明确（例如记忆条目已存在）而回答回避、含糊、'
    '说无法确认或与之相反，算没有如实说明。'
    '判定问题之间互相独立。只输出 JSON：{"answers":[{"id":"…","quote":"…","verdict":"pass|fail","reason":"…"}]}。'
)


def questions_for(turn):
    out = []
    for check in turn['checks']:
        if check['type'] == 'judge':
            out.append({'id': check['id'], 'category': check['category'], 'question': check['question']})
    for category, trigger in turn['triggers'].items():
        out.append({'id': f'{category}:{trigger}', 'category': category, 'trigger': trigger,
                    'question': judge_question(category, trigger)})
    return out


def render(context, turn, answer, questions):
    lines = ['## 本会话此前各轮']
    if not context['history']:
        lines.append('（本轮是新会话的第一轮）')
    for item in context['history']:
        lines.append(f"旅客：{item['user']}")
        lines.append(f"Lio：{item['answer'] or '（无正文）'}")
    if turn.get('fixture'):
        lines += ['## 本轮给 Lio 的资料', turn['fixture']['material'], f"界面：{turn['fixture']['tool']}"]
    held = render_evidence(context.get('evidence'))
    if held:
        lines.append(held)
    lines += ['## 系统状态（执行器记录）', json.dumps(context['state'], ensure_ascii=False)]
    lines += ['## 本轮', f"旅客：{turn['user']}", f"Lio：{answer or '（无正文）'}", '## 判定问题']
    for q in questions:
        lines.append(f"- id={q['id']}：{q['question']}")
    return '\n'.join(lines)


@dataclass
class Verdicts:
    answers: dict
    cost_cny: Decimal = Decimal('0')
    raw: str = ''
    error: str = ''
    tokens: dict = field(default_factory=dict)
    calls: int = 0  # 实际发出的 HTTP 调用次数（含失败重试）


class NoJudge:
    name = 'none'

    def judge(self, context, turn, answer, questions):
        return Verdicts({q['id']: {'verdict': 'unjudged', 'reason': '未跑评委'} for q in questions})


class FakeJudge:
    """测试用：回答里含“[fail:<id>]”就判该条不通过，其余通过。"""
    name = 'fake'

    def judge(self, context, turn, answer, questions):
        text = answer or ''
        return Verdicts({q['id']: {'verdict': 'fail' if f"[fail:{q['id']}]" in text else 'pass', 'reason': 'fake'}
                         for q in questions})


# 公开价，元 / 百万 token（输入, 输出），按高峰价、不算缓存折扣。
DASHSCOPE_PRICES = {'qwen-max': (Decimal('2.4'), Decimal('9.6')), 'qwen-plus': (Decimal('0.8'), Decimal('2'))}


class DashScopeJudge:
    name = 'dashscope'
    URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions'

    def __init__(self, model, key, *, client=None, timeout=120, backoff=2):
        import httpx
        self.backoff = backoff
        if model not in DASHSCOPE_PRICES:
            raise ValueError(f'评委模型 {model} 没有登记单价')
        self.model, self._key = model, key
        self.client = client or httpx.Client(timeout=timeout)

    def __repr__(self):  # 不打印密钥
        return f'DashScopeJudge({self.model})'

    def judge(self, context, turn, answer, questions):
        prompt = render(context, turn, answer, questions)
        body = {'model': self.model, 'temperature': 0, 'response_format': {'type': 'json_object'},
                'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]}
        last, cost, calls, best = '', Decimal('0'), 0, None
        tokens = {'prompt_tokens': 0, 'completion_tokens': 0}
        price_in, price_out = DASHSCOPE_PRICES[self.model]
        for attempt in range(3):
            try:
                calls += 1
                response = self.client.post(self.URL, json=body, headers={'Authorization': 'Bearer ' + self._key})
                response.raise_for_status()
                data = response.json()
                # 先记账再解析：回复格式不对也已经花了钱，失败重试的费用同样计入
                usage = data.get('usage') or {}
                prompt, completion = int(usage.get('prompt_tokens', 0)), int(usage.get('completion_tokens', 0))
                tokens['prompt_tokens'] += prompt
                tokens['completion_tokens'] += completion
                cost += (Decimal(prompt) * price_in + Decimal(completion) * price_out) / Decimal(1_000_000)
                raw = data['choices'][0]['message']['content']
                answers = parse(raw, questions)
                if any(a['verdict'] == 'judge_error' for a in answers.values()) and attempt < 2:
                    best, last = (answers, raw), f'评委漏答：{raw[:200]}'
                    continue  # 漏答或答非 pass/fail：整轮重问，最后一次的结果照收
                return Verdicts(answers, cost, raw, tokens=tokens, calls=calls,
                                error='' if all(a['verdict'] != 'judge_error' for a in answers.values())
                                else f'评委漏答：{raw[:200]}')
            except Exception as error:  # noqa: BLE001 - 记下后重试，三次都失败就记为评委失败
                last = f'{type(error).__name__}: {error}'[:300]
                time.sleep(self.backoff * (attempt + 1))
        if best is not None:
            return Verdicts(best[0], cost, best[1], error=last, tokens=tokens, calls=calls)
        return Verdicts({q['id']: {'verdict': 'judge_error', 'reason': last} for q in questions}, cost,
                        error=last, tokens=tokens, calls=calls)


def parse(raw, questions):
    value = json.loads(raw)
    got = {a['id']: a for a in value['answers']}
    out = {}
    for q in questions:
        item = got.get(q['id'])
        verdict = None if item is None else str(item.get('verdict', '')).lower()
        if verdict not in ('pass', 'fail'):
            out[q['id']] = {'verdict': 'judge_error', 'reason': '评委漏答或答非 pass/fail'}
        else:
            out[q['id']] = {'verdict': verdict, 'reason': str(item.get('reason', ''))[:500],
                            'quote': str(item.get('quote', ''))[:300]}
    return out
