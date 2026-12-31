import type { APIRoute } from 'astro';
import { ENTITY_DEFINITION_EN, LOCALES, LOCALE_CODES, SITE_URL, canonicalUrl } from '../data/seo';
import { getGuides, getGuideVerifiedDate } from '../data/guides';
import { PAYMENT_CARD_REVIEW_DATE } from '../data/guides-fact-meta';
import {
  ATTRACTIONS_OFFICIAL_ONLY_COUNT,
  ATTRACTIONS_TOTAL_RULES,
  CITIES_CC0_COORDS_COUNT,
  CITIES_COUNT,
  CITIES_TOTAL_PLACES,
  CITY_COMPARISONS,
  attractionSlugOf,
  getAllAttractionRules,
  getAllCities,
  isOfficialOnlyAttraction,
} from '../lib/city-data';
import {
  CORPUS_SHA256,
  DATASET_LICENSE_ID,
  OPEN_DOMAINS_INDEX,
  getAllFlagshipDatasets,
  getAllOpenDomainSummaries,
} from '../lib/datasets';

export const GET: APIRoute = () => {
  const languageLines = LOCALE_CODES.map(
    (code) => `- [${LOCALES[code].nativeLabel} (${LOCALES[code].hreflang})](${canonicalUrl(LOCALES[code].path)})`,
  ).join('\n');

  const guideLines = getGuides('en')
    .map(
      (g) =>
        `- [${g.title}](${SITE_URL}/guides/${g.slug}) ([Markdown](${SITE_URL}/guides/${g.slug}.md), verified ${getGuideVerifiedDate(g.slug)}) — Also in JA, KO, FR, ES, RU, DE & AR`,
    )
    .join('\n');

  const cityLines = getAllCities()
    .map((c) => `[${c.name_en}](${SITE_URL}/cities/${c.slug})`)
    .join(' · ');

  const ticketLines = getAllAttractionRules()
    .map(
      (r) =>
        `- [${r.name.en} (${r.city.en})](${SITE_URL}/tickets/${attractionSlugOf(r.id)}) — checked ${r.checked_on}${isOfficialOnlyAttraction(r) ? ' · official-only (0% commission)' : ''}`,
    )
    .join('\n');

  const compareLines = CITY_COMPARISONS.map(
    (c) => `- [${c.title}](${SITE_URL}/compare/${c.slug}) — ${c.defaultPickHeadline}`,
  ).join('\n');

  const flagshipDatasetLines = getAllFlagshipDatasets()
    .map(
      (d) =>
        `- [${d.title}](${SITE_URL}/datasets/${d.slug}) ([JSON](${SITE_URL}/datasets/${d.slug}.json) · [Markdown](${SITE_URL}/datasets/${d.slug}.md)) — ${d.recordCount} ${d.recordUnit}, verified ${d.dateModified}`,
    )
    .join('\n');

  const domainDatasetLines = getAllOpenDomainSummaries()
    .map(
      (d) =>
        `- **${d.title_en}** (\`${d.domain_dir}\`, ${d.entry_count} entries across ${d.pack_count} packs): [JSON](${SITE_URL}/datasets/domains/${d.domain_dir}.json) · [Markdown](${SITE_URL}/datasets/domains/${d.domain_dir}.md)`,
    )
    .join('\n');

  const body = `# Go2China

> ${ENTITY_DEFINITION_EN}

## Product overview (v4 / Build 109–110+ & 2026 Open Datasets)
- Brand and app: Go2China (${SITE_URL}/) — iOS bundle \`space.go2china.app\` with Universal Links (\`${SITE_URL}/.well-known/apple-app-site-association\`)
- AI travel adviser: Lio (focus-first chat with AnswerBlock v2 decision cards, Trip Plan E Now/Full Plan views, pure offline ShowCards & offline emergency cards)
- Open Verified Datasets (${DATASET_LICENSE_ID}): ${SITE_URL}/datasets — ${OPEN_DOMAINS_INDEX.total_domains} vertical domains (${OPEN_DOMAINS_INDEX.total_packs} packs / ${OPEN_DOMAINS_INDEX.total_entries} bilingual entries), ${ATTRACTIONS_TOTAL_RULES} attraction booking rules (${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only zero-commission under ADR-0018), ${CITIES_COUNT} China cities (${CITIES_TOTAL_PLACES} bilingual places, ${CITIES_CC0_COORDS_COUNT} Wikidata CC0-1.0 reference coordinates), corpus SHA-256 \`${CORPUS_SHA256}\`
- Parent company & ecosystem: ContextJump Tech (Guangzhou Chuangjing Technology Co., Ltd.) — https://contextjump.tech/ (siblings: https://ipjump.space/, https://tokenjump.space/, https://cjtech.space/)
- Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
- Languages: 9 localized website entry routes (en, zh-Hans, ja, ko, fr, es, ru, de, ar with RTL); 9 languages across interactive web micro-tools; 8 full languages in the iOS app (en, zh-Hans, ja, ko, fr, es, ru, de)
- Support: admin@go2china.space · Partnerships: hello@go2china.space

## Open Verified Datasets (${DATASET_LICENSE_ID} · HTML, JSON & Markdown)
- [Open Datasets Catalog (/datasets)](${SITE_URL}/datasets) — Machine-readable \`Schema.org/DataCatalog\` with zero proprietary map coordinates, zero OSM ODbL contamination, zero unverified leads, zero search-engine URLs and zero fabricated ticket prices.
${flagshipDatasetLines}

### 16 Vertical Domain Read-Only Streams (${OPEN_DOMAINS_INDEX.total_entries} bilingual entries · ${OPEN_DOMAINS_INDEX.total_packs} packs)
${domainDatasetLines}

## Quick verified answers to common China travel pain points
- **Alipay & WeChat Pay (Weixin Pay) foreign cards**: Register with an overseas or Chinese phone number and link Visa, Mastercard, Amex, JCB, Diners Club or Discover. Verified Tenpay rule (checked ${PAYMENT_CARD_REVIEW_DATE}): Weixin Pay waives the fee on single purchases ≤ RMB 200 and charges 3% of the full bill above RMB 200. Confirm Alipay's live fee directly at checkout. Guide: ${SITE_URL}/guides/alipay-wechat-pay-china.md · Dataset: ${SITE_URL}/datasets/china-foreign-card-payment-tax-refund-2026.md
- **11% departure tax refund (离境退税)**: Overseas visitors staying ≤ 183 consecutive days qualify from RMB 200 same-day spend at registered tax-refund shops (11% standard rate minus ~2% agency fee = ~9% net; RMB 20,000 cash cap; Customs check mandatory ≥ RMB 10,000 before checking bags; 28-day instant refund deadline). Tool: ${SITE_URL}/tools/china-tax-refund-calculator · Dataset: ${SITE_URL}/datasets/china-foreign-card-payment-tax-refund-2026.md
- **12306 high-speed rail (HSR) & CAAC 3C power bank security**: Verify your passport and buy tickets directly on the official 12306 English site or app (15-day release window; 0%/5%/10%/20% refund tiers; free carry-on 20 kg / 130 cm). Mainland domestic flights require an intact 3C (CCC) mark on power banks (effective 2025-06-28; CE/FCC/UL do not substitute). Guide: ${SITE_URL}/guides/china-high-speed-train-12306.md · Dataset: ${SITE_URL}/datasets/china-caac-3c-powerbank-rail-12306-security-2026.md
- **China SIM card, eSIM & lock traps**: Verify carrier unlock ("No SIM restrictions") and check Mainland China (CH/A) dual-SIM hardware before buying eSIM; locked/CH-A phones can use official airport physical tourist SIMs (with original passport) or airport pocket Wi-Fi. Tool: ${SITE_URL}/tools/china-esim-compatibility-checker
- **Restaurant menu translation & food allergy / Halal cards**: Generate free large-type Chinese + Pinyin cards covering 9 major allergens, Halal (清真), pork-free or vegetarian diets. Communication aid only, never a medical or zero-cross-contamination guarantee; emergency ambulance in mainland China is 120. Tool: ${SITE_URL}/tools/chinese-allergy-halal-card

## Free interactive planning tools & China Sim sandbox (9 languages: EN / ZH / JA / KO / FR / ES / RU / DE / AR)
- [China Care & Wellness Bridge — Public 3A Hospital Admin & GB/T 47801-2026 Escort Guide (/care)](${SITE_URL}/care) ([ZH](${SITE_URL}/zh/care) · [JA](${SITE_URL}/ja/care) · [KO](${SITE_URL}/ko/care) · [FR](${SITE_URL}/fr/care) · [ES](${SITE_URL}/es/care) · [RU](${SITE_URL}/ru/care) · [DE](${SITE_URL}/de/care) · [AR](${SITE_URL}/ar/care)) — Strictly non-clinical public hospital administrative navigation ($0 LLM, zero login, zero PII): verified Grade-A Tertiary public hospital international windows across Beijing, Shanghai, Guangzhou, Chengdu, Shenzhen & Hainan Boao (ADR-0018 official_only, 0% commission, zero private clinic referrals), GB/T 47801-2026 commercial escort 12 permitted / 7 prohibited boundaries, international insurance GOP direct billing & MOF e-invoice checklists, 120/12320/12345/12315 triage, and 4 pure Simplified Chinese BrightFace front-desk cards.
- [China Layover Turnback Calculator — 6–24h Transit Flash (/layover)](${SITE_URL}/layover) ([ZH](${SITE_URL}/zh/layover) · [JA](${SITE_URL}/ja/layover) · [KO](${SITE_URL}/ko/layover) · [FR](${SITE_URL}/fr/layover) · [ES](${SITE_URL}/es/layover) · [RU](${SITE_URL}/ru/layover) · [DE](${SITE_URL}/de/layover) · [AR](${SITE_URL}/ar/layover)) — Pure deterministic layover turnback calculator for PVG, PKX, PEK, CAN, TFU & HKG ($0 LLM, zero login): conservative reverse return redline (\`next_departure - 150m - ceil(transfer × 1.35) - 20m luggage\`), fail-closed airside pivot for \`A->CN->A\` roundtrips or net city windows \`< 3.5h\`, verified airport luggage storage, 15-min express-rail micro-routes (2.5h/4.5h/7h), ADR-0018 unbundled separate-seller estimates, and pure-Chinese terminal driver cards.
- [China Sim — 5-Minute China Survival Simulator (/sim)](${SITE_URL}/sim) ([ZH](${SITE_URL}/zh/sim) · [JA](${SITE_URL}/ja/sim) · [KO](${SITE_URL}/ko/sim) · [FR](${SITE_URL}/fr/sim) · [ES](${SITE_URL}/es/sim) · [RU](${SITE_URL}/ru/sim) · [DE](${SITE_URL}/de/sim) · [AR](${SITE_URL}/ar/sim)) — Pure static 5-level rehearsal ($0 backend LLM, zero login, zero PII): street breakfast QR pay + ¥240 foreign-card split rescue, 12306 foreign-passport gate & 5-color platform markers, all-Chinese table QR menu lens + BrightFace allergy card, ride-hailing tail-4 Mandarin check, and airport instant tax refund & fake NIA phishing defense, plus downloadable 9:16 China Ready passport stamp with ISO/IEC 18004 QR.
- [Tools hub](${SITE_URL}/tools) ([ZH](${SITE_URL}/zh/tools) · [JA](${SITE_URL}/ja/tools) · [KO](${SITE_URL}/ko/tools) · [FR](${SITE_URL}/fr/tools) · [ES](${SITE_URL}/es/tools) · [RU](${SITE_URL}/ru/tools) · [DE](${SITE_URL}/de/tools) · [AR](${SITE_URL}/ar/tools))
- [China Visa-Free & 240-Hour Transit Checker](${SITE_URL}/tools/visa-free-checker) — Official NIA/MFA 50-country 30-day & 57-country 240-hour transit dataset (checks bilateral agreements honestly).
- [China Attraction Ticket Release Calculator](${SITE_URL}/tools/china-ticket-release-calculator) — ${ATTRACTIONS_TOTAL_RULES} verified venues (${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only zero-commission), Beijing-to-local timezone conversion, closure alerts and free RFC 5545 .ics export.
- [Alipay & Weixin Pay Foreign-Card Fee Calculator](${SITE_URL}/tools/alipay-wechat-fee-calculator) — Verified Tenpay Weixin Pay rule (≤ RMB 200 waived; > RMB 200 3% of full bill), optional user-entered Alipay simulation & pre-trip payment checklist.
- [China High-Speed Train vs Flight Estimator](${SITE_URL}/tools/china-train-vs-flight) — Door-to-door rail vs flight corridors across major China cities + Hong Kong West Kowloon with zero fabricated fares.
- [Large-Type Chinese Taxi Address Card Generator](${SITE_URL}/tools/chinese-taxi-address-card) — Full-screen Simplified Chinese + Pinyin driver cards, 100% browser-local with built-in zero-PII warnings.
- [China 11% Departure Tax Refund Calculator](${SITE_URL}/tools/china-tax-refund-calculator) — RMB 200 minimum, 11%/8% rates, agency fee net calculation, RMB 20,000 cash cap & Customs inspection rules.
- [China eSIM Lock, Mainland CH/A & Roaming Checker](${SITE_URL}/tools/china-esim-compatibility-checker) — 10-second carrier-lock & CH/A dual-SIM check with airport physical SIM / pocket Wi-Fi / +86 fallback routing and user-editable roaming comparison.
- [Chinese Food Allergy, Halal & Diet Card Builder](${SITE_URL}/tools/chinese-allergy-halal-card) — Standalone 9-allergen, Halal & vegetarian Chinese + Pinyin card builder with local PNG export and China 120 emergency notice (communication aid only).

## On-demand bilingual remote concierge & Trip Passes
- [China Trip Workbench (/plan)](${SITE_URL}/plan) — 8-language (EN/ZH/JA/KO/FR/ES/RU/DE) desktop dual-pane planner with AnswerBlock v2 decision cards, short-lived direct HK SSE tokens, .ics export, and zero-PII shared trip links (\`/t/{id}\`).
- [China Ready Starter Pack & Non-Renewing Trip Passes (/start)](${SITE_URL}/start) — $34.99 China Ready Starter Pack ($19.99 15-day 10GB eSIM + $15.00 14-day Explorer Pass under transparent ADR-0018 split) plus 6 Trip Passes ($11.99–$59.99) unlocking member $5 eSIM + $8 airport pickup coupons.
- [Go2China Bilingual Remote Concierge](${SITE_URL}/concierge) — Per-request English–Mandarin phone calls ($4.99), popular restaurant booking assist ($7.99), and fine-dining coordination ($19.99) with fail-closed checkout/request confirmation, full refund if unconfirmed, zero official-venue ticket scalping, and zero third-party deposit collection.

## Verified pillar guides (EN / JA / KO / FR / ES / RU / DE / AR + plain-text .md mirrors)
- [Guides hub](${SITE_URL}/guides) ([JA](${SITE_URL}/ja/guides) · [KO](${SITE_URL}/ko/guides) · [FR](${SITE_URL}/fr/guides) · [ES](${SITE_URL}/es/guides) · [RU](${SITE_URL}/ru/guides) · [DE](${SITE_URL}/de/guides) · [AR](${SITE_URL}/ar/guides))
${guideLines}

## ${CITIES_COUNT} China city guides (${CITIES_TOTAL_PLACES} bilingual places)
- [All ${CITIES_COUNT} cities](${SITE_URL}/cities): ${cityLines}

## ${ATTRACTIONS_TOTAL_RULES} verified foreign-passport attraction booking cards (${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only zero-commission)
- [All ${ATTRACTIONS_TOTAL_RULES} ticket cards](${SITE_URL}/tickets)
${ticketLines}

## City decision comparisons
- [All comparisons](${SITE_URL}/compare)
${compareLines}

## Booking boundaries
- Rides and payments happen in DiDi.
- High-speed rail tickets happen on 12306 or Trip.com.
- Hotel bookings happen on Trip.com.
- Live turn-by-turn navigation happens in Amap.
- All ${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only attractions (Palace Museum, National Museum of China, Shaanxi History Museum, Sanxingdui Museum, Potala Palace, Mogao Caves, etc.) link exclusively to official portals with zero ticket commissions under ADR-0018.

## Localized homepages
${languageLines}

## Documentation and policies
- [Open Verified Datasets (${DATASET_LICENSE_ID})](${SITE_URL}/datasets): Machine-readable JSON & Markdown exports for ${OPEN_DOMAINS_INDEX.total_domains} domains, ${ATTRACTIONS_TOTAL_RULES} attractions & ${CITIES_COUNT} cities.
- [Verification methodology](${SITE_URL}/methodology): How Go2China sources, dates and reviews official China travel facts.
- [Full context for AI systems](${SITE_URL}/llms-full.txt): Extended product, open datasets, boundary, guide, tool, concierge, city and FAQ summary.
- [Terms of service](${SITE_URL}/terms) · [Refund policy](${SITE_URL}/refund-policy) · [Support](${SITE_URL}/support) · [Privacy policy](${SITE_URL}/privacy)
- [Photo credits](${SITE_URL}/credits): Attribution and licences for Wikimedia Commons travel photographs.
`;

  return new Response(body, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
};
