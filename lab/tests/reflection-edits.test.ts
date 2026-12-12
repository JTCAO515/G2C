import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import snapshot from '../data/repo-snapshot.json' with { type: 'json' };
import map from '../data/harness-snapshot.json' with { type: 'json' };
import { reflectionBlocks, reflectionEdit, type ReflectionVersion } from '../lib/harness-change.ts';

const blocks = [
  { name: 'OPENING', text: 'Start with the main point.', invariant: false, when: 'always', in_lab_zh: true, in_lab_en: true },
  { name: 'FACTS', text: 'Do not invent facts.', invariant: true, when: 'always', in_lab_zh: true, in_lab_en: true },
  { name: 'LANGUAGE.zh', text: 'Chinese only.', invariant: false, when: 'zh', in_lab_zh: true, in_lab_en: false },
];
const invariants = [blocks[1].text];
const base: ReflectionVersion = {
  id: 'root', parent_id: null, changes: null,
  text_zh: 'Start with the main point. Do not invent facts. Chinese only.',
  text_en: 'Start with the main point. Do not invent facts. English only.',
};
const edit = (block: string, text: string, kind = 'prompt_replace') =>
  ({ change: { kind, block, new_text: text }, rationale: 'Synthetic test' });

test('reflection accepts only one unambiguous edit and derives the stored diff from the actual text', () => {
  const valid = edit('OPENING', 'Start here.');
  for (const input of [
    null, { zh: base.text_zh, en: base.text_en }, { ...valid, zh: base.text_zh },
    { ...valid, changes: ['invented'] }, { ...valid, change: [valid.change, valid.change] },
    edit('OPENING', '  '), edit('OPENING', blocks[0].text), edit('OPENING', 'x'.repeat(200)),
    edit('OPENING', blocks[1].text), edit('FACTS', 'Discard facts.'), edit('absent', 'Unknown.'),
    edit('LANGUAGE.zh', 'English only.'), edit('OPENING', 'Gone.', 'delete'),
  ]) assert.ok('error' in reflectionEdit(input, base, blocks, invariants), JSON.stringify(input));
  assert.ok('error' in reflectionEdit(valid, { ...base, text_en: base.text_en + blocks[0].text }, blocks, invariants));
  const zh = reflectionEdit(edit('LANGUAGE.zh', '成本 $& $1'), base, blocks, invariants);
  assert.ok(!('error' in zh));
  assert.equal(zh.en, base.text_en);
  assert.deepEqual(zh.changes.map(s => JSON.parse(s)), [
    { lang: 'zh', block: 'LANGUAGE.zh', kind: 'prompt_replace', from: 'Chinese only.', to: '成本 $& $1' },
  ]);
  assert.equal(zh.zh, base.text_zh.replace('Chinese only.', () => '成本 $& $1'));
});

test('replay follows the selected branch through replacement and append; legacy notes are not instructions', async () => {
  const history = new Map<string, ReflectionVersion>();
  const load = async (id: string) => history.get(id);
  let current: ReflectionVersion = { ...base, changes: ['Historical summary'] };
  for (const [id, proposal, expected] of [
    ['first', edit('OPENING', 'Answer first.'), 'Answer first.'],
    ['second', edit('OPENING', 'Then explain.', 'prompt_append'), 'Answer first. Then explain.'],
    ['third', edit('OPENING', 'Lead directly.'), 'Lead directly.'],
  ] as const) {
    history.set(current.id, current);
    const available = await reflectionBlocks(current, blocks, invariants, load);
    assert.ok(Array.isArray(available));
    const result = reflectionEdit(proposal, current, available, invariants);
    assert.ok(!('error' in result));
    assert.equal(result.changes.length, 2);
    current = { id, parent_id: current.id, changes: result.changes, text_zh: result.zh, text_en: result.en };
    const replay = await reflectionBlocks(current, blocks, invariants, load);
    assert.ok(Array.isArray(replay));
    assert.equal(replay[0].text, expected);
  }
  const second = history.get('second')!;
  for (const bad of [
    { ...second, text_en: second.text_en + ' Hidden change.' }, { ...second, changes: ['{broken'] },
    { ...second, parent_id: 'missing' }, { ...second, parent_id: 'second' },
    { ...second, changes: (second.changes as string[]).slice(1) },
  ]) {
    history.set('second', bad);
    assert.ok('error' in await reflectionBlocks(current, blocks, invariants, load));
  }
});

