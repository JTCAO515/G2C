"""旧链路（以及挂在同一入口后的新链路）的本地组装（#2647）。

照 ``eval/lio_simulated_user/local_controls.py`` 与 ``scripts/hk_lio_national_local_check.py``：
私有 PG、``create_local_app`` + TestClient 发 ``POST /v2/lio/messages``、``run_worker`` 的 worker 处理、
``/v1/lio/memory/actions`` 点确认卡、``/v3/memories`` 读记忆。开关组整组写进环境变量。

两种模型接法：
- ``fixture``：假模型，不出网、零费用，只用于执行器自测（CI 的 pg 组）；
- ``live``：结构化调用走通义（M4），作答走 DeepSeek（与香港 ``CJ_MODEL_PROVIDER=deepseek`` 相同）。
  要求显式 ``--live-approval``（总控 / JT 批准的记录），否则拒跑。

每一次发给模型的请求体原样落盘（``model-inputs/<message_id>.<n>.json``），就是“当时送给模型的完整内容”；
同时从中抽出工具返回、事实卡等资料（``evidence.py``）写进每行的 ``evidence``，给评委看（#2648）。

产品代码必须来自本次检出：共用的虚拟环境可能用 .pth 把 ``backend/`` 指向别的工作树（#2807 L2 第一次运行
就因此跑了旧代码），所以组装后和每轮开始前都核对已加载的产品模块，路径不在本检出下就拒跑。

与香港的差别（报告里照写）：香港的附近、酒店、交通、地铁、菜单、翻译中继不在本地；
记忆策略按代码里 7 个偏好槽位、max_bytes 4000 近似香港（香港的策略在 env 里，没进仓库）。
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid
from unittest.mock import patch

from eval.multiturn.evidence import extract as extract_evidence
from eval.multiturn.runner import Chain, TurnOutcome

ROOT = Path(__file__).resolve().parents[2]
PROFILES = Path(__file__).resolve().parent / 'profiles'
EVAL_SUBJECT_TOKEN = '<eval-subjects>'
SYNTHETIC_PREFIX = 'm4-synthetic-'
# 回执里读不到 token 或单价未知的模型调用，按这个保守价计入（硬费用上限用，宁多不少）
UNKNOWN_CALL_CNY = Decimal('0.05')


def load_profile(name, *, fixture=False):
    profile = json.loads((PROFILES / f'{name}.json').read_text())
    # 带 pending 的开关组拒跑；new-chain 例外地允许断网假模型试跑（它的 pending 已于 12-16 随 #3359 解除）。
    if profile.get('pending') and not (fixture and name == 'new-chain'):
        raise ValueError(f"开关组 {name} 还不能跑：{profile['pending']}")
    if profile.get('extends'):
        base = load_profile(profile['extends'])
        profile = {**base, **profile, 'env': {**base['env'], **profile['env']}}
    return profile


def subject_for(dialogue_id, rep, account):
    digest = hashlib.sha256(f'{dialogue_id}|{rep}|{account}'.encode()).hexdigest()[:12]
    return f'm4-synthetic-mt-{digest}'


def _profile_env(profile, subjects):
    env = {}
    for key, value in profile['env'].items():
        env[key] = json.dumps(sorted(subjects)) if value == EVAL_SUBJECT_TOKEN else value
    return env


def check_amap_key(key, allow_live_amap):
    """现网那把高德 key 没有批准记录就拒跑。只关模型工具不够：规划里的城市解析不经模型工具、直接调高德，
    换成无效 key 只会让那些轮次变成 unknown，被误读成 Lio 退步（#2877 审查）。"""
    from eval.multiturn.keychain import LIVE_AMAP_FINGERPRINTS, fingerprint
    if fingerprint(key) in LIVE_AMAP_FINGERPRINTS and not allow_live_amap:
        raise SystemExit('本机高德 key 是香港现网那把（reminders 560）：评测要用它，须传 --allow-live-amap <批准记录>；'
                         '否则等评测专用的高德 key')
    return key


