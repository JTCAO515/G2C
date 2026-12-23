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
