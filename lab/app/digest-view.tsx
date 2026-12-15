// Opus's plain-language report on one generation of the 50-question series, as readable page text (not a phone bubble).
import Link from 'next/link';
import { parseBlocks } from '@/lib/app-markdown';
import type { Digest } from '@/lib/focus-digest';
import { inline } from './app-reply';
import { rewriteFocusDigest } from './actions';

const stamp = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });

export function DigestText({ text }: { text: string }) {
  return <div className="digest">{parseBlocks(text).map((block, i) => {
    if (block.kind === 'heading') return <h3 key={i}>{inline(block.text, `h${i}`)}</h3>;
    if (block.kind === 'para') return block.heading ? <h3 key={i}>{inline(block.text.replace(/^\*\*|\*\*[:：]?$/g, ''), `p${i}`)}</h3> : <p key={i}>{inline(block.text, `p${i}`)}</p>;
    if (block.kind === 'raw') return <pre key={i} className="small">{block.text}</pre>;
    const ordered = block.items.every(item => item.ordinal !== null);
    const items = block.items.map((item, j) => <li key={j} style={{ marginLeft: item.depth * 16 }}>{inline(item.text, `l${i}-${j}`)}</li>);
    return ordered ? <ol key={i}>{items}</ol> : <ul key={i}>{items}</ul>;
  })}</div>;
}

export function DigestCard({ digest, generation, series, all, rewrite }: { digest: Digest; generation: number; series: number; all?: boolean; rewrite?: string }) {
  return <section className="card" id={`digest-${generation}`}>
    <div className="actions" style={{ justifyContent: 'space-between' }}>
      <b>第 {series} 系列第 {generation} 代汇报 <span className="small muted">Claude Opus 5.5 · 写于 {stamp(digest.written_at)}{digest.truncated ? ' · 输出被截断，结尾可能不完整' : ''}</span></b>
      {all && <Link href={`/focus/reports?series=${series}`}>全部汇报</Link>}
      {rewrite && <form action={rewriteFocusDigest}>
        <input type="hidden" name="id" value={rewrite} />
        <input type="hidden" name="series" value={series} />
        <button type="submit" title="清掉这份，复测的下一步会重新写（1 次 Opus 调用）">重写这份汇报</button>
      </form>}
    </div>
    <DigestText text={digest.text} />
  </section>;
}
