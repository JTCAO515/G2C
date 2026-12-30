import type { APIRoute, GetStaticPaths } from 'astro';
import { OPEN_DOMAIN_SLUGS, buildDomainDatasetJson } from '../../../lib/datasets';

export const getStaticPaths: GetStaticPaths = () =>
  OPEN_DOMAIN_SLUGS.map((domain) => ({ params: { domain } }));

export const GET: APIRoute = ({ params }) => {
  const payload = buildDomainDatasetJson(params.domain || '');
  return new Response(JSON.stringify(payload, null, 2) + '\n', {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
};
