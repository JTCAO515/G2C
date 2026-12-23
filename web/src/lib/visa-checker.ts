// Pure visa-free & 240-hour transit eligibility evaluator backed by arrival_rules.v1.json.
// Zero DOM dependencies so both Astro client islands and offline Node unit tests reuse the exact logic.

export interface OfficialSource {
  url: string;
  publisher: { zh: string; en: string };
  published?: string;
}

export interface ArrivalPolicy {
  id: string;
  kind: string;
  max_stay_days: number;
  valid_from: string | null;
  valid_until: string | null;
  checked_at: string;
  summary: { zh: string; en: string };
  not_covered: { zh: string; en: string };
  sources: OfficialSource[];
}

export interface ArrivalCountry {
  code: string;
  name: { zh: string; en: string };
  policies: string[];
  otherwise: string;
  checked_at: string;
}

export interface ArrivalRulesData {
  data_version: number;
  checked_at: string;
  review_every_days: number;
  official_fallback: OfficialSource[];
  policies: ArrivalPolicy[];
  countries: ArrivalCountry[];
  arrival_card: {
    checked_at: string;
    summary: { zh: string; en: string };
    sources: OfficialSource[];
  };
}

export type OnwardAnswer = 'yes' | 'no' | 'unsure';

export type VisaOutcomeCode =
  | 'invalid_input'
  | 'visa_free_30d'
  | 'visa_free_30d_plus_transit'
  | 'transit_240h'
  | 'transit_conditional'
  | 'transit_conditional_check_official'
  | 'transit_roundtrip_check_official'
  | 'visa_required_roundtrip'
  | 'visa_required_long_stay'
  | 'check_official';

export interface VisaEvaluationResult {
  code: VisaOutcomeCode;
  countryCode: string;
  countryNameEn: string;
  stayDays: number;
  policyIds: string[];
  maxStayDays: number | null;
  validFrom: string | null;
  validUntil: string | null;
  checkedAt: string;
  sources: OfficialSource[];
  requiresOnwardTicket: boolean;
  hasRegionLimit: boolean;
  transitEligibleIfOnward: boolean;
}

function dedupeSources(list: OfficialSource[]): OfficialSource[] {
  const seen = new Set<string>();
  const out: OfficialSource[] = [];
  for (const s of list) {
    if (!seen.has(s.url)) {
      seen.add(s.url);
      out.push(s);
    }
  }
  return out;
}

