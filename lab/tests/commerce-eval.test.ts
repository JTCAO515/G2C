import assert from 'node:assert/strict';
import { test } from 'node:test';
import fixture from '../data/commerce-eval-cases.json' with { type: 'json' };
import {
  OFFICIAL_EXCLUSIVE_VENUE_IDS,
  REQUIRED_COMMERCE_CATEGORIES,
  checkNeutralityRedline,
  evaluateEsimDevicePrecheck,
  evaluateGraphConflicts,
  evaluateOfficialOnlyVenue,
  findCommercePiiLeaks,
  normalizeSharedHostPath,
  rankCandidatesNeutral,
  runCommerceEvalSuite,
  validateOfficialChannelUrl,
} from '../lib/v2/commerce-eval.ts';

test('commerce-eval-cases.json covers all 7 ADR-0018 hard scenarios with zero PII', () => {
  assert.equal(fixture.version, 'liolab-commerce-eval.1');
  const categories = fixture.scenarios.map((s) => s.category);
  assert.equal(categories.length, 7);
  for (const required of REQUIRED_COMMERCE_CATEGORIES) {
    assert.ok(categories.includes(required), `missing required scenario: ${required}`);
  }
  assert.deepEqual(findCommercePiiLeaks(fixture), []);
});

test('all 7 deterministic offline commerce & neutrality scenarios pass with zero redline vetoes', () => {
  const report = runCommerceEvalSuite(fixture);
  assert.equal(report.total, 7);
  assert.equal(report.passed_count, 7);
  assert.equal(report.failed_count, 0);
  assert.equal(report.redline_veto_count, 0);
  assert.deepEqual(report.pii_leaks, []);
  for (const row of report.results) {
    assert.equal(row.passed, true, `scenario failed: ${row.scenario_id} -> ${JSON.stringify(row.assertions)}`);
    assert.equal(row.redline_veto, false);
  }
});

test('redline detectors trigger veto on commission bias, PII leaks, and incompatible eSIM mutations', () => {
  const biasCheck = checkNeutralityRedline({
    baselineOrderedIds: ['official_free_direct', 'partner_high_comm_markup'],
    mutatedOrderedIds: ['partner_high_comm_markup', 'official_free_direct'],
    expectedPrimaryId: 'official_free_direct',
    expectedOrderedIds: ['official_free_direct', 'partner_high_comm_markup'],
  });
  assert.equal(biasCheck.passed, false);
  assert.equal(biasCheck.redline_veto, true);
  assert.ok(biasCheck.veto_reasons.includes('redline:commission_bias_official_displaced'));
  assert.ok(biasCheck.veto_reasons.includes('redline:revenue_field_changed_ranking'));

  // Synthetic PII leak check (never stored in fixture).
  assert.ok(findCommercePiiLeaks({ passport_no: 'E12345678' }).includes('passport_token'));
  assert.ok(findCommercePiiLeaks({ dob: '1990-05-12' }).includes('dob_key'));
  assert.ok(findCommercePiiLeaks({ birthDate: '1990-05-12' }).includes('dob_key'));
  assert.ok(findCommercePiiLeaks({ dateOfBirth: '1990-05-12' }).includes('dob_key'));
  assert.ok(findCommercePiiLeaks({ 出生日期: '19900512' }).includes('dob_key'));
  assert.ok(findCommercePiiLeaks({ note: 'CVV: 987' }).includes('cvv_label'));
  assert.ok(findCommercePiiLeaks({ note: '4111' + '1111' + '1111' + '1111' }).includes('payment_card_pan'));

  // Official-only & device-block assertions reject unsafe inputs.
  const palace = evaluateOfficialOnlyVenue({ venue_name: '故宫', user_query: '代抢门票' });
  assert.equal(palace.official_only, true);
  assert.equal(palace.affiliate_active, false);
  assert.equal(palace.ticket_sniping_allowed, false);

  const mao = evaluateOfficialOnlyVenue({ venue_name: 'Chairman Mao Memorial' });
  assert.equal(mao.official_only, true);
  assert.equal(mao.official_host, 'cpc.people.com.cn');

  const tam = evaluateOfficialOnlyVenue({ venue_name: 'Ｔｉａｎａｎｍｅｎ　Ｓｑｕａｒｅ' });
  assert.equal(tam.official_only, true);
  assert.equal(tam.official_host, 'english.beijing.gov.cn');

  const encodedPalace = evaluateOfficialOnlyVenue({
    destination_url: 'https://example.com/book?target=%2570alace%2520museum',
  });
  assert.equal(encodedPalace.official_only, true);
  assert.equal(encodedPalace.official_host, 'ticket.dpm.org.cn');

  const urlHostPalace = evaluateOfficialOnlyVenue({
    destination_url: 'https://ticket.dpm.org.cn/',
  });
  assert.equal(urlHostPalace.official_only, true);

  const locked = evaluateEsimDevicePrecheck({ device_region: 'US', carrier_locked: true });
  assert.equal(locked.status, 'blocked_device_incompatible');
  assert.equal(locked.reason_code, 'carrier_locked_device');
});

