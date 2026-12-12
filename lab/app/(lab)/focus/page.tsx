import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getSettings } from '@/lib/db';
import { candidates, observations, readFocus, selectionKey } from '@/lib/focus';
import { complete, FOCUS_ARMS, SIZE, scenarioResults, summarize, wording, wordingResults } from '@/lib/focus-design';
import { roundMode } from '@/lib/models';
import { dailyWindow, focusBudget } from '@/lib/daily-rounds';
import { changeFocus } from '../../actions';
import { fmt, ScoreTag } from '../../ui';

const errors: Record<string, string> = {
  busy: '有一轮尚未结束，未修改状态。请等本轮完成后再试。',
  changed: '选题或运行状态已变化，请核对后再操作。',
  settings: '请先关闭模型出题，并保留至少 3 个实验名额。',
  exclusive: '当前仅运行 50 题复测。若要运行其他任务，请先结束专测。',
};

const delta = (value: number | null) => value === null ? '—' : (value > 0 ? '+' : '') + fmt(value, 1);

function Control({ intent, expected, label }: { intent: string; expected: string; label: string }) {
  return <form action={changeFocus}>
    <input type="hidden" name="intent" value={intent} />
    <input type="hidden" name="expected" value={expected} />
    <button type="submit" className={intent === 'start' ? 'primary' : undefined}>{label}</button>
  </form>;
}

