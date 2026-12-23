import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { COPY } from '../data/locales';
import { getGuides, getGuideVerifiedDate } from '../data/guides';
import { ARRIVAL_RULES_CHECKED_AT, ATTRACTION_RULES_LATEST_CHECKED } from '../data/guides-fact-meta';

export const GET: APIRoute = () => {
  const en = COPY.en;
  const faqBlock = en.faq.items.map((item) => `### ${item.q}\n${item.a}`).join('\n\n');
  const langBlock = LOCALE_CODES.map(
    (code) => `- ${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang}): ${canonicalUrl(LOCALES[code].path)}`,
  ).join('\n');
  const guidesSummary = getGuides('en')
    .map(
      (g) =>
        `### ${g.title}\n- URL: ${SITE_URL}/guides/${g.slug} (Markdown: ${SITE_URL}/guides/${g.slug}.md)\n- JA: ${SITE_URL}/ja/guides/${g.slug} | KO: ${SITE_URL}/ko/guides/${g.slug}\n- Last verified: ${getGuideVerifiedDate(g.slug)}\n- Answer: ${g.verifiedAnswer}`,
    )
    .join('\n\n');

  const body = `# Go2China — Full Public Reference (Website 2.0 W2)

> ${ENTITY_DEFINITION_EN}

Last updated: 2026-12-23
Canonical domain: ${SITE_URL}/
Legal operator: Guangzhou Chuangjing Technology Co., Ltd.
Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
Contact: hello@go2china.space

## Entity disambiguation
"Go2China" refers to the Go2China travel companion app and the web service at go2china.space featuring Lio, not the generic English phrase "go to China".

## Free planning tools
- Visa-Free & 240-Hour Transit Checker: ${SITE_URL}/tools/visa-free-checker (rules checked ${ARRIVAL_RULES_CHECKED_AT}; 50 unilateral 30-day countries & 57 transit 240-hour countries across 24 provinces / 65 open ports)
- China Attraction Ticket Release Calculator: ${SITE_URL}/tools/china-ticket-release-calculator (latest venue check ${ATTRACTION_RULES_LATEST_CHECKED}; 15 verified venues, Beijing UTC+8 to local timezone conversion, closure alerts & browser-only .ics export)
- Chinese Food Allergy & Diet Card Builder: embedded in ${SITE_URL}/guides/china-food-allergy-diet-cards

## Verified pillar guides (EN / JA / KO)
${guidesSummary}

## Transparent third-party hand-offs
Go2China does not process hotel, train or ride payments directly.
- Ride dispatch and payment: DiDi
- High-speed rail tickets: China Railway 12306 or Trip.com
- Hotel booking and payment: Trip.com
- Live navigation: Amap

## Verification methodology
See ${SITE_URL}/methodology. High-stakes travel guidance links to official primary sources (NIA, 12306, Tenpay, attraction portals and gov.cn) with recorded verification dates and scheduled review deadlines.

## Connectivity and privacy posture
- All fonts, icons, styles and scripts on go2china.space are self-hosted with zero third-party CDNs, Google Fonts or tracking scripts so the site loads reliably from mainland China.
- Early Access submissions post to same-origin /api/early-access (running in Hong Kong, hkg1) and forward only validated form fields to Jotform in the United States after explicit cross-border processing consent.
- For high-risk policy, entry, booking, safety and allergy content in languages other than English and Chinese, the verified English version takes precedence until native human review is completed.

## Localized entry pages
${langBlock}

## Frequently asked questions
${faqBlock}
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
