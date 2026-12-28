"use strict";
// Offline verification for 8-language web i18n (7 App languages + frozen ar RTL).
// Usage (repository root): node --test scripts/test_web_i18n.cjs

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { test } = require("node:test");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "web");
const EXPECTED_LANGS = ["ar", "de", "en", "es", "fr", "ja", "ko", "ru", "zh"];

function loadG2C() {
  const w = {};
  new Function("window", fs.readFileSync(path.join(WEB, "i18n.js"), "utf8"))(w);
  return w.G2C;
}

function flatten(obj, prefix = "") {
  const out = {};
  if (Array.isArray(obj)) {
    obj.forEach((item, i) => Object.assign(out, flatten(item, `${prefix}[${i}]`)));
  } else if (obj && typeof obj === "object") {
    for (const [k, v] of Object.entries(obj)) {
      const next = prefix ? `${prefix}.${k}` : k;
      Object.assign(out, flatten(v, next));
    }
  } else {
    out[prefix] = obj;
  }
  return out;
}

function placeholdersOf(value) {
  if (typeof value !== "string") return [];
  const matches = value.match(/\{[a-zA-Z0-9_]+\}|%[0-9$]*[@sd]|hello@go2china\.space/g) || [];
  return [...matches].sort();
}

function shapeOf(value) {
  if (Array.isArray(value)) return value.map(shapeOf);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).sort().map(([k, v]) => [k, shapeOf(v)]));
  }
  return typeof value;
}

function extractSelectOptions(html) {
  const select = html.match(/<select[^>]*id="lang-select"[^>]*>([\s\S]*?)<\/select>/);
  assert.ok(select, "missing #lang-select");
  return [...select[1].matchAll(/<option value="([^"]+)"(?: lang="([^"]+)")?>([^<]+)<\/option>/g)].map((m) => ({
    value: m[1],
    lang: m[2] || "",
    label: m[3],
  }));
}

function extractIds(html) {
  return [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
}

test("web/i18n.js exposes all 9 languages with 100% key and shape parity", () => {
  const { T } = loadG2C();
  assert.deepEqual(Object.keys(T).sort(), EXPECTED_LANGS);
  const enShape = shapeOf(T.en);
  const enFlat = flatten(T.en);
  const enKeys = Object.keys(enFlat).sort();

  for (const lang of EXPECTED_LANGS) {
    assert.deepEqual(shapeOf(T[lang]), enShape, `shape mismatch for ${lang}`);
    const flat = flatten(T[lang]);
    assert.deepEqual(Object.keys(flat).sort(), enKeys, `key mismatch for ${lang}`);
    for (const key of enKeys) {
      if (typeof enFlat[key] === "string") {
        if (key === "privacyPage.fallback" && (lang === "en" || lang === "zh")) continue;
        assert.ok(flat[key].trim().length > 0, `${lang}.${key} should not be empty`);
        assert.deepEqual(placeholdersOf(flat[key]), placeholdersOf(enFlat[key]),
          `placeholder mismatch for ${lang}.${key}`);
      } else {
        assert.equal(flat[key], enFlat[key], `non-string mismatch for ${lang}.${key}`);
      }
    }
  }
});

test("web/i18n.js ja/ko have no leaked backend terminology", () => {
  const { T } = loadG2C();
  const banned = /\b(payload|backend|reconcil\w*|endpoint|database|stack ?trace|json|sql)\b|バックエンド|ペイロード|コンテキスト|エンドポイント|データベース|백엔드|페이로드|컨텍스트|엔드포인트|데이터베이스/i;
  for (const lang of ["ja", "ko"]) {
    const flat = flatten(T[lang]);
    for (const [key, val] of Object.entries(flat)) {
      if (typeof val === "string") {
        assert.doesNotMatch(val, banned, `banned term leaked in ${lang}.${key}: ${val}`);
      }
    }
  }
});

test("web/i18n.js PLACES covers all 9 languages for every place", () => {
  const { PLACES } = loadG2C();
  assert.ok(PLACES.length >= 35);
  for (const place of PLACES) {
    for (const lang of EXPECTED_LANGS) {
      assert.ok(Array.isArray(place[lang]) && place[lang].length === 2, `${place.id}.${lang}`);
      assert.ok(place[lang][0].trim() && place[lang][1].trim(), `${place.id}.${lang} non-empty`);
    }
  }
});

test("index.html and privacy.html have 9-language selectors with lang attributes and no duplicate ids", () => {
  for (const file of ["index.html", "privacy.html"]) {
    const html = fs.readFileSync(path.join(WEB, file), "utf8");
    const ids = extractIds(html);
    assert.deepEqual(ids, [...new Set(ids)], `duplicate DOM id in ${file}`);

    const options = extractSelectOptions(html);
    assert.deepEqual(options.map((o) => o.value).sort(), EXPECTED_LANGS, `${file} option values`);
    for (const opt of options) {
      assert.ok(opt.lang.length > 0, `${file} option ${opt.value} missing lang attribute`);
    }
    assert.equal(options.find((o) => o.value === "ar").lang, "ar");
    assert.equal(options.find((o) => o.value === "de").lang, "de");
    assert.equal(options.find((o) => o.value === "ja").lang, "ja");
    assert.equal(options.find((o) => o.value === "ko").lang, "ko");
    assert.equal(options.find((o) => o.value === "zh").lang, "zh-CN");
    assert.match(html, /:lang\(ja\)\s*\{[^}]*Hiragino Sans[^}]*Noto Sans JP/);
    assert.match(html, /:lang\(ko\)\s*\{[^}]*Apple SD Gothic Neo[^}]*Noto Sans KR/);
  }
});

