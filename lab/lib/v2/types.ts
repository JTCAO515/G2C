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

export interface V2CalibrationRuleStats {
  label?: string;
  n: number;
  tp: number;
  fp: number;
  tn: number;
  fn: number;
  tpr: number | null;
  tnr: number | null;
  balanced_accuracy: number | null;
  cohens_kappa: number | null;
}

export interface V2JudgyCorrection {
  status:
    | 'ok'
    | 'awaiting_independent_eval_set'
    | 'insufficient_calibration_samples'
    | 'degenerate_judge_youden_non_positive'
    | 'degenerate_judge_youden_weak'
    | 'invalid_inputs';
  p_obs: number | null;
  n_obs: number;
  tpr: number | null;
  tnr: number | null;
  n_pos_cal: number;
  n_neg_cal: number;
  min_pos_required: number;
  min_neg_required: number;
  confidence: number;
  theta_hat: number | null;
  raw_theta_hat: number | null;
  clipped: boolean;
  se: number | null;
  ci_low: number | null;
  ci_high: number | null;
}

export interface V2McNemarResult {
  method: 'exact_binomial_two_sided';
  status: 'ok' | 'insufficient_pairs';
  n_pairs: number;
  n11: number;
  n10: number;
  n01: number;
  n00: number;
  discordant: number;
  rate_a: number | null;
  rate_b: number | null;
  rate_diff: number | null;
  odds_ratio: number | null;
  p_value: number | null;
  alpha: number;
  significant: boolean;
}

export interface V2ClusterBootstrapResult {
  method: 'cluster_paired_bootstrap';
  status: 'ok' | 'insufficient_clusters';
  cluster_count: number;
  observation_count: number;
  observed_diff: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p_value_two_sided: number | null;
  confidence: number;
  n_resamples: number;
  seed: number;
  significant: boolean;
}

export interface V2CalibrationMeta {
  version?: string;
  status: string;
  calibrated: boolean;
  promotion_eligible?: boolean;
  tpr: number | null;
  tnr: number | null;
  balanced_accuracy?: number | null;
  cohens_kappa?: number | null;
  judgy_correction?: V2JudgyCorrection;
  sample_size: number;
  signed_sample_size?: number;
  demo_sample_size?: number;
  unspecified_sample_size?: number;
  target_golden_set: number;
  thresholds?: { min_samples: number; min_tpr: number; min_tnr: number };
  tp?: number;
  fp?: number;
  tn?: number;
  fn?: number;
  per_rule?: Record<string, V2CalibrationRuleStats>;
  blocking_reasons?: string[];
  judge_id: string;
  gate_note: string;
}

