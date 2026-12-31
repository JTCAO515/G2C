// Go2China Open Datasets library (CC-BY-4.0, zero external APIs, zero AMap/Baidu/OSM ODbL contamination).
// Self-contained JSON-LD builders (DataCatalog + Dataset + FAQPage + BreadcrumbList) so PR-W2
// stays 100% decoupled from web/src/data/seo.ts.
import {
  PARENT_ORG_ID,
  PARENT_ORG_NAME,
  PARENT_ORG_URL,
  SITE_URL,
  canonicalUrl,
} from '../data/seo';
import arrivalRules from '../data/facts/arrival_rules.snapshot.json';
import attractionRules from '../data/facts/attraction_booking_rules.snapshot.json';
import travelNational from '../data/facts/travel_national.snapshot.json';
import visitorVerified from '../data/facts/visitor_verified.snapshot.json';
import openDomainsIndex from '../data/facts/open_domains_index.snapshot.json';

import domainAccessibility from '../data/facts/domains/accessibility-senior-and-solo-travel.snapshot.json';
import domainAttractions from '../data/facts/domains/attractions-booking-master.snapshot.json';
import domainCare from '../data/facts/domains/care-and-wellness.snapshot.json';
import domainCommunity from '../data/facts/domains/community-and-pitfalls.snapshot.json';
import domainCorridors from '../data/facts/domains/corridors-and-decisions.snapshot.json';
import domainEvents from '../data/facts/domains/events-cruise-gba.snapshot.json';
import domainExperiences from '../data/facts/domains/experiences-nightlife-family.snapshot.json';
import domainFood from '../data/facts/domains/food-and-allergens.snapshot.json';
import domainLiving from '../data/facts/domains/living-and-expat-ops.snapshot.json';
import domainPayments from '../data/facts/domains/payments-tax-refund-and-shopping.snapshot.json';
import domainPolicies from '../data/facts/domains/policies-and-safety.snapshot.json';
import domainServices from '../data/facts/domains/services-and-channels.snapshot.json';
import domainSourcing from '../data/facts/domains/sourcing-and-trade-fairs.snapshot.json';
import domainTransit240h from '../data/facts/domains/transit-hubs-and-ports-240h.snapshot.json';
import domainTransport from '../data/facts/domains/transport.snapshot.json';
import domainWinter from '../data/facts/domains/winter-ski-and-outdoor.snapshot.json';

import {
  ATTRACTIONS_OFFICIAL_ONLY_COUNT,
  ATTRACTIONS_TOTAL_RULES,
  CITIES_CC0_COORDS_COUNT,
  CITIES_COUNT,
  CITIES_TOTAL_PLACES,
  attractionSlugOf,
  citySlugOfName,
  getAllAttractionRules,
  getAllCities,
  getAttractionsForCity,
  isOfficialOnlyAttraction,
} from './city-data';

export const DATASET_LICENSE_ID = 'CC-BY-4.0';
export const DATASET_LICENSE_URL = 'https://creativecommons.org/licenses/by/4.0/';
export const DATASET_ATTRIBUTION_URL = 'https://go2china.space/datasets';

export const FLAGSHIP_DATASET_SLUGS = [
  'china-visa-free-240h-65-ports-2026',
  'china-top-49-attractions-foreign-passport-booking',
  'china-foreign-card-payment-tax-refund-2026',
  'china-caac-3c-powerbank-rail-12306-security-2026',
  'china-public-holidays-24h-registration-2026-2027',
  'china-100-cities-bilingual-places-directory',
] as const;

export type FlagshipDatasetSlug = (typeof FLAGSHIP_DATASET_SLUGS)[number];

export interface OpenDomainSource {
  url: string;
  publisher: string;
  tier: 'S1' | 'S2' | 'S3' | string;
  excerpt: string;
}

export interface OpenDomainEntry {
  id: string;
  domain: string;
  subtopic: string;
  cities: string[];
  evidence_type: 'official_fact' | 'community_experience' | string;
  source_tier: 'S1' | 'S2' | 'S3' | string;
  confidence: string;
  checked_on: string;
  expires_on: string;
  update_cadence: string;
  title_zh: string;
  title_en: string;
  summary_zh: string;
  summary_en: string;
  applicability: {
    who: string;
    when: string;
    conditions: string[];
    limitations: string[];
  };
  actionable_steps_zh: string[];
  actionable_steps_en: string[];
  pitfalls_or_warnings: string[];
  structured_facts: Record<string, unknown>;
  sources: OpenDomainSource[];
  scope_notice?: string;
}

export interface OpenDomainSnapshot {
  schema_version: string;
  domain_dir: string;
  domain: string;
  title_en: string;
  title_zh: string;
  description_en: string;
  license: string;
  license_url: string;
  canonical_attribution: string;
  corpus_sha256: string;
  domain_sha256: string;
  pack_count: number;
  entry_count: number;
  latest_checked_on: string;
  evidence_counts: {
    official_fact: number;
    community_experience: number;
  };
  source_tier_counts: {
    S1: number;
    S2: number;
    S3: number;
  };
  scope_notice?: string;
  entries: OpenDomainEntry[];
}

export interface OpenDomainSummary {
  domain_dir: string;
  domain: string;
  title_en: string;
  title_zh: string;
  description_en: string;
  pack_count: number;
  entry_count: number;
  latest_checked_on: string;
  evidence_counts: {
    official_fact: number;
    community_experience: number;
  };
  source_tier_counts: {
    S1: number;
    S2: number;
    S3: number;
  };
  domain_sha256: string;
  scope_notice?: string;
}

const DOMAIN_SNAPSHOT_MAP: Record<string, OpenDomainSnapshot> = {
  'accessibility-senior-and-solo-travel': domainAccessibility as OpenDomainSnapshot,
  'attractions-booking-master': domainAttractions as OpenDomainSnapshot,
  'care-and-wellness': domainCare as OpenDomainSnapshot,
  'community-and-pitfalls': domainCommunity as OpenDomainSnapshot,
  'corridors-and-decisions': domainCorridors as OpenDomainSnapshot,
  'events-cruise-gba': domainEvents as OpenDomainSnapshot,
  'experiences-nightlife-family': domainExperiences as OpenDomainSnapshot,
  'food-and-allergens': domainFood as OpenDomainSnapshot,
  'living-and-expat-ops': domainLiving as OpenDomainSnapshot,
  'payments-tax-refund-and-shopping': domainPayments as OpenDomainSnapshot,
  'policies-and-safety': domainPolicies as OpenDomainSnapshot,
  'services-and-channels': domainServices as OpenDomainSnapshot,
  'sourcing-and-trade-fairs': domainSourcing as OpenDomainSnapshot,
  'transit-hubs-and-ports-240h': domainTransit240h as OpenDomainSnapshot,
  'transport': domainTransport as OpenDomainSnapshot,
  'winter-ski-and-outdoor': domainWinter as OpenDomainSnapshot,
};

export const OPEN_DOMAINS_INDEX = openDomainsIndex;
export const OPEN_DOMAIN_SLUGS = openDomainsIndex.domains.map((d) => d.domain_dir);
export const CORPUS_SHA256 = openDomainsIndex.corpus_sha256;

export function getAllOpenDomainSummaries(): OpenDomainSummary[] {
  return openDomainsIndex.domains as OpenDomainSummary[];
}

export function getOpenDomain(slug: string): OpenDomainSnapshot {
  const found = DOMAIN_SNAPSHOT_MAP[slug];
  if (!found) {
    throw new Error(`Unknown open domain slug: ${slug}`);
  }
  return found;
}

function latestIsoDate(dates: Array<string | null | undefined>, fallback = '2026-12-30'): string {
  const valid = dates.filter((d): d is string => Boolean(d && /^\d{4}-\d{2}-\d{2}$/.test(d)));
  if (!valid.length) return fallback;
  return valid.sort().at(-1) as string;
}

