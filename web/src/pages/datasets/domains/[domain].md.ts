import type { APIRoute, GetStaticPaths } from 'astro';
import { OPEN_DOMAIN_SLUGS, renderDomainDatasetMarkdown } from '../../../lib/datasets';

export const getStaticPaths: GetStaticPaths = () =>
  OPEN_DOMAIN_SLUGS.map((domain) => ({ params: { domain } }));

export const GET: APIRoute = ({ params }) => {
  const body = renderDomainDatasetMarkdown(params.domain || '');
  return new Response(body, {
    headers: { 'Content-Type': 'text/markdown; charset=utf-8' },
  });
};
