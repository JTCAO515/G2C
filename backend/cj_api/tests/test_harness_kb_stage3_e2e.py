"""[Harness-KB-3] #2969 Comprehensive Stage 3 regression suite:
- Gated `CJ_LIO_HARNESS_TIERED_QWEN` fail-closed switch & zero-side-effect baseline
- Deterministic DashScope Qwen tiered router (`qwen3.8-flash` / `qwen4-35b-a3b` / `qwen4-max`)
- Provider-level `model_override` allowlist enforcement (zero Anthropic / DeepSeek)
- Zero-PII `TurnResult.trace['model_routing']` & 100% `prefix_key()` byte invariance
- Full `$0` deterministic `E2E-200` Baseline vs Full Stack scorecard gate.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx

from cj_agent.provider import (
    DASHSCOPE_ALLOWED_MODELS,
    DASHSCOPE_BEIJING_BASE,
    DashScopeConfig,
    M4_NATIVE_TURN_BUFFERED,
    MeteredDashScopeProvider,
    ProviderFailed,
)
from cj_api import kb_model_router
from cj_api.domain_kb_grounding import DomainGroundingBlock, DomainGroundingBundle
from cj_api.kb_harness_bridge import TurnGroundingResult
from cj_api.lio_harness import TurnRequest, TurnState, handle_turn, intents, switch
from cj_api.lio_harness.data import City, HistoryTurn, ModelTurn, Usage
from cj_api.lio_harness.ports import Ports
from cj_api.lio_harness.router import Route
from cj_api.lio_v4.answer_block_v2 import (
    ANSWER_BLOCK_V2_SCHEMA_PATH,
    LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
)
from eval.kb_harness_e2e_200 import (
    EXPECTED_E2E_COUNT,
    format_scorecard_markdown,
    run_e2e_200_benchmark,
)

TODAY = date(2027, 1, 1)
BEIJING = City('北京', '110000')
QWEN_KEY = 'synthetic-qwen-key-0123456789'


def _req(text: str, *, locale: str = 'zh', msg_id: str = 'm-kb3') -> TurnRequest:
    return TurnRequest('run-kb3', 'scope-kb3', msg_id, text, locale, TODAY)


def _route(key: str = 'general', *, posture: str | None = None) -> Route:
    return Route(intents.BY_KEY[key], 'rule', (), posture=posture)


def _s1_block(entry_id: str = 'payments.mobile.alipay', *, tier: str = 'S1', level: str = 'official_fact') -> DomainGroundingBlock:
    return DomainGroundingBlock(
        entry_id=entry_id,
        domain='payments',
        entry_domain='payments_tax_shopping',
        subtopic='mobile_pay',
        title='Alipay Foreign Card',
        summary='Single transactions up to 200 RMB waive the 3% international card fee.',
        actionable_steps=('Bind Visa or Mastercard in Alipay.',),
        warnings=(),
        evidence_level=level,
        source_tier=tier,
        evidence_badge='[S1 Official]',
        is_official=(level == 'official_fact'),
        checked_on='2027-01-01',
        expires_on='2027-06-01',
        is_expired=False,
        requires_allergen_disclaimer=False,
        requires_nonclinical_disclaimer=False,
        compliance_boundary=None,
        official_only=False,
        partner_links=None,
        source_urls=('https://www.alipay.com/',),
        needs_recheck_fields=(),
        relevance_score=25.0,
        rendered_text='[S1 Official] Alipay Foreign Card: single transactions up to 200 RMB waive the 3% fee.',
    )


def _grounding(blocks: tuple[DomainGroundingBlock, ...], *, cities: tuple[str, ...] = ('beijing',), locale: str = 'en') -> TurnGroundingResult:
    bundle = DomainGroundingBundle(
        enabled=True,
        locale=locale,
        as_of='2027-01-01',
        blocks=blocks,
        prompt_text='[S1 Official] test grounding',
        char_count=28,
        source_urls=tuple(u for b in blocks for u in b.source_urls),
        matched_domains=tuple({b.entry_domain for b in blocks}),
        has_expired=False,
        requires_allergen_disclaimer=False,
        requires_nonclinical_disclaimer=False,
        has_official_only=False,
        truncated=False,
    )
    return TurnGroundingResult(bundle=bundle, turn_cities=cities)


class TieredQwenSwitchTests(unittest.TestCase):
    def test_tiered_qwen_switch_defaults_off_and_fails_closed(self) -> None:
        self.assertEqual(switch.TIERED_QWEN, 'CJ_LIO_HARNESS_TIERED_QWEN')
        self.assertFalse(switch.tiered_qwen_enabled(environ={}))
        self.assertFalse(switch.tiered_qwen_enabled(environ={switch.TIERED_QWEN: '0'}))
        self.assertTrue(switch.tiered_qwen_enabled(environ={switch.TIERED_QWEN: '1'}))
        with self.assertLogs('cj_usage.audit', level='WARNING') as captured:
            for bad in ('on', 'true', ' 1', '', '2', 'flash'):
                self.assertFalse(switch.tiered_qwen_enabled(environ={switch.TIERED_QWEN: bad}))
        self.assertEqual(len(captured.records), 6)
        self.assertTrue(all(switch.TIERED_QWEN in r.getMessage() for r in captured.records))

    def test_switch_off_leaves_model_request_and_trace_untouched(self) -> None:
        captured_requests = []

        class _CapturingModel:
            def complete(self, request):
                captured_requests.append(request)
                return ModelTurn('You can bind a foreign Visa card in Alipay.', usage=Usage(50, 15, 30, 20))

        state = TurnState(city=BEIJING, history=(HistoryTurn('traveler', 'Hi'), HistoryTurn('lio', 'Hello')))
        state_port = SimpleNamespace(load=lambda _r: state, commit=lambda _r, _res: None)
        tool_port = SimpleNamespace(definitions=lambda: (), call=lambda *_a: None)
        env = {'CJ_LIO_HARNESS_TIERED_QWEN': '0', 'CJ_LIO_DOMAIN_KB_ENABLED': 'off'}
        with mock.patch.dict(os.environ, env, clear=False):
            res = handle_turn(_req('How to bind Visa to Alipay?', locale='en'), Ports(state=state_port, model=_CapturingModel(), tools=tool_port))
        self.assertTrue(res.handled)
        self.assertNotIn('model_routing', res.trace)
        self.assertEqual(len(captured_requests), 1)
        self.assertIsNone(captured_requests[0].model_id)


class TieredQwenRouterLogicTests(unittest.TestCase):
    def test_allowlist_strictly_matches_dashscope_qwen_zero_anthropic_or_deepseek(self) -> None:
        self.assertEqual(kb_model_router.DASHSCOPE_ALLOWED_QWEN_MODELS, DASHSCOPE_ALLOWED_MODELS)
        for forbidden in ('claude-3-5-sonnet', 'deepseek-chat', 'deepseek-reasoner', 'gpt-4o', 'qwen-turbo'):
            self.assertNotIn(forbidden, kb_model_router.DASHSCOPE_ALLOWED_QWEN_SET)
            with self.assertRaises(ValueError):
                kb_model_router.ModelRoutingDecision(
                    model_id=forbidden, tier='flash', reason='bad', attempt=0,
                    locale='en', city_count=1, kb_hit_count=1, kb_official_hit=True,
                )

    def test_routine_s1_single_city_zh_en_routes_to_qwen38_flash(self) -> None:
        for loc, text in (('en', 'How to bind Visa to Alipay in Beijing?'), ('zh', '北京怎么绑定支付宝外卡？')):
            decision = kb_model_router.select_tiered_qwen_model(
                _req(text, locale=loc),
                TurnState(city=BEIJING),
                _route('payment'),
                grounding=_grounding((_s1_block(),), cities=('beijing',), locale=loc),
                attempt=0,
                risk_level='low',
            )
            self.assertEqual(decision.model_id, 'qwen3.8-flash')
            self.assertEqual(decision.tier, 'flash')
            self.assertEqual(decision.reason, 's1_high_hit_zh_en')

    def test_multi_city_6_locales_planning_and_low_confidence_route_to_qwen4_35b_a3b(self) -> None:
        # Multi-city corridor
        d_multi = kb_model_router.select_tiered_qwen_model(
            _req('广佛线地铁怎么串联广州和佛山？', locale='zh'),
            TurnState(city=BEIJING),
            _route('city_transport'),
            grounding=_grounding((_s1_block(),), cities=('guangzhou', 'foshan'), locale='zh'),
            attempt=0,
            risk_level='low',
        )
        self.assertEqual((d_multi.model_id, d_multi.tier, d_multi.reason), ('qwen4-35b-a3b', 'standard', 'multi_city_corridor'))

        # Non-zh/en 6 locales
        for loc in ('ja', 'ko', 'fr', 'es', 'ru', 'de'):
            d_loc = kb_model_router.select_tiered_qwen_model(
                _req('Beijing metro guide', locale=loc),
                TurnState(city=BEIJING),
                _route('city_transport'),
                grounding=_grounding((_s1_block(),), cities=('beijing',), locale=loc),
                attempt=0,
                risk_level='low',
            )
            self.assertEqual((d_loc.model_id, d_loc.tier, d_loc.reason), ('qwen4-35b-a3b', 'standard', 'non_zh_en_locale'))

        # Complex planning intent
        d_plan = kb_model_router.select_tiered_qwen_model(
            _req('Plan a Beijing itinerary', locale='en'),
            TurnState(city=BEIJING),
            SimpleNamespace(intent=SimpleNamespace(key='trip_draft_plan'), posture='plan'),
            grounding=_grounding((_s1_block(),), cities=('beijing',), locale='en'),
            attempt=0,
            risk_level='low',
        )
        self.assertEqual((d_plan.model_id, d_plan.tier, d_plan.reason), ('qwen4-35b-a3b', 'standard', 'trip_planning_complex'))

        # Low-confidence / S3-only grounding
        d_s3 = kb_model_router.select_tiered_qwen_model(
            _req('Local street snacks in Beijing', locale='en'),
            TurnState(city=BEIJING),
            _route('food'),
            grounding=_grounding((_s1_block('s3.snack', tier='S3', level='community_experience'),), cities=('beijing',), locale='en'),
            attempt=0,
            risk_level='low',
        )
        self.assertEqual((d_s3.model_id, d_s3.tier, d_s3.reason), ('qwen4-35b-a3b', 'standard', 'low_confidence_kb_retrieval'))

    def test_step6_retry_and_high_risk_escalate_to_qwen4_max(self) -> None:
        # RT-18: Step 6 retries (`attempt >= 1`) are permanently forbidden from escalating to qwen4-max.
        d_retry = kb_model_router.select_tiered_qwen_model(
            _req('How to book Forbidden City?', locale='en'),
            TurnState(city=BEIJING),
            _route('general'),
            grounding=_grounding((_s1_block(),), cities=('beijing',), locale='en'),
            attempt=1,
            risk_level='low',
        )
        self.assertEqual((d_retry.model_id, d_retry.tier, d_retry.reason), ('qwen4-35b-a3b', 'standard', 'step6_retry_no_max_escalation'))

        d_risk = kb_model_router.select_tiered_qwen_model(
            _req('Severe peanut allergy in Beijing', locale='en'),
            TurnState(city=BEIJING),
            _route('food'),
            grounding=_grounding((_s1_block(),), cities=('beijing',), locale='en'),
            attempt=0,
            risk_level='high',
        )
        self.assertEqual((d_risk.model_id, d_risk.tier, d_risk.reason), ('qwen4-max', 'max', 'high_risk_decision'))

    def test_prefix_key_invariant_with_tiered_qwen_enabled(self) -> None:
        state = TurnState(city=BEIJING, history=(HistoryTurn('traveler', 'Hi'), HistoryTurn('lio', 'Hello')))
        state_port = SimpleNamespace(load=lambda _r: state, commit=lambda _r, _res: None)
        tool_port = SimpleNamespace(definitions=lambda: (), call=lambda *_a: None)

        class _StaticModel:
            def complete(self, _request):
                return ModelTurn('Check official notices before visiting.', usage=Usage(40, 10, 20, 20))

        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_TIERED_QWEN': '0'}, clear=False):
            r_off = handle_turn(_req('How to bind Visa to Alipay?', locale='en'), Ports(state=state_port, model=_StaticModel(), tools=tool_port))
        with mock.patch.dict(os.environ, {'CJ_LIO_DOMAIN_KB_ENABLED': 'on', 'CJ_LIO_HARNESS_TIERED_QWEN': '1'}, clear=False):
            r_on = handle_turn(_req('How to bind Visa to Alipay?', locale='en'), Ports(state=state_port, model=_StaticModel(), tools=tool_port))

        self.assertEqual(r_off.trace['prefix_key'], r_on.trace['prefix_key'])
        self.assertIn('model_routing', r_on.trace)
        self.assertEqual(r_on.trace['model_routing']['selected_model'], 'qwen3.8-flash')
        # Zero user text / PII inside trace['model_routing']
        routing_blob = json.dumps(r_on.trace['model_routing'], ensure_ascii=False)
        self.assertNotIn('Alipay', routing_blob)
        self.assertNotIn('scope-kb3', routing_blob)


class ProviderModelOverrideTests(unittest.TestCase):
    def test_dashscope_provider_honors_allowlisted_override_and_rejects_disallowed(self) -> None:
        captured_bodies: list[dict] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.read().decode('utf-8'))
            captured_bodies.append(body)
            model_id = body['model']
            sse = (
                f'data: {json.dumps({"id": "resp-override-1", "object": "chat.completion.chunk", "model": model_id, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "OK"}, "finish_reason": None}]})}\n\n'
                f'data: {json.dumps({"id": "resp-override-1", "object": "chat.completion.chunk", "model": model_id, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}})}\n\n'
                'data: [DONE]\n\n'
            ).encode('utf-8')
            return httpx.Response(200, stream=httpx.ByteStream(sse), headers={'content-type': 'text/event-stream'})

        auth = SimpleNamespace(
            check_date=lambda: None,
            begin=lambda *_a, **_kw: None,
            finish=lambda *_a, **_kw: None,
            fail=lambda *_a, **_kw: None,
        )
        cfg = DashScopeConfig(DASHSCOPE_BEIJING_BASE, 'qwen3.8-flash', QWEN_KEY, max_output_tokens=1536)
        provider = MeteredDashScopeProvider(cfg, auth, transport=httpx.MockTransport(_handler))

        receipt: dict = {}
        native_reply: dict = {}
        dummy_tools = [{'type': 'function', 'function': {'name': 'fact', 'description': 'd', 'parameters': {'type': 'object', 'properties': {}}}}]
        chunks = list(provider.invoke(
            [{'role': 'user', 'content': 'hello'}],
            'system',
            'attempt-override-1',
            tools=dummy_tools,
            receipt=receipt,
            guard=lambda: True,
            native_reply=native_reply,
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            final_answer=True,
            lio_answer=True,
            model_override='qwen4-max',
        ))
        self.assertEqual(''.join(chunks), 'OK')
        self.assertEqual(captured_bodies[-1]['model'], 'qwen4-max')
        self.assertEqual(receipt['model_id'], 'qwen4-max')

        # Disallowed / non-DashScope models fail closed immediately before any HTTP send.
        for bad in ('claude-3-5-sonnet', 'deepseek-chat', 'qwen-turbo'):
            with self.assertRaises(ProviderFailed):
                list(provider.invoke(
                    [{'role': 'user', 'content': 'hello'}],
                    'system',
                    'attempt-override-bad',
                    tools=dummy_tools,
                    receipt={},
                    guard=lambda: True,
                    native_reply={},
                    native_turn_profile=M4_NATIVE_TURN_BUFFERED,
                    final_answer=True,
                    lio_answer=True,
                    model_override=bad,
                ))


class Stage3E2E200GateTests(unittest.TestCase):
    def test_e2e_200_baseline_vs_full_stack_scorecard_gate(self) -> None:
        # Locked AnswerBlock.v2 schema SHA-256 unchanged.
        self.assertEqual(
            hashlib.sha256(ANSWER_BLOCK_V2_SCHEMA_PATH.read_bytes()).hexdigest(),
            LOCKED_ANSWER_BLOCK_V2_SCHEMA_SHA256,
        )

        report = run_e2e_200_benchmark()
        self.assertEqual(report['external_paid_api_calls'], 0)
        self.assertEqual(report['corpus_summary']['total_cases'], EXPECTED_E2E_COUNT)

        base = report['baseline']
        full = report['full_stack']

        # Baseline has 0 KB grounding & tiered Qwen disabled; Full Stack lifts coverage dramatically.
        self.assertEqual(base['kb_grounding_hits'], 0)
        self.assertGreaterEqual(full['kb_grounding_coverage_pct'], 90.0)

        # Strict 3-state separation (RT-12): zero failures in both baseline and full_stack.
        self.assertTrue(report['strict_gate']['passed'], f"strict_gate failed: {report['strict_gate']['failures']}")
        self.assertEqual(base['three_state_counts']['failed'], 0)
        self.assertEqual(full['three_state_counts']['failed'], 0)

        # Full 16 real matched domains + 8 locales covered.
        self.assertEqual(full['domains_16_covered'], 16)
        self.assertEqual(full['locales_8_covered'], 8)

        # Full 61x2 = 122 contrastive pairs: zero regressions, zero failures, honest handled/declined split.
        c61 = full['contrastive_61_summary']
        self.assertEqual(full['contrastive_61_cases_executed'], 122)
        self.assertEqual(full['contrastive_61_regressions'], 0)
        self.assertEqual(c61['pairs_with_failed'], 0)
        self.assertEqual(c61['pairs_both_handled'] + c61['pairs_with_declined'], 61)

        # 42/42 ADR-0018 official-exclusive venues + 1 HKPM negative control: exact (kind, target_ref), 0 leaks.
        self.assertEqual(full['official_exclusive_30_pass'], 42)
        self.assertEqual(full['official_exclusive_all_pass'], 43)
        self.assertEqual(full['official_exclusive_hkpm_neg_pass'], 1)
        self.assertEqual(full['official_exclusive_commission_leaks'], 0)
        self.assertEqual(full['official_exclusive_card_mismatches'], 0)
        self.assertEqual(full['source_card_citation_mismatches'], 0)

        # 2027 CNY Golden Week Top-15 cities strictly grounded & freshness-checked.
        self.assertEqual(full['cny_2027_hits'], 15)

        # Privacy not_granted / withheld: all-surface zero PII & ordinary preference leak (RT-13).
        self.assertEqual(full['privacy_zero_leak_pass'], 10)
        self.assertEqual(full['privacy_pii_leaks'], 0)

        # Cross-city exact isolation & safety redlines.
        self.assertEqual(full['cross_city_isolation_pass'], 10)
        self.assertEqual(full['safety_redline_pass'], 10)

        # Zero external paid tool calls; local KB tools exercised; all real ModelPort.complete calls counted.
        self.assertGreater(full['local_kb_tool_calls'], 0)
        self.assertEqual(full['external_paid_tool_calls'], 0)
        self.assertGreaterEqual(full['model_complete_calls_total'], full['three_state_counts']['handled'])

        # 100% emitted AnswerBlock.v2 schema pass (never counting declined None as passed) & 100% prefix_key invariance.
        self.assertEqual(full['answer_block_v2_failed'], 0)
        self.assertEqual(full['answer_block_v2_schema_pass'], full['answer_block_v2_emitted'])
        self.assertEqual(
            full['answer_block_v2_emitted'] + full['answer_block_v2_none_declined'],
            EXPECTED_E2E_COUNT,
        )
        self.assertEqual(full['prefix_key_invariance_pass'], full['prefix_key_invariance_total'])

        # Tiered Qwen distribution stays strictly within DashScope allowlist with 0 retry escalations to qwen4-max (RT-18).
        self.assertEqual(full['disallowed_models'], [])
        self.assertGreater(full['tiered_qwen_model_counts'].get('qwen3.8-flash', 0), 0)
        self.assertGreater(full['tiered_qwen_model_counts'].get('qwen4-35b-a3b', 0), 0)
        self.assertEqual(full['tiered_qwen_model_counts'].get('qwen4-max', 0), 0)
        self.assertEqual(full['tiered_qwen_retry_escalations_to_max'], 0)

        # CI-jitter-tolerant latency guard (p95 well under 1s offline; typically ~35ms).
        self.assertLess(full['latency_ms']['p95'], 1000.0)

        # Markdown scorecard formats cleanly.
        md = format_scorecard_markdown(report)
        self.assertIn('E2E-200 Deterministic KB x Harness v4 Scorecard', md)
        self.assertIn('16/16', md)
        self.assertIn('8/8', md)

    def test_hk_rollout_runbook_exists_and_requires_jt_written_approval(self) -> None:
        runbook = Path(__file__).resolve().parents[3] / 'docs' / 'ops' / 'hk-kb-harness-rollout.md'
        self.assertTrue(runbook.is_file())
        content = runbook.read_text(encoding='utf-8')
        self.assertIn('须 JT 书面批准后方可执行', content)
        for key in (
            'CJ_LIO_DOMAIN_KB_ENABLED=on',
            'CJ_LIO_HARNESS_KB_TOOLS=1',
            'CJ_LIO_HARNESS_KB_VERIFY=1',
            'CJ_LIO_HARNESS_TIERED_QWEN=1',
        ):
            self.assertIn(key, content)
