import { test } from 'node:test';
import assert from 'node:assert/strict';

test('all 5 active providers billing, quota, 402 and 401 errors are classified as clean skips; transient errors are not', async () => {
  const { billingBlocked, detectBillingSkip, isSkippedNoCredit, ModelSkippedNoCredit, NO_CREDIT_COOLDOWN_HOURS } = await import('../lib/billing.ts');

  assert.equal(NO_CREDIT_COOLDOWN_HOURS, 6);

  const noCreditCases = [
    // OpenAI
    'HTTP 429 insufficient_quota: You exceeded your current quota',
    'HTTP 400 billing_hard_limit_reached: Billing hard limit has been reached',
    'HTTP 402: Payment Required',
    'HTTP 400: You have no credits remaining on this account',
    // Google Gemini
    'HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded for quota metric',
    'HTTP 403: billing account is disabled or delinquent',
    // DashScope / Qwen
    'HTTP 400 Arrearage: Access denied, please make sure your account is in good standing.',
    'HTTP 429 AllocationQuota: free tier exhausted',
    'HTTP 400 InsufficientBalance: 账户余额不足',
    'HTTP 400 InsufficientBalance',
    'InsufficientBalance: please top up your account',
    '欠费停服，请先充值',
    '当前额度已用完',
    // DeepSeek
    'HTTP 402 insufficient_balance: Insufficient Balance',
    // Tencent Hunyuan
    'HTTP 400 ResourceInsufficient: account resource insufficient',
    'HTTP 400 NoBalance: no balance left',
    'HTTP 400 InsufficientBalance: 额度不足',
    // Google daily / free tier / limit:0 quota exhaustion
    'HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded for requests per day (RPD)',
    'HTTP 429 RESOURCE_EXHAUSTED: free tier quota exhausted',
    'HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded for quota metric "tokens per minute", limit: 0',
  ];
  for (const error of noCreditCases) {
    assert.equal(billingBlocked(error), true, error);
    const info = detectBillingSkip(error);
    assert.ok(info && (info.reason === 'no_credit' || info.reason === 'quota_exhausted'), `${error} => ${JSON.stringify(info)}`);
  }

  const invalidKeyCases = [
    'HTTP 401 invalid_api_key: Incorrect API key provided: sk-…',
    'HTTP 400 API_KEY_INVALID: API key not valid. Please pass a valid API key.',
    'HTTP 401 authentication_error: invalid x-api-key',
    'AuthenticationError: Invalid credentials',
    'HTTP 401 UNAUTHENTICATED',
  ];
  for (const error of invalidKeyCases) {
    assert.equal(billingBlocked(error), true, error);
    assert.equal(detectBillingSkip(error)?.reason, 'invalid_key', error);
  }

  // Transient rate limits, RPM/TPM RESOURCE_EXHAUSTED 429s, 5xx, empty replies must NOT be misclassified as billing/key skips.
  for (const error of [
    'HTTP 429 rate_limit_error: slow down',
    'HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded for quota metric "Generate Content API requests per minute"',
    'HTTP 429 RESOURCE_EXHAUSTED: Rate limit exceeded (RPM)',
    'HTTP 429 RESOURCE_EXHAUSTED: tokens per minute (TPM) limit exceeded',
    'HTTP 429 RESOURCE_EXHAUSTED: Too many requests per second, please retry later',
    'HTTP 500: overloaded',
    'empty reply',
    undefined,
  ]) {
    assert.equal(billingBlocked(error), false, String(error));
    assert.equal(detectBillingSkip(error), null, String(error));
  }

  const err = new ModelSkippedNoCredit({ model: 'openai/gpt-6.3-astra', reason: 'no_credit', detail: 'HTTP 402' });
  assert.equal(isSkippedNoCredit(err), true);
  assert.deepEqual(err.models, ['openai/gpt-6.3-astra']);
  assert.deepEqual(err.providers, ['openai']);
  assert.equal(isSkippedNoCredit(new Error('normal error')), false);
});
