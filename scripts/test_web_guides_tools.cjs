"use strict";
// Offline CI tests for Go2China Website 2.0 W2:
// - Fact snapshot parity with backend/fact/cj_fact/ and knowledge/visitor/
// - Pure unit tests for visa-checker.ts, ticket-calculator.ts and ics.ts
// - Full SEO / GEO / hreflang / JSON-LD / Verified Summary / .md mirror / zero-third-party audit
// - W1 R2 polish checks (single font URL/copy, absolute /service-request.js, fail-fast sync, safe DOM)
// - IndexNow --dry-run offline check

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { test } = require("node:test");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");
const SITE_URL = "https://go2china.space";

const GUIDE_LOCALES = [
  { code: "en", prefix: "", htmlLang: "en", hreflang: "en" },
  { code: "ja", prefix: "ja/", htmlLang: "ja", hreflang: "ja" },
  { code: "ko", prefix: "ko/", htmlLang: "ko", hreflang: "ko" },
];

const GUIDE_SLUGS = [
  "alipay-wechat-pay-china",
  "china-visa-free-240-hour-transit",
  "book-china-attractions-foreign-passport",
  "china-high-speed-train-12306",
  "didi-taxi-metro-china",
  "china-esim-internet-guide",
  "china-food-allergy-diet-cards",
  "china-emergency-numbers-embassies",
];

const TOOL_SLUGS = [
  "visa-free-checker",
  "china-ticket-release-calculator",
];

function urlPath(prefix, rest) {
  return `/${prefix}${rest}`;
}

function canonicalOf(p) {
  return p === "/" ? `${SITE_URL}/` : `${SITE_URL}${p}`;
}

