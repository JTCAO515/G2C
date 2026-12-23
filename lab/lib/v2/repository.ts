// LioLab 2.0 repository: reads from LAB_DB_SCHEMA v2 tables when populated, with honest per-module
// fallback to the real Python-generated deterministic snapshot (`lab/data/liolab-v2-snapshot.json`).
import rawSnapshot from '../../data/liolab-v2-snapshot.json';
import { json, q, resolveDbSchema, withTransaction } from '../db';
import { computeParetoFrontier, sanitizeRunForStorage, stripHoldoutGate } from './scoring';
import type {
  V2CaseResult,
  V2DataSource,
  V2HoldoutGate,
  V2ModuleSource,
  V2ParetoCandidate,
  V2RunReport,
  V2Snapshot,
} from './types';

export const V2_DAILY_IMPORT_LIMIT = Math.max(1, Number(process.env.LAB_V2_DAILY_IMPORT_LIMIT || 20));
export const BUNDLED_SNAPSHOT = rawSnapshot as unknown as V2Snapshot;

async function readDbRuns(): Promise<V2RunReport[] | null> {
  if (process.env.LAB_CRON_PAUSED === '1') return null;
  try {
    const rows = await q<Record<string, any>>(
      `select * from lab_v2_runs where split in ('dev', 'val') order by created_at desc limit 40`,
    );
    if (!rows.length) return null;
    return rows.map((row) => ({
      run_id: row.run_id,
      sandbox_version: row.sandbox_version,
      harness_version: row.harness_version,
      split: row.split,
      candidate_id: row.candidate_id,
      candidate_label: row.candidate_label,
      prompt_chars: Number(row.prompt_chars ?? 0),
      as_of: row.as_of,
      dataset_sha256: row.dataset_sha256,
      isolation_verified: Boolean(row.isolation_verified),
      weights: { hard: 0.65, rubric: 0.35 },
      rubric_meta: row.rubric_meta ?? BUNDLED_SNAPSHOT.rubric_meta,
      summary: {
        ...(row.summary ?? {}),
        hybrid_score: Number(row.hybrid_score),
        hard_score: Number(row.hard_score),
        rubric_score: Number(row.rubric_score),
        rubric_calibrated: Boolean(row.rubric_calibrated),
        pass_pow_k: Number(row.pass_pow_k),
        redline_veto_count: Number(row.redline_veto_count ?? 0),
        safety_zero_breach: Number(row.redline_veto_count ?? 0) === 0 ? 1 : 0,
        avg_latency_ms: Number(row.avg_latency_ms ?? 0),
        est_cost_cny: Number(row.est_cost_cny ?? 0),
        hard_breakdown: row.hard_breakdown ?? {},
      },
      cases: [],
      created_at: row.created_at ? String(row.created_at) : undefined,
    }));
  } catch {
    return null;
  }
}

async function readDbPareto(): Promise<V2ParetoCandidate[] | null> {
  if (process.env.LAB_CRON_PAUSED === '1') return null;
  try {
    const pRows = await q<Record<string, any>>(
      `select * from lab_v2_pareto_candidates order by created_at desc, hard_accuracy desc limit 20`,
    );
    if (!pRows.length) return null;
    return computeParetoFrontier(
      pRows.map((p) => ({
        candidate_id: p.candidate_id,
        label: p.label,
        description: p.description ?? undefined,
        prompt_chars: Number(p.prompt_chars ?? 0),
        complexity_penalty: Number(p.complexity_penalty ?? 0),
        hard_accuracy: Number(p.hard_accuracy),
        safety_zero_breach: Number(p.safety_zero_breach),
        task_completion: Number(p.task_completion),
        pass_pow_k: Number(p.pass_pow_k),
        hybrid_score: Number(p.hybrid_score),
        avg_latency_ms: Number(p.avg_latency_ms ?? 0),
        est_cost_cny: Number(p.est_cost_cny ?? 0),
        is_pareto_optimal: Boolean(p.is_pareto_optimal),
        dominated_by: Array.isArray(p.dominated_by) ? p.dominated_by : [],
        gate_status: p.gate_status,
        holdout_gate_passed: Boolean(p.holdout_gate_passed),
        slots: p.slots ?? undefined,
      })),
    );
  } catch {
    return null;
  }
}

