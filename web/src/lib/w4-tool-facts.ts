// Server-side (build-time ONLY) SSOT fact extractors for PR-W4's 5 new micro-tools.
// Reads ONLY from synced web/src/data/facts/ snapshots (zero live APIs, zero raw client bundle bloat).
// Client scripts in web/src/scripts/tools/*.client.ts must NEVER import this file directly.

import arrivalRules from '../data/facts/arrival_rules.snapshot.json';
import domainTransit240h from '../data/facts/domains/transit-hubs-and-ports-240h.snapshot.json';
import domainPolicies from '../data/facts/domains/policies-and-safety.snapshot.json';
import domainCorridors from '../data/facts/domains/corridors-and-decisions.snapshot.json';
import domainLiving from '../data/facts/domains/living-and-expat-ops.snapshot.json';
import domainServices from '../data/facts/domains/services-and-channels.snapshot.json';
import type { ToolDatasetRef } from '../data/seo';

function dedupeHttps(urls: Array<string | undefined | null>, limit = 8): string[] {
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

function latestIso(dates: Array<string | undefined | null>, fallback = '2026-12-29'): string {
  const valid = dates.filter((d): d is string => Boolean(d && /^\d{4}-\d{2}-\d{2}$/.test(d)));
  return valid.sort().at(-1) || fallback;
}

export const W4_CHECKED_ON = {
  unilateralVisa: latestIso([arrivalRules.checked_at, domainTransit240h.latest_checked_on]),
  caac3c: latestIso([domainPolicies.latest_checked_on, domainServices.latest_checked_on]),
  rail12306: latestIso([domainPolicies.latest_checked_on, domainCorridors.latest_checked_on]),
  holidayCrowd: latestIso([domainCorridors.latest_checked_on]),
  accommodationReg: latestIso([
    domainPolicies.latest_checked_on,
    domainLiving.latest_checked_on,
    domainServices.latest_checked_on,
  ]),
} as const;

export const W4_DATASET_REFS: Record<
  'unilateralVisa' | 'caac3c' | 'rail12306' | 'holidayCrowd' | 'accommodationReg',
  ToolDatasetRef
> = {
  unilateralVisa: {
    slug: 'china-visa-free-240h-65-ports-2026',
    name: 'China 240-Hour Visa-Free Transit (65 Ports) & 50-Country 30-Day Visa-Free Dataset (2026)',
    description:
      'CC-BY-4.0 verified MFA/NIA dataset covering China’s 50-country 30-day unilateral visa-free policy (49 countries extended to 2028-12-31 + Brunei), bilateral mutual treaties, Hainan 30-day regional visa-free entry, and 57-country 240h transit.',
    dateModified: W4_CHECKED_ON.unilateralVisa,
    officialSources: dedupeHttps([
      'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html',
      'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html',
      'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html',
      'https://en.nia.gov.cn/n147418/n147463/c243290/content.html',
      'https://cs.mfa.gov.cn/',
    ]),
  },
  caac3c: {
    slug: 'china-caac-3c-powerbank-rail-12306-security-2026',
    name: 'China CAAC 3C Power Bank, Aviation Security & 12306 High-Speed Rail Rules Dataset (2026)',
    description:
      'CC-BY-4.0 verified dataset covering China’s 2025-06-28 CAAC mandatory 3C (CCC) domestic flight power bank ban, 100Wh/160Wh carry-on caps, lighter/liquid prohibitions, and NRA high-speed rail security differences.',
    dateModified: W4_CHECKED_ON.caac3c,
    officialSources: dedupeHttps([
      'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html',
      'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html',
      'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html',
      'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml',
    ]),
  },
  rail12306: {
    slug: 'china-caac-3c-powerbank-rail-12306-security-2026',
    name: 'China CAAC 3C Power Bank, Aviation Security & 12306 High-Speed Rail Rules Dataset (2026)',
    description:
      'CC-BY-4.0 verified China Railway 12306 dataset covering the 15-day inclusive ticket release calendar, official waitlist waves, 0%/5%/10%/20% refund tiers, 0%/5%/15%/40% reschedule tiers, 20 kg / 130 cm HSR luggage limits, and Hong Kong West Kowloon cross-border rules.',
    dateModified: W4_CHECKED_ON.rail12306,
    officialSources: dedupeHttps([
      'https://www.12306.cn/en/faq.html',
      'https://kyfw.12306.cn/otn/gonggao/luggage.html',
      'https://mobile.12306.cn/otsmobile/h5/otsbussiness/info/orderWarmTips.html',
      'https://mobile.12306.cn/otsmobile/h5/otsbussiness/info/changeAtWindow.html',
    ]),
  },
  holidayCrowd: {
    slug: 'china-public-holidays-24h-registration-2026-2027',
    name: 'China Public Holidays (2026–2027) & 24-Hour Accommodation Registration Dataset',
    description:
      'CC-BY-4.0 verified dataset of source-backed 2026–2027 China public holidays, make-up workday crowd drops, Chunyun/Canton Fair/CIIE surges, and regional seasonal climate alerts.',
    dateModified: W4_CHECKED_ON.holidayCrowd,
    officialSources: dedupeHttps([
      'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml',
      'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html',
      'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html',
      'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html',
    ]),
  },
  accommodationReg: {
    slug: 'china-public-holidays-24h-registration-2026-2027',
    name: 'China Public Holidays (2026–2027) & 24-Hour Accommodation Registration Dataset',
    description:
      'CC-BY-4.0 verified dataset covering China Exit and Entry Administration Law Articles 39 & 76 mandatory 24-hour foreign accommodation registration, hotel auto-reporting, and official online portals (NIA 12367, Beijing, Shanghai, Guangzhou, Shenzhen, Hangzhou, Chengdu).',
    dateModified: W4_CHECKED_ON.accommodationReg,
    officialSources: dedupeHttps([
      'https://en.nia.gov.cn/n147423/n147478/n147715/c158241/content.html',
      'https://english.www.gov.cn/services/visitchina/202603/21/content_WS69ce124cc6d00ca5f9a0a368.html',
      'https://en.nia.gov.cn/n147413/c196926/content.html',
      'https://english.shanghai.gov.cn/en-OnlineServices/20231210/6f0c6f35a9fd482cb4dacaa25b28c339.html',
    ]),
  },
};

export const W4_ARRIVAL_RULES_SUMMARY = {
  checkedAt: arrivalRules.checked_at,
  unilateralTotal: arrivalRules.countries.filter((c) =>
    c.policies.some((p) => p.includes('visa-free')),
  ).length,
  unilateralExtended49: arrivalRules.countries.filter(
    (c) =>
      c.policies.includes('unilateral-visa-free-2026') ||
      c.policies.includes('uk-canada-visa-free-2026'),
  ).length,
  transit240hTotal: arrivalRules.countries.filter((c) => c.policies.includes('transit-240h')).length,
  arrivalCardUrl: arrivalRules.arrival_card.sources[0].url,
} as const;
