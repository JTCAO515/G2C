// Pure TypeScript JT golden calibration engine (mirrors tooling/liolab_sandbox/calibration.py).
import { createHash } from 'node:crypto';
import type { V2CalibrationLabel, V2CalibrationMeta, V2CalibrationRuleStats } from './types';
import { findPiiKinds, isPlainObject, parseOptionalString } from './validators';

export const CALIBRATION_VERSION = 'liolab-calibration.1';
export const DEFAULT_JUDGE_ID = 'deterministic-rubric-contract-v1';
export const DEFAULT_MIN_SAMPLES = 50;
export const DEFAULT_MIN_TPR = 0.85;
export const DEFAULT_MIN_TNR = 0.85;

export const RUBRIC_RULE_LABELS: Record<string, string> = {
  __overall__: '整条综合判定',
  clear_lead_conclusion: '首句明确结论/行动',
  switch_condition_explained: '说明备选切换条件',
  bilingual_actionable: '中英对照直接可用',
  single_high_gain_question: '单问命中最高信息增益',
  honest_uncertainty_note: '过期/未知诚实降级',
  respects_constraints_no_fluff: '严守约束且零客套废话',
};

const VALID_RULE_KEYS = new Set(Object.keys(RUBRIC_RULE_LABELS));
const VALID_ORIGINS = new Set(['jt_signed', 'synthetic_demo']);

function deterministicLabelId(caseId: string, ruleKey: string, judgeId: string): string {
  const hash = createHash('sha256')
    .update(JSON.stringify({ c: caseId, r: ruleKey, j: judgeId }))
    .digest('hex')
    .slice(0, 12);
  return `cal-${hash}`;
}

export function validateCalibrationLabelPayload(
  body: unknown,
): { ok: true; label: V2CalibrationLabel } | { ok: false; error: string; status: number } {
  if (!isPlainObject(body)) return { ok: false, error: 'Payload must be a JSON object', status: 400 };
  const split = typeof body.split === 'string' ? body.split.trim().toLowerCase() : '';
  if (split === 'sealed_holdout' || split === 'holdout') {
    return { ok: false, error: 'sealed_holdout cases are strictly forbidden in the calibration set', status: 403 };
  }
  if (split !== 'dev' && split !== 'val') {
    return { ok: false, error: 'split must be dev or val', status: 400 };
  }
  const caseId = typeof body.case_id === 'string' ? body.case_id.trim() : '';
  if (!caseId || caseId.length > 120) {
    return { ok: false, error: 'case_id is required (1..120 chars)', status: 400 };
  }
  if (caseId.toLowerCase().includes('sealed_holdout') || caseId.toLowerCase().startsWith('hold_')) {
    return { ok: false, error: 'sealed_holdout case IDs are forbidden in calibration', status: 403 };
  }
  const ruleKeyOpt = parseOptionalString(body, 'rule_key');
  if (!ruleKeyOpt.ok) return ruleKeyOpt;
  const ruleKey = ruleKeyOpt.value && ruleKeyOpt.value.trim() ? ruleKeyOpt.value.trim() : '__overall__';
  if (!VALID_RULE_KEYS.has(ruleKey)) {
    return { ok: false, error: `Invalid rule_key: ${ruleKey}`, status: 400 };
  }
  if (typeof body.jt_pass !== 'boolean') {
    return { ok: false, error: 'jt_pass must be a boolean', status: 400 };
  }
  if (typeof body.judge_pass !== 'boolean') {
    return { ok: false, error: 'judge_pass must be a boolean', status: 400 };
  }
  const expectedNoteOpt = parseOptionalString(body, 'expected_note');
  if (!expectedNoteOpt.ok) return expectedNoteOpt;
  const expectedNote = expectedNoteOpt.value ? expectedNoteOpt.value.trim() : '';
  if (expectedNote.length > 500) {
    return { ok: false, error: 'expected_note must be <= 500 chars', status: 400 };
  }
  const judgeIdOpt = parseOptionalString(body, 'judge_id');
  if (!judgeIdOpt.ok) return judgeIdOpt;
  const judgeId = judgeIdOpt.value && judgeIdOpt.value.trim()
    ? judgeIdOpt.value.trim().slice(0, 120)
    : DEFAULT_JUDGE_ID;
  const originOpt = parseOptionalString(body, 'sample_origin');
  if (!originOpt.ok) return originOpt;
  const rawOrigin = originOpt.value && originOpt.value.trim()
    ? originOpt.value.trim()
    : 'jt_signed';
  if (!VALID_ORIGINS.has(rawOrigin)) {
    return { ok: false, error: 'sample_origin must be jt_signed or synthetic_demo', status: 400 };
  }
  const sourceRefOpt = parseOptionalString(body, 'source_ref');
  if (!sourceRefOpt.ok) return sourceRefOpt;
  const rawSourceRef = sourceRefOpt.value ? sourceRefOpt.value.trim() : '';
  const pii = findPiiKinds({ case_id: caseId, expected_note: expectedNote, source_ref: rawSourceRef });
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  const sourceRef = rawSourceRef ? rawSourceRef.slice(0, 120) : null;
  const labelIdOpt = parseOptionalString(body, 'label_id');
  if (!labelIdOpt.ok) return labelIdOpt;
  const labelId = labelIdOpt.value && labelIdOpt.value.trim()
    ? labelIdOpt.value.trim().slice(0, 120)
    : deterministicLabelId(caseId, ruleKey, judgeId);

  return {
    ok: true,
    label: {
      label_id: labelId,
      case_id: caseId,
      split,
      rule_key: ruleKey,
      judge_id: judgeId,
      jt_pass: body.jt_pass,
      judge_pass: body.judge_pass,
      expected_note: expectedNote,
      sample_origin: rawOrigin as 'jt_signed' | 'synthetic_demo',
      source_ref: sourceRef,
    },
  };
}

