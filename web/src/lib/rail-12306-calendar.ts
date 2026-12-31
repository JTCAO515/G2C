// T05: China 12306 15-Day Rail Ticket Release Calendar, Waitlist Waves, Refund/Change Fee Calculator,
// Local-Only Passport Name Format Preview & 20 kg / 130 cm HSR Luggage Checker.
// Pure deterministic TypeScript module (zero DOM, zero network, zero PII upload, zero fabricated station hours).
// Grounded strictly in web/src/data/facts/domains/policies-and-safety.snapshot.json and
// web/src/data/facts/domains/corridors-and-decisions.snapshot.json.

import { shiftIsoDate } from './unilateral-visa.ts';

export type Rail12306Action = 'refund' | 'change_same_or_earlier_day' | 'change_later_date';

export interface RailReleaseInput {
  travelDateIso: string;
  /** Optional HH:MM Beijing time (UTC+8) confirmed by user on 12306; defaults to 08:00 CST start-of-day reminder. */
  stationReleaseHourCst?: string;
}

export interface RailReleaseResult {
  readonly valid: boolean;
  readonly travelDateIso: string;
  readonly releaseDateIso: string | null;
  readonly releaseTimeCst: string;
  readonly isDefaultWindowStart: boolean;
  readonly releaseUtcMs: number | null;
  readonly waitlistWave8dIso: string | null;
  readonly waitlistWave48hIso: string | null;
  readonly waitlistWave24hIso: string | null;
}

export interface RailFeeInput {
  hoursBeforeDeparture: number;
  ticketPriceCny: number;
  action: Rail12306Action;
  isCrossBorderHk: boolean;
}

export interface RailFeeOptionSummary {
  readonly action: Rail12306Action;
  readonly allowed: boolean;
  readonly feePct: number | null;
  readonly feeCny: number | null;
  readonly netBackOrDiffCny: number | null;
  readonly minimumFeeApplied: boolean;
  readonly refundableAfterChange: boolean;
  readonly antiArbitrage5PctNote: boolean;
}

export interface RailFeeResult {
  readonly valid: boolean;
  readonly isCrossBorderHk: boolean;
  readonly hoursBeforeDeparture: number;
  readonly ticketPriceCny: number;
  readonly tierCode:
    | 'invalid'
    | 'cross_border_hk_special'
    | 'gte_8d'
    | '48h_to_8d'
    | '24h_to_48h'
    | 'under_24h'
    | 'after_departure';
  readonly selected: RailFeeOptionSummary;
  readonly comparison: {
    readonly refund: RailFeeOptionSummary;
    readonly changeSameOrEarlier: RailFeeOptionSummary;
    readonly changeLaterDate: RailFeeOptionSummary;
  };
}

export interface PassportNamePreviewResult {
  readonly empty: boolean;
  readonly formattedMrzPreview: string;
  readonly charLength: number;
  readonly exceeds30Chars: boolean;
  readonly hadNonAsciiOrDiacritics: boolean;
  readonly hadHyphenOrPunctuation: boolean;
  readonly hasMiddleNameSpace: boolean;
}

export interface HsrLuggageInput {
  weightKg: number;
  lengthCm: number;
  widthCm: number;
  heightCm: number;
  isCrossBorderHk: boolean;
}

export interface HsrLuggageResult {
  readonly valid: boolean;
  readonly totalSumCm: number;
  readonly weightOver20Kg: boolean;
  readonly sizeOver130CmHsr: boolean;
  readonly sizeOver160CmConventional: boolean;
  readonly hkExcessWeightFeeCny: number;
  readonly passesHsrFreeCarryOn: boolean;
}