function dedupeHttpsUrls(urls: Array<string | null | undefined>): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of urls) {
    if (typeof raw !== 'string' || !raw.startsWith('https://')) continue;
    if (!seen.has(raw)) {
      seen.add(raw);
      out.push(raw);
    }
  }
  return out;
}

function countEvidence(entries: OpenDomainEntry[]) {
  const counts = { official_fact: 0, community_experience: 0 };
  for (const e of entries) {
    if (e.evidence_type === 'official_fact') counts.official_fact += 1;
    else if (e.evidence_type === 'community_experience') counts.community_experience += 1;
  }
  return counts;
}

function collectSources(entries: OpenDomainEntry[], extraUrls: string[] = []): string[] {
  return dedupeHttpsUrls([
    ...extraUrls,
    ...entries.flatMap((e) => e.sources.map((s) => s.url)),
  ]);
}

function filterEntriesByPrefix(domainSlug: string, prefixes: string[]): OpenDomainEntry[] {
  const dom = getOpenDomain(domainSlug);
  return dom.entries.filter((e) => prefixes.some((p) => e.id.startsWith(p)));
}

export interface FlagshipTableSpec {
  heading: string;
  headers: string[];
  rows: string[][];
}

export interface FlagshipRelatedLink {
  label: string;
  href: string;
  primary?: boolean;
}

export interface FlagshipDatasetMeta {
  slug: FlagshipDatasetSlug;
  title: string;
  titleZh: string;
  seoTitle: string;
  seoDescription: string;
  answerFirst: string;
  category: string;
  dateModified: string;
  recordCount: number;
  recordUnit: string;
  evidenceCounts: {
    official_fact: number;
    community_experience: number;
  };
  officialSources: string[];
  scopeNotice?: string;
  relatedLinks: FlagshipRelatedLink[];
  tables: FlagshipTableSpec[];
  faqs: Array<{ q: string; a: string }>;
  jsonPayload: Record<string, unknown>;
}

function buildVisa240hDataset(): FlagshipDatasetMeta {
  const transitPolicyEntries = filterEntriesByPrefix('transit-hubs-and-ports-240h', [
    'transit240h.policy.',
  ]);
  const safetyVisaEntries = filterEntriesByPrefix('policies-and-safety', [
    'policies_safety.visa.',
  ]).filter((e) => !e.id.includes('accommodation-registration'));

  const entries = [...transitPolicyEntries, ...safetyVisaEntries];
  const unilateralCountries = arrivalRules.countries.filter((c) =>
    c.policies.some((p) => p.includes('visa-free')),
  );
  const transit240Countries = arrivalRules.countries.filter((c) =>
    c.policies.includes('transit-240h'),
  );
  const policySources = [
    ...arrivalRules.official_fallback.map((f) => f.url),
    ...arrivalRules.policies.flatMap((p) => (p.sources || []).map((s) => s.url)),
  ];
  const officialSources = collectSources(entries, policySources);
  const dateModified = latestIsoDate([
    arrivalRules.checked_at,
    ...entries.map((e) => e.checked_on),
  ]);
  const evCounts = countEvidence(entries);

  const policyRows = arrivalRules.policies.map((p) => [
    p.id,
    p.kind === 'transit' ? '240 hours (10 days)' : `${p.max_stay_days} days`,
    p.valid_from || 'Active',
    p.valid_until || 'No fixed end date',
    p.summary.en,
  ]);

  const entryRows = entries.slice(0, 16).map((e) => [
    e.title_en,
    e.evidence_type === 'official_fact' ? `Official (${e.source_tier})` : `Community (${e.source_tier})`,
    e.checked_on,
    e.summary_en,
  ]);

  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-visa-free-240h-65-ports-2026',
    title: 'China 240-Hour Visa-Free Transit (57 Countries / 65 Ports) & 50-Country 30-Day Unilateral Visa-Free Dataset (2026)',
    title_zh: '中国 240 小时过境免签（57 国 / 65 口岸）与 50 国 30 天单方面免签开放数据集（2026）',
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-visa-free-240h-65-ports-2026'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    evidence_counts: {
      official_fact: evCounts.official_fact + arrivalRules.policies.length,
      community_experience: evCounts.community_experience,
    },
    scope_notice:
      'Informational reference compiled from NIA and MFA official notices — border entry permission is always at the sole discretion of China Immigration Inspection officers.',
    summary_stats: {
      unilateral_30d_countries: unilateralCountries.length,
      transit_240h_countries: transit240Countries.length,
      open_ports_count: 65,
      provinces_count: 24,
      city_restricted_provinces_count: 6,
      policy_entries_count: entries.length,
    },
    official_sources: officialSources,
    arrival_policies: arrivalRules.policies,
    countries: arrivalRules.countries,
    domain_entries: entries,
  };

  return {
    slug: 'china-visa-free-240h-65-ports-2026',
    title: 'China 240-Hour Visa-Free Transit (65 Ports) & 50-Country 30-Day Visa-Free Dataset (2026)',
    titleZh: '中国 240 小时过境免签（65 口岸）与 50 国 30 天免签数据集',
    seoTitle: 'China 240h Visa-Free Transit & 65 Ports Open Dataset (2026) — Go2China',
    seoDescription:
      'CC-BY-4.0 structured dataset of China’s 57-country 240-hour visa-free transit (24 provinces, 65 open ports, 6 city-restricted provinces) and 50-country 30-day unilateral visa-free policy through 2028-12-31.',
    answerFirst: `Verified CC-BY-4.0 dataset covering China’s ${transit240Countries.length}-country 240-hour visa-free transit policy across 24 provinces and 65 open ports (including 6 city-restricted provinces and the A→CN→B third-region rule) plus the ${unilateralCountries.length}-country 30-day unilateral visa-free policy (49 countries extended through 2028-12-31 + Brunei).`,
    category: 'Entry & Transit Policy',
    dateModified,
    recordCount: arrivalRules.countries.length + entries.length,
    recordUnit: 'country & policy records',
    evidenceCounts: {
      official_fact: evCounts.official_fact + arrivalRules.policies.length,
      community_experience: evCounts.community_experience,
    },
    officialSources,
    scopeNotice:
      'Informational reference compiled from official NIA and MFA notices — not legal advice. Final admission is always decided by China Immigration Inspection officers at the port of entry (24/7 hotline: 12367).',
    relatedLinks: [
      { label: 'Open 240h Visa-Free Checker tool', href: '/tools/visa-free-checker', primary: true },
      { label: '6–24h Layover Turnback Calculator', href: '/layover' },
      { label: 'Read 240h Transit Guide', href: '/guides/china-visa-free-240-hour-transit' },
      { label: 'Starter Pack & Trip Passes', href: '/start' },
    ],
    tables: [
      {
        heading: 'Core verified visa-free & transit policies (NIA / MFA)',
        headers: ['Policy ID', 'Max stay', 'Effective from', 'Valid until', 'Verified summary'],
        rows: policyRows,
      },
      {
        heading: 'Verified 240h ports, third-region & entry matrix entries',
        headers: ['Rule / topic', 'Evidence', 'Checked on', 'Summary'],
        rows: entryRows,
      },
    ],
    faqs: [
      {
        q: 'How many countries and ports are covered in Go2China’s 2026 240-hour transit dataset?',
        a: `The dataset tracks ${transit240Countries.length} eligible nationalities for 240-hour (10-day) visa-free transit across 65 open ports in 24 provinces (18 province-wide and 6 city-restricted provinces), plus ${unilateralCountries.length} countries eligible for 30-day unilateral visa-free entry.`,
      },
      {
        q: 'Do Hong Kong, Macau and Taiwan count as a third region for A→CN→B transit?',
        a: 'Yes. Under official NIA rules, Hong Kong SAR, Macao SAR and Taiwan count as separate third countries/regions for 240-hour transit routing, whereas A→Mainland China→A round-trips (such as US→Shanghai→US or HK→Shanghai→HK) do not qualify.',
      },
      {
        q: 'What license applies to this dataset?',
        a: 'CC-BY-4.0 (Creative Commons Attribution 4.0 International). Download either JSON or Markdown freely with attribution to Go2China (https://go2china.space/datasets).',
      },
    ],
    jsonPayload,
  };
}

