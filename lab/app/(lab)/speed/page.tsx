import { roundMode } from '@/lib/models';
import Link from 'next/link';
import { isLive } from '@/lib/config';
import { q } from '@/lib/db';
import { DEFAULT_WEIGHTS, MIN_SAMPLES, paretoFront, recommend, value, type Weights } from '@/lib/plan';
import { costCny, PRICES, priceFor } from '@/lib/pricing';
import { thinkingMode, type Depth } from '@/lib/providers';
import { fmt, when } from '../../ui';

// Speed and cost of each model on the same prompt (the repo's live prompt), per reply. Answers recorded before turn_ms existed
// take their whole-conversation time divided by the number of turns; time to first character exists only for
// answers recorded since replies are streamed.
type ModelRow = {
  model: string; thinking: boolean; depth: Depth | null; n: number; score: number | null;
  p50: number | null; p90: number | null; ttft50: number | null; ttft90: number | null; ttft_n: number;
  slow: number; out_turn: number | null; in_turn: number | null; reasoning_turn: number | null; cached_turn: number | null; tps: number | null;
};
type SlowRow = {
  round_id: string; label: string; model: string; thinking: boolean; turn_ms: number; first_token_ms: number | null;
  out_turn: number; reasoning_turn: number | null; turns: number; created_at: string; question: string[];
};
type SpendRow = { model: string; calls: number; failures: number; input_tokens: string; output_tokens: string };

const SLOW_MS = 10_000;
const sec = (ms: number | null | undefined) => (ms === null || ms === undefined ? '—' : `${(ms / 1000).toFixed(1)}`);
const yuan = (v: number | null, digits = 4) => (v === null ? '—' : `¥${v.toFixed(digits)}`);

/** The most likely reason one reply was slow, from what was recorded about it. */
function slowReason(r: SlowRow): string {
  if ((r.reasoning_turn ?? 0) > 300) return `思考 ${Math.round(r.reasoning_turn!)} token`;
  if (r.first_token_ms !== null && r.first_token_ms > r.turn_ms * 0.6) return `首字等了 ${sec(r.first_token_ms)} 秒`;
  if (r.out_turn > 700) return `输出长（${Math.round(r.out_turn)} token）`;
  const rate = r.first_token_ms !== null && r.turn_ms > r.first_token_ms ? r.out_turn / ((r.turn_ms - r.first_token_ms) / 1000) : null;
  if (rate !== null && r.out_turn > 0 && rate < 25) return `生成慢（${rate.toFixed(0)} token/秒）`;
  return r.first_token_ms === null ? '无首字数据' : '—';
}

