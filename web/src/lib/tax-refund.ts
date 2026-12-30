// Pure calculation logic for China's Departure Tax Refund (离境退税) policy.
// Anchored to official State Taxation Administration / MOFCOM policy updates verified 2026-12-26:
//   - Minimum same-day same-shop purchase: RMB 200 (lowered from RMB 500 on 26 April 2025)
//   - Standard VAT refund rate: 11% (for 13% VAT general retail goods); 8% (for 9% VAT goods)
//   - Tax refund agency handling fee: typically 2% of the tax-inclusive invoice amount (user-adjustable)
//   - Cash refund cap: RMB 20,000 (raised from RMB 10,000 on 26 April 2025); bank transfer / card / Alipay above RMB 20,000
//   - Departure deadline: within 90 days (standard airport refund) or within 28 days (refund-upon-purchase / 即买即退)
//   - Customs physical inspection (from 1 July 2026): random under RMB 10,000; every claim RMB 10,000+

export const TAX_REFUND_MIN_PURCHASE_RMB = 200;
export const TAX_REFUND_CASH_CAP_RMB = 20000;
export const TAX_REFUND_MANDATORY_INSPECTION_RMB = 10000;
export const TAX_REFUND_DEFAULT_AGENCY_FEE_PCT = 2;
export const TAX_REFUND_STANDARD_RATE_PCT = 11;
export const TAX_REFUND_REDUCED_RATE_PCT = 8;
export const TAX_REFUND_STANDARD_DAYS = 90;
export const TAX_REFUND_INSTANT_DAYS = 28;
export const TAX_REFUND_MAX_STAY_DAYS = 183;
export const TAX_REFUND_POLICY_CHECKED_ON = '2026-12-26';

export type TaxRefundRate = 11 | 8;
export type TaxRefundMode = 'airport_standard' | 'instant_in_store';
export type TaxRefundPayoutMethod = 'cash' | 'transfer';

export interface TaxRefundInput {
  purchaseAmountRmb: number;
  refundRatePct?: TaxRefundRate;
  agencyFeePct?: number;
  mode?: TaxRefundMode;
  payoutMethod?: TaxRefundPayoutMethod;
  fxRateToHome?: number;
}

export interface TaxRefundResult {
  valid: boolean;
  eligible: boolean;
  purchaseAmountRmb: number;
  shortfallRmb: number;
  refundRatePct: TaxRefundRate;
  agencyFeePct: number;
  effectiveNetRatePct: number;
  grossRefundRmb: number;
  agencyFeeRmb: number;
  netRefundRmb: number;
  netRefundHome: number | null;
  cashAllowed: boolean;
  effectivePayout: TaxRefundPayoutMethod;
  requiresMandatoryCustomsInspection: boolean;
  departureDeadlineDays: number;
  instantPreAuthRequired: boolean;
}

export const TAX_REFUND_REFERENCE_AMOUNTS = [200, 500, 1000, 5000, 10000, 25000, 250000] as const;

