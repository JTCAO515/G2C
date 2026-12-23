import { isSignedIn } from '@/lib/auth';
import { loadV2Overview } from '@/lib/v2/repository';
import { stripHoldoutGate } from '@/lib/v2/scoring';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  const data = await loadV2Overview();
  return Response.json(
    {
      blind_mode: true,
      data_source: data.holdoutSource,
      holdout_source: data.holdoutSource,
      db_schema: data.dbSchema,
      isolation: data.snapshot.isolation,
      holdout_gates: data.holdoutGates.map((g) => stripHoldoutGate(g as unknown as Record<string, unknown>)),
    },
    { headers: { 'cache-control': 'no-store' } },
  );
}
