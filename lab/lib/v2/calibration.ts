// Pure TypeScript JT golden calibration engine (mirrors tooling/liolab_sandbox/calibration.py).
import { createHash } from 'node:crypto';
import type {
  V2CalibrationLabel,
  V2CalibrationMeta,
  V2CalibrationRuleStats,
  V2ClusterBootstrapResult,
  V2JudgyCorrection,
  V2McNemarResult,
} from './types';
import { findPiiKinds, isPlainObject, parseOptionalString } from './validators';

export const CALIBRATION_VERSION = 'liolab-calibration.2';
export const DEFAULT_JUDGE_ID = 'deterministic-rubric-contract-v1';
export const DEFAULT_MIN_SAMPLES = 50;
export const DEFAULT_MIN_TPR = 0.85;
export const DEFAULT_MIN_TNR = 0.85;
export const DEFAULT_JUDGY_MIN_POS = 10;
export const DEFAULT_JUDGY_MIN_NEG = 10;
export const MIN_YOUDEN_J = 0.05;

const Z_TABLE: Record<number, number> = {
  0.9: 1.6448536269514722,
  0.95: 1.959963984540054,
  0.99: 2.5758293035489004,
};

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
  const sourceRefOpt = parseOptionalString(body, 'source_ref');
  if (!sourceRefOpt.ok) return sourceRefOpt;
  const rawSourceRef = sourceRefOpt.value ? sourceRefOpt.value.trim() : '';
  const pii = findPiiKinds({ case_id: caseId, expected_note: expectedNote, source_ref: rawSourceRef });
  if (pii.length > 0) {
    return { ok: false, error: `pii_detected:${pii.join(',')}`, status: 400 };
  }
  const labelIdOpt = parseOptionalString(body, 'label_id');
  if (!labelIdOpt.ok) return labelIdOpt;
  // Fail closed (WS-6 Bug 1 parity): missing/blank sample_origin NEVER defaults to jt_signed.
  const rawOrigin = originOpt.value ? originOpt.value.trim() : '';
  if (!rawOrigin) {
    return {
      ok: false,
      error: 'sample_origin_required: sample_origin is required and never defaults to jt_signed',
      status: 400,
    };
  }
  if (!VALID_ORIGINS.has(rawOrigin)) {
    return { ok: false, error: 'sample_origin must be jt_signed or synthetic_demo', status: 400 };
  }
  const sourceRef = rawSourceRef ? rawSourceRef.slice(0, 120) : null;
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

function lgamma(z: number): number {
  // Lanczos approximation (g=7, accuracy ~1e-12 across positive reals) — zero external deps.
  const c = [
    0.99999999999980993,
    676.5203681218851,
    -1259.1392167224028,
    771.32342877765313,
    -176.61502916214059,
    12.507343278686905,
    -0.13857109526572012,
    9.9843695780195716e-6,
    1.5056327351493116e-7,
  ];
  if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - lgamma(1 - z);
  const zz = z - 1;
  let x = c[0];
  for (let i = 1; i < 9; i++) x += c[i] / (zz + i);
  const t = zz + 7.5;
  return 0.5 * Math.log(2 * Math.PI) + (zz + 0.5) * Math.log(t) - t + Math.log(x);
}

function logBinomProb(n: number, k: number): number {
  return Math.exp(lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) - n * Math.LN2);
}

function isProb(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1;
}

function safeRound4(value: number | null): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? round4(value) : null;
}

