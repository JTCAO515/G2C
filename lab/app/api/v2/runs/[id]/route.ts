import { isSignedIn } from '@/lib/auth';
import { loadV2RunById } from '@/lib/v2/repository';

export const dynamic = 'force-dynamic';

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  const { id } = await context.params;
  const { dataSource, dbSchema, run, blockedHoldout } = await loadV2RunById(id);
  if (blockedHoldout) {
    return Response.json(
      { error: 'sealed_holdout_case_details_forbidden', blind_mode: true },
      { status: 403, headers: { 'cache-control': 'no-store' } },
    );
  }
  if (!run) return Response.json({ error: 'not_found' }, { status: 404 });
  return Response.json({ data_source: dataSource, db_schema: dbSchema, run }, { headers: { 'cache-control': 'no-store' } });
}
