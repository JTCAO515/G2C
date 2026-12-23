// The decision-model experiment runs here, apart from the main tick: Vercel Cron calls it every 10 minutes.
// Each call labels a batch of gate cases with every classifier and plays one pipeline round, within daily caps.
import { isCronOrSignedIn } from '@/lib/auth';
import { isSkippedNoCredit } from '@/lib/billing';
import { decisionTick } from '@/lib/decision/runner';

export const maxDuration = 300;
export const dynamic = 'force-dynamic';

async function handle() {
  if (!(await isCronOrSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  try {
    return Response.json(await decisionTick());
  } catch (error) {
    if (isSkippedNoCredit(error)) {
      return Response.json({ skipped: true, reason: 'no_credit', skipped_models: error.models });
    }
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}

export const GET = handle;
export const POST = handle;
