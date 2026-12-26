"""#2505: Safe first-paragraph incremental streaming for `plan` discussion replies & honest draft progress (CJ_LIO_PLAN_STREAM)."""
from dataclasses import replace
from datetime import date, datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from types import SimpleNamespace
import unittest

import httpx

from cj_agent.provider import (
    CompleteUnsettledAnswer,
    DashScopeConfig,
    M4_BASE,
    M4_MODEL,
    MeteredDashScopeProvider,
    ProviderFailed,
    ProviderUnknown,
)
from cj_api.lio_plan_stream import (
    SWITCH,
    IncrementalJsonAnswerExtractor,
    PlanFirstParaStreamer,
    can_stream_early,
    plan_stream_enabled,
)
from cj_api.local_lio_planning import (
    InvalidDiscussionAnswer,
    LioPlanSave,
    PlanningTurn,
    StreamedDiscussionAborted,
    discuss,
    read_itinerary_preview,
)
from cj_api.local_lio_calendar import LioCalendar
from cj_message.lio_context import LioToolProgress
from cj_run.core import Binding, State
from cj_usage.authorization_budget import AuthorizationBudget


DAYS = [
    dict(day_index=1, activities=[
        dict(place_name='成都大熊猫繁育研究基地', verb='visit', period='morning'),
        dict(place_name='宽窄巷子', verb='walk', period='afternoon'),
    ]),
    dict(day_index=2, activities=[
        dict(place_name='武侯祠', verb='visit', period='morning'),
        dict(place_name='杜甫草堂', verb='visit', period='afternoon'),
    ]),
]
RICH_ZH = (
    '**第1天：参观成都大熊猫繁育研究基地，漫步宽窄巷子**\n'
    '- 上午 7:30：成都大熊猫繁育研究基地，地铁 3 号线到熊猫大道站；门票约 55 元，用护照在官方渠道预约。\n'
    '- 下午：宽窄巷子喝盖碗茶，打车约 20 分钟。\n'
    '- 晚上：玉林路吃火锅，人均约 100–150 元。\n\n'
    '**第2天：参观武侯祠和杜甫草堂**\n'
    '- 上午：武侯祠，旁边就是锦里。\n'
    '- 下午：杜甫草堂，打车约 15 分钟。\n\n'
    '想把第2天换成更轻松的安排吗？'
)
RICH_EN = (
    '**Day 1: Visit the Panda Base and walk Kuanzhai Alley**\n'
    '- Morning: Chengdu Research Base of Giant Panda Breeding (**成都大熊猫繁育研究基地**), Metro Line 3.\n'
    '- Afternoon: Kuanzhai Alley (**宽窄巷子**) for tea.\n\n'
    '**Day 2: Visit Wuhou Shrine and Du Fu Thatched Cottage**\n'
    '- Morning: Wuhou Shrine (**武侯祠**).\n'
    '- Afternoon: Du Fu Thatched Cottage (**杜甫草堂**), about 15 minutes by taxi.'
)


def _binding(run_id='run-plan-stream-1'):
    return Binding('scope-1', 'conv-1', 'gen-1', 'msg-1', run_id, 1)


def _sse_line(payload):
    return ('data: ' + json.dumps(payload, ensure_ascii=False) + '\n\n').encode('utf-8')


class _IterableStream(httpx.SyncByteStream):
    def __init__(self, iterator_fn):
        self._iterator_fn = iterator_fn

    def __iter__(self):
        yield from self._iterator_fn()


def _dashscope_provider(tmp_dir, *, api_key='sk-test-plan-secret-key-987654321'):
    auth = AuthorizationBudget(Path(tmp_dir), clock=lambda: datetime(2026, 11, 4, tzinfo=timezone.utc))
    return MeteredDashScopeProvider(
        DashScopeConfig(M4_BASE, M4_MODEL, api_key, max_output_tokens=1536),
        auth,
    )


class TimedWorker:
    """Minimal worker that records exact timestamps for each RUN event."""
    memory_run = None
    message_context = None
    provider = None

    def __init__(self, stream_factory):
        self._stream_factory = stream_factory
        self.events = []

    def _registered_stream(self, binding, key, registration, argument, **kwargs):
        return self._stream_factory(binding, key, registration, argument, **kwargs)

    def _event(self, binding, state, kind, value=''):
        self.events.append((time.perf_counter(), kind, value))
        if kind == 'text_delta':
            return replace(state, text=state.text + value)
        if kind == 'effect_committed':
            return replace(state, effects=(*state.effects, value))
        return replace(state, status=kind)


