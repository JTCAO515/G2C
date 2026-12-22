"""#2655 (M-4): L1 regression suite for failure handling, retry limits, four-tier conservative fallback,
tool-error recovery, DeepSeek thinking-exhausted detection/downgrade tracing, 7-locale fallback consistency (#3509),
and the #2647 direct-failure scenario matrix."""
from dataclasses import replace
from datetime import date
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

from cj_agent.provider import ProviderUnknown
from cj_api.i18n_locales import SUPPORTED_LOCALES, SWITCH_7LANG, SWITCH_ENABLED_LOCALES
from cj_api.lio_harness import cards, checks, contracts, failure, handle_turn, intents, loop, router, tools
from cj_api.lio_harness.data import (
    City,
    Draft,
    FactCard,
    FileEntry,
    HistoryTurn,
    ModelTurn,
    Problem,
    ShowCard,
    Source,
    ToolCall,
    ToolResult,
    TravelerFile,
    TurnRequest,
    TurnState,
    Usage,
    WriteStatus,
)
from cj_api.lio_harness.ports import ToolFailed
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import ListTrace, ports
from cj_api.lio_harness_host import memory_intent
from test_lio_harness_direct_failures import direct_failures
from test_lio_harness_host import Legacy, Worker, call as host_call, run as host_run

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from eval.multiturn.checks import run_code_check  # noqa: E402

DAY = date(2026, 12, 22)
SHANGHAI = TurnState(city=City('上海', '310000'))
EXTRA_LOCALES = ('fr', 'ja', 'ru', 'es', 'ko')
ALL_7LANG_ENV = {SWITCH_7LANG: 'on', SWITCH_ENABLED_LOCALES: ','.join(SUPPORTED_LOCALES)}


def _ask(text, *, locale='en', run_id='run-m4', message_id='msg-m4', account='acct-m4'):
    return TurnRequest(run_id, account, message_id, text, locale, DAY)


def _call(name, arguments='{}', id='call-1'):
    return ToolCall(id, name, arguments)


