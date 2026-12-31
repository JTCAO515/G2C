// Go2China PR-W4 — Comprehensive 5 New Micro-Tools × 9 Languages (45 Pages) + 15-Tool Hub & Sitemap Audit:
// - Pure deterministic logic unit tests for T02 (unilateral-visa), T03 (caac-3c-checker),
//   T05 (rail-12306-calendar), T08 (holiday-crowd-calendar), and T09 (accommodation-reg).
// - Full 45-page built HTML audit (5 tools × 9 locales) + 9 categorized /tools hubs:
//   unique title/desc, single H1, 9-lang hreflang + x-default, /de routing, zero non-EN English leakage,
//   Arabic RTL/BiDi & .showcard-zh-lock, unified WebApplication+Dataset+isBasedOn+FAQPage+BreadcrumbList JSON-LD,
//   <ToolConversionCta>, static SSR tables, zero unsourced 2026-09-25, non-clinical/non-legal disclaimers.
// - Per-tool JS bundle budget (≤ 12 KB gzip each), zero unsafe DOM sinks, RFC 5545 .ics safety,
//   sitemap.xml 45-URL closure, and zero forbidden VPN/GFW/Anthropic terms.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');
const SITE_URL = 'https://go2china.space';

const {
  UNILATERAL_50_COUNTRY_CODES,
  BILATERAL_MUTUAL_COUNTRY_CODES,
  HAINAN_REGIONAL_EXTRA_CODES,
  evaluateUnilateralVisa,
  shiftIsoDate,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/unilateral-visa.ts')).href);

const {
  computeBatteryWh,
  evaluateCaac3cSecurity,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/caac-3c-checker.ts')).href);

const {
  RAIL_12306_S1_URLS,
  calculateRail12306Fee,
  calculateRail12306Release,
  checkHsrLuggage,
  previewPassportNameFormat,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/rail-12306-calendar.ts')).href);

const { UNILATERAL_VISA_I18N } = await import(
  pathToFileURL(path.join(WEB, 'src/data/tools/unilateral-visa.i18n.ts')).href
);
const { HOLIDAY_CROWD_I18N } = await import(
  pathToFileURL(path.join(WEB, 'src/data/tools/holiday-crowd.i18n.ts')).href
);
const { ACCOMMODATION_REG_I18N } = await import(
  pathToFileURL(path.join(WEB, 'src/data/tools/accommodation-reg.i18n.ts')).href
);

const {
  CLIMATE_REGION_IDS,
  VERIFIED_HOLIDAYS_2026_2027,
  evaluateHolidayTrip,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/holiday-crowd-calendar.ts')).href);

const {
  ACCOMMODATION_CITIES,
  ACCOMMODATION_SHOWCARDS,
  compute24hDeadlineCst,
  evaluateAccommodationRegistration,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/accommodation-reg.ts')).href);

const { buildTicketReleaseIcs } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/ics.ts')).href
);

const LOCALES = [
  { code: 'en', prefix: '', htmlLang: 'en', hreflang: 'en', dir: 'ltr' },
  { code: 'zh', prefix: 'zh/', htmlLang: 'zh-CN', hreflang: 'zh-Hans', dir: 'ltr' },
  { code: 'ja', prefix: 'ja/', htmlLang: 'ja', hreflang: 'ja', dir: 'ltr' },
  { code: 'ko', prefix: 'ko/', htmlLang: 'ko', hreflang: 'ko', dir: 'ltr' },
  { code: 'fr', prefix: 'fr/', htmlLang: 'fr', hreflang: 'fr', dir: 'ltr' },
  { code: 'es', prefix: 'es/', htmlLang: 'es', hreflang: 'es', dir: 'ltr' },
  { code: 'ru', prefix: 'ru/', htmlLang: 'ru', hreflang: 'ru', dir: 'ltr' },
  { code: 'de', prefix: 'de/', htmlLang: 'de', hreflang: 'de', dir: 'ltr' },
  { code: 'ar', prefix: 'ar/', htmlLang: 'ar', hreflang: 'ar', dir: 'rtl' },
];

const NEW_5_TOOLS = [
  {
    slug: 'china-30-day-visa-free-checker',
    toolId: 'visa-30d',
    bundlePrefix: 'UnilateralVisaTool.',
    datasetSlug: 'china-visa-free-240h-65-ports-2026',
  },
  {
    slug: 'china-3c-powerbank-security-checker',
    toolId: 'caac-3c',
    bundlePrefix: 'Caac3cPowerbankTool.',
    datasetSlug: 'china-caac-3c-powerbank-rail-12306-security-2026',
  },
  {
    slug: '12306-ticket-release-calendar',
    toolId: 'rail-12306',
    bundlePrefix: 'Rail12306CalendarTool.',
    datasetSlug: 'china-caac-3c-powerbank-rail-12306-security-2026',
  },
  {
    slug: 'china-holiday-crowd-calendar',
    toolId: 'holiday-cal',
    bundlePrefix: 'HolidayCrowdCalendarTool.',
    datasetSlug: 'china-public-holidays-24h-registration-2026-2027',
  },
  {
    slug: 'china-24h-accommodation-registration',
    toolId: 'accom-24h',
    bundlePrefix: 'AccommodationRegTool.',
    datasetSlug: 'china-public-holidays-24h-registration-2026-2027',
  },
];

const ALL_15_TOOL_ROUTES = [
  '/tools/visa-free-checker',
  '/tools/china-30-day-visa-free-checker',
  '/tools/china-3c-powerbank-security-checker',
  '/tools/alipay-wechat-fee-calculator',
  '/tools/12306-ticket-release-calendar',
  '/tools/china-tax-refund-calculator',
  '/tools/china-ticket-release-calculator',
  '/tools/china-holiday-crowd-calendar',
  '/tools/china-24h-accommodation-registration',
  '/tools/chinese-taxi-address-card',
  '/tools/chinese-allergy-halal-card',
  '/layover',
  '/tools/china-esim-compatibility-checker',
  '/tools/china-train-vs-flight',
  '/sim',
  '/care',
];

test('T02 unilateral-visa.ts covers 50 unilateral, bilateral 90/180d, Hainan regional, 240h fallback & fail-closed rules', () => {
  assert.equal(UNILATERAL_50_COUNTRY_CODES.length, 50, 'expected exactly 50 unilateral 30-day countries');
  assert.ok(BILATERAL_MUTUAL_COUNTRY_CODES.length >= 20, 'expected verified bilateral mutual countries');

  // UK & Canada effective 2026-02-17, extended through 2028-12-31, next-day 30d deadline
  const uk = evaluateUnilateralVisa({
    countryCode: 'GB',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    entryDateIso: '2026-10-01',
    stayDays: 20,
  });
  assert.equal(uk.status, 'unilateral_30d_eligible');
  assert.equal(uk.validFrom, '2026-02-17');
  assert.equal(uk.validUntil, '2028-12-31');
  assert.equal(uk.clockStartIso, '2026-10-02');
  assert.equal(uk.exitDeadlineIso, '2026-10-31');
  assert.ok(typeof uk.exitDeadlineUtcMs === 'number');

  // Brunei open-ended (validUntil === null)
  const bn = evaluateUnilateralVisa({
    countryCode: 'BN',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    stayDays: 15,
  });
  assert.equal(bn.status, 'unilateral_brunei_open_ended');
  assert.equal(bn.validUntil, null);

  // Over 30 days rejected — must null out 30-day deadline & .ics timestamp (P1-4)
  const over30 = evaluateUnilateralVisa({
    countryCode: 'DE',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    entryDateIso: '2026-10-01',
    stayDays: 31,
  });
  assert.equal(over30.status, 'unilateral_over_30d_visa_required');
  assert.equal(over30.clockStartIso, null, 'over-30d rejected stay must not expose clockStartIso');
  assert.equal(over30.exitDeadlineIso, null, 'over-30d rejected stay must not expose exitDeadlineIso');
  assert.equal(over30.exitDeadlineUtcMs, null, 'over-30d rejected stay must not enable .ics deadline');

  // HAINAN_REGIONAL_EXTRA_CODES must not duplicate BILATERAL_MUTUAL_COUNTRY_CODES (e.g. KZ)
  const bilateralSet = new Set(BILATERAL_MUTUAL_COUNTRY_CODES);
  assert.deepEqual(
    HAINAN_REGIONAL_EXTRA_CODES.filter((c) => bilateralSet.has(c)),
    [],
    'HAINAN_REGIONAL_EXTRA_CODES must not duplicate bilateral codes',
  );

  // Fail-closed non-ordinary passports & restricted purposes
  assert.equal(
    evaluateUnilateralVisa({
      countryCode: 'FR',
      passportType: 'emergency_temp',
      purpose: 'tourism_business_family_exchange_transit',
      stayDays: 10,
    }).status,
    'visa_or_consulate_required_passport',
  );
  assert.equal(
    evaluateUnilateralVisa({
      countryCode: 'JP',
      passportType: 'ordinary',
      purpose: 'work_study_journalism',
      stayDays: 10,
    }).status,
    'visa_or_consulate_required_purpose',
  );

  // Bilateral mutual treaty 90-in-180d check (SG, AE, TH)
  const sgOk = evaluateUnilateralVisa({
    countryCode: 'SG',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    stayDays: 30,
    priorDaysInLast180: 60,
  });
  assert.equal(sgOk.status, 'bilateral_mutual_check_180d');
  assert.equal(sgOk.cumulative180Days, 90);
  assert.equal(sgOk.remaining180DaysAfterTrip, 0);

  const sgOver = evaluateUnilateralVisa({
    countryCode: 'AE',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    stayDays: 25,
    priorDaysInLast180: 70,
  });
  assert.equal(sgOver.status, 'bilateral_mutual_limit_exceeded');

  // US / MX / VN route to 240h transit fallback; NP routes to Hainan regional only
  const us = evaluateUnilateralVisa({
    countryCode: 'US',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    stayDays: 8,
  });
  assert.equal(us.status, 'transit_240h_fallback');
  assert.equal(us.transit240hAlsoEligible, true);
  assert.equal(us.hainanRegionalEligible, true);

  const np = evaluateUnilateralVisa({
    countryCode: 'NP',
    passportType: 'ordinary',
    purpose: 'tourism_business_family_exchange_transit',
    stayDays: 10,
  });
  assert.equal(np.status, 'hainan_regional_only');

  assert.equal(shiftIsoDate('2026-02-30', 1), null, 'invalid calendar date must be rejected');
});

test('T03 caac-3c-checker.ts enforces 2025-06-28 3C domestic ban, 100Wh/160Wh boundaries & flight vs HSR diffs', () => {
  assert.equal(computeBatteryWh({ inputMode: 'mah', mahValue: 20000, voltageV: 3.7 }), 74);
  assert.equal(computeBatteryWh({ inputMode: 'mah', mahValue: 27000, voltageV: 3.7 }), 99.9);
  assert.equal(computeBatteryWh({ inputMode: 'mah', mahValue: 30000, voltageV: 3.7 }), 111);
  assert.equal(computeBatteryWh({ inputMode: 'wh', whValue: 0 }), null);

  // Domestic flight without clear 3C -> blocked
  const no3c = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: true,
    hasInternationalFlightOnly: false,
    hasHighSpeedRail: true,
    hasClear3cMark: 'no',
    isRecalledBatch: 'no',
    inputMode: 'mah',
    mahValue: 20000,
    voltageV: 3.7,
    unitCount: 1,
    carriesLighterOrMatches: false,
  });
  assert.equal(no3c.verdict, 'blocked_domestic_flight_3c');
  assert.equal(no3c.domesticFlightAllowed, false);
  assert.equal(no3c.hsrAllowed, true);
  assert.equal(no3c.showCommunityFallback, true);

  // Recalled batch -> prohibited everywhere
  const recalled = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: false,
    hasInternationalFlightOnly: true,
    hasHighSpeedRail: true,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'yes',
    inputMode: 'wh',
    whValue: 74,
    unitCount: 1,
    carriesLighterOrMatches: false,
  });
  assert.equal(recalled.verdict, 'prohibited_recalled_batch');

  // 100Wh exact passes; 100.1Wh needs airline approval and fails HSR; 160.1Wh prohibited
  const at100 = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: true,
    hasInternationalFlightOnly: true,
    hasHighSpeedRail: true,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 100,
    unitCount: 2,
    carriesLighterOrMatches: false,
  });
  assert.equal(at100.verdict, 'pass_carryon_only');
  assert.equal(at100.domesticFlightAllowed, true);
  assert.equal(at100.hsrAllowed, true);

  const at120 = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: true,
    hasInternationalFlightOnly: true,
    hasHighSpeedRail: true,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 120,
    unitCount: 2,
    carriesLighterOrMatches: false,
  });
  assert.equal(at120.verdict, 'airline_approval_required_max_2');
  assert.equal(at120.requiresAirlineApproval, true);
  assert.equal(at120.hsrAllowed, false);

  const at120Over2 = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: true,
    hasInternationalFlightOnly: false,
    hasHighSpeedRail: false,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 120,
    unitCount: 3,
    carriesLighterOrMatches: false,
  });
  assert.equal(at120Over2.verdict, 'prohibited_over_2_units_100_160wh');

  const at161 = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: false,
    hasInternationalFlightOnly: true,
    hasHighSpeedRail: false,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 160.1,
    unitCount: 1,
    carriesLighterOrMatches: false,
  });
  assert.equal(at161.verdict, 'prohibited_over_160wh');

  // Accompanying items: lighter, 120ml spray, 50mm vs 80mm blade
  const items = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: true,
    hasInternationalFlightOnly: false,
    hasHighSpeedRail: true,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 50,
    unitCount: 1,
    carriesLighterOrMatches: true,
    carriesAerosolMl: 120,
    carriesBladeMm: 50,
  });
  const byItem = new Map(items.itemVerdicts.map((v) => [v.item, v]));
  assert.equal(byItem.get('lighter').flightStatus, 'blocked');
  assert.equal(byItem.get('lighter').hsrStatus, 'restricted');
  assert.equal(byItem.get('aerosol').flightStatus, 'blocked');
  assert.equal(byItem.get('aerosol').hsrStatus, 'restricted');
  assert.equal(byItem.get('blade').flightStatus, 'blocked');
  assert.equal(byItem.get('blade').hsrStatus, 'restricted');

  const blade80 = evaluateCaac3cSecurity({
    hasDomesticChinaFlight: false,
    hasInternationalFlightOnly: false,
    hasHighSpeedRail: true,
    hasClear3cMark: 'yes',
    isRecalledBatch: 'no',
    inputMode: 'wh',
    whValue: 50,
    unitCount: 1,
    carriesLighterOrMatches: false,
    carriesBladeMm: 80,
  });
  assert.equal(blade80.itemVerdicts.find((v) => v.item === 'blade').hsrStatus, 'blocked');
});

