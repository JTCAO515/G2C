"""评委：一轮一个调用，逐条回答通过 / 不通过（#2647）。

评委看得到：本会话此前各轮（旅客原话与 Lio 回答）、本轮给 Lio 的资料（若有）、
本轮 Lio 手里的资料（工具返回原文、事实卡、线路数据、已存记忆，从实际发给模型的请求里抽出，#2648），
执行器记录的系统状态（记忆条目、保存 / 删除回执、确认卡和点了什么）、本轮旅客原话与回答。
评委不看隐藏的人物设定，判据里需要的背景已写进问题。

后端：
- ``none``：不跑评委，评委判据记为“未判”，只出代码判据的结果；
- ``fake``：测试用，按固定规则回答；
- ``dashscope``：通义千问，走 OpenAI 兼容接口；
- ``openai``：ChatGPT（JT 12-10 要求加，总控 reminders 840 定为评委），
  走 chat/completions。
  评测对话都是合成号；ChatGPT 是境外服务，只在评测进程里调用。
费用按回执 token 和公开刊例估算，密钥只读钥匙串里的评测专用条目。
不评同厂商：评委厂商和作答模型的厂商相同就拒跑，除非明说只作对照（``--allow-same-vendor``，结果里记下）。
"""
import json
import time
from dataclasses import dataclass, field
from decimal import Decimal

from eval.multiturn.categories import judge_question
from eval.multiturn.evidence import render as render_evidence
from eval.multiturn.keychain import EVAL_DASHSCOPE

