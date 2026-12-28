// Comprehensive zero-network hardening test suite for Issue #2969 (with merged #3048 & #3049):
// 1. Formal HK account login options, register/link/reset/unavailable states & strict demo separation
// 2. CSRF protection matrix (Origin, Host, Fetch Metadata, Referer, X-Chat-Session, OAuth state, _form.js)
// 3. Expired session (401 / auth-revocation 403 / 409 stale) cleanup, SSE stop & same-account draft recovery
// 4. A -> B account switching & logout full isolation (memory, Focus Bar, Journey, storage, cookies, drafts)
// 5. Uncertain send recovery by original message_id/action_id & server-receipt-authoritative confirmation
// 6. Web account deletion entry (#3049) end-to-end relay + UI controller (cancel, switch guard, reconcile, honest progress)
//
// Run: cd web && npm test

import assert from 'node:assert/strict';
import { createHash, randomBytes } from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  CLEANUP_COPY,
  DELETE_CONFIRMATION_LITERAL,
  createAccountCleanupController,
  describeCleanupProgress,
} from '../chat/account-cleanup.js';
import { createJourney } from '../chat/journey.js';
import { linkStorage, mountProviders, tripStarter } from '../chat/providers.js';
import { permitsText } from '../chat/public-display.js';
import {
  ACTIVE_SESSION_KEY,
  DraftRecoveryVault,
  isAuthRevocationError,
  purgeAccountStorage,
  validateMessageReceipt,
} from '../chat/session-isolation.js';
import { ViewGenerationController } from '../chat/v4_focus_bar.js';
import { ActionReconciler, V4SseClient } from '../chat/v4_sse_client.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_DIR = path.resolve(__dirname, '..');
const REPO_ROOT = path.resolve(WEB_DIR, '..');
const require = createRequire(import.meta.url);
const chatApiHandler = require('../api/chat.js');
const earlyAccessHandler = require('../api/early-access.js');

const SITE = 'https://go2china.space';
const HK = 'https://api-beta.go2china.space';

// ---------------------------------------------------------------------------
// Zero-dependency Fake DOM + Memory Storage + API Test Harness
// ---------------------------------------------------------------------------

class FakeNode {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.className = '';
    this.id = '';
    this.hidden = false;
    this.open = false;
    this.disabled = false;
    this.checked = false;
    this.type = '';
    this.value = '';
    this.href = '';
    this.placeholder = '';
    this.autocomplete = '';
    this.dataset = {};
    this._text = '';
    this.children = [];
    this.attributes = new Map();
    this._listeners = new Map();
  }

  get textContent() {
    if (!this.children.length) return this._text;
    return this.children.map((c) => c.textContent).join(' ');
  }

  set textContent(v) {
    this.children = [];
    this._text = v == null ? '' : String(v);
  }

  append(...nodes) {
    for (const n of nodes) {
      if (!n) continue;
      if (n.tagName === '#FRAGMENT') {
        this.children.push(...n.children);
        n.children = [];
      } else {
        this.children.push(n);
      }
    }
  }

  replaceChildren(...nodes) {
    this.children = [];
    this._text = '';
    this.append(...nodes);
  }

  setAttribute(k, v) {
    this.attributes.set(k, String(v));
  }

  getAttribute(k) {
    return this.attributes.has(k) ? this.attributes.get(k) : null;
  }

  addEventListener(type, fn) {
    if (!this._listeners.has(type)) this._listeners.set(type, new Set());
    this._listeners.get(type).add(fn);
  }

  removeEventListener(type, fn) {
    this._listeners.get(type)?.delete(fn);
  }

  dispatchEvent(ev) {
    for (const fn of this._listeners.get(ev.type) || []) fn(ev);
  }

  click() {
    if (!this.disabled) this.dispatchEvent({ type: 'click', target: this });
  }

  showModal() {
    this.open = true;
    this.hidden = false;
  }

  close() {
    this.open = false;
  }

  findById(id) {
    if (this.id === id) return this;
    for (const child of this.children) {
      if (typeof child.findById === 'function') {
        const hit = child.findById(id);
        if (hit) return hit;
      }
    }
    return null;
  }

  findAll(predicate) {
    const out = [];
    const walk = (node) => {
      if (predicate(node)) out.push(node);
      for (const child of node.children || []) walk(child);
    };
    walk(this);
    return out;
  }
}

function createFakeDoc() {
  return {
    createElement: (tag) => new FakeNode(tag),
    createDocumentFragment: () => new FakeNode('#fragment'),
    createTextNode: (text) => {
      const n = new FakeNode('#text');
      n.textContent = text;
      return n;
    },
  };
}

function createMemoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    get length() {
      return map.size;
    },
    key(idx) {
      return [...map.keys()][idx] ?? null;
    },
    getItem(k) {
      return map.has(k) ? map.get(k) : null;
    },
    setItem(k, v) {
      map.set(k, String(v));
    },
    removeItem(k) {
      map.delete(k);
    },
    keys() {
      return [...map.keys()];
    },
  };
}

function makeFormalGrant(subject, { version = 'ACCOUNT-session.1', ttlSec = 3600 } = {}) {
  const exp = Math.floor(Date.now() / 1000) + ttlSec;
  const token = 'hdr.' + Buffer.from(JSON.stringify({ sub: subject, exp })).toString('base64url') + '.sig';
  return {
    version,
    subject,
    access_token: token,
    expires_at: new Date(exp * 1000).toISOString(),
  };
}