export const RAIL_12306_S1_URLS = Object.freeze({
  officialFaqEn: 'https://www.12306.cn/en/faq.html',
  luggageNotice: 'https://kyfw.12306.cn/otn/gonggao/luggage.html',
  refundWarmTips: 'https://mobile.12306.cn/otsmobile/h5/otsbussiness/info/orderWarmTips.html',
  changeAtWindow: 'https://mobile.12306.cn/otsmobile/h5/otsbussiness/info/changeAtWindow.html',
  hkCrossBorder12306: 'https://kyfw.12306.cn/otn/gonggao/gsgxdp.html',
  mtrCrossBorder: 'https://www.highspeed.mtr.com.hk/en/guide/process-departure.html',
  waitlistGuide: 'https://kyfw.12306.cn/otn/view/lineUp_toPay.html',
} as const);

export const STATION_RELEASE_TIME_OPTIONS: readonly string[] = Object.freeze([
  '',
  '08:00',
  '08:30',
  '09:00',
  '09:30',
  '10:00',
  '10:30',
  '11:00',
  '11:30',
  '12:00',
  '12:30',
  '13:00',
  '13:30',
  '14:00',
  '14:30',
  '15:00',
  '15:30',
  '16:00',
  '16:30',
  '17:00',
  '17:30',
  '18:00',
]);