function resolveLocalRef(rawHref, pageRel) {
  const clean = rawHref.split("#")[0].split("?")[0];
  if (!clean) return true;
  if (clean.startsWith("mailto:") || clean.startsWith("tel:")) return true;
  if (/^https?:\/\//i.test(clean)) return true;
  if (clean === "/api/early-access" || clean === "/api/chat" || clean === "/api/service-request") return true;
  if (clean === "/login" || clean === "/chat") return fs.existsSync(path.join(WEB, "ask-lio.html"));

  const distRoot = fs.existsSync(path.join(WEB, "dist")) ? path.join(WEB, "dist") : WEB;
  const candidateRoots = [distRoot, WEB, path.join(WEB, "public")];
  for (const base of candidateRoots) {
    const target = clean.startsWith("/")
      ? path.join(base, clean.slice(1))
      : path.resolve(path.dirname(path.join(base, pageRel)), clean);
    if (fs.existsSync(target) && fs.statSync(target).isFile()) return true;
    if (fs.existsSync(target + ".html") && fs.statSync(target + ".html").isFile()) return true;
    if (fs.existsSync(path.join(target, "index.html"))) return true;
  }
  return false;
}

test("fact snapshots match canonical backend/fact/cj_fact and knowledge/visitor JSON", () => {
  const out = execFileSync(process.execPath, [path.join(WEB, "scripts/sync-facts.mjs"), "--check"], {
    encoding: "utf8",
  });
  assert.match(out, /All 5 fact snapshots match canonical sources/);
});

test("visa-checker pure logic evaluates unilateral, UK/CA, Brunei, 240h transit and edge cases", async () => {
  const { evaluateVisaEligibility } = await import(pathToFileURL(path.join(WEB, "src/lib/visa-checker.ts")).href);
  const rules = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/arrival_rules.snapshot.json"), "utf8"));

  // Japan (unilateral + transit): 15d -> visa_free_30d
  const jp = evaluateVisaEligibility({ countryCode: "JP", stayDays: 15, onwardToThirdRegion: "no" }, rules);
  assert.equal(jp.code, "visa_free_30d");
  assert.equal(jp.maxStayDays, 30);
  assert.equal(jp.validUntil, "2028-12-31");

  // South Korea: 7d + onward -> both listed (must not stack)
  const kr = evaluateVisaEligibility({ countryCode: "KR", stayDays: 7, onwardToThirdRegion: "yes" }, rules);
  assert.equal(kr.code, "visa_free_30d_plus_transit");

  // UK: effective 2026-02-17 until 2028-12-31
  const gb = evaluateVisaEligibility({ countryCode: "GB", stayDays: 20, onwardToThirdRegion: "no" }, rules);
  assert.equal(gb.code, "visa_free_30d");
  assert.equal(gb.validFrom, "2026-02-17");

  // Brunei: no end date set
  const bn = evaluateVisaEligibility({ countryCode: "BN", stayDays: 14, onwardToThirdRegion: "no" }, rules);
  assert.equal(bn.code, "visa_free_30d");
  assert.equal(bn.validUntil, null);

  // US (transit-only): 8d onward -> transit_240h; round-trip -> visa_required_roundtrip; 12d -> long stay
  const usOk = evaluateVisaEligibility({ countryCode: "US", stayDays: 8, onwardToThirdRegion: "yes" }, rules);
  assert.equal(usOk.code, "transit_240h");
  assert.equal(usOk.hasRegionLimit, true);
  assert.equal(usOk.requiresOnwardTicket, true);

  const usRt = evaluateVisaEligibility({ countryCode: "US", stayDays: 5, onwardToThirdRegion: "no" }, rules);
  assert.equal(usRt.code, "visa_required_roundtrip");

  const usUnsure = evaluateVisaEligibility({ countryCode: "US", stayDays: 5, onwardToThirdRegion: "unsure" }, rules);
  assert.equal(usUnsure.code, "transit_conditional");

  const usLong = evaluateVisaEligibility({ countryCode: "US", stayDays: 12, onwardToThirdRegion: "yes" }, rules);
  assert.equal(usLong.code, "visa_required_long_stay");

  // Over 30 days unilateral -> visa_required_long_stay
  const frLong = evaluateVisaEligibility({ countryCode: "FR", stayDays: 35, onwardToThirdRegion: "yes" }, rules);
  assert.equal(frLong.code, "visa_required_long_stay");

  // Unlisted & invalid
  const other = evaluateVisaEligibility({ countryCode: "OTHER", stayDays: 7, onwardToThirdRegion: "yes" }, rules);
  assert.equal(other.code, "check_official");

  const bad = evaluateVisaEligibility({ countryCode: "JP", stayDays: 0, onwardToThirdRegion: "yes" }, rules);
  assert.equal(bad.code, "invalid_input");
});

test("ticket-calculator and ics generator handle Beijing UTC+8 math, Monday closures and RFC 5545 folding", async () => {
  const { calculateTicketRelease, formatLocalTime } = await import(
    pathToFileURL(path.join(WEB, "src/lib/ticket-calculator.ts")).href
  );
  const { buildTicketReleaseIcs, escapeIcsText, foldIcsLine } = await import(
    pathToFileURL(path.join(WEB, "src/lib/ics.ts")).href
  );
  const data = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/attraction_booking_rules.snapshot.json"), "utf8"));
  const palace = data.rules.find((r) => r.id === "beijing.palace-museum");
  const panda = data.rules.find((r) => r.id === "chengdu.panda-base");
  const terracotta = data.rules.find((r) => r.id === "xian.qin-mausoleum-museum");
  assert.ok(palace && panda && terracotta);

  // 2027-01-04 is a Monday (closed); release is 2026-12-28 20:00 CST = 12:00 UTC
  const nowBefore = Date.UTC(2026, 11, 27, 10, 0, 0);
  const resMon = calculateTicketRelease(palace, "2027-01-04", nowBefore);
  assert.equal(resMon.weekday, "monday");
  assert.equal(resMon.isNormallyClosed, true);
  assert.equal(resMon.openOnPublicHolidays, true);
  assert.equal(resMon.releaseDateBeijing, "2026-12-28");
  assert.equal(resMon.releaseTimeBeijing, "20:00");
  assert.equal(resMon.releaseUtcMs, Date.UTC(2026, 11, 28, 12, 0, 0));
  assert.equal(resMon.status, "upcoming");
  assert.deepEqual(resMon.countdown, { days: 1, hours: 2, minutes: 0 });

  // Local timezone conversion check (Tokyo = UTC+9 -> 21:00 JST)
  const jst = formatLocalTime(resMon.releaseUtcMs, "en-US", "Asia/Tokyo");
  assert.match(jst.formatted, /21:00/);

  // Already open
  const resOpen = calculateTicketRelease(palace, "2027-01-04", Date.UTC(2026, 11, 28, 13, 0, 0));
  assert.equal(resOpen.status, "open");

  // Date only (Panda Base: 14 days, no hour) & no fixed window (Terracotta Warriors)
  assert.equal(calculateTicketRelease(panda, "2027-01-20", nowBefore).status, "date_only");
  assert.equal(calculateTicketRelease(terracotta, "2027-01-20", nowBefore).status, "no_fixed_window");

  // RFC 5545 .ics verification
  assert.equal(escapeIcsText("a;b,c\\d\ne"), "a\\;b\\,c\\\\d\\ne");
  const folded = foldIcsLine("DESCRIPTION:" + "故宫门票提醒".repeat(20));
  for (const part of folded.split("\r\n")) {
    assert.ok(Buffer.byteLength(part, "utf8") <= 75, `folded line exceeded 75 bytes: ${Buffer.byteLength(part, "utf8")}`);
  }

  const ics = buildTicketReleaseIcs({
    uid: "beijing.palace-museum-2027-01-05@go2china.space",
    summary: "Ticket drop: The Palace Museum, Beijing; 故宫",
    description: "Line 1\nLine 2, test; ok",
    url: "https://ticket.dpm.org.cn/",
    startUtcMs: resMon.releaseUtcMs,
    durationMinutes: 15,
    alarmMinutesBefore: 30,
    dtStampUtcMs: nowBefore,
  });
  assert.ok(ics.endsWith("\r\n"), "ICS must end with CRLF");
  assert.ok(!/(?<!\r)\n/.test(ics), "ICS must use strict CRLF line endings");
  assert.match(ics, /BEGIN:VCALENDAR\r\n/);
  assert.match(ics, /DTSTART:20261228T120000Z\r\n/);
  assert.match(ics, /DTEND:20261228T121500Z\r\n/);
  assert.match(ics, /TRIGGER:-PT30M\r\n/);
  assert.match(ics, /SUMMARY:Ticket drop: The Palace Museum\\, Beijing\\; 故宫/);
  for (const line of ics.split("\r\n").filter(Boolean)) {
    assert.ok(Buffer.byteLength(line, "utf8") <= 75, `ICS line > 75 octets: ${line}`);
  }
});

test("all 27 guide pages, 24 .md mirrors and 9 tool pages pass SEO, GEO, hreflang, schema and safety gates", () => {
  const cardReviews = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/card_reviews.snapshot.json"), "utf8"));
  const paymentVerified = cardReviews.reviews.find((r) => r.key === "payment.mainland-mobile-pay-foreign-card").verified_on;

  const titles = new Map();
  const descs = new Map();

  // Check guide index, guide details and .md mirrors
  for (const slug of [null, ...GUIDE_SLUGS]) {
    const subpath = slug ? `/guides/${slug}` : "/guides";
    for (const loc of GUIDE_LOCALES) {
      const rel = slug ? `${loc.prefix}guides/${slug}/index.html` : `${loc.prefix}guides/index.html`;
      const full = path.join(WEB, rel);
      assert.ok(fs.existsSync(full), `missing ${rel}`);
      const html = fs.readFileSync(full, "utf8");

      const titleM = html.match(/<title>([^<]+)<\/title>/);
      assert.ok(titleM && titleM[1].length >= 10, `${rel}: missing title`);
      assert.ok(!titles.has(titleM[1]), `duplicate title: ${titles.get(titleM[1])} vs ${rel}`);
      titles.set(titleM[1], rel);

      const descM = html.match(/<meta\s+name="description"\s+content="([^"]+)"/);
      assert.ok(descM && descM[1].length >= 30, `${rel}: missing desc`);
      assert.ok(!descs.has(descM[1]), `duplicate desc: ${descs.get(descM[1])} vs ${rel}`);
      descs.set(descM[1], rel);

      assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: must have exactly 1 H1`);
      const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
      assert.deepEqual(ids, [...new Set(ids)], `${rel}: duplicate DOM id`);

      const canonM = html.match(/<link\s+rel="canonical"\s+href="([^"]+)"/);
      assert.equal(canonM && canonM[1], canonicalOf(urlPath(loc.prefix, subpath.slice(1))), `${rel}: wrong canonical`);

      // Bidirectional hreflang across EN / JA / KO + x-default
      const alts = new Map(
        [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
      );
      for (const target of GUIDE_LOCALES) {
        assert.equal(
          alts.get(target.hreflang),
          canonicalOf(urlPath(target.prefix, subpath.slice(1))),
          `${rel}: missing hreflang=${target.hreflang}`,
        );
      }
      assert.equal(alts.get("x-default"), canonicalOf(subpath), `${rel}: wrong x-default`);

      // JSON-LD check
      const ldMatch = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
      assert.ok(ldMatch, `${rel}: missing JSON-LD`);
      const ld = JSON.parse(ldMatch[1]);
      const types = new Set(ld["@graph"].map((n) => n["@type"]));
      assert.ok(types.has("Organization") && types.has("WebSite") && types.has("BreadcrumbList"), `${rel}: missing base schema`);
      if (slug) {
        assert.ok(types.has("Article") && types.has("FAQPage"), `${rel}: guide missing Article/FAQPage`);
        assert.ok(html.includes('class="verified-summary"'), `${rel}: missing Verified Summary`);
        assert.ok(html.includes("<table"), `${rel}: guide missing semantic HTML table`);
        if (slug === "alipay-wechat-pay-china") {
          assert.ok(html.includes(paymentVerified), `${rel}: payment verified date not synced from card_reviews`);
        }
        if (slug === "china-food-allergy-diet-cards") {
          assert.ok(html.includes("data-allergy-widget"), `${rel}: missing embedded allergy widget`);
        } else {
          assert.ok(!html.includes("data-allergy-widget"), `${rel}: allergy widget should only be on allergy guide`);
        }

        // Plain-text .md mirror check
        const mdRel = `${loc.prefix}guides/${slug}.md`;
        const mdPath = path.join(WEB, mdRel);
        assert.ok(fs.existsSync(mdPath), `missing .md mirror ${mdRel}`);
        const md = fs.readFileSync(mdPath, "utf8");
        assert.match(md, /^# /);
        assert.ok(md.includes(canonicalOf(urlPath(loc.prefix, subpath.slice(1)))), `${mdRel}: missing canonical link`);
        assert.doesNotMatch(md, /<div|<script|CJ Agent|\/Users\//i, `${mdRel}: noise or leak in markdown mirror`);
      } else {
        assert.ok(types.has("CollectionPage"), `${rel}: index missing CollectionPage`);
      }

      // JA/KO compliance review notice
      if (loc.code !== "en") {
        assert.ok(html.includes('class="legal-review-note"'), `${rel}: missing English-verified fallback notice`);
      }

      // Zero third-party asset requests
      assert.doesNotMatch(html, /fonts\.googleapis\.com|fonts\.gstatic\.com|googletagmanager|google-analytics|cdn\.jsdelivr|unpkg\.com|cdnjs\.cloudflare/i);
      for (const m of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
        assert.ok(resolveLocalRef(m[1], rel), `${rel}: broken local ref ${m[1]}`);
      }
      assert.doesNotMatch(html, /CJ Agent|\/Users\/|\/home\/|file:\/\/\//i, `${rel}: leaked codename or local path`);
    }
  }

  // Check tools index and 2 flagship micro-tools across EN / JA / KO
  for (const slug of [null, ...TOOL_SLUGS]) {
    const subpath = slug ? `/tools/${slug}` : "/tools";
    for (const loc of GUIDE_LOCALES) {
      const rel = slug ? `${loc.prefix}tools/${slug}/index.html` : `${loc.prefix}tools/index.html`;
      const full = path.join(WEB, rel);
      assert.ok(fs.existsSync(full), `missing ${rel}`);
      const html = fs.readFileSync(full, "utf8");

      const titleM = html.match(/<title>([^<]+)<\/title>/);
      assert.ok(titleM && titleM[1].length >= 10, `${rel}: missing title`);
      assert.ok(!titles.has(titleM[1]), `duplicate title: ${titles.get(titleM[1])} vs ${rel}`);
      titles.set(titleM[1], rel);

      const descM = html.match(/<meta\s+name="description"\s+content="([^"]+)"/);
      assert.ok(descM && descM[1].length >= 30, `${rel}: missing desc`);
      assert.ok(!descs.has(descM[1]), `duplicate desc: ${descs.get(descM[1])} vs ${rel}`);
      descs.set(descM[1], rel);

      assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: must have exactly 1 H1`);
      const ldMatch = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
      const ld = JSON.parse(ldMatch[1]);
      const types = new Set(ld["@graph"].map((n) => n["@type"]));
      if (slug) {
        assert.ok(types.has("WebApplication") && types.has("FAQPage") && types.has("BreadcrumbList"), `${rel}: wrong tool schema`);
        assert.ok(html.includes("<table"), `${rel}: tool missing SSR HTML reference table`);
      } else {
        assert.ok(types.has("CollectionPage"), `${rel}: tools index missing CollectionPage`);
      }
      if (loc.code !== "en") {
        assert.ok(html.includes('class="legal-review-note"'), `${rel}: missing English-verified fallback notice`);
      }
      for (const m of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
        assert.ok(resolveLocalRef(m[1], rel), `${rel}: broken local ref ${m[1]}`);
      }
    }
  }
});

