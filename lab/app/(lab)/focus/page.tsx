import Link from 'next/link';
import { notFound } from 'next/navigation';
import { getSettings } from '@/lib/db';
import { candidates, readFocus, readPick, readSeries, readShare, selectionKey, seriesOf } from '@/lib/focus';
import { armKey, compare, DROP_PAIRS, entries, LIVE, noise, PROMOTE_PAIRS, REWRITE_EVERY } from '@/lib/focus-series';
import { complete, FOCUS_ARMS, HIGH_FROM, LOW_BELOW, PICK_DAYS, SIZE, scenarioResults, summarize, wording, wordingResults, type FocusPick, type Sample } from '@/lib/focus-design';
import { roundMode } from '@/lib/models';
import { dailyWindow, focusBudget } from '@/lib/daily-rounds';
import { changeFocus, changeFocusPick, changeFocusShare } from '../../actions';
import { DigestCard } from '../../digest-view';
import { fmt, ScoreTag } from '../../ui';

const errors: Record<string, string> = {
  busy: '有一轮尚未结束，未修改状态。请等本轮完成后再试。',
  changed: '选题或运行状态已变化，请核对后再操作。',
  pick_total: '低分、常用、高分三类题数加起来要等于 50。',
  pick_days: '题源范围无效，请重新选择。',
  share: '调度方式无效。',
  settings: '请先关闭模型出题，并保留至少 3 个实验名额。',
};

const delta = (value: number | null) => value === null ? '—' : (value > 0 ? '+' : '') + fmt(value, 1);

function Control({ intent, expected, label }: { intent: string; expected: string; label: string }) {
  return <form action={changeFocus}>
    <input type="hidden" name="intent" value={intent} />
    <input type="hidden" name="expected" value={expected} />
    <button type="submit" className={intent === 'start' ? 'primary' : undefined}>{label}</button>
  </form>;
}

const dayLabel = (days: number | null) => days === null ? '自动（近 2 天，不够再 7 天、30 天）' : days >= 3650 ? '全部历史' : `近 ${days} 天`;

function Pick({ intent, id, label }: { intent: string; id: string; label: string }) {
  return <form action={changeFocusPick} style={{ display: 'inline' }}>
    <input type="hidden" name="intent" value={intent} /><input type="hidden" name="id" value={id} />
    <button type="submit" className="small">{label}</button>
  </form>;
}

