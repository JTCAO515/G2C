// Called by Vercel Cron every few minutes (GET) and by the loop script on a laptop. One call = one tick.
import { isCronOrSignedIn } from '@/lib/auth';
import { dispatchRound } from '@/lib/focus';

export const maxDuration = 800;
export const dynamic = 'force-dynamic';

async function handle(request: Request) {
  if (!(await isCronOrSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  if (process.env.LAB_CRON_PAUSED === '1') return Response.json({ ok: true, paused: true });
  const url = new URL(request.url);
  const report = await dispatchRound({ questionId: url.searchParams.get('question') ?? undefined });
  return Response.json(report);
}

export const GET = handle;
export const POST = handle;