function buildTop49AttractionsDataset(): FlagshipDatasetMeta {
  const rules = getAllAttractionRules();
  const domainBook = getOpenDomain('attractions-booking-master');
  const officialSources = dedupeHttpsUrls([
    ...rules.flatMap((r) => [r.official_channel.url, ...r.sources]),
  ]);
  const dateModified = latestIsoDate(rules.map((r) => r.checked_on));

  const tableRows = rules.map((r) => [
    r.name.en,
    r.city.en,
    r.window_days !== null ? `${r.window_days} days` : 'Not published',
    r.release_time || 'Not published',
    Array.isArray(r.closed_weekdays)
      ? r.closed_weekdays.length
        ? r.closed_weekdays.map((d) => d[0].toUpperCase() + d.slice(1)).join(', ')
        : 'No regular closure'
      : 'Check official notice',
    isOfficialOnlyAttraction(r) ? 'Official only (0% commission)' : 'Official primary',
    r.checked_on,
  ]);

  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-top-49-attractions-foreign-passport-booking',
    title: 'China Top 49 Attractions Foreign-Passport Booking Rules Dataset (2026)',
    title_zh: '中国 Top 49 景区外籍护照预约放票与闭馆规则开放数据集（2026）',
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-top-49-attractions-foreign-passport-booking'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    evidence_counts: {
      official_fact: rules.length,
      community_experience: 0,
    },
    adr_0018_policy:
      'All 30 official-only venues carry commercial_policy = official_only_zero_commission with zero affiliate links, zero ticket-scalping proxies, and zero fabricated prices.',
    summary_stats: {
      total_attractions: ATTRACTIONS_TOTAL_RULES,
      official_only_zero_commission: ATTRACTIONS_OFFICIAL_ONLY_COUNT,
      official_primary_optional_partner: ATTRACTIONS_TOTAL_RULES - ATTRACTIONS_OFFICIAL_ONLY_COUNT,
      companion_domain_entries: domainBook.entry_count,
    },
    official_sources: officialSources,
    attractions: rules.map((r) => ({
      ...r,
      ticket_card_url: canonicalUrl(`/tickets/${attractionSlugOf(r.id)}`),
      city_guide_url: canonicalUrl(`/cities/${citySlugOfName(r.city.en)}`),
    })),
  };

  return {
    slug: 'china-top-49-attractions-foreign-passport-booking',
    title: 'China Top 49 Attractions Foreign-Passport Booking Rules Dataset',
    titleZh: '中国 Top 49 景区外籍护照预约放票与闭馆规则数据集',
    seoTitle: 'Top 49 China Attractions Passport Booking Open Dataset — Go2China',
    seoDescription:
      'CC-BY-4.0 dataset of 49 major China attractions (Forbidden City, Terracotta Warriors, Sanxingdui, Jiuzhaigou, Potala Palace, Mogao Caves): Beijing drop times, closures & 30 official-only zero-commission portals.',
    answerFirst: `Verified CC-BY-4.0 booking rulebook for ${ATTRACTIONS_TOTAL_RULES} flagship Chinese museums, UNESCO sites and parks — including ${ATTRACTIONS_OFFICIAL_ONLY_COUNT} official-only venues locked to zero commissions under ADR-0018 (Palace Museum, National Museum of China, Shaanxi History Museum, Sanxingdui, Potala Palace, Mogao Caves, Lingyin Temple and more). Zero ticket prices are fabricated.`,
    category: 'Attraction Booking Rules',
    dateModified,
    recordCount: rules.length,
    recordUnit: 'verified attraction booking rules',
    evidenceCounts: {
      official_fact: rules.length,
      community_experience: 0,
    },
    officialSources,
    scopeNotice:
      'ADR-0018 neutrality lock: 30 official-only venues (commercial_policy = official_only_zero_commission) link exclusively to their own official booking channels with zero affiliate commissions or proxy scalping. Live ticket prices are intentionally omitted — confirm directly on official portals.',
    relatedLinks: [
      { label: 'Browse all 49 ticket booking cards', href: '/tickets', primary: true },
      { label: 'Ticket Release Countdown & .ics Tool', href: '/tools/china-ticket-release-calculator' },
      { label: 'Attraction Booking Guide', href: '/guides/book-china-attractions-foreign-passport' },
      { label: 'Bilingual Remote Concierge', href: '/concierge' },
    ],
    tables: [
      {
        heading: 'All 49 verified foreign-passport attraction booking rules',
        headers: ['Attraction', 'City', 'Window', 'Release (CST)', 'Closed', 'Commercial policy', 'Checked'],
        rows: tableRows,
      },
    ],
    faqs: [
      {
        q: 'Why are 30 attractions marked "Official only (0% commission)"?',
        a: 'Under Go2China’s ADR-0018 policy, state museums and restricted national landmarks (such as The Palace Museum, National Museum of China, Shaanxi History Museum, Sanxingdui Museum, Potala Palace and Mogao Caves) sell tickets exclusively through official channels. Go2China publishes direct official links with zero affiliate links and zero commissions.',
      },
      {
        q: 'Does this dataset include live ticket prices?',
        a: 'No. Go2China never guesses or scrapes unverified third-party prices. Confirm live admission fees directly on the linked official portal.',
      },
      {
        q: 'How are release times specified?',
        a: 'All release hours are in Beijing time (China Standard Time, UTC+8, no daylight saving time). Use the interactive Ticket Release Calculator to convert to your local timezone and export a free .ics alert.',
      },
    ],
    jsonPayload,
  };
}