function withChatApiHarness(fn) {
  return async () => {
    const origFetch = globalThis.fetch;
    const savedEnv = Object.fromEntries(
      [
        'G2C_WEB_CHAT_ENABLED',
        'G2C_WEB_SESSION_KEY',
        'G2C_WEB_GOOGLE_CLIENT_ID',
        'G2C_WEB_APPLE_CLIENT_ID',
        'VERCEL_ENV',
        'VERCEL_URL',
      ].map((k) => [k, process.env[k]]),
    );
    process.env.G2C_WEB_CHAT_ENABLED = '1';
    process.env.G2C_WEB_SESSION_KEY = randomBytes(32).toString('base64url');
    process.env.G2C_WEB_GOOGLE_CLIENT_ID = 'web-google.apps.googleusercontent.com';
    process.env.G2C_WEB_APPLE_CLIENT_ID = 'space.go2china.web';
    delete process.env.VERCEL_ENV;
    delete process.env.VERCEL_URL;

    const queue = [];
    const calls = [];
    globalThis.fetch = async (url, init) => {
      calls.push({ url, init });
      assert.ok(queue.length > 0, `unexpected upstream call to ${url}`);
      return queue.shift()(url, init);
    };

    const reply = (data, status = 200, headers = {}) => {
      queue.push(() => Response.json(data, { status, headers }));
    };

    const callApi = async (
      op,
      {
        method = 'GET',
        query = '',
        value,
        cookie = '',
        sid,
        headers = {},
        host = 'go2china.space',
        origin = SITE,
        omitOrigin = false,
      } = {},
    ) => {
      const reqHeaders = {
        host,
        ...(omitOrigin ? {} : { origin }),
        ...(cookie ? { cookie } : {}),
        'content-type': 'application/json',
        ...(sid !== undefined ? { 'x-chat-session': sid } : {}),
        ...headers,
      };
      const req = {
        url: '/api/chat?op=' + op + query,
        method,
        headers: reqHeaders,
        body: value,
      };
      const res = {
        statusCode: 200,
        headers: {},
        setHeader(k, v) {
          this.headers[k.toLowerCase()] = v;
        },
        end(raw) {
          this.raw = raw;
          this.json = raw ? JSON.parse(raw) : null;
        },
      };
      await chatApiHandler(req, res);
      return res;
    };

    const extractCookies = (setCookieHeader) => {
      const arr = Array.isArray(setCookieHeader)
        ? setCookieHeader
        : setCookieHeader
          ? [setCookieHeader]
          : [];
      const map = new Map();
      for (const item of arr) {
        const pair = item.split(';')[0];
        const eq = pair.indexOf('=');
        if (eq > 0) map.set(pair.slice(0, eq), { pair, full: item });
      }
      return map;
    };

    const signInFormal = async (subject, email = 'traveler@example.test') => {
      const grant = makeFormalGrant(subject);
      reply({ version: 'ACCOUNT-signin-options.1', methods: ['apple', 'google', 'email', 'password'] });
      reply(grant);
      const res = await callApi('login', {
        method: 'POST',
        value: { email, password: 'correct-horse-battery' },
      });
      assert.equal(res.statusCode, 200);
      const cookies = extractCookies(res.headers['set-cookie']);
      return {
        res,
        grant,
        cookie: cookies.get('__Host-g2c-chat').pair,
        sid: res.json.session_id,
        accountTag: res.headers['x-chat-account-tag'],
        cookies,
      };
    };

    try {
      await fn({ reply, calls, callApi, extractCookies, signInFormal, queue });
      assert.equal(queue.length, 0, 'every queued mock upstream response should be consumed');
    } finally {
      globalThis.fetch = origFetch;
      for (const [k, v] of Object.entries(savedEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
      }
    }
  };
}

// ===========================================================================
// 1. Formal HK Account Login Options, Unavailable States, Demo Separation & #3048
// ===========================================================================

test(
  'Formal HK login options honor Apple/Google/Email/Password gating, reject demo/invite sessions, and keep ADR-0011 aligned (#3048)',
  withChatApiHarness(async ({ reply, calls, callApi }) => {
    // 1a) Full formal options (Apple + Google + Email + Password)
    reply({ version: 'ACCOUNT-signin-options.1', methods: ['apple', 'google', 'email', 'password'] });
    const full = await callApi('options');
    assert.equal(full.statusCode, 200);
    assert.deepEqual(full.json.methods, ['apple', 'google', 'email', 'password']);
    assert.deepEqual(full.json.providers, {
      apple: { client_id: 'space.go2china.web' },
      google: { client_id: 'web-google.apps.googleusercontent.com' },
    });

    // 1b) Partial availability: remove Apple web client -> only Google + Email/Password advertised
    delete process.env.G2C_WEB_APPLE_CLIENT_ID;
    reply({ version: 'ACCOUNT-signin-options.1', methods: ['apple', 'google', 'email', 'password'] });
    const partial = await callApi('options');
    assert.deepEqual(partial.json.methods, ['google', 'email', 'password']);
    assert.equal(partial.json.providers.apple, undefined);

    // Direct API call to unconfigured Apple nonce is blocked with 403 signin_method_unavailable
    reply({ version: 'ACCOUNT-signin-options.1', methods: ['apple', 'google', 'email', 'password'] });
    const blockedApple = await callApi('nonce', { method: 'POST', value: { method: 'apple' } });
    assert.equal(blockedApple.statusCode, 403);
    assert.equal(blockedApple.json.error, 'signin_method_unavailable');

    // 1c) Strict separation from demo/invite sessions
    const inviteOp = await callApi('invite', { method: 'POST', value: { code: 'DEMO' } });
    assert.equal(inviteOp.statusCode, 404);

    reply({ version: 'ACCOUNT-signin-options.1', methods: ['password'] });
    reply(makeFormalGrant('m4-synthetic-demo-invite123456', { version: 'DEMO-invite-session.2' }));
    const demoGrantRes = await callApi('login', {
      method: 'POST',
      value: { email: 'demo@example.test', password: 'password123' },
    });
    assert.equal(demoGrantRes.statusCode, 502);
    assert.equal(demoGrantRes.json.error, 'invalid_account_grant');
    assert.equal(demoGrantRes.headers['set-cookie'], undefined);

    // 1d) Email challenge rejects malformed language or empty email before reaching upstream
    const beforeCalls = calls.length;
    reply({ version: 'ACCOUNT-signin-options.1', methods: ['email', 'password'] });
    const badLang = await callApi('challenge', {
      method: 'POST',
      value: { email: 'user@example.test', language: 'en; DROP TABLE' },
    });
    assert.equal(badLang.statusCode, 400);
    assert.equal(calls.length, beforeCalls + 1); // only options was checked, never posted challenge

    // 1e) providers.js UI mount: clearly renders available buttons, unavailable notice, link handoff & cleanup cancel
    const doc = createFakeDoc();
    const root = doc.createElement('div');
    const infoEl = doc.createElement('p');
    infoEl.hidden = true;
    const store = createMemoryStorage({
      [linkStorage]: JSON.stringify({
        challenge_id: 'c'.repeat(28),
        expires_at: new Date(Date.now() + 60_000).toISOString(),
      }),
    });
    const linked = [];
    const cleanup = mountProviders({
      root,
      doc,
      infoEl,
      storage: store,
      search: '?trip=hangzhou',
      methods: ['google', 'password'],
      providers: { google: { client_id: 'web-google.apps.googleusercontent.com' } },
      locale: () => 'zh',
      onLink: (ch) => linked.push(ch),
    });
    assert.equal(typeof cleanup, 'function');
    assert.equal(root.children.length, 1);
    assert.equal(root.children[0].href, '/chat/provider-login?method=google&lang=zh&trip=hangzhou');
    assert.equal(infoEl.hidden, false);
    assert.match(infoEl.textContent, /暂未开放 Apple 登录/);
    // Cancel before microtask runs -> stale onLink must NOT fire after unmount/reset
    cleanup();
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(linked.length, 0);
    assert.equal(store.getItem(linkStorage), null);
    assert.equal(tripStarter('?trip=chengdu'), 'chengdu');
    assert.equal(tripStarter('?trip=invalid'), null);

    // 1f) Demo homepage never touches formal login/send endpoints; ADR-0011 (#3048) reflects approved web sign-in
    const interactiveSrc = fs.readFileSync(path.join(WEB_DIR, 'src/scripts/v2-interactive.ts'), 'utf8');
    assert.doesNotMatch(interactiveSrc, /\/api\/chat\?op=(login|send|provider|nonce|setup|cleanup-)/);
    const adr11 = fs.readFileSync(path.join(REPO_ROOT, 'docs/adr/0011-formal-sign-in.md'), 'utf8');
    assert.doesNotMatch(adr11, /不做网页登录（因此不需要 Apple Service ID）/);
    assert.match(adr11, /G2C_WEB_APPLE_CLIENT_ID/);
    assert.match(adr11, /G2C_WEB_GOOGLE_CLIENT_ID/);
    assert.match(adr11, /#3048/);
    assert.match(adr11, /#3049/);
  }),
);

// ===========================================================================
// 2. Comprehensive CSRF Protection Matrix (Reject & Allow)
// ===========================================================================

test(
  'CSRF protection blocks cross-origin, navigation, form-encoded, forged-referer, missing-session, and state-mismatch attacks while permitting valid same-origin calls',
  withChatApiHarness(async ({ reply, calls, callApi, signInFormal }) => {
    const a = await signInFormal('m4-synthetic-demo-csrfuser0001');
    const callsAfterSignIn = calls.length;

    // 2a) Reject forged Host, missing/wrong Origin, Fetch Metadata (cross-site/same-site/navigate/no-cors/document), bad Referer
    const forbiddenRequests = [
      { host: 'evil.example', headers: {} },
      { origin: 'https://evil.example', headers: {} },
      { origin: 'http://go2china.space', headers: {} },
      { omitOrigin: true, headers: {} },
      { headers: { 'sec-fetch-site': 'cross-site' } },
      { headers: { 'sec-fetch-site': 'same-site' } },
      { headers: { 'sec-fetch-mode': 'navigate' } },
      { headers: { 'sec-fetch-mode': 'no-cors' } },
      { headers: { 'sec-fetch-dest': 'document' } },
      { headers: { 'sec-fetch-dest': 'iframe' } },
      { headers: { referer: 'https://evil.example/csrf-poc' } },
      { headers: { referer: 'not-a-valid-url' } },
    ];
    for (const bad of forbiddenRequests) {
      const r = await callApi('logout', {
        ...a,
        method: 'POST',
        value: {},
        ...bad,
      });
      assert.equal(r.statusCode, 403, `expected 403 for ${JSON.stringify(bad)}`);
      assert.equal(r.json.error, 'origin_denied');
    }

    // 2b) Classic HTML <form> content-type CSRF rejected with 415 unsupported_media_type
    for (const ct of ['application/x-www-form-urlencoded', 'text/plain', 'multipart/form-data']) {
      const r = await callApi('logout', {
        ...a,
        method: 'POST',
        value: '{}',
        headers: { 'content-type': ct },
      });
      assert.equal(r.statusCode, 415);
      assert.equal(r.json.error, 'unsupported_media_type');
    }

    // 2c) Authenticated mutation/read without X-Chat-Session synchronizer token -> 403 csrf_required
    for (const [op, method, value] of [
      ['send', 'POST', Buffer.from('{}')],
      ['logout', 'POST', {}],
      ['cleanup-prepare', 'POST', { action_id: 'web-del-csrf-check1' }],
      ['timeline', 'GET', undefined],
    ]) {
      const r = await callApi(op, {
        method,
        cookie: a.cookie,
        sid: undefined,
        value,
        headers: op === 'send' ? { 'content-type': 'application/octet-stream' } : {},
      });
      assert.equal(r.statusCode, 403, `expected 403 csrf_required on ${op}`);
      assert.equal(r.json.error, 'csrf_required');
    }

    // Zero upstream calls leaked across every rejected CSRF attempt!
    assert.equal(calls.length, callsAfterSignIn);

    // 2c-bis) GET with empty Origin: "" is also rejected fail-closed with 403 origin_denied (P2-3)
    const emptyOriginGet = await callApi('timeline', { ...a, origin: '' });
    assert.equal(emptyOriginGet.statusCode, 403);
    assert.equal(emptyOriginGet.json.error, 'origin_denied');
    assert.equal(calls.length, callsAfterSignIn);

    // 2d) Legitimate same-origin request with full Fetch Metadata + matching Referer + X-Chat-Session succeeds
    reply({ version: 'LIO-timeline.4', conversation_id: null, next_before: null, messages: [] });
    const ok = await callApi('timeline', {
      ...a,
      headers: {
        'sec-fetch-site': 'same-origin',
        'sec-fetch-mode': 'cors',
        'sec-fetch-dest': 'empty',
        referer: 'https://go2china.space/chat',
      },
    });
    assert.equal(ok.statusCode, 200);

    // 2e) Preview environment allows exact VERCEL_URL host while rejecting others
    process.env.VERCEL_ENV = 'preview';
    process.env.VERCEL_URL = 'go2china-preview-abc.vercel.app';
    reply({ version: 'LIO-timeline.4', conversation_id: null, next_before: null, messages: [] });
    const okPreview = await callApi('timeline', {
      ...a,
      host: 'go2china-preview-abc.vercel.app',
      origin: 'https://go2china-preview-abc.vercel.app',
    });
    assert.equal(okPreview.statusCode, 200);
    const badPreview = await callApi('timeline', {
      ...a,
      host: 'other-preview.vercel.app',
      origin: 'https://other-preview.vercel.app',
    });
    assert.equal(badPreview.statusCode, 403);
    delete process.env.VERCEL_ENV;
    delete process.env.VERCEL_URL;

    // 2f) Form endpoint (_form.js / early-access.js) blocks missing/empty/cross-origin Host & Origin fail-closed (P1-2)
    for (const formHeaders of [
      { 'content-type': 'application/json' },
      { host: 'go2china.space', 'content-type': 'application/json' },
      { origin: 'https://go2china.space', 'content-type': 'application/json' },
      { host: 'go2china.space', origin: '', 'content-type': 'application/json' },
      { host: 'go2china.space', origin: 'https://evil.example', 'content-type': 'application/json' },
      { host: 'go2china.space', origin: 'https://go2china.space', 'sec-fetch-site': 'cross-site', 'content-type': 'application/json' },
      { host: 'go2china.space', origin: 'https://go2china.space', 'sec-fetch-mode': 'navigate', 'content-type': 'application/json' },
      { host: 'go2china.space', origin: 'https://go2china.space', referer: 'https://evil.example/form', 'content-type': 'application/json' },
    ]) {
      const req = { method: 'POST', headers: formHeaders, body: { name: 'A', email: 'a@b.co', source: 'Search', consentAbroad: true } };
      let out;
      const res = {
        statusCode: 200,
        headers: {},
        setHeader(k, v) { this.headers[k] = v; },
        end(txt) { out = JSON.parse(txt); },
      };
      await earlyAccessHandler(req, res);
      assert.equal(res.statusCode, 403);
      assert.equal(out.error, 'origin_denied');
    }
  }),
);

// ===========================================================================
// 3. Expired Session (401 / Auth-Revocation 403) Cleanup, SSE Stop & Draft Vault
// ===========================================================================

test(
  'Expired session clears dead cookies, stops SSE immediately on 403/401, and preserves unsent draft strictly for same-account re-login',
  withChatApiHarness(async ({ reply, callApi, signInFormal }) => {
    const a1 = await signInFormal('m4-synthetic-demo-expireuser01', 'alice@example.test');
    const a2 = await signInFormal('m4-synthetic-demo-expireuser01', 'alice@example.test');
    const bob = await signInFormal('m4-synthetic-demo-expireuser02', 'bob@example.test');

    // Same account tag across re-logins, distinct from Bob, never leaks raw subject
    assert.equal(a1.accountTag, a2.accountTag);
    assert.notEqual(a1.accountTag, bob.accountTag);
    assert.ok(!a1.accountTag.includes('expireuser01'));

    // 3a) Upstream 401 on authenticated chat & renewal endpoints clears __Host-g2c-chat immediately
    reply({ error: 'token_expired' }, 401);
    const expiredSend = await callApi('send', {
      ...a1,
      method: 'POST',
      headers: { 'content-type': 'application/octet-stream' },
      value: Buffer.from(
        JSON.stringify({
          version: 'LIO-message.4',
          message_id: 'web-exp-1',
          text: 'Draft question before 401',
          locale: 'en',
        }),
      ),
    });
    assert.equal(expiredSend.statusCode, 401);
    assert.ok(expiredSend.headers['set-cookie']?.[0].startsWith('__Host-g2c-chat=;'));

    reply({ error: { code: 'SESSION_REVOKED' } }, 401);
    const expiredRenew = await callApi('renew', { ...a2, method: 'POST', value: {} });
    assert.equal(expiredRenew.statusCode, 401);
    assert.ok(expiredRenew.headers['set-cookie']?.[0].startsWith('__Host-g2c-chat=;'));

    // 3b) Auth revocation classification distinguishes session loss vs feature-level 403
    assert.equal(isAuthRevocationError({ status: 401, data: {} }), true);
    assert.equal(isAuthRevocationError({ status: 409, data: { error: 'stale_session' } }), true);
    assert.equal(isAuthRevocationError({ status: 403, data: { error: 'csrf_required' } }), true);
    assert.equal(isAuthRevocationError({ status: 403, data: { error: { code: 'ACCOUNT_RETIRED' } } }), true);
    assert.equal(isAuthRevocationError({ status: 403, data: { failure: 'feature_disabled' } }), false);
    assert.equal(isAuthRevocationError({ status: 409, data: { error: 'REQUEST_ID_CONFLICT' } }), false);

    // 3c) V4SseClient stops immediately on HTTP 403 (0 retries!) and attaches parsed error data
    let sseCalls = 0;
    const sse = new V4SseClient({
      fetchImpl: async () => {
        sseCalls += 1;
        return Response.json({ error: { code: 'ACCOUNT_RETIRED' } }, { status: 403 });
      },
      sleep: async () => {
        throw new Error('should never sleep/retry on 403');
      },
    });
    await assert.rejects(
      sse.consumeTurn({
        turnId: 'turn_403_stop',
        buildEventsUrl: (tid, seq) => `/api/chat?op=v2-events&turn_id=${tid}&after_seq=${seq}`,
      }),
      (err) => err.status === 403 && err.data?.error?.code === 'ACCOUNT_RETIRED',
    );
    assert.equal(sseCalls, 1);

    // 3d) DraftRecoveryVault: restores unsent draft ONLY when the SAME account re-authenticates
    const vault = new DraftRecoveryVault();
    assert.equal(vault.stash({ text: 'Plan 5 days in Sichuan', accountTag: null }), false);
    assert.equal(vault.stash({ text: 'Plan 5 days in Sichuan', accountTag: a1.accountTag }), true);
    assert.equal(vault.hasDraft, true);
    // Same account re-login restores draft once and clears vault
    assert.equal(vault.consumeForSession({ accountTag: a2.accountTag }), 'Plan 5 days in Sichuan');
    assert.equal(vault.hasDraft, false);
    assert.equal(vault.consumeForSession({ accountTag: a2.accountTag }), null);

    // Account B signing in after Account A's 401 DESTROYS A's draft — ZERO cross-account leak!
    vault.stash({ text: 'Alice private itinerary notes', accountTag: a1.accountTag });
    assert.equal(vault.consumeForSession({ accountTag: bob.accountTag }), null);
    assert.equal(vault.hasDraft, false);
    // Even if Alice later logs back in, the consumed/destroyed draft is gone
    assert.equal(vault.consumeForSession({ accountTag: a1.accountTag }), null);
  }),
);

// ===========================================================================
// 4. A -> B Account Switching & Logout Full Isolation (Critical Redline)
// ===========================================================================

test(
  'Logout and A -> B account switch completely isolate memory, Focus Bar, Journey, ActionReconciler, storage, and cookies',
  withChatApiHarness(async ({ reply, callApi, signInFormal }) => {
    const alice = await signInFormal('m4-synthetic-demo-alice0000001', 'alice@example.test');
    const storage = createMemoryStorage({
      ['g2c-web-send:' + alice.sid]: JSON.stringify({ id: 'web-a1', digest: 'a'.repeat(64), locale: 'zh', cid: null }),
      ['g2c-web-chat:' + alice.sid]: 'lio-dialogue-' + 'a'.repeat(32),
      ['g2c.web.journey.' + alice.sid]: 'app-alice-act-1',
      ['g2c.v4.pending_actions:' + alice.sid]: JSON.stringify([{ actionId: 'act-a1', status: 'UNKNOWN' }]),
      ['g2c.web.cleanup:' + alice.sid]: JSON.stringify({ sessionId: alice.sid, stage: 'confirm', operationId: 'op-a1' }),
      [linkStorage]: JSON.stringify({ challenge_id: 'c'.repeat(24), expires_at: new Date(Date.now() + 60000).toISOString() }),
      [ACTIVE_SESSION_KEY]: alice.sid,
      'unrelated-site-pref': 'keep-me',
    });

    // Populate Alice's Focus Bar (active frame, Decision List L, Menu Handle R, Archived History) & ActionReconciler
    const focus = new ViewGenerationController({ deviceAlias: 'web_shared_tab' });
    const aliceViewId = focus.viewId;
    focus.transitionFocus({
      episodeId: 'ep-alice',
      journeyId: 'J-alice',
      mode: 'edit',
      legs: [{ leg_no: 1, city_key: 'CN_110000' }],
      memoryEpoch: 3,
    });
    focus.lists.commitRenderedList({
      listId: 'L_alice',
      items: [{ ordinal: 1, venueId: 'v_alice_1', venueName: 'Alice Tea House' }],
    });
    focus.menuHandles.registerDisplayedMenu({
      handleId: 'R_alice',
      venueId: 'v_alice_1',
      venueName: 'Alice Tea House',
      menuVersion: 'm1',
      dishIds: ['d1'],
      wasDisplayed: true,
      accountId: 'alice',
    });
    focus.archives.archiveEpisode({
      episodeId: 'ep-alice-old',
      title: 'Alice Beijing 2025',
      turns: [{ messageId: 'm1', userText: 'Alice private note', answerText: 'Alice answer' }],
    });
    const reconciler = new ActionReconciler({
      storage,
      storageKey: 'g2c.v4.pending_actions:' + alice.sid,
    });
    assert.equal(reconciler.listUnknown().length, 1);

    // Mount Alice's Journey on a shared DOM panel
    const doc = createFakeDoc();
    const journeyRoot = doc.createElement('section');
    globalThis.document = doc;
    globalThis.sessionStorage = storage;
    try {
      const journeyAlice = createJourney({
        root: journeyRoot,
        locale: () => 'en',
        accountKey: alice.sid,
        getConversation: () => 'lio-dialogue-' + 'a'.repeat(32),
        onUnauthorized: () => {},
        request: async (op) => {
          if (op === 'trip') {
            return {
              version: 'LIO-trip-history.4',
              conversation_id: 'lio-dialogue-' + 'a'.repeat(32),
              next_before: null,
              current: {
                version: 'LIO-trip-card.3',
                trip_id: 'trip-alice',
                trip_version: 2,
                title: 'Alice Secret Trip',
                days: [{ day_index: 1, items: [{ label: 'Alice Museum' }] }],
              },
              history: [],
            };
          }
          return { version: 'journey.1', journey: null, trip: null, proposals: [] };
        },
      });
      await journeyAlice.refresh();
      assert.match(journeyRoot.textContent, /Alice Secret Trip/);

      // Simulate logout / switch to Bob
      const logoutRes = await callApi('logout', { ...alice, method: 'POST', value: {} });
      assert.equal(logoutRes.statusCode, 200);
      assert.equal(logoutRes.headers['set-cookie'].length, 3);

      journeyAlice.destroy({ clearPending: true });
      focus.resetForAccountChange();
      reconciler.clear();
      const removed = purgeAccountStorage(storage);

      // Verify ZERO Alice state remains anywhere!
      assert.equal(journeyRoot.children.length, 0);
      assert.equal(focus.activeFrame, null);
      assert.equal(focus.activeRevision, 0);
      assert.notEqual(focus.viewId, aliceViewId);
      assert.equal(focus.lists.getSnapshot('L_alice'), null);
      assert.equal(focus.menuHandles.getActive(), null);
      assert.equal(focus.archives.list().length, 0);
      assert.equal(storage.getItem('g2c.v4.pending_actions:' + alice.sid), null);
      assert.equal(storage.getItem('g2c-web-send:' + alice.sid), null);
      assert.equal(storage.getItem('g2c-web-chat:' + alice.sid), null);
      assert.equal(storage.getItem('g2c.web.journey.' + alice.sid), null);
      assert.equal(storage.getItem('g2c.web.cleanup:' + alice.sid), null);
      assert.equal(storage.getItem(linkStorage), null);
      assert.equal(storage.getItem(ACTIVE_SESSION_KEY), null);
      assert.equal(storage.getItem('unrelated-site-pref'), 'keep-me');
      assert.ok(removed.length >= 5);

      // Sign in Bob -> Alice's stale tab X-Chat-Session is immediately rejected with 409 stale_session
      const bob = await signInFormal('m4-synthetic-demo-bob000000002', 'bob@example.test');
      assert.notEqual(bob.sid, alice.sid);
      assert.ok(bob.cookies.has('__Host-g2c-cleanup')); // cleared on every new login
      const staleAliceTab = await callApi('timeline', { cookie: bob.cookie, sid: alice.sid });
      assert.equal(staleAliceTab.statusCode, 409);
      assert.equal(staleAliceTab.json.error, 'stale_session');

      // Mount Bob's Journey -> sees only Bob's data, zero Alice bleed
      const journeyBob = createJourney({
        root: journeyRoot,
        locale: () => 'en',
        accountKey: bob.sid,
        getConversation: () => 'lio-dialogue-' + 'b'.repeat(32),
        onUnauthorized: () => {},
        request: async (op) => {
          if (op === 'trip') {
            return {
              version: 'LIO-trip-history.4',
              conversation_id: 'lio-dialogue-' + 'b'.repeat(32),
              next_before: null,
              current: {
                version: 'LIO-trip-card.3',
                trip_id: 'trip-bob',
                trip_version: 1,
                title: 'Bob Chengdu Trip',
                days: [{ day_index: 1, items: [{ label: 'Panda Base' }] }],
              },
              history: [],
            };
          }
          return { version: 'journey.1', journey: null, trip: null, proposals: [] };
        },
      });
      await journeyBob.refresh();
      assert.match(journeyRoot.textContent, /Bob Chengdu Trip/);
      assert.doesNotMatch(journeyRoot.textContent, /Alice/);
      journeyBob.destroy({ clearPending: true });

      // keepSessionId retains only the current session's keys while purging stale sessions
      const mixed = createMemoryStorage({
        ['g2c-web-send:' + alice.sid]: '{}',
        ['g2c-web-send:' + bob.sid]: '{"id":"web-b1"}',
        [ACTIVE_SESSION_KEY]: bob.sid,
      });
      purgeAccountStorage(mixed, { keepSessionId: bob.sid });
      assert.equal(mixed.getItem('g2c-web-send:' + alice.sid), null);
      assert.equal(mixed.getItem('g2c-web-send:' + bob.sid), '{"id":"web-b1"}');
    } finally {
      delete globalThis.document;
      delete globalThis.sessionStorage;
    }
  }),
);

// ===========================================================================
// 5. Uncertain Send Recovery & Server-Receipt-Authoritative Confirmation
// ===========================================================================

test(
  'Uncertain send recovery preserves exact message_id/bytes, reconciles via lookup, and requires valid server receipt',
  withChatApiHarness(async ({ reply, calls, callApi, signInFormal }) => {
    const s = await signInFormal('m4-synthetic-demo-sendrecov001');
    const cid = 'lio-dialogue-' + 'c'.repeat(32);
    const msgId = 'web-idempotent-001';
    const rawBytes = Buffer.from(
      JSON.stringify({
        version: 'LIO-message.4',
        message_id: msgId,
        text: 'Three days in Hangzhou with tea hills',
        locale: 'en',
        conversation_id: cid,
      }),
    );
    const sha256 = createHash('sha256').update(rawBytes).digest('hex');

    // 5a) Network/upstream 503 during initial send -> client must NOT assume write succeeded
    reply({ error: 'upstream_timeout' }, 503);
    const uncertain = await callApi('send', {
      ...s,
      method: 'POST',
      headers: { 'content-type': 'application/octet-stream' },
      value: rawBytes,
    });
    assert.equal(uncertain.statusCode, 503);

    // 5b) Lookup by original (message_id, input_sha256) returns receipt: null -> authorized to resend exact bytes
    reply({ version: 'LIO-message-lookup.4', receipt: null });
    const lookAbsent = await callApi('lookup', {
      ...s,
      query: `&message_id=${msgId}&input_sha256=${sha256}`,
    });
    assert.equal(lookAbsent.statusCode, 200);
    assert.equal(lookAbsent.json.receipt, null);
    assert.equal(calls.at(-1).url, `${HK}/v4/lio/messages?message_id=${msgId}&input_sha256=${sha256}`);

    // 5c) Resend EXACT original bytes with the SAME message_id -> server receipt confirms acceptance!
    const validReceipt = {
      version: 'LIO-message-receipt.4',
      message_id: msgId,
      conversation_id: cid,
    };
    reply(validReceipt);
    const resent = await callApi('send', {
      ...s,
      method: 'POST',
      headers: { 'content-type': 'application/octet-stream' },
      value: rawBytes,
    });
    assert.equal(resent.statusCode, 200);
    assert.deepEqual(calls.at(-1).init.body, rawBytes);
    assert.equal(validateMessageReceipt(resent.json, msgId, cid), true);

    // 5d) Receipt validation rejects mismatched message_id, wrong conversation_id, or wrong version
    assert.equal(validateMessageReceipt({ ...validReceipt, message_id: 'web-other' }, msgId, cid), false);
    assert.equal(
      validateMessageReceipt({ ...validReceipt, conversation_id: 'lio-dialogue-' + 'd'.repeat(32) }, msgId, cid),
      false,
    );
    assert.equal(validateMessageReceipt({ ...validReceipt, conversation_id: 'bad-id' }, msgId, null), false);
    assert.equal(validateMessageReceipt({ ...validReceipt, version: 'LIO-message-receipt.3' }, msgId, cid), false);

    // 5e) ActionReconciler keeps UNKNOWN on dropped send and reconciles strictly by original action_id
    const recStore = createMemoryStorage();
    const rec = new ActionReconciler({ storage: recStore, storageKey: 'g2c.v4.pending_actions:s1' });
    const dropped = await rec.submit({
      actionId: 'act-orig-001',
      payloadDigest: sha256,
      sendFn: async () => {
        throw new Error('network reset');
      },
    });
    assert.equal(dropped.status, 'UNKNOWN');
    const reconciled = await rec.reconcile('act-orig-001', async ({ actionId }) => {
      assert.equal(actionId, 'act-orig-001');
      return { outcome: 'SAVED', journey_version: 5 };
    });
    assert.equal(reconciled.status, 'SAVED');
  }),
);

// ===========================================================================
// 6. Web Account Deletion Entry (#3049) — Full Relay + UI Controller + Security
// ===========================================================================

test(
  'Web account deletion (#3049): cancel never submits, account switch cannot touch prior account, unknown reconciles original, and progress never fakes full erasure',
  withChatApiHarness(async ({ reply, calls, callApi, extractCookies, signInFormal }) => {
    const alice = await signInFormal('m4-synthetic-demo-delalice0001', 'alice@example.test');
    const bob = await signInFormal('m4-synthetic-demo-delbob000002', 'bob@example.test');
    const regDigest = 'f'.repeat(64);
    const opId = 'op-cleanup-alice-001';

    // --- 6a) Server relay contract & token secrecy ---
    // Prepare calls POST /v4/cleanup-devices + POST /v1/account-cleanup-operations and seals progress_token in HttpOnly cookie
    reply({ binding_id: 'bind-alice-web', device_token: 'DEV_SECRET_NEVER_EXPOSE', business_access: 'not_granted' });
    reply({
      version: 'CLEANUP-API@1',
      operation_id: opId,
      phase: 'prepared',
      registry_digest: regDigest,
      plan_digest: 'e'.repeat(64),
      binding_id: 'bind-alice-web',
      revision: 0,
      confirmation: DELETE_CONFIRMATION_LITERAL,
      progress_token: 'CLEANUP_PROGRESS_SECRET_TOKEN_001',
    });
    const prepRes = await callApi('cleanup-prepare', {
      ...alice,
      method: 'POST',
      value: { action_id: 'web-del-alice-001' },
    });
    assert.equal(prepRes.statusCode, 200);
    assert.equal(prepRes.json.operation_id, opId);
    assert.equal(prepRes.json.registry_digest, regDigest);
    assert.equal(prepRes.json.confirmation, 'DELETE_ACCOUNT');
    assert.ok(!JSON.stringify(prepRes.json).includes('SECRET'));
    assert.equal(calls.at(-2).url, `${HK}/v4/cleanup-devices`);
    assert.equal(calls.at(-2).init.headers['Content-Type'], 'application/octet-stream');
    assert.equal(calls.at(-1).url, `${HK}/v1/account-cleanup-operations`);
    assert.equal(calls.at(-1).init.headers['Content-Type'], 'application/octet-stream');
    const prepCookies = extractCookies(prepRes.headers['set-cookie']);
    const cleanupCookieA = prepCookies.get('__Host-g2c-cleanup').pair;
    assert.match(
      prepCookies.get('__Host-g2c-cleanup').full,
      /^__Host-g2c-cleanup=.*; Path=\/; Max-Age=\d+; HttpOnly; Secure; SameSite=Strict$/,
    );

    // Wrong confirmation string rejected 400 before upstream
    const callsBeforeBadConfirm = calls.length;
    const badConfirm = await callApi('cleanup-confirm', {
      ...alice,
      cookie: `${alice.cookie}; ${cleanupCookieA}`,
      method: 'POST',
      value: { operation_id: opId, registry_digest: regDigest, confirmation: 'delete' },
    });
    assert.equal(badConfirm.statusCode, 400);
    assert.equal(calls.length, callsBeforeBadConfirm);

    // Path traversal rejected 400 before upstream
    for (const badId of ['../messages', 'op/../other', 'a/b']) {
      const trav = await callApi('cleanup-progress', {
        ...alice,
        query: '&operation_id=' + encodeURIComponent(badId),
      });
      assert.equal(trav.statusCode, 400);
    }
    assert.equal(calls.length, callsBeforeBadConfirm);

    // Account switch redline: Bob CANNOT confirm or read Alice's prepared deletion even with Alice's sealed cleanup cookie!
    const bobConfirm = await callApi('cleanup-confirm', {
      ...bob,
      cookie: `${bob.cookie}; ${cleanupCookieA}`,
      method: 'POST',
      value: { operation_id: opId, registry_digest: regDigest, confirmation: DELETE_CONFIRMATION_LITERAL },
    });
    assert.equal(bobConfirm.statusCode, 403);
    assert.equal(bobConfirm.json.error, 'cleanup_account_mismatch');

    const bobRead = await callApi('cleanup-progress', {
      ...bob,
      cookie: `${bob.cookie}; ${cleanupCookieA}`,
      query: '&operation_id=' + opId,
    });
    assert.equal(bobRead.statusCode, 403);
    assert.equal(bobRead.json.error, 'cleanup_account_mismatch');
    assert.equal(calls.length, callsBeforeBadConfirm);

    // Unknown preparation reconciliation via GET cleanup-preparation?action_id=<original>
    reply({
      version: 'CLEANUP-API@1',
      preparation: {
        operation_id: opId,
        phase: 'prepared',
        registry_digest: regDigest,
        plan_digest: 'e'.repeat(64),
        binding_id: 'bind-alice-web',
        revision: 0,
        progress_token: 'CLEANUP_PROGRESS_SECRET_TOKEN_001',
      },
    });
    const recPrep = await callApi('cleanup-preparation', {
      ...alice,
      query: '&action_id=web-del-alice-001',
    });
    assert.equal(recPrep.statusCode, 200);
    assert.equal(recPrep.json.preparation.operation_id, opId);
    assert.equal(recPrep.json.preparation.progress_token, undefined);
    assert.equal(calls.at(-1).url, `${HK}/v1/account-cleanup-preparations?action_id=web-del-alice-001`);

    // Blocked readiness check (phase=prepared, status=blocked) does NOT clear Alice's session cookie
    reply({
      version: 'CLEANUP-API@1',
      operation_id: opId,
      phase: 'prepared',
      status: 'blocked',
      steps: [{ target: 'business/message', state: 'blocked' }],
      reason: 'domain_hooks_unavailable',
      business_access: 'unchanged',
    });
    const blockedRes = await callApi('cleanup-confirm', {
      ...alice,
      cookie: `${alice.cookie}; ${cleanupCookieA}`,
      method: 'POST',
      value: { operation_id: opId, registry_digest: regDigest, confirmation: DELETE_CONFIRMATION_LITERAL },
    });
    assert.equal(blockedRes.statusCode, 200);
    assert.equal(blockedRes.json.status, 'blocked');
    assert.equal(blockedRes.json.business_access, 'unchanged');
    assert.equal(blockedRes.headers['set-cookie'], undefined);
    // Verify canonical sorted-key @1 confirmation bytes sent to HK
    assert.equal(
      calls.at(-1).init.body.toString('utf8'),
      `{"confirmation":"DELETE_ACCOUNT","registry_digest":"${regDigest}","version":"CLEANUP-API@1"}`,
    );

    // Cleanup 503 ErrorResponse with HK error.recovery='reconcile_original' relays recovery & retry cleanly (P2-1)
    reply(
      {
        request_id: 'req-hk-503',
        error: {
          code: 'CLEANUP_OUTCOME_UNKNOWN',
          category: 'dependency',
          outcome: 'unknown',
          recovery: 'reconcile_original',
          message_en: 'Unavailable',
          message_zh: '暂不可用',
        },
      },
      503,
    );
    const err503 = await callApi('cleanup-confirm', {
      ...alice,
      cookie: `${alice.cookie}; ${cleanupCookieA}`,
      method: 'POST',
      value: { operation_id: opId, registry_digest: regDigest, confirmation: DELETE_CONFIRMATION_LITERAL },
    });
    assert.equal(err503.statusCode, 503);
    assert.equal(err503.json.error.code, 'CLEANUP_OUTCOME_UNKNOWN');
    assert.equal(err503.json.error.recovery, 'reconcile_original');
    assert.equal(err503.json.retry, 'reconcile_original');

    // Reconciling after confirm 503 via prepared cleanup cookie: when HK reports revoked, clears chat cookies AND upgrades cleanup cookie to 24h progress mode (P2-3)
    reply({
      version: 'CLEANUP-API@1',
      operation_id: opId,
      phase: 'confirmed',
      status: 'in_progress',
      online_status: 'in_progress',
      revision: 1,
      steps: [{ target: 'business/message', state: 'in_progress' }],
      obligations: { backups: 'unverified_30_day_rolling', other_devices: 'pending_actual_receipts', external: 'unverified' },
      complete_scope: 'frozen_online_domains_only',
      business_access: 'revoked',
    });
    const upgradedProg = await callApi('cleanup-progress', {
      ...alice,
      cookie: `${alice.cookie}; ${cleanupCookieA}`,
      query: '&operation_id=' + opId,
    });
    assert.equal(upgradedProg.statusCode, 200);
    const upgradedCookies = extractCookies(upgradedProg.headers['set-cookie']);
    assert.ok(upgradedCookies.get('__Host-g2c-chat').full.includes('Max-Age=0'));
    assert.ok(upgradedCookies.get('__Host-g2c-login').full.includes('Max-Age=0'));
    const maxAgeMatch = upgradedCookies.get('__Host-g2c-cleanup').full.match(/Max-Age=(\d+)/);
    assert.ok(maxAgeMatch && Number(maxAgeMatch[1]) > 70000, 'cleanup cookie should upgrade to 24h progress window');

    // Confirmed deletion clears __Host-g2c-chat + __Host-g2c-login and retains restricted __Host-g2c-cleanup for progress reads
    reply({
      version: 'CLEANUP-API@1',
      operation_id: opId,
      phase: 'confirmed',
      status: 'in_progress',
      online_status: 'in_progress',
      revision: 2,
      steps: [
        { target: 'business/message', state: 'confirmed' },
        { target: 'memory-derived', state: 'in_progress' },
      ],
      obligations: {
        backups: 'unverified_30_day_rolling',
        other_devices: 'pending_actual_receipts',
        external: 'unverified',
      },
      complete_scope: 'frozen_online_domains_only',
      business_access: 'revoked',
    });
    const confirmedRes = await callApi('cleanup-confirm', {
      ...alice,
      cookie: `${alice.cookie}; ${cleanupCookieA}`,
      method: 'POST',
      value: { operation_id: opId, registry_digest: regDigest, confirmation: DELETE_CONFIRMATION_LITERAL },
    });
    assert.equal(confirmedRes.statusCode, 200);
    assert.equal(confirmedRes.json.status, 'in_progress');
    assert.equal(confirmedRes.json.business_access, 'revoked');
    const postCookies = extractCookies(confirmedRes.headers['set-cookie']);
    assert.ok(postCookies.get('__Host-g2c-chat').full.includes('Max-Age=0'));
    assert.ok(postCookies.get('__Host-g2c-login').full.includes('Max-Age=0'));
    const postCleanupCookie = postCookies.get('__Host-g2c-cleanup').pair;

    // Post-revocation progress read uses Authorization: Cleanup <progress_token> even with NO chat session cookie!
    reply({
      version: 'CLEANUP-API@1',
      operation_id: opId,
      phase: 'confirmed',
      status: 'in_progress',
      online_status: 'complete',
      revision: 4,
      steps: [
        { target: 'business/message', state: 'confirmed' },
        { target: 'memory-derived', state: 'confirmed' },
      ],
      obligations: {
        backups: 'unverified_30_day_rolling',
        other_devices: 'pending_actual_receipts',
        external: 'unverified',
      },
      complete_scope: 'frozen_online_domains_only',
      business_access: 'revoked',
    });
    const postProg = await callApi('cleanup-progress', {
      cookie: postCleanupCookie,
      query: '&operation_id=' + opId,
    });
    assert.equal(postProg.statusCode, 200);
    assert.equal(calls.at(-1).url, `${HK}/v1/account-cleanup-operations/${opId}`);
    assert.equal(calls.at(-1).init.headers.Authorization, 'Cleanup CLEANUP_PROGRESS_SECRET_TOKEN_001');
    assert.equal(postProg.json.online_status, 'complete');
    assert.equal(postProg.json.status, 'in_progress'); // never falsely reported as overall complete!

    // Cross-device progress lookup (started on iOS App -> queried from Web with Bearer JWT)
    // Real HK wire envelope: { request_id, progress: { operation_id, revision, status, steps, reasons } } (P0-1)
    const longTarget192 = 'business/' + 'a'.repeat(183);
    assert.equal(longTarget192.length, 192);
    reply({
      request_id: 'req-cross-1',
      progress: {
        operation_id: 'op-ios-app-999',
        revision: 3,
        status: 'awaiting_revocation',
        steps: [
          {
            target: longTarget192,
            state: 'pending',
            reason: 'revocation_unconfirmed',
          },
        ],
        reasons: ['coverage_incomplete'],
      },
    });
    const crossDeviceAwait = await callApi('cleanup-progress', {
      ...bob,
      query: '&operation_id=op-ios-app-999',
    });
    assert.equal(crossDeviceAwait.statusCode, 200);
    assert.equal(calls.at(-1).url, `${HK}/v1/account-cleanup-progress?operation_id=op-ios-app-999`);
    assert.equal(calls.at(-1).init.headers.Authorization, 'Bearer ' + bob.grant.access_token);
    assert.equal(crossDeviceAwait.json.status, 'awaiting_revocation');
    assert.equal(crossDeviceAwait.json.steps[0].target, longTarget192);

    // Cross-device status='complete' unwrapped from HK { request_id, progress } envelope
    reply({
      request_id: 'req-cross-2',
      progress: {
        operation_id: 'op-ios-app-999',
        revision: 5,
        status: 'complete',
        steps: [{ target: 'business/trip-authoritative', state: 'confirmed', reason: 'original_result_confirmed' }],
        reasons: [],
      },
    });
    const crossDeviceDone = await callApi('cleanup-progress', {
      ...bob,
      query: '&operation_id=op-ios-app-999',
    });
    assert.equal(crossDeviceDone.statusCode, 200);
    assert.equal(crossDeviceDone.json.status, 'complete');

    // Cross-device rejects unwrapped/mismatched HK responses fail-closed with 502
    reply({ operation_id: 'op-ios-app-999', revision: 1, status: 'in_progress', steps: [], reasons: [] });
    assert.equal(
      (await callApi('cleanup-progress', { ...bob, query: '&operation_id=op-ios-app-999' })).statusCode,
      502,
    );
    reply({
      request_id: 'req-cross-wrong',
      progress: {
        operation_id: 'op-different-999',
        revision: 1,
        status: 'in_progress',
        steps: [{ target: 'business/message', state: 'in_progress', reason: 'original_call_in_progress' }],
        reasons: [],
      },
    });
    assert.equal(
      (await callApi('cleanup-progress', { ...bob, query: '&operation_id=op-ios-app-999' })).statusCode,
      502,
    );

    // --- 6b) Account Cleanup UI Controller full behavioral proof ---
    const doc = createFakeDoc();
    const dialog = doc.createElement('dialog');
    const storage = createMemoryStorage();
    let currentSession = { authenticated: true, session_id: 'sid-ui-alice' };
    let revokedEvents = 0;
    const uiCalls = [];
    let nextHandlers = [];

    const ctrl = createAccountCleanupController({
      doc,
      dialogEl: dialog,
      getSession: () => currentSession,
      getLocale: () => 'zh',
      storage,
      request: async (op, opts) => {
        uiCalls.push({ op, opts });
        assert.ok(nextHandlers.length > 0, `unexpected UI call ${op}`);
        return nextHandlers.shift()(op, opts);
      },
      onAccountRevoked: () => {
        revokedEvents += 1;
        currentSession = null;
      },
    });

    // Cancel at overview -> ZERO requests sent!
    ctrl.open();
    assert.equal(dialog.open, true);
    dialog.findById('account-delete-cancel').click();
    assert.equal(dialog.open, false);
    assert.equal(uiCalls.length, 0);

    // Prepare fails with 503 unknown (HK ErrorResponse error.recovery='reconcile_original') -> reconciles with SAME action_id!
    ctrl.open();
    nextHandlers.push(async () => {
      const err = new Error('timeout');
      err.status = 503;
      err.data = { error: { code: 'CLEANUP_OUTCOME_UNKNOWN', recovery: 'reconcile_original' } };
      throw err;
    });
    await ctrl.startPrepare();
    assert.equal(ctrl.state.stage, 'prepare_unknown');
    const origActionId = ctrl.state.actionId;
    assert.ok(origActionId);

    nextHandlers.push(async (op, opts) => {
      assert.equal(op, 'cleanup-preparation');
      assert.equal(opts.query.action_id, origActionId); // exact original action_id!
      return {
        version: 'CLEANUP-API@1',
        preparation: {
          operation_id: opId,
          phase: 'prepared',
          registry_digest: regDigest,
          revision: 0,
          confirmation: DELETE_CONFIRMATION_LITERAL,
        },
      };
    });
    await ctrl.reconcilePreparation();
    assert.equal(ctrl.state.stage, 'confirm');
    assert.equal(ctrl.state.actionId, origActionId);

    // Final confirm button stays disabled until checkbox ticked AND exact DELETE_ACCOUNT typed
    const confirmBtn = dialog.findById('account-delete-confirm');
    const ackBox = dialog.findById('account-delete-ack');
    const confirmInput = dialog.findById('account-delete-confirm-input');
    assert.equal(confirmBtn.disabled, true);
    ackBox.checked = true;
    ackBox.dispatchEvent({ type: 'change', target: ackBox });
    assert.equal(confirmBtn.disabled, true);
    confirmInput.value = 'delete_account';
    confirmInput.dispatchEvent({ type: 'input', target: confirmInput });
    assert.equal(confirmBtn.disabled, true);

    // Clicking cancel at confirm stage NEVER submits confirmation!
    dialog.findById('account-delete-cancel').click();
    assert.equal(dialog.open, false);
    assert.equal(uiCalls.filter((c) => c.op === 'cleanup-confirm').length, 0);

    // Switch account -> prior pending deletion is immediately wiped
    currentSession = { authenticated: true, session_id: 'sid-ui-bob' };
    ctrl.open();
    assert.equal(ctrl.state.operationId, null);
    assert.equal(ctrl.state.actionId, null);
    assert.equal(ctrl.state.stage, 'overview');

    // Bob prepares -> confirm hits 503 unknown -> reconciles ONLY via cleanup-progress (never re-submits confirm!)
    nextHandlers.push(async () => ({
      version: 'CLEANUP-API@1',
      operation_id: 'op-bob-1',
      phase: 'prepared',
      registry_digest: regDigest,
      revision: 0,
      confirmation: DELETE_CONFIRMATION_LITERAL,
    }));
    await ctrl.startPrepare();
    const ackBob = dialog.findById('account-delete-ack');
    const inpBob = dialog.findById('account-delete-confirm-input');
    ackBob.checked = true;
    ackBob.dispatchEvent({ type: 'change', target: ackBob });
    inpBob.value = DELETE_CONFIRMATION_LITERAL;
    inpBob.dispatchEvent({ type: 'input', target: inpBob });
    assert.equal(dialog.findById('account-delete-confirm').disabled, false);

    nextHandlers.push(async () => {
      const err = new Error('network drop');
      err.status = 503;
      err.data = { error: { code: 'CLEANUP_OUTCOME_UNKNOWN', recovery: 'reconcile_original' } };
      throw err;
    });
    await ctrl.submitConfirmation();
    assert.equal(ctrl.state.stage, 'confirm_unknown');
    assert.equal(revokedEvents, 0);

    // Reconcile confirm_unknown -> server reveals confirmation committed (in_progress, online_status: complete)
    nextHandlers.push(async (op, opts) => {
      assert.equal(op, 'cleanup-progress');
      assert.equal(opts.query.operation_id, 'op-bob-1');
      return {
        version: 'CLEANUP-API@1',
        operation_id: 'op-bob-1',
        phase: 'confirmed',
        status: 'in_progress',
        online_status: 'complete',
        revision: 3,
        steps: [{ target: 'business/message', state: 'confirmed' }],
        obligations: {
          backups: 'unverified_30_day_rolling',
          other_devices: 'pending_actual_receipts',
          external: 'unverified',
        },
        complete_scope: 'frozen_online_domains_only',
        business_access: 'revoked',
      };
    });
    await ctrl.checkProgress();
    assert.equal(revokedEvents, 1);
    assert.equal(currentSession, null);
    assert.equal(ctrl.state.stage, 'progress');
    // Confirm was sent at most ONCE!
    assert.equal(uiCalls.filter((c) => c.op === 'cleanup-confirm').length, 1);

    // Verify honest progress copy NEVER claims full/instant erasure and shows obligations!
    const textZh = dialog.textContent;
    assert.match(textZh, /30 天滚动备份/);
    assert.match(textZh, /其他已登录设备/);
    assert.match(textZh, /已冻结的线上业务存储/);

    for (const loc of ['en', 'zh']) {
      const descInProg = describeCleanupProgress(
        { phase: 'confirmed', status: 'in_progress', online_status: 'in_progress', business_access: 'revoked' },
        loc,
      );
      assert.equal(descInProg.fullyErased, false);
      assert.equal(descInProg.businessRevoked, true);
      assert.ok(descInProg.obligations.length >= 2);

      const descOnlineDone = describeCleanupProgress(
        {
          phase: 'confirmed',
          status: 'in_progress',
          online_status: 'complete',
          business_access: 'revoked',
          complete_scope: 'frozen_online_domains_only',
          obligations: { backups: 'unverified_30_day_rolling', other_devices: 'pending_actual_receipts' },
        },
        loc,
      );
      assert.equal(descOnlineDone.fullyErased, false);
      assert.ok(descOnlineDone.scopeNote.length > 0);

      // P0-1: Cross-device 'awaiting_revocation' & 'complete' (without phase/business_access) still show obligations & honest scope, never misleading "unchanged"!
      const descCrossAwait = describeCleanupProgress(
        { operation_id: 'op-ios-1', revision: 1, status: 'awaiting_revocation', steps: [], reasons: [] },
        loc,
      );
      assert.equal(descCrossAwait.summaryKey, 'stateAwaitingRevocation');
      assert.equal(descCrossAwait.fullyErased, false);
      assert.equal(descCrossAwait.obligations.length, 3);
      assert.ok(descCrossAwait.accessText.length > 0);

      const descCrossComplete = describeCleanupProgress(
        { operation_id: 'op-ios-1', revision: 5, status: 'complete', steps: [], reasons: [] },
        loc,
      );
      assert.equal(descCrossComplete.summaryKey, 'stateOnlineComplete');
      assert.equal(descCrossComplete.fullyErased, false);
      assert.equal(descCrossComplete.obligations.length, 3);
      assert.ok(descCrossComplete.scopeNote.length > 0);
      assert.equal(descCrossComplete.accessText, ''); // never fabricates "unchanged" on cross-device complete!

      // P2-3: status='unknown' takes precedence over online_status='complete'
      const descUnknownWins = describeCleanupProgress(
        { phase: 'confirmed', status: 'unknown', online_status: 'complete', business_access: 'revoked' },
        loc,
      );
      assert.equal(descUnknownWins.summaryKey, 'stateUnknown');
      assert.equal(descUnknownWins.fullyErased, false);
    }

    // --- 6c) Strict CSP, ask-lio.html landmarks & permitsText() audit across all new copy ---
    const html = fs.readFileSync(path.join(WEB_DIR, 'ask-lio.html'), 'utf8');
    assert.ok(html.includes('id="account-delete-open"'));
    assert.ok(html.includes('id="account-delete-dialog"'));
    for (const lang of ['en', 'zh']) {
      for (const [k, v] of Object.entries(CLEANUP_COPY[lang])) {
        assert.equal(permitsText(v), true, `CLEANUP_COPY.${lang}.${k} failed permitsText(): ${v}`);
      }
    }
  }),
);

// ===========================================================================
// 7. Journey Proposal Uncertain Decision Recovery, Auth vs Feature 403 & Cleanup Prepared Return
// ===========================================================================

test('Journey preserves original client_action_id across network drop, distinguishes feature 403 from auth 403, and cleanup confirm_unknown allows returning to same prepared operation', async () => {
  const doc = createFakeDoc();
  const storage = createMemoryStorage();
  globalThis.document = doc;
  globalThis.sessionStorage = storage;
  try {
    // 7a) Feature-closed 403 on Journey shows closed note without calling onUnauthorized
    const root = doc.createElement('section');
    let unauthCount = 0;
    const jFeatureClosed = createJourney({
      root,
      locale: () => 'en',
      accountKey: 'sid-feat-1',
      getConversation: () => 'lio-dialogue-' + '1'.repeat(32),
      onUnauthorized: () => { unauthCount += 1; },
      request: async (op) => {
        if (op === 'trip') {
          return {
            version: 'LIO-trip-history.4',
            conversation_id: 'lio-dialogue-' + '1'.repeat(32),
            next_before: null,
            current: null,
            history: [],
          };
        }
        const err = new Error('feature closed');
        err.status = 403;
        err.data = { failure: 'feature_disabled' };
        throw err;
      },
    });
    await jFeatureClosed.refresh();
    assert.equal(unauthCount, 0);
    assert.match(root.textContent, /can’t make trip changes across chats yet/);
    jFeatureClosed.destroy({ clearPending: true });

    // 7b) Auth-revocation 403 (ACCOUNT_RETIRED) on Journey DOES trigger onUnauthorized
    const jAuthRevoked = createJourney({
      root,
      locale: () => 'en',
      accountKey: 'sid-rev-1',
      getConversation: () => 'lio-dialogue-' + '2'.repeat(32),
      onUnauthorized: () => { unauthCount += 1; },
      request: async () => {
        const err = new Error('revoked');
        err.status = 403;
        err.data = { error: { code: 'ACCOUNT_RETIRED' } };
        throw err;
      },
    });
    await jAuthRevoked.refresh();
    assert.equal(unauthCount, 1);
    jAuthRevoked.destroy({ clearPending: true });

    // 7c) Uncertain proposal decline -> drops network -> reconciles exact original client_action_id via GET action
    let capturedActionId = null;
    const reqLog = [];
    const jReconcile = createJourney({
      root,
      locale: () => 'en',
      accountKey: 'sid-rec-1',
      getConversation: () => 'lio-dialogue-' + '3'.repeat(32),
      onUnauthorized: () => { unauthCount += 1; },
      request: async (op, opts) => {
        reqLog.push({ op, opts });
        if (op === 'trip') {
          return {
            version: 'LIO-trip-history.4',
            conversation_id: 'lio-dialogue-' + '3'.repeat(32),
            next_before: null,
            current: null,
            history: [],
          };
        }
        if (op === 'journey') {
          return {
            version: 'journey.1',
            journey: { state: 'active', journey_id: 'j-rec-1' },
            trip: null,
            proposals: [{ proposal_ref: 'prop-1', summary: 'Swap afternoon museum', ops: [{ op: 0 }] }],
          };
        }
        if (op === 'decline') {
          capturedActionId = opts.body.client_action_id;
          throw new Error('simulated network drop');
        }
        if (op === 'action') {
          assert.equal(opts.query.id, capturedActionId);
          return { action_id: capturedActionId, state: 'saved' };
        }
        throw new Error('unexpected op ' + op);
      },
    });
    await jReconcile.refresh();
    const declineBtn = root.findAll((n) => n.tagName === 'BUTTON' && n.textContent === 'Decline suggestion')[0];
    assert.ok(declineBtn);
    declineBtn.click();
    await new Promise((r) => setTimeout(r, 20));
    assert.ok(capturedActionId && capturedActionId.startsWith('app-'));
    assert.ok(reqLog.some((r) => r.op === 'action' && r.opts.query.id === capturedActionId));
    assert.equal(storage.getItem('g2c.web.journey.sid-rec-1'), null); // settled cleanly after server receipt
    jReconcile.destroy({ clearPending: true });

    // 7d) Cleanup confirm_unknown -> progress returns phase='prepared' -> user can return to confirm SAME operation
    const dialog = doc.createElement('dialog');
    const regDigest = 'c'.repeat(64);
    let stepIdx = 0;
    const cleanupCtrl = createAccountCleanupController({
      doc,
      dialogEl: dialog,
      getSession: () => ({ authenticated: true, session_id: 'sid-prep-return' }),
      getLocale: () => 'en',
      storage,
      request: async (op) => {
        stepIdx += 1;
        if (stepIdx === 1 && op === 'cleanup-prepare') {
          return {
            version: 'CLEANUP-API@1',
            operation_id: 'op-same-1',
            phase: 'prepared',
            registry_digest: regDigest,
            revision: 0,
            confirmation: DELETE_CONFIRMATION_LITERAL,
          };
        }
        if (stepIdx === 2 && op === 'cleanup-confirm') {
          const err = new Error('503');
          err.status = 503;
          err.data = { retry: 'reconcile_original' };
          throw err;
        }
        if (stepIdx === 3 && op === 'cleanup-progress') {
          return {
            version: 'CLEANUP-API@1',
            operation_id: 'op-same-1',
            phase: 'prepared',
            status: 'awaiting_confirmation',
            revision: 0,
            steps: [],
            business_access: 'unchanged',
          };
        }
        throw new Error('unexpected ' + op);
      },
    });
    cleanupCtrl.open();
    await cleanupCtrl.startPrepare();
    const ack = dialog.findById('account-delete-ack');
    const inp = dialog.findById('account-delete-confirm-input');
    ack.checked = true;
    ack.dispatchEvent({ type: 'change', target: ack });
    inp.value = DELETE_CONFIRMATION_LITERAL;
    inp.dispatchEvent({ type: 'input', target: inp });
    await cleanupCtrl.submitConfirmation();
    assert.equal(cleanupCtrl.state.stage, 'confirm_unknown');
    await cleanupCtrl.checkProgress();
    assert.equal(cleanupCtrl.state.stage, 'progress');
    const returnBtn = dialog.findById('account-delete-return-confirm');
    assert.ok(returnBtn, 'prepared progress should allow returning to final confirmation of the same operation');
    returnBtn.click();
    assert.equal(cleanupCtrl.state.stage, 'confirm');
    assert.equal(cleanupCtrl.state.operationId, 'op-same-1');

    // 7e) P1-1: status='blocked' followed by page reload MUST NOT deadlock on blank progress modal!
    const blockedStorage = createMemoryStorage();
    const blockedDialog1 = doc.createElement('dialog');
    const blockedCtrl1 = createAccountCleanupController({
      doc,
      dialogEl: blockedDialog1,
      getSession: () => ({ authenticated: true, session_id: 'sid-blocked-1' }),
      getLocale: () => 'en',
      storage: blockedStorage,
      request: async (op) => {
        if (op === 'cleanup-prepare') {
          return {
            version: 'CLEANUP-API@1',
            operation_id: 'op-blocked-1',
            phase: 'prepared',
            registry_digest: regDigest,
            revision: 0,
            confirmation: DELETE_CONFIRMATION_LITERAL,
          };
        }
        if (op === 'cleanup-confirm') {
          return {
            version: 'CLEANUP-API@1',
            operation_id: 'op-blocked-1',
            phase: 'prepared',
            status: 'blocked',
            revision: 0,
            steps: [{ target: 'business/message', state: 'blocked' }],
            business_access: 'unchanged',
          };
        }
        throw new Error('unexpected ' + op);
      },
    });
    blockedCtrl1.open();
    await blockedCtrl1.startPrepare();
    const bAck = blockedDialog1.findById('account-delete-ack');
    const bInp = blockedDialog1.findById('account-delete-confirm-input');
    bAck.checked = true;
    bAck.dispatchEvent({ type: 'change', target: bAck });
    bInp.value = DELETE_CONFIRMATION_LITERAL;
    bInp.dispatchEvent({ type: 'input', target: bInp });
    await blockedCtrl1.submitConfirmation();
    assert.equal(blockedCtrl1.state.stage, 'progress');
    // Non-revoked progress exposes Back button to overview (P2-3)
    assert.ok(blockedDialog1.findById('account-delete-back-overview'));

    // Simulate full browser reload with the persisted storage (in-memory progress is now null!)
    const blockedDialog2 = doc.createElement('dialog');
    const blockedCtrl2 = createAccountCleanupController({
      doc,
      dialogEl: blockedDialog2,
      getSession: () => ({ authenticated: true, session_id: 'sid-blocked-1' }),
      getLocale: () => 'en',
      storage: blockedStorage,
      request: async () => {
        throw new Error('should not auto-fetch on open');
      },
    });
    blockedCtrl2.open();
    assert.equal(blockedCtrl2.state.stage, 'confirm_unknown');
    assert.ok(
      blockedDialog2.findById('account-delete-reconcile-confirm'),
      'reloaded modal after blocked status must render recovery action, never blank dialog',
    );

    // 7f) P2-3: Cross-device lookup (non-revoked) exposes Back to overview and closing resets to overview
    const crossDialog = doc.createElement('dialog');
    const crossCtrl = createAccountCleanupController({
      doc,
      dialogEl: crossDialog,
      getSession: () => ({ authenticated: true, session_id: 'sid-cross-ui' }),
      getLocale: () => 'zh',
      storage: createMemoryStorage(),
      request: async (op) => {
        assert.equal(op, 'cleanup-progress');
        return {
          version: 'CLEANUP-API@1',
          operation_id: 'op-app-cross-1',
          status: 'awaiting_revocation',
          revision: 1,
          steps: [{ target: 'business/message', state: 'pending' }],
        };
      },
    });
    crossCtrl.open();
    await crossCtrl.checkProgress('op-app-cross-1');
    assert.equal(crossCtrl.state.stage, 'progress');
    assert.match(crossDialog.textContent, /等待终止账号访问权限/);
    assert.match(crossDialog.textContent, /滚动 30 天备份/);
    assert.ok(crossDialog.findById('account-delete-back-overview'));
    crossCtrl.cancelAndClose();
    crossCtrl.open();
    assert.equal(crossCtrl.state.stage, 'overview');

    // 7g) P1-3: journey.js forwards exact 409 stale_session & 403 ACCOUNT_RETIRED error objects to onUnauthorized(err)
    const unauthErrors = [];
    for (const [status, data] of [
      [409, { error: 'stale_session' }],
      [403, { error: { code: 'ACCOUNT_RETIRED' } }],
      [401, { error: 'session_required' }],
    ]) {
      const j = createJourney({
        root,
        locale: () => 'en',
        accountKey: 'sid-err-' + status,
        getConversation: () => 'lio-dialogue-' + '4'.repeat(32),
        onUnauthorized: (err) => unauthErrors.push(err),
        request: async () => {
          const e = new Error('auth error');
          e.status = status;
          e.data = data;
          throw e;
        },
      });
      await j.refresh();
      j.destroy({ clearPending: true });
    }
    assert.equal(unauthErrors.length, 3);
    assert.equal(unauthErrors[0].status, 409);
    assert.equal(unauthErrors[0].data.error, 'stale_session');
    assert.equal(unauthErrors[1].status, 403);
    assert.equal(unauthErrors[1].data.error.code, 'ACCOUNT_RETIRED');
    assert.equal(unauthErrors[2].status, 401);
  } finally {
    delete globalThis.document;
    delete globalThis.sessionStorage;
  }
});

// ===========================================================================
// 8. Wiring Integrity Audit (chat.js, provider-login.js, forbidden-file guard)
// ===========================================================================

test('chat.js and provider-login.js wire isolation, draft recovery, receipt validation, and account deletion cleanly', () => {
  const chatSrc = fs.readFileSync(path.join(WEB_DIR, 'chat/chat.js'), 'utf8');
  const providerLoginSrc = fs.readFileSync(path.join(WEB_DIR, 'chat/provider-login.js'), 'utf8');

  for (const symbol of [
    'DraftRecoveryVault',
    'purgeAccountStorage',
    'validateMessageReceipt',
    'isAuthRevocationError',
    'createAccountCleanupController',
    'x-chat-account-tag',
    'toLegacyWireLocale(locale)',
    'onUnauthorized: (err) => sessionLost(err || new ApiError(401, {}), n)',
    "if (pending && statusKey !== 'mismatch') refresh();",
  ]) {
    assert.ok(chatSrc.includes(symbol), `web/chat/chat.js missing required hardening symbol: ${symbol}`);
  }
  assert.ok(
    providerLoginSrc.includes('purgeAccountStorage'),
    'web/chat/provider-login.js must purge prior account storage on provider sign-in',
  );
  // Ensure new user-facing copy added to chat.js passes permitsText
  for (const snippet of [
    'Your session expired. Sign in again with the same account to keep editing your unsent draft.',
    'Your unsent draft was restored. Send it when ready.',
    '登录已过期。请用同一账号重新登录，系统将为你保留未发送的草稿。',
    '已恢复你此前未发送的草稿，可继续编辑或发送。',
  ]) {
    assert.equal(permitsText(snippet), true, `chat.js copy failed permitsText: ${snippet}`);
  }
});