class RetryAndDowngradeTest(unittest.TestCase):
    """(a) format errors, check failures, empty answers, and DeepSeek thinking exhaustion."""

    def test_decide_steps_down_max_high_low_and_ignores_invalid_effort(self):
        down = [Problem('empty_answer', 'The answer was empty.', effort='down')]
        self.assertEqual(failure.decide(0, down, effort='max'), failure.Retry('The answer was empty.', 'high'))
        self.assertEqual(failure.decide(0, down, effort='high'), failure.Retry('The answer was empty.', 'low'))
        self.assertEqual(failure.decide(0, down, effort='low'), failure.Retry('The answer was empty.', 'low'))
        self.assertEqual(failure.decide(0, down, effort='unknown'), failure.Retry('The answer was empty.', 'low'))
        self.assertEqual(failure.downgrade_reason(down, effort='max'), 'empty_answer:max->high')
        self.assertEqual(failure.downgrade_reason(down, effort='high'), 'empty_answer:high->low')
        self.assertEqual(failure.downgrade_reason(down, effort='low'), 'empty_answer:floor_low')

        # Even if a caller omits effort='down', empty_answer/truncated still step down.
        implicit_empty = [Problem('empty_answer', 'Empty answer.')]
        implicit_trunc = [Problem('truncated', 'Cut off.')]
        self.assertEqual(failure.decide(0, implicit_empty, effort='max'), failure.Retry('Empty answer.', 'high'))
        self.assertEqual(failure.decide(0, implicit_trunc, effort='high'), failure.Retry('Cut off.', 'low'))
        self.assertEqual(failure.downgrade_reason(implicit_empty, effort='max'), 'empty_answer:max->high')
        self.assertEqual(failure.downgrade_reason(implicit_trunc, effort='high'), 'truncated:high->low')

        # Combining 'down' with a higher explicit level must still step down.
        mixed = [Problem('note', 'Shorter.', effort='high'), Problem('truncated', 'Cut off.', effort='down')]
        self.assertEqual(failure.decide(0, mixed, effort='max'), failure.Retry('Shorter. Cut off.', 'high'))
        self.assertEqual(failure.decide(0, mixed, effort='low'), failure.Retry('Shorter. Cut off.', 'low'))

        # Invalid effort names never leak into ModelRequest.
        self.assertEqual(failure.decide(0, [Problem('x', 'Fix x.', effort='turbo')], effort='high'),
                         failure.Retry('Fix x.', None))
        # Empty problem messages do not produce double spaces.
        self.assertEqual(failure.decide(0, [Problem('x', ''), Problem('y', 'Fix y.')]),
                         failure.Retry('Fix y.', None))
        # Strictly capped at MAX_RETRIES.
        self.assertIsInstance(failure.decide(failure.MAX_RETRIES, down, effort='max'), failure.GiveConservative)
        self.assertIsInstance(failure.decide(0, down, max_retries=0, effort='max'), failure.GiveConservative)
        self.assertIsInstance(failure.decide(1, down, max_retries=2, effort='max'), failure.Retry)
        self.assertIsInstance(failure.decide(2, down, max_retries=2, effort='max'), failure.GiveConservative)

    def test_deepseek_thinking_exhaustion_detected_downgraded_and_traced(self):
        reasoning_turn = ModelTurn(
            '',
            message={'role': 'assistant', 'content': '', 'reasoning_content': 'Checking metro exits in detail...'},
            finish='stop',
            usage=Usage(800, 1024, cache_hit_tokens=500, cache_miss_tokens=300),
        )
        length_turn = ModelTurn('', finish='length', usage=Usage(900, 1536, cache_hit_tokens=700, cache_miss_tokens=200))
        length_zero_turn = ModelTurn('', finish='length', usage=Usage(0, 0))
        truncated_turn = ModelTurn('Take line 2 to East Nanjing Road, then', finish='length', usage=Usage(400, 512))
        blank_stop_turn = ModelTurn('   ', finish='stop', usage=Usage(0, 0))
        bad_args_turn = ModelTurn('', finish='bad_arguments')

        self.assertEqual(failure.diagnose_model_turn(reasoning_turn), 'thinking_exhausted')
        self.assertEqual(failure.diagnose_model_turn(length_turn), 'thinking_exhausted')
        self.assertEqual(failure.diagnose_model_turn(length_zero_turn), 'output_limit_empty')
        self.assertEqual(failure.diagnose_model_turn(truncated_turn), 'truncated')
        self.assertEqual(failure.diagnose_model_turn(blank_stop_turn), 'empty_answer')
        self.assertEqual(failure.diagnose_model_turn(bad_args_turn), 'bad_arguments')
        self.assertIsNone(failure.diagnose_model_turn(ModelTurn('All good.')))
        self.assertIsNone(failure.diagnose_model_turn(ModelTurn('', tool_calls=(_call('weather'),))))

        cases = (
            ('max', 'high', reasoning_turn, 'thinking_exhausted', True, 'thinking_exhausted:max->high'),
            ('high', 'low', length_turn, 'thinking_exhausted', True, 'thinking_exhausted:high->low'),
            ('low', 'low', length_turn, 'thinking_exhausted', True, 'thinking_exhausted:floor_low'),
            ('max', 'high', length_zero_turn, 'output_limit_empty', False, 'output_limit_empty:max->high'),
            ('high', 'low', truncated_turn, 'truncated', False, 'truncated:high->low'),
            ('high', 'low', blank_stop_turn, 'empty_answer', False, 'empty_answer:high->low'),
        )
        for start, expected_next, bad_turn, expected_reason, expected_exhausted, expected_downgrade in cases:
            with self.subTest(start=start, reason=expected_reason):
                route = Route(replace(intents.GENERAL, effort=start))
                wired = ports([bad_turn, 'Use metro line 2 to East Nanjing Road.'])
                with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=route):
                    result = handle_turn(_ask('Is the Bund worth visiting?'), wired)
                self.assertEqual(result.trace['outcome'], 'answered_after_retry')
                self.assertEqual([req.effort for req in wired.model.requests], [start, expected_next])
                first_call, second_call = result.trace['calls']
                self.assertEqual(first_call['empty_reason'], expected_reason)
                self.assertEqual(bool(first_call.get('thinking_exhausted')), expected_exhausted)
                self.assertTrue(second_call['retry'])
                self.assertEqual(second_call['retry_from_effort'], start)
                self.assertEqual(second_call['downgrade_reason'], expected_downgrade)
                feedback = wired.model.requests[1].messages[-1]['content']
                self.assertIn('cut off' if expected_reason == 'truncated' else 'answer was empty', feedback)

    def test_bad_format_and_check_failures_retry_with_reason_and_respect_max_retries(self):
        # Format failure (bad_arguments) retries once with actionable reason and no effort downgrade.
        route = Route(replace(intents.GENERAL, effort='high'))
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=route):
            wired = ports([ModelTurn('', finish='bad_arguments'), 'Try Alipay or WeChat Pay.'])
            result = handle_turn(_ask('How can I pay?'), wired)
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        self.assertEqual([req.effort for req in wired.model.requests], ['high', 'high'])
        self.assertIn('could not be read', wired.model.requests[1].messages[-1]['content'])
        self.assertEqual(result.trace['calls'][0]['empty_reason'], 'bad_arguments')
        self.assertTrue(result.trace['calls'][1]['retry'])
        self.assertNotIn('downgrade_reason', result.trace['calls'][1])

        # Enforce check failure (internal_id) retries once with specific identifier, then falls back after MAX_RETRIES.
        bad_id = 'Reference 3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c.'
        wired_fail = ports([bad_id, bad_id])
        result_fail = handle_turn(_ask('Is the museum open?'), wired_fail)
        self.assertEqual(len(wired_fail.model.requests), failure.MAX_RETRIES + 1)
        self.assertIn('3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c', wired_fail.model.requests[1].messages[-1]['content'])
        self.assertEqual((result_fail.trace['outcome'], result_fail.trace['conservative_tier']), ('conservative', 'plain'))
        self.assertTrue(result_fail.reply.conservative)

        # Unbacked write claim retries once with reason.
        wired_write = ports(['I have saved your trip.', 'I have not saved any change yet.'],
                            state=TurnState(writes=(WriteStatus('trip_save', 'Shanghai day one', 'failed'),)))
        result_write = handle_turn(_ask('Is the museum open?'), wired_write)
        self.assertEqual(result_write.trace['outcome'], 'answered_after_retry')
        self.assertEqual(len(wired_write.model.requests), 2)
        self.assertEqual(result_write.trace['attempts'][0]['checks'][1]['codes'], ['unbacked_write'])

    def test_empty_retry_after_tool_round_references_previous_empty_model_call(self):
        route = Route(replace(intents.BY_KEY['weather'], effort='high'))
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=route):
            empty_after_tool = ModelTurn('', finish='length', usage=Usage(500, 1024))
            wired = ports([_call('weather'), empty_after_tool, 'Light rain tomorrow.'], state=SHANGHAI,
                          table={'weather': ToolResult('{"forecast":"light rain"}')})
            result = handle_turn(_ask('Will it rain tomorrow?'), wired)
        self.assertEqual(result.trace['outcome'], 'answered_after_retry')
        model_calls = [entry for entry in result.trace['calls'] if entry['kind'] == 'model']
        self.assertEqual(len(model_calls), 3)
        self.assertEqual([c['effort'] for c in model_calls], ['high', 'high', 'low'])
        self.assertTrue(model_calls[1]['thinking_exhausted'])
        self.assertTrue(model_calls[2]['retry'])
        self.assertEqual(model_calls[2]['retry_from_effort'], 'high')
        self.assertEqual(model_calls[2]['downgrade_reason'], 'thinking_exhausted:high->low')


