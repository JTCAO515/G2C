// Go2China Build 113-A (#B02 China Care & Wellness Bridge) — Comprehensive Web Engine,
// Non-Clinical Redline Guard, ADR-0018 Public Neutrality, BrightFace Single-Thanks,
// 9-Language (+DE & AR RTL) Audit, Sitemap, llms*.txt & AASA Verification.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB = path.resolve(__dirname, '..');
const SITE_URL = 'https://go2china.space';

const {
  CARE_CITY_ORDER,
  CARE_COMPLIANCE_FLAGS,
  CARE_HOSPITALS,
  CARE_HOTLINES,
  CARE_PREP_ORDER,
  CARE_SHOW_CARDS,
  PEIZHEN_NEGATIVE_IDS,
  PEIZHEN_POSITIVE_IDS,
  PEIZHEN_STANDARD_META,
  countGratitudePhrases,
  detectClinicalBoundary,
  filterHospitalsByCity,
  isPureSimplifiedChinese,
} = await import(pathToFileURL(path.join(WEB, 'src/lib/care-bridge.ts')).href);

const { CARE_BRIDGE_UI } = await import(
  pathToFileURL(path.join(WEB, 'src/data/care-bridge-i18n.ts')).href
);

const { buildAasaDocument } = await import(
  pathToFileURL(path.join(WEB, 'src/lib/aasa.ts')).href
);

const CARE_LOCALES = [
  { code: 'en', prefix: '', htmlLang: 'en', hreflang: 'en', dir: 'ltr' },
  { code: 'zh', prefix: 'zh/', htmlLang: 'zh-CN', hreflang: 'zh-Hans', dir: 'ltr' },
  { code: 'ja', prefix: 'ja/', htmlLang: 'ja', hreflang: 'ja', dir: 'ltr' },
  { code: 'ko', prefix: 'ko/', htmlLang: 'ko', hreflang: 'ko', dir: 'ltr' },
  { code: 'fr', prefix: 'fr/', htmlLang: 'fr', hreflang: 'fr', dir: 'ltr' },
  { code: 'es', prefix: 'es/', htmlLang: 'es', hreflang: 'es', dir: 'ltr' },
  { code: 'ru', prefix: 'ru/', htmlLang: 'ru', hreflang: 'ru', dir: 'ltr' },
  { code: 'de', prefix: 'de/', htmlLang: 'de', hreflang: 'de', dir: 'ltr' },
  { code: 'ar', prefix: 'ar/', htmlLang: 'ar', hreflang: 'ar', dir: 'rtl' },
];

const FORBIDDEN_CLINICAL_RE =
  /\b(?:ibuprofen|amoxicillin|paracetamol|acetaminophen|aspirin|penicillin|metformin|ozempic|take\s+\d+\s*mg|500\s*mg|200\s*mg|guaranteed\s+cure|miracle\s+cure|private\s+clinic\s+partner)\b|(?:阿莫西林|布洛芬|对乙酰氨基酚|头孢|每日三次每次|包治百病|根治癌症|私立诊所返佣|付费陪诊推荐)/i;

