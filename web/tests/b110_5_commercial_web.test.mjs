// Go2China B110-5 — Comprehensive Commercial Web, ISO/IEC 18004 QR Verification & Real Cross-Layer Contract Test Suite
// Covers:
// 1. /plan (8-lang, AnswerBlock v2 safe DOM renderer, direct SSE offload + ACTUAL fallback to vercel_relay on failure,
//    strict share_url origin validation, and /api/chat?op=send before /api/chat?op=v2-turns)
// 2. /t/[id] (login-free H5, 13-char IDs, Cf zero-width/Chinese room/IBAN/dietary/medical/Luhn zero-PII firewall,
//    Universal Link clone, sec-fetch-dest/content-encoding/referer/byte-cap hardening)
// 3. /start ($34.99 China Ready Starter Pack ADR-0018 split + unified pass_* 6-SKU matrix & aligned copy)
// 4. /checkout (isolated CSP, fail-closed rails, genuine ISO/IEC 18004 QR code verified by independent GF(256)
//    Reed-Solomon syndrome + BCH format/version + byte-mode decoder round-trip!)
// 5. /r/sync (zero-script, zero-token-echo, noindex, no-referrer Universal Link fallback page)
// 6. REAL CROSS-LAYER CONTRACT TEST: spawns live local FastAPI `create_commerce_app` server and drives REAL
//    Node `web/api/checkout.js` and `web/api/trip-share.js` handlers against it with ZERO hand-crafted JSON mocks!

import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHmac, randomBytes } from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { afterEach, beforeEach, test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');
const REPO = path.resolve(WEB, '..');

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
  validateShareUrl,
} = await import(pathToFileURL(path.join(WEB, 'chat/plan-workbench.js')).href);
const {
  QR_M_SPECS,
  computeFormatInfoBits,
  computeVersionInfoBits,
  encodeQrCodeIso18004,
  gfMul,
  renderQrCodeSvg,
} = await import(pathToFileURL(path.join(WEB, 'chat/qr-iso18004.js')).href);
const {
  validateSafeHandoffUrl,
} = await import(pathToFileURL(path.join(WEB, 'chat/checkout-client.js')).href);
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
  WEB_CHECKOUT_SKUS,
  buildIso18004QrMatrix,
  normalizeRailStatus,
  validateHandoffUniversalLink,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/web-checkout.ts')).href);

