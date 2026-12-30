"use strict";

const { afterEach, beforeEach, test } = require("node:test");
const assert = require("node:assert/strict");
const { createHash, randomBytes } = require("node:crypto");
const handler = require("../web/api/chat");
const checkoutHandler = require("../web/api/checkout");
const tripShareHandler = require("../web/api/trip-share");
const { resolveHkUpstreamBase, InvalidUpstreamConfigError } = require("../web/api/_hk-upstream");
const originalFetch = global.fetch;
const site = "https://go2china.space";
const hk = "https://api-beta.go2china.space";
const hkProd = "https://api.go2china.space";
let pending, calls;
const prior = Object.fromEntries(
  [
    "G2C_WEB_API_BASE",
    "G2C_WEB_CHAT_ENABLED",
    "G2C_WEB_CHECKOUT_ENABLED",
    "G2C_WEB_SESSION_KEY",
    "G2C_WEB_GOOGLE_CLIENT_ID",
    "G2C_WEB_APPLE_CLIENT_ID",
  ].map((k) => [k, process.env[k]]),
);
beforeEach(() => {
  delete process.env.G2C_WEB_API_BASE;
  process.env.G2C_WEB_CHAT_ENABLED = "1";
  delete process.env.G2C_WEB_CHECKOUT_ENABLED;
  process.env.G2C_WEB_SESSION_KEY = randomBytes(32).toString("base64url");
  process.env.G2C_WEB_GOOGLE_CLIENT_ID = "test.apps.googleusercontent.com";
  delete process.env.G2C_WEB_APPLE_CLIENT_ID;
  pending = [];
  calls = [];
  global.fetch = async (url, config) => {
    calls.push({ url, ...config });
    assert.ok(pending.length, "unexpected upstream request");
    return pending.shift()();
  };
});
afterEach(() => {
  global.fetch = originalFetch;
  for (const [k, v] of Object.entries(prior))
    if (v === undefined) delete process.env[k];
    else process.env[k] = v;
  assert.equal(pending.length, 0, "unconsumed upstream response");
});
function reply(data, status = 200, headers = {}) {
  pending.push(() => Response.json(data, { status, headers }));
}
function options(methods = ["google", "email", "password"]) {
  reply({ version: "ACCOUNT-signin-options.1", methods });
}
function grant(subject = "m4-synthetic-demo-abcdefghijkl", version = "ACCOUNT-session.1") {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const access_token =
    "test." + Buffer.from(JSON.stringify({ sub: subject, exp })).toString("base64url") + ".test";
  return { version, subject, access_token, expires_at: new Date(exp * 1000).toISOString() };
}
async function request(
  op,
  { method = "GET", query = "", value, cookie = "", sid, headers = {}, host = "go2china.space" } = {},
) {
  const req = {
    url: "/api/chat?op=" + op + query,
    method,
    headers: {
      host,
      origin: site,
      cookie,
      "content-type": "application/json",
      ...(sid ? { "x-chat-session": sid } : {}),
      ...headers,
    },
    body: value,
  };
  const res = {
    headers: {},
    setHeader(key, val) {
      this.headers[key.toLowerCase()] = val;
    },
    end(raw) {
      this.json = JSON.parse(raw);
    },
  };
  await handler(req, res);
  return res;
}
async function signIn(subject) {
  const g = grant(subject);
  options();
  reply(g);
  const res = await request("login", {
    method: "POST",
    value: { email: "investor@example.test", password: "test-input" },
  });
  assert.equal(res.statusCode, 200);
  const c = res.headers["set-cookie"][0];
  assert.match(c, /^__Host-g2c-chat=.*; Path=\/; Max-Age=\d+; HttpOnly; Secure; SameSite=Strict$/);
  assert.doesNotMatch(c, /Domain=/i);
  assert.ok(!c.includes(g.access_token));
  assert.deepEqual(Object.keys(res.json).sort(), ["authenticated", "expires_at", "session_id"]);
  return { cookie: c.split(";")[0], sid: res.json.session_id, g };
}