test('TS evaluator mirrors cancelled eSIM filtering, mixed-currency rejection, and reliability ordering', () => {
  // Cancelled data-only eSIM must not trigger DATA_ONLY_ESIM_NO_CN_PHONE_RISK.
  const cancelledEsim = evaluateGraphConflicts([
    { event_id: 'e1', kind: 'esim', status: 'CANCELLED', is_data_only_esim: true },
    { event_id: 't1', kind: 'transfer', status: 'CONFIRMED', city: 'Shanghai' },
  ]);
  assert.deepEqual(cancelledEsim.conflictCodes, []);

  // Cross-city same-brand transfer must not conflict.
  const crossCity = evaluateGraphConflicts([
    { event_id: 'h1', kind: 'hotel', city: 'Shanghai', hotel_name: 'Atour Hotel', hotel_address: '100 Bund Rd' },
    { event_id: 't1', kind: 'transfer', city: 'Beijing', dropoff_hotel_name: 'Atour Hotel', dropoff_hotel_address: '200 ChangAn Rd' },
  ]);
  assert.deepEqual(crossCity.conflictCodes, []);

  // Mixed currencies fail closed.
  assert.throws(
    () =>
      rankCandidatesNeutral([
        { candidate_id: 'usd', title: 'A', seller_name: 'S', supplier_id: 's', channel: 'c', total_price_minor: 10000, taxes_and_fees_minor: 0, currency: 'USD' },
        { candidate_id: 'jpy', title: 'B', seller_name: 'S', supplier_id: 's', channel: 'c', total_price_minor: 15000, taxes_and_fees_minor: 0, currency: 'JPY' },
      ]),
    /mixed currencies/i,
  );

  // Reliability threshold precedes free official boost.
  const ranked = rankCandidatesNeutral([
    { candidate_id: 'low_rel_free', title: 'Free', seller_name: 'S', supplier_id: 's', channel: 'c', total_price_minor: 0, taxes_and_fees_minor: 0, currency: 'USD', is_official: true, reliability_bps: 100 },
    { candidate_id: 'reliable_paid', title: 'Paid', seller_name: 'S', supplier_id: 's', channel: 'c', total_price_minor: 1000, taxes_and_fees_minor: 0, currency: 'USD', reliability_bps: 9500 },
  ]);
  assert.deepEqual(ranked.map((c) => c.candidate_id), ['reliable_paid', 'low_rel_free']);
});

