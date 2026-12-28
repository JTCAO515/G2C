"use strict";
// Offline CI SEO, GEO, i18n hreflang, internal-link and zero-third-party-request gate for Go2China Website 2.0.
// Runs under `node --test scripts/test_*.cjs` with zero network access and zero node_modules required.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");
const SITE_URL = "https://go2china.space";

const HOME_PAGES = [
  { file: "index.html", path: "/", htmlLang: "en", hreflang: "en", dir: "ltr" },
  { file: "zh/index.html", path: "/zh", htmlLang: "zh-CN", hreflang: "zh-Hans", dir: "ltr" },
  { file: "ja/index.html", path: "/ja", htmlLang: "ja", hreflang: "ja", dir: "ltr" },
  { file: "ko/index.html", path: "/ko", htmlLang: "ko", hreflang: "ko", dir: "ltr" },
  { file: "fr/index.html", path: "/fr", htmlLang: "fr", hreflang: "fr", dir: "ltr" },
  { file: "es/index.html", path: "/es", htmlLang: "es", hreflang: "es", dir: "ltr" },
  { file: "ru/index.html", path: "/ru", htmlLang: "ru", hreflang: "ru", dir: "ltr" },
  { file: "de/index.html", path: "/de", htmlLang: "de", hreflang: "de", dir: "ltr" },
  { file: "ar/index.html", path: "/ar", htmlLang: "ar", hreflang: "ar", dir: "rtl" },
];

const ALL_PAGES = [
  ...HOME_PAGES.map((p) => ({ ...p, isHome: true })),
  { file: "methodology/index.html", path: "/methodology", htmlLang: "en", hreflang: "en", dir: "ltr", isHome: false },
  { file: "terms/index.html", path: "/terms", htmlLang: "en", hreflang: "en", dir: "ltr", isHome: false },
  { file: "refund-policy/index.html", path: "/refund-policy", htmlLang: "en", hreflang: "en", dir: "ltr", isHome: false },
  { file: "support/index.html", path: "/support", htmlLang: "en", hreflang: "en", dir: "ltr", isHome: false },
];

function canonicalOf(p) {
  return p === "/" ? `${SITE_URL}/` : `${SITE_URL}${p}`;
}

function readJpegSize(buf) {
  assert.equal(buf[0], 0xff);
  assert.equal(buf[1], 0xd8);
  let i = 2;
  while (i < buf.length) {
    if (buf[i] !== 0xff) { i++; continue; }
    const marker = buf[i + 1];
    if (marker === 0xc0 || marker === 0xc1 || marker === 0xc2) {
      return { height: buf.readUInt16BE(i + 5), width: buf.readUInt16BE(i + 7) };
    }
    const len = buf.readUInt16BE(i + 2);
    i += 2 + len;
  }
  throw new Error("Could not determine JPEG dimensions");
}

function resolveLocalPath(rawHref, pageFile) {
  const clean = rawHref.split("#")[0].split("?")[0];
  if (!clean) return true;
  if (clean.startsWith("mailto:") || clean.startsWith("tel:")) return true;
  if (/^https?:\/\//i.test(clean)) return true;
  if (clean === "/api/early-access" || clean === "/api/chat" || clean === "/api/service-request") return true;
  if (clean === "/login" || clean === "/chat") return fs.existsSync(path.join(WEB, "ask-lio.html"));

  const bases = clean.startsWith("/") ? [WEB, path.join(WEB, "public")] : [path.dirname(path.join(WEB, pageFile))];
  for (const base of bases) {
    const target = clean.startsWith("/")
      ? path.join(base, clean.slice(1))
      : path.resolve(base, clean);
    if (fs.existsSync(target) && fs.statSync(target).isFile()) return true;
    if (fs.existsSync(target + ".html") && fs.statSync(target + ".html").isFile()) return true;
    if (fs.existsSync(path.join(target, "index.html"))) return true;
  }
  return false;
}

test("Astro static project config is present and locks pure static output", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(WEB, "package.json"), "utf8"));
  assert.ok(pkg.dependencies && pkg.dependencies.astro, "astro dependency required");
  assert.ok(!("@astrojs/vercel" in (pkg.dependencies || {})), "do not install SSR vercel adapter");
  assert.ok(!("@astrojs/vercel" in (pkg.devDependencies || {})), "do not install SSR vercel adapter");
  assert.ok(fs.existsSync(path.join(WEB, "package-lock.json")), "package-lock.json required for npm ci");

  const cfg = fs.readFileSync(path.join(WEB, "astro.config.mjs"), "utf8");
  assert.match(cfg, /output:\s*['"]static['"]/);
  assert.match(cfg, /site:\s*['"]https:\/\/go2china\.space['"]/);

  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, "vercel.json"), "utf8"));
  assert.deepEqual(vercel.regions, ["hkg1"]);
  assert.equal(vercel.outputDirectory, "dist");
  assert.equal(vercel.buildCommand, "npm run build");
});

