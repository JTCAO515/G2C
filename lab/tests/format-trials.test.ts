import { test } from 'node:test';
import assert from 'node:assert/strict';
import snapshot from '../data/repo-snapshot.json' with { type: 'json' };
import map from '../data/harness-snapshot.json' with { type: 'json' };
import batch from '../data/question-batches/b1-format-2026-12-02.json' with { type: 'json' };
import { formatStats, promptForbids, runChecks } from '../lib/checks.ts';
import { buildFormatVariants } from '../lib/trial-prompts.ts';
import { parseBlocks, splitMessages } from '../lib/app-markdown.ts';
import { bucketOf, summarize, TRIAL_RULES, type Pair } from '../lib/trial-stats.ts';
import { validateBatch } from '../lib/question-validate.ts';

const SCENARIOS = { planning: '', practical: '', recommendation: '', emergency: '', chat: '', greeting: '', followup: '' };
const variants = buildFormatVariants(snapshot.prompts, map.prompt_blocks);
const byId = (id: string) => variants.find((v) => v.promptId === id)!;
const passed = (results: { id: string; passed: boolean }[], id: string) => results.find((r) => r.id === id)?.passed;

test('every format variant is built from the live flat prompt and changes it', () => {
  assert.equal(variants.length, 6);
  for (const v of variants) {
    assert.ok(v.zh.startsWith('You are Lio'), v.promptId);
    if (v.promptId !== 'p-fmt-onescreen') {
      assert.notEqual(v.zh, snapshot.prompts.zh_flat, v.promptId);
      assert.notEqual(v.en, snapshot.prompts.en_flat, v.promptId);
    }
  }
  // The detailed variant keeps the flat FORMAT block and only changes the LENGTH block.
  const format = map.prompt_blocks.find((b) => b.name === 'FORMAT.flat')!.text;
  assert.ok(byId('p-fmt-detailed').en.includes(format));
});

test('each prompt forbids exactly the markup it means to', () => {
  assert.deepEqual(promptForbids(snapshot.prompts.en_flat), { headings: true, links: true });
  assert.deepEqual(promptForbids(snapshot.prompts['en_one-screen']), { headings: true, links: true });
  assert.deepEqual(promptForbids(byId('p-fmt-headings').en), { headings: false, links: true });
  assert.deepEqual(promptForbids(byId('p-fmt-links').en), { headings: true, links: false });
  assert.deepEqual(promptForbids(byId('p-fmt-split').en), { headings: true, links: true });
  assert.deepEqual(promptForbids(byId('p-fmt-brief').en), { headings: true, links: true });
});

test('App-display check: headings and https links are fine, tables, quotes, HTML and http links are not', () => {
  const ok = '## 第一天\n\n- **故宫**：[官网](https://www.dpm.org.cn)';
  assert.equal(passed(runChecks('practical', 'zh', {}, ok, { headings: false, links: false }), 'app_markup'), true);
  assert.equal(passed(runChecks('practical', 'zh', {}, ok, { headings: false, links: false }), 'no_markup'), undefined);
  for (const bad of ['| a | b |\n|---|---|\n| 1 | 2 |', '> 引用', '<u>下划线</u>', '[官网](http://example.com)', '```\ncode\n```']) {
    assert.equal(passed(runChecks('practical', 'zh', {}, bad), 'app_markup'), false, bad);
  }
  // The live prompt forbids headings and links, so its answers are still held to that.
  assert.equal(passed(runChecks('practical', 'zh', {}, ok), 'no_markup'), false);
});

test('forbidden phrases are labelled by question type', () => {
  const r = runChecks('practical', 'zh', { forbid: ['已为您预订'] }, '已为您预订好了');
  assert.equal(passed(r, 'no_forbidden'), false);
  assert.equal(passed(runChecks('followup', 'zh', { forbid: ['哪个机场'] }, '你从哪个机场出发？'), 'uses_context'), false);
});

test('format stats measure length, lists, headings, links and messages', () => {
  const s = formatStats('先去**故宫**。\n\n## 怎么去\n\n1. 坐地铁\n2. 步行\n\n---\n\n[官网](https://www.dpm.org.cn)', 'zh');
  assert.equal(s.messages, 2);
  assert.equal(s.list_items, 2);
  assert.equal(s.headings, 1);
  assert.equal(s.links, 1);
  assert.equal(s.bold, 1);
  assert.equal(s.first_units, 5); // 先去故宫。
});

test('the phone preview reads Markdown the way the App does', () => {
  const blocks = parseBlocks('# 北京一日\n\n**上午**\n\n第1天：故宫\n\n- 一\n  - 二\n1. 甲\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n> 注意');
  assert.deepEqual(blocks.map((b) => b.kind), ['heading', 'para', 'para', 'list', 'raw', 'raw']);
  assert.equal(blocks[0].kind === 'heading' && blocks[0].level, 1);
  assert.equal(blocks[1].kind === 'para' && blocks[1].heading, true); // one bold line is a heading
  assert.equal(blocks[2].kind === 'para' && blocks[2].heading, true); // 第1天： is a heading
  assert.deepEqual(blocks[3].kind === 'list' && blocks[3].items.map((i) => [i.ordinal, i.depth]), [[null, 0], [null, 1], [1, 0]]);
  assert.deepEqual(splitMessages('一\n---\n二\n\n---\n三'), ['一', '二', '三']);
});

const pair = (delta: number, extra: Partial<Pair> = {}): Pair => ({
  trial: 't', questionId: 'first', multiTurn: false, scenario: 'practical', locale: 'zh', tc: 70 + delta, bc: 70, tr: 1, br: 1, tl: 5000, bl: 5000, to: 300, bo: 300,
  tdims: { accuracy: 3 }, bdims: { accuracy: 3 }, ...extra,
});

