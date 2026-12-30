// Build 113-B (#2969): Comprehensive & R1 Adversarial Tests for Login-Free Interactive Trip Share H5 Engine,
// Unified Zero-PII Guard, Positive-Allowlist BrightFace, Calendar View, Offline SVG Map Timeline,
// One-Click Clone Deep Link + Universal Link Parity, RTL Isolation & Zero Unsafe DOM Sinks.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');

const {
  SUPPORTED_APP_LOCALES,
  SUPPORTED_WEB_LOCALES,
  TRIP_SHARE_H5_COPY,
  addDaysToIsoDate,
  assertTripShareH5ZeroPii,
  buildInteractiveCalendarDays,
  buildMapTimeline,
  buildStopBrightFaceDriverCard,
  buildTripCloneDeepLink,
  classifyTimePeriod,
  detectTripShareH5Pii,
  filterCalendarDays,
  isForbiddenH5ShareKey,
  sanitizeTripShareH5Trip,
  sanitizeVoteCount,
  sanitizeVotesMap,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/trip-share-h5.ts')).href);

const SAMPLE_RAW_TRIP = {
  title: 'Beijing & Shanghai 3-Day Classic',
  locale: 'de-DE',
  city_keys: ['CN_110000', 'CN_310000', 'INVALID_CITY'],
  room_number: '1208',
  booking_ref: 'BK998877',
  passport_no: 'E12345678',
  days: [
    {
      day_index: 1,
      city_label: 'Beijing',
      theme: 'Imperial Axis',
      stops: [
        {
          place_id: 'pl_bj_gugong',
          name_en: 'Forbidden City',
          name_zh: '故宫博物院',
          area_label: 'Dongcheng District',
          category: 'sight',
          time_slot: '09:00 - 12:00',
          public_address_zh: '北京市东城区景山前街4号',
          official_only: true,
          official_booking_rule: 'Use official booking code on WeChat mini-program 7 days ahead.',
          notes_public: 'Enter from Meridian Gate (Wumen).',
          lat: 39.9163,
          lng: 116.3972,
          guest_name: 'Alice Smith',
        },
        {
          place_id: 'pl_bj_jingshan',
          name_en: 'Jingshan Park',
          name_zh: '景山公园',
          area_label: 'Xicheng District',
          category: 'park',
          time_slot: '14:30 - 16:00',
          public_address_zh: '北京市西城区景山西街44号',
          official_only: false,
          notes_public: 'Panoramic view over the palace rooftops.',
          lat: 39.9254,
          lng: 116.3967,
        },
      ],
    },
    {
      day_index: 2,
      city_label: 'Shanghai',
      theme: 'Waterfront Night',
      stops: [
        {
          place_id: 'pl_sh_bund',
          name_en: 'The Bund',
          name_zh: '外滩',
          area_label: 'Huangpu District',
          category: 'walk',
          time_slot: '19:00 - 21:00',
          public_address_zh: '上海市黄浦区中山东一路',
          official_only: false,
          lat: 31.2400,
          lng: 121.4900,
        },
      ],
    },
  ],
};

test('P0-1: Positive allowlist sanitizer, token-boundary keys & adversarial zero-PII bypass vectors', () => {
  const clean = sanitizeTripShareH5Trip(SAMPLE_RAW_TRIP);
  assert.equal(clean.schema, 'G2C-trip-share.1');
  assert.equal(clean.locale, 'de');
  assert.deepEqual(clean.city_keys, ['CN_110000', 'CN_310000']);
  assert.equal(clean.days_count, 2);
  assert.equal('room_number' in clean, false);
  assert.equal('booking_ref' in clean, false);
  assert.equal('passport_no' in clean, false);
  assert.equal('guest_name' in clean.days[0].stops[0], false);
  assertTripShareH5ZeroPii(clean);

  // Legitimate non-PII keys containing "tel" / "pan" substrings MUST NOT false-positive!
  for (const okKey of ['hotel_name', 'hotel_address_zh', 'panel_id', 'company', 'span_days', 'expanded']) {
    assert.equal(isForbiddenH5ShareKey(okKey), false, `Key should be allowed: ${okKey}`);
  }
  for (const badKey of ['tel', 'user_tel', 'pan', 'card_pan', 'room_no', 'hotel_room', 'guest_name', 'order_id']) {
    assert.equal(isForbiddenH5ShareKey(badKey), true, `Key should be forbidden: ${badKey}`);
  }

  // Strict mode rejects forbidden keys outright
  assert.throws(
    () => sanitizeTripShareH5Trip(SAMPLE_RAW_TRIP, { strictRejectForbiddenKeys: true }),
    /trip_share_h5_forbidden_key/,
  );

  // P1-3: Duplicate day_index fails closed!
  assert.throws(
    () =>
      sanitizeTripShareH5Trip({
        title: 'Dup Day Test',
        days: [
          { day_index: 1, stops: [{ name_en: 'Stop A' }] },
          { day_index: 1, stops: [{ name_en: 'Stop B' }] },
        ],
      }),
    /trip_share_h5_duplicate_day_index/,
  );

  // Adversarial PII vectors (homoglyphs, CGJ/VS, passports, rooms, PNRs, names, dotted phones, lowercase IBAN)
  const vectors = [
    'alice@example.com',
    'аlісе@ехаmрlе.соm',
    'alice @ example.com',
    '110105199003071234',
    '+86 138-0013-8000',
    '138.0013.8000',
    '+44.20.7946.0958',
    '138\u200b0013\u200c8000',
    '415.555.0199',
    'Room 1208',
    '1208 Room',
    '1208 Suite',
    '3楼5室',
    '12楼A08室',
    'R o o m 1 2 0 8',
    'Ｒｏｏｍ　１２０８',
    '房号：808',
    'Booking No. 88990011',
    'Order No. ORD-202612',
    'Confirmation No. CNF8877',
    'Booking # AB1234',
    'PNR - K7M9PQ',
    'PNR K7M9PQ',
    '订单编号：2026123001',
    '预订确认号：998877',
    'A12345678',
    'C01X00T47',
    'Reisepass C01X00T47',
    'Passeport 12AB34567',
    'Passport No. 567891234',
    '\u041512345678',
    'E1234\u034f\ufe0f5678',
    'de89370400440532013000',
    'DE89 3704 0044 0532 0130 00',
    '4532 0151 1283 0366',
    'CVV: 742',
    'Name: Alice Wang',
    'Mr John Smith',
    'MR JOHN SMITH',
    '入住人：张 三',
    'Peanut allergy severe',
  ];
  for (const sample of vectors) {
    assert.ok(detectTripShareH5Pii(sample) !== null, `Expected PII hit for: ${sample}`);
    assert.throws(() => assertTripShareH5ZeroPii({ note: sample }), /trip_share_h5_pii_blocked/);
  }

  // Plain prose "official booking code" & real Chinese street addresses MUST NOT false-positive!
  assert.equal(detectTripShareH5Pii('Use official booking code on WeChat'), null);
  assert.equal(detectTripShareH5Pii('上海市静安区延安中路1218号'), null);
  assert.equal(detectTripShareH5Pii('北京市东城区王府井东街8号'), null);

  // Trailing PII past max_len (120 chars) MUST still be caught before truncation
  assert.throws(
    () =>
      sanitizeTripShareH5Trip({
        title: `${'A'.repeat(130)} Room 1208`,
        days: [{ day_index: 1, stops: [{ name_en: 'Temple of Heaven' }] }],
      }),
    /trip_share_h5_pii_blocked/,
  );
});

test('Interactive calendar view & P1-3 sanitized vote counts', () => {
  const clean = sanitizeTripShareH5Trip(SAMPLE_RAW_TRIP);
  const days = buildInteractiveCalendarDays(clean, '2026-12-30');
  assert.equal(days.length, 2);
  assert.equal(days[0].isoDate, '2026-12-30');
  assert.equal(days[1].isoDate, '2026-12-31');
  assert.equal(days[0].stopCount, 2);
  assert.equal(days[0].officialOnlyCount, 1);
  assert.equal(days[0].taxiCardCount, 2);
  assert.deepEqual(days[0].periodCounts, { morning: 1, afternoon: 1, evening: 0, flexible: 0 });
  assert.deepEqual(days[1].periodCounts, { morning: 0, afternoon: 0, evening: 1, flexible: 0 });
  assert.equal(filterCalendarDays(days, 'all').length, 2);
  assert.equal(filterCalendarDays(days, 2).length, 1);

  assert.deepEqual(addDaysToIsoDate('2026-02-30', 0), { isoDate: null, weekdayIndex: null });
  assert.deepEqual(addDaysToIsoDate('2028-02-28', 1), { isoDate: '2028-02-29', weekdayIndex: 2 });
  assert.equal(classifyTimePeriod('08:30'), 'morning');
  assert.equal(classifyTimePeriod('14:00'), 'afternoon');
  assert.equal(classifyTimePeriod('19:30'), 'evening');
  assert.equal(classifyTimePeriod(null), 'flexible');

  // P1-3: Unsanitized/malicious vote counts coerce cleanly to non-negative integers
  assert.equal(sanitizeVoteCount(-5), 0);
  assert.equal(sanitizeVoteCount(Number.NaN), 0);
  assert.equal(sanitizeVoteCount(Number.POSITIVE_INFINITY), 0);
  assert.equal(sanitizeVoteCount('99'), 0);
  assert.equal(sanitizeVoteCount(3.9), 3);
  const votes = sanitizeVotesMap({
    d1_s1: { upvote: 7, swap: -2 },
    '../evil': { upvote: 10, swap: 10 },
  });
  assert.deepEqual(votes, { d1_s1: { upvote: 7, swap: 0 } });
});

test('Map timeline & P0-4 positive-allowlist Pure-Chinese BrightFace driver card', () => {
  const clean = sanitizeTripShareH5Trip(SAMPLE_RAW_TRIP);
  const projected = buildMapTimeline(clean, 'all');
  assert.equal(projected.coordinateMode, 'public_poi_projected');
  assert.equal(projected.nodes.length, 3);
  assert.equal(projected.legs.length, 2);
  for (const node of projected.nodes) {
    assert.ok(node.x >= 10 && node.x <= 90);
    assert.ok(node.y >= 10 && node.y <= 90);
    assert.ok(node.brightFaceDriverCard !== null);
    assert.equal((node.brightFaceDriverCard.fullTextZh.match(/您好/g) || []).length, 1);
    assert.equal((node.brightFaceDriverCard.fullTextZh.match(/谢谢/g) || []).length, 1);
  }

  // P0-4: Positive allowlist blocks Arabic, Greek, accented Latin & ASCII on BrightFace
  for (const badZh of ['故宫 مرحبا', '故宫 Ελλάδα', '故宫 café München', 'Forbidden City']) {
    assert.equal(
      buildStopBrightFaceDriverCard({ name_zh: badZh, public_address_zh: null }),
      null,
      `Expected BrightFace rejection for ${badZh}`,
    );
  }
  const goodBf = buildStopBrightFaceDriverCard({
    name_zh: '故宫博物院',
    public_address_zh: '北京市东城区景山前街4号',
  });
  assert.ok(goodBf !== null);
});

test('P2-3: One-click clone deep link & Universal Link propagate validated lang and day', () => {
  const links = buildTripCloneDeepLink({
    shortId: 'abc123def456',
    refToken: '0123456789abcdef',
    locale: 'ja-JP',
    dayIndex: 2,
  });
  assert.equal(
    links.appSchemeUrl,
    'go2china://trip/clone?id=abc123def456&ref=0123456789abcdef&lang=ja&day=2',
  );
  assert.equal(
    links.universalLinkUrl,
    'https://go2china.space/t/abc123def456?action=clone&ref=0123456789abcdef&lang=ja&day=2',
  );

  assert.throws(() => buildTripCloneDeepLink({ shortId: '../admin' }), /invalid_short_id/);
  assert.throws(() => buildTripCloneDeepLink({ shortId: 'abc123def456', refToken: 'NOT_HEX!' }), /invalid_ref_token/);
  assert.throws(() => buildTripShareH5InvalidDay(), /invalid_day_index/);

  function buildTripShareH5InvalidDay() {
    return buildTripCloneDeepLink({ shortId: 'abc123def456', dayIndex: 99 });
  }
});

test('P1-3: 8-language (+ ar RTL) isolation, Astro interactive wiring & zero unsafe DOM sinks', () => {
  assert.equal(SUPPORTED_APP_LOCALES.length, 8);
  assert.equal(SUPPORTED_WEB_LOCALES.length, 9);
  const forbiddenVpnRe = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b|data\s+routing\s+region/i;

  for (const loc of SUPPORTED_WEB_LOCALES) {
    const c = TRIP_SHARE_H5_COPY[loc];
    assert.ok(c);
    assert.equal(c.dir, loc === 'ar' ? 'rtl' : 'ltr');
    assert.doesNotMatch(JSON.stringify(c), forbiddenVpnRe);
  }

  const unsafeDomSinkRe = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const rel of ['src/lib/trip-share-h5.ts', 'src/components/TripShareInteractive.astro']) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, unsafeDomSinkRe, `unsafe DOM sink in ${rel}`);
  }

  const astroSrc = fs.readFileSync(path.join(WEB, 'src/components/TripShareInteractive.astro'), 'utf8');
  assert.ok(astroSrc.includes('unicode-bidi: isolate'));
  assert.ok(astroSrc.includes('text-align: start'));
  assert.ok(astroSrc.includes('sanitizeVotesMap'));
  assert.ok(astroSrc.includes('/api/trip-share?id='));
  assert.ok(astroSrc.includes('data-universal-fallback'));
  assert.ok(astroSrc.includes('focusPinStop'));
  assert.ok(astroSrc.includes("event.key === 'Escape'"));
  assert.ok(astroSrc.includes('min-height: 44px'));
});
