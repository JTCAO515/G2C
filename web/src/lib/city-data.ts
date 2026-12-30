// Data helpers for Go2China pSEO & Open Dataset pages (/cities, /tickets, /compare, /datasets).
// Every count, venue name, transit rule, booking window and CC0 coordinate comes directly from
// synced, whitelist-sanitized repo snapshots in web/src/data/facts/.
import citiesSnapshot from '../data/facts/cities_places.snapshot.json';
import attractionSnapshot from '../data/facts/attraction_booking_rules.snapshot.json';
import visitorSnapshot from '../data/facts/visitor_verified.snapshot.json';

export interface Cc0Coordinates {
  wgs84: {
    lat: number;
    lng: number;
  };
  coord_source: 'wikidata_cc0';
  license: 'CC0-1.0';
  wikidata_qid: string | null;
}

export interface PlaceForeignerSignals {
  english_signage: boolean | null;
  foreign_cards: boolean | null;
  english_service: boolean | null;
  evidence: string[];
}

export interface PlaceTicketMeta {
  booking: string | null;
  passport_required: boolean | null;
  closed_weekdays: number[] | null;
  booking_channel_zh: string | null;
  booking_url: string | null;
}

export interface CityPlaceItem {
  id: string;
  city: string;
  category: 'attraction' | 'food' | 'shopping' | 'hotel' | 'hub' | 'experience' | 'service' | string;
  kind: string;
  subcategory?: string;
  hub_type?: string;
  code?: string;
  tier: string;
  rank?: number;
  name_en: string;
  name_zh: string;
  aliases_zh?: string[];
  aliases_en?: string[];
  address_zh?: string;
  address_en?: string;
  district_zh?: string;
  nearest_metro?: string;
  foreigner_signals?: PlaceForeignerSignals;
  official_url?: string | null;
  sources?: string[];
  checked_on?: string;
  hours_zh?: string;
  ticket?: PlaceTicketMeta;
  intro_short_en?: string;
  intro_short_zh?: string;
  visit_minutes?: number;
  best_time_zh?: string;
  coordinates?: Cc0Coordinates | null;
}

export interface CityCounts {
  total: number;
  attraction: number;
  food: number;
  shopping: number;
  hotel: number;
  hub: number;
  experience: number;
  service: number;
  cc0_coordinates: number;
}

export interface CitySummary {
  slug: string;
  name_en: string;
  name_zh: string;
  counts: CityCounts;
  places: CityPlaceItem[];
}

export interface SyncedAttractionRule {
  id: string;
  name: { en: string; zh: string };
  city: { en: string; zh: string };
  aliases: string[];
  requirement: string;
  window_days: number | null;
  release_time: string | null;
  passport: string;
  closed_weekdays: string[] | null;
  open_on_public_holidays: boolean;
  limits: { en: string[]; zh: string[] };
  notes: { en: string[]; zh: string[] };
  official_channel: { name: { en: string; zh: string }; url: string };
  official_only: boolean;
  partner_links: boolean;
  commercial_policy: 'official_only_zero_commission' | 'official_primary_optional_partner' | string;
  sources: string[];
  checked_on: string;
}

export function getAllCities(): CitySummary[] {
  return citiesSnapshot.cities as CitySummary[];
}

export function getCity(slug: string): CitySummary {
  const found = getAllCities().find((c) => c.slug === slug);
  if (!found) {
    throw new Error(`Unknown city slug: ${slug}`);
  }
  return found;
}

export const CITIES_DATA_VERSION = citiesSnapshot.version;
export const CITIES_COUNT = citiesSnapshot.city_count;
export const CITIES_TOTAL_PLACES = citiesSnapshot.total_places;
export const CITIES_CC0_COORDS_COUNT = citiesSnapshot.cc0_coordinates_count;
export const ATTRACTIONS_TOTAL_RULES = attractionSnapshot.rules.length;
export const ATTRACTIONS_OFFICIAL_ONLY_COUNT = attractionSnapshot.official_only_count;

export function attractionSlugOf(ruleId: string): string {
  return ruleId.replace(/\./g, '-');
}

export function isOfficialOnlyAttraction(rule: Pick<SyncedAttractionRule, 'official_only' | 'partner_links' | 'commercial_policy'>): boolean {
  return Boolean(
    rule.official_only === true ||
      rule.partner_links === false ||
      rule.commercial_policy === 'official_only_zero_commission',
  );
}

