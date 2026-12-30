// Same-origin Vercel Function (hkg1) for login-free interactive shared trip H5 (/t/{short_id})
// and authenticated owner share creation/revocation.
// Aligned 1:1 with backend/cj_api/trip_share.py zero-PII firewall and web/api/chat.js security baseline.
"use strict";

const { createHmac, randomBytes } = require("node:crypto");
const {
  SESSION,
  clearCookie,
  sessionKey,
  safeEqual,
  unseal,
} = require("./_chat-session");

const { resolveHkUpstreamBase } = require("./_hk-upstream");

let testUpstreamOverride = null;
const SITE = "https://go2china.space";
const SHORT_ID_RE = /^[a-z0-9]{10,16}$/;
const REF_TOKEN_RE = /^[a-f0-9]{8,32}$/;
const APP_STORE_ID_RE = /^\d{6,15}$/;
const MAX_UPSTREAM_SHARE_BYTES = 524288;
const EPHEMERAL_VOTER_SALT = randomBytes(32);

/**
 * Derive a daily-salted zero-PII 32-hex HMAC fingerprint for login-free companion votes so
 * travelers behind the same Vercel egress IP keep distinct per-companion vote dedupe buckets.
 */
function computeAnonymousVoterToken(req) {
  const key = sessionKey() || EPHEMERAL_VOTER_SALT;
  const xff = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim();
  const peer = xff || String(req.socket?.remoteAddress || "anon");
  const ua = String(req.headers["user-agent"] || "").slice(0, 160);
  const daySalt = new Date().toISOString().slice(0, 10);
  return createHmac("sha256", key)
    .update(`g2c-trip-vote-v1:${daySalt}:${peer}:${ua}`)
    .digest("hex")
    .slice(0, 32);
}

