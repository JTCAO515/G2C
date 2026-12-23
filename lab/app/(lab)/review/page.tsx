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
      <p className="small muted">人工题、裁判分歧大、作答出错的对战，加随机抽样。默认盲评。今日已审 {done?.n ?? 0}，待审 {queue.length}。</p>
      {current ? (
        <RoundView roundId={current} reveal={reveal === '1'} reviewMode basePath={`/review?round=${current}`} />
      ) : (
        <div className="card muted">暂无待审对战。可在<Link href="/v1">1.0 总览</Link>查看最近对战，或前往<Link href="/">2.0 总览</Link>。</div>
      )}
      {queue.length > 1 && (
        <>
          <h2>待审</h2>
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
