// One SQL entry for both places the lab runs: standard PostgreSQL / Supabase Pooler on Vercel (DATABASE_URL via pg)
// and an embedded PGlite database on a laptop (lab/.data/pglite). Values that are objects go in as JSON text with ::jsonb.
import { createHash, randomUUID } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import type { Pool, PoolConfig } from 'pg';
import snapshot from '../data/repo-snapshot.json';
import {
  DEFAULT_CONTESTANTS, DEFAULT_SETTINGS, LIVE_ID, LIVE_LABEL, OLD_LIVE_ID, OLD_LIVE_LABEL, PRODUCTION_DEPTH, PRODUCTION_MODEL, type Settings,
} from './config';
import { trialSeeds } from './trials';
import { rescoreRedLine } from './redline-rescore';
import { ANSWER_MODELS, AUTHOR_MODELS, CLAUDE_OPUS, COMPARISON_MIN_JUDGES, DEEPSEEK_FLASH, EVALUATOR_POLICY, GPT_ASTRA, JUDGE_MODELS, QWEN_MAX, canAuthor } from './model-policy';

type Row = Record<string, any>;
type Runner = (text: string, params?: unknown[]) => Promise<Row[]>;

const SCHEMA = [
  `create table if not exists questions (
    id text primary key, subject text not null default 'dialogue', source text not null, author text not null,
    locale text not null, scenario text not null, turns jsonb not null, checks jsonb not null default '{}',
    why text, origin text, reference_answer text, priority int not null default 0,
    status text not null default 'active', runs int not null default 0, avg_score double precision,
    created_at timestamptz not null default now())`,
  `create table if not exists prompts (
    id text primary key, parent_id text, text_zh text not null, text_en text not null, author text not null,
    rationale text, changes jsonb, created_at timestamptz not null default now())`,
  `create table if not exists contestants (
    id text primary key, label text not null, model text not null, thinking boolean not null default false,
    prompt_id text not null, grp text not null, generation int not null default 0, parent_id text,
    enabled boolean not null default true, protected boolean not null default false,
    recommended boolean not null default false, created_at timestamptz not null default now())`,
  `create table if not exists rounds (
    id text primary key, question_id text not null, status text not null, disagreement double precision,
    needs_review boolean not null default false, review_reason text, reviewed boolean not null default false,
    error text, created_at timestamptz not null default now())`,
  // Rows from a deployment predating per-round provenance cannot be attributed to a provider.
  `alter table rounds add column if not exists data_mode text not null default 'unknown'
     check (data_mode in ('fake', 'real', 'unknown'))`,
  `create table if not exists answers (
    id text primary key, round_id text not null, contestant_id text not null, prompt_id text,
    blind_label text not null, transcript jsonb not null, final_text text, error text, latency_ms int,
    input_tokens int, output_tokens int, rule_checks jsonb, rule_rate double precision,
    jury_score double precision, composite double precision, wins int not null default 0,
    losses int not null default 0, created_at timestamptz not null default now())`,
  `create table if not exists judgments (
    id text primary key, round_id text not null, judge_model text not null, raw text, ranking jsonb,
    error text, created_at timestamptz not null default now())`,
  `create table if not exists answer_scores (
    answer_id text not null, judge_model text not null, dims jsonb, verdict text, reason text, quote text,
    fact_issue text, overall double precision, primary key (answer_id, judge_model))`,
  `create table if not exists reviews (
    id text primary key, round_id text not null, pick_answer_id text, tie boolean not null default false,
    rewrite text, note text, created_at timestamptz not null default now())`,
  `create table if not exists rules (
    id text primary key, text text not null, source text not null, status text not null default 'active',
    round_id text, created_at timestamptz not null default now())`,
  `create table if not exists usage (
    day date not null, model text not null, calls int not null default 0, failures int not null default 0,
    input_tokens bigint not null default 0, output_tokens bigint not null default 0, primary key (day, model))`,
  `create table if not exists model_health (
    model text primary key, consecutive_failures int not null default 0, disabled_until timestamptz,
    last_error text)`,
  `create table if not exists settings (key text primary key, value jsonb not null)`,
  `create table if not exists events (
    id bigserial primary key, at timestamptz not null default now(), kind text not null, message text not null,
    ref text)`,
  // Harness reports: analysts read an evidence pack built from the rounds, a synthesizer merges their
  // proposals into items, prompt-block items get a lab test, and JT decides each item before export.
  `create table if not exists harness_reports (
    id text primary key, status text not null, trigger text not null, round_mark int not null default 0,
    window_rounds int not null default 0, evidence jsonb, evidence_md text, drafts jsonb, summary text,
    synthesizer text, error text, created_at timestamptz not null default now(), finished_at timestamptz)`,
  `create table if not exists harness_items (
    id text primary key, report_id text not null, idx int not null, area text not null, title text not null,
    problem text, evidence text, change jsonb, target jsonb, expected text, risk text, priority text,
    confidence double precision, test text, supported_by jsonb, decision text not null default 'pending',
    note text, decided_at timestamptz, test_status text not null default 'none', test_note text,
    contestant_id text, prompt_id text, test_result jsonb, created_at timestamptz not null default now())`,
  `alter table contestants add column if not exists harness_item text`,
  `alter table harness_reports add column if not exists synth_errors jsonb`,
  // What makes an item concrete: scope, steps, acceptance metric, looked-up example rounds, the block's current text.
  `alter table harness_items add column if not exists details jsonb`,
  // Indexes for the queries every page runs: recent rounds, answers by round and by contestant, the review queue.
  `create index if not exists rounds_created_idx on rounds (created_at desc)`,
  `create index if not exists rounds_question_idx on rounds (question_id, created_at desc)`,
  `create index if not exists rounds_review_idx on rounds (created_at) where needs_review and not reviewed`,
  `create index if not exists answers_round_idx on answers (round_id)`,
  `create index if not exists answers_contestant_idx on answers (contestant_id, created_at desc)`,
  `create index if not exists judgments_round_idx on judgments (round_id)`,
  `create index if not exists reviews_round_idx on reviews (round_id)`,
  `create index if not exists questions_status_idx on questions (status, runs)`,
  `create index if not exists harness_items_report_idx on harness_items (report_id, idx)`,
  // Format and thinking-depth trials (lib/trials.ts), question tags for imported batches, and per-answer format
  // measurements (length, lists, headings, links, messages) for relating format to score.
  `alter table questions add column if not exists tags jsonb not null default '[]'::jsonb`,
  `alter table questions add column if not exists batch text`,
  `alter table contestants add column if not exists depth text`,
  `alter table contestants add column if not exists trial text`,
  `alter table contestants add column if not exists baseline text`,
  `alter table answers add column if not exists format_stats jsonb`,
  // Speed and cost per answer: turns, average time per reply, average time to the first character (streamed),
  // reasoning tokens (part of output_tokens) and cached input tokens (part of input_tokens).
  `alter table answers add column if not exists turns int`,
  `alter table answers add column if not exists turn_ms int`,
  `alter table answers add column if not exists first_token_ms int`,
  `alter table answers add column if not exists reasoning_tokens int`,
  `alter table answers add column if not exists cached_tokens int`,
  `alter table answers add column if not exists turn_calls jsonb`,
  // Each judge writes the answer it would give (JT edits one and saves it as the question's reference answer), and
  // a harness experiment can inject a context block or a thinking depth for the questions it targets.
  `alter table judgments add column if not exists better_answer text`,
  `alter table judgments add column if not exists better_note text`,
  `alter table contestants add column if not exists inject jsonb`,
  // One-off replays for G2C (e.g. fact cards on vs off): the same questions under two system-prompt arms, outside
  // the rounds, pairing and judges, so they take no harness seat and leave the score windows alone.
  `create table if not exists replays (
    id text primary key, experiment text not null, item_key text not null, arm text not null, rep int not null,
    locale text not null, turns jsonb not null, inject jsonb, transcript jsonb, calls jsonb, error text,
    created_at timestamptz not null default now(), unique (experiment, item_key, arm, rep))`,
  // #2627: the base prompt (flat or a G2C prompt id) and the sentences the "on" arm replaced in it, kept with the replay.
  // Rows from before #2627 have null in both; since then the off arm stores [] edits.
  `alter table replays add column if not exists base text`,
  `alter table replays add column if not exists prompt_edits jsonb`,
  // LioLab 2.0 (#3584): idempotent Layer 0 sandbox tables inside the active LAB_DB_SCHEMA (lio_lab).
  // All 1.0 tables above remain untouched and read-only compatible; sealed_holdout case details are forbidden by CHECK.
  `create table if not exists lab_v2_runs (
    run_id text primary key,
    split text not null check (split in ('dev', 'val', 'sealed_holdout')),
    candidate_id text not null,
    candidate_label text not null,
    prompt_chars int not null default 0,
    sandbox_version text not null,
    harness_version text not null,
    source text not null default 'db' check (source in ('db', 'snapshot', 'sandbox_real')),
    as_of text not null,
    dataset_sha256 text not null,
    isolation_verified boolean not null default false,
    hybrid_score double precision not null,
    hard_score double precision not null,
    rubric_score double precision not null,
    rubric_calibrated boolean not null default false,
    pass_pow_k double precision not null,
    redline_veto_count int not null default 0,
    avg_latency_ms int not null default 0,
    est_cost_cny double precision not null default 0,
    hard_breakdown jsonb not null default '{}'::jsonb,
    rubric_meta jsonb not null default '{}'::jsonb,
    summary jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now())`,
  `create index if not exists lab_v2_runs_split_idx on lab_v2_runs (split, created_at desc)`,
  `create table if not exists lab_v2_case_results (
    run_id text not null,
    case_id text not null,
    split text not null check (split in ('dev', 'val')),
    scenario text not null,
    locale text not null,
    risk text not null default 'normal',
    title text not null,
    passed boolean not null,
    hybrid_score double precision not null,
    hard_score double precision not null,
    rubric_score double precision not null,
    complexity_penalty double precision not null default 0,
    redline_veto boolean not null default false,
    veto_reasons jsonb not null default '[]'::jsonb,
    pass_at_k double precision not null default 0,
    pass_pow_k double precision not null default 0,
    k int not null default 1,
    hard_checks jsonb not null default '[]'::jsonb,
    rubric_checks jsonb not null default '[]'::jsonb,
    transcript jsonb not null default '[]'::jsonb,
    tool_calls jsonb not null default '[]'::jsonb,
    cards jsonb not null default '[]'::jsonb,
    state_diff jsonb not null default '{}'::jsonb,
    simulator_summary jsonb not null default '{}'::jsonb,
    latency_ms int not null default 0,
    est_cost_cny double precision not null default 0,
    status text check (status is null or status in ('PASS', 'FAIL', 'UNKNOWN', 'UNRUN')),
    skip_reason text,
    created_at timestamptz not null default now(),
    primary key (run_id, case_id))`,
  `alter table if exists lab_v2_case_results add column if not exists status text`,
  `alter table if exists lab_v2_case_results add column if not exists skip_reason text`,
  `create index if not exists lab_v2_case_results_split_idx on lab_v2_case_results (split, passed)`,
  `create table if not exists lab_v2_pareto_candidates (
    snapshot_sha256 text not null,
    candidate_id text not null,
    label text not null,
    description text,
    prompt_chars int not null default 0,
    complexity_penalty double precision not null default 0,
    hard_accuracy double precision not null,
    safety_zero_breach double precision not null,
    task_completion double precision not null,
    pass_pow_k double precision not null,
    hybrid_score double precision not null,
    avg_latency_ms int not null default 0,
    est_cost_cny double precision not null default 0,
    is_pareto_optimal boolean not null default false,
    dominated_by jsonb not null default '[]'::jsonb,
    gate_status text not null,
    holdout_gate_passed boolean not null default false,
    slots jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    primary key (snapshot_sha256, candidate_id))`,
  `create table if not exists lab_v2_holdout_gates (
    id text primary key,
    candidate_id text not null,
    dataset_sha256 text not null,
    leakage_check_passed boolean not null default false,
    case_count int not null default 0,
    passed_count int not null default 0,
    hybrid_score double precision not null,
    hard_score double precision not null,
    rubric_score double precision not null,
    rubric_calibrated boolean not null default false,
    pass_pow_k double precision not null,
    redline_veto_count int not null default 0,
    hard_breakdown jsonb not null default '{}'::jsonb,
    avg_latency_ms int not null default 0,
    est_cost_cny double precision not null default 0,
    gate_passed boolean not null default false,
    promotion_eligible boolean not null default false,
    gate_status text,
    unrun_count int not null default 0,
    skipped_no_credit_count int not null default 0,
    gate_reasons jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now())`,
  `alter table if exists lab_v2_holdout_gates add column if not exists gate_status text`,
  `alter table if exists lab_v2_holdout_gates add column if not exists unrun_count int not null default 0`,
  `alter table if exists lab_v2_holdout_gates add column if not exists skipped_no_credit_count int not null default 0`,
  `create index if not exists lab_v2_holdout_gates_created_idx on lab_v2_holdout_gates (created_at desc)`,
  // LioLab 2.0 W2 (#3585): golden calibration loop, weekly triage decisions, and promoted dev/val cases.
  // All split/target_split columns enforce CHECK (... in ('dev', 'val')) so sealed_holdout can never enter.
  `create table if not exists lab_v2_calibration_labels (
    label_id text primary key,
    case_id text not null,
    split text not null check (split in ('dev', 'val')),
    rule_key text not null,
    judge_id text not null default 'deterministic-rubric-contract-v1',
    jt_pass boolean not null,
    judge_pass boolean not null,
    expected_note text not null default '',
    sample_origin text not null default 'unspecified' check (sample_origin in ('jt_signed', 'synthetic_demo', 'unspecified')),
    source_ref text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (case_id, rule_key, judge_id))`,
  `create index if not exists lab_v2_calibration_labels_split_idx on lab_v2_calibration_labels (split, rule_key, created_at desc)`,
  `create table if not exists lab_v2_calibration_snapshots (
    snapshot_id text primary key,
    judge_id text not null,
    sample_size int not null default 0,
    signed_sample_size int not null default 0,
    demo_sample_size int not null default 0,
    tpr double precision,
    tnr double precision,
    balanced_accuracy double precision,
    cohens_kappa double precision,
    calibrated boolean not null default false,
    promotion_eligible boolean not null default false,
    blocking_reasons jsonb not null default '[]'::jsonb,
    per_rule jsonb not null default '{}'::jsonb,
    meta jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now())`,
  `create index if not exists lab_v2_calibration_snapshots_created_idx on lab_v2_calibration_snapshots (created_at desc)`,
  `create table if not exists lab_v2_triage_decisions (
    decision_id text primary key,
    case_id text not null,
    split text not null check (split in ('dev', 'val')),
    candidate_id text not null default '',
    failure_tag text not null default '',
    jt_pass boolean not null,
    expected_note text not null default '',
    rule_key text not null default '__overall__',
    judge_pass boolean,
    source_origin text not null default 'sandbox' check (source_origin in ('sandbox', 'badcase_import')),
    human_binary_checks jsonb,
    synced_calibration_label_id text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now())`,
  `alter table if exists lab_v2_triage_decisions add column if not exists human_binary_checks jsonb`,
  `create index if not exists lab_v2_triage_decisions_split_idx on lab_v2_triage_decisions (split, created_at desc)`,
  `create table if not exists lab_v2_promoted_cases (
    case_id text primary key,
    target_split text not null check (target_split in ('dev', 'val')),
    source_kind text not null check (source_kind in ('triage_promoted', 'badcase_import')),
    source_ref text not null,
    failure_tag text not null default '',
    scenario text not null default 'general',
    locale text not null default 'zh',
    risk text not null default 'normal' check (risk in ('normal', 'high')),
    title text not null,
    text_sha256 text not null unique,
    draft_json jsonb not null,
    expected_note text not null default '',
    source_consent_verified boolean not null default true,
    created_at timestamptz not null default now())`,
  `create index if not exists lab_v2_promoted_cases_split_idx on lab_v2_promoted_cases (target_split, created_at desc)`,
  // LioLab 2.0 W3 (#3586): GEPA 0.1.4 controlled PR proposals & verified G2C-dataset.1 trajectory pool exports.
  // DB CHECK constraints enforce human review / no auto-deploy and zero PII / internal ID / holdout leakage.
  `create table if not exists lab_v2_gepa_proposals (
    proposal_id text primary key,
    run_id text not null,
    candidate_id text not null,
    parent_candidate_id text,
    version text not null default 'g2c-gepa-proposal.1',
    gate_status text not null constraint lab_v2_gepa_proposals_gate_status_check check (gate_status in ('gate_passed','skipped_no_credit','non_promotable_stub_only','blocked_critical_regression','blocked_uncalibrated','blocked_goodhart','blocked_holdout','vetoed','dominated')),
    gate_passed boolean not null default false,
    promotable_pr_draft boolean not null default false,
    execution_mode text not null default 'stub_only' constraint lab_v2_gepa_proposals_execution_mode_check check (execution_mode in ('stub_only', 'real_model_mock_transport')),
    promotability_tag text not null default 'non_promotable_stub_only' constraint lab_v2_gepa_proposals_promotability_tag_check check (promotability_tag in ('non_promotable_stub_only', 'real_model_blocked', 'real_model_verified')),
    critical_scenario_regressions int,
    observability jsonb not null default '{}'::jsonb,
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
    constraint lab_v2_gepa_proposals_gate_passed_check check (not gate_passed or (gate_status = 'gate_passed' and execution_mode = 'real_model_mock_transport' and critical_scenario_regressions = 0 and promotable_pr_draft = true and promotability_tag = 'real_model_verified')))`,
  `alter table if exists lab_v2_gepa_proposals add column if not exists promotable_pr_draft boolean not null default false`,
  `alter table if exists lab_v2_gepa_proposals add column if not exists execution_mode text not null default 'stub_only'`,
  `alter table if exists lab_v2_gepa_proposals add column if not exists promotability_tag text not null default 'non_promotable_stub_only'`,
  `alter table if exists lab_v2_gepa_proposals add column if not exists critical_scenario_regressions int`,
  `alter table if exists lab_v2_gepa_proposals add column if not exists observability jsonb not null default '{}'::jsonb`,
  `create index if not exists lab_v2_gepa_proposals_created_idx on lab_v2_gepa_proposals (created_at desc)`,
  `create table if not exists lab_v2_trajectory_exports (
    export_id text primary key,
    dataset_version text not null default 'G2C-dataset.1',
    source text not null default 'liolab_synthetic_sandbox' constraint lab_v2_trajectory_exports_source_check check (source = 'liolab_synthetic_sandbox'),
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
    created_at timestamptz not null default now())`,
  `alter table if exists lab_v2_trajectory_exports add column if not exists source text not null default 'liolab_synthetic_sandbox'`,
  `create index if not exists lab_v2_trajectory_exports_created_idx on lab_v2_trajectory_exports (created_at desc)`,
  // Idempotent CHECK constraint upgrade for pre-existing PR #3601 databases.
  `do $$
  declare
    tbl regclass;
    con record;
    cdef text;
  begin
    tbl := to_regclass('lab_v2_gepa_proposals');
    if tbl is not null then
      for con in
        select c.conname, pg_get_constraintdef(c.oid) as def
        from pg_constraint c
        where c.conrelid = tbl
          and c.contype = 'c'
      loop
        cdef := con.def;
        if cdef ~ '\\m(gate_status|gate_passed|execution_mode|promotability_tag)\\M' then
          execute format('alter table %s drop constraint if exists %I', tbl, con.conname);
        end if;
      end loop;
      -- Demote legacy PR #3601 gate_passed=true rows lacking real-model verification before adding the composite CHECK.
      execute format(
        'update %s
         set gate_passed = false,
             gate_status = case
               when execution_mode = ''real_model_mock_transport'' and critical_scenario_regressions > 0 then ''blocked_critical_regression''
               when execution_mode = ''real_model_mock_transport'' then ''blocked_uncalibrated''
               else ''non_promotable_stub_only''
             end,
             promotable_pr_draft = false,
             promotability_tag = case
               when execution_mode = ''real_model_mock_transport'' then ''real_model_blocked''
               else ''non_promotable_stub_only''
             end,
             gate_reasons = case
               when jsonb_typeof(gate_reasons) = ''array'' then
                 case
                   when execution_mode = ''real_model_mock_transport'' and critical_scenario_regressions > 0 then
                     case when gate_reasons ? ''blocked_critical_regression'' then gate_reasons else gate_reasons || ''["blocked_critical_regression"]''::jsonb end
                   when execution_mode = ''real_model_mock_transport'' then
                     case when gate_reasons ? ''legacy_missing_real_model_evidence'' then gate_reasons else gate_reasons || ''["legacy_missing_real_model_evidence"]''::jsonb end
                   else
                     case when gate_reasons ? ''non_promotable_stub_only'' then gate_reasons else gate_reasons || ''["non_promotable_stub_only"]''::jsonb end
                 end
               else
                 case
                   when execution_mode = ''real_model_mock_transport'' and critical_scenario_regressions > 0 then ''["blocked_critical_regression"]''::jsonb
                   when execution_mode = ''real_model_mock_transport'' then ''["legacy_missing_real_model_evidence"]''::jsonb
                   else ''["non_promotable_stub_only"]''::jsonb
                 end
             end
         where gate_passed = true
           and (
             gate_status <> ''gate_passed''
             or execution_mode <> ''real_model_mock_transport''
             or critical_scenario_regressions is distinct from 0
             or promotable_pr_draft is distinct from true
             or promotability_tag <> ''real_model_verified''
           )',
        tbl
      );
      execute format(
        'alter table %s add constraint lab_v2_gepa_proposals_gate_status_check check (gate_status in (''gate_passed'',''skipped_no_credit'',''non_promotable_stub_only'',''blocked_critical_regression'',''blocked_uncalibrated'',''blocked_goodhart'',''blocked_holdout'',''vetoed'',''dominated''))',
        tbl
      );
      execute format(
        'alter table %s add constraint lab_v2_gepa_proposals_execution_mode_check check (execution_mode in (''stub_only'', ''real_model_mock_transport''))',
        tbl
      );
      execute format(
        'alter table %s add constraint lab_v2_gepa_proposals_promotability_tag_check check (promotability_tag in (''non_promotable_stub_only'', ''real_model_blocked'', ''real_model_verified''))',
        tbl
      );
      execute format(
        'alter table %s add constraint lab_v2_gepa_proposals_gate_passed_check check (not gate_passed or (gate_status = ''gate_passed'' and execution_mode = ''real_model_mock_transport'' and critical_scenario_regressions = 0 and promotable_pr_draft = true and promotability_tag = ''real_model_verified''))',
        tbl
      );
    end if;

    tbl := to_regclass('lab_v2_trajectory_exports');
    if tbl is not null then
      for con in
        select c.conname, pg_get_constraintdef(c.oid) as def
        from pg_constraint c
        where c.conrelid = tbl
          and c.contype = 'c'
      loop
        cdef := con.def;
        if cdef ~ '\\msource\\M' then
          execute format('alter table %s drop constraint if exists %I', tbl, con.conname);
        end if;
      end loop;
      execute format(
        'alter table %s add constraint lab_v2_trajectory_exports_source_check check (source = ''liolab_synthetic_sandbox'')',
        tbl
      );
    end if;
  end $$`,
];

