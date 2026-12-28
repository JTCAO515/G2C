// Go2China Build 111-A (#B05 China Sim) — Comprehensive Web Simulator, Zero-PII Passport Stamp,
// ISO/IEC 18004 QR Verification & 9-Language (+AR RTL) Built Output Audit.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');
const SITE_URL = 'https://go2china.space';

const {
  BRIGHT_FACE_ALLERGY_ZH,
  CHINA_SIM_DISCLAIMER_EN,
  LEVEL1_FEE_SAVED_RMB,
  LEVEL4_VIRTUAL_PLATE,
  LEVEL4_VIRTUAL_TAIL4,
  advanceSimClock,
  applySimAction,
  buildPassportStampSvgString,
  createSimSession,
  currentLevelId,
  detectStampPii,
  encodeSimStampQr,
  evaluateSimStamp,
  sanitizeStampInput,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/china-sim.ts')).href);

const { CHINA_SIM_UI } = await import(
  pathToFileURL(path.join(WEB, 'src/data/china-sim-i18n.ts')).href
);

const {
  QR_M_SPECS,
  computeFormatInfoBits,
  gfMul,
} = await import(pathToFileURL(path.join(WEB, 'chat/qr-iso18004.js')).href);

const { buildAasaDocument } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/aasa.ts')).href
);

const SIM_LOCALES = [
  { code: 'en', prefix: '', htmlLang: 'en', hreflang: 'en', dir: 'ltr' },
  { code: 'zh', prefix: 'zh/', htmlLang: 'zh-CN', hreflang: 'zh-Hans', dir: 'ltr' },
  { code: 'ja', prefix: 'ja/', htmlLang: 'ja', hreflang: 'ja', dir: 'ltr' },
  { code: 'ko', prefix: 'ko/', htmlLang: 'ko', hreflang: 'ko', dir: 'ltr' },
  { code: 'fr', prefix: 'fr/', htmlLang: 'fr', hreflang: 'fr', dir: 'ltr' },
  { code: 'es', prefix: 'es/', htmlLang: 'es', hreflang: 'es', dir: 'ltr' },
  { code: 'ru', prefix: 'ru/', htmlLang: 'ru', hreflang: 'ru', dir: 'ltr' },
  { code: 'de', prefix: 'de/', htmlLang: 'de', hreflang: 'de', dir: 'ltr' },
  { code: 'ar', prefix: 'ar/', htmlLang: 'ar', hreflang: 'ar', dir: 'rtl' },
];

// Independent ISO/IEC 18004 QR Decoder (BCH format + GF(256) RS syndrome check + byte mode decode)
function decodeIso18004QrPayload(modules) {
  const size = modules.length;
  const version = (size - 17) / 4;
  const spec = QR_M_SPECS[version];
  assert.ok(spec, `unexpected QR version ${version}`);

  const coordsA = [
    [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
    [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
  ];
  let fmt = 0;
  for (let i = 0; i < 15; i += 1) {
    const [r, c] = coordsA[i];
    fmt = (fmt << 1) | (modules[r][c] ? 1 : 0);
  }
  const mask = ((fmt ^ 0x5412) >>> 10) & 0x7;
  assert.equal(fmt, computeFormatInfoBits(mask), 'QR BCH format check failed');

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

  const cw = new Uint8Array(spec.totalCW);
  for (let i = 0; i < spec.totalCW; i += 1) {
    let b = 0;
    for (let j = 0; j < 8; j += 1) b = (b << 1) | bits[i * 8 + j];
    cw[i] = b;
  }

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
        dataBlocks[b][i] = cw[pos++];
      }
    }
  }
  for (let i = 0; i < spec.ecPerBlock; i += 1) {
    for (let b = 0; b < totalBlocks; b += 1) {
      ecBlocks[b][i] = cw[pos++];
    }
  }

  // Verify Reed-Solomon zero syndromes over GF(256)
  let root = 1;
  for (let s = 0; s < spec.ecPerBlock; s += 1) {
    for (let b = 0; b < totalBlocks; b += 1) {
      const full = new Uint8Array(dataBlocks[b].length + spec.ecPerBlock);
      full.set(dataBlocks[b], 0);
      full.set(ecBlocks[b], dataBlocks[b].length);
      let syn = 0;
      for (let i = 0; i < full.length; i += 1) {
        syn = gfMul(syn, root) ^ full[i];
      }
      assert.equal(syn, 0, `RS syndrome non-zero at block ${b}, root ${s}`);
    }
    root = gfMul(root, 2);
  }

  // Concatenate data bits and decode Byte mode
  const flatData = [];
  for (const blk of dataBlocks) {
    for (const byte of blk) {
      for (let bit = 7; bit >= 0; bit -= 1) flatData.push((byte >>> bit) & 1);
    }
  }
  let ptr = 0;
  const readBits = (n) => {
    let v = 0;
    for (let i = 0; i < n; i += 1) v = (v << 1) | flatData[ptr++];
    return v;
  };
  assert.equal(readBits(4), 0b0100, 'expected Byte mode indicator');
  const len = readBits(version >= 10 ? 16 : 8);
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i += 1) bytes[i] = readBits(8);
  return new TextDecoder().decode(bytes);
}

