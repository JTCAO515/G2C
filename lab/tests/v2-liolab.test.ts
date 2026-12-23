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

test('validateImportRunPayload refuses sealed_holdout case details', async () => {
  const { validateImportRunPayload } = await import('../lib/v2/scoring.ts');
  const bad = validateImportRunPayload({
    run_id: 'r-hold',
    split: 'sealed_holdout',
    candidate_id: 'c1',
    dataset_sha256: 'a'.repeat(32),
    summary: { hybrid_score: 90 },
    cases: [{ case_id: 'secret' }],
  });
  assert.equal(bad.ok, false);

  const ok = validateImportRunPayload({
    run_id: 'r-hold',
    split: 'sealed_holdout',
    candidate_id: 'c1',
    dataset_sha256: 'a'.repeat(32),
    summary: { hybrid_score: 90 },
    cases: [],
  });
  assert.equal(ok.ok, true);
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
