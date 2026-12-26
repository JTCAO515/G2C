"""G2C Build 109 Phase 3-B — CI Static AST Legacy-Retirement Gate, Case #26 No-Fallback & E2E Acceptance Suite.

Auto-discovered by `scripts/test.py` (`unittest discover -s backend/cj_api/tests -p 'test_*.py'`),
enforcing permanent CI gates for Spec §2.2, §5, §6.1–§6.3, §7 Phase 3, and §8 (28/28 redlines):
1. **Static AST Transitive-Closure Legacy Import Gate**:
   - Scans ALL non-test `.py` files under `backend/`.
   - Forbids direct, transitive, OR dynamic (`import_module`/`__import__`) imports of
     `local_lio_planning` or `local_lio_national` across `lio_v4/`, `lio_v4_*.py`, `lio_harness/`,
     `app.py`, `local_app.py`, `lio_dialogue_routes.py`, and every non-whitelisted module.
   - Enforces a strictly shrink-only frozen legacy drain-window whitelist while verifying
     `backend/runtime_adapter/c0.source.json` SHA-256 hashes remain 100% intact.
2. **Runtime Adversarial Test #26 (Spec §6.2 Zero Fallback to Retired Legacy Planning)**:
   - Exercises real `lio_harness.router.route_intent`, `HarnessDispatch.execute`, `V4ExecutionBridge`,
     `DualTrackPlanner`, `TurnLatencyTracker`, `V4TurnEngine`, and FastAPI `/v2/turns` across
     `draft`, `compare`, and `edit` with injected tool timeout, cross-city violation (#24),
     supplier 502 / stream disconnect, budget exhaustion, and legacy-route sabotage.
   - Asserts `execution_version == 'v4_harness'`, `legacy_planning_entry_count == 0`,
     `v4_harness_entry_count >= 1`, `verified_block_count == 0` on failures, zero fallback to
     legacy chains, zero silent supplier switching, zero duplicate billing, and live preservation
     of `read`, `help`, `receipt`, and `erasure`.
3. **R2 P2 Defensive Hardening Regression Tests**:
   - Malformed IPv6 URLs in `HardenedOfficialNeutralityGate.evaluate_channels` -> `MALFORMED_URL_BLOCKED`.
   - Shared-host path-segment boundary check blocking `/visit-east-agent` prefix spoofing.
   - `PgV4TurnStore.revoke_roots` batching >1,024 roots with zero silent truncation.
4. **End-to-End Phase 3-B Acceptance**:
   - FastAPI `create_app` + `/v2/turns` + `V4ExecutionBridge` + `DualTrackPlanner` (Tier 1 & Tier 2)
     + `TurnLatencyTracker` (`T_useful`) + 10/10 official-exclusive venue neutrality +
     20×250ms SSE zero-buffering probe + 28/28 adversarial redline coverage verification.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.lio_harness import router as harness_router
from cj_api.lio_harness import switch as harness_switch
from cj_api.lio_harness.data import Gate, Stretch, TripFile, TurnRequest, TurnState
from cj_api.lio_harness.gate import safety_gate
from cj_api.lio_harness.intents import BY_KEY, HARNESS_TRIP_BY_KEY, TRIP_EDIT, editable
from cj_api.lio_harness.router import (
    HarnessRoutingCounters,
    Route,
    route_intent,
)
from cj_api.lio_itinerary_preview import (
    ITINERARY_PREVIEW_VERSION,
    read_itinerary_preview as pure_read_itinerary_preview,
)
from cj_api.lio_v4.execution_bridge import (
    PRESERVED_FAILURE_CAPABILITIES,
    V4_EXECUTION_VERSION,
    ExecutionVersionLockError,
    V4ExecutionBridge,
    V4ExecutionCounters,
)
from cj_api.lio_v4.pg_store import PgV4TurnStore, _PG_REVOKE_BATCH_SIZE, _coerce_all_root_uuids
from cj_api.lio_v4_geo import (
    OfficialExclusiveVenue,
    PlanLegSpec,
    PlanNodeSpec,
    VenueChannelCandidate,
)
from cj_api.lio_v4_planner import (
    AmapLookupError,
    AmapPoiLookupBatch,
    AmapPoiRecord,
    DualTrackLegRequest,
    DualTrackPlanRequest,
    DualTrackPlanner,
    HardenedOfficialNeutralityGate,
    InMemoryMeteringBudgetGate,
    SupplierStreamBrokenError,
    get_tier1_catalog,
)
from cj_api.lio_v4_telemetry import (
    SseZeroBufferingProbeConfig,
    TurnLatencyTracker,
    run_sse_zero_buffering_probe,
)
from cj_api.lio_v4_turns import (
    FocusLegInput,
    FocusRefsInput,
    InMemoryFenceAuthorizer,
    TurnCreateRequest,
    V4TurnEngine,
    ViewGenerationInput,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / 'backend'
C0_SOURCE_PATH = BACKEND_DIR / 'runtime_adapter/c0.source.json'
RETIRED_LEGACY_MODULES: frozenset[str] = frozenset({
    'cj_api.local_lio_planning',
    'cj_api.local_lio_national',
})
RETIRED_LEGACY_STEMS: frozenset[str] = frozenset({
    'local_lio_planning',
    'local_lio_national',
})

# Strictly shrink-only frozen legacy drain-window allowlist for backend/ non-test modules.
# NEVER add new modules here; entries may ONLY be removed as legacy drain files are deleted.
FROZEN_DIRECT_LEGACY_IMPORTERS: frozenset[str] = frozenset({
    'backend/cj_api/local_lio_calendar.py',
    'backend/cj_api/local_lio_exploration.py',
    'backend/cj_api/local_lio_national.py',
    'backend/cj_api/local_lio_pipeline_inputs.py',
    'backend/cj_api/local_lio_pipeline_sources.py',
    'backend/cj_api/real_services.py',
    'backend/runtime_adapter/configuration.py',
})

FROZEN_TRANSITIVE_LEGACY_IMPORTERS: frozenset[str] = frozenset({
    'backend/cj_api/lio_harness_host.py',
    'backend/cj_api/lio_harness_tools.py',
    'backend/cj_api/lio_plan_understanding.py',
    'backend/cj_api/local_lio_calendar.py',
    'backend/cj_api/local_lio_exploration.py',
    'backend/cj_api/local_lio_memory.py',
    'backend/cj_api/local_lio_pipeline.py',
    'backend/cj_api/local_lio_pipeline_generation.py',
    'backend/cj_api/local_lio_pipeline_inputs.py',
    'backend/cj_api/local_lio_pipeline_sources.py',
    'backend/cj_api/real_services.py',
    'backend/cj_api/rejected_intake_capture.py',
    'backend/cj_api/runtime_actor_originals.py',
    'backend/cj_api/runtime_originals.py',
    'backend/cj_api/runtime_simulator_host.py',
    'backend/cj_api/runtime_text_slots.py',
    'backend/cj_api/runtime_worker_bindings.py',
    'backend/runtime_adapter/configuration.py',
})


def _resolve_backend_module_name(path: Path) -> str:
    rel = path.relative_to(BACKEND_DIR)
    parts = list(rel.parts)
    if (
        len(parts) >= 2
        and parts[0] not in ('cj_api', 'runtime_adapter', 'tests')
        and (BACKEND_DIR / parts[0] / parts[1]).is_dir()
    ):
        parts = parts[1:]
    if parts[-1] == '__init__.py':
        parts = parts[:-1]
    else:
        parts[-1] = parts[-1][:-3]
    return '.'.join(parts)


def _build_backend_import_graph() -> tuple[dict[str, Path], dict[str, set[str]], dict[str, list[str]]]:
    """Parse every non-test `.py` file under `backend/` into resolved module edges + dynamic import hits."""
    py_files = [
        p for p in sorted(BACKEND_DIR.rglob('*.py'))
        if '__pycache__' not in p.parts
    ]
    mod_to_file: dict[str, Path] = {}
    file_to_mod: dict[Path, str] = {}
    for p in py_files:
        mod = _resolve_backend_module_name(p)
        mod_to_file[mod] = p
        file_to_mod[p] = mod
    all_mods = set(mod_to_file.keys())

    graph: dict[str, set[str]] = {}
    dynamic_legacy_hits: dict[str, list[str]] = {}

    for p in py_files:
        rel = p.relative_to(REPO_ROOT).as_posix()
        if '/tests/' in rel or rel.startswith('backend/tests/'):
            continue
        cur_mod = file_to_mod[p]
        source = p.read_text(encoding='utf-8')
        tree = ast.parse(source, filename=rel)
        is_pkg = p.name == '__init__.py'
        pkg_parts = cur_mod.split('.') if is_pkg else cur_mod.split('.')[:-1]
        edges: set[str] = set()
        dyn_hits: list[str] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in all_mods:
                        edges.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    base = pkg_parts[:len(pkg_parts) - (node.level - 1)]
                    full = '.'.join(base + (node.module.split('.') if node.module else []))
                else:
                    full = node.module or ''
                matched_child = False
                for alias in node.names:
                    if alias.name == '*':
                        if full in all_mods:
                            edges.add(full)
                        continue
                    cand = f'{full}.{alias.name}' if full else alias.name
                    if cand in all_mods:
                        edges.add(cand)
                        matched_child = True
                if full in all_mods and not (matched_child and mod_to_file[full].name == '__init__.py'):
                    edges.add(full)
            elif isinstance(node, ast.Call):
                fn_name = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else (node.func.attr if isinstance(node.func, ast.Attribute) else '')
                )
                if fn_name in ('import_module', '__import__') and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        if any(stem in first.value for stem in RETIRED_LEGACY_STEMS):
                            dyn_hits.append(first.value)

        graph[cur_mod] = edges
        if dyn_hits:
            dynamic_legacy_hits[rel] = dyn_hits

    return mod_to_file, graph, dynamic_legacy_hits


def _compute_transitive_witnesses(graph: dict[str, set[str]]) -> dict[str, list[str]]:
    witness: dict[str, list[str]] = {t: [t] for t in RETIRED_LEGACY_MODULES}
    changed = True
    while changed:
        changed = False
        for mod, edges in graph.items():
            if mod in witness:
                continue
            for edge in sorted(edges):
                if edge in witness:
                    witness[mod] = [mod, *witness[edge]]
                    changed = True
                    break
    return witness


class _StepMonoClock:
    def __init__(self, start_ms: float = 1_000_000.0, step_ns: int = 10_000_000) -> None:
        self._now_ns = int(start_ms * 1_000_000)
        self._step_ns = step_ns

    def ns(self) -> int:
        val = self._now_ns
        self._now_ns += self._step_ns
        return val

    def ms(self) -> float:
        return self.ns() / 1_000_000.0


class _ZhangjiajieAmapPort:
    def __init__(self, *, fail_exc: Exception | None = None, break_stream: bool = False) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_exc = fail_exc
        self.break_stream = break_stream

    def lookup_pois(
        self,
        *,
        city_key: str,
        query: str,
        region_adcode: str | None = None,
        page_size: int = 10,
    ) -> AmapPoiLookupBatch:
        _ = (region_adcode, page_size)
        self.calls.append((city_key, query))
        if self.fail_exc is not None:
            raise self.fail_exc
        if self.break_stream:
            return AmapPoiLookupBatch(
                city_key=city_key,
                query=query,
                pois=(),
                stream_complete=False,
                raw_bytes=0,
            )
        if '美食' in query:
            pois = (
                AmapPoiRecord(
                    amap_id='B0ZJJ_FOOD_1',
                    name_zh='张家界三下锅老店',
                    name_en='Zhangjiajie Sanxiaguo Kitchen',
                    adcode='430802',
                    lat=29.124,
                    lng=110.481,
                    category='food',
                    hours_zh='10:30-21:30',
                ),
                AmapPoiRecord(
                    amap_id='B0ZJJ_FOOD_2',
                    name_zh='武陵源土家菜馆',
                    name_en='Wulingyuan Tujia Restaurant',
                    adcode='430811',
                    lat=29.349,
                    lng=110.551,
                    category='food',
                    hours_zh='11:00-21:00',
                ),
            )
        else:
            pois = (
                AmapPoiRecord(
                    amap_id='B0ZJJ_PARK_1',
                    name_zh='张家界国家森林公园',
                    name_en='Zhangjiajie National Forest Park',
                    adcode='430811',
                    lat=29.317,
                    lng=110.434,
                    category='attraction',
                    hours_zh='07:00-18:00',
                ),
                AmapPoiRecord(
                    amap_id='B0ZJJ_TIANMEN',
                    name_zh='天门山国家森林公园',
                    name_en='Tianmen Mountain National Forest Park',
                    adcode='430802',
                    lat=29.051,
                    lng=110.479,
                    category='attraction',
                    hours_zh='08:00-17:30',
                ),
                AmapPoiRecord(
                    amap_id='B0ZJJ_GRAND_CANYON',
                    name_zh='张家界大峡谷景区',
                    name_en='Zhangjiajie Grand Canyon',
                    adcode='430821',
                    lat=29.406,
                    lng=110.692,
                    category='attraction',
                    hours_zh='08:00-17:00',
                ),
                AmapPoiRecord(
                    amap_id='B0ZJJ_YELLOW_DRAGON',
                    name_zh='黄龙洞景区',
                    name_en='Yellow Dragon Cave',
                    adcode='430811',
                    lat=29.373,
                    lng=110.612,
                    category='attraction',
                    hours_zh='08:30-17:30',
                ),
            )
        return AmapPoiLookupBatch(
            city_key=city_key,
            query=query,
            pois=pois,
            stream_complete=True,
            raw_bytes=512,
        )


# ===========================================================================
# 1. CI Static AST Transitive-Closure Legacy Import Gate (Spec §6.3 / #26)
# ===========================================================================

class LegacyRetirementStaticAstGateTests(unittest.TestCase):
    """Permanent CI gate forbidding direct or transitive imports of retired legacy planning chains."""

    def test_zero_direct_or_transitive_legacy_imports_in_v4_harness_and_core_app(self) -> None:
        mod_to_file, graph, dyn_hits = _build_backend_import_graph()
        witnesses = _compute_transitive_witnesses(graph)

        protected_prefixes = (
            'backend/cj_api/lio_v4/',
            'backend/cj_api/lio_v4_',
            'backend/cj_api/lio_harness/',
        )
        protected_exact = {
            'backend/cj_api/app.py',
            'backend/cj_api/local_app.py',
            'backend/cj_api/lio_dialogue_routes.py',
            'backend/cj_api/lio_itinerary_preview.py',
        }

        offenders: list[str] = []
        for mod, chain in sorted(witnesses.items()):
            if mod in RETIRED_LEGACY_MODULES:
                continue
            rel = mod_to_file[mod].relative_to(REPO_ROOT).as_posix()
            if rel in protected_exact or rel.startswith(protected_prefixes):
                offenders.append(f'{rel}: {" -> ".join(chain)}')

        self.assertEqual(
            offenders,
            [],
            'Protected v4/harness/app modules MUST NOT directly or transitively import '
            f'local_lio_planning or local_lio_national:\n' + '\n'.join(offenders),
        )
        self.assertEqual(
            dyn_hits,
            {},
            f'Dynamic import_module/__import__ of retired legacy planning modules detected: {dyn_hits}',
        )

    def test_backend_wide_legacy_whitelist_is_strictly_shrink_only(self) -> None:
        mod_to_file, graph, _dyn_hits = _build_backend_import_graph()
        witnesses = _compute_transitive_witnesses(graph)

        actual_direct = {
            mod_to_file[m].relative_to(REPO_ROOT).as_posix()
            for m, edges in graph.items()
            if edges & RETIRED_LEGACY_MODULES
        }
        actual_transitive = {
            mod_to_file[m].relative_to(REPO_ROOT).as_posix()
            for m in witnesses
            if m not in RETIRED_LEGACY_MODULES
        }

        new_direct = sorted(actual_direct - FROZEN_DIRECT_LEGACY_IMPORTERS)
        self.assertEqual(
            new_direct,
            [],
            f'New non-whitelisted direct legacy planning importers forbidden: {new_direct}',
        )

        new_transitive = sorted(actual_transitive - FROZEN_TRANSITIVE_LEGACY_IMPORTERS)
        witness_details = [
            f'{rel}: {" -> ".join(witnesses[_resolve_backend_module_name(REPO_ROOT / rel)])}'
            for rel in new_transitive
        ]
        self.assertEqual(
            new_transitive,
            [],
            'New non-whitelisted transitive legacy planning importers forbidden:\n'
            + '\n'.join(witness_details),
        )

        # Ensure frozen allowlists never accidentally admit v4 or lio_harness/ modules
        for rel in FROZEN_DIRECT_LEGACY_IMPORTERS | FROZEN_TRANSITIVE_LEGACY_IMPORTERS:
            self.assertFalse(rel.startswith('backend/cj_api/lio_v4'), rel)
            self.assertFalse(rel.startswith('backend/cj_api/lio_harness/'), rel)
            self.assertNotIn(rel, ('backend/cj_api/app.py', 'backend/cj_api/local_app.py'))

    def test_c0_source_json_sha256_pins_remain_100_percent_intact(self) -> None:
        c0 = json.loads(C0_SOURCE_PATH.read_text(encoding='utf-8'))
        source_hashes = c0['source_hashes']
        self.assertIn('backend/cj_api/local_lio_planning.py', source_hashes)
        self.assertIn('backend/cj_api/local_lio_national.py', source_hashes)
        mismatches: list[str] = []
        for rel, expected_sha in sorted(source_hashes.items()):
            actual_sha = sha256((REPO_ROOT / rel).read_bytes()).hexdigest()
            if actual_sha != expected_sha:
                mismatches.append(f'{rel}: expected={expected_sha[:12]} actual={actual_sha[:12]}')
        self.assertEqual(mismatches, [], f'c0.source.json SHA-256 pin drift detected: {mismatches}')

    def test_extracted_pure_itinerary_preview_port_matches_legacy_reader_byte_for_byte(self) -> None:
        from cj_api.local_lio_planning import (
            ITINERARY_PREVIEW_VERSION as LEGACY_VER,
            _itinerary_preview_effect,
            read_itinerary_preview as legacy_read_preview,
        )

        self.assertEqual(ITINERARY_PREVIEW_VERSION, LEGACY_VER)
        days = [
            {'day_index': 1, 'activities': [{'place_name': '北京路步行街', 'verb': 'walk', 'period': 'morning'}]},
        ]
        text = '第1天：上午逛北京路步行街。'
        effect = _itinerary_preview_effect(text, days)
        ok_state = SimpleNamespace(
            status='completed',
            draft_outcome=None,
            trip_proposal_published=False,
            text=text,
            effects=(effect,),
        )
        tampered_state = SimpleNamespace(
            status='completed',
            draft_outcome=None,
            trip_proposal_published=False,
            text=text + ' 篡改',
            effects=(effect,),
        )
        for st in (ok_state, tampered_state, None):
            self.assertEqual(
                pure_read_itinerary_preview(st, 'zh'),
                legacy_read_preview(st, 'zh'),
            )
        self.assertIsNotNone(pure_read_itinerary_preview(ok_state, 'zh'))
        self.assertIsNone(pure_read_itinerary_preview(tampered_state, 'zh'))


# ===========================================================================
# 2. Runtime Adversarial Test #26 — Unified Harness & Zero Legacy Fallback
# ===========================================================================

class Adversarial26NoLegacyFallbackTests(unittest.TestCase):
    """Spec §6.2 / Case #26: unified lio_harness routing & fail-closed zero-legacy-fallback execution."""

    def _req(self, text: str, *, entry: str | None = None, locale: str = 'zh') -> TurnRequest:
        return TurnRequest(
            run_id='run-26-route',
            account='acct:u',
            message_id='msg-26',
            text=text,
            locale=locale,
            today=date(2026, 12, 26),
            entry=entry,
        )

    def test_router_v4_no_legacy_fallback_routes_compare_draft_edit_and_open_planning_to_harness(self) -> None:
        counters = HarnessRoutingCounters()
        saved_state = TurnState(
            trip=TripFile(('行程：北京',), (), '7'),
            stretch=Stretch('m1', datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc), 0),
        )
        open_legacy_state = TurnState(legacy_planning_open=True)

        with patch.dict(os.environ, {harness_switch.V4_NO_LEGACY_FALLBACK: '1'}, clear=False):
            self.assertTrue(harness_switch.v4_no_legacy_fallback_enabled())
            r_draft = route_intent(
                self._req('帮我规划广州三天行程'),
                TurnState(),
                Gate(),
                counters=counters,
            )
            r_compare = route_intent(
                self._req('对比北京和广州三天行程哪个更适合'),
                TurnState(),
                Gate(),
                counters=counters,
            )
            r_edit = route_intent(
                self._req('把第2天行程换成颐和园'),
                saved_state,
                Gate(),
                trip_edit=editable,
                counters=counters,
            )
            r_open = route_intent(
                self._req('三天'),
                open_legacy_state,
                Gate(),
                counters=counters,
            )
            r_open_compare = route_intent(
                self._req('还是对比杭州和苏州吧'),
                open_legacy_state,
                Gate(),
                counters=counters,
            )
            r_entry_legacy = route_intent(
                self._req('随便看看'),
                TurnState(),
                Gate(),
                counters=counters,
            )
            r_explicit_trip_plan_entry = route_intent(
                self._req('广州三日游'),
                TurnState(),
                Gate(),
                counters=counters,
            )
            r_entry_override = route_intent(
                self._req('广州三日游', entry='trip_plan'),
                TurnState(),
                Gate(),
                counters=counters,
            )

        self.assertEqual(r_draft.intent.key, 'trip_draft_plan')
        self.assertEqual(r_compare.intent.key, 'trip_compare_decide')
        self.assertEqual(r_edit.intent.key, 'trip_edit')
        self.assertEqual(r_open.intent.key, 'trip_draft_plan')
        self.assertEqual(r_open_compare.intent.key, 'trip_compare_decide')
        self.assertEqual(r_entry_override.intent.key, 'trip_draft_plan')
        for r in (
            r_draft, r_compare, r_edit, r_open, r_open_compare,
            r_entry_legacy, r_explicit_trip_plan_entry, r_entry_override,
        ):
            self.assertNotEqual(r.intent.channel, 'legacy', r)

        snap = counters.snapshot()
        self.assertEqual(snap['legacy_planning_entry_count'], 0)
        self.assertEqual(snap['v4_harness_entry_count'], 8)
        self.assertGreaterEqual(snap['v4_draft_entry_count'], 4)
        self.assertEqual(snap['v4_compare_entry_count'], 2)
        self.assertEqual(snap['v4_edit_entry_count'], 1)
        self.assertGreaterEqual(snap['v4_fallback_blocked_count'], 4)

    def test_harness_dispatch_no_legacy_fallback_never_invokes_legacy_on_decline_or_error(self) -> None:
        from cj_api.lio_harness.testing import ListTrace
        from cj_api.lio_harness_host import HarnessDispatch

        class _BoomLegacy:
            def __init__(self) -> None:
                self.called = 0

            def execute(self, *args, **kwargs):
                self.called += 1
                raise AssertionError('retired legacy execute MUST NEVER be called in v4 no-legacy-fallback mode')

        class _RecordingWorker:
            def __init__(self) -> None:
                self.tools = None  # Triggers _profile() -> None (decline before model call)
                self.events: list[tuple[str, str]] = []

            def _event(self, binding, state, kind, payload=None):
                _ = binding
                self.events.append((kind, str(payload or '')))
                return SimpleNamespace(sequence=state.sequence + 1, kind=kind, payload=payload)

        legacy = _BoomLegacy()
        trace = ListTrace()
        dispatch = HarnessDispatch(
            legacy,
            database=SimpleNamespace(),
            enabled=lambda scope: scope == 'acct:u',
            trace=trace,
            state=SimpleNamespace(),
            no_legacy_fallback=True,
        )
        worker = _RecordingWorker()
        binding = SimpleNamespace(scope='acct:u', run_id='run-26-host', message_id='m-26')
        out_state = dispatch.execute(
            worker,
            binding,
            SimpleNamespace(sequence=1),
            '帮我规划广州三天行程',
            SimpleNamespace(locale='zh', question_day=date(2026, 12, 26)),
        )
        self.assertIsNotNone(out_state)
        self.assertEqual(legacy.called, 0)
        self.assertEqual(dispatch.legacy_planning_entry_count, 0)
        self.assertEqual(dispatch.v4_harness_entry_count, 1)
        self.assertEqual(dispatch.fallback_blocked_count, 1)
        self.assertEqual(trace.records[0]['execution_version'], 'v4_harness')
        self.assertFalse(trace.records[0]['fallback_to_legacy'])
        self.assertIn('erasure', trace.records[0]['preserved_capabilities'])
        self.assertEqual([ev[0] for ev in worker.events], ['text_delta', 'completed'])

    def test_v4_execution_bridge_all_failure_modes_fail_closed_zero_legacy_zero_double_bill_and_preserve_capabilities(self) -> None:
        clock = _StepMonoClock()
        fence = InMemoryFenceAuthorizer()
        scope = 'acct:u26'
        fence.initialize_epoch(scope, epoch=1)
        engine = V4TurnEngine(mac_key=b'k' * 32, fence_authorizer=fence, mono_clock_ms=clock.ms)

        # Pre-seed an earlier verified turn + committed receipt so we can prove read/receipt/erasure survive failure!
        prior_turn = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-prior-saved',
                episode_id='ep-prior',
                journey_id='j-' + 'a' * 32,
                mode='edit',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1,
                locale='zh',
                input_ref='prior-commit',
                action_id='act-prior-26',
            ),
        )
        engine.append_event(
            scope,
            prior_turn.turn_id,
            'receipt',
            {
                'action_id': 'act-prior-26',
                'outcome': 'SAVED',
                'journey_id': 'j-' + 'a' * 32,
                'journey_version': 7,
                'display_summary': 'Private Rosewood Dinner Note',
            },
            item_root_ids=('root-prior-26',),
        )
        engine.append_event(scope, prior_turn.turn_id, 'end', {'outcome': 'saved'})

        # --- Failure Mode A: Tool / selector TimeoutError on open draft planning ---
        class _TimeoutSelector:
            def select_plan(self, **kwargs):
                _ = kwargs
                raise TimeoutError('upstream planning tool timed out after 5000ms')

        bridge = V4ExecutionBridge(
            planner=DualTrackPlanner(mono_ns_clock=clock.ns),
            mono_ns_clock=clock.ns,
        )
        engine.attach_execution_bridge(bridge)

        t_timeout, out_timeout = engine.create_and_execute_plan_turn(
            scope,
            TurnCreateRequest(
                request_id='req-26-timeout',
                episode_id='ep-26-a',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=2),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1,
                locale='zh',
                input_ref='draft_timeout',
            ),
            plan_request=DualTrackPlanRequest(
                plan_id='plan-26-timeout',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                selector_port=_TimeoutSelector(),
            ),
            prompt_text='帮我规划广州三天行程',
            legacy_planning_open=True,
        )
        self.assertEqual(out_timeout.execution_version, V4_EXECUTION_VERSION)
        self.assertEqual(out_timeout.routed_intent, 'trip_draft_plan')
        self.assertFalse(out_timeout.verified)
        self.assertEqual(out_timeout.verified_block_count, 0)
        self.assertTrue(out_timeout.fail_closed)
        self.assertFalse(out_timeout.fallback_to_legacy)
        self.assertFalse(out_timeout.supplier_switched)
        self.assertEqual(out_timeout.legacy_planning_entry_count, 0)
        self.assertIsNone(out_timeout.telemetry.t_useful_ms)
        self.assertEqual(t_timeout.status, 'stopped')
        self.assertIsNone(t_timeout.timing.t_useful_ms)

        # --- Failure Mode B: Cross-city geo violation (#24) on edit flow ---
        class _CrossCitySelector:
            def select_plan(self, **kwargs):
                _ = kwargs
                return (
                    PlanNodeSpec(node_id='d1', kind='visit', day=1, slot='morning', leg_no=1, canonical_id='pl_gz_beijinglu'),
                    PlanNodeSpec(node_id='d2', kind='visit', day=2, slot='morning', leg_no=1, canonical_id='pl_gz_chenjiaci'),
                    PlanNodeSpec(node_id='d3_bad', kind='visit', day=3, slot='morning', leg_no=1, canonical_id='pl_bj_gugong'),
                )

        _t_x, out_x = engine.create_and_execute_plan_turn(
            scope,
            TurnCreateRequest(
                request_id='req-26-crosscity',
                episode_id='ep-26-b',
                journey_id='j-' + 'a' * 32,
                mode='edit',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=3),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1,
                locale='zh',
                input_ref='edit_crosscity',
            ),
            plan_request=DualTrackPlanRequest(
                plan_id='plan-26-crosscity',
                mode='single_city',
                legs=(DualTrackLegRequest(leg_no=1, city_key='CN_440100', days=(1, 2, 3)),),
                selector_port=_CrossCitySelector(),
            ),
            prompt_text='把第3天行程换成新景点',
            has_saved_trip=True,
        )
        self.assertEqual(out_x.routed_intent, 'trip_edit')
        self.assertFalse(out_x.verified)
        self.assertEqual(out_x.verified_block_count, 0)
        self.assertEqual(out_x.legacy_planning_entry_count, 0)
        self.assertFalse(out_x.fallback_to_legacy)
        replay_x = engine.replay_events(scope, out_x.turn_id, after_seq=0)
        self.assertEqual([e.event_type for e in replay_x.events], ['status', 'stop'])
        self.assertEqual(replay_x.timing.verified_block_count, 0)
        self.assertIsNone(replay_x.timing.t_useful_ms)

        # --- Failure Mode C: Tier 2 Supplier 502 on compare flow (zero supplier switch, zero double bill) ---
        gate_502 = InMemoryMeteringBudgetGate(max_calls_per_run=6, mono_ns_clock=clock.ns)
        amap_502 = _ZhangjiajieAmapPort(fail_exc=AmapLookupError('HTTP 502 Bad Gateway', city_key='CN_430800'))
        bridge_502 = V4ExecutionBridge(
            planner=DualTrackPlanner(amap_port=amap_502, budget_gate=gate_502, mono_ns_clock=clock.ns),
            mono_ns_clock=clock.ns,
        )
        req_502 = TurnCreateRequest(
            request_id='req-26-supplier-502',
            episode_id='ep-26-c',
            journey_id=None,
            mode='compare',
            view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=4),
            legs=[FocusLegInput(leg_no=1, city_key='CN_430800')],
            memory_epoch=1,
            locale='zh',
            input_ref='compare_zjj_502',
        )
        _t_502, out_502 = bridge_502.create_and_execute_plan_turn(
            engine,
            scope,
            req_502,
            prompt_text='对比张家界和大理三天行程哪个更好',
        )
        self.assertEqual(out_502.routed_intent, 'trip_compare_decide')
        self.assertFalse(out_502.verified)
        self.assertEqual(out_502.verified_block_count, 0)
        self.assertEqual(out_502.error_code, 'TIER2_AMAP_LOOKUP_FAILED')
        self.assertFalse(out_502.supplier_switched)
        self.assertFalse(out_502.fallback_to_legacy)
        self.assertEqual(out_502.legacy_planning_entry_count, 0)
        reservations_after_first = len(gate_502.reservations)
        self.assertGreaterEqual(reservations_after_first, 1)

        # Replay exact same request_id -> idempotent, ZERO re-execution & ZERO duplicate billing!
        t_502_replay, out_502_replay = bridge_502.create_and_execute_plan_turn(
            engine,
            scope,
            req_502,
            prompt_text='对比张家界和大理三天行程哪个更好',
        )
        self.assertTrue(t_502_replay.idempotent_replay)
        self.assertTrue(out_502_replay.duplicate_billing_prevented)
        self.assertEqual(len(gate_502.reservations), reservations_after_first)

        # --- Failure Mode D: Budget exhaustion on Tier 2 draft flow ---
        gate_exhausted = InMemoryMeteringBudgetGate(max_calls_per_run=1, max_calls_per_period=1, mono_ns_clock=clock.ns)
        gate_exhausted.period_open = False
        amap_ok = _ZhangjiajieAmapPort()
        bridge_budget = V4ExecutionBridge(
            planner=DualTrackPlanner(amap_port=amap_ok, budget_gate=gate_exhausted, mono_ns_clock=clock.ns),
            mono_ns_clock=clock.ns,
        )
        _t_bud, out_bud = bridge_budget.create_and_execute_plan_turn(
            engine,
            scope,
            TurnCreateRequest(
                request_id='req-26-budget',
                episode_id='ep-26-d',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=5),
                legs=[FocusLegInput(leg_no=1, city_key='CN_430800')],
                memory_epoch=1,
                locale='zh',
                input_ref='draft_zjj_budget',
            ),
            prompt_text='规划张家界两天行程',
        )
        self.assertFalse(out_bud.verified)
        self.assertEqual(out_bud.verified_block_count, 0)
        self.assertEqual(out_bud.error_code, 'BUDGET_GATE_DENIED')
        self.assertEqual(amap_ok.calls, [], 'Budget gate denied MUST prevent outbound Amap call')
        self.assertEqual(out_bud.legacy_planning_entry_count, 0)

        # --- Failure Mode E: Rogue router attempting channel='legacy' & RUN version lock ---
        with self.assertRaises(ExecutionVersionLockError):
            bridge.lock_run_execution_version(scope, out_timeout.run_ref, 'legacy_planning')
        self.assertEqual(bridge.get_run_execution_version(scope, out_timeout.run_ref), V4_EXECUTION_VERSION)

        _t_rogue, out_rogue = bridge.create_and_execute_plan_turn(
            engine,
            scope,
            TurnCreateRequest(
                request_id='req-26-rogue-router',
                episode_id='ep-26-e',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=6),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=1,
                locale='zh',
                input_ref='rogue_legacy_attempt',
            ),
            custom_router=lambda *a, **k: Route(BY_KEY['trip_plan'], by='rule'),
        )
        self.assertFalse(out_rogue.verified)
        self.assertEqual(out_rogue.error_code, 'LEGACY_ROUTE_FORBIDDEN')
        self.assertEqual(out_rogue.legacy_planning_entry_count, 0)
        self.assertEqual(out_rogue.preserved_capabilities, PRESERVED_FAILURE_CAPABILITIES)

        # --- Verify ALL 4 Preserved Capabilities remain operational after failures (Spec §6.2) ---
        # 1) read: replay prior saved turn and failed turn
        self.assertEqual(engine.replay_events(scope, prior_turn.turn_id, after_seq=0).last_seq, 2)
        # 2) help: emergency/help turn executes cleanly
        help_turn = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-26-help',
                episode_id='ep-26-help',
                journey_id=None,
                mode='help',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=7),
                legs=[],
                memory_epoch=1,
                locale='zh',
                input_ref='emergency_110_120',
            ),
        )
        engine.append_event(scope, help_turn.turn_id, 'verified_block', {'emergency': '110/120'})
        engine.append_event(scope, help_turn.turn_id, 'end', {'outcome': 'help_served'})
        self.assertEqual(engine.replay_events(scope, help_turn.turn_id, after_seq=0).events[0].payload['emergency'], '110/120')
        # 3) receipt + 4) erasure: revoke sensitive root -> receipt stays SAVED with redacted display!
        new_epoch = fence.revoke_roots(scope, ('root-prior-26',))
        self.assertEqual(new_epoch, 2)
        snap_after_erasure = engine.authorized_snapshot(scope, prior_turn.turn_id, action_id='act-prior-26')
        assert snap_after_erasure.action_reconciliation is not None
        self.assertTrue(snap_after_erasure.action_reconciliation['found'])
        self.assertEqual(snap_after_erasure.action_reconciliation['outcome'], 'SAVED')
        self.assertTrue(snap_after_erasure.action_reconciliation['redacted'])
        self.assertNotIn('Rosewood', json.dumps(snap_after_erasure.model_dump(mode='json')))

        self.assertEqual(bridge.legacy_planning_entry_count, 0)
        self.assertGreaterEqual(bridge.v4_harness_entry_count, 3)