test('T05 rail-12306-calendar.ts verifies T-14 release, all refund/change tiers, HK special rule, MRZ & 20kg/130cm', () => {
  assert.equal(
    RAIL_12306_S1_URLS.mtrCrossBorder,
    'https://www.highspeed.mtr.com.hk/en/guide/process-departure.html',
    'MTR cross-border S1 URL must match snapshot-verified process-departure.html',
  );
  const may15 = calculateRail12306Release({ travelDateIso: '2026-05-15' });
  assert.equal(may15.valid, true);
  assert.equal(may15.releaseDateIso, '2026-05-01');
  assert.equal(may15.isDefaultWindowStart, true);
  assert.equal(may15.releaseTimeCst, '08:00');
  assert.equal(may15.waitlistWave8dIso, '2026-05-07');

  const jan1 = calculateRail12306Release({ travelDateIso: '2027-01-01', stationReleaseHourCst: '14:30' });
  assert.equal(jan1.releaseDateIso, '2026-12-18');
  assert.equal(jan1.isDefaultWindowStart, false);
  assert.equal(jan1.releaseTimeCst, '14:30');

  // Refund & Change tiers
  const r8d = calculateRail12306Fee({ hoursBeforeDeparture: 192, ticketPriceCny: 500, action: 'refund', isCrossBorderHk: false });
  assert.equal(r8d.tierCode, 'gte_8d');
  assert.equal(r8d.comparison.refund.feePct, 0);
  assert.equal(r8d.comparison.changeLaterDate.feePct, 0);

  const r72h = calculateRail12306Fee({ hoursBeforeDeparture: 72, ticketPriceCny: 20, action: 'refund', isCrossBorderHk: false });
  assert.equal(r72h.tierCode, '48h_to_8d');
  assert.equal(r72h.comparison.refund.feePct, 5);
  assert.equal(r72h.comparison.refund.feeCny, 2, 'min RMB 2 fee must apply for 5% of ¥20');
  assert.equal(r72h.comparison.refund.minimumFeeApplied, true);
  assert.equal(r72h.comparison.changeLaterDate.antiArbitrage5PctNote, true);

  const r30h = calculateRail12306Fee({ hoursBeforeDeparture: 30, ticketPriceCny: 400, action: 'change_later_date', isCrossBorderHk: false });
  assert.equal(r30h.comparison.refund.feePct, 10);
  assert.equal(r30h.comparison.changeSameOrEarlier.feePct, 0);
  assert.equal(r30h.comparison.changeLaterDate.feePct, 5);
  assert.equal(r30h.selected.feeCny, 20);

  const r6h = calculateRail12306Fee({ hoursBeforeDeparture: 6, ticketPriceCny: 400, action: 'change_later_date', isCrossBorderHk: false });
  assert.equal(r6h.comparison.refund.feePct, 20);
  assert.equal(r6h.comparison.changeSameOrEarlier.feePct, 0);
  assert.equal(r6h.comparison.changeLaterDate.feePct, 15);

  const missed = calculateRail12306Fee({ hoursBeforeDeparture: 0, ticketPriceCny: 400, action: 'change_later_date', isCrossBorderHk: false });
  assert.equal(missed.tierCode, 'after_departure');
  assert.equal(missed.comparison.refund.allowed, false);
  assert.equal(missed.comparison.changeSameOrEarlier.feePct, 0);
  assert.equal(missed.comparison.changeSameOrEarlier.refundableAfterChange, false);
  assert.equal(missed.comparison.changeLaterDate.feePct, 40);
  assert.equal(missed.comparison.changeLaterDate.feeCny, 160);
  assert.equal(missed.comparison.changeLaterDate.refundableAfterChange, false);

  // HK West Kowloon cross-border guard
  const hk = calculateRail12306Fee({ hoursBeforeDeparture: 72, ticketPriceCny: 400, action: 'refund', isCrossBorderHk: true });
  assert.equal(hk.tierCode, 'cross_border_hk_special');
  assert.equal(hk.isCrossBorderHk, true);

  // Local passport name format preview
  const mrz = previewPassportNameFormat({ surname: 'Müller-Schäfer', givenNames: 'Jean-Luc Alexander Christoph' });
  assert.equal(mrz.hadNonAsciiOrDiacritics, true);
  assert.equal(mrz.hadHyphenOrPunctuation, true);
  assert.equal(mrz.exceeds30Chars, true);
  assert.equal(mrz.formattedMrzPreview, 'MULLER SCHAFER JEAN LUC ALEXANDER CHRISTOPH');

  // HSR luggage check
  assert.equal(checkHsrLuggage({ weightKg: 18, lengthCm: 55, widthCm: 40, heightCm: 30, isCrossBorderHk: false }).passesHsrFreeCarryOn, true);
  const heavyHk = checkHsrLuggage({ weightKg: 23, lengthCm: 65, widthCm: 45, heightCm: 30, isCrossBorderHk: true });
  assert.equal(heavyHk.passesHsrFreeCarryOn, false);
  assert.equal(heavyHk.sizeOver130CmHsr, true);
  assert.equal(heavyHk.hkExcessWeightFeeCny, 60);
});

