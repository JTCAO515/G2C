import Link from 'next/link';
import { callLimit, LIVE_ID } from '@/lib/config';
import { getSettings, q } from '@/lib/db';
import { HARNESS_AREAS } from '@/lib/prompts';
import { RuntimePanel } from '../runtime-panel';
import { runtimeStatus } from '@/lib/runtime-status';
import { fakeMode } from '@/lib/models';
import { leaderboard, roundsToday } from '@/lib/engine';
import { costCny } from '@/lib/pricing';
import { ANSWER_MODELS, JUDGE_MODELS } from '@/lib/model-policy';
import { harnessNow, runNow, setPaused } from '../actions';
import { fmt, ScoreTag, when } from '../ui';

export default async function Overview() {
  // All independent, so they run at once: one database round trip of wall time.
  const [settings, status, board, today, usage, recent, events, directions] = await Promise.all([
    getSettings(),
    runtimeStatus(),
    leaderboard(),
    roundsToday(),
    q<{ model: string; calls: number; failures: number; input_tokens: string; output_tokens: string }>(
      `select model, calls, failures, input_tokens, output_tokens from usage where day = (now() at time zone 'Asia/Shanghai')::date`),
    q<{ id: string; created_at: string; question_id: string; turns: string[]; base: number | null; answers: number; better: number; has_reference: boolean; status: string }>(
      `select r.id, r.created_at, r.question_id, qn.turns, r.status, qn.reference_answer is not null as has_reference,
         (select composite from answers a where a.round_id = r.id and a.contestant_id = '${LIVE_ID}') as base,
         (select count(*)::int from answers a where a.round_id = r.id) as answers,
         (select count(*)::int from judgments j where j.round_id = r.id and j.better_answer is not null) as better
       from rounds r join questions qn on qn.id = r.question_id order by r.created_at desc limit 15`),
    q<{ at: string; kind: string; message: string; ref: string | null }>(`select * from events order by id desc limit 12`),
    q<{ id: string; report_id: string; area: string; title: string; problem: string | null; test_status: string }>(
      `select i.id, i.report_id, i.area, i.title, i.problem, i.test_status
       from harness_items i join harness_reports r on r.id = i.report_id
       where r.status = 'ready' and r.trigger <> 'manual_prompt' and i.decision in ('pending', 'later')
       order by r.created_at desc, i.idx limit 5`),
  ]);
  const prod = board.filter((c) => c.grp === 'prod' && c.enabled);
  const models = [...ANSWER_MODELS, ...JUDGE_MODELS];
  const spent = usage.reduce((sum, u) => sum + (costCny(u.model, Number(u.input_tokens), Number(u.output_tokens)) ?? 0), 0);

  return (
    <>
      {settings.paused && (
        <section className={`card notice ${settings.pauseReason ? 'bad' : ''}`} role="status" style={{ marginBottom: 12 }}>
          <b>{settings.pauseReason ? 'Lab 因余额不足自动暂停' : 'Lab 已暂停'}</b>
          {settings.pauseReason && (
            <div className="small">
              {when(settings.pauseReason.at)} · {settings.pauseReason.model}：{settings.pauseReason.error}
              <div>先到对应供应商控制台充值，再点“恢复自动运行”。</div>
            </div>
          )}
          <form action={setPaused} style={{ marginTop: 8 }}>
            <input type="hidden" name="paused" value="0" />
            <button className="primary" type="submit">恢复自动运行</button>
          </form>
        </section>
      )}

      <section className="workbench-hero" aria-labelledby="workbench-title">
        <div>
          <h1 id="workbench-title">Lio Lab</h1>
          <p>DeepSeek Flash 答题库里的题，Claude Opus 5.5 和千问 4 Max 打分并各写一份优化答案；你改好后存成标准答案。Harness 实验研究每类问题该注入什么。</p>
          <div className="actions">
            <Link href="/questions" className="button workbench-primary">题库与答题</Link>
            <Link href="/harness#inject" className="button">做注入实验</Link>
            <form action={harnessNow}><button type="submit">生成改进报告</button></form>
          </div>
        </div>
        <RuntimePanel initial={status} fake={fakeMode()} />
      </section>

      <h2>今天（中国时间）</h2>
      <div className="card grid" style={{ gap: 8 }}>
        <div>已跑 <b>{today}</b> / {settings.dailyRounds} 轮 · 估算费用约 ¥{fmt(spent, 1)}（按刊例价）</div>
        <table>
          <thead><tr><th>模型</th><th className="num">调用 / 上限</th><th className="num">失败</th></tr></thead>
          <tbody>
            {models.map((model) => {
              const u = usage.find((row) => row.model === model);
              return (
                <tr key={model}>
                  <td>{model}</td>
                  <td className="num">{u?.calls ?? 0} / {callLimit(model, settings)}</td>
                  <td className="num">{u?.failures ? <span className="tag bad">{u.failures}</span> : 0}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="actions">
          <form action={runNow}><button type="submit">立即跑一轮</button></form>
          {!settings.paused && (
            <form action={setPaused}><input type="hidden" name="paused" value="1" /><button type="submit">暂停自动运行</button></form>
          )}
        </div>
      </div>

      <h2>最近答题</h2>
      <table>
        <thead><tr><th>时间</th><th>问题</th><th className="num">现役得分</th><th>优化答案</th></tr></thead>
        <tbody>
          {recent.map((r) => (
            <tr key={r.id}>
              <td className="small muted">{when(r.created_at)}</td>
              <td><Link href={`/rounds/${r.id}?reveal=1`}>{r.turns.join(' → ').slice(0, 80)}</Link>
                {r.answers > 1 && <span className="small muted"> · {r.answers} 份回答</span>}</td>
              <td className="num">{r.status === 'running' ? <span className="tag warn">进行中</span> : <ScoreTag value={r.base} />}</td>
              <td className="small">
                {r.has_reference ? <span className="tag good">已有标准答案</span>
                  : r.better ? <Link className="tag accent" href={`/rounds/${r.id}?reveal=1#better`}>{r.better} 份待你确认</Link>
                  : <span className="muted">—</span>}
              </td>
            </tr>
          ))}
          {!recent.length && <tr><td colSpan={4} className="muted">暂无答题。</td></tr>}
        </tbody>
      </table>

      <section className="workbench-directions" aria-labelledby="direction-title">
        <div className="workbench-section-heading">
          <h2 id="direction-title">待审核的 Harness 建议</h2>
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
        ) : <div className="card muted">报告生成后，这里列出提示词、注入和流程方面的建议。</div>}
      </section>

      <details className="card workbench-diagnostics">
        <summary>上线组（现役、提示词变体和 Harness 实验，最近 60 轮）</summary>
        <table>
          <thead>
            <tr><th>选手</th><th className="num">轮数</th><th className="num">综合分</th><th className="num">评审均分</th><th className="num">代码检查</th></tr>
          </thead>
          <tbody>
            {prod.map((c) => (
              <tr key={c.id}>
                <td>{c.label}</td>
                <td className="num">{c.n}</td>
                <td className="num"><ScoreTag value={c.composite} /></td>
                <td className="num">{fmt(c.jury)}</td>
                <td className="num">{c.rules === null ? '—' : `${fmt(c.rules * 100)}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>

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
  recommend: '推荐', retire: '停用', rule: '规则', settings: '设置', decision: '意图识别', seed: '初始化',
};
