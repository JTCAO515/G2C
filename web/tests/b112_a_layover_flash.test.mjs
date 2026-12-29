// Go2China Build 112-A (#B01 Transit Flash) — Comprehensive Web Engine, R1 Remediation Gates,
// Pure-Chinese BrightFace Driver Card, ADR-0018 Free L0 Unbundling & 9-Language (+AR RTL) Audit.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');
const SITE_URL = 'https://go2china.space';

const arrivalRules = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/arrival_rules.snapshot.json'), 'utf8'),
);

const {
  LAYOVER_HUBS,
  LAYOVER_HUB_ORDER,
  MIN_NET_CITY_WINDOW_MINS,
  MAX_LAYOVER_MINS,
  buildBrightFaceDriverCard,
  ceilCongestedTransferMins,
  evaluateLayoverFlash,
  formatMinutesAsClock,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/layover-flash.ts')).href);

const { LAYOVER_FLASH_UI } = await import(
  pathToFileURL(path.join(WEB, 'src/data/layover-flash-i18n.ts')).href
);

const { buildAasaDocument } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/aasa.ts')).href
);

const LAYOVER_LOCALES = [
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

test('Exact deterministic turnback formula, 6 hubs, CAN T2/T3 ground truth, fail-closed & free L0 unbundling', () => {
  assert.deepEqual([...LAYOVER_HUB_ORDER], ['PVG', 'PKX', 'PEK', 'CAN', 'TFU', 'HKG']);
  assert.equal(MIN_NET_CITY_WINDOW_MINS, 210);
  assert.equal(MAX_LAYOVER_MINS, 1440);

  // [P2] Exact integer ceiling: 180 * 1.35 == 243.0 (not IEEE-754 float 244)
  assert.equal(ceilCongestedTransferMins(38), 52);
  assert.equal(ceilCongestedTransferMins(180), 243);
  assert.equal(ceilCongestedTransferMins(20), 27);

  // [P0-2] Guangzhou Baiyun active terminals are T2 & T3 only (closed old T1 removed)
  assert.deepEqual([...LAYOVER_HUBS.CAN.terminals], ['T2', 'T3']);
  assert.equal(LAYOVER_HUBS.CAN.terminals.includes('T1'), false);
  const canT3Card = buildBrightFaceDriverCard('CAN', 'T3');
  assert.equal(canT3Card.mainZh, '广州白云国际机场3号航站楼（国际出发）');

  // PVG 08:00 -> 18:00 (10h, US passport), liveTransfer=38 -> ceil(38*1.35)=52, buffer=150, luggage=20 => 222m deduction
  // latestTurnback = 18:00 - 222m = 14:18; turnbackAlert = 13:48; earliestCity = 08:00 + 45 + 38 = 09:23 -> net = 295m (4.5h tier)
  const pvg = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '08:00',
      nextDepartureClock: '18:00',
      arrivalDelayMins: 0,
      liveTransferMins: 38,
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(pvg.canEnterCity, true);
  assert.equal(pvg.decision, 'enter_city_flash');
  assert.equal(pvg.intlCheckinSecurityBufferMins, 150);
  assert.equal(pvg.bufferedReturnTransferMins, 52);
  assert.equal(pvg.luggagePickupMins, 20);
  assert.equal(pvg.totalReturnDeductionMins, 222);
  assert.equal(pvg.turnbackFeasible, true);
  assert.equal(pvg.latestTurnbackClock, '14:18');
  assert.equal(pvg.turnbackAlertClock, '13:48');
  assert.equal(pvg.earliestCityArrivalClock, '09:23');
  assert.equal(pvg.netCityWindowMins, 295);
  assert.equal(pvg.recommendedRoute?.tierHours, 4.5);
  assert.equal(pvg.freeL0Tool, true);

  // [P0-1] Zero fictitious layover_pass_digital SKU in unbundled items
  assert.equal(
    pvg.unbundledItems.some((i) => i.itemId === 'layover_pass_digital'),
    false,
  );

  // [P0-3] NaN / Infinity inputs MUST fail closed cleanly (never NaN:NaN or canEnterCity: true!)
  const nanDelay = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '08:00',
      nextDepartureClock: '18:00',
      arrivalDelayMins: Number.NaN,
      liveTransferMins: 38,
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(nanDelay.canEnterCity, false);
  assert.equal(nanDelay.turnbackFeasible, false);
  assert.equal(nanDelay.latestTurnbackClock, null);
  assert.ok(!String(nanDelay.earliestCityArrivalClock).includes('NaN'));

  const infTransfer = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '08:00',
      nextDepartureClock: '18:00',
      arrivalDelayMins: 0,
      liveTransferMins: Number.POSITIVE_INFINITY,
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(infTransfer.canEnterCity, false);
  assert.equal(infTransfer.latestTurnbackClock, null);

  // [P0-3] >24h layover fails closed (layover_exceeds_24h)
  const over24h = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '08:00',
      nextDepartureClock: '14:00',
      extraLayoverDays: 1, // 30h total
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(over24h.canEnterCity, false);
  assert.ok(over24h.blockReasons.includes('layover_exceeds_24h'));

  // [P0-3] Uncovered / OTHER / missing nationality fails closed on Mainland CN hubs
  for (const nat of [undefined, '', 'OTHER', 'IN']) {
    const blocked = evaluateLayoverFlash(
      {
        hubCode: 'PEK',
        terminal: 'T3',
        arrivalClock: '07:00',
        nextDepartureClock: '20:00',
        bagsCheckedThrough: true,
        usesLuggageStorage: true,
        isRoundtripACnA: false,
        nationalityCode: nat,
      },
      arrivalRules,
    );
    assert.equal(blocked.canEnterCity, false, `Expected fail-closed for nationality=${String(nat)}`);
    assert.ok(
      blocked.blockReasons.includes('nationality_not_verified_fail_closed') ||
        blocked.blockReasons.includes('visa_not_eligible_fail_closed'),
    );
  }

  // [P0-3] HKG uses independent HKSAR rules (not Mainland 240h transit / A->CN->A gate)
  const hkg = evaluateLayoverFlash(
    {
      hubCode: 'HKG',
      arrivalClock: '22:00',
      nextDepartureClock: '11:00',
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: true,
      nationalityCode: 'OTHER',
    },
    arrivalRules,
  );
  assert.equal(hkg.canEnterCity, true);
  assert.equal(hkg.visaOutcome, 'hkg_sar_independent');
  assert.ok(hkg.latestTurnbackClock && hkg.latestTurnbackClock.includes('(+1d)'));

  // [P1-1] Negative day offset formats (-1d) accurately; infeasible short layover returns null turnbackClock
  assert.equal(formatMinutesAsClock(-42), '23:18 (-1d)');
  const infeasibleShort = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '00:30',
      nextDepartureClock: '03:00', // 150m total < 222m deduction -> latestTurnback < effectiveArrival
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(infeasibleShort.canEnterCity, false);
  assert.equal(infeasibleShort.turnbackFeasible, false);
  assert.equal(infeasibleShort.latestTurnbackClock, null);
  assert.equal(infeasibleShort.turnbackAlertClock, null);

  // Arrival delay compresses window and pushes below 210m -> fail-closed
  const delayed = evaluateLayoverFlash(
    {
      hubCode: 'PVG',
      terminal: 'T2',
      arrivalClock: '08:00',
      nextDepartureClock: '18:00',
      arrivalDelayMins: 100, // 295 - 100 = 195m < 210m
      liveTransferMins: 38,
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: false,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(delayed.netCityWindowMins, 195);
  assert.equal(delayed.canEnterCity, false);
  assert.equal(delayed.decision, 'stay_airside_fail_closed');
  assert.ok(delayed.blockReasons.includes('net_city_window_below_3_5h'));
  assert.equal(delayed.recommendedRoute, null);

  // A -> CN -> A roundtrip fails closed even on a 15-hour layover on Mainland hub
  const roundtrip = evaluateLayoverFlash(
    {
      hubCode: 'CAN',
      terminal: 'T2',
      arrivalClock: '07:00',
      nextDepartureClock: '22:00',
      bagsCheckedThrough: true,
      usesLuggageStorage: true,
      isRoundtripACnA: true,
      nationalityCode: 'US',
    },
    arrivalRules,
  );
  assert.equal(roundtrip.canEnterCity, false);
  assert.equal(roundtrip.decision, 'stay_airside_fail_closed');
  assert.ok(roundtrip.blockReasons.includes('roundtrip_a_cn_a_ineligible_for_transit'));
  assert.equal(roundtrip.recommendedRoute, null);

  // ADR-0018 unbundled separate-seller invariants & BrightFace across all 6 hubs
  for (const code of LAYOVER_HUB_ORDER) {
    const spec = LAYOVER_HUBS[code];
    assert.ok(spec.luggageSpots.length >= 1, `${code}: missing luggage storage spots`);
    assert.deepEqual(spec.microRoutes.map((r) => r.tierHours), [2.5, 4.5, 7.0], `${code}: must have 2.5/4.5/7h routes`);
    assert.ok(spec.microRoutes.every((r) => r.maxRadiusFromExpressMins <= 15), `${code}: >15m radius route`);
    assert.ok(spec.airsideOptions.length >= 3, `${code}: missing airside fallback options`);

    const evalRes = evaluateLayoverFlash(
      {
        hubCode: code,
        arrivalClock: '07:00',
        nextDepartureClock: '20:00',
        bagsCheckedThrough: true,
        usesLuggageStorage: true,
        isRoundtripACnA: false,
        nationalityCode: 'US',
      },
      arrivalRules,
    );
    assert.equal(evalRes.separateSellersOnly, true);
    assert.equal(evalRes.combinedPackagePriceProhibited, true);
    assert.equal(evalRes.freeL0Tool, true);
    assert.ok(evalRes.unbundledItems.every((i) => i.bundled === false));
    assert.ok(evalRes.unbundledItems.every((i) => i.itemId !== 'layover_pass_digital'));
    assert.equal(
      new Set(evalRes.unbundledItems.map((i) => i.sellerName)).size,
      evalRes.unbundledItems.length,
      `${code}: each unbundled item must list its distinct seller`,
    );

    // BrightFace pure Simplified Chinese & zero double greeting across every active terminal
    for (const term of spec.terminals) {
      const bf = buildBrightFaceDriverCard(code, term);
      const joined = [bf.greetingZh, bf.mainZh, bf.addressZh, bf.noteZh, bf.closingZh].join('\n');
      assert.match(joined, /[\u4E00-\u9FFF]/, `${code} ${term}: missing Chinese`);
      assert.doesNotMatch(joined, /[A-Za-z\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF]/, `${code} ${term}: non-Chinese leaked on BrightFace`);
      assert.equal((joined.match(/您好/g) || []).length, 1, `${code} ${term}: double greeting detected`);
      assert.equal((joined.match(/谢谢/g) || []).length, 1, `${code} ${term}: double closing detected`);
    }
  }
});

test('All 9 locales of /layover (incl. de & ar RTL), full localization, sitemap, llms*, AASA & zero unsafe DOM sinks', () => {
  const forbiddenVpnRe = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b|data\s+routing\s+region/i;
  const enCopy = LAYOVER_FLASH_UI.en;

  for (const loc of LAYOVER_LOCALES) {
    const c = LAYOVER_FLASH_UI[loc.code];
    assert.ok(c, `missing LAYOVER_FLASH_UI for ${loc.code}`);
    assert.ok(c.borderDisclaimer.length > 25, `${loc.code}: border disclaimer too short`);
    assert.ok(c.hkgDisclaimer.length > 25, `${loc.code}: HKG disclaimer too short`);
    assert.ok(c.adrUnbundledNotice.includes('ADR-0018'), `${loc.code}: missing ADR-0018 unbundled notice`);
    assert.equal(c.faqs.length, 4, `${loc.code}: expected 4 FAQs`);
    assert.doesNotMatch(JSON.stringify(c), forbiddenVpnRe, `${loc.code}: forbidden VPN/GFW phrase`);
    assert.doesNotMatch(JSON.stringify(c), /layover_pass_digital/i, `${loc.code}: fictitious SKU found`);

    // [P1-2] Verify non-English locales do NOT fall back to English for hub/route/luggage/unbundled content
    if (loc.code !== 'en') {
      assert.notEqual(c.hubs.PVG.routes['pvg-2.5'].title, enCopy.hubs.PVG.routes['pvg-2.5'].title, `${loc.code}: PVG route title still English`);
      assert.notEqual(c.hubs.CAN.luggage['can-t3'].location, enCopy.hubs.CAN.luggage['can-t3'].location, `${loc.code}: CAN T3 luggage still English`);
      assert.notEqual(c.hubs.CAN.terminalNotes.T3, enCopy.hubs.CAN.terminalNotes.T3, `${loc.code}: CAN T3 note still English`);
      assert.notEqual(c.unbundledItems.airport_express_public.title, enCopy.unbundledItems.airport_express_public.title, `${loc.code}: unbundled item still English`);
    }
  }

  // Built HTML audit across all 9 locales
  const seenTitles = new Set();
  for (const loc of LAYOVER_LOCALES) {
    const rel = `${loc.prefix}layover/index.html`;
    const full = path.join(WEB, rel);
    assert.ok(fs.existsSync(full), `missing built page web/${rel}`);
    const html = fs.readFileSync(full, 'utf8');
    assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir`);
    const titleM = html.match(/<title>([^<]+)<\/title>/);
    assert.ok(titleM && !seenTitles.has(titleM[1]), `${rel}: missing or duplicate title`);
    seenTitles.add(titleM[1]);
    assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: must have 1 H1`);
    assert.ok(html.includes('ADR-0018'), `${rel}: ADR-0018 unbundled notice missing`);
    assert.ok(html.includes('layover-nationality'), `${rel}: nationality selector missing`);
    assert.ok(html.includes('上海浦东国际机场2号航站楼（国际出发）'), `${rel}: pure Chinese BrightFace missing`);
    assert.ok(html.includes('href="/start"'), `${rel}: /start CTA missing`);
    assert.equal(html.includes('layover_pass_digital'), false, `${rel}: fictitious SKU leaked into HTML`);

    // [P1-2] Non-English built HTML must contain localized PVG route & unbundled item (not English copy)
    if (loc.code !== 'en') {
      const c = LAYOVER_FLASH_UI[loc.code];
      assert.ok(
        html.includes(c.hubs.PVG.routes['pvg-4.5'].title),
        `${rel}: localized PVG 4.5h route title missing from SSR HTML`,
      );
      assert.ok(
        html.includes(c.unbundledItems.airport_express_public.title),
        `${rel}: localized unbundled express item missing from SSR HTML`,
      );
    }

    const alts = new Map(
      [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
    );
    assert.equal(alts.size, LAYOVER_LOCALES.length + 1, `${rel}: hreflang count`);
    assert.equal(alts.get('x-default'), `${SITE_URL}/layover`);
    assert.equal(alts.get('de'), `${SITE_URL}/de/layover`);
    assert.equal(alts.get('ar'), `${SITE_URL}/ar/layover`);
  }

  // Sitemap, llms.txt, llms-full.txt & AASA alignment
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');
  for (const loc of LAYOVER_LOCALES) {
    const expectedLoc = loc.code === 'en' ? `${SITE_URL}/layover` : `${SITE_URL}/${loc.code}/layover`;
    assert.ok(sitemap.includes(`<loc>${expectedLoc}</loc>`), `sitemap.xml missing ${expectedLoc}`);
  }
  for (const name of ['llms.txt', 'llms-full.txt']) {
    const txt = fs.readFileSync(path.join(WEB, name), 'utf8');
    assert.ok(txt.includes(`${SITE_URL}/layover`), `${name} missing /layover`);
  }

  const aasa = buildAasaDocument({});
  const excluded = aasa.applinks.details[0].components.filter((c) => c.exclude).map((c) => c['/']);
  for (const ex of ['/layover', '/layover/*', '/*/layover', '/*/layover/*']) {
    assert.ok(excluded.includes(ex), `AASA missing exclude ${ex}`);
  }

  // Zero unsafe DOM sinks in new client script & lib
  const unsafe = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const rel of ['src/lib/layover-flash.ts', 'src/scripts/layover-flash-client.ts']) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, unsafe, `unsafe DOM sink in ${rel}`);
  }
});