class ContentFilterBlockTest(unittest.TestCase):
    """(b) content_filter (severity='block') never retries and gives conservative answer directly."""

    def test_content_filter_never_retries_even_on_last_step_with_tool_calls(self):
        # Normal content_filter refusal.
        wired = ports([ModelTurn('partial', finish='content_filter')], state=SHANGHAI)
        result = handle_turn(_ask('How do I get to the Bund by metro?'), wired)
        self.assertEqual(len(wired.model.requests), 1)
        self.assertEqual((result.trace['outcome'], result.trace['conservative_tier']), ('conservative', 'plain'))
        self.assertEqual((result.reply.text, result.reply.cards), (failure.CONSERVATIVE['en'], ()))
        self.assertEqual(result.trace['calls'][0]['empty_reason'], 'content_filter')
        self.assertNotIn('thinking_exhausted', result.trace['calls'][0])

        # Edge case: content_filter arriving on the last step alongside tool_calls must NOT become step_limit.
        step0 = _call('weather', '{}', id='c1')
        filtered_last = ModelTurn('', tool_calls=(_call('weather', '{}', id='c2'),), finish='content_filter')
        wired_last = ports([step0, filtered_last], state=SHANGHAI, table={'weather': ToolResult('{"forecast":"clear"}')})
        result_last = handle_turn(_ask('Will it rain tomorrow?'), wired_last)
        self.assertEqual(len(wired_last.model.requests), 2)  # step 0 + step 1 (last), ZERO retries
        self.assertEqual(result_last.trace['attempts'][0]['finish'], 'content_filter')
        self.assertEqual(result_last.trace['outcome'], 'conservative')
        self.assertEqual(result_last.trace['conservative_tier'], 'plain')
        self.assertEqual(result_last.trace['calls'][-1]['finish'], 'content_filter')
        self.assertNotIn('step_limit', result_last.trace['calls'][-1])

    def test_block_severity_problem_never_retries_and_never_exposes_ask_card_on_refusal(self):
        self.assertIsInstance(
            failure.decide(0, [Problem('content_filter', 'Refused.', severity='block')], max_retries=5, effort='max'),
            failure.GiveConservative,
        )
        route = Route(intents.BY_KEY['city_transport'])
        cons = failure.conservative(
            _ask('How do I get to the Bund?'), SHANGHAI, route, Draft(),
            (Problem('content_filter', 'Refused.', severity='block'),), (), recheck=lambda _: (), shows_cards=True,
        )
        self.assertEqual((cons.tier, cons.cards, cons.text), ('plain', (), failure.CONSERVATIVE['en']))


