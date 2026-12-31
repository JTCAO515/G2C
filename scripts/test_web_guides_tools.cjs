"use strict";
// Offline CI tests for Go2China Website 2.0 (W1 + W2 + W3):
// - Fact snapshot parity (23 snapshots incl. 100-city places, 49 attractions & 16 domains)
// - Pure unit tests: visa-checker.ts (incl. 14 check_official transit countries regression),
//   ticket-calculator.ts, ics.ts, payment-fee.ts, train-vs-flight.ts
// - Behavioral test for v2-interactive.ts data-lang-routes language switcher branch
// - Full SEO / GEO / hreflang / JSON-LD / Verified Summary / .md mirror / zero-third-party audit
//   across all 123 Astro HTML pages + 56 .md mirrors
// - 30-question GEO benchmark --check and --score math verification
// - IndexNow --dry-run offline check

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { test } = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");
const SITE_URL = "https://go2china.space";

const GUIDE_LOCALES = [
  { code: "en", prefix: "", htmlLang: "en", hreflang: "en", dir: "ltr" },
  { code: "ja", prefix: "ja/", htmlLang: "ja", hreflang: "ja", dir: "ltr" },
  { code: "ko", prefix: "ko/", htmlLang: "ko", hreflang: "ko", dir: "ltr" },
  { code: "fr", prefix: "fr/", htmlLang: "fr", hreflang: "fr", dir: "ltr" },
  { code: "es", prefix: "es/", htmlLang: "es", hreflang: "es", dir: "ltr" },
  { code: "ru", prefix: "ru/", htmlLang: "ru", hreflang: "ru", dir: "ltr" },
  { code: "de", prefix: "de/", htmlLang: "de", hreflang: "de", dir: "ltr" },
  { code: "ar", prefix: "ar/", htmlLang: "ar", hreflang: "ar", dir: "rtl" },
];

const TOOL_LOCALES = [
  { code: "en", prefix: "", htmlLang: "en", hreflang: "en", dir: "ltr" },
  { code: "zh", prefix: "zh/", htmlLang: "zh-CN", hreflang: "zh-Hans", dir: "ltr" },
  { code: "ja", prefix: "ja/", htmlLang: "ja", hreflang: "ja", dir: "ltr" },
  { code: "ko", prefix: "ko/", htmlLang: "ko", hreflang: "ko", dir: "ltr" },
  { code: "fr", prefix: "fr/", htmlLang: "fr", hreflang: "fr", dir: "ltr" },
  { code: "es", prefix: "es/", htmlLang: "es", hreflang: "es", dir: "ltr" },
  { code: "ru", prefix: "ru/", htmlLang: "ru", hreflang: "ru", dir: "ltr" },
  { code: "de", prefix: "de/", htmlLang: "de", hreflang: "de", dir: "ltr" },
  { code: "ar", prefix: "ar/", htmlLang: "ar", hreflang: "ar", dir: "rtl" },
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
  "alipay-wechat-fee-calculator",
  "china-train-vs-flight",
  "chinese-taxi-address-card",
  "china-tax-refund-calculator",
  "china-esim-compatibility-checker",
  "chinese-allergy-halal-card",
  "china-30-day-visa-free-checker",
  "china-3c-powerbank-security-checker",
  "12306-ticket-release-calendar",
  "china-holiday-crowd-calendar",
  "china-24h-accommodation-registration",
];

