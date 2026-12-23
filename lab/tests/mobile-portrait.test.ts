import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { test } from 'node:test';

const APP_DIR = new URL('../app/', import.meta.url);

async function readApp(rel: string): Promise<string> {
  return readFile(new URL(rel, APP_DIR), 'utf8');
}

async function listAppFiles(dir: string): Promise<string[]> {
  const out: string[] = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...(await listAppFiles(full)));
    else if (/\.(css|tsx|ts)$/.test(entry.name)) out.push(full);
  }
  return out;
}

function extractMobile640Block(css: string): string {
  const marker = '@media (max-width: 640px)';
  let combined = '';
  let idx = css.indexOf(marker);
  while (idx !== -1) {
    const open = css.indexOf('{', idx);
    assert.ok(open !== -1, 'expected opening brace for @media (max-width: 640px)');
    let depth = 1;
    let pos = open + 1;
    while (pos < css.length && depth > 0) {
      if (css[pos] === '{') depth++;
      else if (css[pos] === '}') depth--;
      pos++;
    }
    assert.equal(depth, 0, 'unclosed @media (max-width: 640px) block');
    combined += css.slice(open + 1, pos - 1) + '\n';
    idx = css.indexOf(marker, pos);
  }
  return combined;
}

test('layout.tsx exports viewportFit cover and light/dark themeColor', async () => {
  const layout = await readApp('layout.tsx');
  assert.match(layout, /viewportFit:\s*['"]cover['"]/);
  assert.match(layout, /width:\s*['"]device-width['"]/);
  assert.match(layout, /initialScale:\s*1/);
  assert.match(layout, /prefers-color-scheme:\s*light/);
  assert.match(layout, /prefers-color-scheme:\s*dark/);
});

test('globals.css enforces mobile portrait layout rules inside @media (max-width: 640px)', async () => {
  const css = await readApp('globals.css');
  const mobile = extractMobile640Block(css);
  assert.ok(mobile.length > 0, 'expected @media (max-width: 640px) blocks');

  // Safe area insets for notch / home bar.
  for (const inset of ['safe-area-inset-top', 'safe-area-inset-right', 'safe-area-inset-bottom', 'safe-area-inset-left']) {
    assert.match(css, new RegExp(`env\\(${inset}\\)`), `missing env(${inset})`);
  }

  // Hero compact layout, wrapped badges, full-width primary CTA + compact capsules, and 2-column totals.
  assert.match(mobile, /\.v2-hero\s*\{[^}]*padding:\s*10px\s+12px/);
  assert.match(mobile, /\.v2-hero-actions\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(mobile, /\.v2-hero-actions\s+\.v2-cta\s*\{[^}]*flex:\s*1\s+0\s+100%/);
  assert.match(mobile, /\.v2-hero-actions\s+\.v2-cta\s*\{[^}]*min-height:\s*44px/);
  assert.match(mobile, /\.v2-hero\s+\.workbench-totals\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/);
  assert.match(mobile, /\.card\s+td\s+\.tag\s*\{[^}]*white-space:\s*nowrap/);

  // Four-column independent scorecard becomes stable 2-column compact grid on portrait phones.
  assert.match(mobile, /\.v2-kpi-grid\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/);
  assert.match(mobile, /\.v2-kpi\s+strong\s*\{[^}]*clamp\(/);

  // .v2-check-row stacks as a two-row card on narrow screens.
  assert.match(mobile, /\.v2-check-row\s*\{[^}]*grid-template-columns:\s*auto\s+minmax\(0,\s*1fr\)/);
  assert.match(mobile, /\.v2-check-row\s*>\s*div\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/);

  // Wrap + min-width: 0 + overflow-wrap: anywhere to prevent horizontal blowout.
  for (const selector of ['.v2-split-head', '.v2-bar-label', '.v2-case-summary', '.workbench-section-heading']) {
    const escaped = selector.replace(/\./g, '\\.');
    const match = css.match(new RegExp(`${escaped}\\s*\\{[^}]*\\}`));
    assert.ok(match, `missing CSS rule for ${selector}`);
    assert.match(match[0], /flex-wrap:\s*wrap/, `${selector} must have flex-wrap: wrap`);
    assert.match(match[0], /min-width:\s*0/, `${selector} must have min-width: 0`);
  }
  assert.match(css, /code,\s*pre\s*\{[^}]*overflow-wrap:\s*anywhere/);

  // Wide tables scroll smoothly and unpin cramped sticky first column on phones.
  assert.match(mobile, /table\s*\{[^}]*overflow-x:\s*auto/);
  assert.match(mobile, /table\s*\{[^}]*-webkit-overflow-scrolling:\s*touch/);
  assert.match(mobile, /table\s*\{[^}]*max-width:\s*100%/);
  assert.match(mobile, /th:first-child,\s*td:first-child\s*\{[^}]*position:\s*static/);
  assert.match(mobile, /th:first-child,\s*td:first-child\s*\{[^}]*max-width:\s*none/);
  assert.doesNotMatch(mobile, /th:first-child,\s*td:first-child\s*\{[^}]*position:\s*sticky/);

  // iOS Safari zoom prevention: all non-check/radio inputs, selects, and textareas use >= 16px on mobile.
  assert.match(mobile, /input:not\(\[type=checkbox\]\):not\(\[type=radio\]\),\s*textarea,\s*select\s*\{[^}]*font-size:\s*16px\s*!important/);

  // Touch target minimums (>= 44px for controls, >= 48px for pass/fail decision buttons).
  assert.match(mobile, /button,\s*\.button\s*\{[^}]*min-height:\s*44px/);
  assert.match(mobile, /header\.top\s+nav\s+a\s*\{[^}]*min-height:\s*44px/);
  assert.match(mobile, /\.v2-decision-actions\s+\.v2-btn-pass[\s\S]*?min-height:\s*48px/);
  assert.match(mobile, /\.v2-pill-toggle\s*\{[^}]*min-height:\s*44px/);
  assert.match(mobile, /\.v2-kbd-hint\s*\{[^}]*display:\s*none/);

  // Semantic colors adapt to light and dark mode (no hardcoded light-only red/green on decision buttons).
  assert.match(css, /\.v2-btn-pass\s*\{[^}]*var\(--good\)/);
  assert.match(css, /\.v2-btn-fail\s*\{[^}]*var\(--bad\)/);
});

test('no unprotected minmax(>=300px, ...) exists anywhere under lab/app/', async () => {
  const files = await listAppFiles(APP_DIR.pathname);
  const offenders: string[] = [];
  for (const file of files) {
    const content = await readFile(file, 'utf8');
    const re = /minmax\(\s*(\d+)px\s*,/g;
    let m: RegExpExecArray | null;
    while ((m = re.exec(content)) !== null) {
      if (Number(m[1]) >= 300) {
        offenders.push(`${file}: ${m[0]}`);
      }
    }
  }
  assert.deepEqual(offenders, [], `found unprotected wide minmax tracks:\n${offenders.join('\n')}`);
});

test('v2 interactive routes and login page include mobile-friendly structure and dark-mode safe error colors', async () => {
  const [overview, runs, runDetail, pareto, holdout, calibration, triage, gepa, login] = await Promise.all([
    readApp('(lab)/v2/overview-view.tsx'),
    readApp('(lab)/v2/runs/page.tsx'),
    readApp('(lab)/v2/runs/[id]/page.tsx'),
    readApp('(lab)/v2/pareto/page.tsx'),
    readApp('(lab)/v2/holdout/page.tsx'),
    readApp('(lab)/v2/calibration/calibration-client.tsx'),
    readApp('(lab)/v2/triage/triage-client.tsx'),
    readApp('(lab)/v2/gepa/gepa-client.tsx'),
    readApp('login/page.tsx'),
  ]);

  assert.match(overview, /v2-hero-actions/);
  assert.match(overview, /v2-table-scroll/);
  assert.match(runs, /v2-filter-row/);
  assert.match(runs, /v2-table-scroll/);
  assert.match(runDetail, /v2-json-details/);
  assert.match(pareto, /v2-chart-scroll/);
  assert.match(pareto, /v2-pareto-svg/);
  assert.match(pareto, /v2-table-scroll/);
  assert.match(holdout, /v2-table-scroll/);
  assert.match(calibration, /v2-decision-actions/);
  assert.match(calibration, /v2-kbd-hint/);
  assert.match(calibration, /v2-table-scroll/);
  assert.match(triage, /v2-decision-actions/);
  assert.match(triage, /v2-kbd-hint/);
  assert.match(triage, /v2-pill-toggle/);
  assert.match(triage, /v2-json-details/);
  assert.match(gepa, /v2-json-details/);
  assert.match(gepa, /v2-table-scroll/);
  assert.match(login, /login-shell/);
  assert.match(login, /autoComplete="current-password"/);

  for (const [name, src] of [['pareto', pareto], ['calibration', calibration], ['triage', triage]] as const) {
    assert.doesNotMatch(src, /#9e2a2b/i, `${name} should use var(--bad) instead of hardcoded #9e2a2b`);
  }
});