class LocalChain(Chain):
    name = 'local'
    capabilities = frozenset()  # 资料注入、第二账号、记忆页操作：本地组装暂不支持，见 README

    def __init__(self, profile, *, mode='fixture', live_approval=None, fixture_reply=None, allow_live_amap=None):
        if mode not in ('fixture', 'live'):
            raise ValueError('mode 只能是 fixture 或 live')
        if mode == 'live' and not live_approval:
            raise ValueError('真模型运行需要 --live-approval（总控 / JT 的批准记录）')
        self.profile = load_profile(profile, fixture=mode == 'fixture')
        self.mode, self.live_approval = mode, live_approval
        # 现网高德 key 只在显式批准时才用（写批准记录，如 'reminders 5xx'），否则 live 拒跑。
        self.allow_live_amap = allow_live_amap
        self.fixture_reply = fixture_reply or (lambda text, locale: f'[fixture] {text}')
        self.stack = None
        self.amap = None  # live 模式下的高德计数（amap_quota.AmapQuota），fixture 模式不调高德

    # ---- 整次运行一次：起库、建号、组装 ----
    def prepare(self, dialogues, reps, out_dir):
        sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'backend/cj_api/tests')]
        self.out_dir = Path(out_dir)
        (self.out_dir / 'model-inputs').mkdir(parents=True, exist_ok=True)
        self.subjects = {}
        for dialogue in dialogues:
            for rep in range(1, reps + 1):
                self.subjects[(dialogue['id'], rep, 'self')] = subject_for(dialogue['id'], rep, 'self')
        self.stack = ExitStack()
        env = {'CJ_ENV': 'local', 'CJ_M4_SYNTHETIC_ONLY': '1',
               **_profile_env(self.profile, self.subjects.values())}
        self.stack.enter_context(patch.dict(os.environ, env))
        effort = self.profile.get('thinking_effort')
        if effort is not None:
            # E-5 #2650: every DeepSeek answer call of this run thinks at one fixed level, so levels can be compared
            # turn by turn. Only in this evaluation process; production code and switches are unchanged.
            if effort not in ('low', 'high', 'max'):
                raise ValueError(f'thinking_effort 只能是 low、high 或 max：{effort}')
            self.stack.enter_context(patch('cj_agent.lio_thinking.effort', lambda messages: effort))
        self._assemble()
        return self

    def finish(self):
        if self.stack is not None:
            self.stack.close()
            self.stack = None

    def _assemble(self):
        import httpx
        from fastapi.testclient import TestClient
        from eval.runtime import eval_budget, private_database
        import dev_auth
        import local_run_context
        import run_worker
        from cj_api.local_app import LocalDatabase, ISSUER, scope_for, create_local_app, load_confirmation_signer
        from cj_api.local_run_context import load_run_context
        from cj_api.lio_memory_preferences import PREFERENCE_SLOTS
        from cj_api.lio_memory_routes import LioMemoryCards
        from cj_api.local_lio_memory import lio_candidates
        from cj_api.real_services import RealServices, RealTools
        from cj_agent.provider import (DashScopeConfig, MeteredDashScopeProvider, M4_BASE, M4_MODEL,
                                       M4_REAL_OUTPUT_TOKENS, DEEPSEEK_BASE, DEEPSEEK_MODEL)
        from cj_memory.typed_api import register_typed_routes
        from cj_memory.typed_runtime import TypedRuntimeConfiguration
        from cj_message.travel import ABI

        connection = self.stack.enter_context(private_database('multiturn'))
        temporary = connection.parent
        auth = temporary / 'auth'
        subjects = frozenset(self.subjects.values())
        dev_auth.init(auth, subjects)
        now = int(time.time())
        meter = temporary / 'meter.json'
        meter.write_text(json.dumps(dict(version='CJ-LOCAL-RUN@2', current=dict(meter=dict(
            unit='provider_call', budget=100000, period_start=now - 60, period_end=now + 7 * 86400, max_steps=24,
            max_tools=12, max_output=65536, max_seconds=600), output_limits=dict(model=12000, tool=48000, memory=12000)),
            history=[])))
        context = load_run_context(meter)
        for subject in subjects:
            local_run_context.provision_budget(connection, context, subject)
            dev_auth.activate_travel(connection, subject, context, ABI)
        database = LocalDatabase(connection, run_context=context, travel_context=True, needs_context=True,
                                 trip_context=True)
        slots = sorted(PREFERENCE_SLOTS)
        profile = dict(subjects=['self'], extents=['long_term'], context_ids=[],
                       slots={s: dict(kind='preference', collection_allowed=True, semantic_resolved=True) for s in slots})
        memory = TypedRuntimeConfiguration.from_bytes(json.dumps(dict(version='local-memory-run.2', collection=dict(
            version='local-memory-typed.1', collection=dict(version='local-memory-policy.1', expires_at='2099-01-01T00:00:00Z',
            profiles={s: profile for s in subjects}), travel_contexts={s: [] for s in subjects}),
            selections={s: dict(subject='self', slots=slots, max_bytes=4000) for s in subjects})).encode())
        # 授权账本：临时目录加固定时钟（与现有本地检查相同）。JT 12-09 批准 live 也这样跑，条件是：
        # 只在评测执行器里、只给 m4-synthetic-* 合成号、只连本次起的私有库；生产代码不改、不加开关。
        assert_synthetic_only(subjects, connection, temporary)
        budget = eval_budget(temporary / 'journal')  # #2807: AMap credentials valid against the real clock
        self.calls = []
        current = {}
        self.current = current
        if self.mode == 'fixture':
            transport = httpx.MockTransport(self._fixture_exchange)
            m4_key, deepseek_key, amap_key = 'fixture-key-not-live', 'fixture-key-not-live', 'fixture-amap-key-not-live'
        else:
            from eval.multiturn.keychain import EVAL_DASHSCOPE, keychain
            chain = self

            class Recording(httpx.HTTPTransport):
                # provider 走 transport 时用 iter_raw 读原始字节，生产路径自己发 Accept-Encoding: identity；
                # httpx 默认要 gzip，DeepSeek 就回压缩流，解析失败。这里补上 identity，与生产路径一致。
                def handle_request(self, request):
                    chain._save_input(json.loads(request.content))
                    request.headers['Accept-Encoding'] = 'identity'
                    return super().handle_request(request)

            transport = Recording()
            m4_key, deepseek_key = keychain(EVAL_DASHSCOPE), keychain('g2c-deepseek')
            amap_key = check_amap_key(keychain('g2c-amap-web-key'), self.allow_live_amap)
            from eval.multiturn.amap_quota import AmapQuota, metered
            self.amap = self.stack.enter_context(metered(AmapQuota()))
        answer = None
        if os.environ.get('CJ_MODEL_PROVIDER') == 'deepseek':
            answer = MeteredDashScopeProvider(DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, deepseek_key,
                max_output_tokens=M4_REAL_OUTPUT_TOKENS), budget, transport=transport)
        model = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, m4_key, max_output_tokens=M4_REAL_OUTPUT_TOKENS),
                                         budget, transport=transport, answer=answer)
        services = RealServices(model, amap_key, subjects, demo_subjects=subjects, national_subjects=subjects)
        tools = RealTools(services, buffered_streaming_subjects=subjects,
                          visitor_catalogue_directory=ROOT / 'knowledge/visitor/entries')
        signer = load_confirmation_signer(auth)

        def memory_host(boundary):
            candidates = lio_candidates(database, boundary, subjects, memory.collection)
            return LioMemoryCards(candidates.collection, candidates.current)

        app = create_local_app(conninfo_path=None, auth_dir=auth, database=database, run_context=context,
                               account_admission=True, confirmation_signer=signer, demo_dialogue_subjects=subjects,
                               lio_dialogue_subjects=subjects, lio_memory_factory=memory_host)
        register_typed_routes(app, database=database, auth_dir=auth, configuration=memory.collection)
        self.api = self.stack.enter_context(TestClient(app))
        if self.mode == 'fixture':
            from eval.lio_simulated_user.local_controls import no_tcp
            from lio_dispatch_concurrency_pg import confirm_model_write
            from test_lio_city import data as city_catalog

            async def fixture_catalog(key, guard, *, send_under_fence):
                await confirm_model_write(guard, send_under_fence)
                return city_catalog()

            self.stack.enter_context(no_tcp())
            self.stack.enter_context(patch('cj_api.lio_city.catalog_response', new=fixture_catalog))
        scopes = frozenset(scope_for(ISSUER, s) for s in subjects)
        self.budget = budget
        self.process = lambda: run_worker.run_once(database, model, auth, tools_configuration=tools, real_services=services,
            memory_configuration_for_scope=lambda owner: memory if owner in scopes else None,
            account_admission=True, hk_demo_scopes=scopes, lio_confirmation=signer)
        self.tokens = {s: dev_auth.token(auth, s, 7 * 86400) for s in subjects}
        assert_own_checkout()

    # ---- 模型请求：记下完整请求体 ----
    def _save_input(self, body):
        mid = self.current.get('message_id', 'unknown')
        index = len([c for c in self.calls if c[0] == mid])
        self.calls.append((mid, body.get('model')))
        name = f'model-inputs/{mid}.{index}.json'
        (self.out_dir / name).write_text(json.dumps(body, ensure_ascii=False))
        self.current.setdefault('inputs', []).append(name)
        self.current.setdefault('bodies', []).append(body)

    def _fixture_exchange(self, request):
        import httpx
        from cj_agent.provider import M4_MODEL
        from test_lio_planning_flow import flow
        body = json.loads(request.content)
        self._save_input(body)
        text, locale = self.current['text'], self.current['locale']
        reply = self.fixture_reply(text, locale)
        if body.get('response_format') == {'type': 'json_object'} and 'MEMORY-EXTRACT@2' in body['messages'][0]['content']:
            # 和 eval.callsites 的假模型一样，不推断额外记忆。抽取请求没有 planning 的 json_schema。
            content = '{"version":"MEMORY-EXTRACT@2","entries":[]}'
        elif 'response_format' in body:
            index = body['response_format']['json_schema']['schema']['properties']['current_source_index']['const']
            value = flow(text, city=None, days=None, intent='consult', reply=reply, questions=(), index=index)
            value.update(version='LIO-planning-intake.8', planning_request_index=None, needs_tools=False)
            content = json.dumps(value, ensure_ascii=False)
        else:
            content = reply
        event = dict(id='chatcmpl-multiturn-' + str(len(self.calls)), model=body.get('model', M4_MODEL),
                     choices=[dict(index=0, delta=dict(content=content), finish_reason='stop')],
                     usage=dict(prompt_tokens=100, completion_tokens=100, total_tokens=200))
        return httpx.Response(200, stream=httpx.ByteStream(('data: ' + json.dumps(event) + '\n\ndata: [DONE]\n\n').encode()))

    # ---- Chain 接口 ----
    def open(self, dialogue, rep, out_dir):
        return {'dialogue': dialogue['id'], 'rep': rep, 'subject': self.subjects[(dialogue['id'], rep, 'self')],
                'conversations': {}, 'n': 0}

    def _headers(self, handle):
        return {'Authorization': 'Bearer ' + self.tokens[handle['subject']], 'Content-Type': 'application/octet-stream'}

    def send(self, handle, session, turn):
        assert_own_checkout()  # 产品代码有懒加载的模块，每轮都核对一次
        handle['n'] += 1
        mid = f"mt-{handle['dialogue']}-r{handle['rep']}-{session['id']}-{turn['id']}-{uuid.uuid4().hex[:6]}"
        key = session.get('resume') or session['id']
        cid = handle['conversations'].get(key)
        value = dict(version='LIO-message.2', message_id=mid, text=turn['user'], locale=_app_locale(turn['locale']))
        if cid is None:
            value['new_conversation'] = True
        else:
            value['conversation_id'] = cid
        self.current.clear()
        self.current.update(message_id=mid, text=turn['user'], locale=value['locale'])
        before = self.spent()
        refused = self.amap.refused if self.amap is not None else 0
        started = time.monotonic()
        sent = self.api.post('/v2/lio/messages', content=json.dumps(value).encode(), headers=self._headers(handle))
        if sent.status_code != 200:
            return TurnOutcome(None, 'error', error=f'send {sent.status_code}: {sent.text[:300]}')
        cid = sent.json()['conversation_id']
        handle['conversations'][key] = cid
        with _audit_warnings() as (audit, warnings):
            outcomes = self.process()
        elapsed = round(time.monotonic() - started, 2)
        shown = self.api.get('/v2/lio/timeline', params=dict(conversation_id=cid), headers=self._headers(handle))
        rows = [m for m in shown.json().get('messages', []) if m.get('message_id') == mid]
        if not rows:
            return TurnOutcome(None, 'unknown', model_inputs=list(self.current.get('inputs', [])), elapsed_s=elapsed,
                               error=f'timeline 里没有本轮：{[o.status for o in outcomes]}', audit=audit,
                               evidence=extract_evidence(self.current.get('bodies', [])))
        row = rows[0]
        cards = [{'target': tag['target'], 'label': tag.get('label') or tag.get('text') or ''}
                 for tag in ((row.get('memory') or {}).get('tags') or [])]
        handle['last_cards'] = cards
        answer = row.get('answer') or None
        # 没有正文时把 worker 的审计告警记进 error，便于分开“链路失败”和“模型答错”（只有审计码，不含原文）
        error = '' if answer else ' | '.join(warnings)[:1000]
        # 本轮有高德连接因日上限被拒：结果按 amap_cap 记，不算 Lio 退步（reminders 590）
        flags = ['amap_cap'] if self.amap is not None and self.amap.refused > refused else []
        return TurnOutcome(answer=answer, status=row.get('status', 'unknown'), cards=cards, error=error,
                           model_inputs=list(self.current.get('inputs', [])), elapsed_s=elapsed,
                           cost_cny=self.spent() - before, flags=flags,
                           evidence=extract_evidence(self.current.get('bodies', [])), audit=audit)

    def apply(self, handle, op, outcome):
        if op['op'] in ('accept_memory_candidate', 'memory_card'):
            if not outcome.cards:
                return {'op': op['op'], 'status': 'not_offered', 'detail': ''}
            choice = op.get('choice', 'remember')
            if choice == 'ignore':
                return {'op': op['op'], 'status': 'done', 'detail': 'ignored'}
            if choice == 'today_only':
                return {'op': op['op'], 'status': 'unsupported', 'detail': '旧链路没有“只今天”，按不点处理'}
            results = []
            for card in outcome.cards:
                action = dict(version='LIO-memory-action.1', action_id='mt-' + uuid.uuid4().hex[:16],
                              operation='remember', target=card['target'])
                reply = self.api.post('/v1/lio/memory/actions', content=json.dumps(action).encode(),
                                      headers=self._headers(handle))
                results.append(reply.json().get('status') if reply.status_code == 200 else f'http {reply.status_code}')
            return {'op': op['op'], 'status': 'done', 'detail': ','.join(map(str, results))}
        return {'op': op['op'], 'status': 'unsupported', 'detail': '本地组装暂不支持记忆页操作'}

    def state(self, handle):
        reply = self.api.get('/v3/memories', params={'limit': '100'}, headers=self._headers(handle))
        if reply.status_code != 200:
            return {'memory': f'读不到（{reply.status_code}）'}
        body = reply.json()
        items = body.get('items', body) if isinstance(body, dict) else body
        # 给评委看：每条记忆的槽位、原文、状态、版本；内部 id 不给。
        return {'memory': [{'slot': i['command']['slot'], 'text': i['command']['text'], 'kind': i['command']['kind'],
                            'extent': i['command']['extent'], 'status': i['status'], 'version': i['version']}
                           for i in items]}

    def ledger(self):
        """作答一侧按模型分开记账：调用数、token、金额（eval/fees.py 的公开价）。"""
        return model_ledger(self.budget.inspect())

    def amap_ledger(self):
        """本次运行的高德调用：次数、被日上限拒绝的次数、按接口的请求数。fixture 模式为 None。"""
        return None if self.amap is None else self.amap.ledger()

    def dashscope_spent(self):
        """本次运行百炼一侧的累计花费：DeepSeek 以外的都算（含没有回执、保守计价的 unpriced）。"""
        if getattr(self, 'budget', None) is None:
            return Decimal('0')
        return sum((Decimal(item['cny']) for key, item in self.ledger().items() if not key.startswith('deepseek')),
                   Decimal('0'))

    def spent(self):
        if getattr(self, 'budget', None) is None:
            return Decimal('0')
        return sum((Decimal(item['cny']) for item in self.ledger().values()), Decimal('0'))


