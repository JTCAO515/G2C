"""All-Qwen DashScope routing, region selection, tier allowlist & fail-closed tests (#2969, 2026-12-31)."""
import asyncio
from datetime import datetime, timezone
import json

import pytest

from cj_agent.provider import (
    DASHSCOPE_ALLOWED_MODELS,
    DASHSCOPE_BEIJING_BASE,
    DASHSCOPE_BEIJING_HOST,
    DASHSCOPE_BEIJING_REGION,
    DASHSCOPE_SINGAPORE_BASE,
    DASHSCOPE_SINGAPORE_HOST,
    DASHSCOPE_SINGAPORE_REGION,
    DASHSCOPE_SUPPLIERS,
    DEEPSEEK_BASE,
    DEEPSEEK_MODEL,
    M4_BASE,
    M4_MODEL,
    M4_NATIVE_TURN_BUFFERED,
    M4_NATIVE_TURN_PROFILE_V2,
    M4_NATIVE_TURN_STREAM,
    M4_SUPPLIERS,
    DashScopeConfig,
    MeteredDashScopeProvider,
    ProviderFailed,
    ProviderUnknown,
    _m4_wire,
    dashscope_base_url,
    m4_supplier,
    resolve_dashscope_answer_model,
    resolve_dashscope_model,
    resolve_dashscope_region,
)
from cj_api.real_services import RealServices
from cj_cleanup import memory_inputs
from cj_usage.authorization_budget import AuthorizationBudget, MODEL_PRICES, _price_receipt, canonical
from test_provider_deepseek import (
    ATTEMPT,
    QWEN_KEY,
    QWEN_USAGE,
    TOOLS,
    budget,
    event,
    install,
    qwen_compact_reply,
    run,
    wire,
)

AMAP_KEY = 'synthetic-amap-key-0123456789'


def qwen_stream_answer(model_id, text='先去故宫，再去景山。', *, rid='qwen-ans', usage=QWEN_USAGE):
    return wire(
        event({'role': 'assistant', 'content': text}, model=model_id, rid=rid),
        event({}, 'stop', usage, model=model_id, rid=rid),
    )


def test_region_and_model_resolvers_default_and_fail_closed():
    assert resolve_dashscope_region({}) == DASHSCOPE_BEIJING_REGION
    assert resolve_dashscope_region({'CJ_DASHSCOPE_REGION': 'cn-beijing'}) == 'cn-beijing'
    assert resolve_dashscope_region({'CJ_DASHSCOPE_REGION': 'ap-southeast-1'}) == 'ap-southeast-1'
    assert dashscope_base_url('cn-beijing') == DASHSCOPE_BEIJING_BASE
    assert dashscope_base_url('ap-southeast-1') == DASHSCOPE_SINGAPORE_BASE

    for bad in ('', ' ', 'cn-shanghai', 'us-east-1', ' cn-beijing ', 'AP-SOUTHEAST-1', 'api.deepseek.com'):
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_REGION'):
            resolve_dashscope_region({'CJ_DASHSCOPE_REGION': bad})
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_REGION'):
            dashscope_base_url(bad)

    assert resolve_dashscope_model({}) == 'qwen3.8-flash'
    assert resolve_dashscope_answer_model({}, primary_model='qwen-plus') == 'qwen-plus'
    for model_id in DASHSCOPE_ALLOWED_MODELS:
        assert resolve_dashscope_model({'CJ_DASHSCOPE_MODEL': model_id}) == model_id
        assert resolve_dashscope_answer_model({'CJ_DASHSCOPE_ANSWER_MODEL': model_id}) == model_id

    for bad_model in ('', 'qwen-turbo', 'qwen3.6-flash', 'deepseek-flash', 'claude-3-5-sonnet', 'gpt-4o', ' qwen-plus '):
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_MODEL'):
            resolve_dashscope_model({'CJ_DASHSCOPE_MODEL': bad_model})
        with pytest.raises(ValueError, match='CJ_DASHSCOPE_ANSWER_MODEL'):
            resolve_dashscope_answer_model({'CJ_DASHSCOPE_ANSWER_MODEL': bad_model})


