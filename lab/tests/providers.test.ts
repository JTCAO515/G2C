import { readFile } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const libRoot = new URL('../lib/', import.meta.url).href;
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(libRoot) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
});
import {
  ANSWER_MODELS, AUTHOR_MODELS, CLAUDE_OPUS, CLAUDE_SONNET, COMPARISON_JURY,
  DEEPSEEK_FLASH, DEEPSEEK_PRO, EVALUATOR_POLICY, FOCUS_SCREEN_JUDGE, FOCUS_SCREEN_JUDGES,
  GEMINI_ARGON, GEMINI_CARBON, GPT_ASTRA, GPT_ASTRA_63, GPT_SOL, HY4, HY4_FLASH,
  JUDGE_MODELS, QWEN_FLASH, QWEN_MAX, REPORT_REVIEWERS, comparisonJudges, modelRole, permitted,
} from '../lib/model-policy.ts';
import { ACTIVE_PROVIDERS, arkEndpoints, googleThinkingLevel, isActiveProvider, languageModel, modelAllowed, providerReady, splitModel, thinkingFields, thinkingMode } from '../lib/providers.ts';
import { priceFor } from '../lib/pricing.ts';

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
  assert.deepEqual(thinkingFields('hunyuan', false, 'off'), { reasoning_effort: 'no_think' });
});

test('ACTIVE_PROVIDERS is strictly locked to 5 providers; Anthropic, Volcengine, Zhipu and Moonshot are rejected', () => {
  assert.deepEqual([...ACTIVE_PROVIDERS], ['openai', 'google', 'dashscope', 'deepseek', 'hunyuan']);
  for (const forbidden of ['anthropic', 'volcengine', 'zhipu', 'moonshot', 'typesafe']) {
    assert.equal(isActiveProvider(forbidden), false, forbidden);
  }
  for (const model of [
    CLAUDE_OPUS, CLAUDE_SONNET, 'anthropic/claude-haiku-4',
    'volcengine/doubao-seed-2-1-pro', 'zhipu/glm-5.3', 'moonshot/kimi-k2.6',
    'typesafe/jev', GPT_ASTRA,
  ]) {
    assert.equal(modelAllowed(model), false, model);
    assert.equal(providerReady(model), false, model);
    assert.throws(() => languageModel(model, false), /不在 Lab 的运行名单/, model);
  }
});

test('5-provider lineup roles and priority orders match the specification', () => {
  assert.equal(EVALUATOR_POLICY, 'five-provider-no-anthropic-v1');
  assert.deepEqual([...ANSWER_MODELS], [DEEPSEEK_FLASH]);
  assert.deepEqual([...JUDGE_MODELS], [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4]);
  assert.deepEqual([...AUTHOR_MODELS], [GEMINI_ARGON, GPT_ASTRA_63, QWEN_MAX, HY4, DEEPSEEK_PRO]);
  assert.deepEqual([...REPORT_REVIEWERS], [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4]);
  assert.deepEqual([...FOCUS_SCREEN_JUDGES], [GEMINI_CARBON, GPT_SOL, HY4_FLASH, QWEN_FLASH]);
  assert.equal(FOCUS_SCREEN_JUDGE, GEMINI_CARBON);

  for (const model of [
    ...ANSWER_MODELS, ...JUDGE_MODELS, ...AUTHOR_MODELS, ...REPORT_REVIEWERS, ...FOCUS_SCREEN_JUDGES,
  ]) {
    assert.equal(modelAllowed(model), true, model);
  }

  for (const model of ANSWER_MODELS) {
    assert.ok(permitted(model, 'answer'));
    assert.equal(permitted(model, 'judge'), false);
    assert.equal(permitted(model, 'author'), false);
  }
  for (const purpose of ['generate', 'reflect', 'analyze', 'synthesize']) {
    assert.equal(modelRole(purpose), 'author');
    assert.ok(permitted(GEMINI_ARGON, modelRole(purpose)));
    assert.ok(permitted(DEEPSEEK_PRO, modelRole(purpose)));
    assert.equal(permitted(DEEPSEEK_FLASH, modelRole(purpose)), false);
    assert.equal(permitted(CLAUDE_OPUS, modelRole(purpose)), false);
  }
  // Controlled comparisons pick first 2 healthy distinct-vendor models from JUDGE_MODELS (DashScope after OpenAI/Google).
  assert.deepEqual([...COMPARISON_JURY], []);
  assert.deepEqual(comparisonJudges([HY4, QWEN_MAX, GEMINI_ARGON, GPT_ASTRA_63]), [GPT_ASTRA_63, GEMINI_ARGON]);
  assert.deepEqual(comparisonJudges([HY4, QWEN_MAX, GEMINI_ARGON]), [GEMINI_ARGON, QWEN_MAX]);
  assert.deepEqual(comparisonJudges([HY4, QWEN_MAX]), [QWEN_MAX, HY4]);
  assert.equal(comparisonJudges([GPT_ASTRA_63]), null);
  assert.equal(comparisonJudges([CLAUDE_OPUS, CLAUDE_SONNET]), null);
  assert.equal(googleThinkingLevel(GEMINI_CARBON, 'off'), 'low');
});

