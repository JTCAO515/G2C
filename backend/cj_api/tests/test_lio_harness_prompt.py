"""#2653 (M-2): principle-based system prompt guards, prefix_key stability, and per-call cache-hit token tracing."""
from datetime import date
import hashlib
import re
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api.lio_harness import context as context_module, handle_turn, intents, prompt
from cj_api.lio_harness.data import (
    City, FileEntry, HistoryTurn, ModelRequest, ModelTurn, Source, ToolCall, ToolResult, TravelerFile, TripFile,
    TurnRequest, TurnState, Usage, WriteStatus,
)
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.router import route_intent
from cj_api.lio_harness.testing import TableTools, ports
from cj_api.lio_harness_host import TraceStore, WorkerModel, slim_trace
from cj_trace import view as trace_view

SYSTEM_PROMPT_SHA256 = '98b116b4cb1b6a74cb6283b021043b4bbcd228234fd7e4338a58d12266a5846e'
TODAY = date(2026, 12, 22)
SCOPE = 'scope-prompt-test'
USAGE_FIELDS = ('prompt_tokens', 'completion_tokens', 'cache_hit_tokens', 'cache_miss_tokens')


def ask(text, message_id='msg-1', *, locale='en', today=TODAY):
    return TurnRequest('run-1', SCOPE, message_id, text, locale, today)


def stretch(history=(), **changes):
    values = dict(
        traveler=TravelerFile((
            FileEntry('nationality', 'Chile'),
            FileEntry('diet.allergy', 'peanuts', safety=True),
        )),
        trip=TripFile(('Day 1: Bund',), ('Day 2: museum',)),
        earlier='2026-12-20: asked about metro cards.',
        history=tuple(history),
    )
    values.update(changes)
    return TurnState(**values)


def model_usage_tuple(call):
    return tuple(call[key] for key in USAGE_FIELDS)


def sum_model_calls(calls):
    models = [call for call in calls if call['kind'] == 'model']
    prompt_total = sum(call['prompt_tokens'] for call in models)
    completion_total = sum(call['completion_tokens'] for call in models)
    hits = [call['cache_hit_tokens'] for call in models]
    misses = [call['cache_miss_tokens'] for call in models]
    return (
        prompt_total,
        completion_total,
        None if any(value is None for value in hits) else sum(hits),
        None if any(value is None for value in misses) else sum(misses),
    )


class SystemPromptFinalized(unittest.TestCase):
    def test_version_is_nonempty_and_traced(self):
        self.assertTrue(prompt.PROMPT_VERSION)
        self.assertRegex(prompt.PROMPT_VERSION, r'^lio-system\.\d+$')
        self.assertEqual(prompt.PROMPT_VERSION, 'lio-system.2')

        wired = ports(['Take Metro Line 2 from Pudong Airport.'])
        result = handle_turn(ask('How do I get downtown?'), wired)
        self.assertEqual(result.trace['prompt'], prompt.PROMPT_VERSION)
        self.assertEqual(slim_trace(result.trace)['prompt'], prompt.PROMPT_VERSION)

        notes = []
        store = SimpleNamespace(record=lambda binding, kind, name, **fields: notes.append((binding, kind, name, fields)))
        with mock.patch.dict(sys.modules, {'cj_trace': store}):
            TraceStore(SimpleNamespace(run_id='run-1')).record(result.trace)
        self.assertEqual(notes[0][3]['meta'], dict(chain='harness.0', prompt=prompt.PROMPT_VERSION, intents=intents.TABLE_VERSION))

    def test_word_count_and_why_on_every_bullet(self):
        text = prompt.SYSTEM_PROMPT
        regex_words = re.findall(r"[A-Za-z’'-]+", text)
        split_words = text.split()
        self.assertLess(len(regex_words), 500)
        self.assertLessEqual(len(split_words), 500)

        bullets = [line for line in text.splitlines() if line.startswith('- ')]
        self.assertEqual(len(bullets), 14)
        for index, bullet in enumerate(bullets, 1):
            self.assertEqual(bullet.count('Why:'), 1, f'bullet {index} must carry exactly one Why: clause: {bullet}')
            reason = bullet.split('Why:', 1)[1].strip()
            self.assertTrue(reason, f'bullet {index} has an empty Why: clause')

    def test_principles_without_prohibition_pileup_or_dynamic_tokens(self):
        text = prompt.SYSTEM_PROMPT
        # V2 carried 21 `never` and 17 `do not`; keep the principles prompt far below that.
        self.assertEqual(len(re.findall(r'\bnever\b', text, re.I)), 0)
        self.assertLessEqual(len(re.findall(r"\b(?:do not|don’t|don't)\b", text, re.I)), 3)
        self.assertIsNone(re.search(r'\b20\d\d\b|\b\d{4}-\d{2}-\d{2}\b|today is|\{|\}|TODO|TBD|[<>]', text, re.I))

    def test_sha256_matches_pinned_prompt_version(self):
        digest = hashlib.sha256(prompt.SYSTEM_PROMPT.encode('utf-8')).hexdigest()
        self.assertEqual(digest, SYSTEM_PROMPT_SHA256)