PRODUCT_DIRS = ('backend', 'scripts')


def foreign_product_modules(modules=None, root=ROOT):
    """已加载的产品模块里，文件不在本检出 backend/、scripts/ 下、却来自别的 G2C 检出的那些（名字和路径）。

    判据：模块文件路径里含 ``/backend/`` 或 ``/scripts/``，且不在 ``root`` 之下；第三方包（site-packages）不算。
    """
    root = Path(root).resolve()
    mine = [root / d for d in PRODUCT_DIRS]
    found = []
    for name, module in list((sys.modules if modules is None else modules).items()):
        path = getattr(module, '__file__', None)
        if not path or 'site-packages' in path or 'dist-packages' in path:
            continue
        resolved = Path(path).resolve()
        if not any(f'/{d}/' in str(resolved) for d in PRODUCT_DIRS):
            continue
        if not any(resolved.is_relative_to(d) for d in mine):
            found.append((name, str(resolved)))
    return found


def assert_own_checkout(modules=None, root=ROOT):
    found = foreign_product_modules(modules, root)
    if found:
        raise RuntimeError(f'产品代码不是来自本检出 {root}（检查 PYTHONPATH 与虚拟环境的 .pth）：{found[:5]}')


AUDIT_INFO_PREFIXES = ('LIO_PLANNING_', 'LIO_INTAKE_', 'LIO_HARNESS_TURN ', 'LIO_LEGACY_PATH ')


