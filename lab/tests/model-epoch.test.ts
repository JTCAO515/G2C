import assert from 'node:assert/strict';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import { LIVE_ID, MODEL_EPOCH } from '../lib/config.ts';
import { REFRESH_PROGRESS, scoreSummary, STALE_QUESTION } from '../lib/score-review.ts';

test('the model period counts only live replies after the DeepSeek snapshot change', async () => {
  const db = new PGlite();
  try {
    await db.exec(`
      create table questions (id text primary key, turns jsonb);
      create table rounds (id text primary key, question_id text, status text, data_mode text, created_at timestamptz);
      create table answers (id text primary key, round_id text, contestant_id text, transcript jsonb, final_text text,
        composite double precision, error text);
      insert into questions values ('old-only', '["hi"]'), ('both', '["hi"]'), ('new-only', '["hi"]');
      insert into rounds values
        ('r1', 'old-only', 'done', 'real', '${MODEL_EPOCH}'::timestamptz - interval '1 minute'),
        ('r2', 'both', 'done', 'real', '${MODEL_EPOCH}'::timestamptz - interval '1 day'),
        ('r3', 'both', 'done', 'real', '${MODEL_EPOCH}'::timestamptz + interval '1 hour'),
        ('r4', 'new-only', 'done', 'real', '${MODEL_EPOCH}'::timestamptz),
        ('r5', 'new-only', 'running', 'real', '${MODEL_EPOCH}'::timestamptz + interval '2 hour');
      insert into answers select 'a' || id, id, '${LIVE_ID}', '[{"role":"user","content":"hi"},{"role":"assistant","content":"ok"}]',
        'ok', case id when 'r1' then 40 when 'r2' then 50 when 'r3' then 80 when 'r4' then 70 else 10 end, null from rounds;
    `);
    const model = (await db.query<{ answered: number; mean: number }>(scoreSummary('model'), ['real'])).rows[0];
    assert.equal(model.answered, 2);
    assert.equal(model.mean, 75);
    const all = (await db.query<{ answered: number; mean: number }>(scoreSummary('all'), ['real'])).rows[0];
    assert.equal(all.answered, 3);
    assert.equal(Math.round(all.mean), 63);
    assert.equal(scoreSummary(false), scoreSummary('all'));
    assert.equal(scoreSummary(true), scoreSummary('today'));
  } finally {
    await db.close();
  }
});

test('the bank refresh picks unanswered active questions, fewest attempts first, and gives up after three', async () => {
  const db = new PGlite();
  try {
    const at = (hours: number) => `'${MODEL_EPOCH}'::timestamptz + interval '${hours} hour'`;
    const said = (text: string) => `'[{"role":"user","content":"${text}"},{"role":"assistant","content":"ok"}]'`;
    await db.exec(`
      create table questions (id text primary key, subject text, source text, author text, locale text, scenario text,
        turns jsonb, checks jsonb, why text, origin text, reference_answer text, priority int, status text,
        created_at timestamptz default now(), tags jsonb, batch text);
      create table rounds (id text primary key, question_id text, status text, data_mode text, created_at timestamptz);
      create table answers (id text primary key, round_id text, contestant_id text, transcript jsonb, final_text text,
        composite double precision, error text);
      insert into questions (id, turns, priority, status) values
        ('fresh', '["hi"]', 5, 'active'), ('old', '["hi"]', 9, 'active'), ('failed', '["hi"]', 8, 'active'),
        ('hopeless', '["hi"]', 10, 'active'), ('reworded', '["hi"]', 0, 'active'),
        ('retired', '["hi"]', 10, 'retired'), ('plain', '["hi"]', 0, 'active');
      insert into rounds values
        ('r1', 'fresh', 'done', 'real', ${at(1)}),
        ('r2', 'old', 'done', 'real', ${at(-1)}),
        ('r3', 'failed', 'done', 'real', ${at(1)}),
        ('r4', 'hopeless', 'failed', 'real', ${at(1)}), ('r5', 'hopeless', 'failed', 'real', ${at(2)}),
        ('r6', 'hopeless', 'done', 'real', ${at(3)}),
        ('r7', 'reworded', 'done', 'real', ${at(1)});
      insert into answers values
        ('a1', 'r1', '${LIVE_ID}', ${said('hi')}, 'ok', 80, null),
        ('a2', 'r2', '${LIVE_ID}', ${said('hi')}, 'ok', 60, null),
        ('a3', 'r3', '${LIVE_ID}', '[]', '', null, 'timeout'),
        ('a6', 'r6', '${LIVE_ID}', '[]', '', null, 'timeout'),
        ('a7', 'r7', '${LIVE_ID}', ${said('hello there')}, 'ok', 70, null);
    `);
    const pick = async () => (await db.query<{ id: string }>(STALE_QUESTION, ['real'])).rows[0]?.id;
    // Never-tried questions first (old has the highest priority among them); hopeless failed three times and is left out.
    assert.equal(await pick(), 'old');
    const seen = new Set<string>();
    for (let i = 0; i < 30; i++) seen.add((await pick())!);
    assert.deepEqual([...seen], ['old']);
    await db.exec(`update questions set priority = 0`);
    seen.clear();
    for (let i = 0; i < 40; i++) seen.add((await pick())!);
    assert.deepEqual([...seen].sort(), ['old', 'plain']);
    await db.exec(`update questions set status = 'retired' where id in ('old', 'plain')`);
    // Then the once-tried: failed, and reworded (its only reply used other wording); never fresh or hopeless.
    seen.clear();
    for (let i = 0; i < 40; i++) seen.add((await pick())!);
    assert.deepEqual([...seen].sort(), ['failed', 'reworded']);
    const progress = (await db.query<{ active: number; refreshed: number }>(REFRESH_PROGRESS, ['real'])).rows[0];
    assert.deepEqual(progress, { active: 4, refreshed: 1 });
  } finally {
    await db.close();
  }
});
