"""#2650: run one Lio model call point on one question set across candidate models and thinking levels.

Every candidate answers every case `repeats` times. A row records whether the output passed the production format
check, whether it was correct, whether it was empty, latency (first token and total), tokens, cost and the model and
system fingerprint the supplier reported. Nothing is sent over the network unless a real client is passed in, and
a real client always carries a cost ceiling (Ledger) that stops the run before it can be crossed.
"""
from dataclasses import dataclass, field
from decimal import Decimal
import fcntl
import json
import math
import os
import time
import urllib.request

from cj_usage.authorization_budget import MODEL_PRICES

DASHSCOPE_BASE = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
DEEPSEEK_BASE = 'https://api.deepseek.com'
SUPPLIERS = {
    # name: (base url, model id, region, environment variable holding the key)
    'dashscope': (DASHSCOPE_BASE, 'qwen3.8-flash', 'cn-beijing', 'CJ_MODEL_API_KEY'),
    'deepseek': (DEEPSEEK_BASE, 'deepseek-flash', 'cn-mainland', 'CJ_DEEPSEEK_API_KEY'),
    'dashscope-mt': (DASHSCOPE_BASE, 'qwen-mt-flash', 'cn-beijing', 'CJ_MODEL_API_KEY'),
}
# Models the Lio ledger prices elsewhere. qwen-mt-flash: cj_usage.translation_budget.translation_price charges
# 7 per input token and 19.5 per output token in the same 1e-7 CNY unit; a test compares the two.
EXTRA_PRICES = {('qwen-mt-flash', 'cn-beijing', DASHSCOPE_BASE): (7, 19.5)}
THINKING = ('off', 'low', 'high', 'max')
# Same headroom the product gives thinking on top of the visible answer (cj_agent.provider).
REASONING_TOKENS = {'off': 0, 'low': 4096, 'high': 4096, 'max': 8192}
TIMEOUT_SECONDS = 90.0


@dataclass(frozen=True)
class Candidate:
    name: str
    supplier: str
    thinking: str = 'off'
    output: str = 'json_object'          # json_object | text | json_schema

    def __post_init__(self):
        if (self.supplier not in SUPPLIERS or self.thinking not in THINKING
                or self.output not in ('json_object', 'text', 'json_schema')):
            raise ValueError(f'unknown candidate {self}')
        if self.output == 'json_schema' and self.supplier != 'dashscope':
            raise ValueError('json_schema strict output is only supported on dashscope')
        if self.supplier == 'dashscope-mt' and self.output != 'text':
            raise ValueError('qwen-mt-flash returns plain text only')
        if self.supplier.startswith('dashscope') and self.thinking != 'off':
            # No thinking budget is sent, so low/high/max would be the same request: only off is compared.
            raise ValueError('dashscope candidates are compared with thinking off only')

    @property
    def model(self):
        return SUPPLIERS[self.supplier][1]

    def price(self):
        """(input, output) in 1e-7 CNY per token: the ledger's own prices (authorization_budget.MODEL_PRICES)."""
        base, model, region, _ = SUPPLIERS[self.supplier]
        key = (model, region, base)
        return EXTRA_PRICES[key] if key in EXTRA_PRICES else MODEL_PRICES[key]


def parse_candidate(text):
    """'deepseek:low' or 'dashscope:off:text' -> Candidate."""
    parts = text.split(':')
    if not 1 <= len(parts) <= 3:
        raise ValueError(f'candidate {text!r}: supplier[:thinking[:output]]')
    return Candidate(text, parts[0], *(parts[1:] or ['off']))


@dataclass(frozen=True)
class Reply:
    text: str = ''
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    first_ms: int | None = None
    total_ms: int = 0
    finish: str | None = None
    model: str | None = None
    fingerprint: str | None = None
    error: str | None = None
    tool_calls: tuple = ()      # (name, arguments) of each native tool call, in the supplier's index order


@dataclass(frozen=True)
class Score:
    format_ok: bool
    correct: bool
    detail: str = ''
    extra: dict = field(default_factory=dict)      # further per-call booleans an adapter reports (summarized too)


