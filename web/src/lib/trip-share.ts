// Public shared trip (/t/{short_id}) allowlist sanitizer, zero-PII firewall & safe HTML renderer.
// Mirrors backend/cj_api/trip_share.py fail-closed invariants 1:1. Pure zero-dependency TypeScript.

export const SHORT_ID_RE = /^[a-z0-9]{10,16}$/;
export const REF_TOKEN_RE = /^[a-f0-9]{8,32}$/;
const APP_STORE_ID_RE = /^\d{6,15}$/;

function formatSmartAppBanner(appStoreId: string | null | undefined, canonicalUrl: string): string | null {
  const id = String(appStoreId || '').trim();
  if (!APP_STORE_ID_RE.test(id) || /^0+$/.test(id)) return null;
  if (/^https:\/\/go2china\.space(\/[^\s,]*)?$/.test(canonicalUrl)) {
    return `app-id=${id}, app-argument=${canonicalUrl}`;
  }
  return `app-id=${id}`;
}

const FORBIDDEN_KEY_TOKENS = [
  'room', 'suite', 'floor_room', '房号', '房间号', '客房号',
  'pnr', 'booking_ref', 'booking_code', 'booking_no', 'booking_number',
  'confirmation_code', 'confirmation_no', 'reservation_no', 'record_locator',
  'eticket', 'ticket_no', 'flight_booking', 'order_id', '订单号', '预订号',
  'passport', 'id_card', 'national_id', 'resident_id', 'ssn', 'iban', '护照', '身份证',
  'phone', 'mobile', 'tel', 'whatsapp', 'wechat', 'wxid', '手机', '电话', '微信',
  'email', 'mail', '邮箱',
  'allerg', 'dietary', 'halal', 'kosher', 'vegan', 'vegetarian', 'gluten', 'celiac', 'lactose',
  'medical', 'medication', 'medicine', 'health', 'diagnosis', 'insulin', 'pregnant', 'asthma', 'diabetes',
  '过敏', '病史', '用药', '忌口', '清真', '乳糖', '哮喘', '糖尿病', '麸质',
  'memory', 'memories', 'private_note', 'personal_note', 'guest_name', 'traveler_name',
  'companion_name', 'full_name', 'first_name', 'last_name', 'dob', 'birth',
  'card_number', 'pan', 'cvv', 'cvc', 'amount_paid', 'price_paid',
];

