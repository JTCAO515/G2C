import Link from 'next/link';
import { readFocus, readSeries, seriesOf } from '@/lib/focus';
import { DIGEST_TIMEOUT_MS, DIGEST_TRIES } from '@/lib/focus-digest';
import { SIZE } from '@/lib/focus-design';
import { DigestCard } from '../../../digest-view';

export default async function FocusReports({ searchParams }: { searchParams: Promise<{ series?: string; queued?: string; error?: string }> }) {
  const { series, queued, error } = await searchParams;
  const current = await readFocus();
  const number = Number(series) > 0 ? Math.floor(Number(series)) : current ? seriesOf(current) : 1;
  const history = await readSeries(number);
  const latest = history.at(-1)?.generation ?? 0;
  const written = history.filter(step => step.plan.digest).reverse();
  const waiting = history.filter(step => !step.plan.digest && step.plan.rounds.length === SIZE && step.generation < latest);
  return <>
    <header className="review-heading">
      <div>
        <div className="small muted">每代跑完、下一代排好后，Claude Opus 5.5 用大白话写一份：每个方案让模型多做什么、和上一代比变了什么、谁好谁差、下一步往哪改。</div>
        <h1>50 题复测汇报 <span className="tag">第 {number} 系列</span></h1>
      </div>
      <div className="actions">
        {number > 1 && <Link className="button" href={`/focus/reports?series=${number - 1}`}>上一系列</Link>}
        <Link className="button" href={`/focus?series=${number}`}>回到复测</Link>
      </div>
    </header>
    {waiting.length > 0 && <p className="small muted">等待写汇报：{waiting.map(step => {
      const tries = step.plan.digestTry?.tries ?? 0;
      // An attempt younger than one model call (plus a minute) is still being written, not a failure.
      const writing = !!step.plan.digestTry && Date.now() - Date.parse(step.plan.digestTry.started_at) < DIGEST_TIMEOUT_MS + 60_000;
      return `第 ${step.generation} 代${writing ? '（正在写）' : tries >= DIGEST_TRIES ? `（已试 ${tries} 次未成，不再自动重试）` : tries ? `（第 ${tries} 次未成，稍后重试）` : ''}`;
    }).join('、')}。复测在跑时，会先补写最早缺的那份再接着跑题。</p>}
    {queued && <p className="notice">已清掉这份汇报，复测的下一步会重新写，通常几分钟内出现。</p>}
    {error === 'rewrite' && <p role="alert" className="notice bad">没找到这份汇报，可能已经在重写了。</p>}
    {!written.length && !waiting.length && <p className="muted">这个系列还没有汇报。第 1 代跑完 50 题并排好第 2 代后会写第一份。</p>}
    {written.map(step => <DigestCard key={step.generation} digest={step.plan.digest!} generation={step.generation} series={number} rewrite={step.plan.id} />)}
  </>;
}