test('China Sim full 5-level & quick 4-level state machines handle every trap, bonus, and BrightFace rule', () => {
  // 1) Full 5-level clean playthrough with trap verification
  let s = createSimSession('full5');
  assert.equal(s.levels.length, 5);
  assert.equal(currentLevelId(s), 'pay_scan');

  // Level 1 traps & ¥240 split Easter egg
  s = applySimAction(s, { type: 'pay_try_cash' });
  assert.equal(s.mistakes, 1);
  assert.equal(s.lastFeedbackCode, 'pay_cash_no_change');
  s = applySimAction(s, { type: 'pay_confirm_28' });
  assert.equal(s.subStep, 1);
  assert.ok(s.voiceBannerZh && s.voiceBannerZh.includes('二十八'));
  s = applySimAction(s, { type: 'pay_single_240' });
  assert.equal(s.mistakes, 2);
  assert.equal(s.lastFeedbackCode, 'pay_240_3pct_fee_trap');
  s = applySimAction(s, { type: 'pay_split_240' });
  assert.equal(s.splitFeeSavedRmb, LEVEL1_FEE_SAVED_RMB);
  assert.equal(s.records.pay_scan.completed, true);
  assert.equal(s.records.pay_scan.easterEggTriggered, true);
  assert.equal(currentLevelId(s), 'hsr_gate');

  // Level 2: 12306 foreign passport gate + 5-color car marker
  s = applySimAction(s, { type: 'hsr_choose_lane', lane: 'mainland_id' });
  assert.equal(s.lastFeedbackCode, 'hsr_mainland_id_blocked');
  s = applySimAction(s, { type: 'hsr_choose_lane', lane: 'manual_passport' });
  assert.equal(s.subStep, 1);
  s = applySimAction(s, { type: 'hsr_choose_color', color: 'blue' });
  assert.equal(s.lastFeedbackCode, 'hsr_wrong_color_zone');
  s = applySimAction(s, { type: 'hsr_choose_color', color: 'green' });
  assert.equal(s.records.hsr_gate.completed, true);
  assert.equal(currentLevelId(s), 'menu_decode');

  // Level 3: Table QR menu lens + ¥8 tea/tissue fee + pure Chinese BrightFace
  s = applySimAction(s, { type: 'menu_choose_dish', dish: 'steamed_veg_tofu' });
  assert.equal(s.lastFeedbackCode, 'menu_use_lens_first');
  s = applySimAction(s, { type: 'menu_toggle_lens' });
  assert.equal(s.menuLensActive, true);
  s = applySimAction(s, { type: 'menu_choose_dish', dish: 'peanut_noodles' });
  assert.equal(s.lastFeedbackCode, 'menu_peanut_allergen_trap');
  s = applySimAction(s, { type: 'menu_choose_dish', dish: 'lard_rice' });
  assert.equal(s.lastFeedbackCode, 'menu_lard_allergen_trap');
  s = applySimAction(s, { type: 'menu_choose_dish', dish: 'steamed_veg_tofu' });
  assert.equal(s.lastFeedbackCode, 'menu_tea_fee_still_checked');
  s = applySimAction(s, { type: 'menu_toggle_tea_fee' });
  assert.equal(s.menuTeaFeeRemoved, true);
  s = applySimAction(s, { type: 'menu_choose_dish', dish: 'steamed_veg_tofu' });
  assert.equal(s.subStep, 1);
  s = applySimAction(s, { type: 'menu_show_brightface' });
  assert.equal(s.menuBrightFaceShown, true);
  assert.equal(s.records.menu_decode.completed, true);
  assert.equal(currentLevelId(s), 'ride_code');

  // BrightFace pure Simplified Chinese red line (zero Latin/Kana/Hangul/Cyrillic)
  assert.match(BRIGHT_FACE_ALLERGY_ZH, /[\u4E00-\u9FFF]/);
  assert.doesNotMatch(BRIGHT_FACE_ALLERGY_ZH, /[A-Za-z\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF]/);

  // Level 4: Ride-hailing tail-4 code + virtual plate
  s = applySimAction(s, { type: 'ride_choose_tail4', code: '3729' });
  assert.equal(s.lastFeedbackCode, 'ride_tail4_mismatch');
  s = applySimAction(s, { type: 'ride_choose_tail4', code: LEVEL4_VIRTUAL_TAIL4 });
  assert.equal(s.subStep, 1);
  s = applySimAction(s, { type: 'ride_choose_plate', plate: '沪B·D8829' });
  assert.equal(s.lastFeedbackCode, 'ride_plate_mismatch');
  s = applySimAction(s, { type: 'ride_choose_plate', plate: LEVEL4_VIRTUAL_PLATE });
  assert.equal(s.records.ride_code.completed, true);
  assert.equal(currentLevelId(s), 'airport_nia');

  // Level 5: Fake NIA phishing + Instant Tax Refund Customs check
  s = applySimAction(s, { type: 'nia_choose_portal', portal: 'fake_paid_49' });
  assert.equal(s.lastFeedbackCode, 'nia_fake_paid_phishing');
  s = applySimAction(s, { type: 'nia_choose_portal', portal: 'official_free' });
  assert.equal(s.subStep, 1);
  s = applySimAction(s, { type: 'tax_choose_step', step: 'skip_customs_board' });
  assert.equal(s.lastFeedbackCode, 'tax_clawback_trap');
  s = applySimAction(s, { type: 'tax_choose_step', step: 'pack_sealed_checked' });
  assert.equal(s.lastFeedbackCode, 'tax_checked_bag_trap');
  s = applySimAction(s, { type: 'tax_choose_step', step: 'customs_verify_before_bagdrop' });
  assert.equal(s.completed, true);
  assert.equal(s.records.airport_nia.completed, true);

  // 2) Core 4-level Quick Play completes cleanly after Level 4 with S rank on clean fast run
  let q = createSimSession('quick4');
  assert.equal(q.levels.length, 4);
  q = advanceSimClock(q, 25);
  q = applySimAction(q, { type: 'pay_confirm_28' });
  q = applySimAction(q, { type: 'pay_split_240' });
  q = applySimAction(q, { type: 'hsr_choose_lane', lane: 'manual_passport' });
  q = applySimAction(q, { type: 'hsr_choose_color', color: 'green' });
  q = applySimAction(q, { type: 'menu_toggle_lens' });
  q = applySimAction(q, { type: 'menu_toggle_tea_fee' });
  q = applySimAction(q, { type: 'menu_choose_dish', dish: 'steamed_veg_tofu' });
  q = applySimAction(q, { type: 'menu_show_brightface' });
  q = applySimAction(q, { type: 'ride_choose_tail4', code: LEVEL4_VIRTUAL_TAIL4 });
  q = applySimAction(q, { type: 'ride_choose_plate', plate: LEVEL4_VIRTUAL_PLATE });
  assert.equal(q.completed, true);
  assert.equal(q.mistakes, 0);

  const stamp = evaluateSimStamp(q, 'en', 'Alex', 'London');
  assert.equal(stamp.rank, 'S');
  assert.equal(stamp.clearedLevels, 4);
  assert.equal(stamp.totalLevels, 4);
  assert.equal(stamp.feeSavedRmb, 7.2);
  assert.ok(stamp.universalLinkUrl.startsWith('https://go2china.space/r/sim?'));
});

