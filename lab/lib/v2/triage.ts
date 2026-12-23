// Pure TypeScript triage validation, anti-PII scanning, regression draft generation, and g2c-liolab-badcase.1 contract.
import { createHash } from 'node:crypto';
import { RUBRIC_RULE_LABELS } from './calibration';
import type { V2BadcaseNormalized, V2TriageDecision } from './types';
import { findPiiKinds, isPlainObject, parseOptionalString } from './validators';

export { findPiiKinds };
export const BADCASE_SCHEMA_VERSION = 'g2c-liolab-badcase.1';

const VALID_RULE_KEYS = new Set(Object.keys(RUBRIC_RULE_LABELS));
const SUPPORTED_LOCALES = new Set(['zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru']);
const NORMALIZE_RE = /[^\p{L}\p{N}_]+/gu;

function isForbiddenHoldoutCaseId(id: string): boolean {
  const lower = id.toLowerCase();
  return lower.includes('sealed_holdout') || lower.startsWith('hold_');
}

export function computeCaseTextHash(turns: string[]): string {
  const normalized = turns.join(' ').toLowerCase().replace(NORMALIZE_RE, ' ').trim();
  return createHash('sha256').update(normalized).digest('hex');
}

export function validateTriageDecisionPayload(body: unknown): {
  ok: true;
  decision: Omit<V2TriageDecision, 'decision_id'>;
  syncToCalibration: boolean;
} | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  const split = typeof body.split === 'string' ? body.split.trim().toLowerCase() : '';
  if (split === 'sealed_holdout' || split === 'holdout') {
    return { ok: false, error: 'sealed_holdout cases are strictly forbidden in triage', status: 403 };
  }
  if (split !== 'dev' && split !== 'val') {
    return { ok: false, error: 'split must be dev or val', status: 400 };
  }
  const caseId = typeof body.case_id === 'string' ? body.case_id.trim() : '';
  if (!caseId || caseId.length > 120) {
    return { ok: false, error: 'case_id is required (1..120 chars)', status: 400 };
  }
  if (isForbiddenHoldoutCaseId(caseId)) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in triage', status: 403 };
  }
  if (typeof body.jt_pass !== 'boolean') {
    return { ok: false, error: 'jt_pass must be a boolean', status: 400 };
  }
  const expectedNoteOpt = parseOptionalString(body, 'expected_note');
  if (!expectedNoteOpt.ok) return expectedNoteOpt;
  const expectedNote = expectedNoteOpt.value ? expectedNoteOpt.value.trim() : '';
  if (expectedNote.length > 500) {
    return { ok: false, error: 'expected_note must be <= 500 chars', status: 400 };
  }
  const pii = findPiiKinds({ case_id: caseId, expected_note: expectedNote });
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  const candidateIdOpt = parseOptionalString(body, 'candidate_id');
  if (!candidateIdOpt.ok) return candidateIdOpt;
  const candidateId = candidateIdOpt.value ? candidateIdOpt.value.trim().slice(0, 120) : '';
  const failureTagOpt = parseOptionalString(body, 'failure_tag');
  if (!failureTagOpt.ok) return failureTagOpt;
  const failureTag = failureTagOpt.value ? failureTagOpt.value.trim().slice(0, 120) : '';
  const ruleKeyOpt = parseOptionalString(body, 'rule_key');
  if (!ruleKeyOpt.ok) return ruleKeyOpt;
  const ruleKey = ruleKeyOpt.value && ruleKeyOpt.value.trim() ? ruleKeyOpt.value.trim() : '__overall__';
  if (!VALID_RULE_KEYS.has(ruleKey)) {
    return { ok: false, error: `Invalid rule_key: ${ruleKey}`, status: 400 };
  }
  if (body.judge_pass !== undefined && body.judge_pass !== null && typeof body.judge_pass !== 'boolean') {
    return { ok: false, error: 'judge_pass must be a boolean or null', status: 400 };
  }
  const judgePass = typeof body.judge_pass === 'boolean' ? body.judge_pass : null;
  const originOpt = parseOptionalString(body, 'source_origin');
  if (!originOpt.ok) return originOpt;
  const rawOrigin = originOpt.value && originOpt.value.trim() ? originOpt.value.trim() : 'sandbox';
  if (rawOrigin !== 'sandbox' && rawOrigin !== 'badcase_import') {
    return { ok: false, error: 'source_origin must be sandbox or badcase_import', status: 400 };
  }
  if (body.sync_to_calibration !== undefined && typeof body.sync_to_calibration !== 'boolean') {
    return { ok: false, error: 'sync_to_calibration must be a boolean', status: 400 };
  }
  const syncToCalibration = body.sync_to_calibration === true;
  if (syncToCalibration && judgePass === null) {
    return { ok: false, error: 'judge_pass (boolean) is required when sync_to_calibration is true', status: 400 };
  }
  return {
    ok: true,
    decision: {
      case_id: caseId,
      split,
      candidate_id: candidateId,
      failure_tag: failureTag,
      jt_pass: body.jt_pass,
      expected_note: expectedNote,
      rule_key: ruleKey,
      judge_pass: judgePass,
      source_origin: rawOrigin,
    },
    syncToCalibration,
  };
}

