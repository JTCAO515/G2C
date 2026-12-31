// T08: China Public Holidays, Make-Up Workdays, Crowd Heatmap & Regional Climate Planner (2026–2027).
// Pure deterministic TypeScript module (zero DOM, zero network, zero fabricated dates).
// CRITICAL SSOT RULE: Only dates verified in web/src/data/facts/domains/corridors-and-decisions.snapshot.json
// are included (all 7 statutory 2027 holidays + verified 2026 Spring Festival, Qingming, May Day, National Day).
// Zero unsourced 2026 dates (e.g., 2026 Mid-Autumn/Dragon Boat) are fabricated.

import { shiftIsoDate } from './unilateral-visa.ts';

export type CrowdTier =
  | 'extreme_red'
  | 'peak_orange'
  | 'makeup_workday_bonus'
  | 'shoulder_green';

export type ClimateRegionId =
  | 'beijing_north'
  | 'shanghai_jiangnan'
  | 'guangzhou_gba'
  | 'chengdu_chongqing'
  | 'yunnan_guizhou'
  | 'harbin_northeast'
  | 'high_altitude_west'
  | 'silk_road_northwest';

export type HolidayKey =
  | 'new_year'
  | 'spring_festival'
  | 'qingming'
  | 'may_day'
  | 'dragon_boat'
  | 'mid_autumn'
  | 'national_day';

export interface VerifiedHolidayWindow {
  readonly id: string;
  readonly year: 2026 | 2027;
  readonly holidayKey: HolidayKey;
  readonly startIso: string;
  readonly endIso: string;
  readonly days: number;
  readonly tier: 'extreme_red' | 'peak_orange';
  readonly makeupWorkdays: readonly string[];
  readonly sourceEntryId: string;
}

export interface TradeFairWindow {
  readonly id: string;
  readonly fairKey: 'canton_fair' | 'ciie_shanghai';
  readonly regionId: ClimateRegionId;
  readonly startIso: string;
  readonly endIso: string;
}

export interface DayHeatmapEntry {
  readonly dateIso: string;
  readonly month: number;
  readonly tier: CrowdTier;
  readonly holidayId: string | null;
  readonly holidayKey: HolidayKey | null;
  readonly isMakeupWorkday: boolean;
  readonly tradeFairKey: 'canton_fair' | 'ciie_shanghai' | null;
  readonly isChunyunShoulder: boolean;
  readonly isSummerSchoolPeak: boolean;
}

export type ClimateHazardCode =
  | 'prime_window'
  | 'spring_dust'
  | 'meiyu_rain'
  | 'typhoon_coast'
  | 'extreme_heat_40c'
  | 'extreme_cold_subzero'
  | 'unheated_damp_winter'
  | 'high_altitude_pacing'
  | 'summer_school_crowds'
  | 'muddy_thaw'
  | 'tibet_summer_flood'
  | 'central_heating_offpeak';

export interface RegionMonthClimate {
  readonly month: number; // 1..12
  readonly comfort: 'prime' | 'caution' | 'extreme';
  readonly hazards: readonly ClimateHazardCode[];
}

export interface HolidayTripEvaluation {
  readonly valid: boolean;
  readonly errorCode?: 'invalid_dates' | 'end_before_start' | 'range_too_long';
  readonly startDateIso: string;
  readonly endDateIso: string;
  readonly regionId: ClimateRegionId;
  readonly totalDays: number;
  readonly overallTier: CrowdTier;
  readonly tone: 'ok' | 'warn' | 'info';
  readonly days: readonly DayHeatmapEntry[];
  readonly overlappingHolidays: readonly VerifiedHolidayWindow[];
  readonly makeupWorkdaysInRange: readonly string[];
  readonly nearbyMakeupBonuses: readonly string[];
  readonly tradeFairsInRange: readonly TradeFairWindow[];
  readonly coveredMonths: readonly number[];
  readonly regionalHazards: readonly ClimateHazardCode[];
  readonly includesHighAltitudeNotice: boolean;
  readonly includes2026UnverifiedHolidayMonth: boolean;
}

