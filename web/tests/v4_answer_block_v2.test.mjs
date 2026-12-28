import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  AnswerBlockV2ValidationError,
  OFFICIAL_EXCLUSIVE_VENUE_IDS,
  degradeExpiredAnswerBlocks,
  isAnswerBlockV2Candidate,
  validateAnswerBlockV2Batch,
} from '../chat/v4_answer_block_v2.js';
import { CursorStreamReconciler, V4SseClient, normalizeWireEvent } from '../chat/v4_sse_client.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, '..', '..');
const EXAMPLES_PATH = path.join(REPO_ROOT, 'contracts', 'ui', 'AnswerBlock-v2.examples.json');

test('Web AnswerBlock.v2 validator matches 100% of shared cross-stack positive & negative corpus', () => {
  const doc = JSON.parse(fs.readFileSync(EXAMPLES_PATH, 'utf8'));
  const evalNow = new Date(doc.evaluation_now);
  assert.ok(doc.positive.length >= 35);
  assert.ok(doc.negative.length >= 31);

  for (const item of doc.positive) {
    const validated = validateAnswerBlockV2Batch(item.batch, { now: evalNow });
    assert.equal(validated.schema, 'AnswerBlock.v2', item.name);
  }

  for (const item of doc.negative) {
    assert.throws(
      () => validateAnswerBlockV2Batch(item.batch, { now: evalNow }),
      (err) => err instanceof AnswerBlockV2ValidationError && err.code === item.expected_code,
      `Expected ${item.expected_code} for negative case ${item.name}`,
    );
  }
});

test('Next-day timeline reload gracefully degrades verified_link_card (10 official venues) & trip_diff_card without wiping turn', () => {
  const nextDay = new Date('2026-12-29T12:00:00Z');
  const doc = JSON.parse(fs.readFileSync(EXAMPLES_PATH, 'utf8'));
  const officialExample = doc.positive.find((item) => item.name === 'verified_official_link_card');
  assert.ok(officialExample);

  const expiredBatch = {
    schema: 'AnswerBlock.v2',
    batch_id: '00000000-0000-0000-0000-000000000901',
    view_ref: '00000000-0000-0000-0000-000000000902',
    revision: 1,
    risk: 'R3',
    release: 'verified_batch',
    blocks: [
      {
        kind: 'prose',
        block_id: '00000000-0000-0000-0000-000000000910',
        runs: [{ type: 'text', text: '故宫博物院请通过官方渠道预约。' }],
      },
      {
        ...officialExample.batch.blocks[0],
        block_id: '00000000-0000-0000-0000-000000000911',
        expires_at: '2026-12-28T23:59:59Z',
      },
      {
        kind: 'trip_diff_card',
        block_id: '00000000-0000-0000-0000-000000000912',
        proposal_ref: '00000000-0000-0000-0000-000000000923',
        expires_at: '2026-12-28T23:59:59Z',
        change_count: 2,
        action: 'review_diff',
        journey_ref: '00000000-0000-0000-0000-000000000924',
        read_set_ref: '00000000-0000-0000-0000-000000000925',
        diff_version: 'journey-diff.2',
      },
    ],
    projection_id: '00000000-0000-0000-0000-000000000500',
    authority_ref: '00000000-0000-0000-0000-000000000501',
  };

  // Strict validation rejects expired verified_link_card / trip_diff_card
  assert.throws(
    () => validateAnswerBlockV2Batch(expiredBatch, { now: nextDay }),
    (err) => err instanceof AnswerBlockV2ValidationError && err.code === 'expired_block',
  );

  // Degrading read keeps all 3 blocks readable & preserves official-channel authority notice
  const { batch: degradedZh, degradedIds } = degradeExpiredAnswerBlocks(expiredBatch, { now: nextDay, locale: 'zh' });
  assert.deepEqual([...degradedIds], [
    '00000000-0000-0000-0000-000000000911',
    '00000000-0000-0000-0000-000000000912',
  ]);
  assert.equal(degradedZh.blocks.length, 3);
  assert.equal(degradedZh.blocks[0].runs[0].text, '故宫博物院请通过官方渠道预约。');
  assert.match(degradedZh.blocks[1].runs[0].text, /官方渠道/);
  assert.match(degradedZh.blocks[1].runs[0].text, /仅支持官方渠道/);
  assert.match(degradedZh.blocks[2].runs[0].text, /2 项变更/);
  assert.match(degradedZh.blocks[2].runs[0].text, /原行程保持不变/);

  // English localization also preserves readable subject and official-channel warning
  const { batch: degradedEn } = degradeExpiredAnswerBlocks(expiredBatch, { now: nextDay, locale: 'en' });
  assert.match(degradedEn.blocks[1].runs[0].text, /official channel only/i);
  assert.match(degradedEn.blocks[2].runs[0].text, /2 changes/);
  assert.equal(OFFICIAL_EXCLUSIVE_VENUE_IDS.length, 10);
});

