import { isSignedIn } from '@/lib/auth';
import { loadV2Overview } from '@/lib/v2/repository';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  const data = await loadV2Overview();
  return Response.json(
    {
      data_source: data.dataSource,
      sandbox_version: data.snapshot.sandbox_version,
      harness_version: data.snapshot.harness_version,
      as_of: data.snapshot.as_of,
      weights: data.snapshot.weights,
      rubric_meta: data.snapshot.rubric_meta,
      isolation: data.snapshot.isolation,
      primary_run: data.primaryRun,
      pareto: data.pareto,
      holdout_gates: data.holdoutGates,
    },
    { headers: { 'cache-control': 'no-store' } },
  );
}
