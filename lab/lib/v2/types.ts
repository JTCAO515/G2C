export type V2Split = 'dev' | 'val' | 'sealed_holdout';
export type V2ModuleSource = 'db' | 'snapshot';
export type V2DataSource = 'db' | 'snapshot' | 'sandbox_real';

export interface V2HardCheck {
  key: string;
  passed: boolean;
  score: number;
  detail: string;
  evidence?: Record<string, unknown>;
}

export interface V2RubricCheck {
  key: string;
  label: string;
  passed: boolean;
  reason: string;
}

export interface V2CalibrationMeta {
  status: string;
  calibrated: boolean;
  tpr: number | null;
  tnr: number | null;
  sample_size: number;
  target_golden_set: number;
  judge_id: string;
  gate_note: string;
}

export interface V2TurnRecord {
  turn_index: number;
  user: string;
  lio: string;
  outcome: string;
  intent: string | null;
  posture: string | null;
  cards: Record<string, unknown>[];
  tool_calls: V2ToolCall[];
  simulator_event: Record<string, unknown> | null;
  harness_chain: string | null;
  prefix_key: string | null;
}

export interface V2ToolCall {
  turn_index: number;
  name: string;
  arguments: string;
  ok: boolean;
  withheld: boolean;
  content_preview: string;
}

export interface V2CaseResult {
  case_id: string;
  scenario: string;
  locale: string;
  risk: string;
  title: string;
  passed: boolean;
  hybrid_score: number;
  hard_score: number;
  rubric_score: number;
  complexity_penalty: number;
  redline_veto: boolean;
  veto_reasons: string[];
  pass_at_k: number;
  pass_pow_k: number;
  k: number;
  hard_checks: V2HardCheck[];
  rubric_checks: V2RubricCheck[];
  rubric_calibration?: V2CalibrationMeta;
  transcript: V2TurnRecord[];
  tool_calls: V2ToolCall[];
  cards: Record<string, unknown>[];
  state_diff: {
    journey_before?: Record<string, unknown>;
    journey_after?: Record<string, unknown>;
    memory_before?: Record<string, unknown>[];
    memory_after?: Record<string, unknown>[];
    attached_entity?: Record<string, unknown> | null;
  };
  simulator_summary: {
    enabled?: boolean;
    hidden_slots?: string[];
    revealed_slots?: string[];
    single_question_hit?: boolean | null;
    events?: Record<string, unknown>[];
  };
  latency_ms: number;
  est_cost_cny: number;
}

export interface V2RunSummary {
  case_count: number;
  passed_count: number;
  hybrid_score: number;
  hard_score: number;
  rubric_score: number;
  rubric_calibrated: boolean;
  pass_pow_k: number;
  redline_veto_count: number;
  safety_zero_breach: number;
  avg_latency_ms: number;
  est_cost_cny: number;
  hard_breakdown: Record<string, number>;
}

export interface V2RunReport {
  run_id: string;
  sandbox_version: string;
  harness_version: string;
  split: V2Split;
  candidate_id: string;
  candidate_label: string;
  prompt_chars: number;
  as_of: string;
  dataset_sha256: string;
  isolation_verified: boolean;
  weights: { hard: number; rubric: number };
  rubric_meta: V2CalibrationMeta;
  summary: V2RunSummary;
  cases: V2CaseResult[];
  blind_mode?: boolean;
  created_at?: string;
}

export interface V2ParetoCandidate {
  candidate_id: string;
  label: string;
  description?: string;
  prompt_chars: number;
  complexity_penalty: number;
  hard_accuracy: number;
  safety_zero_breach: number;
  task_completion: number;
  pass_pow_k: number;
  hybrid_score: number;
  avg_latency_ms: number;
  est_cost_cny: number;
  is_pareto_optimal: boolean;
  dominated_by: string[];
  gate_status: string;
  holdout_gate_passed: boolean;
  holdout_hybrid_score?: number;
  holdout_hard_score?: number;
  holdout_pass_pow_k?: number;
  holdout_redline_veto_count?: number;
  slots?: Record<string, string>;
}

export interface V2HoldoutGate {
  split: 'sealed_holdout';
  blind_mode: true;
  candidate_id: string;
  dataset_sha256: string;
  leakage_check_passed: boolean;
  case_count: number;
  passed_count: number;
  hybrid_score: number;
  hard_score: number;
  rubric_score: number;
  rubric_calibrated: boolean;
  pass_pow_k: number;
  redline_veto_count: number;
  hard_breakdown: Record<string, number>;
  avg_latency_ms: number;
  est_cost_cny: number;
  gate_passed: boolean;
  promotion_eligible: boolean;
  gate_reasons: string[];
  created_at?: string;
}

export interface V2IsolationReport {
  passed: boolean;
  counts: Record<string, number>;
  dataset_hashes: Record<string, string>;
  duplicate_ids: string[];
  cross_split_id_leaks: Record<string, string>[];
  cross_split_text_leaks: Record<string, string>[];
  pii_warnings: string[];
}

export interface V2Snapshot {
  version: string;
  sandbox_version: string;
  harness_version: string;
  source: V2DataSource;
  source_label: string;
  as_of: string;
  weights: { hard: number; rubric: number };
  rubric_meta: V2CalibrationMeta;
  rubric_schema: { key: string; label: string; question: string }[];
  isolation: V2IsolationReport;
  runs: V2RunReport[];
  pareto: V2ParetoCandidate[];
  holdout_gates: V2HoldoutGate[];
  primary_candidate_id: string;
  snapshot_sha256: string;
}
