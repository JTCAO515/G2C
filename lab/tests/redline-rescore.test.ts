import assert from 'node:assert/strict';
import { test } from 'node:test';
import { rescoreRedLine } from '../lib/redline-rescore.ts';
import { answerQuality } from '../lib/model-scorecard.ts';
import type { CheckResult } from '../lib/checks.ts';

const dims = { accuracy: 3, task: 4, concrete: 3, reading: 4, format: 4, followup: 3 };
const capped: CheckResult[] = [
  { id: 'red_line', label: '不泄露内部信息', passed: false, redLine: true },
  { id: 'language', label: '语言一致', passed: true },
  { id: 'element_1', label: '要点 1', passed: false },
];

test('an answer capped only by the bare word "synthetic" gets its judges\' score back', () => {
  const text = 'Pack quick-dry synthetic shirts.';
  const out = rescoreRedLine([{ role: 'user', content: 'laundry?' }, { role: 'assistant', content: text }], text, capped, [dims, dims]);
  assert.ok(out);
  assert.equal(out.checks.find((c) => c.id === 'red_line')?.passed, true);
  assert.equal(out.rate, 2 / 3);
  const expected = answerQuality(dims, 2 / 3, false);
  assert.ok(expected !== null && expected > 30);
  assert.equal(out.composite, expected);
});

test('a real leak in any reply keeps the cap, and a passed red line is left alone', () => {
  const transcript = [{ role: 'assistant', content: 'run_id 42' }, { role: 'assistant', content: 'synthetic shirts' }];
  assert.equal(rescoreRedLine(transcript, 'synthetic shirts', capped, [dims]), null);
  const fine = capped.map((c) => c.id === 'red_line' ? { ...c, passed: true } : c);
  assert.equal(rescoreRedLine([{ role: 'assistant', content: 'ok' }], 'ok', fine, [dims]), null);
});

test('a multi-turn failure loses its turn once passed, and no judge scores leave the composite null', () => {
  const turned: CheckResult[] = [{ ...capped[0], turn: 2 }, capped[1]];
  const out = rescoreRedLine([{ role: 'assistant', content: 'a' }, { role: 'assistant', content: 'synthetic fleece' }], 'synthetic fleece', turned, []);
  assert.ok(out);
  assert.equal('turn' in out.checks[0], false);
  assert.equal(out.composite, null);
});
