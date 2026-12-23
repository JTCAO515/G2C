// Post-build bridge between Astro static output (dist/) and Vercel Functions + offline CI checks.
// 1. Copies retained legacy static pages, assets and scripts into dist/ (never copying api/, src/,
//    node_modules/, package.json or build configs).
// 2. Mirrors the generated lightweight HTML and SEO files back into web/ so offline CI tests in
//    scripts/test.py (which run without node_modules) verify the exact built output.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIST = path.join(WEB, 'dist');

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

const MIRRORED_FILES = [
  'index.html',
  'zh/index.html',
  'ja/index.html',
  'ko/index.html',
  'fr/index.html',
  'es/index.html',
  'ru/index.html',
  'ar/index.html',
  'methodology/index.html',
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
  if (fs.existsSync(src)) {
    copyRecursive(src, path.join(DIST, rel));
  }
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
  copyRecursive(distV2, webV2);
}

console.log(`Synced ${LEGACY_ENTRIES.length} legacy entries into dist/ and ${MIRRORED_FILES.length} built files into web/.`);
