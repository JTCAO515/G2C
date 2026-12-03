import { test } from 'node:test';
import assert from 'node:assert/strict';
import { costCny, PRICES, priceFor, USD_CNY } from '../lib/pricing.ts';
import { DEFAULT_CONTESTANTS } from '../lib/config.ts';

const close = (a: number | null, b: number) => assert.ok(a !== null && Math.abs(a - b) < 1e-9, `${a} ≠ ${b}`);

test('cost is input plus output at the per-million price', () => {
  close(costCny('dashscope/qwen3.8-flash', 1_000_000, 1_000_000), 0.8 + 2.7);
  close(costCny('dashscope/qwen4-max', 3000, 400), (3000 * 10 + 400 * 30) / 1e6);
});

test('cached input tokens are part of the input and billed at the cache price', () => {
  // 1,000 input of which 800 cached: 200 × 9 + 800 × 0.3, plus 100 output × 27.
  close(costCny('deepseek/deepseek-v4-pro', 1000, 100, 800), (200 * 9 + 800 * 0.3 + 100 * 27) / 1e6);
  // A model without a cache price bills cached tokens as ordinary input; more cached than input is capped.
  close(costCny('dashscope/qwen3.8-flash', 1000, 0, 5000), (1000 * 0.8) / 1e6);
});

test('USD prices are converted, Jev bills input only, unknown models have no price', () => {
  close(costCny('openai/gpt-6.2-sol', 1_000_000, 0), 2 * USD_CNY);
  close(costCny('typesafe/jev-anything', 1_000_000, 1_000_000), 0.042 * USD_CNY);
  assert.equal(costCny('nobody/model', 10, 10), null);
});

test('every built-in contestant model has a price', () => {
  for (const c of DEFAULT_CONTESTANTS) assert.ok(priceFor(c.model), c.model);
  for (const p of Object.values(PRICES)) assert.ok(p.input >= 0 && p.output >= 0 && p.checked);
});

test('the production model has its own daily limit, never below the shared one', async () => {
  const { callLimit, PRODUCTION_MODEL } = await import('../lib/config.ts');
  assert.equal(callLimit(PRODUCTION_MODEL, { dailyCallLimit: 1000, liveCallLimit: 5000 }), 5000);
  assert.equal(callLimit(PRODUCTION_MODEL, { dailyCallLimit: 1000, liveCallLimit: 500 }), 1000);
  assert.equal(callLimit('dashscope/qwen4-max', { dailyCallLimit: 1000, liveCallLimit: 5000 }), 1000);
});

test('the live Lio is DeepSeek Flash at thinking low, and only domestic models answer', async () => {
  const { isLive, DEFAULT_CONTESTANTS, DEFAULT_SETTINGS, LIVE_ID } = await import('../lib/config.ts');
  assert.ok(isLive({ model: 'deepseek/deepseek-flash', depth: 'low' }));
  assert.ok(!isLive({ model: 'deepseek/deepseek-flash', depth: null }));
  assert.ok(!isLive({ model: 'dashscope/qwen3.8-flash', depth: null }));
  const live = DEFAULT_CONTESTANTS.find((c) => c.id === LIVE_ID);
  assert.ok(live && isLive(live) && live.thinking);
  for (const c of DEFAULT_CONTESTANTS) assert.ok(/^(dashscope|deepseek|volcengine)\//.test(c.model), c.model);
  // A judge never scores its own vendor, so a DeepSeek judge could not score the live Lio.
  assert.ok(!DEFAULT_SETTINGS.judges.some((m) => m.startsWith('deepseek/')));
  const all = [DEFAULT_SETTINGS.judges, DEFAULT_SETTINGS.generators, DEFAULT_SETTINGS.reflectors, DEFAULT_SETTINGS.analysts, DEFAULT_SETTINGS.synthesizers].flat();
  assert.ok(!all.some((m) => m.startsWith('zhipu/')));
});
