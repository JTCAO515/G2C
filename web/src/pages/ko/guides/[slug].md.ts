import type { APIRoute, GetStaticPaths } from 'astro';
import { getGuide, getGuides, getGuideVerifiedDate } from '../../../data/guides';
import { GUIDE_UI } from '../../../data/guides-ui';
import { renderGuideMarkdown } from '../../../lib/guide-markdown';

export const getStaticPaths: GetStaticPaths = () =>
  getGuides('ko').map((guide) => ({ params: { slug: guide.slug } }));

export const GET: APIRoute = ({ params }) => {
  const guide = getGuide('ko', params.slug || '');
  const body = renderGuideMarkdown({
    guide,
    locale: 'ko',
    ui: GUIDE_UI.ko,
    lastVerified: getGuideVerifiedDate(guide.slug),
    reviewNote: GUIDE_UI.ko.reviewNote,
  });
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