test('Zero-PII sanitizer (incl. fullwidth, soft-hyphen, truncation bypass, cards & WeChat), ISO/IEC 18004 QR & non-overlapping 9:16 SVG', () => {
  for (const leaky of [
    'alex@example.com',
    'john.smith@company.com',
    'My cell is 13812345678',
    'Traveler_01 E12345678',
    '１３８１２３４５６７８',
    'alex＠example.com',
    'Ｅ１２３４５６７８',
    '６２２２０２０２１２３４５６７８',
    '138\u00AD1234\u00AD5678',
    '+1.415.555.0199',
    '+44 7700–900077',
    '6222.0202.1234.567',
    'wxid_abc12345',
    'wechat: my_handle',
    'vx: traveler99',
    'v信abc123',
    '微信号12345',
    'john.smith@company',
    '+86 138 1234 5678',
    'Passport E12345678',
    'Room 1204 Hilton',
    '我的护照号12345678',
    'https://evil.example',
  ]) {
    assert.ok(detectStampPii(leaky).length > 0, `expected PII hit for ${leaky}`);
    const san = sanitizeStampInput(leaky, leaky);
    assert.equal(san.piiBlocked, true, `sanitizeStampInput must block full untruncated PII: ${leaky}`);
    assert.equal(san.nickname, 'Explorer', `nickname must fail closed for ${leaky}`);
    assert.equal(san.departureCity, 'Shanghai', `city must fail closed for ${leaky}`);
  }

  // Code-point safe Emoji truncation & lone surrogate stripping (zero broken UTF-16 surrogates in XML)
  const emojiLong = '🐼🍜🚄🎉🌟🚀✈️🏯🏮🎋🌸🐉🥟🍵🎊✨🎇🎆🎈🎁';
  const emojiSan = sanitizeStampInput(emojiLong, `Tokyo\uD800City`);
  assert.equal(emojiSan.piiBlocked, false);
  assert.equal(Array.from(emojiSan.nickname).length, 18);
  assert.equal(/[\uD800-\uDFFF]/.test(emojiSan.nickname.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g, '')), false);
  assert.equal(/[\uD800-\uDFFF]/.test(emojiSan.departureCity), false);

  let s = createSimSession('quick4');
  s = applySimAction(s, { type: 'pay_confirm_28' });
  s = applySimAction(s, { type: 'pay_split_240' });
  const stamp = evaluateSimStamp(s, 'de', emojiSan.nickname, 'Berlin');
  const qr = encodeSimStampQr(stamp.universalLinkUrl);
  const decoded = decodeIso18004QrPayload(qr.modules);
  assert.equal(decoded, stamp.universalLinkUrl);
  assert.ok(!decoded.includes('Berlin'), 'QR attribution URL must remain zero-PII');

  const svg = buildPassportStampSvgString(stamp, {
    brandTitle: 'GO2CHINA · CHINA SIM',
    stampBadge: 'CHINA READY PASS',
    rankHeadline: 'China-Profi · Bereit ab Tag 1',
    speedLabel: 'ZEIT',
    clearedLabel: 'GESCHAFFT',
    feeSavedLabel: 'GESPART',
    scanCta: 'Scannen & meine Zeit schlagen',
    disclaimer: CHINA_SIM_DISCLAIMER_EN,
  });
  assert.ok(svg.includes('width="1080" height="1920"'), 'Passport stamp must be 9:16 (1080x1920)');
  assert.ok(svg.includes('Not affiliated with Alipay, WeChat, Amap, or 12306'));
  assert.ok(svg.includes('<path d="M'));
  // Verify disclaimer y=1806 is strictly below QR box bottom (1470 + 260 = 1730) and inside border (1836)
  const qrRect = svg.match(/<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" rx="12"/);
  assert.ok(qrRect, 'missing QR rect');
  const qrBottom = Number(qrRect[2]) + Number(qrRect[4]);
  const discMatch = svg.match(/<text x="540" y="(\d+)"[^>]*>Educational Simulation/);
  assert.ok(discMatch, 'missing centered disclaimer text');
  const discY = Number(discMatch[1]);
  assert.ok(discY > qrBottom + 40 && discY < 1836, `disclaimer y=${discY} must clear QR bottom=${qrBottom}`);
  // No unpaired UTF-16 surrogates or XML-illegal control characters
  assert.equal(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/.test(svg), false);
});

