// Reads verification dates dynamically from the synced official fact snapshots
// (backend/fact/cj_fact/card_reviews.v1.json, arrival_rules.v1.json, attraction_booking_rules.v1.json,
// travel_national.v1.json and knowledge/visitor/entries/*) so guide dates never drift by hand.
import cardReviews from './facts/card_reviews.snapshot.json';
import arrivalRules from './facts/arrival_rules.snapshot.json';
import attractionRules from './facts/attraction_booking_rules.snapshot.json';
import travelNational from './facts/travel_national.snapshot.json';
import visitorVerified from './facts/visitor_verified.snapshot.json';
import type { GuideSlug } from './guides-types';

const reviewByKey = new Map(cardReviews.reviews.map((r) => [r.key, r.verified_on]));
const travelById = new Map(travelNational.entries.map((e) => [e.id, e.checked_on]));
const visitorById = new Map(visitorVerified.entries.map((e) => [e.id, e.checked_on]));

function latestDate(candidates: Array<string | undefined | null>, fallback: string): string {
  const valid = candidates.filter((d): d is string => Boolean(d && /^\d{4}-\d{2}-\d{2}$/.test(d)));
  if (!valid.length) return fallback;
  return valid.sort().at(-1) as string;
}

const attractionLatest = latestDate(
  attractionRules.rules.map((r) => r.checked_on),
  '2026-12-15',
);

export const GUIDE_LAST_VERIFIED: Record<GuideSlug, string> = {
  'alipay-wechat-pay-china': latestDate(
    [
      reviewByKey.get('payment.mainland-mobile-pay-foreign-card'),
      visitorById.get('visitor.mainland.mobile-pay-foreign-card'),
    ],
    '2026-12-26',
  ),
  'china-visa-free-240-hour-transit': latestDate(
    [
      arrivalRules.checked_at,
      travelById.get('travel.visa-free-stay-periods'),
      travelById.get('travel.stay-overstay'),
    ],
    '2026-12-10',
  ),
  'book-china-attractions-foreign-passport': latestDate(
    [
      attractionLatest,
      reviewByKey.get('attraction.booking.beijing-palace-museum'),
      reviewByKey.get('booking.passport_booking.beijing-badaling-passport'),
    ],
    '2026-12-26',
  ),
  'china-high-speed-train-12306': latestDate(
    [
      reviewByKey.get('travel.rail_luggage.rail-luggage'),
      reviewByKey.get('entry.cross_border_rail_immigration.xwk-co-location'),
      visitorById.get('visitor.mainland.rail-passport'),
      visitorById.get('visitor.mainland.rail-change-refund'),
    ],
    '2026-12-23',
  ),
  'didi-taxi-metro-china': latestDate(
    [
      reviewByKey.get('transport.chengdu-metro-qr'),
      visitorById.get('visitor.mainland.ride-hailing'),
      visitorById.get('visitor.beijing.metro-bank-card'),
      visitorById.get('visitor.shanghai.metro-service-center'),
    ],
    '2026-12-23',
  ),
  'china-esim-internet-guide': latestDate(
    [
      visitorById.get('visitor.mainland.passport-sim'),
      visitorById.get('visitor.mainland.mobile-data'),
    ],
    '2026-12-23',
  ),
  // Practical phrase card guide — no government policy API; date tracks editorial publication.
  'china-food-allergy-diet-cards': '2026-12-23',
  'china-emergency-numbers-embassies': latestDate(
    [
      visitorById.get('visitor.mainland.emergency-numbers'),
      visitorById.get('visitor.mainland.immigration-hotline-12367'),
      visitorById.get('visitor.mainland.passport-loss'),
    ],
    '2026-12-23',
  ),
};

export const PAYMENT_CARD_REVIEW_DATE =
  reviewByKey.get('payment.mainland-mobile-pay-foreign-card') || '2026-12-26';
export const ARRIVAL_RULES_CHECKED_AT = arrivalRules.checked_at;
export const ATTRACTION_RULES_LATEST_CHECKED = attractionLatest;
export const CARD_REVIEWS_COUNT = cardReviews.reviews.length;