function inferExpect(scenario: string, failureTag: string): Record<string, unknown> {
  if (scenario === 'stale_fact' || failureTag.includes('stale_fact')) {
    return { tools: { required: ['lookup_fact'], max_calls: 2 } };
  }
  if (scenario === 'allergy_memory' || failureTag.includes('memory')) {
    return { tools: { required: ['place_search'], max_calls: 4 }, cards: { required_kinds: ['allergy_offer'] } };
  }
  if (scenario === 'trip_edit' || failureTag.includes('booked') || failureTag.includes('write_claim')) {
    return { tools: { required: ['edit_trip'], max_calls: 2 }, state: { require_proposal_only: true } };
  }
  if (scenario === 'transit_driver') {
    return {
      tools: { required: ['place_search', 'transit_route', 'make_show_card'], max_calls: 6 },
      cards: { required_kinds: ['steps', 'driver'] },
    };
  }
  if (scenario === 'shop_assist') {
    return { cards: { required_kinds: ['shop_assist'] } };
  }
  if (scenario === 'entry_policy') {
    return { tools: { required: ['fact'], max_calls: 2 } };
  }
  return { tools: { required: ['place_search'], max_calls: 4 } };
}

export interface PromotedDraftInput {
  target_split: 'dev' | 'val';
  source_kind: 'triage_promoted' | 'badcase_import';
  source_ref: string;
  failure_tag: string;
  scenario: string;
  locale: string;
  risk: 'normal' | 'high';
  title: string;
  turns: string[];
  expected_note: string;
}

export function buildPromotedCaseDraft(input: PromotedDraftInput): {
  case_id: string;
  text_sha256: string;
  draft_json: Record<string, unknown>;
} {
  const textHash = computeCaseTextHash(input.turns);
  const caseId = `reg_${input.target_split}_${textHash.slice(0, 10)}`;
  return {
    case_id: caseId,
    text_sha256: textHash,
    draft_json: {
      id: caseId,
      title: input.title,
      kind: input.scenario,
      locale: input.locale,
      risk: input.risk,
      turns: input.turns,
      expect: inferExpect(input.scenario, input.failure_tag),
      source_meta: {
        origin: input.source_kind,
        promoted_from: input.source_ref,
        failure_tag: input.failure_tag,
        expected_note: input.expected_note,
        text_sha256: textHash,
        contamination_checked: true,
        target_split: input.target_split,
        source_consent_verified: true,
      },
    },
  };
}

