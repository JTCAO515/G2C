// Fail-closed configuration & intake helpers for go2china.space/concierge.
// Stripe Payment Links are ONLY rendered when explicitly injected via environment variables
// AND validated as real https://buy.stripe.com/<live-id> URLs (never checkout.stripe.com,
// never non-443 ports, never Stripe /test_* links, never placeholder tokens).
// When unset (default), checkout links remain null (fail-closed) and the page presents
// the structured request intake workflow with zero fabricated payment links.

export type ConciergeTierId = 'quick_call' | 'restaurant_booking' | 'michelin_concierge';

export interface ConciergeTier {
  id: ConciergeTierId;
  envVar:
    | 'PUBLIC_CONCIERGE_STRIPE_URL_QUICK_CALL'
    | 'PUBLIC_CONCIERGE_STRIPE_URL_RESTAURANT'
    | 'PUBLIC_CONCIERGE_STRIPE_URL_MICHELIN';
  name: string;
  priceUsd: string;
  turnaround: string;
  summary: string;
  includes: string[];
  refundGuarantee: string;
}

export interface ConciergeEnvLike {
  PUBLIC_CONCIERGE_STRIPE_URL_QUICK_CALL?: string;
  PUBLIC_CONCIERGE_STRIPE_URL_RESTAURANT?: string;
  PUBLIC_CONCIERGE_STRIPE_URL_MICHELIN?: string;
}

export interface ResolvedConciergeCheckout {
  checkoutEnabled: boolean;
  links: Record<ConciergeTierId, string | null>;
}

export const CONCIERGE_TIERS: ConciergeTier[] = [
  {
    id: 'quick_call',
    envVar: 'PUBLIC_CONCIERGE_STRIPE_URL_QUICK_CALL',
    name: 'Quick Chinese Phone Call',
    priceUsd: '4.99',
    turnaround: 'Usually within 2–6 hours (08:00–22:00 Beijing time)',
    summary:
      'One focused bilingual phone call to a mainland hotel front desk, DiDi/taxi lost-and-found desk, luggage counter or venue inquiry line, with an English recap and Chinese show card.',
    includes: [
      'Up to 1 live Mandarin phone call + 1 callback retry if busy',
      'Written English summary of what the staff confirmed',
      'Ready-to-show Simplified Chinese confirmation card',
    ],
    refundGuarantee: 'Full refund if the venue cannot be reached or we cannot complete your call.',
  },
  {
    id: 'restaurant_booking',
    envVar: 'PUBLIC_CONCIERGE_STRIPE_URL_RESTAURANT',
    name: 'Popular Restaurant Booking & Queue Assist',
    priceUsd: '7.99',
    turnaround: 'Same day / within 24 hours (Beijing business hours)',
    summary:
      'Bilingual phone booking or local queue-policy verification for popular mainland restaurants (such as roast duck, hotpot, or regional favorites that require Chinese phone confirmation).',
    includes: [
      'Live Mandarin reservation call with your backup time slots',
      'Written confirmation details + dining-policy notes (deposit, grace period)',
      'Large-type Chinese arrival card to show the host desk',
    ],
    refundGuarantee: 'Full refund if no table or workable waitlist slot is available for your dates.',
  },
  {
    id: 'michelin_concierge',
    envVar: 'PUBLIC_CONCIERGE_STRIPE_URL_MICHELIN',
    name: 'High-Demand Fine Dining & Complex Request',
    priceUsd: '19.99',
    turnaround: 'Dedicated follow-up across up to 3 backup venues or dates',
    summary:
      'Multi-step bilingual coordination for Michelin-listed, Black Pearl, or high-demand restaurants, including relaying dietary questions verbatim (communication aid only; never a medical guarantee).',
    includes: [
      'Up to 3 backup venues or time-window attempts',
      'Direct relay of the restaurant’s stated policy on dietary/Halal questions with check date',
      'Chinese arrival card & local etiquette/dress-code notes',
    ],
    refundGuarantee: 'Full refund if we cannot confirm a reservation within your agreed window.',
  },
];