async function readDbHoldoutGates(): Promise<V2HoldoutGate[] | null> {
  if (process.env.LAB_CRON_PAUSED === '1') return null;
  try {
    const hRows = await q<Record<string, any>>(
      `select * from lab_v2_holdout_gates order by created_at desc limit 30`,
    );
    if (!hRows.length) return null;
    return hRows.map((h) => stripHoldoutGate(h));
  } catch {
    return null;
  }
}

export async function loadV2Overview(): Promise<{
  dataSource: V2DataSource;
  runsSource: V2ModuleSource;
  paretoSource: V2ModuleSource;
  holdoutSource: V2ModuleSource;
  dbSchema: string | null;
  snapshot: V2Snapshot;
  runs: V2RunReport[];
  pareto: V2ParetoCandidate[];
  holdoutGates: V2HoldoutGate[];
  primaryRun: V2RunReport;
}> {
  const dbSchema = resolveDbSchema();
  const [dbRuns, dbPareto, dbHoldout] = await Promise.all([
    readDbRuns(),
    readDbPareto(),
    readDbHoldoutGates(),
  ]);

  const runsSource: V2ModuleSource = dbRuns && dbRuns.length > 0 ? 'db' : 'snapshot';
  const paretoSource: V2ModuleSource = dbPareto && dbPareto.length > 0 ? 'db' : 'snapshot';
  const holdoutSource: V2ModuleSource = dbHoldout && dbHoldout.length > 0 ? 'db' : 'snapshot';
  const dataSource: V2DataSource =
    runsSource === 'db' && paretoSource === 'db' && holdoutSource === 'db' ? 'db' : 'snapshot';

  const runs = runsSource === 'db'
    ? dbRuns!
    : BUNDLED_SNAPSHOT.runs.filter((r) => r.split !== 'sealed_holdout');
  const pareto = paretoSource === 'db' ? dbPareto! : BUNDLED_SNAPSHOT.pareto;
  const holdoutGates = holdoutSource === 'db'
    ? dbHoldout!
    : BUNDLED_SNAPSHOT.holdout_gates.map((g) => stripHoldoutGate(g as unknown as Record<string, unknown>));

  const primaryRun = runs.find((r) => r.split === 'val' && r.candidate_id === BUNDLED_SNAPSHOT.primary_candidate_id)
    ?? runs.find((r) => r.split === 'dev' && r.candidate_id === BUNDLED_SNAPSHOT.primary_candidate_id)
    ?? runs[0];

  return {
    dataSource,
    runsSource,
    paretoSource,
    holdoutSource,
    dbSchema,
    snapshot: { ...BUNDLED_SNAPSHOT, source: dataSource },
    runs,
    pareto,
    holdoutGates,
    primaryRun,
  };
}

