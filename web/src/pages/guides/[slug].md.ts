import type { APIRoute, GetStaticPaths } from 'astro';
import { getGuide, getGuides, getGuideVerifiedDate } from '../../data/guides';
import { GUIDE_UI } from '../../data/guides-ui';
import { renderGuideMarkdown } from '../../lib/guide-markdown';

export const getStaticPaths: GetStaticPaths = () =>
  getGuides('en').map((guide) => ({ params: { slug: guide.slug } }));

export const GET: APIRoute = ({ params }) => {
  const guide = getGuide('en', params.slug || '');
  const body = renderGuideMarkdown({
    guide,
    locale: 'en',
    ui: GUIDE_UI.en,
    lastVerified: getGuideVerifiedDate(guide.slug),
  });
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