test("legacy oversized PNG screenshot folder is removed and og.jpg is 1200x630", () => {
  assert.equal(fs.existsSync(path.join(WEB, "assets/app")), false, "web/assets/app should be removed");
  assert.equal(fs.existsSync(path.join(WEB, "assets/sights")), true, "web/assets/sights must remain for App tests");

  const ogBuf = fs.readFileSync(path.join(WEB, "assets/og.jpg"));
  const { width, height } = readJpegSize(ogBuf);
  assert.equal(width, 1200, `og.jpg width should be 1200, got ${width}`);
  assert.equal(height, 630, `og.jpg height should be 630, got ${height}`);
});

function assertNoBrokenAnchors(html, fileLabel) {
  assert.doesNotMatch(html, /<\/table>\s*<a\b/i, `${fileLabel}: stray <a> directly after </table>`);
  const scrubbed = html
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, "");
  let depth = 0;
  for (const m of scrubbed.matchAll(/<(\/?)a(?=[\s>/])([^>]*)>/gi)) {
    const isClose = m[1] === "/";
    const attrs = m[2] || "";
    if (!isClose && /\/\s*$/.test(attrs)) continue;
    if (isClose) {
      assert.ok(depth > 0, `${fileLabel}: stray closing </a>`);
      depth -= 1;
    } else {
      assert.equal(depth, 0, `${fileLabel}: nested <a> tag detected (${m[0]})`);
      depth += 1;
    }
  }
  assert.equal(depth, 0, `${fileLabel}: unclosed <a> tag(s) remaining (${depth})`);
}

