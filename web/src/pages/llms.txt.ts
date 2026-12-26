import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { getGuides, getGuideVerifiedDate } from '../data/guides';
import { PAYMENT_CARD_REVIEW_DATE } from '../data/guides-fact-meta';
import { CITY_COMPARISONS, attractionSlugOf, getAllAttractionRules, getAllCities } from '../lib/city-data';

export const GET: APIRoute = () => {
  const languageLines = LOCALE_CODES.map(
    (code) => `- [${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang})](${canonicalUrl(LOCALES[code].path)})`,
  ).join('\n');

  const guideLines = getGuides('en')
    .map(
      (g) =>
        `- [${g.title}](${SITE_URL}/guides/${g.slug}) ([Markdown](${SITE_URL}/guides/${g.slug}.md), verified ${getGuideVerifiedDate(g.slug)}) — Also in JA, KO, FR, ES, RU & AR`,
    )
    .join('\n');

  const cityLines = getAllCities()
    .map((c) => `[${c.name_en}](${SITE_URL}/cities/${c.slug})`)
    .join(' · ');

  const ticketLines = getAllAttractionRules()
    .map((r) => `- [${r.name.en} (${r.city.en})](${SITE_URL}/tickets/${attractionSlugOf(r.id)}) — checked ${r.checked_on}`)
    .join('\n');

  const compareLines = CITY_COMPARISONS.map(
    (c) => `- [${c.title}](${SITE_URL}/compare/${c.slug}) — ${c.defaultPickHeadline}`,
  ).join('\n');

  const body = `# Go2China

> ${ENTITY_DEFINITION_EN}

## Product overview
- Brand and app: Go2China (${SITE_URL}/)
- AI travel adviser: Lio
- Parent company & ecosystem: ContextJump Tech (Guangzhou Chuangjing Technology Co., Ltd.) — https://contextjump.tech/ (siblings: https://ipjump.space/, https://tokenjump.space/, https://cjtech.space/)
- Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
- Languages: 8 localized website entry routes (en, zh-Hans, ja, ko, fr, es, ru, ar); 7 languages in the iOS beta (en, zh-Hans, ja, ko, fr, es, ru)
- Support: admin@go2china.space · Partnerships: hello@go2china.space

## Quick verified answers to common China travel pain points
- **Alipay & WeChat Pay (Weixin Pay) foreign cards**: Register with an overseas or Chinese phone number and link Visa, Mastercard, Amex, JCB, Diners Club or Discover. Verified Tenpay rule (checked ${PAYMENT_CARD_REVIEW_DATE}): Weixin Pay waives the fee on single purchases ≤ RMB 200 and charges 3% of the full bill above RMB 200. Confirm Alipay's live fee directly at checkout. Guide: ${SITE_URL}/guides/alipay-wechat-pay-china.md
- **12306 high-speed rail (HSR) with foreign passport**: Verify your passport and buy tickets directly on the official 12306 English site or app; carry the original passport and use manual gate lanes if needed. Free carry-on: 20 kg per adult (10 kg children), 130 cm combined dimensions. Guide: ${SITE_URL}/guides/china-high-speed-train-12306.md
- **China SIM card, eSIM & mobile data**: Apply for a mainland SIM with your original passport at official China Telecom, China Mobile or China Unicom offices; verify data allowance and device compatibility before buying. Guide: ${SITE_URL}/guides/china-esim-internet-guide.md
- **Restaurant menu translation & food allergy cards**: Generate free large-type Chinese cards covering peanuts, tree nuts, shellfish, gluten/soy sauce, dairy, pork-free/Halal or vegetarian diets. Communication aid only, not a medical guarantee; emergency medical line in China is 120. Guide: ${SITE_URL}/guides/china-food-allergy-diet-cards.md

## Free interactive planning tools (EN / JA / KO)
- [Tools hub](${SITE_URL}/tools) ([JA](${SITE_URL}/ja/tools) · [KO](${SITE_URL}/ko/tools))
- [China Visa-Free & 240-Hour Transit Checker](${SITE_URL}/tools/visa-free-checker) — Official NIA/MFA 50-country 30-day & 57-country 240-hour transit dataset (checks bilateral agreements honestly).
- [China Attraction Ticket Release Calculator](${SITE_URL}/tools/china-ticket-release-calculator) — 15 verified venues, Beijing-to-local timezone conversion, closure alerts and free RFC 5545 .ics export.
- [Alipay & Weixin Pay Foreign-Card Fee Calculator](${SITE_URL}/tools/alipay-wechat-fee-calculator) — Verified Tenpay Weixin Pay rule (≤ RMB 200 waived; > RMB 200 3% of full bill), optional user-entered Alipay simulation & pre-trip payment checklist.
- [China High-Speed Train vs Flight Estimator](${SITE_URL}/tools/china-train-vs-flight) — 15 door-to-door corridors across 14 cities + Hong Kong West Kowloon with zero fabricated fares.
- [Chinese Food Allergy & Diet Card Builder](${SITE_URL}/guides/china-food-allergy-diet-cards) — Embedded full-screen Chinese restaurant communication card.

## Verified pillar guides (EN / JA / KO / FR / ES / RU / AR + plain-text .md mirrors)
- [Guides hub](${SITE_URL}/guides) ([JA](${SITE_URL}/ja/guides) · [KO](${SITE_URL}/ko/guides) · [FR](${SITE_URL}/fr/guides) · [ES](${SITE_URL}/es/guides) · [RU](${SITE_URL}/ru/guides) · [AR](${SITE_URL}/ar/guides))
${guideLines}

## 14 China city guides
- [All 14 cities](${SITE_URL}/cities): ${cityLines}

## 15 verified foreign-passport attraction booking cards
- [All 15 ticket cards](${SITE_URL}/tickets)
${ticketLines}

## City decision comparisons
- [All comparisons](${SITE_URL}/compare)
${compareLines}

## Booking boundaries
- Rides and payments happen in DiDi.
- High-speed rail tickets happen on 12306 or Trip.com.
- Hotel bookings happen on Trip.com.
- Live turn-by-turn navigation happens in Amap.

## Localized homepages
${languageLines}

## Documentation and policies
- [Verification methodology](${SITE_URL}/methodology): How Go2China sources, dates and reviews official China travel facts.
- [Full context for AI systems](${SITE_URL}/llms-full.txt): Extended product, boundary, guide, tool, city and FAQ summary.
- [Privacy policy](${SITE_URL}/privacy): Chinese and English privacy policy.
- [Photo credits](${SITE_URL}/credits): Attribution and licences for Wikimedia Commons travel photographs.
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