test("app.js, privacy.js and credits.js keep ar RTL intact and handle ja/ko safely", () => {
  const app = fs.readFileSync(path.join(WEB, "app.js"), "utf8");
  const privacy = fs.readFileSync(path.join(WEB, "privacy.js"), "utf8");
  const credits = fs.readFileSync(path.join(WEB, "credits.js"), "utf8");

  for (const src of [app, privacy, credits]) {
    assert.match(src, /document\.documentElement\.dir\s*=\s*lang\s*===\s*"ar"\s*\?\s*"rtl"\s*:\s*"ltr"/);
    assert.match(src, /document\.documentElement\.lang\s*=\s*lang\s*===\s*"zh"\s*\?\s*"zh-CN"\s*:\s*lang/);
  }
  assert.match(app, /"ja",\s*"ko"/);
  assert.match(app, /Object\.hasOwn\(map,\s*lang\)\s*\?\s*lang\s*:\s*"en"/);
  assert.match(privacy, /"ja",\s*"ko"/);

  // Execute credits.js against ja, ko, and ar to ensure no runtime error and proper dir/lang/font.
  const G2C = loadG2C();
  for (const [lang, expectedDir, expectedLang] of [["ar", "rtl", "ar"], ["ja", "ltr", "ja"], ["ko", "ltr", "ko"]]) {
    const props = {};
    const docEl = { lang: "", dir: "", style: { setProperty(k, v) { props[k] = v; } } };
    const els = {};
    const makeEl = (k) => (els[k] ||= { textContent: "" });
    const document = {
      documentElement: docEl,
      title: "",
      querySelector: (s) => makeEl(s),
      querySelectorAll: () => [],
    };
    new Function("window", "document", "navigator", "localStorage", credits)(
      { G2C }, document, { language: "en-US" }, { getItem: () => lang }
    );
    assert.equal(docEl.dir, expectedDir, lang);
    assert.equal(docEl.lang, expectedLang, lang);
    assert.equal(els["#heading"].textContent, G2C.T[lang].credits);
    if (lang === "ja") assert.match(props["--font"] || "", /Hiragino Sans/);
    if (lang === "ko") assert.match(props["--font"] || "", /Apple SD Gothic Neo/);
  }
});

test("journey.js supports all 8 planner languages (en/zh/ja/ko/fr/es/ru/de) and safely falls back to en for ar", async () => {
  const { describeDiff } = await import(pathToFileURL(path.join(WEB, "chat/journey.js")).href);
  const diff = {
    op: 0,
    kind: "move_item",
    before: { day: 1, time: null, name: "Temple" },
    after: { day: 2, time: "12:00", name: "Temple" },
    marks: ["user"],
  };
  const en = describeDiff(diff, "en");
  assert.deepEqual(describeDiff(diff, "ar"), en, "ar should safely fall back to en");
  assert.deepEqual(describeDiff(diff, "pt"), en, "unknown locale should safely fall back to en");
  assert.match(describeDiff(diff, "zh").title, /移动/);
  for (const lang of ["fr", "ja", "ru", "es", "ko", "de"]) {
    const localized = describeDiff(diff, lang);
    assert.ok(localized.title && localized.title !== en.title, `${lang} should render localized move_item title`);
    assert.ok(localized.before.includes("Temple") && localized.after.includes("Temple"), `${lang} keeps stop name`);
    assert.ok(localized.notes.length === 1 && localized.notes[0].trim().length > 0, `${lang} localized mark note`);
  }
});
