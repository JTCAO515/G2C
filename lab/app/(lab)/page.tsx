import Link from 'next/link';
import { LIVE_ID, SUBJECTS } from '@/lib/config';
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
         (select composite from answers a where a.round_id = r.id and a.contestant_id = '${LIVE_ID}') as base
       from rounds r join questions qn on qn.id = r.question_id order by r.created_at desc limit 12`),
    q<{ at: string; kind: string; message: string; ref: string | null }>(`select * from events order by id desc limit 15`),
  ]);
  const prod = board.filter((c) => c.grp === 'prod');
  const ref = board.filter((c) => c.grp === 'ref');
  const baseline = board.find((c) => c.id === LIVE_ID);
  const bestRef = ref.filter((c) => c.composite !== null).sort((a, b) => (b.composite ?? 0) - (a.composite ?? 0))[0];

  const Table = ({ rows }: { rows: typeof board }) => (
    <table>
      <thead>
        <tr>
          <th>选手</th><th className="hide-sm">模型</th><th className="num">轮数</th><th className="num">综合分</th>
          <th className="num">裁判均分</th><th className="num">规则通过</th><th className="num">胜率</th><th></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
            <td>{c.label}{c.recommended && <span className="tag good" style={{ marginLeft: 6 }}>推荐进产品</span>}</td>
            <td className="small muted hide-sm">{c.model}{c.thinking ? ' · 思考' : ''}</td>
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
        <div className="metric"><div className="k">近 24 小时</div><div className="v">{today?.rounds ?? 0} 轮</div><div className="small muted">{today?.answers ?? 0} 份回答</div></div>
        <div className="metric"><div className="k">现役综合分</div><div className="v">{fmt(baseline?.composite)}</div><div className="small muted">{baseline?.label ?? '—'}</div></div>
        <div className="metric"><div className="k">最佳参照</div><div className="v">{fmt(bestRef?.composite)}</div><div className="small muted">{bestRef?.label ?? '—'}</div></div>
        <div className="metric"><div className="k">题库</div><div className="v">{questions?.total ?? 0}</div><div className="small muted">生成 {questions?.generated ?? 0} · 人工 {questions?.manual ?? 0}</div></div>
        <div className="metric"><div className="k">待抽查</div><div className="v"><Link href="/review">{queue?.n ?? 0}</Link></div></div>
      </div>

      <div className="actions" style={{ marginTop: 14 }}>
        <form action={runNow}><button className="primary" type="submit">立即跑一轮</button></form>
        <form action={evolveNow}><button type="submit">立即迭代提示词</button></form>
        <form action={setPaused}>
          <input type="hidden" name="paused" value={settings.paused ? '0' : '1'} />
          <button type="submit">{settings.paused ? '恢复自动运行' : '暂停自动运行'}</button>
        </form>
        <span className="small muted">后台运行，约 1–3 分钟出结果。</span>
      </div>

      <h2>上线组</h2>
      <p className="small muted">现役模型，仅提示词不同。近 60 轮。</p>
      <Table rows={prod} />

      <h2>参照组</h2>
      <p className="small muted">其他模型，使用现役提示词。</p>
      <Table rows={ref} />
      <p className="small muted">综合分 = 规则通过率 × 25% + 裁判均分 × 75%（满分 100）。胜率 = 裁判排名中胜出的比例。</p>

      <h2>最近对战</h2>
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
          {!recent.length && <tr><td colSpan={5} className="muted">暂无对战。</td></tr>}
        </tbody>
      </table>

      <h2>训练科目</h2>
      <div className="tags">
        {SUBJECTS.map((s) => <span key={s.id} className={`tag ${s.status === 'running' ? 'good' : ''}`}>{s.name}{s.status === 'running' ? ' · 运行中' : ' · 未开始'}</span>)}
      </div>

      <h2>事件</h2>
      <div className="card">
        {events.map((e, i) => (
          <div className="event" key={i}><span className="muted">{when(e.at)}</span>　<span className={`tag ${e.kind === 'error' ? 'bad' : ''}`}>{EVENT_NAMES[e.kind] ?? e.kind}</span>　{e.message}</div>
        ))}
      </div>
    </>
  );
}

const EVENT_NAMES: Record<string, string> = {
  error: '错误', evolve: '提示词迭代', generate: '出题', harness: 'Harness', manual: '手动', question: '题目',
  recommend: '推荐', retire: '停用', rule: '规则', settings: '设置', decision: '意图识别',
};
