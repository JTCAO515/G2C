// Same-origin browser transport for the signed G2C account and Ask Lio APIs.
"use strict";

const { createHash, createHmac } = require("node:crypto");
const {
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
} = require("./_chat-session");
const {
  ALLOWED_HK_UPSTREAM_ORIGINS,
  resolveHkUpstreamBase,
} = require("./_hk-upstream");
const SITE = "https://go2china.space";
const DIRECT_SSE_ORIGINS = ALLOWED_HK_UPSTREAM_ORIGINS;
const SSE_STREAM_TOKEN_RE = /^g2csse1\.[A-Za-z0-9_-]{16,1024}\.[A-Za-z0-9_-]{32,128}$/;
const GET = new Set([
  "options",
  "status",
  "conversations",
  "timeline",
  "lookup",
  "journey",
  "action",
  "trip",
  "preview",
  "v2-events",
  "v2-snapshot",
  "cleanup-preparation",
  "cleanup-progress",
]);
const POST = new Set([
  "nonce",
  "provider",
  "link",
  "login",
  "setup",
  "email-code",
  "challenge",
  "renew",
  "logout",
  "send",
  "confirmation",
  "accept",
  "decline",
  "undo",
  "v2-turns",
  "stream-token",
  "cleanup-prepare",
  "cleanup-confirm",
]);
const ACCOUNT = new Set(["nonce", "provider", "link", "login", "setup", "email-code", "challenge"]);
const TRIP_WRITES = {
  confirmation: ["/v1/journey/proposals/confirmation", ["journey_id", "proposal_ref", "op_ids"]],
  accept: [
    "/v1/journey/proposals/accept",
    ["client_action_id", "journey_id", "proposal_ref", "op_ids", "confirmation"],
  ],
  decline: ["/v1/journey/proposals/decline", ["client_action_id", "journey_id", "proposal_ref"]],
  undo: [
    "/v1/journey/undo",
    ["client_action_id", "journey_id", "trip_id", "expected_version", "content_sha256"],
  ],
};

class Problem extends Error {
  constructor(http, code) {
    super(code);
    this.http = http;
  }
}
const invalid = () => {
  throw new Problem(400, "invalid_input");
};

function exact(value, keys) {
  if (
    value === null ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.keys(value).length !== keys.length ||
    !keys.every((k) => Object.hasOwn(value, k))
  )
    invalid();
}

function respond(res, http, json) {
  res.statusCode = http;
  res.end(JSON.stringify(json));
}

async function body(req, media, limit) {
  if (
    (req.headers["content-type"] || "").split(";")[0].trim().toLowerCase() !== media ||
    (req.headers["content-encoding"] || "identity") !== "identity"
  )
    throw new Problem(415, "unsupported_media_type");
  if (Number(req.headers["content-length"]) > limit) throw new Problem(413, "body_too_large");
  let bytes;
  if (req.body !== undefined) {
    if (Buffer.isBuffer(req.body)) bytes = req.body;
    else if (typeof req.body === "string") bytes = Buffer.from(req.body);
    else if (media === "application/json") bytes = Buffer.from(JSON.stringify(req.body));
    else invalid(); // An already parsed object cannot prove the original message bytes.
  } else {
    const chunks = [];
    let size = 0;
    for await (const chunk of req) {
      const part = Buffer.from(chunk);
      size += part.length;
      if (size > limit) throw new Problem(413, "body_too_large");
      chunks.push(part);
    }
    bytes = Buffer.concat(chunks);
  }
  if (bytes.length > limit) throw new Problem(413, "body_too_large");
  let value;
  try {
    value = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    invalid();
  }
  return { bytes, value };
}

function query(url, mandatory = [], optional = []) {
  const q = url.searchParams,
    permitted = new Set(["op", ...mandatory, ...optional]);
  for (const key of q.keys()) if (!permitted.has(key) || q.getAll(key).length !== 1) invalid();
  const out = new URLSearchParams();
  for (const k of mandatory) if (!q.get(k)) invalid();
  for (const k of [...mandatory, ...optional]) if (q.has(k)) out.set(k, q.get(k));
  return out;
}

function providerId(service) {
  if (service === "google") {
    const id = process.env.G2C_WEB_GOOGLE_CLIENT_ID || "";
    return /^[\w.-]+\.apps\.googleusercontent\.com$/.test(id) ? id : null;
  }
  if (service === "apple") {
    const id = process.env.G2C_WEB_APPLE_CLIENT_ID || "";
    return /^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$/.test(id) ? id : null;
  }
  return null;
}

function getUpstreamBase() {
  try {
    return resolveHkUpstreamBase();
  } catch {
    throw new Problem(503, "upstream_not_configured");
  }
}

// Never forward arbitrary browser headers, cookies, origins or targets.
async function upstream(path, { token, bytes, media = "application/json", authScheme = "Bearer" } = {}) {
  const base = getUpstreamBase();
  const headers = { Accept: "application/json" };
  if (token) {
    if (authScheme !== "Bearer" && authScheme !== "Cleanup") throw new Problem(500, "invalid_auth_scheme");
    headers.Authorization = authScheme + " " + token;
  }
  if (bytes) headers["Content-Type"] = media;
  const response = await fetch(base + path, {
    headers,
    method: bytes ? "POST" : "GET",
    body: bytes,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(20000),
  });
  if (response.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
    // An upstream 404/503 can be HTML from the edge. Preserve the status, never relay the HTML.
    await response.body?.cancel();
    if (!response.ok) return { response, data: { error: "upstream_unavailable" } };
    throw new Problem(502, "invalid_upstream_response");
  }
  const limit =
    path.startsWith("/v2/account-") ||
    path === "/v2/demo-session-renewals" ||
    path.startsWith("/v1/account-cleanup-") ||
    path.startsWith("/v4/cleanup-")
      ? 65536
      : 4_500_000;
  if (Number(response.headers.get("content-length")) > limit)
    throw new Problem(502, "invalid_upstream_response");
  const parts = [];
  let count = 0;
  for await (const part of response.body) {
    count += part.byteLength;
    if (count > limit) throw new Problem(502, "invalid_upstream_response");
    parts.push(part);
  }
  return {
    response,
    data: JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(parts))),
  };
}

