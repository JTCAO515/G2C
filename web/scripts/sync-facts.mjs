// Syncs verified official facts from backend/fact/cj_fact/, knowledge/visitor/ and the curated
// LioPlaces.v1.json catalogue into web/src/data/facts/*.snapshot.json for the published web
// guides/cities/tickets scope so Vercel builds (Root Directory = web/) never depend on reading
// files outside web/, while CI tests verify zero drift against the canonical JSON sources.
// Usage:
//   node scripts/sync-facts.mjs          # write snapshots
//   node scripts/sync-facts.mjs --check  # fail if any snapshot differs from canonical source
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO = path.resolve(WEB, '..');
const OUT_DIR = path.join(WEB, 'src', 'data', 'facts');
const CHECK_ONLY = process.argv.includes('--check');

const SELECTED_MAINLAND_IDS = new Set([
  'visitor.mainland.payment-options',
  'visitor.mainland.rail-passport',
  'visitor.mainland.transport-tickets',
  'visitor.mainland.passport-sim',
  'visitor.mainland.emergency-numbers',
  'visitor.mainland.mobile-pay-foreign-card',
  'visitor.mainland.currency-exchange',
  'visitor.mainland.ride-hailing',
  'visitor.mainland.rail-change-refund',
  'visitor.mainland.passport-loss',
  'visitor.mainland.mobile-data',
  'visitor.mainland.immigration-hotline-12367',
  'visitor.mainland.accommodation-registration',
]);

const SELECTED_CITY_IDS = new Set([
  'visitor.beijing.metro-bank-card',
  'visitor.chengdu.metro-qr',
  'visitor.shanghai.metro-service-center',
  'visitor.chongqing.rail-physical-pass',
  'visitor.shenzhen.metro-pos-ticket',
]);

// Published /tickets/<slug> web pages (subset of canonical 49-rule attraction_booking_rules.v1.json).
const PUBLISHED_ATTRACTION_IDS = new Set([
  'beijing.palace-museum',
  'beijing.national-museum',
  'beijing.mao-mausoleum',
  'beijing.tiananmen-rostrum',
  'beijing.tiananmen-square',
  'beijing.prince-gong-mansion',
  'beijing.badaling',
  'beijing.mutianyu',
  'xian.qin-mausoleum-museum',
  'xian.shaanxi-history-museum',
  'xian.beilin-museum',
  'chengdu.panda-base',
  'chengdu.museum',
  'shanghai.museum-east',
  'shanghai.museum-peoples-square',
]);

// All 25 registered cities in canonical LioPlaces.v1.json (unknown slugs still fail fast).
const KNOWN_CATALOG_CITIES = new Set([
  'beijing', 'shanghai', 'guangzhou', 'shenzhen', 'chengdu', 'chongqing', 'xian',
  'hangzhou', 'suzhou', 'nanjing', 'xiamen', 'guilin', 'kunming', 'qingdao',
  'zhangjiajie', 'lijiang', 'dali', 'jiuzhaigou', 'wuhan',
  'harbin', 'sanya', 'dunhuang', 'huangshan', 'tianjin', 'foshan',
]);

function readJson(relPath) {
  const full = path.join(REPO, relPath);
  if (!fs.existsSync(full)) {
    throw new Error(`Missing canonical fact file: ${relPath}`);
  }
  return JSON.parse(fs.readFileSync(full, 'utf8'));
}

function formatJson(obj) {
  return JSON.stringify(obj, null, 2) + '\n';
}

const CITY_META = [
  { slug: 'beijing', name_en: 'Beijing', name_zh: '北京' },
  { slug: 'shanghai', name_en: 'Shanghai', name_zh: '上海' },
  { slug: 'guangzhou', name_en: 'Guangzhou', name_zh: '广州' },
  { slug: 'shenzhen', name_en: 'Shenzhen', name_zh: '深圳' },
  { slug: 'chengdu', name_en: 'Chengdu', name_zh: '成都' },
  { slug: 'chongqing', name_en: 'Chongqing', name_zh: '重庆' },
  { slug: 'xian', name_en: "Xi'an", name_zh: '西安' },
  { slug: 'hangzhou', name_en: 'Hangzhou', name_zh: '杭州' },
  { slug: 'suzhou', name_en: 'Suzhou', name_zh: '苏州' },
  { slug: 'nanjing', name_en: 'Nanjing', name_zh: '南京' },
  { slug: 'xiamen', name_en: 'Xiamen', name_zh: '厦门' },
  { slug: 'guilin', name_en: 'Guilin', name_zh: '桂林' },
  { slug: 'kunming', name_en: 'Kunming', name_zh: '昆明' },
  { slug: 'qingdao', name_en: 'Qingdao', name_zh: '青岛' },
];