class PrefixKeyInvariance(unittest.TestCase):
    def assemble(self, text, state, *, tools=None, today=TODAY):
        request = ask(text, today=today)
        route = route_intent(request, state, safety_gate(request, state))
        return context_module.assemble(request, state, route, tools if tools is not None else TableTools().definitions())

    def test_same_stretch_keeps_prefix_key_and_prompt_change_breaks_it(self):
        questions = [
            'Is the Bund far?',
            'Do I need a visa for China?',
            'Will it rain tomorrow?',
            'Any noodle shop nearby?',
        ]
        history = []
        previous = None
        keys = set()
        for index, question in enumerate(questions):
            state = stretch(
                history,
                city=City('上海', '310000') if index >= 2 else None,
                updates=tuple(f'note {n}' for n in range(index)),
                writes=(WriteStatus('memory_write', 'window seats', 'done'),) if index >= 2 else (),
            )
            assembled = self.assemble(question, state, today=date(2026, 12, 22 + (index >= 3)))
            keys.add(assembled.prefix_key())
            self.assertEqual(assembled.sections[0].text, prompt.SYSTEM_PROMPT)
            if previous is not None:
                self.assertEqual(assembled.sections[1].text, previous.sections[1].text)
                kept = previous.messages[:previous.history_messages]
                self.assertEqual(assembled.messages[:len(kept)], kept)
            previous = assembled
            history.extend((HistoryTurn('traveler', question), HistoryTurn('lio', f'reply {index}')))
        self.assertEqual(len(keys), 1)

        base = self.assemble(questions[0], stretch())
        with mock.patch.object(context_module, 'SYSTEM_PROMPT', prompt.SYSTEM_PROMPT + ' Extra sentence.'):
            changed = self.assemble(questions[0], stretch())
        self.assertNotEqual(changed.prefix_key(), base.prefix_key())
        self.assertEqual([s.text for s in changed.sections[1:5]], [s.text for s in base.sections[1:5]])

    def test_different_snapshots_or_tools_change_prefix_key(self):
        base = self.assemble('Is the Bund far?', stretch())
        other_traveler = self.assemble('Is the Bund far?', stretch(traveler=TravelerFile((FileEntry('nationality', 'Peru'),))))
        other_tools = self.assemble('Is the Bund far?', stretch(), tools=TableTools().definitions()[:-1])
        self.assertNotEqual(other_traveler.prefix_key(), base.prefix_key())
        self.assertEqual(other_traveler.system, base.system)
        self.assertNotEqual(other_tools.prefix_key(), base.prefix_key())
        self.assertEqual(other_tools.system, base.system)


