"""Regression & negative-control tests for WP-06 RT-13 (#3653):
1. Unified `long_term_memory` gating across BOTH branches of `context.assemble` (and `task_text`),
   while preserving current `TripFile` and explicit `chat_safety` constraints.
2. `trace_redaction` stripping all `private=True` section plaintext (0/10 ordinary preference
   sentinel leakage in both model inputs and trace outputs).
"""
from __future__ import annotations

from datetime import date
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api.lio_harness import context as harness_context
from cj_api.lio_harness import handle_turn, safety_profile, switch, trace_redaction
from cj_api.lio_harness.data import (
    City,
    FileEntry,
    HistoryTurn,
    TravelerFile,
    TripFile,
    TurnRequest,
    TurnState,
)
from cj_api.lio_harness.intents import GENERAL
from cj_api.lio_harness.router import Route
from cj_api.lio_harness.testing import ports
from cj_api.lio_harness_host import slim_trace as host_slim_trace
from cj_api.lio_memory_prose import MemoryItem, render_memory_prose

TODAY = date(2026, 12, 26)
ORDINARY_SENTINELS = tuple(f'SECRET_TRAVELER_NOTE_ZXQ_ALPHA_{i:02d}' for i in range(10))


def _request(text: str = 'What should I pack for Shanghai?') -> TurnRequest:
    return TurnRequest(
        run_id='run-rt13',
        account='acct-rt13',
        message_id='msg-rt13',
        text=text,
        locale='en',
        today=TODAY,
    )


def _sourced_entry(key: str, text: str, *, origin: str = 'stated', safety: bool = False, source: str):
    return SimpleNamespace(key=key, text=text, origin=origin, safety=safety, source=source)


