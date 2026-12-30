// Offline GEO benchmark validator & Citation/Brand-Mention scorer.
// Supports both legacy benchmark-30.v1.json (default) and expanded benchmark-120.v1.json via --file.
// ZERO network requests are made in either mode.
//
// Usage:
//   node web/scripts/geo-benchmark.mjs --check
//   node web/scripts/geo-benchmark.mjs --check --file web/geo/benchmark-120.v1.json
//   node web/scripts/geo-benchmark.mjs --score <results.json> [--file <benchmark.json>]
//
// Expected <results.json> shape for --score:
//   {
//     "run_date": "2026-12-30",
//     "entries": [
//       { "id": "GEO-01", "engine": "perplexity", "cited_urls": ["https://go2china.space/"], "response_text": "..." }
//     ]
//   }
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DEFAULT_BENCHMARK_PATH = path.join(WEB, 'geo', 'benchmark-30.v1.json');
const SITE_URL = 'https://go2china.space';
const EXPECTED_ENGINES = ['chatgpt-search', 'perplexity', 'google-ai-overviews', 'claude'];
const LEGACY_30_CATEGORIES = ['app_tool', 'pain_point', 'city_compare_itinerary'];

function resolveBenchmarkPath(args) {
  const fileIdx = args.indexOf('--file');
  if (fileIdx === -1) return DEFAULT_BENCHMARK_PATH;
  const raw = args[fileIdx + 1];
  if (!raw || raw.startsWith('--')) {
    throw new Error('Missing benchmark path after --file');
  }
  const cwdCandidate = path.resolve(process.cwd(), raw);
  if (fs.existsSync(cwdCandidate)) return cwdCandidate;
  const webCandidate = path.resolve(WEB, raw);
  if (fs.existsSync(webCandidate)) return webCandidate;
  throw new Error(`Benchmark file not found: ${raw}`);
}

function loadBenchmark(benchPath) {
  return JSON.parse(fs.readFileSync(benchPath, 'utf8'));
}

function contentPathForTarget(targetUrl) {
  const distRoot = path.join(WEB, 'dist');
  const roots = fs.existsSync(distRoot) ? [distRoot, WEB] : [WEB];
  const clean = targetUrl === '/' ? '' : targetUrl.replace(/^\/+|\/+$/g, '');
  const isRawDoc = /\.(?:json|md|txt|xml)$/i.test(clean);

  for (const root of roots) {
    const candidate = isRawDoc ? path.join(root, clean) : path.join(root, clean, 'index.html');
    if (fs.existsSync(candidate)) return { filePath: candidate, isRawDoc };
  }
  const fallbackRoot = roots[0];
  return {
    filePath: isRawDoc ? path.join(fallbackRoot, clean) : path.join(fallbackRoot, clean, 'index.html'),
    isRawDoc,
  };
}

function stripNonVisibleHtml(html) {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&nbsp;/g, ' ')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/\s+/g, ' ');
}

function runCheck(benchPath) {
  const bench = loadBenchmark(benchPath);
  const questions = Array.isArray(bench.questions) ? bench.questions : [];
  const errors = [];

  if (questions.length === 0) {
    errors.push('Benchmark contains zero questions');
  }

  if (typeof bench.expected_question_count === 'number') {
    if (questions.length !== bench.expected_question_count) {
      errors.push(
        `Expected ${bench.expected_question_count} benchmark questions, found ${questions.length}`,
      );
    }
  } else if (bench.version === 'geo-benchmark-30.v1' && questions.length !== 30) {
    errors.push(`Expected 30 questions for geo-benchmark-30.v1, found ${questions.length}`);
  }

  const catCounts = {};
  const localeCounts = {};
  for (const q of questions) {
    if (!q.category || typeof q.category !== 'string') {
      errors.push(`${q.id || '(missing id)'}: missing category`);
    } else {
      catCounts[q.category] = (catCounts[q.category] || 0) + 1;
    }
    if (!q.locale || typeof q.locale !== 'string') {
      errors.push(`${q.id || '(missing id)'}: missing locale`);
    } else {
      localeCounts[q.locale] = (localeCounts[q.locale] || 0) + 1;
    }
    if (!q.query || typeof q.query !== 'string' || q.query.trim().length < 8) {
      errors.push(`${q.id || '(missing id)'}: missing/short query`);
    }
    if (!Array.isArray(q.expectedEntities) || q.expectedEntities.length === 0) {
      errors.push(`${q.id || '(missing id)'}: expectedEntities must be non-empty`);
    }
  }

  if (bench.version === 'geo-benchmark-30.v1') {
    for (const cat of LEGACY_30_CATEGORIES) {
      if (catCounts[cat] !== 10) {
        errors.push(`Expected 10 questions in category "${cat}", found ${catCounts[cat] || 0}`);
      }
    }
  }

  const sitemapPath = fs.existsSync(path.join(WEB, 'dist', 'sitemap.xml'))
    ? path.join(WEB, 'dist', 'sitemap.xml')
    : path.join(WEB, 'sitemap.xml');
  if (!fs.existsSync(sitemapPath)) {
    throw new Error('sitemap.xml not found. Run `npm --prefix web run build` first.');
  }
  const sitemapXml = fs.readFileSync(sitemapPath, 'utf8');
  const sitemapLocs = new Set([...sitemapXml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].trim()));

  const seenIds = new Set();
  for (const q of questions) {
    if (!q.id || typeof q.id !== 'string') {
      errors.push('Question missing string id');
      continue;
    }
    if (seenIds.has(q.id)) errors.push(`Duplicate question id: ${q.id}`);
    seenIds.add(q.id);

    const { filePath, isRawDoc } = contentPathForTarget(q.targetUrl);
    const canonical = q.targetUrl === '/' ? `${SITE_URL}/` : `${SITE_URL}${q.targetUrl}`;
    if (!isRawDoc && !sitemapLocs.has(canonical)) {
      errors.push(`${q.id}: target URL missing from sitemap.xml: ${canonical}`);
    }

    if (!fs.existsSync(filePath)) {
      errors.push(`${q.id}: built content missing for ${q.targetUrl}`);
      continue;
    }
    const rawContent = fs.readFileSync(filePath, 'utf8');
    const visibleText = (isRawDoc ? rawContent : stripNonVisibleHtml(rawContent)).toLowerCase();

    for (const entity of q.expectedEntities || []) {
      if (!visibleText.includes(String(entity).toLowerCase())) {
        errors.push(`${q.id} (${q.targetUrl}): missing expected entity "${entity}" in static SSR output`);
      }
    }
  }

  if (errors.length) {
    console.error(`GEO benchmark check FAILED (${errors.length} issue(s)):\n- ${errors.join('\n- ')}`);
    process.exit(1);
  }

  console.log(
    JSON.stringify(
      {
        mode: 'check',
        file: path.relative(path.resolve(WEB, '..'), benchPath),
        benchmark: bench.version,
        questionCount: questions.length,
        categoryCounts: catCounts,
        localeCounts,
        uniqueTargetUrls: new Set(questions.map((q) => q.targetUrl)).size,
        status: 'ok',
      },
      null,
      2,
    ),
  );
}

