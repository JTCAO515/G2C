import { isCronOrSignedIn, isSignedIn } from '@/lib/auth';
import { validateCalibrationLabelPayload } from '@/lib/v2/calibration';
import { loadV2Calibration, saveCalibrationLabel } from '@/lib/v2/repository';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  try {
    const data = await loadV2Calibration();
    return Response.json(
      {
        data_source: data.source,
        db_schema: data.dbSchema,
        meta: data.meta,
        labels: data.labels,
        snapshots: data.snapshots,
      },
      { headers: { 'cache-control': 'no-store' } },
    );
  } catch (error) {
    return Response.json(
      { error: String((error as Error).message ?? error) },
      { status: 503, headers: { 'cache-control': 'no-store' } },
    );
  }
}

export async function POST(request: Request) {
  if (!(await isCronOrSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  if (process.env.LAB_CRON_PAUSED === '1') return Response.json({ ok: true, paused: true });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: 'invalid_json' }, { status: 400 });
  }
  const checked = validateCalibrationLabelPayload(body);
  if (!checked.ok) return Response.json({ error: checked.error }, { status: checked.status });
  try {
    const saved = await saveCalibrationLabel(checked.label);
    return Response.json(saved, { status: 201, headers: { 'cache-control': 'no-store' } });
  } catch (error) {
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}
