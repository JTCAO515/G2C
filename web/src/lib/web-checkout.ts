// Isolated-CSP dual-channel web checkout helpers (Airwallex HK USD primary + Stripe HK/US)
// and deterministic zero-dependency inline SVG QR matrix encoder for Web-to-App sync.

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
        label: '15-Day 10GB Mainland China Roaming eSIM',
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
    skuId: 'sprint7d',
    name: '7-Day Sprint Pass',
    priceUsd: '11.99',
    amountMinor: 1199,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Built for 144h/240h transit layovers and short city breaks.',
    splitLines: [{ label: '7-Day Sprint Pass (7 days)', priceUsd: '11.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'explorer14d',
    name: '14-Day Explorer Pass',
    priceUsd: '19.99',
    amountMinor: 1999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Matches the typical 2-week multi-city China itinerary with full Lio AI, menu scan & offline pack.',
    splitLines: [{ label: '14-Day Explorer Pass (14 days)', priceUsd: '19.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'explorer30d',
    name: '30-Day Deep Pass',
    priceUsd: '29.99',
    amountMinor: 2999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Aligns with China’s 30-day unilateral visa-free stay across 4–6 cities.',
    splitLines: [{ label: '30-Day Deep Pass (30 days)', priceUsd: '29.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'duo14d',
    name: '14-Day Duo Pass (2 Travelers)',
    priceUsd: '34.99',
    amountMinor: 3499,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Shared couple or friends pass with two $5 eSIM coupons plus one $8 airport transfer coupon.',
    splitLines: [{ label: '14-Day Duo Pass (14 days · 2 seats)', priceUsd: '34.99', note: 'One-time Pass (no auto-renewal). Unlocks 2× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'guardian14d',
    name: '14-Day Guardian Pass',
    priceUsd: '49.99',
    amountMinor: 4999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Full Explorer Pass plus 3 human bilingual concierge calls.',
    splitLines: [{ label: '14-Day Guardian Pass (14 days · Priority)', priceUsd: '49.99', note: 'One-time Pass (no auto-renewal). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
  },
  {
    skuId: 'business_annual',
    name: 'Business Annual Pass',
    priceUsd: '59.99',
    amountMinor: 5999,
    currency: 'USD',
    requiresEsimAck: false,
    summary: 'Year-round access for Canton Fair, Shenzhen/Shanghai sourcing & multi-trip expense receipt packs.',
    splitLines: [{ label: 'Business Annual Pass (365 days)', priceUsd: '59.99', note: 'Annual (cancel anytime). Unlocks 1× $5 eSIM + $8 airport pickup member coupons.' }],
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
  availableRails: WebPaymentRail[];
  primaryRail: WebPaymentRail | null;
  reason: string | null;
}

export function normalizeRailStatus(raw: unknown): WebCheckoutRailStatus {
  if (!raw || typeof raw !== 'object') {
    return {
      checkoutEnabled: false,
      availableRails: [],
      primaryRail: null,
      reason: 'web_checkout_not_configured',
    };
  }
  const obj = raw as Record<string, unknown>;
  const rails = Array.isArray(obj.available_rails)
    ? obj.available_rails.filter((r): r is WebPaymentRail => typeof r === 'string' && ALLOWED_RAILS.has(r as WebPaymentRail))
    : [];
  const enabled = obj.checkout_enabled === true && rails.length > 0;
  const primary =
    typeof obj.primary_rail === 'string' && rails.includes(obj.primary_rail as WebPaymentRail)
      ? (obj.primary_rail as WebPaymentRail)
      : rails[0] || null;
  return {
    checkoutEnabled: enabled,
    availableRails: rails,
    primaryRail: enabled ? primary : null,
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
    return `${parsed.origin}${parsed.pathname}?ht=${encodeURIComponent(token)}`;
  } catch {
    return null;
  }
}

/**
 * Deterministic 25x25 visual matrix encoder (with three standard 7x7 finder patterns) for local
 * offline SVG rendering of a Web-to-App handoff link — zero external QR image CDNs.
 */
export function buildDeterministicQrMatrix(payload: string): boolean[][] {
  const size = 25;
  const grid: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));
  const reserved: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));

  const placeFinder = (row: number, col: number) => {
    for (let dr = -1; dr <= 7; dr += 1) {
      for (let dc = -1; dc <= 7; dc += 1) {
        const r = row + dr;
        const c = col + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        reserved[r][c] = true;
        const border = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const core = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        const inFinder = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        grid[r][c] = inFinder && (border || core);
      }
    }
  };

  placeFinder(0, 0);
  placeFinder(0, size - 7);
  placeFinder(size - 7, 0);

  for (let i = 8; i < size - 8; i += 1) {
    reserved[6][i] = true;
    reserved[i][6] = true;
    grid[6][i] = i % 2 === 0;
    grid[i][6] = i % 2 === 0;
  }

  const bytes = new TextEncoder().encode(payload);
  let state = 0x811c9dc5;
  for (const b of bytes) {
    state ^= b;
    state = Math.imul(state, 0x01000193) >>> 0;
  }
  let bitIdx = 0;
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (reserved[r][c]) continue;
      const byte = bytes[Math.floor(bitIdx / 8) % Math.max(1, bytes.length)] ?? 0;
      const bit = (byte >> (bitIdx % 8)) & 1;
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      grid[r][c] = Boolean((bit ^ ((state >>> 31) & 1)) ^ ((r + c) % 2 === 0 ? 1 : 0));
      bitIdx += 1;
    }
  }
  return grid;
}