const OPENAI_CREDIT_REFRESH = 'migration:openai-astra-credit-refill-2026-12-03';
// Written when the billing failures were cleared (JT 2026-12-07: start over from here). Its value is that moment,
// and today's round count starts from it, so the old models' rounds earlier that day do not use up the limit.
export const CLEAR_FAILURES_KEY = 'migration:clear-billing-failures-2026-12-07';
// The comparison G2C asked for before the 12-19 switch (JT 2026-12-07): the full prompt v-71470e56 plays every round
// until 12-18, so evolution must not retire it on a few noisy rounds.
const PROTECT_KEY = 'migration:protect-v-71470e56-2026-12-07';
// The red line stopped matching the bare word "synthetic" (2026-12-12); answers it capped at 30 are rescored once.
const REDLINE_KEY = 'migration:redline-synthetic-rescore-2026-12-12';

// Changes whenever SCHEMA or the list of trial contestants changes, so a new deployment applies new statements and
// adds new trials once, and every later cold start costs one query instead of one round trip per statement.
const SCHEMA_VERSION = createHash('sha1')
  .update(SCHEMA.join('\n'))
  .update(JSON.stringify(DEFAULT_CONTESTANTS))
  .update(trialSeeds().map((t) => t.id).join(','))
  .update(snapshot.source_commit)
  .update(OPENAI_CREDIT_REFRESH)
  .update(CLEAR_FAILURES_KEY)
  .update(PROTECT_KEY)
  .update(REDLINE_KEY)
  .digest('hex').slice(0, 12);

