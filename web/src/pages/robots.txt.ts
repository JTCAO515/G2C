import type { APIRoute } from 'astro';
import { SITE_URL } from '../data/seo';

export const GET: APIRoute = () => {
  const body = `User-agent: *
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login
Disallow: /chat/provider-login

User-agent: Googlebot
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

User-agent: Bingbot
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

User-agent: OAI-SearchBot
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

User-agent: ChatGPT-User
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

User-agent: PerplexityBot
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

User-agent: Claude-SearchBot
Allow: /
Disallow: /api/
Disallow: /chat
Disallow: /login

Sitemap: ${SITE_URL}/sitemap.xml
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