test('Qwen Flash uses its three native reasoning levels and thinkingMode labels stay accurate', () => {
  assert.deepEqual(thinkingFields('dashscope', true, 'low', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'low' });
  assert.deepEqual(thinkingFields('dashscope', true, 'medium', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'medium' });
  assert.deepEqual(thinkingFields('dashscope', true, 'high', 'dashscope/qwen3.8-flash'),
    { enable_thinking: true, preserve_thinking: false, reasoning_effort: 'xhigh' });
  assert.equal(thinkingMode('deepseek/deepseek-v4-pro', false, null), '默认思考（high）');
  assert.equal(thinkingMode('deepseek/deepseek-v4-pro', true, 'high'), '思考 max');
  assert.equal(thinkingMode('dashscope/qwen3.8-flash', false, null), '不思考');
  assert.equal(thinkingMode('openai/gpt-6.2-sol', false, null), '最低推理（low）');
  assert.equal(thinkingMode('zhipu/glm-5.3', false, null), '默认思考（关不掉）');
});

test('5-provider whitelist audit: all 10 active models priced, env example clean, zero Anthropic active config', async () => {
  const activeModels = [...new Set([
    ...ANSWER_MODELS, ...JUDGE_MODELS, ...AUTHOR_MODELS, ...REPORT_REVIEWERS, ...FOCUS_SCREEN_JUDGES,
  ])];
  assert.equal(activeModels.length, 10);
  const providersCovered = new Set<string>();
  for (const model of activeModels) {
    const { provider } = splitModel(model);
    assert.ok(provider && isActiveProvider(provider.id), `non-active provider in roster: ${model}`);
    assert.notEqual(provider.id, 'anthropic');
    assert.ok(priceFor(model), `missing pricing for active model: ${model}`);
    providersCovered.add(provider.id);
  }
  assert.deepEqual([...providersCovered].sort(), [...ACTIVE_PROVIDERS].sort());

  const envExample = await readFile(new URL('../.env.example', import.meta.url), 'utf8');
  assert.doesNotMatch(envExample, /ANTHROPIC_API_KEY|ARK_API_KEY|ZHIPU_API_KEY|MOONSHOT_API_KEY/);
  for (const envVar of ['OPENAI_API_KEY=', 'GOOGLE_GENERATIVE_AI_API_KEY=', 'DASHSCOPE_API_KEY=', 'DEEPSEEK_API_KEY=', 'HUNYUAN_API_KEY=']) {
    assert.ok(envExample.includes(envVar), `missing ${envVar} in lab/.env.example`);
  }

  const classifiersSrc = await readFile(new URL('../lib/decision/classifiers.ts', import.meta.url), 'utf8');
  assert.match(classifiersSrc, /answerModel:\s*DEEPSEEK_FLASH/);
  assert.match(classifiersSrc, /classifiers:\s*\[\]/);
  assert.match(classifiersSrc, /const TYPESAFE_DISABLED\s*=\s*true/);
  assert.match(classifiersSrc, /const ALIYUN_DISABLED\s*=\s*true/);

  const harnessPageSrc = await readFile(new URL('../app/(lab)/harness/[id]/page.tsx', import.meta.url), 'utf8');
  assert.doesNotMatch(harnessPageSrc, /现为\s*Opus|之前有千问和\s*Opus/);

  const contestantsPageSrc = await readFile(new URL('../app/(lab)/contestants/page.tsx', import.meta.url), 'utf8');
  assert.doesNotMatch(contestantsPageSrc, /volcengine\/|zhipu\/|anthropic\/|deepseek\/deepseek-v4-pro/);
});

test('runJev and runTongyi refuse calls at function level even when API keys are set', async () => {
  const { classifier, DEFAULT_DECISION_SETTINGS } = await import('../lib/decision/classifiers.ts');
  assert.deepEqual(DEFAULT_DECISION_SETTINGS.classifiers, []);
  const prevTypesafe = process.env.TYPESAFE_API_KEY;
  const prevDash = process.env.DASHSCOPE_API_KEY;
  process.env.TYPESAFE_API_KEY = 'fake-test-key';
  process.env.DASHSCOPE_API_KEY = 'fake-test-key';
  try {
    const jev = classifier('jev');
    assert.ok(jev);
    assert.equal(jev.ready(), false);
    await assert.rejects(
      () => jev.run([], 'Plan a 3-day trip to Beijing', DEFAULT_DECISION_SETTINGS),
      /已停用 TypeSafe Jev/,
    );
    const tongyi = classifier('tongyi-intent');
    assert.ok(tongyi);
    assert.equal(tongyi.ready(), false);
    await assert.rejects(
      () => tongyi.run([], 'Plan a 3-day trip to Beijing', DEFAULT_DECISION_SETTINGS),
      /已停用阿里云/,
    );
  } finally {
    if (prevTypesafe === undefined) delete process.env.TYPESAFE_API_KEY;
    else process.env.TYPESAFE_API_KEY = prevTypesafe;
    if (prevDash === undefined) delete process.env.DASHSCOPE_API_KEY;
    else process.env.DASHSCOPE_API_KEY = prevDash;
  }
});
