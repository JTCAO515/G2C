import { isSignedIn } from '@/lib/auth';
import { clearProviderCooldown } from '@/lib/models';
import { isActiveProvider } from '@/lib/providers';

export const dynamic = 'force-dynamic';

export async function POST(request: Request) {
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  let body: { provider?: unknown } | null = null;
  try {
    body = (await request.json()) as { provider?: unknown };
  } catch {
    return Response.json({ error: 'invalid_json' }, { status: 400 });
  }
  const provider = typeof body?.provider === 'string' ? body.provider.trim() : '';
  if (!isActiveProvider(provider)) {
    return Response.json({ error: 'provider_not_allowed' }, { status: 400 });
  }
  const cleared = await clearProviderCooldown(provider);
  return Response.json({ ok: true, provider, cleared }, { headers: { 'cache-control': 'no-store' } });
}
