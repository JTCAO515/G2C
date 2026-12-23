// Syncs verified official facts from backend/fact/cj_fact/ and knowledge/visitor/ into
// web/src/data/facts/*.snapshot.json so Vercel builds (Root Directory = web/) never depend on
// reading files outside web/, while CI tests verify zero drift against the canonical JSON sources.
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
]);

const SELECTED_CITY_IDS = new Set([
  'visitor.beijing.metro-bank-card',
  'visitor.chengdu.metro-qr',
  'visitor.shanghai.metro-service-center',
  'visitor.chongqing.rail-physical-pass',
  'visitor.shenzhen.metro-pos-ticket',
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

function buildSnapshots() {
  const arrival = readJson('backend/fact/cj_fact/arrival_rules.v1.json');
  const attractions = readJson('backend/fact/cj_fact/attraction_booking_rules.v1.json');
  const travel = readJson('backend/fact/cj_fact/travel_national.v1.json');
  const reviews = readJson('backend/fact/cj_fact/card_reviews.v1.json');
  const mainland = readJson('knowledge/visitor/entries/mainland-basics.json');
  const cityServices = readJson('knowledge/visitor/entries/city-services.json');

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
