import type { APIRoute, GetStaticPaths } from 'astro';
import { FLAGSHIP_DATASET_SLUGS, getFlagshipDataset } from '../../lib/datasets';

export const getStaticPaths: GetStaticPaths = () =>
  FLAGSHIP_DATASET_SLUGS.map((slug) => ({ params: { slug } }));

export const GET: APIRoute = ({ params }) => {
  const dataset = getFlagshipDataset(params.slug || '');
  return new Response(JSON.stringify(dataset.jsonPayload, null, 2) + '\n', {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
};