export function computeJudgyCorrection(params: {
  pObs: number | null;
  nObs: number;
  tpr: number | null;
  tnr: number | null;
  nPosCal: number;
  nNegCal: number;
  minPos?: number;
  minNeg?: number;
  minYoudenJ?: number;
  confidence?: number;
}): V2JudgyCorrection {
  const minPos = params.minPos ?? DEFAULT_JUDGY_MIN_POS;
  const minNeg = params.minNeg ?? DEFAULT_JUDGY_MIN_NEG;
  const minYoudenJ = params.minYoudenJ ?? MIN_YOUDEN_J;
  const confidence = params.confidence ?? 0.95;
  const z = Z_TABLE[confidence];
  if (!z) throw new Error(`Unsupported confidence level: ${confidence}`);
  const base = {
    p_obs: safeRound4(params.pObs),
    n_obs: params.nObs,
    tpr: safeRound4(params.tpr),
    tnr: safeRound4(params.tnr),
    n_pos_cal: params.nPosCal,
    n_neg_cal: params.nNegCal,
    min_pos_required: minPos,
    min_neg_required: minNeg,
    confidence,
  };
  if (
    params.nObs <= 0
    || params.pObs === null
    || params.nPosCal < minPos
    || params.nNegCal < minNeg
    || params.tpr === null
    || params.tnr === null
  ) {
    return {
      ...base,
      status: 'insufficient_calibration_samples',
      theta_hat: null,
      raw_theta_hat: null,
      clipped: false,
      se: null,
      ci_low: null,
      ci_high: null,
    };
  }
  if (!isProb(params.pObs) || !isProb(params.tpr) || !isProb(params.tnr)) {
    return {
      ...base,
      status: 'invalid_inputs',
      theta_hat: null,
      raw_theta_hat: null,
      clipped: false,
      se: null,
      ci_low: null,
      ci_high: null,
    };
  }
  const denom = params.tpr + params.tnr - 1;
  if (!Number.isFinite(denom) || denom <= 0) {
    return {
      ...base,
      status: 'degenerate_judge_youden_non_positive',
      theta_hat: null,
      raw_theta_hat: null,
      clipped: false,
      se: null,
      ci_low: null,
      ci_high: null,
    };
  }
  if (denom < minYoudenJ) {
    return {
      ...base,
      status: 'degenerate_judge_youden_weak',
      theta_hat: null,
      raw_theta_hat: null,
      clipped: false,
      se: null,
      ci_low: null,
      ci_high: null,
    };
  }
  const p = params.pObs;
  const tpr = params.tpr;
  const tnr = params.tnr;
  const rawTheta = (p + tnr - 1) / denom;
  const thetaHat = Math.max(0, Math.min(1, rawTheta));
  const varP = (p * (1 - p)) / Math.max(1, params.nObs);
  const varTpr = (tpr * (1 - tpr)) / Math.max(1, params.nPosCal);
  const varTnr = (tnr * (1 - tnr)) / Math.max(1, params.nNegCal);
  const se = Math.sqrt(Math.max(0, (varP + thetaHat * thetaHat * varTpr + (1 - thetaHat) * (1 - thetaHat) * varTnr) / (denom * denom)));
  return {
    ...base,
    status: 'ok',
    theta_hat: round4(thetaHat),
    raw_theta_hat: round4(rawTheta),
    clipped: thetaHat !== rawTheta,
    se: round4(se),
    ci_low: round4(Math.max(0, thetaHat - z * se)),
    ci_high: round4(Math.min(1, thetaHat + z * se)),
  };
}

export function exactPairedMcNemar(pairs: [boolean, boolean][], alpha = 0.05): V2McNemarResult {
  let n11 = 0;
  let n10 = 0;
  let n01 = 0;
  let n00 = 0;
  for (const [a, b] of pairs) {
    if (a && b) n11++;
    else if (a && !b) n10++;
    else if (!a && b) n01++;
    else n00++;
  }
  const n = n11 + n10 + n01 + n00;
  const disc = n01 + n10;
  if (n === 0) {
    return {
      method: 'exact_binomial_two_sided',
      status: 'insufficient_pairs',
      n_pairs: 0,
      n11: 0,
      n10: 0,
      n01: 0,
      n00: 0,
      discordant: 0,
      rate_a: null,
      rate_b: null,
      rate_diff: null,
      odds_ratio: null,
      p_value: null,
      alpha,
      significant: false,
    };
  }
  const rateA = (n11 + n10) / n;
  const rateB = (n11 + n01) / n;
  let pValue = 1;
  let oddsRatio: number | null = null;
  if (disc > 0) {
    const k = Math.min(n01, n10);
    let pOne = 0;
    for (let i = 0; i <= k; i++) pOne += logBinomProb(disc, i);
    pValue = Math.min(1, 2 * pOne);
    oddsRatio = n10 > 0 ? round4(n01 / n10) : null;
  }
  return {
    method: 'exact_binomial_two_sided',
    status: 'ok',
    n_pairs: n,
    n11,
    n10,
    n01,
    n00,
    discordant: disc,
    rate_a: round4(rateA),
    rate_b: round4(rateB),
    rate_diff: round4(rateB - rateA),
    odds_ratio: oddsRatio,
    p_value: Math.round(pValue * 1_000_000) / 1_000_000,
    alpha,
    significant: pValue < alpha,
  };
}

