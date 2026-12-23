import { isSignedIn } from '@/lib/auth';
import { clearProviderCooldown } from '@/lib/models';
import { isActiveProvider } from '@/lib/providers';

export const dynamic = 'force-dynamic';

function isSameOrigin(request: Request): boolean {
  const secFetchSite = request.headers.get('sec-fetch-site')?.trim().toLowerCase();
  if (secFetchSite && secFetchSite !== 'same-origin') return false;
  const origin = request.headers.get('origin')?.trim();
  if (origin) {
    let originUrl: URL;
    let requestUrl: URL;
    try {
      originUrl = new URL(origin);
      requestUrl = new URL(request.url);
    } catch {
      return false;
    }
    const forwardedHost = request.headers.get('x-forwarded-host')?.split(',')[0]?.trim();
    const host = forwardedHost || request.headers.get('host')?.trim();
    const forwardedProto = request.headers.get('x-forwarded-proto')?.split(',')[0]?.trim();
    const proto = forwardedProto ? `${forwardedProto}:` : requestUrl.protocol;
    const expectedOrigin = host ? `${proto}//${host}` : requestUrl.origin;
    if (originUrl.origin !== expectedOrigin) return false;
  }
  return true;
}

export async function POST(request: Request) {
  if (!isSameOrigin(request)) return Response.json({ error: 'forbidden_origin' }, { status: 403 });
  if (!(await isSignedIn())) return Response.json({ error: 'unauthorized' }, { status: 401 });
  const contentType = request.headers.get('content-type')?.split(';', 1)[0]?.trim().toLowerCase() ?? '';
  if (contentType !== 'application/json') {
    return Response.json({ error: 'unsupported_media_type' }, { status: 415 });
  }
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
