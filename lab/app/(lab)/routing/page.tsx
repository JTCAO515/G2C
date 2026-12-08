import { LIVE_ID, SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { MODEL_EVIDENCE } from '@/lib/model-evidence';
import { answerQuality, JURY_WEIGHTS, MODEL_WEIGHTS, SCORECARD_LIMITS, SPEED_WEIGHTS, summarizeModel, type Observation } from '@/lib/model-scorecard';
import { costCny } from '@/lib/pricing';
import { DIMENSIONS } from '@/lib/prompts';
import { modelAllowed, thinkingMode, type Depth } from '@/lib/providers';
import { available, roundMode } from '@/lib/models';
import { fmt } from '../../ui';

type Filters = { days?: string; scenario?: string; locale?: string; mode?: string; anchor?: string };
type Candidate = { id: string; label: string; model: string; thinking: boolean; depth: Depth | null };
type Evidence = {
  contestant_id: string; model: string; question_id: string; error: string | null; red_line: boolean;
  rule_rate: number | null; tdims: Record<string, number> | null; bdims: Record<string, number> | null;
  baseline_rules: number | null; baseline_red_line: boolean | null;
  first_ms: number | null; turn_ms: number | null; turns: number;
  input_tokens: number | null; output_tokens: number | null; cached_tokens: number | null;
};

const seconds = (value: number | null) => value === null ? '—' : `${fmt(value / 1000, 1)} 秒`;
const signed = (value: number | null) => value === null ? '—' : `${value > 0 ? '+' : ''}${fmt(value, 1)}`;

function observation(row: Evidence): Observation {
  const billed = row.input_tokens !== null && row.input_tokens > 0 && row.output_tokens !== null && row.output_tokens > 0
    ? costCny(row.model, row.input_tokens, row.output_tokens, row.cached_tokens ?? 0)
    : null;
  return {
    questionId: row.question_id,
    error: row.error,
    quality: answerQuality(row.tdims, row.rule_rate, row.red_line),
    baselineQuality: answerQuality(row.bdims, row.baseline_rules, row.baseline_red_line === true),
    firstMs: row.first_ms,
    turnMs: row.turn_ms,
    cost: billed === null ? null : billed / Math.max(1, row.turns),
    redLine: row.red_line,
    dimensions: row.tdims,
  };
}

export default async function ModelScorecards({ searchParams }: { searchParams: Promise<Filters> }) {
  const [filters, roster] = await Promise.all([
    searchParams,
    q<Candidate>(`select id, label, model, thinking, depth from contestants
      where enabled and (grp = 'ref' or id = $1) order by protected desc, created_at, id`, [LIVE_ID]),
  ]);
  const candidates = roster.filter((candidate) => modelAllowed(candidate.model));
  const anchor = candidates.find((candidate) => candidate.id === filters.anchor)
    ?? candidates.find((candidate) => candidate.id === LIVE_ID);
  const days = ['1', '7', '30'].includes(filters.days ?? '') ? Number(filters.days) : 7;
  const scenario = filters.scenario && Object.hasOwn(SCENARIOS, filters.scenario) ? filters.scenario : null;
  const locale = filters.locale === 'zh' || filters.locale === 'en' ? filters.locale : null;
  const multi = filters.mode === 'multi';
  const evidence = anchor
    ? await q<Evidence>(MODEL_EVIDENCE, [candidates.map((c) => c.id), days, scenario, locale, multi, anchor.id, roundMode()])
    : [];
  const grouped = new Map<string, Observation[]>();
  for (const item of evidence) {
    const rows = grouped.get(item.contestant_id) ?? [];
    rows.push(observation(item));
    grouped.set(item.contestant_id, rows);
  }
  const cards = candidates.map((candidate) => ({
    candidate,
    metrics: summarizeModel(grouped.get(candidate.id) ?? []),
  })).sort((a, b) => (b.metrics.score ?? -1) - (a.metrics.score ?? -1) || b.metrics.questions - a.metrics.questions);

  return (
    <>
      <h1>模型评分卡</h1>
      <p className="muted">各模型用同一版提示词答题。质量分来自同题、同轮、同裁判的对照，运行指标覆盖本窗口内已上场的全部尝试。</p>
      <form method="get" className="card row scorecard-filters">
        <label className="field">时间范围<select name="days" defaultValue={String(days)}>
          <option value="1">近 1 天</option><option value="7">近 7 天</option><option value="30">近 30 天</option>
        </select></label>
        <label className="field">题型<select name="scenario" defaultValue={scenario ?? ''}>
          <option value="">全部题型</option>{Object.entries(SCENARIOS).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
        <label className="field">语言<select name="locale" defaultValue={locale ?? ''}>
          <option value="">中英都看</option><option value="zh">中文</option><option value="en">英文</option>
        </select></label>
        <label className="field">对话轮次<select name="mode" defaultValue={multi ? 'multi' : ''}>
          <option value="">全部</option><option value="multi">仅多轮</option>
        </select></label>
        <label className="field">质量对照模型<select name="anchor" defaultValue={anchor?.id ?? ''}>
          {candidates.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select></label>
        <div><button className="primary">应用筛选</button></div>
      </form>

      <div className="model-scorecards">
        {cards.map(({ candidate, metrics: m }) => (
          <article className="card model-scorecard" key={candidate.id}>
            <header>
              <div><h2>{candidate.label}</h2><div className="small muted">{candidate.model} · {thinkingMode(candidate.model, candidate.thinking, candidate.depth)}</div></div>
              <div className="model-total"><strong>{m.scoreRange && m.scoreRange.lower !== m.scoreRange.upper
                ? `${fmt(m.scoreRange.lower, 1)}–${fmt(m.scoreRange.upper, 1)}` : fmt(m.score, 1)}</strong><span>综合分</span>{m.score !== null && <meter min={0} max={100} value={m.score} aria-label="综合分" />}</div>
            </header>
            <p className="small muted">{m.attempts} 次尝试 · {m.questions}/{m.distinctSuccessful} 道成功题有共同评分
              {!available(candidate.model) && ' · 未配置密钥'}
            </p>
            <dl className="model-metrics">
              <div><dt>回答质量</dt><dd>{fmt(m.quality, 1)}</dd><small>较对照 {signed(m.delta)} 分</small></div>
              <div><dt>错误率</dt><dd>{m.reliability === null ? '—' : `${fmt(100 - m.reliability, 1)}%`}</dd><small>{m.failed}/{m.attempts} 次 · 红线 {m.redLines} 次</small></div>
              <div><dt>首字 / 完成 P95</dt><dd>{seconds(m.firstP95)} / {seconds(m.completionP95)}</dd><small>响应得分 {fmt(m.speed, 1)} · 首字后 {seconds(m.generationP95)}</small></div>
              <div><dt>每千条成功回复</dt><dd>{m.cost === null ? '—' : `¥${fmt(m.cost * 1000, 2)}`}</dd><small>质量加权回复/元 {fmt(m.qualityPerYuan, 1)} · {m.costSamples} 份有计量</small></div>
            </dl>
            {(m.quality !== null || m.failed > 0) && (
              <details className="model-breakdown">
                <summary>查看分项</summary>
                <div className="small muted">{DIMENSIONS.map((d) => `${d.name} ${fmt(m.dimensions[d.key], 2)}`).join(' · ')}</div>
                <div className="small muted">超时 {m.failureKinds.timeout} · 截断 {m.failureKinds.truncated} · 其他错误 {m.failureKinds.other} · 费用得分 {fmt(m.costScore, 1)}</div>
              </details>
            )}
            {m.reasons.length > 0 && <p className="small muted">暂未排名 · {m.reasons.join('、')}</p>}
          </article>
        ))}
      </div>
      <details className="card workbench-diagnostics">
        <summary>这套分数怎么算</summary>
        <ul>
          <li>综合分权重为回答质量 {MODEL_WEIGHTS.quality}%、成功率 {MODEL_WEIGHTS.reliability}%、响应耗时 {MODEL_WEIGHTS.speed}%、刊例费用 {MODEL_WEIGHTS.cost}%。</li>
          <li>质量由裁判评分占 80%、代码检查占 20% 构成。裁判维度权重为 {DIMENSIONS.map((d) => `${d.name} ${JURY_WEIGHTS[d.key]}%`).join('、')}。同一道题重跑先取均值，红线失败的回答最高 30 分。</li>
          <li>响应分用首字等待 P95（{SPEED_WEIGHTS.first}%）和首字后耗时 P95（{SPEED_WEIGHTS.generation}%）。各自的计分区间为 {SCORECARD_LIMITS.firstSeconds.join('–')} 秒和 {SCORECARD_LIMITS.generationSeconds.join('–')} 秒，两段都从 100 线性降到 0。完成 P95 另外展示。</li>
          <li>费用按输入、输出及命中缓存 Token 和刊例价估算。每条成功回复从 ¥{SCORECARD_LIMITS.perReplyCny[0]} 到 ¥{SCORECARD_LIMITS.perReplyCny[1]}，得分从 100 线性降到 0。质量加权回复/元 = 质量分 ÷ 100 ÷ 每条回复估算价。失败尝试的费用可能缺失。</li>
          <li>至少 {SCORECARD_LIMITS.independentQuestions} 道共同评分的题，配对与延迟覆盖达到 70%，未触发红线且观察错误率不超过 5% 时才参与综合排名。覆盖窗口最多取最近 1,500 轮。价格证据不足时综合分显示区间，1 分宽度反映未知费用。因密钥、限额或未上场而跳过的轮次单独处理。</li>
        </ul>
      </details>
    </>
  );
}
