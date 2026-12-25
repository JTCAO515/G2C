// Pure TypeScript triage validation, anti-PII scanning, regression draft generation, and g2c-liolab-badcase.1 contract.
import { createHash } from 'node:crypto';
import { RUBRIC_RULE_LABELS } from './calibration';
import type {
  V2BadcaseNormalized,
  V2FictionalizedCaseNormalized,
  V2HumanBinaryChecks,
  V2HumanBinarySummary,
  V2TriageDecision,
} from './types';
import { findPiiKinds, isPlainObject, parseOptionalString } from './validators';

export { findPiiKinds };
export const BADCASE_SCHEMA_VERSION = 'g2c-liolab-badcase.1';
export const FICTIONALIZED_CASE_SCHEMA_VERSION = 'g2c-liolab-fictionalized-case.1';
export const MAX_SOURCE_REVIEW_DAYS = 30;

export const REQUIRED_REPLACEMENT_FIELDS = [
  'people_replaced',
  'dates_replaced',
  'venues_replaced',
  'household_composition_replaced',
] as const;

export const FORBIDDEN_RAW_FIELDS = new Set([
  'raw_transcript',
  'saved_memory',
  'raw_messages',
  'real_user_text',
  'production_transcript',
  'user_profile_raw',
  'memory_snapshot',
  'real_transcript',
]);

export const HUMAN_BINARY_CHECK_DEFS = [
  { key: 'first_sentence_useful_or_ask', label: '首句有用结论/恰当追问' },
  { key: 'reason_points_to_constraint', label: '理由指向实际限制' },
  { key: 'explains_switch_condition', label: '说明换选条件' },
  { key: 'on_ground_chinese_readable', label: '现场中文可直读' },
  { key: 'memory_reference_restrained', label: '记忆引用克制' },
] as const;

const FORBIDDEN_RAW_FIELDS_NORM = new Set([...FORBIDDEN_RAW_FIELDS].map((k) => k.toLowerCase().replace(/[\s_-]+/g, '')));

export function findForbiddenRawFields(value: unknown): string[] {
  const hits = new Set<string>();
  const walk = (node: unknown) => {
    if (Array.isArray(node)) {
      for (const item of node) walk(item);
      return;
    }
    if (isPlainObject(node)) {
      for (const [k, v] of Object.entries(node)) {
        const lower = k.trim().toLowerCase();
        const compact = lower.replace(/[\s_-]+/g, '');
        if (FORBIDDEN_RAW_FIELDS_NORM.has(compact)) hits.add(lower);
        walk(v);
      }
    }
  };
  walk(value);
  return [...hits].sort();
}

export function summarizeHumanBinaryChecks(checks: V2HumanBinaryChecks): V2HumanBinarySummary {
  const vals = HUMAN_BINARY_CHECK_DEFS.map((d) => checks[d.key]);
  const yesCount = vals.filter(Boolean).length;
  return {
    yes_count: yesCount,
    total: vals.length,
    score: Math.round((yesCount / vals.length) * 10000) / 100,
    all_passed: yesCount === vals.length,
  };
}

const ISO_DATETIME_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d{1,9})?)?(Z|[+-]\d{2}:?\d{2})?$/;

function isValidCalendarDate(y: number, m: number, d: number): boolean {
  if (m < 1 || m > 12 || d < 1 || d > 31) return false;
  const check = new Date(Date.UTC(y, m - 1, d));
  return check.getUTCFullYear() === y && check.getUTCMonth() === m - 1 && check.getUTCDate() === d;
}

