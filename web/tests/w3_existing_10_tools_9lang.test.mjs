// Go2China PR-W3 — Comprehensive 10 Existing Tools × 9 Languages Audit:
// - Pure logic upgrades: 65-port/24-province A→CN→B validator, 49 attractions (30 ADR-0018 official-only),
//   multi-expense trip budget split simulator, 35-corridor HSR vs flight (1:1 with OPEN_BRIDGE_PAIRS),
//   100-city taxi directory + 1080×1350 PNG layout, 28-day tax refund deadline + RMB 20k cash notice,
//   and 12-cuisine regional hidden-allergen matrix.
// - Full 90-page built HTML audit (10 tools × 9 locales) + 9 /tools hubs:
//   /de routing fix, zero non-EN English leakage, Arabic RTL/BiDi & .showcard-zh-lock,
//   unified WebApplication + Dataset + isBasedOn JSON-LD, <ToolConversionCta>, ADR-0018 & eSIM safety gate.
// - Per-tool JS split budget (≤ 12 KB gzip each) and recursive zero-unsafe-DOM-sink audit.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');

const arrivalRules = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/arrival_rules.snapshot.json'), 'utf8'),
);
const attractionRules = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/attraction_booking_rules.snapshot.json'), 'utf8'),
);
const citiesSnapshot = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/cities_places.snapshot.json'), 'utf8'),
);
const domainFoodSnapshot = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/domains/food-and-allergens.snapshot.json'), 'utf8'),
);