// 100% source-backed holiday schedule synced from corridors-and-decisions.snapshot.json.
export const VERIFIED_HOLIDAYS_2026_2027: readonly VerifiedHolidayWindow[] = Object.freeze([
  // 2026 (verified in synced corpus)
  {
    id: 'spring-2026',
    year: 2026,
    holidayKey: 'spring_festival',
    startIso: '2026-02-15',
    endIso: '2026-02-23',
    days: 9,
    tier: 'extreme_red',
    makeupWorkdays: ['2026-02-14', '2026-02-28'],
    sourceEntryId: 'seasonal.crowd.chunyun-spring-festival',
  },
  {
    id: 'qingming-2026',
    year: 2026,
    holidayKey: 'qingming',
    startIso: '2026-04-04',
    endIso: '2026-04-06',
    days: 3,
    tier: 'peak_orange',
    makeupWorkdays: [],
    sourceEntryId: 'seasonal.calendar.spring-mar-may',
  },
  {
    id: 'mayday-2026',
    year: 2026,
    holidayKey: 'may_day',
    startIso: '2026-05-01',
    endIso: '2026-05-05',
    days: 5,
    tier: 'extreme_red',
    makeupWorkdays: ['2026-05-09'],
    sourceEntryId: 'seasonal.crowd.may-day-golden-week',
  },
  {
    id: 'national-2026',
    year: 2026,
    holidayKey: 'national_day',
    startIso: '2026-10-01',
    endIso: '2026-10-07',
    days: 7,
    tier: 'extreme_red',
    makeupWorkdays: ['2026-09-20', '2026-10-10'],
    sourceEntryId: 'seasonal.crowd.national-day-golden-week',
  },
  // 2027 (all 7 statutory holidays verified in synced corpus)
  {
    id: 'newyear-2027',
    year: 2027,
    holidayKey: 'new_year',
    startIso: '2027-01-01',
    endIso: '2027-01-03',
    days: 3,
    tier: 'peak_orange',
    makeupWorkdays: [],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.new-year-2027',
  },
  {
    id: 'spring-2027',
    year: 2027,
    holidayKey: 'spring_festival',
    startIso: '2027-02-05',
    endIso: '2027-02-13',
    days: 9,
    tier: 'extreme_red',
    makeupWorkdays: ['2027-01-31', '2027-02-14'],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.spring-2027',
  },
  {
    id: 'qingming-2027',
    year: 2027,
    holidayKey: 'qingming',
    startIso: '2027-04-03',
    endIso: '2027-04-05',
    days: 3,
    tier: 'peak_orange',
    makeupWorkdays: [],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.qingming-2027',
  },
  {
    id: 'mayday-2027',
    year: 2027,
    holidayKey: 'may_day',
    startIso: '2027-05-01',
    endIso: '2027-05-05',
    days: 5,
    tier: 'extreme_red',
    makeupWorkdays: ['2027-05-08'],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.labor-2027',
  },
  {
    id: 'dragonboat-2027',
    year: 2027,
    holidayKey: 'dragon_boat',
    startIso: '2027-06-09',
    endIso: '2027-06-09',
    days: 1,
    tier: 'peak_orange',
    makeupWorkdays: [],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.dragon-2027',
  },
  {
    id: 'midautumn-2027',
    year: 2027,
    holidayKey: 'mid_autumn',
    startIso: '2027-09-15',
    endIso: '2027-09-15',
    days: 1,
    tier: 'peak_orange',
    makeupWorkdays: [],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.midautumn-2027',
  },
  {
    id: 'national-2027',
    year: 2027,
    holidayKey: 'national_day',
    startIso: '2027-10-01',
    endIso: '2027-10-07',
    days: 7,
    tier: 'extreme_red',
    makeupWorkdays: ['2027-09-26', '2027-10-09'],
    sourceEntryId: 'holidays-crowds-and-weather-calendar.holidays.national-2027',
  },
]);