function relay(res, result, { clearSessionOn401 = false } = {}) {
  if (clearSessionOn401 && result.response.status === 401) {
    res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
  }
  const retry = result.response.headers.get("retry-after");
  if (retry && /^\d{1,6}$/.test(retry)) res.setHeader("Retry-After", retry);
  return respond(res, result.response.status, result.data);
}

// Never echo a provider/validation error body to the browser: it may contain credential input.
function authError(res, result) {
  const data = result.data;
  const code = data?.error?.code;
  const error = /^[A-Z][A-Z0-9_]{0,79}$/.test(code || "") ? code : "ACCOUNT_UNAVAILABLE";
  const safe = { error: { code: error } };
  if (error === "ACCOUNT_PASSWORD_REJECTED" && ["length", "common", "email"].includes(data.password_rule)) {
    safe.password_rule = data.password_rule;
  }
  if (
    error === "ACCOUNT_LINK_REQUIRED" &&
    /^[A-Za-z0-9_-]{22,64}$/.test(data.challenge_id) &&
    Number.isFinite(Date.parse(data.expires_at))
  ) {
    safe.challenge_id = data.challenge_id;
    safe.expires_at = data.expires_at;
  }
  return relay(res, { response: result.response, data: safe });
}

function readOptions(data) {
  if (
    data?.version !== "ACCOUNT-signin-options.1" ||
    !Array.isArray(data.methods) ||
    data.methods.some((m) => !["apple", "google", "password", "email"].includes(m))
  )
    throw new Problem(502, "invalid_upstream_response");
  const providers = {};
  for (const method of ["apple", "google"]) {
    const id = providerId(method);
    if (id && data.methods.includes(method)) providers[method] = { client_id: id };
  }
  return {
    version: data.version,
    methods: data.methods.filter((m) => m === "email" || m === "password" || providers[m]),
    providers,
  };
}

function setAccountTagHeader(res, session, key) {
  const tag = session ? accountTag(session.subject, key) : null;
  if (tag) res.setHeader("X-Chat-Account-Tag", tag);
}

function grantReply(res, result, key, prior = null, moreCookies = []) {
  if (!result.response.ok) {
    if (prior && result.response.status === 401) {
      res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
    }
    return authError(res, result);
  }
  const session = fromGrant(result.data, prior);
  if (!session) throw new Problem(502, "invalid_account_grant");
  setAccountTagHeader(res, session, key);
  const cookies = [seal(SESSION, session, key), ...(prior ? [] : [clearCookie(CLEANUP)]), ...moreCookies];
  res.setHeader("Set-Cookie", cookies);
  return respond(res, 200, status(session));
}

async function account(req, res, op, key) {
  const { value } = await body(req, "application/json", op === "provider" ? 16384 : 8192);
  const noncePath = "/v2/account-signin-nonces",
    sessionPath = "/v2/account-sessions";
  const post = (path, data) => upstream(path, { bytes: Buffer.from(JSON.stringify(data)) });
  const sign = (data) => post(sessionPath, { version: "ACCOUNT-signin.1", ...data });
  const methods = { login: "password", setup: "password", "email-code": "email" };
  const asked = methods[op] || value?.method;
  // Gate the web channel by the SAME advertised methods even when its HTTP API is called without the UI.
  const supported = await upstream("/v2/account-signin-options");
  if (!supported.response.ok) return authError(res, supported);
  const available = readOptions(supported.data);
  if (
    op === "challenge"
      ? !available.methods.some((m) => m === "email" || m === "password")
      : op === "link"
        ? !Object.keys(available.providers).length
        : !available.methods.includes(asked)
  ) {
    throw new Problem(403, "signin_method_unavailable");
  }
  if (op === "nonce") {
    exact(value, ["method"]);
    if (!providerId(asked)) invalid();
    const result = await post(noncePath, { version: "ACCOUNT-signin-nonce.1", method: asked });
    if (!result.response.ok) return authError(res, result);
    const n = result.data,
      until = Date.parse(n?.expires_at);
    if (
      n?.version !== "ACCOUNT-signin-nonce.1" ||
      !/^[\w-]{43}$/.test(n.nonce) ||
      !/^[\w-]{22,64}$/.test(n.nonce_id) ||
      !(until > Date.now() && until <= Date.now() + 610000)
    )
      throw new Problem(502, "invalid_upstream_nonce");
    const state = newId();
    res.setHeader(
      "Set-Cookie",
      seal(OAUTH, { until, state, method: asked, nonce: n.nonce, nonce_id: n.nonce_id }, key),
    );
    return respond(res, 200, {
      state,
      nonce_hash: createHash("sha256").update(n.nonce).digest("hex"),
      client_id: providerId(asked),
    });
  }
  if (op === "provider") {
    exact(value, ["method", "state", "id_token"]);
    const intent = unseal(req, OAUTH, key);
    if (
      !intent ||
      intent.method !== asked ||
      typeof value.state !== "string" ||
      !safeEqual(value.state, intent.state) ||
      typeof value.id_token !== "string" ||
      !JWT.test(value.id_token)
    )
      throw new Problem(403, "login_state_invalid");
    const clear = clearCookie(OAUTH);
    res.setHeader("Set-Cookie", clear);
    const result = await sign({
      method: asked,
      nonce: intent.nonce,
      nonce_id: intent.nonce_id,
      id_token: value.id_token,
    });
    if (result.response.status === 409 && result.data?.error?.code === "ACCOUNT_LINK_REQUIRED") {
      const until = Date.parse(result.data.expires_at);
      const challenge = result.data.challenge_id;
      if (!(until > Date.now() && until <= Date.now() + 610000) || !/^[\w-]{22,64}$/.test(challenge))
        throw new Problem(502, "invalid_link_challenge");
      res.setHeader("Set-Cookie", seal(OAUTH, { until, challenge, method: "link" }, key));
    }
    return grantReply(res, result, key, null, [clear]);
  }
  if (op === "challenge") {
    exact(value, ["email", "language"]);
    if (
      typeof value.email !== "string" ||
      !value.email.trim() ||
      value.email.length > 254 ||
      typeof value.language !== "string" ||
      !/^[a-z]{2}(?:-[A-Za-z0-9]{2,8})?$/.test(value.language)
    ) {
      invalid();
    }
    const result = await post("/v2/account-email-challenges", {
      version: "ACCOUNT-email-challenge.1",
      ...value,
    });
    if (!result.response.ok) return authError(res, result);
    const { version, challenge_id, expires_at } = result.data;
    if (
      result.response.status !== 202 ||
      version !== "ACCOUNT-email-challenge.1" ||
      !/^[A-Za-z0-9_-]{22,64}$/.test(challenge_id) ||
      !Number.isFinite(Date.parse(expires_at))
    ) {
      throw new Problem(502, "invalid_upstream_challenge");
    }
    return respond(res, 202, { version, challenge_id, expires_at });
  }
  if (op === "link") {
    exact(value, ["challenge_id", "code"]);
    const intent = unseal(req, OAUTH, key);
    if (!intent || intent.method !== "link" || !safeEqual(intent.challenge, value.challenge_id))
      throw new Problem(403, "login_state_invalid");
    return grantReply(res, await sign({ method: "link", ...value }), key, null, [clearCookie(OAUTH)]);
  }
  exact(
    value,
    op === "login"
      ? ["email", "password"]
      : op === "setup"
        ? ["challenge_id", "code", "password"]
        : ["challenge_id", "code"],
  );
  return grantReply(res, await sign({ method: op === "setup" ? "password-setup" : asked, ...value }), key);
}

