import { isSignedIn } from '@/lib/auth';
import { runtimeStatus } from '@/lib/runtime-status';

export const dynamic = 'force-dynamic';

export async function GET() {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  return Response.json(await runtimeStatus(), { headers: { 'cache-control': 'no-store' } });
}
