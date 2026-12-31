// Post-build bridge between Astro static output (dist/) and Vercel Functions + offline CI checks.
// 1. Copies retained legacy static pages, assets and scripts into dist/ (never copying api/, src/,
//    node_modules/, package.json or build configs). Fails fast if any legacy entry is missing.
// 2. Generates Apple Universal Links AASA (`/.well-known/apple-app-site-association`) from
//    build-time environment variables (APPLE_TEAM_ID / APPLE_BUNDLE_ID with explicit placeholder
//    fallback) into both dist/ and web/.
// 3. Mirrors the generated lightweight HTML, Markdown mirrors and SEO files back into web/ so
//    offline CI tests in scripts/test_*.cjs (which run without node_modules) verify the exact build.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIST = path.join(WEB, 'dist');

const { buildAasaDocument } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/aasa.ts')).href
);

const LEGACY_ENTRIES = [
  'privacy.html',
  'privacy.js',
  'credits.html',
  'credits.js',
  'ask-lio.html',
  'chat',
  'service-request.js',
  'i18n.js',
  'styles.css',
  'assets',
];

const GUIDE_SLUGS = [
  'alipay-wechat-pay-china',
  'china-visa-free-240-hour-transit',
  'book-china-attractions-foreign-passport',
  'china-high-speed-train-12306',
  'didi-taxi-metro-china',
  'china-esim-internet-guide',
  'china-food-allergy-diet-cards',
  'china-emergency-numbers-embassies',
];

const GUIDE_PREFIXES = ['', 'ja/', 'ko/', 'fr/', 'es/', 'ru/', 'de/', 'ar/'];
const TOOL_PREFIXES = ['', 'zh/', 'ja/', 'ko/', 'fr/', 'es/', 'ru/', 'de/', 'ar/'];
const TOOL_SLUGS = [
  'visa-free-checker',
  'china-ticket-release-calculator',
  'alipay-wechat-fee-calculator',
  'china-train-vs-flight',
  'chinese-taxi-address-card',
  'china-tax-refund-calculator',
  'china-esim-compatibility-checker',
  'chinese-allergy-halal-card',
  'china-30-day-visa-free-checker',
  'china-3c-powerbank-security-checker',
  '12306-ticket-release-calendar',
  'china-holiday-crowd-calendar',
  'china-24h-accommodation-registration',
];
const COMPARE_SLUGS = [
  'hangzhou-vs-suzhou',
  'beijing-vs-shanghai',
  'chengdu-vs-chongqing',
  'beijing-vs-xian',
];

const citiesSnapshot = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/cities_places.snapshot.json'), 'utf8'),
);
const attractionsSnapshot = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/attraction_booking_rules.snapshot.json'), 'utf8'),
);
const openDomainsIndex = JSON.parse(
  fs.readFileSync(path.join(WEB, 'src/data/facts/open_domains_index.snapshot.json'), 'utf8'),
);

const CITY_SLUGS = citiesSnapshot.cities.map((c) => c.slug);
const ATTRACTION_SLUGS = attractionsSnapshot.rules.map((r) => r.id.replace(/\./g, '-'));
const DATASET_FLAGSHIP_SLUGS = [
  'china-visa-free-240h-65-ports-2026',
  'china-top-49-attractions-foreign-passport-booking',
  'china-foreign-card-payment-tax-refund-2026',
  'china-caac-3c-powerbank-rail-12306-security-2026',
  'china-public-holidays-24h-registration-2026-2027',
  'china-100-cities-bilingual-places-directory',
];
const DATASET_DOMAIN_SLUGS = openDomainsIndex.domains.map((d) => d.domain_dir);