const isLioID = (value) => typeof value === "string" && /^lio-dialogue-[a-f0-9]{32}$/.test(value);
const V2_TURN_ID_RE = /^[a-zA-Z0-9_-]{1,128}$/;
const V2_OPAQUE_RE = /^[A-Za-z0-9_.:/-]{1,96}$/;
const V2_CITY_KEY_RE = /^[A-Z0-9_-]{1,32}$/;
const V2_CURSOR_RE = /^(?:seq:)?[0-9]{1,12}$/;
const V2_MODES = new Set(["preview", "append", "replace", "inspect", "compare", "edit", "clarify", "help"]);
const V2_LOCALES = new Set(["en", "zh", "fr", "ja", "ru", "es", "ko", "de"]);
const V2_TURN_ALLOWED_KEYS = new Set([
  "request_id",
  "episode_id",
  "journey_id",
  "mode",
  "view",
  "legs",
  "focus_refs",
  "memory_epoch",
  "locale",
  "input_ref",
  "action_id",
  "expected_journey_version",
  "client_sent_mono_ms",
]);

function validateV2TurnBody(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) invalid();
  for (const k of Object.keys(value)) {
    if (!V2_TURN_ALLOWED_KEYS.has(k)) invalid();
  }
  if (
    typeof value.request_id !== "string" ||
    !V2_TURN_ID_RE.test(value.request_id) ||
    typeof value.episode_id !== "string" ||
    !V2_TURN_ID_RE.test(value.episode_id) ||
    typeof value.input_ref !== "string" ||
    !V2_TURN_ID_RE.test(value.input_ref) ||
    !V2_MODES.has(value.mode)
  )
    invalid();
  if (value.journey_id !== undefined && value.journey_id !== null && (typeof value.journey_id !== "string" || !V2_TURN_ID_RE.test(value.journey_id)))
    invalid();
  if (value.action_id !== undefined && value.action_id !== null && (typeof value.action_id !== "string" || !V2_TURN_ID_RE.test(value.action_id)))
    invalid();
  if (["append", "replace", "edit"].includes(value.mode) && !value.journey_id) invalid();
  if (value.locale !== undefined && !V2_LOCALES.has(value.locale)) invalid();
  if (
    value.memory_epoch !== undefined &&
    value.memory_epoch !== null &&
    (typeof value.memory_epoch === "boolean" || !Number.isSafeInteger(value.memory_epoch) || value.memory_epoch < 0)
  )
    invalid();
  if (
    value.expected_journey_version !== undefined &&
    value.expected_journey_version !== null &&
    (typeof value.expected_journey_version === "boolean" ||
      !Number.isSafeInteger(value.expected_journey_version) ||
      value.expected_journey_version < 0)
  )
    invalid();
  if (
    value.client_sent_mono_ms !== undefined &&
    value.client_sent_mono_ms !== null &&
    (typeof value.client_sent_mono_ms !== "number" ||
      !Number.isFinite(value.client_sent_mono_ms) ||
      value.client_sent_mono_ms < 0)
  )
    invalid();
  const v = value.view;
  if (
    !v ||
    typeof v !== "object" ||
    Array.isArray(v) ||
    Object.keys(v).length !== 3 ||
    typeof v.device_alias !== "string" ||
    !V2_OPAQUE_RE.test(v.device_alias) ||
    typeof v.view_id !== "string" ||
    !V2_OPAQUE_RE.test(v.view_id) ||
    typeof v.revision === "boolean" ||
    !Number.isSafeInteger(v.revision) ||
    v.revision < 0
  )
    invalid();
  if (value.legs !== undefined) {
    if (!Array.isArray(value.legs) || value.legs.length > 20) invalid();
    for (let i = 0; i < value.legs.length; i++) {
      const leg = value.legs[i];
      if (
        !leg ||
        typeof leg !== "object" ||
        Array.isArray(leg) ||
        Object.keys(leg).length !== 2 ||
        leg.leg_no !== i + 1 ||
        typeof leg.city_key !== "string" ||
        !V2_CITY_KEY_RE.test(leg.city_key)
      )
        invalid();
    }
  }
  if (value.focus_refs !== undefined) {
    if (!value.focus_refs || typeof value.focus_refs !== "object" || Array.isArray(value.focus_refs)) invalid();
    const allowedRefs = new Set(["subject", "selection", "list", "pace", "route"]);
    for (const [rk, rv] of Object.entries(value.focus_refs)) {
      if (!allowedRefs.has(rk)) invalid();
      if (rv !== null && rv !== undefined && (typeof rv !== "string" || !V2_OPAQUE_RE.test(rv))) invalid();
    }
  }
}