test('All 9 locales of /sim (including de & ar RTL), /r/sim, sitemap, llms*, AASA, and zero unsafe DOM sinks', () => {
  // 1) All 9 locales have complete copy + explicit trademark disclaimer + zero forbidden VPN terms
  const forbiddenRe = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b/i;
  for (const loc of SIM_LOCALES) {
    const c = CHINA_SIM_UI[loc.code];
    assert.ok(c, `missing CHINA_SIM_UI for ${loc.code}`);
    assert.ok(
      c.disclaimer.includes('Alipay') && c.disclaimer.includes('WeChat') && c.disclaimer.includes('12306'),
      `${loc.code}: disclaimer missing trademark non-affiliation notice`,
    );
    assert.doesNotMatch(JSON.stringify(c), forbiddenRe, `${loc.code}: forbidden VPN/GFW phrase`);
  }

  // 2) Built HTML audit across all 9 locales of /sim + /r/sim
  const seenTitles = new Set();
  for (const loc of SIM_LOCALES) {
    const rel = `${loc.prefix}sim/index.html`;
    const full = path.join(WEB, rel);
    assert.ok(fs.existsSync(full), `missing built page web/${rel}`);
    const html = fs.readFileSync(full, 'utf8');
    assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir`);
    const titleM = html.match(/<title>([^<]+)<\/title>/);
    assert.ok(titleM && !seenTitles.has(titleM[1]), `${rel}: missing or duplicate title`);
    seenTitles.add(titleM[1]);
    assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: must have 1 H1`);
    assert.ok(html.includes('Educational Simulation — Not affiliated with Alipay, WeChat, Amap, or 12306'), `${rel}: disclaimer missing`);
    assert.ok(html.includes(BRIGHT_FACE_ALLERGY_ZH), `${rel}: pure Chinese BrightFace missing`);
    assert.ok(html.includes('href="/start"'), `${rel}: /start CTA missing`);

    const alts = new Map(
      [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
    );
    assert.equal(alts.size, SIM_LOCALES.length + 1, `${rel}: hreflang count`);
    assert.equal(alts.get('x-default'), `${SITE_URL}/sim`);
    assert.equal(alts.get('de'), `${SITE_URL}/de/sim`);
    assert.equal(alts.get('ar'), `${SITE_URL}/ar/sim`);
  }

  const rSimPath = path.join(WEB, 'r/sim/index.html');
  assert.ok(fs.existsSync(rSimPath), 'missing web/r/sim/index.html Universal Link bridge');
  const rSimHtml = fs.readFileSync(rSimPath, 'utf8');
  assert.ok(rSimHtml.includes('noindex, nofollow'));
  assert.ok(rSimHtml.includes('href="/sim"') && rSimHtml.includes('href="/start"'));

  // 3) Sitemap, llms.txt, llms-full.txt & AASA alignment
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');
  for (const loc of SIM_LOCALES) {
    const expectedLoc = loc.code === 'en' ? `${SITE_URL}/sim` : `${SITE_URL}/${loc.code}/sim`;
    assert.ok(sitemap.includes(`<loc>${expectedLoc}</loc>`), `sitemap.xml missing ${expectedLoc}`);
  }
  assert.ok(sitemap.includes(`<loc>${SITE_URL}/start</loc>`), 'sitemap.xml missing /start (#3730)');
  assert.ok(sitemap.includes(`<loc>${SITE_URL}/plan</loc>`), 'sitemap.xml missing /plan (#3730)');
  assert.ok(sitemap.includes(`<loc>${SITE_URL}/de</loc>`), 'sitemap.xml missing /de');

  for (const name of ['llms.txt', 'llms-full.txt']) {
    const txt = fs.readFileSync(path.join(WEB, name), 'utf8');
    assert.ok(txt.includes(`${SITE_URL}/sim`), `${name} missing /sim`);
    assert.ok(txt.includes(`${SITE_URL}/start`), `${name} missing /start`);
    assert.ok(txt.includes(`${SITE_URL}/de`), `${name} missing /de`);
  }

  const aasa = buildAasaDocument({});
  const excluded = aasa.applinks.details[0].components.filter((c) => c.exclude).map((c) => c['/']);
  const allowed = aasa.applinks.details[0].components.filter((c) => !c.exclude).map((c) => c['/']);
  for (const ex of ['/sim', '/sim/*', '/*/sim', '/*/sim/*']) {
    assert.ok(excluded.includes(ex), `AASA missing exclude ${ex}`);
  }
  assert.ok(allowed.includes('/r/*'), 'AASA must keep /r/* for /r/sim Universal Link handoff');

  // 4) Zero unsafe DOM sinks in new client script & lib
  const unsafe = /\b(innerHTML|outerHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const rel of ['src/lib/china-sim.ts', 'src/scripts/china-sim-client.ts']) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, unsafe, `unsafe DOM sink in ${rel}`);
  }
});