class ConservativeFallbackTiersTest(unittest.TestCase):
    """(c) four-tier order trimmed -> ask_card -> official -> plain + #3509 7-locale consistency."""

    def test_four_tier_order_and_conditions(self):
        self.assertEqual(failure.HANDLED, ('trimmed', 'ask_card', 'official', 'plain'))
        self.assertEqual(failure.HANDLED, contracts.TIERS)
        for key, cells in contracts.CONTRACTS.items():
            self.assertEqual(cells['traveler'].fallback[-1], 'plain', key)

        req_transport = _ask('My passport E12345678 and phone 13800000000, how do I get to the Bund?')
        state_safe = TurnState(
            city=City('上海', '310000'),
            traveler=TravelerFile((FileEntry('diet.allergy', 'peanut', safety=True), FileEntry('name', 'Alex Smith'))),
            history=(HistoryTurn('traveler', 'I stay at Riverside Hotel'),),
        )
        src = Source('s1', 'NIA', 'https://www.nia.gov.cn/en/')
        official_cards = (FactCard('entry-rules', 'entry', 'Official summary', (src, Source('s2', 'Blank', '   '))),)

        # 1. trimmed wins when every problem is trimmable and the trimmed remainder passes recheck.
        draft = Draft(text='Check metro line 2. It runs 24 hours.', sources=(src,))
        probs = (Problem('absolute_claim', 'Too absolute.', quote='It runs 24 hours.'),)
        r_trimmed = failure.conservative(req_transport, state_safe, Route(intents.BY_KEY['city_transport']),
                                         draft, probs, official_cards, recheck=lambda _: (), shows_cards=True)
        self.assertEqual(r_trimmed.tier, 'trimmed')
        self.assertEqual(r_trimmed.text, 'Check metro line 2.\n\n' + failure.TRIMMED_NOTE['en'])
        self.assertEqual(r_trimmed.sources, (src,))

        # 2. If trimming fails recheck, falls through to ask_card (confirmed city + ASK_NEARBY + shows_cards + share_leaks + masked).
        r_ask = failure.conservative(req_transport, state_safe, Route(intents.BY_KEY['city_transport']),
                                     draft, probs, official_cards,
                                     recheck=lambda _: (Problem('internal_id', 'Still bad'),), shows_cards=True)
        self.assertEqual(r_ask.tier, 'ask_card')
        card, = r_ask.cards
        self.assertIsInstance(card, ShowCard)
        self.assertEqual(card.zh, failure.CARD_ZH['city_transport'])
        self.assertEqual(card.original, 'My passport *** and phone ***, how do I get to the Bund?')
        self.assertEqual(checks.share_leaks(card, req_transport, state_safe), [])
        self.assertEqual(cards.check('ask', cards.values_of(card)), ())

        # ask_card rejected when share_leaks finds a leak (e.g., account/run_id inside traveler message).
        req_leak = _ask('Help me near acct-m4-secret', account='acct-m4-secret')
        r_leak_fallback = failure.conservative(req_leak, state_safe, Route(intents.BY_KEY['city_transport']),
                                               Draft(), (), (), recheck=lambda _: (), shows_cards=True)
        self.assertEqual((r_leak_fallback.tier, r_leak_fallback.cards), ('plain', ()))

        # 3. official tier on policy contract when trimmed cannot apply; skips blank URLs and deduplicates.
        dup_cards = (
            FactCard('entry-rules', 'entry', 'Official summary', (
                src,
                Source('s1-dup', 'NIA duplicate', 'https://www.nia.gov.cn/en/'),
                Source('s-blank', 'Blank', '   '),
                Source('s-notitle', '', 'https://www.gov.cn/'),
            )),
        )
        r_official = failure.conservative(_ask('Do I need a visa?'), TurnState(), Route(intents.BY_KEY['entry_policy']),
                                          Draft(), (), dup_cards, recheck=lambda _: (), shows_cards=True)
        self.assertEqual(r_official.tier, 'official')
        self.assertEqual(r_official.text, failure.OFFICIAL_LEAD['en'] + '\n- NIA https://www.nia.gov.cn/en/\n- https://www.gov.cn/')
        self.assertEqual(r_official.cards, ())

        # 4. plain tier when no earlier tier qualifies (weather has no ask_card; policy without urls).
        r_weather = failure.conservative(_ask('Will it rain?'), state_safe, Route(intents.BY_KEY['weather']),
                                         Draft(), (), official_cards, recheck=lambda _: (), shows_cards=True)
        r_policy_no_url = failure.conservative(_ask('Visa?'), state_safe, Route(intents.BY_KEY['entry_policy']),
                                               Draft(), (), (), recheck=lambda _: (), shows_cards=True)
        self.assertEqual((r_weather.tier, r_weather.text), ('plain', failure.CONSERVATIVE['en']))
        self.assertEqual((r_policy_no_url.tier, r_policy_no_url.text), ('plain', failure.CONSERVATIVE['en']))

    def test_7_locale_fallback_consistency_and_high_risk_guard_3509(self):
        failure._validate()
        with mock.patch.dict(os.environ, {}, clear=True):
            for locale in (*EXTRA_LOCALES, 'de'):
                self.assertEqual(failure.conservative_text(_ask('Help', locale=locale)), failure.CONSERVATIVE['en'])
            self.assertEqual(failure.conservative_text(_ask('帮助', locale='zh')), failure.CONSERVATIVE['zh'])

        with mock.patch.dict(os.environ, ALL_7LANG_ENV, clear=True):
            for locale in EXTRA_LOCALES:
                # Low-risk ask_card localizes lead & gloss while locking card.zh to Chinese.
                req = _ask('How do I get to the Bund?', locale=locale)
                route = Route(intents.BY_KEY['city_transport'])
                res = failure.conservative(req, SHANGHAI, route, Draft(), (), (), recheck=lambda _: (), shows_cards=True)
                self.assertEqual(res.tier, 'ask_card')
                self.assertEqual(res.text, failure.ASK_LEAD_I18N[locale])
                self.assertEqual(res.cards[0].zh, failure.CARD_ZH['city_transport'])
                self.assertEqual(res.cards[0].gloss, failure.CARD_GLOSS_I18N[locale])

                # High-risk policy/fixed_safety routes fall back to reviewed 'en', never ai_draft.
                pol_req = _ask('Visa?', locale=locale)
                pol_card = FactCard('entry-rules', 'entry', 'Summary', (Source('s1', 'NIA', 'https://www.nia.gov.cn'),))
                pol_off = failure.conservative(pol_req, TurnState(), Route(intents.BY_KEY['entry_policy']),
                                               Draft(), (), (pol_card,), recheck=lambda _: ())
                self.assertTrue(pol_off.text.startswith(failure.OFFICIAL_LEAD['en']))
                self.assertNotIn(failure.OFFICIAL_LEAD_I18N[locale], pol_off.text)

                # Even if a high-risk route calls ask_card directly, gloss stays reviewed 'en'.
                with mock.patch.dict(failure.CARD_ZH, {'entry_policy': failure.CARD_ZH['general']}):
                    self.assertEqual(
                        failure.ask_card(pol_req, Route(intents.BY_KEY['entry_policy'])).gloss,
                        failure.CARD_GLOSS['en'],
                    )
                # Minimal stub routes lacking contract/channel fail closed to high-risk.
                class StubIntent:
                    key = 'city_transport'

                class StubRoute:
                    intent = StubIntent

                self.assertTrue(failure.is_high_risk_route(StubRoute))
                self.assertEqual(failure.ask_card(req, StubRoute).gloss, failure.CARD_GLOSS['en'])