async function handleStreamToken(req, res, session) {
  const { value } = await body(req, "application/json", 512);
  if (value === null || typeof value !== "object" || Array.isArray(value)) invalid();
  const keys = Object.keys(value);
  if (
    keys.length < 1 ||
    keys.length > 2 ||
    !Object.hasOwn(value, "turn_id") ||
    keys.some((k) => k !== "turn_id" && k !== "ttl_seconds")
  )
    invalid();
  const turnId = value.turn_id;
  if (typeof turnId !== "string" || !V2_TURN_ID_RE.test(turnId)) invalid();
  let ttlSeconds = 60;
  if (Object.hasOwn(value, "ttl_seconds")) {
    if (
      typeof value.ttl_seconds !== "number" ||
      !Number.isSafeInteger(value.ttl_seconds) ||
      value.ttl_seconds < 15 ||
      value.ttl_seconds > 90
    )
      invalid();
    ttlSeconds = value.ttl_seconds;
  }

  const result = await upstream("/v2/turns/stream-tokens", {
    token: session.token,
    bytes: Buffer.from(JSON.stringify({ turn_id: turnId, ttl_seconds: ttlSeconds })),
  });
  if (!result.response.ok) return relay(res, result, { clearSessionOn401: true });
  const d = result.data;
  if (
    !d ||
    typeof d !== "object" ||
    typeof d.stream_token !== "string" ||
    !SSE_STREAM_TOKEN_RE.test(d.stream_token) ||
    d.turn_id !== turnId ||
    !Number.isFinite(Date.parse(d.expires_at)) ||
    !Number.isSafeInteger(d.ttl_seconds) ||
    d.ttl_seconds < 15 ||
    d.ttl_seconds > 90
  ) {
    throw new Problem(502, "invalid_upstream_response");
  }
  const expectedPath = "/v2/turns/" + encodeURIComponent(turnId) + "/events";
  let directUrl = getUpstreamBase() + expectedPath;
  if (d.direct_url !== undefined && d.direct_url !== null) {
    if (typeof d.direct_url !== "string") throw new Problem(502, "invalid_upstream_response");
    let parsed;
    try {
      parsed = new URL(d.direct_url);
    } catch {
      throw new Problem(502, "invalid_upstream_response");
    }
    if (
      !DIRECT_SSE_ORIGINS.has(parsed.origin) ||
      parsed.pathname !== expectedPath ||
      parsed.search ||
      parsed.hash ||
      parsed.username ||
      parsed.password
    ) {
      throw new Problem(502, "invalid_upstream_response");
    }
    directUrl = parsed.origin + parsed.pathname;
  }
  res.setHeader("Referrer-Policy", "no-referrer");
  return respond(res, 200, {
    stream_token: d.stream_token,
    turn_id: turnId,
    direct_url: directUrl,
    expires_at: d.expires_at,
    ttl_seconds: d.ttl_seconds,
    token_type: "Bearer",
  });
}

async function relayV2Events(req, res, session, url) {
  const q = query(url, ["turn_id"], ["after_seq"]);
  const turnId = q.get("turn_id");
  if (!V2_TURN_ID_RE.test(turnId)) invalid();
  const afterSeq = q.get("after_seq");
  if (afterSeq !== null && !/^[0-9]{1,12}$/.test(afterSeq)) invalid();
  const lastEventId = req.headers["last-event-id"];
  if (lastEventId !== undefined && (typeof lastEventId !== "string" || !V2_CURSOR_RE.test(lastEventId.trim())))
    invalid();

  const wantsSse = String(req.headers.accept || "").toLowerCase().includes("text/event-stream");
  const headers = {
    Accept: wantsSse ? "text/event-stream, application/json" : "application/json",
    Authorization: "Bearer " + session.token,
  };
  if (lastEventId) headers["Last-Event-ID"] = lastEventId.trim();

  const upstreamPath =
    "/v2/turns/" + encodeURIComponent(turnId) + "/events" + (afterSeq !== null ? "?after_seq=" + afterSeq : "");
  const clientAbort = new AbortController();
  const onClose = () => clientAbort.abort();
  req.on?.("close", onClose);
  const timeoutSignal = AbortSignal.timeout(60000);
  const combinedSignal =
    typeof AbortSignal.any === "function"
      ? AbortSignal.any([clientAbort.signal, timeoutSignal])
      : clientAbort.signal;

  try {
    const response = await fetch(getUpstreamBase() + upstreamPath, {
      method: "GET",
      headers,
      cache: "no-store",
      redirect: "error",
      signal: combinedSignal,
    });
    const mediaType = (response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
    if (response.ok && mediaType === "text/event-stream") {
      res.statusCode = 200;
      res.setHeader("Content-Type", "text/event-stream; charset=utf-8");
      res.setHeader("Cache-Control", "private, no-store, no-transform");
      res.setHeader("X-Accel-Buffering", "no");
      res.setHeader("Vercel-CDN-Cache-Control", "no-store");
      res.flushHeaders?.();
      try {
        if (response.body && typeof res.write === "function") {
          for await (const chunk of response.body) {
            if (res.writableEnded || res.destroyed || clientAbort.signal.aborted) {
              await response.body.cancel?.().catch(() => {});
              return;
            }
            res.write(chunk);
          }
          if (!res.writableEnded) res.end();
          return;
        }
        const text = await response.text();
        if (!res.writableEnded) res.end(text);
        return;
      } catch {
        await response.body?.cancel?.().catch(() => {});
        if (!res.writableEnded) {
          if (typeof res.destroy === "function") res.destroy();
          else res.end();
        }
        return;
      }
    }
    if (mediaType !== "application/json") {
      await response.body?.cancel?.().catch(() => {});
      if (!response.ok) return respond(res, response.status, { error: "upstream_unavailable" });
      throw new Problem(502, "invalid_upstream_response");
    }
    if (Number(response.headers.get("content-length")) > 4_500_000)
      throw new Problem(502, "invalid_upstream_response");
    const parts = [];
    let count = 0;
    if (response.body) {
      for await (const part of response.body) {
        count += part.byteLength;
        if (count > 4_500_000) throw new Problem(502, "invalid_upstream_response");
        parts.push(part);
      }
    }
    const data = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(parts)));
    return relay(res, { response, data });
  } finally {
    if (typeof req.off === "function") req.off("close", onClose);
    else if (typeof req.removeListener === "function") req.removeListener("close", onClose);
  }
}