function mulberry32(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function clusterPairedBootstrap(
  observations: { cluster_id: string; a: number; b: number }[],
  options: { nResamples?: number; confidence?: number; seed?: number } = {},
): V2ClusterBootstrapResult {
  const nResamples = options.nResamples ?? 2000;
  const confidence = options.confidence ?? 0.95;
  const seed = options.seed ?? 7;
  const clusters = new Map<string, number[]>();
  let totalObs = 0;
  let totalSum = 0;
  for (const row of observations) {
    if (!Number.isFinite(row.a) || !Number.isFinite(row.b)) continue;
    const cid = row.cluster_id.trim();
    if (!cid) throw new Error('cluster_id is required for cluster paired bootstrap');
    const diff = row.b - row.a;
    const arr = clusters.get(cid) ?? [];
    arr.push(diff);
    clusters.set(cid, arr);
    totalObs++;
    totalSum += diff;
  }
  const keys = [...clusters.keys()].sort();
  const observed = totalObs > 0 ? totalSum / totalObs : null;
  if (keys.length < 2 || observed === null) {
    return {
      method: 'cluster_paired_bootstrap',
      status: 'insufficient_clusters',
      cluster_count: keys.length,
      observation_count: totalObs,
      observed_diff: observed !== null ? Math.round(observed * 1_000_000) / 1_000_000 : null,
      ci_low: null,
      ci_high: null,
      p_value_two_sided: null,
      confidence,
      n_resamples: nResamples,
      seed,
      significant: false,
    };
  }
  const rng = mulberry32(seed);
  const means: number[] = [];
  for (let r = 0; r < nResamples; r++) {
    let s = 0;
    let c = 0;
    for (let i = 0; i < keys.length; i++) {
      const group = clusters.get(keys[Math.floor(rng() * keys.length)])!;
      for (const d of group) s += d;
      c += group.length;
    }
    means.push(s / c);
  }
  means.sort((x, y) => x - y);
  const alpha = 1 - confidence;
  const loIdx = Math.max(0, Math.min(nResamples - 1, Math.floor((alpha / 2) * nResamples)));
  const hiIdx = Math.max(0, Math.min(nResamples - 1, Math.ceil((1 - alpha / 2) * nResamples) - 1));
  const ciLow = means[loIdx];
  const ciHigh = means[hiIdx];
  const leZero = means.filter((m) => m <= 0).length / nResamples;
  const geZero = means.filter((m) => m >= 0).length / nResamples;
  const pTwo = Math.min(1, 2 * Math.min(leZero, geZero));
  return {
    method: 'cluster_paired_bootstrap',
    status: 'ok',
    cluster_count: keys.length,
    observation_count: totalObs,
    observed_diff: Math.round(observed * 1_000_000) / 1_000_000,
    ci_low: Math.round(ciLow * 1_000_000) / 1_000_000,
    ci_high: Math.round(ciHigh * 1_000_000) / 1_000_000,
    p_value_two_sided: Math.round(pTwo * 1_000_000) / 1_000_000,
    confidence,
    n_resamples: nResamples,
    seed,
    significant: ciLow > 0 || ciHigh < 0,
  };
}

function logChoose(n: number, k: number): number {
  if (k < 0 || k > n) return Number.NEGATIVE_INFINITY;
  return lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1);
}

function hypergeomPmf(N_h: number, M_h: number, n_h: number, x: number): number {
  if (x < 0 || x > n_h || x > M_h || (n_h - x) > (N_h - M_h)) return 0;
  return Math.exp(logChoose(M_h, x) + logChoose(N_h - M_h, n_h - x) - logChoose(N_h, n_h));
}