@contextmanager
def _audit_warnings():
    """收集本轮 cj_provider / cj_usage 审计日志：WARNING 及以上的全部行（M4_MODEL_UNKNOWN、LIO_RUN_UNKNOWN、
    LIO_INTAKE_REJECTED 等），再加 INFO 级的规划、意图、新旧链路去向。
    只有审计码和摘要字段，不含原文。返回 (全部收集的行, 其中 WARNING 及以上的行)。"""
    import logging
    found, warnings = [], []

    class Collect(logging.Handler):
        def emit(self, record):
            message = record.getMessage()
            if record.levelno >= logging.WARNING:
                warnings.append(message[:300])
                found.append(message[:300])
            elif message.startswith(AUDIT_INFO_PREFIXES):
                found.append(message[:300])

    handler = Collect(level=logging.INFO)
    loggers = [logging.getLogger(name) for name in ('cj_provider.audit', 'cj_usage.audit')]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        if logger.getEffectiveLevel() > logging.INFO:
            logger.setLevel(logging.INFO)  # 只在本轮内放开到 INFO，结束后恢复
    try:
        yield found, warnings
    finally:
        for logger, level in zip(loggers, levels):
            logger.removeHandler(handler)
            logger.setLevel(level)


def assert_synthetic_only(subjects, connection, temporary):
    """固定授权时钟的前提：评测进程、合成号、私有库。任何一条不满足就不组装。"""
    bad = sorted(s for s in subjects if not s.startswith(SYNTHETIC_PREFIX))
    if not subjects or bad:
        raise RuntimeError(f'评测执行器只给 {SYNTHETIC_PREFIX}* 合成号用，拒绝：{bad[:3]}')
    if os.environ.get('CJ_ENV') != 'local' or os.environ.get('CJ_M4_SYNTHETIC_ONLY') != '1':
        raise RuntimeError('评测执行器只在 CJ_ENV=local、CJ_M4_SYNTHETIC_ONLY=1 下组装')
    # 私有库：eval.runtime.private_database 起的临时 PG，连接走它自己目录下的 Unix socket
    host = Path(str(json.loads(Path(connection).read_text()).get('host', '')))
    temporary = Path(temporary)
    if not temporary.name.startswith('g2c-eval-') or not host.resolve().is_relative_to(temporary.resolve()):
        raise RuntimeError('评测执行器只连本次起的私有库')


def model_ledger(attempts):
    from eval.fees import PRICES, receipt_tokens
    out = {}
    for row in attempts:
        if row.get('kind') != 'model':
            continue
        usage = receipt_tokens(row)
        receipt = row.get('receipt') or {}
        supplier = (receipt.get('model_id'), receipt.get('region'))
        price = PRICES.get(supplier) if usage is not None else None
        key = f'{supplier[0]}@{supplier[1]}' if price is not None else 'unpriced'
        item = out.setdefault(key, {'calls': 0, 'prompt_tokens': 0, 'completion_tokens': 0, 'cny': '0'})
        item['calls'] += 1
        if price is None:
            cost = UNKNOWN_CALL_CNY
        else:
            item['prompt_tokens'] += usage['prompt_tokens']
            item['completion_tokens'] += usage['completion_tokens']
            cost = (Decimal(usage['prompt_tokens']) * price[0] + Decimal(usage['completion_tokens']) * price[1]) / Decimal(1_000_000)
        item['cny'] = str(Decimal(item['cny']) + cost)
    return out


def _app_locale(locale):
    return 'zh' if locale == 'zh' else 'en'