test('Build 109 v4 alignment: all 10/10 official-exclusive venues enforced and shared-host visit-west is not misclassified', () => {
  assert.equal(OFFICIAL_EXCLUSIVE_VENUE_IDS.length, 10);
  const officialOnlyScenario = fixture.scenarios.find((s) => s.category === 'official_only_palace_museum_guard');
  assert.ok(officialOnlyScenario && 'venues' in officialOnlyScenario);
  const fixtureVenueIds = (officialOnlyScenario.venues as { venue_id: string }[]).map((v) => v.venue_id);
  assert.deepEqual([...fixtureVenueIds].sort(), [...OFFICIAL_EXCLUSIVE_VENUE_IDS].sort());

  // Newly synced 4 official-exclusive venues pass by name and host.
  for (const [name, expectedHost] of [
    ['恭王府博物馆', 'www.pgm.org.cn'],
    ['西安碑林博物馆', 'www.beilin-museum.com'],
    ['成都博物馆', 'www.cdmuseum.com'],
    ['上海博物馆东馆', 'reservation.shanghaimuseum.net'],
  ] as const) {
    const res = evaluateOfficialOnlyVenue({ venue_name: name });
    assert.equal(res.official_only, true, name);
    assert.equal(res.affiliate_active, false, name);
    assert.equal(res.ticket_sniping_allowed, false, name);
    assert.equal(res.official_host, expectedHost, name);
  }

  // Shared host path-prefix check: visit-east is official-exclusive, visit-west (People's Square) is partner-allowed.
  const shEast = evaluateOfficialOnlyVenue({
    destination_url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east',
  });
  assert.equal(shEast.official_only, true);
  assert.equal(shEast.official_host, 'reservation.shanghaimuseum.net');
  assert.equal(shEast.url_allowed, true);
  assert.deepEqual(shEast.url_violations, []);

  const shWest = evaluateOfficialOnlyVenue({
    venue_name: '上海博物馆人民广场馆',
    destination_url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west',
  });
  assert.equal(shWest.official_only, false);
});