function buildPaymentTaxRefundDataset(): FlagshipDatasetMeta {
  const paymentEntries = filterEntriesByPrefix('payments-tax-refund-and-shopping', [
    'payments.',
    'taxrefund.',
  ]);
  const customsTaxEntries = filterEntriesByPrefix('policies-and-safety', [
    'policies_safety.customs.departure-tax-refund',
    'policies_safety.customs.cash-currency',
  ]);
  const entries = [...paymentEntries, ...customsTaxEntries];
  const visitorPay = visitorVerified.entries.filter((e) =>
    [
      'visitor.mainland.payment-options',
      'visitor.mainland.mobile-pay-foreign-card',
      'visitor.mainland.currency-exchange',
    ].includes(e.id),
  );
  const travelTax = travelNational.entries.filter((e) => e.id === 'travel.departure-tax-refund');

  const officialSources = collectSources(entries, [
    ...visitorPay.flatMap((v) => v.source_urls || []),
    ...travelTax.flatMap((t) => t.source_urls || []),
  ]);
  const dateModified = latestIsoDate([
    ...entries.map((e) => e.checked_on),
    ...visitorPay.map((v) => v.checked_on),
  ]);
  const evCounts = countEvidence(entries);

  const keyFactsRows = [
    ['Weixin Pay (Tenpay) foreign card fee', '≤ RMB 200 waived; > RMB 200 charged 3% of full bill', 'Official (S1)', 'Confirm Alipay live fee directly at checkout'],
    ['Departure VAT tax refund minimum', 'RMB 200 same-day spend per registered shop (since 2025-04-26)', 'Official (S1)', 'Stay ≤ 183 consecutive days in mainland China'],
    ['Statutory VAT refund rates', '11% (standard 13% VAT goods) / 8% (9% VAT goods)', 'Official (S1)', 'Minus ~2% agency handling fee (~9% / ~6% net)'],
    ['Cash refund cap & Customs check', 'RMB 20,000 cash cap; ≥ RMB 10,000 mandatory Customs inspection', 'Official (S1)', 'Paperless tiered spot checks since 2026-07-01; inspect before checking bags'],
    ['Refund-upon-purchase (Instant Refund)', '28-day departure deadline from purchase date', 'Official (S1)', 'Credit card pre-authorization clawback if Customs verification missed'],
  ];

  const entryRows = entries.slice(0, 18).map((e) => [
    e.title_en,
    e.evidence_type === 'official_fact' ? `Official (${e.source_tier})` : `Community (${e.source_tier})`,
    e.checked_on,
    e.summary_en,
  ]);

  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-foreign-card-payment-tax-refund-2026',
    title: 'China Foreign-Card Mobile Payment & 11% Departure Tax Refund Dataset (2026)',
    title_zh: '中国外卡移动支付与 11% 离境退税开放数据集（2026）',
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-foreign-card-payment-tax-refund-2026'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    evidence_counts: evCounts,
    official_sources: officialSources,
    verified_visitor_rules: visitorPay,
    national_tax_refund_rule: travelTax,
    domain_entries: entries,
  };

  return {
    slug: 'china-foreign-card-payment-tax-refund-2026',
    title: 'China Foreign-Card Mobile Payment & 11% Departure Tax Refund Dataset (2026)',
    titleZh: '中国外卡移动支付与 11% 离境退税数据集（2026）',
    seoTitle: 'China Foreign Card Payment & 11% Tax Refund Open Dataset (2026) — Go2China',
    seoDescription:
      'CC-BY-4.0 verified dataset covering Weixin Pay Tenpay RMB 200 / 3% foreign-card rules, Alipay foreign cards, PBOC inbound payment rules, 11%/8% departure VAT refund, RMB 20,000 cash cap & 28-day instant refund.',
    answerFirst:
      'Verified CC-BY-4.0 dataset of China’s foreign-card payment and departure tax refund rules: Tenpay Weixin Pay waives fees ≤ RMB 200 and charges 3% above RMB 200; China departure tax refund starts at RMB 200 same-day spend (11%/8% statutory rates minus ~2% agency fee, RMB 20,000 cash cap, 28-day instant refund deadline, and mandatory Customs inspection ≥ RMB 10,000 under 2026-07-01 paperless rules).',
    category: 'Payments & Tax Refund',
    dateModified,
    recordCount: entries.length + visitorPay.length,
    recordUnit: 'verified payment & tax refund records',
    evidenceCounts: evCounts,
    officialSources,
    relatedLinks: [
      { label: 'Alipay & Weixin Pay Fee Calculator', href: '/tools/alipay-wechat-fee-calculator', primary: true },
      { label: '11% Departure Tax Refund Calculator', href: '/tools/china-tax-refund-calculator' },
      { label: 'Alipay & Weixin Pay Guide', href: '/guides/alipay-wechat-pay-china' },
      { label: 'China Sim Survival Sandbox', href: '/sim' },
    ],
    tables: [
      {
        heading: 'Key verified payment & departure tax refund thresholds (2026)',
        headers: ['Rule', 'Verified threshold / rate', 'Evidence', 'Key condition'],
        rows: keyFactsRows,
      },
      {
        heading: 'Detailed payment & departure tax refund entries',
        headers: ['Topic', 'Evidence', 'Checked on', 'Summary'],
        rows: entryRows,
      },
    ],
    faqs: [
      {
        q: 'How does the RMB 200 foreign-card fee threshold work on Weixin Pay?',
        a: 'Per Tenpay’s verified notice, single transactions of RMB 200 or less waive the international card fee, while single transactions above RMB 200 incur a 3% fee calculated on the entire transaction amount (not just the portion above RMB 200).',
      },
      {
        q: 'What changed with China departure tax refund in 2025–2026?',
        a: 'The minimum same-day spend per shop dropped from RMB 500 to RMB 200 (effective 2025-04-26), the cash refund cap rose to RMB 20,000, nationwide Refund-upon-Purchase carries a 28-day departure window with credit card pre-authorization, and paperless tiered Customs inspection (mandatory ≥ RMB 10,000) took effect on 2026-07-01.',
      },
    ],
    jsonPayload,
  };
}

function buildCaac3cRail12306Dataset(): FlagshipDatasetMeta {
  const caacEntries = filterEntriesByPrefix('policies-and-safety', [
    'policies_safety.aviation.',
    'policies_safety.rail.',
  ]);
  const railNational = travelNational.entries.filter((e) =>
    ['travel.rail-luggage', 'travel.xwk-co-location'].includes(e.id),
  );
  const officialSources = collectSources(caacEntries, [
    ...railNational.flatMap((r) => r.source_urls || []),
  ]);
  const dateModified = latestIsoDate([
    ...caacEntries.map((e) => e.checked_on),
    ...railNational.map((r) => r.checked_on),
  ]);
  const evCounts = countEvidence(caacEntries);

  const matrixRows = [
    ['Power bank 3C (CCC) mark', 'Mandatory clear 3C logo on China domestic flights (since 2025-06-28); CE/FCC/UL do not replace 3C', 'Not required on HSR (energy cap ≤ 100Wh)', 'Official (S1)'],
    ['Power bank Wh energy limit', '≤ 100Wh carry-on; 100–160Wh max 2 with airline approval; > 160Wh banned; never checked', 'Single power bank ≤ 100Wh; unlabeled banned', 'Official (S1)'],
    ['Lighters & matches', 'Strictly prohibited in both carry-on and checked baggage', 'Up to 2 ordinary lighters; smoking & e-cigarettes strictly banned onboard', 'Official (S1)'],
    ['Carry-on baggage / liquids', 'Domestic flights: cosmetics ≤ 100ml per item; airline cabin size limits', 'Free carry-on: 20 kg adult (10 kg child), 130 cm L+W+H on HSR; aerosols ≤ 150ml', 'Official (S1)'],
    ['12306 ticket release & refunds', 'N/A (airlines set own fare rules)', '15-day advance booking; refunds: 0% (≥8d) / 5% (48h–8d) / 10% (24–48h) / 20% (<24h)', 'Official (S1)'],
  ];

  const entryRows = caacEntries.map((e) => [
    e.title_en,
    e.evidence_type === 'official_fact' ? `Official (${e.source_tier})` : `Community (${e.source_tier})`,
    e.checked_on,
    e.summary_en,
  ]);

  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-caac-3c-powerbank-rail-12306-security-2026',
    title: 'China CAAC 3C Power Bank, Aviation Security & 12306 High-Speed Rail Rules Dataset (2026)',
    title_zh: '中国民航 CAAC 3C 充电宝安检与 12306 高铁规则开放数据集（2026）',
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-caac-3c-powerbank-rail-12306-security-2026'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    evidence_counts: evCounts,
    official_sources: officialSources,
    national_rail_rules: railNational,
    domain_entries: caacEntries,
  };

  return {
    slug: 'china-caac-3c-powerbank-rail-12306-security-2026',
    title: 'China CAAC 3C Power Bank, Aviation & 12306 Rail Security Dataset (2026)',
    titleZh: '中国民航 3C 充电宝安检与 12306 高铁规则数据集（2026）',
    seoTitle: 'China CAAC 3C Power Bank & 12306 Rail Open Dataset (2026) — Go2China',
    seoDescription:
      'CC-BY-4.0 verified dataset covering China’s 2025-06-28 CAAC mandatory 3C (CCC) domestic flight power bank ban, 100Wh/160Wh limits, 12306 15-day release window, 0/5/10/20% refund tiers & 20kg/130cm baggage caps.',
    answerFirst:
      'Verified CC-BY-4.0 dataset comparing China domestic aviation security and 12306 high-speed rail rules: CAAC’s 2025-06-28 order bans uncertified or recalled non-3C (CCC) power banks on mainland domestic flights (CE/FCC/UL are not accepted substitutes), while 12306 opens tickets 15 days ahead with 0%/5%/10%/20% refund tiers, 20 kg / 130 cm HSR luggage limits and 100Wh power bank caps.',
    category: 'Aviation & Rail Security',
    dateModified,
    recordCount: caacEntries.length + railNational.length,
    recordUnit: 'verified CAAC & 12306 rule records',
    evidenceCounts: evCounts,
    officialSources,
    relatedLinks: [
      { label: 'Train vs Flight Door-to-Door Estimator', href: '/tools/china-train-vs-flight', primary: true },
      { label: '12306 High-Speed Rail Guide', href: '/guides/china-high-speed-train-12306' },
      { label: 'All Free Planning Tools', href: '/tools' },
      { label: 'Starter Pack & Trip Passes', href: '/start' },
    ],
    tables: [
      {
        heading: 'China domestic flight (CAAC) vs high-speed rail (12306 / NRA) comparison',
        headers: ['Item / Rule', 'Domestic flights (CAAC)', 'High-speed rail (12306 / NRA)', 'Evidence'],
        rows: matrixRows,
      },
      {
        heading: 'All verified CAAC aviation & 12306 rail entries',
        headers: ['Rule / topic', 'Evidence', 'Checked on', 'Summary'],
        rows: entryRows,
      },
    ],
    faqs: [
      {
        q: 'Does a CE, FCC, UL or PSE logo satisfy China’s CAAC 3C power bank rule?',
        a: 'No. Since 2025-06-28, CAAC requires a clear, intact China Compulsory Certification (CCC / 3C) mark and non-recalled model status for power banks carried on Chinese domestic flights.',
      },
      {
        q: 'What are the 12306 refund fee tiers and carry-on luggage limits?',
        a: 'Mainland 12306 refund fees are 0% at ≥ 8 days before departure, 5% at 48 hours–8 days, 10% at 24–48 hours, and 20% within 24 hours. Adult free carry-on limit is 20 kg and 130 cm combined L+W+H on high-speed trains.',
      },
    ],
    jsonPayload,
  };
}

