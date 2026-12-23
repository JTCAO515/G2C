// Strict validators, whitelist/blacklist slot guards, and blind-wall sanitizers for GEPA proposals & trajectory exports (#3586).
import { stripHoldoutGate } from './scoring';
import { findForbiddenRawFields } from './triage';
import type {
  V2GepaGateStatus,
  V2GepaObservability,
  V2GepaProposal,
  V2GepaSlotDiff,
  V2TrajectoryExportManifest,
} from './types';
import { findPiiKinds, isPlainObject, parseOptionalString } from './validators';

export const SYNTHETIC_SANDBOX_SOURCE = 'liolab_synthetic_sandbox' as const;
const FORBIDDEN_REAL_USER_SOURCES = new Set([
  'real_user',
  'production_transcript',
  'raw_transcript',
  'saved_memory',
  'live_user',
  'customer_chat',
  'user_export',
  'real_transcript',
  'human_chat',
  'human_transcript',
  'user_chat',
  'prod_log',
  'production_log',
]);
const FORBIDDEN_SOURCE_TOKENS_COMPACT = [...FORBIDDEN_REAL_USER_SOURCES].map((t) => t.replace(/[\s_-]+/g, ''));
const SOURCE_CONTEXT_KEYS = new Set([
  'source',
  'kind',
  'source_kind',
  'source_id',
  'origin',
  'source_origin',
  'origin_kind',
  'dataset_source',
  'data_source',
  'provenance',
]);
const FREE_TEXT_PROVENANCE_KEYS = new Set(['note', 'notes', 'description', 'about', 'summary']);
const DERIVED_FROM_REAL_RE = /\b(?:from|copied\s+from|imported\s+from|sourced\s+from|derived\s+from)\s+(?:a\s+|an\s+|the\s+)?(?:real[\s_-]?user|production[\s_-]?transcript|raw[\s_-]?transcript|human[\s_-]?chat|saved[\s_-]?memory|live[\s_-]?user|customer[\s_-]?chat)\b/i;

function findForbiddenSourceTokens(value: unknown): string[] {
  const hits = new Set<string>();
  const walk = (node: unknown, keyCtx = '') => {
    if (Array.isArray(node)) {
      for (const item of node) walk(item, keyCtx);
      return;
    }
    if (isPlainObject(node)) {
      for (const [k, v] of Object.entries(node)) {
        const kRaw = k.trim().toLowerCase();
        const kCompact = kRaw.replace(/[\s_-]+/g, '');
        if (FORBIDDEN_SOURCE_TOKENS_COMPACT.includes(kCompact)) hits.add(kRaw);
        walk(v, kRaw);
      }
      return;
    }
    if (typeof node === 'string') {
      const kSnake = keyCtx.replace(/[\s-]+/g, '_');
      if (SOURCE_CONTEXT_KEYS.has(kSnake)) {
        const vCompact = node.trim().toLowerCase().replace(/[\s_-]+/g, '');
        for (const tok of FORBIDDEN_REAL_USER_SOURCES) {
          if (vCompact.includes(tok.replace(/[\s_-]+/g, ''))) hits.add(tok);
        }
      } else if (FREE_TEXT_PROVENANCE_KEYS.has(kSnake)) {
        const m = DERIVED_FROM_REAL_RE.exec(node);
        if (m) hits.add(m[0].toLowerCase().replace(/[\s-]+/g, '_'));
      }
    }
  };
  walk(value);
  return [...hits].sort();
}

export const ALLOWED_GEPA_SLOTS = [
  'intent_packs',
  'posture_guides',
  'tool_descriptions',
  'memory_templates',
  'router_thresholds',
] as const;

export const FORBIDDEN_GEPA_SLOT_TOKENS = [
  'safety_gate',
  'verify',
  'cards',
  'scorer',
  'billing',
  'auth',
  'holdout',
  'sealed_holdout',
  'identity',
  'permissions',
  'metering',
  'save_condition',
] as const;

const ALLOWED_SLOT_SET = new Set<string>(ALLOWED_GEPA_SLOTS);
const VALID_GATE_STATUSES = new Set<string>([
  'gate_passed',
  'skipped_no_credit',
  'non_promotable_stub_only',
  'blocked_critical_regression',
  'blocked_uncalibrated',
  'blocked_goodhart',
  'blocked_holdout',
  'vetoed',
  'dominated',
]);