test("W1 R2 review polish: single font copy, preload matches @font-face, absolute service-request.js, safe DOM", () => {
  // Single copy of fonts in public/assets/fonts/ and zero font copies in v2/
  assert.equal(fs.existsSync(path.join(WEB, "assets/fonts")), false, "legacy web/assets/fonts duplicate should be moved to web/public/assets/fonts");
  assert.equal(fs.existsSync(path.join(WEB, "public/assets/fonts")), true, "web/public/assets/fonts must hold the single font copy");
  const webV2Files = fs.readdirSync(path.join(WEB, "v2"));
  assert.deepEqual(webV2Files.filter((f) => /\.(woff2?|ttf|otf)$/i.test(f)), [], "web/v2 must not duplicate fonts");
  if (fs.existsSync(path.join(WEB, "dist/v2"))) {
    const distV2Files = fs.readdirSync(path.join(WEB, "dist/v2"));
    assert.deepEqual(distV2Files.filter((f) => /\.(woff2?|ttf|otf)$/i.test(f)), [], "dist/v2 must not duplicate fonts");
  }

  // Preload href in built HTML matches @font-face src URL 100%
  const homeHtml = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
  const preload = homeHtml.match(/<link\s+rel="preload"\s+href="([^"]+)"\s+as="font"/);
  assert.ok(preload, "missing font preload");
  assert.ok(homeHtml.includes(`url(${preload[1]})`) || homeHtml.includes(`url("${preload[1]}")`),
    `font preload ${preload[1]} does not match any inlined @font-face URL`);

  // Absolute path for service-request.js
  const baseLayout = fs.readFileSync(path.join(WEB, "src/layouts/BaseLayout.astro"), "utf8");
  assert.match(baseLayout, /src="\/service-request\.js"/);

  // Zero unsafe DOM sinks in src/ and built v2/ scripts
  const unsafe = /\b(innerHTML|outerHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const dir of [path.join(WEB, "src/scripts"), path.join(WEB, "src/lib"), path.join(WEB, "v2")]) {
    for (const file of fs.readdirSync(dir)) {
      if (!/\.(ts|js|mjs)$/.test(file)) continue;
      const code = fs.readFileSync(path.join(dir, file), "utf8");
      assert.doesNotMatch(code, unsafe, `unsafe DOM/eval sink found in ${file}`);
    }
  }

  // Fail-fast sync-static.mjs
  const syncScript = fs.readFileSync(path.join(WEB, "scripts/sync-static.mjs"), "utf8");
  assert.match(syncScript, /throw new Error\(`Required legacy entry missing/);

  // seo.ts documents 7 vs 8 languages
  const seoTs = fs.readFileSync(path.join(WEB, "src/data/seo.ts"), "utf8");
  assert.match(seoTs, /currently ships 7 languages.*Arabic \(ar\)/s);
});

test("sitemap, llms files, vercel.json and submit-indexnow.mjs --dry-run cover all W2 routes safely", () => {
  const sitemap = fs.readFileSync(path.join(WEB, "sitemap.xml"), "utf8");
  for (const slug of GUIDE_SLUGS) {
    for (const loc of GUIDE_LOCALES) {
      assert.ok(sitemap.includes(`<loc>${canonicalOf(urlPath(loc.prefix, `guides/${slug}`))}</loc>`));
    }
  }
  for (const slug of TOOL_SLUGS) {
    for (const loc of GUIDE_LOCALES) {
      assert.ok(sitemap.includes(`<loc>${canonicalOf(urlPath(loc.prefix, `tools/${slug}`))}</loc>`));
    }
  }

  const llms = fs.readFileSync(path.join(WEB, "llms.txt"), "utf8");
  const llmsFull = fs.readFileSync(path.join(WEB, "llms-full.txt"), "utf8");
  for (const slug of GUIDE_SLUGS) {
    assert.ok(llms.includes(`/guides/${slug}.md`), `llms.txt missing .md for ${slug}`);
    assert.ok(llmsFull.includes(`/guides/${slug}`), `llms-full.txt missing ${slug}`);
  }
  assert.ok(llms.includes("/tools/visa-free-checker"));
  assert.ok(llms.includes("/tools/china-ticket-release-calculator"));

  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, "vercel.json"), "utf8"));
  assert.ok(vercel.headers.some((h) => h.source === "/(.*)\\.md"), "vercel.json missing .md header");

  const dryRun = JSON.parse(
    execFileSync(process.execPath, [path.join(WEB, "scripts/submit-indexnow.mjs"), "--dry-run"], {
      encoding: "utf8",
    }),
  );
  assert.equal(dryRun.mode, "dry-run");
  assert.equal(dryRun.host, "go2china.space");
  assert.ok(dryRun.urlCount >= 46, `expected >=46 URLs in sitemap, got ${dryRun.urlCount}`);

  // Without INDEXNOW_KEY and without --dry-run, exits cleanly sending zero requests
  const skipOut = execFileSync(process.execPath, [path.join(WEB, "scripts/submit-indexnow.mjs")], {
    encoding: "utf8",
    env: { ...process.env, INDEXNOW_KEY: "" },
  });
  assert.match(skipOut, /zero network requests sent/i);
});