export function evaluateVisaEligibility(
  input: { countryCode: string; stayDays: number; onwardToThirdRegion: OnwardAnswer },
  rules: ArrivalRulesData,
): VisaEvaluationResult {
  const rawCode = (input.countryCode || '').trim().toUpperCase();
  const stayDays = Number(input.stayDays);
  const onward = input.onwardToThirdRegion;

  if (!rawCode || !Number.isFinite(stayDays) || stayDays < 1 || !Number.isInteger(stayDays)) {
    return {
      code: 'invalid_input',
      countryCode: rawCode,
      countryNameEn: '',
      stayDays: Number.isFinite(stayDays) ? stayDays : 0,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const policyMap = new Map<string, ArrivalPolicy>();
  for (const p of rules.policies) {
    policyMap.set(p.id, p);
  }

  if (rawCode === 'OTHER') {
    return {
      code: 'check_official',
      countryCode: 'OTHER',
      countryNameEn: 'Other passport',
      stayDays,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const country = rules.countries.find((c) => c.code === rawCode);
  if (!country) {
    return {
      code: 'check_official',
      countryCode: rawCode,
      countryNameEn: rawCode,
      stayDays,
      policyIds: [],
      maxStayDays: null,
      validFrom: null,
      validUntil: null,
      checkedAt: rules.checked_at,
      sources: rules.official_fallback,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  const matched = country.policies
    .map((id) => policyMap.get(id))
    .filter((p): p is ArrivalPolicy => Boolean(p));

  const visaFreePolicy = matched.find((p) => p.kind === 'visa_free') || null;
  const transitPolicy = matched.find((p) => p.kind === 'transit') || null;

  if (visaFreePolicy) {
    const sources = dedupeSources([
      ...visaFreePolicy.sources,
      ...(transitPolicy ? transitPolicy.sources : []),
      ...rules.official_fallback,
    ]);
    if (stayDays <= visaFreePolicy.max_stay_days) {
      const hasBoth = Boolean(transitPolicy && stayDays <= transitPolicy.max_stay_days && onward === 'yes');
      return {
        code: hasBoth ? 'visa_free_30d_plus_transit' : 'visa_free_30d',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: hasBoth && transitPolicy ? [visaFreePolicy.id, transitPolicy.id] : [visaFreePolicy.id],
        maxStayDays: visaFreePolicy.max_stay_days,
        validFrom: visaFreePolicy.valid_from,
        validUntil: visaFreePolicy.valid_until,
        checkedAt: country.checked_at || visaFreePolicy.checked_at,
        sources,
        requiresOnwardTicket: false,
        hasRegionLimit: false,
        transitEligibleIfOnward: Boolean(transitPolicy),
      };
    }

    return {
      code: 'visa_required_long_stay',
      countryCode: country.code,
      countryNameEn: country.name.en,
      stayDays,
      policyIds: matched.map((p) => p.id),
      maxStayDays: visaFreePolicy.max_stay_days,
      validFrom: visaFreePolicy.valid_from,
      validUntil: visaFreePolicy.valid_until,
      checkedAt: country.checked_at || visaFreePolicy.checked_at,
      sources,
      requiresOnwardTicket: false,
      hasRegionLimit: false,
      transitEligibleIfOnward: false,
    };
  }

  if (transitPolicy) {
    const sources = dedupeSources([...transitPolicy.sources, ...rules.official_fallback]);
    if (stayDays > transitPolicy.max_stay_days) {
      return {
        code: 'visa_required_long_stay',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: false,
      };
    }

    if (onward === 'no') {
      const checkBilateral = country.otherwise === 'check_official';
      return {
        code: checkBilateral ? 'transit_roundtrip_check_official' : 'visa_required_roundtrip',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: true,
      };
    }

    if (onward === 'unsure') {
      const checkBilateral = country.otherwise === 'check_official';
      return {
        code: checkBilateral ? 'transit_conditional_check_official' : 'transit_conditional',
        countryCode: country.code,
        countryNameEn: country.name.en,
        stayDays,
        policyIds: [transitPolicy.id],
        maxStayDays: transitPolicy.max_stay_days,
        validFrom: transitPolicy.valid_from,
        validUntil: transitPolicy.valid_until,
        checkedAt: country.checked_at || transitPolicy.checked_at,
        sources,
        requiresOnwardTicket: true,
        hasRegionLimit: true,
        transitEligibleIfOnward: true,
      };
    }

    return {
      code: 'transit_240h',
      countryCode: country.code,
      countryNameEn: country.name.en,
      stayDays,
      policyIds: [transitPolicy.id],
      maxStayDays: transitPolicy.max_stay_days,
      validFrom: transitPolicy.valid_from,
      validUntil: transitPolicy.valid_until,
      checkedAt: country.checked_at || transitPolicy.checked_at,
      sources,
      requiresOnwardTicket: true,
      hasRegionLimit: true,
      transitEligibleIfOnward: true,
    };
  }

  return {
    code: 'check_official',
    countryCode: country.code,
    countryNameEn: country.name.en,
    stayDays,
    policyIds: [],
    maxStayDays: null,
    validFrom: null,
    validUntil: null,
    checkedAt: country.checked_at || rules.checked_at,
    sources: rules.official_fallback,
    requiresOnwardTicket: false,
    hasRegionLimit: false,
    transitEligibleIfOnward: false,
  };
}
