import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { COPY } from '../data/locales';
import { PAIN_POINT_FAQS } from '../data/hero-demo';
import { getGuides, getGuideVerifiedDate } from '../data/guides';
import {
  ARRIVAL_RULES_CHECKED_AT,
  ATTRACTION_RULES_LATEST_CHECKED,
  PAYMENT_CARD_REVIEW_DATE,
} from '../data/guides-fact-meta';
import {
  CITIES_TOTAL_PLACES,
  CITY_COMPARISONS,
  attractionSlugOf,
  getAllAttractionRules,
  getAllCities,
} from '../lib/city-data';

export const GET: APIRoute = () => {
  const en = COPY.en;
  const faqBlock = [...en.faq.items, ...PAIN_POINT_FAQS.en]
    .map((item) => `### ${item.q}\n${item.a}`)
    .join('\n\n');
  const langBlock = LOCALE_CODES.map(
    (code) => `- ${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang}): ${canonicalUrl(LOCALES[code].path)}`,
  ).join('\n');
  const guidesSummary = getGuides('en')
    .map(
      (g) =>
        `### ${g.title}\n- URL: ${SITE_URL}/guides/${g.slug} (Markdown: ${SITE_URL}/guides/${g.slug}.md)\n- Localized: /ja, /ko, /fr, /es, /ru, /ar (all with .md mirrors)\n- Last verified: ${getGuideVerifiedDate(g.slug)}\n- Answer: ${g.verifiedAnswer}`,
    )
    .join('\n\n');

  const compareSummary = CITY_COMPARISONS.map(
    (c) => `- ${c.title}: ${SITE_URL}/compare/${c.slug} — ${c.defaultPickHeadline}`,
  ).join('\n');

  const citySummary = getAllCities()
    .map((c) => `- ${c.name_en} (${c.name_zh}): ${SITE_URL}/cities/${c.slug} — ${c.counts.total} curated places (${c.counts.attraction} attractions, ${c.counts.hub} hubs)`)
    .join('\n');

  const ticketSummary = getAllAttractionRules()
    .map((r) => `- ${r.name.en} (${r.city.en}): ${SITE_URL}/tickets/${attractionSlugOf(r.id)} — window: ${r.window_days ?? 'not published'}, release: ${r.release_time ?? 'not published'}, checked ${r.checked_on}`)
    .join('\n');

  const body = `# Go2China — Full Public Reference (Website 2.0 W3)

> ${ENTITY_DEFINITION_EN}

Last updated: 2026-12-26
Canonical domain: ${SITE_URL}/
Parent company & ecosystem: ContextJump Tech (https://contextjump.tech/)
Legal operator: Guangzhou Chuangjing Technology Co., Ltd.
Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
Support: admin@go2china.space · Partnerships: hello@go2china.space

## Entity disambiguation
"Go2China" refers to the Go2China travel companion app and the web service at go2china.space featuring Lio, not the generic English phrase "go to China".

## Free planning tools (EN / JA / KO)
- Visa-Free & 240-Hour Transit Checker: ${SITE_URL}/tools/visa-free-checker (rules checked ${ARRIVAL_RULES_CHECKED_AT}; 50 unilateral 30-day countries & 57 transit 240-hour countries across 24 provinces / 65 open ports)
- China Attraction Ticket Release Calculator: ${SITE_URL}/tools/china-ticket-release-calculator (latest venue check ${ATTRACTION_RULES_LATEST_CHECKED}; 15 verified venues, Beijing UTC+8 to local timezone conversion, closure alerts & browser-only .ics export)
- Alipay & Weixin Pay Foreign-Card Fee Calculator: ${SITE_URL}/tools/alipay-wechat-fee-calculator (Weixin Pay Tenpay rule checked ${PAYMENT_CARD_REVIEW_DATE}: ≤ RMB 200 waived, > RMB 200 3% of full amount; Alipay live fee unverified here; optional user-entered simulation & pre-trip checklist)
- China High-Speed Train vs Flight Estimator: ${SITE_URL}/tools/china-train-vs-flight (15 door-to-door corridors across 14 cities + Hong Kong West Kowloon; zero fabricated fares)
- Chinese Food Allergy & Diet Card Builder: embedded in ${SITE_URL}/guides/china-food-allergy-diet-cards

## Verified pillar guides (7 locales: EN / JA / KO / FR / ES / RU / AR)
${guidesSummary}

## 14 China city guides (${CITIES_TOTAL_PLACES} bilingual curated places)
${citySummary}

## 15 verified foreign-passport attraction booking cards
${ticketSummary}

## City decision comparisons
${compareSummary}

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
