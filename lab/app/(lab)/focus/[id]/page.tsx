import Link from 'next/link';
import { notFound } from 'next/navigation';
import { caseHistory } from '@/lib/focus-evidence';
import { wording } from '@/lib/focus-design';
import { fmt, ScoreTag, Turns } from '../../../ui';

export default async function FocusCase({ params, searchParams }: {
  params: Promise<{ id: string }>; searchParams: Promise<{ end?: string }>;
}) {
  const { id } = await params;
  const { end } = await searchParams;
  if (end && !/^[1-9]\d{0,6}$/.test(end)) notFound();
  const history = await caseHistory(id, Number(end ?? 9999999));
  if (!history.length) notFound();
  const current = history[0].sample;
  return <>
    <Link href="/focus">← 50 题复测</Link>
    <h1>历代评分 · {current.topic}</h1>
    <div className="card"><Turns turns={current.turns} />
      <Link href={`/rounds/${current.round_id}?reveal=1`}>选题时的原答 · {fmt(current.score, 1)} 分</Link>
    </div>
    <p className="muted small">每代只与同轮现役比较。下方单题领先要求无底线违规且准确性不降，不代表整体最优。展开回答可看两位评委的扣分理由和分项。</p>
    {history.map(({ generation, sample, result, best, arms }) => <section className="card focus-history" key={generation}>
      <div className="review-heading">
        <Link href={`/focus?generation=${generation}`}>第 {generation} 代 · {sample.rewritten ? '改述' : '原题'}</Link>
        {result && <Link href={`/rounds/${result.round_id}?reveal=1`}>完整对话与优化答案 →</Link>}
      </div>
      {sample.rewritten && <Turns turns={wording(sample)} />}
      {result ? <>
        <h3>{best ? '本题领先：' + best.title + ' · ' + fmt(best.score, 1) + ' 分' : '本轮缺评或未通过安全与准确性要求'}</h3>
        {result.variants.map((variant, slot) => <details key={variant.title}>
          <summary>{variant.failed ? <span className="tag bad">回答失败</span> : <ScoreTag value={variant.score} />} {variant.title} · 分差 {fmt(variant.gain, 1)} · 评委分歧 {fmt(variant.gap, 1)} · 注入 {variant.injected} 轮{variant.red && ' · 底线未过'}</summary>
          {slot > 0 && <p className="muted small">{arms[slot - 1].text}</p>}
          {variant.answer?.transcript.map((turn, index) => <p className="focus-copy" key={index}><b>{turn.role === 'user' ? '游客' : 'DeepSeek'}：</b>{turn.content}</p>)}
          {variant.answer?.ratings.map(vote => <div key={vote.judge} className="card">
            <b>{vote.judge} · 评委分 {fmt(vote.overall, 1)}</b>
            <div className="small muted">准确 {vote.dims.accuracy} · 完成 {vote.dims.task} · 具体 {vote.dims.concrete} · 阅读 {vote.dims.reading} · 结构 {vote.dims.format} · 追问 {vote.dims.followup}</div>
            <p>{vote.reason}</p>{vote.fact_issue && <p>{vote.fact_issue}</p>}
          </div>)}
        </details>)}
        {result.suggestions.map(item => <details key={item.judge_model}>
          <summary>{item.judge_model} · {item.failed ? '评审失败' : '建议与改写'}</summary>
          <p>{item.better_note}</p><p className="focus-copy">{item.better_answer}</p>
        </details>)}
      </> : <p>尚未复测</p>}
    </section>)}
    {history.at(-1)!.generation > 1 && <Link href={`/focus/${encodeURIComponent(id)}?end=${history.at(-1)!.generation - 1}`}>更早的记录 →</Link>}
  </>;
}
