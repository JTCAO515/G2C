"""Build 109 WS-0 — 4-End Same-Corpus Cross-Stack Regression Suite (Swift + Web + Python + PG Contract).

Proves end-to-end alignment across iOS Swift (`LioV4/*.swift`), Web JS (`web/chat/v4_*.js`),
and Backend Python (`V4TurnEngine` + FastAPI `/v2/turns` + `CursorStreamReconciler`), and exports
`run_swift_ws0_probe()` / `run_web_ws0_probe()` so `lio_v4_pg_integration_pg.py` feeds the EXACT
same real Swift & Web wire JSON payloads into real PostgreSQL 17.11 (`PgV4TurnStore`).

Covers every WS-0 P0 item and cross-end redline:
- **P01 / P02 / R03**: Strict monotonic `memory_epoch` gate (`e5` plaintext -> `e6` tombstone ->
  late `e5` snapshot dropped, epoch stays `6`, same-epoch `e6` plaintext cannot resurrect tombstone).
- **P03 / P04**: Redacted committed receipt strips `display_summary: "SYNTHETIC_HOTEL ..."` across
  Swift, Web, and Python while preserving `outcome: "SAVED"` & `journey_version`.
- **P05 / P06 / R04**: Snapshot internal gap `[1, 3]` (missing `seq=2`) stops `resumeAfterSeq` at
  `1` and sets `needsResync = True`, `missingSeqs = [2]`; same-seq conflicting content fails closed.
- **P07 / P08 / R05**: Metadata-only `{"block_id": "meta"}`, buttons-only, partial/unverified plan,
  and hidden/incomplete blocks NEVER record `t_useful_ms` or `t_text_ms`.
- **P09 / P10 / R01 / R02**: Cross-mode `preview -> attachRenderedMenuHandle (inspect) -> +601s
  expiry (preview)` produces distinct `explore -> object -> explore` `episode_id`s on BOTH Swift
  and Web so Python `V4TurnEngine` & PG 17.11 accept all 3 turns with HTTP 200 (zero 409 rejection),
  while deliberate cross-mode / cross-journey `episode_id` reuse & invalid `R01` bounds (`rev=0`,
  17 legs, `/` or spaces in handles, bool `memory_epoch`) fail closed everywhere.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
from typing import Any
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from cj_api.app import create_app
from cj_api.lio_v4.ports_and_constants import is_readable_useful_payload
from cj_api.lio_v4_turns import (
    CursorStreamReconciler,
    FocusLegInput,
    FocusRevisionConflictError,
    InMemoryFenceAuthorizer,
    TurnCreateRequest,
    TurnSnapshotResponse,
    TurnTimingBreakdown,
    TurnWireEvent,
    V4TurnEngine,
    ViewGenerationInput,
)
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[3]
SWIFT_LIO_V4_DIR = REPO_ROOT / 'ios/Modules/CJMessageClient/Sources/CJMessageHTTP/LioV4'
WEB_CHAT_DIR = REPO_ROOT / 'web/chat'

SENTINEL_SECRET = 'SYNTHETIC_HOTEL Rosewood Suite #8812'

# Shared R01 invalid wire payloads that MUST be rejected on every stack.
R01_INVALID_TURN_BODIES: tuple[tuple[str, dict[str, Any]], ...] = (
    (
        'revision_zero',
        {
            'request_id': 'req_r01_rev0',
            'episode_id': 'ep_r01_rev0',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios_u', 'view_id': 'v_r01', 'revision': 0},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_rev0',
        },
    ),
    (
        'legs_17_overflow',
        {
            'request_id': 'req_r01_17legs',
            'episode_id': 'ep_r01_17legs',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios_u', 'view_id': 'v_r01', 'revision': 1},
            'legs': [{'leg_no': i, 'city_key': 'CN_110000'} for i in range(1, 18)],
            'focus_refs': {},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_17legs',
        },
    ),
    (
        'device_alias_slash',
        {
            'request_id': 'req_r01_slash_dev',
            'episode_id': 'ep_r01_slash_dev',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios/slash', 'view_id': 'v_r01', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_slash_dev',
        },
    ),
    (
        'subject_handle_slash',
        {
            'request_id': 'req_r01_slash_subj',
            'episode_id': 'ep_r01_slash_subj',
            'journey_id': None,
            'mode': 'inspect',
            'view': {'device_alias': 'ios_u', 'view_id': 'v_r01', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {'subject': 'bad/handle'},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_slash_subj',
        },
    ),
    (
        'subject_handle_spaces',
        {
            'request_id': 'req_r01_space_subj',
            'episode_id': 'ep_r01_space_subj',
            'journey_id': None,
            'mode': 'inspect',
            'view': {'device_alias': 'ios_u', 'view_id': 'v_r01', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {'subject': 'bad handle spaces'},
            'memory_epoch': 1,
            'locale': 'zh',
            'input_ref': 'in_space_subj',
        },
    ),
    (
        'bool_memory_epoch',
        {
            'request_id': 'req_r01_bool_epoch',
            'episode_id': 'ep_r01_bool_epoch',
            'journey_id': None,
            'mode': 'preview',
            'view': {'device_alias': 'ios_u', 'view_id': 'v_r01', 'revision': 1},
            'legs': [{'leg_no': 1, 'city_key': 'CN_110000'}],
            'focus_refs': {},
            'memory_epoch': True,
            'locale': 'zh',
            'input_ref': 'in_bool_epoch',
        },
    ),
)


_WEB_PROBE_SCRIPT = r"""
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const webChatDir = process.argv[1];
const sentinel = process.argv[2];
const focusBar = await import(pathToFileURL(path.join(webChatDir, 'v4_focus_bar.js')).href);
const sseClient = await import(pathToFileURL(path.join(webChatDir, 'v4_sse_client.js')).href);

