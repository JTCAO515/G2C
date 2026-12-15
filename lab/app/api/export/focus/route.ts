import { isSignedIn } from '@/lib/auth';
import { readFocus } from '@/lib/focus';
import { focusEvidence } from '@/lib/focus-evidence';

export const dynamic = 'force-dynamic';

export async function GET(request: Request) {
  const headers = { 'cache-control': 'private, no-store' };
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401, headers });
  const params = new URL(request.url).searchParams;
  const value = params.get('generation');
  const series = params.get('series');
  if (value !== null && !/^[1-9]\d{0,6}$/.test(value)) return new Response('invalid generation', { status: 400, headers });
  if (series !== null && !/^[1-9]\d{0,4}$/.test(series)) return new Response('invalid series', { status: 400, headers });
  const plan = await readFocus(value ? Number(value) : undefined, series ? Number(series) : undefined);
  if (!plan) return new Response('not found', { status: 404, headers });
  return Response.json(await focusEvidence(plan), { headers });
}
