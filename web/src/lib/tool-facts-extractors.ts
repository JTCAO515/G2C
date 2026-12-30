// Server-side (build-time ONLY) SSOT extractors for the 10 existing micro-tools.
// Reads ONLY from synced web/src/data/facts/ snapshots (zero live APIs, zero raw bundle bloat).
// Client scripts in web/src/scripts/tools/*.client.ts must NEVER import this file directly.

import arrivalRules from '../data/facts/arrival_rules.snapshot.json';
import attractionRules from '../data/facts/attraction_booking_rules.snapshot.json';
import citiesSnapshot from '../data/facts/cities_places.snapshot.json';
import domainTransit240h from '../data/facts/domains/transit-hubs-and-ports-240h.snapshot.json';
import domainFood from '../data/facts/domains/food-and-allergens.snapshot.json';
import domainPayments from '../data/facts/domains/payments-tax-refund-and-shopping.snapshot.json';
import domainServices from '../data/facts/domains/services-and-channels.snapshot.json';
import domainTransport from '../data/facts/domains/transport.snapshot.json';
import domainCommunity from '../data/facts/domains/community-and-pitfalls.snapshot.json';
import type { ToolDatasetRef } from '../data/seo';
import { buildTaxiCityDirectory, type CompactTaxiCityEntry } from './taxi-card';
import { extractRegionalCuisineRiskMatrix, type RegionalCuisineRiskCard } from './allergy-card';

function dedupeHttps(urls: Array<string | undefined | null>, limit = 6): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of urls) {
    if (typeof raw !== 'string' || !raw.startsWith('https://')) continue;
    if (!seen.has(raw)) {
      seen.add(raw);
      out.push(raw);
      if (out.length >= limit) break;
    }
  }
  return out;
}

export const TAXI_100_CITY_DIRECTORY: readonly CompactTaxiCityEntry[] = buildTaxiCityDirectory(
  citiesSnapshot.cities,
);

export const REGIONAL_CUISINE_RISK_MATRIX: readonly RegionalCuisineRiskCard[] =
  extractRegionalCuisineRiskMatrix(domainFood);

export const TRANSIT_240H_SNAPSHOT_CHECKED_ON: string =
  domainTransit240h.latest_checked_on || arrivalRules.checked_at;

export const SIM_APPS_WITHOUT_PLUS86_CHECKED_ON: string =
  domainServices.latest_checked_on || '2026-12-28';

export const TOOL_DATASET_REFS: Record<
  | 'visa'
  | 'ticket'
  | 'fee'
  | 'transit'
  | 'taxi'
  | 'taxRefund'
  | 'esim'
  | 'allergy'
  | 'layover'
  | 'sim',
  ToolDatasetRef