// 1. P09 / P10: preview (explore) -> attachRenderedMenuHandle (inspect/object) -> +601s expiry (preview/explore)
let nowMs = Date.parse('2026-12-26T06:00:00Z');
const ctrl = new focusBar.ViewGenerationController({
  deviceAlias: 'web_cross',
  viewId: 'web_tab_cross',
  now: () => nowMs,
});
ctrl.transitionFocus({
  episodeId: 'ep_food_web',
  journeyId: null,
  mode: 'preview',
  legs: [{ leg_no: 1, city_key: 'CN_110000' }],
  memoryEpoch: 1,
});
const t1 = ctrl.buildTurnCreatePayload({ requestId: 'req_web_cross_1', inputRef: 'in_1', locale: 'zh' });
ctrl.attachRenderedMenuHandle({
  handleId: 'r_food_m3',
  venueId: 'venue_a',
  venueName: 'A分店',
  cityKey: 'CN_110000',
  menuVersion: 'M3',
  dishIds: ['d1'],
  wasDisplayed: true,
});
const t2 = ctrl.buildTurnCreatePayload({ requestId: 'req_web_cross_2', inputRef: 'in_2', locale: 'zh' });
nowMs += focusBar.DEFAULT_MENU_HANDLE_TTL_MS + 1000;
const t3 = ctrl.buildTurnCreatePayload({ requestId: 'req_web_cross_3', inputRef: 'in_3', locale: 'zh' });

// 2. P02 / R03: e5 -> e6 tombstone -> late e5 snapshot dropped + same-epoch resurrection blocked
const recEpoch = new sseClient.CursorStreamReconciler({ initialMemoryEpoch: 5, locale: 'en' });
recEpoch.ingest({ turn_id: 't_ep', seq: 1, event_type: 'verified_block', cursor: 'seq:1', payload: { text: sentinel } });
recEpoch.applySnapshot({
  turn_id: 't_ep', status: 'running', last_seq: 1, memory_epoch: 6,
  events: [{ turn_id: 't_ep', seq: 1, event_type: 'verified_block', cursor: 'seq:1', tombstone: true, payload: null }],
});
const lateE5 = recEpoch.applySnapshot({
  turn_id: 't_ep', status: 'completed', last_seq: 1, memory_epoch: 5,
  events: [{ turn_id: 't_ep', seq: 1, event_type: 'verified_block', cursor: 'seq:1', tombstone: false, payload: { text: sentinel } }],
});

// 3. P04: redacted committed receipt strips sentinel summary
const redactedReceipt = sseClient.normalizeWireEvent({
  turn_id: 't_rec', seq: 2, event_type: 'receipt', cursor: 'seq:2', redacted: true,
  payload: { action_id: 'act_w', outcome: 'SAVED', journey_version: 8, display_summary: sentinel },
}, { locale: 'en' });

// 4. P06 / R04: snapshot [1, 3] stops cursor at 1 with needsResync & missingSeqs=[2]
const recGap = new sseClient.CursorStreamReconciler({ initialMemoryEpoch: 1, locale: 'en' });
const gapRes = recGap.applySnapshot({
  turn_id: 't_gap', status: 'completed', last_seq: 3, memory_epoch: 1,
  events: [
    { turn_id: 't_gap', seq: 1, event_type: 'verified_block', cursor: 'seq:1', payload: { text: 'B1' } },
    { turn_id: 't_gap', seq: 3, event_type: 'end', cursor: 'seq:3', payload: { outcome: 'done' } },
  ],
});

// 5. P08 / R05: metadata-only {block_id: 'meta'} & hidden tab never record tUsefulMs / tTextMs
let mono = 1000;
const metrics = new sseClient.TurnMetricsTracker({ monoNow: () => mono });
metrics.markSent(1000);
metrics.recordRenderedEvent(
  sseClient.normalizeWireEvent({ turn_id: 't_m', seq: 1, event_type: 'verified_block', payload: { block_id: 'meta' } }),
  { renderMonoMs: 1100 },
);
metrics.recordRenderedEvent(
  sseClient.normalizeWireEvent({ turn_id: 't_m', seq: 2, event_type: 'verified_block', payload: { text: 'Hidden' } }),
  { renderMonoMs: 1200, isVisible: false },
);
const mSnap = metrics.snapshot();

