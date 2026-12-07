import { test } from 'node:test';
import assert from 'node:assert/strict';
import { retryBudgetMs, retryReason, RETRY_MAX_TOKENS } from '../lib/max-retry.ts';

test('only an empty max reply ending in length or stop gets the low retry (#2506)', () => {
  assert.equal(retryReason({ text: '', finishReason: 'length' }), 'length');
  assert.equal(retryReason({ text: '  \n', finishReason: 'stop' }), 'empty');
  assert.equal(retryReason({ text: 'Take the train', finishReason: 'length' }), null); // text already shown: stays cut
  assert.equal(retryReason({ text: 'Take the train', finishReason: 'stop' }), null);
  assert.equal(retryReason({ text: '', finishReason: 'content-filter' }), null);
  assert.equal(RETRY_MAX_TOKENS, 5632);
});

test('the retry gets min(90 s − elapsed, 60 s), and none under 15 s', () => {
  assert.equal(retryBudgetMs(10_000), 60_000);
  assert.equal(retryBudgetMs(30_000), 60_000);
  assert.equal(retryBudgetMs(50_000), 40_000);
  assert.equal(retryBudgetMs(75_000), 15_000);
  assert.equal(retryBudgetMs(75_001), null);
  assert.equal(retryBudgetMs(95_000), null);
});