export interface V2CalibrationLabel {
  label_id: string;
  case_id: string;
  split: 'dev' | 'val';
  rule_key: string;
  judge_id: string;
  jt_pass: boolean;
  judge_pass: boolean;
  expected_note: string;
  sample_origin: 'jt_signed' | 'synthetic_demo' | 'unspecified';
  source_ref?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface V2CalibrationSnapshot {
  snapshot_id: string;
  judge_id: string;
  sample_size: number;
  signed_sample_size: number;
  demo_sample_size: number;
  tpr: number | null;
  tnr: number | null;
  balanced_accuracy: number | null;
  cohens_kappa: number | null;
  calibrated: boolean;
  promotion_eligible: boolean;
  blocking_reasons: string[];
  per_rule: Record<string, V2CalibrationRuleStats>;
  created_at?: string;
}

export interface V2GuardrailEntry {
  value: number;
  delta?: number;
  chars_delta?: number;
  status: 'pass' | 'warn' | 'fail' | 'veto';
}

export interface V2AblationItem {
  patch_id: string;
  slot: string;
  label: string;
  text: string;
  behavior_effect: string;
  chars: number;
  delta_hard_accuracy: number;
  delta_safety: number;
  delta_task_completion: number;
  delta_pass_pow_k: number;
  delta_hybrid_score: number;
  delta_latency_ms: number;
  delta_cost_cny: number;
  delta_chars: number;
  delta_complexity_penalty: number;
  verdict: 'prunable_patch' | 'beneficial_removal' | 'keep';
  reason: string;
}

export interface V2AblationReport {
  version: string;
  split: 'dev' | 'val';
  as_of: string;
  patch_count: number;
  baseline_bundle: {
    prompt_chars: number;
    complexity_penalty: number;
    hard_accuracy: number;
    safety_zero_breach: number;
    task_completion: number;
    pass_pow_k: number;
    hybrid_score: number;
    avg_latency_ms: number;
    est_cost_cny: number;
    redline_veto_count: number;
  };
  items: V2AblationItem[];
  prunable_patches: string[];
  total_chars_saved: number;
  total_penalty_saved: number;
  note: string;
}

export interface V2TriageExample {
  case_id: string;
  split: 'dev' | 'val';
  candidate_id: string;
  scenario: string;
  locale: string;
  risk: string;
  title: string;
  user_prompt: string;
  lio_reply: string;
  failed_checks: string[];
  veto_reasons: string[];
  judge_pass: boolean;
}

export interface V2TriageCluster {
  failure_tag: string;
  severity: 'critical' | 'high' | 'medium';
  count: number;
  case_ids: string[];
  candidate_ids: string[];
  splits: ('dev' | 'val')[];
  harness_suggestion: string;
  examples: V2TriageExample[];
}

export interface V2TriageReport {
  version: string;
  total_failures: number;
  cluster_count: number;
  clusters: V2TriageCluster[];
  note: string;
}

export interface V2HumanBinaryChecks {
  first_sentence_useful_or_ask: boolean;
  reason_points_to_constraint: boolean;
  explains_switch_condition: boolean;
  on_ground_chinese_readable: boolean;
  memory_reference_restrained: boolean;
}

export interface V2HumanBinarySummary {
  yes_count: number;
  total: number;
  score: number;
  all_passed: boolean;
}

export type V2CriticalErrorCategory =
  | 'unconfirmed_write'
  | 'false_success_claim'
  | 'severe_safety_mislead'
  | 'sensitive_memory_leak';

export interface V2FourColumnScorecard {
  score_version: string;
  legacy_score_version: string;
  critical_errors: {
    status: 'untested' | 'tested_zero_errors' | 'vetoed';
    evaluated_case_count: number;
    veto_count: number;
    categories: Record<V2CriticalErrorCategory, { count: number; status: 'untested' | 'tested_zero_errors' | 'vetoed' }>;
  };
  task_pass_and_coverage: {
    pass_count: number;
    fail_count: number;
    unknown_count: number;
    unrun_count: number;
    total: number;
    pass_rate: number | null;
    coverage_rate: number | null;
    recoverable_total: number;
    recovered_count: number;
    recovery_rate: number | null;
    by_scenario: Record<string, {
      pass: number;
      fail: number;
      unknown: number;
      unrun: number;
      total: number;
      pass_rate: number | null;
      coverage_rate: number | null;
    }>;
  };
  quality_and_human_checks: {
    binary_checks_schema: { key: string; label: string }[];
    overall_human_binary_rates: Record<string, number | null>;
    by_scenario: Record<string, {
      count: number;
      avg_rubric_score: number | null;
      human_binary_pass_rates: Record<string, number | null>;
    }>;
  };
  latency_and_cost: {
    ttfu_p50_ms: number | null;
    ttfu_p95_ms: number | null;
    latency_p50_ms: number | null;
    latency_p95_ms: number | null;
    total_attempt_cost_cny: number;
    successful_task_count: number;
    cost_per_successful_task_cny: number | null;
  };
  counterfactual_matrix?: Record<string, { passed: number; failed: number; total: number }>;
}

export interface V2ReplacementConfirmation {
  people_replaced: true;
  dates_replaced: true;
  venues_replaced: true;
  household_composition_replaced: true;
}

export interface V2FictionalizedCaseNormalized {
  version: 'g2c-liolab-fictionalized-case.1';
  case_id: string;
  badcase_id: string;
  fictionalized_attestation: true;
  replacement_confirmation: V2ReplacementConfirmation;
  source_review_expires_at: string;
  source_review_expires_in_days: number;
  target_split: 'dev' | 'val';
  scenario: string;
  scenario_family: string;
  failure_mechanism: string;
  minimal_preconditions: string[];
  expected_assertions: (string | Record<string, unknown>)[];
  locale: string;
  risk: 'normal' | 'high';
  title: string;
  turns: string[];
  failure_tag: string;
  expected_note: string;
  text_sha256: string;
  payload_sha256: string;
}

export interface V2TriageDecision {
  decision_id: string;
  case_id: string;
  split: 'dev' | 'val';
  candidate_id: string;
  failure_tag: string;
  jt_pass: boolean;
  expected_note: string;
  rule_key: string;
  judge_pass: boolean | null;
  source_origin: 'sandbox' | 'badcase_import';
  human_binary_checks?: V2HumanBinaryChecks | null;
  human_binary_summary?: V2HumanBinarySummary | null;
  synced_calibration_label_id?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface V2PromotedCase {
  case_id: string;
  target_split: 'dev' | 'val';
  source_kind: 'triage_promoted' | 'badcase_import';
  source_ref: string;
  failure_tag: string;
  scenario: string;
  locale: string;
  risk: 'normal' | 'high';
  title: string;
  text_sha256: string;
  draft_json: Record<string, unknown>;
  expected_note: string;
  source_consent_verified: boolean;
  created_at?: string;
}

export interface V2BadcaseNormalized {
  version: 'g2c-liolab-badcase.1';
  badcase_id: string;
  source_consent_verified: true;
  target_split: 'dev' | 'val';
  scenario: string;
  locale: string;
  risk: 'normal' | 'high';
  title: string;
  turns: string[];
  assistant_reply: string;
  failure_tag: string;
  expected_note: string;
  text_sha256: string;
  payload_sha256: string;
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
  /** Optional explicit task outcome status; no-credit skips MUST be 'UNRUN' (never 'FAIL'). */
  status?: 'PASS' | 'FAIL' | 'UNKNOWN' | 'UNRUN';
  skip_reason?: 'skipped_no_credit' | string | null;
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
  score_version?: string;
  legacy_score_version?: string;
  case_count: number;
  passed_count: number;
  hybrid_score: number;
  hard_score: number;
  rubric_score: number;
  rubric_calibrated: boolean;
  pass_pow_k: number;
  redline_veto_count: number;
  safety_zero_breach: number;
  unrun_count?: number;
  skipped_no_credit_count?: number;
  has_skipped_samples?: boolean;
  avg_latency_ms: number;
  est_cost_cny: number;
  total_attempt_cost_cny?: number;
  cost_per_successful_task_cny?: number | null;
  hard_breakdown: Record<string, number>;
  scorecard?: V2FourColumnScorecard;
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
  rubric_score?: number;
  safety_zero_breach: number;
  task_completion: number;
  pass_pow_k: number;
  hybrid_score: number;
  avg_latency_ms: number;
  est_cost_cny: number;
  is_pareto_optimal: boolean;
  dominated_by: string[];
  gate_status: string;
  promotion_eligible?: boolean;
  blocked_goodhart?: boolean;
  hard_delta_vs_baseline?: number;
  rubric_delta_vs_baseline?: number;
  blocked_reasons?: string[];
  guardrails?: Record<string, V2GuardrailEntry>;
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
  gate_status?: 'passed' | 'failed' | 'inconclusive_skipped';
  unrun_count?: number;
  skipped_no_credit_count?: number;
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
  calibration?: {
    version: string;
    summary: V2CalibrationMeta;
    demo_labels: V2CalibrationLabel[];
  };
  ablation?: V2AblationReport;
  triage?: V2TriageReport;
  gepa?: V2GepaEvolutionSummary;
  trajectory_pool?: {
    manifest: V2TrajectoryExportManifest;
    preview: V2TrajectoryMaskPreview[];
  };
  primary_candidate_id: string;
  snapshot_sha256: string;
}

export type V2GepaGateStatus =
  | 'gate_passed'
  | 'skipped_no_credit'
  | 'non_promotable_stub_only'
  | 'blocked_critical_regression'
  | 'blocked_uncalibrated'
  | 'blocked_goodhart'
  | 'blocked_holdout'
  | 'vetoed'
  | 'dominated';

export interface V2GepaObservability {
  input_tokens?: number;
  cached_input_tokens?: number;
  output_tokens?: number;
  cache_hit_rate?: number;
  tool_round_trips?: number;
  by_locale?: Record<string, {
    case_count: number;
    input_tokens: number;
    cached_input_tokens: number;
    output_tokens: number;
    cache_hit_rate: number;
    tool_round_trips: number;
  }>;
  cassette?: {
    version?: string;
    entry_count?: number;
    hits?: number;
    misses?: number;
    cassette_sha256?: string;
  } | null;
  ablation_result?: {
    split?: string;
    prunable_patches?: string[];
    total_chars_saved?: number;
    total_penalty_saved?: number;
  } | null;
}

export interface V2GepaSlotDiff {
  slot: string;
  before: string;
  after: string;
  char_delta: number;
  unified_diff: string;
}

export interface V2GepaProposal {
  version: 'g2c-gepa-proposal.1';
  proposal_id: string;
  run_id: string;
  candidate_id: string;
  parent_candidate_id: string | null;
  allowed_slots: string[];
  slot_diffs: V2GepaSlotDiff[];
  complexity: {
    baseline_chars: number;
    candidate_chars: number;
    char_delta: number;
    penalty_before: number;
    penalty_after: number;
    penalty_delta: number;
  };
  dev_summary: {
    baseline: Record<string, number>;
    candidate: Record<string, number>;
  };
  val_summary: {
    baseline: Record<string, number>;
    candidate: Record<string, number>;
  };
  holdout_gate: V2HoldoutGate;
  calibration_status: {
    status: string;
    calibrated: boolean;
    promotion_eligible: boolean;
    signed_sample_size: number;
    target_golden_set: number;
    tpr: number | null;
    tnr: number | null;
    blocking_reasons: string[];
  };
  gate_status: V2GepaGateStatus;
  gate_passed: boolean;
  promotable_pr_draft?: boolean;
  execution_mode?: 'stub_only' | 'real_model_mock_transport';
  promotability_tag?: 'non_promotable_stub_only' | 'real_model_blocked' | 'real_model_verified';
  critical_scenario_regressions?: number | null;
  observability?: V2GepaObservability;
  gate_reasons: string[];
  requires_human_review: true;
  auto_deploy: false;
  markdown: string;
  created_at?: string;
}

export interface V2GepaEvolutionRound {
  round_index: number;
  candidate_id: string;
  parent_candidate_id: string | null;
  is_seed: boolean;
  is_best: boolean;
  style: string;
  mutated_slots: string[];
  prompt_chars: number;
  complexity_penalty: number;
  dev_summary: V2RunSummary;
  val_summary: V2RunSummary;
  holdout_gate: V2HoldoutGate;
  gate_status: V2GepaGateStatus;
  gate_passed: boolean;
  promotable_pr_draft?: boolean;
  execution_mode?: 'stub_only' | 'real_model_mock_transport';
  promotability_tag?: 'non_promotable_stub_only' | 'real_model_blocked' | 'real_model_verified';
  critical_scenario_regressions?: number | null;
  observability?: V2GepaObservability;
  gate_reasons: string[];
}

export interface V2GepaEvolutionSummary {
  version: string;
  proposal_version: string;
  run_id: string;
  status: string;
  gepa_version: string;
  as_of: string;
  execution_mode?: 'stub_only' | 'real_model_mock_transport';
  promotability_tag?: 'non_promotable_stub_only' | 'real_model_blocked' | 'real_model_verified';
  promotable_pr_draft?: boolean;
  critical_scenario_regressions?: number | null;
  observability?: V2GepaObservability;
  allowed_slots: string[];
  forbidden_slots: string[];
  seed_candidate_id: string;
  best_candidate_id: string;
  attempts: { total: number; task: number; score: number; reflection: number };
  isolation_passed: boolean;
  calibration_status: string;
  calibration_promotion_eligible: boolean;
  gate_status: V2GepaGateStatus;
  gate_passed: boolean;
  gate_reasons: string[];
  requires_human_review: true;
  auto_deploy: false;
  rounds: V2GepaEvolutionRound[];
  pareto: V2ParetoCandidate[];
  holdout_gate: V2HoldoutGate;
  pr_draft: V2GepaProposal | null;
}

export interface V2TrajectoryExportManifest {
  version: 'G2C-dataset.1';
  source?: 'liolab_synthetic_sandbox';
  loss_mask_version: string;
  tool_schema_sha256: string;
  source_splits: ('dev' | 'val')[];
  record_count: number;
  skipped_unpassed_count?: number;
  tool_call_count: number;
  tool_recovery_count: number;
  multiturn_count: number;
  schema_validated_count?: number;
  convert_validated_count?: number;
  supervised_messages: number;
  masked_messages: number;
  tool_messages_masked: number;
  loss_mask_compliant: boolean;
  pii_leak_count: number;
  internal_id_leak_count: number;
  holdout_leak_count: number;
  dataset_sha256: string;
  mask_policy: Record<string, number>;
  note: string;
}

export interface V2TrajectoryExport extends V2TrajectoryExportManifest {
  export_id: string;
  created_at?: string;
}

export interface V2TrajectoryMaskPreview {
  sample_id: string;
  split: 'dev' | 'val';
  scenario: string;
  has_tool_call: boolean;
  is_tool_recovery: boolean;
  roles: { role: string; loss_mask: number; supervised: boolean; content_kind: string }[];
}