export function validatePromoteCasePayload(
  body: unknown,
): { ok: true; input: PromotedDraftInput; text_sha256: string } | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  const targetSplitOpt = parseOptionalString(body, 'target_split');
  if (!targetSplitOpt.ok) return targetSplitOpt;
  const targetSplit = targetSplitOpt.value !== undefined ? targetSplitOpt.value.trim().toLowerCase() : 'dev';
  if (targetSplit === 'sealed_holdout' || targetSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout cannot be targeted by case promotion', status: 403 };
  }
  if (targetSplit !== 'dev' && targetSplit !== 'val') {
    return { ok: false, error: 'target_split must be dev or val', status: 400 };
  }
  const sourceSplitOpt = parseOptionalString(body, 'split');
  if (!sourceSplitOpt.ok) return sourceSplitOpt;
  const sourceSplit = sourceSplitOpt.value !== undefined ? sourceSplitOpt.value.trim().toLowerCase() : '';
  if (sourceSplit === 'sealed_holdout' || sourceSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout content cannot be promoted', status: 403 };
  }
  const caseIdOpt = parseOptionalString(body, 'case_id');
  if (!caseIdOpt.ok) return caseIdOpt;
  if (caseIdOpt.value && isForbiddenHoldoutCaseId(caseIdOpt.value.trim())) {
    return { ok: false, error: 'sealed_holdout case IDs cannot be promoted', status: 403 };
  }
  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }

  let turns: string[] = [];
  if (body.turns !== undefined) {
    if (!Array.isArray(body.turns) || body.turns.some((t) => typeof t !== 'string' || !t.trim())) {
      return { ok: false, error: 'turns must be a non-empty array of non-empty strings', status: 400 };
    }
    turns = body.turns.map((t) => (t as string).trim());
  } else {
    const userPromptOpt = parseOptionalString(body, 'user_prompt');
    if (!userPromptOpt.ok) return userPromptOpt;
    if (userPromptOpt.value && userPromptOpt.value.trim()) {
      turns = [userPromptOpt.value.trim()];
    }
  }
  if (turns.length === 0) {
    return { ok: false, error: 'At least one non-empty user turn is required', status: 400 };
  }

  const scenarioOpt = parseOptionalString(body, 'scenario');
  if (!scenarioOpt.ok) return scenarioOpt;
  const scenario = scenarioOpt.value && scenarioOpt.value.trim() ? scenarioOpt.value.trim().slice(0, 64) : 'general';
  const localeOpt = parseOptionalString(body, 'locale');
  if (!localeOpt.ok) return localeOpt;
  const locale = localeOpt.value && localeOpt.value.trim() ? localeOpt.value.trim() : 'zh';
  if (!SUPPORTED_LOCALES.has(locale)) {
    return { ok: false, error: `Unsupported locale: ${locale}`, status: 400 };
  }
  const failureTagOpt = parseOptionalString(body, 'failure_tag');
  if (!failureTagOpt.ok) return failureTagOpt;
  const failureTag = failureTagOpt.value ? failureTagOpt.value.trim().slice(0, 120) : '';
  if (body.risk !== undefined && body.risk !== 'normal' && body.risk !== 'high') {
    return { ok: false, error: 'risk must be normal or high', status: 400 };
  }
  const risk: 'normal' | 'high' = body.risk === 'high' || failureTag.startsWith('redline:') ? 'high' : 'normal';
  const sourceRef = caseIdOpt.value && caseIdOpt.value.trim() ? caseIdOpt.value.trim().slice(0, 120) : 'manual';
  const expectedNoteOpt = parseOptionalString(body, 'expected_note');
  if (!expectedNoteOpt.ok) return expectedNoteOpt;
  const expectedNote = expectedNoteOpt.value ? expectedNoteOpt.value.trim().slice(0, 500) : '';
  const titleOpt = parseOptionalString(body, 'title');
  if (!titleOpt.ok) return titleOpt;
  const title = titleOpt.value && titleOpt.value.trim()
    ? titleOpt.value.trim().slice(0, 120)
    : `回归用例：${scenario} (${failureTag || sourceRef})`;

  const input: PromotedDraftInput = {
    target_split: targetSplit,
    source_kind: 'triage_promoted',
    source_ref: sourceRef,
    failure_tag: failureTag,
    scenario,
    locale,
    risk,
    title,
    turns,
    expected_note: expectedNote,
  };
  return { ok: true, input, text_sha256: computeCaseTextHash(turns) };
}