test("disabled feature, missing key and unknown operation never contact upstream", async () => {
  delete process.env.G2C_WEB_CHAT_ENABLED;
  assert.equal((await request("login", { method: "POST", value: {} })).statusCode, 404);
  process.env.G2C_WEB_CHAT_ENABLED = "1";
  assert.equal((await request("invite", { method: "POST", value: {} })).statusCode, 404);
  delete process.env.G2C_WEB_SESSION_KEY;
  assert.equal((await request("options")).statusCode, 503);
  assert.equal(calls.length, 0);
});
test("strict origin on browser mutations and site-scoped reads", async () => {
  for (const extra of [
    { host: "other.test" },
    { headers: { origin: "https://other.test" } },
    { headers: { origin: "" } },
    { headers: { "sec-fetch-site": "same-site" } },
  ]) {
    assert.equal((await request("login", { method: "POST", value: {}, ...extra })).statusCode, 403);
  }
  const cross = await request("status", { headers: { "sec-fetch-site": "cross-site" } });
  assert.equal(cross.statusCode, 403);
  assert.equal(cross.headers["cache-control"], "private, no-store");
  assert.equal(calls.length, 0);
});
test("method discovery respects HK options and the selected web OAuth audiences", async () => {
  options(["apple", "google", "email", "password"]);
  const r = await request("options");
  assert.deepEqual(r.json.methods, ["google", "email", "password"]);
  assert.deepEqual(r.json.providers, { google: { client_id: "test.apps.googleusercontent.com" } });
  assert.equal(calls[0].url, hk + "/v2/account-signin-options");
  reply({ error: { code: "unavailable" } }, 404);
  assert.equal(
    (await request("login", { method: "POST", value: { email: "a@b.test", password: "private" } }))
      .statusCode,
    404,
  );
  assert.equal(calls.length, 2);
});
test("formal login has no token in browser JSON and renewals cannot switch accounts", async () => {
  const s = await signIn();
  assert.equal(calls[1].url, hk + "/v2/account-sessions");
  assert.deepEqual(JSON.parse(calls[1].body), {
    version: "ACCOUNT-signin.1",
    method: "password",
    email: "investor@example.test",
    password: "test-input",
  });
  const a = await request("status", s);
  assert.equal(a.json.session_id, s.sid);
  const corrupt = await request("timeline", { ...s, cookie: s.cookie.slice(0, 50) + "xxx", sid: s.sid });
  assert.equal(corrupt.statusCode, 401);
  reply(grant("m4-synthetic-demo-aaaaaaaaaaaa"));
  const r = await request("renew", { ...s, method: "POST", value: {} });
  assert.equal(r.statusCode, 502);
  assert.equal(r.headers["set-cookie"], undefined);
  options();
  reply(grant(undefined, "DEMO-invite-session.2"));
  assert.equal(
    (await request("login", { method: "POST", value: { email: "x@example.test", password: "private" } }))
      .statusCode,
    502,
  );
});
test("OIDC nonce and state bind to the login browser; HK alone verifies provider tokens and verified email links", async () => {
  const nonce = "T".repeat(43),
    id = "c".repeat(24),
    exp = new Date(Date.now() + 9 * 60 * 1000).toISOString();
  options();
  reply({ version: "ACCOUNT-signin-nonce.1", nonce, nonce_id: id, expires_at: exp });
  const start = await request("nonce", { method: "POST", value: { method: "google" } });
  assert.equal(start.statusCode, 200);
  assert.equal(start.json.nonce_hash, createHash("sha256").update(nonce).digest("hex"));
  const intent = start.headers["set-cookie"].split(";")[0];
  const body = { method: "google", state: start.json.state, id_token: "test.payload.test" };
  options();
  assert.equal((await request("provider", { method: "POST", value: body })).statusCode, 403);
  const linkId = "l".repeat(25);
  options();
  reply({ error: { code: "ACCOUNT_LINK_REQUIRED" }, challenge_id: linkId, expires_at: exp }, 409);
  const link = await request("provider", { method: "POST", value: body, cookie: intent });
  assert.equal(link.statusCode, 409);
  assert.deepEqual(JSON.parse(calls.at(-1).body), {
    version: "ACCOUNT-signin.1",
    method: "google",
    nonce,
    nonce_id: id,
    id_token: body.id_token,
  });
  const linkCookie = link.headers["set-cookie"].split(";")[0];
  options();
  assert.equal(
    (await request("link", { method: "POST", value: { challenge_id: linkId, code: "000000" } })).statusCode,
    403,
  );
  options();
  reply(grant());
  const done = await request("link", {
    method: "POST",
    cookie: linkCookie,
    value: { challenge_id: linkId, code: "111111" },
  });
  assert.equal(done.json.authenticated, true);
  assert.equal(JSON.parse(calls.at(-1).body).method, "link");
});
test("account draft operations keep the original code challenge and refusal semantics", async () => {
  options();
  reply(
    {
      version: "ACCOUNT-email-challenge.1",
      challenge_id: "c".repeat(24),
      expires_at: new Date(Date.now() + 10000).toISOString(),
    },
    202,
  );
  const c = await request("challenge", {
    method: "POST",
    value: { email: "abc@example.test", language: "zh" },
  });
  assert.equal(c.statusCode, 202);
  assert.deepEqual(JSON.parse(calls.at(-1).body), {
    version: "ACCOUNT-email-challenge.1",
    email: "abc@example.test",
    language: "zh",
  });
  options();
  reply({ error: { code: "ACCOUNT_PASSWORD_REJECTED" }, password_rule: "common", input: "private" }, 400);
  const s = await request("setup", {
    method: "POST",
    value: { challenge_id: "abc", code: "000000", password: "private" },
  });
  assert.ok(!JSON.stringify(s.json).includes("private"));
  assert.equal(s.json.password_rule, "common");
  assert.equal(s.statusCode, 400);
});
test("stale tabs, exact message bytes and lookup-by-original", async () => {
  const a = await signIn(),
    b = await signIn("m4-synthetic-demo-bbbbbbbbbbbb");
  const bytes = Buffer.from(
    '{ "version" : "LIO-message.4", "message_id":"web-id", "text":"北京", "locale":"zh" }',
  );
  const write = {
    ...a,
    method: "POST",
    value: bytes,
    headers: { "content-type": "application/octet-stream" },
  };
  assert.equal((await request("send", { ...write, cookie: b.cookie })).statusCode, 409);
  assert.equal(calls.length, 4);
  reply({ version: "LIO-message-receipt.4", message_id: "web-id", conversation_id: "lio-dialogue-0123" });
  assert.equal((await request("send", write)).statusCode, 200);
  const w = calls.at(-1);
  assert.equal(w.url, hk + "/v4/lio/messages");
  assert.deepEqual(w.body, bytes);
  assert.equal(w.headers.Authorization, "Bearer " + a.g.access_token);
  assert.equal(w.redirect, "error");
  const digest = createHash("sha256").update(bytes).digest("hex");
  reply({ version: "LIO-message-lookup.4", receipt: null });
  assert.equal(
    (await request("lookup", { ...a, query: "&message_id=web-id&input_sha256=" + digest })).json.receipt,
    null,
  );
  assert.equal(calls.at(-1).url, hk + "/v4/lio/messages?message_id=web-id&input_sha256=" + digest);
  reply({ version: "LIO-timeline.4", messages: [] });
  assert.equal((await request("timeline", a)).statusCode, 200);
  assert.equal(calls.at(-1).url, hk + "/v4/lio/timeline");
  assert.equal(
    (
      await request("send", {
        ...write,
        value: Buffer.from(JSON.stringify({ ...JSON.parse(bytes), new_conversation: true })),
      })
    ).statusCode,
    400,
  );
});
test("Trip writes preserve signed confirmation and cannot widen allowed routes", async () => {
  const s = await signIn();
  const v = {
    client_action_id: "app-local",
    journey_id: "j-1",
    proposal_ref: "p1",
    op_ids: [1],
    confirmation: "jc1.test",
  };
  reply({ failure: "feature_disabled" }, 404);
  const r = await request("accept", { ...s, method: "POST", value: v });
  assert.equal(r.statusCode, 404);
  assert.equal(calls.at(-1).url, hk + "/v1/journey/proposals/accept");
  assert.deepEqual(JSON.parse(calls.at(-1).body), v);
  assert.equal(calls.at(-1).headers["Content-Type"], "application/octet-stream");
  for (const q of ["&owner=other", "&op=send", "&url=https://untrusted.invalid"])
    assert.equal((await request("journey", { ...s, query: q })).statusCode, 400);
  assert.equal(
    (await request("accept", { ...s, method: "POST", value: { ...v, owner: "else" } })).statusCode,
    400,
  );
  const noConfirm = { ...v };
  delete noConfirm.confirmation;
  assert.equal((await request("accept", { ...s, method: "POST", value: noConfirm })).statusCode, 400);
  assert.equal(calls.length, 3);
});
test("upstream failures preserve status, do not re-send and do not expose transport text", async () => {
  const s = await signIn();
  pending.push(() => {
    throw new Error("private credential diagnostic");
  });
  assert.deepEqual((await request("timeline", s)).json, { error: "upstream_unavailable" });
  reply({ failure: "busy" }, 503, { "Retry-After": "5" });
  const r = await request("timeline", s);
  assert.equal(r.statusCode, 503);
  assert.equal(r.headers["retry-after"], "5");
  const out = await request("logout", { ...s, method: "POST", value: {} });
  assert.equal(out.json.authenticated, false);
  assert.equal(out.headers["set-cookie"].length, 3);
  assert.ok(out.headers["set-cookie"].some((c) => c.startsWith("__Host-g2c-chat=;")));
  assert.ok(out.headers["set-cookie"].some((c) => c.startsWith("__Host-g2c-login=;")));
  assert.ok(out.headers["set-cookie"].some((c) => c.startsWith("__Host-g2c-cleanup=;")));
  assert.equal(calls.length, 4);
});

