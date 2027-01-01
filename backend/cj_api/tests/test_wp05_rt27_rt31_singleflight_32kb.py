"""WP-05 regression tests for RT-27 (domain KB single-flight lock) and RT-31 (same-source 32KB wire budget)."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
import tempfile
import threading
import time
import unittest
from unittest import mock

from cj_agent.provider import (
    DASHSCOPE_SINGAPORE_BASE,
    DASHSCOPE_SUPPLIERS,
    DashScopeConfig,
    M4_NATIVE_TURN_BUFFERED,
    MeteredDashScopeProvider,
    ProviderFailed,
    _M4_REQUEST_SENT,
    build_m4_request_body,
    canonical_m4_body_bytes,
)
from cj_api import domain_knowledge as dk
from cj_api import external_guard
from cj_api.lio_harness import history as h
from cj_api.lio_harness.tools import F3_TOOLS, KB_TOOLS, OPTIONAL_TOOLS, TRANSIT_TOOLS
from cj_api.local_app import ISSUER, scope_for
from cj_api.real_services import ModelInput, RealServices, RealTools
from cj_trip.journey_tool import EDIT_TRIP_TOOL
from cj_usage.authorization_budget import AuthorizationBudget, canonical

SUBJECT = 'm4-synthetic-demo-abcdef123456'
SCOPE = scope_for(ISSUER, SUBJECT)


class RT27SingleFlightDomainKBTests(unittest.TestCase):
    def setUp(self):
        dk.clear_domain_kb_cache()

    def tearDown(self):
        dk.clear_domain_kb_cache()

    def _run_concurrent_cold_start(self, num_threads: int) -> None:
        dk.clear_domain_kb_cache()
        build_calls = []
        build_lock = threading.Lock()
        barrier = threading.Barrier(num_threads)
        sentinel = SimpleNamespace(
            root=dk.DEFAULT_DOMAINS_ROOT,
            corpus_sha256='a' * 64,
            entries=(),
            domains=(),
            entries_by_id={},
        )

        def fake_build(resolved_root: str, verify_index: bool):
            with build_lock:
                build_calls.append((resolved_root, verify_index))
            # Sleep briefly so every racing thread enters the single-flight wait path.
            time.sleep(0.08)
            return sentinel

        with mock.patch.object(dk, '_build_domain_kb', side_effect=fake_build):
            def worker():
                barrier.wait(timeout=5.0)
                return dk.load_domain_kb()

            with ThreadPoolExecutor(max_workers=num_threads) as pool:
                results = list(pool.map(lambda _: worker(), range(num_threads)))

        self.assertEqual(len(build_calls), 1, f'Expected exactly 1 build across {num_threads} cold threads')
        self.assertTrue(all(r is sentinel for r in results))

    def test_rt27_4_threads_concurrent_cold_start_builds_once(self):
        self._run_concurrent_cold_start(4)

    def test_rt27_8_threads_concurrent_cold_start_builds_once(self):
        self._run_concurrent_cold_start(8)

    def test_rt27_failed_build_wakes_all_waiters_and_is_not_cached(self):
        dk.clear_domain_kb_cache()
        attempts = [0]
        barrier = threading.Barrier(4)
        sentinel = SimpleNamespace(root=dk.DEFAULT_DOMAINS_ROOT, corpus_sha256='b' * 64, entries=(), domains=())

        def flaky_build(resolved_root: str, verify_index: bool):
            attempts[0] += 1
            if attempts[0] == 1:
                time.sleep(0.05)
                raise dk.DomainKnowledgeError('transient_io_failure')
            return sentinel

        with mock.patch.object(dk, '_build_domain_kb', side_effect=flaky_build):
            def worker():
                barrier.wait(timeout=5.0)
                try:
                    return ('ok', dk.load_domain_kb())
                except dk.DomainKnowledgeError as exc:
                    return ('err', str(exc))

            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes = list(pool.map(lambda _: worker(), range(4)))

            self.assertEqual(attempts[0], 1)
            self.assertTrue(all(kind == 'err' and 'transient_io_failure' in msg for kind, msg in outcomes))

            # Subsequent call must retry and succeed (failure was NOT cached).
            recovered = dk.load_domain_kb()
            self.assertIs(recovered, sentinel)
            self.assertEqual(attempts[0], 2)

    def test_rt27_real_corpus_warmup_builds_full_index_and_returns_metrics(self):
        dk.clear_domain_kb_cache()
        info = dk.warmup_domain_kb()
        self.assertGreaterEqual(info['entries'], 4698)
        self.assertEqual(info['domains'], 16)
        self.assertEqual(len(info['corpus_sha16']), 16)
        self.assertGreaterEqual(info['elapsed_ms'], 0)
        # Warm hit returns the exact same cached KB instance.
        kb1 = dk.load_domain_kb()
        kb2 = dk.load_domain_kb()
        self.assertIs(kb1, kb2)


class RT31SameSource32KBWireBudgetTests(unittest.TestCase):
    def setUp(self):
        external_guard.reset_for_tests()
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()
        external_guard.reset_for_tests()

    def _make_sg_tools(self, response_id: str = 'chatcmpl-rt31-test'):
        budget = AuthorizationBudget(
            self._tmp.name,
            clock=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc),
        )
        captured_wire: list[bytes] = []

        sse_payload = (
            'data: ' + json.dumps({
                'id': response_id,
                'object': 'chat.completion.chunk',
                'model': 'qwen4-35b-a3b',
                'choices': [{'index': 0, 'delta': {'content': '好的，已为您规划行程。'}, 'finish_reason': None}],
            }, ensure_ascii=False) + '\n\n'
            + 'data: ' + json.dumps({
                'id': response_id,
                'object': 'chat.completion.chunk',
                'model': 'qwen4-35b-a3b',
                'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 1200, 'completion_tokens': 20, 'total_tokens': 1220},
            }, ensure_ascii=False) + '\n\n'
            + 'data: [DONE]\n\n'
        ).encode('utf-8')

        provider = MeteredDashScopeProvider(
            DashScopeConfig(DASHSCOPE_SINGAPORE_BASE, 'qwen4-35b-a3b', 'local-test-key-0123456789'),
            budget,
        )

        @contextmanager
        def fake_chunks(raw, guard, observation, guarded_connect=False, config=None):
            captured_wire.append(raw)
            self.assertTrue(guard())
            yield iter((_M4_REQUEST_SENT, sse_payload))

        provider._chunks = fake_chunks
        services = RealServices(
            provider,
            'local-amap-key-0123456789',
            frozenset({SUBJECT}),
            demo_subjects=frozenset({SUBJECT}),
            national_subjects=frozenset({SUBJECT}),
        )
        tools_cfg = RealTools(services, buffered_streaming_subjects=frozenset({SUBJECT}))
        return tools_cfg, provider, captured_wire

    def _op(self, attempt_id: str = 'attempt-rt31-1'):
        return SimpleNamespace(
            binding=SimpleNamespace(scope=SCOPE, run_id='run-rt31', message_id='msg-rt31'),
            command=SimpleNamespace(attempt_id=attempt_id, output_limit=4096),
            operation_key='model.tool_turn.0',
            registration_id='model.tool_turn',
        )

    def _long_cjk_conversation(self, turns: int, *, include_hist_tool_pair: bool = True):
        traveler_file = {
            'role': 'user',
            'content': '[Traveler file — App]\n- allergy: 花生严重过敏 (safety, applies to every suggestion)',
        }
        msgs = [traveler_file]
        for idx in range(turns):
            msgs.append({
                'role': 'user',
                'content': f'第{idx + 1}轮问题：请详细推荐北京和上海的亲子博物馆、地铁换乘、餐厅与避坑指南。' + ('故宫国博颐和园天坛长城' * 35),
            })
            if include_hist_tool_pair and idx == turns - 3:
                tc_id = f'call_hist_{idx}'
                msgs.append({
                    'role': 'assistant',
                    'content': None,
                    'tool_calls': [{
                        'id': tc_id,
                        'type': 'function',
                        'function': {'name': 'search_domain_kb', 'arguments': '{"query":"故宫预约"}'},
                    }],
                })
                msgs.append({
                    'role': 'tool',
                    'tool_call_id': tc_id,
                    'content': json.dumps({'ok': True, 'summary': '故宫提前七天晚八点放票' * 40}, ensure_ascii=False),
                })
            msgs.append({
                'role': 'assistant',
                'content': f'第{idx + 1}轮建议：以下是为您整理的详细交通和预约攻略。' + ('建议提前通过官方小程序实名预约并避开周一闭馆日。' * 35),
            })
        current_q = {'role': 'user', 'content': 'CURRENT_ZH_QUESTION: 明天上午带孩子去国家博物馆怎么预约和坐地铁最方便？'}
        this_turn = {'role': 'user', 'content': '[This turn — Today in China: 2027-01-15]\nCity: Beijing\nAnswer now:'}
        msgs.extend([current_q, this_turn])
        return msgs, traveler_file, current_q, this_turn

    def test_rt31_canonical_m4_body_bytes_exact_parity_with_provider_invoke(self):
        tools_cfg, provider, captured_wire = self._make_sg_tools()
        all_extra = (*OPTIONAL_TOOLS, *F3_TOOLS, *TRANSIT_TOOLS, *KB_TOOLS)
        msgs = [
            {'role': 'user', 'content': '你好，请问故宫几点开门？'},
            {'role': 'user', 'content': '[This turn — Today in China: 2027-01-15]\nAnswer now:'},
        ]
        arg = ModelInput(
            messages=msgs,
            system='You are Lio, a helpful China travel assistant.',
            provider=provider,
            native_reply={},
            national=True,
            confirmed_destination=True,
            lio_answer=True,
            lio_locale='zh',
            turn_profile=M4_NATIVE_TURN_BUFFERED,
            harness_place_labels=True,
            harness_extra_tools=all_extra,
            harness_trip_edit=True,
        )
        inv = tools_cfg._model_input(arg)
        payload = json.loads(inv.original_bytes)
        expected_bytes = canonical_m4_body_bytes(
            payload['messages'],
            payload['system'],
            supplier=DASHSCOPE_SUPPLIERS[('ap-southeast-1', 'qwen4-35b-a3b')],
            max_output_tokens=provider.config.max_output_tokens,
            tools=payload['native_tools'],
            native_turn_profile=M4_NATIVE_TURN_BUFFERED,
            final_answer=False,
            lio_answer=True,
            lio_locale='zh',
        )
        invoke = inv.bind_operation(self._op('attempt-parity'), lambda: True)
        output = ''.join(part for part in invoke() if isinstance(part, str))
        self.assertIn('好的', output)
        self.assertEqual(len(captured_wire), 1)
        self.assertEqual(len(captured_wire[0]), expected_bytes)

    def test_rt31_9_and_12_turn_long_chinese_with_6_plus_3_and_all_tools_always_le_32768(self):
        tool_suites = (
            ('6_plus_3_kb', tuple(KB_TOOLS), False),
            ('all_tools_plus_edit_trip', (*OPTIONAL_TOOLS, *F3_TOOLS, *TRANSIT_TOOLS, *KB_TOOLS), True),
        )
        for turns in (9, 12):
            for suite_name, extra_tools, trip_edit in tool_suites:
                with self.subTest(turns=turns, suite=suite_name):
                    tools_cfg, provider, captured_wire = self._make_sg_tools(
                        response_id=f'chatcmpl-rt31-{turns}-{suite_name}',
                    )
                    msgs, traveler_file, current_q, this_turn = self._long_cjk_conversation(turns)
                    arg = ModelInput(
                        messages=msgs,
                        system='你是 Lio，请用简洁准确的中文回答中国旅行问题。' + ('规则说明。' * 40),
                        provider=provider,
                        native_reply={},
                        national=True,
                        confirmed_destination=True,
                        lio_answer=True,
                        lio_locale='zh',
                        turn_profile=M4_NATIVE_TURN_BUFFERED,
                        harness_place_labels=True,
                        harness_extra_tools=extra_tools,
                        harness_trip_edit=trip_edit,
                    )
                    # Must NOT raise ProviderFailed even with 9/12 long Chinese turns + full tool definitions!
                    inv = tools_cfg._model_input(arg)
                    payload = json.loads(inv.original_bytes)
                    kept_msgs = payload['messages']
                    self.assertIn(traveler_file, kept_msgs)
                    self.assertIn(current_q, kept_msgs)
                    self.assertIn(this_turn, kept_msgs)

                    # Verify zero orphaned tool_call / tool_result pairs and zero leading orphan assistant reply.
                    non_protected_start = [m for m in kept_msgs if m is not traveler_file]
                    self.assertEqual(non_protected_start[0]['role'], 'user')
                    pending_call_ids: set[str] = set()
                    for m in kept_msgs:
                        if m['role'] == 'assistant' and m.get('tool_calls'):
                            pending_call_ids.update(tc['id'] for tc in m['tool_calls'])
                        elif m['role'] == 'tool':
                            self.assertIn(m['tool_call_id'], pending_call_ids)
                            pending_call_ids.remove(m['tool_call_id'])
                    self.assertEqual(pending_call_ids, set())

                    # Execute all the way through provider._invoke() and verify exact wire bytes <= 32,768 B.
                    invoke = inv.bind_operation(self._op(f'attempt-{turns}-{suite_name}'), lambda: True)
                    chunks = [part for part in invoke() if isinstance(part, str)]
                    self.assertTrue(chunks)
                    self.assertEqual(len(captured_wire), 1)
                    self.assertLessEqual(len(captured_wire[0]), 32768)

    def test_rt31_fails_closed_when_protected_context_plus_all_tools_exceeds_32768(self):
        tools_cfg, provider, _ = self._make_sg_tools()
        all_extra = (*OPTIONAL_TOOLS, *F3_TOOLS, *TRANSIT_TOOLS, *KB_TOOLS)
        # All tools alone take ~14.4 KB; a 22 KB protected traveler block cannot fit in 32,768 B.
        msgs = [
            {'role': 'user', 'content': '[Traveler file — App]\n' + ('过敏安全约束' * 1250)},
            {'role': 'user', 'content': '现在去哪里吃饭？'},
            {'role': 'user', 'content': '[This turn — Today in China: 2027-01-15]\nAnswer now:'},
        ]
        arg = ModelInput(
            messages=msgs,
            system='Be helpful.',
            provider=provider,
            native_reply={},
            national=True,
            confirmed_destination=True,
            lio_answer=True,
            lio_locale='zh',
            turn_profile=M4_NATIVE_TURN_BUFFERED,
            harness_place_labels=True,
            harness_extra_tools=all_extra,
            harness_trip_edit=True,
        )
        with self.assertRaisesRegex(ProviderFailed, 'bounded M4 model input required'):
            tools_cfg._model_input(arg)

    def test_rt31_history_layout_cuts_cjk_stretch_by_utf8_bytes(self):
        t0 = datetime(2027, 1, 10, 2, 0, tzinfo=timezone.utc)
        # 10 Chinese turns of 1,000 chars each = 10,000 chars (< 24,000 chars) but 30,000 UTF-8 bytes (> 24,000 B).
        turns = [
            h.Turn(
                'c1', 'g1', i, f'm{i}', f'r{i}', 'f' * 64,
                t0 + timedelta(minutes=i * 5),
                '故宫预约攻略' * 80,  # 480 chars = 1,440 B
                'completed',
                '建议提前七天官方预约' * 60,  # 600 chars = 1,800 B -> ~3,240 B/turn
            )
            for i in range(10)
        ]
        laid = h.layout(turns[:-1], turns[-1])
        self.assertTrue(laid.forced)
        self.assertTrue(len(laid.earlier) > 0)
        stretch_utf8 = sum(h._size_utf8(t) for t in laid.stretch) + h._size_utf8(laid.current)
        self.assertLessEqual(stretch_utf8, h.STRETCH_MAX_UTF8_BYTES)


if __name__ == '__main__':
    unittest.main()