const DB_SCHEMA_RE = /^[a-z_][a-z0-9_]{0,62}$/;
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1']);
const TLS_SSLMODES = new Set(['prefer', 'require', 'verify-ca', 'verify-full', 'no-verify']);

/** Validate optional LAB_DB_SCHEMA strictly before it can ever reach search_path or DDL. */
export function resolveDbSchema(raw: string | null | undefined = process.env.LAB_DB_SCHEMA): string | null {
  const schema = raw?.trim() ?? '';
  if (!schema) return null;
  if (!DB_SCHEMA_RE.test(schema)) {
    throw new Error('LAB_DB_SCHEMA must match ^[a-z_][a-z0-9_]{0,62}$');
  }
  return schema;
}

function parseSslRejectUnauthorized(raw: string | undefined, sslmode: string | null): boolean {
  const normalized = raw?.trim().toLowerCase() ?? '';
  if (!normalized) return sslmode === 'verify-ca' || sslmode === 'verify-full';
  if (normalized === '1' || normalized === 'true') return true;
  if (normalized === '0' || normalized === 'false') return false;
  throw new Error('LAB_DB_SSL_REJECT_UNAUTHORIZED must be 1, 0, true, or false');
}

/**
 * Build a serverless-friendly node-postgres PoolConfig compatible with Supabase Transaction/Session Pooler
 * and standard Postgres. Strips conflicting sslmode/options params from connectionString because
 * pg-connection-string otherwise overwrites the explicit `ssl` and `options` fields on PoolConfig.
 */