test("all 9 localized homepages, /methodology and compliance pages have unique title/description, single H1, valid JSON-LD and no broken links", () => {
  const titles = new Map();
  const descriptions = new Map();

  for (const page of ALL_PAGES) {
    const filePath = path.join(WEB, page.file);
    assert.ok(fs.existsSync(filePath), `missing built page: ${page.file}`);
    const html = fs.readFileSync(filePath, "utf8");

    // Language & direction
    const htmlTag = html.match(/<html[^>]*>/);
    assert.ok(htmlTag, `${page.file}: missing <html>`);
    assert.match(htmlTag[0], new RegExp(`lang="${page.htmlLang}"`), `${page.file}: wrong html lang`);
    assert.match(htmlTag[0], new RegExp(`dir="${page.dir}"`), `${page.file}: wrong html dir`);

    // Unique title
    const titleMatch = html.match(/<title>([^<]+)<\/title>/);
    assert.ok(titleMatch && titleMatch[1].trim().length >= 10, `${page.file}: missing/short title`);
    assert.ok(!titles.has(titleMatch[1]), `duplicate title between ${titles.get(titleMatch[1])} and ${page.file}`);
    titles.set(titleMatch[1], page.file);

    // Unique meta description
    const descMatch = html.match(/<meta\s+name="description"\s+content="([^"]+)"/);
    assert.ok(descMatch && descMatch[1].trim().length >= 30, `${page.file}: missing/short meta description`);
    assert.ok(!descriptions.has(descMatch[1]), `duplicate description between ${descriptions.get(descMatch[1])} and ${page.file}`);
    descriptions.set(descMatch[1], page.file);

    // Exactly one H1
    const h1Count = (html.match(/<h1[\s>]/g) || []).length;
    assert.equal(h1Count, 1, `${page.file}: expected 1 <h1>, got ${h1Count}`);

    // No duplicate DOM ids
    const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
    assert.deepEqual(ids, [...new Set(ids)], `${page.file}: duplicate DOM id`);

    // Clean canonical without query string
    const canonMatch = html.match(/<link\s+rel="canonical"\s+href="([^"]+)"/);
    assert.ok(canonMatch, `${page.file}: missing canonical`);
    assert.equal(canonMatch[1], canonicalOf(page.path), `${page.file}: unexpected canonical`);
    assert.ok(!canonMatch[1].includes("?"), `${page.file}: canonical must not include query string`);

    // Valid JSON-LD with @id graph links
    const ldScripts = [...html.matchAll(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)];
    assert.ok(ldScripts.length >= 1, `${page.file}: missing JSON-LD`);
    for (const [, raw] of ldScripts) {
      const parsed = JSON.parse(raw);
      assert.equal(parsed["@context"], "https://schema.org");
      assert.ok(Array.isArray(parsed["@graph"]), `${page.file}: expected @graph array`);
      const idsInGraph = new Set(parsed["@graph"].map((n) => n["@id"]).filter(Boolean));
      assert.ok(idsInGraph.has(`${SITE_URL}/#organization`), `${page.file}: missing Organization @id`);
      assert.ok(idsInGraph.has(`${SITE_URL}/#website`), `${page.file}: missing WebSite @id`);
      if (page.isHome) {
        assert.ok(idsInGraph.has(`${SITE_URL}/#app`), `${page.file}: missing SoftwareApplication @id`);
        assert.ok(parsed["@graph"].some((n) => n["@type"] === "FAQPage"), `${page.file}: missing FAQPage`);
      }
    }

    // Bidirectional hreflang + x-default on homepages
    if (page.isHome) {
      const alts = new Map(
        [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
      );
      for (const target of HOME_PAGES) {
        assert.equal(alts.get(target.hreflang), canonicalOf(target.path), `${page.file}: missing/wrong hreflang=${target.hreflang}`);
      }
      assert.equal(alts.get("x-default"), `${SITE_URL}/`, `${page.file}: missing x-default`);

      // SSR core workbench sections must exist directly in HTML
      for (const panelId of ["wb-decide", "wb-trips", "wb-street", "wb-memory"]) {
        assert.ok(html.includes(`id="${panelId}"`), `${page.file}: missing SSR workbench panel ${panelId}`);
      }

      // Non-en/zh languages must disclose English verified version fallback for high-risk rules
      if (!["en", "zh"].includes(page.htmlLang.slice(0, 2))) {
        assert.ok(html.includes('class="legal-review-note"'), `${page.file}: missing English-verified fallback notice`);
      }
    }

    // Zero third-party resource requests (China mainland direct-access red line)
    for (const m of html.matchAll(/(?:src|href|content)="(https?:\/\/[^"]+)"/gi)) {
      const fullTag = html.slice(Math.max(0, m.index - 45), m.index + m[0].length + 10);
      const url = m[1];
      if (/^https:\/\/go2china\.space(\/|$)/.test(url)) continue;
      if (/^<meta\s/.test(fullTag.trim()) || fullTag.includes('property="og:') || fullTag.includes('name="twitter:')) {
        assert.fail(`${page.file}: unexpected external meta url ${url}`);
      }
      if (/\b(?:src|href)=/.test(fullTag) && /<(?:script|link|img|source)\b/i.test(fullTag)) {
        assert.fail(`${page.file}: third-party asset request forbidden: ${url}`);
      }
    }
    assert.doesNotMatch(html, /fonts\.googleapis\.com|fonts\.gstatic\.com|googletagmanager|google-analytics|cdn\.jsdelivr|unpkg\.com|cdnjs\.cloudflare/i);
    for (const cssUrl of html.matchAll(/url\((['"]?)([^'")]+)\1\)/gi)) {
      const target = cssUrl[2];
      if (/^data:/.test(target)) continue;
      assert.ok(!/^https?:\/\//i.test(target) || /^https:\/\/go2china\.space\//.test(target),
        `${page.file}: external CSS url() forbidden: ${target}`);
    }

    // Internal links and local assets must exist
    for (const m of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
      const ref = m[1];
      assert.ok(resolveLocalPath(ref, page.file), `${page.file}: broken local reference ${ref}`);
    }

    // Valid anchor nesting (catches Astro table foster-parenting compiler bugs)
    assertNoBrokenAnchors(html, page.file);

    // Brand hygiene and compliance
    assert.doesNotMatch(html, /CJ Agent/i, `${page.file}: legacy CJ Agent codename leaked`);
    assert.doesNotMatch(html, /真人礼宾服务暂未开放|human concierge service isn’t available yet|concierge service isn't available yet/i,
      `${page.file}: negative concierge placeholder left`);
    assert.doesNotMatch(html, /\/Users\/|\/home\/|file:\/\/\//, `${page.file}: local filesystem path leaked`);
    assert.doesNotMatch(html, /support@go2china\.space/i, `${page.file}: forbidden support@go2china.space email found`);
    if (page.isHome) {
      const footer = html.slice(html.indexOf('<footer class="foot">'));
      for (const href of ["/terms", "/refund-policy", "/support", "/privacy"]) {
        assert.ok(footer.includes(`href="${href}"`), `${page.file}: footer missing link to ${href}`);
      }
      assert.ok(footer.includes("admin@go2china.space"), `${page.file}: footer missing admin@go2china.space`);
      assert.ok(footer.includes('href="https://beian.miit.gov.cn/"'), `${page.file}: footer missing clickable MIIT ICP link`);
      assert.ok(footer.includes("粤ICP备2026210160号"), `${page.file}: footer missing website ICP filing number`);
      assert.ok(!footer.includes("粤ICP备2026210160号-2A"), `${page.file}: web footer must not misapply mobile App -2A ICP suffix`);
    }
    if (["/terms", "/refund-policy", "/support"].includes(page.path)) {
      assert.ok(html.includes("admin@go2china.space"), `${page.file}: missing admin@go2china.space`);
      assert.ok(html.includes("Guangzhou Chuangjing Technology Co., Ltd."), `${page.file}: missing legal entity name`);
      assert.ok(html.includes("Room 410A, Tower A, R&amp;F Yingtai Plaza, No. 100 Huangpu Avenue West, Tianhe District, Guangzhou, China"), `${page.file}: missing physical address`);
      assert.ok(html.includes('href="https://beian.miit.gov.cn/"'), `${page.file}: missing clickable MIIT ICP link`);
      assert.ok(html.includes("粤ICP备2026210160号"), `${page.file}: missing website ICP filing number`);
      assert.ok(html.includes("粤ICP备2026210160号-2A"), `${page.file}: missing iOS App ICP filing number`);
      assert.ok(html.includes("2026-12-28"), `${page.file}: missing last updated date 2026-12-28`);
      assert.ok(!/Hong Kong entity (?:currently )?in registration/i.test(html), `${page.file}: stale Hong Kong entity in registration claim found`);
    }
  }
});

test("sitemap.xml, robots.txt, llms.txt and llms-full.txt are complete and consistent", () => {
  const sitemap = fs.readFileSync(path.join(WEB, "sitemap.xml"), "utf8");
  assert.match(sitemap, /xmlns:xhtml="http:\/\/www\.w3\.org\/1999\/xhtml"/);
  for (const page of ALL_PAGES) {
    assert.ok(sitemap.includes(`<loc>${canonicalOf(page.path)}</loc>`), `sitemap missing ${page.path}`);
  }
  assert.ok(sitemap.includes(`<loc>${SITE_URL}/privacy</loc>`), "sitemap missing /privacy");
  for (const page of HOME_PAGES) {
    assert.ok(
      sitemap.includes(`<xhtml:link rel="alternate" hreflang="${page.hreflang}" href="${canonicalOf(page.path)}" />`),
      `sitemap missing alternate for ${page.hreflang}`,
    );
  }
  assert.ok(sitemap.includes(`<xhtml:link rel="alternate" hreflang="x-default" href="${SITE_URL}/" />`));

  const robots = fs.readFileSync(path.join(WEB, "robots.txt"), "utf8");
  for (const bot of ["OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Claude-SearchBot", "Googlebot", "Bingbot"]) {
    assert.ok(robots.includes(`User-agent: ${bot}`), `robots.txt missing ${bot}`);
  }
  for (const blocked of ["/api/", "/chat", "/login"]) {
    assert.ok(robots.includes(`Disallow: ${blocked}`), `robots.txt missing Disallow: ${blocked}`);
  }
  assert.ok(robots.includes(`Sitemap: ${SITE_URL}/sitemap.xml`));

  for (const name of ["llms.txt", "llms-full.txt"]) {
    const content = fs.readFileSync(path.join(WEB, name), "utf8");
    assert.ok(content.includes("Go2China"), `${name} missing brand`);
    assert.ok(content.includes("Lio"), `${name} missing Lio`);
    assert.ok(content.includes(`${SITE_URL}/methodology`), `${name} missing methodology link`);
    assert.doesNotMatch(content, /CJ Agent/i, `${name} leaked CJ Agent`);
    assert.doesNotMatch(content, /\/Users\/|\/home\/|file:\/\/\//, `${name} leaked local path`);
  }
});