test("signed conversation directory uses the owner history cursor and exposes only Lio summaries", async () => {
  const a = await signIn(),
    id = "lio-dialogue-" + "a".repeat(32);
  reply({
    request_id: "private-routing-id",
    conversations: [
      { conversation_id: "other-chat", list_sequence: 3, generation: "hidden" },
      { conversation_id: id, list_sequence: 4, generation: "hidden" },
    ],
    next_cursor: "owner-bound-token",
  });
  const list = await request("conversations", { ...a, query: "&cursor=older-page" });
  assert.equal(list.statusCode, 200);
  assert.equal(calls.at(-1).url, hk + "/v1/conversations?cursor=older-page&limit=20");
  assert.equal(calls.at(-1).headers.Authorization, "Bearer " + a.g.access_token);
  assert.deepEqual(list.json, {
    conversations: [{ conversation_id: id, list_sequence: 4 }],
    next_cursor: "owner-bound-token",
  });
  assert.equal((await request("conversations", { ...a, query: "&scope=other" })).statusCode, 400);
  reply({ conversations: [{ conversation_id: id, list_sequence: 0 }], next_cursor: null });
  assert.equal((await request("conversations", a)).statusCode, 502);
});
test("explicit Lio chat read and send retain its owner check and original request bytes", async () => {
  const a = await signIn(),
    cid = "lio-dialogue-" + "f".repeat(32),
    raw = JSON.stringify({
      version: "LIO-message.4",
      message_id: "web-new",
      text: "hello",
      locale: "en",
      conversation_id: cid,
    });
  reply({ failure: "unavailable" }, 400);
  assert.equal((await request("timeline", { ...a, query: "&conversation_id=" + cid })).statusCode, 400);
  assert.equal(calls.at(-1).url, hk + "/v4/lio/timeline?conversation_id=" + cid);
  const write = {
    ...a,
    method: "POST",
    value: raw,
    headers: { "content-type": "application/octet-stream" },
  };
  reply({ version: "LIO-message-receipt.4", message_id: "web-new", conversation_id: cid });
  assert.equal((await request("send", write)).statusCode, 200);
  assert.equal(calls.at(-1).body.toString("utf8"), raw);
  for (const wrong of ["sensitive-id", "lio-dialogue-" + "1".repeat(33), cid + "\n", null]) {
    assert.equal(
      (
        await request("send", {
          ...write,
          value: JSON.stringify({ ...JSON.parse(raw), conversation_id: wrong }),
        })
      ).statusCode,
      400,
    );
  }
  for (const loc of ["en", "zh", "fr", "ja", "ru", "es", "ko", "de"]) {
    const localized = JSON.stringify({ ...JSON.parse(raw), message_id: "web-" + loc, locale: loc });
    reply({ version: "LIO-message-receipt.4", message_id: "web-" + loc, conversation_id: cid });
    assert.equal((await request("send", { ...write, value: localized })).statusCode, 200);
  }
  for (const badLoc of ["ar", "zh-Hant", ""]) {
    assert.equal(
      (
        await request("send", {
          ...write,
          value: JSON.stringify({ ...JSON.parse(raw), locale: badLoc }),
        })
      ).statusCode,
      400,
    );
  }
});