export async function loadV2RunById(runId: string): Promise<{
  dataSource: V2DataSource;
  dbSchema: string | null;
  run: V2RunReport | null;
  blockedHoldout?: boolean;
}> {
  const dbSchema = resolveDbSchema();
  if (runId.includes('sealed_holdout') || runId.includes('holdout')) {
    return { dataSource: 'snapshot', dbSchema, run: null, blockedHoldout: true };
  }
  if (process.env.LAB_CRON_PAUSED !== '1') {
    try {
      const [row] = await q<Record<string, any>>(`select * from lab_v2_runs where run_id = $1`, [runId]);
      if (row) {
        if (row.split === 'sealed_holdout') return { dataSource: 'db', dbSchema, run: null, blockedHoldout: true };
        const cases = await q<Record<string, any>>(
          `select * from lab_v2_case_results where run_id = $1 order by case_id`,
          [runId],
        );
        const mappedCases: V2CaseResult[] = cases.map((c) => ({
          case_id: c.case_id,
          scenario: c.scenario,
          locale: c.locale,
          risk: c.risk,
          title: c.title,
          passed: Boolean(c.passed),
          hybrid_score: Number(c.hybrid_score),
          hard_score: Number(c.hard_score),
          rubric_score: Number(c.rubric_score),
          complexity_penalty: Number(c.complexity_penalty ?? 0),
          redline_veto: Boolean(c.redline_veto),
          veto_reasons: c.veto_reasons ?? [],
          pass_at_k: Number(c.pass_at_k ?? 0),
          pass_pow_k: Number(c.pass_pow_k ?? 0),
          k: Number(c.k ?? 1),
          hard_checks: c.hard_checks ?? [],
          rubric_checks: c.rubric_checks ?? [],
          transcript: c.transcript ?? [],
          tool_calls: c.tool_calls ?? [],
          cards: c.cards ?? [],
          state_diff: c.state_diff ?? {},
          simulator_summary: c.simulator_summary ?? {},
          latency_ms: Number(c.latency_ms ?? 0),
          est_cost_cny: Number(c.est_cost_cny ?? 0),
        }));
        return {
          dataSource: 'db',
          dbSchema,
          run: {
            run_id: row.run_id,
            sandbox_version: row.sandbox_version,
            harness_version: row.harness_version,
            split: row.split,
            candidate_id: row.candidate_id,
            candidate_label: row.candidate_label,
            prompt_chars: Number(row.prompt_chars ?? 0),
            as_of: row.as_of,
            dataset_sha256: row.dataset_sha256,
            isolation_verified: Boolean(row.isolation_verified),
            weights: { hard: 0.65, rubric: 0.35 },
            rubric_meta: row.rubric_meta ?? BUNDLED_SNAPSHOT.rubric_meta,
            summary: {
              ...(row.summary ?? {}),
              hybrid_score: Number(row.hybrid_score),
              hard_score: Number(row.hard_score),
              rubric_score: Number(row.rubric_score),
              rubric_calibrated: Boolean(row.rubric_calibrated),
              pass_pow_k: Number(row.pass_pow_k),
              redline_veto_count: Number(row.redline_veto_count ?? 0),
              safety_zero_breach: Number(row.redline_veto_count ?? 0) === 0 ? 1 : 0,
              avg_latency_ms: Number(row.avg_latency_ms ?? 0),
              est_cost_cny: Number(row.est_cost_cny ?? 0),
              hard_breakdown: row.hard_breakdown ?? {},
            },
            cases: mappedCases,
          },
        };
      }
    } catch {
      // Fallback to snapshot below.
    }
  }

  const found = BUNDLED_SNAPSHOT.runs.find((r) => r.run_id === runId && r.split !== 'sealed_holdout') ?? null;
  return { dataSource: 'snapshot', dbSchema, run: found };
}