/** How the next series picks its questions, a preview of the 50, and the start button: no code change to swap questions. */
function PickPanel({ pick, fresh, start }: { pick: FocusPick; fresh: Sample[]; start: number | null }) {
  const picked = new Set(fresh.map(item => item.id));
  const missing = pick.include.filter(id => !picked.has(id));
  return <section className="card" id="pick">
    <b>{start ? `开始第 ${start} 系列 · 选题` : '选题'}</b>
    <p className="small">按设置从已完成双评的原题里选 50 题，每题按现役最近一次回答计分：低分是 {LOW_BELOW} 分以下、最低的优先；常用是 {LOW_BELOW}–{HIGH_FROM} 分的常见场景题，多轮优先、场景分散；高分是 {HIGH_FROM} 分以上，用来防退步。改设置、换题、加题都即时生效，只影响下一个系列。</p>
    <form action={changeFocusPick} className="actions" style={{ alignItems: 'end', flexWrap: 'wrap' }}>
      <input type="hidden" name="intent" value="counts" />
      <label className="small">题源范围<br /><select name="days" defaultValue={pick.days === null ? 'auto' : String(pick.days)}>
        <option value="auto">{dayLabel(null)}</option>
        {PICK_DAYS.map(days => <option key={days} value={days}>{dayLabel(days)}</option>)}
      </select></label>
      <label className="small">低分<br /><input name="low" type="number" min={0} max={SIZE} defaultValue={pick.low} style={{ width: 70 }} /></label>
      <label className="small">常用<br /><input name="common" type="number" min={0} max={SIZE} defaultValue={pick.common} style={{ width: 70 }} /></label>
      <label className="small">高分<br /><input name="high" type="number" min={0} max={SIZE} defaultValue={pick.high} style={{ width: 70 }} /></label>
      <button type="submit">保存选题设置</button>
    </form>
    <form action={changeFocusPick} className="actions" style={{ alignItems: 'end' }}>
      <input type="hidden" name="intent" value="pin" />
      <label className="small" style={{ flex: 1 }}>指定加入的题（题号或题目链接，空格或换行分隔，最多 {SIZE} 道）<br />
        <textarea name="ids" rows={2} style={{ width: '100%' }} placeholder="例如 q-1a2b3c 或 https://…/questions/q-1a2b3c" /></label>
      <button type="submit">加入</button>
    </form>
    {pick.include.length > 0 && <div className="small">已指定 {pick.include.length} 题：{pick.include.map(id => <span key={id}>
      <Link href={`/questions/${encodeURIComponent(id)}`}>{id}</Link>{picked.has(id) ? '' : '（没有可用的双评原题回答，未选入）'} <Pick intent="unpin" id={id} label="移除" /> </span>)}</div>}
    {pick.exclude.length > 0 && <details><summary className="small">已换掉 {pick.exclude.length} 题，不再选入</summary>
      <div className="small">{pick.exclude.map(id => <span key={id}><Link href={`/questions/${encodeURIComponent(id)}`}>{id}</Link> <Pick intent="restore" id={id} label="恢复" /> </span>)}</div>
      <Pick intent="restore_all" id="" label="全部恢复" />
    </details>}
    <div className="actions">
      {start && (fresh.length === SIZE ? <Control intent="start" expected={selectionKey(fresh)} label={`用下面 50 题开始第 ${start} 系列`} />
        : <span className="tag warn">{dayLabel(pick.days)}只凑到 {fresh.length} 道，放宽题源范围或调整数量后再开始</span>)}
      <Pick intent="reset" id="" label="恢复默认选题" />
    </div>
    {missing.length > 0 && <p className="small muted">指定的题未选入时，多半是还没有双评完成的原题回答，可在题目页「现在再答一次」。</p>}
    {fresh.length > 0 && <details open><summary className="small">预览这 {fresh.length} 题（低分 {fresh.filter(item => item.band === '低分').length} · 常用 {fresh.filter(item => item.band === '常用').length} · 高分 {fresh.filter(item => item.band === '高分').length}）</summary>
      <table className="focus-list"><tbody>{fresh.map((item, position) => <tr key={item.id}>
        <td><div className="small muted">{position + 1} · {item.band} · {item.topic} · {item.turns.length} 轮{pick.include.includes(item.id) ? ' · 指定' : ''}</div>
          <Link href={`/questions/${encodeURIComponent(item.id)}`}>{item.turns.join(' → ')}</Link></td>
        <td><Link href={`/rounds/${item.round_id}?reveal=1`}><ScoreTag value={item.score} /></Link></td>
        <td><Pick intent="swap" id={item.id} label="换掉" /></td>
      </tr>)}</tbody></table>
    </details>}
  </section>;
}

