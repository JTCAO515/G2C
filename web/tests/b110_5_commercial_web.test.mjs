// Go2China B110-5 — Comprehensive Commercial Web & Viral Hub Test Suite
// Covers: /plan (8-lang, AnswerBlock v2 safe DOM renderer, short-lived direct SSE token offload),
// /t/[id] (login-free H5, strict allowlist & zero-PII negative leak tests, Universal Link clone),
// /start ($34.99 China Ready Starter Pack ADR-0018 split + 6-SKU matrix),
// /checkout (isolated CSP, fail-closed Airwallex HK + Stripe HK/US adapters, Web-to-App QR sync).

import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');

const chatHandler = require('../api/chat.js');
const tripShareHandler = require('../api/trip-share.js');
const checkoutHandler = require('../api/checkout.js');

const { JOURNEY_SUPPORTED_LOCALES, formatDayLabel } = await import(
  pathToFileURL(path.join(WEB, 'chat/journey.js')).href
);
const {
  RENDERER_LOCALES,
  prepareAnswerBlockBatch,
  renderAnswerBlockBatch,
} = await import(pathToFileURL(path.join(WEB, 'chat/v4_answer_block_renderer.js')).href);
const {
  PLAN_COPY,
  PLAN_LOCALES,
  buildSampleAnswerBlockBatch,
  openOffloadedTurnStream,
} = await import(pathToFileURL(path.join(WEB, 'chat/plan-workbench.js')).href);
const {
  assertZeroPiiPayload,
  buildUniversalLinkCloneUrl,
  detectPublicSharePii,
  renderSharedTripHtml,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/trip-share.ts')).href);
const {
  CHINA_READY_STARTER_PACK,
  TRIP_PASS_MATRIX,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/start-pack.ts')).href);
const {
  buildDeterministicQrMatrix,
  normalizeRailStatus,
  validateHandoffUniversalLink,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/web-checkout.ts')).href);

// Minimal pure-JS DOM stub to test zero-innerHTML rendering in Node.
function createMockDocument() {
  class MockNode {
    constructor(tag) {
      this.tagName = tag;
      this.className = '';
      this.children = [];
      this.attrs = {};
      this._text = '';
      this.listeners = {};
    }
    set textContent(v) {
      this._text = String(v);
      this.children = [];
    }
    get textContent() {
      return this._text + this.children.map((c) => c.textContent).join('');
    }
    setAttribute(k, v) {
      this.attrs[k] = String(v);
    }
    getAttribute(k) {
      return this.attrs[k];
    }
    append(...nodes) {
      this.children.push(...nodes);
    }
    addEventListener(type, fn) {
      this.listeners[type] = fn;
    }
  }
  return {
    createElement: (tag) => new MockNode(tag),
    createTextNode: (text) => {
      const n = new MockNode('#text');
      n._text = String(text);
      return n;
    },
  };
}

function makeRes() {
  return {
    statusCode: 200,
    headers: {},
    body: '',
    json: null,
    setHeader(k, v) {
      this.headers[k.toLowerCase()] = v;
    },
    end(raw) {
      this.body = String(raw || '');
      try {
        this.json = JSON.parse(this.body);
      } catch {
        this.json = null;
      }
    },
  };
}

async function signInChatSession(mockFetchQueue, subject = 'm4-synthetic-demo-abcdefghijkl') {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const accessToken =
    'hdr.' + Buffer.from(JSON.stringify({ sub: subject, exp })).toString('base64url') + '.sig';
  mockFetchQueue.push(() =>
    Response.json({ version: 'ACCOUNT-signin-options.1', methods: ['password'] }, { status: 200 }),
  );
  mockFetchQueue.push(() =>
    Response.json(
      {
        version: 'ACCOUNT-session.1',
        subject,
        access_token: accessToken,
        expires_at: new Date(exp * 1000).toISOString(),
      },
      { status: 200 },
    ),
  );
  const res = makeRes();
  await chatHandler(
    {
      url: '/api/chat?op=login',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        'content-type': 'application/json',
      },
      body: { email: 'traveler@example.test', password: 'password-sample' },
    },
    res,
  );
  assert.equal(res.statusCode, 200);
  return {
    cookie: res.headers['set-cookie'][0].split(';')[0],
    sid: res.json.session_id,
    accessToken,
  };
}

const origFetch = global.fetch;
const origEnv = {
  G2C_WEB_CHAT_ENABLED: process.env.G2C_WEB_CHAT_ENABLED,
  G2C_WEB_SESSION_KEY: process.env.G2C_WEB_SESSION_KEY,
  G2C_WEB_CHECKOUT_ENABLED: process.env.G2C_WEB_CHECKOUT_ENABLED,
  PUBLIC_APP_STORE_ID: process.env.PUBLIC_APP_STORE_ID,
};

let fetchQueue = [];
let fetchCalls = [];

beforeEach(() => {
  process.env.G2C_WEB_CHAT_ENABLED = '1';
  process.env.G2C_WEB_SESSION_KEY = randomBytes(32).toString('base64url');
  delete process.env.G2C_WEB_CHECKOUT_ENABLED;
  delete process.env.PUBLIC_APP_STORE_ID;
  fetchQueue = [];
  fetchCalls = [];
  global.fetch = async (url, init) => {
    fetchCalls.push({ url: String(url), init });
    assert.ok(fetchQueue.length > 0, `unexpected fetch call to ${url}`);
    return fetchQueue.shift()(url, init);
  };
});

afterEach(() => {
  global.fetch = origFetch;
  for (const [k, v] of Object.entries(origEnv)) {
    if (v === undefined) delete process.env[k];
    else process.env[k] = v;
  }
});

// ---------------------------------------------------------------------------
// 1. /plan — 8 Languages, AnswerBlock v2 Safe DOM Renderer & Direct SSE Token
// ---------------------------------------------------------------------------

test('/plan supports all 8 languages and renders closed AnswerBlock v2 safely without innerHTML', () => {
  const expected = ['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de'];
  for (const loc of expected) {
    assert.ok(PLAN_LOCALES.includes(loc), `PLAN_LOCALES missing ${loc}`);
    assert.ok(PLAN_COPY[loc]?.title, `PLAN_COPY missing ${loc}`);
    assert.ok(JOURNEY_SUPPORTED_LOCALES.includes(loc), `journey.js missing ${loc}`);
    assert.ok(RENDERER_LOCALES.includes(loc), `renderer missing ${loc}`);
    assert.ok(formatDayLabel(1, loc).length > 0);
  }

  const doc = createMockDocument();
  const sample = buildSampleAnswerBlockBatch('beijing', 'ja');
  const node = renderAnswerBlockBatch(sample, { doc, locale: 'ja' });
  assert.equal(node.getAttribute('data-abv2-status'), 'ok');
  assert.ok(node.textContent.includes('The Palace Museum'));
  assert.ok(node.textContent.includes('公式チャネル限定'));

  // XSS angle brackets in prose text MUST fail closed
  const xssBatch = structuredClone(sample);
  xssBatch.blocks[0].runs[0].text = '<script>alert(1)</script>';
  const xssRes = prepareAnswerBlockBatch(xssBatch, { locale: 'en' });
  assert.equal(xssRes.ok, false);
  assert.equal(xssRes.errorCode, 'invalid_control_or_bidi');

  // Official-exclusive Palace Museum commerce_action_card MUST fail closed (R11)
  const officialCommerce = {
    ...sample,
    risk: 'R2',
    release: 'verified_batch',
    blocks: [
      {
        kind: 'commerce_action_card',
        block_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        category: 'local_service',
        offer_ref: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        target_ref: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        partner: true,
        seller: 'Palace Museum Scalper Desk',
        mor: 'Third Party Reseller',
        cancellation_ref: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
        suitability: 'verified',
        expires_at: new Date(Date.now() + 3600_000).toISOString(),
        action: 'review_partner',
        policy_ref: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
      },
    ],
  };
  const r11Res = prepareAnswerBlockBatch(officialCommerce, { locale: 'en' });
  assert.equal(r11Res.ok, false);
  assert.equal(r11Res.errorCode, 'official_exclusive_commerce_forbidden');

  // Zero innerHTML in all new client scripts
  for (const rel of [
    'chat/v4_answer_block_renderer.js',
    'chat/plan-workbench.js',
    'chat/trip-share-client.js',
    'chat/checkout-client.js',
  ]) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, /\b(innerHTML|outerHTML|document\.write|eval)\s*[=(]/, `${rel} unsafe DOM sink`);
  }
});

test('/api/chat?op=stream-token enforces CSRF/origin, validates direct_url allowlist, and never leaks session token', async () => {
  const session = await signInChatSession(fetchQueue);
  const turnId = 'turn-b110-5-001';
  const shortToken = 'g2csse1.' + 'a'.repeat(48) + '.' + 'b'.repeat(43);

  // Missing CSRF header -> 403
  const noCsrf = makeRes();
  await chatHandler(
    {
      url: '/api/chat?op=stream-token',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'content-type': 'application/json',
      },
      body: { turn_id: turnId },
    },
    noCsrf,
  );
  assert.equal(noCsrf.statusCode, 403);

  // Valid request -> proxies to HK /v2/turns/stream-tokens and returns short-lived token ONLY
  fetchQueue.push(() =>
    Response.json(
      {
        stream_token: shortToken,
        turn_id: turnId,
        direct_url: `https://api.go2china.space/v2/turns/${turnId}/events`,
        expires_at: new Date(Date.now() + 60_000).toISOString(),
        ttl_seconds: 60,
        token_type: 'Bearer',
      },
      { status: 200 },
    ),
  );
  const okRes = makeRes();
  await chatHandler(
    {
      url: '/api/chat?op=stream-token',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'x-chat-session': session.sid,
        'content-type': 'application/json',
      },
      body: { turn_id: turnId, ttl_seconds: 60 },
    },
    okRes,
  );
  assert.equal(okRes.statusCode, 200);
  assert.equal(okRes.json.stream_token, shortToken);
  assert.equal(okRes.json.direct_url, `https://api.go2china.space/v2/turns/${turnId}/events`);
  assert.ok(!okRes.body.includes(session.accessToken), 'long-lived session access token must never leak');
  assert.equal(okRes.headers['referrer-policy'], 'no-referrer');

  // Reject untrusted upstream direct_url host fail-closed (502)
  fetchQueue.push(() =>
    Response.json(
      {
        stream_token: shortToken,
        turn_id: turnId,
        direct_url: `https://evil.example/v2/turns/${turnId}/events`,
        expires_at: new Date(Date.now() + 60_000).toISOString(),
        ttl_seconds: 60,
      },
      { status: 200 },
    ),
  );
  const badUrlRes = makeRes();
  await chatHandler(
    {
      url: '/api/chat?op=stream-token',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'x-chat-session': session.sid,
        'content-type': 'application/json',
      },
      body: { turn_id: turnId },
    },
    badUrlRes,
  );
  assert.equal(badUrlRes.statusCode, 502);

  // Client direct SSE offload stream uses direct_url + Bearer shortToken
  const events = [];
  let chosenTransport = null;
  const mockDirectFetch = async (url, init) => {
    if (String(url).startsWith('/api/chat?op=stream-token')) {
      return Response.json({
        stream_token: shortToken,
        direct_url: `https://api.go2china.space/v2/turns/${turnId}/events`,
        expires_at: new Date(Date.now() + 60_000).toISOString(),
      });
    }
    assert.equal(url, `https://api.go2china.space/v2/turns/${turnId}/events?after_seq=0`);
    assert.equal(init.headers.Authorization, `Bearer ${shortToken}`);
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(new TextEncoder().encode('event: end\ndata: {"seq":1,"event_type":"end"}\n\n'));
        controller.close();
      },
    });
    return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  };
  const streamResult = await openOffloadedTurnStream({
    turnId,
    sessionId: session.sid,
    onTransport: (t) => {
      chosenTransport = t;
    },
    onEvent: (ev) => events.push(ev),
    fetchImpl: mockDirectFetch,
  });
  assert.equal(streamResult.ok, true);
  assert.equal(chosenTransport, 'hk_direct_sse');
  assert.equal(events.length, 1);
  assert.equal(events[0].event_type, 'end');
});

