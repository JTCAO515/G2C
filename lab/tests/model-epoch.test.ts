import assert from 'node:assert/strict';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import { LIVE_ID, MODEL_EPOCH } from '../lib/config.ts';
import { scoreSummary, STALE_QUESTION } from '../lib/score-review.ts';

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

test('the bank refresh picks only active questions the new model has not answered, JT priority first', async () => {
  const db = new PGlite();
  try {
    await db.exec(`
      create table questions (id text primary key, subject text, source text, author text, locale text, scenario text,
        turns jsonb, checks jsonb, why text, origin text, reference_answer text, priority int, status text,
        created_at timestamptz default now(), tags jsonb, batch text);
      create table rounds (id text primary key, question_id text, status text, data_mode text, created_at timestamptz);
      create table answers (id text primary key, round_id text, contestant_id text, transcript jsonb, final_text text,
        composite double precision, error text);
      insert into questions (id, turns, priority, status) values
        ('fresh', '["hi"]', 5, 'active'), ('old', '["hi"]', 9, 'active'), ('failed', '["hi"]', 1, 'active'),
        ('retired', '["hi"]', 10, 'retired'), ('plain', '["hi"]', 0, 'active');
      insert into rounds values
        ('r1', 'fresh', 'done', 'real', '${MODEL_EPOCH}'::timestamptz + interval '1 hour'),
        ('r2', 'old', 'done', 'real', '${MODEL_EPOCH}'::timestamptz - interval '1 hour'),
        ('r3', 'failed', 'done', 'real', '${MODEL_EPOCH}'::timestamptz + interval '1 hour');
      insert into answers values
        ('a1', 'r1', '${LIVE_ID}', '[]', 'ok', 80, null),
        ('a2', 'r2', '${LIVE_ID}', '[]', 'ok', 60, null),
        ('a3', 'r3', '${LIVE_ID}', '[]', '', null, 'timeout');
    `);
    const picks = [];
    for (let i = 0; i < 3; i++) picks.push((await db.query<{ id: string }>(STALE_QUESTION, ['real'])).rows[0]?.id);
    assert.deepEqual(picks, ['old', 'old', 'old']);
    await db.exec(`update questions set priority = 0`);
    const seen = new Set<string>();
    for (let i = 0; i < 30; i++) seen.add((await db.query<{ id: string }>(STALE_QUESTION, ['real'])).rows[0].id);
    assert.deepEqual([...seen].sort(), ['failed', 'old', 'plain']);
  } finally {
    await db.close();
  }
});
