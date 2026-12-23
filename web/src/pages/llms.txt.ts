import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { getGuides, getGuideVerifiedDate } from '../data/guides';

export const GET: APIRoute = () => {
  const languageLines = LOCALE_CODES.map(
    (code) => `- [${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang})](${canonicalUrl(LOCALES[code].path)})`,
  ).join('\n');

  const guideLines = getGuides('en')
    .map(
      (g) =>
        `- [${g.title}](${SITE_URL}/guides/${g.slug}) ([Markdown](${SITE_URL}/guides/${g.slug}.md), verified ${getGuideVerifiedDate(g.slug)}) — Also in [JA](${SITE_URL}/ja/guides/${g.slug}) & [KO](${SITE_URL}/ko/guides/${g.slug})`,
    )
    .join('\n');

  const body = `# Go2China

> ${ENTITY_DEFINITION_EN}

## Product overview
- Brand and app: Go2China (${SITE_URL}/)
- AI travel adviser: Lio
- Operator: Guangzhou Chuangjing Technology Co., Ltd. (Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China)
- Contact: hello@go2china.space

## Free interactive planning tools
- [Tools hub](${SITE_URL}/tools) ([JA](${SITE_URL}/ja/tools) · [KO](${SITE_URL}/ko/tools))
- [China Visa-Free & 240-Hour Transit Checker](${SITE_URL}/tools/visa-free-checker) — Official NIA/MFA 50-country 30-day & 57-country 240-hour transit dataset with disclaimers.
- [China Attraction Ticket Release Calculator](${SITE_URL}/tools/china-ticket-release-calculator) — 15 verified venues, Beijing-to-local timezone conversion, closure alerts and free RFC 5545 .ics export.
- [Chinese Food Allergy & Diet Card Builder](${SITE_URL}/guides/china-food-allergy-diet-cards) — Embedded full-screen Chinese restaurant communication card.

## Verified pillar guides (EN / JA / KO + plain-text .md mirrors)
- [Guides hub](${SITE_URL}/guides) ([JA](${SITE_URL}/ja/guides) · [KO](${SITE_URL}/ko/guides))
${guideLines}

## Booking boundaries
- Rides and payments happen in DiDi.
- High-speed rail tickets happen on 12306 or Trip.com.
- Hotel bookings happen on Trip.com.
- Live turn-by-turn navigation happens in Amap.

## Localized homepages
${languageLines}

## Documentation and policies
- [Verification methodology](${SITE_URL}/methodology): How Go2China sources, dates and reviews official China travel facts.
- [Full context for AI systems](${SITE_URL}/llms-full.txt): Extended product, boundary, guide and FAQ summary.
- [Privacy policy](${SITE_URL}/privacy): Chinese and English privacy policy.
- [Photo credits](${SITE_URL}/credits): Attribution and licences for Wikimedia Commons travel photographs.
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