const ALLOWED_STRIPE_ORIGIN = 'https://buy.stripe.com';
const STRIPE_PAYMENT_LINK_PATH_RE = /^\/[A-Za-z0-9_-]{8,64}$/;
const STRIPE_TEST_PATH_RE = /^\/test_/i;
const PLACEHOLDER_TOKEN_RE =
  /(?:^|[^a-z0-9])(?:placeholder|example|todo|tbd|replace|changeme|fake|dummy)(?:$|[^a-z0-9])|[<>]/i;

export function validateStripePaymentLink(raw: string | null | undefined): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed || /[<>]/.test(trimmed)) return null;
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }
  if (parsed.origin !== ALLOWED_STRIPE_ORIGIN) return null;
  if (parsed.username || parsed.password) return null;
  if (parsed.search || parsed.hash) return null;
  if (!STRIPE_PAYMENT_LINK_PATH_RE.test(parsed.pathname)) return null;
  if (STRIPE_TEST_PATH_RE.test(parsed.pathname)) return null;
  if (PLACEHOLDER_TOKEN_RE.test(parsed.pathname)) return null;
  return parsed.toString();
}

export function resolveConciergeCheckoutLinks(env: ConciergeEnvLike = {}): ResolvedConciergeCheckout {
  const links: Record<ConciergeTierId, string | null> = {
    quick_call: validateStripePaymentLink(env.PUBLIC_CONCIERGE_STRIPE_URL_QUICK_CALL),
    restaurant_booking: validateStripePaymentLink(env.PUBLIC_CONCIERGE_STRIPE_URL_RESTAURANT),
    michelin_concierge: validateStripePaymentLink(env.PUBLIC_CONCIERGE_STRIPE_URL_MICHELIN),
  };
  const checkoutEnabled = Object.values(links).some((url) => url !== null);
  return { checkoutEnabled, links };
}

export interface ConciergeIntakeDraft {
  tierLabel: string;
  city: string;
  preferredDate: string;
  partySize: string;
  travelerName: string;
  contactEmail: string;
  details: string;
}

const SENSITIVE_PII_RE =
  /(?:passport\s*(?:no|number|#)?\s*[:=]?\s*[a-z0-9]{6,12}|\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b|\broom\s*#?\s*\d{3,5}\b|\bcvv\b)/i;

export function hasSensitiveConciergePii(text: string): boolean {
  return SENSITIVE_PII_RE.test(text || '');
}

export function formatConciergeEmailPayload(draft: ConciergeIntakeDraft): {
  subject: string;
  body: string;
  mailtoHref: string;
} {
  const clean = (s: string, max: number) => (s || '').replace(/[\r\n]+/g, ' ').trim().slice(0, max);
  const tier = clean(draft.tierLabel, 80) || 'Concierge Request';
  const city = clean(draft.city, 60) || 'Mainland China';
  const date = clean(draft.preferredDate, 40) || 'Flexible';
  const party = clean(draft.partySize, 20) || '2';
  const name = clean(draft.travelerName, 80);
  const email = clean(draft.contactEmail, 120);
  const details = (draft.details || '').trim().slice(0, 1000);

  const subject = `[Go2China Concierge] ${tier} — ${city} (${date})`;
  const body = [
    'Go2China Bilingual Remote Concierge Request',
    '-------------------------------------------',
    `Service tier: ${tier}`,
    `City: ${city}`,
    `Preferred date / time (Beijing UTC+8): ${date}`,
    `Party size: ${party}`,
    `Traveler name: ${name}`,
    `Reply email: ${email}`,
    '',
    'Request details (no passport, card or room numbers):',
    details,
    '',
    'Confirmed boundaries:',
    '- Not a travel agency package; no official-only venue ticket booking (e.g. Palace Museum / NMC).',
    '- No third-party restaurant deposits collected by Go2China.',
    '- Dietary/allergy relays are communication aids only (not medical guarantees).',
  ].join('\n');

  const mailtoHref = `mailto:admin@go2china.space?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
  return { subject, body, mailtoHref };
}
