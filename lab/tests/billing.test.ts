import { test } from 'node:test';
import assert from 'node:assert/strict';

test('the errors providers send when the account has no money pause the lab; others do not', async () => {
  const { billingBlocked } = await import('../lib/billing.ts');
  for (const error of [
    'HTTP 402 insufficient_balance: Insufficient Balance', // DeepSeek
    'HTTP 400 Arrearage: Access denied, please make sure your account is in good standing.', // Bailian
    'HTTP 400 invalid_request_error: Your credit balance is too low to access the Anthropic API.', // Anthropic
    'HTTP 429 insufficient_quota: You exceeded your current quota', 'HTTP 402: Payment Required', '账户余额不足',
  ]) assert.equal(billingBlocked(error), true, error);
  for (const error of ['HTTP 429 rate_limit_error: slow down', 'HTTP 500: overloaded', 'empty reply', undefined]) {
    assert.equal(billingBlocked(error), false, String(error));
  }
});
