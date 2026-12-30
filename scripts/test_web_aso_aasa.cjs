"use strict";
// Offline CI verification for Build 110 B110-2 deliverables:
// 1. Web -> App conversion fixes: AASA, iOS Beta.entitlements Associated Domains, Smart App Banner
//    (fail-closed when PUBLIC_APP_STORE_ID unset), seo.ts (no PreOrder/#early-access), llms.txt.
// 2. App Store 7-lang + 10-locale/12-storefront ASO & 6 organic-search CPP packs:
//    exact character & UTF-8 byte checks, keyword deduplication, Privacy Policy 2.0 & native_reviewed honesty.
// 3. 4 new zero-API micro-tools (taxi card, 11% tax refund, eSIM lock/CH-A checker, allergy/Halal card)
//    + fail-closed /concierge Stripe Payment Links & built page audit.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { test } = require("node:test");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");
const DOCS_RELEASE = path.join(ROOT, "docs", "release");

const EXPECTED_EMERGENCY_NUMBERS = ["110", "120", "119", "122", "12308", "12367"];

test("AASA file, env injection, vercel JSON Content-Type header, and iOS Beta.entitlements Associated Domains", async () => {
  const {
    buildAasaDocument,
    buildSmartAppBannerContent,
    resolveAppStoreId,
    UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER,
  } = await import(pathToFileURL(path.join(WEB, "src/lib/aasa.ts")).href);

  // Built AASA file exists and has modern Apple Universal Links schema (no legacy applinks.apps)
  const aasaPath = path.join(WEB, ".well-known", "apple-app-site-association");
  assert.ok(fs.existsSync(aasaPath), "missing web/.well-known/apple-app-site-association");
  const aasa = JSON.parse(fs.readFileSync(aasaPath, "utf8"));
  assert.equal("apps" in aasa.applinks, false, "AASA must omit legacy applinks.apps field");
  assert.ok(Array.isArray(aasa.applinks.details) && aasa.applinks.details.length === 1);
  const detail = aasa.applinks.details[0];
  assert.ok(Array.isArray(detail.appIDs) && detail.appIDs[0].endsWith(".space.go2china.app"));

  const allowedPaths = detail.components.filter((c) => !c.exclude).map((c) => c["/"]);
  const excludedPaths = detail.components.filter((c) => c.exclude === true).map((c) => c["/"]);
  for (const required of ["/t/*", "/plan*", "/c/*", "/r/*", "/h/*"]) {
    assert.ok(allowedPaths.includes(required), `AASA missing required path ${required}`);
  }
  for (const blocked of ["/api/*", "/chat*", "/login*", "/concierge*", "/tools", "/tools/*", "/*/tools", "/*/tools/*"]) {
    assert.ok(excludedPaths.includes(blocked), `AASA missing required exclude ${blocked}`);
    assert.ok(!allowedPaths.includes(blocked), `AASA must not hijack ${blocked}`);
  }

  // Env injection unit checks
  const defaultDoc = buildAasaDocument({});
  assert.equal(
    defaultDoc.applinks.details[0].appIDs[0],
    `${UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER}.space.go2china.app`,
  );
  const injectedDoc = buildAasaDocument({
    APPLE_TEAM_ID: "a1b2c3d4e5",
    APPLE_BUNDLE_ID: "space.go2china.app",
  });
  assert.equal(injectedDoc.applinks.details[0].appIDs[0], "A1B2C3D4E5.space.go2china.app");
  assert.equal(injectedDoc.webcredentials.apps[0], "A1B2C3D4E5.space.go2china.app");

  // Invalid team ID falls back cleanly to explicit placeholder
  const badTeamDoc = buildAasaDocument({ APPLE_TEAM_ID: "BAD" });
  assert.equal(
    badTeamDoc.applinks.details[0].appIDs[0],
    `${UNCONFIGURED_APPLE_TEAM_ID_PLACEHOLDER}.space.go2china.app`,
  );

  // vercel.json sets application/json header for extensionless AASA file
  const vercel = JSON.parse(fs.readFileSync(path.join(WEB, "vercel.json"), "utf8"));
  const aasaHeaderRule = vercel.headers.find(
    (h) => h.source === "/.well-known/apple-app-site-association",
  );
  assert.ok(aasaHeaderRule, "vercel.json missing AASA Content-Type header rule");
  assert.ok(
    aasaHeaderRule.headers.some(
      (h) => h.key === "Content-Type" && h.value.includes("application/json"),
    ),
  );

  // iOS Beta.entitlements includes Associated Domains while keeping Sign In with Apple & App Groups
  const entitlements = fs.readFileSync(path.join(ROOT, "ios/App/Beta.entitlements"), "utf8");
  assert.ok(entitlements.includes("<key>com.apple.developer.associated-domains</key>"));
  assert.ok(entitlements.includes("<string>applinks:go2china.space</string>"));
  assert.ok(entitlements.includes("<string>applinks:www.go2china.space</string>"));
  assert.ok(entitlements.includes("<key>com.apple.developer.applesignin</key>"));
  assert.ok(entitlements.includes("<string>group.g2c.offline</string>"));

  // Smart App Banner fails closed when PUBLIC_APP_STORE_ID is unset or invalid
  for (const invalid of [undefined, null, "", "placeholder", "123", "0000000000", "abc1234567"]) {
    assert.equal(resolveAppStoreId({ PUBLIC_APP_STORE_ID: invalid }), null, String(invalid));
    assert.equal(
      buildSmartAppBannerContent({ appStoreId: invalid, canonicalUrl: "https://go2china.space/" }),
      null,
    );
  }
  assert.equal(
    buildSmartAppBannerContent({
      appStoreId: "6740123456",
      canonicalUrl: "https://go2china.space/tools/visa-free-checker",
    }),
    "app-id=6740123456, app-argument=https://go2china.space/tools/visa-free-checker",
  );

  // Default build (no PUBLIC_APP_STORE_ID set) must NOT emit a fake Smart App Banner
  for (const rel of ["index.html", "tools/index.html", "concierge/index.html"]) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assert.ok(!html.includes('name="apple-itunes-app"'), `${rel} emitted fake Smart App Banner without env`);
  }
});

