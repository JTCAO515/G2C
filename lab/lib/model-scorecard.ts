export const JURY_WEIGHTS = { accuracy: 45, task: 20, concrete: 13, reading: 8, format: 8, followup: 6 };
export const MODEL_WEIGHTS = { quality: 75, reliability: 20, speed: 3, cost: 2 };
export const SCORECARD_LIMITS = {
  independentQuestions: 20,
  maxErrorRate: 0.05,
  maxAccuracyDrop: 0.1,
  comparisonCoverage: 0.7,
  measurementCoverage: 0.7,
  firstSeconds: [1, 8],
  completionSeconds: [4, 30],
  perReplyCny: [0.005, 0.06],
} as const;

export type Observation = {
  questionId: string;
  error: string | null;
  quality: number | null;
  baselineQuality: number | null;
  firstMs: number | null;
  turnMs: number | null;
  cost: number | null;
  redLine: boolean;
  dimensions?: Record<string, number> | null;
};

export function answerQuality(dims: Record<string, number> | null, rules: number | null, redLine: boolean): number | null {
  if (!dims || rules === null) return null;
  let jury = 0;
  for (const [key, weight] of Object.entries(JURY_WEIGHTS)) {
    const value = dims[key];
    if (!Number.isFinite(value)) return null;
    jury += ((value - 1) / 3) * weight;
  }
  const quality = 0.8 * jury + 20 * rules;
  return redLine ? Math.min(30, quality) : quality;
}

export function percentile95(values: number[]): number | null {
  if (!values.length) return null;
  return [...values].sort((a, b) => a - b)[Math.ceil(values.length * 0.95) - 1];
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);
const mean = (values: number[]) => values.length ? sum(values) / values.length : null;
const present = (value: number | null): value is number => value !== null;

export function gradeLower(value: number, [best, worst]: readonly [number, number]) {
  return Math.max(0, Math.min(100, 100 * (worst - value) / (worst - best)));
}

export function summarizeModel(observations: Observation[]) {
  const attempts = observations.length;
  const success = observations.filter((row) => row.error === null);
  const failed = attempts - success.length;
  const failureKinds = { timeout: 0, truncated: 0, other: 0 };
  for (const { error } of observations) {
    if (error === null) continue;
    if (/timeout|timed? out|超时/i.test(error)) failureKinds.timeout++;
    else if (/截断|output limit|finish: length/i.test(error)) failureKinds.truncated++;
    else failureKinds.other++;
  }
  const byQuestion = new Map<string, { quality: number[]; deltas: number[]; dimensions: Record<string, number>[] }>();
  for (const row of success) {
    if (row.quality === null || row.baselineQuality === null) continue;
    const scores = byQuestion.get(row.questionId) ?? { quality: [], deltas: [], dimensions: [] };
    scores.quality.push(row.quality);
    scores.deltas.push(row.quality - row.baselineQuality);
    if (row.dimensions) scores.dimensions.push(row.dimensions);
    byQuestion.set(row.questionId, scores);
  }
  const comparisons = [...byQuestion.values()];
  const distinctSuccessful = new Set(success.map((row) => row.questionId)).size;
  const quality = mean(comparisons.map((scores) => sum(scores.quality) / scores.quality.length));
  const delta = mean(comparisons.map((scores) => sum(scores.deltas) / scores.deltas.length));
  const dimensions = Object.fromEntries(Object.keys(JURY_WEIGHTS).map((key) => [
    key, mean(comparisons.map((sample) => mean(sample.dimensions.map((dims) => dims[key]).filter(Number.isFinite))).filter(present)),
  ]));
  const first = success.map((row) => row.firstMs).filter(present);
  const completion = success.map((row) => row.turnMs).filter(present);
  const costs = success.map((row) => row.cost).filter(present);
  const firstP95 = percentile95(first);
  const completionP95 = percentile95(completion);
  const cost = mean(costs);
  const reliability = attempts ? 100 * success.length / attempts : null;
  const sufficient = (count: number) => success.length > 0 && count / success.length >= SCORECARD_LIMITS.measurementCoverage;
  const speed = firstP95 !== null && completionP95 !== null && sufficient(first.length) && sufficient(completion.length)
    ? 0.4 * gradeLower(firstP95 / 1000, SCORECARD_LIMITS.firstSeconds)
      + 0.6 * gradeLower(completionP95 / 1000, SCORECARD_LIMITS.completionSeconds)
    : null;
  const costScore = cost !== null && sufficient(costs.length) ? gradeLower(cost, SCORECARD_LIMITS.perReplyCny) : null;
  const redLines = success.filter((row) => row.redLine).length;
  const reasons = [];
  if (comparisons.length < SCORECARD_LIMITS.independentQuestions) reasons.push('独立配对题不足');
  if (distinctSuccessful && comparisons.length / distinctSuccessful < SCORECARD_LIMITS.comparisonCoverage) reasons.push('配对覆盖不足');
  if (speed === null) reasons.push('耗时数据不足');
  if (costScore === null) reasons.push('费用数据不足');
  if (attempts && failed / attempts > SCORECARD_LIMITS.maxErrorRate) reasons.push('错误率高于 5%');
  if (redLines > 0) reasons.push('存在红线失败');
  const score = !reasons.length && quality !== null && reliability !== null && speed !== null && costScore !== null
    ? (quality * MODEL_WEIGHTS.quality + reliability * MODEL_WEIGHTS.reliability
      + speed * MODEL_WEIGHTS.speed + costScore * MODEL_WEIGHTS.cost) / 100
    : null;
  return {
    attempts, failed, failureKinds, dimensions, successful: success.length, redLines, questions: comparisons.length, distinctSuccessful,
    quality, delta, firstP95, completionP95, cost, reliability, speed, costScore, score, reasons,
    qualityPerYuan: cost && quality !== null ? quality / (100 * cost) : null,
    firstSamples: first.length, completionSamples: completion.length, costSamples: costs.length,
  };
}