function round2(n: number): number {
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

export function calculateTaxRefund(input: TaxRefundInput): TaxRefundResult {
  const amount = Number.isFinite(input.purchaseAmountRmb) ? Math.max(0, input.purchaseAmountRmb) : 0;
  const refundRatePct: TaxRefundRate = input.refundRatePct === 8 ? 8 : 11;
  const rawAgency = Number.isFinite(input.agencyFeePct)
    ? (input.agencyFeePct as number)
    : TAX_REFUND_DEFAULT_AGENCY_FEE_PCT;
  const agencyFeePct = Math.min(refundRatePct, Math.max(0, rawAgency));
  const mode: TaxRefundMode = input.mode === 'instant_in_store' ? 'instant_in_store' : 'airport_standard';
  const requestedPayout: TaxRefundPayoutMethod = input.payoutMethod === 'cash' ? 'cash' : 'transfer';
  const fx = Number.isFinite(input.fxRateToHome) && (input.fxRateToHome as number) > 0
    ? (input.fxRateToHome as number)
    : null;

  if (amount <= 0) {
    return {
      valid: false,
      eligible: false,
      purchaseAmountRmb: 0,
      shortfallRmb: TAX_REFUND_MIN_PURCHASE_RMB,
      refundRatePct,
      agencyFeePct,
      effectiveNetRatePct: round2(refundRatePct - agencyFeePct),
      grossRefundRmb: 0,
      agencyFeeRmb: 0,
      netRefundRmb: 0,
      netRefundHome: null,
      cashAllowed: true,
      effectivePayout: requestedPayout,
      requiresMandatoryCustomsInspection: false,
      departureDeadlineDays: mode === 'instant_in_store' ? TAX_REFUND_INSTANT_DAYS : TAX_REFUND_STANDARD_DAYS,
      instantPreAuthRequired: mode === 'instant_in_store',
    };
  }

  const eligible = amount >= TAX_REFUND_MIN_PURCHASE_RMB;
  const shortfallRmb = eligible ? 0 : round2(TAX_REFUND_MIN_PURCHASE_RMB - amount);
  const grossRefundRmb = eligible ? round2(amount * (refundRatePct / 100)) : 0;
  const agencyFeeRmb = eligible ? round2(amount * (agencyFeePct / 100)) : 0;
  const netRefundRmb = eligible ? round2(Math.max(0, grossRefundRmb - agencyFeeRmb)) : 0;
  const effectiveNetRatePct = eligible ? round2((netRefundRmb / amount) * 100) : round2(refundRatePct - agencyFeePct);
  const cashAllowed = netRefundRmb <= TAX_REFUND_CASH_CAP_RMB;
  const effectivePayout: TaxRefundPayoutMethod =
    requestedPayout === 'cash' && cashAllowed ? 'cash' : 'transfer';
  const requiresMandatoryCustomsInspection = amount >= TAX_REFUND_MANDATORY_INSPECTION_RMB;

  return {
    valid: true,
    eligible,
    purchaseAmountRmb: round2(amount),
    shortfallRmb,
    refundRatePct,
    agencyFeePct: round2(agencyFeePct),
    effectiveNetRatePct,
    grossRefundRmb,
    agencyFeeRmb,
    netRefundRmb,
    netRefundHome: fx !== null && eligible ? round2(netRefundRmb * fx) : null,
    cashAllowed,
    effectivePayout,
    requiresMandatoryCustomsInspection,
    departureDeadlineDays: mode === 'instant_in_store' ? TAX_REFUND_INSTANT_DAYS : TAX_REFUND_STANDARD_DAYS,
    instantPreAuthRequired: mode === 'instant_in_store',
  };
}

export const TAX_REFUND_COUNTER_CARD = Object.freeze({
  zh: '请帮我开离境退税单（退税申请单），这是我的护照，谢谢！',
  pinyin: 'Qǐng bāng wǒ kāi líjìng tuìshuìdān (tuìshuì shēnqǐngdān), zhè shì wǒ de hùzhào, xièxie!',
  customsReminderZh: '托运行李前请先到机场海关退税验核柜台核验未拆封商品并盖章。',
});

export interface InstantRefundDeadlineResult {
  valid: boolean;
  purchaseDateIso: string;
  deadlineDateIso: string | null;
  deadlineDays: number;
  reminderUtcMs: number | null;
}

export function calculateInstantRefundDeadline(
  purchaseDateIso: string,
  mode: TaxRefundMode = 'instant_in_store',
): InstantRefundDeadlineResult {
  const deadlineDays = mode === 'instant_in_store' ? TAX_REFUND_INSTANT_DAYS : TAX_REFUND_STANDARD_DAYS;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((purchaseDateIso || '').trim());
  if (!m) {
    return { valid: false, purchaseDateIso: '', deadlineDateIso: null, deadlineDays, reminderUtcMs: null };
  }
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  const check = new Date(Date.UTC(y, mo - 1, d));
  if (check.getUTCFullYear() !== y || check.getUTCMonth() !== mo - 1 || check.getUTCDate() !== d) {
    return { valid: false, purchaseDateIso: '', deadlineDateIso: null, deadlineDays, reminderUtcMs: null };
  }
  const pad = (n: number) => String(n).padStart(2, '0');
  const deadlineDate = new Date(Date.UTC(y, mo - 1, d + deadlineDays));
  const deadlineDateIso = `${deadlineDate.getUTCFullYear()}-${pad(deadlineDate.getUTCMonth() + 1)}-${pad(deadlineDate.getUTCDate())}`;
  // Set calendar reminder 2 days before the deadline at 09:00 CST (01:00 UTC)
  const reminderDate = new Date(Date.UTC(y, mo - 1, d + Math.max(1, deadlineDays - 2), 1, 0, 0));
  return {
    valid: true,
    purchaseDateIso: `${y}-${pad(mo)}-${pad(d)}`,
    deadlineDateIso,
    deadlineDays,
    reminderUtcMs: reminderDate.getTime(),
  };
}

/**
 * China Customs outbound RMB cash carry cap is RMB 20,000 per traveler.
 * Flag a border cash-carry reminder whenever cash payout is selected (or refund nears/exceeds RMB 20,000).
 */
export function requiresCashCarryBorderNotice(
  netRefundRmb: number,
  payoutMethod: TaxRefundPayoutMethod,
): boolean {
  if (!Number.isFinite(netRefundRmb) || netRefundRmb <= 0) return false;
  return payoutMethod === 'cash' || netRefundRmb >= 10000;
}
