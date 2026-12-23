// Harness reports run here, apart from the tick: Vercel Cron calls it every 5 minutes. A report is a few long
// model calls (analysts in parallel, then the synthesizer), so this function gets the 800 s Pro limit.
import { isCronOrSignedIn } from '@/lib/auth';
import { isSkippedNoCredit } from '@/lib/billing';
import { getSettings } from '@/lib/db';
import { harnessRun } from '@/lib/harness';

export const maxDuration = 800;
export const dynamic = 'force-dynamic';

async function handle() {
  if (!(await isCronOrSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  if (process.env.LAB_CRON_PAUSED === '1') return Response.json({ ok: true, paused: true });
  try {
    return Response.json({ result: await harnessRun(await getSettings()) });
  } catch (error) {
    if (isSkippedNoCredit(error)) {
      return Response.json({ skipped: true, reason: 'no_credit', skipped_models: error.models });
    }
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}

export const GET = handle;
export const POST = handle;
