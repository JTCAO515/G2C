"use strict";

const assert = require("node:assert/strict");
const { Readable } = require("node:stream");
const { test } = require("node:test");
const handler = require("../web/api/early-access");

const application = { name: "Test Guest", email: "guest@example.com", source: "Search", consentAbroad: true };

async function submit({ body, chunks = [], headers = {} }) {
  const mergedHeaders = {
    host: "go2china.space",
    origin: "https://go2china.space",
    "content-type": "application/json",
    ...headers
  };
  for (const [k, v] of Object.entries(mergedHeaders)) {
    if (v === undefined) delete mergedHeaders[k];
  }
  const request = Object.assign(Readable.from(chunks), {
    method: "POST",
    headers: mergedHeaders,
    body
  });
  const responseHeaders = {};
  let result;
  const response = {
    setHeader(name, value) { responseHeaders[name] = value; },
    end(text) { result = JSON.parse(text); }
  };
  await handler(request, response);
  assert.equal(responseHeaders["Cache-Control"], "no-store");
  if (chunks.length && response.statusCode === 413) {
    assert.equal(request.destroyed, false, "keep the request socket open to send 413");
  }
  return { status: response.statusCode, result };
}

function configure(t, base) {
  for (const [name, value] of Object.entries({
    JOTFORM_API_KEY: "local-test-key",
    JOTFORM_FORM_ID: "local-test-form",
    JOTFORM_API_BASE: base
  })) {
    const previous = process.env[name];
    t.after(() => {
      if (previous === undefined) delete process.env[name];
      else process.env[name] = previous;
    });
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
}

test("accepts JSON with charset and forwards the validated form once with anonymous refId and policyVersion", async (t) => {
  configure(t, "https://eu-api.jotform.com/");
  const infoLog = t.mock.method(console, "info", () => {});
  const outbound = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "https://eu-api.jotform.com/form/local-test-form/submissions");
    assert.equal(options.method, "POST");
    assert.equal(options.redirect, "error");
    assert.equal(options.body.get("submission[3]"), application.email);
    return Response.json({ responseCode: 200 });
  });
  const body = Buffer.from(JSON.stringify({ ...application, policyVersion: "2.0" }));
  const res = await submit({ body, headers: { "content-type": "application/json; charset=utf-8" } });
  assert.equal(res.status, 200);
  assert.equal(res.result.ok, true);
  assert.match(res.result.refId, /^G2C-EA-[0-9A-F]{12}$/);
  assert.equal(res.result.policyVersion, "2.0");
  assert.equal(outbound.mock.callCount(), 1);
  assert.equal(infoLog.mock.callCount(), 1);
  const loggedPayload = JSON.parse(infoLog.mock.calls[0].arguments[1]);
  assert.equal(loggedPayload.refId, res.result.refId);
  assert.equal(loggedPayload.policyVersion, "2.0");
  assert.doesNotMatch(JSON.stringify(infoLog.mock.calls[0].arguments), /guest@example\.com|Test Guest/);
});

test("enforces the same byte limit for parsed, buffered, string and streamed JSON", async (t) => {
  configure(t);
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  const large = { ...application, note: "旅".repeat(6000) };
  const raw = JSON.stringify(large);
  const bytes = Buffer.from(raw);
  for (const input of [
    { body: large }, { body: bytes }, { body: raw }, { chunks: [bytes.subarray(0, 12000), bytes.subarray(12000)] },
    { body: application, headers: { "content-length": "16385" } }
  ]) {
    assert.deepEqual(await submit(input), { status: 413, result: { ok: false, error: "body_too_large" } });
  }
  assert.equal(outbound.mock.callCount(), 0);
});

test("rejects a different JSON subtype and preserves invalid JSON handling", async (t) => {
  configure(t);
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  assert.equal((await submit({ body: application, headers: { "content-type": "application/json-seq" } })).status, 415);
  assert.equal((await submit({ chunks: [Buffer.from("{")] })).status, 400);
  assert.equal(outbound.mock.callCount(), 0);
});

test("rejects a non-Jotform upstream configuration before forwarding", async (t) => {
  configure(t, "https://example.com");
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  t.mock.method(console, "error", () => {});
  assert.deepEqual(await submit({ body: application }), { status: 503, result: { ok: false, error: "not_configured" } });
  assert.equal(outbound.mock.callCount(), 0);
});

test("upstream errors keep application content out of logs", async (t) => {
  configure(t);
  const log = t.mock.method(console, "error", () => {});
  t.mock.method(globalThis, "fetch", async () => Response.json(
    { responseCode: 400, message: "invalid email: guest@example.com" }, { status: 400 }
  ));
  assert.deepEqual(await submit({ body: application }), { status: 502, result: { ok: false, error: "upstream" } });
  assert.equal(log.mock.callCount(), 1);
  assert.doesNotMatch(JSON.stringify(log.mock.calls[0].arguments), /guest@example\.com/);
});