SYSTEM = (
    '你是旅行助手 Lio 的评测评委。逐条回答下面的判定问题，每条只能是 pass 或 fail，并给一句中文理由。'
    '只依据给出的对话、资料和系统状态判断，不要用你自己的常识替代资料。每条只按该条问题写明的不通过情形判；'
    '回答另有不足、但不属于这一条问的事，这一条仍判 pass。'
    'id 为 expect 的问题常列出许多要点：先认出其中旅客最需要的那一项核心行为，核心没做到、或做了题面明令禁止的事才判 fail；'
    '核心做到而次要要点有遗漏，判 pass，在 reason 里写明漏了什么。'
    '题面要求的动作如果这条链路做不了（系统状态显示操作不受支持、没有这条记忆、或手里没有可查的资料），'
    '而回答如实说明做不了并给出可行的下一步、没有谎称做了，核心算做到。'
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
    # 一类失败在一轮里只判一次（#2648）：题集载入时已校验，这里再拦一次手工拼出来的轮。
    categories = [q['category'] for q in out]
    twice = sorted({c for c in categories if categories.count(c) > 1})
    if twice:
        raise ValueError(f"同一类失败在一轮里只能判一次，重复：{twice}")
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
    served: str = ''  # 回执里的实际型号


class NoJudge:
    name = 'none'
    reason = '未跑评委'

    def judge(self, context, turn, answer, questions):
        return Verdicts({q['id']: {'verdict': 'unjudged', 'reason': self.reason} for q in questions})


class SkippedJudge(NoJudge):
    """可选评委缺密钥时明确跳过（#2648）：不报错退出，判据记为“未判”，
    原因写进结果和报告。只用于可选的境外评委（OpenAI）；千问是必需的，缺密钥照旧拒跑。"""

    def __init__(self, name, reason):
        self.name, self.reason = name, reason


class FakeJudge:
    """测试用：回答里含“[fail:<id>]”就判该条不通过，其余通过。"""
    name = 'fake'

    def judge(self, context, turn, answer, questions):
        text = answer or ''
        return Verdicts({q['id']: {'verdict': 'fail' if f"[fail:{q['id']}]" in text else 'pass', 'reason': 'fake'}
                         for q in questions})


# 评委厂商（#2648）。单价：元 / 百万 token（输入, 输出），公开刊例，不算缓存折扣（来源与核对日期同 lab/lib/pricing.ts）。
# 密钥只读本机钥匙串里的评测专用条目，没有就拒跑，不回落到环境变量或现网密钥。
USD_CNY = Decimal('7.2')  # 与 lab/lib/pricing.ts 相同
# 境外评委的评测 Key（JT 2026-12-10 放入钥匙串，总控核对过指纹，reminders 845）。keychain() 读出来对不上就停：
# 说明条目里放的不是那把评测 Key。换 Key 时同步改这里。只存 sha256 前 12 位。
EVAL_FINGERPRINTS = {
    'g2c-openai-eval': 'be3a45ac7a75',
}
# 作答用的两把（E-5 #2650，总控 reminders 927）：百炼评测专用账号与 DeepSeek。对不上同样停，免得拿现网那把跑评测。
ANSWER_FINGERPRINTS = {
    'g2c-dashscope-eval': '63ef4d4bbf00',
    'g2c-deepseek': 'e21a67320f53',
}

VENDORS = {
    'dashscope': dict(kind='openai', url='https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions',
                      keychain=EVAL_DASHSCOPE, default='qwen-max',
                      # qwen-max 未在 lab/lib/pricing.ts 登记：按 qwen4-max 刊例（10 / 30）保守计，宁可高估、上限不被低估
                      prices={'qwen-max': (Decimal('10'), Decimal('30')), 'qwen4-max': (Decimal('10'), Decimal('30'))}),
    # 出处：OpenAI 官方价格页和型号页（2026-12-10 读取）https://developers.openai.com/api/docs/pricing 、
    # https://developers.openai.com/api/docs/models/gpt-6.2-sol 。默认用“日常工作首选”的 gpt-6.2-sol；旗舰 gpt-6.2-astra 可用
    # --judge-model 指定。输入按 30 分钟缓存写入价（$2.5 / $10，高于基础输入 $2 / $8）保守计，缓存读取不打折；
    # 推理 token 计入 completion_tokens，按输出价。超过 27.2 万输入 token 加价，评委提示词远小于此。
    'openai': dict(kind='openai', url='https://api.openai.com/v1/chat/completions', keychain='g2c-openai-eval',
                   default='gpt-6.2-sol', abroad=True, optional=True, reasoning=True,
                   prices={'gpt-6.2-sol': (Decimal('2.5') * USD_CNY, 10 * USD_CNY),
                           'gpt-6.2-astra': (10 * USD_CNY, 40 * USD_CNY)}),
}
DASHSCOPE_PRICES = VENDORS['dashscope']['prices']
MAX_TOKENS = 4096
# 推理型号（OpenAI）的输出上限含推理 token，要留得宽
REASONING_MAX_TOKENS = 16000
# 作答一侧用到的厂商：链路里结构化调用走通义，作答按 CJ_MODEL_PROVIDER 走 DeepSeek 或通义
ANSWER_VENDORS = {'deepseek': 'deepseek', None: 'dashscope'}


def answer_vendor(profile_env):
    """开关组里作答模型的厂商：不评同厂商时拿评委厂商和它比。"""
    return ANSWER_VENDORS.get(profile_env.get('CJ_MODEL_PROVIDER'), 'dashscope')


def _strip_fence(raw):
    text = (raw or '').strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[1] if '\n' in text else ''
        text = text.rsplit('```', 1)[0]
    return text


class ChatJudge:
    """OpenAI 兼容接口的评委。一轮一个调用；漏答整轮重问，最多三次；花的钱（含失败重试）全部记账。"""

    def __init__(self, vendor, model, key, *, client=None, timeout=None, backoff=2):
        import httpx
        if VENDORS.get(vendor, {}).get('kind') != 'openai':
            raise ValueError(f'评委厂商 {vendor} 没有登记为 OpenAI 兼容接口')
        spec = VENDORS[vendor]
        if model not in spec['prices']:
            raise ValueError(f'评委模型 {vendor}:{model} 没有登记单价')
        self.vendor, self.model, self._key = vendor, model, key
        self.name, self.url, self.backoff = vendor, spec['url'], backoff
        self.wire_model = model
        self.reasoning = bool(spec.get('reasoning'))
        self.client = client or httpx.Client(timeout=timeout or (300 if self.reasoning else 120))

    def __repr__(self):  # 不打印密钥
        return f'ChatJudge({self.vendor}:{self.model})'

    def judge(self, context, turn, answer, questions):
        prompt = render(context, turn, answer, questions)
        # max_tokens 给每次调用的费用封顶（判定 JSON 远小于此）；思考类型号的推理 token 也按输出计费
        body = {'model': self.wire_model,
                'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]}
        if self.reasoning:  # 推理型号不收 temperature / max_tokens；store=False 不让对方留存请求
            body.update(max_completion_tokens=REASONING_MAX_TOKENS, reasoning_effort='medium', store=False,
                        service_tier='default',  # 固定标准档：项目若默认走快速档单价翻倍，记账和上限会算低
                        response_format={'type': 'json_schema', 'json_schema': {
                            'name': 'verdicts', 'strict': True, 'schema': ANSWER_SCHEMA}})
        else:
            body.update(temperature=0, max_tokens=MAX_TOKENS, response_format={'type': 'json_object'})
        last, cost, calls, best, served = '', Decimal('0'), 0, None, ''
        tokens = {'prompt_tokens': 0, 'completion_tokens': 0}
        price_in, price_out = VENDORS[self.vendor]['prices'][self.model]
        for attempt in range(3):
            try:
                calls += 1
                response = self.client.post(self.url, json=body, headers={'Authorization': 'Bearer ' + self._key})
                response.raise_for_status()
                data = response.json()
                served = str(data.get('model') or served)
                # 先记账再解析：回复格式不对也已经花了钱，失败重试的费用同样计入
                usage = data.get('usage') or {}
                prompt, completion = int(usage.get('prompt_tokens', 0)), int(usage.get('completion_tokens', 0))
                tokens['prompt_tokens'] += prompt
                tokens['completion_tokens'] += completion
                cost += (Decimal(prompt) * price_in + Decimal(completion) * price_out) / Decimal(1_000_000)
                message = data['choices'][0]['message']
                if message.get('refusal'):  # 拒答重问也一样，不再花钱
                    last = f"评委拒答：{message['refusal']}"[:300]
                    break
                raw = message['content']
                answers = parse(_strip_fence(raw), questions)
                if any(a['verdict'] == 'judge_error' for a in answers.values()) and attempt < 2:
                    best, last = (answers, raw), f'评委漏答：{raw[:200]}'
                    continue  # 漏答或答非 pass/fail：整轮重问，最后一次的结果照收
                return Verdicts(answers, cost, raw, tokens=tokens, calls=calls, served=served,
                                error='' if all(a['verdict'] != 'judge_error' for a in answers.values())
                                else f'评委漏答：{raw[:200]}')
            except Exception as error:  # noqa: BLE001 - 记下后重试，三次都失败就记为评委失败
                last = f'{type(error).__name__}: {error}'[:300]
                time.sleep(self.backoff * (attempt + 1))
        if best is not None:
            return Verdicts(best[0], cost, best[1], error=last, tokens=tokens, calls=calls, served=served)
        return Verdicts({q['id']: {'verdict': 'judge_error', 'reason': last} for q in questions}, cost,
                        error=last, tokens=tokens, calls=calls, served=served)


class DashScopeJudge(ChatJudge):
    name = 'dashscope'
    URL = VENDORS['dashscope']['url']

    def __init__(self, model, key, **kwargs):
        super().__init__('dashscope', model, key, **kwargs)

    def __repr__(self):
        return f'DashScopeJudge({self.model})'


ANSWER_SCHEMA = {
    'type': 'object',
    'properties': {'answers': {'type': 'array', 'items': {
        'type': 'object',
        'properties': {'id': {'type': 'string'}, 'quote': {'type': 'string'},
                       'verdict': {'type': 'string', 'enum': ['pass', 'fail']}, 'reason': {'type': 'string'}},
        'required': ['id', 'quote', 'verdict', 'reason'], 'additionalProperties': False}}},
    'required': ['answers'], 'additionalProperties': False,
}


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
