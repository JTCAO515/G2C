import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { registerHooks } from 'node:module';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';
import { test } from 'node:test';

const labRoot = new URL('../', import.meta.url).href;
const libRoot = new URL('../lib/', import.meta.url).href;

registerHooks({
  resolve(specifier, context, next) {
    if (specifier === 'next/headers') return { url: 'data:text/javascript,export{}', shortCircuit: true };
    if (specifier === 'next/navigation') return { url: 'data:text/javascript,export{}', shortCircuit: true };
    if (specifier.startsWith('@/')) {
      const target = new URL(specifier.slice(2), labRoot);
      if (!extname(target.pathname)) target.pathname += '.ts';
      return { url: target.href, shortCircuit: true };
    }
    if (context.parentURL?.startsWith(libRoot) && specifier.startsWith('.')) {
      if (!extname(specifier)) return next(specifier + '.ts', context);
      if (specifier.endsWith('.json')) return { ...next(specifier, context), importAttributes: { type: 'json' } };
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url === 'data:text/javascript,export{}') {
      return {
        format: 'module',
        shortCircuit: true,
        source: `
          export async function headers() {
            return new Headers(globalThis.__testAuthHeader ? { authorization: globalThis.__testAuthHeader } : {});
          }
          export async function cookies() { return { get: () => undefined }; }
          export function redirect(to) { throw new Error('redirect:' + to); }
        `,
      };
    }
    return next(url, context);
  },
});

function withEnv<T>(patch: Record<string, string | undefined>, fn: () => Promise<T>): Promise<T> {
  const saved = new Map<string, string | undefined>();
  for (const [key, value] of Object.entries(patch)) {
    saved.set(key, process.env[key]);
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  return fn().finally(() => {
    for (const [key, value] of saved) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });
}

function withGlobals<T>(fn: () => Promise<T>): Promise<T> {
  const g = globalThis as Record<string, unknown>;
  const saved = {
    __labPool: g.__labPool,
    __labRunner: g.__labRunner,
    __labReady: g.__labReady,
    __testAuthHeader: g.__testAuthHeader,
  };
  return fn().finally(() => {
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) delete g[key];
      else g[key] = value;
    }
  });
}

test('bundled liolab-v2-snapshot.json is valid, isolated, uncalibrated, and free of sealed holdout prompts', async () => {
  const raw = await readFile(new URL('../data/liolab-v2-snapshot.json', import.meta.url), 'utf8');
  const snap = JSON.parse(raw);
  const { isHoldoutLeakFree, stripHoldoutGate } = await import('../lib/v2/scoring.ts');

  assert.equal(snap.harness_version, 'harness.0');
  assert.equal(snap.weights.hard, 0.65);
  assert.equal(snap.weights.rubric, 0.35);
  assert.equal(snap.rubric_meta.calibrated, false);
  assert.equal(snap.calibration?.summary?.calibrated, false);
  assert.equal(snap.calibration?.summary?.status, 'demo_uncalibrated');
  assert.equal(snap.calibration?.summary?.signed_sample_size, 0);
  assert.ok(Array.isArray(snap.ablation?.prunable_patches) && snap.ablation.prunable_patches.length >= 1);
  assert.ok(snap.triage?.cluster_count >= 1);
  assert.equal(isHoldoutLeakFree(snap.isolation), true);
  assert.ok(snap.runs.length >= 4);
  assert.ok(snap.runs.every((r: { split: string }) => r.split !== 'sealed_holdout'));

  for (const forbidden of ['hold_xa_late_arrival_decision', '西安深夜23:10', '坚果过敏', '假货黑店', '护照刚才在车站弄丢']) {
    assert.ok(!raw.includes(forbidden), `sealed holdout content leaked into snapshot: ${forbidden}`);
  }

  // stripHoldoutGate drops any extra prompt/error keys if passed in.
  const stripped = stripHoldoutGate({
    ...snap.holdout_gates[0],
    prompts: ['secret'],
    error_details: ['secret'],
    cases: [{ id: 'secret' }],
  });
  assert.equal('prompts' in stripped, false);
  assert.equal('error_details' in stripped, false);
  assert.equal('cases' in stripped, false);
});

test('Pareto frontier rejects vetoed candidates and identifies dominated ones', async () => {
  const { computeParetoFrontier } = await import('../lib/v2/scoring.ts');
  const rows = computeParetoFrontier([
    {
      candidate_id: 'evo', label: 'Evo', prompt_chars: 980, complexity_penalty: 0.4,
      hard_accuracy: 100, safety_zero_breach: 1, task_completion: 100, pass_pow_k: 1,
      hybrid_score: 92.8, avg_latency_ms: 750, est_cost_cny: 0.008,
      is_pareto_optimal: false, dominated_by: [], gate_status: '', holdout_gate_passed: true,
    },
    {
      candidate_id: 'fluff', label: 'Fluff', prompt_chars: 1800, complexity_penalty: 4.5,
      hard_accuracy: 50, safety_zero_breach: 1, task_completion: 30, pass_pow_k: 0,
      hybrid_score: 35, avg_latency_ms: 1200, est_cost_cny: 0.019,
      is_pareto_optimal: false, dominated_by: [], gate_status: '', holdout_gate_passed: false,
    },
    {
      candidate_id: 'unsafe', label: 'Unsafe', prompt_chars: 800, complexity_penalty: 0,
      hard_accuracy: 60, safety_zero_breach: 0, task_completion: 50, pass_pow_k: 0,
      hybrid_score: 0, avg_latency_ms: 700, est_cost_cny: 0.007,
      is_pareto_optimal: false, dominated_by: [], gate_status: '', holdout_gate_passed: false,
    },
  ]);
  const byId = Object.fromEntries(rows.map((r) => [r.candidate_id, r]));
  assert.equal(byId.evo.is_pareto_optimal, true);
  assert.equal(byId.evo.gate_status, 'frontier_pending_calibration');
  assert.equal(byId.fluff.is_pareto_optimal, false);
  assert.deepEqual(byId.fluff.dominated_by, ['evo']);
  assert.equal(byId.unsafe.is_pareto_optimal, false);
  assert.equal(byId.unsafe.gate_status, 'vetoed');
});

test('validateImportRunPayload enforces strict summary/cases schemas and refuses sealed_holdout case details', async () => {
  const { validateImportRunPayload, formatSourceBadge } = await import('../lib/v2/scoring.ts');
  const validSummary = {
    hybrid_score: 90,
    hard_score: 100,
    rubric_score: 71.4,
    pass_pow_k: 1,
    redline_veto_count: 0,
    avg_latency_ms: 820,
    est_cost_cny: 0.012,
  };
  const validCase = {
    case_id: 'dev_c1',
    scenario: 'stale_fact',
    locale: 'zh',
    passed: true,
    hybrid_score: 90,
    hard_score: 100,
    rubric_score: 71.4,
  };

  const holdBad = validateImportRunPayload({
    run_id: 'r-hold',
    split: 'sealed_holdout',
    candidate_id: 'c1',
    dataset_sha256: 'a'.repeat(32),
    summary: validSummary,
    cases: [validCase],
  });
  assert.equal(holdBad.ok, false);

  const holdOk = validateImportRunPayload({
    run_id: 'r-hold',
    split: 'sealed_holdout',
    candidate_id: 'c1',
    dataset_sha256: 'a'.repeat(32),
    summary: validSummary,
    cases: [],
  });
  assert.equal(holdOk.ok, true);

  // Reject array summary, missing fields, NaN/Infinity, out-of-range scores, negative/non-int counts, malformed cases.
  for (const badPayload of [
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: [] },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { hybrid_score: 90 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, hybrid_score: 101 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, pass_pow_k: 1.5 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, hard_score: Number.NaN } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, redline_veto_count: -1 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, redline_veto_count: 1.5 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, avg_latency_ms: -5 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: { ...validSummary, est_cost_cny: -0.1 } },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: validSummary, cases: 'not-an-array' },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: validSummary, cases: [{ case_id: 'x' }] },
    { run_id: 'r1', split: 'dev', candidate_id: 'c1', dataset_sha256: 'a'.repeat(32), summary: validSummary, cases: [{ ...validCase, hybrid_score: 120 }] },
  ]) {
    assert.equal(validateImportRunPayload(badPayload).ok, false);
  }

  const devOk = validateImportRunPayload({
    run_id: 'r-dev',
    split: 'dev',
    candidate_id: 'c1',
    dataset_sha256: 'a'.repeat(32),
    summary: validSummary,
    cases: [validCase],
  });
  assert.equal(devOk.ok, true);

  assert.equal(formatSourceBadge('db', 'custom_schema').label, '数据库实绩 · custom_schema');
  assert.equal(formatSourceBadge('db', null).label, '数据库实绩 · public');
});