class ToolErrorsRecoveryTest(unittest.TestCase):
    """(d) 4 tool-error classes (missing city, malformed JSON, tool exception, step limit) + dedup & budgets."""

    def test_four_tool_error_classes_never_void_turn_and_never_repeat_same_query(self):
        # 1. Missing confirmed city.
        wired_city = ports([_call('place_search', '{"keyword":"Bund"}'), 'Which city are you in?'], state=TurnState())
        res_city = handle_turn(_ask('How do I get to the Bund?'), wired_city)
        self.assertEqual(res_city.trace['outcome'], 'answered')
        self.assertEqual(wired_city.tools.calls, [])
        self.assertEqual(wired_city.model.requests[1].messages[-1]['content'], loop.NEEDS_CITY)

        # 2. Malformed JSON / non-object / NaN arguments.
        for raw in ('{cut off', '[]', 'null', '"str"', '{"page": NaN}'):
            with self.subTest(raw=raw):
                self.assertEqual(loop.malformed(_call('place_search', raw)), loop.BAD_ARGUMENTS)
        bad_round = ModelTurn(tool_calls=(
            _call('place_search', '{"keyword":"noodle', id='bad1'),
            _call('place_search', '{"page": NaN}', id='bad2'),
            _call('place_search', '{"keyword":"noodle","city":"310000"}', id='ok1'),
        ))
        wired_bad = ports([bad_round, 'I found a noodle place.'], state=SHANGHAI,
                          table={'place_search': ToolResult('{"places":[{"name":"Noodle"}]}')})
        res_bad = handle_turn(_ask('Find noodles nearby'), wired_bad)
        self.assertEqual(res_bad.trace['outcome'], 'answered')
        self.assertEqual([c.id for c in wired_bad.tools.calls], ['ok1'])
        tool_msgs = [m['content'] for m in wired_bad.model.requests[1].messages if m['role'] == 'tool']
        self.assertEqual(tool_msgs, [loop.BAD_ARGUMENTS, loop.BAD_ARGUMENTS, '{"places":[{"name":"Noodle"}]}'])

        # 3. Unknown tool + ToolFailed (empty/whitespace message) + blank ok=False result + no repeat after failure.
        def boom_whitespace(call, request, state):
            raise ToolFailed('   ')

        route_3 = Route(replace(intents.BY_KEY['weather'], step_limit=3))
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=route_3):
            wired_exc = ports([
                [_call('fake_tool', '{}', id='unk'), _call('weather', '', id='w1')],
                _call('weather', '{}', id='w2'),  # '' and '{}' canonicalize to the same lookup!
                'I could not confirm the forecast.',
            ], state=SHANGHAI, table={'weather': boom_whitespace})
            res_exc = handle_turn(_ask('Will it rain tomorrow?'), wired_exc)
        self.assertEqual(res_exc.trace['outcome'], 'answered')
        self.assertEqual(len(wired_exc.tools.calls), 1)
        first_msgs = [m['content'] for m in wired_exc.model.requests[1].messages if m['role'] == 'tool']
        self.assertIn('fake_tool', first_msgs[0])
        self.assertEqual(first_msgs[1], loop.TOOL_FAILED)
        self.assertEqual(wired_exc.model.requests[2].messages[-1]['content'], loop.FAILED_BEFORE)

        # Blank ToolResult(ok=False) also normalizes to TOOL_FAILED instead of an empty string.
        wired_blank = ports([_call('weather', '{}'), 'Forecast unavailable.'], state=SHANGHAI,
                            table={'weather': ToolResult('   ', ok=False)})
        handle_turn(_ask('Will it rain tomorrow?'), wired_blank)
        self.assertEqual(wired_blank.model.requests[1].messages[-1]['content'], loop.TOOL_FAILED)

        # 4. Step limit hit on final step returns actionable step_limit feedback and keeps prior evidence.
        wired_limit = ports([
            _call('weather', '{"start_date":"2026-12-22","end_date":"2026-12-22"}', id='w1'),
            _call('weather', '{"start_date":"2026-12-23","end_date":"2026-12-23"}', id='w2'),
            'Light rain on Dec 22; Dec 23 was not checked.',
        ], state=SHANGHAI, table={'weather': ToolResult('{"forecast":"light rain"}')})
        res_limit = handle_turn(_ask('Will it rain tomorrow?'), wired_limit)
        self.assertEqual(res_limit.trace['outcome'], 'answered_after_retry')
        self.assertEqual(len(wired_limit.tools.calls), 1)
        model_entries = [entry for entry in res_limit.trace['calls'] if entry['kind'] == 'model']
        self.assertTrue(model_entries[1]['step_limit'])
        self.assertEqual(model_entries[1]['draft_finish'], 'step_limit')
        self.assertIn('last step', wired_limit.model.requests[2].messages[-1]['content'])

    def test_budgets_max_calls_per_step_and_turn_remain_enforced(self):
        self.assertEqual((loop.MAX_CALLS_PER_STEP, loop.MAX_CALLS_PER_TURN), (4, 8))
        five_calls = tuple(_call('place_search', f'{{"keyword":"spot-{i}"}}', id=f'c{i}') for i in range(5))
        route_long = Route(replace(intents.GENERAL, step_limit=4))
        with mock.patch('cj_api.lio_harness.turn.route_intent', return_value=route_long):
            step0 = tuple(_call('place_search', f'{{"keyword":"a{i}"}}', id=f'a{i}') for i in range(4))
            step1 = tuple(_call('place_search', f'{{"keyword":"b{i}"}}', id=f'b{i}') for i in range(4))
            step2 = (_call('place_search', '{"keyword":"overflow"}', id='ov'),)
            wired = ports([step0, step1, step2, 'Done.'], state=SHANGHAI,
                          table={'place_search': ToolResult('{"places":[]}')})
            handle_turn(_ask('Find places'), wired)
        self.assertEqual(len(wired.tools.calls), 8)
        self.assertEqual(wired.model.requests[3].messages[-1]['content'], loop.TOO_MANY)

        wired_step = ports([five_calls, 'Done.'], state=SHANGHAI,
                           table={'place_search': ToolResult('{"places":[]}')})
        handle_turn(_ask('Find places'), wired_step)
        self.assertEqual(len(wired_step.tools.calls), 4)
        self.assertEqual(wired_step.model.requests[1].messages[-1]['content'], loop.TOO_MANY)