const EMAIL_RE = /[^\s@<>"'(),;:]+@[^\s@<>"'(),;:]+\.[A-Za-z]{2,}/;
const CN_ID_RE = /(?<![0-9])[1-8][0-9]{5}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9A-Za-z])/;
const CN_MOBILE_RE = /(?<!\d)1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)/;
const INTL_PHONE_RE = /(?<!\w)(?:\+|00)\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){1,4}(?!\w)/;
const INTL_COMPACT_PHONE_RE = /(?<!\w)(?:\+|00)[1-9]\d{7,14}(?!\w)/;
const US_PHONE_RE = /(?<!\d)(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)/;
const ROOM_RE = /(?:(?<![A-Za-z0-9])(?:room|rm|suite|ste)\.?\s*(?:no\.?|number|#)?\s*[:=#：]?\s*\d{1,5}[A-Za-z]?(?![A-Za-z0-9])|(?:房号|房间号|房间|客房号|套房号)\s*[:=#：]?\s*[A-Za-z0-9-]{1,10}|(?<!\d)\d{3,5}\s*(?:号房|室|房)|(?<![A-Za-z0-9])#\s*\d{3,5}[A-Za-z]?(?![A-Za-z0-9]))/i;
const PNR_RE = /(?:\b(?:pnr|record\s*locator|booking\s*(?:ref|code|no|number|#)|confirmation\s*(?:code|no|number|#)|e-?ticket)\b|订单号|预订号|确认码)\s*[:=#：]?\s*[A-Za-z0-9-]{5,24}/i;
const PASSPORT_RE = /(?<![A-Za-z0-9])(?:[A-Za-z]{1,2}[0-9]{6,9}|(?:passport|护照)\s*(?:no\.?|number|#|号)?\s*[:=#：]?\s*[A-Za-z0-9]{6,12})(?![A-Za-z0-9])/i;
const IBAN_RE = /\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b/;
const ALLERGY_MED_RE = /(?:\b(?:allerg(?:y|ic|ies|en)|anaphyla\w*|epipen|peanut\s*allerg\w*|shellfish\s*allerg\w*|nut[- ]?free|gluten[- ]?free|celiac|coeliac|lactose\s*intoleran\w*|halal|kosher|penicillin|insulin|diabetes|diabetic|asthma|prescription|pregnant)\b|过敏|花生过敏|海鲜过敏|清真|乳糖不耐受|哮喘|糖尿病|麸质|青霉素|胰岛素|处方药|病史|孕妇|忌口)/i;
const CARD_CANDIDATE_RE = /(?<!\d)(?:\d[\s-]?){13,19}(?!\d)/g;

export interface PublicTripStop {
  stop_index: number;
  place_id: string | null;
  name_en: string;
  name_zh: string | null;
  area_label: string | null;
  category: string;
  time_slot: string | null;
  public_address_zh: string | null;
  official_only: boolean;
  official_booking_rule: string | null;
  notes_public: string | null;
}

export interface PublicTripDay {
  day_index: number;
  city_label: string | null;
  theme: string | null;
  stops: PublicTripStop[];
}

export interface PublicTripSnapshot {
  short_id: string;
  share_url: string;
  universal_link_clone_url: string;
  sharer_ref_token?: string;
  noindex: boolean;
  view_count: number;
  votes: Record<string, { upvote: number; swap: number }>;
  trip: {
    schema: string;
    title: string;
    locale: string;
    city_keys: string[];
    days_count: number;
    days: PublicTripDay[];
    privacy_policy: string;
  };
}

function luhnValid(digits: string): boolean {
  if (!/^\d{13,19}$/.test(digits)) return false;
  let sum = 0;
  let dbl = false;
  for (let i = digits.length - 1; i >= 0; i -= 1) {
    let d = digits.charCodeAt(i) - 48;
    if (dbl) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    dbl = !dbl;
  }
  return sum % 10 === 0;
}

function normalizeForPiiScan(text: string): string {
  return text.normalize('NFKC').replace(/\p{Cf}/gu, '');
}

export function detectPublicSharePii(text: string): string | null {
  if (typeof text !== 'string' || !text) return null;
  const norm = normalizeForPiiScan(text);
  if (EMAIL_RE.test(norm)) return 'email_detected';
  if (CN_ID_RE.test(norm)) return 'cn_id_detected';
  if (
    CN_MOBILE_RE.test(norm) ||
    INTL_PHONE_RE.test(norm) ||
    INTL_COMPACT_PHONE_RE.test(norm) ||
    US_PHONE_RE.test(norm)
  ) {
    return 'phone_detected';
  }
  if (ROOM_RE.test(norm)) return 'room_number_detected';
  if (PNR_RE.test(norm)) return 'pnr_or_booking_ref_detected';
  if (PASSPORT_RE.test(norm)) return 'passport_detected';
  if (IBAN_RE.test(norm)) return 'iban_detected';
  if (ALLERGY_MED_RE.test(norm)) return 'allergy_or_medical_detected';
  CARD_CANDIDATE_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = CARD_CANDIDATE_RE.exec(norm)) !== null) {
    const digits = m[0].replace(/\D/g, '');
    if (luhnValid(digits)) return 'card_number_detected';
  }
  return null;
}

export function isForbiddenShareKey(key: string): boolean {
  const norm = normalizeForPiiScan(String(key || '')).trim().toLowerCase();
  return FORBIDDEN_KEY_TOKENS.some((tok) => norm.includes(tok));
}

export function assertZeroPiiPayload(value: unknown, path = '$'): void {
  if (typeof value === 'string') {
    const reason = detectPublicSharePii(value);
    if (reason) throw new Error(`PII detected at ${path}: ${reason}`);
    return;
  }
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      assertZeroPiiPayload(value[i], `${path}[${i}]`);
    }
    return;
  }
  if (value && typeof value === 'object') {
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (isForbiddenShareKey(k)) {
        throw new Error(`Forbidden PII key at ${path}: ${k}`);
      }
      assertZeroPiiPayload(v, `${path}.${k}`);
    }
  }
}

export function buildUniversalLinkCloneUrl(shortId: string, refToken?: string | null): string {
  const cleanId = String(shortId || '').trim().toLowerCase();
  if (!SHORT_ID_RE.test(cleanId)) {
    throw new Error('invalid_short_id');
  }
  const base = `https://go2china.space/t/${cleanId}?action=clone`;
  if (refToken && REF_TOKEN_RE.test(refToken)) {
    return `${base}&ref=${refToken}`;
  }
  return base;
}

export function escapeHtml(input: unknown): string {
  return String(input ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function renderSharedTripHtml(
  snapshot: PublicTripSnapshot,
  options: { appStoreId?: string | null } = {},
): string {
  if (!SHORT_ID_RE.test(snapshot.short_id)) {
    throw new Error('invalid_short_id');
  }
  assertZeroPiiPayload(snapshot.trip, 'trip');
  const title = snapshot.trip.title;
  const canonical = `https://go2china.space/t/${snapshot.short_id}`;
  const cloneUrl = buildUniversalLinkCloneUrl(snapshot.short_id, snapshot.sharer_ref_token);
  const smartBanner = formatSmartAppBanner(options.appStoreId ?? null, cloneUrl);
  const robots = snapshot.noindex === false ? 'index, follow' : 'noindex, nofollow';

  const daySections = snapshot.trip.days
    .map((day) => {
      const stopCards = day.stops
        .map((stop) => {
          const slotKey = `d${day.day_index}_s${stop.stop_index}`;
          const voteCounts = snapshot.votes?.[slotKey] || { upvote: 0, swap: 0 };
          const zhName = stop.name_zh ? `<span class="ts-zh" lang="zh-CN">${escapeHtml(stop.name_zh)}</span>` : '';
          const timeChip = stop.time_slot ? `<span class="ts-chip">${escapeHtml(stop.time_slot)}</span>` : '';
          const officialChip = stop.official_only
            ? '<span class="ts-chip ts-chip--official">Official channel only · Zero commission</span>'
            : '';
          const ruleLine = stop.official_booking_rule
            ? `<p class="ts-meta">${escapeHtml(stop.official_booking_rule)}</p>`
            : '';
          const noteLine = stop.notes_public
            ? `<p class="ts-note">${escapeHtml(stop.notes_public)}</p>`
            : '';
          const taxiBtn = stop.name_zh || stop.public_address_zh
            ? `<button type="button" class="ts-btn ts-btn--ghost" data-taxi-name="${escapeHtml(stop.name_zh || stop.name_en)}" data-taxi-addr="${escapeHtml(stop.public_address_zh || '')}">Show Chinese Driver Card</button>`
            : '';
          return `<li class="ts-stop" data-day="${day.day_index}" data-stop="${stop.stop_index}">
            <div class="ts-stop-head">
              <div>
                <h3>${escapeHtml(stop.name_en)}</h3>
                ${zhName}
              </div>
              <div class="ts-chips">${timeChip}${officialChip}</div>
            </div>
            ${stop.area_label ? `<p class="ts-area">${escapeHtml(stop.area_label)}</p>` : ''}
            ${ruleLine}
            ${noteLine}
            <div class="ts-stop-actions">
              <button type="button" class="ts-btn" data-vote-btn data-day="${day.day_index}" data-stop="${stop.stop_index}" data-reaction="upvote">Vote Keep (<span data-vote-count="${slotKey}:upvote">${voteCounts.upvote || 0}</span>)</button>
              <button type="button" class="ts-btn ts-btn--ghost" data-vote-btn data-day="${day.day_index}" data-stop="${stop.stop_index}" data-reaction="swap">Suggest Swap (<span data-vote-count="${slotKey}:swap">${voteCounts.swap || 0}</span>)</button>
              ${taxiBtn}
            </div>
          </li>`;
        })
        .join('\n');

      const dayHeading = [
        `Day ${day.day_index}`,
        day.city_label ? day.city_label : null,
        day.theme ? day.theme : null,
      ]
        .filter(Boolean)
        .join(' · ');

      return `<section class="ts-day">
        <h2>${escapeHtml(dayHeading)}</h2>
        <ol class="ts-stops">${stopCards}</ol>
      </section>`;
    })
    .join('\n');

  return `<!doctype html>
<html lang="${escapeHtml(snapshot.trip.locale || 'en')}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>${escapeHtml(title)} — Shared China Itinerary | Go2China</title>
  <meta name="robots" content="${robots}" />
  <meta name="description" content="Login-free interactive China trip snapshot shared from Go2China with strict zero-PII redaction." />
  ${smartBanner ? `<meta name="apple-itunes-app" content="${escapeHtml(smartBanner)}" />` : ''}
  <link rel="canonical" href="${escapeHtml(canonical)}" />
  <link rel="icon" type="image/png" href="/assets/g2c-logo.png" />
  <link rel="stylesheet" href="/chat/trip-share.css" />
</head>
<body data-share-id="${escapeHtml(snapshot.short_id)}">
  <header class="ts-top">
    <a class="ts-brand" href="/">
      <img src="/assets/g2c-logo.png" width="32" height="32" alt="Go2China" />
      <span>go2china.space</span>
    </a>
    <nav class="ts-nav">
      <a class="ts-btn ts-btn--ghost" href="/plan">Open /plan Workbench</a>
      <a class="ts-btn ts-btn--primary" href="${escapeHtml(cloneUrl)}" data-clone-link>Clone in Go2China App</a>
    </nav>
  </header>
  <main class="ts-main">
    <section class="ts-hero">
      <span class="ts-badge">Shared Trip · Login-Free · Strict Zero-PII Allowlist</span>
      <h1>${escapeHtml(title)}</h1>
      <p class="ts-sub">No login required to browse or vote on stops. Hotel room numbers, flight PNRs, passport numbers, phone numbers, emails, and dietary or allergy notes are permanently excluded from shared links.</p>
      <div class="ts-hero-cta">
        <a class="ts-btn ts-btn--primary" href="${escapeHtml(cloneUrl)}">Clone into Go2China iOS App →</a>
        <a class="ts-btn" href="/start">China Ready Starter Pack ($34.99)</a>
      </div>
    </section>
    ${daySections}
  </main>
  <div id="ts-taxi-modal" class="ts-modal" hidden role="dialog" aria-modal="true" aria-labelledby="ts-taxi-title">
    <div class="ts-modal-card">
      <p class="ts-modal-label">Show to driver (Simplified Chinese)</p>
      <h2 id="ts-taxi-title" class="ts-modal-zh" lang="zh-CN"></h2>
      <p id="ts-taxi-addr" class="ts-modal-addr" lang="zh-CN"></p>
      <button type="button" class="ts-btn ts-btn--primary" id="ts-taxi-close">Close</button>
    </div>
  </div>
  <footer class="ts-foot">
    <p>Shared via Go2China (go2china.space) · Read-only privacy snapshot · <a href="/privacy">Privacy Policy</a></p>
  </footer>
  <script type="module" src="/chat/trip-share-client.js"></script>
</body>
</html>`;
}
