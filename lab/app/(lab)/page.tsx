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
        <tr>
          <th>选手</th><th className="hide-sm">用的 AI</th><th className="num">答了几题</th><th className="num">总分</th>
          <th className="num">老师打分</th><th className="num">硬规则过关</th><th className="num">比赛胜率</th><th></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}>
            <td>{c.label}{c.recommended && <span className="tag good" style={{ marginLeft: 6 }}>建议放进 App</span>}</td>
            <td className="small muted hide-sm">{c.model}{c.thinking ? ' · 先想再答' : ''}</td>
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
      <div className="card" style={{ marginBottom: 14 }}>
        <b>这个网站在做什么？</b>把它想成一个<b>给导游 AI 考试的考场</b>：
        <ol style={{ margin: '6px 0 6px', paddingLeft: 22 }}>
          <li><b>出题</b>：每隔几分钟出一道外国游客会问的题，比如“我带两个大箱子，坐地铁去王府井方便吗？”</li>
          <li><b>答题</b>：App 里现在的 Lio，和几家别的（往往更强的）AI，同时回答这道题。</li>
          <li><b>阅卷</b>：再请另外几家 AI 当<b>阅卷老师</b>，看不到是谁答的，按“答没答到点子上、对不对、好不好读”等打分，满分 100。</li>
          <li><b>你抽查</b>：你偶尔来看几份，觉得老师判得不对，写一句意见，以后老师就照你的意思判。</li>
        </ol>
        <span className="small muted">目的：找出 Lio 哪里答得不好、怎么改能更好。这里试出来的改动<b>不会自己跑到 App 里</b>，要你点头后才由 Claude 去改。</span>
      </div>

      <div className="metrics">
        <div className="metric"><div className="k">最近 24 小时考了</div><div className="v">{today?.rounds ?? 0} 轮</div><div className="small muted">一轮 = 一道题</div></div>
        <div className="metric"><div className="k">Lio 平均分</div><div className="v">{fmt(baseline?.composite)}</div><div className="small muted">App 里现在的 Lio，满分 100</div></div>
        <div className="metric"><div className="k">最强对手平均分</div><div className="v">{fmt(bestRef?.composite)}</div><div className="small muted">{bestRef?.label ?? '—'}</div></div>
        <div className="metric"><div className="k">题库</div><div className="v">{questions?.total ?? 0} 道</div><div className="small muted">AI 出的 {questions?.generated ?? 0} · 你出的 {questions?.manual ?? 0}</div></div>
        <div className="metric"><div className="k">等你抽查</div><div className="v"><Link href="/review">{queue?.n ?? 0} 份</Link></div><div className="small muted">点进去看</div></div>
      </div>

      <div className="actions" style={{ marginTop: 14 }}>
        <form action={runNow}><button className="primary" type="submit">马上考一轮</button></form>
        <form action={evolveNow}><button type="submit">让 AI 马上改一版说明书</button></form>
        <form action={setPaused}>
          <input type="hidden" name="paused" value={settings.paused ? '0' : '1'} />
          <button type="submit">{settings.paused ? '继续自动考试' : '暂停自动考试'}</button>
        </form>
        <span className="small muted">点了之后在后台跑，一轮大约 1–3 分钟，过一会儿刷新页面就能看到。</span>
      </div>

      <h2>Lio 自己：同一个 AI，换不同的“说明书”比</h2>
      <p className="small muted">
        “说明书”（也叫提示词）就是我们事先交代给 AI 的话，比如“先说结论、别太长”。这一组用的 AI 和 App 里一样，只换说明书。
        系统会自己看 Lio 答得差的题，写一版新说明书放进来和原版比；分数最高的那版，你同意后才会放进 App。分数看最近 60 轮。
      </p>
      <Table rows={prod} />

      <h2>对照组：别家的 AI，用同一份说明书</h2>
      <p className="small muted">用来看“好答案”大概能做到多好，Lio 和它们差多少，也给 Lio 提供高分范例。</p>
      <Table rows={ref} />
      <p className="small muted">
        怎么看这两张表：<b>总分</b> = 老师打分占 75% + 硬规则过关占 25%。<b>老师打分</b>是几位阅卷 AI 的平均分。
        <b>硬规则</b>是程序自动查的，不靠 AI 判断，比如有没有用对语言、有没有说出内部信息。
        <b>比赛胜率</b>是老师把它排在别人前面的比例。“先想再答”表示这个 AI 回答前会先思考一会儿，更慢但可能更好。
      </p>

      <h2>最近考过的题</h2>
      <table>
        <thead><tr><th>时间</th><th>游客问的</th><th className="num">Lio 得分</th><th className="num">这题最高分</th><th></th></tr></thead>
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
          {!recent.length && <tr><td colSpan={5} className="muted">还没考过。点上面的“马上考一轮”。</td></tr>}
        </tbody>
      </table>
      <p className="small muted">点题目可以看每个 AI 的回答（像手机上那样显示）和老师的评语。</p>

      <h2>要练的本事</h2>
      <p className="small muted">现在只在练“回答问题”，其他几项以后一项一项加。</p>
      <div className="tags">
        {SUBJECTS.map((s) => <span key={s.id} className={`tag ${s.status === 'running' ? 'good' : ''}`}>{s.name}{s.status === 'running' ? ' · 正在练' : ' · 还没开始'}</span>)}
      </div>

      <h2>最近发生的事</h2>
      <div className="card">
        {events.map((e, i) => (
          <div className="event" key={i}><span className="muted">{when(e.at)}</span>　<span className={`tag ${e.kind === 'error' ? 'bad' : ''}`}>{EVENT_NAMES[e.kind] ?? e.kind}</span>　{e.message}</div>
        ))}
      </div>
    </>
  );
}

// What each kind of event is, in plain words.
const EVENT_NAMES: Record<string, string> = {
  error: '出错', evolve: '改说明书', generate: 'AI 出题', harness: '改进建议', manual: '你的操作', question: '出题',
  recommend: '推荐', retire: '停用', rule: '你的意见', settings: '设置', decision: '意图测试',
};
