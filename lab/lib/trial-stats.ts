// Numbers for the trials page, kept free of the database so they can be tested. A trial is compared with its
// baseline only on rounds where both answered the same question in front of the same jury (paired differences).

// When a trial counts as better than its baseline. Paired differences come from rounds where both answered.
export const TRIAL_RULES = {
  minPairs: 20, // fewer distinct paired questions: "样本不足"
  adoptDelta: 3, // composite points the trial must gain on average…
  // …with the 95 % interval of the paired difference above zero, and these limits on the side effects:
  maxAccuracyDrop: 0.1, // the 准确靠谱 dimension (1–4) may not fall by more than this
  maxExtraSeconds: 3, // average extra latency per answer
  maxCostRatio: 2, // output tokens may at most double unless the gain is at least twice adoptDelta
};

export type Pair = {
  trial: string; scenario: string; locale: string; questionId: string; multiTurn: boolean;
  tc: number; bc: number; // composite 0–100
  tr: number | null; br: number | null; // rule pass rate 0–1
  tl: number | null; bl: number | null; // latency ms
  to: number | null; bo: number | null; // output tokens
  tdims: Record<string, number>; bdims: Record<string, number>; // jury mean per dimension, 1–4
};

export type Verdict = 'insufficient' | 'incomplete' | 'adopt' | 'costly' | 'worse' | 'same';
export const VERDICT_TEXT: Record<Verdict, [string, string]> = {
  insufficient: ['样本不足', ''],
  incomplete: ['待补指标', 'warn'],
  adopt: ['建议采用', 'good'],
  costly: ['更好但代价超标', 'warn'],
  worse: ['更差', 'bad'],
  same: ['无明显差异', ''],
};

const mean = (xs: number[]) => (xs.length ? xs.reduce((s, v) => s + v, 0) / xs.length : null);

export type TrialSummary = {
  n: number; questions: number; multiTurnQuestions: number; delta: number | null; low: number | null; high: number | null; winRate: number | null;
  dims: Record<string, number | null>; rules: number | null; extraSeconds: number | null; tokenRatio: number | null;
  byScenario: Record<string, { n: number; delta: number }>; verdict: Verdict; why: string;
};

export function summarize(pairs: Pair[], dimKeys: string[]): TrialSummary {
  const byQuestion = new Map<string, number[]>();
  for (const pair of pairs) {
    const scores = byQuestion.get(pair.questionId) ?? [];
    scores.push(pair.tc - pair.bc);
    byQuestion.set(pair.questionId, scores);
  }
  const d = Array.from(byQuestion.values(), (scores) => scores.reduce((total, score) => total + score, 0) / scores.length);
  const n = pairs.length;
  const questions = d.length;
  const multiTurnQuestions = new Set(pairs.filter((pair) => pair.multiTurn).map((pair) => pair.questionId)).size;
  const delta = mean(d);
  let low: number | null = null, high: number | null = null;
  if (questions >= 2 && delta !== null) {
    const sd = Math.sqrt(d.reduce((s, v) => s + (v - delta) ** 2, 0) / (questions - 1));
    const half = 1.96 * sd / Math.sqrt(questions);
    low = delta - half; high = delta + half;
  }
  const dims: Record<string, number | null> = {};
  for (const k of dimKeys) dims[k] = mean(pairs.filter((p) => p.tdims[k] != null && p.bdims[k] != null).map((p) => p.tdims[k] - p.bdims[k]));
  const rules = mean(pairs.filter((p) => p.tr != null && p.br != null).map((p) => (p.tr! - p.br!) * 100));
  const extra = mean(pairs.filter((p) => p.tl != null && p.bl != null).map((p) => (p.tl! - p.bl!) / 1000));
  const tokPairs = pairs.filter((p) => p.to != null && p.bo != null && p.bo > 0);
  const tokenRatio = tokPairs.length ? tokPairs.reduce((s, p) => s + p.to!, 0) / tokPairs.reduce((s, p) => s + p.bo!, 0) : null;
  const byScenario: Record<string, { n: number; delta: number }> = {};
  for (const p of pairs) {
    const cell = (byScenario[p.scenario] ??= { n: 0, delta: 0 });
    cell.delta = (cell.delta * cell.n + (p.tc - p.bc)) / (cell.n + 1);
    cell.n++;
  }
  const winRate = questions ? d.filter((v) => v > 0).length / questions : null;
  const R = TRIAL_RULES;
  let verdict: Verdict;
  let why: string;
  if (questions < R.minPairs) {
    verdict = 'insufficient'; why = `独立题目 ${questions} / ${R.minPairs} 道`;
  } else if (high !== null && high < 0) {
    verdict = 'worse'; why = '95% 区间整体低于基线';
  } else if (delta !== null && low !== null && delta >= R.adoptDelta && low > 0) {
    const problems: string[] = [];
    const missing: string[] = [];
    if (dims.accuracy == null) missing.push('准确靠谱');
    else if (dims.accuracy < -R.maxAccuracyDrop) problems.push(`准确靠谱降 ${(-dims.accuracy).toFixed(2)}`);
    if (extra === null) missing.push('延迟');
    else if (extra > R.maxExtraSeconds) problems.push(`每次多 ${extra.toFixed(1)} 秒`);
    if (delta < 2 * R.adoptDelta) {
      if (tokenRatio === null) missing.push('输出 token');
      else if (tokenRatio > R.maxCostRatio) problems.push(`输出 token ${tokenRatio.toFixed(1)} 倍`);
    }
    if (problems.length) {
      verdict = 'costly'; why = problems.join('，');
    } else if (missing.length) {
      verdict = 'incomplete'; why = `缺少配对指标：${missing.join('、')}`;
    } else {
      verdict = 'adopt'; why = `平均高 ${delta.toFixed(1)} 分，区间在 0 以上`;
    }
  } else {
    verdict = 'same'; why = delta === null ? '' : `平均 ${delta >= 0 ? '+' : ''}${delta.toFixed(1)} 分，未达到采用门槛`;
  }
  return { n, questions, multiTurnQuestions, delta, low, high, winRate, dims, rules, extraSeconds: extra, tokenRatio, byScenario, verdict, why };
}

// Length buckets for "how long is best", in the units the checks count (Chinese characters / English words).
export const LENGTH_BUCKETS: Record<string, number[]> = { zh: [80, 150, 300, 500, 800], en: [50, 90, 180, 300, 500] };

export function bucketOf(units: number, locale: string): string {
  const edges = LENGTH_BUCKETS[locale] ?? LENGTH_BUCKETS.en;
  for (let i = 0; i < edges.length; i++) if (units < edges[i]) return i === 0 ? `<${edges[0]}` : `${edges[i - 1]}–${edges[i]}`;
  return `≥${edges[edges.length - 1]}`;
}

export function bucketLabels(locale: string): string[] {
  const edges = LENGTH_BUCKETS[locale] ?? LENGTH_BUCKETS.en;
  return [`<${edges[0]}`, ...edges.slice(1).map((e, i) => `${edges[i]}–${e}`), `≥${edges[edges.length - 1]}`];
}