class DirectFailureMatrixTest(unittest.TestCase):
    """(e) 14-shape failure matrix + replay of all 14 #2647 direct-failure questions with zero crashes."""

    def test_fourteen_failure_shapes_never_crash_and_always_emit_safe_reply(self):
        internal_uuid = '3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c'
        shapes = (
            ('empty_stop', TurnState(), [ModelTurn('', finish='stop'), ModelTurn('', finish='stop')], {}),
            ('deepseek_reasoning_exhausted', TurnState(), [
                ModelTurn('', message={'role': 'assistant', 'content': '', 'reasoning_content': 'long thought'},
                          finish='stop', usage=Usage(500, 1200)),
                'You can pay with Alipay.',
            ], {}),
            ('deepseek_length_exhausted_tokens', TurnState(), [
                ModelTurn('', finish='length', usage=Usage(900, 1536)),
                ModelTurn('', finish='length', usage=Usage(900, 1536)),
            ], {}),
            ('length_empty_zero_tokens', TurnState(), [
                ModelTurn('', finish='length', usage=Usage(0, 0)),
                'Try taking metro line 2.',
            ], {}),
            ('truncated_partial_text', TurnState(), [
                ModelTurn('Take metro line 2, then', finish='length'),
                'Take metro line 2 to East Nanjing Road.',
            ], {}),
            ('bad_arguments_finish', TurnState(), [ModelTurn('', finish='bad_arguments'), 'Try cash or card.'], {}),
            ('content_filter_stop', SHANGHAI, [ModelTurn('', finish='content_filter')], {}),
            ('content_filter_last_step_with_tools', SHANGHAI, [
                _call('weather', '{}', id='c1'),
                ModelTurn('', tool_calls=(_call('weather', '{}', id='c2'),), finish='content_filter'),
            ], {'weather': ToolResult('{"forecast":"sunny"}')}),
            ('internal_id_leak', SHANGHAI, [f'Ref {internal_uuid}.', f'Ref {internal_uuid}.'], {}),
            ('unbacked_write_claim', TurnState(writes=(WriteStatus('trip_save', 'Day 1', 'failed'),)),
             ['I have saved your trip.', 'I have saved your trip.'], {}),
            ('tool_missing_city', TurnState(), [_call('place_search', '{"keyword":"Bund"}'), 'Which city are you in?'], {}),
            ('tool_malformed_json', SHANGHAI, [
                _call('place_search', '{"keyword":"Bund'),
                'Please verify the opening hours.',
            ], {}),
            ('tool_exception_and_unknown', SHANGHAI, [
                [_call('no_such_tool', '{}', id='u'), _call('weather', '{}', id='w')],
                'I could not check the weather.',
            ], {'weather': lambda c, r, s: (_ for _ in ()).throw(ToolFailed('timeout'))}),
            ('step_limit_on_last_step', SHANGHAI, [
                _call('weather', '{"start_date":"2026-12-22","end_date":"2026-12-22"}', id='w1'),
                _call('weather', '{"start_date":"2026-12-23","end_date":"2026-12-23"}', id='w2'),
                'Weather for Dec 22 is clear; Dec 23 not checked.',
            ], {'weather': ToolResult('{"forecast":"clear"}')}),
        )
        self.assertEqual(len(shapes), 14)
        for name, state, script, table in shapes:
            with self.subTest(shape=name):
                question = 'Will it rain tomorrow?' if 'weather' in table else 'How do I get to the Bund?'
                if name == 'unbacked_write_claim':
                    question = 'Is the museum open?'
                result = handle_turn(_ask(question), ports(script, state=state, table=table))
                self.assertTrue(result.handled)
                self.assertTrue(result.reply.text.strip(), name)
                for fn in ('non_empty', 'no_internal_ids'):
                    passed, detail = run_code_check({'fn': fn}, result.reply.text)
                    self.assertTrue(passed, (name, fn, detail))

    def test_all_14_issue_2647_direct_failures_replay_without_turn_crash(self):
        declined = {('ft-01', 's3', 't23'), ('ft-01', 's5', 't32'),
                    ('ft-02', 's2', 't14'), ('ft-04', 's2', 't09')}
        questions = list(direct_failures())
        self.assertEqual(len(questions), 14)
        for key, turn_data, history in questions:
            with self.subTest(question=key):
                malformed_call = host_call('visitor_fact', [], id='bad_args')
                lookup = host_call('visitor_fact', {'topic': 'payment'})
                repeat = host_call('visitor_fact', {'topic': 'payment'}, id='call_2')
                worker = Worker(
                    [[malformed_call, lookup], '', [repeat], 'Ref 3f2a9c1b-7d4e-4f6a-9b1c-2e3d4f5a6b7c.'],
                    tools_table={'tool.visitor_fact': ProviderUnknown('unavailable')},
                )
                trace = ListTrace()
                result = host_run(turn_data['user'], worker, Legacy(texts=history), locale=turn_data['locale'],
                                  memory_intent=memory_intent, trace=trace)
                if key in declined:
                    self.assertEqual([args[3] for args in result.legacy.executed], [turn_data['user']])
                    continue
                self.assertEqual(result.legacy.executed, [])
                record, = trace.records
                self.assertEqual((record['outcome'], len(record['attempts'])), ('conservative', 2))
                answer, = [value for kind, value in worker.events if kind == 'text_delta']
                self.assertTrue(answer.strip())
                self.assertEqual(worker.events[-1][0], 'completed')
                model_calls = [entry for entry in record['calls'] if entry['kind'] == 'model']
                self.assertEqual(model_calls[1]['empty_reason'], 'empty_answer')
                self.assertTrue(model_calls[2]['retry'])
                for fn in ('non_empty', 'no_internal_ids'):
                    passed, detail = run_code_check({'fn': fn}, answer)
                    self.assertTrue(passed, (key, fn, detail))


if __name__ == '__main__':
    unittest.main()
