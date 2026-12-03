import Link from 'next/link';
import { LIVE_ID } from '@/lib/config';
import { getSettings, one, q } from '@/lib/db';
import { HARNESS_AREAS } from '@/lib/prompts';
import { leaderboard } from '@/lib/engine';
import { harnessNow, runNow, setPaused } from '../actions';
import { fmt, ScoreTag, when } from '../ui';

export default async function Overview() {
  // All independent, so they run at once: one database round trip of wall time instead of seven.
  const [settings, today, questions, queue, board, recent, events, directions] = await Promise.all([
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
    q<{ id: string; report_id: string; area: string; title: string; problem: string | null; test_status: string }>(
      `select i.id, i.report_id, i.area, i.title, i.problem, i.test_status
       from harness_items i join harness_reports r on r.id = i.report_id
       where r.status = 'ready' and r.trigger <> 'manual_prompt' and i.decision in ('pending', 'later')
       order by r.created_at desc, i.idx limit 5`),
  ]);
  const prod = board.filter((c) => c.grp === 'prod');
  const ref = board.filter((c) => c.grp === 'ref');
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
      <section className="workbench-hero" aria-labelledby="workbench-title">
        <div>
          <h1 id="workbench-title">Harness 工作台</h1>
          <p>用游客问答找出 Lio 的问题，试一条提示词，再用证据决定下一步该改哪里。</p>
          <div className="actions">
            <Link href="/harness#prompt-trial" className="button workbench-primary">做 Harness 对照</Link>
            <form action={harnessNow}><button type="submit">生成改进报告</button></form>
          </div>
        </div>
        <dl className="workbench-totals">
          <div><dt>近 24 小时</dt><dd>{today?.rounds ?? 0} 轮</dd></div>
          <div><dt>待人工抽查</dt><dd><Link href="/review">{queue?.n ?? 0} 轮</Link></dd></div>
          <div><dt>题库</dt><dd><Link href="/questions">{questions?.total ?? 0} 道题</Link></dd></div>
        </dl>
      </section>

      <section className="workbench-directions" aria-labelledby="direction-title">
        <div className="workbench-section-heading">
          <h2 id="direction-title">待审核的改进方向</h2>
          <Link href="/harness">所有报告 →</Link>
        </div>
        {directions.length ? (
          <ul className="workbench-list">
            {directions.map((item) => (
              <li key={item.id}>
                <span className={`tag ${item.area === 'skill' ? 'good' : 'accent'}`}>{HARNESS_AREAS[item.area] ?? item.area}</span>
                <div>
                  <Link className="workbench-direction-title" href={`/harness/${item.report_id}#${item.id}`}>{item.title}</Link>
                  {item.problem && <div className="small muted">{item.problem}</div>}
                </div>
                <span className="small muted">{item.test_status === 'done' ? '已实测' : item.test_status === 'running' ? '实测中' : '待审核'}</span>
              </li>
            ))}
          </ul>
        ) : <div className="card muted">生成报告后，这里会列出可验证的提示词、回答结构、流程和 Skill 建议。</div>}
      </section>

      <details className="card workbench-diagnostics">
        <summary>模型与运行诊断</summary>
        <div className="actions">
          <form action={runNow}><button type="submit">立即跑一轮</button></form>
          <form action={setPaused}>
            <input type="hidden" name="paused" value={settings.paused ? '0' : '1'} />
            <button type="submit">{settings.paused ? '恢复自动运行' : '暂停自动运行'}</button>
          </form>
          <Link href="/trials">同题对照</Link>
          <Link href="/speed">速度与费用</Link>
        </div>
        <h2>现役与提示词变体</h2>
        <Table rows={prod} />
        <h2>参照模型</h2>
        <Table rows={ref} />
      </details>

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
