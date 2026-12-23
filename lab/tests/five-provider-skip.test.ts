import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { extname } from 'node:path';
import { test } from 'node:test';
import { PGlite } from '@electric-sql/pglite';
import type { Question } from '../lib/engine.ts';

// Resolve Next-style extensionless imports inside lab/lib/.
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

test('package.json and package-lock.json contain zero @anthropic-ai/sdk references', async () => {
  const pkg = JSON.parse(await readFile(new URL('../package.json', import.meta.url), 'utf8')) as {
    dependencies?: Record<string, string>;
    devDependencies?: Record<string, string>;
  };
  assert.equal(pkg.dependencies?.['@anthropic-ai/sdk'], undefined);
  assert.equal(pkg.devDependencies?.['@anthropic-ai/sdk'], undefined);
  const modelsSrc = await readFile(new URL('../lib/models.ts', import.meta.url), 'utf8');
  assert.doesNotMatch(modelsSrc, /@anthropic-ai\/sdk|callClaude|claudeClient|Anthropic\.APIError/);
  const lockRaw = await readFile(new URL('../package-lock.json', import.meta.url), 'utf8');
  assert.doesNotMatch(lockRaw, /"@anthropic-ai\/sdk"/);
});

test('5-provider skip-on-no-credit: fallback, clean skip, zero pollution, cooldown reset, and legacy compatibility', async (t) => {
  const pg = new PGlite();
  Object.assign(globalThis, {
    __labRunner: Promise.resolve(async (sql: string, params: unknown[] = []) => (await pg.query(sql, params)).rows),
  });
  process.env.LAB_FAKE_MODELS = '1';
  try {
    const { getSettings, one, q, saveSettings } = await import('../lib/db.ts');
    const { EVALUATOR_POLICY, DEEPSEEK_FLASH, GEMINI_ARGON, GPT_ASTRA_63, HY4, QWEN_MAX } = await import('../lib/model-policy.ts');
    const { clearProviderCooldown, pausedModels, skippedProviders, callWithFallback, ModelSkippedNoCredit } = await import('../lib/models.ts');
    const { tick, pickJudges } = await import('../lib/engine.ts');
    const { LIVE_ID } = await import('../lib/config.ts');
    const { scoreSummary, scoreRows } = await import('../lib/score-review.ts');
    const { costCny } = await import('../lib/pricing.ts');

    // 1. Legacy Supabase settings with old Claude Opus policy auto-refresh on getSettings().
    await q(
      `insert into settings (key, value) values ('main', $1::jsonb)
       on conflict (key) do update set value = excluded.value`,
      [JSON.stringify({
        paused: false,
        evaluatorPolicy: 'opus-astra63-v1',
        judges: ['anthropic/claude-opus-5-5', GPT_ASTRA_63],
        judgesPerRound: 2,
        generators: ['anthropic/claude-opus-5-5'],
        reflectors: ['anthropic/claude-opus-5-5'],
        analysts: ['anthropic/claude-opus-5-5'],
        synthesizers: ['anthropic/claude-opus-5-5'],
        analystsPerReport: 1,
        dailyRounds: 100,
        dailyCallLimit: 400,
        liveCallLimit: 1500,
      })],
    );
    const refreshed = await getSettings();
    assert.equal(refreshed.evaluatorPolicy, EVALUATOR_POLICY);
    assert.deepEqual(refreshed.judges, [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4]);
    assert.equal(refreshed.judgesPerRound, 2);
    assert.deepEqual(refreshed.generators, [GEMINI_ARGON, GPT_ASTRA_63, QWEN_MAX, HY4, 'deepseek/deepseek-v4-pro']);

    // 2. Historical DB rows containing anthropic/* read back cleanly without errors.
    const question = await one<Question>(`select * from questions where jsonb_array_length(turns) = 1 limit 1`);
    assert.ok(question);
    await q(`insert into rounds (id, question_id, status, data_mode) values ('hist-claude', $1, 'done', 'fake')`, [question.id]);
    const histTranscript = JSON.stringify([
      ...question.turns.map((content) => ({ role: 'user', content })),
      { role: 'assistant', content: 'ok' },
    ]);
    await q(
      `insert into answers (id, round_id, contestant_id, blind_label, transcript, final_text, composite)
       values ('hist-a', 'hist-claude', $1, 'A', $2::jsonb, 'ok', 88)`,
      [LIVE_ID, histTranscript],
    );
    await q(
      `insert into judgments (id, round_id, judge_model, raw) values ('hist-j', 'hist-claude', 'anthropic/claude-opus-5-5', '{}')`,
    );
    await q(
      `insert into answer_scores (answer_id, judge_model, dims, overall)
       values ('hist-a', 'anthropic/claude-opus-5-5', '{"accuracy":4,"task":4,"concrete":4,"reading":4,"format":4,"followup":4}', 95)`,
    );
    await q(
      `insert into usage (day, model, calls, input_tokens, output_tokens)
       values ((now() at time zone 'Asia/Shanghai')::date, 'anthropic/claude-opus-5-5', 3, 1000, 500)`,
    );
    const histRows = await q(scoreRows(true, 'all'), ['fake', '', '', 10, 0]);
    assert.equal(histRows.length, 1);
    assert.deepEqual(histRows[0].judge_models, ['anthropic/claude-opus-5-5']);
    assert.ok((costCny('anthropic/claude-opus-5-5', 1000, 500) ?? 0) > 0);
    await q(`delete from answer_scores where answer_id = 'hist-a'`);
    await q(`delete from judgments where id = 'hist-j'`);
    await q(`delete from answers where id = 'hist-a'`);
    await q(`delete from rounds where id = 'hist-claude'`);

    // 3. Single judge key no-credit (OpenAI cooled down): Lab stays unpaused, picks Gemini + DashScope fallback.
    await q(
      `insert into model_health (model, consecutive_failures, disabled_until, last_error)
       values ($1, 1, now() + interval '6 hours', 'HTTP 429 insufficient_quota: You exceeded your current quota')`,
      [GPT_ASTRA_63],
    );
    assert.equal((await getSettings()).paused, false);
    const cooled = await skippedProviders();
    assert.equal(cooled.length, 1);
    assert.equal(cooled[0].provider, 'openai');
    assert.equal(cooled[0].reason, 'quota_exhausted');
    const pausedSet = await pausedModels();
    assert.ok(pausedSet.has(GPT_ASTRA_63));
    assert.ok(pausedSet.has('openai/gpt-6.2-sol')); // shares the same provider key
    assert.ok(!pausedSet.has(GEMINI_ARGON));

    const nextJudges = pickJudges({ judges: refreshed.judges.filter((m) => !pausedSet.has(m)), judgesPerRound: 2 });
    assert.deepEqual(nextJudges, [GEMINI_ARGON, QWEN_MAX]);

    // Author fallback skips cooled Google and picks OpenAI.
    await q(
      `insert into model_health (model, consecutive_failures, disabled_until, last_error)
       values ($1, 1, now() + interval '6 hours', 'HTTP 429 RESOURCE_EXHAUSTED: Quota exceeded')
       on conflict (model) do update set disabled_until = excluded.disabled_until, last_error = excluded.last_error`,
      [GEMINI_ARGON],
    );
    await clearProviderCooldown('openai');
    const fb = await callWithFallback(
      refreshed.generators,
      (model) => ({ model, purpose: 'generate', system: 'sys', messages: [{ role: 'user', content: 'hi' }], context: { count: 1 } }),
      'author',
    );
    assert.equal(fb.model, GPT_ASTRA_63);
    await clearProviderCooldown('google');
    await q(
      `insert into model_health (model, consecutive_failures, disabled_until, last_error)
       values ($1, 1, now() + interval '6 hours', 'HTTP 429 insufficient_quota: You exceeded your current quota')
       on conflict (model) do update set disabled_until = excluded.disabled_until, last_error = excluded.last_error`,
      [GPT_ASTRA_63],
    );

    // Run a round while OpenAI is cooled down: must succeed using Gemini + DashScope without pausing Lab.
    const okTick = await tick({ questionId: question.id, force: true });
    assert.deepEqual(okTick.errors, []);
    assert.equal(okTick.rounds.length, 1);
    const roundJudges = (await q<{ judge_model: string }>(`select judge_model from judgments where round_id = $1 order by judge_model`, [okTick.rounds[0]])).map((r) => r.judge_model);
    assert.deepEqual(roundJudges, [QWEN_MAX, GEMINI_ARGON].sort());
    assert.equal((await getSettings()).paused, false);

    // 4. Clear OpenAI cooldown ("已充值，重新启用").
    const cleared = await clearProviderCooldown('openai');
    assert.deepEqual(cleared, [GPT_ASTRA_63]);
    assert.equal((await skippedProviders()).length, 0);
    assert.equal((await pausedModels()).has(GPT_ASTRA_63), false);

    // 5. Answer model (DeepSeek) no-credit: tick returns skipped: true, reason: 'no_credit', Lab stays unpaused,
    //    ZERO answers / 0 scores written, score summary completely unpolluted!
    const summaryBefore = await one(scoreSummary('all'), ['fake']);
    const answersBefore = (await one<{ n: number }>(`select count(*)::int as n from answers`))?.n ?? 0;
    await q(
      `insert into model_health (model, consecutive_failures, disabled_until, last_error)
       values ($1, 1, now() + interval '6 hours', 'HTTP 402 insufficient_balance: Insufficient Balance')
       on conflict (model) do update set consecutive_failures = excluded.consecutive_failures, disabled_until = excluded.disabled_until, last_error = excluded.last_error`,
      [DEEPSEEK_FLASH],
    );
    const skippedAnswer = await tick({ questionId: question.id, force: true });
    assert.equal(skippedAnswer.skipped, true);
    assert.equal(skippedAnswer.reason, 'no_credit');
    assert.ok(skippedAnswer.skipped_models?.includes(DEEPSEEK_FLASH));
    assert.deepEqual(skippedAnswer.errors, []);
    assert.equal(skippedAnswer.rounds.length, 0);
    assert.equal((await getSettings()).paused, false);
    assert.equal((await one<{ n: number }>(`select count(*)::int as n from answers`))?.n, answersBefore);
    assert.deepEqual(await one(scoreSummary('all'), ['fake']), summaryBefore);

    // Clear DeepSeek, then cool ALL 4 judges: tick returns skipped: true, reason: 'no_credit' and writes ZERO dirty rows.
    await clearProviderCooldown('deepseek');
    for (const model of [GPT_ASTRA_63, GEMINI_ARGON, QWEN_MAX, HY4]) {
      await q(
        `insert into model_health (model, consecutive_failures, disabled_until, last_error)
         values ($1, 1, now() + interval '6 hours', 'HTTP 401 invalid_api_key: bad key')
         on conflict (model) do update set disabled_until = excluded.disabled_until, last_error = excluded.last_error`,
        [model],
      );
    }
    const skippedJudges = await tick({ questionId: question.id, force: true });
    assert.equal(skippedJudges.skipped, true);
    assert.equal(skippedJudges.reason, 'no_credit');
    assert.equal(skippedJudges.rounds.length, 0);
    assert.deepEqual(skippedJudges.errors, []);
    assert.equal((await getSettings()).paused, false);
    assert.equal((await one<{ n: number }>(`select count(*)::int as n from answers`))?.n, answersBefore);
    assert.deepEqual(await one(scoreSummary('all'), ['fake']), summaryBefore);

    // Author callWithFallback when all 5 providers are skipped throws ModelSkippedNoCredit.
    await q(
      `insert into model_health (model, consecutive_failures, disabled_until, last_error)
       values ('deepseek/deepseek-v4-pro', 1, now() + interval '6 hours', 'HTTP 402 Insufficient Balance')`,
    );
    await assert.rejects(
      callWithFallback(
        refreshed.generators,
        (model) => ({ model, purpose: 'generate', system: 'sys', messages: [{ role: 'user', content: 'hi' }], context: { count: 1 } }),
        'author',
      ),
      ModelSkippedNoCredit,
    );

    // Verify dailyWindow does not count skipped_no_credit rounds against dailyRounds.
    await q(`insert into rounds (id, question_id, status, data_mode) values ('skip-r1', $1, 'skipped_no_credit', 'fake')`, [question.id]);
    const { dailyWindow } = await import('../lib/daily-rounds.ts');
    const win = await dailyWindow();
    assert.equal(win.started, 1); // only okTick counted

    // Cleanup cooldowns for completeness.
    for (const p of ['openai', 'google', 'dashscope', 'hunyuan', 'deepseek'] as const) {
      await clearProviderCooldown(p);
    }
    assert.equal((await skippedProviders()).length, 0);
    void saveSettings;
    void t;
  } finally {
    await pg.close();
  }
});