def body(candidate, request):
    """The chat/completions body: system + messages, the candidate's thinking switch and output mode. A request with
    `tools` is a native tool turn as cj_agent.provider sends it on the streaming answer path: tool_choice auto, plain
    text otherwise (no response_format), parallel calls allowed except on DeepSeek (provider._deepseek_body drops
    the field)."""
    if candidate.supplier == 'dashscope-mt':
        # The product's text call (cj_api.translation): one user message and translation_options, no system prompt.
        if 'translation_options' not in request:
            raise ValueError('qwen-mt-flash only takes translation requests')
        return dict(model=candidate.model, messages=list(request['messages']), stream=True,
                    stream_options=dict(include_usage=True), max_tokens=request['max_tokens'],
                    translation_options=dict(request['translation_options']))
    messages = [dict(role='system', content=request['system']), *request['messages']]
    value = dict(model=candidate.model, messages=messages, stream=True, stream_options=dict(include_usage=True),
                 max_tokens=request['max_tokens'] + REASONING_TOKENS[candidate.thinking])
    if candidate.supplier == 'dashscope':
        value['enable_thinking'] = False
    elif candidate.thinking == 'off':
        value['thinking'] = dict(type='disabled')
    else:
        value.update(thinking=dict(type='enabled'), reasoning_effort=candidate.thinking)
    if 'tools' in request:
        value.update(tools=list(request['tools']), tool_choice='auto')
        if candidate.supplier != 'deepseek':
            value['parallel_tool_calls'] = True
    elif candidate.output == 'json_object':
        value['response_format'] = dict(type='json_object')
    elif candidate.output == 'json_schema':
        value['response_format'] = request['response_format']
    if 'temperature' in request:
        value['temperature'] = request['temperature']
    return value


def cost_cny(candidate, reply, worst):
    """What the call cost. A failed call, or one without usage, may still have been billed: it is charged at the
    worst case computed before sending. Thinking tokens beyond the reported output are added to it."""
    if reply.error is not None or (reply.input_tokens == 0 and reply.output_tokens == 0):
        return worst
    price_in, price_out = candidate.price()
    output = reply.output_tokens + max(0, reply.reasoning_tokens - reply.output_tokens)
    return (reply.input_tokens * price_in + output * price_out) / 1e7


def worst_cost_cny(candidate, payload):
    """Upper bound before sending: every input byte a token, the whole max_tokens spent."""
    price_in, price_out = candidate.price()
    sent = dict(messages=payload['messages'], tools=payload.get('tools', []))
    return (len(json.dumps(sent, ensure_ascii=False).encode()) * price_in
            + payload['max_tokens'] * price_out) / 1e7


class BudgetReached(Exception):
    pass


# reminders 302 (12-09, JT preauthorization via the build-100 coordinator): all real E-5 runs together stay under
# 100 CNY, DeepSeek and DashScope combined.
APPROVED_TOTAL_CNY = 100.0


@dataclass
class Ledger:
    """Hard ceilings in CNY: this run's, and (with `path`) the total over every run so far, kept in a JSON file
    outside the repository and split by supplier and call point. A call goes out only if its worst case still fits
    under both; the file is rewritten after every call."""
    max_cny: float
    path: str | None = None
    total_cap: float = APPROVED_TOTAL_CNY
    spent: float = 0.0
    book: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.path:
            # One run at a time per ledger: a second run would overwrite the first one's charges.
            self._lock = open(self.path + '.lock', 'w')
            try:
                fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise BudgetReached(f'another run holds {self.path}') from None
        if self.path and os.path.exists(self.path):
            with open(self.path, encoding='utf-8') as handle:
                self.book = json.load(handle)['spent']

    def total(self):
        return sum(sum(by_callsite.values()) for by_callsite in self.book.values())

    def admit(self, worst):
        if self.spent + worst > self.max_cny:
            raise BudgetReached(f'spent {self.spent:.4f} CNY; next call could reach {self.spent + worst:.4f}, '
                                f'over the {self.max_cny} CNY ceiling of this run')
        if self.total() + worst > self.total_cap:
            raise BudgetReached(f'all runs have spent {self.total():.4f} CNY; next call could cross the approved '
                                f'{self.total_cap} CNY')

    def charge(self, supplier, callsite, amount):
        self.spent += amount
        by_callsite = self.book.setdefault(supplier, {})
        by_callsite[callsite] = round(by_callsite.get(callsite, 0.0) + amount, 6)
        if self.path:
            temporary = self.path + '.tmp'
            with open(temporary, 'w', encoding='utf-8') as handle:
                json.dump(dict(cap_cny=self.total_cap, spent=self.book), handle, indent=1)
            os.replace(temporary, self.path)