class TokenAndCacheTrace(unittest.TestCase):
    def test_single_turn_records_exact_counts_and_survives_slim_trace(self):
        turn = ModelTurn('Yes, worth half a day.', usage=Usage(1200, 80, cache_hit_tokens=1024, cache_miss_tokens=176))
        result = handle_turn(ask('Is the Forbidden City worth visiting?'), ports([turn]))
        self.assertEqual(model_usage_tuple(result.trace['calls'][0]), (1200, 80, 1024, 176))

        slim = slim_trace(result.trace)
        self.assertEqual(slim['calls'][0]['key'], 'model.tool_turn.0')
        self.assertEqual(model_usage_tuple(slim['calls'][0]), (1200, 80, 1024, 176))
        self.assertEqual(trace_view._turn_usage(slim['calls'], 1), (1200, 80, 1024))

    def test_zero_and_missing_cache_counts_are_not_confused(self):
        cases = (
            (Usage(100, 20, cache_hit_tokens=0, cache_miss_tokens=100), (100, 20, 0, 100), (100, 20, 0)),
            (Usage(0, 0, cache_hit_tokens=0, cache_miss_tokens=0), (0, 0, 0, 0), (None, None, None)),
            (Usage(100, 20, cache_hit_tokens=None, cache_miss_tokens=None), (100, 20, None, None), (100, 20, None)),
            (Usage(100, 20, cache_hit_tokens=None, cache_miss_tokens=36), (100, 20, None, 36), (100, 20, None)),
        )
        for usage, expected_raw, expected_view in cases:
            with self.subTest(usage=usage):
                result = handle_turn(ask('Any tip?'), ports([ModelTurn('Pack light.', usage=usage)]))
                slim = slim_trace(result.trace)
                self.assertEqual(model_usage_tuple(result.trace['calls'][0]), expected_raw)
                self.assertEqual(model_usage_tuple(slim['calls'][0]), expected_raw)
                self.assertEqual(trace_view._turn_usage(slim['calls'], 1), expected_view)

    def test_multistep_tool_loop_records_every_model_call_and_recomputes(self):
        source = Source('tool.0.0', 'Amap Weather', None, '2026-12-22T08:00:00+08:00')
        first = ModelTurn(
            tool_calls=(ToolCall('call-1', 'weather', '{"start_date":"2026-12-23","end_date":"2026-12-23"}'),),
            usage=Usage(1000, 40, cache_hit_tokens=600, cache_miss_tokens=400),
        )
        second = ModelTurn(
            'Light rain tomorrow; bring an umbrella.',
            usage=Usage(1350, 90, cache_hit_tokens=1100, cache_miss_tokens=250),
        )
        wired = ports(
            [first, second],
            state=TurnState(city=City('上海', '310000')),
            table={'weather': ToolResult('{"forecast":"light rain"}', sources=(source,))},
        )
        result = handle_turn(ask('Will it rain tomorrow?'), wired)
        calls = result.trace['calls']
        self.assertEqual([call['kind'] for call in calls], ['model', 'tool', 'model'])
        self.assertEqual(model_usage_tuple(calls[0]), (1000, 40, 600, 400))
        self.assertTrue(all(key not in calls[1] for key in USAGE_FIELDS))
        self.assertEqual(model_usage_tuple(calls[2]), (1350, 90, 1100, 250))
        self.assertEqual(sum_model_calls(calls), (2350, 130, 1700, 650))

        slim = slim_trace(result.trace)
        self.assertEqual([(c['kind'], c['key']) for c in slim['calls']],
                         [('model', 'model.tool_turn.0'), ('tool', 'tool.0.0'), ('model', 'model.tool_turn.1')])
        self.assertEqual(sum_model_calls(slim['calls']), (2350, 130, 1700, 650))
        self.assertEqual(trace_view._turn_usage(slim['calls'], 2), (2350, 130, 1700))

    def test_retry_after_empty_and_after_tool_records_every_attempt(self):
        empty = ModelTurn('', finish='length', usage=Usage(900, 1536, cache_hit_tokens=700, cache_miss_tokens=200))
        recovered = ModelTurn('Worth half a day.', usage=Usage(1100, 30, cache_hit_tokens=900, cache_miss_tokens=200))
        result = handle_turn(ask('Is the Forbidden City worth visiting?'), ports([empty, recovered]))
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        slim = slim_trace(result.trace)
        self.assertEqual([(c['kind'], c['key']) for c in slim['calls']],
                         [('model', 'model.tool_turn.0'), ('model', 'model.tool_turn.1')])
        self.assertEqual(sum_model_calls(slim['calls']), (2000, 1566, 1600, 400))
        self.assertEqual(trace_view._turn_usage(slim['calls'], 2), (2000, 1566, 1600))

        # Tool step -> step-limit empty -> retry final answer: every model call stays numbered and summable.
        source = Source('tool.0.0', 'Amap Weather')
        tool_step = ModelTurn(
            tool_calls=(ToolCall('call-1', 'weather', '{}'),),
            usage=Usage(800, 25, cache_hit_tokens=512, cache_miss_tokens=288),
        )
        second_tool_attempt = ModelTurn(
            tool_calls=(ToolCall('call-2', 'weather', '{}'),),
            usage=Usage(950, 20, cache_hit_tokens=768, cache_miss_tokens=182),
        )
        final = ModelTurn('Light rain.', usage=Usage(1150, 15, cache_hit_tokens=960, cache_miss_tokens=190))
        wired = ports(
            [tool_step, second_tool_attempt, final],
            state=TurnState(city=City('上海', '310000')),
            table={'weather': ToolResult('{"forecast":"light rain"}', sources=(source,))},
        )
        retried = handle_turn(ask('Will it rain tomorrow?'), wired)
        self.assertEqual(retried.trace['outcome'], 'answered_after_retry')
        retried_slim = slim_trace(retried.trace)
        self.assertEqual([(c['kind'], c['key']) for c in retried_slim['calls']],
                         [('model', 'model.tool_turn.0'), ('tool', 'tool.0.0'),
                          ('model', 'model.tool_turn.1'), ('model', 'model.tool_turn.2')])
        self.assertEqual(sum_model_calls(retried_slim['calls']), (2900, 60, 2240, 660))
        self.assertEqual(trace_view._turn_usage(retried_slim['calls'], 3), (2900, 60, 2240))

    def test_cross_turn_aggregation_within_same_prefix_stretch(self):
        turns = (
            ('First time in China, any tips?', ModelTurn('Start slow.', usage=Usage(1000, 50, 0, 1000))),
            ('How do I pay?', ModelTurn('Link a card.', usage=Usage(1200, 60, 900, 300))),
            ('And metro rides?', ModelTurn('Use a transit QR.', usage=Usage(1400, 70, 1100, 300))),
        )
        history = []
        prefix_keys = set()
        all_calls = []
        for index, (question, reply) in enumerate(turns):
            result = handle_turn(ask(question, message_id=f'msg-{index}'), ports([reply], state=stretch(history)))
            prefix_keys.add(result.trace['prefix_key'])
            all_calls.extend(slim_trace(result.trace)['calls'])
            history.extend((HistoryTurn('traveler', question), HistoryTurn('lio', reply.text)))
        self.assertEqual(len(prefix_keys), 1)
        self.assertEqual(sum_model_calls(all_calls), (3600, 180, 2000, 1600))

        unknown_turn = handle_turn(
            ask('One more?', message_id='msg-3'),
            ports([ModelTurn('Sure.', usage=Usage(1500, 40, None, None))], state=stretch(history)),
        )
        all_calls.extend(slim_trace(unknown_turn.trace)['calls'])
        self.assertEqual(sum_model_calls(all_calls), (5100, 220, None, None))

    def test_worker_model_maps_usage_zero_missing_and_content_filter(self):
        from cj_agent import provider as provider_module

        def run_with_usage(usage=None, *, filtered=False):
            class FakeWorker:
                provider = SimpleNamespace()

                def _model_history(self, binding, messages, system, **extra):
                    pass

                def _registered_stream(self, binding, key, registration, argument, **options):
                    if filtered:
                        error = provider_module.ProviderUnknown('withheld')
                        error.content_filtered = True
                        raise error
                    if usage is not None:
                        argument.native_reply['usage'] = usage
                    yield 'ok'

            run_state = SimpleNamespace(
                worker=FakeWorker(),
                binding=SimpleNamespace(run_id='run-1', scope=SCOPE),
                model_calls=0,
                begun=0,
                step_tools=0,
                memory=(),
                refs=(),
            )
            model = WorkerModel(run_state, 'profile')
            request = ModelRequest(prompt.SYSTEM_PROMPT, (), (dict(role='user', content='hi'),))
            if filtered:
                with mock.patch.object(provider_module, 'content_filtered', lambda e: getattr(e, 'content_filtered', False)):
                    return model.complete(request)
            return model.complete(request)

        # reasoning_tokens must never leak into cache_miss_tokens.
        cases = (
            (dict(input_tokens=500, output_tokens=30, cached_tokens=400, reasoning_tokens=15), (500, 30, 400, 100)),
            (dict(input_tokens=500, output_tokens=30, cached_tokens=0), (500, 30, 0, 500)),
            (dict(input_tokens=500, output_tokens=30, reasoning_tokens=15), (500, 30, None, None)),
            (None, (0, 0, None, None)),
        )
        for usage, expected in cases:
            with self.subTest(usage=usage):
                got = run_with_usage(usage).usage
                self.assertEqual((got.prompt_tokens, got.completion_tokens, got.cache_hit_tokens, got.cache_miss_tokens), expected)

        refused = run_with_usage(filtered=True)
        self.assertEqual(refused.finish, 'content_filter')
        self.assertEqual(
            (refused.usage.prompt_tokens, refused.usage.completion_tokens, refused.usage.cache_hit_tokens, refused.usage.cache_miss_tokens),
            (0, 0, None, None),
        )


if __name__ == '__main__':
    unittest.main()