const {
  TRANSIT_240H_PORTS_65,
  TRANSIT_240H_PROVINCES_24,
  TRANSIT_240H_EXCLUDED_PROVINCES_7,
  TRANSIT_240H_STOPOVER_CHECKS,
  NON_240H_ENTRY_PORT_IDS,
  evaluateTransit240hRoute,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/visa-checker.ts')).href);

const {
  filterAttractionRules,
  isOfficialOnlyRule,
  resolveFormatLocale,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/ticket-calculator.ts')).href);

const { calculateTripBudgetFees } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/payment-fee.ts')).href
);

const {
  INTERCITY_CORRIDORS,
  estimateCorridorDoorToDoor,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/train-vs-flight.ts')).href);

const {
  TAXI_PHRASE_OPTIONS,
  buildTaxiCard,
  buildTaxiCityDirectory,
  planTaxiCardCanvasLayout,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/taxi-card.ts')).href);

const {
  TAX_REFUND_COUNTER_CARD,
  calculateInstantRefundDeadline,
  requiresCashCarryBorderNotice,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/tax-refund.ts')).href);

const { extractRegionalCuisineRiskMatrix } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/allergy-card.ts')).href
);

const { OPEN_BRIDGE_PAIRS } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/open-bridge.ts')).href
);

const { TOOLS_W3_SHARED_I18N } = await import(
  pathToFileURL(path.join(WEB, 'src/data/tools-w3-shared-i18n.ts')).href
);

const {
  VISA_RESTRICTED_CITIES_I18N,
  VISA_STOPOVER_LABELS_I18N,
} = await import(
  pathToFileURL(path.join(WEB, 'src/data/tools-w3-visa-ports-i18n.ts')).href
);

const LOCALES = [
  { code: 'en', prefix: '', htmlLang: 'en', dir: 'ltr' },
  { code: 'zh', prefix: 'zh/', htmlLang: 'zh-CN', dir: 'ltr' },
  { code: 'ja', prefix: 'ja/', htmlLang: 'ja', dir: 'ltr' },
  { code: 'ko', prefix: 'ko/', htmlLang: 'ko', dir: 'ltr' },
  { code: 'fr', prefix: 'fr/', htmlLang: 'fr', dir: 'ltr' },
  { code: 'es', prefix: 'es/', htmlLang: 'es', dir: 'ltr' },
  { code: 'ru', prefix: 'ru/', htmlLang: 'ru', dir: 'ltr' },
  { code: 'de', prefix: 'de/', htmlLang: 'de', dir: 'ltr' },
  { code: 'ar', prefix: 'ar/', htmlLang: 'ar', dir: 'rtl' },
];

const TEN_TOOL_ROUTES = [
  'tools/visa-free-checker',
  'tools/china-ticket-release-calculator',
  'tools/alipay-wechat-fee-calculator',
  'tools/china-train-vs-flight',
  'tools/chinese-taxi-address-card',
  'tools/china-tax-refund-calculator',
  'tools/china-esim-compatibility-checker',
  'tools/chinese-allergy-halal-card',
  'layover',
  'sim',
];

function walkJsTsFiles(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkJsTsFiles(full, out);
    } else if (/\.(ts|js|mjs|cjs)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

test('T01 240h 65-port / 24-province / A→CN→B route validator enforces official NIA boundaries', () => {
  assert.equal(TRANSIT_240H_PORTS_65.length, 65, 'expected exactly 65 official NIA 240h open ports');
  assert.equal(TRANSIT_240H_PROVINCES_24.length, 24, 'expected 24 eligible provinces/municipalities');
  assert.equal(TRANSIT_240H_EXCLUDED_PROVINCES_7.length, 7, 'expected 7 excluded provinces/regions');

  const provinceKeys = new Set(TRANSIT_240H_PROVINCES_24.map((p) => p.provinceKey));
  const restrictedCount = TRANSIT_240H_PROVINCES_24.filter((p) => p.scope === 'city_restricted').length;
  assert.equal(restrictedCount, 6, 'expected 6 city-restricted provinces');
  const seenPortIds = new Set();
  for (let i = 0; i < TRANSIT_240H_PORTS_65.length; i += 1) {
    const port = TRANSIT_240H_PORTS_65[i];
    assert.equal(port.row, i + 1, `port ${port.id} expected row ${i + 1}`);
    assert.ok(!seenPortIds.has(port.id), `duplicate 240h port id ${port.id}`);
    seenPortIds.add(port.id);
    assert.ok(provinceKeys.has(port.provinceKey), `port ${port.id} references unknown province ${port.provinceKey}`);
  }

  // Open-jaw cross-province US -> PVG -> CAN -> JP with allowed restricted-city stopover (Guilin)
  const okCross = evaluateTransit240hRoute({
    originRegion: 'US',
    destRegion: 'JP',
    entryPortId: 'sh-pvg',
    exitPortId: 'gd-can',
    stopoverCityId: 'guilin-nanning-beihai',
    entryDateIso: '2026-10-01',
  });
  assert.equal(okCross.valid, true);
  assert.equal(okCross.status, 'ok');
  assert.equal(okCross.crossProvince, true);
  assert.equal(okCross.clockStartIso, '2026-10-02');
  assert.equal(okCross.deadlineDateIso, '2026-10-11');
  assert.ok(typeof okCross.deadlineUtcMs === 'number');

  // HK / Macau / Taiwan qualify as third region
  const hkThird = evaluateTransit240hRoute({
    originRegion: 'US',
    destRegion: 'HK',
    entryPortId: 'sh-pvg',
    exitPortId: 'gd-xwk',
    entryDateIso: '2026-10-01',
  });
  assert.equal(hkThird.valid, true);
  assert.equal(hkThird.status, 'ok');
  assert.equal(hkThird.hkMacaoTaiwanAsThirdRegion, true);

  // Round-trip A -> CN -> A rejected
  const roundtrip = evaluateTransit240hRoute({
    originRegion: 'US',
    destRegion: 'US',
    entryPortId: 'sh-pvg',
    exitPortId: 'bj-pek',
  });
  assert.equal(roundtrip.valid, false);
  assert.equal(roundtrip.status, 'blocked_roundtrip_same_region');

  // Non-240h entry ports rejected (Luohu, Futian, Shenzhen Bay, Huanggang, Gongbei, Qingmao, Mohan Highway)
  assert.ok(NON_240H_ENTRY_PORT_IDS.length >= 7);
  for (const nonPort of NON_240H_ENTRY_PORT_IDS) {
    const res = evaluateTransit240hRoute({
      originRegion: 'HK',
      destRegion: 'JP',
      entryPortId: nonPort,
      exitPortId: 'gd-can',
    });
    assert.equal(res.valid, false);
    assert.equal(res.status, 'blocked_entry_port_ineligible', `expected ${nonPort} to be rejected as entry port`);
  }

  // City-restricted traps rejected (Jiuzhaigou, Shangri-La, Pingyao, Snow Town, Detian)
  const traps = TRANSIT_240H_STOPOVER_CHECKS.filter((s) => s.reasonCode === 'outside_restricted_cities');
  assert.ok(traps.length >= 5, 'expected >= 5 city-restricted traps');
  for (const trap of traps) {
    const res = evaluateTransit240hRoute({
      originRegion: 'US',
      destRegion: 'JP',
      entryPortId: 'sc-tfu',
      exitPortId: 'sh-pvg',
      stopoverCityId: trap.id,
    });
    assert.equal(res.valid, false);
    assert.equal(res.status, 'blocked_stopover_outside_restricted', `trap ${trap.id} must be flagged`);
  }

  // Excluded provinces rejected (Gansu, Tibet, Xinjiang, Inner Mongolia, Jilin)
  const excluded = TRANSIT_240H_STOPOVER_CHECKS.filter((s) => s.reasonCode === 'excluded_province');
  assert.ok(excluded.length >= 5);
  for (const ex of excluded) {
    const res = evaluateTransit240hRoute({
      originRegion: 'US',
      destRegion: 'SG',
      entryPortId: 'bj-pkx',
      exitPortId: 'sh-pvg',
      stopoverCityId: ex.id,
    });
    assert.equal(res.valid, false);
    assert.equal(res.status, 'blocked_stopover_excluded_province', `excluded ${ex.id} must be blocked`);
  }
});

test('T04/T06/T07/T10/T11/T14 pure data-driven logic expansions', () => {
  // T04: Multi-expense trip budget split simulator
  const budget = calculateTripBudgetFees(
    [
      { label: 'Coffee', amountRmb: 45, count: 4 },
      { label: 'Dinner', amountRmb: 480, count: 2 },
    ],
    1.5,
  );
  assert.equal(budget.totalSpendRmb, 1140);
  assert.equal(budget.totalTransactions, 6);
  assert.equal(budget.chargeableTransactions, 2);
  assert.equal(budget.waivedTransactions, 4);
  assert.equal(budget.unsplitWeixinFeeRmb, 28.8);
  assert.equal(budget.potentialSplitSavingsRmb, 28.8);
  assert.equal(budget.bankFxFeeRmb, 17.1);

  // T06: 28-day instant refund vs 90-day standard + RMB 20k cash carry notice + pure Chinese counter card
  const dl28 = calculateInstantRefundDeadline('2026-10-01', 'instant_in_store');
  assert.equal(dl28.valid, true);
  assert.equal(dl28.deadlineDays, 28);
  assert.equal(dl28.deadlineDateIso, '2026-10-29');

  const dl90 = calculateInstantRefundDeadline('2026-10-01', 'airport_standard');
  assert.equal(dl90.valid, true);
  assert.equal(dl90.deadlineDays, 90);
  assert.equal(dl90.deadlineDateIso, '2026-12-30');

  assert.equal(requiresCashCarryBorderNotice(0, 'cash'), false);
  assert.equal(requiresCashCarryBorderNotice(180, 'transfer'), false);
  assert.equal(requiresCashCarryBorderNotice(180, 'cash'), true);
  assert.equal(requiresCashCarryBorderNotice(20000, 'transfer'), true);
  assert.ok(TAX_REFUND_COUNTER_CARD.zh.includes('离境退税'));
  assert.ok(TAX_REFUND_COUNTER_CARD.customsReminderZh.includes('海关'));

  // T07: 49 attractions, 30 ADR-0018 official-only, search/filter & 9-locale formatter
  assert.equal(attractionRules.rules.length, 49, 'expected 49 attraction rules');
  const officialOnlyRules = attractionRules.rules.filter((r) => isOfficialOnlyRule(r));
  assert.equal(officialOnlyRules.length, 30, 'expected exactly 30 ADR-0018 official-only venues');
  const beijingOnly = filterAttractionRules(attractionRules.rules, { cityEn: 'Beijing' });
  assert.ok(beijingOnly.length >= 5 && beijingOnly.length < 49, `expected filtered Beijing rules (<49), got ${beijingOnly.length}`);
  assert.ok(beijingOnly.every((r) => r.city.en === 'Beijing'), 'cityEn filter leaked non-Beijing venue');
  const pandaMatch = filterAttractionRules(attractionRules.rules, { query: 'panda' });
  assert.ok(pandaMatch.length >= 1 && pandaMatch.length < 10, `expected narrow panda search, got ${pandaMatch.length}`);
  assert.ok(pandaMatch.some((r) => r.id === 'chengdu.panda-base'), 'panda query must match chengdu.panda-base');
  assert.equal(filterAttractionRules(attractionRules.rules, { query: 'nonexistent-xyz-999' }).length, 0);
  for (const loc of LOCALES) {
    const bcp = resolveFormatLocale(loc.code);
    assert.ok(typeof bcp === 'string' && bcp.length >= 2, `invalid format locale for ${loc.code}`);
  }

  // T01 9-language restricted-city lists & 21 stopover option completeness
  const restrictedKeys = ['Shanxi', 'Heilongjiang', 'Jiangxi', 'Guangxi', 'Sichuan', 'Yunnan'];
  for (const loc of LOCALES) {
    for (const key of restrictedKeys) {
      assert.ok(VISA_RESTRICTED_CITIES_I18N[loc.code]?.[key], `${loc.code}: missing restricted cities for ${key}`);
    }
    for (const stop of TRANSIT_240H_STOPOVER_CHECKS) {
      assert.ok(VISA_STOPOVER_LABELS_I18N[loc.code]?.[stop.id], `${loc.code}: missing stopover label ${stop.id}`);
    }
  }
  assert.equal(JSON.stringify(TOOLS_W3_SHARED_I18N.ar).includes('→'), false, 'Arabic shared i18n must use RTL ← arrows, not →');

  // T10: full-city taxi directory + 7 phrases + monotonic 1080×1350 PNG layout
  const taxiDir = buildTaxiCityDirectory(citiesSnapshot.cities);
  assert.equal(taxiDir.length, citiesSnapshot.cities.length, `expected all ${citiesSnapshot.cities.length} cities in taxi directory`);
  for (const city of taxiDir) {
    assert.ok(city.p.length >= 1, `city ${city.s} has 0 places in taxi directory`);
  }
  assert.equal(TAXI_PHRASE_OPTIONS.length, 7);
  assert.ok(TAXI_PHRASE_OPTIONS.some((p) => p.id === 'highway'));
  assert.ok(TAXI_PHRASE_OPTIONS.some((p) => p.id === 'departures'));

  const card = buildTaxiCard({
    destinationZh: '上海浦东国际机场2号航站楼（国际出发）',
    pinyin: 'Shànghǎi Pǔdōng Guójì Jīchǎng 2 Hào Hángzhànlóu',
    addressZh: '上海市浦东新区启航路300号',
    referenceEn: 'Shanghai Pudong Airport T2',
    phraseIds: ['meter', 'highway', 'departures', 'receipt'],
  });
  const layout = planTaxiCardCanvasLayout(card, (s) => s.length * 24);
  assert.equal(layout.canvasWidth, 1080);
  assert.equal(layout.canvasHeight, 1350);
  let prevY = layout.headerHeight;
  for (const b of layout.blocks) {
    for (const line of b.lines) {
      assert.ok(line.y > prevY, `non-monotonic canvas y: ${line.y} <= ${prevY}`);
      prevY = line.y;
    }
  }
  assert.ok(prevY < layout.footerY, 'canvas text blocks must stay strictly above footer');

  // T11: 12 regional Chinese cuisines + 9-language names & tips
  const cuisineMatrix = extractRegionalCuisineRiskMatrix(domainFoodSnapshot);
  assert.equal(cuisineMatrix.length, 12, 'expected 12 regional cuisines');
  for (const loc of LOCALES) {
    const bundle = TOOLS_W3_SHARED_I18N[loc.code];
    for (const cuisine of cuisineMatrix) {
      assert.ok(bundle.allergy.cuisineNames[cuisine.id], `${loc.code}: missing cuisine name ${cuisine.id}`);
      assert.ok(bundle.allergy.cuisineTrapTips[cuisine.id], `${loc.code}: missing cuisine tip ${cuisine.id}`);
    }
  }

  // T14: 35 corridors matching OPEN_BRIDGE_PAIRS 1:1 + valid city slugs + 9-language copy
  assert.equal(INTERCITY_CORRIDORS.length, 35, 'expected 35 corridors');
  const pairKeys = new Set(Object.keys(OPEN_BRIDGE_PAIRS));
  const corridorIds = new Set(INTERCITY_CORRIDORS.map((c) => c.id));
  assert.deepEqual(corridorIds, pairKeys, 'INTERCITY_CORRIDORS must match OPEN_BRIDGE_PAIRS 1:1');

  const validCitySlugs = new Set(citiesSnapshot.cities.map((c) => c.slug));
  for (const c of INTERCITY_CORRIDORS) {
    if (c.cityA !== 'hong-kong') assert.ok(validCitySlugs.has(c.cityA), `unknown cityA ${c.cityA}`);
    if (c.cityB !== 'hong-kong') assert.ok(validCitySlugs.has(c.cityB), `unknown cityB ${c.cityB}`);
    const est = estimateCorridorDoorToDoor(c, { reversed: true, relaxedBuffer: true });
    assert.ok(est.railTotalMin[0] > 0 && est.flightTotalMin[0] > 0);
    for (const loc of LOCALES) {
      const tr = TOOLS_W3_SHARED_I18N[loc.code].transit;
      assert.ok(tr.cityNames[c.cityA], `${loc.code}: missing cityName ${c.cityA}`);
      assert.ok(tr.cityNames[c.cityB], `${loc.code}: missing cityName ${c.cityB}`);
      for (const rk of c.reasonKeys) {
        assert.ok(tr.reasons[rk], `${loc.code}: missing reasonKey ${rk}`);
      }
      assert.ok(tr.tradeoffs[c.tradeoffKey], `${loc.code}: missing tradeoffKey ${c.tradeoffKey}`);
    }
  }
});

test('All 90 built tool pages (10 × 9) + 9 hubs: /de routing, zero non-EN English leaks, AR RTL/BiDi, Dataset JSON-LD & CTAs', () => {
  const nonLatinLocales = new Set(['zh', 'ja', 'ko', 'ru', 'ar']);

  // 1) All 9 /tools index hubs
  for (const loc of LOCALES) {
    const rel = `${loc.prefix}tools/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), 'utf8');
    if (loc.code === 'de') {
      assert.ok(html.includes('href="/de#workbench"'), `${rel}: German hub must link to /de#workbench`);
      assert.ok(html.includes('href="/de/guides"'), `${rel}: German hub must link to /de/guides`);
    }
    if (loc.code !== 'en') {
      assert.ok(!html.includes('>English tools<'), `${rel}: leaked hardcoded English tools link`);
    }
    if (loc.code === 'ar') {
      assert.match(html, /<html[^>]*lang="ar"[^>]*dir="rtl"/);
    }
  }

  // 2) All 90 tool pages
  for (const route of TEN_TOOL_ROUTES) {
    for (const loc of LOCALES) {
      const rel = `${loc.prefix}${route}/index.html`;
      const full = path.join(WEB, rel);
      assert.ok(fs.existsSync(full), `missing built tool page web/${rel}`);
      const html = fs.readFileSync(full, 'utf8');

      // Locale lang + dir
      assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir mismatch`);

      // German /de routing fix: never kick back to English / or /guides/
      if (loc.code === 'de') {
        const header = html.slice(html.indexOf('<header class="top">'), html.indexOf('</header>'));
        assert.ok(header.includes('href="/de#workbench"'), `${rel}: German header missing /de#workbench`);
        assert.ok(!html.includes('href="/guides/'), `${rel}: German tool page still links to English /guides/`);
      }

      // Unified JSON-LD with WebApplication + Dataset + isBasedOn + FAQPage + BreadcrumbList
      const ldM = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
      assert.ok(ldM, `${rel}: missing JSON-LD`);
      const graph = JSON.parse(ldM[1])['@graph'];
      const types = new Set(graph.map((n) => n['@type']));
      assert.ok(types.has('WebApplication'), `${rel}: missing WebApplication JSON-LD`);
      assert.ok(types.has('Dataset'), `${rel}: missing Dataset JSON-LD`);
      assert.ok(types.has('FAQPage'), `${rel}: missing FAQPage JSON-LD`);
      assert.ok(types.has('BreadcrumbList'), `${rel}: missing BreadcrumbList JSON-LD`);
      const webApp = graph.find((n) => n['@type'] === 'WebApplication');
      assert.ok(webApp?.isBasedOn?.['@id'], `${rel}: WebApplication missing isBasedOn -> Dataset link`);

      // Unified <ToolConversionCta> mounted on every tool page
      assert.ok(html.includes('data-conversion-cta="true"'), `${rel}: missing <ToolConversionCta>`);

      // Zero non-English hardcoded English leaks
      if (loc.code !== 'en') {
        assert.ok(!html.includes('>English verified version<'), `${rel}: leaked English verified version`);
        assert.ok(!html.includes('15 corridors · 14 cities + HK'), `${rel}: leaked stale 15-corridor chip`);
        if (nonLatinLocales.has(loc.code)) {
          assert.ok(!html.includes('<h2>FAQ</h2>'), `${rel}: leaked English <h2>FAQ</h2>`);
        }
        if (route === 'tools/alipay-wechat-fee-calculator') {
          assert.ok(
            !html.includes('Unverified here — check Alipay checkout'),
            `${rel}: leaked English Alipay unverified cell`,
          );
          assert.ok(
            !html.includes('Tenpay official notice: Weixin Pay international card fee policy'),
            `${rel}: leaked English Tenpay link label`,
          );
        }
        if (route === 'tools/china-train-vs-flight') {
          assert.ok(!html.includes('>High-speed rail<'), `${rel}: leaked English High-speed rail cell`);
          assert.ok(!html.includes('>Flight<'), `${rel}: leaked English Flight cell`);
          assert.ok(!html.includes('>Either<'), `${rel}: leaked English Either cell`);
        }
        if (route === 'tools/china-ticket-release-calculator') {
          assert.ok(!html.includes('>Checked:'), `${rel}: leaked English Checked: label`);
        }
        if (route === 'tools/china-tax-refund-calculator') {
          assert.ok(
            !html.includes('State Taxation Administration: Departure tax refund notices'),
            `${rel}: leaked English STA source label`,
          );
        }
        if (route === 'tools/china-esim-compatibility-checker') {
          assert.ok(
            !html.includes('China gov.cn: Applying for a SIM with your passport'),
            `${rel}: leaked English gov.cn eSIM source label`,
          );
          if (nonLatinLocales.has(loc.code)) {
            const visibleHtml = html.replace(/<script[\s\S]*?<\/script>/g, '');
            assert.ok(!visibleHtml.includes(' vs '), `${rel}: leaked English " vs " in visible HTML`);
          }
        }
        if (route === 'tools/visa-free-checker') {
          assert.ok(!html.includes('OUTSIDE 11-city limit'), `${rel}: leaked English stopover trap text`);
          assert.ok(!html.includes('NOT in 24 provinces'), `${rel}: leaked English excluded province text`);
          assert.ok(!html.includes('Harbin only'), `${rel}: leaked English Harbin only stopover text`);
          if (nonLatinLocales.has(loc.code)) {
            assert.ok(!html.includes('Taiyuan, Datong'), `${rel}: leaked English restricted cities in table`);
          }
        }
      }

      // Tool-specific compliance & feature checks
      if (route === 'tools/china-ticket-release-calculator') {
        const officialRows = html.match(/data-official-only="true"/g) || [];
        assert.equal(officialRows.length, 30, `${rel}: expected 30 ADR-0018 official-only rows`);
        assert.ok(html.includes('data-adr0018-official-only="true"'), `${rel}: CTA must be ADR-0018 locked`);
        assert.ok(!html.includes('/checkout?sku='), `${rel}: ticket tool must NEVER link to commercial /checkout`);
      }

      if (route === 'tools/china-esim-compatibility-checker') {
        assert.ok(html.includes('data-cta-mode="esim_checkout"'), `${rel}: missing esim_checkout CTA mode`);
        assert.ok(html.includes('id="esim-locked-checkout-note"'), `${rel}: missing locked-phone checkout note`);
        for (const numId of ['esim-days', 'esim-home-daily', 'esim-pack-usd']) {
          assert.match(
            html,
            new RegExp(`<input[^>]*id="${numId}"[^>]*dir="ltr"`),
            `${rel}: #${numId} missing explicit dir="ltr"`,
          );
        }
      }

      if (route === 'tools/chinese-taxi-address-card') {
        const citiesM = html.match(/<script[^>]*id="taxi-cities-data"[^>]*>([\s\S]*?)<\/script>/);
        assert.ok(citiesM, `${rel}: missing 100-city JSON payload`);
        assert.equal(JSON.parse(citiesM[1]).length, 100, `${rel}: embedded taxi-cities-data must have 100 cities`);
        assert.ok(html.includes('id="taxi-download-png"'), `${rel}: missing PNG download button`);
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing .showcard-zh-lock`);
      }

      if (route === 'tools/chinese-allergy-halal-card') {
        const cuisinesM = html.match(/<script[^>]*id="ah-cuisines-data"[^>]*>([\s\S]*?)<\/script>/);
        assert.ok(cuisinesM, `${rel}: missing 12-cuisine matrix JSON`);
        const embeddedCuisines = JSON.parse(cuisinesM[1]);
        assert.equal(embeddedCuisines.length, 12, `${rel}: embedded ah-cuisines-data must have 12 cuisines`);
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing .showcard-zh-lock`);
        assert.ok(html.includes('120'), `${rel}: China 120 emergency number missing`);
        // [P0-1 regression] Zero empty <td> cells & exact 5-column allergen risk alignment
        assert.equal(/<td[^>]*>\s*<\/td>/.test(html), false, `${rel}: empty <td> cell found in allergy/cuisine table`);
        const riskLabels = TOOLS_W3_SHARED_I18N[loc.code].allergy.riskLabels;
        for (const c of embeddedCuisines) {
          const rowRe = new RegExp(`<tr[^>]*data-cuisine-row="${c.id}"[^>]*>([\\s\\S]*?)<\\/tr>`);
          const rowM = html.match(rowRe);
          assert.ok(rowM, `${rel}: missing cuisine row ${c.id}`);
          const cells = [...rowM[1].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map((m) =>
            m[1].replace(/<[^>]+>/g, '').trim(),
          );
          assert.equal(cells.length, 6, `${rel}: cuisine ${c.id} must have 6 cells`);
          assert.equal(cells[1], riskLabels[c.peanut], `${rel}: ${c.id} peanut column mismatch`);
          assert.equal(cells[2], riskLabels[c.sesame], `${rel}: ${c.id} sesame column mismatch`);
          assert.equal(cells[3], riskLabels[c.soyWheat], `${rel}: ${c.id} soyWheat column mismatch`);
          assert.equal(cells[4], riskLabels[c.shellfish], `${rel}: ${c.id} shellfish column mismatch`);
          assert.equal(cells[5], riskLabels[c.lardTallow], `${rel}: ${c.id} lardTallow column mismatch`);
        }
      }

      if (route === 'tools/china-tax-refund-calculator') {
        assert.ok(html.includes('id="tax-deadline-ics-btn"'), `${rel}: missing 28-day deadline .ics button`);
        assert.ok(html.includes('id="tax-cash-border-warn"'), `${rel}: missing RMB 20k cash border warning`);
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing Chinese counter showcard lock`);
        assert.ok(html.includes(TAX_REFUND_COUNTER_CARD.zh), `${rel}: missing rendered Chinese counter showcard phrase`);
        assert.ok(html.includes(TAX_REFUND_COUNTER_CARD.customsReminderZh), `${rel}: missing rendered customs reminder`);
        assert.match(html, /<time[^>]*datetime="[^"]+"[^>]*dir="ltr"/, `${rel}: <time> badge missing dir="ltr"`);
      }

      if (route === 'sim') {
        assert.ok(html.includes('data-sim-app-drawer'), `${rel}: missing pre-trip China apps checklist drawer`);
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing .showcard-zh-lock on BrightFace`);
      }

      if (route === 'layover') {
        assert.ok(html.includes('showcard-zh-lock'), `${rel}: missing .showcard-zh-lock on BrightFace`);
      }

      // Arabic RTL arrow discipline: no bare → inside <a> or <button> outside <span class="dir-arrow"
      if (loc.code === 'ar') {
        const cleaned = html.replace(/<span[^>]*class="[^"]*dir-arrow[^"]*"[^>]*>→<\/span>/g, '');
        const interactiveTags = cleaned.match(/<(?:a|button)\b[^>]*>[\s\S]*?<\/(?:a|button)>/g) || [];
        for (const tag of interactiveTags) {
          assert.ok(!tag.includes('→'), `${rel}: bare RTL arrow in interactive element: ${tag.slice(0, 120)}`);
        }
      }
    }
  }
});

