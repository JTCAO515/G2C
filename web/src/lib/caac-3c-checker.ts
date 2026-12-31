// T03: China 3C Power Bank (CAAC 2025-06-28), Domestic Flight & High-Speed Rail Security Checker.
// Pure deterministic TypeScript module (zero DOM, zero network, zero PII upload).
// Grounded strictly in web/src/data/facts/domains/policies-and-safety.snapshot.json and
// web/src/data/facts/domains/services-and-channels.snapshot.json.

export type Clear3cMarkOption = 'yes' | 'no' | 'faded';
export type RecalledBatchOption = 'no' | 'yes' | 'unsure';
export type BatteryInputMode = 'wh' | 'mah';

export interface Caac3cInput {
  hasDomesticChinaFlight: boolean;
  hasInternationalFlightOnly: boolean;
  hasHighSpeedRail: boolean;
  hasClear3cMark: Clear3cMarkOption;
  isRecalledBatch: RecalledBatchOption;
  inputMode: BatteryInputMode;
  whValue?: number;
  mahValue?: number;
  voltageV?: number;
  unitCount: number;
  carriesLighterOrMatches: boolean;
  carriesAerosolMl?: number;
  carriesBladeMm?: number;
}

export type CaacPowerBankVerdict =
  | 'prohibited_unlabeled'
  | 'prohibited_over_160wh'
  | 'prohibited_recalled_batch'
  | 'blocked_domestic_flight_3c'
  | 'prohibited_over_2_units_100_160wh'
  | 'airline_approval_required_max_2'
  | 'caution_unit_count_over_2'
  | 'pass_intl_and_rail_no_domestic_3c'
  | 'pass_carryon_only';

export type ItemSecurityStatus = 'allowed' | 'restricted' | 'blocked';

export interface AccompanyingItemVerdict {
  readonly item: 'lighter' | 'aerosol' | 'blade';
  readonly flightStatus: ItemSecurityStatus;
  readonly hsrStatus: ItemSecurityStatus;
  readonly value: number | boolean;
}

export interface Caac3cResult {
  readonly verdict: CaacPowerBankVerdict;
  readonly tone: 'ok' | 'warn' | 'info';
  readonly computedWh: number | null;
  readonly unlabeled: boolean;
  readonly domesticFlightAllowed: boolean;
  readonly intlFlightAllowed: boolean;
  readonly hsrAllowed: boolean;
  readonly requiresAirlineApproval: boolean;
  readonly checkedBaggageAlwaysForbidden: true;
  readonly inflightUseAlwaysForbidden: true;
  readonly itemVerdicts: readonly AccompanyingItemVerdict[];
  readonly showCommunityFallback: boolean;
}

export interface PowerBankReferenceRow {
  readonly mah: number;
  readonly voltageV: number;
  readonly wh: number;
  readonly flightRuleKey: 'no_approval' | 'airline_approval' | 'prohibited';
  readonly hsrRuleKey: 'allowed_100wh' | 'prohibited_over_100wh';
}

export const POWER_BANK_REFERENCE_TABLE: readonly PowerBankReferenceRow[] = Object.freeze([
  { mah: 5000, voltageV: 3.7, wh: 18.5, flightRuleKey: 'no_approval', hsrRuleKey: 'allowed_100wh' },
  { mah: 10000, voltageV: 3.7, wh: 37.0, flightRuleKey: 'no_approval', hsrRuleKey: 'allowed_100wh' },
  { mah: 20000, voltageV: 3.7, wh: 74.0, flightRuleKey: 'no_approval', hsrRuleKey: 'allowed_100wh' },
  { mah: 27000, voltageV: 3.7, wh: 99.9, flightRuleKey: 'no_approval', hsrRuleKey: 'allowed_100wh' },
  { mah: 30000, voltageV: 3.7, wh: 111.0, flightRuleKey: 'airline_approval', hsrRuleKey: 'prohibited_over_100wh' },
  { mah: 50000, voltageV: 3.7, wh: 185.0, flightRuleKey: 'prohibited', hsrRuleKey: 'prohibited_over_100wh' },
]);

export const CAAC_3C_S1_URLS = Object.freeze({
  caacDirective: 'https://www.caac.gov.cn/PHONE/XWZX/MHYW/202506/t20250626_227805.html',
  beijingGovNotice: 'https://english.beijing.gov.cn/latest/news/202506/t20250628_4131163.html',
  shanghaiGovNotice:
    'https://english.shanghai.gov.cn/en-MobileAndInternet/20250807/163f513d5ed343efb1932932cad43a68.html',
  nraRailCatalog: 'https://www.nra.gov.cn/xxgk/gkml/ztjg/gfzd/zcjd/202205/t20220527_326567.shtml',
} as const);

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export function computeBatteryWh(input: {
  inputMode: BatteryInputMode;
  whValue?: number;
  mahValue?: number;
  voltageV?: number;
}): number | null {
  if (input.inputMode === 'wh') {
    const wh = Number(input.whValue);
    if (!Number.isFinite(wh) || wh <= 0) return null;
    return round2(wh);
  }
  const mah = Number(input.mahValue);
  const rawV = input.voltageV === undefined || input.voltageV === null ? 3.7 : Number(input.voltageV);
  const voltage = Number.isFinite(rawV) && rawV > 0 ? rawV : 3.7;
  if (!Number.isFinite(mah) || mah <= 0) return null;
  return round2((mah * voltage) / 1000);
}