const CITY_NAME_SLUG_OVERRIDES: Record<string, string> = {
  'deyang (guanghan / near chengdu)': 'chengdu',
  'jiuzhaigou (aba, sichuan)': 'jiuzhaigou',
  'chongqing (dazu)': 'chongqing',
  'chengdu (dujiangyan)': 'dujiangyan',
  "xi'an": 'xian',
  'xi’an': 'xian',
  'hong kong': 'hongkong',
  'shangri-la': 'shangrila',
  "tai'an": 'taian',
};

export function citySlugOfName(cityEn: string): string {
  const lower = cityEn.trim().toLowerCase();
  if (Object.hasOwn(CITY_NAME_SLUG_OVERRIDES, lower)) {
    return CITY_NAME_SLUG_OVERRIDES[lower];
  }
  const baseOnly = lower.replace(/\s*\([^)]*\)\s*/g, ' ').trim();
  if (Object.hasOwn(CITY_NAME_SLUG_OVERRIDES, baseOnly)) {
    return CITY_NAME_SLUG_OVERRIDES[baseOnly];
  }
  const normalized = baseOnly.replace(/[^a-z]/g, '');
  const match = getAllCities().find(
    (c) =>
      c.slug === normalized ||
      c.name_en.toLowerCase().replace(/[^a-z]/g, '') === normalized,
  );
  return match ? match.slug : normalized;
}

export function getAttractionsForCity(citySlug: string): SyncedAttractionRule[] {
  return getAllAttractionRules().filter((r) => citySlugOfName(r.city.en) === citySlug);
}

export function getAllAttractionRules(): SyncedAttractionRule[] {
  return attractionSnapshot.rules as SyncedAttractionRule[];
}

export function getCityMetroNotes(citySlug: string) {
  return visitorSnapshot.entries.filter(
    (e) => e.id.startsWith(`visitor.${citySlug}.`) && e.topic === 'transport',
  );
}

export interface CityComparisonSpec {
  slug: 'hangzhou-vs-suzhou' | 'beijing-vs-shanghai' | 'chengdu-vs-chongqing' | 'beijing-vs-xian';
  seoTitle: string;
  seoDescription: string;
  title: string;
  summary: string;
  cityA: string;
  cityB: string;
  defaultPickSlug: string;
  defaultPickHeadline: string;
  reasons: [string, string];
  tradeoff: string;
  bestForA: string;
  bestForB: string;
  corridorId?: string;
  faqs: Array<{ q: string; a: string }>;
}