def test_all_10_dashscope_region_model_pairs_are_registered_priced_and_accepted_for_erasure():
    assert len(DASHSCOPE_ALLOWED_MODELS) == 5
    assert DASHSCOPE_ALLOWED_MODELS == ('qwen3.8-flash', 'qwen-plus', 'qwen3.7-plus', 'qwen4-35b-a3b', 'qwen4-max')
    assert len(DASHSCOPE_SUPPLIERS) == 10
    assert M4_SUPPLIERS['dashscope'] is DASHSCOPE_SUPPLIERS[('cn-beijing', 'qwen3.8-flash')]

    for region, base_url in ((DASHSCOPE_BEIJING_REGION, DASHSCOPE_BEIJING_BASE),
                             (DASHSCOPE_SINGAPORE_REGION, DASHSCOPE_SINGAPORE_BASE)):
        for model_id in DASHSCOPE_ALLOWED_MODELS:
            cfg = DashScopeConfig(base_url, model_id, QWEN_KEY, max_output_tokens=1536)
            sup = m4_supplier(cfg)
            assert sup is not None
            assert (sup.region, sup.base_url, sup.model_id, sup.strict_schema) == (region, base_url, model_id, True)
            assert (model_id, region, base_url) in MODEL_PRICES
            assert (base_url, model_id) in memory_inputs.REGISTERED_MODELS

    # Unlisted combinations stay rejected everywhere.
    assert m4_supplier(DashScopeConfig(DASHSCOPE_BEIJING_BASE, 'qwen-turbo', QWEN_KEY)) is None
    assert m4_supplier(DashScopeConfig(DASHSCOPE_BEIJING_BASE, DEEPSEEK_MODEL, QWEN_KEY)) is None
    assert m4_supplier(DashScopeConfig(DEEPSEEK_BASE, M4_MODEL, QWEN_KEY)) is None
    assert m4_supplier(DashScopeConfig('https://dashscope-us.aliyuncs.com/compatible-mode/v1', M4_MODEL, QWEN_KEY)) is None