export function isForbiddenSlotName(name: string): boolean {
  const norm = name.trim().toLowerCase();
  const segments = new Set<string>();
  for (const part of norm.replace(/[\/\-:]/g, '.').split('.')) {
    if (!part) continue;
    segments.add(part);
    for (const tok of part.split('_')) {
      if (tok) segments.add(tok);
    }
  }
  return FORBIDDEN_GEPA_SLOT_TOKENS.some((tok) => norm.includes(tok) || segments.has(tok));
}

function isNonNegativeInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

export function validateGepaProposalPayload(
  body: unknown,
): { ok: true; proposal: V2GepaProposal } | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  if (body.version !== 'g2c-gepa-proposal.1') {
    return { ok: false, error: 'version must be g2c-gepa-proposal.1', status: 400 };
  }
  // Safety invariants: never accept auto_deploy: true or requires_human_review: false.
  if (body.requires_human_review !== true) {
    return { ok: false, error: 'requires_human_review must strictly be true', status: 400 };
  }
  if (body.auto_deploy !== false) {
    return { ok: false, error: 'auto_deploy must strictly be false', status: 400 };
  }

  for (const reqStr of ['proposal_id', 'run_id', 'candidate_id'] as const) {
    const val = body[reqStr];
    if (typeof val !== 'string' || !val.trim() || val.length > 160) {
      return { ok: false, error: `${reqStr} must be a non-empty string (<=160 chars)`, status: 400 };
    }
  }
  // Accept explicit null for seed parent only if strictly null or string.
  const parentRaw = body.parent_candidate_id;
  if (parentRaw !== undefined && parentRaw !== null && typeof parentRaw !== 'string') {
    return { ok: false, error: 'parent_candidate_id must be a string or null', status: 400 };
  }

  const mdCheck = parseOptionalString(body, 'markdown');
  if (!mdCheck.ok) return mdCheck;
  if ((mdCheck.value?.length ?? 0) > 64000) {
    return { ok: false, error: 'markdown exceeds 64000 chars', status: 400 };
  }

  if (typeof body.gate_status !== 'string' || !VALID_GATE_STATUSES.has(body.gate_status)) {
    return { ok: false, error: 'invalid gate_status', status: 400 };
  }
  if (typeof body.gate_passed !== 'boolean') {
    return { ok: false, error: 'gate_passed must be a boolean', status: 400 };
  }

  if (!Array.isArray(body.allowed_slots)) {
    return { ok: false, error: 'allowed_slots must be an array', status: 400 };
  }
  const allowedSlots: string[] = [];
  for (const entry of body.allowed_slots) {
    if (typeof entry !== 'string' || !entry.trim()) {
      return { ok: false, error: 'allowed_slots entries must be strings', status: 400 };
    }
    if (isForbiddenSlotName(entry)) {
      return { ok: false, error: `forbidden_slot_rejected:${entry}`, status: 403 };
    }
    if (!ALLOWED_SLOT_SET.has(entry)) {
      return { ok: false, error: `slot_not_in_whitelist:${entry}`, status: 400 };
    }
    allowedSlots.push(entry);
  }

  if (!Array.isArray(body.slot_diffs)) {
    return { ok: false, error: 'slot_diffs must be an array', status: 400 };
  }
  const slotDiffs: V2GepaSlotDiff[] = [];
  for (let i = 0; i < body.slot_diffs.length; i++) {
    const d = body.slot_diffs[i];
    if (!isPlainObject(d)) return { ok: false, error: `slot_diffs[${i}] must be a plain object`, status: 400 };
    if (typeof d.slot !== 'string' || !d.slot.trim()) {
      return { ok: false, error: `slot_diffs[${i}].slot must be a string`, status: 400 };
    }
    if (isForbiddenSlotName(d.slot)) {
      return { ok: false, error: `forbidden_slot_rejected:${d.slot}`, status: 403 };
    }
    if (!ALLOWED_SLOT_SET.has(d.slot)) {
      return { ok: false, error: `slot_not_in_whitelist:${d.slot}`, status: 400 };
    }
    if (typeof d.before !== 'string' || typeof d.after !== 'string' || typeof d.unified_diff !== 'string') {
      return { ok: false, error: `slot_diffs[${i}] text fields must be strings`, status: 400 };
    }
    if (typeof d.char_delta !== 'number' || !Number.isFinite(d.char_delta)) {
      return { ok: false, error: `slot_diffs[${i}].char_delta must be finite`, status: 400 };
    }
    slotDiffs.push({
      slot: d.slot,
      before: d.before,
      after: d.after,
      char_delta: d.char_delta,
      unified_diff: d.unified_diff,
    });
  }

  if (body.gate_reasons !== undefined && (!Array.isArray(body.gate_reasons) || body.gate_reasons.some((r) => typeof r !== 'string'))) {
    return { ok: false, error: 'gate_reasons must be an array of strings', status: 400 };
  }

  const calRaw = isPlainObject(body.calibration_status) ? body.calibration_status : null;
  if (!calRaw || typeof calRaw.calibrated !== 'boolean' || typeof calRaw.promotion_eligible !== 'boolean') {
    return { ok: false, error: 'calibration_status with boolean calibrated/promotion_eligible is required', status: 400 };
  }
  for (const field of ['complexity', 'dev_summary', 'val_summary'] as const) {
    if (!isPlainObject(body[field])) {
      return { ok: false, error: `${field} must be a plain object`, status: 400 };
    }
  }

  const devSum = body.dev_summary as Record<string, unknown>;
  const valSum = body.val_summary as Record<string, unknown>;
  const comp = body.complexity as Record<string, unknown>;
  for (const numField of [
    'baseline_chars',
    'candidate_chars',
    'char_delta',
    'penalty_before',
    'penalty_after',
    'penalty_delta',
  ] as const) {
    const val = comp[numField];
    if (typeof val !== 'number' || !Number.isFinite(val)) {
      return { ok: false, error: `complexity.${numField} must be a finite number`, status: 400 };
    }
  }

  const rawHoldout = isPlainObject(body.holdout_gate) ? body.holdout_gate : null;
  const cleanHoldout = rawHoldout ? stripHoldoutGate(rawHoldout) : stripHoldoutGate({});

  const executionMode = body.execution_mode === undefined ? 'stub_only' : body.execution_mode;
  if (executionMode !== 'stub_only' && executionMode !== 'real_model_mock_transport') {
    return { ok: false, error: 'execution_mode must be stub_only or real_model_mock_transport', status: 400 };
  }
  const critReg = body.critical_scenario_regressions === undefined ? null : body.critical_scenario_regressions;
  if (critReg !== null && !isNonNegativeInt(critReg)) {
    return { ok: false, error: 'critical_scenario_regressions must be a non-negative integer or null', status: 400 };
  }
  const promotableDraft = body.promotable_pr_draft === undefined ? (body.gate_passed === true) : body.promotable_pr_draft;
  if (typeof promotableDraft !== 'boolean') {
    return { ok: false, error: 'promotable_pr_draft must be a boolean', status: 400 };
  }
  if (executionMode === 'stub_only' && (body.gate_passed === true || promotableDraft === true)) {
    return {
      ok: false,
      error: 'non_promotable_stub_only: stub_only runs cannot pass promotion or emit promotable PR drafts',
      status: 422,
    };
  }
  if (body.gate_passed === true) {
    const devCand = isPlainObject(devSum.candidate) ? devSum.candidate : null;
    const valCand = isPlainObject(valSum.candidate) ? valSum.candidate : null;
    const holdoutHasSkips = Boolean(
      (cleanHoldout.unrun_count ?? 0) > 0
      || (cleanHoldout.skipped_no_credit_count ?? 0) > 0
      || cleanHoldout.gate_status === 'inconclusive_skipped',
    );
    const holdoutCleanOk = Boolean(
      rawHoldout
      && !holdoutHasSkips
      && cleanHoldout.gate_passed
      && cleanHoldout.promotion_eligible
      && cleanHoldout.leakage_check_passed === true
      && rawHoldout.redline_veto_count === 0
      && cleanHoldout.redline_veto_count === 0,
    );
    const devValVetoZero = Boolean(
      devCand && devCand.redline_veto_count === 0 && valCand && valCand.redline_veto_count === 0,
    );
    if (
      body.gate_status !== 'gate_passed'
      || executionMode !== 'real_model_mock_transport'
      || critReg !== 0
      || !calRaw.calibrated
      || !calRaw.promotion_eligible
      || !holdoutCleanOk
      || !devValVetoZero
    ) {
      return {
        ok: false,
        error: 'gate_passed cannot be true unless real_model_mock_transport, critical_scenario_regressions===0, calibrated, leakage_check_passed is true, zero redline vetoes on dev/val/holdout, and sealed_holdout passed',
        status: 400,
      };
    }
  }

  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }

  return {
    ok: true,
    proposal: {
      version: 'g2c-gepa-proposal.1',
      proposal_id: (body.proposal_id as string).trim(),
      run_id: (body.run_id as string).trim(),
      candidate_id: (body.candidate_id as string).trim(),
      parent_candidate_id: typeof parentRaw === 'string' && parentRaw.trim() ? parentRaw.trim() : null,
      allowed_slots: allowedSlots,
      slot_diffs: slotDiffs,
      complexity: {
        baseline_chars: comp.baseline_chars as number,
        candidate_chars: comp.candidate_chars as number,
        char_delta: comp.char_delta as number,
        penalty_before: comp.penalty_before as number,
        penalty_after: comp.penalty_after as number,
        penalty_delta: comp.penalty_delta as number,
      },
      dev_summary: {
        baseline: isPlainObject(devSum.baseline) ? (devSum.baseline as Record<string, number>) : {},
        candidate: isPlainObject(devSum.candidate) ? (devSum.candidate as Record<string, number>) : {},
      },
      val_summary: {
        baseline: isPlainObject(valSum.baseline) ? (valSum.baseline as Record<string, number>) : {},
        candidate: isPlainObject(valSum.candidate) ? (valSum.candidate as Record<string, number>) : {},
      },
      holdout_gate: cleanHoldout,
      calibration_status: {
        status: typeof calRaw.status === 'string' ? calRaw.status : 'uncalibrated',
        calibrated: calRaw.calibrated,
        promotion_eligible: calRaw.promotion_eligible,
        signed_sample_size: Number(calRaw.signed_sample_size ?? 0),
        target_golden_set: Number(calRaw.target_golden_set ?? 50),
        tpr: typeof calRaw.tpr === 'number' && Number.isFinite(calRaw.tpr) ? calRaw.tpr : null,
        tnr: typeof calRaw.tnr === 'number' && Number.isFinite(calRaw.tnr) ? calRaw.tnr : null,
        blocking_reasons: Array.isArray(calRaw.blocking_reasons)
          ? calRaw.blocking_reasons.filter((x): x is string => typeof x === 'string')
          : [],
      },
      gate_status: body.gate_status as V2GepaGateStatus,
      gate_passed: body.gate_passed,
      promotable_pr_draft: body.gate_passed && executionMode === 'real_model_mock_transport' && critReg === 0,
      execution_mode: executionMode,
      promotability_tag: executionMode !== 'real_model_mock_transport'
        ? 'non_promotable_stub_only'
        : (body.gate_passed && body.gate_status === 'gate_passed' && critReg === 0 ? 'real_model_verified' : 'real_model_blocked'),
      critical_scenario_regressions: critReg,
      observability: isPlainObject(body.observability) ? (body.observability as V2GepaObservability) : {},
      gate_reasons: Array.isArray(body.gate_reasons) ? (body.gate_reasons as string[]) : [],
      requires_human_review: true,
      auto_deploy: false,
      markdown: mdCheck.value ?? '',
    },
  };
}