function hypergeomExactBounds(N_h: number, n_h: number, x_h: number, alphaLayer: number): [number, number] {
  if (n_h === N_h) return [x_h, x_h];
  const loM = x_h;
  const hiM = N_h - (n_h - x_h);
  const half = alphaLayer / 2;
  let minValid: number | null = null;
  let maxValid: number | null = null;
  for (let M_h = loM; M_h <= hiM; M_h++) {
    let pLe = 0;
    for (let k = 0; k <= x_h; k++) pLe += hypergeomPmf(N_h, M_h, n_h, k);
    let pGe = 0;
    for (let k = x_h; k <= n_h; k++) pGe += hypergeomPmf(N_h, M_h, n_h, k);
    if (pLe >= half - 1e-12 && pGe >= half - 1e-12) {
      if (minValid === null) minValid = M_h;
      maxValid = M_h;
    }
  }
  return [minValid ?? loM, maxValid ?? hiM];
}

export interface StratifiedHtAuditResult {
  method: 'stratified_horvitz_thompson';
  N: number;
  N_pass: number;
  N_fail: number;
  n_pass: number;
  n_fail: number;
  x_pass: number;
  x_fail: number;
  theta_hat: number;
  se_hat: number | null;
  ci_exact_low: number;
  ci_exact_high: number;
  ppv: number | null;
  npv: number | null;
  weighted_confusion: { tp: number; fp: number; fn: number; tn: number };
  judge_accuracy: number;
  sensitivity: number | null;
  specificity: number | null;
  youden_j: number | null;
  youden_j_ci_low: number | null;
  youden_j_ci_high: number | null;
  min_youden_j: number;
  judge_gate_status: 'pass' | 'fail' | 'insufficient_evidence';
}

