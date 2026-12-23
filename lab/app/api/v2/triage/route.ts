import { isCronOrSignedIn, isSignedIn } from '@/lib/auth';
import { loadV2Triage, saveTriageDecision } from '@/lib/v2/repository';
import { validateTriageDecisionPayload } from '@/lib/v2/triage';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  try {
    const data = await loadV2Triage();
    return Response.json(
      {
        triage_source: data.triageSource,
        decisions_source: data.decisionsSource,
        promoted_source: data.promotedSource,
        db_schema: data.dbSchema,
        report: data.report,
        decisions: data.decisions,
        promoted_cases: data.promotedCases,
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
  const checked = validateTriageDecisionPayload(body);
  if (!checked.ok) return Response.json({ error: checked.error }, { status: checked.status });
  try {
    const saved = await saveTriageDecision(checked.decision, checked.syncToCalibration);
    return Response.json(saved, { status: 201, headers: { 'cache-control': 'no-store' } });
  } catch (error) {
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}