const COMPARE_SLUGS = [
  "hangzhou-vs-suzhou",
  "beijing-vs-shanghai",
  "chengdu-vs-chongqing",
  "beijing-vs-xian",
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

function assertPageBasics(html, rel, titles, descs, expectedCanonical) {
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
  assert.equal(canonM && canonM[1], expectedCanonical, `${rel}: wrong canonical`);

  // Zero third-party asset requests
  assert.doesNotMatch(
    html,
    /fonts\.googleapis\.com|fonts\.gstatic\.com|googletagmanager|google-analytics|cdn\.jsdelivr|unpkg\.com|cdnjs\.cloudflare/i,
  );
  for (const m of html.matchAll(/\b(?:href|src)="([^"]+)"/g)) {
    assert.ok(resolveLocalRef(m[1], rel), `${rel}: broken local ref ${m[1]}`);
  }
  assert.doesNotMatch(html, /CJ Agent|\/Users\/|\/home\/|file:\/\/\//i, `${rel}: leaked codename or local path`);
}

test("all synced fact snapshots match canonical sources", () => {
  const out = execFileSync(process.execPath, [path.join(WEB, "scripts/sync-facts.mjs"), "--check"], {
    encoding: "utf8",
  });
  const m = out.match(/All (\d+) fact snapshots match canonical sources/);
  assert.ok(m && Number(m[1]) >= 6, `unexpected sync-facts output: ${out}`);
});

test("visa-checker pure logic respects check_official for all 14 bilateral transit-only countries", async () => {
  const { evaluateVisaEligibility } = await import(pathToFileURL(path.join(WEB, "src/lib/visa-checker.ts")).href);
  const rules = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/arrival_rules.snapshot.json"), "utf8"));

  const jp = evaluateVisaEligibility({ countryCode: "JP", stayDays: 15, onwardToThirdRegion: "no" }, rules);
  assert.equal(jp.code, "visa_free_30d");
  assert.equal(jp.validUntil, "2028-12-31");

  const kr = evaluateVisaEligibility({ countryCode: "KR", stayDays: 7, onwardToThirdRegion: "yes" }, rules);
  assert.equal(kr.code, "visa_free_30d_plus_transit");

  const gb = evaluateVisaEligibility({ countryCode: "GB", stayDays: 20, onwardToThirdRegion: "no" }, rules);
  assert.equal(gb.code, "visa_free_30d");
  assert.equal(gb.validFrom, "2026-02-17");

  const bn = evaluateVisaEligibility({ countryCode: "BN", stayDays: 14, onwardToThirdRegion: "no" }, rules);
  assert.equal(bn.code, "visa_free_30d");
  assert.equal(bn.validUntil, null);

  // US has otherwise === "visa_required"
  assert.equal(evaluateVisaEligibility({ countryCode: "US", stayDays: 8, onwardToThirdRegion: "yes" }, rules).code, "transit_240h");
  assert.equal(evaluateVisaEligibility({ countryCode: "US", stayDays: 5, onwardToThirdRegion: "no" }, rules).code, "visa_required_roundtrip");
  assert.equal(evaluateVisaEligibility({ countryCode: "US", stayDays: 5, onwardToThirdRegion: "unsure" }, rules).code, "transit_conditional");
  assert.equal(evaluateVisaEligibility({ countryCode: "US", stayDays: 12, onwardToThirdRegion: "yes" }, rules).code, "visa_required_long_stay");

  // All 14 transit-only countries with otherwise === "check_official" (SG, AE, QA, RS, BY, BA, etc.)
  const bilateral = rules.countries.filter(
    (c) => !c.policies.some((id) => id.includes("visa-free")) && c.policies.includes("transit-240h") && c.otherwise === "check_official",
  );
  assert.equal(bilateral.length, 14, "expected 14 transit-240h countries with otherwise=check_official");
  for (const c of bilateral) {
    assert.equal(
      evaluateVisaEligibility({ countryCode: c.code, stayDays: 5, onwardToThirdRegion: "no" }, rules).code,
      "transit_roundtrip_check_official",
      `${c.code} round-trip should respect check_official`,
    );
    assert.equal(
      evaluateVisaEligibility({ countryCode: c.code, stayDays: 5, onwardToThirdRegion: "unsure" }, rules).code,
      "transit_conditional_check_official",
      `${c.code} unsure should respect check_official`,
    );
    assert.equal(
      evaluateVisaEligibility({ countryCode: c.code, stayDays: 5, onwardToThirdRegion: "yes" }, rules).code,
      "transit_240h",
      `${c.code} onward=yes should remain transit_240h`,
    );
  }

  assert.equal(evaluateVisaEligibility({ countryCode: "FR", stayDays: 35, onwardToThirdRegion: "yes" }, rules).code, "visa_required_long_stay");
  assert.equal(evaluateVisaEligibility({ countryCode: "OTHER", stayDays: 7, onwardToThirdRegion: "yes" }, rules).code, "check_official");
  assert.equal(evaluateVisaEligibility({ countryCode: "JP", stayDays: 0, onwardToThirdRegion: "yes" }, rules).code, "invalid_input");
});

test("ticket-calculator, ics, payment-fee and train-vs-flight pure logic", async () => {
  const { calculateTicketRelease, formatLocalTime } = await import(
    pathToFileURL(path.join(WEB, "src/lib/ticket-calculator.ts")).href
  );
  const { buildTicketReleaseIcs, escapeIcsText, foldIcsLine } = await import(
    pathToFileURL(path.join(WEB, "src/lib/ics.ts")).href
  );
  const { calculatePaymentFees } = await import(pathToFileURL(path.join(WEB, "src/lib/payment-fee.ts")).href);
  const { INTERCITY_CORRIDORS, estimateDoorToDoor, formatMinutesRange } = await import(
    pathToFileURL(path.join(WEB, "src/lib/train-vs-flight.ts")).href
  );

  const data = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/attraction_booking_rules.snapshot.json"), "utf8"));
  const palace = data.rules.find((r) => r.id === "beijing.palace-museum");
  const panda = data.rules.find((r) => r.id === "chengdu.panda-base");
  const terracotta = data.rules.find((r) => r.id === "xian.qin-mausoleum-museum");
  assert.ok(palace && panda && terracotta);

  const nowBefore = Date.UTC(2026, 11, 27, 10, 0, 0);
  const resMon = calculateTicketRelease(palace, "2027-01-04", nowBefore);
  assert.equal(resMon.weekday, "monday");
  assert.equal(resMon.isNormallyClosed, true);
  assert.equal(resMon.releaseUtcMs, Date.UTC(2026, 11, 28, 12, 0, 0));
  assert.match(formatLocalTime(resMon.releaseUtcMs, "en-US", "Asia/Tokyo").formatted, /21:00/);
  assert.equal(calculateTicketRelease(panda, "2027-01-20", nowBefore).status, "date_only");
  assert.equal(calculateTicketRelease(terracotta, "2027-01-20", nowBefore).status, "no_fixed_window");

  assert.equal(escapeIcsText("a;b,c\\d\ne"), "a\\;b\\,c\\\\d\\ne");
  for (const part of foldIcsLine("DESCRIPTION:" + "故宫门票提醒".repeat(20)).split("\r\n")) {
    assert.ok(Buffer.byteLength(part, "utf8") <= 75);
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
  assert.ok(ics.endsWith("\r\n"));
  assert.ok(!/(?<!\r)\n/.test(ics));

  // payment-fee.ts (Tenpay official Weixin Pay rule + optional custom Alipay simulation)
  const w200 = calculatePaymentFees({ amountRmb: 200 });
  assert.equal(w200.weixin.waived, true);
  assert.equal(w200.weixin.appFeeRmb, 0);
  assert.equal(w200.alipaySimulation, null);

  const w201 = calculatePaymentFees({ amountRmb: 201 });
  assert.equal(w201.weixin.waived, false);
  assert.equal(w201.weixin.appFeeRmb, 6.03); // 3% of full RMB 201
  assert.equal(w201.weixin.splitCount, 2);
  assert.equal(w201.alipaySimulation, null);

  const wSim = calculatePaymentFees({
    amountRmb: 500,
    bankFxRatePct: 1.5,
    alipayCustomEnabled: true,
    alipayCustomThresholdRmb: 200,
    alipayCustomRatePct: 2.5,
  });
  assert.equal(wSim.bankFxFeeRmb, 7.5);
  assert.equal(wSim.weixin.appFeeRmb, 15);
  assert.equal(wSim.weixin.totalRmb, 522.5);
  assert.equal(wSim.alipaySimulation.appFeeRmb, 12.5);
  assert.equal(wSim.alipaySimulation.totalRmb, 520);
  assert.equal(calculatePaymentFees({ amountRmb: 0 }).valid, false);

  // train-vs-flight.ts covers all 14 core cities + HK West Kowloon
  const CORE_14_CITIES = [
    "beijing", "shanghai", "guangzhou", "shenzhen", "chengdu", "chongqing", "xian",
    "hangzhou", "suzhou", "nanjing", "xiamen", "guilin", "kunming", "qingdao",
  ];
  const cities = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/cities_places.snapshot.json"), "utf8")).cities;
  const citySlugs = new Set(cities.map((c) => c.slug));
  const covered = new Set();
  for (const c of INTERCITY_CORRIDORS) {
    covered.add(c.cityA);
    covered.add(c.cityB);
  }
  for (const slug of CORE_14_CITIES) {
    assert.ok(citySlugs.has(slug), `cities_places.snapshot.json missing core city ${slug}`);
    assert.ok(covered.has(slug), `train-vs-flight missing core city ${slug}`);
  }
  assert.ok(covered.has("hong-kong"));

  const fwd = estimateDoorToDoor("shanghai-beijing");
  const rev = estimateDoorToDoor("shanghai-beijing", { reversed: true, relaxedBuffer: true });
  assert.equal(rev.originName, "Beijing");
  assert.equal(rev.destName, "Shanghai");
  assert.equal(rev.railBreakdown.buffer, fwd.railBreakdown.buffer + 20);
  assert.equal(rev.flightTotalMin[0], fwd.flightTotalMin[0] + 20);
  assert.equal(formatMinutesRange([90, 125]), "1h 30m–2h 5m");
});

test("v2-interactive.ts data-lang-routes switches localized subpaths and falls back cleanly", () => {
  const src = fs.readFileSync(path.join(WEB, "src/scripts/v2-interactive.ts"), "utf8");
  assert.ok(src.includes("root.dataset.langRoutes"));
  const compiled = fs.readdirSync(path.join(WEB, "v2")).find((f) => f.startsWith("BaseLayout.") && f.endsWith(".js"));
  assert.ok(compiled, "missing compiled BaseLayout bundle in web/v2/");
  const bundle = fs.readFileSync(path.join(WEB, "v2", compiled), "utf8");

  function runLangSwitch(targetLang, langRoutesJson, extra = {}) {
    const handlers = {};
    const langSelect = {
      value: "en",
      selectedOptions: [{ textContent: extra.targetLabel || targetLang }],
      addEventListener: (ev, fn) => { handlers[ev] = fn; },
    };
    const noticeChildren = [];
    const noticeEl = extra.withNotice
      ? {
          hidden: true,
          firstChild: null,
          removeChild() {},
          append(...nodes) { noticeChildren.push(...nodes); },
        }
      : null;
    const location = {
      href: extra.pathname || "/guides/alipay-wechat-pay-china",
      pathname: extra.pathname || "",
      hash: extra.hash || "",
      protocol: "https:",
      search: extra.search || "",
    };
    const docEl = { dataset: { locale: "en", langRoutes: langRoutesJson } };
    const document = {
      readyState: "complete",
      hidden: false,
      referrer: "",
      documentElement: docEl,
      createElement: (tag) => ({
        tag,
        className: "",
        href: "",
        textContent: "",
        attrs: {},
        setAttribute(k, v) { this.attrs[k] = v; },
        addEventListener() {},
      }),
      querySelector: (sel) => {
        if (sel === "#lang-select") return langSelect;
        if (sel === "#ticket-attraction" && extra.attraction) return { value: extra.attraction };
        if (sel === "#transit-corridor" && extra.pair) return { value: extra.pair };
        if (sel === "#lang-fallback-notice") return noticeEl;
        return null;
      },
      querySelectorAll: () => [],
      addEventListener: () => {},
    };
    const window = {
      location,
      matchMedia: () => ({ matches: true }),
      addEventListener: () => {},
      setInterval: () => 0,
      setTimeout,
      clearTimeout,
    };
    vm.runInNewContext(bundle, {
      window,
      document,
      URLSearchParams,
      localStorage: { setItem: () => {} },
      fetch: async () => ({ ok: false }),
    });
    langSelect.value = targetLang;
    handlers.change();
    return { href: location.href, selectValue: langSelect.value, noticeEl, noticeChildren };
  }

  const routes = JSON.stringify({
    en: "/guides/alipay-wechat-pay-china",
    fr: "/fr/guides/alipay-wechat-pay-china",
    ar: "/ar/guides/alipay-wechat-pay-china",
  });
  assert.equal(runLangSwitch("fr", routes).href, "/fr/guides/alipay-wechat-pay-china");
  assert.equal(runLangSwitch("ar", routes).href, "/ar/guides/alipay-wechat-pay-china");
  assert.equal(runLangSwitch("zh", routes).href, "/zh");
  assert.equal(runLangSwitch("ja", "{bad-json").href, "/ja");

  // G03: Preserve selected ?attraction= / ?pair= across tool language switches
  const ticketRoutes = JSON.stringify({
    en: "/tools/china-ticket-release-calculator",
    ja: "/ja/tools/china-ticket-release-calculator",
  });
  assert.equal(
    runLangSwitch("ja", ticketRoutes, { attraction: "beijing.palace-museum" }).href,
    "/ja/tools/china-ticket-release-calculator?attraction=beijing.palace-museum",
  );
  const transitRoutes = JSON.stringify({
    en: "/tools/china-train-vs-flight",
    ar: "/ar/tools/china-train-vs-flight",
  });
  assert.equal(
    runLangSwitch("ar", transitRoutes, { pair: "shanghai-beijing" }).href,
    "/ar/tools/china-train-vs-flight?pair=shanghai-beijing",
  );

  // G03: When target locale lacks a matching subpage and header notice exists, inform explicitly without silently dropping context
  const fallbackRes = runLangSwitch("zh", routes, {
    pathname: "/guides/alipay-wechat-pay-china",
    withNotice: true,
    targetLabel: "简体中文",
  });
  assert.equal(fallbackRes.href, "/guides/alipay-wechat-pay-china");
  assert.equal(fallbackRes.selectValue, "en");
  assert.equal(fallbackRes.noticeEl.hidden, false);
  assert.ok(fallbackRes.noticeChildren.some((n) => n.tag === "a" && n.href === "/zh"));
});

test("G01/G02 behavioral check on compiled v2-interactive #ea-form: preserves Step 1 errors, handles 429 retry, displays refId and locks duplicate submit", async () => {
  const compiled = fs.readdirSync(path.join(WEB, "v2")).find((f) => f.startsWith("BaseLayout.") && f.endsWith(".js"));
  assert.ok(compiled, "missing compiled BaseLayout bundle in web/v2/");
  const bundle = fs.readFileSync(path.join(WEB, "v2", compiled), "utf8");

  const makeClassList = () => {
    const set = new Set();
    return {
      add(c) { set.add(c); },
      remove(c) { set.delete(c); },
      contains(c) { return set.has(c); },
    };
  };
  const makeField = (name, initial = "") => {
    const fieldWrap = { classList: makeClassList() };
    return {
      name,
      value: initial,
      checked: false,
      focused: false,
      focus() { this.focused = true; },
      closest: (sel) => (sel === ".field-l" ? fieldWrap : null),
      _wrap: fieldWrap,
    };
  };

  const fields = {
    name: makeField("name", ""),
    email: makeField("email", "guest@example.com"),
    source: makeField("source", "Search"),
    consentAbroad: makeField("consentAbroad"),
  };
  fields.consentAbroad.checked = true;

  const step1 = { hidden: true };
  const step2 = { hidden: false };
  const submitBtn = { disabled: false, listeners: {}, addEventListener(t, fn) { this.listeners[t] = fn; } };
  const submitNowBtn = { disabled: false, listeners: {}, addEventListener(t, fn) { this.listeners[t] = fn; } };
  const msgEl = { textContent: "", classList: makeClassList(), appendChild() {} };
  const formListeners = {};
  const form = {
    dataset: {
      msgBad: "Enter your name and a valid email, then select how you found us.",
      msgAbroad: "Please tick the consent box to continue.",
      msgSending: "Sending…",
      msgOk: "Thanks for applying.",
      msgFail: "Failed.",
      msgFailAlt: "Backup form",
    },
    classList: makeClassList(),
    elements: { namedItem: (k) => fields[k] || null },
    querySelector: (sel) => {
      if (sel === "#ea-step-1") return step1;
      if (sel === "#ea-step-2") return step2;
      if (sel === "#ea-submit") return submitBtn;
      if (sel === "#ea-submit-now") return submitNowBtn;
      if (sel === "#form-msg") return msgEl;
      if (sel.includes(".field-l.bad")) return fields.name;
      return null;
    },
    querySelectorAll: (sel) => (sel === ".field-l" ? Object.values(fields).map((f) => f._wrap) : []),
    addEventListener(t, fn) { formListeners[t] = fn; },
  };

  const fetchCalls = [];
  let nextReply = { status: 429, ok: false, body: { ok: false, error: "too_fast_retry", retryAfterMs: 1800 } };
  class MockFormData {
    get(k) { return fields[k] ? fields[k].value : ""; }
    getAll() { return []; }
  }

  const document = {
    readyState: "complete",
    hidden: false,
    referrer: "",
    documentElement: { dataset: { locale: "en" }, classList: makeClassList() },
    querySelector: (sel) => (sel === "#ea-form" ? form : null),
    querySelectorAll: () => [],
    addEventListener: () => {},
    createElement: () => ({}),
  };
  const window = {
    location: { href: "https://go2china.space/", pathname: "/", hash: "", protocol: "https:", search: "" },
    matchMedia: () => ({ matches: true }),
    addEventListener: () => {},
    setInterval: () => 0,
    setTimeout,
    clearTimeout,
  };

  vm.runInNewContext(bundle, {
    window,
    document,
    URLSearchParams,
    FormData: MockFormData,
    AbortController,
    localStorage: { setItem: () => {} },
    fetch: async (url, opts) => {
      fetchCalls.push({ url, body: JSON.parse(opts.body) });
      const r = nextReply;
      return { status: r.status, ok: r.ok, json: async () => r.body };
    },
  });

  const flushAsync = async () => {
    for (let i = 0; i < 6; i++) await new Promise((r) => setImmediate(r));
  };

  // 1) G01: Submitting from Step 2 with missing name returns to Step 1 AND preserves #form-msg error
  formListeners.submit({ preventDefault() {} });
  await flushAsync();
  assert.equal(step1.hidden, false);
  assert.equal(step2.hidden, true);
  assert.equal(msgEl.classList.contains("err"), true);
  assert.ok(msgEl.textContent.includes("Enter your name"), "Step 1 error message must not be wiped");
  assert.equal(fetchCalls.length, 0);

  // 2) G01: Fast autofill (429 too_fast_retry) shows gentle prompt and re-enables buttons so user can retry
  fields.name.value = "Alex";
  formListeners.submit({ preventDefault() {} });
  await flushAsync();
  assert.equal(fetchCalls.length, 1);
  assert.equal(fetchCalls[0].body.policyVersion, "2.0");
  assert.equal(submitBtn.disabled, false, "buttons must re-enable after 429 retry prompt");
  assert.equal(submitNowBtn.disabled, false);
  assert.equal(form.classList.contains("sent"), false);

  // 3) G01 + G02: Successful submit displays refId, marks .sent, keeps buttons disabled, and blocks duplicate submit
  nextReply = { status: 200, ok: true, body: { ok: true, refId: "G2C-EA-AABBCC112233", policyVersion: "2.0" } };
  formListeners.submit({ preventDefault() {} });
  await flushAsync();
  assert.equal(fetchCalls.length, 2);
  assert.equal(form.classList.contains("sent"), true);
  assert.ok(msgEl.textContent.includes("G2C-EA-AABBCC112233"), "receipt must show refId");
  assert.equal(submitBtn.disabled, true, "submitBtn must stay disabled after .sent");
  assert.equal(submitNowBtn.disabled, true, "submitNowBtn must stay disabled after .sent");

  // Second click / submit must be ignored
  formListeners.submit({ preventDefault() {} });
  await flushAsync();
  assert.equal(fetchCalls.length, 2, "duplicate submit after .sent must be blocked");
});

test("all Astro HTML pages (guides, 9-lang x 8 tools, cities, tickets, compare) and 56 .md mirrors pass SEO, GEO, hreflang, RTL and schema gates", () => {
  const cardReviews = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/card_reviews.snapshot.json"), "utf8"));
  const paymentVerified = cardReviews.reviews.find((r) => r.key === "payment.mainland-mobile-pay-foreign-card").verified_on;
  const citiesSnapshot = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/cities_places.snapshot.json"), "utf8"));
  const attractionsSnapshot = JSON.parse(fs.readFileSync(path.join(WEB, "src/data/facts/attraction_booking_rules.snapshot.json"), "utf8"));

  // W2 P3: Japanese guide typo fix
  const jaGuideSrc = fs.readFileSync(path.join(WEB, "src/data/guides-ja.ts"), "utf8");
  assert.doesNotMatch(jaGuideSrc, /即买即退/);
  assert.match(jaGuideSrc, /即買即退（即時還付）/);

  const titles = new Map();
  const descs = new Map();

  // 1) 7-locale guides (63 HTML + 56 .md mirrors)
  for (const slug of [null, ...GUIDE_SLUGS]) {
    const subpath = slug ? `/guides/${slug}` : "/guides";
    for (const loc of GUIDE_LOCALES) {
      const rel = slug ? `${loc.prefix}guides/${slug}/index.html` : `${loc.prefix}guides/index.html`;
      const full = path.join(WEB, rel);
      assert.ok(fs.existsSync(full), `missing ${rel}`);
      const html = fs.readFileSync(full, "utf8");

      assertPageBasics(html, rel, titles, descs, canonicalOf(urlPath(loc.prefix, subpath.slice(1))));
      assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: wrong lang/dir`);

      const alts = new Map(
        [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
      );
      for (const target of GUIDE_LOCALES) {
        assert.equal(alts.get(target.hreflang), canonicalOf(urlPath(target.prefix, subpath.slice(1))), `${rel}: missing hreflang=${target.hreflang}`);
      }
      assert.equal(alts.get("x-default"), canonicalOf(subpath), `${rel}: wrong x-default`);

      const ldMatch = html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/);
      const types = new Set(JSON.parse(ldMatch[1])["@graph"].map((n) => n["@type"]));
      assert.ok(types.has("Organization") && types.has("WebSite") && types.has("BreadcrumbList"));

      if (slug) {
        assert.ok(types.has("Article") && types.has("FAQPage"));
        assert.ok(html.includes('class="verified-summary"'));
        assert.ok(html.includes("<table"));
        if (slug === "alipay-wechat-pay-china") assert.ok(html.includes(paymentVerified));
        if (slug === "china-food-allergy-diet-cards") {
          assert.ok(html.includes("data-allergy-widget"));
        } else {
          assert.ok(!html.includes("data-allergy-widget"));
        }

        const mdRel = `${loc.prefix}guides/${slug}.md`;
        const md = fs.readFileSync(path.join(WEB, mdRel), "utf8");
        assert.match(md, /^# /);
        assert.ok(md.includes(canonicalOf(urlPath(loc.prefix, subpath.slice(1)))));
        if (loc.code !== "en") {
          assert.ok(md.includes("> Note:"), `${mdRel}: missing non-EN review note banner`);
        }
        assert.doesNotMatch(md, /<div|<script|CJ Agent|\/Users\//i);
        // Verify German guide route is included in data-lang-routes
        const lrM = html.match(/data-lang-routes="([^"]+)"/);
        assert.ok(lrM, `${rel}: missing data-lang-routes`);
        const lr = JSON.parse(lrM[1].replace(/&#34;|&quot;/g, '"'));
        assert.equal(lr.de, `/de/guides/${slug}`, `${rel}: missing de in data-lang-routes`);
      } else {
        assert.ok(types.has("CollectionPage"));
        const lrM = html.match(/data-lang-routes="([^"]+)"/);
        assert.ok(lrM, `${rel}: missing data-lang-routes`);
        const lr = JSON.parse(lrM[1].replace(/&#34;|&quot;/g, '"'));
        assert.equal(lr.de, "/de/guides", `${rel}: missing de in data-lang-routes`);
        for (const stale of ["14 China City Guides", "15 Attraction Ticket Rules", "14 City Guides", "15 Ticket Rules"]) {
          assert.ok(!html.includes(stale), `${rel}: leaked legacy count "${stale}"`);
        }
        if (loc.code === "en") {
          assert.ok(html.includes("125 City Guides"), `${rel}: missing dynamic 125 City Guides CTA`);
          assert.ok(html.includes("90 Ticket Rules"), `${rel}: missing dynamic 90 Ticket Rules CTA`);
        } else {
          for (const eng of [
            "125 City Guides",
            "90 Ticket Rules",
            "City Comparisons",
            "City Decision Comparisons",
            "Practical China trip checkers",
          ]) {
            assert.ok(!html.includes(eng), `${rel}: leaked hardcoded English "${eng}"`);
          }
          assert.ok(
            html.includes(`href="/${loc.code}/tools/visa-free-checker"`),
            `${rel}: tool strip should link to localized /${loc.code}/tools/visa-free-checker`,
          );
        }
      }
      if (loc.code !== "en") {
        assert.ok(html.includes('class="legal-review-note"'), `${rel}: missing review note`);
      }
    }
  }

  // 2) 9-locale tools matrix (81 HTML: hub + 8 tools across en/zh/ja/ko/fr/es/ru/de/ar)
  for (const slug of [null, ...TOOL_SLUGS]) {
    const subpath = slug ? `/tools/${slug}` : "/tools";
    for (const loc of TOOL_LOCALES) {
      const rel = slug ? `${loc.prefix}tools/${slug}/index.html` : `${loc.prefix}tools/index.html`;
      const html = fs.readFileSync(path.join(WEB, rel), "utf8");
      assertPageBasics(html, rel, titles, descs, canonicalOf(urlPath(loc.prefix, subpath.slice(1))));
      assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: wrong lang/dir`);

      const alts = new Map(
        [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
      );
      assert.equal(alts.size, TOOL_LOCALES.length + 1, `${rel}: tools hreflang should be all 9 tool locales + x-default`);
      for (const target of TOOL_LOCALES) {
        assert.equal(alts.get(target.hreflang), canonicalOf(urlPath(target.prefix, subpath.slice(1))));
      }
      assert.equal(alts.get("x-default"), canonicalOf(subpath));

      const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
      const types = new Set(ld["@graph"].map((n) => n["@type"]));
      if (slug) {
        assert.ok(types.has("WebApplication") && types.has("FAQPage") && types.has("BreadcrumbList"));
        assert.ok(html.includes("<table"));
      } else {
        assert.ok(types.has("CollectionPage"));
        if (loc.code !== "en") {
          assert.ok(!html.includes("China food allergy &amp; diet cards"), `${rel}: hardcoded English allergy link left`);
        }
      }
      if (slug === "china-ticket-release-calculator" && loc.code === "en") {
        // Distinguish [] (Badaling: No regular weekly closure) vs null (Panda Base: Check official notice)
        assert.ok(html.includes("No regular weekly closure"), `${rel}: missing [] closure label`);
        assert.ok(html.includes("Check official notice"), `${rel}: missing null closure label`);
      }
      if (!["en", "zh"].includes(loc.code)) {
        assert.ok(html.includes('class="legal-review-note"'), `${rel}: missing English-verified fallback review note`);
      }
    }
  }

  // 3) 100 cities + /cities index
  const citiesIndexHtml = fs.readFileSync(path.join(WEB, "cities/index.html"), "utf8");
  assertPageBasics(citiesIndexHtml, "cities/index.html", titles, descs, canonicalOf("/cities"));
  for (const city of citiesSnapshot.cities) {
    const rel = `cities/${city.slug}/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assertPageBasics(html, rel, titles, descs, canonicalOf(`/cities/${city.slug}`));
    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const types = new Set(ld["@graph"].map((n) => n["@type"]));
    assert.ok(types.has("TouristDestination") && types.has("BreadcrumbList"));
    assert.ok(html.includes('class="verified-summary"'));
  }

  // 4) 49 attractions + /tickets index
  const ticketsIndexHtml = fs.readFileSync(path.join(WEB, "tickets/index.html"), "utf8");
  assertPageBasics(ticketsIndexHtml, "tickets/index.html", titles, descs, canonicalOf("/tickets"));
  for (const rule of attractionsSnapshot.rules) {
    const slug = rule.id.replace(/\./g, "-");
    const rel = `tickets/${slug}/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assertPageBasics(html, rel, titles, descs, canonicalOf(`/tickets/${slug}`));
    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const types = new Set(ld["@graph"].map((n) => n["@type"]));
    assert.ok(types.has("TouristAttraction") && types.has("FAQPage") && types.has("BreadcrumbList"));
    assert.ok(html.includes('class="verified-summary"'));
    assert.ok(html.includes(`/tools/china-ticket-release-calculator?attraction=${encodeURIComponent(rule.id)}`));
  }

  // 5) 4 comparisons + /compare index
  const compareIndexHtml = fs.readFileSync(path.join(WEB, "compare/index.html"), "utf8");
  assertPageBasics(compareIndexHtml, "compare/index.html", titles, descs, canonicalOf("/compare"));
  for (const slug of COMPARE_SLUGS) {
    const rel = `compare/${slug}/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assertPageBasics(html, rel, titles, descs, canonicalOf(`/compare/${slug}`));
    const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
    const types = new Set(ld["@graph"].map((n) => n["@type"]));
    assert.ok(types.has("Article") && types.has("FAQPage") && types.has("BreadcrumbList"));
    assert.ok(html.includes('class="decision-box"'));
    assert.ok(html.includes("<table"));
  }
});

test("single font copy, safe DOM sinks, sitemap, llms, GEO benchmark --check/--score and IndexNow --dry-run", () => {
  assert.equal(fs.existsSync(path.join(WEB, "assets/fonts")), false);
  assert.equal(fs.existsSync(path.join(WEB, "public/assets/fonts")), true);
  assert.deepEqual(fs.readdirSync(path.join(WEB, "v2")).filter((f) => /\.(woff2?|ttf|otf)$/i.test(f)), []);

  const unsafe = /\b(innerHTML|outerHTML|document\.write|eval)\s*[=(]|\bnew\s+Function\s*\(/;
  for (const dir of [path.join(WEB, "src/scripts"), path.join(WEB, "src/lib"), path.join(WEB, "v2")]) {
    for (const file of fs.readdirSync(dir)) {
      if (!/\.(ts|js|mjs)$/.test(file)) continue;
      assert.doesNotMatch(fs.readFileSync(path.join(dir, file), "utf8"), unsafe, `unsafe sink in ${file}`);
    }
  }

  // GEO benchmark offline --check
  const geoCheck = JSON.parse(
    execFileSync(process.execPath, [path.join(WEB, "scripts/geo-benchmark.mjs"), "--check"], { encoding: "utf8" }),
  );
  assert.equal(geoCheck.questionCount, 30);
  assert.equal(geoCheck.status, "ok");

  // GEO benchmark offline --score math check using temp fixture
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "g2c-geo-"));
  const fixturePath = path.join(tmpDir, "sample.json");
  try {
    fs.writeFileSync(
      fixturePath,
      JSON.stringify({
        run_date: "2026-12-23",
        entries: [
          { id: "GEO-01", engine: "perplexity", cited_urls: ["https://go2china.space/"], response_text: "Try Go2China with Lio." },
          { id: "GEO-02", engine: "chatgpt-search", cited_urls: ["https://example.com/"], response_text: "Check Go2China visa tool." },
          { id: "GEO-11", engine: "google-ai-overviews", cited_urls: [], response_text: "No brand mentioned." },
          { id: "GEO-21", engine: "claude", cited_urls: ["https://go2china.space/compare/hangzhou-vs-suzhou"], response_text: "Per Go2China..." },
        ],
      }),
    );
    const score = JSON.parse(
      execFileSync(process.execPath, [path.join(WEB, "scripts/geo-benchmark.mjs"), "--score", fixturePath], {
        encoding: "utf8",
      }),
    );
    assert.equal(score.totalEvaluations, 4);
    assert.equal(score.overallCitationSharePct, 50);
    assert.equal(score.overallBrandMentionSharePct, 75);
    assert.equal(score.byEngine.perplexity.citationSharePct, 100);
    assert.equal(score.byEngine["chatgpt-search"].brandMentionSharePct, 100);
    assert.equal(score.byEngine["google-ai-overviews"].citationSharePct, 0);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }

  // llms & sitemap coverage
  const llms = fs.readFileSync(path.join(WEB, "llms.txt"), "utf8");
  for (const expectedPath of [
    "/tools/alipay-wechat-fee-calculator",
    "/tools/china-train-vs-flight",
    "/tools/chinese-taxi-address-card",
    "/tools/china-tax-refund-calculator",
    "/tools/china-esim-compatibility-checker",
    "/tools/chinese-allergy-halal-card",
    "/concierge",
    "/cities/beijing",
    "/tickets/beijing-palace-museum",
    "/compare/hangzhou-vs-suzhou",
  ]) {
    assert.ok(llms.includes(expectedPath), `llms.txt missing ${expectedPath}`);
  }

  const dryRun = JSON.parse(
    execFileSync(process.execPath, [path.join(WEB, "scripts/submit-indexnow.mjs"), "--dry-run"], { encoding: "utf8" }),
  );
  assert.equal(dryRun.mode, "dry-run");
  assert.equal(dryRun.host, "go2china.space");
  assert.ok(dryRun.urlCount >= 190, `expected >=190 URLs in sitemap, got ${dryRun.urlCount}`);
});