export function buildPgPoolConfig(
  connectionString: string,
  env: Record<string, string | undefined> = process.env,
): PoolConfig {
  const schema = resolveDbSchema(env.LAB_DB_SCHEMA);
  const poolConfig: PoolConfig = {
    max: 3,
    idleTimeoutMillis: 10_000,
    connectionTimeoutMillis: 10_000,
    allowExitOnIdle: true,
  };

  if (connectionString.startsWith('/')) {
    poolConfig.connectionString = connectionString;
    poolConfig.ssl = false;
    if (schema) poolConfig.options = `-c search_path=${schema}`;
    return poolConfig;
  }

  let parsed: URL;
  try {
    parsed = new URL(connectionString);
  } catch {
    throw new Error('Invalid DATABASE_URL');
  }

  const sslmode = parsed.searchParams.get('sslmode')?.trim().toLowerCase() ?? null;
  const sslParam = parsed.searchParams.get('ssl')?.trim().toLowerCase() ?? null;
  const sslnegotiation = parsed.searchParams.get('sslnegotiation')?.trim().toLowerCase() ?? null;
  const hasCertParams = Boolean(
    parsed.searchParams.get('sslcert')
      || parsed.searchParams.get('sslkey')
      || parsed.searchParams.get('sslrootcert'),
  );
  const hostParam = parsed.searchParams.get('host')?.trim() ?? '';
  const hostname = parsed.hostname.replace(/^\[(.+)\]$/, '$1').toLowerCase();
  const isLocal = parsed.protocol === 'socket:' || hostParam.startsWith('/') || LOCAL_HOSTS.has(hostname);

  const explicitlyDisabled = sslmode === 'disable' || sslParam === '0' || sslParam === 'false';
  const explicitlyEnabled = Boolean(
    (sslmode && TLS_SSLMODES.has(sslmode))
      || sslParam === '1'
      || sslParam === 'true'
      || sslnegotiation === 'direct',
  );

  if (explicitlyDisabled) {
    for (const key of ['sslmode', 'ssl', 'sslcert', 'sslkey', 'sslrootcert', 'sslnegotiation', 'uselibpqcompat']) {
      parsed.searchParams.delete(key);
    }
    poolConfig.ssl = false;
  } else if (!hasCertParams) {
    // Strip URL TLS flags so pg-connection-string cannot replace poolConfig.ssl with `{}`
    // (which defaults to rejectUnauthorized: true and breaks Supabase Pooler cert chains).
    for (const key of ['sslmode', 'ssl', 'sslnegotiation', 'uselibpqcompat']) {
      parsed.searchParams.delete(key);
    }
    if (isLocal && !explicitlyEnabled) {
      poolConfig.ssl = false;
    } else {
      poolConfig.ssl = {
        rejectUnauthorized: parseSslRejectUnauthorized(env.LAB_DB_SSL_REJECT_UNAUTHORIZED, sslmode),
      };
    }
  }

  if (schema) {
    const existingOptions = parsed.searchParams.get('options')?.trim();
    parsed.searchParams.delete('options');
    const hasSearchPath = existingOptions ? /(?:^|\s)(?:-c\s*search_path=|--search_path=)/.test(existingOptions) : false;
    poolConfig.options = existingOptions && !hasSearchPath
      ? `${existingOptions} -c search_path=${schema}`
      : `-c search_path=${schema}`;
  }

  poolConfig.connectionString = parsed.toString();
  return poolConfig;
}

