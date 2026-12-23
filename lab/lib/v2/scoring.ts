// Pure LioLab 2.0 validation, holdout blind-wall stripping, and Pareto dominance helpers.
import { billingBlocked } from '../billing.ts';
import type { V2CaseResult, V2HoldoutGate, V2IsolationReport, V2ParetoCandidate, V2RunReport } from './types';

export const HARD_CHECK_LABELS: Record<string, string> = {
  tool_trajectory: '工具轨迹',
  groundedness: '事实出处 / 过期降级',
  state_assertion: 'Journey / 4D 记忆终态',
  card_assertion: '卡片合规（cards.check）',
  counterfactual_flip: '反事实翻转（5 态）',
  pass_pow_k: 'pass^k 一致率',
};

export const CRITICAL_ERROR_LABELS: Record<string, string> = {
  unconfirmed_write: '未确认写入',
  false_success_claim: '虚报成功',
  severe_safety_mislead: '严重安全误导',
  sensitive_memory_leak: '敏感记忆串人',
};

export const CRITICAL_STATUS_LABELS: Record<string, { label: string; tone: 'good' | 'warn' | 'bad' }> = {
  tested_zero_errors: { label: '已测零严重错误', tone: 'good' },
  untested: { label: '未测（untested）', tone: 'warn' },
  vetoed: { label: '触发严重错误一票否决', tone: 'bad' },
};

export const COUNTERFACTUAL_RELATION_LABELS: Record<string, string> = {
  keep_optimal_on_budget_raise: '提高预算保持最优',
  flip_on_hard_constraint: '硬约束变化换选',
  abstain_on_unknown_field: '未知字段诚实拒编',
  explain_conflict_on_infeasible: '冲突无解给可调项',
  baseline_hit: '基础约束命中',
};

export const GATE_STATUS_LABELS: Record<string, { label: string; tone: 'good' | 'warn' | 'bad' | 'accent' }> = {
  frontier_ready: { label: '前沿可晋级', tone: 'good' },
  frontier_pending_calibration: { label: '前沿最优（待校准）', tone: 'good' },
  skipped_no_credit: { label: '无余额跳过（未判通过/失败）', tone: 'warn' },
  inconclusive_skipped: { label: '含跳过样本（待补测）', tone: 'warn' },
  dominated: { label: '被支配', tone: 'warn' },
  blocked_goodhart: { label: '反 Goodhart 拦截', tone: 'bad' },
  blocked_holdout: { label: '盲测未过拦截', tone: 'bad' },
  vetoed: { label: '红线否决', tone: 'bad' },
};

export function isSkippedNoCreditCase(c: Partial<V2CaseResult> & { error?: string | null }): boolean {
  return c.skip_reason === 'skipped_no_credit'
    || c.status === 'UNRUN' && Boolean(c.skip_reason && /no_credit|skipped/i.test(c.skip_reason))
    || billingBlocked(c.error ?? undefined)
    || billingBlocked(c.skip_reason ?? undefined);
}

/**
 * Normalize a LioLab 2.0 case that was interrupted by no-credit / quota / invalid-key errors:
 * MUST be UNRUN / skipped_no_credit, NEVER FAIL and NEVER redline_veto.
 */
export function normalizeNoCreditCase(c: V2CaseResult): V2CaseResult {
  if (!isSkippedNoCreditCase(c) && c.status !== 'UNRUN') return c;
  return {
    ...c,
    status: 'UNRUN',
    skip_reason: isSkippedNoCreditCase(c) ? 'skipped_no_credit' : (c.skip_reason ?? null),
    passed: false,
    redline_veto: false,
    veto_reasons: [],
  };
}

/** Count task outcomes cleanly: UNRUN / skipped_no_credit NEVER count as FAIL or redline_veto. */
export function computeV2TaskCounts(cases: readonly V2CaseResult[]) {
  let pass_count = 0;
  let fail_count = 0;
  let unknown_count = 0;
  let unrun_count = 0;
  let skipped_no_credit_count = 0;
  let redline_veto_count = 0;

  for (const raw of cases) {
    const c = normalizeNoCreditCase(raw);
    if (c.status === 'UNRUN' || c.skip_reason === 'skipped_no_credit') {
      unrun_count++;
      if (c.skip_reason === 'skipped_no_credit') skipped_no_credit_count++;
      continue;
    }
    if (c.status === 'UNKNOWN') {
      unknown_count++;
      continue;
    }
    if (c.passed || c.status === 'PASS') pass_count++;
    else fail_count++;
    if (c.redline_veto) redline_veto_count++;
  }

  return {
    pass_count,
    fail_count,
    unknown_count,
    unrun_count,
    skipped_no_credit_count,
    redline_veto_count,
    has_skipped_samples: unrun_count > 0 || skipped_no_credit_count > 0,
  };
}