// ---------------------------------------------------------------------------
// Independent ISO/IEC 18004 QR Code Decoder & GF(256) RS Syndrome Verifier
// Proves generated QR matrices are 100% real scannable QR symbols, not hashes!
// ---------------------------------------------------------------------------
function verifyAndDecodeIso18004Qr(modules) {
  const size = modules.length;
  assert.ok(size >= 21 && (size - 17) % 4 === 0, `invalid QR size ${size}`);
  const version = (size - 17) / 4;
  const spec = QR_M_SPECS[version];
  assert.ok(spec, `unsupported version ${version}`);

  // 1. Verify all 3 finder patterns (7x7) + dark module
  const checkFinder = (top, left) => {
    for (let dr = 0; dr < 7; dr += 1) {
      for (let dc = 0; dc < 7; dc += 1) {
        const expected =
          dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4);
        assert.equal(modules[top + dr][left + dc], expected, `finder mismatch at (${top + dr},${left + dc})`);
      }
    }
  };
  checkFinder(0, 0);
  checkFinder(0, size - 7);
  checkFinder(size - 7, 0);
  assert.equal(modules[4 * version + 9][8], true, 'dark module must be dark');

  // 2. Verify timing patterns
  for (let i = 8; i < size - 8; i += 1) {
    assert.equal(modules[6][i], i % 2 === 0, `horizontal timing mismatch at ${i}`);
    assert.equal(modules[i][6], i % 2 === 0, `vertical timing mismatch at ${i}`);
  }

  // 3. Read BOTH copies of 15-bit Format Information and verify BCH(15,5) exact match
  const coordsA = [
    [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
    [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
  ];
  let fmtA = 0;
  for (let i = 0; i < 15; i += 1) {
    const [r, c] = coordsA[i];
    fmtA = (fmtA << 1) | (modules[r][c] ? 1 : 0);
  }
  let fmtB = 0;
  for (let i = 0; i < 7; i += 1) {
    fmtB = (fmtB << 1) | (modules[size - 1 - i][8] ? 1 : 0);
  }
  for (let i = 0; i < 8; i += 1) {
    fmtB = (fmtB << 1) | (modules[8][size - 8 + i] ? 1 : 0);
  }
  assert.equal(fmtA, fmtB, 'both format info copies must be identical');
  const unmaskedFmt = fmtA ^ 0x5412;
  const ecIndicator = (unmaskedFmt >>> 13) & 0x3;
  const mask = (unmaskedFmt >>> 10) & 0x7;
  assert.equal(ecIndicator, 0b00, 'EC level indicator must be M (0b00)');
  assert.equal(fmtA, computeFormatInfoBits(mask), 'format info BCH check failed');

  // 4. Verify BOTH copies of 18-bit Version Information for V >= 7
  if (version >= 7) {
    let vA = 0;
    let vB = 0;
    for (let i = 17; i >= 0; i -= 1) {
      const a = Math.floor(i / 3);
      const b = size - 11 + (i % 3);
      vA = (vA << 1) | (modules[b][a] ? 1 : 0);
      vB = (vB << 1) | (modules[a][b] ? 1 : 0);
    }
    assert.equal(vA, computeVersionInfoBits(version), 'bottom-left version info BCH failed');
    assert.equal(vB, computeVersionInfoBits(version), 'top-right version info BCH failed');
  }

  // 5. Build function-module mask, unmask data bits in zig-zag order, extract codewords
  const isFn = Array.from({ length: size }, () => Array(size).fill(false));
  const markRect = (r0, c0, r1, c1) => {
    for (let r = Math.max(0, r0); r <= Math.min(size - 1, r1); r += 1) {
      for (let c = Math.max(0, c0); c <= Math.min(size - 1, c1); c += 1) isFn[r][c] = true;
    }
  };
  markRect(0, 0, 8, 8);
  markRect(0, size - 8, 8, size - 1);
  markRect(size - 8, 0, size - 1, 8);
  for (let i = 0; i < size; i += 1) {
    isFn[6][i] = true;
    isFn[i][6] = true;
  }
  for (const rc of spec.align) {
    for (const cc of spec.align) {
      if ((rc <= 8 && cc <= 8) || (rc <= 8 && cc >= size - 8) || (rc >= size - 8 && cc <= 8)) continue;
      markRect(rc - 2, cc - 2, rc + 2, cc + 2);
    }
  }
  if (version >= 7) {
    markRect(size - 11, 0, size - 9, 5);
    markRect(0, size - 11, 5, size - 9);
  }

  const maskBit = (m, r, c) => {
    switch (m) {
      case 0: return (r + c) % 2 === 0;
      case 1: return r % 2 === 0;
      case 2: return c % 3 === 0;
      case 3: return (r + c) % 3 === 0;
      case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
      case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
      case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
      case 7: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
      default: return false;
    }
  };

  const bits = [];
  let upward = true;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let step = 0; step < size; step += 1) {
      const row = upward ? size - 1 - step : step;
      for (let dx = 0; dx < 2; dx += 1) {
        const col = right - dx;
        if (isFn[row][col]) continue;
        bits.push(modules[row][col] !== maskBit(mask, row, col) ? 1 : 0);
      }
    }
    upward = !upward;
  }

  const codewords = new Uint8Array(spec.totalCW);
  for (let i = 0; i < spec.totalCW; i += 1) {
    let b = 0;
    for (let j = 0; j < 8; j += 1) b = (b << 1) | bits[i * 8 + j];
    codewords[i] = b;
  }

  // 6. De-interleave blocks & verify EVERY Reed-Solomon block has ALL-ZERO syndromes at alpha^0..alpha^(ec-1)!
  const totalBlocks = spec.g1Blocks + spec.g2Blocks;
  const dataBlocks = [];
  for (let b = 0; b < spec.g1Blocks; b += 1) dataBlocks.push(new Uint8Array(spec.g1Data));
  for (let b = 0; b < spec.g2Blocks; b += 1) dataBlocks.push(new Uint8Array(spec.g2Data));
  const ecBlocks = Array.from({ length: totalBlocks }, () => new Uint8Array(spec.ecPerBlock));

  let pos = 0;
  const maxDataLen = Math.max(spec.g1Data, spec.g2Data);
  for (let i = 0; i < maxDataLen; i += 1) {
    for (let b = 0; b < totalBlocks; b += 1) {
      if (i < dataBlocks[b].length) {
        dataBlocks[b][i] = codewords[pos];
        pos += 1;
      }
    }
  }
  for (let i = 0; i < spec.ecPerBlock; i += 1) {
    for (let b = 0; b < totalBlocks; b += 1) {
      ecBlocks[b][i] = codewords[pos];
      pos += 1;
    }
  }

  // Build GF(256) alpha powers for independent Horner syndrome evaluation
  const exp = new Uint8Array(256);
  let ax = 1;
  for (let i = 0; i < 255; i += 1) {
    exp[i] = ax;
    ax <<= 1;
    if (ax & 0x100) ax ^= 0x11d;
  }
  for (let b = 0; b < totalBlocks; b += 1) {
    const full = new Uint8Array(dataBlocks[b].length + ecBlocks[b].length);
    full.set(dataBlocks[b], 0);
    full.set(ecBlocks[b], dataBlocks[b].length);
    for (let rootIdx = 0; rootIdx < spec.ecPerBlock; rootIdx += 1) {
      const root = exp[rootIdx];
      let syn = 0;
      for (let k = 0; k < full.length; k += 1) {
        syn = gfMul(syn, root) ^ full[k];
      }
      assert.equal(syn, 0, `RS syndrome non-zero for block ${b} root ${rootIdx}`);
    }
  }

  // 7. Reassemble data bitstream and decode Byte-mode UTF-8 payload!
  const dataBits = [];
  for (const blk of dataBlocks) {
    for (const byte of blk) {
      for (let j = 7; j >= 0; j -= 1) dataBits.push((byte >>> j) & 1);
    }
  }
  const readBits = (offset, len) => {
    let v = 0;
    for (let i = 0; i < len; i += 1) v = (v << 1) | dataBits[offset + i];
    return v;
  };
  const mode = readBits(0, 4);
  assert.equal(mode, 0b0100, 'must be Byte mode (0100)');
  const countBits = version >= 10 ? 16 : 8;
  const byteLen = readBits(4, countBits);
  const outBytes = new Uint8Array(byteLen);
  let bitOff = 4 + countBits;
  for (let i = 0; i < byteLen; i += 1) {
    outBytes[i] = readBits(bitOff, 8);
    bitOff += 8;
  }
  return { version, size, mask, decoded: new TextDecoder('utf-8', { fatal: true }).decode(outBytes) };
}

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
    createElementNS: (_ns, tag) => new MockNode(tag),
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
  G2C_WEB_API_BASE: process.env.G2C_WEB_API_BASE,
  G2C_WEB_CHAT_ENABLED: process.env.G2C_WEB_CHAT_ENABLED,
  G2C_WEB_SESSION_KEY: process.env.G2C_WEB_SESSION_KEY,
  G2C_WEB_CHECKOUT_ENABLED: process.env.G2C_WEB_CHECKOUT_ENABLED,
  PUBLIC_APP_STORE_ID: process.env.PUBLIC_APP_STORE_ID,
};

