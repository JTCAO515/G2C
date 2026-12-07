import { test } from 'node:test';
import assert from 'node:assert/strict';
import cases from '../data/decision-cases.json' with { type: 'json' };
import { gateStats, gateVerdict, missBound, percentile, pipelineStats, skips } from '../lib/decision/metrics.ts';
import { jevRequest, parseJev, parseLlm, parseTongyi, priceOf, tongyiSystem } from '../lib/decision/shape.ts';

test('the case file is the repo eval set with the rule decision attached', () => {
  const all = cases.cases;
  assert.ok(all.length > 100);
  assert.ok(all.every((c) => c.label === 'planning' || c.label === 'consult'));
  // The code rule never skips a planning message (the repo eval gate) and skips some consult questions.
  assert.equal(all.filter((c) => c.label === 'planning' && c.rule_skip).length, 0);
  assert.ok(all.filter((c) => c.label === 'consult' && c.rule_skip).length > 0);
  assert.equal(new Set(all.map((c) => c.id)).size, all.length);
});

test('a Jev request asks one yes/no and one five-way choice about the current message', () => {
  const body = jevRequest([{ role: 'user', content: '去成都' }, { role: 'assistant', content: '想玩几天？' }], '三天', 'jev-1.14.0') as any;
  assert.equal(body.model, 'jev-1.14.0');
  assert.equal(body.state.current_message, '三天');
  assert.equal(body.state.conversation_so_far.length, 2);
  assert.equal(body.questions.needs_planning.type, 'noul');
  assert.deepEqual(Object.keys(body.questions.needs_planning.criteria), ['true', 'false']);
  assert.equal(body.questions.intent.type, 'choice');
  assert.deepEqual(Object.keys(body.questions.intent.criteria), ['plan', 'practical', 'recommendation', 'emergency', 'chat']);
  assert.equal((jevRequest([], 'hi', 'jev-1.14.0') as any).state.conversation_so_far, undefined);
});

test('a Jev reply is read by probability against the threshold', () => {
  const body = { answers: { needs_planning: { noul: 0.22 }, intent: { choice: 'practical', confidence: 0.9 } }, usage: { input_tokens: 400 } };
  assert.deepEqual(parseJev(body, 0.3), { p: 0.22, needsPlanning: false, intent: 'practical', confidence: 0.9 });
  assert.equal(parseJev(body, 0.2).needsPlanning, true);
  assert.equal(parseJev({ answers: { needs_planning: { noul: 0.9 }, intent: { choice: 'other' } } }, 0.3).intent, null);
  assert.throws(() => parseJev({ answers: {} }, 0.3));
});

test('the Model Studio intent model answers with one tag letter', () => {
  assert.match(tongyiSystem(), /Just reply with the chosen tag/);
  assert.equal(parseTongyi('A'), 'plan');
  assert.equal(parseTongyi(' E\n'), 'chat');
  assert.equal(parseTongyi('Z'), null);
});

test('an LLM classifier reply must carry needs_planning', () => {
  assert.deepEqual(parseLlm('```json\n{"needs_planning": false, "intent": "practical"}\n```'), { needsPlanning: false, intent: 'practical' });
  assert.deepEqual(parseLlm('{"needs_planning": true, "intent": "nonsense"}'), { needsPlanning: true, intent: null });
  assert.throws(() => parseLlm('{"intent":"plan"}'));
});

test('prices: Jev bills input only, DashScope per million tokens', () => {
  assert.equal(priceOf('typesafe/jev-1.14.0', 1_000_000, 999), 0.042 * 7.2);
  assert.equal(priceOf('dashscope/qwen4-max', 1_000_000, 1_000_000), 40);
  assert.equal(priceOf('unknown/model', 5, 5), 0);
});

test('gate stats count a skipped planning message as the costly miss', () => {
  const rows = [
    { classifier: 'jev', label: 'planning' as const, needs_planning: true, p: 0.9, latency_ms: 100, cost_cny: 0.001 },
    { classifier: 'jev', label: 'planning' as const, needs_planning: true, p: 0.25, latency_ms: 300, cost_cny: 0.001 },
    { classifier: 'jev', label: 'consult' as const, needs_planning: false, p: 0.05, latency_ms: 200, cost_cny: 0.001 },
    { classifier: 'jev', label: 'consult' as const, needs_planning: null, p: null, latency_ms: null, cost_cny: null },
  ];
  const at3 = gateStats(rows, 0.3);
  assert.equal(at3.n, 3);
  assert.equal(at3.errors, 1);
  assert.equal(at3.planningMissed, 1);
  assert.equal(at3.skipRate, 1);
  const at2 = gateStats(rows, 0.2);
  assert.equal(at2.planningMissed, 0);
  assert.equal(skips({ needs_planning: false, p: null }), true);
  assert.equal(percentile([300, 100, 200], 50), 200);
  assert.equal(percentile([], 50), null);
  assert.equal(missBound(0, 300), 0.01);
});

test('the verdict needs zero misses, enough planning samples and clearly more skips than the rule', () => {
  const base = { n: 200, errors: 0, planning: 120, consult: 80, consultSkipped: 48, skipRate: 0.6, accuracy: 0.9, p50: 1, p95: 2, costPer1000: 0.1 };
  assert.equal(gateVerdict({ ...base, planningMissed: 1 }, 0.19).level, 'bad');
  assert.equal(gateVerdict({ ...base, planningMissed: 0, planning: 40 }, 0.19).level, 'warn');
  assert.equal(gateVerdict({ ...base, planningMissed: 0, skipRate: 0.3 }, 0.19).level, 'warn');
  assert.equal(gateVerdict({ ...base, planningMissed: 0 }, 0.19).level, 'good');
});

test('pipeline stats pair each route with direct on the same round', () => {
  const stats = pipelineStats([
    { round_id: 'r1', pipeline: 'direct', composite: 70, total_ms: 5000, cost_cny: 0.02 },
    { round_id: 'r1', pipeline: 'route:jev', composite: 74, total_ms: 5400, cost_cny: 0.021 },
    { round_id: 'r2', pipeline: 'direct', composite: 60, total_ms: 6000, cost_cny: 0.02 },
    { round_id: 'r2', pipeline: 'route:jev', composite: 58, total_ms: 6500, cost_cny: 0.021 },
    { round_id: 'r3', pipeline: 'route:jev', composite: 90, total_ms: 6500, cost_cny: 0.021 },
  ]);
  const jev = stats.find((s) => s.pipeline === 'route:jev')!;
  assert.equal(jev.n, 3);
  assert.equal(jev.paired, 2);
  assert.equal(jev.deltaVsDirect, 1);
  assert.equal(stats.find((s) => s.pipeline === 'direct')!.deltaVsDirect, null);
});