const FORBIDDEN_KEY_TOKENS = [
  "room", "suite", "floor_room", "房号", "房间号", "客房号",
  "pnr", "booking_ref", "booking_code", "booking_no", "booking_number",
  "confirmation_code", "confirmation_no", "reservation_no", "record_locator",
  "eticket", "ticket_no", "flight_booking", "order_id", "订单号", "预订号",
  "passport", "id_card", "national_id", "resident_id", "ssn", "iban", "护照", "身份证",
  "phone", "mobile", "tel", "whatsapp", "wechat", "wxid", "手机", "电话", "微信",
  "email", "mail", "邮箱",
  "allerg", "dietary", "halal", "kosher", "vegan", "vegetarian", "gluten", "celiac", "lactose",
  "medical", "medication", "medicine", "health", "diagnosis", "insulin", "pregnant", "asthma", "diabetes",
  "过敏", "病史", "用药", "忌口", "清真", "乳糖", "哮喘", "糖尿病", "麸质",
  "memory", "memories", "private_note", "personal_note", "guest_name", "traveler_name",
  "companion_name", "full_name", "first_name", "last_name", "dob", "birth",
  "card_number", "pan", "cvv", "cvc", "amount_paid", "price_paid",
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

class Problem extends Error {
  constructor(http, code) {
    super(code);
    this.http = http;
  }
}

function luhnValid(digits) {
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

function normalizeForPiiScan(text) {
  return text.normalize("NFKC").replace(/\p{Cf}/gu, "");
}

function detectPii(text) {
  if (typeof text !== "string" || !text) return null;
  const norm = normalizeForPiiScan(text);
  if (EMAIL_RE.test(norm)) return "email_detected";
  if (CN_ID_RE.test(norm)) return "cn_id_detected";
  if (
    CN_MOBILE_RE.test(norm) ||
    INTL_PHONE_RE.test(norm) ||
    INTL_COMPACT_PHONE_RE.test(norm) ||
    US_PHONE_RE.test(norm)
  ) {
    return "phone_detected";
  }
  if (ROOM_RE.test(norm)) return "room_number_detected";
  if (PNR_RE.test(norm)) return "pnr_or_booking_ref_detected";
  if (PASSPORT_RE.test(norm)) return "passport_detected";
  if (IBAN_RE.test(norm)) return "iban_detected";
  if (ALLERGY_MED_RE.test(norm)) return "allergy_or_medical_detected";
  CARD_CANDIDATE_RE.lastIndex = 0;
  let m;
  while ((m = CARD_CANDIDATE_RE.exec(norm)) !== null) {
    const digits = m[0].replace(/\D/g, "");
    if (luhnValid(digits)) return "card_number_detected";
  }
  return null;
}

function assertZeroPii(node, path = "$") {
  if (typeof node === "string") {
    const reason = detectPii(node);
    if (reason) throw new Problem(502, "share_pii_blocked");
    return;
  }
  if (Array.isArray(node)) {
    for (let i = 0; i < node.length; i += 1) assertZeroPii(node[i], `${path}[${i}]`);
    return;
  }
  if (node && typeof node === "object") {
    for (const [k, v] of Object.entries(node)) {
      const normKey = normalizeForPiiScan(String(k)).trim().toLowerCase();
      if (FORBIDDEN_KEY_TOKENS.some((tok) => normKey.includes(tok))) {
        throw new Problem(502, "share_pii_blocked");
      }
      assertZeroPii(v, `${path}.${k}`);
    }
  }
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function buildSafeCloneUrl(shortId, refToken) {
  if (!SHORT_ID_RE.test(shortId)) throw new Problem(502, "invalid_upstream_response");
  const ref = typeof refToken === "string" && REF_TOKEN_RE.test(refToken) ? `&ref=${refToken}` : "";
  const url = `${SITE}/t/${shortId}?action=clone${ref}`;
  const parsed = new URL(url);
  if (parsed.origin !== SITE || parsed.pathname !== `/t/${shortId}`) {
    throw new Problem(502, "invalid_upstream_response");
  }
  return url;
}

function resolveSmartBanner(cloneUrl) {
  const raw = String(process.env.PUBLIC_APP_STORE_ID || process.env.APPLE_APP_STORE_ID || "").trim();
  if (!APP_STORE_ID_RE.test(raw) || /^0+$/.test(raw)) return null;
  return `app-id=${raw}, app-argument=${cloneUrl}`;
}

function renderHtml(snapshot) {
  const shortId = String(snapshot.short_id || "").trim().toLowerCase();
  if (!SHORT_ID_RE.test(shortId)) throw new Problem(502, "invalid_upstream_response");
  const trip = snapshot.trip;
  if (!trip || typeof trip !== "object" || !Array.isArray(trip.days)) {
    throw new Problem(502, "invalid_upstream_response");
  }
  assertZeroPii(trip, "trip");

  const cloneUrl = buildSafeCloneUrl(shortId, snapshot.sharer_ref_token);
  const canonical = `${SITE}/t/${shortId}`;
  const smartBanner = resolveSmartBanner(cloneUrl);
  const robots = snapshot.noindex === false ? "index, follow" : "noindex, nofollow";
  const votes = snapshot.votes && typeof snapshot.votes === "object" ? snapshot.votes : {};

  const dayHtml = trip.days
    .map((day) => {
      const dIdx = Number(day.day_index) || 1;
      const heading = [`Day ${dIdx}`, day.city_label, day.theme].filter(Boolean).join(" · ");
      const stopsHtml = (Array.isArray(day.stops) ? day.stops : [])
        .map((stop, idx) => {
          const sIdx = Number(stop.stop_index) || idx + 1;
          const slotKey = `d${dIdx}_s${sIdx}`;
          const counts = votes[slotKey] || { upvote: 0, swap: 0 };
          const zh = stop.name_zh ? `<span class="ts-zh" lang="zh-CN">${escapeHtml(stop.name_zh)}</span>` : "";
          const timeChip = stop.time_slot ? `<span class="ts-chip">${escapeHtml(stop.time_slot)}</span>` : "";
          const officialChip = stop.official_only
            ? '<span class="ts-chip ts-chip--official">Official channel only · Zero commission</span>'
            : "";
          const taxiBtn = stop.name_zh || stop.public_address_zh
            ? `<button type="button" class="ts-btn ts-btn--ghost" data-taxi-name="${escapeHtml(stop.name_zh || stop.name_en)}" data-taxi-addr="${escapeHtml(stop.public_address_zh || "")}">Show Chinese Driver Card</button>`
            : "";
          return `<li class="ts-stop" data-day="${dIdx}" data-stop="${sIdx}">
            <div class="ts-stop-head">
              <div>
                <h3>${escapeHtml(stop.name_en)}</h3>
                ${zh}
              </div>
              <div class="ts-chips">${timeChip}${officialChip}</div>
            </div>
            ${stop.area_label ? `<p class="ts-area">${escapeHtml(stop.area_label)}</p>` : ""}
            ${stop.official_booking_rule ? `<p class="ts-meta">${escapeHtml(stop.official_booking_rule)}</p>` : ""}
            ${stop.notes_public ? `<p class="ts-note">${escapeHtml(stop.notes_public)}</p>` : ""}
            <div class="ts-stop-actions">
              <button type="button" class="ts-btn" data-vote-btn data-day="${dIdx}" data-stop="${sIdx}" data-reaction="upvote">Vote Keep (<span data-vote-count="${slotKey}:upvote">${Number(counts.upvote) || 0}</span>)</button>
              <button type="button" class="ts-btn ts-btn--ghost" data-vote-btn data-day="${dIdx}" data-stop="${sIdx}" data-reaction="swap">Suggest Swap (<span data-vote-count="${slotKey}:swap">${Number(counts.swap) || 0}</span>)</button>
              ${taxiBtn}
            </div>
          </li>`;
        })
        .join("\n");
      return `<section class="ts-day"><h2>${escapeHtml(heading)}</h2><ol class="ts-stops">${stopsHtml}</ol></section>`;
    })
    .join("\n");

  return `<!doctype html>
<html lang="${escapeHtml(trip.locale || "en")}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>${escapeHtml(trip.title)} — Shared China Itinerary | Go2China</title>
  <meta name="robots" content="${robots}" />
  <meta name="description" content="Login-free interactive China trip snapshot shared from Go2China with strict zero-PII redaction." />
  ${smartBanner ? `<meta name="apple-itunes-app" content="${escapeHtml(smartBanner)}" />` : ""}
  <link rel="canonical" href="${escapeHtml(canonical)}" />
  <link rel="icon" type="image/png" href="/assets/g2c-logo.png" />
  <link rel="stylesheet" href="/chat/trip-share.css" />
</head>
<body data-share-id="${escapeHtml(shortId)}">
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
      <h1>${escapeHtml(trip.title)}</h1>
      <p class="ts-sub">No login required to browse or vote on stops. Hotel room numbers, flight PNRs, passport numbers, phone numbers, emails, and dietary or allergy notes are permanently excluded from shared links.</p>
      <div class="ts-hero-cta">
        <a class="ts-btn ts-btn--primary" href="${escapeHtml(cloneUrl)}">Clone into Go2China iOS App →</a>
        <a class="ts-btn" href="/start">China Ready Starter Pack ($34.99)</a>
      </div>
    </section>
    ${dayHtml}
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

function renderNotFoundHtml() {
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Shared Trip Unavailable — Go2China</title>
  <meta name="robots" content="noindex, nofollow" />
  <link rel="stylesheet" href="/chat/trip-share.css" />
</head>
<body>
  <main class="ts-main">
    <section class="ts-hero">
      <span class="ts-badge">Link Expired or Revoked</span>
      <h1>This shared itinerary is no longer available</h1>
      <p class="ts-sub">The trip owner may have revoked access or the 90-day share window ended. Build a fresh China itinerary in the 8-language workbench below.</p>
      <div class="ts-hero-cta">
        <a class="ts-btn ts-btn--primary" href="/plan">Open /plan Workbench →</a>
        <a class="ts-btn" href="/">Back to Go2China</a>
      </div>
    </section>
  </main>
</body>
</html>`;
}

async function readJsonBody(req, limit = 65536) {
  if (
    (req.headers["content-type"] || "").split(";")[0].trim().toLowerCase() !== "application/json" ||
    String(req.headers["content-encoding"] || "identity").toLowerCase() !== "identity"
  ) {
    throw new Problem(415, "unsupported_media_type");
  }
  if (Number(req.headers["content-length"]) > limit) {
    throw new Problem(413, "body_too_large");
  }
  let raw;
  if (req.body !== undefined) {
    if (Buffer.isBuffer(req.body)) raw = req.body;
    else if (typeof req.body === "string") raw = Buffer.from(req.body, "utf8");
    else raw = Buffer.from(JSON.stringify(req.body), "utf8");
  } else {
    const chunks = [];
    let size = 0;
    for await (const chunk of req) {
      const part = Buffer.from(chunk);
      size += part.length;
      if (size > limit) throw new Problem(413, "body_too_large");
      chunks.push(part);
    }
    raw = Buffer.concat(chunks);
  }
  if (raw.length > limit) throw new Problem(413, "body_too_large");
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
  } catch {
    throw new Problem(400, "invalid_input");
  }
}

function assertSameOriginForMutation(req) {
  const preview =
    process.env.VERCEL_ENV === "preview" && process.env.VERCEL_URL
      ? String(process.env.VERCEL_URL).toLowerCase()
      : null;
  const host = String(req.headers.host || "").toLowerCase();
  if (host !== "go2china.space" && (!preview || host !== preview)) {
    throw new Problem(403, "origin_denied");
  }
  const expectedOrigin = "https://" + host;
  const secFetchSite = req.headers["sec-fetch-site"];
  const secFetchMode = req.headers["sec-fetch-mode"];
  const secFetchDest = req.headers["sec-fetch-dest"];
  if (
    (secFetchSite && String(secFetchSite).toLowerCase() !== "same-origin") ||
    (secFetchMode && !["cors", "same-origin"].includes(String(secFetchMode).toLowerCase())) ||
    (secFetchDest && String(secFetchDest).toLowerCase() !== "empty") ||
    req.headers.origin !== expectedOrigin
  ) {
    throw new Problem(403, "origin_denied");
  }
  if (req.headers.referer) {
    let refOrigin = null;
    try {
      refOrigin = new URL(String(req.headers.referer)).origin;
    } catch {
      throw new Problem(403, "origin_denied");
    }
    if (refOrigin !== expectedOrigin) throw new Problem(403, "origin_denied");
  }
}

function requireAuthSession(req) {
  const key = sessionKey();
  if (!key) throw new Problem(503, "session_unavailable");
  const session = unseal(req, SESSION, key);
  if (!session) throw new Problem(401, "session_required");
  const sid = req.headers["x-chat-session"];
  if (typeof sid !== "string" || !sid) throw new Problem(403, "csrf_required");
  if (!safeEqual(sid, session.id)) throw new Problem(409, "stale_session");
  return session;
}

function getUpstreamBase() {
  if (testUpstreamOverride !== null) return testUpstreamOverride;
  try {
    return resolveHkUpstreamBase();
  } catch {
    throw new Problem(503, "upstream_not_configured");
  }
}

async function upstreamJson(path, { method = "GET", token = null, payload = null, extraHeaders = null, limit = MAX_UPSTREAM_SHARE_BYTES } = {}) {
  const base = getUpstreamBase();
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  if (extraHeaders && typeof extraHeaders === "object") {
    for (const [k, v] of Object.entries(extraHeaders)) {
      if (typeof v === "string" && v) headers[k] = v;
    }
  }
  let bodyBytes;
  if (payload !== null) {
    headers["Content-Type"] = "application/json";
    bodyBytes = Buffer.from(JSON.stringify(payload), "utf8");
  }
  const resp = await fetch(base + path, {
    method,
    headers,
    body: bodyBytes,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  const ct = (resp.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
  if (ct !== "application/json") {
    await resp.body?.cancel();
    return { status: resp.status, data: { error: "upstream_unavailable" } };
  }
  if (Number(resp.headers.get("content-length")) > limit) {
    await resp.body?.cancel();
    throw new Problem(502, "invalid_upstream_response");
  }
  let rawBytes;
  if (resp.body && typeof resp.body[Symbol.asyncIterator] === "function") {
    const parts = [];
    let total = 0;
    for await (const chunk of resp.body) {
      const buf = Buffer.from(chunk);
      total += buf.byteLength;
      if (total > limit) {
        await resp.body.cancel?.().catch(() => {});
        throw new Problem(502, "invalid_upstream_response");
      }
      parts.push(buf);
    }
    rawBytes = Buffer.concat(parts);
  } else {
    const txt = await resp.text();
    rawBytes = Buffer.from(txt, "utf8");
    if (rawBytes.byteLength > limit) throw new Problem(502, "invalid_upstream_response");
  }
  let data;
  try {
    data = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(rawBytes));
  } catch {
    throw new Problem(502, "invalid_upstream_response");
  }
  return { status: resp.status, data };
}

function sendJson(res, status, obj) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.end(JSON.stringify(obj));
}

function sendHtml(res, status, html) {
  res.statusCode = status;
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.setHeader(
    "Content-Security-Policy",
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
  );
  res.end(html);
}

module.exports = async function handler(req, res) {
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Vercel-CDN-Cache-Control", "no-store");
  res.setHeader("X-Robots-Tag", "noindex, nofollow");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");

  try {
    const url = new URL(req.url, SITE);
    const id = (url.searchParams.get("id") || "").trim().toLowerCase();
    const op = (url.searchParams.get("op") || "").trim().toLowerCase();
    const wantsJson =
      url.searchParams.get("format") === "json" ||
      String(req.headers.accept || "").toLowerCase().includes("application/json");

    if (req.method === "GET") {
      if (!SHORT_ID_RE.test(id)) {
        return wantsJson ? sendJson(res, 404, { error: "trip_share_not_found" }) : sendHtml(res, 404, renderNotFoundHtml());
      }
      const upstream = await upstreamJson(`/v1/trip-shares/${encodeURIComponent(id)}`);
      if (upstream.status !== 200) {
        return wantsJson ? sendJson(res, 404, { error: "trip_share_not_found" }) : sendHtml(res, 404, renderNotFoundHtml());
      }
      assertZeroPii(upstream.data?.trip, "trip");
      if (upstream.data?.noindex === false) {
        res.setHeader("X-Robots-Tag", "index, follow");
      }
      if (wantsJson) {
        return sendJson(res, 200, upstream.data);
      }
      return sendHtml(res, 200, renderHtml(upstream.data));
    }

    if (req.method === "POST") {
      assertSameOriginForMutation(req);
      if (op === "vote") {
        if (!SHORT_ID_RE.test(id)) throw new Problem(400, "invalid_short_id");
        const payload = await readJsonBody(req, 1024);
        if (
          !payload ||
          typeof payload !== "object" ||
          !Number.isSafeInteger(payload.day_index) ||
          payload.day_index < 1 ||
          payload.day_index > 30 ||
          !Number.isSafeInteger(payload.stop_index) ||
          payload.stop_index < 1 ||
          payload.stop_index > 20 ||
          !["upvote", "swap"].includes(payload.reaction)
        ) {
          throw new Problem(400, "invalid_vote");
        }
        const voterToken = computeAnonymousVoterToken(req);
        const upstream = await upstreamJson(`/v1/trip-shares/${encodeURIComponent(id)}/votes`, {
          method: "POST",
          extraHeaders: { "X-G2C-Voter-Token": voterToken },
          payload: {
            day_index: payload.day_index,
            stop_index: payload.stop_index,
            reaction: payload.reaction,
          },
        });
        return sendJson(res, upstream.status, upstream.data);
      }
      if (op === "create") {
        const session = requireAuthSession(req);
        const payload = await readJsonBody(req, 65536);
        if (!payload || typeof payload !== "object" || !payload.trip || typeof payload.trip !== "object") {
          throw new Problem(400, "invalid_trip_payload");
        }
        const upstream = await upstreamJson("/v1/trip-shares", {
          method: "POST",
          token: session.token,
          payload: {
            trip: payload.trip,
            ttl_days: Number.isSafeInteger(payload.ttl_days) ? payload.ttl_days : 90,
            noindex: payload.noindex !== false,
            strict_reject_forbidden_keys: Boolean(payload.strict_reject_forbidden_keys),
          },
        });
        if (upstream.status === 401) {
          res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
        }
        if (upstream.status !== 200 && upstream.status !== 201) {
          return sendJson(res, upstream.status, upstream.data);
        }
        // R2 P1-3: Never blindly forward untrusted upstream share_url; validate short_id and rebuild via BFF allowlist.
        const d = upstream.data;
        const createdId = typeof d?.short_id === "string" ? d.short_id.trim().toLowerCase() : "";
        if (!SHORT_ID_RE.test(createdId)) {
          throw new Problem(502, "invalid_upstream_response");
        }
        const refToken = typeof d.sharer_ref_token === "string" && REF_TOKEN_RE.test(d.sharer_ref_token)
          ? d.sharer_ref_token
          : undefined;
        return sendJson(res, upstream.status, {
          short_id: createdId,
          share_url: `${SITE}/t/${createdId}`,
          universal_link_clone_url: buildSafeCloneUrl(createdId, refToken),
          noindex: d.noindex !== false,
          created_at: typeof d.created_at === "string" ? d.created_at : null,
          expires_at: typeof d.expires_at === "string" ? d.expires_at : null,
        });
      }
      throw new Problem(404, "operation_unavailable");
    }

    if (req.method === "DELETE") {
      assertSameOriginForMutation(req);
      if (!SHORT_ID_RE.test(id)) throw new Problem(400, "invalid_short_id");
      const session = requireAuthSession(req);
      const upstream = await upstreamJson(`/v1/trip-shares/${encodeURIComponent(id)}`, {
        method: "DELETE",
        token: session.token,
      });
      if (upstream.status === 401) {
        res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
      }
      return sendJson(res, upstream.status, upstream.data);
    }

    throw new Problem(405, "method_not_allowed");
  } catch (err) {
    const http = err instanceof Problem ? err.http : 502;
    const code = err instanceof Problem ? err.message : "upstream_unavailable";
    return sendJson(res, http, { error: code });
  }
};

module.exports._internal = { detectPii, assertZeroPii, renderHtml, luhnValid, computeAnonymousVoterToken };
module.exports._setUpstreamBaseForTests = function setUpstreamBaseForTests(url) {
  if (url === null || url === undefined) {
    testUpstreamOverride = null;
    return;
  }
  if (typeof url !== "string" || !/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(url)) {
    throw new Error("test upstream override must be http://127.0.0.1:<port>");
  }
  testUpstreamOverride = url;
};