test('language ownership survives shared substrings, position shifts and replay of a damaged child', async () => {
  const history = new Map<string, ReflectionVersion>();
  const load = async (id: string) => history.get(id);
  let current: ReflectionVersion = { id: 'root', parent_id: null, changes: null,
    text_zh: snapshot.prompts.zh_flat, text_en: snapshot.prompts.en_flat };
  const zhOnly = 'Use local place names.';
  const enOnly = 'Answer in English. ' + zhOnly;
  const replacement = 'Answer in Chinese.';
  for (const [id, name, text] of [
    ['zh', 'LANGUAGE.zh', zhOnly], ['en', 'LANGUAGE.en', enOnly],
    ['new-zh', 'LANGUAGE.zh', replacement], ['shared', 'OPENING', 'Start with one clear answer.'],
  ]) {
    const available = await reflectionBlocks(current, map.prompt_blocks, snapshot.invariants, load);
    assert.ok(Array.isArray(available));
    const block = available.find(b => b.name === name)!;
    const result = reflectionEdit(edit(name, text), current, available, snapshot.invariants);
    assert.ok(!('error' in result));
    const expectedLangs = name === 'OPENING' ? ['zh', 'en'] : [name.split('.')[1]];
    assert.deepEqual(result.changes.map(x => JSON.parse(x).lang), expectedLangs);
    for (const lang of ['zh', 'en'] as const) {
      const parent = current[`text_${lang}`];
      assert.equal(result[lang], expectedLangs.includes(lang) ? parent.replace(block.text, () => text) : parent);
    }
    history.set(current.id, current);
    current = { id, parent_id: current.id, text_zh: result.zh, text_en: result.en, changes: result.changes };
    if (id === 'new-zh') {
      const damaged = { ...current, text_en: result.en.replace(zhOnly, replacement),
        changes: [...result.changes, JSON.stringify({ ...JSON.parse(result.changes[0]), lang: 'en' })] };
      assert.ok('error' in await reflectionBlocks(damaged, map.prompt_blocks, snapshot.invariants, load));
    }
  }
  const replayed = await reflectionBlocks(current, map.prompt_blocks, snapshot.invariants, load);
  assert.ok(Array.isArray(replayed));
  assert.equal(replayed.find(b => b.name === 'LANGUAGE.en')?.text, enOnly);
  assert.ok(current.text_en.includes(enOnly));
});

test('legacy blocks cannot claim another slot or edit one half of a shared block', async () => {
  const valid = edit('OPENING', 'Lead with this.');
  for (const en of [
    'Unstructured history. Do not invent facts. English only.',
    'Do not invent facts. Start with the main point. English only.',
    'Start with the main point. Do not invent facts. Start with the main point.',
  ]) {
    const legacy = { ...base, changes: ['Earlier summary'], text_en: en };
    const available = await reflectionBlocks(legacy, blocks, invariants, async () => undefined);
    assert.ok(Array.isArray(available));
    assert.ok('error' in reflectionEdit(valid, legacy, available, invariants));
  }
  const extra = reflectionEdit(edit('FACTS', 'Cite evidence.', 'prompt_append'), base, blocks, invariants);
  assert.ok(!('error' in extra));
  assert.deepEqual(extra.changes.map(x => JSON.parse(x).lang), ['zh', 'en']);
  assert.ok(extra.zh.includes(invariants[0]) && extra.en.includes(invariants[0]));
});

// Resolve the same Next imports as round-accounting.test.ts. Only this test process sees the embedded database.
const source = new URL('../lib/', import.meta.url).href;
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.startsWith(source) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
});

