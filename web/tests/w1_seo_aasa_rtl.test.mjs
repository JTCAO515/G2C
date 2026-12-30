// PR-W1 verification suite:
// 1. RFC 9309 robots.txt parity across `*` and all 10 named crawlers
// 2. AASA REQUIRE_APPLE_IDS=1 fail-closed gate & /datasets/* browser isolation
// 3. German (/de) homepage switcher regex fix in v2-interactive.ts & built bundle
// 4. seo.ts JSON-LD upgrade (buildToolJsonLd + Dataset, buildDatasetJsonLd, buildDataCatalogJsonLd)
// 5. Zero-PII conversion bridge (<ToolConversionCta.astro>, /r/open.astro, open-bridge.ts, client)
// 6. Arabic RTL BiDi CSS rules (v2.css) & Vercel response headers (vercel.json)
//
// Runs with zero external dependencies and zero node_modules via:
//   node --test web/tests/w1_seo_aasa_rtl.test.mjs

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SITE_URL = 'https://go2china.space';

const {
  AASA_UNIVERSAL_LINK_COMPONENTS,
  UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER,
  assertAppleIdsConfigured,
  buildAasaDocument,
  buildSmartAppBannerContent,
  isAppleIdsRequired,
  mergeAasaEnv,
  resolveAppStoreId,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/aasa.ts')).href);

const {
  ROBOTS_DISALLOW_PATHS,
  ROBOTS_USER_AGENTS,
  buildRobotsTxt,
} = await import(pathToFileURL(path.join(WEB, 'src/pages/robots.txt.ts')).href);

const {
  DEFAULT_DATASET_LICENSE,
  buildDataCatalogJsonLd,
  buildDatasetJsonLd,
  buildToolJsonLd,
} = await import(pathToFileURL(path.join(WEB, 'src/data/seo.ts')).href);

const {
  OPEN_BRIDGE_COPY,
  OPEN_BRIDGE_LANGS,
  TOOL_CONVERSION_CTA_COPY,
  buildOpenBridgePath,
  buildOpenBridgeUniversalUrl,
  describeOpenBridgeContext,
  isOfficialOnlyAttractionId,
  parseOpenBridgeParams,
  resolveReturnToolPath,
  sanitizeCompanionHref,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/open-bridge.ts')).href);

const { applyOpenBridgeToDocument } = await import(
  pathToFileURL(path.join(WEB, 'src/scripts/open-bridge-client.ts')).href
);

const EXPECTED_NAMED_UAS = [
  'Googlebot',
  'Bingbot',
  'GPTBot',
  'OAI-SearchBot',
  'ChatGPT-User',
  'PerplexityBot',
  'ClaudeBot',
  'Claude-SearchBot',
  'Applebot-Extended',
  'Google-Extended',
];

const EXPECTED_DISALLOW = [
  '/api/',
  '/chat',
  '/chat/provider-login',
  '/login',
  '/checkout',
  '/t/',
  '/r/sync',
  '/r/sim',
  '/r/open',
];

function parseRobotsGroups(rawText) {
  const groups = new Map();
  let currentUa = null;
  for (const rawLine of rawText.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) {
      if (!line) currentUa = null;
      continue;
    }
    const idx = line.indexOf(':');
    if (idx === -1) continue;
    const key = line.slice(0, idx).trim().toLowerCase();
    const val = line.slice(idx + 1).trim();
    if (key === 'user-agent') {
      currentUa = val;
      if (!groups.has(currentUa)) {
        groups.set(currentUa, { allow: [], disallow: [] });
      }
    } else if (currentUa && key === 'allow') {
      groups.get(currentUa).allow.push(val);
    } else if (currentUa && key === 'disallow') {
      groups.get(currentUa).disallow.push(val);
    }
  }
  return groups;
}

test('1. RFC 9309 robots.txt enforces identical complete Disallow list across * and all 10 named crawlers', () => {
  const generated = buildRobotsTxt();
  const builtPath = path.join(WEB, 'robots.txt');
  assert.ok(fs.existsSync(builtPath), 'missing built web/robots.txt');
  const built = fs.readFileSync(builtPath, 'utf8');
  assert.equal(built, generated, 'built web/robots.txt drifted from robots.txt.ts');

  assert.deepEqual([...ROBOTS_USER_AGENTS], ['*', ...EXPECTED_NAMED_UAS]);
  assert.deepEqual([...ROBOTS_DISALLOW_PATHS], EXPECTED_DISALLOW);

  const groups = parseRobotsGroups(built);
  for (const ua of ['*', ...EXPECTED_NAMED_UAS]) {
    const rule = groups.get(ua);
    assert.ok(rule, `robots.txt missing User-agent block: ${ua}`);
    assert.ok(rule.allow.includes('/'), `User-agent ${ua} missing Allow: /`);
    for (const blocked of EXPECTED_DISALLOW) {
      assert.ok(
        rule.disallow.includes(blocked),
        `RFC 9309 leak: User-agent ${ua} omitted Disallow: ${blocked}`,
      );
    }
  }

  assert.ok(built.includes(`Sitemap: ${SITE_URL}/sitemap.xml`));
});

test('2. AASA REQUIRE_APPLE_IDS=1 fail-closed gate, /datasets/* exclude, and BaseLayout wiring', () => {
  // Default (local/CI) build stays non-blocking and backward compatible
  assert.equal(isAppleIdsRequired({}), false);
  assert.equal(isAppleIdsRequired({ REQUIRE_APPLE_IDS: '0' }), false);
  assert.equal(assertAppleIdsConfigured({}), null);
  const defaultAasa = buildAasaDocument({});
  assert.equal(
    defaultAasa.applinks.details[0].appIDs[0],
    `${UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER}.space.go2china.app`,
  );

  // /datasets and /datasets/* are excluded in both module and built AASA
  const builtAasa = JSON.parse(
    fs.readFileSync(path.join(WEB, '.well-known/apple-app-site-association'), 'utf8'),
  );
  for (const doc of [defaultAasa, builtAasa]) {
    const excluded = doc.applinks.details[0].components.filter((c) => c.exclude === true).map((c) => c['/']);
    const allowed = doc.applinks.details[0].components.filter((c) => !c.exclude).map((c) => c['/']);
    assert.ok(excluded.includes('/datasets'), 'AASA missing /datasets exclude');
    assert.ok(excluded.includes('/datasets/*'), 'AASA missing /datasets/* exclude');
    assert.ok(!allowed.includes('/datasets/*'), 'AASA must not hijack /datasets/*');
    assert.ok(allowed.includes('/r/*'), 'AASA must retain /r/* for /r/open Universal Link');
  }
  assert.ok(
    AASA_UNIVERSAL_LINK_COMPONENTS.some((r) => r['/'] === '/datasets/*' && r.exclude === true),
  );

  // REQUIRE_APPLE_IDS=1 fail-closed checks
  assert.equal(isAppleIdsRequired({ REQUIRE_APPLE_IDS: '1' }), true);
  assert.equal(isAppleIdsRequired({ REQUIRE_APPLE_IDS: 'true' }), true);

  const badProdEnvs = [
    { REQUIRE_APPLE_IDS: '1' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5' },
    { REQUIRE_APPLE_IDS: '1', PUBLIC_APP_STORE_ID: '6740123456' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'REPLACE_TEAM_ID', PUBLIC_APP_STORE_ID: '6740123456' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'BAD', PUBLIC_APP_STORE_ID: '6740123456' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5', PUBLIC_APP_STORE_ID: '0000000000' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5', PUBLIC_APP_STORE_ID: 'not-numeric' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5', PUBLIC_APP_STORE_ID: '6740123456', APPLE_BUNDLE_ID: 'not_a_bundle' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5', PUBLIC_APP_STORE_ID: '6740123456', APPLE_BUNDLE_ID: 'bad bundle!' },
    { REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5', PUBLIC_APP_STORE_ID: '6740123456', PUBLIC_APPLE_BUNDLE_ID: 'singlelabel' },
  ];
  for (const env of badProdEnvs) {
    assert.throws(
      () => assertAppleIdsConfigured(env),
      /REQUIRE_APPLE_IDS=1/,
      `expected assertAppleIdsConfigured to throw for ${JSON.stringify(env)}`,
    );
    assert.throws(
      () => buildAasaDocument(env),
      /REQUIRE_APPLE_IDS=1/,
      `expected buildAasaDocument to throw for ${JSON.stringify(env)}`,
    );
  }

  // Valid production env passes cleanly (including Vite-coerced numeric/boolean env values & explicit valid bundle ID)
  const validProdEnv = {
    REQUIRE_APPLE_IDS: '1',
    APPLE_TEAM_ID: 'a1b2c3d4e5',
    PUBLIC_APP_STORE_ID: '6740123456',
    APPLE_BUNDLE_ID: 'space.go2china.app',
  };
  assert.deepEqual(assertAppleIdsConfigured(validProdEnv), {
    teamId: 'A1B2C3D4E5',
    appStoreId: '6740123456',
  });
  assert.deepEqual(
    assertAppleIdsConfigured({
      REQUIRE_APPLE_IDS: 1,
      APPLE_TEAM_ID: 'a1b2c3d4e5',
      PUBLIC_APP_STORE_ID: 6740123456,
    }),
    {
      teamId: 'A1B2C3D4E5',
      appStoreId: '6740123456',
    },
  );
  assert.throws(
    () => assertAppleIdsConfigured({ REQUIRE_APPLE_IDS: 1 }),
    /REQUIRE_APPLE_IDS=1/,
    'numeric REQUIRE_APPLE_IDS: 1 must also fail closed when IDs are absent',
  );
  const prodDoc = buildAasaDocument(validProdEnv);
  assert.equal(prodDoc.applinks.details[0].appIDs[0], 'A1B2C3D4E5.space.go2china.app');

  // mergeAasaEnv skips empty/whitespace primary strings so fallback process.env is never shadowed
  const mergedNoShadow = mergeAasaEnv(
    { PUBLIC_APP_STORE_ID: '', REQUIRE_APPLE_IDS: '   ', APPLE_TEAM_ID: '' },
    { PUBLIC_APP_STORE_ID: '6740123456', REQUIRE_APPLE_IDS: '1', APPLE_TEAM_ID: 'A1B2C3D4E5' },
  );
  assert.equal(mergedNoShadow.REQUIRE_APPLE_IDS, '1');
  assert.equal(mergedNoShadow.APPLE_TEAM_ID, 'A1B2C3D4E5');
  assert.equal(mergedNoShadow.PUBLIC_APP_STORE_ID, '6740123456');
  assert.deepEqual(assertAppleIdsConfigured(mergedNoShadow), {
    teamId: 'A1B2C3D4E5',
    appStoreId: '6740123456',
  });

  const mergedFallbackStoreId = mergeAasaEnv(
    { PUBLIC_APP_STORE_ID: '' },
    { APPLE_APP_STORE_ID: '6740123456' },
  );
  assert.equal(resolveAppStoreId(mergedFallbackStoreId), '6740123456');
  assert.equal(
    buildSmartAppBannerContent({
      appStoreId: resolveAppStoreId(mergedFallbackStoreId),
      canonicalUrl: `${SITE_URL}/`,
    }),
    `app-id=6740123456, app-argument=${SITE_URL}/`,
  );

  // BaseLayout.astro and r/open.astro both use mergeAasaEnv, assertAppleIdsConfigured, and resolveAppStoreId
  const baseLayoutSrc = fs.readFileSync(path.join(WEB, 'src/layouts/BaseLayout.astro'), 'utf8');
  assert.match(baseLayoutSrc, /mergeAasaEnv\s*\(/);
  assert.match(baseLayoutSrc, /assertAppleIdsConfigured\s*\(/);
  assert.match(baseLayoutSrc, /resolveAppStoreId\s*\(\s*aasaEnv\s*\)/);
  const openPageSrc = fs.readFileSync(path.join(WEB, 'src/pages/r/open.astro'), 'utf8');
  assert.match(openPageSrc, /mergeAasaEnv\s*\(/);
  assert.match(openPageSrc, /assertAppleIdsConfigured\s*\(/);
  assert.match(openPageSrc, /resolveAppStoreId\s*\(\s*aasaEnv\s*\)/);
});

test('3. v2-interactive.ts and built v2 bundle fix German /de homepage route regex', () => {
  const src = fs.readFileSync(path.join(WEB, 'src/scripts/v2-interactive.ts'), 'utf8');
  const match = src.match(/isHomeRoute[\s\S]*?(\/\^\\\/\(\?:[^/]+\)\\\/\?\$\/)\.test\(pathname\)/);
  assert.ok(match, 'could not locate isHomeRoute regex in v2-interactive.ts');
  const regexLiteral = match[1];
  const re = new RegExp(regexLiteral.slice(1, -1));

  for (const home of ['/zh', '/zh/', '/ja', '/ko', '/fr', '/es', '/ru', '/de', '/de/', '/ar', '/ar/']) {
    assert.equal(re.test(home), true, `isHomeRoute regex must match ${home}`);
  }
  for (const nonHome of ['/de/tools', '/de/guides/alipay-wechat-pay-china', '/tools', '/datasets', '/r/open']) {
    assert.equal(re.test(nonHome), false, `isHomeRoute regex must NOT match ${nonHome}`);
  }

  // Verify built BaseLayout client bundle in web/v2/ picked up the updated regex with `de`
  const v2Files = fs.readdirSync(path.join(WEB, 'v2')).filter((f) => f.startsWith('BaseLayout.') && f.endsWith('.js'));
  assert.ok(v2Files.length === 1, `expected exactly 1 built BaseLayout JS bundle in web/v2/, found ${v2Files.length}`);
  const bundle = fs.readFileSync(path.join(WEB, 'v2', v2Files[0]), 'utf8');
  assert.match(bundle, /zh\|ja\|ko\|fr\|es\|ru\|de\|ar/, 'built BaseLayout JS bundle missing `de` in isHomeRoute regex');
});

test('4. seo.ts JSON-LD: backward-compatible buildToolJsonLd + Dataset + buildDatasetJsonLd + buildDataCatalogJsonLd', () => {
  // 4a) Legacy caller without dataset remains 100% backward compatible
  const legacyLd = buildToolJsonLd({
    locale: 'en',
    slug: 'visa-free-checker',
    title: '240-Hour Visa-Free Checker',
    description: 'Verify 57-country China 240h visa-free transit rules.',
    dateModified: '2026-12-30',
    toolsLabel: 'Tools',
    faqs: [{ q: 'Is it free?', a: 'Yes.' }],
  });
  const legacyTypes = new Set(legacyLd['@graph'].map((n) => n['@type']));
  assert.ok(legacyTypes.has('WebApplication') && legacyTypes.has('BreadcrumbList') && legacyTypes.has('FAQPage'));
  assert.equal(legacyTypes.has('Dataset'), false, 'legacy call without dataset must not emit Dataset node');
  const legacyWebApp = legacyLd['@graph'].find((n) => n['@type'] === 'WebApplication');
  assert.equal(legacyWebApp.url, `${SITE_URL}/tools/visa-free-checker`);
  assert.equal('isBasedOn' in legacyWebApp, false);

  // 4b) Upgraded caller with routePath, featureList, and Dataset node (including Arabic RTL /layover)
  const datasetRef = {
    slug: 'china-visa-free-240h-65-ports-2026',
    name: 'China 240-Hour Visa-Free Transit & 65 Open Ports Dataset (2026)',
    description: 'Verified NIA 57-country & 65-port transit policy dataset.',
    dateModified: '2026-12-30',
    officialSources: ['https://en.nia.gov.cn/n147418/n147463/c243290/content.html'],
  };
  const upgradedLd = buildToolJsonLd({
    locale: 'ar',
    routePath: '/layover',
    title: 'مخطط التوقف السريع في الصين',
    description: 'حاسبة وقت التوقف 6-24 ساعة.',
    datePublished: '2026-12-29',
    dateModified: '2026-12-30',
    toolsLabel: 'الأدوات',
    featureList: ['Conservative turnback redline', '65-port 240h eligibility check'],
    dataset: datasetRef,
    faqs: [{ q: 'هل الأداة مجانية؟', a: 'نعم.' }],
  });
  const upgradedWebApp = upgradedLd['@graph'].find((n) => n['@type'] === 'WebApplication');
  const datasetNode = upgradedLd['@graph'].find((n) => n['@type'] === 'Dataset');
  assert.ok(upgradedWebApp, 'missing WebApplication node');
  assert.ok(datasetNode, 'missing Dataset node');
  assert.equal(upgradedWebApp.url, `${SITE_URL}/ar/layover`);
  assert.equal(upgradedWebApp.inLanguage, 'ar');
  assert.deepEqual(upgradedWebApp.isBasedOn, {
    '@id': `${SITE_URL}/datasets/china-visa-free-240h-65-ports-2026#dataset`,
  });
  assert.equal(datasetNode['@id'], upgradedWebApp.isBasedOn['@id']);
  assert.equal(datasetNode.license, DEFAULT_DATASET_LICENSE);
  assert.equal(datasetNode.isAccessibleForFree, true);
  assert.deepEqual(datasetNode.citation, datasetRef.officialSources);
  assert.equal(datasetNode.distribution.length, 2);
  assert.deepEqual(
    datasetNode.distribution.map((d) => [d.encodingFormat, d.contentUrl]),
    [
      ['application/json', `${SITE_URL}/datasets/china-visa-free-240h-65-ports-2026.json`],
      ['text/markdown', `${SITE_URL}/datasets/china-visa-free-240h-65-ports-2026.md`],
    ],
  );

  // 4c) buildDatasetJsonLd
  const dsPageLd = buildDatasetJsonLd({
    slug: 'china-top-49-attractions-foreign-passport-booking',
    name: 'Top 49 China Attractions Foreign-Passport Booking Dataset',
    description: 'Verified booking windows, release times, closures, and ADR-0018 official-only status.',
    dateModified: '2026-12-30',
    officialSources: ['https://www.dpm.org.cn/'],
    keywords: ['China attractions', 'Forbidden City tickets'],
    faqs: [{ q: 'Are official-only venues commission-free?', a: 'Yes, 30 venues carry zero commissions.' }],
  });
  const dsNode = dsPageLd['@graph'].find((n) => n['@type'] === 'Dataset');
  const wpNode = dsPageLd['@graph'].find((n) => n['@type'] === 'WebPage');
  assert.ok(dsNode && wpNode);
  assert.deepEqual(dsNode.includedInDataCatalog, { '@id': `${SITE_URL}/datasets#datacatalog` });
  assert.deepEqual(wpNode.mainEntity, { '@id': dsNode['@id'] });
  assert.ok(dsPageLd['@graph'].some((n) => n['@type'] === 'FAQPage'));
  assert.ok(dsPageLd['@graph'].some((n) => n['@type'] === 'BreadcrumbList'));

  // 4d) buildDataCatalogJsonLd
  const catalogLd = buildDataCatalogJsonLd({
    title: 'Go2China Open Verified China Travel Datasets',
    description: 'CC-BY-4.0 machine-readable JSON & Markdown datasets backed by official S1/S2 sources.',
    dateModified: '2026-12-30',
    datasets: [
      {
        slug: 'china-visa-free-240h-65-ports-2026',
        name: '240h Visa-Free Transit Dataset',
        description: '57 countries and 65 ports.',
        dateModified: '2026-12-30',
      },
      {
        slug: 'china-top-49-attractions-foreign-passport-booking',
        name: 'Top 49 Attractions Dataset',
        description: '49 verified booking rules.',
        dateModified: '2026-12-30',
      },
    ],
  });
  const catNode = catalogLd['@graph'].find((n) => n['@type'] === 'DataCatalog');
  assert.ok(catNode, 'missing DataCatalog node');
  assert.equal(catNode['@id'], `${SITE_URL}/datasets#datacatalog`);
  assert.equal(catNode.license, DEFAULT_DATASET_LICENSE);
  assert.equal(catNode.dataset.length, 2);
  assert.equal(catNode.dataset[0].distribution[0].encodingFormat, 'application/json');
  assert.equal(catNode.dataset[0].distribution[1].encodingFormat, 'text/markdown');
});

test('5. Zero-PII /r/open bridge & <ToolConversionCta.astro>: strict whitelist, anti-XSS/PII, fail-closed App Store & ADR-0018', () => {
  // 5a) Valid whitelisted params parse cleanly & normalize
  const valid = parseOpenBridgeParams(
    '?tool=tickets&lang=de&hub=pvg&cc=us&att=beijing-palace-museum&pair=shanghai-beijing&src=tool_cta',
  );
  assert.equal(valid.tool, 'tickets');
  assert.equal(valid.lang, 'de');
  assert.equal(valid.hub, 'PVG');
  assert.equal(valid.cc, 'US');
  assert.equal(valid.att, 'beijing.palace-museum');
  assert.equal(valid.pair, 'shanghai-beijing');
  assert.equal(valid.src, 'tool_cta');
  assert.equal(valid.droppedUnknownKeys, 0);
  assert.equal(valid.droppedInvalidValues, 0);
  assert.equal(isOfficialOnlyAttractionId(valid.att), true);
  assert.equal(isOfficialOnlyAttractionId('beijing.mutianyu'), false);

  assert.equal(
    buildOpenBridgePath(valid),
    '/r/open?tool=tickets&lang=de&hub=PVG&cc=US&att=beijing.palace-museum&pair=shanghai-beijing&src=tool_cta',
  );
  assert.equal(
    resolveReturnToolPath(valid),
    '/de/tools/china-ticket-release-calculator?attraction=beijing.palace-museum',
  );

  const arTrain = parseOpenBridgeParams('?tool=train-flight&lang=ar&pair=beijing-xian');
  assert.equal(resolveReturnToolPath(arTrain), '/ar/tools/china-train-vs-flight?pair=beijing-xian');

  const datasetLink = parseOpenBridgeParams('?tool=datasets&lang=ja');
  assert.equal(resolveReturnToolPath(datasetLink), '/datasets');

  // 5b) Hostile XSS & PII injection query is 100% dropped with zero echo
  const hostileQuery =
    '?tool=<script>alert(1)</script>' +
    '&lang=javascript:alert(1)' +
    '&hub=ROOM1204' +
    '&cc=ZZ' +
    '&att=john.smith-passport-E12345678' +
    '&pair=<img/src=x/onerror=alert(1)>' +
    '&src=victim@example.com' +
    '&email=secret@example.com' +
    '&name=Alice' +
    '&phone=+1-415-555-0199';

  const parsedHostile = parseOpenBridgeParams(hostileQuery);
  assert.equal(parsedHostile.tool, null);
  assert.equal(parsedHostile.lang, 'en');
  assert.equal(parsedHostile.hub, null);
  assert.equal(parsedHostile.cc, null);
  assert.equal(parsedHostile.att, null);
  assert.equal(parsedHostile.pair, null);
  assert.equal(parsedHostile.src, null);
  assert.equal(parsedHostile.droppedUnknownKeys, 3);
  assert.equal(parsedHostile.droppedInvalidValues, 7);

  const allOutputs = JSON.stringify({
    path: buildOpenBridgePath(parsedHostile),
    universal: buildOpenBridgeUniversalUrl(parsedHostile),
    ret: resolveReturnToolPath(parsedHostile),
    chips: describeOpenBridgeContext(parsedHostile),
  });
  for (const forbidden of ['<script', 'alert', 'javascript:', 'ROOM1204', 'john.smith', 'E12345678', 'victim@', 'secret@', 'Alice', '555-0199']) {
    assert.ok(!allOutputs.includes(forbidden), `hostile/PII payload echoed: ${forbidden}`);
  }
  assert.equal(buildOpenBridgePath(parsedHostile), '/r/open');
  assert.equal(resolveReturnToolPath(parsedHostile), '/tools');

  // 5c) All 9 languages present in CTA & /r/open copy with zero forbidden VPN/GFW terms
  const forbiddenComplianceRe = /翻墙|梯子|科学上网|bypass\s+gfw|\bvpn\b|support@go2china\.space|CJ Agent/i;
  for (const loc of OPEN_BRIDGE_LANGS) {
    assert.ok(TOOL_CONVERSION_CTA_COPY[loc], `missing TOOL_CONVERSION_CTA_COPY.${loc}`);
    assert.ok(OPEN_BRIDGE_COPY[loc], `missing OPEN_BRIDGE_COPY.${loc}`);
    assert.doesNotMatch(JSON.stringify(TOOL_CONVERSION_CTA_COPY[loc]), forbiddenComplianceRe);
    assert.doesNotMatch(JSON.stringify(OPEN_BRIDGE_COPY[loc]), forbiddenComplianceRe);
  }

  // 5d) <ToolConversionCta.astro> source audit + Open Redirect defense (sanitizeCompanionHref)
  for (const safe of ['/tools/visa-free-checker', '/layover', ' /sim ', '/de/tools/china-ticket-release-calculator?attraction=beijing.palace-museum']) {
    assert.equal(sanitizeCompanionHref(safe), safe.trim(), `expected safe companion href: ${safe}`);
  }
  for (const unsafe of ['//evil.com', '//evil.com/phish', '/\\evil.com', '/\\\\evil.com', 'javascript:alert(1)', 'https://evil.com', '/tools/has space', '/tools/a\nb', '', '   ', null, undefined]) {
    assert.equal(sanitizeCompanionHref(unsafe), null, `expected rejected companion href: ${String(unsafe)}`);
  }

  const ctaSrc = fs.readFileSync(path.join(WEB, 'src/components/ToolConversionCta.astro'), 'utf8');
  assert.doesNotMatch(ctaSrc, /<script\b/i, 'ToolConversionCta.astro must remain pure static with zero scripts');
  assert.ok(ctaSrc.includes('sanitizeCompanionHref('), 'ToolConversionCta.astro must use sanitizeCompanionHref');
  assert.ok(!ctaSrc.includes(".startsWith('/')"), 'ToolConversionCta.astro must not use loose .startsWith("/")');
  assert.ok(ctaSrc.includes('data-cta-channel="app-universal-link"'));
  assert.ok(ctaSrc.includes('data-cta-channel="web-checkout"'));
  assert.ok(ctaSrc.includes('data-adr0018-official-only='));
  assert.ok(ctaSrc.includes('href="/start"'));
  assert.ok(ctaSrc.includes('href="/checkout?sku=starter_pack_3499"'));
  assert.ok(ctaSrc.includes('class="dir-arrow"'));

  // 5d-2) Runtime DOM test of open-bridge-client.ts: ADR-0018 web-checkout hiding + RTL BiDi chip isolation
  function createMockOpenBridgeDoc() {
    function makeEl(tag = 'div') {
      const attrs = new Map();
      const children = [];
      const classes = new Set();
      return {
        tagName: tag.toUpperCase(),
        textContent: '',
        hidden: false,
        attrs,
        children,
        get className() { return [...classes].join(' '); },
        set className(val) {
          classes.clear();
          for (const tok of String(val || '').split(/\s+/).filter(Boolean)) classes.add(tok);
        },
        classList: {
          add(...tokens) { for (const t of tokens) classes.add(t); },
          contains(token) { return classes.has(token); },
        },
        setAttribute(k, v) { attrs.set(k, String(v)); },
        getAttribute(k) { return attrs.get(k) ?? null; },
        get firstChild() { return children[0] ?? null; },
        removeChild(node) {
          const idx = children.indexOf(node);
          if (idx >= 0) children.splice(idx, 1);
          return node;
        },
        append(...nodes) { children.push(...nodes); },
      };
    }

    const byId = new Map();
    for (const id of [
      'open-kicker', 'open-heading', 'open-lead', 'open-context-label', 'open-appstore-label',
      'open-return-label', 'open-start-label', 'open-qr-heading', 'open-qr-caption',
      'open-official-banner', 'open-privacy-note', 'open-return-tool-btn',
      'open-bridge-context', 'open-context-chips', 'open-qr-mount',
    ]) {
      byId.set(id, makeEl());
    }
    const webCheckoutZone = makeEl('section');
    const docEl = { lang: 'en', dir: 'ltr', dataset: { locale: 'en' } };
    return {
      documentElement: docEl,
      byId,
      webCheckoutZone,
      getElementById(id) { return byId.get(id) ?? null; },
      querySelector(sel) { return sel === '[data-bridge-zone="web-checkout"]' ? webCheckoutZone : null; },
      createElement(tag) { return makeEl(tag); },
      createElementNS(_ns, tag) { return makeEl(tag); },
    };
  }

  // Official-only attraction (The Palace Museum) hides web-checkout zone and shows official banner
  const officialDoc = createMockOpenBridgeDoc();
  applyOpenBridgeToDocument(officialDoc, '?tool=tickets&att=beijing.palace-museum&lang=ar&hub=PVG&cc=US');
  assert.equal(officialDoc.documentElement.lang, 'ar');
  assert.equal(officialDoc.documentElement.dir, 'rtl');
  assert.equal(officialDoc.byId.get('open-official-banner').hidden, false, 'official-only venue must show ADR-0018 banner');
  assert.equal(officialDoc.webCheckoutZone.hidden, true, 'official-only venue must hide [data-bridge-zone="web-checkout"]');
  assert.equal(
    officialDoc.byId.get('open-return-tool-btn').getAttribute('href'),
    '/ar/tools/china-ticket-release-calculator?attraction=beijing.palace-museum',
  );
  const officialChips = officialDoc.byId.get('open-context-chips').children;
  assert.equal(officialChips.length, 4, 'expected tool, hub, cc, att chips');
  for (const chipEl of officialChips) {
    assert.equal(chipEl.getAttribute('dir'), 'ltr', `chip "${chipEl.textContent}" missing dir="ltr"`);
    assert.equal(chipEl.classList.contains('bidi-ltr'), true, `chip "${chipEl.textContent}" missing bidi-ltr class`);
  }

  // Non-exclusive attraction keeps web-checkout zone visible and hides official banner
  const partnerDoc = createMockOpenBridgeDoc();
  applyOpenBridgeToDocument(partnerDoc, '?tool=tickets&att=beijing.mutianyu&lang=en');
  assert.equal(partnerDoc.byId.get('open-official-banner').hidden, true);
  assert.equal(partnerDoc.webCheckoutZone.hidden, false, 'non-exclusive attraction must keep web-checkout visible');

  // Arabic RTL with ?lang=ar&tool=visa-240h and pair=shanghai-beijing sets dir="ltr" + bidi-ltr on ALL chips
  const arVisaPairDoc = createMockOpenBridgeDoc();
  applyOpenBridgeToDocument(arVisaPairDoc, '?lang=ar&tool=visa-240h&pair=shanghai-beijing');
  assert.equal(arVisaPairDoc.documentElement.dir, 'rtl');
  assert.equal(arVisaPairDoc.webCheckoutZone.hidden, false);
  const arChips = arVisaPairDoc.byId.get('open-context-chips').children;
  assert.equal(arChips.length, 2, 'expected tool and pair chips');
  for (const chipEl of arChips) {
    assert.equal(chipEl.getAttribute('dir'), 'ltr', `Arabic RTL chip "${chipEl.textContent}" must set dir="ltr"`);
    assert.equal(chipEl.classList.contains('bidi-ltr'), true, `Arabic RTL chip "${chipEl.textContent}" must include bidi-ltr`);
  }

  // 5e) Built web/r/open/index.html audit: noindex, fail-closed App Store button, QR SVG, zero third-party
  const builtOpenPath = path.join(WEB, 'r/open/index.html');
  assert.ok(fs.existsSync(builtOpenPath), 'missing built web/r/open/index.html');
  const openHtml = fs.readFileSync(builtOpenPath, 'utf8');
  assert.match(openHtml, /<meta\s+name="robots"\s+content="noindex,\s*nofollow"/);
  assert.match(openHtml, /<meta\s+name="referrer"\s+content="no-referrer"/);
  assert.ok(openHtml.includes('data-app-store-configured="false"'), 'default build must fail-closed App Store state');
  assert.ok(!openHtml.includes('apps.apple.com'), 'default build must hide App Store URL when PUBLIC_APP_STORE_ID unset');
  assert.ok(!openHtml.includes('id="open-appstore-btn"'), 'default build must omit App Store button when unset');
  assert.ok(!openHtml.includes('name="apple-itunes-app"'), 'default build must omit Smart App Banner when unset');
  assert.ok(openHtml.includes('href="/start"'), '/r/open missing /start link');
  assert.ok(openHtml.includes('href="/tools"'), '/r/open missing default return-to-tool link');
  assert.ok(openHtml.includes('data-qr-ec="M"'), '/r/open missing SSR ISO/IEC 18004 QR SVG');
  assert.doesNotMatch(openHtml, /fonts\.googleapis|googletagmanager|cdn\.jsdelivr|unpkg\.com/i);

  // /r/open must never be indexed in sitemap.xml
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');
  assert.ok(!sitemap.includes('/r/open'), 'sitemap.xml must NOT include noindex /r/open');

  // 5f) Zero unsafe DOM sinks or storage writes in open-bridge.ts & open-bridge-client.ts
  const unsafeRe = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval|localStorage|sessionStorage|document\.cookie)\b|\bnew\s+Function\s*\(/;
  for (const rel of ['src/lib/open-bridge.ts', 'src/scripts/open-bridge-client.ts']) {
    const code = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(code, unsafeRe, `unsafe DOM sink or storage write in ${rel}`);
  }
});

test('6. Arabic RTL BiDi CSS rules (v2.css) & Vercel headers (vercel.json) for /datasets/*.json and /r/open', () => {
  const css = fs.readFileSync(path.join(WEB, 'src/styles/v2.css'), 'utf8');

  // Logical properties
  assert.match(css, /\.dataset-meta-bar[\s\S]*?padding-inline:\s*16px/);
  assert.match(css, /\.dataset-meta-bar[\s\S]*?border-inline-start:\s*3px solid var\(--crimson\)/);
  assert.match(css, /\.tool-conversion-cta[\s\S]*?border-inline-start:\s*3px solid var\(--crimson\)/);

  // Directional arrow mirror
  assert.match(css, /:dir\(rtl\)\s+\.dir-arrow\s*\{[^}]*transform:\s*scaleX\(-1\)/);

  // BiDi isolation + numeric/date/time inputs
  assert.match(css, /\[dir="rtl"\]\s+\.bidi-ltr[\s\S]*?direction:\s*ltr;[\s\S]*?unicode-bidi:\s*isolate;/);
  assert.match(css, /\[dir="rtl"\]\s+input\[type="number"\][\s\S]*?input\[type="date"\][\s\S]*?input\[type="time"\][\s\S]*?text-align:\s*end;/);

  // Pure Chinese show-cards locked LTR
  assert.match(css, /\.showcard-zh-lock,\s*\.layover-brightface-zh[\s\S]*?direction:\s*ltr;[\s\S]*?unicode-bidi:\s*isolate;[\s\S]*?text-align:\s*left;/);

  // RTL wide tables & heatmaps scroll container
  assert.match(css, /\[dir="rtl"\]\s+\.method-table-wrap,\s*\[dir="rtl"\]\s+\.heatmap-scroll-wrap\s*\{[^}]*direction:\s*rtl;[^}]*overflow-x:\s*auto;/);

  // Arabic letter-spacing: 0 !important (including h4, editorial-kicker, foot-colophon, sim badges) and line-height: 1.78
  assert.match(css, /:lang\(ar\)\s+\.editorial-kicker\s*\{[^}]*letter-spacing:\s*0;/);
  assert.doesNotMatch(css, /:lang\(ar\)\s+\.editorial-kicker\s*\{[^}]*letter-spacing:\s*0\.02em/);
  const arZeroSpacingMatch = css.match(
    /(:lang\(ar\)[^{]+)\{[^}]*letter-spacing:\s*0\s*!important;/,
  );
  assert.ok(arZeroSpacingMatch, 'missing :lang(ar) letter-spacing: 0 !important block');
  for (const sel of [
    ':lang(ar) h1',
    ':lang(ar) h2',
    ':lang(ar) h3',
    ':lang(ar) h4',
    ':lang(ar) .btn',
    ':lang(ar) .eyebrow',
    ':lang(ar) .editorial-kicker',
    ':lang(ar) .foot-colophon',
    ':lang(ar) .sim-stage-badge',
    ':lang(ar) .sim-passport-brand',
    ':lang(ar) .sim-seal-kicker',
  ]) {
    assert.ok(arZeroSpacingMatch[1].includes(sel), `Arabic letter-spacing: 0 !important block missing ${sel}`);
  }
  assert.match(css, /:lang\(ar\)\s+body\s*\{[^}]*line-height:\s*1\.78;/);

  // vercel.json headers
  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, 'vercel.json'), 'utf8'));
  const headersBySource = new Map(vercel.headers.map((h) => [h.source, h.headers]));

  const datasetJsonHeaders = headersBySource.get('/datasets/(.*)\\.json');
  assert.ok(datasetJsonHeaders, 'vercel.json missing /datasets/(.*)\\.json header rule');
  const dsMap = new Map(datasetJsonHeaders.map((h) => [h.key, h.value]));
  assert.equal(dsMap.get('Content-Type'), 'application/json; charset=utf-8');
  assert.equal(dsMap.get('Cache-Control'), 'public, max-age=3600');
  assert.equal(dsMap.get('Access-Control-Allow-Origin'), '*');

  const rOpenHeaders = headersBySource.get('/r/open');
  assert.ok(rOpenHeaders, 'vercel.json missing /r/open header rule');
  const rOpenMap = new Map(rOpenHeaders.map((h) => [h.key, h.value]));
  assert.equal(rOpenMap.get('X-Robots-Tag'), 'noindex, nofollow');
  assert.equal(rOpenMap.get('Referrer-Policy'), 'no-referrer');
  assert.equal(rOpenMap.get('Cache-Control'), 'private, no-store');
});
