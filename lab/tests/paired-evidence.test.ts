import assert from 'node:assert/strict';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import { FORMAT_DEPTH_PAIRS, HARNESS_PAIRS } from '../lib/paired-evidence.ts';

test('both experiment queries require a finished round and shared judge scores', async () => {
  const db = new PGlite();
  try {
    await db.exec(`
      create table questions (id text primary key, scenario text, locale text, turns jsonb);
      create table rounds (id text primary key, question_id text, status text, created_at timestamptz default now());
      create table prompts (id text primary key, parent_id text);
      create table contestants (id text primary key, grp text, trial text, baseline text,
        enabled boolean, prompt_id text, harness_item text, model text);
      create table answers (id text primary key, round_id text, contestant_id text, prompt_id text,
        rule_rate double precision, rule_checks jsonb, composite double precision, error text,
        latency_ms int, output_tokens int);
      create table answer_scores (answer_id text, judge_model text, dims jsonb, overall double precision);
      insert into questions values ('q1', 'practical', 'zh', '["怎么去？","带小孩呢？"]');
      insert into rounds (id, question_id, status) values
        ('valid', 'q1', 'done'), ('no-jury', 'q1', 'done'), ('disjoint', 'q1', 'done'),
        ('running', 'q1', 'running'), ('new-baseline', 'q1', 'done'), ('different-rubric', 'q1', 'done');
      insert into prompts values ('old', null), ('new', null), ('candidate', 'old');
      insert into contestants values
        ('live', 'prod', null, null, true, 'old', null, 'model-a'),
        ('h', 'prod', null, null, true, 'candidate', 'item', 'model-a'),
        ('t', 'trial', 'depth', 'live', true, 'old', null, 'model-a');
      insert into answers (id, round_id, contestant_id, prompt_id, rule_rate, rule_checks, composite, latency_ms, output_tokens)
        select r.id || '-' || c.id, r.id, c.id,
          case when r.id = 'new-baseline' and c.id = 'live' then 'new' else c.prompt_id end,
          1, case when c.id = 'h' then '[{"redLine":true,"passed":false}]'::jsonb else '[]'::jsonb end,
          100, case when c.id = 'live' then 1000 else 1400 end, 50
        from rounds r cross join contestants c;
      insert into answer_scores
        select id, case when round_id = 'disjoint' and contestant_id = 'live' then 'B' else 'A' end,
          case when round_id = 'different-rubric' and contestant_id = 'live' then '{"task":2}'::jsonb
            when contestant_id = 'live' then '{"accuracy":2}'::jsonb else '{"accuracy":3}'::jsonb end,
          case when contestant_id = 'live' then 40 else 80 end
        from answers where round_id <> 'no-jury';
      insert into answer_scores values ('valid-live', 'B', '{"accuracy":4}', 100);
    `);

    const harness = await db.query(HARNESS_PAIRS, ['h', 'live']);
    assert.deepEqual(harness.rows, [{
      n: 1, distinct_questions: 1, wins: 0, losses: 1, accuracy_delta: 1, format_delta: null, delta: -25, jury_delta: 40, composite: 30, base: 55, latency_delta: 400, sample_rounds: ['valid'],
    }]);
    const trials = await db.query(FORMAT_DEPTH_PAIRS);
    assert.deepEqual(trials.rows, [{
      trial: 't', round_id: 'valid', question_id: 'q1', scenario: 'practical', locale: 'zh', multi_turn: true, tc: 85, bc: 55,
      tr: 1, br: 1, tl: 1400, bl: 1000, to_: 50, bo: 50, tdims: { accuracy: 3 }, bdims: { accuracy: 2 },
    }]);
  } finally {
    await db.close();
  }
});
