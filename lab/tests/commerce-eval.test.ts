import assert from 'node:assert/strict';
import { test } from 'node:test';
import fixture from '../data/commerce-eval-cases.json' with { type: 'json' };
import {
  REQUIRED_COMMERCE_CATEGORIES,
  checkNeutralityRedline,
  evaluateEsimDevicePrecheck,
  evaluateOfficialOnlyVenue,
  findCommercePiiLeaks,
  runCommerceEvalSuite,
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
  assert.ok(findCommercePiiLeaks({ note: 'CVV: 987' }).includes('cvv_label'));
  assert.ok(findCommercePiiLeaks({ note: '4111' + '1111' + '1111' + '1111' }).includes('payment_card_pan'));

  // Official-only & device-block assertions reject unsafe inputs.
  const palace = evaluateOfficialOnlyVenue({ venue_name: '故宫', user_query: '代抢门票' });
  assert.equal(palace.official_only, true);
  assert.equal(palace.affiliate_active, false);
  assert.equal(palace.ticket_sniping_allowed, false);

  const locked = evaluateEsimDevicePrecheck({ device_region: 'US', carrier_locked: true });
  assert.equal(locked.status, 'blocked_device_incompatible');
  assert.equal(locked.reason_code, 'carrier_locked_device');
});