test('LioLab 2.0 classifies no-credit skips as UNRUN/skipped_no_credit, never FAIL/redline_veto, and blocks false pass/fail gates', async () => {
  const { computeV2TaskCounts, evaluateV2SkipGate, normalizeNoCreditCase, stripHoldoutGate, validateImportRunPayload } = await import('../lib/v2/scoring.ts');
  const { validateGepaProposalPayload } = await import('../lib/v2/gepa.ts');

  const rawCase = {
    case_id: 'c-no-credit',
    scenario: 'planning',
    locale: 'zh',
    risk: 'high',
    title: 'skipped case',
    passed: false,
    status: 'UNRUN' as const,
    skip_reason: 'skipped_no_credit',
    hybrid_score: 0,
    hard_score: 0,
    rubric_score: 0,
    complexity_penalty: 0,
    redline_veto: true, // intentionally bad incoming flag to ensure normalization clears it
    veto_reasons: ['high_risk_ungrounded'],
    pass_at_k: 0,
    pass_pow_k: 0,
    k: 3,
    hard_checks: [],
    rubric_checks: [],
    transcript: [],
    tool_calls: [],
    cards: [],
    state_diff: {},
    simulator_summary: {},
    latency_ms: 0,
    est_cost_cny: 0,
  };

  const normalized = normalizeNoCreditCase(rawCase);
  assert.equal(normalized.status, 'UNRUN');
  assert.equal(normalized.skip_reason, 'skipped_no_credit');
  assert.equal(normalized.redline_veto, false);
  assert.deepEqual(normalized.veto_reasons, []);

  const counts = computeV2TaskCounts([
    { ...rawCase, case_id: 'c-pass', status: 'PASS', skip_reason: null, passed: true, redline_veto: false, veto_reasons: [] },
    rawCase,
  ]);
  assert.equal(counts.pass_count, 1);
  assert.equal(counts.fail_count, 0);
  assert.equal(counts.unrun_count, 1);
  assert.equal(counts.skipped_no_credit_count, 1);
  assert.equal(counts.redline_veto_count, 0);
  assert.equal(counts.has_skipped_samples, true);

  const gateEval = evaluateV2SkipGate({ gate_passed: true, promotion_eligible: true, cases: [rawCase] });
  assert.equal(gateEval.gate_status, 'inconclusive_skipped');
  assert.equal(gateEval.gate_passed, false);
  assert.equal(gateEval.promotion_eligible, false);
  assert.equal(gateEval.inconclusive, true);

  const stripped = stripHoldoutGate({
    candidate_id: 'cand-1',
    dataset_sha256: 'a'.repeat(32),
    leakage_check_passed: true,
    case_count: 10,
    passed_count: 9,
    hybrid_score: 90,
    hard_score: 90,
    rubric_score: 90,
    rubric_calibrated: true,
    pass_pow_k: 0.9,
    redline_veto_count: 0,
    hard_breakdown: {},
    avg_latency_ms: 100,
    est_cost_cny: 0.01,
    gate_passed: true,
    promotion_eligible: true,
    skipped_no_credit_count: 1,
  });
  assert.equal(stripped.gate_status, 'inconclusive_skipped');
  assert.equal(stripped.gate_passed, false);
  assert.equal(stripped.promotion_eligible, false);
  assert.ok(stripped.gate_reasons.includes('skipped_no_credit'));

  // Import validator refuses skipped_no_credit flagged as redline_veto: true.
  const badImport = validateImportRunPayload({
    run_id: 'r-bad',
    split: 'dev',
    candidate_id: 'c1',
    dataset_sha256: 'b'.repeat(32),
    summary: { hybrid_score: 0, hard_score: 0, rubric_score: 0, pass_pow_k: 0, redline_veto_count: 0, avg_latency_ms: 0, est_cost_cny: 0 },
    cases: [rawCase],
  });
  assert.equal(badImport.ok, false);

  // GEPA proposal accepts skipped_no_credit status and refuses gate_passed=true when holdout has skipped samples.
  const baseProposal = {
    version: 'g2c-gepa-proposal.1',
    proposal_id: 'prop-skip-1',
    run_id: 'run-skip-1',
    candidate_id: 'cand-1',
    parent_candidate_id: null,
    allowed_slots: ['intent_packs'],
    slot_diffs: [],
    complexity: { baseline_chars: 100, candidate_chars: 100, char_delta: 0, penalty_before: 0, penalty_after: 0, penalty_delta: 0 },
    dev_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    val_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    holdout_gate: {
      candidate_id: 'cand-1',
      dataset_sha256: 'c'.repeat(32),
      leakage_check_passed: true,
      case_count: 10,
      passed_count: 9,
      hybrid_score: 90,
      hard_score: 90,
      rubric_score: 90,
      rubric_calibrated: true,
      pass_pow_k: 0.9,
      redline_veto_count: 0,
      avg_latency_ms: 100,
      est_cost_cny: 0.01,
      gate_passed: true,
      promotion_eligible: true,
      unrun_count: 1,
      skipped_no_credit_count: 1,
    },
    calibration_status: { status: 'calibrated', calibrated: true, promotion_eligible: true, signed_sample_size: 50, target_golden_set: 50, tpr: 0.9, tnr: 0.9, blocking_reasons: [] },
    execution_mode: 'real_model_mock_transport',
    critical_scenario_regressions: 0,
    requires_human_review: true,
    auto_deploy: false,
    markdown: 'test',
  };
  assert.equal(validateGepaProposalPayload({ ...baseProposal, gate_status: 'skipped_no_credit', gate_passed: false }).ok, true);
  assert.equal(validateGepaProposalPayload({ ...baseProposal, gate_status: 'gate_passed', gate_passed: true }).ok, false);
});