// S1-verified major trade fairs affecting city hotel rates (Guangzhou Canton Fair & Shanghai CIIE).
export const VERIFIED_TRADE_FAIRS: readonly TradeFairWindow[] = Object.freeze([
  { id: 'canton-2026-p1', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2026-10-15', endIso: '2026-10-19' },
  { id: 'canton-2026-p2', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2026-10-23', endIso: '2026-10-27' },
  { id: 'canton-2026-p3', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2026-10-31', endIso: '2026-11-04' },
  { id: 'canton-2027-p1', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2027-04-15', endIso: '2027-04-19' },
  { id: 'canton-2027-p2', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2027-04-23', endIso: '2027-04-27' },
  { id: 'canton-2027-p3', fairKey: 'canton_fair', regionId: 'guangzhou_gba', startIso: '2027-05-01', endIso: '2027-05-05' },
  { id: 'ciie-2027', fairKey: 'ciie_shanghai', regionId: 'shanghai_jiangnan', startIso: '2027-11-05', endIso: '2027-11-10' },
]);

// Chunyun ~40-day travel rush shoulder windows around 2026 & 2027 Spring Festival.
const CHUNYUN_WINDOWS: ReadonlyArray<readonly [string, string]> = Object.freeze([
  ['2026-02-02', '2026-03-13'],
  ['2027-01-22', '2027-03-02'],
]);

export const CLIMATE_REGION_IDS: readonly ClimateRegionId[] = Object.freeze([
  'beijing_north',
  'shanghai_jiangnan',
  'guangzhou_gba',
  'chengdu_chongqing',
  'yunnan_guizhou',
  'harbin_northeast',
  'high_altitude_west',
  'silk_road_northwest',
]);

// 12-month × 8-region climate comfort & seasonal hazard matrix grounded in seasonal.calendar.* and seasonal.hazard.*.
export const REGIONAL_CLIMATE_MATRIX: Readonly<Record<ClimateRegionId, readonly RegionMonthClimate[]>> =
  Object.freeze({
    beijing_north: [
      { month: 1, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 2, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 3, comfort: 'caution', hazards: ['spring_dust'] },
      { month: 4, comfort: 'prime', hazards: ['spring_dust', 'prime_window'] },
      { month: 5, comfort: 'prime', hazards: ['spring_dust', 'prime_window'] },
      { month: 6, comfort: 'caution', hazards: ['extreme_heat_40c'] },
      { month: 7, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 8, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'prime', hazards: ['prime_window', 'central_heating_offpeak'] },
      { month: 12, comfort: 'caution', hazards: ['central_heating_offpeak'] },
    ],
    shanghai_jiangnan: [
      { month: 1, comfort: 'caution', hazards: ['unheated_damp_winter'] },
      { month: 2, comfort: 'caution', hazards: ['unheated_damp_winter'] },
      { month: 3, comfort: 'prime', hazards: ['prime_window'] },
      { month: 4, comfort: 'prime', hazards: ['prime_window'] },
      { month: 5, comfort: 'prime', hazards: ['prime_window'] },
      { month: 6, comfort: 'extreme', hazards: ['meiyu_rain'] },
      { month: 7, comfort: 'extreme', hazards: ['meiyu_rain', 'extreme_heat_40c', 'typhoon_coast'] },
      { month: 8, comfort: 'extreme', hazards: ['extreme_heat_40c', 'typhoon_coast', 'summer_school_crowds'] },
      { month: 9, comfort: 'caution', hazards: ['typhoon_coast', 'prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'prime', hazards: ['prime_window'] },
      { month: 12, comfort: 'caution', hazards: ['unheated_damp_winter'] },
    ],
    guangzhou_gba: [
      { month: 1, comfort: 'prime', hazards: ['prime_window'] },
      { month: 2, comfort: 'prime', hazards: ['prime_window'] },
      { month: 3, comfort: 'prime', hazards: ['prime_window'] },
      { month: 4, comfort: 'caution', hazards: ['prime_window'] },
      { month: 5, comfort: 'caution', hazards: ['typhoon_coast'] },
      { month: 6, comfort: 'caution', hazards: ['typhoon_coast'] },
      { month: 7, comfort: 'extreme', hazards: ['typhoon_coast', 'extreme_heat_40c', 'summer_school_crowds'] },
      { month: 8, comfort: 'extreme', hazards: ['typhoon_coast', 'extreme_heat_40c', 'summer_school_crowds'] },
      { month: 9, comfort: 'extreme', hazards: ['typhoon_coast'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'prime', hazards: ['prime_window'] },
      { month: 12, comfort: 'prime', hazards: ['prime_window'] },
    ],
    chengdu_chongqing: [
      { month: 1, comfort: 'caution', hazards: ['unheated_damp_winter'] },
      { month: 2, comfort: 'caution', hazards: ['unheated_damp_winter'] },
      { month: 3, comfort: 'prime', hazards: ['prime_window'] },
      { month: 4, comfort: 'prime', hazards: ['prime_window'] },
      { month: 5, comfort: 'prime', hazards: ['prime_window'] },
      { month: 6, comfort: 'caution', hazards: ['meiyu_rain'] },
      { month: 7, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 8, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'prime', hazards: ['prime_window'] },
      { month: 12, comfort: 'caution', hazards: ['unheated_damp_winter'] },
    ],
    yunnan_guizhou: [
      { month: 1, comfort: 'prime', hazards: ['prime_window'] },
      { month: 2, comfort: 'prime', hazards: ['prime_window'] },
      { month: 3, comfort: 'prime', hazards: ['prime_window'] },
      { month: 4, comfort: 'prime', hazards: ['prime_window'] },
      { month: 5, comfort: 'prime', hazards: ['prime_window'] },
      { month: 6, comfort: 'prime', hazards: ['prime_window'] },
      { month: 7, comfort: 'prime', hazards: ['prime_window', 'summer_school_crowds'] },
      { month: 8, comfort: 'prime', hazards: ['prime_window', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'prime', hazards: ['prime_window'] },
      { month: 12, comfort: 'prime', hazards: ['prime_window'] },
    ],
    harbin_northeast: [
      { month: 1, comfort: 'extreme', hazards: ['extreme_cold_subzero'] },
      { month: 2, comfort: 'extreme', hazards: ['extreme_cold_subzero'] },
      { month: 3, comfort: 'caution', hazards: ['muddy_thaw'] },
      { month: 4, comfort: 'caution', hazards: ['muddy_thaw', 'spring_dust'] },
      { month: 5, comfort: 'prime', hazards: ['prime_window'] },
      { month: 6, comfort: 'prime', hazards: ['prime_window'] },
      { month: 7, comfort: 'prime', hazards: ['prime_window', 'summer_school_crowds'] },
      { month: 8, comfort: 'prime', hazards: ['prime_window', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['prime_window'] },
      { month: 10, comfort: 'caution', hazards: ['prime_window'] },
      { month: 11, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 12, comfort: 'extreme', hazards: ['extreme_cold_subzero'] },
    ],
    high_altitude_west: [
      { month: 1, comfort: 'caution', hazards: ['high_altitude_pacing'] },
      { month: 2, comfort: 'caution', hazards: ['high_altitude_pacing'] },
      { month: 3, comfort: 'caution', hazards: ['high_altitude_pacing'] },
      { month: 4, comfort: 'prime', hazards: ['high_altitude_pacing', 'prime_window'] },
      { month: 5, comfort: 'prime', hazards: ['high_altitude_pacing', 'prime_window'] },
      { month: 6, comfort: 'caution', hazards: ['high_altitude_pacing', 'tibet_summer_flood'] },
      { month: 7, comfort: 'caution', hazards: ['high_altitude_pacing', 'tibet_summer_flood', 'summer_school_crowds'] },
      { month: 8, comfort: 'caution', hazards: ['high_altitude_pacing', 'tibet_summer_flood', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['high_altitude_pacing', 'prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['high_altitude_pacing', 'prime_window'] },
      { month: 11, comfort: 'caution', hazards: ['high_altitude_pacing'] },
      { month: 12, comfort: 'caution', hazards: ['high_altitude_pacing'] },
    ],
    silk_road_northwest: [
      { month: 1, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 2, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 3, comfort: 'caution', hazards: ['spring_dust'] },
      { month: 4, comfort: 'caution', hazards: ['spring_dust'] },
      { month: 5, comfort: 'prime', hazards: ['spring_dust', 'prime_window'] },
      { month: 6, comfort: 'caution', hazards: ['extreme_heat_40c'] },
      { month: 7, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 8, comfort: 'extreme', hazards: ['extreme_heat_40c', 'summer_school_crowds'] },
      { month: 9, comfort: 'prime', hazards: ['prime_window'] },
      { month: 10, comfort: 'prime', hazards: ['prime_window'] },
      { month: 11, comfort: 'caution', hazards: ['central_heating_offpeak'] },
      { month: 12, comfort: 'caution', hazards: ['central_heating_offpeak'] },
    ],
  });

export const HOLIDAY_CALENDAR_S1_URLS = Object.freeze({
  bjhd2026:
    'https://en.bjhd.gov.cn/workinginhaidian/supportingservices/publicholidays/202512/t20251211_4797062.shtml',
  beijingGov2027: 'https://english.beijing.gov.cn/latest/news/202611/t20261109_4937887.html',
  stateCouncil2027Mirror: 'https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html',
  ndrcChunyun2027: 'https://www.ndrc.gov.cn/xwdt/dt/sjdt/202612/t20261208_1410459.html',
  cdcHighAltitude:
    'https://www.cdc.gov/yellow-book/hcp/environmental-hazards-risks/high-altitude-travel-and-altitude-illness.html',
} as const);

const MAKEUP_WORKDAYS_SET = new Set<string>(
  VERIFIED_HOLIDAYS_2026_2027.flatMap((h) => h.makeupWorkdays),
);

function inDateRange(iso: string, startIso: string, endIso: string): boolean {
  return iso >= startIso && iso <= endIso;
}

function isSummerSchoolPeak(iso: string): boolean {
  const mmdd = iso.slice(5);
  return mmdd >= '07-10' && mmdd <= '08-25';
}

function isChunyunShoulder(iso: string): boolean {
  return CHUNYUN_WINDOWS.some(([s, e]) => inDateRange(iso, s, e));
}

export function evaluateHolidayTrip(input: {
  startDateIso: string;
  endDateIso: string;
  regionId: ClimateRegionId;
}): HolidayTripEvaluation {
  const startDateIso = (input.startDateIso || '').trim();
  const endDateIso = (input.endDateIso || '').trim();
  const regionId: ClimateRegionId = CLIMATE_REGION_IDS.includes(input.regionId)
    ? input.regionId
    : 'beijing_north';

  const emptyBase: HolidayTripEvaluation = {
    valid: false,
    errorCode: 'invalid_dates',
    startDateIso,
    endDateIso,
    regionId,
    totalDays: 0,
    overallTier: 'shoulder_green',
    tone: 'info',
    days: [],
    overlappingHolidays: [],
    makeupWorkdaysInRange: [],
    nearbyMakeupBonuses: [],
    tradeFairsInRange: [],
    coveredMonths: [],
    regionalHazards: [],
    includesHighAltitudeNotice: regionId === 'high_altitude_west',
    includes2026UnverifiedHolidayMonth: false,
  };

  if (!shiftIsoDate(startDateIso, 0) || !shiftIsoDate(endDateIso, 0)) {
    return emptyBase;
  }
  if (endDateIso < startDateIso) {
    return { ...emptyBase, errorCode: 'end_before_start' };
  }

  const startMs = Date.parse(`${startDateIso}T00:00:00Z`);
  const endMs = Date.parse(`${endDateIso}T00:00:00Z`);
  const totalDays = Math.round((endMs - startMs) / 86_400_000) + 1;
  if (totalDays > 60) {
    return { ...emptyBase, errorCode: 'range_too_long', totalDays };
  }

  const days: DayHeatmapEntry[] = [];
  const holidayIdsHit = new Set<string>();
  const tradeFairIdsHit = new Set<string>();
  const makeupWorkdaysInRange: string[] = [];
  const monthsSet = new Set<number>();

  let hasExtreme = false;
  let hasPeak = false;
  let hasMakeupBonus = false;
  let includes2026UnverifiedHolidayMonth = false;

  for (let i = 0; i < totalDays; i += 1) {
    const dateIso = shiftIsoDate(startDateIso, i)!;
    const year = Number(dateIso.slice(0, 4));
    const month = Number(dateIso.slice(5, 7));
    monthsSet.add(month);

    // 2026 New Year (Jan), Dragon Boat (Jun), Mid-Autumn (Sep) are not hardcoded; prompt user to check 2026 circular.
    if (year === 2026 && (month === 1 || month === 6 || month === 9)) {
      includes2026UnverifiedHolidayMonth = true;
    }

    const matchedHoliday = VERIFIED_HOLIDAYS_2026_2027.find((h) =>
      inDateRange(dateIso, h.startIso, h.endIso),
    );
    const isMakeupWorkday = MAKEUP_WORKDAYS_SET.has(dateIso);
    const matchedFair = VERIFIED_TRADE_FAIRS.find(
      (f) => f.regionId === regionId && inDateRange(dateIso, f.startIso, f.endIso),
    );
    const chunyun = !matchedHoliday && isChunyunShoulder(dateIso);
    const summer = !matchedHoliday && isSummerSchoolPeak(dateIso);

    if (matchedHoliday) holidayIdsHit.add(matchedHoliday.id);
    if (matchedFair) tradeFairIdsHit.add(matchedFair.id);
    if (isMakeupWorkday) makeupWorkdaysInRange.push(dateIso);

    let tier: CrowdTier = 'shoulder_green';
    if (matchedHoliday) {
      tier = matchedHoliday.tier;
    } else if (isMakeupWorkday) {
      tier = 'makeup_workday_bonus';
    } else if (matchedFair || chunyun || summer) {
      tier = 'peak_orange';
    }

    if (tier === 'extreme_red') hasExtreme = true;
    else if (tier === 'peak_orange') hasPeak = true;
    else if (tier === 'makeup_workday_bonus') hasMakeupBonus = true;

    days.push({
      dateIso,
      month,
      tier,
      holidayId: matchedHoliday ? matchedHoliday.id : null,
      holidayKey: matchedHoliday ? matchedHoliday.holidayKey : null,
      isMakeupWorkday,
      tradeFairKey: matchedFair ? matchedFair.fairKey : null,
      isChunyunShoulder: chunyun,
      isSummerSchoolPeak: summer,
    });
  }

  const overlappingHolidays = VERIFIED_HOLIDAYS_2026_2027.filter((h) => holidayIdsHit.has(h.id));
  const tradeFairsInRange = VERIFIED_TRADE_FAIRS.filter((f) => tradeFairIdsHit.has(f.id));

  // Find nearby make-up workdays within ±7 days of trip bounds (excluding ones already inside range)
  const windowStart = shiftIsoDate(startDateIso, -7) || startDateIso;
  const windowEnd = shiftIsoDate(endDateIso, 7) || endDateIso;
  const inRangeSet = new Set(makeupWorkdaysInRange);
  const nearbyMakeupBonuses = Array.from(MAKEUP_WORKDAYS_SET)
    .filter((d) => !inRangeSet.has(d) && inDateRange(d, windowStart, windowEnd))
    .sort();

  const coveredMonths = Array.from(monthsSet).sort((a, b) => a - b);
  const hazardSet = new Set<ClimateHazardCode>();
  for (const m of coveredMonths) {
    const entry = REGIONAL_CLIMATE_MATRIX[regionId].find((r) => r.month === m);
    if (entry) {
      for (const h of entry.hazards) hazardSet.add(h);
    }
  }

  const overallTier: CrowdTier = hasExtreme
    ? 'extreme_red'
    : hasPeak
      ? 'peak_orange'
      : hasMakeupBonus
        ? 'makeup_workday_bonus'
        : 'shoulder_green';

  const tone: 'ok' | 'warn' | 'info' =
    overallTier === 'extreme_red'
      ? 'warn'
      : overallTier === 'peak_orange'
        ? 'info'
        : 'ok';

  return {
    valid: true,
    startDateIso,
    endDateIso,
    regionId,
    totalDays,
    overallTier,
    tone,
    days,
    overlappingHolidays,
    makeupWorkdaysInRange,
    nearbyMakeupBonuses,
    tradeFairsInRange,
    coveredMonths,
    regionalHazards: Array.from(hazardSet),
    includesHighAltitudeNotice: regionId === 'high_altitude_west',
    includes2026UnverifiedHolidayMonth,
  };
}
