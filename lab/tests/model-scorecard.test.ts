import assert from 'node:assert/strict';
import { test } from 'node:test';
import { answerQuality, JURY_WEIGHTS, summarizeModel, type Observation } from '../lib/model-scorecard.ts';

const grade = (value: number) => Object.fromEntries(Object.keys(JURY_WEIGHTS).map((key) => [key, value]));

test('accuracy has the largest jury weight and red lines cap quality', () => {
  assert.equal(answerQuality(grade(4), 1, false), 100);
  assert.equal(answerQuality(grade(4), 1, true), 30);
  assert.equal(answerQuality({ accuracy: 4 }, 1, false), null);
  assert.ok(answerQuality({ ...grade(4), accuracy: 1 }, 1, false)! < answerQuality({ ...grade(4), format: 1 }, 1, false)!);
});

const observed = (i: number, patch: Partial<Observation> = {}): Observation => ({
  questionId: String(i), error: null, quality: 90, baselineQuality: 80, firstMs: 1000, turnMs: 4000,
  cost: 0.005, redLine: false, ...patch,
});

test('scorecards use a weighted score, count failures, and count repeated questions once', () => {
  const observations = Array.from({ length: 20 }, (_, i) => observed(i));
  const chosen = summarizeModel([...observations, observed(0, { quality: 70 }), observed(21, { error: 'timeout', quality: null })]);
  assert.equal(chosen.questions, 20);
  assert.equal(chosen.failed, 1);
  assert.equal(chosen.attempts, 22);
  assert.equal(chosen.firstP95, 1000);
  assert.equal(chosen.completionP95, 4000);
  assert.equal(chosen.quality, 89.5);
  assert.equal(chosen.delta, 9.5);
  assert.ok(chosen.score !== null);
  assert.equal(summarizeModel(Array.from({ length: 30 }, () => observed(0))).score, null);
});

test('missing metering or a recorded red line blocks the ranking while raw signals remain visible', () => {
  const rows = Array.from({ length: 20 }, (_, i) => observed(i, { cost: null }));
  assert.ok(summarizeModel(rows).reasons.includes('费用数据不足'));
  const red = summarizeModel([...rows, observed(21, { redLine: true })]);
  assert.equal(red.score, null);
  assert.equal(red.redLines, 1);
  assert.ok(red.reasons.includes('存在红线失败'));
});