const TIME_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export function calculateRail12306Release(input: RailReleaseInput): RailReleaseResult {
  const travelDateIso = (input.travelDateIso || '').trim();
  // Inclusive 15-day rule (confirmed S1: subtract 14 calendar days, e.g., May 15 -> May 1, Jan 1 2027 -> Dec 18 2026)
  const releaseDateIso = shiftIsoDate(travelDateIso, -14);
  if (!releaseDateIso) {
    return {
      valid: false,
      travelDateIso,
      releaseDateIso: null,
      releaseTimeCst: '08:00',
      isDefaultWindowStart: true,
      releaseUtcMs: null,
      waitlistWave8dIso: null,
      waitlistWave48hIso: null,
      waitlistWave24hIso: null,
    };
  }

  const rawHour = (input.stationReleaseHourCst || '').trim();
  const timeMatch = TIME_RE.exec(rawHour);
  const isDefaultWindowStart = !timeMatch;
  const hh = timeMatch ? Number(timeMatch[1]) : 8;
  const mm = timeMatch ? Number(timeMatch[2]) : 0;
  const releaseTimeCst = `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;

  const [y, mo, da] = releaseDateIso.split('-').map(Number);
  // CST is fixed UTC+8 (no daylight saving time)
  const releaseUtcMs = Date.UTC(y, mo - 1, da, hh - 8, mm, 0);

  return {
    valid: true,
    travelDateIso,
    releaseDateIso,
    releaseTimeCst,
    isDefaultWindowStart,
    releaseUtcMs,
    waitlistWave8dIso: shiftIsoDate(travelDateIso, -8),
    waitlistWave48hIso: shiftIsoDate(travelDateIso, -2),
    waitlistWave24hIso: shiftIsoDate(travelDateIso, -1),
  };
}

function buildOptionSummary(
  action: Rail12306Action,
  price: number,
  allowed: boolean,
  feePct: number | null,
  refundableAfterChange: boolean,
  antiArbitrage5PctNote: boolean,
): RailFeeOptionSummary {
  if (!allowed || feePct === null) {
    return {
      action,
      allowed: false,
      feePct: null,
      feeCny: null,
      netBackOrDiffCny: null,
      minimumFeeApplied: false,
      refundableAfterChange,
      antiArbitrage5PctNote,
    };
  }
  const rawFee = round2((price * feePct) / 100);
  // Mainland 12306 refund fee minimum is RMB 2 when a non-zero refund fee applies.
  const applyMin2 = action === 'refund' && feePct > 0 && rawFee < 2;
  const feeCny = feePct === 0 ? 0 : applyMin2 ? Math.min(price, 2) : rawFee;
  return {
    action,
    allowed: true,
    feePct,
    feeCny,
    netBackOrDiffCny: round2(Math.max(0, price - feeCny)),
    minimumFeeApplied: applyMin2,
    refundableAfterChange,
    antiArbitrage5PctNote,
  };
}

export function calculateRail12306Fee(input: RailFeeInput): RailFeeResult {
  const hours = Number(input.hoursBeforeDeparture);
  const price = Number(input.ticketPriceCny);
  const emptyOption = (action: Rail12306Action): RailFeeOptionSummary =>
    buildOptionSummary(action, 0, false, null, false, false);

  if (!Number.isFinite(hours) || !Number.isFinite(price) || price <= 0) {
    const empty = {
      refund: emptyOption('refund'),
      changeSameOrEarlier: emptyOption('change_same_or_earlier_day'),
      changeLaterDate: emptyOption('change_later_date'),
    };
    return {
      valid: false,
      isCrossBorderHk: Boolean(input.isCrossBorderHk),
      hoursBeforeDeparture: 0,
      ticketPriceCny: 0,
      tierCode: 'invalid',
      selected: empty.refund,
      comparison: empty,
    };
  }

  // Hong Kong West Kowloon cross-border tickets follow separate MTR/12306 rules — never substitute mainland tiers.
  if (input.isCrossBorderHk) {
    const hkEmpty = {
      refund: emptyOption('refund'),
      changeSameOrEarlier: emptyOption('change_same_or_earlier_day'),
      changeLaterDate: emptyOption('change_later_date'),
    };
    return {
      valid: true,
      isCrossBorderHk: true,
      hoursBeforeDeparture: hours,
      ticketPriceCny: round2(price),
      tierCode: 'cross_border_hk_special',
      selected:
        input.action === 'refund'
          ? hkEmpty.refund
          : input.action === 'change_same_or_earlier_day'
            ? hkEmpty.changeSameOrEarlier
            : hkEmpty.changeLaterDate,
      comparison: hkEmpty,
    };
  }

  let tierCode: RailFeeResult['tierCode'];
  let refund: RailFeeOptionSummary;
  let changeSameOrEarlier: RailFeeOptionSummary;
  let changeLaterDate: RailFeeOptionSummary;

  if (hours >= 192) {
    // >= 8 days before departure
    tierCode = 'gte_8d';
    refund = buildOptionSummary('refund', price, true, 0, true, false);
    changeSameOrEarlier = buildOptionSummary('change_same_or_earlier_day', price, true, 0, true, false);
    changeLaterDate = buildOptionSummary('change_later_date', price, true, 0, true, false);
  } else if (hours >= 48) {
    // 48h to < 8d (anti-arbitrage: changing to >=8d out then refunding still triggers 5%)
    tierCode = '48h_to_8d';
    refund = buildOptionSummary('refund', price, true, 5, true, false);
    changeSameOrEarlier = buildOptionSummary('change_same_or_earlier_day', price, true, 0, true, false);
    changeLaterDate = buildOptionSummary('change_later_date', price, true, 0, true, true);
  } else if (hours >= 24) {
    // 24h to < 48h
    tierCode = '24h_to_48h';
    refund = buildOptionSummary('refund', price, true, 10, true, false);
    changeSameOrEarlier = buildOptionSummary('change_same_or_earlier_day', price, true, 0, true, false);
    changeLaterDate = buildOptionSummary('change_later_date', price, true, 5, true, false);
  } else if (hours > 0) {
    // 0h to < 24h
    tierCode = 'under_24h';
    refund = buildOptionSummary('refund', price, true, 20, true, false);
    changeSameOrEarlier = buildOptionSummary('change_same_or_earlier_day', price, true, 0, true, false);
    changeLaterDate = buildOptionSummary('change_later_date', price, true, 15, true, false);
  } else {
    // <= 0h (missed train / after departure): non-refundable; same-day change 0%, later-date change 40%, non-refundable once changed
    tierCode = 'after_departure';
    refund = buildOptionSummary('refund', price, false, null, false, false);
    changeSameOrEarlier = buildOptionSummary('change_same_or_earlier_day', price, true, 0, false, false);
    changeLaterDate = buildOptionSummary('change_later_date', price, true, 40, false, false);
  }

  const selected =
    input.action === 'refund'
      ? refund
      : input.action === 'change_same_or_earlier_day'
        ? changeSameOrEarlier
        : changeLaterDate;

  return {
    valid: true,
    isCrossBorderHk: false,
    hoursBeforeDeparture: hours,
    ticketPriceCny: round2(price),
    tierCode,
    selected,
    comparison: {
      refund,
      changeSameOrEarlier,
      changeLaterDate,
    },
  };
}

// 100% browser-local passport name format preview (zero storage, zero upload).
export function previewPassportNameFormat(input: {
  surname: string;
  givenNames: string;
}): PassportNamePreviewResult {
  const rawSurname = (input.surname || '').trim();
  const rawGiven = (input.givenNames || '').trim();
  if (!rawSurname && !rawGiven) {
    return {
      empty: true,
      formattedMrzPreview: '',
      charLength: 0,
      exceeds30Chars: false,
      hadNonAsciiOrDiacritics: false,
      hadHyphenOrPunctuation: false,
      hasMiddleNameSpace: false,
    };
  }

  const combinedRaw = [rawSurname, rawGiven].filter(Boolean).join(' ');
  const hadNonAsciiOrDiacritics = /[^\x20-\x7E]/.test(combinedRaw);
  const hadHyphenOrPunctuation = /[-'`.,/]/.test(combinedRaw);

  const normalizePart = (s: string) =>
    s
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[-'`.,/]+/g, ' ')
      .replace(/[^A-Za-z\s]/g, '')
      .replace(/\s+/g, ' ')
      .trim()
      .toUpperCase();

  const normSurname = normalizePart(rawSurname);
  const normGiven = normalizePart(rawGiven);
  const formattedMrzPreview = [normSurname, normGiven].filter(Boolean).join(' ');
  const hasMiddleNameSpace = normGiven.includes(' ');

  return {
    empty: formattedMrzPreview.length === 0,
    formattedMrzPreview,
    charLength: formattedMrzPreview.length,
    exceeds30Chars: formattedMrzPreview.length > 30,
    hadNonAsciiOrDiacritics,
    hadHyphenOrPunctuation,
    hasMiddleNameSpace,
  };
}