export function computeStratifiedHtAudit(params: {
  NPass: number;
  NFail: number;
  nPass: number;
  nFail: number;
  xPass: number;
  xFail: number;
  alpha?: number;
  minYoudenJ?: number;
}): StratifiedHtAuditResult {
  const { NPass, NFail, nPass, nFail, xPass, xFail } = params;
  const alpha = params.alpha ?? 0.05;
  const minYoudenJ = params.minYoudenJ ?? 0.6;
  if (!Number.isFinite(alpha) || alpha <= 0 || alpha >= 1) {
    throw new Error('alpha must be strictly between 0 and 1');
  }
  for (const [label, val] of [
    ['NPass', NPass], ['NFail', NFail], ['nPass', nPass], ['nFail', nFail], ['xPass', xPass], ['xFail', xFail],
  ] as const) {
    if (!Number.isInteger(val)) throw new Error(`${label} must be an integer`);
  }
  const N = NPass + NFail;
  if (NPass < 0 || NFail < 0 || N <= 0) throw new Error('NPass + NFail must be positive');
  if (nPass < 0 || nPass > NPass || nFail < 0 || nFail > NFail) throw new Error('stratum sample size out of bounds');
  if (xPass < 0 || xPass > nPass || xFail < 0 || xFail > nFail) throw new Error('stratum true-pass count out of bounds');
  if ((NPass > 0 && nPass === 0) || (NFail > 0 && nFail === 0)) {
    throw new Error('every non-empty stratum requires n_h >= 1 for unbiased Horvitz-Thompson estimation');
  }

  const r6 = (v: number) => Math.round(v * 1_000_000) / 1_000_000;
  const Wp = NPass / N;
  const Wf = NFail / N;
  const pp = nPass > 0 ? xPass / nPass : 0;
  const pf = nFail > 0 ? xFail / nFail : 0;
  const thetaHat = Wp * pp + Wf * pf;

  const stratumVar = (Wh: number, Nh: number, nh: number, ph: number): number | null => {
    if (Nh === 0 || nh === Nh) return 0;
    if (nh < 2) return null;
    return Wh * Wh * (1 - nh / Nh) * ((ph * (1 - ph)) / (nh - 1));
  };
  const vp = stratumVar(Wp, NPass, nPass, pp);
  const vf = stratumVar(Wf, NFail, nFail, pf);
  const seHat = vp !== null && vf !== null ? Math.sqrt(Math.max(0, vp + vf)) : null;

  const nonCensus = (nPass > 0 && nPass < NPass ? 1 : 0) + (nFail > 0 && nFail < NFail ? 1 : 0);
  const alphaLayer = alpha / Math.max(nonCensus, 1);
  const [Lp, Up] = NPass === 0 ? [0, 0] : hypergeomExactBounds(NPass, nPass, xPass, alphaLayer);
  const [Lf, Uf] = NFail === 0 ? [0, 0] : hypergeomExactBounds(NFail, nFail, xFail, alphaLayer);

  const tp = NPass * pp;
  const fp = NPass * (1 - pp);
  const fn = NFail * pf;
  const tn = NFail * (1 - pf);
  const seJudge = tp + fn > 0 ? tp / (tp + fn) : null;
  const spJudge = tn + fp > 0 ? tn / (tn + fp) : null;
  const youdenJ = seJudge !== null && spJudge !== null ? seJudge + spJudge - 1 : null;
  const judgeAcc = (tp + tn) / N;

  // J(Mp, Mf) is monotonically non-decreasing in Mp and non-increasing in Mf on 0 < Mp + Mf < N,
  // so exact extrema over [Lp, Up] x [Lf, Uf] occur in O(1) at corners (or adjacent points if a corner is degenerate).
  let jLow: number | null = null;
  let jHigh: number | null = null;
  const cornerCandidates: [number, number][] = [
    [Lp, Uf],
    [Up, Lf],
    [Lp + 1, Uf],
    [Lp, Uf - 1],
    [Up - 1, Lf],
    [Up, Lf + 1],
  ];
  for (const [Mp, Mf] of cornerCandidates) {
    if (Mp < Lp || Mp > Up || Mf < Lf || Mf > Uf) continue;
    const totPos = Mp + Mf;
    const totNeg = N - totPos;
    if (totPos > 0 && totNeg > 0) {
      const jv = Mp / totPos + (NFail - Mf) / totNeg - 1;
      if (jLow === null || jv < jLow) jLow = jv;
      if (jHigh === null || jv > jHigh) jHigh = jv;
    }
  }

  let judgeGate: 'pass' | 'fail' | 'insufficient_evidence';
  if (youdenJ === null) judgeGate = 'insufficient_evidence';
  else if (youdenJ < minYoudenJ) judgeGate = 'fail';
  else if (jLow !== null && jLow < minYoudenJ) judgeGate = 'insufficient_evidence';
  else judgeGate = 'pass';

  return {
    method: 'stratified_horvitz_thompson',
    N,
    N_pass: NPass,
    N_fail: NFail,
    n_pass: nPass,
    n_fail: nFail,
    x_pass: xPass,
    x_fail: xFail,
    theta_hat: r6(thetaHat),
    se_hat: seHat !== null ? r6(seHat) : null,
    ci_exact_low: r6((Lp + Lf) / N),
    ci_exact_high: r6((Up + Uf) / N),
    ppv: nPass > 0 ? r6(pp) : null,
    npv: nFail > 0 ? r6(1 - pf) : null,
    weighted_confusion: {
      tp: round4(tp),
      fp: round4(fp),
      fn: round4(fn),
      tn: round4(tn),
    },
    judge_accuracy: r6(judgeAcc),
    sensitivity: seJudge !== null ? r6(seJudge) : null,
    specificity: spJudge !== null ? r6(spJudge) : null,
    youden_j: youdenJ !== null ? r6(youdenJ) : null,
    youden_j_ci_low: jLow !== null ? r6(jLow) : null,
    youden_j_ci_high: jHigh !== null ? r6(jHigh) : null,
    min_youden_j: minYoudenJ,
    judge_gate_status: judgeGate,
  };
}

export interface DiscordantPairAuditResult {
  method: 'stratified_discordant_pair_delta';
  N: number;
  delta_hat: number;
  se_hat: number | null;
  ci95_low: number | null;
  ci95_high: number | null;
  strata: Record<'PP' | 'PF' | 'FP' | 'FF', { N_g: number; n_g: number; mean_d: number }>;
}