> = {
  visa: {
    slug: 'china-visa-free-240h-65-ports-2026',
    name: 'China 240-Hour Visa-Free Transit (65 Ports) & 50-Country 30-Day Visa-Free Dataset (2026)',
    description:
      'CC-BY-4.0 verified NIA/MFA dataset covering 57-country 240h transit (24 provinces, 65 open ports, 6 city-restricted provinces) and 50-country 30-day unilateral visa-free rules.',
    dateModified: TRANSIT_240H_SNAPSHOT_CHECKED_ON,
    officialSources: dedupeHttps([
      ...arrivalRules.official_fallback.map((s) => s.url),
      ...arrivalRules.policies.flatMap((p) => (p.sources || []).map((s) => s.url)),
    ]),
  },
  ticket: {
    slug: 'china-top-49-attractions-foreign-passport-booking',
    name: 'China Top 49 Attractions Foreign-Passport Booking Rules Dataset (2026)',
    description:
      'CC-BY-4.0 verified booking rulebook for 49 flagship China museums and parks including 30 ADR-0018 official-only zero-commission venues.',
    dateModified:
      attractionRules.rules
        .map((r) => r.checked_on)
        .filter(Boolean)
        .sort()
        .at(-1) || '2026-12-29',
    officialSources: dedupeHttps(attractionRules.rules.map((r) => r.official_channel.url)),
  },
  fee: {
    slug: 'china-foreign-card-payment-tax-refund-2026',
    name: 'China Foreign-Card Mobile Payment & 11% Departure Tax Refund Dataset (2026)',
    description:
      'CC-BY-4.0 verified Tenpay Weixin Pay foreign-card fee rules (≤ RMB 200 waived, 3% above RMB 200) and inbound mobile payment notices.',
    dateModified: domainPayments.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps([
      'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html',
      'https://english.www.gov.cn/2025special/bizexpatsinchina2025',
    ]),
  },
  taxRefund: {
    slug: 'china-foreign-card-payment-tax-refund-2026',
    name: 'China Foreign-Card Mobile Payment & 11% Departure Tax Refund Dataset (2026)',
    description:
      'CC-BY-4.0 verified China departure VAT refund thresholds (RMB 200 min, 11%/8% rate, RMB 20,000 cash cap, 28-day instant refund, 2026-07-01 tiered Customs checks).',
    dateModified: domainPayments.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps([
      'https://fgk.chinatax.gov.cn/zcfgk/c100012/c5240071/content.html',
      'https://english.www.gov.cn/2025special/bizexpatsinchina2025',
    ]),
  },
  transit: {
    slug: 'domains/transport',
    name: 'China Intercity Rail & Airport Hub Transport Open Dataset (2026)',
    description:
      'CC-BY-4.0 verified mainland China high-speed rail stations, airport hub connections, 20 kg / 130 cm luggage rules and HK West Kowloon co-location rules.',
    dateModified: domainTransport.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps([
      'https://www.12306.cn/en/faq.html',
      'https://kyfw.12306.cn/otn/gonggao/luggage.html',
      'https://www.highspeed.mtr.com.hk/en/guide/departure.html',
    ]),
    jsonPath: '/datasets/domains/transport.json',
    markdownPath: '/datasets/domains/transport.md',
  },
  taxi: {
    slug: 'china-100-cities-bilingual-places-directory',
    name: 'China 100 Cities Bilingual Places & Transport Hubs Directory (2026)',
    description:
      'CC-BY-4.0 verified bilingual directory of 100 mainland China cities with official Simplified Chinese names and street addresses for offline driver cards.',
    dateModified: '2026-12-29',
    officialSources: dedupeHttps(['https://english.www.gov.cn/2025special/bizexpatsinchina2025']),
  },
  esim: {
    slug: 'domains/services-and-channels',
    name: 'China Connectivity, eSIM/SIM & +86 Channels Open Dataset (2026)',
    description:
      'CC-BY-4.0 verified guidance on China eSIM compatibility, Mainland CH/A dual-SIM hardware, airport passport SIM counters and apps working without +86 SMS.',
    dateModified: domainServices.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps(['https://english.www.gov.cn/2025special/bizexpatsinchina2025']),
    jsonPath: '/datasets/domains/services-and-channels.json',
    markdownPath: '/datasets/domains/services-and-channels.md',
  },
  allergy: {
    slug: 'domains/food-and-allergens',
    name: 'China Regional Cuisine Allergens, Halal & Dietary Matrix Open Dataset (2026)',
    description:
      'CC-BY-4.0 verified matrix of hidden allergens, oyster sauce, peanut oil, sesame oil, lard and Halal/vegetarian dining precautions across Chinese regional cuisines.',
    dateModified: domainFood.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps(['https://english.www.gov.cn/2025special/bizexpatsinchina2025']),
    jsonPath: '/datasets/domains/food-and-allergens.json',
    markdownPath: '/datasets/domains/food-and-allergens.md',
  },
  layover: {
    slug: 'china-visa-free-240h-65-ports-2026',
    name: 'China 240-Hour Visa-Free Transit (65 Ports) & Airport Transit Operations Dataset (2026)',
    description:
      'CC-BY-4.0 verified NIA 57-country / 65-port transit policy and airport hub express / luggage transfer parameters for PVG, PKX, PEK, CAN, TFU and HKG.',
    dateModified: TRANSIT_240H_SNAPSHOT_CHECKED_ON,
    officialSources: dedupeHttps([
      ...arrivalRules.official_fallback.map((s) => s.url),
      ...arrivalRules.policies.flatMap((p) => (p.sources || []).map((s) => s.url)),
    ]),
  },
  sim: {
    slug: 'domains/community-and-pitfalls',
    name: 'China Inbound Travel Pitfalls, QR Payments & Essential Apps Dataset (2026)',
    description:
      'CC-BY-4.0 verified collection of real-world China travel workflows: QR payments, 12306 passport lanes, table QR menus, ride-hailing verification and NIA arrival card safety.',
    dateModified: domainCommunity.latest_checked_on || '2026-12-29',
    officialSources: dedupeHttps([
      'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html',
      'https://www.12306.cn/en/faq.html',
      'https://s.nia.gov.cn/ArrivalCardFillingPC/',
    ]),
    jsonPath: '/datasets/domains/community-and-pitfalls.json',
    markdownPath: '/datasets/domains/community-and-pitfalls.md',
  },
};
