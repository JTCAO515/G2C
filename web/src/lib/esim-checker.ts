// Pure client-side compatibility & roaming-cost planning logic for China eSIM / SIM / Roaming.
// Zero external APIs; never publishes unverified carrier prices (all prices are user-editable planning inputs).
// Strictly routes carrier-locked and Mainland China (CH/A) phones to airport physical SIM / pocket Wi-Fi / +86 guidance.

export type DeviceRegionProfile =
  | 'iphone_intl_esim'
  | 'iphone_cn_mainland'
  | 'iphone_hk_macao'
  | 'android_esim'
  | 'other_no_esim';

export type CarrierLockStatus = 'unlocked' | 'locked' | 'unsure';
export type UsageTier = 'light' | 'standard' | 'heavy';

export type EsimVerdictCode =
  | 'esim_ready'
  | 'esim_verify_lock_first'
  | 'blocked_carrier_locked'
  | 'blocked_mainland_cn_no_esim'
  | 'blocked_hk_dual_sim_check'
  | 'blocked_no_esim_hardware';

export interface EsimCheckInput {
  device: DeviceRegionProfile;
  carrierLock: CarrierLockStatus;
  needsPlus86Sms: boolean;
  tripDays: number;
  usageTier: UsageTier;
  homeRoamingDailyUsd: number;
  esimPackEstimateUsd: number;
}

export interface EsimCheckResult {
  verdict: EsimVerdictCode;
  tone: 'ok' | 'warn' | 'info';
  esimSupported: boolean;
  physicalSimFallbackAllowed: boolean;
  recommendAirportPhysicalSim: boolean;
  recommendPocketWifi: boolean;
  recommendPlus86Companion: boolean;
  recommendedDays: number;
  estimatedTotalGb: number;
  suggestedDataTierGb: number;
  homeRoamingTotalUsd: number;
  esimPackEstimateUsd: number;
  estimatedSavingsUsd: number;
}

const DAILY_GB_BY_TIER: Record<UsageTier, number> = {
  light: 0.5,
  standard: 1.0,
  heavy: 2.0,
};

const COMMON_GB_TIERS = [3, 5, 10, 15, 20, 30, 50] as const;

function round2(n: number): number {
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

export function suggestDataTierGb(estimatedGb: number): number {
  for (const tier of COMMON_GB_TIERS) {
    if (estimatedGb <= tier) return tier;
  }
  return 50;
}

export function evaluateEsimReadiness(input: EsimCheckInput): EsimCheckResult {
  const days = Number.isFinite(input.tripDays)
    ? Math.min(90, Math.max(1, Math.round(input.tripDays)))
    : 7;
  // Recommend trip days + 1 buffer day so arrival/departure flights never lose maps or boarding passes.
  const recommendedDays = days + 1;
  const dailyGb = DAILY_GB_BY_TIER[input.usageTier] ?? 1.0;
  const estimatedTotalGb = round2(recommendedDays * dailyGb);
  const suggestedDataTierGb = suggestDataTierGb(estimatedTotalGb);

  const homeDaily = Number.isFinite(input.homeRoamingDailyUsd)
    ? Math.max(0, input.homeRoamingDailyUsd)
    : 10;
  const esimPack = Number.isFinite(input.esimPackEstimateUsd)
    ? Math.max(0, input.esimPackEstimateUsd)
    : 18;

  const homeRoamingTotalUsd = round2(days * homeDaily);
  const esimPackEstimateUsd = round2(esimPack);
  const estimatedSavingsUsd = round2(homeRoamingTotalUsd - esimPackEstimateUsd);

  // 1) Carrier lock blocks BOTH travel eSIM and local mainland physical SIMs.
  if (input.carrierLock === 'locked') {
    return {
      verdict: 'blocked_carrier_locked',
      tone: 'warn',
      esimSupported: false,
      physicalSimFallbackAllowed: false,
      recommendAirportPhysicalSim: false,
      recommendPocketWifi: true,
      recommendPlus86Companion: input.needsPlus86Sms,
      recommendedDays,
      estimatedTotalGb,
      suggestedDataTierGb,
      homeRoamingTotalUsd,
      esimPackEstimateUsd,
      estimatedSavingsUsd,
    };
  }

  // 2) Mainland China CH/A iPhone: dual physical Nano-SIM hardware, no standard eSIM slot.
  if (input.device === 'iphone_cn_mainland') {
    return {
      verdict: 'blocked_mainland_cn_no_esim',
      tone: 'warn',
      esimSupported: false,
      physicalSimFallbackAllowed: true,
      recommendAirportPhysicalSim: true,
      recommendPocketWifi: true,
      recommendPlus86Companion: true,
      recommendedDays,
      estimatedTotalGb,
      suggestedDataTierGb,
      homeRoamingTotalUsd,
      esimPackEstimateUsd,
      estimatedSavingsUsd,
    };
  }

  // 3) Hong Kong / Macao ZA/A iPhone: most models are dual physical SIM without eSIM.
  if (input.device === 'iphone_hk_macao') {
    return {
      verdict: 'blocked_hk_dual_sim_check',
      tone: 'info',
      esimSupported: false,
      physicalSimFallbackAllowed: true,
      recommendAirportPhysicalSim: true,
      recommendPocketWifi: true,
      recommendPlus86Companion: input.needsPlus86Sms,
      recommendedDays,
      estimatedTotalGb,
      suggestedDataTierGb,
      homeRoamingTotalUsd,
      esimPackEstimateUsd,
      estimatedSavingsUsd,
    };
  }

  // 4) Non-eSIM phone / no EID.
  if (input.device === 'other_no_esim') {
    return {
      verdict: 'blocked_no_esim_hardware',
      tone: 'warn',
      esimSupported: false,
      physicalSimFallbackAllowed: true,
      recommendAirportPhysicalSim: true,
      recommendPocketWifi: true,
      recommendPlus86Companion: input.needsPlus86Sms,
      recommendedDays,
      estimatedTotalGb,
      suggestedDataTierGb,
      homeRoamingTotalUsd,
      esimPackEstimateUsd,
      estimatedSavingsUsd,
    };
  }

  // 5) eSIM-capable handset with uncertain carrier lock.
  if (input.carrierLock === 'unsure') {
    return {
      verdict: 'esim_verify_lock_first',
      tone: 'info',
      esimSupported: false,
      physicalSimFallbackAllowed: true,
      recommendAirportPhysicalSim: true,
      recommendPocketWifi: false,
      recommendPlus86Companion: input.needsPlus86Sms,
      recommendedDays,
      estimatedTotalGb,
      suggestedDataTierGb,
      homeRoamingTotalUsd,
      esimPackEstimateUsd,
      estimatedSavingsUsd,
    };
  }

  // 6) Unlocked international iPhone or eSIM-capable Android.
  return {
    verdict: 'esim_ready',
    tone: 'ok',
    esimSupported: true,
    physicalSimFallbackAllowed: true,
    recommendAirportPhysicalSim: input.needsPlus86Sms,
    recommendPocketWifi: false,
    recommendPlus86Companion: input.needsPlus86Sms,
    recommendedDays,
    estimatedTotalGb,
    suggestedDataTierGb,
    homeRoamingTotalUsd,
    esimPackEstimateUsd,
    estimatedSavingsUsd,
  };
}