export function computeDiscordantPairAudit(
  strata: Partial<Record<'PP' | 'PF' | 'FP' | 'FF', { N_g: number; diffs?: number[] }>>,
): DiscordantPairAuditResult {
  const validCells = ['PP', 'PF', 'FP', 'FF'] as const;
  let totalN = 0;
  for (const cell of validCells) {
    const N_g = strata[cell]?.N_g ?? 0;
    if (!Number.isInteger(N_g) || N_g < 0) throw new Error(`invalid stratum ${cell}: N_g=${N_g}`);
    totalN += N_g;
  }
  if (totalN <= 0) throw new Error('total pair count N must be positive');

  const r6 = (v: number) => Math.round(v * 1_000_000) / 1_000_000;
  let deltaHat = 0;
  let varHat = 0;
  let varDefined = true;
  const cellStats = {} as Record<'PP' | 'PF' | 'FP' | 'FF', { N_g: number; n_g: number; mean_d: number }>;

  for (const cell of validCells) {
    const entry = strata[cell];
    const N_g = entry?.N_g ?? 0;
    const rawDiffs = entry?.diffs ?? [];
    for (const d of rawDiffs) {
      if (typeof d !== 'number' || !Number.isFinite(d)) {
        throw new Error(`invalid non-finite diff value in stratum ${cell}`);
      }
    }
    const n_g = rawDiffs.length;
    if (n_g > N_g) throw new Error(`invalid stratum ${cell}: n_g=${n_g} > N_g=${N_g}`);
    if (N_g === 0) {
      cellStats[cell] = { N_g: 0, n_g: 0, mean_d: 0 };
      continue;
    }
    if (n_g === 0) throw new Error(`non-empty stratum ${cell} requires at least 1 labeled sample`);
    const wg = N_g / totalN;
    const meanD = rawDiffs.reduce((acc, v) => acc + v, 0) / n_g;
    deltaHat += wg * meanD;
    if (n_g < N_g) {
      if (n_g < 2) {
        varDefined = false;
      } else {
        const s2 = rawDiffs.reduce((acc, d) => acc + (d - meanD) ** 2, 0) / (n_g - 1);
        varHat += wg * wg * (1 - n_g / N_g) * (s2 / n_g);
      }
    }
    cellStats[cell] = { N_g, n_g, mean_d: r6(meanD) };
  }

  const se = varDefined ? Math.sqrt(Math.max(0, varHat)) : null;
  const z95 = 1.959963984540054;
  return {
    method: 'stratified_discordant_pair_delta',
    N: totalN,
    delta_hat: r6(deltaHat),
    se_hat: se !== null ? r6(se) : null,
    ci95_low: se !== null ? r6(Math.max(-1, deltaHat - z95 * se)) : null,
    ci95_high: se !== null ? r6(Math.min(1, deltaHat + z95 * se)) : null,
    strata: cellStats,
  };
}

export function evaluatePairedReleaseGate(
  pairs: [boolean, boolean][],
  clusterIds?: string[],
  options: { alpha?: number; minDelta?: number } = {},
): {
  verdict: 'pass' | 'fail' | 'insufficient_evidence';
  rate_diff: number | null;
  mcnemar: V2McNemarResult;
  cluster_bootstrap: V2ClusterBootstrapResult;
} {
  const alpha = options.alpha ?? 0.05;
  const minDelta = options.minDelta ?? 0;
  if (!Number.isFinite(alpha) || alpha <= 0 || alpha >= 1) {
    throw new Error('alpha must be strictly between 0 and 1');
  }
  if (clusterIds !== undefined && clusterIds.length !== pairs.length) {
    throw new Error('clusterIds length must match pairs length');
  }
  const mcnemar = exactPairedMcNemar(pairs, alpha);
  const obs = pairs.map(([a, b], i) => ({
    cluster_id: clusterIds ? clusterIds[i] : `pair_${i}`,
    a: a ? 1 : 0,
    b: b ? 1 : 0,
  }));
  const boot = clusterPairedBootstrap(obs, { confidence: 1 - alpha });
  const delta = mcnemar.rate_diff;
  const bootPos = boot.ci_low !== null && boot.ci_low > 0;
  const bootNeg = boot.ci_high !== null && boot.ci_high < 0;
  let verdict: 'pass' | 'fail' | 'insufficient_evidence';
  if (delta === null) verdict = 'insufficient_evidence';
  else if (mcnemar.significant && bootPos && delta >= minDelta) verdict = 'pass';
  else if ((mcnemar.significant && delta < 0) || bootNeg) verdict = 'fail';
  else verdict = 'insufficient_evidence';
  return { verdict, rate_diff: delta, mcnemar, cluster_bootstrap: boot };
}