test('Web /v2/turns SSE client enforces AnswerBlock.v2 closed gate, degrades expired cards & tombstones invalid/tampered batches', async () => {
  const nextDay = new Date('2026-12-29T12:00:00Z');
  const doc = JSON.parse(fs.readFileSync(EXAMPLES_PATH, 'utf8'));
  const officialExample = doc.positive.find((item) => item.name === 'verified_official_link_card');
  const expiredOfficialBatch = {
    ...officialExample.batch,
    blocks: [
      {
        ...officialExample.batch.blocks[0],
        expires_at: '2026-12-28T23:59:59Z',
      },
    ],
  };

  // Omitted schema / raw URL injection is caught as an AnswerBlock.v2 candidate and fails closed to tombstone!
  const tamperedPayload = {
    blocks: [
      {
        kind: 'prose',
        block_id: '00000000-0000-0000-0000-000000000910',
        runs: [{ type: 'text', text: 'Visit https://phishing.example now' }],
      },
    ],
  };
  assert.equal(isAnswerBlockV2Candidate(tamperedPayload), true);

  const tombEv = normalizeWireEvent(
    {
      turn_id: 'turn-sec-1',
      seq: 1,
      event_type: 'verified_block',
      cursor: 'seq:1',
      tombstone: false,
      redacted: false,
      payload: tamperedPayload,
    },
    { locale: 'zh', now: nextDay },
  );
  assert.equal(tombEv.tombstone, true);
  assert.equal(tombEv.payload, null);

  // Full V4SseClient stream with expired verified_link_card (seq 1) + tampered raw-URL batch (seq 2) + end (seq 3)
  const sseBody = [
    `event: verified_block\nid: seq:1\ndata: ${JSON.stringify({
      turn_id: 'turn-sse-ab2',
      seq: 1,
      event_type: 'verified_block',
      cursor: 'seq:1',
      tombstone: false,
      redacted: false,
      payload: expiredOfficialBatch,
    })}\n\n`,
    `event: verified_block\nid: seq:2\ndata: ${JSON.stringify({
      turn_id: 'turn-sse-ab2',
      seq: 2,
      event_type: 'verified_block',
      cursor: 'seq:2',
      tombstone: false,
      redacted: false,
      payload: tamperedPayload,
    })}\n\n`,
    `event: end\nid: seq:3\ndata: ${JSON.stringify({
      turn_id: 'turn-sse-ab2',
      seq: 3,
      event_type: 'end',
      cursor: 'seq:3',
      tombstone: false,
      redacted: false,
      payload: { outcome: 'verified' },
    })}\n\n`,
  ].join('');

  const client = new V4SseClient({
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'text/event-stream' }),
      text: async () => sseBody,
    }),
    locale: 'zh',
  });
  const reconciler = new CursorStreamReconciler({ locale: 'zh', now: () => nextDay });
  const seen = [];
  await client.consumeTurn({
    turnId: 'turn-sse-ab2',
    buildEventsUrl: (id, afterSeq) => `/v2/turns/${id}/events?after_seq=${afterSeq}`,
    buildSnapshotUrl: (id) => `/v2/turns/${id}/snapshot`,
    reconciler,
    onEvent: (ev) => seen.push(ev),
  });

  assert.equal(seen.length, 3);
  assert.equal(seen[0].tombstone, false);
  assert.equal(seen[0].payload.blocks[0].kind, 'prose');
  assert.match(seen[0].payload.blocks[0].runs[0].text, /官方渠道/);
  assert.equal(seen[1].tombstone, true);
  assert.equal(seen[1].payload, null);
  assert.equal(seen[2].event_type, 'end');
});