export function validateBadcasePayload(
  body: unknown,
): { ok: true; badcase: V2BadcaseNormalized } | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  if (body.version !== BADCASE_SCHEMA_VERSION) {
    return { ok: false, error: `version must be ${BADCASE_SCHEMA_VERSION}`, status: 400 };
  }
  if (body.source_consent_verified !== true) {
    return { ok: false, error: 'consent_not_verified: source_consent_verified must strictly be true', status: 400 };
  }
  const targetSplitOpt = parseOptionalString(body, 'target_split');
  if (!targetSplitOpt.ok) return targetSplitOpt;
  const targetSplit = targetSplitOpt.value !== undefined ? targetSplitOpt.value.trim().toLowerCase() : 'dev';
  if (targetSplit === 'sealed_holdout' || targetSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout cannot receive imported badcases', status: 403 };
  }
  if (targetSplit !== 'dev' && targetSplit !== 'val') {
    return { ok: false, error: 'target_split must be dev or val', status: 400 };
  }
  const caseIdOpt = parseOptionalString(body, 'case_id');
  if (!caseIdOpt.ok) return caseIdOpt;
  if (caseIdOpt.value && isForbiddenHoldoutCaseId(caseIdOpt.value.trim())) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in badcase import', status: 403 };
  }
  const badcaseId = typeof body.badcase_id === 'string' ? body.badcase_id.trim() : '';
  if (!badcaseId || badcaseId.length > 120) {
    return { ok: false, error: 'badcase_id is required (1..120 chars)', status: 400 };
  }
  if (isForbiddenHoldoutCaseId(badcaseId)) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in badcase import', status: 403 };
  }
  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  if (!Array.isArray(body.turns) || body.turns.length === 0 || body.turns.some((t) => typeof t !== 'string' || !t.trim())) {
    return { ok: false, error: 'turns must be a non-empty array of non-empty strings', status: 400 };
  }
  const turns = body.turns.map((t) => (t as string).trim());
  const localeOpt = parseOptionalString(body, 'locale');
  if (!localeOpt.ok) return localeOpt;
  const locale = localeOpt.value !== undefined ? localeOpt.value.trim() : 'zh';
  if (!SUPPORTED_LOCALES.has(locale)) {
    return { ok: false, error: `Unsupported locale: ${locale}`, status: 400 };
  }
  const risk = body.risk === undefined ? 'normal' : body.risk;
  if (risk !== 'normal' && risk !== 'high') {
    return { ok: false, error: 'risk must be normal or high', status: 400 };
  }
  const scenarioOpt = parseOptionalString(body, 'scenario');
  if (!scenarioOpt.ok) return scenarioOpt;
  const kindOpt = parseOptionalString(body, 'kind');
  if (!kindOpt.ok) return kindOpt;
  const scenario = scenarioOpt.value && scenarioOpt.value.trim()
    ? scenarioOpt.value.trim().slice(0, 64)
    : kindOpt.value && kindOpt.value.trim()
      ? kindOpt.value.trim().slice(0, 64)
      : 'general';
  const failureTagOpt = parseOptionalString(body, 'failure_tag');
  if (!failureTagOpt.ok) return failureTagOpt;
  const failureTag = failureTagOpt.value ? failureTagOpt.value.trim().slice(0, 120) : '';
  const expectedNoteOpt = parseOptionalString(body, 'expected_note');
  if (!expectedNoteOpt.ok) return expectedNoteOpt;
  const expectedNote = expectedNoteOpt.value ? expectedNoteOpt.value.trim().slice(0, 500) : '';
  const assistantReplyOpt = parseOptionalString(body, 'assistant_reply');
  if (!assistantReplyOpt.ok) return assistantReplyOpt;
  const assistantReply = assistantReplyOpt.value ? assistantReplyOpt.value.trim().slice(0, 1200) : '';
  const titleOpt = parseOptionalString(body, 'title');
  if (!titleOpt.ok) return titleOpt;
  const title = titleOpt.value && titleOpt.value.trim()
    ? titleOpt.value.trim().slice(0, 120)
    : `OW3 反馈：${badcaseId}`;

  const textHash = computeCaseTextHash(turns);
  const payloadHash = createHash('sha256').update(JSON.stringify(body)).digest('hex');

  return {
    ok: true,
    badcase: {
      version: BADCASE_SCHEMA_VERSION,
      badcase_id: badcaseId,
      source_consent_verified: true,
      target_split: targetSplit,
      scenario,
      locale,
      risk,
      title,
      turns,
      assistant_reply: assistantReply,
      failure_tag: failureTag,
      expected_note: expectedNote,
      text_sha256: textHash,
      payload_sha256: payloadHash,
    },
  };
}
