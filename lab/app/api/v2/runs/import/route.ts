import { isCronOrSignedIn } from '@/lib/auth';
import { importV2Run } from '@/lib/v2/repository';
import { validateImportRunPayload } from '@/lib/v2/scoring';

export const dynamic = 'force-dynamic';

export async function POST(request: Request) {
  if (!(await isCronOrSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  if (process.env.LAB_CRON_PAUSED === '1') return Response.json({ ok: true, paused: true });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: 'invalid_json' }, { status: 400 });
  }
  const checked = validateImportRunPayload(body);
  if (!checked.ok) return Response.json({ error: checked.error }, { status: 400 });
  try {
    const res = await importV2Run(checked.run);
    if (!res.ok) return Response.json({ error: res.error }, { status: res.status });
    return Response.json(res, { status: 201 });
  } catch (error) {
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}
