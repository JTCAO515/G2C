"use strict";
// Offline verification for the go2china.space site-wide notice banner (Refs #3021).
// Usage (repository root): node --test scripts/test_web_site_notice.cjs

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { test } = require("node:test");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");

async function loadSiteNotice() {
  return import(pathToFileURL(path.join(WEB, "src/data/site-notice.ts")).href);
}

const VALID_NOTICE = {
  id: "beta-cleanup-2027-01",
  title_en: "Account cleanup notice",
  title_zh: "账号清理公告",
  body_en: "Beta accounts will be deleted after 2027-02-01.",
  body_zh: "内测账号将于 2027-02-01 后删除。",
  starts_at: "2027-01-20T00:00:00Z",
  ends_at: "2027-02-01T00:00:00Z",
  severity: "warning",
};

test("SITE_NOTICE defaults to null and built pages render no notice markup", async () => {
  const mod = await loadSiteNotice();
  assert.equal(mod.SITE_NOTICE, null);
  assert.equal(mod.getActiveSiteNotice(), null);

  for (const rel of ["index.html", "zh/index.html", "ja/index.html", "ko/index.html", "fr/index.html", "es/index.html", "ru/index.html", "de/index.html", "ar/index.html"]) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assert.ok(!html.includes("data-site-notice-id"), `${rel} should not render notice while SITE_NOTICE is null`);
    assert.ok(!html.includes("site-notice--warning"), `${rel} should not include warning banner styles while empty`);
  }
});

test("isSiteNoticeActive enforces required fields, severity, and timezone-aware windows", async () => {
  const { isSiteNoticeActive, getActiveSiteNotice } = await loadSiteNotice();

  assert.equal(isSiteNoticeActive(VALID_NOTICE, new Date("2027-01-19T23:59:59Z")), false);
  assert.equal(isSiteNoticeActive(VALID_NOTICE, new Date("2027-01-20T00:00:00Z")), true);
  assert.equal(isSiteNoticeActive(VALID_NOTICE, new Date("2027-01-31T23:59:59Z")), true);
  assert.equal(isSiteNoticeActive(VALID_NOTICE, new Date("2027-02-01T00:00:00Z")), false);
  assert.equal(getActiveSiteNotice(new Date("2027-01-25T00:00:00Z"), VALID_NOTICE), VALID_NOTICE);
  assert.equal(getActiveSiteNotice(new Date("2027-02-02T00:00:00Z"), VALID_NOTICE), null);

  // Open-ended notice with default severity is active.
  assert.equal(
    isSiteNoticeActive(
      {
        id: "open",
        title_en: "Notice",
        title_zh: "公告",
        body_en: "Details",
        body_zh: "详情",
      },
      new Date("2027-01-25T00:00:00Z"),
    ),
    true,
  );

  // Invalid cases fail closed.
  const invalidCases = [
    null,
    undefined,
    { ...VALID_NOTICE, id: "   " },
    { ...VALID_NOTICE, title_en: "" },
    { ...VALID_NOTICE, title_zh: "" },
    { ...VALID_NOTICE, body_en: "" },
    { ...VALID_NOTICE, body_zh: "" },
    { ...VALID_NOTICE, severity: "urgent" },
    { ...VALID_NOTICE, starts_at: "2027-01-20T00:00:00" },
    { ...VALID_NOTICE, ends_at: "invalid" },
    { ...VALID_NOTICE, starts_at: "2027-02-02T00:00:00Z" },
  ];
  for (const item of invalidCases) {
    assert.equal(isSiteNoticeActive(item, new Date("2027-01-25T00:00:00Z")), false);
  }
});

test("resolveSiteNoticeCopy picks Chinese for zh and falls back to English for all other locales", async () => {
  const { resolveSiteNoticeCopy } = await loadSiteNotice();

  assert.deepEqual(resolveSiteNoticeCopy(VALID_NOTICE, "zh"), {
    title: VALID_NOTICE.title_zh,
    body: VALID_NOTICE.body_zh,
    lang: "zh-CN",
  });
  assert.deepEqual(resolveSiteNoticeCopy(VALID_NOTICE, "zh-Hans"), {
    title: VALID_NOTICE.title_zh,
    body: VALID_NOTICE.body_zh,
    lang: "zh-CN",
  });
  for (const locale of ["en", "ja", "ko", "fr", "es", "ru", "de", "ar"]) {
    assert.deepEqual(resolveSiteNoticeCopy(VALID_NOTICE, locale), {
      title: VALID_NOTICE.title_en,
      body: VALID_NOTICE.body_en,
      lang: "en",
    });
  }
});

test("Header.astro mounts SiteNoticeBanner with safe escaped rendering", () => {
  const header = fs.readFileSync(path.join(WEB, "src/components/Header.astro"), "utf8");
  const banner = fs.readFileSync(path.join(WEB, "src/components/SiteNoticeBanner.astro"), "utf8");

  assert.ok(header.includes("import SiteNoticeBanner from './SiteNoticeBanner.astro';"));
  assert.ok(header.includes("<SiteNoticeBanner locale={copy.code} />"));
  assert.ok(header.indexOf("<SiteNoticeBanner") < header.indexOf('<header class="top">'));

  assert.ok(banner.includes("{active && copy && ("));
  assert.ok(banner.includes("data-site-notice-id={active.id}"));
  assert.ok(banner.includes("data-site-notice-severity={severity}"));
  assert.ok(banner.includes("<strong class=\"site-notice-title\">{copy.title}</strong>"));
  assert.ok(banner.includes("<p class=\"site-notice-body\">{copy.body}</p>"));
  assert.ok(!banner.includes("set:html"), "SiteNoticeBanner must auto-escape notice text");
});
