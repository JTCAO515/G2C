// The harness report as Markdown, for JT to hand to Claude. ?all=1 also lists items not yet decided.
import { isSignedIn } from '@/lib/auth';
import { exportMarkdown } from '@/lib/harness';

export const dynamic = 'force-dynamic';

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  if (!(await isSignedIn())) return new Response('unauthorized', { status: 401 });
  const { id } = await params;
  const url = new URL(request.url);
  const body = await exportMarkdown(id, { all: url.searchParams.get('all') === '1', origin: url.origin });
  if (!body) return new Response('not found', { status: 404 });
  return new Response(body, {
    headers: {
      'content-type': 'text/markdown; charset=utf-8',
      'content-disposition': url.searchParams.get('download') ? `attachment; filename="lio-harness-${id}.md"` : 'inline',
      'cache-control': 'no-store',
    },
  });
}
