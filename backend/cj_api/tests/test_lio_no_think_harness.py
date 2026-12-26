"""#2505: End-to-end integration of strict `thinking=disabled` allowlist through Lio Harness, Host, RealServices & Provider."""
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import httpx

from cj_agent.provider import (
    DEEPSEEK_BASE,
    DEEPSEEK_MODEL,
    DEEPSEEK_REASONING_TOKENS,
    DashScopeConfig,
    M4_BASE,
    M4_MODEL,
    M4_NATIVE_TURN_BUFFERED,
    MeteredDashScopeProvider,
)
from cj_api import lio_harness_host as host
from cj_api.lio_harness import Ports, TurnRequest, TurnState, handle_turn
from cj_api.lio_harness.data import ModelTurn, ToolCall, Usage
from cj_api.real_services import NATIONAL_TOOLS, ModelInput, RealTools
from cj_cleanup import memory_inputs
from cj_usage.authorization_budget import AuthorizationBudget, canonical
from test_lio_harness_host import DAY, SHANGHAI, WEATHER, Worker, call, run as run_host


def _make_deepseek_pair(tmp_path):
    auth = AuthorizationBudget(Path(tmp_path), clock=lambda: datetime(2026, 11, 4, tzinfo=timezone.utc))
    deepseek = MeteredDashScopeProvider(
        DashScopeConfig(DEEPSEEK_BASE, DEEPSEEK_MODEL, 'sk-test-ds-key-0123456789', max_output_tokens=1536),
        auth,
    )
    qwen = MeteredDashScopeProvider(
        DashScopeConfig(M4_BASE, M4_MODEL, 'sk-test-qwen-key-0123456789', max_output_tokens=1536),
        auth,
        answer=deepseek,
    )
    return qwen, deepseek


def _sse_answer(text, rid='ds-h1'):
    chunks = [
        f'data: {json.dumps({"id": rid, "model": DEEPSEEK_MODEL, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]})}\n\n',
        f'data: {json.dumps({"id": rid, "model": DEEPSEEK_MODEL, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 90, "completion_tokens": 20, "total_tokens": 110}})}\n\n',
        'data: [DONE]\n\n',
    ]
    return b''.join(c.encode('utf-8') for c in chunks)