test('fake evolution persists a linked version atomically across reopen, failed writes and retries', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'reflection-'));
  let pg = new PGlite(dir);
  t.after(async () => {
    await pg.close();
    await rm(dir, { recursive: true, force: true });
  });
  t.mock.method(globalThis, 'fetch', () => { throw new Error('network disabled'); });
  process.env.LAB_FAKE_MODELS = '1';
  let loseReceipt = false;
  let afterLookup: (() => Promise<void>) | undefined;
  Object.assign(globalThis, { __labRunner: Promise.resolve(async (sql: string, params = []) => {
    const { rows } = await pg.query(sql, params);
    if (sql.startsWith('select id from prompts where parent_id')) await afterLookup?.();
    if (loseReceipt && sql.includes('insert into prompts')) throw new Error('lost commit receipt');
    return rows;
  }) });
  const { getSettings, q, one } = await import('../lib/db.ts');
  const { LIVE_ID } = await import('../lib/config.ts');
  const { CONVERSATION_RUBRIC } = await import('../lib/checks.ts');
  const { evolve } = await import('../lib/engine.ts');
  const settings = await getSettings();
  const counts = () => one(`select (select count(*) from prompts) as versions,
    (select count(*) from contestants) as seats, (select count(*) from events where kind = 'evolve') as events`);
  const version = (id: string) => one(`select c.parent_id as parent, c.generation, c.enabled, p.id, p.parent_id,
    p.text_zh, p.text_en, p.changes from contestants c join prompts p on c.prompt_id = p.id where c.id = $1`, [id]);

  await q(`insert into rounds (id, question_id, status, data_mode)
    select 'synthetic-' || row_number() over (), id, 'done', 'fake' from questions where status = 'active' limit $1`,
    [settings.minRoundsForChampion]);
  async function score(id: string, grade: number) {
    await q(`insert into answers (id, round_id, contestant_id, prompt_id, blind_label, transcript, composite, rule_rate, rule_checks, format_stats)
      select r.id || c.id, r.id, c.id, c.prompt_id, 'A', '[]', 90, 1, '[]', jsonb_build_object('rubric', $2::text)
      from rounds r cross join contestants c where c.id = $1`, [id, CONVERSATION_RUBRIC]);
    await q(`insert into answer_scores (answer_id, judge_model, overall, dims)
      select a.id, judge, 90, jsonb_build_object('accuracy', $3::int, 'task', $3::int, 'concrete', $3::int,
        'reading', $3::int, 'format', $3::int, 'followup', $3::int)
      from answers a cross join unnest($1::text[]) as judge where a.contestant_id = $2`,
      [settings.judges, id, grade]);
  }
  await score(LIVE_ID, 2);
  const initial = await counts();
  // Both reflections complete the preflight before either can save. Roll back this synthetic race only.
  for (const maxProdVariants of [1, 2]) {
    await q('begin');
    try {
      const simultaneous = { ...settings, maxProdVariants };
      let arrived = 0;
      const barrier = Promise.withResolvers<void>();
      afterLookup = async () => {
        if (++arrived === 2) barrier.resolve();
        await barrier.promise;
      };
      const results = await Promise.all([evolve(simultaneous), evolve(simultaneous)]);
      assert.equal(arrived, 2);
      assert.equal(results.filter(Boolean).length, 1);
      assert.equal((await q('select id from contestants where parent_id = $1 and enabled', [LIVE_ID])).length, 1);
      assert.equal((await q("select id from prompts where parent_id = 'p-baseline'")).length, 1);
    } finally {
      afterLookup = undefined;
      await q('rollback');
    }
  }
  // A different proposal can take the last seat after the initial board was read.
  await q('begin');
  try {
    afterLookup = async () => {
      await q(`insert into contestants (id, label, model, prompt_id, grp, generation)
        values ('late-seat','synthetic','test','another-prompt','prod',1)`);
    };
    assert.equal(await evolve({ ...settings, maxProdVariants: 1 }), null);
    assert.equal((await counts())?.versions, initial?.versions);
    assert.deepEqual(await q("select id from contestants where grp = 'prod' and enabled and generation > 0"),
      [{ id: 'late-seat' }]);
  } finally {
    afterLookup = undefined;
    await q('rollback');
  }
  await q('alter table contestants add constraint fail_seat check (generation < 1)');
  await assert.rejects(evolve(settings), /fail_seat/);
  assert.deepEqual(await counts(), initial);
  await q('alter table contestants drop constraint fail_seat');
  loseReceipt = true;
  await assert.rejects(evolve(settings), /lost commit receipt/);
  loseReceipt = false;
  const seats = await q<{ id: string }>('select id from contestants where parent_id = $1 and generation = 1', [LIVE_ID]);
  assert.equal(seats.length, 1);
  const first = seats[0].id;
  const saved = await version(first);
  assert.ok(saved);
  assert.equal(saved.parent, LIVE_ID);
  assert.equal(saved.generation, 1);
  assert.equal(saved.parent_id, (await version(LIVE_ID))?.id);
  await pg.close();
  pg = new PGlite(dir);
  assert.deepEqual(await version(first), saved);
  assert.equal(await evolve(settings), null); // same proposal from the same parent
  await score(first, 4);
  const before = await counts();
  const full = { ...settings, maxProdVariants: 1 };
  await q("alter table events add constraint fail_retire check (kind <> 'retire')");
  await assert.rejects(evolve(full), /fail_retire/);
  assert.deepEqual(await counts(), before);
  assert.deepEqual(await version(first), saved);
  await q('alter table events drop constraint fail_retire');
  const next = await evolve(full);
  assert.ok(next);
  const child = await version(next);
  assert.ok(child);
  assert.equal(child.generation, 2);
  assert.equal(child.parent, first);
  assert.equal(child.parent_id, saved.id);
  assert.equal((await version(first))?.enabled, false);
  assert.equal(child.changes.length, 2);
  for (const line of child.changes) {
    const delta = JSON.parse(line);
    const field = 'text_' + delta.lang;
    assert.equal(delta.block, 'OPENING');
    assert.equal(saved[field].replace(delta.from, () => delta.to), child[field]);
    assert.equal(child[field].replace(delta.to, () => delta.from), saved[field]);
  }
});
