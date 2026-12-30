// Same-origin Vercel Function (hkg1) for isolated-CSP Web Checkout (Airwallex HK + Stripe HK/US)
// and post-payment Web-to-App QR single-use handoff tokens. Fail-closed by default.
// Aligned 1:1 with backend/cj_api/commerce/web_checkout.py and web/api/chat.js security baseline.
"use strict";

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

const ALLOWED_SKUS = new Set([
  "china_ready_starter_pack",
  "pass_sprint_7d",
  "pass_explorer_14d",
  "pass_explorer_30d",
  "pass_duo_14d",
  "pass_guardian_14d",
  "pass_business_annual",
]);
const ALLOWED_RAILS = new Set(["airwallex_hk", "stripe_hk", "stripe_us"]);
const ALLOWED_STATUSES = new Set(["created", "payment_pending", "confirmed", "failed", "refunded"]);
const CLIENT_REQ_ID_RE = /^[A-Za-z0-9_.-]{8,128}$/;
const SESSION_ID_RE = /^[a-z0-9_-]{8,64}$/;
const HANDOFF_URL_RE = /^https:\/\/go2china\.space\/r\/sync\?ht=ht_[A-Za-z0-9_.-]{20,240}$/;
const MAX_UPSTREAM_JSON_BYTES = 65536;

class Problem extends Error {
  constructor(http, code) {
    super(code);
    this.http = http;
  }
}

function respond(res, status, data) {
  res.statusCode = status;
  res.end(JSON.stringify(data));
}