test('R1 P1-1/P1-2/P1-3: recursive candidate detection, Beijing Hotel tel: fix, and applySnapshot now/authorizedTools passthrough', () => {
  const nextDay = new Date('2026-12-29T12:00:00Z');

  // P1-1: Case/whitespace tampered keys, nested blocks/kind/answer_block_v2/marker, and UUID block_id.
  const adversarialPayloads = [
    { SCHEMA: 'AnswerBlock.v99' },
    { ' schema ': 'AnswerBlock.v2' },
    { BLOCKS: [{ kind: 'prose' }] },
    { wrapper: { blocks: [] } },
    { data: { kind: ' PROSE ', runs: [{ type: 'text', text: 'https://evil.example' }] } },
    { answer_block_v2: { fake: true } },
    { meta: [' AnswerBlock.v2 '] },
    { BLOCK_ID: 'stub' },
    { wrapper: { block_id: 'x' } },
    { block_id: '00000000-0000-0000-0000-000000000910' },
  ];
  for (const bad of adversarialPayloads) {
    assert.equal(isAnswerBlockV2Candidate(bad), true, `expected candidate: ${JSON.stringify(bad)}`);
  }
  assert.equal(isAnswerBlockV2Candidate({ block_id: 'meta' }), false);
  assert.equal(isAnswerBlockV2Candidate({ block_id: 'b1', verified: true, text: '   ' }), false);

  // P1-2: "Beijing Hotel" in English MUST NOT synthesize "tel:" and MUST survive Step 3 validation!
  const hotelBatch = {
    schema: 'AnswerBlock.v2',
    batch_id: '00000000-0000-0000-0000-000000000951',
    view_ref: '00000000-0000-0000-0000-000000000952',
    revision: 1,
    risk: 'R2',
    release: 'verified_batch',
    blocks: [
      {
        kind: 'prose',
        block_id: '00000000-0000-0000-0000-000000000960',
        runs: [{ type: 'text', text: 'See hotel reference below.' }],
      },
      {
        kind: 'verified_link_card',
        block_id: '00000000-0000-0000-0000-000000000961',
        evidence_ref: '00000000-0000-0000-0000-000000000971',
        target_ref: '00000000-0000-0000-0000-000000000972',
        scope: 'source',
        label: 'Beijing Hotel',
        expires_at: '2026-12-28T23:59:59Z',
        action: 'review_source',
        policy_ref: '00000000-0000-0000-0000-000000000973',
      },
    ],
    projection_id: '00000000-0000-0000-0000-000000000500',
    authority_ref: '00000000-0000-0000-0000-000000000501',
  };

  const { batch: degradedEn, degradedIds } = degradeExpiredAnswerBlocks(hotelBatch, {
    now: nextDay,
    locale: 'en',
  });
  assert.equal(degradedIds.length, 1);
  assert.match(degradedEn.blocks[1].runs[0].text, /^Beijing Hotel — This verified source link has expired\./);
  assert.doesNotMatch(degradedEn.blocks[1].runs[0].text, /tel:/i);

  // P1-3: CursorStreamReconciler.applySnapshot forwards BOTH `now` AND `authorizedTools`!
  const unauthorizedToolBatch = {
    schema: 'AnswerBlock.v2',
    batch_id: '00000000-0000-0000-0000-000000000953',
    view_ref: '00000000-0000-0000-0000-000000000954',
    revision: 1,
    risk: 'R0',
    release: 'verified_batch',
    blocks: [
      {
        kind: 'tool_action_strip',
        block_id: '00000000-0000-0000-0000-000000000962',
        entries: [{ tool: 'taxi', parameters_ref: null }],
      },
    ],
    projection_id: '00000000-0000-0000-0000-000000000500',
    authority_ref: '00000000-0000-0000-0000-000000000501',
  };

  const reconciler = new CursorStreamReconciler({
    locale: 'en',
    turnId: 'turn-r1-snap',
    initialMemoryEpoch: 1,
    now: () => nextDay,
    authorizedTools: ['metro-guide'],
  });
  const snapRes = reconciler.applySnapshot({
    turn_id: 'turn-r1-snap',
    memory_epoch: 1,
    min_retained_seq: 1,
    last_seq: 2,
    events: [
      {
        turn_id: 'turn-r1-snap',
        seq: 1,
        event_type: 'verified_block',
        cursor: 'seq:1',
        tombstone: false,
        redacted: false,
        payload: hotelBatch,
      },
      {
        turn_id: 'turn-r1-snap',
        seq: 2,
        event_type: 'verified_block',
        cursor: 'seq:2',
        tombstone: false,
        redacted: false,
        payload: unauthorizedToolBatch,
      },
    ],
  });
  assert.equal(snapRes.newlyApplied.length, 2);
  // seq 1 degraded cleanly using injected `now = nextDay` and English locale (no tombstone!)
  assert.equal(snapRes.newlyApplied[0].tombstone, false);
  assert.match(snapRes.newlyApplied[0].payload.blocks[1].runs[0].text, /^Beijing Hotel — /);
  // seq 2 tombstoned fail-closed because `taxi` is NOT in injected `authorizedTools: ['metro-guide']`!
  assert.equal(snapRes.newlyApplied[1].tombstone, true);
  assert.equal(snapRes.newlyApplied[1].payload, null);
});
