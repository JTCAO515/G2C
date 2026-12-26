// Same-origin browser transport for the signed G2C account and Ask Lio APIs.
"use strict";

const { createHash } = require("node:crypto");
const {
  SESSION,
  OAUTH,
  JWT,
  cookie,
  sessionKey,
  newId,
  seal,
  unseal,
  fromGrant,
  status,
} = require("./_chat-session");
const HK = "https://api-beta.go2china.space";
const SITE = "https://go2china.space";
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

// Never forward arbitrary browser headers, cookies, origins or targets.
async function upstream(path, { token, bytes, media = "application/json" } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  if (bytes) headers["Content-Type"] = media;
  const response = await fetch(HK + path, {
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
  const limit = path.startsWith("/v2/account-") || path === "/v2/demo-session-renewals" ? 65536 : 4_500_000;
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

function relay(res, result) {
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

function grantReply(res, result, key, prior = null, moreCookies = []) {
  if (!result.response.ok) return authError(res, result);
  const session = fromGrant(result.data, prior);
  if (!session) throw new Problem(502, "invalid_account_grant");
  res.setHeader("Set-Cookie", [seal(SESSION, session, key), ...moreCookies]);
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
      value.state !== intent.state ||
      typeof value.id_token !== "string" ||
      !JWT.test(value.id_token)
    )
      throw new Problem(403, "login_state_invalid");
    const clear = cookie(OAUTH, "", 0);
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
    if (!intent || intent.method !== "link" || intent.challenge !== value.challenge_id)
      throw new Problem(403, "login_state_invalid");
    return grantReply(res, await sign({ method: "link", ...value }), key, null, [cookie(OAUTH, "", 0)]);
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
    const response = await fetch(HK + upstreamPath, {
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
    !["en", "zh", "fr", "ja", "ru", "es", "ko"].includes(value.locale)
  )
    invalid();
}

async function handle(req, res) {
  if (process.env.G2C_WEB_CHAT_ENABLED !== "1") throw new Problem(404, "chat_disabled");
  const key = sessionKey();
  if (!key) throw new Problem(503, "chat_unavailable");
  const url = new URL(req.url, SITE),
    op = url.searchParams.get("op");
  if (!GET.has(op) && !POST.has(op)) throw new Problem(404, "operation_unavailable");
  if (req.method !== (GET.has(op) ? "GET" : "POST")) throw new Problem(405, "method_not_allowed");
  // POST must prove exact HTTPS origin. Fetch Metadata also protects reads from sibling origins.
  const preview = process.env.VERCEL_ENV === "preview" && process.env.VERCEL_URL;
  const host = String(req.headers.host || "").toLowerCase();
  if (host !== "go2china.space" && (!preview || host !== preview)) throw new Problem(403, "origin_denied");
  if (
    (req.headers["sec-fetch-site"] && req.headers["sec-fetch-site"] !== "same-origin") ||
    (req.method === "POST" && req.headers.origin !== "https://" + host) ||
    (req.headers.origin && req.headers.origin !== "https://" + host)
  )
    throw new Problem(403, "origin_denied");
  if (
    !["conversations", "timeline", "lookup", "trip", "preview", "action", "v2-events", "v2-snapshot"].includes(op)
  )
    query(url);
  if (op === "options") {
    const r = await upstream("/v2/account-signin-options");
    if (!r.response.ok) return authError(res, r);
    return respond(res, 200, readOptions(r.data));
  }
  const session = unseal(req, SESSION, key);
  if (op === "status") return respond(res, 200, status(session));
  if (ACCOUNT.has(op)) return account(req, res, op, key);
  if (!session) throw new Problem(401, "session_required");
  if (req.headers["x-chat-session"] !== session.id) throw new Problem(409, "stale_session");
  if (op === "logout" || op === "renew") {
    exact((await body(req, "application/json", 256)).value, []);
    if (op === "logout") {
      res.setHeader("Set-Cookie", [cookie(SESSION, "", 0), cookie(OAUTH, "", 0)]);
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
  let path, bytes, media;
  if (op === "conversations") {
    const q = query(url, [], ["cursor"]);
    if (q.has("cursor") && (q.get("cursor").length === 0 || Buffer.byteLength(q.get("cursor")) > 2048))
      invalid();
    q.set("limit", "20");
    const result = await upstream("/v1/conversations?" + q, { token: session.token });
    if (!result.response.ok) return relay(res, result);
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
  return relay(res, await upstream(path, { token: session.token, bytes, media }));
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