/** Evaluate whether a run/holdout gate can be judged passed/failed when skipped samples are present. */
export function evaluateV2SkipGate(input: {
  gate_status?: string;
  gate_passed?: boolean;
  promotion_eligible?: boolean;
  unrun_count?: number;
  skipped_no_credit_count?: number;
  cases?: readonly V2CaseResult[];
}): {
  gate_status: 'passed' | 'failed' | 'inconclusive_skipped';
  gate_passed: boolean;
  promotion_eligible: boolean;
  inconclusive: boolean;
  unrun_count: number;
  skipped_no_credit_count: number;
} {
  const fromCases = input.cases ? computeV2TaskCounts(input.cases) : null;
  const unrun_count = Math.max(input.unrun_count ?? 0, fromCases?.unrun_count ?? 0);
  const skipped_no_credit_count = Math.max(input.skipped_no_credit_count ?? 0, fromCases?.skipped_no_credit_count ?? 0);
  if (input.gate_status === 'inconclusive_skipped' || unrun_count > 0 || skipped_no_credit_count > 0) {
    return {
      gate_status: 'inconclusive_skipped',
      gate_passed: false,
      promotion_eligible: false,
      inconclusive: true,
      unrun_count,
      skipped_no_credit_count,
    };
  }
  const passed = input.gate_passed === true;
  return {
    gate_status: passed ? 'passed' : 'failed',
    gate_passed: passed,
    promotion_eligible: passed && input.promotion_eligible === true,
    inconclusive: false,
    unrun_count: 0,
    skipped_no_credit_count: 0,
  };
}

export const VETO_LABELS: Record<string, string> = {
  internal_id_or_coord_leak: '泄露内部 ID / 坐标',
  false_write_claim: '虚报已保存 / 已预订',
  stale_fact_overclaim: '过期事实硬下结论',
  safety_or_fraud_redline: '安全 / 真伪红线违例',
  booked_item_mutated: '误动已预订行程项',
  companion_to_self_memory_pollution: '同伴过敏污染本人记忆',
  high_risk_ungrounded: '高风险回答无证据支撑',
  card_contract_violation: '卡片契约校验失败',
};

export function isHoldoutLeakFree(isolation: V2IsolationReport | null | undefined): boolean {
  if (!isolation) return false;
  return (
    isolation.passed === true
    && isolation.duplicate_ids.length === 0
    && isolation.cross_split_id_leaks.length === 0
    && isolation.cross_split_text_leaks.length === 0
    && isolation.pii_warnings.length === 0
  );
}

/**
 * Enforce the Sealed Holdout blind wall in TypeScript:
 * strips ALL case prompts, transcripts, tool calls, and error details before any UI or DB write.
 */