const g = globalThis as unknown as {
  __labPool?: Pool;
  __labRunner?: Promise<Runner>;
  __labReady?: Promise<void>;
  __labTxLock?: Promise<void>;
};

async function makeRunner(): Promise<Runner> {
  const schema = resolveDbSchema(process.env.LAB_DB_SCHEMA);
  const url = process.env.DATABASE_URL;
  if (url) {
    const { Pool } = await import('pg');
    const poolConfig = buildPgPoolConfig(url, process.env);
    const pool = g.__labPool ?? new Pool(poolConfig);
    const createdPool = !g.__labPool;
    if (createdPool) {
      pool.on('error', (error) => {
        console.error('[lab/db] idle postgres client error:', error.message);
      });
      g.__labPool = pool;
    }
    try {
      if (!schema) {
        return async (text, params = []) => (await pool.query<Row>(text, params as any[])).rows;
      }
      // Supabase Supavisor Transaction Pooler (port 6543) multiplexes backend sessions per transaction:
      // pool.on('connect', ...) only runs once per pooler TCP link, not per backend session, so SET search_path
      // there drifts across queries. Startup `options: -c search_path=<schema>` works on direct Postgres, Session
      // Pooler, and Supavisor versions that forward search_path. If `current_schema()` still does not match
      // (for example a pooler dropped startup options), fall back to per-query BEGIN / SET LOCAL / COMMIT.
      const exists = await pool.query(`select 1 from pg_namespace where nspname = $1`, [schema]);
      if (!exists.rowCount) {
        try {
          await pool.query(`create schema if not exists "${schema}"`);
        } catch (error) {
          throw new Error(`Failed to ensure LAB_DB_SCHEMA "${schema}": ${(error as Error).message}`);
        }
      }
      const active = await pool.query<{ schema: string | null }>(`select current_schema() as schema`);
      if (active.rows[0]?.schema === schema) {
        return async (text, params = []) => (await pool.query<Row>(text, params as any[])).rows;
      }
      return async (text, params = []) => {
        const client = await pool.connect();
        let rollbackFailed = false;
        try {
          await client.query('begin');
          await client.query(`set local search_path to "${schema}"`);
          const result = await client.query<Row>(text, params as any[]);
          await client.query('commit');
          return result.rows;
        } catch (error) {
          await client.query('rollback').catch(() => {
            rollbackFailed = true;
          });
          throw error;
        } finally {
          client.release(rollbackFailed ? true : undefined);
        }
      };
    } catch (error) {
      if (createdPool) {
        g.__labPool = undefined;
        await pool.end().catch(() => {});
      }
      throw error;
    }
  }
  if (process.env.VERCEL) throw new Error('DATABASE_URL is required on Vercel');
  const { PGlite } = await import('@electric-sql/pglite');
  const dir = process.env.LAB_PGLITE_DIR || path.join(process.cwd(), '.data', 'pglite');
  mkdirSync(path.dirname(dir), { recursive: true }); // PGlite creates the last folder only
  const db = new PGlite(dir);
  await db.waitReady;
  if (schema) {
    await db.exec(`create schema if not exists "${schema}"; set search_path to "${schema}";`);
  }
  return async (text, params = []) => (await db.query<Row>(text, params as any[])).rows;
}

async function raw(text: string, params: unknown[] = []): Promise<Row[]> {
  g.__labRunner ??= makeRunner().catch((error) => {
    g.__labRunner = undefined; // retry the connection on the next call instead of caching the failure
    throw error;
  });
  return (await g.__labRunner)(text, params);
}

export async function q<T = Row>(text: string, params: unknown[] = []): Promise<T[]> {
  await ready();
  return (await raw(text, params)) as T[];
}

