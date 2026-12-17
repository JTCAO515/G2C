"""#2650: run one Lio model call point on one question set across candidate models and thinking levels.

Every candidate answers every case `repeats` times. A row records whether the output passed the production format
check, whether it was correct, whether it was empty, latency (first token and total), tokens, cost and the model and
system fingerprint the supplier reported. Nothing is sent over the network unless a real client is passed in, and
a real client requires a Ledger. An unexpectedly expensive receipt is charged in full and stops the run.
"""
from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal
import fcntl
import json
import math
import os
import time
import urllib.request

from cj_api.lio_harness.loop import MAX_CALLS_PER_STEP
from cj_api.translation import SUPPLIER_ID
from cj_strict_json import reject_duplicates
from cj_usage.authorization_budget import CNY_SCALE, MODEL_PRICES
from cj_usage.translation_budget import TEXT_MODEL, translation_price

DASHSCOPE_BASE = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
DEEPSEEK_BASE = 'https://api.deepseek.com'
SUPPLIERS = {
    # name: (base url, model id, region, environment variable holding the key)
    'dashscope': (DASHSCOPE_BASE, 'qwen3.8-flash', 'cn-beijing', 'CJ_MODEL_API_KEY'),
    'deepseek': (DEEPSEEK_BASE, 'deepseek-flash', 'cn-mainland', 'CJ_DEEPSEEK_API_KEY'),
    'dashscope-mt': (DASHSCOPE_BASE, TEXT_MODEL, 'cn-beijing', 'CJ_MODEL_API_KEY'),
}
# Models the Lio ledger prices elsewhere. qwen-mt-flash: cj_usage.translation_budget.translation_price charges
# 7 per input token and 19.5 per output token in the same 1e-7 CNY unit; a test compares the two.
EXTRA_PRICES = {(TEXT_MODEL, 'cn-beijing', DASHSCOPE_BASE): (7, 19.5)}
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


def _units(candidate, source, output):
    if candidate.supplier == 'dashscope-mt':
        return translation_price(dict(service='translation.1', region='cn-beijing', model_id=candidate.model,
                                      usage=dict(input_tokens=source, output_tokens=output)))
    if (type(source) is not int or type(output) is not int or source <= 0 or output < 0
            or source + output > 1_000_000):
        return None
    price_in, price_out = candidate.price()
    return source * price_in + output * price_out


def cost_cny(candidate, reply, worst):
    """Unknown receipts retain the whole hold. Thinking beyond reported output also counts."""
    if type(reply.output_tokens) is not int or reply.output_tokens < 0:
        return worst
    units = _units(candidate, reply.input_tokens, max(reply.output_tokens, reply.reasoning_tokens))
    if units is None:
        return worst
    cost = units / CNY_SCALE
    return max(worst, cost) if reply.error is not None else cost


def worst_cost_cny(candidate, payload):
    """Reserve one token per wire byte, including tools, response_format and translation_options."""
    units = _units(candidate, len(json.dumps(payload).encode()), payload['max_tokens'])
    if units is None:
        raise ValueError('request outside pricing bounds')
    return units / CNY_SCALE


class BudgetReached(Exception):
    pass


# reminders 302 (12-09, JT preauthorization via the build-100 coordinator): all real E-5 runs together stay under
# 100 CNY, DeepSeek and DashScope combined.
APPROVED_TOTAL_CNY = 100.0