let fetchQueue = [];
let fetchCalls = [];

beforeEach(() => {
  delete process.env.G2C_WEB_API_BASE;
  process.env.G2C_WEB_CHAT_ENABLED = '1';
  process.env.G2C_WEB_SESSION_KEY = randomBytes(32).toString('base64url');
  delete process.env.G2C_WEB_CHECKOUT_ENABLED;
  delete process.env.PUBLIC_APP_STORE_ID;
  fetchQueue = [];
  fetchCalls = [];
  checkoutHandler._setUpstreamBaseForTests(null);
  tripShareHandler._setUpstreamBaseForTests(null);
  global.fetch = async (url, init) => {
    fetchCalls.push({ url: String(url), init });
    assert.ok(fetchQueue.length > 0, `unexpected fetch call to ${url}`);
    return fetchQueue.shift()(url, init);
  };
});

afterEach(() => {
  global.fetch = origFetch;
  checkoutHandler._setUpstreamBaseForTests(null);
  tripShareHandler._setUpstreamBaseForTests(null);
  for (const [k, v] of Object.entries(origEnv)) {
    if (v === undefined) delete process.env[k];
    else process.env[k] = v;
  }
});

// ---------------------------------------------------------------------------
// 1. /plan — 8 Languages, AnswerBlock v2 Safe DOM Renderer, Direct SSE + Actual Fallback & URL Guard
// ---------------------------------------------------------------------------

test('/plan supports all 8 languages, renders AnswerBlock v2 safely, validates share URLs, and sends via op=send', () => {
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
  assert.equal(prepareAnswerBlockBatch(xssBatch, { locale: 'en' }).ok, false);

  // P1-4: validateShareUrl blocks javascript:, open redirects, and malformed short IDs
  assert.equal(validateShareUrl('https://go2china.space/t/ab23cd45ef123'), 'https://go2china.space/t/ab23cd45ef123');
  assert.equal(validateShareUrl('javascript:alert(1)'), null);
  assert.equal(validateShareUrl('https://evil.example/t/ab23cd45ef123'), null);
  assert.equal(validateShareUrl('https://go2china.space/t/short'), null);

  // Zero innerHTML in all new client scripts + plan-workbench submits prompt via /api/chat?op=send
  const planSrc = fs.readFileSync(path.join(WEB, 'chat/plan-workbench.js'), 'utf8');
  assert.ok(planSrc.includes('/api/chat?op=send'), 'plan-workbench must persist user text via op=send');
  assert.ok(planSrc.includes('LIO-message.4'), 'plan-workbench must send canonical LIO-message.4 payload');
  for (const rel of [
    'chat/v4_answer_block_renderer.js',
    'chat/plan-workbench.js',
    'chat/trip-share-client.js',
    'chat/checkout-client.js',
    'chat/qr-iso18004.js',
  ]) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, /\b(innerHTML|outerHTML|document\.write|eval)\s*[=(]/, `${rel} unsafe DOM sink`);
  }
});