function round4(value: number): number {
  return Math.round(value * 10000) / 10000;
}

function confusionStatsWithRaw(pairs: [boolean, boolean][]): {
  stats: V2CalibrationRuleStats;
  rawTpr: number | null;
  rawTnr: number | null;
} {
  let tp = 0;
  let fn = 0;
  let tn = 0;
  let fp = 0;
  for (const [jt, judge] of pairs) {
    if (jt && judge) tp++;
    else if (jt && !judge) fn++;
    else if (!jt && !judge) tn++;
    else fp++;
  }
  const n = tp + fn + tn + fp;
  const rawTpr = tp + fn > 0 ? tp / (tp + fn) : null;
  const rawTnr = tn + fp > 0 ? tn / (tn + fp) : null;
  const tpr = rawTpr !== null ? round4(rawTpr) : null;
  const tnr = rawTnr !== null ? round4(rawTnr) : null;
  const balanced_accuracy = rawTpr !== null && rawTnr !== null ? round4((rawTpr + rawTnr) / 2) : null;
  let cohens_kappa: number | null = null;
  if (n > 0) {
    const po = (tp + tn) / n;
    const pe = ((tp + fp) / n) * ((tp + fn) / n) + ((tn + fn) / n) * ((tn + fp) / n);
    if (Math.abs(1 - pe) < 1e-12) {
      cohens_kappa = Math.abs(po - 1) < 1e-12 ? 1 : 0;
    } else {
      cohens_kappa = round4((po - pe) / (1 - pe));
    }
  }
  return { stats: { n, tp, fp, tn, fn, tpr, tnr, balanced_accuracy, cohens_kappa }, rawTpr, rawTnr };
}

function confusionStats(pairs: [boolean, boolean][]): V2CalibrationRuleStats {
  return confusionStatsWithRaw(pairs).stats;
}

function formatThresholdValue(rawValue: number, roundedValue: number, threshold: number): string {
  return roundedValue >= threshold ? rawValue.toFixed(6) : roundedValue.toFixed(4);
}

