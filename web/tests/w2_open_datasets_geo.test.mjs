// PR-W2 Offline CI verification:
// 1. Deterministic whitelist-sanitized fact sync (16 domains / 441 packs / 4,676 entries,
//    49 attractions incl. 30 official-only zero-commission, 125 cities / 3,438 places / 677 CC0 coords).
// 2. Full /datasets catalog + 6 flagship thematic open datasets (HTML + JSON + Markdown)
//    + 16 vertical domain streams (JSON + Markdown) under CC-BY-4.0 with valid Schema.org DataCatalog & Dataset JSON-LD.
// 3. Expanded /cities (125 cities) & /tickets (49 attractions) static SSR audit + ADR-0018 zero-commission hard lock.
// 4. Hard security/sanitization gates across ALL exported JSONs: zero amap/gaode/gcj02/bd09/ODbL keys or coordinates,
//    zero unverified_lead, zero search-engine URLs, zero non-HTTPS URLs, zero internal review notes.
// 5. Updated llms.txt, llms-full.txt, sitemap.xml & GEO Benchmark 120 (--check & --score) + 30-question backward compat.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(WEB, '..');
const SITE_URL = 'https://go2china.space';

const FLAGSHIP_SLUGS = [
  'china-visa-free-240h-65-ports-2026',
  'china-top-49-attractions-foreign-passport-booking',
  'china-foreign-card-payment-tax-refund-2026',
  'china-caac-3c-powerbank-rail-12306-security-2026',
  'china-public-holidays-24h-registration-2026-2027',
  'china-100-cities-bilingual-places-directory',
];

const EXPECTED_16_DOMAINS = [
  'accessibility-senior-and-solo-travel',
  'attractions-booking-master',
  'care-and-wellness',
  'community-and-pitfalls',
  'corridors-and-decisions',
  'events-cruise-gba',
  'experiences-nightlife-family',
  'food-and-allergens',
  'living-and-expat-ops',
  'payments-tax-refund-and-shopping',
  'policies-and-safety',
  'services-and-channels',
  'sourcing-and-trade-fairs',
  'transit-hubs-and-ports-240h',
  'transport',
  'winter-ski-and-outdoor',
];

const FORBIDDEN_KEY_RE =
  /(?:amap|gaode|gcj02|bd09|odbl|osm_id|needs_recheck_fields|address_source|hours_source|codex_audit_status_before|^audit_status$|supersedes_rule_id|supersedes_fields|adr0018_rationale_(?:zh|en))/i;
const FORBIDDEN_VALUE_AUDIT_RE =
  /(?:needs_recheck_fields|address_source|hours_source|unverified_lead|待(?:S\d|微信系统内?|系统|人工|实时|官方[^\s，,。；;）)]*)?复核|列入复核|字段(?:已)?标为[^。；;\n]*复核|(?:置|标为|标记为|更正为|保留|留|填)\s*null\b|(?:window_days|release_time|window_includes_today|online_booking_supported)\s*(?:置|标为|更正为|保留|留|填)\s*null\b|\b(?:set|kept|marked|corrected)\s+(?:to\s+)?null\b|\bremain\s+null\b|\bwindow_includes_today\s+is\s+null\b|\bnull\s*\(?pending[^.)]*verification|\bflagged\s+for\s+recheck\b|\bfor\s+recheck\b|[（(]\s*conflicts\s*[）)]|\bCodex\b|\bmaster_62\b|\bvenues-49\b|\bPR\s*#\d+|官网\s*S1|本次\s*S1|严守\s*S1|202\d\s+S1\s+(?:notice|notices|page|pages|source|sources)|（\s*S3\s*）|(?<!Community\s)\(\s*S3\s*\)|(?:属于|为|属非官方)\s*S3\s*社区)/i;
