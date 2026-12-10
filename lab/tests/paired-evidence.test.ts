import assert from 'node:assert/strict';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import { FORMAT_DEPTH_PAIRS, HARNESS_COMPARISON_PAIRS, HARNESS_PAIRS } from '../lib/paired-evidence.ts';

test('both experiment queries require a finished round and shared judge scores', async () => {
  const db = new PGlite();
  try {
    await db.exec(`
      create table questions (id text primary key, scenario text, locale text, turns jsonb);
      create table rounds (id text primary key, question_id text, status text, data_mode text default 'real', created_at timestamptz default now());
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

    const harness = await db.query(HARNESS_PAIRS, ['h', 'live', 'real']);
    assert.deepEqual(harness.rows, [{
      n: 1, distinct_questions: 1, wins: 0, losses: 1, accuracy_delta: 1, format_delta: null, delta: -25, jury_delta: 40, composite: 30, base: 55, latency_delta: 400, sample_rounds: ['valid'],
    }]);
    const trials = await db.query(FORMAT_DEPTH_PAIRS, ['real']);
    assert.deepEqual(trials.rows, [{
      trial: 't', round_id: 'valid', question_id: 'q1', scenario: 'practical', locale: 'zh', multi_turn: true, tc: 85, bc: 55,
      tr: 1, br: 1, tl: 1400, bl: 1000, to_: 50, bo: 50, tdims: { accuracy: 3 }, bdims: { accuracy: 2 },
    }]);
  } finally {
    await db.close();
  }
});

test('controlled comparisons use the same complete two-judge rounds for all arms and expose trigger coverage', async () => {
  const db = new PGlite();
  try {
    await db.exec(`
      create table rounds (id text primary key, question_id text, status text, data_mode text default 'real', created_at timestamptz default now());
      create table prompts (id text primary key, parent_id text);
      create table contestants (id text primary key, trial text, prompt_id text, harness_item text, model text);
      create table harness_items (id text primary key, report_id text, contestant_id text);
      create table answers (id text primary key, round_id text, contestant_id text, prompt_id text, rule_rate double precision,
        rule_checks jsonb, composite double precision, error text, latency_ms int, turn_calls jsonb, format_stats jsonb);
      create table answer_scores (answer_id text, judge_model text, dims jsonb, overall double precision);
      insert into rounds (id, question_id, status) values
        ('complete', 'direct', 'done'), ('no-trigger', 'casual', 'done'),
        ('missing-judge', 'direct', 'done'), ('legacy', 'direct', 'done');
      insert into prompts values ('base', null), ('a', 'base'), ('b', 'base');
      insert into contestants values ('live', null, 'base', null, 'DS'), ('a', null, 'a', 'a', 'DS'), ('b', null, 'b', 'b', 'DS');
      insert into harness_items values ('a', 'trial', 'a'), ('b', 'trial', 'b');
      insert into answers
        select r.id || c.id, r.id, c.id, c.prompt_id, 1, '[]', 80, null, 1000,
          case when c.id <> 'live' and r.id <> 'no-trigger' then '[{"triggered":true,"injected":true}]'::jsonb else '[]'::jsonb end,
          case when r.id = 'legacy' then '{}'::jsonb else '{"rubric":"conversation-v2"}'::jsonb end
        from rounds r cross join contestants c;
      insert into answer_scores
        select a.id, model, '{"task":3,"concrete":3,"accuracy":3,"format":3,"reading":3,"followup":3}', 80
        from answers a cross join (values ('Qwen'), ('Opus')) judges(model)
        where not (a.round_id = 'missing-judge' and a.contestant_id = 'b' and model = 'Opus');
      update answer_scores set overall = 100 where answer_id = 'completea' and judge_model = 'Qwen';
      update answer_scores set overall = 60 where answer_id = 'completea' and judge_model = 'Opus';
    `);
    for (const arm of ['a', 'b']) {
      const result = await db.query<{ n: number; by_question: Record<string, { n: number; attempts: number; triggered: number; injected: number; judge_splits: number }> }>(
        HARNESS_COMPARISON_PAIRS, [arm, 'live', ['Qwen', 'Opus'], 'real']);
      const { n, by_question } = result.rows[0];
      assert.equal(n, 2);
      assert.equal(by_question.direct.n, 1);
      assert.equal(by_question.direct.attempts, 3);
      assert.equal(by_question.direct.triggered, 1);
      assert.equal(by_question.direct.injected, 1);
      assert.equal(by_question.direct.judge_splits, arm === 'a' ? 1 : 0);
      assert.equal(by_question.casual.n, 1);
      assert.equal(by_question.casual.triggered, 0);
    }
    // Since 12-10 the comparison jury is Qwen plus any one more judge: the same rounds count, and the round where
    // Opus missed one answer (Qwen alone on both) still does not.
    for (const arm of ['a', 'b']) {
      const result = await db.query<{ n: number }>(HARNESS_COMPARISON_PAIRS, [arm, 'live', ['Qwen'], 'real']);
      assert.equal(result.rows[0].n, 2);
    }
  } finally {
    await db.close();
  }
});