test("CSRF fetch metadata, missing session header, upstream 401 cookie clearing and cleanup relay isolation", async () => {
  const a = await signIn("m4-synthetic-demo-aaaaaaaaaaaa");
  const b = await signIn("m4-synthetic-demo-bbbbbbbbbbbb");
  const statusA = await request("status", a);
  const statusB = await request("status", b);
  assert.ok(statusA.headers["x-chat-account-tag"]);
  assert.ok(statusB.headers["x-chat-account-tag"]);
  assert.notEqual(statusA.headers["x-chat-account-tag"], statusB.headers["x-chat-account-tag"]);

  // Missing X-Chat-Session is 403 csrf_required; mismatched is 409 stale_session.
  assert.equal((await request("timeline", { cookie: a.cookie })).statusCode, 403);
  assert.equal((await request("timeline", { cookie: b.cookie, sid: a.sid })).statusCode, 409);
  for (const badHdrs of [
    { "sec-fetch-mode": "navigate" },
    { "sec-fetch-dest": "document" },
    { referer: "https://evil.example/phish" },
  ]) {
    assert.equal(
      (await request("logout", { ...a, method: "POST", value: {}, headers: badHdrs })).statusCode,
      403,
    );
  }

  // Upstream 401 clears dead __Host-g2c-chat cookie.
  reply({ error: "unauthorized" }, 401);
  const expired = await request("timeline", a);
  assert.equal(expired.statusCode, 401);
  assert.ok(expired.headers["set-cookie"]?.[0].startsWith("__Host-g2c-chat=;"));

  // Account A prepares cleanup; Account B cannot confirm it even with the sealed cleanup cookie.
  const digest = "a".repeat(64);
  reply({ binding_id: "bind-web-1", device_token: "DEV.SECRET.TOKEN", business_access: "not_granted" });
  reply({
    version: "CLEANUP-API@1",
    operation_id: "op-web-1",
    phase: "prepared",
    registry_digest: digest,
    plan_digest: "b".repeat(64),
    binding_id: "bind-web-1",
    revision: 0,
    confirmation: "DELETE_ACCOUNT",
    progress_token: "PROGRESS.SECRET.CAPABILITY",
  });
  const prep = await request("cleanup-prepare", {
    ...a,
    method: "POST",
    value: { action_id: "web-del-action-001" },
  });
  assert.equal(prep.statusCode, 200);
  assert.equal(prep.json.operation_id, "op-web-1");
  assert.equal(prep.json.progress_token, undefined);
  assert.ok(!JSON.stringify(prep.json).includes("SECRET"));
  const cleanupCookie = prep.headers["set-cookie"][0].split(";")[0];

  const hijack = await request("cleanup-confirm", {
    ...b,
    cookie: `${b.cookie}; ${cleanupCookie}`,
    method: "POST",
    value: { operation_id: "op-web-1", registry_digest: digest, confirmation: "DELETE_ACCOUNT" },
  });
  assert.equal(hijack.statusCode, 403);
  assert.equal(hijack.json.error, "cleanup_account_mismatch");
});

