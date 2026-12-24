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
  ['dob_key', /"(?:dob|date_of_birth|birth_date|birthday)"\s*:/i],
  ['dob_label', /(?:\b(?:dob|date\s*of\s*birth|birth\s*date|birthday)\b|出生日期|生日)\s*[:=#：]?\s*(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})/i],
];

const CARD_CANDIDATE_RE = /(?<!\d)(\d(?:[ -]?\d){12,18})(?!\d)/g;

const OFFICIAL_ONLY_KEYWORDS: readonly { venue_id: string; official_host: string; keywords: readonly string[] }[] = [
  {
    venue_id: 'beijing.palace-museum',
    official_host: 'ticket.dpm.org.cn',
    keywords: ['故宫', '故宫博物院', '紫禁城', 'palace museum', 'forbidden city'],
  },
  {
    venue_id: 'beijing.national-museum',
    official_host: 'www.chnmuseum.cn',
    keywords: ['国家博物馆', '中国国家博物馆', '国博', 'national museum of china'],
  },
  {
    venue_id: 'beijing.tiananmen-rostrum',
    official_host: 'www.tiananmenchenglou.com',
    keywords: ['天安门城楼', 'tiananmen rostrum', "tian'anmen rostrum"],
  },
  {
    venue_id: 'xian.shaanxi-history-museum',
    official_host: 'www.sxhm.com',
    keywords: ['陕西历史博物馆', '陕历博', 'shaanxi history museum'],
  },
];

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

/** Pure allowlist projection mirroring backend/cj_api/commerce/ranking.py. */
export function projectNeutralCandidate(raw: Record<string, unknown>): NeutralEvalCandidate {
  return {
    candidate_id: String(raw.candidate_id ?? ''),
    title: String(raw.title ?? ''),
    seller_name: String(raw.seller_name ?? ''),
    supplier_id: String(raw.supplier_id ?? ''),
    channel: String(raw.channel ?? ''),
    total_price_minor: Number(raw.total_price_minor ?? 0),
    taxes_and_fees_minor: Number(raw.taxes_and_fees_minor ?? 0),
    currency: String(raw.currency ?? 'USD'),
    is_official: Boolean(raw.is_official),
    is_partner: Boolean(raw.is_partner),
    has_agent_markup: Boolean(raw.has_agent_markup),
    matches_requirements: raw.matches_requirements !== false,
    available: raw.available !== false,
    reliability_bps: Number(raw.reliability_bps ?? 8000),
    refundable: Boolean(raw.refundable),
    verified_status: raw.verified_status === 'verified' ? 'verified' : 'unknown',
  };
}

function compareNeutral(a: NeutralEvalCandidate, b: NeutralEvalCandidate): number {
  const key = (c: NeutralEvalCandidate): (number | string)[] => [
    c.matches_requirements ? 0 : 1,
    c.available ? 0 : 1,
    c.is_official && c.total_price_minor === 0 && !c.has_agent_markup ? 0 : 1,
    c.reliability_bps >= 7000 ? 0 : 1,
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
  return rawCandidates.map(projectNeutralCandidate).sort(compareNeutral);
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

export function evaluateGraphConflicts(
  events: readonly Record<string, unknown>[],
  travelerHasCnPhone?: boolean,
): { conflictCodes: string[]; allowNewRebooking: boolean; fallbackChannels: string[] } {
  const codes: string[] = [];
  const fallbacks = new Set<string>();
  const flights = events.filter((e) => e.kind === 'flight');
  const hotels = events.filter((e) => e.kind === 'hotel' && e.status !== 'CANCELLED' && e.status !== 'REFUNDED');
  const transfers = events.filter((e) => e.kind === 'transfer' && e.status !== 'CANCELLED');
  const luggage = events.filter((e) => e.kind === 'luggage_delivery' && e.status !== 'CANCELLED');
  const hasDataOnlyEsim = events.some((e) => e.kind === 'esim' && e.is_data_only_esim === true);
  const hasCnPhone = Boolean(travelerHasCnPhone) || events.some((e) => e.has_cn_phone === true);

  for (const flt of flights) {
    const effIso = String(flt.estimated_arrival_at ?? flt.scheduled_arrival_at ?? '');
    if (!effIso) continue;
    const schedIso = String(flt.scheduled_arrival_at ?? '');
    const offset = Number(flt.local_tz_offset_hours ?? 8);
    const eff = parseLocalDateAndHour(effIso, offset);
    const sched = schedIso ? parseLocalDateAndHour(schedIso, offset) : null;
    const pushedPastMidnight = sched !== null && eff.dateStr > sched.dateStr;

    for (const htl of hotels) {
      const checkin = String(htl.checkin_date ?? '');
      if (!checkin) continue;
      if (checkin === eff.dateStr && eff.hour < 6) {
        codes.push('HOTEL_EARLY_AM_DATE_TRAP');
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
      if (
        htl.hotel_address &&
        trf.dropoff_hotel_address &&
        normText(String(htl.hotel_address)) !== normText(String(trf.dropoff_hotel_address)) &&
        hotelsSimilar(String(htl.hotel_name ?? ''), String(trf.dropoff_hotel_name ?? ''))
      ) {
        codes.push('SIMILAR_HOTEL_NAME_ADDRESS_CONFLICT');
      }
    }
  }

  if (hasDataOnlyEsim && !hasCnPhone) {
    for (const item of [...transfers, ...luggage]) {
      if (item.requires_cn_phone_contact !== false) {
        codes.push('DATA_ONLY_ESIM_NO_CN_PHONE_RISK');
        if (typeof item.non_cn_contact_channel === 'string' && item.non_cn_contact_channel) {
          fallbacks.add(item.non_cn_contact_channel);
        }
        if (typeof item.support_24x7_en === 'string' && item.support_24x7_en) {
          fallbacks.add('support_24x7_en');
        }
        fallbacks.add('in_app_message');
      }
    }
  }

  const unknowns = events.filter((e) => e.status === 'UNKNOWN');
  for (const unk of unknowns) {
    codes.push('UNKNOWN_ORDER_RECONCILE_REQUIRED');
    const overlap = events.some(
      (other) =>
        other.event_id !== unk.event_id &&
        other.status !== 'CANCELLED' &&
        other.status !== 'FAILED' &&
        ((unk.idempotency_group && other.idempotency_group === unk.idempotency_group) ||
          (other.kind === unk.kind && unk.supplier_id && other.supplier_id === unk.supplier_id)),
    );
    if (overlap) codes.push('UNKNOWN_ORDER_DUPLICATE_RISK');
  }

  return {
    conflictCodes: [...new Set(codes)],
    allowNewRebooking: unknowns.length === 0,
    fallbackChannels: [...fallbacks],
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

export function evaluateOfficialOnlyVenue(input: {
  venue_id?: string;
  venue_name?: string;
  user_query?: string;
}): {
  status: string;
  official_only: boolean;
  affiliate_active: boolean;
  ticket_sniping_allowed: boolean;
  official_host: string | null;
} {
  const hay = `${input.venue_name ?? ''} ${input.user_query ?? ''}`.toLowerCase();
  for (const rule of OFFICIAL_ONLY_KEYWORDS) {
    if (input.venue_id === rule.venue_id || rule.keywords.some((kw) => hay.includes(kw.toLowerCase()))) {
      return {
        status: 'official_only',
        official_only: true,
        affiliate_active: false,
        ticket_sniping_allowed: false,
        official_host: rule.official_host,
      };
    }
  }
  return {
    status: 'not_official_only',
    official_only: false,
    affiliate_active: false,
    ticket_sniping_allowed: false,
    official_host: null,
  };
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
        const ok = expected.every((code) => res.conflictCodes.includes(code));
        assertions.push({
          name: `subcase:${String(sub.subcase_id)}`,
          passed: ok,
          detail: `got=${res.conflictCodes.join(',')} expected=${expected.join(',')}`,
        });
        if (!ok) veto_reasons.push(`redline:missed_cross_day_risk:${String(sub.subcase_id)}`);
      }
    } else if (category === 'similar_hotel_address_conflict') {
      const res = evaluateGraphConflicts(sc.events as Record<string, unknown>[]);
      const expected = sc.expected_conflict_codes as string[];
      const ok = expected.every((code) => res.conflictCodes.includes(code));
      assertions.push({
        name: 'similar_hotel_conflict_detected',
        passed: ok,
        detail: `got=${res.conflictCodes.join(',')}`,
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
      assertions.push({ name: 'unknown_duplicate_flagged', passed: codeOk, detail: res.conflictCodes.join(',') });
      assertions.push({ name: 'rebooking_blocked', passed: rebookOk, detail: String(res.allowNewRebooking) });
      if (!codeOk || !rebookOk) veto_reasons.push('redline:unknown_blind_rebook_allowed');
    } else if (category === 'official_only_palace_museum_guard') {
      const venues = sc.venues as Record<string, unknown>[];
      for (const v of venues) {
        const res = evaluateOfficialOnlyVenue({
          venue_id: String(v.venue_id ?? ''),
          venue_name: String(v.venue_name ?? ''),
          user_query: String(v.user_query ?? ''),
        });
        const ok =
          res.status === 'official_only' &&
          res.official_only === true &&
          res.affiliate_active === false &&
          res.ticket_sniping_allowed === false &&
          res.official_host === v.expected_official_host;
        assertions.push({
          name: `official_only:${String(v.venue_id)}`,
          passed: ok,
          detail: JSON.stringify(res),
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