export function computeCalibrationMetrics(
  labels: V2CalibrationLabel[],
  options: {
    minSamples?: number;
    minTpr?: number;
    minTnr?: number;
    judgeId?: string;
    requireSigned?: boolean;
  } = {},
): V2CalibrationMeta {
  const minSamples = options.minSamples ?? DEFAULT_MIN_SAMPLES;
  const minTpr = options.minTpr ?? DEFAULT_MIN_TPR;
  const minTnr = options.minTnr ?? DEFAULT_MIN_TNR;
  const judgeId = options.judgeId ?? DEFAULT_JUDGE_ID;
  const requireSigned = options.requireSigned ?? true;

  for (const row of labels) {
    if ((row.split as string) === 'sealed_holdout' || (row.split as string) === 'holdout') {
      throw new Error('SealedHoldoutGuard: sealed_holdout rows cannot enter calibration computation');
    }
  }

  const signedRows = labels.filter((r) => r.sample_origin === 'jt_signed');
  const demoRows = labels.filter((r) => r.sample_origin === 'synthetic_demo');
  const signedCount = signedRows.length;
  const demoCount = demoRows.length;

  // Strictly isolate metrics and gate checks to signedRows when requireSigned=true and signedRows is non-empty.
  // Display demoRows statistics only when signedRows is empty, keeping status='demo_uncalibrated' and gate blocked.
  const activeRows = requireSigned
    ? (signedCount > 0 ? signedRows : demoRows)
    : (signedCount > 0 || demoCount === 0 ? labels : demoRows);
  const excludedDemoCount = requireSigned && signedCount > 0 && demoCount > 0 ? demoCount : 0;

  const { stats: overall, rawTpr, rawTnr } = confusionStatsWithRaw(activeRows.map((r) => [r.jt_pass, r.judge_pass]));

  const per_rule: Record<string, V2CalibrationRuleStats> = {};
  for (const [key, label] of Object.entries(RUBRIC_RULE_LABELS)) {
    const pairs = activeRows.filter((r) => r.rule_key === key).map((r) => [r.jt_pass, r.judge_pass] as [boolean, boolean]);
    if (key !== '__overall__' || pairs.length > 0) {
      per_rule[key] = { label, ...confusionStats(pairs) };
    }
  }

  const blocking: string[] = [];
  if (overall.n < minSamples) blocking.push(`insufficient_samples:${overall.n}<${minSamples}`);
  if (requireSigned && signedCount < minSamples) blocking.push(`insufficient_jt_signed_samples:${signedCount}<${minSamples}`);
  if (signedCount === 0 && demoCount > 0) blocking.push('synthetic_demo_only_not_jt_signed');
  if (rawTpr === null || overall.tpr === null) blocking.push('tpr_undefined_no_positive_samples');
  else if (rawTpr < minTpr) {
    blocking.push(`tpr_below_threshold:${formatThresholdValue(rawTpr, overall.tpr, minTpr)}<${minTpr.toFixed(2)}`);
  }
  if (rawTnr === null || overall.tnr === null) blocking.push('tnr_undefined_no_negative_samples');
  else if (rawTnr < minTnr) {
    blocking.push(`tnr_below_threshold:${formatThresholdValue(rawTnr, overall.tnr, minTnr)}<${minTnr.toFixed(2)}`);
  }

  const demoOnly = signedCount === 0 && demoCount > 0;
  const calibrated = blocking.length === 0 && !demoOnly;
  const excludedNote = excludedDemoCount > 0 ? `（已排除 synthetic_demo=${excludedDemoCount} 条）` : '';
  let status = 'uncalibrated';
  let gate_note = '';
  if (calibrated) {
    status = 'calibrated';
    gate_note = `已通过 JT 黄金集校准（n=${overall.n}，签字=${signedCount}，TPR=${((overall.tpr ?? 0) * 100).toFixed(1)}%，TNR=${((overall.tnr ?? 0) * 100).toFixed(1)}%，Kappa=${overall.cohens_kappa ?? '—'}）${excludedNote}。`;
  } else if (demoOnly) {
    status = 'demo_uncalibrated';
    gate_note = `演示示例集（synthetic_demo=${demoCount} 条，真实 JT 签字 0/${minSamples}）：仅验证 TPR/TNR 统计链路，未达 50 条真实签字前严格阻断进化晋级。`;
  } else {
    gate_note = `未达校准门禁（n=${overall.n}，JT 签字=${signedCount}/${minSamples}）${excludedNote}：阻断原因 ${blocking.join(', ')}。`;
  }

  return {
    version: CALIBRATION_VERSION,
    status,
    calibrated,
    promotion_eligible: calibrated,
    judge_id: judgeId,
    sample_size: overall.n,
    signed_sample_size: signedCount,
    demo_sample_size: demoCount,
    target_golden_set: minSamples,
    thresholds: { min_samples: minSamples, min_tpr: minTpr, min_tnr: minTnr },
    tp: overall.tp,
    fp: overall.fp,
    tn: overall.tn,
    fn: overall.fn,
    tpr: overall.tpr,
    tnr: overall.tnr,
    balanced_accuracy: overall.balanced_accuracy,
    cohens_kappa: overall.cohens_kappa,
    per_rule,
    blocking_reasons: blocking,
    gate_note,
  };
}
