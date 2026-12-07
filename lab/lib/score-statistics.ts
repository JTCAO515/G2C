export type PairSample = {
  roundId?: string;
  questionId: string;
  quality: number | null;
  accuracy: number | null;
  task: number | null;
  concrete: number | null;
  reading: number | null;
  format: number | null;
  followup: number | null;
  wait: number | null;
  generation: number | null;
};

const METRIC_PAIRS = [
  ['accuracy', 'task', '准确性 / 任务完成'],
  ['task', 'concrete', '任务完成 / 具体可用'],
  ['reading', 'format', '阅读感受 / 版式'],
  ['wait', 'generation', '首字等待 / 首字后耗时'],
] as const;

function average(values: number[]) {
  return values.reduce((total, value) => total + value, 0) / values.length;
}

function ranks(values: number[]) {
  const ordered = values.map((value, index) => ({ value, index })).sort((a, b) => a.value - b.value);
  const result = Array<number>(values.length);
  for (let start = 0; start < ordered.length;) {
    let end = start + 1;
    while (end < ordered.length && ordered[end].value === ordered[start].value) end++;
    const rank = (start + end - 1) / 2 + 1;
    for (let i = start; i < end; i++) result[ordered[i].index] = rank;
    start = end;
  }
  return result;
}

export function spearman(xs: number[], ys: number[]): number | null {
  if (xs.length < 2 || xs.length !== ys.length) return null;
  const left = ranks(xs), right = ranks(ys);
  const x0 = average(left), y0 = average(right);
  let xx = 0, yy = 0, xy = 0;
  for (let i = 0; i < xs.length; i++) {
    const x = left[i] - x0, y = right[i] - y0;
    xx += x*x; yy += y*y; xy += x*y;
  }
  return xx && yy ? xy / Math.sqrt(xx * yy) : null;
}

/** Bootstrap over independent questions, after averaging reruns of a question. A fixed seed
 * makes the displayed exploratory interval identical for the same evidence. */
export function pairedMeanInterval(deltas: number[]): { n: number; mean: number; low: number; high: number } | null {
  if (deltas.length < 10) return null;
  let seed = 0x2b5167e3;
  const randomIndex = () => {
    seed = (Math.imul(seed, 1_664_525) + 1_013_904_223) >>> 0;
    return Math.floor(seed / 0x100000000 * deltas.length);
  };
  const draws = Array.from({ length: 1200 }, () => {
    let total = 0;
    for (let i = 0; i < deltas.length; i++) total += deltas[randomIndex()];
    return total / deltas.length;
  }).sort((a, b) => a - b);
  return { n: deltas.length, mean: average(deltas), low: draws[30], high: draws[1169] };
}

export function pairedDiagnostics(samples: PairSample[]) {
  const groups = new Map<string, PairSample[]>();
  for (const sample of samples) {
    const group = groups.get(sample.questionId) ?? [];
    group.push(sample);
    groups.set(sample.questionId, group);
  }
  const questions = [...groups.values()];
  function signal(rows: PairSample[], key: Exclude<keyof PairSample, 'questionId' | 'roundId'>): number | null {
    const values = rows.map((row) => row[key]).filter((value): value is number => value !== null);
    return values.length ? average(values) : null;
  }
  const quality = questions.map((rows) => signal(rows, 'quality')).filter((value): value is number => value !== null);
  const overlap = METRIC_PAIRS.map(([left, right, label]) => {
    const both = questions.map((rows) => [signal(rows, left), signal(rows, right)])
      .filter((pair): pair is [number, number] => pair[0] !== null && pair[1] !== null);
    return { label, n: both.length, rho: both.length >= 20 ? spearman(both.map(([x]) => x), both.map(([, y]) => y)) : null };
  });
  return { interval: pairedMeanInterval(quality), overlap };
}

/** One-sided 95% binomial upper bound for independent attempts. Zero errors
 * uses the exact special case; nonzero counts use the Wilson score bound. */
export function failureUpperBound(failed: number, attempts: number): number | null {
  if (!attempts) return null;
  if (!failed) return 1 - 0.05 ** (1 / attempts);
  const p = failed / attempts;
  const z = 1.644854;
  const square = z*z;
  return (p + square / (2*attempts) + z * Math.sqrt((p*(1-p) + square/(4*attempts)) / attempts)) / (1 + square/attempts);
}
