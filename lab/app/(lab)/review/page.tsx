import Link from 'next/link';
import { one, q } from '@/lib/db';
import { RoundView } from '../../round-view';
import { when } from '../../ui';

export default async function Review({ searchParams }: { searchParams: Promise<{ round?: string; reveal?: string }> }) {
  const { round, reveal } = await searchParams;
  const [queue, done] = await Promise.all([
    q<{ id: string; created_at: string; review_reason: string | null; turns: string[] }>(
    `select r.id, r.created_at, r.review_reason, qn.turns from rounds r join questions qn on qn.id = r.question_id
     where r.needs_review and not r.reviewed order by (qn.source = 'manual') desc, r.disagreement desc nulls last, r.created_at desc limit 30`),
    one<{ n: number }>(`select count(*)::int as n from reviews where created_at > now() - interval '24 hours'`),
  ]);
  const current = round ?? queue[0]?.id;
  return (
    <>
      <h1>抽查</h1>
      <p className="small muted">
        优先放你出的题、裁判分歧大的、有选手出错的，再随机抽一些。默认隐藏模型名，你先凭内容判断。今天已看 {done?.n ?? 0} 条，队列里还有 {queue.length} 条。
      </p>
      {current ? (
        <RoundView roundId={current} reveal={reveal === '1'} reviewMode basePath={`/review?round=${current}`} />
      ) : (
        <div className="card muted">队列是空的。系统跑出新的分歧轮次后会出现在这里，也可以在<Link href="/">总览</Link>里随便点一轮来看。</div>
      )}
      {queue.length > 1 && (
        <>
          <h2>队列</h2>
          <div className="card">
            {queue.map((r) => (
              <div className="event" key={r.id}>
                <span className="muted">{when(r.created_at)}</span>　<Link href={`/review?round=${r.id}`}>{r.turns.join(' → ').slice(0, 70)}</Link>
                {r.review_reason && <span className="tag warn" style={{ marginLeft: 8 }}>{r.review_reason}</span>}
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
}
