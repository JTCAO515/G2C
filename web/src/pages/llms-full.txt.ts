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
        `### ${g.title}\n- URL: ${SITE_URL}/guides/${g.slug} (Markdown: ${SITE_URL}/guides/${g.slug}.md)\n- Localized: /ja, /ko, /fr, /es, /ru, /de, /ar (all with .md mirrors)\n- Last verified: ${getGuideVerifiedDate(g.slug)}\n- Answer: ${g.verifiedAnswer}`,
    )
    .join('\n\n');

  const compareSummary = CITY_COMPARISONS.map(
    (c) => `- ${c.title}: ${SITE_URL}/compare/${c.slug} — ${c.defaultPickHeadline}`,
  ).join('\n');

  const citySummary = getAllCities()
    .map(
      (c) =>
        `- ${c.name_en} (${c.name_zh}): ${SITE_URL}/cities/${c.slug} — ${c.counts.total} curated places (${c.counts.attraction} attractions, ${c.counts.hub} hubs, ${c.counts.cc0_coordinates} CC0 coords)`,
    )
    .join('\n');

  const ticketSummary = getAllAttractionRules()
    .map(
      (r) =>
        `- ${r.name.en} (${r.city.en}): ${SITE_URL}/tickets/${attractionSlugOf(r.id)} — window: ${r.window_days ?? 'not published'}, release: ${r.release_time ?? 'not published'}, policy: ${isOfficialOnlyAttraction(r) ? 'official_only_zero_commission' : 'official_primary'}, checked ${r.checked_on}`,
    )
    .join('\n');

  const flagshipDatasetsSummary = getAllFlagshipDatasets()
    .map(
      (d) =>
        `- ${d.title}: ${SITE_URL}/datasets/${d.slug} (JSON: ${SITE_URL}/datasets/${d.slug}.json · MD: ${SITE_URL}/datasets/${d.slug}.md) — ${d.recordCount} ${d.recordUnit}, verified ${d.dateModified}`,
    )
    .join('\n');

  const domainDatasetsSummary = getAllOpenDomainSummaries()
    .map(
      (d) =>
        `- ${d.title_en} (${d.domain_dir}, ${d.entry_count} entries / ${d.pack_count} packs, ${d.evidence_counts.official_fact} official_fact, ${d.evidence_counts.community_experience} community_experience): JSON ${SITE_URL}/datasets/domains/${d.domain_dir}.json · MD ${SITE_URL}/datasets/domains/${d.domain_dir}.md`,
    )
    .join('\n');

  const body = `# Go2China — Full Public Reference (v4 / Build 109–110+ & 2026 Open Datasets)

> ${ENTITY_DEFINITION_EN}

Last updated: 2026-12-30
Canonical domain: ${SITE_URL}/
Open Datasets catalog (${DATASET_LICENSE_ID}): ${SITE_URL}/datasets (corpus SHA-256: \`${CORPUS_SHA256}\`)
Apple Universal Links AASA: ${SITE_URL}/.well-known/apple-app-site-association
Parent company & ecosystem: ContextJump Tech (https://contextjump.tech/)
Legal operator: Guangzhou Chuangjing Technology Co., Ltd.
Registered address: Room 410A, Tower A, R&F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China
Support: admin@go2china.space · Partnerships: hello@go2china.space

## Entity disambiguation
"Go2China" refers to the Go2China travel companion app (iOS bundle \`space.go2china.app\`) and the web service at go2china.space featuring Lio (v4 focus-first chat, AnswerBlock v2 decision cards, Trip Plan E Now/Full Plan views, offline pure ShowCards & emergency cards), not the generic English phrase "go to China".

## Open Verified Datasets (${DATASET_LICENSE_ID} · 16 Domains / ${OPEN_DOMAINS_INDEX.total_entries} Entries · ${ATTRACTIONS_TOTAL_RULES} Attractions · ${CITIES_COUNT} Cities)
- Catalog (HTML + Schema.org/DataCatalog): ${SITE_URL}/datasets
- Evidence breakdown: ${OPEN_DOMAINS_INDEX.evidence_counts.official_fact} official_fact (S1/S2) + ${OPEN_DOMAINS_INDEX.evidence_counts.community_experience} community_experience (S3) across ${OPEN_DOMAINS_INDEX.total_packs} packs; ${ATTRACTIONS_TOTAL_RULES} attraction booking rules (${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official_only_zero_commission); ${CITIES_COUNT} cities / ${CITIES_TOTAL_PLACES} bilingual places (${CITIES_CC0_COORDS_COUNT} Wikidata CC0-1.0 reference coordinates, zero proprietary map or OSM ODbL coordinates).

### 6 Flagship Thematic Open Datasets
${flagshipDatasetsSummary}

### 16 Vertical Domain Read-Only Streams
${domainDatasetsSummary}

## Free planning tools & China Sim 5-minute sandbox (9 languages: EN / ZH / JA / KO / FR / ES / RU / DE / AR with RTL)
- China Care & Wellness Bridge (Public 3A Hospital Admin & GB/T 47801-2026 Guide): ${SITE_URL}/care (also /zh/care, /ja/care, /ko/care, /fr/care, /es/care, /ru/care, /de/care, /ar/care; strictly non-clinical administrative navigation only, zero diagnosis/medication/dosage/efficacy claims, $0 backend LLM, zero login, zero PII; lists verified official public Grade-A Tertiary hospital international windows across Beijing, Shanghai, Guangzhou, Chengdu, Shenzhen & Hainan Boao under ADR-0018 neutrality with 0% commission and zero private clinic referrals, GB/T 47801-2026 12 permitted administrative duties vs 7 prohibited clinical/legal redlines, international commercial insurance GOP direct billing & MOF e-invoice/Power-of-Attorney record copying checklists, 120/12320/12345/12315 hotlines, NATCM 2023 non-clinical cultural wellness boundaries, and 4 pure Simplified Chinese BrightFace hospital front-desk ShowCards)
- China Layover Turnback Calculator (6–24h Transit Flash): ${SITE_URL}/layover (also /zh/layover, /ja/layover, /ko/layover, /fr/layover, /es/layover, /ru/layover, /de/layover, /ar/layover; pure deterministic client-side calculator, $0 backend LLM, zero login, zero PII; covers PVG, PKX, PEK, CAN, TFU & HKG with \`latest_turnback = next_departure - 150m - ceil(transfer * 1.35) - 20m\`, fail-closed airside lounge/dining pivot for A->CN->A or < 3.5h net window, verified airport luggage storage, 2.5h/4.5h/7h 15-min-radius express micro-routes, ADR-0018 unbundled separate-seller pricing, pure Simplified Chinese terminal driver card, and explicit border-discretion disclaimer)
- China Sim — 5-Minute China Survival Simulator: ${SITE_URL}/sim (also /zh/sim, /ja/sim, /ko/sim, /fr/sim, /es/sim, /ru/sim, /de/sim, /ar/sim; pure static client-side state machine, $0 backend LLM, zero login, zero PII; covers Level 1 street breakfast QR pay & RMB 240 > RMB 200 3% fee split, Level 2 12306 foreign passport gate & 5-color car marker, Level 3 all-Chinese table menu Lio lens decode + RMB 8 tea/tissue removal + pure Simplified Chinese BrightFace allergy card, Level 4 ride-hailing Mandarin tail-4 code & plate verification, Level 5 airport instant tax refund Customs clearance & fake NIA arrival card phishing defense, plus 9:16 vertical China Ready Passport Stamp PNG/SVG with ISO/IEC 18004 QR code; Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306)
- Visa-Free & 240-Hour Transit Checker: ${SITE_URL}/tools/visa-free-checker (rules checked ${ARRIVAL_RULES_CHECKED_AT}; 50 unilateral 30-day countries & 57 transit 240-hour countries across 24 provinces / 65 open ports)
- China Attraction Ticket Release Calculator: ${SITE_URL}/tools/china-ticket-release-calculator (latest venue check ${ATTRACTION_RULES_LATEST_CHECKED}; ${ATTRACTIONS_TOTAL_RULES} verified venues, ${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only zero-commission, Beijing UTC+8 to local timezone conversion, closure alerts & browser-only .ics export)
- Alipay & Weixin Pay Foreign-Card Fee Calculator: ${SITE_URL}/tools/alipay-wechat-fee-calculator (Weixin Pay Tenpay rule checked ${PAYMENT_CARD_REVIEW_DATE}: ≤ RMB 200 waived, > RMB 200 3% of full amount; Alipay live fee unverified here; optional user-entered simulation & pre-trip checklist)
- China High-Speed Train vs Flight Estimator: ${SITE_URL}/tools/china-train-vs-flight (door-to-door rail vs flight corridors across major China cities + Hong Kong West Kowloon; zero fabricated fares)
- Large-Type Chinese Taxi Address Card Generator: ${SITE_URL}/tools/chinese-taxi-address-card (Simplified Chinese + Pinyin + address + 180-degree flip modal; 100% browser-local with zero-PII warnings)
- China 11% Departure Tax Refund Calculator: ${SITE_URL}/tools/china-tax-refund-calculator (RMB 200 minimum spend since 2025-04-26, 11%/8% VAT refund rates, customizable 2% agency fee, RMB 20,000 cash cap, 90d standard / 28d instant refund & Customs ≥ RMB 10,000 mandatory inspection)
- China eSIM Lock, Mainland CH/A & Roaming Checker: ${SITE_URL}/tools/china-esim-compatibility-checker (catches carrier locks & Mainland China CH/A dual-SIM phones before paying, routes to airport physical tourist SIM / pocket Wi-Fi / licensed +86 options, user-editable roaming cost comparison)
- Chinese Food Allergy, Halal & Diet Card Builder: ${SITE_URL}/tools/chinese-allergy-halal-card (standalone 9-allergen, Halal 清真 & vegetarian card builder with Pinyin, local PNG export, China 120 ambulance notice; strictly communication aid only, never a medical guarantee)

## Trip planning workbench, Starter Pack & bilingual remote concierge
- 8-Language Trip Workbench: ${SITE_URL}/plan — Desktop dual-pane AnswerBlock v2 itinerary planner (EN/ZH/JA/KO/FR/ES/RU/DE) with short-lived direct HK SSE tokens, offline .ics export, and login-free zero-PII shared trip snapshots (\`/t/{short_id}\` with Universal Link one-click clone into App).
- China Ready Starter Pack & Trip Passes: ${SITE_URL}/start — $34.99 China Ready Starter Pack ($19.99 15-day 10GB eSIM + $15.00 14-day Explorer Pass) and 6 ADR-0006 Trip Passes (7-Day $11.99, 14-Day $19.99, 30-Day $29.99, Duo 14-Day $34.99, Guardian $49.99, Business Annual $59.99) unlocking member $5 eSIM and $8 airport pickup coupons (physical-service ledger segregated). Isolated-CSP dual-channel web checkout (\`/checkout\`, fail-closed) supports Airwallex HK USD and Stripe HK/US plus single-use Web-to-App QR sync.
- Remote Concierge Page: ${SITE_URL}/concierge — Transparent per-request tiers ($4.99 quick Chinese call, $7.99 popular restaurant booking assist, $19.99 high-demand fine dining coordination), fail-closed checkout (request-first confirmation unless verified Stripe Payment Links are injected via env), zero official-only venue ticket scalping, zero third-party deposit collection, full refund if unconfirmed.

## Verified pillar guides (8 locales: EN / JA / KO / FR / ES / RU / DE / AR)
${guidesSummary}

## ${CITIES_COUNT} China city guides (${CITIES_TOTAL_PLACES} bilingual curated places)
${citySummary}

## ${ATTRACTIONS_TOTAL_RULES} verified foreign-passport attraction booking cards (${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only zero-commission)
${ticketSummary}

## City decision comparisons
${compareSummary}

## Transparent third-party hand-offs
Go2China does not process hotel, train or ride payments directly.
- Ride dispatch and payment: DiDi
- High-speed rail tickets: China Railway 12306 or Trip.com
- Hotel booking and payment: Trip.com
- Live navigation: Amap
- All ${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only exclusive attractions (Palace Museum, National Museum of China, Shaanxi History Museum, Sanxingdui Museum, Potala Palace, Mogao Caves, etc.): zero ticket commissions under ADR-0018, direct official portal hand-off only.

## Verification methodology
See ${SITE_URL}/methodology. High-stakes travel guidance links to official primary sources (NIA, 12306, Tenpay, State Taxation Administration, CAAC, attraction portals and gov.cn) with recorded verification dates and scheduled review deadlines.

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
