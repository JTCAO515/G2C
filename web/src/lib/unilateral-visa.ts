// T02: China 30-Day Unilateral Visa-Free (50 Countries: 49 Extended to 2028-12-31 + Brunei),
// Bilateral Mutual Visa-Free Treaties (30d / 90-in-180d) & Hainan 30-Day Regional Eligibility Checker.
// Pure deterministic TypeScript module (zero DOM, zero network, zero PII upload).
// Grounded strictly in web/src/data/facts/arrival_rules.snapshot.json and
// web/src/data/facts/domains/transit-hubs-and-ports-240h.snapshot.json.

export type UnilateralPassportType = 'ordinary' | 'diplomatic_service' | 'emergency_temp';
export type UnilateralTravelPurpose =
  | 'tourism_business_family_exchange_transit'
  | 'work_study_journalism';

export interface UnilateralVisaInput {
  countryCode: string;
  passportType: UnilateralPassportType;
  purpose: UnilateralTravelPurpose;
  entryDateIso?: string;
  stayDays: number;
  priorDaysInLast180?: number;
}

export type UnilateralVisaStatus =
  | 'invalid_input'
  | 'visa_or_consulate_required_passport'
  | 'visa_or_consulate_required_purpose'
  | 'unilateral_30d_eligible'
  | 'unilateral_brunei_open_ended'
  | 'unilateral_over_30d_visa_required'
  | 'bilateral_mutual_check_180d'
  | 'bilateral_mutual_limit_exceeded'
  | 'transit_240h_fallback'
  | 'hainan_regional_only'
  | 'check_official_embassy';

export interface UnilateralVisaResult {
  readonly status: UnilateralVisaStatus;
  readonly tone: 'ok' | 'warn' | 'info';
  readonly eligibleForMainland30d: boolean;
  readonly countryCode: string;
  readonly policyGroup:
    | 'unilateral_49_extended'
    | 'unilateral_brunei'
    | 'bilateral_mutual'
    | 'transit_240h'
    | 'hainan_regional'
    | 'other';
  readonly stayDays: number;
  readonly maxStayDays: number | null;
  readonly validFrom: string | null;
  readonly validUntil: string | null;
  readonly clockStartIso: string | null;
  readonly exitDeadlineIso: string | null;
  readonly exitDeadlineUtcMs: number | null;
  readonly cumulative180Days: number | null;
  readonly remaining180DaysAfterTrip: number | null;
  readonly transit240hAlsoEligible: boolean;
  readonly hainanRegionalEligible: boolean;
  readonly officialUrls: readonly string[];
}

// 49 countries extended through 2028-12-31 (47 base + UK & Canada effective 2026-02-17) + Brunei (open-ended) = 50 total.
export const UNILATERAL_30D_REGIONS = Object.freeze({
  europe_35: Object.freeze([
    'AD', 'AT', 'BE', 'BG', 'HR', 'CY', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU', 'IS', 'IE',
    'IT', 'LV', 'LI', 'LU', 'MT', 'MC', 'ME', 'NL', 'MK', 'NO', 'PL', 'PT', 'RO', 'RU', 'SK',
    'SI', 'ES', 'SE', 'CH', 'GB',
  ] as const),
  asia_7: Object.freeze(['BH', 'BN', 'JP', 'KW', 'OM', 'KR', 'SA'] as const),
  americas_6: Object.freeze(['AR', 'BR', 'CA', 'CL', 'PE', 'UY'] as const),
  oceania_2: Object.freeze(['AU', 'NZ'] as const),
} as const);

export const UNILATERAL_50_COUNTRY_CODES: readonly string[] = Object.freeze([
  ...UNILATERAL_30D_REGIONS.europe_35,
  ...UNILATERAL_30D_REGIONS.asia_7,
  ...UNILATERAL_30D_REGIONS.americas_6,
  ...UNILATERAL_30D_REGIONS.oceania_2,
]);

export const UK_CANADA_CODES = new Set<string>(['GB', 'CA']);
export const UNILATERAL_50_SET = new Set<string>(UNILATERAL_50_COUNTRY_CODES);

// Representative permanent bilateral mutual visa-free ordinary-passport treaty countries
// synced from transit240h.policy.mutual-visa-free-ordinary-passports-2026.
export const BILATERAL_MUTUAL_COUNTRY_CODES: readonly string[] = Object.freeze([
  'SG', 'TH', 'MY', 'AE', 'KZ', 'GE', 'QA', 'AZ', 'RS', 'MV', 'BY', 'AM', 'UZ', 'BA',
  'AG', 'SM', 'BS', 'BB', 'GD', 'DM', 'EC', 'SR', 'MU', 'SC', 'FJ', 'TO', 'WS', 'SB',
]);
export const BILATERAL_MUTUAL_SET = new Set<string>(BILATERAL_MUTUAL_COUNTRY_CODES);