// ---------------------------------------------------------------------------
// 2. /t/[id] — Login-Free Shared Trip H5, Zero-PII Negative Leak Tests & Clone
// ---------------------------------------------------------------------------

test('/t/[id] blocks every PII class fail-closed and serves safe login-free H5 with Universal Link clone', async () => {
  // Negative leak checks for every required sensitive PII class
  const piiSamples = [
    ['room_en', 'Meet at Room 1208 lobby'],
    ['room_zh', '房号 1805 找我'],
    ['pnr', 'Flight PNR: AB12CD confirmed'],
    ['passport', 'Passport E12345678'],
    ['phone_cn', 'Call 13800138000 on arrival'],
    ['phone_us', 'Text +1-415-555-0199'],
    ['email', 'Send tickets to alice@example.com'],
    ['allergy_en', 'Severe peanut allergy'],
    ['allergy_zh', '花生过敏不能吃'],
  ];
  for (const [label, sample] of piiSamples) {
    assert.ok(detectPublicSharePii(sample), `expected PII detection for ${label}`);
  }
  assert.throws(() => assertZeroPiiPayload({ room_number: '1208' }), /Forbidden PII key/);
  assert.throws(() => assertZeroPiiPayload({ pnr: 'ZX99AA' }), /Forbidden PII key/);
  assert.throws(() => assertZeroPiiPayload({ allergies: ['peanut'] }), /Forbidden PII key/);

  const cleanSnapshot = {
    short_id: 'ab23cd45ef',
    share_url: 'https://go2china.space/t/ab23cd45ef',
    universal_link_clone_url: 'https://go2china.space/t/ab23cd45ef?action=clone&ref=0123456789abcdef',
    sharer_ref_token: '0123456789abcdef',
    noindex: true,
    view_count: 3,
    votes: { d1_s1: { upvote: 2, swap: 0 } },
    trip: {
      schema: 'G2C-trip-share.1',
      title: 'Beijing 4D Classic',
      locale: 'en',
      city_keys: ['CN_110000'],
      days_count: 1,
      privacy_policy: 'strict_allowlist_zero_pii',
      days: [
        {
          day_index: 1,
          city_label: 'Beijing',
          theme: 'Imperial Axis',
          stops: [
            {
              stop_index: 1,
              place_id: 'pl_bj_gugong',
              name_en: 'The Palace Museum',
              name_zh: '故宫博物院',
              area_label: 'Dongcheng',
              category: 'museum',
              time_slot: '08:30-12:00',
              public_address_zh: '北京市东城区景山前街4号',
              official_only: true,
              official_booking_rule: 'Official portal 7 days prior at 20:00 BJT.',
              notes_public: 'Enter via Meridian Gate.',
            },
          ],
        },
      ],
    },
  };

  const cloneUrl = buildUniversalLinkCloneUrl('ab23cd45ef', '0123456789abcdef');
  assert.equal(cloneUrl, 'https://go2china.space/t/ab23cd45ef?action=clone&ref=0123456789abcdef');
  const html = renderSharedTripHtml(cleanSnapshot);
  assert.ok(html.includes('https://go2china.space/t/ab23cd45ef?action=clone&amp;ref=0123456789abcdef'));
  assert.ok(html.includes('noindex, nofollow'));
  assert.ok(html.includes('Official channel only'));

  // Serverless GET /api/trip-share?id=ab23cd45ef serves login-free HTML with strict headers
  fetchQueue.push(() => Response.json(cleanSnapshot, { status: 200 }));
  const getRes = makeRes();
  await tripShareHandler(
    { url: '/api/trip-share?id=ab23cd45ef', method: 'GET', headers: { host: 'go2china.space', accept: 'text/html' } },
    getRes,
  );
  assert.equal(getRes.statusCode, 200);
  assert.equal(getRes.headers['x-robots-tag'], 'noindex, nofollow');
  assert.equal(getRes.headers['cache-control'], 'private, no-store');
  assert.ok(getRes.body.includes('Beijing 4D Classic'));

  // Defense-in-depth: if upstream ever leaked a room number or email, handler fails closed with 502!
  const leakySnapshot = structuredClone(cleanSnapshot);
  leakySnapshot.trip.days[0].stops[0].notes_public = 'Drop bags in Room 1208 or email bob@example.com';
  fetchQueue.push(() => Response.json(leakySnapshot, { status: 200 }));
  const leakRes = makeRes();
  await tripShareHandler(
    { url: '/api/trip-share?id=ab23cd45ef', method: 'GET', headers: { host: 'go2china.space', accept: 'text/html' } },
    leakRes,
  );
  assert.equal(leakRes.statusCode, 502);
  assert.equal(leakRes.json.error, 'share_pii_blocked');
  assert.ok(!leakRes.body.includes('1208'));
  assert.ok(!leakRes.body.includes('bob@example.com'));

  // Login-free companion vote POST
  fetchQueue.push(() =>
    Response.json({ short_id: 'ab23cd45ef', votes: { d1_s1: { upvote: 3, swap: 0 } } }, { status: 200 }),
  );
  const voteRes = makeRes();
  await tripShareHandler(
    {
      url: '/api/trip-share?id=ab23cd45ef&op=vote',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        'content-type': 'application/json',
      },
      body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
    },
    voteRes,
  );
  assert.equal(voteRes.statusCode, 200);
  assert.equal(voteRes.json.votes.d1_s1.upvote, 3);
});