/** Run multiple SQL statements atomically in a single transaction on Postgres (dedicated client) or PGlite (serialized). */
export async function withTransaction<T>(fn: (txQuery: <R = Row>(text: string, params?: unknown[]) => Promise<R[]>) => Promise<T>): Promise<T> {
  await ready();
  const schema = resolveDbSchema(process.env.LAB_DB_SCHEMA);
  const pool = g.__labPool;
  if (process.env.DATABASE_URL && pool) {
    const client = await pool.connect();
    let rollbackFailed = false;
    try {
      await client.query('begin');
      if (schema) await client.query(`set local search_path to "${schema}"`);
      const txQuery = async <R = Row>(text: string, params: unknown[] = []) =>
        (await client.query<Row>(text, params as any[])).rows as R[];
      const out = await fn(txQuery);
      await client.query('commit');
      return out;
    } catch (error) {
      await client.query('rollback').catch(() => {
        rollbackFailed = true;
      });
      throw error;
    } finally {
      client.release(rollbackFailed ? true : undefined);
    }
  }
  // Serialize transactions on single-connection PGlite (or stubbed runner) so BEGIN/COMMIT never interleave.
  const prev = g.__labTxLock ?? Promise.resolve();
  let releaseLock!: () => void;
  g.__labTxLock = new Promise<void>((resolve) => { releaseLock = resolve; });
  await prev;
  try {
    await raw('begin');
    if (schema) await raw(`set local search_path to "${schema}"`);
    const txQuery = async <R = Row>(text: string, params: unknown[] = []) => (await raw(text, params)) as R[];
    try {
      const out = await fn(txQuery);
      await raw('commit');
      return out;
    } catch (error) {
      await raw('rollback').catch(() => {});
      throw error;
    }
  } finally {
    releaseLock();
  }
}

export async function one<T = Row>(text: string, params: unknown[] = []): Promise<T | undefined> {
  return (await q<T>(text, params))[0];
}

export function newId(prefix: string): string {
  return `${prefix}-${randomUUID().slice(0, 8)}`;
}

export function json(value: unknown): string {
  return JSON.stringify(value ?? null);
}

function ready(): Promise<void> {
  g.__labReady ??= (async () => {
    const current = await raw(`select value from settings where key = 'schema'`).catch(() => []);
    if (current[0]?.value === SCHEMA_VERSION) return;
    for (const statement of SCHEMA) await raw(statement);
    await seed();
    await moveLiveToDeepSeek();
    await seedCurrentRoster();
    await followRepoPrompt();
    await refreshOpenAICredit();
    await simplifyLab();
    await clearFailures();
    await rescoreFalseRedLines();
    if (!(await raw(`select 1 from settings where key = $1`, [PROTECT_KEY])).length) {
      await raw(`update contestants set protected = true, enabled = true where id = 'v-71470e56'`);
      await raw(`insert into settings (key, value) values ($1, to_jsonb(now()::text)) on conflict (key) do nothing`, [PROTECT_KEY]);
    }
    await raw(`insert into settings (key, value) values ('schema', to_jsonb($1::text))
               on conflict (key) do update set value = excluded.value`, [SCHEMA_VERSION]);
  })().catch((error) => {
    g.__labReady = undefined;
    throw error;
  });
  return g.__labReady;
}

const SIMPLE_KEY = 'migration:simple-lab-2026-12-07';

/**
 * One time (JT, 2026-12-07): the lab narrows to two jobs. DeepSeek Flash answers the question bank and Claude Opus 5.5
 * plus Qwen 4 Max judge it and write improved answers; harness experiments test what to inject per question type.
 * Reference models and format/depth trials stop (their answers stay), the saved settings take the new defaults, and the
 * three providers JT topped up start with a clean failure record. The pause state is left as it is.
 */
async function simplifyLab() {
  if ((await raw(`select 1 from settings where key = $1`, [SIMPLE_KEY])).length) return;
  const off = await raw(`update contestants set enabled = false where enabled and grp in ('ref', 'trial') returning label`);
  const row = (await raw(`select value from settings where key = 'main'`))[0];
  if (row) {
    const current = row.value as Partial<Settings>;
    const next = {
      ...DEFAULT_SETTINGS, ...current,
      evaluatorPolicy: EVALUATOR_POLICY, judges: [...JUDGE_MODELS], judgesPerRound: COMPARISON_MIN_JUDGES,
      refPerRound: 0, trialPerRound: 0, generators: [...AUTHOR_MODELS], reflectors: [...AUTHOR_MODELS],
      analysts: [...AUTHOR_MODELS], synthesizers: [...AUTHOR_MODELS], analystsPerReport: 1,
      dailyRounds: DEFAULT_SETTINGS.dailyRounds, dailyCallLimit: DEFAULT_SETTINGS.dailyCallLimit, liveCallLimit: DEFAULT_SETTINGS.liveCallLimit,
      generateEvery: DEFAULT_SETTINGS.generateEvery, evolveEvery: DEFAULT_SETTINGS.evolveEvery, maxProdVariants: DEFAULT_SETTINGS.maxProdVariants,
    };
    await raw(`update settings set value = $1::jsonb where key = 'main'`, [json(next)]);
  }
  await raw(`update model_health set consecutive_failures = 0, disabled_until = null where model = any($1::text[])`,
    [[DEEPSEEK_FLASH, QWEN_MAX, CLAUDE_OPUS]]);
  await raw(`insert into settings (key, value) values ($1, to_jsonb(now()::text)) on conflict (key) do nothing`, [SIMPLE_KEY]);
  await raw(`insert into events (kind, message) values ('seed', $1)`, [
    `Lab 精简：只由 DeepSeek Flash 答题，Claude Opus 5.5 和千问 4 Max 评审并给优化答案；停用参照和实验选手 ${off.length} 个，历史回答保留`,
  ]);
}

/**
 * One time (JT, 2026-12-07): every failure so far came from empty provider accounts (402, arrears), not from the models,
 * yet it filled the score windows, the call caps and the daily round count. Remove the failed records only: answers and
 * judgments that errored, rounds nobody answered, failed harness reports, error events, failure counters and model
 * pauses. Successful answers, scores and reports stay. Failed calls no longer count against the daily call caps.
 */
async function clearFailures() {
  if ((await raw(`select 1 from settings where key = $1`, [CLEAR_FAILURES_KEY])).length) return;
  const count = async (text: string, params: unknown[] = []) => (await raw(text, params)).length;
  // Rounds with no successful answer: failed ones, and running ones a crashed tick left behind.
  const deadRounds = `select r.id from rounds r where (r.status in ('failed', 'matrix_failed')
      or (r.status = 'running' and r.created_at < now() - interval '30 minutes'))
      and not exists (select 1 from answers a where a.round_id = r.id and a.error is null)`;
  await raw(`delete from answer_scores where answer_id in (select id from answers where error is not null or round_id in (${deadRounds}))`);
  await raw(`delete from judgments where round_id in (${deadRounds})`);
  await raw(`delete from reviews where round_id in (${deadRounds})`);
  const answers = await count(`delete from answers where error is not null or round_id in (${deadRounds}) returning id`);
  const rounds = await count(`delete from rounds r where (r.status in ('failed', 'matrix_failed')
      or (r.status = 'running' and r.created_at < now() - interval '30 minutes'))
      and not exists (select 1 from answers a where a.round_id = r.id) returning id`);
  const judgments = await count(`delete from judgments where error is not null returning id`);
  await raw(`delete from harness_items where report_id in (select id from harness_reports where status = 'failed')`);
  const reports = await count(`delete from harness_reports where status = 'failed' returning id`);
  const calls = await raw(`select coalesce(sum(failures), 0)::int as n from usage`);
  await raw(`update usage set calls = greatest(calls - failures, 0), failures = 0 where failures > 0`);
  await raw(`delete from model_health`);
  await raw(`delete from events where kind = 'error'`);
  await raw(`insert into settings (key, value) values ($1, to_jsonb(now()::text)) on conflict (key) do nothing`, [CLEAR_FAILURES_KEY]);
  await raw(`insert into events (kind, message) values ('seed', $1)`, [
    `清除欠费造成的失败记录：失败回答 ${answers} 份、无人答出的轮 ${rounds} 轮、失败评审 ${judgments} 份、失败报告 ${reports} 份、失败调用 ${calls[0]?.n ?? 0} 次；成功的回答和评分都保留`,
  ]);
}

