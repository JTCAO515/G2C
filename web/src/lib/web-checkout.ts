// Isolated-CSP dual-channel web checkout helpers (Airwallex HK USD primary + Stripe HK/US)
// aligned 1:1 with backend/cj_api/commerce/web_checkout.py and genuine ISO/IEC 18004 QR encoding.

import { encodeQrCodeIso18004 } from '../../chat/qr-iso18004.js';

export type WebPaymentRail = 'airwallex_hk' | 'stripe_hk' | 'stripe_us';

export interface CheckoutSkuOption {
  skuId: string;
  name: string;
  priceUsd: string;
  amountMinor: number;
  currency: 'USD';
  requiresEsimAck: boolean;
  summary: string;
  splitLines: Array<{ label: string; priceUsd: string; note: string }>;
}

export const WEB_CHECKOUT_SKUS: readonly CheckoutSkuOption[] = Object.freeze([
  {
    skuId: 'china_ready_starter_pack',
    name: 'China Ready Starter Pack',
    priceUsd: '34.99',
    amountMinor: 3499,
    currency: 'USD',
    requiresEsimAck: true,
    summary: '15-Day 10GB Mainland China eSIM + 14-Day Go2China Explorer Pass',
    splitLines: [
      {
        label: '15-Day 10GB Mainland China Roaming eSIM (HK/SG Exit)',
        priceUsd: '19.99',
        note: 'Fulfilled as a separate physical/connectivity line item under HK entity; strictly segregated from digital Pass ledger (ADR-0018).',
      },
      {
        label: '14-Day Go2China Explorer Trip Pass (Non-Renewing)',
        priceUsd: '15.00',
        note: 'Web-originated digital Pass ($4.99 bundle discount vs $19.99 standalone). Unlocks member $5 eSIM + $8 airport pickup coupons.',
      },
    ],
  },
  {
    skuId: 'pass_sprint_7d',
    name: '7-Day Sprint Pass',
    priceUsd: '11.99',
    amountMinor: 1199,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Built for 144h/240h transit layovers and short city breaks.',
    splitLines: [{ label: '7-Day Sprint Pass (7 days)', priceUsd: '11.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'pass_explorer_14d',
    name: '14-Day Explorer Pass',
    priceUsd: '19.99',
    amountMinor: 1999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Matches the typical 2-week multi-city China itinerary with full Lio AI, menu scan & offline pack.',
    splitLines: [{ label: '14-Day Explorer Pass (14 days)', priceUsd: '19.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'pass_explorer_30d',
    name: '30-Day Explorer Pass',
    priceUsd: '29.99',
    amountMinor: 2999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Aligns with China’s 30-day unilateral visa-free stay across 4–6 cities.',
    splitLines: [{ label: '30-Day Explorer Pass (30 days)', priceUsd: '29.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'pass_duo_14d',
    name: 'Duo 14-Day Pass',
    priceUsd: '34.99',
    amountMinor: 3499,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Shared couple or friends pass (2 seats + companion binding) with two $5 eSIM coupons plus one $8 airport pickup coupon.',
    splitLines: [{ label: 'Duo 14-Day Pass (14 days · 2 seats)', priceUsd: '34.99', note: 'One-time Pass (no auto-renewal). Unlocks 2× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'pass_guardian_14d',
    name: 'Guardian VIP Pass',
    priceUsd: '49.99',
    amountMinor: 4999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Full Explorer Pass plus 5× 24/7 bilingual human remote support.',
    splitLines: [{ label: 'Guardian VIP Pass (14 days · Priority)', priceUsd: '49.99', note: 'One-time Pass (no auto-renewal). Includes 5× 24/7 human remote support + $5 eSIM & $8 airport pickup coupons.' }],
  },
  {
    skuId: 'pass_business_annual',
    name: 'China Business Annual',
    priceUsd: '59.99',
    amountMinor: 5999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Year-round access for Canton Fair, Shenzhen/Shanghai sourcing & multi-trip expense receipt packs.',
    splitLines: [{ label: 'China Business Annual (365 days)', priceUsd: '59.99', note: 'Annual (cancel anytime). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
]);

const SKU_MAP = new Map(WEB_CHECKOUT_SKUS.map((s) => [s.skuId, s]));
export const ALLOWED_RAILS = new Set<WebPaymentRail>(['airwallex_hk', 'stripe_hk', 'stripe_us']);

export function resolveCheckoutSku(rawSku: string | null | undefined): CheckoutSkuOption {
  const clean = String(rawSku || '').trim().toLowerCase();
  return SKU_MAP.get(clean) || WEB_CHECKOUT_SKUS[0];
}

export interface WebCheckoutRailStatus {
  checkoutEnabled: boolean;
  configuredRails: WebPaymentRail[];
  primaryRail: WebPaymentRail | null;
  starterPackEsimReady: boolean;
  reason: string | null;
}

export function normalizeRailStatus(raw: unknown): WebCheckoutRailStatus {
  if (!raw || typeof raw !== 'object') {
    return {
      checkoutEnabled: false,
      configuredRails: [],
      primaryRail: null,
      starterPackEsimReady: false,
      reason: 'web_checkout_not_configured',
    };
  }
  const obj = raw as Record<string, unknown>;
  const rails = Array.isArray(obj.configured_rails)
    ? obj.configured_rails.filter((r): r is WebPaymentRail => typeof r === 'string' && ALLOWED_RAILS.has(r as WebPaymentRail))
    : [];
  const enabled = obj.checkout_enabled === true && rails.length > 0;
  const primary =
    typeof obj.primary_rail === 'string' && rails.includes(obj.primary_rail as WebPaymentRail)
      ? (obj.primary_rail as WebPaymentRail)
      : rails[0] || null;
  return {
    checkoutEnabled: enabled,
    configuredRails: rails,
    primaryRail: enabled ? primary : null,
    starterPackEsimReady: enabled && obj.starter_pack_esim_ready === true,
    reason: enabled ? null : String(obj.reason || 'web_checkout_not_configured'),
  };
}

/**
 * Validate a Web-to-App QR handoff Universal Link returned by HK backend.
 * Must point strictly to `https://go2china.space/r/sync?ht=<opaque>` with zero PII/credentials.
 */
export function validateHandoffUniversalLink(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.origin !== 'https://go2china.space' || parsed.pathname !== '/r/sync') return null;
    const token = parsed.searchParams.get('ht');
    if (!token || !/^ht_[A-Za-z0-9_.-]{20,240}$/.test(token)) return null;
    if (Array.from(parsed.searchParams.keys()).length !== 1) return null;
    if (parsed.hash || parsed.username || parsed.password) return null;
    return `${parsed.origin}${parsed.pathname}?ht=${encodeURIComponent(token)}`;
  } catch {
    return null;
  }
}

export interface QrMatrixResult {
  version: number;
  size: number;
  ecLevel: 'M';
  mask: number;
  modules: boolean[][];
}

/**
 * Genuine ISO/IEC 18004 Byte-mode QR code encoder (Error Correction Level M, Versions 1–10)
 * with GF(256) Reed-Solomon parity, alignment/timing/format/version patterns & 8-mask evaluation.
 */
export function buildIso18004QrMatrix(payload: string): QrMatrixResult {
  return encodeQrCodeIso18004(payload) as QrMatrixResult;
}