// Mirrors web/api/chat.js exact Origin, Fetch Metadata (including sec-fetch-dest === 'empty'), and Referer checks.
function assertSameOrigin(req) {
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
    (req.method === "POST" && req.headers.origin !== expectedOrigin) ||
    (req.headers.origin !== undefined && req.headers.origin !== expectedOrigin)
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

function requireSession(req) {
  const key = sessionKey();
  if (!key) throw new Problem(503, "checkout_unavailable");
  const session = unseal(req, SESSION, key);
  if (!session) throw new Problem(401, "session_required");
  const sid = req.headers["x-chat-session"];
  if (typeof sid !== "string" || !sid) throw new Problem(403, "csrf_required");
  if (!safeEqual(sid, session.id)) throw new Problem(409, "stale_session");
  return session;
}

async function readJsonBody(req, limit = 4096) {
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

function getUpstreamBase() {
  if (testUpstreamOverride !== null) return testUpstreamOverride;
  try {
    return resolveHkUpstreamBase();
  } catch {
    throw new Problem(503, "upstream_not_configured");
  }
}

async function upstreamJson(path, { method = "GET", token = null, payload = null, limit = MAX_UPSTREAM_JSON_BYTES } = {}) {
  const base = getUpstreamBase();
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  let body;
  if (payload !== null) {
    headers["Content-Type"] = "application/json";
    body = Buffer.from(JSON.stringify(payload), "utf8");
  }
  const resp = await fetch(base + path, {
    method,
    headers,
    body,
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
  let parsed;
  try {
    parsed = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(rawBytes));
  } catch {
    throw new Problem(502, "invalid_upstream_response");
  }
  return { status: resp.status, data: parsed };
}

function failClosedStatus(reason = "web_checkout_not_configured") {
  return {
    checkout_enabled: false,
    configured_rails: [],
    primary_rail: null,
    starter_pack_esim_ready: false,
    currency: "USD",
    reason,
  };
}

function projectSessionResponse(raw) {
  if (!raw || typeof raw !== "object") throw new Problem(502, "invalid_upstream_response");
  if (
    typeof raw.session_id !== "string" ||
    !SESSION_ID_RE.test(raw.session_id) ||
    typeof raw.sku_id !== "string" ||
    !ALLOWED_SKUS.has(raw.sku_id) ||
    typeof raw.payment_rail !== "string" ||
    !ALLOWED_RAILS.has(raw.payment_rail) ||
    typeof raw.status !== "string" ||
    !ALLOWED_STATUSES.has(raw.status) ||
    !Number.isSafeInteger(raw.net_amount_minor) ||
    raw.net_amount_minor <= 0
  ) {
    throw new Problem(502, "invalid_upstream_response");
  }
  return {
    session_id: raw.session_id,
    sku_id: raw.sku_id,
    payment_rail: raw.payment_rail,
    legal_entity: raw.legal_entity,
    currency: raw.currency,
    gross_amount_minor: Number.isSafeInteger(raw.gross_amount_minor) ? raw.gross_amount_minor : raw.net_amount_minor,
    discount_minor: Number.isSafeInteger(raw.discount_minor) ? raw.discount_minor : 0,
    net_amount_minor: raw.net_amount_minor,
    net_display_usd: typeof raw.net_display_usd === "string" ? raw.net_display_usd : `$${(raw.net_amount_minor / 100).toFixed(2)}`,
    native_usd_settlement: Boolean(raw.native_usd_settlement),
    status: raw.status,
    payment_intent_id: raw.payment_intent_id,
    client_secret: raw.client_secret || null,
    line_items: Array.isArray(raw.line_items) ? raw.line_items : [],
    split_applied: Boolean(raw.split_applied),
    entitlement_id: raw.entitlement_id || null,
    esim_order_id: raw.esim_order_id || null,
    esim_fulfillment_status: raw.esim_fulfillment_status || null,
    unlocked_coupon_ids: Array.isArray(raw.unlocked_coupon_ids) ? raw.unlocked_coupon_ids : [],
  };
}

module.exports = async function handler(req, res) {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Vercel-CDN-Cache-Control", "no-store");
  res.setHeader("Vary", "Cookie, Origin");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");

  try {
    assertSameOrigin(req);
    const url = new URL(req.url, SITE);
    const op = (url.searchParams.get("op") || "").trim().toLowerCase();

    if (op === "status") {
      if (req.method !== "GET") throw new Problem(405, "method_not_allowed");
      if (process.env.G2C_WEB_CHECKOUT_ENABLED !== "1") {
        return respond(res, 200, failClosedStatus("web_checkout_disabled"));
      }
      const upstream = await upstreamJson("/v1/commerce/web-checkout/status");
      if (upstream.status !== 200 || !upstream.data || typeof upstream.data !== "object") {
        return respond(res, 200, failClosedStatus("web_checkout_not_configured"));
      }
      const rails = Array.isArray(upstream.data.configured_rails)
        ? upstream.data.configured_rails.filter((r) => ALLOWED_RAILS.has(r))
        : [];
      const enabled = upstream.data.checkout_enabled === true && rails.length > 0;
      return respond(res, 200, {
        checkout_enabled: enabled,
        configured_rails: enabled ? rails : [],
        primary_rail: enabled && ALLOWED_RAILS.has(upstream.data.primary_rail) ? upstream.data.primary_rail : rails[0] || null,
        starter_pack_esim_ready: enabled && upstream.data.starter_pack_esim_ready === true,
        currency: "USD",
        reason: enabled ? null : String(upstream.data.reason || "web_checkout_not_configured"),
      });
    }

    // All payment/handoff operations fail closed if feature flag is off.
    if (process.env.G2C_WEB_CHECKOUT_ENABLED !== "1") {
      throw new Problem(503, "web_checkout_disabled");
    }

    const session = requireSession(req);

    if (op === "create-session") {
      if (req.method !== "POST") throw new Problem(405, "method_not_allowed");
      const body = await readJsonBody(req, 4096);
      if (
        !body ||
        typeof body !== "object" ||
        typeof body.client_request_id !== "string" ||
        !CLIENT_REQ_ID_RE.test(body.client_request_id) ||
        typeof body.sku_id !== "string" ||
        !ALLOWED_SKUS.has(body.sku_id)
      ) {
        throw new Problem(400, "invalid_input");
      }
      if (body.preferred_rail !== undefined && body.preferred_rail !== null && !ALLOWED_RAILS.has(body.preferred_rail)) {
        throw new Problem(400, "invalid_payment_rail");
      }
      if (body.sku_id === "china_ready_starter_pack" && body.esim_compatibility_acknowledged !== true) {
        throw new Problem(400, "esim_compatibility_acknowledgement_required");
      }
      const upstream = await upstreamJson("/v1/commerce/web-checkout/sessions", {
        method: "POST",
        token: session.token,
        payload: {
          client_request_id: body.client_request_id,
          sku_id: body.sku_id,
          preferred_rail: body.preferred_rail || null,
          esim_compatibility_acknowledged: body.esim_compatibility_acknowledged === true,
          return_url: `${SITE}/checkout`,
        },
      });
      if (upstream.status === 401) {
        res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
      }
      if (upstream.status !== 200 && upstream.status !== 201) {
        return respond(res, upstream.status, {
          error: typeof upstream.data?.detail === "string" ? upstream.data.detail : "web_checkout_unavailable",
        });
      }
      return respond(res, upstream.status, projectSessionResponse(upstream.data));
    }

    if (op === "session-status") {
      if (req.method !== "GET") throw new Problem(405, "method_not_allowed");
      const sid = (url.searchParams.get("session_id") || "").trim();
      if (!SESSION_ID_RE.test(sid)) throw new Problem(400, "invalid_session_id");
      const upstream = await upstreamJson(`/v1/commerce/web-checkout/sessions/${encodeURIComponent(sid)}`, {
        method: "GET",
        token: session.token,
      });
      if (upstream.status === 401) {
        res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
      }
      if (upstream.status !== 200) {
        return respond(res, upstream.status, { error: "web_checkout_session_not_found" });
      }
      return respond(res, 200, projectSessionResponse(upstream.data));
    }

    if (op === "handoff-qr") {
      if (req.method !== "POST") throw new Problem(405, "method_not_allowed");
      const body = await readJsonBody(req, 1024);
      if (!body || typeof body !== "object" || typeof body.session_id !== "string" || !SESSION_ID_RE.test(body.session_id)) {
        throw new Problem(400, "invalid_session_id");
      }
      const upstream = await upstreamJson("/v1/commerce/web-checkout/handoff-tokens", {
        method: "POST",
        token: session.token,
        payload: { session_id: body.session_id, ttl_seconds: 300 },
      });
      if (upstream.status === 401) {
        res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
      }
      if (upstream.status !== 200) {
        return respond(res, upstream.status, {
          error: typeof upstream.data?.detail === "string" ? upstream.data.detail : "handoff_unavailable",
        });
      }
      const d = upstream.data;
      if (
        !d ||
        typeof d.qr_universal_link !== "string" ||
        !HANDOFF_URL_RE.test(d.qr_universal_link) ||
        !Number.isFinite(Date.parse(d.expires_at))
      ) {
        throw new Problem(502, "invalid_upstream_response");
      }
      return respond(res, 200, {
        token_id: typeof d.token_id === "string" ? d.token_id : null,
        qr_universal_link: d.qr_universal_link,
        expires_at: d.expires_at,
        ttl_seconds: Number(d.ttl_seconds) || 300,
        single_use: true,
        contains_credentials: false,
      });
    }

    throw new Problem(404, "operation_unavailable");
  } catch (err) {
    const http = err instanceof Problem ? err.http : 502;
    const code = err instanceof Problem ? err.message : "upstream_unavailable";
    return respond(res, http, { error: code });
  }
};

// Strictly loopback-only override for in-process cross-layer FastAPI contract tests.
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
