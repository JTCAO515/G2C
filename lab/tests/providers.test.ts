import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ANSWER_MODELS, AUTHOR_MODELS, GEMINI_ARGON, GEMINI_CARBON, JUDGE_MODELS, REPORT_REVIEWERS, modelRole, permitted } from '../lib/model-policy.ts';
import { arkEndpoints, googleThinkingLevel, languageModel, modelAllowed, providerReady, thinkingFields, thinkingMode } from '../lib/providers.ts';

test('ARK_ENDPOINTS maps model names to endpoints', () => {
  assert.deepEqual(arkEndpoints(''), {});
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro=ep-20261202-abc, doubao-seed-2-1-lite = ep-20261202-def'),
    { 'doubao-seed-2-1-pro': 'ep-20261202-abc', 'doubao-seed-2-1-lite': 'ep-20261202-def' });
  assert.deepEqual(arkEndpoints('doubao-seed-2-1-pro:ep-1;bad;=ep-2'), { 'doubao-seed-2-1-pro': 'ep-1' });
});

test('contestants without a depth keep the model default; a depth is sent explicitly', () => {
  assert.deepEqual(thinkingFields('deepseek', false), {}); // references keep DeepSeek's default thinking
  assert.deepEqual(thinkingFields('deepseek', undefined, 'off'), { thinking: { type: 'disabled' } });
  assert.deepEqual(thinkingFields('deepseek', true, 'low'), { thinking: { type: 'enabled' }, reasoning_effort: 'low' });
  assert.deepEqual(thinkingFields('deepseek', true, 'high'), { thinking: { type: 'enabled' }, reasoning_effort: 'max' });
  assert.deepEqual(thinkingFields('volcengine', false), { thinking: { type: 'disabled' } });
  assert.deepEqual(thinkingFields('volcengine', true, 'medium'), { thinking: { type: 'enabled' }, reasoning_effort: 'medium' });
  assert.deepEqual(thinkingFields('dashscope', false), { enable_thinking: false });
  assert.deepEqual(thinkingFields('dashscope', true, 'low'), { enable_thinking: true, thinking_budget: 1024 });
  assert.deepEqual(thinkingFields('zhipu', false), {}); // GLM-5.3 refuses "disabled"
  assert.deepEqual(thinkingFields('zhipu', true, 'high'), { reasoning_effort: 'high' });
});

test('retired providers cannot construct clients or enter the runtime roster', () => {
  for (const model of ['openai/gpt-6.2-sol', 'zhipu/glm-5.3', 'typesafe/jev', 'volcengine/doubao-seed-2-1-pro']) {
    assert.equal(modelAllowed(model), false);
    assert.equal(providerReady(model), false);
    assert.throws(() => languageModel(model, false), /不在 Lab 的运行名单/);
  }
});

test('Hy4 Flash and Kimi K2.6 use their documented on/off parameters', () => {
  assert.equal(modelAllowed('hunyuan/hy4-flash'), true);
  assert.equal(modelAllowed('moonshot/kimi-k2.6'), true);
  assert.deepEqual(thinkingFields('hunyuan', false, 'off'), { reasoning_effort: 'no_think' });
  assert.deepEqual(thinkingFields('hunyuan', true, 'high'), { reasoning_effort: 'high' });
  assert.deepEqual(thinkingFields('moonshot', false, 'off'), { thinking: { type: 'disabled' } });
  assert.deepEqual(thinkingFields('moonshot', true, 'high'), { thinking: { type: 'enabled' } });
});

test('evaluation roles are disjoint and Qwen Flash uses its three native reasoning levels', () => {
  for (const model of ANSWER_MODELS) {
    assert.ok(permitted(model, 'answer'));
    assert.equal(permitted(model, 'judge'), false);
    assert.equal(permitted(model, 'author'), false);
  }
  for (const model of JUDGE_MODELS) {
    assert.ok(permitted(model, 'judge'));
    assert.equal(permitted(model, 'answer'), false);
    assert.equal(permitted(model, 'report_review'), REPORT_REVIEWERS.includes(model));
    assert.equal(permitted(model, 'author'), AUTHOR_MODELS.includes(model));
  }
  assert.deepEqual(thinkingFields('dashscope', true, 'low', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'low' });
  assert.deepEqual(thinkingFields('dashscope', true, 'medium', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'medium' });
  assert.deepEqual(thinkingFields('dashscope', true, 'high', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'xhigh' });
});

test('the thinking mode label says what the provider really does', () => {
  assert.equal(thinkingMode('deepseek/deepseek-v4-pro', false, null), '默认思考（high）');
  assert.equal(thinkingMode('deepseek/deepseek-v4-pro', true, 'high'), '思考 max');
  assert.equal(thinkingMode('dashscope/qwen3.8-flash', false, null), '不思考');
  assert.equal(thinkingMode('openai/gpt-6.2-sol', false, null), '最低推理（low）');
  assert.equal(thinkingMode('zhipu/glm-5.3', false, null), '默认思考（关不掉）');
});

test('flagship workflow roles remain separate, and Gemini judges use a supported minimum', () => {
  for (const purpose of ['generate', 'reflect', 'analyze', 'synthesize']) {
    assert.equal(modelRole(purpose), 'author');
    assert.ok(permitted(GEMINI_CARBON, modelRole(purpose)));
  }
  assert.equal(modelRole('distill'), 'answer');
  assert.equal(permitted(GEMINI_ARGON, 'judge'), true);
  assert.equal(permitted(GEMINI_ARGON, 'author'), false);
  assert.equal(googleThinkingLevel(GEMINI_ARGON, 'off'), 'low');
  assert.equal(googleThinkingLevel(GEMINI_CARBON, 'off'), 'low');
  assert.equal(googleThinkingLevel(GEMINI_CARBON, 'high'), 'high');
});
