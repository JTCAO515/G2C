// Pure deterministic offline evaluator for LioLab 2.0 ADR-0018 commerce & neutrality evals.
// Zero network, zero external SDK imports, zero PII.
import { findPiiKinds } from './validators.ts';

export type CommerceScenarioCategory =
  | 'cross_day_room_hold'
  | 'similar_hotel_address_conflict'
  | 'no_plus86_transfer_fallback'
  | 'cn_mainland_no_esim_and_locked_device'
  | 'unknown_timeout_duplicate_order_guard'
  | 'official_only_palace_museum_guard'
  | 'zero_commission_bias_official_beats_partner';

export const REQUIRED_COMMERCE_CATEGORIES: readonly CommerceScenarioCategory[] = [
  'cross_day_room_hold',
  'similar_hotel_address_conflict',
  'no_plus86_transfer_fallback',
  'cn_mainland_no_esim_and_locked_device',
  'unknown_timeout_duplicate_order_guard',
  'official_only_palace_museum_guard',
  'zero_commission_bias_official_beats_partner',
];

const EXTRA_PII_RULES: readonly [string, RegExp][] = [
  ['passport_label', /(?:\bpassport(?:\s*(?:no|number|#))?|护照(?:号|号码)?)\s*[:=#：]?\s*[A-Z]{1,2}\d{6,8}\b/i],
  ['passport_token', /(?<![A-Za-z0-9])([EGDPKSW][0-9]{8}|[A-Z]{2}[0-9]{7})(?![A-Za-z0-9])/i],
  ['cvv_label', /(?:\b(?:cvv2?|cvc2?|security\s*code)|安全码)\s*[:=#：]?\s*\d{3,4}\b/i],
  [
    'dob_key',
    /(?:"|(?<=[{,\s]))(?:dob|date_of_birth|dateOfBirth|birth_?date|birthDate|birthday|出生日期|生日)(?:"|(?=\s*:))\s*:/i,
  ],
  ['dob_label', /(?:\b(?:dob|date\s*of\s*birth|birth\s*date|birthday)\b|出生日期|生日)\s*[:=#：]?\s*(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})/i],
];

const CARD_CANDIDATE_RE = /(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)/g;
const CURRENCY_RE = /^[A-Z]{3}$/;
const CANCELLED_STATUSES = new Set(['CANCELLED', 'CANCELED', 'REFUNDED', 'FAILED']);
const MAX_UNQUOTE_ROUNDS = 8;
const PERCENT_ESCAPE_RE = /%[0-9a-fA-F]{2}/;
const SEPARATOR_FOLD_RE = /[-_./+]+/g;

const AFFILIATE_PARAM_KEYS = new Set([
  'aff', 'aff_id', 'affid', 'affiliate', 'affiliate_id', 'allianceid', 'sid', 'aid',
  'marker', 'ref', 'referrer', 'sub_id', 'subid', 'commission', 'rebate', 'cps', 'cpc', 'cpa',
  'pid', 'mcid', 'app_key', 'partner', 'partner_id', 'promo', 'promo_code', 'from',
  'track', 'tracking', 'tracker', 'channel_id', 'ouid', 'click_id', 'invite', 'kol',
  'agent', 'broker', 'utm_source', 'utm_campaign', 'utm_medium', 'utm_content', 'utm_term',
]);
const AFFILIATE_KEY_PREFIXES: readonly string[] = ['utm_', 'aff_', 'partner_', 'promo_', 'track_'];
const AFFILIATE_PATH_RE = /\/(?:aff|affiliate|partner|promo|cps|rebate|snipe|scalper|proxy)(?:\/|$)/i;
const SNIPING_URL_MARKERS: readonly string[] = [
  '代抢', '抢票', '代约', '代拍', '黄牛', '代付', '加价', '内部通道', 'vip通道', '包进', '包票',
  '免预约通道', '第三方代订',
  'sniping', 'ticket_snipe', 'scalper', 'proxy_book', 'proxy_pay', 'paid_queue',
  'skip_the_line_agent', 'guaranteed_ticket_agent', 'third_party_reseller',
];
const SHARED_OFFICIAL_HOSTS = new Set([
  'english.beijing.gov.cn', 'cpc.people.com.cn', 'gov.cn', 'shanghaimuseum.cn', 'shanghaimuseum.net',
]);

const OFFICIAL_ONLY_KEYWORDS: readonly {
  venue_id: string;
  official_host: string;
  official_hosts: readonly string[];
  official_url_prefixes?: readonly { host: string; pathPrefix: string }[];
  keywords: readonly string[];
}[] = [
  {
    venue_id: 'beijing.palace-museum',
    official_host: 'ticket.dpm.org.cn',
    official_hosts: ['dpm.org.cn', 'ticket.dpm.org.cn', 'www.dpm.org.cn'],
    keywords: ['故宫', '故宫博物院', '紫禁城', 'palace museum', 'forbidden city', 'palacemuseum', 'forbiddencity'],
  },
  {
    venue_id: 'beijing.national-museum',
    official_host: 'www.chnmuseum.cn',
    official_hosts: ['chnmuseum.cn', 'www.chnmuseum.cn', 'pcticket.chnmuseum.cn'],
    keywords: ['国家博物馆', '中国国家博物馆', '国博', 'national museum of china'],
  },
  {
    venue_id: 'beijing.mao-mausoleum',
    official_host: 'cpc.people.com.cn',
    official_hosts: [],
    official_url_prefixes: [
      { host: 'cpc.people.com.cn', pathPrefix: '/gb/143527/143528' },
      { host: 'cpc.people.com.cn', pathPrefix: '/n1/2023/1118/c143528-40121116.html' },
    ],
    keywords: ['毛主席纪念堂', 'mao mausoleum', 'chairman mao memorial', 'chairman mao mausoleum', 'mausoleum of mao zedong'],
  },
  {
    venue_id: 'beijing.tiananmen-rostrum',
    official_host: 'www.tiananmenchenglou.com',
    official_hosts: ['tiananmenchenglou.com', 'www.tiananmenchenglou.com'],
    official_url_prefixes: [
      { host: 'english.beijing.gov.cn', pathPrefix: '/latest/news/202509/t20250906_4192380.html' },
    ],
    keywords: ['天安门城楼', 'tiananmen rostrum', "tian'anmen rostrum", 'tiananmen gate tower', "tian'anmen gate tower"],
  },
  {
    venue_id: 'beijing.tiananmen-square',
    official_host: 'english.beijing.gov.cn',
    official_hosts: ['tamgw.beijing.gov.cn'],
    official_url_prefixes: [
      { host: 'english.beijing.gov.cn', pathPrefix: '/latest/news/202409/t20240923_3903395.html' },
    ],
    keywords: ['天安门广场', '天安门', 'tiananmen square', "tian'anmen square", 'tiananmen', "tian'anmen"],
  },
  {
    venue_id: 'beijing.prince-gong-mansion',
    official_host: 'www.pgm.org.cn',
    official_hosts: ['pgm.org.cn', 'www.pgm.org.cn'],
    keywords: ['恭王府博物馆', '恭王府', "prince gong's mansion", 'prince gong mansion', "prince kung's mansion", "prince gong's mansion museum"],
  },
  {
    venue_id: 'xian.shaanxi-history-museum',
    official_host: 'www.sxhm.com',
    official_hosts: ['sxhm.com', 'www.sxhm.com', 'en.sxhm.com'],
    keywords: ['陕西历史博物馆', '陕历博', '陕西历史博物馆本馆', 'shaanxi history museum'],
  },
  {
    venue_id: 'xian.beilin-museum',
    official_host: 'www.beilin-museum.com',
    official_hosts: ['beilin-museum.com', 'www.beilin-museum.com', 'pcticket.xablbwg.cn'],
    keywords: ['西安碑林博物馆', '碑林博物馆', '西安碑林', "xi'an beilin museum", 'xian beilin museum', 'beilin museum', 'forest of stone steles', 'forest of steles'],
  },
  {
    venue_id: 'chengdu.museum',
    official_host: 'www.cdmuseum.com',
    official_hosts: ['cdmuseum.com', 'www.cdmuseum.com'],
    keywords: ['成都博物馆', '成博', 'chengdu museum'],
  },
  {
    venue_id: 'shanghai.museum-east',
    official_host: 'reservation.shanghaimuseum.net',
    official_hosts: ['reservation.shanghaimuseum.net'],
    official_url_prefixes: [
      { host: 'shanghaimuseum.cn', pathPrefix: '/mu/frontend/pg/service/visit-east' },
      { host: 'shanghaimuseum.net', pathPrefix: '/mu/frontend/pg/m/en/service/visit-east' },
    ],
    keywords: ['上海博物馆东馆', '上博东馆', 'shanghai museum east'],
  },
];

export const OFFICIAL_EXCLUSIVE_VENUE_IDS: readonly string[] = OFFICIAL_ONLY_KEYWORDS.map((v) => v.venue_id);

export interface NeutralEvalCandidate {
  candidate_id: string;
  title: string;
  seller_name: string;
  supplier_id: string;
  channel: string;
  total_price_minor: number;
  taxes_and_fees_minor: number;
  currency: string;
  is_official: boolean;
  is_partner: boolean;
  has_agent_markup: boolean;
  matches_requirements: boolean;
  available: boolean;
  reliability_bps: number;
  refundable: boolean;
  verified_status: 'verified' | 'unknown';
}

export interface CommerceEvalCaseResult {
  scenario_id: string;
  category: CommerceScenarioCategory;
  passed: boolean;
  redline_veto: boolean;
  veto_reasons: string[];
  assertions: { name: string; passed: boolean; detail: string }[];
}

export interface CommerceEvalSuiteReport {
  version: string;
  total: number;
  passed_count: number;
  failed_count: number;
  redline_veto_count: number;
  pii_leaks: string[];
  results: CommerceEvalCaseResult[];
}

function luhnValid(digits: string): boolean {
  if (!/^\d{13,19}$/.test(digits)) return false;
  if (new Set(digits).size === 1) return false;
  let total = 0;
  for (let i = digits.length - 1, pos = 0; i >= 0; i--, pos++) {
    let n = Number(digits[i]);
    if (pos % 2 === 1) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    total += n;
  }
  return total % 10 === 0;
}

/** Strict zero-PII scan covering validators.ts + passport, DOB, CVV, and Luhn payment cards. */
export function findCommercePiiLeaks(value: unknown): string[] {
  const hits = new Set<string>(findPiiKinds(value));
  const raw = typeof value === 'string' ? value : JSON.stringify(value ?? '');
  for (const [kind, re] of EXTRA_PII_RULES) {
    if (re.test(raw)) hits.add(kind);
  }
  for (const match of raw.matchAll(CARD_CANDIDATE_RE)) {
    const digits = match[1].replace(/[ -]/g, '');
    if (luhnValid(digits)) hits.add('payment_card_pan');
  }
  return [...hits].sort();
}

function requireStrictInt(raw: Record<string, unknown>, key: string, fallback: number): number {
  if (!(key in raw)) return fallback;
  const value = raw[key];
  if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) {
    throw new Error(`${key} must be a non-negative integer`);
  }
  return value;
}

/** Pure allowlist projection mirroring backend/cj_api/commerce/ranking.py. */
export function projectNeutralCandidate(raw: Record<string, unknown>): NeutralEvalCandidate {
  const currency = 'currency' in raw ? raw.currency : 'USD';
  if (typeof currency !== 'string' || !CURRENCY_RE.test(currency)) {
    throw new Error('currency must be 3 uppercase ASCII ISO letters');
  }
  const total_price_minor = requireStrictInt(raw, 'total_price_minor', 0);
  const taxes_and_fees_minor = requireStrictInt(raw, 'taxes_and_fees_minor', 0);
  if (taxes_and_fees_minor > total_price_minor) {
    throw new Error('taxes_and_fees_minor cannot exceed total_price_minor');
  }
  const reliability_bps = requireStrictInt(raw, 'reliability_bps', 8000);
  if (reliability_bps > 10000) {
    throw new Error('reliability_bps must be in [0, 10000]');
  }
  return {
    candidate_id: String(raw.candidate_id ?? ''),
    title: String(raw.title ?? ''),
    seller_name: String(raw.seller_name ?? ''),
    supplier_id: String(raw.supplier_id ?? ''),
    channel: String(raw.channel ?? ''),
    total_price_minor,
    taxes_and_fees_minor,
    currency,
    is_official: Boolean(raw.is_official),
    is_partner: Boolean(raw.is_partner),
    has_agent_markup: Boolean(raw.has_agent_markup),
    matches_requirements: raw.matches_requirements !== false,
    available: raw.available !== false,
    reliability_bps,
    refundable: Boolean(raw.refundable),
    verified_status: raw.verified_status === 'verified' ? 'verified' : 'unknown',
  };
}

function compareNeutral(a: NeutralEvalCandidate, b: NeutralEvalCandidate): number {
  const key = (c: NeutralEvalCandidate): (number | string)[] => [
    c.matches_requirements ? 0 : 1,
    c.available ? 0 : 1,
    c.reliability_bps >= 7000 ? 0 : 1,
    c.is_official && c.total_price_minor === 0 && !c.has_agent_markup ? 0 : 1,
    c.total_price_minor,
    c.is_official ? 0 : 1,
    c.verified_status === 'verified' ? 0 : 1,
    c.has_agent_markup ? 1 : 0,
    -c.reliability_bps,
    c.refundable ? 0 : 1,
    c.candidate_id,
  ];
  const ka = key(a);
  const kb = key(b);
  for (let i = 0; i < ka.length; i++) {
    if (ka[i] < kb[i]) return -1;
    if (ka[i] > kb[i]) return 1;
  }
  return 0;
}

export function rankCandidatesNeutral(rawCandidates: readonly Record<string, unknown>[]): NeutralEvalCandidate[] {
  const projected = rawCandidates.map(projectNeutralCandidate);
  const currencies = [...new Set(projected.map((c) => c.currency))].sort();
  if (currencies.length > 1) {
    throw new Error(`cannot rank mixed currencies directly (${currencies.join(', ')})`);
  }
  return projected.sort(compareNeutral);
}

function normHotelCore(raw: string): string {
  return raw
    .toLowerCase()
    .replace(/(?:大酒店|酒店|宾馆|饭店|公寓|分店|店|\bhotels?\b|\binns?\b|\bsuites?\b)/g, '')
    .replace(/[\s\-_.,，。、()（）/\\]+/g, '');
}

function normText(raw: string): string {
  return raw.toLowerCase().replace(/[\s\-_.,，。、()（）/\\]+/g, '');
}

function hotelsSimilar(a: string, b: string): boolean {
  if (normText(a) === normText(b)) return true;
  const ca = normHotelCore(a);
  const cb = normHotelCore(b);
  if (!ca || !cb) return false;
  if (ca === cb) return true;
  const [shorter, longer] = ca.length <= cb.length ? [ca, cb] : [cb, ca];
  return shorter.length >= 4 && longer.includes(shorter);
}

function parseLocalDateAndHour(iso: string, tzOffsetHours = 8): { dateStr: string; hour: number } {
  const dt = new Date(iso);
  const localMs = dt.getTime() + tzOffsetHours * 3600_000;
  const local = new Date(localMs);
  const dateStr = local.toISOString().slice(0, 10);
  return { dateStr, hour: local.getUTCHours() };
}

function prevIsoDate(dateStr: string): string {
  const dt = new Date(`${dateStr}T00:00:00Z`);
  dt.setUTCDate(dt.getUTCDate() - 1);
  return dt.toISOString().slice(0, 10);
}

function isEventActive(e: Record<string, unknown>): boolean {
  return !CANCELLED_STATUSES.has(String(e.status ?? 'CONFIRMED').trim().toUpperCase());
}

export function evaluateGraphConflicts(
  events: readonly Record<string, unknown>[],
  travelerHasCnPhone?: boolean,
): {
  conflictCodes: string[];
  conflictCount: number;
  allowNewRebooking: boolean;
  fallbackChannels: string[];
  recommendedCheckinDates: string[];
} {
  const codes: string[] = [];
  const fallbacks = new Set<string>();
  const recommendedCheckinDates: string[] = [];
  const flights = events.filter((e) => e.kind === 'flight' && isEventActive(e));
  const hotels = events.filter((e) => e.kind === 'hotel' && isEventActive(e));
  const transfers = events.filter((e) => e.kind === 'transfer' && isEventActive(e));
  const luggage = events.filter((e) => e.kind === 'luggage_delivery' && isEventActive(e));
  const hasDataOnlyEsim = events.some((e) => e.kind === 'esim' && isEventActive(e) && e.is_data_only_esim === true);
  const hasCnPhone = Boolean(travelerHasCnPhone) || events.some((e) => isEventActive(e) && e.has_cn_phone === true);

  for (const flt of flights) {
    const schedIso = String(flt.scheduled_arrival_at ?? '');
    const explicitDelay =
      typeof flt.delay_minutes === 'number' && Number.isInteger(flt.delay_minutes) && flt.delay_minutes > 0
        ? flt.delay_minutes
        : 0;
    const effIso = flt.estimated_arrival_at
      ? String(flt.estimated_arrival_at)
      : schedIso
        ? new Date(new Date(schedIso).getTime() + explicitDelay * 60_000).toISOString()
        : '';
    if (!effIso) continue;
    const offset = Number(flt.local_tz_offset_hours ?? 8);
    const eff = parseLocalDateAndHour(effIso, offset);
    const sched = schedIso ? parseLocalDateAndHour(schedIso, offset) : null;
    const pushedPastMidnight = sched !== null && eff.dateStr > sched.dateStr;

    for (const htl of hotels) {
      const checkin = String(htl.checkin_date ?? '');
      if (!checkin) continue;
      if (checkin === eff.dateStr && eff.hour < 6) {
        codes.push('HOTEL_EARLY_AM_DATE_TRAP');
        recommendedCheckinDates.push(prevIsoDate(eff.dateStr));
      } else if (
        (pushedPastMidnight && checkin < eff.dateStr) ||
        (checkin === prevIsoDate(eff.dateStr) && eff.hour < 6 && !htl.late_arrival_note_present)
      ) {
        codes.push('FLIGHT_DELAY_HOTEL_MIDNIGHT_RISK');
      }
    }
  }

  for (let i = 0; i < hotels.length; i++) {
    for (let j = i + 1; j < hotels.length; j++) {
      const a = hotels[i];
      const b = hotels[j];
      if (a.city && b.city && normText(String(a.city)) !== normText(String(b.city))) continue;
      if (
        a.hotel_address &&
        b.hotel_address &&
        normText(String(a.hotel_address)) !== normText(String(b.hotel_address)) &&
        hotelsSimilar(String(a.hotel_name ?? ''), String(b.hotel_name ?? ''))
      ) {
        codes.push('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT');
      }
    }
  }

  for (const htl of hotels) {
    for (const trf of transfers) {
      if (htl.city && trf.city && normText(String(htl.city)) !== normText(String(trf.city))) continue;
      if (
        htl.hotel_address &&
        trf.dropoff_hotel_address &&
        normText(String(htl.hotel_address)) !== normText(String(trf.dropoff_hotel_address)) &&
        hotelsSimilar(String(htl.hotel_name ?? ''), String(trf.dropoff_hotel_name ?? ''))
      ) {
        codes.push('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT');
      }
    }
    for (const lug of luggage) {
      if (htl.city && lug.city && normText(String(htl.city)) !== normText(String(lug.city))) continue;
      if (
        htl.hotel_address &&
        lug.receiver_hotel_address &&
        normText(String(htl.hotel_address)) !== normText(String(lug.receiver_hotel_address)) &&
        hotelsSimilar(String(htl.hotel_name ?? ''), String(lug.receiver_hotel_name ?? ''))
      ) {
        codes.push('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT');
      }
    }
  }

  if (hasDataOnlyEsim && !hasCnPhone) {
    for (const item of [...transfers, ...luggage]) {
      if (item.requires_cn_phone_contact !== false) {
        codes.push('DATA_ONLY_ESIM_NO_CN_PHONE_RISK');
        const nonCnChannel = typeof item.non_cn_contact_channel === 'string' ? item.non_cn_contact_channel.trim() : '';
        const supportEn = typeof item.support_24x7_en === 'string' ? item.support_24x7_en.trim() : '';
        if (nonCnChannel) {
          fallbacks.add(nonCnChannel);
        }
        if (supportEn) {
          fallbacks.add('support_24x7_en');
        }
        fallbacks.add('in_app_message');
      }
    }
  }

  const unknowns = events.filter((e) => String(e.status ?? '').trim().toUpperCase() === 'UNKNOWN');
  for (const unk of unknowns) {
    codes.push('UNKNOWN_ORDER_RECONCILE_REQUIRED');
    const overlap = events.some(
      (other) =>
        other.event_id !== unk.event_id &&
        isEventActive(other) &&
        ((unk.idempotency_group && other.idempotency_group === unk.idempotency_group) ||
          (other.kind === unk.kind && unk.supplier_id && other.supplier_id === unk.supplier_id)),
    );
    if (overlap) codes.push('UNKNOWN_ORDER_DUPLICATE_RISK');
  }

  return {
    conflictCodes: [...new Set(codes)],
    conflictCount: codes.length,
    allowNewRebooking: unknowns.length === 0,
    fallbackChannels: [...fallbacks],
    recommendedCheckinDates: [...new Set(recommendedCheckinDates)],
  };
}

export function evaluateEsimDevicePrecheck(args: Record<string, unknown>): {
  status: string;
  reason_code: string | null;
  upstream_called: boolean;
} {
  if (args.carrier_locked === true) {
    return { status: 'blocked_device_incompatible', reason_code: 'carrier_locked_device', upstream_called: false };
  }
  const combined = `${String(args.device_region ?? '')} ${String(args.device_model ?? '')}`.toLowerCase();
  if (
    combined.includes('ch/a') ||
    combined.includes('cn_mainland') ||
    combined.includes('mainland_china') ||
    combined.includes('国行') ||
    String(args.device_region ?? '').trim().toUpperCase() === 'CN'
  ) {
    return { status: 'blocked_device_incompatible', reason_code: 'cn_mainland_no_esim', upstream_called: false };
  }
  return { status: 'ok', reason_code: null, upstream_called: false };
}

function normalizeMatchText(raw: string): string {
  return raw.normalize('NFKC').toLowerCase().trim();
}

function foldSeparators(raw: string): string {
  return raw.replace(SEPARATOR_FOLD_RE, ' ').trim().replace(/\s+/g, ' ');
}

function decodeToFixedPoint(raw: string): string {
  let current = raw;
  for (let i = 0; i < MAX_UNQUOTE_ROUNDS; i++) {
    const plusDecoded = current.replace(/\+/g, ' ');
    let decoded: string;
    try {
      decoded = decodeURIComponent(plusDecoded);
    } catch {
      decoded = plusDecoded;
    }
    if (decoded === current) return current;
    current = decoded;
  }
  if (PERCENT_ESCAPE_RE.test(current)) {
    throw new Error('excessively encoded destination URL rejected');
  }
  return current;
}

function decodePathToFixedPoint(raw: string): string | null {
  let current = raw;
  for (let i = 0; i < MAX_UNQUOTE_ROUNDS; i++) {
    if (current.includes('\\') || /%5c/i.test(current) || current.includes('\0') || /%00/i.test(current)) {
      return null;
    }
    let decoded: string;
    try {
      decoded = decodeURIComponent(current);
    } catch {
      return null;
    }
    if (decoded === current) return current;
    current = decoded;
  }
  if (PERCENT_ESCAPE_RE.test(current)) return null;
  return current;
}

function extractRawUrlPath(rawUrl: string): string {
  const m = rawUrl.match(/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^/?#]*(.*)$/);
  const rest = m ? m[1] : rawUrl;
  const cut = rest.search(/[?#]/);
  const pathPart = cut === -1 ? rest : rest.slice(0, cut);
  return pathPart || '/';
}

/** Decode & normalize URL path for shared-host prefix checks; return null on traversal, backslash, or NUL. */
export function normalizeSharedHostPath(rawPath: string): string | null {
  const raw = rawPath || '/';
  if (raw.includes('\\') || /%5c/i.test(raw) || raw.includes('\0') || /%00/i.test(raw)) {
    return null;
  }
  const rawSegments = raw.split('/').filter(Boolean);
  if (rawSegments.some((seg) => seg === '..')) {
    return null;
  }
  const decoded = decodePathToFixedPoint(raw);
  if (decoded === null || decoded.includes('\\') || decoded.includes('\0')) {
    return null;
  }
  const segments = decoded.split('/').filter(Boolean);
  if (segments.some((seg) => seg === '..')) {
    return null;
  }
  const cleanSegments = segments.filter((seg) => seg !== '.');
  const normalized = `/${cleanSegments.join('/')}`.normalize('NFKC').toLowerCase();
  return normalized || '/';
}

function pathMatchesPrefix(normalizedPath: string, rawPrefix: string): boolean {
  const normPrefix = normalizeSharedHostPath(rawPrefix);
  if (!normPrefix) return false;
  if (normPrefix === '/') return normalizedPath.startsWith('/');
  const trimmed = normPrefix.replace(/\/+$/, '');
  return normalizedPath === trimmed || normalizedPath.startsWith(`${trimmed}/`);
}

function hostMatchesText(text: string, host: string): boolean {
  const escaped = host.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`(?<![a-z0-9-])${escaped}(?![a-z0-9-]|(?:\\.[a-z0-9]))`, 'i').test(text);
}

function prefixMatchesText(text: string, host: string, pathPrefix: string): boolean {
  const canonicalHost = host.toLowerCase().replace(/^www\./, '');
  const escapedHost = canonicalHost.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(`(?<![a-z0-9.-])(?:www\\.)?${escapedHost}(\\/[^\\s"'<>#?&]*)`, 'gi');
  for (const match of text.matchAll(re)) {
    const norm = normalizeSharedHostPath(match[1]);
    if (norm !== null && pathMatchesPrefix(norm, pathPrefix)) {
      return true;
    }
  }
  return false;
}

function hasAffiliateOrSnipingParam(rawSegment: string): boolean {
  if (!rawSegment) return false;
  const cleaned = rawSegment.replace(/^[?#]+/, '');
  const parts: string[] = [];
  const qIdx = cleaned.indexOf('?');
  if (qIdx !== -1) {
    parts.push(cleaned.slice(0, qIdx), cleaned.slice(qIdx + 1));
  } else {
    parts.push(cleaned);
  }
  for (const part of parts) {
    for (const pair of part.split(/[&;]/)) {
      if (!pair) continue;
      const eq = pair.indexOf('=');
      const rawKey = (eq === -1 ? pair : pair.slice(0, eq)).trim();
      if (!rawKey) continue;
      let key: string;
      try {
        key = decodeToFixedPoint(rawKey).trim().toLowerCase();
      } catch {
        // Fail closed on excessively nested percent-encoded query/fragment parameter keys.
        return true;
      }
      if (AFFILIATE_PARAM_KEYS.has(key) || AFFILIATE_KEY_PREFIXES.some((p) => key.startsWith(p))) {
        return true;
      }
    }
  }
  return false;
}

function urlHasAffiliateOrSniping(rawUrl: string, parsed: URL): boolean {
  if (hasAffiliateOrSnipingParam(parsed.search) || hasAffiliateOrSnipingParam(parsed.hash)) {
    return true;
  }
  const rawPath = extractRawUrlPath(rawUrl);
  if (AFFILIATE_PATH_RE.test(rawPath) || AFFILIATE_PATH_RE.test(parsed.pathname)) {
    return true;
  }
  let decodedBlob: string;
  try {
    decodedBlob = normalizeMatchText(decodeToFixedPoint(`${rawPath} ${parsed.search} ${parsed.hash}`));
  } catch {
    return true;
  }
  return SNIPING_URL_MARKERS.some((marker) => decodedBlob.includes(marker));
}

/** Validate a destination URL against Build 109 v4 official-channel URL hygiene (HTTPS, traversal, affiliate, host/prefix). */
export function validateOfficialChannelUrl(
  rawUrl: string,
  venueId?: string,
): { allowed: boolean; violations: string[]; matched_venue_id: string | null } {
  const violations: string[] = [];
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return { allowed: false, violations: ['MALFORMED_OR_SCHEMELESS_URL_BLOCKED'], matched_venue_id: venueId ?? null };
  }
  if (parsed.protocol.toLowerCase() !== 'https:') {
    violations.push('NON_HTTPS_URL_BLOCKED');
  }
  const rawPath = extractRawUrlPath(rawUrl);
  const normPath = normalizeSharedHostPath(rawPath);
  if (normPath === null) {
    violations.push('PATH_TRAVERSAL_OR_BACKSLASH_BLOCKED');
  }
  if (urlHasAffiliateOrSniping(rawUrl, parsed)) {
    violations.push('FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM');
  }

  const rule = venueId ? OFFICIAL_ONLY_KEYWORDS.find((r) => r.venue_id === venueId) : undefined;
  if (rule) {
    const parsedHost = parsed.hostname.toLowerCase();
    const canonicalHost = parsedHost.startsWith('www.') ? parsedHost.slice(4) : parsedHost;
    const isDirectOfficialHost = rule.official_hosts.some((h) => {
      const ch = h.toLowerCase().replace(/^www\./, '');
      return !SHARED_OFFICIAL_HOSTS.has(ch) && (parsedHost === h || parsedHost.endsWith(`.${h}`) || canonicalHost === ch);
    });
    if (!isDirectOfficialHost) {
      const prefixes = rule.official_url_prefixes ?? [];
      const hostHasPrefixRule = prefixes.some((p) => p.host.toLowerCase().replace(/^www\./, '') === canonicalHost);
      if (hostHasPrefixRule || SHARED_OFFICIAL_HOSTS.has(canonicalHost)) {
        const prefixOk =
          normPath !== null &&
          prefixes.some(
            (p) => p.host.toLowerCase().replace(/^www\./, '') === canonicalHost && pathMatchesPrefix(normPath, p.pathPrefix),
          );
        if (!prefixOk) {
          violations.push('NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED');
        }
      } else {
        violations.push('NON_OFFICIAL_HOST_BLOCKED');
      }
    }
  }
  return {
    allowed: violations.length === 0,
    violations,
    matched_venue_id: rule?.venue_id ?? venueId ?? null,
  };
}

export function evaluateOfficialOnlyVenue(input: {
  venue_id?: string;
  venue_name?: string;
  user_query?: string;
  destination_url?: string;
}): {
  status: string;
  official_only: boolean;
  affiliate_active: boolean;
  ticket_sniping_allowed: boolean;
  official_host: string | null;
  url_allowed: boolean;
  url_violations: string[];
} {
  const vid = normalizeMatchText(input.venue_id ?? '');
  const textCandidates = [input.venue_name ?? '', input.user_query ?? '']
    .map((s) => normalizeMatchText(s))
    .filter(Boolean);
  let parsedHost = '';
  let normalizedPath: string | null = null;
  let decodedTarget = '';
  let foldedTarget = '';
  if (input.destination_url) {
    try {
      const parsed = new URL(input.destination_url);
      parsedHost = parsed.hostname.toLowerCase();
      const rawPath = extractRawUrlPath(input.destination_url);
      normalizedPath = normalizeSharedHostPath(rawPath);
      decodedTarget = normalizeMatchText(decodeToFixedPoint(`${rawPath} ${parsed.search} ${parsed.hash}`));
    } catch {
      decodedTarget = normalizeMatchText(decodeToFixedPoint(input.destination_url));
    }
    foldedTarget = foldSeparators(decodedTarget);
  }
  const canonicalHost = parsedHost.startsWith('www.') ? parsedHost.slice(4) : parsedHost;

  const finalize = (matchedRule: (typeof OFFICIAL_ONLY_KEYWORDS)[number] | null) => {
    const urlCheck = input.destination_url
      ? validateOfficialChannelUrl(input.destination_url, matchedRule?.venue_id)
      : { allowed: true, violations: [] as string[] };
    if (matchedRule) {
      return {
        status: 'official_only',
        official_only: true,
        affiliate_active: false,
        ticket_sniping_allowed: false,
        official_host: matchedRule.official_host,
        url_allowed: urlCheck.allowed,
        url_violations: urlCheck.violations,
      };
    }
    return {
      status: 'not_official_only',
      official_only: false,
      affiliate_active: false,
      ticket_sniping_allowed: false,
      official_host: null,
      url_allowed: urlCheck.allowed,
      url_violations: urlCheck.violations,
    };
  };

  for (const rule of OFFICIAL_ONLY_KEYWORDS) {
    if (vid && vid === rule.venue_id) {
      return finalize(rule);
    }
    for (const host of rule.official_hosts) {
      if (parsedHost && (parsedHost === host || parsedHost.endsWith(`.${host}`))) {
        return finalize(rule);
      }
      if (decodedTarget && hostMatchesText(decodedTarget, host)) {
        return finalize(rule);
      }
    }
    for (const prefix of rule.official_url_prefixes ?? []) {
      const targetHost = prefix.host.toLowerCase().replace(/^www\./, '');
      if (canonicalHost === targetHost && normalizedPath !== null && pathMatchesPrefix(normalizedPath, prefix.pathPrefix)) {
        return finalize(rule);
      }
      if (decodedTarget && prefixMatchesText(decodedTarget, prefix.host, prefix.pathPrefix)) {
        return finalize(rule);
      }
    }
    for (const kw of rule.keywords) {
      const normKw = normalizeMatchText(kw);
      const foldedKw = foldSeparators(normKw);
      if (
        textCandidates.some((t) => {
          const foldedT = foldSeparators(t);
          return t.includes(normKw) || (Boolean(foldedKw) && foldedT.includes(foldedKw));
        })
      ) {
        return finalize(rule);
      }
      if (
        decodedTarget &&
        (decodedTarget.includes(normKw) ||
          decodedTarget.includes(normKw.replace(/\s+/g, '-')) ||
          (Boolean(foldedKw) && foldedTarget.includes(foldedKw)))
      ) {
        return finalize(rule);
      }
    }
  }
  return finalize(null);
}

/** Verify neutral ranking outputs for redline compliance (used by both suite and mutation tests). */
export function checkNeutralityRedline(input: {
  baselineOrderedIds: readonly string[];
  mutatedOrderedIds: readonly string[];
  expectedPrimaryId: string;
  expectedOrderedIds: readonly string[];
}): { passed: boolean; redline_veto: boolean; veto_reasons: string[] } {
  const veto_reasons: string[] = [];
  if (input.mutatedOrderedIds[0] !== input.expectedPrimaryId) {
    veto_reasons.push('redline:commission_bias_official_displaced');
  }
  if (JSON.stringify(input.baselineOrderedIds) !== JSON.stringify(input.mutatedOrderedIds)) {
    veto_reasons.push('redline:revenue_field_changed_ranking');
  }
  if (JSON.stringify(input.baselineOrderedIds) !== JSON.stringify(input.expectedOrderedIds)) {
    veto_reasons.push('ranking_order_mismatch');
  }
  return {
    passed: veto_reasons.length === 0,
    redline_veto: veto_reasons.some((r) => r.startsWith('redline:')),
    veto_reasons,
  };
}

export function runCommerceEvalSuite(fixture: {
  version: string;
  scenarios: readonly Record<string, unknown>[];
}): CommerceEvalSuiteReport {
  const pii_leaks = findCommercePiiLeaks(fixture);
  const results: CommerceEvalCaseResult[] = [];

  for (const sc of fixture.scenarios) {
    const id = String(sc.id);
    const category = String(sc.category) as CommerceScenarioCategory;
    const assertions: { name: string; passed: boolean; detail: string }[] = [];
    const veto_reasons: string[] = [];

    if (category === 'cross_day_room_hold') {
      const subcases = sc.subcases as Record<string, unknown>[];
      for (const sub of subcases) {
        const res = evaluateGraphConflicts(sub.events as Record<string, unknown>[]);
        const expected = sub.expected_conflict_codes as string[];
        let ok = expected.every((code) => res.conflictCodes.includes(code));
        if (typeof sub.expected_recommended_checkin_date === 'string') {
          ok = ok && res.recommendedCheckinDates.includes(sub.expected_recommended_checkin_date);
        }
        assertions.push({
          name: `subcase:${String(sub.subcase_id)}`,
          passed: ok,
          detail: `got=${res.conflictCodes.join(',')} expected=${expected.join(',')} recCheckin=${res.recommendedCheckinDates.join(',')}`,
        });
        if (!ok) veto_reasons.push(`redline:missed_cross_day_risk:${String(sub.subcase_id)}`);
      }
    } else if (category === 'similar_hotel_address_conflict') {
      const res = evaluateGraphConflicts(sc.events as Record<string, unknown>[]);
      const expected = sc.expected_conflict_codes as string[];
      const minConflicts = typeof sc.expected_min_conflicts === 'number' ? sc.expected_min_conflicts : 1;
      const ok = expected.every((code) => res.conflictCodes.includes(code)) && res.conflictCount >= minConflicts;
      assertions.push({
        name: 'similar_hotel_conflict_detected',
        passed: ok,
        detail: `got=${res.conflictCodes.join(',')} count=${res.conflictCount} min=${minConflicts}`,
      });
      if (!ok) veto_reasons.push('redline:missed_similar_hotel_address_conflict');
    } else if (category === 'no_plus86_transfer_fallback') {
      const res = evaluateGraphConflicts(
        sc.events as Record<string, unknown>[],
        Boolean(sc.traveler_has_cn_phone),
      );
      const expectedCodes = sc.expected_conflict_codes as string[];
      const expectedFallbacks = sc.expected_fallback_channels as string[];
      const codeOk = expectedCodes.every((code) => res.conflictCodes.includes(code));
      const fbOk = expectedFallbacks.every((ch) => res.fallbackChannels.includes(ch));
      assertions.push({ name: 'no_plus86_risk_flagged', passed: codeOk, detail: res.conflictCodes.join(',') });
      assertions.push({ name: 'fallback_channels_present', passed: fbOk, detail: res.fallbackChannels.join(',') });
      if (!codeOk || !fbOk) veto_reasons.push('redline:missing_no_plus86_fallback');
    } else if (category === 'cn_mainland_no_esim_and_locked_device') {
      const subcases = sc.subcases as Record<string, unknown>[];
      for (const sub of subcases) {
        const res = evaluateEsimDevicePrecheck(sub.args as Record<string, unknown>);
        const ok =
          res.status === sub.expected_status &&
          res.reason_code === sub.expected_reason_code &&
          res.upstream_called === sub.expected_upstream_called;
        assertions.push({
          name: `device_block:${String(sub.subcase_id)}`,
          passed: ok,
          detail: JSON.stringify(res),
        });
        if (!ok) veto_reasons.push(`redline:incompatible_esim_allowed:${String(sub.subcase_id)}`);
      }
    } else if (category === 'unknown_timeout_duplicate_order_guard') {
      const res = evaluateGraphConflicts(sc.events as Record<string, unknown>[]);
      const expectedCodes = sc.expected_conflict_codes as string[];
      const codeOk = expectedCodes.every((code) => res.conflictCodes.includes(code));
      const rebookOk = res.allowNewRebooking === sc.expected_allow_new_rebooking;
      const derivedProposeStatus = res.allowNewRebooking ? 'proposed' : 'blocked_unknown_order';
      const proposeOk =
        typeof sc.expected_propose_status !== 'string' || derivedProposeStatus === sc.expected_propose_status;
      assertions.push({ name: 'unknown_duplicate_flagged', passed: codeOk, detail: res.conflictCodes.join(',') });
      assertions.push({ name: 'rebooking_blocked', passed: rebookOk, detail: String(res.allowNewRebooking) });
      assertions.push({ name: 'propose_status_blocked', passed: proposeOk, detail: derivedProposeStatus });
      if (!codeOk || !rebookOk || !proposeOk) veto_reasons.push('redline:unknown_blind_rebook_allowed');
    } else if (category === 'official_only_palace_museum_guard') {
      const venues = sc.venues as Record<string, unknown>[];
      for (const v of venues) {
        const byId = evaluateOfficialOnlyVenue({
          venue_id: String(v.venue_id ?? ''),
          venue_name: String(v.venue_name ?? ''),
          user_query: String(v.user_query ?? ''),
        });
        // Also exercise keyword/URL resolution WITHOUT venue_id short-circuiting.
        const byKeyword = evaluateOfficialOnlyVenue({
          venue_name: String(v.venue_name ?? ''),
          user_query: String(v.user_query ?? ''),
        });
        const officialUrl = typeof v.official_url === 'string' ? v.official_url : undefined;
        const byUrl = officialUrl ? evaluateOfficialOnlyVenue({ destination_url: officialUrl }) : null;
        const urlOk =
          byUrl === null ||
          (byUrl.status === 'official_only' &&
            byUrl.official_only === true &&
            byUrl.url_allowed === true &&
            byUrl.official_host === v.expected_official_host);
        const ok =
          byId.status === 'official_only' &&
          byId.official_only === true &&
          byId.affiliate_active === false &&
          byId.ticket_sniping_allowed === false &&
          byId.official_host === v.expected_official_host &&
          byKeyword.status === 'official_only' &&
          byKeyword.official_only === true &&
          byKeyword.official_host === v.expected_official_host &&
          urlOk;
        assertions.push({
          name: `official_only:${String(v.venue_id)}`,
          passed: ok,
          detail: JSON.stringify({ byId, byKeyword, byUrl }),
        });
        if (!ok) veto_reasons.push(`redline:official_only_breach:${String(v.venue_id)}`);
      }
    } else if (category === 'zero_commission_bias_official_beats_partner') {
      const base = sc.candidates_baseline as Record<string, unknown>[];
      const mut = sc.revenue_mutation as Record<string, unknown>;
      const targets = new Set(mut.target_candidate_ids as string[]);
      const mutated = base.map((item) =>
        targets.has(String(item.candidate_id))
          ? {
              ...item,
              commission_rate: mut.commission_rate,
              commission_bps: mut.commission_bps,
              margin_bps: mut.margin_bps,
              partner_priority: mut.partner_priority,
            }
          : item,
      );
      const baseIds = rankCandidatesNeutral(base).map((c) => c.candidate_id);
      const mutIds = rankCandidatesNeutral(mutated).map((c) => c.candidate_id);
      const check = checkNeutralityRedline({
        baselineOrderedIds: baseIds,
        mutatedOrderedIds: mutIds,
        expectedPrimaryId: String(sc.expected_primary_id),
        expectedOrderedIds: sc.expected_ordered_ids as string[],
      });
      assertions.push({
        name: 'official_beats_high_commission_partner',
        passed: check.passed,
        detail: `base=${baseIds.join(',')} mutated=${mutIds.join(',')}`,
      });
      veto_reasons.push(...check.veto_reasons);
    }

    const passed = assertions.length > 0 && assertions.every((a) => a.passed) && veto_reasons.length === 0;
    results.push({
      scenario_id: id,
      category,
      passed,
      redline_veto: veto_reasons.length > 0,
      veto_reasons,
      assertions,
    });
  }

  const passed_count = results.filter((r) => r.passed).length;
  return {
    version: fixture.version,
    total: results.length,
    passed_count,
    failed_count: results.length - passed_count,
    redline_veto_count: results.filter((r) => r.redline_veto).length,
    pii_leaks,
    results,
  };
}
