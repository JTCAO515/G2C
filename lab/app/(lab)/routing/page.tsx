import { SCENARIOS } from '@/lib/config';
import { q } from '@/lib/db';
import { fmt } from '../../ui';

// Which model answers which kind of question best. This table is the training data for a future router:
// every cell is (question type, language) x model, with quality, latency and size of the answer.
type Cell = { scenario: string; locale: string; model: string; thinking: boolean; n: number; score: number; latency: number; tokens: number };

export default async function Routing({ searchParams }: { searchParams: Promise<{ days?: string }> }) {
  const { days = '7' } = await searchParams;
  const window = Math.max(1, Math.min(90, Number(days) || 7));
  const rows = await q<Cell>(
    `select qn.scenario, qn.locale, c.model, c.thinking, count(*)::int as n, avg(a.composite) as score,
            avg(a.latency_ms) as latency, avg(a.output_tokens) as tokens
     from answers a join rounds r on r.id = a.round_id join questions qn on qn.id = r.question_id
     join contestants c on c.id = a.contestant_id
     where a.composite is not null and a.created_at > now() - make_interval(days => $1)
       and c.prompt_id = 'p-baseline'
     group by qn.scenario, qn.locale, c.model, c.thinking`,
    [window]);
  const models = [...new Set(rows.map((r) => `${r.model}${r.thinking ? ' · 思考' : ''}`))].sort();
  const cells = [...new Set(rows.map((r) => `${r.scenario}|${r.locale}`))].sort();
  const find = (cell: string, model: string) => rows.find((r) => `${r.scenario}|${r.locale}` === cell && `${r.model}${r.thinking ? ' · 思考' : ''}` === model);
  const overall = models.map((m) => {
    const mine = rows.filter((r) => `${r.model}${r.thinking ? ' · 思考' : ''}` === m);
    const n = mine.reduce((s, r) => s + r.n, 0);
    return { m, n, score: n ? mine.reduce((s, r) => s + r.score * r.n, 0) / n : null, latency: n ? mine.reduce((s, r) => s + r.latency * r.n, 0) / n : null };
  }).sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  return (
    <>
      <h1>哪个 AI 更合适</h1>
      <p className="small muted">
        所有 AI 用同一份说明书，看它们在每类问题上的平均分（最近 {window} 天）。每类问题里分数最高、至少答过 5 次的标绿。
        数据攒够了，就能决定“哪类问题交给哪个 AI 回答”——比如紧急求助交给最稳的，闲聊交给最快的。
        换时间范围：{[1, 7, 30].map((d) => <a key={d} href={`/routing?days=${d}`} style={{ marginLeft: 8 }}>{d} 天</a>)}
      </p>
      <h2>整体排名</h2>
      <table>
        <thead><tr><th>AI</th><th className="num">答了几次</th><th className="num">平均分</th><th className="num">平均要等</th></tr></thead>
        <tbody>
          {overall.map((o) => (
            <tr key={o.m}><td>{o.m}</td><td className="num">{o.n}</td><td className="num">{fmt(o.score)}</td><td className="num">{o.latency ? `${fmt(o.latency / 1000, 1)} 秒` : '—'}</td></tr>
          ))}
          {!overall.length && <tr><td colSpan={4} className="muted">还没有数据。</td></tr>}
        </tbody>
      </table>
      <h2>按问题类型和语言分开看</h2>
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