test('T08 holiday-crowd-calendar.ts enforces source-backed 2026–2027 dates, make-up workday bonuses & zero unsourced 2026-09-25', () => {
  const h2027 = VERIFIED_HOLIDAYS_2026_2027.filter((h) => h.year === 2027);
  const h2026 = VERIFIED_HOLIDAYS_2026_2027.filter((h) => h.year === 2026);
  assert.equal(h2027.length, 7, 'all 7 statutory 2027 holidays must be present');
  assert.equal(h2026.length, 4, 'only the 4 source-backed 2026 holiday windows should be loaded');
  assert.ok(h2027.some((h) => h.holidayKey === 'dragon_boat' && h.startIso === '2027-06-09'));
  assert.equal(JSON.stringify(VERIFIED_HOLIDAYS_2026_2027).includes('2026-09-25'), false, 'must never hardcode unsourced 2026 Mid-Autumn date');
  assert.equal(CLIMATE_REGION_IDS.length, 8);

  // Overlaps 2027 May Day + catches 2027-05-08 make-up workday bonus + Canton Fair in guangzhou_gba
  const may2027 = evaluateHolidayTrip({
    startDateIso: '2027-04-30',
    endDateIso: '2027-05-08',
    regionId: 'guangzhou_gba',
  });
  assert.equal(may2027.valid, true);
  assert.equal(may2027.overallTier, 'extreme_red');
  assert.ok(may2027.makeupWorkdaysInRange.includes('2027-05-08'));
  assert.ok(may2027.tradeFairsInRange.some((f) => f.fairKey === 'canton_fair'));

  // Make-up workday only window (2026-10-10) -> makeup_workday_bonus
  const octBonus = evaluateHolidayTrip({
    startDateIso: '2026-10-10',
    endDateIso: '2026-10-14',
    regionId: 'high_altitude_west',
  });
  assert.equal(octBonus.valid, true);
  assert.equal(octBonus.overallTier, 'makeup_workday_bonus');
  assert.equal(octBonus.includesHighAltitudeNotice, true);

  // Range errors
  assert.equal(
    evaluateHolidayTrip({ startDateIso: '2027-05-10', endDateIso: '2027-05-01', regionId: 'beijing_north' }).errorCode,
    'end_before_start',
  );
  assert.equal(
    evaluateHolidayTrip({ startDateIso: '2027-01-01', endDateIso: '2027-06-01', regionId: 'beijing_north' }).errorCode,
    'range_too_long',
  );
});