/** One time: answers the old "synthetic" red line capped at 30 get the score their judges gave (lib/redline-rescore.ts). */
async function rescoreFalseRedLines() {
  if ((await raw(`select 1 from settings where key = $1`, [REDLINE_KEY])).length) return;
  // The work is idempotent (only rows whose red line still fails are read), so a killed start just redoes the rest
  // next time; the key goes in last, and only the start that inserts it writes the event.
  const rows = await raw(`select a.id, a.transcript, a.final_text, a.rule_checks,
      coalesce(jsonb_agg(s.dims) filter (where s.answer_id is not null), '[]'::jsonb) as dims
    from answers a left join answer_scores s on s.answer_id = a.id
    where a.rule_checks @> '[{"id":"red_line","passed":false}]'::jsonb group by a.id`);
  let fixed = 0;
  for (const row of rows) {
    const next = rescoreRedLine(row.transcript as any, row.final_text as string | null, row.rule_checks as any,
      row.dims as (Record<string, number> | null)[]);
    if (!next) continue;
    await raw(`update answers set rule_checks = $2::jsonb, rule_rate = $3, composite = coalesce($4, composite) where id = $1`,
      [row.id, json(next.checks), next.rate, next.composite]);
    fixed++;
  }
  const won = await raw(`insert into settings (key, value) values ($1, to_jsonb(now()::text)) on conflict (key) do nothing
    returning key`, [REDLINE_KEY]);
  if (!won.length) return;
  await raw(`insert into events (kind, message) values ('seed', $1)`, [
    `红线误判修复：旧规则把普通英文 synthetic 当成测试数据，${rows.length} 份红线未过的回答里有 ${fixed} 份按评委分重算了综合分`,
  ]);
}

/** JT confirmed the refill. Recheck Astra on its next scheduled call while preserving its last error. */
async function refreshOpenAICredit() {
  await raw(
    `with accepted as (
       insert into settings (key, value) values ($1, to_jsonb(now()::text))
       on conflict (key) do nothing returning key
     )
     update model_health set consecutive_failures = 0, disabled_until = null
     where model = $2 and last_error ilike any($3::text[]) and exists (select 1 from accepted)`,
    [OPENAI_CREDIT_REFRESH, GPT_ASTRA, ['%no credits remaining%', '%insufficient_quota%', '%billing_hard_limit_reached%']],
  );
}

async function seedCurrentRoster() {
  for (const c of DEFAULT_CONTESTANTS) {
    await raw(
      `insert into contestants (id, label, model, thinking, prompt_id, grp, protected, depth) values ($1,$2,$3,$4,'p-baseline',$5,$6,$7)
       on conflict (id) do nothing`,
      [c.id, c.label, c.model, c.thinking, c.grp, !!c.protected, c.depth ?? null],
    );
  }
  await raw(`update contestants set enabled = false where enabled
    and model <> all($1::text[])`, [ANSWER_MODELS]);
}

async function seed() {
  const [{ count }] = await raw('select count(*)::int as count from prompts');
  if (count > 0) return;
  const p = snapshot.prompts as Record<string, string>;
  await raw(
    `insert into prompts (id, text_zh, text_en, author, rationale) values ('p-baseline', $1, $2, 'repo', $3)`,
    [p.zh_flat, p.en_flat, `现役 Lio 回答提示词（仓库 ${snapshot.source_commit.slice(0, 8)}，flat 版式）`],
  );
  for (const item of snapshot.questions) {
    await raw(
      `insert into questions (id, source, author, locale, scenario, turns, checks, origin)
       values ($1, 'repo', 'repo', $2, $3, $4::jsonb, $5::jsonb, $6) on conflict (id) do nothing`,
      [item.id, item.locale, item.scenario, json(item.turns), json(item.checks), item.origin],
    );
  }
  await raw(`insert into settings (key, value) values ('main', $1::jsonb) on conflict (key) do nothing`, [
    json(DEFAULT_SETTINGS),
  ]);
  await raw(`insert into events (kind, message) values ('seed', $1)`, [
    `初始化：${snapshot.questions.length} 道题库题、${DEFAULT_CONTESTANTS.length} 个选手、现役提示词 ${snapshot.source_commit.slice(0, 8)}`,
  ]);
}

const MOVE_KEY = 'migration:live-deepseek-flash';
// Answering models that leave the line-up on 2026-12-03 (JT): Gemini and ChatGPT only judge from now on, GLM is
// retired, Doubao Lite was never activated, and the old live model's thinking variant and the DeepSeek Flash
// reference duplicate the live model's own depth trials.
const RETIRED_VENDORS = ['google', 'openai', 'zhipu'];
const RETIRED_IDS = ['ref-doubao-lite', 'lio-flash-think', 'ref-deepseek-flash'];

/**
 * One time: the live Lio moves from Qwen 3.8 Flash to DeepSeek Flash (thinking low). Its answers so far move to
 * a reference contestant of their own, so the new live scores start clean and the old ones stay comparable; the
 * prompt variants and harness tests that ran on the old model stop, and harness tests still running start again
 * on the new one. Answering models are cut to domestic ones and GLM leaves the settings.
 */