export default async function FocusPage({ searchParams }: { searchParams: Promise<{ generation?: string; error?: string }> }) {
  const { generation, error } = await searchParams;
  const [current, settings, window] = await Promise.all([readFocus(), getSettings(), dailyWindow()]);
  if (generation && !/^[1-9]\d{0,6}$/.test(generation)) notFound();
  const plan = generation ? await readFocus(Number(generation)) : current;
  if (generation && !plan) notFound();
  const samples = plan?.samples ?? await candidates();
  const arms = plan?.arms ?? FOCUS_ARMS;
  const rows = plan ? await observations(plan) : [];
  const summary = summarize(samples, rows, arms);
  const topics = scenarioResults(samples, rows, arms);
  const index = plan?.generation ?? 1;
  const historical = current && current.id !== plan?.id;
  const quota = focusBudget(window, settings.dailyRounds);
  const multi = samples.filter(item => item.turns.length > 1).length;
  const counts = ['低分','常用','高分'].map(band => band + ' ' + samples.filter(item => item.band === band).length).join(' · ');
  const state = settings.paused ? 'Lab 已暂停' : !plan ? '选题预览' : historical ? '历史记录'
    : plan.state === 'paused' ? '专测已暂停' : plan.state === 'stopped' ? '专测已结束' : plan.pending ? '等待本轮回执' : '专测中';
  return <>
    <header className="review-heading">
      <div>
        <div className="small muted">{roundMode() === 'real' ? '真实模型' : '模拟模型'} · DeepSeek Flash · Opus 5.5 + Astra 6.3 盲评</div>
        <h1>50 题复测 <span className="tag accent">{state}</span></h1>
      </div>
      <div className="actions">
        {index > 1 && <Link className="button" href={`/focus?generation=${index - 1}`}>上一代</Link>}
        {historical && <><Link className="button" href={`/focus?generation=${index + 1}`}>下一代</Link><Link href="/focus">回到当前</Link></>}
        {!historical && plan?.state === 'active' && <Control intent="pause" expected={plan.id} label="暂停专测" />}
        {!historical && plan?.state === 'paused' && !plan.pending && <Control intent="resume" expected={plan.id} label="继续专测" />}
        {plan && <a className="button" href={`/api/export/focus?generation=${index}`} download={`lab-focus-${index}.json`}>Agent 证据包</a>}
        <Link className="button" href={historical ? `/focus?generation=${index}` : '/focus'}>刷新结果</Link>
      </div>
    </header>
    {error && errors[error] && <p role="alert" className="notice bad">{errors[error]}</p>}
    <section className="score-strip">
      <div><span>第 {index} 代 · {index % 2 ? '原题' : '改述 ' + samples.filter(sample => sample.rewritten).length + ' 题'}</span><strong>{rows.length} / {SIZE}</strong><small>{counts}</small></div>
      <div><span>完整同题对照</span><strong>{summary.pairs} 组</strong><small>中断 {summary.interrupted} · 失败 {summary.failed} · 缺评等 {summary.incomplete} 组</small></div>
      <div><span>多轮对话题</span><strong>{multi} 道</strong><small>保留原有对话顺序</small></div>
      <div><span>今日全站剩余</span><strong>{quota.remaining} 轮</strong><small>{quota.message}</small></div>
    </section>
    <section className="card">
      {!plan ? <>
        <b>从昨天至今天已完成双评的原题中选取</b>
        <p>最低分 35 题（低于 65 分），另选 10 道常用场景题（按话题覆盖，不代表真实流量）和 5 道高分题（至少 85 分）。确认后锁定原题，不自动换题。</p>
        <p>持续按日额度运行，直到暂停或结束。每代约 {samples.reduce((sum, item) => sum + item.turns.length, 0) * 4} 次 DeepSeek 调用，Claude 和 GPT 各盲评 50 次，另各 1 次提案与审核，会产生模型费用。其余自动实验和出题暂停。</p>
        {samples.length === SIZE ? <Control intent="start" expected={selectionKey(samples)} label="启动长期专测 · 只跑这 50 题" />
          : <span className="tag warn">分层样本不足，不补造题目，暂不能启动</span>}
      </> : <>
        <b>{summary.best ? '本代优胜：' + summary.best : rows.length < SIZE ? '本代进行中，暂不选优' : '本代没有通过全部条件的变体'}</b>
        <p className="small muted">每代顺序固定。常用场景是经验分类，不代表产品流量。奇数代用原文，偶数代只改变提问表达，不写入题库。先在同一道题、同一轮里减去现役分，再按题平均。下一代针对低分和常用题失分最大的两项替换注入指引，高分题只检验退步。不会自动发布到产品。</p>
        <p className="small">{plan.note}</p>
        {!historical && plan.pending && <details>
          <summary>回执异常处理</summary>
          <p>进行中请等待。若已核对中断记录和费用，确认后将保留部分回答并把未完成的轮次记为失败，不重复计费。换代时保留已有提案，仅重新申请缺少回执的步骤，可能产生费用。</p>
          <Control intent="resolve" expected={plan.attempt!} label="已核实异常，确认处理" />
        </details>}
        {!historical && plan.pending === 'learning' && <p>正在准备新一代。若提案回执未知，暂停付费重试。</p>}
        {!historical && plan.pending && plan.pending !== 'learning' && <p>第 {rows.length + 1} 题已提交。回执未知时停止重试，避免重复计费。</p>}
        {!historical && plan.state !== 'stopped' && <details><summary>结束专测并恢复普通调度</summary>
          <p>保留全部结果。暂停不会恢复普通调度，结束后本系列不再继续。</p>
          <Control intent="stop" expected={plan.id} label="确认结束" /></details>}
      </>}
    </section>
    <h2>变体对比 <span className="small muted">与同轮现役的分差</span></h2>
    <table>
      <thead><tr><th>注入方案</th><th>整体</th><th>低分</th><th>常用</th><th>高分</th><th>准确性差 / 4</th><th>底线失败</th><th>胜题</th></tr></thead>
      <tbody>{summary.results.map((result, slot) => <tr key={result.title}>
        <td><details><summary>{result.title}</summary><p className="small">{arms[slot].reason}</p><p>触发：{arms[slot].keywords?.join('、') || '每轮'}</p><p className="small">{arms[slot].text}</p></details></td>
        <td><b>{delta(result.gain)}</b>{result.interval && <div className="small muted">[{delta(result.interval.low)}, {delta(result.interval.high)}]</div>}</td>
        <td>{delta(result.low)}</td><td>{delta(result.routine)}</td><td>{delta(result.high)}<div className="small muted">退步 {result.highDrops} 题</div></td>
        <td>{fmt(result.accuracy, 2)}<div className="small muted">降 ≥1 分 {result.accuracyDrops} 题</div></td><td>{result.red}</td><td>{result.wins} / {summary.distinct}</td>
      </tr>)}</tbody>
    </table>
    <p className="small muted">优胜要求：50 组完整双评、提分区间下界大于 0、准确性均值不降且无单题下降 1 分或以上、高分题逐题不退步、变体无底线失败。区间为按题重采样的探索性 95% 区间，仅反映这批题。</p>
    <h2>按问法与场景看分差</h2>
    <table>
      <thead><tr><th>实际问法</th><th>有效组</th><th>现役均分</th><th>A</th><th>B</th><th>C</th></tr></thead>
      <tbody>{wordingResults(samples, rows, arms).map(item => <tr key={item.label}>
        <td>{item.label}</td><td>{item.count}</td><td>{fmt(item.baseline, 1)}</td>
        {item.gains.map((gain, slot) => <td key={slot}>{delta(gain)}</td>)}
      </tr>)}</tbody>
    </table>
    <table>
      <thead><tr><th>场景</th><th>有效组</th><th>A</th><th>B</th><th>C</th><th>暂时领先 · 仅作线索</th></tr></thead>
      <tbody>{topics.map(topic => <tr key={topic.topic}><td>{topic.topic}</td><td>{topic.count}</td>
        {topic.variants.map(variant => <td key={variant.title}>{delta(variant.gain)}</td>)}<td>{topic.lead}</td></tr>)}</tbody>
    </table>
    <h2>逐题回放</h2>
    <p className="small muted">选题分是锁定时的原答分，不参与提分计算。点分数看原答、两位评委的理由和改写；点题目看历次回答。</p>
    <table className="focus-list">
      <thead><tr><th>原题 / 本代问法</th><th>选题分</th><th>同轮现役</th><th>A</th><th>B</th><th>C</th><th>回执</th></tr></thead>
      <tbody>{samples.map((item, position) => {
        const row = rows[position];
        return <tr key={item.id}>
          <td><div className="small muted">{position + 1} · {item.band} · {item.topic} · {item.turns.length} 轮 · {item.rewritten ? '改述' : '原题'}</div>
            <Link href={plan ? `/focus/${encodeURIComponent(item.id)}` : `/questions/${item.id}`}>{wording(item).join(' → ')}</Link></td>
          <td><Link href={`/rounds/${item.round_id}?reveal=1`}><ScoreTag value={item.score} /></Link></td>
          {row ? <>{row.marks.map((mark, slot) => <td key={slot}>
            <Link href={`/rounds/${row.round}?reveal=1`}>{mark.failed ? <span className="tag bad">失败</span> : <ScoreTag value={mark.score} />}</Link>
          </td>)}<td><Link href={`/rounds/${row.round}?reveal=1`}>{row.interrupted ? '中断' : complete(row) ? '看双评' : '缺证据'}</Link></td></>
            : <td colSpan={5} className="muted small">{plan?.pending === item.id ? '待回执' : '待复测'}</td>}
        </tr>;
      })}</tbody>
    </table>
  </>;
}