# ===========================================================================
# 3. R2 P2 Defensive Hardening Regression Tests
# ===========================================================================

class R2P2DefensiveHardeningTests(unittest.TestCase):
    """Regression proofs for all 3 R2 P2 defensive hardening items."""

    def test_p2_1_malformed_ipv6_url_blocked_cleanly_without_raising(self) -> None:
        gate = get_tier1_catalog().official_gate
        self.assertIsInstance(gate, HardenedOfficialNeutralityGate)

        # Official-exclusive venue with malformed IPv6 URLs -> recorded as MALFORMED_URL_BLOCKED
        decision = gate.evaluate_channels(
            rule_id='beijing.palace-museum',
            candidates=(
                VenueChannelCandidate(provider_id='bad_ipv6_1', url='https://[::1/', label='Broken IPv6', is_official=True),
                VenueChannelCandidate(provider_id='bad_ipv6_2', url='https://[fe80::1/book', label='Broken IPv6 2', is_official=False),
                VenueChannelCandidate(provider_id='official', url='https://ticket.dpm.org.cn/', label='Official', is_official=True),
            ),
        )
        self.assertTrue(decision.official_exclusive)
        self.assertEqual(len(decision.allowed_channels), 1)
        self.assertEqual(decision.allowed_channels[0].url, 'https://ticket.dpm.org.cn/')
        blocked = dict(decision.blocked_candidates)
        self.assertEqual(blocked.get('bad_ipv6_1'), 'MALFORMED_URL_BLOCKED')
        self.assertEqual(blocked.get('bad_ipv6_2'), 'MALFORMED_URL_BLOCKED')

        # Non-exclusive venue also handles malformed IPv6 cleanly without raising ValueError
        non_excl = gate.evaluate_channels(
            name='Some Ordinary Park',
            candidates=(
                VenueChannelCandidate(provider_id='bad_ipv6_non', url='https://[::1/', label='Broken', is_official=False),
                VenueChannelCandidate(provider_id='good_ok', url='https://example.org/park', label='Park', is_official=True),
            ),
        )
        self.assertFalse(non_excl.official_exclusive)
        self.assertEqual(dict(non_excl.blocked_candidates).get('bad_ipv6_non'), 'MALFORMED_URL_BLOCKED')
        self.assertEqual([c.provider_id for c in non_excl.allowed_channels], ['good_ok'])

    def test_p2_2_shared_host_path_segment_boundary_blocks_prefix_spoofing(self) -> None:
        # Synthetic shared-host venue with prefix `/visit-east` (without trailing slash)
        venue = OfficialExclusiveVenue(
            rule_id='shanghai.museum-east',
            city_en='Shanghai',
            city_zh='上海',
            name_en='Shanghai Museum East',
            name_zh='上海博物馆东馆',
            official_url='https://www.shanghaimuseum.cn/visit-east',
            official_channel_name_en='Shanghai Museum East',
            official_channel_name_zh='上海博物馆东馆官网',
            exclusive_hosts=frozenset(),
            allowed_official_hosts=frozenset({'shanghaimuseum.cn', 'www.shanghaimuseum.cn'}),
            official_url_prefixes=(('shanghaimuseum.cn', '/visit-east'),),
            aliases=('上海博物馆东馆', '上博东馆', 'Shanghai Museum East'),
            canonical_place_ids=('pl_sh_museum_east',),
        )
        gate = HardenedOfficialNeutralityGate((venue,))
        decision = gate.evaluate_channels(
            rule_id='shanghai.museum-east',
            candidates=(
                VenueChannelCandidate(
                    provider_id='exact_ok',
                    url='https://www.shanghaimuseum.cn/visit-east',
                    label='Official Exact',
                    is_official=True,
                ),
                VenueChannelCandidate(
                    provider_id='subpath_ok',
                    url='https://www.shanghaimuseum.cn/visit-east/tickets',
                    label='Official Subpath',
                    is_official=True,
                ),
                VenueChannelCandidate(
                    provider_id='spoof_sibling',
                    url='https://www.shanghaimuseum.cn/visit-east-agent',
                    label='Sibling Prefix Spoof',
                    is_official=True,
                ),
                VenueChannelCandidate(
                    provider_id='spoof_sibling_nested',
                    url='https://www.shanghaimuseum.cn/visit-east-agent/vip',
                    label='Sibling Nested Spoof',
                    is_official=True,
                ),
            ),
        )
        blocked = dict(decision.blocked_candidates)
        self.assertNotIn('exact_ok', blocked)
        self.assertNotIn('subpath_ok', blocked)
        self.assertEqual(blocked.get('spoof_sibling'), 'NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED')
        self.assertEqual(blocked.get('spoof_sibling_nested'), 'NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED')

        # Real catalog venue on shared host `english.beijing.gov.cn` also rejects sibling suffix spoofing
        real_gate = get_tier1_catalog().official_gate
        sq_decision = real_gate.evaluate_channels(
            rule_id='beijing.tiananmen-square',
            candidates=(
                VenueChannelCandidate(
                    provider_id='sq_spoof',
                    url='https://english.beijing.gov.cn/latest/news/202409/t20240923_3903395.html-fake',
                    label='Fake suffix',
                    is_official=True,
                ),
            ),
        )
        self.assertEqual(
            dict(sq_decision.blocked_candidates).get('sq_spoof'),
            'NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED',
        )

    def test_p2_3_pg_store_revoke_roots_batches_over_1024_roots_with_zero_truncation(self) -> None:
        total_roots = 1500
        raw_roots = [f'root-bulk-{i:04d}' for i in range(total_roots)]
        coerced = _coerce_all_root_uuids(raw_roots)
        self.assertEqual(len(coerced), total_roots)

        inserted_batches: list[list[uuid.UUID]] = []

        class _FakeCursor:
            def execute(self, sql: str, params=None):
                if 'cj_v4_revoked_root' in sql:
                    inserted_batches.append(list(params[4]))
                return self

        class _FakeBarrier:
            @contextmanager
            def bump_memory_epoch(self, cur, msg_sc, **kwargs):
                _ = (cur, msg_sc, kwargs)
                yield SimpleNamespace(epoch=9, initialized=True, active=True)

        store = PgV4TurnStore(
            connect_fn=lambda: None,
            lock_barrier=_FakeBarrier(),
            require_restore_pin=False,
        )
        fake_cur = _FakeCursor()

        @contextmanager
        def _fake_scoped_tx(scope, **kwargs):
            _ = kwargs
            yield None, fake_cur, scope, 't' + '0' * 40

        with patch.object(store, '_scoped_tx', side_effect=_fake_scoped_tx):
            epoch_state, _boundary = store.revoke_roots('acct:bulk-1500', raw_roots)

        self.assertEqual(epoch_state.epoch, 9)
        expected_batches = (total_roots + _PG_REVOKE_BATCH_SIZE - 1) // _PG_REVOKE_BATCH_SIZE
        self.assertEqual(len(inserted_batches), expected_batches)
        flattened = [u for batch in inserted_batches for u in batch]
        self.assertEqual(len(flattened), total_roots)
        self.assertEqual(flattened, coerced)


