import { isCronOrSignedIn, isSignedIn } from '@/lib/auth';
import { validateGepaProposalPayload, validateTrajectoryExportPayload } from '@/lib/v2/gepa';
import { loadV2Gepa, saveGepaProposal, saveTrajectoryExport } from '@/lib/v2/repository';
import { isPlainObject } from '@/lib/v2/validators';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  try {
    const data = await loadV2Gepa();
    return Response.json(
      {
        proposals_source: data.proposalsSource,
        trajectories_source: data.trajectoriesSource,
        evolution_source: data.evolutionSource,
        db_schema: data.dbSchema,
        allowed_slots: data.allowedSlots,
        forbidden_slots: data.forbiddenSlots,
        evolution: data.evolution,
        proposals: data.proposals,
        trajectory_exports: data.trajectoryExports,
        trajectory_preview: data.trajectoryPreview,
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
  if (!isPlainObject(body) || (body.kind !== 'proposal' && body.kind !== 'trajectory_export')) {
    return Response.json({ error: "kind must be 'proposal' or 'trajectory_export'" }, { status: 400 });
  }

  try {
    if (body.kind === 'proposal') {
      const checked = validateGepaProposalPayload(body.payload);
      if (!checked.ok) return Response.json({ error: checked.error }, { status: checked.status });
      const saved = await saveGepaProposal(checked.proposal);
      if (!saved.ok) return Response.json({ error: saved.error }, { status: saved.status });
      return Response.json(saved, { status: 201, headers: { 'cache-control': 'no-store' } });
    }
    const checked = validateTrajectoryExportPayload(body.payload);
    if (!checked.ok) return Response.json({ error: checked.error }, { status: checked.status });
    const saved = await saveTrajectoryExport(checked.manifest, checked.exportId);
    if (!saved.ok) return Response.json({ error: saved.error }, { status: saved.status });
    return Response.json(saved, { status: 201, headers: { 'cache-control': 'no-store' } });
  } catch (error) {
    return Response.json({ error: String((error as Error).message ?? error) }, { status: 500 });
  }
}
