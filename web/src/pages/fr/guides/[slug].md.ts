import type { APIRoute, GetStaticPaths } from 'astro';
import { getGuide, getGuides, getGuideVerifiedDate } from '../../../data/guides';
import { GUIDE_UI } from '../../../data/guides-ui';
import { renderGuideMarkdown } from '../../../lib/guide-markdown';

export const getStaticPaths: GetStaticPaths = () =>
  getGuides('fr').map((guide) => ({ params: { slug: guide.slug } }));

export const GET: APIRoute = ({ params }) => {
  const guide = getGuide('fr', params.slug || '');
  const body = renderGuideMarkdown({
    guide,
    locale: 'fr',
    ui: GUIDE_UI.fr,
    lastVerified: getGuideVerifiedDate(guide.slug),
    reviewNote: GUIDE_UI.fr.reviewNote,
  });
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