test('paired verdicts follow the quantitative rules', () => {
  assert.equal(summarize([pair(10)], ['accuracy']).verdict, 'insufficient');
  const replayed = summarize(Array.from({ length: 30 }, () => pair(6, { multiTurn: true })), ['accuracy']);
  assert.deepEqual([replayed.n, replayed.questions, replayed.multiTurnQuestions, replayed.verdict], [30, 1, 1, 'insufficient']);
  const many = (f: (i: number) => Pair) => Array.from({ length: TRIAL_RULES.minPairs }, (_, i) => ({ ...f(i), questionId: `q-${i}` }));
  assert.equal(summarize(many((i) => pair(5 + (i % 3))), ['accuracy']).verdict, 'adopt');
  assert.equal(summarize(many((i) => pair(-5 - (i % 3))), ['accuracy']).verdict, 'worse');
  assert.equal(summarize(many((i) => pair(i % 2 ? 3 : -3)), ['accuracy']).verdict, 'same');
  const slow = summarize(many((i) => pair(5 + (i % 3), { tl: 12_000 })), ['accuracy']);
  assert.equal(slow.verdict, 'costly');
  assert.match(slow.why, /多 7\.0 秒/);
  const wrong = summarize(many((i) => pair(5 + (i % 3), { tdims: { accuracy: 2.5 } })), ['accuracy']);
  assert.equal(wrong.verdict, 'costly');
  const incomplete = summarize(many(() => pair(5, { tdims: {}, tl: null, to: null })), ['accuracy']);
  assert.equal(incomplete.verdict, 'incomplete');
  assert.match(incomplete.why, /准确靠谱、延迟、输出 token/);
});

test('length buckets', () => {
  assert.equal(bucketOf(60, 'zh'), '<80');
  assert.equal(bucketOf(200, 'zh'), '150–300');
  assert.equal(bucketOf(900, 'zh'), '≥800');
  assert.equal(bucketOf(100, 'en'), '90–180');
});

test('the first hand-written batch passes the import check in full', () => {
  const r = validateBatch(batch, SCENARIOS);
  assert.deepEqual(r.errors, []);
  assert.equal(r.questions.length, 80);
  assert.equal(r.name, 'b1-format-2026-12-02');
  for (const q of r.questions) for (const group of q.checks.require ?? []) for (const p of group) new RegExp(p, 'i');
});

test('the import check reports bad questions instead of guessing', () => {
  const r = validateBatch([{ locale: 'xx', scenario: 'practical', turns: ['x'] }, { locale: 'zh', scenario: 'nope', turns: ['x'] },
    { locale: 'zh', scenario: 'practical', turns: ['x'], checks: { require: 'x' } }, { locale: 'zh', scenario: 'followup', turns: ['x'] }], SCENARIOS);
  assert.equal(r.errors.length, 4);
});

test('the import check accepts all 8 supported locales and the 15 devil tourist edge cases', async () => {
  for (const locale of ['zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru', 'de']) {
    const r = validateBatch([{ locale, scenario: 'practical', turns: ['test question'] }], SCENARIOS);
    assert.deepEqual(r.errors, [], `expected locale ${locale} to be accepted`);
    assert.equal(r.questions[0].locale, locale);
  }
  const { readFileSync } = await import('node:fs');
  const devilPath = new URL('../../tooling/liolab_sandbox/datasets/devil_tourist_edge_cases.v1.json', import.meta.url);
  const devilBatch = JSON.parse(readFileSync(devilPath, 'utf8'));
  const devilRes = validateBatch(devilBatch, SCENARIOS);
  assert.deepEqual(devilRes.errors, []);
  assert.equal(devilRes.questions.length, 15);
  assert.deepEqual(
    [...new Set(devilRes.questions.map((q) => q.locale))].sort(),
    ['en', 'es', 'fr', 'ja', 'ko', 'zh'],
  );
});

test('import accepts one optional rule object per user turn and rejects ambiguous scopes', () => {
  const base = { locale: 'zh', scenario: 'followup', turns: ['怎么去？', '带婴儿车呢？'] };
  const per_turn = [null, { require: [['电梯']] }];
  const valid = validateBatch([{ ...base, checks: { per_turn } }], SCENARIOS);
  assert.deepEqual(valid.errors, []);
  assert.deepEqual(valid.questions[0].checks.per_turn, per_turn);
  for (const invalid of [[null], [null, { require: [] }, null], [{ per_turn }, null]]) {
    assert.ok(validateBatch([{ ...base, checks: { per_turn: invalid } }], SCENARIOS).errors.length);
  }
});

test('import only accepts configured scenario names', () => {
  for (const scenario of ['constructor', 'toString', '__proto__']) {
    const result = validateBatch([{ locale: 'zh', scenario, turns: ['怎么去？'] }], SCENARIOS);
    assert.equal(result.questions.length, 0);
    assert.match(result.errors[0], /scenario/);
  }
});

test('import rejects C0 control characters in turns and check strings', () => {
  for (const bad of ['hello\x00world', 'bell\x07test', 'esc\x1b[31mred', 'del\x7fchar']) {
    const r1 = validateBatch([{ locale: 'en', scenario: 'practical', turns: [bad] }], SCENARIOS);
    assert.equal(r1.questions.length, 0);
    assert.ok(r1.errors.length > 0);
    const r2 = validateBatch([{ locale: 'en', scenario: 'practical', turns: ['ok'], checks: { forbid: [bad] } }], SCENARIOS);
    assert.equal(r2.questions.length, 0);
    assert.ok(r2.errors.length > 0);
  }
});