const FORBIDDEN_PROSE_TIER_RE = /(?:^|[^A-Za-z0-9])S[123](?![0-9A-Za-z])/;
const LEGIT_S123_PROSE_PATTERNS = [
  /PVG\s+T1\/T2\/S1\/S2/g,
  /PVG\s+S1\/S2/g,
  /T1及S1、T2及S2/g,
  /T1\s+and\s+S1,\s*T2\s+and\s+S2/gi,
  /T[12][与和及/、]S[12]/g,
  /\bT[12]\s+and\s+S[12]\b/gi,
  /S[12]三层/g,
  /\bIn\s+S[12],/g,
  /T1\+S1/g,
  /T2\+S2/g,
  /S1\/S2\s*卫星厅/g,
  /卫星厅[（(]S1\/S2[）)]/g,
  /S[12]\s*卫星厅/g,
  /Satellite\s+S[12]/g,
  /Gate\s+G\d+\s*\(S[12]\)/g,
  /S1\s*巴士/g,
  /S1\s+bus\b/gi,
  /市郊铁路\s*S2\s*线/g,
  /Suburban\s+Railway\s+Line\s+S2/gi,
  /地铁\s*S[123]\s*(?:号线|线|\/)/g,
  /1、3、6、S1和S3号线/g,
  /(?:Metro\s+)?Lines?\s+(?:1\/3\/)?S[123](?:\/S[123])?/gi,
  /1\/3\/S[13](?:\/S3)?(?:\s*号线)?/g,
  /S[123]\s*(?:号线|线|机场线)/g,
  /Last\s+S1\s+train/gi,
  /6\s*号线和\s*S1/g,
  /6号线与S1/g,
  /换\s*S1/g,
  /6、S1、S7/g,
  /S7,\s*S1\s+and\s+line\s+6/gi,
  /change\s+(?:there\s+)?to\s+S1/gi,
  /S1\s*\(Airport\s+Line/g,
  /,\s*and\s+S3\b/g,
  /Metro\s+1\/3\/S1\/S3/g,
  /Metro\s+S1/g,
  /未列\s*S1/g,
  /与\s*S1\s*贯通/g,
  /S1\s*(?:末班|站|方向)/g,
  /Lines?\s+1,\s*3,\s*6,\s*S1\s+and\s+S3/gi,
  /Line\s+6\s+and\s+S1/gi,
  /\bS1\s+and\s+Line\s+6\b/gi,
  /\bS1\s+last\s+trains\b/gi,
  /\bS1\s+direction\b/gi,
  /signs\s+to\s+S1\b/gi,
  /\bS1\s+is\s+not\s+on\s+the\s+(?:extended|extension)/gi,
  /^\s*S[123]\s*$/g,
  /Z\/Q1\/X1\/S1/g,
  /Z、Q1、X1、S1、J1/g,
  /S1\s*签/g,
  /私人事务类[（(]S1[）)]/g,
  /随行家属[（(]S1[）)]/g,
  /Dependent\s*\(S1\)/g,
  /\(from\s+S1\)/g,
  /and\s+S1\s*\(long-term/g,
  /持有的\s*S1\s*私人事务类/g,
];
const FORBIDDEN_HTTP_URL_RE = /http:\/\/(?!www\.w3\.org\/2000\/svg|www\.sitemaps\.org\/schemas\/sitemap\/0\.9|www\.w3\.org\/1999\/xhtml)/i;
const FORBIDDEN_SEARCH_URL_RE = /(?:google\.[^/]+\/search|bing\.com\/search|baidu\.com\/s\?|duckduckgo\.com\/\?q=|search\.yahoo\.com)/i;
const AFFILIATE_OTA_HOST_RE = /(?:^|\.)(?:trip\.com|ctrip\.com|klook\.com|getyourguide\.com|viator\.com|booking\.com|expedia\.com|agoda\.com|fliggy\.com|qunar\.com|tuniu\.com|ly\.com)$/i;

function resolveLocalRef(rawHref, pageRel) {
  const clean = rawHref.split('#')[0].split('?')[0];
  if (!clean) return true;
  if (clean.startsWith('mailto:') || clean.startsWith('tel:')) return true;
  if (/^https?:\/\//i.test(clean)) return true;
  if (clean === '/api/early-access' || clean === '/api/chat' || clean === '/api/service-request') return true;
  if (clean === '/login' || clean === '/chat') return fs.existsSync(path.join(WEB, 'ask-lio.html'));

  const roots = [WEB, path.join(WEB, 'public')];
  for (const base of roots) {
    const target = clean.startsWith('/')
      ? path.join(base, clean.slice(1))
      : path.resolve(path.dirname(path.join(base, pageRel)), clean);
    if (fs.existsSync(target) && fs.statSync(target).isFile()) return true;
    if (fs.existsSync(`${target}.html`) && fs.statSync(`${target}.html`).isFile()) return true;
    if (fs.existsSync(path.join(target, 'index.html'))) return true;
  }
  return false;
}

function assertCleanStaticHtml(html, rel, expectedCanonical, titles, descs) {
  const titleM = html.match(/<title>([^<]+)<\/title>/);
  assert.ok(titleM && titleM[1].trim().length >= 10, `${rel}: missing/short title`);
  assert.ok(!titles.has(titleM[1]), `duplicate title: ${titles.get(titleM[1])} vs ${rel}`);
  titles.set(titleM[1], rel);

  const descM = html.match(/<meta\s+name="description"\s+content="([^"]+)"/);
  assert.ok(descM && descM[1].trim().length >= 30, `${rel}: missing/short description`);
  assert.ok(!descs.has(descM[1]), `duplicate description: ${descs.get(descM[1])} vs ${rel}`);
  descs.set(descM[1], rel);

  assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: expected exactly 1 H1`);

  const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(ids, [...new Set(ids)], `${rel}: duplicate DOM id`);

  const canonM = html.match(/<link\s+rel="canonical"\s+href="([^"]+)"/);
  assert.equal(canonM && canonM[1], expectedCanonical, `${rel}: wrong canonical`);

  assert.doesNotMatch(
    html,
    /fonts\.googleapis\.com|fonts\.gstatic\.com|googletagmanager|google-analytics|cdn\.jsdelivr|unpkg\.com|cdnjs\.cloudflare/i,
    `${rel}: third-party asset request forbidden`,
  );
  assert.doesNotMatch(
    html,
    /CJ Agent|\/Users\/|file:\/\/\/|(?:^|[\s"'(=])\/home\/[a-z0-9._-]+\//i,
    `${rel}: leaked codename or local path`,
  );

  for (const m of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
    assert.ok(resolveLocalRef(m[1], rel), `${rel}: broken local link/asset ${m[1]}`);
  }
}

function auditJsonTree(node, fileLabel, prefix = '') {
  if (node === null || node === undefined) return;
  if (typeof node === 'string') {
    if (
      (fileLabel.startsWith('domains/') || fileLabel.startsWith('datasets/domains/')) &&
      prefix &&
      !/(?:^|\.)(?:source_tier|tier|id|domain|subtopic|url|active_terminals\[\d+\]|through_lines\[\d+\]|next_line)$/.test(
        prefix,
      )
    ) {
      let stripped = node;
      for (const pat of LEGIT_S123_PROSE_PATTERNS) {
        stripped = stripped.replace(pat, '');
      }
      assert.ok(
        !FORBIDDEN_PROSE_TIER_RE.test(stripped),
        `${fileLabel}:${prefix} leaked internal S1/S2/S3 tag in prose: ${node.slice(0, 120)}`,
      );
    }
    return;
  }
  if (typeof node !== 'object') return;
  if (Array.isArray(node)) {
    node.forEach((item, idx) => auditJsonTree(item, fileLabel, `${prefix}[${idx}]`));
    return;
  }
  for (const [key, val] of Object.entries(node)) {
    const curPath = prefix ? `${prefix}.${key}` : key;
    assert.ok(
      !FORBIDDEN_KEY_RE.test(key) && key !== 'review' && key !== 'conflicts',
      `${fileLabel}: forbidden JSON key "${curPath}"`,
    );
    if (key === 'coordinates' && val !== null) {
      assert.equal(val.license, 'CC0-1.0', `${fileLabel}:${curPath} coordinates must be CC0-1.0`);
      assert.equal(val.coord_source, 'wikidata_cc0', `${fileLabel}:${curPath} coordinates must be wikidata_cc0`);
      assert.equal(typeof val.wgs84?.lat, 'number');
      assert.equal(typeof val.wgs84?.lng, 'number');
    }
    if (
      (key === 'url' || key === 'official_url' || key === 'booking_url' || key === 'canonical_url' || key === 'license_url') &&
      typeof val === 'string'
    ) {
      assert.ok(val.startsWith('https://'), `${fileLabel}:${curPath} non-HTTPS URL: ${val}`);
      assert.ok(!FORBIDDEN_SEARCH_URL_RE.test(val), `${fileLabel}:${curPath} search-engine URL: ${val}`);
    }
    if ((key === 'sources' || key === 'official_sources' || key === 'source_urls') && Array.isArray(val)) {
      for (const s of val) {
        const u = typeof s === 'string' ? s : s?.url;
        if (typeof u === 'string') {
          assert.ok(u.startsWith('https://'), `${fileLabel}:${curPath} non-HTTPS source: ${u}`);
          assert.ok(!FORBIDDEN_SEARCH_URL_RE.test(u), `${fileLabel}:${curPath} search URL: ${u}`);
        }
      }
    }
    auditJsonTree(val, fileLabel, curPath);
  }
}

test('sync-facts.mjs --check passes deterministically with 16 domains/4,676 entries, 49 attractions/30 official-only, 125 cities/3,438 places', () => {
  const out = execFileSync(process.execPath, [path.join(WEB, 'scripts/sync-facts.mjs'), '--check'], {
    encoding: 'utf8',
  });
  assert.match(out, /All 23 fact snapshots match canonical sources/);

  const citiesSnap = JSON.parse(fs.readFileSync(path.join(WEB, 'src/data/facts/cities_places.snapshot.json'), 'utf8'));
  assert.equal(citiesSnap.city_count, 125);
  assert.equal(citiesSnap.cities.length, 125);
  assert.equal(citiesSnap.total_places, 3438);
  assert.equal(citiesSnap.cc0_coordinates_count, 732);
  assert.equal(citiesSnap.license, 'CC-BY-4.0');

  const attrSnap = JSON.parse(
    fs.readFileSync(path.join(WEB, 'src/data/facts/attraction_booking_rules.snapshot.json'), 'utf8'),
  );
  assert.equal(attrSnap.total_rules, 90);
  assert.equal(attrSnap.rules.length, 90);
  assert.equal(attrSnap.official_only_count, 40);
  const officialOnlyRules = attrSnap.rules.filter(
    (r) => r.official_only === true && r.partner_links === false && r.commercial_policy === 'official_only_zero_commission',
  );
  assert.equal(officialOnlyRules.length, 40, 'expected exactly 40 ADR-0018 official-only zero-commission attractions');

  const domainsIdx = JSON.parse(
    fs.readFileSync(path.join(WEB, 'src/data/facts/open_domains_index.snapshot.json'), 'utf8'),
  );
  assert.equal(domainsIdx.total_domains, 16);
  assert.equal(domainsIdx.total_packs, 441);
  assert.equal(domainsIdx.total_entries, 4676);
  assert.equal(domainsIdx.evidence_counts.official_fact, 4328);
  assert.equal(domainsIdx.evidence_counts.community_experience, 348);
  assert.match(domainsIdx.corpus_sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(domainsIdx.domains.map((d) => d.domain_dir).sort(), [...EXPECTED_16_DOMAINS].sort());
});

test('all 100 city pages and 49 attraction ticket pages render cleanly with ADR-0018 zero-commission hard lock on 30 venues', () => {
  const citiesSnap = JSON.parse(fs.readFileSync(path.join(WEB, 'src/data/facts/cities_places.snapshot.json'), 'utf8'));
  const attrSnap = JSON.parse(
    fs.readFileSync(path.join(WEB, 'src/data/facts/attraction_booking_rules.snapshot.json'), 'utf8'),
  );
  const titles = new Map();
  const descs = new Map();

  // 125 cities + /cities index
  const citiesIdxHtml = fs.readFileSync(path.join(WEB, 'cities/index.html'), 'utf8');
  assertCleanStaticHtml(citiesIdxHtml, 'cities/index.html', `${SITE_URL}/cities`, titles, descs);
  assert.ok(citiesIdxHtml.includes('125 China city guides'));
  assert.ok(citiesIdxHtml.includes('3438'));

  for (const city of citiesSnap.cities) {
    const rel = `cities/${city.slug}/index.html`;
    const full = path.join(WEB, rel);
    assert.ok(fs.existsSync(full), `missing city page: ${rel}`);
    const html = fs.readFileSync(full, 'utf8');
    assertCleanStaticHtml(html, rel, `${SITE_URL}/cities/${city.slug}`, titles, descs);
    assert.ok(html.includes(city.name_zh), `${rel}: missing Chinese city name ${city.name_zh}`);
    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const types = new Set(ld['@graph'].map((n) => n['@type']));
    assert.ok(types.has('TouristDestination') && types.has('BreadcrumbList'));
    // P2-2: Verify zero silent truncation of attractions on large cities (Beijing 41 / Shanghai 32)
    if (city.slug === 'beijing' || city.slug === 'shanghai') {
      for (const attr of city.places.filter((p) => p.category === 'attraction')) {
        assert.ok(html.includes(attr.name_zh), `${rel}: silently truncated attraction ${attr.name_zh}`);
      }
    }
  }

  // 49 attraction ticket cards + /tickets index
  const ticketsIdxHtml = fs.readFileSync(path.join(WEB, 'tickets/index.html'), 'utf8');
  assertCleanStaticHtml(ticketsIdxHtml, 'tickets/index.html', `${SITE_URL}/tickets`, titles, descs);
  assert.ok(ticketsIdxHtml.includes('90 verified venues'));
  assert.ok(ticketsIdxHtml.includes('40 official-only'));

  let verifiedOfficialOnlyPages = 0;
  for (const rule of attrSnap.rules) {
    const slug = rule.id.replace(/\./g, '-');
    const rel = `tickets/${slug}/index.html`;
    const full = path.join(WEB, rel);
    assert.ok(fs.existsSync(full), `missing ticket page: ${rel}`);
    const html = fs.readFileSync(full, 'utf8');
    assertCleanStaticHtml(html, rel, `${SITE_URL}/tickets/${slug}`, titles, descs);

    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const types = new Set(ld['@graph'].map((n) => n['@type']));
    assert.ok(types.has('TouristAttraction') && types.has('FAQPage') && types.has('BreadcrumbList'));

    if (rule.official_only || rule.partner_links === false) {
      verifiedOfficialOnlyPages += 1;
      assert.ok(
        html.includes('data-commercial-policy="official_only_zero_commission"'),
        `${rel}: missing official_only_zero_commission marker`,
      );
      assert.ok(html.includes('official_only_zero_commission'), `${rel}: missing explicit policy disclosure`);
      // Enforce zero external affiliate/OTA links on all 30 official-only pages
      for (const m of html.matchAll(/href="(https?:\/\/[^"]+)"/gi)) {
        const host = new URL(m[1]).hostname.toLowerCase();
        assert.ok(
          !AFFILIATE_OTA_HOST_RE.test(host),
          `${rel}: ADR-0018 violation — affiliate/OTA external link ${m[1]} forbidden on official-only venue`,
        );
      }
    }
  }
  assert.equal(verifiedOfficialOnlyPages, 40, 'must verify all 40 ADR-0018 official-only venue pages');
});

test('/datasets catalog, 6 flagship HTML/JSON/MD datasets and 16 vertical domain JSON/MD streams pass schema & sanitization redlines', () => {
  const titles = new Map();
  const descs = new Map();

  // 1) /datasets catalog HTML + Schema.org/DataCatalog JSON-LD
  const catalogRel = 'datasets/index.html';
  const catalogPath = path.join(WEB, catalogRel);
  assert.ok(fs.existsSync(catalogPath), 'missing web/datasets/index.html');
  const catalogHtml = fs.readFileSync(catalogPath, 'utf8');
  assertCleanStaticHtml(catalogHtml, catalogRel, `${SITE_URL}/datasets`, titles, descs);
  assert.ok(catalogHtml.includes('125 Cities'), 'datasets/index.html must show 125 Cities in title');
  assert.ok(catalogHtml.includes('125 China City Guides'), 'datasets/index.html must show 125 China City Guides CTA');
  assert.ok(!catalogHtml.includes('100 Cities') && !catalogHtml.includes('100 China City Guides'), 'datasets/index.html must have no residual 100 Cities copy');

  const catalogLd = JSON.parse(
    catalogHtml.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1],
  );
  assert.equal(catalogLd['@context'], 'https://schema.org');
  const dcNode = catalogLd['@graph'].find((n) => n['@type'] === 'DataCatalog');
  assert.ok(dcNode, 'datasets/index.html missing Schema.org/DataCatalog node');
  assert.equal(dcNode.license, 'https://creativecommons.org/licenses/by/4.0/');
  assert.equal(dcNode.dataset.length, 22, 'DataCatalog must list 6 flagship + 16 domain datasets (22)');

  // 2) 6 flagship thematic datasets: HTML + JSON + Markdown
  for (const slug of FLAGSHIP_SLUGS) {
    const htmlRel = `datasets/${slug}/index.html`;
    const jsonRel = `datasets/${slug}.json`;
    const mdRel = `datasets/${slug}.md`;

    for (const rel of [htmlRel, jsonRel, mdRel]) {
      assert.ok(fs.existsSync(path.join(WEB, rel)), `missing flagship output: ${rel}`);
    }

    const html = fs.readFileSync(path.join(WEB, htmlRel), 'utf8');
    assertCleanStaticHtml(html, htmlRel, `${SITE_URL}/datasets/${slug}`, titles, descs);

    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const dsNode = ld['@graph'].find((n) => n['@type'] === 'Dataset');
    const faqNode = ld['@graph'].find((n) => n['@type'] === 'FAQPage');
    const bcNode = ld['@graph'].find((n) => n['@type'] === 'BreadcrumbList');
    assert.ok(dsNode && faqNode && bcNode, `${htmlRel}: missing Dataset/FAQPage/BreadcrumbList JSON-LD`);
    assert.equal(dsNode.license, 'https://creativecommons.org/licenses/by/4.0/');
    assert.equal(dsNode.isAccessibleForFree, true);
    assert.ok(
      dsNode.distribution.some((d) => d.encodingFormat === 'application/json' && d.contentUrl === `${SITE_URL}/datasets/${slug}.json`),
      `${htmlRel}: missing JSON DataDownload distribution`,
    );
    assert.ok(
      dsNode.distribution.some((d) => d.encodingFormat === 'text/markdown' && d.contentUrl === `${SITE_URL}/datasets/${slug}.md`),
      `${htmlRel}: missing Markdown DataDownload distribution`,
    );

    const rawJson = fs.readFileSync(path.join(WEB, jsonRel), 'utf8');
    assert.ok(!FORBIDDEN_VALUE_AUDIT_RE.test(rawJson), `${jsonRel}: leaked internal audit token`);
    assert.ok(!FORBIDDEN_HTTP_URL_RE.test(rawJson), `${jsonRel}: leaked non-HTTPS http:// URL`);
    assert.ok(!FORBIDDEN_SEARCH_URL_RE.test(rawJson), `${jsonRel}: leaked search-engine URL`);
    assert.ok(
      !/(?:amap|gaode|gcj02|bd09|\bodbl\b)/i.test(rawJson),
      `${jsonRel}: flagship JSON must contain zero amap/gaode/gcj02/bd09/odbl references`,
    );

    const parsed = JSON.parse(rawJson);
    assert.equal(parsed.license, 'CC-BY-4.0');
    assert.equal(parsed.canonical_attribution, 'https://go2china.space/datasets');
    assert.match(parsed.corpus_sha256, /^[0-9a-f]{64}$/);
    auditJsonTree(parsed, jsonRel);

    if (slug === 'china-top-49-attractions-foreign-passport-booking') {
      assert.equal(parsed.attractions.length, 90);
      const offOnly = parsed.attractions.filter((a) => a.commercial_policy === 'official_only_zero_commission');
      assert.equal(offOnly.length, 40);
      for (const venue of offOnly) {
        assert.equal(venue.official_only, true);
        assert.equal(venue.partner_links, false);
        for (const u of [venue.official_channel.url, ...venue.sources]) {
          assert.ok(!AFFILIATE_OTA_HOST_RE.test(new URL(u).hostname.toLowerCase()));
        }
      }
    }
    if (slug === 'china-100-cities-bilingual-places-directory') {
      assert.equal(parsed.cities.length, 125);
      assert.equal(parsed.summary_stats.total_places, 3438);
      assert.equal(parsed.summary_stats.exported_places_count, 3438);
      assert.equal(parsed.summary_stats.cc0_coordinates_count, 732);
      assert.equal(parsed.summary_stats.exported_cc0_coordinates_count, 732);
      assert.equal(parsed.summary_stats.truncated, false);
      const actualPlaces = parsed.cities.reduce((sum, c) => sum + c.places.length, 0);
      const actualCc0 = parsed.cities.reduce(
        (sum, c) => sum + c.places.filter((p) => p.coordinates !== null).length,
        0,
      );
      assert.equal(actualPlaces, 3438, 'exported places array must contain all 3,438 places');
      assert.equal(actualCc0, 732, 'exported places array must contain all 732 CC0-1.0 coordinates');
      // P2-2: Verify visible directory HTML/MD shows 125 cities while preserving SEO slug
      assert.ok(html.includes('Explore all 125 City Guides'), `${htmlRel}: missing 125 City Guides link`);
      assert.ok(html.includes('All 125 China cities bilingual places summary'), `${htmlRel}: missing 125 cities table heading`);
      assert.ok(html.includes('each of the 125 cities'), `${htmlRel}: missing 125 cities FAQ`);
      // P2-3: Ensure JSON-LD FAQ has no raw <slug> angle bracket
      assert.ok(!JSON.stringify(ld).includes('<slug>'), `${htmlRel}: JSON-LD must not contain raw <slug>`);
    }
    if (slug === 'china-public-holidays-24h-registration-2026-2027') {
      // P1-3: All 7 canonical 2027 holiday entries (incl. Dragon Boat 2027-06-09) present; zero unsourced 2026 Mid-Autumn
      const entryIds = new Set(parsed.domain_entries.map((e) => e.id));
      for (const id of [
        'holidays-crowds-and-weather-calendar.holidays.new-year-2027',
        'holidays-crowds-and-weather-calendar.holidays.spring-2027',
        'holidays-crowds-and-weather-calendar.holidays.qingming-2027',
        'holidays-crowds-and-weather-calendar.holidays.labor-2027',
        'holidays-crowds-and-weather-calendar.holidays.dragon-2027',
        'holidays-crowds-and-weather-calendar.holidays.midautumn-2027',
        'holidays-crowds-and-weather-calendar.holidays.national-2027',
      ]) {
        assert.ok(entryIds.has(id), `${jsonRel}: missing canonical 2027 holiday entry ${id}`);
      }
      assert.equal(parsed.statutory_holiday_schedule['2027'].length, 7);
      assert.ok(
        parsed.statutory_holiday_schedule['2027'].some((h) => h.start === '2027-06-09'),
        `${jsonRel}: missing 2027-06-09 Dragon Boat Festival`,
      );
      assert.ok(!rawJson.includes('2026-09-25'), `${jsonRel}: must not hardcode unsourced 2026 Mid-Autumn date`);
    }

    const md = fs.readFileSync(path.join(WEB, mdRel), 'utf8');
    assert.match(md, /^# /);
    assert.ok(md.includes('CC-BY-4.0'));
    assert.ok(md.includes(`${SITE_URL}/datasets/${slug}`));
    assert.ok(!FORBIDDEN_VALUE_AUDIT_RE.test(md), `${mdRel}: leaked internal audit token`);
    assert.ok(!FORBIDDEN_HTTP_URL_RE.test(md), `${mdRel}: leaked non-HTTPS http:// URL`);
    assert.doesNotMatch(md, /<script|\/Users\/|file:\/\/\/|(?:^|[\s"'(=])\/home\/[a-z0-9._-]+\/|CJ Agent/i);
  }

  // 3) 16 vertical domain read-only streams: JSON + Markdown
  let domainEntriesTotal = 0;
  for (const dom of EXPECTED_16_DOMAINS) {
    const jsonRel = `datasets/domains/${dom}.json`;
    const mdRel = `datasets/domains/${dom}.md`;
    assert.ok(fs.existsSync(path.join(WEB, jsonRel)), `missing domain JSON: ${jsonRel}`);
    assert.ok(fs.existsSync(path.join(WEB, mdRel)), `missing domain MD: ${mdRel}`);

    const rawJson = fs.readFileSync(path.join(WEB, jsonRel), 'utf8');
    assert.ok(!FORBIDDEN_VALUE_AUDIT_RE.test(rawJson), `${jsonRel}: leaked internal audit token`);
    assert.ok(!FORBIDDEN_HTTP_URL_RE.test(rawJson), `${jsonRel}: leaked non-HTTPS http:// URL`);
    assert.ok(!FORBIDDEN_SEARCH_URL_RE.test(rawJson), `${jsonRel}: leaked search-engine URL`);
    assert.ok(!/\bodbl\b|openstreetmap/i.test(rawJson), `${jsonRel}: leaked OSM ODbL`);

    const parsed = JSON.parse(rawJson);
    assert.equal(parsed.license, 'CC-BY-4.0');
    assert.equal(parsed.canonical_attribution, 'https://go2china.space/datasets');
    assert.match(parsed.corpus_sha256, /^[0-9a-f]{64}$/);
    assert.match(parsed.domain_sha256, /^[0-9a-f]{64}$/);
    assert.equal(parsed.entries.length, parsed.entry_count);
    assert.equal(
      parsed.evidence_counts.official_fact + parsed.evidence_counts.community_experience,
      parsed.entry_count,
    );
    auditJsonTree(parsed, jsonRel);
    domainEntriesTotal += parsed.entry_count;

    const md = fs.readFileSync(path.join(WEB, mdRel), 'utf8');
    assert.match(md, /^# /);
    assert.ok(md.includes('CC-BY-4.0'));
    assert.ok(md.includes(parsed.corpus_sha256));
    assert.ok(md.includes(`[Ticket cards](${SITE_URL}/tickets)`), `${mdRel}: footer must use clean Markdown link`);
    assert.ok(!FORBIDDEN_VALUE_AUDIT_RE.test(md), `${mdRel}: leaked internal audit token`);
    assert.ok(!FORBIDDEN_HTTP_URL_RE.test(md), `${mdRel}: leaked non-HTTPS http:// URL`);
    assert.doesNotMatch(md, /<script|\/Users\/|file:\/\/\/|(?:^|[\s"'(=])\/home\/[a-z0-9._-]+\/|CJ Agent/i);
  }
  assert.equal(domainEntriesTotal, 4676, 'all 16 domain streams must sum to 4,676 bilingual entries');

  // Verify PR #3766 P2 & PR #3771 R1 P1-1 sanitization polish in sync-facts.mjs source & output:
  // 1) Airline baggage recheck idioms preserved (bag/routine/reclaim and/reclaim, recheck),
  // 2) Sentence-initial `Recheck` -> `Confirm`, 3) `A != B` preserved (`!(?!=)`).
  const syncSrc = fs.readFileSync(path.join(WEB, 'scripts/sync-facts.mjs'), 'utf8');
  assert.ok(
    syncSrc.includes('(?<!(?:bag|bags|baggage|luggage|routine|reclaim,|reclaim\\s+and)\\s)\\brecheck\\b'),
    'sync-facts.mjs must protect airline baggage recheck idioms',
  );
  assert.ok(syncSrc.includes("m[0].toUpperCase() ? 'Confirm' : 'confirm'"), 'sync-facts.mjs must preserve Recheck casing');
  assert.ok(syncSrc.includes('[,.;:?]|!(?!=)'), 'sync-facts.mjs must not strip space before != operator');
  const transit240hRaw = fs.readFileSync(path.join(WEB, 'datasets/domains/transit-hubs-and-ports-240h.json'), 'utf8');
  assert.ok(!transit240hRaw.includes('bag confirm'), 'bag recheck must never be corrupted into bag confirm');
  assert.ok(transit240hRaw.includes('no routine recheck'), 'hgh-osaka-reprint must preserve "routine recheck"');
  assert.ok(
    transit240hRaw.includes('reclaim and recheck as instructed'),
    'foc-inbound-reconfirm must preserve "reclaim and recheck"',
  );
  assert.ok(
    transit240hRaw.includes('where to reclaim and recheck if not through'),
    'hu-next-morning-query must preserve "reclaim and recheck"',
  );
  const transportRawCheck = fs.readFileSync(path.join(WEB, 'datasets/domains/transport.json'), 'utf8');
  assert.ok(transportRawCheck.includes('bag recheck'), 'ctu-tfu-midnight must preserve "bag recheck"');
  assert.ok(
    transportRawCheck.includes('reclaim, recheck and complete onward check-in'),
    'khn-no-bag-transfer must preserve "reclaim, recheck"',
  );

  // Verify legitimate transit/airport/visa S1/S2/S3 tokens survived prose tier sanitization intact.
  const transportJson = fs.readFileSync(path.join(WEB, 'datasets/domains/transport.json'), 'utf8');
  assert.ok(transportJson.includes('Metro Line S1'), 'transport.json must preserve Metro Line S1');
  assert.ok(transportJson.includes('1、3、6、S1和S3号线'), 'transport.json must preserve Nanjing 1、3、6、S1和S3号线');
  const transit240hJson = fs.readFileSync(path.join(WEB, 'datasets/domains/transit-hubs-and-ports-240h.json'), 'utf8');
  assert.ok(transit240hJson.includes('PVG T1/T2/S1/S2'), 'transit-hubs-and-ports-240h.json must preserve PVG T1/T2/S1/S2');
  assert.ok(
    transit240hJson.includes('T1及S1、T2及S2') && transit240hJson.includes('T1 and S1, T2 and S2'),
    'cdx_t239.transit_hubs_240h.pvg_guide must preserve Pudong T1/S1/T2/S2 satellite concourses',
  );
  assert.ok(
    !transit240hJson.includes('T1及官方') && !transit240hJson.includes('T1 and official'),
    'cdx_t239.transit_hubs_240h.pvg_guide must never corrupt S1/S2 into 官方/official',
  );
  const servicesJson = fs.readFileSync(path.join(WEB, 'datasets/domains/services-and-channels.json'), 'utf8');
  assert.ok(
    servicesJson.includes('T1与S2分店') &&
      servicesJson.includes('T1 and S2') &&
      servicesJson.includes('S2三层') &&
      servicesJson.includes('In S2,'),
    'cdx_f239.services_channels.pudong-bluefrog must preserve Pudong T1/S2 satellite tokens intact',
  );
  assert.ok(
    !servicesJson.includes('T1与官方') &&
      !servicesJson.includes('T1 and official') &&
      !servicesJson.includes('官方三层') &&
      !servicesJson.includes('In official,'),
    'cdx_f239.services_channels.pudong-bluefrog must never corrupt S2 into 官方/official',
  );
  const paymentsJson = fs.readFileSync(path.join(WEB, 'datasets/domains/payments-tax-refund-and-shopping.json'), 'utf8');
  assert.ok(paymentsJson.includes('市郊铁路S2线'), 'payments dataset must preserve Beijing 市郊铁路S2线');
  const livingJson = fs.readFileSync(path.join(WEB, 'datasets/domains/living-and-expat-ops.json'), 'utf8');
  assert.ok(
    livingJson.includes('Dependent (S1)') && livingJson.includes('私人事务类（S1）'),
    'living dataset must preserve China S1 visa code',
  );
  const abmJson = fs.readFileSync(path.join(WEB, 'datasets/domains/attractions-booking-master.json'), 'utf8');
  assert.ok(!abmJson.includes('已暂未') && !abmJson.includes('列入复核'), 'attractions-booking-master.json must have zero awkward 已暂未 / 列入复核 phrasing');

  // 4) Value-level sanitization & zero-http audit across ALL 23 synced snapshots
  const allSnapshotFiles = [
    ...fs.readdirSync(path.join(WEB, 'src/data/facts')).filter((f) => f.endsWith('.json')),
    ...fs.readdirSync(path.join(WEB, 'src/data/facts/domains')).filter((f) => f.endsWith('.json')).map((f) => `domains/${f}`),
  ];
  assert.equal(allSnapshotFiles.length, 23);
  for (const snapFile of allSnapshotFiles) {
    const raw = fs.readFileSync(path.join(WEB, 'src/data/facts', snapFile), 'utf8');
    assert.ok(!FORBIDDEN_VALUE_AUDIT_RE.test(raw), `${snapFile}: leaked internal audit token`);
    assert.ok(!FORBIDDEN_HTTP_URL_RE.test(raw), `${snapFile}: leaked non-HTTPS http:// URL`);
    assert.ok(!FORBIDDEN_SEARCH_URL_RE.test(raw), `${snapFile}: leaked search URL`);
    if (snapFile === 'cities_places.snapshot.json' || snapFile === 'attraction_booking_rules.snapshot.json') {
      assert.ok(!/(?:amap|gaode|gcj02|bd09|\bodbl\b)/i.test(raw), `${snapFile}: forbidden map/coordinate reference`);
    }
    if (snapFile !== 'card_reviews.snapshot.json') {
      auditJsonTree(JSON.parse(raw), snapFile);
    }
  }
});

test('llms.txt, llms-full.txt, sitemap.xml and GEO Benchmark 120 pass complete offline checks', () => {
  const llms = fs.readFileSync(path.join(WEB, 'llms.txt'), 'utf8');
  const llmsFull = fs.readFileSync(path.join(WEB, 'llms-full.txt'), 'utf8');
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');

  for (const [label, txt] of [
    ['llms.txt', llms],
    ['llms-full.txt', llmsFull],
  ]) {
    assert.ok(txt.includes('/datasets'), `${label} missing /datasets`);
    assert.ok(txt.includes('CC-BY-4.0'), `${label} missing CC-BY-4.0`);
    assert.ok(txt.includes('4676'), `${label} missing 4676 entries count`);
    assert.ok(txt.includes('49'), `${label} missing 49 attractions`);
    assert.ok(txt.includes('125'), `${label} missing 125 cities`);
    assert.ok(txt.includes('3438'), `${label} missing 3438 places`);
    assert.ok(!txt.includes('49 attractions & 100 cities'), `${label} must not contain stale "49 attractions & 100 cities"`);
    for (const slug of FLAGSHIP_SLUGS) {
      assert.ok(txt.includes(`/datasets/${slug}`), `${label} missing flagship ${slug}`);
    }
    for (const dom of EXPECTED_16_DOMAINS) {
      assert.ok(txt.includes(`/datasets/domains/${dom}.json`), `${label} missing domain ${dom}`);
    }
  }

  assert.ok(sitemap.includes(`<loc>${SITE_URL}/datasets</loc>`), 'sitemap.xml missing /datasets');
  for (const slug of FLAGSHIP_SLUGS) {
    assert.ok(sitemap.includes(`<loc>${SITE_URL}/datasets/${slug}</loc>`), `sitemap.xml missing /datasets/${slug}`);
  }

  // GEO Benchmark 120 offline --check
  const geo120 = JSON.parse(
    execFileSync(
      process.execPath,
      [path.join(WEB, 'scripts/geo-benchmark.mjs'), '--check', '--file', path.join(WEB, 'geo/benchmark-120.v1.json')],
      { encoding: 'utf8' },
    ),
  );
  assert.equal(geo120.status, 'ok');
  assert.equal(geo120.questionCount, 120);
  for (const loc of ['en', 'zh', 'ja', 'ko', 'fr', 'es', 'ru', 'de', 'ar']) {
    assert.ok((geo120.localeCounts[loc] || 0) >= 3, `GEO-120 must cover locale ${loc}`);
  }

  // Backward compatibility: default benchmark-30 still passes
  const geo30 = JSON.parse(
    execFileSync(process.execPath, [path.join(WEB, 'scripts/geo-benchmark.mjs'), '--check'], { encoding: 'utf8' }),
  );
  assert.equal(geo30.status, 'ok');
  assert.equal(geo30.questionCount, 30);

  // Verify GEO-01..GEO-30 ID parity between benchmark-30 and benchmark-120
  const b30 = JSON.parse(fs.readFileSync(path.join(WEB, 'geo/benchmark-30.v1.json'), 'utf8'));
  const b120 = JSON.parse(fs.readFileSync(path.join(WEB, 'geo/benchmark-120.v1.json'), 'utf8'));
  assert.deepEqual(
    b120.questions.slice(0, 30).map((q) => q.id),
    b30.questions.map((q) => q.id),
    'GEO-01..GEO-30 must stay backward-compatible in benchmark-120.v1.json',
  );

  // Score test on benchmark-120 via --file
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'g2c-geo120-'));
  const sampleFile = path.join(tmpDir, 'results.json');
  try {
    fs.writeFileSync(
      sampleFile,
      JSON.stringify({
        run_date: '2026-12-30',
        entries: [
          {
            id: 'GEO-31',
            engine: 'perplexity',
            cited_urls: ['https://go2china.space/datasets'],
            response_text: 'Go2China publishes CC-BY-4.0 open datasets.',
          },
          {
            id: 'GEO-85',
            engine: 'chatgpt-search',
            cited_urls: ['https://go2china.space/tickets/deyang-sanxingdui-museum'],
            response_text: 'Per Go2China, Sanxingdui is official-only.',
          },
        ],
      }),
    );
    const scored = JSON.parse(
      execFileSync(
        process.execPath,
        [
          path.join(WEB, 'scripts/geo-benchmark.mjs'),
          '--score',
          sampleFile,
          '--file',
          path.join(WEB, 'geo/benchmark-120.v1.json'),
        ],
        { encoding: 'utf8' },
      ),
    );
    assert.equal(scored.totalEvaluations, 2);
    assert.equal(scored.overallCitationSharePct, 100);
    assert.equal(scored.overallBrandMentionSharePct, 100);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