// 6. R01: rev=0, 17 legs, slash handle all rejected locally
const r01Checks = {};
for (const [name, fn] of [
  ['revision_zero', () => ctrl.transitionFocus({ episodeId: 'ep_r0', mode: 'preview', explicitRevision: 0 })],
  ['legs_17_overflow', () => ctrl.transitionFocus({ episodeId: 'ep_17', mode: 'preview', legs: Array.from({ length: 17 }, (_, i) => ({ leg_no: i + 1, city_key: 'CN_110000' })) })],
  ['subject_handle_slash', () => ctrl.transitionFocus({ episodeId: 'ep_sl', mode: 'inspect', focusRefs: { subject: 'bad/handle' } })],
]) {
  let rejected = false;
  try { fn(); } catch { rejected = true; }
  r01Checks[name] = rejected;
}

console.log(JSON.stringify({
  turns: [t1, t2, t3],
  p02: {
    stale_epoch_rejected: lateE5.staleEpochRejected,
    epoch_after: recEpoch.lastKnownMemoryEpoch,
    tombstone_preserved: recEpoch.appliedEvents[0].tombstone,
    payload_after: recEpoch.appliedEvents[0].payload,
    leaked_sentinel: JSON.stringify(recEpoch.appliedEvents).includes(sentinel),
  },
  p04: {
    outcome: redactedReceipt.payload.outcome,
    redacted: redactedReceipt.redacted,
    leaked_sentinel: JSON.stringify(redactedReceipt).includes(sentinel),
  },
  p06: {
    resume_after_seq: recGap.resumeAfterSeq,
    has_internal_gap: gapRes.hasInternalGap,
    missing_seqs: gapRes.missingSeqs,
    needs_resync: gapRes.needsResync,
    terminal_reached: recGap.terminalReached,
  },
  p08: {
    t_useful_ms: mSnap.tUsefulMs,
    t_text_ms: mSnap.tTextMs,
    verified_block_count: mSnap.verifiedBlockCount,
  },
  r01: r01Checks,
}));
"""


_SWIFT_PROBE_DRIVER = r"""
import Foundation

@main
struct WS0SwiftCrossStackProbe {
    @MainActor
    static func main() throws {
        let sentinel = ProcessInfo.processInfo.arguments.count > 1
            ? ProcessInfo.processInfo.arguments[1]
            : "SYNTHETIC_HOTEL Rosewood Suite #8812"
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]

        // 1. P09 / P10: preview -> attachRenderedMenuHandle (inspect) -> +601s expiry (preview)
        let now = Date(timeIntervalSince1970: 1_766_728_800) // 2026-12-26T06:00:00Z
        let ctrl = LioV4FocusController(deviceAlias: "ios_cross", accountScope: "acct:cross", initialMemoryEpoch: 1)
        _ = try ctrl.focusPreviewCity(episodeId: "ep_food_swift", cityKey: "CN_110000", cityName: "北京")
        let req1 = try ctrl.buildTurnCreatePayload(requestId: "req_swift_cross_1", locale: "zh", inputRef: "in_1", now: now)
        let handle = LioV4MenuHandle(
            handleId: "r_food_m3",
            venueId: "venue_a",
            venueName: "A分店",
            branchLabel: "三里屯店",
            cityKey: "CN_110000",
            cityDisplayName: "北京",
            menuVersion: "M3",
            dishes: [LioV4MenuDishRef(dishId: "d1", nameZH: "宫保鸡丁", nameLocalized: "Kung Pao Chicken")],
            evidenceSource: .verifiedScan,
            verificationStatus: .verified,
            ownerAccountScope: "acct:cross",
            journeyId: nil,
            renderedToUser: true,
            createdAt: now
        )!
        _ = try ctrl.attachRenderedMenuHandle(handle, now: now)
        let req2 = try ctrl.buildTurnCreatePayload(requestId: "req_swift_cross_2", locale: "zh", inputRef: "in_2", now: now)
        let req3 = try ctrl.buildTurnCreatePayload(requestId: "req_swift_cross_3", locale: "zh", inputRef: "in_3", now: now.addingTimeInterval(601))

        let turnsAny: [Any] = try [req1, req2, req3].map { req in
            let data = try encoder.encode(req)
            return try JSONSerialization.jsonObject(with: data)
        }

        // 2. P01 / R03: e5 -> e6 tombstone -> late e5 snapshot dropped
        var recEpoch = LioV4CursorReconciler(turnId: "t_ep", initialMemoryEpoch: 5)
        let e1Plain = try LioV4TurnWireEvent(turnId: "t_ep", seq: 1, eventType: .verifiedBlock, payload: ["text": .string(sentinel)])
        let e1Tomb = try LioV4TurnWireEvent(turnId: "t_ep", seq: 1, eventType: .verifiedBlock, tombstone: true, payload: nil)
        _ = recEpoch.ingest(e1Plain)
        _ = recEpoch.applyAuthorizedSnapshot(LioV4TurnSnapshotResponse(
            turnId: "t_ep", runRef: "run_ep", episodeId: "ep_ep", status: .running, lastSeq: 1, memoryEpoch: 6, events: [e1Tomb]
        ))
        let lateE5 = recEpoch.applyAuthorizedSnapshot(LioV4TurnSnapshotResponse(
            turnId: "t_ep", runRef: "run_ep", episodeId: "ep_ep", status: .completed, lastSeq: 1, memoryEpoch: 5, events: [e1Plain]
        ))
        let epJson = String(data: try encoder.encode(recEpoch.appliedEvents), encoding: .utf8) ?? ""

