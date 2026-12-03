import { SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { costCny } from '@/lib/pricing';
import { fmt } from '../../ui';

// Which model answers which kind of question best. This table is the training data for a future router:
// every cell is (question type, language) x model, with quality, latency and size of the answer.
type Cell = { scenario: string; locale: string; model: string; thinking: boolean; n: number; score: number; latency: number; tokens: number; input: number };

export default async function Routing({ searchParams }: { searchParams: Promise<{ days?: string }> }) {
  const { days = '7' } = await searchParams;
  const window = Math.max(1, Math.min(90, Number(days) || 7));
  const rows = await q<Cell>(
    `select qn.scenario, qn.locale, c.model, c.thinking, count(*)::int as n, avg(a.composite) as score,
            avg(coalesce(a.turn_ms, a.latency_ms / greatest(1, jsonb_array_length(qn.turns)))) as latency,
            avg(a.output_tokens::float / greatest(1, jsonb_array_length(qn.turns))) as tokens,
            avg(a.input_tokens::float / greatest(1, jsonb_array_length(qn.turns))) as input
     from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
     join contestants c on c.id = a.contestant_id
     where a.composite is not null and a.created_at > now() - make_interval(days => $1)
       and c.prompt_id in (select id from prompts where author = 'repo')
     group by qn.scenario, qn.locale, c.model, c.thinking`,
    [window]);
  const models = [...new Set(rows.map((r) => `${r.model}${r.thinking ? ' · 思考' : ''}`))].sort();
  const cells = [...new Set(rows.map((r) => `${r.scenario}|${r.locale}`))].sort();
  const find = (cell: string, model: string) => rows.find((r) => `${r.scenario}|${r.locale}` === cell && `${r.model}${r.thinking ? ' · 思考' : ''}` === model);
  const overall = models.map((m) => {
    const mine = rows.filter((r) => `${r.model}${r.thinking ? ' · 思考' : ''}` === m);
    const n = mine.reduce((s, r) => s + r.n, 0);
    const avg = (f: (r: Cell) => number) => (n ? mine.reduce((s, r) => s + f(r) * r.n, 0) / n : null);
    const input = avg((r) => Number(r.input)), output = avg((r) => Number(r.tokens));
    return { m, n, score: avg((r) => Number(r.score)), latency: avg((r) => Number(r.latency)),
      cost: input === null || output === null || !mine[0] ? null : costCny(mine[0].model, input, output) };
  }).sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  return (
    <>
      <h1>模型路由</h1>
      <p className="small muted">
        统一使用现役提示词，近 {window} 天。每类最高分（样本 ≥ 5）标绿。
        范围：{[1, 7, 30].map((d) => <a key={d} href={`/routing?days=${d}`} style={{ marginLeft: 8 }}>{d} 天</a>)}
      </p>
      <h2>总体</h2>
      <table>
        <thead><tr><th>模型</th><th className="num">样本</th><th className="num">综合分</th><th className="num">单轮耗时</th><th className="num">单次费用</th></tr></thead>
        <tbody>
          {overall.map((o) => (
            <tr key={o.m}><td>{o.m}</td><td className="num">{o.n}</td><td className="num">{fmt(o.score)}</td><td className="num">{o.latency ? `${fmt(o.latency / 1000, 1)} 秒` : '—'}</td><td className="num">{o.cost === null ? '—' : `¥${o.cost.toFixed(4)}`}</td></tr>
          ))}
          {!overall.length && <tr><td colSpan={5} className="muted">暂无数据。</td></tr>}
        </tbody>
      </table>
      <h2>按题型与语言</h2>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ minWidth: 300 + models.length * 90 }}>
          <thead>
            <tr><th>题型</th>{models.map((m) => <th key={m} className="num" style={{ fontSize: 12 }}>{m.replace(/^[^/]+\//, '')}</th>)}</tr>
          </thead>
          <tbody>
            {cells.map((cell) => {
              const [scenario, locale] = cell.split('|');
              const best = models.map((m) => find(cell, m)).filter((x): x is Cell => !!x && x.n >= 5).sort((a, b) => b.score - a.score)[0];
              return (
                <tr key={cell}>
                  <td>{SCENARIOS[scenario] ?? scenario} · {locale === 'zh' ? '中' : '英'}</td>
                  {models.map((m) => {
                    const x = find(cell, m);
                    const top = x && best && x === best;
                    return <td key={m} className="num" style={top ? { background: 'var(--good-bg)', color: 'var(--good)' } : undefined}>{x ? `${fmt(x.score)}` : '—'}<div className="small muted">{x ? `${x.n} 次` : ''}</div></td>;
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