class NoThinkHarnessIntegration(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in ('CJ_LIO_NO_THINK', 'CJ_LIO_TARGETED_MAX', 'CJ_LIO_HARNESS_EFFORT')}
        for k in self._saved:
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_weather_single_turn_sets_no_think_true_on_request_and_trace_only_when_switch_on(self):
        for switch_val, expected_no_think, expected_mode in (('0', False, 'low'), ('1', True, 'disabled')):
            with self.subTest(switch=switch_val):
                os.environ['CJ_LIO_NO_THINK'] = switch_val
                worker = Worker(
                    [
                        [call('weather', {'city': '上海'})],
                        '明天上海小雨，气温约 10–15°C，建议带伞。',
                    ],
                    tools_table={'tool.weather': WEATHER},
                    city=SHANGHAI,
                )
                traces = []
                out = run_host('上海明天天气怎么样？', worker, locale='zh', trace=SimpleNamespace(record=traces.append))
                self.assertIsNotNone(out.result)
                model_ops = [arg for _, reg, arg in worker.operations if reg == 'model.tool_turn']
                self.assertGreaterEqual(len(model_ops), 1)
                self.assertEqual(model_ops[0].no_think, expected_no_think)
                self.assertEqual(traces[0]['thinking_mode'], expected_mode)
                self.assertEqual(traces[0]['calls'][0]['thinking_mode'], expected_mode)
                slim = host.slim_trace(traces[0])
                self.assertEqual(slim['thinking_mode'], expected_mode)
                self.assertEqual(slim['calls'][0]['thinking_mode'], expected_mode)

    def test_allergy_safety_visa_and_multiturn_always_send_explicit_no_think_false(self):
        os.environ['CJ_LIO_NO_THINK'] = '1'
        cases = [
            ('allergy', '我对花生过敏，上海明天天气怎么样？', 'zh', None),
            ('visa', '美国护照来上海可以240小时过境免签吗？', 'zh', None),
            ('food', '成都有什么好吃的火锅？', 'zh', None),
            ('unverified_locale', '明日の上海の天気はどうですか？', 'ja', None),
            ('multi_turn', '上海明天天气怎么样？', 'zh', ['你好，我想去上海玩']),
        ]
        for label, question, locale, prior_texts in cases:
            with self.subTest(label=label):
                from test_lio_harness_host import Legacy
                worker = Worker(['好的，这是相关信息。'], city=SHANGHAI)
                traces = []
                legacy = Legacy(texts=prior_texts or ())
                run_host(question, worker, legacy=legacy, locale=locale, trace=SimpleNamespace(record=traces.append))
                model_ops = [arg for _, reg, arg in worker.operations if reg == 'model.tool_turn']
                if model_ops:
                    self.assertTrue(all(op.no_think is False for op in model_ops), label)
                if traces:
                    self.assertNotEqual(traces[0].get('thinking_mode'), 'disabled', label)

    def test_retry_after_check_failure_automatically_disables_no_think_on_attempt_1(self):
        os.environ['CJ_LIO_NO_THINK'] = '1'
        seen_requests = []

        class RecordingModel:
            def __init__(self):
                self._n = 0

            def complete(self, req):
                seen_requests.append(req)
                self._n += 1
                if self._n == 1:
                    # Force a check failure (leaked internal identifier triggers retry).
                    return ModelTurn(text='run_id 明天北京晴。', tool_calls=(), finish='stop', usage=Usage(50, 10))
                return ModelTurn(text='明天北京晴，适合出行。', tool_calls=(), finish='stop', usage=Usage(60, 12))

        class EmptyTools:
            def definitions(self):
                return ()

            def run(self, name, arguments):
                return SimpleNamespace(ok=True, data={})

        req = TurnRequest(text='北京明天天气怎么样？', locale='zh', today=DAY, run_id='run-r1', account='acc-1', message_id='msg-1')
        outcome = handle_turn(
            req,
            Ports(
                model=RecordingModel(),
                tools=EmptyTools(),
                state=SimpleNamespace(load=lambda _req: TurnState(), commit=lambda _req, _res: None),
            ),
        )
        self.assertGreaterEqual(len(seen_requests), 2)
        self.assertTrue(seen_requests[0].no_think)
        self.assertFalse(seen_requests[1].no_think)
        self.assertEqual(outcome.trace['calls'][0]['thinking_mode'], 'disabled')
        self.assertEqual(outcome.trace['calls'][-1]['thinking_mode'], 'low')
        self.assertEqual(outcome.trace['thinking_mode'], 'low')

    def test_step_2_and_provider_thinking_out_keep_trace_consistent_with_provider_mode(self):
        """#2505 R1 P1-1: trace['thinking_mode'] reflects actual provider thinking_out & step>=2 downgrade."""
        os.environ['CJ_LIO_NO_THINK'] = '1'
        seen_requests = []

        # 1. Multi-step tool loop: step 0 & 1 get no_think=True, step 2 drops to no_think=False & thinking_mode='low'.
        class MultiStepModel:
            def complete(self, req):
                seen_requests.append(req)
                if req.step < 2:
                    return ModelTurn(
                        text='',
                        tool_calls=(ToolCall(f'c{req.step}', 'weather', {'city': f'上海{req.step}'}),),
                        finish='tool_calls',
                        usage=Usage(40, 10),
                        thinking_mode='disabled' if req.no_think else 'low',
                    )
                return ModelTurn(
                    text='明天上海晴，气温 10–16°C。',
                    tool_calls=(),
                    finish='stop',
                    usage=Usage(60, 15),
                    thinking_mode='low',
                )

        class StubTools:
            def definitions(self):
                return ()

            def run(self, name, arguments):
                return SimpleNamespace(ok=True, data=WEATHER)

        req = TurnRequest(text='上海明天天气怎么样？', locale='zh', today=DAY, run_id='run-s2', account='acc-1', message_id='msg-s2')
        outcome = handle_turn(
            req,
            Ports(
                model=MultiStepModel(),
                tools=StubTools(),
                state=SimpleNamespace(load=lambda _req: TurnState(), commit=lambda _req, _res: None),
            ),
        )
        self.assertGreaterEqual(len(seen_requests), 3)
        self.assertEqual([r.no_think for r in seen_requests[:3]], [True, True, False])
        self.assertEqual([c['thinking_mode'] for c in outcome.trace['calls'] if c['kind'] == 'model'][:3],
                         ['disabled', 'disabled', 'low'])
        self.assertEqual(outcome.trace['thinking_mode'], 'low')
        self.assertEqual(host.slim_trace(outcome.trace)['thinking_mode'], 'low')

        # 2. Provider defense-in-depth overrides requested no_think=True -> thinking_out={'mode': 'low'} via WorkerModel.
        worker = Worker(['明天上海晴，适合出行。'], city=SHANGHAI)
        orig_stream = worker._registered_stream

        def stream_with_provider_downgrade(binding, key, registration, argument, **kwargs):
            if registration == 'model.tool_turn' and getattr(argument, 'thinking_out', None) is not None:
                argument.thinking_out.update(mode='low', source='default')
            return orig_stream(binding, key, registration, argument, **kwargs)

        worker._registered_stream = stream_with_provider_downgrade
        traces = []
        run_host('上海明天天气怎么样？', worker, locale='zh', trace=SimpleNamespace(record=traces.append))
        self.assertEqual(traces[0]['calls'][0]['thinking_mode'], 'low')
        self.assertEqual(traces[0]['thinking_mode'], 'low')
        self.assertEqual(host.slim_trace(traces[0])['thinking_mode'], 'low')

    def test_harness_explicit_false_cannot_be_overridden_by_provider_allowlist(self):
        """Defense-in-depth: even on a weather prompt, explicit ModelInput(no_think=False) keeps DeepSeek thinking enabled."""
        import tempfile
        os.environ['CJ_LIO_NO_THINK'] = '1'
        with tempfile.TemporaryDirectory() as tmp:
            qwen, deepseek = _make_deepseek_pair(tmp)
            sent = []

            call_no = [0]

            def handle(request):
                call_no[0] += 1
                sent.append(json.loads(request.content.decode('utf-8')))
                return httpx.Response(200, stream=httpx.ByteStream(_sse_answer('明天北京晴。', rid=f'ds-h{call_no[0]}')))

            deepseek.transport = httpx.MockTransport(handle)
            # Explicit no_think=False (harness rejected) -> stays low, NEVER disabled.
            list(qwen.invoke(
                [{'role': 'user', 'content': '北京明天天气怎么样？'}],
                'Answer concisely.',
                'attempt-false-001',
                tools=NATIONAL_TOOLS,
                receipt={},
                guard=lambda: True,
                native_turn_profile=M4_NATIVE_TURN_BUFFERED,
                native_reply={},
                no_think=False,
            ))
            self.assertEqual(sent[0]['thinking'], {'type': 'enabled'})
            self.assertEqual(sent[0]['reasoning_effort'], 'low')
            self.assertEqual(sent[0]['max_tokens'], 1536 + DEEPSEEK_REASONING_TOKENS)

            # Explicit no_think=True (harness admitted) -> disabled on DeepSeek wire!
            list(qwen.invoke(
                [{'role': 'user', 'content': '北京明天天气怎么样？'}],
                'Answer concisely.',
                'attempt-true-001',
                tools=NATIONAL_TOOLS,
                receipt={},
                guard=lambda: True,
                native_turn_profile=M4_NATIVE_TURN_BUFFERED,
                native_reply={},
                no_think=True,
            ))
            self.assertEqual(sent[1]['thinking'], {'type': 'disabled'})
            self.assertNotIn('reasoning_effort', sent[1])
            self.assertEqual(sent[1]['max_tokens'], 1536)

    def test_model_input_no_think_does_not_alter_cleanup_envelope_schema(self):
        """ADR-0003 / cleanup invariance: RealTools._model_input() omits no_think from canonical cleanup envelope."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            qwen, _ = _make_deepseek_pair(tmp)
            services = SimpleNamespace(model=qwen)
            tools_adapter = RealTools.__new__(RealTools)
            tools_adapter.services = services
            tools_adapter.national_tools = NATIONAL_TOOLS
            tools_adapter.runtime_fragments = None
            tools_adapter.runtime_text_slots = None
            tools_adapter.runtime_profile = None
            argument = ModelInput(
                [{'role': 'user', 'content': '北京明天天气怎么样？'}],
                'Answer concisely.',
                qwen,
                native_reply={},
                turn_profile=M4_NATIVE_TURN_BUFFERED,
                lio_answer=True,
                national=True,
                no_think=True,
                thinking_out={},
            )
            encoded = tools_adapter._model_input(argument).original_bytes
            self.assertNotIn(b'no_think', encoded)
            self.assertNotIn(b'thinking_out', encoded)
            # Real cj_cleanup.memory_inputs must accept the canonical envelope cleanly.
            self.assertEqual(memory_inputs.consumes_sources(encoded, '北京明天天气怎么样？', ()), False)


if __name__ == '__main__':
    unittest.main()