test('On-demand JS split (≤ 12 KB gzip per tool), Canvas LTR lock, zero unsafe sinks & zero forbidden VPN terms', () => {
  const v2Files = fs.readdirSync(path.join(WEB, 'v2'));

  // 1) Every tool client script bundle in web/v2/ must be ≤ 12 KB gzip
  const toolBundlePrefixes = [
    'VisaCheckerTool.',
    'TicketCalculatorTool.',
    'FeeCalculatorTool.',
    'TrainVsFlightTool.',
    'TaxiCardTool.',
    'TaxRefundTool.',
    'EsimCheckerTool.',
    'AllergyHalalTool.',
    'LayoverFlashTool.',
    'ChinaSimTool.',
  ];
  for (const prefix of toolBundlePrefixes) {
    const file = v2Files.find((f) => f.startsWith(prefix) && f.endsWith('.js'));
    assert.ok(file, `missing compiled bundle for ${prefix}`);
    const gzBytes = zlib.gzipSync(fs.readFileSync(path.join(WEB, 'v2', file))).length;
    assert.ok(gzBytes <= 12288, `${file} exceeds 12 KB gzip budget (${gzBytes} bytes)`);
  }

  // 2) None of the 8 /tools/* HTML pages loads the legacy monolithic bundle
  const legacyChunk = v2Files.find((f) => f.startsWith('AllergyCardWidget.') && f.endsWith('.js'));
  for (const route of TEN_TOOL_ROUTES.slice(0, 8)) {
    const html = fs.readFileSync(path.join(WEB, `${route}/index.html`), 'utf8');
    if (legacyChunk) {
      assert.ok(!html.includes(legacyChunk), `${route}: should not load AllergyCardWidget/tools-and-cards bundle`);
    }
  }

  // 3) Slimmed tools-and-cards.ts stays tiny (< 10 KB raw, down from 56 KB monolith)
  const legacySrcBytes = fs.statSync(path.join(WEB, 'src/scripts/tools-and-cards.ts')).size;
  assert.ok(legacySrcBytes < 10000, `tools-and-cards.ts should be slimmed (< 10 KB), got ${legacySrcBytes}`);

  // 4) Canvas PNG exporters lock ctx.direction = 'ltr' for Arabic RTL safety
  for (const rel of [
    'src/scripts/tools/chinese-taxi-address-card.client.ts',
    'src/scripts/tools/chinese-allergy-halal-card.client.ts',
    'src/scripts/china-sim-client.ts',
  ]) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.ok(src.includes("ctx.direction = 'ltr'"), `${rel}: missing explicit Canvas LTR lock`);
  }

  // 4b) Tax refund client uses localized daysShortSuffix instead of hardcoded English 'd'
  const taxClient = fs.readFileSync(
    path.join(WEB, 'src/scripts/tools/china-tax-refund-calculator.client.ts'),
    'utf8',
  );
  assert.ok(taxClient.includes('labels.daysShortSuffix'), 'tax refund client missing localized daysShortSuffix');
  assert.equal(taxClient.includes('${dl.deadlineDays}d'), false, 'tax refund client still hardcodes d suffix');

  // 5) eSIM client enforces commercial checkout safety gate
  const esimClient = fs.readFileSync(
    path.join(WEB, 'src/scripts/tools/china-esim-compatibility-checker.client.ts'),
    'utf8',
  );
  assert.ok(esimClient.includes('webCheckoutLane.hidden = !res.esimSupported'));
  assert.ok(esimClient.includes("'esim-fallback'"));

  // 6) Recursive zero-unsafe-DOM-sink scan across src/scripts, src/lib & v2
  const unsafe = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const dir of [path.join(WEB, 'src/scripts'), path.join(WEB, 'src/lib'), path.join(WEB, 'v2')]) {
    for (const file of walkJsTsFiles(dir)) {
      assert.doesNotMatch(
        fs.readFileSync(file, 'utf8'),
        unsafe,
        `unsafe DOM sink in ${path.relative(WEB, file)}`,
      );
    }
  }

  // 7) Zero forbidden VPN / GFW bypass phrasing in tools data
  const forbiddenVpn = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b/i;
  for (const f of fs.readdirSync(path.join(WEB, 'src/data'))) {
    if (!f.startsWith('tools-') || !f.endsWith('.ts')) continue;
    assert.doesNotMatch(
      fs.readFileSync(path.join(WEB, 'src/data', f), 'utf8'),
      forbiddenVpn,
      `forbidden VPN/GFW phrase in src/data/${f}`,
    );
  }
});