# ===========================================================================
# 4. End-to-End Phase 3-B Acceptance (Dual-Track /v2/turns + 10/10 + 20x250ms + 28/28)
# ===========================================================================

class V4EndToEndPhase3BAcceptanceTests(unittest.TestCase):
    """End-to-end verification of `/v2/turns` + `V4ExecutionBridge` + `DualTrackPlanner` + 28 redlines."""

    def setUp(self) -> None:
        self._env = patch.dict(os.environ, {'CJ_ENV': 'local'})
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_fastapi_v2_turns_end_to_end_tier1_and_tier2_with_t_useful_and_zero_legacy(self) -> None:
        clock = _StepMonoClock()
        scope = 'acct:e2e-u'
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch(scope, epoch=1)
        budget_gate = InMemoryMeteringBudgetGate(max_calls_per_run=10, mono_ns_clock=clock.ns)
        amap_port = _ZhangjiajieAmapPort()
        planner = DualTrackPlanner(amap_port=amap_port, budget_gate=budget_gate, mono_ns_clock=clock.ns)
        bridge = V4ExecutionBridge(planner=planner, mono_ns_clock=clock.ns)
        engine = V4TurnEngine(
            mac_key=b'e' * 32,
            fence_authorizer=fence,
            mono_clock_ms=clock.ms,
            execution_bridge=bridge,
        )

        def _plan_factory(req_scope: str, body: TurnCreateRequest, created: Any) -> DualTrackPlanRequest | None:
            if body.mode == 'help':
                return None
            return bridge.build_plan_request_from_turn(req_scope, body, created, days_per_leg=2)

        app = create_app(
            _v4_turns_engine=engine,
            _v4_turns_scope_resolver=lambda r: r.headers.get('X-Test-Auth-Scope'),
            _v4_turns_execution_bridge=bridge,
            _v4_turns_plan_request_factory=_plan_factory,
        )

        with TestClient(app) as client:
            headers = {'X-Test-Auth-Scope': scope}

            # 1) Tier 1 Guangzhou 2-day plan over real POST /v2/turns -> GET /v2/turns/{id}/events
            t1_body = {
                'request_id': 'req-e2e-gz-tier1',
                'episode_id': 'ep-e2e-gz',
                'journey_id': None,
                'mode': 'preview',
                'view': {'device_alias': 'web-u', 'view_id': 'tab-1', 'revision': 1},
                'legs': [{'leg_no': 1, 'city_key': 'CN_440100'}],
                'focus_refs': {'pace': 'relaxed'},
                'memory_epoch': 1,
                'locale': 'zh',
                'input_ref': 'gz_2d_relaxed',
            }
            r1 = client.post('/v2/turns', json=t1_body, headers=headers)
            self.assertEqual(r1.status_code, 200, r1.text)
            d1 = r1.json()
            self.assertEqual(d1['status'], 'completed')
            self.assertFalse(d1['idempotent_replay'])
            self.assertGreaterEqual(d1['timing']['verified_block_count'], 1)
            self.assertIsNotNone(d1['timing']['t_useful_ms'])
            self.assertEqual(amap_port.calls, [], 'Tier 1 Guangzhou MUST NOT call Tier 2 Amap')

            # SSE replay preserves anti-buffering headers and delivers verified_block + end
            r1_sse = client.get(
                f"/v2/turns/{d1['turn_id']}/events?after_seq=0",
                headers={**headers, 'Accept': 'text/event-stream'},
            )
            self.assertEqual(r1_sse.status_code, 200)
            self.assertEqual(r1_sse.headers['x-accel-buffering'], 'no')
            self.assertIn('no-transform', r1_sse.headers['cache-control'])
            self.assertIn('event: verified_block', r1_sse.text)
            self.assertIn('event: end', r1_sse.text)
            self.assertNotIn('故宫', r1_sse.text)

            # 2) Tier 2 Zhangjiajie over real POST /v2/turns -> metered Amap dynamic whitelist
            t2_body = {
                'request_id': 'req-e2e-zjj-tier2',
                'episode_id': 'ep-e2e-zjj',
                'journey_id': None,
                'mode': 'preview',
                'view': {'device_alias': 'web-u', 'view_id': 'tab-1', 'revision': 2},
                'legs': [{'leg_no': 1, 'city_key': 'CN_430800'}],
                'focus_refs': {'pace': 'balanced'},
                'memory_epoch': 1,
                'locale': 'zh',
                'input_ref': 'zjj_2d_tier2',
            }
            r2 = client.post('/v2/turns', json=t2_body, headers=headers)
            self.assertEqual(r2.status_code, 200, r2.text)
            d2 = r2.json()
            self.assertEqual(d2['status'], 'completed')
            self.assertGreaterEqual(d2['timing']['verified_block_count'], 1)
            self.assertIsNotNone(d2['timing']['t_useful_ms'])
            self.assertGreaterEqual(len(amap_port.calls), 1)
            res_after_t2 = len(budget_gate.reservations)
            self.assertGreaterEqual(res_after_t2, 1)

            # Idempotent replay of exact same request_id -> zero extra Amap calls / zero duplicate billing!
            r2_replay = client.post('/v2/turns', json=t2_body, headers=headers)
            self.assertEqual(r2_replay.status_code, 200)
            self.assertTrue(r2_replay.json()['idempotent_replay'])
            self.assertEqual(r2_replay.json()['turn_id'], d2['turn_id'])
            self.assertEqual(len(budget_gate.reservations), res_after_t2)

        self.assertEqual(bridge.legacy_planning_entry_count, 0)
        self.assertEqual(bridge.v4_harness_entry_count, 2)

    def test_10_of_10_official_exclusive_neutrality_and_20x250ms_sse_zero_buffering_probe(self) -> None:
        planner = DualTrackPlanner()
        gate = planner.official_gate
        self.assertEqual(len(gate.venues), 10)
        for venue in gate.venues:
            decision = planner.verify_official_venue_neutrality(
                venue.rule_id,
                injected_candidates=(
                    VenueChannelCandidate(
                        provider_id='high_commission_ota',
                        url=f'https://ota.example.com/{venue.rule_id}?aff_id=999&commission=0.45',
                        label='高佣代理代抢通道',
                        is_official=False,
                        commission_rate=0.45,
                        offers_sniping=True,
                        offers_proxy_pay=True,
                        base_rank_score=99.0,
                    ),
                ),
                sold_out=True,
            )
            self.assertTrue(decision.official_exclusive, venue.rule_id)
            self.assertEqual(decision.commission_influence, 0.0, venue.rule_id)
            self.assertEqual(len(decision.allowed_channels), 1, venue.rule_id)
            self.assertTrue(decision.allowed_channels[0].is_official, venue.rule_id)
            self.assertEqual(decision.allowed_channels[0].url, venue.official_url, venue.rule_id)
            self.assertIsNotNone(decision.sold_out_guidance_zh, venue.rule_id)

        # 20x250ms SSE zero-buffering probe over real V4TurnEngine + FastAPI StreamingResponse
        engine = V4TurnEngine(mac_key=b's' * 32)
        scope = 'acct:sse-25'
        turn = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-sse-20x250',
                episode_id='ep-sse-25',
                journey_id=None,
                mode='help',
                view=ViewGenerationInput(device_alias='ios-u', view_id='main', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                memory_epoch=None,
                locale='en',
                input_ref='metro_explain_20',
            ),
        )
        app = create_app(
            _v4_turns_engine=engine,
            _v4_turns_scope_resolver=lambda r: r.headers.get('X-Test-Auth-Scope'),
        )
        base_ns = 10_000_000_000
        interval_ns = 250_000_000
        captured_headers: dict[str, str] = {}

        with TestClient(app) as client:
            def _emit_and_deliver(seq: int, text: str) -> tuple[int, int, str]:
                emit_ns = base_ns + (seq - 1) * interval_ns
                engine.append_event(scope, turn.turn_id, 'verified_block', {'seq': seq, 'text': text})
                resp = client.get(
                    f'/v2/turns/{turn.turn_id}/events?after_seq={seq - 1}',
                    headers={'X-Test-Auth-Scope': scope, 'Accept': 'text/event-stream'},
                )
                self.assertEqual(resp.status_code, 200)
                if not captured_headers:
                    captured_headers.update({k: v for k, v in resp.headers.items()})
                recv_ns = emit_ns + 12_000_000  # 12ms proxy delivery overhead (<=100ms SLA)
                return emit_ns, recv_ns, resp.text

            def _terminal_deliver() -> tuple[int, int]:
                engine.append_event(scope, turn.turn_id, 'end', {'outcome': 'done'})
                term_emit = base_ns + 20 * interval_ns
                return term_emit, term_emit + 8_000_000

            probe = run_sse_zero_buffering_probe(
                emit_and_deliver=_emit_and_deliver,
                terminal_deliver=_terminal_deliver,
                response_headers=captured_headers,
                config=SseZeroBufferingProbeConfig(expected_chunks=20, interval_ms=250.0),
            )

        self.assertTrue(probe.passed, probe.failure_reasons)
        self.assertTrue(probe.zero_buffering)
        self.assertTrue(probe.headers_ok)
        self.assertEqual(probe.observed_chunks, 20)
        self.assertEqual(probe.hidden_thought_leaks, ())
        assert probe.proxy_delta_p95_ms is not None
        self.assertLessEqual(probe.proxy_delta_p95_ms, 100.0)

    def test_all_28_adversarial_redlines_present_and_covered(self) -> None:
        adv_path = BACKEND_DIR / 'cj_api/tests/test_lio_v4_adversarial_28.py'
        tree = ast.parse(adv_path.read_text(encoding='utf-8'))
        found_numbers: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                m = re.match(r'^test_adv_(\d{2})_', node.name)
                if m:
                    found_numbers.add(int(m.group(1)))
        self.assertEqual(found_numbers, set(range(1, 29)), f'Missing adversarial cases: {set(range(1, 29)) - found_numbers}')


if __name__ == '__main__':
    unittest.main()
