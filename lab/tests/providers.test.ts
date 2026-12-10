import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ANSWER_MODELS, AUTHOR_MODELS, CLAUDE_OPUS, COMPARISON_JURY, GEMINI_ARGON, GEMINI_CARBON, GPT_ASTRA, JUDGE_MODELS, comparisonJudges, QWEN_MAX, REPORT_REVIEWERS, modelRole, permitted } from '../lib/model-policy.ts';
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

test('models that left the line-up on 2026-12-07 cannot be called; Claude goes through its own SDK', () => {
  // GPT-6.2 Astra left on 12-07 and came back as a judge on 12-10 (JT); Sol stays out.
  for (const model of ['hunyuan/hy4-flash', 'moonshot/kimi-k2.6', 'dashscope/qwen3.8-flash', GEMINI_CARBON, 'openai/gpt-6.2-sol']) {
    assert.equal(modelAllowed(model), false, model);
  }
  assert.equal(modelAllowed(CLAUDE_OPUS), true);
  assert.equal(modelAllowed(QWEN_MAX), true);
  assert.equal(modelAllowed('deepseek/deepseek-flash'), true);
  assert.throws(() => languageModel(CLAUDE_OPUS, false), /anthropic-ai\/sdk/);
  assert.deepEqual(thinkingFields('hunyuan', false, 'off'), { reasoning_effort: 'no_think' });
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

test('Claude Opus 5.5 and Qwen 4 Max hold every evaluator role, GPT-6.2 Astra only judges; Gemini no longer judges', () => {
  for (const purpose of ['generate', 'reflect', 'analyze', 'synthesize']) {
    assert.equal(modelRole(purpose), 'author');
    assert.ok(permitted(CLAUDE_OPUS, modelRole(purpose)));
    assert.ok(permitted(QWEN_MAX, modelRole(purpose)));
    assert.equal(permitted(GEMINI_CARBON, modelRole(purpose)), false);
    assert.equal(permitted(GPT_ASTRA, modelRole(purpose)), false);
  }
  assert.ok(permitted(GPT_ASTRA, 'judge'));
  assert.equal(permitted(GPT_ASTRA, 'report_review'), false);
  assert.equal(permitted(GPT_ASTRA, 'answer'), false);
  assert.ok(modelAllowed(GPT_ASTRA));
  // Controlled comparisons keep the two judges every earlier comparison round had.
  assert.deepEqual([...COMPARISON_JURY], [CLAUDE_OPUS, QWEN_MAX]);
  assert.ok(COMPARISON_JURY.every((model) => JUDGE_MODELS.includes(model)));
  // GPT scores comparison rounds when it can; without it the round still runs; without Claude or Qwen it is no comparison.
  assert.deepEqual(comparisonJudges([GPT_ASTRA, QWEN_MAX, CLAUDE_OPUS]), [CLAUDE_OPUS, QWEN_MAX, GPT_ASTRA]);
  assert.deepEqual(comparisonJudges([QWEN_MAX, CLAUDE_OPUS]), [CLAUDE_OPUS, QWEN_MAX]);
  assert.equal(comparisonJudges([CLAUDE_OPUS, GPT_ASTRA]), null);
  assert.equal(modelRole('distill'), 'answer');
  assert.equal(permitted(GEMINI_ARGON, 'judge'), false);
  assert.ok(permitted(CLAUDE_OPUS, 'judge') && permitted(QWEN_MAX, 'judge'));
  assert.ok(permitted(CLAUDE_OPUS, 'report_review') && permitted(QWEN_MAX, 'report_review'));
  assert.equal(googleThinkingLevel(GEMINI_CARBON, 'off'), 'low');
});
