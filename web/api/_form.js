"use strict";

const crypto = require("node:crypto");

const MAX_BODY_BYTES = 16 * 1024;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const MIN_FILL_MS = 2500;
const POLICY_VERSION = "2.0";
const POLICY_VERSION_RE = /^\d+\.\d+(?:\.\d+)?$/;
const text = (v, max) => (typeof v === "string" ? v.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "").trim().slice(0, max) : "");

// A shortened or edited address could reach a different recipient.
function emailAddress(value) {
  const email = typeof value === "string" ? value.trim() : "";
  if (email.length > 254 || /[\u0000-\u001F\u007F]/.test(email) || !EMAIL.test(email)) return "";
  return email;
}

// Zero-PII anonymous receipt reference ID derived strictly from cryptographic randomness.
function generateRefId(prefix = "EA") {
  const cleanPrefix = String(prefix).replace(/[^A-Z0-9]/gi, "").toUpperCase().slice(0, 6) || "REQ";
  return `G2C-${cleanPrefix}-${crypto.randomBytes(6).toString("hex").toUpperCase()}`;
}

function checkPolicyVersion(body) {
  if (!body || typeof body !== "object" || Array.isArray(body) || body.policyVersion === undefined) {
    return { ok: true, policyVersion: POLICY_VERSION };
  }
  const raw = typeof body.policyVersion === "string" ? body.policyVersion.trim() : "";
  if (!POLICY_VERSION_RE.test(raw) || raw !== POLICY_VERSION) {
    return { ok: false, expectedPolicyVersion: POLICY_VERSION };
  }
  return { ok: true, policyVersion: raw };
}

function isHoneypotTriggered(body) {
  return typeof body.website === "string" && body.website.trim() !== "";
}

function isTooFastSubmission(body) {
  return (
    typeof body.elapsedMs === "number" &&
    (!Number.isFinite(body.elapsedMs) || body.elapsedMs < MIN_FILL_MS)
  );
}

function send(res, status, payload) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  res.end(JSON.stringify(payload));
}

class BodyTooLarge extends Error {}

function checkBodySize(bytes) {
  if (bytes > MAX_BODY_BYTES) throw new BodyTooLarge();
}

async function readJson(req) {
  checkBodySize(Number(req.headers["content-length"]));
  const body = req.body;
  if (Buffer.isBuffer(body)) {
    checkBodySize(body.length);
    return JSON.parse(body.toString("utf8"));
  }
  if (typeof body === "string") {
    checkBodySize(Buffer.byteLength(body));
    return JSON.parse(body);
  }
  if (body !== undefined) {
    // Vercel can provide parsed JSON before the handler receives the request.
    checkBodySize(Buffer.byteLength(JSON.stringify(body)));
    return body;
  }
  const chunks = [];
  let size = 0;
  // An early exit must leave the request open long enough to send the 413.
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    size += bytes.length;
    checkBodySize(size);
    chunks.push(bytes);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
}

function isSameOriginFormRequest(req) {
  const headers = req.headers || {};
  const preview =
    process.env.VERCEL_ENV === "preview" && process.env.VERCEL_URL
      ? String(process.env.VERCEL_URL).toLowerCase()
      : null;
  const host = typeof headers.host === "string" ? headers.host.toLowerCase() : "";
  if (!host || (host !== "go2china.space" && (!preview || host !== preview))) return false;
  const expectedOrigin = "https://" + host;
  if (headers.origin !== expectedOrigin) return false;
  const secFetchSite = headers["sec-fetch-site"];
  if (typeof secFetchSite === "string" && secFetchSite.toLowerCase() !== "same-origin") return false;
  const secFetchMode = headers["sec-fetch-mode"];
  if (
    typeof secFetchMode === "string" &&
    !["cors", "same-origin"].includes(secFetchMode.toLowerCase())
  )
    return false;
  const secFetchDest = headers["sec-fetch-dest"];
  if (typeof secFetchDest === "string" && secFetchDest.toLowerCase() !== "empty") return false;
  if (typeof headers.referer === "string" && headers.referer) {
    try {
      if (new URL(headers.referer).origin !== expectedOrigin) return false;
    } catch {
      return false;
    }
  }
  return true;
}

async function readForm(req, res) {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return send(res, 405, { ok: false, error: "method_not_allowed" });
  }
  if (!isSameOriginFormRequest(req)) {
    return send(res, 403, { ok: false, error: "origin_denied" });
  }
  const mediaType = String(req.headers["content-type"] || "").split(";", 1)[0].trim().toLowerCase();
  if (mediaType !== "application/json") {
    return send(res, 415, { ok: false, error: "json_required" });
  }
  let body;
  try { body = await readJson(req); } catch (error) {
    if (error instanceof BodyTooLarge) return send(res, 413, { ok: false, error: "body_too_large" });
    return send(res, 400, { ok: false, error: "bad_json" });
  }

  // Honeypot trap: answer silently as if accepted so bots learn nothing, and forward nothing.
  if (body && typeof body === "object" && isHoneypotTriggered(body)) {
    return send(res, 200, { ok: true });
  }

  // Fast autofill guard: NEVER silently drop a real visitor's form with HTTP 200.
  // Return an explicit retryable confirmation response so autofill users can confirm & resubmit.
  if (body && typeof body === "object" && isTooFastSubmission(body)) {
    const remaining = Number.isFinite(body.elapsedMs)
      ? Math.max(500, Math.min(MIN_FILL_MS, Math.ceil(MIN_FILL_MS - Math.max(0, body.elapsedMs))))
      : MIN_FILL_MS;
    return send(res, 429, {
      ok: false,
      error: "too_fast_retry",
      retryAfterMs: remaining
    });
  }

  return { body };
}

module.exports = {
  POLICY_VERSION,
  checkPolicyVersion,
  emailAddress,
  generateRefId,
  readForm,
  send,
  text
};
