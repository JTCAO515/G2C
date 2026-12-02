import Link from 'next/link';
import { SUBJECTS } from '@/lib/config';
import { getSettings, one, q } from '@/lib/db';
import { leaderboard } from '@/lib/engine';
import { evolveNow, runNow, setPaused } from '../actions';
import { fmt, ScoreTag, when } from '../ui';

export default async function Overview() {
  // All independent, so they run at once: one database round trip of wall time instead of seven.
  const [settings, today, questions, queue, board, recent, events] = await Promise.all([
    getSettings(),
    one<{ rounds: number; answers: number }>(
      `select (select count(*)::int from rounds where created_at > now() - interval '24 hours') as rounds,
              (select count(*)::int from answers where created_at > now() - interval '24 hours') as answers`),
    one<{ total: number; generated: number; manual: number }>(
      `select count(*)::int as total, count(*) filter (where source = 'generated')::int as generated,
              count(*) filter (where source = 'manual')::int as manual from questions where status = 'active'`),
    one<{ n: number }>(`select count(*)::int as n from rounds where needs_review and not reviewed`),
    leaderboard(),
    q<{ id: string; created_at: string; turns: string[]; best: number | null; base: number | null; review_reason: string | null }>(
      `select r.id, r.created_at, qn.turns, r.review_reason,
         (select max(composite) from answers a where a.round_id = r.id) as best,
         (select composite from answers a where a.round_id = r.id and a.contestant_id = 'lio-flash') as base
       from rounds r join questions qn on qn.id = r.question_id order by r.created_at desc limit 12`),
    q<{ at: string; kind: string; message: string; ref: string | null }>(`select * from events order by id desc limit 15`),
  ]);
  const prod = board.filter((c) => c.grp === 'prod');
  const ref = board.filter((c) => c.grp === 'ref');
  const baseline = board.find((c) => c.id === 'lio-flash');
  const bestRef = ref.filter((c) => c.composite !== null).sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0))[0];

  const Table = ({ rows }: { rows: typeof board }) => (
    <table>
      <thead>
        <tr><th>选手</th><th>模型</th><th className="num">轮数</th><th className="num">综合</th><th className="num">裁判</th><th className="num">代码检查</th><th className="num">名次胜率</th><th></th></tr>
      </thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
            <td>{c.label}{c.recommended && <span className="tag good" style={{ marginLeft: 6 }}>推荐进产品</span>}</td>
            <td className="small muted">{c.model}{c.thinking ? ' · 思考' : ''}</td>
            <td className="num">{c.n}</td>
            <td className="num"><ScoreTag value={c.composite} /></td>
            <td className="num">{fmt(c.jury)}</td>
            <td className="num">{c.rules === null ? '—' : `${fmt(c.rules * 100)}%`}</td>
            <td className="num">{c.wins + c.losses ? `${fmt((c.wins / (c.wins + c.losses)) * 100)}%` : '—'}</td>
            <td className="small">{c.enabled ? '' : '已停用'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <>
      <h1>总览</h1>
      <div className="metrics">
        <div className="metric"><div className="k">近 24 小时</div><div className="v">{today?.rounds ?? 0} 轮</div></div>
        <div className="metric"><div className="k">现役 Lio 综合分</div><div className="v">{fmt(baseline?.composite)}</div></div>
        <div className="metric"><div className="k">最强参照综合分</div><div className="v">{fmt(bestRef?.composite)}</div></div>
        <div className="metric"><div className="k">题库</div><div className="v">{questions?.total ?? 0} 题</div><div className="small muted">模型出 {questions?.generated ?? 0} · 我出 {questions?.manual ?? 0}</div></div>
        <div className="metric"><div className="k">等你抽查</div><div className="v"><Link href="/review">{queue?.n ?? 0} 条</Link></div></div>
      </div>

      <div className="actions" style={{ marginTop: 14 }}>
        <form action={runNow}><button className="primary" type="submit">立即跑一轮</button></form>
        <form action={evolveNow}><button type="submit">立即提一版新提示词</button></form>
        <form action={setPaused}>
          <input type="hidden" name="paused" value={settings.paused ? '0' : '1'} />
          <button type="submit">{settings.paused ? '恢复自动运行' : '暂停自动运行'}</button>
        </form>
        <span className="small muted">按钮触发的工作在后台跑，一轮通常 1–3 分钟，刷新页面看结果。</span>
      </div>

      <h2>上线组：现役模型，比的是提示词</h2>
      <p className="small muted">这里的冠军提示词才有资格进产品。新变体由“反思模型”读低分题后提出，和现役同台比。综合分 = 代码检查 25% + 裁判 75%，近 60 轮。</p>
      <Table rows={prod} />

      <h2>参照组：更强的模型，用同一份现役提示词</h2>
      <p className="small muted">看上限在哪，也给上线组提供高分样例。</p>
      <Table rows={ref} />

      <h2>最近的轮次</h2>
      <table>
        <thead><tr><th>时间</th><th>问题</th><th className="num">现役</th><th className="num">本轮最高</th><th></th></tr></thead>
        <tbody>
          {recent.map((r) => (
            <tr key={r.id}>
              <td className="small muted">{when(r.created_at)}</td>
              <td><Link href={`/rounds/${r.id}`}>{r.turns.join(' → ').slice(0, 80)}</Link></td>
              <td className="num"><ScoreTag value={r.base} /></td>
              <td className="num"><ScoreTag value={r.best} /></td>
              <td className="small">{r.review_reason && <span className="tag warn">{r.review_reason}</span>}</td>
            </tr>
          ))}
          {!recent.length && <tr><td colSpan={5} className="muted">还没有跑过。点“立即跑一轮”。</td></tr>}
        </tbody>
      </table>

      <h2>科目</h2>
      <div className="tags">
        {SUBJECTS.map((s) => <span key={s.id} className={`tag ${s.status === 'running' ? 'good' : ''}`}>{s.name}{s.status === 'running' ? ' · 运行中' : ' · 待解锁'}</span>)}
      </div>

      <h2>动态</h2>
      <div className="card">
        {events.map((e, i) => (
          <div className="event" key={i}><span className="muted">{when(e.at)}</span>　<span className={`tag ${e.kind === 'error' ? 'bad' : ''}`}>{e.kind}</span>　{e.message}</div>
        ))}
      </div>
    </>
  );
}
