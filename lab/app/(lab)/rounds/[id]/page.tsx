import { RoundView } from '../../../round-view';

export default async function RoundPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ reveal?: string }> }) {
  const { id } = await params;
  const { reveal } = await searchParams;
  return (
    <>
      <h1>一轮对战</h1>
      <RoundView roundId={id} reveal={reveal === '1'} basePath={`/rounds/${id}`} />
    </>
  );
}