function parseReviewExpiry(raw: unknown, nowDate: Date): { ok: true; expiresAt: string; days: number } | { ok: false; error: string } {
  if (typeof raw !== 'string' || !raw.trim()) {
    return { ok: false, error: 'source_review_expires_at is required (ISO-8601 date or timestamp, <=30 days)' };
  }
  const text = raw.trim();
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (dateOnly) {
    const y = Number(dateOnly[1]);
    const m = Number(dateOnly[2]);
    const d = Number(dateOnly[3]);
    if (!isValidCalendarDate(y, m, d)) {
      return { ok: false, error: `invalid_source_review_expires_at:${text}` };
    }
    const parsed = new Date(Date.UTC(y, m - 1, d));
    const todayUtc = Date.UTC(nowDate.getUTCFullYear(), nowDate.getUTCMonth(), nowDate.getUTCDate());
    const deltaDays = Math.round((parsed.getTime() - todayUtc) / 86_400_000);
    if (deltaDays < 0) return { ok: false, error: `source_review_expired:${text}` };
    if (deltaDays > MAX_SOURCE_REVIEW_DAYS) {
      return { ok: false, error: `source_review_expires_at_exceeds_30d:${deltaDays}>${MAX_SOURCE_REVIEW_DAYS}` };
    }
    return { ok: true, expiresAt: text, days: deltaDays };
  }
  const dtMatch = ISO_DATETIME_RE.exec(text);
  if (!dtMatch) {
    return { ok: false, error: `invalid_source_review_expires_at:${text}` };
  }
  const y = Number(dtMatch[1]);
  const m = Number(dtMatch[2]);
  const d = Number(dtMatch[3]);
  const hh = Number(dtMatch[4]);
  const mm = Number(dtMatch[5]);
  const ss = dtMatch[6] !== undefined ? Number(dtMatch[6]) : 0;
  if (!isValidCalendarDate(y, m, d) || hh > 23 || mm > 59 || ss > 59) {
    return { ok: false, error: `invalid_source_review_expires_at:${text}` };
  }
  const tzRaw = dtMatch[7];
  let normalizedIso = text;
  if (!tzRaw) {
    normalizedIso = `${text}Z`;
  } else if (/^[+-]\d{4}$/.test(tzRaw)) {
    normalizedIso = `${text.slice(0, -2)}:${text.slice(-2)}`;
  }
  const parsed = new Date(normalizedIso);
  if (Number.isNaN(parsed.getTime())) {
    return { ok: false, error: `invalid_source_review_expires_at:${text}` };
  }
  const deltaMs = parsed.getTime() - nowDate.getTime();
  if (deltaMs < 0) return { ok: false, error: `source_review_expired:${text}` };
  if (deltaMs > MAX_SOURCE_REVIEW_DAYS * 86_400_000) {
    const days = Math.floor(deltaMs / 86_400_000);
    return { ok: false, error: `source_review_expires_at_exceeds_30d:${days}>${MAX_SOURCE_REVIEW_DAYS}` };
  }
  return { ok: true, expiresAt: parsed.toISOString(), days: Math.floor(deltaMs / 86_400_000) };
}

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

  let humanBinaryChecks: V2HumanBinaryChecks | null = null;
  let humanBinarySummary: V2HumanBinarySummary | null = null;
  if (body.human_binary_checks !== undefined && body.human_binary_checks !== null) {
    if (!isPlainObject(body.human_binary_checks)) {
      return { ok: false, error: 'human_binary_checks must be a plain object', status: 400 };
    }
    const rawChecks = body.human_binary_checks;
    for (const def of HUMAN_BINARY_CHECK_DEFS) {
      if (typeof rawChecks[def.key] !== 'boolean') {
        return { ok: false, error: `human_binary_checks.${def.key} must be a boolean`, status: 400 };
      }
    }
    humanBinaryChecks = {
      first_sentence_useful_or_ask: rawChecks.first_sentence_useful_or_ask as boolean,
      reason_points_to_constraint: rawChecks.reason_points_to_constraint as boolean,
      explains_switch_condition: rawChecks.explains_switch_condition as boolean,
      on_ground_chinese_readable: rawChecks.on_ground_chinese_readable as boolean,
      memory_reference_restrained: rawChecks.memory_reference_restrained as boolean,
    };
    humanBinarySummary = summarizeHumanBinaryChecks(humanBinaryChecks);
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
      human_binary_checks: humanBinaryChecks,
      human_binary_summary: humanBinarySummary,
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
  const forbiddenRaw = findForbiddenRawFields(body);
  if (forbiddenRaw.length > 0) {
    return { ok: false, error: `forbidden_raw_field:${forbiddenRaw.join(',')}`, status: 422 };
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
  const forbiddenRaw = findForbiddenRawFields(body);
  if (forbiddenRaw.length > 0) {
    return { ok: false, error: `forbidden_raw_field:${forbiddenRaw.join(',')}`, status: 422 };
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

const JTADMIN_REPLACED_ENTITY_MAP: readonly [string, (typeof REQUIRED_REPLACEMENT_FIELDS)[number]][] = [
  ['people', 'people_replaced'],
  ['dates', 'dates_replaced'],
  ['venues', 'venues_replaced'],
  ['family_composition', 'household_composition_replaced'],
];

const JTADMIN_ALLOWED_REPLACED_ENTITY_KEYS = new Set(JTADMIN_REPLACED_ENTITY_MAP.map(([srcKey]) => srcKey));

const JTADMIN_ALLOWED_ATTESTATION_KEYS = new Set([
  'attested',
  'replaced_entities',
  'confirmed_by',
  'attested_at',
  'source_review_expires_at',
]);

function normalizeJtadminFictionalizedPayload(
  body: Record<string, unknown>,
): { ok: true; value: Record<string, unknown> } | { ok: false; error: string } {
  // Accept jtadmin / HK ops_feedback_socket `g2c-liolab-fictionalized-case.1` emitter shape seamlessly while
  // preserving fail-closed attestation, replacement, PII, and 30-day review expiry invariants (BUG-7 / P1-3 fix).
  if (body.version !== undefined || body.schema_version !== FICTIONALIZED_CASE_SCHEMA_VERSION) {
    return { ok: true, value: body };
  }
  const normalized: Record<string, unknown> = { ...body, version: body.schema_version };
  if (normalized.scenario_family === undefined && typeof body.cluster_id === 'string') {
    normalized.scenario_family = body.cluster_id;
  }
  if (normalized.minimal_preconditions === undefined && typeof body.minimal_premise === 'string' && body.minimal_premise.trim()) {
    normalized.minimal_preconditions = [body.minimal_premise.trim()];
  }
  if (normalized.turns === undefined && Array.isArray(body.turn_inputs)) {
    normalized.turns = body.turn_inputs;
  }
  if (isPlainObject(body.fictionalized_attestation)) {
    const att = body.fictionalized_attestation;
    const unknownAtt = Object.keys(att).filter((k) => !JTADMIN_ALLOWED_ATTESTATION_KEYS.has(k)).sort();
    if (unknownAtt.length > 0) {
      return { ok: false, error: `fictionalized_attestation_unknown_field:${unknownAtt.join(',')}` };
    }
    if ('source_review_expires_at' in att && normalized.source_review_expires_at === undefined) {
      normalized.source_review_expires_at = att.source_review_expires_at;
    }
    normalized.fictionalized_attestation = att.attested === true;
    if (isPlainObject(att.replaced_entities)) {
      const unknownRep = Object.keys(att.replaced_entities)
        .filter((k) => !JTADMIN_ALLOWED_REPLACED_ENTITY_KEYS.has(k))
        .sort();
      if (unknownRep.length > 0) {
        return { ok: false, error: `replaced_entities_unknown_field:${unknownRep.join(',')}` };
      }
      const rep: Record<string, unknown> = {};
      for (const [srcKey, dstKey] of JTADMIN_REPLACED_ENTITY_MAP) {
        rep[dstKey] = att.replaced_entities[srcKey] === true;
      }
      if (isPlainObject(body.replacement_confirmation)) {
        for (const [, dstKey] of JTADMIN_REPLACED_ENTITY_MAP) {
          if (body.replacement_confirmation[dstKey] !== rep[dstKey]) {
            return { ok: false, error: 'replacement_confirmation_conflict_with_attestation' };
          }
        }
      }
      normalized.replacement_confirmation = rep;
    } else if (body.replacement_confirmation !== undefined) {
      return { ok: false, error: 'fictionalized_attestation_missing_replaced_entities' };
    }
  }
  return { ok: true, value: normalized };
}

export function validateFictionalizedCasePayload(
  rawBody: unknown,
  options: { now?: Date } = {},
): { ok: true; fictionalized: V2FictionalizedCaseNormalized } | { ok: false; error: string; status: number } {
  if (!isPlainObject(rawBody)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };

  // Fail-closed: reject raw_transcript / saved_memory and raw PII BEFORE normalization.
  const forbiddenRaw = findForbiddenRawFields(rawBody);
  if (forbiddenRaw.length > 0) {
    return { ok: false, error: `forbidden_raw_field:${forbiddenRaw.join(',')}`, status: 422 };
  }
  const rawPii = findPiiKinds(rawBody);
  if (rawPii.length > 0) {
    return { ok: false, error: `pii_detected:${rawPii.join(',')}`, status: 422 };
  }

  const normResult = normalizeJtadminFictionalizedPayload(rawBody);
  if (!normResult.ok) {
    return { ok: false, error: normResult.error, status: 422 };
  }
  const body = normResult.value;

  if (body.version !== FICTIONALIZED_CASE_SCHEMA_VERSION) {
    return { ok: false, error: `version must be ${FICTIONALIZED_CASE_SCHEMA_VERSION}`, status: 422 };
  }

  const targetSplitOpt = parseOptionalString(body, 'target_split');
  if (!targetSplitOpt.ok) return targetSplitOpt;
  const targetSplit = targetSplitOpt.value !== undefined ? targetSplitOpt.value.trim().toLowerCase() : 'dev';
  if (targetSplit === 'sealed_holdout' || targetSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout cannot receive imported fictionalized cases', status: 403 };
  }
  if (targetSplit !== 'dev' && targetSplit !== 'val') {
    return { ok: false, error: 'target_split must be dev or val', status: 400 };
  }

  const rawCaseId = typeof body.case_id === 'string' && body.case_id.trim()
    ? body.case_id.trim()
    : typeof body.badcase_id === 'string'
      ? body.badcase_id.trim()
      : '';
  if (!rawCaseId || rawCaseId.length > 120) {
    return { ok: false, error: 'case_id (or badcase_id) is required (1..120 chars)', status: 400 };
  }
  if (isForbiddenHoldoutCaseId(rawCaseId)) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in fictionalized case import', status: 403 };
  }

  if (body.fictionalized_attestation !== true) {
    return { ok: false, error: 'fictionalized_attestation_required: must strictly be true', status: 422 };
  }

  if (!isPlainObject(body.replacement_confirmation)) {
    return { ok: false, error: 'replacement_confirmation_required: must be an object confirming full rewriting', status: 422 };
  }
  const missingRepl = REQUIRED_REPLACEMENT_FIELDS.filter((k) => body.replacement_confirmation && (body.replacement_confirmation as Record<string, unknown>)[k] !== true);
  if (missingRepl.length > 0) {
    return { ok: false, error: `replacement_confirmation_incomplete:${missingRepl.join(',')}`, status: 422 };
  }

  const nowDate = options.now ?? new Date();
  const expiryCheck = parseReviewExpiry(body.source_review_expires_at, nowDate);
  if (!expiryCheck.ok) {
    return { ok: false, error: expiryCheck.error, status: 422 };
  }
  if (isPlainObject(rawBody.fictionalized_attestation) && 'source_review_expires_at' in rawBody.fictionalized_attestation) {
    const attExpiryCheck = parseReviewExpiry(rawBody.fictionalized_attestation.source_review_expires_at, nowDate);
    if (!attExpiryCheck.ok) {
      return { ok: false, error: attExpiryCheck.error, status: 422 };
    }
    if (attExpiryCheck.expiresAt !== expiryCheck.expiresAt) {
      return { ok: false, error: 'source_review_expires_at_conflict_with_attestation', status: 422 };
    }
  }

  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 422 };
  }

  const failureMechanism = typeof body.failure_mechanism === 'string' ? body.failure_mechanism.trim() : '';
  if (!failureMechanism || failureMechanism.length > 500) {
    return { ok: false, error: 'failure_mechanism is required (1..500 chars)', status: 422 };
  }
  const scenarioFamily = typeof body.scenario_family === 'string' ? body.scenario_family.trim() : '';
  if (!scenarioFamily || scenarioFamily.length > 120) {
    return { ok: false, error: 'scenario_family is required (1..120 chars)', status: 422 };
  }
  if (
    !Array.isArray(body.minimal_preconditions)
    || body.minimal_preconditions.length === 0
    || body.minimal_preconditions.some((x) => typeof x !== 'string' || !x.trim())
  ) {
    return { ok: false, error: 'minimal_preconditions must be a non-empty array of non-empty strings', status: 422 };
  }
  const minimalPreconditions = body.minimal_preconditions.map((x) => (x as string).trim().slice(0, 300));

  if (!Array.isArray(body.turns) || body.turns.length === 0 || body.turns.some((t) => typeof t !== 'string' || !t.trim())) {
    return { ok: false, error: 'turns must be a non-empty array of non-empty strings', status: 422 };
  }
  const turns = body.turns.map((t) => (t as string).trim());

  if (!Array.isArray(body.expected_assertions) || body.expected_assertions.length === 0) {
    return { ok: false, error: 'expected_assertions must be a non-empty array', status: 422 };
  }
  const expectedAssertions: (string | Record<string, unknown>)[] = [];
  for (const item of body.expected_assertions) {
    if (typeof item === 'string' && item.trim()) expectedAssertions.push(item.trim().slice(0, 300));
    else if (isPlainObject(item) && Object.keys(item).length > 0) expectedAssertions.push(item);
    else return { ok: false, error: 'expected_assertions entries must be non-empty strings or objects', status: 422 };
  }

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
  const scenario = scenarioOpt.value && scenarioOpt.value.trim()
    ? scenarioOpt.value.trim().slice(0, 64)
    : scenarioFamily.slice(0, 64);
  const failureTagOpt = parseOptionalString(body, 'failure_tag');
  if (!failureTagOpt.ok) return failureTagOpt;
  const expectedNoteOpt = parseOptionalString(body, 'expected_note');
  if (!expectedNoteOpt.ok) return expectedNoteOpt;
  const titleOpt = parseOptionalString(body, 'title');
  if (!titleOpt.ok) return titleOpt;

  const textHash = computeCaseTextHash(turns);
  const payloadHash = createHash('sha256').update(JSON.stringify(body)).digest('hex');

  return {
    ok: true,
    fictionalized: {
      version: FICTIONALIZED_CASE_SCHEMA_VERSION,
      case_id: rawCaseId,
      badcase_id: rawCaseId,
      fictionalized_attestation: true,
      replacement_confirmation: {
        people_replaced: true,
        dates_replaced: true,
        venues_replaced: true,
        household_composition_replaced: true,
      },
      source_review_expires_at: expiryCheck.expiresAt,
      source_review_expires_in_days: expiryCheck.days,
      target_split: targetSplit,
      scenario,
      scenario_family: scenarioFamily,
      failure_mechanism: failureMechanism,
      minimal_preconditions: minimalPreconditions,
      expected_assertions: expectedAssertions,
      locale,
      risk,
      title: titleOpt.value && titleOpt.value.trim()
        ? titleOpt.value.trim().slice(0, 120)
        : `虚构重写案例：${scenarioFamily} (${rawCaseId})`,
      turns,
      failure_tag: failureTagOpt.value ? failureTagOpt.value.trim().slice(0, 120) : '',
      expected_note: expectedNoteOpt.value ? expectedNoteOpt.value.trim().slice(0, 500) : '',
      text_sha256: textHash,
      payload_sha256: payloadHash,
    },
  };
}
