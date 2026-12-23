// Offline-safe IndexNow submission script for manual or CI invocation.
// NEVER runs during `npm run build`. NEVER hardcodes any API key.
//
// Usage:
//   node scripts/submit-indexnow.mjs --dry-run
//   node scripts/submit-indexnow.mjs --dry-run --sitemap dist/sitemap.xml
//   INDEXNOW_KEY=your-hex-key node scripts/submit-indexnow.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const dryRun = args.includes('--dry-run');

function readArgValue(flag) {
  const idx = args.indexOf(flag);
  if (idx === -1) return null;
  return args[idx + 1] || null;
}

const customSitemap = readArgValue('--sitemap');
const defaultCandidates = [path.join(WEB, 'dist', 'sitemap.xml'), path.join(WEB, 'sitemap.xml')];
const sitemapPath = customSitemap
  ? path.resolve(process.cwd(), customSitemap)
  : defaultCandidates.find((p) => fs.existsSync(p));

if (!sitemapPath || !fs.existsSync(sitemapPath)) {
  console.error('IndexNow aborted: sitemap.xml not found. Run `npm run build` first or pass --sitemap <path>.');
  process.exit(1);
}

const xml = fs.readFileSync(sitemapPath, 'utf8');
const urls = [...new Set([...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].trim()))];

if (!urls.length) {
  console.error('IndexNow aborted: no <loc> URLs found in sitemap.');
  process.exit(1);
}

const firstUrl = new URL(urls[0]);
const host = firstUrl.host;

if (dryRun) {
  console.log(
    JSON.stringify(
      {
        mode: 'dry-run',
        host,
        sitemap: path.basename(sitemapPath),
        urlCount: urls.length,
        urls,
      },
      null,
      2,
    ),
  );
  process.exit(0);
}

const key = (process.env.INDEXNOW_KEY || '').trim();
if (!key) {
  console.log('IndexNow skipped: INDEXNOW_KEY environment variable is not set (zero network requests sent).');
  process.exit(0);
}

if (!/^[a-zA-Z0-9-]{8,128}$/.test(key)) {
  console.error('IndexNow aborted: INDEXNOW_KEY must be 8-128 alphanumeric or hyphen characters.');
  process.exit(1);
}

const keyLocation = `${firstUrl.origin}/${key}.txt`;
const payload = {
  host,
  key,
  keyLocation,
  urlList: urls,
};

const res = await fetch('https://api.indexnow.org/indexnow', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json; charset=utf-8' },
  body: JSON.stringify(payload),
  redirect: 'error',
});

if (!res.ok) {
  console.error(`IndexNow rejected with HTTP ${res.status}.`);
  process.exit(1);
}

console.log(`IndexNow submitted ${urls.length} URLs for ${host} (HTTP ${res.status}).`);
