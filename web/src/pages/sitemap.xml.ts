import type { APIRoute } from 'astro';
import {
  GUIDE_LOCALES,
  LOCALES,
  LOCALE_CODES,
  canonicalUrl,
  localizedSubpath,
} from '../data/seo';
import { GUIDE_SLUGS } from '../data/guides-types';
import {
  ARRIVAL_RULES_CHECKED_AT,
  ATTRACTION_RULES_LATEST_CHECKED,
  GUIDE_LAST_VERIFIED,
} from '../data/guides-fact-meta';

const LASTMOD = '2026-12-23';

function renderLocalizedGroup(subpath: string, lastmod: string): string[] {
  const alts = GUIDE_LOCALES.map(
    (code) =>
      `    <xhtml:link rel="alternate" hreflang="${LOCALES[code].hreflang}" href="${canonicalUrl(localizedSubpath(code, subpath))}" />`,
  );
  alts.push(
    `    <xhtml:link rel="alternate" hreflang="x-default" href="${canonicalUrl(localizedSubpath('en', subpath))}" />`,
  );
  return GUIDE_LOCALES.map(
    (code) => `  <url>
    <loc>${canonicalUrl(localizedSubpath(code, subpath))}</loc>
    <lastmod>${lastmod}</lastmod>
${alts.join('\n')}
  </url>`,
  );
}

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

  const guideIndexUrls = renderLocalizedGroup('/guides', LASTMOD);
  const guideDetailUrls = GUIDE_SLUGS.flatMap((slug) =>
    renderLocalizedGroup(`/guides/${slug}`, GUIDE_LAST_VERIFIED[slug]),
  );
  const toolIndexUrls = renderLocalizedGroup('/tools', LASTMOD);
  const visaToolUrls = renderLocalizedGroup('/tools/visa-free-checker', ARRIVAL_RULES_CHECKED_AT);
  const ticketToolUrls = renderLocalizedGroup(
    '/tools/china-ticket-release-calculator',
    ATTRACTION_RULES_LATEST_CHECKED,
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
${guideIndexUrls.join('\n')}
${guideDetailUrls.join('\n')}
${toolIndexUrls.join('\n')}
${visaToolUrls.join('\n')}
${ticketToolUrls.join('\n')}
${extraUrls.join('\n')}
</urlset>
`;

  return new Response(xml, {
    headers: { 'Content-Type': 'application/xml; charset=utf-8' },
  });
};