@dataclass
class Ledger:
    """Preflight ceilings in CNY: this run's, and (with `path`) the total over every run so far, kept in a JSON file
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
                if any(type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0
                       for calls in self.book.values() for cost in calls.values()):
                    raise BudgetReached('invalid prior charges in ledger')

    def total(self):
        return round(math.fsum(cost for calls in self.book.values() for cost in calls.values()), 7)

    def admit(self, worst):
        if round(self.spent + worst, 7) > self.max_cny:
            raise BudgetReached(f'spent {self.spent:.4f} CNY; next call could reach {self.spent + worst:.4f}, '
                                f'over the {self.max_cny} CNY ceiling of this run')
        if round(self.total() + worst, 7) > self.total_cap:
            raise BudgetReached(f'all runs have spent {self.total():.4f} CNY; next call could cross the approved '
                                f'{self.total_cap} CNY')

    def charge(self, supplier, callsite, amount):
        self.spent = round(self.spent + amount, 7)
        by_callsite = self.book.setdefault(supplier, {})
        by_callsite[callsite] = round(by_callsite.get(callsite, 0.0) + amount, 7)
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
        started = time.monotonic()
        # Keep verified usage outside the response context: even closing the connection can fail.
        tokens = {}
        try:
            with self.opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                reply = _read_stream(response, candidate, payload, started, tokens)
            # EOF and closing the response can both block after the last SSE line.
            return replace(reply, total_ms=_elapsed_ms(started))
        except _InvalidReceipt as error:
            reason = str(error)
        except Exception as error:  # Never expose partial output or the transport exception payload.
            reason = type(error).__name__
        return Reply(error=reason, **tokens, model=candidate.model if tokens else None,
                     total_ms=int((time.monotonic() - started) * 1000))


class _InvalidReceipt(ValueError):
    pass


def _record_usage(usage, candidate, tokens):
    """Commit independently priced counts before checking ancillary usage details."""
    if tokens:
        raise _InvalidReceipt('duplicate or premature usage')
    if type(usage) is not dict:
        raise _InvalidReceipt('missing usage')
    source, output = usage.get('prompt_tokens'), usage.get('completion_tokens')
    if _units(candidate, source, output) is None:
        raise _InvalidReceipt('invalid token counts')
    # Translation is priced from the pair alone. Other models require a matching total.
    total = usage.get('total_tokens')
    matches = type(total) is int and total == source + output
    if candidate.supplier != 'dashscope-mt' and not matches:
        raise _InvalidReceipt('invalid token total')
    tokens.update(input_tokens=source, output_tokens=output)
    if 'total_tokens' in usage and not matches:
        raise _InvalidReceipt('invalid token total')

    completion = usage.get('completion_tokens_details', {})
    if type(completion) is not dict:
        raise _InvalidReceipt('invalid token details')
    reasoning = completion.get('reasoning_tokens', 0)
    if type(reasoning) is not int or reasoning < 0 or _units(candidate, source, max(output, reasoning)) is None:
        raise _InvalidReceipt('invalid token details')
    tokens['reasoning_tokens'] = reasoning

    prompt = usage.get('prompt_tokens_details', {})
    if type(prompt) is not dict:
        raise _InvalidReceipt('invalid token details')
    hits = usage.get('prompt_cache_hit_tokens', 0)
    cached = prompt.get('cached_tokens', hits)
    if any(type(count) is not int or not 0 <= count <= source for count in (hits, cached)):
        raise _InvalidReceipt('invalid token details')
    tokens['cached_tokens'] = cached


def _elapsed_ms(started):
    elapsed = time.monotonic() - started
    if elapsed > TIMEOUT_SECONDS:
        raise TimeoutError('whole call over the deadline')
    return int(elapsed * 1000)


@dataclass
class _Answer:
    parts: list = field(default_factory=list)
    calls: dict = field(default_factory=dict)
    indexed: bool | None = None
    finish: str | None = None
    fingerprint: str | None = None
    first_ms: int | None = None

    def append(self, chunk, elapsed_ms):
        if 'error' in chunk:
            raise _InvalidReceipt('supplier error or model mismatch')
        if chunk.get('system_fingerprint') is not None:
            if type(chunk['system_fingerprint']) is not str:
                raise _InvalidReceipt('invalid fingerprint')
            self.fingerprint = chunk['system_fingerprint']
        choices = chunk.get('choices', [])
        if type(choices) is not list or len(choices) > 1 or (choices and self.finish is not None):
            raise _InvalidReceipt('unexpected stream choice')
        if not choices:
            return
        choice, = choices
        if type(choice) is not dict:
            raise _InvalidReceipt('invalid stream choice')
        # Only one answer is requested. Do not mix numbered and unnumbered fragments.
        if self.indexed is None:
            self.indexed = 'index' in choice
        if (('index' in choice) != self.indexed
                or self.indexed and (type(choice['index']) is not int or choice['index'] != 0)):
            raise _InvalidReceipt('inconsistent answer choice index')
        self.finish = choice.get('finish_reason')
        delta = choice.get('delta', {})
        if type(delta) is not dict:
            raise _InvalidReceipt('invalid answer delta')
        text = delta.get('content')
        if text is not None:
            if type(text) is not str:
                raise _InvalidReceipt('invalid text delta')
            self.parts.append(text)
        fragments = delta.get('tool_calls', [])
        if type(fragments) is not list or len(fragments) > MAX_CALLS_PER_STEP:
            raise _InvalidReceipt('invalid tool fragments')
        if (text or fragments) and self.first_ms is None:
            self.first_ms = elapsed_ms
        for call in fragments:
            if type(call) is not dict:
                raise _InvalidReceipt('invalid tool fragment')
            index = call.get('index')
            if type(index) is not int or not 0 <= index < MAX_CALLS_PER_STEP or call.get('type', 'function') != 'function':
                raise _InvalidReceipt('invalid tool index')
            slot = self.calls.setdefault(index, ['', '', ''])
            ident = call.get('id')
            if ident is not None:
                if type(ident) is not str or len(slot[0]) + len(ident) > 128:
                    raise _InvalidReceipt('invalid tool identity')
                slot[0] += ident
            function = call.get('function', {})
            if type(function) is not dict:
                raise _InvalidReceipt('invalid tool function')
            for position, key in enumerate(('name', 'arguments'), 1):
                part = function.get(key, '')
                if type(part) is not str or len(slot[position]) + len(part) > 32768:
                    raise _InvalidReceipt('invalid tool input')
                slot[position] += part


def _event(data):
    """A duplicate anywhere rejects the answer. Only unambiguous receipt fields remain usable."""
    duplicate = False
    unique = reject_duplicates(_InvalidReceipt, 'duplicate stream field')

    def fields(pairs):
        nonlocal duplicate
        try:
            return unique(pairs)
        except _InvalidReceipt:
            duplicate = True
            counts = Counter(key for key, _ in pairs)
            # Never let first/last-key wins select a model, identity or charge.
            return {key: value if counts[key] == 1 else None for key, value in pairs}

    chunk = json.loads(data, object_pairs_hook=fields)
    return chunk, duplicate


def _read_stream(response, candidate, payload, started, tokens):
    receipt = answer_error = None
    answer = _Answer()
    done = False
    for raw in response:
        line = raw.decode('utf-8').strip()
        if not line.startswith('data:'):
            _elapsed_ms(started)
            continue
        data = line[5:].strip()
        if done and (tokens or data == '[DONE]'):
            raise _InvalidReceipt('data after DONE')
        if data == '[DONE]':
            done = True
            _elapsed_ms(started)
            continue
        chunk, duplicate = _event(data)
        if type(chunk) is not dict or chunk.get('model') != candidate.model:
            raise _InvalidReceipt('supplier error or model mismatch')
        rid = chunk.get('id')
        if type(rid) is not str or not SUPPLIER_ID.fullmatch(rid) or receipt not in (None, rid):
            raise _InvalidReceipt('missing or inconsistent receipt id')
        receipt = rid
        # Price the first verified receipt independently of this or any earlier answer fragment.
        if chunk.get('usage') is not None:
            _record_usage(chunk['usage'], candidate, tokens)
        if done:
            raise _InvalidReceipt('data after DONE')
        elapsed_ms = _elapsed_ms(started)
        if answer_error is None:
            try:
                if duplicate:
                    raise _InvalidReceipt('duplicate stream field')
                answer.append(chunk, elapsed_ms)
                if tokens and answer.finish is None:
                    raise _InvalidReceipt('duplicate or premature usage')
            except _InvalidReceipt as error:
                # Never resume scoring a broken answer. Later events can still carry its usage.
                answer_error = str(error)
    if not tokens:
        raise _InvalidReceipt('missing usage')
    parts, calls = answer.parts, answer.calls
    ids = {slot[0] for slot in calls.values()}
    if answer_error:
        error = answer_error
    elif not done or answer.finish != ('tool_calls' if calls else 'stop'):
        error = 'incomplete stream or finish reason'
    elif tokens['output_tokens'] > payload['max_tokens']:
        error = 'invalid token counts'
    elif tokens['reasoning_tokens'] > payload['max_tokens']:
        error = 'invalid token details'
    elif calls and ('tools' not in payload or any(parts) or set(calls) != set(range(len(calls)))
                    or len(ids) != len(calls) or not all(SUPPLIER_ID.fullmatch(i) for i in ids)):
        error = 'incomplete or mixed tool turn'
    elif (calls or any(parts)) and not tokens['output_tokens']:
        error = 'output without completion tokens'
    else:
        error = None
    return Reply(text='' if error else ''.join(parts), **tokens, error=error, first_ms=answer.first_ms,
                 finish=answer.finish, model=candidate.model, fingerprint=answer.fingerprint,
                 tool_calls=() if error else tuple(tuple(calls[i][1:]) for i in range(len(calls))))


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
                            counted.add(Decimal(str(cost)))
                        error = reply.error
                        if cost > worst:
                            overrun = f'charge {cost:.7f} CNY exceeds reservation {worst:.7f} CNY'
                            error = f'{error}; {overrun}' if error else overrun
                        empty = error is None and (not reply.text.strip() and not reply.tool_calls
                                                   or reply.finish == 'length')
                        # A failed or empty reply still counts against every measure this case is scored on.
                        failed = getattr(self.adapter, 'failed_extra', lambda case: {})(case)
                        if error is not None:
                            score = Score(False, False, f'error: {error}', extra=failed)
                        elif empty:
                            score = Score(False, False, 'empty', extra=failed)
                        elif hasattr(self.adapter, 'score_reply'):      # adapters that read tool calls too
                            score = self.adapter.score_reply(case, reply)
                        else:
                            score = self.adapter.score(case, reply.text)
                        row = dict(callsite=self.adapter.name, case=case['id'], repeat=repeat, candidate=candidate.name,
                                   format_ok=score.format_ok, correct=score.correct, empty=empty, error=error,
                                   detail=score.detail, first_ms=reply.first_ms, total_ms=reply.total_ms,
                                   input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                                   cached_tokens=reply.cached_tokens, reasoning_tokens=reply.reasoning_tokens,
                                   reserved_cny=worst, cost_cny=cost, model=reply.model, fingerprint=reply.fingerprint,
                                   **score.extra)
                        self.rows.append(row)
                        if on_row is not None:
                            on_row(row)
                        if cost > worst:
                            return error
            return None
        except BudgetReached as stop:
            return str(stop)


BASE_KEYS = ('callsite', 'case', 'repeat', 'candidate', 'format_ok', 'correct', 'empty', 'error', 'detail', 'first_ms',
             'total_ms', 'input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens', 'cost_cny', 'model',
             'fingerprint', 'reserved_cny')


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