        // 3. P03: redacted receipt strips sentinel display_summary
        let rawReceipt = try LioV4TurnWireEvent(
            turnId: "t_rec", seq: 2, eventType: .receipt,
            payload: [
                "action_id": .string("act_s"),
                "outcome": .string("SAVED"),
                "journey_version": .int(8),
                "display_summary": .string(sentinel),
            ]
        )
        let redacted = rawReceipt.asRedactedCommittedReceipt()
        let redactedJson = String(data: try encoder.encode(redacted), encoding: .utf8) ?? ""

        // 4. P05 / R04: snapshot [1, 3] stops cursor at 1 with missingSeqs=[2]
        var recGap = LioV4CursorReconciler(turnId: "t_gap", initialMemoryEpoch: 1)
        let g1 = try LioV4TurnWireEvent(turnId: "t_gap", seq: 1, eventType: .verifiedBlock, payload: ["text": .string("B1")])
        let g3 = try LioV4TurnWireEvent(turnId: "t_gap", seq: 3, eventType: .end, payload: ["outcome": .string("done")])
        let gapRes = recGap.applyAuthorizedSnapshot(LioV4TurnSnapshotResponse(
            turnId: "t_gap", runRef: "run_gap", episodeId: "ep_gap", status: .completed, lastSeq: 3, memoryEpoch: 1, events: [g1, g3]
        ))

        // 5. P07 / R05: metadata-only {"block_id": "meta"} & hidden surface never record tUsefulMs / tTextMs
        var metrics = LioV4TurnMetrics(sentMonoMs: 1_000.0)
        let metaEv = try LioV4TurnWireEvent(turnId: "t_m", seq: 1, eventType: .verifiedBlock, payload: ["block_id": .string("meta")])
        let hiddenEv = try LioV4TurnWireEvent(turnId: "t_m", seq: 2, eventType: .verifiedBlock, payload: ["text": .string("Hidden")])
        metrics.recordAppliedEvent(metaEv, atMonoMs: 1_100.0)
        metrics.recordAppliedEvent(hiddenEv, atMonoMs: 1_200.0, isVisibleSurface: false)

        // 6. R01: rev=0, 17 legs, slash handle all rejected locally
        var r01: [String: Bool] = [:]
        do { _ = try LioV4ViewGeneration(deviceAlias: "ios", viewId: "v1", revision: 0); r01["revision_zero"] = false } catch { r01["revision_zero"] = true }
        do {
            let legs17 = try (1...17).map { try LioV4FocusLeg(legNo: $0, cityKey: "CN_110000") }
            let v = try LioV4ViewGeneration(deviceAlias: "ios", viewId: "v1", revision: 1)
            _ = try LioV4TurnCreateRequest(requestId: "r17", episodeId: "ep17", mode: .preview, view: v, legs: legs17, locale: "zh", inputRef: "i17")
            r01["legs_17_overflow"] = false
        } catch { r01["legs_17_overflow"] = true }
        do { _ = try LioV4FocusRefs(subject: "bad/handle"); r01["subject_handle_slash"] = false } catch { r01["subject_handle_slash"] = true }

