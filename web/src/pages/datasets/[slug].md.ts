import type { APIRoute, GetStaticPaths } from 'astro';
import { FLAGSHIP_DATASET_SLUGS, renderFlagshipDatasetMarkdown } from '../../lib/datasets';

export const getStaticPaths: GetStaticPaths = () =>
  FLAGSHIP_DATASET_SLUGS.map((slug) => ({ params: { slug } }));

export const GET: APIRoute = ({ params }) => {
  const body = renderFlagshipDatasetMarkdown(params.slug || '');
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
