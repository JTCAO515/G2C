"""Regression tests for WP-06 RT-32 (#3653):
1. Native4RegisteredExit registers the 3 zero-network local KB tools (`tool.search_domain_kb`,
   `tool.lookup_local_place`, `tool.lookup_audio_guide`) with `'local'` provider & 8192 output cap.
2. Capability intersection (`supported_tool_names`, `filter_tool_definitions`, `loop.gated`,
   `loop.run_loop`) prevents unsupported tools from ever reaching `Native4RegisteredExit` and
   eliminates `BudgetUnknown`.
3. `loop.run_loop` explicitly reserves steps for final synthesis (`allow_tools=False`) and
   memory extraction (`MEMORY_EXTRACTION_RESERVE=1`) under `NATIVE4_MODEL_CALLS=6`, eliminating
   the `4*2 + 1 = 9 > 6` overrun.
"""
from __future__ import annotations

from datetime import date
import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from cj_api.lio_harness import context as harness_context
from cj_api.lio_harness import intents, loop, switch, tools as harness_tools
from cj_api.lio_harness.data import (
    City,
    ModelTurn,
    ToolCall,
    ToolResult,
    TurnRequest,
    TurnState,
    Usage,
)
from cj_api.lio_harness.ports import Ports
from cj_api.lio_harness.router import Route
from cj_usage.core import (
    Command,
    Config,
    LedgerV2,
    Meter,
    NATIVE4_MODEL_CALLS,
    NATIVE4_PROFILE,
    NATIVE4_TOOL_OUTPUT,
    Receipt,
)
from cj_usage.metered_exit import BudgetUnknown
from cj_usage.registered_exit import (
    InvocationInput,
    Native4RegisteredExit,
    RegisteredExit,
    Registration,
)

TODAY = date(2026, 12, 26)


class _InMemoryRepo:
    def __init__(self) -> None:
        self.ledger = LedgerV2()

    def transaction(self):
        from contextlib import contextmanager

        @contextmanager
        def _tx():
            yield self.ledger

        return _tx()


def _dummy_tool_registration() -> Registration:
    return Registration('tool', lambda arg: InvocationInput(b'{}', lambda: (lambda: iter(['{}']))))


def _dummy_model_registration() -> Registration:
    return Registration('model', lambda arg: InvocationInput(b'{}', lambda: (lambda: iter(['ok']))))


def _dummy_memory_registration() -> Registration:
    return Registration('memory', lambda arg: InvocationInput(b'{}', lambda: (lambda: iter(['{}']))))


def _build_native4_exit(*, include_all_tools: bool = True) -> Native4RegisteredExit:
    cfg = Config('provider_call', 800, 0, 1000, 24, 12, 65536, 600)
    repo = _InMemoryRepo()
    regs = {
        'model.tool_turn': _dummy_model_registration(),
        'memory.lio_extract.1': _dummy_memory_registration(),
        'tool.lio_city.1': _dummy_tool_registration(),
        'tool.lio_poi2.1': _dummy_tool_registration(),
        'tool.lio_route.1': _dummy_tool_registration(),
        'tool.visitor_fact': _dummy_tool_registration(),
        'tool.search_domain_kb': _dummy_tool_registration(),
        'tool.lookup_local_place': _dummy_tool_registration(),
        'tool.lookup_audio_guide': _dummy_tool_registration(),
    }
    if include_all_tools:
        regs.update({
            'tool.place': _dummy_tool_registration(),
            'tool.weather': _dummy_tool_registration(),
            'tool.fact': _dummy_tool_registration(),
            'tool.currency.1': _dummy_tool_registration(),
            'tool.lookup_fact': _dummy_tool_registration(),
            'tool.transit.1': _dummy_tool_registration(),
        })
    return Native4RegisteredExit(
        cfg,
        lambda binding, account: Meter(repo, cfg, lambda: 100, run_profile=NATIVE4_PROFILE),
        clock=lambda: 100,
        output_limits={'model': 12000, 'tool': 48000, 'memory': 1000},
        environment='local',
        registrations=regs,
    )