function message(value) {
  const cid = value?.conversation_id;
  exact(value, [
    "version",
    "message_id",
    "text",
    "locale",
    ...(cid !== undefined ? ["conversation_id"] : []),
  ]);
  if (cid !== undefined && !isLioID(cid)) invalid();
  if (
    value.version !== "LIO-message.4" ||
    typeof value.message_id !== "string" ||
    !/^[a-zA-Z0-9_-]{1,128}$/.test(value.message_id) ||
    typeof value.text !== "string" ||
    !value.text.trim() ||
    value.text.includes("\0") ||
    Buffer.byteLength(value.text) > 12000 ||
    !["en", "zh", "fr", "ja", "ru", "es", "ko", "de"].includes(value.locale)
  )
    invalid();
}

const CLEANUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$/;
const CLEANUP_ACTION_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{7,95}$/;
const HEX64_RE = /^[a-f0-9]{64}$/;
const CLEANUP_TARGET_RE = /^[A-Za-z0-9][A-Za-z0-9_./:-]{0,191}$/;
const CLEANUP_TOKEN_RE = /^[A-Za-z0-9._~+/-]{16,2048}={0,2}$/;
const CLEANUP_ALLOWED_STATES = new Set([
  "pending",
  "in_progress",
  "unknown",
  "failed",
  "confirmed",
  "blocked",
  "complete",
  "awaiting_confirmation",
  "awaiting_revocation",
]);
const CLEANUP_ALLOWED_PHASES = new Set(["prepared", "confirmed", "revoked", "in_progress", "complete"]);
const CLEANUP_ALLOWED_REASON_RE = /^[a-z0-9_]{1,64}$/;

function validCleanupId(value) {
  return typeof value === "string" && CLEANUP_ID_RE.test(value) && !value.includes("..");
}

function requireSessionBinding(req, session) {
  if (!session) throw new Problem(401, "session_required");
  const header = req.headers["x-chat-session"];
  if (typeof header !== "string" || !header) throw new Problem(403, "csrf_required");
  if (!safeEqual(header, session.id)) throw new Problem(409, "stale_session");
}

function cleanupError(res, result, { clearSessionOn401 = false } = {}) {
  if (clearSessionOn401 && result.response.status === 401) {
    res.setHeader("Set-Cookie", [clearCookie(SESSION)]);
  }
  const rawCode = result.data?.error?.code || result.data?.code;
  const code = /^[A-Z][A-Z0-9_]{0,79}$/.test(rawCode || "") ? rawCode : "CLEANUP_UNAVAILABLE";
  const retry = result.data?.error?.recovery || result.data?.retry;
  const safe = { error: { code } };
  if (["reconcile_original", "retry_safe_read", "do_not_retry"].includes(retry)) {
    safe.retry = retry;
    safe.error.recovery = retry;
  }
  return relay(res, { response: result.response, data: safe });
}

function projectCleanupProgress(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Problem(502, "invalid_upstream_response");
  }
  const opId = raw.operation_id;
  if (!validCleanupId(opId)) throw new Problem(502, "invalid_upstream_response");
  if (typeof raw.status !== "string" || !CLEANUP_ALLOWED_STATES.has(raw.status)) {
    throw new Problem(502, "invalid_upstream_response");
  }
  const out = {
    version: typeof raw.version === "string" ? raw.version : "CLEANUP-API@1",
    operation_id: opId,
    status: raw.status,
  };
  if (typeof raw.phase === "string" && CLEANUP_ALLOWED_PHASES.has(raw.phase)) {
    out.phase = raw.phase;
  }
  if (typeof raw.online_status === "string" && CLEANUP_ALLOWED_STATES.has(raw.online_status)) {
    out.online_status = raw.online_status;
  }
  if (Number.isSafeInteger(raw.revision) && raw.revision >= 0) {
    out.revision = raw.revision;
  }
  if (Array.isArray(raw.steps)) {
    out.steps = raw.steps
      .slice(0, 128)
      .filter(
        (s) =>
          s &&
          typeof s === "object" &&
          typeof s.target === "string" &&
          CLEANUP_TARGET_RE.test(s.target) &&
          typeof s.state === "string" &&
          CLEANUP_ALLOWED_STATES.has(s.state),
      )
      .map((s) => {
        const step = { target: s.target, state: s.state };
        if (typeof s.reason === "string" && CLEANUP_ALLOWED_REASON_RE.test(s.reason)) {
          step.reason = s.reason;
        }
        return step;
      });
  } else {
    out.steps = [];
  }
  if (Array.isArray(raw.reasons)) {
    out.reasons = raw.reasons.filter((r) => typeof r === "string" && CLEANUP_ALLOWED_REASON_RE.test(r)).slice(0, 32);
  }
  if (raw.obligations && typeof raw.obligations === "object" && !Array.isArray(raw.obligations)) {
    const obs = {};
    for (const k of ["backups", "other_devices", "external"]) {
      const v = raw.obligations[k];
      if (typeof v === "string" && CLEANUP_ALLOWED_REASON_RE.test(v)) obs[k] = v;
    }
    if (Object.keys(obs).length) out.obligations = obs;
  }
  if (typeof raw.complete_scope === "string" && CLEANUP_ALLOWED_REASON_RE.test(raw.complete_scope)) {
    out.complete_scope = raw.complete_scope;
  }
  if (raw.business_access === "revoked" || raw.business_access === "unchanged" || raw.business_access === "not_granted") {
    out.business_access = raw.business_access;
  }
  if (typeof raw.reason === "string" && CLEANUP_ALLOWED_REASON_RE.test(raw.reason)) {
    out.reason = raw.reason;
  }
  return out;
}