test("G2C_WEB_API_BASE allows https://api.go2china.space and https://api-beta.go2china.space and blocks SSRF fail-closed across chat, checkout and trip-share", async () => {
  // 1. Resolver allowlist & backward-compatible default (unset / empty only; whitespace-only fails closed)
  assert.equal(resolveHkUpstreamBase({}), hk);
  assert.equal(resolveHkUpstreamBase({ G2C_WEB_API_BASE: "" }), hk);
  assert.equal(resolveHkUpstreamBase({ G2C_WEB_API_BASE: "https://api.go2china.space" }), hkProd);
  assert.equal(resolveHkUpstreamBase({ G2C_WEB_API_BASE: " https://API.GO2CHINA.SPACE/ " }), hkProd);
  assert.equal(resolveHkUpstreamBase({ G2C_WEB_API_BASE: "https://api-beta.go2china.space/" }), hk);

  const ssrfInputs = [
    "   ",
    "\r\n",
    "https://api.go2\r\nchina.space",
    "https://api.\tgo2china.space",
    "https://api.go2china.space\r\n",
    "https://api.go2china.space\u0000",
    "https://@api.go2china.space",
    "https://:@api.go2china.space",
    "https://api.go2china.space?",
    "https://api.go2china.space#",
    "https://api.go2china.space\\",
    "https://api.go2china.space/.",
    "http://api.go2china.space",
    "https://evil.example",
    "https://api.go2china.space.evil.example",
    "https://evil@api.go2china.space",
    "https://api.go2china.space:8443",
    "https://api.go2china.space/prefix",
    "https://api.go2china.space/?q=1",
    "https://api.go2china.space/#frag",
    "https://api.go2china.space//",
    "http://169.254.169.254",
    "https://127.0.0.1:8000",
    "not-a-url",
  ];
  for (const bad of ssrfInputs) {
    assert.throws(() => resolveHkUpstreamBase({ G2C_WEB_API_BASE: bad }), InvalidUpstreamConfigError, JSON.stringify(bad));
  }

  // 2. Production override routes chat.js (including stream-token direct_url), checkout.js, and trip-share.js to api.go2china.space
  process.env.G2C_WEB_API_BASE = "https://api.go2china.space/";
  process.env.G2C_WEB_CHECKOUT_ENABLED = "1";

  options(["google", "email", "password"]);
  const chatOpts = await request("options");
  assert.equal(chatOpts.statusCode, 200);
  assert.equal(calls.at(-1).url, hkProd + "/v2/account-signin-options");

  const sess = await signIn();
  assert.equal(calls.at(-1).url, hkProd + "/v2/account-sessions");
  const tokenVal = "g2csse1." + "a".repeat(32) + "." + "b".repeat(48);
  reply({
    stream_token: tokenVal,
    turn_id: "turn_prod_1",
    expires_at: new Date(Date.now() + 60000).toISOString(),
    ttl_seconds: 60,
  });
  const stRes = await request("stream-token", {
    ...sess,
    method: "POST",
    value: { turn_id: "turn_prod_1" },
  });
  assert.equal(stRes.statusCode, 200);
  assert.equal(calls.at(-1).url, hkProd + "/v2/turns/stream-tokens");
  assert.equal(stRes.json.direct_url, hkProd + "/v2/turns/turn_prod_1/events");

  const makeSimpleRes = () => ({
    statusCode: 200,
    headers: {},
    setHeader(k, v) {
      this.headers[k.toLowerCase()] = v;
    },
    end(raw) {
      this.raw = raw;
      try {
        this.json = JSON.parse(raw);
      } catch {
        this.json = null;
      }
    },
  });

  reply({
    checkout_enabled: true,
    configured_rails: ["airwallex_hk"],
    primary_rail: "airwallex_hk",
    starter_pack_esim_ready: false,
  });
  const coRes = makeSimpleRes();
  await checkoutHandler(
    {
      url: "/api/checkout?op=status",
      method: "GET",
      headers: { host: "go2china.space" },
    },
    coRes,
  );
  assert.equal(coRes.statusCode, 200);
  assert.equal(coRes.json.checkout_enabled, true);
  assert.equal(calls.at(-1).url, hkProd + "/v1/commerce/web-checkout/status");

  reply({
    short_id: "ab23cd45ef123",
    noindex: true,
    trip: { title: "Prod Beijing", locale: "en", days: [] },
  });
  const tsRes = makeSimpleRes();
  await tripShareHandler(
    {
      url: "/api/trip-share?id=ab23cd45ef123&format=json",
      method: "GET",
      headers: { host: "go2china.space", accept: "application/json" },
    },
    tsRes,
  );
  assert.equal(tsRes.statusCode, 200);
  assert.equal(calls.at(-1).url, hkProd + "/v1/trip-shares/ab23cd45ef123");

  // 3. Invalid/SSRF/CRLF/whitespace G2C_WEB_API_BASE fails closed with 503 and makes ZERO outbound fetch calls across all three handlers
  const callsBeforeSsrf = calls.length;
  for (const bad of [
    "   ",
    "\r\n",
    "https://api.go2\r\nchina.space",
    "https://api.go2china.space\r\n",
    "https://@api.go2china.space",
    "https://api.go2china.space?",
    "https://api.go2china.space/.",
    "http://api.go2china.space",
    "https://evil.example",
    "https://api.go2china.space:8443",
  ]) {
    process.env.G2C_WEB_API_BASE = bad;

    const badChat = await request("options");
    assert.equal(badChat.statusCode, 503, bad);
    assert.equal(badChat.json.error, "upstream_not_configured");

    const badCo = makeSimpleRes();
    await checkoutHandler(
      {
        url: "/api/checkout?op=status",
        method: "GET",
        headers: { host: "go2china.space" },
      },
      badCo,
    );
    assert.equal(badCo.statusCode, 503, bad);
    assert.equal(badCo.json.error, "upstream_not_configured");

    const badTs = makeSimpleRes();
    await tripShareHandler(
      {
        url: "/api/trip-share?id=ab23cd45ef123&format=json",
        method: "GET",
        headers: { host: "go2china.space", accept: "application/json" },
      },
      badTs,
    );
    assert.equal(badTs.statusCode, 503, bad);
    assert.equal(badTs.json.error, "upstream_not_configured");
  }
  assert.equal(calls.length, callsBeforeSsrf, "SSRF upstream config must never issue outbound fetch");
});