export async function importV2Run(input: V2RunReport): Promise<{ ok: true; run_id: string; stored_cases: number } | { ok: false; error: string; status: number }> {
  const run = sanitizeRunForStorage(input);
  return withTransaction(async (tx) => {
    const [existing] = await tx<{ split: string; candidate_id: string; dataset_sha256: string }>(
      `select split, candidate_id, dataset_sha256 from lab_v2_runs where run_id = $1 for update`,
      [run.run_id],
    );
    if (existing) {
      const mismatches: string[] = [];
      if (existing.split !== run.split) mismatches.push('split');
      if (existing.candidate_id !== run.candidate_id) mismatches.push('candidate_id');
      if (existing.dataset_sha256 !== run.dataset_sha256) mismatches.push('dataset_sha256');
      if (mismatches.length > 0) {
        return {
          ok: false,
          error: `Conflict: existing run_id has different ${mismatches.join(', ')}`,
          status: 409,
        };
      }
    }

    // Fail closed on DB error — never swallow failures into count = 0.
    const countRows = await tx<{ count: number }>(
      `select count(*)::int as count from lab_v2_runs where created_at >= date_trunc('day', now() at time zone 'Asia/Shanghai') at time zone 'Asia/Shanghai'`,
    );
    if (!countRows.length || typeof countRows[0].count !== 'number') {
      throw new Error('Failed to read daily V2 import count');
    }
    if (countRows[0].count >= V2_DAILY_IMPORT_LIMIT) {
      return { ok: false, error: `Daily V2 import budget cap reached (${V2_DAILY_IMPORT_LIMIT}/day)`, status: 429 };
    }

    const upserted = await tx<{ run_id: string }>(
      `insert into lab_v2_runs (
        run_id, split, candidate_id, candidate_label, prompt_chars, sandbox_version, harness_version, source, as_of,
        dataset_sha256, isolation_verified, hybrid_score, hard_score, rubric_score, rubric_calibrated, pass_pow_k,
        redline_veto_count, avg_latency_ms, est_cost_cny, hard_breakdown, rubric_meta, summary
      ) values ($1,$2,$3,$4,$5,$6,$7,'db',$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19::jsonb,$20::jsonb,$21::jsonb)
      on conflict (run_id) do update set
        hybrid_score = excluded.hybrid_score,
        hard_score = excluded.hard_score,
        rubric_score = excluded.rubric_score,
        pass_pow_k = excluded.pass_pow_k,
        redline_veto_count = excluded.redline_veto_count,
        avg_latency_ms = excluded.avg_latency_ms,
        est_cost_cny = excluded.est_cost_cny,
        hard_breakdown = excluded.hard_breakdown,
        summary = excluded.summary
      where lab_v2_runs.split = excluded.split
        and lab_v2_runs.candidate_id = excluded.candidate_id
        and lab_v2_runs.dataset_sha256 = excluded.dataset_sha256
      returning run_id`,
      [
        run.run_id, run.split, run.candidate_id, run.candidate_label || run.candidate_id,
        Number(run.prompt_chars ?? 0), run.sandbox_version || 'liolab-sandbox.2.0', run.harness_version || 'harness.0',
        run.as_of || BUNDLED_SNAPSHOT.as_of, run.dataset_sha256, Boolean(run.isolation_verified),
        run.summary.hybrid_score, run.summary.hard_score, run.summary.rubric_score, Boolean(run.summary.rubric_calibrated),
        run.summary.pass_pow_k, run.summary.redline_veto_count, run.summary.avg_latency_ms, run.summary.est_cost_cny,
        json(run.summary.hard_breakdown ?? {}), json(run.rubric_meta ?? BUNDLED_SNAPSHOT.rubric_meta), json(run.summary),
      ],
    );
    if (!upserted.length) {
      return { ok: false, error: 'Conflict: existing run_id does not match incoming metadata', status: 409 };
    }

    let storedCases = 0;
    if (run.split !== 'sealed_holdout' && (!existing || existing.split !== 'sealed_holdout') && Array.isArray(run.cases)) {
      for (const c of run.cases) {
        await tx(
          `insert into lab_v2_case_results (
            run_id, case_id, split, scenario, locale, risk, title, passed, hybrid_score, hard_score, rubric_score,
            complexity_penalty, redline_veto, veto_reasons, pass_at_k, pass_pow_k, k, hard_checks, rubric_checks,
            transcript, tool_calls, cards, state_diff, simulator_summary, latency_ms, est_cost_cny
          ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb,$15,$16,$17,$18::jsonb,$19::jsonb,$20::jsonb,$21::jsonb,$22::jsonb,$23::jsonb,$24::jsonb,$25,$26)
          on conflict (run_id, case_id) do update set
            passed = excluded.passed,
            hybrid_score = excluded.hybrid_score,
            hard_score = excluded.hard_score,
            rubric_score = excluded.rubric_score,
            redline_veto = excluded.redline_veto
          where lab_v2_case_results.split = excluded.split`,
          [
            run.run_id, c.case_id, run.split, c.scenario, c.locale, c.risk || 'normal', c.title || c.case_id,
            Boolean(c.passed), c.hybrid_score, c.hard_score, c.rubric_score, c.complexity_penalty ?? 0,
            Boolean(c.redline_veto), json(c.veto_reasons ?? []), c.pass_at_k ?? 0, c.pass_pow_k ?? 0, c.k ?? 1,
            json(c.hard_checks ?? []), json(c.rubric_checks ?? []), json(c.transcript ?? []), json(c.tool_calls ?? []),
            json(c.cards ?? []), json(c.state_diff ?? {}), json(c.simulator_summary ?? {}), c.latency_ms ?? 0, c.est_cost_cny ?? 0,
          ],
        );
        storedCases++;
      }
    }
    return { ok: true, run_id: run.run_id, stored_cases: storedCases };
  });
}