async function handleCleanupPrepare(req, res, session, key) {
  const { value } = await body(req, "application/json", 1024);
  exact(value, ["action_id"]);
  const actionId = value.action_id;
  if (typeof actionId !== "string" || !CLEANUP_ACTION_RE.test(actionId) || actionId.includes("..")) invalid();

  const deviceId =
    "web-" + createHmac("sha256", key).update("g2c-web-device:" + session.subject).digest("hex").slice(0, 24);
  const stateRef = createHash("sha256")
    .update("web-cleanup-state:" + session.id + ":" + actionId)
    .digest("hex");
  const devPayload = Buffer.from(
    JSON.stringify({
      action_id: "dev-" + actionId,
      device_id: deviceId,
      state_ref: stateRef,
      version: "CLEANUP-DEVICE@4",
    }),
  );
  const devRes = await upstream("/v4/cleanup-devices", {
    token: session.token,
    bytes: devPayload,
    media: "application/octet-stream",
  });
  if (!devRes.response.ok) return cleanupError(res, devRes, { clearSessionOn401: true });
  const bindingId = devRes.data?.binding_id;
  if (!validCleanupId(bindingId)) throw new Problem(502, "invalid_upstream_response");

  const prepPayload = Buffer.from(
    JSON.stringify({
      action_id: actionId,
      binding_id: bindingId,
      version: "CLEANUP-API@1",
    }),
  );
  const prepRes = await upstream("/v1/account-cleanup-operations", {
    token: session.token,
    bytes: prepPayload,
    media: "application/octet-stream",
  });
  if (!prepRes.response.ok) return cleanupError(res, prepRes, { clearSessionOn401: true });

  const d = prepRes.data;
  if (
    d?.version !== "CLEANUP-API@1" ||
    !validCleanupId(d.operation_id) ||
    !HEX64_RE.test(d.registry_digest || "") ||
    !validCleanupId(d.binding_id) ||
    typeof d.progress_token !== "string" ||
    !CLEANUP_TOKEN_RE.test(d.progress_token) ||
    !Number.isSafeInteger(d.revision) ||
    d.revision < 0 ||
    d.confirmation !== "DELETE_ACCOUNT"
  ) {
    throw new Problem(502, "invalid_upstream_response");
  }
  const sealed = seal(
    CLEANUP,
    {
      mode: "prepared",
      subject: session.subject,
      session_id: session.id,
      action_id: actionId,
      binding_id: d.binding_id,
      operation_id: d.operation_id,
      registry_digest: d.registry_digest,
      progress_token: d.progress_token,
      until: Date.now() + 3600 * 1000,
    },
    key,
  );
  res.setHeader("Set-Cookie", [sealed]);
  return respond(res, 200, {
    version: "CLEANUP-API@1",
    operation_id: d.operation_id,
    phase: typeof d.phase === "string" && CLEANUP_ALLOWED_PHASES.has(d.phase) ? d.phase : "prepared",
    registry_digest: d.registry_digest,
    revision: d.revision,
    confirmation: "DELETE_ACCOUNT",
  });
}

async function handleCleanupPreparation(req, res, session, key, url) {
  const q = query(url, ["action_id"]);
  const actionId = q.get("action_id");
  if (!CLEANUP_ACTION_RE.test(actionId) || actionId.includes("..")) invalid();
  const result = await upstream("/v1/account-cleanup-preparations?action_id=" + encodeURIComponent(actionId), {
    token: session.token,
  });
  if (!result.response.ok) return cleanupError(res, result, { clearSessionOn401: true });
  const data = result.data;
  if (data?.version !== "CLEANUP-API@1" || !("preparation" in data)) {
    throw new Problem(502, "invalid_upstream_response");
  }
  if (data.preparation === null) {
    return respond(res, 200, { version: "CLEANUP-API@1", preparation: null });
  }
  const p = data.preparation;
  if (
    !p ||
    typeof p !== "object" ||
    !validCleanupId(p.operation_id) ||
    !HEX64_RE.test(p.registry_digest || "") ||
    !validCleanupId(p.binding_id) ||
    typeof p.progress_token !== "string" ||
    !CLEANUP_TOKEN_RE.test(p.progress_token) ||
    !Number.isSafeInteger(p.revision) ||
    p.revision < 0
  ) {
    throw new Problem(502, "invalid_upstream_response");
  }
  const sealed = seal(
    CLEANUP,
    {
      mode: "prepared",
      subject: session.subject,
      session_id: session.id,
      action_id: actionId,
      binding_id: p.binding_id,
      operation_id: p.operation_id,
      registry_digest: p.registry_digest,
      progress_token: p.progress_token,
      until: Date.now() + 3600 * 1000,
    },
    key,
  );
  res.setHeader("Set-Cookie", [sealed]);
  return respond(res, 200, {
    version: "CLEANUP-API@1",
    preparation: {
      operation_id: p.operation_id,
      phase: typeof p.phase === "string" && CLEANUP_ALLOWED_PHASES.has(p.phase) ? p.phase : "prepared",
      registry_digest: p.registry_digest,
      revision: p.revision,
      confirmation: "DELETE_ACCOUNT",
    },
  });
}