function runScore(benchPath, resultsPath) {
  const bench = loadBenchmark(benchPath);
  const qById = new Map(bench.questions.map((q) => [q.id, q]));
  const raw = JSON.parse(fs.readFileSync(path.resolve(process.cwd(), resultsPath), 'utf8'));
  const entries = Array.isArray(raw.entries) ? raw.entries : [];
  if (!entries.length) {
    throw new Error('Results file contains zero entries.');
  }

  const domain = String(bench.site_domain || 'go2china.space').toLowerCase();
  const brandRegex = /\bgo2china\b|\bgo2china\.space\b|\blio\b/i;

  const byEngine = {};
  const byCategory = {};
  const missed = [];

  let total = 0;
  let totalCited = 0;
  let totalMentioned = 0;

  for (const e of entries) {
    const q = qById.get(e.id);
    if (!q) throw new Error(`Unknown benchmark question id in results: ${e.id}`);
    const engine = String(e.engine || '').toLowerCase();
    if (!EXPECTED_ENGINES.includes(engine)) {
      throw new Error(`Unexpected engine "${engine}". Expected one of: ${EXPECTED_ENGINES.join(', ')}`);
    }

    const citedUrls = Array.isArray(e.cited_urls) ? e.cited_urls.map(String) : [];
    const text = String(e.response_text || '');
    const isCited = citedUrls.some((u) => {
      try {
        const parsed = new URL(u);
        return parsed.hostname.toLowerCase() === domain || parsed.hostname.toLowerCase().endsWith(`.${domain}`);
      } catch {
        return false;
      }
    });
    const isMentioned = brandRegex.test(text);

    total += 1;
    if (isCited) totalCited += 1;
    if (isMentioned) totalMentioned += 1;

    byEngine[engine] ||= { count: 0, cited: 0, mentioned: 0 };
    byEngine[engine].count += 1;
    if (isCited) byEngine[engine].cited += 1;
    if (isMentioned) byEngine[engine].mentioned += 1;

    byCategory[q.category] ||= { count: 0, cited: 0, mentioned: 0 };
    byCategory[q.category].count += 1;
    if (isCited) byCategory[q.category].cited += 1;
    if (isMentioned) byCategory[q.category].mentioned += 1;

    if (!isCited || !isMentioned) {
      missed.push({ id: q.id, engine, category: q.category, targetUrl: q.targetUrl, cited: isCited, mentioned: isMentioned });
    }
  }

  const pct = (num, den) => (den ? Number(((num / den) * 100).toFixed(2)) : 0);
  const summarize = (bucket) =>
    Object.fromEntries(
      Object.entries(bucket).map(([k, v]) => [
        k,
        {
          count: v.count,
          citationSharePct: pct(v.cited, v.count),
          brandMentionSharePct: pct(v.mentioned, v.count),
        },
      ]),
    );

  console.log(
    JSON.stringify(
      {
        mode: 'score',
        file: path.relative(path.resolve(WEB, '..'), benchPath),
        benchmark: bench.version,
        runDate: raw.run_date || null,
        totalEvaluations: total,
        overallCitationSharePct: pct(totalCited, total),
        overallBrandMentionSharePct: pct(totalMentioned, total),
        byEngine: summarize(byEngine),
        byCategory: summarize(byCategory),
        missedCount: missed.length,
        missed,
      },
      null,
      2,
    ),
  );
}

const args = process.argv.slice(2);
const benchPath = resolveBenchmarkPath(args);
if (args.includes('--check')) {
  runCheck(benchPath);
} else if (args.includes('--score')) {
  const idx = args.indexOf('--score');
  const file = args[idx + 1];
  if (!file || file.startsWith('--')) {
    console.error('Usage: node web/scripts/geo-benchmark.mjs --score <results.json> [--file <benchmark.json>]');
    process.exit(1);
  }
  runScore(benchPath, file);
} else {
  console.error(
    'Usage:\n  node web/scripts/geo-benchmark.mjs --check [--file <benchmark.json>]\n  node web/scripts/geo-benchmark.mjs --score <results.json> [--file <benchmark.json>]',
  );
  process.exit(1);
}
