import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';

export const GET: APIRoute = () => {
  const languageLines = LOCALE_CODES.map(
    (code) => `- [${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang})](${canonicalUrl(LOCALES[code].path)})`,
  ).join('\n');

  const body = `# Go2China

> ${ENTITY_DEFINITION_EN}

## Product overview
- Brand and app: Go2China (${SITE_URL}/)
- AI travel adviser: Lio
- Operator: Guangzhou Chuangjing Technology Co., Ltd. (Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China)
- Contact: hello@go2china.space

## Core capabilities
- Decide: One clear recommendation with two reasons and one honest trade-off for China trip planning choices.
- Trips: Synchronized Today, Itinerary and Map views with adjustable pacing.
- On the street: Full-screen Chinese driver address cards, interactive menu ordering cards and 180-degree face-to-face phrase cards.
- Memory: User-controlled travel memory separating personal preferences, companion preferences and personal allergies.
- Toolkit & Lio's Picks: Scan, Translate, Ride, Transport, Roadbook and Nearby essentials.

## Booking boundaries
- Rides and payments happen in DiDi.
- High-speed rail tickets happen on 12306 or Trip.com.
- Hotel bookings happen on Trip.com.
- Live turn-by-turn navigation happens in Amap.

## Localized homepages
${languageLines}

## Documentation and policies
- [Verification methodology](${SITE_URL}/methodology): How Go2China sources, dates and reviews official China travel facts.
- [Full context for AI systems](${SITE_URL}/llms-full.txt): Extended product, boundary and FAQ summary.
- [Privacy policy](${SITE_URL}/privacy): Chinese and English privacy policy.
- [Photo credits](${SITE_URL}/credits): Attribution and licences for Wikimedia Commons travel photographs.
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