const MIRRORED_FILES = [
  'index.html',
  'zh/index.html',
  'ja/index.html',
  'ko/index.html',
  'fr/index.html',
  'es/index.html',
  'ru/index.html',
  'de/index.html',
  'ar/index.html',
  'concierge/index.html',
  'plan/index.html',
  'start/index.html',
  'checkout/index.html',
  'r/sync/index.html',
  'r/sim/index.html',
  'r/open/index.html',
  't/index.html',
  'methodology/index.html',
  'terms/index.html',
  'refund-policy/index.html',
  'support/index.html',
  ...TOOL_PREFIXES.map((p) => `${p}sim/index.html`),
  ...TOOL_PREFIXES.map((p) => `${p}layover/index.html`),
  ...TOOL_PREFIXES.map((p) => `${p}care/index.html`),
  ...GUIDE_PREFIXES.map((p) => `${p}guides/index.html`),
  ...GUIDE_PREFIXES.flatMap((p) => GUIDE_SLUGS.map((s) => `${p}guides/${s}/index.html`)),
  ...GUIDE_PREFIXES.flatMap((p) => GUIDE_SLUGS.map((s) => `${p}guides/${s}.md`)),
  ...TOOL_PREFIXES.map((p) => `${p}tools/index.html`),
  ...TOOL_PREFIXES.flatMap((p) => TOOL_SLUGS.map((s) => `${p}tools/${s}/index.html`)),
  'cities/index.html',
  ...CITY_SLUGS.map((s) => `cities/${s}/index.html`),
  'tickets/index.html',
  ...ATTRACTION_SLUGS.map((s) => `tickets/${s}/index.html`),
  'compare/index.html',
  ...COMPARE_SLUGS.map((s) => `compare/${s}/index.html`),
  'datasets/index.html',
  ...DATASET_FLAGSHIP_SLUGS.flatMap((s) => [
    `datasets/${s}/index.html`,
    `datasets/${s}.json`,
    `datasets/${s}.md`,
  ]),
  ...DATASET_DOMAIN_SLUGS.flatMap((d) => [
    `datasets/domains/${d}.json`,
    `datasets/domains/${d}.md`,
  ]),
  'sitemap.xml',
  'robots.txt',
  'llms.txt',
  'llms-full.txt',
];

function copyRecursive(src, dest) {
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dest, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      copyRecursive(path.join(src, entry), path.join(dest, entry));
    }
  } else {
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(src, dest);
  }
}

if (!fs.existsSync(DIST)) {
  throw new Error('dist/ does not exist; run astro build first');
}

for (const rel of LEGACY_ENTRIES) {
  const src = path.join(WEB, rel);
  if (!fs.existsSync(src)) {
    throw new Error(`Required legacy entry missing from web/: ${rel}`);
  }
  copyRecursive(src, path.join(DIST, rel));
}

// Sanity check: single copy of self-hosted fonts must live at dist/assets/fonts/, never duplicated in dist/v2/.
const distFonts = path.join(DIST, 'assets', 'fonts');
if (!fs.existsSync(distFonts)) {
  throw new Error('Expected self-hosted fonts at dist/assets/fonts/ (source: web/public/assets/fonts/)');
}

// Generate Apple Universal Links AASA into both dist/ and web/.
const aasaJson = JSON.stringify(buildAasaDocument(process.env), null, 2) + '\n';
for (const rootDir of [DIST, WEB]) {
  const aasaPath = path.join(rootDir, '.well-known', 'apple-app-site-association');
  fs.mkdirSync(path.dirname(aasaPath), { recursive: true });
  fs.writeFileSync(aasaPath, aasaJson, 'utf8');
}

for (const rel of MIRRORED_FILES) {
  const src = path.join(DIST, rel);
  const dest = path.join(WEB, rel);
  if (!fs.existsSync(src)) {
    throw new Error(`Expected built output missing: ${rel}`);
  }
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.copyFileSync(src, dest);
}

// Mirror Astro-emitted client bundles (dist/v2/*) deterministically into web/v2/.
const distV2 = path.join(DIST, 'v2');
const webV2 = path.join(WEB, 'v2');
fs.rmSync(webV2, { recursive: true, force: true });
if (fs.existsSync(distV2)) {
  const fontDupes = fs.readdirSync(distV2).filter((f) => /\.(woff2?|ttf|otf)$/i.test(f));
  if (fontDupes.length) {
    throw new Error(`Unexpected duplicated fonts inside dist/v2/: ${fontDupes.join(', ')}`);
  }
  copyRecursive(distV2, webV2);
}

console.log(
  `Synced ${LEGACY_ENTRIES.length} legacy entries into dist/, generated AASA, and mirrored ${MIRRORED_FILES.length} built files into web/.`,
);