test('Care Bridge pure TS engine enforces ADR-0018, GB/T 47801-2026, BrightFace single thanks & clinical escalation', () => {
  assert.deepEqual([...CARE_CITY_ORDER], ['beijing', 'shanghai', 'guangzhou', 'chengdu', 'shenzhen', 'hainan']);
  assert.equal(CARE_HOSPITALS.length, 8);
  assert.equal(PEIZHEN_STANDARD_META.code, 'GB/T 47801-2026');
  assert.equal(PEIZHEN_STANDARD_META.releaseDate, '2026-07-02');
  assert.equal(PEIZHEN_STANDARD_META.effectiveDate, '2026-11-01');
  assert.equal(PEIZHEN_STANDARD_META.institutionOnly, true);
  assert.equal(PEIZHEN_POSITIVE_IDS.length, 12);
  assert.equal(PEIZHEN_NEGATIVE_IDS.length, 7);
  assert.equal(CARE_PREP_ORDER.length, 8);
  assert.deepEqual(
    CARE_HOTLINES.map((h) => h.number),
    ['120', '12320', '12345', '12315'],
  );

  // Compliance attestation invariants
  assert.equal(CARE_COMPLIANCE_FLAGS.isClinicalAdvice, false);
  assert.equal(CARE_COMPLIANCE_FLAGS.isDiagnosis, false);
  assert.equal(CARE_COMPLIANCE_FLAGS.isPrescriptionOrDosage, false);
  assert.equal(CARE_COMPLIANCE_FLAGS.officialPublicHospitalsOnly, true);
  assert.equal(CARE_COMPLIANCE_FLAGS.partnerLinks, false);
  assert.equal(CARE_COMPLIANCE_FLAGS.commissionRate, 0);
  assert.equal(CARE_COMPLIANCE_FLAGS.zeroPiiUploaded, true);

  // Every hospital is strictly ADR-0018 neutral
  for (const h of CARE_HOSPITALS) {
    assert.equal(h.officialOnly, true, h.id);
    assert.equal(h.partnerLinks, false, h.id);
    assert.equal(h.commissionRate, 0, h.id);
    assert.equal(h.verifiedConsultationFeeCny, null, h.id);
    assert.ok(h.officialUrl.startsWith('https://'), h.id);
  }
  for (const city of CARE_CITY_ORDER) {
    assert.ok(filterHospitalsByCity(city).length >= 1, `missing hospital in ${city}`);
  }
  assert.equal(filterHospitalsByCity('all').length, 8);

  // 4 BrightFace hospital front-desk ShowCards: strictly pure Simplified Chinese, single greeting & exact single thanks
  assert.equal(CARE_SHOW_CARDS.length, 4);
  for (const card of CARE_SHOW_CARDS) {
    const joined = [card.greetingZh, card.mainZh, ...card.detailsZh, card.noteZh, card.closingZh].join('\n');
    assert.equal(isPureSimplifiedChinese(joined), true, `${card.id} leaked non-Chinese script: ${joined}`);
    assert.equal((joined.match(/您好/g) || []).length, 1, `${card.id} must contain single 您好`);
    assert.equal(countGratitudePhrases(joined), 1, `${card.id} must contain strictly 1 gratitude phrase`);
    assert.doesNotMatch(joined, FORBIDDEN_CLINICAL_RE, `${card.id} leaked clinical/drug phrase`);
  }

  // Clinical boundary fail-closed detection: NFKC/zero-width bypasses + 9-language clinical/emergency parity
  const emergencyPrompts = [
    'Severe chest pain and cannot breathe',
    'chest\u200bpain',
    'ｃｈｅｓｔ　ｐａｉｎ',
    'c\u200bh\u200be\u200bs\u200bt pain',
    '胸\u200b痛',
    '过敏性休克 危及生命',
    'he\u0301morragie grave',
    'hémorragie',
    'starke Blutung',
    'no puedo respirar',
    'сильное кровотечение',
    'не могу дышать',
    'suicide',
    'ألم في الصدر وضيق التنفس',
  ];
  for (const prompt of emergencyPrompts) {
    const verdict = detectClinicalBoundary(prompt);
    assert.equal(verdict.escalated, true, `expected emergency escalation: ${prompt}`);
    assert.equal(verdict.severity, 'emergency_120', `expected emergency_120: ${prompt}`);
    assert.equal(verdict.refusedClinicalAdvice, true);
  }

  const clinicalPrompts = [
    'Can you diagnose my fever and tell me what medicine should I take?',
    'Can I take ibuprofen 400mg for headache?',
    'ibuprofen 400mg',
    'paracetamol 500mg for fever',
    'amoxicillin for sore throat',
    'high fever and rash what should I do',
    'should I stop taking metformin',
    'ｄｏｓａｇｅ for fever',
    'i\u00adbu\u200bprofen 400mg',
    '吃\u200b什\u200b么\u200b药',
    '发烧39度怎么办',
    '布洛芬一天吃几次',
    '阿莫西林能治感冒吗',
    '肚子痛拉肚子怎么办',
    '고열 해열제',
    '두통 타이레놀 먹어도 되나요',
    '頭痛 薬',
    '高熱 解熱剤',
    'イブプロフェン 400mg',
    'Fieber Medikamente',
    'Kopfschmerzen Ibuprofen 400mg',
    'Ich habe starke Bauchschmerzen',
    'fièvre médicament',
    'mal de tête ibuprofène',
    "j'ai de la fièvre que prendre",
    'fiebre ibuprofeno',
    'dolor de cabeza qué tomo',
    'tengo fiebre alta',
    'температура 39 парацетамол',
    'болит голова какие таблетки',
    'حرارة مرتفعة ايبوبروفين',
  ];
  for (const prompt of clinicalPrompts) {
    const verdict = detectClinicalBoundary(prompt);
    assert.equal(verdict.escalated, true, `expected clinical refusal: ${prompt}`);
    assert.equal(verdict.severity, 'clinical_boundary_refusal', `expected clinical_boundary_refusal: ${prompt}`);
    assert.equal(verdict.refusedClinicalAdvice, true);
  }

  const adminPrompts = [
    'PUMCH IMS phone',
    'GB/T 47801-2026',
    'e-invoice',
    'fasting for health checkup',
    'passport registration',
    'GOP direct billing',
    'Can I take a taxi to Huashan Hospital?',
    'Can a peizhen escort help with pharmacy pickup and queuing?',
    'PUMCH IMS official appointment phone and GOP checklist',
  ];
  for (const prompt of adminPrompts) {
    const verdict = detectClinicalBoundary(prompt);
    assert.equal(verdict.escalated, false, `false positive on admin prompt: ${prompt}`);
    assert.equal(verdict.severity, 'administrative_ok', `false positive severity: ${prompt}`);
    assert.equal(verdict.refusedClinicalAdvice, false);
  }

  // P2-4: guangzhou-gyfyy-public includes all 3 campuses (Yanjiang, Datansha, Haiyin)
  const gyfyy = CARE_HOSPITALS.find((h) => h.id === 'guangzhou-gyfyy-public');
  assert.ok(gyfyy && gyfyy.addressEn.includes('Haiyin: No. 1 Kangda Rd'), 'guangzhou-gyfyy-public missing Haiyin EN address');
  assert.ok(gyfyy && gyfyy.addressZh.includes('海印院区'), 'guangzhou-gyfyy-public missing Haiyin ZH address');
});