async function handleCleanupConfirm(req, res, session, key) {
  const { value } = await body(req, "application/json", 2048);
  exact(value, ["operation_id", "registry_digest", "confirmation"]);
  if (
    !validCleanupId(value.operation_id) ||
    !HEX64_RE.test(value.registry_digest || "") ||
    value.confirmation !== "DELETE_ACCOUNT"
  ) {
    invalid();
  }
  const held = unseal(req, CLEANUP, key);
  if (
    !held ||
    held.mode !== "prepared" ||
    !safeEqual(held.subject, session.subject) ||
    !safeEqual(held.session_id, session.id) ||
    !safeEqual(held.operation_id, value.operation_id) ||
    !safeEqual(held.registry_digest, value.registry_digest)
  ) {
    throw new Problem(403, "cleanup_account_mismatch");
  }
  // Exact canonical @1 bytes (sorted keys, compact JSON); Web never uses @1.1 Apple authorization codes.
  const confirmBytes = Buffer.from(
    JSON.stringify({
      confirmation: "DELETE_ACCOUNT",
      registry_digest: value.registry_digest,
      version: "CLEANUP-API@1",
    }),
  );
  const result = await upstream(
    "/v1/account-cleanup-operations/" + encodeURIComponent(value.operation_id) + "/confirmation",
    {
      token: session.token,
      bytes: confirmBytes,
      media: "application/octet-stream",
    },
  );
  if (!result.response.ok) return cleanupError(res, result, { clearSessionOn401: true });
  const projected = projectCleanupProgress(result.data);
  if (projected.business_access === "revoked" || (projected.phase && projected.phase !== "prepared")) {
    const progressCookie = seal(
      CLEANUP,
      {
        mode: "progress",
        subject: session.subject,
        operation_id: projected.operation_id,
        progress_token: held.progress_token,
        until: Date.now() + 24 * 3600 * 1000,
      },
      key,
    );
    res.setHeader("Set-Cookie", [clearCookie(SESSION), clearCookie(OAUTH), progressCookie]);
  }
  return respond(res, 200, projected);
}

async function handleCleanupProgress(req, res, session, key, url) {
  const q = query(url, ["operation_id"]);
  const operationId = q.get("operation_id");
  if (!validCleanupId(operationId)) invalid();
  const held = unseal(req, CLEANUP, key);
  if (held && safeEqual(held.operation_id, operationId)) {
    if (session) {
      requireSessionBinding(req, session);
      if (!safeEqual(held.subject, session.subject)) {
        throw new Problem(403, "cleanup_account_mismatch");
      }
    }
    const result = await upstream("/v1/account-cleanup-operations/" + encodeURIComponent(operationId), {
      token: held.progress_token,
      authScheme: "Cleanup",
    });
    if (!result.response.ok) return cleanupError(res, result);
    const projected = projectCleanupProgress(result.data);
    if (!safeEqual(projected.operation_id, operationId)) {
      throw new Problem(502, "invalid_upstream_response");
    }
    if (projected.business_access === "revoked" || (projected.phase && projected.phase !== "prepared")) {
      const cookies = [];
      if (session) cookies.push(clearCookie(SESSION), clearCookie(OAUTH));
      if (held.mode !== "progress") {
        cookies.push(
          seal(
            CLEANUP,
            {
              mode: "progress",
              subject: held.subject,
              operation_id: projected.operation_id,
              progress_token: held.progress_token,
              until: Date.now() + 24 * 3600 * 1000,
            },
            key,
          ),
        );
      }
      if (cookies.length) res.setHeader("Set-Cookie", cookies);
    }
    return respond(res, 200, projected);
  }
  // Cross-device progress lookup while still authenticated (e.g. deletion started in the iOS App).
  // Matches HK CurrentAccountCleanupProgressResponse: { request_id, progress: { operation_id, revision, status, steps, reasons } }.
  requireSessionBinding(req, session);
  const result = await upstream("/v1/account-cleanup-progress?operation_id=" + encodeURIComponent(operationId), {
    token: session.token,
    authScheme: "Bearer",
  });
  if (!result.response.ok) return cleanupError(res, result, { clearSessionOn401: true });
  const inner = result.data?.progress;
  if (
    !inner ||
    typeof inner !== "object" ||
    Array.isArray(inner) ||
    !safeEqual(inner.operation_id, operationId)
  ) {
    throw new Problem(502, "invalid_upstream_response");
  }
  return respond(res, 200, projectCleanupProgress(inner));
}

