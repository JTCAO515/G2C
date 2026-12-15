import Link from 'next/link';
import { notFound } from 'next/navigation';
import { caseHistory } from '@/lib/focus-evidence';
import { wording } from '@/lib/focus-design';
import { fmt, ScoreTag, Turns } from '../../../ui';

const clock = (value: string) => new Date(value).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });
function generatedAt(answer: { turn_calls: unknown; latency_ms?: number | null; saved_at?: string }) {
  const calls = (Array.isArray(answer.turn_calls) ? answer.turn_calls : []) as { started_at?: string; finished_at?: string }[];
  const timed = calls.filter(call => call.started_at && call.finished_at);
  const span = timed.length ? `生成于 ${clock(timed[0].started_at!)}–${clock(timed.at(-1)!.finished_at!)}`
    : answer.saved_at ? `保存于 ${clock(answer.saved_at)}` : '';
  return [span, answer.latency_ms ? `共 ${fmt(answer.latency_ms / 1000, 1)} 秒` : ''].filter(Boolean).join(' · ');
}

export default async function FocusCase({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ end?: string; series?: string }>;
}) {
  const { id } = await params;
  const { end, series } = await searchParams;
  if ((end && !/^[1-9]\d{0,6}$/.test(end)) || (series && !/^[1-9]\d{0,4}$/.test(series))) notFound();
  const history = await caseHistory(id, Number(end ?? 9999999), series ? Number(series) : undefined);
  if (!history.length) notFound();
  const current = history[0].sample;
  const seriesNo = history[0].series;
  return <>
    <Link href="/focus">← 50 题复测</Link>
    <h1>历代评分 · {current.topic}</h1>
    <div className="card"><Turns turns={current.turns} />
      <Link href={`/rounds/${current.round_id}?reveal=1`}>选题时的原答 · {fmt(current.score, 1)} 分</Link>
    </div>
    <p className="muted small">同一代的几个回答并排显示：同一道题、同一轮，各方案各答一次，评委盲评（单评初筛代只有 Claude，复核代 Claude 与 GPT 都评）。单题领先要求无底线违规且准确性不降，不代表整体最优。</p>
    {history.map(({ generation, sample, result, best, arms }) => <section className="card focus-history" key={generation}>
      <div className="review-heading">
        <Link href={`/focus?series=${seriesNo}&generation=${generation}`}>第 {generation} 代 · {sample.rewritten ? '改述' : '原题'}</Link>
        {result && <Link href={`/rounds/${result.round_id}?reveal=1`}>完整对话与优化答案 →</Link>}
      </div>
      {sample.rewritten && <Turns turns={wording(sample)} />}
      {result ? <>
        <h3>{best ? '本题领先：' + best.title + ' · ' + fmt(best.score, 1) + ' 分' : '本轮缺评或未通过安全与准确性要求'}</h3>
        <div className="focus-compare">{result.variants.map((variant, slot) => <article key={variant.title} className={best?.title === variant.title ? 'lead' : undefined}>
          <div>{variant.failed ? <span className="tag bad">回答失败</span> : <ScoreTag value={variant.score} />} <b>{variant.title}</b></div>
          <div className="small muted">{slot ? `较现役 ${fmt(variant.gain, 1)} · ` : ''}评委分歧 {fmt(variant.gap, 1)}{slot ? ` · 注入 ${variant.injected} 轮` : ''}{variant.red && ' · 底线未过'}</div>
          {slot > 0 ? <p className="muted small">注入内容：{arms[slot - 1].text}</p> : <p className="muted small">现役提示词，未加注入</p>}
          {variant.answer && <div className="small muted">{generatedAt(variant.answer)}</div>}
          {variant.answer?.transcript.map((turn, index) => <p className="focus-copy" key={index}><b>{turn.role === 'user' ? '游客' : 'DeepSeek'}：</b>{turn.content}</p>)}
          {variant.answer?.ratings.map(vote => <div key={vote.judge} className="judge small">
            <b>{vote.judge} · {fmt(vote.overall, 1)}</b>
            <div className="muted">准确 {vote.dims.accuracy} · 完成 {vote.dims.task} · 具体 {vote.dims.concrete} · 阅读 {vote.dims.reading} · 结构 {vote.dims.format} · 追问 {vote.dims.followup}</div>
            <details><summary>评语</summary><p>{vote.reason}</p>{vote.fact_issue && <p>{vote.fact_issue}</p>}</details>
          </div>)}
        </article>)}</div>
        {result.suggestions.map(item => <details key={item.judge_model}>
          <summary>{item.judge_model} · {item.failed ? '评审失败' : '建议与改写'}</summary>
          <p>{item.better_note}</p><p className="focus-copy">{item.better_answer}</p>
        </details>)}
      </> : <p>尚未复测</p>}
    </section>)}
    {history.at(-1)!.generation > 1 && <Link href={`/focus/${encodeURIComponent(id)}?series=${seriesNo}&end=${history.at(-1)!.generation - 1}`}>更早的记录 →</Link>}
  </>;
}