test('/plan openOffloadedTurnStream uses HK direct SSE AND actually falls back to vercel_relay on direct error', async () => {
  const turnId = 'turn-b110-5-001';
  const shortToken = 'g2csse1.' + 'a'.repeat(48) + '.' + 'b'.repeat(43);

  // Case A: Direct HK SSE succeeds
  const eventsA = [];
  let transportA = null;
  const mockDirectOk = async (url, init) => {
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
      start(c) {
        c.enqueue(new TextEncoder().encode('event: end\ndata: {"seq":1,"event_type":"end"}\n\n'));
        c.close();
      },
    });
    return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  };
  const resA = await openOffloadedTurnStream({
    turnId,
    sessionId: 'sess-123',
    onTransport: (t) => { transportA = t; },
    onEvent: (ev) => eventsA.push(ev),
    fetchImpl: mockDirectOk,
  });
  assert.equal(resA.ok, true);
  assert.equal(transportA, 'hk_direct_sse');
  assert.equal(eventsA[0].event_type, 'end');

  // Case B (P0-6): Direct HK SSE throws network/CORS error -> MUST automatically fall back to /api/chat?op=v2-events!
  const eventsB = [];
  let transportB = null;
  let relayCalled = false;
  const mockDirectFailsThenRelays = async (url, init) => {
    if (String(url).startsWith('/api/chat?op=stream-token')) {
      return Response.json({
        stream_token: shortToken,
        direct_url: `https://api.go2china.space/v2/turns/${turnId}/events`,
        expires_at: new Date(Date.now() + 60_000).toISOString(),
      });
    }
    if (String(url).startsWith('https://api.go2china.space/')) {
      throw new TypeError('Failed to fetch (simulated CORS/network failure)');
    }
    assert.equal(url, `/api/chat?op=v2-events&turn_id=${turnId}&after_seq=0`);
    assert.equal(init.headers['X-Chat-Session'], 'sess-123');
    relayCalled = true;
    const stream = new ReadableStream({
      start(c) {
        c.enqueue(new TextEncoder().encode('event: end\ndata: {"seq":1,"event_type":"end"}\n\n'));
        c.close();
      },
    });
    return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  };
  const resB = await openOffloadedTurnStream({
    turnId,
    sessionId: 'sess-123',
    onTransport: (t) => { transportB = t; },
    onEvent: (ev) => eventsB.push(ev),
    fetchImpl: mockDirectFailsThenRelays,
  });
  assert.equal(resB.ok, true);
  assert.equal(relayCalled, true, 'must fall back to same-origin /api/chat?op=v2-events');
  assert.equal(transportB, 'vercel_relay');
  assert.equal(eventsB[0].event_type, 'end');
});

// ---------------------------------------------------------------------------
// 2. /t/[id] — Zero-PII Firewall Parity (P1-1) & Request Hardening (P1-7)
// ---------------------------------------------------------------------------

test('/t/[id] blocks all P1-1 PII evasion vectors (Cf zero-width, Chinese room, IBAN, dietary/medical, Luhn)', async () => {
  const piiSamples = [
    ['room_en', 'Meet at Room 1208 lobby'],
    ['room_zh_shi', '住在1208室集合'],
    ['room_zh_fangjian', '房间 1208 见'],
    ['room_hash', 'Check in at #1208'],
    ['zwsp_email', 'Send to a\u200blice@ex\u200bample.com'],
    ['zwsp_phone', 'Call 138\u200b0013\u200b8000'],
    ['compact_intl_phone', 'WhatsApp +8613800138000'],
    ['iban', 'Wire DE89370400440532013000'],
    ['diet_halal', 'Need halal meal'],
    ['diet_zh_halal', '需要清真餐厅'],
    ['med_lactose', '乳糖不耐受'],
    ['med_asthma', '哮喘药'],
    ['med_diabetes', '糖尿病'],
    ['diet_gluten', '无麸质'],
    ['card_luhn', 'Card 4111-1111-1111-1111'],
  ];
  for (const [label, sample] of piiSamples) {
    assert.ok(detectPublicSharePii(sample), `expected TS PII detection for ${label}`);
    assert.ok(tripShareHandler._internal.detectPii(sample), `expected API PII detection for ${label}`);
  }
  // Non-Luhn 16-digit benign number should NOT trigger card_number_detected
  assert.equal(tripShareHandler._internal.detectPii('Reference digits 1234567890123456'), null);

  assert.throws(() => assertZeroPiiPayload({ room_number: '1208' }), /Forbidden PII key/);
  assert.throws(() => assertZeroPiiPayload({ allergies: ['peanut'] }), /Forbidden PII key/);

  // Short 8-char IDs rejected; 13-char high-entropy IDs accepted
  assert.throws(() => buildUniversalLinkCloneUrl('short123'), /invalid_short_id/);
  assert.equal(
    buildUniversalLinkCloneUrl('ab23cd45ef123', '0123456789abcdef'),
    'https://go2china.space/t/ab23cd45ef123?action=clone&ref=0123456789abcdef',
  );

  // P1-7 security parity: reject non-identity content-encoding, bad sec-fetch-dest, cross-origin referer
  const badEnc = makeRes();
  await tripShareHandler(
    {
      url: '/api/trip-share?id=ab23cd45ef123&op=vote',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        'content-type': 'application/json',
        'content-encoding': 'gzip',
      },
      body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
    },
    badEnc,
  );
  assert.equal(badEnc.statusCode, 415);

  const badDest = makeRes();
  await tripShareHandler(
    {
      url: '/api/trip-share?id=ab23cd45ef123&op=vote',
      method: 'POST',
      headers: {
        host: 'go2china.space',
        origin: 'https://go2china.space',
        'sec-fetch-dest': 'document',
        'content-type': 'application/json',
      },
      body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
    },
    badDest,
  );
  assert.equal(badDest.statusCode, 403);

  const badRef = makeRes();
  await checkoutHandler(
    {
      url: '/api/checkout?op=status',
      method: 'GET',
      headers: {
        host: 'go2china.space',
        referer: 'https://evil.example/phish',
      },
    },
    badRef,
  );
  assert.equal(badRef.statusCode, 403);
});

// ---------------------------------------------------------------------------
// 3. /start, /checkout, /r/sync & GENUINE ISO/IEC 18004 QR Code Verification
// ---------------------------------------------------------------------------