export default async function FocusPage({ searchParams }: { searchParams: Promise<{ generation?: string; series?: string; error?: string }> }) {
  const { generation, series: seriesParam, error } = await searchParams;
  const [current, settings, window] = await Promise.all([readFocus(), getSettings(), dailyWindow()]);
  if ((generation && !/^[1-9]\d{0,6}$/.test(generation)) || (seriesParam && !/^[1-9]\d{0,4}$/.test(seriesParam))) notFound();
  const plan = generation || seriesParam ? await readFocus(generation ? Number(generation) : undefined, seriesParam ? Number(seriesParam) : undefined) : current;
  if ((generation || seriesParam) && !plan) notFound();
  const seriesNo = plan ? seriesOf(plan) : 1;
  const at = (value: number) => `/focus?series=${seriesNo}&generation=${value}`;
  // A stopped series can be followed by a new one, picked by the stored pick (PickPanel) from double-judged answers.
  const restart = !!current && current.state === 'stopped' && current.id === plan?.id;
  const [pick, share] = await Promise.all([readPick(), readShare()]);
  const fresh = !plan || restart ? await candidates(pick) : [];
  const samples = plan?.samples ?? fresh;
  const arms = plan?.arms ?? FOCUS_ARMS;
  const series = plan ? await readSeries(seriesNo) : [];
  const latest = series.at(-1)?.generation ?? 0;
  const history = series.filter(item => item.generation <= plan!.generation);
  const rows = history.find(item => item.generation === plan?.generation)?.rows ?? [];
  const summary = summarize(samples, rows, arms);
  const topics = scenarioResults(samples, rows, arms);
  const index = plan?.generation ?? 1;
  const historical = current && current.id !== plan?.id;
  const pooled = entries(history);
  const champion = plan?.champion ?? null;
  const shake = noise(pooled);
  const seen = new Map<string, { title: string; text: string; first: number; last: number }>();
  for (const item of history) for (const arm of item.arms) {
    const key = armKey(arm);
    seen.set(key, { title: arm.title, text: arm.text, first: seen.get(key)?.first ?? item.generation, last: item.generation });
  }
  const standings = [...seen.entries()].map(([key, arm]) => ({
    key, ...arm, live: compare(pooled, key, LIVE), versus: champion && key !== champion ? compare(pooled, key, champion) : null,
    role: key === champion ? '冠军' : plan?.arms.some(item => armKey(item) === key) ? '挑战中' : '已退场',
  })).sort((left, right) => ['冠军', '挑战中', '已退场'].indexOf(left.role) - ['冠军', '挑战中', '已退场'].indexOf(right.role) || right.last - left.last);
  const reigns = history.filter((item, position) => position === 0 || item.plan.champion !== history[position - 1].plan.champion)
    .map(item => ({ generation: item.generation, title: item.arms.find(arm => armKey(arm) === item.plan.champion)?.title ?? '现役（无注入）' }));
  const quota = focusBudget(window, settings.dailyRounds);
  const multi = samples.filter(item => item.turns.length > 1).length;
  const counts = ['低分','常用','高分'].map(band => band + ' ' + samples.filter(item => item.band === band).length).join(' · ');
  const state = settings.paused ? 'Lab 已暂停' : !plan ? '选题预览' : historical ? '历史记录'
    : plan.state === 'paused' ? '专测已暂停' : plan.state === 'stopped' ? '专测已结束' : plan.pending ? '等待本轮回执' : '专测中';
  return <>
    <header className="review-heading">
      <div>
        <div className="small muted">{roundMode() === 'real' ? '真实模型' : '模拟模型'} · DeepSeek Flash · 5 家白名单顺位池盲评</div>
        <h1>50 题复测 <span className="tag accent">{state}</span></h1>
      </div>
      <div className="actions">
        {index > 1 && <Link className="button" href={at(index - 1)}>上一代</Link>}
        {plan && plan.generation < latest && <Link className="button" href={at(index + 1)}>下一代</Link>}
        {seriesNo > 1 && <Link className="button" href={`/focus?series=${seriesNo - 1}`}>上一系列</Link>}
        {historical && <Link href="/focus">回到当前</Link>}
        {!historical && plan?.state === 'active' && <Control intent="pause" expected={plan.id} label="暂停专测" />}
        {!historical && plan?.state === 'paused' && !plan.pending && <Control intent="resume" expected={plan.id} label="继续专测" />}
        {plan && <a className="button" href={`/api/export/focus?series=${seriesNo}&generation=${index}`} download={`lab-focus-s${seriesNo}-${index}.json`}>Agent 证据包</a>}
        <Link className="button" href={historical ? at(index) : '/focus'}>刷新结果</Link>
      </div>
    </header>
    {error && errors[error] && <p role="alert" className="notice bad">{errors[error]}</p>}
    <section className="score-strip">
      <div><span>第 {seriesNo} 系列 · 第 {index} 代 · {samples.some(sample => sample.rewritten) ? '改述 ' + samples.filter(sample => sample.rewritten).length + ' 题' : '原题'}</span><strong>{rows.length} / {SIZE}</strong><small>{counts}</small></div>
      <div><span>完整同题对照</span><strong>{summary.pairs} 组</strong><small>中断 {summary.interrupted} · 失败 {summary.failed} · 缺评等 {summary.incomplete} 组</small></div>
      <div><span>多轮对话题</span><strong>{multi} 道</strong><small>保留原有对话顺序</small></div>
      <div><span>今日全站剩余</span><strong>{quota.remaining} 轮</strong><small>{quota.message}</small></div>
    </section>
    <section className="card">
      {!plan ? <>
        <b>从昨天至今天已完成双评的原题中选取</b>
        <p>最低分 35 题（低于 65 分），另选 10 道常用场景题（按话题覆盖，不代表真实流量）和 5 道高分题（至少 85 分）。确认后锁定原题，不自动换题。</p>
        <p>持续按日额度运行，直到暂停或结束，{share >= 1 ? '专测进行时只跑这 50 题，题库暂停。' : '最多占每天一半轮次，其余照常答题库和跑其他实验。'}每代约 {samples.reduce((sum, item) => sum + item.turns.length, 0) * 4} 次 DeepSeek 调用，初筛裁判池单独盲评 50 次（方案接近晋级时下一代改为两家跨家族双评复核），换代时由作者顺位池提案、独立复核池审核，被否决时各多 1 次重写与复审，会产生模型费用。</p>
        {samples.length === SIZE ? <Control intent="start" expected={selectionKey(samples)} label="启动长期专测 · 只跑这 50 题" />
          : <span className="tag warn">分层样本不足，不补造题目，暂不能启动</span>}
      </> : <>
        <b>{summary.best ? '本代优胜：' + summary.best : rows.length < SIZE ? '本代进行中，暂不选优' : '本代没有通过全部条件的变体'}</b>
        <p className="small muted">每代顺序固定。常用场景是经验分类，不代表产品流量。同一段方案跨代保留，同题对照逐代累计。{plan.champion !== undefined ? `每 ${REWRITE_EVERY} 代换一种问法、方案不变，改述只看稳健性，不计入晋级。` : '这一代按 12-15 之前的旧规则：奇数代原文、偶数代改述，每代换掉两个方案。'}挑战方案累计 {PROMOTE_PAIRS} 组原题对照后，若比冠军（起初是现役）提分区间下界大于 0、准确性不降、高分题不退步、无底线失败，就晋级为冠军；累计 {DROP_PAIRS} 组仍未晋级或明显更差的退场，空位由提案模型补新方案。不会自动发布到产品。</p>
        <p className="small">{plan.jury === 'single' ? '本代由初筛裁判池（Gemini 4 Carbon → GPT-6.2 Sol → HY4 Flash → Qwen 3.8 Flash）单评初筛，评委费用约减半；方案累计达到晋级条件后，下一代改为双评复核，复核不比冠军差才晋级。'
          : plan.confirming ? '本代是双评复核：由主裁判池前 2 家跨家族模型评分，确认上一代达到晋级条件的方案。' : ''}{plan.note}</p>
        {!historical && plan.pending && <details>
          <summary>回执异常处理</summary>
          <p>进行中请等待。若已核对中断记录和费用，确认后将保留部分回答并把未完成的轮次记为失败，不重复计费。换代时保留已有提案，仅重新申请缺少回执的步骤，可能产生费用。</p>
          <Control intent="resolve" expected={plan.attempt!} label="已核实异常，确认处理" />
        </details>}
        {!historical && plan.pending === 'learning' && <p>正在准备新一代。若提案回执未知，暂停付费重试。</p>}
        {!historical && plan.pending && plan.pending !== 'learning' && <p>第 {rows.length + 1} 题已提交。回执未知时停止重试，避免重复计费。</p>}
        {!historical && plan.state !== 'stopped' && <form action={changeFocusShare} className="actions">
          <span className="small">调度：<b>{share >= 1 ? '只跑复测，题库暂停' : '复测与题库各占一半'}</b></span>
          <input type="hidden" name="share" value={share >= 1 ? '0.5' : '1'} />
          <button type="submit">{share >= 1 ? '改为与题库各占一半' : '改为只跑复测'}</button>
        </form>}
        {!historical && plan.state !== 'stopped' && <details><summary>结束本系列</summary>
          <p>保留全部结果。结束后本系列不再继续，可以按最新回答另开新系列。</p>
          <Control intent="stop" expected={plan.id} label="确认结束" /></details>}
      </>}
    </section>
    {plan && (() => {
      // The newest report up to the generation on screen; while a generation runs, that is the previous one's.
      const report = [...history].reverse().find(step => step.plan.digest);
      return report ? <DigestCard digest={report.plan.digest!} generation={report.generation} series={seriesNo} all />
        : <p className="small muted">每代跑完、下一代排好后，作者顺位池模型会写一份大白话汇报，显示在这里（<Link href={`/focus/reports?series=${seriesNo}`}>全部汇报</Link>）。</p>;
    })()}
    {(!plan || restart) && <PickPanel pick={pick} fresh={fresh} start={restart ? seriesNo + 1 : null} />}
    {plan && !restart && !historical && <p className="small muted">要换题：先结束本系列，再在这里调整选题并开新系列，不需要改代码。也可以在题目页点「加入下个 50 题系列」。</p>}
    {plan && <>
      <h2>累计对比 <span className="small muted">第 {seriesNo} 系列至第 {plan.generation} 代 · 只计原题</span></h2>
      <p className="small muted">冠军：{reigns.at(-1)?.title ?? '现役（无注入）'}{reigns.length > 1 && ' · 历任：' + reigns.map(item => `第 ${item.generation} 代 ${item.title}`).join(' → ')}
        {shake && ` · 噪声：现役同一题重答一次的标准差约 ${fmt(shake.single, 1)} 分（${shake.questions} 题），所以一代 50 题的配对均差单凭运气就会有 ±${fmt(shake.paired50 * 2, 1)} 分左右的波动。`}</p>
      <table>
        <thead><tr><th>方案</th><th>状态</th><th>代数</th><th>较现役（组 · 题）</th><th>较冠军</th><th>准确性差</th><th>高分题</th><th>底线失败（现役未犯）</th></tr></thead>
        <tbody>{standings.map(row => <tr key={row.key}>
          <td><details><summary>{row.title}</summary><p className="small">{row.text}</p></details></td>
          <td><span className={`tag ${row.role === '冠军' ? 'accent' : row.role === '已退场' ? '' : 'warn'}`}>{row.role}</span></td>
          <td>{row.first === row.last ? `第 ${row.first} 代` : `第 ${row.first}–${row.last} 代`}</td>
          <td><b>{delta(row.live.gain)}</b>{row.live.low !== null && <div className="small muted">[{delta(row.live.low)}, {delta(row.live.high)}]</div>}<div className="small muted">{row.live.pairs} 组 · {row.live.questions} 题</div></td>
          <td>{row.versus ? <><b>{delta(row.versus.gain)}</b>{row.versus.low !== null && <div className="small muted">[{delta(row.versus.low)}, {delta(row.versus.high)}]</div>}<div className="small muted">{row.versus.pairs} 组</div></> : '—'}</td>
          <td>{fmt(row.live.accuracy, 2)}</td><td>{delta(row.live.strong)}</td><td>{row.live.red}{row.live.redSeen > row.live.red && <div className="small muted">另 {row.live.redSeen - row.live.red} 次现役同轮也未过或未配对</div>}</td>
        </tr>)}</tbody>
      </table>
    </>}
    <h2>本代对比 <span className="small muted">与同轮现役的分差 · 单代仅作参考</span></h2>
    <table>
      <thead><tr><th>注入方案</th><th>整体</th><th>低分</th><th>常用</th><th>高分</th><th>准确性差 / 4</th><th>底线失败</th><th>胜题</th></tr></thead>
      <tbody>{summary.results.map((result, slot) => <tr key={result.title}>
        <td><details><summary>{result.title}</summary><p className="small">{arms[slot].reason}</p><p>触发：{arms[slot].keywords?.join('、') || '每轮'}</p><p className="small">{arms[slot].text}</p></details></td>
        <td><b>{delta(result.gain)}</b>{result.interval && <div className="small muted">[{delta(result.interval.low)}, {delta(result.interval.high)}]</div>}</td>
        <td>{delta(result.low)}</td><td>{delta(result.routine)}</td><td>{delta(result.high)}<div className="small muted">退步 {result.highDrops} 题</div></td>
        <td>{fmt(result.accuracy, 2)}<div className="small muted">降 ≥1 分 {result.accuracyDrops} 题</div></td><td>{result.red}</td><td>{result.wins} / {summary.distinct}</td>
      </tr>)}</tbody>
    </table>
    <p className="small muted">单代「优胜」沿用旧的严格条件，只作参考；晋级以上方累计对比为准。区间为按题重采样的探索性 95% 区间，仅反映这批题。</p>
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
    <p className="small muted">选题分是锁定时的原答分，不参与提分计算。点分数看那一轮的原答、评委的理由、各回答的生成时间；点题目看历次回答。</p>
    <div className="small">每轮四个回答同题同时生成：<b>同轮现役</b> = 现役提示词，不加注入；{arms.map((arm, index) => <details key={index} style={{ display: 'inline-block', marginRight: 12 }}>
      <summary><b>{'ABC'[index]}</b> = {arm.title}</summary><p className="muted">注入内容：{arm.text}</p></details>)}</div>
    <table className="focus-list">
      <thead><tr><th>原题 / 本代问法</th><th>选题分</th><th>同轮现役</th><th>A</th><th>B</th><th>C</th><th>回执</th></tr></thead>
      <tbody>{samples.map((item, position) => {
        const row = rows[position];
        return <tr key={item.id}>
          <td><div className="small muted">{position + 1} · {item.band} · {item.topic} · {item.turns.length} 轮 · {item.rewritten ? '改述' : '原题'}</div>
            <Link href={plan ? `/focus/${encodeURIComponent(item.id)}?series=${seriesNo}` : `/questions/${item.id}`}>{wording(item).join(' → ')}</Link></td>
          <td><Link href={`/rounds/${item.round_id}?reveal=1`}><ScoreTag value={item.score} /></Link></td>
          {row ? <>{row.marks.map((mark, slot) => <td key={slot}>
            <Link href={`/rounds/${row.round}?reveal=1`}>{mark.failed ? <span className="tag bad">失败</span> : <ScoreTag value={mark.score} />}</Link>
          </td>)}<td><Link href={`/rounds/${row.round}?reveal=1`}>{row.interrupted ? '中断' : complete(row) ? '看评分' : '缺证据'}</Link></td></>
            : <td colSpan={5} className="muted small">{plan?.pending === item.id ? '待回执' : '待复测'}</td>}
        </tr>;
      })}</tbody>
    </table>
  </>;
}
