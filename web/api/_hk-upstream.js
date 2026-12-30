// Shared HK API upstream origin resolver for same-origin Web BFF functions
// (web/api/chat.js, web/api/checkout.js, web/api/trip-share.js).
// Replaces hardcoded api-beta lock-in with an explicit env override guarded by a strict HTTPS origin allowlist.
"use strict";

const DEFAULT_HK_UPSTREAM = "https://api-beta.go2china.space";
const ALLOWED_HK_UPSTREAM_ORIGINS = new Set([
  "https://api.go2china.space",
  "https://api-beta.go2china.space",
]);
const ENV_HK_UPSTREAM = "G2C_WEB_API_BASE";

class InvalidUpstreamConfigError extends Error {
  constructor(message = "upstream_not_configured") {
    super(message);
    this.name = "InvalidUpstreamConfigError";
  }
}

/**
 * Resolve the HK backend origin from `G2C_WEB_API_BASE`.
 * - Unset or blank -> backward-compatible default (`https://api-beta.go2china.space`).
 * - Set -> must be an exact allowlisted HTTPS origin (`https://api.go2china.space` or
 *   `https://api-beta.go2china.space`) with no userinfo, non-default port, path, query, or hash.
 *   Any other value fails closed with InvalidUpstreamConfigError (preventing SSRF).
 */
function resolveHkUpstreamBase(env = process.env) {
  const raw = env?.[ENV_HK_UPSTREAM];
  if (raw === undefined || raw === null) return DEFAULT_HK_UPSTREAM;
  if (typeof raw !== "string") throw new InvalidUpstreamConfigError();
  const trimmed = raw.trim();
  if (!trimmed) return DEFAULT_HK_UPSTREAM;
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new InvalidUpstreamConfigError();
  }
  if (
    parsed.protocol !== "https:" ||
    parsed.username ||
    parsed.password ||
    parsed.port !== "" ||
    parsed.search ||
    parsed.hash ||
    (parsed.pathname !== "/" && parsed.pathname !== "")
  ) {
    throw new InvalidUpstreamConfigError();
  }
  const canonicalOrigin = parsed.origin.toLowerCase();
  if (!ALLOWED_HK_UPSTREAM_ORIGINS.has(canonicalOrigin)) {
    throw new InvalidUpstreamConfigError();
  }
  return canonicalOrigin;
}

module.exports = {
  ALLOWED_HK_UPSTREAM_ORIGINS,
  DEFAULT_HK_UPSTREAM,
  ENV_HK_UPSTREAM,
  InvalidUpstreamConfigError,
  resolveHkUpstreamBase,
};