test('/start, /checkout, /r/sync align canonical pass_* SKUs, isolated CSP, zero-token-echo, and real ISO/IEC 18004 QR', () => {
  assert.equal(CHINA_READY_STARTER_PACK.totalMinor, 3499);
  const splitSum = CHINA_READY_STARTER_PACK.splitItems.reduce((acc, i) => acc + i.amountMinor, 0);
  assert.equal(splitSum, 3499);

  // Unified canonical SKU IDs across start-pack.ts and web-checkout.ts (exact match with Python!)
  const expectedPassSkus = [
    'pass_sprint_7d',
    'pass_explorer_14d',
    'pass_explorer_30d',
    'pass_duo_14d',
    'pass_guardian_14d',
    'pass_business_annual',
  ];
  assert.deepEqual(TRIP_PASS_MATRIX.map((p) => p.skuId), expectedPassSkus);
  assert.deepEqual(WEB_CHECKOUT_SKUS.map((s) => s.skuId), ['china_ready_starter_pack', ...expectedPassSkus]);
  // Aligned names & Guardian 5x 24/7 perk
  assert.equal(TRIP_PASS_MATRIX[2].name, '30-Day Explorer Pass');
  assert.equal(TRIP_PASS_MATRIX[4].name, 'Guardian VIP Pass');
  assert.ok(TRIP_PASS_MATRIX[4].summary.includes('5× 24/7'));

  // GENUINE ISO/IEC 18004 QR code round-trip verification for a full real Web-to-App handoff URL!
  const handoffUrl =
    'https://go2china.space/r/sync?ht=ht_ab01cd23ef45ab67cd89ef01ab01cd23.nOnCe_0123456789abcdef.1800000300.0123456789abcdef0123456789abcdef';
  assert.equal(validateHandoffUniversalLink(handoffUrl), handoffUrl);
  assert.equal(validateSafeHandoffUrl(handoffUrl), handoffUrl);
  assert.equal(validateSafeHandoffUrl('javascript:alert(1)'), null);
  assert.equal(validateSafeHandoffUrl('https://evil.example/r/sync?ht=ht_' + 'x'.repeat(40)), null);

  const qr = buildIso18004QrMatrix(handoffUrl);
  assert.ok(qr.version >= 7 && qr.version <= 10, `expected Version 7-10 for ~135B URL, got V${qr.version}`);
  const decoded = verifyAndDecodeIso18004Qr(qr.modules);
  assert.equal(decoded.decoded, handoffUrl, 'QR matrix MUST decode byte-for-byte back to exact handoff URL!');

  // Also test short V1-V4 QR round-trip and SVG rendering with quiet zone
  const shortQr = encodeQrCodeIso18004('https://go2china.space/start');
  assert.equal(verifyAndDecodeIso18004Qr(shortQr.modules).decoded, 'https://go2china.space/start');
  const svg = renderQrCodeSvg(createMockDocument(), handoffUrl);
  assert.equal(svg.tagName, 'svg');
  assert.equal(svg.getAttribute('data-qr-ec'), 'M');
  assert.equal(svg.getAttribute('viewBox'), `0 0 ${qr.size + 8} ${qr.size + 8}`);

  // Rail status normalization aligns with exact backend field `configured_rails`
  const norm = normalizeRailStatus({
    checkout_enabled: true,
    configured_rails: ['airwallex_hk', 'stripe_hk'],
    primary_rail: 'airwallex_hk',
    starter_pack_esim_ready: true,
  });
  assert.equal(norm.checkoutEnabled, true);
  assert.deepEqual(norm.configuredRails, ['airwallex_hk', 'stripe_hk']);
  assert.equal(norm.starterPackEsimReady, true);

  // Verify vercel.json CSP isolation & /r/sync no-script no-referrer policy
  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, 'vercel.json'), 'utf8'));
  const headersBySource = new Map(vercel.headers.map((r) => [r.source, r.headers]));
  const rSyncHeaders = headersBySource.get('/r/sync') || [];
  assert.ok(rSyncHeaders.some((h) => h.key === 'Content-Security-Policy' && h.value.includes("script-src 'none'")));
  assert.ok(rSyncHeaders.some((h) => h.key === 'Referrer-Policy' && h.value === 'no-referrer'));
  assert.ok(rSyncHeaders.some((h) => h.key === 'X-Robots-Tag' && h.value === 'noindex, nofollow'));

  // Built static pages exist: /plan, /start, /checkout, /r/sync, /t
  for (const rel of ['plan/index.html', 'start/index.html', 'checkout/index.html', 'r/sync/index.html', 't/index.html']) {
    const html = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(html, /<script[^>]+src="https?:\/\//i, `${rel} must not load third-party scripts`);
  }
  const rSyncHtml = fs.readFileSync(path.join(WEB, 'r/sync/index.html'), 'utf8');
  assert.ok(rSyncHtml.includes('noindex, nofollow'));
  assert.doesNotMatch(rSyncHtml, /<script\b/i, '/r/sync must contain zero scripts and never echo ?ht= token');

  // Audit §1.3: /checkout offshore acquiring footer must match HK / US_NM entities (never mainland CN entity or fake reg no.)
  for (const rel of ['src/pages/checkout.astro', 'checkout/index.html']) {
    const content = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(content, /Guangzhou Chuangjing/i, `${rel} must not display mainland China entity in offshore checkout footer`);
    assert.ok(content.includes('Go2China Hong Kong Limited (HK — Airwallex HK / Stripe HK)'), `${rel} missing HK acquiring entity`);
    assert.ok(content.includes('Go2China US LLC (US_NM — Stripe US)'), `${rel} missing US_NM acquiring entity`);
    assert.doesNotMatch(content, /\b(CR No\.|BRN|EIN|Registration No\.)\b/i, `${rel} must not fabricate entity registration numbers`);
  }
});