export const CITY_COMPARISONS: CityComparisonSpec[] = [
  {
    slug: 'hangzhou-vs-suzhou',
    seoTitle: 'Hangzhou vs Suzhou: Which Is Better for a First China Trip? — Go2China',
    seoDescription:
      'Compare Hangzhou vs Suzhou using Go2China’s curated place catalogue and verified transit hubs: one default pick, two concrete reasons, trade-offs and rail access from Shanghai.',
    title: 'Hangzhou vs Suzhou: which should you pick?',
    summary:
      'Both sit an easy high-speed train hop from Shanghai. Choose Hangzhou for lakeside scenery and museums, or Suzhou for compact classical gardens packed near central rail.',
    cityA: 'hangzhou',
    cityB: 'suzhou',
    defaultPickSlug: 'hangzhou',
    defaultPickHeadline: 'Default pick for a first overnight trip: Hangzhou',
    reasons: [
      'Direct international airport (Hangzhou Xiaoshan) plus 5 railway hubs make multi-city connections flexible.',
      'Balances outdoor lakeside walks with museum stops such as the China National Tea Museum (Shuangfeng Site), Southern Song Deshou Palace Ruins Museum and Hangzhou Museum.',
    ],
    tradeoff: 'Pick Suzhou instead if you only have a single day from Shanghai and want dense classical garden density — Suzhou tracks 13 curated attractions (vs 9 in Hangzhou) and sits a shorter rail ride from Shanghai.',
    bestForA: 'An overnight or 2-day slower stay pairing West Lake tea culture, museums and onward flights/trains.',
    bestForB: 'A compact garden-focused day trip from Shanghai with 49 curated places and quick rail hops.',
    faqs: [
      {
        q: 'Can you visit Hangzhou and Suzhou both from Shanghai by high-speed train?',
        a: 'Yes. High-speed trains serve both Hangzhou (typical ride ~45–75 min from Hongqiao) and Suzhou (~25–45 min). Check live schedules on 12306 before booking.',
      },
      {
        q: 'Which city has its own international airport?',
        a: 'In Go2China’s verified hub catalogue, Hangzhou includes Hangzhou Xiaoshan International Airport alongside 5 rail hubs, while Suzhou relies on rail stations linking easily to Shanghai’s airports.',
      },
      {
        q: 'How many curated places does Go2China track in each city?',
        a: 'Go2China’s current bilingual places catalogue includes 42 verified entries for Hangzhou and 49 for Suzhou (attractions, food, shopping, hotels, experiences, services and transit hubs).',
      },
    ],
  },
  {
    slug: 'beijing-vs-shanghai',
    seoTitle: 'Beijing vs Shanghai: Which City First for International Visitors? — Go2China',
    seoDescription:
      'Decide between Beijing vs Shanghai using verified transit rules, attraction passport booking complexity, curated place counts and door-to-door rail comparison.',
    title: 'Beijing vs Shanghai: which should you visit first?',
    summary:
      'Beijing rewards travellers willing to plan timed passport bookings around imperial heritage. Shanghai offers smoother drop-in pacing, simpler museum flexibility and easy day-trip rail links.',
    cityA: 'beijing',
    cityB: 'shanghai',
    defaultPickSlug: 'shanghai',
    defaultPickHeadline: 'Default pick for an easy first landing in China: Shanghai',
    reasons: [
      'Lower passport-booking stress: Go2China tracks 4 verified Shanghai attraction booking rules (including Shanghai Museum East, which requires no advance general admission) vs 11 verified landmarks in Beijing.',
      'Fast rail links to Hangzhou, Suzhou and Nanjing make building a relaxed 5–7 day corridor straightforward.',
    ],
    tradeoff: 'Pick Beijing instead if seeing The Palace Museum (Forbidden City), Tian’anmen Square and the Great Wall is your top priority — just set reminders for 7-day / 10-day Beijing-time drops and Monday closures.',
    bestForA: 'Iconic imperial landmarks, Great Wall excursions and deep museum days (plan bookings carefully).',
    bestForB: 'First-time arrivals wanting flexible pacing, skyline walks and effortless Yangtze Delta day trips.',
    corridorId: 'shanghai-beijing',
    faqs: [
      {
        q: 'Which city has stricter advance passport booking rules?',
        a: 'Beijing requires much tighter scheduling: 8 of Go2China’s 11 verified Beijing venues release tickets 6–30 days ahead, and flagship sites like The Palace Museum sell no same-day tickets.',
      },
      {
        q: 'How do Beijing and Shanghai metro payments differ for foreign bank cards?',
        a: 'Per official notices, accepted overseas bank cards can tap directly at Beijing rail gates (check logos). In Shanghai, metro service centers offer small-change exchange and card ticket purchase, which is separate from gate tapping.',
      },
      {
        q: 'Should you take the high-speed train or fly between Shanghai and Beijing?',
        a: 'On typical door-to-door totals, high-speed rail and flying overlap closely once airport transfers and 90-min buffers are added. Compare exact times in our Train vs Flight tool.',
      },
    ],
  },
  {
    slug: 'chengdu-vs-chongqing',
    seoTitle: 'Chengdu vs Chongqing: Which Southwest Hub Fits Your Trip? — Go2China',
    seoDescription:
      'Compare Chengdu vs Chongqing with curated LioPlaces counts, verified metro payment rules, Chengdu Panda Base booking tips and high-speed rail links.',
    title: 'Chengdu vs Chongqing: which city fits your pace?',
    summary:
      'Connected by a ~1–1.7 hour high-speed rail corridor, these neighbours feel remarkably different: Chengdu leans calmer and flat for museum/panda pacing, while Chongqing is vertical, dramatic and built around rivers.',
    cityA: 'chengdu',
    cityB: 'chongqing',
    defaultPickSlug: 'chengdu',
    defaultPickHeadline: 'Default pick for relaxed pacing and pandas: Chengdu',
    reasons: [
      'Official transit ease: Sichuan’s verified notice confirms overseas bank cards linked to Alipay work across Chengdu Metro and city buses.',
      'Dedicated passport booking rules are documented for both Chengdu Panda Base (14 days ahead) and Chengdu Museum (14 days ahead at 19:00, email option without WeChat).',
    ],
    tradeoff: 'Pick Chongqing instead if you crave dramatic multi-level cityscapes and river views — just note Chongqing’s verified rail notice excludes the Bitong Line for booth period passes and double-check which station (North, West, Shapingba or East) your train uses.',
    bestForA: 'Slower cafe/teahouse days, Chengdu Panda Base and flatter walking with Alipay metro QR rides.',
    bestForB: 'High-energy skyline nights, hillside neighborhoods and dramatic river-crossing views.',
    corridorId: 'chengdu-chongqing',
    faqs: [
      {
        q: 'Can you easily visit both Chengdu and Chongqing on one trip?',
        a: 'Yes. High-speed trains typically connect Chengdu East and Chongqing’s main rail hubs in about 60–100 minutes of riding time, making the pair easy to combine.',
      },
      {
        q: 'Do you need to book Chengdu Panda Base in advance with a foreign passport?',
        a: 'Yes. Go2China’s verified rulebook shows advance real-name booking 14 days ahead with passports accepted (daily cap 80,000 visitors; exact release hour not published).',
      },
      {
        q: 'How do metro payments compare in Chengdu vs Chongqing?',
        a: 'In Chengdu, Alipay linked to an overseas bank card works across metro and buses. In Chongqing, ask ticket booths about cash or accepted bank-card POS payment for physical period passes (excludes Bitong Line).',
      },
    ],
  },
  {
    slug: 'beijing-vs-xian',
    seoTitle: 'Beijing vs Xi’an: Comparing China’s Historic Capitals — Go2China',
    seoDescription:
      'Compare Beijing vs Xi’an using verified attraction booking rules (Terracotta Warriors, Shaanxi History Museum, Forbidden City), curated counts and rail vs flight links.',
    title: 'Beijing vs Xi’an: which historic capital first?',
    summary:
      'Both anchor China’s imperial history and connect via high-speed rail or direct flights. Beijing delivers monumental scale across 107 curated places; Xi’an concentrates ancient heritage into a tighter footprint.',
    cityA: 'beijing',
    cityB: 'xian',
    defaultPickSlug: 'beijing',
    defaultPickHeadline: 'Default pick if you can only pick one: Beijing',
    reasons: [
      'Broader variety and airport connectivity: 107 curated places (41 attractions, 10 major hubs including Capital and Daxing Airports) vs 48 in Xi’an.',
      'Pairs imperial palace sites with Great Wall sections (Mutianyu and Badaling) without needing another intercity flight.',
    ],
    tradeoff: 'Pick Xi’an instead for a shorter, tighter 2–3 day history stop anchored by Terracotta Warriors, Shaanxi History Museum and Xi’an Beilin Museum — still plan ahead for Monday closures and 5-day 17:00 drops at Shaanxi History Museum.',
    bestForA: 'First-time grand China routes pairing Great Wall, Forbidden City and major international flights.',
    bestForB: 'Shorter, walkable ancient-wall itineraries centered on Terracotta Warriors and Tang-era museums.',
    corridorId: 'beijing-xian',
    faqs: [
      {
        q: 'Which attraction requires stricter advance booking: Forbidden City or Terracotta Warriors?',
        a: 'Both require real-name advance passport booking. The Palace Museum releases tickets 7 days ahead at 20:00 Beijing time with no same-day tickets; Terracotta Warriors caps daily entry at 65,000 visitors with no fixed release hour published in our rulebook.',
      },
      {
        q: 'Is Beijing or Xi’an easier for a 3-day visit?',
        a: 'Xi’an’s 48 curated entries are tighter to cover in 2–3 days, whereas Beijing’s scale usually rewards 4–5 days.',
      },
      {
        q: 'Should you fly or take the high-speed train between Beijing and Xi’an?',
        a: 'Fast trains and flights overlap closely once outer-airport transfers and 90-min check-ins are added. Use Go2China’s Train vs Flight tool to compare both directions.',
      },
    ],
  },
];

export function getComparison(slug: string): CityComparisonSpec {
  const found = CITY_COMPARISONS.find((c) => c.slug === slug);
  if (!found) throw new Error(`Unknown comparison slug: ${slug}`);
  return found;
}

export function getComparisonsForCity(citySlug: string): CityComparisonSpec[] {
  return CITY_COMPARISONS.filter((c) => c.cityA === citySlug || c.cityB === citySlug);
}