export function computeCalibrationMetrics(
  labels: V2CalibrationLabel[],
  options: {
    minSamples?: number;
    minTpr?: number;
    minTnr?: number;
    judgeId?: string;
    requireSigned?: boolean;
    evalPObs?: number | null;
    evalNObs?: number | null;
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
  const unspecifiedRows = labels.filter(
    (r) => r.sample_origin !== 'jt_signed' && r.sample_origin !== 'synthetic_demo',
  );
  const signedCount = signedRows.length;
  const demoCount = demoRows.length;
  const unspecifiedCount = unspecifiedRows.length;

  // Fail closed: missing/'unspecified' records NEVER count toward signed_sample_size or promotion metrics.
  // Strictly isolate metrics and gate checks to signedRows when requireSigned=true and signedRows is non-empty.
  // Display demoRows statistics only when signedRows is empty, keeping status='demo_uncalibrated' and gate blocked.
  const eligibleNonUnspecified = labels.filter(
    (r) => r.sample_origin === 'jt_signed' || r.sample_origin === 'synthetic_demo',
  );
  const activeRows = requireSigned
    ? (signedCount > 0 ? signedRows : demoRows)
    : (signedCount > 0 || demoCount === 0 ? eligibleNonUnspecified : demoRows);
  const excludedDemoCount = requireSigned && signedCount > 0 && demoCount > 0 ? demoCount : 0;
  const excludedUnspecifiedCount = unspecifiedCount;

  const { stats: overall, rawTpr, rawTnr } = confusionStatsWithRaw(activeRows.map((r) => [r.jt_pass, r.judge_pass]));
  const hasIndependentEval = typeof options.evalPObs === 'number'
    && typeof options.evalNObs === 'number'
    && options.evalNObs > 0;
  // Never plug in-sample calibration p_obs into Judgy (algebraically collapses to n_pos/n and breaks independence).
  const judgyCorrection: V2JudgyCorrection = hasIndependentEval
    ? computeJudgyCorrection({
      pObs: options.evalPObs!,
      nObs: options.evalNObs!,
      tpr: rawTpr,
      tnr: rawTnr,
      nPosCal: overall.tp + overall.fn,
      nNegCal: overall.tn + overall.fp,
    })
    : {
      p_obs: null,
      n_obs: 0,
      tpr: safeRound4(rawTpr),
      tnr: safeRound4(rawTnr),
      n_pos_cal: overall.tp + overall.fn,
      n_neg_cal: overall.tn + overall.fp,
      min_pos_required: DEFAULT_JUDGY_MIN_POS,
      min_neg_required: DEFAULT_JUDGY_MIN_NEG,
      confidence: 0.95,
      status: 'awaiting_independent_eval_set',
      theta_hat: null,
      raw_theta_hat: null,
      clipped: false,
      se: null,
      ci_low: null,
      ci_high: null,
    };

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
  if (unspecifiedCount > 0 && signedCount < minSamples) {
    blocking.push(`unspecified_sample_origin_blocked:${unspecifiedCount}`);
  }
  if (signedCount === 0 && demoCount > 0) blocking.push('synthetic_demo_only_not_jt_signed');
  if (rawTpr === null || overall.tpr === null) blocking.push('tpr_undefined_no_positive_samples');
  else if (rawTpr < minTpr) {
    blocking.push(`tpr_below_threshold:${formatThresholdValue(rawTpr, overall.tpr, minTpr)}<${minTpr.toFixed(2)}`);
  }
  if (rawTnr === null || overall.tnr === null) blocking.push('tnr_undefined_no_negative_samples');
  else if (rawTnr < minTnr) {
    blocking.push(`tnr_below_threshold:${formatThresholdValue(rawTnr, overall.tnr, minTnr)}<${minTnr.toFixed(2)}`);
  }

  const demoOnly = signedCount === 0 && demoCount > 0 && unspecifiedCount === 0;
  const calibrated = blocking.length === 0 && !demoOnly;
  const excludedParts: string[] = [];
  if (excludedDemoCount > 0) excludedParts.push(`synthetic_demo=${excludedDemoCount}`);
  if (excludedUnspecifiedCount > 0) excludedParts.push(`unspecified=${excludedUnspecifiedCount}`);
  const excludedNote = excludedParts.length > 0 ? `（已排除 ${excludedParts.join(', ')} 条）` : '';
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
    unspecified_sample_size: unspecifiedCount,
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
    judgy_correction: judgyCorrection,
    per_rule,
    blocking_reasons: blocking,
    gate_note,
  };
}
