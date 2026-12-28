"use strict";

const MAX_BODY_BYTES = 16 * 1024;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const MIN_FILL_MS = 2500;
const text = (v, max) => (typeof v === "string" ? v.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "").trim().slice(0, max) : "");

// A shortened or edited address could reach a different recipient.
function emailAddress(value) {
  const email = typeof value === "string" ? value.trim() : "";
  if (email.length > 254 || /[\u0000-\u001F\u007F]/.test(email) || !EMAIL.test(email)) return "";
  return email;
}

function looksLikeBot(body) {
  if (typeof body.website === "string" && body.website.trim() !== "") return true;
  return typeof body.elapsedMs === "number" && body.elapsedMs < MIN_FILL_MS;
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
  const preview =
    process.env.VERCEL_ENV === "preview" && process.env.VERCEL_URL
      ? String(process.env.VERCEL_URL).toLowerCase()
      : null;
  const rawHost = typeof headers.host === "string" ? headers.host.toLowerCase() : "";
  const allowedHost = rawHost ? rawHost === "go2china.space" || (preview && rawHost === preview) : true;
  if (!allowedHost) return false;
  const expectedOrigin = "https://" + (rawHost || "go2china.space");
  if (headers.origin !== undefined && headers.origin !== expectedOrigin) return false;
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

  // Spam traps: answer as if accepted so bots learn nothing, but forward nothing.
  if (body && typeof body === "object" && looksLikeBot(body)) return send(res, 200, { ok: true });

  return { body };
}

module.exports = { emailAddress, readForm, send, text };
