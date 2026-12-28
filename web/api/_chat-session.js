"use strict";

const { createCipheriv, createDecipheriv, createHmac, randomBytes, timingSafeEqual } = require("node:crypto");
const SESSION = "__Host-g2c-chat";
const OAUTH = "__Host-g2c-login";
const CLEANUP = "__Host-g2c-cleanup";
const WEEK = 7 * 24 * 3600;
const JWT = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;

function sessionKey() {
  const raw = process.env.G2C_WEB_SESSION_KEY || "";
  if (!/^[\w-]{43}$/.test(raw)) return null;
  const key = Buffer.from(raw, "base64url");
  return key.length === 32 && key.toString("base64url") === raw ? key : null;
}

function newId() {
  return randomBytes(24).toString("base64url");
}

function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const left = Buffer.from(a, "utf8");
  const right = Buffer.from(b, "utf8");
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

// Non-PII, per-deployment opaque account tag so the browser can distinguish same-account
// re-authentication (draft recovery) from cross-account switches (strict draft destruction)
// without ever exposing the raw subject or altering the session JSON envelope.
function accountTag(subject, key) {
  if (typeof subject !== "string" || !subject || !Buffer.isBuffer(key)) return null;
  return createHmac("sha256", key).update("g2c-account-tag:" + subject).digest("base64url").slice(0, 24);
}

function cookie(name, value, seconds) {
  return `${name}=${value}; Path=/; Max-Age=${seconds}; HttpOnly; Secure; SameSite=Strict`;
}

function clearCookie(name) {
  return cookie(name, "", 0);
}

function seal(name, value, key) {
  const iv = randomBytes(12);
  const crypt = createCipheriv("aes-256-gcm", key, iv);
  crypt.setAAD(Buffer.from(name));
  const bytes = Buffer.concat([crypt.update(JSON.stringify(value), "utf8"), crypt.final()]);
  const enc = Buffer.concat([iv, crypt.getAuthTag(), bytes]).toString("base64url");
  if (enc.length > 3900) throw new Error("cookie-too-large");
  return cookie(name, enc, Math.max(0, Math.floor((value.until - Date.now()) / 1000)));
}

function unseal(req, name, key) {
  const entries = (req.headers.cookie || "")
    .split(";")
    .map((x) => x.trim())
    .filter((x) => x.startsWith(name + "="));
  if (entries.length !== 1) return null;
  const raw = entries[0].slice(name.length + 1);
  if (raw.length > 3900 || !/^[A-Za-z0-9_-]+$/.test(raw)) return null;
  try {
    const b = Buffer.from(raw, "base64url");
    const crypt = createDecipheriv("aes-256-gcm", key, b.subarray(0, 12));
    crypt.setAAD(Buffer.from(name));
    crypt.setAuthTag(b.subarray(12, 28));
    const val = JSON.parse(Buffer.concat([crypt.update(b.subarray(28)), crypt.final()]));
    return val.until > Date.now() ? val : null;
  } catch {
    return null;
  }
}

// Only values from the fixed formal-signin HTTPS exchange can mint this web cookie.
// App invite sessions share the JWT issuer, but are not a Web authentication method.
function fromGrant(grant, prior) {
  if (
    !grant ||
    grant.version !== "ACCOUNT-session.1" ||
    !JWT.test(grant.access_token) ||
    typeof grant.subject !== "string" ||
    !/^m4-synthetic-demo-[a-z0-9]{12}$/.test(grant.subject)
  )
    return null;
  const until = Date.parse(grant.expires_at);
  if (!(until > Date.now() && until <= Date.now() + WEEK * 1000)) return null;
  try {
    const claims = JSON.parse(Buffer.from(grant.access_token.split(".")[1], "base64url"));
    if (
      claims.sub !== grant.subject ||
      !Number.isSafeInteger(claims.exp) ||
      Math.abs(until - claims.exp * 1000) >= 1000 ||
      (prior && prior.subject !== claims.sub)
    )
      return null;
  } catch {
    return null;
  }
  return { id: prior ? prior.id : newId(), token: grant.access_token, subject: grant.subject, until };
}

function status(session) {
  return {
    authenticated: Boolean(session),
    session_id: session?.id ?? null,
    expires_at: session ? new Date(session.until).toISOString() : null,
  };
}

module.exports = {
  SESSION,
  OAUTH,
  CLEANUP,
  JWT,
  cookie,
  clearCookie,
  sessionKey,
  newId,
  safeEqual,
  accountTag,
  seal,
  unseal,
  fromGrant,
  status,
};
