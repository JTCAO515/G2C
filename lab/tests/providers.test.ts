import { test } from 'node:test';
import assert from 'node:assert/strict';
import { arkEndpoints, languageModel, thinkingFields } from '../lib/providers.ts';

test('ARK_ENDPOINTS maps model names to endpoints', () => {
  assert.deepEqual(arkEndpoints(''), {});
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro=ep-20261202-abc, doubao-seed-2-1-lite = ep-20261202-def'),
    { 'doubao-seed-2-1-pro': 'ep-20261202-abc', 'doubao-seed-2-1-lite': 'ep-20261202-def' });
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro:ep-1;bad;=ep-2'), { 'doubao-seed-2-1-pro': 'ep-1' });
});

test('thinking off is sent explicitly where the model would otherwise think', () => {
  assert.deepEqual(thinkingFields('deepseek', false), { thinking: { type: 'disabled' } });
  assert.deepEqual(thinkingFields('deepseek', true), { thinking: { type: 'enabled' } });
  assert.deepEqual(thinkingFields('deepseek', undefined), {});
  assert.deepEqual(thinkingFields('volcengine', false), { thinking: { type: 'disabled' } });
  assert.deepEqual(thinkingFields('dashscope', false), { enable_thinking: false });
  assert.deepEqual(thinkingFields('dashscope', undefined, 'low'), { enable_thinking: true, thinking_budget: 1024 });
  assert.deepEqual(thinkingFields('zhipu', false), {}); // GLM-5.3 refuses "disabled"
});

test('Gemini with thinking off asks for the minimal thinking level', () => {
  process.env.GOOGLE_GENERATIVE_AI_API_KEY ||= 'test-key';
  const off = { google: { thinkingConfig: { thinkingLevel: 'minimal' } } };
  assert.deepEqual(languageModel('google/gemini-3.5-flash', false).providerOptions, off);
  assert.deepEqual(languageModel('google/gemini-4-argon', undefined, 'off').providerOptions, off);
  assert.equal(languageModel('google/gemini-4-argon', true).providerOptions, undefined);
  assert.equal(languageModel('google/gemini-4-argon', undefined).providerOptions, undefined);
});