@pytest.mark.parametrize('region,base_url,answer_model,expected_in,expected_out', [
    ('cn-beijing', DASHSCOPE_BEIJING_BASE, 'qwen-plus', 8, 20),
    ('cn-beijing', DASHSCOPE_BEIJING_BASE, 'qwen3.7-plus', 8, 20),
    ('cn-beijing', DASHSCOPE_BEIJING_BASE, 'qwen4-35b-a3b', 4, 24),
    ('cn-beijing', DASHSCOPE_BEIJING_BASE, 'qwen4-max', 100, 300),
    ('ap-southeast-1', DASHSCOPE_SINGAPORE_BASE, 'qwen-plus', 30, 90),
    ('ap-southeast-1', DASHSCOPE_SINGAPORE_BASE, 'qwen4-35b-a3b', 5, 27),
    ('ap-southeast-1', DASHSCOPE_SINGAPORE_BASE, 'qwen4-max', 113, 338),
])
def test_stream2_routes_to_dashscope_answer_tier_while_structured_stays_on_primary(
    tmp_path, monkeypatch, region, base_url, answer_model, expected_in, expected_out
):
    journal = budget(tmp_path)
    ans_provider = MeteredDashScopeProvider(
        DashScopeConfig(base_url, answer_model, QWEN_KEY, max_output_tokens=1536), journal)
    primary = MeteredDashScopeProvider(
        DashScopeConfig(base_url, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal, answer=ans_provider)

    assert primary.supplier_for(M4_NATIVE_TURN_BUFFERED) is ans_provider.supplier
    assert primary.supplier_for(M4_NATIVE_TURN_PROFILE_V2) is primary.supplier
    assert primary.supplier_for(M4_NATIVE_TURN_STREAM) is primary.supplier
    assert primary.supplier_for(None) is primary.supplier

    ans_sent, pri_sent = [], []
    install(monkeypatch, ans_provider, ans_sent, qwen_stream_answer(answer_model))
    install(monkeypatch, primary, pri_sent, qwen_compact_reply())

    # 1. STREAM@2 goes to answer tier, with enable_thinking=False (never DeepSeek thinking / low-retry).
    output, receipt = run(
        primary,
        tools=TOOLS,
        native_turn_profile=M4_NATIVE_TURN_BUFFERED,
        native_reply={},
        effort='max',
    )
    assert pri_sent == [] and len(ans_sent) == 1
    assert ans_sent[0]['model'] == answer_model
    assert ans_sent[0]['enable_thinking'] is False and 'thinking' not in ans_sent[0]
    assert ''.join(c for c in output if isinstance(c, str)) == '先去故宫，再去景山。'
    assert (receipt['model_id'], receipt['region'], receipt['endpoint']) == (answer_model, region, base_url)
    rows = journal.inspect()
    assert _price_receipt('model', canonical(rows[0]['receipt']).decode()) == (
        QWEN_USAGE['prompt_tokens'] * expected_in + QWEN_USAGE['completion_tokens'] * expected_out
    )

    # 2. Structured V2 turn stays on primary qwen3.8-flash.
    _, pri_receipt = run(
        primary,
        attempt=ATTEMPT[:-1] + 'c',
        tools=TOOLS,
        native_turn_profile=M4_NATIVE_TURN_PROFILE_V2,
        native_reply={},
    )
    assert len(pri_sent) == 1 and pri_sent[0]['model'] == M4_MODEL
    assert (pri_receipt['model_id'], pri_receipt['region'], pri_receipt['endpoint']) == (M4_MODEL, region, base_url)


def test_dashscope_answer_provider_never_triggers_deepseek_low_retry(tmp_path, monkeypatch):
    monkeypatch.setenv('CJ_LIO_TARGETED_MAX', '1')
    journal = budget(tmp_path)
    ans = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, 'qwen4-max', QWEN_KEY, max_output_tokens=1536), journal)
    primary = MeteredDashScopeProvider(DashScopeConfig(M4_BASE, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal, answer=ans)
    sent = []
    # Finish reason 'length' with empty text would have triggered DeepSeek low retry; Qwen answer must NOT retry.
    install(monkeypatch, ans, sent, wire(event({'content': ''}, 'length', QWEN_USAGE, model='qwen4-max', rid='q-cut')))
    with pytest.raises(ProviderUnknown):
        run(primary, tools=TOOLS, native_turn_profile=M4_NATIVE_TURN_BUFFERED, native_reply={},
            guarded_connect=True, effort='max')
    assert len(sent) == 1
    assert len(journal.inspect()) == 1


def test_cross_region_or_identical_dashscope_answer_provider_is_rejected(tmp_path):
    journal = budget(tmp_path)
    sg_plus = MeteredDashScopeProvider(
        DashScopeConfig(DASHSCOPE_SINGAPORE_BASE, 'qwen-plus', QWEN_KEY, max_output_tokens=1536), journal)
    cn_flash = MeteredDashScopeProvider(
        DashScopeConfig(DASHSCOPE_BEIJING_BASE, M4_MODEL, QWEN_KEY, max_output_tokens=1536), journal)
    with pytest.raises(ProviderFailed):
        MeteredDashScopeProvider(DashScopeConfig(DASHSCOPE_BEIJING_BASE, M4_MODEL, QWEN_KEY), journal, answer=sg_plus)
    with pytest.raises(ProviderFailed):
        MeteredDashScopeProvider(DashScopeConfig(DASHSCOPE_BEIJING_BASE, M4_MODEL, QWEN_KEY), journal, answer=cn_flash)


@pytest.mark.parametrize('region,expected_host,base_url', [
    ('cn-beijing', DASHSCOPE_BEIJING_HOST, DASHSCOPE_BEIJING_BASE),
    ('ap-southeast-1', DASHSCOPE_SINGAPORE_HOST, DASHSCOPE_SINGAPORE_BASE),
])
def test_m4_wire_dials_configured_dashscope_region_host(monkeypatch, region, expected_host, base_url):
    dialed = []

    async def refuse(host, port, **options):
        dialed.append((host, port, options['server_hostname']))
        raise OSError('offline test')

    monkeypatch.setattr(asyncio, 'open_connection', refuse)
    cfg = DashScopeConfig(base_url, 'qwen4-max', QWEN_KEY, max_output_tokens=1536)

    async def drain():
        async for _ in _m4_wire(cfg, b'{}', lambda: True):
            pass

    with pytest.raises(Exception):
        asyncio.run(drain())
    assert dialed == [(expected_host, 443, expected_host)]


def test_real_services_from_environment_defaults_to_all_qwen_and_supports_region_and_tiers(tmp_path, monkeypatch):
    auth_dir = tmp_path / 'auth'
    auth_dir.mkdir()
    (auth_dir / 'invited.json').write_text(json.dumps(['m4-synthetic-test-1']))
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('CJ_M4_SYNTHETIC_ONLY', '1')
    monkeypatch.setenv('CJ_MODEL_API_KEY', QWEN_KEY)
    monkeypatch.setenv('CJ_AMAP_WEB_KEY', AMAP_KEY)
    for var in ('CJ_MODEL_PROVIDER', 'CJ_DEEPSEEK_API_KEY', 'CJ_DEEPSEEK_API_KEY_FILE',
                'CJ_DASHSCOPE_REGION', 'CJ_DASHSCOPE_MODEL', 'CJ_DASHSCOPE_ANSWER_MODEL',
                'CJ_MODEL_API_KEY_FILE', 'CJ_AMAP_WEB_KEY_FILE', 'CJ_M4_BUDGET_PRODUCER'):
        monkeypatch.delenv(var, raising=False)

    # 1. Default: 100% DashScope cn-beijing qwen3.8-flash, zero DeepSeek key required.
    svc = RealServices.from_environment(auth_dir)
    assert svc.model.supplier.region == 'cn-beijing'
    assert svc.model.supplier.base_url == DASHSCOPE_BEIJING_BASE
    assert svc.model.supplier.model_id == 'qwen3.8-flash'
    assert svc.model.answer is None

    # 2. Singapore international + distinct STREAM@2 answer tier (qwen4-max).
    monkeypatch.setenv('CJ_DASHSCOPE_REGION', 'ap-southeast-1')
    monkeypatch.setenv('CJ_DASHSCOPE_MODEL', 'qwen4-35b-a3b')
    monkeypatch.setenv('CJ_DASHSCOPE_ANSWER_MODEL', 'qwen4-max')
    svc_sg = RealServices.from_environment(auth_dir)
    assert (svc_sg.model.supplier.region, svc_sg.model.supplier.model_id) == ('ap-southeast-1', 'qwen4-35b-a3b')
    assert svc_sg.model.answer is not None
    assert (svc_sg.model.answer.supplier.region, svc_sg.model.answer.supplier.model_id) == ('ap-southeast-1', 'qwen4-max')
    assert svc_sg.model.supplier_for(M4_NATIVE_TURN_BUFFERED).model_id == 'qwen4-max'
    assert svc_sg.model.supplier_for(M4_NATIVE_TURN_PROFILE_V2).model_id == 'qwen4-35b-a3b'

    # 3. Invalid region / model / answer model / conflicting deepseek+answer_model fail closed.
    monkeypatch.setenv('CJ_MODEL_PROVIDER', 'deepseek')
    monkeypatch.setenv('CJ_DEEPSEEK_API_KEY', 'sk-synthetic-ds-key')
    with pytest.raises(ValueError, match='cannot be combined'):
        RealServices.from_environment(auth_dir)

    monkeypatch.setenv('CJ_MODEL_PROVIDER', 'dashscope')
    monkeypatch.setenv('CJ_DASHSCOPE_ANSWER_MODEL', 'claude-opus')
    with pytest.raises(ValueError, match='CJ_DASHSCOPE_ANSWER_MODEL'):
        RealServices.from_environment(auth_dir)

    monkeypatch.delenv('CJ_DASHSCOPE_ANSWER_MODEL')
    monkeypatch.setenv('CJ_DASHSCOPE_REGION', 'eu-central-1')
    with pytest.raises(ValueError, match='CJ_DASHSCOPE_REGION'):
        RealServices.from_environment(auth_dir)