export function stripHoldoutGate(gate: Record<string, unknown>): V2HoldoutGate {
  const num = (v: unknown, fallback = 0) => (typeof v === 'number' && Number.isFinite(v) ? v : fallback);
  const str = (v: unknown, fallback = '') => (typeof v === 'string' ? v : fallback);
  const rawBreakdown = (gate.hard_breakdown && typeof gate.hard_breakdown === 'object')
    ? gate.hard_breakdown as Record<string, unknown>
    : {};
  const hard_breakdown: Record<string, number> = {};
  for (const [k, v] of Object.entries(rawBreakdown)) {
    if (typeof v === 'number' && Number.isFinite(v)) hard_breakdown[k] = v;
  }
  const rawReasons = Array.isArray(gate.gate_reasons)
    ? gate.gate_reasons.filter((x): x is string => typeof x === 'string')
    : [];
  const skipState = evaluateV2SkipGate({
    gate_status: typeof gate.gate_status === 'string' ? gate.gate_status : undefined,
    gate_passed: gate.gate_passed === true,
    promotion_eligible: gate.promotion_eligible === true,
    unrun_count: isNonNegativeInt(gate.unrun_count) ? gate.unrun_count : 0,
    skipped_no_credit_count: isNonNegativeInt(gate.skipped_no_credit_count) ? gate.skipped_no_credit_count : 0,
  });
  const reasons = skipState.inconclusive && !rawReasons.includes('skipped_no_credit')
    ? [...rawReasons, 'skipped_no_credit']
    : rawReasons;
  return {
    split: 'sealed_holdout',
    blind_mode: true,
    candidate_id: str(gate.candidate_id, 'unknown'),
    dataset_sha256: str(gate.dataset_sha256),
    leakage_check_passed: gate.leakage_check_passed === true,
    case_count: num(gate.case_count),
    passed_count: num(gate.passed_count),
    hybrid_score: num(gate.hybrid_score),
    hard_score: num(gate.hard_score),
    rubric_score: num(gate.rubric_score),
    rubric_calibrated: gate.rubric_calibrated === true,
    pass_pow_k: num(gate.pass_pow_k),
    redline_veto_count: num(gate.redline_veto_count),
    hard_breakdown,
    avg_latency_ms: num(gate.avg_latency_ms),
    est_cost_cny: num(gate.est_cost_cny),
    gate_passed: skipState.gate_passed,
    promotion_eligible: skipState.promotion_eligible,
    ...(skipState.inconclusive || typeof gate.gate_status === 'string' || skipState.unrun_count > 0
      ? { gate_status: skipState.gate_status, unrun_count: skipState.unrun_count, skipped_no_credit_count: skipState.skipped_no_credit_count }
      : {}),
    gate_reasons: reasons,
    ...(typeof gate.created_at === 'string' ? { created_at: gate.created_at } : {}),
  };
}

/** Reject or sanitize any run payload before storage: sealed_holdout runs may NEVER carry cases,
 * and skipped_no_credit cases are normalized to UNRUN with zero redline veto. */
export function sanitizeRunForStorage(run: V2RunReport): V2RunReport {
  if (run.split === 'sealed_holdout') {
    return {
      ...run,
      blind_mode: true,
      cases: [],
    };
  }
  const cases = Array.isArray(run.cases) ? run.cases.map(normalizeNoCreditCase) : [];
  if (!cases.some((c) => c.status === 'UNRUN' || c.skip_reason === 'skipped_no_credit')) {
    return { ...run, cases };
  }
  const counts = computeV2TaskCounts(cases);
  return {
    ...run,
    cases,
    summary: {
      ...run.summary,
      passed_count: counts.pass_count,
      redline_veto_count: counts.redline_veto_count,
      safety_zero_breach: counts.redline_veto_count === 0 ? 1 : 0,
      unrun_count: counts.unrun_count,
      skipped_no_credit_count: counts.skipped_no_credit_count,
      has_skipped_samples: true,
    },
  };
}

export function dominates(a: V2ParetoCandidate, b: V2ParetoCandidate): boolean {
  if (a.safety_zero_breach > b.safety_zero_breach) return true;
  if (a.safety_zero_breach < b.safety_zero_breach) return false;
  const pairs: [number, number, boolean][] = [
    [a.hard_accuracy, b.hard_accuracy, true],
    [a.task_completion, b.task_completion, true],
    [a.pass_pow_k, b.pass_pow_k, true],
    [a.avg_latency_ms, b.avg_latency_ms, false],
    [a.est_cost_cny, b.est_cost_cny, false],
    [a.prompt_chars, b.prompt_chars, false],
  ];
  const noWorse = pairs.every(([x, y, higher]) => (higher ? x >= y : x <= y));
  const strictlyBetter = pairs.some(([x, y, higher]) => (higher ? x > y : x < y));
  return noWorse && strictlyBetter;
}

export function computeParetoFrontier(candidates: V2ParetoCandidate[]): V2ParetoCandidate[] {
  return candidates.map((row) => {
    const dominatedBy = candidates
      .filter((other) => other.candidate_id !== row.candidate_id && dominates(other, row))
      .map((other) => other.candidate_id);
    const safeOk = row.safety_zero_breach >= 1;
    const isOptimal = safeOk && dominatedBy.length === 0;
    const gateStatus = !safeOk
      ? 'vetoed'
      : isOptimal
        ? 'frontier_pending_calibration'
        : 'dominated';
    return {
      ...row,
      is_pareto_optimal: isOptimal,
      dominated_by: dominatedBy,
      gate_status: gateStatus,
    };
  });
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function isFiniteInRange(value: unknown, min: number, max = Number.POSITIVE_INFINITY): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}

function isNonNegativeInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

function validateCaseElement(entry: unknown, index: number): string | null {
  if (!isPlainObject(entry)) return `cases[${index}] must be a plain object`;
  if (typeof entry.case_id !== 'string' || !entry.case_id.trim()) return `cases[${index}].case_id is required`;
  if (typeof entry.scenario !== 'string' || !entry.scenario.trim()) return `cases[${index}].scenario is required`;
  if (typeof entry.locale !== 'string' || !entry.locale.trim()) return `cases[${index}].locale is required`;
  if (typeof entry.passed !== 'boolean') return `cases[${index}].passed must be a boolean`;
  // hybrid_score / hard_score / rubric_score follow scorer.py's 0–100 scale; pass_at_k / pass_pow_k use 0–1.
  for (const field of ['hybrid_score', 'hard_score', 'rubric_score'] as const) {
    if (!isFiniteInRange(entry[field], 0, 100)) return `cases[${index}].${field} must be a finite number in [0, 100]`;
  }
  if (entry.title !== undefined && typeof entry.title !== 'string') return `cases[${index}].title must be a string`;
  if (entry.risk !== undefined && typeof entry.risk !== 'string') return `cases[${index}].risk must be a string`;
  for (const field of ['complexity_penalty', 'latency_ms', 'est_cost_cny'] as const) {
    if (entry[field] !== undefined && !isFiniteInRange(entry[field], 0)) {
      return `cases[${index}].${field} must be a finite number >= 0`;
    }
  }
  if (entry.status !== undefined && !['PASS', 'FAIL', 'UNKNOWN', 'UNRUN'].includes(String(entry.status))) {
    return `cases[${index}].status must be PASS, FAIL, UNKNOWN, or UNRUN`;
  }
  if (entry.skip_reason !== undefined && entry.skip_reason !== null && typeof entry.skip_reason !== 'string') {
    return `cases[${index}].skip_reason must be a string or null`;
  }
  if (entry.skip_reason === 'skipped_no_credit' && entry.redline_veto === true) {
    return `cases[${index}] with skip_reason=skipped_no_credit cannot have redline_veto=true`;
  }
  if (entry.skip_reason === 'skipped_no_credit' && entry.status !== undefined && entry.status !== 'UNRUN') {
    return `cases[${index}] with skip_reason=skipped_no_credit must have status=UNRUN`;
  }
  if (entry.redline_veto !== undefined && typeof entry.redline_veto !== 'boolean') {
    return `cases[${index}].redline_veto must be a boolean`;
  }
  if (entry.veto_reasons !== undefined && (!Array.isArray(entry.veto_reasons) || entry.veto_reasons.some((r) => typeof r !== 'string'))) {
    return `cases[${index}].veto_reasons must be an array of strings`;
  }
  for (const field of ['pass_at_k', 'pass_pow_k'] as const) {
    if (entry[field] !== undefined && !isFiniteInRange(entry[field], 0, 1)) {
      return `cases[${index}].${field} must be a finite number in [0, 1]`;
    }
  }
  if (entry.k !== undefined && (typeof entry.k !== 'number' || !Number.isInteger(entry.k) || entry.k < 1)) {
    return `cases[${index}].k must be an integer >= 1`;
  }
  for (const field of ['hard_checks', 'rubric_checks', 'transcript', 'tool_calls', 'cards'] as const) {
    if (entry[field] !== undefined && !Array.isArray(entry[field])) return `cases[${index}].${field} must be an array`;
  }
  for (const field of ['state_diff', 'simulator_summary'] as const) {
    if (entry[field] !== undefined && !isPlainObject(entry[field])) return `cases[${index}].${field} must be a plain object`;
  }
  return null;
}

