// Pure LioLab 2.0 validation, holdout blind-wall stripping, and Pareto dominance helpers.
import type { V2HoldoutGate, V2IsolationReport, V2ParetoCandidate, V2RunReport } from './types';

export const HARD_CHECK_LABELS: Record<string, string> = {
  tool_trajectory: '工具轨迹',
  groundedness: '事实出处 / 过期降级',
  state_assertion: 'Journey / 4D 记忆终态',
  card_assertion: '卡片合规（cards.check）',
  counterfactual_flip: '反事实翻转',
  pass_pow_k: 'pass^k 一致率',
};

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
  const reasons = Array.isArray(gate.gate_reasons)
    ? gate.gate_reasons.filter((x): x is string => typeof x === 'string')
    : [];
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
    gate_passed: gate.gate_passed === true,
    promotion_eligible: gate.promotion_eligible === true,
    gate_reasons: reasons,
    ...(typeof gate.created_at === 'string' ? { created_at: gate.created_at } : {}),
  };
}

/** Reject or sanitize any run payload before storage: sealed_holdout runs may NEVER carry cases. */
export function sanitizeRunForStorage(run: V2RunReport): V2RunReport {
  if (run.split === 'sealed_holdout') {
    return {
      ...run,
      blind_mode: true,
      cases: [],
    };
  }
  return run;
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

export function validateImportRunPayload(body: unknown): { ok: true; run: V2RunReport } | { ok: false; error: string } {
  if (!body || typeof body !== 'object') return { ok: false, error: 'Payload must be a JSON object' };
  const raw = body as Record<string, unknown>;
  const split = raw.split;
  if (split !== 'dev' && split !== 'val' && split !== 'sealed_holdout') {
    return { ok: false, error: 'split must be dev, val, or sealed_holdout' };
  }
  if (typeof raw.run_id !== 'string' || !raw.run_id.trim() || raw.run_id.length > 120) {
    return { ok: false, error: 'run_id is required' };
  }
  if (typeof raw.candidate_id !== 'string' || !raw.candidate_id.trim()) {
    return { ok: false, error: 'candidate_id is required' };
  }
  if (typeof raw.dataset_sha256 !== 'string' || raw.dataset_sha256.length < 16) {
    return { ok: false, error: 'dataset_sha256 is required' };
  }
  if (!raw.summary || typeof raw.summary !== 'object') {
    return { ok: false, error: 'summary object is required' };
  }
  if (split === 'sealed_holdout' && Array.isArray(raw.cases) && raw.cases.length > 0) {
    return { ok: false, error: 'sealed_holdout imports must never include per-case prompts or errors' };
  }
  return { ok: true, run: sanitizeRunForStorage(raw as unknown as V2RunReport) };
}

export function formatSourceBadge(source: 'db' | 'snapshot' | 'sandbox_real'): { label: string; tone: 'good' | 'accent' | 'warn' } {
  if (source === 'db') return { label: '数据库实绩 · lio_lab', tone: 'good' };
  if (source === 'sandbox_real') return { label: '实时沙盒回放 · Layer 0', tone: 'accent' };
  return { label: '确定性离线快照 · 真实 lio_harness 回放', tone: 'warn' };
}
