// The harness report as Markdown, for JT to hand to Claude. ?all=1 also lists items not yet decided.
import { isSignedIn } from '@/lib/auth';
import { exportAgentPacket, exportMarkdown } from '@/lib/harness';

export const dynamic = 'force-dynamic';

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const { id } = await params;
  const url = new URL(request.url);
  const options = { all: url.searchParams.get('all') === '1', origin: url.origin };
  const structured = url.searchParams.get('format') === 'json';
  const packet = structured ? await exportAgentPacket(id, options) : null;
  const body = structured ? packet && JSON.stringify(packet, null, 2) : await exportMarkdown(id, options);
  if (!body) return new Response('not found', { status: 404 });
  return new Response(body, {
    headers: {
      'content-type': structured ? 'application/json; charset=utf-8' : 'text/markdown; charset=utf-8',
      'content-disposition': url.searchParams.get('download') ? `attachment; filename="lio-harness-${id}.${structured ? 'json' : 'md'}"` : 'inline',
      'cache-control': 'no-store',
    },
  });
}
