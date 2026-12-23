import { isCronOrSignedIn } from '@/lib/auth';
import { importFictionalizedCaseToTriage } from '@/lib/v2/repository';
import { validateFictionalizedCasePayload } from '@/lib/v2/triage';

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
  const checked = validateFictionalizedCasePayload(body);
  if (!checked.ok) return Response.json({ error: checked.error }, { status: checked.status });
  try {
    const res = await importFictionalizedCaseToTriage(checked.fictionalized);
    if (!res.ok) return Response.json({ error: res.error }, { status: res.status });
    return Response.json(res, { status: 201, headers: { 'cache-control': 'no-store' } });
  } catch (error) {
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}