function buildHolidays24hRegistrationDataset(): FlagshipDatasetMeta {
  const holidayEntries = filterEntriesByPrefix('corridors-and-decisions', [
    'holidays-crowds-and-weather-calendar.holidays.',
    'seasonal.crowd.',
    'seasonal.hazard.',
    'seasonal.calendar.spring-mar-may',
  ]);
  const living24h = filterEntriesByPrefix('living-and-expat-ops', [
    'living.permits.accommodation-registration-24h',
    'living.permits.online-registration-',
  ]);
  const policy24h = filterEntriesByPrefix('policies-and-safety', [
    'policies_safety.visa.accommodation-registration-24h',
  ]);
  const service24h = filterEntriesByPrefix('services-and-channels', [
    'services_channels.expat.24h-police-residence-registration',
    'services_channels.expat.online-accommodation-registration',
    'services_channels.expat.landlord-registration-document',
  ]);
  const visitorReg = visitorVerified.entries.filter(
    (e) => e.id === 'visitor.mainland.accommodation-registration',
  );

  const entries = [...holidayEntries, ...policy24h, ...living24h, ...service24h];
  const officialSources = collectSources(entries, [
    ...visitorReg.flatMap((v) => v.source_urls || []),
  ]);
  const dateModified = latestIsoDate([
    ...entries.map((e) => e.checked_on),
    ...visitorReg.map((v) => v.checked_on),
  ]);
  const evCounts = countEvidence(entries);

  // Every date row below is 100% traced to synced KB entries in corridors-and-decisions.
  const holidaySchedule2026 = [
    {
      name_en: 'Spring Festival',
      name_zh: '春节',
      start: '2026-02-15',
      end: '2026-02-23',
      makeup_workdays: ['2026-02-14', '2026-02-28'],
      source_entry_id: 'seasonal.crowd.chunyun-spring-festival',
    },
    {
      name_en: 'Qingming Festival',
      name_zh: '清明节',
      start: '2026-04-04',
      end: '2026-04-06',
      makeup_workdays: [],
      source_entry_id: 'seasonal.calendar.spring-mar-may',
    },
    {
      name_en: 'May Day / Labor Day',
      name_zh: '劳动节',
      start: '2026-05-01',
      end: '2026-05-05',
      makeup_workdays: ['2026-05-09'],
      source_entry_id: 'seasonal.crowd.may-day-golden-week',
    },
    {
      name_en: 'National Day Golden Week',
      name_zh: '国庆节',
      start: '2026-10-01',
      end: '2026-10-07',
      makeup_workdays: ['2026-09-20', '2026-10-10'],
      source_entry_id: 'seasonal.crowd.national-day-golden-week',
    },
  ];

  const holidaySchedule2027 = [
    {
      name_en: "New Year's Day",
      name_zh: '元旦',
      start: '2027-01-01',
      end: '2027-01-03',
      makeup_workdays: [],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.new-year-2027',
    },
    {
      name_en: 'Spring Festival',
      name_zh: '春节',
      start: '2027-02-05',
      end: '2027-02-13',
      makeup_workdays: ['2027-01-31', '2027-02-14'],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.spring-2027',
    },
    {
      name_en: 'Qingming Festival',
      name_zh: '清明节',
      start: '2027-04-03',
      end: '2027-04-05',
      makeup_workdays: [],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.qingming-2027',
    },
    {
      name_en: 'May Day / Labor Day',
      name_zh: '劳动节',
      start: '2027-05-01',
      end: '2027-05-05',
      makeup_workdays: ['2027-05-08'],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.labor-2027',
    },
    {
      name_en: 'Dragon Boat Festival',
      name_zh: '端午节',
      start: '2027-06-09',
      end: '2027-06-09',
      makeup_workdays: [],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.dragon-2027',
    },
    {
      name_en: 'Mid-Autumn Festival',
      name_zh: '中秋节',
      start: '2027-09-15',
      end: '2027-09-15',
      makeup_workdays: [],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.midautumn-2027',
    },
    {
      name_en: 'National Day Golden Week',
      name_zh: '国庆节',
      start: '2027-10-01',
      end: '2027-10-07',
      makeup_workdays: ['2027-09-26', '2027-10-09'],
      source_entry_id: 'holidays-crowds-and-weather-calendar.holidays.national-2027',
    },
  ];

  const holidayRows = [
    ["New Year's Day (元旦)", 'Check 2026 State Council circular', '2027-01-01 to 2027-01-03', 'Moderate (rail timetable change)'],
    ['Spring Festival (春节)', '2026-02-15 to 2026-02-23 (makeup: 02-14, 02-28)', '2027-02-05 to 2027-02-13 (makeup: 01-31, 02-14)', 'Extreme (Chunyun 40-day rush)'],
    ['Qingming Festival (清明节)', '2026-04-04 to 2026-04-06', '2027-04-03 to 2027-04-05', 'High (short regional peak)'],
    ['May Day / Labor Day (劳动节)', '2026-05-01 to 2026-05-05 (makeup: 05-09)', '2027-05-01 to 2027-05-05 (makeup: 05-08)', 'Extreme (5-day Golden Week)'],
    ['Dragon Boat Festival (端午节)', 'Check 2026 State Council circular', '2027-06-09 (1-day midweek break)', 'Moderate (not a long weekend in 2027)'],
    ['Mid-Autumn Festival (中秋节)', 'Check 2026 State Council circular', '2027-09-15 (separate from National Day)', 'Moderate'],
    ['National Day Golden Week (国庆节)', '2026-10-01 to 2026-10-07 (makeup: 09-20, 10-10)', '2027-10-01 to 2027-10-07 (makeup: 09-26, 10-09)', 'Extreme (highest attraction & rail load)'],
  ];

  const regRows = [
    ['Licensed hotels', 'Hotel front desk registers automatically via police network upon passport check-in', 'Article 39 (Exit & Entry Law)'],
    ['Friends, family, private rentals & homestays', 'Mandatory self/host registration within 24 hours of arrival at local police station or official online portal', 'Article 39 & Article 76 (warning + up to RMB 2,000 fine)'],
    ['Official online portals', 'NIA 12367 / s.nia.gov.cn (national), Beijing PSB online portal, Shanghai Suishenban, Guangdong/Zhejiang/Chengdu official portals', 'Free official government channels only'],
  ];

  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-public-holidays-24h-registration-2026-2027',
    title: 'China Public Holidays, Make-Up Workdays & 24-Hour Accommodation Registration Dataset (2026–2027)',
    title_zh: '中国 2026–2027 法定节假日调休与 24 小时住宿登记开放数据集',
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-public-holidays-24h-registration-2026-2027'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    evidence_counts: evCounts,
    scope_notice:
      'Informational reference compiled from State Council holiday notices and Exit and Entry Administration Law Articles 39 & 76 — not formal legal advice. Only dates backed by synced corpus entries are listed; verify full annual circulars on gov.cn or call NIA 12367.',
    official_sources: officialSources,
    statutory_holiday_schedule: {
      '2026': holidaySchedule2026,
      '2027': holidaySchedule2027,
    },
    verified_visitor_registration: visitorReg,
    domain_entries: entries,
  };

  return {
    slug: 'china-public-holidays-24h-registration-2026-2027',
    title: 'China Public Holidays (2026–2027) & 24-Hour Accommodation Registration Dataset',
    titleZh: '中国 2026–2027 法定节假日与 24 小时住宿登记数据集',
    seoTitle: 'China 2026–2027 Public Holidays & 24h Registration Open Dataset — Go2China',
    seoDescription:
      'CC-BY-4.0 dataset of official 2026–2027 China public holidays, make-up workdays, crowd/climate hazards and Exit & Entry Law Article 39/76 24-hour foreign accommodation registration rules & portals.',
    answerFirst:
      'Verified CC-BY-4.0 dataset pairing source-backed 2026–2027 Chinese public holidays and make-up workdays (all 7 statutory 2027 holidays including Dragon Boat 2027-06-09 plus 2026 Spring Festival, Qingming, May Day and National Day Golden Week) with Exit and Entry Administration Law Articles 39 & 76 mandatory 24-hour accommodation registration rules and free official online portals (NIA 12367, Beijing, Shanghai, Guangdong, Zhejiang & Chengdu).',
    category: 'Calendar & Stay Compliance',
    dateModified,
    recordCount: entries.length + holidaySchedule2026.length + holidaySchedule2027.length,
    recordUnit: 'holiday & 24h registration records',
    evidenceCounts: evCounts,
    officialSources,
    scopeNotice:
      'Informational reference compiled from official government announcements — not formal legal advice. Confirm local police filing portals directly or contact NIA hotline 12367.',
    relatedLinks: [
      { label: 'Emergency Numbers & Embassies Guide', href: '/guides/china-emergency-numbers-embassies', primary: true },
      { label: 'All Free Planning Tools', href: '/tools' },
      { label: 'Verification Methodology', href: '/methodology' },
      { label: 'Starter Pack & Trip Passes', href: '/start' },
    ],
    tables: [
      {
        heading: 'Official 2026–2027 China public holidays & make-up workdays',
        headers: ['Holiday', '2026 dates (State Council)', '2027 dates (State Council)', 'Crowd risk'],
        rows: holidayRows,
      },
      {
        heading: '24-hour foreign accommodation registration (Articles 39 & 76)',
        headers: ['Stay type', 'Verified compliance requirement', 'Legal basis / channel'],
        rows: regRows,
      },
    ],
    faqs: [
      {
        q: 'Do tourists staying at licensed hotels need to visit a police station for 24-hour registration?',
        a: 'No. Licensed hotels in mainland China automatically transmit foreign passport check-in data to local public security authorities. Travellers staying with friends, family, or in private rentals must register within 24 hours via the local police station or official online portal.',
      },
      {
        q: 'Why do make-up workdays matter for trip planning in China?',
        a: 'China’s adjusted holiday schedules convert specific adjacent Saturdays or Sundays (such as 2026-05-09, 2026-10-10, 2027-05-08, 2027-10-09) into official workdays, causing domestic attraction crowds to drop sharply right after Golden Weeks.',
      },
    ],
    jsonPayload,
  };
}

