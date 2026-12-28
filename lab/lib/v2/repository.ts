// LioLab 2.0 repository: reads from LAB_DB_SCHEMA v2 tables when populated, with honest per-module
// fallback to the real Python-generated deterministic snapshot (`lab/data/liolab-v2-snapshot.json`).
import { randomUUID } from 'node:crypto';
import rawSnapshot from '../../data/liolab-v2-snapshot.json';
import { json, q, resolveDbSchema, withTransaction } from '../db';
import { computeCalibrationMetrics, DEFAULT_JUDGE_ID } from './calibration';
import { ALLOWED_GEPA_SLOTS, FORBIDDEN_GEPA_SLOT_TOKENS } from './gepa';
import { computeParetoFrontier, sanitizeRunForStorage, stripHoldoutGate } from './scoring';
import {
  buildPromotedCaseDraft,
  computeCaseTextHash,
  summarizeHumanBinaryChecks,
  type PromotedDraftInput,
} from './triage';
import type {
  V2BadcaseNormalized,
  V2CalibrationLabel,
  V2CalibrationMeta,
  V2CalibrationSnapshot,
  V2CaseResult,
  V2DataSource,
  V2FictionalizedCaseNormalized,
  V2GepaEvolutionSummary,
  V2GepaGateStatus,
  V2GepaObservability,
  V2GepaProposal,
  V2HoldoutGate,
  V2HumanBinaryChecks,
  V2ModuleSource,
  V2ParetoCandidate,
  V2PromotedCase,
  V2RunReport,
  V2Snapshot,
  V2TrajectoryExport,
  V2TrajectoryExportManifest,
  V2TrajectoryMaskPreview,
  V2TriageDecision,
  V2TriageReport,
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

async function readDbCalibrationLabels(judgeId: string = DEFAULT_JUDGE_ID): Promise<V2CalibrationLabel[] | null> {
  if (process.env.LAB_CRON_PAUSED === '1') return null;
  const rows = await q<Record<string, any>>(
    `select * from lab_v2_calibration_labels
     where split in ('dev', 'val') and judge_id = $1
     order by updated_at desc`,
    [judgeId],
  );
  if (!rows.length) return null;
  return rows.map((r) => ({
    label_id: String(r.label_id),
    case_id: String(r.case_id),
    split: r.split as 'dev' | 'val',
    rule_key: String(r.rule_key),
    judge_id: String(r.judge_id),
    jt_pass: Boolean(r.jt_pass),
    judge_pass: Boolean(r.judge_pass),
    expected_note: String(r.expected_note ?? ''),
    sample_origin: (r.sample_origin === 'jt_signed' || r.sample_origin === 'synthetic_demo'
      ? r.sample_origin
      : 'unspecified') as V2CalibrationLabel['sample_origin'],
    source_ref: r.source_ref ? String(r.source_ref) : null,
    created_at: r.created_at ? String(r.created_at) : undefined,
    updated_at: r.updated_at ? String(r.updated_at) : undefined,
  }));
}

async function readDbCalibrationSnapshots(judgeId: string = DEFAULT_JUDGE_ID): Promise<V2CalibrationSnapshot[]> {
  if (process.env.LAB_CRON_PAUSED === '1') return [];
  const rows = await q<Record<string, any>>(
    `select * from lab_v2_calibration_snapshots where judge_id = $1 order by created_at desc limit 20`,
    [judgeId],
  );
  return rows.map((r) => ({
    snapshot_id: String(r.snapshot_id),
    judge_id: String(r.judge_id),
    sample_size: Number(r.sample_size ?? 0),
    signed_sample_size: Number(r.signed_sample_size ?? 0),
    demo_sample_size: Number(r.demo_sample_size ?? 0),
    tpr: r.tpr === null || r.tpr === undefined ? null : Number(r.tpr),
    tnr: r.tnr === null || r.tnr === undefined ? null : Number(r.tnr),
    balanced_accuracy: r.balanced_accuracy === null || r.balanced_accuracy === undefined ? null : Number(r.balanced_accuracy),
    cohens_kappa: r.cohens_kappa === null || r.cohens_kappa === undefined ? null : Number(r.cohens_kappa),
    calibrated: Boolean(r.calibrated),
    promotion_eligible: Boolean(r.promotion_eligible),
    blocking_reasons: Array.isArray(r.blocking_reasons) ? r.blocking_reasons : [],
    per_rule: r.per_rule ?? {},
    created_at: r.created_at ? String(r.created_at) : undefined,
  }));
}

export async function loadV2Overview(judgeId: string = DEFAULT_JUDGE_ID): Promise<{
  dataSource: V2DataSource;
  runsSource: V2ModuleSource;
  paretoSource: V2ModuleSource;
  holdoutSource: V2ModuleSource;
  calibrationSource: V2ModuleSource;
  ablationSource: V2ModuleSource;
  dbSchema: string | null;
  snapshot: V2Snapshot;
  runs: V2RunReport[];
  pareto: V2ParetoCandidate[];
  holdoutGates: V2HoldoutGate[];
  calibrationMeta: V2CalibrationMeta;
  primaryRun: V2RunReport;
}> {
  const dbSchema = resolveDbSchema();
  const [dbRuns, dbPareto, dbHoldout, dbCalLabels] = await Promise.all([
    readDbRuns(),
    readDbPareto(),
    readDbHoldoutGates(),
    readDbCalibrationLabels(judgeId),
  ]);

  const runsSource: V2ModuleSource = dbRuns && dbRuns.length > 0 ? 'db' : 'snapshot';
  const paretoSource: V2ModuleSource = dbPareto && dbPareto.length > 0 ? 'db' : 'snapshot';
  const holdoutSource: V2ModuleSource = dbHoldout && dbHoldout.length > 0 ? 'db' : 'snapshot';
  const calibrationSource: V2ModuleSource = dbCalLabels && dbCalLabels.length > 0 ? 'db' : 'snapshot';
  const ablationSource: V2ModuleSource = 'snapshot';
  const dataSource: V2DataSource =
    runsSource === 'db' && paretoSource === 'db' && holdoutSource === 'db' && calibrationSource === 'db'
      ? 'db'
      : 'snapshot';

  const runs = runsSource === 'db'
    ? dbRuns!
    : BUNDLED_SNAPSHOT.runs.filter((r) => r.split !== 'sealed_holdout');
  const pareto = paretoSource === 'db' ? dbPareto! : BUNDLED_SNAPSHOT.pareto;
  const holdoutGates = holdoutSource === 'db'
    ? dbHoldout!
    : BUNDLED_SNAPSHOT.holdout_gates.map((g) => stripHoldoutGate(g as unknown as Record<string, unknown>));
  const calibrationMeta = calibrationSource === 'db'
    ? computeCalibrationMetrics(dbCalLabels!, { judgeId })
    : (BUNDLED_SNAPSHOT.calibration?.summary ?? BUNDLED_SNAPSHOT.rubric_meta);

  const primaryRun = runs.find((r) => r.split === 'val' && r.candidate_id === BUNDLED_SNAPSHOT.primary_candidate_id)
    ?? runs.find((r) => r.split === 'dev' && r.candidate_id === BUNDLED_SNAPSHOT.primary_candidate_id)
    ?? runs[0];

  return {
    dataSource,
    runsSource,
    paretoSource,
    holdoutSource,
    calibrationSource,
    ablationSource,
    dbSchema,
    snapshot: { ...BUNDLED_SNAPSHOT, source: dataSource, rubric_meta: calibrationMeta },
    runs,
    pareto,
    holdoutGates,
    calibrationMeta,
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
          ...(typeof c.status === 'string' && c.status ? { status: c.status as V2CaseResult['status'] } : {}),
          ...(c.skip_reason !== undefined && c.skip_reason !== null ? { skip_reason: String(c.skip_reason) } : {}),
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
            run_id, case_id, split, scenario, locale, risk, title, passed, status, skip_reason,
            hybrid_score, hard_score, rubric_score,
            complexity_penalty, redline_veto, veto_reasons, pass_at_k, pass_pow_k, k, hard_checks, rubric_checks,
            transcript, tool_calls, cards, state_diff, simulator_summary, latency_ms, est_cost_cny
          ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16::jsonb,$17,$18,$19,$20::jsonb,$21::jsonb,$22::jsonb,$23::jsonb,$24::jsonb,$25::jsonb,$26::jsonb,$27,$28)
          on conflict (run_id, case_id) do update set
            passed = excluded.passed,
            status = excluded.status,
            skip_reason = excluded.skip_reason,
            hybrid_score = excluded.hybrid_score,
            hard_score = excluded.hard_score,
            rubric_score = excluded.rubric_score,
            redline_veto = excluded.redline_veto,
            veto_reasons = excluded.veto_reasons
          where lab_v2_case_results.split = excluded.split`,
          [
            run.run_id, c.case_id, run.split, c.scenario, c.locale, c.risk || 'normal', c.title || c.case_id,
            Boolean(c.passed), c.status ?? null, c.skip_reason ?? null,
            c.hybrid_score, c.hard_score, c.rubric_score, c.complexity_penalty ?? 0,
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

// ---------- W2 (#3585): Golden Calibration Set ----------

export async function loadV2Calibration(judgeId: string = DEFAULT_JUDGE_ID): Promise<{
  source: V2ModuleSource;
  dbSchema: string | null;
  meta: V2CalibrationMeta;
  labels: V2CalibrationLabel[];
  snapshots: V2CalibrationSnapshot[];
}> {
  const dbSchema = resolveDbSchema();
  const [dbLabels, dbSnapshots] = await Promise.all([
    readDbCalibrationLabels(judgeId),
    readDbCalibrationSnapshots(judgeId),
  ]);
  if (dbLabels && dbLabels.length > 0) {
    return {
      source: 'db',
      dbSchema,
      meta: computeCalibrationMetrics(dbLabels, { judgeId }),
      labels: dbLabels,
      snapshots: dbSnapshots,
    };
  }
  const demoLabels = (BUNDLED_SNAPSHOT.calibration?.demo_labels ?? []) as V2CalibrationLabel[];
  const demoMeta = demoLabels.length > 0
    ? computeCalibrationMetrics(demoLabels, { judgeId })
    : BUNDLED_SNAPSHOT.rubric_meta;
  return {
    source: 'snapshot',
    dbSchema,
    meta: demoMeta,
    labels: demoLabels,
    snapshots: dbSnapshots,
  };
}

async function persistCalibrationSnapshotTx(
  tx: <R = Record<string, any>>(text: string, params?: unknown[]) => Promise<R[]>,
  judgeId: string,
): Promise<{ meta: V2CalibrationMeta; snapshotId: string }> {
  const rows = await tx<Record<string, any>>(
    `select * from lab_v2_calibration_labels
     where split in ('dev', 'val') and judge_id = $1
     order by updated_at desc`,
    [judgeId],
  );
  const labels: V2CalibrationLabel[] = rows.map((r) => ({
    label_id: String(r.label_id),
    case_id: String(r.case_id),
    split: r.split as 'dev' | 'val',
    rule_key: String(r.rule_key),
    judge_id: String(r.judge_id),
    jt_pass: Boolean(r.jt_pass),
    judge_pass: Boolean(r.judge_pass),
    expected_note: String(r.expected_note ?? ''),
    sample_origin: (r.sample_origin === 'jt_signed' || r.sample_origin === 'synthetic_demo'
      ? r.sample_origin
      : 'unspecified') as V2CalibrationLabel['sample_origin'],
    source_ref: r.source_ref ? String(r.source_ref) : null,
  }));
  const meta = computeCalibrationMetrics(labels, { judgeId });
  const snapshotId = `csnap-${randomUUID().slice(0, 12)}`;
  await tx(
    `insert into lab_v2_calibration_snapshots (
      snapshot_id, judge_id, sample_size, signed_sample_size, demo_sample_size,
      tpr, tnr, balanced_accuracy, cohens_kappa, calibrated, promotion_eligible,
      blocking_reasons, per_rule, meta
    ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13::jsonb,$14::jsonb)`,
    [
      snapshotId,
      meta.judge_id,
      meta.sample_size,
      meta.signed_sample_size ?? 0,
      meta.demo_sample_size ?? 0,
      meta.tpr,
      meta.tnr,
      meta.balanced_accuracy ?? null,
      meta.cohens_kappa ?? null,
      meta.calibrated,
      Boolean(meta.promotion_eligible),
      json(meta.blocking_reasons ?? []),
      json(meta.per_rule ?? {}),
      json(meta),
    ],
  );
  return { meta, snapshotId };
}

export async function saveCalibrationLabel(
  label: V2CalibrationLabel,
): Promise<{ ok: true; label: V2CalibrationLabel; meta: V2CalibrationMeta; snapshot_id: string }> {
  return withTransaction(async (tx) => {
    const upserted = await tx<{ label_id: string }>(
      `insert into lab_v2_calibration_labels (
        label_id, case_id, split, rule_key, judge_id, jt_pass, judge_pass,
        expected_note, sample_origin, source_ref, updated_at
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,now())
      on conflict (case_id, rule_key, judge_id) do update set
        split = excluded.split,
        jt_pass = excluded.jt_pass,
        judge_pass = excluded.judge_pass,
        expected_note = excluded.expected_note,
        sample_origin = excluded.sample_origin,
        source_ref = excluded.source_ref,
        updated_at = now()
      returning label_id`,
      [
        label.label_id,
        label.case_id,
        label.split,
        label.rule_key,
        label.judge_id,
        label.jt_pass,
        label.judge_pass,
        label.expected_note,
        label.sample_origin,
        label.source_ref ?? null,
      ],
    );
    const { meta, snapshotId } = await persistCalibrationSnapshotTx(tx, label.judge_id);
    const savedLabel: V2CalibrationLabel = {
      ...label,
      label_id: upserted[0]?.label_id ?? label.label_id,
    };
    return { ok: true, label: savedLabel, meta, snapshot_id: snapshotId };
  });
}

// ---------- W2 (#3585): Weekly Triage & Promoted Regression Cases ----------

function collectBundledCaseHashes(): Set<string> {
  const hashes = new Set<string>();
  for (const run of BUNDLED_SNAPSHOT.runs) {
    if (run.split === 'sealed_holdout') continue;
    for (const c of run.cases ?? []) {
      const firstUser = c.transcript?.[0]?.user;
      if (typeof firstUser === 'string' && firstUser.trim()) {
        hashes.add(computeCaseTextHash([firstUser]));
      }
    }
  }
  return hashes;
}

export async function loadV2Triage(): Promise<{
  triageSource: V2ModuleSource;
  decisionsSource: V2ModuleSource;
  promotedSource: V2ModuleSource;
  dbSchema: string | null;
  report: V2TriageReport;
  decisions: V2TriageDecision[];
  promotedCases: V2PromotedCase[];
}> {
  const dbSchema = resolveDbSchema();
  const report: V2TriageReport = BUNDLED_SNAPSHOT.triage ?? {
    version: 'liolab-triage.1',
    total_failures: 0,
    cluster_count: 0,
    clusters: [],
    note: '暂无失败聚类记录。',
  };

  let decisions: V2TriageDecision[] = [];
  let promotedCases: V2PromotedCase[] = [];
  let decisionsSource: V2ModuleSource = 'snapshot';
  let promotedSource: V2ModuleSource = 'snapshot';

  if (process.env.LAB_CRON_PAUSED !== '1') {
    const dRows = await q<Record<string, any>>(
      `select * from lab_v2_triage_decisions where split in ('dev', 'val') order by updated_at desc limit 200`,
    );
    if (dRows.length > 0) {
      decisionsSource = 'db';
      decisions = dRows.map((r) => {
        const rawBinary = r.human_binary_checks && typeof r.human_binary_checks === 'object'
          ? r.human_binary_checks as V2HumanBinaryChecks
          : null;
        return {
          decision_id: String(r.decision_id),
          case_id: String(r.case_id),
          split: r.split as 'dev' | 'val',
          candidate_id: String(r.candidate_id ?? ''),
          failure_tag: String(r.failure_tag ?? ''),
          jt_pass: Boolean(r.jt_pass),
          expected_note: String(r.expected_note ?? ''),
          rule_key: String(r.rule_key ?? '__overall__'),
          judge_pass: r.judge_pass === null || r.judge_pass === undefined ? null : Boolean(r.judge_pass),
          source_origin: r.source_origin === 'badcase_import' ? 'badcase_import' : 'sandbox',
          human_binary_checks: rawBinary,
          human_binary_summary: rawBinary ? summarizeHumanBinaryChecks(rawBinary) : null,
          synced_calibration_label_id: r.synced_calibration_label_id ? String(r.synced_calibration_label_id) : null,
          created_at: r.created_at ? String(r.created_at) : undefined,
          updated_at: r.updated_at ? String(r.updated_at) : undefined,
        };
      });
    }
    const pRows = await q<Record<string, any>>(
      `select * from lab_v2_promoted_cases where target_split in ('dev', 'val') order by created_at desc limit 200`,
    );
    if (pRows.length > 0) {
      promotedSource = 'db';
      promotedCases = pRows.map((r) => ({
        case_id: String(r.case_id),
        target_split: r.target_split as 'dev' | 'val',
        source_kind: r.source_kind === 'badcase_import' ? 'badcase_import' : 'triage_promoted',
        source_ref: String(r.source_ref ?? ''),
        failure_tag: String(r.failure_tag ?? ''),
        scenario: String(r.scenario ?? 'general'),
        locale: String(r.locale ?? 'zh'),
        risk: r.risk === 'high' ? 'high' : 'normal',
        title: String(r.title ?? ''),
        text_sha256: String(r.text_sha256 ?? ''),
        draft_json: (r.draft_json ?? {}) as Record<string, unknown>,
        expected_note: String(r.expected_note ?? ''),
        source_consent_verified: Boolean(r.source_consent_verified),
        created_at: r.created_at ? String(r.created_at) : undefined,
      }));
    }
  }

  return {
    triageSource: 'snapshot',
    decisionsSource,
    promotedSource,
    dbSchema,
    report,
    decisions,
    promotedCases,
  };
}

export async function saveTriageDecision(
  input: Omit<V2TriageDecision, 'decision_id'>,
  syncToCalibration: boolean,
): Promise<{
  ok: true;
  decision_id: string;
  synced_calibration_label_id: string | null;
  calibration_meta: V2CalibrationMeta | null;
}> {
  return withTransaction(async (tx) => {
    const decisionId = `tri-${randomUUID().slice(0, 12)}`;
    let syncedLabelId: string | null = null;
    let calMeta: V2CalibrationMeta | null = null;

    if (syncToCalibration && input.judge_pass !== null) {
      const candidateLabelId = `cal-${decisionId.slice(4)}`;
      const upserted = await tx<{ label_id: string }>(
        `insert into lab_v2_calibration_labels (
          label_id, case_id, split, rule_key, judge_id, jt_pass, judge_pass,
          expected_note, sample_origin, source_ref, updated_at
        ) values ($1,$2,$3,$4,'deterministic-rubric-contract-v1',$5,$6,$7,'jt_signed',$8,now())
        on conflict (case_id, rule_key, judge_id) do update set
          split = excluded.split,
          jt_pass = excluded.jt_pass,
          judge_pass = excluded.judge_pass,
          expected_note = excluded.expected_note,
          sample_origin = 'jt_signed',
          source_ref = excluded.source_ref,
          updated_at = now()
        returning label_id`,
        [
          candidateLabelId,
          input.case_id,
          input.split,
          input.rule_key,
          input.jt_pass,
          input.judge_pass,
          input.expected_note,
          `triage:${decisionId}`,
        ],
      );
      syncedLabelId = upserted[0]?.label_id ?? candidateLabelId;
      const { meta } = await persistCalibrationSnapshotTx(tx, 'deterministic-rubric-contract-v1');
      calMeta = meta;
    }

    await tx(
      `insert into lab_v2_triage_decisions (
        decision_id, case_id, split, candidate_id, failure_tag, jt_pass,
        expected_note, rule_key, judge_pass, source_origin, human_binary_checks,
        synced_calibration_label_id, updated_at
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,now())`,
      [
        decisionId,
        input.case_id,
        input.split,
        input.candidate_id,
        input.failure_tag,
        input.jt_pass,
        input.expected_note,
        input.rule_key,
        input.judge_pass,
        input.source_origin,
        input.human_binary_checks ? json(input.human_binary_checks) : null,
        syncedLabelId,
      ],
    );

    return {
      ok: true,
      decision_id: decisionId,
      synced_calibration_label_id: syncedLabelId,
      calibration_meta: calMeta,
    };
  });
}

export async function promoteTriageCase(
  input: PromotedDraftInput,
): Promise<{ ok: true; case: V2PromotedCase } | { ok: false; error: string; status: number }> {
  const draft = buildPromotedCaseDraft(input);
  const bundledHashes = collectBundledCaseHashes();
  if (bundledHashes.has(draft.text_sha256)) {
    return { ok: false, error: `duplicate_case_contamination:${draft.text_sha256.slice(0, 12)}`, status: 409 };
  }
  return withTransaction(async (tx) => {
    const existing = await tx<{ case_id: string }>(
      `select case_id from lab_v2_promoted_cases where text_sha256 = $1 or case_id = $2 limit 1`,
      [draft.text_sha256, draft.case_id],
    );
    if (existing.length > 0) {
      return { ok: false, error: `duplicate_case_contamination:${existing[0].case_id}`, status: 409 };
    }
    await tx(
      `insert into lab_v2_promoted_cases (
        case_id, target_split, source_kind, source_ref, failure_tag, scenario,
        locale, risk, title, text_sha256, draft_json, expected_note, source_consent_verified
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,true)`,
      [
        draft.case_id,
        input.target_split,
        input.source_kind,
        input.source_ref,
        input.failure_tag,
        input.scenario,
        input.locale,
        input.risk,
        input.title,
        draft.text_sha256,
        json(draft.draft_json),
        input.expected_note,
      ],
    );
    return {
      ok: true,
      case: {
        case_id: draft.case_id,
        target_split: input.target_split,
        source_kind: input.source_kind,
        source_ref: input.source_ref,
        failure_tag: input.failure_tag,
        scenario: input.scenario,
        locale: input.locale,
        risk: input.risk,
        title: input.title,
        text_sha256: draft.text_sha256,
        draft_json: draft.draft_json,
        expected_note: input.expected_note,
        source_consent_verified: true,
      },
    };
  });
}

export async function importBadcaseToTriage(
  badcase: V2BadcaseNormalized,
): Promise<{ ok: true; promoted: V2PromotedCase; decision_id: string } | { ok: false; error: string; status: number }> {
  const draft = buildPromotedCaseDraft({
    target_split: badcase.target_split,
    source_kind: 'badcase_import',
    source_ref: badcase.badcase_id,
    failure_tag: badcase.failure_tag,
    scenario: badcase.scenario,
    locale: badcase.locale,
    risk: badcase.risk,
    title: badcase.title,
    turns: badcase.turns,
    expected_note: badcase.expected_note,
  });
  const bundledHashes = collectBundledCaseHashes();
  if (bundledHashes.has(draft.text_sha256)) {
    return { ok: false, error: `duplicate_case_contamination:${draft.text_sha256.slice(0, 12)}`, status: 409 };
  }
  return withTransaction(async (tx) => {
    const existing = await tx<{ case_id: string }>(
      `select case_id from lab_v2_promoted_cases where text_sha256 = $1 or case_id = $2 limit 1`,
      [draft.text_sha256, draft.case_id],
    );
    if (existing.length > 0) {
      return { ok: false, error: `duplicate_case_contamination:${existing[0].case_id}`, status: 409 };
    }
    await tx(
      `insert into lab_v2_promoted_cases (
        case_id, target_split, source_kind, source_ref, failure_tag, scenario,
        locale, risk, title, text_sha256, draft_json, expected_note, source_consent_verified
      ) values ($1,$2,'badcase_import',$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,true)`,
      [
        draft.case_id,
        badcase.target_split,
        badcase.badcase_id,
        badcase.failure_tag,
        badcase.scenario,
        badcase.locale,
        badcase.risk,
        badcase.title,
        draft.text_sha256,
        json(draft.draft_json),
        badcase.expected_note,
      ],
    );
    const decisionId = `tri-bc-${randomUUID().slice(0, 10)}`;
    await tx(
      `insert into lab_v2_triage_decisions (
        decision_id, case_id, split, candidate_id, failure_tag, jt_pass,
        expected_note, rule_key, judge_pass, source_origin, updated_at
      ) values ($1,$2,$3,'ow3-live',$4,false,$5,'__overall__',null,'badcase_import',now())`,
      [
        decisionId,
        draft.case_id,
        badcase.target_split,
        badcase.failure_tag,
        badcase.expected_note,
      ],
    );
    return {
      ok: true,
      decision_id: decisionId,
      promoted: {
        case_id: draft.case_id,
        target_split: badcase.target_split,
        source_kind: 'badcase_import',
        source_ref: badcase.badcase_id,
        failure_tag: badcase.failure_tag,
        scenario: badcase.scenario,
        locale: badcase.locale,
        risk: badcase.risk,
        title: badcase.title,
        text_sha256: draft.text_sha256,
        draft_json: draft.draft_json,
        expected_note: badcase.expected_note,
        source_consent_verified: true,
      },
    };
  });
}

export async function importFictionalizedCaseToTriage(
  item: V2FictionalizedCaseNormalized,
): Promise<{ ok: true; promoted: V2PromotedCase; decision_id: string } | { ok: false; error: string; status: number }> {
  const draft = buildPromotedCaseDraft({
    target_split: item.target_split,
    source_kind: 'badcase_import',
    source_ref: item.case_id,
    failure_tag: item.failure_tag,
    scenario: item.scenario,
    locale: item.locale,
    risk: item.risk,
    title: item.title,
    turns: item.turns,
    expected_note: item.expected_note,
  });
  const enrichedDraft: Record<string, unknown> = {
    ...draft.draft_json,
    scenario_family: item.scenario_family,
    failure_mechanism: item.failure_mechanism,
    minimal_preconditions: item.minimal_preconditions,
    expected_assertions: item.expected_assertions,
    source_meta: {
      ...((draft.draft_json.source_meta as Record<string, unknown>) ?? {}),
      contract_version: item.version,
      fictionalized_attestation: true,
      replacement_confirmation: item.replacement_confirmation,
      source_review_expires_at: item.source_review_expires_at,
    },
  };
  const bundledHashes = collectBundledCaseHashes();
  if (bundledHashes.has(draft.text_sha256)) {
    return { ok: false, error: `duplicate_case_contamination:${draft.text_sha256.slice(0, 12)}`, status: 409 };
  }
  return withTransaction(async (tx) => {
    const existing = await tx<{ case_id: string }>(
      `select case_id from lab_v2_promoted_cases where text_sha256 = $1 or case_id = $2 limit 1`,
      [draft.text_sha256, draft.case_id],
    );
    if (existing.length > 0) {
      return { ok: false, error: `duplicate_case_contamination:${existing[0].case_id}`, status: 409 };
    }
    await tx(
      `insert into lab_v2_promoted_cases (
        case_id, target_split, source_kind, source_ref, failure_tag, scenario,
        locale, risk, title, text_sha256, draft_json, expected_note, source_consent_verified
      ) values ($1,$2,'badcase_import',$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,true)`,
      [
        draft.case_id,
        item.target_split,
        item.case_id,
        item.failure_tag,
        item.scenario,
        item.locale,
        item.risk,
        item.title,
        draft.text_sha256,
        json(enrichedDraft),
        item.expected_note,
      ],
    );
    const decisionId = `tri-fc-${randomUUID().slice(0, 10)}`;
    await tx(
      `insert into lab_v2_triage_decisions (
        decision_id, case_id, split, candidate_id, failure_tag, jt_pass,
        expected_note, rule_key, judge_pass, source_origin, updated_at
      ) values ($1,$2,$3,'ow3-fictionalized',$4,false,$5,'__overall__',null,'badcase_import',now())`,
      [
        decisionId,
        draft.case_id,
        item.target_split,
        item.failure_tag,
        item.expected_note,
      ],
    );
    return {
      ok: true,
      decision_id: decisionId,
      promoted: {
        case_id: draft.case_id,
        target_split: item.target_split,
        source_kind: 'badcase_import',
        source_ref: item.case_id,
        failure_tag: item.failure_tag,
        scenario: item.scenario,
        locale: item.locale,
        risk: item.risk,
        title: item.title,
        text_sha256: draft.text_sha256,
        draft_json: enrichedDraft,
        expected_note: item.expected_note,
        source_consent_verified: true,
      },
    };
  });
}

// ---------- W3 (#3586): GEPA 0.1.4 Controlled PR Proposals & G2C-dataset.1 Trajectory Exports ----------

function mapGepaProposalRow(r: Record<string, any>): V2GepaProposal {
  return {
    version: 'g2c-gepa-proposal.1',
    proposal_id: String(r.proposal_id),
    run_id: String(r.run_id),
    candidate_id: String(r.candidate_id),
    parent_candidate_id: r.parent_candidate_id ? String(r.parent_candidate_id) : null,
    allowed_slots: Array.isArray(r.allowed_slots) ? r.allowed_slots : [],
    slot_diffs: Array.isArray(r.slot_diffs) ? r.slot_diffs : [],
    complexity: r.complexity ?? {
      baseline_chars: 0,
      candidate_chars: 0,
      char_delta: 0,
      penalty_before: 0,
      penalty_after: 0,
      penalty_delta: 0,
    },
    dev_summary: r.dev_summary ?? { baseline: {}, candidate: {} },
    val_summary: r.val_summary ?? { baseline: {}, candidate: {} },
    holdout_gate: stripHoldoutGate((r.holdout_gate ?? {}) as Record<string, unknown>),
    calibration_status: r.calibration_status ?? {
      status: 'uncalibrated',
      calibrated: false,
      promotion_eligible: false,
      signed_sample_size: 0,
      target_golden_set: 50,
      tpr: null,
      tnr: null,
      blocking_reasons: [],
    },
    gate_status: r.gate_status as V2GepaGateStatus,
    gate_passed: Boolean(r.gate_passed),
    promotable_pr_draft: Boolean(r.promotable_pr_draft),
    execution_mode: r.execution_mode === 'real_model_mock_transport' ? 'real_model_mock_transport' : 'stub_only',
    promotability_tag: r.promotability_tag === 'real_model_verified'
      ? 'real_model_verified'
      : r.promotability_tag === 'real_model_blocked'
        ? 'real_model_blocked'
        : 'non_promotable_stub_only',
    critical_scenario_regressions: r.critical_scenario_regressions === null || r.critical_scenario_regressions === undefined
      ? null
      : Number(r.critical_scenario_regressions),
    observability: (r.observability ?? {}) as V2GepaObservability,
    gate_reasons: Array.isArray(r.gate_reasons) ? r.gate_reasons : [],
    requires_human_review: true,
    auto_deploy: false,
    markdown: String(r.markdown ?? ''),
    created_at: r.created_at ? String(r.created_at) : undefined,
  };
}

function mapTrajectoryExportRow(r: Record<string, any>): V2TrajectoryExport {
  const rowSource = r.source === undefined || r.source === null ? '' : String(r.source);
  if (rowSource !== 'liolab_synthetic_sandbox') {
    throw new Error(`non_synthetic_source_in_db:${rowSource || 'missing'}`);
  }
  return {
    ...(r.manifest ?? {}),
    export_id: String(r.export_id),
    version: 'G2C-dataset.1',
    source: rowSource,
    loss_mask_version: String((r.manifest ?? {}).loss_mask_version ?? 'G2C-loss-mask.1'),
    tool_schema_sha256: String((r.manifest ?? {}).tool_schema_sha256 ?? ''),
    source_splits: Array.isArray(r.source_splits) ? r.source_splits : ['dev', 'val'],
    record_count: Number(r.record_count ?? 0),
    skipped_unpassed_count: Number(r.skipped_unpassed_count ?? 0),
    tool_call_count: Number(r.tool_call_count ?? 0),
    tool_recovery_count: Number(r.tool_recovery_count ?? 0),
    multiturn_count: Number(r.multiturn_count ?? 0),
    supervised_messages: Number(r.supervised_messages ?? 0),
    masked_messages: Number(r.masked_messages ?? 0),
    tool_messages_masked: Number(r.tool_messages_masked ?? 0),
    loss_mask_compliant: Boolean(r.loss_mask_compliant),
    pii_leak_count: Number(r.pii_leak_count ?? 0),
    internal_id_leak_count: Number(r.internal_id_leak_count ?? 0),
    holdout_leak_count: Number(r.holdout_leak_count ?? 0),
    dataset_sha256: String(r.dataset_sha256),
    mask_policy: (r.manifest ?? {}).mask_policy ?? { system: -100, user: -100, tool: -100, tool_response: -100, assistant: 1 },
    note: String((r.manifest ?? {}).note ?? ''),
    created_at: r.created_at ? String(r.created_at) : undefined,
  };
}

function canonicalSplitList(value: unknown): string {
  const arr = Array.isArray(value) ? [...new Set(value.map((x) => String(x)))].sort() : [];
  return JSON.stringify(arr);
}

export async function loadV2Gepa(): Promise<{
  proposalsSource: V2ModuleSource;
  trajectoriesSource: V2ModuleSource;
  evolutionSource: V2ModuleSource;
  dbSchema: string | null;
  allowedSlots: readonly string[];
  forbiddenSlots: readonly string[];
  evolution: V2GepaEvolutionSummary | null;
  proposals: V2GepaProposal[];
  trajectoryExports: V2TrajectoryExport[];
  trajectoryPreview: V2TrajectoryMaskPreview[];
}> {
  const dbSchema = resolveDbSchema();
  let proposals: V2GepaProposal[] = [];
  let trajectoryExports: V2TrajectoryExport[] = [];
  let proposalsSource: V2ModuleSource = 'snapshot';
  let trajectoriesSource: V2ModuleSource = 'snapshot';

  if (process.env.LAB_CRON_PAUSED !== '1') {
    // Fail-closed: never swallow DB errors on API/console reads.
    const pRows = await q<Record<string, any>>(
      `select * from lab_v2_gepa_proposals order by created_at desc limit 50`,
    );
    if (pRows.length > 0) {
      proposalsSource = 'db';
      proposals = pRows.map(mapGepaProposalRow);
    }

    const tRows = await q<Record<string, any>>(
      `select * from lab_v2_trajectory_exports order by created_at desc limit 50`,
    );
    if (tRows.length > 0) {
      trajectoriesSource = 'db';
      trajectoryExports = tRows.map(mapTrajectoryExportRow);
    }
  }

  const evolution = BUNDLED_SNAPSHOT.gepa ?? null;
  if (proposals.length === 0 && evolution?.pr_draft) {
    proposals = [
      {
        ...evolution.pr_draft,
        holdout_gate: stripHoldoutGate(evolution.pr_draft.holdout_gate as unknown as Record<string, unknown>),
        requires_human_review: true,
        auto_deploy: false,
      },
    ];
  }
  if (trajectoryExports.length === 0 && BUNDLED_SNAPSHOT.trajectory_pool?.manifest) {
    trajectoryExports = [
      {
        ...BUNDLED_SNAPSHOT.trajectory_pool.manifest,
        export_id: `snap-${BUNDLED_SNAPSHOT.trajectory_pool.manifest.dataset_sha256.slice(0, 12)}`,
      },
    ];
  }

  return {
    proposalsSource,
    trajectoriesSource,
    evolutionSource: 'snapshot',
    dbSchema,
    allowedSlots: ALLOWED_GEPA_SLOTS,
    forbiddenSlots: FORBIDDEN_GEPA_SLOT_TOKENS,
    evolution,
    proposals,
    trajectoryExports,
    trajectoryPreview: BUNDLED_SNAPSHOT.trajectory_pool?.preview ?? [],
  };
}

export async function saveGepaProposal(
  proposal: V2GepaProposal,
): Promise<{ ok: true; proposal: V2GepaProposal } | { ok: false; error: string; status: number }> {
  const cleanHoldout = stripHoldoutGate(proposal.holdout_gate as unknown as Record<string, unknown>);
  const normParent = proposal.parent_candidate_id ? proposal.parent_candidate_id : null;
  return withTransaction(async (tx) => {
    const [existing] = await tx<{
      run_id: string;
      candidate_id: string;
      parent_candidate_id: string | null;
      version: string;
    }>(
      `select run_id, candidate_id, parent_candidate_id, version from lab_v2_gepa_proposals where proposal_id = $1 for update`,
      [proposal.proposal_id],
    );
    if (existing) {
      const mismatches: string[] = [];
      if (existing.run_id !== proposal.run_id) mismatches.push('run_id');
      if (existing.candidate_id !== proposal.candidate_id) mismatches.push('candidate_id');
      if ((existing.parent_candidate_id || null) !== normParent) mismatches.push('parent_candidate_id');
      if (existing.version !== proposal.version) mismatches.push('version');
      if (mismatches.length > 0) {
        return {
          ok: false,
          error: `Conflict: existing proposal_id has different ${mismatches.join(', ')}`,
          status: 409,
        };
      }
    }

    const upserted = await tx<Record<string, any>>(
      `insert into lab_v2_gepa_proposals (
        proposal_id, run_id, candidate_id, parent_candidate_id, version, gate_status, gate_passed,
        promotable_pr_draft, execution_mode, promotability_tag, critical_scenario_regressions, observability,
        gate_reasons, requires_human_review, auto_deploy, allowed_slots, slot_diffs, complexity,
        dev_summary, val_summary, holdout_gate, calibration_status, markdown
      ) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13::jsonb,true,false,$14::jsonb,$15::jsonb,$16::jsonb,$17::jsonb,$18::jsonb,$19::jsonb,$20::jsonb,$21)
      on conflict (proposal_id) do update set
        gate_status = excluded.gate_status,
        gate_passed = excluded.gate_passed,
        promotable_pr_draft = excluded.promotable_pr_draft,
        execution_mode = excluded.execution_mode,
        promotability_tag = excluded.promotability_tag,
        critical_scenario_regressions = excluded.critical_scenario_regressions,
        observability = excluded.observability,
        gate_reasons = excluded.gate_reasons,
        requires_human_review = true,
        auto_deploy = false,
        allowed_slots = excluded.allowed_slots,
        slot_diffs = excluded.slot_diffs,
        complexity = excluded.complexity,
        dev_summary = excluded.dev_summary,
        val_summary = excluded.val_summary,
        holdout_gate = excluded.holdout_gate,
        calibration_status = excluded.calibration_status,
        markdown = excluded.markdown
      where lab_v2_gepa_proposals.run_id = excluded.run_id
        and lab_v2_gepa_proposals.candidate_id = excluded.candidate_id
        and lab_v2_gepa_proposals.parent_candidate_id is not distinct from excluded.parent_candidate_id
        and lab_v2_gepa_proposals.version = excluded.version
      returning *`,
      [
        proposal.proposal_id,
        proposal.run_id,
        proposal.candidate_id,
        normParent,
        proposal.version,
        proposal.gate_status,
        proposal.gate_passed,
        Boolean(proposal.promotable_pr_draft),
        proposal.execution_mode ?? 'stub_only',
        proposal.promotability_tag ?? 'non_promotable_stub_only',
        proposal.critical_scenario_regressions ?? null,
        json(proposal.observability ?? {}),
        json(proposal.gate_reasons),
        json(proposal.allowed_slots),
        json(proposal.slot_diffs),
        json(proposal.complexity),
        json(proposal.dev_summary),
        json(proposal.val_summary),
        json(cleanHoldout),
        json(proposal.calibration_status),
        proposal.markdown,
      ],
    );
    if (!upserted.length) {
      return { ok: false, error: 'Conflict: existing proposal_id does not match incoming metadata', status: 409 };
    }
    return {
      ok: true,
      proposal: mapGepaProposalRow(upserted[0]),
    };
  });
}

export async function saveTrajectoryExport(
  manifest: V2TrajectoryExportManifest,
  explicitExportId?: string,
): Promise<{ ok: true; export: V2TrajectoryExport } | { ok: false; error: string; status: number }> {
  const exportId = explicitExportId || `traj-${manifest.dataset_sha256.slice(0, 12)}`;
  const normSplits = [...new Set(manifest.source_splits)].sort() as ('dev' | 'val')[];
  const normManifest: V2TrajectoryExportManifest = {
    ...manifest,
    source_splits: normSplits,
    skipped_unpassed_count: manifest.skipped_unpassed_count ?? 0,
  };
  return withTransaction(async (tx) => {
    const [existing] = await tx<{
      dataset_version: string;
      dataset_sha256: string;
      source_splits: unknown;
    }>(
      `select dataset_version, dataset_sha256, source_splits from lab_v2_trajectory_exports where export_id = $1 for update`,
      [exportId],
    );
    if (existing) {
      const mismatches: string[] = [];
      if (existing.dataset_version !== normManifest.version) mismatches.push('dataset_version');
      if (existing.dataset_sha256 !== normManifest.dataset_sha256) mismatches.push('dataset_sha256');
      if (canonicalSplitList(existing.source_splits) !== canonicalSplitList(normSplits)) mismatches.push('source_splits');
      if (mismatches.length > 0) {
        return {
          ok: false,
          error: `Conflict: existing export_id has different ${mismatches.join(', ')}`,
          status: 409,
        };
      }
    }

    const upserted = await tx<Record<string, any>>(
      `insert into lab_v2_trajectory_exports (
        export_id, dataset_version, source, source_splits, record_count, skipped_unpassed_count,
        tool_call_count, tool_recovery_count, multiturn_count, supervised_messages,
        masked_messages, tool_messages_masked, loss_mask_compliant,
        pii_leak_count, internal_id_leak_count, holdout_leak_count, dataset_sha256, manifest
      ) values ($1,$2,'liolab_synthetic_sandbox',$3::jsonb,$4,$5,$6,$7,$8,$9,$10,$11,$12,0,0,0,$13,$14::jsonb)
      on conflict (export_id) do update set
        record_count = excluded.record_count,
        skipped_unpassed_count = excluded.skipped_unpassed_count,
        tool_call_count = excluded.tool_call_count,
        tool_recovery_count = excluded.tool_recovery_count,
        multiturn_count = excluded.multiturn_count,
        supervised_messages = excluded.supervised_messages,
        masked_messages = excluded.masked_messages,
        tool_messages_masked = excluded.tool_messages_masked,
        loss_mask_compliant = excluded.loss_mask_compliant,
        pii_leak_count = 0,
        internal_id_leak_count = 0,
        holdout_leak_count = 0,
        manifest = excluded.manifest
      where lab_v2_trajectory_exports.dataset_version = excluded.dataset_version
        and lab_v2_trajectory_exports.dataset_sha256 = excluded.dataset_sha256
        and lab_v2_trajectory_exports.source_splits = excluded.source_splits
      returning *`,
      [
        exportId,
        normManifest.version,
        json(normSplits),
        normManifest.record_count,
        normManifest.skipped_unpassed_count ?? 0,
        normManifest.tool_call_count,
        normManifest.tool_recovery_count,
        normManifest.multiturn_count,
        normManifest.supervised_messages,
        normManifest.masked_messages,
        normManifest.tool_messages_masked,
        normManifest.loss_mask_compliant,
        normManifest.dataset_sha256,
        json(normManifest),
      ],
    );
    if (!upserted.length) {
      return { ok: false, error: 'Conflict: existing export_id does not match incoming metadata', status: 409 };
    }
    return {
      ok: true,
      export: mapTrajectoryExportRow(upserted[0]),
    };
  });
}