class TestRT13PrivacyDefense(unittest.TestCase):
    def test_zero_of_ten_sentinels_leak_in_model_inputs_and_traces_when_memory_not_granted_or_withheld(self) -> None:
        """Negative control: 10 ordinary preference sentinels -> 0/10 leakage in ModelPort AND trace outputs."""
        for status in ('not_granted', 'withheld', 'empty'):
            with self.subTest(memory=status):
                leaked_in_model = 0
                leaked_in_slim_trace = 0
                leaked_in_host_redacted_trace = 0
                for idx, sentinel in enumerate(ORDINARY_SENTINELS):
                    state = TurnState(
                        traveler=TravelerFile(entries=(
                            FileEntry(f'pref.secret_{idx}', sentinel, origin='stated', safety=False),
                            FileEntry('diet.allergy', f'peanut allergy {sentinel}', origin='stated', safety=True),
                        )),
                        trip=TripFile(saved=('Day 1: Arrive PVG, check in near The Bund',)),
                        memory=status,
                    )
                    captured_messages: list[str] = []
                    turn_ports = ports(['Pack light layers for Shanghai.'], state=state)
                    orig_complete = turn_ports.model.complete

                    def spy_complete(req, _orig=orig_complete, _buf=captured_messages):
                        _buf.append(json.dumps(list(req.messages), ensure_ascii=False))
                        return _orig(req)

                    turn_ports.model.complete = spy_complete
                    result = handle_turn(_request(), turn_ports)
                    self.assertTrue(result.handled)

                    model_blob = '\n'.join(captured_messages)
                    if sentinel in model_blob or f'pref.secret_{idx}' in model_blob:
                        leaked_in_model += 1

                    # Current TripFile is NOT long-term memory and must remain available!
                    self.assertIn('Arrive PVG', model_blob)

                    # Trace redaction via both `trace_redaction.slim_trace` and `redact_private_sections(host.slim_trace)`.
                    slim = trace_redaction.slim_trace(result.trace)
                    if sentinel in json.dumps(slim, ensure_ascii=False):
                        leaked_in_slim_trace += 1

                    host_then_redacted = trace_redaction.redact_private_sections(host_slim_trace(result.trace))
                    if sentinel in json.dumps(host_then_redacted, ensure_ascii=False):
                        leaked_in_host_redacted_trace += 1

                self.assertEqual(leaked_in_model, 0, f'memory={status} leaked {leaked_in_model}/10 to ModelPort')
                self.assertEqual(leaked_in_slim_trace, 0, f'memory={status} leaked {leaked_in_slim_trace}/10 to slim_trace')
                self.assertEqual(
                    leaked_in_host_redacted_trace, 0,
                    f'memory={status} leaked {leaked_in_host_redacted_trace}/10 to host+redacted trace',
                )

    def test_explicit_source_gating_across_both_assemble_branches(self) -> None:
        """Explicit `source='long_term_memory'` is gated in both branches; `source='chat_safety'` survives."""
        ltm_entry = _sourced_entry('pref.hotel', 'SECRET_LTM_PREF_99', source='long_term_memory')
        chat_safety_entry = _sourced_entry('diet.allergy', 'severe peanut allergy', safety=True, source='chat_safety')
        trip = TripFile(saved=('Day 1: Forbidden City',))
        route = Route(GENERAL, by='default')

        # Branch 1 (memory_prose=None): memory='not_granted', 'withheld', 'empty', and '' all block explicit long_term_memory.
        for status in ('not_granted', 'withheld', 'empty', ''):
            with self.subTest(branch='no_prose', memory=status):
                state = TurnState(
                    traveler=TravelerFile(entries=(ltm_entry, chat_safety_entry)),
                    trip=trip,
                    memory=status,
                )
                ctx = harness_context.assemble(_request(), state, route, tools=())
                wire = json.dumps(list(ctx.messages), ensure_ascii=False)
                self.assertNotIn('SECRET_LTM_PREF_99', wire)
                self.assertNotIn('pref.hotel', wire)
                self.assertIn('severe peanut allergy', wire)
                self.assertIn('Day 1: Forbidden City', wire)

        # Branch 1 with memory='given': explicit long_term_memory IS permitted.
        state_given = TurnState(
            traveler=TravelerFile(entries=(ltm_entry, chat_safety_entry)),
            trip=trip,
            memory='given',
        )
        ctx_given = harness_context.assemble(_request(), state_given, route, tools=())
        wire_given = json.dumps(list(ctx_given.messages), ensure_ascii=False)
        self.assertIn('SECRET_LTM_PREF_99', wire_given)
        self.assertIn('severe peanut allergy', wire_given)

        # Branch 2 (memory_prose is not None): disallowed or unknown memory states fail closed with ValueError.
        prose = render_memory_prose(
            [MemoryItem(source_id='m-1', slot='travel.pace', text='slow mornings', source_version=1)],
            today=TODAY,
            locale='en',
        )
        assert prose is not None
        for bad_status in ('not_granted', 'withheld', 'empty', 'unknown_status'):
            with self.subTest(branch='with_prose', memory=bad_status):
                bad_state = TurnState(
                    traveler=TravelerFile(entries=(ltm_entry,)),
                    trip=trip,
                    memory=bad_status,
                )
                with self.assertRaises(ValueError):
                    harness_context.assemble(_request(), bad_state, route, tools=(), memory_prose=prose)

        # Branch 2 with memory='' still blocks explicit `source='long_term_memory'` in TravelerFile.
        state_empty_grant = TurnState(
            traveler=TravelerFile(entries=(ltm_entry, chat_safety_entry)),
            trip=trip,
            memory='',
        )
        ctx_prose = harness_context.assemble(_request(), state_empty_grant, route, tools=(), memory_prose=prose)
        wire_prose = json.dumps(list(ctx_prose.messages), ensure_ascii=False)
        self.assertNotIn('SECRET_LTM_PREF_99', wire_prose)
        self.assertIn('severe peanut allergy', wire_prose)

    def test_slim_trace_strips_all_private_section_plaintext_for_ordinary_sentinels_0_of_10(self) -> None:
        """Even when memory='given' legitimately puts ordinary sentinels into private sections, trace_redaction leaks 0/10."""
        leaked_slim = 0
        leaked_placeholder = 0
        leaked_ctx_trace = 0
        leaked_sanitized = 0

        for idx, sentinel in enumerate(ORDINARY_SENTINELS):
            state = TurnState(
                traveler=TravelerFile(entries=(FileEntry(f'pref_{idx}', sentinel, origin='stated', safety=False),)),
                trip=TripFile(saved=(f'Stay at Boutique Hotel {sentinel}',)),
                earlier=f'Earlier summary mentioning {sentinel}',
                history=(HistoryTurn('traveler', f'My note is {sentinel}'),),
                city=City('上海', '310000'),
                memory='given',
            )
            route = Route(GENERAL, by='default')
            ctx = harness_context.assemble(_request(f'Question with {sentinel}'), state, route, tools=())

            # Context.trace_sections() strips private plaintext by default.
            ctx_sections = ctx.trace_sections()
            if sentinel in json.dumps(ctx_sections, ensure_ascii=False):
                leaked_ctx_trace += 1
            for sec in ctx_sections:
                if sec['private']:
                    self.assertNotIn('text', sec)
                    self.assertIsInstance(sec['chars'], int)
                    self.assertEqual(len(sec['sha256']), 64)
                else:
                    self.assertIn('text', sec)

            # Full turn trace passed through trace_redaction.slim_trace and sanitize_turn_trace.
            turn_ports = ports(['Enjoy your trip to Shanghai!'], state=state)
            result = handle_turn(_request(f'Question with {sentinel}'), turn_ports)
            # Confirm raw TurnResult.trace DID contain private section text before redaction (proving negative control is real!).
            self.assertIn(sentinel, json.dumps(result.trace['sections'], ensure_ascii=False))

            slim = trace_redaction.slim_trace(result.trace)
            if sentinel in json.dumps(slim, ensure_ascii=False):
                leaked_slim += 1

            slim_ph = trace_redaction.slim_trace(result.trace, include_placeholder=True)
            if sentinel in json.dumps(slim_ph, ensure_ascii=False):
                leaked_placeholder += 1
            for sec in slim_ph['sections']:
                if sec['private']:
                    self.assertEqual(sec['text'], trace_redaction.REDACTED_PRIVATE_PLACEHOLDER)

            sanitized = trace_redaction.sanitize_turn_trace(result.trace)
            if sentinel in json.dumps(sanitized, ensure_ascii=False):
                leaked_sanitized += 1

        self.assertEqual(leaked_ctx_trace, 0)
        self.assertEqual(leaked_slim, 0)
        self.assertEqual(leaked_placeholder, 0)
        self.assertEqual(leaked_sanitized, 0)

    def test_trace_redaction_fails_closed_when_private_flag_omitted_on_non_system_section(self) -> None:
        raw_trace = {
            'outcome': 'answered',
            'sections': [
                {'number': '1', 'name': 'system', 'text': 'PUBLIC_SYSTEM_PROMPT'},
                {'number': '3', 'name': 'traveler', 'text': 'SECRET_OMITTED_PRIVATE_FLAG'},
            ],
        }
        redacted = trace_redaction.redact_private_sections(raw_trace)
        self.assertEqual(redacted['sections'][0]['text'], 'PUBLIC_SYSTEM_PROMPT')
        self.assertFalse(redacted['sections'][0]['private'])
        self.assertTrue(redacted['sections'][1]['private'])
        self.assertNotIn('text', redacted['sections'][1])
        self.assertEqual(redacted['sections'][1]['chars'], len('SECRET_OMITTED_PRIVATE_FLAG'))
        self.assertEqual(len(redacted['sections'][1]['sha256']), 64)

    def test_p1_3_safety_profile_switch_on_blocks_long_term_memory_safety_entries_in_prompt_and_trace(self) -> None:
        """P1-3: With CJ_LIO_HARNESS_SAFETY_PROFILE=1, unauthorized traveler safety entries must NOT leak to prompt or trace."""
        with mock.patch.dict(os.environ, {switch.SAFETY_PROFILE: '1'}):
            for status in ('not_granted', 'withheld', 'empty'):
                with self.subTest(memory=status):
                    state = TurnState(
                        traveler=TravelerFile(entries=(
                            FileEntry('diet.allergy', 'severe peanut allergy', origin='stated', safety=True),
                            FileEntry('mobility', 'uses wheelchair, step-free only', origin='stated', safety=True),
                        )),
                        trip=TripFile(saved=('Day 1: Arrive Shanghai',)),
                        memory=status,
                    )
                    captured_messages: list[str] = []
                    turn_ports = ports(['Visit Yu Garden in the morning.'], state=state)
                    orig_complete = turn_ports.model.complete

                    def spy_complete(req, _orig=orig_complete, _buf=captured_messages):
                        _buf.append(json.dumps(list(req.messages), ensure_ascii=False))
                        return _orig(req)

                    turn_ports.model.complete = spy_complete
                    result = handle_turn(_request('What should I do in Shanghai?'), turn_ports)
                    self.assertTrue(result.handled)
                    # Zero leak into trace['safety_profile']!
                    self.assertEqual(result.trace.get('safety_profile', {}).get('keys'), [])
                    # Zero leak into model messages!
                    model_blob = '\n'.join(captured_messages).lower()
                    for forbidden in ('peanut', 'wheelchair', 'must observe', '花生', '轮椅', '必须满足'):
                        self.assertNotIn(forbidden, model_blob)

            # Defense-in-depth in context.assemble(): even a pre-populated unfiltered state.safety_profile is overridden!
            forged_profile = safety_profile.Profile(
                constraints=(safety_profile.Stated('peanut_allergy', 'file'),),
                unread_entries=1,
            )
            state_forged = TurnState(
                traveler=TravelerFile(entries=(FileEntry('diet.allergy', 'severe peanut allergy', safety=True),)),
                safety_profile=forged_profile,
                memory='not_granted',
            )
            ctx_forged = harness_context.assemble(_request('Any restaurant tips?'), state_forged, Route(GENERAL, by='default'), tools=())
            forged_wire = json.dumps(list(ctx_forged.messages), ensure_ascii=False).lower()
            self.assertNotIn('peanut', forged_wire)
            self.assertNotIn('must observe', forged_wire)
            self.assertNotIn('unread safety', forged_wire)

            # Positive control: current-turn safety statement & explicit chat_safety entry still work with memory='not_granted'!
            state_chat = TurnState(
                traveler=TravelerFile(entries=(
                    _sourced_entry('mobility', 'uses wheelchair', safety=True, source='chat_safety'),
                    _sourced_entry('diet.allergy', 'severe peanut allergy', safety=True, source='long_term_memory'),
                )),
                memory='not_granted',
            )
            result_chat = handle_turn(_request('Recommend an accessible museum in Shanghai'), ports(['Try Shanghai Museum East.'], state=state_chat))
            self.assertIn('wheelchair', result_chat.trace['safety_profile']['keys'])
            self.assertNotIn('peanut_allergy', result_chat.trace['safety_profile']['keys'])

    def test_p1_4_unknown_memory_status_fails_closed_in_assemble_branch_1_without_keyerror(self) -> None:
        """P1-4: Unrecognized state.memory in Branch 1 must fail closed (MEMORY_LINES['withheld']), never raise KeyError."""
        state = TurnState(
            traveler=TravelerFile(entries=(
                FileEntry('pref.secret', 'SECRET_UNKNOWN_STATUS_99', origin='stated', safety=False),
                FileEntry('diet.allergy', 'severe peanut allergy', origin='stated', safety=True),
            )),
            trip=TripFile(saved=('Day 1: West Lake',)),
            memory='corrupt_unknown_status',
        )
        ctx = harness_context.assemble(_request('Where should I walk?'), state, Route(GENERAL, by='default'), tools=())
        wire = json.dumps(list(ctx.messages), ensure_ascii=False)
        self.assertNotIn('SECRET_UNKNOWN_STATUS_99', wire)
        self.assertNotIn('peanut', wire.lower())
        self.assertIn('Day 1: West Lake', wire)
        self.assertIn(harness_context.MEMORY_LINES['withheld'], ctx.messages[-1]['content'])


if __name__ == '__main__':
    unittest.main()