test('T09 accommodation-reg.ts enforces Art. 39 & 76, 7-city S1 portals, exact 24h CST deadline & Chinese show-cards', () => {
  assert.equal(ACCOMMODATION_CITIES.length, 7);
  assert.ok(ACCOMMODATION_SHOWCARDS.policeDesk.zh.includes('24 小时'));
  assert.ok(ACCOMMODATION_SHOWCARDS.hotelOrHost.zh.includes('移民局12367'));

  const hotel = evaluateAccommodationRegistration({
    stayType: 'licensed_hotel',
    city: 'shanghai',
    changedPassportOrAddress: false,
  });
  assert.equal(hotel.status, 'hotel_auto_registered');
  assert.equal(hotel.mustSelfOrHostRegisterWithin24h, false);

  const hotelReceipt = evaluateAccommodationRegistration({
    stayType: 'licensed_hotel',
    city: 'shanghai',
    changedPassportOrAddress: true,
  });
  assert.equal(hotelReceipt.status, 'hotel_request_receipt');

  const bjRental = evaluateAccommodationRegistration({
    stayType: 'private_rental_homestay',
    city: 'beijing',
    arrivalDateIso: '2026-12-31',
    arrivalTimeLocal: '18:30',
    changedPassportOrAddress: true,
  });
  assert.equal(bjRental.status, 'mandatory_24h_register');
  assert.equal(bjRental.mustSelfOrHostRegisterWithin24h, true);
  assert.equal(bjRental.statutoryMaxFineCny, 2000);
  assert.equal(bjRental.askHomestayTypeNote, true);
  assert.equal(bjRental.reRegisterTrigger, true);
  assert.equal(bjRental.deadlineCstIso, '2027-01-01');
  assert.equal(bjRental.deadlineCstTime, '18:30');
  assert.ok(bjRental.portals.some((p) => p.url === 'https://zwfw.gaj.beijing.gov.cn/zsdj/zsdj-q/'));
  assert.ok(bjRental.portals.some((p) => p.url === 'https://s.nia.gov.cn/'));

  for (const city of ACCOMMODATION_CITIES) {
    const res = evaluateAccommodationRegistration({
      stayType: 'friends_family',
      city,
      changedPassportOrAddress: false,
    });
    assert.ok(res.portals.length >= 2, `city ${city} should provide >=2 verified portals`);
    for (const p of res.portals) {
      assert.ok(p.url.startsWith('https://'), `non-HTTPS portal in ${city}: ${p.url}`);
    }
  }

  assert.equal(compute24hDeadlineCst('2026-02-30', '12:00').deadlineUtcMs, null);

  // Verify CRLF injection resistance in shared .ics builder used by W4 tools
  const hostileIcs = buildTicketReleaseIcs({
    uid: 'g2c-test\r\nINJECTED:bad@go2china.space',
    summary: 'Line1\r\nBEGIN:VEVENT',
    description: 'Body\nEND:VCALENDAR',
    url: 'https://s.nia.gov.cn/\r\nX-EVIL:1',
    startUtcMs: Date.UTC(2027, 0, 1, 10, 0, 0),
  });
  assert.equal((hostileIcs.match(/^BEGIN:VEVENT$/gm) || []).length, 1, '.ics must resist CRLF event injection');
  assert.ok(!hostileIcs.includes('\r\nX-EVIL:1'), '.ics URL must strip CRLF');
});