export function evaluateCaac3cSecurity(input: Caac3cInput): Caac3cResult {
  const computedWh = computeBatteryWh(input);
  const unlabeled = computedWh === null;
  const unitCount = Math.max(1, Math.floor(Number(input.unitCount) || 1));

  const aerosolMl = Math.max(0, Number(input.carriesAerosolMl) || 0);
  const bladeMm = Math.max(0, Number(input.carriesBladeMm) || 0);

  const itemVerdicts: AccompanyingItemVerdict[] = [
    {
      item: 'lighter',
      flightStatus: input.carriesLighterOrMatches ? 'blocked' : 'allowed',
      hsrStatus: input.carriesLighterOrMatches ? 'restricted' : 'allowed',
      value: input.carriesLighterOrMatches,
    },
    {
      item: 'aerosol',
      flightStatus: aerosolMl === 0 ? 'allowed' : aerosolMl <= 100 ? 'restricted' : 'blocked',
      hsrStatus: aerosolMl === 0 ? 'allowed' : aerosolMl <= 150 ? 'restricted' : 'blocked',
      value: aerosolMl,
    },
    {
      item: 'blade',
      flightStatus: bladeMm === 0 ? 'allowed' : 'blocked',
      hsrStatus: bladeMm === 0 ? 'allowed' : bladeMm <= 60 ? 'restricted' : 'blocked',
      value: bladeMm,
    },
  ];

  // 1) Unlabeled / missing Wh rating -> prohibited everywhere
  if (unlabeled || computedWh === null) {
    return {
      verdict: 'prohibited_unlabeled',
      tone: 'warn',
      computedWh: null,
      unlabeled: true,
      domesticFlightAllowed: false,
      intlFlightAllowed: false,
      hsrAllowed: false,
      requiresAirlineApproval: false,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: true,
    };
  }

  // 2) > 160 Wh -> strictly prohibited on all flights and HSR
  if (computedWh > 160) {
    return {
      verdict: 'prohibited_over_160wh',
      tone: 'warn',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: false,
      intlFlightAllowed: false,
      hsrAllowed: false,
      requiresAirlineApproval: false,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: true,
    };
  }

  // 3) Explicitly recalled batch -> prohibited on flights (and unsafe for rail)
  if (input.isRecalledBatch === 'yes') {
    return {
      verdict: 'prohibited_recalled_batch',
      tone: 'warn',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: false,
      intlFlightAllowed: false,
      hsrAllowed: false,
      requiresAirlineApproval: false,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: true,
    };
  }

  const has3cIssue = input.hasClear3cMark !== 'yes' || input.isRecalledBatch !== 'no';
  const hsrEnergyOk = computedWh <= 100;

  // 4) Mainland domestic flight redline: CAAC 2025-06-28 mandatory clear 3C mark + non-recalled batch
  if (input.hasDomesticChinaFlight && has3cIssue) {
    return {
      verdict: 'blocked_domestic_flight_3c',
      tone: 'warn',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: false,
      intlFlightAllowed: computedWh <= 160 && unitCount <= 2,
      hsrAllowed: hsrEnergyOk,
      requiresAirlineApproval: computedWh > 100,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: true,
    };
  }

  // 5) 100 Wh < computedWh <= 160 Wh: airline approval required (max 2 units), NOT allowed on China HSR (>100Wh)
  if (computedWh > 100) {
    if (unitCount > 2) {
      return {
        verdict: 'prohibited_over_2_units_100_160wh',
        tone: 'warn',
        computedWh,
        unlabeled: false,
        domesticFlightAllowed: false,
        intlFlightAllowed: false,
        hsrAllowed: false,
        requiresAirlineApproval: true,
        checkedBaggageAlwaysForbidden: true,
        inflightUseAlwaysForbidden: true,
        itemVerdicts,
        showCommunityFallback: true,
      };
    }

    return {
      verdict: 'airline_approval_required_max_2',
      tone: 'warn',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: !has3cIssue,
      intlFlightAllowed: true,
      hsrAllowed: false,
      requiresAirlineApproval: true,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: input.hasHighSpeedRail,
    };
  }

  // 6) <= 100 Wh, > 2 units on flight itinerary -> caution unit cap
  if (unitCount > 2 && (input.hasDomesticChinaFlight || input.hasInternationalFlightOnly)) {
    return {
      verdict: 'caution_unit_count_over_2',
      tone: 'warn',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: false,
      intlFlightAllowed: false,
      hsrAllowed: true,
      requiresAirlineApproval: false,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: false,
    };
  }

  // 7) <= 100 Wh, NO domestic China flight, but missing/faded 3C mark (direct international flight / HSR only)
  if (!input.hasDomesticChinaFlight && has3cIssue) {
    return {
      verdict: 'pass_intl_and_rail_no_domestic_3c',
      tone: 'info',
      computedWh,
      unlabeled: false,
      domesticFlightAllowed: false,
      intlFlightAllowed: true,
      hsrAllowed: true,
      requiresAirlineApproval: false,
      checkedBaggageAlwaysForbidden: true,
      inflightUseAlwaysForbidden: true,
      itemVerdicts,
      showCommunityFallback: true,
    };
  }

  // 8) Clear 3C, non-recalled, <= 100 Wh, <= 2 units -> pass (carry-on only, switched off in-flight)
  return {
    verdict: 'pass_carryon_only',
    tone: 'ok',
    computedWh,
    unlabeled: false,
    domesticFlightAllowed: true,
    intlFlightAllowed: true,
    hsrAllowed: true,
    requiresAirlineApproval: false,
    checkedBaggageAlwaysForbidden: true,
    inflightUseAlwaysForbidden: true,
    itemVerdicts,
    showCommunityFallback: false,
  };
}