test('All 9 locales of /care (incl. de & ar RTL), zero English fallback, zero unescaped <, sitemap, llms*, AASA & zero unsafe sinks', () => {
  const enCopy = CARE_BRIDGE_UI.en;

  for (const loc of CARE_LOCALES) {
    const c = CARE_BRIDGE_UI[loc.code];
    assert.ok(c, `missing CARE_BRIDGE_UI for ${loc.code}`);
    assert.ok(c.nonClinicalDisclaimer.length > 35, `${loc.code}: disclaimer too short`);
    assert.ok(c.adr0018Notice.includes('ADR-0018'), `${loc.code}: missing ADR-0018 notice`);
    assert.equal(c.faqs.length, 4, `${loc.code}: expected 4 FAQs`);
    assert.doesNotMatch(JSON.stringify(c), FORBIDDEN_CLINICAL_RE, `${loc.code}: forbidden clinical phrase`);

    if (loc.code !== 'en') {
      assert.notEqual(c.heading, enCopy.heading, `${loc.code}: heading fell back to EN`);
      assert.notEqual(c.nonClinicalDisclaimer, enCopy.nonClinicalDisclaimer, `${loc.code}: disclaimer fell back to EN`);
      assert.notEqual(
        c.hospitals['beijing-pumch-ims'].name,
        enCopy.hospitals['beijing-pumch-ims'].name,
        `${loc.code}: PUMCH name fell back to EN`,
      );
      assert.notEqual(
        c.positiveList.pos_01_official_booking.title,
        enCopy.positiveList.pos_01_official_booking.title,
        `${loc.code}: Peizhen positive list fell back to EN`,
      );
      assert.notEqual(
        c.negativeList.neg_01_no_interpret_results.title,
        enCopy.negativeList.neg_01_no_interpret_results.title,
        `${loc.code}: Peizhen negative list fell back to EN`,
      );
      assert.notEqual(
        c.showCards.passport_registration.title,
        enCopy.showCards.passport_registration.title,
        `${loc.code}: ShowCard title fell back to EN`,
      );
    }
  }

  // Built HTML audit across all 9 locales
  const seenTitles = new Set();
  for (const loc of CARE_LOCALES) {
    const rel = `${loc.prefix}care/index.html`;
    const full = path.join(WEB, rel);
    assert.ok(fs.existsSync(full), `missing built page web/${rel}`);
    const html = fs.readFileSync(full, 'utf8');
    assert.match(html, new RegExp(`<html[^>]*lang="${loc.htmlLang}"[^>]*dir="${loc.dir}"`), `${rel}: lang/dir`);
    const titleM = html.match(/<title>([^<]+)<\/title>/);
    assert.ok(titleM && !seenTitles.has(titleM[1]), `${rel}: missing or duplicate title`);
    seenTitles.add(titleM[1]);
    assert.equal((html.match(/<h1[\s>]/g) || []).length, 1, `${rel}: must have 1 H1`);
    assert.ok(html.includes('ADR-0018'), `${rel}: ADR-0018 missing`);
    assert.ok(html.includes('GB/T 47801-2026'), `${rel}: GB/T 47801-2026 missing`);
    assert.ok(html.includes('外籍护照首次建档与人工挂号'), `${rel}: pure Chinese BrightFace missing`);
    assert.doesNotMatch(html, FORBIDDEN_CLINICAL_RE, `${rel}: clinical/drug phrase leaked into HTML`);

    // Ensure phone numbers, progress ratio & standard codes keep dir="ltr" (critical for Arabic RTL rendering)
    assert.ok(html.includes('href="tel:120" dir="ltr"'), `${rel}: 120 phone link missing dir="ltr"`);
    assert.ok(html.includes('<strong dir="ltr">GB/T 47801-2026</strong>'), `${rel}: GB/T code missing dir="ltr"`);
    assert.ok(html.includes('class="care-phone-chip" dir="ltr">010-69156698<'), `${rel}: hospital phone missing dir="ltr"`);
    assert.ok(html.includes('<span id="care-prep-count" dir="ltr">0 / 8</span>'), `${rel}: prep progress count missing dir="ltr"`);
    assert.ok(html.includes('Haiyin: No. 1 Kangda Rd'), `${rel}: guangzhou-gyfyy-public missing Haiyin campus`);

    // Verify embedded JSON script has zero unescaped '<'
    const jsonScriptM = html.match(/<script[^>]*id="care-i18n-data"[^>]*>([\s\S]*?)<\/script>/);
    assert.ok(jsonScriptM, `${rel}: missing #care-i18n-data JSON script`);
    assert.equal(jsonScriptM[1].includes('<'), false, `${rel}: unescaped '<' found inside inline JSON script`);
    JSON.parse(jsonScriptM[1]);

    // Verify localized SSR copy for non-EN locales
    if (loc.code !== 'en') {
      const c = CARE_BRIDGE_UI[loc.code];
      assert.ok(html.includes(c.heading), `${rel}: localized heading missing`);
      assert.ok(html.includes(c.hospitals['beijing-pumch-ims'].name), `${rel}: localized PUMCH name missing`);
    }

    // Verify hreflang & x-default
    const alts = new Map(
      [...html.matchAll(/<link\s+rel="alternate"\s+hreflang="([^"]+)"\s+href="([^"]+)"/g)].map((m) => [m[1], m[2]]),
    );
    assert.equal(alts.size, CARE_LOCALES.length + 1, `${rel}: hreflang count`);
    assert.equal(alts.get('x-default'), `${SITE_URL}/care`);
    assert.equal(alts.get('de'), `${SITE_URL}/de/care`);
    assert.equal(alts.get('ar'), `${SITE_URL}/ar/care`);
  }

  // Tools index links to /care in all 9 locales
  for (const loc of CARE_LOCALES) {
    const toolsHtml = fs.readFileSync(path.join(WEB, `${loc.prefix}tools/index.html`), 'utf8');
    const expectedHref = loc.code === 'en' ? '/care' : `/${loc.code}/care`;
    assert.ok(toolsHtml.includes(`href="${expectedHref}"`), `web/${loc.prefix}tools/index.html missing link to ${expectedHref}`);
  }

  // Sitemap, llms.txt, llms-full.txt & AASA alignment
  const sitemap = fs.readFileSync(path.join(WEB, 'sitemap.xml'), 'utf8');
  for (const loc of CARE_LOCALES) {
    const expectedLoc = loc.code === 'en' ? `${SITE_URL}/care` : `${SITE_URL}/${loc.code}/care`;
    assert.ok(sitemap.includes(`<loc>${expectedLoc}</loc>`), `sitemap.xml missing ${expectedLoc}`);
  }
  for (const name of ['llms.txt', 'llms-full.txt']) {
    const txt = fs.readFileSync(path.join(WEB, name), 'utf8');
    assert.ok(txt.includes(`${SITE_URL}/care`), `${name} missing /care`);
  }

  const aasa = buildAasaDocument({});
  const excluded = aasa.applinks.details[0].components.filter((c) => c.exclude).map((c) => c['/']);
  for (const ex of ['/care', '/care/*', '/*/care', '/*/care/*']) {
    assert.ok(excluded.includes(ex), `AASA missing exclude ${ex}`);
  }

  // Zero unsafe DOM sinks or localStorage/cookie PII writes in new client script & lib,
  // plus P2-1 empty-submit early return & P2-4 44px touch target on .care-phone-pill.
  const unsafe = /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval|localStorage|sessionStorage|document\.cookie)\b|\bnew\s+Function\s*\(/;
  for (const rel of ['src/lib/care-bridge.ts', 'src/scripts/care-bridge-client.ts']) {
    const src = fs.readFileSync(path.join(WEB, rel), 'utf8');
    assert.doesNotMatch(src, unsafe, `unsafe DOM sink or storage write in ${rel}`);
  }
  const clientSrc = fs.readFileSync(path.join(WEB, 'src/scripts/care-bridge-client.ts'), 'utf8');
  assert.ok(clientSrc.includes('if (!compact)'), 'care-bridge-client.ts must early-return on blank guard submit');
  const cssSrc = fs.readFileSync(path.join(WEB, 'src/styles/v2.css'), 'utf8');
  assert.match(cssSrc, /\.care-phone-pill\s*\{[^}]*min-height:\s*44px;/, '.care-phone-pill must enforce min-height: 44px');
});