test('All 45 built W4 tool pages (5 × 9) + 9 categorized ToolsIndex hubs & sitemap.xml pass SEO/GEO/i18n/RTL/compliance gates', () => {
  const nonLatinLocales = new Set(['zh', 'ja', 'ko', 'ru', 'ar']);
  const titles = new Map();
  const descs = new Map();
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');

  // 1) All 9 categorized /tools hubs link to ALL 15 tools (+ /care) across 5 categories
  for (const loc of LOCALES) {
    const rel = `${loc.prefix}tools/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir mismatch`);

    for (const cat of [
      'entry_visa',
      'payments_tax',
      'rail_tickets_calendar',
      'connectivity_security',
      'street_cards_survival',
    ]) {
      assert.ok(html.includes(`data-tool-category="${cat}"`), `${rel}: missing tool category ${cat}`);
    }

    for (const route of ALL_15_TOOL_ROUTES) {
      const expectedHref = loc.code === 'en' ? route : `/${loc.code}${route}`;
      assert.ok(html.includes(`href="${expectedHref}"`), `${rel}: ToolsIndex missing link to ${expectedHref}`);
    }

    if (loc.code === 'de') {
      assert.ok(html.includes('href="/de#workbench"'), `${rel}: /de ToolsIndex missing /de#workbench`);
      assert.ok(html.includes('href="/de/guides"'), `${rel}: /de ToolsIndex missing /de/guides`);
    }
    if (loc.code !== 'en') {
      assert.ok(!html.includes('>English tools<'), `${rel}: leaked English tools link`);
    }
  }

  // 2) All 45 new tool pages (5 new tools × 9 languages)
  for (const tool of NEW_5_TOOLS) {
    const subpath = `/tools/${tool.slug}`;
    for (const loc of LOCALES) {
      const rel = `${loc.prefix}tools/${tool.slug}/index.html`;
      const full = path.join(WEB, rel);
      assert.ok(fs.existsSync(full), `missing built W4 tool page web/${rel}`);
      const html = fs.readFileSync(full, 'utf8');

      // Lang & dir
      assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir mismatch`);

      // Unique title & description, single H1, unique DOM IDs
      const titleM = html.match(/<title>([^<]+)<\/title>/);
      assert.ok(titleM && titleM[1].trim().length >= 10, `${rel}: missing/short title`);
      assert.ok(!titles.has(titleM[1]), `duplicate title ${titles.get(titleM[1])} vs ${rel}`);
      titles.set(titleM[1], rel);

      const descM = html.match(/<meta\s+name="description"\s+content="([^"]+)"/);
      assert.ok(descM && descM[1].trim().length >= 30, `${rel}: missing/short meta description`);
      assert.ok(!descs.has(descM[1]), `duplicate desc ${descs.get(descM[1])} vs ${rel}`);
      descs.set(descM[1], rel);

      assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: expected exactly 1 <h1>`);
      const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
      assert.deepEqual(ids, [...new Set(ids)], `${rel}: duplicate DOM id`);

      // Canonical & bidirectional 9-lang hreflang + x-default
      const expectedCanonical = `${SITE_URL}${loc.code === 'en' ? subpath : `/${loc.code}${subpath}`}`;
      const canonM = html.match(/<link\s+rel="canonical"\s+href="([^"]+)"/);
      assert.equal(canonM && canonM[1], expectedCanonical, `${rel}: wrong canonical`);

      const alts = new Map(
        [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
      );
      assert.equal(alts.size, 10, `${rel}: expected 9 hreflang + x-default`);
      for (const target of LOCALES) {
        const expectedAlt = `${SITE_URL}${target.code === 'en' ? subpath : `/${target.code}${subpath}`}`;
        assert.equal(alts.get(target.hreflang), expectedAlt, `${rel}: bad hreflang=${target.hreflang}`);
      }
      assert.equal(alts.get('x-default'), `${SITE_URL}${subpath}`, `${rel}: bad x-default`);

      // Sitemap closure for all 45 URLs
      assert.ok(sitemap.includes(`<loc>${expectedCanonical}</loc>`), `sitemap.xml missing ${expectedCanonical}`);

      // Unified JSON-LD: WebApplication + Dataset + isBasedOn + FAQPage + BreadcrumbList
      const ldM = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
      assert.ok(ldM, `${rel}: missing JSON-LD`);
      const graph = JSON.parse(ldM[1])['@graph'];
      const types = new Set(graph.map((n) => n['@type']));
      assert.ok(types.has('WebApplication'), `${rel}: missing WebApplication`);
      assert.ok(types.has('Dataset'), `${rel}: missing Dataset`);
      assert.ok(types.has('FAQPage'), `${rel}: missing FAQPage`);
      assert.ok(types.has('BreadcrumbList'), `${rel}: missing BreadcrumbList`);
      const webApp = graph.find((n) => n['@type'] === 'WebApplication');
      assert.equal(
        webApp?.isBasedOn?.['@id'],
        `${SITE_URL}/datasets/${tool.datasetSlug}#dataset`,
        `${rel}: WebApplication isBasedOn mismatch`,
      );

      // <ToolConversionCta> mounted with correct toolId
      assert.ok(html.includes('data-conversion-cta="true"'), `${rel}: missing <ToolConversionCta>`);
      assert.ok(html.includes(`data-cta-tool="${tool.toolId}"`), `${rel}: CTA toolId mismatch`);

      // Static SSR <table> present
      assert.ok(html.includes('<table'), `${rel}: missing static SSR reference table`);

      // /de routing check
      if (loc.code === 'de') {
        assert.ok(html.includes('href="/de#workbench"'), `${rel}: /de header missing /de#workbench`);
        assert.ok(!html.includes('href="/guides/'), `${rel}: /de page links to English /guides/`);
      }

      // Non-English zero English leakage
      if (loc.code !== 'en') {
        assert.ok(!html.includes('>English verified version<'), `${rel}: leaked English verified version`);
        if (nonLatinLocales.has(loc.code)) {
          assert.ok(!html.includes('<h2>FAQ</h2>'), `${rel}: leaked English <h2>FAQ</h2>`);
        }
      }
      if (!['en', 'zh'].includes(loc.code)) {
        assert.ok(html.includes('class="legal-review-note"'), `${rel}: missing reviewNote`);
      }

      // Explicit dir="ltr" on <time> and all numeric/date/time inputs
      assert.match(html, /<time[^>]*datetime="[^"]+"[^>]*dir="ltr"/, `${rel}: <time> missing dir="ltr"`);
      for (const m of html.matchAll(/<input\b[^>]*type="(?:number|date|time)"[^>]*>/g)) {
        assert.ok(m[0].includes('dir="ltr"'), `${rel}: numeric/date/time input missing dir="ltr": ${m[0]}`);
      }

      // Arabic RTL arrow discipline
      if (loc.code === 'ar') {
        const cleaned = html.replace(/<span[^>]*class="[^"]*dir-arrow[^"]*"[^>]*>→<\/span>/g, '');
        const interactiveTags = cleaned.match(/<(?:a|button)\b[^>]*>[\s\S]*?<\/(?:a|button)>/g) || [];
        for (const tag of interactiveTags) {
          assert.ok(!tag.includes('→'), `${rel}: bare RTL arrow in interactive element: ${tag.slice(0, 120)}`);
        }
      }

      // Tool-specific compliance & PR-W4 review regression checks
      if (tool.slug === 'china-30-day-visa-free-checker') {
        const uCopy = UNILATERAL_VISA_I18N[loc.code];
        assert.notEqual(
          uCopy.countriesTableHeaders[1],
          uCopy.policyTableHeaders[0],
          `${rel}: 50-country table column 2 must not reuse policyTableHeaders[0]`,
        );
        assert.ok(
          html.includes(`<th>${uCopy.countriesTableHeaders[0]}</th>`) &&
            html.includes(`<th>${uCopy.countriesTableHeaders[1]}</th>`),
          `${rel}: missing dedicated countriesTableHeaders`,
        );
        assert.doesNotMatch(
          html,
          /<p[^>]*id="u30-deadline"[^>]*dir="ltr"/,
          `${rel}: #u30-deadline <p> must not force whole-line dir="ltr"`,
        );
        if (loc.code === 'ar') {
          assert.ok(html.includes('<bdi dir="ltr">2028-12-31</bdi>'), `${rel}: pure ISO date must use <bdi dir="ltr">`);
          assert.ok(!html.includes('<bdi dir="ltr">30 يوماً / دخول</bdi>'), `${rel}: Arabic duration must not be forced LTR`);
          assert.ok(!html.includes('<bdi dir="ltr">دون تاريخ انتهاء</bdi>'), `${rel}: Arabic open-ended label must not be forced LTR`);
          assert.ok(!html.includes('<bdi dir="ltr">ساري المفعول</bdi>'), `${rel}: Arabic active status must not be forced LTR`);
        }
      }
      if (tool.slug === '12306-ticket-release-calendar') {
        assert.ok(
          html.includes('https://www.highspeed.mtr.com.hk/en/guide/process-departure.html'),
          `${rel}: missing verified MTR process-departure.html S1 URL`,
        );
        assert.ok(
          !html.includes('https://www.highspeed.mtr.com.hk/en/guide/departure.html'),
          `${rel}: stale unverified MTR departure.html URL must be removed`,
        );
      }
      if (tool.slug === 'china-holiday-crowd-calendar') {
        assert.ok(!html.includes('2026-09-25'), `${rel}: must not contain unsourced 2026 Mid-Autumn date`);
        assert.ok(html.includes('heatmap-scroll-wrap'), `${rel}: missing RTL .heatmap-scroll-wrap`);
        assert.ok(html.includes('120'), `${rel}: high-altitude guidance missing China 120 emergency number`);
        // SSR pre-rendered default day grid & regional hazards list (P2-1)
        const dayTileCount = (html.match(/class="heatmap-cell hol-day-tile"/g) || []).length;
        assert.equal(dayTileCount, 11, `${rel}: expected 11 SSR pre-rendered default day tiles in #hol-day-grid`);
        const hazardSection = html.match(/id="hol-hazards-list"[^>]*>([\s\S]*?)<\/ul>/);
        assert.ok(hazardSection && /<li\b/.test(hazardSection[1]), `${rel}: #hol-hazards-list must be SSR pre-rendered`);
        assert.match(
          html,
          /<bdi\b[^>]*dir="ltr"[^>]*>2027-05-08<\/bdi>/,
          `${rel}: #hol-makeup-note must pre-render 2027-05-08 inside <bdi dir="ltr">`,
        );
        if (loc.code === 'ar') {
          const hAr = HOLIDAY_CROWD_I18N.ar;
          assert.match(
            html,
            /<bdi\b[^>]*dir="ltr"[^>]*>2027-05-01 \.\. 2027-05-05<\/bdi>/,
            `${rel}: ISO date range must use <bdi dir="ltr">`,
          );
          assert.doesNotMatch(
            html,
            new RegExp(`<bdi\\b[^>]*dir="ltr"[^>]*>[^<]*${hAr.check2026CircularCell.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`),
            `${rel}: Arabic fallback cell must stay RTL (not wrapped in <bdi dir="ltr">)`,
          );
          assert.doesNotMatch(
            html,
            new RegExp(`<bdi\\b[^>]*dir="ltr"[^>]*>[^<]*${hAr.makeupLabel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`),
            `${rel}: Arabic makeupLabel must stay outside <bdi dir="ltr">`,
          );
        }
      }
      if (tool.slug === 'china-24h-accommodation-registration') {
        const aCopy = ACCOMMODATION_REG_I18N[loc.code];
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing .showcard-zh-lock on Chinese show-cards`);
        assert.ok(html.includes('12367'), `${rel}: missing NIA 12367 hotline`);
        assert.doesNotMatch(
          html,
          /<p[^>]*id="accom-deadline"[^>]*dir="ltr"/,
          `${rel}: #accom-deadline <p> must not force whole-line dir="ltr"`,
        );
        // Localized badge labels must sit outside lang="zh-CN" dir="ltr" container (P1-2)
        const zhLocks = [...html.matchAll(/<div[^>]*class="showcard-zh-lock"[^>]*>([\s\S]*?)<\/div>/g)].map((m) => m[1]);
        assert.equal(zhLocks.length, 2, `${rel}: expected 2 .showcard-zh-lock blocks`);
        for (const block of zhLocks) {
          assert.ok(!block.includes(aCopy.showcardPoliceLabel), `${rel}: police badge must be outside .showcard-zh-lock`);
          assert.ok(!block.includes(aCopy.showcardHostLabel), `${rel}: host badge must be outside .showcard-zh-lock`);
        }
      }
      if (tool.slug === 'china-3c-powerbank-security-checker') {
        assert.ok(html.includes('data-evidence-type="community_experience"'), `${rel}: missing S3 community label`);
      }

      // Zero third-party requests, forbidden VPN/GFW, Anthropic, CJ Agent, support@
      assert.doesNotMatch(
        html,
        /fonts\.googleapis\.com|fonts\.gstatic\.com|googletagmanager|google-analytics|cdn\.jsdelivr|unpkg\.com|cdnjs\.cloudflare/i,
        `${rel}: third-party asset forbidden`,
      );
      assert.doesNotMatch(
        html,
        /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b|\banthropic\b|CJ Agent|support@go2china\.space/i,
        `${rel}: forbidden compliance term found`,
      );
    }
  }
});

