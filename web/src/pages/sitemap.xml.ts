import type { APIRoute } from 'astro';
import { LOCALES, LOCALE_CODES, canonicalUrl } from '../data/seo';

const LASTMOD = '2026-12-23';

export const GET: APIRoute = () => {
  const homeAlternates = LOCALE_CODES.map(
    (code) =>
      `    <xhtml:link rel="alternate" hreflang="${LOCALES[code].hreflang}" href="${canonicalUrl(LOCALES[code].path)}" />`,
  );
  homeAlternates.push(
    `    <xhtml:link rel="alternate" hreflang="x-default" href="${canonicalUrl('/')}" />`,
  );

  const homeUrls = LOCALE_CODES.map(
    (code) => `  <url>
    <loc>${canonicalUrl(LOCALES[code].path)}</loc>
    <lastmod>${LASTMOD}</lastmod>
${homeAlternates.join('\n')}
  </url>`,
  );

  const extraUrls = [
    { path: '/methodology', lastmod: LASTMOD },
    { path: '/privacy', lastmod: '2026-12-21' },
  ].map(
    (entry) => `  <url>
    <loc>${canonicalUrl(entry.path)}</loc>
    <lastmod>${entry.lastmod}</lastmod>
  </url>`,
  );

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
${homeUrls.join('\n')}
${extraUrls.join('\n')}
</urlset>
`;

  return new Response(xml, {
    headers: { 'Content-Type': 'application/xml; charset=utf-8' },
  });
};
