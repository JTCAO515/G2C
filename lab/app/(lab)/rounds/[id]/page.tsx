import { RoundView } from '../../../round-view';

export default async function RoundPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ reveal?: string; saved?: string }> }) {
  const { id } = await params;
  const { reveal, saved } = await searchParams;
  return (
    <>
      <h1>一轮答题</h1>
      {saved && <div className="notice" role="status">已存为这道题的标准答案。</div>}
      <RoundView roundId={id} reveal={reveal === '1'} basePath={`/rounds/${id}`} />
    </>
  );
}
