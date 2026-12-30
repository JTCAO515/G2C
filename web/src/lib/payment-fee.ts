// Pure overseas-card fee estimator backed by Tenpay's verified Weixin Pay rule
// (knowledge/visitor/entries/mainland-basics.json -> visitor.mainland.mobile-pay-foreign-card).
//
// Factual honesty rule:
// - Weixin Pay: Tenpay waives the international card fee on purchases <= RMB 200 and charges
//   3% of the FULL purchase amount above RMB 200 (checked 2026-12-26).
// - Alipay: live overseas-card fee schedule is NOT verified in Go2China's dataset. Only compute
//   an Alipay scenario when the caller explicitly passes a user-entered custom rate/threshold.

export const WEIXIN_WAIVER_THRESHOLD_RMB = 200;
export const WEIXIN_STANDARD_FEE_RATE = 0.03;

export interface FeeCalcInput {
  amountRmb: number;
  bankFxRatePct?: number; // Optional user-entered issuer foreign-transaction fee (%)
  alipayCustomEnabled?: boolean;
  alipayCustomThresholdRmb?: number;
  alipayCustomRatePct?: number;
}

export interface FeeBreakdown {
  valid: boolean;
  amountRmb: number;
  bankFxFeeRmb: number;
  weixin: {
    waived: boolean;
    appFeeRmb: number;
    totalRmb: number;
    splitCount: number;
    splitAppFeeRmb: number;
    splitSavingsRmb: number;
  };
  alipaySimulation: {
    active: boolean;
    thresholdRmb: number;
    ratePct: number;
    waived: boolean;
    appFeeRmb: number;
    totalRmb: number;
  } | null;
}

function round2(n: number): number {
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

export function calculatePaymentFees(input: FeeCalcInput): FeeBreakdown {
  const amount = Number(input.amountRmb);
  if (!Number.isFinite(amount) || amount <= 0) {
    return {
      valid: false,
      amountRmb: 0,
      bankFxFeeRmb: 0,
      weixin: {
        waived: true,
        appFeeRmb: 0,
        totalRmb: 0,
        splitCount: 0,
        splitAppFeeRmb: 0,
        splitSavingsRmb: 0,
      },
      alipaySimulation: null,
    };
  }

  const fxPct = Number.isFinite(Number(input.bankFxRatePct)) && Number(input.bankFxRatePct) >= 0
    ? Math.min(Number(input.bankFxRatePct), 15)
    : 0;
  const bankFxFeeRmb = round2(amount * (fxPct / 100));

  const weixinWaived = amount <= WEIXIN_WAIVER_THRESHOLD_RMB;
  const weixinFee = weixinWaived ? 0 : round2(amount * WEIXIN_STANDARD_FEE_RATE);
  const splitCount = Math.ceil(amount / WEIXIN_WAIVER_THRESHOLD_RMB);
  const splitAppFeeRmb = 0;
  const splitSavingsRmb = round2(weixinFee - splitAppFeeRmb);

  let alipaySimulation: FeeBreakdown['alipaySimulation'] = null;
  if (input.alipayCustomEnabled) {
    const rawThreshold = Number(input.alipayCustomThresholdRmb);
    const rawRate = Number(input.alipayCustomRatePct);
    if (Number.isFinite(rawThreshold) && rawThreshold >= 0 && Number.isFinite(rawRate) && rawRate >= 0) {
      const clampedRate = Math.min(rawRate, 15);
      const waived = amount <= rawThreshold;
      const appFeeRmb = waived ? 0 : round2(amount * (clampedRate / 100));
      alipaySimulation = {
        active: true,
        thresholdRmb: rawThreshold,
        ratePct: clampedRate,
        waived,
        appFeeRmb,
        totalRmb: round2(amount + appFeeRmb + bankFxFeeRmb),
      };
    }
  }

  return {
    valid: true,
    amountRmb: round2(amount),
    bankFxFeeRmb,
    weixin: {
      waived: weixinWaived,
      appFeeRmb: weixinFee,
      totalRmb: round2(amount + weixinFee + bankFxFeeRmb),
      splitCount,
      splitAppFeeRmb,
      splitSavingsRmb,
    },
    alipaySimulation,
  };
}

export const WEIXIN_REFERENCE_AMOUNTS = [50, 150, 200, 201, 300, 500, 1000, 2000] as const;

export interface TripBudgetExpenseItem {
  label: string;
  amountRmb: number;
  count: number;
}

export interface TripBudgetSummary {
  totalTransactions: number;
  totalSpendRmb: number;
  unsplitWeixinFeeRmb: number;
  bankFxFeeRmb: number;
  unsplitTotalRmb: number;
  potentialSplitSavingsRmb: number;
  chargeableTransactions: number;
  waivedTransactions: number;
}

export function calculateTripBudgetFees(
  items: readonly TripBudgetExpenseItem[],
  bankFxRatePct = 0,
): TripBudgetSummary {
  const fxPct = Number.isFinite(Number(bankFxRatePct)) && Number(bankFxRatePct) >= 0
    ? Math.min(Number(bankFxRatePct), 15)
    : 0;

  let totalTransactions = 0;
  let totalSpendRmb = 0;
  let unsplitWeixinFeeRmb = 0;
  let chargeableTransactions = 0;
  let waivedTransactions = 0;

  for (const raw of items) {
    const amt = Number(raw.amountRmb);
    const cnt = Math.max(0, Math.min(100, Math.round(Number(raw.count) || 0)));
    if (!Number.isFinite(amt) || amt <= 0 || cnt <= 0) continue;

    const single = calculatePaymentFees({ amountRmb: amt, bankFxRatePct: 0 });
    totalTransactions += cnt;
    totalSpendRmb += amt * cnt;
    unsplitWeixinFeeRmb += single.weixin.appFeeRmb * cnt;
    if (single.weixin.waived) waivedTransactions += cnt;
    else chargeableTransactions += cnt;
  }

  const roundedSpend = round2(totalSpendRmb);
  const roundedWeixinFee = round2(unsplitWeixinFeeRmb);
  const bankFxFeeRmb = round2(roundedSpend * (fxPct / 100));

  return {
    totalTransactions,
    totalSpendRmb: roundedSpend,
    unsplitWeixinFeeRmb: roundedWeixinFee,
    bankFxFeeRmb,
    unsplitTotalRmb: round2(roundedSpend + roundedWeixinFee + bankFxFeeRmb),
    potentialSplitSavingsRmb: roundedWeixinFee,
    chargeableTransactions,
    waivedTransactions,
  };
}
