import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MIN_SAMPLES, paretoFront, recommend, value, type Option } from '../lib/plan.ts';

const o = (key: string, score: number, seconds: number, cost: number | null, n = MIN_SAMPLES): Option => ({ key, n, score, seconds, cost });
// Numbers from the lab on 2026-12-02 (score, median seconds, CNY per reply).
const flash = o('flash', 78, 4.5, 0.0014);
const max = o('max', 88, 6.9, 0.0201);
const maxThink = o('max-think', 96, 13.7, 0.0362);
const astra = o('astra', 86, 9.6, 0.1239);
const fewSamples = o('few', 99, 1, 0.0001, MIN_SAMPLES - 1);

test('value takes one point per second and one per fen', () => {
  assert.ok(Math.abs(value(max) - (88 - 6.9 - 2.01)) < 1e-9);
  assert.ok(Math.abs(value(max, { perSecond: 0, perCent: 0 }) - 88) < 1e-9);
});

test('the Pareto front drops options beaten on all three at once', () => {
  const front = paretoFront([flash, max, maxThink, astra]);
  assert.deepEqual([...front].sort(), ['flash', 'max', 'max-think']); // astra is slower, dearer and lower than max
});

test('picks: best value, top quality, fastest and cheapest no worse than today', () => {
  const p = recommend([flash, max, maxThink, astra, fewSamples], flash.score);
  assert.equal(p.best?.key, 'max');
  assert.equal(p.quality?.key, 'max-think');
  assert.equal(p.fastest?.key, 'flash');
  assert.equal(p.cheapest?.key, 'flash');
  // With time weighing more, the thinking option loses further; with time and cost free, quality wins.
  assert.equal(recommend([flash, max, maxThink], null, { perSecond: 0, perCent: 0 }).best?.key, 'max-think');
  // Too few samples or no price: never picked.
  assert.equal(recommend([fewSamples, o('unpriced', 99, 1, null)], null).best, undefined);
});