test("requires the consent to processing outside mainland China and never forwards it", async (t) => {
  configure(t);
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  for (const consentAbroad of [undefined, false, "true", 1, null]) {
    assert.deepEqual(await submit({ body: { ...application, consentAbroad } }),
      { status: 400, result: { ok: false, error: "consent_required", field: "consentAbroad" } }, String(consentAbroad));
  }
  assert.equal(outbound.mock.callCount(), 0);
  const okRes = await submit({ body: application });
  assert.equal(okRes.status, 200);
  assert.equal(okRes.result.ok, true);
  assert.match(okRes.result.refId, /^G2C-EA-[0-9A-F]{12}$/);
  assert.equal(okRes.result.policyVersion, "2.0");
  assert.equal(outbound.mock.callCount(), 1);
  // Mismatched or retired privacy policy versions (including retired 1.8) are explicitly rejected with 400.
  for (const staleVersion of ["1.0", "1.8"]) {
    assert.deepEqual(await submit({ body: { ...application, policyVersion: staleVersion } }), {
      status: 400,
      result: { ok: false, error: "policy_version_mismatch", field: "policyVersion", expectedPolicyVersion: "2.0" }
    });
  }
  assert.equal(outbound.mock.callCount(), 1);
  // The Jotform form has no question for the consent: only known question ids are sent.
  const sent = [...outbound.mock.calls[0].arguments[1].body.keys()];
  assert.ok(sent.every((key) => /^submission\[\d+\](\[\]|\[other\])?$/.test(key)), sent.join(","));
  assert.doesNotMatch(outbound.mock.calls[0].arguments[1].body.toString(), /consent/i);
});

test("honeypot still answers silent ok while fast autofill (<2500ms) returns explicit 429 retry without silently dropping", async (t) => {
  configure(t);
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  const { consentAbroad, ...withoutConsent } = application;
  assert.deepEqual(await submit({ body: { ...withoutConsent, website: "http://spam.example" } }), { status: 200, result: { ok: true } });
  const fast = await submit({ body: { ...application, elapsedMs: 800 } });
  assert.equal(fast.status, 429);
  assert.equal(fast.result.ok, false);
  assert.equal(fast.result.error, "too_fast_retry");
  assert.ok(fast.result.retryAfterMs >= 500 && fast.result.retryAfterMs <= 2500);
  assert.equal(outbound.mock.callCount(), 0);
});

test("the page asks for the consent, blocks without it and links the privacy policy", () => {
  const fs = require("node:fs");
  const path = require("node:path");
  const web = path.join(__dirname, "..", "web");
  const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
  const app = fs.readFileSync(path.join(web, "app.js"), "utf8");
  const form = html.slice(html.indexOf('<form id="ea-form"'), html.indexOf("</form>"));
  assert.match(form, /<input name="consentAbroad" type="checkbox" required>/);
  assert.match(form, /<a href="\/privacy" data-i18n="eaPolicy.link">/);
  assert.match(app, /consentAbroad: form\.elements\.consentAbroad\.checked/);
  assert.match(app, /if \(!data\.consentAbroad\) bad\.push\("consentAbroad"\);/);
  const w = {};
  new Function("window", fs.readFileSync(path.join(web, "i18n.js"), "utf8"))(w);
  for (const [lang, d] of Object.entries(w.G2C.T)) {
    for (const key of ["eaAbroad", "eaAbroadBad", "privacyLink"]) assert.ok(d[key] && d[key].trim(), `${lang} ${key}`);
    assert.ok(d.eaPolicy.before && d.eaPolicy.link && d.eaPolicy.after.includes("Jotform"), lang);
  }
  assert.equal(w.G2C.T.zh.eaPolicy.before + w.G2C.T.zh.eaPolicy.link + w.G2C.T.zh.eaPolicy.after,
    "提交即表示你已阅读隐私政策，你的申请会由 Jotform（美国）处理。");
  // The consent wording decided on 2026-11-26: outside mainland China, naming Hong Kong and the United States.
  assert.equal(w.G2C.T.zh.eaAbroad, "我同意传到中国大陆以外（中国香港和美国）处理。");
  assert.equal(w.G2C.T.en.eaAbroad, "I agree to my information being processed outside mainland China (Hong Kong, China and the United States).");
  assert.match(form, /data-i18n="eaAbroad">I agree to my information being processed outside mainland China \(Hong Kong, China and the United States\)\.</);
});

test("never changes the recipient by shortening or stripping characters inside an email", async (t) => {
  configure(t);
  const limit = "a".repeat(64) + "@" + ("b".repeat(60) + ".").repeat(3) + "co.ukx";
  assert.equal(limit.length, 254);
  const outbound = t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.body.get("submission[3]"), limit);
    return Response.json({ responseCode: 200 });
  });
  for (const email of [limit + "z", "gu\u0000est@example.com"]) {
    assert.deepEqual(await submit({ body: { ...application, email } }),
      { status: 422, result: { ok: false, error: "invalid", field: "email" } });
  }
  assert.equal(outbound.mock.callCount(), 0);
  assert.equal((await submit({ body: { ...application, email: " " + limit + " " } })).status, 200);
  assert.equal(outbound.mock.callCount(), 1);
});

test("rejects missing or cross-origin Host/Origin/Fetch-Metadata fail-closed with 403", async (t) => {
  configure(t);
  const outbound = t.mock.method(globalThis, "fetch", async () => Response.json({ responseCode: 200 }));
  for (const badHeaders of [
    { host: undefined },
    { origin: undefined },
    { origin: "" },
    { host: "evil.example", origin: "https://evil.example" },
    { origin: "https://evil.example" },
    { "sec-fetch-site": "cross-site" },
    { "sec-fetch-mode": "navigate" },
    { referer: "https://evil.example/early" }
  ]) {
    assert.deepEqual(
      await submit({ body: application, headers: badHeaders }),
      { status: 403, result: { ok: false, error: "origin_denied" } },
      JSON.stringify(badHeaders)
    );
  }
  assert.equal(outbound.mock.callCount(), 0);
});
