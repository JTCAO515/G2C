import type { APIRoute } from 'astro';
import { SITE_URL } from '../data/seo.ts';

// RFC 9309: a specific User-agent group completely overrides `User-agent: *`.
// Therefore EVERY named crawler group MUST carry the exact same complete Disallow list.
export const ROBOTS_USER_AGENTS = [
  '*',
  'Googlebot',
  'Bingbot',
  'GPTBot',
  'OAI-SearchBot',
  'ChatGPT-User',
  'PerplexityBot',
  'ClaudeBot',
  'Claude-SearchBot',
  'Applebot-Extended',
  'Google-Extended',
] as const;

export const ROBOTS_DISALLOW_PATHS = [
  '/api/',
  '/chat',
  '/chat/provider-login',
  '/login',
  '/checkout',
  '/t/',
  '/r/sync',
  '/r/sim',
  '/r/open',
] as const;

export function buildRobotsTxt(): string {
  const disallowLines = ROBOTS_DISALLOW_PATHS.map((p) => `Disallow: ${p}`).join('\n');
  const groups = ROBOTS_USER_AGENTS.map(
    (ua) => `User-agent: ${ua}\nAllow: /\n${disallowLines}`,
  ).join('\n\n');
  return `${groups}\n\nSitemap: ${SITE_URL}/sitemap.xml\n`;
}

export const GET: APIRoute = () => {
  return new Response(buildRobotsTxt(), {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
