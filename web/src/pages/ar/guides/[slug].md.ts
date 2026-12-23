import type { APIRoute, GetStaticPaths } from 'astro';
import { getGuide, getGuides, getGuideVerifiedDate } from '../../../data/guides';
import { GUIDE_UI } from '../../../data/guides-ui';
import { renderGuideMarkdown } from '../../../lib/guide-markdown';

export const getStaticPaths: GetStaticPaths = () =>
  getGuides('ar').map((guide) => ({ params: { slug: guide.slug } }));

export const GET: APIRoute = ({ params }) => {
  const guide = getGuide('ar', params.slug || '');
  const body = renderGuideMarkdown({
    guide,
    locale: 'ar',
    ui: GUIDE_UI.ar,
    lastVerified: getGuideVerifiedDate(guide.slug),
    reviewNote: GUIDE_UI.ar.reviewNote,
  });
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