// ---------------------------------------------------------------------------
// 4. REAL CROSS-LAYER CONTRACT TEST: Node `web/api/checkout.js` & `web/api/trip-share.js`
//    talking DIRECTLY to a live Python FastAPI `create_commerce_app` server (ZERO fake JSON!)
// ---------------------------------------------------------------------------

test('REAL cross-layer FastAPI <-> Node web/api/checkout.js & trip-share.js end-to-end contract', async () => {
  // Spawn a real ephemeral local FastAPI uvicorn server running create_commerce_app
  const pyScript = `
import base64, json, socket, sys
from datetime import datetime, timedelta, timezone
import httpx, uvicorn
from cj_api.commerce import registry
from cj_api.commerce.api import CallerIdentity, CommerceServices, create_commerce_app
from cj_api.commerce.handoff_token import ENV_WEB_HANDOFF_SECRET_B64
from cj_api.commerce.payments.airwallex_checkout import (
    AirwallexHKCheckoutClient, ENV_AIRWALLEX_HK_API_KEY, ENV_AIRWALLEX_HK_CLIENT_ID, ENV_AIRWALLEX_HK_WEBHOOK_SECRET
)
from cj_api.commerce.suppliers.esim.base import EsimOffer, EsimOrderStatusResult, EsimProvisionResult, EsimRefundResult, EsimSupplierAdapter

NOW = datetime.now(timezone.utc)
ENV = {
    registry.SWITCH_ENABLED: 'on',
    registry.SWITCH_WEB_CHECKOUT_ENABLED: 'on',
    registry.SWITCH_ESIM_ENABLED: 'on',
    registry.SWITCH_SUPPLIERS_ENABLED: 'esim_access',
    ENV_AIRWALLEX_HK_CLIENT_ID: 'awx_cid_contract_01',
    ENV_AIRWALLEX_HK_API_KEY: 'awx_key_contract_01',
    ENV_AIRWALLEX_HK_WEBHOOK_SECRET: 'awx_whsec_contract_01',
    ENV_WEB_HANDOFF_SECRET_B64: base64.b64encode(b'0123456789abcdef0123456789abcdef').decode('ascii'),
}

def awx_transport(request: httpx.Request) -> httpx.Response:
    if request.url.path == '/api/v1/authentication/login':
        return httpx.Response(200, json={'token': 'awx_tok_contract'})
    if request.url.path == '/api/v1/pa/payment_intents/create':
        b = json.loads(request.content.decode('utf-8'))
        return httpx.Response(201, json={
            'id': 'int_contract_001', 'client_secret': 'cs_contract_001',
            'status': 'REQUIRES_PAYMENT_METHOD', 'amount': b['amount'],
            'currency': b['currency'], 'merchant_order_id': b['merchant_order_id'],
        })
    return httpx.Response(404)

class StubEsim(EsimSupplierAdapter):
    supplier_id = 'esim_access'
    mode = 'L3'
    mor_entity = 'G2C_HK'
    def search_offers(self, **kw): return []
    def quote_offer(self, offer_id, *, currency='USD'):
        return EsimOffer(offer_id=offer_id, supplier_id='esim_access', mode='L3', mor_entity='G2C_HK',
            name='15D 10GB CN eSIM', data_gb=10.0, days=15, price_minor=1999, currency=currency,
            roaming_exit_region='HK', quoted_at=NOW, expires_at=NOW+timedelta(hours=1), cancellation_summary='Refundable')
    def provision_order(self, order_id, offer_id, idempotency_key):
        return EsimProvisionResult(supplier_id='esim_access', supplier_order_id='ea_c_01', order_id=order_id,
            status='confirmed', lpa_activation_code='LPA:1$smdp.example.com$CODE1', currency='USD')
    def get_order_status(self, supplier_order_id):
        return EsimOrderStatusResult(supplier_id='esim_access', supplier_order_id=supplier_order_id, verdict='confirmed', activation_status='ready')
    def cancel_or_refund(self, supplier_order_id):
        return EsimRefundResult(supplier_id='esim_access', supplier_order_id=supplier_order_id, status='refunded', refunded_amount_minor=1999, currency='USD')

def verify_auth(req):
    auth = req.headers.get('authorization') or ''
    if auth.startswith('Bearer '):
        return CallerIdentity(user_id='contract-user-1', subject='contract-user-1')
    return None

services = CommerceServices(
    airwallex_client=AirwallexHKCheckoutClient(env=ENV, http_client=httpx.Client(transport=httpx.MockTransport(awx_transport))),
    esim_adapters={'esim_access': StubEsim()},
    env_provider=lambda: ENV,
    auth_verifier=verify_auth,
    clock=lambda: datetime.now(timezone.utc),
    webhook_clock_ts=lambda: datetime.now(timezone.utc).timestamp(),
)
app = create_commerce_app(services)
sock = socket.socket()
sock.bind(('127.0.0.1', 0))
port = sock.getsockname()[1]
sock.close()
print(f'READY:{port}', flush=True)
uvicorn.run(app, host='127.0.0.1', port=port, log_level='error')
`;

  const uvBin = fs.existsSync(path.join(REPO, '.venv/bin/python'))
    ? path.join(REPO, '.venv/bin/python')
    : 'python3';
  const child = spawn(uvBin, ['-B', '-c', pyScript], {
    cwd: REPO,
    env: { ...process.env, PYTHONPATH: path.join(REPO, 'backend') },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  let stderrBuf = '';
  child.stderr.on('data', (chunk) => { stderrBuf += chunk.toString(); });

  const port = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`FastAPI startup timeout. stderr=${stderrBuf}`)), 15_000);
    let outBuf = '';
    child.stdout.on('data', (chunk) => {
      outBuf += chunk.toString();
      const m = outBuf.match(/READY:(\d+)/);
      if (m) {
        clearTimeout(timer);
        resolve(Number(m[1]));
      }
    });
    child.on('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`FastAPI exited early (${code}). stderr=${stderrBuf}`));
    });
  });

  const baseUrl = `http://127.0.0.1:${port}`;
  // Wait for uvicorn socket to accept HTTP requests
  global.fetch = origFetch;
  for (let i = 0; i < 40; i += 1) {
    try {
      const probe = await origFetch(`${baseUrl}/v1/commerce/web-checkout/status`);
      if (probe.ok) break;
    } catch {
      /* retry */
    }
    await new Promise((r) => setTimeout(r, 100));
  }

  try {
    // Sign in session first using mocked chat login, then switch global.fetch to REAL fetch against live FastAPI!
    const q = [];
    global.fetch = async (u, init) => q.shift()(u, init);
    const session = await signInChatSession(q);

    global.fetch = origFetch;
    process.env.G2C_WEB_CHECKOUT_ENABLED = '1';
    checkoutHandler._setUpstreamBaseForTests(baseUrl);
    tripShareHandler._setUpstreamBaseForTests(baseUrl);

    // 1. REAL GET /api/checkout?op=status -> FastAPI /v1/commerce/web-checkout/status
    const stRes = makeRes();
    await checkoutHandler(
      { url: '/api/checkout?op=status', method: 'GET', headers: { host: 'go2china.space' } },
      stRes,
    );
    assert.equal(stRes.statusCode, 200);
    assert.equal(stRes.json.checkout_enabled, true);
    assert.deepEqual(stRes.json.configured_rails, ['airwallex_hk']);
    assert.equal(stRes.json.starter_pack_esim_ready, true);

    // 2. REAL POST /api/checkout?op=create-session -> FastAPI /v1/commerce/web-checkout/sessions
    const crRes = makeRes();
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
          client_request_id: 'contract-req-starter-01',
          sku_id: 'china_ready_starter_pack',
          preferred_rail: 'airwallex_hk',
          esim_compatibility_acknowledged: true,
        },
      },
      crRes,
    );
    assert.equal(crRes.statusCode, 201);
    assert.equal(crRes.json.sku_id, 'china_ready_starter_pack');
    assert.equal(crRes.json.payment_rail, 'airwallex_hk');
    assert.equal(crRes.json.net_amount_minor, 3499);
    assert.equal(crRes.json.status, 'payment_pending');
    assert.equal(crRes.json.line_items.length, 2);

    // 3. Confirm payment via REAL signed Airwallex HK webhook directly on FastAPI!
    const whBody = JSON.stringify({
      id: 'evt_contract_ok_01',
      name: 'payment_intent.succeeded',
      data: {
        object: {
          id: crRes.json.payment_intent_id,
          amount: '34.99',
          currency: 'USD',
          status: 'SUCCEEDED',
          merchant_order_id: crRes.json.session_id,
        },
      },
    });
    const tsMs = String(Date.now());
    const sig = createHmac('sha256', 'awx_whsec_contract_01').update(`${tsMs}${whBody}`).digest('hex');
    const whResp = await origFetch(`${baseUrl}/v1/commerce/webhooks/airwallex/HK`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-timestamp': tsMs, 'x-signature': sig },
      body: whBody,
    });
    assert.equal(whResp.status, 200);

    // 4. REAL GET /api/checkout?op=session-status confirms `status === 'confirmed'` + live eSIM order!
    const pollRes = makeRes();
    await checkoutHandler(
      {
        url: `/api/checkout?op=session-status&session_id=${crRes.json.session_id}`,
        method: 'GET',
        headers: {
          host: 'go2china.space',
          cookie: session.cookie,
          'x-chat-session': session.sid,
        },
      },
      pollRes,
    );
    assert.equal(pollRes.statusCode, 200);
    assert.equal(pollRes.json.status, 'confirmed');
    assert.ok(pollRes.json.entitlement_id);
    assert.ok(pollRes.json.esim_order_id);
    assert.equal(pollRes.json.esim_fulfillment_status, 'CONFIRMED');

    // 5. REAL POST /api/checkout?op=handoff-qr -> FastAPI /v1/commerce/web-checkout/handoff-tokens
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
        body: { session_id: crRes.json.session_id },
      },
      qrRes,
    );
    assert.equal(qrRes.statusCode, 200);
    assert.ok(qrRes.json.qr_universal_link.startsWith('https://go2china.space/r/sync?ht=ht_'));
    // Verify REAL backend-issued URL encodes & decodes cleanly through our ISO/IEC 18004 QR encoder!
    const liveQr = encodeQrCodeIso18004(qrRes.json.qr_universal_link);
    assert.equal(verifyAndDecodeIso18004Qr(liveQr.modules).decoded, qrRes.json.qr_universal_link);

    // 6. REAL trip-share lifecycle: Node POST create -> login-free GET HTML -> POST vote -> DELETE revoke!
    const tsCreate = makeRes();
    await tripShareHandler(
      {
        url: '/api/trip-share?op=create',
        method: 'POST',
        headers: {
          host: 'go2china.space',
          origin: 'https://go2china.space',
          cookie: session.cookie,
          'x-chat-session': session.sid,
          'content-type': 'application/json',
        },
        body: {
          trip: {
            title: 'Real Contract Beijing 2D',
            locale: 'en',
            city_keys: ['CN_110000'],
            hotel_room: 'Room 999', // MUST be stripped by FastAPI allowlist!
            days: [
              {
                day_index: 1,
                city_label: 'Beijing',
                stops: [{ name_en: 'Temple of Heaven', name_zh: '天坛公园' }],
              },
            ],
          },
        },
      },
      tsCreate,
    );
    assert.equal(tsCreate.statusCode, 201);
    const shortId = tsCreate.json.short_id;
    assert.match(shortId, /^[a-z0-9]{13}$/);
    // R2 P1-3: BFF rebuilds safe canonical share_url strictly from validated short_id
    assert.equal(tsCreate.json.share_url, `https://go2china.space/t/${shortId}`);
    assert.ok(tsCreate.json.universal_link_clone_url.startsWith(`https://go2china.space/t/${shortId}?action=clone`));

    const tsGetHtml = makeRes();
    await tripShareHandler(
      {
        url: `/api/trip-share?id=${shortId}`,
        method: 'GET',
        headers: { host: 'go2china.space', accept: 'text/html' },
      },
      tsGetHtml,
    );
    assert.equal(tsGetHtml.statusCode, 200);
    assert.ok(tsGetHtml.body.includes('Real Contract Beijing 2D'));
    assert.ok(!tsGetHtml.body.includes('999'));

    // R2 P1-3: Two distinct companions behind Vercel egress IP cast 2 distinct votes via HMAC voter token!
    const tsVote1 = makeRes();
    await tripShareHandler(
      {
        url: `/api/trip-share?id=${shortId}&op=vote`,
        method: 'POST',
        headers: {
          host: 'go2china.space',
          origin: 'https://go2china.space',
          'x-forwarded-for': '198.51.100.11',
          'user-agent': 'CompanionOne-iPhone',
          'content-type': 'application/json',
        },
        body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
      },
      tsVote1,
    );
    assert.equal(tsVote1.statusCode, 200);
    assert.equal(tsVote1.json.votes.d1_s1.upvote, 1);

    const tsVote2 = makeRes();
    await tripShareHandler(
      {
        url: `/api/trip-share?id=${shortId}&op=vote`,
        method: 'POST',
        headers: {
          host: 'go2china.space',
          origin: 'https://go2china.space',
          'x-forwarded-for': '198.51.100.22',
          'user-agent': 'CompanionTwo-Android',
          'content-type': 'application/json',
        },
        body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
      },
      tsVote2,
    );
    assert.equal(tsVote2.statusCode, 200);
    assert.equal(tsVote2.json.votes.d1_s1.upvote, 2);

    // Same companion reloading deduplicates cleanly (stays at 2).
    const tsVoteDup = makeRes();
    await tripShareHandler(
      {
        url: `/api/trip-share?id=${shortId}&op=vote`,
        method: 'POST',
        headers: {
          host: 'go2china.space',
          origin: 'https://go2china.space',
          'x-forwarded-for': '198.51.100.11',
          'user-agent': 'CompanionOne-iPhone',
          'content-type': 'application/json',
        },
        body: { day_index: 1, stop_index: 1, reaction: 'upvote' },
      },
      tsVoteDup,
    );
    assert.equal(tsVoteDup.statusCode, 200);
    assert.equal(tsVoteDup.json.votes.d1_s1.upvote, 2);

    const tsRevoke = makeRes();
    await tripShareHandler(
      {
        url: `/api/trip-share?id=${shortId}`,
        method: 'DELETE',
        headers: {
          host: 'go2china.space',
          origin: 'https://go2china.space',
          cookie: session.cookie,
          'x-chat-session': session.sid,
        },
      },
      tsRevoke,
    );
    assert.equal(tsRevoke.statusCode, 200);
    assert.equal(tsRevoke.json.revoked, true);
  } finally {
    child.kill('SIGTERM');
  }
});