async function handle(req, res) {
  if (process.env.G2C_WEB_CHAT_ENABLED !== "1") throw new Problem(404, "chat_disabled");
  const key = sessionKey();
  if (!key) throw new Problem(503, "chat_unavailable");
  const url = new URL(req.url, SITE),
    op = url.searchParams.get("op");
  if (!GET.has(op) && !POST.has(op)) throw new Problem(404, "operation_unavailable");
  if (req.method !== (GET.has(op) ? "GET" : "POST")) throw new Problem(405, "method_not_allowed");
  // POST must prove exact HTTPS origin. Fetch Metadata & Referer also protect reads and block form/nav CSRF.
  const preview =
    process.env.VERCEL_ENV === "preview" && process.env.VERCEL_URL
      ? String(process.env.VERCEL_URL).toLowerCase()
      : null;
  const host = String(req.headers.host || "").toLowerCase();
  if (host !== "go2china.space" && (!preview || host !== preview)) throw new Problem(403, "origin_denied");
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
  )
    throw new Problem(403, "origin_denied");
  if (req.headers.referer) {
    let refOrigin = null;
    try {
      refOrigin = new URL(String(req.headers.referer)).origin;
    } catch {
      throw new Problem(403, "origin_denied");
    }
    if (refOrigin !== expectedOrigin) throw new Problem(403, "origin_denied");
  }
  if (
    ![
      "conversations",
      "timeline",
      "lookup",
      "trip",
      "preview",
      "action",
      "v2-events",
      "v2-snapshot",
      "cleanup-preparation",
      "cleanup-progress",
    ].includes(op)
  )
    query(url);
  if (op === "options") {
    const r = await upstream("/v2/account-signin-options");
    if (!r.response.ok) return authError(res, r);
    return respond(res, 200, readOptions(r.data));
  }
  const session = unseal(req, SESSION, key);
  if (op === "status") {
    setAccountTagHeader(res, session, key);
    return respond(res, 200, status(session));
  }
  if (ACCOUNT.has(op)) return account(req, res, op, key);
  if (op === "cleanup-progress") return handleCleanupProgress(req, res, session, key, url);
  requireSessionBinding(req, session);
  if (op === "logout" || op === "renew") {
    exact((await body(req, "application/json", 256)).value, []);
    if (op === "logout") {
      res.setHeader("Set-Cookie", [clearCookie(SESSION), clearCookie(OAUTH), clearCookie(CLEANUP)]);
      return respond(res, 200, status(null));
    }
    return grantReply(
      res,
      await upstream("/v2/demo-session-renewals", {
        token: session.token,
        bytes: Buffer.from('{"version":"DEMO-session-renewal.1"}'),
      }),
      key,
      session,
    );
  }
  if (op === "cleanup-prepare") return handleCleanupPrepare(req, res, session, key);
  if (op === "cleanup-preparation") return handleCleanupPreparation(req, res, session, key, url);
  if (op === "cleanup-confirm") return handleCleanupConfirm(req, res, session, key);
  let path, bytes, media;
  if (op === "conversations") {
    const q = query(url, [], ["cursor"]);
    if (q.has("cursor") && (q.get("cursor").length === 0 || Buffer.byteLength(q.get("cursor")) > 2048))
      invalid();
    q.set("limit", "20");
    const result = await upstream("/v1/conversations?" + q, { token: session.token });
    if (!result.response.ok) return relay(res, result, { clearSessionOn401: true });
    const { conversations, next_cursor } = result.data ?? {};
    if (
      !Array.isArray(conversations) ||
      conversations.length > 20 ||
      conversations.some(
        (c) =>
          typeof c?.conversation_id !== "string" ||
          !Number.isSafeInteger(c.list_sequence) ||
          c.list_sequence < 1,
      ) ||
      !(
        next_cursor === null ||
        (typeof next_cursor === "string" &&
          next_cursor.length > 0 &&
          Buffer.byteLength(next_cursor) <= 2048)
      )
    ) {
      throw new Problem(502, "invalid_upstream_response");
    }
    return respond(res, 200, {
      conversations: conversations
        .filter((c) => isLioID(c.conversation_id))
        .map((c) => ({ conversation_id: c.conversation_id, list_sequence: c.list_sequence })),
      next_cursor,
    });
  }
  if (op === "timeline") {
    const q = query(url, [], ["before", "conversation_id"]);
    if (q.has("conversation_id") && !isLioID(q.get("conversation_id"))) invalid();
    if (q.has("before") && !(q.get("before").trim() && Buffer.byteLength(q.get("before")) <= 256))
      invalid();
    path = "/v4/lio/timeline" + (q.size ? "?" + q : "");
  } else if (op === "lookup") {
    const q = query(url, ["message_id", "input_sha256"]);
    if (
      !/^[a-zA-Z0-9_-]{1,128}$/.test(q.get("message_id")) ||
      !/^[a-f0-9]{64}$/.test(q.get("input_sha256"))
    )
      invalid();
    path = "/v4/lio/messages?" + q;
  } else if (op === "trip" || op === "preview") {
    const q =
      op === "trip"
        ? query(url, ["conversation_id"], ["before"])
        : query(url, ["conversation_id", "message_id"]);
    if (
      !/^lio-dialogue-[a-f0-9]{32}$/.test(q.get("conversation_id")) ||
      (q.has("before") && !/^[1-9][0-9]{0,18}$/.test(q.get("before"))) ||
      (q.has("message_id") && Buffer.byteLength(q.get("message_id")) > 256)
    )
      invalid();
    path = (op === "trip" ? "/v4/lio/trip?" : "/v2/lio/itinerary-preview?") + q;
  } else if (op === "send") {
    const input = await body(req, "application/octet-stream", 16384);
    message(input.value);
    bytes = input.bytes;
    media = "application/octet-stream";
    path = "/v4/lio/messages";
  } else if (op === "v2-events") {
    return relayV2Events(req, res, session, url);
  } else if (op === "v2-snapshot") {
    const q = query(url, ["turn_id"]);
    const turnId = q.get("turn_id");
    if (!V2_TURN_ID_RE.test(turnId)) invalid();
    path = "/v2/turns/" + encodeURIComponent(turnId) + "/snapshot";
  } else if (op === "v2-turns") {
    const input = await body(req, "application/json", 32768);
    validateV2TurnBody(input.value);
    bytes = input.bytes;
    media = "application/json";
    path = "/v2/turns";
  } else if (op === "stream-token") {
    return handleStreamToken(req, res, session);
  } else if (op === "journey") {
    path = "/v1/journey";
  } else if (op === "action") {
    const q = query(url, ["id"]);
    if (!/^app-[a-zA-Z0-9_-]{1,124}$/.test(q.get("id"))) invalid();
    path = "/v1/journey/actions?" + q;
  } else {
    const route = TRIP_WRITES[op];
    const input = await body(req, "application/json", 262144);
    exact(input.value, route[1]);
    // The HK Journey boundary validates the confirmation, owner, action and version.
    path = route[0];
    media = "application/octet-stream";
    bytes = input.bytes;
  }
  return relay(res, await upstream(path, { token: session.token, bytes, media }), {
    clearSessionOn401: true,
  });
}

module.exports = async function handler(req, res) {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("Vercel-CDN-Cache-Control", "no-store");
  res.setHeader("Vary", "Cookie, Origin");
  res.setHeader("X-Content-Type-Options", "nosniff");
  try {
    await handle(req, res);
  } catch (error) {
    if (res.headersSent || res.writableEnded) {
      if (!res.writableEnded) {
        if (typeof res.destroy === "function") res.destroy();
        else res.end();
      }
      return;
    }
    respond(res, error instanceof Problem ? error.http : 502, {
      error: error instanceof Problem ? error.message : "upstream_unavailable",
    });
  }
};