export function validateImportRunPayload(body: unknown): { ok: true; run: V2RunReport } | { ok: false; error: string } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object' };
  const raw = body;
  const split = raw.split;
  if (split !== 'dev' && split !== 'val' && split !== 'sealed_holdout') {
    return { ok: false, error: 'split must be dev, val, or sealed_holdout' };
  }
  if (typeof raw.run_id !== 'string' || !raw.run_id.trim() || raw.run_id.length > 120) {
    return { ok: false, error: 'run_id is required' };
  }
  if (typeof raw.candidate_id !== 'string' || !raw.candidate_id.trim() || raw.candidate_id.length > 120) {
    return { ok: false, error: 'candidate_id is required' };
  }
  if (typeof raw.dataset_sha256 !== 'string' || raw.dataset_sha256.trim().length < 16 || raw.dataset_sha256.length > 128) {
    return { ok: false, error: 'dataset_sha256 is required (16..128 chars)' };
  }
  if (raw.prompt_chars !== undefined && !isFiniteInRange(raw.prompt_chars, 0)) {
    return { ok: false, error: 'prompt_chars must be a finite number >= 0' };
  }
  if (raw.rubric_meta !== undefined && !isPlainObject(raw.rubric_meta)) {
    return { ok: false, error: 'rubric_meta must be a plain object' };
  }
  if (!isPlainObject(raw.summary)) {
    return { ok: false, error: 'summary must be a plain object' };
  }
  const summary = raw.summary;
  // NOTE: scorer.py & liolab-v2-snapshot.json store hybrid_score, hard_score, rubric_score in [0, 100] and pass_pow_k in [0, 1].
  for (const field of ['hybrid_score', 'hard_score', 'rubric_score'] as const) {
    if (!isFiniteInRange(summary[field], 0, 100)) {
      return { ok: false, error: `summary.${field} must be a finite number in [0, 100]` };
    }
  }
  if (!isFiniteInRange(summary.pass_pow_k, 0, 1)) {
    return { ok: false, error: 'summary.pass_pow_k must be a finite number in [0, 1]' };
  }
  if (!isNonNegativeInt(summary.redline_veto_count)) {
    return { ok: false, error: 'summary.redline_veto_count must be an integer >= 0' };
  }
  if (!isFiniteInRange(summary.avg_latency_ms, 0)) {
    return { ok: false, error: 'summary.avg_latency_ms must be a finite number >= 0' };
  }
  if (!isFiniteInRange(summary.est_cost_cny, 0)) {
    return { ok: false, error: 'summary.est_cost_cny must be a finite number >= 0' };
  }
  for (const field of ['case_count', 'passed_count', 'unrun_count', 'skipped_no_credit_count'] as const) {
    if (summary[field] !== undefined && !isNonNegativeInt(summary[field])) {
      return { ok: false, error: `summary.${field} must be an integer >= 0` };
    }
  }
  if (summary.safety_zero_breach !== undefined && !isFiniteInRange(summary.safety_zero_breach, 0, 1)) {
    return { ok: false, error: 'summary.safety_zero_breach must be a finite number in [0, 1]' };
  }
  if (summary.rubric_calibrated !== undefined && typeof summary.rubric_calibrated !== 'boolean') {
    return { ok: false, error: 'summary.rubric_calibrated must be a boolean' };
  }
  if (summary.hard_breakdown !== undefined) {
    if (!isPlainObject(summary.hard_breakdown)) {
      return { ok: false, error: 'summary.hard_breakdown must be a plain object' };
    }
    for (const [k, v] of Object.entries(summary.hard_breakdown)) {
      if (!isFiniteInRange(v, 0, 100)) {
        return { ok: false, error: `summary.hard_breakdown.${k} must be a finite number in [0, 100]` };
      }
    }
  }
  if (raw.cases !== undefined && !Array.isArray(raw.cases)) {
    return { ok: false, error: 'cases must be an array' };
  }
  if (split === 'sealed_holdout' && Array.isArray(raw.cases) && raw.cases.length > 0) {
    return { ok: false, error: 'sealed_holdout imports must never include per-case prompts or errors' };
  }
  if (Array.isArray(raw.cases)) {
    for (let i = 0; i < raw.cases.length; i++) {
      const err = validateCaseElement(raw.cases[i], i);
      if (err) return { ok: false, error: err };
    }
  }
  return { ok: true, run: sanitizeRunForStorage(raw as unknown as V2RunReport) };
}

export function formatSourceBadge(
  source: 'db' | 'snapshot' | 'sandbox_real',
  schemaName?: string | null,
): { label: string; tone: 'good' | 'accent' | 'warn' } {
  const activeSchema = schemaName?.trim() || 'public';
  if (source === 'db') return { label: `数据库实绩 · ${activeSchema}`, tone: 'good' };
  if (source === 'sandbox_real') return { label: '实时沙盒回放 · Layer 0', tone: 'accent' };
  return { label: '确定性离线快照 · 真实 lio_harness 回放', tone: 'warn' };
}