        let out: [String: Any] = [
            "turns": turnsAny,
            "p01": [
                "stale_epoch_rejected": lateE5.staleEpochRejected,
                "epoch_after": recEpoch.lastKnownMemoryEpoch as Any,
                "tombstone_preserved": recEpoch.appliedEvents[0].tombstone,
                "payload_is_nil": recEpoch.appliedEvents[0].payload == nil,
                "leaked_sentinel": epJson.contains(sentinel),
            ],
            "p03": [
                "outcome": redacted.payload?["outcome"]?.stringValue ?? "",
                "redacted": redacted.redacted,
                "display_summary": redacted.payload?["display_summary"]?.stringValue ?? "",
                "leaked_sentinel": redactedJson.contains(sentinel),
            ],
            "p05": [
                "resume_after_seq": recGap.resumeAfterSeq,
                "has_internal_gap": gapRes.hasInternalGap,
                "missing_seqs": gapRes.missingSeqs,
                "needs_resync": gapRes.needsResync,
                "terminal_reached": recGap.terminalReached,
            ],
            "p07": [
                "t_useful_is_nil": metrics.tUsefulMs == nil,
                "t_text_is_nil": metrics.tTextMs == nil,
                "verified_block_count": metrics.verifiedBlockCount,
            ],
            "r01": r01,
        ]
        let outData = try JSONSerialization.data(withJSONObject: out, options: [.sortedKeys])
        print(String(data: outData, encoding: .utf8)!)
    }
}
"""


def run_web_ws0_probe() -> dict[str, Any]:
    """Run real Web JS (`web/chat/v4_focus_bar.js` & `v4_sse_client.js`) via Node and return parsed probe JSON."""
    node = shutil.which('node')
    if not node:
        raise unittest.SkipTest('node binary not available in PATH')
    proc = subprocess.run(
        [node, '--input-type=module', '-e', _WEB_PROBE_SCRIPT, str(WEB_CHAT_DIR), SENTINEL_SECRET],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f'Web WS-0 probe failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}')
    return json.loads(proc.stdout.strip().splitlines()[-1])


def run_swift_ws0_probe() -> dict[str, Any] | None:
    """Compile and run real Swift `LioV4/*.swift` sources when `swiftc` is available on macOS."""
    swiftc = shutil.which('swiftc')
    if not swiftc or platform.system() != 'Darwin':
        return None
    swift_sources = sorted(str(p) for p in SWIFT_LIO_V4_DIR.glob('*.swift'))
    if not swift_sources:
        raise AssertionError(f'No Swift sources found under {SWIFT_LIO_V4_DIR}')
    with tempfile.TemporaryDirectory(prefix='g2c-ws0-swift-probe-') as tmpdir:
        driver_path = Path(tmpdir) / 'WS0ProbeMain.swift'
        bin_path = Path(tmpdir) / 'ws0_swift_probe'
        driver_path.write_text(_SWIFT_PROBE_DRIVER, encoding='utf-8')
        compile_proc = subprocess.run(
            [swiftc, '-parse-as-library', *swift_sources, str(driver_path), '-o', str(bin_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        if compile_proc.returncode != 0:
            raise AssertionError(
                f'Swift WS-0 probe compile failed (rc={compile_proc.returncode}):\n'
                f'STDOUT:\n{compile_proc.stdout}\nSTDERR:\n{compile_proc.stderr}'
            )
        run_proc = subprocess.run(
            [str(bin_path), SENTINEL_SECRET],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if run_proc.returncode != 0:
            raise AssertionError(
                f'Swift WS-0 probe run failed (rc={run_proc.returncode}):\n'
                f'STDOUT:\n{run_proc.stdout}\nSTDERR:\n{run_proc.stderr}'
            )
        return json.loads(run_proc.stdout.strip().splitlines()[-1])


class WS0CrossStackP0RegressionTests(unittest.TestCase):
    """Unified Swift + Web + Python same-corpus regression proofs for P01-P10 & R01-R05."""

    def setUp(self) -> None:
        self._env = patch.dict(os.environ, {'CJ_ENV': 'local'})
        self._env.start()
        self.addCleanup(self._env.stop)

    def _assert_turns_accepted_by_fastapi_and_engine(
        self,
        turns: list[dict[str, Any]],
        *,
        scope: str,
        label: str,
    ) -> None:
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch(scope, epoch=1)
        engine = V4TurnEngine(mac_key=b'w' * 32, fence_authorizer=fence)
        app = create_app(
            _v4_turns_engine=engine,
            _v4_turns_scope_resolver=lambda r: r.headers.get('X-Test-Auth-Scope'),
        )
        headers = {'X-Test-Auth-Scope': scope}
        with TestClient(app) as client:
            self.assertEqual(len(turns), 3, label)
            # Verify P09: Turn 1 (preview/explore) -> Turn 2 (inspect/object) -> Turn 3 (preview/explore)
            self.assertEqual(turns[0]['mode'], 'preview', label)
            self.assertEqual(turns[1]['mode'], 'inspect', label)
            self.assertEqual(turns[2]['mode'], 'preview', label)
            self.assertNotEqual(turns[0]['episode_id'], turns[1]['episode_id'], f'{label}: P09 inspect reused explore episodeId!')
            self.assertNotEqual(turns[1]['episode_id'], turns[2]['episode_id'], f'{label}: P09 post-expiry preview reused inspect episodeId!')

            for idx, body in enumerate(turns, start=1):
                resp = client.post('/v2/turns', json=body, headers=headers)
                self.assertEqual(resp.status_code, 200, f'{label} turn {idx} rejected: {resp.status_code} {resp.text}')
                self.assertEqual(resp.json()['episode_id'], body['episode_id'], label)

            # Deliberate P09 violation: reusing Turn 1's explore episode_id for mode='inspect' MUST fail with 409!
            bad_cross_mode = dict(
                turns[1],
                request_id=f'req_{label}_bad_cross_mode',
                episode_id=turns[0]['episode_id'],
                view=dict(turns[1]['view'], revision=99),
            )
            bad_resp = client.post('/v2/turns', json=bad_cross_mode, headers=headers)
            self.assertEqual(bad_resp.status_code, 409, f'{label}: cross-mode episode reuse MUST return 409, got {bad_resp.status_code} {bad_resp.text}')

    def test_web_to_python_same_corpus_p02_p04_p06_p08_p09_p10_r01_r05(self) -> None:
        web = run_web_ws0_probe()
        # P02 / R03
        self.assertTrue(web['p02']['stale_epoch_rejected'])
        self.assertEqual(web['p02']['epoch_after'], 6)
        self.assertTrue(web['p02']['tombstone_preserved'])
        self.assertIsNone(web['p02']['payload_after'])
        self.assertFalse(web['p02']['leaked_sentinel'])
        # P04
        self.assertEqual(web['p04']['outcome'], 'SAVED')
        self.assertTrue(web['p04']['redacted'])
        self.assertFalse(web['p04']['leaked_sentinel'])
        # P06 / R04
        self.assertEqual(web['p06']['resume_after_seq'], 1)
        self.assertTrue(web['p06']['has_internal_gap'])
        self.assertEqual(web['p06']['missing_seqs'], [2])
        self.assertTrue(web['p06']['needs_resync'])
        self.assertFalse(web['p06']['terminal_reached'])
        # P08 / R05
        self.assertIsNone(web['p08']['t_useful_ms'])
        self.assertIsNone(web['p08']['t_text_ms'])
        self.assertEqual(web['p08']['verified_block_count'], 0)
        # R01
        self.assertEqual(web['r01'], {'revision_zero': True, 'legs_17_overflow': True, 'subject_handle_slash': True})
        # P09 / P10: real Web wire JSON -> Python FastAPI /v2/turns
        self._assert_turns_accepted_by_fastapi_and_engine(web['turns'], scope='acct:web-cross', label='web')

    def test_swift_to_python_same_corpus_p01_p03_p05_p07_p09_p10_r01_r05(self) -> None:
        swift = run_swift_ws0_probe()
        if swift is None:
            self.skipTest('swiftc not available on non-Darwin platform')
        # P01 / R03
        self.assertTrue(swift['p01']['stale_epoch_rejected'])
        self.assertEqual(swift['p01']['epoch_after'], 6)
        self.assertTrue(swift['p01']['tombstone_preserved'])
        self.assertTrue(swift['p01']['payload_is_nil'])
        self.assertFalse(swift['p01']['leaked_sentinel'])
        # P03
        self.assertEqual(swift['p03']['outcome'], 'SAVED')
        self.assertTrue(swift['p03']['redacted'])
        self.assertEqual(swift['p03']['display_summary'], '[redacted by privacy fence]')
        self.assertFalse(swift['p03']['leaked_sentinel'])
        # P05 / R04
        self.assertEqual(swift['p05']['resume_after_seq'], 1)
        self.assertTrue(swift['p05']['has_internal_gap'])
        self.assertEqual(swift['p05']['missing_seqs'], [2])
        self.assertTrue(swift['p05']['needs_resync'])
        self.assertFalse(swift['p05']['terminal_reached'])
        # P07 / R05
        self.assertTrue(swift['p07']['t_useful_is_nil'])
        self.assertTrue(swift['p07']['t_text_is_nil'])
        self.assertEqual(swift['p07']['verified_block_count'], 0)
        # R01
        self.assertEqual(swift['r01'], {'revision_zero': True, 'legs_17_overflow': True, 'subject_handle_slash': True})
        # P09 / P10: real Swift wire JSON -> Python FastAPI /v2/turns
        self._assert_turns_accepted_by_fastapi_and_engine(swift['turns'], scope='acct:swift-cross', label='swift')

    def test_python_engine_and_reconciler_parity_for_r01_r03_r04_r05_p01_p09(self) -> None:
        scope = 'acct:py-cross'
        fence = InMemoryFenceAuthorizer()
        fence.initialize_epoch(scope, epoch=1)
        engine = V4TurnEngine(mac_key=b'p' * 32, fence_authorizer=fence)
        app = create_app(
            _v4_turns_engine=engine,
            _v4_turns_scope_resolver=lambda r: r.headers.get('X-Test-Auth-Scope'),
        )
        headers = {'X-Test-Auth-Scope': scope}

        # 1) R01 invalid corpus rejected by FastAPI /v2/turns (400/422)
        with TestClient(app) as client:
            for name, bad_body in R01_INVALID_TURN_BODIES:
                resp = client.post('/v2/turns', json=bad_body, headers=headers)
                self.assertIn(resp.status_code, (400, 422), f'R01 {name} unexpectedly accepted: {resp.status_code} {resp.text}')

        # 2) P07 / P08 / R05: metadata-only & buttons-only verified_block NEVER record t_useful_ms or t_text_ms!
        created = engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-py-r05',
                episode_id='ep-py-r05',
                journey_id=None,
                mode='preview',
                view=ViewGenerationInput(device_alias='py_u', view_id='v1', revision=1),
                legs=[FocusLegInput(leg_no=1, city_key='CN_110000')],
                memory_epoch=1,
                locale='zh',
                input_ref='in_r05',
            ),
        )
        engine.append_event(scope, created.turn_id, 'verified_block', {'block_id': 'meta'})
        engine.append_event(
            scope,
            created.turn_id,
            'verified_block',
            {'type': 'tool_action_strip', 'buttons': [{'id': 'b1', 'label': 'Open'}]},
        )
        engine.append_event(scope, created.turn_id, 'verified_block', {'plan_verified': False, 'text': 'Unverified'})
        # R1 P0-3: top-level `type` MUST disqualify non-useful UI blocks even with `text` / `items`
        for bad_typed in (
            {'type': 'tool_action_strip', 'text': 'Open map'},
            {'type': 'buttons', 'items': [{'label': 'Book'}]},
            {'type': 'skeleton', 'text': 'Loading...'},
            {'type': 'clarify', 'text': 'Which branch?'},
            {'type': 'help', 'text': 'Call 120'},
        ):
            engine.append_event(scope, created.turn_id, 'verified_block', bad_typed)
        # R1 P2-2: bare venue_id on proposal MUST NOT count as useful content
        self.assertFalse(is_readable_useful_payload('proposal', {'venue_id': 'v_1'}))
        self.assertTrue(is_readable_useful_payload('proposal', {'venue_name': 'A分店'}))
        snap = engine.authorized_snapshot(scope, created.turn_id)
        self.assertIsNone(snap.timing.t_useful_ms)
        self.assertIsNone(snap.timing.t_text_ms)
        self.assertEqual(snap.timing.verified_block_count, 0)

        # Structured card sets t_useful_ms without faking t_text_ms; prose then sets t_text_ms
        engine.append_event(scope, created.turn_id, 'verified_block', {'cards': [{'name_zh': '陈家祠'}]})
        snap_card = engine.authorized_snapshot(scope, created.turn_id)
        self.assertIsNotNone(snap_card.timing.t_useful_ms)
        self.assertIsNone(snap_card.timing.t_text_ms)
        self.assertEqual(snap_card.timing.verified_block_count, 1)

        engine.append_event(scope, created.turn_id, 'verified_block', {'text': '广州早茶推荐。'})
        snap_prose = engine.authorized_snapshot(scope, created.turn_id)
        self.assertIsNotNone(snap_prose.timing.t_text_ms)
        self.assertEqual(snap_prose.timing.verified_block_count, 2)

        # 3) Python CursorStreamReconciler: P01/R03 monotonic epoch + tombstone lattice & P05/R04 [1, 3] gap + conflict!
        rec = CursorStreamReconciler(turn_id='t1', initial_memory_epoch=5)
        e1_plain = TurnWireEvent(turn_id='t1', seq=1, event_type='verified_block', cursor='seq:1', payload={'text': SENTINEL_SECRET})
        e1_tomb = TurnWireEvent(turn_id='t1', seq=1, event_type='verified_block', cursor='seq:1', tombstone=True, payload=None)
        rec.ingest(e1_plain)
        res_e6 = rec.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t1', run_ref='run_1', episode_id='ep_1', status='running',
                last_seq=1, memory_epoch=6, events=[e1_tomb], timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertFalse(res_e6['stale_epoch_rejected'])
        self.assertEqual(rec.last_known_memory_epoch, 6)
        self.assertTrue(rec.applied_events[0].tombstone)

        res_late_e5 = rec.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t1', run_ref='run_1', episode_id='ep_1', status='completed',
                last_seq=1, memory_epoch=5, events=[e1_plain], timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertTrue(res_late_e5['stale_epoch_rejected'])
        self.assertEqual(rec.last_known_memory_epoch, 6)
        self.assertTrue(rec.applied_events[0].tombstone)
        self.assertIsNone(rec.applied_events[0].payload)

        # Same-epoch tombstone resurrection blocked
        self.assertEqual(rec.ingest(e1_plain), [])
        self.assertTrue(rec.applied_events[0].tombstone)

        # Gap [1, 3] stops at 1 with needs_resync=True & missing_seqs=[2]
        rec_gap = CursorStreamReconciler(turn_id='t_g', initial_memory_epoch=1)
        g1 = TurnWireEvent(turn_id='t_g', seq=1, event_type='verified_block', cursor='seq:1', payload={'text': 'B1'})
        g3 = TurnWireEvent(turn_id='t_g', seq=3, event_type='end', cursor='seq:3', payload={'outcome': 'done'})
        gap_res = rec_gap.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t_g', run_ref='run_g', episode_id='ep_g', status='completed',
                last_seq=3, memory_epoch=1, events=[g1, g3], timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertTrue(gap_res['has_internal_gap'])
        self.assertEqual(gap_res['missing_seqs'], [2])
        self.assertTrue(gap_res['needs_resync'])
        self.assertEqual(rec_gap.resume_after_seq, 1)
        self.assertFalse(rec_gap.terminal_reached)

        # Same-seq different content fails closed without overwrite
        g1_bad = TurnWireEvent(turn_id='t_g', seq=1, event_type='verified_block', cursor='seq:1', payload={'text': 'Tampered'})
        self.assertEqual(rec_gap.ingest(g1_bad), [])
        self.assertEqual(rec_gap.sequence_conflict_count, 1)
        self.assertEqual(rec_gap.applied_events[0].payload['text'], 'B1')

        # R1 P0-1: Python default min_retained_seq=1 catches leading [2, 3] and mid-stream 1 -> [3, 4] gaps!
        rec_lead = CursorStreamReconciler(turn_id='t_lead', initial_memory_epoch=1)
        lead_res = rec_lead.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t_lead', run_ref='run_l', episode_id='ep_l', status='completed',
                last_seq=3, memory_epoch=1,
                events=[
                    TurnWireEvent(turn_id='t_lead', seq=2, event_type='verified_block', cursor='seq:2', payload={'text': 'B2'}),
                    TurnWireEvent(turn_id='t_lead', seq=3, event_type='end', cursor='seq:3', payload={'outcome': 'done'}),
                ],
                timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertTrue(lead_res['has_internal_gap'])
        self.assertEqual(lead_res['missing_seqs'], [1])
        self.assertEqual(rec_lead.resume_after_seq, 0)
        self.assertFalse(rec_lead.terminal_reached)

        rec_mid = CursorStreamReconciler(turn_id='t_mid', initial_memory_epoch=1)
        rec_mid.ingest(TurnWireEvent(turn_id='t_mid', seq=1, event_type='verified_block', cursor='seq:1', payload={'text': 'B1'}))
        mid_res = rec_mid.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t_mid', run_ref='run_m', episode_id='ep_m', status='completed',
                last_seq=4, memory_epoch=1,
                events=[
                    TurnWireEvent(turn_id='t_mid', seq=3, event_type='verified_block', cursor='seq:3', payload={'text': 'B3'}),
                    TurnWireEvent(turn_id='t_mid', seq=4, event_type='end', cursor='seq:4', payload={'outcome': 'done'}),
                ],
                timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertTrue(mid_res['has_internal_gap'])
        self.assertEqual(mid_res['missing_seqs'], [2])
        self.assertEqual(rec_mid.resume_after_seq, 1)
        self.assertFalse(rec_mid.terminal_reached)

        # R1 P1-1: TurnSnapshotResponse rejects bool/negative memory_epoch + 410 pre-window fail-closed purge!
        for bad_ep in (True, False, -1):
            with self.assertRaises(ValidationError):
                TurnSnapshotResponse(
                    turn_id='t_bad', run_ref='run_b', episode_id='ep_b', status='running',
                    last_seq=0, memory_epoch=bad_ep, events=[], timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
                )

        rec_410 = CursorStreamReconciler(turn_id='t_410', initial_memory_epoch=1)
        rec_410.ingest(TurnWireEvent(turn_id='t_410', seq=1, event_type='verified_block', cursor='seq:1', payload={'text': SENTINEL_SECRET}))
        rec_410.ingest(
            TurnWireEvent(
                turn_id='t_410', seq=2, event_type='receipt', cursor='seq:2',
                payload={'action_id': 'a_410', 'outcome': 'SAVED', 'journey_version': 8, 'display_summary': SENTINEL_SECRET},
            )
        )
        res_410 = rec_410.apply_snapshot(
            TurnSnapshotResponse(
                turn_id='t_410', run_ref='run_410', episode_id='ep_410', status='completed',
                last_seq=3, min_retained_seq=3, memory_epoch=2,
                events=[TurnWireEvent(turn_id='t_410', seq=3, event_type='end', cursor='seq:3', payload={'outcome': 'done'})],
                timing=TurnTimingBreakdown(accepted_mono_ms=1.0),
            )
        )
        self.assertTrue(res_410['pre_window_fail_closed_triggered'])
        self.assertTrue(rec_410.applied_events[0].tombstone)
        self.assertIsNone(rec_410.applied_events[0].payload)
        self.assertTrue(rec_410.applied_events[1].redacted)
        self.assertEqual(rec_410.applied_events[1].payload['outcome'], 'SAVED')
        self.assertNotIn(SENTINEL_SECRET, json.dumps([e.model_dump(mode='json') for e in rec_410.applied_events]))

        # 4) P09: V4TurnEngine rejects cross-journey reuse on same episode_id
        engine.create_turn(
            scope,
            TurnCreateRequest(
                request_id='req-py-j1',
                episode_id='ep-py-journey-lock',
                journey_id='j-' + '1' * 32,
                mode='edit',
                view=ViewGenerationInput(device_alias='py_u', view_id='v1', revision=2),
                legs=[FocusLegInput(leg_no=1, city_key='CN_110000')],
                memory_epoch=1,
                locale='zh',
                input_ref='in_j1',
            ),
        )
        with self.assertRaises(FocusRevisionConflictError):
            engine.create_turn(
                scope,
                TurnCreateRequest(
                    request_id='req-py-j2',
                    episode_id='ep-py-journey-lock',
                    journey_id='j-' + '2' * 32,
                    mode='edit',
                    view=ViewGenerationInput(device_alias='py_u', view_id='v1', revision=3),
                    legs=[FocusLegInput(leg_no=1, city_key='CN_440100')],
                    memory_epoch=1,
                    locale='zh',
                    input_ref='in_j2',
                ),
            )


if __name__ == '__main__':
    unittest.main()
