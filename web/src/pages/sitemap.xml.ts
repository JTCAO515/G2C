import type { APIRoute } from 'astro';
import {
  GUIDE_LOCALES,
  LOCALES,
  LOCALE_CODES,
  PAGE_LOCALES,
  TOOL_LOCALES,
  canonicalUrl,
  localizedSubpath,
  type PageLocaleCode,
} from '../data/seo';
import { GUIDE_SLUGS } from '../data/guides-types';
import {
  ARRIVAL_RULES_CHECKED_AT,
  ATTRACTION_RULES_LATEST_CHECKED,
  GUIDE_LAST_VERIFIED,
  PAYMENT_CARD_REVIEW_DATE,
} from '../data/guides-fact-meta';
import {
  CITY_COMPARISONS,
  attractionSlugOf,
  getAllAttractionRules,
  getAllCities,
} from '../lib/city-data';
import { getAllFlagshipDatasets } from '../lib/datasets';

const LASTMOD = '2026-12-30';

function renderLocalizedGroup(
  subpath: string,
  lastmod: string,
  locales: readonly PageLocaleCode[],
): string[] {
  const alts = locales.map(
    (code) =>
      `    <xhtml:link rel="alternate" hreflang="${PAGE_LOCALES[code].hreflang}" href="${canonicalUrl(localizedSubpath(code, subpath))}" />`,
  );
  alts.push(
    `    <xhtml:link rel="alternate" hreflang="x-default" href="${canonicalUrl(localizedSubpath('en', subpath))}" />`,
  );
  return locales.map(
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

  const guideIndexUrls = renderLocalizedGroup('/guides', LASTMOD, GUIDE_LOCALES);
  const guideDetailUrls = GUIDE_SLUGS.flatMap((slug) =>
    renderLocalizedGroup(`/guides/${slug}`, GUIDE_LAST_VERIFIED[slug], GUIDE_LOCALES),
  );

  const simUrls = renderLocalizedGroup('/sim', LASTMOD, TOOL_LOCALES);
  const layoverUrls = renderLocalizedGroup('/layover', LASTMOD, TOOL_LOCALES);
  const careUrls = renderLocalizedGroup('/care', LASTMOD, TOOL_LOCALES);
  const toolIndexUrls = renderLocalizedGroup('/tools', LASTMOD, TOOL_LOCALES);
  const visaToolUrls = renderLocalizedGroup('/tools/visa-free-checker', ARRIVAL_RULES_CHECKED_AT, TOOL_LOCALES);
  const ticketToolUrls = renderLocalizedGroup(
    '/tools/china-ticket-release-calculator',
    ATTRACTION_RULES_LATEST_CHECKED,
    TOOL_LOCALES,
  );
  const feeToolUrls = renderLocalizedGroup(
    '/tools/alipay-wechat-fee-calculator',
    PAYMENT_CARD_REVIEW_DATE,
    TOOL_LOCALES,
  );
  const transitToolUrls = renderLocalizedGroup('/tools/china-train-vs-flight', LASTMOD, TOOL_LOCALES);
  const taxiToolUrls = renderLocalizedGroup('/tools/chinese-taxi-address-card', LASTMOD, TOOL_LOCALES);
  const taxRefundToolUrls = renderLocalizedGroup('/tools/china-tax-refund-calculator', LASTMOD, TOOL_LOCALES);
  const esimToolUrls = renderLocalizedGroup('/tools/china-esim-compatibility-checker', LASTMOD, TOOL_LOCALES);
  const allergyToolUrls = renderLocalizedGroup('/tools/chinese-allergy-halal-card', LASTMOD, TOOL_LOCALES);
  const unilateralVisaToolUrls = renderLocalizedGroup(
    '/tools/china-30-day-visa-free-checker',
    LASTMOD,
    TOOL_LOCALES,
  );
  const caac3cToolUrls = renderLocalizedGroup(
    '/tools/china-3c-powerbank-security-checker',
    LASTMOD,
    TOOL_LOCALES,
  );
  const rail12306ToolUrls = renderLocalizedGroup(
    '/tools/12306-ticket-release-calendar',
    LASTMOD,
    TOOL_LOCALES,
  );
  const holidayCrowdToolUrls = renderLocalizedGroup(
    '/tools/china-holiday-crowd-calendar',
    LASTMOD,
    TOOL_LOCALES,
  );
  const accommodationRegToolUrls = renderLocalizedGroup(
    '/tools/china-24h-accommodation-registration',
    LASTMOD,
    TOOL_LOCALES,
  );

  const singleUrl = (p: string, lastmod: string) => `  <url>
    <loc>${canonicalUrl(p)}</loc>
    <lastmod>${lastmod}</lastmod>
  </url>`;

  const cityUrls = [
    singleUrl('/cities', LASTMOD),
    ...getAllCities().map((c) => singleUrl(`/cities/${c.slug}`, LASTMOD)),
  ];
  const ticketUrls = [
    singleUrl('/tickets', ATTRACTION_RULES_LATEST_CHECKED),
    ...getAllAttractionRules().map((r) => singleUrl(`/tickets/${attractionSlugOf(r.id)}`, r.checked_on)),
  ];
  const compareUrls = [
    singleUrl('/compare', LASTMOD),
    ...CITY_COMPARISONS.map((c) => singleUrl(`/compare/${c.slug}`, LASTMOD)),
  ];

  const datasetUrls = [
    singleUrl('/datasets', LASTMOD),
    ...getAllFlagshipDatasets().map((d) => singleUrl(`/datasets/${d.slug}`, d.dateModified)),
  ];

  const extraUrls = [
    singleUrl('/plan', LASTMOD),
    singleUrl('/start', LASTMOD),
    singleUrl('/concierge', LASTMOD),
    singleUrl('/methodology', LASTMOD),
    singleUrl('/terms', '2026-12-28'),
    singleUrl('/refund-policy', '2026-12-28'),
    singleUrl('/support', '2026-12-28'),
    singleUrl('/privacy', '2026-12-28'),
  ];

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
${homeUrls.join('\n')}
${simUrls.join('\n')}
${layoverUrls.join('\n')}
${careUrls.join('\n')}
${guideIndexUrls.join('\n')}
${guideDetailUrls.join('\n')}
${toolIndexUrls.join('\n')}
${visaToolUrls.join('\n')}
${ticketToolUrls.join('\n')}
${feeToolUrls.join('\n')}
${transitToolUrls.join('\n')}
${taxiToolUrls.join('\n')}
${taxRefundToolUrls.join('\n')}
${esimToolUrls.join('\n')}
${allergyToolUrls.join('\n')}
${unilateralVisaToolUrls.join('\n')}
${caac3cToolUrls.join('\n')}
${rail12306ToolUrls.join('\n')}
${holidayCrowdToolUrls.join('\n')}
${accommodationRegToolUrls.join('\n')}
${cityUrls.join('\n')}
${ticketUrls.join('\n')}
${compareUrls.join('\n')}
${datasetUrls.join('\n')}
${extraUrls.join('\n')}
</urlset>
`;

  return new Response(xml, {
    headers: { 'Content-Type': 'application/xml; charset=utf-8' },
  });
};