// Countries in the 57-country 240h transit list (arrival_rules.snapshot.json, NIA 2026-08-20).
export const TRANSIT_240H_57_SET = new Set<string>([
  'AL', 'AR', 'AU', 'AT', 'BY', 'BE', 'BA', 'BR', 'BN', 'BG', 'CA', 'CL', 'HR', 'CY', 'CZ',
  'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU', 'IS', 'ID', 'IE', 'IT', 'JP', 'KG', 'LV', 'LT',
  'LU', 'MT', 'MX', 'MC', 'ME', 'NL', 'NZ', 'MK', 'NO', 'PL', 'PT', 'QA', 'RO', 'RU', 'RS',
  'SG', 'SK', 'SI', 'KR', 'ES', 'SE', 'CH', 'UA', 'AE', 'GB', 'US', 'VN',
]);

// Hainan 30-day regional visa-free dedicated countries (59 baseline + 20 added Dec 18, 2026 under NIA No. 9 of 2026 -> 81 dedicated / 108 combined).
// Subset of non-unilateral / non-bilateral countries explicitly verifiable from synced facts.
export const HAINAN_REGIONAL_EXTRA_CODES: readonly string[] = Object.freeze([
  'US', 'MX', 'ID', 'CZ', 'LT', 'UA', 'AL', 'PH',
  // 20 countries added effective 2026-12-18 (NIA Announcement No. 9 of 2026)
  'MD', 'LA', 'TL', 'NP', 'JO', 'PG', 'CK', 'FM', 'VU', 'NU',
  'NR', 'KI', 'TT', 'NI', 'BO', 'GY', 'JM', 'TN', 'TZ', 'ZM',
]);
export const HAINAN_REGIONAL_SET = new Set<string>([
  ...UNILATERAL_50_COUNTRY_CODES,
  ...BILATERAL_MUTUAL_COUNTRY_CODES,
  ...HAINAN_REGIONAL_EXTRA_CODES,
]);

// Complete selector list (all verified countries across unilateral, bilateral, 240h transit & Dec 2026 Hainan expansion).
export const ALL_CHECKER_COUNTRY_CODES: readonly string[] = Object.freeze(
  Array.from(
    new Set<string>([
      ...UNILATERAL_50_COUNTRY_CODES,
      ...BILATERAL_MUTUAL_COUNTRY_CODES,
      ...Array.from(TRANSIT_240H_57_SET),
      ...HAINAN_REGIONAL_EXTRA_CODES,
    ]),
  ).sort(),
);

export const UNILATERAL_S1_URLS = Object.freeze({
  mfa49Extension: 'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html',
  nia49Extension: 'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html',
  nia50FaqBrunei: 'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html',
  niaEnUnilateral: 'https://en.nia.gov.cn/n147418/n147463/c243290/content.html',
  mfaConsular: 'https://cs.mfa.gov.cn/',
  niaTransit240h: 'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html',
  niaHainan: 'https://en.nia.gov.cn/n147413/c166543/content.html',
  niaArrivalCardWarning: 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html',
} as const);

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

export function shiftIsoDate(isoDate: string, deltaDays: number): string | null {
  const m = ISO_DATE_RE.exec((isoDate || '').trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const probe = new Date(Date.UTC(year, month - 1, day));
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    return null;
  }
  const shifted = new Date(probe.getTime() + deltaDays * 86_400_000);
  const y = shifted.getUTCFullYear();
  const mo = String(shifted.getUTCMonth() + 1).padStart(2, '0');
  const da = String(shifted.getUTCDate()).padStart(2, '0');
  return `${y}-${mo}-${da}`;
}