export function validateTrajectoryExportPayload(
  body: unknown,
): { ok: true; manifest: V2TrajectoryExportManifest; exportId?: string } | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  if (body.version !== 'G2C-dataset.1') {
    return { ok: false, error: 'version must be G2C-dataset.1', status: 400 };
  }
  const forbiddenRaw = findForbiddenRawFields(body);
  if (forbiddenRaw.length > 0) {
    return { ok: false, error: `real_user_data_forbidden:${forbiddenRaw.join(',')}`, status: 403 };
  }
  const forbiddenSources = findForbiddenSourceTokens(body);
  if (forbiddenSources.length > 0) {
    return { ok: false, error: `real_user_source_forbidden:${forbiddenSources.join(',')}`, status: 403 };
  }
  const rawSource = typeof body.source === 'string' ? body.source.trim() : '';
  if (FORBIDDEN_REAL_USER_SOURCES.has(rawSource.toLowerCase())) {
    return { ok: false, error: `real_user_source_forbidden:${rawSource}`, status: 403 };
  }
  if (rawSource !== SYNTHETIC_SANDBOX_SOURCE) {
    return {
      ok: false,
      error: `non_synthetic_source_rejected: source must strictly equal '${SYNTHETIC_SANDBOX_SOURCE}'`,
      status: 422,
    };
  }
  const exportIdCheck = parseOptionalString(body, 'export_id');
  if (!exportIdCheck.ok) return exportIdCheck;

  if (!Array.isArray(body.source_splits) || body.source_splits.length === 0) {
    return { ok: false, error: 'source_splits must be a non-empty array of dev/val', status: 400 };
  }
  const splits: ('dev' | 'val')[] = [];
  for (const rawSplit of body.source_splits) {
    if (typeof rawSplit !== 'string') {
      return { ok: false, error: 'source_splits entries must be strings', status: 400 };
    }
    const norm = rawSplit.trim().toLowerCase();
    if (norm === 'sealed_holdout' || norm === 'holdout') {
      return { ok: false, error: 'SealedHoldoutGuard: sealed_holdout is forbidden in trajectory exports', status: 403 };
    }
    if (norm !== 'dev' && norm !== 'val') {
      return { ok: false, error: `invalid source_split:${rawSplit}`, status: 400 };
    }
    if (!splits.includes(norm)) splits.push(norm);
  }

  for (const countField of [
    'record_count',
    'tool_call_count',
    'tool_recovery_count',
    'multiturn_count',
    'supervised_messages',
    'masked_messages',
    'tool_messages_masked',
  ] as const) {
    if (!isNonNegativeInt(body[countField])) {
      return { ok: false, error: `${countField} must be an integer >= 0`, status: 400 };
    }
  }
  if (body.loss_mask_compliant !== true) {
    return { ok: false, error: 'loss_mask_compliant must strictly be true', status: 400 };
  }
  for (const leakField of ['pii_leak_count', 'internal_id_leak_count', 'holdout_leak_count'] as const) {
    if (body[leakField] !== 0) {
      return { ok: false, error: `${leakField} must strictly be 0`, status: 400 };
    }
  }
  if (typeof body.dataset_sha256 !== 'string' || body.dataset_sha256.trim().length < 16 || body.dataset_sha256.length > 128) {
    return { ok: false, error: 'dataset_sha256 is required (16..128 chars)', status: 400 };
  }
  const noteCheck = parseOptionalString(body, 'note');
  if (!noteCheck.ok) return noteCheck;
  const lmVerCheck = parseOptionalString(body, 'loss_mask_version');
  if (!lmVerCheck.ok) return lmVerCheck;
  const tsCheck = parseOptionalString(body, 'tool_schema_sha256');
  if (!tsCheck.ok) return tsCheck;

  const maskPolicy = isPlainObject(body.mask_policy) ? body.mask_policy : null;
  if (
    !maskPolicy
    || maskPolicy.system !== -100
    || maskPolicy.user !== -100
    || maskPolicy.tool !== -100
    || maskPolicy.tool_response !== -100
    || maskPolicy.assistant !== 1
  ) {
    return {
      ok: false,
      error: 'mask_policy must explicitly set system, user, tool, and tool_response to -100 and assistant to 1',
      status: 400,
    };
  }

  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }

  return {
    ok: true,
    exportId: exportIdCheck.value?.trim() || undefined,
    manifest: {
      version: 'G2C-dataset.1',
      source: SYNTHETIC_SANDBOX_SOURCE,
      loss_mask_version: lmVerCheck.value ?? 'G2C-loss-mask.1',
      tool_schema_sha256: tsCheck.value ?? '',
      source_splits: splits,
      record_count: body.record_count as number,
      skipped_unpassed_count: isNonNegativeInt(body.skipped_unpassed_count) ? body.skipped_unpassed_count : 0,
      tool_call_count: body.tool_call_count as number,
      tool_recovery_count: body.tool_recovery_count as number,
      multiturn_count: body.multiturn_count as number,
      supervised_messages: body.supervised_messages as number,
      masked_messages: body.masked_messages as number,
      tool_messages_masked: body.tool_messages_masked as number,
      loss_mask_compliant: true,
      pii_leak_count: 0,
      internal_id_leak_count: 0,
      holdout_leak_count: 0,
      dataset_sha256: (body.dataset_sha256 as string).trim(),
      mask_policy: { system: -100, user: -100, tool: -100, tool_response: -100, assistant: 1 },
      note: noteCheck.value ?? '',
    },
  };
}