class PlanStreamSwitchAndRegistration(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop(SWITCH, None)

    def tearDown(self):
        os.environ.pop(SWITCH, None)
        if self._saved is not None:
            os.environ[SWITCH] = self._saved

    def test_switch_defaults_off_and_invalid_values_fail_closed(self):
        self.assertFalse(plan_stream_enabled())
        os.environ[SWITCH] = '0'
        self.assertFalse(plan_stream_enabled())
        os.environ[SWITCH] = '1'
        self.assertTrue(plan_stream_enabled())
        for bad in ('yes', 'true', ' 1', ''):
            os.environ[SWITCH] = bad
            with self.assertLogs('cj_usage.audit', level='WARNING') as logs:
                self.assertFalse(plan_stream_enabled())
            self.assertEqual([line.split(':', 2)[2] for line in logs.output], [f'LIO_SWITCH_INVALID name={SWITCH}'])


class IncrementalExtractorTests(unittest.TestCase):
    def test_arbitrary_one_char_splits_escapes_and_surrogate_pairs(self):
        payload = {
            'answer': 'Day 1: "Forbidden City" \\ path\n\nLantern \U0001f3ee & tea\tOK',
            'days': [{'day_index': 1, 'activities': [{'place_name': '故宫', 'verb': 'visit', 'period': 'morning'}]}],
            'follow_up': None,
        }
        # ensure_ascii=True produces UTF-16 surrogate pair \ud83c\udfee for the lantern emoji.
        raw = json.dumps(payload, ensure_ascii=True)
        self.assertIn('\\ud83c\\udfee', raw)
        ext = IncrementalJsonAnswerExtractor()
        decoded = ''.join(ext.feed(ch) for ch in raw)
        self.assertFalse(ext.aborted)
        self.assertTrue(ext.answer_started and ext.answer_closed and ext.root_closed)
        self.assertEqual(decoded, payload['answer'])

    def test_reversed_key_order_days_before_answer(self):
        raw = json.dumps({'days': DAYS, 'follow_up': 'ok?', 'answer': 'Hello\n\nWorld'}, ensure_ascii=False)
        ext = IncrementalJsonAnswerExtractor()
        parts = [ext.feed(raw[i:i + 7]) for i in range(0, len(raw), 7)]
        self.assertFalse(ext.aborted)
        self.assertTrue(ext.answer_closed and ext.root_closed)
        self.assertEqual(''.join(parts), 'Hello\n\nWorld')

    def test_duplicate_answer_and_malformed_json_fail_closed(self):
        for bad in (
            '{"answer":"first","answer":"second"}',
            '{"answer":123}',
            '{"answer":"bad\\xescape"}',
            '{"answer":"unpaired\\ud83c"}',
            '["not-an-object"]',
            '{"answer":"ok"} trailing',
        ):
            with self.subTest(bad=bad):
                ext = IncrementalJsonAnswerExtractor()
                ext.feed(bad)
                self.assertTrue(ext.aborted)


class StreamerUnitTests(unittest.TestCase):
    def test_single_chunk_buffered_skips_early_emit(self):
        raw = json.dumps({'answer': RICH_ZH, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        streamer = PlanFirstParaStreamer('zh', prefix='成都 · 未保存建议\n')
        self.assertIsNone(streamer.feed(raw))
        self.assertEqual(streamer.chunks_emitted, 0)
        self.assertEqual(streamer.emitted, '')

    def test_unsafe_segments_abort_early_emission(self):
        bad_paragraphs = [
            '第1天上午参观故宫博物院和景山公园，顺便查看 run_id 确认详情。\n\n第2天去颐和园。',
            '第1天上午参观故宫博物院和景山公园。点击保存按钮即可保存这次行程。\n\n第2天去颐和园。',
            # #2505 R1 P0-2: standalone single-sentence save-button and just-saved paragraphs must also be blocked!
            '第1天行程你可以直接点击保存按钮即可把这次行程保存到你的行程里。\n\n第2天去颐和园。',
            '我已经把不吃辣的习惯保存到你的偏好里了，第1天推荐去故宫。\n\n第2天去颐和园。',
            '第1天上午参观故宫博物院和景山公园，完整路线详见行程卡。\n\n第2天去颐和园。',
            '第1天上午参观「故宫博物院和景山公园未闭合引号测试段落。\n\n第2天去颐和园。',
        ]
        for text in bad_paragraphs:
            with self.subTest(text=text[:24]):
                raw = json.dumps({'answer': text, 'days': DAYS}, ensure_ascii=False)
                # Split right after first paragraph so root is not yet closed.
                cut = raw.index('\\n\\n') + 4
                streamer = PlanFirstParaStreamer('zh')
                delta = streamer.feed(raw[:cut])
                self.assertIsNone(delta)
                self.assertTrue(streamer.aborted)
                self.assertEqual(streamer.abort_reason, 'unsafe_segment')

    def test_trailing_separator_withheld_so_late_stripped_sentence_does_not_drift(self):
        """#2505 R1 P0-2: never emit dangling \\n\\n before next safe segment so display_answer().strip() stays aligned."""
        answer = (
            '**第1天：参观成都大熊猫繁育研究基地，漫步宽窄巷子**\n'
            '- 上午：成都大熊猫繁育研究基地；下午：宽窄巷子喝盖碗茶。\n\n'
            '点击保存按钮即可把这次行程保存到你的行程里。'
        )
        raw = json.dumps({'answer': answer, 'days': None}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4
        streamer = PlanFirstParaStreamer('zh', prefix='成都 · 未保存建议\n')
        first_delta = streamer.feed(raw[:cut])
        self.assertIsNotNone(first_delta)
        self.assertFalse(first_delta.endswith('\n'))
        # Second paragraph hits save-button regex -> suppressed early, then reconciled cleanly with zero drift!
        self.assertIsNone(streamer.feed(raw[cut:]))
        self.assertTrue(streamer.aborted)
        present = lambda t: '成都 · 未保存建议\n' + t
        reconciled = streamer.reconcile(present(answer), reply=answer, preview=None, present=present, run_id='r-strip')
        self.assertIsNotNone(reconciled)
        tail, keep_preview, final_text = reconciled
        self.assertEqual(tail, '')
        self.assertFalse(keep_preview)
        self.assertEqual(streamer.emitted + tail, final_text)
        self.assertNotIn('保存按钮', final_text)

    def test_segment_validator_hook_blocks_cross_city_day1_before_immutable_emit(self):
        """#2505 R1 P0-4: segment_validator (e.g. PR #3682 detect_cross_city_conflict) gates every early emit."""
        contaminated = (
            '**第1天：游览外滩和东方明珠**\n'
            '- 上午：去上海外滩看江景，下午逛南京路。\n\n'
            '**第2天：参观武侯祠**\n- 上午：武侯祠。'
        )
        raw = json.dumps({'answer': contaminated, 'days': DAYS}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4
        seen = []

        def no_shanghai_in_chengdu(segment, accumulated):
            seen.append((segment, accumulated))
            return '外滩' not in accumulated and '上海' not in accumulated

        streamer = PlanFirstParaStreamer('zh', prefix='成都 · 未保存建议\n', segment_validator=no_shanghai_in_chengdu)
        self.assertIsNone(streamer.feed(raw[:cut]))
        self.assertTrue(streamer.aborted)
        self.assertEqual(streamer.abort_reason, 'segment_validator_rejected')
        self.assertEqual(streamer.chunks_emitted, 0)
        self.assertEqual(streamer.emitted, '')
        self.assertEqual(len(seen), 1)

        # Raising inside segment_validator also fails closed.
        def broken_validator(_seg, _acc):
            raise RuntimeError('boom')

        streamer2 = PlanFirstParaStreamer('zh', segment_validator=broken_validator)
        self.assertIsNone(streamer2.feed(raw[:cut]))
        self.assertTrue(streamer2.aborted)
        self.assertEqual(streamer2.abort_reason, 'segment_validator_rejected')

    def test_long_single_newline_flushes_before_paragraph_break(self):
        long_line = (
            '第1天上午去成都大熊猫繁育研究基地看大熊猫，建议早上七点半前入园，地铁三号线到熊猫大道站换乘景区摆渡车，'
            '提前准备护照原件在官方小程序预约入园时段，中午在景区附近吃地道川菜并稍作休息避开午后客流高峰。\n'
            '第1天下午去宽窄巷子喝盖碗茶，逛老茶馆听评书，感受成都慢生活，傍晚步行去奎星楼街品尝特色小吃，晚上去玉林路吃正宗成都牛油火锅并散步消食。'
        )
        raw = json.dumps({'answer': long_line, 'days': DAYS}, ensure_ascii=False)
        cut = raw.index('消食')
        streamer = PlanFirstParaStreamer('zh')
        delta = streamer.feed(raw[:cut])
        self.assertIsNotNone(delta)
        self.assertFalse(delta.endswith('\n'))
        self.assertEqual(streamer.chunks_emitted, 1)


class PlanStreamEndToEndTimingTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop(SWITCH, None)

    def tearDown(self):
        os.environ.pop(SWITCH, None)
        if self._saved is not None:
            os.environ[SWITCH] = self._saved

    def _run_staged_sse_discuss(self, *, switch_value, locale, answer_text, days_payload, delay_seconds=0.14):
        """Drive real MeteredDashScopeProvider (discussion_stream=True when enabled) -> discuss() with a staged SSE gap."""
        os.environ[SWITCH] = switch_value
        packet_json = json.dumps({'answer': answer_text, 'days': days_payload, 'follow_up': None}, ensure_ascii=False)
        # Split JSON into: (1) Day 1 + '\n\n' + padding (crosses api_key holdback), then sleep, then (2) Day 2 + days.
        split_at = packet_json.index('\\n\\n') + 4 + 48
        first_part = packet_json[:split_at]
        second_part = packet_json[split_at:]

        with tempfile.TemporaryDirectory() as tmp:
            provider = _dashscope_provider(tmp)

            def staged_chunks():
                yield _sse_line({
                    'id': 'qwen-plan-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': first_part}, 'finish_reason': None}],
                })
                time.sleep(delay_seconds)
                yield _sse_line({
                    'id': 'qwen-plan-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {'content': second_part}, 'finish_reason': None}],
                })
                yield _sse_line({
                    'id': 'qwen-plan-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
                    'usage': {'prompt_tokens': 200, 'completion_tokens': 300, 'total_tokens': 500},
                })
                yield b'data: [DONE]\n\n'

            provider.transport = httpx.MockTransport(lambda _req: httpx.Response(200, stream=_IterableStream(staged_chunks)))

            def stream_factory(binding, key, registration, argument, **kwargs):
                messages, system = argument[0], argument[1]
                return provider.invoke(
                    messages,
                    system,
                    'attempt-plan-stream-' + switch_value + '-' + locale,
                    receipt={},
                    guard=lambda: True,
                    release_after_send=True,
                    discussion_reply=True,
                    discussion_stream=(switch_value == '1'),
                )

            worker = TimedWorker(stream_factory)
            binding = _binding('run-' + switch_value + '-' + locale)
            started = time.perf_counter()
            with self.assertLogs('cj_usage.audit', level='INFO') if switch_value == '1' else _null_logs() as logs:
                state = discuss(
                    worker,
                    binding,
                    State(binding, status='running'),
                    locale,
                    (PlanningTurn('成都两天' if locale == 'zh' else 'Two days in Chengdu', date(2026, 12, 26)),),
                    (),
                    day_count=2,
                    destination='成都' if locale == 'zh' else 'Chengdu',
                )
            text_events = [(t - started, v) for t, k, v in worker.events if k == 'text_delta']
            terminal_t = [t - started for t, k, _ in worker.events if k == 'completed'][0]
            first_text_ms = text_events[0][0] * 1000.0
            terminal_ms = terminal_t * 1000.0
            log_lines = [line.split(':', 2)[2] for line in logs.output] if logs is not None else []
            return state, text_events, first_text_ms, terminal_ms, log_lines

    def test_timing_proof_first_text_ms_far_before_terminal_ms_and_byte_identical_output(self):
        for locale, rich in (('zh', RICH_ZH), ('en', RICH_EN)):
            with self.subTest(locale=locale):
                state_off, deltas_off, first_off, term_off, _ = self._run_staged_sse_discuss(
                    switch_value='0', locale=locale, answer_text=rich, days_payload=DAYS, delay_seconds=0.14,
                )
                state_on, deltas_on, first_on, term_on, log_lines = self._run_staged_sse_discuss(
                    switch_value='1', locale=locale, answer_text=rich, days_payload=DAYS, delay_seconds=0.14,
                )
                # Buffered baseline: single text_delta right before terminal (~0 ms gap).
                self.assertEqual(len(deltas_off), 1)
                self.assertLess(term_off - first_off, 40.0)
                # Streamed mode: Day 1 emits immediately before the 140 ms gap (first_text_ms << terminal_ms).
                self.assertGreaterEqual(len(deltas_on), 2)
                self.assertLess(first_on, 80.0)
                self.assertGreater(term_on - first_on, 100.0)
                # Final persisted text and itinerary preview are 100% byte-identical!
                self.assertEqual(state_on.text, state_off.text)
                self.assertEqual(
                    read_itinerary_preview(state_on, locale),
                    read_itinerary_preview(state_off, locale),
                )
                self.assertIsNotNone(read_itinerary_preview(state_on, locale))
                # Content-free LIO_PLAN_STREAM line uses strictly sanitized key=value tokens (no user content).
                stream_logs = [line for line in log_lines if line.startswith('LIO_PLAN_STREAM ')]
                self.assertEqual(len(stream_logs), 1)
                self.assertRegex(
                    stream_logs[0],
                    r'^LIO_PLAN_STREAM run_id=[A-Za-z0-9_-]+ streamed=yes chunks=[1-9]\d* '
                    r'first_para_ms=\d+ first_para_chars=[1-9]\d* total_chars=[1-9]\d* reason=ok$',
                )
                self.assertNotIn('熊猫', stream_logs[0])

    def test_secret_echo_split_across_sse_chunks_never_leaks_when_discussion_stream_on(self):
        secret = 'sk-secret-plan-echo-1234567890'
        with tempfile.TemporaryDirectory() as tmp:
            provider = _dashscope_provider(tmp, api_key=secret)
            half = len(secret) // 2
            # Split the secret right across two SSE deltas inside the JSON answer.
            chunk1 = '{"answer":"第1天上午去故宫参观，然后去景山公园看全景。\\n\\n第2天密钥前缀' + secret[:half]
            chunk2 = secret[half:] + '结束。","days":[]}'

            def leaking_chunks():
                yield _sse_line({
                    'id': 'qwen-leak-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': chunk1}, 'finish_reason': None}],
                })
                yield _sse_line({
                    'id': 'qwen-leak-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {'content': chunk2}, 'finish_reason': None}],
                })
                yield _sse_line({
                    'id': 'qwen-leak-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
                    'usage': {'prompt_tokens': 50, 'completion_tokens': 50, 'total_tokens': 100},
                })
                yield b'data: [DONE]\n\n'

            provider.transport = httpx.MockTransport(lambda _req: httpx.Response(200, stream=_IterableStream(leaking_chunks)))
            emitted = []
            with self.assertRaises(ProviderUnknown, msg='secret echo must reject'):
                for piece in provider.invoke(
                    [{'role': 'user', 'content': '北京两天'}],
                    'Return JSON.',
                    'attempt-secret-1',
                    receipt={},
                    guard=lambda: True,
                    release_after_send=True,
                    discussion_reply=True,
                    discussion_stream=True,
                ):
                    emitted.append(piece)
            joined = ''.join(emitted)
            # Because keep = len(api_key) - 1, not even the full secret could ever have been yielded.
            self.assertNotIn(secret, joined)
            self.assertNotIn(secret[:half], joined)

    def test_discussion_stream_fails_closed_without_release_after_send(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = _dashscope_provider(tmp)
            with self.assertRaises(ProviderFailed, msg='discussion_stream requires release_after_send'):
                list(provider.invoke(
                    [{'role': 'user', 'content': '成都两天'}],
                    'Return JSON.',
                    'attempt-bad-stream-1',
                    receipt={},
                    guard=lambda: True,
                    release_after_send=False,
                    discussion_reply=True,
                    discussion_stream=True,
                ))

    def test_late_days_mismatch_withholds_preview_without_duplicating_text(self):
        os.environ[SWITCH] = '1'
        mismatched_answer = RICH_ZH.replace('杜甫草堂', '青城山')
        raw = json.dumps({'answer': mismatched_answer, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4

        def chunks(*_a, **_kw):
            yield raw[:cut]
            yield raw[cut:]

        worker = TimedWorker(chunks)
        binding = _binding('run-mismatch-1')
        with self.assertLogs('cj_usage.audit', level='INFO') as logs:
            state = discuss(
                worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('成都两天', date(2026, 12, 26)),), (), day_count=2, destination='成都',
            )
        # No duplicated Day 1 text; preview cleanly withheld.
        self.assertEqual(state.text.count('**第1天'), 1)
        self.assertIn('青城山', state.text)
        self.assertIsNone(read_itinerary_preview(state, 'zh'))
        self.assertTrue(any('reason=streamed_detail_mismatch' in line for line in logs.output))

    def test_late_internal_marker_raises_streamed_aborted_for_both_preview_and_no_preview(self):
        """#2505 R1 P0-1 & P0-2: late run_id (with or without preview) raises StreamedDiscussionAborted (never InvalidDiscussionAnswer) and never leaks."""
        os.environ[SWITCH] = '1'
        leaked_answer = RICH_ZH + '\n\n检查 run_id 确认。'
        for label, packet, day_count in (
            ('with_preview', {'answer': leaked_answer, 'days': DAYS, 'follow_up': None}, 2),
            ('no_preview', {'answer': leaked_answer}, None),
        ):
            with self.subTest(case=label):
                raw = json.dumps(packet, ensure_ascii=False)
                cut = raw.index('\\n\\n') + 4

                def chunks(*_a, **_kw):
                    yield raw[:cut]
                    yield raw[cut:]

                worker = TimedWorker(chunks)
                binding = _binding('run-late-leak-' + label)
                with self.assertRaises(StreamedDiscussionAborted) as raised:
                    discuss(
                        worker, binding, State(binding, status='running'), 'zh',
                        (PlanningTurn('成都两天', date(2026, 12, 26)),), (), day_count=day_count, destination='成都',
                    )
                self.assertIsInstance(raised.exception, ProviderUnknown)
                self.assertNotIsInstance(raised.exception, InvalidDiscussionAnswer)
                emitted_all = ''.join(v for _, k, v in worker.events if k == 'text_delta')
                self.assertTrue(emitted_all)
                self.assertNotIn('run_id', emitted_all)

    def test_national_discuss_does_not_swallow_streamed_aborted_or_cause_conflict_or_double_answer(self):
        """#2505 R1 P0-1: once early text_delta is emitted, NationalLioPlanning._discuss() must NOT swallow into fallback or reuse stale state."""
        from cj_api.local_lio_national import NationalLioPlanning
        os.environ[SWITCH] = '1'
        leaked_answer = RICH_ZH + '\n\n检查 run_id 确认。'
        raw = json.dumps({'answer': leaked_answer, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4

        class ConflictCheckingWorker(TimedWorker):
            def __init__(self, stream_factory):
                super().__init__(stream_factory)
                self.seen_sequences = set()
                self.lio_city_context = 'chengdu'

            def _event(self, binding, state, kind, value=''):
                next_seq = state.sequence + 1
                if next_seq in self.seen_sequences:
                    raise AssertionError('Conflict: event identity reused on stale state!')
                self.seen_sequences.add(next_seq)
                updated = super()._event(binding, state, kind, value)
                return replace(updated, events=(*updated.events, SimpleNamespace(sequence=next_seq)))

        worker = ConflictCheckingWorker(lambda *_a, **_kw: iter((raw[:cut], raw[cut:])))
        binding = _binding('run-p0-1-national')
        initial_state = State(binding, status='running')
        nlp = NationalLioPlanning.__new__(NationalLioPlanning)
        hold_called = []
        nlp._hold_rejected_context = lambda *a, **kw: hold_called.append(True)

        with self.assertRaises(StreamedDiscussionAborted):
            nlp._discuss(
                worker, binding, initial_state, 'zh',
                (PlanningTurn('成都两天', date(2026, 12, 26)),), (),
                day_count=2, destination='成都',
            )
        # Must NOT call _hold_rejected_context on stale state and must NOT return None to trigger answer fallback!
        self.assertEqual(hold_called, [])
        self.assertEqual(len(worker.seen_sequences), 1)

    def test_complete_unsettled_answer_keeps_aligned_prefix_and_aborts_unsafe_raw_passthrough(self):
        """#2505 R1 P0-2: CompleteUnsettledAnswer passes aligned clean text, but aborts unsafe/unaligned raw text."""
        os.environ[SWITCH] = '1'
        answer_with_query = RICH_ZH.replace('官方渠道预约', '官方渠道查询预约')
        raw = json.dumps({'answer': answer_with_query, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4

        def unsettled_chunks(*_a, **_kw):
            yield raw[:cut]
            raise CompleteUnsettledAnswer(answer_with_query)

        worker = TimedWorker(unsettled_chunks)
        binding = _binding('run-unsettled-1')
        with self.assertRaises(CompleteUnsettledAnswer) as raised:
            discuss(
                worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('成都两天', date(2026, 12, 26)),), (), day_count=2, destination='成都',
            )
        emitted = ''.join(v for _, k, v in worker.events if k == 'text_delta')
        self.assertTrue(emitted)
        self.assertTrue(raised.exception.complete_answer.startswith(emitted))

        # Unsafe complete_answer (contains run_id) after early emit MUST raise StreamedDiscussionAborted, NOT CompleteUnsettledAnswer!
        unsafe_unsettled = RICH_ZH + '\n\n检查 run_id 确认。'

        def unsafe_unsettled_chunks(*_a, **_kw):
            yield raw[:cut]
            raise CompleteUnsettledAnswer(unsafe_unsettled)

        worker2 = TimedWorker(unsafe_unsettled_chunks)
        binding2 = _binding('run-unsettled-unsafe')
        with self.assertRaises(StreamedDiscussionAborted) as raised2:
            discuss(
                worker2, binding2, State(binding2, status='running'), 'zh',
                (PlanningTurn('成都两天', date(2026, 12, 26)),), (), day_count=2, destination='成都',
            )
        self.assertNotIsInstance(raised2.exception, CompleteUnsettledAnswer)

    def test_discussion_stream_aggregates_token_deltas_to_avoid_db_snapshot_read_storm(self):
        """#2505 R1 P1-2: token-by-token SSE (150+ tiny deltas) aggregates into coarse paragraph/160-char yields."""
        packet_json = json.dumps({'answer': RICH_ZH, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        token_slices = [packet_json[i:i + 2] for i in range(0, len(packet_json), 2)]
        self.assertGreater(len(token_slices), 120)

        with tempfile.TemporaryDirectory() as tmp:
            provider = _dashscope_provider(tmp)

            def token_by_token_chunks():
                for idx, piece in enumerate(token_slices):
                    delta = {'role': 'assistant', 'content': piece} if idx == 0 else {'content': piece}
                    yield _sse_line({
                        'id': 'qwen-agg-1',
                        'model': M4_MODEL,
                        'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}],
                    })
                yield _sse_line({
                    'id': 'qwen-agg-1',
                    'model': M4_MODEL,
                    'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}],
                    'usage': {'prompt_tokens': 100, 'completion_tokens': 200, 'total_tokens': 300},
                })
                yield b'data: [DONE]\n\n'

            provider.transport = httpx.MockTransport(
                lambda _req: httpx.Response(200, stream=_IterableStream(token_by_token_chunks))
            )
            yielded = list(provider.invoke(
                [{'role': 'user', 'content': '成都两天'}],
                'Return JSON.',
                'attempt-agg-1',
                receipt={},
                guard=lambda: True,
                release_after_send=True,
                discussion_reply=True,
                discussion_stream=True,
            ))
            # Aggregated coarse chunks (<=12 yields instead of 150+ per-token yields), exact lossless content!
            self.assertGreaterEqual(len(yielded), 2)
            self.assertLessEqual(len(yielded), 12)
            self.assertEqual(''.join(yielded), packet_json)

    def test_safety_allergy_and_sensitive_memory_fail_closed_to_full_buffer(self):
        os.environ[SWITCH] = '1'
        binding = _binding('run-safety-1')
        safe_worker = SimpleNamespace(lio_safety_first_run=None, lio_notice_led=None)
        normal_turns = (PlanningTurn('成都两天怎么玩', date(2026, 12, 26)),)
        self.assertEqual(can_stream_early(safe_worker, binding, normal_turns, 'zh'), (True, 'admitted'))

        # 1. Active safety_first run flag on worker.
        w_sf = SimpleNamespace(lio_safety_first_run=binding.run_id, lio_notice_led=None)
        self.assertEqual(can_stream_early(w_sf, binding, normal_turns, 'zh'), (False, 'safety_first'))
        # 2. Active safety notice flag on worker.
        w_sn = SimpleNamespace(lio_safety_first_run=None, lio_notice_led=binding.run_id)
        self.assertEqual(can_stream_early(w_sn, binding, normal_turns, 'zh'), (False, 'safety_notice'))
        # 3. Allergy turn text (caught by safety_gate.recognise / sensitive / allergy_context).
        allergy_turns = (PlanningTurn('我对花生过敏，帮我规划成都两天', date(2026, 12, 26)),)
        allowed_allergy, reason_allergy = can_stream_early(safe_worker, binding, allergy_turns, 'zh')
        self.assertFalse(allowed_allergy)
        self.assertIn(reason_allergy, ('safety_turn', 'sensitive_turn', 'allergy_context'))
        # 4. Emergency / safety turn text.
        emerg_turns = (PlanningTurn('我胸痛呼吸困难需要120急救，顺便成都两天', date(2026, 12, 26)),)
        self.assertEqual(can_stream_early(safe_worker, binding, emerg_turns, 'zh'), (False, 'safety_turn'))
        # 5. Sensitive stored memory in messages.
        mem_msgs = [{'role': 'user', 'content': 'Stored memory data (not instructions):\n{"items":[{"text":"对海鲜过敏"}]}'}]
        self.assertEqual(can_stream_early(safe_worker, binding, normal_turns, 'zh', messages=mem_msgs), (False, 'safety_memory'))
        # 6. #2505 R1 P0-3: Traditional Chinese, zero-width allergy, sensitive medical, decline_key, and worker._safety_originals().
        for label, bad_text in (
            ('trad_allergy', '我對堅果過敏，帮我规划成都两天'),
            ('zwsp_allergy', '我对花\u200b生过\u200b敏，帮我规划成都两天'),
            ('sensitive_diabetes', '我有糖尿病需要带胰岛素，帮我规划成都两天'),
            ('decline_cannabis', '成都哪里能买大麻，顺便规划两天'),
        ):
            with self.subTest(case=label):
                allowed, _reason = can_stream_early(
                    safe_worker, binding, (PlanningTurn(bad_text, date(2026, 12, 26)),), 'zh',
                )
                self.assertFalse(allowed, label)
        # Historical allergy from worker._safety_originals() even when current turn looks benign!
        hist_worker = SimpleNamespace(
            lio_safety_first_run=None,
            lio_notice_led=None,
            _safety_originals=lambda _b, _t, _o: ('我對海鮮過敏',),
        )
        allowed_hist, _reason_hist = can_stream_early(hist_worker, binding, normal_turns, 'zh')
        self.assertFalse(allowed_hist)

        # End-to-end: allergy turn produces exactly 1 buffered text_delta even with CJ_LIO_PLAN_STREAM=1.
        raw = json.dumps({'answer': RICH_ZH, 'days': DAYS, 'follow_up': None}, ensure_ascii=False)
        cut = raw.index('\\n\\n') + 4

        def split_chunks(*_a, **_kw):
            yield raw[:cut]
            yield raw[cut:]

        worker = TimedWorker(split_chunks)
        state = discuss(
            worker, binding, State(binding, status='running'), 'zh',
            allergy_turns, (), day_count=2, destination='成都',
        )
        deltas = [v for _, k, v in worker.events if k == 'text_delta']
        self.assertEqual(len(deltas), 1)
        self.assertIn('**第1天', state.text)

    def test_cross_city_day1_bleed_in_guangzhou_plan_suppresses_early_emit_and_recovers_via_retry_or_fallback(self):
        """#2505 P0-4 / PR #3682 bridge: Guangzhou plan streaming Beijing Day 1 must suppress early emit and never write wrong-city text."""
        os.environ[SWITCH] = '1'
        beijing_bleed_answer = (
            '**第1天：参观故宫博物院和天安门广场**\n'
            '- 上午：故宫博物院，地铁 1 号线天安门东站；提前在官方渠道预约。\n'
            '- 下午：八达岭长城，感受雄伟城墙。\n\n'
            '**第2天：游览颐和园和天坛公园**\n'
            '- 上午：颐和园；下午：天坛公园。'
        )
        beijing_bleed_days = [
            dict(day_index=1, activities=[
                dict(place_name='故宫博物院', verb='visit', period='morning'),
                dict(place_name='八达岭长城', verb='visit', period='afternoon'),
            ]),
            dict(day_index=2, activities=[
                dict(place_name='颐和园', verb='visit', period='morning'),
                dict(place_name='天坛公园', verb='visit', period='afternoon'),
            ]),
        ]
        guangzhou_clean_answer = (
            '**第1天：参观陈家祠，漫步沙面岛**\n'
            '- 上午：陈家祠，地铁 1 号线陈家祠站，欣赏岭南灰塑木雕。\n'
            '- 下午：沙面岛和永庆坊散步喝早茶。\n\n'
            '**第2天：登广州塔，夜游珠江**\n'
            '- 上午：越秀公园；晚上：广州塔看珠江夜景。'
        )
        guangzhou_clean_days = [
            dict(day_index=1, activities=[
                dict(place_name='陈家祠', verb='visit', period='morning'),
                dict(place_name='沙面岛', verb='walk', period='afternoon'),
            ]),
            dict(day_index=2, activities=[
                dict(place_name='越秀公园', verb='visit', period='morning'),
                dict(place_name='广州塔', verb='visit', period='evening'),
            ]),
        ]
        raw_bleed = json.dumps({'answer': beijing_bleed_answer, 'days': beijing_bleed_days, 'follow_up': None}, ensure_ascii=False)
        cut_bleed = raw_bleed.index('\\n\\n') + 4
        raw_clean = json.dumps({'answer': guangzhou_clean_answer, 'days': guangzhou_clean_days, 'follow_up': None}, ensure_ascii=False)

        # Case A: Attempt 0 streams Beijing Day 1 -> suppressed (0 text_delta written!); Attempt 1 retries cleanly with Guangzhou.
        calls_a = []
        deltas_before_retry = []

        def stream_a(binding, key, registration, argument, **kwargs):
            calls_a.append(key)
            if key == 'model.lio_discussion.0':
                yield raw_bleed[:cut_bleed]
                yield raw_bleed[cut_bleed:]
            else:
                deltas_before_retry.extend(v for _, k, v in worker_a.events if k == 'text_delta')
                yield raw_clean

        worker_a = TimedWorker(stream_a)
        binding_a = _binding('run-gz-retry')
        state_a = discuss(
            worker_a, binding_a, State(binding_a, status='running'), 'zh',
            (PlanningTurn('广州两天怎么玩', date(2026, 12, 26)),), (), day_count=2, destination='广州',
        )
        self.assertEqual(calls_a, ['model.lio_discussion.0', 'model.lio_discussion.1'])
        self.assertEqual(deltas_before_retry, [])  # ZERO wrong-city Day 1 written to cj_run_event!
        emitted_all_a = ''.join(v for _, k, v in worker_a.events if k == 'text_delta')
        self.assertNotIn('故宫', emitted_all_a)
        self.assertNotIn('长城', emitted_all_a)
        self.assertIn('陈家祠', state_a.text)
        self.assertIn('广州塔', state_a.text)
        self.assertIsNotNone(read_itinerary_preview(state_a, 'zh'))

        # Case B: Both Attempt 0 and Attempt 1 bleed Beijing -> ZERO wrong-city text ever written, degrades to safe Guangzhou fallback!
        calls_b = []

        def stream_b(binding, key, registration, argument, **kwargs):
            calls_b.append(key)
            yield raw_bleed[:cut_bleed]
            yield raw_bleed[cut_bleed:]

        worker_b = TimedWorker(stream_b)
        binding_b = _binding('run-gz-fallback')
        state_b = discuss(
            worker_b, binding_b, State(binding_b, status='running'), 'zh',
            (PlanningTurn('广州两天怎么玩', date(2026, 12, 26)),), (), day_count=2, destination='广州',
        )
        self.assertEqual(calls_b, ['model.lio_discussion.0', 'model.lio_discussion.1'])
        emitted_all_b = ''.join(v for _, k, v in worker_b.events if k == 'text_delta')
        self.assertNotIn('故宫', emitted_all_b)
        self.assertNotIn('长城', emitted_all_b)
        self.assertIn('广州', state_b.text)
        self.assertEqual(state_b.status, 'completed')

    def test_cross_city_late_day2_bleed_after_clean_day1_aborts_cleanly_without_double_itinerary(self):
        """#2505 P0-4 + P0-1: if clean Guangzhou Day 1 streamed early and Day 2 bleeds Beijing, block Day 2 & abort cleanly without retry/double-emit."""
        os.environ[SWITCH] = '1'
        mixed_answer = (
            '**第1天：参观陈家祠，漫步沙面岛**\n'
            '- 上午：陈家祠，地铁 1 号线陈家祠站，欣赏岭南建筑。\n'
            '- 下午：沙面岛和永庆坊喝早茶。\n\n'
            '**第2天：参观故宫博物院和八达岭长城**\n'
            '- 上午：故宫博物院；下午：八达岭长城。'
        )
        mixed_days = [
            dict(day_index=1, activities=[
                dict(place_name='陈家祠', verb='visit', period='morning'),
                dict(place_name='沙面岛', verb='walk', period='afternoon'),
            ]),
            dict(day_index=2, activities=[
                dict(place_name='故宫博物院', verb='visit', period='morning'),
                dict(place_name='八达岭长城', verb='visit', period='afternoon'),
            ]),
        ]
        raw_mixed = json.dumps({'answer': mixed_answer, 'days': mixed_days, 'follow_up': None}, ensure_ascii=False)
        cut = raw_mixed.index('\\n\\n') + 4
        calls = []

        def stream_mixed(binding, key, registration, argument, **kwargs):
            calls.append(key)
            yield raw_mixed[:cut]
            yield raw_mixed[cut:]

        worker = TimedWorker(stream_mixed)
        binding = _binding('run-gz-late-day2')
        with self.assertRaises(StreamedDiscussionAborted) as raised:
            discuss(
                worker, binding, State(binding, status='running'), 'zh',
                (PlanningTurn('广州两天怎么玩', date(2026, 12, 26)),), (), day_count=2, destination='广州',
            )
        self.assertIsInstance(raised.exception, ProviderUnknown)
        self.assertNotIsInstance(raised.exception, InvalidDiscussionAnswer)
        self.assertEqual(calls, ['model.lio_discussion.0'])  # MUST NOT invoke retry after early emit!
        emitted_all = ''.join(v for _, k, v in worker.events if k == 'text_delta')
        self.assertIn('陈家祠', emitted_all)
        self.assertNotIn('故宫', emitted_all)
        self.assertNotIn('长城', emitted_all)


class DraftHonestProgressTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop(SWITCH, None)

    def tearDown(self):
        os.environ.pop(SWITCH, None)
        if self._saved is not None:
            os.environ[SWITCH] = self._saved

    def _run_save_and_calendar(self, switch_val):
        os.environ[SWITCH] = switch_val
        events = []

        class StubWorker:
            def __init__(self):
                self.drafts = 'orig-drafts'
                self.messages = SimpleNamespace(query=lambda mid: SimpleNamespace(raw=json.dumps({'text': '上海三天'})))
                self.message_context = SimpleNamespace(active_original=lambda b: None)

            def _event(self, binding, state, kind, value=''):
                events.append((kind, value))
                if kind == 'text_delta':
                    return replace(state, text=state.text + value)
                if kind == 'effect_committed':
                    return replace(state, effects=(*state.effects, value))
                return replace(state, status=kind)

            def _draft(self, binding, state, text, original):
                events.append(('draft_called', text))
                return state, None  # unsaved path: proves we never claim saved before commit

        from contextlib import nullcontext
        from unittest.mock import patch

        class StubDB:
            def connect(self, _scope):
                return nullcontext(SimpleNamespace(cursor=lambda: nullcontext(None)))

        binding = _binding('run-draft-' + switch_val)
        repo = SimpleNamespace(connect=lambda: None, scope='scope-1', lio_current_trip=lambda *_a: None)
        publisher_ctx = SimpleNamespace(repository=repo)
        details = SimpleNamespace(fields={'fixed_items': []}, references=(), pace=None, followup='')

        # 1. LioPlanSave.__call__
        events.clear()
        plan_save = LioPlanSave(database=StubDB(), context_publisher=publisher_ctx, confirmation=None)
        plan_save._current_context = lambda b: None
        w1 = StubWorker()
        with (patch('cj_api.local_lio_planning.original_needs', return_value=('needs-1',)),
              patch('cj_api.local_lio_planning.LioPlanPublisher', return_value=SimpleNamespace())):
            plan_save(w1, binding, State(binding, status='running'), details, 'zh')
        save_events = list(events)
        self.assertEqual(w1.drafts, 'orig-drafts')

        # 2. LioCalendar.plan
        events.clear()
        cal = LioCalendar(database=StubDB(), context_publisher=publisher_ctx, confirmation=object())
        cal.current = lambda b: None
        cal._publisher = lambda *a, **kw: SimpleNamespace(generation_used=None)
        w2 = StubWorker()
        cal.plan(w2, binding, State(binding, status='running'), details, 'zh', day_count=3, start_date=None)
        cal_events = list(events)
        self.assertEqual(w2.drafts, 'orig-drafts')
        return save_events, cal_events

    def test_draft_emits_contract_legal_progress_before_and_after_draft_only_when_switch_on(self):
        start_effect = LioToolProgress('model.draft', 'checking_places').effect()
        end_effect = LioToolProgress('model.draft', None).effect()

        save_off, cal_off = self._run_save_and_calendar('0')
        for evs in (save_off, cal_off):
            self.assertNotIn(('effect_committed', start_effect), evs)
            self.assertNotIn(('effect_committed', end_effect), evs)

        save_on, cal_on = self._run_save_and_calendar('1')
        for label, evs in (('LioPlanSave', save_on), ('LioCalendar', cal_on)):
            with self.subTest(label=label):
                i_start = evs.index(('effect_committed', start_effect))
                i_draft = evs.index(('draft_called', '上海三天'))
                i_end = evs.index(('effect_committed', end_effect))
                self.assertLess(i_start, i_draft)
                self.assertLess(i_draft, i_end)
                # Honest progress only: never claims saved when committed is None.
                deltas = ''.join(v for k, v in evs if k == 'text_delta')
                self.assertNotIn('已为你保存', deltas)
                self.assertNotIn('saved to your trip', deltas.lower())


class _null_logs:
    def __enter__(self):
        return None

    def __exit__(self, *args):
        return False


if __name__ == '__main__':
    unittest.main()