export function checkHsrLuggage(input: HsrLuggageInput): HsrLuggageResult {
  const weightKg = Number(input.weightKg);
  const lengthCm = Number(input.lengthCm);
  const widthCm = Number(input.widthCm);
  const heightCm = Number(input.heightCm);
  if (
    !Number.isFinite(weightKg) ||
    !Number.isFinite(lengthCm) ||
    !Number.isFinite(widthCm) ||
    !Number.isFinite(heightCm) ||
    weightKg < 0 ||
    lengthCm < 0 ||
    widthCm < 0 ||
    heightCm < 0
  ) {
    return {
      valid: false,
      totalSumCm: 0,
      weightOver20Kg: false,
      sizeOver130CmHsr: false,
      sizeOver160CmConventional: false,
      hkExcessWeightFeeCny: 0,
      passesHsrFreeCarryOn: false,
    };
  }

  const totalSumCm = round2(lengthCm + widthCm + heightCm);
  const weightOver20Kg = weightKg > 20;
  const sizeOver130CmHsr = totalSumCm > 130;
  const sizeOver160CmConventional = totalSumCm > 160;
  const excessKg = weightOver20Kg ? Math.ceil(weightKg - 20) : 0;
  const hkExcessWeightFeeCny = input.isCrossBorderHk ? excessKg * 20 : 0;

  return {
    valid: true,
    totalSumCm,
    weightOver20Kg,
    sizeOver130CmHsr,
    sizeOver160CmConventional,
    hkExcessWeightFeeCny,
    passesHsrFreeCarryOn: !weightOver20Kg && !sizeOver130CmHsr,
  };
}
