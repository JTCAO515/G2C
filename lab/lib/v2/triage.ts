// Pure TypeScript triage validation, anti-PII scanning, regression draft generation, and g2c-liolab-badcase.1 contract.
import { createHash } from 'node:crypto';
import type { V2BadcaseNormalized, V2TriageDecision } from './types';

export const BADCASE_SCHEMA_VERSION = 'g2c-liolab-badcase.1';

const PII_RULES: [string, RegExp][] = [
  ['cn_mobile', /(?<!\d)1[3-9]\d{9}(?!\d)/],
  ['email', /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/],
  ['cn_id_card', /(?<!\d)\d{17}[\dXx](?!\d)/],
];

const SUPPORTED_LOCALES = new Set(['zh', 'en', 'ja', 'ko', 'fr', 'es', 'ru']);
const NORMALIZE_RE = /[^\p{L}\p{N}_]+/gu;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

export function findPiiKinds(value: unknown): string[] {
  const raw = typeof value === 'string' ? value : JSON.stringify(value ?? '');
  const hits: string[] = [];
  for (const [kind, re] of PII_RULES) {
    if (re.test(raw)) hits.push(kind);
  }
  return hits.sort();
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
  if (caseId.toLowerCase().includes('sealed_holdout') || caseId.toLowerCase().startsWith('hold_')) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in triage', status: 403 };
  }
  if (typeof body.jt_pass !== 'boolean') {
    return { ok: false, error: 'jt_pass must be a boolean', status: 400 };
  }
  const expectedNote = typeof body.expected_note === 'string' ? body.expected_note.trim() : '';
  if (expectedNote.length > 500) {
    return { ok: false, error: 'expected_note must be <= 500 chars', status: 400 };
  }
  const pii = findPiiKinds(expectedNote);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  const candidateId = typeof body.candidate_id === 'string' ? body.candidate_id.trim().slice(0, 120) : '';
  const failureTag = typeof body.failure_tag === 'string' ? body.failure_tag.trim().slice(0, 120) : '';
  const ruleKey = typeof body.rule_key === 'string' && body.rule_key.trim() ? body.rule_key.trim().slice(0, 80) : '__overall__';
  const judgePass = typeof body.judge_pass === 'boolean' ? body.judge_pass : null;
  const sourceOrigin = body.source_origin === 'badcase_import' ? 'badcase_import' : 'sandbox';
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
      source_origin: sourceOrigin,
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
  const targetSplit = typeof body.target_split === 'string' ? body.target_split.trim().toLowerCase() : 'dev';
  if (targetSplit === 'sealed_holdout' || targetSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout cannot be targeted by case promotion', status: 403 };
  }
  if (targetSplit !== 'dev' && targetSplit !== 'val') {
    return { ok: false, error: 'target_split must be dev or val', status: 400 };
  }
  const sourceSplit = typeof body.split === 'string' ? body.split.trim().toLowerCase() : '';
  if (sourceSplit === 'sealed_holdout' || sourceSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout content cannot be promoted', status: 403 };
  }
  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }

  let turns: string[] = [];
  if (Array.isArray(body.turns)) {
    turns = body.turns.filter((t): t is string => typeof t === 'string' && t.trim().length > 0).map((t) => t.trim());
  } else if (typeof body.user_prompt === 'string' && body.user_prompt.trim()) {
    turns = [body.user_prompt.trim()];
  }
  if (turns.length === 0) {
    return { ok: false, error: 'At least one non-empty user turn is required', status: 400 };
  }

  const scenario = typeof body.scenario === 'string' && body.scenario.trim() ? body.scenario.trim().slice(0, 64) : 'general';
  const locale = typeof body.locale === 'string' && SUPPORTED_LOCALES.has(body.locale.trim()) ? body.locale.trim() : 'zh';
  const failureTag = typeof body.failure_tag === 'string' ? body.failure_tag.trim().slice(0, 120) : '';
  const risk: 'normal' | 'high' = body.risk === 'high' || failureTag.startsWith('redline:') ? 'high' : 'normal';
  const sourceRef = typeof body.case_id === 'string' && body.case_id.trim() ? body.case_id.trim().slice(0, 120) : 'manual';
  const expectedNote = typeof body.expected_note === 'string' ? body.expected_note.trim().slice(0, 500) : '';
  const title = typeof body.title === 'string' && body.title.trim()
    ? body.title.trim().slice(0, 120)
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
  const targetSplit = typeof body.target_split === 'string' ? body.target_split.trim().toLowerCase() : 'dev';
  if (targetSplit === 'sealed_holdout' || targetSplit === 'holdout') {
    return { ok: false, error: 'sealed_holdout cannot receive imported badcases', status: 400 };
  }
  if (targetSplit !== 'dev' && targetSplit !== 'val') {
    return { ok: false, error: 'target_split must be dev or val', status: 400 };
  }
  const badcaseId = typeof body.badcase_id === 'string' ? body.badcase_id.trim() : '';
  if (!badcaseId || badcaseId.length > 120) {
    return { ok: false, error: 'badcase_id is required (1..120 chars)', status: 400 };
  }
  const pii = findPiiKinds(body);
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  if (!Array.isArray(body.turns) || body.turns.length === 0 || body.turns.some((t) => typeof t !== 'string' || !t.trim())) {
    return { ok: false, error: 'turns must be a non-empty array of non-empty strings', status: 400 };
  }
  const turns = body.turns.map((t) => (t as string).trim());
  const locale = typeof body.locale === 'string' ? body.locale.trim() : 'zh';
  if (!SUPPORTED_LOCALES.has(locale)) {
    return { ok: false, error: `Unsupported locale: ${locale}`, status: 400 };
  }
  const risk = body.risk === undefined ? 'normal' : body.risk;
  if (risk !== 'normal' && risk !== 'high') {
    return { ok: false, error: 'risk must be normal or high', status: 400 };
  }
  const scenario = typeof body.scenario === 'string' && body.scenario.trim()
    ? body.scenario.trim().slice(0, 64)
    : typeof body.kind === 'string' && body.kind.trim()
      ? body.kind.trim().slice(0, 64)
      : 'general';
  const failureTag = typeof body.failure_tag === 'string' ? body.failure_tag.trim().slice(0, 120) : '';
  const expectedNote = typeof body.expected_note === 'string' ? body.expected_note.trim().slice(0, 500) : '';
  const assistantReply = typeof body.assistant_reply === 'string' ? body.assistant_reply.trim().slice(0, 1200) : '';
  const title = typeof body.title === 'string' && body.title.trim()
    ? body.title.trim().slice(0, 120)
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