export default async function SpeedPage({ searchParams }: { searchParams: Promise<{ days?: string; t?: string; c?: string }> }) {
  const { days = '7', t, c } = await searchParams;
  const window = Math.max(1, Math.min(90, Number(days) || 7));
  const weight = (raw: string | undefined, fallback: number) => (raw !== undefined && raw !== '' && Number.isFinite(Number(raw)) ? Math.max(0, Number(raw)) : fallback);
  const weights: Weights = { perSecond: weight(t, DEFAULT_WEIGHTS.perSecond), perCent: weight(c, DEFAULT_WEIGHTS.perCent) };
  const since = new Date(Date.now() - (window - 1) * 86_400_000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
  const perTurn = `greatest(1, coalesce(a.turns, jsonb_array_length(qn.turns)))`;
  const turnMs = `coalesce(a.turn_ms, a.latency_ms / ${perTurn})`;
  const [models, slow, spend] = await Promise.all([
    q<ModelRow>(
      `with x as (
         select c.model, c.thinking, c.depth, a.composite, ${turnMs} as turn_ms, a.first_token_ms,
           a.output_tokens::float / ${perTurn} as out_turn, a.input_tokens::float / ${perTurn} as in_turn,
           a.reasoning_tokens::float / ${perTurn} as reasoning_turn, a.cached_tokens::float / ${perTurn} as cached_turn
         from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
         join contestants c on c.id = a.contestant_id
         where r.data_mode = $2 and a.error is null and a.latency_ms is not null and c.prompt_id in (select id from prompts where author = 'repo')
           and a.created_at > now() - make_interval(days => $1))
       select model, thinking, depth, count(*)::int as n, avg(composite) as score,
         percentile_cont(0.5) within group (order by turn_ms) as p50, percentile_cont(0.9) within group (order by turn_ms) as p90,
         percentile_cont(0.5) within group (order by first_token_ms) as ttft50, percentile_cont(0.9) within group (order by first_token_ms) as ttft90,
         count(first_token_ms)::int as ttft_n, avg(case when turn_ms >= ${SLOW_MS} then 1.0 else 0 end) as slow,
         avg(out_turn) as out_turn, avg(in_turn) as in_turn, avg(reasoning_turn) as reasoning_turn, avg(cached_turn) as cached_turn,
         avg(case when first_token_ms is not null and turn_ms > first_token_ms + 200 then out_turn / ((turn_ms - first_token_ms) / 1000.0) end) as tps
       from x group by model, thinking, depth`,
      [window, roundMode()]),
    q<SlowRow>(
      `select r.id as round_id, c.label, c.model, c.thinking, ${turnMs} as turn_ms, a.first_token_ms,
         a.output_tokens::float / ${perTurn} as out_turn, a.reasoning_tokens::float / ${perTurn} as reasoning_turn,
         ${perTurn} as turns, a.created_at, qn.turns as question
       from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
       join contestants c on c.id = a.contestant_id
       where r.data_mode = $2 and a.error is null and a.latency_ms is not null and a.created_at > now() - make_interval(days => $1)
       order by ${turnMs} desc limit 15`,
      [window, roundMode()]),
    q<SpendRow>(
      `select model, sum(calls)::int as calls, sum(failures)::int as failures, sum(input_tokens)::text as input_tokens,
         sum(output_tokens)::text as output_tokens from usage where day >= $1 group by model order by model`,
      [since]),
  ]);

  const priced = models.map((m) => ({
    ...m,
    key: `${m.model}|${m.thinking}|${m.depth ?? ''}`,
    mode: thinkingMode(m.model, m.thinking, m.depth),
    score: m.score === null ? null : Number(m.score),
    seconds: m.p50 === null ? null : Number(m.p50) / 1000,
    cost: m.in_turn === null || m.out_turn === null ? null : costCny(m.model, m.in_turn, m.out_turn, m.cached_turn ?? 0),
  }));
  // Options for the plan: every model × thinking level with a score and a time.
  const options = priced.filter((m) => m.score !== null && m.seconds !== null).map((m) => ({ ...m, score: m.score!, seconds: m.seconds! }));
  const front = paretoFront(options.filter((o) => o.n >= MIN_SAMPLES));
  const live = options.find((o) => isLive(o));
  const picks = recommend(options, live?.score ?? null, weights);
  const valueOf = new Map(options.map((o) => [o.key, value(o, weights)]));
  const rows = priced.sort((a, b) => (valueOf.get(b.key) ?? -Infinity) - (valueOf.get(a.key) ?? -Infinity));
  const name = (o: { model: string; mode: string }) => `${o.model.replace(/^[^/]+\//, '')} · ${o.mode}`;
  const pickCards: [string, string, (typeof options)[number] | undefined][] = [
    ['综合最优', `效益分最高`, picks.best],
    ['质量最高', '综合分最高', picks.quality],
    ['最快', '不低于现役分数里单轮最快', picks.fastest],
    ['最省', '不低于现役分数里单次最便宜', picks.cheapest],
  ];
  const spendRows = spend.map((s) => ({ ...s, cost: costCny(s.model, Number(s.input_tokens), Number(s.output_tokens)) }));
  const spendTotal = spendRows.reduce((sum, s) => sum + (s.cost ?? 0), 0);

  return (
    <>
      <h1>速度与费用</h1>
      <p className="small muted">
        同一提示词（仓库现役版），按单条回复统计，近 {window} 天。首字 = 开始请求到第一个字；单轮 = 一条回复的总耗时。
        范围：{[1, 7, 30].map((d) => <a key={d} href={`/speed?days=${d}`} style={{ marginLeft: 8 }}>{d} 天</a>)}
      </p>

      <h2>最优方案</h2>
      <div className="metrics">
        {pickCards.map(([title, rule, o]) => (
          <div className="metric" key={title}>
            <div className="k">{title}</div>
            <div className="v" style={{ fontSize: 16 }}>{o ? name(o) : '样本不足'}</div>
            <div className="small muted">
              {o ? `${fmt(o.score)} 分 · ${o.seconds.toFixed(1)} 秒 · ${yuan(o.cost)}` : `每项至少 ${MIN_SAMPLES} 条`}<br />{rule}
            </div>
          </div>
        ))}
      </div>
      <form className="small" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginTop: 8 }}>
        <input type="hidden" name="days" value={window} />
        <span className="muted">效益分 = 综合分 − 单轮每秒扣</span>
        <input type="number" name="t" step="0.1" min="0" defaultValue={weights.perSecond} style={{ width: 70 }} />
        <span className="muted">分 − 单次每 1 分钱扣</span>
        <input type="number" name="c" step="0.1" min="0" defaultValue={weights.perCent} style={{ width: 70 }} />
        <span className="muted">分</span>
        <button type="submit">重算</button>
      </form>
      <p className="small muted">
        现役：{live ? `${fmt(live.score)} 分 · ${live.seconds.toFixed(1)} 秒 · ${yuan(live.cost)}` : '—'}。
        “前沿”= 没有别的组合在分数、速度、费用上都不差且至少一项更好。样本少于 {MIN_SAMPLES} 条的组合不参与前沿和推荐。
      </p>

      <h2>模型 × 思考档位</h2>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ minWidth: 1180 }}>
          <thead>
            <tr>
              <th>模型 · 思考</th><th className="num">样本</th><th className="num">综合分</th><th className="num">效益分</th>
              <th className="num">首字 p50</th><th className="num">首字 p90</th><th className="num">单轮 p50</th><th className="num">单轮 p90</th>
              <th className="num">≥10 秒</th><th className="num">生成速度</th><th className="num">输出 token</th><th className="num">思考 token</th>
              <th className="num">单次费用</th><th className="num">千次费用</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.key}>
                <td>
                  {name(m)}
                  {isLive(m) && <span className="tag good" style={{ marginLeft: 6 }}>现役</span>}
                  {front.has(m.key) && <span className="tag" style={{ marginLeft: 6 }}>前沿</span>}
                  {priceFor(m.model)?.estimate && <span className="tag" style={{ marginLeft: 6 }} title="单价来自第三方">估价</span>}
                </td>
                <td className="num">{m.n}</td>
                <td className="num">{fmt(m.score)}</td>
                <td className="num">{valueOf.has(m.key) ? fmt(valueOf.get(m.key), 1) : '—'}</td>
                <td className="num">{sec(m.ttft50)}{m.ttft_n > 0 && m.ttft_n < m.n && <div className="small muted">{m.ttft_n} 条</div>}</td>
                <td className="num">{sec(m.ttft90)}</td>
                <td className="num">{sec(m.p50)}</td>
                <td className="num">{sec(m.p90)}</td>
                <td className="num">{m.slow > 0.2 ? <span className="tag bad">{Math.round(m.slow * 100)}%</span> : `${Math.round(m.slow * 100)}%`}</td>
                <td className="num">{m.tps === null ? '—' : `${Math.round(m.tps)}/秒`}</td>
                <td className="num">{fmt(m.out_turn)}</td>
                <td className="num">{m.reasoning_turn === null ? '—' : fmt(m.reasoning_turn)}</td>
                <td className="num">{yuan(m.cost)}</td>
                <td className="num">{m.cost === null ? '—' : `¥${(m.cost * 1000).toFixed(2)}`}</td>
              </tr>
            ))}
            {!rows.length && <tr><td colSpan={14} className="muted">暂无数据。</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="small muted">
        时间单位为秒。生成速度 = 输出 token ÷（单轮 − 首字）。费用 = 单条回复的平均输入、输出 token × 公开单价，不含免费额度和折扣。
        lab 部署在美国东部，国内模型的首字比在国内调用多一段跨洋网络时间。
      </p>

      <h2>最慢的回复</h2>
      <table>
        <thead><tr><th>时间</th><th>选手</th><th className="num">单轮</th><th className="num">首字</th><th className="num">输出 token</th><th>主要原因</th></tr></thead>
        <tbody>
          {slow.map((r) => (
            <tr key={`${r.round_id}${r.label}`}>
              <td className="small muted">{when(r.created_at)}</td>
              <td>
                <Link href={`/rounds/${r.round_id}`}>{r.label}</Link>
                <div className="small muted">{r.question.join(' → ').slice(0, 50)}{r.turns > 1 ? `（${r.turns} 轮）` : ''}</div>
              </td>
              <td className="num">{sec(r.turn_ms)}</td>
              <td className="num">{sec(r.first_token_ms)}</td>
              <td className="num">{fmt(r.out_turn)}</td>
              <td className="small">{slowReason(r)}</td>
            </tr>
          ))}
          {!slow.length && <tr><td colSpan={6} className="muted">暂无数据。</td></tr>}
        </tbody>
      </table>

      <h2>lab 花费（近 {window} 天）</h2>
      <table>
        <thead><tr><th>模型</th><th className="num">调用</th><th className="num">失败</th><th className="num">输入 token</th><th className="num">输出 token</th><th className="num">估算费用</th></tr></thead>
        <tbody>
          {spendRows.map((s) => (
            <tr key={s.model}>
              <td>{s.model}</td><td className="num">{s.calls}</td><td className="num">{s.failures}</td>
              <td className="num">{Number(s.input_tokens).toLocaleString()}</td><td className="num">{Number(s.output_tokens).toLocaleString()}</td>
              <td className="num">{s.cost === null ? '未定价' : yuan(s.cost, 2)}</td>
            </tr>
          ))}
          {spendRows.length > 0 && <tr><td><b>合计</b></td><td colSpan={4}></td><td className="num"><b>{yuan(spendTotal, 2)}</b></td></tr>}
          {!spendRows.length && <tr><td colSpan={6} className="muted">暂无调用。</td></tr>}
        </tbody>
      </table>
      <p className="small muted">含答题、裁判、出题、反思和诊断的全部调用；不计缓存折扣，按高峰价，偏保守。以各家账单为准。</p>

      <details style={{ marginTop: 12 }}>
        <summary className="small">单价表（元 / 百万 token）</summary>
        <table style={{ marginTop: 8 }}>
          <thead><tr><th>模型</th><th className="num">输入</th><th className="num">缓存输入</th><th className="num">输出</th><th>来源</th></tr></thead>
          <tbody>
            {Object.entries(PRICES).map(([model, p]) => (
              <tr key={model}>
                <td>{model}</td><td className="num">{p.input.toFixed(2)}</td><td className="num">{(p.cached ?? p.input).toFixed(2)}</td>
                <td className="num">{p.output.toFixed(2)}</td>
                <td className="small">{p.estimate ? '估价 · ' : ''}{p.source}（{p.checked}）{p.note ? ` · ${p.note}` : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}
