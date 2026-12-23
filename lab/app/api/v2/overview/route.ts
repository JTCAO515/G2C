import { isSignedIn } from '@/lib/auth';
import { loadV2Overview } from '@/lib/v2/repository';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  const data = await loadV2Overview();
  return Response.json(
    {
      data_source: data.dataSource,
      runs_source: data.runsSource,
      pareto_source: data.paretoSource,
      holdout_source: data.holdoutSource,
      calibration_source: data.calibrationSource,
      ablation_source: data.ablationSource,
      db_schema: data.dbSchema,
      sandbox_version: data.snapshot.sandbox_version,
      harness_version: data.snapshot.harness_version,
      as_of: data.snapshot.as_of,
      weights: data.snapshot.weights,
      rubric_meta: data.calibrationMeta,
      isolation: data.snapshot.isolation,
      primary_run: data.primaryRun,
      pareto: data.pareto,
      holdout_gates: data.holdoutGates,
    },
    { headers: { 'cache-control': 'no-store' } },
  );
}
