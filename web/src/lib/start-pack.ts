// Canonical ADR-0006 Trip Pass matrix & ADR-0018 China Ready Starter Pack ($34.99) catalog.
// Pure static TypeScript data — SKU IDs, names, prices & perks aligned 1:1 with backend/cj_api/commerce/trip_pass.py.

export interface Adr0018SplitItem {
  code: string;
  label: string;
  priceUsd: string;
  amountMinor: number;
  category: 'physical_connectivity' | 'digital_pass';
  fulfillmentChannel: string;
  morNote: string;
}

export interface TripPassOffer {
  skuId: string;
  appleProductId: string;
  name: string;
  durationLabel: string;
  priceUsd: string;
  amountMinor: number;
  billingModel: 'One-time Pass (no auto-renewal)' | 'Annual (cancel anytime)';
  seats: number;
  badge?: string;
  summary: string;
  esimCouponUsd: number;
  esimCouponCount: number;
  transferCouponUsd: number;
}

export const CHINA_READY_STARTER_PACK = Object.freeze({
  skuId: 'china_ready_starter_pack',
  name: 'China Ready Starter Pack',
  tagline: '15-Day 10GB Mainland China eSIM + 14-Day Go2China Explorer Pass',
  totalPriceUsd: '34.99',
  totalMinor: 3499,
  currency: 'USD',
  standaloneValueUsd: '39.98',
  bundleSavingsUsd: '4.99',
  esimCompatibilityRequired: true,
  splitItems: Object.freeze<Adr0018SplitItem[]>([
    {
      code: 'esim_15d_10gb_hk_sg',
      label: '15-Day 10GB Mainland China Roaming eSIM (HK/SG Exit)',
      priceUsd: '19.99',
      amountMinor: 1999,
      category: 'physical_connectivity',
      fulfillmentChannel: 'External telecom eSIM supplier (QR + LPA activation)',
      morNote: 'Fulfilled as a separate physical/connectivity line item under HK entity; strictly segregated from digital Pass ledger (ADR-0018).',
    },
    {
      code: 'pass_explorer_14d',
      label: '14-Day Go2China Explorer Trip Pass (Non-Renewing)',
      priceUsd: '15.00',
      amountMinor: 1500,
      category: 'digital_pass',
      fulfillmentChannel: 'Instant web-to-app entitlement sync via single-use QR',
      morNote: 'Web-originated digital Pass ($4.99 bundle discount vs $19.99 standalone). Unlocks member $5 eSIM + $8 airport pickup coupons.',
    },
  ]),
});

export const TRIP_PASS_MATRIX: readonly TripPassOffer[] = Object.freeze([
  {
    skuId: 'pass_sprint_7d',
    appleProductId: 'space.go2china.app.pass.sprint7d',
    name: '7-Day Sprint Pass',
    durationLabel: '7 days',
    priceUsd: '11.99',
    amountMinor: 1199,
    billingModel: 'One-time Pass (no auto-renewal)',
    seats: 1,
    summary: 'Built for 144h/240h transit layovers and short city breaks.',
    esimCouponUsd: 5,
    esimCouponCount: 1,
    transferCouponUsd: 8,
  },
  {
    skuId: 'pass_explorer_14d',
    appleProductId: 'space.go2china.app.pass.explorer14d',
    name: '14-Day Explorer Pass',
    durationLabel: '14 days',
    priceUsd: '19.99',
    amountMinor: 1999,
    billingModel: 'One-time Pass (no auto-renewal)',
    seats: 1,
    badge: 'Most Popular',
    summary: 'Matches the typical 2-week multi-city China itinerary with full Lio AI, menu scan & offline pack.',
    esimCouponUsd: 5,
    esimCouponCount: 1,
    transferCouponUsd: 8,
  },
  {
    skuId: 'pass_explorer_30d',
    appleProductId: 'space.go2china.app.pass.explorer30d',
    name: '30-Day Explorer Pass',
    durationLabel: '30 days',
    priceUsd: '29.99',
    amountMinor: 2999,
    billingModel: 'One-time Pass (no auto-renewal)',
    seats: 1,
    summary: 'Aligns with China’s 30-day unilateral visa-free stay across 4–6 cities.',
    esimCouponUsd: 5,
    esimCouponCount: 1,
    transferCouponUsd: 8,
  },
  {
    skuId: 'pass_duo_14d',
    appleProductId: 'space.go2china.app.pass.duo14d',
    name: 'Duo 14-Day Pass',
    durationLabel: '14 days · 2 seats',
    priceUsd: '34.99',
    amountMinor: 3499,
    billingModel: 'One-time Pass (no auto-renewal)',
    seats: 2,
    summary: 'Shared couple or friends pass (2-seat companion binding) with two $5 eSIM coupons plus one $8 airport pickup coupon.',
    esimCouponUsd: 5,
    esimCouponCount: 2,
    transferCouponUsd: 8,
  },
  {
    skuId: 'pass_guardian_14d',
    appleProductId: 'space.go2china.app.pass.guardian14d',
    name: 'Guardian VIP Pass',
    durationLabel: '14 days · Priority',
    priceUsd: '49.99',
    amountMinor: 4999,
    billingModel: 'One-time Pass (no auto-renewal)',
    seats: 1,
    summary: 'Full Explorer Pass plus 5× 24/7 bilingual human remote support (hotel check-in, restaurant, rail & lost-item assistance).',
    esimCouponUsd: 5,
    esimCouponCount: 1,
    transferCouponUsd: 8,
  },
  {
    skuId: 'pass_business_annual',
    appleProductId: 'space.go2china.app.pass.business_annual',
    name: 'China Business Annual',
    durationLabel: '365 days',
    priceUsd: '59.99',
    amountMinor: 5999,
    billingModel: 'Annual (cancel anytime)',
    seats: 1,
    summary: 'Year-round access for Canton Fair, Shenzhen/Shanghai sourcing & multi-trip expense receipt packs.',
    esimCouponUsd: 5,
    esimCouponCount: 1,
    transferCouponUsd: 8,
  },
]);