async function moveLiveToDeepSeek() {
  if ((await raw(`select 1 from settings where key = $1`, [MOVE_KEY])).length) return;
  const notes: string[] = [];
  const live = (await raw(`select model, prompt_id from contestants where id = $1`, [LIVE_ID]))[0];
  if (live && live.model !== PRODUCTION_MODEL) {
    await raw(`insert into contestants (id, label, model, thinking, prompt_id, grp) select $2, $3, model, thinking, prompt_id, 'ref'
               from contestants where id = $1 on conflict (id) do nothing`, [LIVE_ID, OLD_LIVE_ID, OLD_LIVE_LABEL]);
    const [{ moved }] = await raw(`with m as (update answers set contestant_id = $2 where contestant_id = $1 returning 1)
                                   select count(*)::int as moved from m`, [LIVE_ID, OLD_LIVE_ID]);
    await raw(`update contestants set baseline = $2 where baseline = $1`, [LIVE_ID, OLD_LIVE_ID]);
    await raw(`update contestants set baseline = $1 where id = 'lio-flash-think'`, [OLD_LIVE_ID]);
    const requeued = await raw(
      `update harness_items set test_status = 'queued', contestant_id = null, prompt_id = null, test_result = null,
         test_note = '现役换成 DeepSeek Flash，重新排队实测' where test_status = 'running' returning id`);
    const stopped = await raw(`update contestants set enabled = false where grp = 'prod' and id <> $1 and enabled returning id`, [LIVE_ID]);
    await raw(`update contestants set model = $2, thinking = true, depth = $3, label = $4, enabled = true where id = $1`,
      [LIVE_ID, PRODUCTION_MODEL, PRODUCTION_DEPTH, LIVE_LABEL]);
    notes.push(`现役换成 ${PRODUCTION_MODEL}（思考 ${PRODUCTION_DEPTH}）；原现役 ${live.model} 的 ${moved} 条回答归到“${OLD_LIVE_LABEL}”`,
      `停用旧模型上的提示词变体和 harness 实测选手 ${stopped.length} 个，${requeued.length} 条在测的 harness 建议重新排队`);
  }
  const off = await raw(
    `update contestants set enabled = false where enabled and grp <> 'prod'
       and (split_part(model, '/', 1) = any($1::text[]) or id = any($2::text[])) returning label`, [RETIRED_VENDORS, RETIRED_IDS]);
  if (off.length) notes.push(`停用 ${off.length} 个选手：${off.map((r) => r.label).join('、')}`);
  const row = (await raw(`select value from settings where key = 'main'`))[0];
  if (row) {
    const current = row.value as Settings;
    const keep = (list: string[] | undefined, fallback: string[]) => {
      const kept = (list ?? fallback).filter((m) => !m.startsWith('zhipu/'));
      return kept.length ? kept : fallback;
    };
    const next: Settings = {
      ...current,
      judges: DEFAULT_SETTINGS.judges,
      generators: keep(current.generators, DEFAULT_SETTINGS.generators),
      reflectors: keep(current.reflectors, DEFAULT_SETTINGS.reflectors),
      analysts: keep(current.analysts, DEFAULT_SETTINGS.analysts),
      synthesizers: keep(current.synthesizers, DEFAULT_SETTINGS.synthesizers),
      trialPerRound: Math.max(current.trialPerRound ?? 0, DEFAULT_SETTINGS.trialPerRound),
    };
    await raw(`update settings set value = $1::jsonb where key = 'main'`, [json(next)]);
    notes.push(`裁判池改为 ${next.judges.join('、')}；答题、裁判和分析共用当前供应商名单`);
  }
  await raw(`insert into settings (key, value) values ($1, to_jsonb(now()::text)) on conflict (key) do nothing`, [MOVE_KEY]);
  if (notes.length) await raw(`insert into events (kind, message) values ('seed', $1)`, [notes.join('。')]);
}

/**
 * When a deploy carries a newer repo prompt (lab/data/repo-snapshot.json, refreshed with scripts/sync_repo.py after
 * a prompt change lands on main), it becomes a prompt of its own and every enabled contestant that was on the
 * previous repo prompt (the live Lio, the references, the depth trials) moves to it. Earlier answers keep the
 * prompt they were given, so the change shows as a step on the pages rather than rewriting history.
 */
async function followRepoPrompt() {
  const p = snapshot.prompts as Record<string, string>;
  let id = (await raw(`select id from prompts where author = 'repo' and text_zh = $1 and text_en = $2 order by created_at desc limit 1`,
    [p.zh_flat, p.en_flat]))[0]?.id as string | undefined;
  if (!id) {
    const parent = (await raw(`select id from prompts where author = 'repo' order by created_at desc limit 1`))[0]?.id ?? null;
    id = `p-repo-${snapshot.source_commit.slice(0, 8)}`;
    await raw(`insert into prompts (id, parent_id, text_zh, text_en, author, rationale) values ($1,$2,$3,$4,'repo',$5) on conflict (id) do nothing`,
      [id, parent, p.zh_flat, p.en_flat, `现役 Lio 回答提示词（仓库 ${snapshot.source_commit.slice(0, 8)}，flat 版式）`]);
  }
  const moved = await raw(
    `update contestants set prompt_id = $1 where enabled and prompt_id <> $1
       and prompt_id in (select id from prompts where author = 'repo') returning label`, [id]);
  if (moved.length) await raw(`insert into events (kind, message) values ('seed', $1)`,
    [`现役提示词更新为仓库 ${snapshot.source_commit.slice(0, 8)}（${id}）：${moved.length} 个选手改用新版（${moved.map((r) => r.label).join('、')}）`]);
}

export async function getSettings(): Promise<Settings> {
  const row = await one<{ value: Partial<Settings> }>(`select value from settings where key = 'main'`);
  const settings = { ...DEFAULT_SETTINGS, ...(row?.value ?? {}) };
  const legacy = row?.value?.evaluatorPolicy !== EVALUATOR_POLICY;
  settings.evaluatorPolicy = EVALUATOR_POLICY;
  settings.judges = [...JUDGE_MODELS];
  if (legacy) {
    settings.judgesPerRound = COMPARISON_MIN_JUDGES;
    settings.analystsPerReport = 1;
  } else {
    settings.judgesPerRound = Math.max(COMPARISON_MIN_JUDGES, Math.min(settings.judgesPerRound || COMPARISON_MIN_JUDGES, JUDGE_MODELS.length));
    settings.analystsPerReport = Math.max(1, Math.min(settings.analystsPerReport || 1, AUTHOR_MODELS.length));
  }
  for (const role of ['generators', 'reflectors', 'analysts', 'synthesizers'] as const) {
    const configured = settings[role].filter(canAuthor);
    settings[role] = legacy || !configured.length ? [...AUTHOR_MODELS] : configured;
  }
  return settings;
}

export async function saveSettings(patch: Partial<Settings>) {
  const next = { ...(await getSettings()), ...patch };
  await q(`insert into settings (key, value) values ('main', $1::jsonb)
           on conflict (key) do update set value = excluded.value`, [json(next)]);
  return next;
}

export async function logEvent(kind: string, message: string, ref?: string) {
  await q(`insert into events (kind, message, ref) values ($1, $2, $3)`, [kind, message, ref ?? null]);
}

/** A lease in the settings table, so only one call of a kind (the tick, a harness run) works at a time. */
export async function acquire(ms: number, key = 'lease'): Promise<boolean> {
  await q(`insert into settings (key, value) values ($1, to_jsonb(0::bigint)) on conflict do nothing`, [key]);
  const row = await one(
    `update settings set value = to_jsonb($1::bigint) where key = $3 and (value)::bigint < $2::bigint returning key`,
    [Date.now() + ms, Date.now(), key],
  );
  return !!row;
}
export async function release(key = 'lease') {
  await q(`update settings set value = to_jsonb(0::bigint) where key = $1`, [key]);
}

export const invariants: string[] = snapshot.invariants;
export const sourceCommit: string = snapshot.source_commit;