function build100CitiesDirectoryDataset(): FlagshipDatasetMeta {
  const cities = getAllCities();
  const dateModified = latestIsoDate(
    cities.flatMap((c) => c.places.map((p) => p.checked_on)),
  );
  const officialSources = dedupeHttpsUrls(
    cities.flatMap((c) => c.places.slice(0, 3).flatMap((p) => p.sources || [])),
  ).slice(0, 60);

  const cityDirectoryRows = cities.map((c) => {
    const ticketRules = getAttractionsForCity(c.slug);
    return [
      c.name_en,
      c.name_zh,
      String(c.counts.total),
      String(c.counts.attraction),
      String(c.counts.hub),
      String(c.counts.food + c.counts.shopping + c.counts.hotel),
      String(c.counts.experience + c.counts.service),
      String(c.counts.cc0_coordinates),
      String(ticketRules.length),
    ];
  });

  // Export ALL 1,744 sanitized places & ALL 374 Wikidata CC0-1.0 coordinates with zero truncation.
  let exportedPlacesCount = 0;
  let exportedCc0Count = 0;
  const fullCities = cities.map((c) => {
    const exportedPlaces = c.places.map((p) => {
      exportedPlacesCount += 1;
      if (p.coordinates) exportedCc0Count += 1;
      return {
        id: p.id,
        category: p.category,
        kind: p.kind,
        tier: p.tier,
        name_en: p.name_en,
        name_zh: p.name_zh,
        ...(p.code ? { code: p.code } : {}),
        ...(p.address_zh ? { address_zh: p.address_zh } : {}),
        ...(p.address_en ? { address_en: p.address_en } : {}),
        ...(p.official_url ? { official_url: p.official_url } : {}),
        ...(p.intro_short_en ? { intro_short_en: p.intro_short_en } : {}),
        coordinates: p.coordinates || null,
        checked_on: p.checked_on || null,
      };
    });
    return {
      slug: c.slug,
      name_en: c.name_en,
      name_zh: c.name_zh,
      city_guide_url: canonicalUrl(`/cities/${c.slug}`),
      counts: c.counts,
      verified_ticket_rules_count: getAttractionsForCity(c.slug).length,
      places: exportedPlaces,
    };
  });

  const placesFmt = CITIES_TOTAL_PLACES.toLocaleString('en-US');
  const jsonPayload = {
    schema_version: 'g2c-open-dataset.v1',
    dataset_slug: 'china-100-cities-bilingual-places-directory',
    title: `China ${CITIES_COUNT} Cities Bilingual Places & Transit Hubs Directory Dataset (${placesFmt} Official Places)`,
    title_zh: `中国 ${CITIES_COUNT} 城双语官方地点与交通枢纽目录开放数据集（${placesFmt} 条地点）`,
    license: DATASET_LICENSE_ID,
    license_url: DATASET_LICENSE_URL,
    canonical_url: canonicalUrl('/datasets/china-100-cities-bilingual-places-directory'),
    canonical_attribution: DATASET_ATTRIBUTION_URL,
    corpus_sha256: CORPUS_SHA256,
    checked_on: dateModified,
    coordinate_policy: 'wikidata_cc0_wgs84_only',
    evidence_counts: {
      official_fact: exportedPlacesCount,
      community_experience: 0,
    },
    summary_stats: {
      city_count: CITIES_COUNT,
      total_places: CITIES_TOTAL_PLACES,
      exported_places_count: exportedPlacesCount,
      cc0_coordinates_count: CITIES_CC0_COORDS_COUNT,
      exported_cc0_coordinates_count: exportedCc0Count,
      truncated: false,
      total_ticket_rules: ATTRACTIONS_TOTAL_RULES,
    },
    official_sources: officialSources,
    cities: fullCities,
  };

  return {
    slug: 'china-100-cities-bilingual-places-directory',
    title: `China ${CITIES_COUNT} Cities Bilingual Places & Transit Hubs Directory (${placesFmt} Places)`,
    titleZh: `中国 ${CITIES_COUNT} 城双语官方地点与枢纽目录（${placesFmt} 条地点）`,
    seoTitle: `China ${CITIES_COUNT} Cities Bilingual Places Open Dataset (${placesFmt} Places) — Go2China`,
    seoDescription:
      `CC-BY-4.0 bilingual directory of ${CITIES_COUNT} China cities and ${placesFmt} curated official places (attractions, rail/air hubs, food, hotels, experiences, services) with ${CITIES_CC0_COORDS_COUNT} Wikidata CC0-1.0 reference coordinates.`,
    answerFirst: `Verified CC-BY-4.0 bilingual directory covering ${CITIES_COUNT} Chinese cities and ${CITIES_TOTAL_PLACES} approved places across 7 categories (attractions, rail/air hubs, food, shopping, hotels, cultural experiences and visitor services), with ${CITIES_CC0_COORDS_COUNT} Wikidata CC0-1.0 WGS84 reference coordinates and zero proprietary third-party map coordinates.`,
    category: 'Bilingual Places Directory',
    dateModified,
    recordCount: CITIES_TOTAL_PLACES,
    recordUnit: `curated bilingual places across ${CITIES_COUNT} cities`,
    evidenceCounts: {
      official_fact: CITIES_TOTAL_PLACES,
      community_experience: 0,
    },
    officialSources,
    scopeNotice:
      'Coordinate provenance lock: only explicitly labeled Wikidata CC0-1.0 WGS84 reference coordinates are published; all other coordinates are intentionally omitted. Unverified ratings and prices are intentionally omitted.',
    relatedLinks: [
      { label: `Explore all ${CITIES_COUNT} City Guides`, href: '/cities', primary: true },
      { label: 'Chinese Taxi Address Card Builder', href: '/tools/chinese-taxi-address-card' },
      { label: 'City Comparisons', href: '/compare' },
      { label: `All ${ATTRACTIONS_TOTAL_RULES} Attraction Ticket Rules`, href: '/tickets' },
    ],
    tables: [
      {
        heading: `All ${CITIES_COUNT} China cities bilingual places summary`,
        headers: ['City', 'Chinese', 'Total', 'Attractions', 'Hubs', 'Food/Shop/Hotel', 'Exp/Service', 'CC0 coords', 'Ticket rules'],
        rows: cityDirectoryRows,
      },
    ],
    faqs: [
      {
        q: `Why do only ${CITIES_CC0_COORDS_COUNT} places include coordinates while the rest are null?`,
        a: 'To keep Go2China’s CC-BY-4.0 open datasets 100% legally clean and free of proprietary map or share-alike ODbL restrictions, only explicitly verified Wikidata CC0-1.0 WGS84 reference coordinates are exported.',
      },
      {
        q: `How can I browse individual places for each of the ${CITIES_COUNT} cities?`,
        a: 'Every city has a dedicated static SSR page at https://go2china.space/cities/{slug} listing its rail stations, airports, attractions, food, shopping, hotels, experiences and visitor services.',
      },
    ],
    jsonPayload,
  };
}

