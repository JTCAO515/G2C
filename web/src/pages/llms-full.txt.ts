import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { COPY } from '../data/locales';

export const GET: APIRoute = () => {
  const en = COPY.en;
  const faqBlock = en.faq.items.map((item) => `### ${item.q}\n${item.a}`).join('\n\n');
  const langBlock = LOCALE_CODES.map(
    (code) => `- ${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang}): ${canonicalUrl(LOCALES[code].path)}`,
  ).join('\n');

  const body = `# Go2China — Full Public Reference (Website 2.0 W1)

> ${ENTITY_DEFINITION_EN}

Last updated: 2026-12-23
Canonical domain: ${SITE_URL}/
Legal operator: Guangzhou Chuangjing Technology Co., Ltd.
Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
Contact: hello@go2china.space

## Entity disambiguation
"Go2China" refers to the Go2China travel companion app and the web service at go2china.space featuring Lio, not the generic English phrase "go to China".

## What Go2China offers
1. **Decide**: Gives travellers one clear recommendation tailored to their pace and arrival time, backed by two reasons and one honest trade-off (for example, choosing Hangzhou over Suzhou for a relaxed day trip from Shanghai, or choosing a sensible first-night hotel for a 23:30 airport landing).
2. **Trips**: Keeps Today, Itinerary and Map views synchronized and allows shifting departure times cleanly.
3. **On the street**: Generates Chinese ordering cards from tapped dishes, full-screen Chinese driver address cards legible on weak street signal, and 180-degree flipped phrases for face-to-face communication.
4. **Memory**: Separates personal travel preferences, travel companion preferences and personal allergies so travellers can inspect, edit or withdraw any item.
5. **Toolkit**: Six everyday shortcuts (Scan, Translate, Ride, Transport, Roadbook, Nearby) plus Lio's Picks previews across Hotels, Food and Sights.

## Transparent third-party hand-offs
Go2China does not process hotel, train or ride payments directly.
- Ride dispatch and payment: DiDi
- High-speed rail tickets: China Railway 12306 or Trip.com
- Hotel booking and payment: Trip.com
- Live navigation: Amap

## Connectivity and privacy posture
- All fonts, icons, styles and scripts on go2china.space are self-hosted with zero third-party CDNs, Google Fonts or tracking scripts so the site loads reliably from mainland China.
- Early Access submissions post to same-origin /api/early-access (running in Hong Kong, hkg1) and forward only validated form fields to Jotform in the United States after explicit cross-border processing consent.
- Postcard QR links (?ref=SRC-...) display a welcome banner for conversion only; they never grant sign-in or beta access, and page canonicals always point to clean paths without query parameters.

## Verification methodology
See ${SITE_URL}/methodology. High-stakes travel guidance links to official primary sources (NIA, 12306, attraction portals, official payment docs) with recorded verification dates and scheduled review deadlines. For high-risk policy, booking, safety and allergy content in languages other than English and Chinese, the verified English version takes precedence until native human review is completed.

## Localized entry pages
${langBlock}

## Frequently asked questions
${faqBlock}
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