export function cstEndOfDayUtcMs(isoDate: string): number | null {
  const m = ISO_DATE_RE.exec((isoDate || '').trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  // 23:59:00 CST (UTC+8) = 15:59:00 UTC on the same date
  return Date.UTC(year, month - 1, day, 15, 59, 0);
}

export function evaluateUnilateralVisa(input: UnilateralVisaInput): UnilateralVisaResult {
  const cc = (input.countryCode || '').trim().toUpperCase();
  const stayDays = Math.floor(Number(input.stayDays));
  const priorDays = Math.max(0, Math.floor(Number(input.priorDaysInLast180 || 0)));

  const baseInvalid: UnilateralVisaResult = {
    status: 'invalid_input',
    tone: 'info',
    eligibleForMainland30d: false,
    countryCode: cc,
    policyGroup: 'other',
    stayDays: Number.isFinite(stayDays) ? stayDays : 0,
    maxStayDays: null,
    validFrom: null,
    validUntil: null,
    clockStartIso: null,
    exitDeadlineIso: null,
    exitDeadlineUtcMs: null,
    cumulative180Days: null,
    remaining180DaysAfterTrip: null,
    transit240hAlsoEligible: false,
    hainanRegionalEligible: false,
    officialUrls: [UNILATERAL_S1_URLS.mfaConsular, UNILATERAL_S1_URLS.niaEnUnilateral],
  };

  if (!cc || !Number.isFinite(stayDays) || stayDays < 1 || stayDays > 365) {
    return baseInvalid;
  }

  const isUnilateral = UNILATERAL_50_SET.has(cc);
  const isBrunei = cc === 'BN';
  const isBilateral = BILATERAL_MUTUAL_SET.has(cc);
  const isTransit240h = TRANSIT_240H_57_SET.has(cc);
  const isHainan = HAINAN_REGIONAL_SET.has(cc);

  const policyGroup: UnilateralVisaResult['policyGroup'] = isBrunei
    ? 'unilateral_brunei'
    : isUnilateral
      ? 'unilateral_49_extended'
      : isBilateral
        ? 'bilateral_mutual'
        : isTransit240h
          ? 'transit_240h'
          : isHainan
            ? 'hainan_regional'
            : 'other';

  // Fail-closed #1: Non-ordinary passports (diplomatic, service, emergency, temporary, BNO/ETD)
  if (input.passportType !== 'ordinary') {
    return {
      ...baseInvalid,
      status: 'visa_or_consulate_required_passport',
      tone: 'warn',
      countryCode: cc,
      policyGroup,
      stayDays,
      transit240hAlsoEligible: isTransit240h,
      hainanRegionalEligible: isHainan,
      officialUrls: [UNILATERAL_S1_URLS.mfaConsular, UNILATERAL_S1_URLS.nia50FaqBrunei],
    };
  }

  // Fail-closed #2: Work, study, journalism or other prior-approval purposes
  if (input.purpose === 'work_study_journalism') {
    return {
      ...baseInvalid,
      status: 'visa_or_consulate_required_purpose',
      tone: 'warn',
      countryCode: cc,
      policyGroup,
      stayDays,
      transit240hAlsoEligible: isTransit240h,
      hainanRegionalEligible: isHainan,
      officialUrls: [UNILATERAL_S1_URLS.mfaConsular, UNILATERAL_S1_URLS.niaEnUnilateral],
    };
  }

  const clockStartIso = input.entryDateIso ? shiftIsoDate(input.entryDateIso, 1) : null;
  const exitDeadlineIso = input.entryDateIso ? shiftIsoDate(input.entryDateIso, 30) : null;
  const exitDeadlineUtcMs = exitDeadlineIso ? cstEndOfDayUtcMs(exitDeadlineIso) : null;

  // Branch 1: 50-country 30-day unilateral visa-free (49 extended to 2028-12-31 + Brunei open-ended)
  if (isUnilateral) {
    const validFrom = UK_CANADA_CODES.has(cc) ? '2026-02-17' : null;
    const validUntil = isBrunei ? null : '2028-12-31';
    const urls = isBrunei
      ? [UNILATERAL_S1_URLS.nia50FaqBrunei, UNILATERAL_S1_URLS.niaEnUnilateral]
      : [
          UNILATERAL_S1_URLS.mfa49Extension,
          UNILATERAL_S1_URLS.nia49Extension,
          UNILATERAL_S1_URLS.niaEnUnilateral,
        ];

    if (stayDays <= 30) {
      return {
        status: isBrunei ? 'unilateral_brunei_open_ended' : 'unilateral_30d_eligible',
        tone: 'ok',
        eligibleForMainland30d: true,
        countryCode: cc,
        policyGroup,
        stayDays,
        maxStayDays: 30,
        validFrom,
        validUntil,
        clockStartIso,
        exitDeadlineIso,
        exitDeadlineUtcMs,
        cumulative180Days: null,
        remaining180DaysAfterTrip: null,
        transit240hAlsoEligible: isTransit240h,
        hainanRegionalEligible: isHainan,
        officialUrls: urls,
      };
    }

    return {
      status: 'unilateral_over_30d_visa_required',
      tone: 'warn',
      eligibleForMainland30d: false,
      countryCode: cc,
      policyGroup,
      stayDays,
      maxStayDays: 30,
      validFrom,
      validUntil,
      clockStartIso: null,
      exitDeadlineIso: null,
      exitDeadlineUtcMs: null,
      cumulative180Days: null,
      remaining180DaysAfterTrip: null,
      transit240hAlsoEligible: isTransit240h,
      hainanRegionalEligible: isHainan,
      officialUrls: [...urls, UNILATERAL_S1_URLS.mfaConsular],
    };
  }

  // Branch 2: Bilateral mutual visa-free treaties (typical 30d single stay / 90d in any 180d period)
  if (isBilateral) {
    const cumulative180Days = priorDays + stayDays;
    const remaining180DaysAfterTrip = 90 - cumulative180Days;
    const withinLimit = stayDays <= 30 && cumulative180Days <= 90;

    return {
      status: withinLimit ? 'bilateral_mutual_check_180d' : 'bilateral_mutual_limit_exceeded',
      tone: withinLimit ? 'ok' : 'warn',
      eligibleForMainland30d: withinLimit,
      countryCode: cc,
      policyGroup,
      stayDays,
      maxStayDays: 30,
      validFrom: null,
      validUntil: null,
      clockStartIso: withinLimit ? clockStartIso : null,
      exitDeadlineIso: withinLimit ? exitDeadlineIso : null,
      exitDeadlineUtcMs: withinLimit ? exitDeadlineUtcMs : null,
      cumulative180Days,
      remaining180DaysAfterTrip,
      transit240hAlsoEligible: isTransit240h,
      hainanRegionalEligible: isHainan,
      officialUrls: [UNILATERAL_S1_URLS.mfaConsular, UNILATERAL_S1_URLS.niaEnUnilateral],
    };
  }

  // Branch 3: Not in 50 unilateral or bilateral mutual, but eligible for 57-country 240h transit (e.g., US, MX, ID, CZ, LT, UA, VN, KG, AL)
  if (isTransit240h) {
    return {
      status: 'transit_240h_fallback',
      tone: 'info',
      eligibleForMainland30d: false,
      countryCode: cc,
      policyGroup,
      stayDays,
      maxStayDays: 10,
      validFrom: null,
      validUntil: null,
      clockStartIso: null,
      exitDeadlineIso: null,
      exitDeadlineUtcMs: null,
      cumulative180Days: null,
      remaining180DaysAfterTrip: null,
      transit240hAlsoEligible: true,
      hainanRegionalEligible: isHainan,
      officialUrls: isHainan
        ? [UNILATERAL_S1_URLS.niaTransit240h, UNILATERAL_S1_URLS.niaHainan, UNILATERAL_S1_URLS.mfaConsular]
        : [UNILATERAL_S1_URLS.niaTransit240h, UNILATERAL_S1_URLS.mfaConsular],
    };
  }

  // Branch 4: Hainan 30-day regional visa-free only (e.g. newly added Dec 18, 2026 countries like NP, LA, JO, JM, BO)
  if (isHainan) {
    return {
      status: 'hainan_regional_only',
      tone: 'info',
      eligibleForMainland30d: false,
      countryCode: cc,
      policyGroup,
      stayDays,
      maxStayDays: 30,
      validFrom: null,
      validUntil: null,
      clockStartIso: stayDays <= 30 ? clockStartIso : null,
      exitDeadlineIso: stayDays <= 30 ? exitDeadlineIso : null,
      exitDeadlineUtcMs: stayDays <= 30 ? exitDeadlineUtcMs : null,
      cumulative180Days: null,
      remaining180DaysAfterTrip: null,
      transit240hAlsoEligible: false,
      hainanRegionalEligible: true,
      officialUrls: [UNILATERAL_S1_URLS.niaHainan, UNILATERAL_S1_URLS.mfaConsular],
    };
  }

  // Branch 5: Other / unlisted passport -> Fail-closed check embassy/MFA
  return {
    ...baseInvalid,
    status: 'check_official_embassy',
    tone: 'info',
    countryCode: cc,
    policyGroup: 'other',
    stayDays,
    officialUrls: [UNILATERAL_S1_URLS.mfaConsular, UNILATERAL_S1_URLS.niaEnUnilateral],
  };
}