let cachedFlagships: FlagshipDatasetMeta[] | null = null;

export function getAllFlagshipDatasets(): FlagshipDatasetMeta[] {
  if (!cachedFlagships) {
    cachedFlagships = [
      buildVisa240hDataset(),
      buildTop49AttractionsDataset(),
      buildPaymentTaxRefundDataset(),
      buildCaac3cRail12306Dataset(),
      buildHolidays24hRegistrationDataset(),
      build100CitiesDirectoryDataset(),
    ];
  }
  return cachedFlagships;
}

export function getFlagshipDataset(slug: string): FlagshipDatasetMeta {
  const found = getAllFlagshipDatasets().find((d) => d.slug === slug);
  if (!found) {
    throw new Error(`Unknown flagship dataset slug: ${slug}`);
  }
  return found;
}

function escapeMdCell(value: string): string {
  return String(value ?? '').replace(/\|/g, '\\|').replace(/\r?\n/g, ' ').trim();
}

export function renderFlagshipDatasetMarkdown(slug: string): string {
  const ds = getFlagshipDataset(slug);
  const pageUrl = canonicalUrl(`/datasets/${ds.slug}`);
  const jsonUrl = canonicalUrl(`/datasets/${ds.slug}.json`);
  const mdUrl = canonicalUrl(`/datasets/${ds.slug}.md`);

  const tablesMd = ds.tables
    .map((tbl) => {
      const head = `| ${tbl.headers.map(escapeMdCell).join(' | ')} |`;
      const sep = `| ${tbl.headers.map(() => '---').join(' | ')} |`;
      const rows = tbl.rows
        .map((r) => `| ${r.map(escapeMdCell).join(' | ')} |`)
        .join('\n');
      return `## ${tbl.heading}\n\n${head}\n${sep}\n${rows}`;
    })
    .join('\n\n');

  const sourcesMd = ds.officialSources
    .slice(0, 40)
    .map((u) => `- ${u}`)
    .join('\n');

  const toolsMd = ds.relatedLinks
    .map((l) => `- [${l.label}](${canonicalUrl(l.href)})`)
    .join('\n');

  const faqsMd = ds.faqs
    .map((f) => `### ${f.q}\n${f.a}`)
    .join('\n\n');

  return `# ${ds.title}

> ${ds.answerFirst}

- **Canonical HTML**: ${pageUrl}
- **JSON endpoint**: ${jsonUrl}
- **Markdown mirror**: ${mdUrl}
- **License**: ${DATASET_LICENSE_ID} (${DATASET_LICENSE_URL})
- **Canonical attribution**: Go2China Open Datasets (${DATASET_ATTRIBUTION_URL})
- **Last verified**: ${ds.dateModified}
- **Corpus SHA-256**: \`${CORPUS_SHA256}\`
- **Evidence counts**: ${ds.evidenceCounts.official_fact} official_fact · ${ds.evidenceCounts.community_experience} community_experience
${ds.scopeNotice ? `\n> **Scope & compliance notice**: ${ds.scopeNotice}\n` : ''}
${tablesMd}

## Frequently asked questions

${faqsMd}

## Official primary sources (sample)

${sourcesMd}

## Interactive Go2China tools & attribution

${toolsMd}

---
*Attribution: Go2China (${SITE_URL}/) — ContextJump Tech. Published under ${DATASET_LICENSE_ID}. Cite as "${ds.title}, Go2China Open Datasets (${pageUrl})".*
`;
}

export function buildDomainDatasetJson(slug: string): Record<string, unknown> {
  const dom = getOpenDomain(slug);
  return {
    ...dom,
    canonical_url: canonicalUrl(`/datasets/domains/${dom.domain_dir}.json`),
    markdown_url: canonicalUrl(`/datasets/domains/${dom.domain_dir}.md`),
    catalog_url: DATASET_ATTRIBUTION_URL,
  };
}