function buildCitiesPlacesSnapshot() {
  const lioPlaces = readJson('ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json');
  const byCity = new Map();
  for (const meta of CITY_META) {
    byCity.set(meta.slug, []);
  }
  for (const p of lioPlaces.places || []) {
    if (!KNOWN_CATALOG_CITIES.has(p.city)) {
      throw new Error(`Unexpected city slug in LioPlaces.v1.json: ${p.city}`);
    }
    if (!byCity.has(p.city)) {
      // City is registered in the 25-city app catalog but does not yet have a published web /cities/<slug> page.
      continue;
    }
    const trimmed = {
      id: p.id,
      category: p.category,
      kind: p.kind,
      tier: p.tier,
      name_en: p.name_en,
      name_zh: p.name_zh,
    };
    if (typeof p.rank === 'number') trimmed.rank = p.rank;
    if (p.intro_short_en) trimmed.intro_short_en = p.intro_short_en;
    if (p.intro_short_zh) trimmed.intro_short_zh = p.intro_short_zh;
    byCity.get(p.city).push(trimmed);
  }

  const tierWeight = { main: 0, secondary: 1 };
  const cities = CITY_META.map((meta) => {
    const places = byCity.get(meta.slug).sort((a, b) => {
      const tw = (tierWeight[a.tier] ?? 9) - (tierWeight[b.tier] ?? 9);
      if (tw !== 0) return tw;
      const ra = typeof a.rank === 'number' ? a.rank : Number.MAX_SAFE_INTEGER;
      const rb = typeof b.rank === 'number' ? b.rank : Number.MAX_SAFE_INTEGER;
      if (ra !== rb) return ra - rb;
      return a.name_en.localeCompare(b.name_en);
    });
    const counts = { total: places.length, attraction: 0, food: 0, shopping: 0, hotel: 0, hub: 0 };
    for (const p of places) {
      if (Object.hasOwn(counts, p.category)) counts[p.category] += 1;
    }
    return {
      slug: meta.slug,
      name_en: meta.name_en,
      name_zh: meta.name_zh,
      counts,
      places,
    };
  });

  const publishedTotalPlaces = cities.reduce((acc, c) => acc + c.counts.total, 0);
  return {
    source_file: 'ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json',
    version: lioPlaces.version,
    city_count: cities.length,
    total_places: publishedTotalPlaces,
    cities,
  };
}

function buildAttractionBookingRulesSnapshot() {
  const canonical = readJson('backend/fact/cj_fact/attraction_booking_rules.v1.json');
  const filtered = (canonical.rules || []).filter((r) => PUBLISHED_ATTRACTION_IDS.has(r.id));
  if (filtered.length !== PUBLISHED_ATTRACTION_IDS.size) {
    const found = new Set(filtered.map((r) => r.id));
    const missing = [...PUBLISHED_ATTRACTION_IDS].filter((id) => !found.has(id));
    throw new Error(`Missing published web attraction rule(s) in canonical source: ${missing.join(', ')}`);
  }
  return {
    ...canonical,
    rules: filtered,
  };
}

function buildSnapshots() {
  const arrival = readJson('backend/fact/cj_fact/arrival_rules.v1.json');
  const attractions = buildAttractionBookingRulesSnapshot();
  const travel = readJson('backend/fact/cj_fact/travel_national.v1.json');
  const reviews = readJson('backend/fact/cj_fact/card_reviews.v1.json');
  const mainland = readJson('knowledge/visitor/entries/mainland-basics.json');
  const cityServices = readJson('knowledge/visitor/entries/city-services.json');
  const citiesPlaces = buildCitiesPlacesSnapshot();

  const visitorVerified = {
    source_files: [
      'knowledge/visitor/entries/mainland-basics.json',
      'knowledge/visitor/entries/city-services.json',
    ],
    entries: [
      ...mainland.filter((e) => SELECTED_MAINLAND_IDS.has(e.id)),
      ...cityServices.filter((e) => SELECTED_CITY_IDS.has(e.id)),
    ],
  };

  return {
    'arrival_rules.snapshot.json': formatJson(arrival),
    'attraction_booking_rules.snapshot.json': formatJson(attractions),
    'travel_national.snapshot.json': formatJson(travel),
    'card_reviews.snapshot.json': formatJson(reviews),
    'visitor_verified.snapshot.json': formatJson(visitorVerified),
    'cities_places.snapshot.json': formatJson(citiesPlaces),
  };
}

const snapshots = buildSnapshots();

if (CHECK_ONLY) {
  const mismatches = [];
  for (const [name, expected] of Object.entries(snapshots)) {
    const dest = path.join(OUT_DIR, name);
    if (!fs.existsSync(dest)) {
      mismatches.push(`${name}: missing`);
      continue;
    }
    const actual = fs.readFileSync(dest, 'utf8');
    if (actual !== expected) {
      mismatches.push(`${name}: out of sync with canonical fact JSON`);
    }
  }
  if (mismatches.length) {
    throw new Error(`Fact snapshot drift detected:\n- ${mismatches.join('\n- ')}`);
  }
  console.log(`All ${Object.keys(snapshots).length} fact snapshots match canonical sources.`);
} else {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  for (const [name, content] of Object.entries(snapshots)) {
    fs.writeFileSync(path.join(OUT_DIR, name), content, 'utf8');
  }
  console.log(`Wrote ${Object.keys(snapshots).length} fact snapshots to web/src/data/facts/.`);
}
