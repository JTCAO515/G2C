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
      <h1>抽查：你来当一次老师</h1>
      <p className="small muted">
        这里放最值得你看的回答：你出的题、几位 AI 老师意见差很多的、有 AI 没答出来的，再随机抽几份。
        默认不告诉你是哪个 AI 答的，你先只看内容，选出你觉得最好的；觉得老师判得不对，写一句意见，以后老师会照着判。
        今天已看 {done?.n ?? 0} 份，还剩 {queue.length} 份。
      </p>
      {current ? (
        <RoundView roundId={current} reveal={reveal === '1'} reviewMode basePath={`/review?round=${current}`} />
      ) : (
        <div className="card muted">现在没有要你看的。等考出新的、老师意见不一的题，会出现在这里；也可以在<Link href="/">总览</Link>里随便点一道题来看。</div>
      )}
      {queue.length > 1 && (
        <>
          <h2>还没看的</h2>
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