def _build_legacy_exit() -> RegisteredExit:
    cfg = Config('provider_call', 800, 0, 1000, 24, 12, 65536, 600)
    repo = _InMemoryRepo()
    regs = {
        'model.tool_turn': _dummy_model_registration(),
        'memory.lio_extract.1': _dummy_memory_registration(),
        'tool.place': _dummy_tool_registration(),
        'tool.weather': _dummy_tool_registration(),
        'tool.fact': _dummy_tool_registration(),
        'tool.visitor_fact': _dummy_tool_registration(),
        'tool.search_domain_kb': _dummy_tool_registration(),
        'tool.lookup_local_place': _dummy_tool_registration(),
        'tool.lookup_audio_guide': _dummy_tool_registration(),
    }
    return RegisteredExit(
        cfg,
        lambda binding, account: Meter(repo, cfg, lambda: 100),
        clock=lambda: 100,
        output_limits={'model': 12000, 'tool': 48000, 'memory': 1000},
        environment='local',
        registrations=regs,
    )


class TestRT32Native4ExitAndLoopBudget(unittest.TestCase):
    def test_native4_exit_accepts_3_local_kb_tools_and_caps_output_at_8192(self) -> None:
        n4 = _build_native4_exit()
        self.assertEqual(n4.output_limits['tool'], NATIVE4_TOOL_OUTPUT)
        self.assertEqual(n4.MODEL_CALL_LIMIT, NATIVE4_MODEL_CALLS)
        self.assertEqual(n4.MEMORY_EXTRACTION_RESERVE, 1)

        for reg_id in ('tool.search_domain_kb', 'tool.lookup_local_place', 'tool.lookup_audio_guide'):
            with self.subTest(reg_id=reg_id):
                self.assertEqual(n4._provider_kind(reg_id, n4.registrations[reg_id]), 'local')
                self.assertTrue(n4.supports_registration(reg_id))
                self.assertTrue(n4.supports_tool(reg_id))
                self.assertEqual(n4.TOOL_OUTPUT_LIMITS[reg_id], NATIVE4_TOOL_OUTPUT)

        # Unregistered native4 tools remain cleanly rejected with BudgetUnknown and reported unsupported.
        for bad_reg in ('tool.place', 'tool.weather', 'tool.fact', 'tool.currency.1', 'tool.lookup_fact', 'tool.transit.1'):
            with self.subTest(bad_reg=bad_reg):
                self.assertFalse(n4.supports_registration(bad_reg))
                self.assertFalse(n4.supports_tool(bad_reg))
                with self.assertRaisesRegex(BudgetUnknown, 'native4 tool provider is not registered'):
                    n4._provider_kind(bad_reg, n4.registrations[bad_reg])

    def test_capability_intersection_filters_tools_for_native4_and_prevents_budget_unknown(self) -> None:
        n4 = _build_native4_exit()
        all_defs = (
            harness_tools.TOOLS
            + harness_tools.OPTIONAL_TOOLS
            + harness_tools.F3_TOOLS
            + harness_tools.TRANSIT_TOOLS
            + harness_tools.KB_TOOLS
        )
        supported = n4.supported_tool_names()
        self.assertEqual(
            supported,
            frozenset(('visitor_fact', 'search_domain_kb', 'lookup_local_place', 'lookup_audio_guide')),
        )
        filtered = n4.filter_tool_definitions(all_defs)
        filtered_names = tuple(d['function']['name'] for d in filtered)
        self.assertEqual(
            filtered_names,
            ('visitor_fact', 'ask_user', 'make_show_card', 'search_domain_kb', 'lookup_local_place', 'lookup_audio_guide'),
        )

        # Wire Native4RegisteredExit into run_loop via worker.budget_exit (no host modification needed).
        seen_model_tools: list[tuple[str, ...]] = []
        dispatched_tools: list[str] = []

        class _ScriptedModel:
            def __init__(self) -> None:
                self.step = 0

            def complete(self, req):
                seen_model_tools.append(tuple(t['function']['name'] for t in req.tools))
                self.step += 1
                if self.step == 1:
                    # Misbehaving model attempts an unsupported tool (`weather`) + a supported KB tool (`search_domain_kb`).
                    return ModelTurn(
                        tool_calls=(
                            ToolCall('c1', 'weather', json.dumps({'start_date': '2026-12-26', 'end_date': '2026-12-26'})),
                            ToolCall('c2', 'search_domain_kb', json.dumps({'query': 'Alipay foreign card'})),
                        ),
                        usage=Usage(100, 20),
                    )
                return ModelTurn(text='You can link an international Visa/Mastercard to Alipay.', usage=Usage(120, 30))

        class _Native4ToolPort:
            def __init__(self) -> None:
                self.run = SimpleNamespace(worker=SimpleNamespace(budget_exit=n4))

            def definitions(self):
                return all_defs

            def call(self, call, request, state):
                dispatched_tools.append(call.name)
                if call.name == 'weather':
                    raise BudgetUnknown('native4 tool provider is not registered')
                return ToolResult(json.dumps({'status': 'ok', 'entries': [{'title': 'Alipay guide'}]}))

        request = TurnRequest('r-n4', 'acct-n4', 'm-n4', 'Can I pay with Alipay in Shanghai?', 'en', TODAY)
        state = TurnState(city=City('上海', '310000'))
        route = Route(intents.BY_KEY['payment'], by='rule')
        ctx = harness_context.assemble(request, state, route, all_defs)
        turn_ports = Ports(state=None, model=_ScriptedModel(), tools=_Native4ToolPort())

        with mock.patch.dict(os.environ, {switch.KB_TOOLS: '1', switch.CURRENCY: '1', switch.F3_TOOLS: '1'}):
            calls: list[dict] = []
            draft = loop.run_loop(ctx, route, turn_ports, request, state, calls=calls)

        # Model only ever received Native4-supported tool schemas.
        self.assertTrue(seen_model_tools)
        for names in seen_model_tools:
            self.assertNotIn('weather', names)
            self.assertNotIn('place_search', names)
            self.assertNotIn('convert_currency', names)
            self.assertIn('search_domain_kb', names)
        # Unsupported `weather` call was withheld by loop.gated before touching Native4RegisteredExit (zero BudgetUnknown!).
        self.assertEqual(dispatched_tools, ['search_domain_kb'])
        weather_trace = next(c for c in calls if c['kind'] == 'tool' and c['name'] == 'weather')
        self.assertTrue(weather_trace['withheld'])
        self.assertFalse(weather_trace['ok'])
        self.assertIn('Alipay', draft.text)

    def test_native4_step_reservation_guarantees_final_synthesis_and_memory_slot_within_6_calls(self) -> None:
        """Under Native4 (NATIVE4_MODEL_CALLS=6), 4-step intent + retry + memory extraction NEVER exceeds 6 calls."""
        cfg = Config('provider_call', 800, 0, 1000, 24, 12, 65536, 600)
        repo = _InMemoryRepo()
        meter = Meter(repo, cfg, lambda: 100, run_profile=NATIVE4_PROFILE)
        n4 = _build_native4_exit()

        outbound_model_calls: list[tuple[int, bool]] = []
        attempt_counter = [0]

        class _AggressiveToolModel:
            def __init__(self) -> None:
                self.run = SimpleNamespace(worker=SimpleNamespace(budget_exit=n4), model_calls=0)

            def complete(self, req):
                idx = len(outbound_model_calls)
                # Meter every model call against the real Native4 Meter to prove zero BudgetExceeded!
                cmd = Command(f'm-{idx}', f'op-m-{idx}', 'run-n4-cap', 'model', 'a' * 64, 1, 12000)
                meter.reserve(cmd)
                meter.claim(f'm-{idx}')
                meter.settle(Receipt(f'm-{idx}', f'rec-m-{idx}', 'provider_call', 1, 100))
                self.run.model_calls += 1
                outbound_model_calls.append((req.step, req.allow_tools))
                if req.allow_tools:
                    # Keep asking for a fresh KB lookup on every tool-enabled step.
                    return ModelTurn(
                        tool_calls=(ToolCall(f'tc-{idx}', 'search_domain_kb', json.dumps({'query': f'metro tip {idx}'})),),
                        usage=Usage(100, 20),
                    )
                attempt_counter[0] += 1
                return ModelTurn(text=f'Synthesized final answer #{attempt_counter[0]}', usage=Usage(150, 40))

        class _KBToolPort:
            def __init__(self) -> None:
                self.run = SimpleNamespace(worker=SimpleNamespace(budget_exit=n4))

            def definitions(self):
                return harness_tools.KB_TOOLS

            def call(self, call, request, state):
                return ToolResult(json.dumps({'status': 'ok', 'entries': [{'title': call.arguments}]}))

        request = TurnRequest('run-n4-cap', 'acct-n4', 'm-cap', 'How do I take the metro from PVG to the Bund?', 'en', TODAY)
        state = TurnState(city=City('上海', '310000'))
        # city_transport has step_limit=4; without reservation, 4*2 + 1 = 9 > 6!
        route = Route(intents.BY_KEY['city_transport'], by='rule')
        self.assertEqual(route.intent.step_limit, 4)
        ctx = harness_context.assemble(request, state, route, harness_tools.KB_TOOLS)
        model_port = _AggressiveToolModel()
        turn_ports = Ports(state=None, model=model_port, tools=_KBToolPort())
        calls: list[dict] = []
        ran: list = []
        failed: list = []
        found: list = []

        with mock.patch.dict(os.environ, {switch.KB_TOOLS: '1'}):
            # Attempt 0: 3 tool steps (allow_tools=True) + 1 final synthesis step (allow_tools=False) = 4 model calls.
            draft0 = loop.run_loop(ctx, route, turn_ports, request, state, calls=calls, ran=ran, failed=failed, found=found)
            self.assertEqual(draft0.steps, 4)
            self.assertEqual(draft0.text, 'Synthesized final answer #1')
            self.assertEqual([allow for _, allow in outbound_model_calls], [True, True, True, False])

            # Attempt 1 (retry after verify failure): only 1 call left before the reserved memory slot!
            # Loop MUST cap effective_step_limit=1 and force allow_tools=False immediately for final synthesis.
            retry_ctx = ctx.with_feedback(draft0, 'Fix citation.')
            draft1 = loop.run_loop(retry_ctx, route, turn_ports, request, state, calls=calls, ran=ran, failed=failed, found=found)
            self.assertEqual(draft1.steps, 1)
            self.assertEqual(draft1.text, 'Synthesized final answer #2')
            self.assertEqual(len(outbound_model_calls), 5)
            self.assertFalse(outbound_model_calls[4][1])  # allow_tools=False on retry final synthesis!
            retry_entry = [c for c in calls if c['kind'] == 'model'][-1]
            self.assertTrue(retry_entry.get('budget_capped'))
            self.assertEqual(retry_entry.get('reserved_memory_calls'), 1)

            # A hypothetical 3rd loop invocation sees 0 remaining answer calls -> ZERO outbound calls!
            draft2 = loop.run_loop(retry_ctx, route, turn_ports, request, state, calls=calls, ran=ran, failed=failed, found=found)
            self.assertEqual(draft2.steps, 0)
            self.assertEqual(draft2.finish, 'budget_exhausted')
            self.assertEqual(len(outbound_model_calls), 5)

        # Now post-turn memory extraction (`memory.lio_extract.1`) runs as call #6 on the real Native4 Meter -> SUCCEEDS!
        mem_cmd = Command('mem-1', 'op-mem-1', 'run-n4-cap', 'memory', 'b' * 64, 1, 1000)
        meter.reserve(mem_cmd)
        meter.claim('mem-1')
        meter.settle(Receipt('mem-1', 'rec-mem-1', 'provider_call', 1, 50))
        self.assertEqual(Meter.exposure(repo.ledger), NATIVE4_MODEL_CALLS)

    def test_legacy_exit_without_model_call_cap_keeps_existing_step_behavior(self) -> None:
        legacy = _build_legacy_exit()
        self.assertIsNone(legacy.MODEL_CALL_LIMIT)
        self.assertEqual(legacy.MEMORY_EXTRACTION_RESERVE, 0)
        ports_obj = SimpleNamespace(
            tools=SimpleNamespace(run=SimpleNamespace(worker=SimpleNamespace(budget_exit=legacy))),
            model=SimpleNamespace(),
        )
        self.assertEqual(loop.resolve_model_call_budget(ports_obj), (None, 0))
        self.assertIn('place_search', legacy.supported_tool_names())
        self.assertIn('search_domain_kb', legacy.supported_tool_names())


if __name__ == '__main__':
    unittest.main()