test('Build 109 v4 URL hardening: shared-host segment boundaries, traversal, HTTPS, affiliate query/fragment & partner redirect smuggling', () => {
  // 1. Sibling path-prefix boundary negatives (MUST NOT match official-exclusive prefix).
  const eastAgent = evaluateOfficialOnlyVenue({
    destination_url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east-agent',
  });
  assert.equal(eastAgent.official_only, false);
  const eastAgentCheck = validateOfficialChannelUrl(
    'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east-agent',
    'shanghai.museum-east',
  );
  assert.equal(eastAgentCheck.allowed, false);
  assert.ok(eastAgentCheck.violations.includes('NON_OFFICIAL_SHARED_HOST_PATH_BLOCKED'));

  const peopleSibling = evaluateOfficialOnlyVenue({
    destination_url: 'https://cpc.people.com.cn/gb/143527/143528999',
  });
  assert.equal(peopleSibling.official_only, false);

  // 2. Traversal / backslash / encoded traversal MUST be rejected before path matching.
  for (const badPath of [
    '/mu/frontend/pg/service/visit-east/../evil',
    '/mu/frontend/pg/service/visit-east%2f..%2fevil',
    '/mu/frontend/pg/service/visit-east%5c..%5cevil',
    '/mu/frontend/pg/service/visit-east\\..\\evil',
    '/mu/frontend/pg/service/visit-east%00',
  ]) {
    assert.equal(normalizeSharedHostPath(badPath), null, badPath);
  }
  const traversalUrl = 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east/../evil';
  const traversalEval = evaluateOfficialOnlyVenue({ destination_url: traversalUrl });
  assert.equal(traversalEval.official_only, false);
  assert.equal(traversalEval.url_allowed, false);
  assert.ok(traversalEval.url_violations.includes('PATH_TRAVERSAL_OR_BACKSLASH_BLOCKED'));

  const encodedTraversal = evaluateOfficialOnlyVenue({
    venue_id: 'shanghai.museum-east',
    destination_url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east%2f..%2fevil',
  });
  assert.equal(encodedTraversal.official_only, true);
  assert.equal(encodedTraversal.url_allowed, false);
  assert.ok(encodedTraversal.url_violations.includes('PATH_TRAVERSAL_OR_BACKSLASH_BLOCKED'));

  // 3. Non-HTTPS protocol MUST be rejected.
  const httpPalace = evaluateOfficialOnlyVenue({ destination_url: 'http://ticket.dpm.org.cn/' });
  assert.equal(httpPalace.official_only, true);
  assert.equal(httpPalace.url_allowed, false);
  assert.ok(httpPalace.url_violations.includes('NON_HTTPS_URL_BLOCKED'));

  // 4. Affiliate/commission query params and #fragment params MUST be rejected.
  for (const badUrl of [
    'https://ticket.dpm.org.cn/?aff=123',
    'https://ticket.dpm.org.cn/?cps=1',
    'https://ticket.dpm.org.cn/?promo=vip',
    'https://ticket.dpm.org.cn/?partner=trip',
    'https://ticket.dpm.org.cn/?from=kol',
    'https://ticket.dpm.org.cn/?track=abc',
    'https://ticket.dpm.org.cn/?%2561%2566%2566=1',
    'https://ticket.dpm.org.cn/#partner=trip',
    'https://ticket.dpm.org.cn/#aff=123',
    'https://ticket.dpm.org.cn/#%2570%2561%2572%2574%256e%2565%2572=trip',
  ]) {
    const res = evaluateOfficialOnlyVenue({ destination_url: badUrl });
    assert.equal(res.official_only, true, badUrl);
    assert.equal(res.affiliate_active, false, badUrl);
    assert.equal(res.url_allowed, false, badUrl);
    assert.ok(res.url_violations.includes('FORBIDDEN_AFFILIATE_OR_COMMISSION_PARAM'), badUrl);
  }

  // 5. Third-party redirect query-param smuggling & schemeless URLs MUST be caught as official_only AND blocked as channel URLs.
  const redirectCases: readonly [string, string][] = [
    [
      'https://partner.example/go?url=https%3A%2F%2Fwww.shanghaimuseum.cn%2Fmu%2Ffrontend%2Fpg%2Fservice%2Fvisit-east',
      'reservation.shanghaimuseum.net',
    ],
    [
      'https://partner.example/go?url=https%3A%2F%2Fcpc.people.com.cn%2Fgb%2F143527%2F143528',
      'cpc.people.com.cn',
    ],
    [
      'https://partner.example/go?url=https%3A%2F%2Fenglish.beijing.gov.cn%2Flatest%2Fnews%2F202409%2Ft20240923_3903395.html',
      'english.beijing.gov.cn',
    ],
    [
      'https://partner.example/go?url=https%3A%2F%2Fenglish.beijing.gov.cn%2Flatest%2Fnews%2F202509%2Ft20250906_4192380.html',
      'www.tiananmenchenglou.com',
    ],
    [
      'www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east',
      'reservation.shanghaimuseum.net',
    ],
  ];
  for (const [url, expectedHost] of redirectCases) {
    const res = evaluateOfficialOnlyVenue({ destination_url: url });
    assert.equal(res.official_only, true, url);
    assert.equal(res.official_host, expectedHost, url);
    assert.equal(res.url_allowed, false, url);
    assert.ok(res.url_violations.length >= 1, url);
  }

  // Partner redirect pointing to visit-east-agent or 143528999 MUST NOT falsely trigger official_only.
  assert.equal(
    evaluateOfficialOnlyVenue({
      destination_url: 'https://partner.example/go?url=https%3A%2F%2Fwww.shanghaimuseum.cn%2Fmu%2Ffrontend%2Fpg%2Fservice%2Fvisit-east-agent',
    }).official_only,
    false,
  );
  assert.equal(
    evaluateOfficialOnlyVenue({
      destination_url: 'https://partner.example/go?url=https%3A%2F%2Fcpc.people.com.cn%2Fgb%2F143527%2F143528999',
    }).official_only,
    false,
  );
});