test('W4 per-tool JS bundles ≤ 12 KB gzip, zero unsafe DOM sinks & zero forbidden terms in W4 data/libs/scripts', () => {
  const v2Files = fs.readdirSync(path.join(WEB, 'v2'));
  const strictBundleSinkRe =
    /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval|localStorage|sessionStorage|document\.cookie)\b|\bnew\s+Function\s*\(/;
  for (const tool of NEW_5_TOOLS) {
    const file = v2Files.find((f) => f.startsWith(tool.bundlePrefix) && f.endsWith('.js'));
    assert.ok(file, `missing compiled bundle for ${tool.bundlePrefix}`);
    const buf = fs.readFileSync(path.join(WEB, 'v2', file));
    const gzBytes = zlib.gzipSync(buf).length;
    assert.ok(gzBytes <= 12288, `${file} exceeds 12 KB gzip budget (${gzBytes} bytes)`);
    assert.doesNotMatch(buf.toString('utf8'), strictBundleSinkRe, `unsafe sink in compiled bundle ${file}`);
  }
  const sharedUnilateral = v2Files.find((f) => f.startsWith('unilateral-visa.') && f.endsWith('.js'));
  if (sharedUnilateral) {
    const buf = fs.readFileSync(path.join(WEB, 'v2', sharedUnilateral));
    assert.doesNotMatch(buf.toString('utf8'), strictBundleSinkRe, `unsafe sink in ${sharedUnilateral}`);
    const t02Entry = v2Files.find((f) => f.startsWith('UnilateralVisaTool.') && f.endsWith('.js'));
    const combinedGz =
      zlib.gzipSync(buf).length + zlib.gzipSync(fs.readFileSync(path.join(WEB, 'v2', t02Entry))).length;
    assert.ok(combinedGz <= 12288, `T02 combined bundle exceeds 12 KB gzip (${combinedGz} bytes)`);
  }

  const unsafeSinkRe =
    /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\s*[=(]|\b(localStorage|sessionStorage|document\.cookie)\b|\bnew\s+Function\s*\(/;
  const w4CodeFiles = [
    'src/lib/w4-tool-facts.ts',
    'src/lib/unilateral-visa.ts',
    'src/lib/caac-3c-checker.ts',
    'src/lib/rail-12306-calendar.ts',
    'src/lib/holiday-crowd-calendar.ts',
    'src/lib/accommodation-reg.ts',
    'src/scripts/tools/china-30-day-visa-free-checker.client.ts',
    'src/scripts/tools/china-3c-powerbank-security-checker.client.ts',
    'src/scripts/tools/12306-ticket-release-calendar.client.ts',
    'src/scripts/tools/china-holiday-crowd-calendar.client.ts',
    'src/scripts/tools/china-24h-accommodation-registration.client.ts',
  ];
  for (const rel of w4CodeFiles) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, unsafeSinkRe, `unsafe DOM sink or storage call in ${rel}`);
  }

  const forbiddenDataRe = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b|\banthropic\b|support@go2china\.space|CJ Agent/i;
  for (const f of fs.readdirSync(path.join(WEB, 'src/data/tools'))) {
    const src = fs.readFileSync(path.join(WEB, 'src/data/tools', f), 'utf8');
    assert.doesNotMatch(src, forbiddenDataRe, `forbidden term in src/data/tools/${f}`);
  }
});
