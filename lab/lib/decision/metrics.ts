// Pure numbers for the decision tab: no database, no network, so they are unit-tested.

export type ClassRow = {
  classifier: string;
  label: 'planning' | 'consult';
  needs_planning: boolean | null; // null = the call failed
  p: number | null;
  latency_ms: number | null;
  cost_cny: number | null;
};

export type GateStats = {
  n: number;
  errors: number;
  planning: number;
  planningMissed: number; // planning messages the gate would have skipped: the costly mistake
  consult: number;
  consultSkipped: number;
  skipRate: number | null;
  accuracy: number | null;
  p50: number | null;
  p95: number | null;
  costPer1000: number | null;
};

export function percentile(values: number[], pct: number): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil((pct / 100) * sorted.length) - 1));
  return sorted[index];
}

/** A row's "skip" decision. With a probability (Jev) the threshold decides; otherwise the label does. */
export function skips(row: Pick<ClassRow, 'needs_planning' | 'p'>, skipBelow?: number): boolean | null {
  if (row.p !== null && row.p !== undefined && skipBelow !== undefined) return row.p < skipBelow;
  return row.needs_planning === null ? null : !row.needs_planning;
}

export function gateStats(rows: ClassRow[], skipBelow?: number): GateStats {
  const done = rows.filter((r) => skips(r, skipBelow) !== null);
  const planning = done.filter((r) => r.label === 'planning');
  const consult = done.filter((r) => r.label === 'consult');
  const planningMissed = planning.filter((r) => skips(r, skipBelow)).length;
  const consultSkipped = consult.filter((r) => skips(r, skipBelow)).length;
  const latencies = done.map((r) => r.latency_ms).filter((v): v is number => typeof v === 'number');
  const costs = done.map((r) => r.cost_cny).filter((v): v is number => typeof v === 'number');
  return {
    n: done.length,
    errors: rows.length - done.length,
    planning: planning.length,
    planningMissed,
    consult: consult.length,
    consultSkipped,
    skipRate: consult.length ? consultSkipped / consult.length : null,
    accuracy: done.length ? (planning.length - planningMissed + consultSkipped) / done.length : null,
    p50: percentile(latencies, 50),
    p95: percentile(latencies, 95),
    costPer1000: costs.length ? (costs.reduce((s, v) => s + v, 0) / costs.length) * 1000 : null,
  };
}

/** Upper bound of the miss rate at 95 % when none of n were missed ("rule of three"), else the plain rate. */
export function missBound(missed: number, n: number): number | null {
  if (!n) return null;
  return missed === 0 ? 3 / n : missed / n;
}

export type PipelineRow = { round_id: string; pipeline: string; composite: number | null; total_ms: number | null; cost_cny: number | null };

export type PipelineStats = { pipeline: string; n: number; composite: number | null; deltaVsDirect: number | null; paired: number; totalMs: number | null; p95Ms: number | null; costPerAnswer: number | null };

/** Per pipeline: mean score and, on rounds where "direct" also has a score, the mean paired difference. */
export function pipelineStats(rows: PipelineRow[]): PipelineStats[] {
  const direct = new Map(rows.filter((r) => r.pipeline === 'direct' && r.composite !== null).map((r) => [r.round_id, r.composite as number]));
  const names = [...new Set(rows.map((r) => r.pipeline))];
  return names.map((pipeline) => {
    const mine = rows.filter((r) => r.pipeline === pipeline && r.composite !== null);
    const pairs = mine.filter((r) => direct.has(r.round_id)).map((r) => (r.composite as number) - (direct.get(r.round_id) as number));
    const ms = mine.map((r) => r.total_ms).filter((v): v is number => typeof v === 'number');
    const costs = mine.map((r) => r.cost_cny).filter((v): v is number => typeof v === 'number');
    return {
      pipeline,
      n: mine.length,
      composite: mine.length ? mine.reduce((s, r) => s + (r.composite as number), 0) / mine.length : null,
      deltaVsDirect: pipeline === 'direct' || !pairs.length ? null : pairs.reduce((s, v) => s + v, 0) / pairs.length,
      paired: pipeline === 'direct' ? mine.length : pairs.length,
      totalMs: ms.length ? ms.reduce((s, v) => s + v, 0) / ms.length : null,
      p95Ms: percentile(ms, 95),
      costPerAnswer: costs.length ? costs.reduce((s, v) => s + v, 0) / costs.length : null,
    };
  });
}

export type Verdict = { level: 'good' | 'warn' | 'bad' | 'none' | 'base'; text: string };

/**
 * One line per classifier about whether it can stand in front of Lio as a gate. The bar comes from the research
 * note: no planning message may be skipped (a skipped one is a plan that is never saved), and it is only worth a
 * new call if it skips clearly more generic questions than the code rule already does.
 */
export function gateVerdict(stats: GateStats, ruleSkipRate: number | null, minPlanning = 100): Verdict {
  if (stats.n === 0) return { level: 'none', text: '还没有数据。' };
  if (stats.planningMissed > 0) {
    return { level: 'bad', text: `误跳了 ${stats.planningMissed} 条规划消息，不能当门卫（漏掉的规划就是没保存的行程）。` };
  }
  if (stats.planning < minPlanning) {
    return { level: 'warn', text: `规划题还只跑了 ${stats.planning} 条，没有误跳；样本够 ${minPlanning} 条再下结论。` };
  }
  const rule = ruleSkipRate ?? 0;
  const rate = stats.skipRate ?? 0;
  if (rate < Math.max(2 * rule, rule + 0.15)) {
    return { level: 'warn', text: `没有误跳，但只跳过 ${Math.round(rate * 100)}% 的咨询，比现有规则（${Math.round(rule * 100)}%）好得不够多，多一次调用不划算。` };
  }
  return { level: 'good', text: `${stats.planning} 条规划 0 误跳（95% 置信下误跳率 < ${((missBound(0, stats.planning) ?? 0) * 100).toFixed(1)}%），跳过 ${Math.round(rate * 100)}% 的咨询，现有规则是 ${Math.round(rule * 100)}%。` };
}