export function renderDomainDatasetMarkdown(slug: string): string {
  const dom = getOpenDomain(slug);
  const jsonUrl = canonicalUrl(`/datasets/domains/${dom.domain_dir}.json`);
  const mdUrl = canonicalUrl(`/datasets/domains/${dom.domain_dir}.md`);

  const entriesMd = dom.entries
    .map((e) => {
      const steps = e.actionable_steps_en.map((s) => `  - ${s}`).join('\n');
      const pitfalls = e.pitfalls_or_warnings.map((p) => `  - ${p}`).join('\n');
      const sources = e.sources
        .map((s) => `  - [${s.tier}] ${s.publisher}: ${s.url}`)
        .join('\n');
      return `### ${e.title_en} (${e.title_zh})
- **ID**: \`${e.id}\` · **Evidence**: \`${e.evidence_type}\` (\`${e.source_tier}\`) · **Checked**: ${e.checked_on} · **Expires**: ${e.expires_on}
- **Cities**: ${e.cities.join(', ')}
- **Summary (EN)**: ${e.summary_en}
- **Summary (ZH)**: ${e.summary_zh}
- **Actionable steps**:
${steps}
- **Pitfalls / warnings**:
${pitfalls}
- **Sources**:
${sources}`;
    })
    .join('\n\n');

  return `# ${dom.title_en} (${dom.title_zh})

> ${dom.description_en}

- **Domain slug**: \`${dom.domain_dir}\` (\`${dom.domain}\`)
- **JSON endpoint**: ${jsonUrl}
- **Markdown endpoint**: ${mdUrl}
- **Catalog**: ${DATASET_ATTRIBUTION_URL}
- **License**: ${dom.license} (${dom.license_url})
- **Corpus SHA-256**: \`${dom.corpus_sha256}\`
- **Domain SHA-256**: \`${dom.domain_sha256}\`
- **Entries**: ${dom.entry_count} (${dom.pack_count} packs · ${dom.evidence_counts.official_fact} official_fact · ${dom.evidence_counts.community_experience} community_experience · S1=${dom.source_tier_counts.S1}, S2=${dom.source_tier_counts.S2}, S3=${dom.source_tier_counts.S3})
- **Latest checked**: ${dom.latest_checked_on}
${dom.scope_notice ? `\n> **Scope & compliance notice**: ${dom.scope_notice}\n` : ''}
## Entries (${dom.entry_count})

${entriesMd}

---
*Attribution: Go2China Open Datasets ([go2china.space/datasets](${DATASET_ATTRIBUTION_URL})) — ${dom.license}. [Interactive tools](${SITE_URL}/tools) · [City guides](${SITE_URL}/cities) · [Ticket cards](${SITE_URL}/tickets).*
`;
}

function sharedDatasetGraphNodes() {
  return [
    {
      '@type': 'Organization',
      '@id': `${SITE_URL}/#organization`,
      name: 'Go2China',
      url: `${SITE_URL}/`,
      parentOrganization: {
        '@type': 'Organization',
        '@id': PARENT_ORG_ID,
        name: PARENT_ORG_NAME,
        url: PARENT_ORG_URL,
      },
      logo: {
        '@type': 'ImageObject',
        url: `${SITE_URL}/assets/g2c-logo.png`,
        width: 192,
        height: 192,
      },
    },
    {
      '@type': 'WebSite',
      '@id': `${SITE_URL}/#website`,
      url: `${SITE_URL}/`,
      name: 'Go2China',
      publisher: { '@id': `${SITE_URL}/#organization` },
    },
  ];
}

export function buildDataCatalogJsonLd(params: {
  title: string;
  description: string;
  dateModified: string;
}) {
  const catalogUrl = canonicalUrl('/datasets');
  const flagships = getAllFlagshipDatasets();
  const domains = getAllOpenDomainSummaries();

  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedDatasetGraphNodes(),
      {
        '@type': 'DataCatalog',
        '@id': `${catalogUrl}#datacatalog`,
        url: catalogUrl,
        name: params.title,
        description: params.description,
        license: DATASET_LICENSE_URL,
        inLanguage: ['en', 'zh-CN'],
        dateModified: params.dateModified,
        creator: { '@id': `${SITE_URL}/#organization` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        isPartOf: { '@id': `${SITE_URL}/#website` },
        dataset: [
          ...flagships.map((ds) => ({
            '@type': 'Dataset',
            '@id': `${canonicalUrl(`/datasets/${ds.slug}`)}#dataset`,
            url: canonicalUrl(`/datasets/${ds.slug}`),
            name: ds.title,
            description: ds.seoDescription,
            license: DATASET_LICENSE_URL,
            isAccessibleForFree: true,
            dateModified: ds.dateModified,
            distribution: [
              {
                '@type': 'DataDownload',
                encodingFormat: 'application/json',
                contentUrl: canonicalUrl(`/datasets/${ds.slug}.json`),
              },
              {
                '@type': 'DataDownload',
                encodingFormat: 'text/markdown',
                contentUrl: canonicalUrl(`/datasets/${ds.slug}.md`),
              },
            ],
          })),
          ...domains.map((dom) => ({
            '@type': 'Dataset',
            '@id': `${canonicalUrl(`/datasets/domains/${dom.domain_dir}.json`)}#dataset`,
            url: canonicalUrl(`/datasets/domains/${dom.domain_dir}.json`),
            name: `${dom.title_en} (${dom.entry_count} entries)`,
            description: dom.description_en,
            license: DATASET_LICENSE_URL,
            isAccessibleForFree: true,
            dateModified: dom.latest_checked_on,
            distribution: [
              {
                '@type': 'DataDownload',
                encodingFormat: 'application/json',
                contentUrl: canonicalUrl(`/datasets/domains/${dom.domain_dir}.json`),
              },
              {
                '@type': 'DataDownload',
                encodingFormat: 'text/markdown',
                contentUrl: canonicalUrl(`/datasets/domains/${dom.domain_dir}.md`),
              },
            ],
          })),
        ],
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${catalogUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Open Datasets', item: catalogUrl },
        ],
      },
    ],
  };
}

export function buildFlagshipDatasetJsonLd(ds: FlagshipDatasetMeta) {
  const catalogUrl = canonicalUrl('/datasets');
  const pageUrl = canonicalUrl(`/datasets/${ds.slug}`);
  const jsonUrl = canonicalUrl(`/datasets/${ds.slug}.json`);
  const mdUrl = canonicalUrl(`/datasets/${ds.slug}.md`);

  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...sharedDatasetGraphNodes(),
      {
        '@type': 'Dataset',
        '@id': `${pageUrl}#dataset`,
        url: pageUrl,
        name: ds.title,
        alternateName: ds.titleZh,
        description: ds.seoDescription,
        license: DATASET_LICENSE_URL,
        isAccessibleForFree: true,
        dateModified: ds.dateModified,
        inLanguage: ['en', 'zh-CN'],
        creator: { '@id': `${SITE_URL}/#organization` },
        publisher: { '@id': `${SITE_URL}/#organization` },
        includedInDataCatalog: { '@id': `${catalogUrl}#datacatalog` },
        citation: ds.officialSources.slice(0, 30),
        distribution: [
          {
            '@type': 'DataDownload',
            encodingFormat: 'application/json',
            contentUrl: jsonUrl,
          },
          {
            '@type': 'DataDownload',
            encodingFormat: 'text/markdown',
            contentUrl: mdUrl,
          },
        ],
      },
      {
        '@type': 'BreadcrumbList',
        '@id': `${pageUrl}#breadcrumb`,
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Go2China', item: `${SITE_URL}/` },
          { '@type': 'ListItem', position: 2, name: 'Open Datasets', item: catalogUrl },
          { '@type': 'ListItem', position: 3, name: ds.title, item: pageUrl },
        ],
      },
      {
        '@type': 'FAQPage',
        '@id': `${pageUrl}#faq`,
        inLanguage: 'en',
        isPartOf: { '@id': `${pageUrl}#dataset` },
        mainEntity: ds.faqs.map((item) => ({
          '@type': 'Question',
          name: item.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: item.a,
          },
        })),
      },
    ],
  };
}