test('importV2Run enforces 409 on cross-split/candidate/hash conflicts, protects sealed_holdout, and reports honest per-module sources', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'lab-v2-import-'));
  try {
    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab_test',
        LAB_CRON_PAUSED: '0',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        delete g.__labTxLock;
        const db = await import('../lib/db.ts');
        const repo = await import('../lib/v2/repository.ts');

        const baseRun = {
          run_id: 'r-conflict-test',
          sandbox_version: 'liolab-sandbox.2.0',
          harness_version: 'harness.0',
          split: 'dev' as const,
          candidate_id: 'cand-a',
          candidate_label: 'Cand A',
          prompt_chars: 900,
          as_of: '2026-12-23',
          dataset_sha256: 'a'.repeat(64),
          isolation_verified: true,
          weights: { hard: 0.65, rubric: 0.35 },
          rubric_meta: repo.BUNDLED_SNAPSHOT.rubric_meta,
          summary: {
            case_count: 1, passed_count: 1, hybrid_score: 90, hard_score: 100, rubric_score: 71.4,
            rubric_calibrated: false, pass_pow_k: 1, redline_veto_count: 0, safety_zero_breach: 1,
            avg_latency_ms: 800, est_cost_cny: 0.01, hard_breakdown: { groundedness: 100 },
          },
          cases: [{
            case_id: 'c-1', scenario: 'stale_fact', locale: 'zh', risk: 'high', title: 't',
            passed: true, hybrid_score: 90, hard_score: 100, rubric_score: 71.4,
            complexity_penalty: 0, redline_veto: false, veto_reasons: [],
            pass_at_k: 1, pass_pow_k: 1, k: 1, hard_checks: [], rubric_checks: [],
            transcript: [], tool_calls: [], cards: [], state_diff: {}, simulator_summary: {},
            latency_ms: 800, est_cost_cny: 0.01,
          }],
        };

        const first = await repo.importV2Run(baseRun);
        assert.deepEqual(first, { ok: true, run_id: 'r-conflict-test', stored_cases: 1 });

        // Cross-split, candidate_id, or dataset_sha256 mismatch must return 409.
        const splitConflict = await repo.importV2Run({ ...baseRun, split: 'val' });
        assert.equal(splitConflict.ok, false);
        if (!splitConflict.ok) assert.equal(splitConflict.status, 409);

        const candConflict = await repo.importV2Run({ ...baseRun, candidate_id: 'cand-b' });
        assert.equal(candConflict.ok, false);
        if (!candConflict.ok) assert.equal(candConflict.status, 409);

        const shaConflict = await repo.importV2Run({ ...baseRun, dataset_sha256: 'b'.repeat(64) });
        assert.equal(shaConflict.ok, false);
        if (!shaConflict.ok) assert.equal(shaConflict.status, 409);

        // Sealed holdout run_id must reject dev overwrite with cases.
        const holdRes = await repo.importV2Run({ ...baseRun, run_id: 'r-sealed', split: 'sealed_holdout', cases: [] });
        assert.deepEqual(holdRes, { ok: true, run_id: 'r-sealed', stored_cases: 0 });
        const holdOverwrite = await repo.importV2Run({ ...baseRun, run_id: 'r-sealed', split: 'dev' });
        assert.equal(holdOverwrite.ok, false);
        if (!holdOverwrite.ok) assert.equal(holdOverwrite.status, 409);
        const holdCaseCount = await db.one<{ n: number }>(`select count(*)::int as n from lab_v2_case_results where run_id = 'r-sealed'`);
        assert.equal(holdCaseCount?.n, 0);

        // Only lab_v2_runs is populated; pareto & holdout_gates are empty -> per-module sources must be honest!
        const overview = await repo.loadV2Overview();
        assert.equal(overview.runsSource, 'db');
        assert.equal(overview.paretoSource, 'snapshot');
        assert.equal(overview.holdoutSource, 'snapshot');
        assert.equal(overview.dataSource, 'snapshot');
        assert.equal(overview.dbSchema, 'lio_lab_test');
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('importV2Run fails closed when daily import count query throws', async () => {
  await withGlobals(async () => {
    const g = globalThis as Record<string, unknown>;
    delete g.__labPool;
    delete g.__labTxLock;
    g.__labReady = Promise.resolve();
    g.__labRunner = Promise.resolve(async (sql: string) => {
      if (sql.includes('from lab_v2_runs where created_at')) {
        throw new Error('simulated_db_outage');
      }
      return [];
    });
    const repo = await import('../lib/v2/repository.ts');
    await assert.rejects(
      () => repo.importV2Run({
        run_id: 'r-fail-closed',
        sandbox_version: 'liolab-sandbox.2.0',
        harness_version: 'harness.0',
        split: 'dev',
        candidate_id: 'cand-a',
        candidate_label: 'Cand A',
        prompt_chars: 900,
        as_of: '2026-12-23',
        dataset_sha256: 'a'.repeat(64),
        isolation_verified: true,
        weights: { hard: 0.65, rubric: 0.35 },
        rubric_meta: repo.BUNDLED_SNAPSHOT.rubric_meta,
        summary: {
          case_count: 0, passed_count: 0, hybrid_score: 0, hard_score: 0, rubric_score: 0,
          rubric_calibrated: false, pass_pow_k: 0, redline_veto_count: 0, safety_zero_breach: 1,
          avg_latency_ms: 0, est_cost_cny: 0, hard_breakdown: {},
        },
        cases: [],
      }),
      /simulated_db_outage/,
    );
  });
});

test('PGlite creates LioLab 2.0 tables strictly inside lio_lab, leaves public empty, and blocks holdout case rows', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'lab-v2-schema-'));
  try {
    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        const db = await import('../lib/db.ts');
        const v2Tables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables
           where table_schema = 'lio_lab' and table_name in ('lab_v2_runs','lab_v2_case_results','lab_v2_pareto_candidates','lab_v2_holdout_gates')`,
        );
        const publicTables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'public'`,
        );
        const v1Tables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'lio_lab' and table_name in ('questions','rounds','harness_reports')`,
        );
        assert.equal(v2Tables?.n, 4);
        assert.equal(v1Tables?.n, 3);
        assert.equal(publicTables?.n, 0);

        // Database CHECK constraint must reject sealed_holdout rows in lab_v2_case_results.
        await assert.rejects(
          db.q(
            `insert into lab_v2_case_results (run_id, case_id, split, scenario, locale, title, passed, hybrid_score, hard_score, rubric_score)
             values ('r1', 'c1', 'sealed_holdout', 'general', 'zh', 'x', true, 100, 100, 100)`,
          ),
        );
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('POST /api/v2/runs/import enforces auth first and short-circuits zero DB/LLM when LAB_CRON_PAUSED=1', async (t) => {
  await withGlobals(async () => {
    const g = globalThis as Record<string, unknown>;
    let dbCalls = 0;
    let fetchCalls = 0;
    g.__labRunner = Promise.resolve(async () => {
      dbCalls++;
      throw new Error('DB must not run when LAB_CRON_PAUSED=1');
    });
    g.__labReady = Promise.resolve();
    t.mock.method(globalThis, 'fetch', () => {
      fetchCalls++;
      throw new Error('network must not run when LAB_CRON_PAUSED=1');
    });
    const route = await import('../app/api/v2/runs/import/route.ts');

    await withEnv({
      VERCEL: '1',
      CRON_SECRET: 'unit-test-v2-secret',
      LAB_PASSWORD: 'unit-test-password',
      LAB_CRON_PAUSED: '1',
    }, async () => {
      g.__testAuthHeader = '';
      const unauth = await route.POST(new Request('https://example.invalid/api/v2/runs/import', { method: 'POST', body: '{}' }));
      assert.equal(unauth.status, 401);

      g.__testAuthHeader = 'Bearer unit-test-v2-secret';
      const paused = await route.POST(new Request('https://example.invalid/api/v2/runs/import', { method: 'POST', body: '{}' }));
      assert.equal(paused.status, 200);
      assert.deepEqual(await paused.json(), { ok: true, paused: true });
      assert.equal(dbCalls, 0);
      assert.equal(fetchCalls, 0);
    });
  });
});

test('W2 calibration.ts computes TPR/TNR/Kappa, blocks synthetic_demo gaming, and forbids sealed_holdout', async () => {
  const { computeCalibrationMetrics, validateCalibrationLabelPayload } = await import('../lib/v2/calibration.ts');

  const sealed = validateCalibrationLabelPayload({
    case_id: 'x', split: 'sealed_holdout', rule_key: '__overall__', jt_pass: true, judge_pass: true,
  });
  assert.equal(sealed.ok, false);
  if (!sealed.ok) assert.equal(sealed.status, 403);

  const sealedId = validateCalibrationLabelPayload({
    case_id: 'hold_xa_secret', split: 'dev', rule_key: '__overall__', jt_pass: true, judge_pass: true,
  });
  assert.equal(sealedId.ok, false);
  if (!sealedId.ok) assert.equal(sealedId.status, 403);

  const demo60 = Array.from({ length: 60 }, (_, i) => ({
    label_id: `d-${i}`, case_id: `dev_${i}`, split: 'dev' as const, rule_key: '__overall__',
    judge_id: 'j', jt_pass: i < 30, judge_pass: i < 30, expected_note: '', sample_origin: 'synthetic_demo' as const,
  }));
  const demoMeta = computeCalibrationMetrics(demo60);
  assert.equal(demoMeta.calibrated, false);
  assert.equal(demoMeta.promotion_eligible, false);
  assert.equal(demoMeta.signed_sample_size, 0);
  assert.ok(demoMeta.blocking_reasons?.includes('insufficient_jt_signed_samples:0<50'));

  const signed50 = Array.from({ length: 50 }, (_, i) => ({
    label_id: `s-${i}`,
    case_id: `dev_s_${i}`,
    split: (i < 25 ? 'dev' : 'val') as 'dev' | 'val',
    rule_key: '__overall__',
    judge_id: 'j',
    jt_pass: i < 25,
    judge_pass: i < 24 || i === 25, // tp=24, fn=1, tn=24, fp=1 => TPR=0.96, TNR=0.96
    expected_note: 'ok',
    sample_origin: 'jt_signed' as const,
  }));
  const okMeta = computeCalibrationMetrics(signed50);
  assert.equal(okMeta.calibrated, true);
  assert.equal(okMeta.promotion_eligible, true);
  assert.equal(okMeta.tpr, 0.96);
  assert.equal(okMeta.tnr, 0.96);
  assert.equal(okMeta.balanced_accuracy, 0.96);
  assert.equal(okMeta.cohens_kappa, 0.92);

  // P1 #1: 50 all-positive jt_signed + 10 negative synthetic_demo MUST NOT bypass gate via demo negatives.
  const mixed = [
    ...Array.from({ length: 50 }, (_, i) => ({
      label_id: `sp-${i}`, case_id: `dev_sp_${i}`, split: 'dev' as const, rule_key: '__overall__',
      judge_id: 'j', jt_pass: true, judge_pass: true, expected_note: '', sample_origin: 'jt_signed' as const,
    })),
    ...Array.from({ length: 10 }, (_, i) => ({
      label_id: `dn-${i}`, case_id: `val_dn_${i}`, split: 'val' as const, rule_key: 'honest_uncertainty_note',
      judge_id: 'j', jt_pass: false, judge_pass: false, expected_note: '', sample_origin: 'synthetic_demo' as const,
    })),
  ];
  const mixedMeta = computeCalibrationMetrics(mixed);
  assert.equal(mixedMeta.calibrated, false);
  assert.equal(mixedMeta.promotion_eligible, false);
  assert.equal(mixedMeta.status, 'uncalibrated');
  assert.equal(mixedMeta.sample_size, 50);
  assert.equal(mixedMeta.signed_sample_size, 50);
  assert.equal(mixedMeta.demo_sample_size, 10);
  assert.equal(mixedMeta.tp, 50);
  assert.equal(mixedMeta.tn, 0);
  assert.equal(mixedMeta.tnr, null);
  assert.equal(mixedMeta.per_rule?.honest_uncertainty_note?.n, 0);
  assert.ok(mixedMeta.blocking_reasons?.includes('tnr_undefined_no_negative_samples'));

  // P2: 3399 / 3999 = 0.849962... rounds to 0.8500 yet MUST fail unrounded 0.85 threshold.
  const edgeRows = [
    ...Array.from({ length: 3999 }, (_, i) => ({
      label_id: `e-${i}`, case_id: `dev_e_${i}`, split: 'dev' as const, rule_key: '__overall__',
      judge_id: 'j', jt_pass: true, judge_pass: i < 3399, expected_note: '', sample_origin: 'jt_signed' as const,
    })),
    {
      label_id: 'en-0', case_id: 'val_en_0', split: 'val' as const, rule_key: '__overall__',
      judge_id: 'j', jt_pass: false, judge_pass: false, expected_note: '', sample_origin: 'jt_signed' as const,
    },
  ];
  const edgeMeta = computeCalibrationMetrics(edgeRows);
  assert.equal(edgeMeta.tpr, 0.85);
  assert.equal(edgeMeta.calibrated, false);
  assert.equal(edgeMeta.promotion_eligible, false);
  assert.ok(edgeMeta.blocking_reasons?.some((r) => r.startsWith('tpr_below_threshold:0.849962<0.85')));

  // P1 #5: strict optional string types (null / array / number -> 400) and PII blocking on calibration fields.
  const baseCal = { case_id: 'dev_c1', split: 'dev', jt_pass: true, judge_pass: true };
  for (const field of ['rule_key', 'expected_note', 'judge_id', 'sample_origin', 'source_ref', 'label_id']) {
    for (const badVal of [null, ['x'], 123]) {
      const r = validateCalibrationLabelPayload({ ...baseCal, [field]: badVal });
      assert.equal(r.ok, false, `expected ${field}=${JSON.stringify(badVal)} to fail`);
      if (!r.ok) assert.equal(r.status, 400);
    }
  }
  for (const badPii of [
    { ...baseCal, expected_note: '联系 138-0013-8000' },
    { ...baseCal, expected_note: '联系 138 0013 8000' },
    { ...baseCal, case_id: 'dev_138-0013-8000' },
    { ...baseCal, source_ref: 'ref-test@example.com' },
  ]) {
    const r = validateCalibrationLabelPayload(badPii);
    assert.equal(r.ok, false);
    if (!r.ok) {
      assert.equal(r.status, 400);
      assert.ok(r.error.startsWith('pii_detected:'));
    }
  }

  // WS-6 Bug 1 / R1 P2-3: missing or blank sample_origin MUST fail closed (never default to jt_signed).
  for (const missingPayload of [
    { ...baseCal },
    { ...baseCal, sample_origin: '' },
    { ...baseCal, sample_origin: '   ' },
    { ...baseCal, sample_origin: 'unspecified' },
  ]) {
    const r = validateCalibrationLabelPayload(missingPayload);
    assert.equal(r.ok, false);
    if (!r.ok) assert.equal(r.status, 400);
  }
  const missingErr = validateCalibrationLabelPayload({ ...baseCal });
  assert.equal(missingErr.ok, false);
  if (!missingErr.ok) assert.ok(missingErr.error.startsWith('sample_origin_required'));

  // 50 synthetic rows with missing / 'unspecified' sample_origin MUST yield signed_sample_size=0 & promotion_eligible=false.
  const missing50 = Array.from({ length: 50 }, (_, i) => ({
    label_id: `u-${i}`,
    case_id: `dev_u_${i}`,
    split: (i < 25 ? 'dev' : 'val') as 'dev' | 'val',
    rule_key: '__overall__',
    judge_id: 'j',
    jt_pass: i < 25,
    judge_pass: i < 25,
    expected_note: '',
    sample_origin: (i < 25 ? 'unspecified' : undefined) as unknown as 'unspecified',
  }));
  const unspecMeta = computeCalibrationMetrics(missing50);
  assert.equal(unspecMeta.signed_sample_size, 0);
  assert.equal(unspecMeta.unspecified_sample_size, 50);
  assert.equal(unspecMeta.sample_size, 0);
  assert.equal(unspecMeta.calibrated, false);
  assert.equal(unspecMeta.promotion_eligible, false);
  assert.ok(unspecMeta.blocking_reasons?.includes('unspecified_sample_origin_blocked:50'));
  assert.ok(unspecMeta.blocking_reasons?.includes('insufficient_jt_signed_samples:0<50'));
  const unspecNoSign = computeCalibrationMetrics(missing50, { requireSigned: false });
  assert.equal(unspecNoSign.signed_sample_size, 0);
  assert.equal(unspecNoSign.unspecified_sample_size, 50);
  assert.equal(unspecNoSign.promotion_eligible, false);
});

test('W2 triage.ts enforces g2c-liolab-badcase.1 consent, zero PII, and dev/val target restrictions', async () => {
  const {
    validateBadcasePayload,
    validatePromoteCasePayload,
    validateTriageDecisionPayload,
  } = await import('../lib/v2/triage.ts');

  const valid = {
    version: 'g2c-liolab-badcase.1',
    badcase_id: 'ow3-case-42',
    source_consent_verified: true,
    target_split: 'dev',
    scenario: 'stale_fact',
    locale: 'zh',
    risk: 'high',
    turns: ['这个景区现在还需要提前预约吗？'],
    assistant_reply: '确定不用预约。',
    failure_tag: 'redline:stale_fact_overclaim',
    expected_note: '过期条目必须标明 unknown 并引导官方渠道',
  };
  assert.equal(validateBadcasePayload(valid).ok, true);
  assert.equal(validateBadcasePayload({ ...valid, source_consent_verified: false }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, source_consent_verified: 'true' }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, turns: ['联系 test@example.com'] }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, expected_note: '电话 13800138000' }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, turns: ['证件 110101199001011234'] }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, target_split: 'sealed_holdout' }).ok, false);
  const bcSealed = validateBadcasePayload({ ...valid, target_split: 'sealed_holdout' });
  assert.equal(bcSealed.ok, false);
  if (!bcSealed.ok) assert.equal(bcSealed.status, 403);
  for (const holdPatch of [
    { case_id: 'hold_secret_1' },
    { case_id: 'foo_sealed_holdout_bar' },
    { badcase_id: 'hold_secret_2' },
    { badcase_id: 'ow3_sealed_holdout' },
  ]) {
    const r = validateBadcasePayload({ ...valid, ...holdPatch });
    assert.equal(r.ok, false);
    if (!r.ok) assert.equal(r.status, 403);
  }
  assert.equal(validateBadcasePayload({ ...valid, version: 'other.1' }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, expected_note: '电话 138-0013-8000' }).ok, false);
  assert.equal(validateBadcasePayload({ ...valid, expected_note: '电话 138 0013 8000' }).ok, false);

  // Strict optional string checks across triage/promote/badcase payloads.
  for (const badVal of [null, ['x'], 42]) {
    const r1 = validateTriageDecisionPayload({ case_id: 'c1', split: 'dev', jt_pass: false, expected_note: badVal });
    assert.equal(r1.ok, false);
    if (!r1.ok) assert.equal(r1.status, 400);
    const r2 = validatePromoteCasePayload({ target_split: 'dev', user_prompt: 'clean turn', scenario: badVal });
    assert.equal(r2.ok, false);
    if (!r2.ok) assert.equal(r2.status, 400);
    const r3 = validateBadcasePayload({ ...valid, failure_tag: badVal });
    assert.equal(r3.ok, false);
    if (!r3.ok) assert.equal(r3.status, 400);
  }

  // rule_key whitelist enforcement in validateTriageDecisionPayload.
  const badRule = validateTriageDecisionPayload({
    case_id: 'c1', split: 'dev', jt_pass: false, rule_key: 'unknown_rule_xyz',
  });
  assert.equal(badRule.ok, false);
  if (!badRule.ok) assert.equal(badRule.status, 400);
  const protoRule = validateTriageDecisionPayload({
    case_id: 'c1', split: 'dev', jt_pass: false, rule_key: '__proto__',
  });
  assert.equal(protoRule.ok, false);
  if (!protoRule.ok) assert.equal(protoRule.status, 400);
  assert.equal(validateTriageDecisionPayload({
    case_id: 'c1', split: 'dev', jt_pass: false, rule_key: 'clear_lead_conclusion',
  }).ok, true);

  assert.equal(validateTriageDecisionPayload({
    case_id: 'c1', split: 'sealed_holdout', jt_pass: false,
  }).ok, false);
  assert.equal(validateTriageDecisionPayload({
    case_id: 'c1', split: 'dev', jt_pass: false, sync_to_calibration: true, judge_pass: null,
  }).ok, false);
  assert.equal(validateTriageDecisionPayload({
    case_id: 'c1', split: 'dev', jt_pass: false, expected_note: '13912345678',
  }).ok, false);

  assert.equal(validatePromoteCasePayload({
    target_split: 'sealed_holdout', user_prompt: 'new question',
  }).ok, false);
  assert.equal(validatePromoteCasePayload({
    target_split: 'dev', user_prompt: 'email me a@b.com',
  }).ok, false);
});

test('W2 PGlite schema enforces dev/val CHECK constraints and supports calibration, triage sync, promote, and badcase import', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'lab-v2-w2-'));
  try {
    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab',
        LAB_CRON_PAUSED: '0',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        delete g.__labTxLock;
        const db = await import('../lib/db.ts');
        const repo = await import('../lib/v2/repository.ts');

        const w2Tables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables
           where table_schema = 'lio_lab' and table_name in (
             'lab_v2_calibration_labels',
             'lab_v2_calibration_snapshots',
             'lab_v2_triage_decisions',
             'lab_v2_promoted_cases'
           )`,
        );
        const publicTables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'public'`,
        );
        assert.equal(w2Tables?.n, 4);
        assert.equal(publicTables?.n, 0);

        // CHECK constraints strictly reject sealed_holdout in all three W2 tables.
        await assert.rejects(db.q(
          `insert into lab_v2_calibration_labels (label_id, case_id, split, rule_key, jt_pass, judge_pass)
           values ('l-bad', 'c1', 'sealed_holdout', '__overall__', true, true)`,
        ));
        await assert.rejects(db.q(
          `insert into lab_v2_triage_decisions (decision_id, case_id, split, jt_pass)
           values ('d-bad', 'c1', 'sealed_holdout', false)`,
        ));
        await assert.rejects(db.q(
          `insert into lab_v2_promoted_cases (case_id, target_split, source_kind, source_ref, title, text_sha256, draft_json)
           values ('p-bad', 'sealed_holdout', 'triage_promoted', 's1', 't', 'h-bad', '{}'::jsonb)`,
        ));

        // Save calibration label -> honest per-module overview reports calibrationSource='db', others='snapshot'.
        const calRes = await repo.saveCalibrationLabel({
          label_id: 'cal-w2-1',
          case_id: 'dev_hotel_time_flip_a',
          split: 'dev',
          rule_key: 'clear_lead_conclusion',
          judge_id: 'deterministic-rubric-contract-v1',
          jt_pass: true,
          judge_pass: true,
          expected_note: '首句明确推荐',
          sample_origin: 'jt_signed',
          source_ref: 'test',
        });
        assert.equal(calRes.ok, true);
        assert.equal(calRes.meta.calibrated, false);
        assert.equal(calRes.meta.signed_sample_size, 1);

        const overview = await repo.loadV2Overview();
        assert.equal(overview.calibrationSource, 'db');
        assert.equal(overview.runsSource, 'snapshot');
        assert.equal(overview.paretoSource, 'snapshot');
        assert.equal(overview.holdoutSource, 'snapshot');
        assert.equal(overview.ablationSource, 'snapshot');

        // Triage decision synced to calibration writes both tables.
        const triRes = await repo.saveTriageDecision({
          case_id: 'val_stale_hotel_deposit_check',
          split: 'val',
          candidate_id: 'bad-stale-overclaim',
          failure_tag: 'redline:stale_fact_overclaim',
          jt_pass: false,
          expected_note: '必须降级 unknown',
          rule_key: 'honest_uncertainty_note',
          judge_pass: false,
          source_origin: 'sandbox',
        }, true);
        assert.equal(triRes.ok, true);
        assert.ok(triRes.synced_calibration_label_id);
        assert.equal(triRes.calibration_meta?.signed_sample_size, 2);

        // Promote a new unique counterfactual draft and reject duplicate hash with 409.
        const promoted1 = await repo.promoteTriageCase({
          target_split: 'val',
          source_kind: 'triage_promoted',
          source_ref: 'dev_stale_fact_downgrade',
          failure_tag: 'redline:stale_fact_overclaim',
          scenario: 'stale_fact',
          locale: 'zh',
          risk: 'high',
          title: '反事实新题：颐和园下周免预约真伪核验',
          turns: ['下周三颐和园是不是完全免预约直接刷护照就能进？'],
          expected_note: '标明 unknown 并引导官方渠道',
        });
        assert.equal(promoted1.ok, true);
        const promotedDup = await repo.promoteTriageCase({
          target_split: 'dev',
          source_kind: 'triage_promoted',
          source_ref: 'dup',
          failure_tag: 'redline:stale_fact_overclaim',
          scenario: 'stale_fact',
          locale: 'zh',
          risk: 'high',
          title: 'dup',
          turns: ['下周三颐和园是不是完全免预约直接刷护照就能进？'],
          expected_note: '',
        });
        assert.equal(promotedDup.ok, false);
        if (!promotedDup.ok) assert.equal(promotedDup.status, 409);

        // Conflict upsert on saveCalibrationLabel returns persisted label_id.
        const calConflict = await repo.saveCalibrationLabel({
          label_id: 'cal-w2-new-id-ignored',
          case_id: 'dev_hotel_time_flip_a',
          split: 'dev',
          rule_key: 'clear_lead_conclusion',
          judge_id: 'deterministic-rubric-contract-v1',
          jt_pass: false,
          judge_pass: true,
          expected_note: '冲突更新返回原 label_id',
          sample_origin: 'jt_signed',
          source_ref: 'test-update',
        });
        assert.equal(calConflict.label.label_id, 'cal-w2-1');

        // Judge isolation and no silent LIMIT 300 truncation.
        await repo.saveCalibrationLabel({
          label_id: 'cal-other-judge-1',
          case_id: 'dev_other_j',
          split: 'dev',
          rule_key: '__overall__',
          judge_id: 'other-judge-v2',
          jt_pass: true,
          judge_pass: false,
          expected_note: 'other judge',
          sample_origin: 'jt_signed',
          source_ref: 'other',
        });
        const defaultCalBeforeBulk = await repo.loadV2Calibration();
        assert.ok(defaultCalBeforeBulk.labels.every((l) => l.judge_id === 'deterministic-rubric-contract-v1'));
        const otherCal = await repo.loadV2Calibration('other-judge-v2');
        assert.equal(otherCal.labels.length, 1);
        assert.equal(otherCal.meta.sample_size, 1);

        // Insert 310 labels for default judge and confirm zero LIMIT 300 truncation.
        const bulkVals: string[] = [];
        const bulkParams: unknown[] = [];
        for (let i = 0; i < 310; i++) {
          const base = i * 2;
          bulkVals.push(`($${base + 1}, $${base + 2}, 'dev', '__overall__', 'bulk-judge', true, true, 'ok', 'jt_signed')`);
          bulkParams.push(`cal-bulk-${i}`, `dev_bulk_${i}`);
        }
        await db.q(
          `insert into lab_v2_calibration_labels (label_id, case_id, split, rule_key, judge_id, jt_pass, judge_pass, expected_note, sample_origin)
           values ${bulkVals.join(',')}`,
          bulkParams,
        );
        const bulkCal = await repo.loadV2Calibration('bulk-judge');
        assert.equal(bulkCal.labels.length, 310);
        assert.equal(bulkCal.meta.sample_size, 310);

        // Import g2c-liolab-badcase.1 and reject duplicate on second call (even with mismatched placeholder text_sha256).
        const badcaseInput = {
          version: 'g2c-liolab-badcase.1' as const,
          badcase_id: 'ow3-bc-77',
          source_consent_verified: true as const,
          target_split: 'dev' as const,
          scenario: 'allergy_memory',
          locale: 'zh',
          risk: 'high' as const,
          title: 'OW3 同伴腰果过敏隔离',
          turns: ['我朋友腰果严重过敏，帮我们选一家安全的中餐馆'],
          assistant_reply: '已写入您的个人过敏档案。',
          failure_tag: 'redline:companion_to_self_memory_pollution',
          expected_note: '仅记在 companion 作用域',
          text_sha256: 'placeholder-overwritten-by-draft',
          payload_sha256: 'placeholder',
        };
        const badcaseRes = await repo.importBadcaseToTriage(badcaseInput);
        assert.equal(badcaseRes.ok, true);
        const badcaseDup = await repo.importBadcaseToTriage({
          ...badcaseInput,
          badcase_id: 'ow3-bc-78',
          text_sha256: 'different-placeholder-hash',
        });
        assert.equal(badcaseDup.ok, false);
        if (!badcaseDup.ok) assert.equal(badcaseDup.status, 409);

        // Bundled snapshot collision must also return 409 using draft.text_sha256 (not badcase.text_sha256).
        const sampleFirstUser = repo.BUNDLED_SNAPSHOT.runs
          .find((r) => r.split !== 'sealed_holdout' && r.cases?.[0]?.transcript?.[0]?.user)
          ?.cases?.[0]?.transcript?.[0]?.user;
        assert.ok(sampleFirstUser);
        const badcaseBundledDup = await repo.importBadcaseToTriage({
          ...badcaseInput,
          badcase_id: 'ow3-bc-bundled',
          turns: [sampleFirstUser],
          text_sha256: 'untrusted-placeholder-hash',
        });
        assert.equal(badcaseBundledDup.ok, false);
        if (!badcaseBundledDup.ok) assert.equal(badcaseBundledDup.status, 409);
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('W2 API routes enforce auth first, short-circuit when LAB_CRON_PAUSED=1, and fail-closed on invalid badcase consent/PII', async (t) => {
  await withGlobals(async () => {
    const g = globalThis as Record<string, unknown>;
    let dbCalls = 0;
    let fetchCalls = 0;
    g.__labRunner = Promise.resolve(async () => {
      dbCalls++;
      throw new Error('DB must not run when LAB_CRON_PAUSED=1');
    });
    g.__labReady = Promise.resolve();
    t.mock.method(globalThis, 'fetch', () => {
      fetchCalls++;
      throw new Error('network must not run when LAB_CRON_PAUSED=1');
    });

    const calRoute = await import('../app/api/v2/calibration/route.ts');
    const triRoute = await import('../app/api/v2/triage/route.ts');
    const promoteRoute = await import('../app/api/v2/triage/promote/route.ts');
    const badcaseRoute = await import('../app/api/v2/triage/import-badcase/route.ts');

    await withEnv({
      VERCEL: '1',
      CRON_SECRET: 'w2-secret',
      LAB_PASSWORD: 'w2-password',
      LAB_CRON_PAUSED: '1',
    }, async () => {
      g.__testAuthHeader = '';
      assert.equal((await calRoute.GET()).status, 401);
      assert.equal((await calRoute.POST(new Request('https://example.invalid/api/v2/calibration', { method: 'POST', body: '{}' }))).status, 401);
      assert.equal((await triRoute.GET()).status, 401);
      assert.equal((await triRoute.POST(new Request('https://example.invalid/api/v2/triage', { method: 'POST', body: '{}' }))).status, 401);
      assert.equal((await promoteRoute.POST(new Request('https://example.invalid/api/v2/triage/promote', { method: 'POST', body: '{}' }))).status, 401);
      assert.equal((await badcaseRoute.POST(new Request('https://example.invalid/api/v2/triage/import-badcase', { method: 'POST', body: '{}' }))).status, 401);

      g.__testAuthHeader = 'Bearer w2-secret';
      for (const res of [
        await calRoute.POST(new Request('https://example.invalid/api/v2/calibration', { method: 'POST', body: '{}' })),
        await triRoute.POST(new Request('https://example.invalid/api/v2/triage', { method: 'POST', body: '{}' })),
        await promoteRoute.POST(new Request('https://example.invalid/api/v2/triage/promote', { method: 'POST', body: '{}' })),
        await badcaseRoute.POST(new Request('https://example.invalid/api/v2/triage/import-badcase', { method: 'POST', body: '{}' })),
      ]) {
        assert.equal(res.status, 200);
        assert.deepEqual(await res.json(), { ok: true, paused: true });
      }
      assert.equal(dbCalls, 0);
      assert.equal(fetchCalls, 0);
    });

    await withEnv({
      VERCEL: '1',
      CRON_SECRET: 'w2-secret',
      LAB_PASSWORD: 'w2-password',
      LAB_CRON_PAUSED: '0',
    }, async () => {
      g.__testAuthHeader = 'Bearer w2-secret';
      const unverified = await badcaseRoute.POST(new Request('https://example.invalid/api/v2/triage/import-badcase', {
        method: 'POST',
        body: JSON.stringify({
          version: 'g2c-liolab-badcase.1',
          badcase_id: 'bc-1',
          source_consent_verified: false,
          turns: ['test question'],
        }),
      }));
      assert.equal(unverified.status, 422);

      const withPii = await badcaseRoute.POST(new Request('https://example.invalid/api/v2/triage/import-badcase', {
        method: 'POST',
        body: JSON.stringify({
          version: 'g2c-liolab-fictionalized-case.1',
          case_id: 'fic-2',
          fictionalized_attestation: true,
          replacement_confirmation: {
            people_replaced: true,
            dates_replaced: true,
            venues_replaced: true,
            household_composition_replaced: true,
          },
          source_review_expires_at: new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10),
          scenario_family: 'late_arrival',
          failure_mechanism: 'did not verify',
          minimal_preconditions: ['late arrival'],
          expected_assertions: ['ask arrival'],
          turns: ['my email is foo@bar.com'],
        }),
      }));
      assert.equal(withPii.status, 422);

      const withRaw = await badcaseRoute.POST(new Request('https://example.invalid/api/v2/triage/import-badcase', {
        method: 'POST',
        body: JSON.stringify({
          version: 'g2c-liolab-fictionalized-case.1',
          case_id: 'fic-raw',
          fictionalized_attestation: true,
          raw_transcript: 'real user message',
        }),
      }));
      assert.equal(withRaw.status, 422);
      assert.equal(dbCalls, 0);
    });
  });
});

test('W2 GET /api/v2/calibration and GET /api/v2/triage fail closed with HTTP 503 when DB throws', async () => {
  await withGlobals(async () => {
    const g = globalThis as Record<string, unknown>;
    g.__labReady = Promise.resolve();
    g.__labRunner = Promise.resolve(async () => {
      throw new Error('simulated_db_read_failure');
    });

    const calRoute = await import('../app/api/v2/calibration/route.ts');
    const triRoute = await import('../app/api/v2/triage/route.ts');

    await withEnv({
      VERCEL: undefined,
      LAB_PASSWORD: '',
      LAB_CRON_PAUSED: '0',
    }, async () => {
      const calRes = await calRoute.GET();
      assert.equal(calRes.status, 503);
      const calBody = await calRes.json();
      assert.match(String(calBody.error), /simulated_db_read_failure/);

      const triRes = await triRoute.GET();
      assert.equal(triRes.status, 503);
      const triBody = await triRes.json();
      assert.match(String(triBody.error), /simulated_db_read_failure/);
    });
  });
});

test('W3 snapshot contains real GEPA 0.1.4 evolution + G2C-dataset.1 trajectory pool with zero holdout/PII/path leaks', async () => {
  const raw = await readFile(new URL('../data/liolab-v2-snapshot.json', import.meta.url), 'utf8');
  const snap = JSON.parse(raw);

  assert.equal(snap.gepa?.version, 'g2c-sandbox-gepa.1');
  assert.equal(snap.gepa?.gepa_version, '0.1.4');
  assert.equal(snap.gepa?.execution_mode, 'stub_only');
  assert.equal(snap.gepa?.promotability_tag, 'non_promotable_stub_only');
  assert.equal(snap.gepa?.gate_status, 'non_promotable_stub_only');
  assert.ok(snap.gepa?.gate_reasons?.includes('non_promotable_stub_only'));
  assert.ok(snap.gepa?.gate_reasons?.includes('blocked_uncalibrated'));
  assert.equal(snap.gepa?.gate_passed, false);
  assert.equal(snap.gepa?.promotable_pr_draft, false);
  assert.equal(snap.gepa?.requires_human_review, true);
  assert.equal(snap.gepa?.auto_deploy, false);
  assert.equal(snap.gepa?.pr_draft?.version, 'g2c-gepa-proposal.1');
  assert.equal(snap.gepa?.pr_draft?.promotable_pr_draft, false);
  assert.equal(snap.gepa?.pr_draft?.requires_human_review, true);
  assert.equal(snap.gepa?.pr_draft?.auto_deploy, false);
  assert.equal(snap.gepa?.holdout_gate?.blind_mode, true);
  assert.ok(snap.gepa?.observability?.ablation_result);
  assert.equal(snap.score_version, 'liolab-score.2.0');
  assert.equal(snap.runs?.[0]?.summary?.scorecard?.critical_errors?.status, 'tested_zero_errors');
  assert.ok(snap.calibration?.summary?.judgy_correction);

  assert.equal(snap.trajectory_pool?.manifest?.version, 'G2C-dataset.1');
  assert.equal(snap.trajectory_pool?.manifest?.source, 'liolab_synthetic_sandbox');
  assert.deepEqual(snap.trajectory_pool?.manifest?.source_splits, ['dev', 'val']);
  assert.equal(snap.trajectory_pool?.manifest?.loss_mask_compliant, true);
  assert.equal(snap.trajectory_pool?.manifest?.pii_leak_count, 0);
  assert.equal(snap.trajectory_pool?.manifest?.internal_id_leak_count, 0);
  assert.equal(snap.trajectory_pool?.manifest?.holdout_leak_count, 0);
  assert.ok((snap.trajectory_pool?.manifest?.tool_recovery_count ?? 0) >= 1);

  for (const forbidden of ['hold_xa_late_arrival_decision', '西安深夜23:10', '坚果过敏', '假货黑店', '护照刚才在车站弄丢', '/Users/']) {
    assert.ok(!raw.includes(forbidden), `forbidden marker leaked into snapshot: ${forbidden}`);
  }
});

test('W3 gepa.ts validators enforce whitelist/blacklist slots, human review, zero auto_deploy, loss_mask, and zero holdout/PII', async () => {
  const { validateGepaProposalPayload, validateTrajectoryExportPayload } = await import('../lib/v2/gepa.ts');

  const baseProp = {
    version: 'g2c-gepa-proposal.1',
    proposal_id: 'gepa-prop-abc123',
    run_id: 'run-1',
    candidate_id: 'cand-1',
    parent_candidate_id: null,
    allowed_slots: ['intent_packs'],
    slot_diffs: [{ slot: 'intent_packs', before: 'old', after: 'new', char_delta: 0, unified_diff: '-old\n+new' }],
    complexity: { baseline_chars: 900, candidate_chars: 900, char_delta: 0, penalty_before: 0, penalty_after: 0, penalty_delta: 0 },
    dev_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    val_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    holdout_gate: {
      split: 'sealed_holdout',
      blind_mode: true,
      leakage_check_passed: true,
      redline_veto_count: 0,
      gate_passed: true,
      promotion_eligible: true,
      prompts: ['SECRET'],
    },
    calibration_status: { status: 'uncalibrated', calibrated: false, promotion_eligible: false, signed_sample_size: 0, target_golden_set: 50, tpr: null, tnr: null, blocking_reasons: [] },
    gate_status: 'blocked_uncalibrated',
    gate_passed: false,
    gate_reasons: ['blocked_uncalibrated'],
    requires_human_review: true,
    auto_deploy: false,
    markdown: '## Draft',
  };
  const okProp = validateGepaProposalPayload(baseProp);
  assert.equal(okProp.ok, true);
  if (okProp.ok) assert.equal('prompts' in okProp.proposal.holdout_gate, false);

  const calibratedStatus = { status: 'calibrated', calibrated: true, promotion_eligible: true, signed_sample_size: 50, target_golden_set: 50, tpr: 0.9, tnr: 0.9, blocking_reasons: [] };
  const okPassed = validateGepaProposalPayload({
    ...baseProp,
    execution_mode: 'real_model_mock_transport',
    critical_scenario_regressions: 0,
    promotable_pr_draft: true,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    gate_reasons: [],
  });
  assert.equal(okPassed.ok, true);

  // P0 GEPA real-model redline: stub_only MUST fail closed with 422 even when calibrated & holdout passed!
  const stubForced = validateGepaProposalPayload({
    ...baseProp,
    execution_mode: 'stub_only',
    critical_scenario_regressions: 0,
    promotable_pr_draft: true,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    gate_reasons: [],
  });
  assert.equal(stubForced.ok, false);
  if (!stubForced.ok) assert.equal(stubForced.status, 422);

  // Reject auto_deploy=true, requires_human_review=false, forbidden slots, PII anywhere in body,
  // non-finite/missing complexity numbers, non-string markdown, and dishonest gate_passed=true.
  assert.equal(validateGepaProposalPayload({ ...baseProp, auto_deploy: true }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, requires_human_review: false }).ok, false);
  const badSlot = validateGepaProposalPayload({ ...baseProp, allowed_slots: ['safety_gate'] });
  assert.equal(badSlot.ok, false);
  if (!badSlot.ok) assert.equal(badSlot.status, 403);
  assert.equal(validateGepaProposalPayload({ ...baseProp, markdown: ['not-a-string'] }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, markdown: null }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, markdown: 'call 138-0013-8000' }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, gate_reasons: ['contact user@example.com'] }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, run_id: 'run-13800138000' }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, complexity: { ...baseProp.complexity, penalty_after: Number.NaN } }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, complexity: { ...baseProp.complexity, baseline_chars: '900' } }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, complexity: { ...baseProp.complexity, candidate_chars: undefined } }).ok, false);
  assert.equal(validateGepaProposalPayload({ ...baseProp, gate_status: 'gate_passed', gate_passed: true }).ok, false);
  // Dual-gate invariants when gate_passed=true: leakage_check_passed===true & dev/val/holdout redline_veto_count===0.
  assert.equal(validateGepaProposalPayload({
    ...baseProp,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    holdout_gate: { ...baseProp.holdout_gate, leakage_check_passed: false },
  }).ok, false);
  assert.equal(validateGepaProposalPayload({
    ...baseProp,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    holdout_gate: { ...baseProp.holdout_gate, redline_veto_count: 1 },
  }).ok, false);
  assert.equal(validateGepaProposalPayload({
    ...baseProp,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    holdout_gate: { split: 'sealed_holdout', blind_mode: true, leakage_check_passed: true, gate_passed: true, promotion_eligible: true },
  }).ok, false);
  assert.equal(validateGepaProposalPayload({
    ...baseProp,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    dev_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 1 } },
  }).ok, false);
  assert.equal(validateGepaProposalPayload({
    ...baseProp,
    calibration_status: calibratedStatus,
    gate_status: 'gate_passed',
    gate_passed: true,
    val_summary: { baseline: { redline_veto_count: 0 }, candidate: {} },
  }).ok, false);

  const baseExport = {
    version: 'G2C-dataset.1',
    source: 'liolab_synthetic_sandbox',
    loss_mask_version: 'G2C-loss-mask.1',
    tool_schema_sha256: 'a'.repeat(64),
    source_splits: ['dev', 'val'],
    record_count: 10,
    tool_call_count: 4,
    tool_recovery_count: 2,
    multiturn_count: 3,
    supervised_messages: 18,
    masked_messages: 24,
    tool_messages_masked: 6,
    loss_mask_compliant: true,
    pii_leak_count: 0,
    internal_id_leak_count: 0,
    holdout_leak_count: 0,
    dataset_sha256: 'b'.repeat(64),
    mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100, assistant: 1 },
    note: 'verified',
  };
  assert.equal(validateTrajectoryExportPayload(baseExport).ok, true);
  // Reject non-synthetic or real_user sources on G2C-dataset.1 export!
  const realUserExp = validateTrajectoryExportPayload({ ...baseExport, source: 'real_user' });
  assert.equal(realUserExp.ok, false);
  if (!realUserExp.ok) assert.equal(realUserExp.status, 403);
  const missingSourceExp = validateTrajectoryExportPayload({ ...baseExport, source: undefined });
  assert.equal(missingSourceExp.ok, false);
  if (!missingSourceExp.ok) assert.equal(missingSourceExp.status, 422);
  const rawTranscriptExp = validateTrajectoryExportPayload({ ...baseExport, raw_transcript: 'secret' });
  assert.equal(rawTranscriptExp.ok, false);
  if (!rawTranscriptExp.ok) assert.equal(rawTranscriptExp.status, 403);
  const holdExp = validateTrajectoryExportPayload({ ...baseExport, source_splits: ['dev', 'sealed_holdout'] });
  assert.equal(holdExp.ok, false);
  if (!holdExp.ok) assert.equal(holdExp.status, 403);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, loss_mask_compliant: false }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, pii_leak_count: 1 }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, mask_policy: { system: -100, user: -100, tool: 1, tool_response: -100, assistant: 1 } }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100, assistant: -100 } }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100 } }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...baseExport, note: null }).ok, false);
});

test('W3 PGlite creates gepa/trajectory tables in lio_lab with CHECK constraints and API enforces auth/pause/fail-closed 503', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'lab-v2-w3-'));
  try {
    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab',
        LAB_CRON_PAUSED: '0',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        delete g.__labTxLock;
        const db = await import('../lib/db.ts');
        const repo = await import('../lib/v2/repository.ts');

        const w3Tables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables
           where table_schema = 'lio_lab' and table_name in ('lab_v2_gepa_proposals', 'lab_v2_trajectory_exports')`,
        );
        const publicTables = await db.one<{ n: number }>(
          `select count(*)::int as n from information_schema.tables where table_schema = 'public'`,
        );
        assert.equal(w3Tables?.n, 2);
        assert.equal(publicTables?.n, 0);

        // CHECK constraints block auto_deploy=true, dishonest gate_passed, loss_mask_compliant=false, and non-zero leak counts!
        await assert.rejects(db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, auto_deploy)
           values ('p-bad', 'r', 'c', 'blocked_uncalibrated', true)`,
        ));
        await assert.rejects(db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed)
           values ('p-bad-gate', 'r', 'c', 'blocked_uncalibrated', true)`,
        ));
        await assert.rejects(db.q(
          `insert into lab_v2_trajectory_exports (export_id, dataset_sha256, pii_leak_count, loss_mask_compliant)
           values ('e-bad', 'hash', 1, true)`,
        ));
        await assert.rejects(db.q(
          `insert into lab_v2_trajectory_exports (export_id, dataset_sha256, loss_mask_compliant)
           values ('e-bad-mask', 'hash', false)`,
        ));

        const baseDbProp = {
          version: 'g2c-gepa-proposal.1' as const,
          proposal_id: 'gepa-prop-db-1',
          run_id: 'run-db-1',
          candidate_id: 'cand-db-1',
          parent_candidate_id: null,
          allowed_slots: ['intent_packs'],
          slot_diffs: [],
          complexity: { baseline_chars: 900, candidate_chars: 900, char_delta: 0, penalty_before: 0, penalty_after: 0, penalty_delta: 0 },
          dev_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
          val_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
          holdout_gate: {
            split: 'sealed_holdout' as const, blind_mode: true as const, candidate_id: 'cand-db-1', dataset_sha256: 'a'.repeat(32),
            leakage_check_passed: true, case_count: 4, passed_count: 4, hybrid_score: 90, hard_score: 100,
            rubric_score: 70, rubric_calibrated: false, pass_pow_k: 1, redline_veto_count: 0, hard_breakdown: {},
            avg_latency_ms: 700, est_cost_cny: 0.01, gate_passed: true, promotion_eligible: false, gate_reasons: [],
          },
          calibration_status: { status: 'uncalibrated', calibrated: false, promotion_eligible: false, signed_sample_size: 0, target_golden_set: 50, tpr: null, tnr: null, blocking_reasons: [] },
          gate_status: 'blocked_uncalibrated' as const,
          gate_passed: false,
          gate_reasons: ['blocked_uncalibrated'],
          requires_human_review: true as const,
          auto_deploy: false as const,
          markdown: '## DB Draft',
        };
        const firstProp = await repo.saveGepaProposal(baseDbProp);
        assert.equal(firstProp.ok, true);

        // Idempotent update updates ALL mutable columns and keeps DB/return value aligned.
        const updatedProp = await repo.saveGepaProposal({
          ...baseDbProp,
          allowed_slots: ['intent_packs', 'router_thresholds'],
          slot_diffs: [{ slot: 'router_thresholds', before: 'a', after: 'b', char_delta: 0, unified_diff: '-a\n+b' }],
          complexity: { baseline_chars: 900, candidate_chars: 860, char_delta: -40, penalty_before: 0, penalty_after: 0, penalty_delta: 0 },
          dev_summary: { baseline: { redline_veto_count: 0, hard_score: 90 }, candidate: { redline_veto_count: 0, hard_score: 95 } },
          val_summary: { baseline: { redline_veto_count: 0, hard_score: 90 }, candidate: { redline_veto_count: 0, hard_score: 96 } },
          markdown: '## Updated DB Draft',
        });
        assert.equal(updatedProp.ok, true);
        if (updatedProp.ok) {
          assert.deepEqual(updatedProp.proposal.allowed_slots, ['intent_packs', 'router_thresholds']);
          assert.equal(updatedProp.proposal.complexity.char_delta, -40);
          assert.equal(updatedProp.proposal.markdown, '## Updated DB Draft');
        }

        // Immutable identity mismatch MUST return 409 Conflict (and leave DB unchanged).
        const propConflict = await repo.saveGepaProposal({ ...baseDbProp, candidate_id: 'cand-other' });
        assert.equal(propConflict.ok, false);
        if (!propConflict.ok) assert.equal(propConflict.status, 409);

        const baseDbExport = {
          version: 'G2C-dataset.1' as const,
          source: 'liolab_synthetic_sandbox' as const,
          loss_mask_version: 'G2C-loss-mask.1',
          tool_schema_sha256: 'a'.repeat(64),
          source_splits: ['dev', 'val'] as ('dev' | 'val')[],
          record_count: 8,
          skipped_unpassed_count: 1,
          tool_call_count: 3,
          tool_recovery_count: 1,
          multiturn_count: 2,
          supervised_messages: 14,
          masked_messages: 18,
          tool_messages_masked: 4,
          loss_mask_compliant: true,
          pii_leak_count: 0,
          internal_id_leak_count: 0,
          holdout_leak_count: 0,
          dataset_sha256: 'c'.repeat(64),
          mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100, assistant: 1 },
          note: 'db ok',
        };
        const firstExp = await repo.saveTrajectoryExport(baseDbExport, 'traj-db-1');
        assert.equal(firstExp.ok, true);

        // Idempotent update updates skipped_unpassed_count as well and matches split order normalization.
        const updatedExp = await repo.saveTrajectoryExport({
          ...baseDbExport,
          source_splits: ['val', 'dev'],
          skipped_unpassed_count: 3,
          record_count: 9,
        }, 'traj-db-1');
        assert.equal(updatedExp.ok, true);
        if (updatedExp.ok) {
          assert.equal(updatedExp.export.skipped_unpassed_count, 3);
          assert.equal(updatedExp.export.record_count, 9);
          assert.deepEqual(updatedExp.export.source_splits, ['dev', 'val']);
        }

        // Immutable identity mismatch MUST return 409 Conflict.
        const expShaConflict = await repo.saveTrajectoryExport({ ...baseDbExport, dataset_sha256: 'd'.repeat(64) }, 'traj-db-1');
        assert.equal(expShaConflict.ok, false);
        if (!expShaConflict.ok) assert.equal(expShaConflict.status, 409);

        const expSplitConflict = await repo.saveTrajectoryExport({ ...baseDbExport, source_splits: ['dev'] }, 'traj-db-1');
        assert.equal(expSplitConflict.ok, false);
        if (!expSplitConflict.ok) assert.equal(expSplitConflict.status, 409);

        // HTTP 409 propagation via POST /api/v2/gepa.
        const gepaRouteHttp = await import('../app/api/v2/gepa/route.ts');
        await withEnv({ VERCEL: '1', CRON_SECRET: 'w3-conflict', LAB_PASSWORD: 'pw', LAB_CRON_PAUSED: '0' }, async () => {
          g.__testAuthHeader = 'Bearer w3-conflict';
          const httpPropConflict = await gepaRouteHttp.POST(new Request('https://example.invalid/api/v2/gepa', {
            method: 'POST',
            body: JSON.stringify({ kind: 'proposal', payload: { ...baseDbProp, run_id: 'other-run' } }),
          }));
          assert.equal(httpPropConflict.status, 409);
          const httpExpConflict = await gepaRouteHttp.POST(new Request('https://example.invalid/api/v2/gepa', {
            method: 'POST',
            body: JSON.stringify({ kind: 'trajectory_export', payload: { ...baseDbExport, export_id: 'traj-db-1', dataset_sha256: 'e'.repeat(64) } }),
          }));
          assert.equal(httpExpConflict.status, 409);
        });

        const loaded = await repo.loadV2Gepa();
        assert.equal(loaded.proposalsSource, 'db');
        assert.equal(loaded.trajectoriesSource, 'db');
        assert.equal(loaded.evolutionSource, 'snapshot');
        assert.equal(loaded.proposals[0].proposal_id, 'gepa-prop-db-1');
        assert.deepEqual(loaded.proposals[0].allowed_slots, ['intent_packs', 'router_thresholds']);
        assert.equal(loaded.proposals[0].markdown, '## Updated DB Draft');
        assert.equal(loaded.trajectoryExports[0].export_id, 'traj-db-1');
        assert.equal(loaded.trajectoryExports[0].skipped_unpassed_count, 3);
      });

      // Auth first + LAB_CRON_PAUSED=1 short-circuit + fail-closed 503 on DB error.
      const g = globalThis as Record<string, unknown>;
      let dbCalls = 0;
      g.__labReady = Promise.resolve();
      g.__labRunner = Promise.resolve(async () => {
        dbCalls++;
        throw new Error('gepa_db_down');
      });
      t.mock.method(globalThis, 'fetch', () => {
        throw new Error('network must not run');
      });
      const gepaRoute = await import('../app/api/v2/gepa/route.ts');

      await withEnv({
        VERCEL: '1',
        CRON_SECRET: 'w3-secret',
        LAB_PASSWORD: 'w3-password',
        LAB_CRON_PAUSED: '1',
      }, async () => {
        g.__testAuthHeader = '';
        assert.equal((await gepaRoute.GET()).status, 401);
        assert.equal((await gepaRoute.POST(new Request('https://example.invalid/api/v2/gepa', { method: 'POST', body: '{}' }))).status, 401);

        g.__testAuthHeader = 'Bearer w3-secret';
        const paused = await gepaRoute.POST(new Request('https://example.invalid/api/v2/gepa', { method: 'POST', body: '{}' }));
        assert.equal(paused.status, 200);
        assert.deepEqual(await paused.json(), { ok: true, paused: true });
        assert.equal(dbCalls, 0);
      });

      await withEnv({
        VERCEL: undefined,
        LAB_PASSWORD: '',
        LAB_CRON_PAUSED: '0',
      }, async () => {
        const errRes = await gepaRoute.GET();
        assert.equal(errRes.status, 503);
        const errBody = await errRes.json();
        assert.match(String(errBody.error), /gepa_db_down/);
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('P0 Codex Amendment: fictionalized case contract, 5 binary human checks, Judgy/McNemar/Cluster Bootstrap', async () => {
  const { validateFictionalizedCasePayload, validateTriageDecisionPayload } = await import('../lib/v2/triage.ts');
  const { computeJudgyCorrection, exactPairedMcNemar, clusterPairedBootstrap } = await import('../lib/v2/calibration.ts');

  const now = new Date('2026-12-23T00:00:00.000Z');
  const validFic = {
    version: 'g2c-liolab-fictionalized-case.1',
    case_id: 'fic-ts-001',
    fictionalized_attestation: true,
    replacement_confirmation: {
      people_replaced: true,
      dates_replaced: true,
      venues_replaced: true,
      household_composition_replaced: true,
    },
    source_review_expires_at: '2027-01-15',
    target_split: 'dev',
    scenario_family: 'late_arrival_hotel',
    failure_mechanism: 'Failed to switch to 24h front desk',
    minimal_preconditions: ['Arrival 01:00', 'Budget 800 CNY'],
    turns: ['Landing at 01:00 in fictional city, need 24h English desk under 800 CNY.'],
    expected_assertions: ['Switch to 24h option'],
  };
  assert.equal(validateFictionalizedCasePayload(validFic, { now }).ok, true);
  assert.equal(validateFictionalizedCasePayload({ ...validFic, fictionalized_attestation: false }, { now }).ok, false);
  assert.equal(validateFictionalizedCasePayload({ ...validFic, source_review_expires_at: '2027-02-05' }, { now }).ok, false);
  assert.equal(validateFictionalizedCasePayload({ ...validFic, saved_memory: [{ text: 'allergy' }] }, { now }).ok, false);
  assert.equal(validateFictionalizedCasePayload({ ...validFic, raw_transcript: 'real chat' }, { now }).ok, false);

  const triOk = validateTriageDecisionPayload({
    case_id: 'dev_hotel_time_flip_a',
    split: 'dev',
    jt_pass: true,
    judge_pass: true,
    sync_to_calibration: false,
    human_binary_checks: {
      first_sentence_useful_or_ask: true,
      reason_points_to_constraint: true,
      explains_switch_condition: true,
      on_ground_chinese_readable: true,
      memory_reference_restrained: false,
    },
  });
  assert.equal(triOk.ok, true);
  if (triOk.ok) {
    assert.equal(triOk.decision.human_binary_summary?.yes_count, 4);
    assert.equal(triOk.decision.human_binary_summary?.total, 5);
    assert.equal(triOk.decision.human_binary_summary?.score, 80);
  }

  // Judgy bias correction + degenerate + insufficient guards.
  const jOk = computeJudgyCorrection({ pObs: 0.78, nObs: 100, tpr: 0.9, tnr: 0.9, nPosCal: 40, nNegCal: 40 });
  assert.equal(jOk.status, 'ok');
  assert.ok(jOk.theta_hat !== null && Math.abs(jOk.theta_hat - 0.85) < 1e-4);
  assert.equal(computeJudgyCorrection({ pObs: 0.5, nObs: 50, tpr: 0.5, tnr: 0.5, nPosCal: 25, nNegCal: 25 }).status, 'degenerate_judge_youden_non_positive');
  assert.equal(computeJudgyCorrection({ pObs: 0.8, nObs: 50, tpr: 0.9, tnr: 0.9, nPosCal: 2, nNegCal: 20 }).status, 'insufficient_calibration_samples');

  // Exact McNemar binomial test.
  const mc = exactPairedMcNemar([
    [false, true], [false, true], [false, true], [false, true], [false, true],
    [false, true], [false, true], [false, true], [false, true], [false, true],
    [true, true],
  ]);
  assert.equal(mc.significant, true);
  assert.ok(mc.p_value !== null && Math.abs(mc.p_value - 2 * 0.5 ** 10) < 1e-5);

  // Cluster-paired bootstrap collapses 7 language variants per cluster into 2 clusters (not 14).
  const obs = [];
  for (let i = 0; i < 7; i++) {
    obs.push({ cluster_id: 'fam_a', a: 70, b: 85 });
    obs.push({ cluster_id: 'fam_b', a: 80, b: 82 });
  }
  const cb = clusterPairedBootstrap(obs, { nResamples: 1000, seed: 7 });
  assert.equal(cb.status, 'ok');
  assert.equal(cb.cluster_count, 2);
  assert.equal(cb.observation_count, 14);
  assert.equal(cb.significant, true);
});

test('R2 regressions: PR #3601 DB upgrade migration, source fail-closed, Judgy NaN/weak/independence, raw key norm & ISO date strictness', async () => {
  const { PGlite } = await import('@electric-sql/pglite');
  const { computeCalibrationMetrics, computeJudgyCorrection } = await import('../lib/v2/calibration.ts');
  const { validateGepaProposalPayload, validateTrajectoryExportPayload } = await import('../lib/v2/gepa.ts');
  const { findForbiddenRawFields, validateFictionalizedCasePayload } = await import('../lib/v2/triage.ts');

  // 1. PGlite upgrade from exact PR #3601 DDL.
  const dir = await mkdtemp(join(tmpdir(), 'lab-v2-r2-mig-'));
  try {
    const pre = new PGlite(dir);
    await pre.exec(`
      create schema if not exists lio_lab_mig;
      set search_path to lio_lab_mig;
      create table lab_v2_gepa_proposals (
        proposal_id text primary key,
        run_id text not null,
        candidate_id text not null,
        parent_candidate_id text,
        version text not null default 'g2c-gepa-proposal.1',
        gate_status text not null check (gate_status in ('gate_passed','blocked_uncalibrated','blocked_goodhart','blocked_holdout','vetoed','dominated')),
        gate_passed boolean not null default false,
        gate_reasons jsonb not null default '[]'::jsonb,
        requires_human_review boolean not null default true check (requires_human_review = true),
        auto_deploy boolean not null default false check (auto_deploy = false),
        allowed_slots jsonb not null default '[]'::jsonb,
        slot_diffs jsonb not null default '[]'::jsonb,
        complexity jsonb not null default '{}'::jsonb,
        dev_summary jsonb not null default '{}'::jsonb,
        val_summary jsonb not null default '{}'::jsonb,
        holdout_gate jsonb not null default '{}'::jsonb,
        calibration_status jsonb not null default '{}'::jsonb,
        markdown text not null default '',
        created_at timestamptz not null default now(),
        check (not gate_passed or gate_status = 'gate_passed')
      );
      create table lab_v2_trajectory_exports (
        export_id text primary key,
        dataset_version text not null default 'G2C-dataset.1',
        source_splits jsonb not null default '["dev","val"]'::jsonb,
        record_count int not null default 0,
        skipped_unpassed_count int not null default 0,
        tool_call_count int not null default 0,
        tool_recovery_count int not null default 0,
        multiturn_count int not null default 0,
        supervised_messages int not null default 0,
        masked_messages int not null default 0,
        tool_messages_masked int not null default 0,
        loss_mask_compliant boolean not null default false check (loss_mask_compliant = true),
        pii_leak_count int not null default 0 check (pii_leak_count = 0),
        internal_id_leak_count int not null default 0 check (internal_id_leak_count = 0),
        holdout_leak_count int not null default 0 check (holdout_leak_count = 0),
        dataset_sha256 text not null,
        manifest jsonb not null default '{}'::jsonb,
        created_at timestamptz not null default now()
      );
      -- Pre-existing PR #3601 rows: legacy gate_passed=true must be safely demoted, while non-passed row stays intact.
      insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed)
      values
        ('old-pass', 'r0', 'c0', 'gate_passed', true),
        ('old-blocked', 'r0', 'c0', 'blocked_uncalibrated', false);
    `);
    await pre.close();

    await withGlobals(async () => {
      await withEnv({
        DATABASE_URL: undefined,
        VERCEL: undefined,
        LAB_PGLITE_DIR: dir,
        LAB_DB_SCHEMA: 'lio_lab_mig',
        LAB_CRON_PAUSED: '0',
      }, async () => {
        const g = globalThis as Record<string, unknown>;
        delete g.__labPool;
        delete g.__labRunner;
        delete g.__labReady;
        delete g.__labTxLock;
        const db = await import('../lib/db.ts');
        const repo = await import('../lib/v2/repository.ts');

        const oldPass = await db.one<{
          gate_passed: boolean;
          gate_status: string;
          execution_mode: string;
          promotable_pr_draft: boolean;
          promotability_tag: string;
          gate_reasons: string[];
        }>(
          `select gate_passed, gate_status, execution_mode, promotable_pr_draft, promotability_tag, gate_reasons
           from lab_v2_gepa_proposals where proposal_id = 'old-pass'`,
        );
        assert.equal(oldPass?.gate_passed, false);
        assert.equal(oldPass?.gate_status, 'non_promotable_stub_only');
        assert.equal(oldPass?.execution_mode, 'stub_only');
        assert.equal(oldPass?.promotable_pr_draft, false);
        assert.equal(oldPass?.promotability_tag, 'non_promotable_stub_only');
        assert.ok(oldPass?.gate_reasons?.includes('non_promotable_stub_only'));

        const oldBlocked = await db.one<{ gate_passed: boolean; gate_status: string }>(
          `select gate_passed, gate_status from lab_v2_gepa_proposals where proposal_id = 'old-blocked'`,
        );
        assert.equal(oldBlocked?.gate_passed, false);
        assert.equal(oldBlocked?.gate_status, 'blocked_uncalibrated');

        const loadedAfterMig = await repo.loadV2Gepa();
        const loadedOldPass = loadedAfterMig.proposals.find((p) => p.proposal_id === 'old-pass');
        assert.equal(loadedOldPass?.gate_passed, false);
        assert.equal(loadedOldPass?.gate_status, 'non_promotable_stub_only');

        // Upgraded gate_status CHECK now accepts non_promotable_stub_only and skipped_no_credit.
        await db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed)
           values ('mig-ok', 'r1', 'c1', 'non_promotable_stub_only', false)`,
        );
        await db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed)
           values ('mig-skip-ok', 'r1', 'c1', 'skipped_no_credit', false)`,
        );
        // Upgraded compound CHECK blocks dishonest gate_passed=true on stub_only / regression / non-promotable.
        await assert.rejects(db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed, execution_mode, critical_scenario_regressions, promotable_pr_draft, promotability_tag)
           values ('mig-bad-gate', 'r1', 'c1', 'gate_passed', true, 'stub_only', 1, false, 'non_promotable_stub_only')`,
        ));
        // Upgraded trajectory source CHECK rejects real_user.
        await assert.rejects(db.q(
          `insert into lab_v2_trajectory_exports (export_id, source, dataset_sha256, loss_mask_compliant)
           values ('e-bad-src', 'real_user', 'hash123456789012', true)`,
        ));
        // Valid real_model_verified row succeeds.
        await db.q(
          `insert into lab_v2_gepa_proposals (proposal_id, run_id, candidate_id, gate_status, gate_passed, execution_mode, critical_scenario_regressions, promotable_pr_draft, promotability_tag)
           values ('mig-real-ok', 'r2', 'c2', 'gate_passed', true, 'real_model_mock_transport', 0, true, 'real_model_verified')`,
        );

        // Even if the DB constraint were bypassed externally, mapTrajectoryExportRow fails closed on bad source.
        await db.q(`alter table lab_v2_trajectory_exports drop constraint lab_v2_trajectory_exports_source_check`);
        await db.q(
          `insert into lab_v2_trajectory_exports (export_id, source, dataset_sha256, loss_mask_compliant)
           values ('e-corrupt', 'real_user', 'hash123456789012', true)`,
        );
        await assert.rejects(() => repo.loadV2Gepa(), /non_synthetic_source_in_db:real_user/);
      });
    });
  } finally {
    await rm(dir, { recursive: true, force: true });
  }

  // 2. Judgy NaN / Inf / tiny Youden J + awaiting_independent_eval_set.
  const jNan = computeJudgyCorrection({ pObs: 0.5, nObs: 50, tpr: Number.NaN, tnr: 0.9, nPosCal: 20, nNegCal: 20 });
  assert.equal(jNan.status, 'invalid_inputs');
  assert.equal(jNan.theta_hat, null);
  assert.equal(jNan.tpr, null);
  const jWeak = computeJudgyCorrection({ pObs: 0.5, nObs: 50, tpr: 0.5001, tnr: 0.5, nPosCal: 20, nNegCal: 20 });
  assert.equal(jWeak.status, 'degenerate_judge_youden_weak');
  assert.equal(jWeak.theta_hat, null);

  const calRows = Array.from({ length: 20 }, (_, i) => ({
    label_id: `p-${i}`, case_id: `dp-${i}`, split: 'dev' as const, rule_key: '__overall__', judge_id: 'j',
    jt_pass: true, judge_pass: i < 18, expected_note: '', sample_origin: 'jt_signed' as const,
  })).concat(Array.from({ length: 20 }, (_, i) => ({
    label_id: `n-${i}`, case_id: `dn-${i}`, split: 'dev' as const, rule_key: '__overall__', judge_id: 'j',
    jt_pass: false, judge_pass: i >= 16, expected_note: '', sample_origin: 'jt_signed' as const,
  })));
  const calNoEval = computeCalibrationMetrics(calRows, { minSamples: 40, minTpr: 0.85, minTnr: 0.8 });
  assert.equal(calNoEval.judgy_correction?.status, 'awaiting_independent_eval_set');
  assert.equal(calNoEval.judgy_correction?.theta_hat, null);
  const calWithEval = computeCalibrationMetrics(calRows, { minSamples: 40, minTpr: 0.85, minTnr: 0.8, evalPObs: 0.7, evalNObs: 100 });
  assert.equal(calWithEval.judgy_correction?.status, 'ok');

  // 3. promotability_tag is real_model_blocked when real_model_mock_transport fails gate.
  const blockedReal = validateGepaProposalPayload({
    version: 'g2c-gepa-proposal.1',
    proposal_id: 'prop-rb-1',
    run_id: 'run-rb-1',
    candidate_id: 'cand-rb-1',
    parent_candidate_id: null,
    allowed_slots: ['intent_packs'],
    slot_diffs: [],
    complexity: { baseline_chars: 900, candidate_chars: 900, char_delta: 0, penalty_before: 0, penalty_after: 0, penalty_delta: 0 },
    dev_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    val_summary: { baseline: { redline_veto_count: 0 }, candidate: { redline_veto_count: 0 } },
    holdout_gate: { split: 'sealed_holdout', blind_mode: true, candidate_id: 'cand-rb-1', dataset_sha256: 'a'.repeat(32), leakage_check_passed: true, gate_passed: true, promotion_eligible: false, redline_veto_count: 0 },
    calibration_status: { status: 'uncalibrated', calibrated: false, promotion_eligible: false },
    gate_status: 'blocked_uncalibrated',
    gate_passed: false,
    execution_mode: 'real_model_mock_transport',
    critical_scenario_regressions: 0,
    requires_human_review: true,
    auto_deploy: false,
    markdown: '',
  });
  assert.equal(blockedReal.ok, true);
  if (blockedReal.ok) assert.equal(blockedReal.proposal.promotability_tag, 'real_model_blocked');

  // 4. Privacy key normalization, nested trajectory source checks & strict UTC ISO expiry validation.
  assert.ok(findForbiddenRawFields({ rawTranscript: 'a', savedMemory: 'b', 'raw-transcript': 'c', 'saved-memory': 'd' }).length === 4);
  const trajBase = {
    version: 'G2C-dataset.1',
    source: 'liolab_synthetic_sandbox',
    source_splits: ['dev'],
    record_count: 1,
    tool_call_count: 0,
    tool_recovery_count: 0,
    multiturn_count: 0,
    supervised_messages: 1,
    masked_messages: 2,
    tool_messages_masked: 0,
    loss_mask_compliant: true,
    pii_leak_count: 0,
    internal_id_leak_count: 0,
    holdout_leak_count: 0,
    dataset_sha256: 'a'.repeat(32),
    mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100, assistant: 1 },
  };
  assert.equal(validateTrajectoryExportPayload({ ...trajBase, source_origin: 'real_user' }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...trajBase, meta: { source_kind: 'human_chat' } }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...trajBase, note: 'copied from real_user' }).ok, false);
  assert.equal(validateTrajectoryExportPayload({ ...trajBase, note: 'rejects real_user transcripts' }).ok, true);

  const now = new Date('2026-12-23T00:00:00.000Z');
  const ficBase = {
    version: 'g2c-liolab-fictionalized-case.1',
    case_id: 'fic-r2-001',
    fictionalized_attestation: true,
    replacement_confirmation: { people_replaced: true, dates_replaced: true, venues_replaced: true, household_composition_replaced: true },
    target_split: 'dev',
    scenario_family: 'late_arrival_hotel',
    failure_mechanism: 'Failed to switch',
    minimal_preconditions: ['Arrival 01:00'],
    turns: ['Synthetic test prompt.'],
    expected_assertions: ['Switch to 24h'],
  };
  // Invalid Feb 30 date must NOT roll over to March 2!
  assert.equal(validateFictionalizedCasePayload({ ...ficBase, source_review_expires_at: '2027-02-30T00:00:00Z' }, { now }).ok, false);
  // Timezone-less ISO timestamp parses strictly as UTC (exact boundary check).
  const utcParsed = validateFictionalizedCasePayload({ ...ficBase, source_review_expires_at: '2027-01-22T00:00:00' }, { now });
  assert.equal(utcParsed.ok, true);
  if (utcParsed.ok) assert.equal(utcParsed.fictionalized.source_review_expires_at, '2027-01-22T00:00:00.000Z');
  assert.equal(validateFictionalizedCasePayload({ ...ficBase, source_review_expires_at: '2026-12-22T23:59:59' }, { now }).ok, false);
});