class FakeClient:
    """No network: `answer(candidate, body) -> Reply` decides every reply."""
    real = False

    def __init__(self, answer):
        self.answer = answer

    def send(self, candidate, payload):
        return self.answer(candidate, payload)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None       # never carry the Authorization header to another address


class HttpClient:
    """Streams one call to the candidate's supplier. The key is read from its environment variable when sending
    and never printed or stored. No proxy from the environment, no redirects, and one deadline for the whole call."""
    real = True
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def send(self, candidate, payload):
        base, _, _, variable = SUPPLIERS[candidate.supplier]
        key = os.environ.get(variable)
        if not key:
            return Reply(error=f'missing {variable}')
        request = urllib.request.Request(base + '/chat/completions', data=json.dumps(payload).encode(), method='POST',
                                         headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        started, first, parts, usage, finish, model, fingerprint = time.monotonic(), None, [], {}, None, None, None
        calls = {}
        try:
            with self.opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                for raw in response:
                    if time.monotonic() - started > TIMEOUT_SECONDS:
                        raise TimeoutError('whole call over the deadline')
                    line = raw.decode('utf-8', 'replace').strip()
                    if not line.startswith('data:') or line == 'data: [DONE]':
                        continue
                    chunk = json.loads(line[5:])
                    model = chunk.get('model') or model
                    fingerprint = chunk.get('system_fingerprint') or fingerprint
                    usage = chunk.get('usage') or usage
                    for choice in chunk.get('choices') or []:
                        text = (choice.get('delta') or {}).get('content') or ''
                        if text and first is None:
                            first = int((time.monotonic() - started) * 1000)
                        parts.append(text)
                        for call in (choice.get('delta') or {}).get('tool_calls') or []:
                            if first is None:
                                first = int((time.monotonic() - started) * 1000)
                            slot = calls.setdefault(call.get('index', 0), ['', ''])
                            function = call.get('function') or {}
                            slot[0] += function.get('name') or ''
                            slot[1] += function.get('arguments') or ''
                        finish = choice.get('finish_reason') or finish
        except Exception as error:      # a failed call is a row, not a crash
            return Reply(text=''.join(parts), total_ms=int((time.monotonic() - started) * 1000),
                         error=type(error).__name__, tool_calls=tuple(tuple(calls[i]) for i in sorted(calls)))
        details = usage.get('prompt_tokens_details') or {}
        return Reply(text=''.join(parts), input_tokens=usage.get('prompt_tokens', 0),
                     output_tokens=usage.get('completion_tokens', 0),
                     cached_tokens=details.get('cached_tokens', usage.get('prompt_cache_hit_tokens', 0)) or 0,
                     reasoning_tokens=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens', 0) or 0,
                     first_ms=first, total_ms=int((time.monotonic() - started) * 1000), finish=finish, model=model,
                     fingerprint=fingerprint, tool_calls=tuple(tuple(calls[i]) for i in sorted(calls)))


@dataclass
class Run:
    adapter: object
    cases: list
    candidates: list
    client: object
    repeats: int = 3
    ledger: Ledger | None = None
    daily: object = None  # dashscope_budget.DashScopeDay：百炼每天的上限（总控 1223）
    rows: list = field(default_factory=list)

    def __post_init__(self):
        if self.client.real and self.ledger is None:
            raise ValueError('a real client needs a cost ceiling')
        if not 1 <= self.repeats <= 5:
            raise ValueError('repeats must be 1..5')

    def go(self, on_row=None):
        """Candidates interleave per case and repeat, so a model change mid-run hits every candidate alike."""
        try:
            for case in self.cases:
                request = self.adapter.request(case)
                for repeat in range(self.repeats):
                    for candidate in self.candidates:
                        payload = body(candidate, request)
                        worst = worst_cost_cny(candidate, payload)
                        if self.ledger is not None:
                            self.ledger.admit(worst)
                        counted = self.daily if candidate.supplier.startswith('dashscope') else None
                        if counted is not None and counted.reached():
                            raise BudgetReached(counted.reached())
                        reply = self.client.send(candidate, payload)
                        cost = cost_cny(candidate, reply, worst)
                        if self.ledger is not None:
                            self.ledger.charge(candidate.supplier, self.adapter.name, cost)
                        if counted is not None:
                            counted.add(Decimal(str(round(cost, 6))))
                        empty = reply.error is None and (not reply.text.strip() and not reply.tool_calls
                                                         or reply.finish == 'length')
                        # A failed or empty reply still counts against every measure this case is scored on.
                        failed = getattr(self.adapter, 'failed_extra', lambda case: {})(case)
                        if reply.error is not None:
                            score = Score(False, False, f'error: {reply.error}', extra=failed)
                        elif empty:
                            score = Score(False, False, 'empty', extra=failed)
                        elif hasattr(self.adapter, 'score_reply'):      # adapters that read tool calls too
                            score = self.adapter.score_reply(case, reply)
                        else:
                            score = self.adapter.score(case, reply.text)
                        row = dict(callsite=self.adapter.name, case=case['id'], repeat=repeat, candidate=candidate.name,
                                   format_ok=score.format_ok, correct=score.correct, empty=empty, error=reply.error,
                                   detail=score.detail, first_ms=reply.first_ms, total_ms=reply.total_ms,
                                   input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                                   cached_tokens=reply.cached_tokens, reasoning_tokens=reply.reasoning_tokens,
                                   cost_cny=round(cost, 6), model=reply.model, fingerprint=reply.fingerprint,
                                   **score.extra)
                        self.rows.append(row)
                        if on_row is not None:
                            on_row(row)
            return None
        except BudgetReached as stop:
            return str(stop)


BASE_KEYS = ('callsite', 'case', 'repeat', 'candidate', 'format_ok', 'correct', 'empty', 'error', 'detail', 'first_ms',
             'total_ms', 'input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens', 'cost_cny', 'model',
             'fingerprint')


def _percentile(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[min(len(values) - 1, max(0, math.ceil(q * len(values)) - 1))]


def summarize(rows):
    """Per candidate: cases answered, stable accuracy (correct on every repeat), format failure, empty, latency,
    cost. Error rows (network, missing key) count as failures, not as skipped."""
    out = {}
    for name in dict.fromkeys(row['candidate'] for row in rows):
        mine = [row for row in rows if row['candidate'] == name]
        by_case = {}
        for row in mine:
            by_case.setdefault(row['case'], []).append(row['correct'])
        calls = len(mine)
        out[name] = dict(
            cases=len(by_case), calls=calls,
            stable_accuracy=round(sum(all(v) for v in by_case.values()) / len(by_case), 4),
            call_accuracy=round(sum(row['correct'] for row in mine) / calls, 4),
            format_failure=round(sum(not row['format_ok'] and not row['empty'] and row['error'] is None
                                     for row in mine) / calls, 4),
            empty=round(sum(row['empty'] for row in mine) / calls, 4),
            errors=sum(row['error'] is not None for row in mine),
            first_ms_p50=_percentile([row['first_ms'] for row in mine], 0.5),
            first_ms_p95=_percentile([row['first_ms'] for row in mine], 0.95),
            total_ms_p50=_percentile([row['total_ms'] for row in mine], 0.5),
            total_ms_p95=_percentile([row['total_ms'] for row in mine], 0.95),
            cost_per_call_cny=round(sum(row['cost_cny'] for row in mine) / calls, 6),
            cost_cny=round(sum(row['cost_cny'] for row in mine), 4),
            cached_share=round(sum(row['cached_tokens'] for row in mine) / max(1, sum(row['input_tokens'] for row in mine)), 4),
            models=sorted({row['model'] for row in mine if row['model']}),
            fingerprints=sorted({row['fingerprint'] for row in mine if row['fingerprint']}))
        for key in sorted({key for row in mine for key in row} - set(BASE_KEYS)):
            values = {}
            for row in mine:
                if key in row:                      # only the cases the adapter reports this measure for
                    values.setdefault(row['case'], []).append(bool(row[key]))
            out[name]['stable_' + key] = round(sum(all(v) for v in values.values()) / len(values), 4)
    return out