test("seo.ts removes stale PreOrder / #early-access offer and llms.txt reflects Build 109-110 capabilities", () => {
  const seoSrc = fs.readFileSync(path.join(WEB, "src/data/seo.ts"), "utf8");
  assert.doesNotMatch(seoSrc, /schema\.org\/PreOrder/);
  assert.doesNotMatch(seoSrc, /\/#early-access/);

  const homeHtml = fs.readFileSync(path.join(WEB, "index.html"), "utf8");
  const ld = JSON.parse(homeHtml.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
  const appNode = ld["@graph"].find((n) => n["@id"] === "https://go2china.space/#app");
  assert.ok(appNode, "missing #app node in homepage JSON-LD");
  assert.equal(appNode.offers.availability, "https://schema.org/InStock");
  assert.doesNotMatch(appNode.offers.url, /#early-access/);

  const llms = fs.readFileSync(path.join(WEB, "llms.txt"), "utf8");
  const llmsFull = fs.readFileSync(path.join(WEB, "llms-full.txt"), "utf8");
  for (const text of [llms, llmsFull]) {
    assert.ok(text.includes("Build 109–110"), "missing Build 109–110 product overview");
    assert.ok(text.includes("AnswerBlock v2"), "missing AnswerBlock v2 capability");
    assert.ok(text.includes("/.well-known/apple-app-site-association"), "missing AASA reference");
    assert.ok(text.includes("/tools/chinese-taxi-address-card"));
    assert.ok(text.includes("/tools/china-tax-refund-calculator"));
    assert.ok(text.includes("/tools/china-esim-compatibility-checker"));
    assert.ok(text.includes("/tools/chinese-allergy-halal-card"));
    assert.ok(text.includes("/concierge"));
  }
});

test("App Store 7-lang, 10-locale/12-storefront ASO & 6 CPP packs pass strict char/byte limits, dedup & honesty checks", () => {
  const meta7 = JSON.parse(fs.readFileSync(path.join(DOCS_RELEASE, "app-store-metadata-7lang.json"), "utf8"));
  const meta10 = JSON.parse(
    fs.readFileSync(path.join(DOCS_RELEASE, "app-store-metadata-10locale-aso.json"), "utf8"),
  );
  const cpp = JSON.parse(fs.readFileSync(path.join(DOCS_RELEASE, "app-store-cpp-packs.json"), "utf8"));

  const LIMITS = {
    app_name: 30,
    subtitle: 30,
    promotional_text: 170,
    keywords: 100,
    description: 4000,
  };

  function assertLocaleAso(label, entry) {
    for (const [field, maxChars] of Object.entries(LIMITS)) {
      const val = entry[field];
      assert.equal(typeof val, "string", `${label}.${field} must be string`);
      assert.ok(val.trim().length > 0, `${label}.${field} must be non-empty`);
      assert.ok(val.length <= maxChars, `${label}.${field} exceeds ${maxChars} chars (${val.length})`);
      assert.ok(Buffer.byteLength(val, "utf8") > 0, `${label}.${field} byte length check`);
      assert.doesNotMatch(val, /\b(?:TODO|FIXME|TBD|PLACEHOLDER)\b/i, `${label}.${field} placeholder leak`);
    }

    // App name must actually use ASO slot beyond bare "Go2China" (8 chars)
    assert.ok(entry.app_name.length >= 16 && entry.app_name.length <= 30, `${label}.app_name underutilized (${entry.app_name.length})`);

    // Keywords: no spaces right after commas, no empty tokens, no duplicates
    assert.doesNotMatch(entry.keywords, /,\s+/, `${label}.keywords wastes chars with space after comma`);
    const tokens = entry.keywords.split(",").map((s) => s.trim()).filter(Boolean);
    const lowerTokens = tokens.map((s) => s.toLowerCase());
    assert.deepEqual(lowerTokens, [...new Set(lowerTokens)], `${label}.keywords contains duplicates`);
    assert.ok(tokens.length >= 10, `${label}.keywords should pack >=10 high-intent terms`);

    // Privacy Policy 2.0, unified support email & 6 mainland China hotlines in description
    assert.equal(entry.support_email, "admin@go2china.space", `${label}.support_email must use admin@go2china.space`);
    for (const anchor of ["https://go2china.space/privacy", "admin@go2china.space", "2.0", "240", ...EXPECTED_EMERGENCY_NUMBERS]) {
      assert.ok(entry.description.includes(anchor), `${label}.description missing ${anchor}`);
    }
    assert.equal(typeof entry.native_reviewed, "boolean");
    assert.equal(typeof entry.store_signoff, "boolean");
  }

  // 1) Verify 7-lang file & honest native_reviewed flags
  for (const [loc, entry] of Object.entries(meta7.locales)) {
    assertLocaleAso(`7lang:${loc}`, entry);
    if (loc === "en-US" || loc === "zh-Hans") {
      assert.equal(entry.native_reviewed, true, `${loc} baseline should stay native_reviewed=true`);
    } else {
      assert.equal(entry.native_reviewed, false, `${loc} must stay honest native_reviewed=false`);
      assert.equal(entry.review_status, "ai_draft", `${loc} must stay ai_draft`);
    }
  }

  // Verify high-intent keywords covered in en-US combined indexable fields (app_name + subtitle + keywords)
  const enCombined = `${meta7.locales["en-US"].app_name} ${meta7.locales["en-US"].subtitle} ${meta7.locales["en-US"].keywords}`;
  for (const kw of ["Alipay", "WeChat", "eSIM", "12306", "Taxi", "offline", "Halal"]) {
    assert.ok(enCombined.toLowerCase().includes(kw.toLowerCase()), `en-US ASO missing high-intent term ${kw}`);
  }

  // 2) Verify 10-locale / 12-storefront cross-region pack
  const requiredExpansion = ["es-MX", "en-GB", "en-AU", "de-DE", "zh-Hant"];
  for (const loc of [...Object.keys(meta7.locales), ...requiredExpansion]) {
    assert.ok(meta10.locales[loc], `10locale ASO missing storefront ${loc}`);
    assertLocaleAso(`10locale:${loc}`, meta10.locales[loc]);
  }
  // Core 7 locales stay in strict lockstep between both files
  for (const loc of Object.keys(meta7.locales)) {
    for (const field of ["app_name", "subtitle", "keywords", "support_email", "support_url", "native_reviewed", "review_status"]) {
      assert.equal(
        meta10.locales[loc][field],
        meta7.locales[loc][field],
        `10locale:${loc}.${field} drifted from app-store-metadata-7lang.json`,
      );
    }
  }
  // Newly added cross-region drafts stay honestly unreviewed until human signoff
  // and must carry the Privacy Policy 2.0 optional setup-profile dietary preference disclosure.
  const policy18ProfileMarkers = {
    "es-MX": "perfil de configuración",
    "en-GB": "setup profile follow our Privacy Policy",
    "en-AU": "setup profile follow our Privacy Policy",
    "de-DE": "Einrichtungsprofil",
    "zh-Hant": "設定資料中主動勾選並同意儲存飲食偏好",
  };
  for (const loc of requiredExpansion) {
    assert.equal(meta10.locales[loc].native_reviewed, false, `new storefront ${loc} must stay native_reviewed=false`);
    assert.equal(meta10.locales[loc].store_signoff, false);
    assert.ok(
      meta10.locales[loc].description.includes(policy18ProfileMarkers[loc]),
      `10locale:${loc}.description missing Privacy Policy 2.0 optional setup-profile supplement`,
    );
  }

  // 3) Verify 6 organic-search CPP packs
  assert.equal(cpp.packs.length, 6, "expected exactly 6 organic-search CPP packs");
  const seenCppIds = new Set();
  for (const pack of cpp.packs) {
    assert.ok(!seenCppIds.has(pack.cpp_id), `duplicate cpp_id ${pack.cpp_id}`);
    seenCppIds.add(pack.cpp_id);
    assert.ok(pack.promotional_text.length > 20 && pack.promotional_text.length <= 170, `${pack.cpp_id} promo len`);
    assert.ok(pack.target_keywords.length > 20 && pack.target_keywords.length <= 100, `${pack.cpp_id} keywords len`);
    assert.doesNotMatch(pack.target_keywords, /,\s+/);
    const kwList = pack.target_keywords.split(",").map((k) => k.trim().toLowerCase());
    assert.deepEqual(kwList, [...new Set(kwList)], `${pack.cpp_id} duplicate target keywords`);
    assert.equal(pack.screenshot_ocr_headlines.length, 6, `${pack.cpp_id} must define 6 OCR screenshot headlines`);
    for (const headline of pack.screenshot_ocr_headlines) {
      assert.ok(headline.length >= 10 && headline.length <= 48, `${pack.cpp_id} OCR headline out of bounds: ${headline}`);
    }
    assert.match(pack.deep_link_url, /^https:\/\/go2china\.space\//, `${pack.cpp_id} deep_link_url`);
    assert.equal(pack.native_reviewed, false);
  }
  const allergyCpp = cpp.packs.find((p) => p.cpp_id === "cpp-4-allergy-halal");
  assert.ok(allergyCpp && allergyCpp.promotional_text.includes("120"));
  assert.match(allergyCpp.compliance_notes, /never a medical/i);
});

test("4 new pure tool modules (taxi-card, tax-refund, esim-checker, allergy-card) behave accurately", async () => {
  const { buildTaxiCard, detectTaxiCardPii, TAXI_PRESET_DESTINATIONS } = await import(
    pathToFileURL(path.join(WEB, "src/lib/taxi-card.ts")).href
  );
  const { calculateTaxRefund, TAX_REFUND_REFERENCE_AMOUNTS } = await import(
    pathToFileURL(path.join(WEB, "src/lib/tax-refund.ts")).href
  );
  const { evaluateEsimReadiness } = await import(
    pathToFileURL(path.join(WEB, "src/lib/esim-checker.ts")).href
  );
  const {
    ALLERGY_CARD_ITEMS,
    buildAllergyHalalCard,
    planAllergyCardCanvasLayout,
  } = await import(
    pathToFileURL(path.join(WEB, "src/lib/allergy-card.ts")).href
  );

  // 1) Taxi Card + zero-PII detector (including Chinese 护照 without broken \b)
  assert.ok(TAXI_PRESET_DESTINATIONS.some((d) => d.id === "xian-muslim-quarter"));
  assert.ok(!TAXI_PRESET_DESTINATIONS.some((d) => d.id === "xian-terracotta"));
  const cleanCard = buildTaxiCard({
    destinationZh: "上海外滩（中山东一路）",
    pinyin: "Shànghǎi Wàitān",
    addressZh: "上海市黄浦区中山东一路",
    phraseIds: ["meter", "receipt"],
  });
  assert.equal(cleanCard.valid, true);
  assert.equal(cleanCard.piiWarnings.length, 0);
  assert.equal(cleanCard.selectedPhrases.length, 2);

  const leaky = detectTaxiCardPii(["Hilton Room 1204", "138-1234-5678", "guest@example.com", "我的护照号：12345678"]);
  assert.ok(leaky.some((w) => w.kind === "room_number"));
  assert.ok(leaky.some((w) => w.kind === "phone_number"));
  assert.ok(leaky.some((w) => w.kind === "email"));
  assert.ok(leaky.some((w) => w.kind === "passport_or_id"), "Chinese 护照 PII must be detected");
  assert.equal(buildTaxiCard({ destinationZh: "   " }).valid, false);

  // 2) 11% Departure Tax Refund Calculator (including > ¥20,000 net cash-cap demo row)
  assert.ok(
    TAX_REFUND_REFERENCE_AMOUNTS.some((amt) => !calculateTaxRefund({ purchaseAmountRmb: amt }).cashAllowed),
    "TAX_REFUND_REFERENCE_AMOUNTS must include a row exceeding the RMB 20,000 cash cap",
  );
  const under = calculateTaxRefund({ purchaseAmountRmb: 199 });
  assert.equal(under.eligible, false);
  assert.equal(under.shortfallRmb, 1);
  assert.equal(under.netRefundRmb, 0);

  const minOk = calculateTaxRefund({ purchaseAmountRmb: 200, refundRatePct: 11, agencyFeePct: 2 });
  assert.equal(minOk.eligible, true);
  assert.equal(minOk.grossRefundRmb, 22);
  assert.equal(minOk.agencyFeeRmb, 4);
  assert.equal(minOk.netRefundRmb, 18);
  assert.equal(minOk.effectiveNetRatePct, 9);
  assert.equal(minOk.cashAllowed, true);
  assert.equal(minOk.requiresMandatoryCustomsInspection, false);

  const inspectOk = calculateTaxRefund({ purchaseAmountRmb: 10000, mode: "instant_in_store" });
  assert.equal(inspectOk.requiresMandatoryCustomsInspection, true);
  assert.equal(inspectOk.departureDeadlineDays, 28);
  assert.equal(inspectOk.instantPreAuthRequired, true);

  const overCashCap = calculateTaxRefund({ purchaseAmountRmb: 250000, payoutMethod: "cash" });
  assert.equal(overCashCap.netRefundRmb, 22500);
  assert.equal(overCashCap.cashAllowed, false);
  assert.equal(overCashCap.effectivePayout, "transfer");

  const rate8 = calculateTaxRefund({ purchaseAmountRmb: 1000, refundRatePct: 8, agencyFeePct: 2 });
  assert.equal(rate8.netRefundRmb, 60);

  // 3) eSIM Lock / CH-A & Roaming Checker
  const intlOk = evaluateEsimReadiness({
    device: "iphone_intl_esim",
    carrierLock: "unlocked",
    needsPlus86Sms: false,
    tripDays: 10,
    usageTier: "standard",
    homeRoamingDailyUsd: 10,
    esimPackEstimateUsd: 18,
  });
  assert.equal(intlOk.verdict, "esim_ready");
  assert.equal(intlOk.esimSupported, true);
  assert.equal(intlOk.recommendedDays, 11);
  assert.equal(intlOk.suggestedDataTierGb, 15);
  assert.equal(intlOk.homeRoamingTotalUsd, 100);
  assert.equal(intlOk.estimatedSavingsUsd, 82);

  const locked = evaluateEsimReadiness({
    device: "iphone_intl_esim",
    carrierLock: "locked",
    needsPlus86Sms: false,
    tripDays: 7,
    usageTier: "light",
    homeRoamingDailyUsd: 12,
    esimPackEstimateUsd: 15,
  });
  assert.equal(locked.verdict, "blocked_carrier_locked");
  assert.equal(locked.esimSupported, false);
  assert.equal(locked.physicalSimFallbackAllowed, false);
  assert.equal(locked.recommendPocketWifi, true);

  const cnPhone = evaluateEsimReadiness({
    device: "iphone_cn_mainland",
    carrierLock: "unlocked",
    needsPlus86Sms: true,
    tripDays: 14,
    usageTier: "standard",
    homeRoamingDailyUsd: 10,
    esimPackEstimateUsd: 20,
  });
  assert.equal(cnPhone.verdict, "blocked_mainland_cn_no_esim");
  assert.equal(cnPhone.esimSupported, false);
  assert.equal(cnPhone.recommendAirportPhysicalSim, true);
  assert.equal(cnPhone.recommendPlus86Companion, true);

  // 4) Standalone Food Allergy & Halal Card Builder
  const emptyAh = buildAllergyHalalCard({ selectedIds: [] });
  assert.equal(emptyAh.hasItems, false);

  const fullAh = buildAllergyHalalCard({
    selectedIds: ["peanut", "shellfish", "halal"],
    severeMode: true,
  });
  assert.equal(fullAh.hasItems, true);
  assert.equal(fullAh.hasMedicalAllergen, true);
  assert.equal(fullAh.hasHalalOrPork, true);
  assert.equal(fullAh.emergencyNumber, "120");
  assert.ok(fullAh.mainZh.includes("花生"));
  assert.ok(fullAh.mainZh.includes("清真"));
  assert.ok(fullAh.severeZh.includes("120"));
  assert.doesNotMatch(`${fullAh.mainZh} ${fullAh.crossContamZh} ${fullAh.severeZh}`, /\b(?:911|999|112)\b/);

  // 5) Allergy/Halal PNG canvas layout never overlaps even with ALL 15 items + severe warning
  const maxCard = buildAllergyHalalCard({
    selectedIds: ALLERGY_CARD_ITEMS.map((i) => i.id),
    severeMode: true,
  });
  const layout = planAllergyCardCanvasLayout(maxCard, (sample, font) => {
    const px = Number((font.match(/(\d+)px/) || [0, 32])[1]);
    return Array.from(sample).reduce((acc, ch) => acc + (/[\u4e00-\u9fff]/.test(ch) ? px : px * 0.56), 0);
  });
  assert.equal(layout.blocks.length, 4, "expected main, pinyin, crossContam, severe blocks");
  let prevEndY = layout.headerHeight;
  for (const blk of layout.blocks) {
    assert.ok(blk.startY > prevEndY, `block ${blk.id} overlapped previous block (${blk.startY} <= ${prevEndY})`);
    let prevLineY = blk.startY - blk.lineHeight;
    for (const line of blk.lines) {
      assert.ok(line.y > prevLineY, `line in ${blk.id} moved backwards`);
      prevLineY = line.y;
    }
    prevEndY = blk.endY;
  }
  assert.ok(layout.footerY > prevEndY, `footer (${layout.footerY}) overlapped last block (${prevEndY})`);
  assert.ok(layout.canvasHeight > 1350, `expected dynamic expansion above 1350px, got ${layout.canvasHeight}`);
  assert.doesNotMatch(
    fs.readFileSync(path.join(WEB, "src/scripts/tools-and-cards.ts"), "utf8"),
    /Math\.min\(y\s*\+/,
    "PNG renderer must never clamp y backwards with Math.min",
  );
});

test("/concierge fails closed without Stripe env vars, validates real Stripe links, and passes built HTML audit", async () => {
  const {
    validateStripePaymentLink,
    resolveConciergeCheckoutLinks,
    hasSensitiveConciergePii,
    formatConciergeEmailPayload,
  } = await import(pathToFileURL(path.join(WEB, "src/lib/concierge.ts")).href);

  // Fail-closed defaults
  const defaultRes = resolveConciergeCheckoutLinks({});
  assert.equal(defaultRes.checkoutEnabled, false);
  assert.equal(defaultRes.links.quick_call, null);
  assert.equal(defaultRes.links.restaurant_booking, null);
  assert.equal(defaultRes.links.michelin_concierge, null);

  // Reject unsafe/fake/placeholder/test/non-443/checkout.stripe.com URLs
  for (const bad of [
    "",
    "javascript:alert(1)",
    "http://buy.stripe.com/live_abc123456",
    "https://buy.stripe.com:8443/live_abc123456",
    "https://checkout.stripe.com/c/pay/cs_live_12345678",
    "https://buy.stripe.com/test_abc12345678",
    "https://buy.stripe.com/TEST_abc12345678",
    "https://user:pass@buy.stripe.com/live_abc123456",
    "https://buy.stripe.com/live_abc123456?foo=bar",
    "https://buy.stripe.com/live_abc123456#frag",
    "https://evil.example/pay",
    "https://buy.stripe.com/PLACEHOLDER_TEST",
    "https://buy.stripe.com/TODO-123456",
    "https://buy.stripe.com/short",
    "https://buy.stripe.com/",
    "https://buy.stripe.com/a/b/c12345678",
    "not-a-url",
  ]) {
    assert.equal(validateStripePaymentLink(bad), null, `should reject ${bad}`);
  }

  // Accept real Stripe Payment Links, including Base62 IDs containing "fake"/"todo" as substrings
  for (const good of [
    "https://buy.stripe.com/live_abc123456",
    "https://buy.stripe.com/bIY3d0fake8K2qA",
    "https://buy.stripe.com/14k7uTodo9X2aBc",
  ]) {
    assert.equal(validateStripePaymentLink(good), good, `should accept real Base62 link ${good}`);
  }

  const live = resolveConciergeCheckoutLinks({
    PUBLIC_CONCIERGE_STRIPE_URL_QUICK_CALL: "https://buy.stripe.com/live_abc123456",
  });
  assert.equal(live.checkoutEnabled, true);
  assert.equal(live.links.quick_call, "https://buy.stripe.com/live_abc123456");
  assert.equal(live.links.restaurant_booking, null);

  // PII guard & mailto formatting
  assert.equal(hasSensitiveConciergePii("Room 1204 at Hilton"), true);
  assert.equal(hasSensitiveConciergePii("Siji Minfu roast duck, 2 guests at 19:00"), false);
  const mail = formatConciergeEmailPayload({
    tierLabel: "Popular Restaurant Booking & Queue Assist ($7.99)",
    city: "Beijing",
    preferredDate: "2027-03-18 19:00",
    partySize: "2",
    travelerName: "Alex",
    contactEmail: "alex@example.com",
    details: "Siji Minfu near Palace Museum, backup 20:00",
  });
  assert.ok(mail.mailtoHref.startsWith("mailto:admin@go2china.space?subject="));
  assert.ok(mail.body.includes("Not a travel agency package"));

  // Built /concierge HTML audit
  const html = fs.readFileSync(path.join(WEB, "concierge/index.html"), "utf8");
  assert.ok(html.includes('data-checkout-enabled="false"'), "/concierge must default fail-closed");
  assert.ok(!html.includes("buy.stripe.com"), "/concierge must render zero fake Stripe links when unconfigured");
  assert.ok(!html.includes("data-concierge-stripe-link"), "/concierge must not render Stripe CTA when unconfigured");
  assert.ok(html.includes('id="concierge-form"'), "/concierge missing structured intake form");
  assert.ok(html.includes("admin@go2china.space"), "/concierge missing support email");
  assert.doesNotMatch(html, /support@go2china\.space/i, "/concierge forbidden email");
  assert.doesNotMatch(
    html,
    /真人礼宾服务暂未开放|human concierge service isn’t available yet|concierge service isn't available yet/i,
  );
  assert.ok(html.includes("Zero official-only venue ticket scalping"));
  assert.match(html, /zero commissions/i, "/concierge must state explicit zero commissions on official-only venues");
  assert.ok(html.includes("No third-party deposit collection"));

  const ld = JSON.parse(html.match(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/)[1]);
  const types = new Set(ld["@graph"].map((n) => n["@type"]));
  assert.ok(types.has("Service") && types.has("WebPage") && types.has("FAQPage") && types.has("BreadcrumbList"));
});

test("Arabic RTL tool pages and safety boundaries on all 9 languages of allergy/Halal tool", () => {
  const arTools = [
    "ar/tools/index.html",
    "ar/tools/visa-free-checker/index.html",
    "ar/tools/china-ticket-release-calculator/index.html",
    "ar/tools/alipay-wechat-fee-calculator/index.html",
    "ar/tools/china-train-vs-flight/index.html",
    "ar/tools/chinese-taxi-address-card/index.html",
    "ar/tools/china-tax-refund-calculator/index.html",
    "ar/tools/china-esim-compatibility-checker/index.html",
    "ar/tools/chinese-allergy-halal-card/index.html",
  ];
  for (const rel of arTools) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assert.match(html, /<html[^>]*lang="ar"[^>]*dir="rtl"/, `${rel} missing lang="ar" dir="rtl"`);
    assert.ok(html.includes("ibm-plex-sans-arabic"), `${rel} missing Arabic font preload`);
  }

  // Direct dir="ltr" on numeric output containers (survives .textContent overwrites in Arabic RTL)
  const arTaxHtml = fs.readFileSync(path.join(WEB, "ar/tools/china-tax-refund-calculator/index.html"), "utf8");
  for (const id of ["tax-net-out", "tax-gross-out"]) {
    assert.match(arTaxHtml, new RegExp(`id="${id}"[^>]*dir="ltr"`), `ar tax-refund #${id} missing direct dir="ltr"`);
  }
  const arEsimHtml = fs.readFileSync(path.join(WEB, "ar/tools/china-esim-compatibility-checker/index.html"), "utf8");
  for (const id of ["esim-tier-out", "esim-cost-out", "esim-savings-out"]) {
    assert.match(arEsimHtml, new RegExp(`id="${id}"[^>]*dir="ltr"`), `ar esim #${id} missing direct dir="ltr"`);
  }

  // Every single language of standalone allergy/Halal tool must carry 120 emergency number & zero foreign 911/999 replacement
  for (const prefix of ["", "zh/", "ja/", "ko/", "fr/", "es/", "ru/", "de/", "ar/"]) {
    const rel = `${prefix}tools/chinese-allergy-halal-card/index.html`;
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    assert.ok(html.includes("120"), `${rel} missing mainland China ambulance 120`);
    assert.ok(html.includes("清真"), `${rel} missing Halal 清真 marker`);
    if (prefix) {
      assert.ok(!html.includes("Peanut oil (common in Cantonese/Sichuan cooking)"), `${rel} has hardcoded English hidden sources`);
      assert.ok(!html.includes(">Offline · China 120<"), `${rel} has hardcoded English chip badge`);
    }

    // eSIM Q3 companion banner present across all 9 locales
    const esimRel = `${prefix}tools/china-esim-compatibility-checker/index.html`;
    const esimHtml = fs.readFileSync(path.join(WEB, esimRel), "utf8");
    assert.ok(esimHtml.includes('id="esim-plus86-banner"'), `${esimRel} missing #esim-plus86-banner`);

    // Non-English tax refund, taxi, and hub pages have zero hardcoded English CTA/table leakage
    if (prefix) {
      const taxHtml = fs.readFileSync(path.join(WEB, `${prefix}tools/china-tax-refund-calculator/index.html`), "utf8");
      assert.ok(!taxHtml.includes(">Cash or Transfer<"), `${prefix} tax refund hardcoded English`);
      assert.ok(!taxHtml.includes(">Bank Transfer / Card / Alipay only<"), `${prefix} tax refund hardcoded English`);

      const taxiHtml = fs.readFileSync(path.join(WEB, `${prefix}tools/chinese-taxi-address-card/index.html`), "utf8");
      assert.ok(!taxiHtml.includes(">Offline · Zero PII<"), `${prefix} taxi chip hardcoded English`);

      const hubHtml = fs.readFileSync(path.join(WEB, `${prefix}tools/index.html`), "utf8");
      for (const eng of ["Bilingual Concierge", "100 City Guides", "49 Ticket Rules", "14 City Guides", "15 Ticket Rules", "City Comparisons"]) {
        assert.ok(!hubHtml.includes(eng), `${prefix}tools/index.html leaked hardcoded English "${eng}"`);
      }
    }
  }
});

test("G04 regressions: zero broken header #anchors, 8x4 hero prompt routing, localized hero tool links, and unified refund-policy 24h boundary", async () => {
  // 1a) English inner pages must point header nav to /#workbench and /#faq (not broken relative #workbench)
  for (const rel of [
    "concierge/index.html",
    "tools/index.html",
    "tools/visa-free-checker/index.html",
    "cities/beijing/index.html",
    "tickets/beijing-palace-museum/index.html",
    "compare/hangzhou-vs-suzhou/index.html",
    "guides/alipay-wechat-pay-china/index.html",
    "refund-policy/index.html",
  ]) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    const header = html.slice(html.indexOf('<header class="top">'), html.indexOf("</header>"));
    assert.ok(header.includes('href="/#workbench"'), `${rel} header missing /#workbench`);
    assert.ok(header.includes('href="/#faq"'), `${rel} header missing /#faq`);
    assert.ok(!header.includes('href="#workbench"'), `${rel} header has broken relative #workbench`);
    assert.ok(!header.includes('href="#faq"'), `${rel} header has broken relative #faq`);
  }

  // 1b) German (/de) tool pages must route header nav to /de#workbench and /de#faq (not kick back to English /)
  for (const rel of [
    "de/tools/index.html",
    "de/tools/chinese-taxi-address-card/index.html",
  ]) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    const header = html.slice(html.indexOf('<header class="top">'), html.indexOf("</header>"));
    assert.ok(header.includes('href="/de#workbench"'), `${rel} header missing /de#workbench`);
    assert.ok(header.includes('href="/de#faq"'), `${rel} header missing /de#faq`);
    assert.ok(!header.includes('href="#workbench"'), `${rel} header has broken relative #workbench`);
    assert.ok(!header.includes('href="#faq"'), `${rel} header has broken relative #faq`);
  }

  // 2) Hero prompt matcher routes ALL 8 locales x 4 cards cleanly (zero menu-to-alipay misrouting)
  //    AND every built localized homepage links alipay/menu cards to its own localized /tools/... URLs.
  const { matchHeroPromptToCard } = await import(
    pathToFileURL(path.join(WEB, "src/lib/hero-prompt.ts")).href
  );
  for (const [loc, rel] of [
    ["en", "index.html"],
    ["zh", "zh/index.html"],
    ["ja", "ja/index.html"],
    ["ko", "ko/index.html"],
    ["fr", "fr/index.html"],
    ["es", "es/index.html"],
    ["ru", "ru/index.html"],
    ["ar", "ar/index.html"],
  ]) {
    const html = fs.readFileSync(path.join(WEB, rel), "utf8");
    const chips = [
      ...html.matchAll(/data-prompt-chip="([^"]+)"[^>]*data-prompt-text="([^"]+)"/g),
    ];
    assert.equal(chips.length, 4, `${rel}: expected 4 hero prompt chips`);
    for (const [, cardId, rawPrompt] of chips) {
      const promptText = rawPrompt
        .replace(/&amp;/g, "&")
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'");
      const matched = matchHeroPromptToCard(promptText);
      assert.equal(
        matched.id,
        cardId,
        `Hero prompt for ${loc}.${cardId} ("${promptText}") misrouted to ${matched.id}`,
      );
      assert.equal(matched.fallback, false, `Hero prompt for ${loc}.${cardId} fell back unexpectedly`);
    }
    const prefix = loc === "en" ? "" : `/${loc}`;
    assert.ok(
      html.includes(`href="${prefix}/tools/alipay-wechat-fee-calculator"`),
      `${rel}: missing localized alipay hero tool link`,
    );
    assert.ok(
      html.includes(`href="${prefix}/tools/chinese-allergy-halal-card"`),
      `${rel}: missing localized allergy/Halal hero tool link`,
    );
  }

  // 3) Refund policy unified 24-hour boundary
  const refundHtml = fs.readFileSync(path.join(WEB, "refund-policy/index.html"), "utf8");
  assert.ok(refundHtml.includes("24 hours or more before service start"), "refund-policy missing unified 24h+ rule");
  assert.ok(refundHtml.includes("Less than 24 hours before service start"), "refund-policy missing unified <24h rule");
  assert.ok(!refundHtml.includes("More than 24 hours before service start"), "refund-policy still has conflicting >24h rule");
  assert.ok(!refundHtml.includes("24 hours or less before service start"), "refund-policy still has conflicting <=24h rule");
});