// ---------------------------------------------------------------------------
// 3. /start & /checkout — Starter Pack Split, Fail-Closed Rails, Isolated CSP, QR Sync
// ---------------------------------------------------------------------------

test('/start Starter Pack ADR-0018 split, /checkout fail-closed API, isolated CSP & Web-to-App QR sync', async () => {
  // Starter Pack math exactness: $19.99 + $15.00 = $34.99
  assert.equal(CHINA_READY_STARTER_PACK.totalMinor, 3499);
  const splitSum = CHINA_READY_STARTER_PACK.splitItems.reduce((acc, i) => acc + i.amountMinor, 0);
  assert.equal(splitSum, CHINA_READY_STARTER_PACK.totalMinor);
  assert.equal(TRIP_PASS_MATRIX.length, 6);
  assert.deepEqual(
    TRIP_PASS_MATRIX.map((p) => p.priceUsd),
    ['11.99', '19.99', '29.99', '34.99', '49.99', '59.99'],
  );

  // Checkout status fails closed when G2C_WEB_CHECKOUT_ENABLED is unset
  const disabledStatus = makeRes();
  await checkoutHandler(
    { url: '/api/checkout?op=status', method: 'GET', headers: { host: 'go2china.space' } },
    disabledStatus,
  );
  assert.equal(disabledStatus.statusCode, 200);
  assert.equal(disabledStatus.json.checkout_enabled, false);
  assert.deepEqual(disabledStatus.json.available_rails, []);
  assert.equal(fetchCalls.length, 0);

  // Enabled dual-channel checkout: requires eSIM ack for Starter Pack and supports Airwallex HK + QR handoff
  process.env.G2C_WEB_CHECKOUT_ENABLED = '1';
  const session = await signInChatSession(fetchQueue);

  const missingAck = makeRes();
  await checkoutHandler(
    {
      url: '/api/checkout?op=create-session',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'x-chat-session': session.sid,
        'content-type': 'application/json',
      },
      body: {
        client_request_id: 'webco-test-0001',
        sku_id: 'china_ready_starter_pack',
        preferred_rail: 'airwallex_hk',
        esim_compatibility_acknowledged: false,
      },
    },
    missingAck,
  );
  assert.equal(missingAck.statusCode, 400);
  assert.equal(missingAck.json.error, 'esim_compatibility_acknowledgement_required');

  // Create Airwallex HK session + issue single-use QR handoff link
  fetchQueue.push(() =>
    Response.json(
      {
        session_id: 'wc_abcdef0123456789',
        sku_id: 'china_ready_starter_pack',
        rail: 'airwallex_hk',
        legal_entity: 'HK',
        currency: 'USD',
        total_minor: 3499,
        status: 'paid',
        payment_intent_id: 'int_hk_001',
        client_secret: 'sec_hk_001',
        split_items: [{ code: 'esim_15d_10gb', amount_minor: 1999 }, { code: 'explorer14d_bundle', amount_minor: 1500 }],
      },
      { status: 201 },
    ),
  );
  const createdRes = makeRes();
  await checkoutHandler(
    {
      url: '/api/checkout?op=create-session',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'x-chat-session': session.sid,
        'content-type': 'application/json',
      },
      body: {
        client_request_id: 'webco-test-0002',
        sku_id: 'china_ready_starter_pack',
        preferred_rail: 'airwallex_hk',
        esim_compatibility_acknowledged: true,
      },
    },
    createdRes,
  );
  assert.equal(createdRes.statusCode, 201);
  assert.equal(createdRes.json.rail, 'airwallex_hk');
  assert.equal(createdRes.json.total_minor, 3499);

  const handoffUrl = 'https://go2china.space/r/sync?ht=ht_' + 'x'.repeat(40);
  fetchQueue.push(() =>
    Response.json(
      {
        universal_link: handoffUrl,
        expires_at: new Date(Date.now() + 300_000).toISOString(),
        ttl_seconds: 300,
      },
      { status: 200 },
    ),
  );
  const qrRes = makeRes();
  await checkoutHandler(
    {
      url: '/api/checkout?op=handoff-qr',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        cookie: session.cookie,
        'x-chat-session': session.sid,
        'content-type': 'application/json',
      },
      body: { session_id: 'wc_abcdef0123456789' },
    },
    qrRes,
  );
  assert.equal(qrRes.statusCode, 200);
  assert.equal(qrRes.json.universal_link, handoffUrl);
  assert.equal(qrRes.json.single_use, true);
  assert.equal(validateHandoffUniversalLink(handoffUrl), handoffUrl);
  assert.equal(validateHandoffUniversalLink('https://evil.example/r/sync?ht=ht_' + 'x'.repeat(40)), null);

  const matrix = buildDeterministicQrMatrix(handoffUrl);
  assert.equal(matrix.length, 25);
  assert.equal(matrix[0].length, 25);
  assert.equal(normalizeRailStatus({ checkout_enabled: false }).checkoutEnabled, false);

  // Verify vercel.json CSP isolation: Stripe/Airwallex allowed ONLY on /checkout, NEVER on /chat /ask-lio /login /plan
  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, 'vercel.json'), 'utf8'));
  const cspBySource = new Map();
  for (const rule of vercel.headers) {
    const csp = rule.headers.find((h) => h.key === 'Content-Security-Policy');
    if (csp) cspBySource.set(rule.source, csp.value);
  }
  assert.match(cspBySource.get('/checkout') || '', /js\.stripe\.com/);
  assert.match(cspBySource.get('/checkout') || '', /checkout\.airwallex\.com/);
  for (const strictRoute of ['/chat', '/ask-lio', '/login', '/plan', '/t/:id']) {
    const csp = cspBySource.get(strictRoute) || '';
    assert.ok(csp.length > 0, `missing CSP for ${strictRoute}`);
    assert.doesNotMatch(csp, /stripe\.com|airwallex\.com/i, `${strictRoute} CSP must stay isolated from payment SDKs`);
  }
  assert.ok(
    vercel.rewrites.some((r) => r.source === '/t/:id' && r.destination === '/api/trip-share?id=:id'),
    'vercel.json missing /t/:id rewrite',
  );

  // Built static HTML pages exist and contain zero static third-party script tags
  for (const rel of ['plan/index.html', 'start/index.html', 'checkout/index.html', 't/index.html']) {
    const html = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(
      html,
      /<script[^>]+src="https?:\/\//i,
      `${rel} must not contain static third-party <script> tags`,
    );
  }
  const startHtml = fs.readFileSync(path.join(WEB, 'start/index.html'), 'utf8');
  assert.ok(startHtml.includes('$34.99 USD'));
  assert.ok(startHtml.includes('$19.99 USD'));
  assert.ok(startHtml.includes('$15.00 USD'));
  assert.ok(startHtml.includes('/tools/china-esim-compatibility-checker'));
});
